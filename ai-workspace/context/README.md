# Herdwright

A personal assistant for one engineering lead: a coordinator session (the manual is `manual.md`) tracks tasks in a
SQLite DB and runs the work through worker sessions in herdr, each wearing one hat (plan, build, review, qa, analyst).
Everything the coordinator does by rule is a script in `bin/`; the model is used only for judgment.

## External systems
- herdr (terminal workspaces and agent panes): only `bin/lib/hwrunner.py` runs it (`tests/test_hw_runner.py` guards
  that); callers ask it by what they want done (start, prompt, send keys, read, list, close). Its server is started by
  `bin/hw runner start` (`hwrunner.start_server`, a detached `herdr server` in its own session, output to the profile's
  `.cache/runner-server.log`), which the desktop app runs when its main view opens and every 30 s; a terminal
  coordinator still needs herdr started by hand. With none running every API command exits 1 with `server_not_running`, while `herdr status server`
  exits 0 either way (read its text or `status --json`: `server.running`); `herdr server` stays in the foreground and a
  second one refuses; only `--session <name>` gives a separate socket (seen on 0.9.5, T441).
- Claude Code or OpenCode, the runtime of the coordinator and its workers (`runtime` in the profile's `config/settings.json`): `bin/lib/hw/spawn.py` (`claude_launch`, `start_opencode`).
- GitHub through `gh`: `bin/lib/hwpr.py`, `bin/hw-pr`. git: `bin/lib/hwlib.py` (`git`), `bin/hw-guard`.
- The profile (`profile/`, or `HW_PROFILE_DIR`): the user's data, DB `db/hw.db`, briefs and config. Not core: it is
  never committed to `main`.

## Codemap
| Module | Path | Purpose | Depends on | Entry point |
|---|---|---|---|---|
| hw | `bin/hw` (an entry point: `PARTS`, `COMMANDS`, `main`), its code in `bin/lib/hw/` parts run in order inside its one namespace, so a patch on the loaded `hw` reaches all: `store` (paths, schema, `db`, first run, old names), `lock`, `settings`, `status` (digest, board data), `tasks` (task, ready, log, q), `spawn` (brief, spawn), `sessions` (plan, prompt, relay, gate, merge, session, queue, landed, close, adopt), `reports` (worker reports, ack), `watch` (watch, hook), `memory` (memory, the hooks' remember_*), `doctor` (doctor, tidy, paths, status, closed-work-check), `board`, `configure` (configure, name, runner, start, help) | task DB, spawn (and a repo's worktree setup recipe; what a Claude worker starts without: change-maps.md "What a Claude worker starts with"), watch, relay, close, plan check, token figures and cap, a build's hand-over ask (`handover_check`), the ready message on a finished task, the board (`board_data`, `BoardHandler`; `start` runs `board serve` through `board_line`), `runner start` for the desktop app | hw-history, hwconductor, hwdeny, hwemployee, hwgates, hwlib, hwpr, hwrunner, hwtidy | `bin/hw help` |
| hw-history | `bin/hw-history` | the one transcript reader: an incremental index of each session's tokens, tools and commands and its context (`context`: the last call of its own transcript), the coordinator's use; `insights`: where one task's tokens went, read on demand; `last_text`: the text a Claude Code turn ended with, which the watcher reads to tell this turn's HW:WAITING (`bin/lib/hw/reports.py: turn_text`, read before the turn-end re-check, then `turn_wait`); `bin/hw` loads it as a module (`load_sibling`) | hwlib | `hw-history --help` |
| hw-employee | `bin/hw-employee`, `bin/lib/hwemployee.py` | a hat session's skills, `finish` and a build's `handover` | hwlib, hwrunner | `hw-employee --help` |
| hw-deny | `bin/hw-deny`, `bin/lib/hwdeny.py` | a hat's deny policy as a PreToolUse hook or OpenCode plugin | hwgates, hwlib, hwshell | hook |
| hw-pretool | `bin/hw-pretool` | keeps the coordinator from doing the work itself | hwdeny, hwlib, hwshell | hook |
| hw-plan | `bin/hw-plan` | plan check, tick and progress | hwlib | `hw-plan --help` |
| gates | `bin/lib/hwgates.py` | written rules turned into refusals (assignment, merge gate) | hwemployee, hwlib | library |
| conductor | `bin/lib/hwconductor.py` | moves a task from plan to build to review/QA; replaces a handed-over build with a fresh one (`replace_handed_over`); merges a task with clean review and QA and carries its core commits to main (`merge_clean`) | hwlib, hwgates | library |
| tidy | `bin/lib/hwtidy.py` | finds the profile lines `bin/hw tidy` proposes to drop (duplicate, enforced, stale) and drops accepted ones from text | none | library |
| shared | `bin/lib/hwlib.py` | paths, git, plans, answers, AI-DLC detection | hwrunner (`live_agents`) | library |
| runner | `bin/lib/hwrunner.py` | the one module that runs herdr, its server too (`installed`, `server_running`, `start_server`); another runner is added here | hwlib (`run_bounded`) | library |
| shell grammar | `bin/lib/hwshell.py` | reads a command line for the guards | none | library |
| hats | `templates/hats/<hat>/` | charter `hat.md`, `capabilities.json` (skills, deny, subagents), skills | | |
| worker texts | `templates/` | worker rules, brief templates, shared skills, `aidlc-layer.md` | | |
| board page | `board/index.html` | the board's one page: inline HTML, CSS and script that draws `/board.json` every 3 s, naming no column itself; its fonts are `board/fonts/` (SIL OFL 1.1, listed in THIRD_PARTY_LICENSES.md), served by the board at `/fonts/`; loads nothing from the network | | served by `bin/hw board serve` |
| landing page | `docs/index.html` | the public site GitHub Pages serves from `main`'s `/docs` (`docs/CNAME`, `docs/.nojekyll`): static HTML with `docs/site.css`, `docs/tokens.css`, `docs/base.css`, the decorative canvas script `docs/herd.js` and `docs/fonts/` (WOFF2, SIL OFL 1.1); every block names its test like `README.md`, checked by `tests/test_landing_page.py`; loads nothing from the network | | GitHub Pages |
| desktop app | `app/` | the macOS window (Electron, TypeScript): main process `app/src/main/` (the coordinator module `coordinator/coordinator.ts` and its two runtime drivers `claude-code.ts` (Agent SDK) and `opencode.ts` (`bin/hw coordinator --serve`), each telling the window the assistant's model, effort and context use as a `"model"` event with only the parts its runtime gave (Claude Code: init's `model` named by `supportedModels()`, the Stop hook input's `effort`, `getContextUsage` after each turn; OpenCode: `GET /api/session/<id>` and `/api/model`, the context from `session.step.ended` tokens), the model picker (T455): `Driver.choices()` (Claude Code: `supportedModels()` less `max`; OpenCode: none, no picker) and `Driver.switchTo` (`setModel`, `applyFlagSettings`), `Coordinator.pick` holds a pick made mid-reply until the turn ends, then saves it for the next start through `setup.ts: saveAssistantChoice` (`bin/hw configure --step coordinator`), `board.ts` reads the board server, `setup.ts` runs `bin/hw-setup` and `bin/hw` for first launch and stops at a profile a live session holds (`profileHolder`, `bin/hw lock status`), `main-view.ts` opens the main view (and runs `bin/hw runner start`: herdr missing, exit 3, opens setup instead), `runner-server.ts` runs it again every 30 s while the window is open, `environment.ts` drops the launcher's HW_*/HERDR_*/CLAUDE_CODE_* variables so bin/hw uses the chosen folder's profile, `navigation.ts` keeps the window on the app and sends links to the browser (a form post opens nothing), `reply.ts` renders a reply's markdown (raw HTML as text) and its `question` block as clickable choices, plus the blocks `bin/hw next` prints: `question Q<n>` (answered by its Q-id), `plan T<n>`, `approve T<n>` (T434) (every other fenced block, `mermaid` and `html` too, shows as code: nothing in a reply draws or runs, T452), `quit.ts`, `attachments.ts` (T464) describes a file given in the chat (image with a `nativeImage` thumbnail as a data URL, file, or folder; a missing path is a file) and saves a pasted image to `profile/.cache/attachments/`, removing pastes older than 7 days when the main view opens, `arrival.ts` plays the Glass chime (`afplay`) and bounces the Dock for the window's `needsYou(count)` and badges the Dock with its `waiting(count)`; no banner: macOS refuses notifications to the ad-hoc-signed app); the window `app/src/renderer/` (`theme.js` is plain JavaScript, copied, a classic script; models without the DOM `inbox.ts` (the list: Conversation, the Board row, Workers, and the count of what waits on the user from `/board.json` `needs_count`; T434 removed Needs you and Later; `boardRead` returns a read's arrivals, `waiting` the badge's count with the open permission requests), `board.ts` (the board's stages, in-progress count and a task's detail, T427), `permissions.ts` (open permission requests, shown in the chat), `workers.ts`, `activity.ts` (wake turns folded into one line, the board's newly done tasks), `reply-question.ts`, `attachments.ts` (T464: the files waiting for the next message, and the message the assistant gets: the text, then `Attached: <absolute path>` per file; the `user` event carries them as `files` for the chips), `model-line.ts` (the line under the message box, its context part marked past 40%, `model-picker.ts` (the picker's rules; its view `model-picker-view.ts` draws the line's model-and-effort button and panel)); their views `inbox-view.ts`, `*-view.ts`, `chat.ts`; the chat's status line says what the coordinator does now (the drivers' `step` event, a tool use or the model asked; worded by `step-words.ts`), and the window's top shows no state words; a `plan T<n>` block reads its plan from `/plan/T<n>`; the board is drawn in the window from `/board.json` by `board-view.ts`, and nothing in the app opens the browser board); the start screen (`app/src/renderer/start-screen.ts`, drawn by `renderer.ts: open`) shows until the assistant is ready: its first answer ended (the first `idle`) or it asked a permission; it says what the assistant is doing in fixed phrases, that it takes long after 90 s, and on a failed start offers Try again (`main-view.ts: CoordinatorStart.again`, which replaces an ended coordinator and reads `bin/hw runtime` again) and Open the app anyway; `CoordinatorStart` keeps the one coordinator and tells a reloaded window whether it is ready; the fixed coordinator messages `app/src/shared/messages.ts`, the web-link rule `app/src/shared/links.ts`; every rule stays in `bin/` | `bin/hw` (`coordinator --serve`, `/board.json`, `/workers.json`, `/screen/S<n>`, `/plan/T<n>` the plan awaiting approval, `next` the oldest item that needs the user), `bin/hw-setup` | `npm --prefix app start`; dmg: `npm --prefix app run dist` |
| git hooks | `hooks/` | commit format, budget and public-push checks | `bin/hw-guard` | git |

## Run and test
`cd tests && python3 -B run_parallel.py` (docs/reference.md "Tests"): each test class in its own process, 5 at a time (`--jobs N`
for more), slowest first by the seconds kept in `tests/.timings.json` (gitignored). One run at a time per machine: a second
run waits on an flock on the temp folder's `herdwright-test-run.slot` (`HW_TEST_RUN_SLOT` overrides; `RunnerTests`
sets it so nested runs don't wait on the outer one). Unit tests load scripts with
`tests/_load.py`, which also points `hwlib.USER_SKILLS` at a folder that does not exist, so installed skills never make
a test repo AI-DLC.
End-to-end tests start the real `bin/hw` through `tests/fakes/run_hw.py`, which keeps `bin/hw` and `bin/lib` compiled in
a per-run folder outside the repo (`_e2e.PYCACHE`) and makes the long-lived watcher look every 0.1 s instead of the
user's 3 s (`bin/lib/hw/doctor.py: WATCH_SECONDS`); a test needing 3 s sets `World.watch_seconds`. It also makes `spawn` give up on a
busy pane shell after 2 s instead of 30 s (`bin/lib/hw/spawn.py: PANE_SHELL_SECONDS`) and skips the 1.5 s pause before an OpenCode
start (`bin/lib/hw/spawn.py: SPAWN_SHELL_SECONDS`) and replaces `board_line`, so `start` starts no board server (a real one holds a port
and outlives the world; `tests/test_hw.py: HwTests` and `tests/test_hw_assign.py: AssignCase` stub it the same way,
`tests/test_hw_board.py` starts and stops its own; a throwaway copy of the checkout runs through it too, named by
`FAKE_HW_PROGRAM`, as `tests/test_hw_rename.py: OldNamesInACheckout` does); a world file `herdr-busy` makes new panes busy and `herdr-slow`
makes every call slow (`tests/fakes/bin/herdr`). Git in a world and in `tests/real_shell.py` runs its auto-maintenance in the foreground
(`maintenance.autoDetach=false`): a detached one outlives its command and writes into the folder while the test removes it.
The app's tests run through `tests/test_app.py` and need `npm --prefix app ci` once; its fakes are `app/test/fakes.ts`
(the Agent SDK's `query`, an OpenCode server, `coordinator --serve`), and `app/test/real/` runs the drivers on the real
runtimes in a scratch folder, never this profile. `app/test/electron/window.mjs` draws the built
window with a stubbed bridge (a scenario's name must not be a renderer module's: its files are written beside them) for `app/test/window-checks.ts` (line length, contrast, what the list says, and a reply's question answered by real input: a scenario's `input` steps go through `webContents.sendInputEvent`; with `SHOTS=<folder>` it also saves each scenario's screenshot, rendered offscreen because a hidden window does not repaint what changed after its first frame), imported by
`built-renderer.test.ts` after its build: two test files building `dist` at once clobber it.
For the same reason a watcher a test stops (`World.stop`, `stop_watcher`) is ended with its whole process group.

## Docs index
- `README.md` (repo root): the one-screen front page (at most 300 words); `docs/reference.md`: the full reference
  it links. Every statement in both names the test behind it. `docs/index.html`: the public landing page, same rule.
- `glossary.md`: the terms of this repo.
- `change-maps.md`: rules that live in more than one place.
