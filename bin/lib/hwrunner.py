"""The runner: the one module that runs herdr, the terminal multiplexer workers run in. Every caller in bin/ asks it,
by what it wants done, so another runner is one more module here and no caller changes (T381).

Each operation returns herdr's own result (a CompletedProcess, or hwlib.Result for the bounded reads); what an answer
means stays with the caller. `run` is unbounded, as bin/hw ran herdr before; reads that a watcher or `finish` must never
hang on go through hwlib.run_bounded with the limit they had.
"""
import json
import shutil
import subprocess
import time
from pathlib import Path

import hwlib

HERDR = ["herdr"]  # the command line herdr runs as; a test names a throwaway session with `--session`


class ServerDidNotStart(Exception):
    """herdr's server did not come up; the message is what herdr said, or how long it was given."""


def run(cmd):
    return subprocess.run(cmd, capture_output=True, text=True)


def herdr(*args):
    """Any herdr command: bin/lib/hw/lock.py: herdr_json creates workspaces and reads an agent with it, its callers reading the JSON."""
    return run(["herdr", *args])


def close_workspace(workspace):
    return herdr("workspace", "close", workspace)


def start_claude(agent, pane, launch):
    return herdr("agent", "start", agent, "--kind", "claude", "--pane", pane, "--timeout", "60000", "--", *launch)


def start_opencode(agent, pane, timeout_ms, attach):
    return herdr("agent", "start", agent, "--kind", "opencode", "--pane", pane, "--timeout", str(timeout_ms), "--", *attach)


def run_in_pane(pane, command):
    return herdr("pane", "run", pane, command)


def prompt(agent, text, *wait):
    return herdr("agent", "prompt", agent, text, *wait)


def send_keys(agent, *keys):
    return herdr("agent", "send-keys", agent, *keys)


def read_screen(agent, source="visible", lines=None):
    return herdr("agent", "read", agent, "--source", source, *(["--lines", str(lines)] if lines else []))


def list_agents():
    return herdr("agent", "list")


def get_pane(pane):
    return herdr("pane", "get", pane)


# bounded reads: the watcher, `finish` and hw-crew must never hang on herdr

def list_agents_bounded():
    return hwlib.run_bounded(["herdr", "agent", "list"], timeout=10)


def pane_bounded(*args):
    """`herdr pane <args>`: list, process-info, get."""
    return hwlib.run_bounded(["herdr", "pane", *args], timeout=10)


def read_recent(agent, lines):
    return hwlib.run_bounded(["herdr", "agent", "read", agent, "--source", "recent-unwrapped", "--lines", str(lines)], timeout=15)


# the runner's server: herdr's headless server, which every command above needs (T441)

def installed(herdr=HERDR):
    return shutil.which(herdr[0]) is not None


def server_running(herdr=HERDR):
    """Whether herdr's server runs: `herdr status --json`, `server.running` (`status server` exits 0 either way)."""
    try:
        return json.loads(hwlib.run_bounded([*herdr, "status", "--json"], timeout=10).stdout)["server"]["running"] is True
    except (ValueError, KeyError, TypeError):
        return False


def start_server(log, herdr=HERDR, timeout=15):
    """Start herdr's server unless one runs, whoever started it: "running" or "started". It runs in a session of its
    own, so it outlives the process group that started it (a terminal, the app); its output goes to `log`.
    Raises ServerDidNotStart with herdr's words when it ends, or when it does not answer within `timeout` s."""
    if server_running(herdr):
        return "running"
    log = Path(log)
    with log.open("a") as out:
        written = out.tell()
        server = subprocess.Popen([*herdr, "server"], stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT,
                                  start_new_session=True)
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if server_running(herdr):
            return "started"
        if server.poll() is not None:
            said = log.read_bytes()[written:].decode(errors="replace").strip()
            raise ServerDidNotStart(said or f"herdr server ended with exit {server.returncode}")
        time.sleep(0.2)
    server.kill()
    raise ServerDidNotStart(f"herdr server did not answer within {timeout:g} s (its log: {log})")
