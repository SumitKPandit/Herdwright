"""The git hooks in hooks/ (installed by bin/hw-setup as core.hooksPath), run by git itself in a throwaway copy of a
Herdwright checkout: `main` holds core only, the always-loaded files have a word budget, and a merge into `main` or a profile
branch needs a clean review and QA.

The copy links to this checkout's hooks/ and bin/ and has a `main` with core files, a worker's branch `task/work` cut
from it, and a profile branch `profile/me` (checked out) with a profile in profile/. So git runs the real hooks, and
they call the real `bin/hw` on the copy's profile."""

import json
import shutil
import sqlite3
import subprocess
import tempfile
import unittest
from pathlib import Path

import _load  # noqa: F401 (puts bin/lib on the path)
import hwlib
from _e2e import clean_env
from _stamp import stamp_suite

HOME = Path(__file__).resolve().parents[1]
PROFILE_BRANCH = "profile/me"


TEMPLATE = None  # the checkout every test copies, built once (setUpModule)


def setUpModule():
    global TEMPLATE
    tmp = tempfile.TemporaryDirectory()
    unittest.addModuleCleanup(tmp.cleanup)
    TEMPLATE = repo = Path(tmp.name).resolve() / "hw"
    env = clean_env(repo.parent / "home", HW_PROFILE_DIR=str(repo / "profile"))

    def git(*args):
        subprocess.run(["git", *args], cwd=repo, env=env, check=True, capture_output=True)

    repo.mkdir()
    for shared in ("hooks", "bin"):  # links, not copies: the hooks and the `bin/hw` they call are this checkout's own files
        (repo / shared).symlink_to(HOME / shared)
    shutil.copy(HOME / ".gitignore", repo / ".gitignore")
    (repo / "profile.template").mkdir()
    (repo / "profile.template" / "profile.md").write_text("# Profile template\n")
    (repo / "manual.md").write_text("# Operating manual\n")
    (repo / "AGENTS.md").write_text("# Repo\n")
    (repo / "CLAUDE.md").write_text("@AGENTS.md\n")
    git("init", "-q", "-b", "main")
    git("config", "core.hooksPath", "hooks")  # what bin/hw-setup does
    git("add", "-A")
    git("commit", "-q", "-m", "Core")
    git("checkout", "-q", "-b", "task/work")  # a worker's branch, cut from main
    (repo / "feature.txt").write_text("work\n")
    git("add", "-A")
    git("commit", "-q", "-m", "Do the work")
    git("checkout", "-q", "-b", PROFILE_BRANCH, "main")
    (repo / "profile").mkdir()
    (repo / "profile" / "profile.md").write_text("# A profile\n")
    git("add", "-A")
    git("commit", "-q", "-m", "Profile")


class HookCase(unittest.TestCase):
    """Each test works in its own copy of the template checkout."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.repo = self.root / "hw"
        self.env = clean_env(self.root / "home", HW_PROFILE_DIR=str(self.repo / "profile"))  # where a checkout keeps it
        shutil.copytree(TEMPLATE, self.repo, symlinks=True)

    def git(self, *args, check=True, **env):
        r = subprocess.run(["git", *args], cwd=self.repo, env=self.env | env, capture_output=True, text=True)
        if check:
            self.assertEqual(r.returncode, 0, f"git {' '.join(args)}\n{r.stdout}{r.stderr}")
        return r

    def write(self, path, text):
        (self.repo / path).parent.mkdir(parents=True, exist_ok=True)
        (self.repo / path).write_text(text)

    def commit(self, message, check=True):
        self.git("add", "-A")
        return self.git("commit", "-q", "-m", message, check=check)

    def head(self, ref="HEAD"):
        return self.git("rev-parse", ref).stdout.strip()


class PreCommit(HookCase):
    def test_main_takes_core_but_no_profile(self):
        self.git("checkout", "-q", "main")
        before = self.head()
        self.write("profile/notes.md", "mine\n")
        r = self.commit("Profile on main", check=False)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("refusing to commit profile/ on main", r.stderr)
        self.assertIn("profile/notes.md", r.stderr)
        self.assertEqual(self.head(), before)

        self.git("reset", "-q")
        self.write("README.md", "core\n")
        self.git("add", "README.md")
        self.git("commit", "-q", "-m", "Core only")
        self.assertNotEqual(self.head(), before)

    def test_a_profile_branch_takes_profile_and_core(self):
        self.write("profile/notes.md", "mine\n")
        self.write("README.md", "core\n")
        self.commit("Both, on the profile branch")
        self.assertEqual(self.git("show", "--name-only", "--format=").stdout.split(), ["README.md", "profile/notes.md"])

    def test_the_always_loaded_files_have_a_word_budget(self):
        self.write("profile/config/settings.json", json.dumps({"context_budget_words": 5}))
        self.commit("A budget of five words")  # touches no always-loaded file: not checked
        before = self.head()
        self.write("AGENTS.md", "# Repo\n" + "word " * 20)  # the repo file is not in the budget
        self.commit("Grow the repo file")
        before = self.head()
        self.write("manual.md", "# Operating manual\n" + "word " * 20)
        r = self.commit("Grow the manual", check=False)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("OVER BUDGET", r.stderr)
        self.assertIn("always-loaded context is over its word budget", r.stderr)
        self.assertEqual(self.head(), before)

        self.write("profile/config/settings.json", json.dumps({"context_budget_words": 100000}))
        self.commit("Grow the manual, within the budget")
        self.assertNotEqual(self.head(), before)


class PreMergeCommit(HookCase):
    def test_a_profile_branch_cannot_be_merged_into_main(self):
        self.git("checkout", "-q", "main")
        before = self.head()
        r = self.git("merge", "--no-ff", "-m", "Merge the profile", PROFILE_BRANCH, check=False)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("refusing to commit profile/ on main", r.stderr)
        self.assertEqual(self.head("main"), before)


class PrePush(HookCase):
    def setUp(self):
        super().setUp()
        self.git("init", "-q", "--bare", str(self.root / "origin.git"))
        self.git("remote", "add", "origin", str(self.root / "origin.git"))

    def pushed(self, branch):
        return self.git("ls-remote", "--heads", "origin", branch).stdout.split()[:1]

    def test_a_main_that_holds_a_profile_is_not_pushed(self):
        self.git("push", "-q", "origin", "main")  # core only: goes out
        self.assertEqual(self.pushed("main"), [self.head("main")])
        self.git("push", "-q", "origin", PROFILE_BRANCH)  # a profile branch may carry its profile
        self.assertEqual(self.pushed(PROFILE_BRANCH), [self.head(PROFILE_BRANCH)])

        self.git("checkout", "-q", "main")
        core = self.head()
        self.git("merge", "-q", "--ff-only", PROFILE_BRANCH)  # a fast-forward: no commit hook sees it
        r = self.git("push", "origin", "main", check=False)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("refusing to push refs/heads/main to main: its tree contains profile/", r.stderr)
        self.assertEqual(self.pushed("main"), [core])

    def test_a_push_to_a_public_remote_is_scanned_like_the_manual_check(self):
        self.git("init", "-q", "--bare", str(self.root / "public.git"))
        self.git("remote", "add", "public", str(self.root / "public.git"))
        self.write("profile/config/settings.json", json.dumps({"guard": {"public_remotes": ["*/public.git"]}}))
        self.write("profile/config/public-deny-list.txt", "acme\n")
        self.git("checkout", "-q", "-b", "topic", "main")
        self.write("feature.txt", "for example.com\n")
        self.git("add", "feature.txt")  # the profile's list stays uncommitted (pushed, it would refuse itself)
        self.git("commit", "-q", "-m", "Add a feature")
        self.git("push", "-q", "public", "topic")  # clean: goes out
        self.write("feature.txt", "for acme\n")
        self.git("commit", "-q", "-am", "Change the feature")
        r = self.git("push", "public", "topic", check=False)
        self.assertNotEqual(r.returncode, 0)
        hit = f"{self.head()[:9]} feature.txt:1: matches 'acme'"
        self.assertIn(hit, r.stderr)
        manual = subprocess.run(
            [str(self.repo / "bin" / "hw-public-push"), "check", "public", "topic"], cwd=self.repo, env=self.env, capture_output=True, text=True
        )
        self.assertEqual(manual.returncode, 1)
        self.assertIn(hit, manual.stderr)
        self.git("push", "-q", "origin", "topic")  # origin is not public: not scanned


class ReferenceTransaction(HookCase):
    """The merge gate: a merge commit written to `main` or a profile branch."""

    def setUp(self):
        super().setUp()
        self.work = self.head("task/work")
        self.before = self.head()

    def merge(self, branch="task/work", **env):
        return self.git("merge", "--no-ff", "-m", f"Merge {branch}", branch, check=False, **env)

    def verdicts(self, suite=True, **by_hat):
        """Record a finished session per hat with its verdict about the work's code, as `hw-employee finish` does, and the
        suite stamp for that code (a merge here needs it) unless `suite` is False."""
        subprocess.run([str(self.repo / "bin" / "hw"), "task", "list"], env=self.env, check=True, capture_output=True)  # creates the DB
        tree = hwlib.core_tree(self.repo, self.work)
        conn = sqlite3.connect(self.repo / "profile" / "db" / "hw.db")
        with conn:
            for hat, verdict in by_hat.items():
                conn.execute(
                    "INSERT INTO sessions(task_id,repo,base,branch,worktree,agent,status,hat,verdict,verdict_tree,core_start,"
                    "created_at,updated_at) VALUES (1,'hw','main','task/work',?,?,'closed',?,?,?,?,'2026-11-11 10:00','2026-11-11 10:00')",
                    (str(self.repo), f"{hat}-t1", hat, verdict, tree, tree),
                )
        conn.close()
        if suite:
            stamp_suite(tree, self.work, self.repo / "profile")

    def assert_refused(self, r):
        self.assertNotEqual(r.returncode, 0)
        self.assertIn(f"merge into {PROFILE_BRANCH} refused (needs clean review+qa by non-authors)", r.stderr)
        self.assertEqual(self.head(PROFILE_BRANCH), self.before)  # the branch did not move
        self.git("reset", "-q", "--hard", "HEAD")

    def assert_merged(self, r):
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.git("rev-list", "--parents", "-n", "1", PROFILE_BRANCH).stdout.split()[1:], [self.before, self.work])

    def test_unreviewed_work_is_not_merged(self):
        r = self.merge()
        self.assertIn("no review verdict recorded for this code", r.stderr)
        self.assertIn("no qa verdict recorded for this code", r.stderr)
        self.assert_refused(r)

    def test_a_review_alone_or_a_qa_with_blockers_is_not_enough(self):
        self.verdicts(review="clean")
        self.assert_refused(self.merge())
        self.verdicts(qa="blockers")
        self.assert_refused(self.merge())

    def test_work_with_a_clean_review_and_qa_is_merged(self):
        self.verdicts(review="clean", qa="clean")
        self.assert_merged(self.merge())

    def test_work_with_clean_verdicts_but_no_suite_run_is_not_merged(self):
        self.verdicts(suite=False, review="clean", qa="clean")
        r = self.merge()
        self.assertIn("the full suite has not passed on this code", r.stderr)
        self.assert_refused(r)
        self.verdicts(review="clean", qa="clean")  # the stamp: nothing else changed
        self.assert_merged(self.merge())

    def test_work_that_changed_after_its_verdicts_is_not_merged(self):
        self.verdicts(review="clean", qa="clean")
        self.git("checkout", "-q", "task/work")
        self.write("feature.txt", "more work\n")
        self.commit("Change it after the review")
        self.git("checkout", "-q", PROFILE_BRANCH)
        self.assert_refused(self.merge())

    def test_the_users_override_is_logged(self):
        r = self.merge(HW_GATE_OVERRIDE="the user said so")
        self.assert_merged(r)
        self.assertIn("overridden (the user said so); logged", r.stderr)
        conn = sqlite3.connect(self.repo / "profile" / "db" / "hw.db")
        self.addCleanup(conn.close)
        logged = [row[0] for row in conn.execute("SELECT text FROM events WHERE kind='merge'")]
        self.assertEqual(len(logged), 1)
        self.assertIn("the user said so", logged[0])

    def test_what_is_not_unreviewed_work_arriving_is_not_gated(self):
        self.assert_refused(self.merge(HW_MERGE_GATE_DONE="0" * 40))  # `bin/hw merge` vetted another head: still checked
        self.assert_merged(self.merge(HW_MERGE_GATE_DONE=self.work))  # the head it vetted: not checked again

        self.git("reset", "-q", "--hard", self.before)
        self.git("update-ref", f"refs/remotes/origin/{PROFILE_BRANCH}", self.work)  # a pull: the remote's copy of this branch holds it
        self.assert_merged(self.merge())

        self.git("checkout", "-q", "main")  # what main holds was gated when it got there
        self.write("README.md", "core\n")
        self.git("add", "README.md")
        self.git("commit", "-q", "-m", "More core")
        self.work = self.head()
        self.git("checkout", "-q", PROFILE_BRANCH)
        self.before = self.head()
        self.assert_merged(self.merge("main"))

        self.git("checkout", "-q", "-b", "task/other", "main")  # only main and profile branches are gated
        self.assertEqual(self.merge("task/work").returncode, 0)

    def test_a_branch_that_does_not_move_is_not_gated(self):
        """`git stash` (its `reset --hard`) rewrites the branch with the value it has; with an unvetted merge at the
        tip (here: overridden) the gate used to re-check it and refuse the stash. Moving the branch to it still is."""
        self.assert_merged(self.merge(HW_GATE_OVERRIDE="the user said so"))
        merged = self.head()
        self.write("README.md", "work in progress\n")
        self.git("add", "README.md")
        self.git("stash", "-q")
        self.assertEqual(self.head(PROFILE_BRANCH), merged)
        self.git("stash", "pop", "-q")
        self.git("reset", "-q", "--hard")
        self.git("checkout", "-q", "-B", PROFILE_BRANCH, "HEAD")  # git sends this update without the old value
        self.assertEqual(self.head(PROFILE_BRANCH), merged)
        self.git("reset", "-q", "--hard", self.before)
        self.assert_refused(self.git("reset", "-q", "--hard", merged, check=False))

    def test_main_is_gated_too(self):
        self.git("checkout", "-q", "main")
        before = self.head()
        r = self.merge()
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("merge into main refused", r.stderr)
        self.assertEqual(self.head("main"), before)


if __name__ == "__main__":
    unittest.main()
