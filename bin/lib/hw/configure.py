# bin/hw part: configure. It runs inside bin/hw's own namespace (see PARTS there), not as a module of its own.
CONFIGURE_KEYS = ("model", "effort", "variant", "max-sessions")
PLAN_APPROVAL = {"on": True, "off": None}
TEAM_MODE = {"on": True, "off": None}  # settings.json `team_mode`; off removes the key, as for plan approval
TOKEN_CAPS = {"on": None, "off": False}  # settings.json `token_caps`: off lifts every task's cap; on holds each again
# the standing go-aheads: option -> (settings.json key, what configure calls it); each on unless the key holds false
GO_AHEADS = {
    "auto-merge": ("auto_merge", "automatic merge"),
    "auto-plan-approval": ("auto_plan_approval", "plan approval by rule"),
    "core-sync-after-merge": ("core_sync_after_merge", "core sync after merge"),
}
TEAM_MODE_LINE = "team mode on: each step goes to a free teammate who fits (`bin/hw team list`); the team's size is the limit, not max sessions"
COORDINATOR_NOTE = (
    "the coordinator's own choice holds from its next start: a session that is running keeps its model, "
    "which only you can change there (Claude Code: /model; OpenCode: its model picker)"
)


def own_choices(runtime, names, own_choice):
    """(name, "model m, effort high") for each of `names` the user set a choice of its own for."""
    keys = MODEL_CONFIG[runtime][1]
    return [(name, ", ".join(f"{key} {own[key]}" for key in keys if key in own)) for name in names if (own := own_choice(runtime, name))]


def step_choices(runtime):
    return own_choices(runtime, STEPS, step_own_choice)


def configure_report(runtime):
    """What sessions of this install run on, one line per choice, with where it is stored or what applies without one."""
    path, keys = MODEL_CONFIG[runtime]
    chosen, cap = model_choice(runtime), runtime_config(runtime).get("max_running")
    lines = [f"runtime       {runtime} ({RUNTIME_NAMES[runtime]})"]
    lines += [f"{key:<13} {chosen.get(key) or MODEL_UNSET[runtime][key]}" for key in keys]
    lines += [f"step {step:<8} {choice}" for step, choice in step_choices(runtime)]
    lines += [f"level {level:<8} {choice}" for level, choice in own_choices(runtime, hwteam.SENIORITIES, level_own_choice)]
    lines.append(
        "max sessions  "
        + (f"{cap} open {RUNTIME_NAMES[runtime]} sessions at once, Herdwright's and yours included" if cap is not None else "not set: no limit")
    )
    if hwlib.plan_approval():
        lines.append("plan approval on: a build starts only after you approved its plan")
    if hwlib.team_mode_on():
        lines.append(TEAM_MODE_LINE)
    if not token_caps_on():
        lines.append("token caps    lifted for every task (`--token-cap on` holds each task's own cap again)")
    lines.append(go_aheads_line())
    return lines + [f"stored in     {path}"]


def configure_state(runtime):
    """What `configure_report` reads, for a program (`configure --json`, the desktop app's Settings page): every value as
    stored, off as false and a choice never made as null, with the words the text report adds in `notes`."""
    keys = MODEL_CONFIG[runtime][1]
    choice = lambda own: {key: own.get(key) for key in keys}  # noqa: E731
    return {
        "runtime": runtime,
        "choice_keys": list(keys),
        "efforts": hwlib.EFFORTS if runtime == "claude" else None,
        "every_session": choice(model_choice(runtime)),
        "steps": {step: choice(step_own_choice(runtime, step)) for step in STEPS},
        "levels": {level: choice(level_own_read(runtime, level)[0]) for level in hwteam.SENIORITIES},
        "level_problems": level_problems(runtime),
        "max_sessions": runtime_config(runtime).get("max_running"),
        "plan_approval": hwlib.plan_approval(),
        "team_mode": hwlib.team_mode_on(),
        "go_aheads": {key: getattr(hwlib, key + "_on")() for key, _ in GO_AHEADS.values()},
        "notes": {"coordinator": COORDINATOR_NOTE, "team_mode": TEAM_MODE_LINE},
    }


def go_aheads_line():
    """configure's line on the standing go-aheads: each by name, on or off."""
    return "standing go-aheads  " + " · ".join(f"{name} {'on' if getattr(hwlib, key + '_on')() else 'off'}" for key, name in GO_AHEADS.values())


def store_own_choice(runtime, group, name, values):
    """Set or clear (None) the own model, effort or variant of `name` under `group` ("steps" or "levels") in the runtime's
    config file; a name with nothing left is dropped."""
    path = MODEL_CONFIG[runtime][0]
    named = dict(runtime_config(runtime).get(group) or {})
    own = {key: value for key, value in ((named.get(name) or {}) | values).items() if value is not None}
    named = {n: choice for n, choice in (named | {name: own}).items() if choice}
    store_config(path, {group: named or None})


def store_step(runtime, step, values):
    """Set or clear a step's own model, effort or variant (store_own_choice). The coordinator's choice on Claude Code
    also goes where its `claude` reads it."""
    store_own_choice(runtime, "steps", step, values)
    if runtime == "claude" and step == COORDINATOR:
        store_config(COORDINATOR_CLAUDE_SETTINGS, {CLAUDE_SETTING[key]: value for key, value in values.items()})


def cmd_configure(args):
    """configure [--model <model>] [--effort <effort> | --variant <variant>] [--max-sessions <n>] [--step <step>]
    [--plan-approval on|off] [--team-mode on|off] [--token-cap on|off] [--auto-merge on|off] [--auto-plan-approval on|off]
    [--core-sync-after-merge on|off] [--clear <key>]… [--json]
    — show, set or clear what the user chose for the sessions Herdwright starts: the model, its effort (Claude Code)
    or variant (OpenCode), and how many sessions may be open at once. Herdwright ships no model, effort or variant:
    what is not set is not passed, so Claude Code's own default applies; OpenCode needs a model, which `coordinator`
    asks for once, before a variant can be set. Stored in the profile's config for the
    install's runtime; every spawn after it uses it. --step plan|build|qa|review|coordinator makes the model and
    effort or variant of this command that step's own; what a step lacks is what holds for every session. --level
    junior|mid|senior does the same for what a seniority level sets: a teammate of that level with no model or effort of
    their own starts each step on the level's (`team list`), so changing a level moves them all. The
    coordinator's own choice holds from its next start (Claude Code: also written to .claude/settings.local.json in
    Herdwright's home, which `claude` reads; without one it runs the model you start it with). --plan-approval on
    makes every build wait for the user's approval of its plan (`plan approve`); off, the default, for Herdwright's
    check alone. --team-mode on gives each step of a new task to a free teammate whose roles include it
    (profile/team/<name>.md, `team list`), and makes three Mid all-rounders first when the profile holds no teammate file at all;
    off, the default, is Herdwright's workers as always: tasks already running finish the way they started. --token-cap off lifts every task's token cap (`task set T<id> token_cap=`) at once; on, the default,
    holds each task's own cap again. The standing go-aheads, each on by default: --auto-merge off stops the conductor
    merging a task whose review and QA are clean; --auto-plan-approval off makes every plan wait for the user when plan
    approval is on; --core-sync-after-merge off stops it carrying the merged core commits to the local main.
    --clear <key> (model, effort, variant, max-sessions) removes a choice. Prints what now holds; --json (anywhere in the
    arguments) prints it as one JSON object for a program instead of the text."""
    runtime = install_runtime()
    as_json, args = "--json" in args, [arg for arg in args if arg != "--json"]
    path, keys = MODEL_CONFIG[runtime]
    values, step, level, approval, team, caps, go_aheads = {}, None, None, None, None, None, {}
    while args:
        flag = args.pop(0)
        value = args.pop(0) if args else None
        key = flag[2:] if flag.startswith("--") else None
        if value is None or key not in (*CONFIGURE_KEYS, "clear", "step", "level", "plan-approval", "team-mode", "token-cap", *GO_AHEADS):
            die(cmd_configure.__doc__.split(" — ")[0].replace("configure", "usage: hw configure", 1))
        if key == "step":
            if value not in STEPS:
                die(f"--step takes one of {', '.join(STEPS)}, not '{value}'")
            if step:
                die("--step is given twice in one command: one step at a time")
            step = value
            continue
        if key == "level":
            if value not in hwteam.SENIORITIES:
                die(f"--level takes one of {', '.join(hwteam.SENIORITIES)}, not '{value}'")
            if level:
                die("--level is given twice in one command: one level at a time")
            level = value
            continue
        if key == "plan-approval":
            if value not in PLAN_APPROVAL:
                die(f"--plan-approval takes on or off, not '{value}'")
            approval = value
            continue
        if key == "team-mode":
            if value not in TEAM_MODE:
                die(f"--team-mode takes on or off, not '{value}'")
            team = value
            continue
        if key == "token-cap":
            if value not in TOKEN_CAPS:
                die(f"--token-cap takes on or off, not '{value}'")
            caps = value
            continue
        if key in GO_AHEADS:
            if value not in ("on", "off"):
                die(f"--{key} takes on or off, not '{value}'")
            go_aheads[GO_AHEADS[key][0]] = None if value == "on" else False
            continue
        if key == "clear" and value not in CONFIGURE_KEYS:
            die(f"--clear takes one of {', '.join(CONFIGURE_KEYS)}, not '{value}'")
        cleared, key = key == "clear", value if key == "clear" else key
        if key in values:  # `--model a --clear model`: which one the user meant is theirs to say
            die(f"{key} is given twice in one command: say once whether to set it or to clear it")
        if key != "max-sessions" and key not in keys:
            die(f"{RUNTIME_NAMES[runtime]} has no {key}: its choices are --{', --'.join(keys)} and --max-sessions")
        if cleared:
            values[key] = None
        elif key == "max-sessions":
            if not value.isdigit() or int(value) < 1:
                die(f"--max-sessions takes a number of sessions, 1 or more, not '{value}' (no limit: --clear max-sessions)")
            values[key] = int(value)
        elif problem := model_problem(runtime, key, value):
            die(problem)
        else:
            values[key] = value
    if level and step:
        die("--level and --step cannot be given together: a level is not a step")
    if level and "max-sessions" in values:
        die("--max-sessions counts every session: it is not a level's (leave --level out)")
    if level and (approval or team or caps or go_aheads):
        die("--level holds a level's model and effort only: leave the other settings out")
    if level and not values:
        die(f"--level {level} needs what to set or clear for it: --{', --'.join(keys)} or --clear <key>")
    if step and "max-sessions" in values:
        die("--max-sessions counts every session: it is not a step's (leave --step out)")
    if step and not values and approval:
        die("--plan-approval holds for every build: it is not a step's (leave --step out)")
    if step and go_aheads:
        die(f"--{next(o for o, (k, _) in GO_AHEADS.items() if k in go_aheads)} holds for every task: it is not a step's (leave --step out)")
    if step and team:
        die("--team-mode holds for every task: it is not a step's (leave --step out)")
    if step and caps:
        die("--token-cap holds for every task: it is not a step's (leave --step out)")
    if step and not values:
        die(f"--step {step} needs what to set or clear for it: --{', --'.join(keys)} or --clear <key>")
    if runtime == "claude" and step == COORDINATOR and values.get("effort") == SESSION_ONLY_EFFORT:
        die(
            f"Claude Code keeps the effort '{SESSION_ONLY_EFFORT}' for one session only, never as a setting: "
            f"start the coordinator with `claude --effort {SESSION_ONLY_EFFORT}`, or set a lower one here"
        )
    if values or approval or team or caps or go_aheads:
        require_profile()
    started = roster_write(lambda: hwroster.start_team(PROFILE_DIR, runtime)) if team == "on" else []  # before any write: a failed team changes nothing
    if go_aheads:
        store_config(PROFILE_DIR / "config" / "settings.json", go_aheads)
    if approval:
        store_config(PROFILE_DIR / "config" / "settings.json", {"plan_approval": PLAN_APPROVAL[approval]})
    if team:
        store_config(PROFILE_DIR / "config" / "settings.json", {"team_mode": TEAM_MODE[team]})
    if caps:
        store_config(PROFILE_DIR / "config" / "settings.json", {"token_caps": TOKEN_CAPS[caps]})
    if step:
        if runtime == "opencode" and "model" not in values and "variant" in values and not step_choice(runtime, step).get("model"):
            die(NO_OPENCODE_MODEL)
        store_step(runtime, step, values)
    elif level:
        store_own_choice(runtime, "levels", level, values)
    elif values:
        if "max-sessions" in values:
            values["max_running"] = values.pop("max-sessions")
        if runtime == "opencode" and "model" in values and values["model"] is None:
            die("OpenCode needs a model: set another one with --model <provider/model> instead of clearing it")
        if runtime == "opencode" and values.keys() & {"model", "variant"} and not (runtime_config(runtime) | values).get("model"):
            die(NO_OPENCODE_MODEL)
        store_config(path, values)
    if as_json:
        return print(json.dumps(configure_state(runtime)))
    starter = [f"starter team made: {', '.join(f'{m.name} ({m.seniority})' for m in started)}, all roles"] if started else []
    print("\n".join(configure_report(runtime) + starter + ([COORDINATOR_NOTE] if step == COORDINATOR else [])))


def cmd_name(args):
    """name [--set <name> | --ask] — print what the assistant is called (`assistant_name` in the profile's
    config/settings.json; "Herdwright" when it is not set). --set stores a name. --ask (bin/hw-setup) asks the user for
    one and stores it, when there is a profile, none is stored and this runs in a terminal; no answer keeps the default."""
    name = " ".join(" ".join(args[1:]).split()) if args[:1] == ["--set"] else None  # one line: `start` prints it in one
    if args[:1] == ["--set"] and not name:
        die("usage: hw name --set <name>")
    if args == ["--ask"] and (PROFILE_DIR / "profile.md").exists() and not hwlib.settings().get("assistant_name"):
        name = ask_user(f"What should your assistant be called? [{hwlib.DEFAULT_ASSISTANT_NAME}]")
    if name:
        require_profile()
        store_config(PROFILE_DIR / "config" / "settings.json", {"assistant_name": name})
    print(hwlib.assistant_name())


RUNNER_START_SECONDS = 15  # how long `runner start` waits for herdr's server to answer (about 1 s on 0.9.5)


def cmd_runner(args):
    """runner start — start the runner's server (herdr's headless `herdr server`) unless one runs, whoever started it,
    detached so closing a terminal or the app does not stop it. The desktop app runs it when its main view opens and
    every 30 s after (T441). Exit 0: it runs; 1: it did not come up, in herdr's words; 3: herdr is not installed."""
    if args != ["start"]:
        die("usage: hw runner start")
    if not hwrunner.installed():
        print("hw: herdr is not installed (bin/hw-setup installs it)", file=sys.stderr)
        sys.exit(3)
    log = PROFILE_DIR / ".cache" / "runner-server.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    try:
        state = hwrunner.start_server(log, timeout=RUNNER_START_SECONDS)
    except hwrunner.ServerDidNotStart as e:
        die(f"the runner's server did not come up: {e}")
    print("the runner's server already runs" if state == "running" else "started the runner's server")


def cmd_start(args, from_hook=False):
    """start [--take-over] — session start in one command: claim the Herdwright lock, then print one bounded
    digest (lock, watcher, what needs the user, running sessions). Read it once and trust it. On Claude Code the
    SessionStart hook runs it (`from_hook`: the start-of-session files the hook prints itself are not named to be
    read). A run nobody attends (non_interactive) takes no lock: it would hold it for nobody."""
    if os.environ.get("HW_SESSION"):  # set by spawn for every worker (hat_kit)
        die(
            f"this is worker session {os.environ['HW_SESSION']}, not Herdwright: `start` is for the coordinator only. "
            "Follow your worker rules and brief; the coordinator manual (manual.md) does not apply to you."
        )
    runtime = install_runtime()
    record = coordinator_record() if runtime == "opencode" else None
    if runtime == "opencode" and not record:
        die(
            "this OpenCode session was not opened by `bin/hw coordinator`, so its guard (bin/hw-pretool) is not proven "
            "live and Herdwright does not act from it. Tell the user to quit and run `bin/hw coordinator`."
        )
    if record and me()["agent_session"] != record["session"]:  # the guard knows the lock holder by this id
        die(
            f"this session is {record['session']} to OpenCode but {me()['agent_session']} to herdr: the guard would not "
            "recognise the lock holder, so Herdwright does not act from it."
        )
    if not (PROFILE_DIR / "profile.md").exists():
        print(old_profile_variable_note() or "\n".join(old_variables_note() + [first_run_note(record, from_hook)]))
        return
    if holder := old_coordinator():
        print(old_coordinator_note(holder))
        return
    notes = migrate_old_names()
    own_profile = (HW_HOME / "profile").resolve()
    external_profile = bool(os.environ.get("HW_PROFILE_DIR")) and PROFILE_DIR != own_profile
    if hwlib.git(HW_HOME, "branch", "--show-current").stdout.strip() == "main" and not external_profile:
        notes.append("ON `main`: it holds core only. Herdwright runs on the profile's branch; switch before any commit.")
    if non_interactive():
        notes.append("NON-INTERACTIVE RUN (`claude -p`): it takes no lock. Read-only: no watcher, no prompting workers, no commits.")
    else:
        try:
            cmd_lock(["acquire", *(["--take-over"] if "--take-over" in args else [])])
        except LockGuardHeld as e:
            notes.append(
                f"LOCK NOT RE-CHECKED: {e.msg}."
                if holds_lock()
                else f"NOT THE ACTIVE HERDWRIGHT: the lock could not be checked, {e.msg}. Read-only until then."
            )
        except SystemExit as e:
            notes.append(
                "NOT THE ACTIVE HERDWRIGHT: the lock is held by another live session. Read-only: no watcher, "
                "no prompting workers, no commits. Ask the user: stay read-only or `bin/hw start --take-over`."
            )
            if e.code not in (1, 2):
                raise
    conn = db()
    if not non_interactive() and holds_lock():
        notes += keep_daily_copy()
        start_closed_work_check()
        if folds := previous_memories():
            for path in folds:
                fold_in_background(path)
            notes.append(f"memory: folding {len(folds)} earlier session(s)' conversation into {long_memory_dir()} in the background")
        if long_memory_dir().exists():
            left_out, unused = write_index()
            if left_out:
                notes.append(
                    f"memory: {left_out} older topics are not in the start index (it holds the newest, at most {MEMORY_INDEX_LINES}, that fit the context budget): "
                    "`bin/hw memory search <words>`"
                )
            if unused:
                notes.append(
                    f"memory: {unused} topic(s) unused for {MEMORY_FORGET_AFTER_FOLDS} folds are not in the start index "
                    "(still found with `bin/hw memory search <words>`)"
                )
        if (waiting := lessons_waiting_file()).exists():
            notes.append(
                f"memory: {len(waiting.read_text().splitlines())} lesson(s) wait for room in the context budget in {waiting}; "
                "`bin/hw tidy` frees room, the next fold adds them"
            )
    if (own := short_memory_file()) and own.exists():
        notes.append(f"this session's conversation so far (short-term memory): {own}. Read it when your context was compacted.")
    if hwlib.settings().get("setup_pending") and conn.execute("SELECT 1 FROM tasks LIMIT 1").fetchone():
        notes.append(SETUP_PENDING)  # from the first task on, until onboarding runs `setup-done`
    if deny_note := deny_tools_line():
        notes.append(deny_note)
    lock = read_lock()
    out = [
        f"assistant name: {hwlib.assistant_name()}",
        f"Herdwright home {HW_HOME} · profile {PROFILE_DIR}",
        f"runtime: {runtime}" + (f" · session {record['session']} · guard proven live at {record['started_at']}" if record else ""),
        f"lock: {'held by this session' if holds_lock() else describe(lock) if lock else 'none'}",
    ]
    chosen, cap = model_choice(runtime), runtime_config(runtime).get("max_running")
    out.append(
        "workers: "
        + (", ".join(f"{key} {value}" for key, value in chosen.items()) or NOTHING_SET[runtime])
        + (f" · at most {cap} sessions open" if cap is not None else " · no session limit")
        + " (change: bin/hw configure)"
    )
    if per_step := step_choices(runtime):
        out.append("per step: " + " · ".join(f"{step} {choice}" for step, choice in per_step))
    if hwlib.plan_approval():
        out.append("plan approval: on (a build waits for the user's approval of its plan)")
    if hwlib.team_mode_on():
        out.append(team_digest_line())
    watcher = watcher_alive()
    running = conn.execute("SELECT COUNT(*) FROM sessions WHERE status IN ('running','waiting_user')").fetchone()[0]
    if record and holds_lock():  # OpenCode has no Stop hook to re-arm a watcher after each turn: one long-lived watcher
        started = None if watcher else arm_watcher()
        out.append(
            f"watcher: alive, pid {watcher}"
            if watcher
            else f"watcher: was NOT RUNNING; started now, pid {started}"
            if started
            else f"watcher: NOT RUNNING and it did not start: read {PROFILE_DIR / '.cache' / 'watch.log'}"
        )
    else:
        out.append(
            f"watcher: {'alive, pid ' + str(watcher) if watcher else 'NOT RUNNING' + ('; the Stop hook arms it at the end of this turn' if running and runtime == 'claude' else '')}"
        )
    if holds_lock():  # the active Herdwright starts the board, as it does the watcher
        out.append(board_line())
    out.append(context_line())
    files = [p for p in start_reading() if p.exists()]
    loaded = files if record else [p for p in files if from_hook and start_file_text(p)]
    if loaded:
        out.append(("already in your instructions: " if record else "in your context from this session start: ") + ", ".join(map(str, loaded)))
    if len(loaded) < len(files):
        out.append("read now: " + ", ".join(str(p) for p in files if p not in loaded))
    out += notes + render_brief(conn)
    if holds_lock():  # read-only sessions only report what the DB says
        out += script_findings("sessions out of step with the DB (hw-crew)", "hw-crew", "reconcile", "--only", "live")
        out += script_findings("core commits not on main yet (hw-core-sync)", "hw-core-sync", "--check")
        out += script_findings("git guard (hw-guard)", "hw-guard", "audit")
    pending = [f"  [E{e['id']}] {e['ts']} {e['text'].splitlines()[0][:160]}" for e in queue_pending()]
    if pending:
        retire = "handle them; the Stop hook retires each once a turn that read it ends" if runtime == "claude" else "handle, then `bin/hw ack E<id>…`"
        out += [f"Un-acked wake events ({retire}):", *capped(pending)]
    conn.close()
    print("\n".join(out))


def cmd_help(args):
    print(__doc__)
    print(
        """Commands
  task add title=... [ticket=] [worktype=] [description=] [status=] [size=normal|small] [token_cap=]
  task set <T> key=value...          (title ticket worktype description status size token_cap); size: a normal task
                                     runs plan, build, qa, review; the build of a small one writes its own plan.
                                     token_cap=<n>|<n>k|<n>M|<n>G|off: tokens (all four kinds) the task may use; at
                                     the cap the watcher stops its workers at their step's end and asks the user
  plan check <T> [repo=<repo>] [ok]  the task's plan, read mechanically, with its test sections to compare with the
                                     brief; `ok` records Herdwright's check: a build of a normal task waits for it
  plan approve <T> [repo=<repo>] "<words>"   the user's approval of the plan, needed only when they switched it on
                                     (`configure --plan-approval on`). repo= when the task has a plan per repository
  task show <T> | task list [--all]
  ready <T>                          the message for the user on a finished task, from its records: what changed, how
                                     QA proved it, what review found, the lines most worth their eyes; first its
                                     token total and expected tokens
  log <T|-> <text...> [kind=note]
  q add <T|-> <question...> [session=S] | q answer <Q> [--herdwright] <answer...> | q list (first lines) | q show <Q> (whole)
  next                               the oldest item that needs the user, as the app's blocks (`relay` skill)
  brief <T> repo= base= branch= [hat=analyst] [force]
                                     scaffold the brief from the task, projects.json, repo notes and plan
                                     block; leaves <FILL: …> for the model, which spawn refuses. hat=analyst: the
                                     analyst brief (templates/brief-analyst.md: report and evidence folder, no PR or QA)
  spawn <T> repo= base= branch= brief=<file> [name=<agent>] [from=<start-ref, default origin/<base>, or <base> without an origin>]
        [model=] [effort=] [kind=]   model/effort come from the runtime's config file (`configure`), else
                                     Claude Code's own default applies; kind (default: the task's worktype) picks the
                                     effort by claude.json effort_by_kind; beyond max_running the task is queued (exit 75):
                                     it starts by itself when a slot frees (see `queue`). A task's first spawn
                                     prints its expected tokens (past tasks of its size) before the JSON line
        [hat=plan|build|review|qa|analyst]  the hat the session wears (default build); refused for a second writer
                                     on a worktree, a build of a normal task before its plan is written and checked, a
                                     review/qa before the build's plan is done, or an analyst whose brief has no report
                                     and evidence folder inside the profile
        [runtime=claude|opencode]    the install's runtime by default (`runtime`); opencode takes model and variant
                                     from config/opencode.json (model= overrides), no effort=
  queue list                         spawns waiting for a slot, in start order: moved ones (latest move first),
                                     then tasks with a ticket, then the rest; queue order within each
  queue first <T> [hat=]             move the task's waits (all its hats, or that one) to the head
  queue drop <T> [hat=]              drop a wait so it never starts (hat= needed when several hats wait)
  session list | session set <S|agent> key=value... (status pr_url claude_session_id pane_id workspace_id base brief)
  close <S|agent> [keep-worktree] [keep-scratch] [force] [force-unfinished]
                                     (external sessions are only untracked; the landed-work test below
                                     must pass before the worktree is removed; the session's scratch
                                     folder is removed too unless it holds unique work; a hat session
                                     that reported DONE waits for its `hw-employee finish`)
  landed <S|agent>                   landed-work test: pushed, nothing uncommitted, PR merged/closed, plan
                                     complete, no open questions; prints exactly what blocks closing
  prompt <S|agent> [--redirect] <text | --file F>
                                     the way to prompt a worker: refused while it is `working` unless --redirect,
                                     and while it or its task has an open question (record the answer with `relay`)
  relay <Q> "<answer>" [<Q> "<answer>" …] [--redirect] [--herdwright]
                                     the user's answers in one step: prompt each worker verbatim, record the answers,
                                     note them in the session's brief. A working worker is not prompted: it reads
                                     its answers (`hw-employee answers`), or the watcher prompts it once it is idle.
                                     --herdwright: Herdwright's own answer, noted and sent as Herdwright's
  relay-post <S|agent> <words-file> --action "<exact action>" [--redirect] [--print]
                                     relay the user's OK to post: their words verbatim + the exact action
  gate check <sha|branch> [dir]      exit 1 unless the commit's code (profile/, plan files aside) has a clean review and qa by non-authors (read-only)
  merge <branch> [dir] [--override "<reason>"]
                                     `git merge --no-ff` only past the gate; --override is the user's call, logged
  adopt <pane-id> <T> [repo=]        track a session Herdwright didn't start (user's own)
  memory show <topic> | memory search <words> | memory fold <file>
                                     the coordinator's long-term memory (profile/memory/, its index.md loaded at
                                     start); search: ranked, over every topic; fold: one earlier session's short-term
                                     file, which start runs. A topic unused for many folds leaves the index (still
                                     found by search); show and search count as use
  hook arm | stop-guard | turn-start Claude hooks (.claude/settings.json): tokenless watcher re-arm, a turn-end
                                     guard and a turn-start mark; act only in the session holding the lock
  hook session-start [manual] [n]    Claude hook of a session's start: runs `start` itself; with n it prints the
                                     n-th start-of-session file, with manual n the manual's n-th part. Nothing in a
                                     worker session
  ack <E-id>... | ack --all          retire handled watcher events (Claude Code: the Stop hook retires those a turn
                                     read); un-acked ones are shown again (up to 3 times) and always by `start`
  closed-work-check                  the once-a-day look at closed sessions' worktrees (`start` and the watcher start
                                     it in the background): unlanded work found there becomes one wake event
  watch [interval-seconds] [--once | --daemon]
                                     run under Monitor, or `watch --once` as a background shell: exits after the first
                                     event(s). --daemon (OpenCode; `start` runs it): long-lived, wakes the coordinator's
                                     session through its server for each event and keeps the receipt
  doctor [--quiet]                   check the always-loaded context budget (2500 words; context_budget_words in
                                     config/settings.json); exits 1 when over. The pre-commit hook runs it
  tidy | tidy apply <n> ...          numbered proposals to drop duplicate lines, always-loaded lines citing a
                                     Herdwright file or test and stale "as of" facts from profile.md, lessons.md
                                     and knowledge/; changes nothing. apply: drops only the items named,
                                     refused if a file changed since the proposal, for a stale item (rewrite
                                     it by hand) and for two items that drop every copy of a line
  status [--full | --brief]          one line per open task and the open questions' first lines; --full: every
                                     session, plan and event (as STATUS.md, which the lock holder regenerates);
                                     --brief: only what needs attention
  repo add <name> path=<git repo> base=<branch>
                                     record a repo a task names (config/projects.json); the first one puts
                                     worktrees in .worktrees beside it, unless a folder is set
  repo worktrees --set <path>        where every repo's worktrees go
  setup-done                         onboarding's last step: ends the SETUP PENDING reminder `first-run` began
  first-run <name>                   a new user's profile without the interview: branch profile/<name> from main,
                                     a minimal profile on it, committed and not pushed (`start` says when)
  start [--take-over]                (session start: claim the lock, print one bounded digest; under OpenCode only
                                     in a session opened by `coordinator`)
  board serve                        the board's server, which `start` starts (one per profile) and whose link it
                                     prints: a page on 127.0.0.1 (port 8378, or `board_port` in config/settings.json)
  coordinator                        OpenCode only: open Herdwright's own session with its config, guard plugin and a canary
                                     that proves the guard (Claude Code: start `claude` in Herdwright's home)
  runtime [--choose [claude|opencode]]
                                     the runtime this install uses (`runtime` in config/settings.json); --choose
                                     (hw-setup) stores it, asking in a terminal when both or neither are installed
  compaction-level                   the context size, in tokens, at which the coordinator's session is compacted
                                     (`coordinator_compact_tokens` in config/settings.json; 100000 when absent, 0: never)
  configure [--step S | --level junior|mid|senior] [--model M] [--effort E | --variant V] [--max-sessions N] [--plan-approval on|off]
            [--team-mode on|off] [--token-cap on|off] [--clear <key>]…
                                     show, set or clear the model, its effort (Claude Code) or variant (OpenCode) and
                                     the number of sessions open at once. Nothing is shipped: what is not set is
                                     not passed (Claude Code's own default applies; OpenCode needs a model).
                                     --step plan|build|qa|review|coordinator: that step's own model and effort or
                                     variant (the coordinator's from its next start). --level: what a seniority
                                     level sets, which a teammate with no choice of their own follows.
                                     --plan-approval on: a build
                                     waits for the user's approval of its plan. --team-mode on: each step of a
                                     new task goes to a free teammate (`team`). --token-cap off: every task's
                                     token cap lifted at once; on: each task's own cap holds again
  team list | check | pick T<id> <hat> | pin T<id> <hat> <name> | unpin T<id> <hat>
                                     the team (profile/team/<name>.md): who is in it and each file that is not valid;
                                     who would take a step now and why (starts nothing); give a step to one teammate
  team propose | add | edit <name> | remove <name> | rehire <name> | fold <name>
                                     hire: a name and a colour to start from; add, change, remove (the memory is
                                     archived) and bring back a teammate; fold her waiting lines into topics
  chat show T<id> [--json] | say T<id> "<text>"
                                     the team chat of a team task: its post and replies, oldest first; the
                                     coordinator says one line (no chat for a task that began without team mode)
  name [--set <name> | --ask]        what the assistant is called (`assistant_name` in config/settings.json;
                                     "Herdwright" when it is not set); --ask (hw-setup) asks for it in a terminal
  runner start                       start herdr's server unless one runs, detached (the desktop app runs it); exit
                                     1 it did not come up, 3 herdr is not installed
  paths                              (Herdwright home, profile dir, DB/STATUS/config/briefs locations)
  lock status | lock acquire [--take-over] | lock release
                                     one active Herdwright per profile; without the lock only
                                     status, list, show, paths and lock work
Task states:    """
        + ", ".join(TASK_STATES)
        + """
Session states: """
        + ", ".join(SESSION_STATES)
    )
