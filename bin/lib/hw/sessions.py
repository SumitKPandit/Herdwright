# bin/hw part: sessions. It runs inside bin/hw's own namespace (see PARTS there), not as a module of its own.
# The one rule a build with blockers to answer reads (T445): in its first prompt only, so no other session pays for it
ANSWER_BLOCKERS = (
    "You answer these blockers: for each, tick a plan step that names it, with the test or run that proves it "
    "closed (or the answer on record if it is not fixed) as `--evidence`; `finish` refuses otherwise:"
)


def hat_intro(conn, hat, tid, plan=None, analyst_paths=None, worktree=None, teammate=None):
    """The hat's paragraph of the first prompt: the hat, its skills, a review's or QA's own plan file, the task's plan
    for a plan session to write and for a build to follow from its first unticked step (never a ticked one again), the
    hand-over note of the build it replaces (T392), and the findings drafts earlier sessions on this task left (a fix or
    a re-review starts from them, not from anyone's memory of the work), and for a build the blockers it answers, by name.
    A teammate's session is told her own skills (T499) after the hat's: the hat's stay, her list adds to them."""
    text = (
        f"You wear the {hat} hat. "
        f"Skills load when they apply (`hw-employee skill show <name>`): {', '.join(emp.hat_skills(hat, worktree))}. "
        + (
            f"{teammate.name}'s skills: {', '.join(teammate.skills)} (a skill your hat cannot load is not for this step). "
            if teammate and teammate.skills
            else ""
        )
        + repo_skills_line(worktree)
        + f"Herdwright's scripts (`hw-employee`, `hw-checks`, ...) are in {HW_HOME / 'bin'}: call them by that path when they are "
        f"not on your PATH. "
        f"Before HW:DONE run {' or '.join(f'`{line}`' for line in emp.finish_lines(hat))}. "
    )
    if hat in ("review", "qa") and plan:
        text += f"Your plan file is {plan}, your own: write your plan there, not in the file the brief's Plan section names, which is the build's. "
    if hat == hwlib.PLAN_HAT and plan:
        text += (
            f"Your plan file is {plan}: write the task's plan there as the `plan-change` skill says. You change "
            f"nothing else; a build follows it and ticks its steps. "
        )
    if hat == hwlib.ANALYST_HAT and plan:
        text += (
            f"Your plan file is {plan}: write your plan there first, in the shape the `analysis` skill gives, and tick "
            f"each step as it is done; your report is {analyst_paths['report']}, and your evidence goes in "
            f"{analyst_paths['evidence']}. You change nothing else. "
        )
    if hat == "build" and plan and (steps := hwlib.read_steps(plan)):
        text += plan_handover(plan, steps)
    if hat == "build" and plan:
        text += hwlib.plan_records_line(conn, tid, plan)
    last = hat == "build" and conn.execute("SELECT id FROM sessions WHERE task_id=? AND hat='build' AND status='closed' ORDER BY id DESC", (tid,)).fetchone()
    if last and hwlib.handed_over(conn, last["id"]):
        text += f"S{last['id']} handed over to you: read its hand-over note {hwlib.handover_note(tid, last['id'])} first, then continue where it says. "
    if earlier := len(hwlib.task_answers(conn, tid, None)):  # this session's row is not written yet: all are earlier
        text += (
            f"The user answered {earlier} question{'s' if earlier > 1 else ''} of earlier sessions on this task: read "
            f"them with `hw-employee answers --task` before you ask again. "
        )
    findings = [r["text"] for r in conn.execute("SELECT text FROM events WHERE task_id=? AND kind='findings' ORDER BY id", (tid,))]
    if findings:
        text += "Findings drafts from earlier sessions on this task, read them: " + "; ".join(findings) + ". "
    if hat == "build" and (blockers := emp.blockers_to_answer(conn, tid)):
        text += f"{ANSWER_BLOCKERS} {emp.blocker_lines(blockers)}. "
    return text


def repo_skills_line(worktree):
    """The first prompt's sentence naming the repository's own skills and the folder each is in, never their text: no
    worker starts with the skill list (CLAUDE_TOOLS_OFF), so this is how it learns they exist. "" when there are none.
    The lifecycle skills are left out: a hat is told the ones it follows with its own skills."""
    skills = (
        [(skill.parent.name, folder) for folder in hwlib.REPO_SKILL_FOLDERS for skill in sorted(Path(worktree, folder).glob("*/SKILL.md"))] if worktree else []
    )
    found = {}
    for name, folder in skills:
        if name not in hwlib.AIDLC_SKILLS:
            found.setdefault(name, folder)  # a skill in two folders is named once, with the first
    if not found:
        return ""
    return (
        "This repository's own skills, by name: "
        + ", ".join(f"{name} ({folder})" for name, folder in found.items())
        + ": read a skill's SKILL.md in its folder when it applies. "
    )


def plan_handover(plan, steps):
    """What a build is told about a plan that is already written: follow it, and where to continue."""
    done, nxt = sum(s["done"] for s in steps), hwlib.first_open_step(steps)
    text = f"The plan is written: {plan}. Follow it and tick it; do not write another. "
    if done:
        text += f"{done} of its {len(steps)} steps are ticked: do not redo a ticked step, its evidence is on its line. "
    if nxt:
        return text + f"{'Continue from' if done else 'Start at'} step {nxt['n']}: {hwlib.step_label(nxt)}. "
    return text + f"Every step of it is done: add the steps of this assignment below them, numbered on from {steps[-1]['n'] + 1}. "


PLAN_USAGE = 'plan check <T> [repo=<repo>] [ok [open=<Product|Design|Business>]] | plan approve <T> [repo=<repo>] "<the user\'s words>"'


def plan_to_judge(conn, tid, repo, doing):
    """(the finished plan session, its plan file, the plan's text) that `plan check` or `plan approve` is about: the
    task's one plan, or the one of `repo` when it has a plan per repository. Dies when no plan session has finished,
    when the task has several plans and `repo` does not say which, and when the plan is not one a build can follow."""
    written = hwlib.written_plans(conn, tid)
    chosen = [s for s in written if repo in (None, s["repo"])]
    if not chosen:
        die(f"no plan session has finished on T{tid}{f' for {repo}' if repo else ''}: there is no plan to {doing} yet")
    if not repo and len(written) > 1:
        die(f"T{tid} has more than one plan: say which with " + " or ".join(f"repo={r}" for r in sorted({s['repo'] for s in written})))
    s = chosen[0]  # the latest of the repository
    plan = hwlib.session_plan(s)
    text = plan.read_text() if plan.is_file() else ""
    if problems := hwlib.plan_check_problems(text):
        die(f"the plan {plan} is not one a build can follow: " + "; ".join(problems[:6]) + ". Send it back to a plan session")
    return s, plan, text


def plan_shown(conn, tid, repo):
    s, plan, text = plan_to_judge(conn, tid, repo, "check")
    print(f"plan  {plan}\nbrief {s['brief']}")
    if hwlib.is_aidlc_plan(text):  # its new tests are its scenarios' tests
        sections = {
            hwlib.PLAN_TEST_SECTIONS[0]: hwlib.section_rows(hwlib.plan_section(text, hwlib.PLAN_TEST_SECTIONS[0])),
            hwlib.AIDLC_STORIES: [f"{name} | " + " ".join(hwlib.SCENARIO_TEST.findall(lines)) for name, lines in hwlib.plan_scenarios(text)],
        }
    else:
        sections = {title: hwlib.section_rows(hwlib.plan_section(text, title)) for title in hwlib.PLAN_TEST_SECTIONS}
    for title, rows in sections.items():
        print("\n".join([f"## {title}", *capped(rows)]))
    print(
        f"Read the brief's requirements against these rows. Every requirement has a test and the behaviour to protect "
        f"is listed: `bin/hw plan check T{tid}{f' repo={repo}' if repo else ''} ok`. Otherwise send the plan back to a "
        f"plan session with what is missing."
    )


def plan_recorded(conn, tid, plan, kind, said, quiet=False):
    """Record Herdwright's check or the user's approval of `plan` and say what its build still waits for (unless quiet)."""
    require_lock()
    log_event(conn, tid, kind, hwlib.plan_event_text(plan, said))
    if kind == "plan-approve":
        hwchat.announce(conn, tid, "approved")
    conn.commit()
    if not quiet:
        print(hwlib.build_wait_problem(conn, tid, plan) or f"recorded; a build may start on T{tid}")


OPEN_OWNERS = ("Product", "Design", "Business")  # a plan that leaves their decision open waits for the user
APPROVED_BY_RULE = "approved by rule: no product, design or business decision open"


def plan_checked(conn, tid, repo, open_owner=None):
    """Record the check; with plan approval on and its rule on, also approve the plan when nothing is open: no
    `open=<owner>` from the coordinator, no open question of the task and no follow-ups its plan session left (T475)."""
    s, plan, _ = plan_to_judge(conn, tid, repo, "check")
    questions = [f"Q{r[0]}" for r in conn.execute("SELECT id FROM questions WHERE task_id=? AND status='open' ORDER BY id", (tid,))]
    # keep_notes logs a DONE's Follow-ups as `S<id>: <text>`
    left = conn.execute("SELECT 1 FROM events WHERE task_id=? AND kind='follow-ups' AND text LIKE ?", (tid, f"S{s['id']}: %")).fetchone()
    by_rule = hwlib.plan_approval() and hwlib.auto_plan_approval_on() and not open_owner and not questions and not left
    plan_recorded(
        conn,
        tid,
        plan,
        "plan-check",
        f"checked against {Path(s['brief']).name}: every requirement has a test, "
        "the behaviour to protect is listed" + (f"; open={open_owner}" if open_owner else ""),
        quiet=by_rule,
    )
    if by_rule:
        plan_recorded(conn, tid, plan, "plan-approve", APPROVED_BY_RULE)
    elif questions and hwlib.plan_approval() and hwlib.auto_plan_approval_on():
        print(f"{', '.join(questions)} {'is' if len(questions) == 1 else 'are'} open on T{tid}: the user approves this plan")
    elif left and hwlib.plan_approval() and hwlib.auto_plan_approval_on():
        print(f"S{s['id']} left follow-ups on T{tid}: the user approves this plan")


def plan_approved(conn, tid, repo, words):
    _, plan, _ = plan_to_judge(conn, tid, repo, "approve")
    if not words.strip():
        die("plan approve needs the user's words")
    plan_recorded(conn, tid, plan, "plan-approve", f"approved: \"{' '.join(words.split())}\"")


def cmd_plan(args):
    """plan check <T> [repo=<repo>] [ok] | plan approve <T> [repo=<repo>] "<the user's words>" — the step between a
    plan session and its build. `check` reads the task's plan file mechanically (as `hw-plan check` does: the
    behaviour to protect, a new test per requirement, well-formed steps that each name their tests) and prints its
    two test sections and the brief to read them against; `check <T> ok` records that Herdwright compared them and
    found every requirement of the brief with a test and the behaviour to protect listed; with plan approval on it
    also approves the plan by rule (`configure --auto-plan-approval`) unless `open=<Product|Design|Business>` names
    a decision the plan leaves open, the task has an open question or its plan session left follow-ups. `approve` records the
    user's approval in their words; a build waits for it only when they switched plan approval on (`configure
    --plan-approval on`). A task with a brief per repository has a plan per repository: `repo=` says which one."""
    if len(args) < 2 or args[0] not in ("check", "approve"):
        die(PLAN_USAGE)
    conn = db()
    tid = task_number(args[1])
    get_task(conn, tid)
    repo, said = plan_arguments(args)
    if args[0] == "approve" and len(said) == 1:
        plan_approved(conn, tid, repo, said[0])
    elif args[0] == "check" and said[:1] == ["ok"] and len(said) <= 2:
        owner = said[1].removeprefix("open=") if len(said) == 2 and said[1].startswith("open=") else None
        if len(said) == 2 and owner not in OPEN_OWNERS:
            die(f"open= takes {', '.join(OPEN_OWNERS[:-1])} or {OPEN_OWNERS[-1]}, not '{owner or said[1]}'")
        plan_checked(conn, tid, repo, owner)
    elif args[0] == "check" and not said:
        plan_shown(conn, tid, repo)
    else:
        die(PLAN_USAGE)


def plan_arguments(args):
    """(the repository, what was said) after `plan check|approve <T>`. `repo=` names a repository where one may stand:
    always for `check`, for `approve` only before the user's words, since what follows `approve <T>` alone is the
    words. A bare `repo=<name>` is never the words: they were forgotten, or the repository was given twice."""
    names_repo = len(args) > 2 and args[2].startswith("repo=") and (args[0] == "check" or len(args) > 3)
    repo = args[2].removeprefix("repo=") if names_repo else None
    said = args[3 if repo else 2 :]
    if args[0] == "approve" and len(said) == 1 and said[0].startswith("repo=") and len(said[0].split()) == 1:
        die(f"plan approve needs the user's words after {said[0]}")
    return repo, said


def session_agent_state(s):
    a = live_agents().get(s["pane_id"])
    return a["agent_status"] if a else "gone"


def prompt_problem(s, redirect):
    """(the agent's state, why Herdwright does not prompt this session now or None): an external session, one without a live
    agent, and a `working` one unless redirect (lesson: don't derail a working session)."""
    if s["external"]:
        return None, f"S{s['id']} is external (the user's own session): not prompted"
    state = session_agent_state(s)
    if state == "gone":
        return state, f"S{s['id']} has no live agent"
    reason = hwgates.prompt_refusal(state, redirect)
    return state, f"refused: S{s['id']} {reason}" if reason else None


def send_prompt(conn, s, text, redirect, what, check_open_questions=False):
    """The one way Herdwright prompts a worker, after `prompt_problem` finds nothing against it.
    `check_open_questions` (only `cmd_prompt` asks for it): refuse while the session or its task has an open
    question, so a manual prompt cannot deliver an answer without recording it. Relay prompts before it records
    its answers, so it does not ask."""
    if hold := token_cap_hold(conn, s["task_id"]):
        die(hold)
    state, problem = prompt_problem(s, redirect)
    if problem:
        die(problem)
    if check_open_questions:
        open_q = conn.execute("SELECT id FROM questions WHERE status='open' AND (session_id=? OR task_id=?) ORDER BY id", (s["id"], s["task_id"])).fetchall()
        if open_q:
            ids = ", ".join(f"Q{r[0]}" for r in open_q)
            relay_example = " ".join(f'Q{r[0]} "<answer>"' for r in open_q)
            die(
                f"prompt to S{s['id']} refused: it has open question(s) {ids}; record the user's answer(s) with "
                f"`bin/hw relay {relay_example}` first (a prompt does not record an answer)"
            )
    ok, err = prompt_worker(s["agent"], text)
    if not ok:
        die(f"prompt to S{s['id']} failed: {err.strip()}")
    resume_session(conn, s["id"])
    # sent back after its DONE, it works again: its next DONE is read before the conductor closes it (T457)
    conn.execute("UPDATE sessions SET status='running' WHERE id=? AND status='finished'", (s["id"],))
    log_event(conn, s["task_id"], "prompt", f"S{s['id']} {what}" + (" (redirect)" if redirect else ""))
    conn.commit()
    print(f"prompted S{s['id']} ({state}): {what}")


def cmd_prompt(args):
    """prompt <S|agent> [--redirect] (<text> | --file <path>) — prompt a worker; refuses a session that is `working`
    unless --redirect (a prompt mid-task is injected at the next tool boundary and can drop the rest of its plan),
    and a session or task with an open question, directing to `relay` (a prompt does not record an answer)."""
    redirect, args = "--redirect" in args, [a for a in args if a != "--redirect"]
    if len(args) < 2:
        die("prompt <S|agent> [--redirect] (<text> | --file <path>)")
    conn = db()
    require_lock()
    s = resolve_session(conn, session_ref(args[0]))
    text = Path(args[2]).read_text() if args[1] == "--file" and len(args) > 2 else " ".join(args[1:])
    send_prompt(conn, s, text.strip(), redirect, "prompted by Herdwright", check_open_questions=True)


DECISIONS_HEADING = "## Decisions already made by the user"  # templates/brief.md
HERDWRIGHT_DECISIONS_HEADING = "## Decisions Herdwright made"  # its own answers, apart from the user's (T477 D3)


def note_decision(brief, line, heading=DECISIONS_HEADING):
    """Add `line` to the brief's decisions section `heading` (at its end; the section is added when the brief has none),
    so the answer survives a restart of the session."""
    lines = brief.read_text().splitlines()
    if heading not in lines:
        lines += ["", heading]
    start = lines.index(heading) + 1
    end = next((i for i in range(start, len(lines)) if lines[i].startswith("## ")), len(lines))
    while end > start and not lines[end - 1].strip():
        end -= 1
    brief.write_text("\n".join(lines[:end] + [line] + lines[end:]) + "\n")


def cmd_relay(args):
    """relay <Q> <answer> [<Q> <answer> …] [--redirect] [--herdwright] — the user's answers (with --herdwright Herdwright's
    own: recorded, noted under HERDWRIGHT_DECISIONS_HEADING and sent as Herdwright's) to workers' questions, in one command and
    in this order: every worker concerned is checked first (an external one, or a task at its token cap, refuses the
    whole command: nothing is sent and nothing recorded); then each worker that is not `working` is prompted with its answers
    verbatim (one prompt per worker) and, once its prompt went through, its answers are recorded (as `q answer`) and
    noted in its brief. A `working` worker is not interrupted: its answers are recorded and noted, it reads them
    between steps with `hw-employee answers`, and the watcher prompts it with what it has not read once it is idle
    (--redirect prompts it at once instead). A prompt that fails stops the command there: the workers before it are
    done, that one and those after it are neither prompted nor recorded, so running the command again for them repeats
    nothing: an answer its worker already has in the same words is named and not sent again. A question no session
    asked is only recorded. A worker whose agent is gone has its answers recorded and noted, is closed keeping its
    worktree, and a fresh session of its hat is spawned in its place (T477 D4: replace_gone), which reads them with
    `hw-employee answers --task`."""
    redirect, by = "--redirect" in args, hwlib.HERDWRIGHT_ANSWER if "--herdwright" in args else None
    args = [a for a in args if a not in ("--redirect", "--herdwright")]
    if not args or len(args) % 2:
        die('relay <Q> "<answer>" [<Q> "<answer>" …] [--redirect] [--herdwright]: one quoted answer after each question id')
    conn = db()
    require_lock()
    answers = [(question(conn, ref), ans.strip()) for ref, ans in zip(args[::2], args[1::2])]
    if blank := [f"Q{q['id']}" for q, ans in answers if not ans]:
        die(f"no answer given for {', '.join(blank)}")
    has = [q for q, ans in answers if q["status"] == "answered" and q["answer"] == ans and q["delivered_at"]]
    for q in has:  # a question no session asked has no worker to name
        print(f"Q{q['id']}: already answered in these words" + (" and given to the worker; not sent again" if q["session_id"] else ""))
    if has:
        answers = [(q, ans) for q, ans in answers if q not in has]
        if not answers:
            return
    by_session = {}
    for q, ans in answers:
        by_session.setdefault(q["session_id"], []).append((q, ans))
    sessions = {sid: resolve_session(conn, sid) for sid in by_session if sid is not None}
    states = {sid: prompt_problem(s, redirect=True) for sid, s in sessions.items()}  # `working` is no problem here: see below
    holds = {hold for q, _ in answers if q["task_id"] and (hold := token_cap_hold(conn, q["task_id"]))}
    if problems := [problem for state, problem in states.values() if problem and state != "gone"] + sorted(holds):
        die("; ".join(problems) + ". Nothing was sent and nothing recorded.")
    recorded, left = [], []
    for sid, pairs in by_session.items():  # a session's record follows its own prompt: a later failure cannot undo or repeat it
        s = sessions.get(sid)
        ids = ", ".join(f"Q{q['id']}" for q, _ in pairs)
        gone = bool(s) and states[sid][0] == "gone"
        busy = bool(s) and states[sid][0] == "working" and not redirect
        waits_for_slot = bool(s) and not busy and not gone and not redirect and s["status"] == "waiting_user" and not slot_free(conn)
        waits_for_teammate = bool(s) and not busy and not gone and not redirect and s["status"] == "waiting_user" and teammate_on_other_step(conn, s)
        held = waits_for_slot or waits_for_teammate
        if s and not busy and not held and not gone:
            try:
                send_prompt(conn, s, "\n".join(hwlib.answer_line(q, ans, by) for q, ans in pairs) + "\nContinue.", redirect, f"relay: {ids}")
            except SystemExit:
                print(
                    f"hw: recorded before this failure: {', '.join(recorded) or 'nothing'}. Not sent and not recorded: "
                    + ", ".join(f"Q{q['id']}" for q, _ in answers if f"Q{q['id']}" not in recorded)
                    + ".",
                    file=sys.stderr,
                )
                raise
        for q, ans in pairs:
            answer_question(conn, q, ans, delivered=not busy and not held and not gone, resume=not held and not gone, by=by)
            recorded.append(f"Q{q['id']}")
            if s and s["brief"] and Path(s["brief"]).is_file():
                said = " ".join(ans.split())  # one list item, whatever line breaks the answer has
                who, heading = ("Herdwright", HERDWRIGHT_DECISIONS_HEADING) if by else ("User", DECISIONS_HEADING)
                note_decision(Path(s["brief"]), f"- {who} ({now()}), Q{q['id']} \"{q['question'].splitlines()[0][:160]}\": \"{said}\"", heading)
        if busy:
            left.append(
                f"S{sid} is working, so it was not prompted with {ids}: it reads them with `hw-employee answers`, or the watcher prompts it once it is idle"
            )
        if held:
            left.append(
                f"S{sid}: every slot is taken, so the answers to {ids} are held; the watcher gives them when a slot frees"
                if waits_for_slot
                else f"S{sid}: its teammate is on another step, so the answers to {ids} are held; the watcher gives them when she is free"
            )
        if s:
            hwchat.announce(conn, s["task_id"], "relayed", session=f"S{sid}")
        conn.commit()
        write_status(conn)
        if gone:
            left.append(replace_gone(conn, s))
    for q, ans in answers:  # the cap question is the task's, not one session's: every session it stopped goes on
        if q["question"].startswith(CAP_QUESTION) and not q["session_id"]:
            left += resume_after_cap(conn, q, ans)
    print("\n".join(["recorded " + ", ".join(recorded), *left]))


def spawn_fresh(s, hat):
    """Spawn a fresh `hat` session in closed session `s`'s place (hwconductor.fresh_session_args), through `bin/hw spawn` so
    every gate applies: (the new session's id or None, why it did not start or None, the spawn arguments)."""
    args = hwconductor.fresh_session_args(s, hat)
    rc, out = hw_cli(["spawn", *args])
    if rc == 0:
        return next((json.loads(line)["session"] for line in out.splitlines() if line.startswith("{")), "a fresh session"), None, args
    return None, "it waits for a slot (queued)" if rc == 75 else (out.strip().splitlines() or [f"spawn exited {rc}"])[-1], args


def replace_gone(conn, s):
    """Close session `s`, whose agent is gone, keeping its worktree, and spawn a fresh session of its hat in its place
    (spawn_fresh). Returns what happened, with the exact spawn line when it did not start."""
    hat, tag = s["hat"] or "build", f"S{s['id']} had no live agent"
    conn.commit()  # its children write the same DB
    rc, out = hw_cli(["close", f"S{s['id']}", "keep-worktree"])
    if rc:
        return f"{tag} and could not be closed ({(out.strip().splitlines() or [rc])[-1]}): no fresh session started"
    new, why, args = spawn_fresh(s, hat)
    if new:
        return f"{tag}: closed it, keeping its worktree, and started {new} ({hat}) on T{s['task_id']}, which reads the answer with `hw-employee answers --task`"
    return f"{tag}: closed it, keeping its worktree; its fresh {hat} session did not start: {why} (bin/hw spawn {shlex.join(args)})"


def restart_once(conn, s):
    """A teammate's session `s` died (its agent stayed gone, and `gone_events` closed it): start a fresh session of its
    hat for the same teammate, once per task and hat (counted from the `conductor` events that say `<hat> restart…`, also
    when the restart was refused or queued: it never repeats). A second failure asks the user instead. Returns what to
    tell Herdwright."""
    hat, tid, slug = s["hat"] or "build", s["task_id"], s["teammate"]
    conn.commit()  # the spawn child writes the same DB
    if conn.execute("SELECT 1 FROM events WHERE task_id=? AND kind='conductor' AND text LIKE ?", (tid, f"{hat} restart%")).fetchone():
        mate = next((m.name for m in hwteam.read_team(PROFILE_DIR) if m.slug == slug), slug)
        args = shlex.join(hwconductor.fresh_session_args(s, hat))
        q = add_question(
            conn,
            tid,
            None,
            f"{mate}'s {hat} session S{s['id']} of T{tid} died again after its one restart (its agent was gone). Run it again by hand with `bin/hw spawn {args}`, or say what to do.",
        )
        conn.commit()
        return f"restart not started: it already restarted once; asked the user (Q{q})"
    new, why, args = spawn_fresh(s, hat)
    if new:
        log_event(conn, tid, "conductor", f"{hat} restarted: S{s['id']} → {new} ({slug}); its agent was gone")
        conn.commit()
        return f"restarted as {new} ({hat}, {slug})"
    log_event(conn, tid, "conductor", f"{hat} restart of S{s['id']} not started ({slug}): {why}")
    conn.commit()
    return f"restart not started: {why} (bin/hw spawn {shlex.join(args)})"


def resume_after_cap(conn, q, ans):
    """Prompt each live session of the task, except a working one, with the answer to its cap question. Returns what was
    not prompted, and why."""
    skipped = []
    for s in conn.execute("SELECT * FROM sessions WHERE task_id=? AND status IN ('running','waiting_user') ORDER BY id", (q["task_id"],)):
        state, problem = prompt_problem(s, redirect=False)
        if problem:
            skipped.append(f"S{s['id']} not prompted with Q{q['id']}: {problem}")
            continue
        send_prompt(conn, s, hwlib.answer_line(q, ans) + "\nContinue.", False, f"relay: Q{q['id']} (token cap)")
    return skipped


def cmd_relay_post(args):
    """relay-post <S|agent> <user-words-file> --action "<exact action>" [--redirect] [--print] — relay the user's OK to
    post (a PR review, comment, ticket edit): the prompt carries their words verbatim plus the exact action, so the
    auto-mode classifier sees the request."""
    redirect, show = "--redirect" in args, "--print" in args
    args = [a for a in args if a not in ("--redirect", "--print")]
    if "--action" not in args or len(args) != 4 or args.index("--action") != 2:
        die('relay-post <S|agent> <user-words-file> --action "<exact action>" [--redirect] [--print]')
    words_file = Path(args[1])
    if not words_file.is_file():
        die(f"no such file: {words_file}")
    try:
        text = hwgates.relay_prompt(words_file.read_text(), args[3])
    except ValueError as e:
        die(str(e))
    conn = db()
    if show:
        print(text)
        return
    require_lock()
    s = resolve_session(conn, session_ref(args[0]))
    send_prompt(conn, s, text, redirect, f"relay-post: {args[3][:120]}")


GATE_USAGE = "gate check <sha|branch> [repo-dir] [--suite | --pr --base <ref>] | gate suite [repo-dir]"


def option_value(args, flag):
    """(the word after `flag`, `args` without both), or (None, args) when `flag` is not there."""
    if flag not in args:
        return None, args
    at = args.index(flag)
    if at + 1 >= len(args):
        die(f"usage: hw {GATE_USAGE}")
    return args[at + 1], args[:at] + args[at + 2 :]


def cmd_gate(args):
    """gate check <sha|branch> [repo-dir] [--suite | --pr --base <ref>] — exit 0 when the commit's code (everything outside
    profile/ and plan files) has a clean review and a clean qa verdict (both by sessions that did not author it); else
    print what is missing and exit 1. --suite also needs a passing full-suite run on record for that code (a merge into Herdwright's
    checkout does). --pr --base <ref>: a core PR from this commit against <ref> instead: the suite on this code, and
    every task named in the commits <ref>..<sha> reviewed and qa'd. Read-only: usable by git hooks.
    gate suite [repo-dir] — in the clean Herdwright checkout repo-dir (default .), run its tests/ with this checkout's
    runner (tests/run_parallel.py), which runs nothing when a pass of this code is on record and records a new pass
    otherwise: the pass a merge or a core PR needs. A checkout with uncommitted changes is refused without running
    anything; exit 1 when no pass is on record afterwards."""
    if args[:1] == ["suite"]:
        return gate_suite(args[1:])
    base, args = option_value(args, "--base")
    pr, suite = "--pr" in args, "--suite" in args
    args = [a for a in args if a not in ("--pr", "--suite")]
    if len(args) < 2 or args[0] != "check" or pr and not base or (pr and suite):
        die(f"usage: hw {GATE_USAGE}")
    repo_dir = args[2] if len(args) > 2 else "."
    sha = run(["git", "-C", repo_dir, "rev-parse", "--verify", args[1] + "^{commit}"]).stdout.strip()
    conn = db()
    tree = hwlib.core_tree(repo_dir, sha)
    used = []  # the suite record the check read
    if pr:
        listed = run(["git", "-C", repo_dir, "log", "--no-merges", "--format=%H%x09%s", f"{base}..{sha}"]).stdout.splitlines()
        problems = hwgates.pr_problems(conn, tree, [tuple(line.split("\t", 1)) for line in listed], (repo_dir, sha), used)
    else:
        problems = hwgates.merge_problems(conn, tree, suite=suite, at=(repo_dir, sha), used=used)
    if used and not problems:
        print(f"merge gate: {hwgates.relied_on(used[0])}")
    for p in problems:
        print(f"merge gate: {p}", file=sys.stderr)
    if problems and (override := os.environ.get("HW_GATE_OVERRIDE", "").strip()):
        log_event(conn, None, "merge", f"gate overridden for {sha[:10]} (HW_GATE_OVERRIDE): {override}")
        conn.commit()
        print(f"merge gate: overridden ({override}); logged", file=sys.stderr)
        problems = []
    sys.exit(1 if problems else 0)


def gate_suite(args):
    if len(args) > 1 or args and args[0].startswith("-"):
        die(f"usage: hw {GATE_USAGE}")
    repo_dir = args[0] if args else "."
    tree = hwlib.core_tree(repo_dir)
    if tree is None:
        die(f"{repo_dir} is not a git checkout")
    exclude = [f":(exclude){hwlib.PROFILE_ENTRY}"] if hwlib.is_herdwright_checkout(repo_dir) else []
    if changes := run(["git", "-C", repo_dir, "status", "--porcelain", "--", ".", *exclude]).stdout.rstrip():
        die(
            f"{repo_dir} has uncommitted changes, so a passing run would say nothing about the commit; commit or discard "
            f"them first (nothing was run):\n{changes}"
        )
    tests = Path(repo_dir) / "tests"
    if not tests.is_dir():
        die(f"{repo_dir} has no tests/ folder")
    env = os.environ | {"HW_PROFILE_DIR": str(hwlib.PROFILE_DIR)}  # where the runner records: this profile, from a clone too
    done = subprocess.run([sys.executable, "-B", str(HW_HOME / "tests" / "run_parallel.py")], cwd=tests, env=env)
    if done.returncode:
        die(f"the suite failed (exit {done.returncode}) in {repo_dir}: no pass recorded")
    if problem := hwgates.suite_problem(tree, repo_dir):
        die(f"the runner above left no pass on record (it says why above): {problem}")


def cmd_merge(args):
    """merge <branch> [repo-dir] [--override "<reason>"] — merge a worker branch into the current branch of repo-dir
    (default: Herdwright's checkout) with `git merge --no-ff`, only when the merge gate passes (clean review + clean qa by
    non-authors for the branch head's code, which ignores profile/ and plan files; in a Herdwright checkout also a passing
    suite run, `gate suite`). --override records the reason in the task log (the user's decision)."""
    override = args[args.index("--override") + 1] if "--override" in args and args.index("--override") + 1 < len(args) else None
    args = [a for i, a in enumerate(args) if a != "--override" and (i == 0 or args[i - 1] != "--override")]
    if not args:
        die('merge <branch> [repo-dir] [--override "<reason>"]')
    repo_dir = args[1] if len(args) > 1 else str(HW_HOME)
    conn = db()
    require_lock()
    sha = run(["git", "-C", repo_dir, "rev-parse", "--verify", args[0] + "^{commit}"]).stdout.strip()
    tree, suite = hwlib.core_tree(repo_dir, sha), hwlib.is_herdwright_checkout(repo_dir)
    used = []
    problems = hwgates.merge_problems(conn, tree, suite=suite, at=(repo_dir, sha), used=used)
    if problems and not override:
        die("refused: " + "; ".join(problems) + '. Get the review and qa done, or pass --override "<reason>" (the user\'s call)')
    relied = f"; {hwgates.relied_on(used[0])}" if used and not problems else ""
    trial = run(["git", "-C", repo_dir, "merge-tree", "--write-tree", "--name-only", "HEAD", sha], check=False)  # writes objects only, never the checkout
    if trial.returncode != 0:
        files = [l for l in trial.stdout.splitlines()[1:] if l.strip() and ("\t" not in l) and not l.startswith(("Auto-merging", "CONFLICT"))]
        die(
            f"refused: merging {args[0]} into {run(['git', '-C', repo_dir, 'branch', '--show-current']).stdout.strip() or 'HEAD'} would conflict"
            + (f" in {', '.join(files)}" if files else f": {trial.stderr.strip()}")
            + ". Nothing was touched. Merge it into the branch first, resolve there, then merge again"
        )
    into = run(['git', '-C', repo_dir, 'branch', '--show-current']).stdout.strip() or "HEAD"
    os.environ["HW_MERGE_GATE_DONE"] = sha  # the git hook (hooks/reference-transaction) skips only this vetted head
    try:
        r = run(["git", "-C", repo_dir, "merge", "--no-ff", "-m", f"Merge branch '{args[0]}' into {into}", sha], check=False)
    finally:
        del os.environ["HW_MERGE_GATE_DONE"]
    print((r.stdout + r.stderr).strip())
    if r.returncode == 0:
        if relied:
            print(relied.removeprefix("; "))
        row = conn.execute("SELECT task_id FROM sessions WHERE branch=? ORDER BY id DESC", (args[0],)).fetchone()
        log_event(
            conn,
            row["task_id"] if row else None,
            "merge",
            f"{args[0]} {sha[:10]} into {into}" + (f"; gate overridden: {override}" if problems else "; gate passed") + relied,
        )
        if row:
            hwchat.announce(conn, row["task_id"], "merged", branch=args[0], into=into)
        conn.commit()
    sys.exit(r.returncode)


def cmd_session(args):
    if not args:
        die("session set <S|agent> key=value... | session list")
    sub, rest = args[0], args[1:]
    conn = db()
    if sub == "set":
        require_lock()
        s = resolve_session(conn, session_ref(rest[0]))
        for k, v in parse_kv(rest[1:]).items():
            if k not in ("status", "pr_url", "claude_session_id", "pane_id", "workspace_id", "base", "brief"):
                die(f"cannot set '{k}' on a session")
            if k == "status" and v not in SESSION_STATES:
                die(f"status must be one of {SESSION_STATES}")
            conn.execute(f"UPDATE sessions SET {k}=?, updated_at=? WHERE id=?", (v, now(), s["id"]))
            log_event(conn, s["task_id"], "session", f"S{s['id']} {k} → {v}")
        touch_task(conn, s["task_id"])
    elif sub == "list":
        live = live_agents()
        for s in conn.execute("SELECT * FROM sessions WHERE status!='closed' ORDER BY id"):
            a = live.get(s["pane_id"])
            print(
                f"S{s['id']:<3} T{s['task_id']:<3} {s['agent']:<20} {s['status']:<13} agent={a['agent_status'] if a else 'GONE':<8} {s['repo']} {s['branch']}"
            )
    else:
        die(f"unknown session subcommand {sub}")
    conn.commit()
    write_status(conn)


def cmd_queue(args):
    """queue list | queue first <T> [hat=] | queue drop <T> [hat=] — the spawns waiting for a slot, in the order they will
    start (hwconductor.waiting_for_slot); `first` moves a task's waits to the head (all its hats unless hat= names one),
    `drop` ends one so it never starts (hat= is needed when the task has several, as a drop cannot be undone)."""
    usage = "queue list | queue first <T> [hat=] | queue drop <T> [hat=]"
    if not args or args[0] not in ("list", "first", "drop") or (args[0] != "list" and len(args) < 2):
        die(usage)
    conn = db()
    try:
        waits = hwconductor.waiting_for_slot(conn)
        if args[0] == "list":
            for tid, hat, _ in waits:
                t = conn.execute("SELECT ticket, title FROM tasks WHERE id=?", (tid,)).fetchone()
                print(f"T{tid:<4} {(t['ticket'] or '').strip() or '-':<12} {hat:<8} {t['title']}")
            if not waits:
                print("nothing queued")
            return
        require_lock()
        tid, only = task_number(args[1]), parse_kv(args[2:]).get("hat")
        hats = [h for t, h, _ in waits if t == tid and only in (None, h)]
        if not hats:
            die(f"T{tid} has no queued spawn" + (f" wearing {only}" if only else ""))
        if args[0] == "first":
            hwconductor.move_to_head(conn, tid, hats)
        elif len(hats) > 1:
            die(f"T{tid} has several queued spawns ({', '.join(hats)}): name one with hat=")
        else:
            hwconductor.drop_wait(conn, tid, hats[0])
        touch_task(conn, tid)
        conn.commit()
        print(f"T{tid} {', '.join(hats)} " + ("moved to the head of the queue" if args[0] == "first" else "dropped from the queue"))
    finally:
        conn.close()  # tests run many commands in one process: an open connection warns into their output


def close_workspace(ws_id):
    """Close a herdr workspace; one that is already gone counts as closed. Anything else fails loudly."""
    r = hwrunner.close_workspace(ws_id)
    if r.returncode and "workspace_not_found" not in r.stdout + r.stderr:
        die(f"could not close herdr workspace {ws_id}:\n{r.stdout}{r.stderr}")


PR_READ_SECONDS = 20  # a half-open network must not hang the watcher on `gh`


def pr_snapshot(url):
    """State of a PR as {"state": open|merged|closed, "reviews": n (reviews + comments), "checks": failing|passing|pending|None,
    "review_decision": GitHub's or None, "mergeable": GitHub's or None}, or None if it can't be read. GitHub through `gh`
    (hwpr, the same command as bin/hw-pr); no model tokens."""
    try:
        if "github.com" in url:
            r = hwlib.run_bounded(hwpr.view_command(url), timeout=PR_READ_SECONDS)
            if r.returncode:
                return None
            d = json.loads(r.stdout)
            rollup = d.get("statusCheckRollup") or []
            results = [(c.get("conclusion") or c.get("state") or "").upper() for c in rollup]
            checks = (
                None
                if not results
                else "failing"
                if any(x in ("FAILURE", "TIMED_OUT", "CANCELLED", "ERROR", "STARTUP_FAILURE") for x in results)
                else "pending"
                if any(x in ("", "PENDING", "IN_PROGRESS", "QUEUED", "EXPECTED") for x in results)
                else "passing"
            )
            return {
                "state": d["state"].lower(),
                "reviews": len(d.get("reviews") or []) + len(d.get("comments") or []),
                "checks": checks,
                "review_decision": d.get("reviewDecision") or None,
                "mergeable": d.get("mergeable"),
            }
    except (ValueError, KeyError, OSError):
        pass
    return None


def main_checkout_heads(repo, worktree):
    """The branch checked out in the repo's own folder, as a list for `rev-list --not`: work merged into it survives
    removing the worktree. Empty when the repo is unknown, has no folder, or its HEAD is detached."""
    path = (projects()["repos"].get(repo) or {}).get("path") if PROJECTS_PATH.exists() else None
    main = expand(path) if path else None
    if not main or not main.is_dir() or main.resolve() == Path(worktree).resolve():
        return []
    ref = run(["git", "-C", str(main), "symbolic-ref", "-q", "HEAD"], check=False).stdout.strip()
    return [ref] if ref else []


def landed_blockers(conn, s, git_checks=True):
    """Why a session's work isn't landed yet, as a list of exact reasons (empty = safe to close): uncommitted or
    unpushed work (hwlib.cache_leftovers are not work), a PR that is still open, a plan with steps left, open questions."""
    out, wt = [], Path(s["worktree"])
    if git_checks and wt.exists():
        # not the cache folders test runs leave behind, nor the plan's last line `finish` ticks: they are no work
        dirty = [path for path in hwlib.changes(wt) if not hwlib.finish_tick_only(wt, path)]
        if dirty:
            out.append(f"{len(dirty)} uncommitted file(s): " + ", ".join(dirty[:5]) + (" …" if len(dirty) > 5 else ""))
        # Commits no remote has: `@{u}..HEAD` is wrong when the upstream is the base branch (or none is set).
        # Commits already in the main checkout's branch (e.g. merged into a local-only profile branch) are kept safe.
        ahead = run(["git", "-C", str(wt), "rev-list", "HEAD", "--not", "--remotes", *main_checkout_heads(s["repo"], wt)], check=False).stdout.split()
        if ahead:
            out.append(f"{len(ahead)} commit(s) not pushed")
    if s["pr_url"]:
        snap = pr_snapshot(s["pr_url"])
        if snap is None:
            out.append(f"PR state unknown (could not read {s['pr_url']})")
        elif snap["state"] == "open":
            out.append(f"PR still open: {s['pr_url']} (needs to be merged or closed)")
    done, total = session_plan_progress(conn, s)
    if done < total:
        out.append(f"plan has {total - done} of {total} steps left")
    open_q = conn.execute("SELECT COUNT(*) FROM questions WHERE session_id=? AND status='open'", (s["id"],)).fetchone()[0]
    if open_q:
        out.append(f"{open_q} open question(s) for the user")
    return out


def cmd_landed(args):
    """landed <S|agent> — the landed-work test `close` applies, without closing. Exit 1 and the reasons if not landed."""
    if not args:
        die("landed <S|agent>")
    conn = db()
    s = resolve_session(conn, session_ref(args[0]))
    blockers = landed_blockers(conn, s, git_checks=project(s["repo"]).get("worktrees") is not False and not s["external"])
    if blockers:
        print(f"S{s['id']} is not landed:\n" + "\n".join(f"  - {b}" for b in blockers))
        sys.exit(1)
    print(f"S{s['id']} is landed: pushed, nothing uncommitted, PR merged/closed or none, plan complete, no open questions")


def remove_scratch(path):
    """Delete a scratch folder unless it holds unique work. Returns a report line."""
    reasons = hwlib.scratch_unique_work(path)
    if reasons:
        return f"kept scratch {path}: " + "; ".join(reasons)
    shutil.rmtree(path)
    return f"removed scratch {path}"


def own_scratch(s):
    """The session's scratch folder if it is one Herdwright may delete: T<id>-<name> directly inside its project folder."""
    scratch = Path(s["scratch"]) if s["scratch"] else None
    if scratch and scratch.is_dir() and hwlib.SCRATCH_NAME.fullmatch(scratch.name) and scratch.parent == Path(s["worktree"]):
        return scratch


def cmd_close(args):
    """close <S|agent> [keep-worktree] [keep-scratch] [force] [force-unfinished] — stop the worker, close its herdr workspace,
    then remove its scratch folder and its worktree unless they hold unique work (the landed-work test; see
    scratch_unique_work). A hat session that reported DONE is closed only once it has run `hw-employee finish`."""
    if not args:
        die("close <S|agent> [keep-worktree] [keep-scratch] [force] [force-unfinished]")
    conn = db()
    require_lock()
    ref = session_ref(args[0])
    s = resolve_session(conn, ref)
    if s["external"]:
        # Not ours: never close the user's pane/workspace or touch their files.
        conn.execute("UPDATE sessions SET status='closed', updated_at=? WHERE id=?", (now(), s["id"]))
        log_event(conn, s["task_id"], "close", f"S{s['id']} external session untracked (left running)")
        conn.commit()
        write_status(conn)
        print(f"untracked S{s['id']} (external session left running)")
        return
    if s["hat"] and s["status"] == "finished" and not hwlib.finish_ran(conn, s["id"]) and "force-unfinished" not in args:
        die(
            f"S{s['id']} reported HW:DONE but has not run `hw-employee finish` (nothing checked its plan, verdict or report, "
            "and its plan's last line is not ticked, so a review or QA after it is refused): wait for it, send it back to run finish, or pass 'force-unfinished'"
        )
    wt = Path(s["worktree"])
    in_place = project(s["repo"]).get("worktrees") is False
    if in_place:
        args = [*args, "keep-worktree"]  # the project folder itself; never remove it
    blockers = landed_blockers(conn, s, git_checks=not in_place and wt.exists())
    if blockers and "force" not in args:
        report = "\n".join(f"  - {b}" for b in blockers)
        if "keep-worktree" not in args:
            die(f"S{s['id']} is not landed, so its worktree stays:\n{report}\nResolve these, or pass 'keep-worktree' (close the session only) / 'force'.")
        print(f"note: S{s['id']} is not landed yet (worktree kept):\n{report}")
    remove_wt = "keep-worktree" not in args and wt.exists()
    record_spend(conn, s)
    if s["workspace_id"]:
        close_workspace(s["workspace_id"])
    report = []
    if remove_wt:
        repo_path = expand(project(s["repo"])["path"])
        # git refuses a worktree with untracked or changed files: one that is landed holds only cache leftovers and the
        # plan's finish tick, which go with it
        forced = "force" in args or (not blockers and (hwlib.cache_leftovers(wt) or hwlib.changes(wt)))
        run(["git", "-C", str(repo_path), "worktree", "remove", *(["--force"] if forced else []), str(wt)])
        report.append(f"removed worktree {wt}")
    elif not in_place and wt.exists():
        report.append(f"kept worktree {wt}")
    scratch = own_scratch(s)
    if scratch and "keep-scratch" not in args:
        report.append(remove_scratch(scratch))
    if s["scratch"] and not Path(s["scratch"]).exists():  # a folder made later under its name is nobody's scratch (hwlib.session_scratch)
        conn.execute("UPDATE sessions SET scratch=NULL WHERE id=?", (s["id"],))
    conn.execute("UPDATE sessions SET status='closed', updated_at=? WHERE id=?", (now(), s["id"]))
    log_event(conn, s["task_id"], "close", f"S{s['id']} {s['agent']} closed" + "".join(f"; {r}" for r in report))
    touch_task(conn, s["task_id"])
    conn.commit()
    write_status(conn)
    print(f"closed S{s['id']}")
    for r in report:
        print(f"  {r}")
    team_sweep(conn)


def cmd_adopt(args):
    """adopt <pane-id> <task-id> [repo=] — track an agent session Herdwright didn't start. Never closed by Herdwright."""
    if len(args) < 2:
        die("adopt <pane-id> <task-id> [repo=<name>]")
    pane_id, tid = args[0], task_number(args[1])
    kv = parse_kv(args[2:])
    conn = db()
    require_lock()
    get_task(conn, tid)
    a = live_agents().get(pane_id)
    if not a:
        die(f"no live agent in pane {pane_id}")
    cwd = a.get("cwd") or ""
    branch = run(["git", "-C", cwd, "branch", "--show-current"], check=False).stdout.strip() or "-"
    ts = now()
    cur = conn.execute(
        "INSERT INTO sessions(task_id,repo,base,branch,worktree,agent,workspace_id,pane_id,claude_session_id,status,external,"
        "created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,1,?,?)",
        (
            tid,
            kv.get("repo", Path(cwd).name),
            "-",
            branch,
            cwd,
            a.get("name") or pane_id,
            a["workspace_id"],
            pane_id,
            (a.get("agent_session") or {}).get("value"),
            "running",
            ts,
            ts,
        ),
    )
    log_event(conn, tid, "adopt", f"S{cur.lastrowid} adopted external session in {pane_id} ({cwd})")
    conn.execute("UPDATE tasks SET status='active' WHERE id=? AND status='intake'", (tid,))
    touch_task(conn, tid)
    conn.commit()
    write_status(conn)
    print(f"S{cur.lastrowid}")


def read_screen(agent, source="visible", lines=None):
    r = hwrunner.read_screen(agent, source, lines)
    return r.stdout if r.returncode == 0 else ""


def limit_line(screen, last=25):
    """The line near the bottom of the screen that looks like Claude Code's usage-limit message, if any."""
    for line in reversed(screen.strip().splitlines()[-last:]):
        if any(re.search(p, line, re.I) for p in LIMIT_PATTERNS):
            return line.strip(" │┃●")
    return None
