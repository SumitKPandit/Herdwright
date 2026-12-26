"""The lifecycle conductor: a finished hat session is closed once it has run `finish`. The DB, the spawn path and the git
worktree are real (throwaway profile); only the `bin/hw` child process is a recording fake."""

import contextlib
import io
import json
from pathlib import Path
import sqlite3
import unittest

import _load  # noqa: F401  (puts bin/lib on sys.path)

import hwconductor
import hwlib
from _stamp import stamp_suite
from test_hw_assign import AssignCase, had_a_teammate

CLEAN = (0, "ok")


class Cli:
    """A fake `bin/hw` runner: records every command, answers from `replies` (command word -> (rc, output), or a list of
    them answered in turn). Like the real child it is another connection to the DB (it waits 0.1 s for a lock, the real
    one 10 s): a successful `close` closes the session and a `spawn` that got as far as starting one logs its spawn event
    (a failed start too: rc 1 with output starting "FAILED")."""

    def __init__(self, db, **replies):
        self.db, self.calls, self.replies = db, [], replies

    def __call__(self, args):
        self.calls.append(args)
        reply = self.replies.get(args[0], CLEAN)
        rc, out = reply.pop(0) if isinstance(reply, list) else reply
        if rc and not out.startswith("FAILED"):
            return rc, out
        try:
            child = sqlite3.connect(self.db, timeout=0.1)
            with child:
                if args[0] == "close":
                    child.execute("UPDATE sessions SET status='closed' WHERE id=?", (int(args[1][1:]),))
                if args[0] == "spawn":
                    kv = dict(a.split("=", 1) for a in args[2:])
                    child.execute(
                        "INSERT INTO events(task_id, ts, kind, text) VALUES (?,'x','spawn',?)",
                        (
                            int(args[1]),
                            f"S99 x on {kv['repo']} {kv['branch']} ← {kv['base']} (w); wearing {kv['hat']}"
                            + ("; FAILED to start: pane not ready" if rc else ""),
                        ),
                    )
            child.close()
        except sqlite3.OperationalError as e:
            return 1, str(e)
        return rc, out

    def words(self):
        return [c[0] for c in self.calls]


class ConductorCase(AssignCase):
    def setUp(self):
        super().setUp()
        self.alerts = {}
        self.clock = [1000.0]

    def cli(self, **replies):
        return Cli(str(self.profile / "db" / "hw.db"), **replies)

    def tick(self, cli):
        return hwconductor.tick(self.conn, self.alerts, cli, clock=lambda: self.clock[0])

    def args(self, hat, tid=20):
        """The arguments of a spawn on the test's task, repo, branch and brief."""
        return [str(tid), "repo=api", "base=main", f"branch={self.branch}", f"brief={self.brief}", f"hat={hat}"]

    def ran_finish(self, sid):
        self.conn.execute("INSERT INTO events(task_id, ts, kind, text) VALUES (20,'x','finish',?)", (f"S{sid} build",))
        self.conn.commit()


class FinishedSessionTests(ConductorCase):
    def test_a_finished_session_that_ran_finish_is_closed_keeping_its_worktree(self):
        sid = self.spawn("build")
        self.finish(sid)
        self.ran_finish(sid)
        cli = self.cli()
        self.assertEqual(self.tick(cli), [])
        self.assertEqual(cli.calls, [["close", f"S{sid}", "keep-worktree"], ["spawn", *self.args("review")], ["spawn", *self.args("qa")]])

    def test_a_finished_session_whose_turn_has_not_ended_is_closed_only_after_it(self):
        """Its `done` is read while its turn still runs: closing it first cuts that turn off (T394)."""
        sid = self.spawn("build")
        self.finish(sid)
        self.ran_finish(sid)
        cli = self.cli()
        self.assertEqual(hwconductor.tick(self.conn, self.alerts, cli, clock=lambda: self.clock[0], at_work={sid}), [])
        self.assertEqual(cli.calls, [])
        self.assertEqual(self.tick(cli), [])
        self.assertEqual(cli.words(), ["close", "spawn", "spawn"])

    def test_a_finished_session_that_has_not_run_finish_waits_then_wakes_once_and_is_never_closed(self):
        sid = self.spawn("build")
        self.finish(sid)
        cli = self.cli()
        self.assertEqual(self.tick(cli), [])
        self.clock[0] += hwconductor.FINISH_WAIT - 1
        self.assertEqual(self.tick(cli), [])
        self.clock[0] += 1
        wake = self.tick(cli)
        self.assertEqual(len(wake), 1)
        self.assertIn("hw-employee finish", wake[0])
        self.assertEqual(self.tick(cli), [])  # once
        self.assertEqual(cli.calls, [])

    def test_the_wait_ends_without_a_wake_when_finish_runs_in_time(self):
        sid = self.spawn("build")
        self.finish(sid)
        cli = self.cli()
        self.tick(cli)
        self.ran_finish(sid)
        self.clock[0] += 500
        self.assertEqual(self.tick(cli), [])
        self.assertEqual(cli.words(), ["close", "spawn", "spawn"])

    def test_a_failed_close_wakes_once_per_reason(self):
        sid = self.spawn("build")
        self.finish(sid)
        self.ran_finish(sid)
        cli = self.cli(close=(1, "boom"))
        self.assertEqual(len(self.tick(cli)), 1)
        self.assertEqual(self.tick(cli), [])

    def test_a_finished_review_qa_plan_or_analyst_starts_no_session(self):
        for hat in ("review", "qa", "plan", "analyst"):
            cur = self.conn.execute(
                "INSERT INTO sessions(task_id,repo,base,branch,worktree,agent,status,hat,brief,created_at,updated_at) "
                "VALUES (20,'api','main',?,'w',?,'finished',?,?,'x','x')",
                (self.branch, f"{hat}-t20", hat, str(self.brief)),
            )
            self.ran_finish(cur.lastrowid)
        cli = self.cli()
        self.assertEqual(self.tick(cli), [])
        self.assertEqual(cli.words(), ["close"] * 4)

    def test_sessions_that_are_running_have_no_hat_or_are_external_are_left_alone(self):
        """Each odd session has a finish event, so only the filter in `finished_sessions` keeps it out."""
        running = self.spawn("build")
        self.ran_finish(running)
        for hat, extra in ((None, ""), ("build", ", external=1")):
            cur = self.conn.execute(
                "INSERT INTO sessions(task_id,repo,base,branch,worktree,agent,status,hat,created_at,updated_at) "
                "VALUES (20,'api','main','b','w','odd','finished',?,'x','x')",
                (hat,),
            )
            self.conn.execute(f"UPDATE sessions SET status='finished'{extra} WHERE id=?", (cur.lastrowid,))
            self.ran_finish(cur.lastrowid)
        cli = self.cli()
        self.assertEqual(self.tick(cli), [])
        self.assertEqual(cli.calls, [])


class ReviewAndQaAfterBuildTests(ConductorCase):
    """T448: a build that finished is reviewed and verified without a turn of the coordinator to start them."""

    def finished_build(self):
        sid = self.spawn("build")
        self.finish(sid)
        self.ran_finish(sid)
        return sid

    def spawns(self, cli):
        return [c for c in cli.calls if c[0] == "spawn"]

    def test_a_finished_build_starts_its_review_and_its_qa(self):
        sid = self.finished_build()
        cli = self.cli()
        self.assertEqual(self.tick(cli), [])
        self.assertEqual(cli.calls, [["close", f"S{sid}", "keep-worktree"], ["spawn", *self.args("review")], ["spawn", *self.args("qa")]])

    def test_a_review_or_qa_that_waits_for_a_slot_wakes_nobody(self):
        self.finished_build()
        cli = self.cli(spawn=(75, "hw: queued"))  # `spawn` queued it itself (require_capacity): the wait is the queue's
        self.assertEqual(self.tick(cli), [])
        self.assertEqual(cli.words(), ["close", "spawn", "spawn"])

    def test_a_review_or_qa_that_cannot_start_wakes_the_coordinator_once(self):
        sid = self.finished_build()
        cli = self.cli(spawn=[(1, "hw: refused:\nhw: refused: T20 has no brief"), (0, "ok")])
        wake = self.tick(cli)
        self.assertEqual(len(wake), 1)
        for part in (f"S{sid} T20", "review not started: hw: refused: T20 has no brief", f"(bin/hw spawn {' '.join(self.args('review'))})"):
            self.assertIn(part, wake[0])
        self.assertNotIn("qa not started", wake[0])
        self.assertEqual(self.tick(cli), [])  # once
        self.assertEqual(len(self.spawns(cli)), 2)

    def test_review_and_qa_are_started_once_per_finished_build(self):
        self.finished_build()
        cli = self.cli()
        for _ in range(3):
            self.assertEqual(self.tick(cli), [])
        self.assertEqual(self.spawns(cli), [["spawn", *self.args("review")], ["spawn", *self.args("qa")]])

    def test_a_builds_line_is_held_for_saving_before_the_next_builds_checks_start(self):
        """Each spawn commits first, and what the watcher holds then is saved with that commit (T536)."""
        first = self.finished_build()
        self.finished_build()
        cli, wakes, held = self.cli(spawn=[(1, "hw: refused: no"), (0, "ok"), (0, "ok"), (0, "ok")]), [], []

        def seen(args):
            held.append((args[0], list(wakes)))
            return cli(args)

        hwconductor.tick(self.conn, self.alerts, seen, clock=lambda: self.clock[0], wakes=wakes)
        self.assertEqual([word for word, _ in held], ["close", "close", "spawn", "spawn", "spawn", "spawn"])
        self.assertIn(f"S{first} T20 build finished", "".join(held[4][1]))  # the second build's first spawn

    def takes(self, sid, needs_judgment=False):
        return hwconductor.takes_done(self.conn, self.alerts, self.session(sid), needs_judgment)

    def test_the_done_of_a_build_that_ran_finish_is_the_conductors(self):
        sid = self.finished_build()
        self.assertTrue(self.takes(sid))
        cli = self.cli()
        self.assertEqual(self.tick(cli), [])
        self.assertEqual(cli.words(), ["close", "spawn", "spawn"])

    def test_a_build_whose_done_went_to_the_coordinator_starts_nothing(self):
        """A DONE that needs judgment (a PR with no real QA), or one read before `finish` ran: the coordinator has it."""
        for needs_judgment, finish_first in ((True, True), (False, False)):
            sid = self.spawn("build")
            self.finish(sid)
            if finish_first:
                self.ran_finish(sid)
            self.assertFalse(self.takes(sid, needs_judgment))
            self.ran_finish(sid)
            cli = self.cli()
            self.assertEqual(self.tick(cli), [])
            self.assertEqual(cli.words(), ["close"])

    def test_a_sent_back_builds_second_done_goes_to_the_coordinator_too(self):
        """Its first DONE was read before `finish` ran; sent back, it runs `finish` and reports again (review S1698)."""
        sid = self.spawn("build")
        self.finish(sid)
        self.assertFalse(self.takes(sid))
        cli = self.cli()
        self.assertEqual(self.tick(cli), [])
        self.ran_finish(sid)
        self.assertFalse(self.takes(sid))  # the coordinator has this build: its second DONE wakes it as the first did
        self.assertEqual(self.tick(cli), [])
        self.assertEqual(cli.words(), ["close"])

    def test_a_build_whose_close_failed_says_who_starts_its_review_and_qa(self):
        sid = self.finished_build()
        wake = self.tick(self.cli(close=(1, "hw: herdr is not running")))
        self.assertEqual(len(wake), 1)
        self.assertIn(f"S{sid} T20 finished but close failed: hw: herdr is not running", wake[0])
        self.assertIn("its review and QA start once the close succeeds; after a close by hand, spawn them", wake[0])

    def test_each_of_two_builds_of_a_task_gets_its_own_review_and_qa(self):
        """What started or waits for the first build does not count for a second one on another repo or branch (S2215)."""
        _, second = self.finished_build(), self.finished_build()
        self.conn.execute("UPDATE sessions SET repo='web', branch='story/web' WHERE id=?", (second,))
        self.conn.commit()
        cli = self.cli()

        def records(args):
            """As the real spawn does: the first build's review waits for a slot, every other one records its session."""
            rc, out = cli(args)
            if args[0] == "spawn":
                kv = dict(a.split("=", 1) for a in args[2:])
                if kv["repo"] == "api" and kv["hat"] == "review":
                    queued = hwconductor.queue_text(kv["hat"], args[1:])
                    self.conn.execute("INSERT INTO events(task_id, ts, kind, text) VALUES (20,'x','queued',?)", (queued,))
                    rc = 75
                else:
                    self.conn.execute(
                        "INSERT INTO sessions(task_id,repo,base,branch,worktree,agent,status,hat,created_at,updated_at) "
                        "VALUES (20,?,'main',?,'w','a','running',?,'x','x')",
                        (kv["repo"], kv["branch"], kv["hat"]),
                    )
                self.conn.commit()
            return rc, out

        hwconductor.tick(self.conn, self.alerts, records, clock=lambda: self.clock[0])
        started = [(c[2], c[-1]) for c in self.spawns(cli)]
        self.assertEqual(started, [(f"repo={repo}", f"hat={hat}") for repo in ("api", "web") for hat in ("review", "qa")])

    def test_a_build_closed_by_hand_gets_no_checks(self):
        sid = self.finished_build()
        self.conn.execute("UPDATE sessions SET status='closed' WHERE id=?", (sid,))
        self.conn.commit()
        cli = self.cli()
        self.assertEqual(self.tick(cli), [])
        self.assertEqual(cli.calls, [])

    def test_the_done_of_any_other_session_is_never_the_conductors(self):
        for hat, external in (("review", 0), ("qa", 0), ("plan", 0), ("analyst", 0), (None, 0), ("build", 1)):
            cur = self.conn.execute(
                "INSERT INTO sessions(task_id,repo,base,branch,worktree,agent,status,hat,external,created_at,updated_at) "
                "VALUES (20,'api','main','b','w','odd','finished',?,?,'x','x')",
                (hat, external),
            )
            self.ran_finish(cur.lastrowid)
            self.assertFalse(self.takes(cur.lastrowid))


class FreedSlotTests(ConductorCase):
    def setUp(self):
        super().setUp()
        self.conn.execute("INSERT INTO tasks(id,title,worktype,status,created_at,updated_at) VALUES (21,'Other','story','active','x','x')")
        self.conn.commit()

    def args(self, tid, hat):
        return super().args(hat, tid)

    def waits(self, tid, hat):
        """What `require_capacity` records when it refuses a spawn for lack of a slot."""
        self.conn.execute("INSERT INTO events(task_id, ts, kind, text) VALUES (?,'x','queued',?)", (tid, hwconductor.queue_text(hat, self.args(tid, hat))))
        self.conn.commit()

    def closable(self, hat="plan"):
        """A finished session whose close frees a slot: a plan session, which starts nothing after it (a build starts its
        review and QA: test_a_finished_builds_own_review_and_qa_start_after_the_waiting_spawns)."""
        sid = self.spawn(hat)
        self.finish(sid)
        self.ran_finish(sid)
        return sid

    def spawns(self, cli):
        return [c for c in cli.calls if c[0] == "spawn"]

    def test_the_queued_event_keeps_the_spawn_arguments_brief_and_branch(self):
        text = hwconductor.queue_text("qa", self.args(20, "qa"))
        self.assertTrue(text.startswith("qa waits for a slot; queued as: spawn 20 repo=api base=main "))
        self.assertEqual(hwconductor.queued_spawn(text), (self.args(20, "qa"), None))

    def test_the_oldest_waiting_spawn_starts_with_its_queued_arguments(self):
        self.unticketed(22)
        self.waits(21, "qa")
        self.waits(22, "review")
        sid = self.closable()
        cli = self.cli(spawn=[(0, "ok"), (75, "hw: queued")])
        wake = self.tick(cli)
        self.assertEqual(self.spawns(cli), [["spawn", *self.args(21, "qa")], ["spawn", *self.args(22, "review")]])
        self.assertEqual(len(wake), 1)
        self.assertIn(f"S{sid} closed: a slot is free; started T21 qa (bin/hw spawn {' '.join(self.args(21, 'qa'))})", wake[0])
        self.assertIn("still waiting for a slot: T22 review", wake[0])
        self.assertEqual(self.tick(self.cli()), [])  # nothing closed this time: nothing tried

    def asked(self, answered=False):
        """A worker that asked the user and waits; with `answered`, its answer is recorded and not yet given (held)."""
        sid = self.spawn("build")
        q = self.z.add_question(self.conn, 20, sid, "Which port?")
        if answered:
            self.z.answer_question(self.conn, self.conn.execute("SELECT * FROM questions WHERE id=?", (q,)).fetchone(), "9196")
        self.conn.commit()
        return sid

    def free_tick(self, cli, free, idle=frozenset()):
        return hwconductor.tick(self.conn, self.alerts, cli, clock=lambda: self.clock[0], idle=idle, free=lambda: free)

    def test_a_worker_that_asks_frees_its_slot_for_a_waiting_spawn(self):
        self.asked()
        self.waits(21, "qa")
        self.assertEqual(self.free_tick(self.cli(), False), [])  # every slot taken: nothing tried
        cli = self.cli(spawn=(0, "ok"))
        wake = self.free_tick(cli, True)
        self.assertEqual(self.spawns(cli), [["spawn", *self.args(21, "qa")]])
        self.assertIn("a slot is free; started T21 qa", wake[0])
        self.assertEqual(self.free_tick(self.cli(), True), [])  # nothing waits any more

    def test_an_answered_session_takes_a_freed_slot_before_a_waiting_spawn(self):
        sid = self.asked(answered=True)
        self.waits(21, "qa")
        cli = self.cli(spawn=(0, "ok"))
        self.free_tick(cli, True, idle={sid})
        self.assertEqual(self.spawns(cli), [])  # the watcher gives the held answer first; the spawn waits
        self.assertEqual([(r[0], r[1]) for r in hwconductor.waiting_for_slot(self.conn)], [(21, "qa")])

    def test_a_held_answer_the_watcher_cannot_give_now_does_not_stop_the_queue(self):
        """S1730#1, S1731#1/#2: a pane that is gone or still working gets no answer this look, so its held answer must
        not keep a free slot from a queued spawn."""
        self.asked(answered=True)
        self.waits(21, "qa")
        cli = self.cli(spawn=(0, "ok"))
        self.free_tick(cli, True, idle=set())
        self.assertEqual(self.spawns(cli), [["spawn", *self.args(21, "qa")]])

    def test_a_finished_builds_own_review_and_qa_start_after_the_waiting_spawns(self):
        self.waits(21, "qa")
        sid = self.closable("build")
        cli = self.cli(spawn=[(0, "ok"), (75, "hw: queued"), (75, "hw: queued")])
        wake = self.tick(cli)
        self.assertEqual(self.spawns(cli), [["spawn", *self.args(21, "qa")], ["spawn", *self.args(20, "review")], ["spawn", *self.args(20, "qa")]])
        self.assertEqual(wake, [f"S{sid} closed: a slot is free; started T21 qa (bin/hw spawn {' '.join(self.args(21, 'qa'))})"])

    def test_a_started_first_spawn_carries_its_expected_tokens_line(self):
        self.waits(21, "build")
        self.closable()
        line = "expected tokens for T21: 3M-10M, the middle half of 6 past small tasks (pass this on to the user with the start)"
        wake = self.tick(self.cli(spawn=(0, f"{line}\n{{\"task\": \"T21\"}}")))
        self.assertIn(f"started T21 build (bin/hw spawn {' '.join(self.args(21, 'build'))}) — {line}", wake[0])

    def test_waiting_spawns_start_in_start_order_until_no_slot_is_left(self):
        self.waits(20, "qa")
        self.waits(21, "qa")
        self.waits(20, "review")
        self.closable()
        cli = self.cli(spawn=[(0, "ok"), (0, "ok"), (75, "hw: queued")])
        self.tick(cli)
        self.assertEqual([c[1] + c[-1] for c in self.spawns(cli)], ["20hat=qa", "20hat=review", "21hat=qa"])
        self.assertEqual([(r[0], r[1]) for r in hwconductor.waiting_for_slot(self.conn)], [(21, "qa")])  # still waits

    def test_a_refused_spawn_is_reported_once_and_the_next_one_is_tried(self):
        self.waits(20, "qa")
        self.waits(21, "qa")
        self.closable()
        cli = self.cli(spawn=[(1, "hw: refused: T20 has no approved plan yet"), (0, "ok")])
        wake = self.tick(cli)
        self.assertEqual(len(self.spawns(cli)), 2)
        self.assertIn("T20 qa not started: hw: refused: T20 has no approved plan yet", wake[0])
        self.assertIn("started T21 qa", wake[0])
        self.assertEqual(hwconductor.waiting_for_slot(self.conn), [])  # never tried again
        self.closable()
        cli = self.cli()
        self.assertEqual(self.tick(cli), [])
        self.assertEqual(self.spawns(cli), [])

    def test_a_changed_brief_or_branch_is_not_started(self):
        self.waits(20, "qa")
        self.waits(21, "review")
        self.brief.write_text(self.brief.read_text() + "- one more\n")  # both used this brief
        self.waits(20, "review")  # queued after the change: its brief is as asked for
        self.closable()
        hwlib.git(self.worktree, "commit", "-q", "--no-verify", "--allow-empty", "-m", "more")  # the branch moved after T20 review queued
        cli = self.cli()
        wake = self.tick(cli)
        self.assertEqual(self.spawns(cli), [])
        self.assertIn("T20 qa not started: its brief changed since it was queued", wake[0])
        self.assertIn("T21 review not started: its brief changed since it was queued", wake[0])
        self.assertIn(f"T20 review not started: its branch {self.branch} changed since it was queued", wake[0])

    def test_a_spawn_queued_without_its_arguments_is_not_started(self):
        self.conn.execute("INSERT INTO events(task_id, ts, kind, text) VALUES (20,'x','queued','qa waits for a slot')")
        self.conn.commit()
        self.closable()
        cli = self.cli()
        wake = self.tick(cli)
        self.assertEqual(self.spawns(cli), [])
        self.assertIn("T20 qa not started: it was queued without its spawn arguments; spawn it again by hand", wake[0])

    def test_a_spawn_that_fails_to_start_is_reported_once(self):
        self.waits(20, "qa")
        self.closable()
        cli = self.cli(spawn=(1, "FAILED to start: pane not ready"))
        wake = self.tick(cli)
        self.assertIn("T20 qa not started: FAILED to start: pane not ready", wake[0])
        self.closable()
        cli = self.cli(spawn=(1, "FAILED to start: pane not ready"))
        self.assertEqual(self.tick(cli), [])
        self.assertEqual(self.spawns(cli), [])

    def test_a_spawn_of_one_hat_leaves_the_other_hats_of_its_task_waiting(self):
        self.waits(20, "qa")
        self.waits(20, "review")
        self.closable("review")
        self.assertEqual([(r[0], r[1]) for r in hwconductor.waiting_for_slot(self.conn)], [(20, "qa")])

    def build_waits(self, repo):
        """A review of task 20's build on `repo` waits for a slot. Returns its spawn's arguments."""
        args = ["20", f"repo={repo}", "base=main", f"branch=story/{repo}", f"brief={self.brief}", "hat=review"]
        self.conn.execute("INSERT INTO events(task_id, ts, kind, text) VALUES (20,'x','queued',?)", (hwconductor.queue_text("review", args),))
        self.conn.commit()
        return args

    def test_each_build_of_a_task_keeps_its_own_wait(self):
        """S2242: with no free slot, each build's review waits; one that cannot start leaves the other's waiting."""
        api, web = self.build_waits("api"), self.build_waits("web")
        self.closable()
        cli = self.cli(spawn=[(1, "FAILED to start: pane not ready"), (75, "hw: queued")])
        self.tick(cli)
        self.assertEqual(self.spawns(cli), [["spawn", *api], ["spawn", *web]])
        self.assertEqual([hwconductor.queued_spawn(text)[0] for _, _, text in hwconductor.waiting_for_slot(self.conn)], [web])

    def test_a_spawn_ends_the_wait_of_its_own_build_only(self):
        self.build_waits("api")
        web = self.build_waits("web")
        self.conn.execute("INSERT INTO events(task_id, ts, kind, text) VALUES (20,'x','spawn','S9 a on api story/api ← main (/w); wearing review')")
        self.assertEqual([hwconductor.queued_spawn(text)[0] for _, _, text in hwconductor.waiting_for_slot(self.conn)], [web])

    def test_a_retry_refused_again_waits_again_from_its_first_place(self):
        self.waits(20, "qa")
        self.waits(21, "qa")
        self.waits(20, "qa")  # refused twice: named once, in its first place
        self.assertEqual([(r[0], r[1]) for r in hwconductor.waiting_for_slot(self.conn)], [(20, "qa"), (21, "qa")])

    def unticketed(self, tid):
        self.conn.execute("INSERT INTO tasks(id,title,worktype,status,created_at,updated_at) VALUES (?,'No ticket','story','active','x','x')", (tid,))
        self.conn.commit()

    def test_unticketed_waits_keep_queue_order(self):
        self.unticketed(22)
        self.waits(22, "qa")
        self.waits(21, "qa")
        self.waits(22, "review")
        self.assertEqual([(r[0], r[1]) for r in hwconductor.waiting_for_slot(self.conn)], [(22, "qa"), (21, "qa"), (22, "review")])

    def order(self):
        return [(r[0], r[1]) for r in hwconductor.waiting_for_slot(self.conn)]

    def test_a_ticketed_wait_starts_before_an_unticketed_one_queued_earlier(self):
        self.waits(21, "qa")
        self.waits(20, "review")
        self.closable()
        cli = self.cli(spawn=[(0, "ok"), (0, "ok")])
        self.tick(cli)
        self.assertEqual(self.spawns(cli), [["spawn", *self.args(20, "review")], ["spawn", *self.args(21, "qa")]])

    def test_queue_order_holds_within_ticketed_and_unticketed_work(self):
        self.unticketed(22)
        self.conn.execute("INSERT INTO tasks(id,title,ticket,worktype,status,created_at,updated_at) VALUES (23,'Ticketed','ABC-23','story','active','x','x')")
        for tid in (21, 20, 22, 23):
            self.waits(tid, "qa")
        self.assertEqual(self.order(), [(20, "qa"), (23, "qa"), (21, "qa"), (22, "qa")])

    def test_a_blank_ticket_is_no_ticket(self):
        self.conn.execute("UPDATE tasks SET ticket='' WHERE id=21")
        self.waits(21, "qa")
        self.waits(20, "qa")
        self.assertEqual(self.order(), [(20, "qa"), (21, "qa")])

    def test_a_wait_moved_to_the_head_starts_first(self):
        self.waits(20, "qa")
        self.waits(21, "qa")
        hwconductor.move_to_head(self.conn, 21, ["qa"])
        self.conn.commit()
        self.closable()
        cli = self.cli(spawn=[(0, "ok"), (75, "hw: queued")])
        self.tick(cli)
        self.assertEqual(self.spawns(cli), [["spawn", *self.args(21, "qa")], ["spawn", *self.args(20, "qa")]])

    def test_the_latest_move_is_at_the_head(self):
        self.unticketed(22)
        for tid in (20, 21, 22):
            self.waits(tid, "qa")
        hwconductor.move_to_head(self.conn, 21, ["qa"])
        hwconductor.move_to_head(self.conn, 22, ["qa"])
        self.conn.commit()
        self.assertEqual(self.order(), [(22, "qa"), (21, "qa"), (20, "qa")])

    def test_a_move_holds_until_the_spawn_starts(self):
        self.waits(20, "qa")
        self.waits(21, "qa")
        hwconductor.move_to_head(self.conn, 21, ["qa"])
        self.conn.commit()
        self.closable()
        cli = self.cli(spawn=[(75, "hw: queued")])
        self.tick(cli)
        self.waits(21, "qa")  # the retry was refused again: require_capacity queued it again
        self.assertEqual(self.spawns(cli), [["spawn", *self.args(21, "qa")]])
        self.assertEqual(self.order(), [(21, "qa"), (20, "qa")])
        self.closable()
        self.tick(self.cli(spawn=[(0, "ok"), (75, "hw: queued")]))  # T21 qa starts
        self.waits(21, "qa")  # queued again later: a new wait, without the old move
        self.assertEqual(self.order(), [(20, "qa"), (21, "qa")])

    def test_a_dropped_wait_never_starts(self):
        self.waits(20, "qa")
        self.waits(21, "qa")
        hwconductor.drop_wait(self.conn, 20, "qa")
        self.conn.commit()
        self.closable()
        cli = self.cli(spawn=[(0, "ok"), (0, "ok")])
        wake = self.tick(cli)
        self.assertEqual(self.spawns(cli), [["spawn", *self.args(21, "qa")]])
        self.assertNotIn("T20 qa", wake[0])

    def test_a_pass_runs_only_close_and_spawn_without_a_clean_task(self):
        self.waits(21, "qa")
        self.closable("build")
        cli = self.cli()
        self.tick(cli)
        self.assertEqual(set(cli.words()), {"close", "spawn"})

    def test_a_close_with_nothing_waiting_wakes_nobody(self):
        self.waits(20, "plan")  # spawned since (the session below): no longer waiting
        self.conn.execute("INSERT INTO tasks(id,title,worktype,status,created_at,updated_at) VALUES (22,'Gone','story','done','x','x')")
        self.waits(22, "qa")  # its task is done: not waiting
        self.closable()
        cli = self.cli()
        self.assertEqual(self.tick(cli), [])
        self.assertEqual(self.spawns(cli), [])


class UpgradedTeamTests(ConductorCase):
    """T522: work that named a teammate before the upgrade carries on as a worker's."""

    def setUp(self):
        super().setUp()
        (self.profile / "config" / "settings.json").write_text(json.dumps({"runtime": "claude", "team_mode": True}))
        (self.profile / "team").mkdir()
        (self.profile / "team" / "maya.md").write_text("---\nname: Maya\nroles: all\n---\nYou are brisk.\n")

    def real(self, args):
        """The real `close` and `spawn`, as the conductor's child process runs them."""
        self.output.seek(0)
        self.output.truncate(0)
        try:
            getattr(self.z, "cmd_" + args[0])(args[1:])
            return 0, self.output.getvalue()
        except SystemExit as e:
            return e.code or 0, self.output.getvalue()

    def teammates_session(self, tid):
        for n in (tid, 21):
            self.conn.execute("INSERT OR IGNORE INTO tasks(id,title,status,created_at,updated_at) VALUES (?,'t','active','x','x')", (n,))
        sid = self.conn.execute(
            "INSERT INTO sessions(task_id,repo,base,branch,worktree,agent,status,hat,created_at,updated_at) "
            "VALUES (?,'api','main','other','/w','maya-build-t21','running','build','x','x')",
            (tid,),
        ).lastrowid
        had_a_teammate(self.conn, sid, "maya")
        return sid

    def test_a_hand_overs_fresh_build_is_spawned_without_a_teammate(self):
        sid = self.spawn("build")
        had_a_teammate(self.conn, sid, "maya")
        self.assertEqual(
            hwconductor.fresh_session_args(self.session(sid), "build"),
            ["20", "repo=api", "base=main", f"branch={self.branch}", f"brief={self.brief}", "hat=build", "runtime=claude"],
        )

    def test_a_step_queued_before_the_upgrade_starts_as_a_workers_and_one_naming_a_teammate_is_refused_once(self):
        self.teammates_session(21)  # every teammate was busy: that is why the step was queued
        for tid, args in ((20, self.args("build")), (21, [*self.args("review", 21), "teammate=maya"])):
            self.conn.execute("INSERT INTO events(task_id, ts, kind, text) VALUES (?, 'x', 'queued', ?)", (tid, hwconductor.queue_text(args[5][4:], args)))
        self.conn.commit()
        wake = hwconductor.start_waiting(self.conn, self.real, ["S1"])
        self.assertIn("started T20 build", wake[0])
        self.assertIn("T21 review not started: hw: spawn does not take teammate=", wake[0])
        self.assertEqual([r[0] for r in self.conn.execute("SELECT agent FROM sessions WHERE task_id=20")], ["build-t20"])
        self.assertEqual(hwconductor.start_waiting(self.conn, self.real, []), [])


class Sync:
    """A fake `bin/hw-core-sync` run in the checkout: records each call's arguments, answers from `replies` (the
    first argument -> (rc, output))."""

    def __init__(self, **replies):
        self.calls, self.replies = [], replies

    def __call__(self, args):
        self.calls.append(args)
        return self.replies.get(args[0].lstrip("-"), (0, "cherry-picked 2 commit(s) onto main"))


class AutomaticMergeTests(ConductorCase):
    """T447: a task whose review and QA are clean is merged into Herdwright's checkout by the conductor, and its core
    commits carried to main; the checkout here is the throwaway repo the task's worktree belongs to."""

    def setUp(self):
        super().setUp()
        (self.worktree / "guard.py").write_text("def require_role(user): return user.admin\n")
        hwlib.git(self.worktree, "commit", "-qam", "guard")
        self.home = self.repo

    def setting(self, **values):
        path = self.profile / "config" / "settings.json"
        path.write_text(json.dumps(json.loads(path.read_text()) | values if path.exists() else values))

    def head(self):
        return hwlib.git(self.worktree, "rev-parse", "HEAD").stdout.strip()

    def verdict(self, hat, verdict="clean", base="main", suite=True):
        tree = hwlib.core_tree(self.worktree)
        if suite:
            self.conn.commit()  # the pass is written by another program, which needs the write lock
            stamp_suite(tree, self.head())  # a merge into Herdwright's checkout needs the suite stamp too
        cur = self.conn.execute(
            "INSERT INTO sessions(task_id,repo,base,branch,worktree,agent,status,hat,verdict,verdict_tree,core_start,created_at,updated_at) "
            "VALUES (20,'api',?,?,?,?,'finished',?,?,?,?,'x','x')",
            (base, self.branch, str(self.worktree), f"{hat}-t20", hat, verdict, tree, tree),
        )
        self.ran_finish(cur.lastrowid)
        return cur.lastrowid

    def tick(self, cli, sync=None, home=None):
        self.sync = sync or Sync()
        return hwconductor.tick(self.conn, self.alerts, cli, clock=lambda: self.clock[0], sync=self.sync, home=home or self.home)

    def merges(self, cli):
        return [c for c in cli.calls if c[0] == "merge"]

    def test_a_task_with_clean_review_and_qa_is_merged_by_the_conductor(self):
        self.verdict("review")
        self.verdict("qa")
        cli = self.cli()
        self.assertEqual(self.tick(cli), [])
        self.assertEqual(self.merges(cli), [["merge", self.branch]])
        said = [r[0] for r in self.conn.execute("SELECT text FROM events WHERE task_id=20 AND kind='conductor'")]
        self.assertIn(f"merged {self.branch} into main without the user", said)

    def test_no_automatic_merge_until_the_suite_has_passed_on_the_code_and_nobody_is_woken(self):
        self.verdict("review", suite=False)
        self.verdict("qa", suite=False)
        cli = self.cli()
        self.assertEqual(self.tick(cli), [])  # the board already shows the clean, unmerged state
        self.assertEqual((self.merges(cli), self.sync.calls), ([], []))
        stamp_suite(hwlib.core_tree(self.worktree), self.head())  # qa ran `bin/hw gate suite` on it, then finished
        self.verdict("qa")
        cli = self.cli()
        self.assertEqual(self.tick(cli), [])
        self.assertEqual(self.merges(cli), [["merge", self.branch]])

    def test_a_suite_pass_recorded_after_the_verdicts_merges(self):
        """T548: T527 had clean review and QA, then its pass was recorded, and no session closed after it."""
        self.verdict("review", suite=False)
        self.verdict("qa", suite=False)
        cli = self.cli()
        self.tick(cli)
        self.assertEqual(self.tick(cli), [])
        self.assertEqual((self.merges(cli), cli.words()), ([], ["close", "close"]))
        stamp_suite(hwlib.core_tree(self.worktree), self.head())
        for status in ("parked", "cancelled"):
            self.conn.execute("UPDATE tasks SET status=? WHERE id=20", (status,))
            self.tick(cli)
            self.assertEqual(self.merges(cli), [], status)
        self.conn.execute("UPDATE tasks SET status='active' WHERE id=20")
        self.assertEqual(self.tick(cli), [])
        self.assertEqual(self.merges(cli), [["merge", self.branch]])

    def test_no_merge_while_review_or_qa_is_not_clean(self):
        self.verdict("review", "blockers")
        self.verdict("qa")
        cli = self.cli()
        self.assertEqual(self.tick(cli), [])
        self.assertEqual(self.merges(cli), [])
        self.assertEqual(self.sync.calls, [])
        self.verdict("review")  # QA alone now: its own verdict is the only one this pass closes
        self.conn.execute("DELETE FROM sessions WHERE hat='qa'")
        cli = self.cli()
        self.tick(cli)
        self.assertEqual(self.merges(cli), [])
        self.assertEqual(self.sync.calls, [])

    def test_a_refused_automatic_merge_wakes_once(self):
        self.verdict("review")
        self.verdict("qa")
        cli = self.cli(merge=(1, "hw: refused: merging it into main would conflict in guard.py"))
        wake = self.tick(cli)
        self.assertEqual(len(wake), 1)
        self.assertIn(f"T20 automatic merge of {self.branch} refused: hw: refused: merging it into main would conflict in guard.py", wake[0])
        self.assertEqual(self.sync.calls, [])
        self.verdict("qa")  # another pass that closes a verdict of the task: the same refusal is not told again
        self.assertEqual(self.tick(cli), [])

    def test_only_a_branch_of_herdwrights_checkout_on_its_branch_is_merged(self):
        self.verdict("review")
        self.verdict("qa")
        other = self.root / "other"
        other.mkdir()
        hwlib.git(other, "init", "-q", "-b", "main")
        cli = self.cli()
        self.tick(cli, home=other)
        self.assertEqual(self.merges(cli), [])
        hwlib.git(self.repo, "checkout", "-qb", "elsewhere")  # the checkout is on another branch than the task's base
        self.verdict("qa")
        cli = self.cli()
        self.tick(cli)
        self.assertEqual(self.merges(cli), [])

    def test_an_already_merged_branch_is_not_merged_again(self):
        hwlib.git(self.repo, "merge", "-q", "--no-ff", "-m", "by hand", self.branch)
        self.verdict("review")
        self.verdict("qa")
        cli = self.cli()
        self.tick(cli)
        self.assertEqual(self.merges(cli), [])
        self.assertEqual(self.sync.calls, [])

    def test_with_the_automatic_merge_off_the_conductor_merges_nothing(self):
        self.setting(auto_merge=False)
        self.verdict("review")
        self.verdict("qa")
        cli = self.cli()
        self.tick(cli)
        self.assertEqual(self.merges(cli), [])

    def test_after_a_merge_the_core_commits_are_carried_to_main_and_not_pushed(self):
        self.verdict("review")
        self.verdict("qa")
        self.tick(self.cli())
        self.assertEqual(self.sync.calls, [["--apply"], ["--check"]])
        said = [r[0] for r in self.conn.execute("SELECT text FROM events WHERE task_id=20 AND kind='conductor'")]
        self.assertIn("core sync after merge: 2 core commits carried to main", said)

    def test_a_core_sync_that_stops_wakes_once(self):
        for stop in (Sync(apply=(1, "cherry-pick failed\nstopped at abc123")), Sync(check=(1, "1 core commit waits"))):
            self.alerts.clear()
            self.conn.execute("DELETE FROM sessions WHERE hat IN ('review','qa')")
            self.verdict("review")
            self.verdict("qa")
            cli = self.cli()
            wake = self.tick(cli, sync=stop)
            self.assertEqual(len(wake), 1)
            self.assertIn("T20 core sync after merge stopped: ", wake[0])
            self.assertIn(stop.replies[next(iter(stop.replies))][1].splitlines()[-1], wake[0])
            self.verdict("qa")
            self.assertEqual(self.tick(cli, sync=stop), [])

    def test_a_clean_task_is_merged_and_its_core_commit_reaches_main(self):
        """The real effect: `bin/hw merge` and a copy of `hw-core-sync` in a throwaway checkout on a profile branch."""
        (self.repo / "bin").mkdir()
        (self.repo / "bin" / "hw-core-sync").write_text((Path(hwlib.HW_HOME) / "bin" / "hw-core-sync").read_text())
        hwlib.git(self.repo, "checkout", "-qb", "profile/me")
        remote = self.root / "origin.git"
        hwlib.git(self.root, "init", "-q", "--bare", str(remote))
        hwlib.git(self.repo, "remote", "add", "origin", str(remote))
        hwlib.git(self.repo, "push", "-q", "origin", "main", "profile/me")
        before = hwlib.git(self.repo, "ls-remote", "origin").stdout
        self.verdict("review", base="profile/me")
        self.verdict("qa", base="profile/me")
        fake = self.cli()

        def cli(args):
            if args[0] != "merge":
                return fake(args)
            out = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
                try:
                    self.z.cmd_merge([*args[1:], str(self.repo)])
                except SystemExit as e:
                    return e.code or 0, out.getvalue()
            return 0, out.getvalue()

        wake = hwconductor.tick(self.conn, self.alerts, cli, clock=lambda: self.clock[0], home=self.repo)
        self.assertEqual(wake, [])
        self.assertIn("gate passed", self.conn.execute("SELECT text FROM events WHERE kind='merge'").fetchone()[0])
        self.assertEqual(hwlib.git(self.repo, "log", "-1", "--format=%s", "main").stdout.strip(), "guard")
        self.assertEqual(hwlib.git(self.repo, "ls-remote", "origin").stdout, before)
        said = [r[0] for r in self.conn.execute("SELECT text FROM events WHERE task_id=20 AND kind='conductor'")]
        self.assertIn("core sync after merge: 1 core commits carried to main", said)

    def test_with_core_sync_after_merge_off_nothing_goes_to_main(self):
        self.setting(core_sync_after_merge=False)
        self.verdict("review")
        self.verdict("qa")
        cli = self.cli()
        self.tick(cli)
        self.assertEqual(self.merges(cli), [["merge", self.branch]])
        self.assertEqual(self.sync.calls, [])


if __name__ == "__main__":
    unittest.main()
