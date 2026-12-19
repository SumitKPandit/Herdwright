import contextlib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
import uuid
from pathlib import Path

import _load
from _e2e import FAKES, RUN_HW, World, store

RUNS_HERDR = re.compile(r"""\[\s*["']herdr["']\s*,""")  # herdr as the program of a command list


class RunnerLayerTests(unittest.TestCase):
    def test_only_the_runner_layer_runs_herdr(self):
        """Every herdr command is run by bin/lib/hwrunner.py, so a second runner is one new module and no caller changes."""
        bin_dir = _load.HOME / "bin"
        callers = sorted(
            str(f.relative_to(_load.HOME))
            for f in bin_dir.rglob("*")
            if f.is_file() and "__pycache__" not in f.parts and f.name != "hwrunner.py" and RUNS_HERDR.search(f.read_text(errors="ignore"))
        )
        self.assertEqual(callers, [])
        self.assertRegex((bin_dir / "lib" / "hwrunner.py").read_text(), RUNS_HERDR)


class RunnerServerTests(unittest.TestCase):
    """`bin/hw runner start`: the runner's server runs afterwards, whoever started it (T441 Story 1)."""

    def setUp(self):
        self.w = World(self)

    def stop_server(self):
        (self.w.herdr / "herdr-stopped").write_text("")

    def server_starts(self):
        return [c for c in store.read(self.w.herdr)["calls"] if c == ["server"]]

    def test_start_starts_a_server_when_none_runs(self):
        self.stop_server()
        r = self.w.hw("runner", "start")
        self.assertIn("started the runner's server", r.stdout)
        answer = subprocess.run(["herdr", "agent", "list"], env=self.w.env(), capture_output=True, text=True)
        self.assertEqual(answer.returncode, 0, answer.stderr)

    def test_start_leaves_a_running_server_alone(self):
        r = self.w.hw("runner", "start")
        self.assertIn("the runner's server already runs", r.stdout)
        self.assertEqual(self.server_starts(), [])
        self.assertNotIn(["server", "stop"], store.read(self.w.herdr)["calls"])

    def test_a_server_that_does_not_come_up_is_said_within_the_limit(self):
        """It ends at once (herdr refuses) or never answers (it hangs): run_hw.py sets the limit to 2 s."""
        for world_file, words in (("herdr-refuses", "herdr refuses this command"), ("herdr-server-hangs", "did not answer within 2 s")):
            with self.subTest(world_file):
                self.stop_server()
                (self.w.herdr / world_file).write_text("server\n")
                began = time.monotonic()
                r = self.w.hw("runner", "start", check=False)
                self.assertLess(time.monotonic() - began, 10)
                self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
                self.assertIn(words, r.stderr)
                (self.w.herdr / world_file).unlink()

    def test_start_says_herdr_is_not_installed(self):
        path = os.pathsep.join(d for d in self.w.env()["PATH"].split(os.pathsep) if not (Path(d) / "herdr").exists())
        r = subprocess.run([*RUN_HW, "runner", "start"], env=self.w.env() | {"PATH": path}, capture_output=True, text=True, cwd=self.w.root, timeout=60)
        self.assertEqual(r.returncode, 3, r.stdout + r.stderr)
        self.assertIn("herdr is not installed", r.stderr)


def real_herdr():
    """The herdr installed on this machine, never the fake."""
    path = os.pathsep.join(d for d in os.environ.get("PATH", "").split(os.pathsep) if Path(d).resolve() != (FAKES / "bin").resolve())
    return shutil.which("herdr", path=path)


@unittest.skipUnless(real_herdr(), "herdr is not installed")
class RealRunnerServerTests(unittest.TestCase):
    """The real herdr, in a throwaway named session (`--session`), never the user's own server (T441 Story 2)."""

    def test_the_server_outlives_the_process_group_that_started_it(self):
        herdr = [real_herdr(), "--session", f"hw-test-{uuid.uuid4().hex[:8]}"]
        self.addCleanup(subprocess.run, [*herdr[:1], "session", "delete", herdr[2]], capture_output=True)
        self.addCleanup(subprocess.run, [*herdr, "server", "stop"], capture_output=True)
        log = Path(self.enterContext(tempfile.TemporaryDirectory())) / "server.log"
        starter = subprocess.Popen(
            [
                sys.executable,
                "-c",
                "import sys, time; sys.path.insert(0, sys.argv[1]); import hwrunner; "
                "print(hwrunner.start_server(sys.argv[2], herdr=sys.argv[3:]), flush=True); time.sleep(60)",
                str(_load.HOME / "bin" / "lib"),
                str(log),
                *herdr,
            ],
            stdout=subprocess.PIPE,
            text=True,
            start_new_session=True,
        )
        self.addCleanup(starter.wait)
        self.assertEqual(starter.stdout.readline().strip(), "started", log.read_text() if log.exists() else "")
        os.killpg(starter.pid, signal.SIGHUP)
        with contextlib.suppress(PermissionError):  # the hangup may have ended the group already: macOS answers EPERM for one of exiting processes only (T394)
            os.killpg(starter.pid, signal.SIGKILL)
        starter.stdout.close()
        time.sleep(1)
        status = subprocess.run([*herdr, "status", "--json"], capture_output=True, text=True, timeout=10)
        self.assertTrue(json.loads(status.stdout)["server"]["running"], status.stdout)


if __name__ == "__main__":
    unittest.main()
