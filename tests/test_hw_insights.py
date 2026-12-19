"""`hw-history insights`: where a task's tokens went, by category, and the fixes that would have saved most."""

import json
import sqlite3
import tempfile
import unittest

from test_hw_history import SECRET, Fixture, assistant, standard_claude, user, write_jsonl

NOT_MEASURED = "tokens of single results (long output, re-reads): not measured"


def usage(inp=0, cache_write=0, cache_read=0, out=0):
    return {"input_tokens": inp, "cache_creation_input_tokens": cache_write, "cache_read_input_tokens": cache_read, "output_tokens": out}


def result(tool_use_id, chars, as_blocks=False, ts="2026-11-01T09:00:30Z", fill="x"):
    """A user record carrying one tool's output of `chars` characters, as Claude Code writes it."""
    text = (fill * chars)[:chars]
    content = [{"type": "text", "text": text}] if as_blocks else text
    return {"type": "user", "timestamp": ts, "message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": tool_use_id, "content": content}]}}


def add_task(fx, task, status):
    conn = sqlite3.connect(fx.db)
    conn.execute("CREATE TABLE IF NOT EXISTS tasks (id INTEGER PRIMARY KEY, title TEXT, status TEXT)")
    conn.execute("INSERT INTO tasks VALUES (?,?,?)", (task, "a task", status))
    conn.commit()
    conn.close()


def opencode_session(fx, sid, rows):
    conn = sqlite3.connect(fx.opencode)
    conn.execute(
        "CREATE TABLE IF NOT EXISTS session_message (id TEXT PRIMARY KEY, session_id TEXT, type TEXT, seq INTEGER,"
        " time_created INTEGER, time_updated INTEGER, data TEXT)"
    )
    for n, (typ, data) in enumerate(rows):
        ms = 1793500000000 + n * 60000
        conn.execute("INSERT INTO session_message VALUES (?,?,?,?,?,?,?)", (f"{sid}-{n}", sid, typ, n, ms, ms, json.dumps(data)))
    conn.commit()
    conn.close()


class InsightsCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.fx = Fixture(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def run_json(self, task=7):
        code, out = self.fx.cli("insights", "--task", f"T{task}", "--json")
        self.assertEqual(code, 0, out)
        return json.loads(out)

    def run_text(self, task=7):
        code, out = self.fx.cli("insights", "--task", f"T{task}")
        self.assertEqual(code, 0, out)
        return out

    @staticmethod
    def rows(data):
        return {r["category"]: r for r in data["rows"]}


class ProtectTests(InsightsCase):
    def test_insights_leaves_the_index_unchanged(self):
        standard_claude(self.fx)
        self.fx.run_index()
        index_before = self.fx.index.read_text()
        usage_before = self.fx.cli("usage", "--json")
        self.fx.cli("insights", "--task", "T7")
        self.fx.cli("insights", "--task", "T7", "--json")
        self.assertEqual(self.fx.index.read_text(), index_before)
        self.assertEqual(self.fx.cli("usage", "--json"), usage_before)


class TokenRowTests(InsightsCase):
    def test_starts_sum_each_sessions_first_call(self):
        firsts = {"aa-1": usage(1, 1000, 0), "bb-2": usage(2, 2000, 50), "cc-3": usage(3, 3000, 60)}
        for sid, (rid, hat) in enumerate((("aa-1", "plan"), ("bb-2", "build"), ("cc-3", "build")), 1):
            self.fx.session(sid, 7, hat, rid)
            self.fx.claude_transcript(
                rid, assistant("m1", "2026-11-01T09:00:00Z", usage=firsts[rid]) + assistant("m2", "2026-11-01T09:05:00Z", usage=usage(9, 9, 9999))
            )
        starts = self.rows(self.run_json())["starts"]
        self.assertEqual(starts["tokens"], 1001 + 2052 + 3063)
        self.assertEqual((starts["sessions"], starts["by_hat"]), (3, {"build": 2, "plan": 1}))
        self.assertIn("6,116", self.run_text())

    def test_cache_reads_against_new_input(self):
        self.fx.session(1, 7, "build", "aa-1")
        self.fx.claude_transcript(
            "aa-1",
            assistant("m1", "2026-11-01T09:00:00Z", usage=usage(10, 990, 0), tools=[("Bash", {"command": "ls"}), ("Bash", {"command": "pwd"})])
            + assistant("m2", "2026-11-01T09:01:00Z", usage=usage(5, 495, 2000))
            + assistant("m3", "2026-11-01T09:02:00Z", usage=usage(0, 0, 3000)),
        )
        cache = self.rows(self.run_json())["cache reads"]
        self.assertEqual((cache["tokens"], cache["new_input"], cache["calls"]), (5000, 1500, 3))
        self.assertEqual(cache["ratio"], 3.3)
        self.assertIn("5,000", self.run_text())

    def test_rows_are_largest_first_within_their_unit(self):
        # T7: cache reads beat starts; re-reads' characters beat long output's
        self.fx.session(1, 7, "build", "aa-1")
        self.fx.claude_transcript(
            "aa-1",
            [
                *assistant(
                    "m1",
                    "2026-11-01T09:00:00Z",
                    usage=usage(1, 100, 0),
                    tools=[("Read", {"file_path": "/w/a.py"}), ("Read", {"file_path": "/w/a.py"}), ("Bash", {"command": "make build"})],
                ),
                result("m1-0", 30000),
                result("m1-1", 30000),
                result("m1-2", 12000),
                *assistant("m2", "2026-11-01T09:01:00Z", usage=usage(0, 0, 50000)),
            ],
        )
        data = self.run_json()
        self.assertEqual([r["category"] for r in data["rows"]], ["cache reads", "starts", "re-reads", "long output"])
        self.assertEqual([r["unit"] for r in data["rows"]], ["tokens", "tokens", "characters", "characters"])
        # T8: one call only, so its start is all of it and there is no cache read
        self.fx.session(2, 8, "build", "bb-2")
        self.fx.claude_transcript("bb-2", assistant("m1", "2026-11-01T09:00:00Z", usage=usage(1, 5000, 0)))
        self.assertEqual([r["category"] for r in self.run_json(8)["rows"]][:2], ["starts", "cache reads"])
        text = self.run_text()
        self.assertLess(text.index("cache reads"), text.index("starts"))
        self.assertLess(text.index("starts"), text.index("re-reads"))
        self.assertLess(text.index("re-reads"), text.index("long output"))


class CharacterRowTests(InsightsCase):
    def test_long_output_is_counted_in_characters(self):
        self.fx.session(1, 7, "build", "aa-1")
        self.fx.claude_transcript(
            "aa-1",
            [
                *assistant(
                    "m1",
                    "2026-11-01T09:00:00Z",
                    tools=[
                        ("Bash", {"command": "make a"}),
                        ("Bash", {"command": "make b"}),
                        ("Bash", {"command": "make c"}),
                        ("Bash", {"command": "make d"}),
                        ("Read", {"file_path": "/w/big.txt"}),
                    ],
                ),
                result("m1-0", 30000),
                result("m1-1", 12000, as_blocks=True),
                result("m1-2", 500),
                result("m1-3", 10000),  # at the threshold, not over it
                result("m1-4", 50000),
            ],
        )  # not a command's output
        long = self.rows(self.run_json())["long output"]
        self.assertEqual((long["results"], long["characters"], long["largest"], long["over"]), (2, 42000, 30000, 10000))
        self.assertEqual(long["tokens"], "not measured")
        text = self.run_text()
        self.assertIn("42,000", text)
        self.assertIn("30,000", text)

    def test_rereads_count_read_and_shell_reads_of_one_path(self):
        self.fx.session(1, 7, "build", "aa-1")
        self.fx.claude_transcript(
            "aa-1",
            [
                *assistant(
                    "m1",
                    "2026-11-01T09:00:00Z",
                    tools=[
                        ("Read", {"file_path": "/w/a.py"}),
                        ("Read", {"file_path": "/w/a.py", "offset": 10}),
                        ("Bash", {"command": "sed -n '1,20p' /w/a.py"}),
                        ("Read", {"file_path": "/w/b.py"}),
                        ("Bash", {"command": "git log | head -20"}),
                    ],
                ),
                result("m1-0", 100),
                result("m1-1", 200),
                result("m1-2", 300),
                result("m1-3", 50),
                result("m1-4", 70),
            ],
        )
        rereads = self.rows(self.run_json())["re-reads"]
        self.assertEqual((rereads["files"], rereads["repeated"], rereads["characters"]), (1, 2, 500))
        self.assertEqual((rereads["tokens"], rereads["not_attributable"]), ("not measured", 0))
        text = self.run_text()
        self.assertIn("2 repeated reads", text)
        self.assertNotIn("a.py", text)

    def test_shell_reads_with_unknown_paths_are_named_not_counted(self):
        self.fx.session(1, 7, "build", "aa-1")
        self.fx.claude_transcript(
            "aa-1",
            [
                *assistant("m1", "2026-11-01T09:00:00Z", tools=[("Bash", {"command": "cat $F"}), ("Bash", {"command": "cat $F"})]),
                result("m1-0", 100),
                result("m1-1", 100),
            ],
        )
        rereads = self.rows(self.run_json())["re-reads"]
        self.assertEqual((rereads["files"], rereads["repeated"], rereads["not_attributable"]), (0, 0, 2))
        self.assertIn("2 shell reads not attributable", self.run_text())

    def test_subagent_transcripts_count(self):
        self.fx.session(1, 7, "build", "aa-1")
        self.fx.claude_transcript("aa-1", assistant("m1", "2026-11-01T09:00:00Z", usage=usage(1, 100, 0)))
        write_jsonl(
            self.fx.claude / "-home-dev-widget" / "aa-1" / "subagents" / "agent-1.jsonl",
            [*assistant("s1", "2026-11-01T09:01:00Z", usage=usage(2, 200, 700), tools=[("Bash", {"command": "make test"})]), result("s1-0", 20000)],
        )
        rows = self.rows(self.run_json())
        self.assertEqual((rows["cache reads"]["calls"], rows["cache reads"]["tokens"]), (2, 700))
        self.assertEqual((rows["starts"]["sessions"], rows["starts"]["tokens"]), (1, 101))
        self.assertEqual((rows["long output"]["results"], rows["long output"]["characters"]), (1, 20000))


class NotMeasuredTests(InsightsCase):
    def test_unmeasured_figures_are_named_not_guessed(self):
        standard_claude(self.fx)
        self.assertIn(NOT_MEASURED, self.run_text())
        data = self.run_json()
        self.assertIn(NOT_MEASURED, data["not_measured"])
        rows = self.rows(data)
        for category in ("long output", "re-reads"):
            self.assertEqual(rows[category]["tokens"], "not measured")

    def test_sessions_not_counted_are_named_with_reasons(self):
        standard_claude(self.fx)
        self.fx.session(2, 7, "qa", None)
        self.fx.session(3, 7, "qa", "gone-3333")
        data = self.run_json()
        self.assertEqual((data["sessions"]["counted"], data["sessions"]["not_counted"]), (1, 2))
        self.assertEqual(data["sessions"]["not_counted_by_reason"], {"missing, older than every kept transcript": 1, "no runtime session id": 1})
        self.assertEqual(self.rows(data)["starts"]["sessions"], 1)
        text = self.run_text()
        self.assertIn("2 sessions not counted", text)
        self.assertIn("no runtime session id 1", text)

    def test_task_with_nothing_counted_names_no_fix(self):
        self.fx.session(1, 7, "build", "gone-1111")
        self.fx.session(2, 7, "qa", None)
        text = self.run_text()
        self.assertIn("nothing measured", text)
        self.assertIn("no runtime session id", text)
        self.assertNotIn("fixes", text)
        data = self.run_json()
        self.assertEqual((data["rows"], data["fixes"]), ([], []))

    def test_open_task_is_headed_figures_so_far(self):
        standard_claude(self.fx)
        add_task(self.fx, 7, "active")
        self.assertEqual(self.run_text().splitlines()[0], "task open: figures so far")
        self.assertTrue(self.run_json()["open"])
        self.fx.session(2, 8, "build", "bb-2")
        self.fx.claude_transcript("bb-2", assistant("m1", "2026-11-01T09:00:00Z"))
        for task, status in ((8, "done"), (9, "cancelled")):
            add_task(self.fx, task, status)
        self.fx.session(3, 9, "build", "bb-2")
        for task in (8, 9):
            self.assertNotIn("task open", self.run_text(task))
            self.assertFalse(self.run_json(task)["open"])

    def test_opencode_sessions_give_token_rows_only(self):
        opencode_session(
            self.fx,
            "ses_abc",
            [
                ("user", {"text": "do it"}),
                (
                    "assistant",
                    {
                        "model": {"id": "model-c"},
                        "tokens": {"input": 4, "output": 6, "cache": {"read": 0, "write": 700}},
                        "content": [{"type": "tool", "name": "shell", "state": {"input": {"command": "cat /w/a.py"}}}],
                    },
                ),
                ("assistant", {"model": {"id": "model-c"}, "tokens": {"input": 1, "output": 1, "cache": {"read": 900, "write": 0}}, "content": []}),
            ],
        )
        self.fx.session(1, 9, "review", "ses_abc")
        rows = self.rows(self.run_json(9))
        self.assertEqual((rows["starts"]["tokens"], rows["cache reads"]["tokens"], rows["cache reads"]["calls"]), (704, 900, 2))
        for category in ("long output", "re-reads"):
            self.assertEqual(rows[category]["note"], "not measured for OpenCode")
        self.assertIn("not measured for OpenCode", self.run_text(9))

    def test_unknown_task_exits_2(self):
        standard_claude(self.fx)
        code, out = self.fx.cli("insights", "--task", "T999")
        self.assertEqual(code, 2)
        self.assertIn("no session of T999", out)


class FixTests(InsightsCase):
    def busy_task(self):
        """T7: four sessions; one re-reads a file and prints two long outputs; most of its tokens are cache reads."""
        extra = [
            *assistant(
                "b1",
                "2026-11-01T09:02:00Z",
                usage=usage(1, 10, 90000),
                tools=[
                    ("Read", {"file_path": "/w/a.py"}),
                    ("Read", {"file_path": "/w/a.py"}),
                    ("Bash", {"command": "cat /w/a.py"}),
                    ("Bash", {"command": "make test"}),
                    ("Bash", {"command": "make lint"}),
                ],
            ),
            result("b1-0", 9000),
            result("b1-1", 9000),
            result("b1-2", 9000),
            result("b1-3", 25000),
            result("b1-4", 15000),
        ]
        for sid, hat in enumerate(("plan", "build", "build", "qa"), 1):
            self.fx.session(sid, 7, hat, f"rid-{sid}")
            self.fx.claude_transcript(
                f"rid-{sid}",
                assistant("m1", "2026-11-01T09:00:00Z", usage=usage(1, 1000, 0))
                + assistant("m2", "2026-11-01T09:01:00Z", usage=usage(1, 10, 90000))
                + (extra if sid == 2 else []),
            )

    def test_each_fix_names_its_figure(self):
        self.busy_task()
        data = self.run_json()
        self.assertEqual([f["category"] for f in data["fixes"]], [r["category"] for r in data["rows"]])
        fixes = {f["category"]: f["text"] for f in data["fixes"]}
        self.assertEqual(fixes["re-reads"], "2 repeated reads, 18,000 characters: read the file once, or the lines needed")
        self.assertEqual(fixes["long output"], "2 results over 10,000 characters, 40,000 characters: limit the output (head, tail, quieter flags)")
        self.assertEqual(fixes["starts"], "4 starts, 4,004 tokens: fewer sessions per step (re-plans, rounds) and a shorter starting context")
        self.assertEqual(fixes["cache reads"], "450,000 cache-read tokens against 4,059 new input: shorter sessions: every call re-reads the whole context")
        text = self.run_text()
        self.assertIn("fixes", text)
        for line in fixes.values():
            self.assertIn(line, text)

    def test_no_fix_without_a_figure(self):
        self.fx.session(1, 7, "build", "aa-1")
        self.fx.claude_transcript(
            "aa-1",
            [
                *assistant("m1", "2026-11-01T09:00:00Z", usage=usage(1, 100, 0), tools=[("Bash", {"command": "ls"})]),
                result("m1-0", 20),
                *assistant("m2", "2026-11-01T09:01:00Z", usage=usage(1, 10, 500)),
            ],
        )
        categories = [f["category"] for f in self.run_json()["fixes"]]
        self.assertEqual(categories, ["cache reads", "starts"])
        text = self.run_text()
        for absent in ("read the file once", "limit the output"):
            self.assertNotIn(absent, text)

    def test_no_content_path_or_secret_in_the_output(self):
        standard_claude(self.fx)  # its commands, Read path and text hold SECRET
        self.fx.claude_transcript(
            "aaaa-1111",
            [
                *assistant(
                    "p1",
                    "2026-11-01T09:00:00Z",
                    tools=[
                        ("Read", {"file_path": f"/w/{SECRET}.txt"}),
                        ("Read", {"file_path": f"/w/{SECRET}.txt"}),
                        ("Bash", {"command": f"cat /private/notes-{SECRET}"}),
                    ],
                ),
                result("p1-0", 20000, fill="leaked-text " + SECRET),
                result("p1-1", 20000, fill="leaked-text"),
                result("p1-2", 50, fill="leaked-text"),
            ],
        )
        outputs = [self.run_text(), json.dumps(self.run_json())]
        for text in outputs:
            for leaked in (SECRET, "leaked-text", "/w/", "/private", "notes-", ".txt", "Reply that quotes"):
                self.assertNotIn(leaked, text)

    def test_json_holds_the_rows_and_fixes(self):
        self.busy_task()
        data = self.run_json()
        self.assertEqual(data["task"], 7)
        self.assertEqual(data["sessions"], {"counted": 4, "not_counted": 0, "not_counted_by_reason": {}})
        self.assertEqual({r["category"] for r in data["rows"]}, {"cache reads", "starts", "long output", "re-reads"})
        self.assertEqual(len(data["fixes"]), 4)
        text = self.run_text()
        for fix in data["fixes"]:
            self.assertIn(fix["text"], text)


class ReviewFindingTests(InsightsCase):
    def rereads_of(self, *commands):
        self.fx.session(1, 7, "build", "aa-1")
        self.fx.claude_transcript(
            "aa-1",
            [
                *assistant("m1", "2026-11-01T09:00:00Z", tools=[("Bash", {"command": c}) for c in commands]),
                *(result(f"m1-{n}", 100) for n in range(len(commands))),
            ],
        )
        r = self.rows(self.run_json())["re-reads"]
        return r["files"], r["repeated"], r["not_attributable"]

    def test_redirection_target_is_not_a_read(self):
        # two files written to one target: no file is read twice
        self.assertEqual(self.rereads_of("cat /w/a.py > /w/out.txt", "cat /w/b.py >/w/out.txt", "head -5 /w/c.py >> /w/out.txt"), (0, 0, 0))

    def test_redirected_stream_keeps_the_read(self):
        self.assertEqual(self.rereads_of("cat /w/a.py 2>&1", "cat /w/a.py 2>/dev/null"), (1, 1, 0))

    def test_sed_in_place_is_not_a_read(self):
        self.assertEqual(self.rereads_of("sed -i 's/x/y/' /w/a.py", "sed -i '' 's/x/y/' /w/a.py"), (0, 0, 0))

    def test_session_without_calls_is_not_a_start(self):
        standard_claude(self.fx)
        self.fx.session(2, 7, "qa", "bb-2")
        self.fx.claude_transcript("bb-2", [user("2026-11-01T09:00:00Z", "hello")])
        starts = self.rows(self.run_json())["starts"]
        self.assertEqual((starts["sessions"], starts["by_hat"]), (1, {"build": 1}))
        self.assertIn("1 start,", self.run_text())

    def test_task_db_error_surfaces(self):
        standard_claude(self.fx)
        conn = sqlite3.connect(self.fx.db)
        conn.execute("CREATE TABLE tasks (id INTEGER PRIMARY KEY, title TEXT)")  # no status column
        conn.commit()
        conn.close()
        code, _ = self.fx.cli("insights", "--task", "T7")
        self.assertIn("cannot read tasks", str(code))  # SystemExit's message is its code


if __name__ == "__main__":
    unittest.main()
