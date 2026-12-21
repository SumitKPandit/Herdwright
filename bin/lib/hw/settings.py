# bin/hw part: settings. It runs inside bin/hw's own namespace (see PARTS there), not as a module of its own.
# ---------------------------------------------------------------- Claude settings


def runtime_config(runtime):
    """The profile's config file for `runtime`: config/claude.json {"model", "effort" (also the ceiling of
    effort_by_kind), "effort_by_kind", "max_running"} or config/opencode.json {"model", "variant", "max_running"}."""
    return read_json(MODEL_CONFIG[runtime][0], {})


def read_json(path, default):
    try:
        return json.loads(path.read_text())
    except FileNotFoundError:
        return default
    except json.JSONDecodeError as e:
        die(f"invalid JSON in {path}: {e}")


def read_state(path, default):
    """A state file the watcher keeps in .cache, and the line that tells Herdwright when it was cut short (a kill or a
    full disk mid-write; else None): such a file is moved aside to <name>.corrupt and `default` used, so the watcher,
    `start`, `ack` and the hooks run on instead of dying on it every time."""
    try:
        return json.loads(path.read_text()), None
    except FileNotFoundError:
        return default, None
    except ValueError as e:
        aside = path.with_name(path.name + ".corrupt")
        os.replace(path, aside)
        return default, f"STATE FILE CUT: {path.name} could not be read ({e}); moved aside to {aside} and started afresh"


def write_state(path, data):
    """Write a state file whole or not at all (renamed into place), so read_state never sees it half written."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data))
    os.replace(tmp, path)


def install_runtime():
    """The one runtime this install runs on, Herdwright and its workers alike: `runtime` in the profile's config/settings.json
    (bin/hw-setup writes it from what is installed). Not set: OpenCode when it is the only one installed, else
    Claude Code."""
    configured = hwlib.settings().get("runtime")
    if configured and configured not in RUNTIMES:
        die(f"\"runtime\": \"{configured}\" in {PROFILE_DIR / 'config' / 'settings.json'} is not one of {', '.join(RUNTIMES)}")
    return configured or ("opencode" if shutil.which("opencode") and not shutil.which("claude") else "claude")


def model_problem(runtime, key, value):
    """Why `value` cannot be a runtime's model, effort or variant, or None."""
    if not isinstance(value, str) or not value or re.search(r"\s", value):
        return f"the {key} is a word, not {value!r}"
    if runtime == "claude" and key == "effort" and value not in EFFORTS:
        return f"'{value}' is not an effort of Claude Code: {', '.join(EFFORTS)}"
    if runtime == "opencode" and key == "model" and not OPENCODE_MODEL.fullmatch(value):
        return f"an OpenCode model is written provider/model, not '{value}'"
    return None


def model_choice(runtime):
    """{key: value} of the model and the effort (Claude Code) or variant (OpenCode) the user chose for `runtime`,
    holding only what is set. Nothing set, nothing passed."""
    path, keys = MODEL_CONFIG[runtime]
    chosen = {key: value for key in keys if (value := runtime_config(runtime).get(key))}
    for key, value in chosen.items():
        if problem := model_problem(runtime, key, value):
            die(f"{path}: {problem}. Set it with `bin/hw configure --{key} <{key}>`, or `--clear {key}`.")
    return chosen


def step_own_choice(runtime, step):
    """{key: value} of what the user set for this one step (`configure --step`), holding only what is set."""
    path, keys = MODEL_CONFIG[runtime]
    own = (runtime_config(runtime).get("steps") or {}).get(step) or {}
    chosen = {key: value for key in keys if (value := own.get(key))}
    for key, value in chosen.items():
        if problem := model_problem(runtime, key, value):
            die(f"{path}, step {step}: {problem}. Set it with `bin/hw configure --step {step} --{key} <{key}>`, or `--clear {key}`.")
    return chosen


def level_own_read(runtime, level):
    """({key: value} of what the user set for this seniority level (`configure --level`), holding only what is set, and the
    problems in it: one {"level", "key", "value", "problem"} for each value the runtime refuses, e.g. after a runtime switch)."""
    keys = MODEL_CONFIG[runtime][1]
    own = (runtime_config(runtime).get("levels") or {}).get(level) or {}
    chosen = {key: value for key in keys if (value := own.get(key))}
    problems = [{"level": level, "key": key, "value": value, "problem": p} for key, value in chosen.items() if (p := model_problem(runtime, key, value))]
    return chosen, problems


def level_own_choice(runtime, level):
    """What the user set for this seniority level, ending the command on a value the runtime refuses: what a session start
    and the text reports rely on. The Settings page's JSON reads through `level_own_read` and `level_problems` instead,
    so a refused level can still be opened and corrected."""
    chosen, problems = level_own_read(runtime, level)
    if problems:
        key = problems[0]["key"]
        die(f"{MODEL_CONFIG[runtime][0]}, level {level}: {problems[0]['problem']}. Set it with `bin/hw configure --level {level} --{key} <{key}>`, or `--clear {key}`.")
    return chosen


def level_problems(runtime):
    """The problems of every level, for the Settings page's JSON (empty: no level holds a value the runtime refuses)."""
    return [problem for level in hwteam.SENIORITIES for problem in level_own_read(runtime, level)[1]]


def step_choice(runtime, step):
    """What a session of `step` runs on: the step's own choice, and for what it lacks the choice for every session."""
    return model_choice(runtime) | step_own_choice(runtime, step)


def pick_model(kind, step=None):
    """(model, effort) for a new Claude Code session, None for what is not set. What the user set for its step wins.
    Else claude.json's model, and its effort for this kind of work (effort_by_kind), never above claude.json's
    effort, which is the ceiling when it is set."""
    cfg = runtime_config("claude")
    chosen = model_choice("claude")
    own = step_own_choice("claude", step) if step else {}
    cap = chosen.get("effort")
    effort = (cfg.get("effort_by_kind") or {}).get(kind or "") or cap
    if effort in EFFORTS and cap and EFFORTS.index(effort) > EFFORTS.index(cap):
        effort = cap
    return own.get("model") or chosen.get("model"), own.get("effort") or effort


def running_count(conn, runtime):
    """How many of Herdwright's own sessions of `runtime` are working: the coordinator (it runs on the install's runtime)
    and its workers that the DB holds as running. A worker waiting on the user does nothing, so it holds no slot (T456),
    unless it asked and carried on: then it counts while herdr shows its pane working. The user's own sessions in herdr
    are not counted. When herdr can be listed, a worker counts only while an agent of that runtime is live in its pane."""
    rows = conn.execute("SELECT pane_id, status FROM sessions WHERE external=0 AND status IN ('running','waiting_user')").fetchall()
    live = live_agents()
    if not live:
        return sum(r["status"] == "running" for r in rows) + (runtime == install_runtime())
    agents = [(live.get(r["pane_id"]) or {}, r["status"]) for r in rows]
    workers = sum(1 for a, status in agents if a.get("agent") == runtime and (status == "running" or a.get("agent_status") == "working"))
    return workers + (runtime == install_runtime())


def slot_free(conn, runtime=None):
    """Whether one more of Herdwright's sessions may work now, by max_running (require_capacity's rule)."""
    runtime = runtime or install_runtime()
    cap = runtime_config(runtime).get("max_running")
    return cap is None or running_count(conn, runtime) < cap


def branch_start(repo_path, base, start=None, branch="the branch"):
    """Where a new task branch starts: `start` (from=) when given, else in a repo with an `origin` remote the newer of
    `origin/<base>` and the local `<base>` (the local one when origin's is its ancestor: nothing is lost, T477 D5; when
    they have diverged origin's, and one line says so), and the local `<base>` branch in a repo without one (a
    local-only repo needs no remote). With an origin, its `<base>` is fetched first either way, so a start such as
    `origin/<base>~1` is fresh too; with from= a failed fetch is no error (a local base the origin lacks: from= names
    where to start)."""
    if run(["git", "-C", str(repo_path), "remote", "get-url", "origin"], check=False).returncode == 0:
        run(["git", "-C", str(repo_path), "fetch", "origin", base], check=start is None)
        if start:
            return start
        remote = f"origin/{base}"
        if not has_ref(repo_path, f"refs/heads/{base}") or is_ancestor(repo_path, base, remote):
            return remote
        if is_ancestor(repo_path, remote, base):
            return base
        print(f"local {base} and {remote} have diverged: {branch} starts from {remote}")
        return remote
    if start:
        return start
    if not has_ref(repo_path, f"refs/heads/{base}"):
        die(
            f"{repo_path} has no `origin` remote and no local branch '{base}' to start from: give an existing branch as "
            f"base=, or name the start with from=<ref>; no worker started"
        )
    return base


def has_ref(repo_path, ref):
    return run(["git", "-C", str(repo_path), "rev-parse", "--verify", "--quiet", ref], check=False).returncode == 0


def is_ancestor(repo_path, older, newer):
    return run(["git", "-C", str(repo_path), "merge-base", "--is-ancestor", older, newer], check=False).returncode == 0


def require_capacity(conn, tid, runtime, hat, args=None):
    """At most max_running sessions (the runtime's config file), counting Herdwright's own (see running_count). Beyond
    it the task stays queued (exit 75), recorded as a `queued` event with the spawn's `args`, which the conductor
    starts by itself when a slot frees (hwconductor.start_waiting). Not set: no limit."""
    cap = runtime_config(runtime).get("max_running")
    n = running_count(conn, runtime)
    if cap is not None and n >= cap:
        print(
            f"hw: queued: {n} of Herdwright's {RUNTIME_NAMES[runtime]} sessions are open (the coordinator and its workers; your own are not counted; max_running {cap} in "
            f"{MODEL_CONFIG[runtime][0].name}). T{tid} stays queued{'; the watcher starts it when it closes a finished session' if args else '; spawn it again when one finishes'} (`bin/hw session list`).",
            file=sys.stderr,
        )
        log_event(conn, tid, "queued", hwconductor.queue_text(hat, args) if args else f"{hat} waits for a slot")
        conn.commit()
        sys.exit(75)


def projects():
    if not PROJECTS_PATH.exists():
        die(f"{PROJECTS_PATH} is missing; add the user's repos there (see profile.template/config/).")
    return json.loads(PROJECTS_PATH.read_text())


def project(repo):
    p = projects()["repos"].get(repo)
    if not p:
        die(f"unknown repo '{repo}'. Known: {', '.join(projects()['repos'])}")
    return p


def expand(path):
    return Path(os.path.expandvars(os.path.expanduser(path)))


SETUP_PENDING = (
    "SETUP PENDING: account checks were skipped at first run. Optional: back up your profile to a private "
    "remote of your own; nothing is pushed unless you say yes. Say \"set up my profile\" to run onboarding."
)


def cmd_setup_done(args):
    """setup-done — onboarding's last step: the account checks and the backup `first-run` postponed are done, so
    `start` stops reminding of them."""
    require_profile()
    store_config(PROFILE_DIR / "config" / "settings.json", {"setup_pending": None})
    print("setup done: start no longer reminds of it")


def cmd_repo(args):
    """repo add <name> path=<git repo> base=<branch> — record a repo a task names in config/projects.json; the first
    one, while no worktree folder is set, puts worktrees in a `.worktrees` folder beside it.
    repo worktrees --set <path> — where every repo's worktrees go.
    repo setup <name> <command>|none — the recipe spawn runs in each new worktree of the repo (`none`: it needs none)."""
    require_profile()
    known = read_json(PROJECTS_PATH, {}) or {}
    if args[:2] == ["worktrees", "--set"] and len(args) == 3:
        root = str(expand(args[2]).resolve())
        store_config(PROJECTS_PATH, {"worktree_root": root})
        return print(f"worktrees go in {root}")
    if args[:1] == ["setup"] and len(args) == 3:
        name, recipe = args[1], "" if args[2] == "none" else args[2]
        entry = project(name)  # dies naming the known repos
        store_config(PROJECTS_PATH, {"repos": known["repos"] | {name: entry | {"setup": recipe}}})
        return print(f"recorded the setup of {name}: {recipe}" if recipe else f"recorded that {name} needs no setup")
    if args[:1] != ["add"] or len(args) < 2 or set(kv := parse_kv(args[2:])) != {"path", "base"}:
        die("usage: hw repo add <name> path=<git repo> base=<branch>, or hw repo worktrees --set <path>, or hw repo setup <name> <command>|none")
    name, path, base = args[1], expand(kv["path"]).resolve(), kv["base"]
    if entry := known.get("repos", {}).get(name):
        die(f"repo '{name}' is already recorded: {entry['path']}, base {entry.get('dev_base')}")
    if not REPO_NAME.fullmatch(name):
        die(f"'{name}' is not a repo name: letters, digits, '.', '_' or '-', starting with a letter or digit")
    top = hwlib.git(path, "rev-parse", "--show-toplevel")
    if top.returncode:
        die(f"{path} is not a git repo")
    if Path(top.stdout.strip()).resolve() != path:  # a subfolder would put worktree_root inside the repo
        die(f"{path} is inside the repo {Path(top.stdout.strip()).resolve()}: give its top folder")
    if not any(hwlib.git(path, "rev-parse", "--verify", "-q", ref).returncode == 0 for ref in (f"refs/heads/{base}", f"refs/remotes/origin/{base}")):
        die(f"{path} has no branch '{base}'")
    values = {"repos": known.get("repos", {}) | {name: {"path": str(path), "dev_base": base}}}
    if not known.get("worktree_root"):
        values["worktree_root"] = str(path.parent / ".worktrees")
    store_config(PROJECTS_PATH, values)
    print(
        f"recorded repo {name}: {path}, base {base}"
        + (f"\nworktrees go in {values['worktree_root']} (change it: bin/hw repo worktrees --set <path>)" if "worktree_root" in values else "")
    )


def parse_kv(args):
    out = {}
    for a in args:
        if "=" not in a:
            die(f"expected key=value, got '{a}'")
        k, v = a.split("=", 1)
        out[k] = v
    return out


def log_event(conn, task_id, kind, text):
    conn.execute("INSERT INTO events(task_id, ts, kind, text) VALUES (?,?,?,?)", (task_id, now(), kind, text))


def touch_task(conn, task_id):
    conn.execute("UPDATE tasks SET updated_at=? WHERE id=?", (now(), task_id))


def get_task(conn, tid):
    t = conn.execute("SELECT * FROM tasks WHERE id=?", (tid,)).fetchone()
    if not t:
        die(f"no task {tid}")
    return t


def session_ref(arg):
    """`S61` -> `61`; an agent name or a bare id is returned unchanged."""
    return arg[1:] if arg[:1] == "S" and arg[1:].isdigit() else arg


def resolve_session(conn, ref):
    """Session by numeric id or agent name."""
    if str(ref).isdigit():
        s = conn.execute("SELECT * FROM sessions WHERE id=?", (int(ref),)).fetchone()
    else:
        s = conn.execute("SELECT * FROM sessions WHERE agent=? ORDER BY id DESC", (ref,)).fetchone()
    if not s:
        die(f"no session '{ref}'")
    return s
