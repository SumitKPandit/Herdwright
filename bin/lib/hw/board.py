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


BOARD_SCREEN_PATH = re.compile(r"/screen/S([0-9]+)")
BOARD_PLAN_PATH = re.compile(r"/plan/T([0-9]+)")
BOARD_CHAT_PATH = re.compile(r"/chat/T([0-9]+)\.json")


class BoardHandler(BaseHTTPRequestHandler):
    """The board's reads: the page and its data, read from the database on every request, and for the desktop app the
    running workers and one worker's screen (T417), and the team chat (T501). Nothing else."""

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
        elif self.path == "/workers.json":
            body, kind = json.dumps(running_workers()).encode(), "application/json"
        elif self.path == "/chat.json":
            body, kind = json.dumps(read_chat(hwchat.channel)).encode(), "application/json"
        elif (chat := BOARD_CHAT_PATH.fullmatch(self.path)) and (messages := read_chat(hwchat.thread, int(chat.group(1)))):
            body, kind = json.dumps(messages).encode(), "application/json"
        elif (screen := BOARD_SCREEN_PATH.fullmatch(self.path)) and (agent := running_agent(int(screen.group(1)))):
            body, kind = read_screen(agent).encode(), "text/plain; charset=utf-8"
        elif (plan := BOARD_PLAN_PATH.fullmatch(self.path)) and (text := plan_to_approve(int(plan.group(1)))) is not None:
            body, kind = text.encode(), "text/markdown; charset=utf-8"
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


def read_chat(read, *args):
    """What the team chat holds (hwchat.channel or hwchat.thread), from a fresh connection: the desktop app's Team chat page."""
    with contextlib.closing(db()) as conn:
        return hwchat.with_faces(read(conn, *args))


def running_workers():
    """The worker sessions that run or wait on the user, oldest first: the desktop app's Workers pane. In team mode each
    row also names its teammate and colour (null for a session with none), for the sidebar's Teammates rows (T501)."""
    with contextlib.closing(db()) as conn:
        rows = conn.execute(
            "SELECT s.id, s.task_id, t.title, s.hat, s.status, s.teammate FROM sessions s JOIN tasks t ON t.id=s.task_id "
            "WHERE s.status IN ('running','waiting_user') ORDER BY s.id"
        ).fetchall()
    team = {m.slug: m for m in hwteam.read_team(PROFILE_DIR)} if hwlib.team_mode_on() else None
    return [
        {"session": f"S{r['id']}", "task": f"T{r['task_id']}", "title": r["title"], "hat": r["hat"], "state": r["status"]}
        | ({} if team is None else teammate_shown(team, r["teammate"]))
        for r in rows
    ]


def teammate_shown(team, slug):
    """The `teammate`, `colour`, `face` and `face_file` of a /workers.json row: the name and colour of the teammate's file and
    her face (T505), the slug alone when the file cannot be read, nothing for a session with no teammate."""
    mate = team.get(slug)
    return {"teammate": mate.name if mate else slug, "colour": (mate.colour or None) if mate else None} | hwface.faces_of(PROFILE_DIR, mate)


def plan_to_approve(task):
    """The text of the task's plan that waits on the user's approval, or None: the desktop app's plan card shows it
    before Approve (T422 design F4). The file is the one the plan session recorded, never a path from the request."""
    with contextlib.closing(db()) as conn:
        if not plan_awaits_approval(conn, task):
            return None
        path = Path(hwlib.written_plans(conn, task)[0]["plan"])
    try:
        return path.read_text()
    except OSError:
        return None


def running_agent(session):
    """The herdr agent of a worker session that runs or waits on the user, or None."""
    with contextlib.closing(db()) as conn:
        row = conn.execute("SELECT agent FROM sessions WHERE id=? AND status IN ('running','waiting_user')", (session,)).fetchone()
    return row and row["agent"]


def board_server(port):
    return ThreadingHTTPServer((BOARD_HOST, port), BoardHandler)


def board_port():
    return hwlib.settings().get("board_port", BOARD_PORT)


def board_code():
    """A fingerprint of the code a board server runs, so `start` replaces one started before an update."""
    return hashlib.sha256(Path(__file__).read_bytes() + Path(hwlib.__file__).read_bytes()).hexdigest()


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
    with open(BOARD_LOG_PATH, "a") as log:
        subprocess.Popen(
            [sys.executable, str(HW_HOME / "bin" / "hw"), "board", "serve"],
            stdout=log,
            stderr=subprocess.STDOUT,
            start_new_session=True,
            env=os.environ | {"HW_PROFILE_DIR": str(PROFILE_DIR)},
        )
    for _ in range(20):
        time.sleep(0.25)
        if (board_alive() or 0) > 0:
            return link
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


def coordinator_permissions():
    """OpenCode permission rules that let the coordinator's routine commands run without a prompt: the Bash entries of
    the allow list Claude Code uses (.claude/settings.json), so both runtimes share one list, plus the canary, which
    must reach the guard instead of waiting for an answer nobody can give. Everything else keeps OpenCode's default."""
    allowed = read_json(HW_HOME / ".claude" / "settings.json", {}).get("permissions", {}).get("allow", [])
    commands = [m.group(1) for a in allowed if (m := re.fullmatch(r"Bash\((.+):\*\)", a))]
    commands += [str(HW_HOME / c) for c in commands if c.startswith("bin/")] + [hwdeny.PRETOOL_CANARY]
    return [{"action": "shell", "resource": f"{c} *", "effect": "allow"} for c in commands]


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
    """What the coordinator's OpenCode session starts with: a config directory of its own (OPENCODE_CONFIG_DIR) holding
    the model and variant from the profile's config/opencode.json, the permission rules, the manual and the files every
    Herdwright session reads (loaded as instructions, next to this repo's AGENTS.md) and the guard plugin; a private
    server; and the path of the record `start` checks. Under the profile's .cache, or in a temporary folder while there is no profile yet
    (onboarding copies the template to `profile/`, which must not exist before)."""
    has_profile = (PROFILE_DIR / "profile.md").exists()
    home = coordinator_record_path().parent if has_profile else Path(tempfile.mkdtemp(prefix="hw-coordinator-"))
    config_dir = hwdeny.coordinator_plugin(home / "coordinator-opencode", HW_HOME, {"HW_PROFILE_DIR": str(PROFILE_DIR)})
    opencode = step_choice("opencode", COORDINATOR)
    model, variant = opencode.get("model"), opencode.get("variant")
    if not model:
        die(NO_OPENCODE_MODEL)
    # the root model keeps no variant: the agent's model carries it
    chosen = {"model": model} | ({"agents": {"build": {"model": f"{model}#{variant}"}}} if variant else {})
    (config_dir / "opencode.json").write_text(
        json.dumps(
            {
                "$schema": "https://opencode.ai/config.json",
                **chosen,
                "permissions": coordinator_permissions(),
                "instructions": [str(p) for p in [manual_file()] + start_reading()],
            },
            indent=2,
        )
        + "\n"
    )
    return {
        "config_dir": config_dir,
        "record": home / "coordinator.json",
        "model": model,
        "variant": variant,
        "server": private_server(config_dir / "server.log"),
        "temporary": None if has_profile else home,
    }


def open_coordinator(kit):
    """Start the coordinator's server and session and prove its guard: the server with the kit's config directory, a
    session in Herdwright's home with the configured model and variant, then the canary, which bin/hw-pretool must deny.
    Returns (the server process, the session id or None, "" or why this session must not act as Herdwright). The record is
    written only for a session whose guard is proven."""
    server = kit["server"]
    env = os.environ | {"OPENCODE_CONFIG_DIR": str(kit["config_dir"]), "OPENCODE_PASSWORD": server["password"], COORDINATOR_ENV: str(kit["record"])}
    with open(server["log"], "w") as log:  # the log names a plugin that failed to load
        process = subprocess.Popen(
            ["opencode", "serve", "--print-logs", "--log-level", "warn", "--hostname", "127.0.0.1", "--port", server["url"].rsplit(":", 1)[1]],
            env=env,
            cwd=HW_HOME,
            stdout=log,
            stderr=subprocess.STDOUT,
        )
    session = None
    try:
        session, problem = opencode_session(server, HW_HOME, "hw", kit["model"], kit["variant"])
        problem = problem or opencode_canary(server, session, hwdeny.PRETOOL_CANARY, "coordinator guard (bin/hw-pretool)")
    except (OSError, ValueError, KeyError, TypeError) as e:
        problem = f"its OpenCode server at {server['url']} failed ({type(e).__name__}: {e}); its log: {server['log']}"
    except BaseException:  # a closed terminal or Ctrl-C during the canary turn must not leave the server behind
        process.terminate()
        raise
    if not problem:
        kit["record"].touch(mode=0o600)  # it holds the server's password: the watcher wakes the coordinator through it
        kit["record"].write_text(
            json.dumps(
                {
                    "runtime": "opencode",
                    "session": session,
                    "server": {key: server[key] for key in ("url", "password")},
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
    return process, session, problem


def coordinator_record():
    """What `coordinator` recorded for the OpenCode session running this command: None unless that session's guard was
    proven and its server is still up."""
    path = os.environ.get(COORDINATOR_ENV)
    record = read_json(Path(path), None) if path else None
    if not record or record.get("guard") != "live" or record.get("session") != os.environ.get("OPENCODE_SESSION_ID"):
        return None
    return record if server_alive(record) else None


def cmd_coordinator(args):
    """coordinator — open Herdwright's own session on OpenCode (the Claude Code equivalent is `claude` in Herdwright's home): writes
    the session's config, starts its server, proves the guard with a canary and opens the TUI on the session. A
    session whose guard is not proven is not opened. The server stops when the TUI is closed.
    coordinator --serve — the same, for the desktop app: no TUI; prints one JSON line {url, password, session} and keeps
    the server until its stdin closes."""
    serve = args == ["--serve"]
    if args and not serve:
        die("usage: hw coordinator [--serve]")
    if os.environ.get("HW_SESSION"):
        die(f"this is worker session {os.environ['HW_SESSION']}, not Herdwright: `coordinator` is for the user's own terminal.")
    if install_runtime() != "opencode":
        die(
            f"this install runs on Claude Code: start `claude` in {HW_HOME}. (To run on OpenCode instead, set "
            f"\"runtime\": \"opencode\" in {PROFILE_DIR / 'config' / 'settings.json'}.)"
        )
    if not shutil.which("opencode"):
        die("`opencode` is not installed or not on PATH")
    if note := old_profile_variable_note():
        die(note)
    choose_opencode_model()  # before anything is renamed or started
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
    print(
        f"starting the coordinator on {kit['model']} ({kit['variant'] or 'its default variant'}) and proving its guard: one model turn …",
        file=sys.stderr if serve else sys.stdout,
        flush=True,
    )
    process, session, problem = open_coordinator(kit)
    try:
        if problem:
            die(f"the coordinator was not opened: {problem}")
        if serve:  # the desktop app talks to the session through the server until it closes our stdin
            print(json.dumps({"url": kit["server"]["url"], "password": kit["server"]["password"], "session": session}), flush=True)
            sys.stdin.read()
            code = 0
        else:
            tui = os.environ | {"OPENCODE_CONFIG_DIR": str(kit["config_dir"]), "OPENCODE_PASSWORD": kit["server"]["password"]}
            code = subprocess.call(["opencode", "--server", kit["server"]["url"], "--session", session], env=tui, cwd=HW_HOME)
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


def opencode_last_model():
    """(model, variant) the user last ran in OpenCode's own TUI, from its state file, or (None, None). Only ever
    offered as an answer: OpenCode documents no such file, and its server does not use it."""
    state = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state") / "opencode" / "model.json"
    try:
        data = json.loads(state.read_text())
        last = data["recent"][0]
        model = f"{last['providerID']}/{last['modelID']}"
        variant = (data.get("variant") or {}).get(model)
    except (OSError, ValueError, LookupError, TypeError):
        return None, None
    return (model, variant if isinstance(variant, str) else None) if OPENCODE_MODEL.fullmatch(model) else (None, None)


def choose_opencode_model():
    """On OpenCode a model must be chosen once: a session created through a server with no model runs whatever the
    server picks, which is not the model the user's TUI shows (observed on v2.2.7). So `coordinator`, which the user
    runs in a terminal, asks when none is stored, offers the TUI's last model and variant as the answer Enter accepts,
    and stores the answer. After that it is changed like everything else: `bin/hw configure`."""
    if model_choice("opencode").get("model"):
        return
    last_model, last_variant = opencode_last_model()
    answer = ask_user(
        "Which model should Herdwright and its workers run on (provider/model, as `opencode models` lists them)?" + (f" [{last_model}]" if last_model else "")
    )
    model = answer or (last_model if answer is not None else None)
    if not model and answer == "":
        die(
            "a model is needed: OpenCode's server has no default that is yours. `opencode models` lists them; "
            "run `bin/hw coordinator` again and type one (provider/model)."
        )
    if not model:
        die(
            f"no model is set for OpenCode in {OPENCODE_CONFIG_PATH}, and OpenCode's server has no default that is yours. "
            "Run `bin/hw coordinator` in a terminal and answer its question, or `bin/hw configure --model <provider/model>`."
        )
    if problem := model_problem("opencode", "model", model):
        die(problem)
    offered = last_variant if model == last_model else None
    variant = (
        ask_user("Which variant of it (the model's own name for how hard it thinks; nothing: its default)?" + (f" [{offered}]" if offered else "")) or offered
    )
    store_config(OPENCODE_CONFIG_PATH, {"model": model} | ({"variant": variant} if variant else {}))
    print(
        f"stored: model {model}, variant {variant or 'the model default'} in {OPENCODE_CONFIG_PATH}. To change it later, tell Herdwright which model you want."
    )


def cmd_runtime(args):
    """runtime [--choose [claude|opencode]] — print the runtime this install uses (`runtime` in the profile's
    config/settings.json). --choose (bin/hw-setup) settles and stores it: the one named, else the one already stored,
    else the only one installed. With both or neither installed the choice is the user's: asked in a terminal, and
    without an answer nothing is stored and the command exits 1."""
    if args[:1] != ["--choose"]:
        print(install_runtime())
        return
    path = PROFILE_DIR / "config" / "settings.json"
    stored = hwlib.settings().get("runtime")
    runtime, why = (args[1], "as given") if args[1:] else (stored, "as stored") if stored else (None, None)
    if not runtime:
        installed = [r for r in RUNTIMES if shutil.which(r)]
        found = ("Claude Code and OpenCode are both installed" if installed else "Neither Claude Code nor OpenCode is installed") + ", and an install uses one"
        if len(installed) == 1:
            runtime, why = installed[0], "the only one installed"
        elif not (runtime := ask_user(f"{found}. Which one (claude or opencode)?")):
            print(f"MISSING  the runtime: {found}. Choose it: bin/hw-setup --runtime claude|opencode")
            sys.exit(1)
        else:
            why = "your answer"
    if runtime not in RUNTIMES:
        die(f"'{runtime}' is not a runtime: {' or '.join(RUNTIMES)}")
    derived = why == "the only one installed" and not (PROFILE_DIR / "profile.md").exists()  # nothing to keep before a profile
    if runtime != stored and not derived:
        store_config(path, {"runtime": runtime})
    print(f"runtime  {runtime} ({why}" + ("" if derived else f"; \"runtime\" in {path}") + ")")
