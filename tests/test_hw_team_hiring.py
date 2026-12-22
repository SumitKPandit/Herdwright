"""Hiring (T489): the user adds, edits, removes and brings back a teammate with `bin/hw team add|edit|remove|rehire`, and the
page asks `team propose` for a name and a colour. Every write is one whole file or nothing (`bin/lib/hwroster.py`)."""

import json
import os
import re
from unittest.mock import patch

import _load  # noqa: F401  (puts bin/lib on sys.path)

import hwemployee as emp
import hwteam
from test_hw_team import HATS, TeamCase

NAMES = ("Kai", "Noor", "Ravi")  # the tests patch the list in: they hold whatever the real names are
HEX = re.compile(r"#[0-9a-f]{6}")


class HiringCase(TeamCase):
    def setUp(self):
        super().setUp()
        patcher = patch.object(hwteam, "PROPOSED_NAMES", NAMES, create=True)
        patcher.start()
        self.addCleanup(patcher.stop)

    @property
    def team_dir(self):
        return self.profile / "team"

    def tree(self):
        """Every file under the team folder with its bytes: what a refused or failed command must leave as it was."""
        return {str(p.relative_to(self.team_dir)): p.read_bytes() for p in sorted(self.team_dir.rglob("*")) if p.is_file()}

    def memory(self, slug, text="- 2026-12-01 T9 S3: keep the diff small\n"):
        (self.team_dir / slug).mkdir(parents=True, exist_ok=True)
        (self.team_dir / slug / "learnings.md").write_text(text)
        return text

    def refusal(self, *args):
        """The sentence of a command that exits 1, the team folder as it was."""
        before = self.tree()
        said = self.team_command(*args, code=1)
        self.assertEqual(self.tree(), before, args)
        self.assertEqual(sorted(p.name for p in self.team_dir.rglob("*.tmp*")), [], args)
        return said

    def listed(self):
        return json.loads(self.team_command("list", "--json"))

    def level(self, level, model=None, effort=None):
        args = ["--level", level]
        args += ["--model", model] if model else []
        args += ["--effort", effort] if effort else []
        self.z.cmd_configure(args)

    def header(self, slug):
        return hwteam.split_file((self.team_dir / f"{slug}.md").read_text())[0]

    def remove_for_good(self, slug):
        self.team_command("remove", slug)
        self.assertTrue((self.team_dir / ".archive" / slug).is_dir())


class ProposalTests(HiringCase):
    def propose(self, *args):
        return json.loads(self.team_command("propose", "--json", *args))

    def test_a_proposal_is_free_and_changes_nothing(self):
        self.teammate("maya", name="Kai", colour="#2f9e8f")  # holds the first name of the list
        self.teammate("ben", colour="#d9a441")
        self.remove_for_good("ben")
        self.teammate("ben", name="BEN2")
        before = self.tree()
        proposal = self.propose()
        self.assertEqual(proposal["name"], "Noor")  # not Kai, who is a teammate (any letter case below too)
        self.assertEqual(proposal["slug"], "noor")
        self.assertRegex(proposal["colour"], HEX)
        self.assertEqual(self.tree(), before)

    def test_a_name_in_another_letter_case_is_not_free(self):
        self.teammate("maya", name="KAI")
        self.assertEqual(self.propose()["name"], "Noor")

    def test_a_former_teammate_s_name_is_not_proposed(self):
        self.teammate("kai")
        self.remove_for_good("kai")
        self.assertEqual(self.propose()["name"], "Noor")

    def test_another_proposal_skips_the_ones_already_shown(self):
        self.assertEqual(self.propose()["name"], "Kai")
        self.assertEqual(self.propose("--not", "kai")["name"], "Noor")
        self.assertEqual(self.propose("--not", "kai", "--not", "noor")["name"], "Ravi")

    def test_with_no_name_left_the_user_types_one(self):
        proposal = self.propose("--not", "kai", "--not", "noor", "--not", "ravi")
        self.assertIsNone(proposal["name"])
        self.assertIsNone(proposal["slug"])
        self.assertRegex(proposal["colour"], HEX)

    def test_the_starting_colour_is_not_one_a_teammate_holds(self):
        self.teammate("maya", colour="#2f9e8f")
        self.teammate("ben", colour="#d9a441")
        self.teammate("iris", colour="teal")  # a word a hand-made file holds counts as no colour
        self.assertNotIn(self.propose()["colour"], {"#2f9e8f", "#d9a441"})


class AddTeammateTests(HiringCase):
    ADD = ("add", "--name", "Kai", "--colour", "#2f9e8f", "--seniority", "mid", "--roles", "all")

    def test_an_added_teammate_is_a_valid_file_with_a_memory_folder_and_can_be_picked(self):
        self.teammate("maya")
        self.open_session("maya", 21, "build")  # maya is busy: only Kai can take the step
        self.team_command(*self.ADD)
        [kai] = [m for m in hwteam.read_team(self.profile) if m.slug == "kai"]
        self.assertEqual(
            (kai.name, kai.colour, kai.seniority, kai.roles, kai.status, kai.skills, kai.voice_card), ("Kai", "#2f9e8f", "mid", HATS, "active", (), "")
        )
        self.assertTrue((self.team_dir / "kai").is_dir())
        self.assertIn("kai", [m["slug"] for m in self.listed()["teammates"]])
        self.assertIn("team ok", self.team_command("check"))
        self.assertIn("T20 build: kai", self.team_command("pick", "T20", "build"))

    def test_roles_are_any_combination_of_the_hats_and_an_unknown_or_no_role_is_refused(self):
        self.team_command("add", "--name", "Kai", "--colour", "#2f9e8f", "--seniority", "mid", "--roles", "build,review")
        self.assertEqual(next(m for m in hwteam.read_team(self.profile) if m.slug == "kai").roles, {"build", "review"})
        self.assertIn("juggler", self.refusal("add", "--name", "Noor", "--colour", "#2f9e8f", "--seniority", "mid", "--roles", "build,juggler"))
        self.assertIn("roles", self.refusal("add", "--name", "Noor", "--colour", "#2f9e8f", "--seniority", "mid", "--roles", ""))

    def test_a_new_teammate_holds_no_model_or_effort_and_follows_the_level(self):
        self.level("senior", "claude-sonnet-5-5", "high")
        self.team_command("add", "--name", "Kai", "--colour", "#2f9e8f", "--seniority", "senior", "--roles", "all")
        self.assertNotIn("model", self.header("kai"))
        self.assertNotIn("effort", self.header("kai"))
        [kai] = self.listed()["teammates"]
        self.assertEqual((kai["model"], kai["effort"], kai["level_model"], kai["level_effort"]), (None, None, "claude-sonnet-5-5", "high"))

    def test_an_override_replaces_the_levels_model_and_effort_and_a_bad_effort_is_refused(self):
        self.level("mid", "claude-sonnet-5-5", "low")
        self.team_command(*self.ADD, "--model", "claude-opus-5-5", "--effort", "high")
        self.assertEqual((self.header("kai")["model"], self.header("kai")["effort"]), ("claude-opus-5-5", "high"))
        self.assertIn("not an effort of Claude Code", self.refusal(*self.ADD[:2], "Noor", *self.ADD[3:], "--effort", "extreme"))
        self.settings(team_mode=True, runtime="opencode")
        self.assertIn("OpenCode takes no effort", self.refusal(*self.ADD[:2], "Noor", *self.ADD[3:], "--effort", "high"))

    def test_each_refusal_says_why_and_leaves_nothing_behind(self):
        self.teammate("maya")
        self.teammate("iris")
        self.memory("iris")
        self.remove_for_good("iris")
        (self.team_dir / "noname.md").write_text("---\ncolour: teal\nroles: all\n---\nHi\n")
        for words, args in (
            ("Maya is already on the team", ("--name", "maya")),
            ("Maya is already on the team", ("--name", "MAYA")),
            ("Iris was removed", ("--name", "Iris")),
            ("team rehire iris", ("--name", "Iris")),
            ("needs a letter", ("--name", "123")),
            ("#rrggbb", ("--name", "Kai", "--colour", "teal")),
            ("#rrggbb", ("--name", "Kai", "--colour", "#fff")),
            ("#rrggbb", ("--name", "Kai", "--colour", "red")),
            ("guru", ("--name", "Kai", "--seniority", "guru")),
            ("one line", ("--name", "Kai", "--seniority", "mid\nmodel: injected")),
            ("one line", ("--name", "Kai", "--roles", "build\nname: Evil")),
            ("one line", ("--name", "Kai", "--roles", "build\rname: Evil")),
        ):
            base = {"--name": "Kai", "--colour": "#2f9e8f", "--seniority": "mid", "--roles": "all"}
            given = dict(zip(args[::2], args[1::2]))
            flat = [x for pair in (base | given).items() for x in pair]
            self.assertIn(words, self.refusal("add", *flat), args)

    def test_an_add_works_with_team_mode_off_and_no_team_folder(self):
        self.settings()
        self.assertFalse(self.team_dir.exists())
        self.team_command(*self.ADD)
        self.assertEqual([m["slug"] for m in self.listed()["teammates"]], ["kai"])
        self.assertFalse(json.loads((self.profile / "config" / "settings.json").read_text()).get("team_mode"))


class EditTeammateTests(HiringCase):
    def test_an_edit_changes_only_what_it_names_and_keeps_the_file_and_memory(self):
        self.teammate("maya", voice="You are warm.\nYou never pad.", skills="plan-change", model="claude-sonnet-5-5", effort="high", seniority="senior")
        self.memory("maya")
        before = hwteam.read_team(self.profile)[0]
        memory_before = (self.team_dir / "maya" / "learnings.md").read_bytes()
        self.team_command("edit", "maya", "--name", "Mia", "--colour", "#7a5af8")
        [after] = hwteam.read_team(self.profile)
        self.assertEqual((after.name, after.colour), ("Mia", "#7a5af8"))
        self.assertEqual(after.__dict__ | {"name": "", "colour": ""}, before.__dict__ | {"name": "", "colour": ""})
        self.assertTrue((self.team_dir / "maya.md").is_file())
        self.assertEqual((self.team_dir / "maya" / "learnings.md").read_bytes(), memory_before)
        self.assertEqual(self.listed()["teammates"][0]["name"], "Mia")

    def test_a_new_seniority_writes_no_model_or_effort_and_keeps_an_override(self):
        self.teammate("ben")
        self.teammate("maya", seniority="senior", model="claude-opus-5-5")
        self.level("junior", "claude-haiku-5-5", "low")
        self.level("senior", "claude-sonnet-5-5", "high")
        ben_before, maya_before = [(self.team_dir / f"{s}.md").read_text().splitlines() for s in ("ben", "maya")]
        self.team_command("edit", "ben", "--seniority", "senior")
        self.team_command("edit", "maya", "--seniority", "junior")
        for slug, before in (("ben", ben_before), ("maya", maya_before)):
            after = (self.team_dir / f"{slug}.md").read_text().splitlines()
            self.assertEqual([line for line in after if line not in before], [f"seniority: {'senior' if slug == 'ben' else 'junior'}"], slug)
            self.assertEqual(len(after), len(before), slug)
        by = {m["slug"]: m for m in self.listed()["teammates"]}
        self.assertEqual((by["ben"]["level_model"], by["ben"]["level_effort"]), ("claude-sonnet-5-5", "high"))
        self.assertEqual((by["maya"]["model"], by["maya"]["level_model"], by["maya"]["level_effort"]), ("claude-opus-5-5", "claude-haiku-5-5", "low"))

    def test_clearing_a_model_or_an_effort_returns_to_the_level_then_the_steps_own(self):
        self.teammate("ben", model="claude-opus-5-5", effort="max")
        self.level("mid", "claude-sonnet-5-5", "high")
        self.team_command("edit", "ben", "--clear", "model", "--clear", "effort")
        self.assertEqual(set(self.header("ben")) & {"model", "effort"}, set())
        [ben] = self.listed()["teammates"]
        self.assertEqual((ben["model"], ben["effort"], ben["level_model"], ben["level_effort"]), (None, None, "claude-sonnet-5-5", "high"))
        self.assertIn("model", self.refusal("edit", "ben", "--model", "claude-opus-5-5", "--clear", "model"))

    def test_a_role_change_leaves_the_open_step_alone_and_applies_to_the_next(self):
        self.teammate("ben")
        sid = self.open_session("ben", 21, "build")
        self.team_command("pin", "T20", "review", "ben")
        self.team_command("edit", "ben", "--roles", "plan,qa")
        self.assertEqual(next(m for m in hwteam.read_team(self.profile) if m.slug == "ben").roles, {"plan", "qa"})
        self.assertEqual(self.session_status(sid), "running")
        self.assertEqual(self.listed()["teammates"][0]["open_steps"], [{"task": 21, "hat": "build"}])
        self.assertIn("no active teammate has the build role", self.team_command("pick", "T20", "build"))
        self.assertIn("Ben has no review role", self.team_command("pick", "T20", "review"))
        self.assertIn("roles", self.refusal("edit", "ben", "--roles", ""))

    def session_status(self, sid):
        return self.conn.execute("SELECT status FROM sessions WHERE id=?", (sid,)).fetchone()[0]

    def test_each_refused_edit_says_why_and_changes_nothing(self):
        self.teammate("maya")
        self.teammate("cara")
        self.teammate("ben", status="leaving")
        (self.team_dir / "bad.md").write_text("---\nname: Bad\nseniority: mid\n---\nHi\n")
        for words, args in (
            ("usage", ()),
            ("no teammate nobody", ("nobody", "--name", "Zed")),
            ("Maya is already on the team", ("cara", "--name", "maya")),
            ("Maya is already on the team", ("cara", "--name", "Maya!")),  # another handle for the same slug
            ("#rrggbb", ("cara", "--colour", "teal")),
            ("model", ("cara", "--model", "two words")),
            ("leaving", ("ben", "--name", "Benny")),
            ("roles", ("bad", "--name", "Badder")),
            ("one line", ("cara", "--seniority", "senior\nmodel: injected")),
            ("one line", ("cara", "--roles", "build\nname: Evil")),
        ):
            self.assertIn(words, self.refusal("edit", *args), args)

    def test_a_hand_made_colour_stays_until_the_edit_names_a_colour(self):
        self.teammate("maya", colour="chartreuse")
        self.team_command("edit", "maya", "--name", "Mia")
        self.assertEqual(self.header("maya")["colour"], "chartreuse")
        self.team_command("edit", "maya", "--colour", "#7a5af8")
        self.assertEqual(self.header("maya")["colour"], "#7a5af8")


class EditSkillsTests(HiringCase):
    """T508: the Settings page's Skills group writes a teammate's `skills:` line through `team edit --skills`."""

    def test_an_edit_writes_only_the_skills_line_and_clear_empties_it(self):
        self.teammate("maya", voice="You are warm.", skills="plan-change", seniority="senior")
        before = (self.team_dir / "maya.md").read_text()
        self.team_command("edit", "maya", "--skills", "plan-change,implement-change")
        after = (self.team_dir / "maya.md").read_text()
        self.assertEqual(after, before.replace("skills: plan-change\n", "skills: plan-change, implement-change\n"))
        self.assertEqual(self.listed()["teammates"][0]["skills"], ["plan-change", "implement-change"])
        self.team_command("edit", "maya", "--clear", "skills")
        self.assertNotIn("skills", self.header("maya"))
        self.assertEqual(self.listed()["teammates"][0]["skills"], [])

    def test_each_refused_skills_edit_says_why_and_changes_nothing(self):
        self.teammate("maya")
        self.teammate("ben", status="leaving")
        self.assertIn("skill Plan Change is not a skill name", self.refusal("edit", "maya", "--skills", "Plan Change"))
        self.assertIn("leaving", self.refusal("edit", "ben", "--skills", "plan-change"))
        self.assertIn("skills", self.refusal("edit", "maya", "--skills", "a", "--clear", "skills"))

    def test_an_edit_of_another_flag_keeps_the_skills_line(self):
        self.teammate("maya", skills="plan-change, implement-change")
        self.team_command("edit", "maya", "--name", "Mia", "--seniority", "senior")
        self.assertEqual(self.header("maya")["skills"], "plan-change, implement-change")

    def test_clear_still_refuses_a_key_that_is_not_one_it_takes(self):
        self.teammate("maya")
        self.assertIn("--clear takes", self.refusal("edit", "maya", "--clear", "colour"))


class RemoveTeammateTests(HiringCase):
    def test_an_idle_teammate_is_archived_with_their_memory_at_once(self):
        self.teammate("maya")
        self.teammate("ben")
        memory = self.memory("ben")
        card = (self.team_dir / "ben.md").read_bytes()
        self.team_command("remove", "ben")
        self.assertFalse((self.team_dir / "ben.md").exists())
        self.assertFalse((self.team_dir / "ben").exists())
        archive = self.team_dir / ".archive" / "ben"
        self.assertEqual(((archive / "ben.md").read_bytes(), (archive / "learnings.md").read_text()), (card, memory))
        listed = self.listed()
        self.assertEqual([m["slug"] for m in listed["teammates"]], ["maya"])
        self.assertEqual([f["slug"] for f in listed["former"]], ["ben"])
        self.assertIn("no teammate ben", self.team_command("pin", "T20", "build", "ben", code=1))

    def test_a_teammate_on_a_step_is_marked_leaving_and_not_moved(self):
        self.teammate("ben")
        self.open_session("ben", 21, "build")
        before = self.tree()
        said = self.team_command("remove", "ben")
        self.assertIn("after the build of T21", said)
        self.assertEqual(self.header("ben")["status"], "leaving")
        self.assertEqual({k: v for k, v in self.tree().items() if k != "ben.md"}, {k: v for k, v in before.items() if k != "ben.md"})
        [ben] = self.listed()["teammates"]
        self.assertEqual((ben["status"], ben["open_steps"]), ("leaving", [{"task": 21, "hat": "build"}]))

    def test_a_late_report_for_a_removed_teammate_makes_no_folder(self):
        self.teammate("ben")
        self.team_command("remove", "ben")
        hwteam.remember(self.profile, "ben", 21, 5, "keep the diff small", "2026-12-18")
        self.assertFalse((self.team_dir / "ben").exists())
        self.assertEqual(sorted(p.name for p in self.team_dir.iterdir()), [".archive"])

    def test_a_report_for_a_teammate_with_no_memory_folder_makes_none(self):
        """Passes today: `remember` writes only into a folder that exists, so a hand-made file with none gets none."""
        self.teammate("ben")
        (self.team_dir / "ben").rmdir()
        hwteam.remember(self.profile, "ben", 21, 5, "keep the diff small", "2026-12-18")
        self.assertFalse((self.team_dir / "ben").exists())

    def test_each_refused_removal_says_why_and_a_failed_move_changes_nothing(self):
        self.teammate("maya")
        self.memory("maya")
        self.teammate("ben", status="leaving")
        self.open_session("ben", 21, "build")  # still on a step: the removal is under way
        self.assertIn("no teammate nobody", self.refusal("remove", "nobody"))
        self.assertIn("already leaving", self.refusal("remove", "ben"))
        before = self.tree()
        with patch("os.replace", side_effect=OSError("disk gone")):
            self.assertIn("could not", self.team_command("remove", "maya", code=1))
        self.assertEqual(self.tree(), before)
        self.assertTrue((self.team_dir / "maya").is_dir())

    def test_a_move_that_fails_half_way_is_put_back(self):
        self.teammate("maya")
        self.memory("maya")
        before, real, calls = self.tree(), os.replace, []

        def second_fails(src, dst):
            calls.append(src)
            if len(calls) == 2:
                raise OSError("disk gone")
            return real(src, dst)

        with patch("os.replace", side_effect=second_fails):
            self.team_command("remove", "maya", code=1)
        self.assertEqual(self.tree(), before)
        self.assertTrue((self.team_dir / "maya").is_dir())

    def test_removing_the_last_teammate_leaves_a_valid_empty_team(self):
        self.teammate("maya")
        self.team_command("remove", "maya")
        self.assertEqual(self.listed()["teammates"], [])
        self.assertIn("former", self.listed())
        self.team_command("check")
        self.assertIn("no active teammate has the build role", self.team_command("pick", "T20", "build"))
        self.output.seek(0)
        self.output.truncate(0)
        with self.assertRaises(SystemExit):
            self.spawn("build")
        self.assertIn("no active teammate has the build role", self.output.getvalue())


class LeavingSweepTests(HiringCase):
    def test_a_leaving_teammate_is_archived_when_their_last_session_closes(self):
        self.teammate("ben")
        self.teammate("maya")
        first, second = self.open_session("ben", 21, "build"), self.open_session("ben", 22, "qa")
        other = self.open_session("maya", 23, "plan")
        self.team_command("remove", "ben")
        self.z.cmd_close([f"S{other}", "keep-worktree"])
        self.assertTrue((self.team_dir / "ben.md").is_file())  # closing another teammate's session archives nobody
        self.z.cmd_close([f"S{first}", "keep-worktree"])
        self.assertTrue((self.team_dir / "ben.md").is_file())  # one session is still open
        self.z.cmd_close([f"S{second}", "keep-worktree"])
        self.assertFalse((self.team_dir / "ben.md").exists())
        self.assertTrue((self.team_dir / ".archive" / "ben" / "ben.md").is_file())
        self.assertEqual([m["slug"] for m in self.listed()["teammates"]], ["maya"])

    def test_a_leaving_teammate_with_a_parked_step_is_not_archived(self):
        """T500: a step that waits on the user frees its teammate for new work, but it is still hers until it closes."""
        self.teammate("ben")
        self.teammate("maya")
        self.open_session("ben", 21, "build", "waiting_user")
        other = self.open_session("maya", 23, "plan")
        self.team_command("remove", "ben")
        self.z.cmd_close([f"S{other}", "keep-worktree"])  # runs the sweep
        self.assertTrue((self.team_dir / "ben.md").is_file())
        ben = next(m for m in self.listed()["teammates"] if m["slug"] == "ben")
        self.assertEqual(ben["open_steps"], [{"task": 21, "hat": "build"}])

    def test_closing_a_worker_session_creates_nothing_in_the_team_folder(self):
        self.settings()
        sid = self.open_session("nobody", 21, "build")
        self.conn.execute("UPDATE sessions SET teammate=NULL WHERE id=?", (sid,))
        self.conn.commit()
        self.z.cmd_close([f"S{sid}", "keep-worktree"])
        self.assertFalse(self.team_dir.exists())


class RehireTests(HiringCase):
    def test_a_rehired_teammate_returns_active_with_the_same_memory(self):
        self.teammate("iris", seniority="senior", voice="You are exact.")
        memory = self.memory("iris")
        self.team_command("remove", "iris")
        self.team_command("rehire", "iris")
        [iris] = hwteam.read_team(self.profile)
        self.assertEqual((iris.status, iris.seniority, iris.voice_card), ("active", "senior", "You are exact."))
        self.assertEqual((self.team_dir / "iris" / "learnings.md").read_text(), memory)
        listed = self.listed()
        self.assertEqual(([m["slug"] for m in listed["teammates"]], listed["former"]), (["iris"], []))
        self.assertFalse((self.team_dir / ".archive" / "iris").exists())

    def test_a_rehire_that_cannot_happen_says_why_and_changes_nothing(self):
        self.teammate("maya")
        self.teammate("iris")
        self.team_command("remove", "iris")
        self.assertIn("no former teammate zed", self.refusal("rehire", "zed"))
        self.assertIn("iris", self.refusal("rehire", "zed"))  # names the former teammates there are
        self.teammate("iris2", name="Iris")  # someone has the name now
        self.assertIn("Iris", self.refusal("rehire", "iris"))
        (self.team_dir / "iris2.md").unlink()
        self.teammate("iris")  # and the handle
        self.assertIn("already", self.refusal("rehire", "iris"))


class WriteSafetyTests(HiringCase):
    def test_a_failed_add_leaves_no_half_written_teammate(self):
        self.teammate("maya")
        before = self.tree()
        with patch("os.replace", side_effect=OSError("disk gone")):
            said = self.team_command("add", "--name", "Kai", "--colour", "#2f9e8f", "--seniority", "mid", "--roles", "all", code=1)
        self.assertIn("could not", said)
        self.assertEqual(self.tree(), before)
        self.assertEqual(sorted(p.name for p in self.team_dir.iterdir()), ["maya", "maya.md"])


class RosterListTests(HiringCase):
    def test_nothing_under_the_archive_is_a_teammate_or_a_problem(self):
        self.teammate("maya")
        archive = self.team_dir / ".archive" / "ben"
        archive.mkdir(parents=True)
        (archive / "ben.md").write_text("---\nname: Ben\nroles: all\n---\nHi\n")
        (self.team_dir / ".archive" / "junk.md").write_text("not a teammate")
        listed = self.listed()
        self.assertEqual(([m["slug"] for m in listed["teammates"]], listed["problems"]), (["maya"], []))
        self.assertIn("team ok: 1", self.team_command("check"))

    def test_the_list_names_the_roles_and_each_former_teammate(self):
        self.teammate("maya")
        self.teammate("iris", colour="#7a5af8", seniority="senior")
        self.team_command("remove", "iris")
        listed = self.listed()
        self.assertEqual(listed["roles"], list(emp.hat_names()))
        self.assertEqual(listed["former"], [{"slug": "iris", "name": "Iris", "colour": "#7a5af8", "seniority": "senior"}])
        self.assertIn("iris", self.team_command("list"))  # the text list gains a line only for a former teammate
        self.team_command("rehire", "iris")
        self.assertNotIn("former", self.team_command("list"))

    def test_a_list_of_nobody_opens_no_database(self):
        with patch.object(self.z, "db", side_effect=AssertionError("the database was opened")):
            self.assertEqual(self.listed()["teammates"], [])

    def test_last_active_is_true_only_when_removing_them_leaves_no_active_teammate(self):
        self.teammate("maya")
        self.teammate("ben", status="leaving")
        self.teammate("iris", status="paused")
        self.assertEqual({m["slug"]: m["last_active"] for m in self.listed()["teammates"]}, {"ben": False, "iris": False, "maya": True})
        self.teammate("ben", status="active")
        self.assertEqual({m["slug"]: m["last_active"] for m in self.listed()["teammates"]}, {"ben": False, "iris": False, "maya": False})

    def test_the_list_says_where_a_models_comes_from(self):
        self.teammate("ben")
        self.teammate("maya", model="claude-opus-5-5")
        self.teammate("cara", seniority="senior")
        self.level("mid", "claude-sonnet-5-5", "high")
        lines = {line.split("  ")[0]: line for line in self.team_command("list").splitlines()}
        self.assertIn("model claude-sonnet-5-5 (mid) · effort high (mid)", lines["ben"])
        self.assertIn("model claude-opus-5-5 · effort high (mid)", lines["maya"])
        self.assertIn("model default · effort default", lines["cara"])
        by = {m["slug"]: m for m in self.listed()["teammates"]}
        self.assertEqual((by["ben"]["model"], by["ben"]["level_model"], by["maya"]["model"]), (None, "claude-sonnet-5-5", "claude-opus-5-5"))
        self.assertEqual((by["cara"]["level_model"], by["cara"]["level_effort"]), (None, None))
