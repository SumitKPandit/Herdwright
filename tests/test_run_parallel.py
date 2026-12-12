import json
import re
import subprocess
import sys
import tempfile
import textwrap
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

    def run_runner(self, folder, *args):
        r = subprocess.run([sys.executable, "-B", str(RUNNER), *args], cwd=folder, capture_output=True, text=True,
                           timeout=120)
        return r.returncode, r.stdout + r.stderr

    def discover_count(self, folder):
        r = subprocess.run([sys.executable, "-B", "-m", "unittest", "discover"], cwd=folder, capture_output=True,
                           text=True, timeout=120)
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
        folder = self.folder({**PASSING, "test_bad.py": """
            import unittest
            class Broken(unittest.TestCase):
                def test_sums(self): self.assertEqual(1 + 1, 3, "arithmetic is off")
            """})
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
        folder = self.folder({**PASSING, "test_crash.py": """
            import os, unittest
            class Crashes(unittest.TestCase):
                def test_exit(self): os._exit(0)
            """})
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


if __name__ == "__main__":
    unittest.main()
