"""OpenCode, behind the interface of hwagents."""

import re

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
