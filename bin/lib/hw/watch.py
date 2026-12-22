# bin/hw part: watch. It runs inside bin/hw's own namespace (see PARTS there), not as a module of its own.
def cmd_watch(args):
    """Emit one line whenever a managed worker changes to a state that needs Herdwright's attention. Three ways to run it:
      watch            under the Monitor tool: prints events until stopped
      watch --once     exits after the first event(s) and remembers what it has reported, so a re-armed watch only
                       reports new changes (Claude Code: the Stop hook re-arms it after every turn)
      watch --daemon   OpenCode, which has no such hook: one long-lived process, started by `start`. For every new
                       event, and for one still un-acked after a turn of the coordinator's session has ended with it
                       (due_by_reply), it wakes the coordinator's session through its server (wake_coordinator) and
                       keeps the receipt on the event. It ends when the coordinator's server is gone.
    One watcher per profile. Exits (3) when this session loses the Herdwright lock."""
    once, daemon = "--once" in args, "--daemon" in args
    until_idle = "--exit-when-idle" in args  # the Stop hook's watcher gives up when no work is tracked any more
    idle_ticks, tracked = 0, True
    rest = [a for a in args if not a.startswith("--")]
    interval = float(rest[0]) if rest else WATCH_SECONDS
    db().close()
    require_lock()
    record, pane = (coordinator_record(), me()["pane"]) if daemon else (None, None)
    if daemon and not record:
        die("`watch --daemon` wakes an OpenCode coordinator through its server: it runs in a session opened by `bin/hw coordinator`")
    if not claim_watcher():
        print(f"WATCH_ALREADY_RUNNING pid {watcher_alive()}: one watcher is enough; it will wake Herdwright.", flush=True)
        sys.exit(4)
    again = [] if daemon else queue_represent()  # due ones only: the long-lived watcher's `start` lists them all itself
    for line in again:
        print(line, flush=True)
    if once and again:
        return True
    saved, cut_state = read_state(WATCH_STATE_PATH, None)
    prev = {int(k): v for k, v in saved.items()} if saved is not None else {}
    first = saved is None
    alerts_path = WATCH_STATE_PATH.with_name("watch-alerts.json")
    saved_alerts, cut_alerts = read_state(alerts_path, {})
    alerts = {int(k) if k.isdigit() else k: v for k, v in saved_alerts.items()}  # health alerts already reported, kept across runs
    cut = [line for line in (cut_state, cut_alerts) if line]  # told in the first look's events
    token_refreshed = -TOKEN_REFRESH_SECONDS
    awake = hwawake.Awake()
    while True:
        if not holds_lock():
            h = read_lock()
            lost = (
                "LOCK LOST: "
                + (
                    "the lock file is corrupt, so who holds it is unknown"
                    if h and h.get("corrupt")
                    else f"another session took over as Herdwright ({describe(h)})"
                    if h
                    else "the Herdwright lock was released"
                )
                + ". Stop acting as Herdwright: no watcher, relaying or commits; read-only from now on."
            )
            print(lost, flush=True)
            if daemon and server_alive(record):
                wake_coordinator(record, pane, [lost])
            sys.exit(3)
        start_closed_work_check()  # a session left open for days has no start to do it
        if daemon and not server_alive(record):
            print("COORDINATOR GONE: its OpenCode server has stopped, so there is no session to wake. The watcher ends.", flush=True)
            return False
        events, conn, cut = cut, None, []
        try:
            conn = db()
            sessions = conn.execute("SELECT * FROM sessions WHERE status IN ('running','waiting_user')").fetchall()
            open_prs = conn.execute(OPEN_PRS).fetchall()
            tracked = bool(sessions or open_prs)
            # only a running session holds the computer awake: one waiting for the user does no work, an open PR none
            if (why_not := awake.keep(any(s["status"] == "running" for s in sessions))) and not alerts.get("keep_awake"):
                alerts["keep_awake"] = True  # told once, kept across runs
                events.append(f"KEEP AWAKE: the computer cannot be held awake here ({why_not}), so it may sleep while workers run")
            live = live_agents()
            idle = set()  # sessions whose turn has ended at this look: the conductor may replace a handed-over build
            if time.monotonic() - token_refreshed >= TOKEN_REFRESH_SECONDS and tokens_wanted(conn, sessions):
                token_index(refresh=True)
                token_refreshed = time.monotonic()
            for s in sessions:
                try:  # one session that cannot be looked at must not hide the others
                    a = live.get(s["pane_id"])
                    state = a["agent_status"] if a else "gone"
                    key = s["id"]
                    if state in ("idle", "done"):
                        idle.add(key)
                    for line in health_events(conn, s, a, state, alerts):
                        events.append(line)
                    snapshot = {"state": state, "sequence": a.get("state_change_seq") if a else None}
                    status_events(conn, s, alerts, events, not (state in ("idle", "done") and prev.get(key) == snapshot))
                    if gone := gone_events(conn, s, live, alerts):
                        events += gone
                        continue
                    if prev.get(key) != snapshot:
                        line = None
                        if not first and state in ("idle", "done", "blocked", "unknown", "gone"):
                            line = f"S{s['id']} T{s['task_id']} {s['agent']} → {state}"
                        elif first and state in ("idle", "done", "blocked", "gone"):
                            line = f"S{s['id']} T{s['task_id']} {s['agent']} is {state} (at watch start)"
                        if state == "gone" and not s["external"]:
                            line = None  # gone_events tells it once the agent stays gone
                        if line and state != "gone":
                            screen = read_screen(s["agent"])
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
                                conn.commit()  # a block it recorded is stored with its announcement, like the status file's
                            hit = line and state not in ("idle", "done") and limit_line(screen)
                            if hit:
                                line += f" · possible usage limit: {hit}"
                        if line:
                            events.append(line)
                        prev[key] = snapshot
                    if state == "working" and (line := scan_working(conn, s, alerts)):
                        events.append(line)
                    if state in ("idle", "done") and not s["external"] and (line := deliver_answers(conn, s, snapshot["sequence"], alerts)):
                        events.append(line)
                    lapse = lapse_tick(s, state, snapshot["sequence"], alerts)
                    if lapse:
                        kind, text = lapse
                        if kind == "nudge":
                            log_event(conn, s["task_id"], "auto", text)
                        else:
                            events.append(text)
                except Exception as e:
                    print(f"watch error: S{s['id']}: {e}", file=sys.stderr, flush=True)
                    error = f"{type(e).__name__}: {e}"
                    seen = alerts.setdefault(s["id"], {})
                    seen["look_error"] = [error, seen["look_error"][1] + 1 if seen.get("look_error", [None])[0] == error else 1]
                    if seen["look_error"][1] == 2:  # told once, when it lasts: a passing failure is read again quietly
                        events.append(f"S{s['id']} T{s['task_id']} {s['agent']} · the watcher could not look at this session: {error}")
                else:
                    alerts.get(s["id"], {}).pop("look_error", None)
            for s in open_prs:
                events.extend(pr_events(conn, s, alerts))
            events += hwconductor.tick(
                conn,
                alerts,
                hw_cli,
                idle=idle,
                at_work=finished_at_work(conn),
                free=lambda: slot_free(conn),
                may_prompt=lambda tid: not token_cap_hold(conn, tid),
            )
            first = False
            conn.commit()
            conn.close()
        except Exception as e:  # keep the watch alive through transient failures
            print(f"watch error: {e}", file=sys.stderr, flush=True)
            if conn:
                conn.close()  # rolls its work back now: a traceback can keep it alive, and with it the write lock
        shown = queue_add(events) + (queue_represent(due_by_reply(record)) if daemon else [])
        # What this look has seen is saved as soon as its events are queued, before the wake (a call that can take
        # long): a watcher stopped in between would have its successor read the same reports and raise them again.
        write_state(WATCH_STATE_PATH, prev)
        write_state(alerts_path, alerts)
        for line in shown:
            print(line, flush=True)
        if daemon and shown:
            receipt = wake_coordinator(record, pane, shown)
            queue_receipt(shown, receipt)
            print(f"woke the coordinator: {json.dumps(receipt)}", flush=True)
        if once and events:
            return True
        idle_ticks = 0 if tracked else idle_ticks + 1
        if until_idle and idle_ticks >= 5:
            return False
        time.sleep(interval)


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
    seen["gone_looks"] = looks = seen.get("gone_looks", 0) + 1
    if looks < GONE_LOOKS or seen.get("gone_told"):
        return []
    seen["gone_told"] = True
    conn.commit()  # cmd_close writes through a connection of its own
    code, out = hw_cli(["close", f"S{s['id']}", "keep-worktree", "keep-scratch"])
    tag = f"S{s['id']} T{s['task_id']} {s['agent']} · GONE: its agent has been gone for {looks} looks"
    if code:
        return [f"{tag}, but the session could not be closed: {(out.strip().splitlines() or [f'exit {code}'])[0]}"]
    closed = f"{tag}; closed the session, worktree kept at {s['worktree']}"
    return [closed + "; " + restart_once(conn, s)] if s["teammate"] and s["status"] == "running" else [closed]


def health_events(conn, s, a, state, alerts):
    """Deterministic checks the watcher runs on every live session: no plan progress (while working, or idle on its
    HW:WAITING past STALL_MINUTES: a hung background run never starts the worker's next turn, T425), the task's token
    cap (token_cap_check), a build's hand-over (handover_check), long blocks."""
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
    note_session_id(conn, s, a)  # the transcript's id, kept so the spend ledger can find it after the session closes
    for check in (token_cap_check, handover_check):
        if line := check(conn, s, state, alerts):
            out.append(f"{tag} · {line}")
    return out


ARM_MIN_SECONDS = 15  # an arm that wakes Herdwright sooner than this is lost: Claude is still finishing the Stop phase
GUARD_WAIT = 6  # seconds the turn-end guard waits for the Stop hook's watcher to come up


def hook_input():
    """The JSON Claude Code sends a hook on stdin ({} when there is none)."""
    try:
        return json.loads(sys.stdin.read() or "{}") if not sys.stdin.isatty() else {}
    except ValueError:
        return {}


def compaction_notice(data):
    """The line that tells a terminal coordinator its context reached compaction_level(), or None. Once each time the
    context grows past the level (a mark file remembers it was told). `data` is the hook's input: its `transcript_path` is this session's transcript, whose last model call's
    context is the figure (hw-history)."""
    level = compaction_level()
    if not level:
        return None
    try:
        context = history.last_context(history.read_claude_file(Path(data.get("transcript_path") or ""))) or 0
    except history.Unreadable:
        return None
    if context < level:
        COMPACTION_TOLD_PATH.unlink(missing_ok=True)
        return None
    if COMPACTION_TOLD_PATH.exists():
        return None
    COMPACTION_TOLD_PATH.parent.mkdir(parents=True, exist_ok=True)
    COMPACTION_TOLD_PATH.touch()
    return (
        f"hw: this session's context is {context:,} tokens, past the {level:,} at which it is compacted: "
        "tell the user to type /compact (in a terminal only they can)"
    )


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
                  front of it (queue_end_turn), then runs the watcher inside the hook: re-arming takes no model turn. It exits
                  2, which wakes Herdwright with the events on stderr, only when there are events (or the lock is lost).
                  One watcher at a time; it gives up quietly when no work is tracked any more.
      stop-guard  (Stop) blocks ending a turn with tracked work and no live watcher, once per stop (stop_hook_active),
                  and leaves the stamp that lets the coordinator arm one itself (hwlib.stop_guard_asked_path).
      turn-start  (UserPromptSubmit) records that a turn of Herdwright is running, and tells a terminal coordinator
                  whose context reached the compaction level to have the user type /compact (compaction_notice)."""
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
                queue_turn_started()
                remember_prompt(data)
                if notice := compaction_notice(data):
                    print(notice)
            return
        if not holds_lock():
            return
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
        if watcher_alive():
            return
        try:
            with contextlib.redirect_stdout(sys.stderr):
                woke = cmd_watch(["--once", "--exit-when-idle"])
        except SystemExit as e:  # 3: lock lost (the message is already on stderr); 4: another watcher won the race
            woke = e.code == 3
        if woke:
            time.sleep(max(0, ARM_MIN_SECONDS - (time.time() - armed_at)))
            sys.exit(2)
    except SystemExit:
        raise
    except sqlite3.DatabaseError as e:  # stop-guard blocks with the reason; arm does not wake: it runs after every turn
        print(f"hw: {database_failure(e)}", file=sys.stderr)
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
    variable as not read, see old_variables_note)."""
    if os.environ.get("HW_SESSION") or os.environ.get(OLD_VARIABLES + "SESSION"):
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
