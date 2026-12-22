# Herdwright reference

The full reference behind the [README](../README.md): every statement names the automated test that backs it, in the
source of this file after the statement, or says what else it is.
<!-- test: test_readme_claims.py::ReadmeClaims.test_every_block_is_backed_by_a_test_or_says_what_else_it_is -->

## Who it is for

Someone who leads engineering work in one or more git repositories and wants to hand tasks to AI coding sessions
without watching each terminal: you decide and answer, the sessions build, review and test. It is one person's
assistant, not a team server: one profile, one coordinator.
<!-- note: who it is meant for -->

## What it does

- **No worker starts without a brief and a plan**, and each worker gets its own worktree.
  <!-- test: test_e2e_loop.py::Brief.test_no_worker_starts_without_a_brief; test_e2e_loop.py::Brief.test_no_worker_starts_on_a_brief_with_unfilled_spots; test_e2e_loop.py::Brief.test_no_worker_starts_on_a_brief_without_a_plan; test_e2e_loop.py::Spawn.test_a_worker_starts_in_its_own_worktree_with_its_brief -->
- **A worker's question reaches you once, and your answer reaches the worker in your words**, also when the worker is
  busy: it reads the answer between steps, or is prompted with it once it is idle. A question it asks again in the same
  words (case, spacing and the last mark aside) is the same question: while it is open nothing new reaches you, and
  once answered it gets the recorded answer, so you are not asked twice. Asked again in other words it is a new
  question, because only a reader can tell that two wordings mean the same; a waiting worker is told to repeat its
  question word for word.
  <!-- test: test_e2e_loop.py::Watch.test_a_question_is_reported_once_until_acknowledged; test_e2e_loop.py::Relay.test_an_answer_is_relayed_verbatim_and_recorded_and_a_working_worker_is_not_interrupted; test_e2e_loop.py::Answers.test_a_worker_that_asked_and_kept_working_reads_its_answer_without_being_interrupted; test_e2e_loop.py::Answers.test_an_answer_a_busy_worker_did_not_read_is_prompted_once_when_it_is_idle; test_e2e_loop.py::Answers.test_a_question_asked_again_is_answered_from_the_record_and_not_put_to_the_user_again; test_hw.py::HwTests.test_a_question_that_is_still_open_and_asked_again_in_the_same_words_is_no_new_question; test_hw_repo_instructions.py::ToolInsideItselfTests.test_a_worker_that_still_waits_is_told_to_end_its_turn_with_the_same_question_word_for_word -->
- **Workers wear a hat: plan, build, review, qa or analyst.** Only a build session may change the code; one build session writes a
  worktree at a time; a review or QA that changed the code gives no verdict.
  <!-- test: test_hw_employee.py::TemplateTests.test_every_manifest_validates; test_hw_deny.py::DecideTests.test_only_build_edits_the_worktree_and_the_profile_config; test_hw_assign.py::SpawnTests.test_a_build_is_refused_while_a_reader_is_open_and_readers_may_share; test_hw_finish.py::FinishTests.test_a_review_that_changed_the_code_is_its_author_and_gives_no_verdict; test_e2e_loop.py::Merge.test_a_reviewer_that_changed_the_code_gives_no_verdict -->
- **A task runs in four steps: plan, build, qa and review**, each a session of its own. The plan session writes the
  plan file and changes no code, committed or not. The build follows that plan. QA verifies the result like a user from outside the
  system, and review reads the code; the two run side by side after the build, and both must be clean before a merge.
  <!-- test: test_e2e_loop.py::FourSteps.test_a_task_runs_plan_build_then_qa_and_review_together_and_merges; test_hw_finish.py::FinishTests.test_a_plan_session_that_changed_the_code_is_refused; test_hw_finish.py::FinishTests.test_a_plan_session_that_left_an_uncommitted_or_untracked_change_is_refused; test_hw_assign.py::FourStepTests.test_a_plan_session_may_write_its_plan_and_nothing_in_the_worktree; test_hw_assign.py::FourStepTests.test_review_and_qa_open_together_after_the_build -->
- **A finished build starts its own review and QA.** When a build ran `hw-employee finish` and reports done, the
  watcher closes its session and starts a review and a QA on its branch, with the same brief, through every check a
  spawn passes; one that finds no free slot waits in the queue, behind the spawns already waiting. The coordinator is
  not woken for it. It is woken, once, when a review or QA could not be started, with the reason and the command, and
  as before for a build whose done report needs judgment (`finish` not run, a PR with no real QA) and for the done
  report of every other step. A done report's Follow-ups and Learnings are kept on the task's record either way, and
  the coordinator reads the Learnings from there when it wraps the task up.
  <!-- test: test_hw_conductor.py::ReviewAndQaAfterBuildTests.test_a_finished_build_starts_its_review_and_its_qa; test_hw_conductor.py::ReviewAndQaAfterBuildTests.test_a_review_or_qa_that_waits_for_a_slot_wakes_nobody; test_hw_conductor.py::ReviewAndQaAfterBuildTests.test_a_review_or_qa_that_cannot_start_wakes_the_coordinator_once; test_hw_conductor.py::FreedSlotTests.test_a_finished_builds_own_review_and_qa_start_after_the_waiting_spawns; test_e2e_wake.py::WhoIsWoken.test_a_finished_builds_done_wakes_nobody_once_review_and_qa_started; test_e2e_wake.py::WhoIsWoken.test_a_plan_review_qa_or_analyst_done_wakes_as_before; test_e2e_wake.py::Judgment.test_a_builds_done_that_needs_judgment_still_wakes; test_hw.py::HwTests.test_record_block_done_keeps_learnings_as_an_event -->
- **A question to answer, not code to change, is one analyst session.** `bin/hw brief <T> … hat=analyst` writes a
  brief with a report file and an evidence folder in the profile and no PR or QA lines; `spawn hat=analyst` refuses
  one without them, starts without a plan session, and its guard lets it write only its plan, that report, that
  folder and its status log. Its plan holds questions, sources, evidence and what is out of scope instead of tests
  (`hw-plan check --hat analyst`), and the report follows the `analysis` skill: bottom line first, every claim cited,
  proven and inferred apart, a "Not established" section. `hw-employee finish` refuses it without that report and
  section, or when the worktree changed. Nothing lands, so no review, QA or merge follows: the watcher says so, and
  `close` takes the clean worktree as landed.
  <!-- test: test_hw.py::HwTests.test_an_analyst_brief_has_report_and_evidence_fields_and_no_pr_or_qa_lines; test_hw_assign.py::AnalystTests.test_an_analyst_needs_a_report_and_evidence_folder_inside_the_profile; test_hw_assign.py::AnalystTests.test_an_analyst_starts_without_a_plan_session_and_is_told_its_report_and_evidence; test_hw_deny.py::DecideTests.test_an_analyst_writes_only_its_plan_report_evidence_and_status_log; test_hw_deny.py::DecideTests.test_an_analyst_may_not_edit_the_worktree_commit_or_post; test_hw_plan.py::CheckTests.test_check_holds_an_analyst_plan_to_its_own_sections_not_to_tests; test_hw_worker_skills.py::ListedAndShownTests.test_the_analysis_skill_states_the_report_rules_and_plan_shape; test_hw_finish.py::FinishTests.test_an_analyst_report_without_not_established_is_refused; test_hw_finish.py::FinishTests.test_an_analyst_that_changed_the_worktree_is_refused; test_hw_assign.py::AnalystTests.test_an_analysts_done_names_the_report_and_needs_no_review_qa_or_merge; test_hw.py::HwTests.test_a_clean_analyst_worktree_is_landed_and_closes -->
- **The cache folders of test runs do not stall a task**, also when your `.gitignore` does not name them. A
  `__pycache__`, `.pytest_cache`, `.mypy_cache` or `.ruff_cache` folder that holds no tracked file is not a change: a
  plan session finishes with it there, and a worktree whose work has landed is removed with it. Workers and Herdwright's
  own check commands run with `PYTHONDONTWRITEBYTECODE=1`, so Python writes no `__pycache__` in the first place.
  Anything else a plan session leaves in the worktree still refuses its finish, and the refusal names the files. What
  your other tools leave behind (a `node_modules`, a build folder) belongs in your `.gitignore`.
  <!-- test: test_e2e_loop.py::FourSteps.test_a_project_whose_gitignore_names_no_cache_folder_runs_the_four_steps_with_nobody_deleting_one; test_hw_finish.py::FinishTests.test_a_cache_folder_a_test_run_leaves_behind_does_not_hold_a_plan_session_back_and_any_other_change_still_does; test_hw.py::HwTests.test_close_removes_a_landed_worktree_that_holds_only_the_cache_folders_of_test_runs; test_hw_checks.py::ChecksTests.test_a_check_is_run_so_that_python_writes_no_bytecode_into_the_worktree; test_hw_assign.py::SpawnTests.test_build_records_the_session_and_writes_its_files -->
- **The plan is test first.** It lists the existing behaviour to protect with the test that pins each, one new test
  per requirement that must fail first, and a checklist of steps that each name their tests; a repository without
  tests says so instead. A plan session finishes only on such a plan, and the build skill adds those tests before
  it changes the code.
  <!-- test: test_hw_plan.py::CheckTests.test_a_plan_without_the_behaviour_to_protect_or_the_new_tests_is_refused; test_hw_plan.py::CheckTests.test_every_step_names_its_tests_but_the_pr_step_and_the_finish_line; test_hw_plan.py::CheckTests.test_a_repository_without_tests_says_so; test_hw_finish.py::FinishTests.test_a_plan_session_without_a_plan_a_build_can_follow_is_refused; test_hw_worker_skills.py::GuaranteeTests.test_the_plan_and_the_build_work_test_first_from_one_plan -->
- **A build starts only on a plan the coordinator checked against the brief** (`bin/hw plan check`, which holds the
  plan to what `hw-plan check` and the plan session's own finish hold it to). Your own approval
  of the plan is off by default; switch it on (`bin/hw configure --plan-approval on`, or tell the coordinator) and
  no build starts until you approved its plan, unless the coordinator's check finds nothing for you to decide: then
  `bin/hw plan check <T> ok` approves it by rule (switch that off with `--auto-plan-approval off`). A plan the
  coordinator marks `open=Product`, `open=Design` or `open=Business`, a task with an open question, or a plan whose session left follow-ups, still waits
  for you. On a task with a brief per repository each plan is checked and
  approved on its own (`repo=<repo>`): the check of one does not start the build of another.
  <!-- test: test_hw_assign.py::FourStepTests.test_a_build_waits_for_a_finished_plan_and_the_coordinators_check; test_hw_assign.py::FourStepTests.test_a_plan_check_holds_what_hw_plan_check_holds; test_hw_finish.py::FinishTests.test_a_plan_session_finishes_on_what_hw_plan_check_holds; test_hw_plan.py::CheckTests.test_a_plan_check_holds_what_lint_holds; test_hw_assign.py::FourStepTests.test_the_check_of_one_plan_does_not_start_the_build_on_another_brief; test_hw_assign.py::FourStepTests.test_plan_approval_is_given_for_one_plan_of_a_task_with_two; test_hw_assign.py::FourStepTests.test_a_new_plan_needs_a_new_check; test_hw_assign.py::FourStepTests.test_plan_approval_is_off_by_default_and_when_on_a_build_waits_for_the_users_words; test_e2e_loop.py::FourSteps.test_with_plan_approval_on_the_build_waits_for_the_users_approval; test_hw_configure.py::OnClaudeCode.test_plan_approval_is_off_until_the_user_switches_it_on_and_off_again; test_hw_assign.py::FourStepTests.test_a_checked_plan_with_nothing_open_is_approved_by_rule; test_hw_assign.py::FourStepTests.test_a_plan_with_an_open_decision_still_waits_for_the_user; test_hw_assign.py::FourStepTests.test_an_open_question_of_the_task_keeps_the_plan_for_the_user; test_hw_assign.py::FourStepTests.test_open_takes_product_design_or_business; test_hw_assign.py::FourStepTests.test_with_plan_approval_by_rule_off_every_plan_waits_for_the_user -->
- **A build continues from the ticks.** Each ticked step says where its evidence is (a test name or a commit), and a
  build that takes over, a fix round or a restarted session is told the first unticked step and not to redo a ticked
  one.
  <!-- test: test_hw_assign.py::FourStepTests.test_a_second_build_continues_from_the_first_unticked_step; test_hw_assign.py::FourStepTests.test_a_fix_round_on_a_finished_plan_adds_its_steps_below; test_hw_finish.py::FinishTests.test_a_build_on_a_test_first_plan_finishes_only_with_evidence_on_each_tick; test_hw_plan.py::CheckTests.test_a_tick_says_where_its_evidence_is -->
- **A fix round proves each blocker closed.** A build that follows a review or QA verdict of `blockers` is told each
  blocker by name in its first prompt (`S<session>#<n>`: the n-th `[blocker]` item, or failed or blocked QA case, of
  that session's findings file; a file where none can be read is one blocker, `S<session>`). `hw-employee finish`
  refuses it until each name stands in a ticked step of its plan with evidence: the test or run that proves it
  closed, or the answer on record if it is not fixed. The next review judges the evidence. Only blockers since the
  task's last finished build are asked; a build with none finishes and is prompted as before.
  <!-- test: test_hw_finish.py::FinishTests.test_a_fix_build_with_an_unanswered_blocker_is_refused_and_names_it; test_hw_finish.py::FinishTests.test_a_fix_build_finishes_when_each_blocker_has_a_ticked_step_with_evidence; test_hw_finish.py::FinishTests.test_a_qa_reports_failed_and_blocked_cases_are_blockers_to_answer; test_hw_finish.py::FinishTests.test_a_blockers_file_with_no_readable_blocker_needs_one_proof_for_the_file; test_hw_finish.py::FinishTests.test_only_the_blockers_since_the_last_finished_build_are_asked; test_hw_finish.py::FinishTests.test_only_a_build_is_held_to_the_tasks_blockers; test_hw_employee.py::FindingsInTheFirstPromptTests.test_a_build_after_blockers_is_told_each_blocker_by_name_and_how_to_answer_it; test_hw_employee.py::FindingsInTheFirstPromptTests.test_a_build_without_blockers_to_answer_reads_no_blocker_rule -->
- **A small task skips the plan session**: its build writes the plan itself, to the same rules (it finishes only
  on such a plan), then QA and review follow. The coordinator's manual tells it to mark a task small at intake when it is one repository, leaves no
  decision open and is about an hour of work or less, and to tell you; you can overrule it either way
  (`bin/hw task set <T> size=normal|small`). A task that was open before you upgraded keeps the flow it started in.
  <!-- test: test_e2e_loop.py::FourSteps.test_a_small_task_runs_build_with_its_own_plan_then_qa_and_review; test_hw_finish.py::FinishTests.test_the_build_of_a_task_with_a_size_finishes_only_on_a_test_first_plan; test_hw_assign.py::FourStepTests.test_the_build_of_a_small_task_starts_without_a_plan_session_and_writes_its_own_plan; test_hw_assign.py::FourStepTests.test_a_task_is_normal_unless_it_is_marked_small; test_hw_assign.py::FourStepTests.test_a_task_from_before_the_four_steps_keeps_the_flow_it_started_in; test_hw_repo_instructions.py::ToolInsideItselfTests.test_the_manual_and_the_skills_run_a_task_in_four_steps_and_say_when_it_is_small -->
- **Review and QA start only when the build's plan is complete** (on a task of the four steps, not before a build
  has run: a written plan is not one), and a session finishes only with its own plan ticked.
  <!-- test: test_hw_assign.py::SpawnTests.test_review_and_qa_wait_for_a_complete_build_plan; test_hw_assign.py::FourStepTests.test_review_and_qa_wait_for_a_build_on_a_normal_task; test_hw_assign.py::FourStepTests.test_review_and_qa_of_a_small_task_wait_for_its_build; test_hw_finish.py::FinishTests.test_a_build_with_an_unticked_plan_step_is_refused_until_it_is_ticked -->
- **A merge waits for a clean review and a clean QA** by sessions that did not write the code, in `bin/hw merge` and in
  the git hooks; your override is possible and is logged. Verdicts are about the code, not the commit: a later commit
  of only plan files or `profile/` keeps them.
  <!-- test: test_e2e_loop.py::Merge.test_a_merge_waits_for_a_clean_review_and_qa; test_hooks.py::ReferenceTransaction.test_unreviewed_work_is_not_merged; test_hooks.py::ReferenceTransaction.test_work_that_changed_after_its_verdicts_is_not_merged; test_hooks.py::ReferenceTransaction.test_the_users_override_is_logged; test_hw_gates.py::MergeGateTests.test_a_commit_of_only_plan_files_keeps_review_and_qa; test_hw_gates.py::MergeGateTests.test_other_files_in_a_change_folder_are_code; test_hw_gates.py::CoreTreeTests.test_plan_files_are_left_out_in_any_repository; test_hw_finish.py::FinishTests.test_a_plan_file_commit_does_not_refuse_a_verdict -->
- **Standing go-aheads**, each on until you switch it off with `bin/hw configure`: once review and QA of a task in
  Herdwright's own checkout are clean, the watcher merges its branch through `bin/hw merge` (`--auto-merge`) and
  carries its core commits to your local `main` with `bin/hw-core-sync --apply`, never pushing (`--core-sync-after-merge`);
  a refused merge or a stopped sync is told to the coordinator once. The task's finished note says in one
  "Without you:" line what was approved, merged or carried without you.
  <!-- test: test_hw_conductor.py::AutomaticMergeTests.test_a_task_with_clean_review_and_qa_is_merged_by_the_conductor; test_hw_conductor.py::AutomaticMergeTests.test_a_clean_task_is_merged_and_its_core_commit_reaches_main; test_hw_conductor.py::AutomaticMergeTests.test_no_merge_while_review_or_qa_is_not_clean; test_hw_conductor.py::AutomaticMergeTests.test_a_refused_automatic_merge_wakes_once; test_hw_conductor.py::AutomaticMergeTests.test_only_a_branch_of_herdwrights_checkout_on_its_branch_is_merged; test_hw_conductor.py::AutomaticMergeTests.test_with_the_automatic_merge_off_the_conductor_merges_nothing; test_hw_conductor.py::AutomaticMergeTests.test_a_core_sync_that_stops_wakes_once; test_hw_conductor.py::AutomaticMergeTests.test_with_core_sync_after_merge_off_nothing_goes_to_main; test_hw_configure.py::OnClaudeCode.test_each_standing_go_ahead_switches_off_and_on_alone; test_hw_ready.py::ReadyMessageTests.test_the_ready_message_says_in_one_line_what_went_without_the_user -->
- **A worker that reports done without QA is flagged**, and a session is closed and its worktree removed only when its
  work has landed. The plan's last line, which `hw-employee finish` ticks after the build's last commit, is no work: a
  merged worktree whose only uncommitted change is that tick is removed; any other change still keeps it.
  <!-- test: test_e2e_loop.py::Watch.test_a_done_without_qa_is_flagged; test_e2e_loop.py::Close.test_closing_refuses_unlanded_work; test_e2e_loop.py::Close.test_closing_removes_a_landed_worktree; test_hw.py::HwTests.test_close_removes_a_landed_worktree_whose_only_leftover_is_the_finish_tick -->
- **The coordinator does not do the work itself**: a guard stops its edits and file-writing shell commands in your
  project repositories, and lets only git commands that read run there (`status`, `log`, `diff`, `show`, the listing
  forms of `branch` or `worktree`, ...): `commit`, `worktree add`, `branch <name>`, `fetch` and every other git command
  are refused. So is a command line that sets a `GIT_*` variable (`GIT_DIR=<project>/.git git ...`), and one written
  in more than plain commands: the guard reads a small grammar and refuses the rest (see "What the guards are, and
  what they are not").
  <!-- test: test_hw_pretool.py::PretoolTests.test_edits; test_hw_pretool.py::PretoolTests.test_git_writes; test_hw_pretool.py::PretoolTests.test_only_git_reads_run_in_a_project_repo; test_hw_pretool.py::PretoolTests.test_a_project_repo_under_a_temp_dir_is_still_a_project_repo; test_hw_pretool.py::PretoolTests.test_file_writers; test_hw_pretool.py::PretoolTests.test_no_command_line_sets_a_variable_git_or_a_program_would_follow; test_hw_pretool.py::PretoolTests.test_what_the_guard_cannot_read_with_certainty_is_refused; test_hw_pretool.py::PretoolTests.test_on_a_real_shell_every_refused_route_reaches_the_project_repo -->
- **Workers cannot post outward**: outward commands and the tools listed under `worker.deny_tools` are denied to them,
  and the profile template lists the write tools of one tracker and wiki connector.
  <!-- test: test_hw_deny.py::DecideTests.test_outward_commands_are_denied_by_prefix_whatever_the_program_path_or_env; test_hw_assign.py::RenderedPolicyTests.test_claude_settings_deny_the_tools_the_profile_names; test_hw_release.py::TemplateDenyTests.test_a_session_built_from_the_template_denies_the_tracker_and_wiki_write_tools -->
- **One coordinator per profile**: a second session cannot take the profile's lock silently.
  <!-- test: test_e2e_loop.py::Lock.test_a_second_coordinator_cannot_take_the_lock_silently -->
- **The computer is held awake while a worker session runs, and let go when none does.** The watcher keeps `caffeinate -i`
  going for as long as a session is running (a session waiting for you, or an open PR alone, does not count) and ends it
  with the last running session. It ends with the watcher however that ends, `kill -9` included. Only macOS is covered;
  with no `caffeinate` everything else runs and you are told once. It stops idle sleep only: closing the lid on battery,
  a manual Sleep, a flat battery, or no watcher alive still pause the work, so after a wake run `check-workers`.
  <!-- test: test_e2e_awake.py::Hold.test_a_running_session_starts_one_hold_bound_to_the_watcher; test_e2e_awake.py::Hold.test_the_hold_ends_when_the_last_running_session_ends; test_e2e_awake.py::Hold.test_a_session_waiting_for_the_user_and_an_open_pr_do_not_hold; test_e2e_awake.py::Hold.test_a_killed_watcher_leaves_no_hold_behind; test_e2e_awake.py::Hold.test_no_hold_tool_runs_everything_else_and_says_so_once -->

The coordinator's manual (`manual.md`) also tells the model to ask instead of assuming, to show you the exact text
before anything goes to a tracker, wiki, chat or PR comment, and to write down what you teach it. Those are instructions
to a model. The tests show the manual says them; no test can promise a model follows them every time.
<!-- note: instructions to a model, not mechanisms -->

## Troubleshooting

- `bin/hw-setup` says a tool is missing: run it in a terminal on macOS and answer `y`, or install it from the list in
  [Install](#install), then re-run setup. An install that `FAILED` shows its output above the line; the others still ran.
  <!-- test: test_hw_setup.py::SetupCase.test_a_failed_install_is_reported_with_its_output_and_the_others_still_run -->
- `bin/hw-setup` says a tool was installed but is not on PATH: open a new terminal (for Homebrew's tools, after the
  "Next steps" its installer printed) and re-run setup.
  <!-- test: test_hw_setup.py::SetupCase.test_an_install_that_is_not_on_path_says_open_a_new_terminal -->
  <!-- note: common setup failure -->
- `gh auth status` fails: run `gh auth login` and choose HTTPS.
  <!-- note: GitHub authentication -->
- `herdr` is not found: open a new terminal after installing it, or add its bin directory to `PATH`.
  <!-- note: shell path -->
- On OpenCode the coordinator does not seem to start: run `bin/hw coordinator`, not plain `opencode`, and say "run bin/hw start" if it does not ask for your name.
  <!-- note: OpenCode startup -->
- A worker starts but does not get its brief: its guard did not stop the probe call; check `bin/hw status` and the worker's pane.
  <!-- note: worker startup -->
- `bin/hw start` refuses because of an old lock: close the old session and run it again.
  <!-- note: migration from the old name -->
- A command says the task database "is locked by another process": another `bin/hw` command is writing it; wait for it
  to finish and run yours again.
  <!-- test: test_hw.py::DatabaseFailureTests.test_a_locked_database_says_so_in_one_line; test_hw.py::DatabaseFailureTests.test_a_watcher_on_a_locked_database_says_so -->
- A command says the task database "cannot be read": the file `db/hw.db` is damaged. The line ends with the `cp` command
  that puts back the latest daily copy: the first attended `bin/hw start` of each day copies the database to
  `.cache/db-backups/hw-<date>.db` once it passes SQLite's check, and then deletes the older copy, so one copy is kept.
  A file that fails the check is not copied, and `start` says so. Work recorded since the copy was made is lost.
  <!-- test: test_e2e_loop.py::DatabaseFailure.test_a_corrupt_database_gives_one_plain_line; test_e2e_loop.py::DatabaseFailure.test_the_daily_copy_restores_the_tasks; test_hw_coordinator.py::StartTests.test_start_makes_one_copy_a_day; test_hw_coordinator.py::StartTests.test_only_the_newest_copies_are_kept; test_hw_coordinator.py::StartTests.test_a_damaged_database_is_not_copied; test_hw_coordinator.py::StartTests.test_a_non_interactive_start_makes_no_copy -->

## What you need

- [herdr](https://herdr.dev), `git`, the GitHub CLI `gh` (logged in) and `python3`. `bin/hw-setup` names each one that
  is missing and the line that installs it: on macOS the command below, elsewhere the tool's site. On macOS, in a
  terminal, it asks once and installs them. Without Apple's command line tools (`xcode-select -p` fails), the `git` and
  `python3` macOS ships are only stubs, so setup counts them missing.
  <!-- test: test_hw_setup.py::SetupCase.test_each_missing_tool_is_named_with_its_install_line_and_fails_the_run; test_hw_setup.py::SetupCase.test_elsewhere_a_missing_tool_points_to_its_site; test_hw_setup.py::SetupCase.test_without_apples_command_line_tools_git_counts_as_missing_and_the_dialog_starts -->
- One runtime: Claude Code (`claude`) or OpenCode (`opencode`). An install uses one of them, for the coordinator and
  the workers alike.
  <!-- test: test_hw_setup.py::SetupCase.test_one_runtime_is_enough_and_none_fails_the_run; test_hw_coordinator.py::RuntimeTests.test_a_worker_runs_on_the_installs_runtime_unless_spawn_names_one -->
- Herdwright was developed and tested on macOS, with Python 3.14 and OpenCode v2.2.7. Nothing else has been tried.
  <!-- note: where it was tested -->

## Install

1. Install the tools above and log in to your runtime and to GitHub (`gh auth login`). On macOS, setup (step 2) does
   this for you after one `y`: it runs the commands below for what is missing, Homebrew first when `gh` or `python3`
   needs it, then `gh auth login`. Without Apple's command line tools it starts their dialog and leaves the Homebrew
   installs for the rerun. The commands below are the ones each tool's own site gives for macOS; the version in
   brackets is the one Herdwright was tested with.
   <!-- test: test_hw_setup.py::SetupCase.test_in_a_terminal_one_yes_installs_every_missing_tool; test_hw_setup.py::SetupCase.test_without_homebrew_it_is_installed_first_under_the_same_yes; test_hw_setup.py::SetupCase.test_a_no_installs_nothing_and_names_each_install_line -->
   - herdr (0.9.5): `curl -fsSL https://releases.herdr.dev/app/install.sh | sh` ([herdr.dev](https://herdr.dev))
   - Claude Code (2.1.322): `curl -fsSL https://claude.ai/install.sh | bash`, then run `claude` once to log in
     ([setup](https://code.claude.com/docs/en/setup)); or OpenCode (v2.2.7):
     `curl -fsSL https://opencode.ai/v2/install | bash` ([docs](https://opencode.ai/docs))
   - Homebrew, which installs the GitHub CLI and Python:
     `/bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"` ([brew.sh](https://brew.sh))
   - GitHub CLI (2.101.0): `brew install gh` ([cli.github.com](https://cli.github.com))
   - git (2.54.0, Apple Git) comes with Apple's command line tools: `xcode-select --install`
   - Python (3.14.7): `brew install python@3.14`
   <!-- steps -->
2. Clone Herdwright and run its setup:
   `git clone https://github.com/SumitKPandit/Herdwright.git ~/herdwright && cd ~/herdwright && bin/hw-setup`
   With both Claude Code and OpenCode installed, a setup that cannot ask you (no terminal) ends this line with an
   error that names the fix: choose the runtime with `bin/hw-setup --runtime claude` or `--runtime opencode`.
   <!-- steps -->
   <!-- test: test_hw_setup.py::SetupCase.test_with_both_runtimes_and_no_answer_nothing_is_chosen_and_the_run_fails_until_one_is_named -->
3. Read what setup printed. It checks the tools (on macOS, in a terminal, installing what is missing after one `y`),
   checks the GitHub login (running `gh auth login` in a terminal), installs Herdwright's git guard hooks in this
   clone, and settles the runtime: the one that is installed. With neither installed it asks, in a terminal on macOS,
   which one to install; with both it asks which one you use; outside a terminal it tells you to run
   `bin/hw-setup --runtime claude|opencode`. Do what it lists as `left for you` (Apple's dialog, `gh auth login`, the
   first `claude` run that logs you in) and run it again; a run with nothing missing asks nothing and changes nothing.
   <!-- test: test_hw_setup.py::SetupCase.test_with_no_runtime_it_asks_which_to_install_and_installs_it; test_hw_setup.py::SetupCase.test_without_a_terminal_a_missing_github_login_is_a_step_left_for_you; test_hw_setup.py::SetupCase.test_a_complete_machine_in_a_terminal_asks_nothing_and_installs_nothing; test_hw_setup.py::SetupCase.test_homebrew_is_not_installed_when_nothing_needs_it; test_hw_setup.py::SetupCase.test_a_complete_machine_passes_and_gets_the_guard_hooks; test_hw_setup.py::SetupCase.test_with_both_runtimes_installed_it_asks_in_a_terminal_which_one_and_stores_the_answer; test_hw_setup.py::SetupCase.test_with_both_runtimes_and_no_answer_nothing_is_chosen_and_the_run_fails_until_one_is_named; test_hw_setup.py::SetupCase.test_running_it_again_changes_nothing -->
4. Start herdr: run `herdr` in a terminal. In its pane, go to the Herdwright folder (`cd ~/herdwright`) and start the
   coordinator: `claude` on Claude Code, `bin/hw coordinator` on OpenCode. To give it a workspace of its own instead,
   run `herdr workspace create --cwd ~/herdwright --label herdwright` from any herdr pane and switch to it.
   <!-- steps -->

   The first time `claude` starts in this folder it asks whether you trust it, and says it pre-approves the tool
   permissions in the folder's `.claude/settings.json`. "No, exit" is preselected and quits: choose "Yes, I trust
   this folder". Those settings are Herdwright's own: the coordinator's hooks (among them the guard described above)
   and the commands it may run without asking you each time (`bin/hw`, herdr's agent and read commands, and
   `git status|log|add|commit`, `gh pr list|view`).
   <!-- steps -->
5. Say hello. On Claude Code a hook of the session's start has already run `bin/hw start`, which found no profile:
   whatever your first message is, the coordinator asks you one thing, a short name, and runs `bin/hw first-run
   <name>`. That makes your own branch, `profile/<name>`, and a minimal profile on it, committed there and not pushed.
   Its rules tell workers to follow each repository's own branch names and commit messages, to push only their own
   task branch, and to open a pull request only when you say so. Then it asks you for a first task. There is no
   interview and no account check: the profile grows from your answers. From your first task on, each session start
   reminds you that the account checks are still to do and offers an optional backup of your profile to a private
   remote of your own: nothing is pushed unless you say yes. Say "set up my profile" to run the full onboarding, which
   does them and ends the reminder.
   <!-- test: test_hw_rename.py::OldNamesInACheckout.test_a_new_user_with_no_old_variable_is_asked_for_a_name; test_hw_coordinator.py::StartTests.test_a_new_user_on_opencode_is_asked_for_a_name_and_nothing_else_happens; test_hw_coordinator.py::StartTests.test_a_first_start_asks_for_a_name_and_nothing_else; test_hw_coordinator.py::StartTests.test_the_session_start_hook_starts_a_first_run_without_onboarding; test_hw_coordinator.py::StartTests.test_claude_code_runs_the_session_start_hook_once_and_once_per_start_file; test_hw.py::FirstRunTests.test_first_run_makes_the_profile_branch_and_a_minimal_profile; test_hw.py::FirstRunTests.test_the_first_run_profile_is_committed_on_its_branch_and_not_pushed; test_hw_worker_rules.py::FirstRunRulesTests.test_a_first_run_profile_gives_workers_the_follow_the_repo_rules; test_hw_coordinator.py::StartTests.test_a_first_run_marks_setup_pending_and_does_not_remind_yet; test_hw_coordinator.py::StartTests.test_a_first_run_profile_with_a_task_is_reminded_of_setup_at_start; test_hw_coordinator.py::StartTests.test_setup_done_ends_the_reminder -->

   Every later session starts the same way, a restarted one too: the hook runs `bin/hw start`, which takes the
   profile's lock for the session and prints the digest, and puts your profile and the lessons you taught in the
   session's context before your first message (the playbook and the failure modes are read when a spawn or a
   watcher event is handled, by the skills of those moments) (a file too long for a hook, over
   10,000 characters, is named for the session to read instead). The hook runs at every kind of start, so a resumed,
   cleared or compacted session pays for `start` and these files again. A worker session gets none of this, and
   neither does a `claude` started in another folder. A `claude -p` run in this folder gets the digest but takes no
   lock: nobody attends it. On OpenCode there is no such hook: see "On OpenCode".
   <!-- test: test_hw_coordinator.py::StartTests.test_the_session_start_hook_runs_start_for_a_known_user_under_the_session_claude_code_names; test_hw_coordinator.py::StartTests.test_the_session_start_hook_puts_each_start_file_in_context_and_start_names_only_one_too_long_for_a_hook; test_hw_coordinator.py::StartTests.test_the_session_start_hook_does_nothing_in_a_worker_session; test_hw_coordinator.py::StartTests.test_claude_code_runs_the_session_start_hook_once_and_once_per_start_file; test_hw_coordinator.py::StartTests.test_a_non_interactive_run_takes_no_lock_and_is_told_it_is_read_only -->

Setup asks nothing about models: see "Model, effort and sessions".
<!-- test: test_hw_setup.py::SetupCase.test_it_asks_nothing_about_models_and_writes_none -->

## Your first task

Your profile needs to know no repository yet. Then:
<!-- steps -->

1. Ask for something small, for example: "In `<repo>`, add a line to the README that says who maintains it. Base
   branch `main`." A repository the profile does not know yet: the coordinator asks for its path and base branch and
   records it (`bin/hw repo add`). The first one puts worktrees in a `.worktrees` folder beside it; it says so and
   names the command that moves them, `bin/hw repo worktrees --set <path>`. On the first task for a repository it
   also asks, once, what a new worktree needs before it runs (copy `.env`, install dependencies, pick ports), offering
   a draft from what it knows, and records your answer: `bin/hw repo setup <repo> "<command>"`, or `none`.
   <!-- test: test_hw.py::RepoAddTests.test_a_recipe_is_recorded_for_a_repo; test_hw.py::RepoAddTests.test_none_records_that_the_repo_needs_no_recipe; test_hw.py::RepoAddTests.test_a_recipe_for_an_unknown_repo_is_refused; test_hw_repo_instructions.py::ToolInsideItselfTests.test_new_task_asks_a_repos_recipe_once; test_hw.py::RepoAddTests.test_a_repo_is_recorded_with_its_path_and_base; test_hw.py::RepoAddTests.test_the_first_repo_puts_worktrees_beside_it_and_names_the_command_to_change_it; test_hw.py::RepoAddTests.test_the_worktree_folder_changes_with_one_command; test_hw_repo_instructions.py::ToolInsideItselfTests.test_new_task_records_an_unknown_repo_with_repo_add; test_e2e_loop.py::FirstRun.test_an_empty_profile_reaches_a_first_spawned_worker -->
2. The coordinator records a task and writes a brief with a plan section; it asks you for anything the brief needs and
   does not have.
   <!-- test: test_e2e_loop.py::Record.test_a_task_is_recorded; test_hw.py::HwTests.test_brief_scaffold_and_spawn_refuses_placeholders -->
3. It starts a worker: a new herdr workspace opens in a fresh worktree of your repository, on the task's branch, and
   the worker gets its brief as its first prompt. The branch starts from the base branch on `origin`, fetched first;
   a repository without an `origin` remote needs none: the branch starts from its local base branch. The worker starts
   once the new pane's shell has finished starting up; a shell that is still busy after 30 s ends the spawn with a
   message, its workspace closed and no session left behind. A repository with a setup recipe (`"setup"` in
   `config/projects.json`: a shell command, or `{"cmd", "timeout"}`, 600 s by default) gets it run in each worktree
   spawn makes, before the worker starts, with `HW_REPO_PATH` (the main checkout) and `HW_TASK` (the task's number,
   to pick ports from) set. A recipe that fails stops the spawn with its command, exit code and last 15 lines: no
   worker starts, the worktree is kept, and the next spawn runs the recipe again. Once it succeeds it does not run
   again; a repository without a recipe, or run in place, spawns as before.
   <!-- test: test_hw_assign.py::SpawnTests.test_a_repo_recipe_runs_in_the_new_worktree_before_the_worker_starts; test_hw_assign.py::SpawnTests.test_the_recipe_is_told_the_task_number_and_the_main_checkout; test_hw_assign.py::SpawnTests.test_a_worktree_set_up_once_is_not_set_up_again; test_hw_assign.py::SpawnTests.test_a_failing_recipe_stops_the_spawn_and_names_the_command_exit_and_output; test_hw_assign.py::SpawnTests.test_a_recipe_that_outlasts_its_timeout_fails_the_spawn; test_hw_assign.py::SpawnTests.test_after_a_failed_recipe_the_next_spawn_runs_it_again; test_hw_assign.py::SpawnTests.test_a_repo_without_a_recipe_spawns_as_before; test_hw_assign.py::SpawnTests.test_a_project_run_in_place_never_runs_a_recipe; test_hw_assign.py::SpawnTests.test_a_worktree_spawn_did_not_create_is_not_set_up; test_e2e_loop.py::Spawn.test_a_worker_starts_in_its_own_worktree_with_its_brief; test_e2e_loop.py::Spawn.test_with_an_origin_the_branch_starts_from_its_base_freshly_fetched; test_e2e_loop.py::Spawn.test_a_repo_without_an_origin_remote_gets_a_worktree_from_its_local_base; test_e2e_loop.py::Spawn.test_without_an_origin_and_without_the_base_branch_spawn_says_what_to_do; test_e2e_loop.py::Spawn.test_a_worker_starts_on_a_pane_whose_shell_is_still_starting; test_e2e_loop.py::Spawn.test_a_pane_that_never_becomes_available_leaves_no_half_made_session -->
4. The worker writes its plan file first and works through it (a task this small has no plan session of its own;
   a larger one starts with a plan session, and the coordinator checks its plan before the build). If it asks something, the coordinator puts the question
   to you with a number (`Q1`); answer in your own words.
   <!-- test: test_e2e_loop.py::Watch.test_a_question_is_reported_once_until_acknowledged; test_e2e_loop.py::Relay.test_an_answer_is_relayed_verbatim_and_recorded_and_a_working_worker_is_not_interrupted ; test_hw_assign.py::FourStepTests.test_the_build_of_a_small_task_starts_without_a_plan_session_and_writes_its_own_plan; test_hw_assign.py::FourStepTests.test_a_build_waits_for_a_finished_plan_and_the_coordinators_check -->
5. When the worker reports done, the coordinator tells you what was done and how it was checked.
   <!-- test: test_e2e_loop.py::Watch.test_a_done_is_reported_once_and_the_session_closed -->
6. Ask "what is in progress?" at any time: the answer comes from the database (`bin/hw status`), not from the model's
   memory.
   <!-- test: test_hw.py::HwTests.test_brief_status_is_bounded_and_start_prints_a_digest; test_hw_assign.py::WatcherAndStartTests.test_the_digest_and_status_show_each_session_with_its_own_plan_and_hat -->

## The board

`bin/hw start` starts the board and prints its link, `board: http://127.0.0.1:8378/`. Open it in a browser: it reads
the database again every 3 s, so it shows each change without a reload. A second start reuses the board that runs, or replaces it when the code has changed since it started.
<!-- test: test_hw_board.py::BoardStartTests.test_start_starts_the_board_and_prints_its_link; test_hw_board.py::BoardStartTests.test_a_second_start_reuses_the_running_board; test_hw_board.py::BoardStartTests.test_start_replaces_a_board_that_runs_older_code; test_hw_board.py::BoardServerTests.test_the_board_follows_each_write; test_hw_board.py::BoardPageTests.test_the_page_refreshes_its_data_on_a_timer -->

- **Needs input**, pinned across the top: open questions, tasks waiting on you, plans awaiting your approval (when
  plan approval is on) and tasks ready for your review, with the PR's link.
  <!-- test: test_hw_board.py::BoardColumnTests.test_a_task_with_an_open_question_needs_input_and_keeps_its_stage; test_hw_board.py::BoardColumnTests.test_a_task_waiting_on_the_user_needs_input; test_hw_board.py::BoardColumnTests.test_a_general_question_needs_input; test_hw_board.py::BoardColumnTests.test_a_plan_awaiting_approval_needs_input_until_approved; test_hw_board.py::BoardColumnTests.test_a_checked_plan_needs_no_input_when_approval_is_off; test_hw_board.py::BoardColumnTests.test_a_task_with_an_open_pr_needs_input_as_ready_for_review; test_hw_board.py::BoardColumnTests.test_a_task_whose_done_summary_named_its_pr_needs_input_as_ready_for_review -->
- **The columns**: Backlog, Planning, Building, Verifying, Reviewing and Done, each task in the step it is in or last
  reached; Done shows the newest 10 and counts the rest. Cancelled tasks are not shown. Each card shows the task's
  tokens so far, all four kinds summed, with no hats, sessions or plan steps.
  <!-- test: test_hw_board.py::BoardColumnTests.test_an_empty_board_has_every_column_empty_in_order; test_hw_board.py::BoardColumnTests.test_not_started_and_parked_tasks_are_in_the_backlog; test_hw_board.py::BoardColumnTests.test_a_running_step_puts_its_task_in_that_steps_column; test_hw_board.py::BoardColumnTests.test_between_steps_a_task_stays_in_its_last_steps_column; test_hw_board.py::BoardColumnTests.test_done_shows_the_newest_ten_and_counts_the_rest; test_hw_board.py::BoardColumnTests.test_a_cancelled_task_is_hidden; test_hw_board.py::BoardCostTests.test_each_task_carries_its_total_tokens; test_hw_board.py::BoardHidesDetailTests.test_the_board_hides_hats_sessions_plans_and_events -->
- **It stays on this machine and only reads**: it listens on 127.0.0.1, refuses a request that names another host,
  and answers nothing but the page, its data and its bundled fonts. It loads nothing from the network.
  <!-- test: test_hw_board.py::BoardServerTests.test_the_board_listens_on_this_machine_only; test_hw_board.py::BoardServerTests.test_a_request_for_another_host_is_refused; test_hw_board.py::BoardServerTests.test_the_board_only_serves_reads; test_hw_board.py::BoardServerTests.test_the_board_serves_its_bundled_fonts_only; test_hw_board.py::BoardPageTests.test_the_board_needs_no_node_at_run_time -->
- **Light or dark**: the page follows your system setting until you press its switch; your browser remembers the choice.
  <!-- test: test_hw_board.py::BoardPageTests.test_the_page_has_a_remembered_light_and_dark_switch -->
- **Another port**: set `"board_port": <port>` in `config/settings.json`. When the port is taken, `start` says so in one
  line and goes on without the board.
  <!-- test: test_hw_board.py::BoardStartTests.test_the_board_port_defaults_to_8378_and_follows_board_port; test_hw_board.py::BoardStartTests.test_start_says_when_the_board_did_not_start; test_hw_board.py::BoardStartTests.test_start_says_so_when_a_program_listens_on_every_address_at_the_port -->

## The desktop app

Herdwright also runs in one macOS window (Apple silicon), built from `app/` with
`npm --prefix app ci && npm --prefix app run dist`. The dmg in `app/release/` is signed ad hoc and not notarised: open
the app the first time with right-click > Open. It runs `bin/` from your Herdwright folder, so `git pull` still
updates Herdwright; rebuild the app only for a new version of the app itself.
<!-- steps -->

- On first launch its screens find your Herdwright folder (`~/herdwright`, one you pick, or a fresh clone there),
  run `bin/hw-setup` and, after one yes, `bin/hw-setup --yes`, which installs what is missing and signs in to GitHub and
  Claude Code in the browser without a terminal. They settle the runtime, on OpenCode its model, then make your profile
  from your short name and the assistant's name. A sign-in it cannot finish (OpenCode's) is shown with its command and
  Check again. If the folder's profile is held by a live Herdwright session, setup changes nothing and offers to open
  it read-only; the chat then offers to take over. The app ignores the Herdwright session variables of whatever
  launched it, so it always uses the profile in the folder you chose.
  <!-- test: test_app.py::AppSuite.test_the_apps_own_tests_pass; test_hw_setup.py::SetupCase.test_yes_without_a_terminal_installs_every_missing_tool -->
- The chat talks to the coordinator on the install's runtime: on Claude Code through the Claude Agent SDK in
  Herdwright's folder, with the same settings and hooks as `claude` there; on OpenCode through
  `bin/hw coordinator --serve`, which opens the same proven session as `bin/hw coordinator` without the TUI and keeps
  it until the app closes. A message typed while the coordinator works waits and goes after the turn; a turn a worker
  event started is marked "woken by workers".
  <!-- test: test_app.py::AppSuite.test_the_apps_own_tests_pass; test_hw_coordinator.py::ServeTests.test_serve_prints_the_proven_session_and_ends_its_server_when_stdin_closes -->
- The coordinator's conversation is kept small. Once it holds 100,000 tokens the app has the runtime compact it at
  the end of a turn, when no message of yours waits (one that arrives meanwhile goes after); the line above the box
  says so. The size is `"coordinator_compact_tokens"` in `config/settings.json`; 0 switches it off. A session's start
  after a compaction names every open thread again: questions, plans awaiting your approval, spawns waiting for a
  slot. In a Claude Code terminal no program can compact the session: there the coordinator is told once, at the same size, to
  ask you to type `/compact`. On Claude Code the app's coordinator also starts without six tools Herdwright never
  calls (`Workflow`, `ScheduleWakeup`, `AskUserQuestion`, `ReportFindings`, `ShareOnboardingGuide`, `ListAgents`).
  <!-- test: test_app.py::AppSuite.test_the_apps_own_tests_pass; test_app.py::RealClaudeCode.test_the_apps_coordinator_compacts_its_conversation_past_the_size; test_app.py::RealOpenCode.test_the_opencode_driver_compacts_the_conversation_past_the_size; test_app.py::RealClaudeCode.test_the_apps_coordinator_starts_without_the_tools_it_never_called; test_hw_coordinator.py::CompactionLevelTests.test_the_level_is_100k_tokens_unless_the_profile_sets_it_and_0_switches_it_off; test_hw_coordinator.py::StartTests.test_the_start_after_a_compaction_names_every_open_thread; test_hw.py::HwTests.test_in_a_terminal_the_coordinator_is_told_once_when_its_context_reaches_the_compaction_level; test_hw.py::HwTests.test_the_app_a_session_without_the_lock_and_a_level_of_0_are_told_nothing -->
- Everything that needs you comes in the conversation. Beside the name a count ("3 need you", hidden at 0) says how
  much waits: questions, plans to approve (with their task's open questions, counted once), PRs ready for review.
  Clicking it, or asking in your own words, has the coordinator bring the oldest item (`bin/hw next`): a question to
  answer with a click or your own words, a plan drawn in full with Approve and a box for changes, a PR with its link.
  Your answer goes to the coordinator, which relays it verbatim. The coordinator's own permission requests show in the
  chat at once, with Allow and Deny. A link in the chat opens in your browser.
  <!-- test: test_app.py::AppSuite.test_the_apps_own_tests_pass -->
- When something new needs you (a new card on Needs you, or a permission request of the coordinator) the app plays
  the Glass chime, also while its window is in front, and bounces its Dock icon while it is behind; several arriving
  in one read chime once. Cards already waiting when the app opens, or seen before and put in Later, do not chime; a
  card that left the board and comes back does. The Dock icon's badge counts every item waiting on you, Later and
  permission requests included, and drops as you answer them. The app has no switch and shows no banner: macOS does
  not let the ad-hoc-signed app post notifications.
  <!-- test: test_app.py::AppSuite.test_the_apps_own_tests_pass -->
- Settings, in the list's foot, opens one page with what `bin/hw configure` holds, in five groups and a fold: Team (the team mode
  switch and the roster: Add a teammate, Edit and Remove on each teammate, and the former teammates with Bring back,
  each in a dialog that runs one `bin/hw team` command and shows its sentence when it refuses), Models (the model and
  effort of every session and of each step, each a choice from the runtime's own list, the effort following the model),
  Go-aheads (plan approval and the three standing go-aheads), Sessions (how many may be open) and Skills (a row per
  teammate with a box for each skill you installed at user level that no hat follows; the skills her work needs and the
  repository's own come on their own and have no box, and a name already in her file that is not offered is kept, shown as
  "also kept"). Under them a collapsed Advanced fold holds Levels (the model and effort each of junior, mid and senior
  sets), and stays open across a redraw. A change to a level, a model, a go-ahead or a session limit is held
  until its group's Save, which runs one `bin/hw configure` command per changed setting and shows what the command now
  holds; Skills' Save runs one `bin/hw team edit <handle> --skills ...` per changed teammate, with her whole list; a value the
  command refuses shows its words and changes nothing. The page copies no rule of the commands.
  <!-- test: test_app.py::AppSuite.test_the_apps_own_tests_pass; test_hw_configure.py::ConfigureAsJson.test_a_refused_value_is_the_commands_own_words_and_stores_nothing; test_hw_team_hiring.py::EditSkillsTests.test_an_edit_writes_only_the_skills_line_and_clear_empties_it -->
- The app starts herdr itself: when its window opens and every 30 s after, `bin/hw runner start` starts herdr's
  server unless one runs, in a session of its own, so closing a terminal or quitting the app leaves it and the workers
  running. A server you started yourself is used as it is. A server that does not come up is said in the chat once;
  without herdr the window opens setup's Tools step, which installs it.
  <!-- test: test_hw_runner.py::RunnerServerTests.test_start_starts_a_server_when_none_runs; test_hw_runner.py::RunnerServerTests.test_start_leaves_a_running_server_alone; test_hw_runner.py::RealRunnerServerTests.test_the_server_outlives_the_process_group_that_started_it; test_app.py::AppSuite.test_the_apps_own_tests_pass -->
- Workers lists each running worker with its task, hat and state; a row shows its live screen, read-only. Quitting
  with workers running asks first: they go on unwatched until you open the app again.
  <!-- test: test_app.py::AppSuite.test_the_apps_own_tests_pass; test_hw_board.py::WorkerRouteTests.test_workers_json_lists_running_and_waiting_sessions_only; test_hw_board.py::WorkerRouteTests.test_screen_route_returns_the_workers_screen_and_404s_an_unknown_one -->
- With team mode on, the list's heading reads Teammates and lists each teammate at work: their face in a circle (the
  picture they uploaded, else the face drawn for them, else their first letter on their colour), their name and, under it, what they do (analysis, plan, build, review or QA) and the task; a click
  shows the live screen as a Workers row does. A session with no teammate is listed below them as a worker. Under Team a
  Team chat row opens the team chat's page (with team mode off there is no such row and the heading reads Workers).
  <!-- test: test_app.py::AppSuite.test_the_apps_own_tests_pass; test_hw_board.py::WorkersTeammateTests.test_a_row_names_its_teammate_in_team_mode; test_hw_board.py::WorkersTeammateTests.test_a_session_with_no_teammate_has_none; test_hw_board.py::BoardTeamModeTests.test_the_board_says_whether_team_mode_is_on; test_hw_board.py::WorkersTeammateTests.test_a_row_carries_the_teammates_face_number_and_picture -->
- The team chat's page lists one post per task, Zed's, with its picture, name, text, time and how many replies it has
  ("12 replies", "1 reply", none for 0); a click on the replies opens that task's thread on the right (the post and its
  replies, each with picture, name, text and time), another post's replies replace it and Close hides it. It reads the
  board's `/chat.json` and `/chat/T<n>.json` every five seconds while the page is open and nothing while it is away; it
  says why it is empty or cannot be read.
  <!-- test: test_app.py::AppSuite.test_the_apps_own_tests_pass; test_hw_board.py::ChatEndpointTests.test_the_channel_and_a_thread_are_served_read_only -->

## Model, effort and sessions

Herdwright ships no model, no effort and no variant, and never picks one for you.
<!-- test: test_hw_configure.py::TemplateTests.test_the_template_ships_no_model_effort_or_variant; test_hw_configure.py::TemplateTests.test_no_model_is_written_into_the_code_as_a_fallback -->

- **Claude Code.** With nothing set, a worker is started without a model or an effort, so it runs on the default of
  your own Claude Code settings.
  <!-- test: test_hw_configure.py::OnClaudeCode.test_with_nothing_set_a_worker_is_started_without_model_or_effort_so_claude_codes_own_default_applies -->
- **OpenCode.** OpenCode's server has no default that is yours: a session created through it without a model ran a
  model the server picked, not the one the OpenCode TUI last used (observed on v2.2.7). So the first
  `bin/hw coordinator` asks once which model and variant to use, offers the model your TUI last used as the answer
  Enter accepts, and stores your answer. Without an answer it does not start, and no worker starts without a model.
  <!-- test: test_hw_coordinator.py::ModelQuestionTests.test_enter_accepts_the_model_and_variant_the_tui_last_used_and_they_are_stored; test_hw_coordinator.py::ModelQuestionTests.test_a_typed_model_wins_and_its_variant_is_not_guessed_from_another_model; test_hw_coordinator.py::ModelQuestionTests.test_without_an_answer_or_a_terminal_nothing_is_guessed_and_the_coordinator_does_not_open; test_hw_assign.py::OpenCodeTests.test_without_a_model_an_opencode_worker_is_refused_because_its_server_would_pick_one -->
- **Changing it.** Tell the coordinator which model, which effort (on OpenCode: variant) or how many sessions at once
  you want. Its manual tells it to store that with `bin/hw configure` and to tell you what was stored. The command
  writes your profile's config, and every worker started after it uses it, until you change it again;
  `--clear` drops a choice. On Claude Code a model's name is stored as you gave it: Herdwright does not know which
  models your Claude Code has.
  <!-- test: test_hw_repo_instructions.py::ToolInsideItselfTests.test_the_manual_and_onboarding_leave_model_effort_and_sessions_to_the_user_and_name_the_command; test_hw_configure.py::OnClaudeCode.test_what_the_user_asked_for_is_stored_confirmed_and_used_by_every_later_worker; test_hw_configure.py::OnOpenCode.test_what_the_user_asked_for_is_stored_confirmed_and_used_by_the_next_worker; test_hw_configure.py::OnClaudeCode.test_clearing_a_choice_goes_back_to_claude_codes_own_default -->
- **Per step.** Each of the four steps, and the coordinator, can have its own model and effort (on OpenCode:
  variant): tell the coordinator, for example "plan on the strongest model, QA on a cheap one", or run
  `bin/hw configure --step plan|build|qa|review|coordinator --model <m> --effort <e>`. A worker is started with its
  step's choice; what a step lacks is what holds for every session, and with nothing set anywhere it is as above.
  <!-- test: test_hw_configure.py::OnClaudeCode.test_each_step_runs_on_its_own_model_and_effort_and_what_it_lacks_is_what_holds_for_every_session; test_hw_configure.py::OnOpenCode.test_each_step_runs_on_its_own_model_and_variant_and_what_it_lacks_is_what_holds_for_every_session; test_hw_configure.py::OnClaudeCode.test_a_step_with_nothing_set_anywhere_starts_without_model_or_effort; test_hw_configure.py::OnClaudeCode.test_clearing_a_steps_choice_goes_back_to_what_holds_for_every_session; test_hw_repo_instructions.py::ToolInsideItselfTests.test_the_manual_and_the_skills_run_a_task_in_four_steps_and_say_when_it_is_small -->
- **Per seniority level.** `bin/hw configure --level junior|mid|senior --model <m> --effort <e>` sets what a teammate of
  that level runs on when their file sets no model or effort of its own (team mode, below): change it once and every
  teammate at that level follows from their next step.
  <!-- test: test_hw_configure.py::ConfigureLevelsTests.test_a_level_is_stored_shown_and_cleared_beside_the_rest; test_hw_team_spawn.py::LevelFollowTests.test_a_changed_level_moves_every_teammate_who_follows_it -->
- **Sessions at once.** The limit counts Herdwright's own sessions of your runtime: the coordinator and the workers it
  started that are still running. Your own sessions in herdr are not counted, nor is a worker waiting on your answer:
  it does nothing while it waits, unless it asked and carried on, and then it counts while it works. A worker beyond the
  limit is not started and its task stays queued, with the spawn's arguments. Your answer to a waiting worker while
  every slot is taken is recorded and held; the watcher gives it when a slot frees, before any queued spawn. When the
  watcher closes a finished session, or a worker starts waiting on you, it starts the queued spawns itself, as many as there are free slots: those of tasks with a ticket first, then the rest, oldest
  first within each, each exactly as it was asked for and through
  every check a spawn passes. One whose brief or branch changed since, or that a check now refuses, is not started: the
  coordinator is told why, once. The template sets 3 for Claude Code. Not set: no limit.
  <!-- test: test_hw.py::HwTests.test_max_running_counts_only_herdwrights_own_sessions_and_queues_the_rest; test_hw_conductor.py::FreedSlotTests.test_a_ticketed_wait_starts_before_an_unticketed_one_queued_earlier; test_hw_conductor.py::FreedSlotTests.test_queue_order_holds_within_ticketed_and_unticketed_work; test_hw_configure.py::TemplateTests.test_the_template_ships_no_model_effort_or_variant; test_hw_conductor.py::FreedSlotTests.test_waiting_spawns_start_in_start_order_until_no_slot_is_left; test_hw_conductor.py::FreedSlotTests.test_a_changed_brief_or_branch_is_not_started; test_hw_conductor.py::FreedSlotTests.test_a_refused_spawn_is_reported_once_and_the_next_one_is_tried; test_hw.py::HwTests.test_a_worker_waiting_on_the_user_holds_no_slot_unless_it_carried_on_working; test_hw_conductor.py::FreedSlotTests.test_a_worker_that_asks_frees_its_slot_for_a_waiting_spawn; test_hw_conductor.py::FreedSlotTests.test_an_answered_session_takes_a_freed_slot_before_a_waiting_spawn; test_hw_coordinator.py::RelayTests.test_with_every_slot_taken_an_answer_is_held_and_given_when_a_slot_frees -->
- **The queue.** `bin/hw queue list` shows the queued spawns in the order they will start. When you ask for something
  to go first, `bin/hw queue first <T>` puts that task's queued spawns at the head, ahead of ticketed work, until they
  start; the latest one moved starts first. `bin/hw queue drop <T> [hat=]` drops one so it never starts.
  <!-- test: test_hw.py::QueueCommandTests.test_list_shows_waits_in_start_order; test_hw_conductor.py::FreedSlotTests.test_a_wait_moved_to_the_head_starts_first; test_hw_conductor.py::FreedSlotTests.test_the_latest_move_is_at_the_head; test_hw_conductor.py::FreedSlotTests.test_a_move_holds_until_the_spawn_starts; test_hw_conductor.py::FreedSlotTests.test_a_dropped_wait_never_starts -->
- `bin/hw start` shows what workers run on at the start of every session, each step's own choice included, and
  whether plan approval is on.
  <!-- test: test_hw_configure.py::StartSaysWhatWorkersRunOn.test_start_names_the_choices_and_a_new_limit_shows_on_the_next_start; test_hw_configure.py::StartSaysWhatWorkersRunOn.test_start_names_each_steps_own_choice_and_plan_approval_when_it_is_on -->

The coordinator's own model: with nothing set for it, on Claude Code it is the model you start `claude` with, which
workers do not inherit; on OpenCode the stored model. A choice for it (`--step coordinator`) holds from its next
start. On OpenCode `bin/hw coordinator` opens the session on it. On Claude Code it is written to
`.claude/settings.local.json` in Herdwright's folder (`model`, `effortLevel`), which `claude` reads when it starts
there; the effort `max` cannot be stored that way, so it is refused.
<!-- test: test_hw_configure.py::OnClaudeCode.test_the_coordinators_own_choice_is_written_where_its_claude_reads_it_at_the_next_start; test_hw_configure.py::OnOpenCode.test_the_coordinator_opens_on_its_own_model_and_variant; test_hw_coordinator.py::KitTests.test_the_config_dir_holds_model_variant_permissions_instructions_and_the_guard -->

Neither runtime lets the coordinator change the model of its own running session: only you can, with `/model` in
Claude Code or the model picker in OpenCode. That Claude Code picks up the two settings at its next start, and keeps
`max` for one session only, is how Claude Code behaved when this was written, not something Herdwright's tests can show.
<!-- note: how the runtimes behave; observed, not a tested mechanism -->

## Your team

A team is optional. Team mode is off until you switch it on (`bin/hw configure --team-mode on`, or tell the coordinator);
off, Herdwright works as it always did, for a new profile and for one made by an older release: an upgrade writes no
team file and no setting. A task keeps the mode it started in: one already running finishes with workers, and one that
started with the team finishes with it, whichever way you switch.
<!-- test: test_hw_configure.py::TeamModeTests.test_team_mode_is_off_by_default_and_the_report_is_unchanged; test_hw_configure.py::TeamModeTests.test_team_mode_switches_on_and_off_and_changes_no_other_setting; test_hw_configure.py::TeamModeTests.test_a_value_other_than_on_or_off_is_refused; test_hw_team.py::TaskModeTests.test_a_running_task_finishes_the_way_it_started; test_hw_team.py::TaskModeTests.test_a_worker_task_stays_a_worker_task_when_team_mode_goes_on; test_hw_team.py::TaskModeTests.test_a_team_task_stays_a_team_task_when_team_mode_goes_off; test_hw_old_profiles.py::TeamAddedTests.test_an_old_profile_gains_only_the_empty_teammate_column_and_no_team_files_or_settings -->

**The first time you switch team mode on, Herdwright makes a starter team**: three Mid teammates, each good for every role, with
names and colours from the built-in list, made at once with no question. It happens only when the profile holds no teammate
file at all: not one in `team/`, whether active, paused, leaving or not valid, and none in `team/.archive/` (a removed teammate's
file is kept for a re-hire, so it counts). So switching off and on again, or switching on after everyone was removed, makes nobody:
re-hire or add a teammate from Settings. The three are made whole or not at all, before team mode is set, and switching off keeps
them. A running task is not touched.
<!-- test: test_hw_team_starter.py::StarterTeamTests.test_first_turn_on_makes_three_mid_all_rounders; test_hw_team_starter.py::StarterTeamTests.test_the_turn_on_names_the_team_and_json_stays_json; test_hw_team_starter.py::StarterTeamTests.test_a_second_turn_on_changes_nothing; test_hw_team_starter.py::StarterTeamTests.test_a_roster_with_an_active_teammate_is_left_as_it_is; test_hw_team_starter.py::StarterTeamTests.test_any_teammate_file_means_no_starter_team; test_hw_team_starter.py::StarterTeamTests.test_a_stray_memory_folder_refuses_and_makes_nothing; test_hw_team_starter.py::StarterTeamTests.test_a_failed_write_leaves_no_team_and_no_team_mode; test_hw_team_starter.py::StarterTeamTests.test_turning_off_keeps_the_team; test_hw_team_starter.py::StarterTeamTests.test_off_then_on_changes_nothing -->

**A teammate is one file** you can edit by hand, `profile/team/<name>.md`, with her memory in the folder
`profile/team/<name>/` beside it (a file you wrote by hand gets the folder when the first session starts for her; one
that already has it is left as it is). The file's name is her handle: lowercase letters and digits, at most 16.
Herdwright reads it afresh each time.
```
---
name: Maya
colour: teal
seniority: mid
model: claude-sonnet-5-5
effort: high
roles: plan, build, qa, review, analyst
skills: plan-change, implement-change
status: active
---
You are warm and precise. You say what you did and what you did not check.
```
<!-- test: test_hw_team.py::TeammateFileTests.test_a_file_is_read_into_a_teammate; test_hw_team.py::TeammateFileTests.test_an_edit_by_hand_is_read_at_once; test_hw_team.py::TeammateFileTests.test_no_team_folder_is_an_empty_team_and_creates_nothing; test_hw_team_spawn.py::TeammateMemoryFolderTests.test_a_hand_made_teammate_gets_her_folder_when_a_step_starts; test_hw_team_spawn.py::TeammateMemoryFolderTests.test_her_learnings_are_kept_after_the_folder_was_made; test_hw_team_spawn.py::TeammateMemoryFolderTests.test_an_existing_folder_and_its_memory_are_left_alone; test_hw_team_spawn.py::TeammateMemoryFolderTests.test_a_refused_spawn_makes_no_folder; test_hw_team_spawn.py::SpawnWithoutATeamTests.test_a_spawn_makes_nothing_in_the_team_folder -->

The header's `roles` are hats (`plan`, `build`, `qa`, `review`, `analyst`, comma separated, or `all`); `status` is
`active`, `paused` or `leaving` (a leaving teammate finishes the step she is on and takes no new one); `seniority`
(`junior`, `mid`, `senior`) is the level she follows. Her `model` and `effort` are her own and override her level's;
empty, she follows her level's (`bin/hw configure --level <level> --model <m> --effort <e>`, read at the start of each
step, so changing a level moves every teammate who follows it from their next step, never a session already running),
and a level with nothing set leaves what the step is configured with. `colour` is a colour word or `#rrggbb`. `skills`
are told to each session started for her, after the skills of its hat, on both runtimes (one her hat cannot load is not
for that step); nothing yet stops a session from loading another, and a teammate with no `skills` is told nothing more.
The text after the header is her voice card. `bin/hw team
check` exits 1 naming each file that cannot be used and why, and `bin/hw team list` shows the team with each bad file
marked, nothing skipped silently; a model or effort that comes from the level is marked with it, `(mid)`.
<!-- test: test_hw_team.py::TeammateFileTests.test_each_bad_file_is_named_with_its_problem; test_hw_team_spawn.py::TeammateSkillsTests.test_her_skills_are_in_the_first_prompt_on_claude_code; test_hw_team_spawn.py::TeammateSkillsTests.test_her_skills_are_in_the_first_prompt_on_opencode; test_hw_team_spawn.py::TeammateSkillsTests.test_every_hat_keeps_its_own_skill_sentence_and_adds_hers; test_hw_team_spawn.py::TeammateSkillsTests.test_an_empty_list_leaves_the_prompt_as_it_is; test_hw_team_hiring.py::RosterListTests.test_the_list_says_where_a_models_comes_from; test_hw_team_spawn.py::LevelFollowTests.test_a_changed_level_moves_every_teammate_who_follows_it; test_hw_team_spawn.py::LevelFollowTests.test_a_teammates_own_model_or_effort_overrides_the_level_field_by_field; test_hw_team_spawn.py::LevelFollowTests.test_an_unset_level_leaves_the_steps_own_choice; test_hw_team_spawn.py::LevelFollowTests.test_a_running_session_keeps_the_model_it_started_with; test_hw_configure.py::ConfigureLevelsTests.test_a_level_is_stored_shown_and_cleared_beside_the_rest; test_hw_configure.py::ConfigureLevelsTests.test_each_refused_level_change_says_why_and_stores_nothing -->
`bin/hw team list --json` and `bin/hw configure --json` print the same facts as one JSON object for a program, the
colour and skills of each teammate included; the text output stays as it is. The list also carries what a program needs to draw the
team without copying a rule: the `roles` there are, the word that means all of them (`all_roles_word`), each teammate's `open_steps` (the task and hat of each session not
closed), `last_active` (removing them would leave no active teammate), `level_model` and `level_effort` (what their level
sets, null when it sets none; `model` and `effort` stay the file's own), `tokens_this_month` (what she used in the sessions
started this month: `input`, `output`, `cache_read`, `cache_write`, their `total`, and `tasks`, a row per task with its `task`, `title` and `tokens`,
the task she started last first; null when none is counted, the figure the text list prints), the `former` teammates, and
the `user_skills` there are: the skills installed at user level (a folder with a `SKILL.md` in `~/.claude/skills`) less every
skill a hat follows, which is what a teammate's own `skills` may add. Both commands
name a value a level holds that the runtime refuses (after a runtime switch, say) in `level_problems` (the level, the key,
the value and why) and still print, so the Settings page opens and shows it; the text reports and a session start end with the sentence.
<!-- test: test_hw_configure.py::StaleLevelTests.test_the_state_prints_the_stored_value_and_names_the_problem; test_hw_team.py::TeamListAsJson.test_a_level_the_runtime_refuses_is_listed_and_does_not_stop_the_list; test_hw_team.py::TeamListAsJson.test_each_teammate_with_colour_and_each_bad_file_with_its_problem; test_hw_team.py::TeamListAsJson.test_a_teammates_skills_are_listed_none_is_an_empty_list; test_hw_team.py::TeamListAsJson.test_no_team_folder_is_an_empty_list; test_hw_team.py::TeamListAsJson.test_the_list_names_the_word_for_all_roles; test_hw_team_hiring.py::RosterListTests.test_last_active_is_true_only_when_removing_them_leaves_no_active_teammate; test_hw_team_hiring.py::RosterListTests.test_the_list_names_the_roles_and_each_former_teammate; test_hw_team.py::TeamCommandTests.test_the_text_list_is_pinned_line_for_line; test_hw_configure.py::ConfigureAsJson.test_every_value_is_printed_as_stored_and_nothing_is_written; test_hw_configure.py::TeamModeTests.test_the_whole_text_report_of_a_fully_set_profile_is_pinned; test_hw_team.py::TeamListAsJson.test_each_teammates_month_total_is_the_figure_the_text_list_prints; test_hw_team.py::TeamListAsJson.test_a_teammate_with_no_counted_tokens_has_null; test_hw_team.py::TeamListAsJson.test_the_tasks_of_the_month_are_rows_newest_first_and_add_up_to_the_total; test_hw_team.py::TeamListAsJson.test_uncounted_and_earlier_month_sessions_make_no_row; test_hw_team.py::TeamListAsJson.test_json_keeps_every_existing_key_unchanged; test_hw_team.py::TeamListAsJson.test_the_user_level_skills_are_listed_without_the_ones_a_hat_follows -->

**Hire, change, remove and bring back a teammate** with `bin/hw team` (the Settings page's Team group runs these and copies
none of their rules). `team propose [--json] [--not <handle>]…` gives a name from the built-in list that no teammate, former
teammate or `--not` has, and a `#rrggbb` colour no teammate holds; it writes nothing. `team add --name N --colour #rrggbb
--seniority S --roles R [--model M] [--effort E]` writes `team/<handle>.md` (the handle comes from the name; roles are any
combination of the hats, or `all`; a model or effort only when given, else the teammate follows their level) and the
folder for their memory. `team edit <handle>` changes only the header lines it names (`--name`, `--colour`, `--roles`,
`--seniority`, `--skills a,b`, `--model`, `--effort`, `--clear model|effort|skills`) and keeps the rest of the file, the voice card and the
memory; a new seniority never writes a model or effort, a changed role list applies to steps not yet started, and a step
already open is left alone. Each command prints one sentence, or `hw: <why>` and exits 1 with the team folder as it was:
a name already on the team, a colour that is not `#rrggbb`, an effort the runtime does not take, an unknown role.
Every write is a whole file or nothing.
<!-- test: test_hw_team_hiring.py::ProposalTests.test_a_proposal_is_free_and_changes_nothing; test_hw_team_hiring.py::ProposalTests.test_another_proposal_skips_the_ones_already_shown; test_hw_team_hiring.py::ProposalTests.test_with_no_name_left_the_user_types_one; test_hw_team_hiring.py::ProposalTests.test_the_starting_colour_is_not_one_a_teammate_holds; test_hw_team_hiring.py::AddTeammateTests.test_an_added_teammate_is_a_valid_file_with_a_memory_folder_and_can_be_picked; test_hw_team_hiring.py::AddTeammateTests.test_roles_are_any_combination_of_the_hats_and_an_unknown_or_no_role_is_refused; test_hw_team_hiring.py::AddTeammateTests.test_a_new_teammate_holds_no_model_or_effort_and_follows_the_level; test_hw_team_hiring.py::AddTeammateTests.test_each_refusal_says_why_and_leaves_nothing_behind; test_hw_team_hiring.py::EditTeammateTests.test_an_edit_changes_only_what_it_names_and_keeps_the_file_and_memory; test_hw_team_hiring.py::EditTeammateTests.test_a_new_seniority_writes_no_model_or_effort_and_keeps_an_override; test_hw_team_hiring.py::EditTeammateTests.test_a_role_change_leaves_the_open_step_alone_and_applies_to_the_next; test_hw_team_hiring.py::EditTeammateTests.test_each_refused_edit_says_why_and_changes_nothing; test_hw_team_hiring.py::WriteSafetyTests.test_a_failed_add_leaves_no_half_written_teammate; test_hw_team_hiring.py::EditSkillsTests.test_an_edit_writes_only_the_skills_line_and_clear_empties_it; test_hw_team_hiring.py::EditSkillsTests.test_each_refused_skills_edit_says_why_and_changes_nothing; test_hw_team_hiring.py::EditSkillsTests.test_an_edit_of_another_flag_keeps_the_skills_line; test_hw_team_hiring.py::EditSkillsTests.test_clear_still_refuses_a_key_that_is_not_one_it_takes -->

**A teammate's voice and face are ticked, not typed.** Two more header lines are optional: `traits: direct, concise` (up to
three of `warm`, `dry`, `direct`, `concise`, `curious`, `careful`, `encouraging`, `playful`) and `face: 17` (a number from 0
to 999999 that the app draws as a friendly face on her colour; no number and no picture is her first letter on her colour, as
before). `team propose` also gives the two traits the fewest teammates hold and a face number in a block of six that none of
the team's is in. `team add` and `team edit` take `--traits`, `--face` and `--face-image <file>` (`--clear traits|face|face-image`
in an edit); the voice card below the header is made from the traits: one line saying the voice is for chat lines and
summaries only, never code, plans or findings, then one sentence per trait, and is replaced whole by the next `--traits`.
Only a card made this way is changed: a file with card text and no `traits:` line is a card written by hand, and `--traits` and
`--clear traits` refuse it. A picture is a PNG, square, at most 512 x 512 and 300 KB (judged by its first bytes, never its name;
no SVG, which can hold script), kept as `team/<handle>/face.png` in her memory folder, so a removal archives it and a re-hire
brings it back; a refused add leaves nothing behind and a refused edit keeps the old picture. `team list --json` carries each
teammate's `traits`, `face`, `face_file` (the picture's path, or null), `card_by_hand`, and the `trait_names` there are with
`max_traits`. In the app, the add and edit dialogs show the traits as boxes (a fourth cannot be ticked while three are, and a card
written by hand shows none) and the face as six faces from the proposed one with Show others, Upload your own and Use the drawn
face; nothing is written until Add or Save. The app turns any picture it can read (up to 20 MB) into a centred 256 x 256 PNG
first, and the Team page, the sidebar and the team chat draw her face (a picture she uploaded wins over her number) and the Team
page lists her traits.
<!-- test: test_hw_team_voice.py::ProposalTests.test_two_traits_the_fewest_teammates_hold_and_a_face_nobody_holds; test_hw_team_voice.py::AddWithTraitsTests.test_traits_become_the_header_and_a_card_the_rules_hold; test_hw_team_voice.py::AddWithTraitsTests.test_an_empty_card_keeps_todays_rules_block; test_hw_team_voice.py::TraitCheckTests.test_traits_and_face_are_the_only_new_header_keys; test_hw_team_voice.py::TraitCheckTests.test_a_bad_trait_is_refused_with_the_traits_there_are_and_nothing_changes; test_hw_team_voice.py::EditTraitsTests.test_new_traits_replace_the_header_and_card_whole_and_nothing_else; test_hw_team_voice.py::EditTraitsTests.test_clearing_traits_leaves_no_traits_line_and_an_empty_card; test_hw_team_voice.py::HandWrittenCardTests.test_traits_are_refused_for_a_card_written_by_hand_and_the_file_is_unchanged; test_hw_team_voice.py::FaceNumberTests.test_a_face_number_is_written_changed_listed_and_cleared; test_hw_team_voice.py::FaceNumberTests.test_a_bad_number_is_refused_in_one_sentence_and_nothing_changes; test_hw_team_voice.py::UploadedFaceTests.test_a_picture_is_kept_in_her_memory_folder_and_listed; test_hw_team_voice.py::UploadedFaceRefusalTests.test_each_refusal_is_one_sentence_and_an_add_leaves_nothing_behind; test_hw_team_voice.py::UploadedFaceRefusalTests.test_a_refused_edit_keeps_the_old_picture; test_hw_team_voice.py::UploadedFaceRefusalTests.test_the_picture_goes_with_her_into_the_archive_and_back; test_hw_team_voice.py::ListTests.test_the_list_names_the_traits_to_offer_and_says_whose_card_is_by_hand; test_hw_chat.py::ThreadTests.test_each_message_carries_its_speakers_current_face_and_picture; test_app.py::AppSuite.test_the_apps_own_tests_pass -->

**Removing a teammate archives their memory and a re-hire restores it.** `team remove <handle>` lets a teammate finish the
step they are on: with a session open, their file's status becomes `leaving` and nothing moves; the last of their sessions
to close (`bin/hw close`) archives them. With none open they are archived at once. Archiving moves `team/<handle>.md` and
`team/<handle>/` (the memory) into `team/.archive/<handle>/`, which nothing reads as a teammate; a teammate who is leaving
cannot be changed, and removing the last teammate leaves a valid empty team. `team rehire <handle>` brings a former
teammate back `active` with the memory they had, byte for byte; it refuses when the handle or the name is taken, and an
add with a former teammate's name is refused with a pointer to it. A late report from a removed teammate's step makes no
memory folder.
<!-- test: test_hw_team_hiring.py::RemoveTeammateTests.test_an_idle_teammate_is_archived_with_their_memory_at_once; test_hw_team_hiring.py::RemoveTeammateTests.test_a_teammate_on_a_step_is_marked_leaving_and_not_moved; test_hw_team_hiring.py::LeavingSweepTests.test_a_leaving_teammate_is_archived_when_their_last_session_closes; test_hw_team_hiring.py::LeavingSweepTests.test_closing_a_worker_session_creates_nothing_in_the_team_folder; test_hw_team_hiring.py::RemoveTeammateTests.test_a_late_report_for_a_removed_teammate_makes_no_folder; test_hw_team_hiring.py::RemoveTeammateTests.test_each_refused_removal_says_why_and_a_failed_move_changes_nothing; test_hw_team_hiring.py::RemoveTeammateTests.test_a_move_that_fails_half_way_is_put_back; test_hw_team_hiring.py::RemoveTeammateTests.test_removing_the_last_teammate_leaves_a_valid_empty_team; test_hw_team_hiring.py::RehireTests.test_a_rehired_teammate_returns_active_with_the_same_memory; test_hw_team_hiring.py::RehireTests.test_a_rehire_that_cannot_happen_says_why_and_changes_nothing; test_hw_team_hiring.py::RosterListTests.test_nothing_under_the_archive_is_a_teammate_or_a_problem -->

**Each step goes to a free teammate who fits, chosen by code with no model call.** When a step is due (a plan, a
build, a review, a QA, an analysis) it goes to an active teammate whose roles include it and who has no session open
on any task (running, or finished and not yet closed; a step waiting for you or for Herdwright is parked, and a teammate
whose only open steps are parked is free: the answer then waits until she is back from the other step, unless the session
asked and carried on, which herdr shows as working). Among those, the one idle longest goes first,
then the handle. Nothing is reserved ahead: each step is picked when it starts, through the same `bin/hw spawn` that
starts every session. The builder of a task never reviews or tests it, a hand-over's replacement build counts as hers,
and a team of one cannot review her own work: that step is refused with its reason, never given to someone else.
When every teammate who could take the step is busy it waits as a full house does and starts when a teammate's
session closes; with team mode on the team's size is the only limit and `max sessions` does not apply. `bin/hw team
pick T<id> <hat>` shows who would take a step and why, and changes nothing.
<!-- test: test_hw_team.py::PickingRuleTests.test_a_step_goes_only_to_a_teammate_whose_roles_include_it; test_hw_team.py::PickingRuleTests.test_nobody_free_the_step_waits_and_no_teammate_is_invented; test_hw_team.py::PickingRuleTests.test_nobody_picks_their_own_build_for_review_or_qa; test_hw_team.py::PickingRuleTests.test_a_team_of_one_builds_but_cannot_review_her_own_work; test_hw_team.py::PickingRuleTests.test_no_teammate_with_the_role_is_a_refusal_not_a_wait; test_hw_team.py::PickingRuleTests.test_a_paused_or_leaving_teammate_gets_no_new_step; test_hw_team.py::PickingRuleTests.test_among_equals_the_longest_idle_goes_first; test_hw_team_spawn.py::SpawnForATeammateTests.test_each_step_is_picked_when_it_is_spawned; test_hw_team_spawn.py::SpawnForATeammateTests.test_a_wait_queues_and_a_refusal_starts_nothing; test_hw_team_spawn.py::SpawnForATeammateTests.test_in_team_mode_the_team_size_is_the_only_limit; test_hw_conductor.py::TeamSessionTests.test_a_replacement_build_is_the_same_teammates_and_a_retry_picks_again; test_hw_conductor.py::TeamSessionTests.test_a_step_waiting_for_a_teammate_does_not_hold_back_the_next; test_hw_team.py::TeamCommandTests.test_pick_shows_the_pick_and_changes_nothing -->

**A teammate whose session died is restarted once, then you are asked.** When the watcher closes a teammate's `running`
session because its agent stayed gone (the pane was closed, or the agent crashed or was killed), it starts a fresh session of
the same step for the same teammate on the same branch, through `bin/hw spawn` so every gate applies, and records a
`conductor` event (`build restarted: S4 → S7 (maya); its agent was gone`, or `build restart of S4 not started (maya): <why>`
when spawn refused it). A step is restarted once per task and hat, a refused or queued restart counts, and a restart is
never given to someone else: the builder rule still holds. When the restarted session dies too, nothing is started and one
question for you is put on the task (`bin/hw next`) naming the teammate, the step and the spawn line to run by hand. A session
that finished, one waiting for you (its answer replaces it, as for a worker), a token-cap stop and a usage limit are not
restarts, and with team mode off a gone worker is closed and told, as before.
<!-- test: test_hw_team_restart.py::FailedSessionTests.test_a_gone_session_is_restarted_by_the_same_teammate; test_hw_team_restart.py::FailedSessionTests.test_a_second_failure_asks_instead_of_restarting; test_hw_team_restart.py::FailedSessionTests.test_the_restart_keeps_the_teammate_and_never_gives_a_builder_its_own_review; test_hw_team_restart.py::FailedSessionTests.test_a_role_change_or_a_pin_cannot_give_a_review_to_its_builder_by_a_restart; test_hw_team_restart.py::FailedSessionTests.test_a_finished_or_waiting_session_is_not_restarted; test_hw_team_restart.py::FailedSessionTests.test_a_restart_that_is_refused_is_told_once_and_not_retried; test_hw_team_restart.py::WorkerGoneTests.test_without_a_team_a_gone_worker_is_only_closed_and_told; test_e2e_team.py::TeamRestart.test_a_dead_session_is_restarted_once_then_the_user_is_asked -->

**A step that waits frees its teammate.** A teammate's session waiting for your answer or for Herdwright's is parked: she can
take another step, as a person on a team would. The answer is recorded when you give it and held while she is on the other
step (the relay says so; the watcher gives it once her step closes or waits itself), and the session then goes on. A held
answer does not take a slot ahead of a queued step.
<!-- test: test_hw_team.py::PickingRuleTests.test_a_parked_session_frees_its_teammate; test_hw_team.py::PickingRuleTests.test_a_builder_never_takes_the_review_of_her_parked_build; test_hw_team_restart.py::ParkingTests.test_a_spawn_takes_a_teammate_whose_task_waits; test_hw_team_restart.py::ParkingTests.test_a_session_that_asked_and_carried_on_keeps_the_teammate_busy; test_hw_team_restart.py::ParkingTests.test_a_queued_step_starts_when_a_teammate_is_parked; test_hw_team_restart.py::ParkingTests.test_an_answer_waits_until_the_teammate_is_free_then_resumes_the_task; test_hw_team_restart.py::ParkingTests.test_relay_holds_an_answer_for_a_teammate_on_another_step; test_hw_team_restart.py::ParkingTests.test_an_answer_is_delivered_at_once_when_she_is_free; test_hw_team_restart.py::ParkingTests.test_a_held_answer_does_not_take_a_slot_ahead_of_a_queued_step; test_hw_team_hiring.py::LeavingSweepTests.test_a_leaving_teammate_with_a_parked_step_is_not_archived; test_e2e_team.py::TeamParking.test_a_teammate_whose_task_waits_takes_the_next_step -->

**Give a step to one teammate** by telling the coordinator ("give the review of T9 to Ben"), which runs `bin/hw team pin
T<id> <hat> <name>` (`unpin` takes it back). The pin is kept unless it breaks the rule above (she built the task, lacks the
role, is paused or leaving, or is not on the team): then it is refused with the reason and nobody else is picked in her place. A
pinned teammate who is busy is waited for. A pin holds for every later session of that step until it is taken back. In the
app, a task's detail on the Board has a Pins section: each step offers the team, Pin and Unpin run the same two commands
(the command's own sentence is shown when it refuses), and a pin shows while it holds, with whether it is ready, waiting
on her or can no longer hold, and why. `bin/hw team pins [--json]` is what it reads: the pins on open tasks while team
mode is on, each with what the picking rule does with it now; it writes nothing. `pin` and `unpin` need no coordinator lock,
so the app can make them.
<!-- test: test_hw_team.py::PinReadTests.test_the_pins_of_open_tasks_the_latest_wins_and_a_dash_removes; test_hw_team.py::PinReadTests.test_each_pin_says_what_it_is_doing_now_in_the_rules_words; test_hw_team.py::PinReadTests.test_a_task_that_is_over_shows_none; test_hw_team.py::PinReadTests.test_no_pin_no_team_or_team_mode_off_is_an_empty_list_and_nothing_is_written; test_hw_team.py::PinTests.test_a_session_that_is_not_the_coordinator_can_pin_and_unpin; test_hw_team.py::PinTests.test_pin_and_unpin_say_what_they_did_and_unpin_returns_to_ordinary_picking; test_hw_team.py::PinTests.test_a_pin_is_honoured_and_the_latest_wins; test_hw_team.py::PinTests.test_a_pin_that_breaks_the_rule_is_refused_with_its_reason; test_hw_team.py::PinTests.test_a_pin_and_an_unpin_are_kept_as_events; test_hw_team.py::PinTests.test_a_pinned_teammate_who_is_busy_is_waited_for -->

**A session started for a teammate is hers.** Its handle is `<handle>-<hat>-t<id>` (`maya-review-t9`), it runs on her
model and effort, her own or her level's (what is given to `spawn` still wins), her voice card is the last block of its rules file on both
runtimes, and the session records which teammate ran it. A teammate starts fresh on each step: her `Learnings:` from a
finished step are added, by code, to `team/<handle>/learnings.md` as one dated line, once, and a new session starts with
her working memory (below), at most 1,000 words, never cutting an entry. `bin/hw team list` also shows what each teammate used this month,
from the token counts Herdwright already keeps.
<!-- test: test_hw_team_spawn.py::SpawnForATeammateTests.test_a_session_uses_her_name_model_and_effort_and_records_her; test_hw_team_spawn.py::SpawnForATeammateTests.test_the_voice_card_is_in_the_rules_file_for_both_runtimes; test_hw_team_spawn.py::TeammateMemoryTests.test_a_report_learnings_are_added_to_her_memory_once; test_hw_team_spawn.py::TeammateMemoryTests.test_her_rules_hold_the_newest_memory_within_its_word_limit; test_hw_team.py::TeamCommandTests.test_list_shows_each_teammates_tokens_this_month ; test_hw_team_memory.py::WorkingMemoryTests.test_the_rules_file_of_a_started_step_holds_the_matching_topic -->

**A teammate's memory is short-term, then folded into topics, then forgotten by use.** The lines she keeps wait in
`team/<handle>/learnings.md`. When 5 or more wait, the next step started for her folds them in the background (it never
waits for it): the model gathers them into topic files, `team/<handle>/memory/<topic>.md`, each a title and dated entries,
and the lines leave `learnings.md`. A fold that fails loses nothing: every line stays for the next one, and a line that
arrives while a fold runs is kept. `bin/hw team fold <handle>` runs one by hand and says what it did. A report recorded
again after its line was folded adds nothing, and a fold never makes the folder of a teammate who was removed.
<!-- test: test_hw_team_memory.py::FoldTests.test_waiting_lines_become_topics_and_leave_the_short_term_file; test_hw_team_memory.py::FoldTests.test_a_failed_fold_keeps_every_line_and_counts_nothing; test_hw_team_memory.py::FoldTests.test_a_line_written_during_a_fold_is_kept_whether_the_fold_succeeds_or_fails; test_hw_team_memory.py::FoldTests.test_a_fold_under_way_is_left_alone_and_one_that_died_is_put_back_and_folded; test_hw_team_memory.py::FoldTests.test_a_report_recorded_again_after_its_fold_is_not_remembered_twice; test_hw_team_memory.py::FoldTests.test_a_fold_for_a_removed_teammate_makes_no_folder; test_hw_team_memory.py::FoldTests.test_a_topic_past_the_word_cap_is_condensed_as_in_the_coordinators_memory; test_hw_team_memory.py::FoldTriggerTests.test_a_start_folds_only_when_enough_lines_wait; test_hw_team_memory.py::FoldTriggerTests.test_a_start_never_waits_for_the_fold; test_hw_team_memory.py::FoldTriggerTests.test_team_fold_runs_one_fold_and_refuses_an_unknown_handle; test_hw_team_memory.py::FoldTriggerTests.test_team_fold_with_nothing_waiting_asks_no_model -->

**What a session starts with is built by code, and what no step uses is condensed.** At a step's start her working memory is
her waiting lines (the newest that fit), then the topics that share words with the task's title and description, best
match first, in all at most 1,000 words and only whole entries; no model is called. A topic counts as used when it is built
into a working memory or a fold adds to it. A topic unused for 5 folds is forgotten: condensed once into one dated summary,
its file kept, and it comes back, counted as used, when a task matches its words again. A lost use record
(`profile/.cache/team-memory/<handle>.db`) forgets nothing. Removing a teammate and re-hiring her keeps her lines and topics.
<!-- test: test_hw_team_memory.py::WorkingMemoryTests.test_lines_then_matching_topics_within_the_word_limit_never_cut; test_hw_team_memory.py::WorkingMemoryTests.test_a_topic_built_into_a_session_counts_as_used; test_hw_team_memory.py::ForgettingTests.test_a_topic_in_use_stays; test_hw_team_memory.py::ForgettingTests.test_an_idle_topic_leaves_the_working_memory_is_condensed_once_and_kept; test_hw_team_memory.py::ForgettingTests.test_counting_asks_no_model_and_a_lost_record_forgets_nothing; test_hw_team_memory.py::ForgettingTests.test_a_forgotten_topic_returns_when_a_task_matches_it; test_hw_team_memory.py::RosterMemoryTests.test_remove_and_rehire_keep_waiting_lines_topics_and_their_use; test_hw_team_memory.py::RosterMemoryTests.test_archive_and_rehire_move_a_memory_subfolder_whole -->

While team mode is on, `bin/hw start` adds one line naming the team and how to pin a step.
<!-- test: test_hw_configure.py::TeamModeTests.test_the_digest_has_one_team_line_only_when_team_mode_is_on -->

**The team chat** keeps what the team says about a task, for a task that began in team mode (a task that began without it has
none). Each such task has one task post by the coordinator (its id and name) and every other message of the task is a reply
under it. A message keeps the speaker's name and colour as they were when it was said, with its time to the second, and the
database refuses to change or delete one: a closed task or a removed teammate leaves the thread as it was. `bin/hw chat show
T<n> [--json]` prints a task's thread, oldest first, and `bin/hw chat say T<n> "<text>"` has the coordinator say a line.
<!-- test: test_hw_chat.py::ThreadTests.test_a_reply_is_read_back_with_name_colour_text_and_time_under_the_task_post; test_hw_chat.py::ThreadTests.test_a_thread_holds_only_its_tasks_messages_in_the_order_posted; test_hw_chat.py::TaskPostTests.test_a_first_reply_makes_the_task_post_first_and_only_once; test_hw_chat.py::NeverDeletedTests.test_the_database_refuses_a_delete_or_an_update; test_hw_chat.py::NeverDeletedTests.test_a_closed_task_and_a_removed_teammate_leave_the_thread_as_it_was; test_hw_chat.py::TeamTaskOnlyTests.test_nothing_is_posted_for_a_task_that_is_not_a_team_task; test_hw_chat.py::SayTests.test_the_coordinator_says_a_line_on_a_team_task_and_nothing_on_another -->

When a task is added in team mode the coordinator posts it (its id and name), and says one line, in fixed words, when its
branch is merged, a build is handed over to a fresh one, its plan is approved and an answer of yours is passed on to a
worker (the worker still gets your words exactly as you wrote them; the line only says it was passed on). A line that cannot
be posted never stops the task, the merge, the hand-over, the approval or the relay.
<!-- test: test_hw_chat.py::TaskPostTests.test_adding_a_team_task_posts_its_id_and_title_as_the_coordinators_message; test_hw_chat.py::TaskPostTests.test_a_failed_post_never_stops_the_task_being_added; test_hw_chat.py::TaskPostTests.test_a_task_added_with_team_mode_off_has_no_post; test_hw_gates.py::ChatLineTests.test_a_merge_posts_zeds_line; test_hw_conductor.py::ChatLineTests.test_a_hand_over_posts_zeds_line; test_hw_assign.py::FourStepTests.test_a_plan_approval_posts_zeds_line_and_a_failed_post_never_stops_it; test_hw_coordinator.py::RelayTests.test_a_relay_closes_the_loop_in_the_thread_and_sends_the_users_words_verbatim; test_hw_chat.py::SystemLineTests.test_a_failed_post_never_stops_the_event -->

A teammate's rules tell her to say one short line in her own voice with `hw-employee say "<line>"` when she starts, finishes,
is blocked and finds a problem (a line is one line of at most 200 characters), to say she is waiting for the assistant, by name,
never for you, and that her voice is for the chat and summaries only, never for code, plans or findings; they hold her task's
thread, the newest within 1,000 words, and `hw-employee chat` prints it again. A session with no teammate cannot speak. Her
report to the coordinator is not posted.
<!-- test: test_hw_employee.py::SayTests.test_a_teammate_posts_one_short_line_and_a_bad_line_is_refused; test_hw_employee.py::SayTests.test_a_session_with_no_teammate_cannot_post; test_hw_employee.py::SayTests.test_chat_prints_only_the_sessions_own_thread; test_hw_team_spawn.py::TeammateChatRulesTests.test_the_rules_name_the_four_moments_and_say_waiting_for_zed; test_hw_team_spawn.py::TeammateChatRulesTests.test_a_worker_without_a_team_gets_no_chat_rules; test_hw_team_spawn.py::TeammateChatRulesTests.test_a_session_holds_only_its_own_tasks_thread -->

A message is silent: it adds no question, alert or event, and changes no count on the board. The board server shows the chat
read only: `/chat.json` lists each task's post with its reply count and the time of its last reply, and `/chat/T<n>.json`
lists one task's post and replies. `/board.json` says `team_mode`, true while team mode is on.
<!-- test: test_hw_chat.py::SilentTests.test_a_message_changes_no_count_alert_or_event; test_hw_chat.py::ChannelTests.test_the_channel_lists_a_post_per_task_with_its_reply_count_and_last_reply; test_hw_board.py::ChatEndpointTests.test_the_channel_and_a_thread_are_served_read_only; test_hw_board.py::BoardTeamModeTests.test_the_board_says_whether_team_mode_is_on -->

Not established: whether herdr refuses two agents with the same name (a teammate's handle never repeats while a session
of that name is open), and whether a voice card changes how a session works; this only carries it.
<!-- note: not established, said so; the effect of a voice card is for the user to judge on real tasks -->

## Tokens

Every figure is in tokens, the four kinds kept apart because they cost differently:
`in · out · cache-write · cache-read`, then their total. They come from `bin/hw-history`, the one reader of the
runtimes' transcripts, which reads a transcript again only when it changed. No figure costs a model call.
<!-- test: test_hw_tokens.py::TokenTests.test_status_reads_each_transcript_at_most_once; test_hw_tokens.py::TokenTests.test_full_status_session_line_shows_its_tokens -->

- `bin/hw status` shows each open task's tokens so far, and says how many of its sessions could not be counted (no
  runtime session id, or no transcript left). `bin/hw task show` adds each session's tokens and a "tokens by step"
  block (plan, build, qa, review, analyst). A worker's DONE reaches the coordinator with the task's tokens so far and
  that session's own.
  <!-- test: test_hw_tokens.py::TokenTests.test_digest_line_shows_the_tasks_tokens_kept_apart; test_hw_tokens.py::TokenTests.test_digest_line_names_sessions_not_counted; test_hw_tokens.py::TokenTests.test_task_show_lists_tokens_per_session_and_per_step; test_hw_tokens.py::TokenTests.test_subagent_tokens_count_into_their_session; test_hw_tokens.py::TokenTests.test_done_text_carries_the_task_and_session_tokens -->
- A session is counted from its own transcript: the one whose first prompt names it ("for session S<id> / task T<n>", the
  first words of its brief). herdr reports the last Claude Code session started in a worker's pane, and a test or tool the
  worker runs can start one, so the id the watcher records for a worker is accepted only once that session's transcript
  names the worker; the index also looks for the named transcript in the folders of the session's worktree and scratch
  folder when its recorded id is another session's. An adopted session takes herdr's id as it is.
  <!-- test: test_hw_history.py::IndexTests.test_a_session_is_counted_from_the_transcript_that_names_it; test_hw_history.py::IndexTests.test_a_transcript_naming_another_session_is_not_counted; test_hw_history.py::IndexTests.test_a_gone_recorded_transcript_is_replaced_by_the_named_one; test_hw_history.py::IndexTests.test_sessions_in_one_worktree_each_get_their_own_transcript; test_hw_history.py::IndexTests.test_a_nested_session_in_the_worktrees_own_folder_is_replaced_by_the_named_transcript; test_hw_history.py::IndexTests.test_a_repaired_session_is_reused_when_nothing_changed; test_hw_tokens.py::SessionIdTests.test_a_nested_sessions_id_does_not_replace_the_recorded_one; test_hw_tokens.py::SessionIdTests.test_only_a_transcript_naming_the_session_is_recorded; test_hw_tokens.py::SessionIdTests.test_an_id_is_recorded_once_its_transcript_names_the_session; test_hw_tokens.py::SessionIdTests.test_an_external_sessions_reported_id_is_recorded_as_today; test_hw_assign.py::SpawnTests.test_the_first_prompt_names_the_session_in_the_words_the_history_reader_matches -->
- **Expected tokens**: when a task's first session starts, Herdwright tells you the range past tasks of its size took
  (the middle half of the done tasks whose every session was counted, from at least 5 of them), or says plainly there
  is no history yet or the task has no size. `bin/hw ready T<id>` shows the task's total and that range together.
  <!-- test: test_hw_expected_tokens.py::ExpectedTokensTests.test_first_spawn_shows_the_range_of_past_tasks_of_its_size; test_hw_expected_tokens.py::ExpectedTokensTests.test_too_few_past_tasks_says_no_history_yet; test_hw_expected_tokens.py::ExpectedTokensTests.test_only_done_fully_counted_tasks_make_the_range; test_hw_expected_tokens.py::ExpectedTokensTests.test_a_task_without_a_size_gets_no_range; test_hw_expected_tokens.py::ExpectedTokensTests.test_a_later_session_prints_no_range; test_hw_ready.py::ReadyMessageTests.test_the_message_shows_the_tasks_token_total; test_hw_ready.py::ReadyMessageTests.test_a_token_total_names_sessions_not_counted; test_hw_ready.py::ReadyMessageTests.test_the_token_total_is_fresh -->
- **The coordinator's own use** is reported apart, on a `Coordinator:` line in `status` (today, and since records
  began), and is in no task's figure: one coordinator session serves every task at once. Each session that takes the
  lock is recorded for this, so the count starts from the first start after this feature.
  <!-- test: test_hw_tokens.py::TokenTests.test_status_shows_the_coordinators_use_apart; test_hw_tokens.py::TokenTests.test_acquiring_the_lock_records_the_coordinator_session_once; test_hw_tokens.py::TokenTests.test_worker_sessions_are_not_coordinator_use -->
- **Where a task's tokens went**: `bin/hw-history insights --task T<id>` reads that task's transcripts and lists, largest
  first, its cache reads against new input and its starts (each session's first call) in tokens, then its long command
  output and its re-reads of one file in characters, each with the fix that would have saved most. The tokens of a
  single result are not recorded, so they are named "not measured", never estimated; no file path or text is printed.
  <!-- test: test_hw_insights.py::TokenRowTests.test_starts_sum_each_sessions_first_call; test_hw_insights.py::TokenRowTests.test_cache_reads_against_new_input; test_hw_insights.py::TokenRowTests.test_rows_are_largest_first_within_their_unit; test_hw_insights.py::CharacterRowTests.test_long_output_is_counted_in_characters; test_hw_insights.py::CharacterRowTests.test_rereads_count_read_and_shell_reads_of_one_path; test_hw_insights.py::NotMeasuredTests.test_unmeasured_figures_are_named_not_guessed; test_hw_insights.py::FixTests.test_each_fix_names_its_figure; test_hw_insights.py::FixTests.test_no_content_path_or_secret_in_the_output -->
- **A token cap per task** is optional and off until you set one: `bin/hw task set T<id> token_cap=20M` (`<n>`,
  `<n>k`, `<n>M`, `<n>G`; `off` removes it). It counts all four kinds together. When a task reaches it, the watcher
  asks you once, tells the task's working sessions to stop at the end of their current step, and starts or prompts
  nothing more for it. Lift it for that task (`token_cap=off`, or a higher cap) or for every task
  (`bin/hw configure --token-cap off`; `on` holds each task's cap again), then answer the question: its sessions go on.
  A cap that holds again later is reached again: you are asked again and its working sessions told to stop again.
  <!-- test: test_hw_tokens.py::TokenTests.test_a_cap_that_holds_again_after_lifting_for_every_task_asks_again; test_hw_tokens.py::TokenTests.test_the_same_cap_set_again_after_lifting_asks_again; test_hw_tokens.py::TokenTests.test_a_cap_lifted_and_set_again_between_two_looks_asks_again; test_hw_tokens.py::TokenTests.test_a_token_cap_can_be_set_and_is_shown; test_hw_tokens.py::TokenTests.test_a_bad_token_cap_is_refused; test_hw_tokens.py::TokenTests.test_no_cap_raises_no_event; test_hw_tokens.py::TokenTests.test_reaching_the_cap_stops_the_workers_and_asks_once; test_hw_tokens.py::TokenTests.test_a_task_stopped_at_its_cap_starts_and_prompts_nothing; test_hw_tokens.py::TokenTests.test_lifting_one_tasks_cap_resumes_it; test_hw_tokens.py::TokenTests.test_lifting_the_cap_for_every_task -->
- **A build that runs out of context hands over by itself.** When a working build's context (the size of the last
  call of its own transcript, sub-agents apart; Claude Code and OpenCode) reaches the hand-over level, the watcher tells
  it once to write its note at `profile/briefs/T<id>-handover-S<n>.md`, run `hw-employee handover` (it appends the
  files left uncommitted and records a `handover` event) and end its turn with HW:WAITING. Once its turn has ended the
  watcher closes it keeping the worktree, uncommitted files included, and starts a fresh build there with the same
  arguments, whose first prompt says to read the note first. A build past the level by 50k more that has not handed
  over wakes the coordinator once, and so does a fresh build that does not start (its reason; one with no slot waits
  in the queue). The level is `"handover_tokens"` in `config/settings.json`: 300000 when absent, `"off"` for none.
  Plan, review, QA and analyst sessions are not asked.
  <!-- test: test_hw_handover.py::AskTests.test_a_build_past_the_level_is_asked_once; test_hw_handover.py::AskTests.test_below_the_level_nothing_is_asked; test_hw_handover.py::AskTests.test_a_build_is_asked_only_once; test_hw_handover.py::AskTests.test_other_hats_are_not_asked; test_hw_handover.py::AskTests.test_the_level_off_asks_nothing; test_hw_handover.py::AskTests.test_the_index_is_refreshed_while_a_build_runs; test_hw_handover.py::AskTests.test_an_ignored_ask_wakes_the_coordinator_once; test_hw_handover.py::PromptTests.test_the_fresh_build_is_told_to_read_the_note; test_hw_history.py::ContextTests.test_context_is_the_last_call_of_the_own_transcript; test_hw_history.py::ContextTests.test_opencode_context_is_its_last_assistant_row; test_hw_employee.py::HandoverTests.test_a_handover_records_the_note_and_the_uncommitted_files; test_hw_employee.py::HandoverTests.test_a_handover_without_a_note_is_refused; test_hw_employee.py::HandoverTests.test_only_a_build_hands_over; test_hw_conductor.py::HandoverTests.test_a_handed_over_build_is_closed_and_a_fresh_one_spawned; test_hw_conductor.py::HandoverTests.test_a_build_still_working_is_left_alone; test_hw_conductor.py::HandoverTests.test_a_refused_fresh_spawn_wakes_once; test_hw_conductor.py::HandoverTests.test_a_fresh_spawn_with_no_slot_is_queued; test_hw_conductor.py::HandoverTests.test_uncommitted_files_survive_the_handover -->

## What the guards are, and what they are not

A guard is a check before each tool call and each plain shell command. It stops a session doing by mistake what its
role does not allow: a worker what its hat denies, the coordinator a change in a project repository.
<!-- test: test_hw_deny.py::HookScriptTests.test_exit_2_with_the_reason_on_stderr_for_a_denied_call; test_hw_pretool.py::PretoolTests.test_only_the_lock_holder_is_constrained -->

The coordinator's guard, and the guard of a hat that does not edit (review, QA), read a command line by a small grammar
and refuse everything outside it; they do not try to understand the shell. What they read: plain words; text in single
or double quotes; `$NAME` and `${NAME}`, but never in a program's name, in a path that is written or in a git argument;
commands joined by `|`, `&&`, `||`, `;` or a new line; the redirects `>`, `>>`, `<`, `2>` and `2>>` to a path written
out, and `2>&1`, `>&2`; `cd <path written out>` as a command of its own; a backslash before a character, or at the end
of a line to continue it.
<!-- test: test_hwshell.py::GrammarTests.test_what_the_grammar_reads; test_hwshell.py::GrammarTests.test_an_operator_is_never_a_quoted_word_and_a_redirect_leaves_its_file; test_hwshell.py::GrammarTests.test_a_word_knows_what_the_shell_would_expand; test_hw_pretool.py::PretoolTests.test_the_commands_the_coordinators_own_documents_name_keep_to_the_grammar; test_hw_pretool.py::PretoolTests.test_a_backslash_newline_joins_two_lines_as_the_shell_does; test_hw_deny.py::DecideTests.test_a_backslash_newline_joins_two_lines_as_the_shell_does -->

Everything else is refused, whatever it would do: a here-document or here-string, `$( )` and backquotes, `<( )`,
subshells and groups, `(( ))` and `$(( ))`, any other `${...}`, `&`, a comment, a brace expansion, a pattern (`*`, `?`)
in a path that is written or in a git argument, `if`, `for`, `while`, `case` and functions, `eval`, `source`, `trap`,
`alias`, `set`, `pushd`, `chroot`, `apply`, `compgen` and the like, a declaring builtin given a function option
(`typeset -f`), a word where a program's name stands that does not begin as one (zsh's `-`; `cd +1`), a shell given
`-c` or fed its input, any `cd` but the plain one, an option of a wrapper (`env`, `sudo`, `xargs`, `timeout`, ...) the
guard does not know, a `sed` script that may write a file or run a program (`w`, GNU's `e`, `-f`), `find -execdir`,
`mapfile -C`, and any character it does not know outside quotes. The refusal names what was met and how to write it
instead: a message of several lines goes in quotes, a longer procedure in a script file. Some harmless command lines
are refused with the rest, among them lines written by habit: `cd <dir>; git status` (write `cd <dir> && git status`),
`sed -n '/[Vv]erdict/p' <file>` (use `grep`), `git clone --depth 1` (write `--depth=1`), `find ... -execdir ls`, `sed
-l`, a value attached to a short git option that from a `/` on reads as a place the user can write outside the
session's folders (`git commit -m"see/Users/<name>/notes"`: write `-m "see/..."`), and any short option of `git clone`
or `git rebase` with an attached value that holds a `u` or an `x` (`git clone -bbugfix`: write `-b bugfix`). A hat that
edits (build) is not held to the grammar: its command lines are read as far as they can be.
<!-- test: test_hwshell.py::GrammarTests.test_every_construct_outside_the_grammar_is_refused_and_named; test_hwshell.py::GrammarTests.test_no_line_built_from_a_refused_construct_is_read; test_hwshell.py::GrammarTests.test_a_wrapper_takes_only_the_options_the_guard_knows; test_hw_pretool.py::PretoolTests.test_what_the_guard_cannot_read_with_certainty_is_refused; test_hw_pretool.py::PretoolTests.test_no_line_built_from_a_refused_construct_is_allowed; test_hw_pretool.py::PretoolTests.test_a_here_document_is_refused_and_its_text_goes_in_quotes; test_hw_pretool.py::PretoolTests.test_cd; test_hw_pretool.py::PretoolTests.test_on_a_real_shell_every_refused_route_reaches_the_project_repo; test_hw_deny.py::DecideTests.test_a_read_only_hat_is_refused_what_cannot_be_read_with_certainty; test_hw_deny.py::DecideTests.test_a_cd_is_followed_only_as_cd_and_and_at_the_head_of_the_line_into_a_folder_that_is_there; test_hwshell.py::GrammarTests.test_a_sed_script_that_may_write_a_file_or_run_a_program_is_refused_and_the_plain_forms_pass; test_hw_deny.py::DecideTests.test_no_line_built_from_a_refused_construct_passes_a_read_only_hat; test_hw_deny.py::DecideTests.test_a_hat_that_edits_is_not_held_to_the_grammar -->

A `cd` may fail, and the next command then runs where the shell stood before. So the guards follow a `cd` in one form
only: `cd <path> && ...` at the head of the line (nothing before it but another such `cd`), the path beginning with a
letter, a digit, `_`, `/`, `.` or `~/`, holding no `..`, and being a directory that can be entered when the line is
checked, asked of the path as it is written. It is followed up to the first `;`, `||` or new line. After any other
`cd` the directory is unknown to the end of the line: every relative path given to a file-writing program or a
redirect, and every git command, is refused. The guards resolve every other path before the line runs: a path that
passes through one an earlier command of the same line moves, copies or links cannot be checked and is refused, a
link's relative target is read from the folder that holds the link, on a disk that does not tell `WT` from `wt`
neither do the guards, and a hat's guard knows macOS's second name of the data volume (`/System/Volumes/Data/...`).
Run such a command as a command line of its own.
<!-- test: test_hwshell.py::GrammarTests.test_a_cd_is_followed_only_before_and_and_into_a_folder_that_is_there_as_the_shell_walks_it; test_hwshell.py::GrammarTests.test_the_line_s_shell_is_followed_from_its_head_to_the_first_command_that_runs_either_way; test_hwshell.py::GrammarTests.test_a_path_walks_through_what_the_line_changed_as_the_shell_walks_it; test_hwshell.py::GrammarTests.test_the_paths_that_may_lead_elsewhere_after_a_command; test_hwshell.py::GrammarTests.test_a_link_writes_itself_and_what_it_points_to_read_from_the_folder_that_holds_it; test_hwshell.py::GrammarTests.test_paths_are_compared_without_regard_to_case_where_the_disk_does_not_tell_the_cases_apart; test_hw_pretool.py::PretoolTests.test_a_cd_is_followed_only_as_cd_and_and_at_the_head_of_the_line_into_a_folder_that_is_there; test_hw_pretool.py::PretoolTests.test_a_cd_before_a_write_is_followed; test_hw_pretool.py::PretoolTests.test_a_path_through_one_the_line_itself_changes_cannot_be_checked; test_hw_pretool.py::PretoolTests.test_find_execdir_is_refused_and_a_path_in_another_case_is_the_same_path_where_the_disk_does_not_tell_them_apart; test_hw_deny.py::DecideTests.test_a_cd_is_followed_only_as_cd_and_and_at_the_head_of_the_line_into_a_folder_that_is_there; test_hw_deny.py::DecideTests.test_a_path_through_one_the_line_itself_changes_cannot_be_checked; test_hw_deny.py::DecideTests.test_a_path_in_another_case_is_the_same_path_where_the_disk_does_not_tell_the_cases_apart; test_hw_deny.py::DecideTests.test_the_worktree_by_the_data_volume_s_second_name_is_the_worktree; test_hwshell.py::GrammarTests.test_the_data_volume_s_second_name_is_the_same_folder -->

A write the grammar reads is checked wherever its path points: absolute, relative to the call's working directory, or
after a `cd` the guard follows; behind a wrapper the guard lists (`env`, `sudo`, `xargs`, `timeout`, `nice`, `lockf`,
`taskpolicy` and the like: only the wrappers listed in `bin/lib/hwshell.py` are looked through); as a redirect, a
file-writing program (of `cp`, only its target, unless it links with `-l` or `-s`, or `--link` or `--symbolic-link` by
a beginning of two letters or more), `dd of=` or a deleting `find`; and, for the coordinator, on a folder that holds a
project repository. The guards do not read sed's language: a `sed` script that holds a `w` or an `e` (sed's commands to
write a file and to run a program) is refused, unless it is one of the plain forms read in full (`s/a/b/`, `/regex/p`,
`2,5d`, without `[`). What the guards allow of these forms, run on a real shell, leaves the repository as it was.
<!-- test: test_hwshell.py::GrammarTests.test_the_wrappers_added_in_round_7_take_their_exact_options_and_a_lock_file_is_a_file_they_write; test_hwshell.py::GrammarTests.test_a_sed_script_that_may_write_a_file_or_run_a_program_is_refused_and_the_plain_forms_pass; test_hwshell.py::GrammarTests.test_of_a_copy_only_the_target_is_written; test_hwshell.py::GrammarTests.test_a_copy_that_links_writes_its_sources_too; test_hw_pretool.py::PretoolTests.test_a_program_behind_a_wrapper_the_guard_lists_is_read_and_a_sed_script_that_may_write_is_refused; test_hw_deny.py::DecideTests.test_of_a_copy_only_the_target_is_a_write_and_find_execdir_is_refused; test_hw_pretool.py::PretoolTests.test_on_a_real_shell_what_the_guard_allows_of_the_grammar_leaves_the_project_repo_as_it_was; test_hw_deny.py::DecideTests.test_on_a_real_shell_what_a_read_only_hat_is_allowed_of_the_grammar_leaves_its_worktree_as_it_was; test_hw_deny.py::DecideTests.test_cd_in_the_command_line_moves_where_relative_targets_resolve; test_hw_deny.py::DecideTests.test_an_opener_or_a_wrapper_before_a_write_does_not_hide_it; test_hw_deny.py::DecideTests.test_every_redirect_and_pipe_operator_is_read; test_hw_deny.py::DecideTests.test_writes_that_are_not_a_file_writers_first_word; test_hw_pretool.py::PretoolTests.test_a_cd_before_a_write_is_followed; test_hw_pretool.py::PretoolTests.test_every_redirect_and_pipe_operator_is_read; test_hw_pretool.py::PretoolTests.test_an_opener_or_a_wrapper_before_a_write_does_not_hide_it; test_hw_pretool.py::PretoolTests.test_a_project_repo_under_a_temp_dir_is_still_a_project_repo -->

For a hat that does not edit, git only reads, wherever it runs: a read from the coordinator's allow list, each word
written out, and a command line that runs git sets no `GIT_*` variable. There is one opening, the session's scratch
folder, which the guard takes to be any folder under the temp directory that is outside the worktree, its repository
and the checkout that holds the profile, and, in a project without worktrees, the folder `spawn` made for the session
in the project folder (`T<id>-<agent>`, handed to its guard as `HW_SCRATCH`; there the session also writes files, and
nowhere else in the project folder): `git clone <from> <to>` and `git init` that make the new repository there,
and any git command in a repository there, as long as the folder after `-C` and every path it names lie in the scratch
folder too (a path behind a group of short options, `-qo<path>`, included), it names no program for git to run (an
option that does is known by any beginning git takes, `--exe` for `--exec`, and with its value attached, `-x<cmd>`),
and it is no `push`, no `fetch` or `pull` with a refspec, no `config` of another file than the clone's own
(`--global`, `--system`, `--file`) and no `apply --unsafe-paths`. The folder git runs in has to be there when the line
is checked, or be made by a `git clone` or `git init` earlier on the line. A line that sets `HOME` names no path by `~`.
<!-- test: test_hw_deny.py::DecideTests.test_git_only_reads_outside_the_scratch_folder_and_a_scratch_clone_keeps_to_it; test_hw_deny.py::DecideTests.test_the_scratch_folder_lies_under_the_temp_directory; test_hw_deny.py::DecideTests.test_a_hat_of_a_project_without_worktrees_works_in_the_scratch_folder_spawn_handed_it; test_hw_assign.py::SpawnTests.test_a_session_of_a_project_without_worktrees_is_handed_its_scratch_folder; test_hw_deny.py::DecideTests.test_another_worktree_of_the_same_repo_is_not_a_scratch_clone; test_hw_deny.py::DecideTests.test_on_a_real_shell_what_a_read_only_hat_is_allowed_of_the_grammar_leaves_its_worktree_as_it_was; test_hwshell.py::GrammarTests.test_a_guarded_name_is_found_by_the_set_of_names_asked_for; test_hw_deny.py::DecideTests.test_git_in_a_scratch_clone_stays_in_it_by_its_options_too; test_hw_deny.py::DecideTests.test_a_line_that_sets_home_names_no_path_by_a_tilde; test_hwshell.py::GrammarTests.test_a_path_git_is_given_is_found_behind_a_group_of_short_options; test_hwshell.py::GrammarTests.test_an_option_that_names_a_program_for_git_is_known_by_any_beginning_git_takes -->

**The guards are not a sandbox.** They stop ordinary commands and refuse what they cannot read; they are not proof
against a session that deliberately works around them, for example by writing a program and running it. Not followed: a
write made by a program the guard does not know as a file writer (`python3 -c …`, `gzip`, `tar`, `uniq`, `awk`, `sort
-o`, a script file), also behind a wrapper the guard does not list, a program git runs from its configuration (an
alias, a pager, an editor, a hook), and on OpenCode the server's terminal route (`/api/pty`, with the server password
any process of the same user can read from the process list) or a server the worker starts itself. What the coordinator
is refused besides: a command line that names a variable git or a program would follow where the shell could set it
(`GIT_*`, `PAGER`, `EDITOR`, `PATH`, `HOME` and the like), a git option or subcommand that names a program for git to
run (`-c`, `--upload-pack`, `filter-branch`), and `git config` of any key but `user.name` and `user.email`. Known
limits of the rules above: a `cd` on a relative path follows `CDPATH` when the session's environment already sets it;
git in a scratch clone runs what that clone's own configuration and hooks name; `mapfile -C` is refused on reading
bash's manual, not on a run (macOS ships bash 3.2, which has no `mapfile`); a folder is known by its path, in either
case and by the data volume's second name, not by any other second name a disk may give it (another mount); a folder
that is already there and that a line itself turns into a door to another repository (a `.git` file it writes there) is
not seen, since the guard asks git about the folder before the line runs; GNU `cp` also takes `--l` for `--link`, a
beginning of one letter, which the guards do not know; a scratch folder that `close` kept stays recorded as that
session's, so a folder made under its name after somebody removed the kept one by hand still counts as its scratch; the
files a review, QA or plan session may write in the profile are named by pattern (`briefs/*-plan.md`,
`briefs/*-findings.md`), so it can write another task's plan or findings file, not only its own.
<!-- note: the stated limit of the guards -->
<!-- test: test_hw_deny.py::DecideTests.test_targets_the_shell_would_expand_cannot_be_checked; test_hw_pretool.py::PretoolTests.test_no_command_line_sets_a_variable_git_or_a_program_would_follow; test_hw_pretool.py::PretoolTests.test_only_git_reads_run_in_a_project_repo; test_hw_pretool.py::PretoolTests.test_a_refused_read_is_told_what_to_write_instead -->

Review and QA by sessions that did not write the code, and the git hooks, do not depend on these checks.
<!-- test: test_hooks.py::ReferenceTransaction.test_unreviewed_work_is_not_merged; test_hw_gates.py::MergeGateTests.test_a_review_that_changed_the_code_is_not_independent -->

## On Claude Code

- **The watcher is armed by hooks, not by the model.** A hook at the end of each of the coordinator's turns runs the
  watcher inside the hook while sessions are tracked, which costs no model turn, and wakes the coordinator only for
  an event that needs it; the same hook retires the events the turn that ended had in front of it, so the coordinator
  acknowledges none by hand. The coordinator may not start a watcher itself: only when a second hook refuses the end
  of a turn that would leave tracked sessions without one does it start one, once, in the background
  (`bin/hw watch --once`).
  <!-- test: test_hw.py::HwTests.test_arm_hook_wakes_only_on_events_and_only_when_it_may; test_hw.py::HwTests.test_stop_guard_blocks_a_blind_turn_end_once; test_hw.py::HwTests.test_an_event_is_retired_when_the_turn_it_was_shown_to_ends; test_hw_pretool.py::PretoolTests.test_the_coordinator_does_not_arm_the_watcher_the_stop_hook_arms; test_hw_pretool.py::PretoolTests.test_the_coordinator_arms_the_watcher_when_the_stop_guard_asks -->
- **A database the hooks cannot read stops the turn once.** The second hook then refuses the end of the turn with the
  database's plain line (once per stop, so it never loops), so the coordinator tells you; the end-of-turn hook reports
  it without waking the coordinator.
  <!-- test: test_hw.py::HwTests.test_stop_guard_blocks_with_the_reason_when_the_database_fails; test_hw.py::HwTests.test_arm_reports_a_database_failure_without_waking -->
- **Workers run in Claude Code's auto permission mode** (`claude --permission-mode auto`): nobody watches a worker's
  pane, so it is not stopped to have each tool call approved by you. What holds it is its hat's guard, which refuses
  what the hat may not do, and its questions to you. The coordinator runs in the mode your own `claude` starts in.
  <!-- test: test_hw_assign.py::SpawnTests.test_a_claude_worker_is_started_in_auto_permission_mode; test_hw_assign.py::SpawnTests.test_build_records_the_session_and_writes_its_files -->
- **A worker starts with less than your own `claude` does**, because every call it makes re-reads what it started
  with. Its rules are in its instructions once; its first prompt does not have it read them again. It starts without
  seven built-in tools: `AskUserQuestion` (its rules send questions through the coordinator), `Workflow`,
  `ScheduleWakeup`, `ReportFindings`, `ListAgents`, `ShareOnboardingGuide`, and `Skill`, which takes the skill list
  with it. So a worker is no longer offered the skills of a plugin or of Claude Code itself; it loads the skills of
  its hat with `hw-employee skill show <name>`, and its first prompt names the skills in the repository's own skill folders
  (`.claude/skills`, `.opencode/skills`, `.agents/skills`) with the folder each is in. A worker fans out with
  sub-agents. To give workers one of the seven back, take its name out of `CLAUDE_TOOLS_OFF` in `bin/hw` (`Skill`
  only together with `Workflow`: alone it makes the start larger). Measured on 2026-12-16 in a Herdwright worktree
  with Claude Code 2.1.348, a worker's first call was about 30,700 tokens for a plan session, 32,900 build, 28,100
  review, 31,400 qa and 25,300 analyst, each about 25,800 to 28,600 less than before; your figures depend on your
  repository's instructions and your connectors.
  <!-- test: test_hw_assign.py::SpawnTests.test_the_first_prompt_of_a_claude_worker_does_not_name_the_rules_file; test_hw_assign.py::RenderedPolicyTests.test_a_tool_the_rules_forbid_is_not_offered; test_hw_assign.py::RenderedPolicyTests.test_the_five_unused_built_in_tools_are_not_offered; test_hw_assign.py::RenderedPolicyTests.test_the_skill_list_is_off_for_every_hat; test_hw_assign.py::SpawnTests.test_a_worker_is_told_the_repos_own_skills_by_name; test_hw_worker_skills.py::ListedAndShownTests.test_skill_list_and_show_print_each_one; test_hw_worker_rules.py::ReachTests.test_fanning_out_names_sub_agents_only -->
- **A connector is on only for the hats you name.** `worker.connectors` in your profile's `config/settings.json` maps
  a connector, by the name `/mcp` lists it under, to the hats that keep it: `"claude.ai Figma": ["plan", "build",
  "qa"]` leaves it out of a review's start, and `[]` out of every worker's. A connector you do not name stays on for
  every hat, and without the setting nothing is turned off. To turn one back on for a hat, add the hat to its list.
  One name is not a connector: `Claude in Chrome` turns the browser extension's instructions off the same way. It is
  the only name of this kind Herdwright itself knows, because it is Claude Code's own launch switch (`--no-chrome`);
  every other name comes from your profile. If you turn
  `claude-artifacts` off, also put `Artifact`, `ArtifactComments` and `ArtifactData` in `worker.deny_tools`: Claude
  Code offers those in its place, and they are larger.
  <!-- test: test_hw_assign.py::RenderedPolicyTests.test_a_connector_is_on_only_for_the_hats_the_profile_names; test_hw_assign.py::RenderedPolicyTests.test_a_profile_that_names_no_connector_turns_none_off -->
  <!-- note: the Artifact replacement and the sizes were measured on Claude Code 2.1.348, not tested -->
- **What the coordinator hands to you to run.** Its guard lets it write in Herdwright's folder, your profile and the
  temp directory only, and run nothing but git reads in your project repositories; changing a project is a worker's
  job. Two things follow that it cannot do and gives you as a command to type yourself (with `!` in its prompt):
  making a folder somewhere else, for example a worktree root that is not there yet (the first worker's start makes
  it), and deleting a task's branch after its merge (`git branch -d`). A merged branch stays until you delete it.
  <!-- test: test_hw_pretool.py::PretoolTests.test_file_writers; test_hw_pretool.py::PretoolTests.test_only_git_reads_run_in_a_project_repo -->
  <!-- note: that it hands these two to the user, and that a merged branch stays, was observed in the install test -->

## On OpenCode

- **Use a paid or subscription model.** During testing the free OpenCode models hit an account-wide usage limit (HTTP
  429) and every session stopped. A turn the provider refuses is reported with its error, but nothing runs until the
  limit lifts.
  <!-- note: observed during testing on 2026-11-11 -->
  <!-- test: test_hw_assign.py::OpenCodeTests.test_a_turn_the_provider_refused_is_reported_with_its_error -->
- **The mechanisms are tested; the model's obedience is not guaranteed.** Spawning, guards, the lock, the watcher and
  relaying are code and are tested. Whether a model follows the manual is up to the model: in one trial a free model
  followed a strict five-step order in 2 of 3 runs.
  <!-- note: observed during testing; a statement of what is not promised -->
- The coordinator is started with `bin/hw coordinator`, not plain `opencode`. It writes the session's config (model
  and variant, permission rules, the profile's files as instructions, the guard plugin), starts a server for it, asks
  the model for one call the guard always denies, and opens the TUI only when that call was stopped. `bin/hw start`
  refuses an OpenCode session that was not opened this way.
  <!-- test: test_hw_coordinator.py::KitTests.test_the_config_dir_holds_model_variant_permissions_instructions_and_the_guard; test_hw_coordinator.py::CommandTests.test_the_tui_opens_on_the_proven_session_and_the_server_and_record_end_with_it; test_hw_coordinator.py::CommandTests.test_a_session_whose_guard_is_not_live_is_never_opened; test_hw_coordinator.py::StartTests.test_start_refuses_an_opencode_session_the_coordinator_command_did_not_open -->
- Session start is not a mechanism on OpenCode as it is on Claude Code. `bin/hw coordinator` loads your profile, your
  lessons into the session as instructions, but `bin/hw start` (the first run for a new user; the lock
  and the digest) is run by the model on its first turn, because the manual tells it to. If the first answer shows no
  sign of it, say "run bin/hw start".
  <!-- note: the difference between the runtimes at session start; that the files are instructions: test_hw_coordinator.py KitTests.test_the_config_dir_holds_model_variant_permissions_instructions_and_the_guard -->
- A worker gets its own server, whose config holds Herdwright's rules and the hat's deny plugin. Before the brief the
  worker is asked for one call that every hat denies; a worker whose guard does not stop it gets no brief and its
  session is marked `failed`.
  <!-- test: test_hw_assign.py::OpenCodeTests.test_runtime_opencode_starts_a_private_server_a_session_with_model_and_variant_and_the_tui; test_hw_assign.py::OpenCodeTests.test_the_canary_is_denied_before_the_tui_starts_and_the_brief_goes_through_the_server; test_hw_assign.py::OpenCodeTests.test_a_worker_whose_guard_is_not_live_gets_no_brief_and_is_marked_failed -->
- The server password is kept out of the worker's shell, and the server's two shell routes run the same check as a
  tool call. The coordinator's own session has the tool-call check only, because its server's shell is your own (`!`
  in the TUI).
  <!-- test: test_hw_deny.py::OpenCodePluginTests.test_a_shell_the_server_starts_for_any_caller_is_checked_and_never_holds_the_password -->
- OpenCode has no hook that runs when a turn ends, so the watcher is one long-lived process, started by `start` and,
  if it died, started again by `start` and by `spawn`. For each event that needs the coordinator it prompts the
  coordinator's session through its server and keeps the id of the admitted message as a receipt; when that call fails
  it types the prompt into the coordinator's herdr pane. The coordinator retires each event it handled with
  `bin/hw ack E<id>`; an event left un-acked is sent again, three times at most. The
  watcher ends when the coordinator loses the profile lock or its server stops.
  <!-- test: test_e2e_wake.py::Wake.test_an_idle_coordinator_is_woken_through_its_server_and_the_receipt_is_kept; test_e2e_wake.py::Wake.test_when_the_server_refuses_the_wake_is_typed_into_the_pane; test_e2e_wake.py::Wake.test_an_event_left_unacked_wakes_again_three_times_at_most; test_e2e_wake.py::Wake.test_one_watcher_per_profile; test_e2e_wake.py::Wake.test_the_watcher_stops_when_its_coordinator_loses_the_lock; test_e2e_wake.py::Wake.test_the_watcher_ends_with_the_coordinators_server; test_e2e_wake.py::Hold.test_a_watcher_that_died_is_started_again_by_start_and_spawn -->
- Not covered: a watcher that is killed while the coordinator is idle stays down until the next `start` or `spawn`; a
  wake that arrives while a turn is running is admitted to the session's inbox, and how OpenCode then orders it was
  not tested. An OpenCode worker has no turn-end guard: the watcher reports a worker that says done with an
  incomplete plan.
  <!-- note: what is not covered -->
  <!-- test: test_hw_assign.py::WatcherAndStartTests.test_a_done_with_an_incomplete_plan_is_reported_and_a_raise_pr_step_is_not -->
- An OpenCode worker reads the repository's `AGENTS.md` files and skills (`.opencode/skills`, `.claude/skills`); it
  does not read `CLAUDE.md`. This, and everything above against the installed `opencode`, is checked by
  `tests/smoke_opencode.py`, which is not part of the default test run because it needs a live herdr and starts model
  turns: `cd tests && SMOKE_OPENCODE_MODEL=provider/model SMOKE_OPENCODE_VARIANT=<variant> python3 -m unittest -v smoke_opencode`. Three of its checks
  need the model to do what it is asked, so they can fail without a fault in Herdwright.
  <!-- smoke: smoke_opencode.py::OpenCodeWorkerSmoke.test_2_a_guarded_worker_runs_the_model_is_denied_and_reads_agents_md; smoke_opencode.py::OpenCodeCoordinatorSmoke.test_4_a_guarded_coordinator_starts_holds_the_lock_and_cannot_change_a_project_repo; smoke_opencode.py::OpenCodeCoordinatorSmoke.test_6_an_idle_coordinator_is_woken_through_its_server_with_a_receipt_by_the_one_watcher -->

## How it is organised

Everything outside `profile/` is **core**: the same for everyone. Everything about you lives in **`profile/`**, which
exists only on your profile branch. The hooks refuse a commit on `main` that touches `profile/`.
<!-- test: test_hooks.py::PreCommit.test_main_takes_core_but_no_profile; test_hooks.py::PreCommit.test_a_profile_branch_takes_profile_and_core -->

| Path | What |
|---|---|
| `manual.md` | The coordinator's manual, one for both runtimes (Claude Code: the SessionStart hooks print it; OpenCode: `bin/hw coordinator` loads it as an instruction). Workers never get it |
| `AGENTS.md` | The repo file every agent here reads (`CLAUDE.md` imports it), kept by the `maintain-context` skill |
| `playbook.md`, `failure-modes.md` | Lessons about tools and workflow, read when a spawn or a watcher event is handled (`new-task`, `check-workers`) |
| `.claude/skills/` | The coordinator's workflows: onboarding, new-task, check-workers, relay, wrap-up, learn |
| `templates/` | The worker rules, the brief skeleton and the rules a first-run profile starts with |
| `bin/hw` | The task database and herdr session driver (`bin/hw help`) |
| `bin/hw-setup` | Prerequisite check and, on macOS, install; GitHub login; git guard hooks (`hooks/`), runtime |
| `bin/hw-employee`, `bin/hw-deny` | Hats for workers (plan, build, review, qa, analyst): `hw spawn hat=`, `hw-employee finish`, each hat's deny policy |
| `templates/hats/`, `templates/skills/` | Each hat's charter, deny policy and skills. A worker's first prompt names its hat's skills on either runtime, and `hw-employee skill show <name>` prints one |
| `bin/hw-review` | The mechanical facts of a review and the check on its findings draft: `check-draft` refuses a review blocker that names no ground (`requirement`, `bug` or `rule <n>`) |
| `bin/hw-core-sync` | Carries core improvements from your profile branch to `main` |
| `bin/hw-public-push` | Refuses a push to a public remote that would publish a term from your deny-list |
| `profile.template/` | The skeleton `bin/hw first-run` and onboarding copy to `profile/` |

<!-- test: test_readme_claims.py::ReadmeClaims.test_every_path_the_table_names_exists; test_hw_repo_instructions.py::ToolInsideItselfTests.test_one_manual_serves_both_runtimes; test_hw_worker_skills.py::FirstPromptTests.test_claude_code; test_hw_worker_skills.py::FirstPromptTests.test_opencode; test_hw_review.py::DraftTests.test_a_blocker_names_an_objective_ground; test_hw_gates.py::CoreSyncCheckTests.test_check_lists_unsynced_core_commits_and_exits_1 -->

**AI-DLC repositories.** Where the five lifecycle skills (`plan-change`, `implement-change`, `review-change`,
`verify-change`, `maintain-context`) are all installed, at user level or in the repository, a plan, build, review or
QA session follows them in place of Herdwright's overlapping ones. Its plan is the change folder's
`ai-workspace/changes/<change>/plan.md` in the worktree, which `hw-plan check`, `bin/hw plan check` and the completion
gate read, and its rules carry `templates/aidlc-layer.md`, which keeps questions, plan approval and verdicts within
Herdwright's contract. Where any of the five is missing, nothing changes.
<!-- test: test_hw_aidlc.py::DetectionTests.test_a_repo_with_the_five_skills_installed_at_user_level_is_aidlc; test_hw_aidlc.py::DetectionTests.test_with_any_of_the_five_missing_herdwrights_own_skills_apply; test_hw_aidlc.py::SkillTests.test_in_an_aidlc_worktree_each_hat_lists_the_aidlc_skill_and_not_the_overlapping_one; test_hw_aidlc.py::PlanPlaceTests.test_a_change_folder_plan_is_recorded_inside_the_worktree; test_hw_aidlc.py::PlanShapeTests.test_plan_check_accepts_an_aidlc_plan; test_hw_aidlc.py::GateTests.test_plan_check_and_the_build_gate_read_the_change_folder_plan; test_hw_aidlc.py::LayerTests.test_only_an_aidlc_workers_rules_carry_the_layer; test_hw_aidlc.py::LayerTests.test_the_layer_states_each_override -->

Your profile holds `profile.md`, `rules.md` (your rules for workers), `lessons.md`, `knowledge/`, `config/`, `briefs/`,
`db/` and `STATUS.md`. `bin/hw` reads `profile/` by default; set `HW_PROFILE_DIR` to point it at another profile, for
example a throwaway one for testing.
<!-- test: test_hw_setup.py::SetupCase.test_a_profile_kept_elsewhere_is_found_through_its_variable -->

`bin/hw tidy` lists, as numbered items, the lines of `profile.md`, `lessons.md`, `knowledge/*.md` and
`knowledge/repos/*.md` that could go: a line that repeats an earlier one (or the manual), a line of `profile.md` or
`lessons.md` that cites a Herdwright file or test that may enforce it now, and an "as of" fact more than 30 days old. It changes nothing; `bin/hw tidy apply <n> ...`
drops only the items named, and refuses if a file changed since. A stale item is for a hand rewrite: `apply` refuses
it, and two items that would together drop every copy of a line. The start line suggests it from 90% of the budget.
<!-- test: test_hw_tidy.py::TidyTests.test_apply_refuses_a_stale_item_and_changes_nothing; test_hw_tidy.py::TidyTests.test_apply_refuses_a_duplicate_with_an_item_that_drops_its_original; test_hw_tidy.py::TidyTests.test_each_item_shows_its_lines_reason_and_words_and_no_file_changes; test_hw_tidy.py::TidyTests.test_a_profile_line_that_repeats_the_manual_is_proposed_and_the_manual_is_never_changed; test_hw_tidy.py::TidyTests.test_a_line_citing_herdwright_code_that_exists_is_proposed_as_enforced; test_hw_tidy.py::TidyTests.test_enforced_lines_are_proposed_only_in_the_always_loaded_files; test_hw_tidy.py::TidyTests.test_an_as_of_fact_older_than_30_days_is_stale; test_hw_tidy.py::TidyTests.test_apply_drops_only_the_named_items; test_hw_tidy.py::TidyTests.test_apply_refuses_when_a_file_changed_since_the_proposal_and_changes_nothing; test_hw_tidy.py::TidyTests.test_the_budget_line_names_tidy_from_90_percent -->

In `config/settings.json`: `runtime` (`claude` or `opencode`), `guard` (protected branches, commit format, public remotes) and
`worker.deny_tools`, the tool names workers may not call, and `worker.connectors`, the connectors only some hats
start with ("On Claude Code"). Replace the template's list with your own connectors' write tools.
<!-- test: test_hw_coordinator.py::RuntimeTests.test_one_key_names_the_runtime_and_another_value_is_refused; test_hw_guard.py::HookTests.test_profile_settings_drive_branches_and_format; test_hw_assign.py::RenderedPolicyTests.test_claude_settings_deny_the_tools_the_profile_names -->

## Tests

`cd tests && python3 -B run_parallel.py` runs everything except the OpenCode smoke run. The tests use fakes of
herdr, the runtimes and `gh` (`tests/fakes/`) and a throwaway profile: they need no account and start no model.
<!-- test: test_e2e_fakes.py::Herdr.test_a_started_agent_is_listed_with_its_pane_session_and_launch_flags; test_e2e_fakes.py::Gh.test_only_a_listed_pull_request_can_be_read -->

It runs each test class in its own process, 5 at a time, slowest first, and exits non-zero, with each failing class's
output in full, when any test fails or a module does not import. Only one run at a time uses the machine; another
waits its turn. 5 takes about 4.75 min; at 6 the tests that wait on a real shell or a background process are starved
and time out. To run one module or class, or the whole suite in one
process, use `python3 -B -m unittest -v <module[.Class]>` or `python3 -B -m unittest discover -v`.
<!-- test: test_run_parallel.py::RunnerTests.test_a_failing_class_fails_the_run_and_its_failure_is_printed; test_run_parallel.py::RunnerTests.test_a_module_that_fails_to_import_fails_the_run -->

One run at a time on the machine: a run started while another runs prints `waiting for the test run in <folder> (pid
<n>, started <HH:MM:SS>)` and starts its tests when that run ends. A killed run frees the slot at once, a left-over
slot file does not hold it, and a lone run does not wait. The slot is `herdwright-test-run.slot` in the temp folder;
`HW_TEST_RUN_SLOT` names another file.
<!-- test: test_run_parallel.py::QueueTests.test_a_second_run_waits_for_the_first_then_runs; test_run_parallel.py::QueueTests.test_a_run_whose_holder_was_killed_does_not_block_the_next; test_run_parallel.py::QueueTests.test_a_left_over_slot_file_does_not_make_a_run_wait; test_run_parallel.py::QueueTests.test_a_lone_run_does_not_wait -->

A pass counts once. In a Herdwright checkout's `tests/`, a run of a clean checkout in which every class passed is
recorded in the profile (`.cache/suite-passed/`), with the session that ran it. While that record stands, another run
of the same code runs nothing and names the run it relies on; `--rerun` runs anyway, and a failed run drops the record.
A second run of code that is being run waits for it.
<!-- test: test_run_parallel.py::SuiteRecordTests.test_a_second_run_on_the_same_commit_runs_nothing_and_names_the_run_it_relies_on; test_run_parallel.py::SuiteRecordTests.test_rerun_runs_anyway_and_a_failed_rerun_drops_the_record; test_run_parallel.py::SuiteRecordTests.test_a_second_run_of_the_same_code_waits_and_reuses_it; test_run_parallel.py::SuiteRecordTests.test_a_change_to_code_or_to_a_test_runs_again -->

The same code leaves out `profile/` and the plan files (`.md` and `.png` under `ai-workspace/changes/`). Two checks of
the suite read such files. The scan of plan files for secrets is made on the lines added since the run, at a reuse and
at a merge. The check of the first-run rules against `profile/config/public-deny-list.txt` waits for the next full run.
<!-- test: test_run_parallel.py::SuiteRecordTests.test_a_commit_of_only_plan_files_or_the_profile_reuses_the_pass; test_run_parallel.py::SuiteRecordTests.test_a_reuse_refuses_a_secret_added_to_a_plan_file; test_hw_gates.py::MergeGateTests.test_a_secret_added_to_a_plan_file_is_refused -->

Nothing is recorded, and the run says why, when the checkout has uncommitted or untracked files, the code changed while
the tests ran, an installed app package differs from the lockfile, or there is no profile folder. A killed run records
nothing.
<!-- test: test_run_parallel.py::SuiteRecordTests.test_uncommitted_and_untracked_changes_run_and_record_nothing; test_run_parallel.py::SuiteRecordTests.test_code_that_changes_during_the_run_records_nothing; test_run_parallel.py::SuiteRecordTests.test_installed_packages_that_differ_from_the_lockfile_record_nothing; test_run_parallel.py::SuiteRecordTests.test_without_a_profile_folder_nothing_is_recorded; test_run_parallel.py::SuiteRecordTests.test_a_killed_run_records_nothing; test_run_parallel.py::SuiteRecordTests.test_a_failed_run_records_nothing -->

A run does not reuse a pass made with other versions of Python, the system, git, Node, herdr, bash, zsh or OpenCode,
with another OpenCode test model, or with `claude` there then and not now. Claude Code's own version does not count:
the tests run the one the app's lockfile pins, and whether it is signed in is not recorded either. A merge or PR gate
compares the code only and names any other tool.
<!-- test: test_run_parallel.py::SuiteRecordTests.test_another_tool_version_runs_again_and_names_the_tool; test_run_parallel.py::SuiteRecordTests.test_a_claude_update_reuses_the_pass; test_hw_gates.py::MergeGateTests.test_a_record_made_with_other_tools_is_accepted_and_the_gate_names_them -->

The record is a file: whoever can write to the profile can write or change one by hand, and the gates trust it.
<!-- note: a stated limit; no guard closes it -->

The desktop app's own tests (`app/test/`, Node's test runner) and its type check run in the suite too, through
`tests/test_app.py`. They need Node and the app's packages, installed once with `npm --prefix app ci`. The app's
coordinator is also run on the real runtimes in a scratch folder: on Claude Code when `claude` is logged in, on OpenCode
when `SMOKE_OPENCODE_MODEL` names a model; each is skipped, with its reason, otherwise.
<!-- test: test_app.py::AppSuite.test_the_apps_own_tests_pass; test_app.py::AppSuite.test_the_apps_types_check -->

## Branches

- `main`: core only. The guard hooks refuse commits on `main` that touch `profile/` and pushes of a `main` that
  contains it.
  <!-- test: test_hooks.py::PreCommit.test_main_takes_core_but_no_profile; test_hooks.py::PrePush.test_a_main_that_holds_a_profile_is_not_pushed -->
- `profile/<name>`: core and your profile. Herdwright runs here. Push it only to a remote you control and that may hold
  your work data (usually a private one).
  <!-- test: test_hooks.py::PreCommit.test_a_profile_branch_takes_profile_and_core -->
- Improving Herdwright: a change that helps any user is committed as a core-only commit, and `bin/hw-core-sync`
  cherry-picks it onto `main` (the watcher runs it after each of its own merges unless `--core-sync-after-merge off`). When a task branch merged your profile branch in to resolve a conflict, the commit
  that conflicts on `main` takes your profile branch's version of the conflicted files, and one last commit, with the
  merge commit's message, brings what the merge commit itself changed; the sync is refused, and `main` left as it
  was, if `main` would then differ from your profile branch in a file it changed. Change folders
  (`ai-workspace/changes/`) never go to `main`: a commit that changes them is picked without them. To get others' improvements, update
  `main` (`git fetch && git branch -f main origin/main`, or pull in a separate worktree), then `git merge main` on your
  profile branch. The merge gate reads verdicts from `profile/db/hw.db` in the checkout, so commit the profile before
  a stash: `git stash` rolls the database back.
  <!-- test: test_hw_gates.py::CoreSyncCheckTests.test_check_lists_unsynced_core_commits_and_exits_1; test_hw_gates.py::MergeHookTests.test_merging_main_into_the_profile_branch_is_not_gated; test_hw_gates.py::CoreSyncMergeResolutionTests.test_apply_takes_the_resolution_of_a_merge_commit_for_a_conflicting_pick; test_hw_gates.py::CoreSyncMergeResolutionTests.test_apply_refuses_when_main_would_differ_outside_what_merge_commits_changed; test_hw_gates.py::CoreSyncLeftOutTests.test_a_mixed_commit_is_picked_without_its_change_folder; test_hooks.py::ReferenceTransaction.test_a_branch_that_does_not_move_is_not_gated -->
- A PR that improves Herdwright is opened with `bin/hw-pr create --head <ref> --base <ref> -- <gh pr create arguments>`,
  which runs GitHub's own PR creation (`gh`) only when the full suite passed on the head's code (`bin/hw gate suite <checkout>` runs it in a
  clean checkout, or relies on the pass on record) and every task named in the commits `<base>..<head>` has a clean review
  and QA by non-authors (a commit that names no task is not a problem), and the checkout is on that head with no `--head`/`--base` argument naming another branch and no `--repo`/`-R` argument (the CLI opens
  the PR from the checked-out branch); otherwise it opens nothing and lists every problem. A merge into the checkout needs the same suite
  record. The coordinator may not create a PR with `gh` directly in the checkout (also with `-R`/`--repo` anywhere in the command), and a build session's PR creation there waits for
  the suite record too; `HW_GATE_OVERRIDE` is the user's, logged, and `hw-pr` ignores it.
  <!-- test: test_hw_pr.py::CreateTests.test_a_clean_gate_opens_the_pr_once_with_the_given_arguments; test_hw_pr.py::CreateTests.test_a_gate_that_is_not_clean_opens_nothing_and_prints_every_problem; test_hw_pr.py::CreateTests.test_a_workers_override_variable_does_not_open_it; test_hw_pr.py::CreateTests.test_a_checkout_on_other_code_than_the_head_opens_nothing; test_hw_pr.py::CreateTests.test_a_head_argument_naming_another_branch_opens_nothing; test_hw_pr.py::CreateTests.test_a_base_argument_naming_another_branch_opens_nothing; test_hw_pr.py::CreateTests.test_a_repository_argument_opens_nothing; test_hw_gates.py::SuiteStampTests.test_a_dirty_tree_is_refused_without_running_the_suite; test_hw_gates.py::PullRequestGateTests.test_every_problem_is_listed_at_once; test_hw_gates.py::PullRequestGateTests.test_a_commit_naming_no_task_is_not_a_problem; test_hw_gates.py::PullRequestGateTests.test_a_task_without_qa_is_still_refused_beside_commits_naming_no_task; test_hw_gates.py::HwCheckoutMergeTests.test_a_merge_without_the_suite_stamp_is_refused_and_told_what_to_run; test_hw_gates.py::MergeHookEndToEndTests.test_a_merge_with_clean_verdicts_waits_for_the_suite_stamp; test_hw_pretool.py::PretoolTests.test_the_coordinator_may_not_open_a_pr_in_the_herdwright_checkout; test_hw_deny.py::DecideTests.test_a_pr_in_a_herdwright_checkout_asks_the_gate_for_the_suite; test_hw_gates.py::SuiteStampTests.test_gate_suite_on_recorded_code_runs_nothing_and_names_the_run; test_hw_gates.py::SuiteStampTests.test_gate_suite_records_for_a_checkout_whose_runner_records_nothing; test_hw_gates.py::SuiteStampTests.test_gate_suite_takes_no_other_command; test_hw_gates.py::HwCheckoutMergeTests.test_a_merge_says_which_suite_run_it_relied_on -->

## Public remotes

A public repository should hold nothing about your company or projects. List the remotes that are public as globs
matched against the remote's push URL, in `guard.public_remotes` of `config/settings.json` (default: none), for
example `["https://example.com/acme/*"]` (an SSH remote needs its own pattern; `*` also matches `/`, so that one
covers deeper paths too). A push to one of them is scanned first and refused when what it adds names a term from your
deny-list, `config/public-deny-list.txt` in your profile. Each hit is named by commit, place and term; the list itself
is never printed.
<!-- test: test_hw_public_push.py::Check.test_a_term_in_an_added_line_is_refused_with_commit_file_line_and_term; test_hw_public_push.py::Check.test_a_term_in_a_commit_message_is_refused; test_hw_public_push.py::Check.test_a_term_in_the_author_or_committer_is_refused; test_hw_public_push.py::Check.test_a_clean_push_passes; test_hw_public_push.py::Check.test_a_remote_that_is_not_public_is_not_scanned; test_hw_public_push.py::Check.test_an_invalid_regex_refuses_and_names_its_line_only -->

The deny-list has one term per line, matched without regard to case: a plain line is literal text (`acme`, `repo-a`),
a line starting `re:` is a regular expression (`re:acme-\d+`). Blank lines and lines starting `#` are skipped. With a
public remote configured, a missing list or one without terms refuses every push to it. Keep the list in your profile
only: pushed to a public remote, it would refuse itself.
<!-- test: test_hw_public_push.py::DenyList.test_terms_are_case_insensitive_and_re_lines_are_regexes; test_hw_public_push.py::Check.test_a_missing_or_empty_list_refuses_a_public_push; test_hooks.py::PrePush.test_a_push_to_a_public_remote_is_scanned_like_the_manual_check -->

What is scanned is what the push adds: the commits on none of the remote's refs this clone knows (fetch first for
an exact answer), with their messages, author and committer names and emails, added lines and the paths they add, and
the name of the pushed branch.
<!-- test: test_hw_public_push.py::Check.test_only_commits_the_remote_does_not_have_are_scanned; test_hw_public_push.py::Check.test_a_term_in_the_path_of_a_new_empty_or_binary_file_is_refused -->

Where it runs: the pre-push hook in `hooks/` (which `bin/hw-setup` installs in your Herdwright checkout, so it covers
the checkout you push `main` from and every worker worktree of it), the pre-push hook `bin/hw-guard` installs in
worker worktrees of your other repositories, and `bin/hw-core-sync --push`, which checks before it pushes `main`. Run
it by hand before a push with `bin/hw-public-push check <remote> [<branch>]`; it gives the hook's verdict.
<!-- test: test_hooks.py::PrePush.test_a_push_to_a_public_remote_is_scanned_like_the_manual_check; test_hw_guard.py::HookTests.test_a_push_to_a_public_remote_with_a_deny_listed_term_is_refused; test_hw_gates.py::CoreSyncCheckTests.test_push_to_a_public_remote_is_refused_on_a_deny_listed_term -->

It is a check, not a seal: `git push --no-verify` skips the hooks, the message of an annotated tag and the content of
binary files are not scanned, and a push by URL instead of a remote name scans the whole history.
<!-- note: the stated limit of the check -->

## Upgrading

`git merge main` on your profile branch works with an older profile: columns and arguments of removed features are
migrated or refused, never silently used. `profile/employees/`, the `employees`, `queue`, `inbox`, `threads` and
`messages` tables are unused now; delete them when you like.
<!-- test: test_hw.py::HwTests.test_schema_migrates_old_sessions; test_hw_assign.py::SpawnTests.test_the_arguments_of_removed_features_are_refused_not_ignored; test_hw_employee.py::DbTests.test_a_database_from_before_hats_lost_their_identities_keeps_working -->

- **Connector tools denied by name.** A profile from before the rename has no `worker.deny_tools` in
  `config/settings.json` (the old code kept that list in code), so its workers are denied only the
  built-in tools Herdwright turns off and may call a connector's write tools. `bin/hw start` warns when the setting is missing or empty; copy the
  `worker.deny_tools` list from `profile.template/config/settings.json` if your profile uses such a connector.
  <!-- test: test_hw.py::HwTests.test_start_warns_when_worker_deny_tools_is_missing_from_an_upgraded_profile; test_hw.py::HwTests.test_start_warns_when_worker_deny_tools_is_empty; test_hw.py::HwTests.test_the_deny_tools_warning_says_what_workers_are_still_denied -->
- **Four steps (November 2026).** A task you add from now on starts with a plan session unless it is marked small.
  Tasks that were already open keep running as before: their build writes its own plan. Your model, effort and
  variant settings keep working for every step until you set one for a step.
  <!-- test: test_hw_assign.py::FourStepTests.test_a_task_from_before_the_four_steps_keeps_the_flow_it_started_in; test_hw_assign.py::FourStepTests.test_a_task_is_normal_unless_it_is_marked_small; test_hw.py::HwTests.test_model_and_effort_come_from_claude_json_capped_by_its_ceiling -->
- **Models (November 2026).** The template no longer ships a model, an effort, a variant or `effort_by_kind`. What
  your `config/claude.json` already sets keeps working, `effort_by_kind` included when you have it. An OpenCode profile
  that relied on the shipped model has none now: `bin/hw coordinator` asks for it once. `max_running` now also limits
  OpenCode sessions when `config/opencode.json` sets it.
  <!-- test: test_hw.py::HwTests.test_model_and_effort_come_from_claude_json_capped_by_its_ceiling; test_hw_coordinator.py::ModelQuestionTests.test_the_answer_opens_the_coordinator_on_that_model; test_hw.py::HwTests.test_max_running_counts_only_herdwrights_own_sessions_and_queues_the_rest -->
- **Sessions at once (November 2026).** `max_running` counts only Herdwright's own sessions now, the coordinator and
  its running workers; your other sessions in herdr no longer hold a task back. A limit you set to make room for them
  can come down.
  <!-- test: test_hw.py::HwTests.test_max_running_counts_only_herdwrights_own_sessions_and_queues_the_rest -->
- **Waiting sessions (December 2026).** A worker waiting on your answer no longer holds one of the `max_running`
  slots, so queued work starts while you have not answered. An answer you give while every slot is taken waits for one.
  <!-- test: test_hw.py::HwTests.test_a_worker_waiting_on_the_user_holds_no_slot_unless_it_carried_on_working; test_hw_coordinator.py::RelayTests.test_with_every_slot_taken_an_answer_is_held_and_given_when_a_slot_frees -->
- **The rename from Zed.** Herdwright was called Zed until November 2026: the command was `bin/zed` with helpers
  `bin/zed-*`, workers reported with `ZED:` markers, and settings were `ZED_*` environment variables. All of these are
  now `bin/hw`, `bin/hw-*`, `HW:` and `HW_*`. Before you upgrade, let your worker sessions finish and close them, and
  close the coordinator session and any watcher it left running: a session started by the old code keeps the old names
  and cannot report to the new one.
  <!-- steps -->
- The first `bin/hw start` (on OpenCode, `bin/hw coordinator`) renames what your profile still calls by the old name,
  once, and lists each rename: `db/zed.db` to `db/hw.db`, `.cache/zed.lock` to `.cache/hw.lock`, and the `zed-deny` and
  `zed-pretool` plugin folders of OpenCode config folders under `.cache`. An old name next to its new one is left alone
  and reported. Until `start` has run, a command that needs the database refuses rather than open an empty `db/hw.db`.
  <!-- test: test_hw_rename.py::OldProfile.test_start_renames_the_old_names_once_and_says_so; test_hw_rename.py::OldProfile.test_an_old_name_next_to_its_new_one_is_left_alone_and_start_says_which_database_holds_the_tasks; test_hw_rename.py::OldProfile.test_before_the_first_start_a_database_command_refuses_and_creates_no_empty_database -->
- While a live session of the old code still holds `.cache/zed.lock`, `start`, `coordinator` and `lock acquire` rename
  and take nothing, say so and stop: close that session and run it again. An old lock file that is empty or damaged
  counts as no lock.
  <!-- test: test_hw_rename.py::OldProfile.test_while_a_live_session_of_the_old_code_holds_the_old_lock_start_renames_nothing_and_stops; test_hw_coordinator.py::CommandTests.test_a_live_coordinator_of_the_code_before_the_rename_stops_it_before_anything_is_renamed_or_started; test_hw_rename.py::OldProfile.test_lock_acquire_is_stopped_while_a_live_session_of_the_old_code_holds_the_old_lock; test_hw_rename.py::OldProfile.test_an_old_lock_file_that_is_empty_or_not_json_does_not_stop_start -->
- When your profile is the checkout's own `profile/` folder, `start` also renames the sync point of the branch you are
  on, `refs/zed/core-sync/<branch>`, to `refs/hw/core-sync/<branch>`. With the profile elsewhere (`HW_PROFILE_DIR`) no
  git ref is touched: `start` names the old ref and prints the command that records it under the new name,
  `bin/hw-core-sync --mark <commit>`, where `<commit>` is what `git rev-parse refs/zed/core-sync/<branch>` prints.
  <!-- test: test_hw_rename.py::OldNamesInACheckout.test_on_its_own_profile_start_renames_the_sync_point_of_its_branch_once_and_no_other; test_hw_rename.py::OldNamesInACheckout.test_with_the_profile_elsewhere_start_touches_no_ref_of_the_checkout_and_says_how_to_keep_the_sync_point -->
- The old `ZED_*` variables are not read: set `HW_PROFILE_DIR` where you set `ZED_PROFILE_DIR`. `start` names any that
  are still set. When only `ZED_PROFILE_DIR` is set and no profile is found, `start` says so and tells the assistant not
  to onboard you again.
  <!-- test: test_hw_rename.py::OldNamesInACheckout.test_an_old_variable_is_not_read_and_start_names_it; test_hw_rename.py::OldNamesInACheckout.test_with_only_the_old_variable_set_start_says_one_thing_and_does_not_send_the_assistant_to_onboard -->
- Old names inside `profile/rules.md` reach a worker rendered under the current names: `{{ZED_HOME}}` fills as
  `{{HW_HOME}}`, and standalone `ZED_*` variables, `ZED:` markers and `zed-*` helpers become `HW_*`, `HW:` and `hw-*`
  (word-boundary guarded, so a token merely containing an old prefix such as `AZED_FOO` is left alone).
  `rules.md` itself is left as written, so rendering it again gives the same kit.
  <!-- test: test_hw_worker_rules.py::ProfileScopeTests.test_old_names_in_profile_rules_reach_a_worker_rendered; test_hw_worker_rules.py::ProfileScopeTests.test_rendering_old_names_is_idempotent_and_leaves_rules_md_unchanged; test_hw_worker_rules.py::ProfileScopeTests.test_a_word_that_only_contains_the_old_helper_prefix_is_left_alone; test_hw_worker_rules.py::ProfileScopeTests.test_a_token_that_only_contains_the_old_variable_or_marker_prefix_is_left_alone -->
- Git guard hooks installed in worktrees by the old code (`zed-hooks`) are not migrated: `bin/hw-guard audit` lists
  those worktrees.
  <!-- test: test_hw_guard.py::HookTests.test_audit_worktree_findings -->
- **Hats, not names.** Workers wear a hat (`spawn hat=plan|build|review|qa|analyst`, default build); `spawn employee=` is refused.
  Whether a reviewer or QA authored the code is checked when the session finishes, not when it is assigned.
  <!-- test: test_hw_assign.py::SpawnTests.test_hat_defaults_to_build_and_a_review_takes_hat_only; test_hw_assign.py::SpawnTests.test_the_arguments_of_removed_features_are_refused_not_ignored; test_hw_finish.py::FinishTests.test_a_review_that_changed_the_code_is_its_author_and_gives_no_verdict -->
- A hat session is known by the herdr pane that hosts its process (found through the process tree, not from
  `$HERDR_PANE_ID`, `$HW_SESSION` or `$HW_HAT`, which are only claims and are refused when they disagree), so it can
  finish only itself (`hw-employee finish`). The coordinator finishes a stuck worker with `--as-hw --session S<n>`,
  accepted only from a process in the pane of the session that holds the profile lock, with the lock's pid among its
  ancestors. `hw-deny` also refuses a hat session `--as-hw` and setting or unsetting the identity variables.
  <!-- test: test_hw_finish.py::FinishTests.test_the_identity_comes_from_the_process_not_from_the_variables; test_hw_finish.py::FinishTests.test_a_session_finishes_only_itself; test_hw_finish.py::FinishTests.test_a_hat_claim_that_disagrees_with_the_panes_session_is_refused; test_hw_finish.py::FinishTests.test_a_forged_hw_pane_without_the_locks_process_among_the_ancestors_is_refused; test_hw_deny.py::DecideTests.test_a_hat_session_may_not_set_or_unset_the_variables_that_say_which_session_it_is -->
- Out of scope: a worker that edits the herdr or database files directly, or runs its own script.
  <!-- note: a stated limit -->
- **Verdicts** given before the upgrade match no code (they attach to the tree outside `profile/` and the plan files), so redo
  review and QA for work still open.
  <!-- test: test_hw_gates.py::MergeGateTests.test_refused_when_the_verdict_was_for_other_code; test_hw_gates.py::HwCheckoutMergeTests.test_a_profile_only_commit_after_clean_verdicts_keeps_the_merge_passing -->
- **Saved profiles.** Every change is tested against profiles and databases saved from `v0.1.0` and `v0.2.0` (made by the
  release's own code with `python3 tests/old_profiles/make.py <tag>`, holding no real data): the read commands of
  `bin/hw` and the board's data open each one, no row, setting or note is lost, the write commands still work on it, and
  a deliberately broken change (a renamed column, a settings key dropped) fails these tests.
  <!-- test: test_hw_old_profiles.py::OpenedBy.test_every_read_command_opens_the_saved_profile; test_hw_old_profiles.py::OpenedBy.test_the_board_and_the_workers_the_app_reads_open_the_saved_profile; test_hw_old_profiles.py::NothingLostTests.test_opening_the_profile_loses_no_row_setting_or_file; test_hw_old_profiles.py::WriteOnSavedProfileTests.test_the_write_commands_add_rows_beside_the_saved_ones; test_hw_old_profiles.py::BreakingChangeIsCaughtTests.test_a_renamed_column_fails_the_commands_that_read_it; test_hw_old_profiles.py::SavedProfileTests.test_no_saved_file_holds_a_machine_path_an_email_or_a_deny_listed_term; test_hw_old_profiles.py::GeneratorTests.test_it_builds_the_tag_runs_its_commands_and_saves_the_profile_and_the_dump -->

## New machine

Clone, check out your profile branch from your remote, run `bin/hw-setup`, and start the coordinator in herdr. Worker
sessions and worktrees from the old machine will not exist; respawn from their pushed branches. Re-store any tokens
your profile names (see `profile/profile.md` and `playbook.md`).
<!-- steps -->

## Licence

Apache License 2.0 (`LICENSE`), Copyright 2026 Sumit Kumar Pandit (`NOTICE`). Six files are ported from firstmate
under the MIT licence: `THIRD_PARTY_LICENSES.md`.
<!-- test: test_hw_release.py::LicenceTests.test_licence_is_the_unmodified_apache_2_text; test_hw_release.py::LicenceTests.test_notice_names_the_project_and_firstmate; test_hw_release.py::LicenceTests.test_each_ported_file_attributes_firstmate -->
