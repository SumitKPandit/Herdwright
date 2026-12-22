"""Hats: manifests, skills, charters and `finish`, the end of a hat session. No model.

Core ships the hat templates in templates/hats/ and the skills every hat shares in templates/skills/. A session wears one hat (plan, build, review or qa) for one task;
it has no name of its own and keeps nothing between sessions: the DB, the plan and the findings drafts are its record.
"""

import contextlib
import hashlib
import json
import os
import re
import shutil
import sqlite3
import sys
from datetime import date, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import hwchat  # noqa: E402
import hwlib  # noqa: E402
import hwrunner  # noqa: E402

HATS = hwlib.HW_HOME / "templates" / "hats"
SHARED_SKILLS = hwlib.HW_HOME / "templates" / "skills"
SUBAGENT_MODES = ["none", "read-only", "free"]
MANIFEST_LISTS = ["scripts", "skills"]
HAT_CHARTER_WORDS = 150


class HatError(Exception):
    pass


# ---------------------------------------------------------------- hats and skills


def hat_names():
    return sorted(p.name for p in HATS.iterdir() if p.is_dir()) if HATS.is_dir() else []


def validate_manifest(manifest, hat_dir=None):
    """Problems with a hat's capabilities.json (empty list = valid). With hat_dir, also that the charter exists and
    stays under 150 words and that every listed skill resolves to a SKILL.md."""
    problems = []
    if not isinstance(manifest, dict):
        return ["manifest is not a JSON object"]
    for key in MANIFEST_LISTS:
        v = manifest.get(key)
        if not isinstance(v, list) or not all(isinstance(x, str) and x for x in v):
            problems.append(f"{key}: must be a list of names")
    deny = manifest.get("deny")
    if (
        not isinstance(deny, dict)
        or not {"edit", "commands"} <= set(deny) <= {"edit", "commands", "except", "gated"}
        or not all(isinstance(deny[k], list) and all(isinstance(x, str) for x in deny[k]) for k in deny)
    ):
        problems.append("deny: must be {\"edit\": [globs], \"commands\": [prefixes]} and may add \"except\": [globs] and \"gated\": [prefixes]")
    if manifest.get("subagents") not in SUBAGENT_MODES:
        problems.append(f"subagents: must be one of {SUBAGENT_MODES}")
    if not isinstance(manifest.get("kind"), str) or not manifest.get("kind"):
        problems.append("kind: must be a non-empty string")
    extra = set(manifest) - {"scripts", "skills", "deny", "subagents", "kind"}
    if extra:
        problems.append(f"unknown keys: {sorted(extra)}")
    if hat_dir and not problems:
        charter = Path(hat_dir) / "hat.md"
        if not charter.exists():
            problems.append("hat.md missing")
        elif len(charter.read_text().split()) > HAT_CHARTER_WORDS:
            problems.append(f"hat.md is over {HAT_CHARTER_WORDS} words")
        for skill in manifest["skills"]:
            if skill_path(skill, Path(hat_dir).name) is None:
                problems.append(f"skill {skill!r} has no SKILL.md")
    return problems


def load_manifest(hat):
    path = HATS / hat / "capabilities.json"
    if not path.exists():
        raise HatError(f"unknown hat {hat!r}: one of {', '.join(hat_names())}")
    return json.loads(path.read_text())


# What each hat follows in an AI-DLC repository (hwlib.aidlc_skills): the lifecycle skill in place of Herdwright's
# overlapping ones, then Herdwright's own that nothing replaces. A hat missing here (the analyst) keeps its manifest.
AIDLC_HAT_SKILLS = {
    "plan": ["plan-change", "maintain-context", "finish"],
    "build": ["implement-change", "maintain-context", "raise-pr", "finish"],
    "review": ["review-change", "helpers", "finish"],
    "qa": ["verify-change", "bug-report", "completion-evidence", "helpers", "finish"],
}


def hat_skills(hat, worktree=None):
    """The skills a session of `hat` in `worktree` follows, in the order its first prompt names them."""
    if hat in AIDLC_HAT_SKILLS and hwlib.aidlc_skills(worktree):
        return AIDLC_HAT_SKILLS[hat]
    return load_manifest(hat)["skills"]


def skill_path(name, hat=None, worktree=None):
    """The SKILL.md for a skill. In an AI-DLC worktree a hat finds only the skills it follows there (`hat_skills`),
    a lifecycle one where it is installed. Otherwise: the hat's (any hat when none is given), then the ones every hat shares."""
    found = hwlib.aidlc_skills(worktree) if worktree and hat in AIDLC_HAT_SKILLS else None
    if found and name not in AIDLC_HAT_SKILLS[hat]:
        return None
    if found and name in found:
        return found[name]
    candidates = []
    for h in [hat] if hat else hat_names():
        candidates.append(HATS / h / "skills" / name / "SKILL.md")
    candidates.append(SHARED_SKILLS / name / "SKILL.md")
    return next((p for p in candidates if p.exists()), None)


def skill_names(hat=None, worktree=None):
    if worktree and hat in AIDLC_HAT_SKILLS and hwlib.aidlc_skills(worktree):
        return sorted(hat_skills(hat, worktree))
    names = {p.parent.name for p in SHARED_SKILLS.glob("*/SKILL.md")}
    for h in [hat] if hat else hat_names():
        names |= {p.parent.name for p in (HATS / h / "skills").glob("*/SKILL.md")}
    return sorted(names)


def user_level_skills():
    """The skills installed at user level (a folder with a SKILL.md in `hwlib.USER_SKILLS`) that no hat follows: what a
    teammate's own `skills:` may add. A hat's skills come with its work, and a repository's own come with the repository."""
    installed = {p.parent.name for p in hwlib.USER_SKILLS.glob("*/SKILL.md")}
    followed = set(skill_names()).union(*AIDLC_HAT_SKILLS.values())
    return sorted(installed - followed)


# ---------------------------------------------------------------- the task DB


def connect():
    DB = hwlib.DB_PATH
    hwlib.refuse_old_database("hw-employee")
    DB.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB, timeout=10)
    conn.row_factory = sqlite3.Row
    hwlib.ensure_session_schema(conn)
    return conn


@contextlib.contextmanager
def database():
    """The task DB for one unit of work: committed on success, rolled back on an error, always closed."""
    conn = connect()
    try:
        with conn:
            yield conn
    finally:
        conn.close()


def hat_charter(hat):
    """The hat's charter, appended to the worker rules of a session wearing it."""
    return (HATS / hat / "hat.md").read_text().strip() + "\n"


# ---------------------------------------------------------------- finish

VERDICTS = ["clean", "blockers"]
VERDICT_HATS = ("review", "qa")


def finish_lines(hat):
    """The exact `hw-employee finish` command(s) a session of `hat` runs before HW:DONE, as its first prompt shows them:
    one per verdict for a review or qa (`blockers` with its findings draft), the bare command for the others."""
    if hat not in VERDICT_HATS:
        return ["hw-employee finish"]
    return [f"hw-employee finish --verdict {v}" + (" --draft <findings file>" if v == "blockers" else "") for v in VERDICTS]


NOGIT_PREFIX = "nogit:"


def in_place_project(repo):
    """True for a project that runs in place without a git worktree (`worktrees: false` in projects.json)."""
    return (hwlib.projects().get(repo) or {}).get("worktrees") is False


def nogit_stand_in(sid, draft):
    """The stand-in for a head sha in a folder without git: a hash of the findings draft, else of the session id. It never
    equals a commit sha, so the git-only merge gate can never match it."""
    data = Path(draft).read_bytes() if draft else f"S{sid}".encode()
    return NOGIT_PREFIX + hashlib.sha256(data).hexdigest()


class FinishRefused(Exception):
    """`finish` refused: the message says what to do before running it again."""


def stop_problem(session=None):
    """Why a worker's turn may not end yet: it has reported `done:` in its status file but has not run `finish`
    (the status file is the one report workers write before HW:DONE). None when it may stop.
    Fails open when the session or its files cannot be read: a hook must never wedge a turn."""
    sid = str(session or "").lstrip("S")
    if not sid.isdigit():
        return None
    log = hwlib.PROFILE_DIR / ".cache" / "status" / f"S{sid}.log"
    if not log.is_file() or not re.search(r"^done:", log.read_text(errors="replace"), re.M):
        return None
    with database() as conn:
        if hwlib.finish_ran(conn, sid):
            return None
    return (
        f"S{sid} reported done but `hw-employee finish` has not run: run it (it ticks the plan's last step "
        "and records a verdict), then print your HW:DONE block"
    )


def answers(session, today=None, task=False):
    """The lines `hw-employee answers` prints for session `session`: each answer the user gave to one of its questions
    that it has not been given yet. They count as given from here on: the watcher does not prompt them as well.
    With `task`, instead the answers to the questions earlier sessions on its task asked, marking nothing read."""
    if task:
        with database() as conn:
            s = conn.execute("SELECT task_id FROM sessions WHERE id=?", (session_number(session),)).fetchone()
            rows = hwlib.task_answers(conn, s["task_id"], session_number(session)) if s else []
        return [
            f"Answer from {hwlib.answerer(q)} to Q{q['id']}, asked by S{q['session_id']} on this task ({q['question'].splitlines()[0][:120]}): {q['answer']}"
            for q in rows
        ] or ["no answers to earlier sessions on this task"]
    with database() as conn:
        taken = hwlib.take_answers(conn, session, today or datetime.now().strftime("%Y-%m-%d %H:%M"))
    return [hwlib.answer_line(q) for q in taken] or ["no new answers"]


def teammate_of(conn, session):
    """(the session's task id, its teammate's slug); a session with no teammate has no voice in the team chat."""
    s = conn.execute("SELECT task_id, teammate FROM sessions WHERE id=?", (session_number(session),)).fetchone()
    if not s or not s["teammate"]:
        raise HatError("this session has no teammate: only a teammate speaks in the team chat")
    return s["task_id"], s["teammate"]


def say(session, line):
    """Post `line` in the session's task thread as its teammate (`hw-employee say`): one short line, no line break."""
    if not line.strip() or "\n" in line or len(line) > hwchat.LINE_LIMIT:
        raise HatError(f"say takes one short line: not empty, no line break, at most {hwchat.LINE_LIMIT} characters")
    with database() as conn:
        task, teammate = teammate_of(conn, session)
        posted = hwchat.post(conn, task, teammate, line.strip())
    return f"said on T{task}" if posted else f"T{task} has no team chat: nothing was said"


def chat(session):
    """The lines of the session's own task thread, the newest within hwteam.TEAMMATE_MEMORY_WORDS (`hw-employee chat`)."""
    with database() as conn:
        task, _ = teammate_of(conn, session)
        return hwchat.thread_text(conn, task).splitlines() or ["nothing has been said on this task yet"]


def handover(session):
    """Record a build's hand-over (T392): its note (hwlib.handover_note) must be written; the files left uncommitted
    (`git status --porcelain`) are appended to it, nothing in the worktree changes, and a `handover` event names the
    note, so the conductor replaces the session with a fresh build once its turn ends. Returns the report lines."""
    sid = session_number(session)
    with database() as conn:
        s = conn.execute("SELECT * FROM sessions WHERE id=?", (sid,)).fetchone()
        if not s or s["hat"] != "build":
            raise FinishRefused(f"S{sid} is not a build session: only a build hands over")
        note = hwlib.handover_note(s["task_id"], sid)
        if not note.is_file() or not note.read_text().strip():
            raise FinishRefused(f"write your hand-over note at {note} first: where you are, what is half done, what the next session must do first")
        status = hwlib.git(s["worktree"], "status", "--porcelain")
        left = status.stdout.rstrip() if status.returncode == 0 else f"(git status failed: {status.stderr.strip()})"
        with note.open("a") as fh:
            fh.write(f"\n## Uncommitted in {s['worktree']} at hand-over (git status --porcelain)\n\n" + (f"```\n{left}\n```\n" if left else "nothing\n"))
        conn.execute(
            "INSERT INTO events(task_id, ts, kind, text) VALUES (?,?,?,?)",
            (s["task_id"], datetime.now().strftime("%Y-%m-%d %H:%M"), "handover", f"S{sid} handed over: note {note}"),
        )
    return [f"handed over S{sid} (T{s['task_id']}): note {note}", "  end your turn now with HW:WAITING (hand-over); a fresh build continues from your note"]


def place_draft(draft, tid, hat, sid):
    """Copy a findings draft to profile/briefs/T<task>-<hat>-S<session>-findings.md (where a review/qa hat may write
    it, and where whoever fixes looks) unless it is already there; returns the path the record should name."""
    dest = hwlib.PROFILE_DIR / "briefs" / f"T{tid}-{hat}-S{sid}-findings.md"
    if Path(draft).resolve() != dest.resolve():
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(draft, dest)
    return str(dest)


def plan_progress(session):
    """(done, total) steps of the session's own plan."""
    steps = hwlib.read_steps(hwlib.session_plan(session))
    return sum(s["done"] for s in steps), len(steps)


def session_number(text):
    """`S12` or `12` -> 12; anything else is refused with a message."""
    m = re.fullmatch(r"S?(\d+)", str(text or ""))
    if not m:
        raise FinishRefused(f"{text!r} is not a session id (S<number>)")
    return int(m.group(1))


PS = "/bin/ps"  # by absolute path: a `ps` first on $PATH must not be able to report a different parent chain


def ancestors(pid=None):
    """The pids from `pid` (default: this process) up to the root, read from the kernel's parent links, which a process cannot rewrite."""
    chain, pid = [], os.getpid() if pid is None else pid
    while pid > 1 and pid not in chain:
        chain.append(pid)
        r = hwlib.run_bounded([PS, "-o", "ppid=", "-p", str(pid)], timeout=10)
        pid = int(r.stdout.strip()) if r.ok and r.stdout.strip().isdigit() else 0
    return chain


def process_pane(hint=None):
    """The herdr pane that hosts this process (its shell or a foreground process is an ancestor of it), or None when no
    pane does or herdr cannot say. Unlike $HERDR_PANE_ID, which any caller can set, this comes from the process tree;
    `hint` (the claimed pane) is only tried first. A script a worker detaches from its pane is in no pane."""

    def herdr(*argv):
        r = hwrunner.pane_bounded(*argv)
        try:
            return json.loads(r.stdout)["result"] if r.ok else {}
        except (ValueError, KeyError, TypeError):
            return {}

    chain = set(ancestors())
    ids = [p.get("pane_id") for p in herdr("list").get("panes", [])]
    for pane in sorted(filter(None, ids), key=lambda i: i != hint):
        info = herdr("process-info", "--pane", pane).get("process_info", {})
        pids = {info.get("shell_pid"), *(p.get("pid") for p in info.get("foreground_processes", []))}
        if chain & pids:
            return pane
    return None


def caller_session(conn, env=None, pane=None):
    """The hat session running this shell, or None in a shell that is no hat session (Herdwright's). The identity is the session of
    the herdr pane that hosts this process (`process_pane`): $HERDR_PANE_ID, $HW_SESSION and $HW_HAT are only claims, and a
    claim that disagrees with the pane, or a shell in no known pane that makes one, is refused. `hw-deny` also keeps a hat
    session from setting or unsetting them; a worker's own detached script is out of scope (docs/reference.md)."""
    env = os.environ if env is None else env
    pane = process_pane(env.get("HERDR_PANE_ID")) if pane is None else pane
    if env.get("HERDR_PANE_ID") and env["HERDR_PANE_ID"] != pane:
        raise FinishRefused(
            f"HERDR_PANE_ID says {env['HERDR_PANE_ID']} but this process runs in "
            f"{pane or 'no herdr pane'}: the identity is taken from the process, not the variable"
        )
    row = conn.execute("SELECT id, hat FROM sessions WHERE pane_id=? ORDER BY id DESC LIMIT 1", (pane,)).fetchone() if pane else None
    if not row:
        if env.get("HW_HAT") or env.get("HW_SESSION"):
            raise FinishRefused("this is a hat session whose own session cannot be read (its process is in no pane of a session)")
        return None
    if env.get("HW_SESSION") and session_number(env["HW_SESSION"]) != row["id"]:
        raise FinishRefused(f"this process runs in the pane of S{row['id']} but HW_SESSION says {env['HW_SESSION']}")
    if env.get("HW_HAT") and env["HW_HAT"] != row["hat"]:
        raise FinishRefused(f"this process runs in the pane of S{row['id']} ({row['hat']}) but HW_HAT says {env['HW_HAT']}")
    return row["id"]


def herdr_session(pane):
    """The agent session herdr itself records for `pane`, or None (no herdr, unknown pane, no session)."""
    r = hwrunner.pane_bounded("get", pane)
    try:
        return (json.loads(r.stdout)["result"]["pane"].get("agent_session") or {}).get("value") if r.ok else None
    except (ValueError, KeyError, TypeError, AttributeError):
        return None


def caller_is_hw(pane):
    """True only when this process is POSITIVELY Herdwright: it runs in the pane the profile lock names, herdr says that pane
    runs the lock's session, and the lock's own pid (Herdwright's Claude or OpenCode process) is one of its ancestors. Naming
    Herdwright's pane (readable in the lock) is not enough; a missing or unreadable identity is never Herdwright."""
    lock = hwlib.read_json(hwlib.PROFILE_DIR / ".cache" / "hw.lock")
    if not (pane and isinstance(lock, dict) and lock.get("agent_session") and lock.get("pane") == pane):
        return False
    return lock.get("pid") in ancestors() and herdr_session(pane) == lock["agent_session"]


def target_session(conn, session=None, as_hw=False, env=None):
    """The session id `finish` acts on. A hat session finishes only itself; `--as-hw --session S<n>` finishes another
    one (a stuck worker's) and is accepted only from Herdwright's own process (`caller_is_hw`), never for want of an identity."""
    env = os.environ if env is None else env
    pane = process_pane(env.get("HERDR_PANE_ID"))
    caller = caller_session(conn, env, pane)
    if as_hw:
        if caller or not caller_is_hw(pane):
            raise FinishRefused(
                "--as-hw is for Herdwright's own process (in the pane of the session holding the profile lock): a hat session finishes only itself"
            )
        if not session:
            raise FinishRefused("--as-hw needs --session S<id>")
        return session_number(session)
    if session and session_number(session) != caller:
        raise FinishRefused(f"S{session_number(session)} is not this session ({f'S{caller}' if caller else 'no hat session'}): a session finishes only itself")
    if caller is None:
        raise FinishRefused("this shell is not a hat session: Herdwright finishes a stuck worker with --as-hw --session S<id>")
    return caller


def inside_or_holds(path, other):
    """Whether the relative path `path` is `other`, lies inside it or is a folder that holds it."""
    a, b = Path(path.rstrip("/")).parts, Path(other).parts
    return a[: len(b)] == b[: len(a)]


def session_leftovers(worktree, scratch, start, since, own=()):
    """What appeared untracked in the worktree since the session started (a tool's output folder, say): the untracked
    paths written since `since` (a timestamp), when removing them alone returns the worktree to `start` (a plan session's `core_start`), else
    nothing. The time only picks them; the state proves it: a path that lay there at the start is part of `start`, so
    removing it never restores it, and a tracked file is never one of them. What the session may write, `own`
    (hwlib.plan_session_writes), and a folder holding it are never removed."""
    left_out = hwlib.left_out_entries(worktree, scratch)
    mine = lambda path: any(inside_or_holds(path, o) for o in own)
    new = [
        path
        for code, path in hwlib.uncommitted(worktree)
        if code == "??"
        and not hwlib.is_cache_leftover(code, path)
        and Path(path).parts[0] not in left_out
        and not mine(path)
        and os.lstat(Path(worktree) / path).st_mtime >= since
    ]
    return new if new and hwlib.worktree_state(worktree, scratch, without=[*new, *own]) == start else []


def remove_paths(worktree, paths):
    for path in paths:
        target = Path(worktree) / path
        if target.is_dir() and not target.is_symlink():
            shutil.rmtree(target)
        else:
            target.unlink()


BLOCKERS_EVENT = re.compile(r"S(\d+) \S+ blockers: (.+)", re.S)  # a `findings` event of a verdict of blockers, as `finish` writes it


def blockers_to_answer(conn, tid):
    """The blockers the task's next build answers: [(name, the start of its finding)] of every findings file recorded with `blockers`
    since the task's last finished build (one that handed over wrote no `finish` event, so it ends no round). A
    blocker's name is S<session>#<n>, the n-th of that session's file; a file in which none can be read, or that is
    gone, is one blocker named S<session>."""
    last = conn.execute("SELECT MAX(id) FROM events WHERE task_id=? AND kind='finish' AND text LIKE 'S% build'", (tid,)).fetchone()[0] or 0
    blockers = []
    for r in conn.execute("SELECT text FROM events WHERE task_id=? AND kind='findings' AND id>? ORDER BY id", (tid, last)).fetchall():
        if not (m := BLOCKERS_EVENT.fullmatch(r["text"])):
            continue
        session, path = f"S{m.group(1)}", Path(m.group(2))
        found = hwlib.findings_blockers(path.read_text(errors="replace")) if path.is_file() else []
        blockers += [(f"{session}#{n}", finding[:80]) for n, finding in enumerate(found, 1)] or [(session, f"no blocker could be read in {path}")]
    return blockers


def unanswered(blockers, steps):
    """Those of `blockers` that no ticked step with `Evidence:` names whole (S1#1 is not named by S1#12, nor S1 by S1#2)."""
    proofs = [st["text"] for st in steps if st["done"] and hwlib.STEP_EVIDENCE.search(st["text"])]
    return [(name, finding) for name, finding in blockers if not any(re.search(rf"(?<!\w){re.escape(name)}(?![\w#])", proof) for proof in proofs)]


def blocker_lines(blockers):
    """`blockers` as a fix build reads them, in its first prompt and in a refusal: each name with its finding."""
    return "; ".join(f"{name} ({finding})" for name, finding in blockers)


def finish(session, *, verdict=None, draft=None, today=None, remove_untracked=False):
    """End a hat session, no model. Refuses (FinishRefused) before changing anything unless: a review/qa has a
    verdict (and a findings draft when it is `blockers`), a build or plan has no verdict, a plan session wrote a plan a
    build can follow (hwlib.plan_check_problems) and left the worktree as it found it (uncommitted and untracked files
    too: hwlib.worktree_state), an analyst left it so too, wrote a plan of its own shape (hwlib.analysis_plan_problems)
    and the report its brief names with a "Not established" section (hwlib.report_problems), the build of a task with
    a size followed such a plan (a small task's build wrote it itself, to the same rules; a task from before the four steps has no size), any other session's own plan has every
    step ticked but the merge/push/raise-PR ones and the final "finish / report" step (which `finish` then ticks
    itself), a build after a verdict of blockers named each blocker (`blockers_to_answer`) in a ticked step of
    its plan with evidence (`unanswered`; the next review judges the evidence),
    a review/qa wrote the own plan file it was given, a review/qa left the code as it found it (one that changed it is an author and gives no verdict), and
    the session was not finished before. Then the verdict is stored with the core-tree hash it is about, and the
    findings draft is recorded for whoever fixes. Who may finish which session is `target_session`'s rule. With
    remove_untracked a plan or analyst session in a worktree of its own first removes what appeared untracked since it
    started, when that alone restores the worktree (`session_leftovers`).
    Returns the report lines."""
    today = today or date.today().isoformat()
    sid = session_number(session)
    with database() as conn:
        s = conn.execute("SELECT * FROM sessions WHERE id=?", (sid,)).fetchone()
        if not s or not s["hat"]:
            raise FinishRefused(f"S{sid} is not a hat session")
        tid, hat, repo = s["task_id"], s["hat"], s["repo"]
        if hwlib.finish_ran(conn, sid):
            raise FinishRefused(f"S{sid} is already finished")
        if hat in VERDICT_HATS:
            if verdict not in VERDICTS:
                raise FinishRefused(f"a {hat} session needs --verdict {'|'.join(VERDICTS)}")
        elif verdict:
            raise FinishRefused(f"--verdict is for {' and '.join(VERDICT_HATS)} sessions; this one wore {hat}")
        if remove_untracked and hat not in UNCHANGED_WORKTREE:
            raise FinishRefused(f"--remove-untracked is for a {' or '.join(UNCHANGED_WORKTREE)} session; this one wore {hat}")
        if remove_untracked and in_place_project(repo):
            raise FinishRefused(
                "--remove-untracked is for a worktree of its own: this checkout is shared with other "
                "sessions, so what is untracked there may be theirs. Ask Herdwright to remove it"
            )
        removed = worktree_unchanged(conn, s, remove_untracked) if hat in UNCHANGED_WORKTREE and s["core_start"] else []
        if hat in VERDICT_HATS and (plan := hwlib.session_plan(s)) and not plan.is_file():
            raise FinishRefused(
                f"S{sid}'s own plan {plan} does not exist: write your plan there first, tick each step as it is done, then finish"
            )  # a missing file reads as no steps, so it would pass unchecked
        if problem := hwlib.session_plan_problem(s, skip_finish=True):  # finish ticks its own "run finish / report" step
            raise FinishRefused(problem)
        plan = hwlib.session_plan(s)
        text = plan.read_text() if plan and plan.is_file() else ""
        # a task of the four steps, normal or small, is held to the plan's rules; one from before them when its plan took them on
        held = plan and (hwlib.task_size(conn, tid) or hwlib.is_test_first_plan(text))
        if hat == "build" and held and (problems := hwlib.plan_check_problems(text)):
            raise FinishRefused(f"S{sid}'s plan ({plan.name}): " + "; ".join(problems[:6]))
        blockers = blockers_to_answer(conn, tid) if hat == "build" else []
        if left := unanswered(blockers, hwlib.read_steps(plan)):
            raise FinishRefused(
                f"S{sid} answers the blockers of an earlier review or QA, and these have no proof on record: "
                f"{blocker_lines(left)}. For each, tick a step of your plan that names it: `hw-plan tick "
                f"{plan or '<plan>'} <step> --evidence \"<the test or run that proves it closed, or the answer on "
                "record if it is not fixed>\"`"
            )
        report = None
        if hat == hwlib.ANALYST_HAT:
            if problems := hwlib.analysis_plan_problems(text):
                raise FinishRefused(f"S{sid}'s plan ({plan.name if plan else 'none recorded'}): " + "; ".join(problems[:6]))
            report = session_report(s)
            if problems := hwlib.report_problems(report):
                raise FinishRefused(f"S{sid}: " + "; ".join(problems))
        if draft:
            draft = str(Path(draft).expanduser().resolve())
            if not Path(draft).is_file():
                raise FinishRefused(f"findings draft {draft} does not exist")
        elif verdict == "blockers":
            raise FinishRefused("a verdict of blockers needs --draft <findings file>: whoever fixes starts from it")
        tree = hwlib.core_tree(s["worktree"]) if verdict else None
        if verdict and not tree:
            if not in_place_project(repo):
                raise FinishRefused(f"cannot read the commit of {s['worktree']}: a verdict is recorded with the code it is about")
            tree = nogit_stand_in(sid, draft)
        elif verdict and s["core_start"] and tree != s["core_start"]:
            raise FinishRefused(
                f"the code of {s['worktree']} changed during this {hat} session: whoever changes it is its author "
                "and cannot give the verdict. Ask Herdwright for a fresh session"
            )
        remove_paths(s["worktree"], removed)
        if hat != hwlib.PLAN_HAT and (step := hwlib.finish_step(hwlib.read_steps(plan))):  # a plan's last line is its build's
            hwlib.tick_step(plan, step)
        done, total = plan_progress(s)
        if verdict:
            conn.execute("UPDATE sessions SET verdict=?, verdict_tree=? WHERE id=?", (verdict, tree, sid))
        if draft:
            draft = place_draft(draft, tid, hat, sid)
            conn.execute(
                "INSERT INTO events(task_id, ts, kind, text) VALUES (?,?,?,?)", (tid, today, "findings", f"S{sid} {hat} {verdict or 'notes'}: {draft}")
            )
        conn.execute("INSERT INTO events(task_id, ts, kind, text) VALUES (?,?,?,?)", (tid, today, "finish", hwlib.finish_event_text(sid, hat, verdict)))
    lines = [
        f"finished S{sid} ({hat}, T{tid})",
        f"  plan written: {total} steps for the build ({plan})"
        if hat == hwlib.PLAN_HAT
        else f"  plan {done}/{total} steps ticked" + ("" if done == total else " (only merge/push/raise-PR steps open)"),
    ]
    if blockers:
        lines.append(f"  blockers answered: {len(blockers)}")
    if verdict:
        lines.append(f"  verdict {verdict}" + (f", findings {draft}" if draft else ""))
    if removed:
        lines.append("  removed what appeared untracked since the session started: " + ", ".join(removed))
    if report:
        lines.append(f"  report {report}")
    return lines


# Hats that leave the worktree as they found it, uncommitted and untracked files too: `finish` holds them to the
# state spawn recorded (sessions.core_start, hwlib.worktree_state)
UNCHANGED_WORKTREE = {
    hwlib.PLAN_HAT: "a plan session writes the plan file only (in an AI-DLC repository, with the repository's context)",
    hwlib.ANALYST_HAT: "an analyst writes its plan, report and evidence only",
}


def worktree_unchanged(conn, s, remove_untracked=False):
    """Refuse (FinishRefused) when the session's worktree is not in the state spawn recorded for it. With
    remove_untracked, the untracked paths that alone make the difference (`session_leftovers`) are returned for
    `finish` to remove once nothing else refuses, instead of refusing."""
    hat, worktree = s["hat"], s["worktree"]
    scratch = hwlib.session_scratch(conn, worktree)
    own = hwlib.plan_session_writes(s["plan"], worktree) if hat == hwlib.PLAN_HAT else []
    state = hwlib.worktree_state(worktree, scratch, without=own)
    who = UNCHANGED_WORKTREE[hat].split(" writes")[0]  # "a plan session", "an analyst"
    if state is None:
        raise FinishRefused(
            f"could not read the state of {worktree} (git failed there): {who} finishes "
            "on a worktree that is as it found it. Run `git status` there, then finish again"
        )
    if state == s["core_start"]:
        return []
    if remove_untracked:
        started = datetime.strptime(s["created_at"], "%Y-%m-%d %H:%M").timestamp()
        if removed := session_leftovers(worktree, scratch, s["core_start"], started, own):
            return removed
    uncommitted = hwlib.changes(worktree, hwlib.left_out_entries(worktree, scratch))
    raise FinishRefused(
        f"the code of {worktree} changed during this {hat} session: "
        f"{UNCHANGED_WORKTREE[hat]}. Revert an edit you made; a file that should not be there is removed by a "
        "build session or the user; one that appeared untracked since the session started goes with "
        "`hw-employee finish --remove-untracked` (it removes only what restores the worktree as the session "
        "found it). If the code does need the change, ask Herdwright for a build. "
        + (
            f"Uncommitted there now: {', '.join(uncommitted[:5])}{' …' if len(uncommitted) > 5 else '.'}"
            if uncommitted
            else "Nothing is uncommitted there now: the difference is a committed change, or something uncommitted at the start that is gone now."
        )
    )


def session_report(s):
    """The report an analyst session's brief names (sessions.brief), or None: read from the brief, never the environment."""
    brief = Path(s["brief"]) if "brief" in s.keys() and s["brief"] else None
    return hwlib.brief_report_file(brief.read_text()) if brief and brief.is_file() else None
