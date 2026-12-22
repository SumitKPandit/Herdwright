"""The suite record a Herdwright merge or core PR needs (`hwgates.record_suite`), written without running the suite."""

from unittest.mock import patch

import _load  # noqa: F401  (puts bin/lib on sys.path)
import hwgates
import hwlib


def stamp_suite(tree, head, profile=None, session="S1"):
    """Record that the full suite passed on the code `tree`, run on the commit `head`, in `profile` (default: the profile
    hwlib has now). Returns the record's file."""
    with patch.object(hwlib, "PROFILE_DIR", profile or hwlib.PROFILE_DIR):
        hwgates.record_suite(tree, head, folder="a test", tests=1, classes=1, session=session)
        return hwgates.suite_stamp(tree)
