# bin/hw part: watch. It runs inside bin/hw's own namespace (see PARTS there), not as a module of its own.
class Look(sqlite3.Connection):
    """The connection of one look, and the one place a look is saved: a commit writes, in one transaction, the records
    made so far, the events in `found` not stored yet and what of `memory` changed. So the mark that says something was
    told is never stored without what tells it (append the event's line before the commit), and a look that finds nothing
    writes nothing. Commit before every call out of the process: the write lock is held only to write.
    `memory`: the watcher's, by session id and `conductor`, `keep_awake`, `watching`. A failed or rolled back commit
    forgets what was not stored, so the next look reads it again."""

    memory = None  # until read_memory: db()'s own commits are plain ones

    def read_memory(self):
        self.stored = {r["key"]: r["value"] for r in self.execute("SELECT key, value FROM watch_memory WHERE key != 'turns'")}
        self.memory, self.found, self.saved = {}, [], 0
        self.rollback()  # no write to undo yet: it fills `memory` from what was read

    def commit(self):
        if self.memory is None:
            return super().commit()
        current = {str(key): json.dumps(value) for key, value in self.memory.items() if value}
        changed = [(key, value) for key, value in current.items() if self.stored.get(key) != value]
        gone = [(key,) for key in self.stored.keys() - current.keys()]
        try:
            if new := self.found[self.saved :]:
                store_events(self, new)
            if changed:
                self.executemany("INSERT OR REPLACE INTO watch_memory VALUES (?,?)", changed)
            if gone:
                self.executemany("DELETE FROM watch_memory WHERE key=?", gone)
            super().commit()
        except BaseException:
            self.rollback()
            raise
        self.stored, self.saved = current, len(self.found)

    def rollback(self):
        super().rollback()
        if self.memory is not None:
            del self.found[self.saved :]
            self.memory.clear()
            self.memory.update({int(key) if key.isdigit() else key: json.loads(value) for key, value in self.stored.items()})


def deliver(due, record=None, pane=None):
    """Print the events `due` picks (queue_due), wake the OpenCode coordinator of `record` with them, then mark them
    shown: a watcher stopped in between shows them again and never loses one. Returns their lines."""
    events = queue_due(due)
    lines = [event_line(e) for e in events]
    for line in lines:
        print(line, flush=True)
    if record and lines:
        receipt = wake_coordinator(record, pane, lines)
        queue_receipt(lines, receipt)
        print(f"woke the coordinator: {json.dumps(receipt)}", flush=True)
    queue_delivered(events)
    return lines


def cmd_watch(args):
    """Emit one line whenever a managed worker changes to a state that needs Herdwright's attention. Three ways to run it:
      watch            under the Monitor tool: prints events until stopped
      watch --once     exits after the first event(s) and remembers what it has reported, so a re-armed watch only
                       reports new changes (Claude Code: the coordinator runs it only when the stop-guard asks)
      watch --daemon   the long-lived watcher, which `start` and the hooks have run (under `watch --keep`, keep_watcher).
                       On OpenCode, for every new event, and for one still un-acked after a turn of the coordinator's
                       session has ended with it (due_by_reply), it wakes that session through its server
                       (wake_coordinator) and keeps the receipt on the event; it ends when that server is gone. On
                       Claude Code it queues: the turn-end hook that waits (wait_for_events) wakes Herdwright, and with
                       none waiting it types into the pane (deliver_to_pane). It also looks for work that stands still
                       (standing_check).
      watch --keep     the keeper of the long-lived watcher.
    One watcher per profile. Exits (3) when this session loses the Herdwright lock, and the kept one also when the
    coordinator's pane runs a session that did not take it."""
    once, daemon = "--once" in args, "--daemon" in args
    tracked = True
    rest = [a for a in args if not a.startswith("--")]
    interval = float(rest[0]) if rest else WATCH_SECONDS
    if "--keep" in args:
        return keep_watcher(interval)
    kept = "--kept" in args  # a keeper runs this one: it holds the computer awake, and starts this one again
    program = program_stamp() if kept else None
    db().close()
    require_lock()
    holder = hwlib.lock_holder(PROFILE_DIR) if kept else None
    claude = daemon and install_runtime() == "claude"
    record, pane = (None if claude else coordinator_record(), me()["pane"]) if daemon else (None, None)
    if daemon and not (claude or record):
        die("`watch --daemon` wakes an OpenCode coordinator through its server: it runs in a session opened by `bin/hw coordinator`")
    if not claim_watcher():
        print(f"WATCH_ALREADY_RUNNING pid {watcher_alive()}: one watcher is enough; it will wake Herdwright.", flush=True)
        sys.exit(4)
    again = [] if daemon else deliver(due_by_turn)  # due ones only: the long-lived watcher's `start` lists them all itself
    if once and again:
        return True
    scanned = {}  # when each working session's screen was last read (scan_working): a timer, so not stored
    token_refreshed = -TOKEN_REFRESH_SECONDS
    awake = hwawake.Awake()
    while True:
        current = hwlib.lock_holder(PROFILE_DIR) if holder else None  # read first: a take-over after it is a lost lock
        if not holds_lock():
            if holder and hwlib.lock_holder(PROFILE_DIR) == holder:  # nobody took over: the pane runs another session
                print("the coordinator's pane runs a session that did not take the lock: this watcher and its keeper end", flush=True)
                sys.exit(3)
            lost = lock_lost_line()
            print(lost, flush=True)
            if record and server_alive(record):
                wake_coordinator(record, pane, [lost])
            sys.exit(3)
        if holder and current != holder:  # a new session in the same pane still looks like the holder
            print("a new session is Herdwright: this watcher and its keeper end, and that session starts its own", flush=True)
            sys.exit(3)
        start_closed_work_check()  # a session left open for days has no start to do it
        if record and not server_alive(record):
            print("COORDINATOR GONE: its OpenCode server has stopped, so there is no session to wake. The watcher ends.", flush=True)
            return False
        conn = None
        live, active = {}, False
        try:
            conn = db(Look)
            conn.read_memory()  # what the last look stored; a session's entry goes once it is closed or failed
            alerts, events = conn.memory, conn.found
            for (sid,) in conn.execute("SELECT id FROM sessions WHERE status IN ('closed','failed')").fetchall():
                alerts.pop(sid, None)
            first = not alerts.get("watching")  # this profile's first watcher
            # before anything looks at a session: a restarted worker runs with its kit again, or is not looked at
            restored, held = restore_sessions(conn)
            events.extend(
                f"S{s['id']} T{s['task_id']} {s['agent']} · brought back by a restart: "
                + (f"NOT restarted: {problem} (it was stopped; its worktree is kept)" if problem else "restarted with its kit")
                for s, problem in restored
            )
            conn.commit()
            sessions = conn.execute("SELECT * FROM sessions WHERE status IN ('running','waiting_user')").fetchall()
            open_prs = conn.execute(OPEN_PRS).fetchall()
            tracked = bool(sessions or open_prs)
            live = live_agents()
            if kept:  # the keeper holds it, and leaves why it cannot
                why_not = AWAKE_PROBLEM_PATH.read_text() if AWAKE_PROBLEM_PATH.exists() else None
            else:
                why_not = awake.keep(hold_wanted(conn, live))
            if why_not and not alerts.get("keep_awake"):
                alerts["keep_awake"] = True  # told once, kept across runs
                events.append(f"KEEP AWAKE: the computer cannot be held awake here ({why_not}), so it may sleep while workers run")
            idle = set()  # sessions whose turn has ended at this look: their held answers go before a queued spawn
            if time.monotonic() - token_refreshed >= TOKEN_REFRESH_SECONDS and tokens_wanted(sessions):
                token_index(refresh=True)
                token_refreshed = time.monotonic()
            for s in sessions:
                if s["id"] in held:
                    continue
                try:  # one session that cannot be looked at must not hide the others
                    a = live.get(s["pane_id"])
                    state = a["agent_status"] if a else "gone"
                    key = s["id"]
                    if alerts.get(key, {}).get("pane", s["pane_id"]) != s["pane_id"]:  # restarted
                        if "waiting" in alerts[key]:  # on a run of the dead process, which the resumed screen still shows
                            alerts[key]["dead_wait"] = alerts[key]["block"]
                        # only what was the dead process's: what was read of the status file and seen of its blocks stays
                        for dead in ("state", "waiting", "nudges", "answers_failed", "auto_last", "gone_looks", "gone_told"):
                            alerts[key].pop(dead, None)
                    alerts.setdefault(key, {})["pane"] = s["pane_id"]
                    if state in ("idle", "done"):
                        idle.add(key)
                    events.extend(health_events(conn, s, a, state, alerts))
                    conn.commit()
                    snapshot = {"state": state, "sequence": a.get("state_change_seq") if a else None}
                    before = alerts.get(key, {}).get("state")
                    status_events(conn, s, alerts, events, not (state in ("idle", "done") and before == snapshot))
                    if gone := gone_events(conn, s, live, alerts):
                        events.extend(gone)
                        conn.commit()
                        continue
                    if before != snapshot:
                        line = None
                        if not first and state in ("idle", "done", "blocked", "unknown", "gone"):
                            line = f"S{s['id']} T{s['task_id']} {s['agent']} → {state}"
                        elif first and state in ("idle", "done", "blocked", "gone"):
                            line = f"S{s['id']} T{s['task_id']} {s['agent']} is {state} (at watch start)"
                        if state == "gone" and not s["external"]:
                            line = None  # gone_events tells it once the agent stays gone
                        if line and state != "gone":
                            screen = read_screen(s["agent"])
                            login_check(screen, s, sessions, alerts)
                            if state == "blocked":
                                prompt = prompt_summary(screen)
                                if hwgates.may_auto_approve(s) and auto_approve(conn, s, screen, alerts):
                                    line = None  # handled by rule; logged, no need to wake Herdwright
                                else:
                                    line += f" · prompt: {prompt}" if prompt else ""
                            elif state in ("idle", "done"):
                                recent = read_screen(s["agent"], "recent-unwrapped", 150)
                                said = turn_text(s)
                                if (live_agents().get(s["pane_id"]) or {}).get("state_change_seq") != snapshot["sequence"]:
                                    continue  # its turn moved on during the reads: judge them together next look
                                line = settle_turn(conn, s, screen, alerts, line, snapshot["sequence"], recent, said)
                            hit = line and state not in ("idle", "done") and limit_line(screen)
                            if hit:
                                line += f" · possible usage limit: {hit}"
                        if line:
                            events.append(line)
                        alerts.setdefault(key, {})["state"] = snapshot
                        conn.commit()
                    if state == "working" and (line := scan_working(conn, s, alerts, scanned)):
                        events.append(line)
                    conn.commit()
                    if state in ("idle", "done") and not s["external"] and (line := deliver_answers(conn, s, snapshot["sequence"], alerts)):
                        events.append(line)
                    conn.commit()
                    lapse = lapse_tick(s, state, snapshot["sequence"], alerts)
                    if lapse:
                        kind, text = lapse
                        if kind == "nudge":
                            log_event(conn, s["task_id"], "auto", text)
                        else:
                            events.append(text)
                    conn.commit()
                except Exception as e:
                    print(f"watch error: S{s['id']}: {e}", file=sys.stderr, flush=True)
                    conn.rollback()  # what it had not saved is read again
                    error = f"{type(e).__name__}: {e}"
                    seen = alerts.setdefault(s["id"], {})
                    seen["look_error"] = [error, seen["look_error"][1] + 1 if seen.get("look_error", [None])[0] == error else 1]
                    if seen["look_error"][1] == 2:  # told once, when it lasts: a passing failure is read again quietly
                        events.append(f"S{s['id']} T{s['task_id']} {s['agent']} · the watcher could not look at this session: {error}")
                    conn.commit()
                else:
                    alerts.get(s["id"], {}).pop("look_error", None)
            for s in open_prs:
                events.extend(pr_events(conn, s, alerts))
                conn.commit()
            events += hwconductor.tick(
                conn,
                alerts,
                hw_cli,
                idle=idle,
                at_work=finished_at_work(conn),
                free=lambda: slot_free(conn),
                wakes=events,
            )
            if daemon:
                events.extend(standing_check(conn, live, alerts))
                active = tracked or bool(conn.execute("SELECT 1 FROM tasks WHERE status='active'").fetchone())
            alerts["watching"] = True
            conn.commit()
            if claude:
                deliver_to_pane(pane, live, active, alerts)
            conn.commit()
            notify_new(conn)
            conn.close()
        except Exception as e:  # keep the watch alive through transient failures
            print(f"watch error: {e}", file=sys.stderr, flush=True)
            if conn:
                conn.close()  # rolls its work back now: a traceback can keep it alive, and with it the write lock
        shown = []
        try:
            if record:
                shown = deliver(due_by_reply(record), record, pane)
            elif not daemon:  # the kept watcher on Claude Code delivers through the turn-end hook or the pane, above
                shown = deliver(lambda _, e: not e["shown"])
        except sqlite3.Error as e:
            print(f"watch error: {e}", file=sys.stderr, flush=True)
        if once and shown:
            return True
        if kept and program_stamp() != program:
            print("the program changed (a merge or an update): the keeper starts this watcher again", flush=True)
            sys.exit(5)
        time.sleep(interval)


def program_stamp():
    """When the newest file of the program changed."""
    return max((p.stat().st_mtime for p in PROGRAM_DIR.rglob("*") if "__pycache__" not in p.parts and p.is_file()), default=0)


def lock_lost_line():
    h = read_lock()
    why = (
        "the lock file is corrupt, so who holds it is unknown"
        if h and h.get("corrupt")
        else f"another session took over as Herdwright ({describe(h)})"
        if h
        else "the Herdwright lock was released"
    )
    return f"LOCK LOST: {why}. Stop acting as Herdwright: no watcher, relaying or commits; read-only from now on."


def hold_wanted(conn, live):
    """Whether there is work to hold the computer awake for: a worker is at work, or the coordinator is in a turn."""
    return bool(
        conn.execute("SELECT 1 FROM sessions WHERE status='running'").fetchone()
        or (live.get(os.environ.get("HERDR_PANE_ID")) or {}).get("agent_status") == "working"
    )


PANE_IDLE_SECONDS = 30  # how long the coordinator's pane is idle before anything is typed into it
BOX_HELD_SECONDS = 15 * 60  # an unsent text or a dialog that keeps a wake out this long is the user's to know of


def deliver_to_pane(pane, live, active, alerts, now=None):
    """The long-lived watcher's wake on Claude Code for when no turn-end hook waits (a turn that died ran none): type
    the undelivered events, and those a turn died with (queue_lost), into the coordinator's `pane` once it has been idle
    PANE_IDLE_SECONDS with an empty input box, while there is work (`active`). Unsent text or an open dialog is never
    typed over; after BOX_HELD_SECONDS of it the user is notified, once."""
    now = time.time() if now is None else now
    seen = alerts.setdefault("pane", {})
    events, status = queue_due() + queue_lost(now), (live.get(pane) or {}).get("agent_status")
    if not (events and active) or hwlib.flock_held(WAITER_LOCK_PATH) or status not in ("idle", "done", "blocked"):
        seen.clear()
        return
    if status == "blocked":
        seen.pop("idle_since", None)
    else:
        if now - seen.setdefault("idle_since", now) < PANE_IDLE_SECONDS:
            return
        screen = hwrunner.read_screen(pane, ansi=True)
        if screen.returncode == 0 and hwlib.input_box_is_empty(screen.stdout):
            if (live_agents().get(pane) or {}).get("agent_status") not in ("idle", "done"):  # it changed since this look began
                return
            if hwrunner.prompt(pane, "\n".join([WAKE_HEADING, *map(event_line, events)])).returncode == 0:
                queue_delivered(events, "pane")
                seen.clear()
            return
    if now - seen.setdefault("held_since", now) >= BOX_HELD_SECONDS and not seen.get("told"):
        seen["told"] = hwrunner.notify(
            "Herdwright cannot wake its coordinator", f"{len(events)} event(s) wait: its input box holds unsent text, or a dialog is open"
        )


STANDING_SECONDS = 15 * 60  # work that stands still this long wakes Herdwright, and as long again after, the user
BACKGROUND_WORK_SECONDS = 30 * 60  # a background run (HW:WAITING) counts as work this long: one can hang for ever
STANDING_NAMED = 5  # the most tasks a standing-work line names, so it stays readable as a notification


def standing_check(conn, live, alerts, now=None):
    """Work that stands still: no worker is working, or on a background run under BACKGROUND_WORK_SECONDS, and an active
    task has nothing waiting on the user. After STANDING_SECONDS in which nothing moved (no new event or question, no
    change of a task's or a session's state) Herdwright is woken with the returned line; after as long again the user is
    notified. Once each, until something moves."""
    now = time.time() if now is None else now
    state = alerts.setdefault("standing", {})
    tasks = conn.execute("SELECT * FROM tasks ORDER BY id").fetchall()
    on_user = {item["task"] for item in needs_input(conn)}
    standing = [t for t in tasks if t["status"] == "active" and f"T{t['id']}" not in on_user]
    busy, seen, runs = False, [], {}
    for s in conn.execute("SELECT * FROM sessions WHERE status IN ('running','waiting_user') ORDER BY id").fetchall():
        a = live.get(s["pane_id"]) or {}
        status = a.get("agent_status")
        seen.append([s["id"], s["status"], status, a.get("state_change_seq")])
        if status == "working":
            busy = True
        elif status in ("idle", "done") and (alerts.get(s["id"]) or {}).get("waiting"):
            since = runs[str(s["id"])] = state.get("runs", {}).get(str(s["id"]), now)
            busy = busy or now - since < BACKGROUND_WORK_SECONDS
    mark = [
        conn.execute("SELECT MAX(id) FROM events").fetchone()[0],
        conn.execute("SELECT MAX(id) FROM questions").fetchone()[0],
        [[t["id"], t["status"]] for t in tasks],
        seen,
    ]
    if busy or not standing:  # nothing of this look is stored but the runs, so a look at work writes nothing
        state.clear()
        state.update({"runs": runs} if runs else {})
        return []
    if state.get("mark") != mark:
        state.clear()
        state.update(mark=mark, since=now, runs=runs)
        return []
    state["runs"] = runs
    names = ", ".join(f"T{t['id']} {t['title']}" for t in standing[:STANDING_NAMED])
    if "woken" not in state:
        if now - state["since"] < STANDING_SECONDS:
            return []
        state["woken"] = now
        return [f"STANDING: nothing has moved for {STANDING_SECONDS // 60} min and no worker is at work: {names}. Take each one's next step, or park it."]
    if "told" not in state and now - state["woken"] >= STANDING_SECONDS and hwrunner.notify("Herdwright: work stands still", names):
        state["told"] = True
    return []


def wait_for_events():
    """The turn-end hook's side of the wake (Claude Code): wait until the long-lived watcher has queued something, print
    it and return True, so the hook's reminder wakes Herdwright with it. One waits at a time. False once no work has
    been tracked for a few looks."""
    WAITER_LOCK_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(WAITER_LOCK_PATH, "a") as waiter:
        try:
            fcntl.flock(waiter, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return False
        idle = 0
        while True:
            if not holds_lock():
                print(lock_lost_line(), flush=True)
                return True
            if events := queue_due():
                print("\n".join(map(event_line, events)), flush=True)
                queue_delivered(events, "hook")
                return True
            idle = 0 if has_tracked_work() else idle + 1
            if idle >= 5:
                return False
            ensure_watcher()
            time.sleep(WATCH_SECONDS)


# the line as Claude Code draws it, with its mark; anywhere else on a line it is someone quoting it
LOGIN_EXPIRED = re.compile(r"^\W*(?:API Error: )?Login reached its time limit · Please run /login", re.M)
LOGIN_TAIL_LINES = 12  # where the line stands while it is why the session stopped, the input box under it


def login_check(screen, s, sessions, alerts):
    """Notify the user when a worker's screen shows the login has expired: the coordinator, on the same login, cannot
    act. Once per expiry: not again until a session that showed it has ended a turn without it."""
    seen = alerts.setdefault(s["id"], {})
    if LOGIN_EXPIRED.search("\n".join(screen.strip().splitlines()[-LOGIN_TAIL_LINES:])):
        told = any((alerts.get(o["id"]) or {}).get("login_expired") for o in sessions)
        if told or hwrunner.notify("Claude login expired: run /login", f"S{s['id']} T{s['task_id']} {s['agent']} stopped on it"):
            seen["login_expired"] = True
    elif seen.get("login_expired"):
        for o in sessions:
            (alerts.get(o["id"]) or {}).pop("login_expired", None)


PROMPT_LINE = re.compile(r"(\?\s*$|^\s*(Read|Bash|Edit|Write|Fetch|Update|Agent|Skill)\(|Dangerous|^\s*❯?\s*\d\.\s)")


def prompt_summary(screen):
    """The pending permission prompt in a worker's screen, condensed to one line (what it wants, the options)."""
    lines = [l.strip(" │┃").strip() for l in (screen or "").splitlines()[-30:]]
    keep = [l for l in lines if l and PROMPT_LINE.search(l) and "Tip:" not in l]
    return " | ".join(keep)[:600]


TOOLING_DIRS = {".git", "tools", "bin", "node_modules", ".venv", "venv", "__pycache__", ".ext"}


def output_files_since(worktree, since):
    """How many files in the worktree changed after `since` (epoch), ignoring tooling, so work products
    count as progress and re-tooling doesn't."""
    if not worktree or not Path(worktree).is_dir():
        return 0
    n = 0
    for root, dirs, files in os.walk(worktree):
        dirs[:] = [d for d in dirs if d not in TOOLING_DIRS]
        for f in files:
            try:
                n += "BRIEF" not in f and os.lstat(os.path.join(root, f)).st_mtime > since  # lstat: a broken link has a time too
            except OSError:  # deleted while we walked
                pass
    return n


AUTO_APPROVE_PATH = PROFILE_DIR / "config" / "auto-approve.json"


def auto_approve(conn, s, screen, alerts):
    """Answer a routine permission prompt by rule, without waking Herdwright. Rules live in the profile's
    config/auto-approve.json: [{"name", "prompt" (text that must appear), "path_prefixes" (the Read/Bash
    target must start with one), "option" (text of the one-time option that must be offered), "key"}].
    A prompt already answered once that is still showing is left for Herdwright."""
    rules = read_json(AUTO_APPROVE_PATH, [])
    tail = "\n".join((screen or "").splitlines()[-30:])
    seen = alerts.setdefault(s["id"], {})
    if seen.get("auto_last") == tail:
        return False
    for r in rules:
        if r["prompt"] not in tail or r["option"] not in tail:
            continue
        targets = re.findall(r"(?:Read|Bash)\((.*?)\)\s*$", tail, re.M)
        prefixes = [os.path.expanduser(x) for x in r.get("path_prefixes", [])]
        targets = [os.path.normpath(t) for t in targets]  # no `..` escapes out of an allowed prefix
        if not targets or not all(any(t.startswith(x) for x in prefixes) for t in targets):
            continue
        hwrunner.send_keys(s["agent"], r["key"])
        seen["auto_last"] = tail
        log_event(conn, s["task_id"], "auto", f"S{s['id']}: answered '{r['name']}' with {r['key']} for {', '.join(targets)}")
        return True
    return False


def hw_cli(args):
    """Run one `bin/hw` command as the conductor does (the lock and every gate apply as for a person): (exit code, output)."""
    r = run([sys.executable, str(HW_HOME / "bin" / "hw"), *args], check=False)
    return r.returncode, r.stdout + r.stderr


def time_asleep():
    """(seconds since boot, seconds of them asleep), or None where the OS has no pair of clocks to tell (then the stall
    clock counts wall time). macOS: CLOCK_MONOTONIC counts sleep and CLOCK_UPTIME_RAW does not; Linux: CLOCK_BOOTTIME
    counts suspend and CLOCK_MONOTONIC does not."""
    for with_sleep, without in (("CLOCK_MONOTONIC", "CLOCK_UPTIME_RAW"), ("CLOCK_BOOTTIME", "CLOCK_MONOTONIC")):
        if hasattr(time, with_sleep) and hasattr(time, without):
            since_boot = time.clock_gettime(getattr(time, with_sleep))
            return since_boot, since_boot - time.clock_gettime(getattr(time, without))
    return None


def seconds_asleep_since(seen, mark):
    """Seconds the machine slept since the watcher first saw `mark`, a session's last progress (its start or its plan's
    last change), from the time_asleep reading kept in `seen` then. 0 with no sleep clock, and after a reboot."""
    clock, kept = time_asleep(), seen.get("asleep_at")
    if not clock:
        return 0
    if not kept or kept[0] != mark.isoformat() or clock[0] < kept[1]:  # a new mark, or the since-boot clock went back
        seen["asleep_at"] = [mark.isoformat(), *clock]
        return 0
    return clock[1] - kept[2]


GONE_LOOKS = 20  # looks in a row (~60 s at WATCH_SECONDS) a session's agent is missing before the watcher closes it


def finished_at_work(conn):
    """The ids of finished sessions (DONE read, `finish` run) whose turn has not ended: the status file's `done:` line comes
    before the HW block, which holds the Follow-ups and Learnings, so one closed now loses them. The block of one whose turn
    has ended is read here, as only the looks at running sessions read a screen block. An agent that is gone has none."""
    finished = hwconductor.finished_sessions(conn)[0]
    live = live_agents() if finished else {}
    at_work = set()
    for s in finished:
        a = live.get(s["pane_id"])
        if not a:
            continue
        if a["agent_status"] in ("idle", "done"):
            if block := parse_block(read_screen(s["agent"], "recent-unwrapped", 150)):
                keep_notes(conn, s, block)
                conn.commit()  # the next one's screen is read with no write open
        else:
            at_work.add(s["id"])
    return at_work


def gone_events(conn, s, live, alerts):
    """Close a session whose agent is gone (killed, crashed, its pane closed), keeping its worktree and scratch, and say
    so once: missing from GONE_LOOKS looks in a row in which herdr answered (`live`, live_agents()). A look where herdr
    could not be reached (HERDR_UNREACHABLE) counts nothing. External sessions are the user's (cmd_adopt): never closed."""
    seen = alerts.setdefault(s["id"], {})
    if s["external"] or live is HERDR_UNREACHABLE:
        return []
    if s["pane_id"] in live:
        seen.pop("gone_looks", None)
        seen.pop("gone_told", None)
        return []
    if seen.get("gone_told"):
        return []
    seen["gone_looks"] = looks = seen.get("gone_looks", 0) + 1
    if looks < GONE_LOOKS:
        return []
    conn.commit()  # cmd_close writes through a connection of its own
    code, out = hw_cli(["close", f"S{s['id']}", "keep-worktree", "keep-scratch"])
    seen["gone_told"] = True  # with the line that tells it, at the caller's commit
    tag = f"S{s['id']} T{s['task_id']} {s['agent']} · GONE: its agent has been gone for {looks} looks"
    if code:
        return [f"{tag}, but the session could not be closed: {(out.strip().splitlines() or [f'exit {code}'])[0]}"]
    closed = f"{tag}; closed the session, worktree kept at {s['worktree']}"
    return [closed]


def health_events(conn, s, a, state, alerts):
    """Deterministic checks the watcher runs on every live session: no plan progress (while working, or idle on its
    HW:WAITING past STALL_MINUTES: a hung background run never starts the worker's next turn, T425), a context that
    was not compacted (compaction_check), long blocks."""
    out, seen = [], alerts.setdefault(s["id"], {})
    tag = f"S{s['id']} T{s['task_id']} {s['agent']}"
    now = datetime.now()
    started = datetime.strptime(s["created_at"], "%Y-%m-%d %H:%M")
    plans = session_plan_files(s)
    last = max([started] + [datetime.fromtimestamp(p.stat().st_mtime) for p in plans])
    asleep = seconds_asleep_since(seen, last)  # read in every state, so a mark set while idle is timed from when it was seen
    waiting = state in ("idle", "done") and seen.get("waiting")
    if state == "working" or waiting:
        idle = int(((now - last).total_seconds() - asleep) // 60)
        what = "no plan file yet" if not plans else "no plan progress"
        producing = idle >= STALL_MINUTES and output_files_since(s["worktree"], time.time() - STALL_MINUTES * 60) > 0
        again = seen.get("stall") == last.isoformat() and time.time() - seen.setdefault("stall_at", time.time()) >= 2 * STALL_MINUTES * 60
        if idle >= STALL_MINUTES and not producing and (seen.get("stall") != last.isoformat() or again):
            seen["stall"], seen["stall_at"] = last.isoformat(), time.time()  # one that lasts is told again every hour
            out.append(
                f"{tag} · STALL: waiting on {waiting}, {what} for {idle} min (read its screen: is that still running?)"
                if waiting
                else f"{tag} · STALL: {what} for {idle} min while working (check for re-tooling or repeated work)"
            )
    if state == "blocked":
        since = datetime.fromisoformat(seen.setdefault("blocked_since", now.isoformat()))
        if (now - since).total_seconds() >= 300 and not seen.get("block_reminded"):
            seen["block_reminded"] = True
            out.append(f"{tag} · still blocked after 5 min (queued prompt? read the screen again)")
    else:
        seen.pop("blocked_since", None)
        seen.pop("block_reminded", None)
    if line := compaction_check(s, alerts):
        out.append(f"{tag} · {line}")
    note_session_id(conn, s, a)  # the transcript's id, for the spend ledger; last, so no write waits on the reads above
    return out


ARM_MIN_SECONDS = 15  # an arm that wakes Herdwright sooner than this is lost: Claude is still finishing the Stop phase
GUARD_WAIT = 6  # seconds the turn-end guard waits for the Stop hook's watcher to come up


def hook_input():
    """The JSON Claude Code sends a hook on stdin ({} when there is none)."""
    try:
        return json.loads(sys.stdin.read() or "{}") if not sys.stdin.isatty() else {}
    except ValueError:
        return {}


def arm_ran_since(ts):
    try:
        return ARM_STAMP_PATH.stat().st_mtime >= ts
    except FileNotFoundError:
        return False


def has_tracked_work():
    conn = db()
    try:
        return bool(conn.execute("SELECT COUNT(*) FROM sessions WHERE status IN ('running','waiting_user')").fetchone()[0] or conn.execute(OPEN_PRS).fetchone())
    finally:
        conn.close()


def cmd_hook(args):
    """hook arm | hook stop-guard | hook turn-start | hook session-start [manual] [n] — Claude Code hooks (see
    .claude/settings.json). The first three act only in the session that holds the profile lock, arm and stop-guard
    only while sessions are tracked, so read-only sessions are untouched.
      session-start  (SessionStart) session start as a mechanism: see session_start_hook.
      arm         (Stop, asyncRewake) counts the turn that ended (tracked work or not) and retires the events it had in
                  front of it (queue_end_turn), then waits for the long-lived watcher's next event (wait_for_events): that
                  takes no model turn. It exits 2, which wakes Herdwright with the events on stderr, only when there are
                  events (or the lock is lost). One waits at a time; it gives up quietly when no work is tracked any more.
      Every one of the first three has the long-lived watcher run (ensure_watcher), and so do `start` and hw-pretool.
      stop-guard  (Stop) blocks ending a turn with tracked work and no live watcher, once per stop (stop_hook_active),
                  and leaves the stamp that lets the coordinator arm one itself (hwlib.stop_guard_asked_path).
      turn-start  (UserPromptSubmit) records that a turn of Herdwright is running."""
    mode = args[0] if args else ""
    if mode not in ("arm", "stop-guard", "turn-start", "session-start"):
        die("hook arm | hook stop-guard | hook turn-start | hook session-start [manual] [n]")
    data = hook_input()
    try:
        if mode == "session-start":
            session_start_hook(data, *args[1:3])
            return
        if mode == "turn-start":
            if holds_lock():
                ensure_watcher()
                queue_turn_started()
                remember_prompt(data)
            return
        if not holds_lock():
            return
        ensure_watcher()
        if mode == "arm":
            remember_reply(data)
            queue_end_turn(ack=True)  # every turn of Herdwright counts, with work tracked or not; its events are retired
        if (mode == "stop-guard" and data.get("stop_hook_active")) or not has_tracked_work():  # the flag first: never loops
            return
        if mode == "stop-guard":
            started = time.time()
            while not (watcher_alive() or arm_ran_since(started - 2)):  # arm may already have woken Herdwright with an event
                if time.time() >= started + GUARD_WAIT:
                    break
                time.sleep(0.3)
            else:
                return
            hwlib.stop_guard_asked_path(PROFILE_DIR).parent.mkdir(parents=True, exist_ok=True)
            hwlib.stop_guard_asked_path(PROFILE_DIR).touch()  # bin/hw-pretool lets the coordinator arm one, once
            print(
                "hw: sessions are tracked but no watcher is running, so you'd miss a worker finishing or asking. "
                "Arm one: run `bin/hw watch --once` in the background (Bash run_in_background), then end your turn.",
                file=sys.stderr,
            )
            sys.exit(2)
        ARM_STAMP_PATH.parent.mkdir(parents=True, exist_ok=True)
        ARM_STAMP_PATH.touch()
        armed_at = time.time()
        with contextlib.redirect_stdout(sys.stderr):
            woke = wait_for_events()
        if woke:
            time.sleep(max(0, ARM_MIN_SECONDS - (time.time() - armed_at)))
            sys.exit(2)
    except SystemExit:
        raise
    except sqlite3.DatabaseError as e:  # stop-guard blocks with the reason; arm does not wake: it runs after every turn
        print(f"hw: {hwlib.database_failure(e, DB_PATH)}", file=sys.stderr)
        sys.exit(2 if mode == "stop-guard" else 1)
    except Exception as e:  # a broken hook must never wedge a turn: report it without blocking
        print(f"hw hook {mode}: {e}", file=sys.stderr)
        sys.exit(1)


CONTEXT_BUDGET_WORDS = 2500
TIDY_SUGGEST_SHARE = 0.9  # from this share of the budget the budget line names `bin/hw tidy` (T352)


def manual_file():
    """The coordinator's operating manual: Herdwright puts it in the coordinator's context itself (manual_parts,
    coordinator_kit). The repo's AGENTS.md, which every agent in the repo reads, is a plain repo file."""
    return HW_HOME / "manual.md"


def start_reading():
    """What every Herdwright session reads besides the manual: `start` names them (Claude Code), or they are loaded as
    instructions (OpenCode). playbook.md and failure-modes.md are not among them: the skills of the moments they apply
    to (new-task, check-workers) have them read."""
    return [PROFILE_DIR / "profile.md", PROFILE_DIR / "lessons.md", long_memory_dir() / "index.md"]


HOOK_OUTPUT_CAP = 10_000  # characters of one hook's output Claude Code hands the model whole (its hooks reference)
START_FILE_HEADER = "Start-of-session file {path}, in your context from the SessionStart hook (no need to read it again):\n\n"


def start_file_text(path):
    """What the SessionStart hook prints for one start-of-session file, or None when the file is not there or would
    not reach the model whole: `start` then names it to be read."""
    try:
        text = START_FILE_HEADER.format(path=path) + path.read_text()
    except OSError:
        return None
    return text if len(text) < HOOK_OUTPUT_CAP else None  # below it: the line's end counts too


def manual_part_header(n, total):
    return START_FILE_HEADER.format(path=f"{manual_file()} (part {n} of {total})")


def manual_parts():
    """The manual in pieces the SessionStart hook prints one each: its `## ` sections in order, packed while a piece
    and its header fit one hook output. The pieces join back to the file; a section too long for one hook output alone
    makes a piece too long, which test_every_manual_part_fits_one_hook_output catches."""
    room = HOOK_OUTPUT_CAP - len(manual_part_header(99, 99)) - 1  # - the line's end
    parts = []
    for section in filter(None, re.split(r"(?m)^(?=## )", manual_file().read_text())):
        if parts and len(parts[-1]) + len(section) <= room:
            parts[-1] += section
        else:
            parts.append(section)
    return parts


def manual_part_text(n):
    parts = manual_parts()
    return manual_part_header(n, len(parts)) + parts[n - 1]


def session_start_hook(data, which=None, part=None):
    """`hook session-start [manual] [n]` — what Claude Code runs when a session starts in Herdwright's folder, new, resumed,
    cleared or compacted; what it prints is in the model's context before the first message. Without `n` it runs
    `start` itself (onboarding for a new user; else the lock and the digest), so session start does not rest on the
    model following the manual. With `manual n` it prints the manual's n-th part (manual_parts), to a new user too;
    with `n` the n-th start-of-session file (start_reading), once there is a profile. One hook each, because one
    hook's output is capped: a part or start file more needs an entry more in .claude/settings.json, which
    test_claude_code_runs_the_session_start_hook_once_and_once_per_start_file holds to both; a manual hook past
    the last part prints nothing, as a long checkout path needs more parts than a short one. A worker
    session gets nothing, it is not Herdwright: one spawn started (HW_SESSION), or one an install from before the
    rename started in a worktree of this repository (the same under its old name; `start` itself only names that
    variable as not read, see old_variables_note). So does a linked worktree of this repository that has no profile of
    its own: what starts there without HW_SESSION is a worker herdr resumed bare (T533), never Herdwright."""
    if os.environ.get("HW_SESSION") or os.environ.get(OLD_VARIABLES + "SESSION"):
        return
    if PROFILE_DIR == (HW_HOME / "profile").resolve() and not (PROFILE_DIR / "profile.md").exists() and (HW_HOME / ".git").is_file():
        return
    if which is None:
        if data.get("session_id"):  # the hook's own word for the session, where its environment does not carry one
            os.environ.setdefault("CLAUDE_CODE_SESSION_ID", data["session_id"])
        print(
            "Herdwright session start: the SessionStart hook has run `bin/hw start` for this session. What it printed "
            "follows; it is the start the manual describes, so act on it before anything else.",
            flush=True,
        )
        cmd_start([], from_hook=True)
        return
    if which == "manual":
        total = len(manual_parts())
        if not (part or "").isdigit() or int(part) < 1:
            die(f"hook session-start manual [1-{total}]")
        if int(part) <= total:  # a shorter manual or checkout path leaves a hook with no part: it says nothing
            print(manual_part_text(int(part)))
        return
    files = start_reading()
    if not which.isdigit() or not 1 <= int(which) <= len(files):
        die(f"hook session-start [1-{len(files)}]")
    if (PROFILE_DIR / "profile.md").exists() and (text := start_file_text(files[int(which) - 1])):
        print(text)


def context_words():
    """(words per always-loaded file, budget). The budget is `context_budget_words` in the profile's
    config/settings.json (default 2500); the files are what every Herdwright session reads at start."""
    files = {f.name: f for f in [manual_file()] + start_reading()}
    budget = read_json(PROFILE_DIR / "config" / "settings.json", {}).get("context_budget_words", CONTEXT_BUDGET_WORDS)
    return {n: len(f.read_text().split()) for n, f in files.items() if f.exists()}, budget


def context_line():
    words, budget = context_words()
    total = sum(words.values())
    detail = ", ".join(f"{n} {w}" for n, w in sorted(words.items(), key=lambda kv: -kv[1]))
    if total > budget:
        line = (
            f"context: OVER BUDGET, {total} words of {budget} always loaded ({detail}). Prune, or move content into a "
            "skill that loads when needed (`learn` skill); don't grow these files"
        )
    else:
        line = f"context: {total} of {budget} words always loaded ({detail})"
    return line + ("; `bin/hw tidy` proposes what to prune" if total >= budget * TIDY_SUGGEST_SHARE else "")


def deny_tools_line():
    """The `start` note when no worker tool is denied by name, or None when `worker.deny_tools` names some.
    A profile from before the rename has no such key (the old code kept the list in code), so its workers
    would be denied only the built-in tools of `CLAUDE_TOOLS_OFF` and could call a connector's write tools."""
    if worker_deny_tools():
        return None
    return (
        "NO WORKER TOOL IS DENIED BY NAME: `config/settings.json` sets no `worker.deny_tools` (or it is empty), so workers "
        "are denied only the built-in tools Herdwright turns off and may call a connector's write tools. Copy the `worker.deny_tools` list from "
        "`profile.template/config/settings.json` if your profile uses such a connector."
    )
