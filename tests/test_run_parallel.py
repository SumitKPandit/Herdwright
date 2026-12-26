import contextlib
import json
import os
import re
import shutil
import signal
import sqlite3
import subprocess
import sys
import tempfile
import textwrap
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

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

    def test_a_completed_failure_is_reported_while_an_earlier_class_is_still_running(self):
        folder = self.folder(
            {
                "test_a_hold.py": """
                    import time, unittest
                    from pathlib import Path

                    class Earlier(unittest.TestCase):
                        def test_waits_for_release(self):
                            Path("started").touch()
                            while not Path("release").exists():
                                time.sleep(0.05)
                """,
                "test_z_fail.py": """
                    import atexit, unittest
                    from pathlib import Path

                    class Later(unittest.TestCase):
                        def test_fails(self):
                            atexit.register(Path("failed-exited").touch)
                            self.fail("sentinel failure")
                """,
            }
        )
        summary = "FAILED test_z_fail.Later (1 tests,"
        trace = "AssertionError: sentinel failure"
        stdout = folder / "runner-output"
        with stdout.open("w") as log:
            runner = subprocess.Popen(
                [sys.executable, "-B", str(RUNNER), "--jobs", "2", "--limit", "120"],
                cwd=folder,
                stdout=log,
                stderr=subprocess.STDOUT,
                start_new_session=True,
                env={**os.environ, "HW_TEST_RUN_SLOT": str(folder / ".slot")},
            )
        release = folder / "release"
        self.addCleanup(runner.wait, timeout=60)
        self.addCleanup(lambda: runner.poll() is None and os.killpg(runner.pid, signal.SIGKILL))
        self.addCleanup(release.touch)
        deadline = time.monotonic() + 30
        while True:
            before_release = stdout.read_text()
            held = (folder / "started").exists()
            failed = (folder / "failed-exited").exists()
            if (held and failed and trace in before_release) or runner.poll() is not None or time.monotonic() >= deadline:
                break
            time.sleep(0.05)
        self.assertTrue(held, "the earlier class did not start")
        self.assertTrue(failed, "the failing class did not exit")
        self.assertIsNone(runner.poll(), before_release)
        self.assertNotIn("ok test_a_hold.Earlier", before_release)

        release.touch()
        code = runner.wait(timeout=60)
        out = stdout.read_text()
        self.assertEqual(code, 1, out)
        self.assertIn("ran 2 tests in 2 classes", out)
        self.assertIn("ok test_a_hold.Earlier", out)
        self.assertEqual(out.count(summary), 1, out)
        self.assertEqual(out.count(trace), 1, out)
        for text in (summary, "Traceback (most recent call last):", trace):
            with self.subTest(text=text):
                self.assertIn(text, before_release, "missing output while the earlier class was still held")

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

    def test_a_class_past_the_time_limit_fails_by_name_and_only_its_processes_are_stopped(self):
        folder = self.folder(PASSING)
        marks = folder / "started"
        (folder / "test_hang.py").write_text(
            textwrap.dedent(f"""
            import os, subprocess, time, unittest
            class Hangs(unittest.TestCase):
                def test_never_ends_in_time(self):
                    own = subprocess.Popen(["/bin/sleep", "300"], start_new_session=True)  # a session of its own
                    bare = subprocess.Popen(["/bin/sleep", "300"], env={{}})  # an environment of its own
                    with open({str(marks)!r}, "w") as f:
                        f.write(f"{{os.getpid()}} {{own.pid}} {{bare.pid}}")
                    time.sleep(300)
            """)
        )
        bystander = subprocess.Popen(["/bin/sleep", "300"])  # not of the run: it must live on
        self.addCleanup(bystander.wait)
        self.addCleanup(bystander.kill)
        # one slot: the classes after test_hang.Hangs run only if its slot is freed
        code, out = self.run_runner(folder, "--jobs", "1", "--limit", "20")
        self.assertEqual(code, 1, out)
        self.assertIn("FAILED test_hang.Hangs", out)
        self.assertIn("still running after 20 s: stopped", out)
        self.assertIn("test_never_ends_in_time", out)  # what it had printed
        self.assertIn("ok test_two.Third", out)
        self.assertEqual(self.total(out), 4)
        self.assertIsNone(bystander.poll(), "a process the run did not start was stopped")
        for pid in map(int, marks.read_text().split()):
            deadline = time.monotonic() + 30
            while subprocess.run(["/bin/ps", "-p", str(pid)], capture_output=True).returncode == 0:
                self.assertLess(time.monotonic(), deadline, f"process {pid} of the stopped class lives on")
                time.sleep(0.05)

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


WAITING = "waiting for "


class QueueTests(unittest.TestCase):
    """Runs on one machine share its class slots: together they run no more classes at once than one run alone, and a
    dead run never keeps a slot."""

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

    def run_classes_folder(self, run):
        """Four classes that each record when they ran, as `<run>-<class>`, and end only once the test writes `release`."""
        return self.folder(
            {
                "test_marked.py": f"""
            import time, unittest
            from pathlib import Path
            MARKS = Path({str(self.marks)!r})
            def marks(self):
                name, began = "{run}-" + type(self).__name__, time.time()
                (MARKS / (name + ".began")).write_text("")
                while not (MARKS / "release").exists() and time.time() < began + 60:
                    time.sleep(0.05)
                time.sleep(0.3)
                (MARKS / (name + ".ran")).write_text(f"{{began}} {{time.time()}}")
            class A(unittest.TestCase): test_marks = marks
            class B(unittest.TestCase): test_marks = marks
            class C(unittest.TestCase): test_marks = marks
            class D(unittest.TestCase): test_marks = marks
            """
            }
        )

    def start_run(self, folder, *args):
        p = subprocess.Popen(
            [sys.executable, "-B", str(RUNNER), *args],
            cwd=folder,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            start_new_session=True,
            env={**os.environ, "HW_TEST_RUN_SLOT": str(self.slot)},
        )
        self.addCleanup(lambda: p.poll() is None and os.killpg(p.pid, signal.SIGKILL))
        self.addCleanup(p.stdout.close)
        return p

    def await_marks(self, p, pattern, count):
        deadline = time.monotonic() + 60
        while len(list(self.marks.glob(pattern))) < count:
            self.assertLess(time.monotonic(), deadline, f"the run never wrote {count} of {pattern}")
            self.assertIsNone(p.poll(), p.stdout.read() if p.poll() is not None else "")
            time.sleep(0.05)

    def start_holder(self):
        """A run with one class slot, held by its one class until `release`."""
        p = self.start_run(self.holding_folder(), "--jobs", "1")
        self.await_marks(p, "first-started", 1)
        return p

    def test_a_lone_run_does_not_wait(self):
        code, out = self.run_runner(self.marking_folder(), slot=self.slot)
        self.assertEqual(code, 0, out)
        self.assertNotIn(WAITING, out)
        self.assertEqual(self.total(out), 5)

    def test_a_run_whose_holder_was_killed_does_not_block_the_next(self):
        holder = self.start_holder()
        os.killpg(holder.pid, signal.SIGKILL)
        holder.wait(timeout=30)
        code, out = self.run_runner(self.marking_folder(), "--jobs", "1", slot=self.slot)
        self.assertEqual(code, 0, out)
        self.assertNotIn(WAITING, out)
        self.assertEqual(self.total(out), 5)

    def test_a_second_run_runs_its_classes_while_the_first_still_holds_one(self):
        holder = self.start_run(self.holding_folder(), "--jobs", "2")
        self.await_marks(holder, "first-started", 1)
        code, out = self.run_runner(self.marking_folder(), "--jobs", "2", slot=self.slot)
        self.assertEqual(code, 0, out)
        self.assertEqual(self.total(out), 5)
        self.assertFalse((self.marks / "first-ended").exists(), "the second run ran only after the first")
        (self.marks / "release").write_text("")
        self.assertEqual(holder.wait(timeout=60), 0)

    def test_runs_together_never_run_more_classes_than_the_slots(self):
        first = self.start_run(self.run_classes_folder("first"), "--jobs", "2")
        self.await_marks(first, "first-*.began", 2)
        second = self.start_run(self.run_classes_folder("second"), "--jobs", "2")
        line = second.stdout.readline()
        self.assertIn(WAITING, line)  # both slots are the first run's
        (self.marks / "release").write_text("")
        for p, said in ((first, ""), (second, line)):
            out = said + p.communicate(timeout=120)[0]
            self.assertEqual(p.returncode, 0, out)
            self.assertEqual(self.total(out), 4)
        ran = {path.stem: tuple(map(float, path.read_text().split())) for path in self.marks.glob("*.ran")}
        self.assertEqual(len(ran), 8)
        for began, _ in ran.values():
            self.assertLessEqual(sum(b <= began < e for b, e in ran.values()), 2, ran)
        starts = lambda run: [began for name, (began, _) in ran.items() if name.startswith(run)]
        self.assertLess(min(starts("second")), max(starts("first")), "the second run got no slot until the first had ended")

    def test_a_released_slot_is_free_although_a_starting_process_still_has_a_copy_of_it(self):
        sys.path.insert(0, str(RUNNER.parent))
        self.addCleanup(sys.path.remove, str(RUNNER.parent))
        import run_parallel

        with mock.patch.dict(os.environ, {"HW_TEST_RUN_SLOT": str(self.slot)}):
            with run_parallel.class_slot(1, threading.Event()) as held:
                copy = os.dup(held.fileno())  # what a child has between its fork and its exec
        self.addCleanup(os.close, copy)
        again = run_parallel.free_slot(str(self.slot), 1)
        self.assertIsNotNone(again, "a lone run would wait for its own released slot")
        again.close()

    def test_a_left_over_slot_file_does_not_make_a_run_wait(self):
        for left in (f"{self.slot}.0", f"{self.slot}.turn.5", str(self.slot)):
            Path(left).write_text("pid 999999 folder /nowhere started 00:00:00\n")
        code, out = self.run_runner(self.marking_folder(), "--jobs", "1", slot=self.slot)
        self.assertEqual(code, 0, out)
        self.assertNotIn(WAITING, out)
        self.assertEqual(self.total(out), 5)


HOME = RUNNER.parents[1]
RELIED = "relied on the full-suite run of "
NOT_RECORDED = "not recorded"


class SuiteRecordTests(unittest.TestCase):
    """In a Herdwright checkout's `tests/`, one passed run per state of the code: a later run relies on its record."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.profile = self.root / "profile"
        self.profile.mkdir()
        self.runs, self.flags = self.root / "runs", self.root / "flags"
        self.flags.mkdir()
        self.repo = self.checkout("core")

    def checkout(self, name):
        """A throwaway Herdwright checkout with one test, which counts its runs outside the repository and obeys the flag
        files: `hold` (wait until it goes), `fail`, `touch` (change a tracked file while it runs)."""
        repo = self.root / name
        repo.mkdir()
        for folder in ("profile.template", "bin/lib"):
            shutil.copytree(HOME / folder, repo / folder, ignore=shutil.ignore_patterns("__pycache__"))
        (repo / "tests").mkdir()
        shutil.copy(RUNNER, repo / "tests" / "run_parallel.py")
        self.write(".gitignore", "__pycache__/\ntests/.timings.json\n", repo)
        self.write("code.txt", f"{name}\n", repo)
        self.write(
            "tests/test_count.py",
            textwrap.dedent(
                f"""
                import time, unittest
                from pathlib import Path
                FLAGS = Path({str(self.flags)!r})
                class Counts(unittest.TestCase):
                    def test_counts(self):
                        with open({str(self.runs)!r}, "a") as runs:
                            runs.write("{name}\\n")
                        if (FLAGS / "touch").exists():
                            (Path(__file__).parent.parent / "code.txt").write_text("changed while running\\n")
                        deadline = time.monotonic() + 60
                        while (FLAGS / "hold").exists() and "{name}" == "core" and time.monotonic() < deadline:
                            time.sleep(0.05)
                        self.assertFalse((FLAGS / "fail").exists(), "flagged to fail")
                """
            ),
            repo,
        )
        self.git("init", "-q", "-b", "main", repo=repo)
        self.git("config", "user.email", "t@t", repo=repo)
        self.git("config", "user.name", "t", repo=repo)
        self.commit("init", repo)
        return repo

    def git(self, *args, repo=None):
        return subprocess.run(["git", "-C", str(repo or self.repo), *args], capture_output=True, text=True, check=True).stdout.strip()

    def write(self, name, text, repo=None):
        path = (repo or self.repo) / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    def commit(self, message="change", repo=None):
        self.git("add", ".", repo=repo)
        self.git("commit", "-qm", message, repo=repo)

    def env(self, **env):
        outside = {k: v for k, v in os.environ.items() if not k.startswith("HW_")}  # a worker session's HW_SESSION
        return {**outside, "HW_PROFILE_DIR": str(self.profile), "HW_TEST_RUN_SLOT": str(self.root / "slot"), **env}

    def run_suite(self, *args, repo=None, **env):
        r = subprocess.run(
            [sys.executable, "-B", "run_parallel.py", *args],
            cwd=(repo or self.repo) / "tests",
            capture_output=True,
            text=True,
            timeout=120,
            env=self.env(**env),
        )
        return r.returncode, r.stdout + r.stderr

    def start_suite(self, repo=None, **env):
        p = subprocess.Popen(
            [sys.executable, "-B", "run_parallel.py"],
            cwd=(repo or self.repo) / "tests",
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            start_new_session=True,
            env=self.env(**env),
        )
        self.addCleanup(p.stdout.close)
        self.addCleanup(lambda: p.poll() is None and os.killpg(p.pid, signal.SIGKILL))
        return p

    def count(self):
        return len(self.runs.read_text().splitlines()) if self.runs.exists() else 0

    def wait_for_runs(self, n, process):
        deadline = time.monotonic() + 60
        while self.count() < n:
            self.assertLess(time.monotonic(), deadline, "the run never started its test")
            self.assertIsNone(process.poll(), "the run ended before its test started")
            time.sleep(0.05)

    def records(self):
        """The passes the database holds, {tree: record}; the folder they were files in holds the runs' locks only."""
        folder, database = self.profile / ".cache" / "suite-passed", self.profile / "db" / "hw.db"
        self.assertEqual([p.name for p in folder.glob("*") if p.suffix != ".lock"], [])
        if not database.exists():
            return {}
        with contextlib.closing(sqlite3.connect(database)) as conn:
            return dict(conn.execute("SELECT tree, record FROM suite_passes"))

    def passes(self, *args, runs, **env):
        """Run the suite, expect exit 0 and `runs` test runs in total so far; returns the output."""
        code, out = self.run_suite(*args, **env)
        self.assertEqual((code, self.count()), (0, runs), out)
        return out

    def test_a_second_run_on_the_same_commit_runs_nothing_and_names_the_run_it_relies_on(self):
        self.passes(runs=1, HW_SESSION="S41")
        out = self.passes(runs=1)
        self.assertIn(f"{RELIED}S41 at ", out)
        self.assertIn(self.git("rev-parse", "HEAD")[:10], out)
        self.assertNotIn("ran 1 tests", out)

    def test_a_commit_of_only_plan_files_or_the_profile_reuses_the_pass(self):
        self.passes(runs=1)
        self.write("ai-workspace/changes/t1/plan.md", "- [x] 1. done\n")
        self.write("profile/notes.md", "mine\n")
        self.commit()
        self.assertIn(f"{RELIED}no session at ", self.passes(runs=1))

    def test_a_reuse_refuses_a_secret_added_to_a_plan_file(self):
        self.passes(runs=1)
        value = "hunter2" * 2
        self.write("ai-workspace/changes/t1/plan.md", "pass" + f"word = {value}\n")
        self.commit()
        code, out = self.run_suite()
        self.assertEqual((code, self.count()), (1, 1), out)
        self.assertIn("ai-workspace/changes/t1/plan.md:1", out)
        self.assertNotIn(value, out)

    def start_waiting(self, first_repo=None):
        """A run held in `first_repo`, and a run of the same code here that waits for it: (first, second, its line)."""
        (self.flags / "hold").write_text("")
        first = self.start_suite(repo=first_repo)
        self.wait_for_runs(1, first)
        second = self.start_suite(HW_TEST_RUN_SLOT=str(self.root / "slot2"))
        line = second.stdout.readline()
        self.assertIn("waiting for the run of this code", line)
        return first, second, line

    def test_a_second_run_of_the_same_code_waits_and_reuses_it(self):
        first, second, line = self.start_waiting()
        other = self.checkout("other")  # other code does not wait
        code, out = self.run_suite(repo=other, HW_TEST_RUN_SLOT=str(self.root / "slot3"))
        self.assertEqual(code, 0, out)
        self.assertNotIn("waiting", out)
        (self.flags / "hold").unlink()
        out = line + second.communicate(timeout=60)[0]
        self.assertEqual((first.wait(timeout=60), second.returncode), (0, 0), out)
        self.assertIn(RELIED, out)
        self.assertEqual(self.runs.read_text().split(), ["core", "other"])

    def test_a_checkout_edited_while_waiting_runs_and_records_nothing(self):
        clone = self.root / "clone"
        self.git("clone", "-q", str(self.repo), str(clone))
        first, second, line = self.start_waiting(clone)
        self.write("code.txt", "edited while waiting\n")
        (self.flags / "hold").unlink()
        out = line + second.communicate(timeout=60)[0]
        self.assertEqual((first.wait(timeout=60), second.returncode, self.count()), (0, 0, 2), out)
        self.assertNotIn(RELIED, out)
        self.assertIn(NOT_RECORDED, out)

    def test_a_change_to_code_or_to_a_test_runs_again(self):
        self.passes(runs=1)
        for name, runs in (("code.txt", 2), ("tests/test_count.py", 3)):
            with open(self.repo / name, "a") as changed:
                changed.write("# changed\n")
            self.commit()
            self.passes(runs=runs)
            self.assertIn(RELIED, self.passes(runs=runs))

    def test_uncommitted_and_untracked_changes_run_and_record_nothing(self):
        self.passes(runs=1, HW_SESSION="S1")
        recorded = self.records()
        self.write("code.txt", "not committed\n")
        self.assertIn(NOT_RECORDED, self.passes(runs=2, HW_SESSION="S2"))
        self.git("checkout", "-q", "code.txt")
        self.write("new.txt", "untracked\n")
        self.assertIn(NOT_RECORDED, self.passes(runs=3, HW_SESSION="S2"))
        self.assertEqual(self.records(), recorded)

    def test_code_that_changes_during_the_run_records_nothing(self):
        (self.flags / "touch").write_text("")
        self.assertIn(NOT_RECORDED, self.passes(runs=1))
        self.assertEqual(self.records(), {})
        (self.flags / "touch").unlink()
        self.git("checkout", "-q", "code.txt")
        self.passes(runs=2)
        self.assertEqual(len(self.records()), 1)

    def test_a_failed_run_records_nothing(self):
        (self.flags / "fail").write_text("")
        for runs in (1, 2):
            code, out = self.run_suite()
            self.assertEqual((code, self.count()), (1, runs), out)
        self.assertEqual(self.records(), {})
        (self.flags / "fail").unlink()
        self.passes(runs=3)
        self.assertEqual(len(self.records()), 1)

    def test_a_killed_run_records_nothing(self):
        (self.flags / "hold").write_text("")
        first = self.start_suite()
        self.wait_for_runs(1, first)
        os.killpg(first.pid, signal.SIGKILL)
        first.wait(timeout=30)
        self.assertEqual(self.records(), {})
        (self.flags / "hold").unlink()
        self.passes(runs=2)
        self.assertIn(RELIED, self.passes(runs=2))

    def test_another_tool_version_runs_again_and_names_the_tool(self):
        self.passes(runs=1)
        fake = self.root / "fakebin" / "node"
        fake.parent.mkdir()
        fake.write_text("#!/bin/sh\necho v0.0.0\n")
        fake.chmod(0o755)
        out = self.passes(runs=2, PATH=f"{fake.parent}{os.pathsep}{os.environ['PATH']}")
        self.assertIn("node", out)
        self.assertIn("v0.0.0", out)

    def test_a_record_of_a_commit_this_checkout_lacks_is_not_reused(self):
        """What was added to the plan files since that run cannot be scanned."""
        self.passes(runs=1)
        with contextlib.closing(sqlite3.connect(self.profile / "db" / "hw.db")) as conn, conn:
            conn.execute("UPDATE suite_passes SET record=json_set(record, '$.head', ?)", ("0" * 40,))
        self.passes(runs=2)

    def test_a_claude_update_reuses_the_pass(self):
        """Only whether `claude` is there counts, not its version."""
        fake = self.root / "fakebin" / "claude"
        fake.parent.mkdir()
        path = f"{fake.parent}{os.pathsep}{os.environ['PATH']}"
        for version, runs in (("1.0.0", 1), ("2.0.0", 1)):
            fake.write_text(f"#!/bin/sh\necho {version}\n")
            fake.chmod(0o755)
            self.passes(runs=runs, PATH=path)

    def test_rerun_runs_anyway_and_a_failed_rerun_drops_the_record(self):
        self.passes(runs=1)
        self.passes("--rerun", runs=2)
        (self.flags / "fail").write_text("")
        code, out = self.run_suite("--rerun")
        self.assertEqual((code, self.count()), (1, 3), out)
        self.assertEqual(self.records(), {})

    def test_without_a_profile_folder_nothing_is_recorded(self):
        self.profile.rmdir()
        self.assertIn(NOT_RECORDED, self.passes(runs=1))
        self.assertFalse(self.profile.exists())
        self.profile.mkdir()
        self.passes(runs=2)
        self.assertEqual(len(self.records()), 1)


if __name__ == "__main__":
    unittest.main()
