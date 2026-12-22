"""The coding agents Herdwright runs on, one adapter module each. The rest of Herdwright asks an adapter for what
differs between them and names none (tests/test_agents.py)."""

import hwclaude
import hwopencode

AGENTS = {adapter.KEY: adapter for adapter in (hwclaude, hwopencode)}
DEFAULT = hwclaude


def of_session(session):
    """The adapter whose session ids look like `session`; the default agent's carry no prefix."""
    return next((a for a in AGENTS.values() if a.SESSION_PREFIX and (session or "").startswith(a.SESSION_PREFIX)), DEFAULT)


def screen_patterns(part):
    """One pattern matching any agent's `part` of SCREEN: what is on a screen is judged without asking whose it is."""
    return "|".join(pattern for a in AGENTS.values() if (pattern := a.SCREEN.get(part)))


# what every adapter defines, and all it makes public; None means "not for this agent"
INTERFACE = (
    "KEY TITLE SESSION_PREFIX SESSION_ENV PID_ENV "  # who it is: KEY is its program, herdr's name for it and its config file's
    # the user's choice of model, kept in <profile>/config/<KEY>.json under the keys in CHOICES
    "CHOICES UNSET NOTHING_SET NO_MODEL NO_EFFORT pick_model model_problem "
    "coordinator_problem COORDINATOR_SETTINGS coordinator_settings "
    # a worker: its kit, then `launch` (a CLI herdr types) or `start` and `deliver` (a server of its own), and its screen
    "TOOLS_OFF START_TIMEOUT_MS prepare launch start deliver runs_kit DIALOGS LIMITS SCREEN "
    # its transcripts, and one answer from its model without a session
    "STORE Reader last_text accepts_id last_reply ASK "
    # the coordinator: `unattended`, and for one on a server of its own, opening, attaching, prompting and reading it
    "unattended choose_model coordinator_kit open_coordinator attach_coordinator prompt_coordinator turns_ended"
).split()
