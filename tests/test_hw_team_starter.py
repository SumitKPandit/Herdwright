"""The starter team (T507): turning team mode on makes three Mid all-rounders, but only when the system holds no teammate file
at all (`bin/lib/hwroster.py: start_team`, called by `bin/lib/hw/configure.py: cmd_configure`)."""

import json
import shutil
from unittest.mock import patch

import _load  # noqa: F401  (puts bin/lib on sys.path)

import hwroster
import hwteam
from test_hw_team import HATS
from test_hw_team_hiring import HiringCase


class StarterCase(HiringCase):
    """A profile with team mode off and no team, as a first-time user has it."""

    def setUp(self):
        super().setUp()
        self.settings()
        shutil.rmtree(self.team_dir, ignore_errors=True)

    def turn_on(self, *args):
        self.output.seek(0)
        self.output.truncate(0)
        self.z.cmd_configure(["--team-mode", "on", *args])
        return self.output.getvalue()

    def refused_turn_on(self):
        """The sentence of a turn-on that exits 1."""
        with self.assertRaises(SystemExit) as e:
            self.turn_on()
        self.assertEqual(e.exception.code, 1)
        return self.output.getvalue()

    def team_mode(self):
        return json.loads((self.profile / "config" / "settings.json").read_text()).get("team_mode")


class StarterTeamTests(StarterCase):
    def test_a_roster_with_an_active_teammate_is_left_as_it_is(self):
        self.teammate("maya", seniority="senior")
        self.teammate("ben")
        before = self.tree()
        self.turn_on()
        self.assertEqual(self.tree(), before)
        self.assertTrue(self.team_mode())

    def test_any_teammate_file_means_no_starter_team(self):
        cases = {
            "paused": lambda: self.teammate("maya", status="paused"),
            "leaving": lambda: self.teammate("maya", status="leaving"),
            "removed": lambda: (self.teammate("maya"), self.remove_for_good("maya")),
            "not valid": lambda: (self.team_dir.mkdir(parents=True), (self.team_dir / "maya.md").write_text("not a teammate\n")),
        }
        for case, make in cases.items():
            with self.subTest(case):
                shutil.rmtree(self.team_dir, ignore_errors=True)
                self.settings()
                make()
                before = self.tree()
                said = self.turn_on()
                self.assertEqual(self.tree(), before)
                self.assertTrue(self.team_mode())
                self.assertNotIn("starter team", said)

    def test_first_turn_on_makes_three_mid_all_rounders(self):
        self.turn_on()
        team = hwteam.read_team(self.profile)
        self.assertEqual(len(team), 3)
        for mate in team:
            self.assertEqual((mate.seniority, mate.roles, mate.status), ("mid", HATS, "active"), mate.slug)
            self.assertTrue((self.team_dir / mate.slug).is_dir(), mate.slug)
        self.assertEqual(len({m.name for m in team}), 3)
        self.assertEqual(len({m.colour for m in team}), 3)
        self.assertEqual(sorted(m["slug"] for m in self.listed()["teammates"]), sorted(m.slug for m in team))
        self.assertTrue(self.team_mode())

    def test_the_turn_on_names_the_team_and_json_stays_json(self):
        said = self.turn_on()
        [line] = [line for line in said.splitlines() if "starter team" in line]
        for mate in hwteam.read_team(self.profile):
            self.assertIn(mate.name, line)
        self.assertEqual(line.count("mid"), 3)
        shutil.rmtree(self.team_dir)
        self.settings()
        state = json.loads(self.turn_on("--json"))
        self.assertTrue(state["team_mode"])
        self.assertEqual(len(self.listed()["teammates"]), 3)

    def test_a_second_turn_on_changes_nothing(self):
        self.turn_on()
        made = self.tree()
        self.assertEqual(len(hwteam.read_team(self.profile)), 3)
        for _ in range(2):  # the second time team mode is already on, the third it was never off
            self.turn_on()
            self.assertEqual(self.tree(), made)

    def test_a_stray_memory_folder_refuses_and_makes_nothing(self):
        (self.team_dir / "kai").mkdir(parents=True)  # the first name of the patched list: a folder is no teammate
        before = self.tree()
        self.assertIn("kai.md is already in the team folder", self.refused_turn_on())
        self.assertEqual(self.tree(), before)
        self.assertEqual(sorted(p.name for p in self.team_dir.iterdir()), ["kai"])
        self.assertIsNone(self.team_mode())

    def test_a_failed_write_leaves_no_team_and_no_team_mode(self):
        real, writes = hwroster.write_whole, []

        def second_fails(path, text):
            writes.append(path.name)
            if len(writes) == 2:
                raise hwroster.RosterError(f"could not write {path.name}: disk full")
            real(path, text)

        with patch.object(hwroster, "write_whole", second_fails):
            self.assertIn("disk full", self.refused_turn_on())
        self.assertEqual(len(writes), 2)
        self.assertFalse(self.team_dir.exists())
        self.assertIsNone(self.team_mode())

    def test_turning_off_keeps_the_team(self):
        self.turn_on()
        made = self.tree()
        self.z.cmd_configure(["--team-mode", "off"])
        self.assertEqual(self.tree(), made)
        self.assertIsNone(self.team_mode())

    def test_off_then_on_changes_nothing(self):
        for case in ("plain off and on", "everyone removed first"):
            with self.subTest(case):
                shutil.rmtree(self.team_dir, ignore_errors=True)
                self.settings()
                self.turn_on()
                self.z.cmd_configure(["--team-mode", "off"])
                if case != "plain off and on":
                    for mate in hwteam.read_team(self.profile):
                        self.remove_for_good(mate.slug)
                before = self.tree()
                self.assertEqual(len(before), 3)  # three files made by the first turn-on: nothing else is there to add to
                self.turn_on()
                self.assertEqual(self.tree(), before)
                self.assertEqual(hwteam.read_team(self.profile) == [], case != "plain off and on")
