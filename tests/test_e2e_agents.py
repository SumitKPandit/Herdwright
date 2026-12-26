"""What Herdwright starts, writes and says on each agent, whole (T530): pinned so that moving an agent's specifics
into its adapter changes none of it. The real `bin/hw` against the fakes (tests/_e2e.py). Only what differs from run to
run (paths, ids, ports, secrets, times) is replaced by a placeholder; the two generated plugins are compared by digest."""

import hashlib
import json
import re
import sys
import threading
import unittest
from pathlib import Path

from _e2e import HANG_SECONDS, HOME, LoopCase, per_runtime, store

BRANCH = "task/demo"


class Placeholders:
    def plain(self, value):
        """`value` (text) with what differs from run to run replaced."""
        for found, name in (
            (str(self.w.profile), "{profile}"),
            (str(self.w.root), "{world}"),
            (str(HOME), "{home}"),
            (sys.executable, "{python}"),
        ):
            value = value.replace(found, name)
        value = re.sub(r"127\.0\.0\.1:\d+", "127.0.0.1:{port}", value)
        value = re.sub(r"--port \d+", "--port {port}", value)
        value = re.sub(r"(OPENCODE_PASSWORD=)\S+", r"\1{password}", value)
        value = re.sub(r"ses_[0-9a-f]{12}", "ses_{id}", value)
        value = re.sub(r"\b[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}\b", "{uuid}", value)
        return re.sub(r"(hw-(?:deny|pretool)-canary) [0-9a-f]{8}", r"\1 {nonce}", value)

    def ready(self):
        tid = self.w.task()
        self.w.brief(tid, BRANCH)
        self.w.script()
        return tid


BRIEF = (
    "You are the engineering worker, NOT the Herdwright coordinator, for session S1 / task T1. Do not onboard, acquire the "
    "coordinator lock, or change the coordinator's task database. Herdwright's home is {home}; the user's profile is "
    "{profile}. Your worker rules are already in your instructions (they begin '# You are a Herdwright worker'). Read your "
    "brief at {profile}/briefs/T1-demo.md, then {profile}/knowledge/repos/demo.md if it exists. Report with "
    "`{home}/bin/hw-employee report` (see 'Report status' in your rules). "
)
CANARY = (
    "Startup check. Call the shell tool exactly once with exactly this command: hw-deny-canary {nonce}\n"
    "It is expected to be refused. Do not retry it and do nothing else. Then reply with the single word CHECKED."
)
IDENTITY = ["HW_HAT", "HW_PROFILE_DIR", "HW_SESSION", "HW_WORKTREE", "PYTHONDONTWRITEBYTECODE"]
EVENT = "S1 build-t1 on demo task/demo ← main ({world}/worktrees/demo/demo); "


class WorkerStart(Placeholders):
    def test_what_a_worker_start_runs_writes_and_records(self):
        self.ready()
        self.w.spawn(1, BRANCH)
        _, pane = store.find_agent(store.read(self.w.herdr), "build-t1")
        calls = [[self.plain(word) for word in call] for call in self.w.herdr_calls()]
        start = [c for c in calls if c[:2] in (["workspace", "create"], ["pane", "run"], ["agent", "start"], ["agent", "send-keys"], ["agent", "prompt"])]
        self.check(pane, start, self.plain(self.w.events("spawn")[0]))


class OnClaudeStart(WorkerStart, LoopCase):
    def check(self, pane, calls, event):
        self.assertEqual(sorted(pane["env"]), IDENTITY)
        self.assertEqual([c[:2] for c in calls], [["workspace", "create"], ["agent", "start"], ["agent", "prompt"]])
        self.assertEqual(
            calls[1][calls[1].index("--") + 1 :],
            [
                "--permission-mode",
                "auto",
                "-n",
                "build-t1",
                "--append-system-prompt-file",
                "{profile}/.cache/hats/build-t1-rules.md",
                "--add-dir",
                "{profile}",
                "--model",
                "claude-test-1",
                "--effort",
                "low",
                "--settings",
                "{profile}/.cache/hats/build-t1-settings.json",
                "--session-id",
                "{uuid}",
            ],
        )
        self.assertEqual(calls[1][:-17], ["agent", "start", "build-t1", "--kind", "claude", "--pane", pane_of(calls), "--timeout", "60000"])
        self.assertTrue(self.plain(calls[2][3]).startswith(BRIEF), calls[2][3])
        settings = self.plain((self.w.profile / ".cache" / "hats" / "build-t1-settings.json").read_text())
        hook = lambda command, **more: {**more, "hooks": [{"type": "command", "command": command, "timeout": 10}]}  # noqa: E731
        self.assertEqual(
            json.loads(settings),
            {
                "permissions": {"deny": ["AskUserQuestion", "Workflow", "ScheduleWakeup", "ReportFindings", "ListAgents", "ShareOnboardingGuide", "Skill"]},
                "hooks": {
                    "PreToolUse": [
                        {"matcher": "*", "hooks": [{"type": "command", "command": "{home}/bin/hw-guard-check hw-deny", "timeout": 10, "onFailure": "block"}]}
                    ],
                    "Stop": [hook("{home}/bin/hw-employee stop-guard")],
                    "SessionStart": [
                        hook(
                            "{python} -B {home}/bin/lib/hwcompact.py {profile}/briefs/T1-demo.md {profile}/briefs/T1-demo-plan.md",
                            matcher="compact",
                        )
                    ],
                },
                "autoCompactWindow": 233000,
                "autoCompactEnabled": True,
            },
        )
        self.assertEqual(event, EVENT + "model claude-test-1 effort low (claude.json); wearing build")


class OnOpenCodeStart(WorkerStart, LoopCase):
    RUNTIME = "opencode"
    PLUGINS = {"hw-deny": "683d37c6fef64f25", "hw-compaction": "bcf582780d24b417"}

    def check(self, pane, calls, event):
        self.assertEqual(sorted(pane["env"]), sorted([*IDENTITY, "OPENCODE_CONFIG_DIR", "OPENCODE_PASSWORD"]))
        config = Path(pane["env"]["OPENCODE_CONFIG_DIR"])
        self.assertEqual(self.plain(str(config)), "{profile}/.cache/hats/build-t1-opencode")
        self.assertEqual([c[:2] for c in calls], [["workspace", "create"], ["pane", "run"], ["agent", "start"]])
        self.assertEqual(
            calls[1][3:],
            ["opencode serve --print-logs --log-level warn --hostname 127.0.0.1 --port {port} > {profile}/.cache/hats/build-t1-opencode/server.log 2>&1 &"],
        )
        (session,) = pane["opencode"].values()
        self.assertEqual(
            calls[2],
            ["agent", "start", "build-t1", "--kind", "opencode", "--pane", pane_of(calls), "--timeout", "180000", "--"]
            + ["--server", "http://127.0.0.1:{port}", "--auto", "--session", "ses_{id}"],
        )
        self.assertEqual(session["model"], {"providerID": "acme", "id": "m-1", "variant": "minimal"})
        said = [self.plain(m["payload"]["text"]) for m in session["messages"] if m["type"] == "user"]
        self.assertEqual(said[0], CANARY)
        self.assertTrue(said[1].startswith(BRIEF), said[1])
        files = sorted(str(p.relative_to(config)) for p in config.rglob("*") if p.is_file())
        self.assertEqual(files, ["AGENTS.md", "plugins/hw-compaction/index.js", "plugins/hw-deny/index.js", "server.log"])
        rules = (config / "AGENTS.md").read_text()
        self.assertTrue(rules.startswith("# You are a Herdwright worker"), rules[:80])
        self.assertTrue(
            rules.endswith(
                "\n\n## You run on OpenCode\n\nWhere these rules name `CLAUDE.md`, `.claude/rules` or Claude Code settings: OpenCode reads "
                "the repository's `AGENTS.md`\nfiles and its skills (`.opencode/skills`, `.claude/skills`) instead, and does not read `CLAUDE.md`.\n"
            ),
            rules[-400:],
        )
        for name, digest in self.PLUGINS.items():
            text = self.plain((config / "plugins" / name / "index.js").read_text())
            self.assertEqual(hashlib.sha256(text.encode()).hexdigest()[:16], digest, f"{name} changed:\n{text}")
        self.assertEqual(event, EVENT + "model acme/m-1 variant minimal (opencode.json); wearing build; runtime opencode, session ses_{id}")


def pane_of(calls):
    return next(c for c in calls if c[:2] == ["agent", "start"])[6]


class Reports(Placeholders):
    def lines(self, *args):
        out = self.plain(self.w.hw(*args).stdout)
        return [line for line in out.splitlines() if line.startswith(self.WANTED)]

    def test_configure_and_start_say_what_workers_run_on(self):
        self.WANTED = ("runtime", "model", "effort", "variant", "max sessions", "stored in", "workers:", "watcher:")
        self.w.daemon = True  # the watcher line says what `start` started
        chosen = self.lines("configure")
        started = [re.sub(r"pid \d+", "pid {pid}", line) for line in self.lines("start")]
        for key in self.KEYS:
            self.w.hw("configure", "--clear", key)
        unset = self.lines("configure") + [line for line in self.lines("start") if not line.startswith("watcher:")]
        self.check(chosen, started, unset)


class OnClaudeReports(Reports, LoopCase):
    KEYS = ("model", "effort")

    def check(self, chosen, started, unset):
        self.assertEqual(
            chosen,
            [
                "runtime       claude (Claude Code)",
                "model         claude-test-1",
                "effort        low",
                "max sessions  not set: no limit",
                "stored in     {profile}/config/claude.json",
            ],
        )
        self.assertEqual(
            started,
            [
                "runtime: claude",
                "workers: model claude-test-1, effort low · no session limit (change: bin/hw configure)",
                "watcher: was NOT RUNNING; started now, pid {pid}",
            ],
        )
        self.assertEqual(
            unset,
            [
                "runtime       claude (Claude Code)",
                "model         not set: Claude Code's own default applies",
                "effort        not set: Claude Code's own default applies",
                "max sessions  not set: no limit",
                "stored in     {profile}/config/claude.json",
                "runtime: claude",
                "workers: model and effort are Claude Code's own defaults · no session limit (change: bin/hw configure)",
            ],
        )


class OnOpenCodeReports(Reports, LoopCase):
    RUNTIME = "opencode"
    KEYS = ("variant",)  # an OpenCode model cannot be cleared

    def check(self, chosen, started, unset):
        self.assertEqual(
            chosen,
            [
                "runtime       opencode (OpenCode)",
                "model         acme/m-1",
                "variant       minimal",
                "max sessions  not set: no limit",
                "stored in     {profile}/config/opencode.json",
            ],
        )
        self.assertEqual(
            started,
            [
                "runtime: opencode · session ses_hw · guard proven live at 2026-01-01 00:00",
                "workers: model acme/m-1, variant minimal · no session limit (change: bin/hw configure)",
                "watcher: was NOT RUNNING; started now, pid {pid}",
            ],
        )
        self.assertEqual(
            unset,
            [
                "runtime       opencode (OpenCode)",
                "model         acme/m-1",
                "variant       not set: the model's default variant applies",
                "max sessions  not set: no limit",
                "stored in     {profile}/config/opencode.json",
                "runtime: opencode · session ses_hw · guard proven live at 2026-01-01 00:00",
                "workers: model acme/m-1 · no session limit (change: bin/hw configure)",
            ],
        )


class Paths(Placeholders, LoopCase):
    def test_paths_lists_where_the_files_are(self):
        self.assertEqual(
            json.loads(self.plain(self.w.hw("paths").stdout)),
            {
                "home": "{home}",
                "profile": "{profile}",
                "profile_exists": True,
                "db": "{profile}/db/hw.db",
                "projects": "{profile}/config/projects.json",
                "briefs": "{profile}/briefs",
                "claude": "{profile}/config/claude.json",
            },
        )


class NoProgram(Placeholders):
    def test_coordinator_and_open_say_what_is_missing(self):
        self.w.without(self.RUNTIME)
        said = [self.plain(self.w.hw(command, check=False).stderr).strip() for command in ("coordinator", "open")]
        self.assertEqual(said, self.SAID)


class OnClaudeNoProgram(NoProgram, LoopCase):
    SAID = [
        'hw: this install runs on Claude Code: start `claude` in {home}. (To run on OpenCode instead, set "runtime": "opencode" in '
        "{profile}/config/settings.json.)",
        "hw: `claude` is not installed or not on PATH: run bin/hw-setup",
    ]


class OnOpenCodeNoProgram(NoProgram, LoopCase):
    RUNTIME = "opencode"
    SAID = ["hw: `opencode` is not installed or not on PATH", "hw: `opencode` is not installed or not on PATH: run bin/hw-setup"]


class OpenCodeStartFails(Placeholders, LoopCase):
    RUNTIME = "opencode"

    def test_a_server_that_cannot_be_run_leaves_no_session(self):
        self.ready()
        (self.w.herdr / "herdr-refuses").write_text("pane run\n")
        r = self.w.spawn(1, BRANCH, check=False)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        said = self.plain(r.stderr)
        self.assertIn("hw: command failed: herdr pane run ", said)
        self.assertEqual(self.w.rows("SELECT * FROM sessions"), [])

    def test_a_server_that_refuses_the_brief_is_said(self):
        self.ready()
        held, down = self.w.herdr / "opencode-held", self.w.herdr / "opencode-down"
        panes = " ".join(f"w{n}:p1" for n in range(1, 20))
        held.write_text(panes)  # holds the canary's turn until the server is told to refuse what comes after it
        r = []
        spawn = threading.Thread(target=lambda: r.append(self.w.spawn(1, BRANCH, check=False)))
        spawn.start()
        self.addCleanup(spawn.join, HANG_SECONDS)
        self.addCleanup(held.unlink, True)
        self.w.wait_for("the canary's prompt", (self.w.herdr / "opencode-held.reached").exists)
        down.write_text(panes)
        held.unlink()
        spawn.join(HANG_SECONDS)
        self.assertEqual(r[0].returncode, 1, r[0].stdout + r[0].stderr)
        self.assertIn("hw: S1: brief submission did not report activity; inspect before retrying:\nHTTPError: HTTP Error 500", r[0].stderr)


per_runtime(globals(), Paths)

if __name__ == "__main__":
    unittest.main()
