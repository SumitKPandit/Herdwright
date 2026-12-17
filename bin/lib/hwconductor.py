"""The lifecycle conductor: facts in, actions out.

The decisions are functions of the DB, so a crashed watcher loses nothing and a re-run does nothing twice. The only
effects are `bin/hw` commands run through `cli`, the same entry points a person uses, so every gate applies unchanged.
A finished hat session is closed once it has run `hw-employee finish` (its herdr pane and spend are settled), and a
finished build's review and QA are started (start_review_and_qa) unless its DONE went to the coordinator (takes_done). A build
that handed over (`hw-employee handover`) is closed once its turn ends and a fresh build is started on its worktree.
"""
import hashlib
import os
import shlex
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import hwlib  # noqa: E402

FINISH_WAIT = 60  # seconds a DONE session may wait for its `hw-employee finish` before Herdwright is told


def _run(conn, cli, args):
    """Run a `bin/hw` child. It writes the same DB, so the parent must not hold a write transaction meanwhile."""
    conn.commit()
    return cli(args)


def _event(conn, tid, text):
    conn.execute("INSERT INTO events(task_id, ts, kind, text) VALUES (?,datetime('now','localtime'),'conductor',?)", (tid, text))


def finished_sessions(conn):
    """Hat sessions that reported DONE and are not closed yet, split by whether `hw-employee finish` has run.
    A finish event also means the plan was complete: `finish` refuses otherwise."""
    done, waiting = [], []
    for s in conn.execute("SELECT * FROM sessions WHERE status='finished' AND external=0 AND hat IS NOT NULL ORDER BY id"):
        (done if hwlib.finish_ran(conn, s["id"]) else waiting).append(s)
    return done, waiting


def handed_over_sessions(conn, idle):
    """Builds that recorded a hand-over (`hw-employee handover`) and whose turn has ended (their id in idle)."""
    return [s for s in conn.execute("SELECT * FROM sessions WHERE status IN ('running','waiting_user') AND external=0 "
                                    "AND hat='build' ORDER BY id") if s["id"] in idle and hwlib.handed_over(conn, s["id"])]


def replace_handed_over(conn, cli, s, mine):
    """Close a handed-over build keeping its worktree, and spawn a fresh build with its arguments and runtime there:
    its first prompt names the note (bin/hw: hat_intro). Returns a wake line, or None when the fresh build started."""
    tag = f"S{s['id']} T{s['task_id']}"
    rc, out = _run(conn, cli, ["close", f"S{s['id']}", "keep-worktree"])
    if rc != 0:
        if mine.setdefault("close_failed", {}).get(str(s["id"])) == out:
            return None
        mine["close_failed"][str(s["id"])] = out
        return f"{tag} handed over but close failed: {out.strip().splitlines()[-1] if out.strip() else rc}"
    rid = s["claude_session_id"] or ""
    runtime = ["runtime=" + ("opencode" if rid.startswith("ses_") else "claude")] if rid else []  # unknown: the install's
    args = [str(s["task_id"]), f"repo={s['repo']}", f"base={s['base']}", f"branch={s['branch']}", f"brief={s['brief']}",
            "hat=build", *runtime]
    rc, out = _run(conn, cli, ["spawn", *args])
    if rc == 0:
        new = conn.execute("SELECT text FROM events WHERE task_id=? AND kind='spawn' ORDER BY id DESC", (s["task_id"],)).fetchone()
        _event(conn, s["task_id"], f"S{s['id']} handed over: closed; started {new[0].split()[0] if new else 'a fresh build'} "
                                   "on its worktree")
        return None
    why = "it waits for a slot (queued)" if rc == 75 else (out.strip().splitlines() or [f"spawn exited {rc}"])[-1]
    _event(conn, s["task_id"], f"S{s['id']} handed over: closed; fresh build not started: {why}")
    return f"{tag} handed over and was closed; its fresh build did not start: {why} (bin/hw spawn {shlex.join(args)})"


def takes_done(conn, alerts, s, needs_judgment):
    """Whether session `s`'s DONE is the conductor's to take care of, so the watcher wakes nobody with it: a build's,
    read after its `finish` ran, that needs no judgment (the watcher says: a PR with no real QA). Any other DONE goes
    to the coordinator as before; a build's is then remembered, so no review or QA is started behind its back and a
    later DONE of it (sent back, it reports again) goes to the coordinator too."""
    if s["hat"] != "build" or s["external"]:
        return False
    told = alerts.setdefault("conductor", {}).setdefault("told", {})
    if not needs_judgment and str(s["id"]) not in told and hwlib.finish_ran(conn, s["id"]):
        return True
    told[str(s["id"])] = True
    return False


def start_review_and_qa(conn, cli, s):
    """Start the review and the QA of a finished build that was closed, each through `bin/hw spawn` with the build's
    task, repo, base, branch and brief, so every gate applies. One that waits for a slot (exit 75) was queued by
    `spawn` itself. Returns a wake line naming each one that did not start, or None."""
    said = []
    for hat in ("review", "qa"):
        args = [str(s["task_id"]), f"repo={s['repo']}", f"base={s['base']}", f"branch={s['branch']}", f"brief={s['brief']}", f"hat={hat}"]
        rc, out = _run(conn, cli, ["spawn", *args])
        why = (out.strip().splitlines() or [f"spawn exited {rc}"])[-1]
        said.append(f"{hat} started" if rc == 0 else f"{hat} waits for a slot" if rc == 75 else
                    f"{hat} not started: {why} (bin/hw spawn {shlex.join(args)})")
    _event(conn, s["task_id"], f"S{s['id']} build finished: " + "; ".join(said))
    failed = [line for line in said if " not started: " in line]
    return f"S{s['id']} T{s['task_id']} build finished and was closed; " + "; ".join(failed) if failed else None


QUEUED_AS = "; queued as: spawn "


def queue_text(hat, args):
    """The `queued` event of a spawn refused for lack of a slot: what waits, the spawn's arguments exactly, and what its
    brief and branch were then, so the conductor can start it later and refuses it when either has changed since."""
    return f"{hat} waits for a slot{QUEUED_AS}{shlex.join(args)}; {_fingerprint(args)}"


def _fingerprint(args):
    kv = dict(a.split("=", 1) for a in args[1:] if "=" in a)
    brief = Path(kv.get("brief", ""))
    digest = hashlib.sha256(brief.read_bytes()).hexdigest()[:16] if brief.is_file() else "missing"
    p = hwlib.projects().get(kv.get("repo")) or {}
    tip = "none"  # no repo, or a project run in place: no branch of its own
    if p and p.get("worktrees") is not False and kv.get("branch"):
        r = hwlib.git(hwlib.expand(os.path.expandvars(p["path"])), "rev-parse", "--verify", "--quiet", f"refs/heads/{kv['branch']}")
        tip = r.stdout.strip()[:12] if r.returncode == 0 else "new"
    return f"brief {digest}; branch {tip}"


def queued_spawn(text):
    """A `queued` event's spawn arguments and None, or None and why it must not start: queued without its arguments,
    or its brief or branch changed since."""
    if QUEUED_AS not in text:
        return None, "it was queued without its spawn arguments; spawn it again by hand"
    command, then = text.split(QUEUED_AS, 1)[1].rsplit("; brief ", 1)
    args = shlex.split(command)
    (brief_then, branch_then), (brief_now, branch_now) = ("brief " + then).split("; "), _fingerprint(args).split("; ")
    if brief_now != brief_then:
        return None, "its brief changed since it was queued; spawn it again by hand if it still should start"
    if branch_now != branch_then:
        branch = next(a[7:] for a in args if a.startswith("branch="))
        return None, f"its branch {branch} changed since it was queued; spawn it again by hand if it still should start"
    return args, None


END_OF_WAIT = ("(kind = 'spawn' AND text || ';' LIKE '%; wearing ' || {hat} || ';%') OR "
               "(kind = 'conductor' AND text LIKE {hat} || ' no longer waits for a slot%')")
MOVED = " moved to the head of the queue"


def waiting_for_slot(conn):
    """Spawns refused for lack of a slot (`queued` events, `<hat> waits for a slot`) on open tasks that nothing has ended
    since: no later spawn of the same task and hat (its spawn event says `; wearing <hat>`) and no conductor event
    `<hat> no longer waits for a slot`. (task id, hat, latest queued text), in the order they will start: waits moved to
    the head (move_to_head) first, the latest move first; then waits of tasks with a ticket; then the rest. Within each,
    oldest wait first; a retry refused again is named once, in its first place."""
    hat = "substr(q.text, 1, instr(q.text, ' ') - 1)"
    rows = conn.execute(
        f"SELECT q.task_id, {hat} AS hat, q.text, TRIM(COALESCE(t.ticket, '')) != '' AS ticketed, "
        f"(SELECT COALESCE(MAX(id), 0) FROM events WHERE task_id = q.task_id AND kind = 'conductor' AND text = {hat} || '{MOVED}') AS moved, "
        f"COALESCE((SELECT MAX(id) FROM events WHERE task_id = q.task_id AND ({END_OF_WAIT.format(hat=hat)})), 0) AS ended "
        "FROM events q JOIN tasks t ON t.id = q.task_id "
        "WHERE q.kind = 'queued' AND t.status NOT IN ('done', 'cancelled') AND q.id > ended ORDER BY q.id").fetchall()
    waits = {}
    for tid, h, text, ticketed, moved, ended in rows:
        rank = (-moved,) if moved > ended else (0, not ticketed)  # a move counts only for the wait it was made for
        waits[(tid, h)] = (rank, text)  # keeps its first place, with the latest arguments
    order = sorted(waits, key=lambda k: waits[k][0])  # stable: queue order within a rank
    return [(tid, h, waits[(tid, h)][1]) for tid, h in order]


def move_to_head(conn, tid, hats):
    """Put the task's waits for these hats at the head of the queue, ahead of every earlier move. Recorded last hat
    first, so the waits keep their order among themselves (the latest move ranks first)."""
    for hat in reversed(hats):
        _event(conn, tid, hat + MOVED)


def drop_wait(conn, tid, hat):
    """End a wait without starting it: the user dropped it."""
    _event(conn, tid, f"{hat} no longer waits for a slot: dropped by the user")


def start_waiting(conn, cli, closed):
    """After `closed` freed slots: start the waiting spawns in waiting_for_slot's order, each through `bin/hw spawn` with
    exactly the arguments it was queued with, so every gate and max_running apply as for a person. Exit 75 means no slot is left:
    the rest keep waiting. One that is not started (refused, changed, failed) no longer waits, so it is reported once.
    Returns one wake line, or none when nothing waited."""
    waiting = waiting_for_slot(conn)
    started, skipped, left = [], [], []
    for i, (tid, hat, text) in enumerate(waiting):
        args, why = queued_spawn(text)
        if args:
            rc, out = _run(conn, cli, ["spawn", *args])
            if rc == 75:
                left = [f"T{t} {h}" for t, h, _ in waiting[i:]]
                break
            if rc == 0:
                tokens = [line for line in out.splitlines() if line.startswith("expected tokens for T")]  # a first spawn's (T380)
                started.append(f"T{tid} {hat} (bin/hw spawn {shlex.join(args)})" + "".join(f" — {line}" for line in tokens))
                continue
            why = (out.strip().splitlines() or [f"spawn exited {rc}"])[-1]
        _event(conn, tid, f"{hat} no longer waits for a slot: {why}")
        skipped.append(f"T{tid} {hat} not started: {why}")
    if not waiting:
        return []
    if not closed and not started and not skipped:
        return []  # no slot after all: nothing changed, nothing to say
    parts = ([f"started {', '.join(started)}"] if started else []) + skipped + (
        [f"still waiting for a slot: {', '.join(left)}"] if left else [])
    return [(f"{', '.join(closed)} closed: " if closed else "") + "a slot is free; " + "; ".join(parts)]


def held_answers(conn, idle, may_prompt):
    """Whether a worker waiting on the user has answers it was not yet given and the watcher can give now (its turn has
    ended, in `idle`, and `may_prompt` allows its task): they take the next free slot (T456, the user: the answered
    session goes before a queued spawn). One it cannot give (pane gone or working, task at its token cap) holds no slot."""
    rows = conn.execute("SELECT DISTINCT s.id, s.task_id FROM questions q JOIN sessions s ON s.id=q.session_id "
                        "WHERE s.status='waiting_user' AND q.status='answered' AND q.delivered_at IS NULL").fetchall()
    return any(sid in idle and may_prompt(tid) for sid, tid in rows)



def close_failed(mine, s, rc, out, starts_checks):
    """The wake lines for a finished session whose close failed: one, once per reason. A build whose review and QA
    the conductor would start (`starts_checks`) says who starts them, since a close by hand starts neither."""
    if mine.setdefault("close_failed", {}).get(str(s["id"])) == out:
        return []
    mine["close_failed"][str(s["id"])] = out
    checks = "; its review and QA start once the close succeeds; after a close by hand, spawn them" if starts_checks else ""
    return [f"S{s['id']} T{s['task_id']} finished but close failed: {out.strip().splitlines()[-1] if out.strip() else rc}{checks}"]



def tick(conn, alerts, cli, clock=time.time, idle=frozenset(), free=lambda: False, may_prompt=lambda tid: True):
    """One conductor pass for the watcher. Replaces each handed-over build whose turn ended (idle: the ids of sessions
    idle or done at this look) with a fresh one (replace_handed_over). Closes finished sessions that ran `finish`
    (keeping their worktree: review and QA read it) and flags one that has not after FINISH_WAIT. A close that frees a slot while a spawn waits for one
    starts the waiting spawns (start_waiting) and says what it did in one line; so does a slot freed otherwise (`free`:
    a worker started waiting on the user), unless a held answer the watcher can give now (may_prompt: the task is not
    stopped at its token cap) waits for it. Then each closed build's review and QA are started (start_review_and_qa),
    unless its DONE went to the coordinator (takes_done). Returns the lines that need Herdwright."""
    mine = alerts.setdefault("conductor", {})
    waiting_since = mine.setdefault("finishing", {})
    told = mine.setdefault("told", {})  # builds whose DONE the coordinator has: it starts their review and QA
    wakes, closed, builds = [], [], []
    for s in handed_over_sessions(conn, idle):
        if line := replace_handed_over(conn, cli, s, mine):
            wakes.append(line)
    done, waiting = finished_sessions(conn)
    for s in done:
        waiting_since.pop(str(s["id"]), None)
        rc, out = _run(conn, cli, ["close", f"S{s['id']}", "keep-worktree"])
        starts_checks = s["hat"] == "build" and str(s["id"]) not in told
        if rc != 0:
            wakes += close_failed(mine, s, rc, out, starts_checks)
            continue
        _event(conn, s["task_id"], f"S{s['id']} {s['hat']} finished: closed")
        closed.append(f"S{s['id']}")
        told.pop(str(s["id"]), None)
        builds += [s] if starts_checks else []
    if (closed or waiting_for_slot(conn) and free()) and not held_answers(conn, idle, may_prompt):
        wakes += start_waiting(conn, cli, closed)
    wakes += [line for s in builds if (line := start_review_and_qa(conn, cli, s))]
    live = {str(s["id"]) for s in waiting}
    for sid in [k for k in told if k not in live | {str(s["id"]) for s in done}]:  # closed by hand, or working again
        del told[sid]
    for sid in [k for k in waiting_since if k not in live]:
        del waiting_since[sid]
    for s in waiting:
        first = waiting_since.setdefault(str(s["id"]), clock())
        if clock() - first >= FINISH_WAIT and not mine.setdefault("flagged", {}).get(str(s["id"])):
            mine["flagged"][str(s["id"])] = True
            wakes.append(f"S{s['id']} T{s['task_id']} {s['hat']} reported DONE {FINISH_WAIT} s ago and has not run "
                         "`hw-employee finish`: it is not closed; send it back to finish")
    conn.commit()
    return wakes
