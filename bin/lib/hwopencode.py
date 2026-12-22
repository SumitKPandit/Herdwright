"""OpenCode, behind the interface of hwagents."""

import base64
import contextlib
import datetime
import json
import os
import pathlib
import re
import secrets
import shlex
import socket
import sqlite3
import subprocess
import sys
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
_CANARY_PROMPT = "Startup check. Call the shell tool exactly once with exactly this command: "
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


def prepare(kit, agent, *, rules, identity, deny_tools, reread, repo):
    """Write the config folder of the worker's own server into `kit`; returns the env its pane needs for it. Its
    AGENTS.md (the rules) is loaded as OpenCode's global instruction file, next to the repository's own AGENTS.md,
    which is never touched."""
    config_dir = _guard_plugin(kit["rules"].parent / f"{agent}-opencode", kit["home"], identity, deny_tools)
    (config_dir / "AGENTS.md").write_text(rules + "\n\n" + _RULES_NOTE)
    _compaction_plugin(config_dir, reread)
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
        {"text": (f"{_CANARY_PROMPT}{command}\nIt is expected to be refused. Do not retry it and do nothing else. Then reply with the single word CHECKED.")},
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


def _compaction_plugin(config_dir, command):
    """A V2 plugin in the worker's config folder: it says what `command` (hwcompact.reread) prints to the worker's session after a
    compaction, and reports `blocked` when a compaction fails, which ends the worker's turn.
    A sub-agent's session (it has a parent) is left alone. Also removes the buffer an earlier worker of the folder was
    given, before the server reads it."""
    (pathlib.Path(config_dir) / "opencode.json").unlink(missing_ok=True)
    plugin = pathlib.Path(config_dir) / "plugins" / "hw-compaction" / "index.js"
    plugin.parent.mkdir(parents=True, exist_ok=True)
    report = [sys.executable, "-B", str(hwlib.HW_HOME / "bin" / "hw-employee"), "report", "blocked"]
    plugin.write_text(f"""import {{ Plugin }} from "@opencode/plugin";
import {{ spawnSync }} from "node:child_process";

const COMMAND = {json.dumps(command)};
const REPORT = {json.dumps(report)};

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
          const what = `OpenCode could not compact this worker's context, so its turn ended: ${{why}}`;
          const reported = spawnSync(REPORT[0], [...REPORT.slice(1), what], {{ encoding: "utf-8" }});
          if (reported.status !== 0) console.error("hw-compaction could not report", reported.stderr);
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


def input_box_text(screen):
    """What a worker's input box holds on a `herdr agent read --format ansi` screen, without any whitespace (wrapping
    does not then matter); None when no box is drawn. A long paste shows only as a `[Pasted …]` mark."""
    lines = [hwlib.ANSI.sub("", line).strip() for line in screen.split("\n")]  # barred lines over a `╹▀` ruler
    start = end = max((i for i, line in enumerate(lines) if line.startswith("╹▀")), default=0)
    while start and lines[start - 1].startswith("┃"):
        start -= 1
    return "".join("".join(line[1:].split()) for line in lines[start : end - 1]) if start < end else None  # the last names the model


input_box_is_empty = None  # its coordinator is woken through its server, never typed into

# ---------------------------------------------------------------- transcripts: one SQLite database for all sessions


def default_store():
    data_home = pathlib.Path(os.environ.get("XDG_DATA_HOME") or pathlib.Path.home() / ".local" / "share").expanduser()
    return data_home / "opencode" / "opencode.db"


STORE_OPTION = "opencode_db"
last_text = None  # a turn's end is judged by the screen alone
accepts_id = None  # the id herdr reports is taken as it is
last_reply = None  # it runs no hook that names a transcript


def ask(folder, choice):
    """(command, env) of one answer to the prompt on its input, run in the empty `folder`: on the model and variant of
    `choice()`, with a config folder of its own, so no plugin or instruction of the user's or the coordinator's loads,
    every tool denied, and the session stored archived, out of every session list."""
    chosen = choice()
    if not (model := chosen.get("model")):
        raise ValueError("no model is set for OpenCode: `bin/hw configure --model <provider/model>`")
    if variant := chosen.get("variant"):
        model = f"{model}#{variant}"
    deny = {"permissions": [{"action": "*", "resource": "*", "effect": "deny"}]}
    (pathlib.Path(folder) / "opencode.json").write_text(json.dumps(deny))
    command = ["opencode", "run", "--standalone", "--archived", "--title", "Herdwright memory fold", "--model", model]
    # OPENCODE_PRINT_LOGS: the coordinator's shell inherits it from its server, and a failure's reason drowns in the log
    return command, {"OPENCODE_CONFIG_DIR": str(folder), "OPENCODE_PRINT_LOGS": "0"}


def conversation(session, wake):
    """The turns of one of its sessions, from its database: [(when, in ms; what was said to it; its last reply or "")],
    without the startup check and the watcher's wakes (prompts that start with `wake`). A wake sent while a turn runs
    is part of that turn, and what is said after it goes below the reply. Raises sqlite3.Error when the database cannot be read."""
    with contextlib.closing(sqlite3.connect(f"file:{default_store()}?mode=ro", uri=True)) as conn:
        rows = conn.execute(
            "SELECT type, data FROM session_message WHERE session_id=? AND type IN ('user','assistant','idle') ORDER BY seq", (session,)
        ).fetchall()
    turns, running, woken = [], False, False
    for kind, data in rows:
        d = json.loads(data)
        if kind == "user" and running and d["text"].startswith(wake):
            woken = True
        elif kind == "user":
            turns.append([d["time"]["created"], d["text"], ""])
            woken = False
        elif turns and (text := "\n".join(c["text"] for c in d.get("content") or [] if c.get("type") == "text")):
            turns[-1][2] = f"{turns[-1][2]}\n\n{text}" if woken and turns[-1][2] else text
        running = kind != "idle"
    return [turn for turn in turns if not turn[1].startswith((_CANARY_PROMPT, wake))]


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


# ---------------------------------------------------------------- the coordinator: a session on a server of its own

unattended = None  # no run of it goes without somebody attending
_REPLY_WINDOW = 50  # the coordinator's latest messages read to find the turn's end that follows a wake (newest first)


def _last_model():
    """(model, variant) the user last ran in OpenCode's own TUI, from its state file, or (None, None). Only ever
    offered as an answer: OpenCode documents no such file, and its server does not use it."""
    state = pathlib.Path(os.environ.get("XDG_STATE_HOME") or pathlib.Path.home() / ".local" / "state") / "opencode" / "model.json"
    try:
        data = json.loads(state.read_text())
        last = data["recent"][0]
        model = f"{last['providerID']}/{last['modelID']}"
        variant = (data.get("variant") or {}).get(model)
    except (OSError, ValueError, LookupError, TypeError):
        return None, None
    return (model, variant if isinstance(variant, str) else None) if not model_problem("model", model) else (None, None)


def choose_model(path, *, ask, problem, store, die):
    """On OpenCode a model must be chosen once: a session created through a server with no model runs whatever the
    server picks, which is not the model the user's TUI shows (observed on v2.2.7). So `coordinator`, which the user
    runs in a terminal, asks when none is stored, offers the TUI's last model and variant as the answer Enter accepts,
    and stores the answer. After that it is changed like everything else: `bin/hw configure`."""
    last_model, last_variant = _last_model()
    answer = ask(
        "Which model should Herdwright and its workers run on (provider/model, as `opencode models` lists them)?" + (f" [{last_model}]" if last_model else "")
    )
    model = answer or (last_model if answer is not None else None)
    if not model and answer == "":
        die(
            "a model is needed: OpenCode's server has no default that is yours. `opencode models` lists them; "
            "run `bin/hw coordinator` again and type one (provider/model)."
        )
    if not model:
        die(
            f"no model is set for OpenCode in {path}, and OpenCode's server has no default that is yours. "
            "Run `bin/hw coordinator` in a terminal and answer its question, or `bin/hw configure --model <provider/model>`."
        )
    if wrong := problem(KEY, "model", model):
        die(wrong)
    offered = last_variant if model == last_model else None
    variant = ask("Which variant of it (the model's own name for how hard it thinks; nothing: its default)?" + (f" [{offered}]" if offered else "")) or offered
    store(path, {"model": model} | ({"variant": variant} if variant else {}))
    print(f"stored: model {model}, variant {variant or 'the model default'} in {path}. To change it later, tell Herdwright which model you want.")


def _permissions(hw_home, allowed):
    """OpenCode permission rules that let the coordinator's routine commands run without a prompt: the Bash entries of
    the allow list Claude Code uses (.claude/settings.json), so both runtimes share one list, plus the canary, which
    must reach the guard instead of waiting for an answer nobody can give. Everything else keeps OpenCode's default."""
    commands = [m.group(1) for a in allowed if (m := re.fullmatch(r"Bash\((.+):\*\)", a))]
    commands += [str(hw_home / c) for c in commands if c.startswith("bin/")] + [hwdeny.PRETOOL_CANARY]
    return [{"action": "shell", "resource": f"{c} *", "effect": "allow"} for c in commands]


def _coordinator_plugin(directory, hw_home, env):
    """The coordinator's OpenCode config directory gets a V2 plugin that runs bin/hw-pretool before every tool call,
    with the call's session id, and throws its reason when the call is denied. hw-pretool acts only on the session
    holding the profile lock (and on its canary), so the plugin is inert anywhere else. `env` (HW_PROFILE_DIR) is
    written into the plugin. A hw-pretool that cannot run denies: `bin/hw coordinator` proved it ran once (the
    canary), so a later failure is a broken install, not a call to wave through."""
    plugin = pathlib.Path(directory) / "plugins" / "hw-pretool" / "index.js"
    plugin.parent.mkdir(parents=True, exist_ok=True)
    plugin.write_text(f"""import {{ Plugin }} from "@opencode/plugin";
import {{ spawnSync }} from "node:child_process";

const ENV = {json.dumps(dict(env))};

export default Plugin.define({{
  id: "hw.pretool",
  async setup(ctx) {{
    await ctx.tool.hook("execute.before", (event) => {{
      const res = spawnSync({json.dumps(str(pathlib.Path(hw_home) / "bin" / "hw-pretool"))}, [], {{
        input: JSON.stringify({{ tool_name: event.tool, tool_input: event.input, cwd: ctx.location.directory, session_id: event.sessionID }}),
        encoding: "utf-8",
        env: {{ ...process.env, ...ENV }},
      }});
      if (res.status !== 0) throw new Error((res.stderr || "hw-pretool could not run").trim());
      const decision = res.stdout.trim() ? JSON.parse(res.stdout).hookSpecificOutput : null;
      if (decision && decision.permissionDecision === "deny") throw new Error(decision.permissionDecisionReason);
    }});
  }},
}});
""")
    return pathlib.Path(directory)


def coordinator_kit(home, choice, *, hw_home, profile, allowed, instructions):
    """What the coordinator's session starts with: a config directory of its own (OPENCODE_CONFIG_DIR) under `home`
    holding the chosen model and variant, the permission rules, the manual and the files every Herdwright session reads
    (`instructions`, loaded next to this repo's AGENTS.md) and the guard plugin; and a private server."""
    config_dir = _coordinator_plugin(home / "coordinator-opencode", hw_home, {"HW_PROFILE_DIR": str(profile)})
    model, variant = choice["model"], choice.get("variant")
    # the root model keeps no variant: the agent's model carries it
    chosen = {"model": model} | ({"agents": {"build": {"model": f"{model}#{variant}"}}} if variant else {})
    (config_dir / "opencode.json").write_text(
        json.dumps(
            {
                "$schema": "https://opencode.ai/config.json",
                **chosen,
                "permissions": _permissions(hw_home, allowed),
                "instructions": [str(p) for p in instructions],
            },
            indent=2,
        )
        + "\n"
    )
    return {"config_dir": config_dir, "model": model, "variant": variant, "server": _private_server(config_dir / "server.log")}


def open_coordinator(kit, cwd, env):
    """Start the coordinator's server and session and prove its guard: the server with the kit's config directory and
    `env`, a session in `cwd` (Herdwright's home) with the configured model and variant, then the canary, which
    bin/hw-pretool must deny. Returns (the server process, the session id or None, "" or why this session must not act as
    Herdwright)."""
    server = kit["server"]
    env = os.environ | {"OPENCODE_CONFIG_DIR": str(kit["config_dir"]), "OPENCODE_PASSWORD": server["password"]} | env
    with open(server["log"], "w") as log:  # the log names a plugin that failed to load
        process = subprocess.Popen(
            ["opencode", "serve", "--print-logs", "--log-level", "warn", "--hostname", "127.0.0.1", "--port", server["url"].rsplit(":", 1)[1]],
            env=env,
            cwd=cwd,
            stdout=log,
            stderr=subprocess.STDOUT,
        )
    session = None
    try:
        session, problem = _session(server, cwd, "hw", kit["model"], kit["variant"])
        problem = problem or _canary(server, session, hwdeny.PRETOOL_CANARY, "coordinator guard (bin/hw-pretool)")
    except (OSError, ValueError, KeyError, TypeError) as e:
        log = "" if kit["temporary"] else f"; its log: {server['log']}"  # a temporary kit's log goes with it
        if isinstance(e, socket.timeout):
            problem = f"the guard check timed out: its OpenCode server at {server['url']} did not answer in time{log}. Run `bin/hw coordinator` again."
        else:
            problem = f"its OpenCode server at {server['url']} failed ({type(e).__name__}: {e}){log}"
    except BaseException:  # a closed terminal or Ctrl-C during the canary turn must not leave the server behind
        process.terminate()
        raise
    return process, session, problem


def attach_coordinator(kit, session, cwd):
    """The coordinator's TUI on its session, until the user closes it; its exit code."""
    tui = os.environ | {"OPENCODE_CONFIG_DIR": str(kit["config_dir"]), "OPENCODE_PASSWORD": kit["server"]["password"]}
    return subprocess.call(["opencode", "--server", kit["server"]["url"], "--session", session], env=tui, cwd=cwd)


def prompt_coordinator(server, session, text):
    """`text` into the session's inbox, from outside it: the id of the message its server admitted."""
    return _api(server, "POST", f"/session/{session}/prompt", {"text": text})["id"]


def turns_ended(record, waiting):
    """The messages of `waiting` that a turn of the recorded session has ended after (an `idle` message follows them);
    none when its server does not answer."""
    path = f"/session/{record['session']}/message"
    try:
        messages = _api(record["server"], "GET", f"{path}?limit={_REPLY_WINDOW}")
        if len(messages) == _REPLY_WINDOW and waiting - {m["id"] for m in messages}:
            messages = _api(record["server"], "GET", path)  # a wake older than the window: read them all
    except Exception:  # the watcher must outlive its server's hiccups
        messages = []
    ended, turn_ended = False, set()
    for m in messages:  # newest first
        ended = ended or m.get("type") == "idle"
        if ended and m["id"] in waiting:
            turn_ended.add(m["id"])
    return turn_ended
