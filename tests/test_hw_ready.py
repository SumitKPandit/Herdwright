"""What a finished task keeps (T375): each DONE's summary for its result line, its follow-ups, its token total."""

from unittest.mock import patch

import _load
import test_hw_tokens


class FinishedTaskTests(test_hw_tokens.ProfileCase):
    def done(self, s, summary, follow_ups="none"):
        with patch.object(self.z, "done_tokens_line", return_value="Tokens: -"):
            self.z.record_block(self.conn, s, _load.block(self.z, "done", summary, qa="ran it", follow_ups=follow_ups))

    def result(self, t):
        self.conn.execute("UPDATE tasks SET status='done' WHERE id=?", (t,))
        return self.z.result_line(self.conn, self.conn.execute("SELECT * FROM tasks WHERE id=?", (t,)).fetchone())

    def test_the_result_line_is_the_builds_own_summary(self):
        t = self.task()
        build, qa = self.session(t), self.session(t, hat="qa")
        self.done(qa, "QA clean: greeting shown.")  # reported out of order
        self.done(build, "Added a greeting. More detail.")
        self.assertEqual(self.result(t), "Added a greeting.")

    def test_older_records_match_a_done_to_the_session_it_closed_before(self):
        """Recorded before sessions.summary: a session's done event comes between its spawn and its close (T342)."""
        t = self.task()
        build, qa = self.session(t)["id"], self.session(t, hat="qa")["id"]
        events = [("spawn", f"S{build} build"), ("done", "Added a greeting"), ("finish", f"S{build} build"), ("close", f"S{build} closed")]
        events += [("spawn", f"S{qa} qa"), ("done", "QA clean: greeting shown"), ("close", f"S{qa} closed")]
        for kind, text in events:
            self.conn.execute("INSERT INTO events(task_id,ts,kind,text) VALUES (?,'now',?,?)", (t, kind, text))
        self.assertEqual(self.result(t), "Added a greeting")

    def test_follow_ups_are_kept_once_and_none_is_not(self):
        s = self.session(self.task())
        for follow_ups in ("file a task", "file a task", "None.", "none.", "N/A", "-", "None"):
            self.done(s, "Added a greeting", follow_ups)
        rows = self.conn.execute("SELECT text FROM events WHERE kind='follow-ups'").fetchall()
        self.assertEqual([r[0] for r in rows], [f"S{s['id']}: file a task"])

    def test_a_database_from_before_the_summary_column_gains_it(self):
        sid = self.session(self.task())["id"]
        self.conn.executescript("ALTER TABLE sessions DROP COLUMN summary;")
        conn = self.z.db()
        self.addCleanup(conn.close)
        self.assertIsNone(conn.execute("SELECT summary FROM sessions WHERE id=?", (sid,)).fetchone()[0])

    def test_task_show_counts_the_tokens_afresh(self):
        def total():
            self.z.cmd_task(["show", f"T{t}"])
            return [l.split() for l in self.output.getvalue().splitlines() if l.startswith("  total")][-1]

        t = self.task()
        s = self.session(t, "rid-1")
        self.assertEqual(total(), "total none counted (1 session not counted)".split())
        self.transcript(s, (0, 1_000_000, 0, 0))
        self.assertIn(self.z.fmt_usage({"output": 1_000_000}).split()[0], total())
        self.transcript(s, (0, 1_000_000, 0, 0), (0, 2_000_000, 0, 0))  # the session went on after the index was built
        self.assertIn(self.z.fmt_usage({"output": 3_000_000}).split()[0], total())
