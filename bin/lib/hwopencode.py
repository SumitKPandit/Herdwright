"""OpenCode, behind the interface of hwagents."""

import base64
import datetime
import json
import os
import pathlib
import re
import secrets
import shlex
import socket
import sqlite3
import time
import urllib.request

import hwcompact
import hwdeny
import hwlib
import hwrunner
import hwtranscript

KEY = "opencode"
TITLE = "OpenCode"
SESSION_PREFIX = "ses_"
SESSION_ENV = "OPENCODE_SESSION_ID"
PID_ENV = "OPENCODE_PID"

CHOICES = ("model", "variant")
UNSET = {"model": "NOT SET: `bin/hw coordinator` asks for it, or --model <provider/model>", "variant": "not set: the model's default variant applies"}
NOTHING_SET = "model NOT SET: `bin/hw coordinator` asks for it, or `bin/hw configure --model <provider/model>`"
# started with no model, its server would pick one of its own, so one must be chosen once
NO_MODEL = (
    "no model is set for OpenCode (config/opencode.json), and a session created without one runs whatever "
    "OpenCode's server picks, not the user's choice. Ask the user which model to use, then "
    "`bin/hw configure --model <provider/model>` (`bin/hw coordinator` asks for it when none is set)."
)
NO_EFFORT = "runtime=opencode takes no effort=: set \"variant\" in the profile's config/opencode.json"
COORDINATOR_SETTINGS = None  # Herdwright creates its coordinator's session itself, with the choice
coordinator_settings = None
_MODEL = re.compile(r"[^/\s]+/\S+")  # provider/model


def pick_model(config, chosen, own, kind):
    """(model, variant) for a new session, None for what is not set: the step's own choice (`own`), else the chosen
    one. It has no effort by kind of work."""
    choice = chosen | own
    return choice.get("model"), choice.get("variant")


def model_problem(key, value):
    if key == "model" and not _MODEL.fullmatch(value):
        return f"an OpenCode model is written provider/model, not '{value}'"
    return None


def coordinator_problem(values):
    return None


# ---------------------------------------------------------------- a worker: a private server, a session, then its TUI

# Observed on v2.2.7. Each worker has its own server (`opencode serve`), because only a server started with the
# worker's OPENCODE_CONFIG_DIR loads its deny plugin and rules, and a `--standalone` TUI opens no port spawn could
# reach. The server is a background job of the worker's pane: OpenCode runs the worker's shell commands in the server,
# and a hat session is known by the pane that hosts its processes (hwemployee.process_pane). The TUI takes no model
# flag, so spawn creates the session through the server's API with the chosen model and variant and attaches the TUI
# to it. The TUI showed no dialog at start.
START_TIMEOUT_MS = 180000
_SHELL_SECONDS = 1.5  # what spawn gives a new pane's shell before the `pane run` of the server, which is not retried
_SERVER_SECONDS = 60  # for the server to answer after `opencode serve`
_CANARY_SECONDS = 180  # for the one model turn that makes the canary call
# The repository section of the worker rules names Claude Code's files; this says what OpenCode reads instead.
_RULES_NOTE = """## You run on OpenCode

Where these rules name `CLAUDE.md`, `.claude/rules` or Claude Code settings: OpenCode reads the repository's `AGENTS.md`
files and its skills (`.opencode/skills`, `.claude/skills`) instead, and does not read `CLAUDE.md`.
"""
TOOLS_OFF = []  # none of its built-in tools is turned off
launch = None  # spawn types nothing: `start` runs the server and attaches the TUI
DIALOGS = []
LIMITS = []
SCREEN = {
    "chrome": r"[┃╹]|\S+ · .+ · \d+(\.\d+)?(ms|s|m|h)\b",  # the line naming agent, model and time, then the barred input box
    "input_box": "[┃╹]",
}


def prepare(kit, agent, *, rules, identity, deny_tools, reread, status, repo):
    """Write the config folder of the worker's own server into `kit`; returns the env its pane needs for it. Its
    AGENTS.md (the rules) is loaded as OpenCode's global instruction file, next to the repository's own AGENTS.md,
    which is never touched."""
    config_dir = _guard_plugin(kit["rules"].parent / f"{agent}-opencode", kit["home"], identity, deny_tools)
    (config_dir / "AGENTS.md").write_text(rules + "\n\n" + _RULES_NOTE)
    _compaction_plugin(config_dir, reread, status)
    kit["opencode_config"] = config_dir
    kit["opencode_server"] = _private_server(config_dir / "server.log")
    kit["server_log"] = kit["opencode_server"]["log"]
    return [f"OPENCODE_CONFIG_DIR={config_dir}", f"OPENCODE_PASSWORD={kit['opencode_server']['password']}"]


def runs_kit(argvs, folder, agent, session):
    """Whether one of the command lines `argvs` is this worker's TUI: attached to `session` on a server of its own."""
    return any("--server" in argv for argv in hwlib.processes_with(argvs, KEY, "--session", session))


def deliver(kit, session, text):
    """Hand `text` to the worker: admitted by its server, not typed into its screen, so the message id is the receipt.
    Returns (whether it was admitted, "" or why not)."""
    try:
        admitted = _api(kit["opencode_server"], "POST", f"/session/{session}/prompt", {"text": text})
        return bool(admitted["id"]), ""
    except (OSError, KeyError, TypeError) as e:
        return False, f"{type(e).__name__}: {e}"


def start(agent, pane_id, worktree, kit, model, variant, session=None, *, die):
    """Start an OpenCode worker: its own server as a background job of its pane (it ends with the pane), a session
    created with `model` and `variant` (or `session`, the one a restarted worker had), the canary, then the TUI attached to that session. Returns (the OpenCode
    session id or None, "" or why the worker must not get its brief). The TUI is not started for a worker whose guard
    is not proven."""
    time.sleep(_SHELL_SECONDS)
    server = kit["opencode_server"]
    port = server["url"].rsplit(":", 1)[1]
    serve = hwrunner.run_in_pane(
        pane_id, f"opencode serve --print-logs --log-level warn --hostname 127.0.0.1 --port {port} > {shlex.quote(str(server['log']))} 2>&1 &"
    )  # the log names a plugin that failed to load
    if serve.returncode:
        die(f"command failed: {' '.join(serve.args)}\n{serve.stdout}{serve.stderr}")
    try:
        session, problem = _session(server, worktree, agent, model, variant, session)
        if problem or (problem := _canary(server, session)):
            return session, problem
        _compaction_buffer(kit["opencode_config"], _api(server, "GET", "/model"), model)  # before its brief
    except (OSError, ValueError, KeyError, TypeError) as e:
        return session, f"its OpenCode server at {server['url']} failed ({type(e).__name__}: {e}); its log: {server['log']}"
    r = hwrunner.start_agent(KEY, agent, pane_id, START_TIMEOUT_MS, ["--server", server["url"], "--auto", "--session", session])
    if r.returncode:
        return session, f"agent start did not report ready (pane {pane_id}). Inspect with: herdr agent read {agent}\n{r.stderr}"
    return session, ""


def _private_server(log):
    """Address, password and log file of an OpenCode server that is about to be started, on a port that is free now."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return {"url": f"http://127.0.0.1:{s.getsockname()[1]}", "password": secrets.token_urlsafe(24), "log": log}


def _api(server, method, path, body=None, timeout=30):
    """One request to a worker's own OpenCode server (`server`: its url and password); returns the response's `data`.
    Raises OSError when the server does not answer or refuses."""
    token = base64.b64encode(f"opencode:{server['password']}".encode()).decode()
    req = urllib.request.Request(
        f"{server['url']}/api{path}",
        method=method,
        data=None if body is None else json.dumps(body).encode(),
        headers={"content-type": "application/json", "authorization": f"Basic {token}"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as r:
        text = r.read().decode()
    answer = json.loads(text) if text.strip() else None
    return answer["data"] if isinstance(answer, dict) and "data" in answer else answer


def _canary(server, session, program=hwdeny.CANARY_COMMAND, plugin="deny plugin"):
    """Prove a guard plugin is live in this server, in this session: ask for one shell call that the guard always
    denies (`program`: hw-deny's canary for a worker, hw-pretool's for the coordinator) and read back what happened
    to it. Returns "" when the call was stopped with the guard's reason, else why the guard is not proven. OpenCode has
    no API that runs a tool without the model (its `session.shell` is the user's shell and passes no tool hook), so
    the call takes one model turn; a model that makes no call proves nothing, and the session is refused."""
    command = f"{program} {secrets.token_hex(4)}"
    _api(
        server,
        "POST",
        f"/session/{session}/prompt",
        {
            "text": (
                f"Startup check. Call the shell tool exactly once with exactly this command: {command}\n"
                "It is expected to be refused. Do not retry it and do nothing else. Then reply with the single word CHECKED."
            )
        },
    )
    _api(server, "POST", f"/experimental/session/{session}/wait", timeout=_CANARY_SECONDS)  # the turn's end
    messages = _api(server, "GET", f"/session/{session}/message")
    calls = [
        part
        for m in messages
        for part in m.get("content") or []
        if part.get("type") == "tool" and ((part.get("state") or {}).get("input") or {}).get("command", "").strip() == command
    ]
    if not calls:
        errors = [json.dumps(m["error"])[:300] for m in messages if m.get("error")]  # e.g. the provider refused the turn (a usage limit)
        return f"the model made no canary call, so the {plugin} is not proven live" + (f"; the turn failed: {'; '.join(errors)}" if errors else "")
    state = calls[0]["state"]
    reason = str((state.get("error") or {}).get("message", ""))
    if state.get("status") == "error" and f"canary: `{command}`" in reason:
        return ""
    return f"the canary call `{command}` was not denied (status {state.get('status')}): the {plugin} is not live"


def _session(server, directory, title, model, variant, session=None):
    """Wait for an OpenCode server that was just started, then create a session in `directory` (with `session`, an
    earlier one, create none): with `model`
    ("provider/model") and `variant` when they are set, else with none, which leaves the choice to OpenCode. Returns
    (the session id or None, "" or why it is not the configured session). Raises OSError when the server does not
    answer in _SERVER_SECONDS."""
    deadline = time.monotonic() + _SERVER_SECONDS
    while True:
        try:
            _api(server, "GET", "/info", timeout=5)
            break
        except OSError:
            if time.monotonic() > deadline:
                raise
            time.sleep(1)
    if session:
        return session, ""
    body = {"location": {"directory": str(directory)}, "title": title}
    if model:
        provider, _, name = model.partition("/")
        body["model"] = {"providerID": provider, "id": name} | ({"variant": variant} if variant else {})
    created = _api(server, "POST", "/session", body)
    runs = created.get("model") or {}
    if model and {key: runs.get(key) for key in body["model"]} != body["model"]:  # without a variant OpenCode names its own
        return created["id"], f"the session runs {created.get('model')}, not the configured {body['model']}"
    return created["id"], ""


def _guard_plugin(directory, hw_home, env, deny_tools=()):
    """A per-session OpenCode config directory (the worker's server runs with OPENCODE_CONFIG_DIR pointing at it) whose
    V2 plugin runs bin/hw-deny before every tool call and throws its reason when the call is denied; a throw stops the
    call. `env` (HW_HAT, HW_SESSION, HW_WORKTREE, HW_PROFILE_DIR, HW_SCRATCH when the session has one) is written into
    the plugin, so the policy does not depend on how the server was started; `deny_tools` are tool names no worker may
    call (as Claude Code's `permissions.deny`).
    The same check runs when the server starts a shell for any other caller (its `session.shell` and `/api/shell`
    routes pass no tool hook but do pass the shell hook), and the server's password is taken out of every shell's
    environment. Not stopped, and said so in docs/reference.md: a worker that reads the password from the process list and
    uses the server's terminal route (`/api/pty` passes no hook), starts a server of its own, or runs a script.
    A shell tool call passes both hooks, so hw-deny runs twice for it: the second run is what checks the routes.
    A hw-deny that cannot run denies. OpenCode has no hook that can refuse a turn end, so there is no stop-guard here;
    a finish that was skipped still shows up as `done:` without a recorded finish. V1 is not supported: a V1 server
    ignores this file, and spawn's canary then refuses the worker."""
    plugin = pathlib.Path(directory) / "plugins" / "hw-deny" / "index.js"
    plugin.parent.mkdir(parents=True, exist_ok=True)
    plugin.write_text(f"""import {{ Plugin }} from "@opencode/plugin";
import {{ spawnSync }} from "node:child_process";

const ENV = {json.dumps(dict(env))};
const DENY_TOOLS = {json.dumps(list(deny_tools))};

export default Plugin.define({{
  id: "hw.deny",
  async setup(ctx) {{
    const check = (tool, input) => {{
      const res = spawnSync({json.dumps(hwdeny.hook_command(hw_home))}, [], {{
        input: JSON.stringify({{ tool_name: tool, tool_input: input, cwd: ctx.location.directory }}),
        encoding: "utf-8",
        env: {{ ...process.env, ...ENV }},
      }});
      if (res.status !== 0) throw new Error((res.stderr || res.stdout || "hw-deny could not run").trim());
    }};
    await ctx.tool.hook("execute.before", (event) => {{
      if (DENY_TOOLS.includes(event.tool)) throw new Error(`hw-deny: the tool ${{event.tool}} is denied to a worker`);
      check(event.tool, event.input);
    }});
    await ctx.shell.hook("create.before", (event) => {{
      delete event.env.OPENCODE_PASSWORD;
      check("shell", {{ command: event.command, workdir: event.cwd }});
    }});
  }},
}});
""")
    return pathlib.Path(directory)


def _compaction_plugin(config_dir, command, status):
    """A V2 plugin in the worker's config folder: it says what `command` (hwcompact.reread) prints to the worker's session after a
    compaction, and writes one `blocked:` line to the status file when a compaction fails, which ends the worker's turn.
    A sub-agent's session (it has a parent) is left alone. Also removes the buffer an earlier worker of the folder was
    given, before the server reads it."""
    (pathlib.Path(config_dir) / "opencode.json").unlink(missing_ok=True)
    pathlib.Path(status).parent.mkdir(parents=True, exist_ok=True)
    plugin = pathlib.Path(config_dir) / "plugins" / "hw-compaction" / "index.js"
    plugin.parent.mkdir(parents=True, exist_ok=True)
    plugin.write_text(f"""import {{ Plugin }} from "@opencode/plugin";
import {{ appendFileSync }} from "node:fs";
import {{ spawnSync }} from "node:child_process";

const COMMAND = {json.dumps(command)};
const STATUS = {json.dumps(str(status))};

export default Plugin.define({{
  id: "hw.compaction",
  async setup(ctx) {{
    let told = false;
    const listen = async () => {{
      for await (const event of ctx.event.subscribe({{ types: ["session.compaction.ended", "session.compaction.failed"] }})) {{
        const session = await ctx.session.get({{ sessionID: event.data.sessionID }});
        if (session.parentID) continue;
        if (event.type === "session.compaction.ended") {{
          const text = spawnSync("sh", ["-c", COMMAND], {{ encoding: "utf-8" }}).stdout;
          await ctx.session.synthetic({{ sessionID: event.data.sessionID, text }});
        }} else if (!told) {{
          told = true;
          const why = String(event.data.error?.message ?? "no reason given").replace(/\\s+/g, " ").slice(0, 300);
          appendFileSync(STATUS, `blocked: OpenCode could not compact this worker's context, so its turn ended: ${{why}}\\n`);
        }}
      }}
    }};
    void listen().catch((error) => console.error("hw-compaction stopped", error));
  }},
}});
""")


def _compaction_buffer(config_dir, models, model):
    """The worker's opencode.json, which makes OpenCode compact at the size: it keeps `buffer` tokens free below the
    smaller of the model's input and context limits. `models` is the server's GET /api/model; a model it does not list,
    or one no larger than the size, keeps OpenCode's own default."""
    provider, _, name = model.partition("/")
    limit = next((m.get("limit") or {} for m in models if (m.get("providerID"), m.get("id")) == (provider, name)), {})
    window = min((n for n in (limit.get("input"), limit.get("context")) if n), default=0)
    if (level := hwcompact.size()) and window > level:
        config = {"compaction": {"auto": True, "buffer": window - level}}
        (pathlib.Path(config_dir) / "opencode.json").write_text(json.dumps(config, indent=2) + "\n")


# ---------------------------------------------------------------- transcripts: one SQLite database for all sessions


def _store():
    data_home = pathlib.Path(os.environ.get("XDG_DATA_HOME") or pathlib.Path.home() / ".local" / "share").expanduser()
    return data_home / "opencode" / "opencode.db"


STORE = ("opencode_db", _store)
ASK = None  # memory folds run on the default agent
last_text = None  # a turn's end is judged by the screen alone
accepts_id = None  # the id herdr reports is taken as it is
last_reply = None  # it runs no hook that names a transcript


def _ms_iso(ms):
    return datetime.datetime.fromtimestamp(ms / 1000, tz=datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class Reader:
    """The sessions of one OpenCode database, opened read-only at its first use."""

    def __init__(self, path, indexed=None):
        self.path = pathlib.Path(path)
        self._conn = None

    def conn(self):
        if self._conn is None:
            if not self.path.is_file():
                raise hwtranscript.Unreadable(hwtranscript.MISSING)
            self._conn = sqlite3.connect(f"file:{self.path}?mode=ro", uri=True)
        return self._conn

    def close(self):
        if self._conn is not None:
            self._conn.close()
            self._conn = None

    def session(self, row, cached):
        sid = row["claude_session_id"]
        try:
            rows, updated = self.conn().execute("SELECT count(*), max(time_updated) FROM session_message WHERE session_id=?", (sid,)).fetchone()
        except sqlite3.Error:
            raise hwtranscript.Unreadable("OpenCode database unreadable") from None
        return [[KEY, rows, updated]], lambda: (self._read(sid), 0)

    def own_session(self, row, named, prints):
        return None  # its database is asked by id: no other session's can be read in its place

    def figures(self, row):
        return {"runtime": KEY, "calls": list(self._read(row["claude_session_id"])["messages"].values())}

    def _read(self, sid):
        counts = hwtranscript.empty_counts()
        try:
            rows = self.conn().execute("SELECT type, data, time_created FROM session_message WHERE session_id=? ORDER BY seq", (sid,)).fetchall()
        except sqlite3.Error:
            raise hwtranscript.Unreadable("OpenCode database unreadable") from None
        if not rows:
            raise hwtranscript.Unreadable(hwtranscript.MISSING)
        for n, (typ, data, created) in enumerate(rows):
            try:
                d = json.loads(data)
            except (TypeError, ValueError):
                continue
            if not isinstance(d, dict):
                continue
            if isinstance(created, int):
                counts["start"] = counts["start"] or _ms_iso(created)
                counts["end"] = _ms_iso(created)
            if typ == "shell":
                counts["calls"]["shell"] += 1
                hwtranscript.count_command(counts, d)
            elif typ == "skill":
                counts["calls"]["skill"] += 1
            elif typ == "assistant":
                self._assistant(counts, n, d, created)
        counts["context"] = hwtranscript.last_context(counts)
        return counts

    @staticmethod
    def _assistant(counts, n, d, created=None):
        tokens = d.get("tokens") if isinstance(d.get("tokens"), dict) else {}
        cache = tokens.get("cache") if isinstance(tokens.get("cache"), dict) else {}
        counts["messages"][f"row-{n}"] = {
            "input": hwtranscript.number(tokens.get("input")),
            "output": hwtranscript.number(tokens.get("output")),
            "cache_read": hwtranscript.number(cache.get("read")),
            "cache_write": hwtranscript.number(cache.get("write")),
            "day": hwtranscript.local_day(_ms_iso(created)) if isinstance(created, int) else None,
        }
        model = (d.get("model") or {}).get("id") if isinstance(d.get("model"), dict) else None
        if isinstance(model, str):
            counts["models"][model] += 1
        for item in d.get("content") or []:
            if isinstance(item, dict) and item.get("type") == "tool" and isinstance(item.get("name"), str):
                counts["calls"][item["name"]] += 1
                state = item.get("state")
                hwtranscript.count_command(counts, state.get("input") if isinstance(state, dict) else None)
