"""The runner: the one module that runs herdr, the terminal multiplexer workers run in. Every caller in bin/ asks it,
by what it wants done, so another runner is one more module here and no caller changes (T381).

Each operation returns herdr's own result (a CompletedProcess, or hwlib.Result for the bounded reads); what an answer
means stays with the caller. `run` is unbounded, as bin/hw ran herdr before; reads that a watcher or `finish` must never
hang on go through hwlib.run_bounded with the limit they had.
"""

import json
import os
import socket
import subprocess
import time

import hwlib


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


def report_resume(pane, agent, session, argv):
    """Tell herdr what to type into `pane` after it restarts (socket method pane.report_agent_session, which the CLI has
    no command for). Returns "" or why herdr did not take it."""
    params = {"pane_id": pane, "source": "herdwright", "agent": agent, "resume_argv": argv} | ({"agent_session_id": session} if session else {})
    try:
        path = json.loads(herdr("status", "--json").stdout)["server"]["socket"]
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
            client.settimeout(5)
            client.connect(path)
            client.sendall((json.dumps({"id": "herdwright", "method": "pane.report_agent_session", "params": params}) + "\n").encode())
            answer = json.loads(client.makefile().readline())
        return str(answer.get("error") or "")
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
        return f"{type(e).__name__}: {e}"


def prompt(agent, text, *wait):
    return herdr("agent", "prompt", agent, text, *wait)


def send_keys(agent, *keys):
    return herdr("agent", "send-keys", agent, *keys)


def read_screen(agent, source="visible", lines=None, ansi=False):
    extra = [*(["--lines", str(lines)] if lines else []), *(["--format", "ansi"] if ansi else [])]
    return herdr("agent", "read", agent, "--source", source, *extra)


def notify(title, body):
    """A notification to the user, with herdr's sound for one that wants them. Returns whether herdr showed it: with no
    client attached it does not (the watcher's alerts then ask again). Never raises or hangs: a command goes on without herdr."""
    said = hwlib.run_bounded(["herdr", "notification", "show", title, "--body", body, "--sound", "request"], timeout=10).stdout
    try:
        return json.loads(said)["result"]["shown"] is True
    except (ValueError, KeyError, TypeError):
        return False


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


# the runner's server, which every command above needs: `bin/hw open` starts it for a newcomer


class ServerDidNotStart(Exception):
    """herdr's server did not come up; the message is what herdr said, or how long it was given."""


def server_running():
    """`herdr status --json`, `server.running` (`status server` exits 0 either way)."""
    try:
        return json.loads(hwlib.run_bounded(["herdr", "status", "--json"], timeout=10).stdout)["server"]["running"] is True
    except (ValueError, KeyError, TypeError):
        return False


def start_server(log, timeout=15):
    """Start herdr's server unless one runs, whoever started it. It runs in a session of its own, so it outlives the
    terminal that started it; its output goes to `log`. Raises ServerDidNotStart."""
    if server_running():
        return
    with open(log, "a") as out:
        written = out.tell()
        server = subprocess.Popen(["herdr", "server"], stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT, start_new_session=True)
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        ended = server.poll()  # before the look: a server that answers and then ends its starter is running
        if server_running():
            return
        if ended is not None:
            with open(log, errors="replace") as said:
                said.seek(written)
                raise ServerDidNotStart(said.read().strip() or f"herdr server ended with exit {ended}")
        time.sleep(0.2)
    server.kill()
    raise ServerDidNotStart(f"herdr server did not answer within {timeout:g} s (its log: {log})")


def attach():
    """Replace this process with herdr's own window (`herdr`: launch or attach to the persistent session)."""
    os.execvp("herdr", ["herdr"])
