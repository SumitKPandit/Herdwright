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

## A session's own transcript
Rule: a spawned session's tokens are counted from the transcript whose first prompt names it (`for session S<id> / task
T<n>`, the first words of its brief), never from the id herdr last reported for its pane: a test or tool a worker runs can
start a nested Claude Code session there (T502). The watcher records a spawned Claude session's id only once that
transcript names the session (an adopted or OpenCode session's id is taken as reported); the index counts the recorded
transcript when it names the session, else the one that does in the project folders of the session's worktree and scratch
folder (the folder name is the working folder with every non-alphanumeric character as `-`), else the recorded one. An index
entry keeps `named` (the number its counted transcript's first prompt names); an entry without it is read again.
Lives in: `bin/hw-history: brief_names_session, names_session, ClaudeFiles.named_by, ClaudeFiles.transcript_of,
index_sessions, transcript_names_session`; `bin/lib/hw/spawn.py: cmd_spawn` — the brief's first sentence uses
`brief_names_session`; `bin/lib/hw/status.py: note_session_id`.
Find all: `grep -rn "claude_session_id\|note_session_id\|brief_names_session\|names_session" bin`
Checked by: `tests/test_hw_history.py: IndexTests`, `tests/test_hw_tokens.py: SessionIdTests`,
`tests/test_hw_assign.py: SpawnTests.test_the_first_prompt_names_the_session_in_the_words_the_history_reader_matches`

## Token cap hold
Rule: a task at its token cap (cap set, caps not lifted, total reached) gets no new session and no prompt.
Lives in: `bin/lib/hw/tasks.py: token_cap_hold` — the rule; `cmd_spawn`, `send_prompt`, `deliver_answers`, `cmd_relay` — each
refuses or skips a held task; `token_cap_check` — the watcher's question and stop prompt, once per crossing (a new cap, a cap holding again after a lift, or its question answered).
Find all: `grep -n "token_cap_hold\|task_over_cap" bin/hw bin/lib/hw/*.py`
Checked by: `tests/test_hw_tokens.py`

## Per-session token checks in the watcher
Rule: the watcher checks every live session's tokens on each look: the task's cap (`token_cap_check`) and a build's
hand-over level (`handover_check`); each prompts a working session once and keeps what it did in the `alerts` dict.
Lives in: `bin/lib/hw/watch.py: health_events` — calls both; `tokens_wanted` — when the index is refreshed; `handover_level`,
`HANDOVER_TOKENS`, `HANDOVER_IGNORED`; `bin/lib/hwemployee.py: handover`; `bin/lib/hwconductor.py: handed_over_sessions,
replace_handed_over` (needs the watcher's `idle` set); `bin/lib/hw/sessions.py: hat_intro` — the fresh build's note line.
Find all: `grep -rn "handover\|token_cap_check" bin`
Checked by: `tests/test_hw_tokens.py`, `tests/test_hw_handover.py`, `tests/test_hw_employee.py: HandoverTests`,
`tests/test_hw_conductor.py: HandoverTests`

## The coordinator's always-loaded context
Rule: the coordinator, and no worker, gets `manual.md`, `profile.md`, `lessons.md` and `memory/index.md` at every session start; together
they have a word budget. `AGENTS.md` is not among them: it is the repo file, under maintain-context's own budget.
Lives in: `bin/lib/hw/watch.py: manual_file, manual_parts, start_reading, session_start_hook` — Claude Code, one hook per manual
part and per start file; `.claude/settings.json` SessionStart — those hooks, one entry each; `bin/lib/hw/board.py: coordinator_kit`
— OpenCode's `instructions`; `bin/lib/hw/watch.py: context_words` — the budget; `hooks/pre-commit` — the files whose commit runs it; `bin/lib/hw/doctor.py: cmd_tidy` and
`bin/lib/hwtidy.py` — what could be pruned, suggested by `context_line` from 90% of the budget.
Find all: `grep -rln 'manual_file\|manual_parts\|start_reading\|context_words\|session-start\|manual\\\.md' bin .claude/settings.json hooks`
Checked by: `tests/test_hw_coordinator.py: StartTests, KitTests`, `tests/test_hw.py: test_context_budget_check`,
`tests/test_hooks.py: test_the_always_loaded_files_have_a_word_budget`, `tests/test_hw_tidy.py`

## Worker rules kit
Rule: a worker loads core rules, the profile sections for its hat and its charter before its brief; the rest is in
skills it reads on demand (T350). A pre-rename profile's old names in `rules.md` (`{{ZED_HOME}}`, `ZED_*`, `ZED:`,
`zed-*`) render under the current names in the kit; `rules.md` itself is left as written. A profile `## ` section with `<!-- hats: ... -->` on its next line loads only for
those hats. The PR checklist is in build's `raise-pr` skill; the helper scripts are in the shared `helpers` skill
(review, qa) and in `raise-pr` (build). A charter stays under 150 words (`hwemployee.validate_manifest`).
Lives in: `bin/lib/hw/tasks.py: worker_rules_text, hat_kit` — the kit; `bin/lib/hwlib.py: profile_rules_for` — the filter;
`templates/worker-rules.md`, `templates/hats/<hat>/hat.md`, `templates/hats/build/skills/raise-pr/SKILL.md`,
`templates/skills/helpers/SKILL.md`; skill lists `templates/hats/<hat>/capabilities.json` and
`bin/lib/hwemployee.py: AIDLC_HAT_SKILLS`; `profile.template/rules.md` — the marker's note; the user's map of
sections to hats: `profile/bin/check-worker-rules` (profile).
Find all: `grep -rln "profile_rules_for\|worker_rules_text\|hats: " bin templates profile.template`
Checked by: `tests/test_hw_worker_rules.py`, `tests/test_hw_worker_skills.py`, `profile/bin/check-worker-rules`

## What a Claude worker starts with
Rule: every call re-reads the start, so a worker starts with only what its hat uses (T446; measured per hat in
`ai-workspace/changes/t446-smaller-session-start/verification.md`: first call 25,300 to 32,900 tokens). Its rules reach it once, as
`--append-system-prompt-file`; the first prompt names no rules file. Seven built-in tools are denied in its settings
file, `Skill` among them, which takes the skill list along: `Skill` denied without `Workflow` makes Claude Code put
the workflow reference into `Workflow`'s schema. So the first prompt names the hat's skills and the folder names
under the worktree's `hwlib.REPO_SKILL_FOLDERS` (not the lifecycle skills). A connector is left out per hat by
`worker.connectors` of the profile (`deniedMcpServers`; denying its tools would leave its manual in the start); the
one name core knows is `Claude in Chrome` (`--no-chrome`). With `claude-artifacts` off Claude Code offers larger
built-in `Artifact` tools, which the profile then denies in `worker.deny_tools`. OpenCode workers are not changed.
Lives in: `bin/lib/hw/spawn.py: CLAUDE_TOOLS_OFF, CLAUDE_IN_CHROME, claude_launch, worker_connectors_off, hat_kit, cmd_spawn,
hat_intro, repo_skills_line`; `bin/lib/hwdeny.py: claude_settings`; `templates/worker-rules.md` ("Fan out sparingly"
names no workflow); `profile.template/config/settings.json`; docs/reference.md "On Claude Code".
Find all: `grep -rn "CLAUDE_TOOLS_OFF\|connectors_off\|deniedMcpServers\|repo_skills_line" bin`
Checked by: `tests/test_hw_assign.py: RenderedPolicyTests, SpawnTests`, `tests/test_hw_release.py: TemplateDenyTests`,
`tests/test_hw_worker_rules.py: ReachTests.test_fanning_out_names_sub_agents_only`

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

## Queue order
Rule: queued spawns start moved first (latest move first), then tasks with a ticket (`tasks.ticket` not blank), then
the rest, queue order within each; a move or drop is a `conductor` event and lasts until the wait ends.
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
logged as events (`keep_notes`), also from a screen block its `done:` status line already recorded; wrap-up reads
`learnings` from `bin/hw task show`.
Lives in: `bin/lib/hwconductor.py: takes_done, start_review_and_qa, close_failed, tick`; `bin/lib/hw/reports.py: report_block, record_block, keep_notes, send_prompt`
Tell: `.claude/skills/check-workers/SKILL.md`, `.claude/skills/wrap-up/SKILL.md`, `docs/reference.md`
Checked by: `tests/test_hw_conductor.py: ReviewAndQaAfterBuildTests`, `tests/test_e2e_wake.py: WhoIsWoken, Judgment, SentBack`,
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

## The coordinator's conversation is compacted
Rule: at `compaction_level()` tokens (`coordinator_compact_tokens`, 100,000 when absent, 0 = off) the desktop app
compacts at a turn's end with nothing queued and no card open, once per growth past the level; the compaction is a turn
of the runtime's own on both (Claude Code: the prompt `/compact`; OpenCode: `POST /api/session/<id>/compact`), so the
queue holds later messages. A Claude Code terminal coordinator (OpenCode has no such hook) is told once by `hook turn-start` (`compaction_notice`, mark file
`.cache/compaction-told`). `render_brief` names plans awaiting approval and queued spawns for the start after it.
Lives in: `app/src/main/coordinator/coordinator.ts: compactIfDue, startTurn`; `claude-code.ts` and `opencode.ts: compact`,
the `context` driver event; `app/src/main/main-view.ts: openMainView` (asks `bin/hw compaction-level`);
`bin/lib/hw/tasks.py: compaction_level, cmd_compaction_level, compaction_notice, render_brief`
Checked by: `app/test/coordinator.test.ts`, `app/test/main-view.test.ts`, `tests/test_app.py: RealClaudeCode, RealOpenCode`,
`tests/test_hw_coordinator.py: CompactionLevelTests, StartTests`, `tests/test_hw.py: HwTests` (turn-start)

## A worker's turn end, as the watcher reports it
Rule: each look reads a session's status file first, then judges its herdr state; a status-file report wins and the
screen only adds what the file lacks (`block_known`). A QUESTION or BLOCKED the status file asked this turn makes the
screen's next block of that kind, with no more items, its copy, whatever its words (`status_copy`: workers summarise
the status line, the screen drops code marks and wraps); a turn end clears it, and a line read after its turn was
settled counts for no turn (it would swallow the next turn's block). DONE is not paired: only its screen
copy carries Follow-ups and Learnings (T370); `record_block` keeps Follow-ups and Learnings as `follow-ups` and `learnings` events `S<sid>: <text>` ("none", "None.", "-", "N/A" are not kept) and the
Summary on `sessions.summary` (T375). Every agent's state is taken once at the top of a look
(`live_agents`) and its screen is read later, so before judging an idle/done turn from the screen the look takes
the state again: if `state_change_seq` moved during the screen reads, it judges nothing and leaves the change to the
next look (T364). The Claude Code transcript's last text (`turn_text`, which `turn_wait` uses to tell this turn's
HW:WAITING) is read with the screen, before that re-check, and passed in: read later, a turn that ended in between
would be judged by the next turn's text (T371). `cmd_spawn` commits the session row as `running` before it hands over the brief, so a look can
see a worker idle before its first prompt; that raises nothing (`is_young`). The status file is read from a byte
offset kept with a hash of the bytes before it (`status_read` in watch-alerts): a file rewritten with `>` no longer
matches and is read again from its start; an old line count (`status_lines`) is turned into an offset once (T401).
Lives in: `bin/lib/hw/watch.py: cmd_watch` — the look; `status_events, new_status_lines, status_blocks` — the status file;
`settle_turn, turn_text, turn_wait, scan_working, parse_block, status_copy, block_known, record_block` — the screen at a turn's end; `lapse_tick, is_young` — no block;
`cmd_spawn` — the row, then the brief.
Find all: `grep -n "def cmd_watch\|def settle_turn\|def new_status_lines\|def lapse_tick\|INSERT INTO sessions" bin/hw bin/lib/hw/*.py`
Checked by: `tests/test_hw.py: HwTests.test_watch_reports_fast_turns_once_and_records_first_idle,
test_a_first_turn_ending_mid_look_is_reported_from_the_status_file, test_a_later_turn_ending_mid_look_is_reported_from_the_status_file,
test_a_reworded_screen_copy_of_a_status_question_is_no_second_question,
test_a_status_question_read_after_its_turn_was_settled_does_not_swallow_the_next_turns_question,
test_a_turn_is_judged_by_its_own_text_when_the_next_turn_ends_after_the_recheck`, `tests/test_e2e_wake.py`,
`tests/test_e2e_loop.py: test_a_question_whose_screen_copy_is_reworded_is_reported_once`,
`tests/test_hw.py: HwTests.test_a_status_file_rewritten_shorter_is_read_from_its_start,
test_a_status_file_rewritten_longer_is_read_from_its_start, test_a_line_count_kept_before_the_upgrade_is_not_read_again`

## The watcher survives a fault
Rule (T399, from the T398 fault drill): the state files in `.cache` (`wake-queue.json`, `watch-state.json`,
`watch-alerts.json`) are written whole (`write_state`: tmp + `os.replace`); one that cannot be parsed is moved to
`<name>.corrupt`, its default used, and a `STATE FILE CUT` event says so (`read_state`; the wake queue's note goes
in unshown, so the next reader shows it). Each session's look has its own `try`: a failure is told once
(`look_error` in its alerts) when the same error comes on two looks in a row; the other sessions are still reported.
The PR read runs `gh` with a time limit (`PR_READ_SECONDS`); a timeout reads as "could not be read".
Lives in: `bin/lib/hw/settings.py: read_state, write_state, wake_queue, cmd_watch, pr_snapshot`.
Checked by: `tests/test_hw.py: HwTests.test_a_cut_state_file_is_moved_aside_and_reported_once,
test_a_cut_wake_queue_is_moved_aside_and_reported, test_one_failing_session_does_not_hide_the_others,
test_pr_snapshot_gives_up_on_a_hanging_gh`

## The watcher tells a fault
Rule (T401, from the T398 fault drill): a session whose agent is missing from `GONE_LOOKS` looks in a row in which
herdr answered (`live_agents()` is `HERDR_UNREACHABLE` when it failed; an empty list counts) is closed as `hw close S<n> keep-worktree keep-scratch` (through `hw_cli`), with one GONE event;
external sessions keep their `→ gone` line and are never closed. A PR gh cannot read on `PR_UNREAD_LOOKS` polls in a
row is told once, and again when it can be read; a PR turning CONFLICTING (on the first look too; UNKNOWN keeps the
last known value) is told once per change. A lock file that cannot be parsed reads as `CORRUPT_LOCK`: held by an
unknown session, so acquiring needs `--take-over` and every message says corrupt. `lock` waits at most
`LOCK_GUARD_WAIT` for the guard and names the pid written in it (`LockGuardHeld`, which `start` reports as such, not as another
session's lock, and calls itself read-only only when it does not hold the lock). The wake-queue guard still blocks.
Lives in: `bin/lib/hw/watch.py: gone_events, cmd_watch, pr_events, read_lock, describe, require_lock, take_lock_guard, cmd_lock,
cmd_start, live_agents`.
Checked by: `tests/test_hw.py: HwTests.test_a_session_whose_agent_stays_gone_is_closed_with_one_event,
test_no_session_is_closed_while_herdr_cannot_be_reached, test_a_pr_unread_three_times_in_a_row_raises_one_event,
test_a_pr_that_turns_conflicting_raises_one_event, test_a_corrupt_lock_is_not_acquired_without_take_over,
test_a_held_lock_guard_ends_lock_with_the_holders_pid, test_a_session_is_closed_when_herdr_answers_with_no_agent_at_all,
test_start_with_the_lock_guard_held_says_so_not_that_another_session_holds_the_lock`, `tests/test_e2e_loop.py: test_a_vanished_pane_is_reported_once`

## The stall alarm
Rule: a working session, or one idle or done on its recorded HW:WAITING (`seen["waiting"]`, T425: a hung background
run never starts its next turn), raises STALL after `STALL_MINUTES` awake minutes with no progress mark (its start or its own
plan file's last change; an older plan never lengthens it). Time asleep is left out (T393): `time_asleep` reads the
OS clocks since boot that count and skip sleep (macOS `CLOCK_MONOTONIC` - `CLOCK_UPTIME_RAW`, Linux `CLOCK_BOOTTIME` -
`CLOCK_MONOTONIC`), kept per session in watch-alerts as `asleep_at` when a mark is first seen. No such clocks, a
reboot since, or sleep before the watcher saw the mark: counted as wall time. A stall that lasts is told again every
2 × `STALL_MINUTES` of wall time (`stall_at`, T401). A waiting one's line names the wait ("STALL: waiting on ...").
Lives in: `bin/lib/hw/watch.py: health_events, time_asleep, seconds_asleep_since, output_files_since`.
Checked by: `tests/test_hw.py: HwTests.test_the_stall_alarm_does_not_count_time_the_machine_slept,
test_a_worker_waiting_on_its_own_run_is_not_nudged_and_a_working_one_still_stalls, test_a_long_wait_raises_one_stall,
test_a_long_wait_is_reported_again_every_hour, test_a_long_wait_that_still_writes_files_raises_no_stall,
test_an_idle_worker_without_a_wait_raises_no_stall, test_a_stall_that_lasts_is_reported_again_every_hour`;
`tests/test_e2e_loop.py: Watch.test_a_worker_waiting_past_the_stall_limit_wakes_the_coordinator`

## The team chat
Rule: one task post by the coordinator per team task (the unique index `team_chat_one_post_per_task`), every other message a reply to it; a message is never updated or deleted (the two triggers in `store.py: SCHEMA`) and keeps the speaker's name and colour as said; posting adds no event and changes no count; a non-team task has no chat (`hwchat.is_team_task`).
Lives in: `bin/lib/hwchat.py` (`post`, `post_task`, `thread`, `channel`), the table in `bin/lib/hw/store.py: SCHEMA`, `bin/lib/hw/chat.py` (`hw chat show|say`), `bin/lib/hw/board.py` (`/chat.json`, `/chat/T<n>.json`), `bin/lib/hw/status.py: board_data` (`team_mode`); the window's page `app/src/renderer/team-chat-model.ts`, `team-chat-view.ts`, `team-chat-words.ts` (tests `app/test/team-chat-model.test.ts`, `window-checks.ts`); `docs/reference.md` "Your team"; `hw help` in `bin/lib/hw/configure.py`.
Voice: the coordinator's lines are `hwchat.WORDS`, said through `hwchat.announce` (guarded) at `tasks.py: cmd_task`, `sessions.py: cmd_merge, plan_recorded, cmd_relay` and `hwconductor.py: replace_handed_over`; a teammate speaks with `hw-employee say|chat` (`hwemployee.py: say, chat`) and her rules get `hwchat.rules_text` (`hwteam.rules_block`, `spawn.py: hat_kit`).
Tests: `tests/test_hw_chat.py`, `tests/test_hw_board.py: ChatEndpointTests, BoardTeamModeTests`, `tests/test_hw_employee.py: SayTests`, `tests/test_hw_team_spawn.py: TeammateChatRulesTests`, `ChatLineTests` in `test_hw_conductor.py`, `test_hw_gates.py`, and the relay and approval tests in `test_hw_coordinator.py`, `test_hw_assign.py`.
Find all: `grep -rn "team_chat_messages\|hwchat" bin tests docs ai-workspace`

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
`test_without_homebrew_it_is_installed_first_under_the_same_yes` (Homebrew) fail when they differ.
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
Rule: an open question, and a task in `waiting_user` with no open question, wait on the user. The board adds a plan
awaiting the user's approval (not while a plan session writes that plan again) and a task in `pr_open`.
Lives in: `bin/lib/hw/status.py: render_digest` — `status`'s "Waiting on you"; `bin/lib/hw/status.py: needs_input, plan_awaits_approval` — the
board's Needs input strip; `bin/lib/hwlib.py: plan_recorded` — a plan's check or approval since it was written, shared
with `build_wait_problem`.
Find all: `grep -n "waiting_user\|plan_recorded\|plan_awaits_approval" bin/hw bin/lib/hw/*.py bin/lib/hwlib.py`
Checked by: `tests/test_hw.py: HwTests.test_status_prints_one_line_per_task_with_a_session_count`, `tests/test_hw_board.py: BoardColumnTests`

## A question's options
Rule: a question's ask, then options, `* Label: why` the recommended one and `- Label: why` the others, all or
nothing; recommended first. A worker's question is stored as text and parted by newlines or ` || ` only when the
board is read: its Needs input item then has `text` `Q<n> <ask>` and `options`. `bin/hw next` brings it into the
app's conversation as a `question Q<n>` block (T434); choosing one sends `answerMessage` as a typed answer does. Only
Engineering questions carry options.
Lives in: `bin/lib/hw/status.py: OPTION_PART, question_parts, question_item` — the board; `app/src/main/reply.ts: question` — the
chat's block, the same rule; `bin/lib/hw/tasks.py: question_block, cmd_next` — the brought item; `templates/worker-rules.md`
("Report status") — the form workers write.
Find all: `grep -n "OPTION_PART\|question_parts\|\[\*-\]" bin/hw bin/lib/hw/*.py app/src/main/reply.ts`
Checked by: `tests/test_hw_board.py: BoardColumnTests` (option tests), `tests/test_hw.py` (`test_next_*`),
`app/test/reply.test.ts`, `app/test/reply-question.test.ts`, `app/test/window-checks.ts` (brought plan)

## Board stage columns
Rule: each open task sits in one stage column, from its state and its sessions' hats; the page draws the columns in
the order `/board.json` lists them.
Lives in: `bin/lib/hw/status.py: BOARD_COLUMNS, HAT_COLUMNS, NOT_STARTED, DONE_CARDS, board_column` — the rule; `board/index.html`
— names no column. A new hat (`bin/lib/hwemployee.py: hat_names`) needs a `HAT_COLUMNS` entry. The desktop app draws
the same columns a second time (`app/src/renderer/board-view.ts`, its five-cards-then-"+N more" rule in
`app/src/renderer/board.ts: BoardModel.stage`, as `board/index.html: limited`) and names the in-progress stages for its
Board row (`app/src/renderer/board.ts: IN_PROGRESS_STAGES`, T427 Q2a): a renamed or added stage changes it too.
Find all: `grep -n "HAT_COLUMNS\|BOARD_COLUMNS" bin/hw bin/lib/hw/*.py; grep -rn "IN_PROGRESS_STAGES\|CARDS_SHOWN\|CARD_LIMIT" app/src board`
Checked by: `tests/test_hw_board.py: BoardColumnTests`; `app/test/board-model.test.ts`, `app/test/window-checks.ts`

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

## A teammate's memory (T506)
Rule: a teammate's `Learnings:` wait as dated lines in `team/<handle>/learnings.md` (short-term); when `FOLD_AFTER_LINES`
(5) wait, the next step started for her runs `team fold <handle>` detached, which sets the file aside, has the model gather the
lines into topic files `team/<handle>/memory/<topic>.md` (long-term), and deletes the lines only after every write succeeded
(a failed fold puts them back in front of newer ones; a fold never makes her folder). Use is counted by code in
`profile/.cache/team-memory/<handle>.db` (`UseRecord`, not archived with her): a topic is used when built into a working
memory or added to by a fold; unused for `FORGET_AFTER_FOLDS` (5) folds it is condensed once and its file kept. A session's
working memory (`working_memory`, no model) is her newest waiting lines, then topics sharing words with the task, within
`TEAMMATE_MEMORY_WORDS`, whole entries. `keep_notes` remembers a learning only the first time its event is logged, so a folded
line is not added again. Zed's own memory is separate (next section) and shares only `write_topics`, `condense_forgotten_topics`,
`fold_answer`, `ask_model` and `UseRecord`.
Lives in: `bin/lib/hwteammemory.py` (topics, ranking, working memory, use record; pure); `bin/lib/hw/memory.py: team_fold,
team_fold_model, team_fold_in_background, put_back`; `bin/lib/hw/team.py: cmd_team` (`fold`); `bin/lib/hw/spawn.py: cmd_spawn,
hat_kit`; `bin/lib/hw/reports.py: keep_notes`; `bin/lib/hwteam.py: memory_text, remember`.
Find all: `grep -rn "learnings.md\|team_fold\|working_memory\|hwteammemory" bin tests`
Checked by: `tests/test_hw_team_memory.py`, `tests/test_hw_team_spawn.py: TeammateMemoryTests`

## Coordinator memory (T460)
Rule: the coordinator's conversation is kept without being asked, folded at the next start into topics (rules to
`lessons.md`, facts to `knowledge/`, never core), deleted only after every write; the start index stays inside the
context budget, and so do lessons (one that does not fit waits in `lessons-waiting.md`, retried each fold); a
compacted session is pointed back to its short-term file. Forgetting by use (T481): code counts, with no model call, when
a topic is shown (`memory show`), listed by `memory search`, or written by a fold; a topic unused for
`MEMORY_FORGET_AFTER_FOLDS` folds leaves the start index and is condensed once (in the fold), and stays in its file and
in `memory search`. The record is `profile/.cache/memory-use.db` (not committed); a lost record forgets nothing.
Lives in: `bin/lib/hw/memory.py: remember_prompt, remember_reply` (from `bin/lib/hw/watch.py: cmd_hook` turn-start and arm); `previous_memories,
fold_in_background, memory_fold, fold_answer, write_lessons, write_topics, consolidate, write_index, forgotten_topics,
condense_forgotten_topics, use_record` (from `bin/lib/hw/configure.py: cmd_start`, which words the forgotten-topics note);
`bin/lib/hwuse.py: UseRecord` (counts folds and use; names nothing of memory, so a teammate's memory reuses it, T506);
`memory_index, memory_search, cmd_memory`; `bin/lib/hw/watch.py: start_reading` names `profile/memory/index.md`, so `.claude/settings.json`
has a third start-file hook. OpenCode has no capture yet.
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

## Watcher arming and acks on Claude Code (T477)
Rule: the Stop hook arms the watcher and, at a turn's end, retires the events that turn had in front of it (one
delivered mid-turn waits for the turn that reads it); the coordinator never runs `bin/hw watch` itself unless the
stop-guard just asked, once. OpenCode keeps acking by hand (`WAKE_HEADING`, `due_by_reply`).
Lives in: `bin/lib/hw/reports.py: queue_end_turn, due_by_turn` — the ack; `bin/lib/hw/watch.py: cmd_hook` — arm and
stop-guard (its stamp `hwlib.stop_guard_asked_path`); `bin/hw-pretool: watcher_problem` — the refusal;
`bin/lib/hw/configure.py: cmd_start, cmd_help` — the watcher and un-acked lines; `manual.md` "Watch";
`.claude/skills/check-workers/SKILL.md` step 3; `docs/reference.md` "On Claude Code".
Find all: `grep -rn "queue_end_turn\|stop_guard_asked_path\|watcher_problem\|bin/hw ack" bin manual.md docs .claude`
Checked by: `tests/test_hw.py: HwTests`, `tests/test_hw_pretool.py: PretoolTests`, `tests/test_hw_assign.py: WatcherAndStartTests`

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
Rule (T527): a pass counts once per code. "The code" (`bin/lib/hwlib.py: core_tree`, for verdicts too) leaves out
`profile/` in a Herdwright checkout and, anywhere, `PLAN_FILE_KINDS` under `CHANGE_FOLDERS`. The gate and the merge
compare the code only; the runner alone refuses to reuse a pass made with other tools (`hwgates.SUITE_TOOLS`).
A test that reads the content of a change folder must have its check made by `hwgates.plan_file_problem`, which scans
the lines added there since the run (today: the secret scan of `test_hw_worker_skills.py: OwnDiffTests`).
Lives in: `tests/run_parallel.py: run_recorded, reused, run_and_record` — the only writer of a record (per-code lock, `--rerun`);
`bin/lib/hwgates.py: suite_tools, suite_record, record_suite, plan_file_problem, suite_problem, relied_on,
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
the database) and `hw.sql` (its dump), paths as `/saved`, one fixed timestamp, nothing personal (the tags have no `app/`);
`tests/old_profiles/make.py <tag>` — builds the tag (`git archive`), runs its `first-run`, `repo add`, `task add`, `q add`,
`q answer`, `log`, `configure`, `name --set`, adds the closed sessions no command makes, and refuses to write a file holding a
machine path, an email or a term of the profile's public deny list.
Find all: `ls tests/old_profiles; grep -n "READS\|ELSEWHERE" tests/test_hw_old_profiles.py`
Add a release: `python3 tests/old_profiles/make.py <tag>`, add it to `TAGS` in the test. A new command of `bin/hw` is read in `READS` or named in `ELSEWHERE` with its reason (a test fails until it is).
Checked by: `tests/test_hw_old_profiles.py` (`BreakingChangeIsCaughtTests` proves a renamed column or a dropped settings key fails it)

## Teammates and the picking rule (T483)
Rule: with team mode on, `spawn` gives each step to a free teammate whose roles include it, by `hwteam.pick_teammate`, with no
model call; the builder of a task never takes its review or QA, a pin is kept unless that rule forbids it, and the team's size
replaces `max_running`. A task keeps the mode it started in (`is_team_task`). Off: no teammate, no pick, `require_capacity` as
before. The builder rule is the per-person twin of the author's-verdict refusals (`hwemployee.finish`, `hwgates.independent`),
which are by hat and stay.
Lives in: `bin/lib/hwteam.py` — the files, the rule, pins, memory text; `bin/lib/hw/team.py` — `team list|check|pick|pin|unpin|pins` (`pin` and `unpin` hold no coordinator lock: the app's Board writes them, T509; `pins --json` is the app's read, with `pick_for`'s outcome and reason per pin),
`team_task`, `require_teammate` (a wait queues as a full house does: `hwconductor.TEAM_WAIT`, which `start_waiting` does not stop at),
`teammate_model`, `tokens_this_month` (the text list's figure and `team list --json`'s `tokens_this_month`, with a row per task; the Team page's `compactTokens`, `usage()` in `team-view.ts` read it, T510); `bin/lib/hw/spawn.py: cmd_spawn, hat_kit` — the pick before `require_capacity`, her name
(`<handle>-<hat>-t<id>`), model, effort, voice card and memory in the rules, the `sessions.teammate` column
(`hwlib.SESSION_COLUMNS`); `bin/lib/hw/sessions.py: hat_intro` — her `skills:` list, told after the hat's own skills sentence (T499; told, not held: nothing refuses a skill outside it, and an empty list adds nothing); `cmd_spawn` makes her memory folder with `hwroster.ensure_memory_folder` after the pick and capacity checks (T499; a file written by hand has none); `bin/lib/hwconductor.py: fresh_session_args` — a replacement build is hers; `bin/lib/hw/reports.py:
keep_notes` — her Learnings go into `team/<handle>/learnings.md`; `bin/lib/hw/configure.py` — `--team-mode`, the report and
digest lines. The app gives a step to one teammate in the Board's task detail (T509): `app/src/main/pin-change.ts` (`changePin`: one `team pin|unpin` command, `readPins`: `team pins --json`; IPC `pin:change`, `pin:read`), `app/src/renderer/pin-model.ts` (`pinsShown`: a row per hat of `team list --json`'s `roles`, every teammate offered, the command's reason kept), `pin-words.ts`, the "Pins" section of `board-view.ts: detail`, read and redrawn by `inbox-view.ts`. Like the Team page it holds no team rule.
Find all: `grep -rn "teammate\|team_mode\|hwteam" bin docs`
Checked by: `tests/test_hw_team.py` (`PinTests`, `PinReadTests`), `app/test/pin-change.test.ts`, `pin-model.test.ts`, `window-checks.ts` (Pins), `tests/test_hw_team_spawn.py`, `tests/test_hw_configure.py: TeamModeTests`,
`tests/test_hw_conductor.py: TeamSessionTests`, `tests/test_hw_old_profiles.py: TeamAddedTests`

## Restarting a failed teammate session once, and parking a waiting one (T500)
Rule: a teammate's `running` session whose agent stayed gone (`watch.py: gone_events`) is closed and restarted once per task and
hat for the same teammate (`sessions.py: restart_once`, counted from `conductor` events `<hat> restart…`; a refused or queued restart
counts); a second failure asks the user (`add_question`, task-level). A session waiting on the user or on Herdwright is `parked`
(`hwteam.PARKED_SESSION`, set by `team.py: team_facts` unless herdr shows the pane working) and does not keep her busy in
`pick_teammate`; `open_steps` and `team_sweep` still count it (it is still hers). Her answer is held while she has another open
step that is not parked (`hwconductor.on_other_step`, used by `reports.py: deliver_answers`, `sessions.py: cmd_relay` and
`hwconductor.held_answers`). Not restarts: a finished session, a waiting one (`replace_gone` on its answer), a usage limit, the
token cap. Team mode off: a gone worker is only closed and told.
Find all: `grep -rn "PARKED_SESSION\|on_other_step\|restart_once\|teammate_on_other_step" bin`
Checked by: `tests/test_hw_team_restart.py`, `tests/test_e2e_team.py`, `tests/test_hw_team.py: PickingRuleTests`

## The starter team on the first team-mode turn-on (T507)
Rule: `configure --team-mode on` makes three Mid all-rounders (`hwroster.start_team`, names and colours from `propose`, each by `hire`)
only when `hwroster.has_teammate_files` is false: no `team/*.md` of any status or validity and no entry in `team/.archive/`; a bare
memory folder is no profile. All or none, made before `team_mode` is stored; the text answer gains one `starter team made:` line, `--json` none.
Lives in: `bin/lib/hwroster.py` (`has_teammate_files`, `start_team`, `STARTER_SIZE`), `bin/lib/hw/configure.py: cmd_configure`.
Find all: `grep -rn "start_team\|has_teammate_files" bin tests docs`
Checked by: `tests/test_hw_team_starter.py`, `tests/test_hw_configure.py: TeamModeTests`

## A teammate's voice (traits) and face (T505)
Rule: a teammate may hold `traits:` (up to three of the eight in `hwvoice.TRAITS`, ticked in the dialog, never typed) and `face:`
(a number the window draws; none: her letter on her colour); a picture of her own is `team/<handle>/face.png` in her memory
folder, so `archive` and `rehire` carry it. The voice card of a teammate with traits is made by `hwvoice.voice_card` and replaced
whole by the next `--traits`; a file with card text and no `traits:` is written by hand, so `--traits` refuses it
(`card_by_hand` in the JSON tells the dialog). `bin/hw` judges every picture (first bytes, square, 512 x 512, 300 KB:
`hwface.check_picture`); the app only makes a centred 256 x 256 PNG of what the user picks and never loads a path (CSP): the main
process adds `face_image` (a data URL) in place of each `face_file` of `team list --json`, `/workers.json` and the chat JSON
(`face-image.ts: addFaceImages, withFaceImages`). A chat message keeps the name and colour it was said with, but its face is read
when the chat is read (`hwchat.with_faces`). One module decides what a face is: `face-look.ts: faceLook` (picture, else drawing of
the number, else letter); `face.ts: face` draws it on all three circles (sidebar, Team page, team chat).
Lives in: `bin/lib/hwvoice.py` (traits, card, proposal), `bin/lib/hwface.py` (number and picture checks, proposed block of six, `face_file`, `faces_of`; not in hwroster.py, which hwchat could not import without a cycle),
`bin/lib/hwteam.py` (`traits`, `face` header keys), `bin/lib/hwroster.py` (`hire`, `amend`, `read_picture`,
`replace_card`, `propose`), `bin/lib/hw/team.py` (the flags, `team_list` keys `traits`, `face`, `face_file`, `card_by_hand`,
`trait_names`, `max_traits`), `bin/lib/hwchat.py`, `bin/lib/hw/board.py: teammate_shown`; the app: `app/src/main/face-image.ts`
(`Pictures`, `addFaceImages`), `team-change.ts` (`voiceAndFace`), `main.ts` (`team:pick-face`), `app/src/renderer/face-look.ts`,
`face.ts`, `roster-model.ts` (`voice`, `face` of the dialog), `roster-view.ts`, `team-model.ts`, `team-view.ts`, `app.css`.
Find all: `grep -rn "face_image\|face_file\|faceLook\|hwvoice\|hwface\|card_by_hand" bin app/src docs`
Checked by: `tests/test_hw_team_voice.py`, `tests/test_hw_chat.py: ThreadTests`, `tests/test_hw_board.py: WorkersTeammateTests`,
`app/test/face.test.ts`, `face-image.test.ts`, `roster-model.test.ts` ("voice and face"), `team-change.test.ts`, `team-model.test.ts`,
`app/test/window-checks.ts` (the real dialogs, the Team page, the sidebar)

## Hiring, editing and removing a teammate; the levels (T489)
Rule: `bin/hw team propose|add|edit|remove|rehire` are the only writers of `profile/team/` (the Settings page runs them and
copies none of their rules; `spawn` also makes the empty memory folder of a teammate written by hand, `ensure_memory_folder`); a teammate's file is replaced whole or not at all, a removed teammate and their memory move to
`team/.archive/<handle>/` (at once if idle, else `status: leaving` until their last session closes: `team_sweep`, called by
`cmd_close` and `team remove`), and a teammate with no `model`/`effort` of their own follows their seniority level, read at
each step start: for each of model and effort, given to `spawn`, then the file's own, then the level's, then the step's.
Levels are `configure --level junior|mid|senior`, stored as `levels` beside `steps` in the runtime's config file.
Lives in: `bin/lib/hwroster.py` (the writes), `bin/lib/hwteam.py` (`teammate_from_text`, `slug_for`, `COLOUR`, `PROPOSED_NAMES`),
`bin/lib/hw/team.py` (`team_propose|add|edit|remove|rehire`, `team_sweep`, `team_list`'s `former`, `roles`, `open_steps`,
`last_active`, `level_model`, `level_effort`, `teammate_model`), `bin/lib/hw/settings.py: level_own_read` (the one level
lookup; `level_own_choice` ends the command on a refused value, `level_problems` lists them for the JSON), `bin/lib/hw/configure.py` (`--level`, `levels` and `level_problems` in `configure --json`), `bin/lib/hw/sessions.py: cmd_close` (the
sweep); the app: `app/src/main/team-change.ts`, `settings.ts` (`level` flag), `app/src/renderer/roster-model.ts`,
`roster-view.ts`, `settings-model.ts` (`GROUPS` levels, `levelProblems`), `settings-view.ts`, `settings-words.ts`, `app.css`.
Find all: `grep -rn "level_own_read\|level_own_choice\|level_problems\|team_sweep\|hwroster\|level_model\|PROPOSED_NAMES" bin app/src docs`
Checked by: `tests/test_hw_team_hiring.py`, `tests/test_hw_configure.py: ConfigureLevelsTests, StaleLevelTests`,
`tests/test_hw_team_spawn.py: LevelFollowTests`, `app/test/roster-model.test.ts`, `levels.test.ts`, `team-change.test.ts`,
`app/test/window-checks.ts` (the real dialogs)

## The Skills group and the Advanced fold of the Settings page (T508)
Rule: a teammate's own `skills:` line is set only by `bin/hw team edit <handle> --skills a,b` (`--clear skills` empties it; a name's shape is the only check, as in `teammate_from_text`). The page offers only `team list --json`'s `user_skills`: folders with a `SKILL.md` in `hwlib.USER_SKILLS` less every skill a hat follows (`hwemployee.user_level_skills`, from `skill_names()` and `AIDLC_HAT_SKILLS`); hat skills and a repository's own are never offered. A name in her file that is not offered is kept, shown as "also kept", written back unchanged. Levels moved into a collapsed Advanced fold under the group list (`GroupDefinition.advanced`); the roster dialog's own "Advanced" override is a different thing.
Lives in: `bin/lib/hw/team.py` (`EDIT_FLAGS`, `CLEARABLE`, `user_skills`), `bin/lib/hwroster.py: amend` (`list_text`), `bin/lib/hwemployee.py: user_level_skills`; the app: `team-change.ts` (`skills` of an edit), `settings-model.ts` (`skillsRows`, `SKILLS`, `Apply` takes a team change too), `settings-view.ts` (`skillRows`, `fold`), `settings-words.ts`, `app.css`.
Find all: `grep -rn "user_skills\|user_level_skills\|skillsRows\|foldOpen" bin app/src docs`
Checked by: `tests/test_hw_team_hiring.py: EditSkillsTests`, `tests/test_hw_team.py: TeamListAsJson`, `app/test/skills-group.test.ts`, `team-change.test.ts`, `settings-model.test.ts`, `app/test/window-checks.ts` (`skillsSave`, `advancedFold`, `advancedKept`)
