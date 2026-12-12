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

pr = _load.load("hw-pr")


def make(**kw):
    base = {"url": "https://github.com/o/r/pull/1", "state": "OPEN", "draft": True,
            "title": "ABC-1 | Add thing", "base": "main", "head": "abc", "author": "me", "conflicts": False,
            "changes_requested": False, "checks": {"passing": 2, "failing": [], "pending": []}, "reviewers": ["a", "b"]}
    base.update(kw)
    return base


class PrTests(unittest.TestCase):
    def test_only_a_github_pr_url_is_accepted(self):
        pr.require_github_pr_url("https://github.com/o/r/pull/7/files")
        for other in ("https://example.com/x", "https://bitbucket.org/ws/s/pull-requests/3"):
            with self.assertRaises(pr.PrLookupError):
                pr.require_github_pr_url(other)

    def test_github_check_summary(self):
        s = pr.summarize_github_checks([
            {"__typename": "CheckRun", "name": "build", "status": "COMPLETED", "conclusion": "SUCCESS"},
            {"__typename": "CheckRun", "name": "lint", "status": "COMPLETED", "conclusion": "FAILURE"},
            {"__typename": "CheckRun", "name": "e2e", "status": "IN_PROGRESS", "conclusion": ""},
            {"__typename": "CheckRun", "name": "skipme", "status": "COMPLETED", "conclusion": "SKIPPED"},
            {"__typename": "StatusContext", "context": "ci/x", "state": "ERROR"},
            {"__typename": "StatusContext", "context": "ci/y", "state": "PENDING"}])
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
        probs = pr.ready_problems(make(title="fix stuff", draft=False, base="dev", conflicts=True,
                                       checks={"passing": 1, "failing": ["lint"], "pending": []}),
                                  pr.TITLE_PATTERN, "main", ["a", "c", "me"])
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
    base = {"state": "OPEN", "isDraft": False, "title": "ABC-1 | Add thing", "baseRefName": "main",
            "headRefOid": "0123456789abcdef0123456789abcdef01234567", "mergeable": "MERGEABLE", "mergeStateStatus": "CLEAN",
            "reviewDecision": "APPROVED", "mergeCommit": None, "author": {"login": "me"}, "reviewRequests": [],
            "reviews": [], "comments": [],
            "statusCheckRollup": [{"__typename": "CheckRun", "name": "build", "status": "COMPLETED", "conclusion": "SUCCESS"}],
            "latestReviews": [{"author": {"login": "alice"}, "state": "APPROVED", "submittedAt": "2026-12-01T10:00:00Z"},
                              {"author": {"login": "bob"}, "state": "COMMENTED", "submittedAt": "2026-12-01T09:00:00Z"}]}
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
        env.update(PATH=f"{_load.HOME / 'tests' / 'fakes' / 'bin'}{os.pathsep}{env.get('PATH', '')}",
                   FAKE_HERDR_DIR=str(self.root), HW_PROFILE_DIR=str(self.root))
        r = subprocess.run([sys.executable, str(_load.HOME / "bin" / "hw-pr"), "state", *args],
                           capture_output=True, text=True, env=env)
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
        self.assertEqual(d["reviews"], [{"login": "alice", "verdict": "APPROVED", "at": "2026-12-01T10:00:00Z"},
                                        {"login": "bob", "verdict": "COMMENTED", "at": "2026-12-01T09:00:00Z"}])
        self.assertEqual((d["review_decision"], d["mergeable"], d["merge_state"], d["merge_commit"]),
                         (None, "MERGEABLE", "CLEAN", "fedcba98"))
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


if __name__ == "__main__":
    unittest.main()
