# bin/hw part: tasks. It runs inside bin/hw's own namespace (see PARTS there), not as a module of its own.
# ---------------------------------------------------------------- commands

TASK_FIELDS = ("title", "ticket", "worktype", "description", "status", "size")
TOKEN_REFRESH_SECONDS = 60  # the watcher brings the token index up to date at most this often, only when tokens_wanted


def tokens_wanted(sessions):
    """Whether the watcher needs fresh token figures: a session runs while workers are compacted at a size."""
    return bool(sessions) and hwcompact.size() is not None


def compaction_check(s, alerts):
    """One line for the coordinator, once, when a live worker's context (the last call of its own transcript) is still
    well past the size at which its agent compacts it: the compaction failed or did not bring it down."""
    level = hwcompact.size()
    if not level or s["external"]:
        return None
    context = (token_index()["sessions"].get(f"S{s['id']}") or {}).get("context")
    seen = alerts.setdefault(s["id"], {})
    if not context or context < level + hwcompact.SLACK or seen.get("compaction_told"):
        return None
    seen["compaction_told"] = True
    return f"context is {history.compact(context)}, past the {history.compact(level)} at which it is compacted: check its screen"


def task_field_problem(key, value):
    """Why a task's `key` cannot be `value`, or None."""
    if key not in TASK_FIELDS:
        return f"cannot set '{key}' on a task"
    if key == "status" and value not in TASK_STATES:
        return f"status must be one of {TASK_STATES}"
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
            "INSERT INTO tasks(title,ticket,worktype,description,status,size,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?)",
            (
                kv["title"],
                kv.get("ticket"),
                kv.get("worktype"),
                kv.get("description"),
                kv.get("status", "intake"),
                kv.get("size", hwlib.TASK_SIZES[0]),
                ts,
                ts,
            ),
        )
        log_event(conn, cur.lastrowid, "created", kv["title"])
        print(f"T{cur.lastrowid}")
    elif sub == "set":
        tid, kv = task_number(rest[0]), parse_kv(rest[1:])
        get_task(conn, tid)
        for k, v in kv.items():
            if problem := task_field_problem(k, v):
                die(problem)
            conn.execute(f"UPDATE tasks SET {k}=? WHERE id=?", (v, tid))
            log_event(conn, tid, "update", f"{k} → {v}")
        touch_task(conn, tid)
    elif sub == "show":
        tid = task_number(rest[0])
        t = get_task(conn, tid)
        token_index(refresh=True)
        print(
            f"T{t['id']} · {t['ticket'] or 'no-ticket'} · {t['title']}\n"
            f"status {t['status']} · worktype {t['worktype'] or '-'} · size {t['size'] or '-'}"
            f" · created {t['created_at']}"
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
    notify_waiting(conn)


def one_line(text, width=160):
    first = (text or "").strip().splitlines()[0] if (text or "").strip() else ""
    return first if len(first) <= width else first[: width - 1] + "…"


def done_summary(conn, tid, s):
    """Session s's DONE summary, or None. It is on the session (record_block). Recorded before that, its done event is
    the last one between its own spawn and close events that no other session's close came after (Herdwright closes a
    session right after its done)."""
    tag, done, inside, between = f"S{s['id']} ", s["summary"], False, None
    for e in conn.execute("SELECT kind, text FROM events WHERE task_id=? AND kind IN ('spawn','close','done') ORDER BY id", (tid,)):
        ours = e["text"].startswith(tag)
        if e["kind"] == "spawn" and ours:
            inside = True
        elif e["kind"] == "close":
            done, inside, between = done or (between if ours else None), inside and not ours, None
        elif e["kind"] == "done" and inside:
            between = e["text"]
    return done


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
    notify_waiting(conn)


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
    """A fenced block of the reply, its fence longer than any run of backticks inside."""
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
    a fenced block, a plan by its path and Problem section with its task's open questions, a PR with its link."""
    conn = db()
    listed = needs_input(conn)
    items = one_per_plan(listed)
    if not items:
        print("Nothing needs you.")
        return
    item = items[0]
    if item["kind"] == "question":
        q = question(conn, item["text"].split()[0])
        print(f"1 of {len(items)} · {item['task'] or 'no task'} · question\n\n{question_block(q)}", end="")
    elif item["kind"] == "plan awaiting approval":
        path = hwlib.written_plans(conn, task_number(item["task"]))[0]["plan"]
        text = Path(path).read_text() if Path(path).is_file() else ""  # a removed worktree takes its plan along
        problem = re.search(r"^## Problem[^\n]*\n(.*?)(?=^## |\Z)", text, re.M | re.S)
        about = f"{path}\n\n" + (f"{problem[1].strip()}\n\n" if problem and problem[1].strip() else "")
        blocks = [question_block(question(conn, i["text"].split()[0])) for i in listed if i["kind"] == "question" and i["task"] == item["task"]]
        print(f"1 of {len(items)} · {item['task']} · plan to approve: {item['text']}\n\n{about}" + "\n".join(blocks), end="")
    else:
        print(f"1 of {len(items)} · {item['task'] or 'no task'} · {item['kind']}: {item['text']}" + (f"\n\n{item['url']}" if item["url"] else ""))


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
    notify_waiting(conn)


def slugify(s, n=40):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:n].strip("-")


def worker_rules_text(hat, repo=None):
    """Core worker rules + the profile's rules.md sections for `hat` on `repo`, with {{HW_HOME}} / {{PROFILE}} filled in.
    A profile from before the rename still writes {{ZED_HOME}}, `ZED_*`, `ZED:` markers and `zed-*` helpers
    (issue #13): render those under the current names, leaving rules.md itself as written."""
    text = CORE_WORKER_RULES.read_text()
    if PROFILE_RULES.exists():
        text += "\n\n" + hwlib.profile_rules_for(hat, PROFILE_RULES.read_text(), repo)
    text = re.sub(r"\bZED_", "HW_", text)
    text = re.sub(r"\bZED:", "HW:", text)
    text = re.sub(r"\bbin/zed\b", "bin/hw", text)
    text = re.sub(r"\bzed-", "hw-", text)
    return text.replace("{{HW_HOME}}", str(HW_HOME)).replace("{{PROFILE}}", str(PROFILE_DIR))
