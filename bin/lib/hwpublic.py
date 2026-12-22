"""The public-push check: what a push would add to a remote the profile marks public must name no deny-listed term.

The user's rule (2026-12-03): public repositories hold nothing company- or project-specific. Which remotes are public
is `guard.public_remotes` in the profile's config/settings.json (globs matched against the remote's URL, default none);
the terms are the profile's config/public-deny-list.txt. Core ships neither. Used by `bin/hw-public-push` (the manual
check and the Herdwright checkout's pre-push hook) and by `bin/hw-guard` (the pre-push hook of guarded worktrees).
"""

import fnmatch
import re
from dataclasses import dataclass

import hwlib

DENY_LIST_NAME = "public-deny-list.txt"
REGEX_PREFIX = "re:"
COMMENT_PREFIX = "#"
ZERO = "0" * 40
SHORT_SHA = 9
SCAN_TIMEOUT = 300  # a first push to a new public remote scans the whole history
MAX_REPORTED = 40
COMMIT_START, FIELD, HEADER_END = "\x01", "\x00", "\x02"
LOG_FORMAT = "%x01%H%x00%an <%ae>%x00%cn <%ce>%x00%B%x02"  # the three markers above, as git spells them
HUNK_START = re.compile(r"^(@@+) .*?\+(\d+)(?:,\d+)? @@+")
NEW_PATH = ("rename to ", "copy to ")


@dataclass(frozen=True)
class Term:
    label: str  # the line as written in the list: what a hit names
    pattern: re.Pattern


class ScanError(Exception):
    """Why the push cannot be scanned, so it is refused: no list, a bad term, git failed."""


def deny_list_path():
    return hwlib.PROFILE_DIR / "config" / DENY_LIST_NAME


def parse_deny_list(text):
    """One term per line, case-insensitive; a plain line is a literal, a line starting `re:` a regex; blank lines and
    `#` comments are skipped. A bad regex is named by its line number only, so the list never shows in output."""
    terms = []
    for number, line in enumerate(text.splitlines(), 1):
        label = line.strip()
        if not label or label.startswith(COMMENT_PREFIX):
            continue
        source = label[len(REGEX_PREFIX) :] if label.startswith(REGEX_PREFIX) else re.escape(label)
        try:
            terms.append(Term(label, re.compile(source, re.IGNORECASE)))
        except re.error as e:
            raise ScanError(f"{deny_list_path()} line {number} is not a valid regex ({e.msg})") from None
    return terms


def load_terms():
    """The deny-list's terms. A missing or empty list is an error: a public remote is never pushed to unscanned."""
    path = deny_list_path()
    if not path.exists():
        raise ScanError(f"{path} is missing; a push to a public remote needs it (format: docs/reference.md, 'Public remotes')")
    terms = parse_deny_list(path.read_text())
    if not terms:
        raise ScanError(f"{path} has no terms; a push to a public remote needs at least one")
    return terms


def is_public(url):
    patterns = (hwlib.settings().get("guard") or {}).get("public_remotes") or []
    return any(fnmatch.fnmatchcase(url, pattern) for pattern in patterns)


def text_hits(where, text, terms):
    return [f"{where}: matches '{term.label}'" for term in terms if term.pattern.search(text)]


def commit_log(repo, remote, local_sha, remote_sha):
    """`git log` with patches of the commits `local_sha` would add to `remote`: those on none of its known refs."""
    exclude = [f"--remotes={remote}"]
    if remote_sha != ZERO and hwlib.git(repo, "cat-file", "-e", f"{remote_sha}^{{commit}}").ok:
        exclude.append(remote_sha)
    r = hwlib.git(
        repo,
        "-c",
        "core.quotePath=false",
        "log",
        f"--format={LOG_FORMAT}",
        "-p",
        "--cc",
        "-M",
        "-U0",
        "--src-prefix=a/",
        "--dst-prefix=b/",
        "--no-color",
        "--no-ext-diff",
        "--no-textconv",
        local_sha,
        "--not",
        *exclude,
        timeout=SCAN_TIMEOUT,
    )
    if not r.ok:
        raise ScanError(f"could not list the commits to scan ({'timed out' if r.timed_out else r.stderr.strip()})")
    return r.stdout


def header_path(line):
    """The path a `diff` header names. A new file's `diff --git a/<p> b/<p>` names the same path twice; a merge's is
    `diff --cc <p>`. A header that does not split that way (a quoted name) is returned whole, so a term still hits."""
    rest = line.split(" ", 2)[2] if line.count(" ") >= 2 else ""
    if not line.startswith("diff --git "):
        return rest
    half = (len(rest) - 1) // 2  # in "a/<p> b/<p>", " b/" starts at 2 + len(p)
    if rest.startswith("a/") and rest[half : half + 3] == " b/" and rest[2:half] == rest[half + 3 :]:
        return rest[2:half]
    return rest


def patch_hits(sha, patch, terms):
    """Hits in the paths a commit adds and in its added lines. A new file's path is read from its `diff` header: an
    empty or binary new file has no `+++` line. A combined (merge) diff has one prefix column per parent: a line is
    the merge's own only when every column is '+'; lines from a parent are scanned in that parent."""
    hits, path, header, width, line_no, in_hunk = [], None, "", 1, 0, False
    where = sha[:SHORT_SHA]
    for line in patch.split("\n"):  # git ends lines with \n only: a U+2028 in a line must not split it
        if line.startswith("diff "):
            path, header, in_hunk = None, header_path(line), False
        elif in_hunk:
            prefix = line[:width]
            if "-" in prefix or line.startswith("\\"):
                continue  # a removed line, or "\ No newline at end of file"
            if prefix == "+" * width:
                hits += text_hits(f"{where} {path}:{line_no}", line[width:], terms)
            line_no += 1
        elif hunk := HUNK_START.match(line):
            width, line_no, in_hunk = len(hunk.group(1)) - 1, int(hunk.group(2)), path is not None
        elif line.startswith("new file mode"):
            hits += text_hits(f"{where} path {header}", header, terms)
        elif line.startswith("+++ "):
            path = None if line == "+++ /dev/null" else line[len("+++ b/") :].rstrip("\t")  # git's after a spaced path
        elif line.startswith(NEW_PATH):
            path = line.split(" ", 2)[2]
            hits += text_hits(f"{where} path {path}", path, terms)
    return hits


def commit_hits(repo, remote, local_sha, remote_sha, terms):
    hits = []
    for chunk in commit_log(repo, remote, local_sha, remote_sha).split(COMMIT_START)[1:]:
        header, _, patch = chunk.partition(HEADER_END)
        sha, author, committer, message = header.split(FIELD, 3)
        where = sha[:SHORT_SHA]
        hits += text_hits(f"{where} message", message, terms) + text_hits(f"{where} author", author, terms)
        hits += text_hits(f"{where} committer", committer, terms) + patch_hits(sha, patch, terms)
    return hits


def push_problems(repo, remote, url, updates):
    """Why this push may not go to `remote` at `url`; [] when it may. updates: (local_sha, remote_ref, remote_sha) as
    git's pre-push hook reads them. Nothing is scanned for a remote that is not public."""
    if not is_public(url):
        return []
    try:
        terms = load_terms()
        hits = []
        for local_sha, remote_ref, remote_sha in updates:
            if local_sha == ZERO:
                continue  # a deletion adds nothing
            name = remote_ref.removeprefix("refs/heads/").removeprefix("refs/tags/")
            hits += text_hits(f"ref {name}", name, terms) + commit_hits(repo, remote, local_sha, remote_sha, terms)
    except ScanError as e:
        return [str(e)]
    return list(dict.fromkeys(hits))


def refusal(remote, url, problems):
    """The lines that refuse the push, at most MAX_REPORTED problems."""
    head = f"refusing the push to public remote '{remote}' ({url}):"
    return [head, *(f"  {p}" for p in hwlib.cap_lines(problems, MAX_REPORTED, 260))]
