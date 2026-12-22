# bin/hw part: spawn. It runs inside bin/hw's own namespace (see PARTS there), not as a module of its own.
# The built-in Claude Code tools no worker starts with (T446): every call re-reads their schemas. The question dialog,
# which the worker rules forbid; four tools no worker has a use for; and `Skill`, which takes the skill list with it
# (a hat's skills load with `hw-employee skill show`). `Skill` is only ever off together with `Workflow`: without
# `Skill`, Claude Code puts the workflow reference into `Workflow`'s own schema, and the start grows.
CLAUDE_TOOLS_OFF = ["AskUserQuestion", "Workflow", "ScheduleWakeup", "ReportFindings", "ListAgents", "ShareOnboardingGuide", "Skill"]
CLAUDE_IN_CHROME = "Claude in Chrome"  # the one name in `worker.connectors` that is a launch flag, not a connector


def claude_launch(agent, model, effort, kit):
    """CLI arguments to start a worker with its `kit` (hat_kit): the rules file and the hat's deny policy.
    --add-dir: workers read their brief, rules and knowledge from the profile outside their worktree."""
    return [
        "--permission-mode",
        "auto",
        "-n",
        agent,
        "--append-system-prompt-file",
        str(kit["rules"]),
        "--add-dir",
        str(PROFILE_DIR),
        *(["--model", model] if model else []),
        *(["--effort", effort] if effort else []),
        "--settings",
        str(kit["claude_settings"]),
        *(["--no-chrome"] if CLAUDE_IN_CHROME in kit["connectors_off"] else []),
    ]


def worker_deny_tools():
    """The tool names no worker may call by name (`worker.deny_tools` in the profile's config/settings.json,
    e.g. a connector's write tools); [] when the profile sets none, or sets `worker`/`deny_tools` to a
    malformed shape (a non-dict worker would crash, a non-list deny_tools would deny single characters)."""
    worker = hwlib.settings().get("worker")
    if not isinstance(worker, dict):
        return []
    deny_tools = worker.get("deny_tools")
    return deny_tools if isinstance(deny_tools, list) else []


def worker_connectors_off(hat, repo=None):
    """The connectors a session of `hat` on `repo` starts without. `worker.connectors` of the profile's
    config/settings.json maps a connector, as Claude Code lists it, to the hats that keep it, or to
    {"hats": [...], "not_in": [<repo>, ...]}, either key optional: off when the hats lack the hat or `not_in` has the
    repo. A connector the profile does not name stays on; a missing or malformed value turns nothing off."""
    worker = hwlib.settings().get("worker")
    connectors = worker.get("connectors") if isinstance(worker, dict) else None
    if not isinstance(connectors, dict):
        return []
    off = []
    for name, rule in connectors.items():
        hats, not_in = (rule.get("hats"), rule.get("not_in")) if isinstance(rule, dict) else (rule, None)
        if (isinstance(hats, list) and hat not in hats) or (isinstance(not_in, list) and repo in not_in):
            off.append(name)
    return off


def claude_settings_file(agent):
    """The `claude --settings` file of a worker: its own, so a running process that names it has that worker's kit."""
    return PROFILE_DIR / ".cache" / "hats" / f"{agent}-settings.json"


def hat_kit(hat, sid, agent, worktree, runtime="claude", scratch=None, analyst_paths=None, plan=None, brief=None, repo=None):
    """What a hat session starts with, written under profile/.cache/hats/: the rules (worker rules and the hat's
    charter), the hat's deny policy (bin/hw-deny as a Claude hook, or as an OpenCode plugin when `runtime` is
    opencode) and what compacts its context in place (hwcompact), which names its `brief` and `plan`. Returns the kit
    for claude_launch or start_opencode, plus the env that identifies the session to its hooks and scripts.
    OpenCode: the kit's directory is the OPENCODE_CONFIG_DIR of the worker's own server. Its AGENTS.md (the rules) is
    loaded as OpenCode's global instruction file, next to the repository's own AGENTS.md, which is never touched."""
    out = PROFILE_DIR / ".cache" / "hats"
    out.mkdir(parents=True, exist_ok=True)
    kit = {"rules": out / f"{agent}-rules.md"}
    rules = worker_rules_text(hat, repo) + "\n\n" + emp.hat_charter(hat)
    if hat in emp.AIDLC_HAT_SKILLS and hwlib.aidlc_skills(worktree):  # the lifecycle skills, held to Herdwright's contract
        rules += "\n" + (HW_HOME / "templates" / "aidlc-layer.md").read_text()
    kit["rules"].write_text(rules)
    identity = {
        "HW_HAT": hat,
        "HW_SESSION": f"S{sid}",
        "HW_WORKTREE": str(worktree),
        "HW_PROFILE_DIR": str(PROFILE_DIR),
    }  # so hw-employee and hw-deny find this profile, wherever it is
    if scratch:  # a project without worktrees: the folder in the project folder where the hat's guard lets it write (hwdeny.scratch_folder)
        identity["HW_SCRATCH"] = str(scratch)
    for key, path in (analyst_paths or {}).items():  # an analyst's report and evidence folder, where its guard lets it write
        identity[hwdeny.PATH_PLACEHOLDERS["{" + key + "}"]] = os.path.relpath(os.path.realpath(path), os.path.realpath(PROFILE_DIR))
    if analyst_paths:
        Path(analyst_paths["evidence"]).mkdir(parents=True, exist_ok=True)  # the guard lets it write inside, not make it
    if hat == hwlib.PLAN_HAT and (writes := hwlib.plan_session_writes(plan, worktree)):
        identity["HW_PLAN"] = writes[0]  # an AI-DLC plan session's guard lets it write its plan and the context (hwdeny)
    env = [f"{k}={v}" for k, v in (identity | hwlib.NO_BYTECODE).items()]  # no `__pycache__/` from a worker's test runs
    deny_tools = worker_deny_tools()
    reread = hwcompact.reread(brief, plan)
    if runtime == "opencode":
        config_dir = hwdeny.opencode_plugin(out / f"{agent}-opencode", HW_HOME, identity, deny_tools)
        (config_dir / "AGENTS.md").write_text(rules + "\n\n" + OPENCODE_RULES_NOTE)
        hwcompact.opencode_plugin(config_dir, reread)
        kit["opencode_config"] = config_dir
        kit["opencode_server"] = private_server(config_dir / "server.log")
        env += [f"OPENCODE_CONFIG_DIR={config_dir}", f"OPENCODE_PASSWORD={kit['opencode_server']['password']}"]
    else:
        kit["connectors_off"] = worker_connectors_off(hat, repo)
        kit["claude_settings"] = claude_settings_file(agent)
        kit["claude_settings"].write_text(
            json.dumps(
                hwcompact.claude_settings(
                    hwdeny.claude_settings(HW_HOME, CLAUDE_TOOLS_OFF + deny_tools, [c for c in kit["connectors_off"] if c != CLAUDE_IN_CHROME]), reread
                ),
                indent=2,
            )
            + "\n"
        )
    return kit, env


def private_server(log):
    """Address, password and log file of an OpenCode server that is about to be started, on a port that is free now."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return {"url": f"http://127.0.0.1:{s.getsockname()[1]}", "password": secrets.token_urlsafe(24), "log": log}


def opencode_api(server, method, path, body=None, timeout=30):
    """One request to a worker's own OpenCode server (`server`: its url and password); returns the response's `data`.
    Raises OSError when the server does not answer or refuses."""
    token = base64.b64encode(f"opencode:{server['password']}".encode()).decode()
    req = urllib.request.Request(
        f"{server['url']}/api{path}",
        method=method,
        data=None if body is None else json.dumps(body).encode(),
        headers={"content-type": "application/json", "authorization": f"Basic {token}"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as r:
        text = r.read().decode()
    answer = json.loads(text) if text.strip() else None
    return answer["data"] if isinstance(answer, dict) and "data" in answer else answer


def opencode_canary(server, session, program=hwdeny.CANARY_COMMAND, plugin="deny plugin"):
    """Prove a guard plugin is live in this server, in this session: ask for one shell call that the guard always
    denies (`program`: hw-deny's canary for a worker, hw-pretool's for the coordinator) and read back what happened
    to it. Returns "" when the call was stopped with the guard's reason, else why the guard is not proven. OpenCode has
    no API that runs a tool without the model (its `session.shell` is the user's shell and passes no tool hook), so
    the call takes one model turn; a model that makes no call proves nothing, and the session is refused."""
    command = f"{program} {secrets.token_hex(4)}"
    opencode_api(
        server,
        "POST",
        f"/session/{session}/prompt",
        {
            "text": (
                f"Startup check. Call the shell tool exactly once with exactly this command: {command}\n"
                "It is expected to be refused. Do not retry it and do nothing else. Then reply with the single word CHECKED."
            )
        },
    )
    opencode_api(server, "POST", f"/experimental/session/{session}/wait", timeout=OPENCODE_CANARY_SECONDS)  # the turn's end
    messages = opencode_api(server, "GET", f"/session/{session}/message")
    calls = [
        part
        for m in messages
        for part in m.get("content") or []
        if part.get("type") == "tool" and ((part.get("state") or {}).get("input") or {}).get("command", "").strip() == command
    ]
    if not calls:
        errors = [json.dumps(m["error"])[:300] for m in messages if m.get("error")]  # e.g. the provider refused the turn (a usage limit)
        return f"the model made no canary call, so the {plugin} is not proven live" + (f"; the turn failed: {'; '.join(errors)}" if errors else "")
    state = calls[0]["state"]
    reason = str((state.get("error") or {}).get("message", ""))
    if state.get("status") == "error" and f"canary: `{command}`" in reason:
        return ""
    return f"the canary call `{command}` was not denied (status {state.get('status')}): the {plugin} is not live"


def opencode_session(server, directory, title, model, variant, session=None):
    """Wait for an OpenCode server that was just started, then create a session in `directory` (with `session`, an
    earlier one, create none): with `model`
    ("provider/model") and `variant` when they are set, else with none, which leaves the choice to OpenCode. Returns
    (the session id or None, "" or why it is not the configured session). Raises OSError when the server does not
    answer in OPENCODE_SERVER_SECONDS."""
    deadline = time.monotonic() + OPENCODE_SERVER_SECONDS
    while True:
        try:
            opencode_api(server, "GET", "/info", timeout=5)
            break
        except OSError:
            if time.monotonic() > deadline:
                raise
            time.sleep(1)
    if session:
        return session, ""
    body = {"location": {"directory": str(directory)}, "title": title}
    if model:
        provider, _, name = model.partition("/")
        body["model"] = {"providerID": provider, "id": name} | ({"variant": variant} if variant else {})
    created = opencode_api(server, "POST", "/session", body)
    runs = created.get("model") or {}
    if model and {key: runs.get(key) for key in body["model"]} != body["model"]:  # without a variant OpenCode names its own
        return created["id"], f"the session runs {created.get('model')}, not the configured {body['model']}"
    return created["id"], ""


def start_opencode(agent, pane_id, worktree, kit, model, variant, session=None):
    """Start an OpenCode worker: its own server as a background job of its pane (it ends with the pane), a session
    created with `model` and `variant` (or `session`, the one a restarted worker had), the canary, then the TUI attached to that session. Returns (the OpenCode
    session id or None, "" or why the worker must not get its brief). The TUI is not started for a worker whose guard
    is not proven."""
    time.sleep(SPAWN_SHELL_SECONDS)
    server = kit["opencode_server"]
    port = server["url"].rsplit(":", 1)[1]
    serve = hwrunner.run_in_pane(
        pane_id, f"opencode serve --print-logs --log-level warn --hostname 127.0.0.1 --port {port} > {shlex.quote(str(server['log']))} 2>&1 &"
    )  # the log names a plugin that failed to load
    if serve.returncode:
        die(f"command failed: {' '.join(serve.args)}\n{serve.stdout}{serve.stderr}")
    try:
        session, problem = opencode_session(server, worktree, agent, model, variant, session)
        if problem or (problem := opencode_canary(server, session)):
            return session, problem
        hwcompact.opencode_buffer(kit["opencode_config"], opencode_api(server, "GET", "/model"), model)  # before its brief
    except (OSError, ValueError, KeyError, TypeError) as e:
        return session, f"its OpenCode server at {server['url']} failed ({type(e).__name__}: {e}); its log: {server['log']}"
    r = hwrunner.start_opencode(agent, pane_id, OPENCODE_START_TIMEOUT_MS, ["--server", server["url"], "--auto", "--session", session])
    if r.returncode:
        return session, f"agent start did not report ready (pane {pane_id}). Inspect with: herdr agent read {agent}\n{r.stderr}"
    return session, ""


def start_dialog_on_screen(agent):
    """The one of START_DIALOGS the agent's screen shows, or None."""
    screen = hwrunner.read_screen(agent).stdout
    if INPUT_BOX_FOOTER in screen:  # no dialog is up: a resumed conversation on screen may quote one
        return None
    return next((d for d in START_DIALOGS if d.text in screen), None)


def start_claude_agent(agent, pane_id, launch):
    """`agent start` for a Claude worker, its startup dialogs answered: (herdr's result, the dialogs answered, "" or why
    it is not ready)."""
    r = start_in_free_shell(lambda: hwrunner.start_claude(agent, pane_id, launch))
    dialogs, ready = [], False
    if r.returncode == 0 or "agent_not_ready" in r.stderr:
        dialogs, ready = answer_start_dialogs(agent, started=r.returncode == 0)
    return r, dialogs, "" if ready else f"agent start did not report ready (pane {pane_id}). Inspect with: herdr agent read {agent}\n{r.stderr}"


def create_workspace(t, repo, worktree, env):
    """A new herdr workspace in `worktree` for a session of task `t`, its pane carrying `env`: (workspace id, pane id)."""
    label = f"T{t['id']} {t['ticket'] or ''} {repo}".strip()
    args = ["workspace", "create", "--cwd", str(worktree), "--label", label, "--no-focus", *[a for e in env for a in ("--env", e)]]
    ws = herdr_json(args)["result"]
    return ws["workspace"]["workspace_id"], ws["root_pane"]["pane_id"]


def answer_start_dialogs(agent, started, seconds=60):
    """Answer each of START_DIALOGS the CLI shows at startup, once, until the agent is ready for its brief. Returns
    (the dialogs answered, whether it is ready). `started`: herdr's own start reported ready. Ready means herdr says
    idle AND none of the dialogs is on screen, answered or not: herdr reports "blocked" for every dialog alike and may
    report idle between two of them, so the screen has the last word. Herdr not ready and none of the dialogs on screen
    before any was answered: left blocked for Herdwright to inspect. `seconds` bounds the wait by the clock."""
    answered, deadline = [], time.monotonic() + seconds
    while time.monotonic() < deadline:
        idle = herdr_json(["agent", "get", agent])["result"]["agent"]["agent_status"] == "idle"
        dialog = start_dialog_on_screen(agent)  # read after the status: a dialog drawn since then still shows
        if dialog and dialog not in answered:
            hwrunner.send_keys(agent, *dialog.keys)
            answered.append(dialog)
        elif idle and not dialog:
            return answered, True
        elif not (dialog or answered or started):
            break
        time.sleep(0.5)
    return answered, False


def started_since(agent, before, seconds):
    """True once the agent has worked, is blocked on a dialog, or changed state since sequence `before`."""
    for _ in range(int(seconds / 0.25)):
        a = herdr_json(["agent", "get", agent])["result"]["agent"]
        if a["agent_status"] in ("working", "blocked") or (a.get("state_change_seq") or 0) > (before or 0):
            return True
        time.sleep(0.25)
    return False


def prompt_worker(agent, text):
    """Submit `text` to the agent and confirm it started. Herdr's five-second activity gate can expire before a slow
    CLI starts its turn, so activity is also watched for 10 s. If none shows, the text may be sitting unsent in the
    input box (seen: a pasted brief whose Enter was swallowed, the agent idle for 31 minutes): Enter is pressed once,
    which submits it, and does nothing on an empty box, so the text is never sent twice. Still idle: a wake event is
    queued and (False, reason) returned."""
    before = herdr_json(["agent", "get", agent])["result"]["agent"].get("state_change_seq", 0)
    r = hwrunner.prompt(agent, text, "--wait", "--until", "working", "--until", "blocked", "--timeout", "30000")
    if r.returncode == 0:
        return True, ""
    if "agent_prompt_stalled" not in r.stderr:
        return False, r.stderr or r.stdout
    if started_since(agent, before, 10):
        return True, ""
    hwrunner.send_keys(agent, "enter")
    if started_since(agent, before, 10):
        return True, ""
    queue_add(
        [
            f"{agent} · prompt not picked up: still idle 20 s after submitting it and pressing Enter once "
            f"(read its screen: `herdr agent read {agent}`); it will not be retried"
        ]
    )
    return False, r.stderr or r.stdout


def worktree_path(repo, branch):
    return expand(projects()["worktree_root"]) / repo / slugify(branch.split("/")[-1], 60)


WORKTREE_SETUP_PENDING = "hw-setup-pending"  # in a worktree's git dir: its recipe has not succeeded yet, so the next spawn retries
SETUP_TIMEOUT = 600  # hw-checks' DEFAULT_TIMEOUT, for the same kind of command


def setup_worktree(p, repo_path, worktree, tid, created):
    """Run the repo's recipe (its `"setup"`: a shell command, or {"cmd", "timeout"} as a check) in a worktree spawn
    created, until it succeeds once; None, or what failed. It runs in the worktree, told the main checkout
    (HW_REPO_PATH, to copy files from) and the task's number (HW_TASK, to pick its own ports)."""
    recipe = p.get("setup") or ""
    cmd, timeout = (recipe.get("cmd", ""), recipe.get("timeout", SETUP_TIMEOUT)) if isinstance(recipe, dict) else (recipe, SETUP_TIMEOUT)
    pending = Path(hwlib.git(worktree, "rev-parse", "--path-format=absolute", "--git-path", WORKTREE_SETUP_PENDING).stdout.strip())
    if not cmd or not (created or pending.exists()):
        return None
    pending.touch()
    start = time.monotonic()
    code, out, timed_out = load_sibling("hw-checks").run_shell(cmd, worktree, timeout, os.environ | {"HW_REPO_PATH": str(repo_path), "HW_TASK": str(tid)})
    if code == 0:
        pending.unlink()
        return print(f"setup: ran {cmd} ({round(time.monotonic() - start)} s)")
    tail = "\n".join(out.splitlines()[-15:])
    return f"setup failed: {cmd} " + (f"timed out after {timeout}s" if timed_out else f"exited {code}") + (f"\n{tail}" if tail else "")


FILL = re.compile(r"<FILL\b[^>\n]*>")  # what `hw brief` leaves for the model to write; spawn refuses it


def knowledge_qa_notes(repo, limit=30):
    """How to run and log in, from the repo's knowledge file: its QA/login/run/test sections, capped."""
    path = PROFILE_DIR / "knowledge" / "repos" / f"{repo}.md"
    if not path.exists():
        return f"no notes yet at {path}; ask Herdwright if unclear"
    keep, on = [], False
    for line in path.read_text().splitlines():
        if line.startswith("#"):
            on = bool(re.search(r"\b(qa|log ?in|run|test|setup|start)", line, re.I))
        if on:
            keep.append(line)
    if not keep:
        return f"see {path}"
    return f"from {path}:\n" + "\n".join(keep[:limit]) + (f"\n… ({len(keep) - limit} more lines in the file)" if len(keep) > limit else "")


def cmd_brief(args):
    """brief <T> repo= base= branch= [hat=analyst] [force] — scaffold profile/briefs/T<id>-<repo>.md from the task,
    projects.json, the repo's knowledge file and the plan block (hat=analyst: templates/brief-analyst.md, with the
    report file and evidence folder, and no QA or delivery lines). The model writes only what is marked <FILL: …>."""
    if not args:
        die("brief <T> repo=<repo> base=<branch> branch=<branch> [hat=analyst] [force]")
    tid = task_number(args[0])
    kv = parse_kv([a for a in args[1:] if a != "force"])
    for k in ("repo", "base", "branch"):
        if k not in kv:
            die(f"brief needs {k}=")
    if kv.get("hat", hwlib.ANALYST_HAT) != hwlib.ANALYST_HAT:
        die(f"brief takes hat=analyst or none, not hat={kv['hat']}: every other hat reads the build's brief")
    conn = db()
    t = get_task(conn, tid)
    p = project(kv["repo"])
    out = PROFILE_DIR / "briefs" / f"T{tid}-{kv['repo']}.md"
    if out.exists() and "force" not in args:
        die(f"{out} exists; pass `force` to overwrite it")
    worktree = expand(p["path"]) if p.get("worktrees") is False else worktree_path(kv["repo"], kv["branch"])
    repo_now = worktree if worktree.exists() else expand(p["path"])  # what spawn reads AI-DLC from
    aidlc = "hat" not in kv and hwlib.aidlc_skills(repo_now) is not None  # an analyst writes no code: its plan stays in the profile
    plan_file = f"ai-workspace/changes/{slugify(kv['branch'].split('/')[-1], 60)}/plan.md" if aidlc else PROFILE_DIR / "briefs" / f"T{tid}-{kv['repo']}-plan.md"
    values = {
        "TASK": tid,
        "TICKET_ID": t["ticket"] or "no ticket",
        "TITLE": t["title"],
        "REPO": kv["repo"],
        "ROLE": p.get("role", "-"),
        "WORKTREE": worktree,
        "BRANCH": kv["branch"],
        "BASE": kv["base"],
        "TICKET_LINE": f"{t['ticket']} — read it for full details; ask Herdwright if you can't reach it" if t["ticket"] else "none",
        "QA_ENV": knowledge_qa_notes(kv["repo"]),
        "PLAN_FILE": plan_file,
        "REPORT_FILE": PROFILE_DIR / "briefs" / f"T{tid}-{kv['repo']}-report.md",
        "EVIDENCE_DIR": PROFILE_DIR / ".cache" / "evidence" / f"T{tid}",
    }
    text = (HW_HOME / "templates" / ("brief-analyst.md" if "hat" in kv else "brief.md")).read_text()
    for k, v in values.items():
        text = text.replace("{{" + k + "}}", str(v))
    drop, keep = ("herdwright", "aidlc") if aidlc else ("aidlc", "herdwright")  # the Plan section's one shape that applies
    text = re.sub(rf"<!-- {drop} -->\n.*?<!-- /{drop} -->\n|<!-- /?{keep} -->\n", "", text, flags=re.S)
    if t["description"]:
        text = text.replace(
            "<FILL: what the user wants, in their words where possible>",
            f"{t['description']}\n<FILL: anything the task description above leaves out, or \"nothing\">",
        )
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text)
    print(f"{out}\nfill these, then spawn:")
    for n, line in enumerate(text.splitlines(), 1):
        if FILL.search(line):
            print(f"  line {n}: {FILL.search(line).group(0)}")


PANE_SHELL_SECONDS = 30  # how long spawn waits for a new pane's shell to finish its startup files (measured 2.0-3.4 s)
PANE_SHELL_RETRY_SECONDS = 0.5
SPAWN_SHELL_SECONDS = 1.5  # what spawn gives a new pane's shell before OpenCode's `pane run`, which is not retried
SPAWN_KEYS = {"repo", "base", "branch", "brief", "name", "model", "effort", "kind", "from", "hat", "runtime"}


def start_in_free_shell(start):
    """Call `start` (the runner's `herdr agent start`) once the new pane's shell is free for it: herdr answers
    `agent_pane_busy`, and types nothing, while the shell still runs its startup files, so only that answer is tried again, until
    PANE_SHELL_SECONDS. Any other answer is returned at once. Returns the last run."""
    deadline = time.monotonic() + PANE_SHELL_SECONDS
    while True:
        r = start()
        if "agent_pane_busy" not in r.stderr or time.monotonic() >= deadline:
            return r
        time.sleep(PANE_SHELL_RETRY_SECONDS)


def cmd_spawn(args):
    """spawn <task-id> repo=<repo> base=<branch> branch=<branch> brief=<path> [name=<agent>]
    [model=] [effort=] [kind=<worktype|investigation|design…>] [from=<start point>]
    [hat=plan|build|review|qa|analyst]   the hat the session wears (default build)
    [runtime=claude|opencode]   the install's runtime by default. Model and effort come from config/claude.json, on
                                OpenCode model and variant from config/opencode.json (model= overrides the model; no
                                effort=). What is set in neither place is not passed: Claude Code then runs its own default; OpenCode
                                needs a model."""
    if not args or args[0] in ("-h", "--help"):
        print(cmd_spawn.__doc__)
        sys.exit(0 if args else 1)
    tid = task_number(args[0])
    kv = parse_kv(args[1:])
    for k in ("repo", "base", "branch", "brief"):
        if k not in kv:
            die(f"spawn needs {k}=")
    if unknown := sorted(set(kv) - SPAWN_KEYS):
        die(f"spawn does not take {', '.join(k + '=' for k in unknown)} (workers wear a hat, not a name: hat=plan|build|review|qa|analyst; see `bin/hw help`)")
    conn = db()
    require_lock()
    t = get_task(conn, tid)
    is_first_session = not conn.execute("SELECT 1 FROM sessions WHERE task_id=?", (tid,)).fetchone()
    p = project(kv["repo"])
    repo_path = expand(p["path"])
    brief = Path(kv["brief"]).resolve()
    if not brief.exists():
        die(f"brief not found: {brief}")
    hat = kv.get("hat", "build")
    problems, analyst_paths = brief_problems(brief, hat)
    if problems:
        die(f"brief {brief.name} is not ready, no worker started; fix every one of these:\n" + "\n".join(f"  - {p}" for p in problems))
    runtime = kv.get("runtime") or install_runtime()
    if runtime not in RUNTIMES:
        die(f"runtime={runtime} is not supported: {' or '.join(RUNTIMES)}")
    if runtime == "opencode" and "effort" in kv:
        die("runtime=opencode takes no effort=: set \"variant\" in the profile's config/opencode.json")
    try:
        hat_kind = emp.load_manifest(hat)["kind"]  # an unknown hat is refused before it names a lock file
    except emp.HatError as e:
        die(f"refused: {e}")
    spawning = None
    if hat != "analyst":  # two analysts of a task may run; the conductor starts none
        lock_path = hwlib.spawn_lock_path(conn, tid)
        lock_path.parent.mkdir(parents=True, exist_ok=True)
        spawning = open(lock_path, "a")  # held until the session is recorded, or this command ends
        fcntl.flock(spawning, fcntl.LOCK_EX)
    try:
        sid = conn.execute("SELECT COALESCE(MAX(id), 0) + 1 FROM sessions").fetchone()[0]  # for the checks; reserved below
        place = repo_path if p.get("worktrees") is False else worktree_path(kv["repo"], kv["branch"])
        plan = session_plan_path(hat, tid, sid, kv["repo"], brief, place)
        if problem := plan_place_problem(hat, plan, place, place if place.exists() else repo_path):
            raise hwgates.Refused(problem)
        hwgates.check_assignment(
            conn, hat, tid, kv["repo"], kv["branch"], None if p.get("worktrees") is False else worktree_path(kv["repo"], kv["branch"]), plan
        )
    except (hwgates.Refused, emp.HatError) as e:
        die(f"refused: {e}")
    kind = kv.get("kind") or t["worktype"]
    if hat_kind in (runtime_config("claude").get("effort_by_kind") or {}) and "kind" not in kv:
        kind = hat_kind  # the hat's own kind, when claude.json has an effort for it
    queue_args = [str(tid), *(f"{k}={brief if k == 'brief' else v}" for k, v in kv.items())]
    require_capacity(conn, tid, runtime, hat, queue_args)
    if runtime == "claude":
        model, effort = pick_model(kind, hat)
    else:  # claude.json names Claude models and efforts: an OpenCode worker's model and variant are in opencode.json
        opencode = step_choice("opencode", hat)
        model, effort = opencode.get("model"), opencode.get("variant")  # `effort` carries the variant
    config_name = MODEL_CONFIG[runtime][0].name
    model_why = (
        config_name + (f", step {hat}" if step_own_choice(runtime, hat) else "")
        if model or effort
        else f"nothing set in {config_name}: Claude Code's own default"
    )
    if "model" in kv:
        model, model_why = kv["model"], "given to spawn"
    if "effort" in kv:
        effort, model_why = kv["effort"], model_why + "; effort given to spawn"
    for key, value in (("model", model), ("effort", effort)):  # an OpenCode variant is the model's own word
        if value is not None and (problem := model_problem(runtime, key, value)):
            die(problem)
    if runtime == "opencode" and not model:
        die(NO_OPENCODE_MODEL)

    sid = reserve_session_number(conn)  # the session's env names it; taken only by a spawn that goes ahead
    plan = session_plan_path(hat, tid, sid, kv["repo"], brief, place)
    agent = kv.get("name") or f"{hat}-t{tid}"
    if "name" not in kv and conn.execute("SELECT 1 FROM sessions WHERE agent=? AND status!='closed'", (agent,)).fetchone():
        agent = f"{agent}-{sid}"  # an earlier session of the same name is still open (finished, not yet closed)
    if not re.fullmatch(r"[a-z][a-z0-9_-]{0,31}", agent):
        die(f"bad agent name '{agent}'")
    worktree = worktree_path(kv["repo"], kv["branch"])

    # 1. worktree (projects with "worktrees": false, e.g. plain doc folders, run in place)
    created = False
    if p.get("worktrees") is not False:  # git locks the repo's config while it writes a worktree or branch: one spawn at a time
        repo_lock = hwlib.spawn_lock_path(conn, tid).with_name(f"worktree-{kv['repo']}.lock")
        repo_lock.parent.mkdir(parents=True, exist_ok=True)
        making = open(repo_lock, "a")
        fcntl.flock(making, fcntl.LOCK_EX)
    if p.get("worktrees") is False:
        worktree = repo_path
    elif worktree.exists():
        print(f"reusing existing worktree {worktree}")
    else:
        created = True
        worktree.parent.mkdir(parents=True, exist_ok=True)
        branch_exists = run(["git", "-C", str(repo_path), "rev-parse", "--verify", "--quiet", kv["branch"]], check=False).returncode == 0
        if branch_exists:
            run(["git", "-C", str(repo_path), "worktree", "add", str(worktree), kv["branch"]])
        else:
            start = branch_start(repo_path, kv["base"], kv.get("from"), kv["branch"])
            run(["git", "-C", str(repo_path), "worktree", "add", "-b", kv["branch"], str(worktree), start])
        # Don't let the new branch track the base branch; worker pushes with -u.
        run(["git", "-C", str(worktree), "branch", "--unset-upstream"], check=False)
    if p.get("worktrees") is not False:
        actual = run(["git", "-C", str(worktree), "branch", "--show-current"]).stdout.strip()
        if actual != kv["branch"]:
            die(f"worktree {worktree} is on '{actual}', not '{kv['branch']}'; left untouched")
        if not created:
            catch_up(worktree, kv["branch"], branch_start(repo_path, kv["base"], kv.get("from"), kv["branch"]))
        guard = run(
            [
                sys.executable,
                str(HW_HOME / "bin" / "hw-guard"),
                "install",
                str(worktree),
                "--repo",
                kv["repo"],
                "--base",
                kv["base"],
                "--gate",
                *(["--ticket", t["ticket"]] if t["ticket"] else ["--no-commit-format"]),
            ],
            check=False,
        )
        if guard.returncode and "already pointing" not in guard.stderr:  # a reused worktree keeps its guard
            die(f"could not install the git guard in {worktree}; no worker started:\n{guard.stderr.strip() or guard.stdout.strip()}")
        making.close()  # the recipe may take minutes, and writes no git config
        if failure := setup_worktree(p, repo_path, worktree, tid, created):
            log_event(conn, tid, "spawn", f"{agent} on {kv['repo']} {kv['branch']} ({worktree}); {failure.splitlines()[0]}")
            touch_task(conn, tid)
            conn.commit()
            die(
                f"{failure}\nNo worker started; the worktree {worktree} is kept. Fix the recipe (bin/hw repo setup "
                f"{kv['repo']} ...) or the worktree, then spawn again: the recipe runs again"
            )

    scratch = None
    if p.get("worktrees") is False:  # in-place project: the worker's scratch goes in its own folder, removed on close
        scratch = worktree / f"T{tid}-{agent}"
        scratch.mkdir(exist_ok=True)

    # 2. herdr workspace + agent CLI
    require_lock()
    kit, env = hat_kit(hat, sid, agent, worktree, runtime, scratch, analyst_paths, plan, brief, kv["repo"])
    ws_id, pane_id = create_workspace(t, kv["repo"], worktree, env)
    if runtime == "opencode":
        runtime_session, failure = start_opencode(agent, pane_id, worktree, kit, model, effort)
    else:
        runtime_session = str(uuid.uuid4())  # named by us, so a restart can resume it
        launch = [*claude_launch(agent, model, effort, kit), "--session-id", runtime_session]
        r, dialogs, failure = start_claude_agent(agent, pane_id, launch)
        if "agent_pane_busy" in r.stderr:  # nothing ran in the pane: no session to keep, nothing to inspect (T367 plan, Decision 3)
            hwrunner.close_workspace(ws_id)
            failure = f"FAILED to start: the shell of pane {pane_id} never became available in {PANE_SHELL_SECONDS} s"
            log_event(conn, tid, "spawn", f"{agent} on {kv['repo']} {kv['branch']} ({worktree}); {failure}")
            touch_task(conn, tid)
            conn.commit()
            die(f"{failure}; its workspace {ws_id} is closed, no session is recorded, the worktree is kept. Spawn again")
        for dialog in dialogs:
            print(f"startup dialog: {dialog.name}: {dialog.note}")
    # an OpenCode worker that failed its start checks is never briefed, so there is nothing of it to bring back
    terminal = None if failure and runtime == "opencode" else resume_nothing(pane_id, runtime, runtime_session)
    ts = now()
    cur = conn.execute(
        "INSERT INTO sessions(id,task_id,repo,base,branch,worktree,agent,workspace_id,pane_id,claude_session_id,status,"
        "model,effort,brief,scratch,hat,plan,core_start,terminal_id,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            sid,
            tid,
            kv["repo"],
            kv["base"],
            kv["branch"],
            str(worktree),
            agent,
            ws_id,
            pane_id,
            runtime_session,
            # an OpenCode worker that failed its start checks is never briefed; a Claude one may wait on a dialog Herdwright answers
            "failed" if failure and runtime == "opencode" else "running",
            model,
            effort,
            str(brief),
            str(scratch) if scratch else None,
            hat,
            str(plan),
            session_start_state(conn, hat, worktree, scratch, plan),
            terminal,
            ts,
            ts,
        ),
    )
    sid = cur.lastrowid
    conn.execute("UPDATE tasks SET status='active' WHERE id=? AND status IN ('intake','parked')", (tid,))
    log_event(
        conn,
        tid,
        "spawn",
        f"S{sid} {agent} on {kv['repo']} {kv['branch']} ← {kv['base']} ({worktree}); "
        f"model {model or 'default'} {'variant' if runtime == 'opencode' else 'effort'} {effort or 'default'} ({model_why})"
        + f"; wearing {hat}"
        + (f"; runtime {runtime}, session {runtime_session}" if runtime == "opencode" else "")
        + (f"; FAILED to start: {failure.splitlines()[0]}" if failure else ""),
    )
    touch_task(conn, tid)
    conn.commit()
    if spawning:
        spawning.close()
    write_status(conn)
    if failure:
        die(
            f"S{sid}: {failure}"
            + (
                f"\nNo brief was handed over and S{sid} is marked failed; its workspace {ws_id} is left open "
                f"to inspect (server log: {kit['opencode_server']['log']}). Remove it with: bin/hw close S{sid}"
                if runtime == "opencode"
                else ""
            )
        )

    if coordinator_record() and not watcher_alive():  # OpenCode: tracked work never without the long-lived watcher
        arm_watcher()

    # 3. hand over the brief
    require_lock()
    # either runtime already loaded the rules (hat_kit: Claude's system prompt file, OpenCode's instruction file):
    # naming the file would load them twice
    text = (
        f"You are the engineering worker, NOT the Herdwright coordinator, {history.brief_names_session(sid, tid)}. "
        f"Do not onboard, acquire the coordinator lock, or change the coordinator's task database. "
        f"Herdwright's home is {HW_HOME}; the user's profile is {PROFILE_DIR}. "
        f"Your worker rules are already in your instructions (they begin '# You are a Herdwright worker'). "
        f"Read your brief at {brief}, then "
        f"{PROFILE_DIR}/knowledge/repos/{kv['repo']}.md if it exists. "
        f"Report done, blocked or needs-decision with `{HW_HOME}/bin/hw-employee report` (see 'Report status' in your rules). "
    )
    text += hat_intro(conn, hat, tid, plan, analyst_paths, worktree)
    if scratch:
        text += (
            f"Your scratch folder is {scratch}: keep every clone, download and temporary file there and nowhere "
            f"else in the project; Herdwright deletes it when your session closes unless it holds unique work "
            f"(a clone with uncommitted changes or commits no remote has, or a file outside a clone), "
            f"which it keeps and lists. "
        )
    text += "Then start."
    if runtime == "opencode":  # admitted by the worker's server, not typed into its screen: the message id is the receipt
        try:
            admitted = opencode_api(kit["opencode_server"], "POST", f"/session/{runtime_session}/prompt", {"text": text})
            prompt_ok, prompt_error = bool(admitted["id"]), ""
        except (OSError, KeyError, TypeError) as e:
            prompt_ok, prompt_error = False, f"{type(e).__name__}: {e}"
    else:
        prompt_ok, prompt_error = prompt_worker(agent, text)
    if is_first_session:  # says its own reader, so manual.md (always loaded) needs no line for it (T380, E7)
        print(f"expected tokens for T{tid}: {expected_tokens(conn, t)} (pass this on to the user with the start)")
    print(
        json.dumps(
            {
                "task": f"T{tid}",
                "session": f"S{sid}",
                "agent": agent,
                "pane": pane_id,
                "workspace": ws_id,
                "worktree": str(worktree),
                "model": model,
                "effort": effort,
                "model_choice": model_why,
                "prompt_ok": prompt_ok,
            }
        )
    )
    if not prompt_ok:
        die(f"S{sid}: brief submission did not report activity; inspect before retrying:\n{prompt_error}")
    return sid


def catch_up(worktree, branch, start):
    """A reused worktree's branch behind `start` (T477 D6): fast-forwarded when it has no commits of its own and no
    changes to tracked files, else left as it is and named, so its worker need not ask about a stale base."""
    count = lambda revs: int(run(["git", "-C", str(worktree), "rev-list", "--count", revs]).stdout)  # noqa: E731
    behind = count(f"HEAD..{start}")
    if not behind:
        return
    commits = f"{behind} commit{'s' if behind > 1 else ''}"
    changed = run(["git", "-C", str(worktree), "status", "--porcelain", "--untracked-files=no"]).stdout.strip()
    if count(f"{start}..HEAD") or changed:
        print(f"{branch} is {commits} behind {start} and has work of its own: left as it is")
        return
    run(["git", "-C", str(worktree), "merge", "--ff-only", "--quiet", start])
    print(f"fast-forwarded {branch} to {start} ({commits}): it had no work of its own")


def brief_problems(brief, hat):
    """(every reason the brief `brief` is not ready for a `hat` session, the analyst's paths): all at once, so one
    pass fixes them (T477)."""
    text = brief.read_text()
    problems = []
    if left := FILL.findall(text):
        problems.append(f"it still has {len(left)} unfilled placeholder(s), e.g. {left[0]}; fill them before spawning")
    if missing := [h for h in ("## Plan", "## Definition of done") if h not in text]:
        problems.append(f"it lacks {', '.join(missing)} (templates/brief.md); no worker starts without a plan")
    paths = {}
    if hat == hwlib.ANALYST_HAT:
        paths, more = analyst_brief_paths(brief)
        problems += more
    return problems, paths


def analyst_brief_paths(brief):
    """({"report": …, "evidence": …}, problems): the report file and evidence folder an analyst's brief names
    (`## Report`), and why they are not each a plain path inside the profile. Its guard lets it write there
    (hwdeny.PATH_PLACEHOLDERS)."""
    text = brief.read_text()
    paths = {"report": hwlib.brief_report_file(text), "evidence": hwlib.brief_evidence_folder(text)}
    if None in paths.values():
        return paths, [
            f"an analyst brief needs a '## Report' section with `- Report: `<file>`` and "
            f"`- Evidence folder: `<folder>`` (templates/brief-analyst.md); {brief.name} has not"
        ]
    profile = Path(os.path.realpath(PROFILE_DIR))
    problems = []
    for what, path in paths.items():
        real = Path(os.path.realpath(path))
        if any(c in str(path) for c in "*?[{") or real == profile or profile not in real.parents:
            problems.append(f"the analyst's {what} {path} must be a plain path inside the profile ({PROFILE_DIR})")
    # its guard opens everything below the evidence folder: a task's own folder, never briefs/, config/ or all evidence
    if profile / ".cache" / "evidence" not in Path(os.path.realpath(paths["evidence"])).parents:
        problems.append(
            f"the analyst's evidence {paths['evidence']} must be a folder under .cache/evidence/ in the "
            f"profile (e.g. .cache/evidence/T<id>), so its guard opens that task's evidence only"
        )
    return paths, problems


def session_start_state(conn, hat, worktree, scratch, plan=None):
    """What a session that must leave the code as it found it is held to at `finish`: a review or QA the committed
    code its verdict is about, a plan session or an analyst everything in the worktree but its scratch folder and
    those of the other sessions on that checkout (they write their plan, report and evidence only). None for a build."""
    if hat in emp.UNCHANGED_WORKTREE:
        own = [scratch] if scratch else []  # its own row is written after this
        writes = hwlib.plan_session_writes(plan, worktree) if hat == hwlib.PLAN_HAT else []  # an AI-DLC plan and context
        return hwlib.worktree_state(worktree, [*own, *hwlib.session_scratch(conn, worktree)], without=writes)
    return hwlib.core_tree(worktree) if hat in hwgates.READER_HATS else None


def session_plan_path(hat, tid, sid, repo, brief, worktree):
    """The plan file a new session writes and `hw-employee finish` checks. A build's is the one its brief names, and
    a plan session writes that same file for the build to follow. A
    review or QA reads the build's brief too, but two of them on one task must not share a plan: each would pick the
    other's step labels and finish would count the other's open steps, so each gets its own, named like its findings."""
    if hat in ("review", "qa"):
        return PROFILE_DIR / "briefs" / hwlib.reader_plan_name(hat, tid, sid)
    named = hwlib.brief_plan_file(brief.read_text())
    if named and re.fullmatch(hwlib.CHANGE_FOLDER_PLAN, str(named)):  # an AI-DLC change's plan lives in its worktree
        return Path(worktree) / named
    return named or PROFILE_DIR / "briefs" / f"T{tid}-{repo}-plan.md"


def plan_place_problem(hat, plan, worktree, repo):
    """Why a session that writes the plan (a plan session, a build whose plan is not written yet) would write it in the
    wrong place, or None: in an AI-DLC repository (its skills as `repo` holds them, hwlib.aidlc_skills) the plan is the
    change folder's plan in the worktree, which its skills read; anywhere else it is a file in the profile."""
    if hat != hwlib.PLAN_HAT and not (hat == "build" and not plan.is_file()):
        return None  # a written plan is followed where it is
    inside, aidlc = Path(worktree) in plan.parents, hwlib.aidlc_skills(repo) is not None
    if aidlc and not inside:
        return (
            "this repository is AI-DLC: the plan belongs in the worktree, at ai-workspace/changes/<change>/plan.md. "
            "Name it in the brief's Plan section (templates/brief.md)"
        )
    if inside and not aidlc:
        return (
            f"this repository is not AI-DLC: the plan belongs in the profile, at {PROFILE_DIR / 'briefs'}/T<id>-<repo>-plan.md, "
            "named in the brief's Plan section"
        )
    return None
