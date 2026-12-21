# bin/hw part: tasks. It runs inside bin/hw's own namespace (see PARTS there), not as a module of its own.
# ---------------------------------------------------------------- commands

TASK_FIELDS = ("title", "ticket", "worktype", "description", "status", "size", "token_cap")
TOKEN_CAP_FORM = re.compile(r"([0-9]+(?:\.[0-9]+)?)([kMG]?)")
TOKEN_UNITS = {"": 1, "k": 1_000, "M": 1_000_000, "G": 1_000_000_000}


def parse_token_cap(value):
    """A cap as `task set` takes it (`20M`, `500k`, `2G`, `1500000`, or `off`) in tokens; None for off."""
    if value == "off":
        return None
    m = TOKEN_CAP_FORM.fullmatch(value)
    return int(float(m.group(1)) * TOKEN_UNITS[m.group(2)]) if m else None


def cap_text(n):
    """A cap as the user writes it: 20M, 1.5M, 500k."""
    for unit in ("G", "M", "k"):
        if n >= TOKEN_UNITS[unit]:
            return f"{n / TOKEN_UNITS[unit]:g}{unit}"
    return str(n)


def token_caps_on():
    """False once the user lifted the cap for every task (`configure --token-cap off`); each task's own cap holds again
    with `configure --token-cap on`."""
    return hwlib.settings().get("token_caps") is not False


CAP_QUESTION = "TOKEN CAP"  # how the watcher's question about a task at its cap starts
TOKEN_REFRESH_SECONDS = 60  # the watcher brings the token index up to date at most this often, only when tokens_wanted


def task_over_cap(conn, tid):
    """(task, its total tokens) when the task's cap holds and its total reached it; None otherwise."""
    t = conn.execute("SELECT * FROM tasks WHERE id=?", (tid,)).fetchone()
    if not t or t["token_cap"] is None or not token_caps_on():
        return None
    tt = task_tokens(conn, tid)
    total = sum(tt["total"].values())
    return (t, tt["total"]) if total >= t["token_cap"] else None


def task_over_cap_possible(conn, tid):
    """Whether the task has a cap that holds: only then does the watcher need fresh token figures."""
    t = conn.execute("SELECT token_cap FROM tasks WHERE id=?", (tid,)).fetchone()
    return bool(t) and t["token_cap"] is not None and token_caps_on()


HANDOVER_TOKENS = 300_000  # default hand-over level (T392 D1): above every non-build peak, below where builds ran out
HANDOVER_IGNORED = 50_000  # past the level by this much without a hand-over: the coordinator is woken (T392 D5)


def handover_level():
    """The context size at which a build is asked to hand over: `handover_tokens` in the profile's settings (a number,
    or "off": None), HANDOVER_TOKENS when absent."""
    value = hwlib.settings().get("handover_tokens", HANDOVER_TOKENS)
    return None if value == "off" else int(value)


COMPACT_TOKENS = 100_000  # default size at which the coordinator's own session is compacted (T448: the user, Q1294)


def compaction_level():
    """The context size, in tokens, at which the coordinator's session is compacted (the app does it; in a terminal
    the coordinator is told: `hook turn-start`): `coordinator_compact_tokens` in the profile's settings, COMPACT_TOKENS
    when absent; 0 switches it off."""
    return int(hwlib.settings().get("coordinator_compact_tokens", COMPACT_TOKENS))


def cmd_compaction_level(args):
    """compaction-level — print compaction_level(): the desktop app asks it when it starts the coordinator."""
    print(compaction_level())


def tokens_wanted(conn, sessions):
    """Whether the watcher needs fresh token figures: a task's cap holds, or a build runs while hand-over is on."""
    return any(task_over_cap_possible(conn, s["task_id"]) or (s["hat"] == "build" and handover_level()) for s in sessions)


def handover_check(conn, s, state, alerts):
    """The watcher's hand-over check for one live build (T392): once its context (the last call of its own transcript)
    reaches the level and it is working, it is told once to write its note and run `hw-employee handover`; one that
    is past the level by HANDOVER_IGNORED without handing over returns one line for the coordinator, once."""
    level = handover_level()
    if s["hat"] != "build" or not level or hwlib.handed_over(conn, s["id"]):
        return None
    context = (token_index()["sessions"].get(f"S{s['id']}") or {}).get("context")
    if not context or context < level:
        return None
    seen = alerts.setdefault(s["id"], {})
    if not seen.get("handover_asked"):
        if state != "working":
            return None
        seen["handover_asked"] = context
        note = hwlib.handover_note(s["task_id"], s["id"])
        try:
            ok, error = prompt_worker(
                s["agent"],
                (
                    f"Your context is {history.compact(context)} tokens, past the hand-over level of {history.compact(level)}: "
                    "hand over to a fresh session now. Stop at a safe point in your current plan step and tick what is done; "
                    f"write your hand-over note at {note} (where you are, what is half done, what the next session must do "
                    f"first, anything it must not redo); run `{HW_HOME}/bin/hw-employee handover`; then end your turn with "
                    "HW:WAITING (hand-over). Herdwright then closes this session keeping the worktree, uncommitted files "
                    "included, and starts a fresh build there that reads your note."
                ),
            )
        except (Exception, SystemExit) as e:
            ok, error = False, f"{type(e).__name__}: {e}"
        log_event(
            conn,
            s["task_id"],
            "handover-asked",
            f"S{s['id']} asked to hand over at {history.compact(context)} "
            f"context (level {history.compact(level)})" + ("" if ok else f" (the prompt failed: {error.strip()[:200]})"),
        )
        return None
    if context >= level + HANDOVER_IGNORED and not seen.get("handover_woken"):
        seen["handover_woken"] = True
        return f"asked to hand over at {history.compact(seen['handover_asked'])} context and has not: now at {history.compact(context)}; check its screen"
    return None


def token_cap_hold(conn, tid):
    """Why no session of the task may be started or prompted (it reached its token cap, which is not lifted), or None."""
    if not (over := task_over_cap(conn, tid)):
        return None
    t, total = over
    return (
        f"T{tid} is stopped at its token cap ({history.compact(sum(total.values()))} of {cap_text(t['token_cap'])}): "
        f"nothing is started or prompted for it until the cap is lifted (`bin/hw task set T{tid} token_cap=off` or a "
        "higher cap) or lifted for every task (`bin/hw configure --token-cap off`)"
    )


def token_cap_check(conn, s, state, alerts):
    """The watcher's cap check for one live session: each time the task's total crosses its cap, one question for the
    user; then each session of the task seen `working` is told, once per crossing, to stop at the end of its current
    step. A new cap value, or a cap that holds again after it was lifted or its question answered, is a new crossing.
    Idle sessions are not prompted: the hold (token_cap_hold) keeps them idle. Returns an event or None."""
    asked = alerts.setdefault("token_cap", {})
    if not (over := task_over_cap(conn, s["task_id"])):
        asked.pop(str(s["task_id"]), None)
        return None
    t, total = over
    tid, cap, event = t["id"], t["token_cap"], None
    cap_was, qid = asked.get(str(tid)) or [None, None]
    still_open = qid and conn.execute("SELECT 1 FROM questions WHERE id=? AND status='open'", (qid,)).fetchone()
    if cap_was != cap or not still_open:  # a new cap, or its question answered while the cap holds: a new crossing
        qid = add_question(
            conn,
            tid,
            None,
            (
                f"{CAP_QUESTION} T{tid}: the task has used {fmt_usage(total)}, at or over its token cap of {cap_text(cap)}. "
                "Its working sessions were told to stop at the end of their current step, and nothing new is started or "
                f"prompted for it. To go on, lift the cap for this task (`bin/hw task set T{tid} token_cap=off`, or a higher "
                "cap) or for every task (`bin/hw configure --token-cap off`), then answer this question with `bin/hw relay`."
            ),
        )
        asked[str(tid)] = [cap, qid]  # the crossing: its cap and its question
        event = f"T{tid} · reached its token cap ({history.compact(sum(total.values()))} of {cap_text(cap)}): stopped, Q{qid} asks the user"
    seen = alerts.setdefault(s["id"], {})
    if state == "working" and seen.get("cap_stopped") != asked[str(tid)]:
        seen["cap_stopped"] = asked[str(tid)]
        try:
            ok, error = prompt_worker(
                s["agent"],
                (
                    f"Your task T{tid} reached its token cap ({history.compact(sum(total.values()))} of {cap_text(cap)}). "
                    "Stop at the end of your current plan step: tick it, record where you are, and end your turn with "
                    "HW:WAITING (token cap). Do not start the next step: Herdwright tells you when to go on."
                ),
            )
        except (Exception, SystemExit) as e:
            ok, error = False, f"{type(e).__name__}: {e}"
        log_event(conn, tid, "prompt", f"S{s['id']} told to stop at its step's end: token cap" + ("" if ok else f" (the prompt failed: {error.strip()[:200]})"))
    return event


def cap_note(t):
    """How a task's cap shows: `20M`, with a note when every cap is lifted; empty without a cap."""
    if t["token_cap"] is None:
        return ""
    return cap_text(t["token_cap"]) + ("" if token_caps_on() else " (lifted for every task)")


def task_field_problem(key, value):
    """Why a task's `key` cannot be `value`, or None."""
    if key not in TASK_FIELDS:
        return f"cannot set '{key}' on a task"
    if key == "status" and value not in TASK_STATES:
        return f"status must be one of {TASK_STATES}"
    if key == "token_cap" and value != "off" and not parse_token_cap(value):
        return f"token_cap is a number of tokens, all four kinds together: <n>, <n>k, <n>M or <n>G (e.g. 20M), or off for no cap; not '{value}'"
    if key == "size" and value not in hwlib.TASK_SIZES:
        return (
            f"size is {' or '.join(hwlib.TASK_SIZES)}, not '{value}': a normal task runs plan, build, qa and review; "
            "the build of a small one writes its own plan"
        )
    return None


def cmd_task(args):
    if not args:
        die("task add|set|show|list")
    sub, rest = args[0], args[1:]
    conn = db()
    if sub in ("add", "set"):
        require_lock()
    if sub == "add":
        kv = parse_kv(rest)
        if "title" not in kv:
            die("task add title=... [ticket=<ticket-id>] [worktype=<e.g. story>] [description=...] [status=intake] [size=normal|small]")
        for k, v in sorted(kv.items()):
            if problem := task_field_problem(k, v):
                die(problem)
        ts = now()
        cur = conn.execute(
            "INSERT INTO tasks(title,ticket,worktype,description,status,size,token_cap,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?)",
            (
                kv["title"],
                kv.get("ticket"),
                kv.get("worktype"),
                kv.get("description"),
                kv.get("status", "intake"),
                kv.get("size", hwlib.TASK_SIZES[0]),
                parse_token_cap(kv.get("token_cap", "off")),
                ts,
                ts,
            ),
        )
        log_event(conn, cur.lastrowid, "created", kv["title"])
        hwchat.announce_task(conn, cur.lastrowid)  # the coordinator posts the task in the team chat (a team task only)
        print(f"T{cur.lastrowid}")
    elif sub == "set":
        tid, kv = task_number(rest[0]), parse_kv(rest[1:])
        get_task(conn, tid)
        for k, v in kv.items():
            if problem := task_field_problem(k, v):
                die(problem)
            conn.execute(f"UPDATE tasks SET {k}=? WHERE id=?", (parse_token_cap(v) if k == "token_cap" else v, tid))
            log_event(conn, tid, "update", f"{k} → {v}")
        touch_task(conn, tid)
    elif sub == "show":
        tid = task_number(rest[0])
        t = get_task(conn, tid)
        token_index(refresh=True)
        print(
            f"T{t['id']} · {t['ticket'] or 'no-ticket'} · {t['title']}\n"
            f"status {t['status']} · worktype {t['worktype'] or '-'} · size {t['size'] or '-'}"
            + (f" · token cap {cap_note(t)}" if cap_note(t) else "")
            + f" · created {t['created_at']}"
            f" · updated {t['updated_at']}" + (f"\n{t['description']}" if t["description"] else "")
        )
        sessions = conn.execute("SELECT * FROM sessions WHERE task_id=? ORDER BY id", (tid,)).fetchall()
        live = live_agents() if any(s["status"] in ("running", "waiting_user") for s in sessions) else {}
        print(
            "sessions:",
            *[session_line(s, live) + (f" · hat {s['hat']}" if s["hat"] else "") + (f" · verdict {s['verdict']}" if s["verdict"] else "") for s in sessions]
            or ["- none"],
            sep="\n",
        )
        if sessions:
            tt = task_tokens(conn, tid)
            steps = sorted(tt["by_step"].items(), key=lambda kv: STEPS.index(kv[0]) if kv[0] in STEPS else len(STEPS))
            total = fmt_usage(tt["total"]) if tt["counted"] else "none counted"
            print(
                "tokens by step:",
                *[f"  {step:<8} {fmt_usage(u)}" for step, u in steps],
                f"  {'total':<8} {total}" + (f" ({not_counted_note(tt['not_counted'])})" if tt["not_counted"] else ""),
                sep="\n",
            )
        print("questions (whole text: q show <Q>):")
        for q in conn.execute("SELECT * FROM questions WHERE task_id=?", (tid,)):
            print(f"  Q{q['id']} [{q['status']}] {question_line(q)}")
        print("events:")
        for e in conn.execute("SELECT * FROM events WHERE task_id=? ORDER BY id", (tid,)):
            print(f"  {e['ts']} [{e['kind']}] {e['text']}")
    elif sub == "list":
        allrows = "--all" in rest
        q = "SELECT * FROM tasks" + ("" if allrows else f" WHERE status IN ({','.join('?' * len(OPEN_TASK_STATES))})") + " ORDER BY id"
        for t in conn.execute(q, () if allrows else OPEN_TASK_STATES):
            print(f"T{t['id']:<4} {t['status']:<13} {t['ticket'] or '-':<10} {t['title']}")
    else:
        die(f"unknown task subcommand {sub}")
    conn.commit()
    write_status(conn)


READY_EYES = 3  # the two or three lines most worth the user's eyes (T375, P1/P2)
READY_FILES = 5  # file names shown in "What changed"; the rest are counted
FINDING_LINE = re.compile(r"^\s*- (\[[^\]]+\] .+)$", re.M)  # a findings draft's `- [<tag>] path:line text`


def one_line(text, width=160):
    first = (text or "").strip().splitlines()[0] if (text or "").strip() else ""
    return first if len(first) <= width else first[: width - 1] + "…"


def session_records(conn, tid, s):
    """(done summary, findings file) of session s, each None when not recorded. The summary is on the session
    (record_block). Recorded before that, its done event is the last one between its own spawn and close events that
    no other session's close came after (Herdwright closes a session right after its done)."""
    tag, done, findings, inside, between = f"S{s['id']} ", s["summary"], None, False, None
    for e in conn.execute("SELECT kind, text FROM events WHERE task_id=? AND kind IN ('spawn','close','done','findings') ORDER BY id", (tid,)):
        ours = e["text"].startswith(tag)
        if e["kind"] == "spawn" and ours:
            inside = True
        elif e["kind"] == "close":
            done, inside, between = done or (between if ours else None), inside and not ours, None
        elif e["kind"] == "done" and inside:
            between = e["text"]
        elif e["kind"] == "findings" and ours and ": " in e["text"]:
            findings = Path(e["text"].split(": ", 1)[1].strip())
    return done, findings


def merge_commit(git, sha, into):
    """The merge commit on `into` whose second parent is the branch head `sha` (a prefix), or None."""
    for line in git("log", "--merges", "--ancestry-path", "--format=%H %P", f"{sha}..{into}").stdout.splitlines():
        h, *parents = line.split()
        if len(parents) > 1 and parents[1].startswith(sha):
            return h
    return None


def changed_files(conn, tid, s):
    """The files the task's branch changes, read-only from git in its worktree, or in Herdwright's checkout (where
    `merge` merges by default) once a wrap-up removed it: once merged, the merge commit the task's merge event names
    (its branch may be gone), else the branch against its base. None when git has neither."""
    if not s:
        return None
    where = s["worktree"] if Path(s["worktree"]).is_dir() else str(HW_HOME)

    def git(*a):
        return run(["git", "-C", where, *a], check=False)

    merged = conn.execute("SELECT text FROM events WHERE task_id=? AND kind='merge' ORDER BY id DESC", (tid,)).fetchone()
    m = merged and re.match(r"\S+ ([0-9a-f]{7,}) into ([^\s;]+)", merged["text"])
    h = m and merge_commit(git, m[1], m[2])
    r = git("diff", "--name-only", f"{h}^1...{h}^2" if h else f"{s['base']}...{s['branch']}")
    return r.stdout.split() if r.returncode == 0 else None


def qa_gaps(text):
    """The cases of a QA report (hw-qa's `### <n>. <case>` ... `Result:`) that QA skipped or was blocked on."""
    out = []
    for case in text.split("\n### ")[1:]:
        if m := re.search(r"^Result: (skipped|blocked)\b", case, re.M):
            out.append(f"QA could not check: {case.splitlines()[0].strip()} ({m[1]})")
    return out


def cmd_ready(args):
    """`ready <T>`: the message for the user on a finished task, from its records only (T375): what changed, how QA
    proved it, what review found (the latest round of each), and the lines most worth their eyes, in a fixed order:
    unfixed review findings, what QA could not check, the workers' follow-ups. Reads; changes no record."""
    if not args:
        die("ready <T>")
    tid = task_number(args[0])
    conn = db()
    try:
        t = get_task(conn, tid)
        token_index(refresh=True)  # a session that just finished counts (T380, E4)
        print(ready_message(conn, tid, t))
    finally:
        conn.close()  # tests run many commands in one process: an open connection warns into their output


def without_you(conn, tid):
    """The ready message's one line on what the standing go-aheads did for task tid, or None: the latest plan approval
    when it was by rule, the conductor's merge and its core sync (hwconductor: merge_clean)."""

    def latest(kind, like):
        row = conn.execute("SELECT text FROM events WHERE task_id=? AND kind=? AND text LIKE ? ORDER BY id DESC", (tid, kind, like)).fetchone()
        return row["text"] if row else None

    approval = conn.execute("SELECT text FROM events WHERE task_id=? AND kind='plan-approve' ORDER BY id DESC", (tid,)).fetchone()
    merged = latest("conductor", "merged % without the user")
    synced = latest("conductor", "core sync after merge: % carried to main")
    parts = (
        (["plan approved by rule"] if approval and APPROVED_BY_RULE in approval["text"] else [])
        + ([merged.removesuffix(" without the user")] if merged else [])
        + ([synced.removeprefix("core sync after merge: ")] if synced else [])
    )
    return "Without you: " + "; ".join(parts) if parts else None


def ready_message(conn, tid, t):
    """The text of `ready` for task t."""
    rounds = {
        hat: conn.execute("SELECT * FROM sessions WHERE task_id=? AND hat=? ORDER BY id", (tid, hat)).fetchall() for hat in ("plan", "build", "review", "qa")
    }
    latest = {hat: rs[-1] for hat, rs in rounds.items() if rs}

    def rnd(hat):
        return f"round {len(rounds[hat])} of {len(rounds[hat])}"

    def records(hat):
        return session_records(conn, tid, latest[hat]) if hat in latest else (None, None)

    lines = [f"T{tid} ready for you: {t['title']}"]
    tt = task_tokens(conn, tid)
    lines.append(
        "Tokens: "
        + (fmt_usage(tt["total"]) if tt["counted"] else "none counted")
        + (f" ({not_counted_note(tt['not_counted'])})" if tt["not_counted"] else "")
        + " · expected"
        + (f" for a {t['size']} task" if t["size"] else "")
        + f": {expected_tokens(conn, t)}"
    )
    done, _ = records("build")
    lines.append("What changed: " + (f"{one_line(done) or 'none recorded'} (build {rnd('build')})" if "build" in latest else "none recorded"))
    last = conn.execute("SELECT * FROM sessions WHERE task_id=? ORDER BY id DESC", (tid,)).fetchone()
    files = changed_files(conn, tid, last)
    lines.append(
        f"  Files ({len(files)}): " + ", ".join(files[:READY_FILES]) + (f" and {len(files) - READY_FILES} more" if len(files) > READY_FILES else "")
        if files
        else "  Files: none recorded"
    )
    eyes = []
    qa_done, qa_file = records("qa")
    lines.append(
        "How QA proved it: "
        + (f"{latest['qa']['verdict'] or 'no verdict'} ({rnd('qa')}): {one_line(qa_done) or 'none recorded'}" if "qa" in latest else "none recorded")
    )
    _, review_file = records("review")
    if "review" not in latest:
        lines.append("What review found: none recorded")
    else:
        verdict = latest["review"]["verdict"] or "no verdict"
        if review_file is None:
            lines.append(f"What review found: {verdict}, no findings file ({rnd('review')})")
        elif not review_file.is_file():
            lines.append(f"What review found: {verdict} ({rnd('review')}), findings file missing: {review_file}")
        else:
            found = FINDING_LINE.findall(review_file.read_text(errors="replace"))
            lines.append(f"What review found: {verdict}, {len(found)} finding{'' if len(found) == 1 else 's'} ({rnd('review')}): {review_file}")
            eyes += [f"review: {one_line(f)}" for f in found]
    if qa_file and qa_file.is_file():
        eyes += qa_gaps(qa_file.read_text(errors="replace"))
    ids = {f"S{s['id']}" for s in latest.values()}
    for e in conn.execute("SELECT text FROM events WHERE task_id=? AND kind='follow-ups' ORDER BY id", (tid,)):
        sid, _, text = e["text"].partition(": ")
        if sid in ids and f"follow-up: {one_line(text)}" not in eyes:
            eyes.append(f"follow-up: {one_line(text)}")
    lines += [line] if (line := without_you(conn, tid)) else []
    lines.append("Worth your eyes:")
    lines += [f"  - {e}" for e in eyes[:READY_EYES]] or ["  - nothing flagged"]
    if len(eyes) > READY_EYES:
        lines.append(f"  - and {len(eyes) - READY_EYES} more")
    return "\n".join(lines)


def cmd_log(args):
    if len(args) < 2:
        die("log <task-id|-> <text> [kind=note]")
    conn = db()
    require_lock()
    tid = None if args[0] == "-" else task_number(args[0])
    kind = "note"
    text_parts = []
    for a in args[1:]:
        if a.startswith("kind="):
            kind = a[5:]
        else:
            text_parts.append(a)
    log_event(conn, tid, kind, " ".join(text_parts))
    if tid:
        touch_task(conn, tid)
    conn.commit()
    write_status(conn)


def add_question(conn, tid, sid, text):
    """Record an open question for the user; marks the task and session as waiting on them."""
    cur = conn.execute("INSERT INTO questions(task_id,session_id,question,asked_at) VALUES (?,?,?,?)", (tid, sid, text, now()))
    if tid:
        log_event(conn, tid, "question", f"Q{cur.lastrowid}: {text}")
        conn.execute("UPDATE tasks SET status='waiting_user' WHERE id=? AND status='active'", (tid,))
        touch_task(conn, tid)
    if sid:
        conn.execute("UPDATE sessions SET status='waiting_user', updated_at=? WHERE id=?", (now(), sid))
    return cur.lastrowid


def question(conn, ref):
    q = conn.execute("SELECT * FROM questions WHERE id=?", (int(str(ref).lstrip("Q")),)).fetchone() if re.fullmatch(r"Q?\d+", str(ref)) else None
    if not q:
        die(f"no question {ref}")
    return q


def answer_question(conn, q, ans, delivered=False, resume=None, by=None):
    """Record the user's answer; the task stops waiting once none of its questions is open, and so does the session
    when `resume` (default: `delivered`) says it works again. `delivered`: the session that asked was just prompted
    with it. Otherwise it is left for that session to read (`hw-employee answers`), and the watcher prompts it once it
    is idle and a slot is free (deliver_answers), which sets it running. A question no session asked has nobody to
    deliver to. `by`: hwlib.HERDWRIGHT_ANSWER for Herdwright's own answer, None for the user's."""
    conn.execute(
        "UPDATE questions SET answer=?, status='answered', answered_at=?, delivered_at=?, answered_by=? WHERE id=?",
        (ans, now(), now() if delivered or not q["session_id"] else None, by, q["id"]),
    )
    if q["task_id"]:
        log_event(conn, q["task_id"], "answer", f"Q{q['id']}: {ans}")
        touch_task(conn, q["task_id"])
        still_open = conn.execute("SELECT COUNT(*) FROM questions WHERE task_id=? AND status='open'", (q["task_id"],)).fetchone()[0]
        if not still_open:
            conn.execute("UPDATE tasks SET status='active' WHERE id=? AND status='waiting_user'", (q["task_id"],))
    if q["session_id"]:
        still_open = conn.execute("SELECT COUNT(*) FROM questions WHERE session_id=? AND status='open'", (q["session_id"],)).fetchone()[0]
        if not still_open and (delivered if resume is None else resume):
            conn.execute("UPDATE sessions SET status='running', updated_at=? WHERE id=? AND status='waiting_user'", (now(), q["session_id"]))


def fenced(kind, body=""):
    """A fenced block the app draws (app/src/main/reply.ts), its fence longer than any run of backticks inside."""
    fence = "`" * max(3, 1 + max((len(r) for r in re.findall(r"`+", body)), default=0))
    return f"{fence}{kind}\n{body + chr(10) if body else ''}{fence}\n"


def question_block(q):
    parts = question_parts(q["question"])
    body = (
        "\n".join([parts[0], *(f"{'*' if o['recommended'] else '-'} {o['label']}" + (f": {o['why']}" if o["why"] else "") for o in parts[1])])
        if parts
        else q["question"]
    )
    return fenced(f"question Q{q['id']}", body)


def cmd_next(args):
    """The oldest item that needs the user, ready to paste into the conversation as one message (T434): a question as
    a block the app answers, a plan with its task's open questions and an approve block, a PR with its link."""
    conn = db()
    tasks = conn.execute("SELECT * FROM tasks WHERE status NOT IN ('cancelled','done') ORDER BY id").fetchall()
    items = one_per_plan(needs_input(conn, tasks))
    if not items:
        print("Nothing needs you.")
        return
    item, title = items[0], dict((f"T{t['id']}", t["title"]) for t in tasks)
    if item["kind"] == "question":
        q = question(conn, item["text"].split()[0])
        print(f"1 of {len(items)} · {item['task'] or 'no task'} · question\n\n{question_block(q)}", end="")
    elif item["kind"] == "plan awaiting approval":
        qs = conn.execute("SELECT * FROM questions WHERE task_id=? AND status='open' ORDER BY id", (task_number(item["task"]),)).fetchall()
        blocks = [fenced(f"plan {item['task']}"), *map(question_block, qs), fenced(f"approve {item['task']}")]
        print(f"1 of {len(items)} · {item['task']} · plan to approve: {title[item['task']]}\n\n" + "\n".join(blocks), end="")
    else:
        print(f"1 of {len(items)} · {item['task']} · {item['kind']}: {title[item['task']]}" + (f"\n\n{item['url']}" if item["url"] else ""))


def cmd_q(args):
    if not args:
        die("q add <task-id|-> <question> [session=S] | q answer <qid> [--herdwright] <answer> | q list | q show <qid>")
    sub, rest = args[0], args[1:]
    conn = db()
    if sub in ("add", "answer"):
        require_lock()
    if sub == "add":
        tid = None if rest[0] == "-" else task_number(rest[0])
        sid = None
        parts = []
        for a in rest[1:]:
            if a.startswith("session="):
                sid = int(a[8:].lstrip("S"))
            else:
                parts.append(a)
        print(f"Q{add_question(conn, tid, sid, ' '.join(parts))}")
    elif sub == "answer":
        by = hwlib.HERDWRIGHT_ANSWER if "--herdwright" in rest else None
        rest = [a for a in rest if a != "--herdwright"]
        q = question(conn, rest[0])
        answer_question(conn, q, " ".join(rest[1:]), by=by)
        if q["session_id"]:
            print(f"recorded Q{q['id']}: S{q['session_id']} reads it with `hw-employee answers`, or the watcher prompts it once it is idle")
    elif sub == "list":
        for q in conn.execute("SELECT * FROM questions WHERE status='open' ORDER BY id"):
            ids = [f"{p}{q[k]}" for p, k in (("Q", "id"), ("T", "task_id"), ("S", "session_id")) if q[k] is not None]
            print(f"{' '.join(ids)} {q['asked_at']}: {question_line(q)}")
    elif sub == "show":
        q = question(conn, rest[0] if rest else "")
        print(f"Q{q['id']} [{q['status']}] T{q['task_id'] or '-'} S{q['session_id'] or '-'} asked {q['asked_at']}:\n{q['question']}")
        if q["answer"]:
            print(f"answered {q['answered_at']}:\n{q['answer']}")
        return
    else:
        die(f"unknown q subcommand {sub}")
    conn.commit()
    write_status(conn)


def slugify(s, n=40):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:n].strip("-")


def worker_rules_text(hat):
    """Core worker rules + the profile's rules.md sections for `hat`, with {{HW_HOME}} / {{PROFILE}} filled in.
    A profile from before the rename still writes {{ZED_HOME}}, `ZED_*`, `ZED:` markers and `zed-*` helpers
    (issue #13): render those under the current names, leaving rules.md itself as written."""
    text = CORE_WORKER_RULES.read_text()
    if PROFILE_RULES.exists():
        text += "\n\n" + hwlib.profile_rules_for(hat, PROFILE_RULES.read_text())
    text = re.sub(r"\bZED_", "HW_", text)
    text = re.sub(r"\bZED:", "HW:", text)
    text = re.sub(r"\bbin/zed\b", "bin/hw", text)
    text = re.sub(r"\bzed-", "hw-", text)
    return text.replace("{{HW_HOME}}", str(HW_HOME)).replace("{{PROFILE}}", str(PROFILE_DIR))
