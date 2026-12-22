"""The coding agents Herdwright runs on, one adapter module each. The rest of Herdwright asks an adapter for what
differs between them and names none (tests/test_agents.py)."""

import hwclaude
import hwopencode

AGENTS = {adapter.KEY: adapter for adapter in (hwclaude, hwopencode)}
DEFAULT = hwclaude

# what every adapter defines, and all it makes public; None means "not for this agent"
INTERFACE = (
    "KEY TITLE SESSION_PREFIX SESSION_ENV PID_ENV "  # who it is: KEY is its program, herdr's name for it and its config file's
    # the user's choice of model, kept in <profile>/config/<KEY>.json under the keys in CHOICES
    "CHOICES UNSET NOTHING_SET NO_MODEL NO_EFFORT pick_model model_problem "
    "coordinator_problem COORDINATOR_SETTINGS coordinator_settings"
).split()
