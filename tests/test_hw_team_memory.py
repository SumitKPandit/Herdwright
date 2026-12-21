"""A teammate's memory (T506): lines wait in `learnings.md` (short-term), a fold gathers them into topic files under
`team/<slug>/memory/` (long-term), a topic no session used is condensed (forgotten), and a session starts with a working
memory that code builds from both. The model is always stubbed, never the real one."""

import json
import os
import sqlite3
import sys
import time
from pathlib import Path
from unittest.mock import patch

import _load  # noqa: F401  (puts bin/lib on sys.path)

import hwteam
import hwteammemory
from test_hw_team_hiring import HiringCase


class MemoryCase(HiringCase):
    def setUp(self):
        super().setUp()
        self.teammate("maya")
        self.summaries = self.enterContext(patch.object(self.z, "condense_model", return_value="Summary of what was said."))

    lib = hwteammemory

    @property
    def folder(self):
        return self.team_dir / "maya"

    def waiting(self, slug="maya"):
        path = self.team_dir / slug / "learnings.md"
        return path.read_text() if path.exists() else ""

    def lines(self, count, first=1, slug="maya"):
        """`count` waiting lines as `remember` writes them, each with words of its own; they are added to the file."""
        added = [f"- 2026-12-{n:02d} T{n} S{n}: lesson{n} about tooling{n}" for n in range(first, first + count)]
        (self.team_dir / slug).mkdir(exist_ok=True)
        with (self.team_dir / slug / "learnings.md").open("a") as f:
            f.write("".join(line + "\n" for line in added))
        return added

    def topic(self, slug, title, entries, mate="maya"):
        """A topic file as a fold writes it: its title, then `{date: text}` as dated entries."""
        (self.team_dir / mate / "memory").mkdir(parents=True, exist_ok=True)
        body = "".join(f"\n## {date}\n{text}\n" for date, text in entries.items())
        (self.team_dir / mate / "memory" / f"{slug}.md").write_text(f"# {title}\n{body}")

    def topic_text(self, slug, mate="maya"):
        return (self.team_dir / mate / "memory" / f"{slug}.md").read_text()

    def answer(self, *topics, **extra):
        """What the model says to a fold: each topic is (slug, title, text)."""
        return json.dumps({"topics": [{"slug": s, "title": t, "text": x} for s, t, x in topics], **extra})

    def fold(self, said, slug="maya"):
        """`team_fold(slug)` with the model's answer stubbed: `said` is its text, an exception it raises, or a function it runs."""
        stub = {"side_effect": said} if callable(said) or isinstance(said, Exception) else {"return_value": said}
        with patch.object(self.z, "team_fold_model", create=True, **stub) as model:
            self.z.team_fold(slug)
        return model

    def fold_once(self, topic="busy"):
        """A fold of one fresh waiting line that adds to `topic` (so a fold counts and `topic` is used)."""
        self.lines(1, first=20)
        self.fold(self.answer((topic, topic.capitalize(), "one more thing")))

    def folds(self, slug="maya"):
        """How many folds the use record has counted; 0 with no record."""
        path = self.lib.use_path(self.profile, slug)
        return sqlite3.connect(path).execute("SELECT folds FROM rounds").fetchone()[0] if path.exists() else 0


class FoldTests(MemoryCase):
    def test_waiting_lines_become_topics_and_leave_the_short_term_file(self):
        added = self.lines(5)
        model = self.fold(
            self.answer(
                ("small-diffs", "Small diffs", "keep each diff small"),
                ("npm-first", "Npm first", "run npm ci before the suite"),
                lessons=["RULE-ONLY-TEXT"],
                knowledge=[{"file": "x.md", "text": "FACT-ONLY-TEXT"}],
            )
        )
        today = self.z.now()[:10]
        self.assertEqual(self.topic_text("small-diffs"), f"# Small diffs\n\n## {today}\nkeep each diff small\n")
        self.assertEqual(self.topic_text("npm-first"), f"# Npm first\n\n## {today}\nrun npm ci before the suite\n")
        self.assertEqual(self.waiting(), "")
        self.assertEqual(sorted(p.name for p in self.folder.iterdir()), ["memory"])  # no learnings.md, no `.folding`
        for line in added:
            self.assertIn(line, model.call_args.args[0])  # the model was given every waiting line
        written = [p for p in self.profile.rglob("*") if p.is_file() and not p.name.endswith(".db")]
        self.assertEqual([p for p in written if b"-ONLY-TEXT" in p.read_bytes()], [])  # a rule or fact routed elsewhere is written nowhere

    def test_a_failed_fold_keeps_every_line_and_counts_nothing(self):
        self.lines(5)
        before = self.tree()
        for said in (ValueError("claude -p exited 1"), "this is not json", self.answer(("Bad Name", "Bad", "x"))):
            with self.subTest(said=said), self.assertRaises(SystemExit):
                self.fold(said)
            self.assertEqual(self.tree(), before)  # every line as it was, no topic file, no `.folding`
            self.assertFalse(self.lib.use_path(self.profile, "maya").exists())  # nothing counted

    def test_a_line_written_during_a_fold_is_kept_whether_the_fold_succeeds_or_fails(self):
        self.teammate("ben")
        new = "- 2026-12-20 T21 S9: arrived while the fold ran\n"
        for slug, fails in (("maya", False), ("ben", True)):
            old = self.lines(5, slug=slug)

            def report_arrives(*_, slug=slug, fails=fails):
                hwteam.remember(self.profile, slug, 21, 9, "arrived while the fold ran", "2026-12-20")
                if fails:
                    raise ValueError("model gone")
                return self.answer(("small-diffs", "Small diffs", "keep each diff small"))

            with self.subTest(fails=fails):
                if fails:
                    with self.assertRaises(SystemExit):
                        self.fold(report_arrives, slug)
                else:
                    self.fold(report_arrives, slug)
                kept = new if not fails else "".join(line + "\n" for line in old) + new  # a failed fold puts her earlier lines back first
                self.assertEqual(self.waiting(slug), kept)
                self.assertNotIn(".folding", {p.suffix for p in (self.team_dir / slug).iterdir()})

    def test_a_report_recorded_again_after_its_fold_is_not_remembered_twice(self):
        sid = self.spawn("build")
        learned = lambda: self.z.keep_notes(self.conn, self.session(sid), {"kind": "DONE", "fields": {"Learnings": "the suite needs npm ci first"}})
        learned()
        self.assertEqual(len(self.waiting().splitlines()), 1)
        self.fold(self.answer(("npm-first", "Npm first", "run npm ci before the suite")))
        self.assertEqual(self.waiting(), "")
        learned()  # the same DONE again, as a screen block already recorded is
        self.assertEqual(self.waiting(), "")

    def test_a_fold_for_a_removed_teammate_makes_no_folder(self):
        self.lines(5)
        archived = []

        def she_is_removed(*_):
            self.team_command("remove", "maya")
            archived.append(self.tree())
            return self.answer(("small-diffs", "Small diffs", "keep each diff small"))

        with self.assertRaises(SystemExit):
            self.fold(she_is_removed)
        self.assertEqual(sorted(p.name for p in self.team_dir.iterdir()), [".archive"])  # nothing made in team/
        self.assertEqual(self.tree(), archived[0])  # and the archive is as the removal left it
        self.assertIn("team fold maya", self.output.getvalue())

    def test_a_fold_under_way_is_left_alone_and_one_that_died_is_put_back_and_folded(self):
        (self.folder / "learnings.folding").write_text("- 2026-11-30 T1 S1: set aside by an earlier fold\n")
        self.lines(5)
        before = self.tree()
        with self.assertRaises(SystemExit):
            self.fold(self.answer(("small-diffs", "Small diffs", "x")))  # its set-aside file is new: that fold may still be running
        self.assertEqual(self.tree(), before)
        long_ago = time.time() - self.z.TEAM_FOLD_STALE_SECONDS - 1
        os.utime(self.folder / "learnings.folding", (long_ago, long_ago))  # no fold of hers has run for longer than a fold can
        model = self.fold(self.answer(("small-diffs", "Small diffs", "keep each diff small")))
        self.assertIn("set aside by an earlier fold", model.call_args.args[0])
        self.assertEqual((self.waiting(), sorted(p.name for p in self.folder.iterdir())), ("", ["memory"]))

    def test_a_topic_past_the_word_cap_is_condensed_as_in_the_coordinators_memory(self):
        self.topic("big", "Big", {f"2026-11-{n:02d}": " ".join(["word"] * 400) for n in range(1, 5)})  # 1,600 words
        self.lines(1)
        self.fold(self.answer(("big", "Big", "and one more")))
        text = self.topic_text("big")
        self.assertIn("## Summary of entries up to", text)
        self.assertIn("and one more", text)
        self.assertEqual(self.summaries.call_count, 1)


class FoldTriggerTests(MemoryCase):
    def test_a_start_folds_only_when_enough_lines_wait(self):
        self.lines(self.lib.FOLD_AFTER_LINES - 1)
        first = self.spawn("build")
        self.z.team_fold_in_background.assert_not_called()
        self.close(first)  # she is free again
        self.lines(1, first=20)
        self.spawn("build")
        self.z.team_fold_in_background.assert_called_once_with("maya")

    def test_a_start_never_waits_for_the_fold(self):
        with patch.object(self.z.subprocess, "Popen") as popen:
            self.real_team_fold_in_background("maya")
        [call] = popen.call_args_list
        self.assertEqual(call.args[0], [sys.executable, str(Path(self.z.HW_HOME) / "bin" / "hw"), "team", "fold", "maya"])
        self.assertTrue(call.kwargs["start_new_session"])
        self.assertEqual(popen.return_value.method_calls, [])  # not waited for, not read from

    def test_team_fold_runs_one_fold_and_refuses_an_unknown_handle(self):
        self.lines(5)
        with patch.object(self.z, "team_fold_model", create=True, return_value=self.answer(("a-topic", "A topic", "text"), ("b-topic", "B topic", "text"))):
            said = self.team_command("fold", "maya")
        self.assertEqual(said, "Folded 5 lines of Maya's memory into 2 topics.\n")
        self.assertEqual(self.waiting(), "")
        self.assertIn("no teammate nobody", self.refusal("fold", "nobody"))

    def test_team_fold_with_nothing_waiting_asks_no_model(self):
        with patch.object(self.z, "team_fold_model", create=True) as model:
            said = self.team_command("fold", "maya")
        model.assert_not_called()
        self.assertEqual(said, "Maya has nothing waiting to fold.\n")


class ForgettingTests(MemoryCase):
    def test_a_topic_in_use_stays(self):
        self.topic("deploys", "Staging deploys", {"2026-12-01": "check the migration order"})
        self.topic("dormant", "Dormant notes", {"2026-12-01": "nobody asks for this"})
        for _ in range(10):
            self.lib.working_memory(self.profile, "maya", "staging deploys")  # a session's working memory is built from it
            self.fold_once("busy")  # and each fold adds to another topic
        forgotten = self.lib.forgotten(self.profile, "maya")
        self.assertEqual(forgotten & {"deploys", "busy"}, set())
        self.assertEqual(forgotten, {"dormant"})  # the same rule does forget one that nothing used

    def test_an_idle_topic_leaves_the_working_memory_is_condensed_once_and_kept(self):
        self.topic("dormant", "Dormant notes", {"2026-12-01": "first note", "2026-12-02": "second note"})
        for _ in range(self.lib.FORGET_AFTER_FOLDS - 1):
            self.fold_once()
        self.assertEqual((self.lib.forgotten(self.profile, "maya"), self.summaries.call_count), (set(), 0))
        self.fold_once()  # the fifth idle fold
        self.assertEqual(self.lib.forgotten(self.profile, "maya"), {"dormant"})
        self.assertEqual(self.summaries.call_count, 1)
        self.assertEqual(self.topic_text("dormant"), "# Dormant notes\n\n## Summary of entries up to 2026-12-02\nSummary of what was said.\n\n")
        self.fold_once()
        self.fold_once()
        self.assertEqual(self.summaries.call_count, 1)  # asked once, not at every fold
        self.assertNotIn("Dormant", self.lib.working_memory(self.profile, "maya", "something else entirely"))

    def test_counting_asks_no_model_and_a_lost_record_forgets_nothing(self):
        self.topic("dormant", "Dormant notes", {"2026-12-01": "first note"})
        for _ in range(self.lib.FORGET_AFTER_FOLDS + 1):
            self.fold_once()
        self.lib.use_path(self.profile, "maya").unlink()
        self.summaries.reset_mock()
        with patch.object(self.z, "ask_model", side_effect=AssertionError("counting asked the model")):
            self.lib.working_memory(self.profile, "maya", "dormant notes")
            self.assertEqual(self.lib.forgotten(self.profile, "maya"), set())
        self.fold_once()
        self.assertEqual((self.lib.forgotten(self.profile, "maya"), self.summaries.call_count), (set(), 0))

    def test_a_forgotten_topic_returns_when_a_task_matches_it(self):
        self.topic("dormant", "Staging deploys", {"2026-12-01": "first note", "2026-12-02": "second note"})
        for _ in range(self.lib.FORGET_AFTER_FOLDS):
            self.fold_once()
        self.assertEqual(self.lib.forgotten(self.profile, "maya"), {"dormant"})
        built = self.lib.working_memory(self.profile, "maya", "Fix the staging deploys")
        self.assertIn("Staging deploys", built)
        self.assertEqual(self.lib.forgotten(self.profile, "maya"), set())  # it counted as used
        self.fold_once()
        self.assertEqual(self.lib.forgotten(self.profile, "maya"), set())


class WorkingMemoryTests(MemoryCase):
    def entries(self, slug, vocabulary, count, words=20):
        """A topic of `count` entries of `words` words each, all of them using `vocabulary`; {date: text}."""
        made = {f"2026-11-{n:02d}": f"{vocabulary} {slug}{n} " + " ".join(["filler"] * (words - 2)) for n in range(1, count + 1)}
        self.topic(slug, slug.capitalize() + " notes", made)
        return made

    def test_lines_then_matching_topics_within_the_word_limit_never_cut(self):
        added = self.lines(3)
        best = self.entries("alpha", "migration rollback migration", 30)  # 600 words: the best match, all of it fits
        other = self.entries("beta", "migration", 30)  # 600 words: matches less, so only its newest entries fit
        for slug in ("gamma", "delta", "omega", "sigma"):
            self.entries(slug, "pagination", 3)
        with patch.object(self.z, "ask_model", side_effect=AssertionError("the working memory asked the model")):
            built = self.lib.working_memory(self.profile, "maya", "Safe migration rollback", "plan the migration")
        self.assertLessEqual(len(built.split()), hwteam.TEAMMATE_MEMORY_WORDS)
        self.assertEqual(built.splitlines()[:3], added)
        body = [line for line in built.splitlines()[3:] if line and not line.startswith("###")]
        whole = {f"- {date}: {text}" for entries in (best, other) for date, text in entries.items()}
        self.assertTrue(set(body) <= whole, "an entry was cut")
        self.assertEqual(sum("alpha" in line for line in body), 30)
        self.assertTrue(0 < sum("beta" in line for line in body) < 30)
        self.assertLess(built.index("Alpha notes"), built.index("Beta notes"))
        self.assertNotIn("pagination", built)

    def test_a_topic_built_into_a_session_counts_as_used(self):
        self.entries("alpha", "migration", 2)
        self.entries("beta", "pagination", 2)
        use = self.lib.use_record(self.profile, "maya")
        use.idle_of(["alpha", "beta"])  # both seen at fold 0
        use.count_fold()
        use.count_fold()
        self.lib.working_memory(self.profile, "maya", "the migration")
        self.assertEqual((use.idle_folds("alpha"), use.idle_folds("beta")), (0, 2))

    def test_the_rules_file_of_a_started_step_holds_the_matching_topic(self):
        self.topic("guards", "Role guard checks", {"2026-12-01": "a guard needs a role test"})  # task 20 is "Role guard"
        self.topic("other", "Pagination", {"2026-12-01": "page sizes"})
        self.spawn("build")
        rules = (self.profile / ".cache" / "hats" / "maya-build-t20-rules.md").read_text()
        self.assertIn("Your memory", rules)
        block = rules[rules.index("Your memory") :]
        self.assertIn("- 2026-12-01: a guard needs a role test", block)
        self.assertNotIn("page sizes", block)


class RosterMemoryTests(MemoryCase):
    def test_archive_and_rehire_move_a_memory_subfolder_whole(self):
        """Passes today: `hwroster.archive` and `rehire` move the whole `team/<slug>/` folder, a subfolder of topics too."""
        self.teammate("iris")
        self.memory("iris")
        self.topic("small-diffs", "Small diffs", {"2026-12-01": "keep the diff small"}, mate="iris")
        before = self.tree()
        self.team_command("remove", "iris")
        self.assertTrue((self.team_dir / ".archive" / "iris" / "memory" / "small-diffs.md").is_file())
        self.team_command("rehire", "iris")
        self.assertEqual(self.tree(), before)

    def test_remove_and_rehire_keep_waiting_lines_topics_and_their_use(self):
        self.teammate("iris")
        self.lines(5, slug="iris")
        self.fold(self.answer(("small-diffs", "Small diffs", "keep the diff small")), slug="iris")
        self.lines(2, first=20, slug="iris")
        self.lib.working_memory(self.profile, "iris", "small diffs")
        before, idle = self.tree(), self.lib.use_record(self.profile, "iris").idle_folds("small-diffs")
        self.team_command("remove", "iris")
        self.team_command("rehire", "iris")
        self.assertEqual(self.tree(), before)  # byte-identical: the lines and the topics
        self.assertEqual(self.lib.use_record(self.profile, "iris").idle_folds("small-diffs"), idle)
        built = self.lib.working_memory(self.profile, "iris", "small diffs")
        self.assertIn("- " + self.z.now()[:10] + ": keep the diff small", built)
