"""A use record (T481): counts rounds ("folds") and when each key was last used, so what is never used can be
forgotten. Plain code, no model; it knows nothing of what a key names, only the file it is kept in."""

import sqlite3
from pathlib import Path


class UseRecord:
    def __init__(self, path):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        with self._open() as conn:
            conn.execute("CREATE TABLE IF NOT EXISTS rounds(only_row INTEGER PRIMARY KEY CHECK (only_row = 1), folds INTEGER)")
            conn.execute("INSERT OR IGNORE INTO rounds VALUES (1, 0)")
            conn.execute("CREATE TABLE IF NOT EXISTS used(key TEXT PRIMARY KEY, last_used_fold INTEGER)")

    def _open(self):
        # a connection is a transaction: `with` commits it, so a concurrent fold and read never lose a count
        return sqlite3.connect(self.path, timeout=30)

    def count_fold(self):
        with self._open() as conn:
            conn.execute("UPDATE rounds SET folds = folds + 1")

    def mark_used(self, keys):
        with self._open() as conn:
            conn.executemany("INSERT OR REPLACE INTO used VALUES (?, (SELECT folds FROM rounds))", [(k,) for k in keys])

    def idle_folds(self, key):
        """Folds since `key` was last used; a key never seen starts counting now."""
        return self.idle_of([key])[key]

    def forgotten(self, keys, after):
        """The keys among `keys` idle for `after` folds or more."""
        return {key for key, idle in self.idle_of(keys).items() if idle >= after}

    def idle_of(self, keys):
        """{key: idle folds} for every key, recording the unseen ones at the current fold."""
        with self._open() as conn:
            conn.executemany("INSERT OR IGNORE INTO used VALUES (?, (SELECT folds FROM rounds))", [(k,) for k in keys])
            idle = dict(conn.execute("SELECT key, folds - last_used_fold FROM used, rounds"))
        return {key: idle[key] for key in keys}
