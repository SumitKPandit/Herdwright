"""Load a bin/hw-<name> script (no .py extension) as a module for unit tests."""

from importlib.machinery import SourceFileLoader
from importlib.util import module_from_spec, spec_from_loader
from pathlib import Path
from unittest.mock import patch
import contextlib
import io
import os
import sys
import unittest
import warnings

# a worker session carries these; tests must not depend on them
for _name in [k for k in os.environ if k.startswith(("HW_", "ZED_"))]:  # ZED_: HW_ before the rename
    del os.environ[_name]

HOME = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HOME / "bin" / "lib"))

import hwawake  # noqa: E402
import hwlib  # noqa: E402
import hwrunner  # noqa: E402

hwawake.Awake.keep = lambda self, wanted: None  # a unit test holds nothing (a real hold would outlive it) and says nothing
hwrunner.real_notify = hwrunner.notify
hwrunner.notify = lambda title, body: True  # a unit test pops no notification on the developer's screen
hwlib.ensure_keeper = lambda *a, **k: False  # a unit test starts no watcher (it would outlive it, or end a real one)
hwlib.USER_SKILLS = HOME / "tests" / "no-user-skills"  # the developer's own installed skills must not make a test repo AI-DLC


def keep_warnings_out(case):
    """For a test that compares output it captured from stderr: warnings from garbage other tests leaked (an unclosed
    database, collected at any moment) go to the real stderr, never into that output."""
    shown = patch.object(
        warnings,
        "showwarning",
        lambda message, category, filename, lineno, file=None, line=None: sys.__stderr__.write(
            warnings.formatwarning(message, category, filename, lineno, line)
        ),
    )
    case.enterContext(shown)


if not hasattr(unittest.TestCase, "enterContext"):  # Python 3.11

    def _enter_context(self, context):
        result = context.__enter__()
        self.addCleanup(context.__exit__, None, None, None)
        return result

    unittest.TestCase.enterContext = _enter_context


def load(name):
    path = str(HOME / "bin" / name)
    loader = SourceFileLoader(name.replace("-", "_"), path)
    spec = spec_from_loader(loader.name, loader)
    mod = module_from_spec(spec)
    loader.exec_module(mod)
    return mod


def report(profile, *argv, sid=1):
    """`hw-employee report` as session `sid` of the profile, whose pane a unit test does not have."""
    import hwemployee

    with (
        patch.object(hwlib, "PROFILE_DIR", Path(profile)),
        patch.object(hwlib, "DB_PATH", Path(profile) / "db" / "hw.db"),
        patch.object(hwemployee, "target_session", lambda *a, **k: sid),
        contextlib.redirect_stdout(io.StringIO()),
    ):
        code = load("hw-employee").main(["report", *argv])
    if code:
        raise AssertionError(f"report {argv} refused ({code})")


def block(z, kind, *texts, pr="", qa="", follow_ups="none", learnings="none"):
    """What record_block takes: one `report` of `kind` as the watcher reads it."""
    rows = [{"kind": kind, "text": text, "pr": pr, "qa": qa} for text in texts]
    if kind == "done":
        rows += [{"kind": "follow-ups", "text": follow_ups}, {"kind": "learnings", "text": learnings}]
    return z.report_blocks(rows)[0]
