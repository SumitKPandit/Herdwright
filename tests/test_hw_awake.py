"""Which program holds the computer awake on which system (bin/lib/hwawake.py). What the watcher does with it is in
test_e2e_awake.py.

| Claim                                                      | Test                                                    |
|------------------------------------------------------------|---------------------------------------------------------|
| macOS holds with `caffeinate`, bound to the watcher's pid  | Command.test_macos_uses_caffeinate_bound_to_the_pid     |
| Any other system has no command                            | Command.test_an_unknown_system_has_no_command           |
| A system without the program has no command                | Command.test_a_system_without_the_program_has_no_command|
| A unit test never starts a real hold                       | Command.test_unit_tests_start_no_real_hold              |
"""

import unittest

import _load  # noqa: F401  (puts bin/lib on sys.path; takes the hold tool away from unit tests)
import hwawake


def everything_found(name):
    return f"/usr/bin/{name}"


class Command(unittest.TestCase):
    def test_macos_uses_caffeinate_bound_to_the_pid(self):
        self.assertEqual(hwawake.hold_command("darwin", 123, everything_found), ["caffeinate", "-i", "-w", "123"])

    def test_an_unknown_system_has_no_command(self):
        for system in ("linux", "win32", "freebsd14"):
            self.assertIsNone(hwawake.hold_command(system, 123, everything_found), system)

    def test_a_system_without_the_program_has_no_command(self):
        self.assertIsNone(hwawake.hold_command("darwin", 123, lambda name: None))

    def test_unit_tests_start_no_real_hold(self):
        awake = hwawake.Awake()
        self.assertIsNone(awake.keep(True))
        self.assertIsNone(awake.hold)


if __name__ == "__main__":
    unittest.main()
