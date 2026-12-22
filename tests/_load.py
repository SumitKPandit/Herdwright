"""Load a bin/hw-<name> script (no .py extension) as a module for unit tests."""

from importlib.machinery import SourceFileLoader
from importlib.util import module_from_spec, spec_from_loader
from pathlib import Path
import os
import sys
import unittest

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
