import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import textwrap
import time
import unittest
from pathlib import Path

RUNNER = Path(__file__).resolve().parent / "run_parallel.py"

PASSING = {
    "test_one.py": """
        import unittest
        class First(unittest.TestCase):
            def test_a(self): pass
            def test_b(self): pass
        class Second(unittest.TestCase):
            def test_c(self): pass
        """,
    "test_two.py": """
        import unittest
        class Third(unittest.TestCase):
            def test_d(self): pass
        """,
}


def ran_count(output):
    return sum(int(n) for n in re.findall(r"^Ran (\d+) tests?", output, re.M))


class RunnerTests(unittest.TestCase):
    def folder(self, modules):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        for name, body in modules.items():
            (Path(tmp.name) / name).write_text(textwrap.dedent(body))
        return Path(tmp.name)

    def run_runner(self, folder, *args, slot=None):
        """Its own slot by default, so this nested run never waits on the full run that contains it."""
        env = {**os.environ, "HW_TEST_RUN_SLOT": str(slot or folder / ".slot")}
        r = subprocess.run([sys.executable, "-B", str(RUNNER), *args], cwd=folder, capture_output=True, text=True, timeout=120, env=env)
        return r.returncode, r.stdout + r.stderr

    def discover_count(self, folder):
        r = subprocess.run([sys.executable, "-B", "-m", "unittest", "discover"], cwd=folder, capture_output=True, text=True, timeout=120)
        return ran_count(r.stderr)

    def total(self, output):
        found = re.search(r"^ran (\d+) tests in (\d+) classes", output, re.M)
        self.assertIsNotNone(found, output)
        return int(found.group(1))

    def test_a_passing_folder_exits_zero_and_counts_every_test(self):
        folder = self.folder(PASSING)
        code, out = self.run_runner(folder, "--jobs", "2")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.total(out), 4)
        self.assertEqual(self.total(out), self.discover_count(folder))

    def test_a_failing_class_fails_the_run_and_its_failure_is_printed(self):
        folder = self.folder(
            {
                **PASSING,
                "test_bad.py": """
            import unittest
            class Broken(unittest.TestCase):
                def test_sums(self): self.assertEqual(1 + 1, 3, "arithmetic is off")
            """,
            }
        )
        code, out = self.run_runner(folder)
        self.assertEqual(code, 1, out)
        self.assertIn("FAILED test_bad.Broken", out)
        self.assertIn("test_sums", out)
        self.assertIn("arithmetic is off", out)
        self.assertEqual(self.total(out), 5)

    def test_a_module_that_fails_to_import_fails_the_run(self):
        folder = self.folder({**PASSING, "test_noimport.py": "raise RuntimeError('cannot load me')\n"})
        code, out = self.run_runner(folder)
        self.assertEqual(code, 1, out)
        self.assertIn("FAILED test_noimport", out)
        self.assertIn("cannot load me", out)

    def test_a_class_that_crashes_without_a_summary_fails_the_run(self):
        folder = self.folder(
            {
                **PASSING,
                "test_crash.py": """
            import os, unittest
            class Crashes(unittest.TestCase):
                def test_exit(self): os._exit(0)
            """,
            }
        )
        code, out = self.run_runner(folder)
        self.assertEqual(code, 1, out)
        self.assertIn("FAILED test_crash.Crashes", out)

    def test_a_folder_with_no_test_classes_fails_the_run(self):
        folder = self.folder({"helper.py": "VALUE = 1\n"})
        code, out = self.run_runner(folder)
        self.assertEqual(code, 1, out)
        self.assertIn("no test classes found", out)
        self.assertFalse((folder / ".timings.json").exists())

    def test_classes_start_slowest_first(self):
        sys.path.insert(0, str(RUNNER.parent))
        self.addCleanup(sys.path.remove, str(RUNNER.parent))
        import run_parallel

        timings = {"m.Fast": 1.0, "m.Slow": 30.0, "m.Middle": 5.0}
        order = run_parallel.slowest_first(["m.Fast", "m.Middle", "m.New", "m.Slow"], timings)
        self.assertEqual(order, ["m.New", "m.Slow", "m.Middle", "m.Fast"])

    def test_a_first_run_without_durations_runs_every_test_and_records_them(self):
        folder = self.folder(PASSING)
        self.assertFalse((folder / ".timings.json").exists())
        code, out = self.run_runner(folder)
        self.assertEqual(code, 0, out)
        self.assertEqual(self.total(out), self.discover_count(folder))
        recorded = json.loads((folder / ".timings.json").read_text())
        self.assertEqual(sorted(recorded), ["test_one.First", "test_one.Second", "test_two.Third"])


WAITING = "waiting for the test run in "


class QueueTests(unittest.TestCase):
    """One run at a time on the machine: a second run waits for the slot, which a dead run never keeps."""

    folder, run_runner, total = RunnerTests.folder, RunnerTests.run_runner, RunnerTests.total

    def setUp(self):
        self.shared = self.folder({})
        self.slot = self.shared / "test-run.slot"
        self.marks = self.shared / "marks"
        self.marks.mkdir()

    def holding_folder(self):
        """A folder whose one test marks that it started, then holds until the test writes `release`."""
        return self.folder(
            {
                "test_hold.py": f"""
            import time, unittest
            from pathlib import Path
            MARKS = Path({str(self.marks)!r})
            class Holds(unittest.TestCase):
                def test_holds(self):
                    (MARKS / "first-started").write_text(str(time.time()))
                    deadline = time.monotonic() + 60
                    while not (MARKS / "release").exists() and time.monotonic() < deadline:
                        time.sleep(0.05)
                    (MARKS / "first-ended").write_text(str(time.time()))
            """
            }
        )

    def marking_folder(self):
        """PASSING plus a test that records when it started."""
        return self.folder(
            {
                **PASSING,
                "test_mark.py": f"""
            import time, unittest
            from pathlib import Path
            class Marks(unittest.TestCase):
                def test_marks(self): (Path({str(self.marks)!r}) / "second-started").write_text(str(time.time()))
            """,
            }
        )

    def start_holder(self):
        holder = self.holding_folder()
        p = subprocess.Popen(
            [sys.executable, "-B", str(RUNNER)],
            cwd=holder,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            start_new_session=True,
            env={**os.environ, "HW_TEST_RUN_SLOT": str(self.slot)},
        )
        self.addCleanup(lambda: p.poll() is None and os.killpg(p.pid, signal.SIGKILL))
        self.addCleanup(p.stdout.close)
        deadline = time.monotonic() + 60
        while not (self.marks / "first-started").exists():
            self.assertLess(time.monotonic(), deadline, "the holding run never started its test")
            self.assertIsNone(p.poll(), p.stdout.read() if p.poll() is not None else "")
            time.sleep(0.05)
        return holder, p

    def test_a_lone_run_does_not_wait(self):
        code, out = self.run_runner(self.marking_folder(), slot=self.slot)
        self.assertEqual(code, 0, out)
        self.assertNotIn(WAITING, out)
        self.assertEqual(self.total(out), 5)

    def test_a_run_whose_holder_was_killed_does_not_block_the_next(self):
        _, holder = self.start_holder()
        os.killpg(holder.pid, signal.SIGKILL)
        holder.wait(timeout=30)
        code, out = self.run_runner(self.marking_folder(), slot=self.slot)
        self.assertEqual(code, 0, out)
        self.assertNotIn(WAITING, out)
        self.assertEqual(self.total(out), 5)

    def test_a_second_run_waits_for_the_first_then_runs(self):
        holder_folder, holder = self.start_holder()
        second = subprocess.Popen(
            [sys.executable, "-B", str(RUNNER)],
            cwd=self.marking_folder(),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            start_new_session=True,
            env={**os.environ, "HW_TEST_RUN_SLOT": str(self.slot)},
        )
        self.addCleanup(lambda: second.poll() is None and os.killpg(second.pid, signal.SIGKILL))
        first_line = second.stdout.readline()
        self.assertIn(f"{WAITING}{holder_folder.resolve()} (pid {holder.pid}, started ", first_line)
        self.assertFalse((self.marks / "second-started").exists(), "the second run started a test while waiting")
        (self.marks / "release").write_text("")
        out = first_line + second.communicate(timeout=120)[0]
        self.assertEqual(holder.wait(timeout=60), 0)
        self.assertEqual(second.returncode, 0, out)
        self.assertEqual(self.total(out), 5)
        first_ended = float((self.marks / "first-ended").read_text())
        self.assertGreaterEqual(float((self.marks / "second-started").read_text()), first_ended)

    def test_a_left_over_slot_file_does_not_make_a_run_wait(self):
        self.slot.write_text("pid 999999 folder /nowhere started 00:00:00\n")
        code, out = self.run_runner(self.marking_folder(), slot=self.slot)
        self.assertEqual(code, 0, out)
        self.assertNotIn(WAITING, out)
        self.assertEqual(self.total(out), 5)


if __name__ == "__main__":
    unittest.main()
