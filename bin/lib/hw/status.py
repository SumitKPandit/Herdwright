# bin/hw part: status. It runs inside bin/hw's own namespace (see PARTS there), not as a module of its own.
# ---------------------------------------------------------------- status


def herdr_agents():
    """{pane_id: agent} for every agent herdr knows, or None when herdr can't be reached."""
    try:
        r = hwrunner.list_agents()
    except OSError:  # herdr isn't installed
        return None
    if r.returncode != 0:
        return None
    try:
        agents = json.loads(r.stdout)["result"]["agents"]
    except (ValueError, KeyError):
        return None
    return {a["pane_id"]: a for a in agents}


TOKEN_PARTS = (("in", "input"), ("out", "output"), ("cache-write", "cache_write"), ("cache-read", "cache_read"))
STALL_MINUTES = 30  # running with no plan progress for this long → watch event


def note_session_id(conn, s, a):
    """Remember the agent CLI's own session id (needed to find its transcript after it closes). herdr reports the last
    Claude Code session started in the pane, which a test or a tool run by the worker can start too (T502): a spawned
    Claude session takes the id only once that session's transcript names it; an adopted or OpenCode session takes it as is.
    A spawned session with neither a worktree nor a scratch folder has no project folder to look in: it records no id."""
    sid = (a or {}).get("agent_session", {}).get("value")
    if sid and s["claude_session_id"] != sid:
        if not (s["external"] or sid.startswith(history.OPENCODE_PREFIX)) and not history.transcript_names_session(history_paths()["claude_dir"], dict(s), sid):
            return s["claude_session_id"]
        conn.execute("UPDATE sessions SET claude_session_id=? WHERE id=?", (sid, s["id"]))
        return sid
    return s["claude_session_id"]


def load_sibling(name):
    """A bin/hw-<name> script (no .py extension) as a module."""
    loader = SourceFileLoader(name.replace("-", "_"), str(HW_HOME / "bin" / name))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    loader.exec_module(module)
    return module


history = load_sibling("hw-history")  # the one transcript reader: every token figure comes from its index
_token_index = None


def history_paths():
    """hw-history's paths, with the db and index of this profile: history.default_paths() binds them through
    hwlib at import time, which need not be this module's DB_PATH/PROFILE_DIR (a test execs bin/hw in-process
    with a throwaway profile; a fresh clone has no db under the checkout's profile at all)."""
    paths = history.default_paths()
    paths["db"], paths["index"] = DB_PATH, PROFILE_DIR / ".cache" / "history" / "index.json"
    return paths


def token_index(refresh=False):
    """hw-history's index of every session's tokens. refresh: bring it up to date first (hw-history reads only the
    transcripts that changed since); `status`, `task show` and the watcher do that once per run or look, everything
    else (STATUS.md on every DB write) reads it as it is, and builds it only when there is none yet."""
    global _token_index
    paths = history_paths()
    if not refresh and _token_index is None:
        _token_index = history.load_index(paths["index"])
    if refresh or _token_index is None:
        _token_index = history.build_index(paths["db"], paths["claude_dir"], paths["opencode_db"], paths["index"])
    return _token_index


def session_tokens(s):
    """The session's tokens {input, output, cache_read, cache_write} from the index, its sub-agents included; None when
    it is not counted (no runtime session id, or no readable transcript)."""
    entry = token_index()["sessions"].get(f"S{s['id']}") or {}
    return entry.get("tokens") if entry.get("status") == "ok" else None


def task_tokens(conn, tid):
    """A task's tokens from its sessions: {"total", "by_step" (a session without a hat counts as build, as
    running_session_word names it), "counted", "not_counted" (no runtime session id, or no readable transcript)}."""
    total, by_step, counted, not_counted = dict.fromkeys(history.TOKEN_KEYS, 0), {}, 0, 0
    for s in conn.execute("SELECT * FROM sessions WHERE task_id=? ORDER BY id", (tid,)):
        u = session_tokens(s)
        if u is None:
            not_counted += 1
            continue
        counted += 1
        step = by_step.setdefault(s["hat"] or "build", dict.fromkeys(history.TOKEN_KEYS, 0))
        for key in history.TOKEN_KEYS:
            step[key] += u.get(key, 0)
            total[key] += u.get(key, 0)
    return {"total": total, "by_step": by_step, "counted": counted, "not_counted": not_counted}


EXPECTED_MIN_TASKS = 5  # fewer past tasks than this give no range (T380, E1)


def expected_tokens(conn, t):
    """What task t is expected to use (T380): the middle half (25th to 75th percentile) of the totals of the other done
    tasks of its size whose every session is counted; or why there is no range (no size, too little history)."""
    if not t["size"]:
        return "no range, the task has no size"
    totals = [
        sum(tt["total"].values())
        for r in conn.execute("SELECT id FROM tasks WHERE status='done' AND size=? AND id!=?", (t["size"], t["id"]))
        if (tt := task_tokens(conn, r["id"]))["counted"] and not tt["not_counted"]
    ]
    if len(totals) < EXPECTED_MIN_TASKS:
        return f"no history yet ({len(totals)} past {t['size']} task{'' if len(totals) == 1 else 's'} with every session counted; {EXPECTED_MIN_TASKS} needed)"
    low, _, high = statistics.quantiles(totals, n=4, method="inclusive")
    return f"{history.compact(low)}-{history.compact(high)}, the middle half of {len(totals)} past {t['size']} tasks"


def not_counted_note(n):
    return f"{n} session{'s' if n != 1 else ''} not counted" if n else ""


def tokens_part(conn, t):
    """The digest's token part of a task line: its total so far, kept apart by kind, against its cap when it has one;
    empty for a task with no session and no cap."""
    tt, cap = task_tokens(conn, t["id"]), cap_note(t)
    if not tt["counted"] and not tt["not_counted"]:
        return f" · token cap {cap}" if cap else ""
    figure = f"tokens {fmt_usage(tt['total'])}" if tt["counted"] else "tokens"
    return (
        f" · {figure}"
        + (f" of {cap}" if cap and tt["counted"] else "")
        + (f" ({not_counted_note(tt['not_counted'])})" if tt["not_counted"] else "")
        + (f" · token cap {cap}" if cap and not tt["counted"] else "")
    )


def coordinator_line():
    """The coordinator's own use: reported apart, in no task's figure (it serves every task at once)."""
    c = history.coordinator_tokens(token_index(), datetime.now().strftime("%Y-%m-%d"))
    if not c["counted"]:
        return (
            "Coordinator: "
            + (f"{not_counted_note(c['not_counted'])}" if c["not_counted"] else "no session recorded yet")
            + " (recorded each time a session takes the lock; reported apart, in no task's figure)"
        )
    return (
        f"Coordinator: today {fmt_usage(c['day'])}; since records began {fmt_usage(c['all'])}"
        + (f" ({not_counted_note(c['not_counted'])})" if c["not_counted"] else "")
        + " (reported apart, in no task's figure)"
    )


def fmt_usage(u):
    """A token figure: the four kinds kept apart (they cost differently), then their total."""
    return " · ".join(
        [*(f"{name} {history.compact(u.get(key, 0))}" for name, key in TOKEN_PARTS), f"total {history.compact(sum(u.get(key, 0) for _, key in TOKEN_PARTS))}"]
    )


def task_plan_progress(conn, task_id):
    """(done, total) over the plans of the task's build and fix sessions."""
    done = todo = 0
    for plan in plan_files(conn, task_id):
        d, t = plan_progress(plan)
        done, todo = done + d, todo + t
    return done, done + todo


def session_plan_progress(conn, s):
    """(done, total) of the session's own plan; the task's build progress when it recorded none (older sessions)."""
    plan = hwlib.session_plan(s)
    if plan and plan.is_file():
        d, t = plan_progress(plan)
        return d, d + t
    return task_plan_progress(conn, s["task_id"])


def spend_rows():
    try:
        return [json.loads(l) for l in SPEND_LEDGER_PATH.read_text().splitlines() if l.strip()]
    except FileNotFoundError:
        return []


def record_spend(conn, s):
    """Append what a session cost (tokens), how long it ran and how far its plan got to the spend ledger
    (db/spend.jsonl), when it is closed."""
    if s["external"]:
        return
    token_index(refresh=True)  # its last turns count too
    usage = session_tokens(s)
    done, total = session_plan_progress(conn, s)
    started = datetime.strptime(s["created_at"], "%Y-%m-%d %H:%M")
    row = {
        "ts": now(),
        "session": s["id"],
        "task": s["task_id"],
        "repo": s["repo"],
        "model": s["model"],
        "effort": s["effort"],
        "minutes": int((datetime.now() - started).total_seconds() // 60),
        "tokens": usage,
        "plan_done": done,
        "plan_total": total,
    }
    SPEND_LEDGER_PATH.parent.mkdir(parents=True, exist_ok=True)
    with SPEND_LEDGER_PATH.open("a") as f:
        f.write(json.dumps(row) + "\n")


def spend_line(conn, task_id, rows):
    """Spend against plan progress for a task, from its closed sessions' ledger rows."""
    mine = [r for r in rows if r["task"] == task_id]
    if not mine:
        return None
    out = sum((r["tokens"] or {}).get("output", 0) for r in mine)
    done, total = task_plan_progress(conn, task_id)
    spend = f"{out / 1e6:.2f}M output tokens" if out else "no usage recorded"
    return f"- spend (closed sessions): {spend}, {sum(r['minutes'] for r in mine)} min, plan {done}/{total} steps" + (
        f" (~{out / done / 1e3:.0f}k output tokens per step done)" if out and done else ""
    )


def plan_files(conn, task_id):
    """The build and fix plans of a task (never review, QA or verify plans)."""
    return hwlib.task_plans(conn, task_id)


def session_plan_files(s):
    plan = hwlib.session_plan(s)
    return [plan] if plan and plan.is_file() else []


HERDR_UNREACHABLE = types.MappingProxyType({})  # live_agents() when herdr failed: empty, but told apart from "no agent"


def live_agents():
    agents = herdr_agents()
    return HERDR_UNREACHABLE if agents is None else agents


def pr_line(s):
    """A session's PR as the watcher's poll last saw it (sessions.pr_seen): no network call."""
    head = f"- S{s['id']} PR {s['pr_state'] or 'state unknown'}"
    seen = json.loads(s["pr_seen"]) if s["pr_seen"] else None
    if not seen:
        return f"{head} · " + ("not polled (external session)" if s["external"] else "not polled yet")
    return (
        f"{head} · checks {seen.get('checks') or 'none'} · review {hwpr.decision_word(seen.get('review_decision'))}"
        f" · mergeable {hwpr.mergeable_word(seen.get('mergeable'))} · polled {seen.get('at') or '?'}"
    )


def session_line(s, live):
    """One session as `status --full` and `task show` print it; `live` is live_agents()."""
    state = s["status"]
    if s["status"] in ("running", "waiting_user") and s["pane_id"]:
        a = live.get(s["pane_id"])
        state += f" / agent {a['agent_status']}" if a else " / agent NOT FOUND"
    pr = f" · PR {s['pr_url']}" if s["pr_url"] else ""
    ext = " (external)" if s["external"] else ""
    rt = (f" · {s['model']}" if s["model"] else "") + (f" ({s['effort']})" if s["effort"] else "")
    u = session_tokens(s)
    usage = f" · {fmt_usage(u)}" if u else ""
    return f"- S{s['id']}{ext} `{s['agent']}` {s['repo']} `{s['branch']}` ← `{s['base']}` · {state}{rt}{usage}{pr}"


def render_status(conn, live=None):
    live = live if live is not None else live_agents()
    ledger = spend_rows()
    lines = ["# Herdwright status", "", f"_Generated {now()} from the task DB (`bin/hw status`). Do not edit by hand._", ""]

    open_q = conn.execute("SELECT q.*, t.ticket, t.title FROM questions q LEFT JOIN tasks t ON t.id=q.task_id WHERE q.status='open' ORDER BY q.id").fetchall()
    lines.append("## Waiting on you")
    lines.append("")
    if open_q:
        for q in open_q:
            tag = f"T{q['task_id']} {q['ticket'] or ''}".strip() if q["task_id"] else "general"
            lines.append(f"- **Q{q['id']}** ({tag}, asked {q['asked_at']}): {q['question']}")
    else:
        lines.append("- Nothing.")
    lines.append("")

    def task_block(t):
        out = [
            f"### T{t['id']} · {t['ticket'] or 'no-ticket'} · {t['title']}",
            f"- status: **{t['status']}** · worktype: {t['worktype'] or '-'} · updated {t['updated_at']}",
        ]
        if t["description"]:
            out.append(f"- {t['description']}")
        for s in conn.execute("SELECT * FROM sessions WHERE task_id=? ORDER BY id", (t["id"],)):
            out.append(session_line(s, live))
            if s["pr_url"]:
                out.append(pr_line(s))
        for plan in plan_files(conn, t["id"]):
            done, todo = plan_progress(plan)
            out.append(f"- plan `{plan.name}`: {done}/{done + todo} steps done{awaiting_note([plan])}")
        for s in conn.execute(
            f"SELECT * FROM sessions WHERE task_id=? AND status IN ('running','waiting_user') AND NOT {hwlib.AUTHOR_SESSION} ORDER BY id", (t["id"],)
        ):
            if plan := next(iter(session_plan_files(s)), None):
                done, todo = plan_progress(plan)
                whose = s["hat"] if s["hat"] == hwlib.PLAN_HAT else f"{s['hat']} plan"  # a plan session's plan is the task's
                out.append(f"- S{s['id']} {whose} `{plan.name}`: {done}/{done + todo} steps done")
        if line := spend_line(conn, t["id"], ledger):
            out.append(line)
        last = conn.execute("SELECT * FROM events WHERE task_id=? ORDER BY id DESC LIMIT 3", (t["id"],)).fetchall()
        for e in reversed(last):
            out.append(f"  - {e['ts']} [{e['kind']}] {e['text']}")
        out.append("")
        return out

    for header, states in TASK_GROUPS:
        rows = conn.execute(f"SELECT * FROM tasks WHERE status IN ({','.join('?' * len(states))}) ORDER BY id", states).fetchall()
        lines.append(f"## {header}")
        lines.append("")
        if not rows:
            lines.append("- None.")
            lines.append("")
        for t in rows:
            lines.extend(task_block(t))

    lines += ["## Coordinator", "", coordinator_line(), ""]
    done = conn.execute("SELECT * FROM tasks WHERE status IN ('done','cancelled') ORDER BY updated_at DESC LIMIT 20").fetchall()
    lines.append("## Recently finished")
    lines.append("")
    if not done:
        lines.append("- None.")
    for t in done:
        prs = [s["pr_url"] for s in conn.execute("SELECT pr_url FROM sessions WHERE task_id=? AND pr_url IS NOT NULL", (t["id"],))]
        lines.append(f"- T{t['id']} {t['ticket'] or ''} {t['title']} — {t['status']} {t['updated_at']}" + (f" — {', '.join(prs)}" if prs else ""))
    lines.append("")
    return "\n".join(lines)


def question_line(q, width=200):
    """A question as lists show it: its first line, cut at `width`, with … when there is more (`q show` has it all)."""
    lines = q["question"].splitlines() or [""]
    first = lines[0][:width]
    return first + (" …" if len(lines) > 1 or len(lines[0]) > width else "")


OPTION_PART = re.compile(r"^([*-])\s+(.+?)(?::\s+(.+))?$")  # the chat's rule: app/src/main/reply.ts, question


def question_parts(text):
    """A question in the option form (T423): its ask, then options as `* Label: why` (recommended) or `- Label: why`,
    parted by newlines or ` || `. (ask, [{label, why, recommended}], recommended first) or None: all or nothing."""
    ask, *rest = [p.strip() for line in text.splitlines() for p in line.split(" || ") if p.strip()] or [""]
    options = [OPTION_PART.match(p) for p in rest]
    if not ask or not options or not all(options):
        return None
    options = [{"label": m[2], "why": m[3] or "", "recommended": m[1] == "*"} for m in options]
    return ask, sorted(options, key=lambda o: not o["recommended"])


def render_digest(conn):
    """`status`: one line per open task (state, what it waits on, sessions as a count, the last event), the open
    questions by their first line and the last few finished tasks. Every detail is in `status --full` and STATUS.md."""
    lines = [f"Herdwright status {now()} (one line per task; every session, plan and event: `status --full` or STATUS.md)"]
    qs = conn.execute("SELECT * FROM questions WHERE status='open' ORDER BY id").fetchall()
    asked = {q["task_id"] for q in qs}
    unasked = [t for t in conn.execute("SELECT * FROM tasks WHERE status='waiting_user' ORDER BY id") if t["id"] not in asked]
    shown = {t["id"] for t in unasked}
    lines += [
        "Waiting on you:",
        *(
            [f"  Q{q['id']} T{q['task_id'] or '-'} ({q['asked_at']}): {question_line(q)}" for q in qs] + [f"  {task_line(conn, t, qs)}" for t in unasked]
            or ["  nothing"]
        ),
    ]
    for header, states in TASK_GROUPS:
        rows = [t for t in conn.execute(f"SELECT * FROM tasks WHERE status IN ({','.join('?' * len(states))}) ORDER BY id", states) if t["id"] not in shown]
        lines.append(f"{header}:")
        lines += [f"  {task_line(conn, t, qs)}" for t in rows] or ["  none"]
    lines.append(coordinator_line())
    done = conn.execute("SELECT * FROM tasks WHERE status IN ('done','cancelled') ORDER BY updated_at DESC LIMIT 5")
    lines.append("Recently finished (`status --full` for more):")
    lines += [f"  T{t['id']} {t['status']} {t['updated_at']} {t['ticket'] or '-'} {t['title']}" for t in done] or ["  none"]
    return "\n".join(lines)


def task_line(conn, t, open_questions):
    """One open task for the digest: what it waits on is the user (an open question, or a task in waiting_user), else its running sessions,
    else its PR, else Herdwright."""
    sessions = conn.execute("SELECT * FROM sessions WHERE task_id=? ORDER BY id", (t["id"],)).fetchall()
    running = [s for s in sessions if s["status"] in ("running", "waiting_user")]
    finished = [s for s in sessions if s["status"] == "finished"]  # DONE reported, wrap-up has not closed it yet
    asked = [f"Q{q['id']}" for q in open_questions if q["task_id"] == t["id"]]
    if asked:
        waits = "you (" + ", ".join(asked) + ")"
    elif t["status"] == "waiting_user":
        waits = "you"
    elif running:
        waits = ", ".join(running_session_word(s) for s in running)
    else:
        waits = "its PR" if t["status"] == "pr_open" else "Herdwright"
    failed = [s for s in sessions if s["status"] == "failed"]  # never briefed: not work that ended
    out = (
        f"T{t['id']} {t['status']} {t['ticket'] or '-'} {t['title']} · waits on {waits} · "
        f"{len(running)} running/{len(finished)} finished/"
        + (f"{len(failed)} failed/" if failed else "")
        + f"{len(sessions) - len(running) - len(finished) - len(failed)} closed sessions"
        + tokens_part(conn, t)
    )
    if e := conn.execute("SELECT * FROM events WHERE task_id=? ORDER BY id DESC LIMIT 1", (t["id"],)).fetchone():
        out += f" · last {e['ts']} [{e['kind']}] {(e['text'].splitlines() or [''])[0][:120]}"
    return out


def running_session_word(s):
    plans = session_plan_files(s)
    done, todo = plan_progress(plans[0]) if plans else (0, 0)
    return f"S{s['id']} {s['hat'] or 'build'}" + (f" {done}/{done + todo}" if plans else "")


# The board (T378): a Needs input strip, then the tasks in these stage columns, in this order. Each display choice is
# one constant so the user can change it (coordinator, Q1109).
BOARD_COLUMNS = ("Backlog", "Planning", "Building", "Verifying", "Reviewing", "Done")
HAT_COLUMNS = {
    "plan": "Planning",
    "build": "Building",
    None: "Building",
    "analyst": "Building",
    "qa": "Verifying",
    "review": "Reviewing",
}  # None: a session from before hats, a build (hwlib.AUTHOR_SESSION)
NOT_STARTED = ("intake", "parked")
DONE_CARDS = 10  # the newest done tasks shown; the rest are counted


def board_data(conn):
    """The board as the page draws it: what waits on the user, oldest first, then every task but the cancelled ones in
    its stage column. No hats, sessions, plan steps or events."""
    columns = {name: [] for name in BOARD_COLUMNS}
    tasks = conn.execute("SELECT * FROM tasks WHERE status NOT IN ('cancelled','done') ORDER BY id").fetchall()
    for t in tasks:
        name, marks = board_column(t, conn.execute("SELECT * FROM sessions WHERE task_id=? AND status!='failed' ORDER BY id", (t["id"],)).fetchall())
        columns[name].append(board_card(conn, t, marks))
    done = conn.execute("SELECT * FROM tasks WHERE status='done' ORDER BY updated_at DESC, id DESC").fetchall()
    columns["Done"] = [board_card(conn, t, []) for t in done[:DONE_CARDS]]
    needs = needs_input(conn, tasks)
    return {
        "updated": now(),
        "needs_input": needs,
        "needs_count": len(one_per_plan(needs)),
        "team_mode": hwlib.team_mode_on(),  # the desktop app names its Workers heading and shows Team chat by it (T501)
        "columns": [
            {
                "name": name,
                "cards": cards,
                "finished": name == "Done",  # the page sets finished work quieter
                "more": len(done) - DONE_CARDS if name == "Done" and len(done) > DONE_CARDS else 0,
            }
            for name, cards in columns.items()
        ],
    }


def board_column(t, sessions):
    """The open task's stage column and its marks: not started is Backlog; else where its running sessions are, else
    where its latest session was. QA running is Verifying even while review runs beside it (coordinator, Q1109)."""
    if t["status"] in NOT_STARTED or not sessions:
        return ("Reviewing", []) if t["status"] == "in_review" else ("Backlog", ["parked"] if t["status"] == "parked" else [])
    hats = {s["hat"] for s in sessions if s["status"] in ("running", "waiting_user")} or {sessions[-1]["hat"]}
    name = "Verifying" if "qa" in hats else max((HAT_COLUMNS[h] for h in hats), key=BOARD_COLUMNS.index)
    marks = (["review also running"] if name == "Verifying" and "review" in hats else []) + (["analysis"] if name == "Building" and "analyst" in hats else [])
    return name, marks


def board_card(conn, t, marks):
    """A task's card: what it is, whether a worker of it runs right now and its cost so far (all four kinds of token
    summed)."""
    tt = task_tokens(conn, t["id"])
    running = conn.execute("SELECT 1 FROM sessions WHERE task_id=? AND status='running' LIMIT 1", (t["id"],)).fetchone()
    return {
        "task": f"T{t['id']}",
        "title": t["title"],
        "ticket": t["ticket"],
        "marks": marks,
        "running": bool(running),
        "tokens": history.compact(sum(tt["total"].values())) if tt["counted"] else None,
        "not_counted": not_counted_note(tt["not_counted"]),
    }


def needs_input(conn, tasks):
    """What waits on the user, oldest first: open questions, tasks waiting on them with no question, plans awaiting
    their approval and PRs ready for their review (user, Q1094: "ready for review is also kind of needs input")."""
    qs = conn.execute(
        "SELECT q.* FROM questions q LEFT JOIN tasks t ON t.id=q.task_id WHERE q.status='open' AND t.status IS NOT 'cancelled' ORDER BY q.id"
    ).fetchall()  # cancelled work is hidden (Q1109)
    asked = {q["task_id"] for q in qs}
    items = [question_item(q) for q in qs]
    for t in tasks:
        if t["status"] == "waiting_user" and t["id"] not in asked:
            items.append(needs_item(t, "waiting on you"))
        if plan_awaits_approval(conn, t["id"]):
            items.append(needs_item(t, "plan awaiting approval"))
        if t["status"] == "pr_open":
            pr = conn.execute("SELECT pr_url FROM sessions WHERE task_id=? AND pr_url IS NOT NULL ORDER BY id DESC LIMIT 1", (t["id"],)).fetchone()
            items.append(needs_item(t, "ready for review", pr and pr["pr_url"]))
    return sorted(items, key=lambda item: item["since"])


def one_per_plan(items):
    """The items as the user is brought them (T434 D2): a plan to approve takes its task's open questions along."""
    planned = {i["task"] for i in items if i["kind"] == "plan awaiting approval"}
    return [i for i in items if not (i["kind"] == "question" and i["task"] in planned)]


def question_item(q):
    """An open question on the board: with its options as parts when it is in the option form (T423, Q1207)."""
    item = {"task": q["task_id"] and f"T{q['task_id']}", "kind": "question", "text": f"Q{q['id']} {question_line(q)}", "url": None, "since": q["asked_at"]}
    if parts := question_parts(q["question"]):
        item.update(text=f"Q{q['id']} {parts[0]}", options=parts[1])
    return item


def needs_item(t, kind, url=None):
    return {"task": f"T{t['id']}", "kind": kind, "text": t["title"], "url": url, "since": t["updated_at"]}


def plan_awaits_approval(conn, tid):
    """Whether the user switched plan approval on and the task's latest written plan was checked but not approved:
    the wait `hwlib.build_wait_problem` reports. Not while a plan session writes that plan again: its new plan is
    checked afresh (T389), and a build spawn is refused meanwhile as one writer per worktree."""
    plans = hwlib.written_plans(conn, tid)
    if (
        not hwlib.plan_approval()
        or not plans
        or conn.execute(
            "SELECT 1 FROM sessions WHERE task_id=? AND hat=? AND plan=? AND status IN ('running','waiting_user')", (tid, hwlib.PLAN_HAT, plans[0]["plan"])
        ).fetchone()
    ):
        return False
    return hwlib.plan_recorded(conn, tid, plans[0], "plan-check") and not hwlib.plan_recorded(conn, tid, plans[0], "plan-approve")


def write_status(conn):
    if holds_lock():  # read-only sessions never write
        STATUS_PATH.write_text(render_status(conn))
