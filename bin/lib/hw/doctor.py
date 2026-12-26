# bin/hw part: doctor. It runs inside bin/hw's own namespace (see PARTS there), not as a module of its own.
def cmd_doctor(args):
    """doctor [--quiet] — the always-loaded context budget (the pre-commit hook runs it). Exits 1 when over."""
    words, budget = context_words()
    over = sum(words.values()) > budget
    if over or "--quiet" not in args:
        print(context_line(), file=sys.stderr if over else sys.stdout)
    sys.exit(1 if over else 0)


def cmd_paths(args):
    """Print where Herdwright's files are, for skills and scripts."""
    print(
        json.dumps(
            {
                "home": str(HW_HOME),
                "profile": str(PROFILE_DIR),
                "profile_exists": (PROFILE_DIR / "profile.md").exists(),
                "db": str(DB_PATH),
                "projects": str(PROJECTS_PATH),
                "briefs": str(PROFILE_DIR / "briefs"),
                hwagents.DEFAULT.KEY: str(MODEL_CONFIG[hwagents.DEFAULT.KEY][0]),
            },
            indent=2,
        )
    )


BRIEF_LINES = 12  # per section; the rest is "N more omitted"


def capped(lines, limit=BRIEF_LINES):
    return lines[:limit] + ([f"  … {len(lines) - limit} more omitted"] if len(lines) > limit else [])


def render_brief(conn, live=None):
    """Only what needs the user or Herdwright, in a bounded digest: what waits on the user (needs_input; every question,
    then the rest), sessions that
    need a look, PRs waiting on review, tasks not started; and, when there are any, spawns waiting for a slot. After a
    compaction it is the coordinator's record of every open thread the DB holds (T448)."""
    live = live if live is not None else live_agents()
    items = needs_input(conn)
    asks = [f"  {line}" for line in needs_lines([i for i in items if i["kind"] == "question"])]
    rest = [f"  {line}" for line in needs_lines([i for i in items if i["kind"] != "question"])]
    out = ["Waiting on the user:", *(asks + capped(rest) or ["  nothing"])]  # a question is never cut
    sess = []
    for s in conn.execute("SELECT * FROM sessions WHERE status IN ('running','waiting_user') ORDER BY id"):
        a = live.get(s["pane_id"])
        state = a["agent_status"] if a else "GONE"
        plans = session_plan_files(s)
        done, todo = plan_progress(plans[0]) if plans else (0, 0)
        note = f" · {s['hat'] or 'build'} {done}/{done + todo}{awaiting_note(plans)}" if plans else ""
        sess.append(f"  S{s['id']} T{s['task_id']} {s['agent']} {s['status']}/{state}{note}")
    out += ["Sessions running:", *(capped(sess) or ["  none"])]
    other = [
        f"  T{t['id']} {t['status']} {t['ticket'] or '-'} {t['title']}"
        for t in conn.execute("SELECT * FROM tasks WHERE status IN ('pr_open','intake','parked') ORDER BY id")
    ]
    out += ["PR open / not started / parked:", *(capped(other) or ["  none"])]
    slots = [f"  T{tid} {hat}" for tid, hat, _ in hwconductor.waiting_for_slot(conn)]
    if slots:
        out += ["Waiting for a slot:", *capped(slots)]
    return out


def plan_progress(plan):
    """(done, todo) of a plan file; open merge/push/raise-PR steps are counted apart by plan_awaiting, not as todo."""
    steps = hwlib.parse_plan_steps(plan.read_text())
    return sum(s["done"] for s in steps), sum(not s["done"] and not hwlib.step_exempt(s) for s in steps)


def plan_awaiting(plans):
    """How many unticked merge/push/raise-PR steps these plan files hold: work that is done but waits for the PR."""
    return sum(not st["done"] and hwlib.step_exempt(st) for plan in plans for st in hwlib.parse_plan_steps(plan.read_text()))


def awaiting_note(plans):
    n = plan_awaiting(plans)
    return f" (+{n} awaiting merge/PR)" if n else ""


def cmd_status(args):
    """status [--full | --brief]: the digest (render_digest), every detail (--full) or only what needs attention
    (--brief, as `start`)."""
    conn = db()
    if "--brief" in args:
        print("\n".join(render_brief(conn)))
        return
    full = "--full" in args
    token_index(refresh=True)
    print(render_status(conn) if full else render_digest(conn))


def script_findings(label, script, *args, limit=6):
    """Run a bin/hw-* check for `start`: exit 0 or a failure = nothing to show; exit 1 = its lines are the findings."""
    r = run([sys.executable, str(HW_HOME / "bin" / script), *args], check=False)
    lines = [l for l in r.stdout.splitlines() if l.strip()]
    if r.returncode != 1 or not lines:
        return []
    return [f"{label}:", *(f"  {l[:200]}" for l in lines[:limit]), *([f"  … {len(lines) - limit} more (bin/{script})"] if len(lines) > limit else [])]


def cmd_closed_work_check(args):
    """closed-work-check — the once-a-day look at the worktrees of closed sessions, which `start` no longer takes
    (T438): unlanded work found there becomes one wake event nobody has seen yet, so the watcher or the next `start`
    shows it. An accepted finding stays quiet. Landed worktrees of finished tasks are removed if they hold no ignored user
    files (remove_landed_worktrees). `start` and the watcher start it (start_closed_work_check)."""
    found = script_findings(
        "closed sessions whose worktree holds unlanded work (all of them: `bin/hw-crew reconcile --only closed`)", "hw-crew", "reconcile", "--only", "closed"
    )
    with contextlib.closing(db()) as conn, conn:  # not queue_add: that records an event as already shown
        found += remove_landed_worktrees(conn)
        if found:
            store_events(conn, ["\n".join(found)])


def start_closed_work_check():
    """Start the day's `closed-work-check` in the background unless one was started today. The day is written before
    the process starts, so two callers at the same moment start one."""
    today = f"{datetime.now():%Y-%m-%d}"
    if CLOSED_WORK_STAMP_PATH.exists() and CLOSED_WORK_STAMP_PATH.read_text() == today:
        return
    CLOSED_WORK_STAMP_PATH.parent.mkdir(parents=True, exist_ok=True)
    CLOSED_WORK_STAMP_PATH.write_text(today)
    subprocess.Popen(
        [sys.executable, str(HW_HOME / "bin" / "hw"), "closed-work-check"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
        env=os.environ | {"HW_PROFILE_DIR": str(PROFILE_DIR)},
    )


WATCH_SECONDS = 3.0  # how often a watcher looks at the sessions unless it is told otherwise
WATCH_LOG_BYTES = 1_000_000  # the long-lived watcher's log is cut back to its last half of this when it has grown past it


PROGRAM = [sys.executable, str(HW_HOME / "bin" / "hw")]  # what the keeper and the watcher are started with
PROGRAM_DIR = HW_HOME / "bin"  # a change in it starts the watcher again, with the new code
KEEPER_RESTART_SECONDS = 5.0  # the least time between two starts of the watcher
HOLD_LINGER_SECONDS = 60  # held this long after the last work: a worker's end to the turn its wake starts is no work


def ensure_watcher():
    """Have the long-lived watcher run, through its keeper: see hwlib.ensure_keeper. It never fails its caller."""
    try:
        return hwlib.ensure_keeper(PROFILE_DIR, [*PROGRAM, "watch", "--keep", str(WATCH_SECONDS)])
    except OSError as e:
        print(f"hw: the watcher could not be started: {e}", file=sys.stderr)
        return False


def keep_watcher(interval):
    """`watch --keep`: the small process that has the long-lived watcher run and holds the computer awake while there is
    work (hold_wanted), so neither ends with a watcher. It starts `watch --daemon --kept` again when that was killed or
    its program changed, and ends when the lock is lost or the coordinator is gone. One per profile."""
    path = PROFILE_DIR / ".cache" / "keeper.lock"
    path.parent.mkdir(parents=True, exist_ok=True)
    lock = open(path, "a")  # held, and so open, as long as this process runs
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return
    os.environ[NO_HEAL] = "1"  # inherited by the watcher and by the commands it runs (merge, close)
    lock.truncate(0)
    lock.write(json.dumps({"pid": os.getpid(), "holder": hwlib.lock_holder(PROFILE_DIR)}))
    lock.flush()
    AWAKE_PROBLEM_PATH.unlink(missing_ok=True)
    awake, child, started, worked = hwawake.Awake(), None, float("-inf"), float("-inf")
    while holds_lock():
        if child and child.poll() is not None:
            if child.returncode in (0, 3):  # its coordinator is gone, or the lock is
                return
            child = None
        if not child and not watcher_alive() and time.monotonic() - started >= KEEPER_RESTART_SECONDS:
            child, started = subprocess.Popen([*PROGRAM, "watch", "--daemon", "--kept", str(interval)]), time.monotonic()
        try:
            with contextlib.closing(db()) as conn:
                if hold_wanted(conn, live_agents()):
                    worked = time.monotonic()
            if why_not := awake.keep(time.monotonic() - worked < HOLD_LINGER_SECONDS):
                AWAKE_PROBLEM_PATH.write_text(why_not)
        except Exception as e:  # one bad look must not end the keeper
            print(f"keeper: {e}", file=sys.stderr, flush=True)
        time.sleep(interval)


def arm_watcher():
    """Have the long-lived watcher and its keeper run, and return the watcher's pid once it holds the watcher lock (or
    None). What they print is in the profile's .cache/watch.log, which keeps what the watcher before this one said last
    (why it ended) and does not grow for ever."""
    path = PROFILE_DIR / ".cache" / "watch.log"
    if path.exists() and path.stat().st_size > WATCH_LOG_BYTES:
        kept = path.read_bytes()[-WATCH_LOG_BYTES // 2 :]
        path.write_bytes(kept.partition(b"\n")[2] or kept)  # from its first whole line
    before = watcher_alive()
    if not (kept := ensure_watcher()):
        return before
    for _ in range(40):  # a replaced holder's watcher ends at its next look, and the new one starts after that
        time.sleep(0.25)
        # -1: it holds the lock but has not written its pid yet (T394); a replaced holder's watcher is still on its way out
        if (pid := watcher_alive()) and pid > 0 and not (kept == "replaced" and pid == before):
            return pid
    return None
