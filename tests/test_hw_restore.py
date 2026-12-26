"""A worker brought back after herdr, the terminal or the Mac restarts (T533): it runs with its whole kit again or not at
all, and nothing prompts it before. The real `bin/hw` against the fakes of tests/_e2e.py; `World.restart` is the restart."""

import contextlib
import json
import shlex
import sqlite3
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from _e2e import HOME, LoopCase, World, ask, store
from test_e2e_loop import BRANCH, FINISH, PLANNED, WAIT, done
from test_hw import load_hw, throwaway_checkout

RESUME_DIALOG = "This session is old.\n❯ 1. Resume from summary (instant, recommended)\n  2. Resume full session as-is"
GIVEN = "Answer from the user to your question Q1 (Red or blue?): Blue.\nContinue."


def flag(argv, name):
    """The value the launch arguments `argv` give the flag `name`."""
    return argv[argv.index(name) + 1]


def restarted(w, sid):
    """What the watcher or `start` told of bringing session `sid` back."""
    return [e["text"] for e in w.wakes() if f"{sid} " in e["text"] and "restart" in e["text"]]


def set_row(w, sid, column, value):
    conn = sqlite3.connect(w.profile / "db" / "hw.db")
    with conn:
        conn.execute(f"UPDATE sessions SET {column}=? WHERE id=?", (value, int(sid.lstrip("S"))))
    conn.close()


def session_start_output(case, linked, *args):
    """(bin/hw, what `hook session-start` printed) in a checkout with no profile of its own: its main one, or with
    `linked` a linked git worktree of it."""
    tmp = tempfile.TemporaryDirectory()
    case.addCleanup(tmp.cleanup)
    root = Path(tmp.name).resolve()
    checkout = throwaway_checkout(root)
    if linked:
        subprocess.run(["git", "-C", str(checkout), "worktree", "add", "-q", "-b", "fix/x", str(root / "linked")], check=True, capture_output=True)
        checkout = root / "linked"
    (checkout / "manual.md").write_text((HOME / "manual.md").read_text())
    z = load_hw(case, checkout / "profile", checkout)
    with patch.object(z, "hook_input", return_value={}):
        z.cmd_hook(["session-start", *args])
    return z, case.output.getvalue()


class SessionStartHookTests(unittest.TestCase):
    def test_a_main_checkout_without_a_profile_still_gets_the_first_run_prompt(self):
        z, out = session_start_output(self, False)
        self.assertIn(z.first_run_note(None, True), out)
        self.assertIn("# Herdwright — operating manual", session_start_output(self, False, "manual", "1")[1])


class RestartTests(LoopCase):
    def opencode(self):
        w = World(self, "opencode")
        w.hw("lock", "acquire")
        return w

    def forget_report(self, w, s):
        """herdr was never told what to resume (the report failed): it resumes the agent bare."""
        with w.herdr_state() as state:
            state["panes"][s["pane"]]["resume"] = None

    def assert_back_with_its_kit(self, w, s, before):
        """Session `s` runs in a new pane with the launch `before` (its argv at spawn), on the same conversation."""
        row = w.session(s["session"])
        self.assertNotEqual(row["pane_id"], s["pane"])
        self.assertNotIn(s["pane"], store.read(w.herdr)["panes"])
        i = before.index("--session-id")
        self.assertEqual(w.agent(s["agent"])["argv"], before[:i] + before[i + 2 :] + ["--resume", row["claude_session_id"]])
        self.assertEqual(row["terminal_id"], w.pane(row["pane_id"])["terminal_id"])

    def test_spawn_tells_the_runner_to_resume_nothing(self):
        for w in (self.w, self.opencode()):
            with self.subTest(runtime=w.runtime):
                s = w.started(BRANCH)
                row, pane = w.session(s["session"]), w.pane(s["pane"])
                self.assertEqual(pane["resume"], ["true"])
                self.assertEqual(row["terminal_id"], pane["terminal_id"])
                if w.runtime == "claude":
                    self.assertEqual(flag(pane["agent"]["argv"], "--session-id"), row["claude_session_id"])

    def test_a_claude_worker_comes_back_with_its_whole_kit_and_conversation(self):
        turn = [{"plan": ["Do the work", "Then more"]}, {"tick": 1}, {"write": "notes.txt", "text": "half done"}, WAIT]
        # a rule its repository is left out of: the restart must write the rules spawn wrote, not the fuller set
        (self.w.profile / "rules.md").write_text("# Rules\n\n## Deploy\n<!-- not in: demo -->\n- ship by hand\n")
        s = self.w.started(BRANCH, turns=[turn])
        kit = [self.w.profile / ".cache" / "hats" / f"{s['agent']}-{name}" for name in ("rules.md", "settings.json")]
        at_spawn = [f.read_text() for f in kit]
        self.assertNotIn("ship by hand", at_spawn[0])
        before, env = self.w.agent(s["agent"])["argv"], self.w.pane(s["pane"])["env"]
        plan = self.w.profile / "briefs" / f"T{s['tid']}-demo-plan.md"
        ticked = plan.read_text()
        self.assertIn("- [x] 1.", ticked)
        self.w.restart()
        self.w.watch_ticks(3)
        self.assert_back_with_its_kit(self.w, s, before)
        self.assertEqual(self.w.pane(self.w.session(s["session"])["pane_id"])["env"], env)
        self.assertEqual(env["HW_SESSION"], s["session"])
        self.assertEqual([f.read_text() for f in kit], at_spawn)
        self.assertEqual(((Path(s["worktree"]) / "notes.txt").read_text(), plan.read_text()), ("half done", ticked))
        self.assertEqual(len(restarted(self.w, s["session"])), 1, self.w.wakes())

    def test_an_opencode_worker_comes_back_with_its_guard_and_session(self):
        w = self.opencode()
        s = w.started(BRANCH)
        before, session = w.agent(s["agent"])["argv"], w.session(s["session"])["claude_session_id"]
        w.restart()
        w.watch_ticks(3)
        row = w.session(s["session"])
        argv, pane = w.agent(s["agent"])["argv"], w.pane(row["pane_id"])
        self.assertNotEqual(row["pane_id"], s["pane"])
        self.assertEqual((flag(argv, "--session"), row["claude_session_id"], row["status"]), (session, session, "running"))
        self.assertNotEqual(flag(argv, "--server"), flag(before, "--server"))  # a new private server
        self.assertEqual(flag(argv, "--server"), f"http://127.0.0.1:{pane['server']['port']}")
        self.assertIn("OPENCODE_CONFIG_DIR", pane["env"])
        self.assertEqual(list(pane["opencode"]), [session])  # no session was created
        canaries = [m for m in pane["opencode"][session]["messages"] if "Startup check" in json.dumps(m.get("payload"))]
        self.assertEqual(len(canaries), 2)  # at spawn and again now

    def test_a_bare_resume_is_stopped_and_restarted(self):
        s = self.w.started(BRANCH)
        before = self.w.agent(s["agent"])["argv"]
        self.forget_report(self.w, s)
        self.w.restart()
        self.assertEqual(self.w.agent(s["agent"])["argv"][0], "--resume")  # bare
        self.w.watch_ticks(3)
        self.assert_back_with_its_kit(self.w, s, before)

    def refusal(self, pane_id, worktree):
        """What the hook of the settings file the agent in `pane_id` was started with says to a write in its worktree."""
        pane = self.w.pane(pane_id)
        settings = json.loads(Path(flag(pane["agent"]["argv"], "--settings")).read_text())
        hook = settings["hooks"]["PreToolUse"][0]["hooks"][0]["command"]
        call = {"tool_name": "Bash", "tool_input": {"command": f"touch {worktree}/x"}, "cwd": worktree}
        env = {k: v for k, v in self.w.env().items() if k not in store.COORDINATOR_ONLY} | pane["env"]
        r = subprocess.run(shlex.split(hook), input=json.dumps(call), env=env, cwd=worktree, capture_output=True, text=True)
        return r.returncode, "hw-deny" in r.stdout + r.stderr

    def test_a_command_refused_before_is_refused_after(self):
        tid = self.w.task()
        build = [*PLANNED, {"write": "greeting.txt", "text": "hello\n"}, {"git": ["add", "-A"]}]
        build += [{"git": ["commit", "-q", "-m", "Add the greeting"]}, FINISH, *done("Added the greeting", qa="ran it")]
        self.w.script(**{f"build_t{tid}": {"turns": [build]}}, default={"turns": [[WAIT]]})
        self.w.brief(tid, BRANCH)
        self.w.spawn(tid, BRANCH)
        self.w.watch_ticks(2)
        review = self.w.rows("SELECT * FROM sessions WHERE hat='review'")[0]
        sid = f"S{review['id']}"
        before = self.refusal(review["pane_id"], review["worktree"])
        self.assertEqual(before[1], True, before)
        self.w.restart()
        self.w.watch_ticks(3)
        row = self.w.session(sid)
        self.assertNotEqual(row["pane_id"], review["pane_id"])
        self.assertEqual(self.refusal(row["pane_id"], row["worktree"]), before)

    def test_a_process_that_kept_its_kit_is_left_running(self):
        for w in (self.w, self.opencode()):
            with self.subTest(runtime=w.runtime):
                s = w.started(BRANCH)
                for lost in ("a new terminal (a live handoff)", "no terminal recorded (a session from before)"):
                    with w.herdr_state() as state:
                        state["panes"][s["pane"]]["resume"] = None  # the report never reached herdr
                    if lost.startswith("a new"):
                        with w.herdr_state() as state:
                            state["panes"][s["pane"]]["terminal_id"] = store.terminal_id()
                    else:
                        set_row(w, s["session"], "terminal_id", None)
                    w.watch_ticks(2)
                    row = w.session(s["session"])
                    self.assertEqual((row["pane_id"], row["terminal_id"]), (s["pane"], w.pane(s["pane"])["terminal_id"]), lost)
                    self.assertEqual(w.pane(s["pane"])["resume"], ["true"], lost)
                self.assertEqual(restarted(w, s["session"]), [])

    def test_a_restart_that_fails_leaves_nothing_running_and_says_so_once(self):
        s = self.w.started(BRANCH)
        (self.w.herdr / "herdr-refuses").write_text("agent start\n")
        self.w.restart()
        self.w.watch_ticks(25)  # past the looks after which a gone agent's session is closed
        self.assertIsNone(self.w.agent(s["agent"]))
        calls = [c[:2] for c in store.read(self.w.herdr)["calls"]]
        self.assertEqual(calls.count(["workspace", "create"]), 2)  # at spawn, and one restart
        told = [t for t in restarted(self.w, s["session"]) if "NOT restarted" in t]
        self.assertEqual(len(told), 1, self.w.wakes())
        self.assertEqual(self.w.session(s["session"])["status"], "closed")
        self.assertTrue(Path(s["worktree"]).is_dir())

    def test_an_old_done_is_not_reported_again_after_a_restart(self):
        """The restart drops what belongs to the dead process only: a report is acted on once."""
        s = self.w.started(BRANCH, turns=[done("Added the greeting", qa="ran it"), [WAIT]])
        self.w.watch_once()
        self.w.ack_all()
        self.w.hw("prompt", s["session"], "One more thing")  # sent back to work, and cut off mid-turn
        self.w.watch_ticks(2)
        self.w.restart()
        self.w.watch_ticks(3)
        self.assertEqual([e["text"] for e in self.w.wakes() if "HW:DONE" in e["text"] and not e["acked"]], [])
        self.assertEqual(self.w.session(s["session"])["status"], "running")

    def test_an_answered_question_is_not_asked_again_after_a_restart(self):
        s = self.w.started(BRANCH, turns=[ask("Red or blue?"), [WAIT]])
        self.w.watch_once()
        self.w.ack_all()
        self.w.hw("relay", "Q1", "Blue.")
        self.w.watch_ticks(2)
        self.w.restart()
        self.w.watch_ticks(4)
        self.assertEqual(self.w.rows("SELECT text FROM events WHERE text LIKE '%again%'"), [])
        self.assertEqual(len(self.w.agent(s["agent"])["prompts"]), 0)  # nothing sent to the restarted process

    def test_a_wait_the_dead_process_left_is_nudged_after_a_restart(self):
        """The restart killed the run it waited on. After the nudge the same words are a wait of the new process."""
        wait = {"report": ["waiting", "the full test suite, in the background"]}
        reported = lambda count: self.w.wait_for("the wait", lambda: len(self.w.rows("SELECT id FROM reports")) == count)  # noqa: E731
        s = self.w.started(BRANCH, turns=[[wait]])
        self.w.age_sessions()  # no longer new: an idle worker with no report is nudged
        reported(1)
        self.w.watch_ticks(2)  # the wait is seen
        self.w.restart()
        self.w.script(default={"turns": [[wait]]})
        self.w.watch_ticks(3)
        self.w.age_lapses()
        watcher = self.w.watcher()  # it types the nudge, and the fake's turn runs in that call: not stopped before its report
        try:
            reported(2)
            self.w.watch_state_changes(3, running=watcher)
        finally:
            self.w.stop(watcher)
        self.assertEqual(len(self.w.agent(s["agent"])["prompts"]), 1, self.w.events("auto"))  # the one nudge
        self.assertEqual(len(self.w.events("waiting")), 2, self.w.events("waiting"))  # before the restart, and after the nudge

    def test_an_unread_wait_of_the_dead_process_is_nudged(self):
        """The worker was restarted before the watcher read its wait: the run it waited on died with it."""
        s = self.w.started(BRANCH, turns=[[{"report": ["waiting", "the full test suite"]}]])
        self.w.wait_for("the wait", lambda: self.w.rows("SELECT id FROM reports"))
        self.w.age_sessions()  # no longer new: an idle worker with no report is nudged
        self.w.restart()
        self.w.script(default={})
        self.w.watch_ticks(3)
        self.assertNotIn("waiting", self.w.remembered(s["session"]))
        self.w.age_lapses()
        self.w.watch_ticks(3)
        self.assertEqual(len(self.w.agent(s["agent"])["prompts"]), 1, self.w.events("auto"))  # the one nudge
        self.assertEqual(self.w.events("waiting"), [])

    def test_the_wake_line_is_saved_with_the_restart(self):
        """One commit saves both: a watcher killed after any commit leaves no restart that nobody is told of.
        restart_with_kit is faked, so start_again's own commit of the new terminal_id, just before, is not seen here."""
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        (Path(tmp.name) / "profile.md").write_text("# test\n")
        z = load_hw(self, Path(tmp.name))
        with contextlib.closing(z.db()) as conn:
            conn.execute("INSERT INTO tasks(title,created_at,updated_at) VALUES ('t','now','now')")
            conn.execute(
                "INSERT INTO sessions(task_id,repo,base,branch,worktree,agent,pane_id,brief,plan,created_at,updated_at) "
                "VALUES (1,'r','main','b',?,'a','p','','',?,?)",
                (tmp.name, z.now(), z.now()),
            )
            conn.commit()
        commit, seen = z.Look.commit, []

        def checked(look):
            commit(look)
            with contextlib.closing(sqlite3.connect(z.DB_PATH)) as other:
                records = other.execute("SELECT count(*) FROM events WHERE kind='restore'").fetchone()[0]
                lines = other.execute("SELECT count(*) FROM wake_events WHERE text LIKE '%brought back by a restart%'").fetchone()[0]
            seen.append((records, lines))

        nothing = lambda *a: None  # noqa: E731
        fakes = {"require_lock": nothing, "start_closed_work_check": nothing, "holds_lock": lambda: True, "claim_watcher": lambda: True}
        fakes |= {"live_agents": dict, "pane_record": lambda p: {}, "was_restored": lambda *a: True, "kit_running": lambda s: False}
        fakes |= {"restart_with_kit": lambda *a: ""}
        with (
            patch.object(z.Look, "commit", checked),
            patch.multiple(z, **fakes),
            patch.object(z.hwawake.Awake, "keep", nothing),
            patch.object(z.time, "sleep", side_effect=KeyboardInterrupt),
            contextlib.suppress(KeyboardInterrupt),
        ):
            z.cmd_watch(["--once", "0.01"])
        self.assertIn((1, 1), seen)
        self.assertEqual([(records, lines) for records, lines in seen if records != lines], [])

    def test_a_restart_whose_agent_exits_after_its_start_is_reported_as_failed(self):
        """`claude --resume` of a conversation it cannot find is ready for a moment, says so, and exits."""
        s = self.w.started(BRANCH)
        said = "No conversation found with session ID: 1234"
        self.w.script(default={"start": {"exit": said}})
        self.w.restart()
        self.w.watch_ticks(3)
        told = restarted(self.w, s["session"])
        self.assertEqual(len(told), 1, self.w.wakes())
        self.assertIn("NOT restarted", told[0])
        self.assertIn(said, told[0])
        self.assertIsNone(self.w.pane_of(s["session"]))  # nothing of it is left running

    def test_a_restarted_agent_that_is_not_ready_is_reported_with_what_its_pane_shows(self):
        """The pane is closed with the failure, so the report is where its unknown dialog's text is kept."""
        s = self.w.started(BRANCH)
        self.w.script(default={"start": {"dialog": "Do you accept the new terms?"}})
        self.w.restart()
        self.w.watch_ticks(3)
        told = restarted(self.w, s["session"])
        self.assertEqual(len(told), 1, self.w.wakes())
        self.assertIn("agent start did not report ready", told[0])
        self.assertIn("Do you accept the new terms?", told[0])
        self.assertNotIn("Inspect with", told[0])  # there is no pane left to read

    def test_a_restored_process_herdr_cannot_read_is_held(self):
        """Not known to be bare: not stopped, not prompted, not taken for gone."""
        s = self.w.started(BRANCH)
        (self.w.herdr / "herdr-refuses").write_text("pane process-info\n")
        self.w.restart()
        self.w.watch_ticks(25)
        self.assertNotEqual(self.w.hw("prompt", s["session"], "Go on", check=False).returncode, 0)
        row = self.w.session(s["session"])
        self.assertEqual((row["pane_id"], row["status"]), (s["pane"], "running"))
        self.assertEqual([c[:2] for c in store.read(self.w.herdr)["calls"]].count(["workspace", "create"]), 1)
        self.assertEqual(len(self.w.agent(s["agent"])["prompts"]), 1)  # the brief only

    def test_the_resume_question_keeps_the_full_conversation(self):
        s = self.w.started(BRANCH)
        self.w.script(default={"start": {"dialog": RESUME_DIALOG}})
        self.w.restart()
        self.w.watch_ticks(3)
        agent = self.w.agent(s["agent"])
        self.assertEqual((agent["keys"], agent["status"], flag(agent["argv"], "--resume")), ([["down", "enter"]], "idle", agent["session"]))

    def test_a_resumed_screen_that_only_quotes_a_dialog_is_not_answered(self):
        """A resumed session shows its conversation again, which may name a dialog; a real one has no input box below."""
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        z = load_hw(self, Path(tmp.name))
        quoted = "⏺ The screen said: Resume full session as-is\n────\n❯ \n────\n  ⏵⏵ auto mode on (shift+tab to cycle)"
        for screen, found in ((RESUME_DIALOG, "resume question"), (quoted, None)):
            with patch.object(z.hwrunner, "read_screen", return_value=subprocess.CompletedProcess([], 0, screen, "")):
                self.assertEqual(getattr(z.start_dialog_on_screen("a"), "name", None), found, screen)

    def test_a_pane_in_another_folder_is_left_alone(self):
        """A pane id herdr gave to something else (the user's own shell) is never closed or typed into."""
        s = self.w.started(BRANCH)
        self.w.restart()
        with self.w.herdr_state() as state:
            state["panes"][s["pane"]]["cwd"] = str(self.w.root)
        self.w.watch_ticks(2)
        pane = self.w.pane(s["pane"])  # still there
        self.assertEqual(self.w.session(s["session"])["pane_id"], s["pane"])
        self.assertEqual((pane["agent"].get("bare"), pane.get("typed")), (True, None))  # nothing started, nothing typed


class PromptTests(LoopCase):
    def asked(self):
        """A worker that has asked Q1 and ended its turn, then came back bare from a restart."""
        s = self.w.started(BRANCH, turns=[ask("Red or blue?")])
        self.w.watch_once()
        self.w.ack_all()
        with self.w.herdr_state() as state:
            state["panes"][s["pane"]]["resume"] = None
        return s

    def test_prompt_and_relay_refuse_a_worker_not_yet_restarted(self):
        s = self.asked()
        self.w.restart()
        for command in (("relay", "Q1", "Blue."), ("prompt", s["session"], "Go on")):
            r = self.w.hw(*command, check=False)
            self.assertNotEqual(r.returncode, 0, command)
            self.assertIn(f"{s['session']} was brought back", r.stderr)
        self.assertEqual(len(self.w.agent(s["agent"])["prompts"]), 1)  # the brief only
        self.assertEqual(self.w.rows("SELECT status FROM questions"), [{"status": "open"}])
        self.assertEqual(self.w.rows("SELECT COUNT(*) AS n FROM sessions"), [{"n": 1}])

    def test_an_unread_answer_reaches_only_the_restarted_worker(self):
        s = self.asked()
        self.w.hw("q", "answer", "Q1", "Blue.")
        self.w.restart()
        self.w.script(default={})  # the fake counts turns anew: it would ask again
        self.w.watch_ticks(4)
        row = self.w.session(s["session"])
        self.assertNotEqual(row["pane_id"], s["pane"])
        self.assertEqual(self.w.agent(s["agent"])["prompts"], [GIVEN])


class StartTests(LoopCase):
    def test_start_restarts_and_names_them_in_one_line(self):
        first, second = self.w.started(BRANCH), self.w.started("task/other")
        (self.w.herdr / "herdr-refuses").write_text(f"agent start {second['agent']}\n")
        self.w.restart()
        lines = [line for line in self.w.start().stdout.splitlines() if "restart" in line]
        self.assertEqual(len(lines), 1, lines)
        self.assertRegex(lines[0], f"{first['session']} restarted with its kit.*{second['session']} NOT restarted: ")
        self.assertIn("--resume", self.w.agent(first["agent"])["argv"])
        self.assertIsNone(self.w.agent(second["agent"]))
        self.assertNotIn("restarted", self.w.start().stdout)

    def test_a_linked_worktree_without_a_profile_gets_no_start_or_manual(self):
        for args in ((), ("manual", "1"), ("1",)):
            self.assertEqual(session_start_output(self, True, *args)[1], "", args)

    def test_a_read_only_start_restarts_nothing(self):
        s = self.w.started(BRANCH)
        self.w.restart()
        out = self.w.start(self.w.coordinator("other")).stdout
        self.assertIn("NOT THE ACTIVE HERDWRIGHT", out)
        self.assertEqual(self.w.session(s["session"])["pane_id"], s["pane"])


if __name__ == "__main__":
    unittest.main()
