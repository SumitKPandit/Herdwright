"""Wake and hold on OpenCode, end to end: the real `bin/hw` with its long-lived watcher (`watch --daemon`, started by
`start` and `spawn`) against the fake herdr and the fake OpenCode server and TUI (tests/fakes/). On Claude Code a turn-end
hook wakes the coordinator instead (tests/test_e2e_watcher.py).

| Claim                                                                  | Test                                                              |
|------------------------------------------------------------------------|-------------------------------------------------------------------|
| An idle coordinator is woken through its server; the receipt is kept   | Wake.test_an_idle_coordinator_is_woken_through_its_server_and_the |
|                                                                        | _receipt_is_kept                                                  |
| When the server refuses, the prompt is typed into its pane instead     | Wake.test_when_the_server_refuses_the_wake_is_typed_into_the_pane |
| An event left un-acked is shown again, three times at most             | Wake.test_an_event_left_unacked_wakes_again_three_times_at_most   |
| An event acked in the turn its wake started is not shown again         | Wake.test_an_event_acked_in_the_turn_its_wake_started_is_not_shown|
|                                                                        | _again                                                            |
| A wake typed into the pane is shown again after five minutes           | Wake.test_a_wake_typed_into_the_pane_is_shown_again_after_five_   |
|                                                                        | minutes                                                           |
| One watcher per profile                                                | Wake.test_one_watcher_per_profile                                 |
| The watcher stops when its coordinator loses the lock, and says so     | Wake.test_the_watcher_stops_when_its_coordinator_loses_the_lock   |
| The watcher ends with the coordinator's server and types nothing       | Wake.test_the_watcher_ends_with_the_coordinators_server           |
| It runs only for an OpenCode coordinator                               | Wake.test_it_runs_only_for_an_opencode_coordinator                |
| A turn that ends with work tracked leaves the watcher running          | Hold.test_a_turn_that_ends_with_work_tracked_leaves_the_watcher_  |
|                                                                        | running                                                           |
| A watcher that died is started again by `start` and by `spawn`         | Hold.test_a_watcher_that_died_is_started_again_by_start_and_spawn |
| The guard of a tool call starts nothing that keeps `start` from it     | Hold.test_the_guard_of_a_tool_call_leaves_no_keeper_that_blocks_  |
|                                                                        | start                                                             |
"""

import contextlib
import io
import json
import re
import shlex
import signal
import subprocess
import sys
import unittest

import _load
from _e2e import HW, LoopCase, ask, done, store

BRANCH = "task/demo"
FINISH = {"run": ["{bin}/hw-employee", "finish"]}
CLEAN = {"run": ["{bin}/hw-employee", "finish", "--verdict", "clean"]}
PLANNED = [{"plan": ["Do the work"], "test_first": True}, {"tick": "all"}]  # a plan of its own, every step ticked
WORK = [{"write": "greeting.txt", "text": "hello\n"}, {"git": ["add", "-A"]}, {"git": ["commit", "-q", "-m", "Add the greeting"]}]
HEADING = "Watcher events for Herdwright. Handle each one, then retire it with `bin/hw ack E<id>`:"


class DaemonCase(LoopCase):
    """An OpenCode coordinator whose `start` has run: it holds the lock, its long-lived watcher runs, and it is idle."""

    RUNTIME = "opencode"

    def setUp(self):
        super().setUp()
        self.w.daemon = True  # these tests are about the watcher `start` leaves running
        self.started = self.w.start().stdout
        self.w.rest()

    def prompts(self, name="hw"):
        """What the coordinator was prompted with, by its server or through herdr."""
        return self.w.agent(name)["prompts"]

    def woken(self, count=1):
        """Wait until the watcher has kept `count` receipts in the wake queue; returns the queue's events."""
        self.w.wait_for(f"{count} wake receipt(s)", lambda: sum("wake" in e for e in self.w.wakes()) >= count and len(self.prompts()) >= count)
        return self.w.wakes()

    def log(self):
        return (self.w.profile / ".cache" / "watch.log").read_text()


class Wake(DaemonCase):
    def test_a_question_notifies_once_across_a_watcher_restart(self):
        self.w.started(BRANCH, turns=[ask("Red or blue?")])
        self.woken()
        self.assertEqual(self.w.herdr_calls("notification"), [])
        self.w.age_questions()
        self.w.wait_for("the notification", lambda: self.w.herdr_calls("notification"))
        self.w.stop_watcher()
        self.w.watch_ticks(2)
        (call,) = self.w.herdr_calls("notification")
        self.assertEqual(call[:2], ["notification", "show"])
        self.assertIn("Red or blue?", call)

    def test_an_idle_coordinator_is_woken_through_its_server_and_the_receipt_is_kept(self):
        self.assertRegex(self.started, r"(?m)^watcher: was NOT RUNNING; started now, pid \d+$")
        self.assertEqual(self.prompts(), [])
        self.w.started(BRANCH, turns=[ask("Red or blue?")])
        (event,) = self.woken()
        (prompt,) = self.prompts()  # one new turn of the coordinator, started from outside it
        self.assertEqual(prompt.splitlines()[:2], [HEADING, "[E1] S1 T1 build-t1 · report: HW:QUESTION"])
        self.assertIn("Q1: Red or blue?", prompt)
        self.assertEqual(event["wake"]["via"], "api")
        admitted = [m["id"] for m in self.w.server_messages("hw") if m["type"] == "user"]
        self.assertEqual([event["wake"]["message"]], admitted)  # the receipt is the id the server gave the admitted prompt
        self.assertEqual(self.w.herdr_calls("agent", "prompt"), [])  # nothing was typed into its screen
        self.assertIn(f'woke the coordinator: {{"via": "api", "message": "{admitted[0]}"', self.log())
        self.assertIn("[E1] ", self.w.hw("start").stdout)  # still listed at a session start until it is acknowledged
        self.w.ack_all()
        self.w.hw("relay", "Q1", "Blue.")  # the worker ends another turn with nothing new: no second wake (`prompt` refuses while Q1 is open)
        self.w.watch_state_changes(3)
        self.assertEqual((len(self.prompts()), len(self.w.wakes())), (1, 1))

    def test_when_the_server_refuses_the_wake_is_typed_into_the_pane(self):
        (self.w.herdr / "opencode-down").write_text(self.w.me["HERDR_PANE_ID"])  # the coordinator's server takes no prompt
        self.w.started(BRANCH, turns=[ask("Red or blue?")])
        (event,) = self.woken()
        self.assertEqual(event["wake"]["via"], "herdr")
        self.assertIn("HTTPError: HTTP Error 500", event["wake"]["api_error"])
        (typed,) = self.w.herdr_calls("agent", "prompt")
        self.assertEqual(typed[2], self.w.me["HERDR_PANE_ID"])
        self.assertEqual(self.prompts(), [typed[3]])
        self.assertIn("Q1: Red or blue?", typed[3])
        self.assertEqual([m for m in self.w.server_messages("hw") if m["type"] == "user"], [])

    def test_a_server_that_breaks_off_its_answer_does_not_end_the_watcher(self):
        pid = self.w.watcher_pid()
        (self.w.herdr / "opencode-cut").write_text(self.w.me["HERDR_PANE_ID"])
        self.w.started(BRANCH, turns=[ask("Red or blue?")])
        (event,) = self.woken()
        self.assertEqual(event["wake"]["via"], "herdr")
        self.assertIn("IncompleteRead", event["wake"]["api_error"])
        self.w.watch_state_changes(2)
        self.assertEqual(self.w.watcher_pid(), pid)

    def test_a_watcher_killed_during_the_wake_does_not_have_its_events_raised_again(self):
        """What a look has seen is saved before the coordinator is woken: the wake is a call that can take long, and a
        watcher that dies in it must not leave its successor to read the same report as new."""
        held = self.w.herdr / "opencode-held"
        held.write_text(self.w.me["HERDR_PANE_ID"])
        self.w.started(BRANCH, turns=[ask("Red or blue?")])
        self.w.wait_for("the wake to reach the server", held.with_name("opencode-held.reached").exists)
        self.w.stop_watcher(signal.SIGKILL)
        held.unlink()
        self.assertIn("[E1] ", self.w.hw("start").stdout)  # the next watcher starts, and the event is still listed
        self.w.watch_state_changes(3)
        self.assertEqual([e["id"] for e in self.w.wakes()], [1])
        self.assertEqual(self.w.rows("SELECT COUNT(*) AS n FROM questions"), [{"n": 1}])

    def test_an_event_left_unacked_wakes_again_three_times_at_most(self):
        self.w.started(BRANCH, turns=[ask("Red or blue?")])
        self.woken()
        self.w.age_wakes()  # however long the turn that took the wake in runs
        self.w.watch_state_changes(2)
        self.assertEqual(len(self.prompts()), 1)  # not again while that turn runs
        for shown in (2, 3):
            self.w.rest()  # the turn ends without an ack
            self.w.wait_for(f"wake {shown}", lambda: len(self.prompts()) == shown)
            self.assertIn("[E1] (again, un-acked since ", self.prompts()[-1])
        self.w.rest()
        self.w.watch_state_changes(2)
        self.assertEqual(len(self.prompts()), 3)  # a forgotten ack cannot wake the coordinator for ever
        self.assertIn("[E1] ", self.w.hw("start").stdout)  # `start` still lists it

    def test_an_event_acked_in_the_turn_its_wake_started_is_not_shown_again(self):
        """The turn ends after the ack, however long it ran; the event is not shown again."""
        self.w.started(BRANCH, turns=[ask("Red or blue?")])
        self.woken()
        self.w.age_wakes()
        self.w.ack_all()
        self.w.rest()
        self.w.watch_state_changes(3)
        self.assertEqual(len(self.prompts()), 1)

    def test_a_wake_typed_into_the_pane_is_shown_again_after_five_minutes(self):
        """It has no message in the session to follow, so the watcher keeps time for it."""
        (self.w.herdr / "opencode-down").write_text(self.w.me["HERDR_PANE_ID"])
        self.w.started(BRANCH, turns=[ask("Red or blue?")])
        self.woken()
        self.w.rest()
        self.w.watch_state_changes(2)
        self.assertEqual(len(self.prompts()), 1)
        self.w.age_wakes()  # five minutes pass without an ack
        self.w.wait_for("wake 2", lambda: len(self.prompts()) == 2)
        self.assertIn("[E1] (again, un-acked since ", self.prompts()[-1])

    def test_one_watcher_per_profile(self):
        pid = self.w.watcher_pid()
        self.assertIn(f"watcher: alive, pid {pid}", self.w.hw("start").stdout)
        for form in ("--daemon", "--once"):
            r = self.w.hw("watch", form, check=False)
            self.assertEqual(r.returncode, 4, r.stdout + r.stderr)
            self.assertIn(f"WATCH_ALREADY_RUNNING pid {pid}", r.stdout)
        self.w.started(BRANCH)  # `spawn` starts none either
        self.assertEqual(self.w.watcher_pid(), pid)

    def test_the_watcher_stops_when_its_coordinator_loses_the_lock(self):
        other = self.w.coordinator("hw-b")
        self.w.script()
        self.w.hw("lock", "acquire", "--take-over", coordinator=other)
        self.w.wait_for("the watcher to stop", lambda: self.w.watcher_pid() is None)
        (told,) = self.prompts()  # the session that was Herdwright is told, in its own session
        self.assertIn("LOCK LOST: another session took over as Herdwright", told)
        self.assertEqual(self.prompts("hw-b"), [])
        self.assertEqual(self.w.herdr_calls("agent", "prompt"), [])

    def test_the_watcher_ends_with_the_coordinators_server(self):
        self.w.stop_server("hw")
        self.w.wait_for("the watcher to end", lambda: self.w.watcher_pid() is None)
        self.assertIn("COORDINATOR GONE", self.log())
        self.assertEqual(self.w.herdr_calls("agent", "prompt"), [])  # nothing is typed into a pane whose session is gone

    def test_it_runs_only_for_an_opencode_coordinator(self):
        self.w.stop_watcher()
        env = {k: v for k, v in self.w.me.items() if k != "HW_COORDINATOR"}  # a session `bin/hw coordinator` did not open
        r = self.w.hw("watch", "--daemon", coordinator=env, check=False)
        self.assertEqual(r.returncode, 1)
        self.assertIn("`watch --daemon` wakes an OpenCode coordinator through its server", r.stderr)
        self.assertIsNone(self.w.watcher_pid())


class WhoIsWoken(DaemonCase):
    """Which worker reports start a turn of the coordinator."""

    def prompted(self, pattern):
        """Wait until the coordinator was prompted with a line matching `pattern`; returns that prompt."""
        found = lambda: next((p for p in self.prompts() if re.search(pattern, p, re.M)), None)  # noqa: E731
        self.w.wait_for(f"a wake matching {pattern}", found)
        return found()

    def test_a_builds_question_still_wakes_and_is_on_the_board(self):
        s = self.w.started(BRANCH, turns=[ask("Red or blue?")])
        self.assertIn("Q1: Red or blue?", self.prompted(r"S1 T1 build-t1 · report: HW:QUESTION"))
        self.assertEqual(self.w.rows("SELECT session_id, status FROM questions"), [{"session_id": int(s["session"].lstrip("S")), "status": "open"}])
        self.assertEqual(self.w.session(s["session"])["status"], "waiting_user")
        waiting = lambda: (self.w.profile / "STATUS.md").read_text().split("## In progress")[0]  # noqa: E731
        self.w.hw("status")
        self.assertNotIn("Red or blue?", waiting())  # held two minutes: the coordinator may answer it itself
        self.w.age_questions()
        self.w.hw("status")
        self.assertIn("Red or blue?", waiting())  # waiting on the user

    def test_a_plan_review_qa_or_analyst_done_wakes_as_before(self):
        tid = self.w.task(size="normal")
        self.w.brief(tid, BRANCH)
        verdict = [[*PLANNED, CLEAN, *done("Checked the greeting: clean", qa="read and ran the change")]]
        self.w.script(
            **{
                f"plan_t{tid}": {
                    "turns": [[{"plan": ["Add the greeting"], "test_first": True}, FINISH, *done("Planned the greeting", qa="hw-plan check passes")]]
                },
                f"build_t{tid}": {"turns": [[{"tick": "all"}, *WORK, FINISH, *done("Added the greeting", qa="ran it")]]},
                f"review_t{tid}": {"turns": verdict},
                f"qa_t{tid}": {"turns": verdict},
                f"analyst_t{tid}": {"turns": [done("Read the logs", qa="none: a report")]},
            }
        )
        self.w.spawn(tid, BRANCH, hat="plan")
        self.prompted(rf"T{tid} plan-t{tid} · .*HW:DONE")
        self.w.hw("plan", "check", f"T{tid}", "ok")
        build = self.w.spawn(tid, BRANCH)
        self.w.wait_for("the build to be closed", lambda: self.w.session(build["session"])["status"] == "closed")
        for hat in ("review", "qa"):
            if not self.w.rows("SELECT id FROM sessions WHERE hat=?", hat):  # however it was started, its DONE wakes
                self.w.spawn(tid, BRANCH, hat=hat, brief=self.w.brief(tid, BRANCH, name=hat))
        for hat in ("review", "qa"):
            self.prompted(rf"T{tid} {hat}-t{tid} · .*HW:DONE")
        report, evidence = self.w.profile / "briefs" / f"T{tid}-demo-report.md", self.w.profile / ".cache" / "evidence" / f"T{tid}"
        brief = self.w.brief(tid, BRANCH)  # written again: a review's brief was scaffolded over it
        brief.write_text(brief.read_text() + f"\n## Report\n- Report: `{report}`\n- Evidence folder: `{evidence}`\n")
        self.w.spawn(tid, BRANCH, hat="analyst")
        self.prompted(rf"T{tid} analyst-t{tid} · .*HW:DONE")

    def test_a_finished_builds_done_wakes_nobody_once_review_and_qa_started(self):
        self.taken_care_of([])

    REPORTED = {
        "report": [
            "done",
            "Added the greeting",
            "--pr",
            "none",
            "--qa",
            "ran the page",
            "--follow-ups",
            "greet by name",
            "--learnings",
            "run make before the tests",
        ]
    }

    def test_a_done_read_before_its_turn_ended_keeps_its_learnings_and_follow_ups(self):
        """The watcher can read the report while the worker is still at work: it is closed after its turn (T394)."""
        self.taken_care_of([{"pause": True}], paused=True)

    def taken_care_of(self, after_the_report, paused=False):
        tid = self.w.task()
        self.w.brief(tid, BRANCH)
        report = [self.REPORTED, *after_the_report]
        waits = {"turns": [[{"pause": True}]]}
        self.w.script(**{f"build_t{tid}": {"turns": [[*PLANNED, *WORK, FINISH, *report]]}, f"review_t{tid}": waits, f"qa_t{tid}": waits})
        build = self.w.spawn(tid, BRANCH)
        running = lambda: self.w.rows("SELECT hat FROM sessions WHERE status='running' ORDER BY hat")  # noqa: E731
        if paused:
            self.w.wait_for("the build's DONE to be read", lambda: self.w.events("done"))
            self.w.watch_state_changes(3)
            self.assertEqual(self.w.session(build["session"])["status"], "finished")  # its turn has not ended: not closed
            self.w.advance(build["agent"])
        self.w.wait_for("review and QA to be running", lambda: running() == [{"hat": "qa"}, {"hat": "review"}])
        self.w.watch_state_changes(2)
        self.assertEqual((self.w.wakes(), self.prompts()), ([], []))  # no turn of the coordinator
        s = self.w.session(build["session"])
        self.assertEqual((s["status"], s["summary"]), ("closed", "Added the greeting"))
        self.assertEqual(self.w.events("done"), ["Added the greeting"])
        self.assertEqual(self.w.events("follow-ups"), ["S1: greet by name"])
        self.assertEqual(self.w.events("learnings"), ["S1: run make before the tests"])

    def test_an_event_queued_while_the_coordinator_is_busy_is_shown_after_it(self):
        """A compaction is a busy turn like any other: what the watcher raises meanwhile waits for its end."""
        with store.locked(self.w.herdr) as state:
            store.set_status(store.find_agent(state, "hw")[1]["agent"], "working")
        self.w.started(BRANCH, turns=[ask("Red or blue?")])
        self.w.wait_for("the event to be queued", lambda: len(self.w.wakes()) == 1)
        self.w.watch_state_changes(2)
        self.assertEqual(self.prompts(), [])
        self.w.rest()
        self.assertIn("Q1: Red or blue?", self.prompted(r"\[E1\] S1 T1 build-t1"))
        self.assertIn("[E1] ", self.w.hw("start").stdout)  # un-acked: still listed


class BeforeTheUpgrade(LoopCase):
    """A worker started before the upgrade was told to append to a status file and then print its HW: block (T537)."""

    def echoed(self, session, line):
        log = self.w.profile / ".cache" / "status" / f"{session}.log"
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text(line + "\n")
        return log

    def test_an_old_worker_is_told_the_command_once(self):
        """It says waiting only in an HW: block, and its `report done` has no follow-ups or learnings (T543)."""
        s = self.w.started(BRANCH, turns=[[{"block": "WAITING", "text": "the full test suite"}]])
        sid = int(str(s["session"]).lstrip("S"))
        self.w.age_sessions()
        self.w.watch_ticks(2)
        self.w.age_lapses()
        self.w.watch_ticks(2)
        (nudge,) = self.w.agent(s["agent"])["prompts"][1:]
        command = next(line for line in nudge.splitlines() if " report waiting " in line)
        _load.report(self.w.profile, *shlex.split(command.replace("<what you wait on>", "the full test suite"))[2:], sid=sid)
        self.w.watch_ticks(2)
        self.assertEqual(self.w.events("waiting"), ["S1 waiting: the full test suite"])
        self.assertEqual(len(self.w.agent(s["agent"])["prompts"]), 2)
        said = io.StringIO()
        with self.assertRaises(AssertionError), contextlib.redirect_stderr(said):
            _load.report(self.w.profile, "done", "Added it", "--pr", "none", "--qa", "ran it", sid=sid)
        self.assertIn("--follow-ups and --learnings", said.getvalue())

    def test_a_line_written_just_before_the_upgrade_is_acted_on_once(self):
        s = self.w.started(BRANCH)
        log = self.echoed(s["session"], "needs-decision: Red or blue?")
        self.w.sql("PRAGMA user_version=0")  # the database as the old code left it
        self.assertIn("Q1: Red or blue?", self.w.watch_once().stdout)
        self.w.ack_all()
        self.assertNotIn("[E", self.w.watch_ticks(2))
        self.assertEqual(self.w.rows("SELECT question FROM questions"), [{"question": "Red or blue?"}])
        self.assertFalse(log.exists())

    def test_a_line_it_echoes_after_the_upgrade_is_left_alone(self):
        s = self.w.started(BRANCH, turns=[ask("Round or square corners?")])
        log = self.echoed(s["session"], "needs-decision: Round or square?")
        self.assertIn("Q1: Round or square corners?", self.w.watch_once().stdout)
        self.w.ack_all()
        self.assertNotIn("[E", self.w.watch_ticks(2))
        self.assertEqual(self.w.rows("SELECT question FROM questions"), [{"question": "Round or square corners?"}])
        self.assertTrue(log.exists())


class Judgment(LoopCase):
    """A build's DONE that a script cannot take care of goes to the coordinator as it did, and starts no review or QA."""

    def reported(self, turns, expected):
        s = self.w.started(BRANCH, turns=[turns])
        out = self.w.watch_once().stdout
        self.assertIn("HW:DONE · Added the greeting", out)
        self.assertIn(expected, out)
        self.w.watch_ticks(2)
        self.assertEqual(self.w.rows("SELECT hat FROM sessions WHERE hat IN ('review','qa')"), [])
        return s

    def test_a_builds_done_that_needs_judgment_still_wakes(self):
        for case in ("a PR with no real QA", "an incomplete plan", "finish not run"):
            with self.subTest(case):
                self.setUp()
                if case == "a PR with no real QA":
                    self.reported(
                        [*PLANNED, FINISH, *done("Added the greeting", qa="none", pr="https://github.com/o/r/pull/7")], "PR with no real QA in its QA: line"
                    )
                elif case == "an incomplete plan":
                    self.reported([{"plan": ["Do the work"], "test_first": True}, *done("Added the greeting", qa="ran it")], "DONE with an incomplete plan")
                else:  # a plan with no finish line, every step ticked: it is complete and `finish` has not run
                    drop = (
                        "import pathlib, sys; p = pathlib.Path(sys.argv[1]); "
                        "p.write_text(''.join(l for l in p.read_text().splitlines(True) if 'hw-employee finish' not in l))"
                    )
                    unlisted = {"run": [sys.executable, "-c", drop, "{profile}/briefs/T1-demo-plan.md"]}
                    s = self.reported([*PLANNED, unlisted, *done("Added the greeting", qa="ran it")], "QA: ran it")
                    self.assertNotIn("incomplete plan", self.w.wakes()[0]["text"])
                    self.assertEqual(self.w.agent(s["agent"])["results"][-1]["rc"], 0, self.w.agent(s["agent"])["results"])
                    self.assertEqual(self.w.events("finish"), [])


class SentBack(LoopCase):
    """A build sent back after a DONE without `finish` runs it and reports again: that DONE is read before the close."""

    def sent_back(self, second):
        s = self.w.started(BRANCH, turns=[[*PLANNED, *WORK, *done("First try", qa="ran it")], [FINISH, *second]])
        self.assertIn("HW:DONE · First try", self.w.watch_once().stdout)
        self.w.hw("prompt", s["session"], "Run hw-employee finish, then report again")
        return s

    def test_its_second_done_is_read_and_wakes_the_coordinator_before_it_is_closed(self):
        """The coordinator had its first DONE, so it keeps the build and starts its review and QA (hwconductor: takes_done)."""
        s = self.sent_back(done("Added the greeting", qa="ran it"))
        self.assertIn("HW:DONE · Added the greeting", self.w.watch_once().stdout)
        self.w.watch_ticks(2)
        self.assertEqual(self.w.events("done"), ["First try", "Added the greeting"])
        self.assertEqual(self.w.session(s["session"])["status"], "closed")
        self.assertEqual(self.w.rows("SELECT hat FROM sessions WHERE hat IN ('review','qa')"), [])

    def test_its_second_done_that_needs_judgment_wakes_the_coordinator(self):
        self.sent_back(done("Added the greeting", qa="none", pr="https://github.com/o/r/pull/7"))
        out = self.w.watch_once().stdout
        self.assertIn("HW:DONE · Added the greeting", out)
        self.assertIn("PR with no real QA in its QA: line", out)
        self.w.watch_ticks(2)
        self.assertEqual(self.w.rows("SELECT hat FROM sessions WHERE hat IN ('review','qa')"), [])


class Hold(DaemonCase):
    """OpenCode cannot refuse a turn's end, and Claude Code's case of work tracked with no watcher armed arises when a
    turn ends: here the watcher does not end with a turn, so that case does not arise."""

    def test_a_turn_that_ends_with_work_tracked_leaves_the_watcher_running(self):
        pid = self.w.watcher_pid()
        s = self.w.started(BRANCH, turns=[[{"pause": True}, *ask("Red or blue?")]])
        self.w.rest()  # the coordinator's turn ends while its worker is busy
        self.w.watch_state_changes(3)
        self.assertEqual((self.w.watcher_pid(), self.prompts()), (pid, []))
        self.w.advance(s["agent"])  # later the worker asks: the same watcher wakes the coordinator
        self.woken()
        self.assertEqual(self.w.watcher_pid(), pid)
        self.assertIn("Q1: Red or blue?", self.prompts()[0])

    def test_a_watcher_that_died_is_started_again_by_start_and_spawn(self):
        self.w.stop_watcher(signal.SIGKILL)
        out = self.w.hw("start").stdout
        self.assertRegex(out, r"(?m)^watcher: was NOT RUNNING; started now, pid \d+$")
        first = self.w.watcher_pid()
        self.assertIsNotNone(first)
        self.w.stop_watcher(signal.SIGKILL)
        self.w.started(BRANCH, turns=[ask("Red or blue?")])  # work is never tracked without a watcher
        self.assertNotIn(self.w.watcher_pid(), (None, first))
        self.woken()

    def test_the_guard_of_a_tool_call_leaves_no_keeper_that_blocks_start(self):
        """The guard runs before `start`, with the server's environment: no OpenCode session id, so no watcher of its
        would run."""
        self.w.stop_watcher(signal.SIGKILL)
        server = {k: v for k, v in self.w.env().items() if not k.startswith("OPENCODE_SESSION")}
        call = {"tool_name": "shell", "tool_input": {"command": "bin/hw start"}, "cwd": str(self.w.root), "session_id": self.w.me["OPENCODE_SESSION_ID"]}
        subprocess.run([HW.removesuffix("hw") + "hw-pretool"], env=server, input=json.dumps(call), text=True, check=True, capture_output=True)
        self.assertRegex(self.w.hw("start").stdout, r"(?m)^watcher: was NOT RUNNING; started now, pid \d+$")


if __name__ == "__main__":
    unittest.main()
