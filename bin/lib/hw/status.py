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
    """The digest's token part of a task line: its total so far, kept apart by kind; empty for a task with no session."""
    tt = task_tokens(conn, t["id"])
    if not tt["counted"] and not tt["not_counted"]:
        return ""
    figure = f"tokens {fmt_usage(tt['total'])}" if tt["counted"] else "tokens"
    return f" · {figure}" + (f" ({not_counted_note(tt['not_counted'])})" if tt["not_counted"] else "")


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


def spend_rows(conn):
    """What each closed session cost, one record per session."""
    return [json.loads(r[0]) for r in conn.execute("SELECT record FROM spend ORDER BY session_id")]


def save_spend(conn, row):
    """Keep one record per session, so nothing is counted twice: the later one, with the larger token count (Q1551)."""
    if old := conn.execute("SELECT record FROM spend WHERE session_id=?", (row["session"],)).fetchone():
        tokens = json.loads(old[0])["tokens"]
        if sum((tokens or {}).values()) > sum((row["tokens"] or {}).values()):
            row = row | {"tokens": tokens}
    conn.execute("INSERT OR REPLACE INTO spend VALUES (?,?)", (row["session"], json.dumps(row)))


def record_spend(conn, s):
    """Record what a session cost (tokens), how long it ran and how far its plan got, when it is closed."""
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
    save_spend(conn, row)
    conn.commit()  # kept even when the close fails later, and no write is open while herdr is called


def spend_line(conn, task_id, rows):
    """Spend against plan progress for a task, from its closed sessions' spend records."""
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
    spent = spend_rows(conn)
    lines = ["# Herdwright status", "", f"_Generated {now()} from the task DB (`bin/hw status`). Do not edit by hand._", ""]

    items = needs_input(conn)
    queued = waiting_for_a_slot(conn)
    lines += ["## Waiting on you", "", *([f"- {line}" for line in needs_lines(items)] or ["- Nothing."]), ""]

    def task_block(t):
        note = waiting_note(conn, t, items, queued)
        out = [
            f"### T{t['id']} · {t['ticket'] or 'no-ticket'} · {t['title']}",
            f"- status: **{t['status']}**{f' · {note}' if note else ''} · worktype: {t['worktype'] or '-'} · updated {t['updated_at']}",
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
        if line := spend_line(conn, t["id"], spent):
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
        result = result_line(conn, t)
        lines.append(
            f"- T{t['id']} {t['ticket'] or ''} {t['title']} — {t['status']} {t['updated_at']}"
            + (f" — {', '.join(prs)}" if prs else "")
            + (f" — {result}" if result else "")
        )
    lines.append("")
    return "\n".join(lines)


def question_line(q, width=200):
    """A question as lists show it: its first line, cut at `width`, with … when there is more (`q show` has it all)."""
    lines = q["question"].splitlines() or [""]
    first = lines[0][:width]
    return first + (" …" if len(lines) > 1 or len(lines[0]) > width else "")


OPTION_PART = re.compile(r"^([*-])\s+(.+?)(?::\s+(.+))?$")  # one option of a question: `* Label: why`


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
    """`status`: one line per open task (state, what it waits on, sessions as a count, the last event), what waits on
    the user and the last few finished tasks. Every detail is in `status --full` and STATUS.md."""
    items = needs_input(conn)
    queued = waiting_for_a_slot(conn)
    lines = [f"Herdwright status {now()} (one line per task; every session, plan and event: `status --full` or STATUS.md)"]
    lines += ["Waiting on you:", *([f"  {line}" for line in needs_lines(items)] or ["  nothing"])]
    for header, states in TASK_GROUPS:
        rows = conn.execute(f"SELECT * FROM tasks WHERE status IN ({','.join('?' * len(states))}) ORDER BY id", states).fetchall()
        lines.append(f"{header}:")
        lines += [f"  {task_line(conn, t, items, queued)}" for t in rows] or ["  none"]
    lines.append(coordinator_line())
    done = conn.execute("SELECT * FROM tasks WHERE status IN ('done','cancelled') ORDER BY updated_at DESC LIMIT 5")
    lines.append("Recently finished (`status --full` for more):")
    finished = []
    for t in done:
        result = result_line(conn, t)
        finished.append(f"  T{t['id']} {t['status']} {t['updated_at']} {t['ticket'] or '-'} {t['title']}" + (f" — {result}" if result else ""))
    lines += finished or ["  none"]
    return "\n".join(lines)


def task_line(conn, t, items, queued):
    """One open task for the digest: the sessions it waits on while one of them runs, else that it is waiting (waiting_note)."""
    sessions = conn.execute("SELECT * FROM sessions WHERE task_id=? ORDER BY id", (t["id"],)).fetchall()
    running = [s for s in sessions if s["status"] in ("running", "waiting_user")]
    finished = [s for s in sessions if s["status"] == "finished"]  # DONE reported, wrap-up has not closed it yet
    waits = waiting_note(conn, t, items, queued) or "waits on " + ", ".join(running_session_word(s) for s in running)
    failed = [s for s in sessions if s["status"] == "failed"]  # never briefed: not work that ended
    out = (
        f"T{t['id']} {t['status']} {t['ticket'] or '-'} {t['title']} · {waits} · "
        f"{len(running)} running/{len(finished)} finished/"
        + (f"{len(failed)} failed/" if failed else "")
        + f"{len(sessions) - len(running) - len(finished) - len(failed)} closed sessions"
        + tokens_part(conn, t)
    )
    # a question event quotes the question, which the list holds back while it is new
    if e := conn.execute("SELECT * FROM events WHERE task_id=? AND kind!='question' ORDER BY id DESC LIMIT 1", (t["id"],)).fetchone():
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


# a token's price against an input token's (T539): the board's weekly figure is weighted by it
TOKEN_WEIGHTS = {"input": 1, "cache_write": 2, "cache_read": 0.05, "output": 5}


def weekly_line(conn):
    """The board's header line: how many tasks were done this ISO week and last (by the task's last change) and the
    median of their price-weighted tokens. A task counts only when every session of it has its tokens on record."""
    spent = {r["session"]: r["tokens"] for r in spend_rows(conn)}
    done = {}
    for r in conn.execute("SELECT t.id, t.updated_at, s.id AS session FROM tasks t JOIN sessions s ON s.task_id=t.id WHERE t.status='done'"):
        done.setdefault((r["id"], r["updated_at"]), []).append(spent.get(r["session"]))
    weeks = []
    for name, ago in (("this week", 0), ("last week", 1)):
        week = (datetime.now() - timedelta(weeks=ago)).isocalendar()[:2]
        totals = [
            sum(weight * tokens.get(kind, 0) for tokens in sessions for kind, weight in TOKEN_WEIGHTS.items())
            for (_, updated), sessions in done.items()
            if all(sessions) and datetime.fromisoformat(updated).isocalendar()[:2] == week
        ]
        if not totals:
            weeks.append(f"no finished task {name}")
            continue
        tasks = f"{len(totals)} task{'' if len(totals) == 1 else 's'}"
        weeks.append(f"{history.compact(round(statistics.median(totals)))} {name} ({tasks})")
    return f"Tokens per finished task: {', '.join(weeks)}. Target: 1.1M or less."


def board_data(conn):
    """The board as the page draws it: what waits on the user, oldest first, then every task but the cancelled ones in
    its stage column. No hats, sessions, plan steps or events."""
    columns = {name: [] for name in BOARD_COLUMNS}
    items = needs_input(conn)
    queued = waiting_for_a_slot(conn)
    for t in conn.execute("SELECT * FROM tasks WHERE status NOT IN ('cancelled','done') ORDER BY id").fetchall():
        name, marks = board_column(t, conn.execute("SELECT * FROM sessions WHERE task_id=? AND status!='failed' ORDER BY id", (t["id"],)).fetchall())
        note = waiting_note(conn, t, items, queued)
        columns[name].append(board_card(conn, t, marks + ([note] if note else [])))
    done = conn.execute("SELECT * FROM tasks WHERE status='done' ORDER BY updated_at DESC, id DESC").fetchall()
    columns["Done"] = [board_card(conn, t, [], result_line(conn, t)) for t in done[:DONE_CARDS]]
    return {
        "updated": now(),
        "weekly": weekly_line(conn),
        "needs_input": items,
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


def board_card(conn, t, marks, result=None):
    """A task's card: what it is, whether a worker of it runs right now, its cost so far (all four kinds of token
    summed) and, once done, what came of it."""
    tt = task_tokens(conn, t["id"])
    running = conn.execute("SELECT 1 FROM sessions WHERE task_id=? AND status='running' LIMIT 1", (t["id"],)).fetchone()
    return {
        "task": f"T{t['id']}",
        "title": t["title"],
        "ticket": t["ticket"],
        "marks": marks,
        "running": bool(running),
        "result": result,
        "tokens": history.compact(sum(tt["total"].values())) if tt["counted"] else None,
        "not_counted": not_counted_note(tt["not_counted"]),
    }


QUESTION_HOLD_MINUTES = 2  # a worker's new question is not listed yet: Herdwright may answer it itself (T476, Q1563)


def needs_input(conn):
    """The one list of what waits on the user, oldest first: open questions, tasks waiting on them with no question,
    plans awaiting their approval, PRs ready for their review (user, Q1094: "ready for review is also kind of needs
    input") and an expired login. `status`, `start`, `next`, the board and the notification all read it."""
    qs = conn.execute(
        "SELECT q.* FROM questions q LEFT JOIN tasks t ON t.id=q.task_id WHERE q.status='open' AND t.status IS NOT 'cancelled' ORDER BY q.id"
    ).fetchall()  # cancelled work is hidden (Q1109)
    asked = {q["task_id"] for q in qs}  # a held question counts too: no other item stands in for it
    # asked_at is kept to the minute, so the hold lasts 2 to 3 minutes and never less
    held = (datetime.now() - timedelta(minutes=QUESTION_HOLD_MINUTES)).strftime("%Y-%m-%d %H:%M")
    items = [question_item(q) for q in qs if not (q["session_id"] and q["asked_at"] >= held)]
    for t in conn.execute("SELECT * FROM tasks WHERE status NOT IN ('cancelled','done') ORDER BY id").fetchall():
        if t["status"] == "waiting_user" and t["id"] not in asked:
            items.append(needs_item(t, "waiting on you"))
        if plan_awaits_approval(conn, t["id"]):
            items.append(needs_item(t, "plan awaiting approval"))
        if t["status"] == "pr_open":
            pr = conn.execute("SELECT pr_url FROM sessions WHERE task_id=? AND pr_url IS NOT NULL ORDER BY id DESC LIMIT 1", (t["id"],)).fetchone()
            items.append(needs_item(t, "ready for review", pr and pr["pr_url"]))
    return sorted(items + login_expired_items(conn), key=lambda item: item["since"])


LOGIN_EXPIRED_ITEM = "Claude login expired: run /login"


def login_expired_items(conn):
    """The one item for an expired login, while the watcher's memory of an open session holds it (watch.py login_check)."""
    open_sessions = "SELECT m.value FROM sessions s JOIN watch_memory m ON m.key=CAST(s.id AS TEXT) WHERE s.status IN ('running','waiting_user')"
    shown = [json.loads(value).get("login_expired") for (value,) in conn.execute(open_sessions)]
    since = sorted(at if isinstance(at, str) else now() for at in shown if at)  # an older mark is `true`, with no time
    return [{"task": None, "kind": "waiting on you", "text": LOGIN_EXPIRED_ITEM, "url": None, "since": since[0]}] if since else []


def needs_lines(items):
    """The list as `status` and `start` print it, one line per item."""
    return [f"{i['task'] or '-'} {i['kind']} ({i['since']}): {i['text']}" + (f" {i['url']}" if i["url"] else "") for i in items]


# the first of an idle task's items that applies says why it waits
WAITING_WHY = (
    ("plan awaiting approval", "your approval"),
    ("question", "your answer"),
    ("waiting on you", "your answer"),
    ("ready for review", "your review"),
)


def waiting_for_a_slot(conn):
    """The ids of the tasks that wait for a free slot: a queued spawn, or an answer held while every slot is taken
    (deliver_answers). Read once per render: the queue's query scans the event history."""
    held = []
    if not slot_free(conn):
        held = conn.execute(
            "SELECT task_id FROM sessions s WHERE status='waiting_user' "
            "AND EXISTS (SELECT 1 FROM questions WHERE session_id=s.id AND status='answered' AND delivered_at IS NULL) "
            "AND NOT EXISTS (SELECT 1 FROM questions WHERE session_id=s.id AND status='open')"
        ).fetchall()
    return {r["task_id"] for r in held} | {tid for tid, _, _ in hwconductor.waiting_for_slot(conn)}


def waiting_note(conn, t, items, queued):
    """What an open task says while no worker of it runs: "waiting", with why where code knows it; else None.
    `queued`: waiting_for_a_slot."""
    if conn.execute("SELECT 1 FROM sessions WHERE task_id=? AND status='running'", (t["id"],)).fetchone():
        return None
    kinds = {i["kind"] for i in items if i["task"] == f"T{t['id']}"}
    why = next((why for kind, why in WAITING_WHY if kind in kinds), None)
    if not why and t["id"] in queued:
        why = "a free slot"
    return f"waiting: {why}" if why else "waiting"


def result_line(conn, t):
    """The first sentence of what came of a done task: its latest build's DONE summary, else its latest report."""
    if t["status"] != "done":
        return None
    build = conn.execute("SELECT * FROM sessions WHERE task_id=? AND hat='build' ORDER BY id DESC LIMIT 1", (t["id"],)).fetchone()
    said = build and session_records(conn, t["id"], build)[0]
    if not said:
        latest = conn.execute(
            "SELECT text FROM events WHERE task_id=? AND kind='done' AND text!='(no summary)' ORDER BY id DESC LIMIT 1", (t["id"],)
        ).fetchone()
        said = latest and latest["text"]
    return one_line(re.split(r"(?<=[.!?])\s", (said or "").strip())[0]) or None


def one_per_plan(items):
    """The items as the user is brought them (T434 D2): a plan to approve takes its task's open questions along."""
    planned = {i["task"] for i in items if i["kind"] == "plan awaiting approval"}
    return [i for i in items if not (i["kind"] == "question" and i["task"] in planned)]


def question_item(q):
    """An open question on the board: one in the option form (T423, Q1207) shows its ask alone."""
    item = {"task": q["task_id"] and f"T{q['task_id']}", "kind": "question", "text": f"Q{q['id']} {question_line(q)}", "url": None, "since": q["asked_at"]}
    if parts := question_parts(q["question"]):
        item["text"] = f"Q{q['id']} {parts[0]}"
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
        notify_new(conn)


def notify_new(conn):
    """One notification for each item new to the list. `notified` holds what was told while it stays listed, so neither a
    second writer nor a restarted watcher tells it again, and one herdr did not show is not retried (T541)."""
    listed = {}
    for i in needs_input(conn):
        if i["text"] == LOGIN_EXPIRED_ITEM:
            continue  # listed, never notified (user, T542)
        if i["kind"] == "question":
            key, body = i["text"].split(" ", 1)  # the id is the key and stays out of the notification
        else:
            key, body = f"{i['task']} {i['kind']}", f"{i['kind']}: {i['text']}"
        listed[key] = body
    told = {r["item"] for r in conn.execute("SELECT item FROM notified")}
    if told == set(listed):
        return
    conn.executemany("DELETE FROM notified WHERE item=?", [(key,) for key in told - set(listed)])
    new = [body for key, body in listed.items() if key not in told and conn.execute("INSERT OR IGNORE INTO notified VALUES (?)", (key,)).rowcount]
    conn.commit()  # before herdr: no write lock is held over a call that can take long
    for body in new:
        hwrunner.notify(f"{hwlib.assistant_name()} needs you", body)
