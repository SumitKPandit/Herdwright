"""T481: the use record, a library that counts folds and what is used, knowing nothing of the coordinator's files."""

import tempfile
import unittest
from pathlib import Path

import _load  # noqa: F401  (puts bin/lib on sys.path)

import hwuse


class UseRecordTests(unittest.TestCase):
    def test_idle_folds_count_from_the_last_use(self):
        with tempfile.TemporaryDirectory() as folder:
            record = hwuse.UseRecord(Path(folder) / "use.db")
            record.mark_used(["a"])
            self.assertEqual(record.idle_folds("a"), 0)
            for _ in range(3):
                record.count_fold()
            self.assertEqual(record.idle_folds("a"), 3)
            self.assertEqual(record.idle_folds("unseen"), 0)  # an unseen key starts counting now
            record.count_fold()
            self.assertEqual(record.idle_folds("unseen"), 1)
            record.mark_used(["a"])
            self.assertEqual(record.idle_folds("a"), 0)

    def test_forgotten_names_the_keys_idle_for_the_given_folds_or_more(self):
        with tempfile.TemporaryDirectory() as folder:
            record = hwuse.UseRecord(Path(folder) / "use.db")
            record.mark_used(["old", "used"])
            for _ in range(2):
                record.count_fold()
            record.mark_used(["used"])
            record.count_fold()
            self.assertEqual(record.forgotten(["old", "used", "new"], after=3), {"old"})

    def test_a_record_survives_being_opened_again(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "use.db"
            hwuse.UseRecord(path).mark_used(["a"])
            hwuse.UseRecord(path).count_fold()
            self.assertEqual(hwuse.UseRecord(path).idle_folds("a"), 1)
