"""Team mode, T500: a teammate whose session died is restarted once (then the user is asked), and a teammate whose task
waits on the user or on Herdwright is free to take other work. The DB, the spawn and close commands and the picking rule
are real, in a throwaway profile; herdr is stubbed as in test_hw_assign, and `hw_cli` runs the command in this process."""

import contextlib
import io
import unittest
from unittest.mock import patch

import _load  # noqa: F401  (puts bin/lib on sys.path)

import hwconductor
import test_hw_conductor as conductor
from test_hw_assign import AssignCase
from test_hw_team import TeamCase

OTHER = {"w9:p9": {"agent_status": "working"}}  # herdr answered: the coordinator's own pane is listed, the session's is not


class RestartCase(TeamCase):
    def setUp(self):
        super().setUp()
        self.calls, self.alerts = [], {}
        patcher = patch.object(self.z, "hw_cli", side_effect=self.hw_in_process)
        patcher.start()
        self.addCleanup(patcher.stop)

    def hw_in_process(self, args):
        """`bin/hw <args>` as the watcher runs it, here in this process: (exit code, output)."""
        self.calls.append(args)
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            try:
                getattr(self.z, "cmd_" + args[0])(args[1:])
                code = 0
            except SystemExit as e:
                code = e.code if isinstance(e.code, int) else 1
        return code, out.getvalue()

    def look_gone(self, sid, looks=None):
        """The watcher's gone check of session `sid`, with its agent missing for `looks` looks (default: until it acts)."""
        self.conn.commit()
        s = self.session(sid)
        return [line for _ in range(looks or self.z.GONE_LOOKS) for line in self.z.gone_events(self.conn, s, OTHER, self.alerts)]

    def sessions_of(self, tid=20):
        return self.conn.execute("SELECT * FROM sessions WHERE task_id=? ORDER BY id", (tid,)).fetchall()

    def events(self, kind, tid=20):
        return [r["text"] for r in self.conn.execute("SELECT text FROM events WHERE task_id=? AND kind=? ORDER BY id", (tid, kind))]

    def spawn_calls(self):
        return [c for c in self.calls if c[0] == "spawn"]


class FailedSessionTests(RestartCase):
    def test_a_gone_session_is_restarted_by_the_same_teammate(self):
        self.teammate("maya")
        self.teammate("ben")
        sid = self.spawn("build", teammate="maya")
        lines = self.look_gone(sid)
        self.assertEqual(len(self.sessions_of()), 2)  # the one that died, and its restart
        old, new = self.sessions_of()
        self.assertEqual((old["id"], old["status"]), (sid, "closed"))
        self.assertEqual((new["teammate"], new["hat"], new["status"], new["branch"]), ("maya", "build", "running", old["branch"]))
        self.assertEqual(len(self.spawn_calls()), 1)
        [restart] = [e for e in self.events("conductor") if "restart" in e]
        self.assertIn(f"build restarted: S{sid} → S{new['id']} (maya)", restart)
        self.assertIn("gone", restart)
        self.assertEqual(len(lines), 1)
        self.assertIn(f"restarted as S{new['id']}", lines[0])

    def test_a_second_failure_asks_instead_of_restarting(self):
        self.teammate("maya")
        first = self.spawn("build")
        self.look_gone(first)
        second = self.sessions_of()[-1]["id"]
        lines = self.look_gone(second)
        self.assertEqual(len(self.sessions_of()), 2)  # no third session
        self.assertEqual(len(self.spawn_calls()), 1)
        [q] = self.conn.execute("SELECT * FROM questions WHERE task_id=20 AND status='open'").fetchall()
        for word in ("Maya", "build", "bin/hw spawn"):
            self.assertIn(word, q["question"])
        self.assertEqual(self.conn.execute("SELECT status FROM tasks WHERE id=20").fetchone()[0], "waiting_user")
        self.assertEqual(len(lines), 1)
        self.assertIn("asked", lines[0])

    def test_the_restart_keeps_the_teammate_and_never_gives_a_builder_its_own_review(self):
        self.teammate("maya")
        self.teammate("ben")
        self.open_session("ben", 20, "build", "closed")  # ben built T20
        sid = self.spawn("review", teammate="maya")
        self.look_gone(sid)
        self.assertEqual([s["teammate"] for s in self.sessions_of()], ["ben", "maya", "maya"])

    def test_a_role_change_or_a_pin_cannot_give_a_review_to_its_builder_by_a_restart(self):
        self.teammate("maya")
        sid = self.spawn("review", teammate="maya")
        self.open_session("maya", 20, "build", "closed")  # maya built T20 after all
        lines = self.look_gone(sid)
        self.assertEqual(len(self.sessions_of()), 2)  # her build, and the review that died: none started
        self.assertIn("nobody reviews their own build", " ".join(lines))

    def test_a_finished_or_waiting_session_is_not_restarted(self):
        """The watcher looks only at `running` and `waiting_user` sessions; a waiting one whose agent is gone is closed
        and its answer later replaces it (replace_gone), as before. A usage-limit stop and a protocol lapse are the
        watcher's own (limit_line, lapse_tick); neither goes through gone_events."""
        self.teammate("maya")
        sid = self.spawn("build")
        self.z.add_question(self.conn, 20, sid, "Which port?")
        lines = self.look_gone(sid)
        self.assertEqual([c[0] for c in self.calls], ["close"])
        self.assertEqual(len(self.sessions_of()), 1)
        self.assertEqual(self.events("conductor"), [])
        self.assertIn("GONE", lines[0])
        self.assertNotIn("restart", " ".join(lines))

    def test_a_restart_that_is_refused_is_told_once_and_not_retried(self):
        self.teammate("maya")
        sid = self.spawn("build")
        self.teammate("maya", status="paused")  # a paused teammate takes no new step: spawn refuses (exit 1)
        lines = self.look_gone(sid, 3 * self.z.GONE_LOOKS)
        self.assertEqual(len(self.sessions_of()), 1)
        self.assertEqual(len(self.spawn_calls()), 1)  # it counted as the one restart: nothing loops
        [restart] = [e for e in self.events("conductor") if "restart" in e]
        self.assertIn("paused", restart)
        self.assertEqual(len(lines), 1)
        self.assertIn("paused", lines[0])
        self.assertIn("bin/hw spawn", lines[0])


class WorkerGoneTests(AssignCase):
    """Existing behaviour to protect: with team mode off a gone worker is closed and told, nothing more."""

    def test_without_a_team_a_gone_worker_is_only_closed_and_told(self):
        sid = self.spawn("build")
        calls, alerts = [], {}
        with patch.object(self.z, "hw_cli", side_effect=lambda args: calls.append(args) or (0, "closed")):
            self.conn.commit()
            lines = [line for _ in range(self.z.GONE_LOOKS) for line in self.z.gone_events(self.conn, self.session(sid), OTHER, alerts)]
        self.assertEqual([c[0] for c in calls], ["close"])
        self.assertEqual(len(lines), 1)
        self.assertIn("GONE", lines[0])
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM events WHERE kind='conductor'").fetchone()[0], 0)


class ParkingCase(RestartCase):
    def park(self, slug, tid=21, hat="build", agent_status="idle"):
        """A session of `slug` on T<tid> that asked and waits, its pane in herdr in `agent_status`."""
        sid = self.open_session(slug, tid, hat, "waiting_user")
        self.conn.execute("UPDATE sessions SET pane_id=? WHERE id=?", (f"p{sid}", sid))
        self.conn.commit()
        self.live = getattr(self, "live", {}) | {f"p{sid}": {"agent": "claude", "agent_status": agent_status}}
        patcher = patch.object(self.z, "live_agents", side_effect=lambda: self.live)
        patcher.start()
        self.addCleanup(patcher.stop)
        return sid

    def asks_and_waits(self):
        """Maya's build of T20 asked the user and waits (its pane idle); (session id, question)."""
        sid = self.spawn("build")
        q = self.z.add_question(self.conn, 20, sid, "Which port?")
        self.conn.commit()
        self.mock_prompt_worker.reset_mock()  # the start's own prompt
        self.live = {self.session(sid)["pane_id"]: {"agent": "claude", "agent_status": "idle"}}
        patcher = patch.object(self.z, "live_agents", side_effect=lambda: self.live)
        patcher.start()
        self.addCleanup(patcher.stop)
        return sid, self.conn.execute("SELECT * FROM questions WHERE id=?", (q,)).fetchone()

    def answer(self, q):
        self.z.answer_question(self.conn, q, "9196")
        self.conn.commit()

    def deliver(self, sid):
        return self.z.deliver_answers(self.conn, self.session(sid), 1, {})


class ParkingTests(ParkingCase):
    def test_a_spawn_takes_a_teammate_whose_task_waits(self):
        self.teammate("maya", roles="build")
        self.park("maya")
        sid = self.spawn("build")
        self.assertEqual(self.session(sid)["teammate"], "maya")

    def test_a_session_that_asked_and_carried_on_keeps_the_teammate_busy(self):
        self.teammate("maya", roles="build")
        self.park("maya", agent_status="working")
        with self.assertRaises(SystemExit) as e:
            self.spawn("build")
        self.assertEqual(e.exception.code, 75)

    def test_a_queued_step_starts_when_a_teammate_is_parked(self):
        self.teammate("maya", roles="build")
        running = self.open_session("maya", 21, "build")
        with self.assertRaises(SystemExit) as e:
            self.spawn("build")  # maya is busy: the step waits for a teammate
        self.assertEqual(e.exception.code, 75)
        self.conn.execute("UPDATE sessions SET status='waiting_user', pane_id='p9' WHERE id=?", (running,))
        self.conn.commit()
        self.live = {"p9": {"agent": "claude", "agent_status": "idle"}}
        with patch.object(self.z, "live_agents", side_effect=lambda: self.live):
            hwconductor.tick(self.conn, self.alerts, self.hw_in_process, free=lambda: True)
        started = [s for s in self.sessions_of() if s["teammate"] == "maya"]
        self.assertEqual([(s["status"], s["hat"]) for s in started], [("running", "build")])

    def test_an_answer_waits_until_the_teammate_is_free_then_resumes_the_task(self):
        self.teammate("maya", roles="build")
        sid, q = self.asks_and_waits()
        other = self.open_session("maya", 30, "build")  # she took T30's build while T20 waited
        self.answer(q)
        self.assertIsNone(self.deliver(sid))
        self.mock_prompt_worker.assert_not_called()  # held: she is on T30
        self.assertEqual(self.session(sid)["status"], "waiting_user")
        self.assertIsNone(self.conn.execute("SELECT delivered_at FROM questions WHERE id=?", (q["id"],)).fetchone()[0])
        self.close(other)
        self.assertIsNone(self.deliver(sid))
        self.mock_prompt_worker.assert_called_once()
        self.assertEqual(self.session(sid)["status"], "running")

    def test_relay_holds_an_answer_for_a_teammate_on_another_step(self):
        self.teammate("maya", roles="build")
        sid, q = self.asks_and_waits()
        self.open_session("maya", 30, "build")
        self.output.truncate(0)
        with patch.object(self.z, "prompt_problem", return_value=("idle", None)):
            self.z.cmd_relay([f"Q{q['id']}", "9196"])
        self.mock_prompt_worker.assert_not_called()
        self.assertIn("its teammate is on another step", self.output.getvalue())
        self.assertEqual(self.session(sid)["status"], "waiting_user")

    def test_an_answer_is_delivered_at_once_when_she_is_free(self):
        self.teammate("maya", roles="build")
        sid, q = self.asks_and_waits()
        self.answer(q)
        self.assertIsNone(self.deliver(sid))
        self.mock_prompt_worker.assert_called_once()
        self.assertEqual(self.session(sid)["status"], "running")

    def test_a_held_answer_does_not_take_a_slot_ahead_of_a_queued_step(self):
        self.teammate("maya", roles="build")
        sid, q = self.asks_and_waits()
        self.open_session("maya", 30, "build")
        self.answer(q)
        args = ["30", "repo=api", "base=main", f"branch={self.branch}", f"brief={self.brief}", "hat=qa"]
        self.conn.execute("INSERT INTO events(task_id, ts, kind, text) VALUES (30,'x','queued',?)", (hwconductor.queue_text("qa", args),))
        self.conn.commit()
        cli = conductor.Cli(str(self.profile / "db" / "hw.db"), spawn=(0, "ok"))
        hwconductor.tick(self.conn, self.alerts, cli, idle={sid}, free=lambda: True)
        self.assertEqual([c[0] for c in cli.calls], ["spawn"])  # the answer is held for her: it does not stand in the queue's way


class AnswerWithoutATeammateTests(AssignCase):
    """Existing behaviour to protect: a worker's answer (no teammate) is delivered by the watcher as before."""

    def test_an_answer_to_a_worker_is_delivered_when_it_is_idle(self):
        sid = self.spawn("build")
        self.mock_prompt_worker.reset_mock()  # the start's own prompt
        q = self.z.add_question(self.conn, 20, sid, "Which port?")
        self.z.answer_question(self.conn, self.conn.execute("SELECT * FROM questions WHERE id=?", (q,)).fetchone(), "9196")
        self.conn.commit()
        self.assertIsNone(self.z.deliver_answers(self.conn, self.session(sid), 1, {}))
        self.mock_prompt_worker.assert_called_once()
        self.assertEqual(self.session(sid)["status"], "running")


if __name__ == "__main__":
    unittest.main()
