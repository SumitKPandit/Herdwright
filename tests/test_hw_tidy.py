"""`bin/hw tidy`: proposals to drop duplicate lines, lines code enforces and stale "as of" facts from the profile's
lessons and knowledge files, applied only when named (T352). Every file here is made-up text."""
import contextlib
import io
import os
import re
import tempfile
import types
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

import _load  # noqa: F401  (drops a worker session's HW_* variables; puts bin/lib on sys.path)

HOME = Path(__file__).resolve().parents[1]
TODAY = date(2026, 12, 11)
LONG = "Always ask the owner before deleting a shared folder"  # 9 words: a long line
OTHER = "Keep every release note short and written for customers"
ITEM = re.compile(r"^(\d+)\. (\w+) · (\S+)", re.M)
DROPS = re.compile(r"^   - (\S+:\d+) ", re.M)


class TidyTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.profile, self.home = root / "profile", root / "home"
        self.profile.mkdir()
        self.z = types.ModuleType("hw")
        self.z.__file__ = str(HOME / "bin/hw")
        with patch.dict(os.environ, {"HW_PROFILE_DIR": str(self.profile)}):
            exec(compile((HOME / "bin/hw").read_text(), self.z.__file__, "exec"), self.z.__dict__)
        self.z.HW_HOME = self.home
        self.write_home("manual.md", "# Manual\n\nRead the brief first.\n")
        self.write_home("bin/hw-x", "#!/bin/sh\n")
        self.write_home("tests/test_rules.py", "class T:\n    def test_some_rule(self):\n        pass\n")
        self.write("profile.md", "# Profile\n")
        self.write("lessons.md", "# Lessons\n")
        self.enterContext(patch.object(self.z, "holds_lock", return_value=True))

    def write_home(self, name, text):
        (self.home / name).parent.mkdir(parents=True, exist_ok=True)
        (self.home / name).write_text(text)

    def write(self, name, text):
        (self.profile / name).parent.mkdir(parents=True, exist_ok=True)
        (self.profile / name).write_text(text)

    def read(self, name):
        return (self.profile / name).read_text()

    def tidy(self, *args):
        """(output, exit code) of `bin/hw tidy <args>` on TODAY."""
        out = io.StringIO()
        code = 0
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            try:
                self.z.cmd_tidy(list(args), today=TODAY)
            except SystemExit as e:
                code = e.code
        return out.getvalue(), code

    def items(self, out):
        """[(kind, file, [file:line dropped, ...])] in the order printed."""
        heads = list(ITEM.finditer(out))
        ends = [h.start() for h in heads[1:]] + [len(out)]
        return [(h[2], h[3], DROPS.findall(out[h.start():end])) for h, end in zip(heads, ends)]

    def snapshot(self):
        return {p: p.read_bytes() for p in self.profile.rglob("*") if p.is_file() and ".cache" not in p.parts}

    # Story: list what could be pruned

    def test_a_line_repeated_in_two_profile_files_is_proposed_once_keeping_the_first(self):
        self.write("profile.md", f"# Profile\n\n- {LONG}\n")
        self.write("lessons.md", f"# Lessons\n\n- **{LONG.upper()}**   \n")
        out, code = self.tidy()
        self.assertEqual(code, 0)
        self.assertEqual(self.items(out), [("duplicate", "lessons.md", ["lessons.md:3"])])
        self.assertIn("profile.md:3", out)

    def test_lines_sharing_most_of_their_words_are_duplicates_and_others_are_not(self):
        near = "Always ask the owner before deleting any shared folder"  # 8 of 10 distinct words shared: 0.8
        far = "Always ask the team lead before you rename a folder"  # 6 of 13 against LONG: 0.46
        self.write("knowledge/a.md", f"- {LONG}\n- {near}\n- {far}\n")
        out, _ = self.tidy()
        self.assertEqual(self.items(out), [("duplicate", "knowledge/a.md", ["knowledge/a.md:2"])])

    def test_a_profile_line_that_repeats_the_manual_is_proposed_and_the_manual_is_never_changed(self):
        self.write_home("manual.md", f"# Manual\n\n{LONG}\n")
        self.write("lessons.md", f"# Lessons\n\n- {LONG}\n")
        out, _ = self.tidy()
        self.assertEqual(self.items(out), [("duplicate", "lessons.md", ["lessons.md:3"])])
        self.assertIn("manual.md:3", out)
        self.assertNotIn("manual.md", [f for _, f, _ in self.items(out)])

    def test_the_always_loaded_copy_is_kept_over_its_knowledge_copy(self):
        self.write("knowledge/a.md", f"- {LONG}\n")
        self.write("lessons.md", f"# Lessons\n- {LONG}\n")
        out, _ = self.tidy()
        self.assertEqual(self.items(out), [("duplicate", "knowledge/a.md", ["knowledge/a.md:1"])])

    def test_short_lines_headings_and_code_blocks_are_not_duplicates(self):
        five = "Ask before deleting shared folders"
        self.write("knowledge/a.md", f"- {five}\n- {five}\n## {LONG}\n## {LONG}\n```\n{OTHER}\n{OTHER}\n```\n")
        out, _ = self.tidy()
        self.assertEqual(self.items(out), [])

    def test_a_line_citing_herdwright_code_that_exists_is_proposed_as_enforced(self):
        self.write("lessons.md", "# Lessons\n- Refuse a merge without review: `bin/hw-x` checks it.\n"
                                 "- Every worker plan names its tests (test_some_rule).\n")
        out, _ = self.tidy()
        self.assertEqual(self.items(out), [("enforced", "lessons.md", ["lessons.md:2"]),
                                           ("enforced", "lessons.md", ["lessons.md:3"])])
        self.assertIn("bin/hw-x", out.split("2. enforced")[0])
        self.assertIn("test_some_rule", out.split("2. enforced")[1])

    def test_a_line_citing_code_that_is_not_in_herdwright_is_not_proposed(self):
        self.write("knowledge/repos/app.md", "- Start the app with `bin/rails server` on port 3000.\n")
        self.write("lessons.md", "# Lessons\n- A rule that test_gone once checked.\n")
        out, _ = self.tidy()
        self.assertEqual(self.items(out), [])

    def test_an_as_of_fact_older_than_30_days_is_stale(self):
        self.write("knowledge/a.md", "- Reviewers are Ann and Bo (as of 2026-11-10).\n"
                                     "- The deploy branch is release (as of 2026-11-11).\n")
        out, _ = self.tidy()
        self.assertEqual(self.items(out), [("stale", "knowledge/a.md", ["knowledge/a.md:1"])])
        self.assertIn("2026-11-10", out)
        self.assertIn("31 days", out)

    def test_a_stale_dated_heading_proposes_its_whole_section(self):
        self.write("knowledge/people.md", "# People\n\n## Reviewers (as of 2026-10-26)\n- Ann\n- Bo\n\n## Owners\n- Cy\n")
        out, _ = self.tidy()
        self.assertEqual(self.items(out), [("stale", "knowledge/people.md",
                                            ["knowledge/people.md:3", "knowledge/people.md:4", "knowledge/people.md:5"])])

    def test_dates_without_as_of_are_not_stale(self):
        self.write("knowledge/a.md", "- Keep plans short (user, 2026-10-01).\n- The repo moved to main on 2026-10-01.\n")
        out, _ = self.tidy()
        self.assertEqual(self.items(out), [])

    def test_rules_md_knowledge_subfolders_and_json_are_never_read(self):
        bad = f"- {LONG}\n- {LONG}\n- Checked by `bin/hw-x` now.\n- Ann reviews (as of 2026-01-01).\n"
        for name in ("rules.md", "knowledge/sub/x.md", "knowledge/x.json"):
            self.write(name, bad)
        out, _ = self.tidy()
        self.assertEqual(self.items(out), [])
        self.assertIn("nothing to propose", out)

    def test_each_item_shows_its_lines_reason_and_words_and_no_file_changes(self):
        self.write("profile.md", f"# Profile\n- {LONG}\n")
        self.write("lessons.md", f"# Lessons\n- {LONG}\n- Merges wait for review: `bin/hw-x` checks it.\n")
        self.write("knowledge/a.md", "- Ann reviews (as of 2026-10-01).\n")
        before = self.snapshot()
        out, code = self.tidy()
        self.assertEqual(code, 0)
        self.assertEqual([k for k, _, _ in self.items(out)], ["duplicate", "enforced", "stale"])
        self.assertIn(f"   - lessons.md:2  - {LONG}", out)
        self.assertIn("   - lessons.md:3  - Merges wait for review: `bin/hw-x` checks it.", out)
        self.assertIn("   - knowledge/a.md:1  - Ann reviews (as of 2026-10-01).", out)
        self.assertIn("repeats profile.md:2", out)
        self.assertIn("cites bin/hw-x", out)
        self.assertIn("as of 2026-10-01, 71 days ago", out)
        self.assertIn("saves 10 words", out)  # "- " plus LONG's 9 words, counted as context_words counts
        self.assertIn("saves 8 words", out)
        self.assertIn("18 always-loaded words saved if every item were taken", out)
        self.assertIn("nothing is changed until you run `bin/hw tidy apply <n> ...`", out.splitlines()[-1])
        self.assertEqual(self.snapshot(), before)

    def test_table_rows_are_never_duplicate_or_enforced(self):
        row = "| Step | Owner | What it checks | Where | How long | Notes |"
        self.write("lessons.md", f"# Lessons\n{row}\n{row}\n| Merges wait for review | `bin/hw-x` |\n")
        out, _ = self.tidy()
        self.assertEqual(self.items(out), [])

    def test_a_line_of_few_words_with_a_long_url_is_not_long(self):
        url = "See https://cdn.example.com/static/assets/fonts/icons.woff2 first"  # 3 words, 9 fragments
        self.write("knowledge/a.md", f"- {url}\n- {url}\n")
        out, _ = self.tidy()
        self.assertEqual(self.items(out), [])

    def test_long_lines_of_marks_only_are_not_duplicates(self):
        self.write("knowledge/a.md", "- -- -- -- -- -- --\n- -- -- -- -- -- --\n")
        out, code = self.tidy()
        self.assertEqual((code, self.items(out)), (0, []))

    def test_a_line_citing_a_herdwright_folder_is_not_enforced(self):
        self.write_home("bin/lib/helpers.py", "")
        self.write("lessons.md", "# Lessons\n- Keep the shared helpers small, as the ones in `bin/lib` are.\n")
        out, _ = self.tidy()
        self.assertEqual(self.items(out), [])

    def test_enforced_lines_are_proposed_only_in_the_always_loaded_files(self):
        self.write("knowledge/a.md", "- Merges wait for review: `bin/hw-x` checks it.\n")
        self.write("profile.md", "# Profile\n- Plans name their tests: test_some_rule.\n")
        out, _ = self.tidy()
        self.assertEqual(self.items(out), [("enforced", "profile.md", ["profile.md:2"])])

    def test_nothing_to_propose_says_so(self):
        self.write("lessons.md", f"# Lessons\n- {LONG}\n- {OTHER}\n")
        out, code = self.tidy()
        self.assertEqual((code, out.strip()), (0, "nothing to propose"))

    # Story: apply only what the user accepted

    def three_items(self):
        self.write("lessons.md", f"# Lessons\n- {LONG}\n- {LONG}\n- {OTHER}\n- {OTHER}\n- Ann reviews (as of 2026-10-01).\n")
        out, _ = self.tidy()
        self.assertEqual(len(self.items(out)), 3)

    def test_apply_drops_only_the_named_items(self):
        self.write("lessons.md", f"# Lessons\n- {LONG}\n- {LONG}\n- {OTHER}\n- {OTHER}\n- Merges wait: `bin/hw-x` checks it.\n")
        self.tidy()
        out, code = self.tidy("apply", "1", "3")
        self.assertEqual(code, 0)
        self.assertEqual(self.read("lessons.md"), f"# Lessons\n- {LONG}\n- {OTHER}\n- {OTHER}\n")
        self.assertIn("context:", out)

    def test_apply_refuses_without_valid_item_numbers_and_changes_nothing(self):
        self.three_items()
        before = self.snapshot()
        for bad in ([], ["5"], ["1-2"], ["all"]):
            out, code = self.tidy("apply", *bad)
            self.assertEqual(code, 1, bad)
            self.assertIn("hw:", out)
            self.assertEqual(self.snapshot(), before)
        out, code = self.tidy("apply", "1")  # the refusals left the proposal in place
        self.assertEqual(code, 0)

    def test_apply_refuses_when_a_file_changed_since_the_proposal_and_changes_nothing(self):
        self.write("knowledge/a.md", f"- {LONG}\n- {LONG}\n")
        self.write("knowledge/b.md", f"- {OTHER}\n- {OTHER}\n")
        self.tidy()
        self.write("knowledge/b.md", f"- {OTHER}\n- {OTHER} today\n")
        before = self.snapshot()
        out, code = self.tidy("apply", "1", "2")
        self.assertEqual(code, 1)
        self.assertIn("item 2", out)
        self.assertIn("knowledge/b.md", out)
        self.assertIn("run `bin/hw tidy` again", out)
        self.assertEqual(self.snapshot(), before)

    def test_apply_without_a_fresh_proposal_refuses(self):
        out, code = self.tidy("apply", "1")
        self.assertEqual(code, 1)
        self.assertIn("no proposal: run `bin/hw tidy` first", out)
        self.three_items()
        self.tidy("apply", "2")
        out, code = self.tidy("apply", "1")
        self.assertEqual(code, 1)
        self.assertIn("no proposal: run `bin/hw tidy` first", out)

    # Addendum 2: stale items are for a hand rewrite; no pair of items deletes content

    def test_a_stale_item_is_listed_for_review_by_hand(self):
        self.write("knowledge/a.md", "- Ann reviews (as of 2026-10-01).\n")
        out, _ = self.tidy()
        self.assertIn("1. stale · knowledge/a.md · review by hand", out)

    def test_apply_refuses_a_stale_item_and_changes_nothing(self):
        self.three_items()
        before = self.snapshot()
        out, code = self.tidy("apply", "1", "3")
        self.assertEqual(code, 1)
        self.assertIn("item 3 is stale: rewrite it by hand", out)
        self.assertEqual(self.snapshot(), before)

    def test_a_stale_section_is_proposed_even_when_a_line_of_it_is_a_duplicate(self):
        self.write("profile.md", f"# Profile\n- {LONG}\n")
        self.write("knowledge/people.md", f"## Reviewers (as of 2026-10-01)\n- {LONG}\n- Ann, Bo\n")
        out, _ = self.tidy()
        self.assertEqual(self.items(out), [
            ("duplicate", "knowledge/people.md", ["knowledge/people.md:2"]),
            ("stale", "knowledge/people.md", ["knowledge/people.md:1", "knowledge/people.md:2", "knowledge/people.md:3"])])

    def test_apply_refuses_a_duplicate_with_an_item_that_drops_its_original(self):
        self.write("lessons.md", f"# Lessons\n- {LONG}: `bin/hw-x` checks it.\n- {LONG}: `bin/hw-x` checks it now.\n")
        out, _ = self.tidy()
        self.assertEqual(self.items(out), [("duplicate", "lessons.md", ["lessons.md:3"]),
                                           ("enforced", "lessons.md", ["lessons.md:2"])])
        before = self.snapshot()
        out, code = self.tidy("apply", "1", "2")
        self.assertEqual(code, 1)
        self.assertIn("items 1 and 2 together drop every copy of lessons.md:2", out)
        self.assertEqual(self.snapshot(), before)
        out, code = self.tidy("apply", "1")  # either one alone still applies
        self.assertEqual(code, 0)

    # Story: the budget line points to tidy

    def test_the_budget_line_names_tidy_from_90_percent(self):
        self.write("config/settings.json", '{"context_budget_words": 100}')
        self.write_home("manual.md", "word " * 80)
        self.write("profile.md", "")
        hint = "`bin/hw tidy` proposes what to prune"
        for lessons, named in ((9, False), (10, True), (30, True)):
            self.write("lessons.md", "word " * lessons)
            line = self.z.context_line()
            self.assertEqual(line.endswith(hint), named, line)
        self.assertIn("OVER BUDGET", line)


if __name__ == "__main__":
    unittest.main()
