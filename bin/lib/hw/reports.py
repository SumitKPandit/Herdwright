# bin/hw part: reports. It runs inside bin/hw's own namespace (see PARTS there), not as a module of its own.
# ---------------------------------------------------------------- worker reports

BLOCK_START = re.compile(r"^HW:(QUESTION|DONE|BLOCKED|WAITING)\s*$")  # WAITING: on its own run, nothing to decide
# what ends a block: a closing fence, or the CLI's chrome under a message (each adapter's SCREEN)
BLOCK_END = re.compile(rf"^(```|{hwagents.screen_patterns('chrome')})")
MESSAGE_START = re.compile(rf"^\s*({hwagents.screen_patterns('message_start')})")  # a new message or tool call ends a block too
INPUT_BOX = re.compile(rf"^({hwagents.screen_patterns('input_box')})")  # with the footer under it, all the screen shows after a turn's end
BLOCK_MAX_LINES = 80  # a marker with more text than this after it is old output, not a final report
DONE_FIELDS = ("Summary", "Branch", "PR", "QA", "Follow-ups", "Learnings")
NOTE_FIELDS = {"follow-ups": "Follow-ups", "learnings": "Learnings"}  # a report's kind, a DONE's field, an event's kind
NO_QA = re.compile(r"^\W*(none|n/?a|not (run|done|tested)|skipped|no qa|-)?\W*$", re.I)
# A PR URL named in prose (the Summary): only a GitHub PR URL counts there (the shape bin/hw-pr
# validates), or any https link in the summary would be registered as the task's PR. The PR: field
# keeps its any-URL search in record_block.
SUMMARY_PR_URL = re.compile(r"https?://github\.com/[^/\s]+/[^/\s]+/pull/\d+")
WORKING_SCAN = 10  # seconds between looks at a working worker's screen for a new HW block
LAPSE_GRACE = 30  # seconds a worker must stay idle without an HW block before it is nudged
LAPSE_NUDGE = "Continue, or end with HW:QUESTION / HW:DONE / HW:BLOCKED / HW:WAITING."
YOUNG_SECONDS = 180  # a worker this new may be idle only because it has not started on its brief yet


def is_young(s):
    return (datetime.now() - datetime.strptime(s["created_at"], "%Y-%m-%d %H:%M")).total_seconds() < YOUNG_SECONDS


def parse_block(screen):
    """The worker's last HW:QUESTION / HW:DONE / HW:BLOCKED / HW:WAITING block on its screen, or None:
    {"kind", "text", "fingerprint", "trailing", "items" (QUESTION) | "fields" (DONE)}. `trailing` is whether a later
    turn printed output after the block (anything but chrome before the input box), so the block is not this turn's."""
    raw = (screen or "").splitlines()
    lines = [re.sub(r"^[\s⏺●│⎿]+", "", l).rstrip() for l in raw]
    starts = [i for i, l in enumerate(lines) if BLOCK_START.match(l)]
    if not starts:
        return None
    i = starts[-1]
    body, end = [], len(lines)
    for j in range(i + 1, len(lines)):
        if BLOCK_END.match(lines[j]) or MESSAGE_START.match(raw[j]):
            end = j
            break
        body.append(lines[j])
    box = max([j for j in range(end, len(lines)) if INPUT_BOX.match(lines[j])], default=len(lines))
    trailing = any((l and not BLOCK_END.match(l)) or MESSAGE_START.match(r) for l, r in zip(lines[end:box], raw[end:box]))
    while body and not body[-1]:
        body.pop()
    if len(body) > BLOCK_MAX_LINES:
        return None
    kind = BLOCK_START.match(lines[i]).group(1)
    block = {"kind": kind, "text": "\n".join(body), "trailing": trailing, "items": [], "fields": {}}
    block["fingerprint"] = f"{kind}:{block['text'][:200]}"
    if kind == "DONE":
        field = None
        for l in body:
            m = re.match(rf"({'|'.join(DONE_FIELDS)}):\s*(.*)$", l)
            if m:
                field = m.group(1)
                block["fields"][field] = m.group(2)
            elif field and l:
                block["fields"][field] += "\n" + l
    elif not re.match(r"\d+[.)]\s", next((l for l in body if l), "")):
        block["items"] = [block["text"]] if block["text"] else []  # numbered lines after prose are its steps (Q1227)
    else:
        for l in body:
            m = re.match(r"(\d+)[.)]\s+(.*)$", l)
            if m:
                block["items"].append(m.group(2))
            elif block["items"] and l:
                block["items"][-1] += "\n" + l
        if not block["items"] and block["text"]:
            block["items"] = [block["text"]]
    return block


def report_blocks(reports):
    """One session's reports (`hw-employee report`) as blocks shaped like parse_block's: its questions together, first."""
    questions = [r["text"] for r in reports if r["kind"] == "needs-decision"]
    out = [{"kind": "QUESTION", "items": questions, "fields": {}, "text": "\n".join(questions)}] if questions else []
    for r in reports:
        if r["kind"] == "blocked":
            out.append({"kind": "BLOCKED", "items": [r["text"]], "fields": {}, "text": r["text"]})
        elif r["kind"] == "waiting":
            out.append({"kind": "WAITING", "items": [], "fields": {}, "text": r["text"]})
        elif r["kind"] == "done":
            fields = {"Summary": r["text"], "PR": r["pr"] or "", "QA": r["qa"] or ""}
            out.append({"kind": "DONE", "items": [], "fields": fields, "text": r["text"]})
        elif r["kind"] in NOTE_FIELDS and out and out[-1]["kind"] == "DONE":  # saved right after its `done`
            out[-1]["fields"][NOTE_FIELDS[r["kind"]]] = r["text"]
    return out


def status_events(conn, s, alerts, events, turn_open=True):
    """Act on what a worker has reported since the last look and add the events to `events`. The unread reports are
    saved whole (every record and event, and that they are read): a failure rolls all of it back, so the next look
    reads them again. A report's asking counts for status_copy only while `turn_open`: one read after the watcher
    settled its turn would pair with the next turn's block and swallow it."""
    try:
        reports = conn.execute("SELECT * FROM reports WHERE session_id=? AND read_at IS NULL ORDER BY id", (s["id"],)).fetchall()
        for block in report_blocks(reports):
            seen = alerts.setdefault(s["id"], {})
            seen["nudges"] = 0
            seen.pop("lapse", None)
            if block["kind"] == "WAITING":  # nothing to tell: held until the stall limit (health_events)
                seen["reported_wait"] = turn_open
                log_wait(conn, s, seen, block["text"])
                continue
            seen.pop("waiting", None)
            report = report_block(conn, s, block, asked_again(conn, s, block, seen, from_status=True), alerts)
            if turn_open and block["kind"] in ("QUESTION", "BLOCKED"):  # this turn's asking, for status_copy
                asked = seen.setdefault("status_asked", {})
                asked[block["kind"]] = asked.get(block["kind"], 0) + len(block["items"])
            if report:
                events.append(f"S{s['id']} T{s['task_id']} {s['agent']} · report: HW:{block['kind']}\n{report}")
        conn.executemany("UPDATE reports SET read_at=? WHERE id=?", [(now(), r["id"]) for r in reports])
        conn.commit()
    except Exception:
        conn.rollback()
        raise


def log_wait(conn, s, seen, text):
    seen["waiting"] = " ".join(text.split())
    log_event(conn, s["task_id"], "waiting", f"S{s['id']} waiting: {seen['waiting']}")


def same_words(text):
    """A question reduced to its words: case, spacing and the marks at its end do not make another question."""
    return " ".join(text.lower().split()).rstrip(" .?!:;")


def asked_before(conn, sid, text):
    """The question this session has already asked in these words (same_words), or None: the one still open when
    there is one, else the first. Other words are another question: only a reader can tell they mean the same."""
    words = same_words(text)
    if not words:
        return None
    open_first = conn.execute("SELECT id, status, question FROM questions WHERE session_id=? ORDER BY status='open' DESC, id", (sid,))
    return next((r for r in open_first if same_words(r["question"]) == words), None)


def status_copy(asked, block):
    """Whether a screen block is the copy of what the worker reported asking this turn (`asked`: items per kind). It
    reports before it prints the block, in other words (a summary), and the screen drops code marks
    and wraps lines, so the turn pairs them, not the words. A block with more items than were asked holds a new one."""
    n = asked.get(block["kind"], 0)
    return n > 0 and len(block["items"]) <= n


def block_known(conn, s, block):
    """Whether the bookkeeping for this block was already done (e.g. from the worker's report)."""
    if block["kind"] == "DONE":
        summary = block["fields"].get("Summary", "").strip()
        return bool(conn.execute("SELECT 1 FROM events WHERE task_id=? AND kind='done' AND text=?", (s["task_id"], summary)).fetchone())
    prefix = "BLOCKED: " if block["kind"] == "BLOCKED" else ""
    return all(asked_before(conn, s["id"], prefix + t) for t in block["items"])


def asked_again(conn, s, block, seen, from_status):
    """A worker that asks again, in the same words (asked_before), what the user has already answered is answered from the record:
    the answer counts as not given, so the worker reads it (`hw-employee answers`) or the watcher prompts it once it is
    idle, and the user is not asked twice. Returns the ids of the questions asked again. A block on the screen that
    only repeats what was just reported (`seen`) is the same asking, not another one."""
    if block["kind"] == "DONE":
        return []
    prefix = "BLOCKED: " if block["kind"] == "BLOCKED" else ""
    ids = [r["id"] for t in block["items"] if (r := asked_before(conn, s["id"], prefix + t)) and r["status"] == "answered"]
    if not ids or (not from_status and set(ids) <= set(seen.pop("asked_again", []))):
        return ids
    if from_status:
        seen["asked_again"] = ids
    conn.execute(f"UPDATE questions SET delivered_at=NULL WHERE id IN ({','.join('?' * len(ids))})", ids)
    log_event(
        conn,
        s["task_id"],
        "auto",
        f"S{s['id']} asked {', '.join(f'Q{i}' for i in ids)} again; the user has answered: the answer goes to it again from the record",
    )
    return ids


def record_block(conn, s, block, again=()):
    """Do the DB bookkeeping for a worker's report (what `check-workers` did by hand) and return the text to put in
    the watcher event, or None when there is nothing for Herdwright in it: every question in it is one of `again`
    (asked_again), which the record answers, or a repeat of one that is still open (asked_before), which the user
    has in front of them already."""
    sid, tid = s["id"], s["task_id"]
    if block["kind"] in ("QUESTION", "BLOCKED"):
        out = []
        for text in block["items"] or ["(empty block)"]:
            if block["kind"] == "BLOCKED":
                text = f"BLOCKED: {text}"
            known = asked_before(conn, sid, text)
            if known and (known["id"] in again or known["status"] == "open"):
                continue
            qid = known["id"] if known else add_question(conn, tid, sid, text)
            out.append(f"Q{qid}{' (already recorded)' if known else ''}: {text}")
        return f"HW:{block['kind']}\n" + "\n".join(out) if out else None
    f = block["fields"]
    summary = f.get("Summary", "").strip()
    tokens = done_tokens_line(conn, s)  # computed before the writes: it reads the transcripts
    if not conn.execute("SELECT 1 FROM events WHERE task_id=? AND kind='done' AND text=?", (tid, summary)).fetchone():
        log_event(conn, tid, "done", summary or "(no summary)")
    keep_notes(conn, s, block)
    conn.execute(
        "UPDATE sessions SET status='finished', summary=COALESCE(?, summary), updated_at=? WHERE id=?", (summary or None, now(), sid)
    )  # whose summary it is, for `ready` (T375)
    out = [f"HW:DONE · {summary}"]
    url = done_pr_url(f)
    qa = f.get("QA", "").strip()
    if url:
        conn.execute("UPDATE sessions SET pr_url=?, updated_at=? WHERE id=?", (url, now(), sid))
        out.append(f"PR: {url}")
        if NO_QA.match(qa):
            out.append("⚠ PR with no real QA in its QA: line — send it back to QA before accepting (manual, directive 6)")
        else:
            conn.execute("UPDATE tasks SET status='pr_open' WHERE id=? AND status IN ('active','waiting_user','in_review')", (tid,))
    out.append(f"QA: {qa or '(missing)'}")
    out.append(tokens)
    if problem := hwlib.session_plan_problem(s):
        out.append(f"DONE with an incomplete plan: {problem}; send it back to finish the plan before review or QA")
    elif s["hat"] == hwlib.PLAN_HAT:
        out.append(f"Plan written: check it against the brief before the build (`bin/hw plan check T{tid}`)")
    elif s["hat"] == hwlib.ANALYST_HAT:
        out.append(f"Report: {emp.session_report(s)} — an analyst needs no review, QA or merge: read the report, then `bin/hw close S{sid}`")
    for k in ("Follow-ups", "Learnings"):
        if f.get(k) and f[k].strip().lower() not in ("none", "-"):
            out.append(f"{k}: {f[k]}")
    if not problem and closes_on_done(conn, tid) and conn.execute("UPDATE tasks SET status='done' WHERE id=? AND status!='cancelled'", (tid,)).rowcount:
        log_event(conn, tid, "close", f"closed on S{sid}'s DONE")
        out.append(f"T{tid} closed: an analyst or review task is done once it reports")
    touch_task(conn, tid)
    return "\n".join(out)


def keep_notes(conn, s, block):
    """Log a DONE's Follow-ups and Learnings as events, once each: kept for `ready` (T375) and wrap-up (T448). Also
    called for a screen block already recorded from a `done` report, which holds neither."""
    if block["kind"] != "DONE":
        return
    for kind, field in NOTE_FIELDS.items():
        said = block["fields"].get(field, "").strip()
        if said.rstrip(".").lower() in ("", "none", "-", "n/a"):
            continue
        if conn.execute("SELECT 1 FROM events WHERE task_id=? AND kind=? AND text=?", (s["task_id"], kind, f"S{s['id']}: {said}")).fetchone():
            continue
        log_event(conn, s["task_id"], kind, f"S{s['id']}: {said}")


def done_pr_url(fields):
    """The pull request a DONE names: in its `PR:` field, else in its summary. None when it names none."""
    url = re.search(r"https?://\S+", fields.get("PR", "")) or SUMMARY_PR_URL.search(fields.get("Summary", "").strip())
    return url.group(0).rstrip(".,;)") if url else None


def report_block(conn, s, block, again, alerts):
    """record_block, but nothing for Herdwright in a DONE the conductor takes care of (hwconductor.takes_done: a build's,
    whose review and QA it starts). One that names a PR with no real QA needs judgment and is reported."""
    report = record_block(conn, s, block, again)
    if block["kind"] == "DONE":
        fields = block["fields"]
        unverified = bool(done_pr_url(fields) and NO_QA.match(fields.get("QA", "").strip()))
        if hwconductor.takes_done(conn, alerts, s, needs_judgment=unverified):
            return None
    return report


def done_tokens_line(conn, s):
    """What the task has cost so far and what this session cost, for the DONE event."""
    token_index(refresh=True)  # the session's last turns count too
    tt, mine = task_tokens(conn, s["task_id"]), session_tokens(s)
    task = fmt_usage(tt["total"]) if tt["counted"] else "none counted"
    return (
        f"Tokens: task T{s['task_id']} so far {task}"
        + (f" ({not_counted_note(tt['not_counted'])})" if tt["not_counted"] else "")
        + f"; this session {fmt_usage(mine) if mine else 'not counted'}"
    )


def closes_on_done(conn, tid):
    """Whether a DONE closes the task: an analyst task (every session wore the analyst hat) or a review task, unless
    a question of the task is open (what the user still owes after a DONE is recorded as one: check-workers skill) or
    another session of the task is still at work."""
    t = conn.execute("SELECT worktype FROM tasks WHERE id=?", (tid,)).fetchone()
    hats = {r["hat"] for r in conn.execute("SELECT hat FROM sessions WHERE task_id=?", (tid,))}
    if conn.execute("SELECT 1 FROM questions WHERE task_id=? AND status='open'", (tid,)).fetchone():
        return False
    if conn.execute("SELECT 1 FROM sessions WHERE task_id=? AND status IN ('running','waiting_user')", (tid,)).fetchone():
        return False  # another session of the task is still at work (the reporting one is already finished)
    return t["worktype"] == "review" or hats == {hwlib.ANALYST_HAT}


def turn_transcript(s):
    """The adapter whose transcript says what a turn of session `s` ended with; None without a session id, or for an
    agent whose turns are judged by the screen alone."""
    adapter = hwagents.of_session(s["claude_session_id"])
    return adapter if s["claude_session_id"] and adapter.last_text else None


def turn_text(s):
    """The text the session's last turn ended with, from its transcript (`last_text`); None when it is unknown."""
    adapter = turn_transcript(s)
    return adapter.last_text(adapter.default_store(), s["claude_session_id"]) if adapter else None


def turn_wait(s, block, said):
    """The HW:WAITING block this turn ended with, or None. Claude Code: the turn's last text (`said`, `turn_text`; the
    screen can carry rows under the block that are not the turn's output). Otherwise, and when that text holds no
    wait, the screen's last block (`block`) when nothing but chrome follows it. A Claude Code transcript that cannot be
    read is a doubt, and a doubt raises no lapse: the screen's last HW:WAITING is taken as this turn's."""
    transcript = turn_transcript(s)
    told = parse_block(said) if said else None
    if told and told["kind"] == "WAITING":
        return told
    if not (block and block["kind"] == "WAITING"):
        return None
    return block if not block["trailing"] or (transcript and said is None) else None


def settle_turn(conn, s, screen, alerts, line, seq, recent, said):
    """A worker's turn ended (idle/done). Returns the event text for Herdwright, or None when the watcher
    dealt with it: a new HW block is recorded and surfaced; a usage limit wakes Herdwright once; no block at all is a
    protocol lapse, nudged by `lapse_tick` after a grace period (so a just-spawned worker that is idle only until it
    reads its brief raises nothing). This turn's HW:WAITING (`turn_wait`: on its own background run, which starts its
    next turn when it ends, or on the coordinator) is logged and wakes nobody until the stall limit (`health_events`). `recent` is the
    screen's recent lines and `said` the transcript's last text (`turn_text`), both read after `seq` was taken and
    before it was confirmed unchanged, so a later turn's output is never judged as this one's."""
    seen = alerts.setdefault(s["id"], {})
    asked = seen.pop("status_asked", {})  # a turn end closes the turn's asking
    block = parse_block(recent or screen)
    if seen.pop("reported_wait", False):
        seen.pop("lapse", None)
        return None
    wait = turn_wait(s, block, said)
    if wait and wait["fingerprint"] != seen.get("dead_wait"):  # this turn's wait, whatever its words
        seen.pop("lapse", None)
        seen["block"], seen["nudges"] = wait["fingerprint"], 0
        log_wait(conn, s, seen, wait["text"])
        return None
    seen.pop("waiting", None)  # this turn did not end with a wait: an old one still on screen is over
    if block and block["kind"] != "WAITING" and seen.get("block") != block["fingerprint"]:
        seen["block"], seen["nudges"] = block["fingerprint"], 0
        seen.pop("lapse", None)
        again = asked_again(conn, s, block, seen, from_status=False)
        if status_copy(asked, block) or block_known(conn, s, block):  # reported already, or answered from the record
            keep_notes(conn, s, block)
            return None
        report = report_block(conn, s, block, again, alerts)
        return f"{line}\n{report}" if report else None
    hit = limit_line(screen)
    if hit:
        if seen.get("limit") == hit:
            return None
        seen["limit"] = hit
        return f"{line} · USAGE LIMIT: {hit} · the worker is paused until it resets; tell the user"
    seen["lapse"] = {"seq": seq, "since": time.time()}
    return None


def scan_working(conn, s, alerts, scanned):
    """A worker can print an HW block and keep working (e.g. it waits on a background workflow), so the turn
    never ends and no idle/done event fires. Every WORKING_SCAN seconds look at the screen of working workers;
    a block that differs from the last one seen and is unchanged since the previous scan (so not half-printed)
    is recorded and returned as an event."""
    if time.time() - scanned.get(s["id"], 0) < WORKING_SCAN:
        return None
    scanned[s["id"]] = time.time()
    seen = alerts.setdefault(s["id"], {})
    block = parse_block(read_screen(s["agent"], "recent-unwrapped", 150))
    if not block or block["kind"] == "WAITING" or block["fingerprint"] == seen.get("block"):  # a wait ends a turn
        seen.pop("pending", None)
        return None
    if seen.get("pending") != block["fingerprint"]:
        seen["pending"] = block["fingerprint"]
        return None
    seen["block"], seen["nudges"] = block["fingerprint"], 0
    seen.pop("pending")
    seen.pop("lapse", None)
    seen.pop("waiting", None)
    again = asked_again(conn, s, block, seen, from_status=False)
    if status_copy(seen.pop("status_asked", {}), block) or block_known(conn, s, block):
        keep_notes(conn, s, block)
        return None
    report = report_block(conn, s, block, again, alerts)
    return f"S{s['id']} T{s['task_id']} {s['agent']} · new HW:{block['kind']} while still working\n{report}" if report else None


PR_POLL_SECONDS = 300  # how often the watcher looks at a session's open PR (gh: no model tokens)
PR_UNREAD_LOOKS = 3  # PR looks in a row gh fails on before the watcher says so (~15 min)
OPEN_PRS = "SELECT * FROM sessions WHERE pr_url IS NOT NULL AND status!='closed' AND external=0 AND COALESCE(pr_state,'open')='open'"


def pr_events(conn, s, alerts):
    """Zero-token PR polling: lines for a PR that was merged or closed, got new reviews or comments, whose checks
    started failing or that turned conflicting, and for one gh could not read PR_UNREAD_LOOKS times in a row (and when
    it can again). The first look only records the baseline, but failing checks and a conflict are told on it too."""
    seen = alerts.setdefault(s["id"], {})
    if time.time() - seen.get("pr_at", 0) < PR_POLL_SECONDS:
        return []
    seen["pr_at"] = time.time()
    snap = pr_snapshot(s["pr_url"])
    tag = f"S{s['id']} T{s['task_id']} {s['agent']} · PR {s['pr_url']}"
    if snap is None:
        seen["pr_unread"] = seen.get("pr_unread", 0) + 1
        if seen["pr_unread"] != PR_UNREAD_LOOKS:
            return []
        out = [
            f"{tag} cannot be read: gh failed on {PR_UNREAD_LOOKS} looks in a row (about "
            f"{PR_UNREAD_LOOKS * PR_POLL_SECONDS // 60} min); its merge, reviews and checks go unseen until it can{hwpr.setup_hint()}"
        ]
        log_event(conn, s["task_id"], "pr", out[0])
        return out
    out = [f"{tag} can be read again"] if seen.pop("pr_unread", 0) >= PR_UNREAD_LOOKS else []
    before, seen["pr"] = seen.get("pr"), snap
    conn.execute(
        "UPDATE sessions SET pr_seen=? WHERE id=?",
        (json.dumps({"checks": snap["checks"], "review_decision": snap.get("review_decision"), "mergeable": snap.get("mergeable"), "at": now()}), s["id"]),
    )
    if snap["state"] != "open":
        conn.execute("UPDATE sessions SET pr_state=? WHERE id=?", (snap["state"], s["id"]))
        out.append(f"{tag} was {snap['state']} (the task is the user's to mark done; `wrap-up` when ready)")
    else:
        conn.execute("UPDATE sessions SET pr_state='open' WHERE id=? AND pr_state IS NULL", (s["id"],))
        if before and snap["reviews"] > before["reviews"]:
            out.append(f"{tag} has {snap['reviews'] - before['reviews']} new review(s)/comment(s)")
        if snap["checks"] == "failing" and (before or {}).get("checks") != "failing":
            out.append(f"{tag} has failing checks")
        if snap.get("mergeable") in ("MERGEABLE", "CONFLICTING"):  # UNKNOWN (GitHub still computing) keeps the last known
            if snap["mergeable"] == "CONFLICTING" and seen.get("mergeable") != "CONFLICTING":
                out.append(f"{tag} has merge conflicts with its base")
            seen["mergeable"] = snap["mergeable"]
    for line in out:
        log_event(conn, s["task_id"], "pr", line)
    return out


def lapse_tick(s, state, seq, alerts):
    """Protocol lapse: idle with no HW block. The first one is nudged with the standard prompt without
    waking Herdwright; one after a nudge is returned as an event line. A young worker's lapse is kept, not dropped: it is
    nudged once the worker is no longer young, if it is still idle in the same turn."""
    seen = alerts.setdefault(s["id"], {})
    lapse = seen.get("lapse")
    if not lapse:
        return None
    if state not in ("idle", "done") or lapse["seq"] != seq:
        seen.pop("lapse")
        return None
    if is_young(s) or time.time() - lapse["since"] < LAPSE_GRACE:
        return None
    seen.pop("lapse")
    seen.pop("dead_wait", None)  # from the nudge on, the same words are a wait again
    if not seen.get("nudges"):
        seen["nudges"] = 1
        hwrunner.prompt(s["agent"], LAPSE_NUDGE)
        return ("nudge", f"S{s['id']} idle with no HW block; sent the standard nudge")
    seen["nudges"] += 1
    return (
        "wake",
        f"S{s['id']} T{s['task_id']} {s['agent']} · PROTOCOL LAPSE again: idle with no HW block after a nudge "
        "(read its screen; it may be waiting on something or lost)",
    )


def resume_session(conn, sid):
    """A worker waiting on the user that was just prompted works again, once none of its questions is open."""
    conn.execute(
        "UPDATE sessions SET status='running', updated_at=? WHERE id=? AND status='waiting_user' AND NOT EXISTS "
        "(SELECT 1 FROM questions WHERE session_id=? AND status='open')",
        (now(), sid, sid),
    )


def unclaim_answers(conn, ids):
    conn.execute(f"UPDATE questions SET delivered_at=NULL WHERE id IN ({','.join('?' * len(ids))})", ids)


def deliver_answers(conn, s, seq, alerts):
    """Prompt an idle worker with the user's answers it has not read (it asked and carried on, and `relay` left it
    alone; or the answer came by `q answer`). Each answer is claimed before the prompt is sent, so one the worker reads
    at the same moment is not sent as well. Returns an event line when the prompt did not go through, whichever way it
    failed (herdr refusing ends `prompt_worker` with `die`): the claim is given back at once, so the answers stay
    recorded and unread, and are not tried again until the worker's state changes.
    A claim is saved with the state number and text it was sent with (`answers_sending`): one still there was made by a
    watcher that stopped before it saved how the prompt went. With no turn since, a box holding exactly that text is
    submitted and an empty one typed into; anything else is left alone and said."""
    seen = alerts.setdefault(s["id"], {})
    if sending := seen.pop("answers_sending", None):
        ids = ", ".join(f"Q{n}" for n in sending["ids"])
        stopped = f"S{s['id']} T{s['task_id']} {s['agent']} · the watcher stopped while it sent the answers to {ids}"
        if sending["seq"] != seq:  # it has run since: typed again, it could get them twice
            resume_session(conn, s["id"])
            return f"{stopped}, and the worker's state has changed since: they were not typed again; check they arrived (read its screen)"
        text = "".join(sending["text"].split())
        box = hwagents.of_session(s["claude_session_id"]).input_box_text(hwrunner.read_screen(s["agent"], ansi=True).stdout)
        if box == text:  # typed and not submitted
            try:
                hwrunner.send_keys(s["agent"], "enter")
                submitted = started_since(s["agent"], seq, 10)
            except SystemExit:  # herdr refused
                submitted = False
            if submitted:
                resume_session(conn, s["id"])
                log_event(conn, s["task_id"], "prompt", f"S{s['id']} answers it had not read, submitted by the watcher after a restart: {ids}")
                return None
        if box and text not in box and "[Pasted" not in box:  # only other text: the answers were never typed
            seen["answers_failed"] = seq
            unclaim_answers(conn, sending["ids"])
            return (
                f"{stopped}; its input box holds other text, so nothing was typed or submitted: they stay recorded for `hw-employee answers`; read its screen"
            )
        if box != "":
            return f"{stopped}; its input box may hold them unsent, so nothing was typed: read its screen and press Enter only if they are there"
        unclaim_answers(conn, sending["ids"])  # an empty box and no turn since: they were never typed
    if seen.get("answers_failed") == seq:
        return None
    if s["status"] == "waiting_user" and not slot_free(conn):
        return None  # held until a slot frees (T456: a waiting session holds none)
    taken = hwlib.take_answers(conn, s["id"], now())
    if not taken:
        return None
    text = "\n".join(hwlib.answer_line(q) for q in taken) + "\nContinue."
    seen["answers_sending"] = {"seq": seq, "ids": [q["id"] for q in taken], "text": text}
    conn.commit()  # the claim is visible to the worker's own `hw-employee answers` before the prompt is on its way
    ids = ", ".join(f"Q{q['id']}" for q in taken)
    try:
        ok, error = prompt_worker(s["agent"], text)
    except (Exception, SystemExit) as e:
        ok, error = False, "herdr refused (its reason is in the watcher's output)" if isinstance(e, SystemExit) else f"{type(e).__name__}: {e}"
    del seen["answers_sending"]  # saved by the caller, with the outcome
    if ok:
        seen.pop("answers_failed", None)
        resume_session(conn, s["id"])
        log_event(conn, s["task_id"], "prompt", f"S{s['id']} answers it had not read, sent by the watcher: {ids}")
        return None
    seen["answers_failed"] = seq
    unclaim_answers(conn, [q["id"] for q in taken])
    return (
        f"S{s['id']} T{s['task_id']} {s['agent']} · the answers to {ids} could not be prompted to it ({error.strip()[:200]}): "
        "they stay recorded for `hw-employee answers`; read its screen"
    )


_watcher_lock = None  # held open for the life of this watcher; the kernel drops it when the process dies


# The wake queue: what the watcher has for Herdwright, in the database, so it survives any process. An event nobody has
# been shown (`shown` 0) is due at once and no turn's end retires it.
# Claude Code: `turn` (queue_turns) counts Herdwright's finished turns and `running` says one has started since the last
# counted (`hook turn-start` on a prompt, or a wake this queue delivered); a Stop counts only then, so a second Stop of
# the same turn (another Stop hook blocked the first) does not. `due_turn` is the count at which an un-acked event is
# shown again: one turn on when it reached an idle Herdwright (the turn its wake starts), two when a turn was running
# (it is read only in the next one). OpenCode: `wake` is the receipt of the long-lived watcher's last prompt for it
# (wake_coordinator); `shown_at` is when it was last shown (epoch).

MAX_SHOWS = 3  # an un-acked wake is shown again until it has been shown this many times
REPRESENT_SECONDS = 300  # OpenCode, a wake typed into the pane (no message id to follow): shown again this long after it was last shown
KEPT_EVENT_DAYS = 7  # how long a retired event is kept


def queue_turns(conn):
    row = conn.execute("SELECT value FROM watch_memory WHERE key='turns'").fetchone()
    return json.loads(row[0]) if row else {"turn": 0, "running": True}  # before turns were counted: the first Stop counts


@contextlib.contextmanager
def queue_write():
    """One write of the wake queue, under the database's write lock: (connection, the turn count). A count that changed
    is saved with it."""
    with contextlib.closing(db()) as conn:
        conn.execute("BEGIN IMMEDIATE")
        turns = queue_turns(conn)
        before = dict(turns)
        yield conn, turns
        if turns != before:
            conn.execute("INSERT OR REPLACE INTO watch_memory VALUES ('turns', ?)", (json.dumps(turns),))
        conn.commit()


def queue_events(conn, where):
    rows = conn.execute(f"SELECT * FROM wake_events WHERE {where} ORDER BY id")
    return [dict(r) | {"wake": json.loads(r["wake"]) if r["wake"] else None} for r in rows]


def queue_prune(conn):
    """Remove the retired events that are old: the write that retires also forgets."""
    conn.execute("DELETE FROM wake_events WHERE acked=1 AND ts < ?", (f"{datetime.now() - timedelta(days=KEPT_EVENT_DAYS):%Y-%m-%d %H:%M}",))


def store_events(conn, lines):
    """Add events nobody has been shown yet: the watcher shows each at its next look."""
    conn.executemany("INSERT INTO wake_events(ts, text) VALUES (?,?)", [(now(), text) for text in lines])


def next_due_turn(turns):
    return turns["turn"] + (2 if turns["running"] else 1)


def queue_add(lines):
    """Append events the caller shows itself, or whose turn is running; returns them as `[E<id>] text` lines."""
    out = []
    with queue_write() as (conn, turns):
        for text in lines:
            cur = conn.execute(
                "INSERT INTO wake_events(ts, text, shown, shown_at, due_turn) VALUES (?,?,1,?,?)", (now(), text, time.time(), next_due_turn(turns))
            )
            out.append(f"[E{cur.lastrowid}] {text}")
        turns["running"] = turns["running"] or bool(lines)
    return out


def queue_turn_started():
    """A turn of Herdwright started (`hook turn-start`, on the user's prompt)."""
    with queue_write() as (_, turns):
        turns["running"] = True


def queue_end_turn(ack=False):
    """A Stop: counts as the end of a turn only when a turn start was recorded since the last one counted. With `ack`
    (the arm hook, T477 D2) the events that turn had in front of it are retired: those due by its count, so one delivered
    while it ran waits for the turn that reads it."""
    with queue_write() as (conn, turns):
        if turns["running"]:
            turns["turn"], turns["running"] = turns["turn"] + 1, False
            if ack:
                conn.execute("UPDATE wake_events SET acked=1 WHERE shown>0 AND due_turn<=?", (turns["turn"],))
            queue_prune(conn)


def due_by_turn(turns, e):
    return not e["shown"] or turns["turn"] >= e["due_turn"]


def queue_due(due=due_by_turn):
    """The un-acked events to show now, each at most MAX_SHOWS times in total, so a forgotten ack can't wake Herdwright
    forever (`hw start` lists them regardless). `due(turns, e)` decides which: by Herdwright's turns (Claude Code) or by
    its OpenCode session (due_by_reply). Writes nothing: queue_delivered marks them once they are delivered."""
    with contextlib.closing(db()) as conn:
        turns = queue_turns(conn)
        return [e for e in queue_events(conn, f"acked=0 AND shown<{MAX_SHOWS}") if due(turns, e)]


def event_line(e):
    """A queued event as Herdwright is shown it (`e` as read before it was marked)."""
    again = f"(again, un-acked since {e['ts']}) " if e["shown"] else ""
    return f"[E{e['id']}] {again}{e['text']}"


def queue_lost(at):
    """Un-acked events Herdwright was woken with that no turn's end has followed REPRESENT_SECONDS later (`at`: the time
    now): the turn died with them. Not those already woken with a second time."""
    with contextlib.closing(db()) as conn:
        turns = queue_turns(conn)
        return [
            e
            for e in queue_events(conn, "acked=0 AND shown>0")
            if (wake := e["wake"] or {}).get("turn") == turns["turn"] and not wake.get("again") and at - e["shown_at"] >= REPRESENT_SECONDS
        ]


def queue_delivered(events, via=None):
    """Herdwright was woken with `events` (as queue_due or queue_lost read them), so a turn runs from here on. `via`, the
    turn-end hook or typed into its pane (Claude Code), is kept with the turn count, for queue_lost."""
    if not events:
        return
    with queue_write() as (conn, turns):
        if via == "pane":  # typed into an idle pane: a turn still counted as running died
            turns["running"] = False
        for e in events:
            conn.execute("UPDATE wake_events SET shown=shown+1, shown_at=?, due_turn=? WHERE id=?", (time.time(), next_due_turn(turns), e["id"]))
            if via:
                again = bool(e["shown"]) and not due_by_turn(turns, e)  # delivered before, and lost
                wake = {"via": via, "at": now(), "turn": turns["turn"]} | ({"again": True} if again else {})
                conn.execute("UPDATE wake_events SET wake=? WHERE id=?", (json.dumps(wake), e["id"]))
        turns["running"] = True


def due_by_reply(record):
    """The re-show rule of the long-lived watcher (OpenCode), as `due` for queue_due: an event whose wake the
    coordinator's server admitted is due once a turn of its session has ended after that message entered it (an
    `idle` message follows it: the turn had the event in front of it), however long that took. A wake typed into the
    pane has no message to follow and is due REPRESENT_SECONDS after it was shown. The server is asked only while an
    admitted wake is waiting; when it does not answer, nothing is due by it this time."""
    waiting = {e["wake"]["message"] for e in queue_pending() if (e.get("wake") or {}).get("via") == "api"}
    turn_ended = hwagents.AGENTS[record["runtime"]].turns_ended(record, waiting) if waiting else set()

    def due(q, e):
        wake = e.get("wake") or {}
        if wake.get("via") == "api":
            return wake["message"] in turn_ended
        return time.time() - e.get("shown_at", 0) >= REPRESENT_SECONDS

    return due


def queue_receipt(lines, receipt):
    """Keep `receipt` (wake_coordinator) on the queued events among `lines`."""
    ids = [int(m.group(1)) for line in lines if (m := re.match(r"\[E(\d+)\]", line))]
    with contextlib.closing(db()) as conn, conn:
        conn.executemany("UPDATE wake_events SET wake=? WHERE id=?", [(json.dumps(receipt), i) for i in ids])


def queue_pending():
    with contextlib.closing(db()) as conn:
        return queue_events(conn, "acked=0")


def cmd_ack(args):
    """ack <E-id>... | ack --all — retire handled wake events (until acked, shown again after a further turn of Herdwright, and listed by `start`)."""
    if not args:
        die("ack <E-id>... | ack --all")
    require_profile()
    require_lock()
    wanted = {int(a.lstrip("Ee")) for a in args if a != "--all"}
    with queue_write() as (conn, _):
        events = dict(conn.execute("SELECT id, acked FROM wake_events").fetchall())
        hit = [i for i, acked in events.items() if not acked and ("--all" in args or i in wanted)]
        conn.executemany("UPDATE wake_events SET acked=1 WHERE id=?", [(i,) for i in hit])
        queue_prune(conn)
        left = sum(not acked for acked in events.values()) - len(hit)
    if missing := wanted - set(events):
        die(f"no such wake event: {', '.join(f'E{i}' for i in sorted(missing))}")
    print(f"acked {len(hit)}; {left} still un-acked")


def watcher_alive():
    """pid of a live watcher for this profile (`watch`), or None. Decided by an
    flock the watcher holds, so a stale pid file or a reused pid can't fool it."""
    WATCHER_LOCK_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(WATCHER_LOCK_PATH, "a") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return read_json(WATCHER_PID_PATH, {}).get("pid") or -1
    return None


def claim_watcher():
    """Become the one watcher; False if another one holds the claim."""
    global _watcher_lock
    if _watcher_lock and not _watcher_lock.closed:
        return True  # this process already is the watcher
    WATCHER_LOCK_PATH.parent.mkdir(parents=True, exist_ok=True)
    f = open(WATCHER_LOCK_PATH, "a")
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        f.close()
        return False
    _watcher_lock = f
    write_state(WATCHER_PID_PATH, {"pid": os.getpid(), "started": now()})  # whole: `watcher_alive` never reads it half written
    atexit.register(lambda: WATCHER_PID_PATH.unlink(missing_ok=True))
    return True


WAKE_HEADING = "Watcher events for Herdwright. Handle each one, then retire it with `bin/hw ack E<id>`:"


def wake_coordinator(record, pane, lines):
    """Start a turn of the coordinator's served session (`record`: what `bin/hw coordinator` wrote) with `lines`,
    from outside it: its server admits the prompt to the session's inbox and returns the message's id, which is the
    receipt. When the call fails the text is typed into the coordinator's herdr `pane` instead (`herdr agent prompt`),
    which proves less: only that it was submitted. Returns the receipt: {"via": "api", "message": <id>} | {"via": "herdr",
    "api_error"} | {"via": None, "error"}, each with "at"."""
    text = "\n".join([WAKE_HEADING, *lines])
    try:
        admitted = hwagents.AGENTS[record["runtime"]].prompt_coordinator(record["server"], record["session"], text)
        return {"via": "api", "message": admitted, "at": now()}
    except Exception as e:  # also a server that dies mid-answer (http.client): the watcher must outlive it
        error = f"{type(e).__name__}: {e}"
    typed = hwrunner.prompt(pane, text) if pane else None
    if typed is not None and typed.returncode == 0:
        return {"via": "herdr", "api_error": error, "at": now()}
    return {"via": None, "error": f"{error}; herdr: {(typed.stderr or typed.stdout).strip() if typed else 'this session is in no herdr pane'}", "at": now()}
