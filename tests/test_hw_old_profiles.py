"""A profile and a database saved from an older release must open in the new code: the saved ones, and the generator that
makes them (`tests/old_profiles/make.py`).

`tests/old_profiles/<tag>/` holds what the release's own `bin/hw` wrote: `profile/...` (every file but `.cache/` and the
database) and `hw.sql` (a dump of its `db/hw.db`), with paths as `/saved` and one fixed timestamp. Nothing here reads a
tag: the saved files are committed, so a clone without tags runs the same tests."""

import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import textwrap
import unittest
from importlib.machinery import SourceFileLoader
from importlib.util import module_from_spec, spec_from_loader
from pathlib import Path

from _e2e import World

HOME = Path(__file__).resolve().parents[1]
SAVED = HOME / "tests" / "old_profiles"
TAGS = ("v0.1.0", "v0.2.0")
loader = SourceFileLoader("make_saved_profile", str(SAVED / "make.py"))
make = module_from_spec(spec_from_loader(loader.name, loader))
loader.exec_module(make)

# the tables of the release, as its `bin/hw` SCHEMA wrote them (plus the columns its own `db()` added to an old file)
TABLES = {
    "tasks": ["id", "title", "ticket", "worktype", "description", "status", "size", "token_cap", "created_at", "updated_at"],
    "sessions": [
        "id",
        "task_id",
        "repo",
        "base",
        "branch",
        "worktree",
        "agent",
        "workspace_id",
        "pane_id",
        "claude_session_id",
        "pr_url",
        "status",
        "external",
        "model",
        "effort",
        "brief",
        "pr_state",
        "pr_seen",
        "scratch",
        "created_at",
        "updated_at",
        "summary",
        "hat",
        "verdict",
        "verdict_tree",
        "plan",
        "core_start",
    ],
    "questions": ["id", "task_id", "session_id", "question", "answer", "status", "asked_at", "answered_at", "delivered_at"],
    "events": ["id", "task_id", "ts", "kind", "text"],
}
SEEDED = {"tasks": 2, "sessions": 2, "questions": 2, "events": 7}


def restored(tag, folder):
    """The saved profile of `tag` as a user has it: its files and `db/hw.db` made from the dump."""
    profile = Path(folder) / "profile"
    for path in (SAVED / tag / "profile").rglob("*"):
        if path.is_file():
            (profile / path.relative_to(SAVED / tag / "profile")).parent.mkdir(parents=True, exist_ok=True)
            (profile / path.relative_to(SAVED / tag / "profile")).write_bytes(path.read_bytes())
    (profile / "db").mkdir(exist_ok=True)
    conn = sqlite3.connect(profile / "db" / "hw.db")
    conn.executescript((SAVED / tag / "hw.sql").read_text())
    conn.close()
    return profile


class SavedProfileTests(unittest.TestCase):
    def test_each_release_has_its_saved_profile_and_database(self):
        for tag in TAGS:
            with self.subTest(tag):
                for name in (
                    "hw.sql",
                    "profile/profile.md",
                    "profile/rules.md",
                    "profile/lessons.md",
                    "profile/config/settings.json",
                    "profile/config/projects.json",
                ):
                    self.assertTrue((SAVED / tag / name).is_file(), f"{tag}: {name} is not saved: python3 tests/old_profiles/make.py {tag}")

    def test_the_database_holds_the_tables_of_its_release_and_the_seeded_rows(self):
        for tag in TAGS:
            with self.subTest(tag), tempfile.TemporaryDirectory() as folder:
                conn = sqlite3.connect(restored(tag, folder) / "db" / "hw.db")
                self.assertEqual({t: [c[1] for c in conn.execute(f"PRAGMA table_info({t})")] for t in TABLES}, TABLES, tag)
                self.assertEqual({t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in TABLES}, SEEDED, tag)
                self.assertEqual([r[0] for r in conn.execute("SELECT title FROM tasks ORDER BY id")], ["Add the digest", "Tidy the settings"])
                conn.close()

    def test_the_settings_are_the_ones_the_release_stored(self):
        for tag in TAGS:
            with self.subTest(tag):
                settings = json.loads((SAVED / tag / "profile" / "config" / "settings.json").read_text())
                self.assertEqual(
                    {k: settings[k] for k in ("setup_pending", "plan_approval", "assistant_name")},
                    {"setup_pending": True, "plan_approval": True, "assistant_name": "Maple"},
                )

    def test_the_tables_are_those_of_the_tag(self):
        for tag in TAGS:
            if subprocess.run(["git", "-C", str(HOME), "rev-parse", "-q", "--verify", f"refs/tags/{tag}"], capture_output=True).returncode:
                self.skipTest(f"{tag} is not a tag of this clone")  # a clone without tags checks the saved files only
            schema = subprocess.run(["git", "-C", str(HOME), "show", f"{tag}:bin/hw"], capture_output=True, text=True, check=True).stdout
            made = re.search(r'^SCHEMA = """(.*?)"""', schema, re.S | re.M).group(1)
            conn = sqlite3.connect(":memory:")
            conn.executescript(made)
            with self.subTest(tag), tempfile.TemporaryDirectory() as folder:
                saved = sqlite3.connect(restored(tag, folder) / "db" / "hw.db")
                for table in TABLES:  # what the release's SCHEMA creates is in the saved table (a later column is added by its `db()`)
                    schema_columns = [c[1] for c in conn.execute(f"PRAGMA table_info({table})")]
                    saved_columns = [c[1] for c in saved.execute(f"PRAGMA table_info({table})")]
                    self.assertEqual(saved_columns[: len(schema_columns)], schema_columns, f"{tag} {table}")
                saved.close()

    def test_no_saved_file_holds_a_machine_path_an_email_or_a_deny_listed_term(self):
        for tag in TAGS:
            with self.subTest(tag):
                texts = {p.relative_to(SAVED / tag).as_posix(): p.read_text() for p in (SAVED / tag).rglob("*") if p.is_file()}
                self.assertGreater(len(texts), 10)
                self.assertEqual(make.leaks(texts, make.deny_terms()), {})


# What a user's coordinator reads from a profile: each command exits 0 and prints no traceback.
READS = [
    ["start"],
    ["status", "--brief"],
    ["status", "--full"],
    ["task", "list"],
    ["task", "show", "1"],
    ["task", "show", "2"],
    ["q", "list"],
    ["q", "show", "1"],
    ["q", "show", "2"],
    ["next"],
    ["session", "list"],
    ["queue", "list"],
    ["doctor"],
    ["paths"],
    ["configure"],
    ["name"],
    ["runtime"],
    ["lock", "status"],
    ["memory", "search", "digest"],
]
# Commands of `bin/hw` (COMMANDS) that are not in READS, and where they are checked instead or why they are left out.
# What each shows of the saved profile (the open question only: `q list` lists open ones; the answered one is `q show 1`).
SHOWS = {
    "task list": ["Add the digest", "Tidy the settings"],
    "q list": ["Should it mention parked tasks?"],
    "q show 1": ["Which day does the digest cover?", "The day before."],
    "name": ["Maple"],
    "runtime": ["claude"],  # the saved profile stores none: the install's default
    "configure": ["claude-test", "high", "3 open Claude Code sessions", "plan approval on:"],
    "task show 1": ["Add the digest", "build-t1", "review-t1"],
}
ELSEWHERE = {c: "written to a saved profile below (WriteOnSavedProfileTests)" for c in ("task", "q", "log", "name", "configure", "setup-done", "ack")}
ELSEWHERE |= {
    c: "needs a live herdr pane or agent session: tests/test_e2e_*.py and test_hw_assign.py run it in the fake world"
    for c in ("spawn", "prompt", "relay", "relay-post", "close", "watch", "hook", "coordinator", "open")
}
ELSEWHERE |= {
    c: "acts on a repo's worktree and plan files, which a saved profile has none of (its sessions are closed)"
    for c in ("plan", "gate", "merge", "brief", "landed", "closed-work-check", "repo")
}
ELSEWHERE |= {
    "board": "serves for ever: its data is read below (BOARD_DATA)",
    "first-run": "refuses a profile that exists: it is for a new user",
    "help": "reads no profile",
}
READ_FIRST_WORDS = {args[0] for args in READS}
PROGRAM = os.environ.get("FAKE_HW_PROGRAM")  # another checkout's bin/hw, to open the saved profiles with it (BreakingChangeIsCaughtTests)
BOARD_DATA = """
import importlib.machinery, importlib.util, json, sys
loader = importlib.machinery.SourceFileLoader("hw", sys.argv[1])
hw = importlib.util.module_from_spec(importlib.util.spec_from_loader("hw", loader))
loader.exec_module(hw)
print(json.dumps(eval(sys.argv[2])))
"""


class SavedProfileCase(unittest.TestCase):
    """A world whose profile is the saved one of `TAG`, opened by the current code (or the checkout FAKE_HW_PROGRAM names)."""

    TAG = None

    def setUp(self):
        self.w = World(self)
        self.w.profile = restored(self.TAG, self.w.root / "saved")
        if PROGRAM:
            self.w.env = lambda coordinator=None, env=self.w.env: env(coordinator) | {"FAKE_HW_PROGRAM": PROGRAM}
        self.database = self.w.profile / "db" / "hw.db"
        self.saved_rows, self.saved_columns = self.rows(), self.columns()
        self.saved_files = self.files()

    def rows(self):
        conn = sqlite3.connect(self.database)
        conn.row_factory = sqlite3.Row
        rows = {t: [dict(r) for r in conn.execute(f"SELECT * FROM {t} ORDER BY id")] for t in TABLES}
        conn.close()
        return rows

    def columns(self):
        conn = sqlite3.connect(self.database)
        columns = {t: [c[1] for c in conn.execute(f"PRAGMA table_info({t})")] for t in TABLES}
        conn.close()
        return columns

    def files(self):
        """What a user wrote by hand and a release must not touch: the profile's notes, rules, lessons and briefs."""
        folder = self.w.profile
        return {
            p.relative_to(folder).as_posix(): p.read_bytes()
            for p in sorted(folder.rglob("*"))
            if p.is_file() and p.relative_to(folder).parts[0] in ("profile.md", "rules.md", "lessons.md", "briefs")
        }

    def settings(self):
        return json.loads((self.w.profile / "config" / "settings.json").read_text())

    def run_all(self, commands):
        """Each command of `commands` as its own subtest; returns {command: result}."""
        results = {}
        for args in commands:
            with self.subTest(self.TAG + " " + " ".join(args)):
                results[" ".join(args)] = r = self.w.hw(*args, check=False)
                self.assertEqual(r.returncode, 0, f"bin/hw {' '.join(args)}\n{r.stdout}{r.stderr}")
                self.assertNotIn("Traceback", r.stdout + r.stderr, f"bin/hw {' '.join(args)}")
                for text in SHOWS.get(" ".join(args), ()):
                    self.assertIn(text, r.stdout, f"bin/hw {' '.join(args)} does not show {text!r}")
        return results

    def in_hw(self, expression):
        """The value of a Python expression about the loaded `bin/hw`, as the board's server sees it."""
        r = subprocess.run(
            [sys.executable, "-c", BOARD_DATA, PROGRAM or str(HOME / "bin" / "hw"), expression], env=self.w.env(), capture_output=True, text=True
        )
        self.assertEqual((r.returncode, "Traceback" in r.stderr), (0, False), r.stdout + r.stderr)
        return json.loads(r.stdout)


class OpenedBy(SavedProfileCase):
    def test_every_read_command_opens_the_saved_profile(self):
        self.run_all(READS)

    def test_the_board_opens_the_saved_profile(self):
        self.assertIn("Add the digest", json.dumps(self.in_hw("hw.board_data_now()")))

    def test_every_command_is_read_here_or_named_with_its_reason(self):
        commands = set(self.in_hw("sorted(hw.COMMANDS)"))
        self.assertEqual(
            commands - READ_FIRST_WORDS - set(ELSEWHERE), set(), "a new command of bin/hw: read it in READS on a saved profile, or name its reason in ELSEWHERE"
        )
        self.assertEqual((READ_FIRST_WORDS | set(ELSEWHERE)) - commands, set(), "a command that bin/hw no longer has")


class NothingLostTests(SavedProfileCase):
    def test_opening_the_profile_loses_no_row_setting_or_file(self):
        self.run_all(READS)
        self.in_hw("hw.board_data_now()")
        after_columns = self.columns()
        for table, columns in self.saved_columns.items():
            self.assertLessEqual(set(columns), set(after_columns[table]), f"{self.TAG}: a column of {table} is gone")
        for table, rows in self.saved_rows.items():
            kept = [{c: r[c] for c in self.saved_columns[table]} for r in self.rows()[table][: len(rows)]]
            self.assertEqual(kept, rows, f"{self.TAG}: a saved row of {table} changed")
        saved = json.loads((SAVED / self.TAG / "profile" / "config" / "settings.json").read_text())
        self.assertEqual({k: v for k, v in self.settings().items() if k in saved}, saved)
        self.assertEqual(self.files(), self.saved_files)


class NoTeamAddedTests(SavedProfileCase):
    """T522: opening an old profile adds nothing of the removed team mode."""

    def test_an_old_profile_gains_no_team_column_table_file_or_setting(self):
        self.run_all(READS)
        # the columns added since these profiles were saved: terminal_id (T533), leftover_accepted (T537)
        self.assertEqual(self.columns()["sessions"], [*self.saved_columns["sessions"], "leftover_accepted", "terminal_id"], self.TAG)
        conn = sqlite3.connect(self.database)
        self.assertEqual(conn.execute("SELECT name FROM sqlite_master WHERE name LIKE 'team_chat%'").fetchall(), [])
        conn.close()
        self.assertFalse((self.w.profile / "team").exists())
        self.assertNotIn("team_mode", self.settings())


class TeamDataKeptTests(SavedProfileCase):
    """T522: a profile that had a team opens, and keeps every file, column and setting the team left; its message table
    is dropped after a copy that keeps the rows."""

    def seed(self):
        team = self.w.profile / "team"
        (team / "maya").mkdir(parents=True)
        (team / "maya.md").write_text("---\nname: Maya\nroles: all\n---\nYou are brisk.\n")
        (team / "maya" / "learnings.md").write_text("2026-12-01 T1 S1: the suite needs npm ci first\n")
        for name, values in (("settings.json", {"team_mode": True}), ("claude.json", {"levels": {"mid": {"effort": "turbo"}}})):
            path = self.w.profile / "config" / name
            path.write_text(json.dumps(json.loads(path.read_text()) | values))
        conn = sqlite3.connect(self.database)
        conn.executescript(
            "CREATE TABLE team_chat_messages (id INTEGER PRIMARY KEY, task_id INTEGER NOT NULL, reply_to INTEGER, speaker TEXT NOT NULL,"
            " text TEXT NOT NULL, ts TEXT NOT NULL);"
            "INSERT INTO team_chat_messages(task_id, speaker, text, ts) VALUES (1, 'maya', 'Starting.', '2026-12-01 10:00');"
            "ALTER TABLE sessions ADD COLUMN teammate TEXT;"
            "UPDATE sessions SET teammate='maya' WHERE id=1;"
            "INSERT INTO events(task_id, ts, kind, text) VALUES (1, '2026-12-01 10:00', 'pin', 'build maya');"
        )
        conn.commit()
        conn.close()

    def kept(self):
        conn = sqlite3.connect(self.database)
        rows = [conn.execute(q).fetchall() for q in ("SELECT teammate FROM sessions", "SELECT * FROM events WHERE kind='pin'")]
        conn.close()
        copies = (self.w.profile / ".cache" / "db-backups").glob("before-old-tables-*.db")
        conn = sqlite3.connect(next(copies, self.database))  # the database until start drops the table, then the copy
        rows.append(conn.execute("SELECT * FROM team_chat_messages").fetchall())
        conn.close()
        team = {p: p.read_bytes() for p in (self.w.profile / "team").rglob("*") if p.is_file()}
        return rows, team, self.settings(), json.loads((self.w.profile / "config" / "claude.json").read_text())

    def test_every_read_command_runs_and_nothing_of_the_team_changes(self):
        self.seed()
        before = self.kept()
        self.run_all(READS)
        self.assertEqual(self.kept(), before)


class WriteOnSavedProfileTests(SavedProfileCase):
    def test_the_write_commands_add_rows_beside_the_saved_ones(self):
        self.w.hw("start")  # takes the lock
        self.assertEqual(self.w.hw("task", "add", "title=Written after the upgrade").stdout, "T3\n")
        self.assertEqual(self.w.hw("q", "add", "3", "Asked after the upgrade?").stdout, "Q3\n")
        self.w.hw("q", "answer", "2", "Yes, parked tasks too.")
        self.w.hw("log", "1", "Noted after the upgrade.")
        self.w.hw("name", "--set", "Ash")
        listed = self.w.hw("task", "list").stdout
        for title in ("Add the digest", "Tidy the settings", "Written after the upgrade"):
            self.assertIn(title, listed)
        self.assertIn("Yes, parked tasks too.", self.w.hw("q", "show", "2").stdout)
        self.assertIn("Asked after the upgrade?", self.w.hw("q", "list").stdout)
        self.assertIn("Noted after the upgrade.", self.w.hw("task", "show", "1").stdout)
        self.assertEqual(self.settings()["assistant_name"], "Ash")
        self.assertEqual(self.settings()["plan_approval"], True)  # the other saved settings stay


for _tag in TAGS:  # one class per saved profile: each runs in a process of its own
    for _case in (OpenedBy, NothingLostTests, WriteOnSavedProfileTests, NoTeamAddedTests, TeamDataKeptTests):
        _name = f"{_case.__name__}_{_tag.replace('.', '_')}"
        globals()[_name] = type(_name, (_case,), {"TAG": _tag, "__module__": __name__, "__qualname__": _name})
for _case in (OpenedBy, NothingLostTests, WriteOnSavedProfileTests, NoTeamAddedTests, TeamDataKeptTests):
    del globals()[_case.__name__]
del _case, _name, _tag  # a leftover name would be collected as a test class itself


def checkout_copy(folder, *edits):
    """A throwaway copy of this checkout's core (not the profile, the app, the docs or the tests) as a git repo, with each
    `(file, old, new)` of `edits` applied: a change someone could make by mistake. Returns its `bin/hw`."""
    names = subprocess.run(
        ["git", "-C", str(HOME), "ls-files", "-z", "--", ".", ":(exclude)profile", ":(exclude)app", ":(exclude)docs", ":(exclude)tests"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    for name in filter(None, names.split("\0")):
        if (HOME / name).is_file():
            (folder / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(HOME / name, folder / name)
    for name, old, new in edits:
        text = (folder / name).read_text()
        assert old in text, f"{name} has no {old!r}: the break no longer applies"
        (folder / name).write_text(text.replace(old, new))
    for step in (["init", "-q", "-b", "main"], ["add", "-A"], ["commit", "-q", "-m", "copy"]):
        subprocess.run(["git", "-C", str(folder), "-c", "user.name=T", "-c", "user.email=t@example.invalid", *step], check=True, capture_output=True)
    return folder / "bin" / "hw"


class BreakingChangeIsCaughtTests(unittest.TestCase):
    """The saved-profile tests run against a copy of the checkout with one deliberate break; they must fail and say which
    profile and command. Run against the copy unbroken the opening tests pass, so the failure is the break's."""

    def saved_profile_tests_on(self, *cases, edits=()):
        """(exit code, output) of the saved profile of v0.1.0's `cases` run on a copy with `edits`."""
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        program = checkout_copy(Path(folder.name), *edits)
        r = subprocess.run(
            [sys.executable, "-B", "-m", "unittest", *(f"test_hw_old_profiles.{c}_v0_1_0" for c in cases)],
            cwd=HOME / "tests",
            env=os.environ | {"FAKE_HW_PROGRAM": str(program)},
            capture_output=True,
            text=True,
        )
        return r.returncode, r.stderr

    def test_the_unbroken_copy_passes(self):
        code, out = self.saved_profile_tests_on("OpenedBy")  # the copy itself works; every class also runs on the real checkout
        self.assertEqual(code, 0, out)

    def test_a_renamed_column_fails_the_commands_that_read_it(self):
        code, out = self.saved_profile_tests_on(
            "OpenedBy", edits=[(f, "answered_at", "resolved_at") for f in ("bin/lib/hwlib.py", "bin/lib/hw/store.py", "bin/lib/hw/tasks.py")]
        )
        self.assertNotEqual(code, 0)
        self.assertRegex(out, r"\[v0\.1\.0 q show 1\]")  # the profile and the command that cannot read the column

    def test_a_settings_key_the_code_stops_reading_fails_the_command_that_shows_it(self):
        code, out = self.saved_profile_tests_on("OpenedBy", edits=[("bin/lib/hwlib.py", 'settings().get("assistant_name")', 'settings().get("display_name")')])
        self.assertNotEqual(code, 0)
        self.assertRegex(out, r"\[v0\.1\.0 name\]")

    def test_a_settings_key_the_code_drops_when_it_writes_fails_the_write_check(self):
        code, out = self.saved_profile_tests_on(
            "WriteOnSavedProfileTests", edits=[("bin/lib/hw/board.py", "merged = seed | read_json(path, {}) | values", "merged = seed | values")]
        )
        self.assertNotEqual(code, 0)
        self.assertIn("WriteOnSavedProfileTests_v0_1_0", out)
        self.assertIn("plan_approval", out)


# A release's `bin/hw` of a few lines: it makes a profile and a database and writes the clock and its own path into them,
# as the real ones do, so the generator has something to normalise.
TINY_HW = textwrap.dedent('''\
    #!/usr/bin/env python3
    import os, sqlite3, sys
    from datetime import datetime
    from pathlib import Path
    profile = Path(os.environ["HW_PROFILE_DIR"])
    command, *args = sys.argv[1:]
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    if command == "first-run":
        (profile / "db").mkdir(parents=True)
        (profile / "config").mkdir()
        (profile / ".cache").mkdir()
        (profile / ".cache" / "hw.lock").write_text(now)
        (profile / "profile.md").write_text(f"Made by `bin/hw first-run` on {datetime.now():%Y-%m-%d} at {profile}\\n")
        conn = sqlite3.connect(profile / "db" / "hw.db")
        conn.executescript("""
            CREATE TABLE events (id INTEGER PRIMARY KEY, task_id INTEGER, ts TEXT NOT NULL, kind TEXT NOT NULL, text TEXT NOT NULL);
            CREATE TABLE sessions (id INTEGER PRIMARY KEY, task_id INTEGER NOT NULL, repo TEXT NOT NULL, base TEXT NOT NULL,
              branch TEXT NOT NULL, worktree TEXT NOT NULL, agent TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'running',
              external INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL, updated_at TEXT NOT NULL);""")
        if (Path(sys.argv[0]).parent / "leak").exists():
            (profile / "profile.md").write_text("write to sam@example.com\\n")
    else:
        conn = sqlite3.connect(profile / "db" / "hw.db")
        conn.execute("INSERT INTO events(ts, kind, text) VALUES (?, ?, ?)", (now, command, " ".join(args)))
    conn.commit()
''')


def git(folder, *args):
    subprocess.run(["git", "-C", str(folder), "-c", "user.name=T", "-c", "user.email=t@example.invalid", *args], check=True, capture_output=True)


class GeneratorTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.repo = self.folder / "release"
        (self.repo / "bin").mkdir(parents=True)
        (self.repo / "bin" / "hw").write_text(TINY_HW)
        git(self.repo, "init", "-q", "-b", "trunk")  # not `main`: the generator's checkout makes its own
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "release")
        git(self.repo, "tag", "v9.9.9")

    def test_it_builds_the_tag_runs_its_commands_and_saves_the_profile_and_the_dump(self):
        out = self.folder / "out"
        names = make.make(self.repo, "v9.9.9", out)
        self.assertEqual(names, sorted(["hw.sql", "profile/profile.md"]))  # no `.cache/`, no database file
        dump = (out / "hw.sql").read_text()
        for command in {args[0] for args in make.COMMANDS[1:]}:
            self.assertIn(f"'{command}'", dump)  # the release's own program ran each command (`first-run` logs none)
        self.assertEqual(dump.count("INSERT INTO \"sessions\""), len(make.SESSIONS))  # the rows no command makes
        self.assertIn(f"'{make.SAVED}/{make.DEMO_REPO}/.worktrees/abc-1'", dump)

    def test_paths_and_timestamps_are_fixed_so_a_second_run_gives_identical_files(self):
        first, second = self.folder / "first", self.folder / "second"
        make.make(self.repo, "v9.9.9", first)
        make.make(self.repo, "v9.9.9", second)
        profile = (first / "profile" / "profile.md").read_text()
        self.assertIn(f"on 2026-01-01 at {make.SAVED}/profile", profile)
        self.assertEqual(
            len(re.findall(r"'2026-01-01 00:00'", (first / "hw.sql").read_text())), len(make.COMMANDS) - 1 + 2 * len(make.SESSIONS)
        )  # one per event, two per session
        self.assertEqual(
            {p.relative_to(first): p.read_bytes() for p in first.rglob("*") if p.is_file()},
            {p.relative_to(second): p.read_bytes() for p in second.rglob("*") if p.is_file()},
        )

    def test_a_file_that_holds_an_email_is_not_written(self):
        (self.repo / "bin" / "leak").write_text("")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "leak")
        git(self.repo, "tag", "v9.9.10")
        out = self.folder / "out"
        with self.assertRaises(SystemExit) as raised:
            make.make(self.repo, "v9.9.10", out)
        self.assertIn("profile/profile.md: an email address", str(raised.exception))
        self.assertFalse(out.exists())


if __name__ == "__main__":
    unittest.main()
