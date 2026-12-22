"""Herdwright is used from a terminal and the browser board (T525): the desktop app is gone, with everything that existed
only for it, and an app user is told what to do instead. The names of what was removed are kept here."""

import re
import subprocess
import tempfile
import unittest
from pathlib import Path

from _e2e import World

HOME = Path(__file__).resolve().parents[1]
APP_VARIABLE = "HW_DESKTOP_APP"  # the app set it on its coordinator
MENTIONS = r"desktop[- ]app|Herdwright\.app|HW_DESKTOP_APP|npm --prefix app|test_app\b|coordinator --serve|app-(board|chat)"


def git(*args, cwd=HOME):
    r = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
    assert r.returncode in (0, 1), r.stderr  # 1: `grep` found nothing
    return r.stdout.splitlines()


def mentions(home=HOME):
    """The tracked files that name what was removed. `profile/` is the user's own notes, which some checkouts track."""
    return git("grep", "-I", "-l", "-i", "-E", MENTIONS, "--", ".", ":!ai-workspace/changes", ":!profile", cwd=home)


def upgrade_note(title="The desktop app is gone"):
    """The bullet of docs/reference.md "Upgrading" that starts with `title`, or "" when there is none."""
    upgrading = (HOME / "docs" / "reference.md").read_text().split("\n## Upgrading\n", 1)[1].split("\n## ", 1)[0]
    found = re.search(rf"(?ms)^- \*\*{title}.*?(?=^- \*\*|\Z)", upgrading)
    return found[0] if found else ""


class NoDesktopApp(unittest.TestCase):
    def test_the_repository_ships_no_app(self):
        self.assertEqual(git("ls-files", "app"), [])
        self.assertEqual(sorted(mentions()), ["docs/reference.md", "tests/test_terminal_only.py"])
        rest = (HOME / "docs" / "reference.md").read_text().replace(upgrade_note(), "")
        self.assertEqual([line for line in rest.splitlines() if re.search(MENTIONS, line, re.I)], [], "only the upgrade note names it")

    def test_a_tracked_profile_is_not_searched(self):
        with tempfile.TemporaryDirectory() as home:
            note = Path(home, "profile", "briefs", "T1.md")
            note.parent.mkdir(parents=True)
            note.write_text("the desktop app\n")
            git("init", "-q", cwd=home)
            git("add", "-A", cwd=home)
            self.assertEqual(mentions(home), [])

    def test_an_app_user_learns_what_to_do_instead(self):
        note = " ".join(upgrade_note().split())
        for part in ("Herdwright.app", "quit", "delete", "`bin/hw-setup`", "`herdr`", "`claude`", "`bin/hw coordinator`"):
            self.assertIn(part, note)


class NoTeamMode(unittest.TestCase):
    """T522: there is no team, team chat, level or teammate to ask for."""

    def test_the_team_and_chat_commands_are_unknown_and_nothing_names_them(self):
        world = World(self)
        world.start()
        world.task()
        for args in (("team", "list"), ("chat", "show", "1")):
            r = world.hw(*args, check=False)
            self.assertEqual(r.returncode, 2, f"{args}: {r.stdout}{r.stderr}")
            self.assertIn("Commands\n  task add", r.stdout, args)
        for args in (("help",), ("start",), ("configure",)):
            out = world.hw(*args).stdout.replace(str(HOME), "")  # a checkout's folder name may hold any word
            self.assertEqual(re.findall(r"(?i)\bteam\w*|--level|\bpin\b|\bchat\b|^level .*", out, re.M), [], args)

    def test_a_team_user_learns_what_runs_now_and_how_to_keep_the_notes(self):
        note = " ".join(upgrade_note("Teammates and levels are gone").split())
        for part in (
            "`steps.<step>`",
            "`config/claude.json`",
            "`config/opencode.json`",
            "`team/*/learnings.md`",
            "`team/*/learnings.folding`",
            "with none set there is no limit (`bin/hw configure --max-sessions <n>`)",
            "`team/.archive/`",
            "`knowledge/repos/<repo>.md`",
        ):
            self.assertIn(part, note)


class TheAppsInterfaces(unittest.TestCase):
    def files(self, world):
        return {p: p.read_bytes() for p in world.profile.rglob("*") if p.is_file()}

    def test_the_apps_program_interfaces_are_refused(self):
        world = World(self)
        world.start()
        world.task()
        before = self.files(world)
        for args, usage in (
            (("configure", "--json"), "hw: usage: hw configure "),
            (("coordinator", "--serve"), "hw: usage: hw coordinator\n"),
        ):
            r = world.hw(*args, check=False)
            self.assertEqual((r.returncode, r.stdout), (1, ""), f"{args}: {r.stderr}")
            self.assertIn(usage, r.stderr, args)
        for args in (("compaction-level",), ("runner", "start"), ("team", "list", "--json")):  # no such command: hw's help, as for any other
            r = world.hw(*args, check=False)
            self.assertEqual(r.returncode, 2, f"{args}: {r.stdout}{r.stderr}")
            self.assertIn("Commands\n  task add", r.stdout, args)
            self.assertNotIn(" ".join(args), r.stdout, args)
        self.assertEqual(self.files(world), before)


if __name__ == "__main__":
    unittest.main()
