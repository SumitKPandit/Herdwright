# Glossary

| Term | Meaning | Code names | Where |
|---|---|---|---|
| hat | the role a worker session wears: plan, build, review, qa, analyst | `hat`, `HW_HAT` | `templates/hats/`, `bin/lib/hwemployee.py: hat_names` |
| brief | what a worker is told about its task, with its Plan section | `brief`, `brief_plan_file` | `templates/brief.md`, `bin/lib/hwlib.py` |
| runner | what workers run in (today herdr): starts, prompts, reads and closes them; only its module runs it | `hwrunner` | `bin/lib/hwrunner.py` |
| runner's server | herdr's headless server (`herdr server`), which every runner command needs; the desktop app keeps it running | `start_server`, `runner start`, `keepRunnerServer` | `bin/lib/hwrunner.py`, `app/src/main/runner-server.ts` |
| plan file | the checklist a build follows and ticks | `sessions.plan`, `session_plan` | `bin/lib/hwlib.py` |
| AI-DLC repository | one where all five lifecycle skills are installed; its hats follow them | `aidlc_skills`, `AIDLC_HAT_SKILLS` | `bin/lib/hwlib.py`, `bin/lib/hwemployee.py` |
| change folder plan | an AI-DLC change's plan, `ai-workspace/changes/<change>/plan.md` in the worktree | `CHANGE_FOLDER_PLAN`, `HW_PLAN` | `bin/lib/hwlib.py`, `bin/lib/hwdeny.py: own_plan` |
| finish | the end of a hat session: checks the plan, records a verdict | `finish` | `bin/lib/hwemployee.py` |
| verdict | a review's or QA's result: `clean` or `blockers` | `VERDICTS` | `bin/lib/hwemployee.py` |
| ready message | the short message on a finished task: what changed, how QA proved it, what review found, lines worth the user's eyes | `cmd_ready` | `bin/hw` |
| core / profile | shared code on `main` / one user's data, never on `main` | `PROFILE_ENTRY`, `core_tree` | `bin/lib/hwlib.py` |
| token figure | a session's, step's or task's tokens: input, output, cache-write, cache-read kept apart, then the total | `fmt_usage`, `TOKEN_PARTS`, `session_tokens`, `task_tokens` | `bin/hw`, `bin/hw-history` (the one transcript reader and its index) |
| expected tokens | the token range a task will likely use: the middle half of the totals of past done, fully counted tasks of its size (at least 5), or why there is none; shown at its first spawn and in the ready message | `expected_tokens`, `EXPECTED_MIN_TASKS` | `bin/hw` |
| token cap | tokens (all four kinds) a task may use before the watcher stops it and asks the user; per task, off until set, liftable for one or every task | `tasks.token_cap`, `token_caps` (settings), `token_cap_check`, `token_cap_hold` | `bin/hw` |
| hand-over | a build whose context reached the level saves its state in a note and is replaced by a fresh build on the same worktree | `handover_tokens` (settings), `handover_check`, `handover` events, `replace_handed_over` | `bin/hw`, `bin/lib/hwemployee.py: handover`, `bin/lib/hwconductor.py` |
| hand-over note | what a handing-over build leaves the fresh one: where it is, what is half done; `profile/briefs/T<id>-handover-S<n>.md`, never committed | `handover_note` | `bin/lib/hwlib.py` |
| context | the size of a session's last API call (input + cache read + cache write) in its own transcript | `last_context`, the index's `context` | `bin/hw-history` |
| coordinator use | the coordinator session's own tokens, reported apart from every task | `coordinators.json`, `C<n>` index entries, `coordinator_tokens`, `coordinator_line` | `bin/hw-history`, `bin/hw: record_coordinator` |
| tidy proposal | the numbered items `bin/hw tidy` prints (duplicate, enforced, stale), kept until `tidy apply` uses them once; a stale item is rewritten by hand, never applied | `hwtidy.proposals`, `.cache/tidy.json`, `tidy_apply` | `bin/lib/hwtidy.py`, `bin/hw: cmd_tidy` |
| start | a session's first API call: the context it starts from, in tokens (input + cache write + cache read) | `token_rows` (`starts`) | `bin/hw-history: insights` |
| re-read | a file read again within one transcript (by Read, or cat/head/tail/sed with a plain path word; not a redirection target or `sed -i`), in characters | `shell_read_paths`, `character_rows` (`re-reads`) | `bin/hw-history: insights` |
| long output | a shell result over `LONG_OUTPUT_CHARS` (10,000) characters | `LONG_OUTPUT_CHARS`, `character_rows` | `bin/hw-history: insights` |
| left out (core sync) | paths the core sync never carries to `main` but that do not stop it: change folders; a commit is picked without them | `LEFT_OUT`, `is_left_out`, `strip_left_out` | `bin/hw-core-sync` |
| queued spawn | a spawn refused at max_running (exit 75), waiting for a slot; started by the watcher when one frees: moved ones first (latest move first), then tasks with a ticket, then the rest, queue order within each | `queued` events, `waiting_for_slot`, `move_to_head`, `drop_wait`, `bin/hw queue` | `bin/lib/hwconductor.py`, `bin/hw: require_capacity, cmd_queue` |
| board | the read-only page on this machine that `bin/hw start` starts and links: a Needs input strip, then the stage columns (Backlog, Planning, Building, Verifying, Reviewing, Done). The desktop app draws its columns too, as the Board row's pane, where a card opens its task's detail | `board_data`, `board_line`, `BOARD_COLUMNS`, `board_port` (settings); app: `BoardModel`, `BoardView` | `bin/hw`, `board/index.html`, `app/src/renderer/board.ts`, `board-view.ts` |
| recipe (worktree setup) | the commands that make a new worktree of a repo ready to run (copy `.env`, install, ports); run by spawn | `"setup"` in `projects.json`, `setup_worktree`, `repo setup` | `bin/hw` |
| daily copy | the one copy of the task database, made by the first attended `start` of a day once it passes `PRAGMA quick_check`; older copies are deleted | `keep_daily_copy`, `DB_COPIES_PATH`, `latest_copy` | `bin/hw` |
| closed-work check | the once-a-day look at closed sessions' worktrees for unlanded work, started in the background by the day's first attended `start` of the lock holder or look of the watcher; `start` itself looks at live sessions only. A finding becomes one not-yet-shown wake event | `cmd_closed_work_check`, `start_closed_work_check`, `CLOSED_WORK_STAMP_PATH`; `hw-crew reconcile --only live\|closed` | `bin/hw`, `bin/hw-crew` |
| database failure | the task database cannot be used (locked, corrupt, cannot be opened): one plain line, never a traceback | `database_failure` | `bin/hw: main`, `cmd_hook` |
| card | one thing that needs the user, in the desktop app's Needs-you pane: a board Needs input item (question, plan awaiting approval, ready for review, waiting on you) or the coordinator's permission request; keyed by `Q<n>` for a question, else task and kind | `Card`, `cardKey`, `NeedsModel`, `PermissionRequest` | `app/src/renderer/needs.ts` |
| Later | a card put off to the pile at the foot of Needs you, kept in the window's `localStorage`; leaves the pile when the board no longer lists it; never on a permission card | `putOff`, `reopen`, `LATER_KEY` | `app/src/renderer/needs.ts` |
| runtime driver | the app's adapter to one runtime behind one interface (start, send, answer a permission, stop; turn and reply events) | `Driver`, `ClaudeCodeDriver`, `OpenCodeDriver`, `driverFor` | `app/src/main/coordinator/` |
| wake | a coordinator turn the app did not start (a worker event woke it), shown as "woken by workers" | `turn` event `wake: true` | `app/src/main/coordinator/coordinator.ts` |
| worker (app) | a running or waiting worker session as the app's Workers pane shows it | `Worker`, `running_workers` | `bin/hw`, `app/src/renderer/workers.ts` |
