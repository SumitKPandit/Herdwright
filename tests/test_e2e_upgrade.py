"""A profile and database from before token caps and the worker message tables were removed (T523) still work, end to
end against the fakes (tests/_e2e.py), once per runtime.
"""

import contextlib
import json
import sqlite3
import unittest

from _e2e import LoopCase, ask, per_runtime

BRANCH = "task/demo"
CAP = r"(?i)token[_ -]?cap"  # any way a command names the removed cap

# the tables of the old inbox, worker messages and team mode, with columns an older database holds
OLD_TABLES = {
    "inbox": "id, kind, task_id, question_id, rating, title, jira, repo, text, status, response, created_at, handled_at",
    "threads": "id, kind, subject, task_id, status, max_messages, created_by, created_at, closed_at, resolution",
    "thread_members": "thread_id, member",
    "receipts": "message_id, member, delivered_at",
    "messages": "id, thread_id, sender, ts, kind, needs, reply_to, body",
    "msg_audit": "id, ts, who, command, env_session, env_employee, pid, ppid, cwd, pane, suspect",
    "employees": "id, name",
    "queue": "id, task_id",
    "team_chat_messages": "id, speaker, text",
}


class UpgradedProfile(LoopCase):
    def database(self):
        """The world's database, opened to write what an older version left in it."""
        return contextlib.closing(sqlite3.connect(self.w.profile / "db" / "hw.db", isolation_level=None))

    def stored_cap(self, tid):
        """Leave task `tid` as an older version did: a cap of 0, the only one a session without a transcript reached."""
        with self.database() as conn:
            if "token_cap" not in {r[1] for r in conn.execute("PRAGMA table_info(tasks)")}:
                conn.execute("ALTER TABLE tasks ADD COLUMN token_cap INTEGER")
            conn.execute("UPDATE tasks SET token_cap=0 WHERE id=?", (tid,))

    def test_a_task_with_a_stored_cap_starts_a_worker(self):
        tid = self.w.task()
        self.w.brief(tid, BRANCH)
        self.w.script()
        self.stored_cap(tid)
        s = self.w.spawn(tid, BRANCH)
        self.assertEqual(len(self.w.agent(s["agent"])["prompts"]), 1)
        for command in (["task", "show", f"T{tid}"], ["status", "--full"]):
            self.assertNotRegex(self.w.hw(*command).stdout, CAP)

    def test_a_stored_cap_raises_no_question_and_no_stop_prompt(self):
        s = self.w.started(BRANCH, turns=[[{"pause": True}]])
        self.stored_cap(s["tid"])
        self.w.watch_ticks(2)
        self.assertEqual(self.w.rows("SELECT question FROM questions"), [])
        self.assertEqual(len(self.w.agent(s["agent"])["prompts"]), 1)
        self.assertEqual(self.w.rows("SELECT token_cap FROM tasks"), [{"token_cap": 0}])

    def test_an_answer_reaches_a_worker_of_a_task_with_a_stored_cap(self):
        s = self.w.started(BRANCH, turns=[ask("Red or blue?"), [{"say": "Blue it is."}]])
        self.w.watch_once()
        self.stored_cap(s["tid"])
        self.w.hw("relay", "Q1", "Blue.")
        self.assertIn("Blue.", self.w.agent(s["agent"])["prompts"][1])
        self.assertEqual(self.w.rows("SELECT status FROM questions"), [{"status": "answered"}])

    def test_an_open_cap_question_is_recorded_and_prompts_nobody(self):
        s = self.w.started(BRANCH, turns=[[{"say": "Waiting."}]])
        self.w.hw("q", "add", f"T{s['tid']}", f"TOKEN CAP T{s['tid']}: the task is at its cap.")
        self.w.hw("relay", "Q1", "Go on.")
        self.assertEqual(self.w.rows("SELECT status, answer FROM questions"), [{"status": "answered", "answer": "Go on."}])
        self.assertEqual(len(self.w.agent(s["agent"])["prompts"]), 1)

    def test_the_cap_field_and_flag_are_refused(self):
        tid = self.w.task()
        for command in (["task", "add", "title=Capped", "token_cap=5M"], ["task", "set", f"T{tid}", "token_cap=5M"], ["configure", "--token-cap", "off"]):
            self.assertNotEqual(self.w.hw(*command, check=False).returncode, 0, command)
        self.assertEqual(self.w.rows("SELECT id FROM tasks"), [{"id": tid}])
        self.assertNotIn("token_caps", json.loads((self.w.profile / "config" / "settings.json").read_text()))
        for command in (["task", "add"], ["configure", "--no-such-flag", "x"], ["help"]):
            r = self.w.hw(*command, check=False)
            self.assertNotRegex(r.stdout + r.stderr, CAP, command)

    def test_a_profile_that_holds_the_cap_setting_starts_and_keeps_it(self):
        path = self.w.profile / "config" / "settings.json"
        path.write_text(json.dumps(json.loads(path.read_text()) | {"token_caps": False}))
        for command in (["start"], ["configure"], ["configure", "--max-sessions", "3"]):
            self.assertNotRegex(self.w.hw(*command).stdout, "(?i)token caps?", command)
        self.assertIs(json.loads(path.read_text())["token_caps"], False)

    def test_the_old_message_tables_are_dropped_after_a_copy(self):
        tid = self.w.task()
        with self.database() as conn:
            for table, columns in OLD_TABLES.items():
                conn.execute(f"CREATE TABLE {table} ({columns})")
                conn.execute(f"INSERT INTO {table} VALUES ({', '.join('?' * len(columns.split(', ')))})", columns.split(", "))
        copies = self.w.profile / ".cache" / "db-backups"

        def kept():
            return sorted(p.name for p in copies.glob("*.db") if not p.name.startswith("hw-"))  # hw-*: the daily rotation

        def tables(database):
            with contextlib.closing(sqlite3.connect(database)) as conn:
                found = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                return {t: conn.execute(f"SELECT * FROM {t}").fetchall() for t in OLD_TABLES if t in found}

        before = tables(self.w.profile / "db" / "hw.db")
        said = self.w.hw("start").stdout
        self.assertEqual(tables(self.w.profile / "db" / "hw.db"), {})
        (copy,) = kept()
        self.assertEqual(tables(copies / copy), before)
        self.assertIn(str(copies / copy), said)
        self.assertIn(f"T{tid}", self.w.hw("status").stdout)
        self.w.hw("start")  # nothing left to drop: no second copy
        self.assertEqual(kept(), [copy])


per_runtime(globals(), UpgradedProfile)

if __name__ == "__main__":
    unittest.main()
