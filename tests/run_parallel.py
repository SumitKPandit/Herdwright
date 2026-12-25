"""Run every test class in this folder, each in its own process, several at a time, slowest first.

Usage: cd tests && python3 -B run_parallel.py [--jobs N] [--rerun] [--limit SECONDS]

Each class runs as `python3 -B -m unittest -v <module.Class>` (a module that does not import runs as `<module>`, so
its import error is shown). The run fails when it finds no class, or any class fails or ends without a unittest
summary; each failing class's output is printed in full as soon as its result is available. Each class's seconds are kept
in .timings.json (not committed) to order the next run: classes with no record first, then the slowest.

A class still running after the limit fails by name: the processes its run started are stopped and its slot is freed.

In a Herdwright checkout's tests/, a pass counts once per state of the code (`hwlib.core_tree`: plan files and the
profile do not count). A run of a clean checkout in which every class passed is recorded in the profile's cache; while
that record stands, another run of the same code with the same tools (`hwgates.suite_tools`) runs nothing and names the
run it relies on. `--rerun` runs anyway. A second run of code that is being run waits for it.

Runs on one machine share its class slots: a class runs while it holds one of N slot files (N is --jobs), each an
flock on <slot>.0 to <slot>.<N-1>, where <slot> is $HW_TEST_RUN_SLOT or the temp folder's herdwright-test-run.slot. So
several runs together run no more classes at once than one run alone, and none waits for another to end. The waiter
next in line of the runs with this N holds <slot>.turn.<N>, so a run that just freed a slot goes behind it. The kernel frees a lock when its holder
dies, so a killed run never blocks another.
"""

import argparse
import concurrent.futures
import contextlib
import fcntl
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import uuid
from pathlib import Path

# this file's own library, not the tested checkout's: `bin/hw gate suite` runs this runner in another checkout's tests/
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "bin" / "lib"))
import hwgates  # noqa: E402
import hwlib  # noqa: E402

DEFAULT_JOBS = 5  # also the machine's class slots: 5 stayed green three times, 6 timed out load-sensitive tests (T449 plan, Q1380)
# Over five times the slowest class measured (166 s: PretoolTests at a mean load of 48, T526), so a busy machine does not
# reach it; and half of the time CI gives the whole suite.
CLASS_LIMIT_SECONDS = 900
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


def started_by(pid, mark):
    """`pid`, its descendants and every process that carries `mark` in its environment: what a class's run started."""
    # shortcut: macOS `ps -E`; a process that lost its parent and hides its environment from `ps` (a macOS system program) or was given a new one is not found
    ps = subprocess.run(["/bin/ps", "-E", "-ww", "-axo", "pid,ppid,command"], capture_output=True, text=True, errors="replace")
    rows = [row for row in (line.split(None, 2) for line in ps.stdout.splitlines()[1:]) if len(row) == 3]
    found = {pid} | {int(child) for child, _, command in rows if mark in command.split()}
    while more := {int(child) for child, parent, _ in rows if int(parent) in found} - found:
        found |= more
    return found


def stop(pid, mark):
    for _ in range(2):  # the second look finds what was started while the first was stopping
        for found in started_by(pid, mark):
            with contextlib.suppress(ProcessLookupError, PermissionError):
                os.kill(found, signal.SIGKILL)


def run_unit(unit, limit):
    started = time.monotonic()
    mark = f"TEST_CLASS_{uuid.uuid4().hex}"  # not an HW_ name: the tests drop those from what they start
    # files, not pipes: a process that outlives its class would hold a pipe open and the run would wait for it
    with tempfile.TemporaryFile("w+", errors="replace") as out, tempfile.TemporaryFile("w+", errors="replace") as err:
        child = subprocess.Popen([sys.executable, "-B", "-m", "unittest", "-v", unit], stdout=out, stderr=err, env={**os.environ, mark: "1"})
        try:
            child.wait(limit)
            why = ""
        except subprocess.TimeoutExpired:
            stop(child.pid, f"{mark}=1")
            child.wait()
            why = f"still running after {limit} s: stopped"
        out.seek(0)
        err.seek(0)
        output = out.read() + err.read()
    summary = SUMMARY.search(output)
    if not (why or summary):
        why = "no unittest summary: it crashed or did not import"
    return {
        "unit": unit,
        "passed": child.returncode == 0 and not why,
        "tests": int(summary.group(1)) if summary else 0,
        "seconds": round(time.monotonic() - started, 1),
        "why": why,
        "output": output,
    }


def read_timings():
    try:
        return json.loads(TIMINGS.read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


@contextlib.contextmanager
def hold(path, what):
    """Wait until no other run holds the file `path`, then hold it until the block ends."""
    # shortcut: flock gives no first-come order among 3+ waiters; add a ticket file if that ever matters
    with open(path, "a+") as held:
        try:
            fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            held.seek(0)
            print(f"waiting for {what} in {held.read().strip() or 'another folder'}", flush=True)
            fcntl.flock(held, fcntl.LOCK_EX)
        held.truncate(0)
        held.write(f"{Path.cwd()} (pid {os.getpid()}, started {time.strftime('%H:%M:%S')})\n")
        held.flush()
        yield


def free_slot(slots, jobs):
    """One of the `jobs` class slots, locked for the caller until it closes it; None when all are taken."""
    for n in range(jobs):
        slot = open(f"{slots}.{n}", "a")
        try:
            fcntl.flock(slot, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return slot
        except BlockingIOError:
            slot.close()
    return None


@contextlib.contextmanager
def class_slot(jobs, told):
    """Hold one of the machine's class slots, waiting for one; `told` is set once the run has said it waits."""
    slots = os.environ.get("HW_TEST_RUN_SLOT") or str(Path(tempfile.gettempdir()) / "herdwright-test-run.slot")
    with open(f"{slots}.turn.{jobs}", "a") as turn:  # per N: a small run that waits must not hold back a larger one
        fcntl.flock(turn, fcntl.LOCK_EX)
        while not (slot := free_slot(slots, jobs)):
            if not told.is_set():
                told.set()
                print(f"waiting for one of the {jobs} class slots: other test runs hold them", flush=True)
            time.sleep(0.05)
    with slot:
        try:
            yield slot
        finally:  # closing is not enough: a child being started by another thread holds a copy until it execs
            fcntl.flock(slot, fcntl.LOCK_UN)


def herdwright_checkout():
    """The Herdwright checkout whose tests/ this run is in, else None: only its passes are recorded."""
    folder = Path.cwd()
    return folder.parent if folder.name == "tests" and (folder.parent / "profile.template").is_dir() else None


def reused(root, tree, head, tools):
    """The exit code when the pass on record for `tree` stands in for this run, or None when the tests must run."""
    record = hwgates.suite_record(tree)
    if record is None:
        return None
    if changed := hwgates.tool_changes(record["tools"], tools):
        print(f"the pass on record was made with other tools ({changed}): running again", flush=True)
        return None
    if not hwlib.git(root, "cat-file", "-e", f"{record['head']}^{{commit}}").ok:
        return None  # what was added since that run cannot be scanned here
    if problem := hwgates.plan_file_problem(root, record["head"], head):
        print(f"FAILED: {problem}")
        return 1
    print(f"{hwgates.relied_on(record)}; nothing was run (--rerun runs it again)")
    return 0


def not_about_the_commit(root, tree):
    """Why a run of the checkout `root`, whose code is `tree`, would say nothing about its commit or cannot be recorded,
    else None."""
    if tree is None:
        return "not a git checkout"
    if not hwlib.PROFILE_DIR.is_dir():
        return f"there is no profile folder ({hwlib.PROFILE_DIR})"
    if hwlib.changes(root, [hwlib.PROFILE_ENTRY]):
        return "the checkout has uncommitted changes"
    return None


def run_recorded(root, jobs, rerun, limit):
    """The exit code for a Herdwright checkout: of the pass on record for its code, else of a run of its tests. A run
    about the checkout's commit records a pass, or drops the record on a failure."""
    # before discovery: a test module's import of _load drops HW_SESSION from this process
    session, tools = os.environ.get("HW_SESSION"), hwgates.suite_tools()
    while True:
        tree = hwlib.core_tree(root)
        reason = not_about_the_commit(root, tree)
        lock = contextlib.nullcontext()
        if not (rerun or reason):
            hwgates.suite_lock(tree).parent.mkdir(parents=True, exist_ok=True)
            lock = hold(hwgates.suite_lock(tree), "the run of this code")
        with lock:
            head = hwlib.git(root, "rev-parse", "HEAD").stdout.strip()
            if not (rerun or reason):
                if hwlib.core_tree(root) != tree or not_about_the_commit(root, tree):
                    continue  # the checkout changed while this run waited
                if (code := reused(root, tree, head, tools)) is not None:
                    return code
            code, tests = run_all(jobs, limit)
            if code:
                if not reason:
                    hwgates.drop_suite(tree)
                return code
            if not reason and (hwlib.core_tree(root) != tree or not_about_the_commit(root, tree)):
                reason = "the code changed during the run"
            if reason:
                print(f"not recorded: {reason}")
            else:
                hwgates.record_suite(tree, head, tests, session=session, tools=tools)
                print(f"recorded: the full suite passed on {tree[:10]}")
            return code


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--jobs", type=int, default=DEFAULT_JOBS, help=f"classes run at once (default {DEFAULT_JOBS})")
    parser.add_argument("--rerun", action="store_true", help="run even when a pass of this code is on record")
    parser.add_argument("--limit", type=int, default=CLASS_LIMIT_SECONDS, help=f"seconds a class may run (default {CLASS_LIMIT_SECONDS})")
    args = parser.parse_args(argv)
    if args.jobs < 1 or args.limit < 1:
        parser.error("--jobs and --limit must be at least 1")
    if root := herdwright_checkout():
        return run_recorded(root, args.jobs, args.rerun, args.limit)
    return run_all(args.jobs, args.limit)[0]


def print_class_result(result):
    summary = f"{result['unit']} ({result['tests']} tests, {result['seconds']} s)"
    if result["passed"]:
        print(f"ok {summary}", flush=True)
        return
    divider = "=" * 70
    reason = f"\n{result['why']}" if result["why"] else ""
    print(f"\n{divider}\nFAILED {summary}{reason}\n{divider}\n{result['output']}", flush=True)


def run_all(jobs, limit):
    started = time.monotonic()
    units = slowest_first(runnable_units(Path.cwd()), read_timings())
    if not units:
        print(f"FAILED: no test classes found in {Path.cwd()} (run it from tests/)")
        return 1, 0
    results, told = [], threading.Event()

    def in_a_slot(unit):
        with class_slot(jobs, told):
            return run_unit(unit, limit)

    with concurrent.futures.ThreadPoolExecutor(max_workers=jobs) as pool:
        pending = [pool.submit(in_a_slot, unit) for unit in units]
        for future in concurrent.futures.as_completed(pending):
            result = future.result()
            results.append(result)
            print_class_result(result)
    TIMINGS.write_text(json.dumps({r["unit"]: r["seconds"] for r in results}, indent=1, sort_keys=True) + "\n")
    failed = [r["unit"] for r in results if not r["passed"]]
    tests = sum(r["tests"] for r in results)
    print(f"\nran {tests} tests in {len(results)} classes, {jobs} at a time, in {round(time.monotonic() - started)} s")
    print("FAILED: " + ", ".join(failed) if failed else "OK")
    return 1 if failed else 0, tests


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
