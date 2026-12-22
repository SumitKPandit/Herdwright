"""Shared helpers for the bin/hw-<name> scripts. Ported from firstmate's fm-timeout-lib / fm-line-cap-lib.
firstmate: Copyright (c) 2026 Kun Chen, MIT licence, see THIRD_PARTY_LICENSES.md.

Each script puts this folder on sys.path itself and imports what it needs.
Nothing here touches the task DB for writing; the scripts are read-only unless they say otherwise.
"""

import contextlib
import fcntl
import hashlib
import json
import os
import re
import shlex
import sqlite3
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HW_HOME = Path(__file__).resolve().parent.parent.parent
PROFILE_DIR = Path(os.environ.get("HW_PROFILE_DIR") or HW_HOME / "profile").expanduser().resolve()
DB_PATH = PROFILE_DIR / "db" / "hw.db"
OLD_DB_PATH = PROFILE_DIR / "db" / "zed.db"  # its name before the rename to Herdwright; `bin/hw start` renames it once
PROJECTS_PATH = PROFILE_DIR / "config" / "projects.json"
BRIEFS_DIR = PROFILE_DIR / "briefs"

# Hard stop for any command a script runs, so a hung gh/herdr/git never hangs a turn.
DEFAULT_TIMEOUT = 30


class Result:
    def __init__(self, returncode, stdout="", stderr="", timed_out=False):
        self.returncode, self.stdout, self.stderr, self.timed_out = returncode, stdout, stderr, timed_out

    @property
    def ok(self):
        return self.returncode == 0 and not self.timed_out


def run_bounded(cmd, timeout=DEFAULT_TIMEOUT, cwd=None, env=None, **options):
    """Run cmd with a hard time limit; never raises. A missing binary is returncode 127, a timeout is timed_out. A byte
    that is not UTF-8 (a binary file in `git show` or a patch) is replaced."""
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, errors="replace", cwd=cwd, env=env, timeout=timeout, **options)
        return Result(r.returncode, r.stdout, r.stderr)
    except subprocess.TimeoutExpired as e:
        return Result(
            124,
            (e.stdout or b"").decode(errors="replace") if isinstance(e.stdout, bytes) else (e.stdout or ""),
            (e.stderr or b"").decode(errors="replace") if isinstance(e.stderr, bytes) else (e.stderr or ""),
            timed_out=True,
        )
    except FileNotFoundError:
        return Result(127, "", f"{cmd[0]}: command not found")


def git(path, *args, timeout=DEFAULT_TIMEOUT):
    return run_bounded(["git", "-C", str(path), *args], timeout=timeout)


def cap_lines(lines, limit=40, width=200):
    """At most `limit` lines of at most `width` chars each, then '... N more omitted'."""
    lines = list(lines)
    out = [ln if len(ln) <= width else ln[: width - 1] + "…" for ln in lines[:limit]]
    if len(lines) > limit:
        out.append(f"... {len(lines) - limit} more omitted")
    return out


def read_json(path, default=None):
    try:
        return json.loads(Path(path).read_text())
    except (FileNotFoundError, ValueError):
        return default


def projects():
    return (read_json(PROJECTS_PATH, {}) or {}).get("repos", {})


def processes_with(argvs, program, flag, value):
    """The command lines of `argvs` that run `program` (by name, or as an interpreter's script) with `flag value`."""
    return [a for a in argvs if any(Path(w).name == program for w in a[:2]) and flag in a and a[a.index(flag) + 1 :][:1] == [value]]


def settings():
    return read_json(PROFILE_DIR / "config" / "settings.json", {}) or {}


DEFAULT_ASSISTANT_NAME = "Herdwright"


def assistant_name():
    """What the user calls the assistant: `assistant_name` in the profile's settings (bin/hw-setup asks for it)."""
    return settings().get("assistant_name") or DEFAULT_ASSISTANT_NAME


def expand(path):
    return Path(os.path.expanduser(str(path)))


SCRATCH_NAME = re.compile(r"T\d+-[a-z][a-z0-9_-]*")


def scratch_unique_work(scratch):
    """Reasons a scratch folder holds work that exists nowhere else: nested git repos with tracked changes or
    commits no remote has, and files outside any git repo — a worker's report written straight into the
    folder, say — which `close` keeps and lists rather than deleting unseen (issue #31). `node_modules`
    and the cache folders (`CACHE_FOLDERS`) are pruned: reproducible leftovers, not work."""
    reasons, plain = [], []
    for root, dirs, files in os.walk(scratch):
        dirs[:] = [d for d in dirs if d != "node_modules" and d not in CACHE_FOLDERS]
        if os.path.lexists(os.path.join(root, ".git")):
            rel = os.path.relpath(root, scratch)
            if git(root, "status", "--porcelain", "--untracked-files=no").stdout.strip():
                reasons.append(f"{rel}: uncommitted changes")
            elif git(root, "log", "--oneline", "--branches", "--not", "--remotes").stdout.strip():
                reasons.append(f"{rel}: commits not on any remote")
            dirs[:] = []  # a repo: don't look inside it
            continue
        plain.extend(os.path.relpath(os.path.join(root, name), scratch) for name in files)
        plain.extend(
            os.path.relpath(os.path.join(root, name), scratch) for name in dirs if os.path.islink(os.path.join(root, name))
        )  # a symlinked folder is a file to its owner
    return reasons + [f"{rel}: file outside a git repo" for rel in sorted(plain)]


def refuse_old_database(program):
    """Stop a command that would create an empty database in front of the one a profile from before the rename
    still has under its old name: the tasks, sessions and questions in it would look gone."""
    if OLD_DB_PATH.exists() and not DB_PATH.exists():
        sys.exit(
            f"{program}: this profile is from before the rename to Herdwright: its database is still {OLD_DB_PATH}. "
            "Run `bin/hw start` first: it renames the profile's old names once."
        )


def db_copies_path(database):
    """Where the daily copies of the profile's `database` are (T400 D1: .cache is not committed)."""
    return database.parent.parent / ".cache" / "db-backups"


def latest_copy(database):
    return max(db_copies_path(database).glob("hw-*.db"), default=None)  # named by date, so the greatest name is the newest


def refuse_missing_database(database):
    """Stop a command that would create an empty database where one with daily copies is missing: everything would look
    gone, and each later day's copy would be of the empty one (T536)."""
    if not database.exists() and latest_copy(database):
        raise sqlite3.DatabaseError("it is missing")


def database_failure(error, database):
    """The one plain line for a database a command cannot use (T400): the cause and what to do, never a traceback."""
    if "locked" in str(error):
        return f"the task database {database} is locked by another process: wait for it to finish, then run the command again."
    if isinstance(error, sqlite3.IntegrityError):
        return (
            f"a write broke a constraint of the task database {database} ({error}) and was not made: the database is intact. "
            "Run the command again; if it fails again, report it as a bug in Herdwright."
        )
    copy = latest_copy(database)
    fix = (
        f"restore the latest daily copy: `cp {shlex.quote(str(copy))} {shlex.quote(str(database))}`"
        if copy
        else "there is no daily copy yet (`bin/hw start` makes one each day)"
    )
    return f"the task database {database} cannot be read: {error}. To recover, {fix}."


def db_readonly():
    """Read-only connection to the task DB; None when there is no DB yet. A profile from before the rename that
    `bin/hw start` has not renamed yet reads as "no DB" here: the read-only helpers then report nothing, while every
    command that would create a database refuses (refuse_old_database)."""
    if not DB_PATH.exists():
        return None
    conn = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def session_by_ref(conn, ref):
    """The session named by `S12`, `12` or its agent name (the latest with that name); None when there is none.
    A database error (locked, or from before the sessions table) is the caller's to report."""
    sid = ref[1:] if ref[:1] == "S" and ref[1:].isdigit() else ref
    if sid.isdigit():
        return conn.execute("SELECT * FROM sessions WHERE id=?", (int(sid),)).fetchone()
    return conn.execute("SELECT * FROM sessions WHERE agent=? ORDER BY id DESC", (ref,)).fetchone()


def live_agents():
    """herdr agents by pane id; {} when herdr is unavailable."""
    import hwrunner  # here, not at the top: hwrunner imports this module

    r = hwrunner.list_agents_bounded()
    if not r.ok:
        return {}
    try:
        return {a["pane_id"]: a for a in json.loads(r.stdout)["result"]["agents"]}
    except (ValueError, KeyError):
        return {}


# a session wears a hat and may carry a verdict: `verdict_tree` is the core-tree hash it is about (core_tree), `core_start`
# the same hash when the session began. Databases from older versions keep their unused columns and tables.
SESSION_COLUMNS = [
    ("hat", "TEXT"),
    ("verdict", "TEXT"),
    ("verdict_tree", "TEXT"),
    ("plan", "TEXT"),
    ("core_start", "TEXT"),
    ("leftover_accepted", "TEXT"),
    ("terminal_id", "TEXT"),
]
# the records programs other than bin/hw write too
RECORD_TABLES = (
    "CREATE TABLE IF NOT EXISTS reports (id INTEGER PRIMARY KEY, session_id INTEGER NOT NULL, kind TEXT NOT NULL, "
    "text TEXT NOT NULL, pr TEXT, qa TEXT, at TEXT NOT NULL, read_at TEXT)",
    "CREATE TABLE IF NOT EXISTS spend (session_id INTEGER PRIMARY KEY, record TEXT NOT NULL)",
    "CREATE TABLE IF NOT EXISTS suite_passes (id INTEGER PRIMARY KEY AUTOINCREMENT, tree TEXT NOT NULL UNIQUE, record TEXT NOT NULL)",
)


def ensure_session_schema(conn):
    """Add the columns hat sessions need to the sessions table, a task's `size` to the tasks table (TASK_SIZES), and the one answers need to the questions table
    (`delivered_at`: when the session that asked was given the answer; empty while it has not read it; `answered_by`:
    whose answer it is); and create RECORD_TABLES. Idempotent."""
    for table in RECORD_TABLES:
        conn.execute(table)
    cols = {r[1] for r in conn.execute("PRAGMA table_info(sessions)")}
    for col, decl in SESSION_COLUMNS if cols else []:  # no sessions table yet: bin/hw creates it, then calls us again
        if col not in cols:
            conn.execute(f"ALTER TABLE sessions ADD COLUMN {col} {decl}")
    tasks = {r[1] for r in conn.execute("PRAGMA table_info(tasks)")}
    if tasks and "size" not in tasks:  # a task from before the four steps has none: it keeps the flow it started in
        conn.execute("ALTER TABLE tasks ADD COLUMN size TEXT")
    asked = {r[1] for r in conn.execute("PRAGMA table_info(questions)")}
    if asked and "delivered_at" not in asked:
        conn.execute("ALTER TABLE questions ADD COLUMN delivered_at TEXT")
        conn.execute("UPDATE questions SET delivered_at=answered_at WHERE status='answered'")  # answered before answers were tracked: given then
    if asked and "answered_by" not in asked:  # NULL: the user's answer; HERDWRIGHT_ANSWER: Herdwright's own (T477)
        conn.execute("ALTER TABLE questions ADD COLUMN answered_by TEXT")


def take_answers(conn, sid, stamp):
    """The user's answers to session `sid`'s questions that it has not been given yet, each claimed for the caller (the
    worker reading them, or the watcher about to prompt it) in the same step, so no answer is given twice: rows of
    (id, question, answer). The caller commits."""
    rows = conn.execute(
        "SELECT id, question, answer, answered_by FROM questions WHERE session_id=? AND status='answered' AND delivered_at IS NULL ORDER BY id", (sid,)
    ).fetchall()
    return [r for r in rows if conn.execute("UPDATE questions SET delivered_at=? WHERE id=? AND delivered_at IS NULL", (stamp, r["id"])).rowcount]


def task_answers(conn, task_id, sid):
    """The user's answers to questions that sessions on task `task_id` before session `sid` asked (all of them when
    `sid` is None: a session not yet recorded), oldest first: rows of (id, session_id, question, answer). Read only:
    nothing is marked given."""
    return conn.execute(
        "SELECT id, session_id, question, answer, answered_by FROM questions WHERE task_id=? AND (? IS NULL OR session_id < ?) "
        "AND status='answered' ORDER BY id",
        (task_id, sid, sid),
    ).fetchall()


def stop_guard_asked_path(profile=None):
    """Touched by the stop-guard hook when it asks the coordinator to arm the watcher: bin/hw-pretool then lets it run
    `bin/hw watch` once (T477 D1), which it refuses otherwise, the hooks having one running by themselves."""
    return (profile or PROFILE_DIR) / ".cache" / "stop-guard-asked.stamp"


HERDWRIGHT_ANSWER = "herdwright"  # questions.answered_by of an answer Herdwright gave itself (T477 D3)


def answerer(q, by=None):
    """Who answered `q`, as a worker is told: `by` when given (an answer not recorded yet), else its record."""
    by = by or (q["answered_by"] if "answered_by" in q.keys() else None)
    return "Herdwright" if by == HERDWRIGHT_ANSWER else "the user"


def answer_line(q, answer=None, by=None):
    """How an answer is handed to the worker that asked: who gave it, its question's id and first line, then the answer
    verbatim."""
    return f"Answer from {answerer(q, by)} to your question Q{q['id']} ({q['question'].splitlines()[0][:120]}): {q['answer'] if answer is None else answer}"


# AI-DLC: a repository runs on the five lifecycle skills wherever all five are installed, at user level or in the
# repository; its hats then follow them in place of Herdwright's overlapping skills (hwemployee.AIDLC_HAT_SKILLS).
AIDLC_SKILLS = ("plan-change", "implement-change", "review-change", "verify-change", "maintain-context")
USER_SKILLS = Path.home() / ".claude" / "skills"  # OpenCode reads Claude Code's user-level skills too, so one folder serves both runtimes
REPO_SKILL_FOLDERS = (".claude/skills", ".opencode/skills", ".agents/skills")
AIDLC_CONTEXT = "ai-workspace/context"  # the repository's context, which an AI-DLC plan session may write with its plan


def plan_session_writes(plan, worktree):
    """What a plan session may leave in its worktree, relative to it: an AI-DLC change folder plan there and the
    repository's context; nothing for a plan in the profile."""
    plan, worktree = Path(plan) if plan else None, Path(worktree)
    if not plan or worktree not in plan.parents:
        return []
    return [str(plan.relative_to(worktree)), AIDLC_CONTEXT]


def aidlc_skills(worktree):
    """{skill: its SKILL.md} for the five AI-DLC skills when every one is installed, each from the first of the
    user-level folder and the repository's skill folders that has it (the user-level copy is the one Claude Code loads),
    or None: the repository is not AI-DLC and Herdwright's own skills apply."""
    folders = [USER_SKILLS, *(Path(worktree) / f for f in REPO_SKILL_FOLDERS)] if worktree else [USER_SKILLS]
    found = {name: next((d / name / "SKILL.md" for d in folders if (d / name / "SKILL.md").is_file()), None) for name in AIDLC_SKILLS}
    return found if all(found.values()) else None


PROFILE_ENTRY = "profile"  # the top-level directory holding a profile inside a Herdwright checkout
CORE_MARKER = "profile.template"  # present in a Herdwright checkout only


CHANGE_FOLDERS = "ai-workspace/changes"  # a change's plan and reports (the lifecycle skills' folder)
PLAN_FILE_KINDS = (".md", ".png")  # what such a folder holds that nothing runs; any other file there is code


def own_store(worktree, tmp):
    """(environment, the checkout's index file): git run with it reads the checkout's objects but writes its index and
    new objects under `tmp`, so the checkout's stay as they are. None when the worktree is not a git checkout."""
    index, objects = (git(worktree, "rev-parse", "--path-format=absolute", "--git-path", name) for name in ("index", "objects"))
    if not (index.ok and objects.ok):
        return None
    env = os.environ | {
        "GIT_INDEX_FILE": str(Path(tmp) / "index"),
        "GIT_OBJECT_DIRECTORY": str(Path(tmp) / "objects"),
        "GIT_ALTERNATE_OBJECT_DIRECTORIES": objects.stdout.strip(),
    }
    Path(env["GIT_OBJECT_DIRECTORY"]).mkdir()
    return env, Path(index.stdout.strip())


def core_tree(worktree, rev="HEAD"):
    """A hash of what `rev` holds apart from the profile and the plan files: a verdict and a suite run are about this, not
    about the commit, so a commit that touches only those keeps them and any other change replaces them. Plan files are
    the PLAN_FILE_KINDS under CHANGE_FOLDERS, left out in any repository; `profile/` is left out in a Herdwright checkout
    (it has profile.template/). The hash of a repository with neither is its tree id. None when the worktree is not a git
    checkout."""
    found = git(worktree, "ls-tree", "-r", "-z", "--name-only", rev, "--", CHANGE_FOLDERS)
    if not found.ok:
        return None
    plan_files = [path for path in found.stdout.split("\0") if path.endswith(PLAN_FILE_KINDS)]
    with tempfile.TemporaryDirectory() as tmp:
        env, tree = None, f"{rev}^{{tree}}"
        if plan_files:
            store = own_store(worktree, tmp)
            if store is None:
                return None
            env = store[0]
            removed = "".join(f"{path}\0" for path in plan_files)  # on standard input: there is no limit to how many
            for args in (["read-tree", rev], ["update-index", "--force-remove", "-z", "--stdin"], ["write-tree"]):
                done = run_bounded(["git", "-C", str(worktree), *args], env=env, input=removed)
                if not done.ok:
                    return None
            tree = done.stdout.strip()
        found, listing = (run_bounded(["git", "-C", str(worktree), *args, tree], env=env) for args in (["rev-parse"], ["ls-tree"]))
    if not (found.ok and listing.ok):
        return None
    tree = found.stdout.strip()
    lines = listing.stdout.splitlines()
    if CORE_MARKER not in {ln.split("\t", 1)[1] for ln in lines if "\t" in ln}:
        return tree
    kept = [ln for ln in lines if ln.split("\t", 1)[-1] != PROFILE_ENTRY]
    return hashlib.sha256("\n".join(kept).encode()).hexdigest()


def is_herdwright_checkout(folder):
    """Whether `folder` is in a Herdwright checkout: it or a folder above it holds `profile.template/` (CORE_MARKER)."""
    path = Path(folder).resolve()
    return any((p / CORE_MARKER).is_dir() for p in (path, *path.parents))


def session_scratch(conn, worktree):
    """The scratch folders of the sessions recorded on `worktree`: an in-place project holds them all in one
    checkout. A closed session's folder is among them while it is there (`close` keeps one that holds unique work,
    and no longer records one it removed)."""
    return [r["scratch"] for r in conn.execute("SELECT scratch FROM sessions WHERE worktree=? AND scratch IS NOT NULL", (str(worktree),))]


# Folders a test run or a linter leaves behind. A project's `.gitignore` usually names them; one that does not must
# not stall a task on them. NO_BYTECODE keeps Python from writing the first one at all.
CACHE_FOLDERS = ("__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache")
NO_BYTECODE = {"PYTHONDONTWRITEBYTECODE": "1"}


def uncommitted(worktree):
    """The worktree's uncommitted changes and untracked files as git's short status lists them, (code, path), a
    folder with no tracked file in it as one path that ends in `/` (pinned: the user's `status.showUntrackedFiles`
    may say otherwise)."""
    out = git(worktree, "status", "--porcelain", "-z", "--untracked-files=normal").stdout.split("\0")
    entries, skip = [], False
    for entry in out:
        if skip or not entry:  # the second path of a rename
            skip = False
            continue
        entries.append((entry[:2], entry[3:]))
        skip = "R" in entry[:2] or "C" in entry[:2]  # staged, or seen in the worktree only
    return entries


def is_cache_leftover(code, path):
    """Whether an entry of `uncommitted` is a cache folder (CACHE_FOLDERS) that holds no tracked file: a leftover, not
    work. A tracked file in a folder of such a name is code like any other."""
    return code == "??" and path.endswith("/") and Path(path).name in CACHE_FOLDERS


def cache_leftovers(worktree):
    """The cache folders in the worktree that are leftovers (is_cache_leftover)."""
    return [path for code, path in uncommitted(worktree) if is_cache_leftover(code, path)]


def left_out_entries(worktree, scratch=()):
    """The entries at the worktree's top that are not its code: the profile and the folders `scratch` that lie there."""
    return [PROFILE_ENTRY, *sorted({Path(d).name for d in scratch if Path(d).parent == Path(worktree)})]


def changes(worktree, left_out=()):
    """The paths of the worktree's uncommitted changes and untracked files that are work: the cache leftovers left
    out, and what lies under the top entries `left_out` (for a plan session: left_out_entries, as `worktree_state`
    compares; for a worktree about to be removed: nothing, all of it would be lost)."""
    return [path for code, path in uncommitted(worktree) if not is_cache_leftover(code, path) and Path(path).parts[0] not in left_out]


def worktree_state(worktree, scratch=(), without=()):
    """A hash of what lies in the worktree apart from the profile, committed or not: `core_tree` of HEAD with every
    uncommitted change and untracked file (ignored files excepted, the cache folders test runs leave behind, see
    `cache_leftovers`, and the folders `scratch` at its top: the scratch
    folders of the sessions recorded on it, see `session_scratch`; a folder merely named like one is not left out; and
    the paths `without`, as if they were not there). A
    plan session is held to it, because it writes the plan file only. The tree is written from a copy of the index
    into an object store of its own, so the checkout's index and objects stay as they are. None when the worktree is
    not a git checkout."""
    head = core_tree(worktree)
    if head is None:
        return None
    with tempfile.TemporaryDirectory() as tmp:
        store = own_store(worktree, tmp)
        if store is None:
            return None
        env, index = store
        if index.is_file():
            shutil.copy2(index, env["GIT_INDEX_FILE"])
        added = run_bounded(
            [
                "git",
                "-C",
                str(worktree),
                "add",
                "-A",
                "--",
                ".",
                *[f":(exclude){name}" for name in left_out_entries(worktree, scratch)],
                *[f":(exclude,literal){path.rstrip('/')}" for path in [*cache_leftovers(worktree), *without]],
            ],
            env=env,
        )
        tree = run_bounded(["git", "-C", str(worktree), "write-tree"], env=env)
    if not (added.ok and tree.ok):
        return None
    return hashlib.sha256(f"{head}\n{tree.stdout.strip()}".encode()).hexdigest()


SECRET_PATTERNS = [
    ("private key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("AWS access key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("GitHub token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b")),
    ("Slack token", re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}")),
    ("Atlassian token", re.compile(r"\bATATT[A-Za-z0-9_=-]{10,}")),
    ("API key", re.compile(r"\bsk-[A-Za-z0-9_-]{20,}")),
    ("JWT", re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}")),
    ("bearer token", re.compile(r"\bBearer\s+[A-Za-z0-9._~+/=-]{16,}", re.I)),
    (
        "credential assignment",
        re.compile(
            r"\b(?:password|passwd|pwd|secret|token|api[_-]?key|access[_-]?key)\b"
            r"[\"']?\s*[:=]\s*[\"']?[^\s\"',;]{6,}",
            re.I,
        ),
    ),
]


def find_secret(text):
    """Name of the first secret-looking pattern in text, else None. Credentials are never stored or sent."""
    for name, pattern in SECRET_PATTERNS:
        if pattern.search(text):
            return name
    return None


def emit(data, as_json, render):
    """Print data as JSON, or render(data) -> lines as capped text."""
    if as_json:
        print(json.dumps(data, indent=2, sort_keys=True))
    else:
        print("\n".join(render(data)))


def parse_plan_steps(text):
    """The plan file's checklist: [{'n': int, 'numbered': bool, 'done': bool, 'text': str, 'line': str, 'box': int,
    'end': int}], in order. `n` is the step's own leading "N." or, without one, its 1-based position; `box` is the offset
    of the character between the brackets and `end` that of the line's end."""
    steps = []
    for m in re.finditer(r"^\s*- \[([ xX])\]\s*(.*)$", text, re.M):
        body = m.group(2)
        n = re.match(r"(\d+)\.", body)
        steps.append(
            {
                "n": int(n.group(1)) if n else len(steps) + 1,
                "numbered": bool(n),
                "done": m.group(1) != " ",
                "text": body,
                "line": m.group(0),
                "box": m.start(1),
                "end": m.end(),
            }
        )
    return steps


# A step is exempt from the completion gate when what it does is merge, push or raise a PR: those happen after review
# and QA. Say so explicitly with the marker `[after-review]` in the step's title, or start the title
# with the action itself ("Merge the branch", "Push to origin", "Raise a draft PR against main"). A bare word anywhere
# in the title ("Push notification handler", "Implement merge logic") never exempts a step.
AFTER_REVIEW_MARKER = "[after-review]"
EXEMPT_STEP = re.compile(
    r"^(?:(?:merge|push)\s+(?:the\s+|this\s+|my\s+)?(?:branch|main|master|commits?|changes|work|prs?|pull\s+requests?|to\s+(?:origin|remote|main))"
    r"|push\s+`[^`]*`"
    r"|push\s+and\s+(?:raise|open|create)\s+(?:an?\s+|the\s+)?(?:draft\s+)?(?:prs?|pull\s+requests?)"
    r"|(?:rais(?:e|es)|open|creat(?:e|es)|fil(?:e|es)|submit)\s+(?:an?\s+|the\s+|my\s+)?(?:draft\s+|ready\s+)?(?:prs?|pull\s+requests?))"
    r"(?=\s*$|\s*[.:;,(\u2014\u2013-]|\s+(?:against|to|for|on|with|from|once|after|then|vs|and)\b)",
    re.I,
)
# A tick that covers several steps at once: "1-5 done", "steps 2 to 4", "all done".
CATCH_ALL_STEP = re.compile(r"^(?:\d+\s*(?:-|\u2013|\u2014|to|\.\.)\s*\d+\b|steps?\s+\d+\s*(?:-|\u2013|\u2014|to|,|and|&)\s*\d+\b|all\b[^.]*\bdone\b)", re.I)
# The step a worker can only tick by finishing: `hw-employee finish` ticks it itself. It is exactly the line the brief
# template writes as the plan's last step, `- [ ] Run hw-employee finish and report (HW:DONE)` (backticks, a leading
# "N." and a trailing "done when ..." or "~time" are ignored); any other wording is an ordinary step.
FINISH_STEP_TITLE = "run hw-employee finish and report (hw:done)"


def step_title(step):
    return re.split(r"done when", step["text"], maxsplit=1, flags=re.I)[0]


def step_label(step):
    return re.sub(r"^\d+\.\s*", "", step_title(step)).strip(" .:\u2014\u2013-")[:60]


def step_exempt(step):
    title = re.sub(r"^\d+\.\s*", "", step_title(step)).strip(" .:")  # the whole title: step_label cuts it for display
    return AFTER_REVIEW_MARKER in title.lower() or bool(EXEMPT_STEP.match(title.lstrip("*_` ")))


def step_catch_all(step):
    return bool(CATCH_ALL_STEP.match(re.sub(r"^\d+\.\s*", "", step["text"])))


def plan_open(steps):
    """(blocking, exempt): the unticked steps that must be done before review/QA, and the unticked merge/push/raise-PR
    steps that wait until after. A catch-all tick never counts as done."""
    open_ = [s for s in steps if not s["done"] or step_catch_all(s)]
    return [s for s in open_ if not step_exempt(s)], [s for s in open_ if step_exempt(s)]


def plan_steps_full(text):
    """parse_plan_steps, each step with `full`: its line and the indented lines that continue it, up to the next
    checklist item, heading or paragraph."""
    steps = parse_plan_steps(text)
    for st, nxt in zip(steps, steps[1:] + [None]):
        start = text.index(st["line"])
        end = text.index(nxt["line"], start + 1) if nxt else len(text)
        st["full"] = re.split(r"\n#{1,6} |\n\n\S", text[start:end])[0]
    return steps


DONE_WHEN = re.compile(r"done when", re.I)
VERIFY = re.compile(r"\bVerify:\s*\S")  # how an AI-DLC plan's step says when it is done
# "~40 min", "(40 min)", "~2 h", "1.5 hours": the brief asks only for "a rough time", so the "~" is optional. A step's
# text may name other times ("cache for 24 h"): a "~" estimate wins, else the last one (the estimate ends the line).
ESTIMATE = re.compile(r"(~\s*)?\b(\d+(?:\.\d+)?)\s*(min|mins|minutes?|m|h|hr|hrs|hours?)\b", re.I)


def estimate_minutes(text):
    found = list(ESTIMATE.finditer(text))
    if not found:
        return None
    m = next((m for m in found if m.group(1)), found[-1])
    n = float(m.group(2))
    return int(n * 60) if m.group(3).lower().startswith("h") else int(n)


def plan_lint(steps, aidlc=False):
    """What is wrong with the structure of a plan's steps (`plan_steps_full`), empty when nothing is: numbered in
    order and once, a "done when" (an AI-DLC plan's `Verify:` too) and a time estimate on each, no catch-all tick."""
    problems = []
    if not steps:
        return ["no checklist steps found ('- [ ] 1. ...')"]
    seen = set()
    first = steps[0]["n"]  # plans may start at 0 or 1
    for i, st in enumerate(steps, first):
        # the brief's fixed last line, which hw-employee finish ticks; a fix round adds its steps below the ticked one
        fixed_last = is_finish_step(st) and (st is steps[-1] or st["done"])
        if st["n"] in seen:
            problems.append(f"step {st['n']}: duplicate number")
        seen.add(st["n"])
        if st["n"] != i:
            problems.append(f"step {st['n']}: out of order (expected {i})")
        if aidlc and not (DONE_WHEN.search(st["full"]) or VERIFY.search(st["full"])) and not fixed_last:
            problems.append(f"step {st['n']}: no 'Verify:' or 'done when'")
        elif not aidlc and not DONE_WHEN.search(st["full"]) and not fixed_last:
            problems.append(f"step {st['n']}: no 'Done when'")
        if step_catch_all(st):
            problems.append(f"step {st['n']}: a catch-all tick ('1-5 done'): one checklist line per step, each with its own 'Done when'")
        if estimate_minutes(st["full"]) is None and not fixed_last:
            problems.append(f"step {st['n']}: no time estimate (like '~40 min')")
    return problems


# What a test-first plan holds before its steps (templates/skills/plan-change): the behaviour to protect with
# the test that pins each, and the new test per requirement. A plan with the first of them is held to all of this.
PLAN_TEST_SECTIONS = ("Existing behaviour to protect", "New tests")
STEP_TESTS = re.compile(r"\bTests:\s*\S", re.I)
STEP_EVIDENCE = re.compile(r"\bEvidence:\s*\S", re.I)


RULES_SCOPE_MARKERS = re.compile(r"^(## [^\n]*\n)(?:<!-- hats: ([^>]*?) -->\n)?(?:<!-- not in: ([^>]*?) -->\n)?", re.M)


def profile_rules_for(hat, text, repo=None):
    """The profile's rules.md as a session of `hat` on `repo` loads it. A `## ` section may open with
    `<!-- hats: build qa -->` (only those hats load it, T350), then `<!-- not in: api web -->` (not loaded on those
    repositories, T539); the marker lines never reach a worker, and an unmarked section is for every session."""
    kept = []
    for section in re.split(r"(?m)^(?=## )", text):
        marked = RULES_SCOPE_MARKERS.match(section)
        hats, not_in = (marked.group(2), marked.group(3)) if marked else (None, None)
        if (hats is None or hat in hats.split()) and (not_in is None or repo not in not_in.split()):
            kept.append(section)
    return RULES_SCOPE_MARKERS.sub(r"\1", "".join(kept))


def plan_section(text, title):
    """The body of the plan's `## <title>` section, or None when it has no such heading."""
    m = re.search(rf"^#{{2,4}}\s+{re.escape(title)}[ \t]*$(.*?)(?=^#{{1,4}}\s|\Z)", text, re.M | re.S | re.I)
    return m.group(1) if m else None


def section_rows(body):
    """The lines of a section that say something: not blank, not a table's header or rule, not a template's `<…>` note."""
    lines = [l.strip() for l in body.splitlines() if l.strip()]
    table_head = {i for i, l in enumerate(lines[:-1]) if re.fullmatch(r"\|?[\s:|-]+\|?", lines[i + 1]) and "-" in lines[i + 1]}
    return [l for i, l in enumerate(lines) if i not in table_head and i - 1 not in table_head and not re.fullmatch(r"<[^>]*>?|[^<]*>", l)]


def is_test_first_plan(text):
    return plan_section(text, PLAN_TEST_SECTIONS[0]) is not None


# An AI-DLC plan (the plan-change skill's template) keeps its tests in its stories: each scenario names its `Test:`,
# and the behaviour to protect is a table of its own; its steps say `Verify:` and carry no finish line.
AIDLC_STORIES = "User stories and tests"
SCENARIO = re.compile(r"^[ \t]*Scenario:[ \t]*(.+)$", re.M)
SCENARIO_TEST = re.compile(r"^[ \t]*Test:[ \t]*(\S.*)$", re.M)


def is_aidlc_plan(text):
    return plan_section(text, AIDLC_STORIES) is not None and plan_section(text, PLAN_TEST_SECTIONS[1]) is None


def plan_scenarios(text):
    """[(name, its lines)] of the scenarios in an AI-DLC plan's `## User stories and tests`, in order."""
    part = re.search(rf"^##[ \t]+{AIDLC_STORIES}[ \t]*$(.*?)(?=^##[ \t]|\Z)", text, re.M | re.S | re.I)
    body = part.group(1) if part else ""
    found = list(SCENARIO.finditer(body))
    ends = [m.start() for m in found[1:]] + [len(body)]
    return [(m.group(1).strip(), re.split(r"^#", body[m.start() : end], maxsplit=1, flags=re.M)[0]) for m, end in zip(found, ends)]


def aidlc_plan_problems(text):
    """Why an AI-DLC plan is not one a build can follow (empty: it is): a scenario at least, each naming its test,
    the behaviour to protect listed, well-formed steps (`plan_lint`) and evidence on each tick."""
    scenarios, steps = plan_scenarios(text), plan_steps_full(text)
    problems = section_problems(text, PLAN_TEST_SECTIONS[:1])
    problems += [] if scenarios else [f"no scenario in '## {AIDLC_STORIES}': one per requirement, each with its 'Test:'"]
    problems += [f"scenario '{name}' names no 'Test:'" for name, lines in scenarios if not SCENARIO_TEST.search(lines)]
    return problems + plan_lint(steps, aidlc=True) + unevidenced_ticks(steps)


def plan_check_problems(text):
    """Why a plan file is not a test-first plan a build can follow (empty: it is): each test section is there and says
    something ("None: the repository has no tests" says something), its steps are well formed (`plan_lint`), every
    step but the merge/push/raise-PR ones and the finish line names its tests (`Tests: …`, or `Tests: none`), and
    every ticked one says where its evidence is (`Evidence: <test name or commit>`), so a later session does not redo
    it to find out. An AI-DLC plan is held to its own shape (`aidlc_plan_problems`). The one check of a plan:
    `hw-plan check`, a plan session's `finish` and `bin/hw plan check`."""
    if is_aidlc_plan(text):
        return aidlc_plan_problems(text)
    problems = section_problems(text, PLAN_TEST_SECTIONS)
    steps = plan_steps_full(text)
    problems += plan_lint(steps)
    for st in steps:
        if step_exempt(st) or is_finish_step(st):
            continue
        if not STEP_TESTS.search(st["full"]):
            problems.append(f"step {st['n']}: names no tests ('Tests: <names>', or 'Tests: none' where the repository has none)")
        if st["done"] and not STEP_EVIDENCE.search(st["full"]):
            problems.append(f"step {st['n']}: ticked without 'Evidence: <test name or commit>'")
    return problems


def section_problems(text, titles):
    """Each `## <title>` of `titles` that the plan lacks or leaves empty."""
    problems = []
    for title in titles:
        body = plan_section(text, title)
        if body is None:
            problems.append(f"no section '## {title}'")
        elif not section_rows(body):
            problems.append(f"section '## {title}' is empty: list its rows, or say \"None\" and why")
    return problems


def unevidenced_ticks(steps):
    """A problem for each ticked step (not the finish line) that does not say where its evidence is."""
    return [
        f"step {st['n']}: ticked without 'Evidence: <test name or commit>'"
        for st in steps
        if st["done"] and not is_finish_step(st) and not STEP_EVIDENCE.search(st["full"])
    ]


ANALYST_HAT = "analyst"  # answers questions by reading and ends in a report: changes no code, lands nothing
# What an analyst's plan holds before its steps (templates/hats/analyst/skills/analysis): no tests, nothing is built.
ANALYSIS_PLAN_SECTIONS = ("Questions", "Sources", "Evidence", "Out of scope")
NOT_ESTABLISHED = re.compile(r"^#{2,4}\s+Not established\b", re.M | re.I)


def analysis_plan_problems(text):
    """Why a plan file is not an analyst's plan (empty: it is): each of ANALYSIS_PLAN_SECTIONS says something, its
    steps are well formed (`plan_lint`, which refuses a catch-all tick) and every ticked one says where its evidence
    is. `hw-plan check --hat analyst` and an analyst's `finish`."""
    steps = plan_steps_full(text)
    return section_problems(text, ANALYSIS_PLAN_SECTIONS) + plan_lint(steps) + unevidenced_ticks(steps)


def report_problems(path):
    """Why an analyst's report is not one to hand over (empty: it is): it exists, says something and has a
    `## Not established` section."""
    if path is None:
        return ["its brief names no report ('## Report' with '- Report: `<file>`')"]
    path = Path(path)
    if not path.is_file():
        return [f"report {path} does not exist"]
    text = path.read_text()
    if not text.strip():
        return [f"report {path} is empty"]
    unfenced = re.sub(r"^(```|~~~).*?^\1[^\n]*$", "", text, flags=re.M | re.S)  # a quoted template is no section
    return [] if NOT_ESTABLISHED.search(unfenced) else [f"report {path} has no '## Not established' section: say what you could not settle"]


def first_open_step(steps):
    """The first step a build still has to do (never a merge/push/raise-PR step or the finish line), or None."""
    return next((s for s in plan_open(steps)[0] if not is_finish_step(s)), None)


CHANGE_FOLDER_PLAN = r"ai-workspace/changes/[^/`\s]+/plan\.md"  # an AI-DLC change's plan, relative to its worktree


def brief_plan_file(brief_text):
    """The plan file a brief tells its worker to write (the first `...-plan.md`, or AI-DLC change folder plan
    `ai-workspace/changes/<change>/plan.md`, in its '## Plan' section), or None. The second is relative to the worktree."""
    section = re.search(r"^## Plan\b(.*?)(?=^## |\Z)", brief_text, re.M | re.S)
    m = re.search(rf"`([^`\s]+-plan\.md|{CHANGE_FOLDER_PLAN})`", section.group(1)) if section else None
    return Path(m.group(1)) if m else None


def brief_field(brief_text, section, label):
    """The path in the brief's `## <section>` line `- <label>: `<path>``, or None. A relative path is the profile's."""
    body = re.search(rf"^## {re.escape(section)}\b(.*?)(?=^## |\Z)", brief_text, re.M | re.S)
    m = re.search(rf"^\s*-\s*{re.escape(label)}:\s*`([^`\n]+)`", body.group(1), re.M) if body else None
    return PROFILE_DIR / Path(m.group(1).strip()).expanduser() if m else None


def brief_report_file(brief_text):
    """The report an analyst's brief tells it to write (`## Report`, `- Report: `<file>``), or None."""
    return brief_field(brief_text, "Report", "Report")


def brief_evidence_folder(brief_text):
    """The folder an analyst's brief gives it for evidence (`## Report`, `- Evidence folder: `<folder>``), or None."""
    return brief_field(brief_text, "Report", "Evidence folder")


READER_PLAN = re.compile(r"T\d+-(review|qa)-S\d+-plan\.md")  # the file name `reader_plan_name` builds


def reader_plan_name(hat, task_id, sid):
    """A review's or QA's own plan file name, named like its findings: two readers on one task never share a plan."""
    return f"T{task_id}-{hat}-S{sid}-plan.md"


PLAN_HAT = "plan"  # writes the plan a build follows, and nothing else
# How much of the four steps (plan, build, qa, review) a task runs: `normal` all four, `small` without the plan
# session (its build writes the plan itself). A task with no size is from before the four steps and runs as small.
TASK_SIZES = ("normal", "small")


def plan_approval():
    """Whether the user asked to approve each plan before its build starts (`bin/hw configure --plan-approval on`)."""
    return settings().get("plan_approval") is True


# The standing go-aheads: what the user approved once for every task, each on unless settings.json holds false for it
# (`bin/hw configure --auto-merge|--auto-plan-approval|--core-sync-after-merge on|off`).
def auto_merge_on():
    """Whether the conductor merges a task's branch into Herdwright's checkout once its review and QA are clean."""
    return settings().get("auto_merge") is not False


def auto_plan_approval_on():
    """Whether `plan check <T> ok` also approves a plan that leaves no product, design or business decision open."""
    return settings().get("auto_plan_approval") is not False


def core_sync_after_merge_on():
    """Whether the conductor carries the core commits of its merge to the local main (`hw-core-sync --apply`, no push)."""
    return settings().get("core_sync_after_merge") is not False


def task_size(conn, task_id):
    """The task's size (TASK_SIZES), or None for a task from before the four steps."""
    task = conn.execute("SELECT size FROM tasks WHERE id=?", (task_id,)).fetchone()
    return task["size"] if task else None


def finish_event_text(sid, hat, verdict=None):
    """The text of a session's `finish` event, as `hw-employee finish` writes it and `written_plans` finds it."""
    return f"S{sid} {hat}" + (f" {verdict}" if verdict else "")


# A blocker in a findings draft: a list item tagged `[blocker]` (as `hw-review check-draft` reads a finding), or a QA
# report's case whose result is fail or blocked (as `hw-qa report-check` reads a case)
BLOCKER_ITEM = re.compile(r"^\s*(?:[-*]|\d+[.)])\s*\[\s*blocker\s*\]\s*(.*)$", re.I | re.M)
QA_CASE = re.compile(r"^###\s+\d+\.\s*(.*)$", re.M)
QA_CASE_OPEN = re.compile(r"^\s*(?:[-*]\s*)?(?:\*\*)?Result(?:\*\*)?\s*:\s*[`*]*(?:fail|blocked)\b", re.I | re.M)


def findings_blockers(text):
    """The blockers of a findings draft, in file order: the first line of each, without its tag or case number."""
    found = [(m.start(), m.group(1)) for m in BLOCKER_ITEM.finditer(text)]
    heads = list(QA_CASE.finditer(text))
    for head, nxt in zip(heads, heads[1:] + [None]):
        body = re.split(r"^##\s", text[head.end() : nxt.start() if nxt else len(text)], flags=re.M)[0]
        if QA_CASE_OPEN.search(body):
            found.append((head.start(), head.group(1)))
    return [line.strip() for _, line in sorted(found)]


def finish_ran(conn, sid):
    """Whether session `sid` has run `hw-employee finish` (its `finish` event; `finish` refuses an incomplete plan)."""
    return bool(conn.execute("SELECT 1 FROM events WHERE kind='finish' AND text LIKE ?", (f"S{sid} %",)).fetchone())


def written_plans(conn, task_id):
    """The task's plans that a plan session finished, latest first: per plan file the `sessions` row (a dict) of the
    latest plan session that wrote it, with `finished`, the id of its `finish` event. A task has one per brief."""
    latest = {}
    for s in conn.execute("SELECT * FROM sessions WHERE task_id=? AND hat=?", (task_id, PLAN_HAT)).fetchall():
        done = conn.execute(
            "SELECT MAX(id) FROM events WHERE task_id=? AND kind='finish' AND text=?", (task_id, finish_event_text(s["id"], PLAN_HAT))
        ).fetchone()[0]
        if done and (s["plan"] not in latest or done > latest[s["plan"]]["finished"]):
            latest[s["plan"]] = dict(s) | {"finished": done}
    return sorted(latest.values(), key=lambda s: -s["finished"])


def plan_event_text(plan, said):
    """The text of a `plan-check` or `plan-approve` event: it begins with the plan file it is about."""
    return f"{Path(plan).name} {said}"


def plan_recorded(conn, task_id, planned, kind):
    """Whether a `kind` event (`plan-check`, `plan-approve`) about the plan `planned` (a `written_plans` entry) was
    recorded after its plan session finished it."""
    return plan_record(conn, task_id, planned, kind) is not None


def plan_record(conn, task_id, planned, kind):
    """The latest `kind` event (ts, text) about the plan `planned` recorded after its plan session finished it, or None."""
    return next(
        (
            r
            for r in conn.execute("SELECT ts, text FROM events WHERE task_id=? AND kind=? AND id>? ORDER BY id DESC", (task_id, kind, planned["finished"]))
            if r["text"].startswith(plan_event_text(planned["plan"], ""))
        ),
        None,
    )


def plan_records_line(conn, task_id, plan):
    """What a build's first prompt says of its plan's recorded check and approval (T477), so it cites them instead of
    asking: "" when no finished plan session wrote `plan` or it has no check."""
    planned = next((s for s in written_plans(conn, task_id) if session_plan(s) == Path(plan)), None)
    check = planned and plan_record(conn, task_id, planned, "plan-check")
    if not check:
        return ""
    checked = f'checked ({check["ts"]}: "{check["text"]}")'
    if approve := plan_record(conn, task_id, planned, "plan-approve"):
        return (
            f'Its plan is on record as {checked} and approved ({approve["ts"]}: "{approve["text"]}"): an AI-DLC '
            "plan's `Status: approved on <date>` cites both. "
        )
    if not plan_approval():
        return (
            f"Its plan is on record as {checked}; plan approval is off, so it needs no approval: an AI-DLC plan's "
            "`Status: approved on <date>` cites the check. "
        )
    return ""


def build_wait_problem(conn, task_id, plan):
    """Why a build may not start on `plan` (the plan file it will follow) yet, or None: on a `normal` task a plan
    session must have finished on that file, then Herdwright recorded its check of that plan against the brief, then
    the user approved it when they switched approval on. The check and the approval of another plan of the task (a
    task may have a brief per repository) do not count, nor do those from before the plan was last written."""
    if task_size(conn, task_id) != "normal":
        return None
    plans = written_plans(conn, task_id)
    planned = next((s for s in plans if session_plan(s) == Path(plan)), None)
    if not planned:
        return (
            f"no plan session has finished on T{task_id} for {Path(plan).name}: spawn one with hat={PLAN_HAT} first. "
            f"A small task skips it (`bin/hw task set T{task_id} size=small`): its build writes the plan itself"
        )
    which = f"T{task_id}" + (f" repo={planned['repo']}" if len(plans) > 1 else "")

    def recorded(kind):
        return plan_recorded(conn, task_id, planned, kind)

    if not recorded("plan-check"):
        return f"the plan {Path(plan).name} of S{planned['id']} has not been checked against the brief: read both, then `bin/hw plan check {which} ok`"
    if plan_approval() and not recorded("plan-approve"):
        return f"plan approval is on and the user has not approved this plan: show it to them, then `bin/hw plan approve {which} \"<their words>\"`"
    return None


AUTHOR_SESSION = "(hat IS NULL OR hat = 'build')"  # a session that implements: the build hat and sessions from before hats existed


def session_plan(s):
    """The session's own plan file (a Path), or None: recorded at spawn from its brief. A row from a DB older than
    sessions.plan has none."""
    return Path(s["plan"]) if "plan" in s.keys() and s["plan"] else None


def read_steps(path):
    try:
        return parse_plan_steps(Path(path).read_text()) if path else []
    except OSError:
        return []


def task_plans(conn, task_id):
    """The plan files that make up a task's progress: those of its build and fix sessions (never review, QA or verify
    plans), oldest first, each once."""
    seen = []
    for r in conn.execute(f"SELECT plan FROM sessions WHERE task_id=? AND external=0 AND {AUTHOR_SESSION} AND plan!='' ORDER BY id", (task_id,)):
        if Path(r[0]) not in seen and Path(r[0]).is_file():
            seen.append(Path(r[0]))
    return seen


def gate_plan(conn, task_id):
    """The plan the completion gate reads: that of the task's latest build or fix session. It was written for the
    whole task (finished steps start ticked), so older plans cannot hold it back."""
    for r in conn.execute(f"SELECT plan FROM sessions WHERE task_id=? AND external=0 AND {AUTHOR_SESSION} AND plan!='' ORDER BY id DESC", (task_id,)):
        if Path(r[0]).is_file():
            return Path(r[0])
    return None


def is_finish_step(step):
    title = re.sub(r"^\d+\.\s*", "", step_title(step)).replace("`", "")
    return re.sub(r"(?:~.*|[\s.:;\u2014\u2013-])+$", "", title).strip().lower() == FINISH_STEP_TITLE


def finish_step(steps):
    """The last step when it is the unticked `Run hw-employee finish and report (HW:DONE)` line, else None."""
    if steps and not steps[-1]["done"] and is_finish_step(steps[-1]):
        return steps[-1]


def open_steps_problem(steps, what, skip=()):
    """Why a plan's steps are not complete enough to hand on, or None. `skip` are steps the caller settles itself."""
    blocking = [s for s in plan_open(steps)[0] if s not in skip]
    if not blocking:
        return None
    shown = "; ".join(f"step {s['n']}" + (" (catch-all tick)" if s["done"] else "") + ": " + step_label(s) for s in blocking[:4])
    more = f" (+{len(blocking) - 4} more)" if len(blocking) > 4 else ""
    return (
        f"{what} has {len(blocking)} step(s) not ticked individually: {shown}{more}. "
        f"Tick each as it is done; only merge/push/raise-PR steps ({AFTER_REVIEW_MARKER} or starting with that action) may stay open"
    )


def plan_gate_problem(conn, task_id):
    """Why the task's build is not complete enough for review/QA, or None. A task of the four steps (it has a size,
    `normal` or `small`) needs a build to read: a written plan is not one. A task from before them with no recorded
    build plan is not gated here (`spawn` demands a plan, `hw-plan lint` checks it); only sessions older than
    sessions.plan lack one."""
    path = gate_plan(conn, task_id)
    if path:
        return open_steps_problem(read_steps(path), f"the build plan of T{task_id} ({path.name})")
    if task_size(conn, task_id):
        return f"no build has run on T{task_id}: spawn one with hat=build first, then review and qa read what it made"
    return None


def session_plan_problem(s, skip_finish=False):
    """Why the session's own plan is not complete, or None; with skip_finish the 'run finish / report' step is left to finish.
    A plan session's plan is complete when it is written as a build can follow it: its steps are the build's to tick."""
    path = session_plan(s)
    if s["hat"] == PLAN_HAT:
        if not (path and path.is_file()):
            return f"S{s['id']} has not written the plan file {path}"
        problems = plan_check_problems(path.read_text())
        return f"S{s['id']}'s plan ({path.name}) is not one a build can follow: " + "; ".join(problems[:6]) if problems else None
    steps = read_steps(path)
    last = finish_step(steps) if skip_finish else None
    return open_steps_problem(steps, f"S{s['id']}'s plan ({path.name})" if path else "", [last] if last else [])


def tick_step(path, step):
    """Tick one step of a plan file in place."""
    text = Path(path).read_text()
    Path(path).write_text(text.replace(step["line"], step["line"].replace("[ ]", "[x]", 1), 1))


def finish_tick_only(worktree, path):
    """Whether the uncommitted change to `path` is only `hw-employee finish` ticking the plan's last line, as
    `tick_step` does: finish ticks it after the build's last commit, so it is no work to keep a worktree for."""
    head = git(worktree, "show", f"HEAD:{path}")
    step = finish_step(parse_plan_steps(head.stdout)) if head.ok else None
    try:
        return bool(step) and (Path(worktree) / path).read_text() == head.stdout.replace(step["line"], step["line"].replace("[ ]", "[x]", 1), 1)
    except (OSError, UnicodeDecodeError):
        return False


def flock_held(path):
    """Whether a live process holds the flock on `path` (made if it is not there)."""
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
    return False


def spawn_lock_path(conn, task_id):
    """Flocked by `bin/hw spawn` from its checks until task `task_id`'s session is recorded, so that another spawn of the
    task is judged against that session; beside the database `conn` is open on."""
    database = Path(conn.execute("PRAGMA database_list").fetchone()[2])
    return database.parent.parent / ".cache" / f"spawn-T{task_id}.lock"


def lock_holder(profile):
    """The session that is this profile's Herdwright, as its lock file names it (None with no lock)."""
    lock = read_json(Path(profile) / ".cache" / "hw.lock", {}) or {}
    return lock.get("agent_session") or lock.get("claude_session") or lock.get("pid")


def ensure_keeper(profile, command=None):
    """Have the keeper of this profile's watcher run (`bin/hw watch --keep`), for its lock holder: `start` and every
    hook of the holder call this. Returns True, or "replaced" when the keeper of an earlier holder was ended for it
    (its watcher ends by itself once it sees the lock is lost). It waits only for that keeper to go."""
    cache = Path(profile) / ".cache"
    path, replaced = cache / "keeper.lock", False
    if flock_held(path):
        record = read_json(path, {})
        if not record or record.get("holder") == lock_holder(profile):  # none written yet: one is starting
            return True
        with contextlib.suppress(OSError, KeyError):
            os.kill(record["pid"], signal.SIGTERM)
        for _ in range(40):
            if not flock_held(path):
                break
            time.sleep(0.05)
        replaced = True
    command = command or [sys.executable, str(HW_HOME / "bin" / "hw"), "watch", "--keep"]
    with open(cache / "watch.log", "a") as log:  # in a session of its own: it outlives the hook that starts it
        subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
    return "replaced" if replaced else True


ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
STYLE = re.compile(r"\x1b\[([0-9;]*)m")


def without_dim(line):
    """The text of a terminal line that is not drawn dim."""
    kept, dim, at = [], False, 0
    for style in STYLE.finditer(line):
        if not dim:
            kept.append(line[at : style.start()])
        at = style.end()
        codes = [int(c) for c in style[1].split(";") if c] or [0]
        while codes:
            code = codes.pop(0)
            if code in (38, 48):  # a colour, and the numbers that are part of it
                del codes[: 4 if codes[:1] == [2] else 2]
            elif code in (0, 2, 22):
                dim = code == 2
    if not dim:
        kept.append(line[at:])
    return ANSI.sub("", "".join(kept))


def _claude_box(screen):
    """The lines of Claude Code's input box (between its two rules), dim suggestion text taken out; [] with no box."""
    lines = screen.split("\n")
    rules = [i for i, line in enumerate(lines) if ANSI.sub("", line).startswith("───")]
    return [without_dim(line).strip() for line in lines[rules[-2] + 1 : rules[-1]]] if len(rules) >= 2 else []


def input_box_text(screen, runtime):
    """What a worker's input box holds on a `herdr agent read --format ansi` screen, without any whitespace (wrapping
    does not then matter); None when no box is drawn. A long paste shows only as a `[Pasted …]` mark."""
    if runtime == "claude":
        box = _claude_box(screen)
        return "".join("".join(box).split())[1:] if box and box[0].startswith("❯") else None
    lines = [ANSI.sub("", line).strip() for line in screen.split("\n")]  # OpenCode: barred lines over a `╹▀` ruler
    start = end = max((i for i, line in enumerate(lines) if line.startswith("╹▀")), default=0)
    while start and lines[start - 1].startswith("┃"):
        start -= 1
    return "".join("".join(line[1:].split()) for line in lines[start : end - 1]) if start < end else None  # the last names the model


def input_box_is_empty(screen):
    """Whether Claude Code's input box, on a `herdr agent read --format ansi` screen, holds nothing the user typed: its
    prompt mark alone between the box's two rules, with at most dim suggestion text. Anything else is not empty: typed
    text, more lines, `!` mode, a menu or dialog in the box's place."""
    return _claude_box(screen) == ["❯"]
