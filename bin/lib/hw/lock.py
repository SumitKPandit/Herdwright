# bin/hw part: lock. It runs inside bin/hw's own namespace (see PARTS there), not as a module of its own.
# ---------------------------------------------------------------- lock


GONE = "gone"


def pane_record(pane):
    """What herdr knows of a pane: its dict, GONE once it no longer exists, None when unknown
    (no pane, no herdr binary, odd output)."""
    if not pane:
        return None
    try:
        r = hwrunner.get_pane(pane)
        if "pane_not_found" in r.stdout + r.stderr:
            return GONE
        return json.loads(r.stdout)["result"]["pane"]
    except (OSError, ValueError, KeyError, TypeError):
        return None


def session_in(record):
    """The agent session herdr records in a pane record, or None."""
    if not isinstance(record, dict):
        return None
    return (record.get("agent_session") or {}).get("value")


def pane_session(pane):
    """The agent session herdr records for a pane: None when herdr, the pane or the session is unknown.
    This is the authority: after a restart, Bash may run under a helper whose env session id differs."""
    return session_in(pane_record(pane))


def me():
    """Identity of the Claude Code (or OpenCode) session running this command (falls back to the parent shell). Inside herdr
    the pane's session wins over the env var (see pane_session)."""
    pane = os.environ.get("HERDR_PANE_ID")
    agents = hwagents.AGENTS.values()
    session = pane_session(pane) or next((v for a in agents if (v := os.environ.get(a.SESSION_ENV))), None)
    pid = next((v for a in agents if (v := os.environ.get(a.PID_ENV))), "")
    return {"pane": pane, "agent_session": session, "pid": int(pid) if pid.isdigit() else os.getppid()}


def session_of(h):
    return h.get("agent_session")


def same_holder(a, b):
    if session_of(a) and session_of(b):
        return session_of(a) == session_of(b)
    return a.get("pid") == b.get("pid")


def holder_alive(h):
    """False once the holder's herdr pane is gone or runs another session. With a pane and a session the
    pane decides (the recorded pid may be a short-lived helper); a pane without a session, or no herdr,
    leaves the pid to decide: it must still exist. A corrupt lock's holder is unknown, so it counts as alive."""
    if h.get("corrupt"):
        return True
    record = pane_record(h.get("pane"))
    if record == GONE:
        return False
    session = session_in(record) if session_of(h) else None
    if session:
        return session == session_of(h)
    try:
        os.kill(h["pid"], 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        pass
    return True


CORRUPT_LOCK = {"corrupt": True}  # read_lock() of a lock file cut short: held by a session nobody can name


def read_lock():
    try:
        h = json.loads(LOCK_PATH.read_text())
    except FileNotFoundError:
        return None
    except ValueError:
        return CORRUPT_LOCK
    return h if isinstance(h, dict) else CORRUPT_LOCK


NO_HEAL = "HW_LOCK_NO_HEAL"  # set by the keeper, and so for its watcher and what they run: they outlive sessions


def heal_lock(h, caller):
    """A lock written under a helper's session id goes stale once herdr's pane session differs. When the
    caller sits in the holder's pane and that pane's session is the caller's, record the caller as holder.
    pane_session is asked again on purpose: me() also falls back to the env id, which is no proof.
    Never for a process that outlives its session (NO_HEAL): its pane may run a session that never took the lock."""
    pane = h.get("pane")
    if os.environ.get(NO_HEAL) or not (
        pane
        and pane == caller.get("pane")
        and caller.get("agent_session")
        and session_of(h) != caller["agent_session"]
        and pane_session(pane) == caller["agent_session"]
    ):
        return h
    if read_lock() != h:  # changed since it was read (e.g. a take-over): not ours to overwrite
        return h
    healed = h | {key: caller[key] for key in ("agent_session", "pid")}
    healed.pop("claude_session", None)
    tmp = LOCK_PATH.with_suffix(".tmp")  # not write_state: the lock is kept indented, as `acquire` writes it
    tmp.write_text(json.dumps(healed, indent=2) + "\n")
    os.replace(tmp, LOCK_PATH)
    print(f"hw: lock in pane {pane} healed: session {session_of(h) or '-'} -> {caller['agent_session']}", file=sys.stderr)
    return healed


def holds_lock():
    h = read_lock()
    caller = me()
    return bool(h) and same_holder(heal_lock(h, caller), caller)


def describe(h):
    if h.get("corrupt"):
        return f"the lock file {LOCK_PATH} is corrupt, so who holds it is unknown"
    return f"pane {h.get('pane') or '-'}, Claude session {session_of(h) or '-'}, pid {h.get('pid')}, since {h.get('acquired_at')}"


def require_lock():
    if holds_lock():
        return
    h = read_lock()
    if h and h.get("corrupt"):
        die(f"{describe(h)}. This session is read-only: to become Herdwright run `bin/hw lock acquire --take-over`.")
    if h and holder_alive(h):
        die(
            f"another session is acting as Herdwright for this profile ({describe(h)}). This session is "
            "read-only: status/list/show work; to become Herdwright run `bin/hw lock acquire --take-over`."
        )
    die("this session doesn't hold the Herdwright lock for this profile; run `bin/hw lock acquire` first.")


def record_coordinator(caller):
    """Remember the runtime session id of a session that takes the lock, once, so hw-history counts the coordinator's own
    tokens (they are in no task's figure). Called under the lock's guard."""
    sid = caller.get("agent_session")
    path = history_paths()["index"].parent / history.COORDINATORS_FILE
    recorded = read_json(path, [])
    if not sid or any(c.get("session") == sid for c in recorded):
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(recorded + [{"session": sid, "acquired_at": now()}], indent=1) + "\n")


LOCK_GUARD_WAIT = 10  # seconds `lock` waits for another process to let go of the lock guard


class LockGuardHeld(SystemExit):
    """`lock` gave up waiting for the lock guard: says nothing about who holds the lock itself."""

    def __init__(self, msg):
        super().__init__(1)
        self.msg = msg


def take_lock_guard(guard):
    """Hold the lock guard (an open file) and write this pid in it; die naming the holder's pid when another process
    keeps it past LOCK_GUARD_WAIT (a hung `bin/hw`)."""
    deadline = time.monotonic() + LOCK_GUARD_WAIT
    while True:
        try:
            fcntl.flock(guard, fcntl.LOCK_EX | fcntl.LOCK_NB)
            break
        except BlockingIOError:
            if time.monotonic() >= deadline:
                guard.seek(0)
                msg = (
                    f"the lock guard {guard.name} has been held for over {LOCK_GUARD_WAIT} s by pid "
                    f"{guard.read().strip() or 'unknown'}: if that process is hung, stop it and run this again"
                )
                print(f"hw: {msg}", file=sys.stderr)
                raise LockGuardHeld(msg) from None
            time.sleep(0.1)
    guard.truncate(0)  # in append mode a write goes to the end, which is 0 now
    guard.write(f"{os.getpid()}\n")
    guard.flush()


def cmd_lock(args):
    """lock status | lock acquire [--take-over] | lock release"""
    sub = args[0] if args else "status"
    require_profile()
    if sub == "acquire" and (holder := old_coordinator()):  # a second lock next to the one a live old session holds
        die(old_coordinator_note(holder))
    LOCK_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(LOCK_PATH.with_suffix(".guard"), "a+") as guard:  # not truncated: it names the pid that holds it
        take_lock_guard(guard)  # serialise read-modify-write of the lock file
        h, caller = read_lock(), me()
        h = heal_lock(h, caller) if h else h
        alive = bool(h) and holder_alive(h)
        if h and not alive and not same_holder(h, caller):
            LOCK_PATH.unlink(missing_ok=True)
            print(f"cleared stale lock ({describe(h)})")
            h = None
        if sub == "status":
            print(json.dumps({"holder": h, "holder_alive": alive if h else None, "you_hold_it": bool(h) and same_holder(h, caller), "you": caller}, indent=2))
        elif sub == "acquire":
            if h and not same_holder(h, caller) and "--take-over" not in args:
                print(
                    f"hw: {describe(h)}." if h.get("corrupt") else f"hw: the lock is held by a live session ({describe(h)}).",
                    "Choose: stay read-only, or `bin/hw lock acquire --take-over` (its watcher will exit and it must step down).",
                    file=sys.stderr,
                )
                sys.exit(2)
            record_coordinator(caller)
            if h and same_holder(h, caller):
                print("you already hold the lock")
                return
            LOCK_PATH.write_text(json.dumps(caller | {"acquired_at": now()}, indent=2) + "\n")
            print("replaced a corrupt lock file" if h and h.get("corrupt") else "took over the lock from " + describe(h) if h else "acquired the lock")
        elif sub == "release":
            if not (h and same_holder(h, caller)):
                die("you don't hold the lock")
            LOCK_PATH.unlink()
            print("released the lock")
        else:
            die("lock status | lock acquire [--take-over] | lock release")


def herdr_json(args):
    r = hwrunner.herdr(*args)
    if r.returncode != 0:
        die(f"herdr {' '.join(args)} failed:\n{r.stderr or r.stdout}")
    return json.loads(r.stdout)
