"""The suite stamp a Herdwright merge or core PR needs (`hwgates.suite_stamp`), written without running the suite."""

from unittest.mock import patch

import _load  # noqa: F401  (puts bin/lib on sys.path)
import hwgates
import hwlib


def stamp_suite(tree, profile=None):
    """Record that the full suite passed on `tree`, in `profile` (default: the profile hwlib has now). Returns the stamp."""
    with patch.object(hwlib, "PROFILE_DIR", profile or hwlib.PROFILE_DIR):
        stamp = hwgates.suite_stamp(tree)
    stamp.parent.mkdir(parents=True, exist_ok=True)
    stamp.write_text("{}\n")
    return stamp
