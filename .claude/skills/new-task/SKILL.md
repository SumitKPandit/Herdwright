---
name: new-task
description: Intake a new piece of work from the user, record it, write a brief and spawn worker session(s) in herdr. Use whenever the user asks for something to be built, fixed, investigated or changed.
---

# New task

1. **Collect facts — never assume.** Check the profile first (`profile/knowledge/`, `profile/lessons.md`,
   `profile/config/projects.json`), then ask for what's still missing. Need, per task:
   - Ticket ID, if the user works with tickets (`profile.md` says which tracker). If none exists, ask
     whether to work without one or to create one (creating = outward, needs approval of the exact text).
   - Anything the user's branch format needs (e.g. a worktype taken from the ticket type — see
     `profile/rules.md`); ask if it doesn't map obviously. When `profile/rules.md` gives no branch format of the
     user's own, name the branch the way the repo's recent branches are named
     (`git -C <path> branch -a --sort=-committerdate`, the ten most recent); with nothing to copy, the fallback in
     `profile/rules.md`.
   - Repo(s) involved and, per repo, the base branch. Defaults from `profile/config/projects.json` and
     `profile/knowledge/` are *suggestions*: state them and get a yes. A repo not in `profile/config/projects.json`:
     ask the user for its path and base branch only, then `bin/hw repo add <name> path=<path> base=<branch>` and tell
     them what it printed (the first repo also sets where worktrees go). A repo whose entry has no `setup` key: ask
     once what a new worktree needs before it runs (copy `.env` from `$HW_REPO_PATH`, install, ports from `$HW_TASK`;
     commands, or "none"), offering a draft from the repo's knowledge file and README for a yes, then
     `bin/hw repo setup <name> "<command>"` or `bin/hw repo setup <name> none`. First run and onboarding never ask it.
     Follow any base-branch rules in
     `profile/lessons.md` (e.g. release branches that change — check recent PRs and confirm).
   - Goal and acceptance criteria (read the ticket yourself to avoid asking what's already written;
     ask only about real gaps).
   - For UI-specific backlog planning, have a worker inspect the relevant Figma/design source
     and distinguish its approval state before finalizing component, variant, state and visual
     acceptance scope. Generic component families are not design evidence. Surface missing
     links/access first; do not ask for details the source can answer. This prevents invented
     scope without blocking independent app bootstrap, tooling or test foundations.
   - Anything cross-repo.
   Batch genuine missing items in one numbered message, or use focused rounds when the user requests a dialogue.
   **For iterative discussions:** maintain one current baseline and a separate dated history of verbatim answers.
   After every answer, reconcile all affected requirements, dependencies, alternatives and active questions in place.
   Retire or replace questions whose premises were resolved or superseded, including their DB entries; keep the history,
   not contradictory current sections. Before asking again, check the full confirmed baseline. Separate decisions the
   user must make from technical facts to verify; never ask the user to guess those facts.
   **PRD versus implementation readiness:** draft the PRD from confirmed user needs, scope and acceptance outcomes;
   unresolved technical verification or sizing does not block that draft. List genuine gaps explicitly.
   Technical discovery can inform feasibility, but neither an old specification nor inspected code substitutes for
   Product approval. Finalize the technical specification against reviewed product requirements, without treating
   the PRD as proof of integration readiness or a delivery commitment.
2. `bin/hw task add title="..." ticket=<ticket-id> worktype=<worktype> description="..."` → T-id. A task that is
   small (one repo, no decision left open in the brief, about an hour of work or less) gets `size=small`: say so to
   the user, who can overrule it.
   Record each confirmed decision with
   `bin/hw log <T> "decision: ..." kind=decision`.
3. Per repo, `bin/hw brief <T> repo=<repo> base=<base> branch=<branch per profile/rules.md>`: it fills
   everything mechanical (context, QA environment from the repo's knowledge file, plan block, done
   criteria) into `profile/briefs/T<id>-<repo>.md` and lists the `<FILL: …>` spots. Write only those:
   goal, decisions (verbatim), open points, acceptance criteria, from confirmed facts only. List open
   points explicitly so the worker asks rather than guesses. `spawn` refuses a brief with any
   `<FILL …>` left.
   When `setup_pending` is set in `profile/config/settings.json`, check the one account the task needs before the
   spawn (e.g. `gh auth status` before a task that raises a PR) as onboarding step 4 does, and record it in `profile.md`.
4. Before the first spawn of a session, read `failure-modes.md` and `playbook.md` (not loaded at start: they apply
   here). `bin/hw spawn <T> repo=<repo> base=<base> branch=<branch per profile/rules.md> brief=profile/briefs/T<id>-<repo>.md hat=plan`
   (branch description: short kebab-case; confirm with the user if it isn't obvious). It picks the
   model from the runtime's config file, the step's own when one is set; its output says which and why.
   A small task starts with `hat=build` instead. A task that only answers a question (root cause, readiness,
   estimate, comparison, a check) and changes no code is one `hat=analyst` session: scaffold its brief with
   `hat=analyst` in step 3; it writes its own plan and a report, and needs no plan check, review, QA or merge. After the plan session: `bin/hw plan check <T>`, read the plan
   against the brief, record `bin/hw plan check <T> ok` (and the user's approval, when they switched it on; with a brief
   per repo, each plan on its own: `repo=<repo>`), then
   spawn `hat=build`. The watcher starts `hat=qa` and `hat=review` after a finished build; spawn them yourself only
   when a wake says so (the build's DONE came to you, one did not start, or you closed the build by hand).
5. Make sure the watcher is running (`bin/hw start` says how on this runtime; `docs/reference.md` "On Claude Code", "On OpenCode"). Tell the user: T-id, session(s),
   worktree, branch and model. Commit the profile.
