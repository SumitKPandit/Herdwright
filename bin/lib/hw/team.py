# bin/hw part: team. It runs inside bin/hw's own namespace (see PARTS there), not as a module of its own.
TEAM_USAGE = "usage: hw team list [--json] | check | pick T<id> <hat> | pin T<id> <hat> <name> | unpin T<id> <hat>"


def cmd_team(args):
    """team list [--json] — the teammates (profile/team/<name>.md) and each file that is not valid; --json prints them as one
    JSON object for a program (the desktop app's Settings page).
    team check — exit 1 naming each file that cannot be used and why.
    team pick T<id> <hat> — who would be given that step now, and why; starts nothing, writes nothing.
    team pin T<id> <hat> <name> | unpin T<id> <hat> — give a step to one teammate (kept unless the rule forbids it)."""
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
    die(TEAM_USAGE)


def team_list(as_json=False):
    problems = hwteam.check_team(PROFILE_DIR, install_runtime())
    team = [mate for mate in hwteam.read_team(PROFILE_DIR) if f"{mate.slug}.md" not in dict(problems)]
    if as_json:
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
                "skills": list(m.skills),
            }
            for m in team
        ]
        return print(json.dumps({"teammates": mates, "problems": [{"file": name, "problem": problem} for name, problem in problems]}))
    if not team and not problems:
        return print("no team: a teammate is one file, profile/team/<name>.md (docs/reference.md has the template)")
    spent = tokens_this_month(db()) if team else {}
    for mate in team:
        roles = "all roles" if mate.roles == set(emp.hat_names()) else "roles " + ", ".join(sorted(mate.roles))
        print(
            f"{mate.slug}  {mate.name} · {mate.seniority} · {roles} · {mate.status} · "
            f"model {mate.model or 'default'} · effort {mate.effort or 'default'} · "
            f"this month {fmt_usage(spent[mate.slug]) if mate.slug in spent else 'no tokens counted'}"
        )
    for name, problem in problems:
        print(f"{name}: not valid: {problem}")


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


def team_facts(conn, tid):
    """(every teammate session, the task's pins): what the picking rule is given."""
    history = [dict(r) for r in conn.execute("SELECT teammate, task_id, hat, status, updated_at FROM sessions WHERE teammate IS NOT NULL")]
    pins = hwteam.current_pins([r["text"] for r in conn.execute("SELECT text FROM events WHERE task_id=? AND kind='pin' ORDER BY id", (tid,))])
    return history, pins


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
    require_lock()
    get_task(conn, tid)
    if slug != hwteam.NO_PIN and (pick := pick_for(conn, tid, hat, slug)).outcome == "refuse":
        die(f"refused: {pick.reason}")
    log_event(conn, tid, "pin", f"{hat}: {slug}")
    touch_task(conn, tid)
    conn.commit()
    print(f"T{tid} {hat}: " + ("no longer pinned" if slug == hwteam.NO_PIN else f"pinned to {slug}"))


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
    """(model, effort, why) of a session for `mate`: what her file sets, else what the step's config gives."""
    if mate.effort and runtime == "opencode":
        die(f"{mate.slug}.md sets an effort: runtime=opencode takes no effort, its variant is set in config/opencode.json")
    for key, value in (("model", mate.model), ("effort", mate.effort)):
        if value and (problem := model_problem(runtime, key, value)):
            die(f"{mate.slug}.md: {problem}")
    return (mate.model or model, mate.effort or effort, f"{mate.slug}.md" if mate.model or mate.effort else why)


def tokens_this_month(conn):
    """{teammate: tokens} of the sessions each started this month, from the counts Herdwright already keeps (session_tokens);
    a teammate with none counted is not in it."""
    spent = {}
    for s in conn.execute("SELECT * FROM sessions WHERE teammate IS NOT NULL AND created_at LIKE ?", (now()[:7] + "%",)):
        if used := session_tokens(s):
            total = spent.setdefault(s["teammate"], dict.fromkeys(history.TOKEN_KEYS, 0))
            for key in history.TOKEN_KEYS:
                total[key] += used.get(key, 0)
    return spent
