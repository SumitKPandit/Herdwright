import contextlib
import fcntl
import gc
import hashlib
import io
import json
import re
import os
import shlex
from datetime import datetime, timedelta
from pathlib import Path
import shutil
import signal
import sqlite3
import subprocess
import sys
import tempfile
import time
import types
import unittest
import warnings
from unittest.mock import patch

import _load  # (drops a worker session's HW_* variables: `start` refuses a worker)
import hwclaude


HOME = Path(__file__).resolve().parents[1]


# Processes that find no database and call `db()` at the same moment, for a number of rounds: each round forks four
# from one that has loaded bin/hw, holds them at a pipe until all are there, and prints what any of them raised.
CREATE_AT_ONCE = r"""
import os, sys, traceback, types
from pathlib import Path

program, root, rounds = sys.argv[1], Path(sys.argv[2]), int(sys.argv[3])
hw = types.ModuleType("hw")
hw.__file__ = program
exec(compile(Path(program).read_text(), program, "exec"), hw.__dict__)
for n in range(rounds):
    profile = root / f"round-{n}"
    profile.mkdir()
    (profile / "profile.md").write_text("# Throwaway test profile\n")
    hw.PROFILE_DIR, hw.DB_PATH = profile, profile / "db" / "hw.db"
    start, go = os.pipe()
    children = []
    for _ in range(4):
        if pid := os.fork():
            children.append(pid)
            continue
        os.close(go)
        os.read(start, 1)
        try:
            hw.db().close()
        except BaseException as e:
            print(f"round {n}: {type(e).__name__}: {e}", flush=True)
        os._exit(0)
    os.close(start)
    os.close(go)
    for pid in children:
        os.waitpid(pid, 0)
"""


class HwTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.z = types.ModuleType("hw")
        self.z.__file__ = str(HOME / "bin/hw")
        with patch.dict(os.environ, {"HW_PROFILE_DIR": str(self.root)}):
            exec(compile((HOME / "bin/hw").read_text(), self.z.__file__, "exec"), self.z.__dict__)
        (self.root / "profile.md").write_text("# Throwaway test profile\n")
        self.z.board_line = lambda: "board: (not started in tests)"  # test_hw_board starts it
        self.output = io.StringIO()
        self.enterContext(contextlib.redirect_stdout(self.output))
        self.enterContext(contextlib.redirect_stderr(self.output))
        _load.keep_warnings_out(self)

    def config(self, data):
        path = self.z.MODEL_CONFIG["claude"][0]
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data))

    def test_a_patch_on_the_loaded_hw_reaches_every_command_group(self):
        """bin/hw's parts share its one namespace, so a test patch by name reaches commands defined in any part."""

        class Reached(Exception):
            pass

        def reached(*a, **k):
            raise Reached

        commands = {"task": ["add", "x"], "session": ["set", "S1"], "merge": ["T1"], "watch": [], "ack": ["T1"], "close": ["S1"], "relay": ["S1", "x"]}
        with patch.object(self.z, "require_lock", reached):
            for name, args in commands.items():
                with self.subTest(command=name), self.assertRaises(Reached):
                    self.z.COMMANDS[name](args)

    def test_bin_hw_is_an_entry_point_with_small_parts(self):
        """Parallel work on bin/hw conflicts less when each command group is its own file (T449)."""
        self.assertLess(len((HOME / "bin/hw").read_text().splitlines()), 300)
        for part in sorted((HOME / "bin/lib/hw").glob("*.py")):
            with self.subTest(part=part.name):
                self.assertLess(len(part.read_text().splitlines()), 1000)

    def test_legacy_lock_identity(self):
        self.assertTrue(self.z.same_holder({"claude_session": "old"}, {"agent_session": "old"}))
        self.assertFalse(self.z.same_holder({"agent_session": "a", "pid": 1}, {"agent_session": "b", "pid": 1}))
        self.assertTrue(self.z.same_holder({"pid": 2}, {"pid": 2}))

    def pane(self, session=None, gone=False, fail=False, missing=False):
        """A fake `herdr pane get` answering for one pane (missing: no herdr binary)."""

        def fake(cmd, check=True, cwd=None):
            if missing:
                raise FileNotFoundError("herdr")
            if gone:
                return subprocess.CompletedProcess(cmd, 1, "", "pane_not_found")
            if fail:
                return subprocess.CompletedProcess(cmd, 127, "", "herdr: not found")
            pane = {"agent_session": {"value": session}} if session else {}
            return subprocess.CompletedProcess(cmd, 0, json.dumps({"result": {"pane": pane}}), "")

        return patch.object(self.z.hwrunner, "run", side_effect=fake)

    def test_me_takes_the_session_from_the_herdr_pane(self):
        env = {"CLAUDE_PID": "100", "CLAUDE_CODE_SESSION_ID": "helper", "HERDR_PANE_ID": "w1:p1"}
        with patch.dict(os.environ, env, clear=True):
            with self.pane("real"):
                self.assertEqual(self.z.me()["agent_session"], "real")
            with self.pane(None):  # pane without a recorded session: the env id is the fallback
                self.assertEqual(self.z.me()["agent_session"], "helper")
            with self.pane(fail=True):
                self.assertEqual(self.z.me()["agent_session"], "helper")
        with patch.dict(os.environ, {k: v for k, v in env.items() if k != "HERDR_PANE_ID"}, clear=True):
            self.assertEqual(self.z.me()["agent_session"], "helper")  # outside herdr: env only

    def test_holder_alive_trusts_the_pane_not_the_recorded_pid(self):
        holder = {"pane": "w1:p1", "agent_session": "real", "pid": 2**22 + 12345}  # a dead helper pid
        with self.pane("real"):
            self.assertTrue(self.z.holder_alive(holder))
        with self.pane("other"):
            self.assertFalse(self.z.holder_alive(holder))
        with self.pane(gone=True):
            self.assertFalse(self.z.holder_alive(holder | {"pid": os.getpid()}))  # only the pane can say so
        with self.pane(missing=True):  # no herdr binary: the pid decides, no traceback
            self.assertFalse(self.z.holder_alive(holder))
            self.assertTrue(self.z.holder_alive(holder | {"pid": os.getpid()}))
        with self.pane(None):  # no session to compare: the pid decides
            self.assertFalse(self.z.holder_alive(holder))
            self.assertTrue(self.z.holder_alive(holder | {"pid": os.getpid()}))

    def test_lock_survives_a_helper_session_id(self):
        env = {"CLAUDE_PID": str(os.getpid()), "CLAUDE_CODE_SESSION_ID": "helper", "HERDR_PANE_ID": "w1:p1"}
        with patch.dict(os.environ, env, clear=True), self.pane("real"):
            self.z.cmd_lock(["acquire"])
            self.assertEqual(self.z.read_lock()["agent_session"], "real")
            self.assertTrue(self.z.holds_lock())
            self.assertTrue(self.z.holder_alive(self.z.read_lock()))
        with patch.dict(os.environ, env | {"CLAUDE_CODE_SESSION_ID": "another-helper"}, clear=True), self.pane("real"):
            self.assertTrue(self.z.holds_lock())  # a different helper in the same pane is still me
        with patch.dict(os.environ, env | {"HERDR_PANE_ID": "w1:p2"}, clear=True), self.pane("someone-else"):
            self.assertFalse(self.z.holds_lock())  # another pane's session is not me, and is not healed
            self.assertFalse(self.z.holder_alive(self.z.read_lock() | {"pane": "w1:p2"}))

    def test_stale_helper_session_in_the_lock_is_healed(self):
        env = {"CLAUDE_PID": str(os.getpid()), "CLAUDE_CODE_SESSION_ID": "helper", "HERDR_PANE_ID": "w1:p1"}
        stale = {"pane": "w1:p1", "runtime": "claude", "agent_session": "old-helper", "pid": os.getpid()}
        self.z.LOCK_PATH.parent.mkdir(parents=True, exist_ok=True)
        self.z.LOCK_PATH.write_text(json.dumps(stale))
        with patch.dict(os.environ, env, clear=True), self.pane("real"):
            self.assertTrue(self.z.holds_lock())
            self.assertEqual(self.z.read_lock()["agent_session"], "real")
        self.z.LOCK_PATH.write_text(json.dumps(stale))
        with patch.dict(os.environ, env, clear=True), self.pane("real"), contextlib.redirect_stdout(io.StringIO()) as out:
            self.z.cmd_lock(["status"])
        self.assertTrue(json.loads(out.getvalue())["you_hold_it"])
        self.assertEqual(self.z.read_lock()["agent_session"], "real")

    def test_heal_copies_session_and_pid_and_drops_the_legacy_key(self):
        env = {"CLAUDE_PID": "4242", "CLAUDE_CODE_SESSION_ID": "helper", "HERDR_PANE_ID": "w1:p1"}
        legacy = {"pane": "w1:p1", "claude_session": "old", "pid": 1, "acquired_at": "t0"}
        self.z.LOCK_PATH.parent.mkdir(parents=True, exist_ok=True)
        self.z.LOCK_PATH.write_text(json.dumps(legacy))
        with patch.dict(os.environ, env, clear=True), self.pane("real"), contextlib.redirect_stderr(io.StringIO()):
            self.assertTrue(self.z.holds_lock())
        self.assertEqual(self.z.read_lock(), {"pane": "w1:p1", "agent_session": "real", "pid": 4242, "acquired_at": "t0"})
        self.assertFalse(self.z.LOCK_PATH.with_suffix(".tmp").exists())

    def test_healthy_lock_is_not_rewritten_or_announced(self):
        env = {"CLAUDE_PID": str(os.getpid()), "CLAUDE_CODE_SESSION_ID": "helper", "HERDR_PANE_ID": "w1:p1"}
        healthy = {"pane": "w1:p1", "runtime": "claude", "agent_session": "real", "pid": 1}
        self.z.LOCK_PATH.parent.mkdir(parents=True, exist_ok=True)
        self.z.LOCK_PATH.write_text(json.dumps(healthy))
        before = self.z.LOCK_PATH.read_text()
        with patch.dict(os.environ, env, clear=True), self.pane("real"), contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertTrue(self.z.holds_lock())
        self.assertEqual(self.z.LOCK_PATH.read_text(), before)
        self.assertEqual(err.getvalue(), "")

    def test_heal_never_writes_a_null_session(self):
        env = {"CLAUDE_PID": str(os.getpid()), "HERDR_PANE_ID": "w1:p1"}  # no env session id
        stale = {"pane": "w1:p1", "runtime": "claude", "agent_session": "old", "pid": os.getpid()}
        self.z.LOCK_PATH.parent.mkdir(parents=True, exist_ok=True)
        self.z.LOCK_PATH.write_text(json.dumps(stale))
        with patch.dict(os.environ, env, clear=True), self.pane(None):  # herdr records no session either
            self.z.holds_lock()
        self.assertEqual(self.z.read_lock()["agent_session"], "old")

    def test_heal_leaves_a_lock_that_changed_since_it_was_read(self):
        env = {"CLAUDE_PID": str(os.getpid()), "CLAUDE_CODE_SESSION_ID": "helper", "HERDR_PANE_ID": "w1:p1"}
        stale = {"pane": "w1:p1", "runtime": "claude", "agent_session": "old", "pid": 1}
        taken = {"pane": "w9:p9", "runtime": "claude", "agent_session": "taker", "pid": 2}
        self.z.LOCK_PATH.parent.mkdir(parents=True, exist_ok=True)
        self.z.LOCK_PATH.write_text(json.dumps(taken))  # a take-over landed after `stale` was read
        with patch.dict(os.environ, env, clear=True), self.pane("real"):
            self.assertEqual(self.z.heal_lock(stale, self.z.me()), stale)
        self.assertEqual(self.z.read_lock(), taken)

    def test_lock_is_not_healed_for_another_pane_or_session(self):
        env = {"CLAUDE_PID": str(os.getpid()), "CLAUDE_CODE_SESSION_ID": "helper", "HERDR_PANE_ID": "w1:p2"}
        other = {"pane": "w1:p1", "runtime": "claude", "agent_session": "theirs", "pid": os.getpid()}
        self.z.LOCK_PATH.parent.mkdir(parents=True, exist_ok=True)
        self.z.LOCK_PATH.write_text(json.dumps(other))
        with patch.dict(os.environ, env, clear=True), self.pane("real"):
            self.assertFalse(self.z.holds_lock())  # other pane
        with patch.dict(os.environ, env | {"HERDR_PANE_ID": "w1:p1"}, clear=True), self.pane(missing=True):
            self.assertFalse(self.z.holds_lock())  # pane session unknown: the env helper id is no proof
        self.assertEqual(self.z.read_lock()["agent_session"], "theirs")

    def hold_lock_without_a_pane(self, pid):
        """The lock as a coordinator outside herdr (a headless session) writes it: no pane."""
        self.z.LOCK_PATH.parent.mkdir(parents=True, exist_ok=True)
        self.z.LOCK_PATH.write_text(json.dumps({"pane": None, "agent_session": "theirs", "pid": pid}))

    def test_a_second_session_without_a_pane_is_read_only_while_the_holder_lives(self):
        self.hold_lock_without_a_pane(os.getpid())
        with patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": "mine", "CLAUDE_PID": str(os.getppid())}, clear=True):
            self.assertFalse(self.z.holds_lock())
            with self.assertRaises(SystemExit) as refused:
                self.z.cmd_lock(["acquire"])
        self.assertEqual(refused.exception.code, 2)
        self.assertEqual(self.z.read_lock()["agent_session"], "theirs")

    def test_a_lock_held_by_a_dead_pid_without_a_pane_is_taken(self):
        gone = subprocess.Popen(["true"])
        gone.wait()
        self.hold_lock_without_a_pane(gone.pid)
        with patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": "mine", "CLAUDE_PID": str(os.getpid())}, clear=True):
            self.z.cmd_lock(["acquire"])
            self.assertTrue(self.z.holds_lock())
        self.assertIn("cleared stale lock", self.output.getvalue())
        self.assertEqual(self.z.read_lock()["agent_session"], "mine")

    def test_schema_migrates_old_sessions(self):
        self.z.DB_PATH.parent.mkdir()
        conn = sqlite3.connect(self.z.DB_PATH)
        conn.execute("CREATE TABLE sessions (id INTEGER PRIMARY KEY)")
        conn.close()
        conn = self.z.db()
        self.addCleanup(conn.close)
        columns = {r["name"] for r in conn.execute("PRAGMA table_info(sessions)")}
        self.assertTrue({"model", "effort", "brief", "external"} <= columns)
        self.assertTrue({"hat", "verdict", "verdict_tree", "core_start"} <= columns)
        self.assertFalse({"employee", "origin", "verdict_sha"} & columns)  # a new DB has no column for a removed identity
        self.assertNotIn("token_cap", {r["name"] for r in conn.execute("PRAGMA table_info(tasks)")})  # nor for the removed cap
        self.z.db().close()  # migrating twice is harmless

    def test_token_index_uses_bin_hw_own_db_and_profile_paths(self):
        # bin/hw is exec'd in setUp with this tmp profile, but hwlib was imported earlier and stays bound to
        # the checkout's profile (which a fresh clone has no db under): token_index must use bin/hw's paths.
        self.z.db().close()  # this profile's db exists; the hwlib-bound checkout profile has none in a fresh clone
        bogus = self.root / "bogus-profile"
        with patch.object(self.z.hwlib, "DB_PATH", bogus / "db" / "hw.db"), patch.object(self.z.hwlib, "PROFILE_DIR", bogus):
            index = self.z.token_index(refresh=True)
        self.assertEqual(index["sessions"], {})
        self.assertTrue((self.z.PROFILE_DIR / ".cache" / "history" / "index.json").is_file())
        self.assertFalse(bogus.exists())

    def test_record_coordinator_uses_bin_hw_own_profile_path(self):
        bogus = self.root / "bogus-profile"
        with patch.object(self.z.hwlib, "DB_PATH", bogus / "db" / "hw.db"), patch.object(self.z.hwlib, "PROFILE_DIR", bogus):
            self.z.record_coordinator({"agent_session": "coord-1"})
        record = self.z.PROFILE_DIR / ".cache" / "history" / "coordinators.json"
        self.assertEqual([c["session"] for c in json.loads(record.read_text())], ["coord-1"])
        self.assertFalse(bogus.exists())

    def test_schema_renames_the_jira_column_to_ticket_and_keeps_its_rows(self):
        self.z.DB_PATH.parent.mkdir()
        conn = sqlite3.connect(self.z.DB_PATH)
        conn.execute(
            "CREATE TABLE tasks (id INTEGER PRIMARY KEY, title TEXT NOT NULL, jira TEXT, worktype TEXT, description TEXT, "
            "status TEXT NOT NULL DEFAULT 'intake', created_at TEXT NOT NULL, updated_at TEXT NOT NULL)"
        )
        conn.executemany(
            "INSERT INTO tasks(id,title,jira,worktype,status,created_at,updated_at) VALUES (?,?,?,'story','active','t0','t1')",
            [(1, "With a ticket", "ABC-7"), (2, "Without one", None)],
        )
        conn.commit()
        conn.close()
        conn = self.z.db()
        self.addCleanup(conn.close)
        columns = [r["name"] for r in conn.execute("PRAGMA table_info(tasks)")]
        self.assertIn("ticket", columns)
        self.assertNotIn("jira", columns)
        rows = [tuple(r) for r in conn.execute("SELECT id,title,ticket,worktype,status,created_at,updated_at FROM tasks ORDER BY id")]
        self.assertEqual(rows, [(1, "With a ticket", "ABC-7", "story", "active", "t0", "t1"), (2, "Without one", None, "story", "active", "t0", "t1")])
        self.z.db().close()  # migrating twice is harmless
        self.z.cmd_task(["list"])
        self.assertIn("ABC-7", self.output.getvalue())

    def test_task_add_and_set_store_the_ticket(self):
        with patch.object(self.z, "require_lock"):
            self.z.cmd_task(["add", "title=Add a label", "ticket=ABC-7"])
            self.z.cmd_task(["set", "T1", "ticket=ABC-8"])
            with self.assertRaises(SystemExit):
                self.z.cmd_task(["set", "T1", "jira=ABC-9"])
            with self.assertRaises(SystemExit):  # an unknown key is refused, never dropped: the task is not created
                self.z.cmd_task(["add", "title=Old key", "jira=ABC-9"])
        self.assertIn("cannot set 'jira' on a task", self.output.getvalue())
        conn = self.z.db()
        self.addCleanup(conn.close)
        self.assertEqual(conn.execute("SELECT ticket FROM tasks WHERE id=1").fetchone()["ticket"], "ABC-8")
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM tasks").fetchone()[0], 1)

    def test_a_task_is_not_added_with_a_status_nobody_knows(self):
        """`task add` took any `status=`; it is held to the states `task set` takes."""
        with patch.object(self.z, "require_lock"):
            self.z.cmd_task(["add", "title=Parked", "status=parked"])
            with self.assertRaises(SystemExit):
                self.z.cmd_task(["add", "title=Odd", "status=finished-ish"])
            self.assertIn("status must be one of", self.output.getvalue())
        conn = self.z.db()
        self.addCleanup(conn.close)
        self.assertEqual([r["title"] for r in conn.execute("SELECT title FROM tasks")], ["Parked"])

    def test_a_task_id_that_is_no_number_is_refused_in_words(self):
        """`hw plan approve repo=demo` (the task forgotten) and `hw task show foo` ended in a traceback."""
        with patch.object(self.z, "require_lock"):
            for command, args in (
                (self.z.cmd_task, ["show", "foo"]),
                (self.z.cmd_task, ["set", "Tx", "ticket=A-1"]),
                (self.z.cmd_task, ["show", "\uff11"]),  # a full-width 1 is a digit to `\d`
                (self.z.cmd_plan, ["approve", "repo=demo", "go"]),
                (self.z.cmd_plan, ["check", "foo"]),
                (self.z.cmd_log, ["foo", "note", "text"]),
                (self.z.cmd_spawn, ["foo", "repo=r"]),
            ):
                with self.assertRaises(SystemExit) as e:
                    command(args)
                self.assertEqual(e.exception.code, 1, args)
                self.assertIn("is not a task id: write T<number>", self.output.getvalue(), args)
                self.output.truncate(0)

    def test_hat_columns_default_to_none(self):
        conn = self.z.db()
        self.addCleanup(conn.close)
        conn.execute("INSERT INTO tasks (title, created_at, updated_at) VALUES ('t', 'now', 'now')")
        conn.execute(
            "INSERT INTO sessions (task_id, repo, base, branch, worktree, agent, created_at, updated_at) VALUES (1, 'r', 'b', 'br', 'w', 'a', 'now', 'now')"
        )
        row = conn.execute("SELECT hat, verdict, verdict_tree, core_start FROM sessions").fetchone()
        self.assertEqual(tuple(row), (None, None, None, None))

    def test_delayed_prompt_activity_does_not_resubmit_the_brief(self):
        for after in ({"agent_status": "working"}, {"agent_status": "done", "state_change_seq": 12}):
            with self.subTest(after=after):
                before = {"result": {"agent": {"state_change_seq": 10}}}
                with (
                    patch.object(self.z, "herdr_json", side_effect=[before, {"result": {"agent": after}}]),
                    patch.object(self.z.hwrunner, "run", return_value=subprocess.CompletedProcess([], 1, "", "agent_prompt_stalled")) as run,
                ):
                    self.assertEqual(self.z.prompt_worker("qa", "brief"), (True, ""))
                    run.assert_called_once()

    def fake_prompt(self, states, stalled=True):
        """prompt_worker against a fake herdr: `agent prompt` stalls (or succeeds), each later `agent get` returns the
        next of `states`, and Enter presses are counted. Returns (result, enter presses, queued wake events)."""
        calls = []

        def run(cmd, **kw):
            calls.append(cmd)
            if cmd[2] == "prompt":
                return subprocess.CompletedProcess(cmd, 1 if stalled else 0, "", "agent_prompt_stalled" if stalled else "")
            return subprocess.CompletedProcess(cmd, 0, "", "")

        gets = iter([{"state_change_seq": 10}, *states])
        get = lambda args: {"result": {"agent": next(gets, states[-1] if states else None)}}
        with patch.object(self.z.hwrunner, "run", side_effect=run), patch.object(self.z, "herdr_json", side_effect=get), patch.object(self.z.time, "sleep"):
            result = self.z.prompt_worker("qa", "brief")
        enters = [c for c in calls if c[2:] == ["send-keys", "qa", "enter"]]
        return result, len(enters), [e["text"] for e in self.z.queue_pending()]

    def test_prompt_picked_up_needs_no_action(self):
        result, enters, queued = self.fake_prompt([], stalled=False)
        self.assertEqual((result, enters, queued), ((True, ""), 0, []))

    def test_unsent_prompt_gets_one_enter(self):
        idle = {"agent_status": "idle", "state_change_seq": 10}
        result, enters, queued = self.fake_prompt([*[idle] * 40, {"agent_status": "working", "state_change_seq": 11}])
        self.assertEqual((result, enters, queued), ((True, ""), 1, []))

    def test_prompt_still_idle_after_enter_wakes_hw_without_retrying(self):
        idle = {"agent_status": "idle", "state_change_seq": 10}
        result, enters, queued = self.fake_prompt([idle])
        self.assertEqual((result[0], enters), (False, 1))
        self.assertEqual(len(queued), 1)
        self.assertIn("qa · prompt not picked up", queued[0])

    def test_prompt_failure_is_reported(self):
        with (
            patch.object(self.z, "herdr_json", return_value={"result": {"agent": {}}}),
            patch.object(self.z.hwrunner, "run", return_value=subprocess.CompletedProcess([], 1, "", "agent_blocked")),
        ):
            self.assertEqual(self.z.prompt_worker("qa", "brief"), (False, "agent_blocked"))

    def test_a_warning_during_a_test_stays_out_of_the_output_it_reads(self):
        with warnings.catch_warnings(), patch.object(sys, "__stderr__", io.StringIO()):
            warnings.simplefilter("always", ResourceWarning)
            sqlite3.connect(":memory:")  # dropped unclosed, as leaked connections are
            gc.collect()
        self.assertEqual(self.output.getvalue(), "")

    def session(self):
        conn = self.z.db()
        self.addCleanup(conn.close)
        conn.execute("INSERT INTO tasks(title,created_at,updated_at) VALUES ('QA','now','now')")
        conn.execute(
            "INSERT INTO sessions(task_id,repo,base,branch,worktree,agent,workspace_id,pane_id,"
            "brief,plan,created_at,updated_at) VALUES (1,'scratch','main','feature/qa',?,'qa','qa-ws','qa:p1',"
            "?,?,'2000-01-01 00:00','2000-01-01 00:00')",
            (str(self.root), str(self.root / "profile.md"), str(self.root / "briefs" / "T1-scratch-plan.md")),
        )
        conn.commit()
        return conn

    def ask(self, conn, text):
        """A worker's question old enough to be listed: a new one is held for two minutes."""
        self.z.add_question(conn, 1, 1, text)
        conn.execute("UPDATE questions SET asked_at='2026-10-27 09:00'")
        conn.commit()

    def test_closing_a_workspace_that_is_already_gone_succeeds(self):
        gone = subprocess.CompletedProcess([], 1, '{"error":{"code":"workspace_not_found"}}', "")
        with patch.object(self.z.hwrunner, "run", return_value=gone):
            self.z.close_workspace("w1")
        with patch.object(self.z.hwrunner, "run", return_value=subprocess.CompletedProcess([], 1, "", "server_unavailable")):
            with self.assertRaises(SystemExit):
                self.z.close_workspace("w1")

    def test_watch_reports_fast_turns_once_and_records_first_idle(self):
        self.session()
        agent = {"agent_status": "idle", "state_change_seq": 10}
        with (
            patch.object(self.z, "require_lock"),
            patch.object(self.z, "holds_lock", return_value=True),
            patch.object(self.z, "live_agents", return_value={"qa:p1": agent}),
            patch.object(self.z, "read_screen", return_value="HW:QUESTION\nWhich greeting?") as screen,
        ):
            self.z.cmd_watch(["--once", "0.01"])
            self.assertIn("at watch start", self.output.getvalue())
            self.z.cmd_ack(["--all"])  # handled; an un-acked event would be shown again
            self.output.truncate(0)
            self.output.seek(0)
            with patch.object(self.z.time, "sleep", side_effect=InterruptedError):
                with self.assertRaises(InterruptedError):
                    self.z.cmd_watch(["--once", "0.01"])
            self.assertEqual(self.output.getvalue(), "")
            agent["state_change_seq"] = 12
            screen.return_value = "HW:QUESTION\nWhich colour?"  # a repeated block would not be an event
            self.z.cmd_watch(["--once"])
            self.assertIn("qa", self.output.getvalue())

    def watch_a_turn_ending_mid_look(self, seq, seen):
        """One `watch --once` run, its earlier looks recorded in `seen` (the saved state), while S1 is idle at `seq`.
        The worker's whole turn (report, block, idle again two changes later) lands while the first look reads its
        screen, after that look took its state. Returns what the watcher printed."""
        self.session()
        self.remember(**seen)
        agent = {"agent_status": "idle", "state_change_seq": seq}
        block = "HW:QUESTION\n1. Red or blue?"

        def screen(*_):
            if agent["state_change_seq"] == seq:  # the turn happens once, during the first screen read
                _load.report(self.root, "needs-decision", "Red or blue?")
                agent["state_change_seq"] = seq + 2
            return block

        with (
            patch.object(self.z, "require_lock"),
            patch.object(self.z, "holds_lock", return_value=True),
            patch.object(self.z, "live_agents", side_effect=lambda: {"qa:p1": dict(agent)}),
            patch.object(self.z, "read_screen", side_effect=screen),
        ):
            self.z.cmd_watch(["--once", "0.01"])
        return self.output.getvalue()

    def test_a_first_turn_ending_mid_look_is_told_from_its_report(self):
        """T364: a look saw a just-started worker idle before its first prompt, and its whole first turn ran before the
        look read its screen: the question was recorded from the screen under the stale "→ idle"."""
        out = self.watch_a_turn_ending_mid_look(0, {})
        self.assertIn("S1 T1 qa · report: HW:QUESTION\nHW:QUESTION\nQ1: Red or blue?", out)
        self.assertNotIn("→ idle", out)
        self.assertEqual(out.count("Red or blue?"), 1)

    def test_a_later_turn_ending_mid_look_is_told_from_its_report(self):
        out = self.watch_a_turn_ending_mid_look(10, {"s1": {"state": {"state": "working", "sequence": 9}}, "watching": True})
        self.assertIn("S1 T1 qa · report: HW:QUESTION\nHW:QUESTION\nQ1: Red or blue?", out)
        self.assertNotIn("→ idle", out)
        self.assertEqual(out.count("Red or blue?"), 1)

    def test_watch_exits_when_lock_is_lost(self):
        with patch.object(self.z, "require_lock"), patch.object(self.z, "holds_lock", return_value=False), patch.object(self.z, "read_lock", return_value=None):
            with self.assertRaises(SystemExit) as error:
                self.z.cmd_watch(["--once"])
        self.assertEqual(error.exception.code, 3)
        self.assertIn("LOCK LOST", self.output.getvalue())

    def test_a_take_over_between_the_two_lock_checks_is_a_lost_lock(self):
        """The old session is told it lost the lock, not taken for a new session in its own pane."""
        reads = []

        def read(before, after):
            """The take-over lands after whichever of the loop's two checks comes first."""
            reads.append(1)
            return before if len(reads) == 1 else after

        def lock_holder(*_):
            return read("ours", "theirs") if started else started.append(1) or "ours"

        started = []
        with (
            patch.object(self.z, "require_lock"),
            patch.object(self.z, "read_lock", return_value=None),
            patch.object(self.z, "holds_lock", side_effect=lambda: read(True, False)),
            patch.object(self.z.hwlib, "lock_holder", side_effect=lock_holder),
            patch.object(self.z, "live_agents", return_value={}),
        ):
            with self.assertRaises(SystemExit):
                self.z.cmd_watch(["--once", "--kept", "0.01"])
        self.assertIn("LOCK LOST", self.output.getvalue())

    DONE_SCREEN = """⏺ Done with the work.

  HW:DONE
  Summary: Added the digest label
  Branch: story/abc-1-x  Commits: abc123
  PR: https://github.com/org/repo/pull/7  (draft)
  QA: playwright-cli on localhost, happy path and empty digest
  Follow-ups: none
  Learnings: run npm ci first
    then npm test
────────────────────────
❯ 
  ⏵⏵ accept edits on"""

    def test_a_block_ends_at_opencodes_chrome(self):
        """What `herdr agent read` showed of OpenCode v2.2.7 (2026-11-12) after a turn that ended in a question: without
        an end at its chrome the last item took the footer with it and was recorded as a second question."""
        screen = (
            "  ┃  Formatting test. Reply with exactly these four lines:\n  ┃  HW:QUESTION" + " " * 60 + "10,605 tokens\n"
            "  ┃  1. Not this one: it is the echo of a prompt\n  ┃\n\n     Noted.\n     HW:QUESTION\n\n"
            "     1. Red or blue? I recommend red.\n     2. Round or square corners?\n\n"
            "     Build · Claude Haiku 5.5 · 1.6s · 26.7 tok/s\n\n\n  ┃\n  ┃\n  ┃\n"
            "  ┃  Build auto · Claude Haiku 5.5 GitHub Copilot · low\n  ╹▀▀▀▀▀▀▀▀\n  /…/work  10.6K (1%) · $0.00  ctrl+p commands\n"
        )
        self.assertEqual(self.z.parse_block(screen)["items"], ["Red or blue? I recommend red.", "Round or square corners?"])
        done = self.z.parse_block("     HW:DONE\n     Summary: Added it\n     QA: ran it\n\n     Build · Some Model · 2m 13s\n  ┃\n")
        self.assertEqual(done["fields"], {"Summary": "Added it", "QA": "ran it"})

    def test_parse_block_kinds_and_chrome(self):
        b = self.z.parse_block(self.DONE_SCREEN)
        self.assertEqual(b["kind"], "DONE")
        self.assertEqual(b["fields"]["PR"], "https://github.com/org/repo/pull/7  (draft)")
        self.assertEqual(b["fields"]["Learnings"], "run npm ci first\nthen npm test")
        self.assertNotIn("accept edits", b["text"])
        q = self.z.parse_block("HW:QUESTION\n1. Which greeting?\n   Hello or Hi.\n2. Which colour?\n```\n")
        self.assertEqual(q["items"], ["Which greeting?\nHello or Hi.", "Which colour?"])
        self.assertEqual(self.z.parse_block("HW:BLOCKED\nNeed credentials")["items"], ["Need credentials"])
        self.assertIsNone(self.z.parse_block("no marker here, just prose mentioning HW:DONE inline"))
        self.assertIsNone(self.z.parse_block("HW:DONE\n" + "line\n" * 100))
        last = self.z.parse_block("HW:QUESTION\n1. old\n\nHW:DONE\nSummary: s\nQA: q")
        self.assertEqual(last["kind"], "DONE")

    def test_parse_block_keeps_a_block_that_starts_unnumbered_as_one_question(self):
        # Q1227 (T433): a plan to approve whose numbered steps were recorded as five more questions
        text = "(Engineering) Please approve the T432 plan.\n\nProblem. A message changed.\nSteps:\n1. Write tests.\n2. Fix chat.ts."
        self.assertEqual(self.z.parse_block(f"HW:QUESTION\n{text}\n```\n")["items"], [text])

    def test_record_block_done_sets_pr_status_and_flags_missing_qa(self):
        conn = self.session()
        conn.execute("UPDATE tasks SET status='active'")
        s = conn.execute("SELECT * FROM sessions").fetchone()
        text = self.z.record_block(conn, s, self.z.parse_block(self.DONE_SCREEN))
        self.assertIn("PR: https://github.com/org/repo/pull/7", text)
        self.assertNotIn("⚠", text)
        row = conn.execute("SELECT s.pr_url, s.status, t.status FROM sessions s JOIN tasks t ON t.id=s.task_id").fetchone()
        self.assertEqual(tuple(row), ("https://github.com/org/repo/pull/7", "finished", "pr_open"))
        conn.execute("UPDATE tasks SET status='active'")
        noqa = self.z.parse_block("HW:DONE\nSummary: s2\nPR: https://github.com/o/r/pull/8\nQA: none")
        self.assertIn("⚠", self.z.record_block(conn, s, noqa))
        self.assertEqual(conn.execute("SELECT status FROM tasks").fetchone()[0], "active")

    def test_record_block_done_keeps_learnings_as_an_event(self):
        conn = self.session()
        s = conn.execute("SELECT * FROM sessions").fetchone()
        done = self.z.parse_block("HW:DONE\nSummary: built\nPR: not raised\nQA: ran it\nLearnings: run make before the tests")
        for _ in range(2):  # the report's copy and the screen's
            self.assertIn("Learnings: run make before the tests", self.z.record_block(conn, s, done))
        learned = [r["text"] for r in conn.execute("SELECT text FROM events WHERE kind='learnings'")]
        self.assertEqual(learned, [f"S{s['id']}: run make before the tests"])
        for nothing in ("none", "-", "None."):
            self.z.record_block(conn, s, self.z.parse_block(f"HW:DONE\nSummary: again\nQA: ran it\nLearnings: {nothing}"))
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM events WHERE kind='learnings'").fetchone()[0], 1)

    def test_a_build_tasks_done_without_a_pr_keeps_the_task_open(self):
        conn = self.session()
        conn.execute("UPDATE tasks SET status='active'")
        s = conn.execute("SELECT * FROM sessions").fetchone()
        self.z.record_block(conn, s, self.z.parse_block("HW:DONE\nSummary: built\nPR: not raised\nQA: ran it"))
        self.assertEqual(conn.execute("SELECT status FROM tasks").fetchone()[0], "active")

    def test_record_block_done_ignores_a_non_pr_url_in_the_summary(self):
        conn = self.session()
        conn.execute("UPDATE tasks SET status='active'")
        s = conn.execute("SELECT * FROM sessions").fetchone()
        self.z.record_block(conn, s, self.z.parse_block("HW:DONE\nSummary: built it, notes at https://example.com/docs\nPR: not raised\nQA: ran it"))
        row = conn.execute("SELECT s.pr_url, t.status FROM sessions s JOIN tasks t ON t.id=s.task_id").fetchone()
        self.assertEqual(tuple(row), (None, "active"))

    def test_record_block_done_prefers_the_pr_field_over_a_url_in_the_summary(self):
        conn = self.session()
        conn.execute("UPDATE tasks SET status='active'")
        s = conn.execute("SELECT * FROM sessions").fetchone()
        self.z.record_block(
            conn, s, self.z.parse_block("HW:DONE\nSummary: opened https://github.com/o/r/pull/7\nPR: https://github.com/o/r/pull/8\nQA: ran it")
        )
        row = conn.execute("SELECT s.pr_url, t.status FROM sessions s JOIN tasks t ON t.id=s.task_id").fetchone()
        self.assertEqual(tuple(row), ("https://github.com/o/r/pull/8", "pr_open"))

    def test_record_block_done_registers_a_pr_url_named_only_in_the_summary(self):
        conn = self.session()
        conn.execute("UPDATE tasks SET status='active'")
        s = conn.execute("SELECT * FROM sessions").fetchone()
        text = self.z.record_block(conn, s, self.z.parse_block("HW:DONE\nSummary: opened https://github.com/o/r/pull/7\nQA: ran it"))
        self.assertIn("PR: https://github.com/o/r/pull/7", text)
        row = conn.execute("SELECT s.pr_url, s.status, t.status FROM sessions s JOIN tasks t ON t.id=s.task_id").fetchone()
        self.assertEqual(tuple(row), ("https://github.com/o/r/pull/7", "finished", "pr_open"))

    def test_record_block_done_registers_the_summary_pr_url_when_the_pr_field_has_none(self):
        conn = self.session()
        conn.execute("UPDATE tasks SET status='active'")
        s = conn.execute("SELECT * FROM sessions").fetchone()
        self.z.record_block(conn, s, self.z.parse_block("HW:DONE\nSummary: opened https://github.com/o/r/pull/9.\nPR: not raised\nQA: ran it"))
        row = conn.execute("SELECT s.pr_url, t.status FROM sessions s JOIN tasks t ON t.id=s.task_id").fetchone()
        self.assertEqual(tuple(row), ("https://github.com/o/r/pull/9", "pr_open"))

    def test_record_block_done_with_a_summary_pr_url_and_no_qa_registers_it_without_opening_the_task(self):
        conn = self.session()
        conn.execute("UPDATE tasks SET status='active'")
        s = conn.execute("SELECT * FROM sessions").fetchone()
        text = self.z.record_block(conn, s, self.z.parse_block("HW:DONE\nSummary: opened https://github.com/o/r/pull/10\nQA: none"))
        self.assertIn("PR: https://github.com/o/r/pull/10", text)
        self.assertIn("⚠", text)
        row = conn.execute("SELECT s.pr_url, t.status FROM sessions s JOIN tasks t ON t.id=s.task_id").fetchone()
        self.assertEqual(tuple(row), ("https://github.com/o/r/pull/10", "active"))

    def test_status_file_is_written_only_by_the_lock_holder(self):
        conn = self.session()
        self.ask(conn, "Post it?")
        with patch.object(self.z, "holds_lock", return_value=False), patch.object(self.z, "live_agents", return_value={}):
            with patch.object(self.z.hwrunner, "notify") as notify:
                self.z.cmd_status([])
                self.z.write_status(conn)
        self.assertFalse(self.z.STATUS_PATH.exists())
        notify.assert_not_called()
        with patch.object(self.z, "holds_lock", return_value=True), patch.object(self.z, "live_agents", return_value={}):
            self.z.cmd_status([])
        self.assertIn("### T1 · no-ticket · QA", self.z.STATUS_PATH.read_text())

    def test_start_digest_shows_only_a_questions_first_line(self):
        conn = self.session()
        self.ask(conn, "Approve the PR text?\nTitle: a long title\nBody: many lines")
        brief = "\n".join(self.z.render_brief(conn, live={}))
        self.assertIn("Approve the PR text?", brief)
        self.assertNotIn("Body: many lines", brief)

    def status_output(self, *args):
        self.output.truncate(0)
        self.output.seek(0)
        with patch.object(self.z, "holds_lock", return_value=False), patch.object(self.z, "live_agents", return_value={}):
            self.z.cmd_status(list(args))
        return self.output.getvalue()

    def test_status_prints_one_line_per_task_with_a_session_count(self):
        conn = self.session()
        conn.execute("UPDATE tasks SET status='active'")
        for _ in range(3):
            conn.execute(
                "INSERT INTO sessions(task_id,repo,base,branch,worktree,agent,status,created_at,updated_at) "
                "VALUES (1,'scratch','main','b','w','old','closed','now','now')"
            )
        self.z.log_event(conn, 1, "note", "spawned the build\nwith a second line")
        conn.commit()
        out = self.status_output()
        lines = [line for line in out.splitlines() if "T1 " in line]
        self.assertEqual(len(lines), 1, out)
        self.assertIn("1 running/0 finished/3 closed sessions", lines[0])
        self.assertIn("active", lines[0])
        self.assertIn("[note] spawned the build", lines[0])
        self.assertNotIn("with a second line", out)
        self.assertNotIn("S2", out)

    def test_status_counts_finished_sessions_apart_from_closed_ones(self):
        conn = self.session()
        conn.execute("UPDATE tasks SET status='active'")
        for status in ("finished", "closed"):
            conn.execute(
                "INSERT INTO sessions(task_id,repo,base,branch,worktree,agent,status,created_at,updated_at) "
                "VALUES (1,'scratch','main','b','w','old',?,'now','now')",
                (status,),
            )
        conn.commit()
        self.assertIn("1 running/1 finished/1 closed sessions", self.status_output())

    def test_status_counts_failed_sessions_apart_from_closed_ones(self):
        conn = self.session()
        conn.execute("UPDATE tasks SET status='active'")
        for status in ("failed", "closed"):
            conn.execute(
                "INSERT INTO sessions(task_id,repo,base,branch,worktree,agent,status,created_at,updated_at) "
                "VALUES (1,'scratch','main','b','w','old',?,'now','now')",
                (status,),
            )
        conn.commit()
        self.assertIn("1 running/0 finished/1 failed/1 closed sessions", self.status_output())

    def test_a_task_waiting_on_the_user_without_a_question_is_listed_as_waiting_on_you(self):
        conn = self.session()
        conn.execute("UPDATE tasks SET status='waiting_user'")
        conn.execute("UPDATE sessions SET status='waiting_user'")
        conn.commit()
        out = self.status_output()
        waiting = out.split("Waiting on you:", 1)[1].split("In progress:", 1)[0]
        self.assertIn("T1 waiting on you (", waiting)
        self.assertIn("T1 waiting_user - QA · waiting: your answer · ", out.split("In progress:", 1)[1].split("PR open:", 1)[0])

    def test_status_full_prints_the_whole_detail(self):
        conn = self.session()
        conn.execute("UPDATE tasks SET status='active'")
        conn.commit()
        out = self.status_output("--full")
        self.assertIn("### T1 · no-ticket · QA", out)
        self.assertIn("- S1 `qa` scratch", out)

    def test_status_shows_only_a_questions_first_line(self):
        conn = self.session()
        self.ask(conn, "Approve the PR text?\nTitle: a long title\nBody: many lines")
        out = self.status_output()
        self.assertIn("Q1", out)
        self.assertIn("Approve the PR text?", out)
        self.assertNotIn("Body: many lines", out)

    def test_q_list_shows_only_first_lines(self):
        conn = self.session()
        self.z.add_question(conn, 1, 1, "Approve the PR text?\nBody: many lines")
        conn.commit()
        self.output.truncate(0)
        self.z.cmd_q(["list"])
        out = self.output.getvalue()
        self.assertIn("Q1 T1 S1", out)
        self.assertIn("Approve the PR text?", out)
        self.assertNotIn("Body: many lines", out)

    def test_q_show_prints_the_whole_question(self):
        conn = self.session()
        self.z.add_question(conn, 1, 1, "Approve the PR text?\nBody: many lines")
        conn.commit()
        self.output.truncate(0)
        self.z.cmd_q(["show", "Q1"])
        self.assertIn("Approve the PR text?\nBody: many lines", self.output.getvalue())
        self.z.answer_question(conn, self.z.question(conn, "Q1"), "Yes, post it")
        conn.commit()
        self.z.cmd_q(["show", "1"])
        self.assertIn("Yes, post it", self.output.getvalue())

    # T434 Story 2: `bin/hw next` brings the oldest item, ready to paste into the conversation

    def next_item(self):
        self.output.truncate(0)
        self.output.seek(0)
        self.z.cmd_next([])
        return self.output.getvalue()

    def test_next_brings_the_oldest_question_as_a_block(self):
        conn = self.session()
        self.ask(conn, "Which log entry keeps one?\n* Keep it: a shown message never changes\n- Merge it: the old way")
        self.ask(conn, "A later question")
        self.assertEqual(
            self.next_item(),
            "1 of 2 · T1 · question\n\n```question Q1\nWhich log entry keeps one?\n* Keep it: a shown message never changes\n- Merge it: the old way\n```\n",
        )

    def next_plan(self, text):
        """`next` for T1's finished plan of `text`, awaiting approval with an open question."""
        conn = self.session()
        plan = self.root / "T1-plan.md"
        if text is not None:
            plan.write_text(text)
        conn.execute("UPDATE sessions SET hat='plan', status='closed', plan=?", (str(plan),))
        self.z.log_event(conn, 1, "finish", self.z.hwlib.finish_event_text(1, "plan"))
        self.ask(conn, "Keep or merge?")
        with patch.object(self.z, "plan_awaits_approval", lambda conn, tid: tid == 1):
            return plan, self.next_item()

    def test_next_brings_a_plan_with_its_open_questions_and_its_problem(self):
        plan, out = self.next_plan("# Fix it\n\n## Problem\nThe label is wrong.\nUsers see it.\n\n## Done when\n- fixed\n")
        self.assertEqual(
            out,
            f"1 of 1 · T1 · plan to approve: QA\n\n{plan}\n\nThe label is wrong.\nUsers see it.\n\n```question Q1\nKeep or merge?\n```\n",
        )

    def test_next_brings_a_plan_without_a_problem_section_by_its_path(self):
        plan, out = self.next_plan("# Fix it\n\n## Done when\n- fixed\n")
        self.assertEqual(out, f"1 of 1 · T1 · plan to approve: QA\n\n{plan}\n\n```question Q1\nKeep or merge?\n```\n")

    def test_next_brings_a_plan_whose_file_is_gone_by_its_path(self):
        plan, out = self.next_plan(None)
        self.assertIn(f"plan to approve: QA\n\n{plan}\n\n```question Q1\n", out)

    def test_next_brings_a_pr_with_its_link(self):
        conn = self.session()
        conn.execute("UPDATE tasks SET status='pr_open'")
        conn.execute("UPDATE sessions SET pr_url='https://github.com/o/r/pull/7'")
        conn.commit()
        self.assertEqual(self.next_item(), "1 of 1 · T1 · ready for review: QA\n\nhttps://github.com/o/r/pull/7\n")

    def test_next_says_when_nothing_needs_you(self):
        self.session()
        self.assertEqual(self.next_item(), "Nothing needs you.\n")

    def test_task_show_prints_no_json(self):
        conn = self.session()
        self.z.add_question(conn, 1, 1, "Which greeting?\nsecond line")
        conn.execute("UPDATE sessions SET hat='qa', verdict='clean'")
        conn.commit()
        self.output.truncate(0)
        self.z.cmd_task(["show", "1"])
        out = self.output.getvalue()
        self.assertNotIn('{"', out)
        self.assertNotIn('"id":', out)
        self.assertIn("T1", out)
        self.assertIn("QA", out)
        self.assertIn("- S1 `qa` scratch", out)
        self.assertIn(" · hat qa · verdict clean", out)
        self.assertIn("Q1 [open] Which greeting? …", out)
        self.assertNotIn("second line", out.split("events:")[0])  # the question's whole text: `q show`

    def done_without_pr(self, conn):
        s = conn.execute("SELECT * FROM sessions").fetchone()
        return self.z.record_block(conn, s, self.z.parse_block("HW:DONE\nSummary: reported\nPR: not raised\nQA: n/a"))

    def test_an_analyst_tasks_done_closes_the_task(self):
        conn = self.session()
        conn.execute("UPDATE tasks SET status='active'")
        conn.execute("UPDATE sessions SET hat='analyst'")
        self.done_without_pr(conn)
        self.assertEqual(conn.execute("SELECT status FROM tasks").fetchone()[0], "done")
        self.assertEqual(conn.execute("SELECT text FROM events WHERE kind='close'").fetchone()[0], "closed on S1's DONE")

    def test_a_review_tasks_done_closes_the_task(self):
        conn = self.session()
        conn.execute("UPDATE tasks SET status='active', worktype='review'")
        conn.execute("UPDATE sessions SET hat='build'")
        self.done_without_pr(conn)
        self.assertEqual(conn.execute("SELECT status FROM tasks").fetchone()[0], "done")

    def test_an_analyst_or_review_done_with_an_open_question_keeps_the_task_open(self):
        conn = self.session()
        for worktype, hat in ((None, "analyst"), ("review", "build")):
            with self.subTest(worktype=worktype, hat=hat):
                conn.execute("DELETE FROM questions")
                conn.execute("UPDATE tasks SET status='active', worktype=?", (worktype,))
                conn.execute("UPDATE sessions SET hat=?, status='running'", (hat,))
                self.z.add_question(conn, 1, None, "Post this review draft?")
                self.done_without_pr(conn)
                self.assertNotEqual(conn.execute("SELECT status FROM tasks").fetchone()[0], "done")

    def test_an_analyst_done_with_an_unticked_plan_step_keeps_the_task_open(self):
        conn = self.session()
        conn.execute("UPDATE tasks SET status='active'")
        conn.execute("UPDATE sessions SET hat='analyst'")
        (self.root / "briefs").mkdir(exist_ok=True)
        (self.root / "briefs" / "T1-scratch-plan.md").write_text("## Steps\n- [x] 1. Read — done when read. ~5m\n- [ ] 2. Report — done when reported. ~5m\n")
        self.assertIn("incomplete plan", self.done_without_pr(conn))
        self.assertEqual(conn.execute("SELECT status FROM tasks").fetchone()[0], "active")

    def test_an_analyst_task_with_another_session_at_work_stays_open(self):
        conn = self.session()
        conn.execute("UPDATE tasks SET status='active'")
        conn.execute("UPDATE sessions SET hat='analyst'")
        conn.execute(
            "INSERT INTO sessions(task_id,repo,base,branch,worktree,agent,hat,status,created_at,updated_at) "
            "VALUES (1,'other','main','b','/x','qa2','analyst','running','now','now')"
        )
        self.done_without_pr(conn)
        self.assertEqual(conn.execute("SELECT status FROM tasks").fetchone()[0], "active")

    def test_a_cancelled_analyst_task_stays_cancelled_after_a_late_done(self):
        conn = self.session()
        conn.execute("UPDATE tasks SET status='cancelled'")
        conn.execute("UPDATE sessions SET hat='analyst'")
        self.assertNotIn("closed", self.done_without_pr(conn))
        self.assertEqual(conn.execute("SELECT status FROM tasks").fetchone()[0], "cancelled")
        self.assertIsNone(conn.execute("SELECT 1 FROM events WHERE kind='close'").fetchone())

    def test_a_closed_analyst_task_is_not_listed_in_progress(self):
        conn = self.session()
        conn.execute("UPDATE tasks SET status='active'")
        conn.execute("UPDATE sessions SET hat='analyst'")
        self.done_without_pr(conn)
        conn.commit()
        out = self.status_output()
        in_progress = out.split("In progress", 1)[1].split("PR open", 1)[0]
        self.assertNotIn("T1", in_progress)
        self.assertIn("T1", out.split("Recently finished", 1)[1])

    def test_record_block_questions_are_recorded_once(self):
        conn = self.session()
        s = conn.execute("SELECT * FROM sessions").fetchone()
        block = self.z.parse_block("HW:QUESTION\n1. Which greeting?\n2. Which colour?")
        self.assertIn("Q1: Which greeting?", self.z.record_block(conn, s, block))
        self.assertIsNone(self.z.record_block(conn, s, block))  # both still open: nothing new for anybody
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM questions").fetchone()[0], 2)
        self.assertEqual(conn.execute("SELECT status FROM sessions").fetchone()[0], "waiting_user")

    def test_a_question_that_is_still_open_and_asked_again_in_the_same_words_is_no_new_question(self):
        """A waiting worker ended later turns with its question again, and each repeat became a
        question and a turn of the coordinator. The same words, whatever their case, spacing and last mark, are the
        same question; other words are a new one, because only a reader can tell they mean the same."""
        conn = self.session()
        s = conn.execute("SELECT * FROM sessions").fetchone()
        self.assertIn("Q1: Which greeting?", self.z.record_block(conn, s, self.z.parse_block("HW:QUESTION\n1. Which greeting?")))
        for repeat in ("Which greeting?", "which  greeting", "Which greeting?!", " WHICH GREETING. "):
            block = {"kind": "QUESTION", "items": [repeat], "fields": {}, "text": repeat}
            self.assertTrue(self.z.block_known(conn, s, block), repeat)
            self.assertIsNone(self.z.record_block(conn, s, block), repeat)
        mixed = self.z.record_block(conn, s, self.z.parse_block("HW:QUESTION\n1. which greeting\n2. Which greeting, hello or hi?"))
        self.assertEqual(mixed, "HW:QUESTION\nQ2: Which greeting, hello or hi?")
        self.assertEqual([r["question"] for r in conn.execute("SELECT question FROM questions")], ["Which greeting?", "Which greeting, hello or hi?"])
        blocked = {"kind": "BLOCKED", "items": ["Which greeting?"], "fields": {}, "text": "Which greeting?"}
        self.assertEqual(self.z.record_block(conn, s, blocked), "HW:BLOCKED\nQ3: BLOCKED: Which greeting?")  # a blocker is not the question
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM events WHERE kind='question'").fetchone()[0], 3)
        for blank in ("", "  ", "?"):  # no words: nothing was asked before
            self.assertIsNone(self.z.asked_before(conn, s["id"], blank))

    def settle(self, screen, alerts, **kw):
        conn = self.session() if not hasattr(self, "_conn") else self._conn
        self._conn = conn
        s = conn.execute("SELECT * FROM sessions").fetchone()
        with patch.object(self.z, "read_screen", return_value=screen):
            return self.z.settle_turn(conn, s, screen, alerts, "S1 T1 qa → idle", 5, screen, self.z.turn_text(s)), s

    def test_settle_turn_surfaces_a_new_block_once_then_treats_it_as_a_lapse(self):
        alerts = {}
        line, s = self.settle(self.DONE_SCREEN, alerts)
        self.assertIn("HW:DONE", line)
        line, _ = self.settle(self.DONE_SCREEN, alerts)  # same block, still idle: nothing new
        self.assertIsNone(line)
        self.assertIn("lapse", alerts[s["id"]])

    def test_protocol_lapse_nudges_once_and_wakes_on_repeat(self):
        conn = self.session()
        s = conn.execute("SELECT * FROM sessions").fetchone()
        alerts = {1: {"lapse": {"seq": 5, "since": 0}}}
        with patch.object(self.z.hwrunner, "run") as run:
            self.assertEqual(self.z.lapse_tick(s, "idle", 5, alerts)[0], "nudge")
            self.assertIn("HW:QUESTION", run.call_args.args[0][-1])
            self.assertIsNone(self.z.lapse_tick(s, "idle", 5, alerts))  # lapse consumed
            alerts[1]["lapse"] = {"seq": 6, "since": 0}
            self.assertEqual(self.z.lapse_tick(s, "idle", 6, alerts)[0], "wake")
            run.assert_called_once()  # no second nudge
        alerts[1]["lapse"] = {"seq": 7, "since": 0}
        self.assertIsNone(self.z.lapse_tick(s, "working", 7, alerts))  # woke up on its own
        alerts[1]["lapse"] = {"seq": 7, "since": 10**12}
        self.assertIsNone(self.z.lapse_tick(s, "idle", 7, alerts))  # still inside the grace period

    def test_watch_records_the_block_and_puts_it_in_the_event(self):
        conn = self.session()
        agent = {"agent_status": "idle", "state_change_seq": 10}
        with (
            patch.object(self.z, "require_lock"),
            patch.object(self.z, "holds_lock", return_value=True),
            patch.object(self.z, "live_agents", return_value={"qa:p1": agent}),
            patch.object(self.z, "read_screen", return_value=self.DONE_SCREEN),
        ):
            self.z.cmd_watch(["--once", "0.01"])
        out = self.output.getvalue()
        self.assertIn("HW:DONE · Added the digest label", out)
        self.assertEqual(conn.execute("SELECT pr_url FROM sessions").fetchone()[0], "https://github.com/org/repo/pull/7")

    def test_brief_status_is_bounded_and_start_prints_a_digest(self):
        conn = self.session()
        for i in range(20):
            conn.execute("INSERT INTO questions(task_id,session_id,question,asked_at) VALUES (1,1,?,'2026-10-27 09:00')", (f"q{i}",))
        for i in range(19):
            conn.execute("INSERT INTO tasks(title,status,created_at,updated_at) VALUES (?,'intake','now','now')", (f"t{i}",))
        conn.commit()
        brief = "\n".join(self.z.render_brief(conn, live={"qa:p1": {"agent_status": "idle"}}))
        self.assertIn("8 more omitted", brief)  # 20 tasks not started, 12 named
        self.assertIn("Q20 q19", brief)  # a question is never cut (T541)
        self.assertIn("S1 T1 qa running/idle", brief)
        commands, real_run = [], self.z.run
        with (
            patch.object(self.z, "cmd_lock"),
            patch.object(self.z, "holds_lock", return_value=True),
            patch.object(self.z, "live_agents", return_value={}),
            patch.object(self.z, "watcher_alive", return_value=None),
            patch.object(self.z, "script_findings", return_value=[]),
            patch.object(self.z, "run", side_effect=lambda cmd, *a, **k: commands.append(cmd) or real_run(cmd, *a, **k)),
        ):
            self.output.truncate(0)
            self.z.cmd_start([])
        self.assertIn("watcher: NOT RUNNING", self.output.getvalue())
        started = " ".join(" ".join(map(str, cmd)) for cmd in commands)
        for script in ("hw-crew", "hw-core-sync", "hw-guard"):  # real ones would read the user's own profile (T357)
            self.assertNotIn(f"bin/{script}", started)

    def start_digest(self, settings):
        self.enterContext(
            patch.object(self.z.hwlib, "PROFILE_DIR", self.root)
        )  # the cached hwlib module keeps the checkout's profile path (AssignCase patches it the same way)
        (self.root / "config").mkdir(exist_ok=True)
        (self.root / "config" / "settings.json").write_text(json.dumps(settings))
        real_run = self.z.run
        with (
            patch.object(self.z, "cmd_lock"),
            patch.object(self.z, "holds_lock", return_value=True),
            patch.object(self.z, "live_agents", return_value={}),
            patch.object(self.z, "watcher_alive", return_value=None),
            patch.object(self.z, "script_findings", return_value=[]),
            patch.object(self.z, "run", side_effect=lambda cmd, *a, **k: real_run(cmd, *a, **k)),
        ):
            self.output.seek(0)
            self.output.truncate(0)
            self.z.cmd_start([])
        return self.output.getvalue()

    def test_start_warns_when_worker_deny_tools_is_missing_from_an_upgraded_profile(self):
        self.session()  # a profile from before the rename: settings with no worker key at all
        out = self.start_digest({})
        self.assertIn("worker.deny_tools", out)
        self.assertIn("profile.template/config/settings.json", out)
        out = self.start_digest({"worker": {"deny_tools": ["tracker_createIssue"]}})
        self.assertNotIn("worker.deny_tools", out)  # the key is set: start stays silent about it

    def test_the_deny_tools_warning_says_what_workers_are_still_denied(self):
        self.session()
        out = self.start_digest({})
        self.assertNotIn('"deny": []', out)  # the list is never empty: core turns built-in tools off (hwclaude.TOOLS_OFF)
        self.assertIn("denied only the built-in tools Herdwright turns off", out)

    def test_start_warns_when_worker_deny_tools_is_empty(self):
        self.session()
        out = self.start_digest({"worker": {"deny_tools": []}})
        self.assertIn("worker.deny_tools", out)
        self.assertIn("profile.template/config/settings.json", out)

    def test_start_warns_when_worker_is_malformed(self):
        self.session()
        for worker in ("oops", 42, ["tracker_createIssue"]):
            with self.subTest(worker=worker):
                out = self.start_digest({"worker": worker})
                self.assertIn("worker.deny_tools", out)
                self.assertIn("profile.template/config/settings.json", out)

    def test_start_warns_when_worker_deny_tools_is_not_a_list(self):
        self.session()
        for deny_tools in ("tracker_createIssue", {"tracker_createIssue": True}, 42):
            with self.subTest(deny_tools=deny_tools):
                out = self.start_digest({"worker": {"deny_tools": deny_tools}})
                self.assertIn("worker.deny_tools", out)
                self.assertIn("profile.template/config/settings.json", out)

    def test_second_watcher_is_refused(self):
        with (
            patch.object(self.z, "require_lock"),
            patch.object(self.z, "claim_watcher", return_value=False),
            patch.object(self.z, "watcher_alive", return_value=999),
        ):
            with self.assertRaises(SystemExit) as e:
                self.z.cmd_watch(["--once"])
        self.assertEqual(e.exception.code, 4)
        self.assertIn("WATCH_ALREADY_RUNNING", self.output.getvalue())

    def test_brief_scaffold_and_spawn_refuses_placeholders(self):
        conn = self.session()
        conn.execute("UPDATE tasks SET ticket='ABC-9', description='Add a label'")
        conn.commit()
        (self.root / "config").mkdir(exist_ok=True)
        (self.root / "config" / "projects.json").write_text(
            json.dumps({"worktree_root": str(self.root / "wt"), "repos": {"r": {"path": str(self.root / "r"), "role": "backend"}}})
        )
        notes = self.root / "knowledge" / "repos"
        notes.mkdir(parents=True)
        (notes / "r.md").write_text("# r\n## Setup\nnpm ci\n## History\nold stuff\n## Test logins\nadmin / from vault\n")
        self.z.cmd_brief(["T1", "repo=r", "base=main", "branch=story/abc-9-label"])
        brief = (self.root / "briefs" / "T1-r.md").read_text()
        self.assertIn("ABC-9", brief)
        self.assertIn("admin / from vault", brief)
        self.assertNotIn("old stuff", brief)
        self.assertNotIn("{{", brief)
        self.assertIn("Add a label", brief)
        with patch.object(self.z, "require_lock"):
            with self.assertRaises(SystemExit):
                self.z.cmd_brief(["T1", "repo=r", "base=main", "branch=b"])  # exists, no force
            with self.assertRaises(SystemExit):
                self.z.cmd_spawn(["T1", "repo=r", "base=main", "branch=b", f"brief={self.root / 'briefs' / 'T1-r.md'}"])
        self.assertIn("unfilled placeholder", self.output.getvalue())

    def test_the_brief_claims_no_push_or_pr_of_its_own_the_delivery_is_worded_from_the_users_rules(self):
        self.session()
        (self.root / "config").mkdir(exist_ok=True)
        (self.root / "config" / "projects.json").write_text(
            json.dumps({"worktree_root": str(self.root / "wt"), "repos": {"r": {"path": str(self.root / "r"), "role": "backend"}}})
        )
        self.z.cmd_brief(["T1", "repo=r", "base=main", "branch=b"])
        done = (self.root / "briefs" / "T1-r.md").read_text().split("## Definition of done")[1]
        delivery = next(line for line in done.splitlines() if line.startswith("- QA done"))
        self.assertNotIn("PR raised", self.z.FILL.sub("", delivery))  # only the model's words from the rules may say so
        self.assertRegex(delivery, r"<FILL: how the work is delivered, in the words of the user's rules")

    def test_close_appends_to_the_spend_ledger_and_status_shows_spend_against_plan(self):
        conn = self.session()
        s = conn.execute("SELECT * FROM sessions").fetchone()
        (self.root / "briefs").mkdir(exist_ok=True)
        (self.root / "briefs" / "T1-scratch-plan.md").write_text("- [x] a\n- [x] b\n- [ ] c\n")
        usage = {"output": 400_000, "input": 10, "cache_read": 5, "cache_write": 7}
        with patch.object(self.z, "session_tokens", return_value=usage):
            self.z.record_spend(conn, s)
            rows = self.z.spend_rows(conn)
            self.assertEqual((rows[0]["session"], rows[0]["plan_done"], rows[0]["plan_total"]), (1, 2, 3))
            self.assertEqual(rows[0]["tokens"]["output"], 400_000)
            status = self.z.render_status(conn, live={})
        self.assertIn("spend (closed sessions): 0.40M output tokens", status)
        self.assertIn("plan 2/3 steps", status)
        (self.root / "briefs" / "T1-scratch-plan.md").write_text("- [x] a\n- [x] b\n- [ ] Raise the PR\n")
        status = self.z.render_status(conn, live={})
        self.assertIn("2/2 steps done (+1 awaiting merge/PR)", status)
        (self.root / "briefs" / "T1-scratch-plan.md").write_text("- [x] a\n- [x] b\n- [ ] c\n")
        self.assertIn("200k output tokens per step", status)
        conn.execute("UPDATE sessions SET external=1")
        self.z.record_spend(conn, conn.execute("SELECT * FROM sessions").fetchone())
        self.assertEqual(len(self.z.spend_rows(conn)), 1)  # external sessions aren't ours to account

    def close_again(self, *outputs):
        """S1 recorded once per output figure (None: unreadable), as a repeat close does; returns STATUS.md's text."""
        conn = self.session()
        s = conn.execute("SELECT * FROM sessions").fetchone()
        for output in outputs:
            usage = None if output is None else {"output": output, "input": 1, "cache_read": 0, "cache_write": 0}
            with patch.object(self.z, "session_tokens", return_value=usage):
                self.z.record_spend(conn, s)
        return self.z.render_status(conn, live={})

    def test_a_session_closed_twice_is_counted_once_with_the_later_figures(self):
        self.assertIn("spend (closed sessions): 0.50M output tokens", self.close_again(400_000, 500_000))

    def test_a_repeat_close_never_lowers_a_sessions_tokens(self):
        self.assertIn("spend (closed sessions): 0.40M output tokens", self.close_again(400_000, 100_000, None))

    def hook(self, mode, data=None, lock=True, tracked=True, watcher=None, watch=None):
        """Run `hw hook <mode>`; returns the exit code (0 when it simply returns)."""
        with (
            patch.object(self.z, "hook_input", return_value=data or {}),
            patch.object(self.z, "holds_lock", return_value=lock),
            patch.object(self.z, "has_tracked_work", **({"side_effect": tracked} if isinstance(tracked, list) else {"return_value": tracked})),
            patch.object(self.z, "watcher_alive", return_value=watcher),
            patch.object(self.z, "wait_for_events", side_effect=watch or (lambda: False)) as waited,
            patch.object(self.z, "GUARD_WAIT", 0),
            patch.object(self.z, "ARM_MIN_SECONDS", 0),
        ):
            try:
                self.z.cmd_hook([mode])
            except SystemExit as e:
                return e.code, waited
            return 0, waited

    def test_stop_guard_blocks_a_blind_turn_end_once(self):
        self.assertEqual(self.hook("stop-guard")[0], 2)
        self.assertIn("no watcher is running", self.output.getvalue())
        self.assertEqual(self.hook("stop-guard", data={"stop_hook_active": True})[0], 0)  # never loops
        self.assertEqual(self.hook("stop-guard", watcher=123)[0], 0)
        self.z.ARM_STAMP_PATH.parent.mkdir(parents=True, exist_ok=True)
        self.z.ARM_STAMP_PATH.touch()  # arm just ran (and woke Herdwright with an event): nothing to block
        self.assertEqual(self.hook("stop-guard")[0], 0)
        os.utime(self.z.ARM_STAMP_PATH, (1, 1))  # an old stamp doesn't count
        self.assertEqual(self.hook("stop-guard")[0], 2)
        self.assertEqual(self.hook("stop-guard", lock=False)[0], 0)  # read-only sessions are untouched
        self.assertEqual(self.hook("stop-guard", tracked=False)[0], 0)

    def test_arm_hook_wakes_only_on_events_and_only_when_it_may(self):
        code, waited = self.hook("arm", watch=lambda: True)
        self.assertEqual(code, 2)
        waited.assert_called_once_with()
        self.assertEqual(self.hook("arm", watch=lambda: False)[0], 0)  # went idle, or another one waits: no wake
        for kw in ({"lock": False}, {"tracked": False}):
            code, waited = self.hook("arm", **kw)
            self.assertEqual(code, 0)
            waited.assert_not_called()
        with patch.object(self.z, "holds_lock", return_value=False):  # the lock is lost while it waits: tell Herdwright
            self.assertTrue(self.z.wait_for_events())
        self.assertIn("LOCK LOST", self.output.getvalue())

    # an event is shown again by Herdwright's turns, not at a watcher's start or by a timer

    def stop(self, **kw):
        """The Stop hooks of a turn's end, as Claude Code runs them: returns arm's exit code."""
        self.hook("stop-guard", **kw)
        return self.hook("arm", **kw)[0]

    def stop_with_the_real_watcher(self):
        """A Stop whose arm hook really waits (no work tracked any more once it does, so it leaves at once): where an
        earlier version showed un-acked events again, at the watcher's start."""
        real = self.z.wait_for_events
        with patch.object(self.z.time, "sleep"):
            return self.hook("arm", watch=real, tracked=[True] + [False] * 5)[0]

    def shown_again(self):
        return re.findall(r"\[E(\d+)\] \(again", self.output.getvalue())

    def acked(self):
        with contextlib.closing(self.z.db()) as conn:
            return [r[0] for r in conn.execute("SELECT id FROM wake_events WHERE acked=1 ORDER BY id")]

    def turns(self):
        """(turns of Herdwright counted, whether one is running)."""
        with contextlib.closing(self.z.db()) as conn:
            q = json.loads(conn.execute("SELECT value FROM watch_memory WHERE key='turns'").fetchone()[0])
        return q["turn"], q["running"]

    def remember(self, **memory):
        """Seed what the watcher remembers, as its earlier looks would have left it (`s1`: session 1's entry)."""
        with contextlib.closing(self.z.db()) as conn:
            for key, value in memory.items():
                conn.execute("INSERT OR REPLACE INTO watch_memory VALUES (?,?)", (key.removeprefix("s"), json.dumps(value)))
            conn.commit()

    def test_an_event_is_retired_when_the_turn_it_was_shown_to_ends(self):
        self.z.queue_end_turn()
        self.z.queue_add(["S1 asks"])  # the Stop hook's watcher wakes the idle Herdwright with it
        self.assertEqual(self.stop(), 0)  # the turn it started ends: nothing to show again
        self.assertEqual((self.acked(), self.shown_again()), ([1], []))
        self.assertEqual(self.z.queue_pending(), [])

    def test_an_event_delivered_mid_turn_is_retired_only_after_the_turn_that_read_it(self):
        self.hook("turn-start")  # the user's prompt starts a turn
        self.z.queue_add(["S1 asks"])  # a background watcher reports mid-turn
        self.assertEqual(self.stop(), 0)  # the running turn ends: Herdwright has not read it yet
        self.assertEqual(self.acked(), [])
        self.hook("turn-start")
        self.assertEqual(self.stop(), 0)  # the turn that read it ends
        self.assertEqual((self.acked(), self.shown_again()), ([1], []))

    def test_a_stop_guard_that_blocks_lets_the_coordinator_arm_the_watcher_once(self):
        self.assertFalse(self.z.hwlib.stop_guard_asked_path(self.z.PROFILE_DIR).exists())
        self.assertEqual(self.hook("stop-guard")[0], 2)
        self.assertTrue(self.z.hwlib.stop_guard_asked_path(self.z.PROFILE_DIR).exists())  # read by bin/hw-pretool
        self.assertEqual(self.hook("stop-guard", watcher=123)[0], 0)
        self.assertTrue(self.z.hwlib.stop_guard_asked_path(self.z.PROFILE_DIR).exists())  # a guard that does not block leaves it as it was

    def test_an_event_delivered_mid_turn_and_acked_in_the_next_turn_is_never_shown_again(self):
        """The two real cases: delivered while a turn ran, acked in the next one, any delay."""
        self.hook("turn-start")  # the user's prompt starts a turn
        self.z.queue_add(["S2 T1 qa-t1 · status file: HW:DONE"])  # a background watcher reports mid-turn
        self.assertEqual(self.stop_with_the_real_watcher(), 0)  # the running turn ends: Herdwright has not read it yet
        self.assertEqual(self.shown_again(), [])
        self.hook("turn-start")
        with patch.object(self.z, "require_lock"):
            self.z.cmd_ack(["E1"])
        for _ in range(3):
            self.assertEqual(self.stop_with_the_real_watcher(), 0)
            self.hook("turn-start")
        self.assertEqual(self.shown_again(), [])

    def test_the_events_a_full_turn_had_in_front_of_it_are_retired_when_it_ends_whatever_else_arrives(self):
        self.z.queue_turn_started()
        self.z.queue_add(["S1 asks"])  # mid-turn
        self.assertEqual(self.stop(), 0)
        self.z.queue_add(["S2 asks", "S3 asks"])  # one wake reaches the idle Herdwright and starts the next turn
        self.z.queue_add(["S4 asks"])  # arrives while that turn runs: it is read only in the turn after
        self.assertEqual(self.stop(), 0)  # that turn ends: those it had in front of it are retired (D2), none shown again
        self.assertEqual((self.acked(), self.shown_again()), ([1, 2, 3], []))

    def test_an_event_that_woke_an_idle_herdwright_is_retired_after_the_one_turn_it_started(self):
        """An idle delivery waited a second Stop."""
        self.z.queue_end_turn()
        self.z.queue_add(["S1 asks"])  # the Stop hook's watcher wakes the idle Herdwright with it
        self.assertEqual(self.stop(), 0)
        self.assertEqual((self.acked(), self.shown_again()), ([1], []))

    def test_a_stop_blocked_by_another_hook_is_one_turn_not_two(self):
        """Claude Code fires Stop again in the same turn when a Stop hook blocked the first."""
        self.z.queue_turn_started()
        self.z.queue_add(["S1 asks"])  # mid-turn
        self.assertEqual(self.stop(), 0)
        self.assertEqual(self.stop(data={"stop_hook_active": True}), 0)  # the same turn's second Stop counts nothing
        self.assertEqual(self.acked(), [])
        self.z.queue_turn_started()
        self.assertEqual(self.stop(), 0)  # the next full turn does
        self.assertEqual((self.acked(), self.shown_again()), ([1], []))

    def test_a_stop_with_no_tracked_work_still_counts_its_turn(self):
        """`arm` returned before counting when no work was tracked, so `running` stayed set and the
        count lagged the real turns."""
        self.z.queue_turn_started()
        self.assertEqual(self.stop(tracked=False), 0)
        self.assertEqual(self.turns(), (1, False))
        self.assertEqual(self.stop(tracked=False, lock=False), 0)  # a read-only session's Stop is not Herdwright's turn
        self.assertEqual(self.turns()[0], 1)

    def test_an_ack_between_the_stop_and_the_print_wins(self):
        self.z.queue_end_turn()
        self.z.queue_add(["S1 asks"])

        def ack_meanwhile(seconds):
            with patch.object(self.z, "require_lock"):
                self.z.cmd_ack(["E1"])

        with patch.object(self.z.time, "sleep", side_effect=ack_meanwhile):
            code, waited = self.hook("arm")
        self.assertEqual((code, self.shown_again()), (0, []))
        waited.assert_called_once()  # nothing to show again: the hook waits as usual

    def test_turn_start_marks_a_turn_only_for_the_lock_holder_and_an_old_queue_counts_its_first_stop(self):
        self.z.WAKE_QUEUE_PATH.parent.mkdir(parents=True, exist_ok=True)
        self.z.WAKE_QUEUE_PATH.write_text(
            json.dumps(
                {
                    "next": 2,
                    "events": [  # as the queue is on the day this lands
                        {"id": 1, "ts": self.z.now(), "text": "S1 asks", "shown": 1, "shown_at": 1, "acked": False}
                    ],
                }
            )
        )
        self.assertEqual(self.stop(), 0)
        self.assertEqual((self.acked(), self.shown_again()), ([1], []))  # its first Stop retires it (D2)
        self.assertEqual(self.hook("turn-start", lock=False)[0], 0)
        self.assertFalse(self.turns()[1])
        self.hook("turn-start", lock=False)
        self.assertFalse(self.turns()[1])  # a read-only session's prompts are not Herdwright's turns
        self.hook("turn-start")
        self.assertTrue(self.turns()[1])

    def test_a_turn_start_never_tells_the_coordinator_its_context_size(self):
        """T534: the coordinator's session is left to the user."""
        path = self.root / "coordinator.jsonl"
        usage = {"input_tokens": 10, "cache_read_input_tokens": 500_000}
        path.write_text(json.dumps({"type": "assistant", "timestamp": "2026-12-22T10:00:00Z", "message": {"id": "msg_1", "usage": usage}}) + "\n")
        before = len(self.output.getvalue())
        self.assertEqual(self.hook("turn-start", data={"transcript_path": str(path)})[0], 0)
        self.assertNotIn("context", self.output.getvalue()[before:])

    def test_start_lists_every_unacked_event_at_once(self):
        self.z.queue_turn_started()
        self.z.queue_add(["S1 asks", "S2 asks"])
        self.assertEqual([e["id"] for e in self.z.queue_pending()], [1, 2])

    def closed_session_with_an_unpushed_commit(self):
        """A closed session (S1 of T1) whose worktree holds a commit on no remote; returns the worktree."""

        def git(*args, cwd=self.root):
            subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=cwd, check=True, capture_output=True)

        worktree = self.root / "wt"
        git("init", "-q", "--bare", "-b", "main", str(self.root / "origin.git"))
        git("clone", "-q", str(self.root / "origin.git"), str(worktree))
        git("commit", "-q", "--allow-empty", "-m", "init", cwd=worktree)
        git("push", "-q", "origin", "HEAD:main", cwd=worktree)
        git("checkout", "-q", "-b", "feature/qa", cwd=worktree)
        git("commit", "-q", "--allow-empty", "-m", "work", cwd=worktree)
        conn = self.session()
        conn.execute("UPDATE sessions SET status='closed', worktree=?", (str(worktree),))
        conn.commit()
        return worktree, git

    def closed_work_check(self):
        """Run `bin/hw closed-work-check` on the test profile; returns the un-acked wake events."""
        with patch.dict(os.environ, {"HW_PROFILE_DIR": str(self.root)}):
            self.z.cmd_closed_work_check([])
        return self.z.queue_pending()

    def test_closed_work_check_queues_one_event_with_the_findings(self):
        self.closed_session_with_an_unpushed_commit()
        events = self.closed_work_check()
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["shown"], 0)  # nobody has seen it yet
        self.assertRegex(events[0]["text"], r"S1 T1 qa: closed-with-unlanded-work")
        self.assertIn("bin/hw-crew reconcile --only closed", events[0]["text"])

    def test_closed_work_check_is_silent_without_findings(self):
        worktree, git = self.closed_session_with_an_unpushed_commit()
        git("push", "-q", "origin", "feature/qa", cwd=worktree)  # landed: a clean worktree
        self.assertEqual(self.closed_work_check(), [])
        shutil.rmtree(worktree)  # gone
        self.assertEqual(self.closed_work_check(), [])

    def test_closed_work_check_keeps_an_accepted_finding_quiet(self):
        worktree, git = self.closed_session_with_an_unpushed_commit()
        accepted = subprocess.run(
            [str(HOME / "bin" / "hw-crew"), "accept", "S1", "kept on purpose"],
            capture_output=True,
            text=True,
            env={**os.environ, "HW_PROFILE_DIR": str(self.root)},
        )
        self.assertEqual(accepted.returncode, 0, accepted.stderr)
        self.assertEqual(self.closed_work_check(), [])
        git("commit", "-q", "--allow-empty", "-m", "more work", cwd=worktree)
        self.assertEqual(len(self.closed_work_check()), 1)

    def test_closed_work_check_starts_once_a_day(self):
        day = datetime(2026, 12, 16, 9, 0)
        with patch.object(self.z, "datetime") as clock, patch.object(self.z.subprocess, "Popen") as started:
            clock.now.return_value = day
            self.z.start_closed_work_check()
            self.z.start_closed_work_check()
            self.assertEqual(started.call_count, 1)  # every later start or look that day starts none
            command, how = started.call_args
            self.assertEqual(command[0][1:], [str(HOME / "bin" / "hw"), "closed-work-check"])
            self.assertTrue(how["start_new_session"])  # detached: nothing waits for it
            self.assertEqual(how["env"]["HW_PROFILE_DIR"], str(self.z.PROFILE_DIR))
            clock.now.return_value = day + timedelta(days=1)
            self.z.start_closed_work_check()
            self.assertEqual(started.call_count, 2)
        self.session()
        with patch.object(self.z, "start_closed_work_check") as asked, patch.object(hwclaude, "unattended", return_value=False):
            self.start_digest({})
            self.assertEqual(asked.call_count, 1)  # by start, for the lock holder
            with (
                patch.object(self.z, "require_lock"),
                patch.object(self.z, "holds_lock", return_value=True),
                patch.object(self.z, "claim_watcher", return_value=True),
                patch.object(self.z, "live_agents", return_value={"qa:p1": {"agent_status": "idle", "state_change_seq": 10}}),
                patch.object(self.z, "read_screen", return_value=self.DONE_SCREEN),
            ):
                self.z.cmd_watch(["--once", "0.01"])
            self.assertEqual(asked.call_count, 2)  # and by a look of the watcher

    def test_start_without_the_lock_starts_no_closed_work_check(self):
        self.session()
        with (
            patch.object(self.z, "start_closed_work_check") as asked,
            patch.object(hwclaude, "unattended", return_value=False),
            patch.object(self.z, "cmd_lock"),
            patch.object(self.z, "holds_lock", return_value=False),
            patch.object(self.z, "live_agents", return_value={}),
            patch.object(self.z, "watcher_alive", return_value=None),
        ):
            self.z.cmd_start([])
        asked.assert_not_called()

    def test_stop_guard_blocks_with_the_reason_when_the_database_fails(self):
        """A corrupt database made the guard exit 1, which Claude Code does not block on: the turn ended blind."""
        self.z.DB_PATH.parent.mkdir(parents=True, exist_ok=True)
        self.z.DB_PATH.write_bytes(b"not a database at all " * 100)
        for said, code in (({}, 2), ({"stop_hook_active": True}, 0)):  # once per stop: never loops
            with (
                self.subTest(said=said),
                patch.object(self.z, "hook_input", return_value=said),
                patch.object(self.z, "holds_lock", return_value=True),
                patch.object(self.z, "GUARD_WAIT", 0),
            ):
                try:
                    self.z.cmd_hook(["stop-guard"])
                    self.assertEqual(code, 0)
                except SystemExit as e:
                    self.assertEqual(e.code, code)
        printed = self.output.getvalue()
        self.assertIn(f"{self.z.DB_PATH} cannot be read: file is not a database", printed)
        self.assertEqual(printed.count("cannot be read"), 1)

    def test_arm_reports_a_database_failure_without_waking(self):
        """D4: exit 1 with the plain line, not 2: arm runs after every turn, so waking would loop while the file is bad."""
        self.z.DB_PATH.parent.mkdir(parents=True, exist_ok=True)
        self.z.DB_PATH.write_bytes(b"not a database at all " * 100)
        with patch.object(self.z, "hook_input", return_value={}), patch.object(self.z, "holds_lock", return_value=True):
            with self.assertRaises(SystemExit) as raised:
                self.z.cmd_hook(["arm"])
        self.assertEqual(raised.exception.code, 1)
        self.assertIn(f"hw: the task database {self.z.DB_PATH} cannot be read: file is not a database", self.output.getvalue())

    def test_broken_hook_never_blocks(self):
        code, _ = self.hook("arm", watch=lambda: 1 / 0)
        self.assertEqual(code, 1)

    def test_a_watcher_being_started_never_shows_a_half_written_pid_file(self):
        """`start` read watch.pid while a new watcher wrote it, and died on the empty file ("invalid JSON")."""
        z, seen = self.z, []

        class Writing(type(z.WATCHER_PID_PATH)):
            def write_text(self, data, *args, **kwargs):
                self.open("w").close()  # the moment between a write's truncate and its data
                seen.append(z.watcher_alive())
                return super().write_text(data, *args, **kwargs)

        with patch.object(z, "WATCHER_PID_PATH", Writing(z.WATCHER_PID_PATH)):
            self.assertTrue(z.claim_watcher())
            self.addCleanup(z._watcher_lock.close)
            self.assertEqual(json.loads(z.WATCHER_PID_PATH.read_text())["pid"], os.getpid())
        self.assertEqual(seen, [-1])  # a watcher holds the claim and has not named itself yet

    def test_one_watcher_at_a_time(self):
        self.assertIsNone(self.z.watcher_alive())
        self.assertTrue(self.z.claim_watcher())
        self.addCleanup(self.z._watcher_lock.close)
        self.assertEqual(self.z.watcher_alive(), os.getpid())
        self.assertTrue(self.z.claim_watcher())  # idempotent in the watcher itself
        other = subprocess.run(
            [
                sys.executable,
                "-c",
                ("import fcntl,sys; f=open(sys.argv[1],'a')\ntry: fcntl.flock(f, fcntl.LOCK_EX|fcntl.LOCK_NB)\nexcept BlockingIOError: sys.exit(7)"),
                str(self.z.WATCHER_LOCK_PATH),
            ]
        )
        self.assertEqual(other.returncode, 7)  # another process can't claim it

    def test_block_printed_while_still_working_is_reported_once(self):
        """A worker printed an HW:QUESTION and stayed 'working' (waiting on a background workflow)."""
        conn = self.session()
        s = conn.execute("SELECT * FROM sessions").fetchone()
        alerts, scanned = {}, {}
        question = "HW:QUESTION\n1. Which greeting?"
        with patch.object(self.z, "WORKING_SCAN", 0), patch.object(self.z, "read_screen") as screen:
            screen.return_value = "HW:QUESTION\n1. Which gr"  # half printed
            self.assertIsNone(self.z.scan_working(conn, s, alerts, scanned))
            screen.return_value = question
            self.assertIsNone(self.z.scan_working(conn, s, alerts, scanned))  # changed since last look: wait for it to settle
            line = self.z.scan_working(conn, s, alerts, scanned)
            self.assertIn("new HW:QUESTION while still working", line)
            self.assertIn("Q1: Which greeting?", line)
            self.assertIsNone(self.z.scan_working(conn, s, alerts, scanned))  # same block: not reported again
            self.assertIsNone(self.z.scan_working(conn, s, alerts, scanned))
            screen.return_value = "just working output"
            self.assertIsNone(self.z.scan_working(conn, s, alerts, scanned))
        with patch.object(self.z, "read_screen", return_value="HW:QUESTION\n1. Another?"):
            self.assertIsNone(self.z.scan_working(conn, s, alerts, scanned))  # throttled by WORKING_SCAN
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM questions").fetchone()[0], 1)

    def test_a_worker_waiting_on_its_own_run_is_not_nudged_and_a_working_one_still_stalls(self):
        """A worker that ends its turn with HW:WAITING is idle and is not nudged or reported as a lapse: its wait is
        logged once, when it appears. Past STALL_MINUTES with no progress it raises one STALL naming the wait (T425).
        A working worker with no plan progress still raises STALL."""
        conn = self.session()
        s = conn.execute("SELECT * FROM sessions").fetchone()
        alerts = {}
        with patch.object(self.z, "output_files_since", return_value=0), patch.object(self.z, "note_session_id"):
            self.assertEqual(self.z.health_events(conn, s, None, "idle", alerts), [])
            stalled = self.z.health_events(conn, s, None, "working", {})
            self.assertEqual(len(stalled), 1)
            self.assertIn("STALL: no plan file yet for ", stalled[0])
            self.assertIsNone(self.z.settle_turn(conn, s, "", alerts, "S1 T1 qa → idle", 4, "HW:WAITING\nthe full test suite", None))
            again = "HW:WAITING\nthe full test suite\n\n⏺ Run 1 passed.\n\nHW:WAITING\nthe full test suite"
            self.assertIsNone(self.z.settle_turn(conn, s, "", alerts, "S1 T1 qa → idle", 5, again, None))  # run 2, same words
            self.assertNotIn("lapse", alerts[s["id"]])
            waited = self.z.health_events(conn, s, None, "idle", alerts)
            self.assertEqual(len(waited), 1)
            self.assertIn("STALL: waiting on the full test suite, no plan file yet for ", waited[0])
            self.assertEqual(self.z.health_events(conn, s, None, "idle", alerts), [])
            self.z.settle_turn(conn, s, "", alerts, "S1 T1 qa → idle", 6, "HW:QUESTION\n1. Which greeting?", None)
            self.assertNotIn("waiting", alerts[s["id"]])  # a later block ends the wait

    def test_the_stall_alarm_does_not_count_time_the_machine_slept(self):
        """Idle time is wall time since the last plan progress minus the time asleep since then (T393: the Mac slept
        6.5 h under two fresh builds and both raised STALL). A real stall, or a machine with no sleep clock, still does."""
        conn = self.session()
        plan = self.root / "briefs" / "T1-scratch-plan.md"
        plan.parent.mkdir(parents=True, exist_ok=True)
        plan.write_text("- [x] 1. a step ~5 min\n- [ ] 2. the next ~5 min\n")
        ticked = datetime.fromtimestamp(plan.stat().st_mtime)
        s = conn.execute("SELECT * FROM sessions").fetchone()

        def check(minutes_later, clock_then, clock_now):
            alerts = {}
            for at, clock in ((ticked + timedelta(minutes=1), clock_then), (ticked + timedelta(minutes=minutes_later), clock_now)):

                class At(datetime):
                    @classmethod
                    def now(cls, tz=None):
                        return at

                with (
                    patch.object(self.z, "datetime", At),
                    patch.object(self.z, "time_asleep", return_value=clock),
                    patch.object(self.z, "output_files_since", return_value=0),
                    patch.object(self.z, "note_session_id"),
                ):
                    out = self.z.health_events(conn, s, None, "working", alerts)
            return out

        boot, minute = 1000.0, 60.0
        self.assertEqual(check(400, (boot, 0.0), (boot + 400 * minute, 395 * minute)), [])  # 395 of 400 minutes asleep
        stalled = check(400, (boot, 0.0), (boot + 400 * minute, 0.0))  # awake all along: a real stall
        self.assertEqual(len(stalled), 1)
        self.assertIn("STALL: no plan progress for 400 min", stalled[0])
        self.assertIn("for 400 min", check(400, None, None)[0])  # no sleep clock on this OS: wall time, as before
        self.assertIn("for 400 min", check(400, (boot, 0.0), (5 * minute, 1.0))[0])  # rebooted since: wall time

    def test_a_turn_after_a_wait_that_ends_with_no_block_is_a_lapse(self):
        """The HW:WAITING of the turn before is still on screen; the new turn ended with no block of its own, so the
        worker is nudged as any lapse is, and is no longer taken for waiting."""
        waited = "HW:WAITING\nthe full test suite\n────────────"
        alerts = {}
        self.assertIsNone(self.settle(waited, alerts)[0])
        self.assertNotIn("lapse", alerts[1])
        line, s = self.settle(waited + "\nThe suite passed.\nNext step.", alerts)
        self.assertIsNone(line)
        self.assertIn("lapse", alerts[s["id"]])
        self.assertNotIn("waiting", alerts[s["id"]])
        self.assertEqual([r[0] for r in self._conn.execute("SELECT text FROM events WHERE kind='waiting'")], ["S1 waiting: the full test suite"])  # logged once

    # What a turn that ends with HW:WAITING leaves on a Claude Code screen: the block, then the input box and footer.
    WAIT = "⏺ Started the run in the background.\n\n  HW:WAITING\n  the full test suite\n"
    INPUT_BOX = "\n────────────\n❯ \n────────────\n  my status line\n  ⏵⏵ auto mode on · 1 background task\n"

    def turn(self, screen, alerts, seq):
        """A turn ends (idle) with `screen` on the worker's screen, then the watcher's lapse tick runs, past its grace.
        Returns the settle line, the tick and the prompts sent to the worker."""
        conn = self.session() if not hasattr(self, "_conn") else self._conn
        self._conn = conn
        s = conn.execute("SELECT * FROM sessions").fetchone()
        with (
            patch.object(self.z, "read_screen", return_value=screen),
            patch.object(self.z, "LAPSE_GRACE", 0),
            patch.object(self.z, "is_young", return_value=False),
            patch.object(self.z.hwrunner, "run") as run,
        ):
            line = self.z.settle_turn(conn, s, screen, alerts, "S1 T1 qa → idle", seq, screen, self.z.turn_text(s))
            tick = self.z.lapse_tick(s, "idle", seq, alerts)
        return line, tick, [c.args[0] for c in run.call_args_list]

    def waits_logged(self):
        return [r[0] for r in self._conn.execute("SELECT text FROM events WHERE kind='waiting' ORDER BY id")]

    def test_a_new_wait_in_the_same_words_is_still_a_wait(self):
        """Runs 1, 2 and 3 of a suite, each waited on with the same words: each wait is this turn's last output, so it
        is a wait, not a lapse, whatever its words; the earlier block above it does not make it stale."""
        alerts = {}
        screen = self.WAIT
        for seq, run_no in ((4, 1), (5, 2), (6, 3)):
            if run_no > 1:
                screen += f"\n⏺ Run {run_no - 1} passed. Starting run {run_no}.\n\n" + self.WAIT
            self.assertEqual(self.turn(screen + self.INPUT_BOX, alerts, seq), (None, None, []), f"run {run_no}")
            self.assertEqual(alerts[1]["waiting"], "the full test suite")
        self.assertEqual(self.waits_logged(), ["S1 waiting: the full test suite"] * 3)
        self.assertNotIn("lapse", alerts[1])

    def test_a_turn_after_a_wait_on_a_real_screen_is_a_lapse(self):
        """Row 1 on a Claude Code screen: the next turn's output follows the wait, then the input box. Nudged once, then
        a second lapse wakes the coordinator."""
        alerts = {}
        self.turn(self.WAIT + self.INPUT_BOX, alerts, 4)
        later = self.WAIT + "\n⏺ The suite passed.\n\n⏺ Next step done." + self.INPUT_BOX
        line, tick, prompts = self.turn(later, alerts, 5)
        self.assertEqual((line, tick[0]), (None, "nudge"))
        self.assertNotIn("waiting", alerts[1])
        self.assertEqual(self.turn(later + "\n⏺ Still nothing.", alerts, 6)[1][0], "wake")

    def test_a_new_wait_in_other_words_replaces_the_old_one(self):
        alerts = {}
        self.turn("HW:WAITING\nsuite run 1" + self.INPUT_BOX, alerts, 4)
        screen = "HW:WAITING\nsuite run 1\n\n⏺ Run 1 passed.\n\nHW:WAITING\nsuite run 2" + self.INPUT_BOX
        self.assertEqual(self.turn(screen, alerts, 5), (None, None, []))
        self.assertEqual(alerts[1]["waiting"], "suite run 2")
        self.assertEqual(self.waits_logged(), ["S1 waiting: suite run 1", "S1 waiting: suite run 2"])

    def test_a_done_after_a_wait_is_reported_and_ends_it(self):
        alerts = {}
        self.turn(self.WAIT + self.INPUT_BOX, alerts, 4)
        screen = self.WAIT + "\n⏺ All three runs passed.\n\n  HW:DONE\n  Summary: Suite green\n  QA: ran it" + self.INPUT_BOX
        line, tick, prompts = self.turn(screen, alerts, 5)
        self.assertIn("HW:DONE · Suite green", line)
        self.assertEqual((tick, prompts), (None, []))
        self.assertNotIn("waiting", alerts[1])
        self.assertEqual(self._conn.execute("SELECT status FROM sessions").fetchone()[0], "finished")

    def test_a_question_after_a_wait_is_reported_and_ends_it(self):
        alerts = {}
        self.turn(self.WAIT + self.INPUT_BOX, alerts, 4)
        screen = self.WAIT + "\n⏺ The run failed.\n\n  HW:QUESTION\n  1. Which greeting?" + self.INPUT_BOX
        line, tick, prompts = self.turn(screen, alerts, 5)
        self.assertIn("Q1: Which greeting?", line)
        self.assertEqual((tick, prompts), (None, []))
        self.assertNotIn("waiting", alerts[1])

    # A turn's end line, then a CLI band row (a plugin's one-line bar that starts with a bullet), above the input box.
    BAND = "\n✻ Worked for 2m\n\n● mode  $0.00  1m   Tab  Tab [-]"

    def transcript(self, *texts, sid="0f0c1d2e-session"):
        """The session is a Claude Code one (it has a session id) whose transcript's assistant texts are `texts`,
        each followed by the lines Claude Code writes after a turn; with no texts there is no transcript file."""
        self._conn = getattr(self, "_conn", None) or self.session()
        self._conn.execute("UPDATE sessions SET claude_session_id=?", (sid,))
        self._conn.commit()
        home = self.root / "claude-home"
        folder = home / "projects" / "-work-tree"
        folder.mkdir(parents=True, exist_ok=True)
        if texts:
            lines = [{"type": "user", "message": {"role": "user", "content": "Start."}}]
            for t in texts:
                lines += [
                    {"type": "assistant", "message": {"role": "assistant", "content": [{"type": "text", "text": t}]}},
                    {"type": "system", "subtype": "stop_hook_summary"},
                    {"type": "system", "subtype": "turn_duration"},
                ]
            (folder / f"{sid}.jsonl").write_text("".join(json.dumps(l) + "\n" for l in lines))
        env = patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(home)})
        env.start()
        self.addCleanup(env.stop)

    def test_a_turn_after_a_wait_with_a_band_row_is_still_a_lapse(self):
        alerts = {}
        self.turn(self.WAIT + self.INPUT_BOX, alerts, 4)
        later = self.WAIT + "\n⏺ The suite passed.\n\n⏺ Next step done.\n" + self.BAND + self.INPUT_BOX
        line, tick, prompts = self.turn(later, alerts, 5)
        self.assertEqual((line, tick[0], len(prompts)), (None, "nudge", 1))
        self.assertNotIn("waiting", alerts[1])

    def test_a_short_reply_after_a_wait_with_no_block_is_a_lapse(self):
        alerts = {}
        self.turn(self.WAIT + self.INPUT_BOX, alerts, 4)
        later = self.WAIT + "\n✻ Worked for 2m\n\n⏺ Still running.\n" + self.BAND + self.INPUT_BOX
        line, tick, prompts = self.turn(later, alerts, 5)
        self.assertEqual((line, tick[0], len(prompts)), (None, "nudge", 1))
        self.assertNotIn("waiting", alerts[1])

    def test_a_wait_with_a_band_row_above_the_input_box_is_still_a_wait(self):
        self.transcript("Started the run in the background.\n\nHW:WAITING\nthe full test suite")
        alerts = {}
        self.assertEqual(self.turn(self.WAIT + self.BAND + self.INPUT_BOX, alerts, 4), (None, None, []))
        self.assertNotIn("lapse", alerts[1])
        self.assertEqual(self.waits_logged(), ["S1 waiting: the full test suite"])

    def test_a_wait_on_the_coordinator_with_a_band_row_is_a_wait(self):
        self.transcript("HW:WAITING\nYour prompt for the step 7 slot")
        alerts = {}
        screen = "⏺ HW:WAITING\n  Your prompt for the step 7 slot\n" + self.BAND + self.INPUT_BOX
        self.assertEqual(self.turn(screen, alerts, 4), (None, None, []))
        self.assertNotIn("lapse", alerts[1])
        self.assertEqual(self.waits_logged(), ["S1 waiting: Your prompt for the step 7 slot"])

    def test_a_turn_is_judged_by_its_own_text_when_the_next_turn_ends_after_the_recheck(self):
        """T371: the turn ended with text and no block under an older wait (a lapse). Right after the look re-checks
        `state_change_seq`, the worker's next turn ends with HW:WAITING: the look must not take that for this turn's."""
        waited = "Started the run in the background.\n\nHW:WAITING\nthe full test suite"
        self.transcript(waited, "Next step done.")
        self.remember(s1={"state": {"state": "working", "sequence": 9}}, watching=True)
        screen = self.WAIT + "\n⏺ Next step done.\n" + self.BAND + self.INPUT_BOX
        read = []

        def agents():
            if read == [1, 1]:  # the re-check, after the two screen reads: the next turn ends now
                self.transcript(waited, "Next step done.", "HW:WAITING\nanother run")
            return {"qa:p1": {"agent_status": "idle", "state_change_seq": 10}}

        class LookDone(BaseException):
            pass

        with (
            patch.object(self.z, "require_lock"),
            patch.object(self.z, "holds_lock", return_value=True),
            patch.object(self.z, "live_agents", side_effect=agents),
            patch.object(self.z, "run"),
            patch.object(self.z, "read_screen", side_effect=lambda *_: read.append(1) or screen),
            patch.object(self.z.time, "sleep", side_effect=LookDone),
            self.assertRaises(LookDone),
        ):
            self.z.cmd_watch(["--once", "0.01"])  # one look: no event, so it would look again
        self.assertEqual(self.waits_logged(), [])
        with contextlib.closing(self.z.db()) as conn:
            self.assertIn("lapse", json.loads(conn.execute("SELECT value FROM watch_memory WHERE key='1'").fetchone()[0]))

    def test_a_wait_repeated_in_the_next_turn_never_wakes_the_coordinator(self):
        """A worker waits (turn 4), is prompted, and answers with the same block (turn 5): neither turn is a lapse."""
        wait = "HW:WAITING\nthe full test suite"
        self.transcript(wait)
        alerts = {}
        screen = self.WAIT + self.BAND + self.INPUT_BOX
        self.assertEqual(self.turn(screen, alerts, 4), (None, None, []))
        self.transcript(wait, wait)
        screen = self.WAIT + self.BAND + "\n❯ Continue.\n\n" + self.WAIT + self.BAND + self.INPUT_BOX
        self.assertEqual(self.turn(screen, alerts, 5), (None, None, []))
        self.assertEqual(self.waits_logged(), ["S1 waiting: the full test suite"] * 2)

    def test_an_unreadable_transcript_falls_back_to_the_screen_and_raises_no_lapse(self):
        self.transcript()  # a session id, and no transcript file for it
        alerts = {}
        self.assertEqual(self.turn(self.WAIT + self.BAND + self.INPUT_BOX, alerts, 4), (None, None, []))
        self.assertNotIn("lapse", alerts[1])

    def test_a_turn_whose_transcript_ends_with_no_block_is_a_lapse(self):
        """An old wait is on screen, and the transcript says this turn ended with plain text: a lapse, as today."""
        self.transcript("HW:WAITING\nthe full test suite", "Still running.")
        alerts = {}
        later = self.WAIT + "\n✻ Worked for 2m\n\n⏺ Still running.\n" + self.BAND + self.INPUT_BOX
        line, tick, prompts = self.turn(later, alerts, 5)
        self.assertEqual((line, tick[0], len(prompts)), (None, "nudge", 1))
        self.assertNotIn("waiting", alerts[1])

    def test_a_long_wait_raises_one_stall(self):
        """A worker idle on this turn's HW:WAITING past STALL_MINUTES, with no plan change and no new files, wakes the
        coordinator once with a STALL naming the wait (T425: S1577 sat 3 h on two hung shells unseen); the next looks
        say nothing, and the wait itself is still logged once."""
        alerts = {}
        self.turn(self.WAIT + self.INPUT_BOX, alerts, 4)
        s = self._conn.execute("SELECT * FROM sessions").fetchone()
        with patch.object(self.z, "output_files_since", return_value=0), patch.object(self.z, "note_session_id"):
            first = self.z.health_events(self._conn, s, None, "idle", alerts)
            self.assertEqual(len(first), 1)
            self.assertRegex(
                first[0],
                r"^S1 T1 \S+ · STALL: waiting on the full test suite, no plan file yet for \d+ min "
                r"\(read its screen: is that still running\?\)$",
            )
            for _ in range(2):
                self.assertEqual(self.z.health_events(self._conn, s, None, "idle", alerts), [])
        self.assertEqual(self.waits_logged(), ["S1 waiting: the full test suite"])

    def test_a_long_wait_is_reported_again_every_hour(self):
        """A wait that lasts is told again after 2 x STALL_MINUTES of wall time, not on every look (the T401 rule)."""
        alerts, real, later = {}, time.time(), [0]
        self.turn(self.WAIT + self.INPUT_BOX, alerts, 4)
        s = self._conn.execute("SELECT * FROM sessions").fetchone()
        with (
            patch.object(self.z, "output_files_since", return_value=0),
            patch.object(self.z, "note_session_id"),
            patch.object(self.z.time, "time", side_effect=lambda: real + later[0]),
        ):
            self.assertEqual(len(self.z.health_events(self._conn, s, None, "idle", alerts)), 1)
            later[0] = 59 * 60
            self.assertEqual(self.z.health_events(self._conn, s, None, "idle", alerts), [])
            later[0] = 60 * 60
            again = self.z.health_events(self._conn, s, None, "idle", alerts)
            self.assertEqual(len(again), 1)
            self.assertIn("STALL: waiting on the full test suite", again[0])

    def test_an_idle_worker_without_a_wait_raises_no_stall(self):
        """Idle or done past STALL_MINUTES after a turn that ended with no block, or with HW:DONE: no STALL line (the
        lapse and the block are reported elsewhere)."""
        for screen in ("⏺ Edited the file." + self.INPUT_BOX, "⏺ HW:DONE\n  Summary: built it\n" + self.INPUT_BOX):
            alerts = {}
            self.turn(screen, alerts, 4)
            s = self._conn.execute("SELECT * FROM sessions").fetchone()
            with patch.object(self.z, "output_files_since", return_value=0), patch.object(self.z, "note_session_id"):
                for state in ("idle", "done"):
                    self.assertEqual(self.z.health_events(self._conn, s, None, state, alerts), [], (screen, state))

    def test_a_long_wait_that_still_writes_files_raises_no_stall(self):
        """Idle on this turn's HW:WAITING past STALL_MINUTES, but files in its worktree changed within the limit: the
        run is alive, so no line (the same "producing" rule as a working worker)."""
        alerts = {}
        self.turn(self.WAIT + self.INPUT_BOX, alerts, 4)
        s = self._conn.execute("SELECT * FROM sessions").fetchone()
        with patch.object(self.z, "output_files_since", return_value=3), patch.object(self.z, "note_session_id"):
            self.assertEqual(self.z.health_events(self._conn, s, None, "idle", alerts), [])

    def test_parse_block_tells_a_blocks_own_turn_from_output_after_it(self):
        """A block is this turn's when nothing but chrome follows it: the input box and the footer under it, whatever
        that footer says. On Claude Code a new message bullet ends a block, so the next turn is not read as its text."""
        fresh = self.z.parse_block("earlier\n" + self.WAIT + self.INPUT_BOX)
        self.assertEqual((fresh["text"], fresh["trailing"]), ("the full test suite", False))
        stale = self.z.parse_block(self.WAIT + "\n⏺ The suite passed.\n  ⎿  862 tests OK\n" + self.INPUT_BOX)
        self.assertEqual((stale["text"], stale["trailing"]), ("the full test suite", True))
        self.assertTrue(self.z.parse_block(self.WAIT + "────────────\nThe suite passed.")["trailing"])  # no input box
        opencode_box = "\n  ┃\n  ┃  Build auto · Some Model · low\n  ╹▀▀▀▀▀▀▀▀\n  /…/work  10.6K (1%) · $0.00  ctrl+p commands\n"
        waited = "     HW:WAITING\n     the full test suite\n\n     Build · Some Model · 2m 13s\n"
        self.assertFalse(self.z.parse_block(waited + opencode_box)["trailing"])
        after = waited + "\n  ┃  The run finished.\n\n     Run 1 passed.\n\n     Build · Some Model · 1.6s\n" + opencode_box
        self.assertTrue(self.z.parse_block(after)["trailing"])

    def test_watch_reports_a_block_from_a_working_worker(self):
        conn = self.session()
        conn.execute("UPDATE sessions SET created_at=?", (self.z.now(),))  # recent: no STALL event
        conn.commit()
        agent = {"agent_status": "working", "state_change_seq": 3}
        with (
            patch.object(self.z, "require_lock"),
            patch.object(self.z, "holds_lock", return_value=True),
            patch.object(self.z, "claim_watcher", return_value=True),
            patch.object(self.z, "WORKING_SCAN", 0),
            patch.object(self.z, "live_agents", return_value={"qa:p1": agent}),
            patch.object(self.z, "read_screen", return_value="HW:BLOCKED\nNeed a login"),
            patch.object(self.z.time, "sleep"),
        ):
            self.z.cmd_watch(["--once", "0.01"])
        self.assertIn("new HW:BLOCKED while still working", self.output.getvalue())
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM questions").fetchone()[0], 1)

    REWORDED = "HW:QUESTION\n1. Should the button be red or blue? I would go with red, as the home\n   page uses it already.\n"

    def reporting(self):
        """S1, just started, so a look reads what it reported."""
        conn = self.session()
        conn.execute("UPDATE sessions SET created_at=?", (self.z.now(),))
        conn.commit()
        self._conn = conn
        return conn

    def look_at_reports(self, conn, alerts):
        events = []
        self.z.status_events(conn, conn.execute("SELECT * FROM sessions").fetchone(), alerts, events)
        return events

    def reported(self, *reports):
        """A worker that ran `report` with each of `reports`, read by the watcher as one look does: (conn, session, alerts)."""
        conn = self.reporting()
        for argv in reports:
            _load.report(self.root, *argv)
        alerts = {}
        self.assertEqual(len(self.look_at_reports(conn, alerts)), 1)
        return conn, conn.execute("SELECT * FROM sessions").fetchone(), alerts

    def test_two_questions_in_one_report_are_told_once_in_one_event(self):
        conn, _, alerts = self.reported(("needs-decision", "Red or blue?", "Round or square corners?"))
        self.assertEqual(self.questions(conn), ["Red or blue?", "Round or square corners?"])
        self.assertEqual(self.look_at_reports(conn, alerts), [])

    def test_a_reported_block_and_a_reported_done_are_each_acted_on_once(self):
        conn, _, alerts = self.reported(("blocked", "need a login"))
        self.assertEqual(self.questions(conn), ["BLOCKED: need a login"])
        self.assertEqual(self.look_at_reports(conn, alerts), [])
        _load.report(
            self.root, "done", "Added the label", "--pr", "https://github.com/o/r/pull/3", "--qa", "ran it", "--follow-ups", "none", "--learnings", "none"
        )
        (event,) = self.look_at_reports(conn, alerts)
        for part in ("report: HW:DONE", "Added the label", "ran it"):
            self.assertIn(part, event)
        self.assertEqual(tuple(conn.execute("SELECT pr_url, status FROM sessions").fetchone()), ("https://github.com/o/r/pull/3", "finished"))
        self.assertEqual(self.look_at_reports(conn, alerts), [])

    def questions(self, conn):
        return [r["question"] for r in conn.execute("SELECT question FROM questions ORDER BY id")]

    def test_a_reported_question_with_options_is_recorded_and_announced_whole(self):
        asked = "Engineering: Which cache? || * Redis: already deployed || - Memcached: lighter"
        conn = self.reporting()
        _load.report(self.root, "needs-decision", asked)
        events = self.look_at_reports(conn, {})
        self.assertEqual(self.questions(conn), [asked])
        self.assertIn(f"Q1: {asked}", events[0])
        self.output.truncate(0)
        self.z.cmd_q(["show", "Q1"])
        self.assertIn(asked, self.output.getvalue())

    def test_a_reworded_screen_copy_of_a_reported_question_is_no_second_question(self):
        conn, _, alerts = self.reported(("needs-decision", "Red or blue? I recommend red."))
        line, _ = self.settle(self.REWORDED, alerts)
        self.assertIsNone(line)
        self.assertEqual(self.questions(conn), ["Red or blue? I recommend red."])

    def test_a_reworded_screen_copy_seen_while_working_is_no_second_question(self):
        conn, s, alerts = self.reported(("needs-decision", "Red or blue? I recommend red."))
        with patch.object(self.z, "WORKING_SCAN", 0), patch.object(self.z, "read_screen", return_value=self.REWORDED):
            self.assertEqual([self.z.scan_working(conn, s, alerts, {}) for _ in range(2)], [None, None])  # two looks
        self.assertEqual(self.questions(conn), ["Red or blue? I recommend red."])

    def test_two_reported_questions_and_their_reworded_block_make_two_questions(self):
        conn, _, alerts = self.reported(("needs-decision", "Red or blue?"), ("needs-decision", "Round or square corners?"))
        line, _ = self.settle("HW:QUESTION\n1. Should the button be red, or\n   blue?\n2. Do the corners round off or stay square?\n", alerts)
        self.assertIsNone(line)
        self.assertEqual(self.questions(conn), ["Red or blue?", "Round or square corners?"])

    def test_a_reworded_screen_copy_of_a_reported_blocked_is_no_second_question(self):
        conn, _, alerts = self.reported(("blocked", "need a login"))
        line, _ = self.settle("HW:BLOCKED\nI cannot go on without a login to the staging\nsite.\n", alerts)
        self.assertIsNone(line)
        self.assertEqual(self.questions(conn), ["BLOCKED: need a login"])

    def test_a_reported_question_read_after_its_turn_was_settled_does_not_swallow_the_next_turns_question(self):
        self.reporting()

        def look(seq, screen):
            with (
                patch.object(self.z, "require_lock"),
                patch.object(self.z, "holds_lock", return_value=True),
                patch.object(self.z, "claim_watcher", return_value=True),
                patch.object(self.z, "live_agents", return_value={"qa:p1": {"agent_status": "idle", "state_change_seq": seq}}),
                patch.object(self.z, "read_screen", return_value=screen),
                patch.object(self.z.time, "sleep", side_effect=KeyboardInterrupt),
            ):  # one look, with an event or not
                try:
                    self.z.cmd_watch(["--once", "0.01"])
                except KeyboardInterrupt:
                    pass

        look(3, "HW:QUESTION\n1. Should the button be red or blue?\n")  # the turn ends: its screen block is Q1
        _load.report(self.root, "needs-decision", "Red or blue?")  # its report, read late
        look(3, "HW:QUESTION\n1. Should the button be red or blue?\n")
        look(5, "HW:QUESTION\n1. Round or square corners?\n")  # the next turn asks only on its screen
        self.assertIn("Round or square corners?", self.questions(self.z.db()))

    def test_a_reported_wait_is_logged_once_and_neither_nudged_nor_told(self):
        conn = self.reporting()
        _load.report(self.root, "waiting", "the full\nsuite")
        alerts = {}
        self.assertEqual(self.look_at_reports(conn, alerts), [])
        self.assertEqual(self.turn("⏺ Started the run." + self.INPUT_BOX, alerts, 4), (None, None, []))
        self.assertEqual(self.look_at_reports(conn, alerts), [])
        self.assertEqual(self.waits_logged(), ["S1 waiting: the full suite"])
        conn.execute("UPDATE sessions SET created_at='2000-01-01 00:00'")
        s = conn.execute("SELECT * FROM sessions").fetchone()
        with patch.object(self.z, "output_files_since", return_value=0), patch.object(self.z, "note_session_id"):
            (stall,) = self.z.health_events(conn, s, None, "idle", alerts)
            self.assertIn("STALL: waiting on the full suite, ", stall)
            self.assertEqual(self.z.health_events(conn, s, None, "idle", alerts), [])
        self.assertEqual(self.turn("⏺ The run passed." + self.INPUT_BOX, alerts, 5)[1][0], "nudge")  # a turn with no report
        self.assertNotIn("waiting", alerts[1])

    def test_watch_tells_a_report_while_the_worker_works(self):
        self.reporting()
        _load.report(self.root, "needs-decision", "Which greeting?")
        agent = {"agent_status": "working", "state_change_seq": 3}
        with (
            patch.object(self.z, "require_lock"),
            patch.object(self.z, "holds_lock", return_value=True),
            patch.object(self.z, "claim_watcher", return_value=True),
            patch.object(self.z, "live_agents", return_value={"qa:p1": agent}),
            patch.object(self.z, "read_screen", return_value="busy"),
        ):
            self.z.cmd_watch(["--once", "0.01"])
        self.assertIn("report: HW:QUESTION", self.output.getvalue())
        self.assertIn("Q1: Which greeting?", self.output.getvalue())

    def test_a_failed_watch_look_still_tells_its_report_once(self):
        self.reporting()
        _load.report(self.root, "needs-decision", "Which greeting?")
        agent = {"agent_status": "working", "state_change_seq": 3}
        looks = iter([RuntimeError("late failure")])

        def tick(*_):  # the first look fails after it has read the report; later ones pass
            if e := next(looks, None):
                raise e
            return []

        with (
            patch.object(self.z, "require_lock"),
            patch.object(self.z, "holds_lock", return_value=True),
            patch.object(self.z, "claim_watcher", return_value=True),
            patch.object(self.z, "live_agents", return_value={"qa:p1": agent}),
            patch.object(self.z, "read_screen", return_value="busy"),
            patch.object(self.z.hwconductor, "tick", side_effect=tick),
        ):
            self.z.cmd_watch(["--once", "0.01"])
        stored = [r[0] for r in self.z.db().execute("SELECT question FROM questions")]
        self.assertEqual(stored, ["Which greeting?"])
        self.assertEqual(self.output.getvalue().count("Q1: Which greeting?"), 1)

    def test_a_look_that_fails_after_a_commit_still_announces_the_question(self):
        self.reporting()
        _load.report(self.root, "needs-decision", "Which greeting?")
        agent = {"agent_status": "working", "state_change_seq": 3}
        looks = []

        def tick(c, *_):  # like the conductor's child runs: the first look commits, then fails
            looks.append(1)
            if len(looks) == 1:
                c.commit()
                raise RuntimeError("child run failed")
            return ["a later look"] if len(looks) >= 3 else []

        with (
            patch.object(self.z, "require_lock"),
            patch.object(self.z, "holds_lock", return_value=True),
            patch.object(self.z, "claim_watcher", return_value=True),
            patch.object(self.z, "live_agents", return_value={"qa:p1": agent}),
            patch.object(self.z, "read_screen", return_value="busy"),
            patch.object(self.z.hwconductor, "tick", side_effect=tick),
        ):
            self.z.cmd_watch(["--once", "0.01"])
        stored = [r[0] for r in self.z.db().execute("SELECT question FROM questions")]
        self.assertEqual(stored, ["Which greeting?"])
        self.assertEqual(self.output.getvalue().count("Q1: Which greeting?"), 1, "stored but never announced")

    def test_a_report_that_fails_to_be_stored_is_read_again(self):
        self.reporting()
        _load.report(self.root, "needs-decision", "Which greeting?")
        agent = {"agent_status": "working", "state_change_seq": 3}
        record, failed, sleeps = self.z.record_block, [], []

        def flaky(*a, **k):  # the first try to store it fails, as a locked database would
            if not failed:
                failed.append(1)
                raise RuntimeError("database is locked")
            return record(*a, **k)

        def sleep(_):  # a look that never reads the report again would loop forever: fail instead
            sleeps.append(1)
            if len(sleeps) > 5:
                raise AssertionError("the question was never stored in 5 more looks")

        with (
            patch.object(self.z, "require_lock"),
            patch.object(self.z, "holds_lock", return_value=True),
            patch.object(self.z, "claim_watcher", return_value=True),
            patch.object(self.z, "live_agents", return_value={"qa:p1": agent}),
            patch.object(self.z, "read_screen", return_value="busy"),
            patch.object(self.z, "record_block", side_effect=flaky),
            patch.object(self.z.time, "sleep", side_effect=sleep),
        ):
            self.z.cmd_watch(["--once", "0.01"])
        self.assertEqual([r[0] for r in self.z.db().execute("SELECT question FROM questions")], ["Which greeting?"])
        self.assertEqual(self.output.getvalue().count("Q1: Which greeting?"), 1)

    def test_a_screen_question_survives_a_later_failure_in_the_same_look(self):
        self.session()
        agent = {"agent_status": "idle", "state_change_seq": 3}
        looks = iter([RuntimeError("late failure")])

        def tick(*_):  # the first look fails after it has read the screen; later ones pass
            if e := next(looks, None):
                raise e
            return []

        with (
            patch.object(self.z, "require_lock"),
            patch.object(self.z, "holds_lock", return_value=True),
            patch.object(self.z, "claim_watcher", return_value=True),
            patch.object(self.z, "live_agents", return_value={"qa:p1": agent}),
            patch.object(self.z, "read_screen", return_value="HW:QUESTION\n1. Which greeting?"),
            patch.object(self.z.hwconductor, "tick", side_effect=tick),
        ):
            self.z.cmd_watch(["--once", "0.01"])
        stored = [r[0] for r in self.z.db().execute("SELECT question FROM questions")]
        self.assertEqual(stored, ["Which greeting?"], "announced, then rolled back")
        self.assertEqual(self.output.getvalue().count("Q1: Which greeting?"), 1)

    def test_a_broken_link_does_not_stop_the_stall_check(self):
        with tempfile.TemporaryDirectory() as wt:
            (Path(wt) / "out.txt").write_text("x")
            os.symlink(Path(wt) / "deleted", Path(wt) / "dist")
            self.assertEqual(self.z.output_files_since(wt, 0), 2)

    def test_wake_queue_keeps_events_until_acked_and_never_loops_forever(self):
        self.assertEqual(self.z.queue_add(["S1 finished", "S2 asks"]), ["[E1] S1 finished", "[E2] S2 asks"])
        with patch.object(self.z, "require_lock"):
            self.end_turns(2)
            self.assertEqual(len(self.z.deliver(self.z.due_by_turn)), 2)  # shown a 2nd time (a crash lost the 1st)
            self.end_turns(1)
            self.assertEqual(len(self.z.deliver(self.z.due_by_turn)), 2)  # a 3rd
            self.end_turns(5)
            self.assertEqual(self.z.deliver(self.z.due_by_turn), [])  # capped: a forgotten ack can't loop the hook
            self.assertEqual(len(self.z.queue_pending()), 2)  # but `start` still lists them
            self.z.cmd_ack(["E1"])
            self.assertEqual([e["id"] for e in self.z.queue_pending()], [2])
            self.z.cmd_ack(["--all"])
            self.assertEqual(self.z.queue_pending(), [])
            with self.assertRaises(SystemExit):
                self.z.cmd_ack(["E99"])
        self.assertFalse(hasattr(self.z, "queue_represent"))  # delivering has one way: deliver (queue_due, queue_delivered)

    def test_processes_writing_the_queue_at_once_keep_every_event_and_never_share_an_id(self):
        writer = (
            "import sys, types\n"
            "from pathlib import Path\n"
            "hw = types.ModuleType('hw'); hw.__file__ = sys.argv[1]\n"
            "exec(compile(Path(sys.argv[1]).read_text(), sys.argv[1], 'exec'), hw.__dict__)\n"
            "hw.require_lock = lambda: None\n"
            "for i in range(15):\n"
            "    line = hw.queue_add([f'{sys.argv[2]}-{i}'])[0]\n"
            "    print(line, flush=True)\n"
            "    hw.queue_turn_started()\n"
            "    hw.queue_end_turn()\n"
            "    if i % 2:\n"
            "        hw.cmd_ack([line.split()[0].strip('[]')])\n"
        )
        env = os.environ | {"HW_PROFILE_DIR": str(self.root)}
        running = [
            subprocess.Popen(
                [sys.executable, "-B", "-c", writer, str(HOME / "bin" / "hw"), name], env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True
            )
            for name in "abcd"
        ]
        said = []
        for p in running:
            out, err = p.communicate(timeout=120)
            self.assertEqual(p.returncode, 0, err)
            said += re.findall(r"^\[E(\d+)\] (\S+)$", out, re.M)
        self.assertEqual(sorted(int(i) for i, _ in said), list(range(1, 61)))
        self.assertEqual(sorted(e["text"] for e in self.z.queue_pending()), sorted(f"{n}-{i}" for n in "abcd" for i in range(0, 15, 2)))

    def test_processes_that_create_the_database_at_once_all_succeed(self):
        r = subprocess.run(
            [sys.executable, "-B", "-c", CREATE_AT_ONCE, str(HOME / "bin" / "hw"), str(self.root), "100"],
            env=os.environ | {"HW_PROFILE_DIR": str(self.root)},
            capture_output=True,
            text=True,
            timeout=600,
        )
        self.assertEqual((r.returncode, r.stdout), (0, ""), r.stderr[-3000:])

    def test_a_constraint_error_never_suggests_a_restore(self):
        conn = self.session()
        with self.assertRaises(sqlite3.IntegrityError) as broken:
            conn.execute("INSERT INTO sessions SELECT * FROM sessions")
        with patch.object(self.z.hwlib, "latest_copy", return_value=self.root / "copy.db"):
            line = self.z.hwlib.database_failure(broken.exception, self.z.DB_PATH)
        self.assertIn("UNIQUE constraint failed: sessions.id", line)
        self.assertIn("the database is intact", line)
        for never in ("restore", "cp ", "cannot be read"):
            self.assertNotIn(never, line)

    def test_an_adopted_session_takes_no_reserved_number(self):
        conn = self.session()
        reserved = self.z.reserve_session_number(conn)
        agent = {"workspace_id": "w9", "cwd": str(self.root)}
        with patch.object(self.z, "require_lock"), patch.object(self.z, "live_agents", return_value={"w9:p1": agent}):
            self.z.cmd_adopt(["w9:p1", "1"])
        self.assertEqual(conn.execute("SELECT id FROM sessions WHERE external=1").fetchone()[0], reserved + 1)

    def end_turns(self, n):
        """`n` turns of Herdwright begin (the user's prompt) and end (Stop)."""
        for _ in range(n):
            self.z.queue_turn_started()
            self.z.queue_end_turn()

    def test_watch_represents_unacked_events_before_anything_else(self):
        self.session()
        self.z.queue_add(["S1 T1 qa asked something"])
        self.end_turns(2)
        with (
            patch.object(self.z, "require_lock"),
            patch.object(self.z, "claim_watcher", return_value=True),
            patch.object(self.z, "live_agents", side_effect=AssertionError("must not poll")),
        ):
            self.assertTrue(self.z.cmd_watch(["--once"]))
        self.assertIn("[E1] (again, un-acked", self.output.getvalue())
        self.assertIn("asked something", self.output.getvalue())

    def test_watch_events_are_queued_with_ids(self):
        self.session()
        agent = {"agent_status": "idle", "state_change_seq": 10}
        with (
            patch.object(self.z, "require_lock"),
            patch.object(self.z, "holds_lock", return_value=True),
            patch.object(self.z, "claim_watcher", return_value=True),
            patch.object(self.z, "live_agents", return_value={"qa:p1": agent}),
            patch.object(self.z, "read_screen", return_value=self.DONE_SCREEN),
        ):
            self.z.cmd_watch(["--once", "0.01"])
        self.assertRegex(self.output.getvalue(), r"\[E1\] S1 T1 qa is idle")
        self.assertEqual(len(self.z.queue_pending()), 1)

    def test_one_failing_session_does_not_hide_the_others(self):
        conn = self.session()
        conn.execute(
            "INSERT INTO sessions(task_id,repo,base,branch,worktree,agent,workspace_id,pane_id,brief,plan,created_at,"
            "updated_at) SELECT task_id,repo,base,branch,worktree,'qa2','qa-ws','qa:p2',brief,plan,?,? FROM sessions",
            (self.z.now(), self.z.now()),
        )
        conn.execute("UPDATE sessions SET created_at=?", (self.z.now(),))
        conn.commit()
        _load.report(self.root, "blocked", "x")
        _load.report(self.root, "needs-decision", "Which greeting?", sid=2)
        record = self.z.record_block

        def broken_for_s1(conn, s, block, again=()):
            if s["id"] == 1:
                raise RuntimeError("S1's record cannot be stored")
            return record(conn, s, block, again)

        agent = {"agent_status": "working", "state_change_seq": 3}
        with (
            patch.object(self.z, "require_lock"),
            patch.object(self.z, "holds_lock", return_value=True),
            patch.object(self.z, "claim_watcher", return_value=True),
            patch.object(self.z, "live_agents", return_value={"qa:p1": agent, "qa:p2": agent}),
            patch.object(self.z, "read_screen", return_value="busy"),
            patch.object(self.z.time, "sleep", side_effect=InterruptedError("the look reported nothing")),
            patch.object(self.z, "record_block", broken_for_s1),
        ):
            self.assertTrue(self.z.cmd_watch(["--once", "0.01"]))
            self.assertNotIn("could not look", self.output.getvalue())  # once may pass: it is read again next look
            self.assertTrue(self.z.cmd_watch(["--once", "0.01"]))  # it lasts: told
            with self.assertRaises(InterruptedError):  # and only once
                self.z.cmd_watch(["--once", "0.01"])
        out = self.output.getvalue()
        self.assertIn("Q1: Which greeting?", out)
        self.assertEqual(len(re.findall(r"\[E\d+\] S1 T1 qa · the watcher could not look at this session", out)), 1, out)

    def test_pr_snapshot_gives_up_on_a_hanging_gh(self):
        bin_dir = self.root / "fake-bin"
        bin_dir.mkdir()
        (bin_dir / "gh").write_text("#!/bin/sh\nsleep 10\n")
        (bin_dir / "gh").chmod(0o755)
        started = time.monotonic()
        with patch.dict(os.environ, {"PATH": f"{bin_dir}:{os.environ['PATH']}"}), patch.object(self.z, "PR_READ_SECONDS", 0.5):
            self.assertIsNone(self.z.pr_snapshot("https://github.com/o/r/pull/1"))
        self.assertLess(time.monotonic() - started, 5)

    def test_model_and_effort_come_from_claude_json_capped_by_its_ceiling(self):
        self.assertEqual(self.z.pick_model("story"), (None, None))  # nothing set, nothing passed: Claude Code's own default
        self.config({"model": "claude-opus-5-5", "effort": "high", "effort_by_kind": {"bug": "medium", "design": "max"}})
        self.assertEqual(self.z.pick_model("bug"), ("claude-opus-5-5", "medium"))
        self.assertEqual(self.z.pick_model("design"), ("claude-opus-5-5", "high"))  # never above the ceiling
        self.assertEqual(self.z.pick_model("unlisted"), ("claude-opus-5-5", "high"))
        self.config({"effort_by_kind": {"design": "max"}})  # no ceiling set: the kind's effort as written, no model
        self.assertEqual((self.z.pick_model("design"), self.z.pick_model("bug")), ((None, "max"), (None, None)))
        self.config({"effort": "extreme"})
        with self.assertRaises(SystemExit):
            self.z.pick_model("bug")
        self.assertIn(
            "'extreme' is not an effort of Claude Code: low, medium, high, xhigh, max. Set it with `bin/hw configure --effort <effort>`", self.output.getvalue()
        )

    def test_max_running_counts_only_herdwrights_own_sessions_and_queues_the_rest(self):
        conn = self.session()  # one worker of Herdwright's, running in pane qa:p1
        self.config({})
        (self.root / "config" / "settings.json").write_text(json.dumps({"runtime": "claude"}))
        self.z.cmd_configure(["--max-sessions", "2"])  # as the assistant stores what the user asked for
        # the user's own Claude Code sessions in herdr: never counted
        users = {f"u:{i}": {"agent": "claude"} for i in range(5)}
        with patch.object(self.z, "live_agents", return_value=users | {"qa:p1": {"agent": "claude"}}):
            self.assertEqual(self.z.running_count(conn, "claude"), 2)  # the coordinator and its worker
            with self.assertRaises(SystemExit) as e:
                self.z.require_capacity(conn, 7, "claude", "qa")
            self.assertEqual(e.exception.code, 75)
            # recorded, so the watcher can say a slot is free when a session closes (hwconductor.waiting_for_slot)
            self.assertEqual(
                [tuple(r) for r in conn.execute("SELECT task_id, kind, text FROM events WHERE kind='queued'")], [(7, "queued", "qa waits for a slot")]
            )
            with self.assertRaises(SystemExit):  # with the spawn's arguments: kept, so the conductor can start it itself
                self.z.require_capacity(conn, 7, "claude", "qa", ["7", "repo=api", "hat=qa"])
            self.assertEqual(
                conn.execute("SELECT text FROM events WHERE kind='queued' ORDER BY id DESC").fetchone()[0],
                self.z.hwconductor.queue_text("qa", ["7", "repo=api", "hat=qa"]),
            )
            self.assertIn(
                "hw: queued: 2 of Herdwright's Claude Code sessions are open (the coordinator and its workers; your own are not counted", self.output.getvalue()
            )
            self.config({"max_running": 3})
            self.z.require_capacity(conn, 7, "claude", "qa")  # five sessions of the user's own do not hold the task back
        with patch.object(self.z, "live_agents", return_value=users):  # the worker's agent has gone: it holds no place
            self.assertEqual(self.z.running_count(conn, "claude"), 1)
        with patch.object(self.z, "live_agents", return_value={}):  # herdr can't be listed: the DB's word
            self.assertEqual(self.z.running_count(conn, "claude"), 2)
        conn.execute("UPDATE sessions SET status='closed'")
        conn.commit()
        with patch.object(self.z, "live_agents", return_value=users):
            self.assertEqual(self.z.running_count(conn, "claude"), 1)
            self.assertEqual(self.z.running_count(conn, "opencode"), 0)  # not the install's runtime: no coordinator on it
        self.config({})  # no limit set: nothing is queued
        self.z.require_capacity(conn, 7, "claude", "qa")

    def test_a_worker_waiting_on_the_user_holds_no_slot_unless_it_carried_on_working(self):
        conn = self.session()
        conn.execute("UPDATE sessions SET status='waiting_user'")
        conn.commit()
        (self.root / "config").mkdir(exist_ok=True)
        (self.root / "config" / "settings.json").write_text(json.dumps({"runtime": "claude"}))
        self.config({"max_running": 2})
        idle = {"qa:p1": {"agent": "claude", "agent_status": "idle"}}
        with patch.object(self.z, "live_agents", return_value=idle):
            self.assertEqual(self.z.running_count(conn, "claude"), 1)  # the coordinator only
            self.assertTrue(self.z.slot_free(conn))
            self.z.require_capacity(conn, 7, "claude", "qa")  # not queued
        with patch.object(self.z, "live_agents", return_value={"qa:p1": {"agent": "claude", "agent_status": "working"}}):
            self.assertEqual(self.z.running_count(conn, "claude"), 2)  # it asked and carried on: it works, so it counts
            self.assertFalse(self.z.slot_free(conn))
        with patch.object(self.z, "live_agents", return_value={}):  # herdr can't be listed: the DB's word, waiting is not working
            self.assertEqual(self.z.running_count(conn, "claude"), 1)

    def test_context_budget_check(self):
        self.z.HW_HOME = self.root / "home"
        self.z.HW_HOME.mkdir()
        (self.z.HW_HOME / "manual.md").write_text("word " * 60)
        (self.z.HW_HOME / "AGENTS.md").write_text("word " * 500)  # the repo file: maintain-context's own budget holds it
        (self.z.HW_HOME / "CLAUDE.md").write_text("@AGENTS.md\n")
        (self.root / "lessons.md").write_text("word " * 30)
        words, budget = self.z.context_words()
        self.assertEqual((words["manual.md"], words["lessons.md"], budget), (60, 30, 2500))
        self.assertFalse({"AGENTS.md", "CLAUDE.md"} & set(words))
        self.assertIn("94 of 2500 words", self.z.context_line())
        (self.root / "config").mkdir(exist_ok=True)
        (self.root / "config" / "settings.json").write_text('{"context_budget_words": 90}')
        self.assertIn("OVER BUDGET", self.z.context_line())
        (self.root / "config" / "settings.json").write_text('{"context_budget_words": 94}')
        self.assertNotIn("OVER BUDGET", self.z.context_line())

    def git_worktree(self):
        """A throwaway clone with an upstream, clean and pushed."""
        remote, work = self.root / "remote.git", self.root / "work"
        env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}
        for cmd in (["git", "init", "-q", "--bare", str(remote)], ["git", "init", "-q", "-b", "feature/qa", str(work)]):
            subprocess.run(cmd, check=True, env=env)
        (work / "a.txt").write_text("a")
        for cmd in (["add", "."], ["commit", "-qm", "a"], ["remote", "add", "origin", str(remote)], ["push", "-qu", "origin", "feature/qa"]):
            subprocess.run(["git", "-C", str(work), *cmd], check=True, env=env)
        return work, env

    def test_landed_work_test_lists_exactly_what_blocks_closing(self):
        conn = self.session()
        work, env = self.git_worktree()
        conn.execute("UPDATE sessions SET worktree=?", (str(work),))
        conn.commit()
        s = lambda: conn.execute("SELECT * FROM sessions").fetchone()
        self.assertEqual(self.z.landed_blockers(conn, s()), [])
        (work / "b.txt").write_text("b")
        (work / "a.txt").write_text("changed")
        subprocess.run(["git", "-C", str(work), "commit", "-qam", "local"], check=True, env=env)
        (work / "c.txt").write_text("c")
        conn.execute("UPDATE sessions SET pr_url='https://github.com/o/r/pull/1'")
        conn.execute("INSERT INTO questions(task_id,session_id,question,asked_at) VALUES (1,1,'q','now')")
        (self.root / "briefs").mkdir(exist_ok=True)
        (self.root / "briefs" / "T1-scratch-plan.md").write_text("- [x] a\n- [ ] b\n")
        with patch.object(self.z, "pr_snapshot", return_value={"state": "open", "reviews": 0, "checks": None}):
            blockers = self.z.landed_blockers(conn, s())
        text = "\n".join(blockers)
        for part in ("2 uncommitted file(s): b.txt, c.txt", "1 commit(s) not pushed", "PR still open", "plan has 1 of 2 steps left", "1 open question(s)"):
            self.assertIn(part, text)
        with patch.object(self.z, "pr_snapshot", return_value={"state": "merged", "reviews": 0, "checks": None}):
            self.assertNotIn("PR still open", "\n".join(self.z.landed_blockers(conn, s())))
        with patch.object(self.z, "pr_snapshot", return_value=None):
            self.assertIn("PR state unknown", "\n".join(self.z.landed_blockers(conn, s())))

    def test_a_clean_analyst_worktree_is_landed_and_closes(self):
        """An analyst lands nothing: the worktree it read, left as it found it, with its plan ticked, is closed as landed."""
        conn = self.session()
        work, _ = self.git_worktree()
        conn.execute("UPDATE sessions SET worktree=?, hat='analyst'", (str(work),))
        conn.commit()
        (self.root / "briefs").mkdir(exist_ok=True)
        (self.root / "briefs" / "T1-scratch-plan.md").write_text(
            "- [x] 1. Read. Done when: read (~5 min) Evidence: x\n- [x] 2. Run hw-employee finish and report (HW:DONE)\n"
        )
        s = lambda: conn.execute("SELECT * FROM sessions").fetchone()
        self.assertEqual(self.z.landed_blockers(conn, s()), [])
        (work / "notes.txt").write_text("left behind")
        self.assertIn("1 uncommitted file(s): notes.txt", "\n".join(self.z.landed_blockers(conn, s())))

    def test_an_analyst_brief_has_report_and_evidence_fields_and_no_pr_or_qa_lines(self):
        self.session()
        (self.root / "config").mkdir(exist_ok=True)
        (self.root / "config" / "projects.json").write_text(
            json.dumps({"worktree_root": str(self.root / "wt"), "repos": {"r": {"path": str(self.root / "r"), "role": "backend"}}})
        )
        self.z.cmd_brief(["T1", "repo=r", "base=main", "branch=b", "hat=analyst"])
        brief, profile = (self.root / "briefs" / "T1-r.md").read_text(), self.z.PROFILE_DIR
        self.assertEqual(self.z.hwlib.brief_report_file(brief), profile / "briefs" / "T1-r-report.md")
        self.assertEqual(self.z.hwlib.brief_evidence_folder(brief), profile / ".cache" / "evidence" / "T1")
        self.assertEqual(self.z.hwlib.brief_plan_file(brief), profile / "briefs" / "T1-r-plan.md")
        for heading in ("## Goal", "## Report", "## Plan", "## Definition of done"):
            self.assertIn(heading, brief)
        self.assertNotIn("{{", brief)
        for absent in ("## QA", "PR", "pull request", "push", "test that pins", "must fail first"):
            self.assertNotIn(absent, brief, absent)
        self.assertIn("`analysis` skill", brief)
        self.assertIn("brief takes hat=analyst or none", self.run_refused(["T1", "repo=r", "base=main", "branch=b", "hat=qa", "force"]))

    def run_refused(self, args):
        self.output.truncate(0)
        with self.assertRaises(SystemExit):
            self.z.cmd_brief(args)
        return self.output.getvalue()

    def test_unpushed_count_ignores_an_upstream_that_is_the_base_branch(self):
        conn = self.session()
        work, env = self.git_worktree()
        conn.execute("UPDATE sessions SET worktree=?", (str(work),))
        conn.commit()
        subprocess.run(["git", "-C", str(work), "branch", "-u", "origin/feature/qa"], check=True, env=env)
        s = conn.execute("SELECT * FROM sessions").fetchone()
        self.assertEqual(self.z.landed_blockers(conn, s), [])
        subprocess.run(["git", "-C", str(work), "checkout", "-qb", "feature/unpushed"], check=True, env=env)
        (work / "n.txt").write_text("n")
        subprocess.run(["git", "-C", str(work), "add", "."], check=True, env=env)
        subprocess.run(["git", "-C", str(work), "commit", "-qm", "n"], check=True, env=env)
        subprocess.run(["git", "-C", str(work), "branch", "-u", "origin/feature/qa"], check=True, env=env)  # upstream = another branch
        self.assertIn("1 commit(s) not pushed", "\n".join(self.z.landed_blockers(conn, s)))

    def test_work_merged_into_the_main_checkouts_branch_is_not_unpushed(self):
        conn = self.session()
        main, env = self.git_worktree()  # the repo's own folder, on a branch with an upstream
        wt = self.root / "wt"
        git = lambda path, *a: subprocess.run(["git", "-C", str(path), *a], check=True, env=env, capture_output=True)
        git(main, "worktree", "add", "-q", "-b", "feature/done", str(wt))
        (wt / "n.txt").write_text("n")
        git(wt, "add", ".")
        git(wt, "commit", "-qm", "n")
        conn.execute("UPDATE sessions SET worktree=?", (str(wt),))
        conn.commit()
        s = conn.execute("SELECT * FROM sessions").fetchone()
        (self.root / "config").mkdir(exist_ok=True)
        (self.root / "config" / "projects.json").write_text(json.dumps({"repos": {"scratch": {"path": str(main)}}}))
        self.assertEqual(self.z.main_checkout_heads("scratch", wt), ["refs/heads/feature/qa"])
        self.assertIn("1 commit(s) not pushed", "\n".join(self.z.landed_blockers(conn, s)))
        git(main, "merge", "-q", "feature/done")  # merged into the local-only branch: nothing is lost by removing wt
        self.assertEqual(self.z.landed_blockers(conn, s), [])
        self.assertEqual(self.z.main_checkout_heads("unknown", wt), [])

    def test_close_refuses_unlanded_worktree_but_keep_worktree_closes_the_session(self):
        conn = self.session()
        work, _ = self.git_worktree()
        (work / "dirty.txt").write_text("x")
        conn.execute("UPDATE sessions SET worktree=?", (str(work),))
        conn.commit()
        conn.close()
        with patch.object(self.z, "require_lock"), patch.object(self.z, "project", return_value={}), patch.object(self.z, "close_workspace") as close_ws:
            with self.assertRaises(SystemExit):
                self.z.cmd_close(["1"])
            self.assertIn("not landed", self.output.getvalue())
            self.assertIn("dirty.txt", self.output.getvalue())
            close_ws.assert_not_called()
            self.z.cmd_close(["1", "keep-worktree"])
        self.assertIn("note: S1 is not landed yet", self.output.getvalue())
        close_ws.assert_called_once()
        self.assertTrue(work.exists())

    def test_close_refuses_a_session_that_reported_done_before_it_ran_finish(self):
        """T312: a build printed HW:DONE without `hw-employee finish`; closing it (keep-worktree, as every hat session is
        closed) left the finish line unticked, so review and QA were refused until a new build ran only `finish`."""
        conn = self.session()
        conn.execute("UPDATE sessions SET hat='build', status='finished'")
        conn.commit()
        with patch.object(self.z, "require_lock"), patch.object(self.z, "project", return_value={}), patch.object(self.z, "close_workspace") as close_ws:
            for extra in ([], ["keep-worktree"], ["keep-worktree", "force"]):
                with self.assertRaises(SystemExit):
                    self.z.cmd_close(["1", *extra])
            close_ws.assert_not_called()
            refusal = self.output.getvalue()
            self.assertIn("S1 reported HW:DONE but has not run `hw-employee finish`", refusal)
            self.assertIn("force-unfinished", refusal)
            self.assertEqual(conn.execute("SELECT status FROM sessions").fetchone()[0], "finished")
            conn.execute("INSERT INTO events(task_id,ts,kind,text) VALUES (1,'now','finish','S1 build')")
            conn.commit()
            self.z.cmd_close(["1", "keep-worktree"])
            close_ws.assert_called_once()
            conn.execute(
                "INSERT INTO sessions(task_id,repo,base,branch,worktree,agent,workspace_id,pane_id,hat,status,"
                "created_at,updated_at) VALUES (1,'scratch','main','b',?,'b2','b2-ws','b2:p1','build','finished',"
                "'2000-01-01 00:00','2000-01-01 00:00')",
                (str(self.root),),
            )
            conn.commit()
            self.z.cmd_close(["2", "keep-worktree", "force-unfinished"])
        self.assertEqual([r[0] for r in conn.execute("SELECT status FROM sessions ORDER BY id")], ["closed", "closed"])

    def test_close_refuses_an_analyst_that_reported_done_before_it_ran_finish(self):
        """An analyst's `finish` is what checks its report: closing on its DONE alone would skip that check."""
        conn = self.session()
        conn.execute("UPDATE sessions SET hat='analyst', status='finished'")
        conn.commit()
        with patch.object(self.z, "require_lock"), patch.object(self.z, "project", return_value={}), patch.object(self.z, "close_workspace") as close_ws:
            with self.assertRaises(SystemExit):
                self.z.cmd_close(["1", "keep-worktree"])
            close_ws.assert_not_called()
            self.assertIn("S1 reported HW:DONE but has not run `hw-employee finish`", self.output.getvalue())
            conn.execute("INSERT INTO events(task_id,ts,kind,text) VALUES (1,'now','finish','S1 analyst')")
            conn.commit()
            self.z.cmd_close(["1", "keep-worktree"])
            close_ws.assert_called_once()
        self.assertEqual(conn.execute("SELECT status FROM sessions").fetchone()[0], "closed")

    def test_pr_snapshot_reads_github_only(self):
        gh = json.dumps({"state": "OPEN", "reviews": [{}], "comments": [{}, {}], "statusCheckRollup": [{"conclusion": "SUCCESS"}, {"conclusion": "FAILURE"}]})
        with patch.object(self.z.hwlib, "run_bounded", return_value=subprocess.CompletedProcess([], 0, gh, "")):
            self.assertEqual(
                self.z.pr_snapshot("https://github.com/o/r/pull/1"),
                {"state": "open", "reviews": 3, "checks": "failing", "review_decision": None, "mergeable": None},
            )
        with patch.object(self.z.hwlib, "run_bounded", return_value=subprocess.CompletedProcess([], 1, "", "no")):
            self.assertIsNone(self.z.pr_snapshot("https://github.com/o/r/pull/1"))
        with patch.object(self.z.hwlib, "run_bounded") as run:
            for other in ("https://example.com/x", "https://bitbucket.org/ws/repo/pull-requests/7"):
                self.assertIsNone(self.z.pr_snapshot(other))
            run.assert_not_called()

    def test_status_reads_pr_data_without_calling_gh(self):
        conn = self.session()
        conn.execute("UPDATE sessions SET pr_url='https://github.com/acme/web-app/pull/1', status='finished'")
        conn.commit()

        def no_gh(cmd, *a, **kw):
            if cmd and cmd[0] == "gh":
                raise AssertionError("status called gh")
            return subprocess.CompletedProcess(cmd, 1, "", "")

        with patch.object(self.z, "run", side_effect=no_gh), patch.object(self.z.hwlib, "run_bounded", side_effect=no_gh):
            self.assertIn("PR https://github.com/acme/web-app/pull/1", self.z.render_status(conn, live={}))

    def test_pr_snapshot_and_hw_pr_ask_gh_the_same_fields(self):
        asked = []

        def gh(cmd, *a, **kw):
            if "--json" in cmd:  # a failed look also asks `gh auth status` (hwpr.setup_hint)
                asked.append(cmd[cmd.index("--json") + 1])
            return subprocess.CompletedProcess(cmd, 1, "", "no")

        with patch.object(self.z.hwlib, "run_bounded", side_effect=gh):
            self.z.pr_snapshot("https://github.com/acme/web-app/pull/1")
        pr = _load.load("hw-pr")
        with patch.object(pr.hwlib, "run_bounded", side_effect=lambda cmd, **kw: (gh(cmd), pr.hwlib.Result(1, "", "no"))[1]):
            with self.assertRaises(pr.PrLookupError):
                pr.fetch("https://github.com/acme/web-app/pull/1")
        self.assertEqual(len(asked), 2)
        self.assertEqual(asked[0], asked[1])

    def test_pr_poll_stores_what_status_shows(self):
        conn = self.session()
        conn.execute("UPDATE sessions SET pr_url='https://github.com/acme/web-app/pull/1', status='finished'")
        conn.commit()
        s = lambda: conn.execute("SELECT * FROM sessions").fetchone()
        snap = {"state": "open", "reviews": 1, "checks": "failing", "review_decision": "APPROVED", "mergeable": "CONFLICTING"}
        with patch.object(self.z, "PR_POLL_SECONDS", 0), patch.object(self.z, "pr_snapshot", return_value=snap):
            self.z.pr_events(conn, s(), {})
        seen = json.loads(s()["pr_seen"])
        self.assertEqual(
            {k: seen[k] for k in ("checks", "review_decision", "mergeable")}, {"checks": "failing", "review_decision": "APPROVED", "mergeable": "CONFLICTING"}
        )
        self.assertTrue(seen["at"])
        with patch.object(self.z, "PR_POLL_SECONDS", 0), patch.object(self.z, "pr_snapshot", return_value=dict(snap, state="merged", checks="passing")):
            self.z.pr_events(conn, s(), {})
        self.assertEqual(json.loads(s()["pr_seen"])["checks"], "passing")  # the last look, at the merge, is kept

    def test_status_shows_one_pr_line_per_session(self):
        conn = self.session()
        conn.execute("UPDATE sessions SET pr_url='https://github.com/acme/web-app/pull/1', status='finished'")
        conn.commit()
        self.assertIn("- S1 PR state unknown · not polled yet", self.z.render_status(conn, live={}))
        seen = {"checks": "failing", "review_decision": "CHANGES_REQUESTED", "mergeable": "CONFLICTING", "at": "2026-12-03 10:00"}
        conn.execute("UPDATE sessions SET pr_state='open', pr_seen=?", (json.dumps(seen),))
        status = self.z.render_status(conn, live={})
        self.assertIn("- S1 PR open · checks failing · review changes-requested · mergeable no · polled 2026-12-03 10:00", status)
        self.assertEqual(status.count("- S1 PR "), 1)
        conn.execute("UPDATE sessions SET pr_seen=NULL, external=1")
        self.assertIn("- S1 PR open · not polled (external session)", self.z.render_status(conn, live={}))
        conn.execute("UPDATE sessions SET pr_url=NULL")
        self.assertNotIn("- S1 PR ", self.z.render_status(conn, live={}))

    def test_pr_polling_reports_merge_new_reviews_and_failing_checks_only(self):
        conn = self.session()
        conn.execute("UPDATE sessions SET pr_url='https://github.com/o/r/pull/1', status='finished'")
        conn.commit()
        s = lambda: conn.execute("SELECT * FROM sessions").fetchone()
        alerts = {}
        snaps = iter(
            [
                {"state": "open", "reviews": 1, "checks": "pending"},  # baseline: silent
                {"state": "open", "reviews": 1, "checks": "pending"},  # unchanged: silent
                {"state": "open", "reviews": 3, "checks": "failing"},  # 2 new + failing
                {"state": "open", "reviews": 3, "checks": "failing"},  # same failure: silent
                {"state": "merged", "reviews": 3, "checks": "passing"},
            ]
        )
        with patch.object(self.z, "PR_POLL_SECONDS", 0), patch.object(self.z, "pr_snapshot", side_effect=lambda url: next(snaps)):
            self.assertEqual(self.z.pr_events(conn, s(), alerts), [])
            self.assertEqual(self.z.pr_events(conn, s(), alerts), [])
            lines = self.z.pr_events(conn, s(), alerts)
            self.assertIn("2 new review(s)/comment(s)", lines[0])
            self.assertIn("failing checks", lines[1])
            self.assertEqual(self.z.pr_events(conn, s(), alerts), [])
            merged = self.z.pr_events(conn, s(), alerts)
            self.assertIn("was merged", merged[0])
        self.assertEqual(conn.execute("SELECT pr_state FROM sessions").fetchone()[0], "merged")
        self.assertIsNone(conn.execute(self.z.OPEN_PRS).fetchone())  # no longer polled or tracked
        with patch.object(self.z, "PR_POLL_SECONDS", 300), patch.object(self.z, "pr_snapshot", side_effect=AssertionError):
            self.assertEqual(self.z.pr_events(conn, s(), {1: {"pr_at": self.z.time.time()}}), [])  # slow interval

    def test_watch_polls_prs_of_finished_sessions_and_has_tracked_work(self):
        conn = self.session()
        conn.execute("UPDATE sessions SET pr_url='https://github.com/o/r/pull/1', status='finished'")
        conn.commit()
        self.assertTrue(self.z.has_tracked_work())
        with (
            patch.object(self.z, "require_lock"),
            patch.object(self.z, "holds_lock", return_value=True),
            patch.object(self.z, "claim_watcher", return_value=True),
            patch.object(self.z, "PR_POLL_SECONDS", 0),
            patch.object(self.z, "live_agents", return_value={}),
            patch.object(self.z, "pr_snapshot", return_value={"state": "closed", "reviews": 0, "checks": None}),
        ):
            self.assertTrue(self.z.cmd_watch(["--once", "0.01"]))
        self.assertIn("was closed", self.output.getvalue())
        self.assertFalse(self.z.has_tracked_work())

    def test_watch_runs_the_conductor_each_pass_and_reports_its_wakes(self):
        conn = self.session()
        conn.execute("UPDATE sessions SET pr_url='https://github.com/o/r/pull/1', status='finished'")
        conn.commit()
        with (
            patch.object(self.z, "require_lock"),
            patch.object(self.z, "holds_lock", return_value=True),
            patch.object(self.z, "claim_watcher", return_value=True),
            patch.object(self.z, "PR_POLL_SECONDS", 0),
            patch.object(self.z, "live_agents", return_value={}),
            patch.object(self.z, "pr_snapshot", return_value={"state": "open", "reviews": 0, "checks": None}),
            patch.object(self.z.hwconductor, "tick", return_value=["S9 conductor wake"]) as tick,
        ):
            self.assertTrue(self.z.cmd_watch(["--once", "0.01"]))
        self.assertIn("S9 conductor wake", self.output.getvalue())
        self.assertIs(tick.call_args.args[2], self.z.hw_cli)

    def test_hw_cli_runs_the_real_bin_hw_and_returns_code_and_output(self):
        done = subprocess.CompletedProcess([], 4, "out ", "err")
        with patch.object(self.z, "run", return_value=done) as run:
            self.assertEqual(self.z.hw_cli(["lock", "status"]), (4, "out err"))
        self.assertEqual(run.call_args.args[0][1:], [str(self.z.HW_HOME / "bin" / "hw"), "lock", "status"])

    # ---- cleanup at close

    def git(self, path, *args):
        return subprocess.run(["git", "-C", str(path), "-c", "user.name=t", "-c", "user.email=t@t", *args], check=True, capture_output=True, text=True).stdout

    def repo_with_worktree(self):
        repo = self.root / "repo"
        repo.mkdir()
        self.git(repo, "init", "-b", "main")
        (repo / "a.txt").write_text("a")
        self.git(repo, "add", "."), self.git(repo, "commit", "-m", "init")
        remote = self.root / "origin.git"
        subprocess.run(["git", "init", "-q", "--bare", str(remote)], check=True)
        self.git(repo, "remote", "add", "origin", str(remote)), self.git(repo, "push", "-q", "origin", "main")
        wt = self.root / "wt"
        self.git(repo, "worktree", "add", "-b", "feature/x", str(wt))
        return repo, wt

    def closing(self, conn, repo, *args, in_place=False):
        proj = {"path": str(repo), **({"worktrees": False} if in_place else {})}
        with (
            patch.object(self.z, "db", return_value=conn),
            patch.object(self.z, "require_lock"),
            patch.object(self.z, "project", return_value=proj),
            patch.object(self.z, "close_workspace"),
            patch.object(self.z, "read_screen"),
        ):
            self.z.cmd_close(["S1", *args])

    def worktree_session(self, repo, wt, scratch=None):
        conn = self.session()
        conn.execute("UPDATE sessions SET repo='r', worktree=?, scratch=? WHERE id=1", (str(wt), scratch))
        conn.commit()
        return conn

    def status(self, conn):
        return conn.execute("SELECT status FROM sessions WHERE id=1").fetchone()[0]

    def test_close_removes_a_landed_worktree_even_without_an_upstream(self):
        repo, wt = self.repo_with_worktree()  # branch is in origin/main, no upstream of its own
        conn = self.worktree_session(repo, wt)
        self.closing(conn, repo)
        self.assertFalse(wt.exists())
        self.assertEqual(self.status(conn), "closed")
        self.assertIn("removed worktree", self.output.getvalue())

    def test_close_removes_a_landed_worktree_that_holds_only_the_cache_folders_of_test_runs(self):
        """`__pycache__/` in a project whose `.gitignore` does not name it kept the worktree until the
        user approved a forced removal. Any other untracked file still keeps it."""
        repo, wt = self.repo_with_worktree()
        (wt / "__pycache__").mkdir()
        (wt / "__pycache__" / "a.cpython-314.pyc").write_text("cache")
        (wt / "left.txt").write_text("work")
        conn = self.worktree_session(repo, wt)
        s = conn.execute("SELECT * FROM sessions").fetchone()
        self.assertEqual(self.z.landed_blockers(conn, s), ["1 uncommitted file(s): left.txt"])
        (wt / "left.txt").unlink()
        self.assertEqual(self.z.landed_blockers(conn, s), [])
        self.closing(conn, repo)
        self.assertFalse(wt.exists())
        self.assertIn("removed worktree", self.output.getvalue())

    def test_close_removes_a_landed_worktree_whose_only_leftover_is_the_finish_tick(self):
        """T416: `hw-employee finish` ticks the plan's last line after the build's last commit, so every merged build
        left its worktree behind for that one tick. Any other edit, or another file, still keeps it."""
        repo, wt = self.repo_with_worktree()
        plan_text = "# P\n- [x] 1. Build. Done when: built ~5 min Evidence: x\n- [ ] Run hw-employee finish and report (HW:DONE)\n"
        plan = wt / "plan.md"
        plan.write_text(plan_text)
        self.git(wt, "add", "."), self.git(wt, "commit", "-m", "build"), self.git(wt, "push", "-q", "origin", "feature/x")
        self.z.hwlib.tick_step(plan, self.z.hwlib.finish_step(self.z.hwlib.read_steps(plan)))
        conn = self.worktree_session(repo, wt)
        s = conn.execute("SELECT * FROM sessions").fetchone()
        plan.write_text(plan.read_text() + "more\n")
        self.assertEqual(self.z.landed_blockers(conn, s), ["1 uncommitted file(s): plan.md"])
        plan.write_text(plan_text.replace("- [ ] Run", "- [x] Run"))
        (wt / "left.txt").write_text("work")
        self.assertEqual(self.z.landed_blockers(conn, s), ["1 uncommitted file(s): left.txt"])
        (wt / "left.txt").unlink()
        self.assertEqual(self.z.landed_blockers(conn, s), [])
        self.closing(conn, repo)
        self.assertFalse(wt.exists())
        self.assertIn("removed worktree", self.output.getvalue())

    def test_close_handles_an_uncommitted_deleted_or_changed_png(self):
        """T532: finish_tick_only read the PNG from `git show` as UTF-8, so `close` died with UnicodeDecodeError."""
        repo, wt = self.repo_with_worktree()
        png = b"\x89PNG\r\n\x1a\n\x00"
        for name in ("gone.png", "changed.png"):
            (wt / name).write_bytes(png)
        self.git(wt, "add", "."), self.git(wt, "commit", "-m", "images"), self.git(wt, "push", "-q", "origin", "feature/x")
        (wt / "gone.png").unlink()
        (wt / "changed.png").write_bytes(png + b"\x89")
        conn = self.worktree_session(repo, wt)
        with self.assertRaises(SystemExit):
            self.closing(conn, repo)
        self.assertIn("2 uncommitted file(s): changed.png, gone.png", self.output.getvalue())
        self.assertEqual(self.status(conn), "running")
        self.closing(conn, repo, "keep-worktree")
        self.assertEqual(self.status(conn), "closed")
        self.assertTrue(wt.exists())
        self.closing(conn, repo, "force")
        self.assertFalse(wt.exists())

    def test_close_keeps_a_worktree_with_unpushed_commits(self):
        repo, wt = self.repo_with_worktree()
        (wt / "b.txt").write_text("b")
        self.git(wt, "add", "."), self.git(wt, "commit", "-m", "work")
        conn = self.worktree_session(repo, wt)
        with self.assertRaises(SystemExit):
            self.closing(conn, repo)
        self.assertIn("1 commit(s) not pushed", self.output.getvalue())
        self.assertTrue(wt.exists())
        self.assertEqual(self.status(conn), "running")
        self.closing(conn, repo, "keep-worktree")
        self.assertTrue(wt.exists())
        self.assertEqual(self.status(conn), "closed")

    def scratch_session(self, name="T1-qa"):
        folder = self.root / "folder"
        scratch = folder / name
        scratch.mkdir(parents=True)
        conn = self.session()
        conn.execute("UPDATE sessions SET repo='docs', worktree=?, scratch=? WHERE id=1", (str(folder), str(scratch)))
        conn.commit()
        return folder, scratch, conn

    def test_close_removes_scratch_but_not_the_project_folder(self):
        folder, scratch, conn = self.scratch_session()
        clone = scratch / "clone"
        self.git(scratch, "init", "-b", "main", str(clone))
        (clone / "big.bin").write_text("x")
        self.git(clone, "add", "."), self.git(clone, "commit", "-m", "mine")
        remote = self.root / "origin.git"
        subprocess.run(["git", "init", "-q", "--bare", str(remote)], check=True)
        self.git(clone, "remote", "add", "origin", str(remote)), self.git(clone, "push", "-q", "origin", "main")
        (folder / "keep.md").write_text("docs")
        self.closing(conn, folder, in_place=True)
        self.assertFalse(scratch.exists())
        self.assertTrue((folder / "keep.md").exists())
        self.assertEqual(self.status(conn), "closed")
        # a folder that is gone is no session's scratch any more (hwlib.session_scratch)
        self.assertEqual(self.z.hwlib.session_scratch(conn, folder), [])

    def test_close_removes_an_empty_scratch_folder(self):
        folder, scratch, conn = self.scratch_session()
        self.closing(conn, folder, in_place=True)
        self.assertFalse(scratch.exists())
        self.assertIn("removed scratch", self.output.getvalue())
        self.assertEqual(self.status(conn), "closed")
        self.assertEqual(self.z.hwlib.session_scratch(conn, folder), [])

    def test_close_removes_scratch_holding_only_cache_folders(self):
        folder, scratch, conn = self.scratch_session()
        cache = scratch / "__pycache__"
        cache.mkdir()
        (cache / "a.cpython-314.pyc").write_text("cache")
        self.closing(conn, folder, in_place=True)
        self.assertFalse(scratch.exists())
        self.assertEqual(self.status(conn), "closed")

    def test_close_forgets_a_scratch_folder_that_was_gone_before_it_ran(self):
        """Removed by hand before `close`, the folder stayed recorded, and one made later under its name counted."""
        folder, scratch, conn = self.scratch_session()
        scratch.rmdir()
        self.closing(conn, folder, in_place=True)
        self.assertEqual(self.status(conn), "closed")
        self.assertEqual(self.z.hwlib.session_scratch(conn, folder), [])

    def test_close_keeps_scratch_clone_with_unpushed_commits(self):
        folder, scratch, conn = self.scratch_session()
        clone = scratch / "pr-1"
        self.git(scratch, "init", "-b", "main", str(clone))
        (clone / "f").write_text("f")
        self.git(clone, "add", "."), self.git(clone, "commit", "-m", "mine")
        self.closing(conn, folder, in_place=True)
        self.assertTrue(clone.exists())
        self.assertIn("pr-1: commits not on any remote", self.output.getvalue())
        self.assertEqual(self.status(conn), "closed")
        self.assertEqual(self.z.hwlib.session_scratch(conn, folder), [str(scratch)])  # kept, so still its scratch

    def test_close_keeps_scratch_clone_with_uncommitted_changes(self):
        folder, scratch, conn = self.scratch_session()
        clone = scratch / "pr-1"
        self.git(scratch, "init", "-b", "main", str(clone))
        (clone / "f").write_text("f")
        self.git(clone, "add", "."), self.git(clone, "commit", "-m", "mine")
        (clone / "f").write_text("changed")
        self.closing(conn, folder, in_place=True)
        self.assertTrue(clone.exists())
        self.assertIn("pr-1: uncommitted changes", self.output.getvalue())
        self.assertEqual(self.status(conn), "closed")
        self.assertEqual(self.z.hwlib.session_scratch(conn, folder), [str(scratch)])  # kept, so still its scratch

    def test_close_keeps_scratch_holding_only_a_plain_file(self):
        """A worker's report written straight into the scratch folder is not deleted unseen (issue #31)."""
        folder, scratch, conn = self.scratch_session(name="T1-qa")
        report = scratch / "review-findings.md"
        report.write_text("findings")
        self.closing(conn, folder, in_place=True)
        self.assertTrue(report.exists())
        self.assertIn("kept scratch", self.output.getvalue())
        self.assertIn("review-findings.md: file outside a git repo", self.output.getvalue())
        self.assertEqual(self.status(conn), "closed")
        self.assertEqual(self.z.hwlib.session_scratch(conn, folder), [str(scratch)])  # kept, so still its scratch

    def test_close_keeps_scratch_holding_a_plain_file_in_a_subfolder(self):
        folder, scratch, conn = self.scratch_session(name="T1-qa")
        notes = scratch / "notes"
        notes.mkdir()
        report = notes / "report.md"
        report.write_text("findings")
        self.closing(conn, folder, in_place=True)
        self.assertTrue(report.exists())
        self.assertIn("kept scratch", self.output.getvalue())
        self.assertIn("notes/report.md: file outside a git repo", self.output.getvalue())
        self.assertEqual(self.status(conn), "closed")

    def test_scratch_outside_its_project_or_oddly_named_is_never_deleted(self):
        folder, scratch, conn = self.scratch_session(name="notes")
        self.closing(conn, folder, in_place=True)
        self.assertTrue(scratch.exists())
        conn.execute("UPDATE sessions SET scratch=? WHERE id=1", (str(self.root),))
        self.assertIsNone(self.z.own_scratch(conn.execute("SELECT * FROM sessions").fetchone()))

    def watch_once(self, *args):
        with patch.object(self.z, "require_lock"), patch.object(self.z, "holds_lock", return_value=True), patch.object(self.z, "live_agents", return_value={}):
            self.z.cmd_watch(["--once", *args])

    def task(self, conn, status="active", title="QA"):
        cur = conn.execute("INSERT INTO tasks(title,status,created_at,updated_at) VALUES (?,?,'2026-10-26 12:00','2026-10-26 12:00')", (title, status))
        conn.commit()
        return cur.lastrowid

    def question(self, conn, task_id=1, status="open"):
        cur = conn.execute("INSERT INTO questions(task_id,question,status,asked_at) VALUES (?,'Ship it?',?,'2026-10-26 12:00')", (task_id, status))
        conn.commit()
        return cur.lastrowid

    def test_herdr_agents_tell_unreachable_from_none_running(self):
        listing = lambda agents: subprocess.CompletedProcess([], 0, json.dumps({"result": {"agents": agents}}), "")
        with patch.object(self.z.hwrunner, "run", return_value=listing([{"pane_id": "w1:p1", "agent_status": "idle"}])):
            self.assertEqual(self.z.herdr_agents(), {"w1:p1": {"pane_id": "w1:p1", "agent_status": "idle"}})
        with patch.object(self.z.hwrunner, "run", return_value=listing([])):
            self.assertEqual(self.z.herdr_agents(), {})
        for unreachable in (
            subprocess.CompletedProcess([], 1, "", "server_unavailable"),
            subprocess.CompletedProcess([], 0, "not json", ""),
            subprocess.CompletedProcess([], 0, "{}", ""),
            FileNotFoundError("herdr"),
        ):
            with self.subTest(unreachable=unreachable):
                effect = {"side_effect": unreachable} if isinstance(unreachable, Exception) else {"return_value": unreachable}
                with patch.object(self.z.hwrunner, "run", **effect):
                    self.assertIsNone(self.z.herdr_agents())
                    self.assertEqual(self.z.live_agents(), {})

    # ---- T401 (fault drill second tier, F5 to F11)

    def gone_session(self, status="running", external=0):
        conn = self.session()
        conn.execute("UPDATE sessions SET status=?, external=?", (status, external))
        conn.commit()
        return conn, conn.execute("SELECT * FROM sessions").fetchone()

    def look_gone(self, conn, s, alerts, live, looks, answer=(0, "closed S1\n")):
        """`looks` looks of the watcher's gone check with herdr listing `live`: (event lines, hw_cli calls)."""
        with patch.object(self.z, "hw_cli", return_value=answer) as cli:
            lines = [line for _ in range(looks) for line in self.z.gone_events(conn, s, live, alerts)]
        return lines, [c.args[0] for c in cli.call_args_list]

    OTHER = {"w9:p9": {"agent_status": "working"}}  # herdr answered: the coordinator's own pane is listed

    def test_a_session_whose_agent_stays_gone_is_closed_with_one_event(self):
        conn, _ = self.gone_session()
        for status in ("running", "waiting_user"):
            with self.subTest(status=status):
                conn.execute("UPDATE sessions SET status=?", (status,))
                s, alerts, n = conn.execute("SELECT * FROM sessions").fetchone(), {}, self.z.GONE_LOOKS
                lines, calls = self.look_gone(conn, s, alerts, self.OTHER, n - 1)
                self.assertEqual((lines, calls), ([], []))
                lines, calls = self.look_gone(conn, s, alerts, self.OTHER, 3)
                self.assertEqual(calls, [["close", "S1", "keep-worktree", "keep-scratch"]])
                self.assertEqual(lines, [f"S1 T1 qa · GONE: its agent has been gone for {n} looks; closed the session, worktree kept at {self.root}"])

    def test_a_gone_session_that_cannot_be_closed_is_reported_once(self):
        conn, s = self.gone_session()
        lines, calls = self.look_gone(conn, s, {}, self.OTHER, self.z.GONE_LOOKS + 3, answer=(1, "hw: S1 is not landed …\n  - more\n"))
        self.assertEqual(len(calls), 1)
        self.assertEqual(len(lines), 1)
        self.assertIn("could not be closed: hw: S1 is not landed …", lines[0])

    def test_a_pane_seen_again_starts_the_gone_count_over(self):
        conn, s = self.gone_session()
        alerts, n = {}, self.z.GONE_LOOKS
        self.look_gone(conn, s, alerts, self.OTHER, n - 1)
        self.look_gone(conn, s, alerts, self.OTHER | {"qa:p1": {"agent_status": "working"}}, 1)
        self.assertEqual(self.look_gone(conn, s, alerts, self.OTHER, n - 1), ([], []))

    def test_no_session_is_closed_while_herdr_cannot_be_reached(self):
        conn, s = self.gone_session()
        alerts, n = {}, self.z.GONE_LOOKS
        with patch.object(self.z, "herdr_agents", return_value=None):
            unreachable = self.z.live_agents()
        self.assertEqual(dict(unreachable), {})
        self.assertEqual(self.look_gone(conn, s, alerts, unreachable, 2 * n), ([], []))
        self.assertEqual(self.look_gone(conn, s, alerts, self.OTHER, n - 1), ([], []))  # a look without herdr counts nothing

    def test_a_session_is_closed_when_herdr_answers_with_no_agent_at_all(self):
        conn, s = self.gone_session()
        with patch.object(self.z, "herdr_agents", return_value={}):
            none_running = self.z.live_agents()
        lines, calls = self.look_gone(conn, s, {}, none_running, self.z.GONE_LOOKS)
        self.assertEqual(len(lines), 1)
        self.assertIn("GONE", lines[0])
        self.assertEqual(len(calls), 1)

    def test_an_external_session_whose_pane_is_gone_is_not_closed(self):
        conn, s = self.gone_session(external=1)
        self.assertEqual(self.look_gone(conn, s, {}, self.OTHER, 2 * self.z.GONE_LOOKS), ([], []))
        agent = {"agent_status": "working", "state_change_seq": 1}
        with (
            patch.object(self.z, "require_lock"),
            patch.object(self.z, "holds_lock", return_value=True),
            patch.object(self.z, "claim_watcher", return_value=True),
            patch.object(self.z, "hw_cli") as cli,
            patch.object(self.z, "note_session_id"),
            patch.object(self.z, "output_files_since", return_value=1),
            patch.object(self.z, "live_agents", side_effect=[{"qa:p1": agent, **self.OTHER}, self.OTHER]),
        ):
            self.z.cmd_watch(["--once", "0.01"])
        self.assertIn("S1 T1 qa → gone", self.output.getvalue())
        cli.assert_not_called()

    def pr_looks(self, *snaps):
        """The PR events of one look per snapshot (None: gh failed), in order."""
        conn = self.session()
        conn.execute("UPDATE sessions SET pr_url='https://github.com/o/r/pull/1', status='finished'")
        conn.commit()
        alerts, out = {}, []
        for snap in snaps:
            hint = patch.object(self.z.hwpr, "setup_hint", return_value=". HINT")
            with patch.object(self.z, "PR_POLL_SECONDS", 0), patch.object(self.z, "pr_snapshot", return_value=snap), hint:
                out.append(self.z.pr_events(conn, conn.execute("SELECT * FROM sessions").fetchone(), alerts))
        return out

    OPEN = {"state": "open", "reviews": 0, "checks": "passing", "mergeable": "MERGEABLE"}

    def test_a_pr_unread_three_times_in_a_row_raises_one_event(self):
        looks = self.pr_looks(self.OPEN, None, None, None, None)
        self.assertEqual([len(l) for l in looks], [0, 0, 0, 1, 0])
        self.assertIn("PR https://github.com/o/r/pull/1 cannot be read", looks[3][0])
        self.assertTrue(looks[3][0].endswith(". HINT"), looks[3][0])

    def test_a_pr_read_again_after_the_failure_event_is_reported_once(self):
        looks = self.pr_looks(None, None, None, self.OPEN, self.OPEN)
        self.assertEqual([len(l) for l in looks], [0, 0, 1, 1, 0])
        self.assertIn("can be read again", looks[3][0])

    def test_two_failed_pr_reads_raise_nothing(self):
        self.assertEqual(self.pr_looks(None, None, self.OPEN, None, None), [[]] * 5)

    def conflict(self, value):
        return dict(self.OPEN, mergeable=value)

    def test_a_pr_that_turns_conflicting_raises_one_event(self):
        looks = self.pr_looks(self.OPEN, self.conflict("CONFLICTING"), self.conflict("CONFLICTING"))
        self.assertEqual([len(l) for l in looks], [0, 1, 0])
        self.assertIn("PR https://github.com/o/r/pull/1 has merge conflicts", looks[1][0])

    def test_a_pr_conflicting_at_the_first_look_is_reported(self):
        self.assertEqual([len(l) for l in self.pr_looks(self.conflict("CONFLICTING"))], [1])

    def test_unknown_between_two_conflicting_reads_raises_nothing(self):
        looks = self.pr_looks(self.conflict("CONFLICTING"), self.conflict("UNKNOWN"), self.conflict("CONFLICTING"))
        self.assertEqual([len(l) for l in looks[1:]], [0, 0])

    def test_a_pr_conflicting_again_after_being_mergeable_is_reported_again(self):
        looks = self.pr_looks(self.conflict("CONFLICTING"), self.OPEN, self.conflict("CONFLICTING"))
        self.assertEqual([len(l) for l in looks], [1, 0, 1])

    CORRUPT = '{"pane": "w1:p1", "agent_ses'

    def lock_as_another(self, *args):
        """`bin/hw lock <args>` from a session in pane w2:p2 over a cut lock file: (exit code, output)."""
        self.z.LOCK_PATH.parent.mkdir(parents=True, exist_ok=True)
        self.z.LOCK_PATH.write_text(self.CORRUPT) if not self.z.LOCK_PATH.exists() else None
        env = {"CLAUDE_PID": str(os.getpid()), "CLAUDE_CODE_SESSION_ID": "mine", "HERDR_PANE_ID": "w2:p2"}
        out = io.StringIO()
        with patch.dict(os.environ, env, clear=True), self.pane("mine"), contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            try:
                self.z.cmd_lock(list(args))
                code = 0
            except SystemExit as e:
                code = e.code
        return code, out.getvalue()

    def test_a_corrupt_lock_is_not_acquired_without_take_over(self):
        code, out = self.lock_as_another("acquire")
        self.assertEqual(code, 2)
        self.assertIn("corrupt", out)
        self.assertIn("--take-over", out)
        self.assertEqual(self.z.LOCK_PATH.read_text(), self.CORRUPT)

    def test_take_over_replaces_a_corrupt_lock(self):
        code, out = self.lock_as_another("acquire", "--take-over")
        self.assertEqual(code, 0)
        self.assertIn("replaced a corrupt lock file", out)
        self.assertEqual(self.z.read_lock()["agent_session"], "mine")

    def test_a_corrupt_lock_is_named_corrupt_by_status_and_writes(self):
        code, out = self.lock_as_another("status")
        self.assertIn('"corrupt"', out)
        self.assertNotIn('"holder": null', out)
        env = {"CLAUDE_PID": str(os.getpid()), "CLAUDE_CODE_SESSION_ID": "mine", "HERDR_PANE_ID": "w2:p2"}
        with patch.dict(os.environ, env, clear=True), self.pane("mine"), self.assertRaises(SystemExit):
            self.z.require_lock()
        self.assertIn("corrupt", self.output.getvalue())
        self.assertIn("--take-over", self.output.getvalue())

    def test_the_watcher_says_a_corrupt_lock_is_corrupt(self):
        self.z.LOCK_PATH.parent.mkdir(parents=True, exist_ok=True)
        self.z.LOCK_PATH.write_text(self.CORRUPT)
        with patch.object(self.z, "require_lock"), patch.object(self.z, "claim_watcher", return_value=True), self.assertRaises(SystemExit):
            self.z.cmd_watch(["--once", "0.01"])
        self.assertIn("LOCK LOST: the lock file is corrupt", self.output.getvalue())

    def test_a_stall_that_lasts_is_reported_again_every_hour(self):
        conn = self.session()
        s, alerts, real = conn.execute("SELECT * FROM sessions").fetchone(), {}, time.time()
        later = [0]
        with (
            patch.object(self.z, "output_files_since", return_value=0),
            patch.object(self.z, "note_session_id"),
            patch.object(self.z.time, "time", side_effect=lambda: real + later[0]),
        ):
            self.assertEqual(len(self.z.health_events(conn, s, None, "working", alerts)), 1)
            later[0] = 59 * 60
            self.assertEqual(self.z.health_events(conn, s, None, "working", alerts), [])
            later[0] = 60 * 60
            again = self.z.health_events(conn, s, None, "working", alerts)
            self.assertEqual(len(again), 1)
            self.assertIn("STALL", again[0])
            self.assertEqual(self.z.health_events(conn, s, None, "working", alerts), [])

    def test_a_held_lock_guard_ends_lock_with_the_holders_pid(self):
        import fcntl
        import threading

        self.z.LOCK_PATH.parent.mkdir(parents=True, exist_ok=True)
        guard = open(self.z.LOCK_PATH.with_suffix(".guard"), "w")
        self.addCleanup(guard.close)
        fcntl.flock(guard, fcntl.LOCK_EX)
        guard.write("4242\n")
        guard.flush()
        result = {}

        def lock_status():
            result["out"] = self.lock_as_another("status")

        with patch.object(self.z, "LOCK_GUARD_WAIT", 0.2, create=True):
            t = threading.Thread(target=lock_status, daemon=True)
            t.start()
            t.join(5)
        self.assertFalse(t.is_alive(), "lock status still waits on the guard after 5 s")
        code, out = result["out"]
        self.assertNotEqual(code, 0)
        self.assertIn("4242", out)

    def start_with_the_lock_guard_held(self):
        """Hold the lock guard as pid 4242 would, run `hw start`; returns what it printed."""
        import fcntl

        self.z.LOCK_PATH.parent.mkdir(parents=True, exist_ok=True)
        guard = open(self.z.LOCK_PATH.with_suffix(".guard"), "w")
        self.addCleanup(guard.close)
        fcntl.flock(guard, fcntl.LOCK_EX)
        guard.write("4242\n")
        guard.flush()
        with (
            patch.object(self.z, "LOCK_GUARD_WAIT", 0.2),
            patch.object(hwclaude, "unattended", return_value=False),
            patch.object(self.z, "live_agents", return_value={}),
            patch.object(self.z, "watcher_alive", return_value=None),
            patch.object(self.z, "script_findings", return_value=[]),
        ):
            self.z.cmd_start([])
        return self.output.getvalue()

    def test_start_with_the_lock_guard_held_says_so_not_that_another_session_holds_the_lock(self):
        self.session()
        out = self.start_with_the_lock_guard_held()
        self.assertNotIn("held by another live session", out)
        self.assertIn("lock guard", out)
        self.assertIn("4242", out)

    def test_start_with_the_lock_guard_held_by_the_lock_holder_does_not_say_it_is_read_only(self):
        """Review S1510: this session holds the lock, so start goes on as the active Herdwright and must say no other."""
        self.session()
        self.z.cmd_lock(["acquire"])
        out = self.start_with_the_lock_guard_held()
        self.assertIn("held by this session", out)
        self.assertIn("4242", out)
        self.assertNotIn("NOT THE ACTIVE HERDWRIGHT", out)
        self.assertNotIn("Read-only", out)


class DatabaseFailureTests(unittest.TestCase):
    """T400: a database that is locked or corrupt is named in one plain line, never a traceback (drill T398, F4)."""

    setUp = HwTests.setUp

    def test_other_errors_are_not_reworded(self):
        """Only a database failure becomes the plain line: any other error still raises as before."""
        with patch.dict(self.z.COMMANDS, {"status": lambda args: 1 / 0}):
            with self.assertRaises(ZeroDivisionError):
                self.z.main(["status"])

    def failure_line(self, argv):
        """Run `bin/hw <argv>` in process; returns what it printed, after asserting it exited 1 with no traceback."""
        with self.assertRaises(SystemExit) as raised:
            self.z.main(argv)
        self.assertEqual(raised.exception.code, 1)
        printed = self.output.getvalue()
        self.assertNotIn("Traceback", printed)
        self.assertEqual(len(printed.strip().splitlines()), 1, printed)
        return printed

    def locked(self):
        """Another process holds the database with a write lock; the wait for it is cut short."""
        self.z.db().close()
        holder = sqlite3.connect(self.z.DB_PATH)
        holder.execute("BEGIN EXCLUSIVE")
        self.addCleanup(holder.close)
        return patch.object(self.z, "DB_WAIT_SECONDS", 0.1, create=True)

    def test_a_locked_database_says_so_in_one_line(self):
        with self.locked():
            printed = self.failure_line(["task", "add", "A title"])
        self.assertIn(f"{self.z.DB_PATH} is locked by another process", printed)
        self.assertIn("run the command again", printed)

    def test_a_watcher_on_a_locked_database_says_so(self):
        with self.locked():
            printed = self.failure_line(["watch", "--once"])
        self.assertIn("is locked by another process", printed)


class QueueCommandTests(unittest.TestCase):
    """`bin/hw queue list | first <T> [hat=] | drop <T> [hat=]`: what waits for a slot, in the order it will start."""

    setUp = HwTests.setUp

    def queued(self, *waits):
        conn = self.z.db()
        self.addCleanup(conn.close)
        conn.execute(
            "INSERT OR IGNORE INTO tasks(id,title,ticket,worktype,status,created_at,updated_at) VALUES (20,'Role guard','ABC-20','story','active','x','x')"
        )
        conn.execute("INSERT OR IGNORE INTO tasks(id,title,worktype,status,created_at,updated_at) VALUES (21,'Other','story','active','x','x')")
        for tid, hat in waits:
            conn.execute(
                "INSERT INTO events(task_id, ts, kind, text) VALUES (?,'x','queued',?)", (tid, self.z.hwconductor.queue_text(hat, [str(tid), f"hat={hat}"]))
            )
        conn.commit()
        return conn

    def queue(self, *args, lock=True):
        with patch.object(self.z, "holds_lock", return_value=lock), patch.object(self.z, "read_lock", return_value=None):
            self.z.cmd_queue(list(args))

    def order(self, conn):
        return [(r[0], r[1]) for r in self.z.hwconductor.waiting_for_slot(conn)]

    def events(self, conn):
        return conn.execute("SELECT COUNT(*) FROM events").fetchone()[0]

    def test_list_shows_waits_in_start_order(self):
        self.queued((21, "qa"), (20, "review"))
        self.queue("list")
        lines = self.output.getvalue().splitlines()
        self.assertEqual([line.split() for line in lines], [["T20", "ABC-20", "review", "Role", "guard"], ["T21", "-", "qa", "Other"]])

    def test_list_with_nothing_queued(self):
        self.queued()
        self.queue("list")
        self.assertEqual(self.output.getvalue(), "nothing queued\n")

    def test_queue_closes_its_connection(self):
        """An open connection warns into the output of a later test when it is collected (T380)."""
        self.queued((20, "qa"))
        opened, real = [], self.z.db
        with patch.object(self.z, "db", side_effect=lambda: opened.append(real()) or opened[-1]):
            for args in (["list"], ["first", "T20"], ["drop", "T21"]):
                with contextlib.suppress(SystemExit):
                    self.queue(*args)
        self.assertEqual(len(opened), 3)
        for conn in opened:
            with self.assertRaises(sqlite3.ProgrammingError):  # closed
                conn.execute("SELECT 1")

    def test_first_moves_a_wait_to_the_head(self):
        conn = self.queued((20, "qa"), (21, "qa"))
        self.queue("first", "T21")
        self.assertEqual(self.order(conn), [(21, "qa"), (20, "qa")])
        self.output.truncate(0)
        self.queue("list")
        self.assertTrue(self.output.getvalue().lstrip("\0").startswith("T21"))

    def test_first_or_drop_without_a_wait_is_refused(self):
        conn = self.queued((21, "qa"))
        before = self.events(conn)
        for args in (("first", "T20"), ("drop", "T20"), ("first", "T99")):
            with self.assertRaises(SystemExit) as e:
                self.queue(*args)
            self.assertNotEqual(e.exception.code, 0)
            self.assertIn(f"{args[1]} has no queued spawn", self.output.getvalue())
        self.assertEqual(self.events(conn), before)

    def test_first_moves_all_of_a_tasks_waits_keeping_their_order(self):
        conn = self.queued((21, "qa"), (20, "qa"), (20, "review"))
        self.queue("first", "T21")  # T21 ahead of ticketed work first, so the next move shows
        self.queue("first", "T20")
        self.assertEqual(self.order(conn), [(20, "qa"), (20, "review"), (21, "qa")])

    def test_first_with_hat_moves_only_that_hat(self):
        conn = self.queued((21, "qa"), (20, "qa"), (20, "review"))
        self.queue("first", "T20", "hat=review")
        self.assertEqual(self.order(conn), [(20, "review"), (20, "qa"), (21, "qa")])

    def test_drop_of_a_task_with_two_waits_needs_the_hat(self):
        conn = self.queued((20, "qa"), (20, "review"))
        before = self.events(conn)
        with self.assertRaises(SystemExit) as e:
            self.queue("drop", "T20")
        self.assertNotEqual(e.exception.code, 0)
        self.assertIn("qa, review", self.output.getvalue())
        self.assertEqual(self.events(conn), before)
        self.queue("drop", "T20", "hat=qa")
        self.assertEqual(self.order(conn), [(20, "review")])

    def test_drop_removes_a_wait(self):
        conn = self.queued((20, "qa"), (21, "qa"))
        self.queue("drop", "T20")
        self.assertEqual(self.order(conn), [(21, "qa")])
        self.assertEqual(
            tuple(conn.execute("SELECT kind, text FROM events WHERE task_id=20 ORDER BY id DESC").fetchone()),
            ("conductor", "qa no longer waits for a slot: dropped by the user"),
        )

    def test_changing_the_queue_needs_the_lock(self):
        conn = self.queued((20, "qa"))
        for args in (("first", "T20"), ("drop", "T20")):
            with self.assertRaises(SystemExit):
                self.queue(*args, lock=False)
            self.assertIn("doesn't hold the Herdwright lock", self.output.getvalue())
        self.assertEqual(self.order(conn), [(20, "qa")])
        self.queue("list", lock=False)
        self.assertIn("T20", self.output.getvalue())


GIT_ID = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}


def throwaway_checkout(root):
    """A git repo on `main`, pushed to a bare origin, holding the core files `first-run` reads (profile.template/,
    templates/): it stands in for Herdwright's checkout, so no test switches the branch of the real one."""
    checkout, origin = root / "checkout", root / "origin.git"
    for name in ("profile.template", "templates"):
        shutil.copytree(HOME / name, checkout / name)
    env = os.environ | GIT_ID
    for args in (
        ["init", "-q", "-b", "main"],
        ["add", "-A"],
        ["commit", "-qm", "Start"],
        ["init", "-q", "--bare", str(origin)],
        ["remote", "add", "origin", str(origin)],
        ["push", "-q", "origin", "main"],
    ):
        subprocess.run(["git", "-C", str(checkout), *args], check=True, capture_output=True, env=env)
    return checkout


def load_hw(case, profile, checkout=None):
    """bin/hw loaded against `profile`, its output captured; with `checkout`, that stands in for Herdwright's home."""
    z = types.ModuleType("hw")
    z.__file__ = str(HOME / "bin/hw")
    with patch.dict(os.environ, {"HW_PROFILE_DIR": str(profile)}):
        exec(compile((HOME / "bin/hw").read_text(), z.__file__, "exec"), z.__dict__)
    patches = [patch.object(z.hwlib, "PROFILE_DIR", profile), patch.dict(os.environ, GIT_ID)]
    if checkout:
        patches += [patch.object(z, "HW_HOME", checkout), patch.object(z, "PROFILE_TEMPLATE", checkout / "profile.template")]
    for p in patches:
        case.enterContext(p)
    case.output = io.StringIO()
    case.enterContext(contextlib.redirect_stdout(case.output))
    case.enterContext(contextlib.redirect_stderr(case.output))
    _load.keep_warnings_out(case)
    return z


class FirstRunTests(unittest.TestCase):
    """`bin/hw first-run <name>`: the profile branch and a minimal profile, made by code, for a user not interviewed."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.checkout = throwaway_checkout(self.root)
        self.profile = self.checkout / "profile"
        (self.profile / "config").mkdir(parents=True)
        (self.profile / "config" / "settings.json").write_text(json.dumps({"runtime": "claude"}))  # bin/hw-setup wrote it
        self.z = load_hw(self, self.profile, self.checkout)

    def git(self, *args):
        return subprocess.run(["git", "-C", str(self.checkout), *args], capture_output=True, text=True).stdout.strip()

    def refused(self, name, text):
        before = (
            self.git("branch", "--show-current"),
            self.git("for-each-ref"),
            self.git("status", "--porcelain"),
            sorted(p.relative_to(self.checkout) for p in self.checkout.rglob("*") if ".git" not in p.parts),
        )
        self.output.truncate(0)
        with self.assertRaises(SystemExit) as e:
            self.z.cmd_first_run([name] if name is not None else [])
        self.assertEqual(e.exception.code, 1)
        self.assertIn(text, self.output.getvalue())
        self.assertEqual(
            before,
            (
                self.git("branch", "--show-current"),
                self.git("for-each-ref"),
                self.git("status", "--porcelain"),
                sorted(p.relative_to(self.checkout) for p in self.checkout.rglob("*") if ".git" not in p.parts),
            ),
        )

    def test_first_run_makes_the_profile_branch_and_a_minimal_profile(self):
        self.z.cmd_first_run(["sam"])
        self.assertEqual(self.git("branch", "--show-current"), "profile/sam")
        self.assertEqual(self.git("rev-parse", "profile/sam~1"), self.git("rev-parse", "main"))  # made from main
        profile = (self.profile / "profile.md").read_text()
        self.assertIn("Name: sam", profile)
        self.assertIn("Profile branch: `profile/sam`, kept local: Herdwright never pushes it.", profile)
        self.assertNotIn("remote", profile)  # nothing first-run writes suggests pushing the profile branch
        self.assertEqual(json.loads((self.profile / "config" / "settings.json").read_text())["runtime"], "claude")  # kept
        for name in ("lessons.md", "rules.md", "knowledge/README.md", "config/claude.json"):
            self.assertTrue((self.profile / name).exists(), name)
        self.assertFalse((self.profile / "config" / "projects.json").exists())  # not the template's example repo
        self.assertIn("Next: run `bin/hw start`, then ask the user for a first task.", self.output.getvalue())

    def test_the_first_run_profile_is_committed_on_its_branch_and_not_pushed(self):
        self.z.cmd_first_run(["sam"])
        self.assertEqual(self.git("rev-list", "--count", "main..profile/sam"), "1")
        files = self.git("diff", "--name-only", "main", "profile/sam").splitlines()
        self.assertIn("profile/profile.md", files)
        self.assertEqual([f for f in files if not f.startswith("profile/")], [])
        self.assertEqual(self.git("status", "--porcelain"), "")
        self.assertEqual(self.git("ls-remote", "origin", "refs/heads/profile/*"), "")
        self.assertEqual(self.git("config", "--get", "branch.profile/sam.remote"), "")
        self.assertIn("committed there and not pushed", self.output.getvalue())

    def test_a_bad_name_an_existing_branch_or_an_existing_profile_is_refused(self):
        for name in (None, "", "Sam", "sam smith", "../sam", "-sam", "sam/x", "s" * 40):
            self.refused(name, "usage: hw first-run <name>")
        subprocess.run(["git", "-C", str(self.checkout), "branch", "profile/sam"], check=True)
        self.refused("sam", "branch profile/sam exists already")
        (self.profile / "profile.md").write_text("# Someone's profile\n")
        self.refused("ann", f"there is a profile at {self.profile} already")

    def test_a_checkout_with_changes_outside_the_profile_is_refused(self):
        """`git switch` would carry them onto the profile branch."""
        (self.checkout / "stray.txt").write_text("not committed\n")
        self.refused("sam", "stray.txt")
        self.assertEqual(self.git("branch", "--list", "profile/*"), "")

    def test_no_git_identity_is_refused_before_anything_changes(self):
        """The commit would fail after the branch and files are made; first-run says what to run instead."""
        no_identity = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")} | {
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_COUNT": "1",
            "GIT_CONFIG_KEY_0": "user.useConfigOnly",
            "GIT_CONFIG_VALUE_0": "true",
        }
        with patch.dict(os.environ, no_identity, clear=True):
            self.refused(
                "sam",
                'git has no user name or email: run `git config --global user.name "Your Name"` and '
                '`git config --global user.email you@example.com`, then `bin/hw first-run sam` again',
            )


class RepoAddTests(unittest.TestCase):
    """`bin/hw repo add <name> path= base=` and `bin/hw repo worktrees --set <path>`: a task names a repo, the profile learns it."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.profile = self.root / "profile"
        self.profile.mkdir()
        (self.profile / "profile.md").write_text("# Throwaway test profile\n")
        self.z = load_hw(self, self.profile)
        self.app = self.repo("code/app")

    def repo(self, where, branch="main"):
        path = self.root / where
        path.mkdir(parents=True)
        for args in (["init", "-q", "-b", branch], ["commit", "-q", "--allow-empty", "-m", "Start"]):
            subprocess.run(["git", "-C", str(path), *args], check=True, capture_output=True, env=os.environ | GIT_ID)
        return path

    def projects(self):
        return json.loads((self.profile / "config" / "projects.json").read_text())

    def run_repo(self, *args):
        self.output.seek(0)
        self.output.truncate(0)
        self.z.cmd_repo(list(args))
        return self.output.getvalue()

    def refused(self, args, text):
        path = self.profile / "config" / "projects.json"
        before = path.read_text() if path.exists() else None
        with self.assertRaises(SystemExit) as e:
            self.run_repo(*args)
        self.assertEqual(e.exception.code, 1)
        self.assertIn(text, self.output.getvalue())
        self.assertEqual(path.read_text() if path.exists() else None, before)

    def test_a_repo_is_recorded_with_its_path_and_base(self):
        (self.profile / "config").mkdir()
        (self.profile / "config" / "projects.json").write_text(
            json.dumps({"worktree_root": "/w", "repos": {"api": {"path": "/a", "dev_base": "dev", "role": "the API"}}})
        )
        self.assertIn(f"recorded repo app: {self.app}, base main", self.run_repo("add", "app", f"path={self.app}", "base=main"))
        self.assertEqual(
            self.projects(),
            {"worktree_root": "/w", "repos": {"api": {"path": "/a", "dev_base": "dev", "role": "the API"}, "app": {"path": str(self.app), "dev_base": "main"}}},
        )
        self.assertEqual(self.z.project("app"), {"path": str(self.app), "dev_base": "main"})

    def test_a_path_that_is_not_a_repo_or_a_missing_base_is_refused(self):
        plain = self.root / "plain"
        plain.mkdir()
        self.refused(["add", "x", f"path={plain}", "base=main"], f"{plain} is not a git repo")
        self.refused(["add", "x", f"path={self.root / 'nowhere'}", "base=main"], "is not a git repo")
        self.refused(["add", "app", f"path={self.app}", "base=develop"], f"{self.app} has no branch 'develop'")
        self.refused(["add", "app", f"path={self.app}"], "usage: hw repo add <name> path=<git repo> base=<branch>")

    def test_a_folder_inside_a_repo_is_refused_naming_the_repos_top(self):
        (self.app / "sub").mkdir()
        self.refused(["add", "app", f"path={self.app / 'sub'}", "base=main"], f"{self.app / 'sub'} is inside the repo {self.app}: give its top folder")

    def test_a_name_that_is_not_a_plain_name_is_refused(self):
        for name in ("../x", "my app", "a/b", ".hidden"):
            self.refused(["add", name, f"path={self.app}", "base=main"], f"'{name}' is not a repo name")

    def test_a_known_repo_is_not_overwritten(self):
        self.run_repo("add", "app", f"path={self.app}", "base=main")
        other = self.repo("code/other")
        self.refused(["add", "app", f"path={other}", "base=main"], f"repo 'app' is already recorded: {self.app}, base main")

    def test_the_first_repo_puts_worktrees_beside_it_and_names_the_command_to_change_it(self):
        out = self.run_repo("add", "app", f"path={self.app}", "base=main")
        self.assertEqual(self.projects()["worktree_root"], str(self.root / "code" / ".worktrees"))
        self.assertIn(f"worktrees go in {self.root / 'code' / '.worktrees'} (change it: bin/hw repo worktrees --set <path>)", out)

    def test_a_set_worktree_folder_is_kept(self):
        self.run_repo("add", "app", f"path={self.app}", "base=main")
        out = self.run_repo("add", "lib", f"path={self.repo('elsewhere/lib')}", "base=main")
        self.assertEqual(self.projects()["worktree_root"], str(self.root / "code" / ".worktrees"))
        self.assertNotIn("worktrees go in", out)

    def test_the_worktree_folder_changes_with_one_command(self):
        self.run_repo("add", "app", f"path={self.app}", "base=main")
        self.assertIn(f"worktrees go in {self.root / 'wt'}", self.run_repo("worktrees", "--set", str(self.root / "wt")))
        self.assertEqual(self.projects()["worktree_root"], str(self.root / "wt"))
        self.assertEqual(self.z.worktree_path("app", "feat/x"), self.root / "wt" / "app" / "x")

    def test_a_recipe_is_recorded_for_a_repo(self):
        self.run_repo("add", "app", f"path={self.app}", "base=main")
        recipe = 'npm ci && cp "$HW_REPO_PATH/.env" .'
        self.assertIn(f"recorded the setup of app: {recipe}", self.run_repo("setup", "app", recipe))
        self.assertEqual(self.projects()["repos"]["app"], {"path": str(self.app), "dev_base": "main", "setup": recipe})

    def test_none_records_that_the_repo_needs_no_recipe(self):
        self.run_repo("add", "app", f"path={self.app}", "base=main")
        self.assertIn("recorded that app needs no setup", self.run_repo("setup", "app", "none"))
        self.assertEqual(self.projects()["repos"]["app"]["setup"], "")

    def test_a_recipe_for_an_unknown_repo_is_refused(self):
        self.run_repo("add", "app", f"path={self.app}", "base=main")
        self.refused(["setup", "nosuch", "x"], "unknown repo 'nosuch'. Known: app")
        self.refused(["setup", "app"], "hw repo setup <name> <command>|none")


# A watcher run in a process of its own, so a test can kill it: `kill_at` is the number of the write it dies before (a
# database commit, or a file renamed into place), or "print": before it prints its first event. Four looks, then it ends.
KILLED_WATCHER = r"""
import builtins, os, sqlite3, sys, types
from pathlib import Path

program, kill_at = sys.argv[1], sys.argv[2]
hw = types.ModuleType("hw")
hw.__file__ = program
exec(compile(Path(program).read_text(), program, "exec"), hw.__dict__)
writes, looks = [], []


def write():
    writes.append(1)
    if str(len(writes)) == kill_at:
        os._exit(9)


def traced(*a, **k):
    conn = connect(*a, **k)
    conn.set_trace_callback(lambda sql: write() if sql.startswith("COMMIT") else None)
    return conn


def printed(*a, **k):
    if kill_at == "print" and a and str(a[0]).startswith("[E"):
        os._exit(9)
    said(*a, **k)


def sleep(seconds):
    looks.append(1)
    if len(looks) >= 4:
        raise SystemExit(0)


connect, sqlite3.connect = sqlite3.connect, traced
replace = os.replace
os.replace = lambda *a: (write(), replace(*a))[1]
said, builtins.print = builtins.print, printed
screens = {"qa": "busy", "qb": "HW:DONE\nSummary: Added the label\nBranch: b\nPR: not raised\nQA: ran it\nFollow-ups: none\nLearnings: none"}
hw.require_lock = hw.start_closed_work_check = lambda: None
hw.holds_lock = hw.claim_watcher = lambda: True
hw.done_tokens_line = lambda *a: "Tokens: none counted"
hw.hwawake.Awake.keep = lambda self, wanted: None
hw.live_agents = lambda: {"qa:p1": {"agent_status": "working", "state_change_seq": 3}, "qb:p1": {"agent_status": "idle", "state_change_seq": 5}}
hw.read_screen = lambda agent, *a: screens[agent]
hw.pr_snapshot = lambda url: {"state": "open", "reviews": 0, "checks": "failing", "mergeable": "CONFLICTING", "review_decision": None}
hw.time.sleep = sleep
hw.cmd_watch(["0.01"])
"""


class OldRecordFilesTests(unittest.TestCase):
    """The worker reports, spend ledger, suite passes and accepted leftovers an old profile kept in files are carried
    into the database once (T537): nothing lost or counted twice, the files renamed and never deleted."""

    session = HwTests.session
    TREE, CUT_SHORT = "a" * 40, "b" * 40

    def setUp(self):
        HwTests.setUp(self)
        self.enterContext(patch.object(_load.hwlib, "PROFILE_DIR", self.root))  # where the gate looks for a pass

    def before_the_upgrade(self):
        """A profile with a running session whose records are still to be carried over."""
        conn = self.session()
        conn.execute("UPDATE sessions SET created_at=?", (self.z.now(),))
        conn.execute("PRAGMA user_version=0")
        conn.commit()
        return conn

    def another(self, conn, sid, status="running"):
        conn.execute(
            "INSERT INTO sessions(id,task_id,repo,base,branch,worktree,agent,pane_id,status,created_at,updated_at) "
            "VALUES (?,1,'scratch','main','feature/qa',?,?,?,?,?,?)",
            (sid, str(self.root), f"q{sid}", f"q{sid}:p1", status, self.z.now(), self.z.now()),
        )
        conn.commit()

    def write(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        return path

    def spend_line(self, session, output, done):
        tokens = None if output is None else {"output": output}
        return json.dumps({"ts": "2026-12-22 10:00", "session": session, "task": 1, "tokens": tokens, "plan_done": done, "plan_total": 3}) + "\n"

    def old_records(self):
        """A file of each kind, as the old code wrote them: {path: its text}."""
        a_pass = {"tree": self.TREE, "head": "h", "session": "S1", "at": "2026-12-22 10:00", "tests": 5, "tools": {}}
        before_t527 = {"tree": self.CUT_SHORT, "head": "h", "session": "S1", "at": "2026-12-20 10:00"}
        accepted = [{"session": 1, "task": 1, "agent": "qa", "worktree": str(self.root), "fingerprint": "f", "reason": "kept"}]
        files = {
            "db/spend.jsonl": self.spend_line(1, 100, 1) + self.spend_line(2, 70, 3) + self.spend_line(1, 40, 2),
            f".cache/suite-passed/{self.TREE}": json.dumps(a_pass),
            f".cache/suite-passed/{self.CUT_SHORT}": json.dumps(before_t527),
            ".cache/crew-accepted.json": json.dumps(accepted),
            ".cache/status/S1.log": "needs-decision: Which greeting?\n",
            ".cache/status/S2.log": "done: Closed long ago; pr=none; qa=none\n",
        }
        return {self.write(name, text): text for name, text in files.items()}

    def rows(self, sql):
        with contextlib.closing(self.z.db()) as conn:
            return [tuple(r) for r in conn.execute(sql)]

    def carried_over(self):
        """(spend by session, pass trees, accepted records by session, the reports) as the database holds them."""
        spend = {sid: json.loads(record) for sid, record in self.rows("SELECT session_id, record FROM spend")}
        passes = [tree for (tree,) in self.rows("SELECT tree FROM suite_passes ORDER BY tree")]
        accepted = {sid: json.loads(v) for sid, v in self.rows("SELECT id, leftover_accepted FROM sessions WHERE leftover_accepted IS NOT NULL")}
        reports = self.rows("SELECT session_id, kind, text FROM reports ORDER BY id")
        return spend, passes, accepted, reports

    def assert_all_there_once(self):
        spend, passes, accepted, reports = self.carried_over()
        self.assertEqual({sid: (r["tokens"]["output"], r["plan_done"]) for sid, r in spend.items()}, {1: (100, 2), 2: (70, 3)})
        self.assertEqual(passes, [self.TREE, self.CUT_SHORT])
        self.assertEqual({sid: r["reason"] for sid, r in accepted.items()}, {1: "kept"})
        self.assertEqual(reports, [(1, "needs-decision", "Which greeting?")])

    def assert_renamed(self, files):
        for path, text in files.items():
            self.assertFalse(path.exists(), path)
            self.assertEqual(path.with_name(path.name + ".imported").read_text(), text, path)

    def test_old_record_files_are_imported_and_renamed(self):
        conn = self.before_the_upgrade()
        self.another(conn, 2, status="closed")
        files = self.old_records()
        self.assert_all_there_once()
        self.assert_renamed(files)
        self.assertIsNotNone(self.z.hwgates.suite_record(self.TREE))
        self.assertIsNone(self.z.hwgates.suite_record(self.CUT_SHORT))  # carried over, still not relied on
        self.write(".cache/status/S1.log", "blocked: echoed after the upgrade\n")
        self.assert_all_there_once()
        self.assertTrue((self.root / ".cache" / "status" / "S1.log").exists())

    def test_an_import_stopped_before_its_commit_loses_and_adds_nothing(self):
        conn = self.before_the_upgrade()
        self.another(conn, 2, status="closed")
        files = self.old_records()
        conn.execute("CREATE TRIGGER cut BEFORE INSERT ON reports BEGIN SELECT RAISE(ABORT, 'cut off'); END")
        conn.commit()
        with self.assertRaisesRegex(sqlite3.DatabaseError, "cut off"):
            self.z.db()
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM spend").fetchone()[0], 0)
        self.assertTrue(all(path.exists() for path in files))
        conn.execute("DROP TRIGGER cut")
        conn.commit()
        self.assert_all_there_once()
        self.assert_renamed(files)

    def test_an_import_stopped_before_its_renames_adds_nothing_twice_and_overwrites_no_file(self):
        conn = self.before_the_upgrade()
        self.another(conn, 2, status="closed")
        files = self.old_records()
        earlier = self.write("db/spend.jsonl.imported", "an earlier one\n")
        with patch.object(Path, "rename", side_effect=OSError("cut off")), self.assertRaisesRegex(OSError, "cut off"):
            self.z.db()
        ledger = self.root / "db" / "spend.jsonl"
        self.assert_all_there_once()
        self.assertEqual(earlier.read_text(), "an earlier one\n")
        self.assertEqual([p.read_text() for p in (self.root / "db").glob("spend.jsonl.imported-*")], [files.pop(ledger)])
        self.assertFalse(ledger.exists())
        self.assert_renamed(files)

    def test_a_file_that_cannot_be_read_is_kept_said_once_and_stops_nothing(self):
        self.before_the_upgrade()
        files = {
            self.write(name, text): text
            for name, text in {
                ".cache/crew-accepted.json": "{broken",
                f".cache/suite-passed/{self.CUT_SHORT}": "{",
                "db/spend.jsonl": "{not a line\n" + self.spend_line(1, 100, 1),
            }.items()
        }
        (note,) = [e["text"] for e in self.z.queue_pending()]
        for name in ("crew-accepted.json", self.CUT_SHORT, "spend.jsonl"):
            self.assertIn(name, note)
        self.assert_renamed(files)
        spend, passes, accepted, _ = self.carried_over()
        self.assertEqual((list(spend), passes, accepted), ([1], [], {}))  # the finding reports again
        self.assertEqual(len(self.z.queue_pending()), 1)

    def test_only_the_unread_lines_of_sessions_not_closed_become_reports(self):
        conn = self.before_the_upgrade()
        for sid, status in ((2, "closed"), (3, "running"), (4, "finished")):
            self.another(conn, sid, status)
        read = "note: started\nblocked: already told\n"
        offset = [len(read), hashlib.sha1(read.encode()).hexdigest()]
        memory = {
            1: {"status_read": offset},
            2: {},
            3: {"status_lines": 1},  # what a watcher from before the byte offset kept
            4: {"status_read": [len(read), "rewritten since"]},
        }
        conn.executemany("INSERT OR REPLACE INTO watch_memory VALUES (?,?)", [(str(k), json.dumps(v)) for k, v in memory.items()])
        conn.commit()
        unread = "needs-decision: Which colour?\ndone: Added it; pr=none; qa=ran it"  # the last line has no newline yet
        self.write(".cache/status/S1.log", read + unread)
        self.write(".cache/status/S2.log", "needs-decision: Too late?\n")
        self.write(".cache/status/S3.log", "note: started\nblocked: Need a login\n")
        self.write(".cache/status/S4.log", "blocked: Read again\n")
        got = self.rows("SELECT session_id, kind, text, pr, qa FROM reports WHERE read_at IS NULL ORDER BY session_id, id")
        self.assertEqual(
            got,
            [
                (1, "needs-decision", "Which colour?", None, None),
                (1, "done", "Added it", "none", "ran it"),
                (3, "blocked", "Need a login", None, None),
                (4, "blocked", "Read again", None, None),
            ],
        )
        self.assertEqual(self.rows("SELECT COUNT(*) FROM reports"), [(4,)])


class WatcherStateTests(unittest.TestCase):
    """The watcher's queue and memory live in the database (T536): nothing lost or doubled, the write lock held only to
    write, a quiet look writes nothing, old records go, an old profile's files are imported once, git leaves it alone."""

    setUp = HwTests.setUp
    session = HwTests.session

    def another(self, conn, agent, status="running", pr=None, created="2000-01-01 00:00"):
        """One more session of task 1, in pane <agent>:p1."""
        conn.execute(
            "INSERT INTO sessions(task_id,repo,base,branch,worktree,agent,pane_id,status,pr_url,created_at,updated_at) "
            "VALUES (1,'scratch','main','feature/qa',?,?,?,?,?,?,?)",
            (str(self.root), agent, f"{agent}:p1", status, pr, created, created),
        )
        conn.commit()

    def status_line(self, text, sid=1):
        (self.root / ".cache" / "status").mkdir(parents=True, exist_ok=True)
        (self.root / ".cache" / "status" / f"S{sid}.log").write_text(text + "\n")

    def rows(self, sql, *args):
        with contextlib.closing(self.z.db()) as conn:
            return [tuple(r) for r in conn.execute(sql, args)]

    def watch(self, *args, looks=1, agents=None, on_look=None, **patches):
        """`watch` with the outside world patched, ended after `looks` looks (`--once` ends it sooner)."""

        class Ended(BaseException):
            pass

        seen = []

        def sleep(_):
            seen.append(1)
            if on_look:
                on_look(len(seen))
            if len(seen) >= looks:
                raise Ended

        fakes = {
            "require_lock": lambda: None,
            "holds_lock": lambda: True,
            "claim_watcher": lambda: True,
            "start_closed_work_check": lambda: None,
            "live_agents": lambda: dict(agents or {}),
            "read_screen": lambda *a: "busy",
        } | patches
        with contextlib.ExitStack() as stack:
            for name, fake in fakes.items():
                stack.enter_context(patch.object(self.z, name, fake))
            stack.enter_context(patch.object(self.z.time, "sleep", sleep))
            with contextlib.suppress(Ended):
                self.z.cmd_watch([*args, "0.01"])

    def test_a_session_closed_by_hand_raises_no_gone_wake(self):
        conn = self.session()
        conn.execute("UPDATE sessions SET created_at=?", (self.z.now(),))
        conn.commit()

        def close_by_hand(look):
            if look == 3:  # its agent has been gone for one look less than the watcher closes it at
                conn.execute("UPDATE sessions SET status='closed'")
                conn.commit()

        self.watch(looks=6, on_look=close_by_hand, GONE_LOOKS=4)
        self.assertEqual([e["text"] for e in self.z.queue_pending() if "GONE" in e["text"]], [])

    def kill_setup(self):
        conn = self.session()
        conn.execute("UPDATE sessions SET created_at=?", (self.z.now(),))
        self.another(conn, "qb", created=self.z.now())
        self.another(conn, "qc", status="finished", pr="https://github.com/o/r/pull/1")
        _load.report(self.root, "needs-decision", "Which greeting?")

    def killed_watcher(self, profile, kill_at):
        return subprocess.run(
            [sys.executable, "-B", "-c", KILLED_WATCHER, str(HOME / "bin" / "hw"), str(kill_at)],
            env=os.environ | {"HW_PROFILE_DIR": str(profile)},
            capture_output=True,
            text=True,
            timeout=120,
        )

    def told_and_asked(self, profile):
        """(the pending wake events, the recorded questions) of the profile."""
        z = load_hw(self, profile)
        events = sorted(e["text"] for e in z.queue_pending())
        with contextlib.closing(z.db()) as conn:
            return events, [r[0] for r in conn.execute("SELECT question FROM questions ORDER BY id")]

    def test_a_watcher_killed_at_any_write_loses_and_doubles_nothing(self):
        self.kill_setup()
        with tempfile.TemporaryDirectory() as tmp:
            whole = Path(tmp) / "whole"
            shutil.copytree(self.root, whole)
            r = self.killed_watcher(whole, 0)
            self.assertEqual(r.returncode, 0, r.stderr)
            expected = self.told_and_asked(whole)
            self.assertGreaterEqual(len(expected[0]), 4, expected)
            for n in range(1, 60):
                profile = Path(tmp) / str(n)
                shutil.copytree(self.root, profile)
                first = self.killed_watcher(profile, n)
                if first.returncode == 0:
                    break  # it has fewer than n writes
                self.assertEqual(first.returncode, 9, first.stderr)
                successor = self.killed_watcher(profile, 0)
                self.assertEqual(successor.returncode, 0, successor.stderr)
                self.assertEqual(self.told_and_asked(profile), expected, f"killed before write {n}: {successor.stderr}")
            self.assertGreater(n, 3, "the watcher was never killed")

    def test_an_event_saved_by_a_watcher_killed_before_showing_it_is_shown_at_once(self):
        self.kill_setup()
        self.assertEqual(self.killed_watcher(self.root, "print").returncode, 9)
        successor = self.killed_watcher(self.root, 0)
        self.assertIn("Which greeting?", successor.stdout, successor.stderr)

    def test_an_event_nobody_has_seen_survives_a_turn_end(self):
        self.z.queue_turn_started()
        with patch.object(self.z, "script_findings", return_value=["unlanded work in a closed worktree"]):
            self.z.cmd_closed_work_check([])
        self.z.queue_end_turn(ack=True)
        self.assertEqual([e["text"] for e in self.z.queue_pending()], ["unlanded work in a closed worktree"])
        self.watch("--once")
        self.assertIn("unlanded work in a closed worktree", self.output.getvalue())

    def test_every_external_call_of_a_look_finds_the_database_free(self):
        conn = self.session()
        conn.execute("UPDATE sessions SET created_at=?", (self.z.now(),))
        conn.commit()
        _load.report(self.root, "needs-decision", "Which greeting?")
        self.another(conn, "qb")  # idle with no block: nudged
        self.another(conn, "qc")  # idle with an answer it has not read: prompted
        conn.execute("INSERT INTO questions(task_id,session_id,question,answer,status,asked_at) VALUES (1,3,'Red?','yes','answered','now')")
        for agent in ("qd", "qe"):  # two PRs to poll
            self.another(conn, agent, status="finished", pr=f"https://github.com/o/r/{agent}")
        self.another(conn, "qf")  # its agent is gone: closed
        called, locked = [], []

        def call(name, result):
            def fake(*a, **k):
                called.append(name)
                probe = sqlite3.connect(self.z.DB_PATH, timeout=0)
                try:
                    probe.execute("BEGIN IMMEDIATE")
                    probe.rollback()
                except sqlite3.OperationalError:
                    locked.append(f"{name} {a[:1]}")
                finally:
                    probe.close()
                return result

            return fake

        agents = {
            "qa:p1": {"agent_status": "working", "state_change_seq": 3, "agent_session": {"value": "ses_new"}},
            "qb:p1": {"agent_status": "idle", "state_change_seq": 4},
            "qc:p1": {"agent_status": "idle", "state_change_seq": 4},
        }
        snap = {"state": "open", "reviews": 0, "checks": "failing", "mergeable": "CONFLICTING", "review_decision": None}
        with (
            patch.object(self.z, "LAPSE_GRACE", 0),
            patch.object(self.z, "GONE_LOOKS", 1),
            patch.object(self.z.hwrunner, "prompt", call("nudge", subprocess.CompletedProcess([], 0, "", ""))),
        ):
            self.watch(
                live_agents=call("live_agents", agents),
                read_screen=call("read_screen", "busy"),
                prompt_worker=call("prompt_worker", (True, "")),
                pr_snapshot=call("pr_snapshot", snap),
                hw_cli=call("hw_cli", (0, "closed")),
            )
        self.assertEqual(locked, [])
        self.assertGreaterEqual(set(called), {"live_agents", "read_screen", "nudge", "prompt_worker", "pr_snapshot", "hw_cli"}, self.output.getvalue())
        self.assertEqual(called.count("pr_snapshot"), 2)

    def test_a_look_that_finds_nothing_writes_nothing(self):
        conn = self.session()
        conn.execute("UPDATE sessions SET created_at=?", (self.z.now(),))
        conn.commit()

        def files():
            return {str(p): (p.stat().st_mtime_ns, p.stat().st_size) for p in self.root.rglob("*") if p.is_file()}

        seen = {}
        with patch.object(self.z, "WORKING_SCAN", 0):  # every look reads the worker's screen
            self.watch(looks=6, agents={"qa:p1": {"agent_status": "working", "state_change_seq": 3}}, on_look=lambda n: seen.setdefault(n, files()))
        self.assertEqual(seen[6], seen[3])

    def remembered(self):
        return {r[0] for r in self.rows("SELECT key FROM watch_memory")}

    def test_a_closed_session_is_forgotten(self):
        conn = self.session()
        conn.execute("UPDATE sessions SET created_at=?", (self.z.now(),))
        self.another(conn, "qb", created=self.z.now())
        agents = {f"{a}:p1": {"agent_status": "working", "state_change_seq": 3} for a in ("qa", "qb")}
        self.watch(agents=agents)
        self.assertGreaterEqual(self.remembered(), {"1", "2"})
        conn.execute("UPDATE sessions SET status='closed' WHERE id=1")
        conn.commit()
        self.watch(agents=agents)
        self.assertEqual(self.remembered() & {"1", "2"}, {"2"})

    def test_retired_events_are_kept_seven_days_and_no_id_is_used_twice(self):
        def add(text, days):
            with patch.object(self.z, "now", return_value=f"{datetime.now() - timedelta(days=days):%Y-%m-%d %H:%M}"):
                return self.z.queue_add([text])[0].split()[0].strip("[]")

        pending, six, eight = add("pending for a month", 30), add("retired 6 days ago", 6), add("retired 8 days ago", 8)
        with patch.object(self.z, "require_lock"):
            self.z.cmd_ack([six, eight])
            with self.assertRaises(SystemExit):
                self.z.cmd_ack([eight])  # gone
            self.z.cmd_ack([six])  # still there
        self.assertEqual([f"E{e['id']}" for e in self.z.queue_pending()], [pending])
        later = add("another", 8)
        self.assertEqual(later, "E4")  # not the id of the one that went
        for _ in range(2):  # a turn end retires it, and it is old: it goes too
            self.z.queue_turn_started()
            self.z.queue_end_turn(ack=True)
        with patch.object(self.z, "require_lock"), self.assertRaises(SystemExit):
            self.z.cmd_ack([later])

    OLD_QUEUE = {
        "next": 7,
        "turn": 5,
        "running": False,
        "events": [
            {"id": 1, "ts": "2026-12-22 10:00", "text": "shown twice", "shown": 2, "shown_at": 1.0, "due_turn": 9, "acked": False, "wake": {"via": "herdr"}},
            {"id": 2, "ts": "2026-12-22 10:00", "text": "never shown", "shown": 0, "acked": False},
            {"id": 3, "ts": "2099-01-01 10:00", "text": "retired", "shown": 1, "shown_at": 1.0, "due_turn": 1, "acked": True},
        ],
    }

    def old_profile(self, **files):
        """The three files of a profile from before the database held them (`files` replaces a file's text)."""
        self.session()
        status = "needs-decision: Which greeting?\n"
        self.status_line(status.strip())
        read = [len(status), hashlib.sha1(status.encode()).hexdigest()]
        texts = {
            "wake-queue": json.dumps(self.OLD_QUEUE),
            "watch-state": json.dumps({"1": {"state": "idle", "sequence": 10}}),
            "watch-alerts": json.dumps({"1": {"status_read": read, "lapse": {"seq": 10, "since": time.time()}}, "keep_awake": True}),
        } | {name.replace("_", "-"): text for name, text in files.items()}
        cache = self.root / ".cache"
        for name, text in texts.items():
            (cache / f"{name}.json").write_text(text)
        return [cache / f"{name}.json" for name in texts]

    def test_an_old_profiles_files_are_imported_once(self):
        paths = self.old_profile()
        first = self.z.queue_pending()
        self.assertEqual([(e["id"], e["text"], e["shown"], e["wake"]) for e in first], [(1, "shown twice", 2, {"via": "herdr"}), (2, "never shown", 0, None)])
        self.assertEqual(self.rows("SELECT id FROM wake_events WHERE acked=1"), [(3,)])
        self.assertEqual(json.loads(self.rows("SELECT value FROM watch_memory WHERE key='turns'")[0][0]), {"turn": 5, "running": False})
        for path in paths:
            self.assertFalse(path.exists(), path)
            self.assertTrue(path.with_name(path.name + ".imported").exists(), path)
        self.assertEqual(self.z.queue_pending(), first)
        self.watch(agents={"qa:p1": {"agent_status": "idle", "state_change_seq": 10}})
        self.assertNotIn("Which greeting?", self.output.getvalue())
        self.assertNotIn("is idle", self.output.getvalue())
        self.assertEqual(self.z.queue_add(["next"]), ["[E7] next"])

    def test_the_old_watcher_is_stopped_before_its_files_are_read(self):
        self.old_profile()
        cache = self.root / ".cache"
        old = (
            "import fcntl, json, os, signal, sys, time\n"
            "cache = sys.argv[1]\n"
            "lock = open(cache + '/watch.lock', 'a')\n"
            "fcntl.flock(lock, fcntl.LOCK_EX)\n"
            "def stop(*_):\n"
            "    time.sleep(0.3)\n"
            "    e = {'id': 9, 'ts': '2026-12-22 10:00', 'text': 'its last words', 'shown': 0, 'acked': False}\n"
            "    open(cache + '/wake-queue.json', 'w').write(json.dumps({'next': 10, 'events': [e]}))\n"
            "    sys.exit(0)\n"
            "signal.signal(signal.SIGTERM, stop)\n"
            "open(cache + '/watch.pid', 'w').write(json.dumps({'pid': os.getpid()}))\n"
            "print('ready', flush=True)\n"
            "time.sleep(60)\n"
        )
        watcher = subprocess.Popen([sys.executable, "-c", old, str(cache)], stdout=subprocess.PIPE, text=True)
        self.addCleanup(watcher.stdout.close)
        self.addCleanup(watcher.kill)
        watcher.stdout.readline()
        self.assertEqual([e["text"] for e in self.z.queue_pending()], ["its last words"])
        self.assertEqual(watcher.wait(30), 0)

    def test_a_waiting_turn_end_hook_of_the_old_code_is_ended(self):
        """It reads and rewrites the old queue file and holds the lock that keeps the new one, and the typed wake, out."""
        self.old_profile()
        lock = self.root / ".cache" / "waiter.lock"
        holds = "import fcntl, sys, time; f = open(sys.argv[1], 'a'); fcntl.flock(f, fcntl.LOCK_EX); print('ready', flush=True); time.sleep(60)"

        def waiter(*command):
            p = subprocess.Popen([sys.executable, "-c", holds, str(lock), *command], stdout=subprocess.PIPE, text=True)
            self.addCleanup(p.wait)
            self.addCleanup(p.stdout.close)
            self.addCleanup(p.kill)
            p.stdout.readline()
            return p

        other = waiter("something", "else")  # only a turn-end hook is ended, whoever else has the file open
        self.z.queue_pending()
        self.assertIsNone(other.poll())
        other.kill()
        other.wait()
        self.old_files()
        old = waiter("hook", "arm")
        self.z.queue_pending()
        self.assertEqual(old.wait(30), -signal.SIGTERM)

    def test_a_watcher_whose_pid_is_unknown_is_never_signalled(self):
        cache = self.root / ".cache"
        for pid in (0, -1, None):
            with self.subTest(pid=pid):
                self.z.DB_PATH.unlink(missing_ok=True)
                paths = self.old_profile() if pid == 0 else self.old_files()
                (cache / "watch.pid").write_text(json.dumps({} if pid is None else {"pid": pid}))
                with open(cache / "watch.lock", "a") as lock, patch.object(os, "kill") as kill:
                    fcntl.flock(lock, fcntl.LOCK_EX)
                    self.z.queue_pending()
                kill.assert_not_called()
                self.assertFalse(paths[0].exists())

    def old_files(self):
        path = self.root / ".cache" / "wake-queue.json"
        path.write_text(json.dumps(self.OLD_QUEUE))
        return [path]

    def test_a_stop_between_the_import_and_the_rename_doubles_nothing(self):
        paths = self.old_profile()
        with patch.object(Path, "rename", side_effect=OSError("stopped")), self.assertRaises(OSError):
            self.z.queue_pending()
        self.assertTrue(paths[0].exists())
        self.assertEqual([e["id"] for e in self.z.queue_pending()], [1, 2])
        self.assertEqual(self.rows("SELECT COUNT(*) FROM wake_events"), [(3,)])
        self.assertFalse(paths[0].exists())

    def test_a_cut_old_file_is_set_aside_and_said_once(self):
        paths = self.old_profile(watch_alerts='{"1": {')
        events = self.z.queue_pending()
        self.assertEqual([(e["id"], e["text"]) for e in events[:2]], [(1, "shown twice"), (2, "never shown")])  # the notice takes a new id
        self.assertEqual([e["id"] for e in events[2:]], [7])
        said = [e["text"] for e in events if "could not be read" in e["text"]]
        self.assertEqual(len(said), 1)
        self.assertIn("watch-alerts.json", said[0])
        self.assertTrue(paths[2].with_name("watch-alerts.json.imported").exists())
        self.assertEqual(len([e for e in self.z.queue_pending() if "could not be read" in e["text"]]), 1)

    def checkout(self):
        """A git repo on `main` with the profile inside it, as Herdwright's checkout holds it, and bin/hw loaded on it."""
        repo = self.root / "repo"
        (repo / "profile").mkdir(parents=True)
        (repo / "profile" / "profile.md").write_text("# Throwaway\n")
        z = load_hw(self, repo / "profile")

        def git(*args):
            r = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, env=os.environ | {"GIT_CONFIG_GLOBAL": os.devnull})
            self.assertEqual(r.returncode, 0, f"git {' '.join(args)}\n{r.stdout}{r.stderr}")
            return r.stdout

        git("init", "-q", "-b", "main")
        (repo / "core.txt").write_text("core\n")
        git("add", "core.txt")
        git("commit", "-qm", "Start")
        git("switch", "-qc", "profile/x")
        return repo, z, git

    def test_git_does_not_pick_the_database_up_again(self):
        repo, z, git = self.checkout()
        z.db().close()
        for name in ("spend.jsonl", "backup.json"):
            (repo / "profile" / "db" / name).write_text("{}\n")
        git("add", "profile")
        self.assertEqual(git("diff", "--cached", "--name-only").split(), ["profile/profile.md"])

    def test_the_database_survives_git_once_it_is_untracked(self):
        repo, z, git = self.checkout()
        z.db().close()
        (repo / "profile" / "db" / ".gitignore").unlink(missing_ok=True)  # as the old code left it: tracked
        git("add", "profile")
        git("commit", "-qm", "The old profile")
        z.db().close()  # the new code's first look at it
        git("rm", "-r", "--cached", "--quiet", "profile/db")
        git("commit", "-qm", "Stop tracking the database")
        database = repo / "profile" / "db" / "hw.db"
        before = database.read_bytes()

        def same(after):
            self.assertTrue(database.exists() and database.read_bytes() == before, f"the database changed after {after}")

        git("switch", "-q", "main")
        same("a switch to main")
        (repo / "core.txt").write_text("newer core\n")
        git("commit", "-qam", "Newer")
        git("switch", "-q", "profile/x")
        same("a switch back")
        git("merge", "-q", "--no-edit", "main")
        same("a merge of main")
        for stash in (["stash"], ["stash", "-u"]):
            (repo / "profile" / "profile.md").write_text(f"# {' '.join(stash)}\n")
            (repo / "note.txt").write_text("untracked\n")
            git(*stash)
            same(f"git {' '.join(stash)}")
            git("stash", "pop", "-q")
            same(f"the pop of git {' '.join(stash)}")

    def test_a_missing_database_with_a_daily_copy_is_not_replaced_by_an_empty_one(self):
        copy = self.z.DB_COPIES_PATH / "hw-2026-12-21.db"
        copy.parent.mkdir(parents=True)
        copy.write_bytes(b"a copy")
        with self.assertRaises(SystemExit):
            self.z.main(["status"])
        self.assertIn(f"cp {shlex.quote(str(copy))} {shlex.quote(str(self.z.DB_PATH))}", self.output.getvalue())
        self.assertFalse(self.z.DB_PATH.exists())

    def test_hw_employee_makes_no_empty_database_where_one_is_missing(self):
        copy = self.z.DB_COPIES_PATH / "hw-2026-12-21.db"
        copy.parent.mkdir(parents=True)
        copy.write_bytes(b"a copy")
        r = subprocess.run(
            [sys.executable, "-B", str(HOME / "bin" / "hw-employee"), "answers", "--task"],
            env=os.environ | {"HW_PROFILE_DIR": str(self.root), "HW_SESSION": "S1"},
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertIn(f"cp {shlex.quote(str(copy))} {shlex.quote(str(self.z.DB_PATH))}", r.stderr)
        self.assertFalse(self.z.DB_PATH.exists())


if __name__ == "__main__":
    unittest.main()
