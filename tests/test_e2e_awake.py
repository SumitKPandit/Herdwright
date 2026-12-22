"""The computer is held awake while work runs, end to end: the real `bin/hw watch` against the fake herdr, the fake agent
CLI and a fake `caffeinate` (tests/fakes/), in a throwaway profile (tests/_e2e.py). The fake logs each start and end to
`awake.log` in the world's folder, so no test holds the real computer awake.

| Claim                                                                | Test                                                                |
|----------------------------------------------------------------------|---------------------------------------------------------------------|
| A stopped watcher leaves no process of its world                     | Protect.test_a_stopped_watcher_leaves_no_process_of_its_world       |
| Without a hold tool the watcher still wakes the coordinator          | Protect.test_without_a_hold_tool_the_watcher_still_wakes_the_       |
|                                                                      | coordinator                                                         |
| A hold tool that fails is not a session the watcher cannot look at   | Protect.test_a_failing_hold_is_not_a_session_look_error             |
| A running session starts one hold, bound to the watcher              | Hold.test_a_running_session_starts_one_hold_bound_to_the_watcher    |
| Many sessions and many looks make one hold                           | Hold.test_many_sessions_and_looks_make_one_hold                     |
| The hold has no time limit                                           | Hold.test_the_hold_has_no_time_limit                                |
| A one-shot watcher holds while it runs and leaves nothing            | Hold.test_a_one_shot_watcher_holds_while_it_runs_and_leaves_nothing |
| The hold ends when the last running session ends                     | Hold.test_the_hold_ends_when_the_last_running_session_ends          |
| A new running session after a release holds again                    | Hold.test_a_new_running_session_after_a_release_holds_again         |
| A session waiting for the user and an open PR do not hold            | Hold.test_a_session_waiting_for_the_user_and_an_open_pr_do_not_hold |
| A watcher that returns or exits takes its hold with it               | Hold.test_a_watcher_that_returns_or_exits_takes_its_hold_with_it    |
| A watcher stopped by SIGTERM or SIGHUP takes its hold with it        | Hold.test_a_stopped_watcher_takes_its_hold_with_it                  |
| A watcher killed by SIGKILL leaves no hold behind                    | Hold.test_a_killed_watcher_leaves_no_hold_behind                    |
| With no hold tool everything else runs and the user is told once     | Hold.test_no_hold_tool_runs_everything_else_and_says_so_once        |
| A hold tool that exits is restarted without a storm, told once       | Hold.test_a_hold_tool_that_exits_is_restarted_without_a_storm_and_  |
|                                                                      | told_once                                                           |
"""

import re
import signal
import sqlite3
import unittest

from _e2e import LoopCase, ask

BRANCH = "task/demo"
BUSY = [[{"pause": True}]]  # a worker whose turn does not end: its session stays `running`


class Protect(LoopCase):
    """What the watcher did before it held the computer awake, and must go on doing."""

    def test_a_stopped_watcher_leaves_no_process_of_its_world(self):
        self.w.started(BRANCH, turns=BUSY)
        watcher = self.w.watcher()
        self.w.watch_state_changes(3, running=watcher)
        self.w.stop(watcher)
        self.assertEqual(self.w.processes("run_hw.py"), [])
        self.assertEqual(self.w.processes("caffeinate"), [])

    def test_without_a_hold_tool_the_watcher_still_wakes_the_coordinator(self):
        self.w.without("caffeinate")
        self.w.started(BRANCH, turns=[ask("Red or blue?")])
        out = ""
        while "Q1: Red or blue?" not in out:  # the first look may only say it cannot hold the computer awake
            out += self.w.watch_once().stdout
        self.assertIn("HW:QUESTION", out)

    def test_a_failing_hold_is_not_a_session_look_error(self):
        (self.w.herdr / "caffeinate-exits").write_text("")
        self.w.started(BRANCH, turns=BUSY)
        out = self.w.watch_ticks(4)
        self.assertNotIn("watch error", out)
        self.assertNotIn("could not look at this session", out)


class Hold(LoopCase):
    """A watcher run by hand holds the computer awake (`caffeinate -i -w <its pid>`) while a session is `running` or the
    coordinator is in a turn (here it rests; the turn's case: test_e2e_watcher.py)."""

    def setUp(self):
        super().setUp()
        self.w.rest()

    def watcher(self, options=()):
        """A watcher, stopped at the end of the test even when the test fails before it stops it."""
        watcher = self.w.watcher(options=options)
        self.addCleanup(lambda: watcher.poll() is None and self.w.stop(watcher))
        return watcher

    def log(self):
        path = self.w.herdr / "awake.log"
        return path.read_text().splitlines() if path.exists() else []

    def starts(self):
        """The arguments of each hold started so far."""
        return [line.split(" ", 2)[2] for line in self.log() if line.startswith("start ")]

    def ended(self):
        return self.log().count("ended")

    def holds(self):
        return self.w.processes("caffeinate")

    def running(self, count=1):
        """`count` workers whose turns do not end, each on a branch of its own."""
        return [self.w.started(f"{BRANCH}-{n}", turns=BUSY) for n in range(count)]

    def hold_started(self, count=1):
        self.w.wait_for(f"{count} hold(s) to start", lambda: len(self.starts()) >= count)

    def end(self, session, status="finished"):
        """The session is no longer running: what the watcher does when a worker's DONE is read."""
        conn = sqlite3.connect(self.w.profile / "db" / "hw.db")
        with conn:
            conn.execute("UPDATE sessions SET status=? WHERE id=?", (status, int(session.lstrip("S"))))
        conn.close()

    def test_a_running_session_starts_one_hold_bound_to_the_watcher(self):
        self.running()
        watcher = self.watcher()
        self.hold_started()
        self.assertEqual(self.starts(), [f"-i -w {watcher.pid}"])
        self.w.stop(watcher)

    def test_many_sessions_and_looks_make_one_hold(self):
        self.running(3)
        watcher = self.watcher()
        self.w.watch_state_changes(10, running=watcher)
        self.assertEqual(len(self.starts()), 1)
        self.w.stop(watcher)

    def test_the_hold_has_no_time_limit(self):
        self.running()
        watcher = self.watcher()
        self.hold_started()
        self.assertNotIn("-t", self.starts()[0].split())
        self.w.stop(watcher)

    def test_a_one_shot_watcher_holds_while_it_runs_and_leaves_nothing(self):
        asking = [[{"pause": True}, *ask("Red or blue?")]]
        asks = self.w.started(f"{BRANCH}-0", turns=asking)
        self.w.started(f"{BRANCH}-1", turns=BUSY)  # a second worker that goes on running
        self.w.script(**{asks["agent"].replace("-", "_"): {"turns": asking}, "default": {"turns": BUSY}})
        once = ("--once",)
        watcher = self.watcher(options=once)
        self.hold_started()
        self.w.advance(asks["agent"])  # the first worker asks: the watcher has an event and returns
        self.w.output(watcher)
        self.assertEqual((self.ended(), self.holds()), (1, []))  # the hold went with it, before the watcher was gone
        again = self.watcher(options=once)  # the next one-shot watcher: the other worker still runs
        self.hold_started(2)
        self.w.stop(again)

    def test_the_hold_ends_when_the_last_running_session_ends(self):
        first, second = self.running(2)
        watcher = self.watcher()
        self.hold_started()
        self.end(first["session"])
        self.w.watch_state_changes(3, running=watcher)
        self.assertEqual(self.ended(), 0)  # one still runs
        self.end(second["session"])
        self.w.wait_for("the hold to end", lambda: self.ended() == 1 and not self.holds())
        self.w.stop(watcher)

    def test_a_new_running_session_after_a_release_holds_again(self):
        (first,) = self.running()
        watcher = self.watcher()
        self.hold_started()
        self.end(first["session"])
        self.w.wait_for("the hold to end", lambda: self.ended() == 1)
        self.w.started(f"{BRANCH}-again", turns=BUSY)
        self.hold_started(2)
        self.w.stop(watcher)

    def test_a_session_waiting_for_the_user_and_an_open_pr_do_not_hold(self):
        (waiting,) = self.running()
        conn = sqlite3.connect(self.w.profile / "db" / "hw.db")
        with conn:
            conn.execute("UPDATE sessions SET status='waiting_user', pr_url='https://github.com/o/r/pull/1' WHERE id=?", (int(waiting["session"].lstrip("S")),))
        conn.close()
        watcher = self.watcher()
        self.w.watch_state_changes(5, running=watcher)
        self.assertEqual((self.starts(), self.holds()), ([], []))
        self.w.stop(watcher)

    def test_a_watcher_that_returns_or_exits_takes_its_hold_with_it(self):
        self.running()
        other = self.w.coordinator("hw-b")
        self.w.script()
        watcher = self.watcher()
        self.hold_started()
        self.w.hw("lock", "acquire", "--take-over", coordinator=other)  # the lock is lost: the watcher exits 3
        out = self.w.output(watcher)
        self.assertEqual(watcher.returncode, 3, out)
        self.assertEqual((self.ended(), self.holds()), (1, []))  # not left for `-w` to notice

    def test_a_stopped_watcher_takes_its_hold_with_it(self):
        self.running()
        for number, sig in enumerate((signal.SIGTERM, signal.SIGHUP), 1):
            with self.subTest(sig=sig.name):
                watcher = self.watcher()
                self.hold_started(number)
                watcher.send_signal(sig)
                self.w.output(watcher)
                self.assertEqual((self.ended(), self.holds()), (number, []))

    def test_a_killed_watcher_leaves_no_hold_behind(self):
        self.running()
        watcher = self.watcher()
        self.hold_started()
        watcher.kill()  # nothing runs in it: only `-w` can end the hold
        self.w.output(watcher)
        self.w.wait_for("the hold to end by itself", lambda: not self.holds())
        # the kill reaches the watcher alone: a herdr call it was making runs on and writes into the world's folder,
        # which the cleanup then fails to remove (`Directory not empty`)
        self.w.wait_for("what the killed watcher started to end", lambda: not self.w.group_alive(watcher.pid))

    def test_no_hold_tool_runs_everything_else_and_says_so_once(self):
        self.w.without("caffeinate")
        self.running()
        told = re.compile(r"KEEP AWAKE: .*cannot be held awake here")
        for restart in (False, True):  # the second watcher is a restart: it does not tell again
            watcher = self.watcher()
            self.w.watch_state_changes(5, running=watcher)
            out = self.w.stop(watcher)
            self.assertEqual(len(told.findall(out)), 0 if restart else 1, out)
        self.assertEqual(self.log(), [])

    def test_a_hold_tool_that_exits_is_restarted_without_a_storm_and_told_once(self):
        (self.w.herdr / "caffeinate-exits").write_text("")
        self.running()
        watcher = self.watcher()
        self.w.watch_state_changes(6, running=watcher)
        self.assertIsNone(watcher.poll())  # it did not crash
        out = self.w.stop(watcher)
        self.assertGreaterEqual(len(self.starts()), 2)  # tried again
        self.assertLessEqual(len(self.starts()), 8)  # at most once per look (six looks and the ones around them)
        self.assertEqual(out.count("KEEP AWAKE:"), 1, out)


if __name__ == "__main__":
    unittest.main()
