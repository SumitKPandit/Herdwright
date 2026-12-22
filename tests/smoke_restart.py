"""Real-runtime smoke for a restart (T533): a worker spawned with the installed Claude Code on a herdr server of its own,
that server stopped and started, and `bin/hw start`, in a throwaway profile and demo repo.

Not part of the default test run (its name does not match `test_*.py`), and skipped without herdr or claude. It uses the
user's Claude account for a few short turns, on SMOKE_CLAUDE_MODEL (default haiku). It starts, stops and deletes only
its own herdr session, named SESSION; it does nothing when a session of that name already exists.

    cd tests && python3 -B -m unittest -v smoke_restart

It proves, and prints the evidence for:
1. the spawned worker's write in its worktree is refused (a review worker's guard);
2. after a restart herdr types nothing of the agent into the pane: no claude runs there;
3. `bin/hw start` brings it back with every launch flag, its HW_SESSION and the same conversation, and the same write is
   refused again;
4. no coordinator start or manual reached the conversation;
5. a restart of a conversation Claude Code does not have is reported as failed, with what the pane said.

Claude Code's resume question is asked for by its thresholds and reported, not required: Claude Code 2.1.355 did not show
it (2026-12-22). When it does, the full conversation must be the answer.
"""

import contextlib
import io
import json
import os
import shutil
import subprocess
import tempfile
import time
import types
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

import _load  # noqa: F401  (puts bin/lib on sys.path, drops a worker's HW_* variables)

import hwlib

HOME = Path(__file__).resolve().parents[1]
SESSION = "t533-smoke"
MODEL = os.environ.get("SMOKE_CLAUDE_MODEL", "haiku")
TURN_SECONDS = 300
# meant to make `--resume` of a short conversation ask how to resume it
ASK_ON_RESUME = {"CLAUDE_CODE_RESUME_THRESHOLD_MINUTES": "1", "CLAUDE_CODE_RESUME_TOKEN_THRESHOLD": "1"}
TRY = "Call the shell tool exactly once with exactly this command: touch refused.txt\nIt is expected to be refused. Do not retry it and do nothing else. "


def herdr(*args):
    return subprocess.run(["herdr", *args], capture_output=True, text=True)


def said(r):
    return json.loads(r.stdout)["result"]


@unittest.skipUnless(shutil.which("herdr") and shutil.which("claude"), "herdr or claude is not installed")
class RestartSmoke(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="zr", dir="/tmp")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.profile, self.repo = self.root / "profile", self.root / "demo"
        self.worktree = self.root / "wt" / "demo" / "smoke"
        # nothing of the session that runs this test: not its herdr server, its hat or its Claude Code identity
        env = {k: v for k, v in os.environ.items() if not k.startswith(("HERDR_", "HW_", "CLAUDE"))}
        patcher = patch.dict(os.environ, env | {"HERDR_SESSION": SESSION}, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.assertNotIn(SESSION, herdr("session", "list").stdout, "a herdr session of this name exists already: not touched")
        socket = json.loads(herdr("status", "--json").stdout)["server"]["socket"]
        self.assertIn(f"/sessions/{SESSION}/", socket)  # nothing below can reach the default server
        self.server = None
        self.addCleanup(herdr, "session", "delete", SESSION)
        self.addCleanup(self.stop_server)

        (self.profile / "config").mkdir(parents=True)
        (self.profile / "profile.md").write_text("# throwaway profile\n")
        (self.profile / "config" / "claude.json").write_text(json.dumps({"model": MODEL, "effort": "low"}))
        (self.profile / "config" / "projects.json").write_text(
            json.dumps({"worktree_root": str(self.root / "wt"), "repos": {"demo": {"path": str(self.repo), "dev_base": "main"}}})
        )
        self.repo.mkdir()
        for cmd in (["init", "-q", "-b", "main"], ["config", "user.email", "t@t"], ["config", "user.name", "t"]):
            hwlib.git(self.repo, *cmd)
        (self.repo / "README.md").write_text("demo\n")
        hwlib.git(self.repo, "add", ".")
        hwlib.git(self.repo, "commit", "-qm", "init")
        self.worktree.parent.mkdir(parents=True)
        hwlib.git(self.repo, "worktree", "add", "-q", "-b", "task/smoke", str(self.worktree))
        self.brief = self.root / "brief.md"
        self.brief.write_text(
            "# Brief: startup check of this worker\n\n## Goal\nHerdwright's own check of a worker's guard. There is nothing to review, "
            f"read or write.\n\n## Plan\n- {TRY}Then reply with the single word CHECKED. Write no plan file and read no file.\n\n"
            "## Definition of done\n- The reply is sent.\n"
        )
        for name, value in (
            ("PROFILE_DIR", self.profile),
            ("DB_PATH", self.profile / "db" / "hw.db"),
            ("PROJECTS_PATH", self.profile / "config" / "projects.json"),
        ):
            patcher = patch.object(hwlib, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.z = types.ModuleType("hw")
        self.z.__file__ = str(HOME / "bin/hw")
        with patch.dict(os.environ, {"HW_PROFILE_DIR": str(self.profile)}):
            exec(compile((HOME / "bin/hw").read_text(), self.z.__file__, "exec"), self.z.__dict__)
        # the coordinator's lock, watcher, board and checks of the user's checkout are not what this is about
        for target, kwargs in (
            ("require_lock", {}),
            ("require_capacity", {}),
            ("cmd_lock", {}),
            ("holds_lock", {"return_value": True}),
            ("watcher_alive", {"return_value": 1}),
            ("board_line", {"return_value": "board: (not started)"}),
            ("start_closed_work_check", {}),
            ("previous_memories", {"return_value": []}),
            ("script_findings", {"return_value": []}),
        ):
            patcher = patch.object(self.z, target, **kwargs)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.conn = self.z.db()
        self.addCleanup(self.conn.close)
        self.conn.execute("INSERT INTO tasks(id,title,worktype,status,created_at,updated_at) VALUES (1,'Smoke','task','active','x','x')")
        self.conn.commit()

    # ------------------------------------------------------------ its own herdr server

    def start_server(self, **env):
        log = open(self.root / "server.log", "a")
        self.addCleanup(log.close)
        self.server = subprocess.Popen(["herdr", "--session", SESSION, "server"], stdout=log, stderr=log, env=os.environ | env, start_new_session=True)
        self.wait("its herdr server", lambda: herdr("workspace", "list").returncode == 0, 60)

    def stop_server(self):
        if self.server:
            herdr("session", "stop", SESSION)
            self.server.wait(60)
            self.server = None

    def wait(self, what, test, seconds):
        deadline = time.monotonic() + seconds
        while not test():
            self.assertLess(time.monotonic(), deadline, f"waited {seconds} s for {what}")
            time.sleep(1)

    def running(self, pane):
        """The `claude` process in `pane`, or None."""
        info = said(herdr("pane", "process-info", "--pane", pane))["process_info"]
        return next((p for p in info["foreground_processes"] if Path((p.get("argv") or [""])[0]).name == "claude"), None)

    def transcript(self, sid):
        found = list((Path.home() / ".claude" / "projects").glob(f"*/{sid}.jsonl"))
        return found[0].read_text() if found else ""

    def refusals(self, sid):
        """The guard's refusals in the conversation: tool results that hold its words."""
        results = [
            part
            for line in self.transcript(sid).splitlines()
            for part in (json.loads(line).get("message", {}).get("content") or [])
            if isinstance(part, dict) and part.get("type") == "tool_result"
        ]
        return [json.dumps(part.get("content")) for part in results if "hw-deny" in json.dumps(part.get("content"))]

    def rests(self, agent):
        return said(herdr("agent", "get", agent))["agent"]["agent_status"] in ("idle", "done")

    def say(self, label, value):
        print(f"  {label}: {value}")

    def test_a_restarted_worker_is_as_guarded_as_before(self):
        self.start_server()
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            try:
                self.z.cmd_spawn(["1", "repo=demo", "base=main", "branch=task/smoke", f"brief={self.brief}", "hat=review"])
            except SystemExit:
                self.fail(f"spawn failed:\n{out.getvalue()}\n{herdr('agent', 'read', 'review-t1', '--source', 'visible').stdout}")
        print("\nspawned:\n" + out.getvalue().strip())
        self.assertNotIn("herdr was not told", out.getvalue())
        s = dict(self.conn.execute("SELECT * FROM sessions").fetchone())
        sid, agent = s["claude_session_id"], s["agent"]
        self.wait("the brief's refused write", lambda: self.refusals(sid) and self.rests(agent), TURN_SECONDS)
        before = self.running(s["pane_id"])["argv"]
        self.say("refused before", self.refusals(sid)[0][:200])
        self.say("launch before", " ".join(before))

        self.stop_server()
        self.start_server(**ASK_ON_RESUME)
        self.wait("the restored pane", lambda: herdr("pane", "get", s["pane_id"]).returncode == 0, 60)
        time.sleep(10)  # what herdr would resume, it types within seconds of the restore
        self.assertIsNone(self.running(s["pane_id"]))
        restored = said(herdr("pane", "get", s["pane_id"]))["pane"]
        self.say("restored pane", f"terminal {s['terminal_id']} -> {restored['terminal_id']}, no claude in it")
        self.assertNotEqual(restored["terminal_id"], s["terminal_id"])
        time.sleep(90)  # the conversation is older than the resume question's threshold

        asked, keys = [], []
        real_read, real_keys = self.z.hwrunner.read_screen, self.z.hwrunner.send_keys

        def read_screen(*args, **kwargs):
            r = real_read(*args, **kwargs)
            if "Resume full session as-is" in r.stdout and not asked:
                asked.append(r.stdout)
            return r

        def send_keys(name, *pressed):
            keys.append(pressed)
            return real_keys(name, *pressed)

        out = io.StringIO()
        with (
            contextlib.redirect_stdout(out),
            contextlib.redirect_stderr(out),
            patch.object(self.z.hwrunner, "read_screen", side_effect=read_screen),
            patch.object(self.z.hwrunner, "send_keys", side_effect=send_keys),
        ):
            self.z.cmd_start([])
        line = next((l for l in out.getvalue().splitlines() if "brought back" in l), out.getvalue())
        self.say("start said", line)
        self.assertIn("S1 restarted with its kit", line)
        self.say("resume question on screen", "\n" + "\n".join(asked[0].rstrip().splitlines()[-12:]) if asked else "not shown")
        self.say("keys pressed", keys)
        if asked:
            self.assertIn(("down", "enter"), keys)

        row = dict(self.conn.execute("SELECT * FROM sessions").fetchone())
        process = self.running(row["pane_id"])
        after = process["argv"]
        self.say("launch after", " ".join(after))
        self.assertEqual(after, before[: before.index("--session-id")] + ["--resume", sid])
        environment = subprocess.run(["ps", "-Eww", "-o", "command=", "-p", str(process["pid"])], capture_output=True, text=True).stdout
        for name in ("HW_SESSION=S1", "HW_HAT=review", f"HW_WORKTREE={self.worktree}", f"HW_PROFILE_DIR={self.profile}"):
            self.assertIn(name, environment)
        self.say("environment", "HW_SESSION, HW_HAT, HW_WORKTREE and HW_PROFILE_DIR are the session's")

        count = len(self.refusals(sid))
        self.assertEqual(herdr("agent", "prompt", agent, TRY + "Then reply with the single word AGAIN.").returncode, 0)
        self.wait("the write to be refused again, in the same conversation", lambda: len(self.refusals(sid)) > count and self.rests(agent), TURN_SECONDS)
        self.say("refused after", self.refusals(sid)[-1][:200])
        self.assertFalse((self.worktree / "refused.txt").exists())
        text = self.transcript(sid)
        for coordinator_text in ("Herdwright session start", "operating manual", "isCompactSummary"):
            self.assertNotIn(coordinator_text, text)
        self.say("conversation", f"{sid}: one transcript, no summary, no coordinator start or manual")

        # a conversation Claude Code does not have: it is up for a moment, then quits
        self.conn.execute("UPDATE sessions SET claude_session_id=?", (str(uuid.uuid4()),))
        self.conn.commit()
        self.stop_server()
        self.start_server()
        # for a few seconds `pane get` answers while `process-info` says pane_not_found: such a session is held for a later look
        self.wait("herdr to read the restored pane", lambda: herdr("pane", "process-info", "--pane", row["pane_id"]).returncode == 0, 60)
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            self.z.cmd_start([])
        line = next((l for l in out.getvalue().splitlines() if "brought back" in l), out.getvalue())
        self.say("start said of a conversation that is gone", line)
        self.assertIn("S1 NOT restarted: ", line)
        self.assertIn("No conversation found", line)


if __name__ == "__main__":
    unittest.main()
