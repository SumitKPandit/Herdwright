"""Run every test class in this folder, each in its own process, several at a time, slowest first.

Usage: cd tests && python3 -B run_parallel.py [--jobs N]

Each class runs as `python3 -B -m unittest -v <module.Class>` (a module that does not import runs as `<module>`, so
its import error is shown). The run fails when it finds no class, or any class fails or ends without a unittest
summary; each failing class's output is printed in full. Each class's seconds are kept in .timings.json (not
committed) to order the next run: classes with no record first, then the slowest.

One run at a time on the machine: a run holds an flock on a slot file (the temp folder's herdwright-test-run.slot,
or $HW_TEST_RUN_SLOT) and a second run waits for it, saying which run it waits for. The kernel frees the lock when
its holder dies, so a killed run never blocks the next.
"""
import argparse
import concurrent.futures
import contextlib
import fcntl
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

DEFAULT_JOBS = 5  # one run at a time holds the machine (T395 slot): 5 stayed green three times, 6 timed out load-sensitive tests (T449 plan, Q1380)
TIMINGS = Path(".timings.json")
SUMMARY = re.compile(r"^Ran (\d+) tests? in ", re.M)


def test_cases(suite):
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            yield from test_cases(item)
        else:
            yield item


def runnable_units(folder):
    """`module.Class` for each test class; `module` alone for a module that failed to import."""
    units = set()
    for case in test_cases(unittest.defaultTestLoader.discover(str(folder))):
        if isinstance(case, unittest.loader._FailedTest):
            units.add(case._testMethodName)
        else:
            units.add(f"{type(case).__module__}.{type(case).__qualname__}")
    return sorted(units)


def slowest_first(units, timings):
    """Units with no recorded seconds first (they may be slow), then the recorded ones, slowest first."""
    return sorted(units, key=lambda unit: (unit in timings, -timings.get(unit, 0)))


def run_unit(unit):
    started = time.monotonic()
    r = subprocess.run([sys.executable, "-B", "-m", "unittest", "-v", unit], capture_output=True, text=True)
    output = r.stdout + r.stderr
    summary = SUMMARY.search(output)
    return {"unit": unit, "passed": r.returncode == 0 and summary is not None, "tests": int(summary.group(1)) if summary else 0,
            "seconds": round(time.monotonic() - started, 1), "output": output}


def read_timings():
    try:
        return json.loads(TIMINGS.read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


@contextlib.contextmanager
def hold_the_test_slot():
    """Wait until no other run holds the slot, then hold it until the run ends."""
    # shortcut: flock gives no first-come order among 3+ waiters; add a ticket file if that ever matters
    path = Path(os.environ.get("HW_TEST_RUN_SLOT") or Path(tempfile.gettempdir()) / "herdwright-test-run.slot")
    with open(path, "a+") as slot:
        try:
            fcntl.flock(slot, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            slot.seek(0)
            print(f"waiting for the test run in {slot.read().strip() or 'another folder'}", flush=True)
            fcntl.flock(slot, fcntl.LOCK_EX)
        slot.truncate(0)
        slot.write(f"{Path.cwd()} (pid {os.getpid()}, started {time.strftime('%H:%M:%S')})\n")
        slot.flush()
        yield


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--jobs", type=int, default=DEFAULT_JOBS, help=f"classes run at once (default {DEFAULT_JOBS})")
    jobs = parser.parse_args(argv).jobs
    if jobs < 1:
        parser.error("--jobs must be at least 1")
    with hold_the_test_slot():
        return run_all(jobs)


def run_all(jobs):
    started = time.monotonic()
    units = slowest_first(runnable_units(Path.cwd()), read_timings())
    if not units:
        print(f"FAILED: no test classes found in {Path.cwd()} (run it from tests/)")
        return 1
    results = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=jobs) as pool:
        for result in pool.map(run_unit, units):
            results.append(result)
            print(f"{'ok' if result['passed'] else 'FAILED'} {result['unit']} ({result['tests']} tests, "
                  f"{result['seconds']} s)", flush=True)
    TIMINGS.write_text(json.dumps({r["unit"]: r["seconds"] for r in results}, indent=1, sort_keys=True) + "\n")
    failed = [r for r in results if not r["passed"]]
    for r in failed:
        print(f"\n{'=' * 70}\nFAILED {r['unit']}" + ("" if r["tests"] else " (no unittest summary: it crashed or did not "
                                                         "import)") + f"\n{'=' * 70}\n{r['output']}")
    print(f"\nran {sum(r['tests'] for r in results)} tests in {len(results)} classes, {jobs} at a time, in "
          f"{round(time.monotonic() - started)} s")
    print("FAILED: " + ", ".join(r["unit"] for r in failed) if failed else "OK")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
