"""T460: the coordinator's short-term memory (this session's conversation, captured by hooks) and long-term memory
(profile/memory/, folded from the previous session's short-term file at the next start).

RealOpenCodeFold runs the installed `opencode` against a fake model on localhost, in a scratch home: off unless switched
on by hand, from tests/, after `opencode` is updated:

    HERDWRIGHT_REAL_AGENTS=1 python3 -B -m unittest test_memory.RealOpenCodeFold
"""

import json
import os
import sqlite3
import subprocess
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import test_compaction_real
import test_hw_coordinator
from test_hw_coordinator import CoordinatorCase

import hwopencode  # noqa: E402  (bin/lib is on sys.path once test_hw_coordinator is loaded)
import hwuse  # noqa: E402


def transcript(path, *replies):
    """A Claude Code transcript whose assistant entries are `replies`."""
    path.write_text(
        "".join(json.dumps({"type": "assistant", "message": {"role": "assistant", "content": [{"type": "text", "text": text}]}}) + "\n" for text in replies)
    )
    return path


class MemoryCase(CoordinatorCase):
    CLAUDE = {"CLAUDE_CODE_SESSION_ID": "c1"}
    start = test_hw_coordinator.StartTests.start
    proven = test_hw_coordinator.StartTests.proven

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

    def test_a_fold_cut_off_earlier_is_folded_at_the_next_start(self):
        path = self.previous()
        long_ago = time.time() - 7200
        os.utime(path, (long_ago, long_ago))
        running = []
        with patch.object(self.z, "fold_model", side_effect=lambda _: running.extend(self.z.previous_memories()) or json.dumps(self.ANSWER)):
            self.z.cmd_memory(["fold", str(path)])
        self.assertEqual(running, [])  # a fold that runs now is not cut off, however old its conversation
        cut_off = path.with_suffix(".folding")
        cut_off.write_text("## User\nonly after the 20th\n")
        os.utime(cut_off, (long_ago, long_ago))
        path.write_text("## User\nsaid since\n")  # the same session's later turns: both are folded, neither lost
        folded = []
        with patch.object(self.z, "fold_in_background", side_effect=lambda p: folded.append(p.read_text())):
            self.start(env=self.CLAUDE, hook=[])
        self.assertEqual(sorted(folded), ["## User\nonly after the 20th\n", "## User\nsaid since\n"])

    def test_the_fold_is_told_every_topic(self):
        self.long.mkdir()
        for n in range(40):
            (self.long / f"topic-{n}.md").write_text(f"# Title {n}\n\n## 2026-01-01\nnote\n")
        (self.long / "index.md").write_text("# Past conversations\n- topic-0: Title 0\n")
        with patch.object(self.z, "ask_model", return_value="{}") as ask:
            self.z.fold_model("## User\nx\n")
        for n in range(40):
            self.assertIn(f"- topic-{n}: Title {n}\n", ask.call_args.args[0])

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

    def test_a_lesson_added_to_a_file_with_no_final_newline_gets_its_own_line(self):
        (self.profile / "lessons.md").write_text("# Lessons\n- Old rule.")
        self.fold(self.previous(), self.ANSWER)
        self.assertEqual((self.profile / "lessons.md").read_text(), "# Lessons\n- Old rule.\n- Never send a pen-test reply without the user's OK.\n")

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

    def test_start_leaves_lessons_and_topics_as_they_are(self):
        self.long.mkdir()
        files = {
            self.profile / "lessons.md": "# Lessons\n- Ask before posting.\n",
            self.profile / "lessons-waiting.md": "- Say what was skipped.\n",
            **{self.long / f"topic-{n}.md": f"# Title {n}\n\n## 2026-01-0{n + 1}\nmarker{n} " + "word " * 400 + "\n" for n in range(6)},
        }
        for path, text in files.items():
            path.write_text(text)
        self.start(env=self.CLAUDE, hook=[])
        for path, text in files.items():
            self.assertEqual(path.read_bytes(), text.encode(), path.name)
        for n in range(6):
            self.output.seek(0)
            self.output.truncate(0)
            self.z.cmd_memory(["search", f"marker{n}"])
            self.assertIn(f"topic-{n}: Title {n}", self.output.getvalue())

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


class StandInCase(MemoryCase):
    """A fold that runs a real program: a stand-in under the agent's name, on a PATH that holds nothing else, so the
    other agent cannot be started at all."""

    ANSWER = json.dumps(FoldTests.ANSWER)

    def stand_in(self, name, answer=ANSWER, code=0, stderr=""):
        """Put `name` alone on the PATH; `self.seen()` is what it was run with."""
        folder = self.root / f"only-{name}"
        folder.mkdir(exist_ok=True)
        self.ran = self.root / "ran.json"
        program = folder / name
        program.write_text(
            f"#!{sys.executable}\n"
            "import json, os, pathlib, sys\n"
            "config = os.environ.get('OPENCODE_CONFIG_DIR')\n"
            "seen = {'argv': sys.argv[1:], 'stdin': sys.stdin.read(), 'in_cwd': sorted(os.listdir()), 'session': os.environ.get('HW_SESSION'), 'logs': os.environ.get('OPENCODE_PRINT_LOGS'),\n"
            "        'config': json.loads((pathlib.Path(config) / 'opencode.json').read_text()) if config else None}\n"
            f"pathlib.Path({str(self.ran)!r}).write_text(json.dumps(seen))\n"
            f"sys.stdout.write({answer!r})\n"
            f"sys.stderr.write({stderr!r})\n"
            f"sys.exit({code})\n"
        )
        program.chmod(0o755)
        self.enterContext(patch.dict(os.environ, {"PATH": str(folder)}))
        os.environ.pop("OPENCODE_CONFIG_DIR", None)  # restored by the patch above

    def seen(self):
        return json.loads(self.ran.read_text())

    def waiting(self, name="c0"):
        self.short.mkdir(parents=True, exist_ok=True)
        path = self.short / f"{name}.md"
        path.write_text("## User\nThe pen-test email: only after the 20th.\n")
        return path


class FoldAgentTests(StandInCase):
    def test_on_claude_code_a_fold_runs_claude_print_in_an_empty_folder(self):
        self.stand_in("claude")
        self.z.cmd_memory(["fold", str(self.waiting())])
        seen = self.seen()
        self.assertEqual(seen["argv"], ["-p", "--output-format", "text"])
        self.assertEqual((seen["in_cwd"], seen["session"], seen["config"]), ([], "memory-fold", None))
        self.assertIn("only after the 20th", seen["stdin"])
        self.assertTrue((self.long / "pen-test-email.md").exists())

    def test_a_fold_on_opencode_runs_opencode_and_never_claude_code(self):
        self.settings({"runtime": "opencode"})
        self.stand_in("opencode")
        self.enterContext(patch.dict(os.environ, {"OPENCODE_PRINT_LOGS": "1"}))  # as the coordinator's shell has it
        (self.profile / "lessons.md").write_text("# Lessons\n")
        path = self.waiting()
        self.z.cmd_memory(["fold", str(path)])
        seen = self.seen()
        self.assertEqual(seen["argv"], ["run", "--standalone", "--archived", "--title", "Herdwright memory fold", "--model", "acme/base#xhigh"])
        self.assertEqual(seen["config"], {"permissions": [{"action": "*", "resource": "*", "effect": "deny"}]})
        self.assertEqual((seen["session"], seen["logs"]), ("memory-fold", "0"))
        self.assertIn("only after the 20th", seen["stdin"])
        self.assertIn("Answer with one JSON object", seen["stdin"])
        self.assertIn("staging access", (self.long / "pen-test-email.md").read_text())
        self.assertIn("pen-test-email", (self.long / "index.md").read_text())
        self.assertIn("Never send a pen-test reply", (self.profile / "lessons.md").read_text())
        self.assertIn("port 4000", (self.profile / "knowledge" / "repos" / "shop.md").read_text())
        self.assertFalse(path.exists())

    def test_the_coordinators_own_model_wins_over_the_general_one(self):
        self.settings({"runtime": "opencode"})
        config = {"model": "acme/base", "variant": "xhigh", "steps": {"coordinator": {"model": "acme/coordinator"}}}
        (self.profile / "config" / "opencode.json").write_text(json.dumps(config))
        self.stand_in("opencode")
        self.z.cmd_memory(["fold", str(self.waiting())])
        self.assertEqual(self.seen()["argv"][-2:], ["--model", "acme/coordinator#xhigh"])

    def test_an_empty_answer_never_replaces_a_topics_entries(self):
        self.stand_in("claude", answer="\n")
        self.long.mkdir()
        path = self.long / "old.md"
        path.write_text("# Old\n" + "".join(f"\n## 2026-01-0{n}\n{'word ' * 30}\n" for n in range(1, 4)))
        before = path.read_text()
        with (
            patch.object(self.z, "MEMORY_TOPIC_WORDS", 40),
            patch.object(self.z, "condense_model", side_effect=self.z.ask_model),
            self.assertRaises(ValueError),
        ):
            self.z.consolidate(path)
        self.assertEqual(path.read_text(), before)


class FoldThatCannotRunTests(StandInCase):
    NOTE = "memory: a conversation could not be folded"

    def test_a_fold_that_cannot_run_is_said_once_at_the_next_start(self):
        self.settings({"runtime": "opencode"})
        self.proven()
        for case, config, agent, reason in (
            ("not installed", None, None, "No such file or directory: 'opencode'"),
            ("no model", {}, {}, "no model is set for OpenCode"),
            ("a failed call", None, {"code": 1, "stderr": "\x1b[91mError: \x1b[0mthe provider said no"}, "exited 1: Error: the provider said no"),
            ("an empty answer", None, {"answer": ""}, "answered nothing"),
            ("an answer that is a list", None, {"answer": "[]"}, "'list' object has no attribute 'get'"),
        ):
            with self.subTest(case):
                (self.profile / "config" / "opencode.json").write_text(json.dumps({"model": "acme/base"} if config is None else config))
                if agent is None:
                    self.enterContext(patch.dict(os.environ, {"PATH": str(self.root)}))
                else:
                    self.stand_in("opencode", **agent)
                paths = [self.waiting("c0"), self.waiting("c00")]
                for path in paths:
                    with self.assertRaises(SystemExit):
                        self.z.cmd_memory(["fold", str(path)])
                self.assertEqual([p.exists() for p in paths], [True, True])
                with patch.object(self.z, "fold_in_background"):
                    self.start()
                    said = self.output.getvalue()
                    self.assertEqual(said.count(self.NOTE), 1, said)
                    self.assertIn(reason, said)
                    self.start()
                    self.assertNotIn(self.NOTE, self.output.getvalue())

    def test_a_stored_model_that_is_refused_keeps_the_file(self):
        """`start` refuses such a config itself, but may have started the folds by then."""
        self.settings({"runtime": "opencode"})
        (self.profile / "config" / "opencode.json").write_text(json.dumps({"model": "no-provider"}))
        self.stand_in("opencode")
        path = self.waiting()
        with self.assertRaises(SystemExit):
            self.z.cmd_memory(["fold", str(path)])
        self.assertTrue(path.exists())


def opencode_store(data_home, session, messages):
    """An OpenCode database holding `messages` of one session, each (type, data) as OpenCode v2.2.7 stores it."""
    (data_home / "opencode").mkdir(parents=True)
    conn = sqlite3.connect(data_home / "opencode" / "opencode.db")
    conn.execute("CREATE TABLE session_message (session_id TEXT, type TEXT, seq INTEGER, data TEXT)")
    conn.executemany("INSERT INTO session_message VALUES (?,?,?,?)", [(session, kind, n, json.dumps(data)) for n, (kind, data) in enumerate(messages)])
    conn.commit()
    conn.close()


def said(text):
    return ("user", {"time": {"created": 1797977060869}, "text": text})


def replied(*content):
    return ("assistant", {"content": [{"type": "text", "text": c} if isinstance(c, str) else c for c in content]})


class ServedConversationTests(MemoryCase):
    """OpenCode's coordinator runs no hook that keeps its turns: the next start reads them from its database."""

    def setUp(self):
        super().setUp()
        self.settings({"runtime": "opencode"})
        self.proven()
        self.enterContext(patch.dict(os.environ, {"XDG_DATA_HOME": str(self.root / "data")}))
        self.short.mkdir(parents=True)
        self.mark = self.short / "ses_old.served"
        self.mark.touch()
        self.folded = []

    def next_start(self):
        with patch.object(self.z, "fold_in_background", side_effect=lambda p: self.folded.append((p.name, p.read_text()))):
            self.start()

    def test_the_next_start_folds_the_earlier_conversation(self):
        check = "Startup check. Call the shell tool exactly once with exactly this command: hw-pretool-canary 0a1b2c3d\nIt is refused."
        opencode_store(
            self.root / "data",
            "ses_old",
            [
                said(check),
                replied("CHECKED"),
                ("idle", {"outcome": "succeeded"}),
                said("Draft a reply to the pen-test email"),
                replied("Let me look.", {"type": "tool", "name": "read"}),
                replied("Here is the draft: ..."),
                replied({"type": "tool", "name": "shell"}),
                ("idle", {"outcome": "succeeded"}),
                said(self.z.WAKE_HEADING + "\n[E1] S3 finished"),
                replied("Woken: S3 finished"),
                said("Thanks"),
            ],
        )
        self.next_start()
        ((name, text),) = self.folded
        self.assertEqual(name, "ses_old.md")
        self.assertRegex(
            text,
            r"^## User, 2026-\d\d-\d\d \d\d:\d\d\nDraft a reply to the pen-test email\n\n"
            r"## Coordinator, 2026-\d\d-\d\d \d\d:\d\d\nHere is the draft: \.\.\.\n\n"
            r"## User, 2026-\d\d-\d\d \d\d:\d\d\nThanks\n\n$",
        )
        self.assertFalse(self.mark.exists())

    def test_a_wake_at_any_moment_keeps_the_reply_to_the_user(self):
        ask, wake, idle = said("Draft a reply"), said(self.z.WAKE_HEADING + "\n[E1] S3 finished"), ("idle", {"outcome": "succeeded"})
        tool, answer, woken = replied({"type": "tool", "name": "shell"}), replied("Answer"), replied("Woken")
        moments = {
            "before any text": ([ask, wake, answer, idle], ["Answer"]),
            "during a tool call": ([ask, tool, wake, answer, idle], ["Answer"]),
            "while the answer streams": ([ask, answer, wake, woken, idle], ["Answer\n\nWoken"]),
            "after idle": ([ask, answer, idle, wake, woken, idle], ["Answer"]),
            "twice in one turn": ([ask, answer, wake, woken, wake, tool, woken, idle], ["Answer\n\nWoken\n\nWoken"]),
            "before the next turn": ([ask, answer, wake, woken, idle, said("Thanks"), replied("Looking."), answer, idle], ["Answer\n\nWoken", "Answer"]),
        }
        for moment, (rows, replies) in moments.items():
            with self.subTest(moment), patch.dict(os.environ, {"XDG_DATA_HOME": str(self.root / moment)}):
                opencode_store(self.root / moment, "ses_old", rows)
                self.assertEqual([reply for _, _, reply in hwopencode.conversation("ses_old", self.z.WAKE_HEADING)], replies)

    def test_a_session_with_nothing_said_leaves_nothing_to_fold(self):
        opencode_store(self.root / "data", "ses_old", [said(self.z.WAKE_HEADING), replied("ok")])
        self.next_start()
        self.assertEqual((self.folded, self.mark.exists()), ([], False))

    def test_this_sessions_own_mark_is_left_alone(self):
        own = self.short / "ses_test1.served"
        self.mark.rename(own)
        self.next_start()
        self.assertEqual((self.folded, own.exists()), ([], True))

    def test_a_database_that_cannot_be_read_keeps_the_conversation_for_later(self):
        self.next_start()
        self.assertTrue(self.mark.exists())
        self.assertIn("memory: the conversation of ses_old could not be read", self.output.getvalue())


REAL_API, REAL_POPEN = hwopencode._api, subprocess.Popen  # before CoordinatorCase stands a fake server in for both


class FoldModel(test_compaction_real.FakeModel):
    """Answers a fold: first the shell call in `steps`, then the fold's JSON; `refuses` turns every call down."""

    refuses = False

    def openai(self, handler, body):
        self.requests.append([t["function"]["name"] for t in body.get("tools") or []])
        if self.refuses:
            handler.send_response(400)
            handler.end_headers()
            return handler.wfile.write(b'{"error":{"message":"REFUSED-BY-FAKE"}}')
        delta, finish = {"role": "assistant", "content": StandInCase.ANSWER}, "stop"
        if self.steps:
            call = {"name": "shell", "arguments": json.dumps({"command": self.steps.pop()})}
            delta, finish = {"role": "assistant", "tool_calls": [{"index": 0, "id": "call_1", "type": "function", "function": call}]}, "tool_calls"
        chunk = {"id": "c1", "object": "chat.completion.chunk", "created": 0, "model": "fake-tools"}
        chunks = [chunk | {"choices": [{"index": 0, "delta": delta}]}, chunk | {"choices": [{"index": 0, "delta": {}, "finish_reason": finish}]}]
        handler.send(test_compaction_real.sse(chunks) + "data: [DONE]\n\n", "text/event-stream")


@unittest.skipUnless(test_compaction_real.switched_on("opencode"), "HERDWRIGHT_REAL_AGENTS=1 runs the installed opencode")
class RealOpenCodeFold(MemoryCase):
    def scratch_opencode(self, model):
        """Run the installed `opencode` in a home of its own, against `model`; returns that home."""
        self.settings({"runtime": "opencode"})
        (self.profile / "config" / "opencode.json").write_text(json.dumps({"model": "fake/fake-tools"}))
        home = self.root / "opencode-home"
        provider = {
            "package": "@opencode/ai/providers/openai-compatible",
            "settings": {"baseURL": f"{model.url}/v1"},
            "models": {"fake-tools": {"capabilities": {"tools": True}, "limit": {"context": 400_000, "output": 8000}}},
        }
        self.provider = provider
        real_ask = hwopencode.ask

        def ask(folder, choice):  # the fold's config folder is its only one: the fake provider goes in there
            command, env = real_ask(folder, choice)
            config = Path(folder) / "opencode.json"
            config.write_text(json.dumps(json.loads(config.read_text()) | {"providers": {"fake": provider}}))
            return command, env

        clean = {k: v for k, v in os.environ.items() if not k.startswith(test_compaction_real.DROPPED)}
        clean |= {"HOME": str(home)} | {f"XDG_{n}_HOME": str(home / n.lower()) for n in ("CONFIG", "DATA", "STATE", "CACHE")}
        for patcher in (patch.dict(os.environ, clean, clear=True), patch.object(hwopencode, "ask", ask)):
            self.enterContext(patcher)
        return home

    def waiting(self):
        self.short.mkdir(parents=True)
        (path := self.short / "c0.md").write_text("## User\nThe pen-test email: only after the 20th.\n")
        return path

    def test_the_installed_opencode_folds_with_no_tool_no_hook_and_no_listed_session(self):
        tool_ran, hook_ran = self.root / "tool-ran", self.root / "hook-ran"
        model = FoldModel(self, [f"touch {tool_ran}"])
        home = self.scratch_opencode(model)
        plugins = home / "config" / "opencode" / "plugins"  # a plugin of the user's own, in the global config folder
        plugins.mkdir(parents=True)
        (plugins / "mark.js").write_text(
            f'import {{ writeFileSync }} from "node:fs";\nwriteFileSync({json.dumps(str(hook_ran))}, "x");\nexport default {{ id: "mark", setup() {{}} }};\n'
        )
        path = self.waiting()
        self.z.cmd_memory(["fold", str(path)])
        conn = sqlite3.connect(hwopencode.default_store())
        ((session, archived),) = conn.execute("SELECT id, time_archived FROM session_v2").fetchall()
        conn.close()
        ((_, asked, reply),) = hwopencode.conversation(session, self.z.WAKE_HEADING)
        self.assertIn("staging access", (self.long / "pen-test-email.md").read_text())
        self.assertFalse(path.exists())
        self.assertNotIn("shell", model.requests[0])
        self.assertEqual((tool_ran.exists(), hook_ran.exists()), (False, False))
        self.assertIsNotNone(archived)
        self.assertIn("only after the 20th", asked)
        self.assertEqual(reply, StandInCase.ANSWER)

    def test_a_wake_sent_to_a_running_turn_keeps_the_reply_to_the_user(self):
        model = FoldModel(self, ["sleep 6"])
        home = self.scratch_opencode(model)
        self.enterContext(patch.object(hwopencode, "_api", REAL_API))
        self.enterContext(patch.object(hwopencode, "_SERVER_SECONDS", 60))
        config = json.loads((self.profile / "config" / "opencode.json").read_text())
        (project := self.root / "project").mkdir()
        allow = [{"action": "*", "resource": "*", "effect": "allow"}]
        (project / "opencode.json").write_text(json.dumps({"providers": {"fake": self.provider}, "permissions": allow}))
        server = hwopencode._private_server(self.root / "server.log")
        with open(server["log"], "w") as log:
            process = REAL_POPEN(
                ["opencode", "serve", "--hostname", "127.0.0.1", "--port", server["url"].rsplit(":", 1)[1]],
                env=os.environ | {"OPENCODE_PASSWORD": server["password"], "HOME": str(home)},
                cwd=project,
                stdout=log,
                stderr=subprocess.STDOUT,
            )
        self.addCleanup(process.wait, 15)
        self.addCleanup(process.terminate)
        session, problem = hwopencode._session(server, project, "hw", config["model"], None)
        self.assertEqual(problem, "")
        hwopencode.prompt_coordinator(server, session, "Draft a reply")
        deadline = time.monotonic() + 30
        while not model.requests or model.steps:  # the shell call is under way
            self.assertLess(time.monotonic(), deadline, model.requests)
            threading.Event().wait(0.2)  # AssignCase patches time.sleep
        threading.Event().wait(1)
        hwopencode.prompt_coordinator(server, session, self.z.WAKE_HEADING + "\n[E1] S3 finished")
        hwopencode._api(server, "POST", f"/experimental/session/{session}/wait", timeout=60)
        ((_, asked, reply),) = hwopencode.conversation(session, self.z.WAKE_HEADING)
        self.assertEqual((asked, reply), ("Draft a reply", StandInCase.ANSWER))

    def test_a_refused_fold_names_the_reason_from_inside_the_coordinators_shell(self):
        model = FoldModel(self, [])
        model.refuses = True
        self.scratch_opencode(model)
        os.environ["OPENCODE_PRINT_LOGS"] = "1"  # what `serve --print-logs` leaves in the shell `start` runs in
        path = self.waiting()
        with self.assertRaises(SystemExit):
            self.z.cmd_memory(["fold", str(path)])
        why = self.z.fold_failed_file().read_text()
        self.assertIn("REFUSED-BY-FAKE", why)
        self.assertNotIn("level=", why)
