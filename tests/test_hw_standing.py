"""Work that stands still, and a wake that cannot be typed (bin/lib/hw/watch.py, hwclaude.input_box_is_empty). The watcher
that runs these: test_e2e_watcher.py.

| Claim                                                        | Test                                                          |
|--------------------------------------------------------------|---------------------------------------------------------------|
| The login item goes when a session works again or is closed  | test_the_login_item_goes_when_a_session_works_again           |
| A login mark stored before it kept the time still lists      | test_a_login_mark_stored_as_true_still_lists                  |
| Only an empty input box may be typed into                    | test_only_an_empty_input_box_may_be_typed_into                |
| A worker's box is read on both runtimes, wrapping aside      | test_a_workers_input_box_is_read_on_both_runtimes             |
| A box held for 15 minutes notifies once                      | test_a_box_held_for_15_minutes_notifies_once                  |
| Standing work wakes once and notifies nobody                 | test_standing_work_wakes_once_and_notifies_nobody             |
| A task with no worker wakes although others work             | test_a_task_with_no_worker_wakes_while_another_tasks_worker_works |
| A task waiting for a slot is left to start by itself         | test_a_task_waiting_for_a_slot_is_not_named_while_a_worker_works |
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
import hwagents
import hwclaude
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

    def test_standing_work_wakes_once_and_notifies_nobody(self):
        self.worker("idle")
        self.assertEqual(self.at(0), [])
        self.assertEqual(self.at(899), [])
        (line,) = self.at(900)
        self.assertIn("T20", line)
        self.assertEqual((self.woken(901, 1799, 1800, 2700, 9000), self.told), ([], []))

    def second_task(self):
        self.conn.execute("INSERT INTO tasks(id,title,worktype,status,created_at,updated_at) VALUES (21,'Second','task','active','x','x')")
        self.conn.commit()

    def test_a_task_with_no_worker_wakes_while_another_tasks_worker_works(self):
        self.second_task()
        self.worker("working")
        self.assertEqual(self.woken(0, 899), [])
        (line,) = self.at(900)
        self.assertIn("T21", line)
        self.assertNotIn("T20", line)
        self.assertEqual(self.woken(901, 9000), [])

    def test_a_task_waiting_for_a_slot_is_not_named_while_a_worker_works(self):
        self.second_task()
        self.conn.execute("INSERT INTO events(task_id, ts, kind, text) VALUES (21,'x','queued','build waits for a slot')")
        self.conn.commit()
        self.worker("working")
        self.assertEqual(self.woken(0, 900, 1800), [])

    def test_a_background_run_past_30_minutes_is_no_longer_work(self):
        self.worker("idle", waiting="the test suite")
        self.assertEqual(self.woken(0, 900, 1799, 1800, 2698), [])
        self.assertEqual(self.woken(2700), [2700])
        self.assertEqual((self.woken(3600), self.told), ([], []))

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
        self.assertEqual((self.woken(901, 1500, 1800), self.told), ([], []))

    def test_a_notification_herdr_did_not_show_is_asked_again(self):
        def asked(look, *shown):
            """How often herdr is asked at each look; `shown`: whether it shows it, one look each."""
            counts = []
            for self.shows in shown:
                before = len(self.told)
                look()
                counts.append(len(self.told) - before)
            return counts

        live = {PANE: {"agent_status": "blocked"}}
        self.queued("S1 asks")
        self.z.deliver_to_pane(PANE, live, True, self.alerts, 1_000_000)
        self.assertEqual(asked(lambda: self.z.deliver_to_pane(PANE, live, True, self.alerts, 1_000_900), False, True, True), [1, 1, 0])

    def looking(self):
        """The connection of one look, as cmd_watch opens it: its memory is stored by its commit."""
        conn = self.z.db(self.z.Look)
        self.addCleanup(conn.close)
        conn.read_memory()
        return conn

    def logins(self, conn):
        return [i for i in self.z.needs_input(conn) if "login" in i["text"]]

    def test_the_login_item_goes_when_a_session_works_again(self):
        expired = "⏺ working on it\n  ⎿  Login reached its time limit · Please run /login\n\n❯ "
        quoted = "⏺ The screen said: Login reached its time limit · Please run /login\n❯ "
        self.worker("idle", sid=1)
        self.worker("idle", sid=2)
        sessions = [{"id": n, "task_id": 20, "agent": f"build-t{n}"} for n in (1, 2)]
        conn = self.looking()

        def look(n, shown):
            self.z.login_check(shown, sessions[n - 1], sessions, conn.memory)
            conn.commit()

        look(1, quoted)
        self.assertEqual(self.logins(conn), [])
        look(1, expired)
        look(2, expired)
        (item,) = self.logins(conn)
        self.assertEqual((item["task"], item["kind"], item["text"]), (None, "waiting on you", "Claude login expired: run /login"))
        self.assertIn(item, self.z.board_data(conn)["needs_input"])
        with patch.object(self.z, "needs_input", return_value=[item]):
            self.z.cmd_next([])
        self.assertIn("no task · waiting on you: Claude login expired", self.output.getvalue())
        look(1, "⏺ done\n❯ ")  # a turn that ran: the login was renewed
        self.assertEqual(self.logins(conn), [])
        look(2, expired)
        conn.execute("UPDATE sessions SET status='closed' WHERE id=2")
        conn.commit()
        self.assertEqual(self.logins(conn), [])
        self.assertEqual(self.told, [])

    def test_a_login_mark_stored_as_true_still_lists(self):
        self.worker("idle")
        self.conn.execute("INSERT INTO watch_memory VALUES ('1', ?)", (json.dumps({"login_expired": True}),))
        self.conn.execute("INSERT INTO questions(id,task_id,question,asked_at) VALUES (1,20,'Red or blue?','2026-12-22 13:00')")
        self.conn.commit()
        self.assertEqual(len(self.z.needs_input(self.conn)), 2)
        self.assertEqual(len(self.logins(self.conn)), 1)

    def test_a_workers_input_box_is_read_on_both_runtimes(self):
        """The boxes as Claude Code 2.1.356 and OpenCode 2.2.7 drew them with pasted text in them (2026-12-23)."""

        def opencode(*typed):
            footer = ["┃", *typed, "┃", "┃  Build · Some Model · xhigh", "╹▀▀▀▀▀▀▀▀▀▀", "/…/work  shift+tab agents  ctrl+p commands"]
            return "\n".join(["     done", "  ┃  an earlier prompt", "", *(f"   {line}" for line in footer)])

        shown = {
            ("claude", screen("❯\xa0Answer to Q1: Blue, the blue of", "  the sky.", "  Continue.")): "AnswertoQ1:Blue,theblueofthesky.Continue.",
            ("claude", screen("❯\xa0[Pasted text #1 +14 lines]")): "[Pastedtext#1+14lines]",
            ("claude", EMPTY): "",
            ("claude", "a dialog, no box"): None,
            ("opencode", opencode("┃  Answer to Q1: Blue.", "┃  Continue.")): "AnswertoQ1:Blue.Continue.",
            ("opencode", opencode("┃  [Pasted ~15 lines]")): "[Pasted~15lines]",
            ("opencode", opencode("┃")): "",
            ("opencode", "a dialog, no box"): None,
        }
        for (runtime, text), held in shown.items():
            with self.subTest(runtime=runtime, held=held):
                self.assertEqual(hwagents.AGENTS[runtime].input_box_text(text), held)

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
                self.assertTrue(hwclaude.input_box_is_empty(shown))
        for name, shown in held.items():
            with self.subTest(name):
                self.assertFalse(hwclaude.input_box_is_empty(shown))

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
