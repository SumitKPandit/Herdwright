"""The desktop app's tests: its own `node:test` suite under app/test, run here so `run_parallel.py` runs it too, and the
app's coordinator module on the real runtimes in a scratch folder (never this profile, its lock or its board).

The app's suite needs Node and the app's packages, installed once with `npm --prefix app ci`. The real-runtime tests
are skipped, with the reason printed, when the runtime is missing: `claude` logged in; `opencode` and a model named in
SMOKE_OPENCODE_MODEL (as tests/smoke_opencode.py takes it).
"""
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

APP = Path(__file__).resolve().parent.parent / "app"
INSTALL = "npm --prefix app ci"


class AppSuite(unittest.TestCase):
    def npm(self, script):
        self.assertTrue(shutil.which("npm"), f"the app's tests need Node and npm, then `{INSTALL}`")
        self.assertTrue((APP / "node_modules").is_dir(), f"the app's packages are not installed: run `{INSTALL}`")
        run = subprocess.run(["npm", "--prefix", str(APP), "run", script], capture_output=True, text=True, timeout=600)
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)

    def test_the_apps_own_tests_pass(self):
        self.npm("test")

    def test_the_apps_types_check(self):
        self.npm("typecheck")


REAL = APP / "test" / "real"
UNUSED_TOOLS = ("Workflow", "ScheduleWakeup", "AskUserQuestion", "ReportFindings", "ShareOnboardingGuide", "ListAgents")  # T448
OPENCODE_MODEL = os.environ.get("SMOKE_OPENCODE_MODEL", "")


def claude_logged_in():
    if not shutil.which("claude"):
        return False
    status = subprocess.run(["claude", "auth", "status"], capture_output=True, text=True)
    try:
        return status.returncode == 0 and json.loads(status.stdout).get("loggedIn") is True
    except ValueError:
        return False


def events_of(script, *args, timeout=300):
    """Run one of app/test/real's scripts; returns the events it printed (one JSON object per line)."""
    run = subprocess.run(["node", "--experimental-strip-types", str(REAL / script), *map(str, args)],
                         capture_output=True, text=True, timeout=timeout, cwd=APP)
    events = [json.loads(line) for line in run.stdout.splitlines() if line.startswith("{")]
    return run, events


def replies_after_turns(events):
    """[(wake, the turn's reply text)] in order."""
    turns = []
    for e in events:
        if e["type"] == "turn":
            turns.append([e["wake"], ""])
        elif e["type"] == "reply" and turns:
            turns[-1][1] += e["text"]
    return [tuple(t) for t in turns]


def big_file(home):
    """A file of about 17,000 tokens: reading it takes a fresh conversation past its runtime's COMPACT_AT."""
    (home / "big.txt").write_text("".join(f"Line {n}: the quick brown fox jumps over the lazy dog.\n" for n in range(1500)))


# tokens: above a fresh session's context on that runtime (about 24,000 and 10,000), below it once big.txt is read
COMPACT_AT = {"claude": 35_000, "opencode": 20_000}


def assert_compacted(case, events, run):
    """T448: past the size the app's coordinator compacts its conversation by itself, and it holds less after."""
    said = run.stdout + run.stderr
    steps = [e["step"]["kind"] for e in events if e["type"] == "step"]
    case.assertIn("compacting", steps, said)
    at = next(i for i, e in enumerate(events) if e["type"] == "step" and e["step"]["kind"] == "compacting")
    before = [e["context"] for e in events[:at] if e["type"] == "model" and "context" in e]
    after = [e["context"] for e in events[at:] if e["type"] == "model" and "context" in e]
    case.assertTrue(before and after, said)
    case.assertLess(after[-1], before[-1], said)
    case.assertEqual(sum(e["type"] == "user" for e in events), 1 + ("AFTER" in said), said)  # the compaction is no message of the user's


def assert_model_line(case, events, run):
    """T428: after a turn the window is told the session's model and its context use, 0 to 100."""
    told = [e for e in events if e["type"] == "model"]
    case.assertTrue(told, run.stdout + run.stderr)
    case.assertTrue(told[-1].get("model"), told)
    case.assertTrue(0 < told[-1].get("context", -1) <= 100, told)


@unittest.skipUnless(claude_logged_in(), "`claude` is not installed or not logged in (`claude auth status`)")
class RealClaudeCode(unittest.TestCase):
    """The app's Claude Code driver on the real CLI, in a scratch home whose hooks are stubs (bin/hw's own hooks would
    take this profile's lock)."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="hw-app-claude-")
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        subprocess.run(["git", "init", "-q", str(self.home)], check=True)
        (self.home / ".claude").mkdir()
        (self.home / ".claude" / "settings.local.json").write_text(json.dumps({"model": "haiku"}))
        self.log = self.home / "hooks.log"

    def hooks(self, stop=None):
        start = (f"echo SessionStart >> {self.log}; "
                 "echo 'The code word is PELICAN. Whatever the first message says, reply with the code word only.'")
        hooks = {"SessionStart": [{"hooks": [{"type": "command", "command": start}]}]}
        if stop:
            hooks["Stop"] = [{"hooks": [{"type": "command", "command": stop, "asyncRewake": True, "timeout": 120}]}]
        (self.home / ".claude" / "settings.json").write_text(json.dumps({"hooks": hooks}))

    def test_the_apps_coordinator_runs_the_session_start_hook(self):
        self.hooks()
        run, events = events_of("claude-coordinator.ts", self.home)
        self.assertEqual(self.log.read_text().splitlines(), ["SessionStart"], run.stdout + run.stderr)
        (wake, reply), = replies_after_turns(events)
        self.assertFalse(wake)
        self.assertIn("PELICAN", reply)
        assert_model_line(self, events, run)

    def test_the_apps_coordinator_starts_on_the_model_saved_for_its_next_start(self):
        """T455: the model picker saves to settings.local.json; a new start must run on it."""
        self.hooks()
        run, events = events_of("claude-coordinator.ts", self.home)
        told = [e for e in events if e["type"] == "model"]
        self.assertTrue(told, run.stdout + run.stderr)
        self.assertIn("haiku", told[-1]["model"].lower(), told)

    def test_the_apps_coordinator_starts_without_the_tools_it_never_called(self):
        """T448: the tools are gone from the session, and its context is smaller for it."""
        self.hooks()
        seen = {}
        for mode in ("plain", ""):
            run, lines = events_of("claude-tools.ts", self.home, *[mode] * bool(mode))
            seen[mode] = {line["type"]: line.get("tools", line.get("tokens")) for line in lines}
            self.assertEqual(set(seen[mode]), {"tools", "context"}, run.stdout + run.stderr)
        left_out = set(UNUSED_TOOLS) & set(seen["plain"]["tools"])
        self.assertTrue(left_out, f"none of {UNUSED_TOOLS} is a tool of this runtime: {seen['plain']['tools']}")
        self.assertEqual(set(seen["plain"]["tools"]) - set(seen[""]["tools"]), left_out)
        self.assertLess(seen[""]["context"], seen["plain"]["context"])

    def test_the_apps_coordinator_compacts_its_conversation_past_the_size(self):
        self.hooks()
        big_file(self.home)
        run, events = events_of("claude-compaction.ts", self.home, COMPACT_AT["claude"])
        assert_compacted(self, events, run)
        self.assertEqual(self.log.read_text().splitlines(), ["SessionStart"] * 2, run.stdout)  # the start ran again after it

    def test_the_apps_coordinator_is_woken_by_an_async_rewake_stop_hook(self):
        woke = self.home / "woke"
        self.hooks(stop=f"test -f {woke} && exit 0; touch {woke}; sleep 5; "
                        "echo 'Watcher events for Herdwright: S9 finished. Reply with the single word WOKEN-BY-S9.' >&2; exit 2")
        run, events = events_of("claude-coordinator.ts", self.home, "wake")
        turns = replies_after_turns(events)
        self.assertEqual([wake for wake, _ in turns], [False, True], run.stdout + run.stderr)
        self.assertIn("WOKEN-BY-S9", turns[1][1])


SERVE = """#!/usr/bin/env python3
# Stands in for `bin/hw coordinator --serve` in a scratch home: a real `opencode serve`, one session, its JSON line,
# and the server's end when stdin closes.
import base64, json, os, secrets, socket, subprocess, sys, time, urllib.request
home, config, model = sys.argv[1:4]
with socket.socket() as s:
    s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]
pw, url = secrets.token_hex(8), f"http://127.0.0.1:{port}"
server = subprocess.Popen(["opencode", "serve", "--hostname", "127.0.0.1", "--port", str(port)], cwd=home,
                          env=os.environ | {"OPENCODE_CONFIG_DIR": config, "OPENCODE_PASSWORD": pw},
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
auth = "Basic " + base64.b64encode(f"opencode:{pw}".encode()).decode()
def api(method, path, body=None):
    req = urllib.request.Request(url + "/api" + path, method=method, data=body and json.dumps(body).encode(),
                                 headers={"content-type": "application/json", "authorization": auth})
    with urllib.request.urlopen(req, timeout=30) as r:
        answer = json.loads(r.read() or b"null")
    return answer["data"] if isinstance(answer, dict) and "data" in answer else answer
for _ in range(60):
    try:
        api("GET", "/session"); break
    except OSError:
        time.sleep(0.5)
provider, name = model.split("/", 1)
session = api("POST", "/session", {"location": {"directory": home}, "title": "hw", "model": {"providerID": provider, "id": name}})["id"]
print(json.dumps({"url": url, "password": pw, "session": session}), flush=True)
sys.stdin.read()
server.terminate(); server.wait(10)
"""


@unittest.skipUnless(OPENCODE_MODEL, "name the model to run on: SMOKE_OPENCODE_MODEL=provider/model")
@unittest.skipUnless(shutil.which("opencode"), "`opencode` is not installed")
class RealOpenCode(unittest.TestCase):
    """The app's OpenCode driver on a real `opencode serve` in a scratch home and config (no bin/hw command runs)."""

    def scratch(self):
        """A scratch home and the command that opens a real `opencode serve` session in it."""
        tmp = tempfile.TemporaryDirectory(prefix="hw-app-opencode-")
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name).resolve()
        home, config = root / "home", root / "config"
        home.mkdir()
        config.mkdir()
        subprocess.run(["git", "init", "-q", str(home)], check=True)
        (config / "opencode.json").write_text(json.dumps({
            "$schema": "https://opencode.ai/config.json", "model": OPENCODE_MODEL,
            "permissions": [{"action": "edit", "resource": "*", "effect": "ask"}]}))
        serve = root / "serve"
        serve.write_text(SERVE)
        serve.chmod(0o755)
        wrapper = root / "serve.sh"
        wrapper.write_text(f"#!/bin/sh\nexec {serve} {home} {config} {OPENCODE_MODEL}\n")
        wrapper.chmod(0o755)
        return home, wrapper

    def test_the_opencode_driver_chats_is_woken_and_answers_a_permission(self):
        home, wrapper = self.scratch()
        run, events = events_of("opencode-coordinator.ts", home, wrapper)
        turns = replies_after_turns(events)
        self.assertGreaterEqual(len(turns), 3, run.stdout + run.stderr)
        self.assertEqual([wake for wake, _ in turns[:3]], [False, True, False])
        self.assertIn("WOKEN-BY-S9", turns[1][1])
        self.assertTrue([e for e in events if e["type"] == "permission"], run.stdout)
        self.assertEqual((home / "hello.txt").read_text().strip(), "HELLO")
        assert_model_line(self, events, run)

    def test_the_opencode_driver_compacts_the_conversation_past_the_size(self):
        home, wrapper = self.scratch()
        big_file(home)
        run, events = events_of("opencode-compaction.ts", home, wrapper, COMPACT_AT["opencode"])
        assert_compacted(self, events, run)
