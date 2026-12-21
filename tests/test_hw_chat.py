"""The team chat (T501): one channel; each team task has a task post by the coordinator, and every other message of the
task is a reply to it. Messages are kept for good, post silently, and are read as a thread (`bin/lib/hwchat.py`,
`bin/hw chat`)."""

import json
import re
import sqlite3
import unittest
from unittest.mock import patch

import _load  # noqa: F401  (puts bin/lib on sys.path)

import hwchat
from test_hw_team import TeamCase

SECONDS = re.compile(r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d")


class ChatCase(TeamCase):
    """Team mode on, task T20 ("Role guard") from the base case, and Maya on the team."""

    def setUp(self):
        super().setUp()
        self.teammate("maya")

    def new_task(self, tid, title="Another task"):
        self.conn.execute("INSERT INTO tasks(id,title,status,created_at,updated_at) VALUES (?,?,'active','x','x')", (tid, title))
        self.conn.commit()

    def messages(self, tid=20):
        return self.conn.execute("SELECT * FROM team_chat_messages WHERE task_id=? ORDER BY id", (tid,)).fetchall()

    def shown(self, tid=20):
        self.output.seek(0)
        self.output.truncate(0)
        self.z.cmd_chat(["show", f"T{tid}", "--json"])
        return json.loads(self.output.getvalue())


class ThreadTests(ChatCase):
    def test_a_reply_is_read_back_with_name_colour_text_and_time_under_the_task_post(self):
        hwchat.post(self.conn, 20, "maya", "Starting on the thread view.")
        thread = self.shown()
        self.assertEqual([m["speaker"] for m in thread], [hwchat.COORDINATOR, "maya"])
        post, reply = thread
        self.assertIsNone(post["reply_to"])
        self.assertIn("T20", post["text"])
        self.assertIn("Role guard", post["text"])
        self.assertEqual(reply["reply_to"], post["id"])
        self.assertEqual((reply["name"], reply["colour"], reply["text"]), ("Maya", "teal", "Starting on the thread view."))
        self.assertRegex(reply["at"], SECONDS)

    def test_each_message_carries_its_speakers_current_face_and_picture(self):
        """T505 (D4): a teammate who has a face shows it in the chat instead of the letter, read when the chat is read."""
        hwchat.post(self.conn, 20, "maya", "Before.")
        self.teammate("maya", face="7")
        picture = self.profile / "team" / "maya" / "face.png"
        picture.write_bytes(b"png")
        post, reply = self.shown()
        self.assertEqual((reply["face"], reply["face_file"]), (7, str(picture)))
        self.assertEqual((post["face"], post["face_file"]), (None, None))  # the coordinator has none
        [channel_post] = json.loads(self.request_channel())
        self.assertEqual((channel_post["face"], channel_post["face_file"]), (None, None))
        self.teammate("maya")
        self.assertEqual(self.shown()[1]["face"], None)  # a face taken away is gone from what she said before

    def request_channel(self):
        return json.dumps(hwchat.with_faces(hwchat.channel(self.conn)))

    def test_a_thread_holds_only_its_tasks_messages_in_the_order_posted(self):
        self.new_task(21)
        for tid, text in ((20, "one"), (21, "two"), (20, "three"), (21, "four"), (21, "five")):
            hwchat.post(self.conn, tid, "maya", text)
        self.assertEqual([m["text"] for m in self.shown(21)][1:], ["two", "four", "five"])
        self.assertEqual([m["text"] for m in self.shown(20)][1:], ["one", "three"])

    def test_the_plain_thread_names_who_said_what_and_when(self):
        hwchat.post(self.conn, 20, "maya", "Done with the guard.")
        self.output.seek(0)
        self.output.truncate(0)
        self.z.cmd_chat(["show", "T20"])
        line = self.output.getvalue().strip().splitlines()[-1]
        self.assertRegex(line, r"Maya.*Done with the guard\.")
        self.assertRegex(line, SECONDS.pattern)


class SayTests(ChatCase):
    def test_the_coordinator_says_a_line_on_a_team_task_and_nothing_on_another(self):
        self.z.cmd_chat(["say", "T20", "Merged."])
        self.assertEqual([(m["speaker"], m["text"]) for m in self.shown()][1:], [(hwchat.COORDINATOR, "Merged.")])
        self.settings(team_mode=False)
        self.new_task(21)
        self.z.cmd_chat(["say", "T21", "Merged."])
        self.assertEqual(self.messages(21), [])
        with self.assertRaises(SystemExit):
            self.z.cmd_chat(["say", "T20", "  "])


class TaskPostTests(ChatCase):
    def add_task(self, title="Fix the board"):
        self.output.seek(0)
        self.output.truncate(0)
        self.z.cmd_task(["add", f"title={title}"])
        return int(self.output.getvalue().strip().splitlines()[-1].removeprefix("T"))  # stderr shares the stream

    def test_adding_a_team_task_posts_its_id_and_title_as_the_coordinators_message(self):
        tid = self.add_task()
        (post,) = self.messages(tid)
        self.assertEqual((post["speaker"], post["reply_to"]), (hwchat.COORDINATOR, None))
        self.assertEqual(post["text"], hwchat.WORDS["task"].format(task=tid, title="Fix the board"))

    def test_a_failed_post_never_stops_the_task_being_added(self):
        with patch.object(hwchat, "post_task", side_effect=sqlite3.OperationalError("database is locked")):
            tid = self.add_task()
        self.assertEqual(self.conn.execute("SELECT title FROM tasks WHERE id=?", (tid,)).fetchone()["title"], "Fix the board")
        self.assertEqual(self.messages(tid), [])

    def test_a_task_added_with_team_mode_off_has_no_post(self):
        self.settings(team_mode=False)
        self.assertEqual(self.messages(self.add_task()), [])

    def test_a_first_reply_makes_the_task_post_first_and_only_once(self):
        self.assertEqual(self.messages(), [])
        hwchat.post(self.conn, 20, "maya", "first")
        hwchat.post(self.conn, 20, "maya", "second")
        rows = self.messages()
        self.assertEqual([r["reply_to"] is None for r in rows], [True, False, False])
        self.assertEqual(rows[0]["speaker"], hwchat.COORDINATOR)
        with self.assertRaises(sqlite3.IntegrityError):  # the unique index keeps one post however two writers race
            self.conn.execute(
                "INSERT INTO team_chat_messages(task_id,reply_to,speaker,name,colour,text,at) VALUES (20,NULL,'coordinator','Zed',NULL,'again','x')"
            )


class SystemLineTests(ChatCase):
    def test_a_failed_post_never_stops_the_event(self):
        with patch.object(hwchat, "post", side_effect=sqlite3.OperationalError("database is locked")):
            self.assertIsNone(hwchat.announce(self.conn, 20, "approved"))  # said on stderr, never raised
        self.assertIn("not posted", self.output.getvalue())
        hwchat.announce(self.conn, 20, "approved")
        self.assertEqual([m["text"] for m in self.shown()][1:], [hwchat.WORDS["approved"]])


class ChannelTests(ChatCase):
    def test_the_channel_lists_a_post_per_task_with_its_reply_count_and_last_reply(self):
        self.new_task(21, "Second")
        self.new_task(22, "Third")
        for n in range(12):
            hwchat.post(self.conn, 20, "maya", f"line {n}")
        hwchat.post(self.conn, 21, "maya", "only one")
        hwchat.post_task(self.conn, 22)
        channel = hwchat.channel(self.conn)
        self.assertEqual([(p["task"], p["replies"]) for p in channel], [("T20", 12), ("T21", 1), ("T22", 0)])
        self.assertRegex(channel[0]["last_reply"], SECONDS)
        self.assertIsNone(channel[2]["last_reply"])
        self.assertEqual(channel[0]["speaker"], hwchat.COORDINATOR)
        self.assertIn("Role guard", channel[0]["text"])


class NeverDeletedTests(ChatCase):
    def test_the_database_refuses_a_delete_or_an_update(self):
        hwchat.post(self.conn, 20, "maya", "kept")
        for statement in ("DELETE FROM team_chat_messages", "UPDATE team_chat_messages SET text='changed'"):
            with self.subTest(statement=statement), self.assertRaises(sqlite3.DatabaseError):
                self.conn.execute(statement)
        self.assertEqual([r["text"] for r in self.messages()][1:], ["kept"])

    def test_a_closed_task_and_a_removed_teammate_leave_the_thread_as_it_was(self):
        hwchat.post(self.conn, 20, "maya", "kept")
        before = self.shown()
        self.conn.execute("UPDATE tasks SET status='cancelled' WHERE id=20")
        self.conn.commit()
        self.team_command("remove", "maya")
        self.assertFalse((self.profile / "team" / "maya.md").exists())
        self.assertEqual(self.shown(), before)
        self.assertEqual((before[1]["name"], before[1]["colour"]), ("Maya", "teal"))


class SilentTests(ChatCase):
    def test_a_message_changes_no_count_alert_or_event(self):
        self.conn.execute("INSERT INTO questions(task_id,question,asked_at) VALUES (20,'Which?','2026-12-12 09:00')")
        self.conn.commit()
        events = self.conn.execute("SELECT COUNT(*) FROM events").fetchone()[0]
        before = self.z.board_data(self.conn)
        hwchat.post(self.conn, 20, "maya", "Found a problem.")
        after = self.z.board_data(self.conn)
        for key in ("needs_count", "needs_input", "columns"):
            self.assertEqual(after[key], before[key], key)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM events").fetchone()[0], events)


class TeamTaskOnlyTests(ChatCase):
    def test_nothing_is_posted_for_a_task_that_is_not_a_team_task(self):
        self.settings(team_mode=False)
        self.assertIsNone(hwchat.post(self.conn, 20, "maya", "off"))
        self.assertIsNone(hwchat.post_task(self.conn, 20))
        self.settings(team_mode=True)
        self.conn.execute(
            "INSERT INTO sessions(task_id,repo,base,branch,worktree,agent,status,hat,teammate,created_at,updated_at) "
            "VALUES (20,'api','main','b','/w','build-t20','running','build',NULL,'x','x')"
        )
        self.conn.commit()  # it began as a worker's task: it keeps that mode
        self.assertIsNone(hwchat.post(self.conn, 20, "maya", "old task"))
        self.assertEqual(self.messages(), [])
        self.assertEqual(hwchat.channel(self.conn), [])


if __name__ == "__main__":
    unittest.main()
