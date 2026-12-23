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

1. In Terminal on a Mac: `curl -fsSL https://hw.sumitkpandit.com/install.sh | sh`; answer `y` to install what is missing
   and log in where asked. It ends with Herdwright open in herdr, asking your name.
   <!-- test: test_hw_install.py::InstallCase.test_nothing_installed_it_installs_each_tool_gets_the_code_and_opens_the_coordinator; test_hw_install.py::InstallCase.test_with_some_or_all_installed_only_what_is_missing_is_installed_and_the_runtime_is_not_asked_for -->
2. Ask for a small change in a repository: it asks only what that task needs. To open Herdwright again later, in any
   folder: `herdwright`. Already have it? [Update it](https://hw.sumitkpandit.com/update.html).
   <!-- steps -->
   <!-- test: test_hw_coordinator.py::OpenHerdwrightTests.test_with_the_server_stopped_or_running_it_opens_a_workspace_types_the_coordinator_in_and_attaches -->

## Watch it

A 60-second recording goes here: a task handed over, its question answered, the build, QA and review. Until it is
recorded, the [shot-by-shot script](docs/demo-script.md) says what it shows.
<!-- note: the recording slot; no recording exists yet and no test backs one -->

## More

Everything else is in the [reference](docs/reference.md): [what you need](docs/reference.md#what-you-need),
[your first task](docs/reference.md#your-first-task), [troubleshooting](docs/reference.md#troubleshooting) and
[what the guards are not](docs/reference.md#what-the-guards-are-and-what-they-are-not). Every statement
names its test, and `tests/test_readme_claims.py` fails when one has none.
<!-- test: test_readme_claims.py::ReadmeClaims.test_every_block_is_backed_by_a_test_or_says_what_else_it_is; test_readme_claims.py::ReadmeClaims.test_every_link_in_the_user_docs_resolves -->

Apache License 2.0, see the [licence](docs/reference.md#licence).
<!-- test: test_hw_release.py::LicenceTests.test_licence_is_the_unmodified_apache_2_text -->
