"""Guards that turn written rules (lessons.md, playbook.md) into refusals. Pure functions: callers pass in the facts.

Each returns the reason it refuses, or None / an empty list when the action is allowed, so `bin/hw` stays thin and
every gate is unit-tested for both outcomes.
"""

import contextlib
import json
import os
import platform
import re
import shutil
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import hwemployee as emp  # noqa: E402
import hwlib  # noqa: E402
import hwpublic  # noqa: E402

GATE_HATS = ("review", "qa")
READER_HATS = (hwlib.PLAN_HAT, *GATE_HATS)  # they leave the code as they found it: spawn records where each began
WRITER_HATS = (None, "build")  # a session with no hat is from before hats existed and may have edited source
OPEN = ("running", "waiting_user")
TASK_SUBJECT = re.compile(r"T(\d+) \| ")  # how a core commit names its task; one that names none is not checked


class Refused(Exception):
    """A session `spawn` must not start."""


def _marks(values):
    return ",".join("?" * len(values))


def check_assignment(conn, hat, tid, repo, branch, worktree=None, plan=None):
    """Raise Refused unless a session may wear `hat` on this task now: the hat exists, a build starts only on a plan
    that is written and checked (hwlib.build_wait_problem on `plan`, the plan file the session will follow; a small
    task's build writes its own), a review or QA starts only once a build ran and
    every plan step of the build is ticked (merge/push/raise-PR steps excepted), and the worktree has one writer (a
    `build` needs it to itself; any other hat needs it free of writers; pass worktree=None for in-place projects).
    Authorship has no name to check at spawn: a session is its hat's, and an author's verdict is refused when it is
    recorded (`finish`) and when it is read (`independent`)."""
    if hat not in emp.hat_names():
        raise Refused(f"unknown hat {hat!r}: one of {', '.join(emp.hat_names())}")
    if hat == "build" and (problem := hwlib.build_wait_problem(conn, tid, plan)):
        raise Refused(f"build waits for the plan: {problem}")
    if hat in GATE_HATS and (problem := hwlib.plan_gate_problem(conn, tid)):
        raise Refused(f"{hat} waits until the build is complete: {problem}")
    if worktree is not None:
        others = conn.execute(
            f"SELECT id, agent, hat FROM sessions WHERE worktree=? AND status IN ({_marks(OPEN)}) ORDER BY id", (str(worktree), *OPEN)
        ).fetchall()
        if hat == "build" and others:
            raise Refused(
                f"one writer per worktree: S{others[0]['id']} ({others[0]['agent']}) is open on {worktree}; a build starts only when nothing else is open on it"
            )
        writers = [o for o in others if o["hat"] in WRITER_HATS]
        if hat != "build" and writers:
            raise Refused(f"one writer per worktree: S{writers[0]['id']} ({writers[0]['agent']}) is writing on {worktree}; a {hat} starts after it ends")


def independent(row):
    """True when a verdict row is independent evidence: its session wore a review or QA hat, and (when it recorded where
    it began) it left the code as it found it, which a session that wrote any of it did not."""
    return row["hat"] in GATE_HATS and not (row["core_start"] and row["verdict_tree"] != row["core_start"])


# the tools the suite really runs: the runner reuses no pass made with other versions of them
SUITE_TOOLS = ("git", "node", "herdr", "bash", "zsh")
RECORD_KEYS = ("tree", "head", "session", "at", "tests", "tools")


def suite_lock(tree):
    """The lock a run of the full suite on the code `tree` (a core_tree hash) holds: one at a time."""
    return hwlib.PROFILE_DIR / ".cache" / "suite-passed" / f"{tree}.lock"


def suite_database():
    """The database that records the full suite's passes."""
    return hwlib.PROFILE_DIR / "db" / "hw.db"


@contextlib.contextmanager
def suite_writes():
    """One write of the recorded passes, by programs that are not bin/hw."""
    database = suite_database()
    hwlib.refuse_old_database("hw")
    hwlib.refuse_missing_database(database)
    database.parent.mkdir(parents=True, exist_ok=True)
    with contextlib.closing(sqlite3.connect(database, timeout=10)) as conn, conn:
        hwlib.ensure_session_schema(conn)
        yield conn


def suite_tools():
    """What a suite run here would use besides the code: Python, the system, each of SUITE_TOOLS on PATH ("absent" when
    it is not there) and whether `claude` is there. Not claude's version: an update alone does not run the suite again."""
    tools = {"python": platform.python_version(), "platform": platform.platform()}
    for name in SUITE_TOOLS:
        r = hwlib.run_bounded([name, "--version"])
        tools[name] = r.stdout.strip().split("\n")[0] if r.ok and r.stdout.strip() else "absent"
    tools["claude"] = "present" if shutil.which("claude") else "absent"
    return tools


def tool_changes(recorded, tools):
    """The differences between the tools of a recorded run and `tools`, in words; empty when they are the same."""
    return ", ".join(f"{k}: {recorded.get(k)} then, {tools.get(k)} now" for k in sorted({*recorded, *tools}) if recorded.get(k) != tools.get(k))


def suite_record(tree):
    """The recorded run on the code `tree`, or None when there is no whole one (missing, unreadable, not a record)."""
    try:
        with contextlib.closing(sqlite3.connect(f"file:{suite_database()}?mode=ro", uri=True, timeout=10)) as conn:
            row = conn.execute("SELECT record FROM suite_passes WHERE tree=?", (tree,)).fetchone()
        record = json.loads(row[0]) if row else None
    except (sqlite3.Error, ValueError):
        return None
    whole = isinstance(record, dict) and all(k in record for k in RECORD_KEYS) and isinstance(record["tools"], dict)
    return record if whole and record["tree"] == tree else None


def record_suite(tree, head, tests, session=None, tools=None):
    """Record that every test class passed on the code `tree`, run on the commit `head`. Only the runner
    (tests/run_parallel.py) calls this."""
    record = {
        "tree": tree,
        "head": head,
        "session": session or "no session",
        "at": time.strftime("%Y-%m-%d %H:%M"),
        "tests": tests,
        "tools": tools or suite_tools(),
    }
    with suite_writes() as conn:
        conn.execute("INSERT OR REPLACE INTO suite_passes(tree, record) VALUES (?,?)", (tree, json.dumps(record)))


def drop_suite(tree):
    """Forget the pass on the code `tree`: a later run of it failed."""
    if suite_database().exists():
        with suite_writes() as conn:
            conn.execute("DELETE FROM suite_passes WHERE tree=?", (tree,))


def relied_on(record):
    """The line that says which run a reuse, a gate or a merge relied on, and, where the tools here are not the ones it
    ran with, which differ: a gate and a merge compare the code only."""
    line = f"relied on the full-suite run of {record['session']} at {record['at']} on {record['head'][:10]} ({record['tests']} tests)"
    changed = tool_changes(record["tools"], suite_tools())
    return f"{line}, made with other tools ({changed})" if changed else line


def plan_file_problem(repo, head, sha):
    """Why the plan files that `sha` of `repo` adds to since the run on `head` may not go by unrun, else None. One check
    of the suite reads them, the secret scan of this repository's own change (test_hw_worker_skills), so it is made here
    on the added lines: `<path>:<line>`, never the value."""
    options = ["--no-ext-diff", "--no-textconv", "--no-renames", "--no-color", "--src-prefix=a/", "--dst-prefix=b/", "-U0"]
    command = ["git", "-C", str(repo), "-c", "core.quotePath=false", "diff", *options, head, sha, "--", hwlib.CHANGE_FOLDERS]
    diff = hwlib.run_bounded(command)
    if not diff.ok:
        return (
            f"the pass on record ran on {head[:10]}, which cannot be compared here, so the plan files added since are not "
            f"scanned: run `bin/hw gate suite` there"
        )
    terms = [hwpublic.Term(name, pattern) for name, pattern in hwlib.SECRET_PATTERNS]
    if hits := hwpublic.patch_hits(sha, diff.stdout, terms):
        return f"a plan file added after the suite passed holds what looks like a secret, remove it: {hits[0]}"
    return None


def suite_problem(tree, repo, sha="HEAD", used=None):
    """Why `sha` of `repo`, whose code is `tree`, has no passing full-suite run it may rely on, or None. The code only is
    compared: a session with other tools on its PATH would otherwise run the suite again on the same code. `relied_on`
    names a difference, and the runner does not reuse a pass across one. The record read is added to the list `used`, so
    that a caller names the run this check saw: a failed run elsewhere drops the record."""
    record = suite_record(tree)
    if record is None:
        return (
            f"the full suite has not passed on this code ({tree[:10]}): run `bin/hw gate suite` in a clean checkout of it "
            f"(a qa session runs it in its scratch clone), then ask again"
        )
    if used is not None:
        used.append(record)
    return plan_file_problem(repo, record["head"], sha)


def merge_problems(conn, tree, suite=False, at=None, used=None):
    """Why the code `tree` (a core_tree hash of a branch head) may not be merged into a working branch; empty when it may. It
    needs a clean review and a clean qa verdict recorded for exactly this tree (the latest verdict of each hat), each
    independent evidence (see `independent`). A commit that changes only the profile or plan files has the same tree.
    `suite`: it also needs a passing full-suite run on record for the commit `at`, a (repo, sha) pair (`suite_problem`); a
    merge into Herdwright's checkout does, a push does not."""
    problems = []
    for hat in GATE_HATS:
        rows = conn.execute("SELECT * FROM sessions WHERE hat=? AND verdict_tree=? ORDER BY id DESC", (hat, tree)).fetchall()
        if not rows:
            problems.append(f"no {hat} verdict recorded for this code ({tree[:10]}): the code changed after it, or none was done")
            continue
        last = rows[0]  # the latest verdict of the hat decides: a later blockers verdict (re-run, second reviewer) counts
        if not (last["verdict"] == "clean" and independent(last)):
            problems.append(f"{hat} of {tree[:10]} is not clean by a non-author (S{last['id']}, verdict {last['verdict'] or 'none'})")
    if suite and (problem := suite_problem(tree, *at, used=used)):
        problems.append(problem)
    return problems


def carried_problems(conn, commits):
    """Why the `commits` ((sha, subject) pairs) may not go out in a core PR: each task a commit names (`T<n> | ...`) has a
    latest review and latest qa verdict that is clean and independent. A commit that names no task is not a problem.
    The commits are what a PR from a branch like `main` carries: its tree is one no verdict names, so the tasks decide."""
    problems, tasks = [], []
    for _sha, subject in commits:
        task = TASK_SUBJECT.match(subject)
        if task and int(task[1]) not in tasks:
            tasks.append(int(task[1]))
    for tid in tasks:
        for hat in GATE_HATS:
            last = conn.execute("SELECT * FROM sessions WHERE task_id=? AND hat=? AND verdict_tree IS NOT NULL ORDER BY id DESC", (tid, hat)).fetchone()
            if not last:
                problems.append(f"T{tid}: no {hat} verdict recorded")
            elif not (last["verdict"] == "clean" and independent(last)):
                problems.append(f"{hat} of T{tid} is not clean by a non-author (S{last['id']}, verdict {last['verdict'] or 'none'})")
    return problems


def pr_problems(conn, tree, commits, at, used=None):
    """Why a core PR whose head, the commit `at` (a (repo, sha) pair), holds the code `tree` and carries `commits` may not
    be opened; empty when it may: the full suite passed on this code (`suite_problem`) and every carried task is reviewed
    and qa'd (`carried_problems`)."""
    return [p for p in [suite_problem(tree, *at, used=used)] if p] + carried_problems(conn, commits)


def _gate_check(sha, worktree, flags, say=False):
    """The reason `bin/hw gate check <sha> <worktree> <flags>` refuses, or None. Run without HW_GATE_OVERRIDE: only the user's
    own `gate check` may override. `say`: print what a passing gate said (not for a hook, whose stdout is its protocol)."""
    hw = Path(__file__).resolve().parent.parent / "hw"
    env = {k: v for k, v in os.environ.items() if k != "HW_GATE_OVERRIDE"}
    r = subprocess.run([sys.executable, str(hw), "gate", "check", sha, str(worktree), *flags], capture_output=True, text=True, env=env)
    if r.returncode:
        return r.stderr.strip() or r.stdout.strip() or "the merge gate did not pass"
    if say:
        print(r.stdout, end="", flush=True)  # before what the caller's own child writes
    return None


def gate_reason(worktree, sha="HEAD", pr=False):
    """Why `sha` of `worktree` may not leave it yet (`bin/hw gate check`: clean review and qa by non-authors), or None. `pr`:
    it is for a PR, which in a Herdwright checkout also needs the full suite on that code (a push never does)."""
    suite = ["--suite"] if pr and hwlib.is_herdwright_checkout(worktree) else []
    return _gate_check(sha, worktree, suite)


def pr_gate_reason(worktree, head, base):
    """Why a core PR from `head` against `base` (refs of `worktree`) may not be opened (`pr_problems`), or None, having
    printed the suite run relied on."""
    return _gate_check(head, worktree, ["--pr", "--base", base], say=True)


def prompt_refusal(agent_state, redirect):
    """Prompting a `working` session derails it (playbook); only `--redirect` may, on purpose."""
    if agent_state == "working" and not redirect:
        return (
            "the session is working: a prompt is injected mid-task and may drop the rest of its plan. Wait for it to "
            "go idle/done, or pass --redirect if you mean to change what it is doing"
        )
    return None


def may_auto_approve(session):
    """The watcher answers a routine permission prompt by rule only in a session Herdwright started."""
    return not session["external"]


def relay_prompt(words, action):
    """The prompt that relays the user's OK to post: their words verbatim plus the exact action, so that the
    auto-mode classifier sees the request (playbook: relaying an OK to post)."""
    words, action = words.strip(), action.strip()
    if not words or not action:
        raise ValueError("relay-post needs the user's words and the exact action")
    quoted = "\n".join(f"    {line}" for line in words.splitlines())
    return (
        f"The user said, verbatim:\n{quoted}\n"
        f"That is their OK for exactly this action, and nothing wider: {action}\n"
        "Do it now, then confirm it landed (read it back) and report what you posted."
    )
