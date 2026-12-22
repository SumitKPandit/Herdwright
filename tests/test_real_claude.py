"""The real `claude` CLI does what Herdwright's hooks rely on, in a scratch folder whose hooks are stubs (bin/hw's own
hooks would take this profile's lock). Uses the signed-in account (haiku); skipped when `claude` is not logged in."""

import json
import os
import shutil
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path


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


if __name__ == "__main__":
    unittest.main()
