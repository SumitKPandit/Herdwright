import contextlib
import io
import json
import os
import re
import shutil
import sqlite3
import tempfile
import unittest
from collections import Counter
from datetime import datetime
from pathlib import Path

import _load

history = _load.load("hw-history")
import hwclaude  # noqa: E402
import hwtranscript  # noqa: E402

SECRET = "ghp_" + "Z" * 36  # a GitHub-token-shaped string: it must never reach the index or the output
ASSIGN = "="  # joined at run time, so the repo's credential-assignment check sees no literal `name=value` here


def assistant(mid, ts, model="model-a", tools=(), usage=None):
    """One Claude Code assistant record per content block, as Claude Code writes them (same id, same usage)."""
    usage = usage or {"input_tokens": 10, "output_tokens": 5, "cache_read_input_tokens": 100, "cache_creation_input_tokens": 20}
    blocks = [{"type": "text", "text": "Reply that quotes " + SECRET}]
    blocks += [{"type": "tool_use", "id": f"{mid}-{n}", "name": name, "input": inp} for n, (name, inp) in enumerate(tools)]
    return [
        {"type": "assistant", "timestamp": ts, "sessionId": "x", "message": {"id": mid, "role": "assistant", "model": model, "content": [b], "usage": usage}}
        for b in blocks
    ]


def user(ts, text):
    return {"type": "user", "timestamp": ts, "message": {"role": "user", "content": text}}


def brief(sid, task):
    """The first prompt a spawned session gets: its first sentence names the session."""
    return f"You are the engineering worker for session S{sid} / task T{task}. Read your brief."


def project_of(folder):
    """The Claude Code project folder name for a working folder: every non-alphanumeric character becomes "-"."""
    return re.sub(r"[^A-Za-z0-9]", "-", str(folder))


def write_jsonl(path, records, tail=""):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r) + "\n" for r in records) + tail)


class Fixture:
    """A task DB, a Claude Code projects folder, an OpenCode DB and an index path, all invented, in a temp folder."""

    def __init__(self, root):
        self.root = Path(root)
        self.db = self.root / "hw.db"
        self.claude = self.root / "claude" / "projects"
        self.opencode = self.root / "opencode.db"
        self.index = self.root / "history" / "index.json"
        conn = sqlite3.connect(self.db)
        conn.execute(
            "CREATE TABLE sessions (id INTEGER PRIMARY KEY, task_id INTEGER, agent TEXT, hat TEXT, model TEXT,"
            " claude_session_id TEXT, created_at TEXT, updated_at TEXT, runtime TEXT NOT NULL DEFAULT 'claude', worktree TEXT, scratch TEXT)"
        )
        conn.commit()
        conn.close()

    def session(self, sid, task, hat, runtime_id, created="2026-11-01 09:00", model=None, runtime="claude", worktree=None, scratch=None):
        conn = sqlite3.connect(self.db)
        conn.execute(
            "INSERT INTO sessions VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (sid, task, f"{hat}-t{task}", hat, model, runtime_id, created, created, runtime, worktree, scratch),
        )
        conn.commit()
        conn.close()

    def claude_transcript(self, runtime_id, records, project="-home-dev-widget", tail=""):
        path = self.claude / project / f"{runtime_id}.jsonl"
        write_jsonl(path, records, tail)
        return path

    def run_index(self, since=None):
        return history.build_index(self.paths(), since=since)

    def paths(self):
        return {"db": self.db, "claude_dir": self.claude, "opencode_db": self.opencode, "index": self.index}

    def cli(self, *argv):
        out = io.StringIO()
        args = ["--db", str(self.db), "--claude-dir", str(self.claude), "--opencode-db", str(self.opencode), "--index", str(self.index), *argv]
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            try:
                code = history.main(args)
            except SystemExit as e:
                code = e.code
        return code, out.getvalue()


def standard_claude(fx):
    """S1, task 7, build hat: two messages (tokens once per message), Bash x3, Read x1, one sub-agent with a Grep."""
    recs = [user("2026-11-01T09:00:00Z", "please build it, password" + ASSIGN + "hunter2hunter2")]
    recs += assistant(
        "m1",
        "2026-11-01T09:01:00Z",
        tools=[
            ("Bash", {"command": f"cd /src/widget && git status --short; echo {SECRET}"}),
            ("Bash", {"command": "GIT_PAGER=cat git log -3"}),
            ("Read", {"file_path": "/src/widget/secret.txt"}),
        ],
    )
    recs += assistant("m2", "2026-11-01T09:30:00Z", tools=[("Bash", {"command": f"/usr/bin/python3 -m unittest {SECRET}"})])
    fx.session(1, 7, "build", "aaaa-1111")
    fx.claude_transcript("aaaa-1111", recs)
    write_jsonl(
        fx.claude / "-home-dev-widget" / "aaaa-1111" / "subagents" / "agent-1.jsonl",
        assistant("sub1", "2026-11-01T09:10:00Z", model="model-b", tools=[("Grep", {"pattern": SECRET})]),
    )


class IndexTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.fx = Fixture(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_index_claude_session_counts(self):
        standard_claude(self.fx)
        idx = self.fx.run_index()
        s = idx["sessions"]["S1"]
        self.assertEqual(s["status"], "ok")
        self.assertEqual((s["task"], s["hat"], s["runtime"]), (7, "build", "claude"))
        self.assertEqual(s["model"], "model-a")
        self.assertEqual(s["start"], "2026-11-01T09:00:00Z")
        self.assertEqual(s["end"], "2026-11-01T09:30:00Z")
        self.assertEqual(s["calls"], {"Bash": 3, "Read": 1, "Grep": 1})
        # three messages (m1, m2, sub1), each counted once although m1 is written on four lines
        self.assertEqual(s["tokens"], {"input": 30, "output": 15, "cache_read": 300, "cache_write": 60})
        self.assertEqual(s["subagents"], 1)
        self.assertEqual(dict(s["commands"]), {"git status": 1, "git log": 1, "python3": 1})
        self.assertTrue(self.fx.index.exists())

    def test_top_commands_are_capped_at_ten(self):
        tools = [("Bash", {"command": f"tool{n} run"}) for n in range(12)] + [("Bash", {"command": "make test"})] * 2
        self.fx.session(2, 8, "qa", "bbbb-2222")
        self.fx.claude_transcript("bbbb-2222", assistant("m1", "2026-11-02T10:00:00Z", tools=tools))
        s = self.fx.run_index()["sessions"]["S2"]
        self.assertEqual(len(s["commands"]), 10)
        self.assertEqual(s["commands"][0], ["make test", 2])

    def test_index_opencode_session_counts(self):
        conn = sqlite3.connect(self.fx.opencode)
        conn.execute(
            "CREATE TABLE session_message (id TEXT PRIMARY KEY, session_id TEXT, type TEXT, seq INTEGER, time_created INTEGER, time_updated INTEGER, data TEXT)"
        )
        rows = [
            ("user", {"text": "do it " + SECRET}),
            (
                "assistant",
                {
                    "model": {"id": "model-c"},
                    "tokens": {"input": 4, "output": 6, "reasoning": 1, "cache": {"read": 50, "write": 7}},
                    "content": [
                        {"type": "text", "text": SECRET},
                        {"type": "tool", "name": "shell", "state": {"input": {"command": "npm test " + SECRET}}},
                        {"type": "tool", "name": "read", "state": {"input": {"filePath": "/x"}}},
                    ],
                },
            ),
            ("shell", {"command": "ls -la"}),
            ("skill", {"name": "deploy"}),
            ("assistant", {"model": {"id": "model-c"}, "tokens": {"input": 1, "output": 1, "cache": {"read": 0, "write": 0}}, "content": []}),
        ]
        for n, (typ, data) in enumerate(rows):
            ms = 1793500000000 + n * 60000
            conn.execute("INSERT INTO session_message VALUES (?,?,?,?,?,?,?)", (f"m{n}", "ses_abc", typ, n, ms, ms, json.dumps(data)))
        conn.commit()
        conn.close()
        self.fx.session(3, 9, "review", "ses_abc")
        s = self.fx.run_index()["sessions"]["S3"]
        self.assertEqual(s["status"], "ok")
        self.assertEqual(s["runtime"], "opencode")
        self.assertEqual(s["model"], "model-c")
        self.assertEqual(s["calls"], {"shell": 2, "read": 1, "skill": 1})
        self.assertEqual(s["tokens"], {"input": 5, "output": 7, "cache_read": 50, "cache_write": 7})
        self.assertEqual(dict(s["commands"]), {"npm test": 1, "ls": 1})
        self.assertTrue(s["start"] < s["end"])

    def test_index_is_incremental(self):
        standard_claude(self.fx)
        self.fx.run_index()
        reads = []
        real = hwclaude._read_claude_file

        def counting(path):
            reads.append(Path(path).name)
            return real(path)

        hwclaude._read_claude_file = counting
        try:
            again = self.fx.run_index()
            self.assertEqual(reads, [])
            self.assertEqual(again["sessions"]["S1"]["calls"]["Bash"], 3)
            path = self.fx.claude / "-home-dev-widget" / "aaaa-1111.jsonl"
            with path.open("a") as fh:
                for r in assistant("m3", "2026-11-01T10:00:00Z", tools=[("Bash", {"command": "git diff"})]):
                    fh.write(json.dumps(r) + "\n")
            changed = self.fx.run_index()
            self.assertIn("aaaa-1111.jsonl", reads)
            self.assertEqual(changed["sessions"]["S1"]["calls"]["Bash"], 4)
            self.assertEqual(changed["sessions"]["S1"]["end"], "2026-11-01T10:00:00Z")
        finally:
            hwclaude._read_claude_file = real

    def test_since_filters_sessions(self):
        standard_claude(self.fx)
        self.fx.session(4, 10, "plan", "cccc-4444", created="2026-12-01 08:00")
        self.fx.claude_transcript("cccc-4444", assistant("m1", "2026-12-01T08:00:00Z", tools=[("Read", {"file_path": "/a"})]))
        idx = self.fx.run_index(since="2026-11-15")
        self.assertEqual(sorted(idx["sessions"]), ["S4"])
        self.fx.run_index()
        code, out = self.fx.cli("usage", "--since", "2026-11-15", "--by", "task", "--json")
        self.assertEqual(code, 0)
        data = json.loads(out)
        self.assertEqual([r["key"] for r in data["rows"]], ["T10"])

    def test_unreadable_transcripts_are_counted(self):
        self.fx.session(5, 11, "build", "missing-5555")
        self.fx.session(6, 11, "build", "garbage-6666")
        self.fx.claude_transcript("garbage-6666", [])
        (self.fx.claude / "-home-dev-widget" / "garbage-6666.jsonl").write_text("not json at all\n\x00\x01\n")
        self.fx.session(7, 11, "build", "unknown-7777")
        self.fx.claude_transcript("unknown-7777", [{"kind": "something else", "n": 1}])
        self.fx.session(8, 11, "qa", "half-8888")  # a live session: its last line is cut off mid-write
        self.fx.claude_transcript(
            "half-8888", assistant("m1", "2026-11-03T09:00:00Z", tools=[("Bash", {"command": "ls"})]), tail='{"type": "assistant", "message": {"id": "m2", "con'
        )
        self.fx.session(12, 11, "qa", "odd-1212")  # fields of an unexpected type are skipped, not fatal
        self.fx.claude_transcript(
            "odd-1212",
            [
                {
                    "type": "assistant",
                    "message": {
                        "id": "m1",
                        "usage": {"input_tokens": "many"},
                        "model": 3,
                        "content": [{"type": "tool_use", "name": "Bash", "input": "ls"}, "text"],
                    },
                },
                {"type": "assistant", "message": {"id": "m2", "content": "plain"}},
            ],
        )
        self.fx.session(9, 11, "qa", None)
        (self.fx.claude / "-home-dev-widget" / "dir-9999.jsonl").mkdir(parents=True)
        self.fx.session(10, 11, "qa", "dir-9999")
        idx = self.fx.run_index()
        st = {k: v["status"] for k, v in idx["sessions"].items()}
        self.assertEqual(st, {"S5": "unreadable", "S6": "unreadable", "S7": "unreadable", "S8": "ok", "S9": "no-id", "S10": "unreadable", "S12": "ok"})
        self.assertEqual(idx["sessions"]["S12"]["calls"], {"Bash": 1})
        # created 2026-11-01, before every transcript this test writes
        self.assertEqual(idx["sessions"]["S5"]["reason"], "missing, older than every kept transcript")
        self.assertEqual(idx["sessions"]["S8"]["calls"], {"Bash": 1})
        code, out = self.fx.cli("usage", "--by", "task")
        self.assertEqual(code, 0)
        self.assertNotIn("Traceback", out)
        self.assertIn("unreadable: 4", out)
        self.assertIn("no runtime session id: 1", out)

    def test_missing_older_than_kept_transcripts(self):
        standard_claude(self.fx)  # the only transcript kept, last written 2026-11-05
        kept = self.fx.claude / "-home-dev-widget" / "aaaa-1111.jsonl"
        when = datetime(2026, 11, 5, 12, 0).timestamp()
        os.utime(kept, (when, when))
        self.fx.session(5, 11, "build", "old-5555", created="2026-11-03 09:00")  # before it: the runtime's retention
        self.fx.session(6, 11, "build", "new-6666", created="2026-11-06 09:00")  # after it: not explained
        sessions = self.fx.run_index()["sessions"]
        self.assertEqual(sessions["S5"]["reason"], "missing, older than every kept transcript")
        self.assertEqual(sessions["S6"]["reason"], "missing")

    def test_transcript_in_any_project_folder(self):
        # a worker in a worktree writes to the project folder derived from the worktree, not the main checkout's
        self.fx.session(4, 3, "build", "wt-4444")
        self.fx.claude_transcript("wt-4444", assistant("w1", "2026-11-01T09:00:00Z", tools=[("Read", {})]), project="-home-dev-widget--worktrees-feature")
        self.fx.claude_transcript("other-1", assistant("o1", "2026-11-01T09:00:00Z"), project="-home-dev-other")
        self.assertEqual(self.fx.run_index()["sessions"]["S4"]["calls"], {"Read": 1})

    def test_a_session_whose_transcript_names_itself_is_unchanged(self):
        # plan and review sessions share a worktree's folder with others: each is counted from its own transcript
        worktree = "/home/dev/widget/.worktrees/t7"
        self.fx.session(1, 7, "plan", "own-1", worktree=worktree)
        own = [user("2026-11-01T09:00:00Z", brief(1, 7))] + assistant("a1", "2026-11-01T09:01:00Z", tools=[("Read", {})])
        self.fx.claude_transcript("own-1", own, project=project_of(worktree))
        other = [user("2026-11-01T10:00:00Z", brief(9, 7))] + assistant("b1", "2026-11-01T10:01:00Z", tools=[("Grep", {}), ("Grep", {})])
        self.fx.claude_transcript("other-9", other, project=project_of(worktree))
        s = self.fx.run_index()["sessions"]["S1"]
        self.assertEqual((s["status"], s["calls"]), ("ok", {"Read": 1}))

    def test_an_unnamed_transcript_is_kept_when_no_other_names_the_session(self):
        # an adopted or older session's first prompt names no session: it is counted from its recorded id as before
        worktree = "/home/dev/widget/.worktrees/t7"
        self.fx.session(1, 7, "build", "adopted-1", worktree=worktree)
        unnamed = [user("2026-11-01T09:00:00Z", "please build it")] + assistant("a1", "2026-11-01T09:01:00Z", tools=[("Read", {})])
        self.fx.claude_transcript("adopted-1", unnamed, project=project_of(worktree))
        other = [user("2026-11-01T10:00:00Z", brief(9, 7))] + assistant("b1", "2026-11-01T10:01:00Z", tools=[("Grep", {})])
        self.fx.claude_transcript("other-9", other, project=project_of(worktree))
        s = self.fx.run_index()["sessions"]["S1"]
        self.assertEqual((s["status"], s["calls"]), ("ok", {"Read": 1}))

    # --- a session is counted from the transcript that is its own (T502)

    NESTED = "-private-tmp-hw-app-claude-d-x"  # the project folder of a Claude Code session a test started in a worker's pane
    WORKTREE = "/home/dev/widget/.worktrees/t7"

    def nested(self, runtime_id):
        recs = [user("2026-11-01T09:30:00Z", "Opened from the Herdwright app.")]
        recs += assistant("n1", "2026-11-01T09:31:00Z", model="model-small", usage={"input_tokens": 1, "output_tokens": 1})
        return self.fx.claude_transcript(runtime_id, recs, project=self.NESTED)

    def named(self, runtime_id, sid, task=7, calls=(), project=None, model="model-a"):
        recs = [user("2026-11-01T09:00:00Z", brief(sid, task))] + assistant("a1", "2026-11-01T09:10:00Z", model=model, tools=list(calls))
        return self.fx.claude_transcript(runtime_id, recs, project=project or project_of(self.WORKTREE))

    def test_a_session_is_counted_from_the_transcript_that_names_it(self):
        self.fx.session(1, 7, "build", "nested-1", worktree=self.WORKTREE)
        self.nested("nested-1")
        self.named("real-1", 1, calls=[("Read", {})], model="model-big")
        s = self.fx.run_index()["sessions"]["S1"]
        self.assertEqual((s["status"], s["calls"], s["transcript_model"]), ("ok", {"Read": 1}, "model-big"))
        self.assertEqual(s["tokens"]["input"], 10)  # the named transcript's, not the nested one's 1

    def test_a_deleted_named_transcript_keeps_counts(self):
        self.fx.session(1, 7, "build", "real-1", worktree=self.WORKTREE)
        path = self.named("real-1", 1, calls=[("Read", {})])
        first = self.fx.run_index()["sessions"]["S1"]
        path.unlink()  # the runtime removes old transcripts
        for _ in range(2):  # on this run and the next
            s = self.fx.run_index()["sessions"]["S1"]
            self.assertEqual((s["status"], s["transcript"]), ("ok", "gone"))
            self.assertEqual((s["calls"], s["tokens"]), (first["calls"], first["tokens"]))

    def test_a_transcript_naming_another_session_is_not_counted(self):
        self.fx.session(2, 7, "build", "other-1", worktree=self.WORKTREE)
        self.named("other-1", 9, task=3, calls=[("Grep", {})])
        self.named("real-2", 2, calls=[("Read", {})])
        s = self.fx.run_index()["sessions"]["S2"]
        self.assertEqual(s["calls"], {"Read": 1})

    def test_a_nested_session_in_the_worktrees_own_folder_is_replaced_by_the_named_transcript(self):
        # a test that starts Claude Code with the worktree as its working folder writes its session next to the worker's
        self.fx.session(1, 7, "plan", "nested-1", worktree=self.WORKTREE)
        self.fx.claude_transcript("nested-1", [user("2026-11-01T09:30:00Z", "Reply with the single word ALPHA")], project=project_of(self.WORKTREE))
        self.named("real-1", 1, calls=[("Read", {})])
        self.assertEqual(self.fx.run_index()["sessions"]["S1"]["calls"], {"Read": 1})

    def test_a_gone_recorded_transcript_is_replaced_by_the_named_one(self):
        self.fx.session(3, 7, "qa", "gone-3", worktree=self.WORKTREE)
        self.named("real-3", 3, calls=[("Read", {})])
        s = self.fx.run_index()["sessions"]["S3"]
        self.assertEqual(s["status"], "ok", s)
        self.assertEqual(s["calls"], {"Read": 1})

    def test_sessions_in_one_worktree_each_get_their_own_transcript(self):
        self.fx.session(4, 7, "review", "nested-4", worktree=self.WORKTREE)
        self.fx.session(5, 7, "qa", "nested-5", worktree=self.WORKTREE)
        self.nested("nested-4")
        self.nested("nested-5")
        self.named("real-4", 4, calls=[("Read", {})])
        self.named("real-5", 5, calls=[("Grep", {}), ("Grep", {})])
        sessions = self.fx.run_index()["sessions"]
        self.assertEqual((sessions["S4"]["calls"], sessions["S5"]["calls"]), ({"Read": 1}, {"Grep": 2}))

    def test_a_repaired_session_is_reused_when_nothing_changed(self):
        self.fx.session(1, 7, "build", "nested-1", worktree=self.WORKTREE)
        self.nested("nested-1")
        self.named("real-1", 1, calls=[("Read", {})])
        self.assertEqual(self.fx.run_index()["sessions"]["S1"]["calls"], {"Read": 1})
        stats = Counter()
        again = history.build_index(self.fx.paths(), stats=stats)
        self.assertEqual((stats["reused"], stats["read"], again["sessions"]["S1"]["calls"]), (1, 0, {"Read": 1}))

    def test_usage_breaks_down_unreadable_and_no_id(self):
        standard_claude(self.fx)
        self.fx.session(5, 11, "build", "missing-5555")
        self.fx.session(6, 11, "build", "missing-6666")
        self.fx.session(7, 11, "build", "unknown-7777")
        self.fx.claude_transcript("unknown-7777", [{"kind": "something else"}])
        self.fx.session(8, 11, "qa", None)
        self.fx.session(9, 11, "qa", None, runtime="copilot")
        self.fx.session(10, 11, "qa", None, runtime="copilot")
        self.fx.run_index()
        code, out = self.fx.cli("usage")
        self.assertEqual(code, 0, out)
        self.assertIn(
            "unreadable: 3 (missing, older than every kept transcript 2, no record of a known shape 1) · no runtime session id: 3 (copilot 2, claude 1)", out
        )
        data = json.loads(self.fx.cli("usage", "--json")[1])
        self.assertEqual(
            (data["unreadable"], data["unreadable_by_reason"]), (3, {"missing, older than every kept transcript": 2, "no record of a known shape": 1})
        )
        self.assertEqual((data["no_id"], data["no_id_by_runtime"]), (3, {"copilot": 2, "claude": 1}))
        code, out = self.fx.cli("usage", "--task", "T7")
        self.assertIn("unreadable: 0 · no runtime session id: 0 ·", out)

    def test_deleted_transcript_keeps_counts(self):
        standard_claude(self.fx)
        self.fx.session(5, 11, "build", "missing-5555")  # never had a transcript: still unreadable
        first = self.fx.run_index()["sessions"]["S1"]
        main = self.fx.claude / "-home-dev-widget" / "aaaa-1111.jsonl"
        main.unlink()  # the runtime removes old transcripts
        code, out = self.fx.cli("index")
        self.assertEqual(code, 0, out)
        self.assertIn("1 transcript gone (counts kept)", out)
        s = json.loads(self.fx.index.read_text())["sessions"]["S1"]
        self.assertEqual(s["status"], "ok")
        self.assertEqual(s["transcript"], "gone")
        self.assertEqual((s["calls"], s["tokens"], s["commands"]), (first["calls"], first["tokens"], first["commands"]))
        self.assertEqual(self.fx.run_index()["sessions"]["S1"]["tokens"], first["tokens"])  # and on every later run
        code, out = self.fx.cli("usage", "--by", "task")
        self.assertIn("transcript gone, counts kept: 1", out)
        self.assertIn("unreadable: 1", out)
        self.assertEqual(next(ln for ln in out.splitlines() if ln.startswith("T7")).split()[:3], ["T7", "1", "5"])

    def test_idless_messages_in_subagent_count(self):
        def idless(ts, n):
            return {"type": "assistant", "timestamp": ts, "message": {"role": "assistant", "content": [], "usage": {"input_tokens": n}}}

        self.fx.session(2, 8, "build", "bbbb-2222")
        self.fx.claude_transcript("bbbb-2222", [idless("2026-11-02T10:00:00Z", 7)])
        write_jsonl(self.fx.claude / "-home-dev-widget" / "bbbb-2222" / "subagents" / "agent-1.jsonl", [idless("2026-11-02T10:01:00Z", 7)])
        self.assertEqual(self.fx.run_index()["sessions"]["S2"]["tokens"]["input"], 14)

    def test_write_atomic_cleans_up_on_failure(self):
        target = Path(self.tmp.name) / "out" / "index.json"
        with self.assertRaises(TypeError):
            history.write_atomic(target, {"bad": object()})
        self.assertEqual(list(target.parent.iterdir()), [])

    def test_unreadable_opencode_db(self):
        self.fx.opencode.write_text("this is not a database")
        self.fx.session(11, 12, "build", "ses_zzz")
        code, out = self.fx.cli("index")
        self.assertEqual(code, 0, out)
        idx = json.loads(self.fx.index.read_text())
        self.assertEqual(idx["sessions"]["S11"]["status"], "unreadable")

    def test_secret_never_reaches_index_or_output(self):
        standard_claude(self.fx)
        code, out = self.fx.cli("index")
        self.assertEqual(code, 0, out)
        outputs = [out, self.fx.index.read_text()]
        for by in ("task", "hat", "model", "day"):
            for extra in ((), ("--json",)):
                code, out = self.fx.cli("usage", "--by", by, *extra)
                self.assertEqual(code, 0, out)
                outputs.append(out)
        for text in outputs:
            for leaked in (SECRET, "hunter2", "Reply that quotes", "please build", "secret.txt", "/src/widget"):
                self.assertNotIn(leaked, text)

    def test_command_head(self):
        h = hwtranscript.command_head
        self.assertEqual(h("git status --short"), "git status")
        self.assertEqual(h("cd /a/b && cd c; npm run build"), "npm run")
        self.assertEqual(h("FOO=1 BAR=2 /usr/local/bin/pytest -q"), "pytest")
        self.assertEqual(h("python3 -m unittest"), "python3")
        self.assertEqual(h("ls"), "ls")
        for data_first in ("echo hello", "ls private-folder", "for x in a b", "cat notes", "grep word file"):
            self.assertEqual(h(data_first), data_first.split()[0])
        self.assertEqual(h("export TOKEN" + ASSIGN + SECRET), "export")
        self.assertEqual(h(f"curl {SECRET}"), "curl")
        for host_or_db in ("ssh buildhost", "scp notes buildhost", "psql ordersdb", "mysql somedb", "curl localhost", "wget example"):
            self.assertEqual(h(host_or_db), host_or_db.split()[0])
        self.assertEqual(h(f"{SECRET} run"), None)
        self.assertEqual(h('"quoted" thing'), None)
        self.assertEqual(h("$HOME/x run"), None)
        self.assertEqual(h(""), None)


class UsageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.fx = Fixture(self.tmp.name)
        standard_claude(self.fx)
        self.fx.session(2, 8, "qa", "bbbb-2222", created="2026-11-02 10:00", model="model-q")
        self.fx.claude_transcript(
            "bbbb-2222",
            assistant(
                "q1",
                "2026-11-02T10:00:00Z",
                tools=[("Bash", {"command": "make test"})],
                usage={"input_tokens": 70, "output_tokens": 5, "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0},
            ),
        )
        self.fx.run_index()

    def tearDown(self):
        self.tmp.cleanup()

    def test_usage_by_hat_table(self):
        code, out = self.fx.cli("usage", "--by", "hat")
        self.assertEqual(code, 0, out)
        lines = out.splitlines()
        build = next(ln for ln in lines if ln.startswith("build"))
        qa = next(ln for ln in lines if ln.startswith("qa"))
        # build: 1 session, 5 calls, 405 tokens; qa: 1 session, 1 call, 75 tokens; total 480 tokens
        self.assertEqual(build.split()[:3], ["build", "1", "5"])
        self.assertIn("84%", build)
        self.assertIn("16%", qa)
        self.assertIn("total", out)
        self.assertIn("git status", out)
        self.assertIn("make test", out)

    def test_usage_json_by_task_and_filter(self):
        code, out = self.fx.cli("usage", "--by", "task", "--json")
        self.assertEqual(code, 0, out)
        data = json.loads(out)
        rows = {r["key"]: r for r in data["rows"]}
        self.assertEqual(sorted(rows), ["T7", "T8"])
        self.assertEqual(rows["T7"]["sessions"], 1)
        self.assertEqual(rows["T7"]["calls"], 5)
        self.assertEqual(rows["T7"]["tokens"]["input"], 30)
        self.assertEqual(rows["T8"]["tokens"]["total"], 75)
        self.assertEqual(data["total"]["calls"], 6)
        self.assertIn(["make test", 1], data["commands"])
        code, out = self.fx.cli("usage", "--task", "T8", "--by", "model", "--json")
        data = json.loads(out)
        self.assertEqual([r["key"] for r in data["rows"]], ["model-q"])  # the task DB's model wins over the transcript's
        code, out = self.fx.cli("usage", "--by", "day", "--json")
        self.assertEqual([r["key"] for r in json.loads(out)["rows"]], ["2026-11-01", "2026-11-02"])

    def test_by_day_uses_creation_date(self):
        # created in the task DB on 12-01, its transcript starts (UTC) the evening before: grouped as --since sees it
        self.fx.session(3, 9, "plan", "cccc-3333", created="2026-12-01 00:30")
        self.fx.claude_transcript("cccc-3333", assistant("c1", "2026-11-30T23:30:00Z"))
        self.fx.run_index()
        code, out = self.fx.cli("usage", "--by", "day", "--since", "2026-12-01", "--json")
        self.assertEqual([r["key"] for r in json.loads(out)["rows"]], ["2026-12-01"])

    def test_usage_without_index_says_so(self):
        self.fx.index.unlink()
        code, out = self.fx.cli("usage")
        self.assertEqual(code, 2)
        self.assertIn("hw-history index", out)

    def test_help_is_complete(self):
        code, out = self.fx.cli("--help")
        self.assertEqual(code, 0)
        for word in (
            "index",
            "usage",
            "insights",
            "--since",
            "--task",
            "--by",
            "task|hat|model|day",
            "--json",
            "unreadable",
            "OpenCode",
            "Claude Code",
            "never",
            ".cache/history",
            "creation date",
            "transcript gone",
        ):
            self.assertIn(word, out)


def context_usage(n):
    """A call's usage whose context (input + cache read + cache write) is n tokens."""
    return {"input_tokens": 10, "output_tokens": 500, "cache_read_input_tokens": n - 30, "cache_creation_input_tokens": 20}


class ContextTests(unittest.TestCase):
    """T392: a session's context is the size of the last call of its own transcript, on both runtimes."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.fx = Fixture(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_context_is_the_last_call_of_the_own_transcript(self):
        self.fx.session(1, 7, "build", "aaaa-1111")
        self.fx.claude_transcript(
            "aaaa-1111",
            assistant("m1", "2026-11-01T09:01:00Z", usage=context_usage(100_000)) + assistant("m2", "2026-11-01T09:30:00Z", usage=context_usage(320_000)),
        )
        write_jsonl(
            self.fx.claude / "-home-dev-widget" / "aaaa-1111" / "subagents" / "agent-1.jsonl",
            assistant("sub1", "2026-11-01T09:40:00Z", usage=context_usage(900_000)),
        )
        self.assertEqual(self.fx.run_index()["sessions"]["S1"]["context"], 320_000)

    def test_opencode_context_is_its_last_assistant_row(self):
        conn = sqlite3.connect(self.fx.opencode)
        conn.execute(
            "CREATE TABLE session_message (id TEXT PRIMARY KEY, session_id TEXT, type TEXT, seq INTEGER, time_created INTEGER, time_updated INTEGER, data TEXT)"
        )
        rows = [
            ("assistant", {"tokens": {"input": 10, "output": 5, "cache": {"read": 99_970, "write": 20}}}),
            ("shell", {"command": "ls"}),
            ("assistant", {"tokens": {"input": 10, "output": 5, "cache": {"read": 319_970, "write": 20}}}),
            ("user", {"text": "go on"}),
        ]
        for n, (typ, data) in enumerate(rows):
            conn.execute(
                "INSERT INTO session_message VALUES (?,?,?,?,?,?,?)", (f"m{n}", "ses_ctx", typ, n, 1793500000000 + n, 1793500000000 + n, json.dumps(data))
            )
        conn.commit()
        conn.close()
        self.fx.session(3, 9, "build", "ses_ctx", runtime="opencode")
        self.assertEqual(self.fx.run_index()["sessions"]["S3"]["context"], 320_000)


class LastTextTests(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir)

    def write(self, *records):
        folder = self.dir / "-some-project"
        folder.mkdir(exist_ok=True)
        (folder / "abcd-1234.jsonl").write_text("".join(json.dumps(r) + "\n" for r in records))

    @staticmethod
    def said(role, *blocks, **extra):
        return {"type": role, "message": {"role": role, "content": list(blocks)}, **extra}

    def test_the_last_turn_ends_with_its_last_text(self):
        text = {"type": "text", "text": "HW:WAITING\nthe suite"}
        self.write(
            self.said("user", {"type": "text", "text": "Go"}),
            self.said("assistant", {"type": "thinking", "thinking": "..."}),
            self.said("assistant", text),
            {"type": "system", "subtype": "turn_duration"},
            {"type": "last-prompt"},
        )
        self.assertEqual(hwclaude.last_text(self.dir, "abcd-1234"), "HW:WAITING\nthe suite")

    def test_a_one_line_transcript_and_odd_records_are_read(self):
        self.write(self.said("assistant", {"type": "text", "text": "HW:WAITING\nonly line"}))
        self.assertEqual(hwclaude.last_text(self.dir, "abcd-1234"), "HW:WAITING\nonly line")
        self.write(self.said("assistant", {"type": "text", "text": "kept"}), [1, 2], self.said("assistant", {"type": "text"}))
        self.assertEqual(hwclaude.last_text(self.dir, "abcd-1234"), "")  # a text block with no text is not a text

    def test_a_turn_that_did_not_end_with_text_gives_empty(self):
        self.write(
            self.said("assistant", {"type": "text", "text": "HW:WAITING\nold"}),
            {"type": "user", "message": {"role": "user", "content": "Continue."}},
            self.said("assistant", {"type": "tool_use", "id": "t1", "name": "Bash", "input": {}}),
            self.said("user", {"type": "tool_result", "tool_use_id": "t1", "content": "ok"}),
            self.said("assistant", {"type": "text", "text": "sub-agent's"}, isSidechain=True),
        )
        self.assertEqual(hwclaude.last_text(self.dir, "abcd-1234"), "")

    def test_no_or_unreadable_transcript_is_unknown(self):
        self.assertIsNone(hwclaude.last_text(self.dir, "abcd-1234"))
        (self.dir / "-some-project" / "abcd-1234.jsonl").mkdir(parents=True)  # there, and not a readable file
        self.assertIsNone(hwclaude.last_text(self.dir, "abcd-1234"))


if __name__ == "__main__":
    unittest.main()
