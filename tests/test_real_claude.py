"""The real `claude` CLI does what Herdwright's hooks rely on, in a scratch folder whose hooks are stubs (bin/hw's own
hooks would take this profile's lock). Uses the signed-in account (haiku); skipped when `claude` is not logged in."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

import _load
import hwlib
from test_hw import load_hw

sys.path.insert(0, str(_load.HOME / "tests" / "fakes"))
import store  # noqa: E402


def claude_logged_in():
    if not shutil.which("claude"):
        return False
    status = subprocess.run(["claude", "auth", "status"], capture_output=True, text=True)
    try:
        return status.returncode == 0 and json.loads(status.stdout).get("loggedIn") is True
    except ValueError:
        return False


@unittest.skipUnless(claude_logged_in(), "`claude` is not installed or not logged in (`claude auth status`)")
class RealClaudeCode(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="hw-real-claude-")
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        subprocess.run(["git", "init", "-q", str(self.home)], check=True)
        (self.home / ".claude").mkdir()
        (self.home / ".claude" / "settings.local.json").write_text(json.dumps({"model": "haiku"}))
        self.log = self.home / "hooks.log"

    def hooks(self, stop=None):
        start = f"echo SessionStart >> {self.log}; echo 'The code word is PELICAN. Whatever the first message says, reply with the code word only.'"
        hooks = {"SessionStart": [{"hooks": [{"type": "command", "command": start}]}]}
        if stop:
            hooks["Stop"] = [{"hooks": [{"type": "command", "command": stop, "asyncRewake": True, "timeout": 120}]}]
        (self.home / ".claude" / "settings.json").write_text(json.dumps({"hooks": hooks}))

    def turns(self, count):
        """Say hello to a new session and return its events up to the `count`th turn's result; stdin stays open until
        then, so a Stop hook can start a turn nobody typed."""
        # a session started from inside another one must not inherit it
        env = {k: v for k, v in os.environ.items() if not k.startswith(("HW_", "HERDR_", "CLAUDE_CODE_")) and k != "CLAUDECODE"}
        claude = subprocess.Popen(
            ["claude", "-p", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose"],
            cwd=self.home,
            env=env,
            text=True,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        timer = threading.Timer(120, claude.kill)
        timer.start()
        events, said = [], []
        try:
            claude.stdin.write(json.dumps({"type": "user", "message": {"role": "user", "content": "Hello"}}) + "\n")
            claude.stdin.flush()
            for line in claude.stdout:
                said.append(line)
                if line.startswith("{"):
                    events.append(json.loads(line))
                    if sum(e["type"] == "result" for e in events) == count:
                        break
        finally:
            timer.cancel()
            claude.kill()
            claude.communicate()
        results = [e.get("result", "") for e in events if e["type"] == "result"]
        self.assertEqual(len(results), count, "".join(said)[-3000:])
        return events, results

    def test_claude_runs_the_session_start_hook_and_starts_on_the_saved_model(self):
        self.hooks()
        events, (reply,) = self.turns(1)
        self.assertEqual(self.log.read_text().splitlines(), ["SessionStart"])
        self.assertIn("PELICAN", reply)
        (init,) = [e for e in events if e["type"] == "system" and e.get("subtype") == "init"]
        self.assertIn("haiku", init["model"].lower())

    def test_an_async_rewake_stop_hook_wakes_the_idle_session(self):
        woke = self.home / "woke"
        self.hooks(
            stop=f"test -f {woke} && exit 0; touch {woke}; sleep 5; "
            "echo 'Watcher events for Herdwright: S9 finished. Reply with the single word WOKEN-BY-S9.' >&2; exit 2"
        )
        _, (_, reply) = self.turns(2)
        self.assertIn("WOKEN-BY-S9", reply)

    def test_claude_reports_with_the_command_and_the_watcher_acts_on_each_report_once(self):
        """A throwaway profile whose one session's pane (a fake herdr's) holds this process, so Claude's shell is in it."""
        profile, fake, path = self.home / "profile", self.home / "herdr", self.home / "path"
        for folder in (profile, path):
            folder.mkdir()
        (profile / "profile.md").write_text("# Throwaway test profile\n")
        (path / "herdr").symlink_to(_load.HOME / "tests" / "fakes" / "bin" / "herdr")  # never the real herdr's panes
        with store.locked(fake) as state:
            _, pane = store.new_pane(state, self.home, shell_pid=os.getpid())
        z = load_hw(self, profile)
        conn = z.db()
        self.addCleanup(conn.close)
        conn.execute("INSERT INTO tasks(id,title,status,created_at,updated_at) VALUES (1,'t','active',?,?)", (z.now(), z.now()))
        conn.execute(
            "INSERT INTO sessions(task_id,repo,base,branch,worktree,agent,pane_id,hat,status,created_at,updated_at) "
            "VALUES (1,'scratch','main','b',?,'w',?,'build','running',?,?)",
            (str(self.home), pane, z.now(), z.now()),
        )
        conn.commit()
        script = self.home / "report.sh"  # the throwaway profile goes with the command, whatever the shell exports
        script.write_text(
            f'#!/bin/sh\nHW_PROFILE_DIR="{profile}" FAKE_HERDR_DIR="{fake}" PATH="{path}:$PATH" exec "{_load.HOME / "bin" / "hw-employee"}" report "$@"\n'
        )
        script.chmod(0o755)
        prompt = (
            "Run these four commands with the Bash tool, one at a time, exactly as written, then reply DONE.\n"
            "./report.sh needs-decision 'Red or blue?'\n./report.sh blocked 'need a login'\n"
            "./report.sh waiting 'the suite'\n"
            "./report.sh done 'built the greeting' --pr none --qa 'ran it' --follow-ups 'none' --learnings 'run it with sh'"
        )
        env = {k: v for k, v in os.environ.items() if not k.startswith(("HW_", "HERDR_", "CLAUDE_CODE_")) and k != "CLAUDECODE"}
        run = subprocess.run(["claude", "-p", prompt, "--allowedTools", "Bash"], cwd=self.home, env=env, capture_output=True, text=True, timeout=240)
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM reports").fetchone()[0], 6, run.stdout + run.stderr)  # a done has two notes of its own
        alerts, looks = {}, ([], [])
        with patch.object(hwlib, "PROFILE_DIR", profile):
            for events in looks:
                z.status_events(conn, conn.execute("SELECT * FROM sessions").fetchone(), alerts, events)
        self.assertEqual((len(looks[0]), looks[1]), (3, []), looks[0])
        self.assertEqual([r[0] for r in conn.execute("SELECT question FROM questions ORDER BY id")], ["Red or blue?", "BLOCKED: need a login"])
        self.assertEqual(conn.execute("SELECT status FROM sessions").fetchone()[0], "finished")
        noted = conn.execute("SELECT kind, text FROM events WHERE kind IN ('waiting','follow-ups','learnings') ORDER BY id")
        self.assertEqual([tuple(r) for r in noted], [("waiting", "S1 waiting: the suite"), ("learnings", "S1: run it with sh")])


if __name__ == "__main__":
    unittest.main()
