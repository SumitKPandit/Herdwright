"""T460: the coordinator's short-term memory (this session's conversation, captured by hooks) and long-term memory
(profile/memory/, folded from the previous session's short-term file at the next start)."""

import json
import os
import time
from unittest.mock import patch

import test_hw_coordinator
from test_hw_coordinator import CoordinatorCase

import hwuse  # noqa: E402  (bin/lib is on sys.path once test_hw_coordinator is loaded)


def transcript(path, *replies):
    """A Claude Code transcript whose assistant entries are `replies`."""
    path.write_text(
        "".join(json.dumps({"type": "assistant", "message": {"role": "assistant", "content": [{"type": "text", "text": text}]}}) + "\n" for text in replies)
    )
    return path


class MemoryCase(CoordinatorCase):
    CLAUDE = {"CLAUDE_CODE_SESSION_ID": "c1"}
    start = test_hw_coordinator.StartTests.start

    def setUp(self):
        super().setUp()
        self.armed, self.holders = [], []
        self.settings({"runtime": "claude"})
        self.enterContext(patch.object(self.z, "condense_model", return_value="Summary of what was said: staging access."))  # never the real model
        self.short = self.profile / ".cache" / "memory"
        self.long = self.profile / "memory"

    def hook(self, mode, said, session="c1"):
        with (
            patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": session}),
            patch.object(self.z, "holds_lock", return_value=True),
            patch.object(self.z, "has_tracked_work", return_value=False),
            patch.object(self.z, "hook_input", return_value=said),
            patch.object(self.z, "pane_session", return_value=None),
        ):
            self.z.cmd_hook([mode])

    def fold(self, path, answer):
        """`bin/hw memory fold <path>` with the model's answer stubbed."""
        with patch.object(self.z, "fold_model", return_value=json.dumps(answer)):
            self.z.cmd_memory(["fold", str(path)])


class ForgettingTests(MemoryCase):
    """T481: a topic unused for MEMORY_FORGET_AFTER_FOLDS folds leaves the start index and is condensed once; it stays
    in its file and in `memory search`. The tests use a small number of folds."""

    AFTER = 3

    def setUp(self):
        super().setUp()
        self.enterContext(patch.object(self.z, "MEMORY_FORGET_AFTER_FOLDS", self.AFTER, create=True))
        self.record = hwuse.UseRecord(self.profile / ".cache" / "memory-use.db")
        self.sessions = 0

    def topic(self, slug, entries=1, text="a note"):
        """A topic file as an earlier version of memory wrote it (no fold, so nothing is counted for it)."""
        self.long.mkdir(exist_ok=True)
        body = "".join(f"\n## 2026-01-0{n + 1}\n{text} {n}\n" for n in range(entries))
        (self.long / f"{slug}.md").write_text(f"# Title of {slug}\n{body}")

    def fold_on(self, slug="busy", times=1):
        """`times` folds that write only to topic `slug`."""
        self.short.mkdir(parents=True, exist_ok=True)
        for _ in range(times):
            self.sessions += 1
            (path := self.short / f"s{self.sessions}.md").write_text("## User\nx\n")
            self.fold(path, {"topics": [{"slug": slug, "title": slug, "text": "t"}]})

    def command(self, *args):
        self.output.seek(0)
        self.output.truncate(0)
        self.z.cmd_memory(list(args))
        return self.output.getvalue()

    def indexed(self):
        return (self.long / "index.md").read_text()

    def test_show_counts_as_use(self):
        self.fold_on("kept")
        self.fold_on(times=self.AFTER - 1)
        self.command("show", "kept")
        self.fold_on()
        self.assertIn("- kept:", self.indexed())

    def test_search_counts_only_the_topics_it_lists(self):
        self.fold_on("listed")
        self.fold_on("other")
        self.fold_on(times=self.AFTER - 1)
        self.topic("listed", text="staging access")
        self.topic("other", text="release train")
        self.assertIn("listed:", self.command("search", "staging"))
        self.assertEqual(self.record.idle_folds("listed"), 0)
        self.assertGreaterEqual(self.record.idle_folds("other"), self.AFTER - 1)

    def test_a_fold_that_writes_a_topic_counts_as_use(self):
        self.fold_on("a")
        self.fold_on(times=self.AFTER - 1)
        self.fold_on("a")
        self.assertEqual(self.record.idle_folds("a"), 0)

    def test_counting_never_asks_the_model(self):
        self.topic("a", text="staging")
        with patch.object(self.z, "ask_model", side_effect=AssertionError), patch.object(self.z, "fold_model", side_effect=AssertionError):
            self.command("show", "a")
            self.assertIn("a:", self.command("search", "staging"))

    def test_a_topic_unused_for_many_folds_leaves_the_start_index(self):
        for slug in ("read", "never-a", "never-b"):
            self.fold_on(slug)
        self.fold_on(times=1)
        self.command("show", "read")
        self.fold_on(times=self.AFTER - 1)
        index = self.indexed()
        self.assertIn("- read:", index)
        self.assertNotIn("never-a", index)
        self.assertNotIn("never-b", index)

    def test_a_forgotten_topic_is_still_searchable(self):
        self.topic("pen-test-email", text="staging access")
        self.fold_on(times=self.AFTER + 1)
        self.assertNotIn("pen-test-email", self.indexed())
        self.assertIn("pen-test-email:", self.command("search", "staging"))
        self.assertIn("staging access", self.command("show", "pen-test-email"))  # in full, or as its summary once condensed
        self.assertTrue((self.long / "pen-test-email.md").exists())

    def test_a_used_topic_comes_back_to_the_start_index(self):
        self.fold_on("gone")
        self.fold_on(times=self.AFTER)
        self.assertNotIn("- gone:", self.indexed())
        self.command("show", "gone")
        self.fold_on()
        self.assertIn("- gone:", self.indexed())

    def test_a_forgotten_topic_is_condensed_once(self):
        self.topic("old", entries=4)
        self.fold_on(times=self.AFTER + 1)  # a topic memory has no record of yet starts counting at the first fold
        text = (self.long / "old.md").read_text()
        self.assertEqual(text.count("\n## "), 1)
        self.assertIn("Summary of what was said: staging access.", text)
        self.assertEqual(self.z.condense_model.call_count, 1)
        self.fold_on()
        self.assertEqual(self.z.condense_model.call_count, 1)

    def test_start_says_how_many_topics_were_left_out_for_being_unused(self):
        self.topic("old")
        self.fold_on(times=self.AFTER + 1)
        self.start(env=self.CLAUDE, hook=[])
        self.assertIn(
            f"memory: 1 topic(s) unused for {self.AFTER} folds are not in the start index (still found with `bin/hw memory search <words>`)",
            self.output.getvalue(),
        )

    def test_counts_survive_a_fold(self):
        self.fold_on("read")
        self.fold_on("idle")
        self.fold_on(times=2)
        self.command("show", "read")
        self.fold_on()
        self.assertEqual(self.record.idle_folds("read"), 1)
        self.assertEqual(self.record.idle_folds("idle"), 3)

    def test_without_a_record_nothing_is_forgotten(self):
        for n in range(5):
            self.topic(f"old-{n}")
        self.fold_on(times=self.AFTER - 1)
        self.assertEqual(self.indexed().count("\n- old-"), 5)

    def test_the_use_record_lives_in_the_cache(self):
        self.fold_on("a")
        self.command("show", "a")
        self.assertTrue((self.profile / ".cache" / "memory-use.db").exists())
        self.assertEqual([p.name for p in self.long.rglob("*") if p.suffix not in (".md", "")], [])


class CaptureTests(MemoryCase):
    def test_a_turn_is_kept_without_being_asked_and_a_wake_turn_adds_nothing(self):
        said = self.root / "t.jsonl"
        self.hook("turn-start", {"prompt": "Draft a reply to the pen-test email", "transcript_path": str(said)})
        self.hook("arm", {"transcript_path": str(transcript(said, "Here is the draft: ..."))})
        kept = (self.short / "c1.md").read_text()
        self.assertIn("Draft a reply to the pen-test email", kept)
        self.assertIn("Here is the draft: ...", kept)
        self.hook("arm", {"transcript_path": str(transcript(said, "Woken: S3 finished"))})  # no prompt: a wake turn
        self.assertEqual((self.short / "c1.md").read_text(), kept)


class FoldTests(MemoryCase):
    ANSWER = {
        "topics": [{"slug": "pen-test-email", "title": "Pen-test email", "text": "The testers asked for staging access; the user said: only after the 20th."}],
        "lessons": ["Never send a pen-test reply without the user's OK."],
        "knowledge": [{"file": "repos/shop.md", "text": "Shop's staging runs on port 4000."}],
    }

    def previous(self):
        self.short.mkdir(parents=True, exist_ok=True)
        path = self.short / "c0.md"
        path.write_text("## User\nThe pen-test email: only after the 20th.\n")
        return path

    def test_start_folds_the_previous_session_and_deletes_its_file(self):
        path = self.previous()
        with patch.object(self.z, "fold_in_background", side_effect=lambda p: self.fold(p, self.ANSWER)) as folds:
            self.start(env=self.CLAUDE, hook=[])
        folds.assert_called_once_with(path)
        self.assertFalse(path.exists())
        self.assertIn("pen-test-email", (self.long / "index.md").read_text())

    def test_this_sessions_own_file_is_not_folded(self):
        self.short.mkdir(parents=True)
        (self.short / "c1.md").write_text("## User\nhi\n")
        with patch.object(self.z, "fold_in_background") as folds:
            self.start(env=self.CLAUDE, hook=[])
        folds.assert_not_called()

    def test_a_failed_fold_deletes_nothing(self):
        path = self.previous()
        (self.profile / "lessons.md").write_text("# Lessons\n")
        with patch.object(self.z, "write_lessons", side_effect=OSError("disk full")), self.assertRaises(SystemExit):
            self.fold(path, self.ANSWER)
        self.assertTrue(path.exists())

    def test_a_failed_fold_leaves_no_trace_in_the_use_record(self):
        path = self.previous()
        record = hwuse.UseRecord(self.profile / ".cache" / "memory-use.db")
        record.mark_used(["pen-test-email"])
        with patch.object(self.z, "write_knowledge", side_effect=OSError("disk full")), self.assertRaises(SystemExit):
            self.fold(path, self.ANSWER)
        self.assertEqual(record.idle_folds("pen-test-email"), 0)
        record.count_fold()
        self.assertEqual(record.idle_folds("pen-test-email"), 1)  # the failed fold counted nothing

    def test_no_previous_memory_means_start_says_nothing_about_it(self):
        with patch.object(self.z, "fold_in_background") as folds:
            self.start(env=self.CLAUDE, hook=[])
        folds.assert_not_called()
        for word in ("memory:", "short-term memory"):
            self.assertNotIn(word, self.output.getvalue())

    def test_the_pen_test_conversation_is_picked_up_later(self):
        self.fold(self.previous(), self.ANSWER)
        self.output.seek(0)
        self.output.truncate(0)
        self.z.cmd_memory(["show", "pen-test-email"])
        self.assertIn("only after the 20th", self.output.getvalue())

    def test_the_fold_routes_a_rule_to_lessons_and_a_fact_to_knowledge_and_keeps_neither_in_memory(self):
        (self.profile / "lessons.md").write_text("# Lessons\n")
        self.fold(self.previous(), self.ANSWER)
        self.assertIn("Never send a pen-test reply without the user's OK.", (self.profile / "lessons.md").read_text())
        self.assertIn("port 4000", (self.profile / "knowledge" / "repos" / "shop.md").read_text())
        kept = "".join(p.read_text() for p in self.long.glob("*.md"))
        self.assertNotIn("port 4000", kept)
        self.assertNotIn("Never send a pen-test reply", kept)

    def test_a_knowledge_path_given_with_its_folder_is_not_doubled(self):
        """QA, 2026-12-17: the real model answered `knowledge/environments.md` for `environments.md`."""
        self.fold(self.previous(), dict(self.ANSWER, knowledge=[{"file": "knowledge/environments.md", "text": "port 4000"}]))
        self.assertIn("port 4000", (self.profile / "knowledge" / "environments.md").read_text())
        self.assertFalse((self.profile / "knowledge" / "knowledge").exists())

    def test_the_fold_writes_nothing_outside_the_profile(self):
        answer = dict(self.ANSWER, knowledge=[{"file": "../../manual.md", "text": "x"}])
        path = self.previous()
        with self.assertRaises(SystemExit):
            self.fold(path, answer)
        self.assertTrue(path.exists())


class CompactionTests(MemoryCase):
    def test_a_compacted_session_is_pointed_back_to_its_short_term_file(self):
        self.short.mkdir(parents=True)
        (self.short / "c1.md").write_text("## User\nhi\n")
        self.start(env=self.CLAUDE, hook=[], said={"session_id": "c1", "source": "compact"})
        self.assertIn(str(self.short / "c1.md"), self.output.getvalue())


class BudgetTests(MemoryCase):
    def test_the_memory_index_is_loaded_capped_and_counted(self):
        self.long.mkdir()
        self.assertIn(self.long / "index.md", self.z.start_reading())
        for n in range(400):
            self.fold_topic(n)
        lines = (self.long / "index.md").read_text().splitlines()
        self.assertLessEqual(len(lines), self.z.MEMORY_INDEX_LINES + 1)  # + its heading
        self.assertIn("index.md", self.z.context_words()[0])

    def test_the_index_takes_only_the_room_left_in_the_budget_and_start_says_what_did_not_fit(self):
        for n in range(5):
            self.fold_topic(n)
        words = sum(self.z.context_words()[0].values())
        self.settings({"runtime": "claude", "context_budget_words": words - 40})  # room for some topics, not all
        self.start(env=self.CLAUDE, hook=[])
        counted, budget = self.z.context_words()
        self.assertLessEqual(sum(counted.values()), budget)
        kept = (self.long / "index.md").read_text().count("\n- ")
        self.assertTrue(0 < kept < 5, kept)
        self.assertIn("topic-4", (self.long / "index.md").read_text())  # the newest stay
        self.assertIn(
            f"memory: {5 - kept} older topics are not in the start index (it holds the newest, at most 30, that fit the context budget): "
            "`bin/hw memory search <words>`",
            self.output.getvalue(),
        )
        self.settings({"runtime": "claude", "context_budget_words": 10})  # no room at all: search only
        self.start(env=self.CLAUDE, hook=[])
        self.assertFalse((self.long / "index.md").exists())
        self.assertIn("memory: 5 older topics are not in the start index", self.output.getvalue())

    def test_a_lesson_that_does_not_fit_waits_outside_the_budget_and_the_next_fold_retries_it(self):
        self.fold_topic(0)
        words = sum(n for f, n in self.z.context_words()[0].items() if f != "index.md")
        self.settings({"runtime": "claude", "context_budget_words": words + 6})  # room for one short lesson only
        self.short.mkdir(parents=True, exist_ok=True)
        (path := self.short / "s.md").write_text("## User\nx\n")
        self.fold(path, {"topics": [{"slug": "t", "title": "T", "text": "t"}], "lessons": ["one two three", "four five six seven"]})
        counted, budget = self.z.context_words()
        self.assertLessEqual(sum(counted.values()), budget)
        self.assertIn("one two three", (self.profile / "lessons.md").read_text())
        self.assertEqual("- four five six seven\n", (self.profile / "lessons-waiting.md").read_text())
        self.start(env=self.CLAUDE, hook=[])
        self.assertIn("memory: 1 lesson(s) wait for room in the context budget in", self.output.getvalue())
        self.settings({"runtime": "claude", "context_budget_words": words + 100})
        path.write_text("## User\nx\n")
        self.fold(path, {"topics": []})
        self.assertIn("four five six seven", (self.profile / "lessons.md").read_text())
        self.assertFalse((self.profile / "lessons-waiting.md").exists())

    def test_a_topic_just_folded_is_in_the_index(self):
        self.fold_topic(0)
        self.assertIn("- topic-0: Topic 0", (self.long / "index.md").read_text())

    def fold_topic(self, n):
        self.short.mkdir(parents=True, exist_ok=True)
        path = self.short / f"old{n}.md"
        path.write_text("## User\nx\n")
        self.fold(path, {"topics": [{"slug": f"topic-{n}", "title": f"Topic {n} " + "word " * 20, "text": "t"}]})


class SearchTests(MemoryCase):
    def topic(self, slug, title, text):
        self.long.mkdir(exist_ok=True)
        (self.long / f"{slug}.md").write_text(f"# {title}\n\n## 2026-01-01\n{text}\n")

    def search(self, *words):
        self.output.seek(0)
        self.output.truncate(0)
        self.z.cmd_memory(["search", *words])
        return self.output.getvalue().splitlines()

    def test_search_finds_the_right_topic_first_and_fast_in_a_large_memory(self):
        for n in range(10_000):
            self.topic(f"topic-{n}", f"Topic {n}", f"Routine note {n} about the release train and standups.")
        self.topic("pen-test-email", "Pen-test email", "The testers asked for staging access; the user said: only after the 20th.")
        self.search("warm")  # builds the index once
        started = time.process_time()  # this process's own work: a busy machine does not add to it
        hits = self.search("pen-test", "staging")
        self.assertLess(time.process_time() - started, 1.0)
        self.assertTrue(hits[0].startswith("pen-test-email: Pen-test email"), hits[:3])

    def test_the_index_follows_the_files(self):
        self.topic("pen-test-email", "Pen-test email", "staging access")
        self.assertTrue(self.search("staging"))
        self.topic("pen-test-email", "Pen-test email", "nothing else")
        self.assertEqual(self.search("staging"), [])
        (self.profile / ".cache" / "memory-index.db").unlink()  # the index can always be rebuilt from the files
        self.assertTrue(self.search("nothing"))

    def test_search_lists_at_most_ten_topics(self):
        for n in range(12):
            self.topic(f"topic-{n}", f"Topic {n}", "staging access")
        self.assertEqual(len(self.search("staging")), 10)


class ShowTests(MemoryCase):
    def test_show_prints_a_topic_and_refuses_an_unknown_one(self):
        self.long.mkdir()
        (self.long / "pen-test-email.md").write_text("# Pen-test email\n\n## 2026-01-01\nonly after the 20th\n")
        self.z.cmd_memory(["show", "pen-test-email"])
        self.assertEqual(self.output.getvalue(), (self.long / "pen-test-email.md").read_text())
        with self.assertRaises(SystemExit):
            self.z.cmd_memory(["show", "no-such-topic"])
        self.assertIn(f"no topic 'no-such-topic' in {self.long}", self.output.getvalue())


class ConsolidationTests(MemoryCase):
    def test_a_topic_past_its_size_cap_keeps_its_newest_entries_and_a_summary_of_the_rest(self):
        self.short.mkdir(parents=True)
        with (
            patch.object(self.z, "MEMORY_TOPIC_WORDS", 60),
            patch.object(self.z, "condense_model", return_value="The testers wanted staging; the user said wait.") as condense,
        ):
            for n in range(6):
                path = self.short / f"s{n}.md"
                path.write_text("## User\nx\n")
                self.fold(path, {"topics": [{"slug": "pen-test-email", "title": "Pen-test email", "text": f"entry {n} " + "word " * 15}]})
        text = (self.long / "pen-test-email.md").read_text()
        self.assertTrue(condense.called)
        self.assertIn("The testers wanted staging; the user said wait.", text)
        self.assertIn("## Summary of entries up to ", text)
        self.assertIn("entry 5 ", text)  # the newest entry is kept whole
        self.assertNotIn("entry 0 ", text)  # the oldest lives on in the summary (and git history)
        self.assertLessEqual(len(text.split()), 60)
