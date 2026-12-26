"""Tokens per task, per session and per step, and the coordinator's own use (T349)."""

import builtins
import contextlib
import io
import json
import os
import re
import tempfile
import types
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

import _load  # noqa: F401  (drops a worker session's HW_* variables; puts bin/lib on sys.path)

import hwlib

HOME = Path(__file__).resolve().parents[1]


def assistant(mid, usage, ts="2026-12-11T10:00:00Z"):
    """One Claude Code assistant record (the shape hw-history and the session line read)."""
    return {
        "type": "assistant",
        "timestamp": ts,
        "requestId": f"req-{mid}",
        "message": {
            "id": mid,
            "role": "assistant",
            "model": "model-a",
            "content": [{"type": "text", "text": "ok"}],
            "usage": {"input_tokens": usage[0], "output_tokens": usage[1], "cache_creation_input_tokens": usage[2], "cache_read_input_tokens": usage[3]},
        },
    }


def tokens(i, o, cw, cr):
    return {"input": i, "output": o, "cache_write": cw, "cache_read": cr}


N = r"([0-9.]+[kMG]?)"
FIGURE = re.compile(rf"in {N}\s*·\s*out {N}\s*·\s*cache-write {N}\s*·\s*cache-read {N}\s*·\s*total {N}")


def figures(text):
    """Every token figure in text, as (input, output, cache-write, cache-read, total) in compact form."""
    return FIGURE.findall(text)


# S1 (1M in, 2M out, 300k cache-write, 20M cache-read) + (0, 500k, 0, 10M): the session figure
ONE = ((1_000_000, 2_000_000, 300_000, 20_000_000), (0, 500_000, 0, 10_000_000))
ONE_FIGURE = ("1.0M", "2.5M", "300.0k", "30.0M", "33.8M")


class ProfileCase(unittest.TestCase):
    """A throwaway profile with a task DB and a home holding the transcripts; the fixtures the token tests share."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        for name, value in (("PROFILE_DIR", self.root), ("DB_PATH", self.root / "db" / "hw.db")):
            self.enterContext(patch.object(hwlib, name, value))
        self.home = self.root / "home"  # the user's home: ~/.claude/projects holds the transcripts
        self.enterContext(patch.dict(os.environ, {"HOME": str(self.home)}))
        os.environ.pop("CLAUDE_CONFIG_DIR", None)
        self.z = types.ModuleType("hw")
        self.z.__file__ = str(HOME / "bin/hw")
        with patch.dict(os.environ, {"HW_PROFILE_DIR": str(self.root)}):
            exec(compile((HOME / "bin/hw").read_text(), self.z.__file__, "exec"), self.z.__dict__)
        (self.root / "profile.md").write_text("# Throwaway test profile\n")
        self.output = io.StringIO()
        self.enterContext(contextlib.redirect_stdout(self.output))
        self.enterContext(contextlib.redirect_stderr(self.output))
        self.conn = self.z.db()
        self.addCleanup(self.conn.close)
        (self.root / "config").mkdir()  # these calls carry millions of tokens: compaction (test_hw_compaction) is off
        (self.root / "config" / "settings.json").write_text(json.dumps({"worker_compact_tokens": "off"}))

    # --- fixtures

    def task(self, title="Widget"):
        cur = self.conn.execute("INSERT INTO tasks(title,status,created_at,updated_at) VALUES (?,'active','now','now')", (title,))
        self.conn.commit()
        return cur.lastrowid

    def session(self, task, runtime_id=None, hat="build", status="closed", pane=None):
        worktree = self.root / "worktrees" / f"t{task}"
        cur = self.conn.execute(
            "INSERT INTO sessions(task_id,repo,base,branch,worktree,agent,workspace_id,pane_id,brief,hat,status,"
            "claude_session_id,created_at,updated_at) VALUES (?,'widget','main','feature/w',?,?,'ws',?,?,?,?,?,?,?)",
            (task, str(worktree), f"{hat}-t{task}", pane, str(self.root / "profile.md"), hat, status, runtime_id, self.z.now(), self.z.now()),
        )  # started now: the watcher's stall check has nothing to say
        self.conn.commit()
        return self.conn.execute("SELECT * FROM sessions WHERE id=?", (cur.lastrowid,)).fetchone()

    def transcript(self, s, *usages, subagent=None):
        """Write session s's Claude Code transcript (one message per usage tuple: input, output, cache-write, cache-read)."""
        folder = self.home / ".claude" / "projects" / re.sub(r"[^A-Za-z0-9]", "-", s["worktree"])
        folder.mkdir(parents=True, exist_ok=True)
        rid = s["claude_session_id"]
        (folder / f"{rid}.jsonl").write_text("".join(json.dumps(assistant(f"{rid}-m{n}", u)) + "\n" for n, u in enumerate(usages)))
        if subagent:
            sub = folder / rid / "subagents" / "agent-1.jsonl"
            sub.parent.mkdir(parents=True)
            sub.write_text(json.dumps(assistant(f"{rid}-sub", subagent)) + "\n")
        return folder / f"{rid}.jsonl"


class TokenTests(ProfileCase):
    # --- existing behaviour to protect

    def test_full_status_session_line_shows_its_tokens(self):
        t = self.task()
        s = self.session(t, "rid-1")
        self.transcript(s, (1_000_000, 2_000_000, 300_000, 20_000_000), (0, 500_000, 0, 10_000_000))
        status = self.z.render_status(self.conn, live={})
        line = next(l for l in status.splitlines() if l.startswith(f"- S{s['id']} "))
        self.assertIn(self.z.fmt_usage(tokens(1_000_000, 2_500_000, 300_000, 30_000_000)), line)

    def test_session_line_without_transcript_has_no_token_part(self):
        t = self.task()
        without_id = self.session(t)
        without_file = self.session(t, "rid-gone")
        for s in (without_id, without_file):
            line = self.z.session_line(s, {})
            self.assertTrue(line.startswith(f"- S{s['id']} "), line)
            self.assertNotIn("tokens", line)
            self.assertNotIn("cache-read", line)

    def test_task_set_refuses_an_unknown_field(self):
        t = self.task()
        with patch.object(self.z, "require_lock"), self.assertRaises(SystemExit):
            self.z.cmd_task(["set", f"T{t}", "colour=red"])
        self.assertIn("cannot set 'colour' on a task", self.output.getvalue())
        row = self.conn.execute("SELECT * FROM tasks WHERE id=?", (t,)).fetchone()
        self.assertEqual(row["title"], "Widget")
        self.assertIsNone(self.conn.execute("SELECT * FROM events WHERE task_id=? AND kind='update'", (t,)).fetchone())

    # --- helpers for the scenarios

    def status(self, *args):
        start = len(self.output.getvalue())
        self.z.cmd_status(list(args))
        return self.output.getvalue()[start:]

    def show(self, t):
        start = len(self.output.getvalue())
        self.z.cmd_task(["show", f"T{t}"])
        return self.output.getvalue()[start:]

    def task_line(self, text, t):
        return next(l for l in text.splitlines() if l.strip().startswith(f"T{t} "))

    # --- tokens of each open task in the digest

    def test_digest_line_shows_the_tasks_tokens_kept_apart(self):
        t = self.task()
        self.transcript(self.session(t, "rid-a"), ONE[0])
        self.transcript(self.session(t, "rid-b"), ONE[1])
        self.assertEqual(figures(self.task_line(self.status(), t)), [ONE_FIGURE])

    def test_digest_line_names_sessions_not_counted(self):
        t = self.task()
        self.transcript(self.session(t, "rid-a"), *ONE)
        self.session(t)  # no runtime session id
        line = self.task_line(self.status(), t)
        self.assertEqual(figures(line), [ONE_FIGURE])
        self.assertIn("1 session not counted", line)

    def test_digest_line_without_sessions_has_no_token_part(self):
        t = self.task()
        line = self.task_line(self.status(), t)
        self.assertEqual(figures(line), [])
        self.assertNotIn("cache-read", line)
        self.assertEqual(self.z.task_tokens(self.conn, t)["counted"], 0)

    # --- tokens per session and per step in task show

    def by_step(self, text):
        """{step: figure} from task show's "tokens by step" block."""
        block = text.split("tokens by step", 1)[1].split("questions", 1)[0]
        return {l.split()[0]: f[0] for l in block.splitlines() if (f := figures(l))}

    def test_task_show_lists_tokens_per_session_and_per_step(self):
        t = self.task()
        self.transcript(self.session(t, "rid-p", hat="plan"), (100, 200, 300, 400))
        self.transcript(self.session(t, "rid-b", hat="build"), *ONE)
        self.transcript(self.session(t, "rid-r", hat="review"), (1_000, 2_000, 3_000, 4_000))
        text = self.show(t)
        sessions = [l for l in text.splitlines() if l.startswith("- S")]
        self.assertEqual([figures(l) for l in sessions], [[("100", "200", "300", "400", "1.0k")], [ONE_FIGURE], [("1.0k", "2.0k", "3.0k", "4.0k", "10.0k")]])
        steps = self.by_step(text)
        self.assertEqual(steps["plan"], ("100", "200", "300", "400", "1.0k"))
        self.assertEqual(steps["build"], ONE_FIGURE)
        self.assertEqual(steps["review"], ("1.0k", "2.0k", "3.0k", "4.0k", "10.0k"))
        self.assertEqual(steps["total"], ("1.0M", "2.5M", "303.3k", "30.0M", "33.8M"))

    def test_a_session_without_a_hat_counts_as_build(self):
        t = self.task()
        s = self.session(t, "rid-old")
        self.conn.execute("UPDATE sessions SET hat=NULL WHERE id=?", (s["id"],))
        self.conn.commit()
        self.transcript(s, *ONE)
        self.assertEqual(self.by_step(self.show(t))["build"], ONE_FIGURE)

    def test_subagent_tokens_count_into_their_session(self):
        t = self.task()
        self.transcript(self.session(t, "rid-s"), *ONE, subagent=(0, 0, 0, 1_200_000))
        self.assertEqual(self.by_step(self.show(t))["build"], ("1.0M", "2.5M", "300.0k", "31.2M", "35.0M"))

    # --- a DONE carries its task's total

    def test_done_text_carries_the_task_and_session_tokens(self):
        t = self.task()
        self.transcript(self.session(t, "rid-p", hat="plan"), (1_000, 2_000, 3_000, 4_000))
        s = self.session(t, "rid-b", status="running")
        self.transcript(s, *ONE)
        block = {"kind": "DONE", "items": [], "fields": {"Summary": "Built it", "QA": "ran it"}}
        text = self.z.record_block(self.conn, s, block)
        line = next(l for l in text.splitlines() if l.startswith("Tokens:"))
        self.assertIn(f"task T{t} so far", line)
        self.assertEqual(figures(line), [("1.0M", "2.5M", "303.0k", "30.0M", "33.8M"), ONE_FIGURE])
        self.assertIn("this session", line)

    # --- the coordinator's own use is reported

    def coordinator(self, sid, *usages):
        """A coordinator transcript (in Herdwright's home's project folder) with (timestamp, usage) messages."""
        folder = self.home / ".claude" / "projects" / "-herdwright"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"{sid}.jsonl").write_text("".join(json.dumps(assistant(f"{sid}-m{n}", u, ts)) + "\n" for n, (ts, u) in enumerate(usages)))

    def acquire(self, sid):
        with (
            patch.object(self.z, "me", return_value={"pane": None, "agent_session": sid, "pid": os.getpid()}),
            patch.object(self.z, "old_coordinator", return_value=None),
        ):
            self.z.cmd_lock(["acquire"])

    def coordinator_line(self, text):
        return next(l for l in text.splitlines() if l.startswith("Coordinator:"))

    def test_status_shows_the_coordinators_use_apart(self):
        today = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        self.acquire("coord-1")
        self.coordinator("coord-1", (today, (1_000, 2_000, 3_000, 4_000)), ("2026-01-01T10:00:00Z", (0, 0, 0, 90_000)))
        line = self.coordinator_line(self.status())
        today_part, since_part = line.split("since records began")
        self.assertEqual(figures(today_part), [("1.0k", "2.0k", "3.0k", "4.0k", "10.0k")])
        self.assertEqual(figures(since_part), [("1.0k", "2.0k", "3.0k", "94.0k", "100.0k")])
        self.assertIn("apart", line)  # the rule: not in any task's figure

    def test_acquiring_the_lock_records_the_coordinator_session_once(self):
        record = self.root / ".cache" / "history" / "coordinators.json"
        self.assertFalse(record.exists())
        self.acquire("coord-1")
        self.acquire("coord-1")  # already holds it
        self.assertEqual([c["session"] for c in json.loads(record.read_text())], ["coord-1"])
        with patch.object(self.z, "holder_alive", return_value=False):
            self.acquire("coord-2")  # a later coordinator
        self.assertEqual([c["session"] for c in json.loads(record.read_text())], ["coord-1", "coord-2"])

    def test_worker_sessions_are_not_coordinator_use(self):
        self.acquire("coord-1")
        self.coordinator("coord-1", ("2026-01-01T10:00:00Z", (1_000, 0, 0, 0)))
        t = self.task()
        worker = self.session(t, "rid-w")
        self.transcript(worker, *ONE)
        record = self.root / ".cache" / "history" / "coordinators.json"
        record.write_text(json.dumps(json.loads(record.read_text()) + [{"session": "rid-w", "acquired_at": "now"}]))
        line = self.coordinator_line(self.status())
        self.assertEqual(figures(line.split("since records began")[1]), [("1.0k", "0", "0", "0", "1.0k")])

    # --- the report costs nothing itself

    def test_status_reads_each_transcript_at_most_once(self):
        t = self.task()
        files = [self.transcript(self.session(t, f"rid-{n}"), *ONE) for n in range(3)]
        opened = []
        real_open, real_io_open = builtins.open, io.open

        def counting(opener):
            def wrapped(file, *a, **k):
                if str(file).startswith(str(self.home)) and str(file).endswith(".jsonl"):
                    opened.append(str(file))
                return opener(file, *a, **k)

            return wrapped

        with patch.object(builtins, "open", counting(real_open)), patch.object(io, "open", counting(real_io_open)):
            self.status("--full")
            self.assertEqual(sorted(opened), sorted(str(f) for f in files))
            opened.clear()
            self.status("--full")
        self.assertEqual(opened, [])


class SessionIdTests(ProfileCase):
    """The id the watcher keeps for a session: the one of its own Claude Code session (T502)."""

    def reported(self, s, session_id):
        """What the watcher records for s when herdr reports session_id for its pane; the row as the database holds it."""
        noted = self.z.note_session_id(self.conn, s, {"agent_session": {"value": session_id}})
        return noted, self.conn.execute("SELECT claude_session_id FROM sessions WHERE id=?", (s["id"],)).fetchone()[0]

    def first_prompt(self, folder_of, rid, prompt):
        """A Claude Code transcript of session rid, in the project folder of folder_of, that opens with prompt."""
        folder = self.home / ".claude" / "projects" / re.sub(r"[^A-Za-z0-9]", "-", str(folder_of))
        folder.mkdir(parents=True, exist_ok=True)
        record = {"type": "user", "timestamp": "2026-12-11T10:00:00Z", "message": {"role": "user", "content": prompt}}
        (folder / f"{rid}.jsonl").write_text(json.dumps(record) + "\n")

    def named(self, s, rid):
        """The transcript of the session s itself: it opens with the brief that names s."""
        self.first_prompt(s["worktree"], rid, f"You are the engineering worker for session S{s['id']} / task T{s['task_id']}. Read your brief.")

    def nested(self, rid):
        """A Claude Code session some test started in the worker's pane (herdr reports it for the pane)."""
        self.first_prompt(self.root / "T" / "hw-app-claude-d_x", rid, "Opened from the Herdwright app.")

    # --- a nested session never replaces a worker's recorded id (T502)

    def test_a_nested_sessions_id_does_not_replace_the_recorded_one(self):
        s = self.session(self.task(), "real-1", status="running")
        self.named(s, "real-1")
        self.nested("nested-1")
        self.assertEqual(self.reported(s, "nested-1"), ("real-1", "real-1"))

    def test_only_a_transcript_naming_the_session_is_recorded(self):
        s = self.session(self.task(), None, status="running")
        self.nested("nested-1")
        self.assertEqual(self.reported(s, "nested-1"), (None, None))
        self.named(s, "real-1")
        self.assertEqual(self.reported(s, "real-1"), ("real-1", "real-1"))

    def test_an_id_is_recorded_once_its_transcript_names_the_session(self):
        s = self.session(self.task(), None, status="running")
        self.assertEqual(self.reported(s, "real-1"), (None, None))  # herdr reported it before Claude Code wrote the file
        self.named(s, "real-1")
        self.assertEqual(self.reported(s, "real-1"), ("real-1", "real-1"))

    # --- existing behaviour to protect

    def test_an_external_sessions_reported_id_is_recorded_as_today(self):
        s = self.session(self.task(), "first-1", status="running")
        self.conn.execute("UPDATE sessions SET external=1 WHERE id=?", (s["id"],))
        s = self.conn.execute("SELECT * FROM sessions WHERE id=?", (s["id"],)).fetchone()
        self.assertEqual(self.reported(s, "adopted-2"), ("adopted-2", "adopted-2"))

    def test_the_same_id_is_not_written_again(self):
        s = self.session(self.task(), "real-1", status="running")
        before = self.conn.total_changes
        self.assertEqual(self.reported(s, "real-1"), ("real-1", "real-1"))
        self.assertEqual(self.conn.total_changes, before)

    def test_an_opencode_session_keeps_its_id(self):
        s = self.session(self.task(), "ses_abc", status="running")
        self.assertEqual(self.z.note_session_id(self.conn, s, {}), "ses_abc")
        self.assertEqual(self.conn.execute("SELECT claude_session_id FROM sessions WHERE id=?", (s["id"],)).fetchone()[0], "ses_abc")


if __name__ == "__main__":
    unittest.main()
