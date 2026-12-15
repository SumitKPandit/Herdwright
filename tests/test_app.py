"""The desktop app's tests: its own `node:test` suite under app/test, run here so `run_parallel.py` runs it too.

The app's suite needs Node and the app's packages, installed once with `npm --prefix app ci`.
"""
import shutil
import subprocess
import unittest
from pathlib import Path

APP = Path(__file__).resolve().parent.parent / "app"
INSTALL = "npm --prefix app ci"


class AppSuite(unittest.TestCase):
    def npm(self, script):
        self.assertTrue(shutil.which("npm"), f"the app's tests need Node and npm, then `{INSTALL}`")
        self.assertTrue((APP / "node_modules").is_dir(), f"the app's packages are not installed: run `{INSTALL}`")
        run = subprocess.run(["npm", "--prefix", str(APP), "run", script], capture_output=True, text=True, timeout=600)
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)

    def test_the_apps_own_tests_pass(self):
        self.npm("test")

    def test_the_apps_types_check(self):
        self.npm("typecheck")
