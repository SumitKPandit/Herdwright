"""The fake herdr's world: workspaces, panes and the agents in them, kept in one JSON file.

The file is `$FAKE_HERDR_DIR/state.json` (a test names the folder itself). The fake `herdr` executable, the fake agent
CLIs and the tests all change it through `locked()`, a short read-modify-write under a file lock, so a watcher running
in the background and a test acting in the foreground never tear it; `read()` only looks.

  {"next": 1,                                  counter for workspace ids
   "workspaces": {id: {"pane": pane_id, "label": str}},
   "panes": {pane_id: {"workspace_id", "cwd", "env": {..}, "shell_pid": int|None, "foreground": [pid, ..],
                       "busy": int,                  `agent start` calls its shell still refuses (-1: all)
                       "terminal_id": str,           new after a restart (`restart`)
                       "resume": None | [argv..],    what herdr was told to type here after a restart
                       "typed": [str, ..],           prompts that reached a bare shell (see `restart`)
                       "agent": None | {see new_agent},
                       "server": {"port", "pid"}, "opencode": {session id: {..}}}},   an OpenCode pane only (bin/opencode)
   "calls": [[argv..], ..]}                    every herdr command received, oldest first
"""

import contextlib
import fcntl
import json
import os
import signal
import socketserver
import subprocess
import threading
import uuid
from pathlib import Path

VISIBLE_LINES = 40  # what `agent read --source visible` shows: the bottom of the screen
# what a hat session must not inherit from the coordinator's shell: herdr starts a pane with its own identity
COORDINATOR_ONLY = ("HERDR_PANE_ID", "CLAUDE_CODE_SESSION_ID", "CLAUDE_PID", "OPENCODE_SESSION_ID", "OPENCODE_PID", "HW_COORDINATOR")


def home(root=None):
    return Path(root or os.environ["FAKE_HERDR_DIR"])


def read(root=None):
    """The world as it is now. It takes no lock: `locked` replaces the file in one step."""
    path = home(root) / "state.json"
    return json.loads(path.read_text()) if path.exists() else {"next": 1, "workspaces": {}, "panes": {}, "calls": []}


@contextlib.contextmanager
def locked(root=None):
    """The world as a dict; changes made inside the block are saved when it ends."""
    root = home(root)
    root.mkdir(parents=True, exist_ok=True)
    with open(root / "state.lock", "w") as guard:
        fcntl.flock(guard, fcntl.LOCK_EX)
        state = read(root)
        yield state
        tmp = root / "state.tmp"
        tmp.write_text(json.dumps(state, indent=1))
        os.replace(tmp, root / "state.json")


def agent_event(pane_id, event, payload="", env=None, root=None):
    """Let the agent CLI in a pane react to `event` (see agent.py): its own executable runs in the pane's folder and
    environment. `env` is the environment of whoever makes it happen (default: this process's)."""
    pane = read(root)["panes"][pane_id]
    agent = pane["agent"]
    if agent.get("bare"):  # herdr still lists it, but there is only a shell: what is submitted is typed into that
        with locked(root) as state:
            state["panes"][pane_id].setdefault("typed", []).append(payload)
        return
    env = pane_env(pane_id, pane, env) | {"FAKE_AGENT_EVENT": event, "FAKE_AGENT_PAYLOAD": payload}
    subprocess.run([agent["kind"], *agent["argv"]], cwd=pane["cwd"], env=env, check=True)


def pane_env(pane_id, pane, env=None):
    """The environment of what runs in a pane: that of whoever starts it (default: this process's) without what
    identifies a coordinator, the pane's own variables, and the pane's id."""
    env = {k: v for k, v in (os.environ if env is None else env).items() if k not in COORDINATOR_ONLY}
    return env | pane["env"] | {"HERDR_PANE_ID": pane_id, "FAKE_AGENT_PANE": pane_id}


def new_pane(state, cwd, env=None, label="", shell_pid=None, busy=0):
    """Add a workspace with its root pane; returns (workspace_id, pane_id)."""
    ws = f"w{state['next']}"
    state["next"] += 1
    pane = f"{ws}:p1"
    state["workspaces"][ws] = {"pane": pane, "label": label}
    state["panes"][pane] = {
        "workspace_id": ws,
        "cwd": str(cwd),
        "env": dict(env or {}),
        "shell_pid": shell_pid,
        "foreground": [],
        "busy": busy,
        "agent": None,
        "resume": None,
        "terminal_id": terminal_id(),
    }
    return ws, pane


def terminal_id():
    return f"term_{uuid.uuid4().hex[:12]}"


def restart(keep=(), root=None):
    """herdr, the terminal or the Mac restarts: every pane but those in `keep` (the coordinator's) keeps its id and folder,
    gets a new terminal, loses its environment and processes, and herdr types what it was told to resume there
    (`resume_argv`), else the agent's own plain resume, with none of the flags it was started with."""
    with locked(root) as state:
        for pane_id, pane in state["panes"].items():
            if pane_id in keep:
                continue
            state.setdefault("disk", {}).update(pane.pop("opencode", {}))  # OpenCode keeps its sessions on disk
            if server := pane.pop("server", None):
                with contextlib.suppress(ProcessLookupError):
                    os.killpg(os.getpgid(server["pid"]), signal.SIGTERM)
            pane.update(terminal_id=terminal_id(), env={}, foreground=[])
            agent = pane["agent"]
            if not agent:
                continue
            agent.update(seq=0, status="idle", dialog=None, unsent=None, queued=[], paused=False)
            if pane["resume"] == ["true"]:
                agent.update(bare=True, status="unknown", argv=[])
            else:
                agent["argv"] = ["--session" if agent["kind"] == "opencode" else "--resume", agent["session"]]


def serve_socket(path, root):
    """herdr's socket, for the one method `bin/hw` calls on it: `pane.report_agent_session`, whose `resume_argv` is what a
    restart types into the pane. Returns the server (the caller shuts it down)."""

    class Request(socketserver.StreamRequestHandler):
        def handle(self):
            request = json.loads(self.rfile.readline())
            params = request["params"]
            with locked(root) as state:
                state["calls"].append(["socket", request["method"], params["pane_id"]])
                pane = state["panes"].get(params["pane_id"])
                if pane:
                    pane["resume"] = params.get("resume_argv")
                    pane["report"] = params
            answer = {"result": {"type": "ok"}} if pane else {"error": {"code": "pane_not_found"}}
            self.wfile.write((json.dumps({"id": request["id"]} | answer) + "\n").encode())

    server = socketserver.ThreadingUnixStreamServer(str(path), Request)
    threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True).start()
    (home(root) / "socket").write_text(str(path))
    return server


def new_agent(name, kind, argv):
    """An agent CLI as herdr sees it. `status` is herdr's agent_status (idle, working, blocked); `seq` goes up on every
    status change. `launch` is what the runtime's wrapper read from its flags, with how its screen looks (set when the
    CLI starts; see bin/claude). The rest is the fake agent's own memory: its `screen`, the `prompts` it received in order, the text
    `unsent` in its input box, the `dialog` it is blocked on, the `keys` it was sent, and where it is in its script."""
    return {
        "name": name,
        "kind": kind,
        "argv": list(argv),
        "status": "idle",
        "seq": 0,
        "session": str(uuid.uuid4()),
        "launch": {},
        "screen": [],
        "prompts": [],
        "queued": [],
        "unsent": None,
        "dialog": None,
        "keys": [],
        "turn": 0,
        "step": 0,
        "paused": False,
        "facts": {},
    }


def set_status(agent, status):
    if agent["status"] != status:
        agent["status"] = status
        agent["seq"] += 1


def idle_message():
    """The message OpenCode v2.2.7 lists when a turn of a session has ended."""
    return {"id": f"msg_{uuid.uuid4().hex[:12]}", "type": "idle", "outcome": "succeeded"}


def end_turn(pane):
    """The agent in `pane` ends its turn: it rests, and the OpenCode session its TUI is on lists the turn's end."""
    agent = pane["agent"]
    set_status(agent, agent["launch"].get("rest", "idle"))
    session = (pane.get("opencode") or {}).get(agent["launch"].get("session"))
    if session is not None:
        session["messages"].append(idle_message())


def find_agent(state, ref):
    """(pane_id, pane) of the agent named `ref` (or living in pane `ref`), or (None, None)."""
    for pane_id, pane in state["panes"].items():
        agent = pane["agent"]
        if agent and ref in (agent["name"], pane_id):
            return pane_id, pane
    return None, None


def agent_record(pane_id, pane):
    """The agent as `herdr agent list` / `agent get` print it."""
    agent = pane["agent"]
    return {
        "agent": agent["kind"],
        "name": agent["name"],
        "pane_id": pane_id,
        "workspace_id": pane["workspace_id"],
        "agent_status": agent["status"],
        "state_change_seq": agent["seq"],
        "cwd": pane["cwd"],
        "agent_session": {"agent": agent["kind"], "kind": "id", "source": f"herdr:{agent['kind']}", "value": agent["session"]},
    }


def pane_record(pane_id, pane):
    """The pane as `herdr pane get` / `pane list` print it."""
    out = {"pane_id": pane_id, "workspace_id": pane["workspace_id"], "cwd": pane["cwd"], "terminal_id": pane["terminal_id"]}
    if pane["agent"]:
        out |= {k: v for k, v in agent_record(pane_id, pane).items() if k in ("agent", "agent_status", "agent_session")}
    return out
