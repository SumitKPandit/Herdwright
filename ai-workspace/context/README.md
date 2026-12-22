# Herdwright

A personal assistant for one engineering lead: a coordinator session (the manual is `manual.md`) tracks tasks in a
SQLite DB and runs the work through worker sessions in herdr, each wearing one hat (plan, build, review, qa, analyst).
Everything the coordinator does by rule is a script in `bin/`; the model is used only for judgment.

## External systems
- herdr (terminal workspaces and agent panes): only `bin/lib/hwrunner.py` runs it (`tests/test_hw_runner.py` guards
  that); callers ask it by what they want done (start, prompt, send keys, read, list, close). Its server is the user's to start
  (plain `herdr`); only `bin/hw open` starts it when none runs (`hwrunner.start_server`, `herdr server` in a session of
  its own, so it outlives the terminal), then types the coordinator into a new workspace and attaches. With none running every API command exits 1 with `server_not_running`, while `herdr status server`
  exits 0 either way (read its text or `status --json`: `server.running`); `herdr server` stays in the foreground and a
  second one refuses; only `--session <name>` gives a separate socket (seen on 0.9.5, T441).
- The one pasted command: `docs/install.sh` (served as `https://hw.sumitkpandit.com/install.sh` once published) gets
  Apple's tools and the code into `~/herdwright`, then `bin/hw-setup --start`, which ends in `bin/hw open`. Its questions
  come from the terminal by its device name (`/dev/ttysNNN`): Claude Code and OpenCode cannot watch `/dev/tty` on macOS
  (kqueue); `tests/test_hw_install.py` runs it for real, and reads the pty it gives it (unread output keeps
  macOS from ending the terminal's session leader: the run hangs past any signal).
- Claude Code or OpenCode, the runtime of the coordinator and its workers (`runtime` in the profile's `config/settings.json`): `bin/lib/hw/spawn.py` (`claude_launch`, `start_opencode`).
- `caffeinate` (macOS): only `bin/lib/hwawake.py` runs it. The watcher (`cmd_watch`) asks `Awake.keep(any session `running`)` at every look; the hold is `caffeinate -i -w <watcher pid>`, so it ends with the watcher even on `kill -9`, and `Awake` also ends it at exit, SIGTERM and SIGHUP. No tool or another system: one "KEEP AWAKE" event, told once (`alerts["keep_awake"]`). `tests/_load.py` replaces `Awake.keep` so no unit test holds the real computer awake; the e2e world has a fake `tests/fakes/bin/caffeinate` (`World.without` takes the tool away).
- GitHub through `gh`: `bin/lib/hwpr.py`, `bin/hw-pr`. Setup leaves `gh` and Homebrew until a pull request needs them
  (`bin/hw-setup --github`); a failed `gh` call adds `hwpr.setup_hint()`, which names that line. git: `bin/lib/hwlib.py` (`git`), `bin/hw-guard`.
- The profile (`profile/`, or `HW_PROFILE_DIR`): the user's data, DB `db/hw.db`, briefs and config. Not core: it is
  never committed to `main`.

## Codemap
| Module | Path | Purpose | Depends on | Entry point |
|---|---|---|---|---|
| hw | `bin/hw` (an entry point: `PARTS`, `COMMANDS`, `main`), its code in `bin/lib/hw/` parts run in order inside its one namespace, so a patch on the loaded `hw` reaches all: `store` (paths, schema, `db`, first run, old names), `lock`, `settings`, `status` (digest, board data), `tasks` (task, ready, log, q), `spawn` (brief, spawn), `sessions` (plan, prompt, relay, gate, merge, session, queue, landed, close, adopt), `reports` (worker reports, ack), `watch` (watch, hook), `memory` (memory, the hooks' remember_*, `team_fold`), `doctor` (doctor, tidy, paths, status, closed-work-check), `board`, `configure` (configure incl. `--level`, name, start, help), `team` (team list, check, pick, pin, unpin, propose, add, edit, remove, rehire, fold; the pick at spawn, the sweep of leaving teammates `team_sweep` that `close` runs), `chat` (chat show, say: the team chat, T501) | task DB, spawn (and a repo's worktree setup recipe; what a Claude worker starts without: change-maps.md "What a Claude worker starts with"), watch, relay, close, plan check, token figures and cap, a build's hand-over ask (`handover_check`), the ready message on a finished task, the board (`board_data`, `BoardHandler`, which serves the page, its data and its fonts; `start` runs `board serve` through `board_line`) | hw-history, hwawake, hwchat, hwconductor, hwdeny, hwemployee, hwgates, hwlib, hwpr, hwroster, hwrunner, hwteam, hwteammemory, hwtidy | `bin/hw help` |
| hw-history | `bin/hw-history` | the one transcript reader: an incremental index of each session's tokens, tools and commands and its context (`context`: the last call of its own transcript), the coordinator's use; `insights`: where one task's tokens went, read on demand; `last_text`: the text a Claude Code turn ended with, which the watcher reads to tell this turn's HW:WAITING (`bin/lib/hw/reports.py: turn_text`, read before the turn-end re-check, then `turn_wait`); each session is counted from the transcript whose first prompt names it (change-maps.md "A session's own transcript"); `bin/hw` loads it as a module (`load_sibling`) | hwlib | `hw-history --help` |
| hw-employee | `bin/hw-employee`, `bin/lib/hwemployee.py` | a hat session's skills, `finish`, a build's `handover` and a teammate's `say` and `chat` in the team chat | hwlib, hwrunner | `hw-employee --help` |
| hw-deny | `bin/hw-deny`, `bin/lib/hwdeny.py` | a hat's deny policy as a PreToolUse hook or OpenCode plugin | hwgates, hwlib, hwshell | hook |
| hw-pretool | `bin/hw-pretool` | keeps the coordinator from doing the work itself | hwdeny, hwlib, hwshell | hook |
| hw-plan | `bin/hw-plan` | plan check, tick and progress | hwlib | `hw-plan --help` |
| gates | `bin/lib/hwgates.py` | written rules turned into refusals (assignment, merge gate, core PR gate and the suite stamp: change-maps.md "Core PR gate") | hwemployee, hwlib | library |
| conductor | `bin/lib/hwconductor.py` | moves a task from plan to build to review/QA; replaces a handed-over build with a fresh one (`replace_handed_over`, with `fresh_session_args`, which relay's `replace_gone` reuses for a session whose agent is gone); closes a finished session only once its turn ended (`at_work`, from the watcher's `finished_at_work`, which also reads its HW block's notes), so a `done:` line read mid-turn does not lose them; merges a task with clean review and QA and carries its core commits to main (`merge_clean`) | hwlib, hwgates | library |
| team engine | `bin/lib/hwteam.py` | a teammate file read and checked (`read_team`, `check_team`), the picking rule (`pick_teammate`: role fit, free (a parked session, waiting on the user or Herdwright, is not busy: `PARKED_SESSION`), never a task's builder for review or QA, a pin, longest idle), a task's mode (`is_team_task`), pins from events (`current_pins`), her voice card and waiting-lines memory for the rules (`rules_block`, `memory_text`, `remember`), the header writer's pieces (`teammate_from_text`, `slug_for`, `COLOUR`, `PROPOSED_NAMES`); pure: callers pass the sessions and pins | hwemployee, hwlib | library |
| teammate memory | `bin/lib/hwteammemory.py` | a teammate's topic files (`topic_files`, `split_topic`), their use record (`use_record`, `forgotten`), and her working memory (`working_memory`: waiting lines, then topics matching the task, within 1,000 words); pure, no model: the fold is `bin/lib/hw/memory.py: team_fold` | hwteam, hwuse | `bin/hw team fold`; tests/test_hw_team_memory.py |
| team chat | `bin/lib/hwchat.py` | the team's messages for a team task: `post_task` (the coordinator's task post, made once), `post` (a reply, kept with the speaker's name and colour), `thread`, `WORDS` (the coordinator's lines) with `announce`, `thread_text` and `rules_text` for a teammate's session (`hw-employee say`, `chat`); the table's triggers refuse any change or delete; pure over a connection | hwlib, hwteam | library |
| voice and face | `bin/lib/hwvoice.py`, `bin/lib/hwface.py` | the eight traits and the voice card made of them, the proposal of two traits and a face block; the face-number and picture checks (T505, change-maps.md "voice and face") | none | library |
| roster writes | `bin/lib/hwroster.py` | propose, hire, amend, let go, archive, sweep and rehire a teammate, and `ensure_memory_folder` (spawn's, for a file written by hand): every write a whole file replaced (`write_whole`), checked by `teammate_from_text`, undone on failure (`Moves`); the memory of a removed teammate under `team/.archive/<handle>/`; the level lookup is not here but `bin/lib/hw/settings.py: level_own_read` (it needs the runtime's config; `level_own_choice` ends on a refused value, the text reports name them) | hw (`team add`, `edit`, `remove`, `rehire`, `propose`, `team_sweep`) | `bin/hw team` |
| tidy | `bin/lib/hwtidy.py` | finds the profile lines `bin/hw tidy` proposes to drop (duplicate, enforced, stale) and drops accepted ones from text | none | library |
| shared | `bin/lib/hwlib.py` | paths, git, plans, answers, AI-DLC detection | hwrunner (`live_agents`) | library |
| runner | `bin/lib/hwrunner.py` | the one module that runs herdr; another runner is added here | hwlib (`run_bounded`) | library |
| awake | `bin/lib/hwawake.py` | the one module that runs the program that holds the computer awake (`hold_command`, `Awake.keep`, `release`); no knowledge of sessions | stdlib only | library |
| shell grammar | `bin/lib/hwshell.py` | reads a command line for the guards | none | library |
| hats | `templates/hats/<hat>/` | charter `hat.md`, `capabilities.json` (skills, deny, subagents), skills | | |
| worker texts | `templates/` | worker rules, brief templates, shared skills, `aidlc-layer.md` | | |
| board page | `board/index.html` | the board's one page: inline HTML, CSS and script that draws `/board.json` every 3 s, naming no column itself; its fonts are `board/fonts/` (SIL OFL 1.1, listed in THIRD_PARTY_LICENSES.md), served by the board at `/fonts/`; loads nothing from the network | | served by `bin/hw board serve` |
| landing page | `docs/index.html` | the public site GitHub Pages serves from `main`'s `/docs` (`docs/CNAME`, `docs/.nojekyll`): static HTML with `docs/site.css`, `docs/tokens.css`, `docs/base.css`, the decorative canvas script `docs/herd.js`, `docs/fonts/` (WOFF2, SIL OFL 1.1), Iconoir icons `docs/icons/` (MIT, its `LICENSE` there; shown through CSS masks) the Copy button's `docs/copy.js` (the button ships hidden) and the board stills `docs/board-light.png`/`board-dark.png` (made-up tasks, 1360 px wide, shot from `board/index.html` served over a throwaway profile); the hero copy is centred and a still is never shown above its own pixels (`--shot-max` in `site.css`, lower on denser screens); the one setup command, the same as `README.md` Start, is in the hero and in Start, and its Copy button is the one primary action; every block names its test like `README.md`, checked by `tests/test_landing_page.py`; loads nothing from the network | | GitHub Pages |
| git hooks | `hooks/` | commit format, budget and public-push checks | `bin/hw-guard` | git |

## Run and test
`cd tests && python3 -B run_parallel.py` (docs/reference.md "Tests"): each test class in its own process, 5 at a time (`--jobs N`
for more), slowest first by the seconds kept in `tests/.timings.json` (gitignored). One run at a time per machine: a second
run waits on an flock on the temp folder's `herdwright-test-run.slot` (`HW_TEST_RUN_SLOT` overrides; `RunnerTests`
sets it so nested runs don't wait on the outer one). Recorded passes and `--rerun`: change-maps.md "Core PR gate". Unit tests load scripts with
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
`tests/test_real_claude.py` runs the real `claude` (SessionStart hook, the saved model, an `asyncRewake` Stop hook) in a
scratch folder and is skipped when `claude` is not logged in.
For the same reason a watcher a test stops (`World.stop`, `stop_watcher`) is ended with its whole process group, and `World.end_servers` ends each worker pane's fake OpenCode server (a session of its own) and waits
until it is gone before the world's folder is removed (`World.processes` lists what of a world still runs).

## Pull-request checks (T480)
`.github/workflows/checks.yml` runs on every pull request to `main` as five jobs whose names the maintainer makes required in the
repo's settings (do not rename them): `format` (`ruff format --check`, `prettier --check`), `lint` (`ruff check`, `compileall`,
`shellcheck`, `actionlint`, `git diff --check`), `tests`
(`cd tests && python3 -B run_parallel.py`), `python39` (that suite on the runner's `/usr/bin/python3`, 3.9, what a Mac with only
Apple's tools has) and `secrets` (`gitleaks` on the pull request's commits). `tests/test_ci_workflow.py`
guards its shape: pull_request only, no secret, read-only token, timeouts, actions pinned to full commits, tools to exact versions,
`fetch-depth: 0` (tests build old profiles from release tags). Settings: `ruff.toml` (rules `F`, `E9`; `bin/hw` and `bin/lib/hw/*.py`
share one namespace, so their cross-file names and imports are exempt: `PARTS` in `bin/hw`) and `.prettierrc.json`, both
`160` wide, the width that changed the fewest lines; `target-version` is `py39`, the lowest the code runs on, Apple's own python (a later one makes `ruff format` write `except A, B:`, which only 3.14 reads). Code and tests keep to 3.9: no 3.12 f-strings, `datetime.fromisoformat` takes no `Z`, and `enterContext` comes from `tests/_load.py` there. The whole repo was formatted once in one commit that `.git-blame-ignore-revs` lists (`git config blame.ignoreRevsFile .git-blame-ignore-revs`; GitHub reads it itself). The suite runs on `macos-latest` only: on Linux `bin/hw-setup`'s install lines
fail under dash (`set -o pipefail`), which makes `test_hw_setup.SetupCase` hang, and more classes fail
(git's `--remerge-diff` on old git, timing; seen in Docker, T480). Settings the repo owner makes in GitHub (not in the repo): those checks
required to merge, set after the first run lists them, and approval of workflow runs from a fork's first pull request.

## Docs index
- `README.md` (repo root): the one-screen front page (at most 300 words); `docs/reference.md`: the full reference
  it links. Every statement in both names the test behind it. `docs/index.html`: the public landing page, same rule.
- `glossary.md`: the terms of this repo.
- `change-maps.md`: rules that live in more than one place.
