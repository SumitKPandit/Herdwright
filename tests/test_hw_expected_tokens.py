"""`bin/hw spawn`: the first session of a task prints the token range past tasks of its size took (T380), or says
plainly why it cannot. Past tasks' figures come from a stubbed token index; herdr is stubbed as in test_hw_assign."""
import json
import unittest
from unittest.mock import patch

import _load  # noqa: F401  (puts bin/lib on sys.path)

from test_hw_assign import AssignCase

M = 1_000_000


class ExpectedTokensTests(AssignCase):
    def setUp(self):
        super().setUp()
        (self.profile / "briefs").mkdir()
        self.conn.execute("UPDATE tasks SET size='normal' WHERE id=20")
        self.conn.commit()
        self.index = {"sessions": {}}
        self.enterContext(patch.object(self.z, "token_index", return_value=self.index))

    def past(self, total, size="normal", status="done", not_counted=False):
        """A past task of the size, whose one session used total tokens (and one more session with no transcript)."""
        tid = self.conn.execute("INSERT INTO tasks(title,status,size,created_at,updated_at) VALUES ('past',?,?,'t','t')",
                                (status, size)).lastrowid
        for counted in (True, False) if not_counted else (True,):
            sid = self.conn.execute(
                "INSERT INTO sessions(task_id,repo,base,branch,worktree,agent,status,created_at,updated_at) "
                "VALUES (?,'api','main','b','w','a','closed','t','t')", (tid,)).lastrowid
            if counted:
                self.index["sessions"][f"S{sid}"] = {"status": "ok", "tokens": {
                    "input": total // 2, "output": total // 4, "cache_read": total // 4, "cache_write": 0}}
        self.conn.commit()

    def spawned(self, hat="plan"):
        """spawn's output: (its plain lines, its JSON line)."""
        start = len(self.output.getvalue())
        self.spawn(hat)
        *lines, last = self.output.getvalue()[start:].splitlines()
        return lines, json.loads(last)

    def expected(self, lines):
        """The range lines, each without the note that hands it to the user (checked here)."""
        found = [l for l in lines if l.startswith("expected tokens")]
        for l in found:
            self.assertTrue(l.endswith(" (pass this on to the user with the start)"), l)
        return [l.removesuffix(" (pass this on to the user with the start)") for l in found]

    def test_first_spawn_shows_the_range_of_past_tasks_of_its_size(self):
        for total in (10, 20, 30, 40, 50):
            self.past(total * M)
        for _ in range(5):
            self.past(900 * M, size="small")  # another size: not in the range
        lines, spawned = self.spawned()
        self.assertEqual(self.expected(lines),
                         ["expected tokens for T20: 20.0M-40.0M, the middle half of 5 past normal tasks"])
        self.assertEqual(spawned["task"], "T20")

    def test_too_few_past_tasks_says_no_history_yet(self):
        lines, _ = self.spawned()
        self.assertEqual(self.expected(lines), ["expected tokens for T20: no history yet "
                                                "(0 past normal tasks with every session counted; 5 needed)"])
        self.conn.execute("DELETE FROM sessions")
        for total in (10, 20, 30, 40):
            self.past(total * M)
        lines, _ = self.spawned()
        self.assertEqual(self.expected(lines), ["expected tokens for T20: no history yet "
                                                "(4 past normal tasks with every session counted; 5 needed)"])

    def test_only_done_fully_counted_tasks_make_the_range(self):
        for total in (10, 20, 30, 40, 50):
            self.past(total * M)
        self.past(900 * M, not_counted=True)  # undercounts
        self.past(900 * M, status="cancelled")
        self.past(900 * M, status="active")
        lines, _ = self.spawned()
        self.assertEqual(self.expected(lines),
                         ["expected tokens for T20: 20.0M-40.0M, the middle half of 5 past normal tasks"])

    def test_a_task_without_a_size_gets_no_range(self):
        for total in (10, 20, 30, 40, 50):
            self.past(total * M)
        self.conn.execute("UPDATE tasks SET size=NULL WHERE id=20")
        self.conn.commit()
        lines, _ = self.spawned()
        self.assertEqual(self.expected(lines), ["expected tokens for T20: no range, the task has no size"])

    def test_a_later_session_prints_no_range(self):
        for total in (10, 20, 30, 40, 50):
            self.past(total * M)
        self.assertEqual(len(self.expected(self.spawned()[0])), 1)
        self.conn.execute("UPDATE sessions SET status='closed' WHERE task_id=20")
        self.conn.commit()
        lines, spawned = self.spawned()
        self.assertEqual(self.expected(lines), [])
        self.assertEqual(spawned["task"], "T20")


if __name__ == "__main__":
    unittest.main()
