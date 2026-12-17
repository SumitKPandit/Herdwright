<img src="docs/favicon.svg" alt="" width="64" height="64"><!-- note: the logo, docs/favicon.svg -->

# Herdwright

**Run a team of coding agents without babysitting them.**
<!-- test: test_e2e_loop.py::FourSteps.test_a_task_runs_plan_build_then_qa_and_review_together_and_merges -->

For someone who leads engineering work in git repositories and wants AI coding sessions on
[Claude Code](https://claude.com/claude-code) or [OpenCode](https://opencode.ai) to do it without watching each
terminal. You talk to one session, the coordinator. It records each request as a task and hands it to worker sessions
in [herdr](https://herdr.dev), each in its own git worktree with a written brief.
<!-- test: test_e2e_loop.py::Record.test_a_task_is_recorded; test_e2e_loop.py::Spawn.test_a_worker_starts_in_its_own_worktree_with_its_brief -->

## What you will see

- A worker's question reaches you once, and your answer reaches the worker in your words.
  <!-- test: test_e2e_loop.py::Watch.test_a_question_is_reported_once_until_acknowledged; test_e2e_loop.py::Relay.test_an_answer_is_relayed_verbatim_and_recorded_and_a_working_worker_is_not_interrupted -->
- Each task runs in four steps, each a session of its own: plan, build, then QA and review side by side.
  <!-- test: test_e2e_loop.py::FourSteps.test_a_task_runs_plan_build_then_qa_and_review_together_and_merges -->
- Nothing merges without a clean QA and a clean review from sessions that did not write the code.
  <!-- test: test_hw_gates.py::MergeGateTests.test_refused_when_one_hat_is_missing_or_has_blockers; test_hw_gates.py::MergeGateTests.test_a_verdict_row_of_an_author_hat_never_counts -->
- Workers cannot post outward.
  <!-- test: test_hw_deny.py::DecideTests.test_outward_commands_are_denied_by_prefix_whatever_the_program_path_or_env -->
- `bin/hw start` links a live board.
  <!-- test: test_hw_board.py::BoardStartTests.test_start_starts_the_board_and_prints_its_link; test_hw_board.py::BoardServerTests.test_the_board_follows_each_write -->

## Start

1. [Download the app for Mac](https://github.com/SumitKPandit/Herdwright/releases/latest) (Apple silicon); the first
   time, right-click > Open (not notarised). It walks you through setup.
   <!-- test: test_app.py::AppSuite.test_the_apps_own_tests_pass; test_app.py::AppSuite.test_the_apps_types_check -->
2. Or in a terminal: `git clone https://github.com/SumitKPandit/Herdwright.git ~/herdwright && cd ~/herdwright && bin/hw-setup`;
   answer `y` to install what is missing, do what is `left for you`, rerun it.
   <!-- test: test_hw_setup.py::SetupCase.test_in_a_terminal_one_yes_installs_every_missing_tool; test_hw_setup.py::SetupCase.test_in_a_terminal_a_missing_github_login_runs_gh_auth_login; test_hw_setup.py::SetupCase.test_each_missing_tool_is_named_with_its_install_line_and_fails_the_run; test_hw_setup.py::SetupCase.test_a_complete_machine_passes_and_gets_the_guard_hooks -->
3. Start herdr, `cd ~/herdwright`, then the coordinator: `claude` on Claude Code, or `bin/hw coordinator` on OpenCode.
   Ask for a small change in a repository: it asks only what that task needs.
   <!-- steps -->

## Watch it

A 60-second recording goes here: a task handed over, its question answered, the build, QA and review. Until it is
recorded, the [shot-by-shot script](docs/demo-script.md) says what it shows.
<!-- note: the recording slot; no recording exists yet and no test backs one -->

## More

Everything else is in the [reference](docs/reference.md): [what you need](docs/reference.md#what-you-need),
[your first task](docs/reference.md#your-first-task), [the desktop app](docs/reference.md#the-desktop-app), [troubleshooting](docs/reference.md#troubleshooting) and
[what the guards are not](docs/reference.md#what-the-guards-are-and-what-they-are-not). Every statement
names its test, and `tests/test_readme_claims.py` fails when one has none.
<!-- test: test_readme_claims.py::ReadmeClaims.test_every_block_is_backed_by_a_test_or_says_what_else_it_is; test_readme_claims.py::ReadmeClaims.test_every_link_in_the_user_docs_resolves -->

Apache License 2.0, see the [licence](docs/reference.md#licence).
<!-- test: test_hw_release.py::LicenceTests.test_licence_is_the_unmodified_apache_2_text -->
