import contextlib
import io
import json
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import _load

import hwemployee as emp
import hwlib
import test_hw_assign as assign

cli = _load.load("hw-employee")


def run(*argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cli.main(list(argv))
    return code, out.getvalue(), err.getvalue()


HOME = Path(__file__).resolve().parents[1]


class ProfileCase(unittest.TestCase):
    """A throwaway profile with a real git repo registered as 'api'."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.profile = self.root / "profile"
        self.repo = self.root / "api"
        (self.profile / "config").mkdir(parents=True)
        self.repo.mkdir()
        for cmd in (["init", "-q", "-b", "main"], ["config", "user.email", "t@t"], ["config", "user.name", "t"]):
            hwlib.git(self.repo, *cmd)
        (self.repo / "guard.py").write_text("def require_role(user): ...\n")
        hwlib.git(self.repo, "add", ".")
        hwlib.git(self.repo, "commit", "-qm", "init")
        (self.profile / "config" / "projects.json").write_text(json.dumps({"repos": {"api": {"path": str(self.repo), "dev_base": "main"}}}))
        for name, value in (
            ("PROFILE_DIR", self.profile),
            ("DB_PATH", self.profile / "db" / "hw.db"),
            ("PROJECTS_PATH", self.profile / "config" / "projects.json"),
        ):
            patcher = patch.object(hwlib, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)


class TemplateTests(unittest.TestCase):
    def test_every_manifest_validates(self):
        self.assertEqual(emp.hat_names(), ["analyst", "build", "plan", "qa", "review"])  # the verify step keeps its name: qa
        for hat in emp.hat_names():
            self.assertEqual(emp.validate_manifest(emp.load_manifest(hat), emp.HATS / hat), [], hat)

    def test_manifest_schema_refusals(self):
        good = emp.load_manifest("review")
        cases = {
            "scripts": {**good, "scripts": "hw-pr"},
            "skills": {**good, "skills": [""]},
            "deny": {**good, "deny": {"edit": ["**"]}},
            "subagents": {**good, "subagents": "many"},
            "kind": {**good, "kind": ""},
            "unknown keys": {**good, "mcp": []},
        }
        for needle, manifest in cases.items():
            self.assertIn(needle, " ".join(emp.validate_manifest(manifest)), needle)
        self.assertEqual(emp.validate_manifest([]), ["manifest is not a JSON object"])

    def test_manifest_with_unknown_skill_or_long_charter_fails(self):
        tmp = Path(tempfile.mkdtemp())
        (tmp / "review").mkdir()
        (tmp / "review" / "hat.md").write_text("word " * 151)
        manifest = {**emp.load_manifest("review"), "skills": ["no-such-skill"]}
        self.assertIn("no SKILL.md", " ".join(emp.validate_manifest(manifest, tmp / "review")))
        manifest["skills"] = ["finish"]
        self.assertIn("over 150 words", " ".join(emp.validate_manifest(manifest, tmp / "review")))
        self.assertIn("hat.md missing", " ".join(emp.validate_manifest(manifest, tmp / "nothing")))

    def test_each_listed_skill_loads_with_skill_show(self):
        for hat in emp.hat_names():
            for skill in emp.load_manifest(hat)["skills"]:
                code, out, _ = run("skill", "show", skill, "--hat", hat)
                self.assertEqual(code, 0, f"{hat}/{skill}")
                self.assertTrue(out.startswith(f"---\nname: {skill}\ndescription: "), f"{hat}/{skill}")

    def test_hats_command_and_the_charter(self):
        self.assertEqual(run("hats"), (0, "analyst: ok\nbuild: ok\nplan: ok\nqa: ok\nreview: ok\n", ""))
        self.assertIn("# Hat: review", emp.hat_charter("review"))

    def test_no_template_names_a_person_or_a_memory(self):
        words = " ".join(p.read_text().lower() for p in emp.HATS.rglob("*") if p.is_file())
        words += " ".join(p.read_text().lower() for p in emp.SHARED_SKILLS.rglob("*") if p.is_file())
        for gone in ("memory", "remember", "roster", "employees/", "write-back"):
            self.assertNotIn(gone, words, gone)


class DbTests(ProfileCase):
    def test_ensure_schema_works_before_and_after_sessions_exist(self):
        conn = sqlite3.connect(":memory:")
        hwlib.ensure_session_schema(conn)  # a DB with no sessions table yet: no error
        conn.execute("CREATE TABLE sessions (id INTEGER PRIMARY KEY)")
        hwlib.ensure_session_schema(conn)
        hwlib.ensure_session_schema(conn)  # idempotent
        cols = {r[1] for r in conn.execute("PRAGMA table_info(sessions)")}
        self.assertTrue({"hat", "verdict", "verdict_tree", "core_start", "plan"} <= cols)
        self.assertFalse({"employee", "verdict_sha", "origin"} & cols)  # no new column for the removed identity

    def test_answers_given_before_they_were_tracked_count_as_given_and_an_answer_is_taken_once(self):
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        conn.executescript(
            "CREATE TABLE sessions (id INTEGER PRIMARY KEY);"
            "CREATE TABLE questions (id INTEGER PRIMARY KEY, session_id INTEGER, question TEXT, answer TEXT, status TEXT, answered_at TEXT);"
            "INSERT INTO questions VALUES (1, 7, 'Old?', 'yes', 'answered', '2026-01-01 10:00'), (2, 7, 'Open?', NULL, 'open', NULL);"
        )
        hwlib.ensure_session_schema(conn)
        hwlib.ensure_session_schema(conn)  # idempotent
        self.assertEqual([tuple(r) for r in conn.execute("SELECT id, delivered_at FROM questions")], [(1, "2026-01-01 10:00"), (2, None)])
        self.assertEqual(hwlib.take_answers(conn, 7, "now"), [])  # an old answer is not sent again
        conn.execute("UPDATE questions SET answer='no', status='answered' WHERE id=2")
        self.assertEqual(hwlib.take_answers(conn, 8, "now"), [])  # another session's
        (taken,) = hwlib.take_answers(conn, 7, "now")
        self.assertEqual(hwlib.answer_line(taken), "Answer from the user to your question Q2 (Open?): no")
        self.assertEqual(hwlib.take_answers(conn, 7, "later"), [])  # once

    def test_a_database_from_before_hats_lost_their_identities_keeps_working(self):
        conn = sqlite3.connect(":memory:")
        conn.executescript(
            "CREATE TABLE sessions (id INTEGER PRIMARY KEY, employee TEXT, verdict_sha TEXT, origin TEXT);"
            "CREATE TABLE employees (name TEXT); CREATE TABLE queue (id INTEGER PRIMARY KEY, employee TEXT NOT NULL);"
            "INSERT INTO sessions(id, employee, verdict_sha) VALUES (1, 'juno', 'abc');"
        )
        hwlib.ensure_session_schema(conn)
        row = conn.execute("SELECT employee, verdict_sha, hat, verdict_tree FROM sessions").fetchone()
        self.assertEqual(row, ("juno", "abc", None, None))  # the old columns stay, unused; the old verdict matches no tree

    def test_answers_task_prints_answers_given_to_earlier_sessions(self):
        with emp.database() as conn:
            conn.executescript(
                "CREATE TABLE sessions (id INTEGER PRIMARY KEY, task_id INTEGER);"
                "CREATE TABLE questions (id INTEGER PRIMARY KEY, task_id INTEGER, session_id INTEGER, question TEXT, answer TEXT,"
                " status TEXT, asked_at TEXT, answered_at TEXT, delivered_at TEXT);"
                "INSERT INTO sessions VALUES (7, 20), (8, 20), (9, 21);"
                "INSERT INTO questions VALUES (1, 20, 7, 'Which file?\nmore', 'guard.py', 'answered', 'a', 'b', 'b'),"
                " (2, 20, 7, 'Open?', NULL, 'open', 'a', NULL, NULL), (3, 21, 9, 'Other task?', 'no', 'answered', 'a', 'b', NULL),"
                " (4, 20, 8, 'Mine?', 'yes', 'answered', 'a', 'b', NULL);"
            )
        self.assertEqual(emp.answers(8, task=True), ["Answer from the user to Q1, asked by S7 on this task (Which file?): guard.py"])
        with emp.database() as conn:
            self.assertIsNone(conn.execute("SELECT delivered_at FROM questions WHERE id=4").fetchone()[0])  # nothing marked read
        self.assertEqual(emp.answers(7, task=True), ["no answers to earlier sessions on this task"])


class ReportTests(ProfileCase):
    """`report` saves a worker's own done, blocked or needs-decision; one it cannot use is refused with the reason."""

    def setUp(self):
        super().setUp()
        schema = re.search(r'SCHEMA = """(.*?)"""', (HOME / "bin" / "lib" / "hw" / "store.py").read_text(), re.S).group(1)
        with contextlib.closing(emp.connect()) as conn:
            conn.executescript(schema)
            hwlib.ensure_session_schema(conn)
            conn.execute("INSERT INTO tasks(id,title,status,created_at,updated_at) VALUES (1,'t','active','x','x')")
            conn.execute(
                "INSERT INTO sessions(task_id,repo,base,branch,worktree,agent,pane_id,hat,status,created_at,updated_at) "
                "VALUES (1,'api','main','b',?,'w','p1','build','running','x','x')",
                (str(self.repo),),
            )
            conn.commit()
        self.pane = "p1"
        self.enterContext(patch.object(emp, "process_pane", lambda hint=None: self.pane))
        self.enterContext(patch.dict(os.environ))
        for name in ("HW_SESSION", "HW_HAT", "HERDR_PANE_ID"):
            os.environ.pop(name, None)

    def saved(self):
        with contextlib.closing(sqlite3.connect(hwlib.DB_PATH)) as conn:
            return conn.execute("SELECT session_id, kind, text, pr, qa FROM reports ORDER BY id").fetchall()

    def test_a_report_is_saved_for_the_session_of_this_pane(self):
        self.assertEqual(run("report", "needs-decision", "Red or blue?", "Round or square?")[0], 0)
        done = ("done", "built", "--pr", "none", "--qa", "ran it", "--follow-ups", "docs", "--learnings", "none")
        self.assertEqual(run("report", *done)[0], 0)
        self.assertEqual(run("report", "waiting", "the suite")[0], 0)
        self.assertEqual(
            self.saved(),
            [
                (1, "needs-decision", "Red or blue?", None, None),
                (1, "needs-decision", "Round or square?", None, None),
                (1, "done", "built", "none", "ran it"),
                (1, "follow-ups", "docs", None, None),
                (1, "learnings", "none", None, None),
                (1, "waiting", "the suite", None, None),
            ],
        )

    def test_a_report_it_cannot_use_is_refused_with_the_reason_and_not_saved(self):
        done = ("done", "built", "--pr", "none", "--qa", "ran it")
        for argv, said in (
            (("learnings", "x"), "needs-decision"),  # a note comes with `done` only
            (("waiting",), "text"),
            (("waiting", "the suite", "--learnings", "x"), "only `done`"),
            (("finished", "built"), "needs-decision"),  # names the kinds there are
            (("blocked",), "text"),
            (("blocked", "  "), "text"),
            (("needs-decision", "Red?", ""), "text"),
            (("done", "built", "--qa", "ran it"), "--pr"),
            (("done", "built", "--pr", "none"), "--qa"),
            ((*done[:3], "raised", *done[4:]), "URL or `none`"),
            (("done", "built", "tested", *done[2:]), "one"),
            (("blocked", "no login", "--qa", "ran it"), "only `done`"),
            (("needs-decision", "Red?", "--pr", "none"), "only `done`"),
        ):
            with self.subTest(argv=argv):
                code, _, err = run("report", *argv)
                self.assertEqual((code, said in err), (1, True), err)
        self.assertEqual(self.saved(), [])

    def test_done_takes_follow_ups_and_learnings_and_refuses_without_them(self):
        done = ("done", "built", "--pr", "none", "--qa", "ran it")
        for given in ((), ("--follow-ups", "x"), ("--learnings", "y"), ("--follow-ups", "x", "--learnings", " ")):
            code, _, err = run("report", *done, *given)
            self.assertEqual((code, "--follow-ups and --learnings" in err), (1, True), err)
        self.assertEqual(self.saved(), [])
        for follow_ups, learnings in (("docs left", "run it alone"), ("none", "none")):
            self.assertEqual(run("report", *done, "--follow-ups", follow_ups, "--learnings", learnings)[0], 0)
        z = _load.load("hw")
        with emp.database() as conn:
            session = conn.execute("SELECT * FROM sessions").fetchone()
            for block in z.report_blocks(conn.execute("SELECT * FROM reports ORDER BY id").fetchall()):
                z.keep_notes(conn, session, block)
            notes = [tuple(r) for r in conn.execute("SELECT kind, text FROM events WHERE kind IN ('follow-ups','learnings') ORDER BY id")]
        self.assertEqual(notes, [("follow-ups", "S1: docs left"), ("learnings", "S1: run it alone")])

    def test_blocked_and_waiting_take_one_text(self):
        for kind in ("blocked", "waiting"):
            code, _, err = run("report", kind, "a", "b", "c")
            self.assertEqual((code, "one pair of quotes" in err), (1, True), err)
        self.assertEqual(self.saved(), [])

    def test_a_worker_reports_only_for_its_own_session(self):
        for pane, claim in ((None, {}), ("elsewhere", {}), ("p1", {"HW_SESSION": "S2"})):
            with self.subTest(pane=pane, claim=claim), patch.dict(os.environ, claim):
                self.pane = pane
                code, _, err = run("report", "blocked", "no login")
                self.assertEqual(code, 1, err)
        self.pane = "p1"
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            cli.main(["report", "blocked", "no login", "--session", "S1"])  # no option names a session
        self.assertEqual(self.saved(), [])


class OldDatabaseTests(unittest.TestCase):
    """A profile from before the rename to Herdwright still calls its database `zed.db` until `bin/hw start` renames it."""

    def test_a_worker_command_does_not_create_an_empty_database_in_front_of_the_old_one(self):
        with tempfile.TemporaryDirectory() as tmp:
            old, new = Path(tmp) / "zed.db", Path(tmp) / "hw.db"
            old.write_bytes(b"")
            with patch.object(hwlib, "OLD_DB_PATH", old), patch.object(hwlib, "DB_PATH", new):
                with self.assertRaises(SystemExit) as refused:
                    emp.connect()
                self.assertEqual(
                    refused.exception.code,
                    f"hw-employee: this profile is from before the rename to Herdwright: its database "
                    f"is still {old}. Run `bin/hw start` first: it renames the profile's old names once.",
                )
                self.assertFalse(new.exists())
                old.rename(new)  # what `start` does
                emp.connect().close()


class EarlierAnswersTests(assign.AssignCase):
    def test_the_first_prompt_points_to_earlier_answers(self):
        self.spawn("build")
        self.assertNotIn("answers --task", self.mock_prompt_worker.call_args.args[1])
        self.finish(1)
        self.conn.execute(
            "INSERT INTO questions(task_id, session_id, question, answer, status, asked_at, answered_at) "
            "VALUES (20, 1, 'Which?', 'This one', 'answered', 'x', 'y'), (20, 1, 'Still open?', NULL, 'open', 'x', NULL)"
        )
        self.conn.commit()
        self.spawn("build")
        self.assertIn(
            "The user answered 1 question of earlier sessions on this task: read them with `hw-employee answers --task` before you ask again. ",
            self.mock_prompt_worker.call_args.args[1],
        )


class FindingsInTheFirstPromptTests(assign.AssignCase):
    FINDINGS = "Findings drafts from earlier sessions on this task, read them: "

    def test_the_first_prompt_names_earlier_findings_drafts(self):
        self.z.log_event(self.conn, 20, "findings", "S2 review clean: /tmp/notes.md")
        self.z.log_event(self.conn, 20, "findings", "S3 qa notes: /tmp/more.md")
        self.conn.commit()
        self.spawn("build")
        self.assertIn(self.FINDINGS + "S2 review clean: /tmp/notes.md; S3 qa notes: /tmp/more.md. ", self.mock_prompt_worker.call_args.args[1])

    def test_a_build_without_blockers_to_answer_reads_no_blocker_rule(self):
        bare = self.z.hat_intro(self.conn, "build", 20)
        self.assertTrue(bare.endswith("Before HW:DONE run `hw-employee finish`. "), bare)  # nothing after the hat's own words
        self.z.log_event(self.conn, 20, "findings", "S2 review clean: /tmp/notes.md")
        self.assertEqual(self.z.hat_intro(self.conn, "build", 20), bare + self.FINDINGS + "S2 review clean: /tmp/notes.md. ")
        # blockers a finished build already answered are not this build's
        self.z.log_event(self.conn, 21, "findings", "S4 review blockers: /tmp/findings.md")
        self.z.log_event(self.conn, 21, "finish", "S5 build")
        self.assertEqual(self.z.hat_intro(self.conn, "build", 21), bare + self.FINDINGS + "S4 review blockers: /tmp/findings.md. ")

    def test_a_build_after_blockers_is_told_each_blocker_by_name_and_how_to_answer_it(self):
        long = "src/b.py:7 ground: requirement. " + "The export drops the last row of every report it writes. " * 3
        draft = self.root / "findings.md"
        draft.write_text(f"- [blocker] src/a.py:3 ground: bug. The guard lets an admin through\n- [nit] a name\n- [blocker] {long}\n")
        self.z.log_event(self.conn, 20, "findings", f"S1 review blockers: {draft}")
        bare = self.z.hat_intro(self.conn, "review", 20)
        self.assertNotIn("S1#1", bare)  # only a build answers them
        intro = self.z.hat_intro(self.conn, "build", 20)
        self.assertIn("S1#1 (src/a.py:3 ground: bug. The guard lets an admin through)", intro)
        self.assertIn(f"S1#2 ({long[:80]})", intro)
        rule = self.z.ANSWER_BLOCKERS
        self.assertIn(rule, intro)
        self.assertLessEqual(len(rule.split()), 40)
        for said in (
            "tick a plan step that names it",
            "the test or run that proves it closed",
            "the answer on record if it is not fixed",
            "`--evidence`",
            "`finish` refuses otherwise",
        ):
            self.assertIn(said, rule)


if __name__ == "__main__":
    unittest.main()


class NoTeamChatTests(unittest.TestCase):
    """T522: there is no team chat, so a session has nothing to say or read in one."""

    def test_hw_employee_has_no_say_or_chat(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        env = os.environ | {"HW_PROFILE_DIR": folder.name}  # never the real profile
        for args in (["say", "hi"], ["chat"]):
            r = subprocess.run([sys.executable, str(HOME / "bin" / "hw-employee"), *args], env=env, capture_output=True, text=True)
            self.assertEqual(r.returncode, 2, f"{args}: {r.stdout}{r.stderr}")
            self.assertIn("invalid choice", r.stderr)
