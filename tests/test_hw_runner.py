import re
import unittest

import _load

RUNS_HERDR = re.compile(r"""\[\s*["']herdr["']\s*,""")  # herdr as the program of a command list


class RunnerLayerTests(unittest.TestCase):
    def test_only_the_runner_layer_runs_herdr(self):
        """Every herdr command is run by bin/lib/hwrunner.py, so a second runner is one new module and no caller changes."""
        bin_dir = _load.HOME / "bin"
        callers = sorted(str(f.relative_to(_load.HOME)) for f in bin_dir.rglob("*")
                         if f.is_file() and "__pycache__" not in f.parts and f.name != "hwrunner.py"
                         and RUNS_HERDR.search(f.read_text(errors="ignore")))
        self.assertEqual(callers, [])
        self.assertRegex((bin_dir / "lib" / "hwrunner.py").read_text(), RUNS_HERDR)


if __name__ == "__main__":
    unittest.main()
