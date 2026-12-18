"""`bin/hw ready T<id>`: one short message on a finished task, built from its records (T375): what changed, how QA
proved it, what review found and the lines worth the user's eyes. Every task, file and summary here is made up."""

import contextlib
import io
import json
import os
import re
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

import _load  # noqa: F401  (drops a worker session's HW_* variables; puts bin/lib on sys.path)

import hwlib

HOME = Path(__file__).resolve().parents[1]
TS = "2026-12-01 10:00"
BRANCH = "chore/t20-greet"
QA_REPORT = """# QA report: T20

## Cases

### 1. The greeting shows on the home page
Result: pass
Evidence: ev-1.txt

### 2. Empty state: a brand-new account
Result: skipped
Evidence: none
Notes: no fixture account

### 3. A very long name
Result: blocked
Evidence: none
"""
# `task show` on the normal fixture, as printed before T375 (the protect test)
SHOW = """T20 · no-ticket · Greet users
status done · worktype - · size normal · created 2026-12-01 10:00 · updated 2026-12-01 10:00
sessions:
- S1 `plan-t20` repo `chore/t20-greet` ← `main` · closed · hat plan
- S2 `build-t20` repo `chore/t20-greet` ← `main` · closed · hat build
- S3 `review-t20` repo `chore/t20-greet` ← `main` · closed · hat review · verdict clean
- S4 `qa-t20` repo `chore/t20-greet` ← `main` · closed · hat qa · verdict clean
tokens by step:
  total    none counted (4 sessions not counted)
questions (whole text: q show <Q>):
events:
  2026-12-01 10:00 [finish] S1 plan
  2026-12-01 10:00 [done] Planned the greeting
  2026-12-01 10:00 [finish] S2 build
  2026-12-01 10:00 [done] Added a greeting to the home page
  2026-12-01 10:00 [findings] S3 review clean: {review}
  2026-12-01 10:00 [finish] S3 review clean
  2026-12-01 10:00 [done] Review clean, 8/10, one nit
  2026-12-01 10:00 [finish] S4 qa clean
  2026-12-01 10:00 [done] QA clean: the greeting shows for three users
"""


class ReadyMessageTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        for name, value in (("PROFILE_DIR", self.root), ("DB_PATH", self.root / "db" / "hw.db")):
            self.enterContext(patch.object(hwlib, name, value))
        self.enterContext(patch.dict(os.environ, {"HOME": str(self.root / "home")}))
        os.environ.pop("CLAUDE_CONFIG_DIR", None)
        self.z = types.ModuleType("hw")
        self.z.__file__ = str(HOME / "bin/hw")
        with patch.dict(os.environ, {"HW_PROFILE_DIR": str(self.root)}):
            exec(compile((HOME / "bin/hw").read_text(), self.z.__file__, "exec"), self.z.__dict__)
        (self.root / "profile.md").write_text("# Throwaway test profile\n")
        self.enterContext(patch.object(self.z, "holds_lock", return_value=False))
        self.conn = self.z.db()
        self.addCleanup(self.conn.close)
        self.repo = self.root / "repo"
        self.briefs = self.root / "briefs"
        self.briefs.mkdir()
        self.make_repo()

    # --- fixtures

    def make_repo(self):
        """A repo whose branch changes README.md and adds greet.py against main."""
        self.repo.mkdir()
        for cmd in (["init", "-q", "-b", "main"], ["config", "user.email", "t@t"], ["config", "user.name", "t"]):
            hwlib.git(self.repo, *cmd)
        (self.repo / "README.md").write_text("Hello\n")
        hwlib.git(self.repo, "add", ".")
        hwlib.git(self.repo, "commit", "-qm", "init")
        hwlib.git(self.repo, "checkout", "-qb", BRANCH)
        (self.repo / "README.md").write_text("Hello, reader\n")
        (self.repo / "greet.py").write_text("print('hi')\n")
        hwlib.git(self.repo, "add", ".")
        hwlib.git(self.repo, "commit", "-qm", "greet")
        hwlib.git(self.repo, "checkout", "-q", "main")

    def task(self, size="normal"):
        self.conn.execute("INSERT INTO tasks(id,title,status,size,created_at,updated_at) VALUES (20,'Greet users','done',?,?,?)", (size, TS, TS))

    def session(self, hat, verdict=None):
        cur = self.conn.execute(
            "INSERT INTO sessions(task_id,repo,base,branch,worktree,agent,hat,verdict,status,created_at,updated_at) "
            "VALUES (20,'repo','main',?,?,?,?,?,'closed',?,?)",
            (BRANCH, str(self.repo), f"{hat}-t20", hat, verdict, TS, TS),
        )
        return cur.lastrowid

    def event(self, kind, text):
        self.conn.execute("INSERT INTO events(task_id,ts,kind,text) VALUES (20,?,?,?)", (TS, kind, text))

    def finished(self, hat, summary=None, verdict=None, findings=None):
        """A session that ran `hw-employee finish` (its finish event, and its findings event when it placed a draft)
        and whose HW:DONE was recorded (its done event)."""
        sid = self.session(hat, verdict)
        if findings is not None:
            path = self.briefs / f"T20-{hat}-S{sid}-findings.md"
            if findings:
                path.write_text(findings)
            self.event("findings", f"S{sid} {hat} {verdict}: {path}")
        self.event("finish", f"S{sid} {hat}" + (f" {verdict}" if verdict else ""))
        if summary:
            self.event("done", summary)
            self.conn.execute("UPDATE sessions SET summary=? WHERE id=?", (summary, sid))  # as record_block does
        return sid

    def normal(self, size="normal", plan=True):
        self.task(size)
        if plan:
            self.finished("plan", "Planned the greeting")
        self.finished("build", "Added a greeting to the home page")
        self.finished("review", "Review clean, 8/10, one nit", "clean", "# Review\n\n- [nit] greet.py:1 name the greeting constant\n\nVerdict: clean\n")
        self.finished("qa", "QA clean: the greeting shows for three users", "clean")
        self.conn.commit()

    def run_hw(self, fn, *args):
        """(output, exit code) of a bin/hw command."""
        out, code = io.StringIO(), 0
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            try:
                fn(list(args))
            except SystemExit as e:
                code = e.code
        return out.getvalue(), code

    def ready(self, task="T20"):
        return self.run_hw(self.z.cmd_ready, task)

    def review_path(self, sid=3):
        return self.briefs / f"T20-review-S{sid}-findings.md"

    def part(self, out, head):
        """The line of out that starts with head (one of the four parts)."""
        return next((l for l in out.splitlines() if l.startswith(head)), "")

    def eyes(self, out):
        """The lines under "Worth your eyes:"."""
        return out.split("Worth your eyes:\n", 1)[1].splitlines() if "Worth your eyes:\n" in out else []

    # --- Story: the user reads one message when a task is done

    def test_a_normal_task_gives_all_four_parts(self):
        self.normal()
        out, code = self.ready()
        self.assertEqual(code, 0, out)
        heads = ["What changed:", "How QA proved it:", "What review found:", "Worth your eyes:"]
        found = [next(i for i, l in enumerate(out.splitlines()) if l.startswith(h)) for h in heads]
        self.assertEqual(found, sorted(found), out)
        self.assertIn("Added a greeting to the home page", self.part(out, "What changed:"))
        self.assertIn("Files (2): README.md, greet.py", out)
        self.assertEqual(self.part(out, "How QA proved it:"), "How QA proved it: clean (round 1 of 1): QA clean: the greeting shows for three users")
        review = self.part(out, "What review found:")
        self.assertIn("clean, 1 finding (round 1 of 1)", review)
        self.assertIn(str(self.review_path()), review)
        self.assertEqual(self.eyes(out), ["  - review: [nit] greet.py:1 name the greeting constant"])
        self.assertLessEqual(len(out.splitlines()), 12, out)

    def test_the_ready_message_says_in_one_line_what_went_without_the_user(self):
        self.normal()
        self.event("plan-approve", "plan.md approved by rule: no product, design or business decision open")
        self.event("conductor", f"merged {BRANCH} into main without the user")
        self.event("conductor", "core sync after merge: 2 core commits carried to main")
        self.conn.commit()
        out, _ = self.ready()
        lines = [l for l in out.splitlines() if l.startswith("Without you:")]
        self.assertEqual(lines, [f"Without you: plan approved by rule; merged {BRANCH} into main; 2 core commits carried to main"])
        self.event("plan-approve", 'plan.md approved: "go"')  # the user approved a later plan: only what still holds is said
        self.conn.commit()
        self.assertIn(f"Without you: merged {BRANCH} into main; 2 core commits carried to main", self.ready()[0])

    def test_a_task_the_user_approved_and_merged_has_no_without_you_line(self):
        self.normal()
        self.event("plan-approve", 'plan.md approved: "Yes."')
        self.event("merge", f"{BRANCH} 0000000000 into main; gate passed")
        self.conn.commit()
        self.assertNotIn("Without you", self.ready()[0])

    def test_files_come_from_the_merge_once_the_branch_is_gone(self):
        self.normal()
        sha = hwlib.git(self.repo, "rev-parse", BRANCH).stdout.strip()
        hwlib.git(self.repo, "merge", "-q", "--no-ff", "-m", "merge", BRANCH)
        hwlib.git(self.repo, "branch", "-qD", BRANCH)
        (self.repo / "later.py").write_text("x\n")  # main moves on after the merge
        hwlib.git(self.repo, "add", ".")
        hwlib.git(self.repo, "commit", "-qm", "later")
        self.event("merge", f"{BRANCH} {sha[:10]} into main; gate passed")
        self.conn.commit()
        out, _ = self.ready()
        self.assertIn("  Files (2): README.md, greet.py", out)
        self.event("merge", "chore/t20-greet 0000000000 into main; gate passed")  # a merge git no longer has
        self.conn.commit()
        self.assertIn("  Files: none recorded", self.ready()[0])

    def test_files_come_from_herdwrights_checkout_once_the_worktree_is_removed(self):
        """A wrap-up removes the worktree; `merge` merges into Herdwright's checkout unless told another folder."""
        self.normal()
        sha = hwlib.git(self.repo, "rev-parse", BRANCH).stdout.strip()
        hwlib.git(self.repo, "merge", "-q", "--no-ff", "-m", "merge", BRANCH)
        self.event("merge", f"{BRANCH} {sha[:10]} into main; gate passed")
        self.conn.execute("UPDATE sessions SET worktree=?", (str(self.root / "removed"),))
        self.conn.commit()
        with patch.object(self.z, "HW_HOME", self.repo):
            self.assertIn("  Files (2): README.md, greet.py", self.ready()[0])
        self.assertIn("  Files: none recorded", self.ready()[0])  # a checkout that does not have the merge

    def test_a_small_task_needs_no_plan_session(self):
        self.normal(size="small", plan=False)
        out, code = self.ready()
        self.assertEqual(code, 0, out)
        self.assertIn("Added a greeting to the home page", self.part(out, "What changed:"))
        self.assertNotIn("plan", out.lower())

    def test_review_findings_reach_the_message(self):
        self.task()
        self.finished("build", "Added a greeting to the home page")
        self.finished("review", "Two findings", "blockers", "- [Blocker] greet.py:1 the greeting is not escaped\n- [nit] README.md:1 trailing comma\n")
        self.finished("build", "Escaped the greeting")
        last = self.finished(
            "review",
            "Round 2 clean",
            "clean",
            "- [should-fix] greet.py:1 test the escape\n- [nit] README.md:1 trailing comma\n- [nit] greet.py:1 name it\n- [Nit] greet.py:2 one more\n",
        )
        self.finished("qa", "QA clean", "clean", QA_REPORT)
        self.event("follow-ups", "S5: file a task for the escape helper")
        self.conn.commit()
        out, code = self.ready()
        self.assertEqual(code, 0, out)
        self.assertIn("Escaped the greeting (build round 2 of 2)", self.part(out, "What changed:"))
        self.assertIn("clean, 4 findings (round 2 of 2)", self.part(out, "What review found:"))
        self.assertIn(str(self.review_path(last)), self.part(out, "What review found:"))
        eyes = self.eyes(out)
        self.assertEqual(
            eyes[:3],
            ["  - review: [should-fix] greet.py:1 test the escape", "  - review: [nit] README.md:1 trailing comma", "  - review: [nit] greet.py:1 name it"],
        )
        self.assertEqual(eyes[3:], ["  - and 4 more"], out)  # 1 review line, 2 QA could-not-check cases, 1 follow-up
        self.assertNotIn("not escaped", out)  # round 1's finding was dealt with in round 2 (E7)

    def test_qa_gaps_and_follow_ups_come_after_review_findings(self):
        self.task()
        self.finished("build", "Added a greeting to the home page")
        self.finished("review", "clean", "clean", None)
        self.finished("qa", "QA clean", "clean", QA_REPORT)
        self.event("follow-ups", "S3: file a task for the escape helper")
        self.conn.commit()
        out, _ = self.ready()
        self.assertIn("clean, no findings file (round 1 of 1)", self.part(out, "What review found:"))
        self.assertEqual(
            self.eyes(out),
            [
                "  - QA could not check: 2. Empty state: a brand-new account (skipped)",
                "  - QA could not check: 3. A very long name (blocked)",
                "  - follow-up: file a task for the escape helper",
            ],
        )

    def test_a_part_with_no_record_says_so(self):
        self.task()
        self.finished("build", "Added a greeting to the home page")
        self.finished("qa", None, "clean")  # a QA session with no done event
        self.conn.commit()
        out, code = self.ready()
        self.assertEqual(code, 0, out)
        self.assertEqual(self.part(out, "How QA proved it:"), "How QA proved it: clean (round 1 of 1): none recorded")
        self.assertEqual(self.part(out, "What review found:"), "What review found: none recorded")
        self.assertEqual(self.eyes(out), ["  - nothing flagged"])
        self.conn.execute("DELETE FROM sessions WHERE hat='qa'")
        self.conn.commit()
        out, _ = self.ready()
        self.assertEqual(self.part(out, "How QA proved it:"), "How QA proved it: none recorded")

    def test_a_missing_findings_file_is_named_not_invented(self):
        self.task()
        self.finished("build", "Added a greeting to the home page")
        sid = self.finished("review", "Review found one", "blockers", "")  # the event names a file that is gone
        self.conn.commit()
        out, code = self.ready()
        self.assertEqual(code, 0, out)
        self.assertEqual(self.part(out, "What review found:"), f"What review found: blockers (round 1 of 1), findings file missing: {self.review_path(sid)}")

    def test_an_unknown_task_is_refused(self):
        out, code = self.ready("T999")
        self.assertEqual(code, 1)
        self.assertIn("no task 999", out)

    def test_the_message_comes_from_the_records_and_changes_none(self):
        self.normal()
        db = hwlib.DB_PATH.read_bytes()
        calls = []
        real = self.z.run

        def only_read_only_git(cmd, check=True, cwd=None):
            calls.append(cmd)
            return real(cmd, check=check, cwd=cwd)

        with patch.object(self.z, "run", only_read_only_git):
            first, second = self.ready(), self.ready()
        self.assertEqual(first, second)
        self.assertTrue(calls)
        for cmd in calls:  # only git, and only commands that read
            self.assertEqual(cmd[:3], ["git", "-C", str(self.repo)], cmd)
            self.assertIn(cmd[3], ("rev-parse", "diff", "log"), cmd)
        self.assertEqual(hwlib.DB_PATH.read_bytes(), db)

    def test_follow_ups_are_recorded_and_shown(self):
        self.task()
        sid = self.session("build")
        s = self.conn.execute("SELECT * FROM sessions WHERE id=?", (sid,)).fetchone()
        done = {
            "kind": "DONE",
            "items": [],
            "text": "x",
            "fields": {"Summary": "Added a greeting", "PR": "none", "QA": "ran it", "Follow-ups": "file a task for the escape helper"},
        }
        with patch.object(self.z, "done_tokens_line", return_value="Tokens: -"):
            self.z.record_block(self.conn, s, done)
            self.z.record_block(self.conn, s, done)  # the watcher may record the same block twice
            none = dict(done, fields=dict(done["fields"], Summary="Again", **{"Follow-ups": "none"}))
            self.z.record_block(self.conn, s, none)
        rows = self.conn.execute("SELECT text FROM events WHERE kind='follow-ups'").fetchall()
        self.assertEqual([r[0] for r in rows], [f"S{sid}: file a task for the escape helper"])
        self.conn.commit()
        out, _ = self.ready()
        self.assertIn("  - follow-up: file a task for the escape helper", self.eyes(out))

    def test_the_summary_is_kept_on_the_session_that_reported_it(self):
        self.task()
        build, qa = self.session("build"), self.session("qa", "clean")
        rows = {sid: self.conn.execute("SELECT * FROM sessions WHERE id=?", (sid,)).fetchone() for sid in (build, qa)}
        with patch.object(self.z, "done_tokens_line", return_value="Tokens: -"):
            for sid, summary in ((qa, "QA clean: greeting shown"), (build, "Added a greeting")):  # reported out of order
                self.z.record_block(
                    self.conn,
                    rows[sid],
                    {"kind": "DONE", "items": [], "text": "x", "fields": {"Summary": summary, "PR": "none", "QA": "ran it", "Follow-ups": "none"}},
                )
        self.conn.commit()
        out, _ = self.ready()
        self.assertIn("What changed: Added a greeting (build round 1 of 1)", out)
        self.assertEqual(self.part(out, "How QA proved it:"), "How QA proved it: clean (round 1 of 1): QA clean: greeting shown")

    def test_older_records_match_a_done_to_the_session_it_closed_before(self):
        """Tasks recorded before sessions.summary: a session's done event comes between its spawn and its close, and
        may come before its finish (T342's build) or after another session's finish."""
        self.task()
        build, review, qa = self.session("build"), self.session("review", "clean"), self.session("qa", "clean")
        for kind, text in (
            ("spawn", f"S{build} build-t20 on repo"),
            ("done", "Added a greeting"),
            ("finish", f"S{build} build"),
            ("close", f"S{build} build-t20 closed"),
            ("spawn", f"S{review} review-t20 on repo"),
            ("spawn", f"S{qa} qa-t20 on repo"),
            ("finish", f"S{review} review clean"),
            ("finish", f"S{qa} qa clean"),
            ("done", "Review clean, 8/10"),
            ("close", f"S{review} review-t20 closed"),
            ("done", "QA clean: greeting shown"),
            ("close", f"S{qa} qa-t20 closed"),
        ):
            self.event(kind, text)
        self.conn.commit()
        out, _ = self.ready()
        self.assertIn("What changed: Added a greeting (build round 1 of 1)", out)
        self.assertEqual(self.part(out, "How QA proved it:"), "How QA proved it: clean (round 1 of 1): QA clean: greeting shown")
        self.conn.execute("DELETE FROM events WHERE text='QA clean: greeting shown'")  # QA never reported
        self.conn.commit()
        self.assertEqual(self.part(self.ready()[0], "How QA proved it:"), "How QA proved it: clean (round 1 of 1): none recorded")

    def test_a_database_from_before_the_summary_column_gains_it(self):
        self.task()
        sid = self.session("build")
        self.conn.execute("ALTER TABLE sessions DROP COLUMN summary")
        self.conn.commit()
        conn = self.z.db()
        self.addCleanup(conn.close)
        self.assertIsNone(conn.execute("SELECT summary FROM sessions WHERE id=?", (sid,)).fetchone()[0])

    def test_follow_ups_that_say_none_are_not_recorded(self):
        self.task()
        s = self.conn.execute("SELECT * FROM sessions WHERE id=?", (self.session("build"),)).fetchone()
        with patch.object(self.z, "done_tokens_line", return_value="Tokens: -"):
            for i, nothing in enumerate(("None.", "none.", "N/A", "-", "None")):
                self.z.record_block(
                    self.conn,
                    s,
                    {"kind": "DONE", "items": [], "text": "x", "fields": {"Summary": f"Done {i}", "PR": "none", "QA": "ran it", "Follow-ups": nothing}},
                )
        self.assertEqual(self.conn.execute("SELECT count(*) FROM events WHERE kind='follow-ups'").fetchone()[0], 0)

    # --- Story: the ready message says what the task cost (T380)

    def counted(self, sid, *outputs):
        """Give session sid a Claude Code transcript: one message per figure, each only output tokens."""
        rid = f"rid-{sid}"
        self.conn.execute("UPDATE sessions SET claude_session_id=? WHERE id=?", (rid, sid))
        self.conn.commit()
        folder = self.root / "home" / ".claude" / "projects" / re.sub(r"[^A-Za-z0-9]", "-", str(self.repo))
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"{rid}.jsonl").write_text(
            "".join(
                json.dumps(
                    {
                        "type": "assistant",
                        "timestamp": "2026-12-11T10:00:00Z",
                        "requestId": f"req-{rid}-{n}",
                        "message": {
                            "id": f"{rid}-m{n}",
                            "role": "assistant",
                            "model": "model-a",
                            "content": [],
                            "usage": {"input_tokens": 0, "output_tokens": o, "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0},
                        },
                    }
                )
                + "\n"
                for n, o in enumerate(outputs)
            )
        )

    def test_the_message_shows_the_tasks_token_total(self):
        self.normal()
        for sid in (1, 2, 3, 4):
            self.counted(sid, 1_000_000)
        out, code = self.ready()
        self.assertEqual(code, 0, out)
        self.assertEqual(
            out.splitlines()[1],
            f"Tokens: {self.z.fmt_usage({'output': 4_000_000})} · expected for a "
            "normal task: no history yet (0 past normal tasks with every session counted; 5 needed)",
        )
        for n in range(5):  # past normal tasks, each with one counted session; T20 itself is not one of them
            tid = 30 + n
            self.conn.execute("INSERT INTO tasks(id,title,status,size,created_at,updated_at) VALUES (?,'past','done','normal',?,?)", (tid, TS, TS))
            sid = self.conn.execute(
                "INSERT INTO sessions(task_id,repo,base,branch,worktree,agent,status,created_at,updated_at) VALUES (?,'repo','main','b',?,'a','closed',?,?)",
                (tid, str(self.repo), TS, TS),
            ).lastrowid
            self.counted(sid, (n + 1) * 10_000_000)
        out, _ = self.ready()
        self.assertTrue(out.splitlines()[1].endswith(" · expected for a normal task: 20.0M-40.0M, the middle half of 5 past normal tasks"), out)
        self.assertLessEqual(len(out.splitlines()), 12, out)

    def test_a_token_total_names_sessions_not_counted(self):
        self.normal()
        out, _ = self.ready()
        self.assertTrue(out.splitlines()[1].startswith("Tokens: none counted (4 sessions not counted) · expected"), out)
        for sid in (1, 2, 3):
            self.counted(sid, 1_000_000)
        out, _ = self.ready()
        self.assertTrue(out.splitlines()[1].startswith(f"Tokens: {self.z.fmt_usage({'output': 3_000_000})} (1 session not counted) · expected"), out)

    def test_the_token_total_is_fresh(self):
        self.normal()
        self.counted(2, 1_000_000)
        self.assertIn(f"Tokens: {self.z.fmt_usage({'output': 1_000_000})} ", self.ready()[0])
        self.counted(2, 1_000_000, 2_000_000)  # the session went on after the index was built
        self.assertIn(f"Tokens: {self.z.fmt_usage({'output': 3_000_000})} ", self.ready()[0])

    # --- existing behaviour to protect

    def test_task_show_is_unchanged(self):
        self.normal()
        with patch.object(self.z, "db", return_value=self.conn):  # `task show` never closes its own connection
            out, code = self.run_hw(self.z.cmd_task, "show", "T20")
        self.assertEqual((out, code), (SHOW.format(review=self.review_path()), 0))


if __name__ == "__main__":
    unittest.main()
