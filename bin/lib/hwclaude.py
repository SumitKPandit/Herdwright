"""Claude Code, behind the interface of hwagents."""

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
