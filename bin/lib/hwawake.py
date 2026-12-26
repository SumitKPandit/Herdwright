"""Holds the computer awake: the one module that runs the program that does it, as hwrunner is for herdr. A caller says
whether it wants the computer held (`keep`); what is run for that, and its end, stay here.

The hold is a child that ends by itself when the watcher's process is gone (`caffeinate -w`), even when that process is
killed, so no hold outlives the watcher.
"""

import atexit
import os
import shutil
import signal
import subprocess
import sys


def hold_command(platform, pid, find):
    """The command that holds the computer awake against idle sleep until process `pid` ends, or None where there is none:
    macOS with `caffeinate` (the only system this is made for; `find` looks a program up like shutil.which)."""
    if platform == "darwin" and find("caffeinate"):
        return ["caffeinate", "-i", "-w", str(pid)]
    return None


class Awake:
    """At most one hold, for this process. It is released at the process's end and when it is stopped by SIGTERM or SIGHUP."""

    def __init__(self):
        self.hold = None
        self.armed = False

    def keep(self, wanted):
        """Hold the computer awake when `wanted`, and release it when not. Starts one hold at most; call it once per look.
        Returns why it is not held when it cannot be (no program, or the one started has stopped), else None."""
        if not wanted:
            self.release()
            return None
        stopped = None
        if self.hold and self.hold.poll() is not None:
            stopped = f"`{self.hold.args[0]}` stopped (exit {self.hold.returncode})"
            self.hold = None
        if self.hold:
            return None
        command = hold_command(sys.platform, os.getpid(), shutil.which)
        if not command:
            return f"no program to hold it awake on this system ({sys.platform})"
        self.hold = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.arm()
        return stopped

    def arm(self):
        """Make the end of this process release the hold."""
        if self.armed:
            return
        self.armed = True
        atexit.register(self.release)
        for sig in (signal.SIGHUP, signal.SIGTERM):
            signal.signal(sig, lambda number, frame: sys.exit(128 + number))  # a plain exit runs `release`

    def release(self):
        """End the hold, if any, and wait until it is gone."""
        hold, self.hold = self.hold, None
        if hold and hold.poll() is None:
            hold.terminate()
            try:
                hold.wait(timeout=2)
            except subprocess.TimeoutExpired:
                hold.kill()
                hold.wait()
