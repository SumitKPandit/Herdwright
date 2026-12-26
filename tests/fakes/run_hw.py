"""Run the real `bin/hw` in the fake world: `run_hw.py <command> [args..]`.

It loads `bin/hw` and `bin/lib` from a compiled cache in the test run's own folder (FAKE_PYCACHE_DIR, made by `_e2e`),
so each start does not compile them again: Python's import system checks each cache against its source, and nothing
is written in the repo. The programs `bin/hw` starts keep the no-bytecode environment.

Five things differ from the shipped program: the fake herdr's reads are answered in this process, by its own `main()`,
rather than by starting it (such a read ignores `timeout=`); `spawn` waits 2 s instead of 30 s for a pane whose shell
stays busy (PANE_SHELL_SECONDS), so a test of a shell that never becomes free waits little; it gives no pause to a new
pane's shell before an OpenCode start (hwopencode._SHELL_SECONDS), as a pane of the fake herdr has no shell to wait for;
a restart waits none to see that its agent stayed (RESTART_SETTLE_SECONDS); and the long-lived watcher `start` arms
looks every 0.1 s instead of 3 s (WATCH_SECONDS), so a test waiting for its looks waits little. The waits of the watcher
and its keeper (the turn-end hook's least time, an idle pane, a wake on its way, a restart) are short too. Every other
wait is the product's own.

`start` starts no board server: a real one would hold a port on this machine and outlive the world (tests/test_hw_board.py
starts and stops its own).

FAKE_LOOKS names a file that gets one byte for every look a watcher finishes (`World.watch_state_changes` counts them).

FAKE_HW_PROGRAM runs another checkout's `bin/hw` the same way (a test's throwaway copy of this one).

FAKE_KILL ends the program with SIGKILL at a call, to stand in for one killed there: `before:<name>` or `after:<name>` of a
function `bin/hw` calls by that name, `after:<name>:<word>` only of a call whose first argument starts with that word.

With FAKE_NO_WATCHER set, `start`, `spawn` and the hooks start no long-lived watcher: a test that is not about that
watcher looks through one of its own, and a profile has one watcher at a time. Starting it and stopping it again
would let it look first, and be stopped half-way through reporting what it saw.

A world's `closed-work-check-done` file means its fixture already ran the real scan before auto-close (T48).
`watch` skips the daily launch in that world, even if the date changes between looks.
"""

import contextlib
import importlib.machinery
import importlib.util
import io
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

FAKES = Path(__file__).resolve().parent
HERDR_READS = {("pane", "list"), ("pane", "get"), ("pane", "read"), ("pane", "process-info"), ("agent", "list"), ("agent", "get"), ("agent", "read")}
HERDR_READS.add(("status", "--json"))
HW = Path(os.environ.get("FAKE_HW_PROGRAM") or Path(__file__).resolve().parents[2] / "bin" / "hw")

if os.environ.get("FAKE_PYCACHE_DIR"):
    sys.pycache_prefix, sys.dont_write_bytecode = os.environ["FAKE_PYCACHE_DIR"], False
sys.path[0] = str(HW.parent)  # as when the program is run directly: not this folder, whose `store` and `agent` are fakes
sys.argv = [str(HW), *sys.argv[1:]]


def load(name, path):
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader(name, loader))
    loader.exec_module(module)
    return module


hw = load("hw", HW)
hw.PANE_SHELL_SECONDS = 2  # still above the 1 s a test's two busy answers take
if hasattr(hw, "hwagents"):  # a test's stand-in program has no adapters
    hw.hwagents.AGENTS["opencode"]._SHELL_SECONDS = 0
hw.RESTART_SETTLE_SECONDS = 0  # the fake agent that quits after its start is gone when its pane is first asked for
hw.WATCH_SECONDS = float(os.environ.get("FAKE_WATCH_SECONDS", 0.1))  # a test that needs the user's 3 s says so
hw.ARM_MIN_SECONDS = 0  # the turn-end hook need not outwait a Stop phase here
hw.PANE_IDLE_SECONDS = 0.5
hw.HOLD_LINGER_SECONDS = 3
hw.KEEPER_RESTART_SECONDS = 0.5
hw.PROGRAM = [sys.executable, __file__]  # what the keeper and the hooks start the watcher with: these waits
if os.environ.get("FAKE_PROGRAM_DIR"):
    hw.PROGRAM_DIR = Path(os.environ["FAKE_PROGRAM_DIR"])
if looks := os.environ.get("FAKE_LOOKS"):
    sleep = time.sleep

    def counted(seconds):
        if sys._getframe(1).f_code.co_name == "cmd_watch":  # the sleep that ends a look: a watcher stopped then is idle
            with open(looks, "a") as f:
                f.write(".")
        sleep(seconds)

    time.sleep = counted
hw.board_line = lambda: "board: (not started in the fake world)"  # a real one would hold a port and outlive the world
if os.environ.get("FAKE_NO_WATCHER"):
    hw.arm_watcher = lambda: None
    hw.hwlib.ensure_keeper = lambda *a, **k: False
if sys.argv[1:2] == ["watch"] and (world := os.environ.get("FAKE_HERDR_DIR")) and Path(world, "closed-work-check-done").exists():
    hw.start_closed_work_check = lambda: None


def answered(cmd):
    """(exit code, stdout, stderr) of the fake herdr's read `cmd`, run here, or None to start the program: a write, a call
    under a slow, holds-once or refuses control file, or another herdr on PATH."""
    world = os.environ.get("FAKE_HERDR_DIR")
    if not world or cmd[0] != "herdr" or tuple(cmd[1:3]) not in HERDR_READS or shutil.which("herdr") != str(FAKES / "bin" / "herdr"):
        return None
    if any(Path(world, f"herdr-{control}").exists() for control in ("slow", "holds-once", "refuses")):
        return None
    if "fake_herdr" not in sys.modules:
        path = list(sys.path)  # the fake puts its folder first on it, to import its `store`
        sys.modules["fake_herdr"] = load("fake_herdr", FAKES / "bin" / "herdr")
        sys.path[:] = path
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = sys.modules["fake_herdr"].main([str(a) for a in cmd[1:]])
    return code, out.getvalue(), err.getvalue()


if hasattr(hw, "hwrunner"):
    run, run_bounded = hw.hwrunner.run, hw.hwlib.run_bounded
    hw.hwrunner.run = lambda cmd: subprocess.CompletedProcess(cmd, *answer) if (answer := answered(cmd)) else run(cmd)

    def bounded(cmd, *args, **kwargs):
        answer = None if kwargs.get("env") is not None else answered(cmd)  # a call with its own environment starts the program
        return hw.hwlib.Result(*answer) if answer else run_bounded(cmd, *args, **kwargs)

    hw.hwlib.run_bounded = bounded
if point := os.environ.pop("FAKE_KILL", None):  # the commands this one runs live on
    when, name, *word = point.split(":")
    *modules, name = name.split(".")
    owner = hw
    for module in modules:
        owner = getattr(owner, module)
    real = getattr(owner, name)

    def killing(*args, **kwargs):
        here = not word or args[0][0] == word[0]
        if here and when == "before":
            os.kill(os.getpid(), signal.SIGKILL)
        result = real(*args, **kwargs)
        if here and when == "after":
            os.kill(os.getpid(), signal.SIGKILL)
        return result

    setattr(owner, name, killing)
hw.main(sys.argv[1:])
