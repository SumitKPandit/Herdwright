# bin/hw part: board. It runs inside bin/hw's own namespace (see PARTS there), not as a module of its own.
BOARD_PORT = 8378  # `board_port` in config/settings.json changes it (coordinator, Q1108)
BOARD_HOST = "127.0.0.1"  # this machine only, never the network (coordinator, Q1093)
BOARD_PAGE = HW_HOME / "board" / "index.html"
BOARD_FONTS = HW_HOME / "board" / "fonts"  # bundled, served by the board itself (licences: THIRD_PARTY_LICENSES.md)
BOARD_FONT_PATH = re.compile(r"/fonts/([A-Za-z0-9-]+\.ttf)")
BOARD_PID_PATH = PROFILE_DIR / ".cache" / "board.json"
BOARD_LOCK_PATH = PROFILE_DIR / ".cache" / "board.lock"
BOARD_LOG_PATH = PROFILE_DIR / ".cache" / "board.log"
_board_lock = None
_board_tokens = {"at": 0.0, "lock": threading.Lock()}


class BoardHandler(BaseHTTPRequestHandler):
    """The board's reads: the page, its fonts and its data, read from the database on every request. Nothing else."""

    def do_GET(self):
        self.answer(with_body=True)

    def do_HEAD(self):
        self.answer(with_body=False)

    def refuse(self):
        self.send_error(405)  # slice 1 only reads

    do_POST = do_PUT = do_DELETE = do_PATCH = do_OPTIONS = refuse

    def answer(self, with_body):
        port = self.server.server_address[1]
        if self.headers.get("Host") not in (f"{BOARD_HOST}:{port}", f"localhost:{port}"):
            return self.send_error(403)  # a page of another site reaching this port through DNS rebinding
        if self.path == "/":
            body, kind = BOARD_PAGE.read_bytes(), "text/html; charset=utf-8"
        elif self.path == "/board.json":
            body, kind = json.dumps(board_data_now()).encode(), "application/json"
        elif (font := BOARD_FONT_PATH.fullmatch(self.path)) and (BOARD_FONTS / font.group(1)).is_file():
            body, kind = (BOARD_FONTS / font.group(1)).read_bytes(), "font/ttf"
        else:
            return self.send_error(404)
        self.send_response(200)
        for name, value in (("Content-Type", kind), ("Content-Length", str(len(body))), ("Cache-Control", "no-store")):
            self.send_header(name, value)
        self.end_headers()
        if with_body:
            self.wfile.write(body)

    def log_message(self, *args):
        pass  # a line per 3 s refresh would grow the log for ever; errors still reach it (handle_error)


def board_data_now():
    """board_data from a fresh connection, the token index brought up to date at most every TOKEN_REFRESH_SECONDS."""
    with _board_tokens["lock"]:
        if time.time() - _board_tokens["at"] >= TOKEN_REFRESH_SECONDS:
            token_index(refresh=True)
            _board_tokens["at"] = time.time()
    with contextlib.closing(db()) as conn:
        return board_data(conn)


def board_server(port):
    return ThreadingHTTPServer((BOARD_HOST, port), BoardHandler)


def board_port():
    return hwlib.settings().get("board_port", BOARD_PORT)


def board_code():
    """A fingerprint of the code a board server runs, so `start` replaces one started before an update."""
    parts = sorted((Path(__file__).resolve().parent / "lib" / "hw").glob("*.py"))  # `__file__` is bin/hw, which runs them
    return hashlib.sha256(b"".join(path.read_bytes() for path in (Path(__file__), Path(hwlib.__file__), *parts))).hexdigest()


def board_alive():
    """pid of this profile's running board server, -1 while it is starting, or None. Decided by the flock it holds."""
    BOARD_LOCK_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(BOARD_LOCK_PATH, "a") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return read_json(BOARD_PID_PATH, {}).get("pid") or -1
    return None


def serve_board():
    """`board serve`: become the profile's one board server and serve until stopped (`start` runs it)."""
    global _board_lock
    BOARD_LOCK_PATH.parent.mkdir(parents=True, exist_ok=True)
    _board_lock = open(BOARD_LOCK_PATH, "a")
    for attempt in range(5):  # a `board_alive` poll holds the lock for a moment: wait about a second
        try:
            fcntl.flock(_board_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            break
        except BlockingIOError:
            if attempt == 4:
                die(f"a board already runs for this profile: pid {read_json(BOARD_PID_PATH, {}).get('pid')}")
            time.sleep(0.25)
    port = board_port()
    server = board_server(port)
    write_state(
        BOARD_PID_PATH, {"pid": os.getpid(), "port": port, "home": str(HW_HOME), "code": board_code(), "started": now()}
    )  # whole: `board_alive` never reads it half written
    atexit.register(lambda: BOARD_PID_PATH.unlink(missing_ok=True))
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))  # so the pid file goes too
    server.serve_forever()


def board_line():
    """`start`'s board line: its link, after starting the profile's board server when none runs, or why it did not
    start. A server from another checkout, on another port or running older code is replaced. It never fails the start (Q1108)."""
    port = board_port()
    if type(port) is not int or not 0 < port < 65536:
        return f"board: not started: board_port in config/settings.json is not a port number: {port!r}"
    link = f"board: http://{BOARD_HOST}:{port}/"
    running = read_json(BOARD_PID_PATH, {}) if board_alive() else None
    if running and (running.get("port"), running.get("home"), running.get("code")) == (port, str(HW_HOME), board_code()):
        return link
    if running:
        stop_board(running["pid"])
    if port_taken(port):
        return f"board: not started: port {port} is taken by another program (choose another with board_port in config/settings.json)"
    proc = None
    with open(BOARD_LOG_PATH, "a") as log:
        proc = subprocess.Popen(
            [sys.executable, str(HW_HOME / "bin" / "hw"), "board", "serve"],
            stdout=log,
            stderr=subprocess.STDOUT,
            start_new_session=True,
            env=os.environ | {"HW_PROFILE_DIR": str(PROFILE_DIR)},
        )
    # a slow machine (the CI runner) can need more than the old 5 s for the board server to write its pid file
    for _ in range(120):
        time.sleep(0.25)
        if (board_alive() or 0) > 0:
            return link
        # the board process exited shortly after launch (bad port, import error, bind failure):
        # it will never become alive, so report failure at once instead of waiting the full 30 s.
        if proc.poll() is not None:
            return f"board: did not start: read {BOARD_LOG_PATH}"
    return f"board: did not start: read {BOARD_LOG_PATH}"


def stop_board(pid):
    with contextlib.suppress(ProcessLookupError):
        os.kill(pid, signal.SIGTERM)
    for _ in range(20):
        if not board_alive():
            return
        time.sleep(0.25)


def port_taken(port):
    """Whether another program listens on the board's address and port: it accepts a connection (also when it listens on
    every address, which macOS lets a bind to 127.0.0.1 sit beside), or the server's own bind fails."""
    with contextlib.suppress(OSError), socket.create_connection((BOARD_HOST, port), timeout=0.5):
        return True
    with socket.socket() as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.bind((BOARD_HOST, port))
        except OSError:
            return True
    return False


def cmd_board(args):
    """board serve — the board's server process, which `start` runs."""
    if args != ["serve"]:
        die("usage: hw board serve (`start` runs it and prints the board's link)")
    serve_board()


def coordinator_record_path():
    return PROFILE_DIR / ".cache" / "coordinator.json"


def server_alive(record):
    """Whether the server a coordinator record names is still running."""
    try:
        os.kill(record["server_pid"], 0)
    except (OSError, KeyError, TypeError):
        return False
    return True


def coordinator_kit():
    """What the coordinator's session starts with (its adapter's `coordinator_kit`), under the profile's .cache, or in a
    temporary folder while there is no profile yet (onboarding copies the template to `profile/`, which must not exist
    before), and the path of the record `start` checks."""
    adapter = served_adapter()
    has_profile = (PROFILE_DIR / "profile.md").exists()
    home = coordinator_record_path().parent if has_profile else Path(tempfile.mkdtemp(prefix="hw-coordinator-"))
    choice = step_choice(adapter.KEY, COORDINATOR)
    if not choice.get("model"):
        die(adapter.NO_MODEL)
    allowed = read_json(HW_HOME / ".claude" / "settings.json", {}).get("permissions", {}).get("allow", [])  # one list for every agent
    instructions = [manual_file()] + start_reading()
    kit = adapter.coordinator_kit(home, choice, hw_home=HW_HOME, profile=PROFILE_DIR, allowed=allowed, instructions=instructions)
    return kit | {"record": home / "coordinator.json", "temporary": None if has_profile else home}


def open_coordinator(kit):
    """The coordinator's server and session with its guard proven (its adapter's `open_coordinator`). The record is
    written only for a session whose guard is proven."""
    adapter = served_adapter()
    process, session, problem = adapter.open_coordinator(kit, HW_HOME, {COORDINATOR_ENV: str(kit["record"])})
    if not problem:
        kit["record"].touch(mode=0o600)  # it holds the server's password: the watcher wakes the coordinator through it
        kit["record"].write_text(
            json.dumps(
                {
                    "runtime": adapter.KEY,
                    "session": session,
                    "server": {key: kit["server"][key] for key in ("url", "password")},
                    "server_pid": process.pid,
                    "model": kit["model"],
                    "variant": kit["variant"],
                    "guard": "live",
                    "started_at": now(),
                },
                indent=2,
            )
            + "\n"
        )
        if not kit["temporary"]:  # without a profile nothing is made under profile/
            (mark := served_mark(session)).parent.mkdir(parents=True, exist_ok=True)
            mark.touch()
    return process, session, problem


def coordinator_record():
    """What `coordinator` recorded for the session running this command: None unless that session's guard was
    proven and its server is still up."""
    path = os.environ.get(COORDINATOR_ENV)
    record = read_json(Path(path), None) if path else None
    if not record or record.get("guard") != "live" or record.get("session") != os.environ.get(hwagents.AGENTS[record["runtime"]].SESSION_ENV):
        return None
    return record if server_alive(record) else None


GREETING = "Hello"  # the first message `open` sends: the coordinator answers it, and asks a new user for a name


def cmd_open(args):
    """open — Herdwright's coordinator in herdr, with a first message (what `bin/hw-setup --start` ends with): from a plain
    terminal, start herdr's server if none runs, type the coordinator into a new workspace for Herdwright's folder and
    attach herdr; from inside a herdr pane, run it in this pane. With one already open there, none is started."""
    if args:
        die("usage: hw open")
    if os.environ.get("HW_SESSION"):
        die(f"this is worker session {os.environ['HW_SESSION']}, not Herdwright: `open` is for the user's own terminal.")
    runtime = install_runtime()
    if not (program := shutil.which(runtime)):
        die(f"`{runtime}` is not installed or not on PATH: run bin/hw-setup")
    command = [str(HW_HOME / "bin" / "hw"), "coordinator", "--greet"] if served_adapter() else [program, GREETING]
    inside = os.environ.get("HERDR_PANE_ID")
    if not inside:
        log = PROFILE_DIR / ".cache" / "herdr-server.log"
        log.parent.mkdir(parents=True, exist_ok=True)
        try:
            hwrunner.start_server(log)
        except (OSError, hwrunner.ServerDidNotStart) as e:
            die(f"herdr's server did not start: {e}")
    home = os.path.realpath(HW_HOME)
    if any(p.get("agent") and os.path.realpath(p.get("cwd") or "") == home for p in herdr_json(["pane", "list"])["result"]["panes"]):
        print("Herdwright is already open in herdr.", flush=True)
    elif inside:
        os.chdir(HW_HOME)
        os.execv(command[0], command)
    else:
        pane = herdr_json(["workspace", "create", "--cwd", str(HW_HOME), "--label", "herdwright"])["result"]["root_pane"]["pane_id"]
        if (r := hwrunner.run_in_pane(pane, shlex.join(command))).returncode:
            die(f"could not start the coordinator in herdr:\n{r.stderr or r.stdout}")
    if not inside:
        hwrunner.attach()


def cmd_coordinator(args):
    """coordinator [--greet] — open Herdwright's own session on OpenCode (the Claude Code equivalent is `claude` in Herdwright's home): writes
    the session's config, starts its server, proves the guard with a canary and opens the TUI on the session. A
    session whose guard is not proven is not opened. The server stops when the TUI is closed. --greet (`open`) sends
    the session a first message before the TUI shows it."""
    if args not in ([], ["--greet"]):
        die("usage: hw coordinator")
    if os.environ.get("HW_SESSION"):
        die(f"this is worker session {os.environ['HW_SESSION']}, not Herdwright: `coordinator` is for the user's own terminal.")
    if not (adapter := served_adapter()):
        mine, other = hwagents.AGENTS[install_runtime()], next(a for a in hwagents.AGENTS.values() if a.coordinator_kit)
        die(
            f"this install runs on {mine.TITLE}: start `{mine.KEY}` in {HW_HOME}. (To run on {other.TITLE} instead, set "
            f"\"runtime\": \"{other.KEY}\" in {PROFILE_DIR / 'config' / 'settings.json'}.)"
        )
    if not shutil.which(adapter.KEY):
        die(f"`{adapter.KEY}` is not installed or not on PATH")
    if note := old_profile_variable_note():
        die(note)
    choose_coordinator_model()  # before anything is renamed or started
    if holder := old_coordinator():
        die(old_coordinator_note(holder))
    for note in migrate_old_names():  # before the config folder is written: a stale plugin there would refuse every call
        print(note)
    open_already = read_json(coordinator_record_path(), None)
    if isinstance(open_already, dict) and server_alive(open_already):  # a second one would take over its record, then delete it
        die(
            f"a coordinator is already open (session {open_already.get('session')}, server pid {open_already['server_pid']}, "
            f"started {open_already.get('started_at')}): close it first. If it is gone, delete {coordinator_record_path()}."
        )
    kit = coordinator_kit()
    for sig in (signal.SIGHUP, signal.SIGTERM):  # a closed terminal must not leave the server behind
        signal.signal(sig, lambda number, frame: sys.exit(128 + number))
    print(f"starting the coordinator on {kit['model']} ({kit['variant'] or 'its default variant'}) and proving its guard: one model turn …", flush=True)
    process, session, problem = open_coordinator(kit)
    try:
        if problem:
            die(f"the coordinator was not opened: {problem}")
        if args:
            adapter.prompt_coordinator(kit["server"], session, GREETING)
        code = adapter.attach_coordinator(kit, session, HW_HOME)
    finally:
        process.terminate()
        try:
            process.wait(10)
        except subprocess.TimeoutExpired:
            process.kill()
        if (read_json(kit["record"], None) or {}).get("server_pid") == process.pid:  # this run's record only
            kit["record"].unlink(missing_ok=True)
        if kit["temporary"]:
            shutil.rmtree(kit["temporary"], ignore_errors=True)
    sys.exit(code)


def ask_user(question):
    """One line the user types in a terminal ("" for a bare Enter); None without a terminal. The question goes to
    stderr: stdout is the command's report."""
    if not sys.stdin.isatty():
        return None
    print(f"{question} ", end="", file=sys.stderr, flush=True)
    return sys.stdin.readline().strip()


def store_config(path, values):
    """Set `values` in one of the profile's config files and keep its other keys; a value of None removes its key.
    Before onboarding has made the profile the file starts as the template's: onboarding copies only the template
    files that are not there yet."""
    seed = {} if (PROFILE_DIR / "profile.md").exists() else read_json(PROFILE_TEMPLATE / "config" / path.name, {})
    merged = seed | read_json(path, {}) | values
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({key: value for key, value in merged.items() if value is not None}, indent=2) + "\n")


def choose_coordinator_model():
    """Ask for the model once, on an install that has none stored (the adapter's `choose_model` says why and stores it)."""
    adapter = served_adapter()
    if not model_choice(adapter.KEY).get("model"):
        adapter.choose_model(MODEL_CONFIG[adapter.KEY][0], ask=ask_user, problem=model_problem, store=store_config, die=die)


def cmd_runtime(args):
    """runtime [--choose [claude|opencode]] — print the runtime this install uses (`runtime` in the profile's
    config/settings.json). --choose (bin/hw-setup) settles and stores it: the one named, else the one already stored,
    else the only one installed. Only an installed one is ever stored or kept. With both installed the choice is the
    user's: asked in a terminal; without an answer, or with neither installed, nothing is stored and it exits 1."""
    if args[:1] != ["--choose"]:
        print(install_runtime())
        return
    path = PROFILE_DIR / "config" / "settings.json"
    stored = hwlib.settings().get("runtime")
    installed = [r for r in RUNTIMES if shutil.which(r)]
    if named := args[1:]:
        runtime, why = named[0], "as given"
    elif stored in installed or stored and stored not in RUNTIMES:  # a word that is no runtime is said below
        runtime, why = stored, "as stored"
    elif len(installed) == 1:
        runtime, why = installed[0], "the only one installed"
    elif not installed:
        print("MISSING  the runtime: Neither Claude Code nor OpenCode is installed: install one with a line above")
        sys.exit(1)
    else:
        found = "Claude Code and OpenCode are both installed, and an install uses one"
        if not (runtime := ask_user(f"{found}. Which one (claude or opencode)?")):
            print(f"MISSING  the runtime: {found}. Choose it: bin/hw-setup --runtime claude|opencode")
            sys.exit(1)
        why = "your answer"
    if runtime not in RUNTIMES:
        die(f"'{runtime}' is not a runtime: {' or '.join(RUNTIMES)}")
    if runtime not in installed:
        print(f"MISSING  the runtime: {runtime} is not installed")
        sys.exit(1)
    derived = why == "the only one installed" and not stored and not (PROFILE_DIR / "profile.md").exists()  # nothing to keep yet
    if runtime != stored and not derived:
        store_config(path, {"runtime": runtime})
    gone = f"; was {stored}, which is not installed" if stored and stored not in installed else ""
    print(f"runtime  {runtime} ({why}{gone}" + ("" if derived else f"; \"runtime\" in {path}") + ")")
