"""T534: a worker's context is compacted in place by its own agent. What spawn writes into each agent's kit, the
watcher's one line when a context was not brought down, and what is left of the hand-over. The real agents are in
test_compaction_real."""

import json
import os
import re
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

import _load  # noqa: F401  (drops a worker session's HW_* variables; puts bin/lib on sys.path)

import hwcompact
import hwlib
from _e2e import World
from test_hw_assign import AssignCase, FakeOpenCodeServer
from test_hw_tokens import ProfileCase
from test_terminal_only import git, upgrade_note
import hwclaude
import hwopencode

HOME = Path(__file__).resolve().parents[1]
HATS = ("plan", "build", "review", "qa", "analyst")


def context(n):
    """A call (input, output, cache-write, cache-read) whose context is n tokens."""
    return (10, 500, 20, n - 30)


def set_level(profile, value):
    (profile / "config" / "settings.json").write_text(json.dumps({} if value is None else {"worker_compact_tokens": value}))


class KitTests(AssignCase):
    def kit(self, hat):
        plan = self.profile / "briefs" / "plan.md"
        kit, _ = self.z.hat_kit(hat, 7, f"{hat}-t20", self.worktree, brief=self.brief, plan=plan)
        return json.loads(kit["claude_settings"].read_text()), plan

    def test_a_claude_worker_of_every_hat_starts_with_the_window_and_the_reread_hook(self):
        for hat in HATS:
            settings, plan = self.kit(hat)
            self.assertEqual((settings["autoCompactWindow"], settings["autoCompactEnabled"]), (233_000, True), hat)
            (start,) = settings["hooks"]["SessionStart"]
            self.assertEqual(start["matcher"], "compact")
            said = subprocess.run(start["hooks"][0]["command"], shell=True, capture_output=True, text=True, check=True).stdout
            for part in (str(self.brief), str(plan), "bin/hw-employee report", "ticks", "do not start over"):
                self.assertIn(part, said, hat)
            guard = hwclaude._guard_settings(self.z.HW_HOME, hwclaude.TOOLS_OFF)
            for key in ("PreToolUse", "Stop"):
                self.assertEqual(settings["hooks"][key], guard["hooks"][key], hat)
            self.assertEqual(settings["permissions"], guard["permissions"], hat)

    def test_spawn_names_the_brief_and_the_plan_in_the_reread_hook(self):
        self.spawn("build")
        launch = next(c for c in self.herdr_calls if c[:3] == ["herdr", "agent", "start"])
        settings = json.loads(Path(launch[launch.index("--settings") + 1]).read_text())
        command = settings["hooks"]["SessionStart"][0]["hooks"][0]["command"]
        self.assertIn(str(self.brief), command)
        self.assertIn("plan", command.split(str(self.brief), 1)[1])


class LevelTests(AssignCase):
    def test_the_size_is_the_default_the_profiles_number_the_floor_or_off(self):
        for value, window in ((None, 233_000), (150_000, 183_000), (1_000, 100_000), ("off", None)):
            set_level(self.profile, value)
            kit, _ = self.z.hat_kit("review", 7, "review-t20", self.worktree, brief=self.brief)
            settings = json.loads(kit["claude_settings"].read_text())
            self.assertEqual(settings.get("autoCompactWindow"), window, value)
            self.assertEqual("autoCompactEnabled" in settings, window is not None, value)
            self.assertIn("SessionStart", settings["hooks"], value)  # an agent that compacts of its own is still told

    def test_a_value_that_is_no_size_is_the_default_and_off_is_off_in_any_case(self):
        for value, level in (("200k", 200_000), ("150000", 200_000), (True, 200_000), (float("inf"), 200_000), ([1], 200_000), ("Off", None), ("OFF", None)):
            set_level(self.profile, value)
            self.assertEqual(hwcompact.size(), level, value)
        (self.profile / "config" / "settings.json").write_text('{"worker_compact_tokens": null}')
        self.assertEqual(hwcompact.size(), 200_000)


class RereadTests(AssignCase):
    def command(self, plan, runtime="claude"):
        """What the kit of a build runs after a compaction: the SessionStart hook's command, or the plugin's."""
        kit, _ = self.z.hat_kit("build", 7, "build-t20", self.worktree, runtime, brief=self.brief, plan=plan)
        if runtime == "claude":
            return json.loads(kit["claude_settings"].read_text())["hooks"]["SessionStart"][0]["hooks"][0]["command"]
        plugin = (kit["opencode_config"] / "plugins" / "hw-compaction" / "index.js").read_text()
        return json.loads(re.search(r"^const COMMAND = (.*);$", plugin, re.M)[1])

    def run_command(self, command):
        return subprocess.run(command, shell=True, capture_output=True, encoding="utf-8", check=True).stdout

    def said(self, plan):
        return self.run_command(self.command(plan))

    def test_the_message_asks_first_and_carries_the_open_steps_as_the_file_has_them_then(self):
        plan = self.profile / "briefs" / "it's a plan.md"
        plan.parent.mkdir(exist_ok=True)
        command = self.command(plan)
        plan.write_text(f"# Plan\n- [x] 1. done\n   Verify: nothing\n\n- [ ] 2. next {'x' * 400}\n")  # written after spawn
        ask, count, step = self.run_command(command).splitlines()
        self.assertIn(f"read your brief ({self.brief})", ask)
        self.assertIn("already ticked: 1.", count)
        self.assertTrue(step.startswith("- [ ] 2. next") and len(step) == 150, step)

    def test_a_long_plan_is_cut_at_8000_characters_on_both_agents(self):
        plan = self.profile / "briefs" / "long.md"
        plan.parent.mkdir(exist_ok=True)
        plan.write_text("".join(f"- [{'x' if n <= 30 else ' '}] {n}. {'é' * 200}\n" for n in range(1, 131)), encoding="utf-8")
        said = self.said(plan)
        ask, count, first, *_, last = said.splitlines()
        self.assertTrue(7_800 < len(said) <= 8_000, len(said))  # characters, not bytes
        self.assertTrue(ask.startswith("Your context was compacted.") and "read your brief" in ask, ask)
        self.assertIn("already ticked: 30.", count)
        self.assertTrue(first.startswith("- [ ] 31."), first)
        self.assertNotIn("- [x]", said)
        self.assertIn(f"the plan file holds the rest ({plan})", last)
        self.assertEqual(self.run_command(self.command(plan, "opencode")), said)

    def test_a_missing_plan_leaves_the_rest_of_the_message(self):
        for plan in (self.profile / "briefs" / "none.md", None):
            (line,) = self.said(plan).splitlines()
            self.assertTrue(line.startswith("Your context was compacted."), line)


class OpenCodeKitTests(AssignCase):
    def setUp(self):
        super().setUp()
        self.server = FakeOpenCodeServer(self)
        self.enterContext(patch.object(hwopencode, "_api", side_effect=lambda *a, **k: self.server(*a, **k)))
        self.kit_dir = self.profile / ".cache" / "hats" / "review-t20-opencode"
        self.config = self.kit_dir / "opencode.json"

    def start(self, *models):
        self.server.calls.clear()  # the fake reads the canary from its first prompt
        self.server.models = [{"providerID": p, "id": i, "limit": limit} for p, i, limit in models]
        self.spawn("review", runtime="opencode")

    def test_the_buffer_is_the_models_window_less_the_size(self):
        written = []
        self.mock_prompt_worker.side_effect = None
        self.server.on_brief = lambda: written.append(self.config.exists())
        self.start(("acme", "other", {"context": 900_000}), ("acme", "base", {"context": 400_000, "input": 300_000}))
        self.assertEqual(json.loads(self.config.read_text()), {"compaction": {"auto": True, "buffer": 100_000}})
        self.assertEqual(written, [True])  # before its brief
        plugin = (self.kit_dir / "plugins" / "hw-compaction" / "index.js").read_text()
        for part in ("session.compaction.ended", "session.compaction.failed", "ctx.session.synthetic", str(self.brief), "hw-employee", "blocked"):
            self.assertIn(part, plugin)

    def test_a_small_or_unknown_model_keeps_opencodes_default(self):
        for models in ([("acme", "base", {"context": 200_000})], [("acme", "base", {"context": 1_000_000, "input": 128_000})], []):
            self.after_an_earlier_worker(*models)

    def test_off_leaves_no_earlier_workers_buffer(self):
        set_level(self.profile, "off")
        self.after_an_earlier_worker(("acme", "base", {"context": 400_000}))

    def after_an_earlier_worker(self, *models):
        """The config folder is the next worker's of this step on this task, too."""
        self.config.parent.mkdir(parents=True, exist_ok=True)
        self.config.write_text('{"compaction": {"auto": true, "buffer": 200000}}')
        self.start(*models)
        self.assertFalse(self.config.exists(), models)
        self.conn.execute("UPDATE sessions SET status='closed'")
        self.conn.commit()


class WatcherTests(ProfileCase):
    def setUp(self):
        super().setUp()
        set_level(self.root, None)
        self.alerts = {}

    def running(self, n, hat="build", **columns):
        s = self.session(self.task(), f"rid-{hat}", hat=hat, status="running", pane=f"p-{hat}")
        self.transcript(s, context(100_000), context(n))
        for column, value in columns.items():
            self.conn.execute(f"UPDATE sessions SET {column}=? WHERE id=?", (value, s["id"]))
        self.conn.commit()
        return self.conn.execute("SELECT * FROM sessions WHERE id=?", (s["id"],)).fetchone()

    def look(self, sessions):
        self.z.token_index(refresh=True)
        with patch.object(self.z, "prompt_worker") as prompt:
            out = [line for s in sessions for line in self.z.health_events(self.conn, s, {"agent_status": "working"}, "working", self.alerts)]
        prompt.assert_not_called()
        self.conn.commit()
        return out

    def test_a_session_still_past_the_size_is_reported_once(self):
        sessions = [self.running(225_000, hat) for hat in HATS]
        told = self.look(sessions)
        self.assertEqual(len(told), len(HATS), told)
        for line, s in zip(told, sessions):
            for part in (f"S{s['id']} ", "225.0k", "200.0k"):
                self.assertIn(part, line)
        self.assertEqual(self.look(sessions), [])

    def test_under_the_size_off_or_external_nothing_is_said(self):
        self.assertEqual(self.look([self.running(224_000), self.running(400_000, "qa", external=1)]), [])
        set_level(self.root, "off")
        self.assertEqual(self.look([self.running(400_000, "review")]), [])

    def test_the_figures_are_refreshed_while_any_session_runs_and_the_size_is_on(self):
        s = self.running(100_000, "plan")
        self.assertTrue(self.z.tokens_wanted([s]))
        self.assertFalse(self.z.tokens_wanted([]))
        set_level(self.root, "off")
        self.assertFalse(self.z.tokens_wanted([s]))


class OldProfileTests(unittest.TestCase):
    def test_a_profile_from_the_hand_over_opens_and_keeps_its_data(self):
        world = World(self)
        world.start()
        first = world.started()
        note = world.profile / "briefs" / f"T{first['tid']}-handover-S1.md"
        note.write_text("# Where I am\n")
        (world.profile / "config" / "settings.json").write_text(json.dumps({"runtime": "claude", "handover_tokens": 250_000}))
        conn = hwlib.sqlite3.connect(world.profile / "db" / "hw.db")
        for kind, text in (("handover-asked", "S1 asked to hand over at 301.0k context (level 300.0k)"), ("handover", f"S1 handed over: note {note}")):
            conn.execute("INSERT INTO events(task_id, ts, kind, text) VALUES (?,'2026-12-20 10:00',?,?)", (first["tid"], kind, text))
        conn.commit()
        conn.close()
        world.hw("close", "S1", "keep-worktree")
        world.start()
        self.assertIn("S1 handed over", world.hw("task", "show", f"T{first['tid']}").stdout)
        world.spawn(first["tid"], "task/demo")
        world.watch_ticks()
        self.assertEqual(note.read_text(), "# Where I am\n")
        self.assertEqual([len(world.events(kind)) for kind in ("handover-asked", "handover")], [1, 1])
        self.assertIn("handover_tokens", (world.profile / "config" / "settings.json").read_text())


class RemovedTests(unittest.TestCase):
    def test_only_the_upgrade_note_names_the_hand_over(self):
        pattern = "handover|hand-over|handed_over"
        found = git("grep", "-I", "-l", "-i", "-E", pattern, "--", ".", ":!ai-workspace/changes", ":!profile")
        self.assertEqual(sorted(found), ["docs/reference.md", "tests/test_hw_compaction.py"])
        note = upgrade_note("The hand-over is gone")
        self.assertTrue(note)
        rest = (HOME / "docs" / "reference.md").read_text().replace(note, "")
        self.assertNotRegex(rest.lower(), pattern)
        r = subprocess.run(
            [sys.executable, "-B", str(HOME / "bin" / "hw-employee"), "handover"], capture_output=True, text=True, env=os.environ | {"HW_SESSION": "S1"}
        )
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
