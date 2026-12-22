"""Claude Code, behind the interface of hwagents."""

import collections
import contextlib
import datetime
import glob
import json
import os
import pathlib
import re

import hwcompact
import hwdeny
import hwlib
import hwtranscript

KEY = "claude"
TITLE = "Claude Code"
SESSION_PREFIX = None  # its session ids carry none
SESSION_ENV = "CLAUDE_CODE_SESSION_ID"
PID_ENV = "CLAUDE_PID"

_EFFORTS = ["low", "medium", "high", "xhigh", "max"]
CHOICES = ("model", "effort")
UNSET = {"model": "not set: Claude Code's own default applies", "effort": "not set: Claude Code's own default applies"}
NOTHING_SET = "model and effort are Claude Code's own defaults"
NO_MODEL = None  # started with no model, it runs the user's own default
NO_EFFORT = None
# Its coordinator is the `claude` the user starts in Herdwright's home: its own choice reaches it through the project's
# local settings, which Claude Code reads at start. `max` is an effort of one session there, never a setting.
COORDINATOR_SETTINGS = hwlib.HW_HOME / ".claude" / "settings.local.json"
_COORDINATOR_KEYS = {"model": "model", "effort": "effortLevel"}
_SESSION_ONLY_EFFORT = "max"


def pick_model(config, chosen, own, kind):
    """(model, effort) for a new session, None for what is not set. What the user set for its step (`own`) wins. Else
    the chosen model, and the effort for this kind of work (config's effort_by_kind), never above the chosen effort,
    which is the ceiling when it is set."""
    cap = chosen.get("effort")
    effort = (config.get("effort_by_kind") or {}).get(kind or "") or cap
    if effort in _EFFORTS and cap and _EFFORTS.index(effort) > _EFFORTS.index(cap):
        effort = cap
    return own.get("model") or chosen.get("model"), own.get("effort") or effort


def model_problem(key, value):
    if key == "effort" and value not in _EFFORTS:
        return f"'{value}' is not an effort of Claude Code: {', '.join(_EFFORTS)}"
    return None


def coordinator_problem(values):
    if values.get("effort") == _SESSION_ONLY_EFFORT:
        return (
            f"Claude Code keeps the effort '{_SESSION_ONLY_EFFORT}' for one session only, never as a setting: "
            f"start the coordinator with `claude --effort {_SESSION_ONLY_EFFORT}`, or set a lower one here"
        )
    return None


def coordinator_settings(values):
    """The coordinator's choice as COORDINATOR_SETTINGS holds it."""
    return {_COORDINATOR_KEYS[key]: value for key, value in values.items()}


def unattended():
    """Whether Claude Code runs this session with nobody attending (`claude -p`, the SDK): it names its entry point
    `sdk-…` then and `cli` in a terminal (seen on 2.1.328; not in its documentation, so without the variable a
    session counts as attended, as it did before)."""
    return os.environ.get("CLAUDE_CODE_ENTRYPOINT", "").startswith("sdk")


# Its coordinator is woken by its own hooks: it has no server to open, prompt or read
choose_model = coordinator_kit = open_coordinator = attach_coordinator = prompt_coordinator = turns_ended = None


# ---------------------------------------------------------------- a worker: a CLI herdr types into its pane

# The built-in tools no worker starts with (T446): every call re-reads their schemas. The question dialog,
# which the worker rules forbid; four tools no worker has a use for; and `Skill`, which takes the skill list with it
# (a hat's skills load with `hw-employee skill show`). `Skill` is only ever off together with `Workflow`: without
# `Skill`, Claude Code puts the workflow reference into `Workflow`'s own schema, and the start grows.
TOOLS_OFF = ["AskUserQuestion", "Workflow", "ScheduleWakeup", "ReportFindings", "ListAgents", "ShareOnboardingGuide", "Skill"]
_IN_CHROME = "Claude in Chrome"  # the one name in `worker.connectors` that is a launch flag, not a connector
_RESERVE = 33_000  # it compacts this far under the window it is given (hwcompact.FLOOR)
START_TIMEOUT_MS = 60000
start = None  # no server of its own: spawn types `launch` into the pane and the brief into the CLI
deliver = None
# Dialogs Claude Code can show before its first prompt, in the order it shows them.
# Claude Code documents no flag or setting that answers either one in advance (code.claude.com/docs/en/memory and
# /cli-reference, read 2026-11-11; dialogs observed on v2.1.322), so spawn answers them with key presses.
# - Folder trust: Herdwright created the worktree from a configured repo, so it accepts ("No, exit" is preselected).
# - External imports: a CLAUDE.md, here or in a parent folder, imports a file from outside the worktree. Herdwright declines
#   ("No, disable external imports" is preselected): the worktree's own instructions and their imports still load, only
#   files outside it are refused, so a folder the user never delegated cannot instruct the worker.
_StartDialog = collections.namedtuple("StartDialog", "name text keys note")  # text: what the screen shows; keys: the answer
DIALOGS = [
    _StartDialog("folder trust", "Yes, I trust this folder", ["down", "enter"], "accepted"),
    _StartDialog(
        "external CLAUDE.md imports", "No, disable external imports", ["enter"], "declined: instructions imported from outside the worktree are not loaded"
    ),
    # the one folder a worker is started with besides its worktree (launch: --add-dir): a profile outside
    # Herdwright's home ($HW_PROFILE_DIR) is not covered by the trust of that home
    _StartDialog("profile folder", "Yes, add it", ["down", "enter"], "accepted: the worker reads its brief and rules there"),
    # asked by `--resume` of a large or old session, when a restarted worker is started again; the second option
    _StartDialog("resume question", "Resume full session as-is", ["down", "enter"], "the whole conversation is kept"),
    # folder trust as Claude Code words it for a repository new to it
    _StartDialog("folder trust", "Yes, I trust this repository", ["down", "enter"], "accepted"),
]
# e.g. "You've hit your session limit · resets 3pm", "Usage limit reached · continuing automatically at …"
LIMITS = [r"hit your \w+ limit", r"usage limit reached", r"limit reached\b.*\breset"]
# what its screen shows around a message: patterns for the start of a line
SCREEN = {
    "chrome": r"[─━╭╰❯⏵✻✢✽]|.*\besc to\b",  # its rulers, prompt and footer
    "input_box": "❯",
    "message_start": "[⏺●]",  # each message and tool call starts with a bullet
    "input_footer": "shift+tab to cycle",  # under the input box, which is not drawn while a dialog is up
    "login_expired": r"^\W*(?:API Error: )?Login reached its time limit · Please run /login",
}

_STYLE = re.compile(r"\x1b\[([0-9;]*)m")


def _without_dim(line):
    """The text of a terminal line that is not drawn dim."""
    kept, dim, at = [], False, 0
    for style in _STYLE.finditer(line):
        if not dim:
            kept.append(line[at : style.start()])
        at = style.end()
        codes = [int(c) for c in style[1].split(";") if c] or [0]
        while codes:
            code = codes.pop(0)
            if code in (38, 48):  # a colour, and the numbers that are part of it
                del codes[: 4 if codes[:1] == [2] else 2]
            elif code in (0, 2, 22):
                dim = code == 2
    if not dim:
        kept.append(line[at:])
    return hwlib.ANSI.sub("", "".join(kept))


def _box(screen):
    """The lines of its input box (between its two rules), dim suggestion text taken out; [] with no box."""
    lines = screen.split("\n")
    rules = [i for i, line in enumerate(lines) if hwlib.ANSI.sub("", line).startswith("───")]
    return [_without_dim(line).strip() for line in lines[rules[-2] + 1 : rules[-1]]] if len(rules) >= 2 else []


def input_box_text(screen):
    """What a worker's input box holds on a `herdr agent read --format ansi` screen, without any whitespace (wrapping
    does not then matter); None when no box is drawn. A long paste shows only as a `[Pasted …]` mark."""
    box = _box(screen)
    return "".join("".join(box).split())[1:] if box and box[0].startswith("❯") else None


def input_box_is_empty(screen):
    """Whether the input box, on a `herdr agent read --format ansi` screen, holds nothing the user typed: its prompt
    mark alone between the box's two rules, with at most dim suggestion text. Anything else is not empty: typed text,
    more lines, `!` mode, a menu or dialog in the box's place."""
    return _box(screen) == ["❯"]


def _settings_file(folder, agent):
    """The `claude --settings` file of a worker: its own, so a running process that names it has that worker's kit."""
    return folder / f"{agent}-settings.json"


def prepare(kit, agent, *, rules, identity, deny_tools, reread, repo):
    """Write what a worker starts with besides its rules file into `kit`; returns the env its pane needs for it."""
    kit["connectors_off"] = _connectors_off(identity["HW_HAT"], repo)
    kit["claude_settings"] = _settings_file(kit["rules"].parent, agent)
    denied = [c for c in kit["connectors_off"] if c != _IN_CHROME]
    settings = _compacting(_guard_settings(kit["home"], TOOLS_OFF + deny_tools, denied), reread)
    kit["claude_settings"].write_text(json.dumps(settings, indent=2) + "\n")
    return []


def runs_kit(argvs, folder, agent, session):
    """Whether one of the command lines `argvs` is this worker as `launch` starts it: it names its own settings file."""
    return bool(hwlib.processes_with(argvs, KEY, "--settings", str(_settings_file(folder, agent))))


def launch(agent, model, effort, kit, session=None, resume=False):
    """CLI arguments to start a worker with its `kit` (prepare): the rules file and the hat's deny policy, on the
    conversation `session` (a new one of that id, or with `resume` an earlier one).
    --add-dir: workers read their brief, rules and knowledge from the profile outside their worktree."""
    return [
        "--permission-mode",
        "auto",
        "-n",
        agent,
        "--append-system-prompt-file",
        str(kit["rules"]),
        "--add-dir",
        str(kit["profile"]),
        *(["--model", model] if model else []),
        *(["--effort", effort] if effort else []),
        "--settings",
        str(kit["claude_settings"]),
        *(["--no-chrome"] if _IN_CHROME in kit["connectors_off"] else []),
        *(["--resume" if resume else "--session-id", session] if session else []),
    ]


def _connectors_off(hat, repo=None):
    """The connectors a session of `hat` on `repo` starts without. `worker.connectors` of the profile's
    config/settings.json maps a connector, as Claude Code lists it, to the hats that keep it, or to
    {"hats": [...], "not_in": [<repo>, ...]}, either key optional: off when the hats lack the hat or `not_in` has the
    repo. A connector the profile does not name stays on; a missing or malformed value turns nothing off."""
    worker = hwlib.settings().get("worker")
    connectors = worker.get("connectors") if isinstance(worker, dict) else None
    if not isinstance(connectors, dict):
        return []
    off = []
    for name, rule in connectors.items():
        hats, not_in = (rule.get("hats"), rule.get("not_in")) if isinstance(rule, dict) else (rule, None)
        if (isinstance(hats, list) and hat not in hats) or (isinstance(not_in, list) and repo in not_in):
            off.append(name)
    return off


def _guard_settings(hw_home, deny_tools=(), connectors_off=()):
    """Contents of the per-session `claude --settings` file (additive to the project's own settings). `deny_tools` are the
    tool names a hat session may not call (`worker.deny_tools` in the profile's config/settings.json), e.g. a connector's
    write tools: only Herdwright, with the user present, posts. `connectors_off` are the connectors the session starts
    without, by the name Claude Code lists them under: denying a connector's tools would leave its manual in the start."""
    return {
        "permissions": {"deny": list(deny_tools)},
        **({"deniedMcpServers": [{"serverName": name} for name in connectors_off]} if connectors_off else {}),
        "hooks": {
            "PreToolUse": [{"matcher": "*", "hooks": [{"type": "command", "command": hwdeny.hook_command(hw_home), "timeout": 10}]}],
            "Stop": [{"hooks": [{"type": "command", "command": hwdeny.stop_command(hw_home), "timeout": 10}]}],
        },
    }


def _compacting(settings, command):
    """`settings` (_guard_settings) with the window, and the SessionStart hook that runs `command` (hwcompact.reread) after
    a compaction. The hook stays with the size off: Claude Code may still compact of its own."""
    hook = {"type": "command", "command": command, "timeout": 10}
    settings["hooks"]["SessionStart"] = [{"matcher": "compact", "hooks": [hook]}]
    if level := hwcompact.size():
        settings |= {"autoCompactWindow": level + _RESERVE, "autoCompactEnabled": True}
    return settings


# ---------------------------------------------------------------- transcripts: one JSONL file per session


def ask(folder, choice):
    """(command, env) of one answer to the prompt on its input, run in the empty `folder`: no session is kept, on the
    user's own default model."""
    return ["claude", "-p", "--output-format", "text"], {}


conversation = None  # its hooks keep the coordinator's turns as they happen


def default_store():
    return pathlib.Path(os.environ.get("CLAUDE_CONFIG_DIR") or pathlib.Path.home() / ".claude").expanduser() / "projects"


STORE_OPTION = "claude_dir"  # hw-history's name and option for where the transcripts are
_USAGE = {"input": "input_tokens", "output": "output_tokens", "cache_read": "cache_read_input_tokens", "cache_write": "cache_creation_input_tokens"}
_SHELL_TOOLS = {"Bash", "bash", "shell"}
_PROJECT_FOLDER_UNSAFE = re.compile(r"[^A-Za-z0-9]")  # Claude Code names a working folder's project folder with each of these as "-"


def _read_claude_file(path):
    """Counts from one Claude Code transcript file, read line by line; raises Unreadable."""
    counts = hwtranscript.empty_counts()
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            known = sum(_count_claude_line(counts, line, f"{path.name}:line-{n}") for n, line in enumerate(fh, 1))
    except OSError as e:
        raise hwtranscript.Unreadable(f"cannot read ({e.__class__.__name__})") from None
    if not known:
        raise hwtranscript.Unreadable("no record of a known shape")
    return counts


def _count_claude_line(counts, line, line_key):
    """Add a transcript line to counts (line_key: its file and line, the key of a message without an id);
    1 when it is a record of a known shape, else 0."""
    try:
        record = json.loads(line)
    except ValueError:
        return 0  # blank, cut off mid-write, or not JSON
    if not isinstance(record, dict) or not isinstance(record.get("type"), str):
        return 0
    ts = record.get("timestamp")
    if isinstance(ts, str):
        counts["start"] = min(counts["start"] or ts, ts)
        counts["end"] = max(counts["end"] or ts, ts)
    message = record.get("message")
    text = None if counts["prompted"] else _prompt_text(record)
    if text is not None:
        counts["prompted"], counts["named"] = True, hwtranscript.named_in(text)
    if record["type"] != "assistant" or not isinstance(message, dict):
        return 1
    mid = message.get("id") or line_key
    usage = message.get("usage")
    if mid not in counts["messages"] and isinstance(usage, dict):
        counts["messages"][mid] = {**{k: hwtranscript.number(usage.get(v)) for k, v in _USAGE.items()}, "day": hwtranscript.local_day(ts)}
        if isinstance(message.get("model"), str) and not message["model"].startswith("<"):
            counts["models"][message["model"]] += 1
    for block in message.get("content") or []:
        if isinstance(block, dict) and block.get("type") == "tool_use" and isinstance(block.get("name"), str):
            counts["calls"][block["name"]] += 1
            if block["name"] in _SHELL_TOOLS:
                hwtranscript.count_command(counts, block.get("input"))
    return 1


def _prompt_text(record):
    """The text of a user prompt record (a plain string, or its text blocks); None for any other record."""
    if record.get("type") != "user" or record.get("isSidechain") or record.get("isMeta"):
        return None
    content = (record.get("message") or {}).get("content")
    if isinstance(content, str):
        return content
    return " ".join(b["text"] for b in content or [] if isinstance(b, dict) and isinstance(b.get("text"), str))


def _names_session(path):
    """The session number the first prompt of a Claude Code transcript names, or None: another session's prompt, a hand-
    started session or a file that cannot be read name none."""
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            for line in fh:
                try:
                    record = json.loads(line)
                except ValueError:
                    continue
                text = _prompt_text(record) if isinstance(record, dict) else None
                if text is not None:
                    return hwtranscript.named_in(text)
    except OSError:
        pass
    return None


def _project_folders(claude_dir, row):
    """The Claude Code project folders a task DB session row writes to: those of its worktree and its scratch folder."""
    return [pathlib.Path(claude_dir) / _PROJECT_FOLDER_UNSAFE.sub("-", folder) for folder in (row.get("worktree"), row.get("scratch")) if folder]


def accepts_id(claude_dir, row, session_id):
    """Whether Claude Code session session_id has written a transcript, in the folders the row writes to, that names the row's session."""
    return any(_names_session(folder / f"{session_id}.jsonl") == row["id"] for folder in _project_folders(claude_dir, row))


class Reader(dict):
    """Session id -> its transcript path, for every project folder under the Claude Code projects folder (a worker in a
    worktree writes to the folder derived from the worktree); oldest_kept: the local time ("YYYY-MM-DD HH:MM", as the
    task DB writes it) of the least recent write among them, or None when there is none."""

    def __init__(self, claude_dir, indexed=None):
        super().__init__()
        self.claude_dir = pathlib.Path(claude_dir)
        # path -> the session number its first prompt names: what the index counted from it, and what names_session found since
        self.named = {pathlib.Path(e["fingerprint"][0][0]): e["named"] for e in (indexed or {}).values() if e.get("fingerprint") and "named" in e}
        oldest = None
        try:
            projects = [p for p in os.scandir(claude_dir) if p.is_dir()]
        except OSError:
            projects = []
        for project in projects:
            try:
                for entry in os.scandir(project.path):
                    if entry.name.endswith(".jsonl"):
                        self.setdefault(entry.name[: -len(".jsonl")], pathlib.Path(entry.path))
                        with contextlib.suppress(OSError):
                            mtime = entry.stat().st_mtime
                            oldest = min(oldest or mtime, mtime)
            except OSError:
                continue
        self.oldest_kept = datetime.datetime.fromtimestamp(oldest).strftime("%Y-%m-%d %H:%M") if oldest else None

    def named_by(self, row, exclude=None):
        """The transcript whose first prompt names the task DB session row, in the project folder of its worktree or scratch
        folder (other than exclude), or None."""
        if row.get("id") is not None:
            for folder in _project_folders(self.claude_dir, row):
                for path in sorted(folder.glob("*.jsonl")):
                    if path != exclude and self.names(path) == row["id"]:
                        return path
        return None

    def transcript_of(self, row):
        """The transcript to count for the task DB session row: the recorded id's when its first prompt names the session
        (or when it names none and nothing else does), else the one that does. The recorded id can be a nested Claude Code
        session's, started by a test in the worker's pane (T502), in any folder."""
        recorded = self.get(row.get("claude_session_id"))
        if recorded and self.names(recorded) == row.get("id"):
            return recorded
        return self.named_by(row, recorded) or recorded

    def names(self, path):
        if path not in self.named:
            self.named[path] = _names_session(path)
        return self.named[path]

    def missing(self, created):
        """Why a session created then has no transcript here: the runtime removes old transcripts, so one created
        before every kept transcript says so; anything else stays plain "missing"."""
        if self.oldest_kept and created and created < self.oldest_kept:
            return f"{hwtranscript.MISSING}, older than every kept transcript"
        return hwtranscript.MISSING

    def session(self, row, cached):
        """`_count` of the transcript to count for the task DB session row, whose index entry so far is `cached`."""
        # counted before: no search
        counted = cached and row.get("id") is not None and cached.get("named") == row["id"] and cached.get("fingerprint")
        path = pathlib.Path(cached["fingerprint"][0][0]) if counted else self.get(row.get("claude_session_id")) or self.named_by(row)
        if path is None or not path.exists():  # a counted path may have been removed since
            raise hwtranscript.Unreadable(self.missing(row.get("created_at")))
        return self._count(path)

    def own_session(self, row, named, prints):
        """`_count` of the transcript that does name the row's session, when the one counted (fingerprint `prints`) names
        another (`named`); None when there is none."""
        if named != row.get("id") and (own := self.named_by(row, exclude=pathlib.Path(prints[0][0]))):
            return self._count(own)
        return None

    def figures(self, row):
        """The task DB session row's figures for insights (_claude_figures)."""
        path = self.transcript_of(row)
        if path is None:
            raise hwtranscript.Unreadable(self.missing(row.get("created_at")))
        return _claude_figures(path)

    def close(self):
        pass

    def _count(self, path):
        """(fingerprint, reader of (counts, sub-agent count)) of the session whose main transcript is path."""
        files = _transcript_files(path)

        def read():
            total = hwtranscript.empty_counts()
            for n, f in enumerate(files):
                try:
                    part = _read_claude_file(f)
                except hwtranscript.Unreadable:
                    if n == 0:
                        raise
                    continue  # a broken sub-agent transcript does not hide its session
                _merge(total, part)
                if n == 0:
                    total["context"] = hwtranscript.last_context(part)  # the session's own context; a sub-agent's is its own
                    total["named"] = part["named"]
            self.named[path] = total["named"]
            return total, len(files) - 1

        return hwtranscript.fingerprint(files), read


def _transcript_files(path):
    """A Claude Code session's transcripts: its main one (path), then its sub-agents'."""
    return [path, *sorted((path.parent / path.name[: -len(".jsonl")] / "subagents").glob("*.jsonl"))]


def _merge(total, part):
    for key in ("calls", "commands", "models"):
        total[key].update(part[key])
    for mid, usage in part["messages"].items():
        total["messages"].setdefault(mid, usage)
    for key, pick in (("start", min), ("end", max)):
        values = [v for v in (total[key], part[key]) if v]
        total[key] = pick(values) if values else None


def _text_length(content):
    """Characters of a tool result's text (a string, or a list of blocks)."""
    if isinstance(content, str):
        return len(content)
    return sum(len(b["text"]) for b in content or [] if isinstance(b, dict) and isinstance(b.get("text"), str))


def _line_blocks(line):
    """The content blocks (dicts) of one transcript line's message; none for a line of another shape."""
    try:
        message = json.loads(line).get("message")
    except (ValueError, AttributeError):
        return []
    content = message.get("content") if isinstance(message, dict) else None
    return [b for b in content if isinstance(b, dict)] if isinstance(content, list) else []


def _transcript_blocks(path):
    """Each content block of one transcript file, in order; raises Unreadable."""
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            yield from (block for line in fh for block in _line_blocks(line))
    except OSError as e:
        raise hwtranscript.Unreadable(f"cannot read ({e.__class__.__name__})") from None


_TAIL_BYTES = 256 * 1024  # a turn's last text is near a transcript's end: only the system lines after a turn follow it


def last_text(claude_dir, session_id):
    """The text a Claude Code session's last turn ended with: "" when its last message is not the model's text (a tool
    call or result, a new prompt), None when that is unknown (no transcript, or it cannot be read)."""
    found = sorted(pathlib.Path(claude_dir).glob(f"*/{glob.escape(session_id)}.jsonl"))
    if not found:
        return None
    try:
        with open(found[0], "rb") as fh:
            start = max(0, fh.seek(0, os.SEEK_END) - _TAIL_BYTES)
            fh.seek(start)
            lines = fh.read().decode("utf-8", errors="replace").splitlines()[1 if start else 0 :]  # the first may be cut
    except OSError:
        return None
    text = None
    for line in lines:
        try:
            record = json.loads(line)
        except ValueError:
            continue
        if not isinstance(record, dict) or record.get("type") not in ("user", "assistant") or record.get("isSidechain") or record.get("isMeta"):
            continue
        for block in _line_blocks(line) or [{}]:  # a prompt given as a plain string has no blocks
            if block.get("type") in ("thinking", "redacted_thinking"):
                continue
            said = block.get("text") if record["type"] == "assistant" and block.get("type") == "text" else None
            text = said if isinstance(said, str) else ""
    return text


def _tool_target(block):
    """(tool name, the command of a shell call or the file of a Read, else None): all of a call the figures need."""
    name, tool_input = block.get("name"), block.get("input")
    tool_input = tool_input if isinstance(tool_input, dict) else {}
    key = "command" if name in _SHELL_TOOLS else "file_path" if name == "Read" else None
    target = tool_input.get(key) if key else None
    return name, target if isinstance(target, str) else None


def _read_tool_figures(path):
    """(lengths of shell results, [(read path or None, its result's length)] in call order) of one transcript file.
    Paths are compared in memory and never kept past the report."""
    uses, lengths = {}, {}
    for block in _transcript_blocks(path):
        if block.get("type") == "tool_use" and isinstance(block.get("id"), str):
            uses[block["id"]] = _tool_target(block)
        elif block.get("type") == "tool_result" and isinstance(block.get("tool_use_id"), str):
            lengths[block["tool_use_id"]] = _text_length(block.get("content"))
    outputs, reads = [], []
    for uid, (name, target) in uses.items():
        length = lengths.get(uid, 0)
        if name in _SHELL_TOOLS:
            outputs.append(length)
            paths = list(hwtranscript.shell_read_paths(target)) if target else []
            # one result per command: its characters go to the command's last read only
            reads += [(p, length if n == len(paths) - 1 else 0) for n, p in enumerate(paths)]
        elif name == "Read":
            reads.append((target, length))
    return outputs, reads


def _transcript_file_figures(path, own):
    """(counts, shell results' lengths, reads) of one transcript file, or None when a sub-agent's is unreadable;
    raises Unreadable for the session's own transcript (own)."""
    try:
        return _read_claude_file(path), *_read_tool_figures(path)
    except hwtranscript.Unreadable:
        if own:
            raise
        return None  # a broken sub-agent transcript does not hide its session


def _claude_figures(path):
    """A Claude Code session's API calls in order (usage once per message id; its first is the session's start), its
    shell results' lengths, and its reads per transcript file (each file is one context); raises Unreadable."""
    messages, outputs, reads = {}, [], []
    for n, f in enumerate(_transcript_files(path)):
        figures = _transcript_file_figures(f, own=n == 0)
        if figures is None:
            continue
        for mid, u in figures[0]["messages"].items():
            messages.setdefault(mid, u)
        outputs += figures[1]
        reads.append(figures[2])
    return {"runtime": KEY, "calls": list(messages.values()), "outputs": outputs, "reads": reads}


def last_reply(transcript_path):
    """The text of the last assistant entry of a Claude Code transcript ('' when there is none)."""
    reply = ""
    try:
        with open(transcript_path or "", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                try:
                    entry = json.loads(line)
                except ValueError:
                    continue
                if entry.get("type") == "assistant":
                    content = entry.get("message", {}).get("content") or []
                    text = "\n".join(c.get("text", "") for c in content if isinstance(c, dict) and c.get("type") == "text")
                    reply = text or reply
    except OSError:
        pass
    return reply
