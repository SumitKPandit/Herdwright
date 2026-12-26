"""The board (T378, slice 1): a read-only page on this machine that `bin/hw start` starts, with a Needs input strip and
the task stage columns, read from the database on every request."""

import contextlib
import fcntl
import http.client
import inspect
import io
import json
import os
import re
import signal
import socket
import tempfile
import threading
import time
import types
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch
from urllib.parse import unquote

import _load  # (drops a worker session's HW_* variables; puts bin/lib on sys.path)

import hwlib
from test_hw_tokens import ONE, ONE_FIGURE, assistant
from test_landing_page import contrast, luminance, variable

HOME = Path(__file__).resolve().parents[1]
COLUMNS = ["Backlog", "Planning", "Building", "Verifying", "Reviewing", "Done"]
READABLE, VISIBLE = 4.5, 3  # WCAG 2.2 contrast: text (1.4.3), a graphic or a focus ring (1.4.11)
BOARD_COLOURS = (  # (what is seen, the ground it sits on, the least contrast)
    *((text, ground, READABLE) for text in ("--color-ink", "--color-ink-2", "--color-muted") for ground in ("--color-paper", "--color-hover")),
    *((text, "--color-paper-3", READABLE) for text in ("--color-ink", "--color-ink-2", "--color-focus")),  # the marks and the notice
    *((text, "--color-accent-soft", READABLE) for text in ("--strip-ink", "--strip-muted", "--color-accent")),  # the Needs input strip
    ("--strip-ink", "--strip-hover", READABLE),
    ("--color-live", "--color-paper", VISIBLE),
    ("--color-live", "--color-hover", VISIBLE),
    ("--color-focus", "--color-paper", VISIBLE),
)


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class BoardCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        (self.root / "config").mkdir()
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
        _load.keep_warnings_out(self)
        self.conn = self.z.db()
        self.addCleanup(self.conn.close)

    # --- fixtures

    def settings(self, data):
        (self.root / "config" / "settings.json").write_text(json.dumps(data))

    def task(self, status="active", title="Widget", updated="2026-12-12 10:00"):
        cur = self.conn.execute("INSERT INTO tasks(title,status,created_at,updated_at) VALUES (?,?,?,?)", (title, status, updated, updated))
        self.conn.commit()
        return cur.lastrowid

    def session(self, task, hat="build", status="running", runtime_id=None, pr_url=None, plan=None):
        cur = self.conn.execute(
            "INSERT INTO sessions(task_id,repo,base,branch,worktree,agent,hat,status,claude_session_id,pr_url,plan,"
            "created_at,updated_at) VALUES (?,'widget','main','feature/w',?,?,?,?,?,?,?,'now','now')",
            (task, str(self.root / "worktrees" / f"t{task}-{hat}"), f"{hat}-t{task}", hat, status, runtime_id, pr_url, plan),
        )
        self.conn.commit()
        return self.conn.execute("SELECT * FROM sessions WHERE id=?", (cur.lastrowid,)).fetchone()

    def report(self, s, question):
        """`report needs-decision` run by session `s`, then read by the watcher."""
        _load.report(self.root, "needs-decision", question, sid=s["id"])
        self.z.status_events(self.conn, s, {}, [])

    def question(self, task, text, asked="2026-12-12 09:00"):
        cur = self.conn.execute("INSERT INTO questions(task_id,question,asked_at) VALUES (?,?,?)", (task, text, asked))
        self.conn.commit()
        return cur.lastrowid

    def event(self, task, kind, text):
        cur = self.conn.execute("INSERT INTO events(task_id,ts,kind,text) VALUES (?,'2026-12-12 10:00',?,?)", (task, kind, text))
        self.conn.commit()
        return cur.lastrowid

    def transcript(self, s, *usages):
        folder = self.home / ".claude" / "projects" / re.sub(r"[^A-Za-z0-9]", "-", s["worktree"])
        folder.mkdir(parents=True, exist_ok=True)
        rid = s["claude_session_id"]
        (folder / f"{rid}.jsonl").write_text("".join(json.dumps(assistant(f"{rid}-m{n}", u)) + "\n" for n, u in enumerate(usages)))

    def board(self):
        return self.z.board_data(self.conn)

    def column(self, name, board=None):
        return next(c for c in (board or self.board())["columns"] if c["name"] == name)

    def where(self, task, board=None):
        """The names of the columns the task's card is in."""
        return [c["name"] for c in (board or self.board())["columns"] if any(card["task"] == f"T{task}" for card in c["cards"])]

    def card(self, task, board=None):
        return next(card for c in (board or self.board())["columns"] for card in c["cards"] if card["task"] == f"T{task}")

    def needs(self, board=None):
        return (board or self.board())["needs_input"]

    def planned_and_checked(self):
        t = self.task()
        s = self.session(t, "plan", status="finished", plan="/w/plan.md")
        self.event(t, "finish", hwlib.finish_event_text(s["id"], "plan"))
        self.event(t, "plan-check", hwlib.plan_event_text("/w/plan.md", "checked"))
        return t


class BoardShapeTests(BoardCase):
    def test_the_board_keeps_every_key_it_has(self):
        self.assertLessEqual({"columns", "needs_input", "updated"}, set(self.board()), "keys may be added, none taken away")


class BoardColumnTests(BoardCase):
    def test_an_empty_board_has_every_column_empty_in_order(self):
        self.conn.execute("DELETE FROM tasks")
        board = self.board()
        self.assertEqual(self.z.BOARD_COLUMNS, tuple(COLUMNS))
        self.assertEqual(board["needs_input"], [])
        self.assertEqual([c["name"] for c in board["columns"]], COLUMNS)
        self.assertTrue(all(c["cards"] == [] for c in board["columns"]))

    def test_the_page_draws_columns_in_the_order_given(self):
        page = (HOME / "board" / "index.html").read_text()
        for name in COLUMNS:
            self.assertNotRegex(page, rf"\b{name}\b", "the page names no column: it draws what /board.json lists")
        self.assertIn(".columns", page)

    def test_a_task_with_an_open_question_needs_input_and_keeps_its_stage(self):
        t = self.task()
        self.session(t, "build")
        q = self.question(t, "Which label?\nThe ticket says two things.")
        board = self.board()
        self.assertEqual(len(self.needs(board)), 1)
        item = self.needs(board)[0]
        self.assertEqual((item["task"], item["kind"]), (f"T{t}", "question"))
        self.assertIn(f"Q{q} Which label? …", item["text"])
        self.assertEqual(self.where(t, board), ["Building"])

    def test_a_task_waiting_on_the_user_needs_input(self):
        t = self.task("waiting_user")
        self.session(t, "build", status="waiting_user")
        self.assertEqual([(i["task"], i["kind"]) for i in self.needs()], [(f"T{t}", "waiting on you")])

    def test_a_general_question_needs_input(self):
        q = self.question(None, "Shall I tidy the profile?")
        item = self.needs()[0]
        self.assertEqual((item["task"], item["kind"]), (None, "question"))
        self.assertIn(f"Q{q} Shall I tidy the profile?", item["text"])

    # T423: a question in the option form (plan, "The option form") gives the board its ask.
    ASK = "Engineering: Which cache?"
    OPTIONS = [
        {"label": "Redis", "why": "already deployed", "recommended": True},
        {"label": "Memcached", "why": "lighter", "recommended": False},
        {"label": "None", "why": "the pages are fast enough", "recommended": False},
    ]

    def recorded(self, text):
        """The question a worker reported, recorded as the watcher does for a running session, and its board item."""
        self.report(self.session(self.task()), text)
        self.conn.execute("UPDATE questions SET asked_at='2026-12-12 09:00'")  # past the two minutes a new one is held
        self.conn.commit()
        return self.needs()[0]

    def test_a_question_with_options_gives_the_board_its_ask_alone(self):
        asked = f"{self.ASK} || - Memcached: lighter || * Redis: already deployed || - None: the pages are fast enough"
        self.assertEqual(self.recorded(asked)["text"], f"Q1 {self.ASK}")

    def test_a_question_whose_options_do_not_parse_stays_text(self):
        text = f"{self.ASK} || * Redis: already deployed || Memcached, which is lighter"
        q = self.question(None, text)
        item = self.needs()[0]
        self.assertEqual(item["text"], f"Q{q} {text}")

    def test_the_worker_rules_option_example_is_in_the_option_form(self):
        rules = (HOME / "templates" / "worker-rules.md").read_text()
        example = re.search(r"report needs-decision '([^'`]*\|\|[^'`]*)'", rules)
        self.assertIsNotNone(example, "the worker rules show a needs-decision report in the option form")
        item = self.recorded(example.group(1))
        self.assertNotIn("||", item["text"], item)

    def test_a_plan_awaiting_approval_needs_input_until_approved(self):
        self.settings({"plan_approval": True})
        t = self.planned_and_checked()
        self.assertEqual([(i["task"], i["kind"]) for i in self.needs()], [(f"T{t}", "plan awaiting approval")])
        self.assertEqual(self.where(t), ["Planning"])
        self.event(t, "plan-approve", hwlib.plan_event_text("/w/plan.md", 'approved: "ok"'))
        self.assertEqual(self.needs(), [])

    def test_a_plan_being_rewritten_awaits_no_approval_until_checked_again(self):
        self.settings({"plan_approval": True})
        t = self.planned_and_checked()
        s = self.session(t, "plan", plan="/w/plan.md")  # sent back: a new plan session writes it again
        self.assertEqual(self.needs(), [])
        self.conn.execute("UPDATE sessions SET status='finished' WHERE id=?", (s["id"],))
        self.event(t, "finish", hwlib.finish_event_text(s["id"], "plan"))
        self.assertEqual(self.needs(), [], "the new plan is not checked yet")
        self.event(t, "plan-check", hwlib.plan_event_text("/w/plan.md", "checked"))
        self.assertEqual([(i["task"], i["kind"]) for i in self.needs()], [(f"T{t}", "plan awaiting approval")])

    def test_a_plan_and_its_tasks_questions_count_as_one_item(self):
        # T434 D2: a plan and its task's open questions are brought together, so they count once
        self.settings({"plan_approval": True})
        t = self.planned_and_checked()
        self.question(t, "Which log entry keeps one?")
        self.question(t, "Merge or keep?")
        self.question(self.task(), "Another task's question")
        self.assertEqual(len(self.z.one_per_plan(self.needs())), 2)

    def test_a_checked_plan_needs_no_input_when_approval_is_off(self):
        self.planned_and_checked()
        self.assertEqual(self.needs(), [])

    def test_a_task_with_an_open_pr_needs_input_as_ready_for_review(self):
        t = self.task("pr_open")
        self.session(t, "build", status="closed", pr_url="https://github.com/o/r/pull/1")
        self.session(t, "review", status="closed", pr_url="https://github.com/o/r/pull/7")
        item = self.needs()[0]
        self.assertEqual((item["task"], item["kind"], item["url"]), (f"T{t}", "ready for review", "https://github.com/o/r/pull/7"))
        self.assertEqual(self.where(t), ["Reviewing"])

    def test_a_task_whose_done_summary_named_its_pr_needs_input_as_ready_for_review(self):
        t = self.task()
        s = self.session(t, "build")
        self.z.record_block(self.conn, s, _load.block(self.z, "done", "opened https://github.com/o/r/pull/3", qa="ran the suite"))
        self.assertEqual([(i["kind"], i["url"]) for i in self.needs() if i["task"] == f"T{t}"], [("ready for review", "https://github.com/o/r/pull/3")])

    def test_not_started_and_parked_tasks_are_in_the_backlog(self):
        intake, parked, active = self.task("intake"), self.task("parked"), self.task("active")
        board = self.board()
        self.assertEqual([c["task"] for c in self.column("Backlog", board)["cards"]], [f"T{intake}", f"T{parked}", f"T{active}"])
        self.assertEqual(self.card(parked, board)["marks"], ["parked", "waiting"])
        self.assertEqual(self.card(intake, board)["marks"], ["waiting"])

    def test_a_running_step_puts_its_task_in_that_steps_column(self):
        tasks = {hat: self.task() for hat in ("plan", "build", "qa", "review", None)}
        for hat, t in tasks.items():
            self.session(t, hat)
        board = self.board()
        self.assertEqual([self.where(t, board) for t in tasks.values()], [["Planning"], ["Building"], ["Verifying"], ["Reviewing"], ["Building"]])

    def test_between_steps_a_task_stays_in_its_last_steps_column(self):
        t = self.task()
        self.session(t, "plan", status="closed")
        self.session(t, "build", status="finished")
        self.assertEqual(self.where(t), ["Building"])

    def test_finished_tasks_are_done_newest_first(self):
        old, new = self.task("done", updated="2026-12-01 10:00"), self.task("done", updated="2026-12-11 10:00")
        done = self.column("Done")
        self.assertEqual([c["task"] for c in done["cards"]], [f"T{new}", f"T{old}"])
        self.assertEqual(done["more"], 0)

    def test_the_done_column_is_marked_finished(self):
        board = self.board()
        self.assertEqual([c["name"] for c in board["columns"] if c["finished"]], ["Done"])  # the page sets it quieter

    def test_a_card_says_whether_its_worker_runs_now(self):
        t = self.task()
        s = self.session(t, "build")
        self.assertIs(self.card(t)["running"], True)
        self.conn.execute("UPDATE sessions SET status='finished' WHERE id=?", (s["id"],))
        self.conn.commit()
        self.assertIs(self.card(t)["running"], False)
        self.assertIs(self.card(self.task("intake"))["running"], False)

    def test_done_shows_the_newest_ten_and_counts_the_rest(self):
        tasks = [self.task("done", updated=f"2026-12-{day:02d} 10:00") for day in range(1, 13)]
        done = self.column("Done")
        self.assertEqual([c["task"] for c in done["cards"]], [f"T{t}" for t in reversed(tasks[2:])])
        self.assertEqual(done["more"], 2)

    def test_a_task_verified_and_reviewed_at_once_is_verifying_then_reviewing(self):
        t = self.task()
        qa = self.session(t, "qa")
        self.session(t, "review")
        self.assertEqual(self.where(t), ["Verifying"])
        self.assertEqual(self.card(t)["marks"], ["review also running"])
        self.conn.execute("UPDATE sessions SET status='closed' WHERE id=?", (qa["id"],))
        self.conn.commit()
        self.assertEqual(self.where(t), ["Reviewing"])
        self.assertEqual(self.card(t)["marks"], [])

    def test_an_analyst_task_is_building_marked_analysis(self):
        t = self.task()
        self.session(t, "analyst")
        self.assertEqual(self.where(t), ["Building"])
        self.assertEqual(self.card(t)["marks"], ["analysis"])

    def test_a_cancelled_task_is_hidden(self):
        t = self.task("cancelled")
        self.question(t, "Still wanted?")
        board = self.board()
        self.assertEqual(self.where(t, board), [])
        self.assertNotIn(f"T{t}", [i["task"] for i in self.needs(board)])

    def test_an_in_review_task_without_sessions_is_reviewing(self):
        t = self.task("in_review")
        self.assertEqual(self.where(t), ["Reviewing"])


class BoardCostTests(BoardCase):
    def test_each_task_carries_its_total_tokens(self):
        t = self.task()
        self.transcript(self.session(t, "plan", status="closed", runtime_id="rid-1"), ONE[0])
        self.transcript(self.session(t, "build", runtime_id="rid-2"), ONE[1])
        card = self.card(t)
        self.assertEqual((card["tokens"], card["not_counted"]), (ONE_FIGURE[4], ""))

    def test_a_task_names_sessions_not_counted(self):
        t = self.task()
        self.transcript(self.session(t, "plan", status="closed", runtime_id="rid-1"), *ONE)
        self.session(t, "build")
        card = self.card(t)
        self.assertEqual((card["tokens"], card["not_counted"]), (ONE_FIGURE[4], "1 session not counted"))

    def test_a_task_without_sessions_has_no_cost(self):
        t = self.task("intake")
        card = self.card(t)
        self.assertEqual((card["tokens"], card["not_counted"]), (None, ""))


class BoardHidesDetailTests(BoardCase):
    def test_the_board_hides_hats_sessions_plans_and_events(self):
        t = self.task()
        s = self.session(t, "build", plan="/w/T1-plan.md")
        self.event(t, "spawn", "spawned the worker build-t1")
        self.question(t, "Which label?")
        text = json.dumps(self.board())
        for detail in (f"S{s['id']}", '"build"', "build-t", "T1-plan.md", "spawned", "spawn", '"hat"'):
            self.assertNotIn(detail, text)


class WeeklyFigureTests(BoardCase):
    """T549: the median price-weighted tokens of the tasks finished this week and last."""

    def finished(self, *sessions, weeks_ago=0, status="done"):
        """A task with one session per entry of `sessions`: the tokens its spend record holds (None: not counted), or
        False for a session with no record."""
        when = f"{datetime.now() - timedelta(weeks=weeks_ago):%Y-%m-%d %H:%M}"
        t = self.task(status, updated=when)
        for tokens in sessions:
            s = self.session(t, status="closed")
            if tokens is not False:
                self.z.save_spend(self.conn, {"session": s["id"], "tokens": tokens})
        self.conn.commit()

    def test_each_week_shows_the_median_weighted_tokens_of_its_finished_tasks_and_their_count(self):
        self.finished({"input": 1_000_000})  # weighted 1.0M
        self.finished({"cache_write": 500_000}, {"cache_read": 4_000_000})  # 1.0M + 0.2M
        self.finished({"output": 1_000_000})  # 5.0M
        self.finished({"input": 1_500_000}, weeks_ago=1)
        # none of these counts
        self.finished({"input": 9_000_000}, weeks_ago=2)
        self.finished({"input": 9_000_000}, status="active")
        self.finished({"input": 9_000_000}, None)
        self.finished({"input": 9_000_000}, False)
        self.finished()
        self.assertEqual(self.board()["weekly"], "Tokens per finished task: 1.2M this week (3 tasks), 1.5M last week (1 task). Target: 1.1M or less.")

    def test_a_week_with_no_finished_task_says_so(self):
        self.assertEqual(
            self.board()["weekly"],
            "Tokens per finished task: no finished task this week, no finished task last week. Target: 1.1M or less.",
        )


class BoardServerCase(BoardCase):
    def setUp(self):
        super().setUp()
        self.server = self.z.board_server(0)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def request(self, method="GET", path="/board.json", host=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        conn.request(method, path, headers={"Host": host or f"127.0.0.1:{self.port}"})
        r = conn.getresponse()
        body = r.read()
        conn.close()
        return r.status, body


class BoardServerTests(BoardServerCase):
    def test_the_board_follows_each_write(self):
        t = self.task()
        self.session(t, "build")
        status, body = self.request()
        self.assertEqual(status, 200)
        self.assertEqual(self.where(t, json.loads(body)), ["Building"])
        with patch.object(self.z, "require_lock"):
            self.z.cmd_task(["set", str(t), "status=pr_open"])
        board = json.loads(self.request()[1])
        self.assertEqual([(i["task"], i["kind"]) for i in board["needs_input"]], [(f"T{t}", "ready for review")])

    def test_the_board_listens_on_this_machine_only(self):
        self.assertEqual(self.server.server_address[0], "127.0.0.1")

    def test_a_request_for_another_host_is_refused(self):
        self.task()
        for host in ("evil.example", f"evil.example:{self.port}", f"127.0.0.1.evil.example:{self.port}"):
            status, body = self.request(host=host)
            self.assertEqual(status, 403, host)
            self.assertNotIn(b"Widget", body)
        self.assertEqual(self.request(host=f"localhost:{self.port}")[0], 200)

    def test_the_board_only_serves_reads(self):
        for method in ("POST", "PUT", "DELETE", "PATCH"):
            self.assertEqual(self.request(method)[0], 405, method)
        self.assertEqual(self.request(path="/other")[0], 404)
        self.assertEqual(self.request(path="/")[0], 200)
        self.assertEqual(self.request("HEAD")[0], 200)

    def test_the_board_serves_its_bundled_fonts_only(self):
        font = next((HOME / "board" / "fonts").glob("*.ttf"))
        status, body = self.request(path=f"/fonts/{font.name}")
        self.assertEqual((status, body), (200, font.read_bytes()))
        for path in ("/fonts/../hw", "/fonts/none.ttf", "/fonts/OFL-Piazzolla.txt", "/fonts/OFL-HankenGrotesk.txt", "/fonts/"):
            self.assertEqual(self.request(path=path)[0], 404, path)


class BoardOnlyItsPageTests(BoardServerCase):
    """T525: the board serves its page, its data and its fonts, and nothing else."""

    def test_the_board_serves_only_its_page_data_and_fonts(self):
        self.settings({"plan_approval": True})
        plan = self.root / "plan.md"
        plan.write_text("# Plan\n")
        t = self.task()
        planned = self.session(t, "plan", status="finished", plan=str(plan))
        self.event(t, "finish", hwlib.finish_event_text(planned["id"], "plan"))
        self.event(t, "plan-check", hwlib.plan_event_text(str(plan), "checked"))
        running = self.session(self.task(), "build", "running")
        self.report(running, "Which? || * One: a || - Two: b")
        self.conn.execute("UPDATE questions SET asked_at='2026-12-12 09:00'")  # past the two minutes a new one is held
        self.conn.commit()
        with patch.object(self.z, "read_screen", return_value="screen"):
            for path in ("/workers.json", "/chat.json", f"/chat/T{t}.json", f"/screen/S{running['id']}", f"/plan/T{t}"):
                self.assertEqual(self.request(path=path)[0], 404, path)
        board = json.loads(self.request()[1])
        self.assertEqual(set(board), {"columns", "needs_input", "updated", "weekly"})
        self.assertEqual(len(board["needs_input"]), 2)
        self.assertEqual([item for item in board["needs_input"] if "options" in item], [])


class ListsCase(BoardCase):
    """What each command says waits on the user (T541)."""

    def said(self, command, *args):
        self.output.truncate(0)
        self.output.seek(0)
        with patch.object(self.z, "holds_lock", return_value=False), patch.object(self.z, "live_agents", return_value={}):
            command(list(args))
        return self.output.getvalue()

    def lists(self):
        """The "waiting on you" part of `status`, `status --full` and `start`."""
        return (
            self.said(self.z.cmd_status).split("Waiting on you:\n")[1].split("\nIn progress:")[0],
            self.said(self.z.cmd_status, "--full").split("## Waiting on you\n\n")[1].split("\n\n## ")[0],
            self.said(self.z.cmd_status, "--brief").split("Waiting on the user:\n")[1].split("\nSessions running:")[0],
        )

    def task_line(self, task):
        return next(line for line in self.said(self.z.cmd_status).splitlines() if line.startswith(f"  T{task} ") and " closed sessions" in line)


class OneListTests(ListsCase):
    def test_every_list_says_nothing_waits(self):
        self.task()
        self.assertEqual([part.strip() for part in self.lists()], ["nothing", "- Nothing.", "nothing"])
        self.assertEqual(self.said(self.z.cmd_next), "Nothing needs you.\n")
        self.assertEqual(self.needs(), [])

    def test_status_start_next_and_board_name_the_same_items(self):
        self.settings({"plan_approval": True})
        asked = self.task()
        self.question(asked, "Which label?")
        planned = self.planned_and_checked()
        pr = self.task("pr_open")
        for part in self.lists():
            for task, kind in ((asked, "question"), (planned, "plan awaiting approval"), (pr, "ready for review")):
                self.assertIn(f"T{task} {kind} (", part)
            self.assertEqual(len(part.strip().splitlines()), 3, part)
        self.assertIn("1 of 3 · ", self.said(self.z.cmd_next))
        self.assertEqual(sorted(item["task"] for item in self.needs()), sorted(f"T{t}" for t in (asked, planned, pr)))

    def test_start_never_drops_a_question(self):
        for _ in range(13):
            self.task("pr_open", updated="2026-12-11 10:00")
        asked = self.task()
        for text in ("Which label?", "Which colour?"):
            self.question(asked, text)
        part = self.lists()[2].splitlines()
        self.assertEqual([line.split()[0] for line in part[:2]], [f"T{asked}"] * 2)  # questions first
        self.assertEqual(part[-1].strip(), "… 1 more omitted")  # the cap is for the rest alone
        self.assertEqual(len(part), 2 + self.z.BRIEF_LINES + 1)


class HoldTests(ListsCase):
    def test_everything_but_a_new_worker_question_shows_at_once(self):
        self.settings({"plan_approval": True})
        asked = self.z.now()
        self.question(None, "Asked by no worker", asked=asked)
        self.task("waiting_user", updated=asked)
        self.task("pr_open", updated=asked)
        self.planned_and_checked()
        kinds = sorted(item["kind"] for item in self.needs())
        self.assertEqual(kinds, ["plan awaiting approval", "question", "ready for review", "waiting on you"])

    def asked_by_a_worker(self):
        """A running build that has just asked: (its task, the question's number)."""
        t = self.task()
        s = self.session(t, "build")
        q = self.z.add_question(self.conn, t, s["id"], "Red or blue?")
        self.conn.commit()
        return t, q

    def pass_two_minutes(self):
        earlier = (datetime.now() - timedelta(minutes=3)).strftime("%Y-%m-%d %H:%M")
        self.conn.execute("UPDATE questions SET asked_at=?", (earlier,))
        self.conn.commit()

    def test_a_new_worker_question_is_left_out_of_every_list_for_two_minutes(self):
        self.asked_by_a_worker()
        self.assertEqual([part.strip() for part in self.lists()], ["nothing", "- Nothing.", "nothing"])
        self.assertEqual(self.said(self.z.cmd_next), "Nothing needs you.\n")
        self.assertEqual(self.needs(), [])
        self.pass_two_minutes()
        for part in self.lists():
            self.assertIn("Red or blue?", part)
        self.assertIn("Red or blue?", self.said(self.z.cmd_next))
        self.assertEqual(len(self.needs()), 1)

    def notified(self):
        with patch.object(self.z, "holds_lock", return_value=True), patch.object(self.z, "live_agents", return_value={}):
            with patch.object(self.z.hwrunner, "notify") as notify:
                self.z.notify_waiting(self.conn)
        return notify.call_count

    def test_a_new_worker_question_notifies_only_after_two_minutes(self):
        self.asked_by_a_worker()
        self.assertEqual(self.notified(), 0)
        self.pass_two_minutes()
        self.assertEqual(self.notified(), 1)

    def test_a_question_answered_within_two_minutes_never_shows(self):
        t, q = self.asked_by_a_worker()
        self.assertEqual(self.needs(), [])
        self.z.answer_question(self.conn, self.z.question(self.conn, q), "Red", by=hwlib.HERDWRIGHT_ANSWER)
        self.conn.commit()
        self.pass_two_minutes()
        self.assertEqual(self.needs(), [])
        self.assertEqual(self.notified(), 0)


class WaitingTests(ListsCase):
    def test_a_task_with_a_running_worker_does_not_say_waiting(self):
        t = self.task()
        self.session(t, "build")
        self.assertEqual(self.card(t)["marks"], [])
        self.assertNotIn("waiting", self.task_line(t))

    def test_an_idle_task_says_waiting_and_why(self):
        self.settings({"plan_approval": True})
        planned = self.planned_and_checked()
        asked = self.task("waiting_user")
        self.question(asked, "Which label?")
        pr = self.task("pr_open")
        queued = self.task()
        self.event(queued, "queued", self.z.hwconductor.queue_text("review", [str(queued), "repo=widget", "hat=review"]))
        for task, why in ((planned, "your approval"), (asked, "your answer"), (pr, "your review"), (queued, "a free slot")):
            self.assertEqual(self.card(task)["marks"], [f"waiting: {why}"])
            self.assertIn(f" · waiting: {why} · ", self.task_line(task))

    def test_the_slot_waits_are_read_once_per_render(self):
        for _ in range(3):
            self.task()
        for render in (lambda: self.said(self.z.cmd_status), lambda: self.z.render_status(self.conn, {}), lambda: self.z.board_data(self.conn)):
            with patch.object(self.z.hwconductor, "waiting_for_slot", wraps=self.z.hwconductor.waiting_for_slot) as read:
                render()
            self.assertEqual(read.call_count, 1)

    def test_a_held_answer_says_waiting_for_a_free_slot(self):
        t = self.task()
        s = self.session(t, "build", "waiting_user")
        self.question(t, "Which label?")
        self.conn.execute("UPDATE questions SET status='answered', answer='x', session_id=?", (s["id"],))
        self.conn.commit()
        with patch.object(self.z, "slot_free", return_value=False):
            self.assertEqual(self.card(t)["marks"], ["waiting: a free slot"])
        with patch.object(self.z, "slot_free", return_value=True):  # it is about to be prompted: no reason is known
            self.assertEqual(self.card(t)["marks"], ["waiting"])

    def test_an_idle_task_with_no_known_reason_says_only_waiting(self):
        t = self.task()
        self.assertEqual(self.card(t)["marks"], ["waiting"])
        self.assertIn(" · waiting · ", self.task_line(t))


class ResultTests(ListsCase):
    def test_a_finished_task_with_no_result_shows_only_its_title(self):
        t = self.task("done", title="Widget")
        self.assertIsNone(self.card(t).get("result"))
        finished = self.said(self.z.cmd_status).split("Recently finished")[1]
        self.assertTrue(finished.rstrip().endswith("Widget"), finished)

    def shows(self, task, sentence):
        self.assertEqual(self.card(task)["result"], sentence)
        for args in ((), ("--full",)):
            finished = self.said(self.z.cmd_status, *args).split("Recently finished")[1]
            self.assertTrue(finished.rstrip().endswith(sentence), finished)

    def test_a_finished_task_shows_its_builds_first_sentence(self):
        t = self.task("done")
        build = self.session(t, "build", status="closed")
        self.conn.execute("UPDATE sessions SET summary='Fixed the label. Tests pass.' WHERE id=?", (build["id"],))
        self.event(t, "done", "Reviewed the label. Clean.")
        self.shows(t, "Fixed the label.")

    def test_a_finished_task_without_a_build_shows_its_latest_done(self):
        t = self.task("done")
        self.event(t, "done", "Read the logs. Found nothing.")
        self.event(t, "done", "Traced the crash. It is the parser.")
        self.shows(t, "Traced the crash.")


class NotifyTests(ListsCase):
    def test_a_command_survives_a_missing_herdr(self):
        self.conn.commit()  # opening the database leaves a write open
        with patch.dict(os.environ, {"PATH": str(self.root / "no-bin")}), patch.object(self.z, "require_lock"):
            with patch.object(self.z, "holds_lock", return_value=True), patch.object(self.z.hwrunner, "notify", self.z.hwrunner.real_notify):
                self.z.cmd_q(["add", "-", "Post it?"])
        self.assertIn("Post it?", self.z.render_status(self.conn, live={}))

    def write(self):
        """A command of the lock holder changes what waits: the notifications it sent, as herdr was asked."""
        sent = []
        herdr = lambda cmd, **options: sent.append(cmd) or hwlib.Result(0, "", "")  # noqa: E731
        with patch.object(self.z, "holds_lock", return_value=True), patch.object(self.z, "live_agents", return_value={}):
            with patch.object(self.z.hwrunner, "notify", self.z.hwrunner.real_notify), patch.object(hwlib, "run_bounded", herdr):
                self.z.notify_waiting(self.conn)
        return sent

    def test_each_new_item_notifies_once(self):
        self.assertEqual(self.write(), [])
        t = self.task()
        self.question(t, "Which label?")
        (sent,) = self.write()
        self.assertEqual(sent[:3], ["herdr", "notification", "show"])
        self.assertEqual(sent[sent.index("--sound") + 1], "request")
        self.assertEqual(sent[sent.index("--body") + 1], "Which label?")
        self.assertNotRegex(" ".join(sent), r"\b[TQS]\d+\b")
        self.assertEqual(self.write(), [])

    def test_an_item_that_left_and_came_back_notifies_again(self):
        self.settings({"plan_approval": True})
        t = self.planned_and_checked()
        self.assertEqual(len(self.write()), 1)
        s = self.session(t, "plan", plan="/w/plan.md")  # sent back: a new plan session writes it again
        self.assertEqual(self.write(), [])
        self.conn.execute("UPDATE sessions SET status='finished' WHERE id=?", (s["id"],))
        self.event(t, "finish", hwlib.finish_event_text(s["id"], "plan"))
        self.event(t, "plan-check", hwlib.plan_event_text("/w/plan.md", "checked"))
        self.assertEqual(len(self.write()), 1)


class BoardPageTests(BoardCase):
    def page(self):
        return (HOME / "board" / "index.html").read_text()

    def test_the_page_refreshes_its_data_on_a_timer(self):
        page = self.page()
        self.assertIn("/board.json", page)
        self.assertRegex(page, r"setInterval\([^)]*3000\s*\)")

    def test_the_page_draws_a_cards_result(self):
        self.assertIn('el("p", "result", card.result)', self.page())

    def test_the_page_has_a_remembered_light_and_dark_switch(self):
        page = self.page()
        self.assertRegex(page, r'<button[^>]*id="theme"[^>]*aria-pressed')  # a real button: keyboard-reachable
        self.assertIn("localStorage", page)  # the choice is remembered in the browser
        self.assertIn('matchMedia("(prefers-color-scheme: dark)")', page)  # it starts from the system setting
        self.assertIn(':root[data-theme="dark"]', page)

    def test_the_columns_are_equal_whatever_they_hold(self):
        page = self.page()
        self.assertRegex(page, r"\.columns \{[^}]*grid-auto-columns: minmax\(\d+rem, 1fr\)")
        self.assertNotRegex(page, r"\.column[^{]*\{[^}]*\bflex(-grow|-basis)?:", "no column sizes itself to its cards")

    def test_a_full_column_shows_a_few_cards_and_expands(self):
        page = self.page()
        self.assertRegex(page, r"const CARD_LIMIT = \d+;")
        self.assertRegex(page, r"\.card \.title \{[^}]*-webkit-line-clamp: 2")  # titles clamp to two lines

    def test_the_header_draws_the_weekly_figure(self):
        page = self.page()
        header = page[page.index('<header class="bar">') : page.index("</header>")]
        self.assertIn('<p class="weekly" id="weekly" title="the median, weighted by price"></p>', header)
        self.assertIn('document.getElementById("weekly").textContent = board.weekly || "";', page)  # an older server sends none

    def test_on_a_phone_the_needs_strip_shows_whole(self):
        page = self.page()
        opened = re.search(r"@media \(max-width: 60rem\) \{(?=\s*\.pinned)", page).end()  # whatever the indentation
        depth, end = 1, opened
        while depth:  # the media block runs to its closing brace
            depth += {"{": 1, "}": -1}.get(page[end], 0)
            end += 1
        phone = page[opened:end]
        self.assertRegex(phone, r"\.needs \{[^}]*max-height: none")  # no row clipped (user, 2026-12-12)

    def test_the_board_needs_no_node_at_run_time(self):
        page = self.page()
        self.assertNotRegex(page, r"""(src|href)\s*=(?!\s*["']?(#|data:image/svg\+xml,))""", "everything is inline but the bundled fonts")
        self.assertNotRegex(page.replace("xmlns='http://www.w3.org/2000/svg'", ""), r"@import|https?://")  # the tab icon's namespace loads nothing
        self.assertNotRegex(page, r"""url\((?!"/fonts/[A-Za-z0-9-]+\.ttf"\))""", "the only URLs are the board's own fonts")
        for code in (self.z.board_server, self.z.serve_board, self.z.board_line):
            self.assertNotRegex(inspect.getsource(code), r"\b(node|npx|npm)\b")

    def test_every_font_the_page_loads_is_bundled_and_licensed(self):
        fonts = re.findall(r'url\("/fonts/([A-Za-z0-9-]+\.ttf)"\)', self.page())
        self.assertTrue(fonts)
        licences = (HOME / "THIRD_PARTY_LICENSES.md").read_text()
        for font in fonts:
            self.assertTrue((HOME / "board" / "fonts" / font).is_file(), font)
            self.assertIn(f"`board/fonts/{font}`", licences)
            licence = f"OFL-{font.removesuffix('.ttf')}.txt"
            self.assertIn(f"`board/fonts/{licence}`", licences)
            self.assertIn("SIL OPEN FONT LICENSE Version 1.1", (HOME / "board" / "fonts" / licence).read_text())
        self.assertIn("SIL Open Font License, Version 1.1", licences)

    def test_the_board_is_set_in_piazzolla_and_hanken_grotesk(self):
        page = self.page()
        faces = dict(re.findall(r'font-family: "?([\w ]+)"?;\s*src: url\("([^"]+)"\)', page))
        self.assertEqual(faces, {"Piazzolla": "/fonts/Piazzolla.ttf", "Hanken Grotesk": "/fonts/HankenGrotesk.ttf"})
        self.assertTrue(variable(page, "--font-display").startswith("Piazzolla,"))
        self.assertTrue(variable(page, "--font-body").startswith('"Hanken Grotesk",'))
        self.assertNotIn("Red Hat", page)
        self.assertEqual(list((HOME / "board" / "fonts").glob("*RedHat*")), [])

    def test_every_board_colour_is_readable_in_both_themes(self):
        light, _, dark = self.page().partition(':root[data-theme="dark"] {')
        for theme, css in (("light", light), ("dark", dark)):
            for seen, ground, least in BOARD_COLOURS:
                with self.subTest(theme, seen=seen, ground=ground):
                    self.assertIn(f"{seen}:", css, "the theme has this colour")
                    self.assertGreaterEqual(contrast(luminance(variable(css, seen)), luminance(variable(css, ground))), least)
        strip = re.search(r"\.strip \.container \{([^}]*)\}", self.page())[1]
        for colour, used in {"ink": "strip-ink", "ink-2": "strip-ink", "muted": "strip-muted", "hover": "strip-hover", "focus": "color-accent"}.items():
            self.assertIn(f"--color-{colour}: var(--{used});", strip, "the dark strip has its own ink and focus ring")

    def test_selected_text_is_readable_on_the_board(self):
        light, _, dark = self.page().partition(':root[data-theme="dark"] {')
        marked = re.search(r"::selection \{([^}]*)\}", self.page())[1]
        ground, text = (re.search(rf"(?<![-\w]){name}: var\((--[\w-]+)\)", marked)[1] for name in ("background", "color"))
        strip = dict(re.findall(r"(--[\w-]+): var\((--[\w-]+)\)", re.search(r"\.strip \.container \{([^}]*)\}", self.page())[1]))
        for theme, css in (("light", light), ("dark", dark)):
            for place, names in (("page", (text, ground)), ("strip", (strip.get(text, text), strip.get(ground, ground)))):
                with self.subTest(theme, place=place):
                    self.assertGreaterEqual(contrast(*(luminance(variable(css, name)) for name in names)), READABLE)

    def test_the_board_shows_the_herdwright_mark_from_inside_the_page(self):
        page = self.page()
        shapes = re.search(r"<g .*</g>", (HOME / "docs" / "favicon.svg").read_text())[0]
        title = re.search(r"<h1>(.*?)</h1>", page, re.S)[1]
        self.assertRegex(title, r'<svg [^>]*aria-hidden="true"')
        inline = re.sub(r"\s+(?=/?>)", "", re.sub(r">\s+<", "><", title))  # whatever the formatter did
        self.assertIn(shapes, inline)
        icon = re.search(r"""<link\s+rel="icon"\s+href="data:image/svg\+xml,([^"]*)\"""", page)
        self.assertTrue(icon, "the tab icon is written into the page")
        self.assertIn(shapes, unquote(icon[1]).replace("'", '"'))


class BoardStartTests(BoardCase):
    def setUp(self):
        super().setUp()
        self.addCleanup(self.stop_board)

    def stop_board(self):
        """End the board a test started, and wait until it is gone: no test leaves a process running."""
        pid = (hwlib.read_json(self.z.BOARD_PID_PATH) or {}).get("pid")
        deadline = time.time() + 10
        while pid and self.z.board_alive():
            with contextlib.suppress(OSError):
                os.kill(pid, signal.SIGTERM)
            self.assertLess(time.time(), deadline, "the board did not stop")
            time.sleep(0.05)

    def start(self):
        self.output.seek(0)
        self.output.truncate(0)
        with (
            patch.object(self.z, "cmd_lock"),
            patch.object(self.z, "holds_lock", return_value=True),
            patch.object(self.z, "live_agents", return_value={}),
            patch.object(self.z, "watcher_alive", return_value=None),
            patch.object(self.z, "start_closed_work_check"),
            patch.object(self.z, "queue_pending", return_value=[]),
            patch.object(self.z, "script_findings", return_value=[]),
        ):
            self.z.cmd_start([])
        return self.output.getvalue()

    def test_start_starts_the_board_and_prints_its_link(self):
        port = free_port()
        self.settings({"runtime": "claude", "board_port": port})
        out = self.start()
        self.assertIn(f"\nboard: http://127.0.0.1:{port}/\n", out)
        self.assertTrue(self.z.board_alive())
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        conn.request("GET", "/board.json")
        self.assertEqual([c["name"] for c in json.loads(conn.getresponse().read())["columns"]], COLUMNS)
        conn.close()

    def test_a_second_start_reuses_the_running_board(self):
        port = free_port()
        self.settings({"runtime": "claude", "board_port": port})
        self.start()
        pid = self.z.board_alive()
        self.assertIn(f"\nboard: http://127.0.0.1:{port}/\n", self.start())
        self.assertEqual(self.z.board_alive(), pid)

    def test_start_says_when_the_board_did_not_start(self):
        with socket.socket() as taken:
            taken.bind(("127.0.0.1", 0))
            taken.listen()
            port = taken.getsockname()[1]
            self.settings({"runtime": "claude", "board_port": port})
            out = self.start()
        self.assertIn(f"\nboard: not started: port {port} is taken by another program (choose another with board_port in config/settings.json)\n", out)
        self.assertIsNone(self.z.board_alive())

    def test_start_says_so_when_a_program_listens_on_every_address_at_the_port(self):
        """Review S1423: on macOS a bind to 127.0.0.1 succeeds beside a listener on 0.0.0.0."""
        with socket.socket() as taken:
            taken.bind(("0.0.0.0", 0))
            taken.listen()
            port = taken.getsockname()[1]
            self.settings({"runtime": "claude", "board_port": port})
            out = self.start()
        self.assertIn(f"\nboard: not started: port {port} is taken by another program", out)
        self.assertIsNone(self.z.board_alive())

    def test_the_board_start_fixture_leaves_no_daily_child_for_teardown(self):
        popen = self.z.subprocess.Popen

        def observe(command, *args, **kwargs):
            self.assertNotEqual(command[-1], "closed-work-check", "the daily child would outlive the board fixture")
            return popen(command, *args, **kwargs)

        with socket.create_server(("0.0.0.0", 0)) as taken, patch.object(self.z.subprocess, "Popen", side_effect=observe):
            self.settings({"runtime": "claude", "board_port": taken.getsockname()[1]})
            self.start()

    def test_start_reports_a_crashed_board_at_once(self):
        """A board server that exits right after launch is reported quickly, not after the 30 s budget."""
        port = free_port()
        self.settings({"runtime": "claude", "board_port": port})

        class Dead:
            """A Popen handle whose process exited right after launch."""

            def poll(self):
                return 1

        with patch.object(self.z.subprocess, "Popen", return_value=Dead()):
            started = time.time()
            result = self.z.board_line()
            elapsed = time.time() - started
        self.assertEqual(result, f"board: did not start: read {self.z.BOARD_LOG_PATH}")
        self.assertLess(elapsed, 5, "a crashed board must be reported at once, not after 30 s")
        self.assertIsNone(self.z.board_alive())

    def test_start_replaces_a_board_that_runs_older_code(self):
        """QA S1424: a board started before an update kept serving the old code."""
        port = free_port()
        self.settings({"runtime": "claude", "board_port": port})
        self.start()
        old = self.z.board_alive()
        with patch.object(self.z, "board_code", return_value="the code after an update"):
            self.assertIn(f"\nboard: http://127.0.0.1:{port}/\n", self.start())
        self.assertNotIn(self.z.board_alive(), (None, old))

    def test_a_change_of_the_boards_data_code_changes_its_fingerprint(self):
        before, read = self.z.board_code(), Path.read_bytes
        for name in ("status.py", "board.py"):
            with patch.object(Path, "read_bytes", lambda path: read(path) + (b"#" if path.name == name else b"")):
                self.assertNotEqual(self.z.board_code(), before, name)

    def test_the_fingerprint_covers_the_parts_when_bin_hw_is_reached_through_a_symlink(self):
        link = self.root / "hw"
        link.symlink_to(self.z.__file__)
        before = self.z.board_code()
        with patch.object(self.z, "__file__", str(link)):
            self.assertEqual(self.z.board_code(), before)

    def test_serve_board_waits_briefly_for_the_lock(self):
        """Review S1423: a `board_alive` poll holding the lock for a moment must not stop the new server."""

        class Served(Exception):
            pass

        self.z.BOARD_LOCK_PATH.parent.mkdir(parents=True, exist_ok=True)
        poll = open(self.z.BOARD_LOCK_PATH, "a")
        fcntl.flock(poll, fcntl.LOCK_EX)
        threading.Timer(0.3, poll.close).start()
        with patch.object(self.z, "board_server", side_effect=Served):
            self.assertRaises(Served, self.z.serve_board)
        self.z._board_lock.close()

    def test_the_board_port_defaults_to_8378_and_follows_board_port(self):
        self.settings({"runtime": "claude"})
        self.assertEqual(self.z.board_port(), 8378)
        port = free_port()
        self.settings({"runtime": "claude", "board_port": port})
        self.assertIn(f"\nboard: http://127.0.0.1:{port}/\n", self.start())


if __name__ == "__main__":
    unittest.main()
