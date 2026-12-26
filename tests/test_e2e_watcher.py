"""The Claude Code coordinator's watcher outlives its turns, end to end: the real `bin/hw` with its hooks, its detached
watcher and the keeper, against the fake herdr, agent CLI and `caffeinate` (tests/fakes/). Short waits: run_hw.py.

| Claim                                                                | Test                                                                  |
|----------------------------------------------------------------------|-----------------------------------------------------------------------|
| A wake is the turn-end hook's reminder, nothing is typed             | ClaudeWatcher.test_a_waiting_hook_wakes_and_types_nothing             |
| Also outside herdr                                                   | ClaudeWatcher.test_a_waiting_hook_wakes_a_coordinator_without_a_pane  |
| Session start and a turn's end leave a detached watcher              | ClaudeWatcher.test_session_start_and_a_turn_end_leave_a_detached_     |
|                                                                      | watcher                                                               |
| A killed watcher comes back by itself                                | ClaudeWatcher.test_a_killed_watcher_comes_back_by_itself              |
| Any hook of the holder restarts what is missing                      | ClaudeWatcher.test_any_hook_of_the_holder_restarts_what_is_missing    |
| With no hook waiting the wake is typed into the pane, once           | ClaudeWatcher.test_with_no_hook_waiting_the_wake_is_typed_into_the_   |
|                                                                      | pane                                                                  |
| Unsent text or a dialog is never typed over                          | ClaudeWatcher.test_unsent_text_or_a_dialog_is_never_typed_over        |
| A wake whose turn died is typed again, once                          | ClaudeWatcher.test_a_wake_to_a_turn_that_died_is_typed_again_once    |
| Nothing is typed into a working coordinator                          | ClaudeWatcher.test_nothing_is_typed_into_a_working_coordinator        |
| A new holder replaces the earlier holder's watcher                   | ClaudeWatcher.test_a_new_holder_replaces_the_earlier_holders_watcher  |
| So does a new session in the same pane (`/clear`, a new start)       | ClaudeWatcher.test_a_new_session_in_the_same_pane_gets_a_watcher_of_  |
|                                                                      | its_own                                                               |
| A session that never took the lock is not handed it                  | ClaudeWatcher.test_a_session_that_never_took_the_lock_is_not_handed_it|
| A compaction keeps the lock and the watcher                          | ClaudeWatcher.test_a_compaction_keeps_the_lock_and_the_watcher        |
| A changed program restarts the watcher                               | ClaudeWatcher.test_a_changed_program_restarts_the_watcher             |
| An idle Herdwright is left alone                                     | ClaudeWatcher.test_an_idle_herdwright_is_left_alone                   |
| An expired login waits on the user, listed once, with no notification | ClaudeWatcher.test_an_expired_login_waits_on_the_user_without_a_      |
|                                                                      | notification                                                          |
| The computer stays held through a wake of the coordinator            | ClaudeWatcher.test_the_hold_survives_a_wake_of_the_coordinator        |
| A watcher restart leaves no gap in the hold                          | ClaudeWatcher.test_a_watcher_restart_leaves_no_gap_in_the_hold        |
| A coordinator's turn with no worker holds the computer               | ClaudeWatcher.test_a_coordinator_turn_with_no_worker_holds_it         |
| An idle Herdwright releases the hold                                 | ClaudeWatcher.test_an_idle_herdwright_releases_the_hold               |
| A computer that cannot be held is told once                          | ClaudeWatcher.test_a_computer_that_cannot_be_held_is_told_once        |
| An answer claimed by a killed watcher and never typed is sent once   | KilledWatcher.test_an_answer_claimed_but_never_typed_is_sent_once     |
| One left unsent in the input box is submitted once                   | KilledWatcher.test_an_answer_left_in_the_box_is_submitted_once        |
| Other text in the box is neither submitted nor typed over            | KilledWatcher.test_an_answer_is_not_typed_over_other_unsent_text      |
| A paste that cannot be read is left for the coordinator              | KilledWatcher.test_a_paste_the_watcher_cannot_read_is_left_for_the_coordinator |
| One already submitted is not typed again, and the coordinator is told| KilledWatcher.test_a_submitted_answer_is_not_typed_again              |
| A build closed before a kill still gets its review and QA            | KilledWatcher.test_review_and_qa_start_after_a_kill_that_followed_the_|
|                                                                      | close                                                                 |
| Only the one that had not started is started                         | KilledWatcher.test_only_the_missing_qa_is_started                     |
| A spawn that outlived its watcher is not started twice               | KilledWatcher.test_a_review_still_starting_is_not_started_twice       |
| A gone session closed before a kill is told once                     | KilledWatcher.test_a_gone_session_closed_before_a_kill_wakes_once     |
| Two spawns at once take different session numbers, and git takes turns | KilledWatcher.test_two_spawns_at_once_take_different_session_numbers |
| Two spawns of one task are judged one after the other                | KilledWatcher.test_two_spawns_of_one_task_at_once_do_not_share_its_worktree |
"""

import contextlib
import json
import os
import shutil
import signal
import subprocess
import time
import unittest

from _e2e import HANG_SECONDS, HW, REPO, RUN_HW, LoopCase, ask, done, store
from test_e2e_loop import FINISH, PLANNED, WAIT

BRANCH = "task/demo"
# git locks the repo's config while it makes a worktree and branch: a second writer at the same moment fails (S2216)
GIT_ONE_AT_A_TIME = """#!/bin/sh
case "$3 $4" in
"worktree add"|"branch --unset-upstream"|"config extensions.worktreeConfig")
  mkdir '{mark}' 2>/dev/null || {{ echo "error: could not lock config file .git/config: File exists" >&2; exit 255; }}
  if [ "$3" = worktree ]; then sleep 1; fi
  '{git}' "$@"; code=$?; rmdir '{mark}'; exit $code ;;
esac
exec '{git}' "$@"
"""
BUSY = [[{"pause": True}]]  # a worker whose turn does not end: its session stays `running`
ASKS = [[{"pause": True}, *ask("Red or blue?")]]  # it asks when the test lets it go on
HEADING = "Watcher events for Herdwright. Handle each one, then retire it with `bin/hw ack E<id>`:"
RULE = "─" * 40
EMPTY_BOX = [RULE, "\x1b[38;2;168;168;168m❯\xa0\x1b[0m", RULE]
SUGGESTION = [RULE, "❯\xa0\x1b[2mTry \"fix the tests\"\x1b[0m", RULE]
HELD_BOXES = {
    "typed text": [RULE, "❯\xa0ship it", RULE],
    "two lines": [RULE, "❯\xa0", "  and then", RULE],
    "bash mode": [RULE, "!\xa0ls", RULE],
    "no box": ["  Select model", "  ❯ 1. Default"],
}


class ClaudeWatcher(LoopCase):
    """A Claude Code coordinator that holds the lock, idle in its pane with an empty input box."""

    def setUp(self):
        super().setUp()
        self.w.daemon = True  # these tests are about the watcher the hooks and `start` leave running
        self.pane = self.w.me["HERDR_PANE_ID"]
        store.agent_event(self.pane, "start", env=self.w.env({}), root=self.w.herdr)  # its CLI is up, with its screen
        self.w.rest()
        self.addCleanup(self.leave_nothing)

    def leave_nothing(self):
        self.w.stop_watcher()
        self.w.wait_for("every watcher process to end", lambda: not self.w.processes(" watch "))

    # ------------------------------------------------------------ Claude Code's hooks

    def hook(self, mode, payload=None, coordinator=None):
        r = subprocess.run(
            [*RUN_HW, "hook", mode],
            env=self.w.env(coordinator),
            cwd=self.w.root,
            input=json.dumps(payload or {}),
            capture_output=True,
            text=True,
            timeout=HANG_SECONDS,
        )
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return r

    def turn_end_hook(self, coordinator=None):
        """The Stop hook that stays in the background (`asyncRewake`): exit 2 wakes the coordinator with its stderr."""
        p = subprocess.Popen(
            [*RUN_HW, "hook", "arm"],
            env=self.w.env(coordinator),
            cwd=self.w.root,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            start_new_session=True,
        )

        def end():
            with contextlib.suppress(ProcessLookupError):
                os.killpg(p.pid, signal.SIGKILL)
            p.communicate()

        self.addCleanup(end)
        return p

    def woken_by(self, waiter):
        said = self.w.output(waiter)
        self.assertEqual(waiter.returncode, 2, said)
        return said

    # ------------------------------------------------------------ what the pane shows and got

    def status(self, status):
        with store.locked(self.w.herdr) as state:
            store.set_status(state["panes"][self.pane]["agent"], status)

    def box(self, lines):
        with store.locked(self.w.herdr) as state:
            state["panes"][self.pane]["agent"]["box"] = lines

    def typed(self):
        return [c[3] for c in self.w.herdr_calls("agent", "prompt") if c[2] == self.pane]

    def wait_typed(self):
        self.w.wait_for("the wake to be typed", self.typed)
        return self.typed()

    def queued(self):
        self.w.wait_for("an event to be queued", self.w.wakes)

    # ------------------------------------------------------------ the processes

    def keeper_pid(self):
        try:
            pid = json.loads((self.w.profile / ".cache" / "keeper.lock").read_text())["pid"]
            os.kill(pid, 0)
        except (OSError, ValueError, KeyError):
            return None
        return pid

    def running_watcher(self, not_pid=None):
        """Wait for a watcher other than `not_pid`, with its keeper."""
        self.w.wait_for("a watcher to run", lambda: self.w.watcher_pid() not in (None, not_pid) and self.keeper_pid())
        return self.w.watcher_pid()

    def one_of_each(self):
        self.assertEqual(len(self.w.processes("watch --daemon")), 1)
        self.assertEqual(len(self.w.processes("watch --keep")), 1)

    # ------------------------------------------------------------ the hold

    def log(self):
        path = self.w.herdr / "awake.log"
        return path.read_text().splitlines() if path.exists() else []

    def starts(self):
        return [line for line in self.log() if line.startswith("start ")]

    def ended(self):
        return self.log().count("ended")

    def held(self):
        self.w.wait_for("the computer to be held", self.starts)

    def released(self):
        self.w.wait_for("the hold to end", lambda: self.ended() == len(self.starts()) and not self.w.processes("caffeinate"))

    # ------------------------------------------------------------ waking

    def test_a_waiting_hook_wakes_and_types_nothing(self):
        s = self.w.started(BRANCH, turns=ASKS)
        waiter = self.turn_end_hook()
        self.w.advance(s["agent"])
        self.assertIn("Q1: Red or blue?", self.woken_by(waiter))
        self.assertEqual(self.typed(), [])

    def test_a_waiting_hook_wakes_a_coordinator_without_a_pane(self):
        outside = {k: v for k, v in self.w.me.items() if k != "HERDR_PANE_ID"}
        s = self.w.started(BRANCH, turns=ASKS)
        waiter = self.turn_end_hook(coordinator=outside)
        self.w.advance(s["agent"])
        self.assertIn("Q1: Red or blue?", self.woken_by(waiter))
        self.assertEqual(self.typed(), [])

    def test_with_no_hook_waiting_the_wake_is_typed_into_the_pane(self):
        self.w.start()
        self.w.started(BRANCH, turns=[ask("Red or blue?")])
        (said,) = self.wait_typed()
        self.assertEqual(said.splitlines()[0], HEADING)
        self.assertIn("[E1] ", said)
        self.assertIn("Q1: Red or blue?", said)
        self.w.watch_state_changes(10)
        self.assertEqual(len(self.typed()), 1)

    def test_unsent_text_or_a_dialog_is_never_typed_over(self):
        first, *others = HELD_BOXES.values()
        self.box(first)
        self.w.start()
        self.w.started(BRANCH, turns=[ask("Red or blue?")])
        self.queued()
        for held in (first, *others):
            self.box(held)
            self.w.watch_state_changes(10)
            self.assertEqual(self.typed(), [], held)
        self.status("blocked")  # a permission dialog, seen by herdr while the box still reads empty
        self.box(EMPTY_BOX)
        self.w.watch_state_changes(10)
        self.assertEqual(self.typed(), [])
        self.box(SUGGESTION)  # dim suggestion text is an empty box
        self.status("idle")
        self.wait_typed()
        self.w.watch_state_changes(10)
        self.assertEqual(len(self.typed()), 1)

    def test_nothing_is_typed_into_a_working_coordinator(self):
        self.status("working")
        self.w.start()
        self.w.started(BRANCH, turns=[ask("Red or blue?")])
        self.queued()
        self.w.watch_state_changes(10)
        self.assertEqual(self.typed(), [])
        self.w.rest()
        self.assertIn("Q1: Red or blue?", self.wait_typed()[0])

    def test_an_idle_herdwright_is_left_alone(self):
        self.w.start()
        self.w.sql("INSERT INTO wake_events(ts, text) VALUES ('2026-12-22 13:00', 'old news')")
        time.sleep(3)  # well past the pane's idle wait
        self.assertEqual((self.typed(), self.w.herdr_calls("notification")), ([], []))

    def test_a_wake_to_a_turn_that_died_is_typed_again_once(self):
        s = self.w.started(BRANCH, turns=ASKS)
        waiter = self.turn_end_hook()
        self.w.advance(s["agent"])
        self.woken_by(waiter)  # the turn it wakes then dies: no turn-end hook runs
        self.status("working")  # or, for all the watcher can tell, is still at it
        self.w.age_wakes()
        self.w.watch_state_changes(10)
        self.assertEqual(self.typed(), [])
        self.w.rest()
        self.assertIn("Q1: Red or blue?", self.wait_typed()[0])
        self.w.age_wakes()
        self.w.watch_state_changes(10)
        self.assertEqual(len(self.typed()), 1)
        self.hook("turn-start")
        self.turn_end_hook()  # the turn the typing started ends: it had the event, which is retired
        self.w.wait_for("the event to be retired", lambda: self.w.wakes()[0]["acked"])

    def test_an_expired_login_waits_on_the_user_without_a_notification(self):
        """Every worker and the coordinator are on one login: no turn of a model can tell the user, the list does."""
        expired = [[{"say": "Login reached its time limit · Please run /login"}]]
        self.status("working")
        self.w.start()
        listed = lambda: [line for line in self.w.hw("status").stdout.splitlines() if "login expired" in line]  # noqa: E731
        self.w.started(f"{BRANCH}-0", turns=expired)
        self.w.wait_for("the login to be listed", listed)
        self.w.started(f"{BRANCH}-1", turns=expired)
        self.w.watch_state_changes(10)
        self.assertEqual(len(listed()), 1)
        self.assertIn("waiting on you", listed()[0])
        self.assertEqual([c for c in self.w.herdr_calls("notification", "show") if "login" in c[2]], [])

    # ------------------------------------------------------------ staying up

    def test_session_start_and_a_turn_end_leave_a_detached_watcher(self):
        for source in ("startup", "compact", "resume"):
            with self.subTest(source):
                self.hook("session-start", {"source": source, "session_id": self.w.me["CLAUDE_CODE_SESSION_ID"]})
                self.running_watcher()  # the hook's process is gone by now
                self.one_of_each()
                self.w.stop_watcher()
        self.assertEqual(self.turn_end_hook().wait(timeout=HANG_SECONDS), 0)  # no work tracked: the hook itself leaves
        self.running_watcher()
        self.one_of_each()

    def test_a_killed_watcher_comes_back_by_itself(self):
        self.w.start()
        pid = self.running_watcher()
        for sig in (signal.SIGKILL, signal.SIGTERM):
            with self.subTest(sig=sig.name):
                os.kill(pid, sig)
                pid = self.running_watcher(not_pid=pid)
                self.one_of_each()

    def test_any_hook_of_the_holder_restarts_what_is_missing(self):
        other = self.w.coordinator("hw-b")
        payload = {"tool_name": "Read", "tool_input": {}, "cwd": str(self.w.root), "session_id": self.w.me["CLAUDE_CODE_SESSION_ID"]}

        def pretool():
            subprocess.run([HW.removesuffix("hw") + "hw-pretool"], env=self.w.env(), input=json.dumps(payload), text=True, check=True, capture_output=True)

        self.hook("turn-start", coordinator=other)
        time.sleep(1)
        self.assertEqual((self.w.watcher_pid(), self.keeper_pid()), (None, None))
        for name, run in (("turn-start", lambda: self.hook("turn-start")), ("stop-guard", lambda: self.hook("stop-guard")), ("tool call", pretool)):
            with self.subTest(name):
                run()
                self.running_watcher()
                self.one_of_each()
                self.w.stop_watcher()
        self.w.start()
        self.running_watcher()

    def test_a_new_holder_replaces_the_earlier_holders_watcher(self):
        self.w.start()
        pid, keeper = self.running_watcher(), self.keeper_pid()
        other = self.w.coordinator("hw-b")
        out = self.w.hw("start", "--take-over", coordinator=other).stdout
        self.w.wait_for("the new holder's watcher", lambda: self.w.watcher_pid() not in (None, pid) and self.keeper_pid() not in (None, keeper))
        self.one_of_each()
        self.assertNotIn(f"watcher: alive, pid {pid}", out)
        lock = json.loads((self.w.profile / ".cache" / "hw.lock").read_text())
        self.assertEqual(json.loads((self.w.profile / ".cache" / "keeper.lock").read_text())["holder"], lock["agent_session"])

    def test_a_new_session_in_the_same_pane_gets_a_watcher_of_its_own(self):
        self.w.start()
        pid, keeper = self.running_watcher(), self.keeper_pid()
        with store.locked(self.w.herdr) as state:  # `/clear`, or an exit and a new start: the pane stays
            state["panes"][self.pane]["agent"]["session"] = "the-next-session"
        out = self.w.hw("start", coordinator=self.w.me | {"CLAUDE_CODE_SESSION_ID": "the-next-session"}).stdout
        self.w.wait_for("the new session's watcher", lambda: self.w.watcher_pid() not in (None, pid) and self.keeper_pid() not in (None, keeper))
        self.one_of_each()
        self.assertIn(f"started now, pid {self.w.watcher_pid()}", out)

    def test_a_session_that_never_took_the_lock_is_not_handed_it(self):
        """The coordinator exited, or its pane shows another session: what outlives it leaves the lock alone."""
        self.w.start()
        self.running_watcher()
        lock = (self.w.profile / ".cache" / "hw.lock").read_text()
        with store.locked(self.w.herdr) as state:
            state["panes"][self.pane]["agent"]["session"] = "someone-else"
        self.w.wait_for("the watcher and its keeper to end", lambda: not self.w.processes(" watch "))
        self.assertEqual((self.w.profile / ".cache" / "hw.lock").read_text(), lock)
        log = (self.w.profile / ".cache" / "watch.log").read_text()
        self.assertNotIn("LOCK LOST", log)  # nobody took over
        other = self.w.coordinator("hw-b")
        self.assertIn("cleared stale lock", self.w.hw("start", coordinator=other).stdout)

    def test_a_compaction_keeps_the_lock_and_the_watcher(self):
        self.w.start()
        pid = self.running_watcher()
        lock = (self.w.profile / ".cache" / "hw.lock").read_text()
        self.hook("session-start", {"source": "compact", "session_id": self.w.me["CLAUDE_CODE_SESSION_ID"]})
        self.w.watch_state_changes(10)
        self.assertEqual((self.w.watcher_pid(), (self.w.profile / ".cache" / "hw.lock").read_text()), (pid, lock))
        self.one_of_each()

    def test_a_changed_program_restarts_the_watcher(self):
        program = self.w.root / "program"
        program.mkdir()
        (program / "watch.py").write_text("first\n")
        self.w.program_dir = program
        self.w.start()
        pid = self.running_watcher()
        os.utime(program / "watch.py", (time.time() + 60, time.time() + 60))
        self.running_watcher(not_pid=pid)
        self.one_of_each()

    # ------------------------------------------------------------ keeping the computer awake

    def test_the_hold_survives_a_wake_of_the_coordinator(self):
        s = self.w.started(BRANCH, turns=ASKS)
        waiter = self.turn_end_hook()
        self.held()
        self.w.advance(s["agent"])  # the only worker asks: none runs any more
        self.woken_by(waiter)
        self.assertEqual(self.ended(), 0)  # on the way to the coordinator's turn
        self.status("working")
        self.hook("turn-start")
        time.sleep(1)
        self.assertEqual((self.ended(), len(self.starts())), (0, 1))
        self.w.ack_all()
        self.w.rest()
        self.released()

    def test_a_watcher_restart_leaves_no_gap_in_the_hold(self):
        self.w.started(BRANCH, turns=BUSY)
        self.turn_end_hook()
        self.held()
        self.w.wait_for("the watcher", self.w.watcher_pid)
        pid = self.w.watcher_pid()
        os.kill(pid, signal.SIGKILL)
        time.sleep(1)
        self.assertEqual(self.ended(), 0)
        self.running_watcher(not_pid=pid)
        self.assertEqual((self.ended(), len(self.starts())), (0, 1))

    def test_a_coordinator_turn_with_no_worker_holds_it(self):
        self.status("working")
        self.hook("turn-start")
        self.held()

    def test_an_idle_herdwright_releases_the_hold(self):
        self.status("working")
        self.hook("turn-start")
        self.held()
        self.w.rest()
        self.released()
        self.w.watch_state_changes(10)
        self.assertEqual(len(self.starts()), 1)
        self.assertIsNotNone(self.w.watcher_pid())

    def test_a_computer_that_cannot_be_held_is_told_once(self):
        self.w.without("caffeinate")
        self.status("working")
        self.w.start()
        told = lambda: [e for e in self.w.wakes() if "cannot be held awake" in e["text"]]  # noqa: E731
        self.w.wait_for("the user to be told", told)
        self.w.watch_state_changes(10)
        self.assertEqual(len(told()), 1)


ANSWERED = "Answer from the user to your question Q1 (Red or blue?): Blue.\nContinue."


class KilledWatcher(LoopCase):
    """A watcher killed for real (SIGKILL, at a call: fakes/run_hw.py) while it did something, and the next one."""

    def watcher(self, kill_at=None):
        env = self.w.env() | ({"FAKE_KILL": kill_at} if kill_at else {})
        p = subprocess.Popen(
            [*RUN_HW, "watch", "0.05"], env=env, cwd=self.w.root, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, start_new_session=True
        )
        self.addCleanup(lambda: p.poll() is None and self.w.stop(p))
        return p

    def killed_at(self, point):
        p = self.watcher(point)
        out = self.w.output(p)
        self.assertEqual(p.returncode, -signal.SIGKILL, out)

    def wakes_with(self, words):
        return [e["text"] for e in self.w.wakes() if words in e["text"]]

    # ------------------------------------------------------------ an answer

    def answered(self, *later, **script):
        """A worker that asked Q1 and ended its turn, and the user's answer, recorded and not yet sent."""
        s = self.w.started(BRANCH, turns=[ask("Red or blue?"), *later], **script)
        self.w.watch_once()
        self.w.ack_all()
        self.w.hw("q", "answer", "Q1", "Blue.")
        return s

    def sent(self, s):
        return self.w.agent(s["agent"])["prompts"][1:]

    def test_an_answer_claimed_but_never_typed_is_sent_once(self):
        s = self.answered()
        self.killed_at("before:prompt_worker")
        self.assertEqual(self.sent(s), [])
        self.w.watch_ticks(3)
        self.w.watch_ticks(3)
        self.assertEqual(self.sent(s), [ANSWERED])

    def test_an_answer_left_in_the_box_is_submitted_once(self):
        s = self.answered(swallow=[2])
        self.killed_at("after:hwrunner.prompt")
        self.assertEqual(self.w.agent(s["agent"])["unsent"], ANSWERED)
        self.w.watch_ticks(3)
        self.w.watch_ticks(3)
        self.assertEqual((self.sent(s), self.w.agent(s["agent"])["unsent"]), ([ANSWERED], None))

    def test_a_submitted_answer_is_not_typed_again(self):
        s = self.answered()
        self.killed_at("after:prompt_worker")
        self.assertEqual(self.sent(s), [ANSWERED])
        self.w.watch_ticks(3)
        self.w.watch_ticks(3)
        self.assertEqual(self.sent(s), [ANSWERED])
        (line,) = self.wakes_with("answers to Q1")
        self.assertIn("check they arrived", line)

    def killed_before_typing(self, *box):
        """A watcher killed after it claimed the answer and before it typed it; then the worker's box holds `box`."""
        s = self.answered()
        self.killed_at("before:prompt_worker")
        with store.locked(self.w.herdr) as state:
            state["panes"][s["pane"]]["agent"]["box"] = [RULE, *box, RULE]
        self.w.watch_ticks(3)
        self.w.watch_ticks(3)
        agent = self.w.agent(s["agent"])
        self.assertEqual((self.sent(s), agent["keys"]), ([], []))
        (line,) = self.wakes_with("answers to Q1")
        (question,) = self.w.rows("SELECT delivered_at FROM questions")
        return line, question["delivered_at"]

    def test_an_answer_is_not_typed_over_other_unsent_text(self):
        line, delivered = self.killed_before_typing("❯\xa0half a message")
        self.assertIn("holds other text", line)
        self.assertIsNone(delivered)  # still to be read

    def test_a_paste_the_watcher_cannot_read_is_left_for_the_coordinator(self):
        line, delivered = self.killed_before_typing("❯\xa0[Pasted text #1 +1 lines]")
        self.assertIn("press Enter only if they are there, otherwise send them yourself", line)
        self.assertIsNotNone(delivered)  # it may be in the box: not handed out a second time

    # ------------------------------------------------------------ review and QA

    def finished_build(self):
        tid = self.w.task()
        self.w.brief(tid, BRANCH)
        work = [{"write": "greeting.txt", "text": "hello\n"}, {"git": ["add", "-A"]}, {"git": ["commit", "-q", "-m", "Add the greeting"]}]
        build = [*PLANNED, *work, FINISH, *done("Added the greeting", qa="ran it")]
        self.w.script(**{f"build_t{tid}": {"turns": [build]}}, default={"turns": [[WAIT]]})
        self.w.spawn(tid, BRANCH)

    def checks(self):
        return [r["hat"] for r in self.w.rows("SELECT hat FROM sessions WHERE hat IN ('review','qa') ORDER BY hat")]

    def one_of_each_check(self):
        self.w.watch_ticks(3)
        self.w.watch_ticks(3)
        self.assertEqual(self.checks(), ["qa", "review"])

    def test_review_and_qa_start_after_a_kill_that_followed_the_close(self):
        self.finished_build()
        self.killed_at("after:hw_cli:close")
        self.assertEqual(self.checks(), [])
        self.one_of_each_check()

    def test_only_the_missing_qa_is_started(self):
        self.finished_build()
        self.killed_at("after:hw_cli:spawn")
        self.assertEqual(self.checks(), ["review"])
        self.one_of_each_check()

    def test_a_review_still_starting_is_not_started_twice(self):
        self.finished_build()
        (self.w.herdr / "herdr-holds-once").write_text("workspace create")
        holding = self.w.herdr / "herdr-holding"
        self.addCleanup(holding.unlink, missing_ok=True)
        first = self.watcher()
        self.w.wait_for("the review to be starting", holding.exists)
        first.kill()  # the watcher alone: its `spawn` runs on
        first.wait(HANG_SECONDS)
        first.stdout.close()
        second = self.watcher()
        self.w.watch_state_changes(5, running=second)  # it goes on looking: QA waits for the task's lock, not the watcher
        self.assertEqual(self.checks(), [])
        holding.unlink()
        self.w.wait_for("both checks", lambda: self.checks() == ["qa", "review"])
        self.w.watch_state_changes(5, running=second)
        self.w.stop(second)
        self.assertEqual(self.checks(), ["qa", "review"])

    # ------------------------------------------------------------ a gone session

    def test_a_gone_session_closed_before_a_kill_wakes_once(self):
        s = self.w.started(BRANCH, turns=[[WAIT]])
        self.w.kill_pane(s["agent"])
        self.killed_at("after:hw_cli:close")
        self.assertEqual(self.w.session(s["session"])["status"], "closed")
        self.w.watch_ticks(3)
        self.w.watch_ticks(3)
        (line,) = self.wakes_with("GONE")
        self.assertIn("closed the session, worktree kept at", line)

    # ------------------------------------------------------------ two spawns

    def at_once(self, *spawns):
        """`hw spawn` of each (task, branch, hat) at once, slow enough that they overlap; each one's exit and output."""
        projects = self.w.profile / "config" / "projects.json"
        config = json.loads(projects.read_text())
        config["repos"][REPO]["setup"] = "sleep 3"  # each has made its checks before any records a session
        projects.write_text(json.dumps(config))
        tools = self.w.root / "git-one-at-a-time"
        tools.mkdir()
        (tools / "git").write_text(GIT_ONE_AT_A_TIME.format(git=shutil.which("git"), mark=tools / "writing"))
        (tools / "git").chmod(0o755)
        env = self.w.env()
        env["PATH"] = f"{tools}{os.pathsep}{env['PATH']}"
        briefs = [self.w.brief(tid, branch) for tid, branch, _ in spawns]  # all written before a spawn can read the first
        running = []
        for (tid, branch, hat), brief in zip(spawns, briefs):
            args = ["spawn", f"T{tid}", f"repo={REPO}", "base=main", f"branch={branch}", f"brief={brief}", f"hat={hat}"]
            running.append(subprocess.Popen([*RUN_HW, *args], env=env, cwd=self.w.root, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True))
        said = [self.w.output(p) for p in running]
        return [p.returncode for p in running], said

    def test_two_spawns_at_once_take_different_session_numbers(self):
        codes, said = self.at_once((self.w.task(), "task/one", "build"), (self.w.task(), "task/two", "build"))
        self.assertEqual(codes, [0, 0], said)
        self.assertEqual(len({r["id"] for r in self.w.rows("SELECT id FROM sessions")}), 2)

    def test_two_spawns_of_one_task_at_once_do_not_share_its_worktree(self):
        """The second waits for the first one's session, then is judged against it (S2215)."""
        tid = self.w.task()
        codes, said = self.at_once((tid, BRANCH, "build"), (tid, BRANCH, "plan"))
        self.assertEqual(sorted(codes), [0, 1], said)
        self.assertIn("one writer per worktree", said[codes.index(1)])


if __name__ == "__main__":
    unittest.main()
