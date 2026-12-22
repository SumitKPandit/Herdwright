# bin/hw part: team. It runs inside bin/hw's own namespace (see PARTS there), not as a module of its own.
TEAM_USAGE = (
    "usage: hw team list [--json] | check | pick T<id> <hat> | pin T<id> <hat> <name> | unpin T<id> <hat> | pins [--json] | propose [--json] [--not <name>]… | "
    "add --name N --colour #rrggbb --seniority S --roles R [--model M] [--effort E] [--traits T] [--face N] [--face-image FILE] | "
    "edit <name> [--name N] [--colour #rrggbb] [--roles R] [--seniority S] [--skills A,B | --clear skills] [--model M | --clear model] [--effort E | --clear effort] | "
    "    [--traits T | --clear traits] [--face N | --clear face] [--face-image FILE | --clear face-image] | "
    "remove <name> | rehire <name> | fold <name>"
)
EDIT_FLAGS = {
    "--name": "name",
    "--colour": "colour",
    "--roles": "roles",
    "--seniority": "seniority",
    "--skills": "skills",
    "--model": "model",
    "--effort": "effort",
    "--traits": "traits",
    "--face": "face",
}
CLEARABLE = ("model", "effort", "skills", "traits", "face", "face-image")


def cmd_team(args):
    """team list [--json] — the teammates (profile/team/<name>.md) and each file that is not valid; --json prints them as one
    JSON object for a program (the desktop app's Settings page).
    team check — exit 1 naming each file that cannot be used and why.
    team pick T<id> <hat> — who would be given that step now, and why; starts nothing, writes nothing.
    team pin T<id> <hat> <name> | unpin T<id> <hat> — give a step to one teammate (kept unless the rule forbids it).
    team pins [--json] — the pins that hold on open tasks while team mode is on, each with what it does now (ready, waits or refused, and why); writes nothing.
    team propose [--json] [--not <name>]… — a name of the built-in list and a colour for the next teammate; writes nothing.
    team add | edit <name> | remove <name> | rehire <name> — write the team: a teammate with no model or effort of their own
    follows their seniority level (`configure --level`); remove lets a teammate finish the step they are on, then archives
    their file and memory in team/.archive/<name>/; rehire brings them back.
    team fold <name> — fold a teammate's waiting lines (learnings.md) into topic files with the model (T506); the next step
    started for a teammate does it by itself when 5 lines wait. Each write is one sentence, or `hw: <why>` and
    exit 1 with nothing changed. The slug (the file's name) comes from the name, never from the caller."""
    if args[:1] == ["list"] and args[1:] in ([], ["--json"]):
        return team_list(as_json=bool(args[1:]))
    if args[:1] == ["check"] and len(args) == 1:
        return team_check()
    if args[:1] == ["pick"] and len(args) == 3:
        return team_pick(task_number(args[1]), args[2])
    if args[:1] == ["pin"] and len(args) == 4:
        return team_pin(task_number(args[1]), args[2], args[3])
    if args[:1] == ["unpin"] and len(args) == 3:
        return team_pin(task_number(args[1]), args[2], hwteam.NO_PIN)
    if args[:1] == ["pins"] and args[1:] in ([], ["--json"]):
        return team_pins(as_json=bool(args[1:]))
    if args[:1] == ["propose"]:
        return team_propose(args[1:])
    if args[:1] == ["add"]:
        return team_add(args[1:])
    if args[:1] == ["edit"] and len(args) > 1:
        return team_edit(args[1], args[2:])
    if args[:1] == ["remove"] and len(args) == 2:
        return team_remove(args[1])
    if args[:1] == ["rehire"] and len(args) == 2:
        return team_rehire(args[1])
    if args[:1] == ["fold"] and len(args) == 2:
        return team_fold(args[1])
    die(TEAM_USAGE)


def level_choice(runtime, mate, tolerant=False):
    """(model, effort) the seniority level of `mate` sets, None for each it does not (an OpenCode variant is its effort).
    A value the runtime refuses ends the command, or with `tolerant` (the JSON list) is returned for the page to show."""
    own = level_own_read(runtime, mate.seniority)[0] if tolerant else level_own_choice(runtime, mate.seniority)
    return own.get("model"), own.get(MODEL_CONFIG[runtime][1][1])


def open_steps(conn, slug):
    """The `{"task", "hat"}` of each session of `slug` that is not closed or failed: what keeps them busy."""
    ended = ",".join("?" * len(hwteam.ENDED_SESSION))
    rows = conn.execute(f"SELECT task_id, hat FROM sessions WHERE teammate=? AND status NOT IN ({ended}) ORDER BY id", (slug, *hwteam.ENDED_SESSION))
    return [{"task": r["task_id"], "hat": r["hat"]} for r in rows]


def team_list(as_json=False):
    runtime = install_runtime()
    problems = hwteam.check_team(PROFILE_DIR, runtime)
    team = [mate for mate in hwteam.read_team(PROFILE_DIR) if f"{mate.slug}.md" not in dict(problems)]
    former = hwroster.former_teammates(PROFILE_DIR)
    levels = {m.slug: level_choice(runtime, m, tolerant=as_json) for m in team}
    if as_json:
        conn = db() if team else None  # nobody to ask about: read only files, as before
        spent = tokens_this_month(conn) if conn else {}
        mates = [
            {
                "slug": m.slug,
                "name": m.name,
                "colour": m.colour,
                "seniority": m.seniority,
                "roles": sorted(m.roles),
                "status": m.status,
                "model": m.model or None,
                "effort": m.effort or None,
                "open_steps": open_steps(conn, m.slug),
                "last_active": m.status == "active" and not any(o.status == "active" for o in team if o is not m),
                "level_model": levels[m.slug][0],
                "level_effort": levels[m.slug][1],
                "skills": list(m.skills),
                "tokens_this_month": spent.get(m.slug),
                "traits": list(m.traits),
                **hwface.faces_of(PROFILE_DIR, m),
                "card_by_hand": bool(m.voice_card) and not m.traits,
            }
            for m in team
        ]
        gone = [{"slug": m.slug, "name": m.name, "colour": m.colour, "seniority": m.seniority} for m in former]
        listed = {
            "teammates": mates,
            "problems": [{"file": name, "problem": problem} for name, problem in problems],
            "level_problems": level_problems(runtime),
        }
        return print(
            json.dumps(
                listed
                | {
                    "former": gone,
                    "roles": list(emp.hat_names()),
                    "all_roles_word": hwteam.ALL_ROLES,
                    "user_skills": emp.user_level_skills(),
                    "trait_names": list(hwvoice.TRAITS),
                    "max_traits": hwvoice.MAX_TRAITS,
                }
            )
        )
    if not team and not problems and not former:
        return print("no team: a teammate is one file, profile/team/<name>.md (docs/reference.md has the template)")
    spent = tokens_this_month(db()) if team else {}
    for mate in team:
        roles = "all roles" if mate.roles == set(emp.hat_names()) else "roles " + ", ".join(sorted(mate.roles))
        own_or_level = lambda own, level: own or (f"{level} ({mate.seniority})" if level else "default")  # noqa: E731
        print(
            f"{mate.slug}  {mate.name} · {mate.seniority} · {roles} · {mate.status} · "
            f"model {own_or_level(mate.model, levels[mate.slug][0])} · effort {own_or_level(mate.effort, levels[mate.slug][1])} · "
            f"this month {fmt_usage(spent[mate.slug]) if mate.slug in spent else 'no tokens counted'}"
        )
    for name, problem in problems:
        print(f"{name}: not valid: {problem}")
    for mate in former:
        print(f"former: {mate.slug}  {mate.name} · {mate.seniority} · `bin/hw team rehire {mate.slug}` brings them back with their memory")


def team_flags(args, flags, repeated=()):
    """{flag: value} from `--flag value` pairs of `flags`; a flag of `repeated` gives its list. The usage ends the command
    on anything else: an unknown flag, a flag with no value, a flag twice."""
    found, rest = {}, list(args)
    while rest:
        flag = rest.pop(0)
        if flag not in flags or not rest or (flag in found and flag not in repeated):
            die(TEAM_USAGE)
        found[flag] = [*found.get(flag, []), rest.pop(0)] if flag in repeated else rest.pop(0)
    return found


def roster_write(write):
    """The result of `write()`, or the command ends with the sentence of what stopped it (nothing was changed)."""
    require_profile()
    try:
        return write()
    except hwroster.RosterError as e:
        die(str(e))


def model_word(runtime, key, value):
    if problem := model_problem(runtime, key, value):
        die(problem)
    return value


def team_propose(args):
    as_json = "--json" in args
    shown = team_flags([a for a in args if a != "--json"], {"--not"}, repeated={"--not"}).get("--not", [])
    proposal = hwroster.propose(PROFILE_DIR, shown)
    print(json.dumps(proposal) if as_json else f"{proposal['name'] or 'no name left in the list: type one'} {proposal['colour']}")


def team_add(args):
    f = team_flags(args, {"--name", "--colour", "--seniority", "--roles", "--model", "--effort", "--traits", "--face", "--face-image"})
    if {"--name", "--colour", "--seniority", "--roles"} - set(f):
        die(TEAM_USAGE)
    runtime = install_runtime()
    model = model_word(runtime, "model", f["--model"]) if "--model" in f else ""
    mate = roster_write(
        lambda: hwroster.hire(
            PROFILE_DIR,
            runtime,
            f["--name"],
            f["--colour"],
            f["--seniority"],
            f["--roles"],
            model,
            f.get("--effort", ""),
            traits=f.get("--traits"),
            face=f.get("--face"),
            picture=hwroster.read_picture(f["--face-image"]) if "--face-image" in f else None,
        )
    )
    print(f"{mate.name} joined the team ({mate.seniority}); their memory folder is team/{mate.slug}/")


def team_edit(slug, args):
    f = team_flags(args, {*EDIT_FLAGS, "--face-image", "--clear"}, repeated={"--clear"})
    changes = {EDIT_FLAGS[flag]: value for flag, value in f.items() if flag in EDIT_FLAGS}
    cleared = f.get("--clear", [])
    for key in cleared:
        if key not in CLEARABLE:
            die(f"--clear takes {', '.join(CLEARABLE)}, not '{key}'")
        if key in changes or (key == "face-image" and "--face-image" in f):
            die(f"{key} is given twice in one command: say once whether to set it or to clear it")
    changes |= {key: None for key in cleared if key != "face-image"}
    if not changes and "--face-image" not in f and "face-image" not in cleared:
        die(TEAM_USAGE)
    runtime = install_runtime()
    if changes.get("model"):
        model_word(runtime, "model", changes["model"])
    roster_write(
        lambda: hwroster.amend(
            PROFILE_DIR,
            runtime,
            slug,
            changes,
            hwroster.read_picture(f["--face-image"]) if "--face-image" in f else None,
            drop_picture="face-image" in cleared,
        )
    )
    changed = [*changes, *(["face-image"] if "--face-image" in f or "face-image" in cleared else [])]
    print(f"{slug} changed: {', '.join(changed)}")


def team_remove(slug):
    print(roster_write(lambda: hwroster.let_go(PROFILE_DIR, slug, open_steps(db(), slug))))


def team_rehire(slug):
    mate = roster_write(lambda: hwroster.rehire(PROFILE_DIR, slug))
    print(f"{mate.name} is back on the team, with their memory")


def team_sweep(conn):
    """Archive each teammate who is leaving and whose last session just closed (`close` runs this): the one place a step ends."""
    ended = ",".join("?" * len(hwteam.ENDED_SESSION))
    busy = {r[0] for r in conn.execute(f"SELECT DISTINCT teammate FROM sessions WHERE teammate IS NOT NULL AND status NOT IN ({ended})", hwteam.ENDED_SESSION)}
    try:
        for name in hwroster.sweep(PROFILE_DIR, busy):
            print(f"  {name} has left the team: their memory is archived")
    except hwroster.RosterError as e:
        print(f"note: {e}; `bin/hw team remove <name>` tries again")


def team_check():
    problems = hwteam.check_team(PROFILE_DIR, install_runtime())
    for name, problem in problems:
        print(f"{name}: {problem}")
    if problems:
        sys.exit(1)
    print(f"team ok: {len(hwteam.read_team(PROFILE_DIR))} teammate(s)")


def team_digest_line():
    """The one line `start` adds while team mode is on: who is in the team and how the user gives a step to one of them."""
    names = ", ".join(mate.name for mate in hwteam.read_team(PROFILE_DIR)) or "no teammate file yet (`bin/hw team list`)"
    return f"team mode on: {names} · give a step to one: bin/hw team pin T<id> <hat> <name> (unpin to take it back)"


def parked_session_ids(conn):
    """The ids of the sessions waiting on the user or on Herdwright whose teammate is free of them: unless herdr shows the
    pane working (it asked and carried on: running_count's rule)."""
    rows = conn.execute("SELECT id, pane_id FROM sessions WHERE teammate IS NOT NULL AND status='waiting_user'").fetchall()
    live = live_agents() if rows else {}
    return {r["id"] for r in rows if (live.get(r["pane_id"]) or {}).get("agent_status") != "working"}


def team_facts(conn, tid):
    """(every teammate session, the task's pins): what the picking rule is given; a parked session reports `parked`."""
    parked = parked_session_ids(conn)
    history = [dict(r) for r in conn.execute("SELECT id, teammate, task_id, hat, status, updated_at FROM sessions WHERE teammate IS NOT NULL")]
    for h in history:
        h["status"] = hwteam.PARKED_SESSION if h["id"] in parked else h["status"]
    pins = hwteam.current_pins([r["text"] for r in conn.execute("SELECT text FROM events WHERE task_id=? AND kind='pin' ORDER BY id", (tid,))])
    return history, pins


def teammate_on_other_step(conn, s):
    """Whether the teammate of session `s` has another step open that is not parked: an answer to `s` waits for it to close."""
    return hwconductor.on_other_step(conn, s["id"], s["teammate"], parked_session_ids(conn))


def pick_for(conn, tid, hat, pinned=None):
    """The Pick for the `hat` step of T<tid> now (`pinned`: this slug in the step's place, to test a pin before it is kept)."""
    history, pins = team_facts(conn, tid)
    return hwteam.pick_teammate(hwteam.read_team(PROFILE_DIR), history, tid, hat, pins | ({hat: pinned} if pinned else {}))


def require_hat(hat):
    if hat not in emp.hat_names():
        die(f"'{hat}' is not a hat: one of {', '.join(emp.hat_names())}")


def team_pin(tid, hat, slug):
    """Keep `slug` as the teammate of the `hat` step of T<tid> (or, with `-`, take the pin back), unless the rule forbids her."""
    require_hat(hat)
    conn = db()
    get_task(conn, tid)  # no coordinator lock: the app's Board pins from its own process (T509), as the roster commands write the team
    if slug != hwteam.NO_PIN and (pick := pick_for(conn, tid, hat, slug)).outcome == "refuse":
        die(f"refused: {pick.reason}")
    log_event(conn, tid, "pin", f"{hat}: {slug}")
    touch_task(conn, tid)
    conn.commit()
    print(f"T{tid} {hat}: " + ("no longer pinned" if slug == hwteam.NO_PIN else f"pinned to {slug}"))


def team_pins(as_json=False):
    pins = []
    if hwlib.team_mode_on():
        conn = db()
        pinned = conn.execute("SELECT DISTINCT task_id FROM events e JOIN tasks t ON t.id=e.task_id WHERE e.kind='pin' AND t.status NOT IN ('done','cancelled') ORDER BY task_id")
        for tid in [r["task_id"] for r in pinned]:
            for hat, slug in sorted(team_facts(conn, tid)[1].items()):
                pick = pick_for(conn, tid, hat)
                pins.append({"task": f"T{tid}", "hat": hat, "teammate": slug, "outcome": pick.outcome, "reason": pick.reason})
    if as_json:
        return print(json.dumps({"pins": pins}))
    for p in pins:
        print(f"{p['task']} {p['hat']}: {p['teammate']} ({p['outcome']}: {p['reason']})")
    if not pins:
        print("no pin holds")


def team_pick(tid, hat):
    require_hat(hat)
    conn = db()
    get_task(conn, tid)
    pick = pick_for(conn, tid, hat)
    print(
        f"T{tid} {hat}: "
        + {"pick": f"{pick.teammate} ({pick.reason})", "wait": f"waits: {pick.reason}", "refuse": f"refused: {pick.reason}"}[pick.outcome]
        + ("" if hwlib.team_mode_on() else " [team mode is off: nothing is picked at spawn]")
    )


def team_task(conn, tid, kv):
    """Whether this spawn is the team's: the task keeps the mode it started in (hwteam.is_team_task). `teammate=` on a
    task that started with workers is refused: she would be a stranger to it."""
    sessions = conn.execute("SELECT teammate, external FROM sessions WHERE task_id=? ORDER BY id", (tid,)).fetchall()
    team = hwteam.is_team_task(sessions, hwlib.team_mode_on())
    if "teammate" in kv and not team:
        die(f"refused: T{tid} started with workers, so teammate={kv['teammate']} does not apply: it finishes the way it started")
    return team


def require_teammate(conn, tid, hat, pinned, queue_args):
    """(the Teammate who takes the `hat` step of T<tid> now, why her), or the spawn ends: exit 75 when every teammate who
    could is busy (queued as a full house is: the conductor starts it when a session closes), exit 1 when none ever could."""
    pick = pick_for(conn, tid, hat, pinned)
    if pick.outcome == "refuse":
        die(f"refused: {pick.reason}")
    if pick.outcome == "wait":
        print(
            f"hw: queued: {pick.reason}. T{tid} {hat} {hwconductor.TEAM_WAIT}; the watcher starts it when a teammate's session closes (`bin/hw team list`).",
            file=sys.stderr,
        )
        log_event(conn, tid, "queued", hwconductor.queue_text(hat, queue_args))
        conn.commit()
        sys.exit(75)
    return next(m for m in hwteam.read_team(PROFILE_DIR) if m.slug == pick.teammate), pick.reason


def teammate_model(mate, runtime, model, effort, why):
    """(model, effort, why) of a session for `mate`, each of model and effort on its own: what her file sets, else what her
    seniority level sets (`configure --level`, read now, so a changed level moves everyone who follows it), else what the
    step's config gives."""
    if mate.effort and runtime == "opencode":
        die(f"{mate.slug}.md sets an effort: runtime=opencode takes no effort, its variant is set in config/opencode.json")
    for key, value in (("model", mate.model), ("effort", mate.effort)):
        if value and (problem := model_problem(runtime, key, value)):
            die(f"{mate.slug}.md: {problem}")
    level_model, level_effort = level_choice(runtime, mate)
    from_level = (level_model and not mate.model) or (level_effort and not mate.effort)
    places = [f"{mate.slug}.md"] * bool(mate.model or mate.effort) + [f"level {mate.seniority} in {MODEL_CONFIG[runtime][0].name}"] * bool(from_level)
    return (mate.model or level_model or model, mate.effort or level_effort or effort, ", ".join(places) or why)


def tokens_this_month(conn):
    """{teammate: {the four kinds, "total", "tasks"}} of the sessions each started this month, from the counts Herdwright
    already keeps (session_tokens). "tasks" is a row per task, her sessions of it added up, the task she started last first.
    A teammate with none counted is not in it."""
    spent = {}
    sessions = conn.execute(
        "SELECT s.*, t.title AS task_title FROM sessions s LEFT JOIN tasks t ON t.id = s.task_id WHERE s.teammate IS NOT NULL AND s.created_at LIKE ?",
        (now()[:7] + "%",),
    )
    for s in sessions:
        if not (used := session_tokens(s)):
            continue
        month = spent.setdefault(s["teammate"], {**dict.fromkeys(history.TOKEN_KEYS, 0), "total": 0, "tasks": {}})
        row = month["tasks"].setdefault(s["task_id"], {"task": s["task_id"], "title": s["task_title"], "tokens": 0, "started": ""})
        for key in history.TOKEN_KEYS:
            month[key] += used.get(key, 0)
            month["total"] += used.get(key, 0)
            row["tokens"] += used.get(key, 0)
        row["started"] = max(row["started"], s["created_at"])
    for month in spent.values():
        newest_first = sorted(month["tasks"].values(), key=lambda row: (row["started"], row["task"]), reverse=True)
        month["tasks"] = [{key: row[key] for key in ("task", "title", "tokens")} for row in newest_first]
    return spent
