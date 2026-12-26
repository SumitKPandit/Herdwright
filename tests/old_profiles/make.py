#!/usr/bin/env python3
"""make.py <tag> [--out <folder>] [--repo <git repo>] — save the profile a release makes, as text.

A user on an older Herdwright keeps a profile folder and a database written by that release's code. This builds the
release in a scratch checkout (`git archive <tag>`, a `main` branch), runs the release's own `bin/hw` to make a profile
outside that checkout and fill it with a few tasks, questions and events, adds the sessions no command makes, and
writes `<out>/profile/...` (every file of the profile but `.cache/` and the database) and `<out>/hw.sql` (a dump of
`db/hw.db`). Paths become `/saved` and every timestamp one fixed stamp, so a second run writes the same files.
Nothing is written if a file holds a machine path, an email address or a term of the profile's public deny list.

<out> is `tests/old_profiles/<tag>` unless `--out` says otherwise; <git repo> is this checkout unless `--repo` names
another. `tests/test_hw_old_profiles.py` reads what this writes; run it again for a new release:
`python3 tests/old_profiles/make.py v0.3.0`."""

import argparse
import io
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "bin" / "lib"))
import hwpublic  # noqa: E402

SAVED = "/saved"  # what the scratch folder is called in the saved files
STAMP = "2026-01-01 00:00"
CLOCK = re.compile(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}")  # what `now()` of the releases writes
MADE_ON = re.compile(r"(Made by `bin/hw first-run` on )\d{4}-\d{2}-\d{2}")
KEPT_OUT = (".cache", "db/hw.db", "db/hw.db-journal")  # run state, and the database (saved as `hw.sql`)
LEAKS = {"a machine path": re.compile(r"/(?:Users|home|private|var/folders|tmp)/"), "an email address": re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")}
NAME = "sam"
DEMO_REPO = "demo-repo"

# What no command makes: sessions. Only columns the release's table has are written.
SESSIONS = [
    {
        "task_id": 1,
        "repo": "demo",
        "base": "main",
        "branch": "story/abc-1-digest",
        "worktree": f"{SAVED}/{DEMO_REPO}/.worktrees/abc-1",
        "agent": "build-t1",
        "status": "closed",
        "pr_url": "https://example.invalid/demo/pull/1",
        "pr_state": "merged",
        "hat": "build",
        "model": "claude-test",
        "effort": "high",
    },
    {
        "task_id": 1,
        "repo": "demo",
        "base": "main",
        "branch": "story/abc-1-digest",
        "worktree": f"{SAVED}/{DEMO_REPO}/.worktrees/abc-1",
        "agent": "review-t1",
        "status": "closed",
        "hat": "review",
        "verdict": "clean",
        "verdict_tree": "0" * 40,
    },
]

# The release's own commands, in the order that makes the rows below (the lock first: writes need it).
COMMANDS = [
    ["first-run", NAME],
    ["lock", "acquire"],
    ["repo", "add", "demo", "path={repo}", "base=main"],
    ["task", "add", "title=Add the digest", "ticket=ABC-1", "worktype=story", "description=Summarise the day's work."],
    ["task", "add", "title=Tidy the settings", "status=parked", "size=small"],
    ["q", "add", "1", "Which day does the digest cover?"],
    ["q", "add", "1", "Should it mention parked tasks?"],
    ["q", "answer", "1", "The day before."],
    ["log", "1", "Started on the digest."],
    ["log", "-", "A note about no task."],
    ["configure", "--model", "claude-test", "--effort", "high", "--plan-approval", "on"],
    ["name", "--set", "Maple"],
]


def run(command, **kwargs):
    return subprocess.run(command, check=True, capture_output=True, text=True, **kwargs)


def checkout_of(repo, tag, folder):
    """`git archive <tag>` of `repo` in `folder`, committed on a `main` branch: what `first-run` of the release expects."""
    archive = subprocess.run(["git", "-C", str(repo), "archive", tag], check=True, capture_output=True).stdout
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        tar.extractall(folder, **({"filter": "data"} if hasattr(tarfile, "data_filter") else {}))  # Apple's 3.9 has no filter
    identity = {
        "GIT_AUTHOR_NAME": "Saved",
        "GIT_AUTHOR_EMAIL": "saved@example.invalid",
        "GIT_COMMITTER_NAME": "Saved",
        "GIT_COMMITTER_EMAIL": "saved@example.invalid",
    }
    for step in (["init", "-q", "-b", "main"], ["add", "-A"], ["commit", "-q", "-m", tag]):
        run(["git", "-C", str(folder), *step], env=os.environ | identity | {"GIT_CONFIG_GLOBAL": os.devnull})


def demo_repo(folder):
    """The git repo `repo add` names."""
    folder.mkdir()
    for step in (["init", "-q", "-b", "main"], ["commit", "-q", "--allow-empty", "-m", "start"]):
        run(["git", "-C", str(folder), "-c", "user.name=Saved", "-c", "user.email=saved@example.invalid", *step])


def seed_sessions(database):
    conn = sqlite3.connect(database)
    columns = {r[1]: r for r in conn.execute("PRAGMA table_info(sessions)")}
    for row in SESSIONS:
        row = {"external": 0, "created_at": STAMP, "updated_at": STAMP} | row
        row = {k: v for k, v in row.items() if k in columns}
        missing = [c for c, (_, _, _, notnull, default, _) in columns.items() if notnull and default is None and c not in row and c != "id"]
        if missing:
            raise SystemExit(f"make.py: the sessions table has required columns it does not fill: {', '.join(missing)}")
        conn.execute(f"INSERT INTO sessions({','.join(row)}) VALUES ({','.join('?' * len(row))})", list(row.values()))
    conn.commit()
    conn.close()


def normalise(text, scratch):
    for root in sorted({str(scratch), str(scratch.resolve())}, key=len, reverse=True):
        text = text.replace(root, SAVED)
    return MADE_ON.sub(rf"\g<1>{STAMP[:10]}", CLOCK.sub(STAMP, text))


def saved_files(profile, scratch):
    """{path inside the profile: normalised text} of every file that belongs to the saved profile."""
    files = {}
    for path in sorted(profile.rglob("*")):
        relative = path.relative_to(profile).as_posix()
        if path.is_file() and not any(relative == k or relative.startswith(k + "/") for k in KEPT_OUT):
            files[relative] = normalise(path.read_text(), scratch)
    return files


def dump_of(database, scratch):
    conn = sqlite3.connect(database)
    text = "\n".join(conn.iterdump()) + "\n"
    conn.close()
    return normalise(text, scratch)


def leaks(texts, terms):
    """What would make a file unfit to commit: {file: what it holds}."""
    found = {}
    for name, text in texts.items():
        hits = [what for what, pattern in LEAKS.items() if pattern.search(text)]
        hits += [f"the deny-listed term '{t.label}'" for t in terms if t.pattern.search(text)]
        if hits:
            found[name] = hits
    return found


def deny_terms():
    path = hwpublic.deny_list_path()
    return hwpublic.parse_deny_list(path.read_text()) if path.exists() else []


def make(repo, tag, out):
    scratch = Path(tempfile.mkdtemp(prefix="saved-profile-"))
    try:
        checkout, profile, home = scratch / "checkout", scratch / "profile", scratch / "home"
        home.mkdir()
        checkout_of(repo, tag, checkout)
        demo_repo(scratch / DEMO_REPO)
        env = {k: v for k, v in os.environ.items() if not k.startswith(("HW_", "ZED_", "CLAUDE", "OPENCODE", "HERDR", "GIT_"))}
        env |= {
            "HOME": str(home),
            "HW_PROFILE_DIR": str(profile),
            "GIT_CONFIG_GLOBAL": os.devnull,
            "CLAUDE_CODE_SESSION_ID": "saved-profile-maker",
            "CLAUDE_PID": str(os.getpid()),
            "PYTHONDONTWRITEBYTECODE": "1",
        }
        for args in COMMANDS:
            args = [a.replace("{repo}", str(scratch / DEMO_REPO)) for a in args]
            done = subprocess.run([sys.executable, str(checkout / "bin" / "hw"), *args], cwd=checkout, env=env, text=True, capture_output=True)
            if done.returncode:
                raise SystemExit(f"make.py: {tag}'s `bin/hw {' '.join(args)}` failed ({done.returncode}):\n{done.stdout}{done.stderr}")
        seed_sessions(profile / "db" / "hw.db")
        files = {f"profile/{name}": text for name, text in saved_files(profile, scratch).items()}
        files["hw.sql"] = dump_of(profile / "db" / "hw.db", scratch)
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
    if found := leaks(files, deny_terms()):
        raise SystemExit(
            "make.py: nothing written, these files hold what must not be committed:\n"
            + "\n".join(f"  {name}: {', '.join(what)}" for name, what in found.items())
        )
    shutil.rmtree(out, ignore_errors=True)
    for name, text in files.items():
        (out / name).parent.mkdir(parents=True, exist_ok=True)
        (out / name).write_text(text)
    return sorted(files)


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("tag")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--repo", type=Path, default=HERE.parents[1])
    args = parser.parse_args(argv)
    out = args.out or HERE / args.tag
    names = make(args.repo, args.tag, out)
    print(f"wrote {len(names)} files of {args.tag} to {out}")


if __name__ == "__main__":
    main(sys.argv[1:])
