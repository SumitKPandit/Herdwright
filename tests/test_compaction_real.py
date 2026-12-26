"""T534: the real `claude` and `opencode serve` compact a worker in place with the kit spawn writes for it, against a
fake model server on localhost, in scratch homes: no account, no tokens. The fake says how large each call's context
was; the agents decide the rest.

Off unless switched on by hand, so neither the suite nor CI runs it. Run it after `claude` or `opencode` is updated,
from tests/, one class to a process:

    HERDWRIGHT_REAL_AGENTS=1 python3 -B -m unittest test_compaction_real.RealClaudeCode
    HERDWRIGHT_REAL_AGENTS=1 python3 -B -m unittest test_compaction_real.RealOpenCode
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

import _load  # noqa: F401  (drops a worker session's HW_* variables; puts bin/lib on sys.path)

from test_hw_tokens import ProfileCase
import hwclaude
import hwopencode

sys.path.insert(0, str(Path(__file__).parent / "fakes"))
import store  # noqa: E402

SIZE = 200_000
SUMMARY = "SUMMARY-MARKER"
# OpenCode refuses a summary without the headings its compaction prompt asks for
HEADINGS = ("Objective", "Requirements", "Decisions", "Work State", "Completed", "Active", "Blocked", "Next Move", "Relevant Files", "Important Context")
CANARY = "with exactly this command: "  # spawn's start check of an OpenCode worker
DROPPED = ("HW_", "HERDR_", "CLAUDE", "ANTHROPIC_", "OPENCODE", "OPENAI_", "GITHUB_", "XDG_")  # nothing of this session's


def switched_on(cli):
    return os.environ.get("HERDWRIGHT_REAL_AGENTS") == "1" and shutil.which(cli)


def sse(events):
    return "".join((f"event: {e['type']}\n" if "type" in e else "") + f"data: {json.dumps(e)}\n\n" for e in events)


class FakeModel:
    """Each main call makes the next of `steps` (a shell call, and the context it reports), then says ALL-DONE.
    `requests` holds (kind, the request) of every one. With `refuse_summary` the summary call fails."""

    def __init__(self, case, steps, refuse_summary=False):
        self.steps, self.refuse_summary, self.requests = list(steps), refuse_summary, []
        model = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def send(self, body="{}", kind="application/json", code=200):
                self.send_response(code)
                self.send_header("content-type", kind)
                self.send_header("content-length", str(len(body.encode())))
                self.end_headers()
                self.wfile.write(body.encode())

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers.get("content-length", 0))) or b"{}")
                if "/chat/completions" in self.path:
                    return model.openai(self, body)
                return model.anthropic(self, body) if "/v1/messages" in self.path else self.send()

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        case.addCleanup(server.server_close)
        case.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{server.server_address[1]}"

    def answer(self, kind, request):
        """(the text, the shell call or None, the context reported) for a call of `kind`."""
        self.requests.append((kind, request))
        if kind == "main" and self.steps:
            return "", *self.steps.pop(0)
        return {"main": "ALL-DONE", "summary": SUMMARY}.get(kind, "ok"), None, 3000

    def anthropic(self, handler, body):
        last = json.dumps(body["messages"][-1])
        kind = (
            "summary"
            if "detailed summary" in last.lower() and "<summary>" in last
            else "main"
            if "Bash" in [t.get("name") for t in body.get("tools") or []]
            else "other"
        )
        text, call, context = self.answer(kind, body)
        text = f"<summary>{text}</summary>" if kind == "summary" else text
        usage = {"input_tokens": context, "output_tokens": 10}
        block = {"type": "tool_use", "id": f"toolu_{len(self.requests):024d}", "name": "Bash", "input": call} if call else {"type": "text", "text": text}
        message = {"id": f"msg_{len(self.requests)}", "type": "message", "role": "assistant", "model": body.get("model"), "usage": usage}
        stop = "tool_use" if call else "end_turn"
        delta = {"type": "input_json_delta", "partial_json": json.dumps(call)} if call else {"type": "text_delta", "text": text}
        events = [
            {"type": "message_start", "message": message | {"content": []}},
            {"type": "content_block_start", "index": 0, "content_block": block | ({"input": {}} if call else {"text": ""})},
            {"type": "content_block_delta", "index": 0, "delta": delta},
            {"type": "content_block_stop", "index": 0},
            {"type": "message_delta", "delta": {"stop_reason": stop}, "usage": usage},
            {"type": "message_stop"},
        ]
        handler.send(sse(events), "text/event-stream")

    def openai(self, handler, body):
        messages, tools = body.get("messages", []), [t["function"]["name"] for t in body.get("tools") or []]
        asked = json.dumps(next((m for m in reversed(messages) if m.get("role") == "user"), {}))
        if CANARY in asked and "shell" in tools:
            call = None if messages[-1].get("role") == "tool" else {"command": asked.split(CANARY, 1)[1].split("\\n", 1)[0]}
            text, context = "CHECKED", 3000
        else:
            summary = "summar" in json.dumps(messages[-1:]).lower() and messages[-1].get("role") == "user"
            text, call, context = self.answer("summary" if summary else "main" if "shell" in tools else "other", body)
            if summary and self.refuse_summary:
                return handler.send('{"error": {"message": "SUMMARY-REFUSED", "type": "invalid_request_error"}}', code=400)
            text = "\n".join(f"## {h}\n- {SUMMARY}" for h in HEADINGS) if summary else text
        delta = {"role": "assistant", "content": text}
        if call:
            tool = {
                "index": 0,
                "id": f"call_{time.monotonic_ns()}",
                "type": "function",
                "function": {"name": "subagent" if "agent" in call else "shell", "arguments": json.dumps(call)},
            }
            delta = {"role": "assistant", "tool_calls": [tool]}
        done = {"index": 0, "delta": {}, "finish_reason": "tool_calls" if call else "stop"}
        chunk = {"id": "c1", "object": "chat.completion.chunk", "created": 0, "model": "fake-tools"}
        usage = {"prompt_tokens": context, "completion_tokens": 10, "total_tokens": context + 10}
        chunks = [chunk | {"choices": [{"index": 0, "delta": delta}]}, chunk | {"choices": [done]}, chunk | {"choices": [], "usage": usage}]
        handler.send(sse(chunks) + "data: [DONE]\n\n", "text/event-stream")

    def after_compaction(self):
        """The main calls made after the summary call."""
        kinds = [kind for kind, _ in self.requests]
        return [request for kind, request in self.requests[kinds.index("summary") :] if kind == "main"] if "summary" in kinds else []


class WorkerCase(ProfileCase):
    """A review worker's kit in a scratch profile, with a git worktree its guard keeps it from writing."""

    def setUp(self):
        super().setUp()
        (self.root / "config" / "settings.json").write_text("{}")
        self.work, self.brief = self.root / "work", self.root / "brief.md"
        subprocess.run(["git", "init", "-q", str(self.work)], check=True)
        self.brief.write_text("# Brief\n")
        self.plan = self.root / "plan.md"
        long = "".join(f"- [ ] {n}. {'later ' * 40}\n" for n in range(3, 90))  # past what an agent takes whole from a hook
        self.plan.write_text("- [x] 1. done\n- [ ] 2. STEP-LINE\n" + long)
        scratch = tempfile.TemporaryDirectory(prefix="hw-compaction-")  # outside the profile, which the guard keeps too
        self.addCleanup(scratch.cleanup)
        self.done = Path(scratch.name).resolve() / "background.txt"

    def steps(self, big, background):
        """A background run, a call that reports `big` tokens, a write the guard refuses, the background's output."""
        return [
            ({"command": f"sleep 8; echo BGDONE > {self.done}", background: True}, 4000),
            ({"command": "echo STEP-ONE"}, big),
            ({"command": "echo forbidden > forbidden.txt"}, 4000),
            ({"command": f"sleep 12; cat {self.done}"}, 4000),
        ]

    def environment(self, env):
        return {k: v for k, v in os.environ.items() if not k.startswith(DROPPED)} | dict(e.split("=", 1) for e in env)

    def assert_went_on(self, model):
        after = model.after_compaction()
        self.assertTrue(after, [kind for kind, _ in model.requests])
        for part in (
            SUMMARY,
            "- [ ] 2. STEP-LINE",
            "Carry on where you were",
            str(self.brief),
            "the plan file holds the rest",
            "# You are a Herdwright worker",
        ):
            self.assertIn(part, json.dumps(after[0]))
        results = json.dumps(after)
        self.assertIn("hw-deny: writing forbidden.txt", results)  # still refused, with the guard's reason
        self.assertFalse((self.work / "forbidden.txt").exists())
        self.assertIn("BGDONE", results.split(f"cat {self.done}", 1)[1])


@unittest.skipUnless(switched_on("claude"), "switched on by hand (see above), with `claude` installed")
class RealClaudeCode(WorkerCase):
    def run_claude(self, big):
        model = FakeModel(self, self.steps(big, "run_in_background"))
        kit, env = self.z.hat_kit("review", 7, "review-t20", self.work, brief=self.brief, plan=self.plan)
        launch = hwclaude.launch("review-t20", "claude-sonnet-5-6", None, kit)
        assert launch[:2] == ["--permission-mode", "auto"]
        run_env = self.environment(env) | {
            "ANTHROPIC_BASE_URL": model.url,
            "ANTHROPIC_API_KEY": "sk-ant-fake",
            "CLAUDE_CONFIG_DIR": str(self.root / "claude-config"),
            "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
        }
        command = ["claude", "-p", "Do the plan.", *launch[2:], "--allowedTools", "Bash", "--output-format", "stream-json", "--verbose"]
        run = subprocess.run(command, cwd=self.work, env=run_env, capture_output=True, text=True, timeout=240)
        results = [e for line in run.stdout.splitlines() if line.startswith("{") and (e := json.loads(line))["type"] == "result"]
        self.assertEqual([e.get("result") for e in results], ["ALL-DONE"], run.stdout[-3000:] + run.stderr[-1000:])  # one turn, no second prompt
        return model

    def test_a_worker_past_the_size_is_compacted_in_its_turn_and_goes_on(self):
        self.assert_went_on(self.run_claude(SIZE + 1000))

    def test_below_the_size_nothing_is_compacted(self):
        model = self.run_claude(SIZE - 5000)
        self.assertNotIn("summary", [kind for kind, _ in model.requests])


@unittest.skipUnless(switched_on("opencode"), "switched on by hand (see above), with `opencode` installed")
class RealOpenCode(WorkerCase):
    def run_opencode(self, refuse_summary=False, steps=None):
        """spawn's own start of the worker (server, session, canary, buffer), the pane stood in by a process here, then
        its brief. Returns (the model, the session's messages)."""
        model = FakeModel(self, steps or self.steps(SIZE + 5000, "background"), refuse_summary)
        home = self.root / "opencode-home"
        home.mkdir()
        limit = {"context": 400_000, "input": 400_000, "output": 8000}
        provider = {
            "package": "@opencode/ai/providers/openai-compatible",
            "settings": {"baseURL": f"{model.url}/v1"},
            "models": {"fake-tools": {"capabilities": {"tools": True}, "limit": limit}},
        }
        (self.work / "opencode.json").write_text(json.dumps({"providers": {"fake": provider}}))  # the repository's own config
        kit, env = self.z.hat_kit("review", 7, "review-t20", self.work, "opencode", brief=self.brief, plan=self.plan)
        run_env = self.environment(env) | {"HOME": str(home)} | {f"XDG_{n}_HOME": str(home / n.lower()) for n in ("CONFIG", "DATA", "STATE", "CACHE")}

        def run_in_pane(pane, command):
            server = subprocess.Popen(f"exec {command.removesuffix(' &')}", shell=True, cwd=self.work, env=run_env)
            self.addCleanup(server.wait, 15)
            self.addCleanup(server.terminate)
            return subprocess.CompletedProcess(command, 0, "", "")

        tui = subprocess.CompletedProcess([], 0, "", "")
        with patch.object(self.z.hwrunner, "run_in_pane", run_in_pane), patch.object(self.z.hwrunner, "start_agent", return_value=tui):
            session, problem = hwopencode.start("review-t20", "p1", self.work, kit, "fake/fake-tools", None, die=self.z.die)
        self.assertEqual(problem, "")
        time.sleep(2)  # as a real start, where the TUI's takes longer before the brief is admitted
        server = kit["opencode_server"]
        hwopencode._api(server, "POST", f"/session/{session}/prompt", {"text": "Do the plan."})
        hwopencode._api(server, "POST", f"/experimental/session/{session}/wait", timeout=150)
        return model, hwopencode._api(server, "GET", f"/session/{session}/message")

    def test_a_worker_past_the_size_is_compacted_in_its_turn_and_goes_on(self):
        model, messages = self.run_opencode()
        self.assert_went_on(model)
        self.assertEqual([m.get("type") for m in messages].count("compaction"), 1)

    def test_a_sub_agents_compaction_is_not_told_to_reread(self):
        model, _ = self.run_opencode(
            steps=[
                ({"agent": "general", "description": "Read much", "prompt": "Read much."}, 4000),
                ({"command": "echo CHILD"}, SIZE + 5000),  # the sub-agent's own context
                ({"command": "sleep 5"}, 4000),  # still the sub-agent: a line sent to it would be in the call after
            ]
        )
        self.assertTrue(model.after_compaction())
        self.assertNotIn("Carry on where you were", json.dumps([request for _, request in model.requests]))

    def test_a_failed_compaction_is_reported_once(self):
        fake, path = self.root / "herdr", self.root / "path"
        path.mkdir()
        (path / "herdr").symlink_to(Path(__file__).parent / "fakes" / "bin" / "herdr")  # never the real herdr's panes
        with store.locked(fake) as state:
            _, pane = store.new_pane(state, self.work, shell_pid=os.getpid())  # OpenCode's server is a child of this process
        now = self.z.now()
        self.conn.execute("INSERT OR IGNORE INTO tasks(id,title,status,created_at,updated_at) VALUES (1,'t','active',?,?)", (now, now))
        self.conn.execute(
            "INSERT INTO sessions(id,task_id,repo,base,branch,worktree,agent,pane_id,hat,status,created_at,updated_at) "
            "VALUES (7,1,'scratch','main','b',?,'review-t20',?,'review','running',?,?)",
            (str(self.work), pane, now, now),
        )
        self.conn.commit()
        base, reach = self.environment, {"HW_PROFILE_DIR": str(self.root), "FAKE_HERDR_DIR": str(fake)}
        self.environment = lambda env: (e := base(env)) | reach | {"PATH": f"{path}:{e['PATH']}"}
        self.run_opencode(refuse_summary=True)
        reports = lambda: self.conn.execute("SELECT session_id, kind, text FROM reports").fetchall()
        deadline = time.monotonic() + 15
        while not reports() and time.monotonic() < deadline:
            time.sleep(0.2)
        ((sid, kind, text),) = reports()
        self.assertEqual((sid, kind), (7, "blocked"))
        self.assertIn("SUMMARY-REFUSED", text)


if __name__ == "__main__":
    unittest.main()
