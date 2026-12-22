"""Claude Code, behind the interface of hwagents."""

import collections
import json

import hwcompact
import hwdeny
import hwlib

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
}


def _settings_file(folder, agent):
    """The `claude --settings` file of a worker: its own, so a running process that names it has that worker's kit."""
    return folder / f"{agent}-settings.json"


def prepare(kit, agent, *, rules, identity, deny_tools, reread, status, repo):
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
