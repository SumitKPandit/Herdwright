"""Team mode, end to end (T500): the real `bin/hw` and watcher against a fake herdr and a fake agent CLI (tests/_e2e.py).
A teammate whose session died is restarted once, then the user is asked; a teammate whose task waits on the user is free
for another step. Every class runs once per runtime (`...OnClaude`, `...OnOpenCode`).

| Claim                                                                | Test                                                                 |
|----------------------------------------------------------------------|----------------------------------------------------------------------|
| A teammate's dead session is restarted once, the second asks the user | TeamRestart.test_a_dead_session_is_restarted_once_then_the_user_is_asked |
| A teammate whose task waits on the user takes the next step          | TeamParking.test_a_teammate_whose_task_waits_takes_the_next_step     |
"""

import json
import unittest

import _e2e
from _e2e import LoopCase, ask

BRANCH, OTHER_BRANCH = "task/demo", "task/other"


class TeamCase(LoopCase):
    def setUp(self):
        super().setUp()
        (self.w.profile / "config" / "settings.json").write_text(json.dumps({"runtime": self.RUNTIME, "team_mode": True}))
        (self.w.profile / "team" / "maya").mkdir(parents=True)
        (self.w.profile / "team" / "maya.md").write_text("---\nname: Maya\ncolour: #14b8a6\nseniority: senior\nroles: all\n---\nYou are brisk.\n")

    def started_for_maya(self, branch, turns):
        tid = self.w.task()
        self.w.brief(tid, branch)
        self.w.script(default={"turns": turns})
        s = self.w.spawn(tid, branch) | {"tid": tid}
        self.assertEqual(self.w.session(s["session"])["teammate"], "maya")
        return s


class TeamRestart(TeamCase):
    def test_a_dead_session_is_restarted_once_then_the_user_is_asked(self):
        first = self.started_for_maya(BRANCH, [[{"pause": True}]])
        self.w.kill_pane(first["agent"])
        out = self.w.watch_once().stdout
        self.assertIn("GONE: its agent has been gone for", out)
        self.assertIn("restarted as S2 (build, maya)", out)
        self.assertEqual(
            [(r["id"], r["status"], r["teammate"]) for r in self.w.rows("SELECT id, status, teammate FROM sessions")],
            [(1, "closed", "maya"), (2, "running", "maya")],
        )
        self.assertEqual(self.w.events("conductor"), ["build restarted: S1 → S2 (maya); its agent was gone"])
        self.w.ack_all()

        self.w.kill_pane(self.w.session(2)["agent"])  # the restart dies the same way
        out = self.w.watch_once().stdout
        self.assertIn("restart not started: it already restarted once; asked the user (Q1)", out)
        self.assertEqual(self.w.rows("SELECT COUNT(*) AS n FROM sessions"), [{"n": 2}])  # no third session
        question = self.w.hw("next").stdout
        self.assertIn("Maya", question)
        self.assertIn("died again after its one restart", question)


class TeamParking(TeamCase):
    def test_a_teammate_whose_task_waits_takes_the_next_step(self):
        first = self.started_for_maya(BRANCH, [ask("Red or blue?")])
        self.assertIn("Q1: Red or blue?", self.w.watch_once().stdout)  # T1 waits on the user: Maya's step is parked
        self.assertEqual(self.w.session(first["session"])["status"], "waiting_user")
        second = self.started_for_maya(OTHER_BRANCH, [[{"pause": True}]])  # a step that would wait for a busy teammate
        self.assertEqual(self.w.session(second["session"])["status"], "running")
        self.assertEqual(self.w.session(first["session"])["status"], "waiting_user")


_e2e.per_runtime(globals(), TeamRestart, TeamParking)

if __name__ == "__main__":
    unittest.main()
