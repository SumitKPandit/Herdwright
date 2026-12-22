"""Real-runtime smoke for the watcher of a Claude Code coordinator: the installed `claude` (Haiku, lowest effort, no
tools) in a herdr session of its own, with this checkout's hooks, a throwaway profile and a throwaway project folder.

Not part of the default test run (its name does not match `test_*.py`), and skipped without `claude` or herdr:

    cd tests && python3 -B -m unittest -v smoke_watcher

It takes the user's Claude login and a few one-line turns, and shows one notification marked as a test. Before `claude`
is started it checks that the pane uses the throwaway profile and herdr session, so nothing reaches the user's own.
At the end it stops only that session and the processes carrying that profile.

It proves: a session's start leaves one watcher; herdr says `working` for a turn and the computer is held; a killed
watcher and keeper come back; after `/compact` there is one watcher and its wake arrives; with no hook waiting a wake is
typed into the pane, and is held while the input box holds text; after `/exit` and a new session there is one watcher.
"""

import contextlib
import json
import os
import re
import shutil
import signal
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
import uuid
from pathlib import Path

HOME = Path(__file__).resolve().parents[1]
HEADING = "Watcher events for Herdwright"
CLAUDE = ["--model", "haiku", "--effort", "low", "--tools", "", "--strict-mcp-config"]
NOT_PASSED_ON = ("HW_", "HERDR_", "CLAUDE", "OPENCODE_")  # this process's own session and herdr pane


def clean_env():
    return {k: v for k, v in os.environ.items() if k == "CLAUDE_CONFIG_DIR" or not k.startswith(NOT_PASSED_ON)}


@unittest.skipUnless(shutil.which("claude") and shutil.which("herdr"), "claude and herdr are needed")
class WatcherSmoke(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="hwsm", dir="/tmp")  # short: it is in every command line and path
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.profile, self.project = self.root / "profile", self.root / "project"
        (self.profile / "config").mkdir(parents=True)
        (self.profile / "profile.md").write_text("# Throwaway profile of a smoke test\nReply to everything with the single word OK.\n")
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]  # the board `start` serves must not be the user's
        (self.profile / "config" / "settings.json").write_text(json.dumps({"runtime": "claude", "board_port": port}))
        (self.profile / "config" / "projects.json").write_text(json.dumps({"worktree_root": str(self.root / "wt"), "repos": {}}))
        self.hooks()
        self.session = f"hw-smoke-{uuid.uuid4().hex[:6]}"
        self.herdr_cmd = ["herdr", "--session", self.session]
        transcripts = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "projects"
        self.transcripts = transcripts / re.sub(r"[^A-Za-z0-9]", "-", str(self.project))
        self.addCleanup(shutil.rmtree, self.transcripts, True)
        with (self.root / "herdr.log").open("w") as log:  # herdr's server of this session, in a process group of its own
            server = subprocess.Popen(
                [*self.herdr_cmd, "server"], stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, start_new_session=True, env=clean_env()
            )
        self.addCleanup(server.wait, 30)  # runs after stop_everything, which stops the session
        self.addCleanup(self.stop_everything)
        deadline = time.monotonic() + 30
        while self.herdr("workspace", "list").returncode:
            self.assertLess(time.monotonic(), deadline, f"herdr's server did not answer: {(self.root / 'herdr.log').read_text()}")
            time.sleep(0.2)

    def hooks(self):
        """The project's settings: this checkout's hooks, without the manual and start files (tokens, and not under test)."""
        hooks = json.loads((HOME / ".claude" / "settings.json").read_text())["hooks"]
        hooks["SessionStart"][0]["hooks"] = hooks["SessionStart"][0]["hooks"][:1]
        (self.project / ".claude").mkdir(parents=True)
        text = json.dumps({"hooks": hooks}).replace("$CLAUDE_PROJECT_DIR", str(HOME))
        (self.project / ".claude" / "settings.json").write_text(text)

    def stop_everything(self):
        for _ in range(3):  # the keeper first, or it starts the watcher again
            for pid in self.processes("watch --keep") + self.processes(""):
                try:
                    os.kill(pid, signal.SIGTERM)
                except OSError:
                    pass
            time.sleep(1)
        self.herdr("server", "stop")
        subprocess.run(["herdr", "session", "delete", self.session], capture_output=True, env=clean_env())
        left = self.processes("")
        for pid in left:
            os.kill(pid, signal.SIGKILL)
        self.say("cleanup: processes that needed SIGKILL", left)

    # ------------------------------------------------------------ reading the world

    def say(self, label, value):
        print(f"  {label}: {value}", flush=True)

    def herdr(self, *args):
        return subprocess.run([*self.herdr_cmd, *args], capture_output=True, text=True, env=clean_env(), timeout=90)

    def result(self, *args):
        r = self.herdr(*args)
        self.assertEqual(r.returncode, 0, f"herdr {' '.join(args)}: {r.stderr or r.stdout}")
        return json.loads(r.stdout)["result"]

    def processes(self, command):
        """Pids of the processes of this profile whose command line holds `command`."""
        ps = subprocess.run(["/bin/ps", "-E", "-ww", "-axo", "pid=,stat=,command="], capture_output=True, text=True).stdout
        mine = f"HW_PROFILE_DIR={self.profile}"
        return [
            int(f[0]) for line in ps.splitlines() if mine in line and command in line and (f := line.split()) and "Z" not in f[1] and int(f[0]) != os.getpid()
        ]

    def read(self, name):
        try:
            return json.loads((self.profile / ".cache" / name).read_text())
        except (OSError, ValueError):
            return {}

    def wakes(self):
        """The wake queue's events."""
        try:
            with contextlib.closing(sqlite3.connect(self.profile / "db" / "hw.db")) as conn:
                conn.row_factory = sqlite3.Row
                events = [dict(r) for r in conn.execute("SELECT * FROM wake_events ORDER BY id")]
        except sqlite3.Error:
            return []
        return [e | {"wake": json.loads(e["wake"]) if e["wake"] else None} for e in events]

    def log(self):
        path = self.profile / ".cache" / "watch.log"
        return path.read_text()[-2000:] if path.exists() else "(no watch.log)"

    def wait(self, what, test, timeout=60):
        deadline = time.monotonic() + timeout
        while not (value := test()):
            self.assertLess(time.monotonic(), deadline, f"waited {timeout} s for {what}\nwatch.log: {self.log()}\nscreen: {self.screen()}")
            time.sleep(1)
        return value

    def status(self):
        return next((a.get("agent_status") for a in self.result("agent", "list")["agents"] if a.get("pane_id") == self.pane), None)

    def screen(self):
        return self.herdr("pane", "read", self.pane, "--source", "visible").stdout if hasattr(self, "pane") else ""

    def rest(self):
        """Wait until the coordinator has been idle for 5 s: its turn and its turn-end hooks are over."""
        since = []

        def idle():
            if self.status() not in ("idle", "done"):
                since.clear()
                return False
            since.append(time.monotonic())
            return since[-1] - since[0] >= 5

        self.wait("the coordinator to be idle", idle, timeout=180)

    def transcript(self, session):
        path = self.transcripts / f"{session}.jsonl"
        return path.read_text() if path.exists() else ""

    def one_of_each(self):
        """Wait for one watcher and one keeper of this profile; returns their pids."""
        self.wait("one watcher and one keeper", lambda: len(self.processes("watch --daemon")) == 1 and len(self.processes("watch --keep")) == 1, timeout=120)
        time.sleep(8)  # longer than the keeper's restart gap: a second one would have shown
        watchers, keepers = self.processes("watch --daemon"), self.processes("watch --keep")
        self.assertEqual((len(watchers), len(keepers)), (1, 1), self.log())
        return watchers[0], keepers[0]

    # ------------------------------------------------------------ driving

    def open_pane(self):
        ws = self.result("workspace", "create", "--cwd", str(self.project), "--label", "smoke", "--env", f"HW_PROFILE_DIR={self.profile}")
        self.pane = ws["root_pane"]["pane_id"]
        time.sleep(2)
        seen = self.root / "pane-env"
        self.herdr("pane", "run", self.pane, f'printf "%s\\n%s\\n" "$HW_PROFILE_DIR" "$HERDR_SOCKET_PATH" > {seen}')
        profile, sock = self.wait("the pane's shell", lambda: seen.exists() and len(seen.read_text().split()) == 2 and seen.read_text().split())
        # refuse anything but the throwaway: a hook there must never reach the user's profile or live herdr
        self.assertTrue(Path(profile).resolve().is_relative_to(self.root), f"refusing: the pane's profile is {profile}")
        self.assertIn(self.session, sock, f"refusing: the pane's herdr is {sock}")
        self.socket = sock
        self.say("pane's profile and herdr socket", f"{profile} · {sock}")

    def start_claude(self, name):
        started = self.herdr("agent", "start", name, "--kind", "claude", "--pane", self.pane, "--timeout", "60000", "--", *CLAUDE)
        time.sleep(3)
        if "Yes, I trust this folder" in self.screen():  # the throwaway project is new to Claude Code (hwclaude.DIALOGS)
            self.herdr("pane", "send-keys", self.pane, "down", "enter")
        holder = self.wait(f"the session to take the lock (agent start said {started.stderr or 'ok'})", lambda: self.read("hw.lock").get("agent_session"), 90)
        self.rest()
        return holder

    def prompt(self, text):
        self.result("agent", "prompt", self.pane, text)

    def sql(self, statement, *args):
        conn = sqlite3.connect(self.profile / "db" / "hw.db", timeout=30)
        with conn:
            conn.execute(statement, args)
        conn.close()

    def track(self, agent, external=0):
        """A tracked session in a pane herdr does not have: the watcher reports it gone (an external one is left alone)."""
        self.sql(
            "INSERT INTO sessions(task_id,repo,base,branch,worktree,agent,pane_id,status,external,created_at,updated_at) "
            "VALUES (1,'demo','main','task/smoke','/nowhere',?,?,'running',?,'2026-01-01 00:00','x')",
            agent,
            f"no-pane-{agent}",
            external,
        )

    def event(self, agent):
        """Give the watcher something to report, and return its queued event."""
        self.track(agent)
        return self.wait(f"the event about {agent}", lambda: next((e for e in self.wakes() if agent in e["text"]), None), 120)

    def delivered(self, event, timeout=90):
        """Wait for the receipt of `event`; returns it."""
        return self.wait(
            f"E{event['id']} to be delivered",
            lambda: next((e.get("wake") for e in self.wakes() if e["id"] == event["id"]), None),
            timeout,
        )

    # ------------------------------------------------------------ the run

    def test_the_watcher_of_a_real_coordinator(self):
        print(f"\nherdr session {self.session}, profile {self.profile}")
        self.open_pane()
        session = self.start_claude("smoke-1")

        watcher, keeper = self.one_of_each()
        self.say("after start: watcher, keeper", (watcher, keeper))
        env = subprocess.run(["/bin/ps", "-E", "-ww", "-p", str(watcher), "-o", "command="], capture_output=True, text=True).stdout
        self.assertIn(f"HERDR_SOCKET_PATH={self.socket}", env)

        self.prompt("Count from 1 to 400, one number per line, with nothing else.")
        self.wait("herdr to say the coordinator is working", lambda: self.status() == "working", timeout=30)
        self.wait("the keeper to hold the computer", lambda: self.hold_of(keeper), timeout=30)
        self.say("in a turn", "herdr says working; caffeinate runs for the keeper")
        self.rest()

        os.kill(watcher, signal.SIGKILL)
        back = self.wait("another watcher", lambda: [p for p in self.processes("watch --daemon") if p != watcher], timeout=120)
        self.say("watcher killed -9, back as", back)
        watcher, keeper = self.one_of_each()
        os.kill(keeper, signal.SIGKILL)
        os.kill(watcher, signal.SIGKILL)
        self.wait("both to be gone", lambda: not self.processes(" watch "), timeout=30)
        self.prompt("Reply OK.")
        watcher, keeper = self.one_of_each()
        self.say("keeper and watcher killed -9, back after the next turn", (watcher, keeper))
        self.rest()

        self.sql("INSERT INTO tasks(id,title,worktype,status,created_at,updated_at) VALUES (1,'Smoke','task','active','x','x')")
        self.track("anchor", external=1)  # keeps work tracked, so a turn-end hook waits between the checks
        self.prompt("Reply OK.")
        self.wait("the turn-end hook to wait", lambda: self.processes("hook arm"), timeout=60)
        self.rest()

        self.prompt("/compact")
        self.wait("the compaction", lambda: "compact_boundary" in self.transcript(session), timeout=180)
        self.rest()
        self.one_of_each()
        event = self.event("gone-1")
        receipt = self.delivered(event)
        self.say("after /compact", f"one watcher; [E{event['id']}] delivered {receipt}")
        self.assertEqual(receipt["via"], "hook")
        self.wait("the woken turn", lambda: "gone-1" in self.transcript(session))
        self.rest()

        for pid in self.processes("hook arm"):  # a turn that died leaves no hook waiting
            os.kill(pid, signal.SIGKILL)
        self.herdr("pane", "send-text", self.pane, "unsent words")
        self.wait("the text in the input box", lambda: "unsent words" in self.screen(), timeout=15)
        event = self.event("gone-2")
        time.sleep(50)  # past the 30 s the pane has to be idle, and several looks
        now = next(e for e in self.wakes() if e["id"] == event["id"])
        self.assertNotIn("wake", now, f"delivered over unsent text: {now}")
        self.assertIn("unsent words", self.screen())
        self.assertNotIn("unsent words", self.transcript(session))
        self.say("no hook waiting, text in the box for 50 s", "nothing typed, the text still there")
        self.herdr("pane", "send-keys", self.pane, "ctrl+u")
        receipt = self.delivered(event)
        self.assertEqual(receipt["via"], "pane")
        self.wait("the typed wake's turn", lambda: HEADING in self.transcript(session) and "gone-2" in self.transcript(session))
        self.say("box emptied", f"[E{event['id']}] typed into the pane {receipt}")
        self.rest()

        self.prompt("/exit")
        self.wait("claude to exit", lambda: self.status() is None, timeout=60)
        shutil.rmtree(self.profile / ".cache" / "memory", ignore_errors=True)  # or the next start folds it: more model turns
        earlier = session
        session = self.start_claude("smoke-2")
        self.assertNotEqual(session, earlier)
        self.wait("the new session's keeper", lambda: self.read("keeper.lock").get("holder") == session, timeout=60)
        new_watcher, new_keeper = self.one_of_each()
        self.assertNotIn(new_keeper, (keeper,))
        self.say("after /exit and a new session", f"one watcher {new_watcher}, keeper {new_keeper}, of session {session}")

        r = self.herdr("notification", "show", "Herdwright smoke test", "--body", "A test: nothing to do.", "--sound", "request")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.say("notification show", r.stdout.strip())

    def hold_of(self, keeper):
        ps = subprocess.run(["/bin/ps", "-axo", "command="], capture_output=True, text=True).stdout
        return f"caffeinate -i -w {keeper}" in ps.splitlines()


if __name__ == "__main__":
    sys.exit(unittest.main(verbosity=2))
