"""The coding agents Herdwright runs on, one adapter module each. The rest of Herdwright asks an adapter for what
differs between them and names none. Every adapter has the same public names, `None` for "not for this agent"
(tests/test_agents.py)."""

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
