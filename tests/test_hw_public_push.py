"""hw-public-push: a push to a remote the profile marks public is refused when what it adds names a deny-listed term.

Each test builds a throwaway repo with a bare remote `public` (its URL matches the profile's `guard.public_remotes`)
and a bare remote `private` (it does not), and a profile with the deny-list. Terms are invented."""

import json
import subprocess
import tempfile
import unittest
from pathlib import Path

import _load  # noqa: F401 (puts bin/lib on the path)
import hwpublic
from _e2e import clean_env

HOME = Path(__file__).resolve().parents[1]
TOOL = str(HOME / "bin" / "hw-public-push")
LIST = "# terms that never go public\n\nacme\nre:repo-[a-z]\n"


class Repo(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.profile = self.root / "profile"
        (self.profile / "config").mkdir(parents=True)
        self.settings({"guard": {"public_remotes": ["*/public.git"]}})
        self.deny_list(LIST)
        self.env = clean_env(self.root / "home", HW_PROFILE_DIR=str(self.profile))
        self.repo = self.root / "repo"
        self.repo.mkdir()
        self.git("init", "-q", "-b", "main")
        for name in ("public", "private"):
            self.git("init", "-q", "--bare", str(self.root / f"{name}.git"))
            self.git("remote", "add", name, str(self.root / f"{name}.git"))
        self.commit("Start", "README.md", "hello\n")

    def settings(self, data):
        (self.profile / "config" / "settings.json").write_text(json.dumps(data))

    def deny_list(self, text):
        (self.profile / "config" / "public-deny-list.txt").write_text(text)

    def git(self, *args, **env):
        r = subprocess.run(["git", *args], cwd=self.repo, env=self.env | env, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, f"git {' '.join(args)}\n{r.stdout}{r.stderr}")
        return r.stdout.strip()

    def commit(self, message, path="file.txt", text="plain\n", **env):
        (self.repo / path).write_text(text)
        self.git("add", "-A")
        self.git("commit", "-q", "-m", message, **env)
        return self.git("rev-parse", "HEAD")

    def check(self, remote="public", *ref):
        return subprocess.run([TOOL, "check", remote, *ref], cwd=self.repo, env=self.env, capture_output=True, text=True)

    def assert_refused(self, r, *expected):
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        for text in expected:
            self.assertIn(text, r.stderr)


class Check(Repo):
    def test_a_term_in_an_added_line_is_refused_with_commit_file_line_and_term(self):
        sha = self.commit("Add notes", "notes.txt", "one\ntwo\nmade for ACME\n")
        self.assert_refused(self.check(), f"{sha[:9]} notes.txt:3: matches 'acme'")

    def test_a_file_that_is_not_utf8_is_still_scanned(self):
        (self.repo / "logo.bin").write_bytes(b"\x89 made for acme\n")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "Add a logo")
        sha = self.git("rev-parse", "HEAD")
        self.assert_refused(self.check(), f"{sha[:9]} logo.bin:1: matches 'acme'")

    def test_a_term_in_a_commit_message_is_refused(self):
        sha = self.commit("Port the repo-x helper")
        self.assert_refused(self.check(), f"{sha[:9]} message: matches 're:repo-[a-z]'")

    def test_a_term_in_the_author_or_committer_is_refused(self):
        sha = self.commit("Add a file", GIT_AUTHOR_EMAIL="dev@acme.example")
        self.assert_refused(self.check(), f"{sha[:9]} author: matches 'acme'")
        self.git("commit", "-q", "--amend", "--no-edit", "--reset-author", GIT_COMMITTER_NAME="Acme Bot")
        sha = self.git("rev-parse", "HEAD")
        r = self.check()
        self.assert_refused(r, f"{sha[:9]} committer: matches 'acme'")
        self.assertNotIn(f"{sha[:9]} author:", r.stderr)

    def test_a_term_in_the_path_of_a_new_empty_or_binary_file_is_refused(self):
        # git writes no `+++ b/<path>` line for these, so the path comes from the `diff --git` header
        (self.repo / "acme notes").mkdir()
        (self.repo / "acme notes" / ".keep").write_text("")
        (self.repo / "logo-acme.bin").write_bytes(b"\x00\x01binary\x00")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "Add placeholders")
        sha = self.git("rev-parse", "HEAD")[:9]
        self.assert_refused(self.check(), f"{sha} path acme notes/.keep: matches 'acme'", f"{sha} path logo-acme.bin: matches 'acme'")

    def test_only_commits_the_remote_does_not_have_are_scanned(self):
        self.commit("Add notes", "notes.txt", "acme\n")
        self.git("push", "-q", "--no-verify", "public", "main")  # already public: not this push's business
        self.commit("Plain work", "work.txt")
        self.assertEqual(self.check().returncode, 0, self.check().stderr)
        self.git("checkout", "-q", "-b", "topic")  # a new branch: what any ref of the remote has is not scanned
        self.commit("More plain work", "more.txt")
        self.assertEqual(self.check("public", "topic").returncode, 0)
        sha = self.commit("Removing acme leftovers", "more.txt", "gone\n")
        self.assert_refused(self.check("public", "topic"), f"{sha[:9]} message: matches 'acme'")
        self.assertNotIn("notes.txt", self.check("public", "topic").stderr)

    def test_a_clean_push_passes(self):
        self.commit("Add a feature", "feature.txt", "feature for example.com\n")
        r = self.check()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stderr, "")

    def test_a_remote_that_is_not_public_is_not_scanned(self):
        self.commit("Add notes", "notes.txt", "acme\n")
        r = self.check("private")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("not public", r.stdout)
        self.settings({})  # no public remotes at all: nothing is public, and no list is needed
        self.deny_list("")
        self.assertEqual(self.check().returncode, 0)

    def test_a_missing_or_empty_list_refuses_a_public_push(self):
        self.deny_list("# nothing yet\n\n")
        self.assert_refused(self.check(), "public-deny-list.txt", "no terms")
        (self.profile / "config" / "public-deny-list.txt").unlink()
        self.assert_refused(self.check(), "public-deny-list.txt", "missing")
        self.assertEqual(self.check("private").returncode, 0)

    def test_an_invalid_regex_refuses_and_names_its_line_only(self):
        self.deny_list("acme\nre:(secret-word\n")
        r = self.check()
        self.assert_refused(r, "public-deny-list.txt line 2")
        self.assertNotIn("secret-word", r.stderr)


class DenyList(unittest.TestCase):
    def test_terms_are_case_insensitive_and_re_lines_are_regexes(self):
        terms = hwpublic.parse_deny_list("# comment\n\n  Acme  \nc++\nre:repo-\\d+\n")
        self.assertEqual([t.label for t in terms], ["Acme", "c++", "re:repo-\\d+"])
        found = lambda text: [t.label for t in terms if t.pattern.search(text)]
        self.assertEqual(found("made by ACME"), ["Acme"])
        self.assertEqual(found("written in C++"), ["c++"])  # a plain term is literal, not a regex
        self.assertEqual(found("see REPO-12"), ["re:repo-\\d+"])
        self.assertEqual(found("comment repo-x"), [])


if __name__ == "__main__":
    unittest.main()
