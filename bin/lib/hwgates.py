"""Guards that turn written rules (lessons.md, playbook.md) into refusals. Pure functions: callers pass in the facts.

Each returns the reason it refuses, or None / an empty list when the action is allowed, so `bin/hw` stays thin and
every gate is unit-tested for both outcomes.
"""
import os
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import hwemployee as emp  # noqa: E402
import hwlib  # noqa: E402

GATE_HATS = ("review", "qa")
READER_HATS = (hwlib.PLAN_HAT, *GATE_HATS)  # they leave the code as they found it: spawn records where each began
WRITER_HATS = (None, "build")      # a session with no hat is from before hats existed and may have edited source
OPEN = ("running", "waiting_user")
TASK_SUBJECT = re.compile(r"T(\d+) \| ")  # how a core commit names its task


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
        others = conn.execute(f"SELECT id, agent, hat FROM sessions WHERE worktree=? AND status IN ({_marks(OPEN)}) ORDER BY id",
                              (str(worktree), *OPEN)).fetchall()
        if hat == "build" and others:
            raise Refused(f"one writer per worktree: S{others[0]['id']} ({others[0]['agent']}) is open on {worktree}; "
                          f"a build starts only when nothing else is open on it")
        writers = [o for o in others if o["hat"] in WRITER_HATS]
        if hat != "build" and writers:
            raise Refused(f"one writer per worktree: S{writers[0]['id']} ({writers[0]['agent']}) is writing on {worktree}; "
                          f"a {hat} starts after it ends")


def independent(row):
    """True when a verdict row is independent evidence: its session wore a review or QA hat, and (when it recorded where
    it began) it left the code as it found it, which a session that wrote any of it did not."""
    return row["hat"] in GATE_HATS and not (row["core_start"] and row["verdict_tree"] != row["core_start"])


def suite_stamp(tree):
    """Where it is recorded that the full suite passed on the code `tree` (a core_tree hash), in the profile's cache."""
    return hwlib.PROFILE_DIR / ".cache" / "suite-passed" / tree


def suite_problem(tree):
    """Why the code `tree` has no passing full-suite run on record, or None."""
    if suite_stamp(tree).is_file():
        return None
    return (f"the full suite has not passed on this code ({tree[:10]}): run `bin/hw gate suite` in a clean checkout of it "
            f"(a qa session runs it in its scratch clone), then ask again")


def merge_problems(conn, tree, suite=False):
    """Why the code `tree` (a core_tree hash of a branch head) may not be merged into a working branch; empty when it may. It
    needs a clean review and a clean qa verdict recorded for exactly this tree (the latest verdict of each hat), each
    independent evidence (see `independent`). A commit that changes only the profile has the same tree. `suite`: it also
    needs a passing full-suite run on record (`suite_problem`); a merge into Herdwright's checkout does, a push does not."""
    problems = []
    for hat in GATE_HATS:
        rows = conn.execute("SELECT * FROM sessions WHERE hat=? AND verdict_tree=? ORDER BY id DESC", (hat, tree)).fetchall()
        if not rows:
            problems.append(f"no {hat} verdict recorded for this code ({tree[:10]}): the code changed after it, or none was done")
            continue
        last = rows[0]  # the latest verdict of the hat decides: a later blockers verdict (re-run, second reviewer) counts
        if not (last["verdict"] == "clean" and independent(last)):
            problems.append(f"{hat} of {tree[:10]} is not clean by a non-author (S{last['id']}, verdict {last['verdict'] or 'none'})")
    if suite and (problem := suite_problem(tree)):
        problems.append(problem)
    return problems


def carried_problems(conn, commits):
    """Why the `commits` ((sha, subject) pairs) may not go out in a core PR: each names its task (`T<n> | ...`), and each
    named task's latest review and latest qa verdict is clean and independent. The commits are what a PR from a branch
    like `main` carries: its tree is one no verdict names, but each commit came from a task that was reviewed and qa'd."""
    problems, tasks = [], []
    for sha, subject in commits:
        task = TASK_SUBJECT.match(subject)
        if not task:
            problems.append(f"commit {sha[:10]} ({subject!r}) names no task: a core commit starts `T<n> | `")
        elif int(task[1]) not in tasks:
            tasks.append(int(task[1]))
    for tid in tasks:
        for hat in GATE_HATS:
            last = conn.execute("SELECT * FROM sessions WHERE task_id=? AND hat=? AND verdict_tree IS NOT NULL ORDER BY id DESC",
                                (tid, hat)).fetchone()
            if not last:
                problems.append(f"T{tid}: no {hat} verdict recorded")
            elif not (last["verdict"] == "clean" and independent(last)):
                problems.append(f"{hat} of T{tid} is not clean by a non-author (S{last['id']}, verdict {last['verdict'] or 'none'})")
    return problems


def pr_problems(conn, tree, commits):
    """Why a core PR whose head holds the code `tree` and carries `commits` may not be opened; empty when it may: the full
    suite passed on this code (`suite_problem`) and every carried task is reviewed and qa'd (`carried_problems`)."""
    return [p for p in [suite_problem(tree)] if p] + carried_problems(conn, commits)


def _gate_check(sha, worktree, flags):
    """The reason `bin/hw gate check <sha> <worktree> <flags>` refuses, or None. Run without HW_GATE_OVERRIDE: only the user's
    own `gate check` may override."""
    hw = Path(__file__).resolve().parent.parent / "hw"
    env = {k: v for k, v in os.environ.items() if k != "HW_GATE_OVERRIDE"}
    r = subprocess.run([sys.executable, str(hw), "gate", "check", sha, str(worktree), *flags], capture_output=True, text=True, env=env)
    return None if r.returncode == 0 else (r.stderr.strip() or r.stdout.strip() or "the merge gate did not pass")


def gate_reason(worktree, sha="HEAD", pr=False):
    """Why `sha` of `worktree` may not leave it yet (`bin/hw gate check`: clean review and qa by non-authors), or None. `pr`:
    it is for a PR, which in a Herdwright checkout also needs the full suite on that code (a push never does)."""
    suite = ["--suite"] if pr and hwlib.is_herdwright_checkout(worktree) else []
    return _gate_check(sha, worktree, suite)


def pr_gate_reason(worktree, head, base):
    """Why a core PR from `head` against `base` (refs of `worktree`) may not be opened (`pr_problems`), or None."""
    return _gate_check(head, worktree, ["--pr", "--base", base])


def prompt_refusal(agent_state, redirect):
    """Prompting a `working` session derails it (playbook); only `--redirect` may, on purpose."""
    if agent_state == "working" and not redirect:
        return ("the session is working: a prompt is injected mid-task and may drop the rest of its plan. Wait for it to "
                "go idle/done, or pass --redirect if you mean to change what it is doing")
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
    return (f"The user said, verbatim:\n{quoted}\n"
            f"That is their OK for exactly this action, and nothing wider: {action}\n"
            "Do it now, then confirm it landed (read it back) and report what you posted.")


