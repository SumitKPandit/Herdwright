"""The update page (docs/update.html) says how to move from version to version, and its steps work.

`MoveTests` installs a release with that release's own code in a throwaway home (tests/_e2e.py), types the commands the
page shows, read from the page itself, and uses Herdwright again. The stand-in for the original repository is a local
clone of this one's HEAD, tagged as the next release. `UpdatePageTests` holds the page to the landing page's rules
(tests/test_landing_page.py)."""

import html
import json
import os
import re
import shutil
import subprocess
import unittest
from unittest import mock

import test_landing_page as landing
from _e2e import World, free_port
from test_landing_page import OUTSIDE, SITE, SITE_URL, Page
from test_readme_claims import HOME

PAGE = SITE / "update.html"
RELEASES = {  # by commit, so a clone without tags runs the same tests
    "v0.1.0": "24ec4c9b22f84d72f8ee7100ad7845fc8dc49ed9",
    "v0.2.0": "d532371624a6b36e4e6e0d0b7310928840b78bc3",
}
NEXT = re.search(r"<h2>(v[\d.]+)", PAGE.read_text())[1] if PAGE.is_file() else ""  # the newest entry: the page alone holds the number
SHELL = shutil.which("zsh") or "/bin/sh"  # zsh is what a Mac's Terminal runs
STEPS = ("copy", "get", "database")  # typed in this order between closing Herdwright and opening it again


def commands():
    """{name: text} of every block the page offers to copy, as the clipboard gets it."""
    found = re.findall(r'<div class="command" data-command="([\w-]+)">\s*<code>(.*?)</code>', PAGE.read_text(), re.S)
    return {name: html.unescape(re.sub(r"<[^>]+>", "", text)).strip() for name, text in found}


class Install(World):
    """A release cloned to ~/herdwright of a throwaway home, its profile inside it, as its README says."""

    def __init__(self, case, release, runtime):
        super().__init__(case, runtime)
        self.release, self.home = release, self.root / "home"
        self.folder, self.upstream = self.home / "herdwright", self.root / "upstream.git"
        self.profile = self.folder / "profile"
        self.git("clone", "-q", "--bare", str(HOME), str(self.upstream), cwd=self.root)
        # as GitHub's merge button leaves it: the old release's merge gate looks at a merge commit that arrives on `main`
        merge = ("commit-tree", "-p", RELEASES[release], "-p", "HEAD", "-m", "Merge the next release", "HEAD^{tree}")
        self.new = self.git(*merge, cwd=self.upstream).stdout.strip()
        for tag in self.git("tag", cwd=self.upstream).stdout.split():
            self.git("tag", "-d", tag, cwd=self.upstream)
        self.publish(release, RELEASES[release])
        self.git("clone", "-q", "-b", "main", str(self.upstream), str(self.folder), cwd=self.root)
        self.types(f"bin/hw-setup --runtime {runtime} && bin/hw first-run sam")
        settings = self.profile / "config" / "settings.json"
        settings.write_text(json.dumps(json.loads(settings.read_text()) | {"board_port": free_port()}))
        self.types("git add -A profile && git commit -q -m 'none | Set the board port'")

    def publish(self, tag, commit):
        self.git("update-ref", "refs/heads/main", commit, cwd=self.upstream)
        self.git("symbolic-ref", "HEAD", "refs/heads/main", cwd=self.upstream)
        self.git("tag", tag, commit, cwd=self.upstream)

    def env(self, coordinator=None):
        env = super().env(coordinator)
        env.pop("HW_PROFILE_DIR")  # the profile is found beside the code, as on a user's machine
        return env | {"PATH": f"{self.root / 'home' / '.local' / 'bin'}{os.pathsep}{env['PATH']}"}  # first: never the machine's own `herdwright`

    def types(self, command, check=True, coordinator=None, cwd=None):
        """Run what someone types in a plain terminal, or (`coordinator`) what Herdwright runs for them."""
        r = subprocess.run(
            [SHELL, "-c", command],
            cwd=cwd or self.folder,
            env=self.env(coordinator or {"PLAIN_TERMINAL": "1"}),
            capture_output=True,
            text=True,
            stdin=subprocess.DEVNULL,
            timeout=60,
        )
        if check:
            self.case.assertEqual(r.returncode, 0, f"{command}\n{r.stdout}{r.stderr}")
        return r

    def asks(self, command):
        return self.types(command, coordinator=self.me).stdout

    def version(self):
        return self.types(commands()["version"], cwd=self.home).stdout.strip()


class InstallCase(unittest.TestCase):
    RELEASE, RUNTIME = "v0.1.0", "claude"

    def setUp(self):
        self.i = Install(self, self.RELEASE, self.RUNTIME)
        for command in (
            "bin/hw start",
            "bin/hw task add 'title=Add the digest' token_cap=50M",
            "bin/hw q add 1 'Which day?'",
            "bin/hw q answer 1 'The day before.'",
            "bin/hw q add 1 'Still open?'",
            "bin/hw log 1 'Started on it.'",
            "bin/hw name --set Maple",
            "bin/hw configure --max-sessions 3",
        ):
            self.i.asks(command)
        with (self.i.profile / "lessons.md").open("a") as lessons:
            lessons.write("- Ask before adding a dependency.\n")
        self.i.publish(NEXT, self.i.new)

    def close(self, save=True):
        """What the page has you tell Herdwright before you close it: save the profile, then the command it names."""
        self.assertIn("bin/hw lock release", commands()["close"])
        if save:
            self.i.asks("git add -A profile && git commit -q --allow-empty -m 'none | Save the profile'")
        self.i.asks("bin/hw lock release")

    def move(self, save=True):
        self.close(save)
        for step in STEPS:
            self.i.types(commands()[step])

    def data_is_there(self):
        self.i.asks("bin/hw start")
        task = self.i.asks("bin/hw task show T1")
        for kept in ("Add the digest", "Which day?", "The day before.", "Still open?", "Started on it."):
            self.assertIn(kept, task)
        self.assertIn("Q2", self.i.asks("bin/hw q list"))
        self.assertIn("Maple", self.i.asks("bin/hw name"))
        self.assertIn("3 open", self.i.asks("bin/hw configure"))
        self.assertIn("Ask before adding a dependency.", (self.i.profile / "lessons.md").read_text())


class MoveTests(InstallCase):
    def test_the_pages_steps_move_an_install_and_keep_its_data(self):
        self.assertEqual(self.i.version(), self.RELEASE)
        self.move()
        self.assertEqual(self.i.version(), NEXT)
        self.data_is_there()
        self.i.asks("bin/hw task add 'title=After the move'")
        self.assertEqual(self.i.types("git ls-files profile/db").stdout, "", "the task database left git")
        self.assertNotIn("profile/db", self.i.types("git status --short").stdout)
        self.i.types(commands()["open"], cwd=self.i.home)

    def test_the_pages_way_back_restores_the_release_and_its_data(self):
        self.move()
        self.i.asks("bin/hw start && bin/hw task add 'title=After the move'")
        self.close()
        self.i.types(commands()["back"])
        self.assertEqual(self.i.version(), self.RELEASE)
        self.data_is_there()
        self.assertIn("board: http", self.i.asks("bin/hw start"), "the old board replaces the new one")
        self.assertNotIn("After the move", self.i.asks("bin/hw task list --all"))
        self.assertTrue((self.i.home / "herdwright-profile-after" / "profile" / "db" / "hw.db").is_file(), "what was done since is kept")

    def test_the_way_back_keeps_edits_that_were_not_committed(self):
        before, after = self.i.folder / "LICENSE", self.i.folder / "manual.md"
        with before.open("a") as file:
            file.write("Edited before the update\n")
        self.move()
        with after.open("a") as file:
            file.write("Edited after the update\n")
        self.i.asks("bin/hw start")
        in_the_way = self.i.folder / "docs/herd.js"  # the old version has a file of this name and would write over it
        in_the_way.write_text("A new file\n")
        self.close()
        self.i.types(commands()["back"])
        self.assertEqual(self.i.version(), self.RELEASE)
        self.data_is_there()
        self.assertIn("after-update", self.i.types("git stash list").stdout)
        kept = self.i.types("git stash show -p stash@{0}").stdout
        self.assertIn("+Edited before the update", kept)
        self.assertIn("+Edited after the update", kept)
        self.assertEqual(self.i.types("git show 'stash@{0}^3:docs/herd.js'").stdout, "A new file\n")
        in_the_way.unlink()  # the old version's own file of that name
        self.i.types("git stash pop")
        self.assertIn("Edited before the update", before.read_text())
        self.assertIn("Edited after the update", after.read_text())
        self.assertEqual(in_the_way.read_text(), "A new file\n")


class MoveFromSecondReleaseTests(MoveTests):
    RELEASE, RUNTIME = "v0.2.0", "opencode"


class StoppedStepTests(InstallCase):
    def test_the_steps_work_when_the_database_was_never_saved_in_git(self):
        self.move(save=False)
        self.data_is_there()

    def test_a_main_with_commits_of_its_own_stops_the_update_until_they_are_kept_on_a_branch(self):
        self.close()
        self.i.types('git update-ref refs/heads/main "$(git commit-tree -p main -m Mine main^{tree})"')
        self.i.types(commands()["copy"])
        refused = self.i.types(commands()["get"], check=False)
        self.assertNotEqual(refused.returncode, 0)
        self.assertIn("[rejected]", refused.stderr)
        self.assertEqual(self.i.version(), self.RELEASE, "nothing changed")
        self.i.types(commands()["own-main"])
        self.i.types(commands()["get"])
        self.assertEqual(self.i.version(), NEXT)
        self.assertIn("Mine", self.i.types("git log -1 --format=%s main-before-update").stdout)

    def test_a_conflict_is_undone_as_the_page_says(self):
        self.close()
        (self.i.folder / "README.md").write_text("Mine\n")
        self.i.types("git commit -q -am 'none | Change the readme' && git branch mine")
        self.i.types(commands()["copy"])
        stopped = self.i.types(commands()["get"], check=False)
        self.assertIn("CONFLICT", stopped.stdout)
        self.i.types(commands()["conflict"])
        self.assertEqual(self.i.types("git diff mine").stdout.count("README.md"), 0)
        self.assertEqual(self.i.version(), self.RELEASE)

    def test_the_copy_of_an_earlier_update_stops_the_next_until_it_is_removed(self):
        self.move()
        again = self.i.types(commands()["copy"], check=False)
        self.assertNotEqual(again.returncode, 0)
        self.assertIn("already exists", again.stderr)
        self.i.types(commands()["old-copy"])
        self.assertFalse((self.i.home / "herdwright-profile-before").exists())
        self.i.types(commands()["copy"])

    def test_an_edit_that_was_not_committed_stops_the_merge_until_it_is_committed(self):
        with (self.i.folder / "CONTRIBUTING.md").open("a") as file:
            file.write("Mine\n")
        self.close()
        self.i.types(commands()["copy"])
        stopped = self.i.types(commands()["get"], check=False)
        self.assertNotEqual(stopped.returncode, 0)
        self.assertIn("Your local changes to the following files would be overwritten by merge", stopped.stderr)
        self.assertEqual(self.i.version(), self.RELEASE)
        self.i.types(commands()["own-edits"])
        again = self.i.types(commands()["get"], check=False)
        self.assertNotIn("would be overwritten", again.stderr)
        self.assertIn("Mine", self.i.types("git show before-update:CONTRIBUTING.md").stdout, "the way back has the edit too")

    def test_a_second_way_back_stops_until_the_first_ones_copy_is_moved_aside(self):
        after = self.i.home / "herdwright-profile-after"
        self.move()
        self.i.asks("bin/hw start && bin/hw task add 'title=After the first move'")
        self.close()
        self.i.types(commands()["back"])
        self.i.types(commands()["old-copy"])
        self.i.asks("bin/hw start")
        self.move()
        self.i.asks("bin/hw start")
        self.close()
        for left in ("both", "only the folder"):
            with self.subTest(left):
                stopped = self.i.types(commands()["back"], check=False)
                self.assertNotEqual(stopped.returncode, 0)
                self.assertRegex(stopped.stderr, "herdwright-profile-after.*exists|after-update.*exists")
                self.assertEqual(self.i.version(), NEXT, "nothing changed")
                self.assertTrue((self.i.profile / "db" / "hw.db").is_file())
                self.assertEqual([p.name for p in after.iterdir()], ["profile"], "one profile is never put inside another")
            if left == "both":
                self.i.types("git branch -m after-update by-hand")
        self.i.types("git branch -m by-hand after-update")
        self.i.types(commands()["old-after"])
        self.i.types(commands()["back"])
        self.assertEqual(self.i.version(), self.RELEASE)
        self.data_is_there()
        self.assertTrue((after / "profile" / "db" / "hw.db").is_file())
        kept = [p for p in self.i.home.glob("herdwright-profile-after-*") if (p / "profile" / "db" / "hw.db").is_file()]
        self.assertEqual(len(kept), 1, "the first way back's copy is still there")

    def test_the_commands_run_the_throwaway_installs_herdwright_and_no_other(self):
        elsewhere = self.i.root / "elsewhere"
        elsewhere.mkdir()
        (elsewhere / "herdwright").write_text(f"#!/bin/sh\ntouch {elsewhere}/ran\n")
        (elsewhere / "herdwright").chmod(0o755)
        self.move()
        with mock.patch.dict(os.environ, {"PATH": f"{elsewhere}{os.pathsep}{os.environ['PATH']}"}):
            self.i.types(commands()["open"], cwd=self.i.home)
        self.assertFalse((elsewhere / "ran").exists())


class UpdatePageTests(unittest.TestCase):
    @property
    def page(self):
        return Page(PAGE.read_text())

    def test_every_claim_is_backed_by_a_test_that_exists(self):
        self.assertEqual(landing.problems(PAGE.read_text()), [])

    def test_the_commands_the_page_calls_gone_were_in_the_releases_and_are_gone(self):
        gone = re.search(r'<ul data-changes="gone">(.*?)</ul>', PAGE.read_text(), re.S)[1]
        names = re.findall(r"<code>bin/(\S+) (\S+)</code>", gone)
        self.assertTrue(names)
        for program, command in names:
            self.assertNotRegex((HOME / "bin" / program).read_text(), rf'"{command}"')
            for release, commit in RELEASES.items():
                with self.subTest(command, release=release):
                    old = subprocess.run(["git", "show", f"{commit}:bin/{program}"], cwd=HOME, capture_output=True, text=True)
                    self.assertRegex(old.stdout, rf'"{command}"')

    def test_there_is_a_command_for_each_step(self):
        self.assertEqual(
            list(commands()), ["version", "close", "copy", "get", "database", "open", "own-main", "own-edits", "conflict", "old-copy", "old-after", "back"]
        )

    def test_every_new_default_is_named_with_its_off_switch(self):
        different = re.search(r'<ul data-changes="different">(.*?)</ul>', PAGE.read_text(), re.S)[1]
        for switch in ("auto-plan-approval", "auto-merge", "core-sync-after-merge"):
            self.assertIn(f"<code>bin/hw configure --{switch} off</code", different)

    def test_the_version_number_of_the_next_release_stands_once(self):
        self.assertEqual(PAGE.read_text().count(NEXT), 1)

    def test_it_loads_nothing_from_another_site_and_its_files_exist(self):
        page = self.page
        loaded = [
            (PAGE, attrs[key])
            for tag, attrs, _, _ in page.elements
            for key in ("src", "href")
            if key in attrs and (key == "src" or (tag == "link" and attrs.get("rel") != "canonical"))
        ]
        sheets = landing.css_files(page)
        loaded += [(file, ref) for file, css in sheets for ref in landing.CSS_URL.findall(css) + landing.CSS_IMPORT.findall(css)]
        self.assertEqual([ref for _, ref in loaded if OUTSIDE.match(ref)], [])
        links = [(PAGE, attrs["href"]) for tag, attrs, _, _ in page.elements if tag == "a"]
        ids = {attrs.get("id") for _, attrs, _, _ in page.elements}
        for file, ref in loaded + links:
            if OUTSIDE.match(ref):
                continue
            name, _, fragment = ref.partition("#")
            with self.subTest(ref):
                self.assertTrue(not name or (file.parent / name).is_file())
                self.assertTrue(name or fragment in ids)

    def test_it_has_the_structure_a_screen_reader_needs(self):
        tags = [tag for tag, _, _, _ in self.page.elements]
        self.assertEqual(tags.count("h1"), 1)
        levels = [int(tag[1]) for tag in tags if re.fullmatch(r"h[1-6]", tag)]
        self.assertEqual([b for a, b in zip(levels, levels[1:]) if b > a + 1], [], "heading levels never skip")
        self.assertNotIn("canvas", tags, "no scene on this page")

    def test_on_a_phone_the_header_wraps_and_a_late_font_moves_nothing(self):
        rule = landing.LandingPageTests().rule
        self.assertIn("flex-wrap: wrap", rule(".top"), "with large text the link goes below the name")
        phone = (SITE / "update.css").read_text().split("@media (max-width: 43.7rem)")[-1]
        self.assertRegex(phone, r"\.find h1 {\s*max-width: 7em", "three lines in the page's font and in its stand-in")

    def test_it_uses_the_sites_own_icons(self):
        self.assertNotIn(None, landing.LandingPageTests().icons(PAGE.read_text()))

    def test_it_says_little(self):
        texts = [b["text"] for b in self.page.blocks if "Copy" not in b["text"].split()]  # a step holds blocks of its own
        long = [text for text in texts if len(text.split()) > landing.PARAGRAPH_WORDS]
        self.assertEqual(long, [])

    def test_everyone_who_has_herdwright_finds_it(self):
        links = [attrs.get("href") for tag, attrs, _, _ in Page((SITE / "index.html").read_text()).elements if tag == "a"]
        self.assertIn("update.html", links)
        self.assertIn(f"<loc>{SITE_URL}update.html</loc>", (SITE / "sitemap.xml").read_text())
        self.assertIn(f"{SITE_URL}update.html", (HOME / "README.md").read_text())
        reference = (HOME / "docs" / "reference.md").read_text()
        self.assertIn(f"({SITE_URL}update.html)", reference[reference.index("## Upgrading") :][:600])
        self.assertIn(f"{landing.REFERENCE}#upgrading", PAGE.read_text())

    def test_the_steps_are_written_in_one_place(self):
        for command in ("git branch -f main origin/main", "git rm -r --cached --quiet profile/db"):
            self.assertNotIn(command, (HOME / "docs" / "reference.md").read_text())


if __name__ == "__main__":
    unittest.main()
