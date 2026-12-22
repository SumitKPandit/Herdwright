"""Work that stands still, and a wake that cannot be typed (bin/lib/hw/watch.py, hwlib.input_box_is_empty). The watcher
that runs these: test_e2e_watcher.py.

| Claim                                                        | Test                                                          |
|--------------------------------------------------------------|---------------------------------------------------------------|
| An expired login is told once per expiry                     | test_an_expired_login_is_told_once_per_expiry                 |
| Only an empty input box may be typed into                    | test_only_an_empty_input_box_may_be_typed_into                |
| A box held for 15 minutes notifies once                      | test_a_box_held_for_15_minutes_notifies_once                  |
| Standing work wakes once, then notifies once                 | test_standing_work_wakes_once_then_notifies_once              |
| A background run past 30 minutes is no longer work           | test_a_background_run_past_30_minutes_is_no_longer_work       |
| A move restarts the clock                                    | test_a_move_restarts_the_clock                                |
| A long run or a wait on the user raises nothing              | test_a_long_run_or_a_wait_on_the_user_raises_nothing          |
| A restarted watcher does not wake twice                      | test_a_restarted_watcher_does_not_wake_twice                  |
| A notification herdr did not show is asked again             | test_a_notification_herdr_did_not_show_is_asked_again         |
| A wake no turn has ended after is typed again, once          | test_a_wake_no_turn_has_ended_after_is_typed_again_once       |
"""

import json
import subprocess
import time
import unittest
from unittest.mock import patch

import _load  # noqa: F401  (puts bin/lib on the path)
import hwlib
from test_hw_assign import AssignCase

PANE = "w1:p1"
RULE = "─" * 40
GREY = "\x1b[0m\x1b[38;2;136;136;136m"  # as Claude Code draws its rules: a colour whose numbers include a 2
LABELLED = f"{GREY}{RULE} build-t1"  # the rule above the box can carry the session's name


def screen(*box):
    return "\n".join(["❯ an earlier prompt", LABELLED, *box, GREY + RULE, "  ⏵⏵ auto mode on (shift+tab to cycle)"])


EMPTY = screen("\x1b[0m\x1b[38;2;168;168;168m❯\xa0\x1b[0m\r")


class StandingTests(AssignCase):
    def setUp(self):
        super().setUp()
        self.alerts, self.live, self.told = {}, {}, []
        self.shows = True  # whether herdr shows a notification: with no client attached it does not
        self.enterContext(patch.object(self.z.hwrunner, "notify", create=True, side_effect=lambda *a: self.told.append(a) or self.shows))

    def worker(self, state, sid=1, waiting=None, turn=1):
        self.conn.execute(
            "INSERT OR IGNORE INTO sessions(id,task_id,repo,base,branch,worktree,agent,pane_id,status,created_at,updated_at) "
            "VALUES (?,20,'api','main','b','/w',?,?,'running','2026-12-22 13:00','x')",
            (sid, f"build-t{sid}", f"w{sid + 1}:p1"),
        )
        self.conn.commit()
        self.live[f"w{sid + 1}:p1"] = {"agent_status": state, "state_change_seq": turn}
        if waiting:
            self.alerts.setdefault(sid, {})["waiting"] = waiting

    def queued(self, text):
        """An event the watcher has stored and nobody has been shown."""
        self.z.store_events(self.conn, [text])
        self.conn.commit()

    def at(self, seconds):
        return self.z.standing_check(self.conn, self.live, self.alerts, 1_000_000 + seconds)

    def woken(self, *times):
        return [t for t in times if self.at(t)]

    def test_standing_work_wakes_once_then_notifies_once(self):
        self.worker("idle")
        self.assertEqual(self.at(0), [])
        self.assertEqual(self.at(899), [])
        (line,) = self.at(900)
        self.assertIn("T20", line)
        self.assertEqual((self.woken(901, 1799), self.told), ([], []))
        self.assertEqual(self.at(1800), [])
        ((title, body),) = self.told
        self.assertIn("T20", title + body)
        self.assertEqual((self.woken(2700, 9000), len(self.told)), ([], 1))

    def test_a_background_run_past_30_minutes_is_no_longer_work(self):
        self.worker("idle", waiting="the test suite")
        self.assertEqual(self.woken(0, 900, 1799, 1800, 2698), [])
        self.assertEqual(self.woken(2700), [2700])
        self.assertEqual(self.told, [])
        self.at(3600)
        self.assertEqual(len(self.told), 1)

    def test_a_move_restarts_the_clock(self):
        self.worker("idle")
        self.at(0)
        self.conn.execute("INSERT INTO events(task_id, ts, kind, text) VALUES (20,'x','done','moved')")
        self.conn.commit()
        self.assertEqual(self.woken(800, 900, 1699), [])
        self.assertEqual(self.woken(1700), [1700])
        self.worker("idle", turn=2)  # it took a turn
        self.assertEqual(self.woken(1800, 2600), [])
        self.assertEqual((self.woken(2700), self.told), ([2700], []))

    def test_a_long_run_or_a_wait_on_the_user_raises_nothing(self):
        def quiet(*times):
            self.assertEqual((self.woken(*times), self.told), ([], []))

        self.worker("working")
        quiet(0, 900, 1800, 7200)
        self.live, self.alerts = {}, {}
        self.worker("idle", waiting="the test suite")
        quiet(0, 900, 1799)
        self.conn.execute("DELETE FROM sessions")
        self.live, self.alerts = {}, {}
        self.conn.execute("INSERT INTO questions(id,task_id,question,asked_at) VALUES (1,20,'Red or blue?','2026-12-22 13:00')")
        self.conn.commit()
        quiet(0, 900, 1800, 7200)
        self.conn.execute("DELETE FROM questions")
        for status in ("waiting_user", "pr_open", "parked", "done", "cancelled", "intake"):
            with self.subTest(status):
                self.conn.execute("UPDATE tasks SET status=?", (status,))
                self.conn.commit()
                self.alerts = {}
                quiet(0, 900, 1800, 7200)

    def test_a_restarted_watcher_does_not_wake_twice(self):
        self.worker("idle")
        self.assertEqual(self.woken(0, 900), [900])
        self.alerts = {int(k) if k.isdigit() else k: v for k, v in json.loads(json.dumps(self.alerts)).items()}  # as cmd_watch reads it
        self.assertEqual((self.woken(901, 1500), self.told), ([], []))
        self.at(1800)
        self.assertEqual(len(self.told), 1)

    def test_a_notification_herdr_did_not_show_is_asked_again(self):
        def asked(look, *shown):
            """How often herdr is asked at each look; `shown`: whether it shows it, one look each."""
            counts = []
            for self.shows in shown:
                before = len(self.told)
                look()
                counts.append(len(self.told) - before)
            return counts

        self.worker("idle")
        self.woken(0, 900)
        self.assertEqual(asked(lambda: self.at(1800), False, True, True), [1, 1, 0])
        sessions = [{"id": 1, "task_id": 20, "agent": "build-t1"}]
        expired = "  ⎿  Login reached its time limit · Please run /login"
        self.assertEqual(asked(lambda: self.z.login_check(expired, sessions[0], sessions, self.alerts), False, True, True), [1, 1, 0])
        live = {PANE: {"agent_status": "blocked"}}
        self.queued("S1 asks")
        self.z.deliver_to_pane(PANE, live, True, self.alerts, 1_000_000)
        self.assertEqual(asked(lambda: self.z.deliver_to_pane(PANE, live, True, self.alerts, 1_000_900), False, True, True), [1, 1, 0])

    def test_an_expired_login_is_told_once_per_expiry(self):
        expired = "⏺ working on it\n  ⎿  Login reached its time limit · Please run /login\n\n❯ "
        quoted = "⏺ The screen said: Login reached its time limit · Please run /login\n❯ "
        sessions = [{"id": n, "task_id": 20, "agent": f"build-t{n}"} for n in (1, 2)]

        def look(n, shown):
            self.z.login_check(shown, sessions[n - 1], sessions, self.alerts)

        look(1, quoted)
        self.assertEqual(self.told, [])
        look(1, expired)
        look(2, expired)
        look(1, expired)  # a nudge ran into it again
        self.assertEqual([title for title, _ in self.told], ["Claude login expired: run /login"])
        look(1, "⏺ done\n❯ ")  # a turn that ran: the login was renewed
        look(2, expired)
        self.assertEqual(len(self.told), 2)

    def test_only_an_empty_input_box_may_be_typed_into(self):
        empty = {
            "empty": EMPTY,
            "suggestion": screen('❯\xa0\x1b[2mTry "fix the tests"\x1b[0m'),
            "suggestion, combined codes": screen("\x1b[0;38;5;8m❯\xa0\x1b[0;2;38;2;1;2;3mTry it\x1b[22m"),
        }
        held = {
            "typed text": screen("❯\xa0ship it"),
            "typed after dim": screen("❯\xa0\x1b[2mship\x1b[0m it"),
            "two lines": screen("❯\xa0", "  and then"),
            "bash mode": screen("!\xa0ls"),
            "a menu": "  Select model\n  ❯ 1. Default\n  Enter to confirm",
            "nothing read": "",
        }
        for name, shown in empty.items():
            with self.subTest(name):
                self.assertTrue(hwlib.input_box_is_empty(shown))
        for name, shown in held.items():
            with self.subTest(name):
                self.assertFalse(hwlib.input_box_is_empty(shown))

    def test_a_box_held_for_15_minutes_notifies_once(self):
        shown, typed = [screen("❯\xa0ship it")], []
        live = {PANE: {"agent_status": "idle"}}

        def look(seconds):
            self.z.deliver_to_pane(PANE, live, True, self.alerts, 1_000_000 + seconds)

        def prompt(pane, text):
            typed.append(text)
            return subprocess.CompletedProcess([], 0, "", "")

        with (
            patch.object(self.z, "live_agents", return_value=live),
            patch.object(self.z.hwrunner, "read_screen", side_effect=lambda *a, **k: subprocess.CompletedProcess([], 0, shown[0], "")),
            patch.object(self.z.hwrunner, "prompt", side_effect=prompt),
        ):
            self.queued("S1 asks")
            for t in (0, 40, 600, 939):
                look(t)
            self.assertEqual(self.told, [])
            for t in (940, 2000, 9000):
                look(t)
            self.assertEqual((len(self.told), typed), (1, []))
            shown[0] = EMPTY
            look(9001)
            self.assertEqual(len(typed), 1)
            shown[0] = screen("❯\xa0again")
            self.queued("S1 asks more")
            for t in (9002, 9032, 9931):
                look(t)
            self.assertEqual(len(self.told), 1)
            look(9932)
            self.assertEqual((len(self.told), len(typed)), (2, 1))  # a delivered event started it over

    def test_a_wake_no_turn_has_ended_after_is_typed_again_once(self):
        live, typed = {PANE: {"agent_status": "idle"}}, []

        def look(*after):  # seconds after the wake
            for seconds in after:
                self.z.deliver_to_pane(PANE, live, True, self.alerts, woken + seconds)

        def prompt(pane, text):
            typed.append(text)
            return subprocess.CompletedProcess([], 0, "", "")

        def wake(text):
            self.queued(text)
            self.z.queue_delivered(self.z.queue_due(), "hook")
            return time.time()

        with (
            patch.object(self.z, "live_agents", return_value=live),
            patch.object(self.z.hwrunner, "read_screen", return_value=subprocess.CompletedProcess([], 0, EMPTY, "")),
            patch.object(self.z.hwrunner, "prompt", side_effect=prompt),
        ):
            woken = wake("S1 asks")
            look(0, 60, 290)
            self.assertEqual(typed, [])
            look(310, 350, 700, 2000)
            self.assertEqual(len(typed), 1)
            woken = wake("S2 asks")
            self.z.queue_end_turn(ack=True)  # a turn ended since, so nothing died with this one
            look(310, 350, 2000)
            self.assertEqual(len(typed), 1)


if __name__ == "__main__":
    unittest.main()
