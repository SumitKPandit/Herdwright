"""Lessons turned into code: the merge gate (verdicts attach to the code, not the commit), prompt guard, relay-post,
core-sync check. Each gate is tested for the refusal and the allowed case."""

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import _load
import hwchat
import hwgates
import hwlib
from _stamp import stamp_suite
from test_hw_assign import AssignCase
from test_hw_team import TeamCase

HOME = Path(__file__).resolve().parents[1]


class PureGateTests(unittest.TestCase):
    def test_the_gate_check_a_hook_runs_never_sees_the_override(self):
        with patch.dict(os.environ, {"HW_GATE_OVERRIDE": "worker says so"}), patch.object(hwgates.subprocess, "run") as run:
            run.return_value = subprocess.CompletedProcess([], 1, "", "no review")
            self.assertEqual(hwgates.gate_reason(HOME), "no review")
        self.assertNotIn("HW_GATE_OVERRIDE", run.call_args.kwargs["env"])

    def test_prompt_refusal(self):
        self.assertIn("working", hwgates.prompt_refusal("working", False))
        self.assertIsNone(hwgates.prompt_refusal("working", True))
        for state in ("idle", "done", "blocked"):
            self.assertIsNone(hwgates.prompt_refusal(state, False))

    def test_relay_prompt_quotes_the_words_and_the_action(self):
        text = hwgates.relay_prompt("  yes, approve it \n", "gh pr review 12 -R o/r --approve")
        self.assertIn("verbatim:\n    yes, approve it\n", text)
        self.assertIn("gh pr review 12 -R o/r --approve", text)
        with self.assertRaises(ValueError):
            hwgates.relay_prompt("", "x")
        with self.assertRaises(ValueError):
            hwgates.relay_prompt("ok", " ")

    def test_relay_prompt_keeps_quotes_and_lines_in_the_words_unambiguous(self):
        text = hwgates.relay_prompt('say "go"\nthen stop', "post it")
        self.assertIn('    say "go"\n    then stop\n', text)


class GateCase(AssignCase):
    """A branch with a commit, and session rows seeded for build/review/qa."""

    def setUp(self):
        super().setUp()
        (self.worktree / "x.txt").write_text("x\n")
        for cmd in (["config", "user.email", "t@t"], ["config", "user.name", "t"], ["add", "."], ["commit", "-qm", "work"]):
            hwlib.git(self.worktree, *cmd)
        self.sha = hwlib.git(self.worktree, "rev-parse", "HEAD").stdout.strip()
        self.tree = hwlib.core_tree(self.worktree)

    def row(self, hat, verdict=None, tree=None, core_start="same", status="finished", task=20):
        """A session row. A reviewer that left the code alone began with the tree it gave its verdict about (`core_start="same"`)."""
        core_start = tree if core_start == "same" else core_start
        cur = self.conn.execute(
            "INSERT INTO sessions(task_id,repo,base,branch,worktree,agent,status,hat,verdict,verdict_tree,core_start,created_at,updated_at) "
            "VALUES (?,'api','main',?,?,?,?,?,?,?,?,'2026-10-27 10:00','2026-10-27 10:00')",
            (task, self.branch, str(self.worktree), f"{hat}-t{task}", status, hat, verdict, tree, core_start),
        )
        self.conn.commit()
        return cur.lastrowid

    def problems(self, tree=None, **kw):
        if kw.get("suite"):
            kw.setdefault("at", (self.worktree, "HEAD"))
        return hwgates.merge_problems(self.conn, tree or self.tree, **kw)

    def stamp_suite(self, tree=None):
        return stamp_suite(tree or self.tree, self.sha)

    def commit_file(self, name, text):
        """Commit `text` as `name` on the worktree's branch; returns the head's code hash."""
        path = self.worktree / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        hwlib.git(self.worktree, "add", ".")
        hwlib.git(self.worktree, "commit", "-qm", f"change {name}")
        return hwlib.core_tree(self.worktree)

    def reviewed(self):
        self.row("build")
        self.row("review", "clean", self.tree)
        self.row("qa", "clean", self.tree)

    def hw_gate(self, *args, **env):
        """`bin/hw gate <args>` as a program on this world's profile."""
        env = {**{k: v for k, v in os.environ.items() if not k.startswith("HW_")}, "HW_PROFILE_DIR": str(self.profile), **env}
        return subprocess.run([str(HOME / "bin/hw"), "gate", *args], capture_output=True, text=True, env=env)


class MergeGateTests(GateCase):
    def test_refused_without_any_verdict(self):
        self.row("build")
        self.assertEqual(len(self.problems()), 2)

    def test_allowed_with_clean_review_and_qa(self):
        self.row("build")
        self.row("review", "clean", self.tree)
        self.row("qa", "clean", self.tree)
        self.assertEqual(self.problems(), [])

    def test_refused_when_one_hat_is_missing_or_has_blockers(self):
        self.row("build")
        self.row("review", "clean", self.tree)
        self.assertIn("no qa verdict", self.problems()[0])
        self.row("qa", "blockers", self.tree)
        self.assertIn("not clean", self.problems()[0])

    def test_a_later_blockers_verdict_overrides_an_earlier_clean_one(self):
        self.row("build")
        self.row("review", "clean", self.tree)
        self.row("qa", "clean", self.tree)
        self.assertEqual(self.problems(), [])
        self.row("review", "blockers", self.tree)  # a second reviewer, same code
        self.assertIn("review of", self.problems()[0])
        self.row("review", "clean", self.tree)  # and a later clean re-run clears it
        self.assertEqual(self.problems(), [])

    def test_refused_when_the_verdict_was_for_other_code(self):
        self.row("build")
        self.row("review", "clean", "0" * 40)
        self.row("qa", "clean", "0" * 40)
        self.assertEqual(len(self.problems()), 2)

    def test_a_verdict_row_of_an_author_hat_never_counts(self):
        """The author can never review or QA their own task: only a review or qa session's verdict is evidence."""
        for hat in ("build", None):
            self.conn.execute("DELETE FROM sessions")
            self.row(hat, "clean", self.tree)  # forced into the DB: a build/no-hat session carrying a "review" verdict
            self.row("qa", "clean", self.tree)
            self.conn.execute("UPDATE sessions SET hat=? WHERE id=1", (hat,))
            self.assertEqual(len(self.problems()), 1, hat)
            self.assertIn("no review verdict", self.problems()[0])

    def test_a_review_that_changed_the_code_is_not_independent(self):
        self.row("build")
        self.row("review", "clean", self.tree, core_start="1" * 40)  # it began with other code than it judged
        self.row("qa", "clean", self.tree)
        self.assertIn("review of", self.problems()[0])

    def test_the_suite_is_asked_only_when_asked_for(self):
        self.row("build")
        self.row("review", "clean", self.tree)
        self.row("qa", "clean", self.tree)
        self.assertEqual(self.problems(), [])  # a push never needs it
        problems = self.problems(suite=True)
        self.assertEqual(len(problems), 1)
        self.assertIn("the full suite has not passed on this code", problems[0])
        self.assertIn("bin/hw gate suite", problems[0])
        self.stamp_suite()
        self.assertEqual(self.problems(suite=True), [])

    def test_a_suite_stamp_of_older_code_does_not_count(self):
        self.row("review", "clean", self.tree)
        self.row("qa", "clean", self.tree)
        self.stamp_suite("0" * 40)
        self.assertEqual(len(self.problems(suite=True)), 1)

    def test_the_suite_is_asked_besides_review_and_qa_not_instead(self):
        self.stamp_suite()
        self.assertEqual(len(self.problems(suite=True)), 2)  # no review, no qa

    def test_a_commit_of_only_plan_files_keeps_review_and_qa(self):
        self.reviewed()
        tree = self.commit_file("ai-workspace/changes/t1/plan.md", "- [x] 1. done\n")
        self.assertEqual(self.problems(tree), [])

    def test_other_files_in_a_change_folder_are_code(self):
        self.reviewed()
        self.stamp_suite()
        tree = self.commit_file("ai-workspace/changes/t1/plan.md", "- [x] 1. done\n")
        self.assertEqual(self.problems(tree, suite=True), [])
        for name in ("ai-workspace/changes/t1/fix.py", "ai-workspace/changes/t1/package.json", "ai-workspace/context/map.md"):
            hwlib.git(self.worktree, "reset", "-q", "--hard", self.sha)
            self.assertEqual(len(self.problems(self.commit_file(name, "x\n"), suite=True)), 3, name)

    def test_a_secret_added_to_a_plan_file_is_refused(self):
        self.reviewed()
        self.stamp_suite()
        value = "hunter2" * 2
        path = self.worktree / "ai-workspace" / "changes" / "t1" / "plan.md"
        path.parent.mkdir(parents=True)
        # not UTF-8, with a U+2028 ahead of the value: neither may hide it or end in a traceback
        path.write_bytes(b"caf\xe9 \xe2\x80\xa8pass" + f"word = {value}\n".encode())
        tree = self.commit_file("ai-workspace/changes/t1/notes.md", "notes\n")
        problems = self.problems(tree, suite=True)
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("ai-workspace/changes/t1/plan.md:1", problems[0])
        self.assertNotIn(value, problems[0])

    def test_a_record_made_with_other_tools_is_accepted_and_the_gate_names_them(self):
        """The gate compares the code only: another PATH or a tool's update must not ask for a second run of it."""
        self.reviewed()
        stamp = self.stamp_suite()
        record = json.loads(stamp.read_text())
        now, record["tools"]["node"] = record["tools"]["node"], "v0.0.0"
        stamp.write_text(json.dumps(record))
        self.assertEqual(self.problems(suite=True), [])
        with self.assertRaises(SystemExit) as e:
            self.z.cmd_gate(["check", self.branch, str(self.repo), "--suite"])
        self.assertEqual(e.exception.code, 0, self.output.getvalue())
        self.assertIn(f"made with other tools (node: v0.0.0 then, {now} now)", self.output.getvalue())

    def test_a_record_of_a_commit_this_checkout_lacks_is_refused_and_told_what_to_run(self):
        self.reviewed()
        stamp_suite(self.tree, "0" * 40)
        problems = self.problems(suite=True)
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("run `bin/hw gate suite` there", problems[0])

    def test_a_record_without_its_run_is_refused(self):
        self.reviewed()
        stamp = self.stamp_suite()
        for text in ("", "{", "{}", '{"tree": "x", "head": "y", "command": "true"}'):
            stamp.write_text(text)
            problems = self.problems(suite=True)
            self.assertEqual(len(problems), 1, text)
            self.assertIn("the full suite has not passed on this code", problems[0])

    def test_gate_check_command_exit_codes(self):
        self.row("build")
        with self.assertRaises(SystemExit) as e:
            self.z.cmd_gate(["check", self.branch, str(self.repo)])
        self.assertEqual(e.exception.code, 1)
        self.assertIn("merge gate: no review verdict", self.output.getvalue())
        self.row("review", "clean", self.tree)
        self.row("qa", "clean", self.tree)
        with self.assertRaises(SystemExit) as e:
            self.z.cmd_gate(["check", self.branch, str(self.repo)])
        self.assertEqual(e.exception.code, 0)

    def test_merge_command_refuses_then_merges_past_the_gate(self):
        self.row("build")
        with self.assertRaises(SystemExit):
            self.z.cmd_merge([self.branch, str(self.repo)])
        self.assertIn("refused", self.output.getvalue())
        self.assertFalse((self.repo / "x.txt").exists())
        self.row("review", "clean", self.tree)
        self.row("qa", "clean", self.tree)
        with self.assertRaises(SystemExit) as e:
            self.z.cmd_merge([self.branch, str(self.repo)])
        self.assertEqual(e.exception.code, 0)
        self.assertTrue((self.repo / "x.txt").exists())
        self.assertIn("gate passed", self.conn.execute("SELECT text FROM events WHERE kind='merge'").fetchone()[0])

    def test_merge_refuses_a_conflicting_branch_and_leaves_the_checkout_untouched(self):
        self.row("build")
        self.row("review", "clean", self.tree)
        self.row("qa", "clean", self.tree)
        (self.repo / "x.txt").write_text("other\n")
        for cmd in (["add", "."], ["commit", "-qm", "conflicting"]):
            hwlib.git(self.repo, *cmd)
        head = hwlib.git(self.repo, "rev-parse", "HEAD").stdout.strip()
        with self.assertRaises(SystemExit) as e:
            self.z.cmd_merge([self.branch, str(self.repo), "--override", "even overridden"])
        self.assertNotEqual(e.exception.code, 0)
        self.assertEqual(hwlib.git(self.repo, "rev-parse", "HEAD").stdout.strip(), head)
        self.assertEqual(hwlib.git(self.repo, "status", "--porcelain").stdout, "")
        self.assertFalse((self.repo / ".git" / "MERGE_HEAD").exists())
        self.assertIsNone(self.conn.execute("SELECT 1 FROM events WHERE kind='merge'").fetchone())

    def test_a_merge_git_refuses_is_not_logged(self):
        self.row("review", "clean", self.tree)
        self.row("qa", "clean", self.tree)
        (self.repo / "x.txt").write_text("untracked, in the way\n")  # merge-tree cannot see it; git merge refuses
        with self.assertRaises(SystemExit) as e:
            self.z.cmd_merge([self.branch, str(self.repo)])
        self.assertNotEqual(e.exception.code, 0)
        self.assertIsNone(self.conn.execute("SELECT 1 FROM events WHERE kind='merge'").fetchone())

    def test_merge_override_is_logged_with_its_reason(self):
        self.row("build")
        with self.assertRaises(SystemExit) as e:
            self.z.cmd_merge([self.branch, str(self.repo), "--override", "user said so"])
        self.assertEqual(e.exception.code, 0)
        self.assertIn("gate overridden: user said so", self.conn.execute("SELECT text FROM events WHERE kind='merge'").fetchone()[0])

    def test_gate_check_env_override_is_logged(self):
        self.row("build")
        with patch.dict(os.environ, {"HW_GATE_OVERRIDE": "user said so"}), self.assertRaises(SystemExit) as e:
            self.z.cmd_gate(["check", self.branch, str(self.repo)])
        self.assertEqual(e.exception.code, 0)
        self.assertIn("user said so", self.conn.execute("SELECT text FROM events WHERE kind='merge'").fetchone()[0])


class CoreTreeTests(unittest.TestCase):
    """A verdict is about the code outside profile/: a profile-only commit keeps it, any other change replaces it."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name).resolve()
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.email", "t@t")
        self.git("config", "user.name", "t")
        self.write("bin/hw", "core\n")
        self.write("profile.template/profile.md", "template\n")
        self.write("profile/profile.md", "mine\n")
        self.commit("init")

    def git(self, *a):
        return subprocess.run(["git", "-C", str(self.repo), *a], capture_output=True, text=True, check=True).stdout.strip()

    def write(self, name, text):
        path = self.repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    def commit(self, msg):
        self.git("add", ".")
        self.git("commit", "-qm", msg)

    def tree(self, rev="HEAD"):
        return hwlib.core_tree(self.repo, rev)

    def test_a_profile_only_commit_keeps_the_hash_and_a_core_change_replaces_it(self):
        before = self.tree()
        self.write("profile/lessons.md", "learned\n")
        self.write("profile/briefs/T1.md", "brief\n")
        self.commit("profile only")
        self.assertEqual(self.tree(), before)
        self.write("bin/hw", "core changed\n")
        self.commit("core change")
        self.assertNotEqual(self.tree(), before)

    def test_a_template_change_or_a_new_core_file_replaces_it(self):
        before = self.tree()
        self.write("profile.template/profile.md", "template v2\n")
        self.commit("template")
        second = self.tree()
        self.assertNotEqual(second, before)
        self.write("README.md", "new\n")
        self.commit("readme")
        self.assertNotEqual(self.tree(), second)

    def test_it_is_deterministic_and_the_same_for_the_same_code_on_two_branches(self):
        self.git("checkout", "-q", "-b", "other")
        self.write("profile/x.md", "other branch profile\n")
        self.commit("profile on other")
        self.assertEqual(self.tree("other"), self.tree("main"))
        self.assertEqual(self.tree("other"), self.tree("other"))

    def test_a_repo_that_is_not_hw_keeps_its_profile_directory_in_the_hash(self):
        other = self.repo / "other"
        other.mkdir()
        subprocess.run(["git", "-C", str(other), "init", "-q"], check=True)
        (other / "profile").mkdir()
        (other / "profile" / "page.py").write_text("one\n")
        subprocess.run(["git", "-C", str(other), "add", "."], check=True)
        subprocess.run(["git", "-C", str(other), "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "a"], check=True)
        first = hwlib.core_tree(other)
        (other / "profile" / "page.py").write_text("two\n")
        subprocess.run(["git", "-C", str(other), "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qam", "b"], check=True)
        self.assertNotEqual(hwlib.core_tree(other), first)  # no profile.template here: nothing is ignored
        self.assertEqual(
            hwlib.core_tree(other), subprocess.run(["git", "-C", str(other), "rev-parse", "HEAD^{tree}"], capture_output=True, text=True).stdout.strip()
        )

    def test_plan_files_are_left_out_in_any_repository(self):
        self.git("rm", "-qr", "profile.template")
        self.git("commit", "-qm", "not a Herdwright checkout")
        before = self.tree()
        self.assertEqual(before, self.git("rev-parse", "HEAD^{tree}"))  # no change folders: the tree id, as ever
        for name, text in (
            ("ai-workspace/changes/t1/plan.md", "plan\n"),
            ("ai-workspace/changes/t1/plan.md", "ticked\n"),
            ("ai-workspace/changes/t1/shots/a.png", "png\n"),
        ):
            self.write(name, text)
            self.commit("plan file")
            self.assertEqual(self.tree(), before, name)
        self.write("ai-workspace/changes/t1/run.sh", "true\n")
        self.commit("a script")
        self.assertNotEqual(self.tree(), before)

    def test_outside_git_there_is_none(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(hwlib.core_tree(tmp))


class HwCheckoutMergeTests(GateCase):
    """`bin/hw merge` in a Herdwright-shaped checkout: verdicts given at one head survive a profile-only commit after them and
    not a core change (a memory-only merge commit used to force two extra review and QA rounds)."""

    def setUp(self):
        super().setUp()
        self.repo = self.root / "hwcore"
        self.repo.mkdir()
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.email", "t@t")
        self.git("config", "user.name", "t")
        self.write("bin/hw", "core\n")
        self.write("profile.template/profile.md", "template\n")
        self.write("profile/profile.md", "mine\n")
        self.commit("init")
        self.git("checkout", "-q", "-b", self.branch)
        self.write("bin/new.py", "feature\n")
        self.commit("feature")
        self.tree = hwlib.core_tree(self.repo)
        self.sha = self.git("rev-parse", "HEAD")
        self.row("build")
        self.row("review", "clean", self.tree)
        self.row("qa", "clean", self.tree)
        self.stamp = self.stamp_suite()
        self.git("checkout", "-q", "main")

    def git(self, *a):
        return subprocess.run(["git", "-C", str(self.repo), *a], capture_output=True, text=True, check=True).stdout.strip()

    def write(self, name, text):
        path = self.repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    def commit(self, msg):
        self.git("add", ".")
        self.git("commit", "-qm", msg)

    def on_branch(self, name, text, msg):
        self.git("checkout", "-q", self.branch)
        self.write(name, text)
        self.commit(msg)
        self.git("checkout", "-q", "main")

    def merge(self):
        self.output.truncate(0)
        with self.assertRaises(SystemExit) as e:
            self.z.cmd_merge([self.branch, str(self.repo)])
        return e.exception.code

    def test_the_verdicts_pass_at_the_head_they_were_given_at(self):
        self.assertEqual(self.merge(), 0, self.output.getvalue())

    def test_a_profile_only_commit_after_clean_verdicts_keeps_the_merge_passing(self):
        self.on_branch("profile/briefs/T1-findings.md", "later notes\n", "profile: notes after the verdicts")
        self.assertEqual(self.problems(hwlib.core_tree(self.repo, self.branch)), [])
        self.assertEqual(self.merge(), 0, self.output.getvalue())
        self.assertTrue((self.repo / "profile" / "briefs" / "T1-findings.md").exists())

    def test_a_merge_says_which_suite_run_it_relied_on(self):
        stamp_suite(self.tree, self.sha, session="S7")
        self.assertEqual(self.merge(), 0, self.output.getvalue())
        self.assertIn("relied on the full-suite run of S7", self.output.getvalue())
        self.assertIn("relied on the full-suite run of S7", self.conn.execute("SELECT text FROM events WHERE kind='merge'").fetchone()[0])

    def test_a_merge_without_the_suite_stamp_is_refused_and_told_what_to_run(self):
        self.stamp.unlink()
        self.assertEqual(self.merge(), 1)
        self.assertIn("the full suite has not passed on this code", self.output.getvalue())
        self.assertIn("bin/hw gate suite", self.output.getvalue())
        self.assertFalse((self.repo / "bin" / "new.py").exists())

    def test_a_stamp_for_older_code_does_not_let_a_merge_through(self):
        self.stamp.unlink()
        self.stamp_suite("0" * 40)
        self.assertEqual(self.merge(), 1)
        self.assertIn("the full suite has not passed on this code", self.output.getvalue())

    def test_the_users_override_merges_without_the_stamp_and_logs_why(self):
        self.stamp.unlink()
        with self.assertRaises(SystemExit) as e:
            self.z.cmd_merge([self.branch, str(self.repo), "--override", "suite ran elsewhere"])
        self.assertEqual(e.exception.code, 0)
        self.assertIn("gate overridden: suite ran elsewhere", self.conn.execute("SELECT text FROM events WHERE kind='merge'").fetchone()[0])

    def test_gate_check_asks_the_suite_only_with_the_flag(self):
        self.stamp.unlink()
        for flags, code in (((), 0), (("--suite",), 1)):
            with self.assertRaises(SystemExit) as e:
                self.z.cmd_gate(["check", self.branch, str(self.repo), *flags])
            self.assertEqual(e.exception.code, code, flags)
        self.stamp_suite()
        with self.assertRaises(SystemExit) as e:
            self.z.cmd_gate(["check", self.branch, str(self.repo), "--suite"])
        self.assertEqual(e.exception.code, 0)

    def test_a_core_change_after_the_verdicts_fails_the_merge(self):
        self.on_branch("bin/more.py", "changed after review\n", "core change after the verdicts")
        self.assertEqual(self.merge(), 1)
        self.assertIn("no review verdict recorded for this code", self.output.getvalue())
        self.assertFalse((self.repo / "bin" / "new.py").exists())

    def test_a_core_change_still_fails_when_a_profile_commit_follows_it(self):
        self.on_branch("bin/more.py", "changed after review\n", "core change")
        self.on_branch("profile/x.md", "more\n", "profile commit on top")
        self.assertEqual(self.merge(), 1)


class PushGateTests(GateCase):
    def test_enabled_guard_pushes_accept_independent_evidence_and_reject_invalid_evidence(self):
        env = {**os.environ, "HW_PROFILE_DIR": str(self.profile)}
        bare = self.root / "remote.git"
        self.assertTrue(hwlib.git(self.root, "init", "-q", "--bare", str(bare)).ok)
        install = subprocess.run(
            [str(HOME / "bin/hw-guard"), "install", str(self.worktree), "--base", "main", "--gate", "--ticket", "ABC-20"],
            capture_output=True,
            text=True,
            env=env,
        )
        self.assertEqual(install.returncode, 0, install.stderr)
        config = Path(hwlib.git(self.worktree, "rev-parse", "--absolute-git-dir").stdout.strip()) / "hw-hooks/config.json"
        scenarios = ("clean", "no-verdict", "stale", "blockers", "author-hat", "changed-code")
        for scenario in scenarios:
            with self.subTest(scenario=scenario):
                self.conn.execute("DELETE FROM sessions")
                self.conn.commit()
                self.row("build")
                if scenario == "no-verdict":
                    pass
                elif scenario == "author-hat":
                    review = self.row("review", "clean", self.tree)
                    self.row("qa", "clean", self.tree)
                    self.conn.execute("UPDATE sessions SET hat='build' WHERE id=?", (review,))
                    self.conn.commit()
                else:
                    tree = "0" * 40 if scenario == "stale" else self.tree
                    self.row("review", "blockers" if scenario == "blockers" else "clean", tree, core_start="1" * 40 if scenario == "changed-code" else "same")
                    self.row("qa", "clean", tree)
                allowed = scenario == "clean"
                self.assertEqual(self.problems() == [], allowed)
                gate = subprocess.run([str(HOME / "bin/hw"), "gate", "check", self.sha, str(self.worktree)], capture_output=True, text=True, env=env)
                self.assertEqual(gate.returncode, 0 if allowed else 1, gate.stderr)
                before = config.read_bytes()
                self.assertTrue(json.loads(before)["gate"])
                ref = f"refs/heads/{scenario}"
                push = subprocess.run(["git", "-C", str(self.worktree), "push", str(bare), f"HEAD:{ref}"], capture_output=True, text=True, env=env)
                self.assertEqual(push.returncode, 0 if allowed else 1, push.stderr)
                readback = subprocess.run(["git", f"--git-dir={bare}", "show-ref", "--hash", "--verify", ref], capture_output=True, text=True, env=env)
                self.assertEqual(readback.returncode, 0 if allowed else 128, readback.stderr)
                self.assertEqual(readback.stdout.strip(), self.sha if allowed else "")
                self.assertEqual(config.read_bytes(), before)

    def test_the_push_gate_never_asks_for_the_suite(self):
        """A worker pushes its branch for review before any full-suite run: a clean review and qa is all the push needs."""
        self.row("build")
        self.row("review", "clean", self.tree)
        self.row("qa", "clean", self.tree)
        env = {**os.environ, "HW_PROFILE_DIR": str(self.profile)}
        gate = subprocess.run([str(HOME / "bin/hw"), "gate", "check", self.sha, str(self.worktree)], capture_output=True, text=True, env=env)
        self.assertEqual((gate.returncode, gate.stderr), (0, ""))
        with patch.dict(os.environ, {"HW_PROFILE_DIR": str(self.profile)}):
            self.assertIsNone(hwgates.gate_reason(self.worktree, self.sha))


class SuiteStampTests(GateCase):
    """`bin/hw gate suite [dir]`: this checkout's runner runs the tests of `dir` and records that they passed."""

    def setUp(self):
        super().setUp()
        self.runs = self.root / "runs"
        (self.worktree / ".gitignore").write_text("__pycache__/\ntests/.timings.json\n")
        (self.worktree / "profile.template").mkdir()
        (self.worktree / "profile.template" / "profile.md").write_text("template\n")
        (self.worktree / "tests").mkdir()
        (self.worktree / "tests" / "run_parallel.py").write_text("")  # a runner that records nothing and exits 0
        self.small_test()

    def small_test(self, body="pass"):
        """Commit the fixture's one test: it notes in `runs` the folder it ran in, then does `body`."""
        self.tree = self.commit_file(
            "tests/test_small.py",
            "import os, unittest\n"
            "class Small(unittest.TestCase):\n"
            "    def test_it(self):\n"
            f"        open({str(self.runs)!r}, 'a').write(os.getcwd() + '\\n')\n"
            f"        {body}\n",
        )
        self.sha = hwlib.git(self.worktree, "rev-parse", "HEAD").stdout.strip()

    def suite(self, folder=None, *args, **env):
        env = {"HW_TEST_RUN_SLOT": str(self.root / "slot"), **env}
        return self.hw_gate("suite", str(folder or self.worktree), *args, **env)

    def ran(self):
        return self.runs.read_text().splitlines() if self.runs.exists() else []

    def problem(self):
        return hwgates.suite_problem(self.tree, self.worktree, "HEAD")

    def test_a_failing_run_records_nothing_and_exits_1(self):
        self.small_test("self.fail('no')")
        r = self.suite()
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertFalse(hwgates.suite_stamp(self.tree).exists())

    def test_a_dirty_tree_is_refused_without_running_the_suite(self):
        (self.worktree / "x.txt").write_text("changed after the commit\n")
        r = self.suite()
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("uncommitted changes", r.stderr)
        self.assertEqual(self.ran(), [])
        self.assertFalse(hwgates.suite_stamp(self.tree).exists())

    def test_an_uncommitted_profile_file_does_not_stop_the_run(self):
        (self.worktree / "profile").mkdir()
        (self.worktree / "profile" / "notes.md").write_text("mine\n")
        r = self.suite()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_a_clone_of_the_branch_gives_the_stamp_the_worktree_needs(self):
        """A QA session runs the suite in its scratch clone; the merge gate reads the worktree's head."""
        clone = self.root / "clone"
        subprocess.run(["git", "clone", "-q", "--branch", self.branch, str(self.worktree), str(clone)], check=True, capture_output=True)
        r = self.suite(clone)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(hwlib.core_tree(clone), self.tree)
        self.assertIsNone(self.problem())

    def test_gate_suite_on_recorded_code_runs_nothing_and_names_the_run(self):
        self.suite(HW_SESSION="S41")
        r = self.suite()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(len(self.ran()), 1)
        self.assertIn("relied on the full-suite run of S41", r.stdout)

    def test_gate_suite_records_for_a_checkout_whose_runner_records_nothing(self):
        r = self.suite()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual([Path(line).resolve() for line in self.ran()], [(self.worktree / "tests").resolve()])
        self.assertTrue(hwgates.suite_stamp(self.tree).is_file())
        self.assertIsNone(self.problem())

    def test_gate_suite_takes_no_other_command(self):
        r = self.suite(None, "--command", "true")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("usage", r.stderr)
        self.assertFalse(hwgates.suite_stamp(self.tree).exists())

    def test_the_qa_hat_tells_its_session_to_run_it(self):
        self.assertIn("bin/hw gate suite", (HOME / "templates" / "hats" / "qa" / "hat.md").read_text())


class PullRequestGateTests(GateCase):
    """`hwgates.pr_problems`: what a core PR needs: the suite on the head's code, and a clean review and qa for each task
    in the commits it carries (a PR from `main` has a tree no verdict names, so the commits are what is checked)."""

    def commits(self, *subjects):
        return [(f"{n:040x}", subject) for n, subject in enumerate(subjects, 1)]

    def pr_problems(self, *subjects):
        return hwgates.pr_problems(self.conn, self.tree, self.commits(*subjects), (self.worktree, "HEAD"))

    def clean_task(self, task):
        self.row("build", task=task)
        self.row("review", "clean", "t", task=task)
        self.row("qa", "clean", "t", task=task)

    def test_a_head_with_no_suite_stamp_is_refused_and_told_what_to_run(self):
        self.clean_task(7)
        problems = self.pr_problems("T7 | a")
        self.assertEqual(len(problems), 1)
        self.assertIn("the full suite has not passed on this code", problems[0])
        self.assertIn("bin/hw gate suite", problems[0])

    def test_a_stamp_for_older_code_is_refused(self):
        self.clean_task(7)
        self.stamp_suite("0" * 40)
        self.assertEqual(len(self.pr_problems("T7 | a")), 1)

    def test_a_stamped_head_whose_tasks_are_clean_passes(self):
        self.clean_task(7)
        self.clean_task(9)
        self.stamp_suite()
        self.assertEqual(self.pr_problems("T7 | a", "T7 | more", "T9 | b"), [])

    def test_a_commit_of_a_task_without_clean_review_and_qa_is_refused_by_name(self):
        self.stamp_suite()
        self.clean_task(7)
        self.row("build", task=8)
        self.row("review", "clean", "t", task=8)  # no qa
        problems = self.pr_problems("T7 | a", "T8 | b")
        self.assertEqual(len(problems), 1)
        self.assertIn("T8", problems[0])
        self.assertIn("no qa verdict", problems[0])
        self.assertEqual(self.pr_problems("T7 | a"), [])

    def test_a_later_blockers_verdict_or_an_authors_own_verdict_does_not_pass(self):
        self.stamp_suite()
        self.clean_task(8)
        self.row("review", "blockers", "t", task=8)
        problems = self.pr_problems("T8 | b")
        self.assertEqual(len(problems), 1)
        self.assertIn("review of T8 is not clean", problems[0])
        self.row("review", "clean", "t", task=8)  # a later clean round clears it
        self.assertEqual(self.pr_problems("T8 | b"), [])
        self.row("review", "clean", "t", core_start="u", task=8)  # a review that changed the code is its author
        self.assertIn("review of T8 is not clean", self.pr_problems("T8 | b")[0])

    def test_a_commit_naming_no_task_is_not_a_problem(self):
        self.stamp_suite()
        self.clean_task(7)
        self.assertEqual(self.pr_problems("T7 | a", "Fix a typo", "no-ticket | b"), [])

    def test_a_task_without_qa_is_still_refused_beside_commits_naming_no_task(self):
        self.stamp_suite()
        self.clean_task(7)
        self.row("build", task=8)
        self.row("review", "clean", "t", task=8)  # no qa
        problems = self.pr_problems("T7 | a", "Fix a typo", "T8 | b")
        self.assertEqual(len(problems), 1)
        self.assertIn("T8: no qa verdict", problems[0])

    def test_every_problem_is_listed_at_once(self):
        problems = self.pr_problems("T7 | a", "Fix a typo")
        self.assertEqual(len(problems), 3)  # the suite, T7's review and its qa; the typo's commit is none

    def test_the_users_override_passes_and_is_logged_and_a_workers_does_not(self):
        (self.worktree / "y.txt").write_text("y\n")
        for cmd in (["add", "."], ["commit", "-qm", "Fix a typo"]):
            hwlib.git(self.worktree, *cmd)
        args = ("check", "HEAD", str(self.worktree), "--pr", "--base", "main")
        refused = self.hw_gate(*args)
        self.assertEqual(refused.returncode, 1, refused.stdout)
        self.assertIn("the full suite has not passed on this code", refused.stderr)
        overridden = self.hw_gate(*args, HW_GATE_OVERRIDE="the user said so")
        self.assertEqual(overridden.returncode, 0, overridden.stderr)
        self.assertIn("the user said so", " ".join(r[0] for r in self.conn.execute("SELECT text FROM events WHERE kind='merge'")))
        with patch.dict(os.environ, {"HW_PROFILE_DIR": str(self.profile), "HW_GATE_OVERRIDE": "a worker's own"}):
            reason = hwgates.pr_gate_reason(self.worktree, "HEAD", "main")
        self.assertIn("the full suite has not passed on this code", reason)


class MergeHookTests(unittest.TestCase):
    """hooks/reference-transaction in a real throwaway repo; `bin/hw gate check` is a stub that exits with $GATE."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name).resolve()
        (self.repo / "bin").mkdir()
        (self.repo / "bin" / "hw").write_text(
            '#!/bin/sh\n[ "$1 $2" = "gate check" ] && { echo "$*" >> "${GATE_ARGS:-/dev/null}"; exit "${GATE:-1}"; }\nexit 0\n'
        )
        (self.repo / "bin" / "hw").chmod(0o755)
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.email", "t@t")
        self.git("config", "user.name", "t")
        self.git("config", "core.hooksPath", str(Path(__file__).resolve().parents[1] / "hooks"))
        self.commit("a.txt", "init")
        self.git("checkout", "-q", "-b", "profile/me")
        self.git("checkout", "-q", "-b", "feature/x", "main")
        self.commit("b.txt", "feature")
        self.git("checkout", "-q", "profile/me")
        self.commit("c.txt", "profile work")  # diverged, so merges make a merge commit

    def git(self, *a, env=None):
        return subprocess.run(["git", "-C", str(self.repo), *a], capture_output=True, text=True, env={**os.environ, **(env or {})})

    def commit(self, name, msg):
        (self.repo / name).write_text(msg)
        self.git("add", ".")
        self.git("commit", "-qm", msg)

    def test_merge_into_a_profile_branch_is_refused_without_a_clean_gate(self):
        r = self.git("merge", "--no-ff", "-m", "m", "feature/x")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("refused (needs clean review+qa", r.stderr)
        self.assertIn("git reset --hard HEAD", r.stderr)
        self.git("reset", "-q", "--hard", "HEAD")
        self.assertFalse((self.repo / "b.txt").exists())

    def test_the_hook_asks_the_gate_for_the_suite_too(self):
        asked = self.repo.parent / f"{self.repo.name}-asked"
        self.git("merge", "--no-ff", "-m", "m", "feature/x", env={"GATE": "0", "GATE_ARGS": str(asked)})
        self.addCleanup(asked.unlink)
        head = self.git("rev-parse", "feature/x").stdout.strip()
        self.assertEqual(asked.read_text().split(), ["gate", "check", head, "--suite"])

    def test_merge_is_allowed_when_the_gate_passes(self):
        r = self.git("merge", "--no-ff", "-m", "m", "feature/x", env={"GATE": "0"})
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue((self.repo / "b.txt").exists())

    def test_merging_main_into_the_profile_branch_is_not_gated(self):
        self.git("checkout", "-q", "main")
        self.commit("d.txt", "main work")
        self.git("checkout", "-q", "profile/me")
        self.assertEqual(self.git("merge", "--no-ff", "-m", "m", "main").returncode, 0)

    def test_merge_into_main_is_gated_and_other_branches_are_not(self):
        self.git("checkout", "-q", "main")
        self.commit("e.txt", "main moves")
        self.assertNotEqual(self.git("merge", "--no-ff", "-m", "m", "feature/x").returncode, 0)
        self.git("reset", "-q", "--hard", "main")
        self.git("checkout", "-q", "-b", "scratch", "profile/me")
        self.assertEqual(self.git("merge", "--no-ff", "-m", "m", "feature/x").returncode, 0)

    def test_merge_command_skips_only_the_head_it_vetted(self):
        sha = self.git("rev-parse", "feature/x").stdout.strip()
        r = self.git("merge", "--no-ff", "-m", "m", "feature/x", env={"HW_MERGE_GATE_DONE": sha})
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_a_blanket_skip_flag_no_longer_bypasses_the_gate(self):
        for value in ("1", "0" * 40):
            r = self.git("merge", "--no-ff", "-m", "m", "feature/x", env={"HW_MERGE_GATE_DONE": value})
            self.assertNotEqual(r.returncode, 0, value)
            self.git("reset", "-q", "--hard", "HEAD")

    def test_pulling_ones_own_branch_is_not_gated(self):
        # origin holds an earlier commit of profile/me that the local branch has not got: a plain `git pull` merges it
        self.git("branch", "mine-earlier", "profile/me~1")
        self.git("checkout", "-q", "mine-earlier")
        self.commit("f.txt", "earlier work on another machine")
        self.git("update-ref", "refs/remotes/origin/profile/me", "HEAD")
        self.git("checkout", "-q", "profile/me")
        self.assertEqual(self.git("merge", "--no-ff", "-m", "m", "origin/profile/me").returncode, 0)
        self.assertTrue((self.repo / "f.txt").exists())

    def test_a_remote_ref_of_another_branch_does_not_unlock_the_merge(self):
        self.git("update-ref", "refs/remotes/origin/feature/x", "feature/x")
        self.assertNotEqual(self.git("merge", "--no-ff", "-m", "m", "feature/x").returncode, 0)


class MergeHookEndToEndTests(GateCase):
    """The real hook with the real `bin/hw gate check`, a seeded profile DB, verdict rows and the override event."""

    def setUp(self):
        super().setUp()
        self.repo = self.root / "core"
        self.env = {**{k: v for k, v in os.environ.items() if not k.startswith("HW_")}, "HW_PROFILE_DIR": str(self.profile)}
        shutil.copytree(HOME / "bin", self.repo / "bin", ignore=shutil.ignore_patterns("__pycache__"))
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.email", "t@t")
        self.git("config", "user.name", "t")
        self.git("config", "core.hooksPath", str(HOME / "hooks"))
        self.commit("a.txt", "init")
        self.git("checkout", "-q", "-b", self.branch)
        self.commit("b.txt", "feature")
        self.sha = self.git("rev-parse", "HEAD").stdout.strip()
        self.tree = hwlib.core_tree(self.repo, self.sha)
        self.git("checkout", "-q", "-b", "profile/me", "main")
        self.commit("c.txt", "profile work")

    def git(self, *a, env=None):
        return subprocess.run(["git", "-C", str(self.repo), *a], capture_output=True, text=True, env=env or self.env)

    def commit(self, name, msg):
        (self.repo / name).write_text(msg)
        self.git("add", ".")
        self.git("commit", "-qm", msg)

    def merge(self, **extra):
        return self.git("merge", "--no-ff", "-m", "m", self.branch, env={**self.env, **extra})

    def events(self):
        return [r[0] for r in self.conn.execute("SELECT text FROM events WHERE kind='merge'")]

    def test_refused_then_allowed_by_verdicts_then_override_is_logged(self):
        self.row("build")
        r = self.merge()
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("no review verdict recorded", r.stderr)
        self.git("reset", "-q", "--hard", "HEAD")

        self.row("review", "clean", self.tree)
        self.row("qa", "blockers", self.tree)
        self.assertNotEqual(self.merge().returncode, 0)
        self.git("reset", "-q", "--hard", "HEAD")

        r = self.merge(HW_GATE_OVERRIDE="user said so")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("overridden", r.stderr)
        self.assertIn("user said so", " ".join(self.events()))
        self.git("reset", "-q", "--hard", "HEAD~1")

        self.row("qa", "clean", self.tree)
        self.stamp_suite()
        r = self.merge()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue((self.repo / "b.txt").exists())

    def test_a_merge_with_clean_verdicts_waits_for_the_suite_stamp(self):
        self.row("build")
        self.row("review", "clean", self.tree)
        self.row("qa", "clean", self.tree)
        r = self.merge()
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("the full suite has not passed on this code", r.stderr)
        self.git("reset", "-q", "--hard", "HEAD")
        self.stamp_suite()
        self.assertEqual(self.merge().returncode, 0)


class PromptTests(GateCase):
    def setUp(self):
        super().setUp()
        self.sid = self.row("build", status="running")
        self.conn.execute("UPDATE sessions SET pane_id='p1', agent='build-t20' WHERE id=?", (self.sid,))
        self.conn.commit()

    def state(self, value):
        return patch.object(self.z, "live_agents", return_value={"p1": {"agent_status": value}})

    def test_working_session_is_refused_unless_redirect(self):
        with self.state("working"):
            with self.assertRaises(SystemExit):
                self.z.cmd_prompt([f"S{self.sid}", "hello"])
            self.mock_prompt_worker.assert_not_called()
            self.z.cmd_prompt([f"S{self.sid}", "--redirect", "stop and do X"])
        self.assertEqual(self.mock_prompt_worker.call_args.args, ("build-t20", "stop and do X"))

    def test_idle_session_is_prompted_and_logged(self):
        with self.state("idle"):
            self.z.cmd_prompt([str(self.sid), "answer", "from", "the", "user"])
        self.assertEqual(self.mock_prompt_worker.call_args.args[1], "answer from the user")
        self.assertTrue(self.conn.execute("SELECT 1 FROM events WHERE kind='prompt'").fetchone())

    def test_a_session_with_an_answered_question_is_still_prompted(self):
        qid = self.z.add_question(self.conn, 20, self.sid, "Red or blue?")
        self.z.answer_question(self.conn, self.z.question(self.conn, qid), "Blue.")
        self.conn.commit()
        with self.state("idle"):
            self.z.cmd_prompt([f"S{self.sid}", "Blue."])
        self.assertEqual(self.mock_prompt_worker.call_args.args, ("build-t20", "Blue."))

    def test_another_tasks_open_question_does_not_block_a_prompt(self):
        self.conn.execute("INSERT INTO questions(task_id,question,asked_at) VALUES (21,'Other task?',?)", ("2026-10-27 10:00",))
        self.conn.commit()
        with self.state("idle"):
            self.z.cmd_prompt([f"S{self.sid}", "hello"])
        self.assertEqual(self.mock_prompt_worker.call_args.args, ("build-t20", "hello"))

    def test_a_prompt_puts_a_finished_or_waiting_session_back_to_running(self):
        """A session sent back after its DONE is working again (T457): its next DONE is read before it is closed. One
        waiting on the user with no open question works again too (T456: it holds a slot again)."""
        for before, after in (("finished", "running"), ("running", "running"), ("waiting_user", "running")):
            with self.subTest(before):
                self.conn.execute("UPDATE sessions SET status=? WHERE id=?", (before, self.sid))
                self.conn.commit()
                with self.state("idle"):
                    self.z.cmd_prompt([f"S{self.sid}", "Run finish, then report again"])
                self.assertEqual(self.conn.execute("SELECT status FROM sessions WHERE id=?", (self.sid,)).fetchone()[0], after)

    def test_a_sent_back_review_that_runs_finish_is_not_closed_before_its_next_done(self):
        self.conn.execute("UPDATE sessions SET status='finished', hat='review' WHERE id=?", (self.sid,))
        self.conn.commit()
        with self.state("idle"):
            self.z.cmd_prompt([f"S{self.sid}", "Run finish --verdict, then report again"])
        self.conn.execute("INSERT INTO events(task_id, ts, kind, text) VALUES (20,'x','finish',?)", (f"S{self.sid} review",))
        self.conn.commit()
        self.assertEqual(self.z.hwconductor.finished_sessions(self.conn), ([], []))

    def dies(self, call, *texts):
        self.output.seek(0)
        self.output.truncate(0)
        with self.assertRaises(SystemExit) as e:
            call()
        self.assertEqual(e.exception.code, 1)
        for text in texts:
            self.assertIn(text, self.output.getvalue())

    def test_a_session_with_an_open_question_is_refused_and_told_to_relay(self):
        qid = self.z.add_question(self.conn, 20, self.sid, "Red or blue?")
        self.conn.commit()
        with self.state("idle"):
            self.dies(lambda: self.z.cmd_prompt([f"S{self.sid}", "Blue."]), f"Q{qid}", "relay")
        self.mock_prompt_worker.assert_not_called()
        self.assertEqual(self.conn.execute("SELECT status FROM questions WHERE id=?", (qid,)).fetchone()[0], "open")

    def test_a_redirect_to_a_session_with_an_open_question_is_refused_and_told_to_relay(self):
        qid = self.z.add_question(self.conn, 20, self.sid, "Red or blue?")
        self.conn.commit()
        for state_name in ("idle", "working"):  # --redirect is what lets a prompt reach a working session
            with self.state(state_name):
                self.dies(lambda: self.z.cmd_prompt([f"S{self.sid}", "--redirect", "Blue."]), f"Q{qid}", "relay")
            self.mock_prompt_worker.assert_not_called()
        self.assertEqual(self.conn.execute("SELECT status FROM questions WHERE id=?", (qid,)).fetchone()[0], "open")

    def test_a_task_open_question_blocks_prompting_its_sessions(self):
        qid = self.z.add_question(self.conn, 20, None, "Pick a port?")
        self.conn.commit()
        with self.state("idle"):
            self.dies(lambda: self.z.cmd_prompt([f"S{self.sid}", "hello"]), f"Q{qid}", "relay")
        self.mock_prompt_worker.assert_not_called()
        self.assertEqual(self.conn.execute("SELECT status FROM questions WHERE id=?", (qid,)).fetchone()[0], "open")

    def test_relay_post_sends_the_users_words_and_the_action(self):
        words = self.root / "ok.txt"
        words.write_text("Yes, approve PR 7\n")
        with self.state("idle"):
            self.z.cmd_relay_post([f"S{self.sid}", str(words), "--action", "approve PR 7 in o/r"])
        sent = self.mock_prompt_worker.call_args.args[1]
        self.assertIn("verbatim:\n    Yes, approve PR 7\n", sent)
        self.assertIn("approve PR 7 in o/r", sent)
        with self.state("working"):
            with self.assertRaises(SystemExit):
                self.z.cmd_relay_post([f"S{self.sid}", str(words), "--action", "approve PR 7 in o/r"])

    def test_relay_post_print_sends_nothing(self):
        words = self.root / "ok.txt"
        words.write_text("ok to post")
        self.z.cmd_relay_post([f"S{self.sid}", str(words), "--action", "comment", "--print"])
        self.mock_prompt_worker.assert_not_called()
        self.assertIn("ok to post", self.output.getvalue())


def run_script(name, env, *args):
    return subprocess.run(["python3", str(HOME / "bin" / name), *args], capture_output=True, text=True, env=env)


class CoreSyncCheckTests(unittest.TestCase):
    def test_check_lists_unsynced_core_commits_and_exits_1(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            (repo / "bin").mkdir()
            script = repo / "bin" / "hw-core-sync"
            script.write_text((HOME / "bin" / "hw-core-sync").read_text())
            git = lambda *a: subprocess.run(["git", "-C", tmp, *a], check=True, capture_output=True, text=True)
            git("init", "-q", "-b", "main")
            git("config", "user.email", "t@t")
            git("config", "user.name", "t")
            (repo / "a").write_text("a")
            git("add", "a")
            git("commit", "-qm", "init")
            git("checkout", "-qb", "profile/me")
            clean = subprocess.run(["python3", str(script), "--check"], capture_output=True, text=True, cwd=tmp)
            self.assertEqual(clean.returncode, 0)
            (repo / "core.txt").write_text("c")
            git("add", "core.txt")
            git("commit", "-qm", "core change")
            (repo / "profile").mkdir()
            (repo / "profile" / "p.md").write_text("p")
            git("add", "profile")
            git("commit", "-qm", "profile only")
            r = subprocess.run(["python3", str(script), "--check", "--json"], capture_output=True, text=True, cwd=tmp)
            self.assertEqual(r.returncode, 1)
            data = json.loads(r.stdout)
            self.assertEqual(data["count"], 1)
            self.assertGreater(data["oldest"], 0)

    def test_apply_skips_a_commit_whose_change_is_on_main_already_and_says_so(self):
        """A core commit main already holds by another patch (so `git cherry` cannot tell) made an empty
        cherry-pick, and --apply stopped there; it is skipped now and the commits around it are picked."""
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            git = lambda *a: subprocess.run(["git", "-C", tmp, *a], check=True, capture_output=True, text=True)
            git("init", "-q", "-b", "main")
            git("config", "user.email", "t@t")
            git("config", "user.name", "t")
            (repo / "bin").mkdir()
            script = repo / "bin" / "hw-core-sync"
            script.write_text((HOME / "bin" / "hw-core-sync").read_text())
            (repo / "a").write_text("1\n")
            git("add", ".")
            git("commit", "-qm", "init")
            git("checkout", "-qb", "profile/me")
            for name, text in (("before", "x\n"), ("a", "2\n"), ("after", "y\n")):
                (repo / name).write_text(text)
                git("add", name)
                git("commit", "-qm", f"core {name}")
            on_profile = git("rev-parse", "HEAD~1").stdout.strip()
            git("checkout", "-q", "main")
            (repo / "a").write_text("2\n")
            (repo / "other").write_text("o\n")  # a different patch with the same change to `a`
            git("add", ".")
            git("commit", "-qm", "main got it its own way")
            git("checkout", "-q", "profile/me")
            r = subprocess.run(["python3", str(script), "--apply"], capture_output=True, text=True, cwd=tmp)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn(f"skipped {on_profile[:9]}: its change is already on main (the cherry-pick was empty)", r.stdout)
            self.assertIn("cherry-picked 2 commit(s) onto main", r.stdout)
            self.assertEqual(git("log", "--format=%s", "main").stdout.split("\n")[:2], ["core after", "core before"])

    def test_push_to_a_public_remote_is_refused_on_a_deny_listed_term(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = root / "repo"
            git = lambda *a: subprocess.run(["git", "-C", str(repo), *a], check=True, capture_output=True, text=True)
            repo.mkdir()
            git("init", "-q", "-b", "main")
            git("config", "user.email", "t@t")
            git("config", "user.name", "t")
            (repo / "bin").mkdir()
            (repo / "bin" / "hw-core-sync").write_text((HOME / "bin" / "hw-core-sync").read_text())
            (repo / "bin" / "hw-public-push").symlink_to(HOME / "bin" / "hw-public-push")
            (repo / "a").write_text("1\n")
            git("add", ".")
            git("commit", "-qm", "init")
            git("init", "-q", "--bare", str(root / "public.git"))
            git("remote", "add", "public", str(root / "public.git"))
            git("push", "-q", "public", "main")
            git("checkout", "-qb", "profile/me")
            (repo / "core.txt").write_text("for acme\n")
            git("add", "core.txt")
            git("commit", "-qm", "core change")
            profile = root / "profile"
            (profile / "config").mkdir(parents=True)
            (profile / "config" / "settings.json").write_text(json.dumps({"guard": {"public_remotes": ["*/public.git"]}}))
            (profile / "config" / "public-deny-list.txt").write_text("acme\n")
            pushed_before = git("ls-remote", "public", "main").stdout
            env = {**os.environ, "HW_PROFILE_DIR": str(profile)}
            r = subprocess.run(
                ["python3", str(repo / "bin" / "hw-core-sync"), "--apply", "--push", "--remote", "public"], capture_output=True, text=True, cwd=repo, env=env
            )
            self.assertNotEqual(r.returncode, 0, r.stdout)
            self.assertIn("core.txt:1: matches 'acme'", r.stderr)
            self.assertEqual(git("ls-remote", "public", "main").stdout, pushed_before)

    def test_apply_without_push_writes_no_remote(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = root / "repo"
            git = lambda *a: subprocess.run(["git", "-C", str(repo), *a], check=True, capture_output=True, text=True)
            repo.mkdir()
            git("init", "-q", "-b", "main")
            git("config", "user.email", "t@t")
            git("config", "user.name", "t")
            (repo / "bin").mkdir()
            (repo / "bin" / "hw-core-sync").write_text((HOME / "bin" / "hw-core-sync").read_text())
            (repo / "a").write_text("1\n")
            git("add", ".")
            git("commit", "-qm", "init")
            git("init", "-q", "--bare", str(root / "origin.git"))
            git("remote", "add", "origin", str(root / "origin.git"))
            git("push", "-q", "origin", "main")
            git("checkout", "-qb", "profile/me")
            (repo / "core.txt").write_text("c\n")
            git("add", "core.txt")
            git("commit", "-qm", "core change")
            before = git("ls-remote", "origin").stdout
            r = subprocess.run(["python3", str(repo / "bin" / "hw-core-sync"), "--apply"], capture_output=True, text=True, cwd=repo)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertEqual(git("log", "-1", "--format=%s", "main").stdout.strip(), "core change")
            self.assertEqual(git("ls-remote", "origin").stdout, before)

    def test_a_commit_of_a_file_that_is_not_utf8_reaches_main(self):
        with tempfile.TemporaryDirectory() as tmp:
            git = lambda *a: subprocess.run(["git", "-C", tmp, *a], check=True, capture_output=True).stdout
            git("init", "-q", "-b", "main")
            git("config", "user.email", "t@t")
            git("config", "user.name", "t")
            script = Path(tmp) / "bin" / "hw-core-sync"  # a copy: the script checks the repo it lives in
            script.parent.mkdir()
            script.write_text((HOME / "bin" / "hw-core-sync").read_text())
            git("add", ".")
            git("commit", "-qm", "init")
            git("checkout", "-qb", "profile/me")
            (Path(tmp) / "logo.bin").write_bytes(b"\x89PNG\n")
            git("add", "logo.bin")
            git("commit", "-qm", "add a logo")
            r = subprocess.run(["python3", str(script), "--apply"], capture_output=True, text=True, cwd=tmp)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertEqual(git("show", "main:logo.bin"), b"\x89PNG\n")

    def test_check_exits_2_off_a_profile_branch_so_callers_can_tell_it_from_waiting_commits(self):
        with tempfile.TemporaryDirectory() as tmp:
            git = lambda *a: subprocess.run(["git", "-C", tmp, *a], check=True, capture_output=True, text=True)
            git("init", "-q", "-b", "main")
            (Path(tmp) / "bin").mkdir()
            script = Path(tmp) / "bin" / "hw-core-sync"  # a copy: the script checks the repo it lives in
            script.write_text((HOME / "bin" / "hw-core-sync").read_text())
            r = subprocess.run(["python3", str(script), "--check"], capture_output=True, text=True, cwd=tmp)
            self.assertEqual(r.returncode, 2)
            self.assertIn("profile branch", r.stderr)


class CoreSyncMergeResolutionTests(unittest.TestCase):
    """A task branch that merged the profile branch in to resolve a conflict: the resolution lives only in that merge
    commit, which hw-core-sync never picks, so picking the task's own commit onto main conflicts."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name)
        (self.repo / "bin").mkdir()
        self.script = self.repo / "bin" / "hw-core-sync"  # a copy: the script works on the repo it lives in
        self.script.write_text((HOME / "bin" / "hw-core-sync").read_text())
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.email", "t@t")
        self.git("config", "user.name", "t")
        self.commit("init", {"a": "1\n2\n3\n", "c": "1\n2\n3\n4\n5\n", "x": "x\n"})
        self.git("checkout", "-qb", "profile/me")
        self.commit("profile", {"profile/p.md": "p\n"})
        self.git("checkout", "-qb", "task/t")  # cut before core commit A
        self.git("checkout", "-q", "profile/me")
        self.commit("Core A", {"a": "A\n2\n3\n"})
        self.assertEqual(self.sync().returncode, 0)  # A is synced and main merged back

    def git(self, *args, check=True):
        r = subprocess.run(["git", "-C", str(self.repo), *args], capture_output=True, text=True)
        if check:
            self.assertEqual(r.returncode, 0, f"git {' '.join(args)}\n{r.stdout}{r.stderr}")
        return r

    def commit(self, message, files, date=None):
        for path, text in files.items():
            (self.repo / path).parent.mkdir(parents=True, exist_ok=True)
            (self.repo / path).write_text(text)
        self.git("add", "-A")
        dated = {"GIT_COMMITTER_DATE": date, "GIT_AUTHOR_DATE": date} if date else {}
        subprocess.run(["git", "-C", str(self.repo), "commit", "-qm", message], check=True, capture_output=True, env={**os.environ, **dated})
        return self.git("rev-parse", "HEAD").stdout.strip()

    def sync(self):
        return subprocess.run(["python3", str(self.script), "--apply"], capture_output=True, text=True, cwd=self.repo)

    def task_merged_with_a_resolution(self, resolution):
        """Commit B on the task branch changes A's line; merging the profile branch in conflicts and merge commit M
        resolves it with `resolution` (path -> text); the task branch is then merged into the profile branch."""
        self.git("checkout", "-q", "task/t")
        self.commit("Core B", {"a": "B\n2\n3\n", "b.txt": "b\n"})
        self.assertNotEqual(self.git("merge", "-q", "profile/me", check=False).returncode, 0)  # the conflict in `a`
        merge = self.commit("Merge branch 'profile/me' into task/t\n\nKeep both A and B.", resolution)
        self.git("checkout", "-q", "profile/me")
        self.git("merge", "-q", "--no-ff", "-m", "Merge task/t", "task/t")
        return merge

    def core_diff(self):
        return self.git("diff", "--name-only", "main", "profile/me", "--", ".", ":(exclude)profile").stdout.split()

    def test_apply_takes_the_resolution_of_a_merge_commit_for_a_conflicting_pick(self):
        merge = self.task_merged_with_a_resolution({"a": "AB\n2\n3\n", "x": "x2\n"})  # x: changed in M itself
        main_before = self.git("rev-parse", "main").stdout.strip()
        r = self.sync()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.core_diff(), [])
        self.assertEqual(self.git("show", "main:a").stdout, "AB\n2\n3\n")
        picked = self.git("log", "--format=%s", f"{main_before}..main").stdout.splitlines()
        self.assertEqual(picked, ["Merge branch 'profile/me' into task/t", "Core B"])  # one per commit, then M's rest
        carried = self.git("show", "--name-only", "--format=%B", "main").stdout
        self.assertIn("Keep both A and B.", carried)
        self.assertIn(f"merge commit {merge}", carried)
        self.assertEqual(self.git("show", "--name-only", "--format=", "main").stdout.split(), ["x"])
        self.assertRegex(r.stdout, r"resolved +\w{9} Core B: took profile/me's version of a ")
        self.assertRegex(r.stdout, rf"carried +\w{{9}} what merge commit {merge[:9]} changed outside profile/: x\n")
        self.assertIn("main's files outside profile/ now match profile/me", r.stdout)
        self.assertIn("merged main back into profile/me", r.stdout)
        self.assertEqual(self.git("merge-base", "--is-ancestor", "main", "profile/me", check=False).returncode, 0)

    def test_apply_refuses_when_main_would_differ_outside_what_merge_commits_changed(self):
        self.git("checkout", "-q", "main")
        self.commit("main's own change", {"c": "1\n2\n3\n4\nmain\n"})  # never merged back into the profile branch
        self.git("checkout", "-q", "profile/me")
        self.commit("Core C", {"c": "core\n2\n3\n4\n5\n"})  # picks cleanly onto main: the result is neither side's
        main_before = self.git("rev-parse", "main").stdout.strip()
        r = self.sync()
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn(
            "main's files outside profile/ would differ from profile/me's in c, which no merge commit since the last sync changed: refused; main is unchanged",
            r.stderr,
        )
        self.assertEqual(self.git("rev-parse", "main").stdout.strip(), main_before)

    def test_a_conflict_no_merge_commit_resolved_is_still_aborted(self):
        self.git("checkout", "-q", "main")
        self.commit("main's own change", {"a": "M\n2\n3\n"})
        self.git("checkout", "-q", "profile/me")
        self.commit("Core D", {"a": "D\n2\n3\n"})
        main_before = self.git("rev-parse", "main").stdout.strip()
        r = self.sync()
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("cherry-pick onto main failed and was aborted; main is unchanged", r.stderr)
        self.assertIn("main has commits profile/me has not merged", r.stderr)
        self.assertEqual(self.git("rev-parse", "main").stdout.strip(), main_before)

    def test_a_conflict_no_merge_commit_resolved_is_aborted_when_main_is_merged(self):
        skipped = self.commit("Core S, never for main", {"a": "S\n2\n3\n"})
        r = subprocess.run(["python3", str(self.script), "--apply", "--skip", skipped[:9]], capture_output=True, text=True, cwd=self.repo)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)  # S stays off main; main is merged back
        self.commit("Core E", {"a": "E\n2\n3\n"})  # conflicts on main, which lacks S; no merge commit resolved it
        main_before = self.git("rev-parse", "main").stdout.strip()
        r = self.sync()
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("no merge commit on profile/me since the last sync changed a", r.stderr)
        self.assertEqual(self.git("rev-parse", "main").stdout.strip(), main_before)

    def test_a_commit_skipped_on_purpose_is_not_held_against_the_sync(self):
        skipped = self.commit("Core S, never for main", {"c": "secret\n2\n3\n4\n5\n"})
        self.commit("Core E", {"x": "e\n"})
        r = subprocess.run(["python3", str(self.script), "--apply", "--skip", skipped[:9]], capture_output=True, text=True, cwd=self.repo)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.git("show", "main:c").stdout, "1\n2\n3\n4\n5\n")
        self.assertEqual(self.git("show", "main:x").stdout, "e\n")

    def main_ahead(self, files):
        """main gets a change the profile branch has not merged back (e.g. `git branch -f main origin/main`)."""
        self.git("checkout", "-q", "main")
        self.commit("upstream change fetched into main", files)
        self.git("checkout", "-q", "profile/me")
        return self.git("rev-parse", "main").stdout.strip()

    def test_a_conflict_is_not_resolved_over_mains_unmerged_change(self):
        main_before = self.main_ahead({"a": "A\n2\nU\n"})
        self.task_merged_with_a_resolution({"a": "AB\n2\n3\n"})
        r = self.sync()
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("cherry-pick onto main failed and was aborted; main is unchanged", r.stderr)
        self.assertIn("main has commits profile/me has not merged, so its version is not the reviewed result: merge main into profile/me, then rerun", r.stderr)
        self.assertEqual(self.git("rev-parse", "main").stdout.strip(), main_before)

    def test_a_merge_commits_change_is_not_carried_over_mains_unmerged_change(self):
        main_before = self.main_ahead({"x": "x\nU\n"})
        self.task_merged_with_a_resolution({"a": "AB\n2\n3\n", "x": "x2\n"})
        r = self.sync()
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("main has commits profile/me has not merged", r.stderr)
        self.assertEqual(self.git("rev-parse", "main").stdout.strip(), main_before)
        self.assertEqual(self.git("show", "main:x").stdout, "x\nU\n")

    def test_a_later_commit_on_a_resolved_path_keeps_its_own_commit(self):
        self.task_merged_with_a_resolution({"a": "AB\n2\n3\n"})
        self.commit("Core E", {"a": "AB\n2\nE\n"})
        main_before = self.git("rev-parse", "main").stdout.strip()
        r = self.sync()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.core_diff(), [])
        picked = self.git("log", "--format=%s", f"{main_before}..main").stdout.splitlines()
        self.assertEqual(picked, ["Core E", "Core B"])
        self.assertEqual(self.git("show", "main~1:a").stdout, "AB\n2\n3\n")  # B as M resolved it, without E
        self.assertNotIn("already on main", r.stdout)
        self.assertIn("cherry-picked 2 commit(s) onto main", r.stdout)

    def test_a_conflict_left_to_a_skipped_commit_names_it(self):
        self.task_merged_with_a_resolution({"a": "AB\n2\n3\n"})
        skipped = self.commit("Core S, never for main", {"a": "AB\n2\nS\n"})
        r = subprocess.run(["python3", str(self.script), "--apply", "--skip", skipped[:9]], capture_output=True, text=True, cwd=self.repo)
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn(f"a is also changed by {skipped[:9]}, skipped with --skip: taking the branch's version would bring it along", r.stderr)

    def test_commits_merged_in_from_a_task_branch_are_synced_once(self):
        """The task's commit is older than the profile commit made after it, so the last commit listed is the profile
        one, which does not hold the task's commit: the sync point must be the branch's tip."""
        self.git("checkout", "-q", "task/t")
        self.commit("Core B", {"b.txt": "b\n"}, date="2001-01-01T00:00:00")
        self.git("checkout", "-q", "profile/me")
        self.commit("profile after", {"profile/q.md": "q\n"}, date="2002-01-01T00:00:00")
        self.git("merge", "-q", "--no-ff", "-m", "Merge task/t", "task/t")
        r = self.sync()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("cherry-picked 1 commit(s) onto main", r.stdout)
        again = subprocess.run(["python3", str(self.script)], capture_output=True, text=True, cwd=self.repo)
        self.assertEqual(again.stdout.strip(), "nothing new since the last sync")

    def test_a_commit_main_holds_after_main_was_merged_back_is_not_picked_again(self):
        """main is merged into the branch, so `git cherry` cannot see main's copy: a stale sync point lists the
        original again, and picking it again would conflict."""
        stale = self.git("rev-parse", "HEAD").stdout.strip()
        b = self.commit("Core B", {"a": "B\n2\n3\n"})
        self.assertEqual(self.sync().returncode, 0)
        self.git("update-ref", "refs/hw/core-sync/profile/me", stale)
        main_before = self.git("rev-parse", "main").stdout.strip()
        r = self.sync()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertRegex(r.stdout, rf"on-main +{b[:9]} Core B")
        self.assertEqual(self.git("rev-parse", "main").stdout.strip(), main_before)

    def test_a_pick_that_conflicts_in_a_hook_does_not_run_the_conflicted_hook(self):
        """core.hooksPath=hooks is relative: in the temporary worktree of main, git would run the hook the pick just
        left with conflict markers. The checkout's own hooks run instead."""
        hook = "#!/bin/sh\nexit 0\n"
        self.git("checkout", "-q", "main")
        self.commit("hook", {"hooks/reference-transaction": hook})
        (self.repo / "hooks" / "reference-transaction").chmod(0o755)
        self.git("commit", "-qam", "hook executable")
        self.git("checkout", "-q", "profile/me")
        self.git("merge", "-q", "main")
        self.git("config", "core.hooksPath", "hooks")
        self.git("checkout", "-q", "main")
        self.commit("main's hook", {"hooks/reference-transaction": "#!/bin/sh\n# main\nexit 0\n"})
        self.git("checkout", "-q", "profile/me")
        self.commit("branch's hook", {"hooks/reference-transaction": "#!/bin/sh\n# branch\nexit 0\n"})
        main_before = self.git("rev-parse", "main").stdout.strip()
        r = self.sync()
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("cherry-pick onto main failed and was aborted; main is unchanged", r.stderr)
        self.assertNotIn("reference-transaction", r.stderr.replace("hooks/reference-transaction\n", ""))
        self.assertEqual(self.git("rev-parse", "main").stdout.strip(), main_before)
        self.assertEqual(self.git("worktree", "list", "--porcelain").stdout.count("worktree "), 1)

    def test_a_result_that_would_carry_the_profile_is_refused(self):
        sync = _load.load("hw-core-sync")
        self.assertIsNone(sync.outcome_problem("profile/me", ["a", "x"], []))
        self.assertEqual(
            sync.outcome_problem("profile/me", ["a", "profile/p.md"], []),
            "the sync would carry profile/p.md under profile/ onto main: refused; main is unchanged",
        )


class CoreSyncLeftOutTests(unittest.TestCase):
    """Change folders (ai-workspace/changes/) never go to main, but unlike profile/ they do not stop the sync: a commit
    is picked without them."""

    setUp, git, commit, sync, core_diff = (
        CoreSyncMergeResolutionTests.setUp,
        CoreSyncMergeResolutionTests.git,
        CoreSyncMergeResolutionTests.commit,
        CoreSyncMergeResolutionTests.sync,
        CoreSyncMergeResolutionTests.core_diff,
    )

    def test_a_mixed_commit_is_picked_without_its_change_folder(self):
        sha = self.commit("Add context and plan", {"ai-workspace/context/c.md": "c\n", "ai-workspace/changes/x/plan.md": "p\n"})
        r = self.sync()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.git("show", "main:ai-workspace/context/c.md").stdout, "c\n")
        self.assertEqual(self.git("ls-tree", "-r", "--name-only", "main", "ai-workspace/changes").stdout, "")
        self.assertEqual(self.git("log", "-1", "--format=%B", "main").stdout.strip(), f"Add context and plan\n\n(cherry picked from commit {sha})")
        self.assertEqual(self.git("show", "profile/me:ai-workspace/changes/x/plan.md").stdout, "p\n")  # merged back, kept

    def test_a_change_folder_only_commit_is_left_out(self):
        sha = self.commit("Record plan progress", {"ai-workspace/changes/x/plan.md": "p\n"})
        main_before = self.git("rev-parse", "main").stdout.strip()
        r = self.sync()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertRegex(r.stdout, rf"left-out +{sha[:9]} Record plan progress")
        self.assertEqual(self.git("rev-parse", "main").stdout.strip(), main_before)

    def test_a_later_commit_touching_both_syncs_without_conflict(self):
        self.commit("Add context and plan", {"ai-workspace/context/c.md": "c\n", "ai-workspace/changes/x/plan.md": "p\n"})
        self.assertEqual(self.sync().returncode, 0)
        self.commit("Change both", {"ai-workspace/context/c.md": "c2\n", "ai-workspace/changes/x/plan.md": "p2\n"})
        r = self.sync()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("cherry-picked 1 commit(s) onto main", r.stdout)
        self.assertEqual(self.git("show", "main:ai-workspace/context/c.md").stdout, "c2\n")
        self.assertEqual(self.core_diff(), ["ai-workspace/changes/x/plan.md"])

    def test_a_result_that_would_carry_a_change_folder_is_refused(self):
        sync = _load.load("hw-core-sync")
        self.assertEqual(
            sync.outcome_problem("profile/me", ["a", "ai-workspace/changes/x/plan.md"], []),
            "the sync would carry ai-workspace/changes/x/plan.md onto main, which it leaves out: refused; main is unchanged",
        )


class SessionRefTests(unittest.TestCase):
    def test_session_ref(self):
        z = _load.load("hw")
        self.assertEqual(z.session_ref("S61"), "61")
        self.assertEqual(z.session_ref("61"), "61")
        self.assertEqual(z.session_ref("Sam"), "Sam")  # an agent name that starts with S
        self.assertEqual(z.session_ref("quill-t25"), "quill-t25")


if __name__ == "__main__":
    unittest.main()


class ChatLineTests(TeamCase, GateCase):
    """T501: a merge is said in the team chat of its task, by the coordinator."""

    def test_a_merge_posts_zeds_line(self):
        self.teammate("maya")
        build = self.row("build")
        self.conn.execute("UPDATE sessions SET teammate='maya' WHERE id=?", (build,))
        self.row("review", "clean", self.tree)
        self.row("qa", "clean", self.tree)
        with self.assertRaises(SystemExit) as e:
            self.z.cmd_merge([self.branch, str(self.repo)])
        self.assertEqual(e.exception.code, 0)
        thread = hwchat.thread(self.conn, 20)
        self.assertEqual(
            [(m["speaker"], m["text"]) for m in thread][1:], [(hwchat.COORDINATOR, hwchat.WORDS["merged"].format(branch=self.branch, into="main"))]
        )
