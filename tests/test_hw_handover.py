"""T392: a build whose context passes the hand-over level is asked to save its state; the fresh build is told where it is.
The watcher's side (AskTests) and the fresh build's first prompt (PromptTests). The worker's command is in
test_hw_employee, the replacement in test_hw_conductor."""

import json
import unittest
from unittest.mock import patch

import _load  # noqa: F401  (drops a worker session's HW_* variables; puts bin/lib on sys.path)

import hwlib
from test_hw_assign import AssignCase
from test_hw_tokens import TokenTests


def context(n):
    """A call (input, output, cache-write, cache-read) whose context is n tokens."""
    return (10, 500, 20, n - 30)


class AskTests(unittest.TestCase):
    task, session, transcript = TokenTests.task, TokenTests.session, TokenTests.transcript  # its fixtures, not its tests

    def build(self, *contexts, hat="build", pane="p1"):
        t = self.task()
        s = self.session(t, f"rid-{hat}-{pane}", hat=hat, status="running", pane=pane)
        self.transcript(s, *(context(n) for n in contexts))
        return s

    def level(self, value):
        (self.root / "config").mkdir(exist_ok=True)
        (self.root / "config" / "settings.json").write_text(json.dumps({"handover_tokens": value}))

    def look(self, sessions, prompts, state="working"):
        """One look of the watcher at each session, the token index brought up to date first."""
        self.z.token_index(refresh=True)
        out = []
        with patch.object(self.z, "prompt_worker", side_effect=lambda agent, text: prompts.append((agent, text)) or (True, "")):
            for s in sessions:
                out += self.z.health_events(self.conn, s, {"agent_status": state}, state, self.alerts)
        self.conn.commit()
        return out

    def asked_events(self, s):
        return self.conn.execute("SELECT * FROM events WHERE task_id=? AND kind='handover-asked'", (s["task_id"],)).fetchall()

    def setUp(self):
        TokenTests.setUp(self)
        self.alerts = {}
        self.level(300_000)

    def test_a_build_past_the_level_is_asked_once(self):
        s = self.build(100_000, 310_000)
        prompts = []
        self.look([s], prompts)
        self.assertEqual([agent for agent, _ in prompts], [s["agent"]])
        text = prompts[0][1]
        self.assertIn(str(hwlib.handover_note(s["task_id"], s["id"])), text)
        self.assertIn("hw-employee handover", text)
        self.assertIn("HW:WAITING", text)
        self.assertEqual(len(self.asked_events(s)), 1)

    def test_below_the_level_nothing_is_asked(self):
        s = self.build(290_000)
        prompts = []
        self.look([s], prompts)
        self.look([s], prompts)
        self.assertEqual((prompts, self.asked_events(s)), ([], []))

    def test_a_build_is_asked_only_once(self):
        s = self.build(310_000)
        prompts = []
        self.look([s], prompts)
        self.transcript(s, context(310_000), context(320_000))
        self.look([s], prompts)
        self.assertEqual(len(prompts), 1)
        self.assertEqual(len(self.asked_events(s)), 1)

    def test_other_hats_are_not_asked(self):
        sessions = [self.build(310_000, hat=hat, pane=f"p{n}") for n, hat in enumerate(("plan", "review", "qa", "analyst"))]
        prompts = []
        self.look(sessions, prompts)
        self.assertEqual(prompts, [])

    def test_the_level_off_asks_nothing(self):
        self.level("off")
        s = self.build(310_000)
        prompts = []
        self.look([s], prompts)
        self.assertEqual((prompts, self.asked_events(s)), ([], []))

    def test_the_index_is_refreshed_while_a_build_runs(self):
        s = self.build(100_000)
        self.assertTrue(self.z.tokens_wanted(self.conn, [s]))
        self.level("off")
        self.assertFalse(self.z.tokens_wanted(self.conn, [s]))

    def test_an_ignored_ask_wakes_the_coordinator_once(self):
        s = self.build(310_000)
        prompts = []
        self.assertEqual([e for e in self.look([s], prompts) if "hand" in e], [])
        self.transcript(s, context(310_000), context(349_000))
        self.assertEqual([e for e in self.look([s], prompts) if "hand" in e], [])
        self.transcript(s, context(310_000), context(351_000))
        woken = [e for e in self.look([s], prompts) if "hand" in e]
        self.assertEqual(len(woken), 1)
        self.assertIn(f"S{s['id']}", woken[0])
        self.assertIn("351.0k", woken[0])
        self.transcript(s, context(310_000), context(380_000))
        self.assertEqual([e for e in self.look([s], prompts) if "hand" in e], [])
        self.assertEqual(len(prompts), 1)


class PromptTests(AssignCase):
    def test_the_fresh_build_is_told_to_read_the_note(self):
        old = self.spawn("build")
        note = hwlib.handover_note(20, old)
        note.parent.mkdir(parents=True, exist_ok=True)
        note.write_text("# Where I am\nStep 3 half done.\n")
        self.z.log_event(self.conn, 20, "handover", f"S{old} handed over: note {note}")
        self.conn.execute("UPDATE sessions SET status='closed' WHERE id=?", (old,))
        self.conn.commit()
        self.spawn("build")
        prompt = self.mock_prompt_worker.call_args.args[1]
        self.assertIn(f"S{old} handed over to you: read its hand-over note {note} first", prompt)


if __name__ == "__main__":
    unittest.main()
