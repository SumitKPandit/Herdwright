# bin/hw part: restore. It runs inside bin/hw's own namespace (see PARTS there), not as a module of its own.
# A worker brought back after herdr, the terminal or the Mac restarts (T533). Its pane keeps its id and folder but gets
# a new terminal, and loses every launch flag and environment variable. Spawn tells herdr to resume nothing by itself,
# and whoever looks first (the watcher, `start`) starts the worker again as spawn did; nothing prompts it before.


def session_runtime(s):
    return hwagents.of_session(s["claude_session_id"]).KEY


def was_restored(s, pane):
    """Whether session `s`'s pane (`pane`: pane_record's) is in a terminal that is not the one its agent was confirmed
    in. A pane in another folder is not the session's any more (herdr gave the id to something else): left alone."""
    return (
        not s["external"]
        and s["status"] in ("running", "waiting_user", "finished")
        and isinstance(pane, dict)
        and pane.get("terminal_id") not in (None, s["terminal_id"])
        and os.path.realpath(pane.get("cwd") or "") == os.path.realpath(s["worktree"])
    )


def kit_running(s):
    """True when the process in the session's pane is its agent as spawn starts it, False when it is not (a bare resume,
    a shell), None when herdr cannot tell. The runtime's adapter knows its own (runs_kit)."""
    r = hwrunner.pane_bounded("process-info", "--pane", s["pane_id"])
    try:
        argvs = [p.get("argv") or [] for p in json.loads(r.stdout)["result"]["process_info"]["foreground_processes"]]
    except (ValueError, KeyError, TypeError, AttributeError):
        return None
    return hwagents.AGENTS[session_runtime(s)].runs_kit(argvs, hats_folder(), s["agent"], s["claude_session_id"])


def restore_problem(s):
    """Why session `s` must not be prompted now because of a restart, or None."""
    if was_restored(s, pane_record(s["pane_id"])) and not kit_running(s):
        return f"refused: S{s['id']} was brought back by a restart without its kit and is not restarted yet; the watcher or `bin/hw start` restarts it"
    return None


def resume_nothing(pane_id, runtime, session):
    """Tell herdr to resume nothing by itself in this pane after a restart: it would start the agent without its rules,
    hooks, permission mode, model or HW_SESSION. Returns the pane's terminal id, or None when herdr does not say."""
    if problem := hwrunner.report_resume(pane_id, runtime, session, ["true"]):
        print(f"herdr was not told to resume nothing in pane {pane_id} ({problem}): after a restart the worker is stopped and restarted")
    pane = pane_record(pane_id)
    return pane.get("terminal_id") if isinstance(pane, dict) else None


def pane_says(pane_id):
    """The last two lines on the pane's screen (an agent that quit leaves its reason above the shell's prompt), or ""."""
    screen = hwrunner.pane_bounded("read", pane_id, "--source", "recent-unwrapped", "--lines", "20").stdout
    return " / ".join([line.strip() for line in screen.splitlines() if line.strip()][-2:])


def start_again(conn, s, workspaces):
    """Start session `s`'s agent as spawn did, on the same conversation, in a new workspace (appended to `workspaces`),
    and close the restored one. Returns "" or why it did not start."""
    session, runtime = s["claude_session_id"], session_runtime(s)
    if not session:
        return "no conversation is recorded for it"
    hat = s["hat"] or "build"
    paths = analyst_brief_paths(Path(s["brief"]))[0] if hat == hwlib.ANALYST_HAT else None
    plan = Path(s["plan"]) if s["plan"] else None
    kit, env = hat_kit(hat, s["id"], s["agent"], Path(s["worktree"]), runtime, s["scratch"], paths, plan, Path(s["brief"]), s["repo"])
    workspace, pane_id = create_workspace(get_task(conn, s["task_id"]), s["repo"], s["worktree"], env)
    workspaces.append(workspace)
    # terminal_id NULL, committed before the start: a process killed half way leaves a session that is restarted again
    conn.execute("UPDATE sessions SET workspace_id=?, pane_id=?, terminal_id=NULL, updated_at=? WHERE id=?", (workspace, pane_id, now(), s["id"]))
    conn.commit()
    hwrunner.close_workspace(workspaces[0])  # herdr keeps the old agent's name on it
    adapter = hwagents.AGENTS[runtime]
    if adapter.start:
        _, failure = adapter.start(s["agent"], pane_id, s["worktree"], kit, s["model"], s["effort"], session, die=die)
    else:
        launch = adapter.launch(s["agent"], s["model"], s["effort"], kit, session, resume=True)
        _, _, failure = start_typed_agent(adapter, s["agent"], pane_id, launch)
    if not failure:
        time.sleep(RESTART_SETTLE_SECONDS)
    running = kit_running(dict(s) | {"pane_id": pane_id})
    # the pane is closed on a failure, so what it shows is kept here; a failed start of its own server says why itself
    if (failure and not adapter.start) or (not failure and running is False):
        why = (failure or "the agent quit right after its start").split("\n")[0].split(" Inspect with")[0]
        says = pane_says(pane_id)
        return f"{why}; its pane shows: {says}" if says else why
    if not failure:
        terminal = resume_nothing(pane_id, runtime, session)
        conn.execute("UPDATE sessions SET terminal_id=? WHERE id=?", (terminal if running else None, s["id"]))  # NULL: looked at again
        conn.commit()
    return failure


def restart_with_kit(conn, s):
    """start_again, leaving nothing of the session running when it fails. Returns "" or why, in one line."""
    workspaces = [s["workspace_id"]]
    try:
        problem = start_again(conn, s, workspaces)
    except (Exception, SystemExit) as e:  # herdr_json ends with `die`
        problem = "herdr refused (its reason is printed above)" if isinstance(e, SystemExit) else f"{type(e).__name__}: {e}"
    if problem:
        hwrunner.close_workspace(workspaces[-1])
    return problem.strip().split("\n")[0]


def restore_sessions(conn, tell=lambda session, problem: None):
    """Start every restored worker again with its kit, one process at a time (the watcher and `start` may both ask).
    `tell` is called for each one started or not, before the commit that records it: what it adds is saved with it.
    Returns ([(session row, "" or why it was not restarted)], the ids of sessions nothing may look at or prompt yet)."""
    done, held = [], set()
    for row in conn.execute("SELECT * FROM sessions WHERE status IN ('running','waiting_user','finished')").fetchall():
        try:
            if not was_restored(row, pane_record(row["pane_id"])):
                continue
            path = PROFILE_DIR / ".cache" / "restore.lock"
            path.parent.mkdir(parents=True, exist_ok=True)
            with open(path, "a") as lock:
                fcntl.flock(lock, fcntl.LOCK_EX)
                s = conn.execute("SELECT * FROM sessions WHERE id=?", (row["id"],)).fetchone()  # another may have just restarted it
                pane = pane_record(s["pane_id"])
                if not was_restored(s, pane):
                    continue
                running = kit_running(s)
                if running:  # a live handoff, a session from before terminals were recorded, or a restart cut short
                    terminal = resume_nothing(s["pane_id"], session_runtime(s), s["claude_session_id"])  # herdr may not know yet
                    conn.execute("UPDATE sessions SET terminal_id=? WHERE id=?", (terminal, s["id"]))
                elif running is None:
                    held.add(s["id"])
                else:
                    # a wait nobody has read yet was the dead process's: the run it waited on died with it
                    conn.execute("UPDATE reports SET read_at=? WHERE session_id=? AND kind='waiting' AND read_at IS NULL", (now(), s["id"]))
                    problem = restart_with_kit(conn, s)
                    done.append((s, problem))
                    log_event(conn, s["task_id"], "restore", f"S{s['id']} {f'not restarted: {problem}' if problem else 'restarted with its kit'}")
                    tell(s, problem)
                conn.commit()
        except Exception as e:  # one session that cannot be looked at must not hide the others
            held.add(row["id"])
            print(f"restore error: S{row['id']}: {e}", file=sys.stderr, flush=True)
    return done, held
