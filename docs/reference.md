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

- **No worker starts without a brief and a plan**, and each worker gets its own worktree. Spawns run at the same moment
  take their turn where they would collide: two of one task are judged one after the other, and two on one repo make
  their worktrees one after the other.
  <!-- test: test_e2e_watcher.py::KilledWatcher.test_two_spawns_at_once_take_different_session_numbers; test_e2e_watcher.py::KilledWatcher.test_two_spawns_of_one_task_at_once_do_not_share_its_worktree; test_e2e_loop.py::Brief.test_no_worker_starts_without_a_brief; test_e2e_loop.py::Brief.test_no_worker_starts_on_a_brief_with_unfilled_spots; test_e2e_loop.py::Brief.test_no_worker_starts_on_a_brief_without_a_plan; test_e2e_loop.py::Spawn.test_a_worker_starts_in_its_own_worktree_with_its_brief -->
- **A worker's question reaches you once, and your answer reaches the worker in your words**, also when the worker is
  busy: it reads the answer between steps, or is prompted with it once it is idle. A question it asks again in the same
  words (case, spacing and the last mark aside) is the same question: while it is open nothing new reaches you, and
  once answered it gets the recorded answer, so you are not asked twice. Asked again in other words it is a new
  question, because only a reader can tell that two wordings mean the same; a waiting worker is told to repeat its
  question word for word. A watcher killed while it sends an answer sends it once when it runs again: it presses Enter
  only on an input box that holds the answer's text and types only into an empty one. When the box holds anything else,
  or the worker has run since, the coordinator is told to read the worker's screen.
  <!-- test: test_e2e_watcher.py::KilledWatcher.test_an_answer_is_not_typed_over_other_unsent_text; test_e2e_watcher.py::KilledWatcher.test_a_paste_the_watcher_cannot_read_is_left_for_the_coordinator; test_hw_standing.py::StandingTests.test_a_workers_input_box_is_read_on_both_runtimes; test_e2e_watcher.py::KilledWatcher.test_an_answer_claimed_but_never_typed_is_sent_once; test_e2e_watcher.py::KilledWatcher.test_an_answer_left_in_the_box_is_submitted_once; test_e2e_watcher.py::KilledWatcher.test_a_submitted_answer_is_not_typed_again; test_e2e_loop.py::Watch.test_a_question_is_reported_once_until_acknowledged; test_e2e_loop.py::Relay.test_an_answer_is_relayed_verbatim_and_recorded_and_a_working_worker_is_not_interrupted; test_e2e_loop.py::Answers.test_a_worker_that_asked_and_kept_working_reads_its_answer_without_being_interrupted; test_e2e_loop.py::Answers.test_an_answer_a_busy_worker_did_not_read_is_prompted_once_when_it_is_idle; test_e2e_loop.py::Answers.test_a_question_asked_again_is_answered_from_the_record_and_not_put_to_the_user_again; test_hw.py::HwTests.test_a_question_that_is_still_open_and_asked_again_in_the_same_words_is_no_new_question; test_hw_repo_instructions.py::ToolInsideItselfTests.test_a_worker_that_still_waits_is_told_to_end_its_turn_with_the_same_question_word_for_word -->
- **Workers wear a hat: plan, build, review, qa or analyst.** Only a build session may change the code; one build session writes a
  worktree at a time; a review or QA that changed the code gives no verdict.
  <!-- test: test_hw_employee.py::TemplateTests.test_every_manifest_validates; test_hw_deny.py::DecideTests.test_only_build_edits_the_worktree_and_the_profile_config; test_hw_assign.py::SpawnTests.test_a_build_is_refused_while_a_reader_is_open_and_readers_may_share; test_hw_finish.py::FinishTests.test_a_review_that_changed_the_code_is_its_author_and_gives_no_verdict; test_e2e_loop.py::Merge.test_a_reviewer_that_changed_the_code_gives_no_verdict -->
- **A task runs in four steps: plan, build, qa and review**, each a session of its own. The plan session writes the
  plan file and changes no code, committed or not. The build follows that plan. QA verifies the result like a user from outside the
  system, and review reads the code; the two run side by side after the build, and both must be clean before a merge.
  <!-- test: test_e2e_loop.py::FourSteps.test_a_task_runs_plan_build_then_qa_and_review_together_and_merges; test_hw_finish.py::FinishTests.test_a_plan_session_that_changed_the_code_is_refused; test_hw_finish.py::FinishTests.test_a_plan_session_that_left_an_uncommitted_or_untracked_change_is_refused; test_hw_assign.py::FourStepTests.test_a_plan_session_may_write_its_plan_and_nothing_in_the_worktree; test_hw_assign.py::FourStepTests.test_review_and_qa_open_together_after_the_build -->
- **A finished build starts its own review and QA.** When a build ran `hw-employee finish` and reports done, the
  watcher closes its session and starts a review and a QA on its repo and branch (each of a task's builds gets its own),
  with the same brief, through every check a
  spawn passes; one that finds no free slot waits in the queue, behind the spawns already waiting. The coordinator is
  not woken for it. It is woken, once, when a review or QA could not be started, with the reason and the command, and
  as before for a build whose done report needs judgment (`finish` not run, a PR with no real QA) and for the done
  report of every other step. A done report's Follow-ups and Learnings are kept on the task's record either way, and
  the coordinator reads the Learnings from there when it wraps the task up. A watcher killed between the close and
  the two starts starts the missing ones, once, when it runs again.
  <!-- test: test_hw_conductor.py::ReviewAndQaAfterBuildTests.test_each_of_two_builds_of_a_task_gets_its_own_review_and_qa; test_e2e_watcher.py::KilledWatcher.test_review_and_qa_start_after_a_kill_that_followed_the_close; test_e2e_watcher.py::KilledWatcher.test_only_the_missing_qa_is_started; test_e2e_watcher.py::KilledWatcher.test_a_review_still_starting_is_not_started_twice; test_hw_conductor.py::ReviewAndQaAfterBuildTests.test_a_finished_build_starts_its_review_and_its_qa; test_hw_conductor.py::ReviewAndQaAfterBuildTests.test_a_review_or_qa_that_waits_for_a_slot_wakes_nobody; test_hw_conductor.py::ReviewAndQaAfterBuildTests.test_a_review_or_qa_that_cannot_start_wakes_the_coordinator_once; test_hw_conductor.py::FreedSlotTests.test_a_finished_builds_own_review_and_qa_start_after_the_waiting_spawns; test_e2e_wake.py::WhoIsWoken.test_a_finished_builds_done_wakes_nobody_once_review_and_qa_started; test_e2e_wake.py::WhoIsWoken.test_a_plan_review_qa_or_analyst_done_wakes_as_before; test_e2e_wake.py::Judgment.test_a_builds_done_that_needs_judgment_still_wakes; test_hw.py::HwTests.test_record_block_done_keeps_learnings_as_an_event -->
- **A question to answer, not code to change, is one analyst session.** `bin/hw brief <T> … hat=analyst` writes a
  brief with a report file and an evidence folder in the profile and no PR or QA lines; `spawn hat=analyst` refuses
  one without them, starts without a plan session, and its guard lets it write only its plan, that report and that
  folder. Its plan holds questions, sources, evidence and what is out of scope instead of tests
  (`hw-plan check --hat analyst`), and the report follows the `analysis` skill: bottom line first, every claim cited,
  proven and inferred apart, a "Not established" section. `hw-employee finish` refuses it without that report and
  section, or when the worktree changed. Nothing lands, so no review, QA or merge follows: the watcher says so, and
  `close` takes the clean worktree as landed.
  <!-- test: test_hw.py::HwTests.test_an_analyst_brief_has_report_and_evidence_fields_and_no_pr_or_qa_lines; test_hw_assign.py::AnalystTests.test_an_analyst_needs_a_report_and_evidence_folder_inside_the_profile; test_hw_assign.py::AnalystTests.test_an_analyst_starts_without_a_plan_session_and_is_told_its_report_and_evidence; test_hw_deny.py::DecideTests.test_an_analyst_writes_only_its_plan_report_and_evidence; test_hw_deny.py::DecideTests.test_an_analyst_may_not_edit_the_worktree_commit_or_post; test_hw_plan.py::CheckTests.test_check_holds_an_analyst_plan_to_its_own_sections_not_to_tests; test_hw_worker_skills.py::ListedAndShownTests.test_the_analysis_skill_states_the_report_rules_and_plan_shape; test_hw_finish.py::FinishTests.test_an_analyst_report_without_not_established_is_refused; test_hw_finish.py::FinishTests.test_an_analyst_that_changed_the_worktree_is_refused; test_hw_assign.py::AnalystTests.test_an_analysts_done_names_the_report_and_needs_no_review_qa_or_merge; test_hw.py::HwTests.test_a_clean_analyst_worktree_is_landed_and_closes -->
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
  carries its core commits to your local `main` with `bin/hw-core-sync --apply`, never pushing (`--core-sync-after-merge`).
  A full-suite pass recorded after the verdicts merges it too;
  a refused merge or a stopped sync is told to the coordinator once.
  <!-- test: test_hw_conductor.py::AutomaticMergeTests.test_a_task_with_clean_review_and_qa_is_merged_by_the_conductor; test_hw_conductor.py::AutomaticMergeTests.test_a_suite_pass_recorded_after_the_verdicts_merges; test_hw_conductor.py::AutomaticMergeTests.test_a_clean_task_is_merged_and_its_core_commit_reaches_main; test_hw_conductor.py::AutomaticMergeTests.test_no_merge_while_review_or_qa_is_not_clean; test_hw_conductor.py::AutomaticMergeTests.test_a_refused_automatic_merge_wakes_once; test_hw_conductor.py::AutomaticMergeTests.test_only_a_branch_of_herdwrights_checkout_on_its_branch_is_merged; test_hw_conductor.py::AutomaticMergeTests.test_with_the_automatic_merge_off_the_conductor_merges_nothing; test_hw_conductor.py::AutomaticMergeTests.test_a_core_sync_that_stops_wakes_once; test_hw_conductor.py::AutomaticMergeTests.test_with_core_sync_after_merge_off_nothing_goes_to_main; test_hw_configure.py::OnClaudeCode.test_each_standing_go_ahead_switches_off_and_on_alone -->
- **A worker that reports done without QA is flagged**, and a session is closed and its worktree removed only when its
  work has landed. The plan's last line, which `hw-employee finish` ticks after the build's last commit, is no work: a
  merged worktree whose only uncommitted change is that tick is removed; any other change still keeps it.
  <!-- test: test_e2e_loop.py::Watch.test_a_done_without_qa_is_flagged; test_e2e_loop.py::Close.test_closing_refuses_unlanded_work; test_e2e_loop.py::Close.test_closing_removes_a_landed_worktree; test_hw.py::HwTests.test_close_removes_a_landed_worktree_whose_only_leftover_is_the_finish_tick -->
- **A finished task leaves no work folder behind**: once a day, a worktree whose tasks are all done or cancelled, whose
  sessions are all closed, whose work has landed and that no program runs in (`lsof`) is removed; its branch stays and
  the task's log says so. A session Herdwright did not start keeps its folder. When the running programs cannot be
  listed, nothing is removed and the coordinator is told why.
  <!-- test: test_hw.py::HwTests.test_closed_work_check_removes_a_finished_landed_worktree_and_keeps_its_branch; test_hw.py::HwTests.test_closed_work_check_removes_a_worktree_left_with_only_caches_and_the_finish_tick; test_hw.py::HwTests.test_closed_work_check_keeps_unpushed_and_unsaved_worktrees; test_hw.py::HwTests.test_closed_work_check_keeps_a_worktree_a_program_runs_in; test_hw.py::HwTests.test_closed_work_check_keeps_worktrees_of_open_sessions_and_tasks; test_hw.py::HwTests.test_closed_work_check_removes_nothing_when_it_cannot_tell_what_runs -->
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
- **A worker brought back by a restart keeps its rules and guards.** After herdr, the terminal or the Mac restarts,
  herdr would resume an agent with none of the flags a worker started with. Herdwright tells it to resume nothing in a
  worker's pane; the watcher, or `start`, then starts the worker again in a new pane as `spawn` did (rules, hooks,
  permission mode, model, effort, environment; on OpenCode a new private server whose guard is proven again), on the
  same conversation, with its worktree as it was. Nothing prompts it before, and what it had already reported is not
  reported again. A wait on a background run died with the run, reported and not yet read included, so a resumed
  worker that reports nothing is nudged. One that
  cannot be started, or that quits right after its start, is stopped, named once with why and what its pane showed, and
  its session closed with the worktree kept. In a worktree of Herdwright itself, a worker resumed
  bare is not given the coordinator's manual or start.
  <!-- test: test_hw_restore.py::RestartTests.test_spawn_tells_the_runner_to_resume_nothing; test_hw_restore.py::RestartTests.test_a_claude_worker_comes_back_with_its_whole_kit_and_conversation; test_hw_restore.py::RestartTests.test_an_opencode_worker_comes_back_with_its_guard_and_session; test_hw_restore.py::RestartTests.test_a_bare_resume_is_stopped_and_restarted; test_hw_restore.py::RestartTests.test_a_command_refused_before_is_refused_after; test_hw_restore.py::RestartTests.test_a_process_that_kept_its_kit_is_left_running; test_hw_restore.py::RestartTests.test_a_restart_that_fails_leaves_nothing_running_and_says_so_once; test_hw_restore.py::RestartTests.test_a_pane_in_another_folder_is_left_alone; test_hw_restore.py::RestartTests.test_the_resume_question_keeps_the_full_conversation; test_hw_restore.py::PromptTests.test_prompt_and_relay_refuse_a_worker_not_yet_restarted; test_hw_restore.py::PromptTests.test_an_unread_answer_reaches_only_the_restarted_worker; test_hw_restore.py::StartTests.test_start_restarts_and_names_them_in_one_line; test_hw_restore.py::StartTests.test_a_read_only_start_restarts_nothing; test_hw_restore.py::StartTests.test_a_linked_worktree_without_a_profile_gets_no_start_or_manual; test_hw_restore.py::RestartTests.test_an_old_done_is_not_reported_again_after_a_restart; test_hw_restore.py::RestartTests.test_an_answered_question_is_not_asked_again_after_a_restart; test_hw_restore.py::RestartTests.test_a_restart_whose_agent_exits_after_its_start_is_reported_as_failed; test_hw_restore.py::RestartTests.test_a_restored_process_herdr_cannot_read_is_held; test_hw_restore.py::RestartTests.test_a_wait_the_dead_process_left_is_nudged_after_a_restart; test_hw_restore.py::RestartTests.test_an_unread_wait_of_the_dead_process_is_nudged; test_hw_restore.py::RestartTests.test_the_wake_line_is_saved_with_the_restart; test_hw_restore.py::RestartTests.test_a_restarted_agent_that_is_not_ready_is_reported_with_what_its_pane_shows -->
- **One coordinator per profile**: a second session cannot take the profile's lock silently.
  <!-- test: test_e2e_loop.py::Lock.test_a_second_coordinator_cannot_take_the_lock_silently -->
- **Work that stands still is noticed.** An active task has nothing waiting on you, none of its workers is working or
  has been on a background run for under 30 minutes, and nothing of it moved for 15 minutes (no new event or question,
  no session changed state): the watcher wakes the coordinator with that task, once, also while other tasks' workers
  work, and sends you no notification. A task waiting for a slot starts by itself, so it is named only while no worker
  at all is at work.
  <!-- test: test_hw_standing.py::StandingTests.test_standing_work_wakes_once_and_notifies_nobody; test_hw_standing.py::StandingTests.test_a_background_run_past_30_minutes_is_no_longer_work; test_hw_standing.py::StandingTests.test_a_move_restarts_the_clock; test_hw_standing.py::StandingTests.test_a_long_run_or_a_wait_on_the_user_raises_nothing; test_hw_standing.py::StandingTests.test_a_restarted_watcher_does_not_wake_twice; test_hw_standing.py::StandingTests.test_a_task_with_no_worker_wakes_while_another_tasks_worker_works; test_hw_standing.py::StandingTests.test_a_task_waiting_for_a_slot_is_not_named_while_a_worker_works -->
- **An expired Claude login waits on you.** A worker's screen that shows it puts one item on the list of what waits on
  you, "Claude login expired: run /login", however many workers show it, and sends no notification. The item goes when
  a worker that showed it ends a turn without it, or when the last such session is closed.
  <!-- test: test_e2e_watcher.py::ClaudeWatcher.test_an_expired_login_waits_on_the_user_without_a_notification; test_hw_standing.py::StandingTests.test_the_login_item_goes_when_a_session_works_again; test_hw_standing.py::StandingTests.test_a_login_mark_stored_as_true_still_lists -->
- **The computer is held awake while there is work, and let go when there is none.** Work is a running worker session
  or a coordinator in a turn in its herdr pane; a session waiting for you, or an open PR alone, is none. The watcher's
  keeper holds `caffeinate -i` and lets go 60 seconds after the last work, so a watcher that exits, is killed or starts
  again leaves no gap, and the hold ends with the keeper however that ends, `kill -9` included. Only macOS is covered;
  with no `caffeinate` everything else runs and you are told once. It stops idle sleep only: closing the lid on battery,
  a manual Sleep, a flat battery, or no keeper alive still pause the work, so after a wake run `check-workers`.
  <!-- test: test_e2e_watcher.py::ClaudeWatcher.test_the_hold_survives_a_wake_of_the_coordinator; test_e2e_watcher.py::ClaudeWatcher.test_a_watcher_restart_leaves_no_gap_in_the_hold; test_e2e_watcher.py::ClaudeWatcher.test_a_coordinator_turn_with_no_worker_holds_it; test_e2e_watcher.py::ClaudeWatcher.test_an_idle_herdwright_releases_the_hold; test_e2e_watcher.py::ClaudeWatcher.test_a_computer_that_cannot_be_held_is_told_once; test_e2e_awake.py::Hold.test_a_session_waiting_for_the_user_and_an_open_pr_do_not_hold; test_e2e_awake.py::Hold.test_a_killed_watcher_leaves_no_hold_behind; test_e2e_awake.py::Hold.test_no_hold_tool_runs_everything_else_and_says_so_once -->

The coordinator's manual (`manual.md`) also tells the model to ask instead of assuming, to show you the exact text
before anything goes to a tracker, wiki, chat or PR comment, and to write down what you teach it. Those are instructions
to a model. The tests show the manual says them; no test can promise a model follows them every time.
<!-- note: instructions to a model, not mechanisms -->

## Troubleshooting

- `bin/hw-setup` says a tool is missing: run it in a terminal on macOS and answer `y`, or install it from the list in
  [Install](#install), then re-run setup. An install that `FAILED` shows its output above the line; the others still ran.
  <!-- test: test_hw_setup.py::SetupCase.test_a_failed_install_is_reported_with_its_output_and_the_others_still_run -->
- `bin/hw-setup` says a tool was installed but is not on PATH: open a new terminal and re-run setup. Setup looks in
  `~/.local/bin`, `~/.opencode/bin` and Homebrew's folders itself, so the tool went somewhere else.
  <!-- test: test_hw_setup.py::SetupCase.test_an_install_that_is_not_on_path_says_open_a_new_terminal -->
  <!-- note: common setup failure -->
- GitHub is not set up (`gh` missing, or `gh auth status` fails): run `bin/hw-setup --github` in the Herdwright folder
  and choose HTTPS.
  <!-- test: test_hw_setup.py::SetupCase.test_github_installs_gh_and_homebrew_under_one_yes_then_logs_in; test_hw_pr.py::GitHubNotSetUpTests.test_without_gh_or_its_login_the_failure_names_the_line_that_sets_it_up -->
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
- A command says the task database "cannot be read": the file `db/hw.db` is damaged, or it is gone while a daily copy
  exists (no empty one is made in its place). The line ends with the `cp` command that puts back the latest daily copy:
  the first attended `bin/hw start` of each day copies the database to `.cache/db-backups/hw-<date>.db` once it passes
  SQLite's check, and then deletes all but the newest seven. A file that fails the check is not copied, and `start` says
  so. Work recorded since the copy was made is lost.
  <!-- test: test_hw.py::WatcherStateTests.test_a_missing_database_with_a_daily_copy_is_not_replaced_by_an_empty_one; test_hw.py::WatcherStateTests.test_hw_employee_makes_no_empty_database_where_one_is_missing; test_e2e_loop.py::DatabaseFailure.test_a_corrupt_database_gives_one_plain_line; test_e2e_loop.py::DatabaseFailure.test_the_daily_copy_restores_the_tasks; test_hw_coordinator.py::StartTests.test_start_makes_one_copy_a_day; test_hw_coordinator.py::StartTests.test_only_the_newest_copies_are_kept; test_hw_coordinator.py::StartTests.test_a_damaged_database_is_not_copied; test_hw_coordinator.py::StartTests.test_a_non_interactive_start_makes_no_copy -->

- A command says "a write broke a constraint of the task database": that write was not made and the database is
  intact. Run the command again; if it fails again, it is a bug in Herdwright.
  <!-- test: test_hw.py::HwTests.test_a_constraint_error_never_suggests_a_restore -->

## What you need

- [herdr](https://herdr.dev), `git` and `python3`. `bin/hw-setup` names each one that is missing and the line that
  installs it: on macOS the command below, elsewhere the tool's site. On macOS, in a terminal, it asks once and installs
  them. Without Apple's command line tools (`xcode-select -p` fails), the `git` and `python3` macOS ships are only stubs,
  so setup counts them missing.
  <!-- test: test_hw_setup.py::SetupCase.test_each_missing_tool_is_named_with_its_install_line_and_fails_the_run; test_hw_setup.py::SetupCase.test_elsewhere_a_missing_tool_points_to_its_site; test_hw_setup.py::SetupCase.test_without_apples_command_line_tools_it_waits_for_them_and_installs_the_rest -->
- One runtime: Claude Code (`claude`) or OpenCode (`opencode`). An install uses one of them, for the coordinator and
  the workers alike.
  <!-- test: test_hw_setup.py::SetupCase.test_one_runtime_is_enough_and_none_fails_the_run; test_hw_coordinator.py::RuntimeTests.test_a_worker_runs_on_the_installs_runtime_unless_spawn_names_one -->
- The GitHub CLI `gh`, logged in, only for pull requests: it can wait until your first one (`bin/hw-setup --github`).
  <!-- test: test_hw_setup.py::SetupCase.test_a_first_run_without_gh_installs_neither_it_nor_homebrew_and_logs_in_to_nothing -->
- Herdwright was developed and tested on macOS, with Python 3.14 and OpenCode v2.2.7; its tests also run on 3.9, the
  `python3` of Apple's command line tools. Nothing else has been tried.
  <!-- note: where it was tested -->

## Install

On macOS, one command in Terminal:
<!-- steps -->

`curl -fsSL https://hw.sumitkpandit.com/install.sh | sh`
<!-- test: test_hw_install.py::InstallCase.test_nothing_installed_it_installs_each_tool_gets_the_code_and_opens_the_coordinator -->

It gets Apple's command line tools when they are missing, waiting while Apple's window installs them, clones Herdwright
into `~/herdwright` and runs `bin/hw-setup --start`, which ends with the coordinator open in herdr. A checkout already at
`~/herdwright` is used as it is, never pulled or written over. When it stops, its last line says what to do.
<!-- test: test_hw_install.py::InstallCase.test_nothing_installed_it_installs_each_tool_gets_the_code_and_opens_the_coordinator; test_hw_install.py::InstallCase.test_run_again_it_pulls_nothing_asks_nothing_keeps_the_profile_and_opens_no_second_coordinator; test_hw_install.py::InstallCase.test_something_else_at_the_folder_is_named_and_left_alone; test_hw_install.py::InstallCase.test_declined_cancelled_or_failed_it_starts_nothing_and_says_what_to_do; test_hw_install.py::InstallCase.test_a_script_that_only_partly_arrived_does_nothing -->

By hand (on Linux, or to choose each step):
<!-- steps -->

1. Install the tools above and log in to your runtime. On macOS, setup (step 2) does this for you after one `y`: it runs
   the commands below for what is missing, and waits for Apple's installer. herdr and Claude Code install into
   `~/.local/bin`, where setup also puts `herdwright`, the command that opens this checkout from any folder; when that is not
   on your PATH, setup adds one line to `~/.zprofile` and says so (without a terminal it only prints it). It runs
   `opencode auth login` after installing OpenCode, and offers it again while OpenCode lists no login and there is no
   profile yet; Claude Code asks for its login when it starts. When git has no name
   or email, setup asks for each once. `gh` and Homebrew wait until your first pull request: `bin/hw-setup --github`
   installs them and runs `gh auth login`. The commands below are the ones each tool's own site gives for macOS; the
   version in brackets is the one Herdwright was tested with.
   <!-- test: test_hw_setup.py::SetupCase.test_in_a_terminal_one_yes_installs_every_missing_tool; test_hw_setup.py::SetupCase.test_a_no_installs_nothing_and_names_each_install_line; test_hw_setup.py::SetupCase.test_herdr_and_claude_are_found_in_later_terminals_through_one_line_in_zprofile; test_hw_setup.py::SetupCase.test_with_no_runtime_it_asks_which_to_install_installs_it_and_logs_opencode_in; test_hw_setup.py::SetupCase.test_git_name_and_email_are_asked_for_only_when_git_has_none; test_hw_setup.py::SetupCase.test_github_installs_gh_and_homebrew_under_one_yes_then_logs_in; test_hw_setup.py::SetupCase.test_until_there_is_a_profile_an_opencode_without_a_login_is_offered_it_again_and_never_blocks -->
   - herdr (0.9.5): `curl -fsSL https://herdr.dev/install.sh | sh` ([herdr.dev](https://herdr.dev))
   - Claude Code (2.1.322): `curl -fsSL https://claude.ai/install.sh | bash`, then run `claude` once to log in
     ([setup](https://code.claude.com/docs/en/setup)); or OpenCode (v2.2.7):
     `curl -fsSL https://opencode.ai/v2/install | bash` ([docs](https://opencode.ai/docs))
   - Homebrew, which installs the GitHub CLI and Python:
     `/bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"` ([brew.sh](https://brew.sh))
   - GitHub CLI (2.101.0): `brew install gh` ([cli.github.com](https://cli.github.com))
   - git (2.54.0, Apple Git) comes with Apple's command line tools: `xcode-select --install`
   - Python comes with them too (3.9); where they bring none: `brew install python@3.14`
   <!-- steps -->
2. Clone Herdwright and run its setup:
   `git clone https://github.com/SumitKPandit/Herdwright.git ~/herdwright && cd ~/herdwright && bin/hw-setup`
   With both Claude Code and OpenCode installed, a setup that cannot ask you (no terminal) ends this line with an
   error that names the fix: choose the runtime with `bin/hw-setup --runtime claude` or `--runtime opencode`.
   <!-- steps -->
   <!-- test: test_hw_setup.py::SetupCase.test_with_both_runtimes_and_no_answer_nothing_is_chosen_and_the_run_fails_until_one_is_named -->
3. Read what setup printed. It checks the tools (on macOS, in a terminal, installing what is missing after one `y`),
   says `later` for `gh` or its login when only pull requests still need it, installs Herdwright's git guard hooks in this
   clone, and settles the runtime: one that is installed, never one that is not. With neither installed it asks, in a terminal on macOS,
   which one to install; with both it asks which one you use; outside a terminal it tells you to run
   `bin/hw-setup --runtime claude|opencode`. Do what it lists as `left for you` (`opencode auth login`)
   and run it again; a run with nothing missing asks nothing, and run again it changes nothing. A `herdwright` that setup did
   not write, or one that opens another checkout still there, is named and left as it is.
   <!-- test: test_hw_setup.py::SetupCase.test_with_no_runtime_it_asks_which_to_install_installs_it_and_logs_opencode_in; test_hw_setup.py::SetupCase.test_a_first_run_without_gh_installs_neither_it_nor_homebrew_and_logs_in_to_nothing; test_hw_setup.py::SetupCase.test_a_complete_machine_in_a_terminal_asks_nothing_and_installs_nothing; test_hw_setup.py::SetupCase.test_homebrew_is_not_installed_when_nothing_needs_it; test_hw_setup.py::SetupCase.test_a_complete_machine_passes_and_gets_the_guard_hooks; test_hw_setup.py::SetupCase.test_with_both_runtimes_installed_it_asks_in_a_terminal_which_one_and_stores_the_answer; test_hw_setup.py::SetupCase.test_with_both_runtimes_and_no_answer_nothing_is_chosen_and_the_run_fails_until_one_is_named; test_hw_setup.py::SetupCase.test_running_it_again_changes_nothing -->
4. Run `herdwright`, or `bin/hw open` in the checkout (`bin/hw-setup --start` ends with it): it starts herdr's server if none runs, opens a workspace for
   the Herdwright folder, starts the coordinator there with a first message and attaches; inside herdr it runs it in your
   pane. Or do it yourself: run `herdr` in a terminal. In its pane, go to the Herdwright folder (`cd ~/herdwright`) and start the
   coordinator: `claude` on Claude Code, `bin/hw coordinator` on OpenCode. To give it a workspace of its own instead,
   run `herdr workspace create --cwd ~/herdwright --label herdwright` from any herdr pane and switch to it.
   <!-- steps; test_hw_setup.py::SetupCase.test_setup_makes_a_herdwright_command_that_opens_this_checkout_from_anywhere; test_hw_setup.py::SetupCase.test_running_setup_again_leaves_the_herdwright_command_as_it_was; test_hw_setup.py::SetupCase.test_a_herdwright_that_is_not_ours_is_named_and_left_alone; test_hw_setup.py::SetupCase.test_another_checkouts_command_stays_until_that_checkout_is_gone; test_hw_setup.py::SetupCase.test_a_later_terminal_finds_herdwright -->
   <!-- test: test_hw_coordinator.py::OpenHerdwrightTests.test_with_the_server_stopped_or_running_it_opens_a_workspace_types_the_coordinator_in_and_attaches; test_hw_coordinator.py::OpenHerdwrightTests.test_from_inside_a_herdr_pane_the_coordinator_runs_in_that_pane; test_hw_coordinator.py::OpenHerdwrightTests.test_with_one_already_open_no_second_coordinator_starts; test_hw_setup.py::SetupCase.test_start_opens_herdwright_only_after_a_clean_run -->

   The first time `claude` starts in this folder it asks whether you trust it, and says it pre-approves the tool
   permissions in the folder's `.claude/settings.json`. "No, exit" is preselected and quits: choose "Yes, I trust
   this folder". Those settings are Herdwright's own: the coordinator's hooks (among them the guard described above)
   and the commands it may run without asking you each time (`bin/hw`, herdr's agent and read commands, and
   `git status|log|add|commit`, `gh pr list|view`).
   <!-- steps -->
5. Say hello (`bin/hw open` already has). On Claude Code a hook of the session's start has already run `bin/hw start`, which found no profile:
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
   <!-- test: test_e2e_loop.py::Watch.test_a_question_is_reported_once_until_acknowledged; test_e2e_loop.py::Relay.test_an_answer_is_relayed_verbatim_and_recorded_and_a_working_worker_is_not_interrupted; test_hw_assign.py::FourStepTests.test_the_build_of_a_small_task_starts_without_a_plan_session_and_writes_its_own_plan; test_hw_assign.py::FourStepTests.test_a_build_waits_for_a_finished_plan_and_the_coordinators_check -->
5. When the worker reports done, the coordinator tells you what was done and how it was checked.
   <!-- test: test_e2e_loop.py::Watch.test_a_done_is_reported_once_and_the_session_closed -->
6. Ask "what is in progress?" at any time: the answer comes from the database (`bin/hw status`), not from the model's
   memory.
   <!-- test: test_hw.py::HwTests.test_brief_status_is_bounded_and_start_prints_a_digest; test_hw_assign.py::WatcherAndStartTests.test_the_digest_and_status_show_each_session_with_its_own_plan_and_hat -->

## The board

`bin/hw start` starts the board and prints its link, `board: http://127.0.0.1:8378/`. Open it in a browser: it reads
the database again every 3 s, so it shows each change without a reload. A second start reuses the board that runs, or replaces it when the code has changed since it started.
<!-- test: test_hw_board.py::BoardStartTests.test_start_starts_the_board_and_prints_its_link; test_hw_board.py::BoardStartTests.test_a_second_start_reuses_the_running_board; test_hw_board.py::BoardStartTests.test_start_replaces_a_board_that_runs_older_code; test_hw_board.py::BoardServerTests.test_the_board_follows_each_write; test_hw_board.py::BoardPageTests.test_the_page_refreshes_its_data_on_a_timer; test_hw_board.py::BoardStartTests.test_a_change_of_the_boards_data_code_changes_its_fingerprint -->

- **Tokens per finished task**, in the top line: this week's and last week's figure, how many tasks each counts, and
  the target, 1.1M or less. The figure is the median, weighted by price: per task `input + 2×cache write + 0.05×cache
  read + 5×output`. A week is the ISO week of the task's last change. A task counts only when every one of its sessions
  has its tokens on record; a week with none says "no finished task".
  <!-- test: test_hw_board.py::WeeklyFigureTests.test_each_week_shows_the_median_weighted_tokens_of_its_finished_tasks_and_their_count; test_hw_board.py::WeeklyFigureTests.test_a_week_with_no_finished_task_says_so; test_hw_board.py::BoardPageTests.test_the_header_draws_the_weekly_figure -->
- **Needs input**, pinned across the top: open questions, tasks waiting on you, plans awaiting your approval (when
  plan approval is on), tasks ready for your review, with the PR's link, and an expired Claude login. `bin/hw status`, `bin/hw start` and
  `bin/hw next` show the same items: there is one list. `start` lists every question first; when the other items
  are many it shows the oldest and counts the rest.
  <!-- test: test_hw_board.py::OneListTests.test_status_start_next_and_board_name_the_same_items; test_hw_board.py::OneListTests.test_start_never_drops_a_question; test_hw_board.py::OneListTests.test_every_list_says_nothing_waits -->
  <!-- test: test_hw_board.py::BoardColumnTests.test_a_task_with_an_open_question_needs_input_and_keeps_its_stage; test_hw_board.py::BoardColumnTests.test_a_task_waiting_on_the_user_needs_input; test_hw_board.py::BoardColumnTests.test_a_general_question_needs_input; test_hw_board.py::BoardColumnTests.test_a_plan_awaiting_approval_needs_input_until_approved; test_hw_board.py::BoardColumnTests.test_a_checked_plan_needs_no_input_when_approval_is_off; test_hw_board.py::BoardColumnTests.test_a_task_with_an_open_pr_needs_input_as_ready_for_review; test_hw_board.py::BoardColumnTests.test_a_task_whose_done_summary_named_its_pr_needs_input_as_ready_for_review -->
- **A new question from a worker is held for two minutes** (2 to 3, as the time is kept to the minute), so that one
  the coordinator answers itself never reaches you. Everything else is listed at once.
  <!-- test: test_hw_board.py::HoldTests.test_a_new_worker_question_is_left_out_of_every_list_for_two_minutes; test_hw_board.py::HoldTests.test_a_question_answered_within_two_minutes_never_shows; test_hw_board.py::HoldTests.test_everything_but_a_new_worker_question_shows_at_once -->
- **Each new item on that list, the expired login aside, notifies you once**, with sound, through herdr, when a command writes it or the watcher
  next looks. It says `<assistant name> needs you` with the question, or the task's title, and no ids. A restarted
  watcher does not repeat it. To see it, set `[ui.toast] delivery = "system"` in herdr's config and let your system show
  herdr's notifications. One herdr does not show is not tried again; the item stays on the list.
  <!-- test: test_hw_board.py::NotifyTests.test_each_new_item_notifies_once; test_hw_board.py::NotifyTests.test_an_item_that_left_and_came_back_notifies_again; test_hw_board.py::NotifyTests.test_a_command_survives_a_missing_herdr; test_hw_board.py::HoldTests.test_a_new_worker_question_notifies_only_after_two_minutes; test_hw_assign.py::FourStepTests.test_plan_check_notifies_of_a_plan_to_approve; test_e2e_wake.py::Wake.test_a_question_notifies_once_across_a_watcher_restart; test_e2e_loop.py::Watch.test_a_workers_question_notifies_once; test_e2e_watcher.py::ClaudeWatcher.test_an_expired_login_waits_on_the_user_without_a_notification -->
- **An idle task says so.** While no worker of it runs, its card and its line in `status` say "waiting", with why
  where that is known: your approval, your answer, your review or a free slot. A done task shows the first sentence of
  its saved result.
  <!-- test: test_hw_board.py::WaitingTests.test_an_idle_task_says_waiting_and_why; test_hw_board.py::WaitingTests.test_an_idle_task_with_no_known_reason_says_only_waiting; test_hw_board.py::WaitingTests.test_a_task_with_a_running_worker_does_not_say_waiting; test_hw_board.py::WaitingTests.test_a_held_answer_says_waiting_for_a_free_slot; test_hw_board.py::ResultTests.test_a_finished_task_shows_its_builds_first_sentence; test_hw_board.py::ResultTests.test_a_finished_task_without_a_build_shows_its_latest_done; test_hw_board.py::ResultTests.test_a_finished_task_with_no_result_shows_only_its_title; test_hw_board.py::BoardPageTests.test_the_page_draws_a_cards_result -->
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
  start; the latest one moved starts first. `bin/hw queue drop <T> [hat=]` drops one hat's (for every build of the task) so it never starts.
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
  folder when its recorded id is another session's. A session adopted by an earlier version takes herdr's id as it is.
  <!-- test: test_hw_history.py::IndexTests.test_a_session_is_counted_from_the_transcript_that_names_it; test_hw_history.py::IndexTests.test_a_transcript_naming_another_session_is_not_counted; test_hw_history.py::IndexTests.test_a_gone_recorded_transcript_is_replaced_by_the_named_one; test_hw_history.py::IndexTests.test_sessions_in_one_worktree_each_get_their_own_transcript; test_hw_history.py::IndexTests.test_a_nested_session_in_the_worktrees_own_folder_is_replaced_by_the_named_transcript; test_hw_history.py::IndexTests.test_a_repaired_session_is_reused_when_nothing_changed; test_hw_tokens.py::SessionIdTests.test_a_nested_sessions_id_does_not_replace_the_recorded_one; test_hw_tokens.py::SessionIdTests.test_only_a_transcript_naming_the_session_is_recorded; test_hw_tokens.py::SessionIdTests.test_an_id_is_recorded_once_its_transcript_names_the_session; test_hw_tokens.py::SessionIdTests.test_an_external_sessions_reported_id_is_recorded_as_today; test_hw_assign.py::SpawnTests.test_the_first_prompt_names_the_session_in_the_words_the_history_reader_matches -->
- **Expected tokens**: when a task's first session starts, Herdwright tells you the range past tasks of its size took
  (the middle half of the done tasks whose every session was counted, from at least 5 of them), or says plainly there
  is no history yet or the task has no size. `bin/hw task show T<id>` shows the task's total.
  <!-- test: test_hw_expected_tokens.py::ExpectedTokensTests.test_first_spawn_shows_the_range_of_past_tasks_of_its_size; test_hw_expected_tokens.py::ExpectedTokensTests.test_too_few_past_tasks_says_no_history_yet; test_hw_expected_tokens.py::ExpectedTokensTests.test_only_done_fully_counted_tasks_make_the_range; test_hw_expected_tokens.py::ExpectedTokensTests.test_a_task_without_a_size_gets_no_range; test_hw_expected_tokens.py::ExpectedTokensTests.test_a_later_session_prints_no_range; test_hw_ready.py::FinishedTaskTests.test_task_show_counts_the_tokens_afresh -->
- **The coordinator's own use** is reported apart, on a `Coordinator:` line in `status` (today, and since records
  began), and is in no task's figure: one coordinator session serves every task at once. Each session that takes the
  lock is recorded for this, so the count starts from the first start after this feature.
  <!-- test: test_hw_tokens.py::TokenTests.test_status_shows_the_coordinators_use_apart; test_hw_tokens.py::TokenTests.test_acquiring_the_lock_records_the_coordinator_session_once; test_hw_tokens.py::TokenTests.test_worker_sessions_are_not_coordinator_use -->
- **A worker's context is compacted in place.** At 200,000 tokens each worker, of every step, is compacted by its own
  agent's auto-compaction, between two model steps of its turn: no tool call is cut, background runs survive, its rules
  and guards stay, and it carries on. The message it gets then asks it first to read its brief and plan again, and
  then holds the number of ticked steps and the open step lines, as the plan file has them at that moment (each cut to
  150 characters). The whole message is cut at 8,000 characters, with a line that says the plan file holds the rest, so
  it arrives whole on both agents. Reading is asked, not forced, and on OpenCode the message can arrive one model step late. An OpenCode sub-agent gets no such message. The size is `"worker_compact_tokens"` in
  `config/settings.json`: 67000 at least, `"off"` (in any letter case) for none of Herdwright's (the agent's own default
  applies); anything else that is not a number means 200000. Claude Code compacts below the size on a model whose window
  is smaller (at 167,000 on a 200,000 window), and OpenCode keeps its own default on a model that takes no more than the
  size. A repository's own `opencode.json` with `compaction.auto` false switches its OpenCode workers' compaction off.
  <!-- test: test_hw_compaction.py::KitTests.test_a_claude_worker_of_every_hat_starts_with_the_window_and_the_reread_hook; test_hw_compaction.py::OpenCodeKitTests.test_the_buffer_is_the_models_window_less_the_size; test_hw_compaction.py::OpenCodeKitTests.test_a_small_or_unknown_model_keeps_opencodes_default; test_hw_compaction.py::LevelTests.test_the_size_is_the_default_the_profiles_number_the_floor_or_off; test_hw_compaction.py::LevelTests.test_a_value_that_is_no_size_is_the_default_and_off_is_off_in_any_case; test_hw_compaction.py::RereadTests.test_the_message_asks_first_and_carries_the_open_steps_as_the_file_has_them_then; test_hw_compaction.py::RereadTests.test_a_long_plan_is_cut_at_8000_characters_on_both_agents; test_hw_compaction.py::RereadTests.test_a_missing_plan_leaves_the_rest_of_the_message -->
  <!-- note: what the installed agents do at the size is checked by tests/test_compaction_real.py, switched on by hand; a
       Claude Code model with a 200,000 window compacting at 167,000 is Claude Code's behaviour, not tested, nor is
       the repository's compaction.auto false, which OpenCode decides; a sub-agent getting no message is checked there -->
- **A compaction that does not work is told once.** A worker whose context is still 25,000 tokens or more past the size
  wakes the coordinator with one line; an OpenCode compaction that fails ends the worker's turn and is reported as
  `blocked`, which the coordinator reads. Three cases are not told: a compaction that fails in Claude Code
  on a 200,000 window, whose context cannot get that far past the size; Claude Code's "Autocompact is thrashing" stop,
  which ends the worker's turn with its context read as 0; and OpenCode compacting at every step when what is left after
  it lies between the size and 25,000 past it.
  <!-- test: test_hw_compaction.py::WatcherTests.test_a_session_still_past_the_size_is_reported_once; test_hw_compaction.py::WatcherTests.test_under_the_size_off_or_external_nothing_is_said; test_hw_compaction.py::WatcherTests.test_the_figures_are_refreshed_while_any_session_runs_and_the_size_is_on; test_hw_history.py::ContextTests.test_context_is_the_last_call_of_the_own_transcript; test_hw_history.py::ContextTests.test_opencode_context_is_its_last_assistant_row -->
  <!-- note: the thrashing stop is Claude Code's behaviour, seen with 2.1.355 on a fake model server, not tested -->

## What the guards are, and what they are not

A guard is a check before each tool call and each plain shell command. It stops a session doing by mistake what its
role does not allow: a worker what its hat denies, the coordinator a change in a project repository. A command run
through Claude Code's Monitor tool is checked like one in its shell; a Monitor call that opens a WebSocket runs no
command, so there is nothing to check. Not checked: Claude Code's PowerShell tool, where it is switched on.
No session may run GitHub's merge command (gh pr merge), the coordinator included: you merge pull requests. Only that
command is refused: a merge through `gh api` or a `gh` alias is not caught, nor is a build's inside `bash -c`, `eval` or
`find -exec`.
<!-- test: test_hw_deny.py::HookScriptTests.test_exit_2_with_the_reason_on_stderr_for_a_denied_call; test_hw_pretool.py::PretoolTests.test_only_the_lock_holder_is_constrained; test_hw_deny.py::DecideTests.test_a_monitor_command_is_checked_like_a_shell_command; test_hw_pretool.py::PretoolTests.test_a_monitor_command_is_checked_like_a_shell_command; test_hw_deny.py::DecideTests.test_nobody_may_merge_a_pull_request; test_hw_pretool.py::PretoolTests.test_nobody_may_merge_a_pull_request -->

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
edits (build) is not held to the grammar: its command lines are read as far as they can be, and only one that cannot be
read at all (an unclosed quote, `$(` or `${`; `$'...'` holding `\'` reads as one) is refused. A hat that denies no path
(build) may write where the shell expands (`touch $OUT/x`). A hat whose `capabilities.json` cannot be read refuses every
call.
<!-- test: test_hwshell.py::GrammarTests.test_every_construct_outside_the_grammar_is_refused_and_named; test_hwshell.py::GrammarTests.test_no_line_built_from_a_refused_construct_is_read; test_hwshell.py::GrammarTests.test_a_wrapper_takes_only_the_options_the_guard_knows; test_hw_pretool.py::PretoolTests.test_what_the_guard_cannot_read_with_certainty_is_refused; test_hw_pretool.py::PretoolTests.test_no_line_built_from_a_refused_construct_is_allowed; test_hw_pretool.py::PretoolTests.test_a_here_document_is_refused_and_its_text_goes_in_quotes; test_hw_pretool.py::PretoolTests.test_cd; test_hw_pretool.py::PretoolTests.test_on_a_real_shell_every_refused_route_reaches_the_project_repo; test_hw_deny.py::DecideTests.test_a_read_only_hat_is_refused_what_cannot_be_read_with_certainty; test_hw_deny.py::DecideTests.test_a_cd_is_followed_only_as_cd_and_and_at_the_head_of_the_line_into_a_folder_that_is_there; test_hwshell.py::GrammarTests.test_a_sed_script_that_may_write_a_file_or_run_a_program_is_refused_and_the_plain_forms_pass; test_hw_deny.py::DecideTests.test_no_line_built_from_a_refused_construct_passes_a_read_only_hat; test_hw_deny.py::DecideTests.test_a_hat_that_edits_is_not_held_to_the_grammar; test_hw_deny.py::DecideTests.test_a_hat_that_edits_is_refused_a_line_that_cannot_be_read; test_hw_deny.py::DecideTests.test_a_hat_that_denies_no_path_may_write_where_the_shell_expands; test_hw_deny.py::HookScriptTests.test_a_hat_file_that_cannot_be_parsed_denies -->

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

**A guard that fails refuses.** On Claude Code a guard that crashes, hangs (it ends itself after 8 s) or cannot run
refuses the call, and says so. To let calls through while a guard is broken, run this yourself, in your own terminal:
`touch ~/.herdwright-allow-failed-guard`. It lasts an hour and lets through only calls whose check failed: a working
guard still refuses what it refuses, among it every session's file edit of that file and every command line that names
it, reading it included. So a session cannot write the file's name in a commit message or a report command either. The
limits: a script a session runs can create the file; a command that hides the name (puts it together from variables,
say) can get past; and a pattern that matches the name can refresh an old file left behind, so delete the file once the
guard is mended. OpenCode has no such way: there a failed guard refuses until it is mended.
<!-- test: test_hw_deny.py::HookScriptTests.test_a_guard_that_fails_refuses_and_says_the_way_out; test_hw_deny.py::HookScriptTests.test_the_way_out_lets_only_failed_checks_through_for_an_hour; test_hw_deny.py::HookScriptTests.test_the_claude_code_guard_hooks_block_on_failure; test_hw_deny.py::DecideTests.test_no_hat_may_create_the_guard_switch_by_a_command; test_hw_deny.py::DecideTests.test_no_hat_may_write_the_guard_switch_with_a_file_tool; test_hw_pretool.py::PretoolTests.test_the_coordinator_may_not_create_the_guard_switch; test_hw_pretool.py::HookTests.test_a_payload_the_coordinator_guard_cannot_read_is_not_allowed -->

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

- **The watcher is run by hooks and `start`, not by the model.** One long-lived watcher runs outside the
  coordinator's session, under a small keeper that starts it again when it dies, when its code changes and for a new
  coordinator session; `start` and every hook of the coordinator start whichever of the two is missing. Neither ever
  writes the profile lock: when the coordinator's pane runs a session that did not take it, both end. A hook at the
  end of each turn waits for the watcher's next event, which costs no model turn, and wakes the coordinator with it;
  the same hook retires the events the turn that ended had in front of it, so the coordinator acknowledges none by
  hand. The coordinator may not start a watcher itself: only when a second hook refuses the end of a turn that would
  leave tracked sessions without one does it start one, once, in the background (`bin/hw watch --once`); the same
  holds through the Monitor tool.
  <!-- test: test_e2e_watcher.py::ClaudeWatcher.test_session_start_and_a_turn_end_leave_a_detached_watcher; test_e2e_watcher.py::ClaudeWatcher.test_a_killed_watcher_comes_back_by_itself; test_e2e_watcher.py::ClaudeWatcher.test_any_hook_of_the_holder_restarts_what_is_missing; test_e2e_watcher.py::ClaudeWatcher.test_a_new_holder_replaces_the_earlier_holders_watcher; test_e2e_watcher.py::ClaudeWatcher.test_a_new_session_in_the_same_pane_gets_a_watcher_of_its_own; test_e2e_watcher.py::ClaudeWatcher.test_a_changed_program_restarts_the_watcher; test_e2e_watcher.py::ClaudeWatcher.test_a_waiting_hook_wakes_and_types_nothing; test_e2e_watcher.py::ClaudeWatcher.test_a_session_that_never_took_the_lock_is_not_handed_it; test_e2e_watcher.py::ClaudeWatcher.test_a_compaction_keeps_the_lock_and_the_watcher; test_hw.py::HwTests.test_arm_hook_wakes_only_on_events_and_only_when_it_may; test_hw.py::HwTests.test_stop_guard_blocks_a_blind_turn_end_once; test_hw.py::HwTests.test_an_event_is_retired_when_the_turn_it_was_shown_to_ends; test_hw_pretool.py::PretoolTests.test_the_coordinator_does_not_arm_the_watcher_the_stop_hook_arms; test_hw_pretool.py::PretoolTests.test_the_coordinator_arms_the_watcher_when_the_stop_guard_asks -->
- **With no hook waiting, the wake is typed into the coordinator's pane.** A turn that died (the computer slept, an API
  error) runs no hook. The watcher then types the event into the coordinator's herdr pane, only once it has been idle
  30 seconds with an empty input box; unsent text or an open dialog is never typed over, and after 15 minutes of that
  you are notified, once; a notification herdr does not show, as with no client attached, is asked for again. A wake
  that was delivered is typed once more, under the same rules, when 5 minutes later no turn
  has ended since: the turn it woke died. A coordinator outside herdr is not typed into. This, and the restarts above against the installed
  `claude`, is checked by `tests/smoke_watcher.py`, which is not part of the default test run because it needs a live
  herdr and starts model turns: `cd tests && python3 -B -m unittest -v smoke_watcher`.
  <!-- test: test_e2e_watcher.py::ClaudeWatcher.test_with_no_hook_waiting_the_wake_is_typed_into_the_pane; test_e2e_watcher.py::ClaudeWatcher.test_unsent_text_or_a_dialog_is_never_typed_over; test_e2e_watcher.py::ClaudeWatcher.test_nothing_is_typed_into_a_working_coordinator; test_hw_standing.py::StandingTests.test_only_an_empty_input_box_may_be_typed_into; test_hw_standing.py::StandingTests.test_a_box_held_for_15_minutes_notifies_once; test_hw_standing.py::StandingTests.test_a_notification_herdr_did_not_show_is_asked_again; test_e2e_watcher.py::ClaudeWatcher.test_a_wake_to_a_turn_that_died_is_typed_again_once; test_hw_standing.py::StandingTests.test_a_wake_no_turn_has_ended_after_is_typed_again_once -->
  <!-- smoke: smoke_watcher.py::WatcherSmoke.test_the_watcher_of_a_real_coordinator -->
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
  sub-agents. To give workers one of the seven back, take its name out of `TOOLS_OFF` in `bin/lib/hwclaude.py` (`Skill`
  only together with `Workflow`: alone it makes the start larger). Measured on 2026-12-16 in a Herdwright worktree
  with Claude Code 2.1.348, a worker's first call was about 30,700 tokens for a plan session, 32,900 build, 28,100
  review, 31,400 qa and 25,300 analyst, each about 25,800 to 28,600 less than before; your figures depend on your
  repository's instructions and your connectors.
  <!-- test: test_hw_assign.py::SpawnTests.test_the_first_prompt_of_a_claude_worker_does_not_name_the_rules_file; test_hw_assign.py::RenderedPolicyTests.test_a_tool_the_rules_forbid_is_not_offered; test_hw_assign.py::RenderedPolicyTests.test_the_five_unused_built_in_tools_are_not_offered; test_hw_assign.py::RenderedPolicyTests.test_the_skill_list_is_off_for_every_hat; test_hw_assign.py::SpawnTests.test_a_worker_is_told_the_repos_own_skills_by_name; test_hw_worker_skills.py::ListedAndShownTests.test_skill_list_and_show_print_each_one; test_hw_worker_rules.py::ReachTests.test_fanning_out_names_sub_agents_only -->
- **A connector is on only for the hats or repositories you name.** `worker.connectors` in your profile's `config/settings.json` maps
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
- **A connector can be off in the repositories you name.** In place of the list of hats, give
  `{"hats": [...], "not_in": [...]}`, either key on its own too: `not_in` lists repositories, by their names in
  `config/projects.json`, whose workers start without the connector.
  <!-- test: test_hw_assign.py::RepoScopeTests.test_a_connector_is_off_in_the_repositories_the_profile_names -->
- **A section of your `rules.md` can be left out.** On the lines after its `## ` heading, `<!-- hats: build qa -->`
  gives it to those hats only and `<!-- not in: api web -->` keeps it from workers on those repositories, in either
  order, on Claude Code and OpenCode alike. Names are separated by spaces or commas. Workers never see the comments.
  <!-- test: test_hw_worker_rules.py::ProfileScopeTests.test_a_scoped_section_reaches_only_its_hats; test_hw_worker_rules.py::ProfileScopeTests.test_the_marker_that_keeps_a_section_out_of_a_repository_never_reaches_a_worker; test_hw_worker_rules.py::ProfileScopeTests.test_the_two_scope_lines_work_in_either_order; test_hw_worker_rules.py::ProfileScopeTests.test_scope_names_may_be_separated_by_commas; test_hw_assign.py::RepoScopeTests.test_a_rules_section_stays_out_of_the_repositories_it_names -->
- **What the coordinator hands to you to run.** Its guard lets it write in Herdwright's folder, your profile and the
  temp directory only, and run nothing but git reads in your project repositories; changing a project is a worker's
  job. Two things follow that it cannot do and gives you as a command to type yourself (with `!` in its prompt):
  making a folder somewhere else, for example a worktree root that is not there yet (the first worker's start makes
  it), and deleting a task's branch after its merge (`git branch -d`). A merged branch stays until you delete it.
  <!-- test: test_hw_pretool.py::PretoolTests.test_file_writers; test_hw_pretool.py::PretoolTests.test_only_git_reads_run_in_a_project_repo -->
  <!-- note: that it hands these two to the user, and that a merged branch stays, was observed in the install test -->
- **What needs you, one at a time.** Ask what needs you and the coordinator brings the oldest item (`bin/hw next`): a
  question, a plan to approve (its file's path and "Problem" section) with its task's open questions, or a PR with its
  link. Your answer goes back verbatim.
  <!-- test: test_hw.py::HwTests.test_next_brings_the_oldest_question_as_a_block; test_hw.py::HwTests.test_next_brings_a_plan_with_its_open_questions_and_its_problem; test_hw.py::HwTests.test_next_brings_a_plan_without_a_problem_section_by_its_path; test_hw.py::HwTests.test_next_brings_a_pr_with_its_link; test_hw.py::HwTests.test_next_says_when_nothing_needs_you -->
- **The coordinator's conversation is yours to manage.** Herdwright neither compacts it nor reminds you to. A session's
  start after a compaction names every open thread again: questions, plans awaiting your approval, spawns waiting for a
  slot.
  <!-- test: test_hw_coordinator.py::StartTests.test_the_start_after_a_compaction_names_every_open_thread; test_hw.py::HwTests.test_a_turn_start_never_tells_the_coordinator_its_context_size -->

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
- What you say to the coordinator is remembered there too. OpenCode has no hook that keeps a turn, so
  `bin/hw coordinator` marks its session and the next `start` reads your turns and the replies from OpenCode's database,
  without the startup check and the watcher's wakes, and folds them with `opencode run` on the coordinator's model and
  variant: every tool denied, the session stored archived. Not kept: a session you open yourself inside the TUI. A
  compacted session is not pointed back to its conversation. On either agent, a fold that fails loses nothing and is
  named at the next `start`. A wake that arrives while a turn is running is answered within that turn (seen on OpenCode
  v2.2.7); memory keeps the turn's reply, with anything said after the wake below it.
  <!-- test: test_memory.py::ServedConversationTests.test_the_next_start_folds_the_earlier_conversation; test_memory.py::ServedConversationTests.test_a_wake_at_any_moment_keeps_the_reply_to_the_user; test_memory.py::FoldAgentTests.test_a_fold_on_opencode_runs_opencode_and_never_claude_code; test_memory.py::FoldThatCannotRunTests.test_a_fold_that_cannot_run_is_said_once_at_the_next_start; test_hw_coordinator.py::OpenTests.test_opening_the_coordinator_marks_its_session_to_be_remembered -->
- OpenCode has no hook that runs when a turn ends, so the watcher itself wakes the coordinator. It is started by
  `start`, and if it died, again by its keeper, or by `start` and by `spawn`. For each event that needs the coordinator it prompts the
  coordinator's session through its server and keeps the id of the admitted message as a receipt; when that call fails
  it types the prompt into the coordinator's herdr pane. The coordinator retires each event it handled with
  `bin/hw ack E<id>`; an event left un-acked is sent again, three times at most. The
  watcher ends when the coordinator loses the profile lock, its pane runs another session or its server stops.
  <!-- test: test_e2e_wake.py::Wake.test_an_idle_coordinator_is_woken_through_its_server_and_the_receipt_is_kept; test_e2e_wake.py::Wake.test_when_the_server_refuses_the_wake_is_typed_into_the_pane; test_e2e_wake.py::Wake.test_an_event_left_unacked_wakes_again_three_times_at_most; test_e2e_wake.py::Wake.test_one_watcher_per_profile; test_e2e_wake.py::Wake.test_the_watcher_stops_when_its_coordinator_loses_the_lock; test_e2e_wake.py::Wake.test_the_watcher_ends_with_the_coordinators_server; test_e2e_wake.py::Hold.test_a_watcher_that_died_is_started_again_by_start_and_spawn; test_e2e_wake.py::Hold.test_the_guard_of_a_tool_call_leaves_no_keeper_that_blocks_start -->
- Not covered: a watcher and its keeper both killed while the coordinator is idle stay down until the next `start` or
  `spawn`. An
  OpenCode worker has no turn-end guard: the watcher reports a worker that says done with an incomplete plan.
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
| `bin/hw-setup` | Prerequisite check and, on macOS, install; GitHub login (`--github`); git guard hooks (`hooks/`), runtime |
| `bin/hw-guard-check` | Runs a guard for Claude Code's hooks, so that one that fails refuses |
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

Your profile holds `profile.md`, `rules.md` (your rules for workers), `lessons.md`, `knowledge/`, `config/`, `briefs/`
and `db/`. git keeps nothing in `db/` (`db/.gitignore`, written by `bin/hw`), so a backup of the profile
branch does not hold your tasks; the daily copies stay on this computer. `bin/hw` reads `profile/` by default; set `HW_PROFILE_DIR` to point it at another profile, for
example a throwaway one for testing.
<!-- test: test_hw_setup.py::SetupCase.test_a_profile_kept_elsewhere_is_found_through_its_variable -->

In `config/settings.json`: `runtime` (`claude` or `opencode`), `guard` (protected branches, commit format, public remotes) and
`worker.deny_tools`, the tool names workers may not call, and `worker.connectors`, the connectors only some hats or repositories
start with ("On Claude Code"). Replace the template's list with your own connectors' write tools.
<!-- test: test_hw_coordinator.py::RuntimeTests.test_one_key_names_the_runtime_and_another_value_is_refused; test_hw_guard.py::HookTests.test_profile_settings_drive_branches_and_format; test_hw_assign.py::RenderedPolicyTests.test_claude_settings_deny_the_tools_the_profile_names -->

## Tests

`cd tests && python3 -B run_parallel.py` runs everything except the OpenCode smoke run. The tests use fakes of
herdr, the runtimes and `gh` (`tests/fakes/`) and a throwaway profile: they need no account and start no model.
<!-- test: test_e2e_fakes.py::Herdr.test_a_started_agent_is_listed_with_its_pane_session_and_launch_flags; test_e2e_fakes.py::Gh.test_only_a_listed_pull_request_can_be_read -->

It runs each test class in its own process, 5 at a time, slowest first, and exits non-zero, with each failing class's
output in full, when any test fails or a module does not import. 5 takes about 7 min (405 s measured at a load of 14 to 22; runs have taken 378 to 534 s); at 6 the
tests that wait on a real shell or a background process are starved and time out. To run one module or class, or the whole suite in one
process, use `python3 -B -m unittest -v <module[.Class]>` or `python3 -B -m unittest discover -v`.
<!-- test: test_run_parallel.py::RunnerTests.test_a_failing_class_fails_the_run_and_its_failure_is_printed; test_run_parallel.py::RunnerTests.test_a_module_that_fails_to_import_fails_the_run -->

A class still running after 900 s (`--limit`) fails the run by name, with what it had printed: the processes its run
started are stopped, no others, and its slot is freed. A macOS system program (`/bin/sh`, `/bin/sleep`) whose parent
had already ended is not found and stays alive.
<!-- test: test_run_parallel.py::RunnerTests.test_a_class_past_the_time_limit_fails_by_name_and_only_its_processes_are_stopped -->

Several runs can run at once: they share the machine's class slots, 5 by default (`--jobs`), so together they run no
more classes at a time than one run alone. A run whose slots are all held prints `waiting for one of the 5 class
slots: other test runs hold them` and takes the next one that frees. A killed run frees its slots at once, a left-over
slot file does not hold one, and a lone run does not wait. The slots are `herdwright-test-run.slot.0` and on in the
temp folder; `HW_TEST_RUN_SLOT` names another base path.
<!-- test: test_run_parallel.py::QueueTests.test_a_second_run_runs_its_classes_while_the_first_still_holds_one; test_run_parallel.py::QueueTests.test_runs_together_never_run_more_classes_than_the_slots; test_run_parallel.py::QueueTests.test_a_run_whose_holder_was_killed_does_not_block_the_next; test_run_parallel.py::QueueTests.test_a_left_over_slot_file_does_not_make_a_run_wait; test_run_parallel.py::QueueTests.test_a_lone_run_does_not_wait -->

A pass counts once. In a Herdwright checkout's `tests/`, a run of a clean checkout in which every class passed is
recorded in the profile's database, with the session that ran it. While that record stands, another run
of the same code runs nothing and names the run it relies on; `--rerun` runs anyway, and a failed run drops the record.
A second run of code that is being run waits for it.
<!-- test: test_run_parallel.py::SuiteRecordTests.test_a_second_run_on_the_same_commit_runs_nothing_and_names_the_run_it_relies_on; test_run_parallel.py::SuiteRecordTests.test_rerun_runs_anyway_and_a_failed_rerun_drops_the_record; test_run_parallel.py::SuiteRecordTests.test_a_second_run_of_the_same_code_waits_and_reuses_it; test_run_parallel.py::SuiteRecordTests.test_a_change_to_code_or_to_a_test_runs_again -->

The same code leaves out `profile/` and the plan files (`.md` and `.png` under `ai-workspace/changes/`). Two checks of
the suite read such files. The scan of plan files for secrets is made on the lines added since the run, at a reuse and
at a merge. The check of the first-run rules against `profile/config/public-deny-list.txt` waits for the next full run.
<!-- test: test_run_parallel.py::SuiteRecordTests.test_a_commit_of_only_plan_files_or_the_profile_reuses_the_pass; test_run_parallel.py::SuiteRecordTests.test_a_reuse_refuses_a_secret_added_to_a_plan_file; test_hw_gates.py::MergeGateTests.test_a_secret_added_to_a_plan_file_is_refused -->

Nothing is recorded, and the run says why, when the checkout has uncommitted or untracked files, the code changed while
the tests ran, or there is no profile folder. A killed run records nothing.
<!-- test: test_run_parallel.py::SuiteRecordTests.test_uncommitted_and_untracked_changes_run_and_record_nothing; test_run_parallel.py::SuiteRecordTests.test_code_that_changes_during_the_run_records_nothing; test_run_parallel.py::SuiteRecordTests.test_without_a_profile_folder_nothing_is_recorded; test_run_parallel.py::SuiteRecordTests.test_a_killed_run_records_nothing; test_run_parallel.py::SuiteRecordTests.test_a_failed_run_records_nothing -->

A run does not reuse a pass made with other versions of Python, the system, git, Node, herdr, bash or zsh, or with `claude` there
then and not now. Claude Code's own version does not count, and neither does whether it is signed in. A merge or PR
gate compares the code only and names any other tool.
<!-- test: test_run_parallel.py::SuiteRecordTests.test_another_tool_version_runs_again_and_names_the_tool; test_run_parallel.py::SuiteRecordTests.test_a_claude_update_reuses_the_pass; test_hw_gates.py::MergeGateTests.test_a_record_made_with_other_tools_is_accepted_and_the_gate_names_them -->

The record is a file: whoever can write to the profile can write or change one by hand, and the gates trust it.
<!-- note: a stated limit; no guard closes it -->

`tests/test_real_claude.py` runs the real `claude` in a scratch folder when it is logged in, and is skipped, with its
reason, otherwise.
<!-- test: test_real_claude.py::RealClaudeCode.test_claude_runs_the_session_start_hook_and_starts_on_the_saved_model; test_real_claude.py::RealClaudeCode.test_an_async_rewake_stop_hook_wakes_the_idle_session -->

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
  profile branch.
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

- **The hand-over is gone (December 2026).** A build is no longer replaced by a fresh one when its context grows: every
  worker is compacted in place. `hw-employee handover` is refused. `handover_tokens` and `coordinator_compact_tokens`
  are ignored and left where they are, as are old hand-over notes and events. A build that had handed over and was not
  yet replaced: close it with `bin/hw close S<n> keep-worktree` and spawn it again. Workers started before the upgrade
  have no size set; the coordinator is told when one passes it. You are no longer asked to type `/compact`.
  <!-- test: test_hw_compaction.py::RemovedTests.test_only_the_upgrade_note_names_the_hand_over; test_hw_compaction.py::OldProfileTests.test_a_profile_from_the_hand_over_opens_and_keeps_its_data -->
- **Teammates and levels are gone (December 2026).** Every worker is a plain worker, named by its step and task
  (`build-t12`), and `max sessions` alone limits how many run; with none set there is no limit
  (`bin/hw configure --max-sessions <n>`). `bin/hw team`, `bin/hw chat`, `hw-employee say|chat`, `spawn teammate=`,
  `configure --level` and `configure --team-mode` are refused. Straight after the upgrade, levels and a teammate's own
  model and effort are no longer read: each step runs on its own choice (`steps.<step>` in `config/claude.json`, on
  OpenCode `config/opencode.json`), else on what holds for every session. With nothing set, Claude Code runs its own
  default and OpenCode starts no worker until you set a model with `bin/hw configure --model`. Your team files and
  settings stay where they are, unread; team tables are dropped as said below. To keep what your teammates learned, ask your coordinator once: "In the
  profile, read `team/*/learnings.md`, `team/*/learnings.folding`, `team/*/memory/*.md` and the same files under
  `team/.archive/`. Merge what still holds into `knowledge/repos/<repo>.md`, doubles merged. Change nothing under
  `team/`. Show me the diff before you commit."
  <!-- test: test_terminal_only.py::NoTeamMode.test_a_team_user_learns_what_runs_now_and_how_to_keep_the_notes; test_terminal_only.py::NoTeamMode.test_the_team_and_chat_commands_are_unknown_and_nothing_names_them; test_e2e_loop.py::Upgraded.test_a_team_profile_starts_a_plain_worker_on_the_steps_model; test_hw_old_profiles.py::TeamDataKeptTests.test_every_read_command_runs_and_nothing_of_the_team_changes -->
- **The desktop app is gone (December 2026).** Herdwright runs from a terminal, with the board in your browser. If you
  used Herdwright.app: quit it before you update, then delete it. Update your Herdwright folder, run `bin/hw-setup`, run
  `herdr`, and in its pane `cd` into the folder and start `claude` (on OpenCode, `bin/hw coordinator`); the app started
  herdr for you, a terminal does not. `bin/hw start` prints the board's link. If it says another session holds the lock,
  tell it to take over. Your profile, tasks and settings need no change.
  <!-- test: test_terminal_only.py::NoDesktopApp.test_an_app_user_learns_what_to_do_instead -->

`git merge main` on your profile branch works with an older profile: columns and arguments of removed features are
migrated or refused, never silently used. The first attended `bin/hw start` drops the unused tables `employees`,
`queue`, `inbox`, `threads`, `thread_members`, `messages`, `receipts`, `msg_audit` and `team_chat_messages` from the task
database, after copying it to `.cache/db-backups/before-old-tables-<time>.db`, which no daily rotation deletes.
`profile/employees/` is unused too; delete it when you like.
<!-- test: test_e2e_upgrade.py::UpgradedProfile.test_the_old_message_tables_are_dropped_after_a_copy; test_hw.py::HwTests.test_schema_migrates_old_sessions; test_hw_assign.py::SpawnTests.test_the_arguments_of_removed_features_are_refused_not_ignored; test_hw_employee.py::DbTests.test_a_database_from_before_hats_lost_their_identities_keeps_working -->

- **Token caps are gone (December 2026).** `token_cap=` on a task and `configure --token-cap` are refused. A cap stored
  on a task and a `token_caps` setting are ignored and left where they are. Answering a cap question still open only
  records the answer: send that task's workers on with `bin/hw prompt`.
  <!-- test: test_e2e_upgrade.py::UpgradedProfile.test_the_cap_field_and_flag_are_refused; test_e2e_upgrade.py::UpgradedProfile.test_a_task_with_a_stored_cap_starts_a_worker; test_e2e_upgrade.py::UpgradedProfile.test_a_stored_cap_raises_no_question_and_no_stop_prompt; test_e2e_upgrade.py::UpgradedProfile.test_an_answer_reaches_a_worker_of_a_task_with_a_stored_cap; test_e2e_upgrade.py::UpgradedProfile.test_a_profile_that_holds_the_cap_setting_starts_and_keeps_it; test_e2e_upgrade.py::UpgradedProfile.test_an_open_cap_question_is_recorded_and_prompts_nobody -->
- **Records move into the database (December 2026).** A worker says everything with `hw-employee report`
  (done with its follow-ups and learnings, blocked, needs-decision, waiting), and those reports, what each closed session cost, the full-suite passes and the accepted
  `hw-crew` findings are in `db/hw.db`. The first `bin/hw` command imports the old files once and keeps them as
  `*.imported`; a session closed twice is counted once. Nothing a worker prints is read: one
  started before this is nudged once with the commands, and its `report done` without follow-ups and learnings is
  refused naming them. Upgrade when no worker is about to finish, and restart the coordinator after it.
  <!-- test: test_hw.py::OldRecordFilesTests.test_old_record_files_are_imported_and_renamed; test_hw.py::OldRecordFilesTests.test_only_the_unread_lines_of_sessions_not_closed_become_reports; test_hw.py::OldRecordFilesTests.test_a_file_that_cannot_be_read_is_kept_said_once_and_stops_nothing; test_e2e_wake.py::BeforeTheUpgrade.test_a_line_written_just_before_the_upgrade_is_acted_on_once; test_e2e_wake.py::BeforeTheUpgrade.test_an_old_worker_is_told_the_command_once; test_e2e_loop.py::Watch.test_a_printed_block_is_not_a_report_and_the_worker_is_nudged; test_e2e_loop.py::Reports.test_each_kind_of_report_is_acted_on_once -->
- **Your tasks leave git (December 2026).** The watcher's queue and memory moved into `db/hw.db`: the first command
  imports the old files, stops a watcher and a waiting turn-end hook of the old code (found with `lsof`) and keeps the
  files as `*.imported`. git no longer picks up
  `db/`, and seven daily copies are kept. A new profile needs nothing. A profile that already tracks the database keeps
  committing it until it is untracked; for that, paste this to your coordinator:
  "Untrack the profile database. In the Herdwright folder run these one at a time and stop at anything unexpected:
  `sqlite3 profile/db/hw.db "VACUUM INTO 'profile/.cache/before-untrack.db'"`, `bin/hw start`,
  `git diff --cached --quiet` (nothing else is staged), `git rm -r --cached --quiet profile/db`, then commit in my commit
  format with the subject \"Stop tracking the profile database\". After it `git ls-files profile/db` prints nothing and
  `sqlite3 profile/db/hw.db "PRAGMA quick_check; SELECT COUNT(*) FROM tasks"` prints ok and no fewer tasks."
  Afterwards, checking out a profile commit from before this, or popping a stash made before it, silently overwrites the
  live database, and another checkout of the profile loses its database when it pulls the removal. To restore the newest
  daily copy, list them with `ls profile/.cache/db-backups`, then `cp profile/.cache/db-backups/hw-<date>.db profile/db/hw.db`
  with the latest date.
  <!-- test: test_hw.py::WatcherStateTests.test_an_old_profiles_files_are_imported_once; test_hw.py::WatcherStateTests.test_the_old_watcher_is_stopped_before_its_files_are_read; test_hw.py::WatcherStateTests.test_a_waiting_turn_end_hook_of_the_old_code_is_ended; test_hw.py::WatcherStateTests.test_git_does_not_pick_the_database_up_again; test_hw.py::WatcherStateTests.test_the_database_survives_git_once_it_is_untracked; test_hw_coordinator.py::StartTests.test_only_the_newest_copies_are_kept -->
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
  <!-- test: test_hw_old_profiles.py::OpenedBy.test_every_read_command_opens_the_saved_profile; test_hw_old_profiles.py::OpenedBy.test_the_board_opens_the_saved_profile; test_hw_old_profiles.py::NothingLostTests.test_opening_the_profile_loses_no_row_setting_or_file; test_hw_old_profiles.py::WriteOnSavedProfileTests.test_the_write_commands_add_rows_beside_the_saved_ones; test_hw_old_profiles.py::BreakingChangeIsCaughtTests.test_a_renamed_column_fails_the_commands_that_read_it; test_hw_old_profiles.py::SavedProfileTests.test_no_saved_file_holds_a_machine_path_an_email_or_a_deny_listed_term; test_hw_old_profiles.py::GeneratorTests.test_it_builds_the_tag_runs_its_commands_and_saves_the_profile_and_the_dump -->

## New machine

Clone, check out your profile branch from your remote, run `bin/hw-setup`, and start the coordinator in herdr. Worker
sessions and worktrees from the old machine will not exist; respawn from their pushed branches. Re-store any tokens
your profile names (see `profile/profile.md` and `playbook.md`).
<!-- steps -->

## Licence

Apache License 2.0 (`LICENSE`), Copyright 2026 Sumit Kumar Pandit (`NOTICE`). Six files are ported from firstmate
under the MIT licence: `THIRD_PARTY_LICENSES.md`.
<!-- test: test_hw_release.py::LicenceTests.test_licence_is_the_unmodified_apache_2_text; test_hw_release.py::LicenceTests.test_notice_names_the_project_and_firstmate; test_hw_release.py::LicenceTests.test_each_ported_file_attributes_firstmate -->
