import argparse
import contextlib
import io
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import _load
from _stamp import stamp_suite

pr = _load.load("hw-pr")


def make(**kw):
    base = {
        "url": "https://github.com/o/r/pull/1",
        "state": "OPEN",
        "draft": True,
        "title": "ABC-1 | Add thing",
        "base": "main",
        "head": "abc",
        "author": "me",
        "conflicts": False,
        "changes_requested": False,
        "checks": {"passing": 2, "failing": [], "pending": []},
        "reviewers": ["a", "b"],
    }
    base.update(kw)
    return base


class PrTests(unittest.TestCase):
    def test_only_a_github_pr_url_is_accepted(self):
        pr.require_github_pr_url("https://github.com/o/r/pull/7/files")
        for other in ("https://example.com/x", "https://bitbucket.org/ws/s/pull-requests/3"):
            with self.assertRaises(pr.PrLookupError):
                pr.require_github_pr_url(other)

    def test_github_check_summary(self):
        s = pr.summarize_github_checks(
            [
                {"__typename": "CheckRun", "name": "build", "status": "COMPLETED", "conclusion": "SUCCESS"},
                {"__typename": "CheckRun", "name": "lint", "status": "COMPLETED", "conclusion": "FAILURE"},
                {"__typename": "CheckRun", "name": "e2e", "status": "IN_PROGRESS", "conclusion": ""},
                {"__typename": "CheckRun", "name": "skipme", "status": "COMPLETED", "conclusion": "SKIPPED"},
                {"__typename": "StatusContext", "context": "ci/x", "state": "ERROR"},
                {"__typename": "StatusContext", "context": "ci/y", "state": "PENDING"},
            ]
        )
        self.assertEqual(s, {"passing": 2, "failing": ["ci/x", "lint"], "pending": ["ci/y", "e2e"]})

    def test_verdict_order(self):
        self.assertEqual(pr.verdict(make(state="MERGED")), "merged")
        self.assertEqual(pr.verdict(make(state="CLOSED")), "closed")
        self.assertEqual(pr.verdict(make(checks={"passing": 1, "failing": ["x"], "pending": ["y"]})), "ci-failing")
        self.assertEqual(pr.verdict(make(conflicts=True)), "conflicts")
        self.assertEqual(pr.verdict(make(changes_requested=True)), "changes-requested")
        self.assertEqual(pr.verdict(make(checks={"passing": 1, "failing": [], "pending": ["y"]})), "ci-pending")
        self.assertEqual(pr.verdict(make(checks={"passing": 0, "failing": [], "pending": []})), "ci-none")
        self.assertEqual(pr.verdict(make()), "green")

    def run_wait(self, seq, timeout=100, interval=10):
        calls, naps = iter(seq), []
        clock = [0.0]

        def fetcher(_):
            r = next(calls)
            if isinstance(r, Exception):
                raise r
            return r

        def sleep(n):
            naps.append(n)
            clock[0] += n

        a = argparse.Namespace(url="u", timeout=timeout, interval=interval, json=False)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = pr.cmd_wait(a, fetcher, sleep, lambda: clock[0])
        return code, naps, out.getvalue()

    def test_wait_until_green(self):
        pending = make(checks={"passing": 1, "failing": [], "pending": ["e2e"]})
        code, naps, out = self.run_wait([pending, pending, make()])
        self.assertEqual((code, naps), (0, [10, 10]))
        self.assertIn("green", out)

    def test_wait_failure_returns_immediately(self):
        code, naps, out = self.run_wait([make(checks={"passing": 1, "failing": ["lint"], "pending": []})])
        self.assertEqual((code, naps), (1, []))
        self.assertIn("failing: lint", out)

    def test_wait_times_out_pending(self):
        pending = make(checks={"passing": 1, "failing": [], "pending": ["e2e"]})
        code, naps, _ = self.run_wait([pending] * 20, timeout=25, interval=10)
        self.assertEqual((code, naps), (3, [10, 10]))

    def test_wait_survives_transient_errors_but_not_three(self):
        err = pr.PrLookupError("504")
        code, _, _ = self.run_wait([err, make()])
        self.assertEqual(code, 0)
        with self.assertRaises(pr.PrLookupError):
            self.run_wait([err, err, err])

    def test_ready_problems(self):
        self.assertEqual(pr.ready_problems(make(), pr.TITLE_PATTERN, "main", ["a", "b"]), [])
        probs = pr.ready_problems(
            make(title="fix stuff", draft=False, base="dev", conflicts=True, checks={"passing": 1, "failing": ["lint"], "pending": []}),
            pr.TITLE_PATTERN,
            "main",
            ["a", "c", "me"],
        )
        text = "\n".join(probs)
        for needle in ("already out of draft", "CI failing: lint", "title does not match", "base is dev", "reviewers not requested: c"):
            self.assertIn(needle, text)
        self.assertNotIn("me", probs[-1].split(": ")[1].split(", "))  # the author is never a missing reviewer

    def test_people_handles(self):
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "people.md"
            p.write_text("## PR reviewers\nGitHub handles to request on every PR once ready:\n`octo-a`, `Octo-B`\n")
            self.assertEqual(pr.people_github_handles(p), ["octo-a", "octo-b"])
            self.assertEqual(pr.people_github_handles(Path(d) / "missing.md"), [])


URL = "https://github.com/acme/web-app/pull/7"


def gh_pr(**kw):
    """What `gh pr view --json` answers for one PR (the fields hw-pr asks for)."""
    base = {
        "state": "OPEN",
        "isDraft": False,
        "title": "ABC-1 | Add thing",
        "baseRefName": "main",
        "headRefOid": "0123456789abcdef0123456789abcdef01234567",
        "mergeable": "MERGEABLE",
        "mergeStateStatus": "CLEAN",
        "reviewDecision": "APPROVED",
        "mergeCommit": None,
        "author": {"login": "me"},
        "reviewRequests": [],
        "reviews": [],
        "comments": [],
        "statusCheckRollup": [{"__typename": "CheckRun", "name": "build", "status": "COMPLETED", "conclusion": "SUCCESS"}],
        "latestReviews": [
            {"author": {"login": "alice"}, "state": "APPROVED", "submittedAt": "2026-12-01T10:00:00Z"},
            {"author": {"login": "bob"}, "state": "COMMENTED", "submittedAt": "2026-12-01T09:00:00Z"},
        ],
    }
    base.update(kw)
    return base


class StateThroughFakeGhTests(unittest.TestCase):
    """bin/hw-pr run as a program with the fake `gh` (tests/fakes/bin) first on PATH: no network."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.prs = {}

    def run_state(self, *args):
        (self.root / "prs.json").write_text(json.dumps(self.prs))
        env = {k: v for k, v in os.environ.items() if not k.startswith("HW_")}
        env.update(
            PATH=f"{_load.HOME / 'tests' / 'fakes' / 'bin'}{os.pathsep}{env.get('PATH', '')}", FAKE_HERDR_DIR=str(self.root), HW_PROFILE_DIR=str(self.root)
        )
        r = subprocess.run([sys.executable, str(_load.HOME / "bin" / "hw-pr"), "state", *args], capture_output=True, text=True, env=env)
        return r.returncode, r.stdout + r.stderr

    def test_state_through_fake_gh_prints_verdict_line(self):
        self.prs[URL] = gh_pr()
        code, out = self.run_state(URL)
        self.assertEqual(code, 0)
        self.assertIn(f"green: {URL} [checks 1 pass / 0 fail / 0 pending]", out)

    def test_state_lists_latest_review_per_reviewer(self):
        self.prs[URL] = gh_pr()
        _, out = self.run_state(URL)
        self.assertIn("alice approved 2026-12-01T10:00:00Z", out)
        self.assertIn("bob commented 2026-12-01T09:00:00Z", out)

    def test_state_shows_decision_mergeable_and_head(self):
        self.prs[URL] = gh_pr(reviewDecision="CHANGES_REQUESTED", mergeable="CONFLICTING", mergeStateStatus="DIRTY")
        _, out = self.run_state(URL)
        self.assertIn("review changes-requested · mergeable no (dirty) · head 0123456", out)

    def test_state_shows_merge_commit_when_merged(self):
        self.prs[URL] = gh_pr(state="MERGED", mergeCommit={"oid": "fedcba9876543210fedcba9876543210fedcba98"})
        _, out = self.run_state(URL)
        self.assertIn("merged as fedcba9", out)
        self.prs[URL] = gh_pr()
        self.assertNotIn("merged as", self.run_state(URL)[1])

    def test_state_json_has_new_fields(self):
        self.prs[URL] = gh_pr(state="MERGED", mergeCommit={"oid": "fedcba98"}, reviewDecision=None)
        code, out = self.run_state(URL, "--json")
        self.assertEqual(code, 0)
        d = json.loads(out)
        self.assertEqual(
            d["reviews"],
            [{"login": "alice", "verdict": "APPROVED", "at": "2026-12-01T10:00:00Z"}, {"login": "bob", "verdict": "COMMENTED", "at": "2026-12-01T09:00:00Z"}],
        )
        self.assertEqual((d["review_decision"], d["mergeable"], d["merge_state"], d["merge_commit"]), (None, "MERGEABLE", "CLEAN", "fedcba98"))
        self.assertEqual(d["head"], "0123456789abcdef0123456789abcdef01234567")

    def sessions(self):
        (self.root / "db").mkdir()
        conn = sqlite3.connect(self.root / "db" / "hw.db")
        conn.execute("CREATE TABLE sessions (id INTEGER PRIMARY KEY, agent TEXT, pr_url TEXT)")
        conn.execute("INSERT INTO sessions VALUES (12, 'web-app-1', ?), (13, 'web-app-2', NULL)", (URL,))
        conn.commit()
        conn.close()

    def test_state_takes_a_session(self):
        self.sessions()
        self.prs[URL] = gh_pr()
        for who in ("S12", "12", "web-app-1"):
            code, out = self.run_state(who)
            self.assertEqual(code, 0, out)
            self.assertIn(f"green: {URL}", out)

    def test_state_session_without_pr_is_an_error(self):
        self.sessions()
        code, out = self.run_state("S13")
        self.assertEqual(code, 2)
        self.assertIn("S13 has no PR", out)
        code, out = self.run_state("S99")
        self.assertEqual(code, 2)
        self.assertIn("no session S99", out)

    def test_state_database_error_is_exit_2(self):
        (self.root / "db").mkdir()
        sqlite3.connect(self.root / "db" / "hw.db").close()  # a database without a sessions table
        code, out = self.run_state("S12")
        self.assertEqual(code, 2, out)
        self.assertIn("hw-pr: read session S12:", out)
        self.assertNotIn("Traceback", out)

    def test_state_other_url_scheme_is_not_a_session(self):
        code, out = self.run_state("http://github.com/acme/web-app/pull/7")
        self.assertEqual(code, 2)
        self.assertIn("not a GitHub PR URL", out)

    def test_state_review_required_word(self):
        self.prs[URL] = gh_pr(reviewDecision="REVIEW_REQUIRED")
        _, out = self.run_state(URL)
        self.assertIn("review required · mergeable yes (clean)", out)


class GitHubNotSetUpTests(unittest.TestCase):
    """gh waits for the first pull request: a gh call that fails names what sets it up (T529)."""

    def run_with_gh(self, gh):
        """bin/hw-pr state with a PATH that holds no `gh`, or a fake one with the given script."""
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "python3").symlink_to(sys.executable)
            if gh:
                (Path(tmp) / "gh").write_text(gh)
                (Path(tmp) / "gh").chmod(0o755)
            env = {k: v for k, v in os.environ.items() if not k.startswith("HW_")} | {"PATH": tmp, "HW_PROFILE_DIR": tmp}
            r = subprocess.run(
                [sys.executable, str(_load.HOME / "bin" / "hw-pr"), "state", "https://github.com/o/r/pull/1"], capture_output=True, text=True, env=env
            )
            return r.stdout + r.stderr

    def test_without_gh_or_its_login_the_failure_names_the_line_that_sets_it_up(self):
        for gh in (None, "#!/bin/sh\nexit 1\n"):
            with self.subTest(gh=gh):
                self.assertIn("run `bin/hw-setup --github` in ", self.run_with_gh(gh))

    def test_a_failure_of_a_gh_that_is_logged_in_names_nothing(self):
        self.assertNotIn("--github", self.run_with_gh('#!/bin/sh\n[ "$1 $2" = "auth status" ]\n'))


class CreateTests(unittest.TestCase):
    """`hw-pr create --head <ref> --base <ref> -- <gh pr create arguments>`: opens the PR (the fake `gh` records it) only when
    the core PR gate is clean: the suite stamp for the head's code, and each task in `base..head` reviewed and qa'd."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.profile, self.repo = self.root / "profile", self.root / "core"
        (self.profile / "config").mkdir(parents=True)
        (self.profile / "profile.md").write_text("# test profile\n")
        self.repo.mkdir()
        for step in (["init", "-q", "-b", "main"], ["config", "user.email", "t@t"], ["config", "user.name", "t"]):
            self.git(*step)
        self.commit("a.txt", "T1 | Start")
        self.git("checkout", "-q", "-b", "topic")
        self.commit("b.txt", "T7 | Add a thing")
        self.tree = _load.hwlib.core_tree(self.repo, "topic")
        self.head = _load.hwlib.git(self.repo, "rev-parse", "topic").stdout.strip()
        self.env = {
            **{k: v for k, v in os.environ.items() if not k.startswith("HW_")},
            "HW_PROFILE_DIR": str(self.profile),
            "FAKE_HERDR_DIR": str(self.root),
            "PATH": f"{_load.HOME / 'tests' / 'fakes' / 'bin'}{os.pathsep}{os.environ.get('PATH', '')}",
        }
        subprocess.run([sys.executable, str(_load.HOME / "bin" / "hw"), "task", "list"], env=self.env, check=True, capture_output=True)  # makes the DB

    def git(self, *args):
        subprocess.run(["git", "-C", str(self.repo), *args], check=True, capture_output=True)

    def commit(self, name, subject):
        (self.repo / name).write_text(subject)
        self.git("add", ".")
        self.git("commit", "-qm", subject)

    def reviewed(self, task, *hats):
        conn = sqlite3.connect(self.profile / "db" / "hw.db")
        with conn:
            for hat in hats:
                conn.execute(
                    "INSERT INTO sessions(task_id,repo,base,branch,worktree,agent,status,hat,verdict,verdict_tree,core_start,"
                    "created_at,updated_at) VALUES (?,'hw','main','topic',?,?,'closed',?,'clean','t','t','2026-12-18 10:00','2026-12-18 10:00')",
                    (task, str(self.repo), f"{hat}-t{task}", hat),
                )
        conn.close()

    def create(self, *gh_arguments):
        return subprocess.run(
            [
                sys.executable,
                str(_load.HOME / "bin" / "hw-pr"),
                "create",
                "--head",
                "topic",
                "--base",
                "main",
                "--repo-dir",
                str(self.repo),
                "--",
                *(gh_arguments or ("--draft", "--title", "T7 | Add a thing")),
            ],
            capture_output=True,
            text=True,
            env=self.env,
        )

    def assert_refused(self, r, text):
        self.assertEqual((r.returncode, self.opened()), (1, []), r.stdout + r.stderr)
        self.assertIn(text, r.stderr)

    def opened(self):
        path = self.root / "gh-created.jsonl"
        return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []

    def test_a_clean_gate_opens_the_pr_once_with_the_given_arguments(self):
        self.reviewed(7, "review", "qa")
        stamp_suite(self.tree, self.head, self.profile)
        r = self.create()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.opened(), [["pr", "create", "--draft", "--title", "T7 | Add a thing"]])
        self.assertIn("https://github.com/o/r/pull/99", r.stdout)
        self.assertIn("relied on the full-suite run of S1", r.stdout)

    def test_a_gate_that_is_not_clean_opens_nothing_and_prints_every_problem(self):
        self.reviewed(7, "review")
        r = self.create()
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertEqual(self.opened(), [])
        self.assertIn("the full suite has not passed on this code", r.stderr)
        self.assertIn("T7", r.stderr)
        self.assertIn("no qa verdict", r.stderr)

    def test_a_workers_override_variable_does_not_open_it(self):
        self.env["HW_GATE_OVERRIDE"] = "a worker's own"
        r = self.create()
        self.assertEqual((r.returncode, self.opened()), (1, []), r.stderr)

    def test_a_checkout_on_other_code_than_the_head_opens_nothing(self):
        self.reviewed(7, "review", "qa")
        stamp_suite(self.tree, self.head, self.profile)
        self.git("checkout", "-q", "-b", "evil", "main")
        self.commit("c.txt", "T9 | Unreviewed")
        self.assert_refused(self.create(), "checked-out code is not topic")

    def test_a_head_argument_naming_another_branch_opens_nothing(self):
        self.reviewed(7, "review", "qa")
        stamp_suite(self.tree, self.head, self.profile)
        for arguments in (("--head", "evil"), ("--head=evil",), ("-H", "evil"), ("-Hevil",), ("--head", "someone:evil")):
            with self.subTest(arguments):
                self.assert_refused(self.create("--draft", *arguments), "evil is not the branch topic")

    def test_a_base_argument_naming_another_branch_opens_nothing(self):
        self.reviewed(7, "review", "qa")
        stamp_suite(self.tree, self.head, self.profile)
        for arguments in (("--base", "elsewhere"), ("--base=elsewhere",), ("-B", "elsewhere"), ("-Belsewhere",)):
            with self.subTest(arguments):
                self.assert_refused(self.create("--draft", *arguments), "--base elsewhere is not the branch main")

    def test_a_repository_argument_opens_nothing(self):
        self.reviewed(7, "review", "qa")
        stamp_suite(self.tree, self.head, self.profile)
        for arguments in (("-R", "other/repo"), ("--repo", "other/repo"), ("--repo=other/repo",)):
            with self.subTest(arguments):
                self.assert_refused(self.create("--draft", *arguments), "other/repo")

    def test_head_and_base_arguments_naming_the_vetted_branches_open_the_pr(self):
        self.reviewed(7, "review", "qa")
        stamp_suite(self.tree, self.head, self.profile)
        r = self.create("--head", "someone:topic", "--base", "main", "--title", "T7 | Add a thing")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(len(self.opened()), 1)


if __name__ == "__main__":
    unittest.main()
