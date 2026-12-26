"""The core loop, end to end: the real `bin/hw` (and `hw-employee`, `hw-guard`) against a fake herdr and a fake
agent CLI (tests/fakes/), in a throwaway profile and a throwaway git repo (tests/_e2e.py).

One named test per claim. Every class runs once per runtime (`WatchOnClaude`, `WatchOnOpenCode`, ...): the same
tests, with the coordinator and the workers on Claude Code, then on OpenCode.

| Claim                                                             | Test                                                                 |
|-------------------------------------------------------------------|----------------------------------------------------------------------|
| A task is recorded                                                | Record.test_a_task_is_recorded                                       |
| A brief is required                                               | Brief.test_no_worker_starts_without_a_brief                          |
| A brief with unfilled spots is refused                            | Brief.test_no_worker_starts_on_a_brief_with_unfilled_spots           |
| A brief without a plan is refused                                 | Brief.test_no_worker_starts_on_a_brief_without_a_plan                |
| A worker starts in its own worktree and is handed its brief once  | Spawn.test_a_worker_starts_in_its_own_worktree_with_its_brief        |
| The folder-trust dialog of a new worktree does not stop the start | Spawn.test_the_trust_dialog_of_a_new_worktree_is_accepted            |
| A worker starts on a pane whose shell is still starting           | Spawn.test_a_worker_starts_on_a_pane_whose_shell_is_still_starting   |
| A pane that never becomes available leaves no half-made session   | Spawn.test_a_pane_that_never_becomes_available_leaves_no_half_made_  |
|                                                                   | session                                                              |
| Only a busy pane is waited for: another start error fails at once | Spawn.test_a_start_error_other_than_a_busy_pane_is_not_retried       |
| The watcher reports a question once, until acknowledged           | Watch.test_a_question_is_reported_once_until_acknowledged            |
| ... also one of a worker that is still new                        | Watch.test_a_question_of_a_new_worker_is_reported_once               |
| A new worker that is idle without a report raises nothing         | Watch.test_a_new_worker_idle_without_a_report_raises_nothing         |
| ... and is nudged once it is no longer new                        | Watch.test_a_worker_idle_without_a_report_is_nudged_once_it_is_no_   |
|                                                                   | longer_new                                                           |
| A worker waiting on its own background run is neither nudged nor | Watch.test_a_worker_waiting_on_its_own_run_is_neither_nudged_nor_    |
| reported, and is not asked for a question                         | reported                                                             |
| ... and wakes the coordinator once it waits past the stall limit  | Watch.test_a_worker_waiting_past_the_stall_limit_wakes_the_          |
|                                                                   | coordinator                                                          |
| The watcher reports a blocker once                                | Watch.test_a_blocker_is_reported_once                                |
| The watcher reports a DONE once and closes the finished session   | Watch.test_a_done_is_reported_once_and_the_session_closed            |
| The watcher reports a permission prompt once                      | Watch.test_a_permission_prompt_is_reported_once                      |
| A printed block is not a report: the worker is given the command  | Watch.test_a_printed_block_is_not_a_report_and_the_worker_is_nudged  |
| Each kind of report is acted on once                              | Reports.test_each_kind_of_report_is_acted_on_once                    |
| The watcher reports a vanished pane once                          | Watch.test_a_vanished_pane_is_reported_once                          |
| A DONE without QA is flagged                                      | Watch.test_a_done_without_qa_is_flagged                              |
| An answer is relayed verbatim and recorded; a working worker is   | Relay.test_an_answer_is_relayed_verbatim_and_recorded_and_a_working_ |
| not interrupted                                                   | worker_is_not_interrupted                                            |
| A worker that asked and kept working reads its answer without     | Answers.test_a_worker_that_asked_and_kept_working_reads_its_answer_  |
| being interrupted, and is not sent it as well                     | without_being_interrupted                                            |
| An answer a busy worker did not read is prompted to it once, when | Answers.test_an_answer_a_busy_worker_did_not_read_is_prompted_once_  |
| it is idle                                                        | when_it_is_idle                                                      |
| A question asked again after its answer is answered from the      | Answers.test_a_question_asked_again_is_answered_from_the_record_and_ |
| record and does not reach the user twice                          | not_put_to_the_user_again                                            |
| Closing refuses unlanded work                                     | Close.test_closing_refuses_unlanded_work                             |
| Closing removes a landed worktree                                 | Close.test_closing_removes_a_landed_worktree                         |
| A second coordinator cannot take the lock silently                | Lock.test_a_second_coordinator_cannot_take_the_lock_silently         |
| A coordinator that lost the lock stops watching                   | Lock.test_a_watcher_stops_when_its_coordinator_loses_the_lock        |
| The lock of a coordinator whose pane is gone is cleared           | Lock.test_the_lock_of_a_coordinator_whose_pane_is_gone_is_cleared    |
| A merge is refused without clean review and QA by non-authors     | Merge.test_a_merge_waits_for_a_clean_review_and_qa                   |
| A reviewer that changed the code gives no verdict                 | Merge.test_a_reviewer_that_changed_the_code_gives_no_verdict         |
| A task runs plan, build, then qa and review together, then merges | FourSteps.test_a_task_runs_plan_build_then_qa_and_review_together_   |
|                                                                   | and_merges                                                           |
| With plan approval on, the build waits for the user's approval    | FourSteps.test_with_plan_approval_on_the_build_waits_for_the_users_  |
|                                                                   | approval                                                             |
| A small task runs build (with its own plan), qa and review        | FourSteps.test_a_small_task_runs_build_with_its_own_plan_then_qa_    |
|                                                                   | and_review                                                           |
| QA and review wait for a build; a plan session leaves no file     | FourSteps.test_qa_and_review_wait_for_a_build_and_a_plan_session_    |
|                                                                   | leaves_no_file_behind                                                |
| A small task's build finishes only on a test-first plan           | FourSteps.test_a_small_tasks_build_finishes_only_on_a_test_first_    |
|                                                                   | plan                                                                 |
| An empty profile reaches a first spawned worker: no interview, no | FirstRun.test_an_empty_profile_reaches_a_first_spawned_worker        |
| account check, no push; on OpenCode across the coordinator restart|                                                                      |
"""

import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import unittest
from datetime import datetime
from pathlib import Path

from _e2e import BASE, FILL, HANG_SECONDS, HOME, MODELS, REPO, RUN_HW, LoopCase, World, ask, done, per_runtime, store

BRANCH = "task/demo"
FINISH = {"run": ["{bin}/hw-employee", "finish"]}
TRUST_DIALOG = "Do you trust the files in this folder?\n❯ 1. Yes, I trust this folder\n  2. No, exit"
REPOSITORY_TRUST_DIALOG = TRUST_DIALOG.replace("this folder", "this repository")  # how Claude Code words it for a repository new to it
PERMISSION_PROMPT = "Bash(rm -rf build)\nDo you want to proceed?\n❯ 1. Yes\n  2. No"
# a small task's build writes its own plan, test first, with every step ticked but the one `finish` ticks
PLANNED = [{"plan": ["Do the work"], "test_first": True}, {"tick": "all"}]
WAIT = {"pause": True}  # a review or QA the conductor started on a finished build waits here until the test goes on


class Record(LoopCase):
    def test_a_task_is_recorded(self):
        tid = self.w.task("Add a greeting", description="Say hello on the home page")
        self.assertEqual(
            self.w.rows("SELECT title, status, description FROM tasks WHERE id=?", tid),
            [{"title": "Add a greeting", "status": "intake", "description": "Say hello on the home page"}],
        )
        self.assertEqual(self.w.events("created"), ["Add a greeting"])
        self.assertIn("Add a greeting", self.w.hw("task", "list").stdout)
        self.assertIn("Add a greeting", self.w.hw("task", "show", f"T{tid}").stdout)
        self.assertIn("Add a greeting", self.w.hw("status", "--full").stdout)


class Brief(LoopCase):
    def refused(self, brief, reason):
        r = self.w.spawn(self.tid, BRANCH, brief=brief, check=False)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn(reason, r.stderr)
        self.assertEqual(self.w.herdr_calls("workspace", "create"), [])
        self.assertEqual(self.w.herdr_calls("agent", "start"), [])
        self.assertEqual(self.w.rows("SELECT id FROM sessions"), [])
        self.assertFalse(self.w.worktrees.exists())

    def setUp(self):
        super().setUp()
        self.tid = self.w.task()

    def test_no_worker_starts_without_a_brief(self):
        self.refused(self.w.profile / "briefs" / "missing.md", "brief not found")
        r = self.w.hw("spawn", f"T{self.tid}", f"repo={REPO}", f"base={BASE}", f"branch={BRANCH}", check=False)
        self.assertIn("spawn needs brief=", r.stderr)
        self.assertEqual(self.w.rows("SELECT id FROM sessions"), [])

    def test_no_worker_starts_on_a_brief_with_unfilled_spots(self):
        self.refused(self.w.brief(self.tid, BRANCH, fill=None), "unfilled placeholder")

    def test_no_worker_starts_on_a_brief_without_a_plan(self):
        brief = self.w.brief(self.tid, BRANCH)
        brief.write_text(brief.read_text().replace("## Plan", "## Steps"))
        self.refused(brief, "no worker starts without a plan")


class Upgraded(LoopCase):
    """T522: a profile that had team mode and seniority levels starts plain workers."""

    def test_a_team_profile_starts_a_plain_worker_on_the_steps_model(self):
        (self.w.profile / "config" / "settings.json").write_text(json.dumps({"runtime": self.RUNTIME, "team_mode": True}))
        team = self.w.profile / "team"
        (team / "maya").mkdir(parents=True)
        (team / "maya.md").write_text("---\nname: Maya\ncolour: teal\nseniority: mid\nroles: all\nskills:\nstatus: active\n---\nYou are brisk.\n")
        (team / "maya" / "learnings.md").write_text("2026-12-01 T1 S1: the suite needs npm ci first\n")
        levels = {"mid": {"model": {"claude": "claude-haiku-5-5", "opencode": "acme/small"}[self.RUNTIME]}}
        (self.w.profile / "config" / f"{self.RUNTIME}.json").write_text(json.dumps(MODELS[self.RUNTIME] | {"levels": levels}))
        before = {p: p.read_bytes() for p in team.rglob("*") if p.is_file()}
        s = self.w.started(BRANCH)
        self.assertEqual(s["agent"], f"build-t{s['tid']}")
        self.assertEqual(self.w.session(s["session"])["model"], MODELS[self.RUNTIME]["model"])
        rules = self.w.worker_rules(s["agent"]).read_text()
        self.assertIn("Hat: build", rules)
        for gone in ("You are brisk", "npm ci first", "team chat", "hw-employee say"):
            self.assertNotIn(gone, rules)
        self.assertNotIn("teammate", self.w.events("spawn")[0])
        self.assertEqual({p: p.read_bytes() for p in team.rglob("*") if p.is_file()}, before)


class Spawn(LoopCase):
    def test_a_worker_starts_in_its_own_worktree_with_its_brief(self):
        s = self.w.started(BRANCH)
        worktree = self.w.worktrees / REPO / "demo"
        self.assertEqual(s["worktree"], str(worktree))
        self.assertEqual(self.w.git("branch", "--show-current", cwd=worktree).stdout.strip(), BRANCH)
        self.assertEqual(self.w.git("branch", "--show-current").stdout.strip(), BASE)  # the user's checkout is left alone
        self.assertIn(str(worktree), self.w.git("worktree", "list").stdout)

        row = self.w.session(s["session"])
        self.assertEqual((row["status"], row["hat"], row["worktree"], row["branch"], row["pane_id"]), ("running", "build", str(worktree), BRANCH, s["pane"]))
        self.assertEqual(self.w.rows("SELECT status FROM tasks WHERE id=?", s["tid"]), [{"status": "active"}])
        self.assertEqual(len(self.w.events("spawn")), 1)

        create = self.w.herdr_calls("workspace", "create")[0]
        self.assertEqual(create[create.index("--cwd") + 1], str(worktree))  # the agent runs in the worktree
        agent = self.w.agent(s["agent"])
        self.assertEqual(len(agent["prompts"]), 1)  # handed over once
        brief = self.w.profile / "briefs" / f"T{s['tid']}-{REPO}.md"
        self.assertEqual(agent["facts"]["brief"], str(brief))
        self.assertIn("bin/hw-employee report", agent["prompts"][0])
        rules = self.w.worker_rules(s["agent"])
        self.assertIn("Hat: build", rules.read_text())
        # either runtime loaded them at its start (`rules` is that file): the brief names no second copy
        self.assertIn("Your worker rules are already in your instructions", agent["prompts"][0])
        self.assertIsNone(agent["facts"]["rules"])

        # the worktree is guarded: its own branch takes a commit, a protected one does not
        (worktree / "a.txt").write_text("a\n")
        self.w.git("add", "-A", cwd=worktree)
        self.w.git("commit", "-q", "-m", "Add a", cwd=worktree)
        self.w.git("checkout", "-q", "-b", "releases/1", cwd=worktree)
        (worktree / "b.txt").write_text("b\n")
        self.w.git("add", "-A", cwd=worktree)
        r = self.w.git("commit", "-q", "-m", "Add b", cwd=worktree, check=False)
        self.assertIn("refusing to commit on protected branch", r.stderr)

    def test_with_an_origin_the_branch_starts_from_its_base_freshly_fetched(self):
        (self.w.repo / "pushed.txt").write_text("on origin only\n")
        self.w.git("add", "-A")
        self.w.git("commit", "-q", "-m", "Add a pushed commit")
        self.w.git("push", "-q", "origin", BASE)
        pushed = self.w.git("rev-parse", BASE).stdout
        self.w.git("reset", "-q", "--hard", "HEAD~1")  # the local base is behind origin's
        self.w.git("update-ref", "-d", f"refs/remotes/origin/{BASE}")  # and nothing is fetched yet
        self.w.started(BRANCH)
        self.assertEqual(self.w.git("rev-parse", "HEAD", cwd=self.w.worktrees / REPO / "demo").stdout, pushed)

    def test_a_start_from_origin_is_fetched_first(self):
        """With from= the fetch was skipped, so `from=origin/<base>~1` used whatever was fetched last."""
        for name in ("one.txt", "two.txt"):
            (self.w.repo / name).write_text(f"{name}\n")
            self.w.git("add", "-A")
            self.w.git("commit", "-q", "-m", f"Add {name}")
        self.w.git("push", "-q", "origin", BASE)
        parent = self.w.git("rev-parse", f"{BASE}~1").stdout
        self.w.git("reset", "-q", "--hard", "HEAD~2")
        self.w.git("update-ref", "-d", f"refs/remotes/origin/{BASE}")  # nothing fetched yet
        tid = self.w.task()
        self.w.brief(tid, BRANCH)
        self.w.script(default={"turns": []})
        self.w.spawn(tid, BRANCH, start=f"origin/{BASE}~1")
        self.assertEqual(self.w.git("rev-parse", "HEAD", cwd=self.w.worktrees / REPO / "demo").stdout, parent)

    def test_with_an_origin_that_lacks_the_base_a_from_start_still_spawns(self):
        """With from=, a fetch of a base the origin lacks stopped spawn."""
        self.w.git("init", "-q", "--bare", str(self.w.root / "empty.git"))
        self.w.git("remote", "set-url", "origin", str(self.w.root / "empty.git"))  # an origin without BASE
        tid = self.w.task()
        self.w.brief(tid, BRANCH)
        self.w.script(default={"turns": []})
        self.w.spawn(tid, BRANCH, start=BASE)
        self.assertEqual(self.w.git("rev-parse", "HEAD", cwd=self.w.worktrees / REPO / "demo").stdout, self.w.git("rev-parse", BASE).stdout)

    def worktree_ahead_of_base(self, branch):
        """The worktree spawn would use for BRANCH, already there on `branch`, which starts at BASE; then BASE gains a
        commit, so the worktree is behind it. Returns the worktree."""
        worktree = self.w.worktrees / REPO / "demo"
        worktree.parent.mkdir(parents=True)
        self.w.git("worktree", "add", "-q", "-b", branch, str(worktree), BASE)
        (self.w.repo / "later.txt").write_text("later\n")
        self.w.git("add", "-A")
        self.w.git("commit", "-q", "-m", "Add a later commit")
        self.w.git("push", "-q", "origin", BASE)
        return worktree

    def test_a_worktree_on_another_branch_is_left_untouched(self):
        worktree = self.worktree_ahead_of_base("task/other")
        head = self.w.git("rev-parse", "HEAD", cwd=worktree).stdout
        tid = self.w.task()
        self.w.brief(tid, BRANCH)
        self.w.script(default={"turns": []})
        r = self.w.spawn(tid, BRANCH, check=False)
        self.assertEqual(r.returncode, 1)
        self.assertIn("is on 'task/other', not 'task/demo'; left untouched", r.stderr)
        self.assertEqual(self.w.git("branch", "--show-current", cwd=worktree).stdout.strip(), "task/other")
        self.assertEqual(self.w.git("rev-parse", "HEAD", cwd=worktree).stdout, head)

    def spawned(self):
        """`bin/hw spawn` of a new task on BRANCH; returns the process result, which must succeed."""
        tid = self.w.task()
        self.w.brief(tid, BRANCH)
        self.w.script(default={"turns": []})
        return self.w.hw("spawn", f"T{tid}", f"repo={REPO}", f"base={BASE}", f"branch={BRANCH}", f"brief={self.w.profile / 'briefs' / f'T{tid}-{REPO}.md'}")

    def commit(self, name, cwd=None):
        (Path(cwd or self.w.repo) / name).write_text(f"{name}\n")
        self.w.git("add", "-A", cwd=cwd)
        self.w.git("commit", "-q", "-m", f"Add {name}", cwd=cwd)

    def test_a_local_base_ahead_of_origins_is_where_the_branch_starts(self):
        self.commit("unpushed.txt")  # origin's base is an ancestor of the local one
        self.spawned()
        self.assertEqual(self.w.git("rev-parse", "HEAD", cwd=self.w.worktrees / REPO / "demo").stdout, self.w.git("rev-parse", BASE).stdout)

    def test_a_diverged_local_base_keeps_origin_and_is_named(self):
        self.commit("pushed.txt")
        self.w.git("push", "-q", "origin", BASE)
        pushed = self.w.git("rev-parse", BASE).stdout
        self.w.git("reset", "-q", "--hard", "HEAD~1")
        self.commit("local.txt")  # the local base and origin's have diverged
        r = self.spawned()
        self.assertEqual(self.w.git("rev-parse", "HEAD", cwd=self.w.worktrees / REPO / "demo").stdout, pushed)
        self.assertIn(f"local {BASE} and origin/{BASE} have diverged: {BRANCH} starts from origin/{BASE}", r.stdout + r.stderr)

    def test_a_reused_worktree_without_its_own_work_is_fast_forwarded(self):
        worktree = self.worktree_ahead_of_base(BRANCH)
        r = self.spawned()
        self.assertEqual(self.w.git("rev-parse", "HEAD", cwd=worktree).stdout, self.w.git("rev-parse", BASE).stdout)
        self.assertIn(f"fast-forwarded {BRANCH} to origin/{BASE} (1 commit): it had no work of its own", r.stdout)

    def test_a_reused_worktree_with_its_own_work_is_left_and_named(self):
        worktree = self.worktree_ahead_of_base(BRANCH)
        self.commit("own.txt", cwd=worktree)
        head = self.w.git("rev-parse", "HEAD", cwd=worktree).stdout
        r = self.spawned()
        self.assertEqual(self.w.git("rev-parse", "HEAD", cwd=worktree).stdout, head)
        self.assertIn(f"{BRANCH} is 1 commit behind origin/{BASE} and has work of its own: left as it is", r.stdout)

    def test_a_repo_without_an_origin_remote_gets_a_worktree_from_its_local_base(self):
        self.w.git("remote", "remove", "origin")
        (self.w.repo / "local.txt").write_text("only here\n")  # a commit no remote has: the worktree must start from it
        self.w.git("add", "-A")
        self.w.git("commit", "-q", "-m", "Add a local commit")
        s = self.w.started(BRANCH)
        worktree = self.w.worktrees / REPO / "demo"
        self.assertEqual(self.w.git("branch", "--show-current", cwd=worktree).stdout.strip(), BRANCH)
        self.assertEqual(self.w.git("rev-parse", "HEAD", cwd=worktree).stdout, self.w.git("rev-parse", BASE).stdout)
        self.assertEqual(self.w.session(s["session"])["status"], "running")

    def test_without_an_origin_and_without_the_base_branch_spawn_says_what_to_do(self):
        self.w.git("remote", "remove", "origin")
        tid = self.w.task()
        self.w.brief(tid, BRANCH)
        r = self.w.hw(
            "spawn", f"T{tid}", f"repo={REPO}", "base=nope", f"branch={BRANCH}", f"brief={self.w.profile / 'briefs' / f'T{tid}-{REPO}.md'}", check=False
        )
        self.assertEqual(r.returncode, 1)
        self.assertIn("no `origin` remote and no local branch 'nope'", r.stderr)
        self.assertFalse((self.w.worktrees / REPO / "demo").exists())

    def test_the_trust_dialog_of_a_new_worktree_is_accepted(self):
        if self.RUNTIME != "claude":
            self.skipTest("the folder-trust dialog is Claude Code's: OpenCode v2.2.7 opened a new folder without one")
        for branch, dialog in ((BRANCH, TRUST_DIALOG), ("task/other", REPOSITORY_TRUST_DIALOG)):
            with self.subTest(dialog=dialog):
                s = self.w.started(branch, start={"dialog": dialog})
                agent = self.w.agent(s["agent"])
                self.assertEqual(agent["keys"], [["down", "enter"]])
                self.assertEqual(len(agent["prompts"]), 1)
                self.assertEqual(self.w.session(s["session"])["status"], "running")

    def claude_start_only(self):
        if self.RUNTIME != "claude":
            self.skipTest("an OpenCode worker starts through `pane run`, which herdr queues: no `agent start` to refuse")

    def test_a_worker_starts_on_a_pane_whose_shell_is_still_starting(self):
        self.claude_start_only()
        (self.w.herdr / "herdr-busy").write_text("2\n")
        s = self.w.started(BRANCH)
        self.assertEqual(len(self.w.herdr_calls("agent", "start")), 3)
        self.assertEqual(len(self.w.agent(s["agent"])["prompts"]), 1)
        self.assertEqual(self.w.session(s["session"])["status"], "running")
        self.assertEqual(len(self.w.events("spawn")), 1)

    def test_a_pane_that_never_becomes_available_leaves_no_half_made_session(self):
        self.claude_start_only()
        (self.w.herdr / "herdr-busy").write_text("forever\n")
        tid = self.w.task()
        self.w.brief(tid, BRANCH)
        self.w.script(default={"turns": []})
        r = self.w.spawn(tid, BRANCH, check=False)
        start = self.w.herdr_calls("agent", "start")[-1]
        pane = start[start.index("--pane") + 1]
        self.assertEqual(r.returncode, 1)
        self.assertIn(f"FAILED to start: the shell of pane {pane} never became available", r.stderr)
        self.assertNotIn(pane, store.read(self.w.herdr)["panes"])  # its workspace was closed
        self.assertEqual(self.w.rows("SELECT id FROM sessions"), [])
        [event] = self.w.events("spawn")
        self.assertIn(f"FAILED to start: the shell of pane {pane} never became available", event)
        self.assertTrue((self.w.worktrees / REPO / "demo").is_dir())

    def test_a_start_error_other_than_a_busy_pane_is_not_retried(self):
        self.claude_start_only()
        (self.w.herdr / "herdr-refuses").write_text("agent start\n")
        tid = self.w.task()
        self.w.brief(tid, BRANCH)
        self.w.script(default={"turns": []})
        r = self.w.spawn(tid, BRANCH, check=False)
        self.assertEqual(r.returncode, 1)
        self.assertIn("agent start did not report ready", r.stderr)
        self.assertEqual(len(self.w.herdr_calls("agent", "start")), 1)


class Watch(LoopCase):
    def reported_once(self, first, *needles):
        """`first` is what the watcher printed for a new event. Checks that it is E1 and holds `needles`, that a later
        watcher shows the same event again once a whole turn of the coordinator has ended without the ack, and
        raises nothing new, and that it is gone once acknowledged."""
        for needle in ("[E1] ", *needles):
            self.assertIn(needle, first)
        self.assertNotIn("[E2]", first)
        self.assertNotIn("[E1]", self.w.watch_ticks(2))  # not while the turn its wake started runs
        self.w.turns_pass()
        again = self.w.watch_ticks(2)
        self.assertIn("[E1] (again, un-acked since", again)
        self.assertNotIn("[E2]", again)
        self.assertIn("acked 1; 0 still un-acked", self.w.hw("ack", "E1").stdout)
        self.assertNotIn("[E", self.w.watch_ticks(2))
        self.assertEqual(len(self.w.wakes()), 1)

    def test_a_workers_question_notifies_once(self):
        self.w.started(BRANCH, turns=[ask("Red or blue?")])
        self.w.watch_once()
        self.w.ack_all()
        self.assertEqual(self.w.herdr_calls("notification"), [])
        self.w.age_questions()
        self.w.watch_ticks(2)
        self.w.watch_ticks(2)
        (call,) = self.w.herdr_calls("notification")
        self.assertIn("Red or blue?", call)

    def test_a_question_is_reported_once_until_acknowledged(self):
        s = self.w.started(BRANCH, turns=[ask("Red or blue? I recommend red.", "Round or square corners?")])
        first = self.w.watch_once().stdout
        self.w.turns_pass()
        self.assertIn("[E1] ", self.w.watch_once().stdout)  # `watch --once` returns with it again while it is un-acked
        self.assertIn("[E1] ", self.w.start().stdout)  # and a coordinator session is told at its start
        self.reported_once(first, "HW:QUESTION", "Q1: Red or blue? I recommend red.", "Q2: Round or square corners?")
        self.assertNotIn("[E1]", self.w.start().stdout)
        self.assertEqual(
            self.w.rows("SELECT question, status, session_id FROM questions ORDER BY id"),
            [
                {"question": "Red or blue? I recommend red.", "status": "open", "session_id": 1},
                {"question": "Round or square corners?", "status": "open", "session_id": 1},
            ],
        )
        self.assertEqual(self.w.session(s["session"])["status"], "waiting_user")
        self.assertEqual(self.w.rows("SELECT status FROM tasks"), [{"status": "waiting_user"}])
        self.assertIn("Q1 T1 S1", self.w.hw("q", "list").stdout)

    def test_a_question_of_a_new_worker_is_reported_once(self):
        """A worker that ends its turn within three minutes of its start."""
        self.w.watch_ticks(1)  # a watcher has looked before the worker starts, as in any running coordinator
        self.w.started(BRANCH, turns=[ask("Red or blue?")])
        self.reported_once(self.w.watch_once().stdout, "HW:QUESTION", "Q1: Red or blue?")
        self.w.age_sessions()  # the three minutes pass
        self.assertNotIn("[E", self.w.watch_ticks(2))
        self.assertEqual(len(self.w.rows("SELECT id FROM questions")), 1)

    def test_a_printed_block_is_not_a_report_and_the_worker_is_nudged(self):
        s = self.w.started(BRANCH, turns=[[{"block": "QUESTION", "text": "1. Red or blue?"}]])
        self.w.age_sessions()
        self.w.watch_ticks(2)
        self.w.age_lapses()
        self.assertNotIn("[E", self.w.watch_ticks(2))
        self.assertEqual(self.w.rows("SELECT id FROM questions"), [])
        (nudge,) = self.w.agent(s["agent"])["prompts"][1:]
        command = f"{HOME / 'bin' / 'hw-employee'} report"
        for said in ("needs-decision '", "blocked '", "waiting '", "done '"):
            self.assertIn(f"{command} {said}", nudge)
        for option in ("--pr", "--qa", "--follow-ups", "--learnings"):
            self.assertIn(option, nudge)

    def silent_turn_is_nudged(self, *first_turn, watched=True):
        """A worker whose first turn does `first_turn`, prompted before the watcher saw that turn end, says nothing in
        its second: that turn is nudged. With `watched`, the report was read while the first turn still ran."""
        acts = [*first_turn, *([{"pause": True}] if watched else [])]
        s = self.w.started(BRANCH, turns=[acts, []])
        self.w.age_sessions()
        if watched:
            self.w.watch_ticks(2)
            self.w.advance(s["agent"])
        self.w.hw("prompt", "S1", "One more thing.")
        self.w.watch_ticks(2)
        self.w.age_lapses()
        self.w.watch_ticks(2)
        self.assertEqual(self.w.events("auto"), ["S1 idle with no report; sent the standard nudge"])

    def test_a_worker_sent_back_after_its_done_is_nudged_when_it_then_says_nothing(self):
        done = ["done", "Shipped", "--pr", "none", "--qa", "ran it", "--follow-ups", "none", "--learnings", "none"]
        self.silent_turn_is_nudged({"report": done})

    def test_a_wait_read_before_the_next_prompt_does_not_cover_the_next_turn(self):
        self.silent_turn_is_nudged({"report": ["waiting", "the full suite"]})

    def test_a_wait_read_after_the_next_prompt_does_not_cover_the_next_turn(self):
        self.silent_turn_is_nudged({"report": ["waiting", "the full suite"]}, watched=False)

    def new_idle_worker(self):
        """A worker under three minutes old that is idle with nothing to report, as one that has not started on its
        brief yet is; a watcher was already running when it started, and has seen it idle."""
        self.w.watch_ticks(1)
        s = self.w.started(BRANCH)
        self.assertNotIn("[E", self.w.watch_ticks(2))
        return s

    def test_a_new_worker_idle_without_a_report_raises_nothing(self):
        s = self.new_idle_worker()
        self.w.age_lapses()  # idle for longer than the grace period of a lapse, and still new
        self.assertNotIn("[E", self.w.watch_ticks(2))
        self.assertEqual(self.w.wakes(), [])
        self.assertEqual(self.w.events("auto"), [])
        self.assertEqual(len(self.w.agent(s["agent"])["prompts"]), 1)  # the brief; no nudge

    def test_a_worker_idle_without_a_report_is_nudged_once_it_is_no_longer_new(self):
        s = self.new_idle_worker()
        self.w.age_sessions()  # the three minutes pass
        self.w.age_lapses()
        self.assertNotIn("[E", self.w.watch_ticks(2))  # a first nudge does not wake the coordinator
        self.assertEqual(self.w.events("auto"), ["S1 idle with no report; sent the standard nudge"])
        (nudge,) = self.w.agent(s["agent"])["prompts"][1:]
        self.assertIn("Your turn ended with no report.", nudge)

    def test_a_worker_waiting_on_its_own_run_is_neither_nudged_nor_reported(self):
        """It ended its turn while its test run went on in the background. The nudge asked for a block, so it wrote an
        HW:QUESTION that only said it was waiting, which woke the coordinator for nothing."""
        self.w.watch_ticks(1)
        s = self.w.started(BRANCH, turns=[[{"report": ["waiting", "the full test suite, in the background"]}]])
        self.w.age_sessions()  # no longer new: an idle worker with no report would be nudged
        self.assertNotIn("[E", self.w.watch_ticks(3))
        self.assertNotIn("lapse", self.w.remembered(s["session"]))  # no nudge is pending either
        self.assertEqual(len(self.w.agent(s["agent"])["prompts"]), 1)  # the brief only
        self.assertEqual((self.w.wakes(), self.w.rows("SELECT id FROM questions")), ([], []))
        self.assertEqual(self.w.events("waiting"), ["S1 waiting: the full test suite, in the background"])

    def test_a_worker_waiting_past_the_stall_limit_wakes_the_coordinator(self):
        """T425: S1577 ended its turn with HW:WAITING on two background shells that hung, and sat idle for 3 h while
        nothing woke the coordinator. Past STALL_MINUTES with no progress, the watcher raises one STALL naming the wait;
        the worker itself is not nudged."""
        s = self.w.started(BRANCH, turns=[[{"report": ["waiting", "the full test suite, in the background"]}]])
        self.w.age_sessions(40)
        self.w.age_files(self.w.session(s["session"])["worktree"], 40)  # checked out at spawn: not the run's output
        out = self.w.watch_once().stdout
        self.assertRegex(out, r"\[E\d+\] S1 T\d+ .* · STALL: waiting on the full test suite, in the background, ")
        self.assertEqual(len(self.w.wakes()), 1)
        self.assertEqual(len(self.w.agent(s["agent"])["prompts"]), 1)  # the brief only

    def test_a_blocker_is_reported_once(self):
        reason = "No access to the staging database; I need a login."
        s = self.w.started(BRANCH, turns=[[{"report": ["blocked", reason]}]])
        self.reported_once(self.w.watch_once().stdout, "HW:BLOCKED", "Q1: BLOCKED: No access to the staging database; I need a login.")
        self.assertEqual(len(self.w.rows("SELECT id FROM questions")), 1)
        self.assertEqual(self.w.session(s["session"])["status"], "waiting_user")

    def test_a_done_is_reported_once_and_the_session_closed(self):
        """A plan session's: a finished build's DONE wakes nobody (T448, test_e2e_wake.WhoIsWoken)."""
        tid = self.w.task(size="normal")
        self.w.brief(tid, BRANCH)
        self.w.script(
            default={"turns": [[{"plan": ["Add the greeting"], "test_first": True}, FINISH, *done("Added the greeting", qa="ran the page, saw hello")]]}
        )
        s = self.w.spawn(tid, BRANCH, hat="plan")
        self.assertEqual(self.w.agent(s["agent"])["results"][0]["rc"], 0, self.w.agent(s["agent"])["results"])
        self.reported_once(self.w.watch_once().stdout, "HW:DONE · Added the greeting", "QA: ran the page, saw hello")
        self.assertEqual(self.w.events("done"), ["Added the greeting"])
        self.assertEqual(self.w.events("finish"), ["S1 plan"])
        self.assertEqual(self.w.session(s["session"])["status"], "closed")  # finished and `finish` ran: closed without a turn
        self.assertIsNone(self.w.agent(s["agent"]))
        self.assertEqual(len(self.w.herdr_calls("workspace", "close")), 1)
        self.assertTrue((self.w.worktrees / REPO / "demo").is_dir())  # kept: review and QA read it

    def test_a_permission_prompt_is_reported_once(self):
        s = self.w.started(BRANCH, turns=[[{"pause": True}, {"dialog": PERMISSION_PROMPT}]])
        self.assertNotIn("[E", self.w.watch_ticks(2))  # working: nothing to report
        self.w.advance(s["agent"])
        self.reported_once(self.w.watch_once().stdout, "S1 T1 build-t1 → blocked", "Bash(rm -rf build)", "Do you want to proceed?")
        self.assertEqual(self.w.agent(s["agent"])["keys"], [])  # nothing was answered for the worker

    def test_a_vanished_pane_is_reported_once(self):
        s = self.w.started(BRANCH, turns=[[{"pause": True}]])
        self.assertNotIn("[E", self.w.watch_ticks(2))
        self.w.kill_pane(s["agent"])
        first = self.w.watch_once().stdout
        self.assertNotIn("→ gone", first)
        self.reported_once(first, "S1 T1 build-t1 · GONE: its agent has been gone for", f"closed the session, worktree kept at {s['worktree']}")
        self.assertEqual(self.w.session(s["session"])["status"], "closed")
        self.assertTrue(os.path.isdir(s["worktree"]))
        self.assertNotIn("waits on S1", self.w.hw("status").stdout)

    def test_a_done_without_qa_is_flagged(self):
        pr = "https://github.com/acme/demo/pull/7"
        s = self.w.started(BRANCH, turns=[[*PLANNED, FINISH, *done("Added the greeting", qa="none", pr=pr)]])
        out = self.w.watch_once().stdout
        self.assertIn("PR with no real QA in its QA: line", out)
        self.assertIn(f"PR: {pr}", out)
        self.assertEqual(self.w.session(s["session"])["pr_url"], pr)
        self.assertEqual(self.w.rows("SELECT status FROM tasks"), [{"status": "active"}])  # not accepted as a PR in review


class Reports(LoopCase):
    def test_each_kind_of_report_is_acted_on_once(self):
        """Each of the six with the command alone: the worker prints no block."""
        tid = self.w.task(size="normal")
        self.w.brief(tid, BRANCH)
        done = ["done", "Added the greeting", "--pr", "none", "--qa", "ran it", "--follow-ups", "greet by name", "--learnings", "run make first"]
        turns = [
            [{"report": ["needs-decision", "Red or blue?"]}, {"report": ["blocked", "need a login"]}],
            [{"report": ["waiting", "the test suite"]}],
            [{"plan": ["Add the greeting"], "test_first": True}, FINISH, {"report": done}],
        ]
        self.w.script(default={"turns": turns})
        s = self.w.spawn(tid, BRANCH, hat="plan")
        self.w.age_sessions()  # no longer new: a turn with nothing said would be nudged
        for go_on in (None, ("relay", "Q1", "red", "Q2", "use mine"), ("prompt", s["session"], "go on")):
            if go_on:
                self.w.hw(*go_on)
            self.w.watch_ticks(3)
            self.assertNotIn("lapse", self.w.remembered(s["session"]))  # no nudge is pending
        self.assertEqual(self.w.events("auto"), [])
        self.assertEqual(self.w.rows("SELECT question FROM questions ORDER BY id"), [{"question": "Red or blue?"}, {"question": "BLOCKED: need a login"}])
        self.assertEqual(self.w.events("waiting"), ["S1 waiting: the test suite"])
        self.assertEqual(self.w.events("done"), ["Added the greeting"])
        self.assertEqual(self.w.events("follow-ups"), ["S1: greet by name"])
        self.assertEqual(self.w.events("learnings"), ["S1: run make first"])
        told = [kind for w in self.w.wakes() for kind in re.findall(r"report: HW:(\w+)", w["text"])]
        self.assertEqual(told, ["QUESTION", "BLOCKED", "DONE"])


class Relay(LoopCase):
    ANSWER = 'Use "blue" — not red; keep $HOME and `ls *` as they are & ask Zoë (50% sure).\nSecond line: 2 > 1.'

    def test_an_answer_is_relayed_verbatim_and_recorded_and_a_working_worker_is_not_interrupted(self):
        s = self.w.started(BRANCH, turns=[ask("Red or blue?"), [{"say": "Blue it is."}, {"pause": True}]])
        self.w.watch_once()
        self.w.hw("q", "answer", "Q1", self.ANSWER)
        self.assertIn("prompted S1", self.w.hw("prompt", s["session"], self.ANSWER).stdout)

        agent = self.w.agent(s["agent"])
        self.assertEqual(agent["prompts"][1], self.ANSWER)  # character for character
        self.assertEqual(len(agent["prompts"]), 2)
        self.assertEqual(agent["status"], "working")
        self.assertEqual(self.w.rows("SELECT answer, status FROM questions"), [{"answer": self.ANSWER, "status": "answered"}])
        self.assertEqual(self.w.events("answer"), [f"Q1: {self.ANSWER}"])
        self.assertEqual(self.w.events("prompt"), ["S1 prompted by Herdwright"])
        self.assertEqual(self.w.session(s["session"])["status"], "running")
        self.assertEqual(self.w.rows("SELECT status FROM tasks"), [{"status": "active"}])
        self.assertEqual(self.w.hw("q", "list").stdout, "")

        # the worker is busy with the answer now: a second prompt would derail it, so it is refused unless meant to
        r = self.w.hw("prompt", s["session"], "Stop and do something else", check=False)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("refused: S1 the session is working", r.stderr)
        self.assertEqual((len(self.w.agent(s["agent"])["prompts"]), self.w.agent(s["agent"])["queued"]), (2, []))
        self.w.hw("prompt", s["session"], "--redirect", "Stop and do something else")
        self.assertEqual(self.w.agent(s["agent"])["queued"], ["Stop and do something else"])
        self.assertEqual(self.w.events("prompt"), ["S1 prompted by Herdwright", "S1 prompted by Herdwright (redirect)"])


class Answers(LoopCase):
    """On 2026-11-11 a worker asked, went on with other steps, and waited over an hour for an answer the user had
    given: nothing prompts a working session, and it asked again."""

    ASKING = {"report": ["needs-decision", "Red or blue?"]}  # reported only: the turn goes on
    READ = {"run": ["{bin}/hw-employee", "answers"]}
    GIVEN = "Answer from the user to your question Q1 (Red or blue?): Blue, as on the home page.\nContinue."

    def asked(self, *turns):
        """A worker that has asked Q1 as `turns` say, the question reported and acknowledged."""
        s = self.w.started(BRANCH, turns=list(turns))
        self.assertIn("Q1: Red or blue?", self.w.watch_once().stdout)
        self.w.ack_all()
        return s

    def relay(self):
        return self.w.hw("relay", "Q1", "Blue, as on the home page.").stdout

    def delivered(self):
        return self.w.rows("SELECT status, delivered_at IS NOT NULL AS given FROM questions")

    def test_a_worker_that_asked_and_kept_working_reads_its_answer_without_being_interrupted(self):
        s = self.asked([self.ASKING, {"pause": True}, self.READ, self.READ, {"pause": True}])
        self.assertIn("S1 is working, so it was not prompted with Q1: it reads them with `hw-employee answers`", self.relay())
        agent = self.w.agent(s["agent"])
        self.assertEqual((agent["status"], len(agent["prompts"]), agent["queued"]), ("working", 1, []))  # left alone
        self.assertEqual(self.delivered(), [{"status": "answered", "given": 0}])
        self.assertNotIn("[E", self.w.watch_ticks(2))  # still working: the watcher sends nothing either
        self.assertEqual(len(self.w.agent(s["agent"])["prompts"]), 1)

        self.w.advance(s["agent"])  # its next step: it looks for answers, twice
        first, second = self.w.agent(s["agent"])["results"]
        self.assertEqual((first["rc"], first["out"].strip()), (0, self.GIVEN.splitlines()[0]))
        self.assertEqual(second["out"].strip(), "no new answers")
        self.assertEqual(self.delivered(), [{"status": "answered", "given": 1}])

        self.w.advance(s["agent"])  # its turn ends: what it has read is not prompted to it as well
        self.w.age_sessions()
        self.assertNotIn("[E", self.w.watch_ticks(3))
        self.assertEqual(len(self.w.agent(s["agent"])["prompts"]), 1)
        self.assertEqual(self.w.events("prompt"), [])

    def test_an_answer_a_busy_worker_did_not_read_is_prompted_once_when_it_is_idle(self):
        s = self.asked([self.ASKING, {"pause": True}], [{"say": "Blue it is."}])
        self.relay()
        self.w.advance(s["agent"])  # it ends its turn without having looked
        self.assertNotIn("[E", self.w.watch_ticks(3))
        self.assertEqual(self.w.agent(s["agent"])["prompts"][1:], [self.GIVEN])
        self.assertEqual(self.delivered(), [{"status": "answered", "given": 1}])
        self.assertEqual(self.w.events("prompt"), ["S1 answers it had not read, sent by the watcher: Q1"])
        self.assertNotIn("[E", self.w.watch_ticks(3))  # once: later looks send nothing more
        self.assertEqual(len(self.w.agent(s["agent"])["prompts"]), 2)
        self.assertEqual(self.w.wakes(), self.w.wakes()[:1])  # the coordinator heard of the question only

    def test_an_answer_given_with_q_answer_reaches_an_idle_worker_through_the_watcher(self):
        s = self.asked(ask("Red or blue?"))
        self.assertIn(
            "recorded Q1: S1 reads it with `hw-employee answers`, or the watcher prompts it once it is idle",
            self.w.hw("q", "answer", "Q1", "Blue, as on the home page.").stdout,
        )
        self.assertEqual(len(self.w.agent(s["agent"])["prompts"]), 1)
        self.w.watch_ticks(2)
        self.assertEqual(self.w.agent(s["agent"])["prompts"][1:], [self.GIVEN])

    def test_an_answer_relayed_twice_is_sent_once(self):
        s = self.asked(ask("Red or blue?"), [{"say": "Blue it is."}])
        self.assertIn("recorded Q1", self.relay())
        self.assertEqual(self.relay().strip(), "Q1: already answered in these words and given to the worker; not sent again")
        self.assertEqual(self.w.agent(s["agent"])["prompts"][1:], [self.GIVEN])
        self.assertEqual(self.w.events("answer"), ["Q1: Blue, as on the home page."])
        self.assertIn("recorded Q1", self.w.hw("relay", "Q1", "Red after all.").stdout)  # other words are a new answer
        self.assertEqual(len(self.w.agent(s["agent"])["prompts"]), 3)

    def test_a_repeated_answer_to_a_question_no_session_asked_names_no_worker(self):
        self.w.hw("q", "add", "-", "Tea or coffee?")
        self.w.hw("relay", "Q1", "Tea.")
        self.assertEqual(self.w.hw("relay", "Q1", "Tea.").stdout.strip(), "Q1: already answered in these words")

    def test_an_answer_is_never_prompted_to_a_session_of_the_users_own(self):
        """`relay` and `prompt` refuse an external session; the watcher leaves it alone as well."""
        s = self.asked(ask("Red or blue?"))
        self.w.adopted(s["session"])
        self.w.hw("q", "answer", "Q1", "Blue, as on the home page.")
        self.assertNotIn("[E", self.w.watch_ticks(3))
        self.assertEqual(len(self.w.agent(s["agent"])["prompts"]), 1)
        self.assertEqual(self.delivered(), [{"status": "answered", "given": 0}])  # recorded, and still there to be read

    def test_an_answer_is_not_lost_when_herdr_refuses_the_prompt(self):
        """The pane can close between the watcher's list of agents and its prompt: the answer it had claimed for the
        prompt is given back, the coordinator is told, and the watcher goes on."""
        s = self.asked(ask("Red or blue?"), [self.READ])
        self.w.hw("q", "answer", "Q1", "Blue, as on the home page.")
        (self.w.herdr / "herdr-refuses").write_text(f"agent get {s['agent']}\n")
        out = self.w.watch_ticks(3)
        self.assertIn("[E2] S1 T1 build-t1 · the answers to Q1 could not be prompted to it (herdr refused", out)
        self.assertEqual(out.count("[E"), 1)  # the watcher lived on through its later looks, and said it once
        self.assertEqual(len(self.w.agent(s["agent"])["prompts"]), 1)
        self.assertEqual(self.delivered(), [{"status": "answered", "given": 0}])
        (self.w.herdr / "herdr-refuses").unlink()
        self.w.hw("prompt", s["session"], "Look for your answers.")  # it is still there for the worker to read
        self.assertEqual(self.w.agent(s["agent"])["results"][-1]["out"].strip(), self.GIVEN.splitlines()[0])

    def test_a_question_asked_again_is_answered_from_the_record_and_not_put_to_the_user_again(self):
        s = self.asked(ask("Red or blue?"), [{"say": "Thanks."}, {"pause": True}, *ask("Red or blue?")])
        self.assertIn("recorded Q1", self.relay())  # idle: prompted at once, and it works on
        self.assertEqual(self.w.agent(s["agent"])["prompts"][1:], [self.GIVEN])
        self.w.watch_ticks(1)
        self.w.advance(s["agent"])  # later it asks the same again
        self.assertNotIn("[E", self.w.watch_ticks(3))  # nothing for the coordinator, so nothing for the user
        self.assertEqual(len(self.w.wakes()), 1)
        self.assertEqual(self.w.rows("SELECT question, status FROM questions"), [{"question": "Red or blue?", "status": "answered"}])
        self.assertEqual(self.w.hw("q", "list").stdout, "")
        self.assertEqual(self.w.agent(s["agent"])["prompts"][2:], [self.GIVEN])  # the recorded answer, once more
        self.assertEqual(self.w.events("auto"), ["S1 asked Q1 again; the user has answered: the answer goes to it again from the record"])
        self.assertNotIn("[E", self.w.watch_ticks(3))
        self.assertEqual(len(self.w.agent(s["agent"])["prompts"]), 3)

    def next_turn(self, *acts):
        """Q1 asked in the worker's first turn, answered and prompted to it; its next turn does `acts`, and what the
        watcher reports of that turn is returned."""
        s = self.asked(ask("Red or blue?"), [{"say": "Thanks."}, {"pause": True}, *acts])
        self.assertIn("recorded Q1", self.relay())
        self.w.watch_ticks(1)
        self.w.advance(s["agent"])
        return self.w.watch_ticks(3)

    def test_a_new_question_in_the_next_turn_is_recorded(self):
        self.assertIn("Q2: Round or square corners?", self.next_turn(*ask("Round or square corners?")))
        self.assertEqual(self.w.rows("SELECT id, status FROM questions"), [{"id": 1, "status": "answered"}, {"id": 2, "status": "open"}])


class Close(LoopCase):
    def test_closing_refuses_unlanded_work(self):
        s = self.w.started(BRANCH, turns=[[{"plan": ["Do the work"], "test_first": True}, {"write": "greeting.txt", "text": "hello\n"}, *ask("Red or blue?")]])
        worktree = self.w.worktrees / REPO / "demo"
        self.w.watch_once()

        def refused(*reasons):
            r = self.w.hw("close", s["session"], check=False)
            self.assertNotEqual(r.returncode, 0)
            for reason in ("is not landed, so its worktree stays", *reasons):
                self.assertIn(reason, r.stderr)
            self.assertEqual((worktree / "greeting.txt").read_text(), "hello\n")
            self.assertNotEqual(self.w.session(s["session"])["status"], "closed")
            self.assertEqual(self.w.herdr_calls("workspace", "close"), [])  # the worker's pane stays too

        refused("1 uncommitted file(s): greeting.txt", "plan has 2 of 2 steps left", "1 open question(s) for the user")
        self.assertIn("1 uncommitted file(s)", self.w.hw("landed", s["session"], check=False).stdout)
        self.w.git("add", "-A", cwd=worktree)
        self.w.git("commit", "-q", "-m", "Add the greeting", cwd=worktree)
        refused("1 commit(s) not pushed")

    def test_closing_removes_a_landed_worktree(self):
        s = self.w.started(BRANCH, turns=[[*PLANNED, FINISH]])  # nothing uncommitted, nothing unpushed, plan complete
        worktree = self.w.worktrees / REPO / "demo"
        self.assertTrue(worktree.is_dir())
        self.assertIn("is landed", self.w.hw("landed", s["session"]).stdout)
        out = self.w.hw("close", s["session"]).stdout
        self.assertIn(f"removed worktree {worktree}", out)
        self.assertFalse(worktree.exists())
        self.assertNotIn(str(worktree), self.w.git("worktree", "list").stdout)
        self.assertEqual(self.w.session(s["session"])["status"], "closed")
        self.assertIsNone(self.w.agent(s["agent"]))  # its pane is closed too
        self.assertEqual(len(self.w.events("close")), 1)


class Lock(LoopCase):
    def setUp(self):
        super().setUp()
        self.other = self.w.coordinator("hw-b")

    def holder(self):
        return self.w.hw("lock", "status").stdout

    def test_a_second_coordinator_cannot_take_the_lock_silently(self):
        r = self.w.hw("lock", "acquire", coordinator=self.other, check=False)
        self.assertEqual(r.returncode, 2)
        self.assertIn("the lock is held by a live session", r.stderr)
        self.assertIn("NOT THE ACTIVE HERDWRIGHT", self.w.start(coordinator=self.other).stdout)
        for write in (["task", "add", "title=Sneak in"], ["watch", "--once"], ["ack", "--all"], ["log", "-", "a note"]):
            r = self.w.hw(*write, coordinator=self.other, check=False)
            self.assertNotEqual(r.returncode, 0, write)
            self.assertIn("another session is acting as Herdwright", r.stderr)
        self.assertEqual(self.w.rows("SELECT id FROM tasks"), [])
        self.assertIn('"you_hold_it": true', self.holder())  # the first one still holds it
        self.w.hw("task", "list", coordinator=self.other)  # reading stays possible

        out = self.w.hw("lock", "acquire", "--take-over", coordinator=self.other).stdout  # only when asked to, and said aloud
        self.assertIn("took over the lock from pane", out)
        self.assertIn('"you_hold_it": false', self.holder())
        r = self.w.hw("task", "add", "title=Too late", check=False)
        self.assertIn("another session is acting as Herdwright", r.stderr)
        self.w.hw("task", "add", "title=Mine now", coordinator=self.other)

    def test_a_watcher_stops_when_its_coordinator_loses_the_lock(self):
        watcher = subprocess.Popen([*RUN_HW, "watch", "0.05"], env=self.w.env(), cwd=self.w.root, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        self.addCleanup(watcher.kill)
        self.w.watch_state_changes(1)
        self.w.hw("lock", "acquire", "--take-over", coordinator=self.other)
        out = self.w.output(watcher)
        self.assertEqual(watcher.returncode, 3)
        self.assertIn("LOCK LOST: another session took over as Herdwright", out)

    def test_the_lock_of_a_coordinator_whose_pane_is_gone_is_cleared(self):
        self.w.kill_pane("hw")
        out = self.w.hw("lock", "acquire", coordinator=self.other).stdout
        self.assertIn("cleared stale lock", out)
        self.assertIn("acquired the lock", out)


def run_closed_work_check(world: World) -> None:
    # T48: a scan racing auto-close can legitimately wake the coordinator about the unpushed fixture commit.
    world.hw("closed-work-check")
    stamp = world.profile / ".cache" / "closed-work-check.stamp"
    stamp.parent.mkdir(parents=True, exist_ok=True)
    stamp.write_text(f"{datetime.now():%Y-%m-%d}")


class Merge(LoopCase):
    BUILD = [
        [
            *PLANNED,
            {"write": "greeting.txt", "text": "hello\n"},
            {"git": ["add", "-A"]},
            {"git": ["commit", "-q", "-m", "Add the greeting"]},
            FINISH,
            *done("Added the greeting", qa="ran it"),
        ]
    ]
    FINDINGS = "../findings.md"  # beside the worktree: a review leaves the code as it found it

    def setUp(self):
        """A task whose build is done and whose build session is closed: its DONE woke nobody, and the review and the
        QA the conductor started on it wait (T448)."""
        super().setUp()
        self.tid = self.w.task()
        self.w.script(**{f"build_t{self.tid}": {"turns": self.BUILD}}, default={"turns": [[WAIT]]})
        self.w.brief(self.tid, BRANCH)
        self.w.spawn(self.tid, BRANCH)
        run_closed_work_check(self.w)
        self.w.watch_ticks(2)
        self.assertEqual(self.w.wakes(), [])
        self.assertEqual(self.w.rows("SELECT hat FROM sessions WHERE status='running' ORDER BY id"), [{"hat": "review"}, {"hat": "qa"}])
        self.worktree = self.w.worktrees / REPO / "demo"

    def gate(self, hat, verdict, before=()):
        """Run a review or QA session on the build's worktree that does `before` and then finishes with `verdict`: the
        one the conductor started when the build finished, which waits, else a new one. Returns the result of its
        `hw-employee finish`."""
        finish = ["{bin}/hw-employee", "finish", "--verdict", verdict, *(["--draft", self.FINDINGS] if verdict == "blockers" else [])]
        turn = [*PLANNED, *before, {"run": finish}, *done(f"{hat} of the greeting: {verdict}", qa="read and ran the change")]
        waiting = self.w.rows("SELECT agent FROM sessions WHERE hat=? AND status='running'", hat)
        if waiting:
            agent = waiting[0]["agent"]
            self.w.script(default={"turns": [[WAIT, *turn]]})
            self.w.advance(agent)
        else:
            self.w.script(default={"turns": [turn]})
            agent = self.w.spawn(self.tid, BRANCH, hat=hat, brief=self.w.brief(self.tid, BRANCH, name=f"{hat}-{verdict}"))["agent"]
        result = self.w.agent(agent)["results"][-1]
        self.assertIn("HW:DONE", self.w.watch_once().stdout)
        self.w.ack_all()
        return result

    def refused(self, reason):
        head = self.w.git("rev-parse", "HEAD").stdout
        r = self.w.hw("merge", BRANCH, str(self.w.repo), check=False)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("refused: ", r.stderr)
        self.assertIn(reason, r.stderr)
        self.assertEqual(self.w.git("rev-parse", "HEAD").stdout, head)  # nothing was merged

    def test_a_merge_waits_for_a_clean_review_and_qa(self):
        self.refused("no review verdict recorded for this code")
        push = self.w.git("push", "origin", BRANCH, cwd=self.worktree, check=False)  # nor may the work leave the worktree
        self.assertIn("no review verdict recorded", push.stderr)

        findings = [{"write": self.FINDINGS, "text": "greeting.txt:1 greets nobody in particular\n"}]
        self.assertEqual(self.gate("review", "blockers", before=findings)["rc"], 0)
        self.refused("is not clean by a non-author (S2, verdict blockers)")
        self.assertEqual(len(self.w.events("findings")), 1)

        self.assertEqual(self.gate("review", "clean")["rc"], 0)
        self.refused("no qa verdict recorded for this code")

        self.assertEqual(self.gate("qa", "clean")["rc"], 0)
        r = self.w.hw("merge", BRANCH, str(self.w.repo), check=False)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(len(self.w.git("rev-list", "--parents", "-n", "1", "HEAD").stdout.split()), 3)  # a merge commit
        self.assertEqual((self.w.repo / "greeting.txt").read_text(), "hello\n")
        self.assertIn("gate passed", self.w.events("merge")[-1])

        # the loop's end: the merged work is landed, so closing removes the worktree
        self.assertIn(f"removed worktree {self.worktree}", self.w.hw("close", "S1").stdout)
        self.assertFalse(self.worktree.exists())

    def test_a_reviewer_that_changed_the_code_gives_no_verdict(self):
        fix = [{"write": "greeting.txt", "text": "hello!\n"}, {"git": ["add", "-A"]}, {"git": ["commit", "-q", "-m", "Fix it myself"]}]
        result = self.gate("review", "clean", before=fix)
        self.assertEqual(result["rc"], 1)
        self.assertIn("whoever changes it is its author", result["out"])
        self.assertEqual(self.w.rows("SELECT verdict FROM sessions WHERE hat='review'"), [{"verdict": None}])
        self.refused("no review verdict recorded for this code")


class FourSteps(LoopCase):
    """plan, build, qa, review: each a session of its own, in that order, on the real commands."""

    PLAN = [[{"plan": ["Add the greeting"], "test_first": True}, FINISH, *done("Planned the greeting", qa="hw-plan check passes")]]
    WORK = [{"write": "greeting.txt", "text": "hello\n"}, {"git": ["add", "-A"]}, {"git": ["commit", "-q", "-m", "Add the greeting"]}]

    def setUp(self):
        super().setUp()
        self.worktree = self.w.worktrees / REPO / "demo"

    def session(self, tid, hat, turns, brief=None):
        """Spawn a session of `hat` that does `turns`; returns the fake agent's state (its prompts and the results of
        its commands) once the watcher reported its DONE, which closes the session's pane."""
        self.w.script(default={"turns": turns})
        s = self.w.agent(self.w.spawn(tid, BRANCH, hat=hat, brief=brief)["agent"])
        self.report = self.w.watch_once().stdout
        self.assertIn("HW:DONE", self.report)
        self.w.ack_all()
        return s

    def refused(self, tid, reason):
        r = self.w.spawn(tid, BRANCH, check=False)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn(reason, r.stderr)

    def planned(self, tid):
        """The plan session of a normal task: it wrote the plan, changed no code and finished."""
        self.refused(tid, f"build waits for the plan: no plan session has finished on T{tid} for T{tid}-demo-plan.md")
        s = self.session(tid, "plan", self.PLAN)
        self.assertEqual(s["results"][-1]["rc"], 0, s["results"][-1]["out"])
        self.assertIn(f"Plan written: check it against the brief before the build (`bin/hw plan check T{tid}`)", self.report)
        self.assertEqual(self.w.git("status", "--porcelain", cwd=self.worktree).stdout, "")
        self.refused(tid, "has not been checked against the brief")

    def build(self, tid, turns, *, scan_before_watch=False):
        """The build session, finished: its DONE wakes nobody, and the review and the QA the conductor starts on it
        wait until `verified_together` (T448)."""
        self.w.script(**{f"build_t{tid}": {"turns": turns}}, default={"turns": [[WAIT]]})
        raised = len(self.w.wakes())
        s = self.w.agent(self.w.spawn(tid, BRANCH, hat="build")["agent"])
        self.assertEqual(s["results"][-1]["rc"], 0, s["results"][-1]["out"])
        if scan_before_watch:
            run_closed_work_check(self.w)
        self.w.watch_ticks(2)
        self.assertEqual(len(self.w.wakes()), raised)
        return s

    def verified_together(self, tid, first=()):
        """qa and review are open at the same time on the finished build (the conductor started them), and each gives
        a clean verdict (`first`: what each does before)."""
        verdict = [
            WAIT,
            *PLANNED,
            *first,
            {"run": ["{bin}/hw-employee", "finish", "--verdict", "clean"]},
            *done("Checked the greeting: clean", qa="read and ran the change"),
        ]
        self.w.script(default={"turns": [verdict]})
        opened = self.w.rows("SELECT hat, status, agent FROM sessions WHERE hat IN ('qa','review') ORDER BY hat")
        self.assertEqual([(s["hat"], s["status"]) for s in opened], [("qa", "running"), ("review", "running")])
        for s in opened:
            self.w.advance(s["agent"])
            self.assertEqual(self.w.agent(s["agent"])["results"][-1]["rc"], 0)
            self.assertIn("HW:DONE", self.w.watch_once().stdout)
            self.w.ack_all()

    def merged(self):
        r = self.w.hw("merge", BRANCH, str(self.w.repo), check=False)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual((self.w.repo / "greeting.txt").read_text(), "hello\n")

    def test_a_task_runs_plan_build_then_qa_and_review_together_and_merges(self):
        tid = self.w.task(size="normal")
        self.w.brief(tid, BRANCH)
        self.planned(tid)
        self.assertIn(f"recorded; a build may start on T{tid}", self.w.hw("plan", "check", f"T{tid}", "ok").stdout)
        build = self.build(tid, [[{"tick": "all"}, *self.WORK, FINISH, *done("Added the greeting", qa="ran it")]])
        self.assertIn("The plan is written:", build["prompts"][0])
        self.assertIn("Start at step 1: Add the greeting", build["prompts"][0])
        self.verified_together(tid)
        self.merged()
        self.assertEqual([e.split()[1] for e in self.w.events("finish")], ["plan", "build", "qa", "review"])

    def test_a_project_whose_gitignore_names_no_cache_folder_runs_the_four_steps_with_nobody_deleting_one(self):
        """Every session's test run left `__pycache__/` in a project without a `.gitignore`; the plan
        session could not finish and the merged worktree could not be removed until the user deleted the folder."""
        self.assertFalse((self.w.repo / ".gitignore").exists())
        tested = {"write": "__pycache__/test_greeting.cpython-314.pyc", "text": "what a test run leaves\n"}
        tid = self.w.task(size="normal")
        self.w.brief(tid, BRANCH)
        plan = self.session(tid, "plan", [[tested, *self.PLAN[0]]])
        self.assertEqual(plan["results"][-1]["rc"], 0, plan["results"][-1]["out"])
        self.w.hw("plan", "check", f"T{tid}", "ok")
        work = [{"write": "greeting.txt", "text": "hello\n"}, {"git": ["add", "greeting.txt"]}, self.WORK[-1], tested]
        self.build(tid, [[{"tick": "all"}, *work, FINISH, *done("Added the greeting", qa="ran it")]])
        self.verified_together(tid, first=[tested])
        self.merged()
        self.assertEqual(self.w.git("status", "--porcelain", cwd=self.worktree).stdout, "?? __pycache__/\n")  # nobody removed it
        self.assertIn(f"removed worktree {self.worktree}", self.w.hw("close", "S2").stdout)  # the build's, with no `force`
        self.assertFalse(self.worktree.exists())

    def test_with_plan_approval_on_the_build_waits_for_the_users_approval(self):
        self.w.hw("configure", "--plan-approval", "on", "--auto-plan-approval", "off")
        tid = self.w.task(size="normal")
        self.w.brief(tid, BRANCH)
        self.planned(tid)
        self.assertIn("plan approval is on and the user has not approved this plan", self.w.hw("plan", "check", f"T{tid}", "ok").stdout)
        self.refused(tid, "plan approval is on and the user has not approved this plan")
        self.w.hw("plan", "approve", f"T{tid}", "yes, build it")
        self.build(tid, [[{"tick": "all"}, *self.WORK, FINISH, *done("Added the greeting", qa="ran it")]])

    def test_a_small_task_runs_build_with_its_own_plan_then_qa_and_review(self):
        tid = self.w.task(size="small")
        self.w.brief(tid, BRANCH)
        build = self.build(
            tid,
            [[{"plan": ["Add the greeting"], "test_first": True}, {"tick": "all"}, *self.WORK, FINISH, *done("Added the greeting", qa="ran it")]],
            scan_before_watch=True,
        )
        self.assertNotIn("The plan is written", build["prompts"][0])
        self.verified_together(tid)
        self.merged()
        self.assertEqual([e.split()[1] for e in self.w.events("finish")], ["build", "qa", "review"])

    def test_qa_and_review_wait_for_a_build_and_a_plan_session_leaves_no_file_behind(self):
        tid = self.w.task(size="normal")
        self.w.brief(tid, BRANCH)
        for hat in ("qa", "review"):
            r = self.w.spawn(tid, BRANCH, hat=hat, check=False)
            self.assertIn(f"{hat} waits until the build is complete: no build has run on T{tid}", r.stderr)
        s = self.session(tid, "plan", [[self.PLAN[0][0], {"write": "x.txt", "text": "left behind\n"}, *self.PLAN[0][1:]]])
        self.assertEqual(s["results"][-1]["rc"], 1)
        self.assertIn("changed during this plan session: a plan session writes the plan file only", s["results"][-1]["out"])
        self.assertEqual(self.w.events("finish"), [])

    def test_a_small_tasks_build_finishes_only_on_a_test_first_plan(self):
        tid = self.w.task(size="small")
        self.w.brief(tid, BRANCH)
        s = self.session(tid, "build", [[{"plan": ["Add the greeting"]}, {"tick": "all"}, *self.WORK, FINISH, *done("Added the greeting", qa="ran it")]])
        self.assertEqual(s["results"][-1]["rc"], 1)
        self.assertIn("no section '## Existing behaviour to protect'; no section '## New tests'", s["results"][-1]["out"])


class FirstRun(LoopCase):
    """A newcomer's first run, in a throwaway copy of this checkout (core only, on `main`) with no profile: `first-run`
    switches the copy's branch, never this one's. On OpenCode the first run ends by quitting and running
    `bin/hw coordinator` again: the walk opens a new coordinator session (`World.coordinator`) as that run leaves it."""

    def setUp(self):
        super().setUp()
        self.checkout = self.w.root / "checkout"
        tracked = subprocess.run(
            ["git", "-C", str(HOME), "ls-files", "-z", "--cached", "--others", "--exclude-standard", "--", ".", ":(exclude)profile"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        for name in filter(None, tracked.split("\0")):
            if (HOME / name).is_file():
                (self.checkout / name).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(HOME / name, self.checkout / name)
        for args in (["init", "-q", "-b", "main"], ["add", "-A"], ["commit", "-q", "-m", "Start"]):
            self.w.git(*args, cwd=self.checkout)
        self.profile = self.checkout / "profile"
        (self.profile / "config").mkdir(parents=True)
        (self.profile / "config" / "settings.json").write_text(json.dumps({"runtime": self.RUNTIME}))  # what bin/hw-setup writes
        if self.RUNTIME == "opencode":
            (self.profile / "config" / "opencode.json").write_text(json.dumps(MODELS["opencode"]))
        self.checks = self.w.root / "account-checks.log"
        shims = self.w.root / "shims"  # an account check or a push would be logged here
        shims.mkdir()
        for tool in ("gh", self.RUNTIME):
            (shims / tool).write_text(f'#!/bin/sh\necho "{tool} $*" >> {self.checks}\nexec {HOME / "tests" / "fakes" / "bin" / tool} "$@"\n')
            (shims / tool).chmod(0o755)
        self.env = self.w.env() | {"HW_PROFILE_DIR": str(self.profile), "PATH": f"{shims}{os.pathsep}{self.w.env()['PATH']}"}

    def hw(self, *args):
        r = subprocess.run(
            [sys.executable, str(self.checkout / "tests" / "fakes" / "run_hw.py"), *args],
            env=self.env,
            capture_output=True,
            text=True,
            timeout=HANG_SECONDS,
            cwd=self.w.root,
        )
        self.assertEqual(r.returncode, 0, f"bin/hw {' '.join(args)}\n{r.stdout}{r.stderr}")
        return r.stdout

    def test_an_empty_profile_reaches_a_first_spawned_worker(self):
        origin_before = self.w.git("ls-remote", "origin").stdout
        self.assertIn("FIRST RUN", self.hw("start"))
        made = self.hw("first-run", "sam")
        if self.RUNTIME == "opencode":
            self.assertIn("quit and run `bin/hw coordinator` again", made)
            self.env |= self.w.coordinator("restarted")
        self.assertIn("lock: held by this session", self.hw("start"))
        self.hw("repo", "add", REPO, f"path={self.w.repo}", f"base={BASE}")
        tid = int(self.hw("task", "add", "title=Add a maintainer line", "size=small").strip().lstrip("T"))
        self.hw("brief", f"T{tid}", f"repo={REPO}", f"base={BASE}", "branch=docs/maintainer-line", "force")
        brief = self.profile / "briefs" / f"T{tid}-{REPO}.md"
        brief.write_text(FILL.sub("none", brief.read_text()))
        self.w.script(default={"turns": []})
        out = self.hw("spawn", f"T{tid}", f"repo={REPO}", f"base={BASE}", "branch=docs/maintainer-line", f"brief={brief}", "hat=build")
        started = json.loads(next(line for line in out.splitlines() if line.startswith("{")))
        worktree = self.w.repo.parent / ".worktrees" / REPO / "maintainer-line"
        self.assertEqual(started["worktree"], str(worktree))
        self.assertEqual(self.w.git("branch", "--show-current", cwd=worktree).stdout.strip(), "docs/maintainer-line")
        self.assertEqual(len(self.w.herdr_calls("agent", "start")), 1)
        self.assertEqual(self.w.git("branch", "--show-current", cwd=self.checkout).stdout.strip(), "profile/sam")
        calls = self.checks.read_text().splitlines()
        worker = {"claude": r"^claude .*-n build-t", "opencode": r"^opencode --server \S+ (--auto )?--session "}[self.RUNTIME]
        self.assertTrue(any(re.search(worker, c) for c in calls), calls)  # the shims saw the worker start
        one_shot = {"claude": r"(^| )-p( |$)", "opencode": r"^opencode (run|auth)( |$)"}[self.RUNTIME]
        self.assertEqual([c for c in calls if c.startswith("gh ") or re.search(one_shot, c)], [])  # no `gh auth`, no one-shot run
        self.assertEqual(self.w.git("ls-remote", "origin").stdout, origin_before)  # nothing pushed


class DatabaseFailure(LoopCase):
    """T400 (drill T398, F4): a database that cannot be read is named in one plain line, and the day's copy restores it."""

    def plain_failure(self, *args):
        r = self.w.hw(*args, check=False)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertNotIn("Traceback", r.stderr)
        self.assertEqual(len(r.stderr.strip().splitlines()), 1, r.stderr)
        return r.stderr

    def test_a_corrupt_database_gives_one_plain_line(self):
        db = self.w.profile / "db" / "hw.db"
        db.parent.mkdir(parents=True, exist_ok=True)
        db.write_bytes(b"not a database at all " * 100)
        for args in (["status"], ["task", "list"], ["watch", "--once"], ["start"]):
            with self.subTest(args=args):
                line = self.plain_failure(*args)
                self.assertIn(f"{db} cannot be read: file is not a database", line)
                self.assertIn("no daily copy yet", line)

    def test_the_daily_copy_restores_the_tasks(self):
        self.w.task("Keep me")
        self.w.hw("start")
        db = self.w.profile / "db" / "hw.db"
        db.write_bytes(b"not a database at all " * 100)
        line = self.plain_failure("task", "list")
        restore = re.search(r"`(cp [^`]+)`", line)
        self.assertTrue(restore, line)
        subprocess.run(shlex.split(restore.group(1)), check=True)
        self.assertIn("Keep me", self.w.hw("task", "list").stdout)


per_runtime(globals(), Upgraded, Record, Brief, Spawn, Watch, Reports, Relay, Answers, Close, Lock, Merge, FourSteps, FirstRun)

if __name__ == "__main__":
    unittest.main()
