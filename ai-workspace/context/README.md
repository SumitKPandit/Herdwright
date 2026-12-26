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
- herdr resumes agents itself after a restart (`[session] resume_agents_on_restore`): it types `claude --resume <id>`, so every launch flag, the rules file and the `workspace create --env` variables are lost; the pane keeps its id and folder and gets a new `terminal_id`. What it types can be set per pane over its socket only (`pane.report_agent_session`, `resume_argv`; `hwrunner.report_resume`): with `["true"]` the pane comes back a bare shell that `agent list` still names, so `agent start` under that name is refused (seen on 0.9.5, T533). Change map: "A restarted worker's kit".
- The one pasted command: `docs/install.sh` (served as `https://hw.sumitkpandit.com/install.sh` once published) gets
  Apple's tools and the code into `~/herdwright`, then `bin/hw-setup --start`, which ends in `bin/hw open`. Setup writes `~/.local/bin/herdwright` (a script that runs that for this checkout; `write_herdwright_command`), never over one it did not write or one of another checkout still there. Its questions
  come from the terminal by its device name (`/dev/ttysNNN`): Claude Code and OpenCode cannot watch `/dev/tty` on macOS
  (kqueue); `tests/test_hw_install.py` runs it for real, and reads the pty it gives it (unread output keeps
  macOS from ending the terminal's session leader: the run hangs past any signal).
- Claude Code or OpenCode, the runtime of the coordinator and its workers (`runtime` in the profile's `config/settings.json`): `bin/lib/hwclaude.py` (`launch`), `bin/lib/hwopencode.py` (`start`, `open_coordinator`).
- `caffeinate` (macOS): only `bin/lib/hwawake.py` runs it. The watcher's keeper (`keep_watcher`) asks `Awake.keep` at every look, wanted while `hold_wanted` (a session `running`, or the coordinator's pane `working`) and 60 s after; the hold is `caffeinate -i -w <keeper pid>`, so it ends with the keeper even on `kill -9` (a watcher run by hand holds for itself), and `Awake` also ends it at exit, SIGTERM and SIGHUP. No tool or another system: one "KEEP AWAKE" event, told once (`alerts["keep_awake"]`). `tests/_load.py` replaces `Awake.keep` so no unit test holds the real computer awake; the e2e world has a fake `tests/fakes/bin/caffeinate` (`World.without` takes the tool away).
- GitHub through `gh`: `bin/lib/hwpr.py`, `bin/hw-pr`. Setup leaves `gh` and Homebrew until a pull request needs them
  (`bin/hw-setup --github`); a failed `gh` call adds `hwpr.setup_hint()`, which names that line. git: `bin/lib/hwlib.py` (`git`), `bin/hw-guard`.
- The profile (`profile/`, or `HW_PROFILE_DIR`): the user's data, DB `db/hw.db`, briefs and config. Not core: it is
  never committed to `main`.

## Codemap
| Module | Path | Purpose | Depends on | Entry point |
|---|---|---|---|---|
| hw | `bin/hw` (an entry point: `PARTS`, `COMMANDS`, `main`), its code in `bin/lib/hw/` parts run in order inside its one namespace, so a patch on the loaded `hw` reaches all: `store` (paths, schema, `db`, daily copies, the old-file import, first run, old names), `lock`, `settings`, `status` (digest, board data), `tasks` (task, log, q), `spawn` (brief, spawn), `restore` (a worker brought back by a restart is started again with its kit), `sessions` (plan, prompt, relay, gate, merge, session, queue, landed, close), `reports` (worker reports, ack), `watch` (watch, hook), `memory` (memory, the hooks' remember_*), `doctor` (doctor, paths, status, closed-work-check), `board`, `configure` (configure, name, start, help) | task DB, spawn (and a repo's worktree setup recipe; what a Claude worker starts without: change-maps.md "What a Claude worker starts with"), watch, relay, close, plan check, token figures, a context that was not compacted (`compaction_check`), a finished task's result line, the board (`board_data`, `BoardHandler`, which serves the page, its data and its fonts; `start` runs `board serve` through `board_line`) | hw-history, hwagents, hwawake, hwclaude, hwcompact, hwconductor, hwdeny, hwemployee, hwgates, hwlib, hwopencode, hwpr, hwrunner, hwtranscript | `bin/hw help` |
| hw-history | `bin/hw-history` | the one transcript reader: an incremental index of each session's tokens, tools and commands and its context (`context`: the last call of its own transcript), the coordinator's use; each agent's transcripts are read by its adapter (`Reader`); each session is counted from the transcript whose first prompt names it (change-maps.md "A session's own transcript"); `bin/hw` loads it as a module (`load_sibling`) | hwagents, hwlib, hwtranscript | `hw-history --help` |
| hw-employee | `bin/hw-employee`, `bin/lib/hwemployee.py` | a hat session's skills and `finish` | hwlib, hwrunner | `hw-employee --help` |
| hw-deny | `bin/hw-deny`, `bin/lib/hwdeny.py` | a hat's deny policy as a PreToolUse hook or OpenCode plugin; the rules for every session, asked by hw-pretool too: `switch_problem`, `merge_problem` | hwgates, hwgitrules, hwlib, hwshell | hook |
| hw-pretool | `bin/hw-pretool` | keeps the coordinator from doing the work itself | hwdeny, hwgitrules, hwlib, hwshell | hook |
| hw-guard-check | `bin/hw-guard-check` | what both Claude Code `PreToolUse` hooks run: a guard that fails refuses, unless the user's switch file is under an hour old (`hwdeny: spells_switch, names_switch` keep sessions off it). In a Herdwright worktree the project hook runs that worktree's `bin/hw-pretool`, so an edit that stops it from loading (it, `hwdeny`, `hwshell`) refuses every tool call of that session: compile before saving | — | hook |
| hw-plan | `bin/hw-plan` | plan check, tick and progress | hwlib | `hw-plan --help` |
| gates | `bin/lib/hwgates.py` | written rules turned into refusals (assignment, merge gate, core PR gate and the suite stamp: change-maps.md "Core PR gate") | hwemployee, hwlib | library |
| conductor | `bin/lib/hwconductor.py` | moves a task from plan to build to review/QA; builds a fresh session's spawn arguments (`fresh_session_args`, for relay's `replace_gone`: a session whose agent is gone); closes a finished session only once its turn ended (`at_work`, from the watcher's `finished_at_work`), as closing it first cuts that turn off; merges a task with clean review and QA and carries its core commits to main (`merge_clean`) | hwlib, hwgates | library |
| agents | `bin/lib/hwagents.py` (`AGENTS`, `DEFAULT`), `hwclaude.py`, `hwopencode.py` | one adapter per coding agent: who it is, its model settings, how its worker is started (its kit, launch or server, start dialogs, limit and screen patterns, input box), how its transcripts are read (`default_store`, `Reader`; what both count with is `hwtranscript.py`) the command for one answer from its model (`ask`; a memory fold runs the install's, OpenCode on the coordinator's model and Claude Code on the user's default: `bin/lib/hw/memory.py: ask_model`), the turns of a coordinator whose hooks keep none (`conversation`), and its coordinator: `unattended` (a run nobody attends, Claude Code's `claude -p`) and, for one that is a session on a server of its own (OpenCode; `bin/lib/hw/settings.py: served_adapter`), `choose_model`, `coordinator_kit` (its config folder, permissions, guard plugin), `open_coordinator`, `attach_coordinator`, `prompt_coordinator`, `turns_ended`; other code asks the adapter (`tests/test_agents.py` fails otherwise; its `EXCEPTIONS` names what may not) | hwlib, hwtranscript | library |
| compaction | `bin/lib/hwcompact.py` | the size a worker is compacted at and the message that sends it back to its brief and plan; each adapter writes the settings and hook (Claude Code) or the plugin and `opencode.json` buffer (OpenCode) | hwlib | library; the hook and plugin run it as a script for the message |
| shared | `bin/lib/hwlib.py` | paths, git, plans, answers, AI-DLC detection | hwrunner (`live_agents`) | library |
| runner | `bin/lib/hwrunner.py` | the one module that runs herdr; another runner is added here | hwlib (`run_bounded`) | library |
| awake | `bin/lib/hwawake.py` | the one module that runs the program that holds the computer awake (`hold_command`, `Awake.keep`, `release`); no knowledge of sessions | stdlib only | library |
| shell grammar | `bin/lib/hwshell.py` | reads a command line for the guards | none | library |
| git rules | `bin/lib/hwgitrules.py` | which git command a line runs and where, the forms that only read (`GIT_READS`), what makes git run a program or name a path | hwshell (never the reverse) | library |
| hats | `templates/hats/<hat>/` | charter `hat.md`, `capabilities.json` (skills, deny, subagents), skills | | |
| worker texts | `templates/` | worker rules, brief templates, shared skills, `aidlc-layer.md` | | |
| board page | `board/index.html` | the board's one page: inline HTML, CSS and script that draws `/board.json` every 3 s, naming no column itself; its fonts are `board/fonts/` (Piazzolla headings, Hanken Grotesk text, TTF because the board serves only `.ttf`; SIL OFL 1.1, listed in THIRD_PARTY_LICENSES.md), served by the board at `/fonts/`; the colours are the landing page's greens, with their contrast tested, and the mark of `docs/favicon.svg` is written into the title and the tab icon; loads nothing from the network | | served by `bin/hw board serve` |
| landing page | `docs/index.html` | the public site GitHub Pages serves from `main`'s `/docs` (`docs/CNAME`, `docs/.nojekyll`): static HTML with `docs/site.css`, `docs/tokens.css`, `docs/base.css`, `docs/page.js`, which after the page has loaded adds the 3D scene `docs/scene.js` (built from `docs/scene/` by `docs/scene/build.sh` with three.js, MIT; build again after a change there, a test compares its SHA-256) unless motion is reduced, WebGL2 is missing or its context is lost: then the still `docs/still-*.webp` stays (made from the build with `CHECK=true`), `docs/fonts/` (Piazzolla and Hanken Grotesk, WOFF2, SIL OFL 1.1), Iconoir icons `docs/icons/` (MIT, its `LICENSE` there; inline in the page, because Chrome refuses masks from `file://`; a test compares them), the Copy button's `docs/copy.js` (the button ships hidden) and the board stills `docs/board-light.png`/`board-dark.png` (made-up tasks, 2960 px wide, shown at 1480 at most, shot from `board/index.html` served over a throwaway profile); the comparison's "On its own" cells name the documentation they were checked against and the date; a board picture is never shown above its own pixels (`--shot-max` in `site.css`, lower on denser screens); the one setup command, the same as `README.md` Start, is in the hero and in Start, and its Copy button is the one primary action; every block names its test like `README.md`, checked by `tests/test_landing_page.py`; loads nothing from the network | | GitHub Pages |
| update page | `docs/update.html` | how someone on an older release moves to the newest: one `<article class="release">` per release (gone, different, the same), then one set of steps, what to do when a step stops, and the way back. The landing page's styles plus `docs/update.css`. `tests/test_update_page.py` reads the commands from the page and types them on an install made with each old release's own code; the new version's number stands only in the newest article's heading. At a release: add an article above the others, and add the previous release's commit to `RELEASES` there | | GitHub Pages |
| git hooks | `hooks/` | commit format, budget and public-push checks | `bin/hw-guard` | git |

## Run and test
`cd tests && python3 -B run_parallel.py` (docs/reference.md "Tests"): each test class in its own process, 5 at a time (`--jobs N`
for more), slowest first by the seconds kept in `tests/.timings.json` (gitignored). Runs can overlap: a class runs while
it holds one of `--jobs` flock slot files (`<temp>/herdwright-test-run.slot.<n>`, `HW_TEST_RUN_SLOT` names another base;
`RunnerTests` sets it so nested runs don't wait on the outer one; `tests/run_parallel.py: class_slot`), so runs together
run no more classes than one alone. A class past `CLASS_LIMIT_SECONDS` (900 s, `--limit`) is stopped and fails; its
processes are found by an environment mark and their parents (`tests/run_parallel.py: started_by`, macOS `ps -E`).
The runner prints each completed failure and its captured output as it becomes available (`run_all`, `print_class_result`).
Recorded passes and `--rerun`: change-maps.md "Core PR gate". Unit tests load scripts with
`tests/_load.py`, which also points `hwlib.USER_SKILLS` at a folder that does not exist, so installed skills never make
a test repo AI-DLC.
End-to-end tests start the real `bin/hw` through `tests/fakes/run_hw.py`, which keeps `bin/hw` and `bin/lib` compiled in
a per-run folder outside the repo (`_e2e.PYCACHE`) and makes the long-lived watcher look every 0.1 s instead of the
user's 3 s (`bin/lib/hw/doctor.py: WATCH_SECONDS`), shortens the keeper's, the typed wake's and the turn-end hook's
waits; a test needing 3 s sets `World.watch_seconds`. A quiet look writes nothing, so it counts looks for
`World.watch_state_changes` (`FAKE_LOOKS`, one byte at the end of each look, so a watcher a test then stops is idle). It also makes `spawn` give up on a
busy pane shell after 2 s instead of 30 s (`bin/lib/hw/spawn.py: PANE_SHELL_SECONDS`) and skips the 1.5 s pause before an OpenCode
start (`bin/lib/hwopencode.py: _SHELL_SECONDS`) and replaces `board_line`, so `start` starts no board server (a real one holds a port
and outlives the world; `tests/test_hw.py: HwTests` and `tests/test_hw_assign.py: AssignCase` stub it the same way,
`tests/test_hw_board.py` starts and stops its own; a throwaway copy of the checkout runs through it too, named by
`FAKE_HW_PROGRAM`, as `tests/test_hw_rename.py: OldNamesInACheckout` does); a world file `herdr-busy` makes new panes busy and `herdr-slow`
makes every call slow (`tests/fakes/bin/herdr`). `run_hw.py: answered` answers the fake herdr's reads inside `bin/hw`,
so such a read ignores its time limit; a write, or a read under `herdr-slow`, `herdr-holds-once` or `herdr-refuses`,
starts the fake. Git in a world and in `tests/real_shell.py` runs its auto-maintenance in the foreground
(`maintenance.autoDetach=false`): a detached one outlives its command and writes into the folder while the test removes it.
Every end-to-end wait has one limit, `_e2e.HANG_SECONDS`, which only catches a hang (`watch_state_changes` counts it from
the last look); no test passes a limit of its own (`tests/test_e2e_fakes.py: Waits`).
`tests/test_real_claude.py` runs the real `claude` (SessionStart hook, the saved model, an `asyncRewake` Stop hook) in a
scratch folder and is skipped when `claude` is not logged in.
For the same reason a watcher a test stops (`World.stop`, `stop_watcher`) is ended with its whole process group, and
before the world's folder is removed `World.end_processes` kills every process still carrying that folder in its
environment and waits until it is gone, so a test needs no wait of its own for cleanup (`World.processes` lists them).

## Pull-request checks (T480)
`.github/workflows/checks.yml` runs on every pull request to `main` as five jobs whose names the maintainer makes required in the
repo's settings (do not rename them): `format` (`ruff format --check`, `prettier --check`), `lint` (`ruff check`, `compileall`,
`shellcheck`, `actionlint`, `git diff --check`), `tests`
(`cd tests && python3 -B run_parallel.py`), `python39` (that suite on the runner's `/usr/bin/python3`, 3.9, what a Mac with only
Apple's tools has) and `secrets` (`gitleaks` on the pull request's commits). `tests/test_ci_workflow.py`
guards its shape: pull_request only, no secret, read-only token, timeouts, actions pinned to full commits, tools to exact versions,
`fetch-depth: 0` (tests build old profiles from release tags). Settings: `ruff.toml` (rules `F`, `E9`; `bin/hw` and `bin/lib/hw/*.py`
share one namespace, so their cross-file names and imports are exempt: `PARTS` in `bin/hw`) and `.prettierrc.json`, both
`160` wide, the width that changed the fewest lines; `target-version` is `py39`, the lowest the code runs on, Apple's own python (a later one makes `ruff format` write `except A, B:`, which only 3.14 reads). Code and tests keep to 3.9: no 3.12 f-strings, `datetime.fromisoformat` takes no `Z`, and `enterContext` comes from `tests/_load.py` there. The whole repo was formatted once in one commit that `.git-blame-ignore-revs` lists (`git config blame.ignoreRevsFile .git-blame-ignore-revs`; GitHub reads it itself). Both suite jobs run on `macos-26-intel`: on Linux `bin/hw-setup`'s install lines
fail under dash (`set -o pipefail`), which makes `test_hw_setup.SetupCase` hang, and more classes fail
(git's `--remerge-diff` on old git, timing; seen in Docker, T480). Settings the repo owner makes in GitHub (not in the repo): those checks
required to merge, set after the first run lists them, and approval of workflow runs from a fork's first pull request.

## Docs index
- `README.md` (repo root): the one-screen front page (at most 300 words); `docs/reference.md`: the full reference
  it links. Every statement in both names the test behind it. `docs/index.html` and `docs/update.html`: the public landing and update pages, same rule.
- `glossary.md`: the terms of this repo.
- `change-maps.md`: rules that live in more than one place.
