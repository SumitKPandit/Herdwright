# Change maps

## AI-DLC repository
Rule: where all five lifecycle skills are installed, plan, build, review and qa follow them, the plan is the change
folder plan in the worktree, and the worker's rules carry the layer.
Lives in: `bin/lib/hwlib.py: AIDLC_SKILLS, USER_SKILLS, aidlc_skills` — detection; `bin/lib/hwemployee.py:
AIDLC_HAT_SKILLS, hat_skills, skill_path, skill_names` — skills per hat; `bin/lib/hw/spawn.py: plan_place_problem,
session_plan_path, hat_kit` — plan place, `HW_PLAN`, the layer; `bin/lib/hw/spawn.py: cmd_brief` and `templates/brief.md` —
the plan file and plan shape a new brief names; `bin/lib/hwdeny.py: own_plan` — the plan session's
writes; `bin/lib/hwlib.py: plan_session_writes` and `bin/lib/hwemployee.py: worktree_unchanged` — its finish;
`templates/aidlc-layer.md` — the overrides; `tests/_load.py` — tests see no installed skills.
Find all: `grep -rln "aidlc\|AIDLC\|HW_PLAN\|plan_session_writes\|USER_SKILLS" bin tests/_load.py; ls templates/aidlc-layer.md`
Checked by: `tests/test_hw_aidlc.py`

## Plan shape
Rule: a plan a build can follow; a Herdwright plan and an AI-DLC plan each have their own checks.
Lives in: `bin/lib/hwlib.py: plan_check_problems, aidlc_plan_problems, plan_lint` — the checks; `bin/hw-plan:
cmd_tick, main` — lint after a tick; `bin/lib/hw/sessions.py: plan_shown` — what `bin/hw plan check` prints.
Find all: `grep -rn "plan_lint\|plan_check_problems\|is_aidlc_plan" bin`
Checked by: `tests/test_hw_plan.py`, `tests/test_hw_aidlc.py: PlanShapeTests`

## Agent adapters
Rule: what differs between coding agents is in one adapter module each; the rest of Herdwright asks the adapter and
names no agent (T530). Every adapter has the same public names (the module is the list), with `None` for "not for this
agent", and takes what it needs of `bin/hw` as arguments.
Lives in: `bin/lib/hwagents.py: AGENTS, DEFAULT, of_session, screen_patterns`; `bin/lib/hwclaude.py`,
`bin/lib/hwopencode.py`; `bin/lib/hwtranscript.py` — what both transcript readers count with; `bin/lib/hw/settings.py:
served_adapter` — whether the coordinator is a session on a server of its own.
Named outside on purpose: `tests/test_agents.py: EXCEPTIONS`, and what it cannot see: `bin/hw-setup` (shell);
`bin/hw-pretool` refuses `bin/hw watch` from the tool named `Bash` only; `bin/lib/hw/spawn.py: cmd_spawn` reads
`effort_by_kind` from the default agent's config on every install.

Adding an agent:

| Write | What |
|---|---|
| `bin/lib/hw<name>.py` | the public names the other adapters have; its guard hands `bin/hw-deny` and `bin/hw-pretool` Claude Code's hook payload, with tool names `bin/lib/hwdeny.py` knows |
| `bin/lib/hwagents.py` | one entry in `AGENTS` |
| `profile.template/config/<KEY>.json` | `{}`, or its `max_running` as Claude Code's has |
| `bin/hw-setup` | its install command, install hint and presence check |
| `bin/lib/hwlib.py: REPO_SKILL_FOLDERS` | only if it keeps skills in a folder of its own |
| `tests/fakes/bin/<name>`, `tests/_e2e.py: MODELS, RUNTIMES` | its fake |

A coordinator woken by its own hooks (`coordinator_kit` is `None`) also needs them wired as `.claude/settings.json`
wires Claude Code's, and `bin/lib/hw/configure.py: cmd_start`'s texts name `claude -p` and the Stop hook.
Find all: `cd tests && python3 -B -m unittest test_agents`
Checked by: `tests/test_agents.py`, `tests/test_e2e_agents.py`

## A session's own transcript
Rule: a spawned session's tokens are counted from the transcript whose first prompt names it (`for session S<id> / task
T<n>`, the first words of its brief), never from the id herdr last reported for its pane: a test or tool a worker runs can
start a nested Claude Code session there (T502). The watcher records a spawned Claude session's id only once that
transcript names the session (an adopted or OpenCode session's id is taken as reported); the index counts the recorded
transcript when it names the session, else the one that does in the project folders of the session's worktree and scratch
folder (the folder name is the working folder with every non-alphanumeric character as `-`), else the recorded one. An index
entry keeps `named` (the number its counted transcript's first prompt names); an entry without it is read again.
Lives in: `bin/lib/hwtranscript.py: brief_names_session, named_in`; `bin/lib/hwclaude.py: _names_session, Reader.named_by,
Reader.session, Reader.own_session, accepts_id`; `bin/hw-history: index_sessions`; `bin/lib/hw/spawn.py: cmd_spawn` — the brief's first
sentence uses `brief_names_session`; `bin/lib/hw/status.py: note_session_id`.
Find all: `grep -rn "claude_session_id\|note_session_id\|brief_names_session\|names_session\|accepts_id" bin`
Checked by: `tests/test_hw_history.py: IndexTests`, `tests/test_hw_tokens.py: SessionIdTests`,
`tests/test_hw_assign.py: SpawnTests.test_the_first_prompt_names_the_session_in_the_words_the_history_reader_matches`

## A worker is compacted in place
Rule: at `worker_compact_tokens` (200,000; 67,000 at least; "off") each agent compacts a worker itself; no program
drives it. Claude Code: `autoCompactWindow` = size + 33,000 and a SessionStart `compact` hook that runs one command
(`hwcompact.reread`, which runs `hwcompact.message`: "read your brief and plan again" first, then the ticked count and
the open step lines, cut at 8,000 characters as Claude Code puts hook output over 10,000 in a file). OpenCode: a plugin runs the same
command after `session.compaction.ended` (not for a sub-agent's session) and reports `blocked` (`hw-employee report`)
on `.failed`; after the canary, `opencode.json` gets `compaction.buffer` = the smaller of the model's input and context
limits, less the size. The watcher says once when a context is still 25,000 past the size.
Lives in: `bin/lib/hwcompact.py`; `bin/lib/hw/spawn.py: hat_kit`; `bin/lib/hwclaude.py: _compacting`; `bin/lib/hwopencode.py: _compaction_plugin,
_compaction_buffer`; `bin/lib/hw/tasks.py: tokens_wanted,
compaction_check`; `bin/lib/hw/watch.py: health_events`
Checked by: `tests/test_hw_compaction.py`, `tests/test_compaction_real.py` (the installed `claude` and `opencode`
against a fake model server, off unless `HERDWRIGHT_REAL_AGENTS=1`: run it after either is updated)

## The coordinator's always-loaded context
Rule: the coordinator, and no worker, gets `manual.md`, `profile.md`, `lessons.md` and `memory/index.md` at every session start; together
they have a word budget. `AGENTS.md` is not among them: it is the repo file, under maintain-context's own budget.
Lives in: `bin/lib/hw/watch.py: manual_file, manual_parts, start_reading, session_start_hook` — Claude Code, one hook per manual
part (a hook past the last part prints nothing: the number of parts depends on the checkout path's length) and per start file; `.claude/settings.json` SessionStart — those hooks, one entry each; `bin/lib/hw/board.py: coordinator_kit`
— OpenCode's `instructions`; `bin/lib/hw/watch.py: context_words` — the budget; `hooks/pre-commit` — the files whose commit runs it; `bin/lib/hw/doctor.py: cmd_tidy` and
`bin/lib/hwtidy.py` — what could be pruned, suggested by `context_line` from 90% of the budget.
Find all: `grep -rln 'manual_file\|manual_parts\|start_reading\|context_words\|session-start\|manual\\\.md' bin .claude/settings.json hooks`
Checked by: `tests/test_hw_coordinator.py: StartTests, KitTests`, `tests/test_hw.py: test_context_budget_check`,
`tests/test_hooks.py: test_the_always_loaded_files_have_a_word_budget`, `tests/test_hw_tidy.py`

## Worker rules kit
Rule: a worker loads core rules, the profile sections for its hat and its charter before its brief; the rest is in
skills it reads on demand (T350). A pre-rename profile's old names in `rules.md` (`{{ZED_HOME}}`, `ZED_*`, `ZED:`,
`zed-*`) render under the current names in the kit; `rules.md` itself is left as written. A profile `## ` section with `<!-- hats: ... -->` on its next line loads only for
those hats; `<!-- not in: <repo> ... -->`, there too, keeps it from workers on those repositories (either order, names
split on spaces or commas). The PR checklist is in build's `raise-pr` skill; the helper scripts are in the shared `helpers` skill
(review, qa) and in `raise-pr` (build). A charter stays under 150 words (`hwemployee.validate_manifest`).
Lives in: `bin/lib/hw/tasks.py: worker_rules_text, hat_kit` — the kit; `bin/lib/hwlib.py: profile_rules_for` — the filter;
`templates/worker-rules.md`, `templates/hats/<hat>/hat.md`, `templates/hats/build/skills/raise-pr/SKILL.md`,
`templates/skills/helpers/SKILL.md`; skill lists `templates/hats/<hat>/capabilities.json` and
`bin/lib/hwemployee.py: AIDLC_HAT_SKILLS`; `profile.template/rules.md` — the marker's note; the user's map of
sections to hats: `profile/bin/check-worker-rules` (profile).
Find all: `grep -rln "profile_rules_for\|worker_rules_text\|hats: \|not in: " bin templates profile.template`
Checked by: `tests/test_hw_worker_rules.py`, `tests/test_hw_worker_skills.py`, `profile/bin/check-worker-rules`

## What a Claude worker starts with
Rule: every call re-reads the start, so a worker starts with only what its hat uses (T446; measured per hat in
`ai-workspace/changes/t446-smaller-session-start/verification.md`: first call 25,300 to 32,900 tokens). Its rules reach it once, as
`--append-system-prompt-file`; the first prompt names no rules file. Seven built-in tools are denied in its settings
file, `Skill` among them, which takes the skill list along: `Skill` denied without `Workflow` makes Claude Code put
the workflow reference into `Workflow`'s schema. So the first prompt names the hat's skills and the folder names
under the worktree's `hwlib.REPO_SKILL_FOLDERS` (not the lifecycle skills). A connector is left out per hat, and per
repository (`not_in`), by `worker.connectors` of the profile (`deniedMcpServers`; denying its tools would leave its manual in the start); the
one name core knows is `Claude in Chrome` (`--no-chrome`). With `claude-artifacts` off Claude Code offers larger
built-in `Artifact` tools, which the profile then denies in `worker.deny_tools`. OpenCode workers are not changed.
Lives in: `bin/lib/hwclaude.py: TOOLS_OFF, launch, prepare, _connectors_off, _guard_settings`; `bin/lib/hw/spawn.py: hat_kit,
cmd_spawn, hat_intro, repo_skills_line`; `templates/worker-rules.md` ("Fan out sparingly"
names no workflow); `profile.template/config/settings.json`; docs/reference.md "On Claude Code".
Find all: `grep -rn "TOOLS_OFF\|connectors_off\|deniedMcpServers\|repo_skills_line" bin`
Checked by: `tests/test_hw_assign.py: RenderedPolicyTests, SpawnTests`, `tests/test_hw_release.py: TemplateDenyTests`,
`tests/test_hw_worker_rules.py: ReachTests.test_fanning_out_names_sub_agents_only`

## A restarted worker's kit
Rule: a worker runs with its whole kit or not at all. After a restart its pane has a new `terminal_id`; the watcher (before it looks at any session) and `start` close it and start the agent again as `spawn` did, on the same conversation, and nothing prompts it before (T533). Anything `spawn` adds to a worker's launch or environment must reach the restart: put it in `hat_kit` or the adapter's `prepare`, `launch` or `start`, which both use, not in `cmd_spawn`. What tells a confirmed worker apart is per agent (the adapter's `runs_kit`: Claude's own `--settings` file, OpenCode's `--session` and `--server`); it is read again `RESTART_SETTLE_SECONDS` after a restart, as `claude --resume` of a conversation it cannot find is ready for a moment and then exits. Of the watcher's state for a restarted session only the dead process's keys are dropped (`cmd_watch`): a new per-session key there is kept unless it is added to that list. `restore_sessions` also marks the dead process's unread `waiting` report read, and calls its `tell` before the commit that records the restart, so the watcher's wake line is saved with the record.
Lives in: `bin/lib/hw/restore.py`; `bin/lib/hw/spawn.py: hat_kit, start_typed_agent, create_workspace`; `bin/lib/hwclaude.py: launch, runs_kit`; `bin/lib/hwopencode.py: start, runs_kit`; `bin/lib/hw/sessions.py: prompt_problem`; `bin/lib/hw/watch.py: cmd_watch, session_start_hook`; `bin/lib/hw/configure.py: cmd_start`; `bin/lib/hwrunner.py: report_resume`; `bin/lib/hwclaude.py: DIALOGS` (the resume question); `bin/lib/hw/store.py: RESTART_SETTLE_SECONDS`.
Find all: `grep -rn "restore_sessions\|restore_problem\|terminal_id\|resume_nothing" bin`
Checked by: `tests/test_hw_restore.py`; `tests/smoke_restart.py` (real herdr and Claude Code, outside the default run).

## A task's expected tokens
Rule: the first `spawn` of a task (no session of it yet) prints `expected tokens for T<id>: … (pass this on to the user
with the start)` before its JSON line:
the 25th-75th percentile of the totals of the other `done` tasks of the same `tasks.size` whose every session is
counted; with fewer than `EXPECTED_MIN_TASKS` (5) such tasks "no history yet (n …; 5 needed)", with no size "no
range, the task has no size". Reads the token index as it is (no refresh). The ready message repeats it (T380). A
queued first spawn started by the watcher carries the line in its started wake entry (T386).
Lives in: `bin/lib/hw/status.py: expected_tokens, EXPECTED_MIN_TASKS, cmd_spawn, ready_message`, `bin/lib/hwconductor.py: start_waiting`; the line itself tells the coordinator to pass it on (no `manual.md` line: its word budget, E7).
Find all: `grep -n "expected_tokens\|EXPECTED_MIN_TASKS" bin/hw bin/lib/hw/*.py`
Checked by: `tests/test_hw_expected_tokens.py: ExpectedTokensTests`, `tests/test_hw_ready.py: ReadyMessageTests`, `tests/test_hw_conductor.py: FreedSlotTests`

## A finished task's ready message
Rule: `bin/hw ready T<id>` prints, after its title, a tokens line (the task total by `fmt_usage`, "none counted" and
sessions not counted as the digest says, then its expected tokens; the token index is refreshed first, T380), then four parts from records only, the latest round of each hat ("round N of M"): what
changed (build's summary; files from read-only git, in the worktree or, once removed, Herdwright's checkout: the
merge commit the task's `merge` event names, else branch against base), how QA proved it (QA verdict and `done` summary), what review found (verdict, finding count,
findings file), then up to three lines worth the user's eyes: review finding lines, QA report cases `skipped` or
`blocked`, `follow-ups` events; "none recorded" / "nothing flagged" when a record is missing. A session's summary is
`sessions.summary` (set by `record_block`); a `done` event names no session, so for sessions recorded before that
column it is the last `done` between the session's own `spawn` and `close` that no other session's `close` followed
(a done may come before its `finish`, T342). Changes no record (T375); the index refresh writes only the history cache.
Lives in: `bin/lib/hw/tasks.py: cmd_ready, ready_message, session_records, changed_files, merge_commit, qa_gaps`; `record_block` —
`sessions.summary` and the `follow-ups` event.
Find all: `grep -n "def cmd_ready\|def session_records\|def changed_files\|def qa_gaps\|'follow-ups'" bin/hw bin/lib/hw/*.py`
Checked by: `tests/test_hw_ready.py: ReadyMessageTests`

## Blockers a fix build answers
Rule: a build after a verdict of `blockers` finishes only when each blocker since the task's last finished build is
named whole (`S<session>#<n>`, or `S<session>` for a file with no readable blocker) in a ticked step of its plan with
`Evidence:`; its first prompt lists the names with one fixed sentence (`ANSWER_BLOCKERS`, 37 words, at most 40). No
charter, rules file or skill carries the rule (T445, Q1282).
Lives in: `bin/lib/hwlib.py: findings_blockers` (reads a draft), `bin/lib/hwemployee.py: blockers_to_answer, unanswered,
blocker_lines, finish`, `bin/lib/hw/sessions.py: hat_intro, ANSWER_BLOCKERS`. The draft formats it reads are written to two other
readers' rules, which must stay in step: `bin/hw-review: FINDING` (a tagged item) and `bin/hw-qa: check_report` (a case
and its `Result:`).
Find all: `grep -rn "blockers_to_answer\|findings_blockers\|ANSWER_BLOCKERS" bin`
Checked by: `tests/test_hw_finish.py: FinishTests` (the blocker tests), `tests/test_hw_employee.py: FindingsInTheFirstPromptTests`

## Session numbers
Rule (T542): `spawn` and `adopt` take a session's number from `reserve_session_number` (one write into
`reserved_session_numbers`: above every session and every reserved number), so two at once never take the same one.
A number whose spawn then failed is not used again. `cmd_spawn` also holds a flock per repo
(`worktree-<repo>.lock`) while it writes the worktree, branch and hooks, since git locks the repo's config for those; it
drops it before the repo's setup recipe. A `sqlite3.IntegrityError` is worded as a broken constraint of an
intact database, never as a restore (`database_failure`).
Lives in: `bin/lib/hw/store.py: SCHEMA, reserve_session_number`; `bin/lib/hw/spawn.py: cmd_spawn`;
`bin/lib/hw/sessions.py: cmd_adopt`; `bin/lib/hwlib.py: database_failure`.
Find all: `grep -rn "reserve_session_number\|INSERT INTO sessions" bin`
Checked by: `tests/test_e2e_watcher.py: KilledWatcher.test_two_spawns_at_once_take_different_session_numbers`,
`KilledWatcher.test_two_spawns_of_one_task_at_once_do_not_share_its_worktree`,
`tests/test_hw.py: HwTests.test_an_adopted_session_takes_no_reserved_number,
test_a_constraint_error_never_suggests_a_restore`

## Queue order
Rule: queued spawns start moved first (latest move first), then tasks with a ticket (`tasks.ticket` not blank), then
the rest, queue order within each; a move or drop is a `conductor` event and lasts until the wait ends. A wait is one
task, hat and build (repo, branch): a spawn or a failed start ends its build's only, so the spawn event's
`on <repo> <branch>` is read (`END_OF_WAIT`); a move or drop covers every build of the task's hat.
Lives in: `bin/lib/hwconductor.py: waiting_for_slot, move_to_head, drop_wait, start_waiting`; `bin/lib/hw/settings.py: require_capacity`
— queues; `cmd_queue` — list, first, drop.
Find all: `grep -rn "waiting_for_slot\|move_to_head\|drop_wait\|cmd_queue" bin`
Checked by: `tests/test_hw_conductor.py: FreedSlotTests`, `tests/test_hw.py: QueueCommandTests`

## A finished build's review and QA
Rule: a build's DONE wakes nobody when its `finish` ran and nothing needs judgment (a PR with no real QA does): the
conductor closes the session and spawns `hat=review` then `hat=qa` with the build's task, repo, base, branch and brief,
after the spawns already waiting; exit 75 queues one, any other refusal is one wake line with the command. A build
whose DONE did wake (`told` in the conductor's alerts) starts nothing, and a later DONE of it wakes too. Any session
sent back after its DONE goes from `finished` back to `running` (`bin/lib/hw/sessions.py: send_prompt`), so it is closed only after
its next DONE is read, never on `finish` alone. A failed
close of a build the conductor has says who starts its review and QA (`close_failed`). Follow-ups and Learnings are
logged as events (`keep_notes`); wrap-up reads
`learnings` from `bin/hw task show`.
A killed watcher (T542): before the close, `tick` marks what the build is due (`review_and_qa_due` in the conductor's
memory); each look starts what is still due for a `closed` build of an open task. `start_review_and_qa` skips a hat
that has a queued wait or a later session for the build's repo and branch, and waits a look while a `spawn` of the task
still runs: `cmd_spawn` holds a flock per task (`spawn_lock_path`; not for analyst) from before its gates to its
session's commit, so a second spawn of the task waits and is then judged against that session.
Lives in: `bin/lib/hwconductor.py: takes_done, start_review_and_qa, close_failed, tick`; `bin/lib/hw/reports.py: report_block, record_block, keep_notes, send_prompt`; `bin/lib/hwlib.py: spawn_lock_path`; `bin/lib/hw/spawn.py: cmd_spawn`
Tell: `.claude/skills/check-workers/SKILL.md`, `.claude/skills/wrap-up/SKILL.md`, `docs/reference.md`
Checked by: `tests/test_hw_conductor.py: ReviewAndQaAfterBuildTests`, `tests/test_e2e_watcher.py: KilledWatcher`,
`tests/test_e2e_wake.py: WhoIsWoken, Judgment, SentBack`,
`tests/test_hw_gates.py: PromptTests`,
`tests/test_e2e_loop.py: Merge, FourSteps` (they drive the conductor-started sessions)

## Standing go-aheads
Rule: three settings, each on unless `settings.json` holds `false` (`hwlib.auto_merge_on`, `auto_plan_approval_on`,
`core_sync_after_merge_on`; `bin/hw configure --auto-merge|--auto-plan-approval|--core-sync-after-merge on|off`).
With plan approval on, `plan check <T> ok` also records a `plan-approve` event "approved by rule" unless
`open=<Product|Design|Business>` is given, the task has an open question or the judged plan session left follow-ups (T475). When a conductor pass closes a review or
QA session, it merges the task's branch with `bin/hw merge <branch>` if it belongs to Herdwright's checkout, is based
on its current branch, is not in it and passes the gate (`clean_unmerged`), then runs `hw-core-sync --apply` (never
`--push`) and `--check`; a refused merge or stopped sync wakes once per reason. Each logs a `conductor` event the
ready message's "Without you:" line reads (`without_you`).
Lives in: `bin/lib/hwlib.py`; `bin/lib/hw/configure.py: cmd_configure, GO_AHEADS, plan_checked, without_you`; `bin/lib/hwconductor.py: clean_unmerged, merge_clean, tick`
Tell: `AGENTS.md` (Core directive 1), `manual.md`, `docs/reference.md`, `templates/aidlc-layer.md`
Checked by: `tests/test_hw_conductor.py: AutomaticMergeTests`, `tests/test_hw_assign.py: FourStepTests`,
`tests/test_hw_configure.py`, `tests/test_hw_ready.py`

## A worker's turn end, as the watcher reports it
Rule: a worker says something only with `hw-employee report`; nothing it prints is read as a report (T543). Each look
reads a session's unread reports (`reports`) first, then its herdr state. `status_events` records a question, blocker or
done (`record_block`; a DONE's Follow-ups and Learnings are rows saved after it, joined by `report_blocks`; `keep_notes`
logs them as `follow-ups` and `learnings` events `S<sid>: <text>` ("none", "None.", "-", "N/A" are not kept) and the
Summary goes to `sessions.summary`, T375) and keeps a wait as `seen["waiting"]`. An idle or done turn with no report in
it is a lapse: `lapse_tick` nudges once with the whole command of each kind (`lapse_nudge`), then wakes the coordinator.
A report read after its turn was settled counts for no turn, and neither does one made before Herdwright's last prompt
(`start_turn`, run by `send_prompt`: a turn can end and the next start between two looks). Every agent's state is taken once at the top of a look
(`live_agents`): before judging an idle/done turn the look takes the state again, and if `state_change_seq` moved, it
leaves the change to the next look (T364). The screen is still read for a usage limit, a login and a permission prompt.
`cmd_spawn` commits the session row as `running` before it hands over the brief, so a look can see a worker idle before
its first prompt; that raises nothing (`is_young`).
Lives in: `bin/lib/hw/watch.py: cmd_watch` — the look; `bin/lib/hw/reports.py: status_events, report_blocks,
record_block` — the reports; `settle_turn, lapse_tick, lapse_nudge, is_young` — the turn's end;
`bin/lib/hwemployee.py: report` (`hw-employee report`) — saves one, for the caller's own session only;
`cmd_spawn` — the row, then the brief; `reports.py: start_turn` — what a prompt ends.
Find all: `grep -n "def cmd_watch\|def settle_turn\|def status_events\|def lapse_tick\|INSERT INTO sessions" bin/hw bin/lib/hw/*.py`
Checked by: `tests/test_hw.py: HwTests.test_watch_reports_fast_turns_once_and_records_first_idle,
test_a_first_turn_ending_mid_look_is_told_from_its_report, test_a_later_turn_ending_mid_look_is_told_from_its_report,
test_a_report_read_after_its_turn_was_settled_does_not_count_for_the_next_turn,
test_a_turn_after_a_wait_with_no_report_is_a_lapse`, `tests/test_e2e_wake.py`,
`tests/test_e2e_loop.py: Reports, Watch.test_a_printed_block_is_not_a_report_and_the_worker_is_nudged`,
`tests/test_hw_employee.py: ReportTests`

## The watcher survives a fault
Rule (T536): the wake queue (`wake_events`) and what the watcher remembers (`watch_memory`: by session id, `conductor`,
`prompted:<session id>`, `keep_awake`, `watching`, `turns`) are tables in `db/hw.db`. A look's connection is its save point (`Look`): one commit
writes the records, the events found so far and the changed memory rows, so a mark saying something was told is never
stored without what tells it. Append an event's line before the commit that stores its mark, and commit before every
call out of the process (the write lock is held only to write). Events are stored as not shown, delivered, then marked
(`deliver`), so a kill in between shows one again and loses none. A quiet look writes nothing (`scan_at` stays in the
watcher's memory); a closed or failed session's memory is deleted, retired events after `KEPT_EVENT_DAYS`. The three
JSON files of an older profile are imported once, at the first `db()` that finds one (`import_watcher_files`,
`import_once`), after a watcher and a waiting turn-end hook of the old code are ended (`stop_old_watcher`,
`stop_old_waiter`: they would go on reading those files). The record files of an older profile (status logs, spend
ledger, suite passes, accepted leftovers) are imported once too, after those, and `PRAGMA user_version` keeps them from
being read again (`import_record_files`; `tests/test_hw.py: OldRecordFilesTests`).
`db()` holds a flock on `db/setup.lock` over the schema
setup, so processes that create the database at once do not collide (T542). A call out of the process that must not
run twice is marked before it and checked after a kill (T542): `deliver_answers` saves `answers_sending` (the state
number, question ids and text) with its claim; a mark found later, with the number unchanged, means Enter only when the
worker's box holds that text (its adapter's `input_box_text`, whitespace aside), the prompt again only into an empty box, and
otherwise a line to the coordinator (the answers are given back when the box holds other text alone); with the number
changed, only the line. Each session's look has its own `try`: a failure is told once
(`look_error` in its alerts) when the same error comes on two looks in a row; the other sessions are still reported.
The PR read runs `gh` with a time limit (`PR_READ_SECONDS`); a timeout reads as "could not be read".
Lives in: `bin/lib/hw/watch.py: Look, deliver, cmd_watch`; `bin/lib/hw/reports.py: queue_write, queue_due, queue_delivered, queue_lost,
store_events`; `bin/lib/hw/store.py: import_once, import_watcher_files`; `bin/lib/hwconductor.py: tick`; `pr_snapshot`.
Checked by: `tests/test_hw.py: WatcherStateTests, HwTests.test_one_failing_session_does_not_hide_the_others,
test_pr_snapshot_gives_up_on_a_hanging_gh, test_processes_that_create_the_database_at_once_all_succeed`,
`tests/test_e2e_watcher.py: KilledWatcher`

## The watcher tells a fault
Rule (T401, from the T398 fault drill): a session whose agent is missing from `GONE_LOOKS` looks in a row in which
herdr answered (`live_agents()` is `HERDR_UNREACHABLE` when it failed; an empty list counts) is closed as `hw close S<n> keep-worktree keep-scratch` (through `hw_cli`), with one GONE event;
external sessions keep their `→ gone` line and are never closed. A watcher killed between that close and its line:
the next look raises the line before it drops the closed session's memory (`gone_looks` reached, no `gone_told`). A PR gh cannot read on `PR_UNREAD_LOOKS` polls in a
row is told once, and again when it can be read; a PR turning CONFLICTING (on the first look too; UNKNOWN keeps the
last known value) is told once per change. A lock file that cannot be parsed reads as `CORRUPT_LOCK`: held by an
unknown session, so acquiring needs `--take-over` and every message says corrupt. `lock` waits at most
`LOCK_GUARD_WAIT` for the guard and names the pid written in it (`LockGuardHeld`, which `start` reports as such, not as another
session's lock, and calls itself read-only only when it does not hold the lock).
Lives in: `bin/lib/hw/watch.py: gone_events, gone_line, cmd_watch, pr_events, read_lock, describe, require_lock, take_lock_guard, cmd_lock,
cmd_start, live_agents`.
Checked by: `tests/test_hw.py: HwTests.test_a_session_whose_agent_stays_gone_is_closed_with_one_event,
test_no_session_is_closed_while_herdr_cannot_be_reached, test_a_pr_unread_three_times_in_a_row_raises_one_event,
test_a_pr_that_turns_conflicting_raises_one_event, test_a_corrupt_lock_is_not_acquired_without_take_over,
test_a_held_lock_guard_ends_lock_with_the_holders_pid, test_a_session_is_closed_when_herdr_answers_with_no_agent_at_all,
test_start_with_the_lock_guard_held_says_so_not_that_another_session_holds_the_lock`, `tests/test_e2e_loop.py: test_a_vanished_pane_is_reported_once`

## The stall alarm
Rule: a working session, or one idle or done on a reported wait (`seen["waiting"]`, T425: a hung background
run never starts its next turn), raises STALL after `STALL_MINUTES` awake minutes with no progress mark (its start or its own
plan file's last change; an older plan never lengthens it). Time asleep is left out (T393): `time_asleep` reads the
OS clocks since boot that count and skip sleep (macOS `CLOCK_MONOTONIC` - `CLOCK_UPTIME_RAW`, Linux `CLOCK_BOOTTIME` -
`CLOCK_MONOTONIC`), kept per session in `watch_memory` as `asleep_at` when a mark is first seen. No such clocks, a
reboot since, or sleep before the watcher saw the mark: counted as wall time. A stall that lasts is told again every
2 × `STALL_MINUTES` of wall time (`stall_at`, T401). A waiting one's line names the wait ("STALL: waiting on ...").
Lives in: `bin/lib/hw/watch.py: health_events, time_asleep, seconds_asleep_since, output_files_since`.
Checked by: `tests/test_hw.py: HwTests.test_the_stall_alarm_does_not_count_time_the_machine_slept,
test_a_worker_waiting_on_its_own_run_is_not_nudged_and_a_working_one_still_stalls, test_a_long_wait_raises_one_stall,
test_a_long_wait_is_reported_again_every_hour, test_a_long_wait_that_still_writes_files_raises_no_stall,
test_an_idle_worker_without_a_wait_raises_no_stall, test_a_stall_that_lasts_is_reported_again_every_hour`;
`tests/test_e2e_loop.py: Watch.test_a_worker_waiting_past_the_stall_limit_wakes_the_coordinator`

## What the README says
Rule: every block of the README and `docs/reference.md` names what backs it, and some tests hold its exact sentences and commands.
Lives in: `tests/test_readme_claims.py: ReadmeClaims` — markers, table paths, stated limits; `tests/test_hw_worker_skills.py:
ReadmeTests` — `README_SENTENCES`; `tests/test_hw_pretool.py: test_the_commands_the_coordinators_own_documents_name_keep_to_the_grammar`
— its commands; `tests/test_hw_repo_instructions.py: test_no_shipped_file_calls_agents_md_the_manual`. Each opens `README.md` and
`docs/reference.md` by path (`test_readme_claims.py: USER_DOCS`). Pointers to reference sections: `bin/lib/hwpublic.py: ScanError` message, `profile.template/profile.md`, `manual.md`,
docstrings in `bin/lib/hwdeny.py` and `bin/lib/hwemployee.py`.
A tool's install command lives twice: `docs/reference.md` "Install" step 1 and `bin/hw-setup: install_command` (macOS;
`install_line` prints it, and setup runs the same command after the user's yes; Homebrew's it runs in two steps from
`homebrew_installer`, download then run, since `bash -c "$(curl ...)"` exits 0 on a failed download);
`tests/test_hw_setup.py: test_each_missing_tool_is_named_with_its_install_line_and_fails_the_run` (the four tools),
`test_one_runtime_is_enough_and_none_fails_the_run` (claude, opencode) and
`test_github_installs_gh_and_homebrew_under_one_yes_then_logs_in` (Homebrew) fail when they differ.
`docs/install.sh` repeats two things of `bin/hw-setup`, as it runs before the code is there: the wait for Apple's
installer (`wait_for_apple_tools`) and the download address of the repository.
Find all: `grep -rn "README" tests/*.py bin manual.md profile.template | grep -v write`

## A new user (no profile): the first run
Rule: no `profile.md` in the profile folder means a first run: `start` asks for one thing, a name, and
`bin/hw first-run <name>` makes branch `profile/<name>` from `main` and a minimal profile on it (no template
`projects.json`; `rules.md` from `templates/first-run-rules.md`; `setup_pending` in `config/settings.json`), committed
and not pushed. With no git identity it stops before changing anything and names the two `git config` commands to run. Repos are added when a task names one (`bin/hw repo add`, a repo's top folder and a plain name only); the first sets `worktree_root` beside it.
`start` shows SETUP PENDING from the first task until onboarding runs `bin/hw setup-done`. Onboarding runs on request.
Lives in: `bin/lib/hw/configure.py: cmd_start` — `first_run_note`, no lock, and the SETUP PENDING line; `cmd_first_run`, `cmd_setup_done`,
`cmd_repo`; `session_start_hook` — no start files; `require_profile` — guards `db`, `cmd_lock`, `cmd_ack`,
`cmd_configure`, `cmd_name --set`, `cmd_repo`; `old_profile_variable_note` — an upgrade is not a new user;
`coordinator_kit` — a temporary folder on OpenCode; `step_choice` seed, `store_config` seed and `install_runtime` —
template settings before a profile; `projects` — no `config/projects.json`; `bin/hw-setup` — the "no profile yet" note;
`manual.md` (session start), `.claude/skills/onboarding/SKILL.md` (description, step 3, wrap-up),
`.claude/skills/new-task/SKILL.md` (branch naming, unknown repo, a needed account), README "Quick start", "Install" 5,
"Your first task".
Find all: `grep -rn "profile.md\").exists\|require_profile()\|first_run\|setup_pending\|FIRST RUN" bin; grep -n "first-run\|onboard" manual.md README.md bin/hw-setup`
Checked by: `tests/test_hw_coordinator.py: StartTests`, `tests/test_hw.py: FirstRunTests, RepoAddTests`,
`tests/test_hw_worker_rules.py: FirstRunRulesTests`, `tests/test_e2e_loop.py: FirstRun`,
`tests/test_hw_rename.py: OldNamesInACheckout`, `tests/test_hw_setup.py`

## What waits on the user
Rule: one list. An open question, a task in `waiting_user` with no open question, a plan awaiting the user's approval
(not while a plan session writes that plan again) and a task in `pr_open` wait on the user, and so does an expired
login: one item with no task while the watcher's memory of an open session holds `login_expired` (`login_check`); it is
the one item never notified. A worker's question (one
with a session) is left off for `QUESTION_HOLD_MINUTES`, so whatever must not quote it early reads the list, never the
`questions` table. An open task with no running session says "waiting", with the reason taken from the list or the slot
queue or a held answer (`waiting_for_a_slot`, read once per render: the queue's query scans the event history, so
never call it per task; `waiting_note`). `start` caps every kind but questions (`render_brief`). Each item new to the list is notified once (`notify_new`, on every `notify_waiting` and watcher
look): the `notified` table holds it while it stays listed, keyed `Q<n>` or `T<n> <kind>`, and it is committed before
herdr is called, so one herdr does not show is not retried. A command that changes the list calls `notify_waiting`.
Lives in: `bin/lib/hw/status.py: needs_input, login_expired_items, notify_new`; `bin/lib/hw/watch.py: login_check`; `bin/lib/hwrunner.py: notify`. The list is read by `render_digest`, `render_status`,
`board_data`, `bin/lib/hw/doctor.py: render_brief` and `bin/lib/hw/tasks.py: cmd_next`; `plan_awaits_approval`; `waiting_note`;
`bin/lib/hwlib.py: plan_recorded` — a plan's check or approval since it was written, shared with `build_wait_problem`.
Find all: `grep -rn "needs_input\|waiting_user\|plan_recorded\|plan_awaits_approval" bin`
Checked by: `tests/test_hw_board.py: OneListTests, HoldTests, WaitingTests, NotifyTests, BoardColumnTests`, `tests/test_hw.py: HwTests`

## A question's options
Rule: a question's ask, then options, `* Label: why` the recommended one and `- Label: why` the others, all or
nothing; recommended first. A worker's question is stored as text and parted by newlines or ` || ` only when the
board is read: its Needs input item then has `text` `Q<n> <ask>`. `bin/hw next` prints it as a `question Q<n>` block
(T434). Only Engineering questions carry options.
Lives in: `bin/lib/hw/status.py: OPTION_PART, question_parts, question_item` — the board; `bin/lib/hw/tasks.py: question_block, cmd_next` — the brought item; `templates/worker-rules.md`
("Report status") — the form workers write.
Find all: `grep -n "OPTION_PART\|question_parts\|\[\*-\]" bin/hw bin/lib/hw/*.py`
Checked by: `tests/test_hw_board.py: BoardColumnTests` (option tests), `tests/test_hw.py` (`test_next_*`)

## Board stage columns
Rule: each open task sits in one stage column, from its state and its sessions' hats; the page draws the columns in
the order `/board.json` lists them.
Lives in: `bin/lib/hw/status.py: BOARD_COLUMNS, HAT_COLUMNS, NOT_STARTED, DONE_CARDS, board_column` — the rule; `board/index.html`
— names no column. A new hat (`bin/lib/hwemployee.py: hat_names`) needs a `HAT_COLUMNS` entry.
Find all: `grep -n "HAT_COLUMNS\|BOARD_COLUMNS" bin/hw bin/lib/hw/*.py`
Checked by: `tests/test_hw_board.py: BoardColumnTests`

## Board weekly figure
Rule: the header shows the median price-weighted tokens (`input + 2×cache_write + 0.05×cache_read + 5×output`) per done
task, this ISO week and last by `tasks.updated_at`, with the count; a task with no session, or a session without tokens
in its `spend` record, is left out. The server composes the whole line; the page only draws it.
Lives in: `bin/lib/hw/status.py: TOKEN_WEIGHTS, weekly_line` — the rule; `board/index.html: draw` — the line and its
hover title; `bin/lib/hw/board.py: board_code` — a running board is replaced when `bin/hw`, `hwlib.py` or a part
changes (in a part `__file__` is `bin/hw`); `docs/reference.md`, "The board".
Checked by: `tests/test_hw_board.py: WeeklyFigureTests, BoardPageTests, BoardStartTests`

## Worktree setup recipe
A repo's `"setup"` in `projects.json` (a shell command, or `{"cmd", "timeout"}`; `""` = asked, none needed) runs once in
each worktree spawn creates, after the git guard and before the workspace, with `HW_REPO_PATH` and `HW_TASK`. A failure
stops the spawn (event, no session, worktree kept); the marker `hw-setup-pending` in the worktree's git dir makes the
next spawn retry. A worktree spawn did not create, or a project run in place, never runs it. Asked once by new-task.
Lives in: `bin/lib/hw/spawn.py: setup_worktree, cmd_spawn` (step 1), `cmd_repo` (`repo setup`); runs through
`bin/hw-checks: run_shell`; `.claude/skills/new-task/SKILL.md` (repo bullet), `profile.template/config/projects.json`,
`docs/reference.md` "Your first task" 1 and 3.
Find all: `grep -rn "setup_worktree\|WORKTREE_SETUP_PENDING\|repo setup" bin .claude docs`
Checked by: `tests/test_hw_assign.py: SpawnTests` (recipe tests), `tests/test_hw.py: RepoAddTests`,
`tests/test_hw_repo_instructions.py: ToolInsideItselfTests.test_new_task_asks_a_repos_recipe_once`

## Coordinator memory (T460)
Rule: the coordinator's conversation is kept without being asked, folded at the next start into topics (rules to
`lessons.md`, facts to `knowledge/`, never core), deleted only after every write; the start index stays inside the
context budget, and so do lessons (one that does not fit waits in `lessons-waiting.md`, retried each fold); a
compacted session is pointed back to its short-term file. A `.folding` file older than `FOLD_CUT_OFF_SECONDS` was left
by a stopped fold: `previous_memories` renames it `<session>-cut-off.md` and it is folded again. Forgetting by use (T481): code counts, with no model call, when
a topic is shown (`memory show`), listed by `memory search`, or written by a fold; a topic unused for
`MEMORY_FORGET_AFTER_FOLDS` folds leaves the start index and is condensed once (in the fold), and stays in its file and
in `memory search`. The record is `profile/.cache/memory-use.db` (not committed); a lost record forgets nothing.
Lives in: `bin/lib/hw/memory.py: remember_prompt, remember_reply` (from `bin/lib/hw/watch.py: cmd_hook` turn-start and arm); `previous_memories,
fold_in_background, memory_fold, fold_answer, write_lessons, write_topics, consolidate, write_index, forgotten_topics,
condense_forgotten_topics, use_record` (from `bin/lib/hw/configure.py: cmd_start`, which words the forgotten-topics note);
`bin/lib/hwuse.py: UseRecord` (counts folds and use; names nothing of memory);
`memory_index, memory_search, cmd_memory`; `bin/lib/hw/watch.py: start_reading` names `profile/memory/index.md`, so `.claude/settings.json`
has a third start-file hook.
OpenCode runs no hook that keeps a turn: `bin/lib/hw/board.py: open_coordinator` leaves a mark (`served_mark`) and the
next `start` writes the short-term file from the agent's database (`memory.py: keep_served_conversations`;
`bin/lib/hwopencode.py: conversation`, `None` for Claude Code; a wake sent while a turn runs is part of that turn,
which the database's `idle` rows tell, and what is said after it goes below that turn's reply).
A fold asks the install's agent (`memory.py: ask_model`, each adapter's `ask`); no tool, hook or listed session may come
of it. Why one failed is kept in `fold_failed_file` and said by the next `start`. After an OpenCode update run
`tests/test_memory.py: RealOpenCodeFold`.
Find all: `grep -rn "memory" bin/hw bin/lib/hw .claude/settings.json`
Checked by: `tests/test_memory.py`, `tests/test_hw_use.py`

## Who answered a question (T477)
Rule: an answer is the user's unless Herdwright gave it itself (`--herdwright`); a worker is told whose it is, and a
brief notes the user's under "Decisions already made by the user" and Herdwright's under "Decisions Herdwright made".
Lives in: `bin/lib/hw/store.py: SCHEMA` and `bin/lib/hwlib.py: ensure_session_schema` — `questions.answered_by`;
`bin/lib/hwlib.py: HERDWRIGHT_ANSWER, answerer, answer_line, take_answers, task_answers` — the wording;
`bin/lib/hw/tasks.py: answer_question, cmd_q` and `bin/lib/hw/sessions.py: cmd_relay, note_decision,
HERDWRIGHT_DECISIONS_HEADING` — recording; `bin/lib/hwemployee.py: answers` — `hw-employee answers --task`.
Find all: `grep -rn "answered_by\|HERDWRIGHT_ANSWER\|answerer\|answer_line" bin`
Checked by: `tests/test_hw_coordinator.py: RelayTests`

## The long-lived watcher, waking and acks (T477, T548)
Rule: one watcher per profile runs outside the coordinator's session, under its keeper (`watch --keep`); `start`, every
`bin/hw hook` mode and `hw-pretool` start whichever is missing. On Claude Code it only stores events: the
turn-end hook (`hook arm`, holding `waiter.lock`) delivers what is due (`queue_due`: never shown, or due again), else the watcher types it into the pane, only into an
empty input box, and types a delivered one once more (`queue_lost`) when no turn has ended since. The keeper, its
watcher and what they run never write the lock (`NO_HEAL`), and `hw-pretool` starts no keeper on OpenCode (its
environment has no session id). A turn's end retires the events that turn had in front of it; the coordinator never
runs `bin/hw watch` itself unless the stop-guard just asked, once. OpenCode wakes from the watcher and acks by hand (`WAKE_HEADING`,
`due_by_reply`). The keeper holds the computer awake (`hold_wanted`), not the watcher.
Claude Code facts (v2.1.355, seen on a throwaway herdr session): a turn that ends in an API error runs `StopFailure`,
not `Stop`; `/compact` runs no `Stop` and leaves async hooks alive; exiting ends them; `/clear` and a new start give the
same pane a new session id. `herdr agent prompt` submits whatever is already typed, refuses a `blocked` agent and
accepts an `idle` one with a menu open; `herdr notification show` answers `shown: false` with no client attached.
Lives in: `bin/lib/hwlib.py: ensure_keeper, flock_held`; `bin/lib/hwclaude.py: input_box_is_empty`; `bin/lib/hw/doctor.py: ensure_watcher,
keep_watcher, arm_watcher`; `bin/lib/hw/watch.py: cmd_watch, hold_wanted, deliver_to_pane, standing_check,
wait_for_events, login_check, cmd_hook`; `bin/lib/hw/reports.py: store_events, queue_due, queue_delivered, queue_lost,
queue_end_turn`; `bin/lib/hw/lock.py: heal_lock`; `bin/hw-pretool: main, watcher_problem`;
`bin/lib/hw/configure.py: cmd_start, cmd_help`;
`bin/lib/hwrunner.py: notify`; `manual.md` "Watch"; `.claude/skills/check-workers/SKILL.md` step 3;
`docs/reference.md` "On Claude Code".
Find all: `grep -rn "ensure_keeper\|ensure_watcher\|queue_delivered\|queue_end_turn\|stop_guard_asked_path\|watcher_problem\|bin/hw ack" bin manual.md docs .claude`
Checked by: `tests/test_e2e_watcher.py: ClaudeWatcher`, `tests/test_hw_standing.py: StandingTests`, `tests/test_e2e_wake.py`,
`tests/test_hw.py: HwTests`, `tests/test_hw_pretool.py: PretoolTests`, `tests/smoke_watcher.py` (real `claude`, by hand)

## Where a task branch starts (T477)
Rule: a new branch starts at from= when given, else at the newer of `origin/<base>` and the local `<base>` (origin's
when they diverged, said in one line); a reused worktree behind that start is fast-forwarded when its branch has no
commits of its own and no tracked changes, else named and left.
Lives in: `bin/lib/hw/settings.py: branch_start, has_ref, is_ancestor`; `bin/lib/hw/spawn.py: cmd_spawn, catch_up`.
Find all: `grep -n "branch_start\|catch_up" bin/lib/hw/*.py`
Checked by: `tests/test_e2e_loop.py: Spawn`

## Spawn refuses a brief once (T477)
Rule: every problem of a brief (placeholders, missing sections, an analyst's report and evidence paths) is named in
one refusal.
Lives in: `bin/lib/hw/spawn.py: brief_problems, analyst_brief_paths, cmd_spawn`.
Find all: `grep -n "brief_problems\|analyst_brief_paths" bin/lib/hw/spawn.py`
Checked by: `tests/test_hw_assign.py: SpawnTests, AnalystTests`, `tests/test_e2e_loop.py: Brief`

## A build's plan records (T477)
Rule: a build's first prompt cites its plan's recorded check and approval (or says approval is off), so it does not ask.
Lives in: `bin/lib/hwlib.py: plan_record, plan_recorded, plan_records_line`; `bin/lib/hw/sessions.py: hat_intro`.
Find all: `grep -rn "plan_records_line\|plan_record(" bin`
Checked by: `tests/test_hw_assign.py: FourStepTests`

## Core PR gate and the suite stamp (T478)
Rule: a core PR is opened only when the full suite passed on the head's code and every task in its commits has a clean
review and QA by non-authors; a merge into a Herdwright checkout needs the suite record too, a push never does. A PR from
`main` has a tree no verdict names (core reaches it by cherry-picks), so the check is the commits' tasks (`T<n> | `), not the tree; a commit that names no task is ignored (T490).
Rule (T527): a pass counts once per code (`bin/lib/hwlib.py: core_tree`, for verdicts too).
A test that reads the content of a change folder must have its check made by `hwgates.plan_file_problem`, which scans
the lines added there since the run (today: the secret scan of `test_hw_worker_skills.py: OwnDiffTests`).
Lives in: `tests/run_parallel.py: run_recorded, reused` — the only writer of a record, a row of `suite_passes` (per-code
lock, `--rerun`);
`bin/lib/hwgates.py: suite_tools, suite_record, record_suite, drop_suite, plan_file_problem, suite_problem, relied_on,
merge_problems(suite=, at=), carried_problems, pr_problems, gate_reason(pr=), pr_gate_reason` — the rules;
`bin/lib/hw/sessions.py: cmd_gate, gate_suite, cmd_merge` — `gate check --suite|--pr --base`, `gate suite` (runs this
checkout's runner in the target's `tests/`), `merge`; `hooks/reference-transaction` and
`bin/lib/hwconductor.py: clean_unmerged` — merges ask for it; `bin/hw-pr: cmd_create` — opens the PR; `bin/lib/hwdeny.py` —
a build's `gh pr create` passes `pr=True`; `bin/hw-pretool: commands_problem` — the coordinator's refusal;
`templates/hats/qa/hat.md` — QA runs `gate suite` in its scratch clone (`bin/lib/hwlib.py: is_herdwright_checkout`).
Find all: `grep -rn "suite_record\|suite_problem\|pr_problems\|--suite\|core_tree" bin hooks templates tests/run_parallel.py`
Checked by: `tests/test_run_parallel.py: SuiteRecordTests`, `tests/test_hw_gates.py: SuiteStampTests, PullRequestGateTests,
MergeGateTests, HwCheckoutMergeTests, CoreTreeTests, MergeHookTests, MergeHookEndToEndTests`,
`tests/test_hw_pr.py: CreateTests`, `tests/test_hw_deny.py`, `tests/test_hw_pretool.py`,
`tests/test_hooks.py: ReferenceTransaction`, `tests/test_hw_conductor.py: AutomaticMergeTests` (their record: `tests/_stamp.py`)

## Saved profiles of older releases (T478)
Rule: every change opens a profile and database made by an older release without losing or breaking anything.
Lives in: `tests/old_profiles/<tag>/` — `profile/` (every file of a profile made by the tag's own `bin/hw`, but `.cache/` and
the database) and `hw.sql` (its dump), paths as `/saved`, one fixed timestamp, nothing personal;
`tests/old_profiles/make.py <tag>` — builds the tag (`git archive`), runs its `first-run`, `repo add`, `task add`, `q add`,
`q answer`, `log`, `configure`, `name --set`, adds the closed sessions no command makes, and refuses to write a file holding a
machine path, an email or a term of the profile's public deny list.
Find all: `ls tests/old_profiles; grep -n "READS\|ELSEWHERE" tests/test_hw_old_profiles.py`
Add a release: `python3 tests/old_profiles/make.py <tag>`, add it to `TAGS` in the test. A new command of `bin/hw` is read in `READS` or named in `ELSEWHERE` with its reason (a test fails until it is).
Checked by: `tests/test_hw_old_profiles.py` (`BreakingChangeIsCaughtTests` proves a renamed column or a dropped settings key fails it)
