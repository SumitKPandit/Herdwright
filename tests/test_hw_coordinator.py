"""The install's runtime setting, the coordinator on OpenCode (`bin/hw coordinator`, and `start` in its session) and
`bin/hw relay`. OpenCode's server is the fake from test_hw_assign; tests/smoke_opencode.py runs the same flow against
the installed `opencode`."""

import contextlib
import json
import re
import os
import shutil
import socket
import sqlite3
import stat
import subprocess
import threading
import unittest
from datetime import datetime
from unittest.mock import patch

from _e2e import World, store
from test_hw import throwaway_checkout
from test_hw_assign import HOME, AssignCase, FakeOpenCodeServer
from test_terminal_only import APP_VARIABLE
import hwopencode


class FakeProcess:
    """Stands in for the server `open_coordinator` starts: this test process, so it is alive until it is stopped."""

    def __init__(self, command, env):
        self.command, self.env, self.pid, self.stopped = command, env, os.getpid(), False

    def terminate(self):
        self.stopped = True

    def wait(self, timeout=None):
        return 0


class CoordinatorCase(AssignCase):
    def setUp(self):
        super().setUp()
        self.server = FakeOpenCodeServer(self)
        self.processes, self.tui = [], []

        real_popen = subprocess.Popen

        def popen(command, *args, env=None, **kwargs):
            if command[:2] != ["opencode", "serve"]:  # git and the rest run for real
                return real_popen(command, *args, env=env, **kwargs)
            self.processes.append(FakeProcess(command, env))
            return self.processes[-1]

        def call(command, env=None, **kwargs):
            self.tui.append((command, env, (self.profile / ".cache" / "coordinator.json").exists()))
            return 3

        self.enterContext(patch.object(hwopencode, "_SERVER_SECONDS", 0))  # a server that is down is given up on at once

        for target, kwargs in (
            (hwopencode, {"attribute": "_api", "side_effect": lambda *a, **k: self.server(*a, **k)}),
            (self.z.subprocess, {"attribute": "Popen", "side_effect": popen}),
            (self.z.subprocess, {"attribute": "call", "side_effect": call}),
        ):
            patcher = patch.object(target, **kwargs)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.settings({"runtime": "opencode"})
        self.record = self.profile / ".cache" / "coordinator.json"

    def settings(self, data):
        (self.profile / "config" / "settings.json").write_text(json.dumps(data))

    def installed(self, *programs):
        return patch.object(self.z.shutil, "which", side_effect=lambda name: f"/bin/{name}" if name in programs else None)

    def dies(self, call, *texts):
        self.output.seek(0)
        self.output.truncate(0)
        with self.assertRaises(SystemExit) as e:
            call()
        self.assertEqual(e.exception.code, 1)
        for text in texts:
            self.assertIn(text, self.output.getvalue())


class RuntimeTests(CoordinatorCase):
    def test_one_key_names_the_runtime_and_another_value_is_refused(self):
        self.assertEqual(self.z.install_runtime(), "opencode")
        self.settings({"runtime": "claude"})
        self.assertEqual(self.z.install_runtime(), "claude")
        self.settings({"runtime": "both"})
        self.dies(self.z.install_runtime, '"runtime": "both"', "is not one of claude, opencode")

    def test_without_the_key_the_runtime_is_the_one_installed_and_claude_when_both_are(self):
        self.settings({})
        for programs, runtime in ((("opencode",), "opencode"), (("claude",), "claude"), (("claude", "opencode"), "claude"), ((), "claude")):
            with self.installed(*programs):
                self.assertEqual(self.z.install_runtime(), runtime, programs)

    def test_a_worker_runs_on_the_installs_runtime_unless_spawn_names_one(self):
        sid = self.spawn("review")
        self.assertEqual(self.session(sid)["model"], "acme/base")
        self.assertIn(("POST", "/session"), [c[:2] for c in self.server.calls])
        self.settings({"runtime": "claude"})
        self.server.calls.clear()
        sid = self.spawn("qa")
        self.assertEqual((self.session(sid)["model"], self.server.calls), ("claude-opus-5-5", []))

    def test_choosing_the_runtime_stores_only_one_that_is_installed_and_leaves_both_to_the_user(self):
        path = self.profile / "config" / "settings.json"
        both, found = ("claude", "opencode"), "Claude Code and OpenCode are both installed"
        self.settings({"worker": {"deny_tools": ["x"]}})
        with self.installed(*both):  # no terminal here: nobody to ask
            self.dies(lambda: self.z.cmd_runtime(["--choose"]))
        self.assertIn(f"MISSING  the runtime: {found}, and an install uses one. Choose it: bin/hw-setup --runtime claude|opencode", self.output.getvalue())
        with self.installed(), patch.object(self.z, "ask_user") as ask:  # nothing to choose from: no question
            self.dies(lambda: self.z.cmd_runtime(["--choose"]), "MISSING  the runtime: Neither Claude Code nor OpenCode is installed")
        ask.assert_not_called()
        self.assertNotIn("runtime", json.loads(path.read_text()))
        with self.installed(*both), patch.object(self.z, "ask_user", return_value="opencode") as ask:
            self.z.cmd_runtime(["--choose"])
        self.assertEqual(ask.call_args.args, (f"{found}, and an install uses one. Which one (claude or opencode)?",))
        self.assertEqual(json.loads(path.read_text()), {"worker": {"deny_tools": ["x"]}, "runtime": "opencode"})
        self.settings({})
        with self.installed("opencode"):
            self.z.cmd_runtime(["--choose"])
        self.assertEqual(json.loads(path.read_text()), {"runtime": "opencode"})
        with self.installed(*both):  # set once, it is the user's
            self.z.cmd_runtime(["--choose"])
        self.assertEqual(json.loads(path.read_text()), {"runtime": "opencode"})
        with self.installed("claude"):  # until it is gone: a stored runtime that is not installed traps nobody
            self.z.cmd_runtime(["--choose"])
        self.assertIn("runtime  claude (the only one installed; was opencode, which is not installed; ", self.output.getvalue())
        self.assertEqual(json.loads(path.read_text()), {"runtime": "claude"})
        with self.installed("claude"):  # and one that is not installed is never stored, even when named
            self.dies(lambda: self.z.cmd_runtime(["--choose", "opencode"]), "MISSING  the runtime: opencode is not installed")
            self.dies(lambda: self.z.cmd_runtime(["--choose", "pi"]), "'pi' is not a runtime: claude or opencode")
        self.assertEqual(json.loads(path.read_text()), {"runtime": "claude"})

    def test_before_there_is_a_profile_only_a_choice_the_user_made_is_stored_and_the_template_settings_come_with_it(self):
        (self.profile / "profile.md").unlink()
        path = self.profile / "config" / "settings.json"
        path.unlink()
        with self.installed("opencode"):
            self.z.cmd_runtime(["--choose"])
        self.assertIn("runtime  opencode (the only one installed)", self.output.getvalue())
        self.assertFalse(path.exists())
        self.settings({"runtime": "claude"})  # chosen before, gone now: switched even with no profile yet
        with self.installed("opencode"):
            self.z.cmd_runtime(["--choose"])
        self.assertIn("runtime  opencode (the only one installed; was claude, which is not installed; ", self.output.getvalue())
        self.assertEqual(json.loads(path.read_text())["runtime"], "opencode")
        path.unlink()
        with self.installed("claude", "opencode"):
            self.z.cmd_runtime(["--choose", "opencode"])
        template = json.loads((HOME / "profile.template" / "config" / "settings.json").read_text())
        self.assertEqual(json.loads(path.read_text()), template | {"runtime": "opencode"})  # onboarding keeps the files already there


class ModelQuestionTests(CoordinatorCase):
    """On OpenCode `coordinator` asks once for the model: a session its server creates without one runs the server's
    own pick, not the user's."""

    def setUp(self):
        super().setUp()
        self.config = self.profile / "config" / "opencode.json"
        self.config.unlink()
        self.state = self.root / "state"
        (self.state / "opencode").mkdir(parents=True)
        self.enterContext(patch.dict(os.environ, {"XDG_STATE_HOME": str(self.state)}))

    def last_used(self, text):
        (self.state / "opencode" / "model.json").write_text(text)

    def answers(self, *typed):
        return patch.object(self.z, "ask_user", side_effect=list(typed))

    def test_enter_accepts_the_model_and_variant_the_tui_last_used_and_they_are_stored(self):
        self.last_used(json.dumps({"recent": [{"providerID": "acme", "modelID": "last/used"}], "variant": {"acme/last/used": "xhigh"}}))
        with self.answers("", "") as ask:
            self.z.choose_coordinator_model()
        self.assertEqual(
            [c.args[0] for c in ask.call_args_list],
            [
                "Which model should Herdwright and its workers run on (provider/model, as `opencode models` lists them)? [acme/last/used]",
                "Which variant of it (the model's own name for how hard it thinks; nothing: its default)? [xhigh]",
            ],
        )
        self.assertEqual(json.loads(self.config.read_text()), {"model": "acme/last/used", "variant": "xhigh"})
        self.assertIn(f"stored: model acme/last/used, variant xhigh in {self.config}", self.output.getvalue())
        with self.answers() as ask:  # asked once
            self.z.choose_coordinator_model()
        ask.assert_not_called()

    def test_a_typed_model_wins_and_its_variant_is_not_guessed_from_another_model(self):
        self.last_used(json.dumps({"recent": [{"providerID": "acme", "modelID": "last"}], "variant": {"acme/last": "xhigh"}}))
        with self.answers("other/m-2", "") as ask:
            self.z.choose_coordinator_model()
        self.assertTrue(ask.call_args_list[1].args[0].endswith("nothing: its default)?"))
        self.assertEqual(json.loads(self.config.read_text()), {"model": "other/m-2"})
        self.config.unlink()
        with self.answers("other/m-2", "low"):
            self.z.choose_coordinator_model()
        self.assertEqual(json.loads(self.config.read_text()), {"model": "other/m-2", "variant": "low"})

    def test_without_an_answer_or_a_terminal_nothing_is_guessed_and_the_coordinator_does_not_open(self):
        self.last_used(json.dumps({"recent": [{"providerID": "acme", "modelID": "last"}]}))
        with self.installed("opencode"):  # no terminal: the model the TUI last used is offered, never taken
            self.dies(
                lambda: self.z.cmd_coordinator([]),
                f"no model is set for OpenCode in {self.config}",
                "Run `bin/hw coordinator` in a terminal and answer its question, or `bin/hw configure --model <provider/model>`",
            )
        for state in ("", "not json", json.dumps({"recent": []}), json.dumps({"recent": [{"providerID": "a b", "modelID": "x"}]})):
            self.last_used(state)
            with self.answers(""):  # Enter with nothing to accept
                self.dies(
                    self.z.choose_coordinator_model,
                    "a model is needed: OpenCode's server has no default that is yours. "
                    "`opencode models` lists them; run `bin/hw coordinator` again and type one (provider/model).",
                )
        with self.answers("nemotron"):
            self.dies(self.z.choose_coordinator_model, "an OpenCode model is written provider/model, not 'nemotron'")
        self.assertFalse(self.config.exists())
        self.assertEqual((self.processes, self.tui), ([], []))

    def test_the_answer_opens_the_coordinator_on_that_model(self):
        with self.installed("opencode"), self.answers("acme/m-9", "high"), self.assertRaises(SystemExit):
            self.z.cmd_coordinator([])
        self.assertIn("starting the coordinator on acme/m-9 (high)", self.output.getvalue())
        created = next(body for method, path, body in self.server.calls if (method, path) == ("POST", "/session"))
        self.assertEqual(created["model"], {"providerID": "acme", "id": "m-9", "variant": "high"})


class KitTests(CoordinatorCase):
    def test_a_model_without_a_variant_is_written_alone_and_no_model_is_refused(self):
        (self.profile / "config" / "opencode.json").write_text(json.dumps({"model": "acme/m-1"}))
        config = json.loads((self.z.coordinator_kit()["config_dir"] / "opencode.json").read_text())
        self.assertEqual((config["model"], "agents" in config), ("acme/m-1", False))
        (self.profile / "config" / "opencode.json").write_text("{}")
        self.dies(self.z.coordinator_kit, "no model is set for OpenCode")

    def test_the_config_dir_holds_model_variant_permissions_instructions_and_the_guard(self):
        (self.profile / "config" / "opencode.json").write_text(json.dumps({"model": "acme/m-1", "variant": "minimal"}))
        kit = self.z.coordinator_kit()
        self.assertEqual(kit["config_dir"], self.profile / ".cache" / "coordinator-opencode")
        self.assertEqual(kit["record"], self.record)
        config = json.loads((kit["config_dir"] / "opencode.json").read_text())
        self.assertEqual((config["model"], config["agents"]), ("acme/m-1", {"build": {"model": "acme/m-1#minimal"}}))
        self.assertEqual(
            config["instructions"],
            [str(HOME / "manual.md"), str(self.profile / "profile.md"), str(self.profile / "lessons.md"), str(self.profile / "memory" / "index.md")],
        )
        rules = config["permissions"]
        self.assertTrue(all(r["action"] == "shell" and r["effect"] == "allow" for r in rules), rules)
        allowed = [r["resource"] for r in rules]
        for command in ("bin/hw *", f"{HOME}/bin/hw *", "git status *", "herdr agent *", "hw-pretool-canary *"):
            self.assertIn(command, allowed)
        claude = json.loads((HOME / ".claude" / "settings.json").read_text())["permissions"]["allow"]
        self.assertEqual(len([r for r in allowed if not r.startswith("/") and "canary" not in r]), len(claude))  # one list for both
        plugin = (kit["config_dir"] / "plugins" / "hw-pretool" / "index.js").read_text()
        self.assertIn(json.dumps(str(HOME / "bin" / "hw-pretool")), plugin)
        self.assertIn(json.dumps({"HW_PROFILE_DIR": str(self.profile)}), plugin)
        self.assertEqual(kit["server"]["log"], kit["config_dir"] / "server.log")

    def test_without_a_profile_nothing_is_written_where_onboarding_will_create_it(self):
        (self.profile / "profile.md").unlink()
        before = sorted(p for p in self.profile.rglob("*"))
        kit = self.z.coordinator_kit()
        self.addCleanup(self.z.shutil.rmtree, kit["record"].parent, True)
        self.assertNotIn(self.profile, kit["config_dir"].parents)
        self.assertEqual(sorted(p for p in self.profile.rglob("*")), before)
        self.assertTrue((kit["config_dir"] / "plugins" / "hw-pretool" / "index.js").is_file())


class OpenTests(CoordinatorCase):
    def open(self):
        kit = self.z.coordinator_kit()
        return kit, *self.z.open_coordinator(kit)

    def test_a_proven_session_is_recorded_for_start_and_for_the_wake_call(self):
        kit, process, session, problem = self.open()
        self.assertEqual((session, problem), ("ses_test1", ""))
        port = kit["server"]["url"].rsplit(":", 1)[1]
        self.assertEqual(process.command, ["opencode", "serve", "--print-logs", "--log-level", "warn", "--hostname", "127.0.0.1", "--port", port])
        self.assertEqual(process.env["OPENCODE_CONFIG_DIR"], str(kit["config_dir"]))
        self.assertEqual(process.env["OPENCODE_PASSWORD"], kit["server"]["password"])
        self.assertEqual(process.env["HW_COORDINATOR"], str(self.record))
        created = next(body for method, path, body in self.server.calls if (method, path) == ("POST", "/session"))
        self.assertEqual(created, {"location": {"directory": str(HOME)}, "title": "hw", "model": {"providerID": "acme", "id": "base", "variant": "xhigh"}})
        self.assertRegex(self.server.prompts()[0], r"exactly this command: hw-pretool-canary [0-9a-f]{8}\n")
        record = json.loads(self.record.read_text())
        self.assertEqual(
            {k: record[k] for k in ("runtime", "session", "server", "server_pid", "guard", "model", "variant")},
            {
                "runtime": "opencode",
                "session": "ses_test1",
                "server_pid": os.getpid(),
                "guard": "live",
                "server": {"url": kit["server"]["url"], "password": kit["server"]["password"]},
                "model": "acme/base",
                "variant": "xhigh",
            },
        )
        self.assertEqual(stat.S_IMODE(self.record.stat().st_mode), 0o600)  # it holds the server's password

    def test_opening_the_coordinator_marks_its_session_to_be_remembered(self):
        mark = self.profile / ".cache" / "memory" / "ses_test1.served"
        self.open()
        self.assertTrue(mark.exists())
        mark.unlink()
        (self.profile / "profile.md").unlink()  # before onboarding: nothing is made under profile/
        kit, *_ = self.open()
        self.addCleanup(self.z.shutil.rmtree, kit["record"].parent, True)
        self.assertFalse(mark.exists())

    def test_a_session_whose_guard_is_not_proven_is_not_recorded(self):
        for guard, up, model, why in (
            ("dead", True, None, "was not denied (status completed): the coordinator guard (bin/hw-pretool) is not live"),
            ("silent", True, None, "the model made no canary call, so the coordinator guard (bin/hw-pretool) is not proven live"),
            ("live", False, None, "failed (ConnectionRefusedError"),
            ("live", True, {"providerID": "other", "id": "m"}, "the session runs {'providerID': 'other', 'id': 'm'}, not the configured"),
        ):
            with self.subTest(guard=guard, up=up, model=model):
                self.server = FakeOpenCodeServer(self, guard=guard, up=up, model=model)
                _, _, _, problem = self.open()
                self.assertIn(why, problem)
                self.assertFalse(self.record.exists())


class CommandTests(CoordinatorCase):
    def test_the_tui_opens_on_the_proven_session_and_the_server_and_record_end_with_it(self):
        with self.installed("opencode"), self.assertRaises(SystemExit) as e:
            self.z.cmd_coordinator([])
        self.assertEqual(e.exception.code, 3)  # the TUI's own exit code
        ((command, env, recorded),) = self.tui
        url = json.loads(json.dumps(command))[2]
        self.assertEqual(command, ["opencode", "--server", url, "--session", "ses_test1"])  # no --auto: the rules decide
        self.assertEqual(env["OPENCODE_CONFIG_DIR"], str(self.profile / ".cache" / "coordinator-opencode"))
        self.assertTrue(recorded)  # while the TUI ran
        self.assertTrue(self.processes[0].stopped)
        self.assertFalse(self.record.exists())

    def test_greet_sends_the_first_message_before_the_tui_opens(self):
        sent = []
        self.z.subprocess.call.side_effect = lambda *a, **k: sent.extend(self.server.prompts()) or 0
        with self.installed("opencode"), self.assertRaises(SystemExit):
            self.z.cmd_coordinator(["--greet"])
        self.assertEqual(sent[-1], "Hello")

    def test_a_live_coordinator_of_the_code_before_the_rename_stops_it_before_anything_is_renamed_or_started(self):
        cache = self.profile / ".cache"
        cache.mkdir(exist_ok=True)
        (cache / "zed.lock").write_text(json.dumps({"pane": None, "agent_session": "ses_old", "pid": os.getpid()}))
        (self.profile / "db" / "hw.db").rename(self.profile / "db" / "zed.db")
        with self.installed("opencode"):
            self.dies(lambda: self.z.cmd_coordinator([]), f"OLD COORDINATOR STILL RUNNING: {cache / 'zed.lock'} is held by a live session")
        self.assertEqual((self.processes, self.tui), ([], []))
        self.assertTrue((cache / "zed.lock").exists())
        self.assertFalse((self.profile / "db" / "hw.db").exists())

    def test_a_second_coordinator_is_refused_while_one_is_open_and_the_first_keeps_its_record(self):
        """A second run overwrote the record of the open, lock-holding session and deleted it on exit."""
        first = json.dumps({"session": "ses_first", "server_pid": os.getpid(), "guard": "live", "started_at": "earlier"})
        self.record.parent.mkdir(exist_ok=True)
        self.record.write_text(first)
        with self.installed("opencode"):
            self.dies(lambda: self.z.cmd_coordinator([]), "a coordinator is already open (session ses_first", "close it first")
        self.assertEqual((self.processes, self.tui), ([], []))
        self.assertEqual(self.record.read_text(), first)

    def test_a_record_left_by_a_coordinator_that_is_gone_does_not_block_and_another_runs_record_is_not_deleted(self):
        self.record.parent.mkdir(exist_ok=True)
        self.record.write_text(json.dumps({"session": "ses_gone", "server_pid": 2**22 + 12345, "guard": "live"}))  # no such process
        taken_over = json.dumps({"session": "ses_other", "server_pid": 1, "guard": "live"})
        self.z.subprocess.call.side_effect = lambda *a, **k: self.record.write_text(taken_over) and 3  # while the TUI ran
        with self.installed("opencode"), self.assertRaises(SystemExit):
            self.z.cmd_coordinator([])
        self.assertEqual(len(self.processes), 1)  # it opened
        self.assertEqual(self.record.read_text(), taken_over)  # not this run's record: left alone

    def test_a_signal_during_the_canary_turn_stops_the_server_just_started(self):
        self.server = lambda *a, **k: (_ for _ in ()).throw(SystemExit(129))  # SIGHUP's handler, mid-request
        with self.installed("opencode"), self.assertRaises(SystemExit):
            self.z.cmd_coordinator([])
        self.assertTrue(self.processes[0].stopped)
        self.assertEqual(self.tui, [])

    def test_without_a_profile_the_temporary_kit_is_removed_when_the_session_ends(self):
        (self.profile / "profile.md").unlink()
        made = []
        real_kit = self.z.coordinator_kit
        with (
            patch.object(self.z, "coordinator_kit", side_effect=lambda: made.append(real_kit()) or made[-1]),
            self.installed("opencode"),
            self.assertRaises(SystemExit),
        ):
            self.z.cmd_coordinator([])
        self.assertIsNotNone(made[0]["temporary"])
        self.assertFalse(made[0]["temporary"].exists())

    def test_a_session_whose_guard_is_not_live_is_never_opened(self):
        self.server.guard = "dead"
        with self.installed("opencode"):
            self.dies(lambda: self.z.cmd_coordinator([]), "the coordinator was not opened:", "the coordinator guard (bin/hw-pretool) is not live")
        self.assertEqual(self.tui, [])
        self.assertTrue(self.processes[0].stopped)

    def test_a_guard_check_that_times_out_says_to_run_it_again_and_names_no_deleted_log(self):
        answering = self.server

        def slow(server, method, path, *args, **kwargs):
            if path.endswith("/wait"):  # the canary turn
                raise socket.timeout("timed out")  # not yet TimeoutError on Python 3.9
            return answering(server, method, path, *args, **kwargs)

        self.server = slow
        for profile in (True, False):  # without one the log is in a temporary folder that goes with the server
            with self.subTest(profile=profile), self.installed("opencode"):
                if not profile:
                    (self.profile / "profile.md").unlink()
                self.dies(lambda: self.z.cmd_coordinator([]), "the guard check timed out", "Run `bin/hw coordinator` again")
                log = re.search(r"log: (\S+?)\.? ", self.output.getvalue())
                self.assertEqual(bool(log), profile, self.output.getvalue())
                if log:
                    self.assertTrue(os.path.exists(log[1]))
        self.assertEqual(self.tui, [])

    def test_it_is_for_an_opencode_install_and_never_for_a_worker(self):
        self.settings({"runtime": "claude"})
        self.dies(lambda: self.z.cmd_coordinator([]), "this install runs on Claude Code: start `claude` in")
        self.settings({"runtime": "opencode"})
        with patch.dict(os.environ, {"HW_SESSION": "S7"}):
            self.dies(lambda: self.z.cmd_coordinator([]), "this is worker session S7, not Herdwright")
        with self.installed():
            self.dies(lambda: self.z.cmd_coordinator([]), "`opencode` is not installed")
        self.assertEqual((self.processes, self.tui), ([], []))


class OpenHerdwrightTests(unittest.TestCase):
    """`bin/hw open` (what `bin/hw-setup --start` ends with): the coordinator, with a first message, in a herdr workspace for
    Herdwright's folder, or in this pane when already inside herdr (T529)."""

    def world(self, runtime="claude"):
        """A set-up checkout with no profile, and a `claude` that only writes down how it was started."""
        w = World(self, runtime)
        (w.profile / "profile.md").unlink()
        with store.locked(w.herdr) as state:  # the fake's own coordinator is one already open in this folder
            state["panes"].clear()
            state["workspaces"].clear()
        stub = w.root / "stub"
        stub.mkdir()
        self.started = w.root / "started.log"
        (stub / "claude").write_text(f'#!/bin/sh\necho "$PWD: $*" >> {self.started}\n')
        (stub / "claude").chmod(0o755)
        return w, {"PATH": f"{stub}{os.pathsep}{w.env()['PATH']}"}

    def open(self, w, path, inside=False):
        return w.hw("open", coordinator=(w.me | path) if inside else path, check=False)

    def calls(self, w):
        return store.read(w.herdr)["calls"]

    def test_with_the_server_stopped_or_running_it_opens_a_workspace_types_the_coordinator_in_and_attaches(self):
        for stopped in (True, False):
            with self.subTest(stopped=stopped):
                w, path = self.world()
                if stopped:
                    (w.herdr / "herdr-stopped").write_text("")
                r = self.open(w, path)
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
                self.assertEqual(self.calls(w).count(["server"]), int(stopped))
                state = store.read(w.herdr)
                ((workspace, record),) = state["workspaces"].items()
                self.assertEqual((record["label"], state["panes"][record["pane"]]["cwd"]), ("herdwright", str(HOME)))
                self.assertEqual(self.started.read_text(), f"{HOME}: Hello\n")
                self.assertEqual(self.calls(w)[-1], [])  # `herdr`

    def test_from_inside_a_herdr_pane_the_coordinator_runs_in_that_pane(self):
        w, path = self.world()
        r = self.open(w, path, inside=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.started.read_text(), f"{HOME}: Hello\n")
        self.assertEqual([c for c in self.calls(w) if c[:2] != ["pane", "list"] and c[:2] != ["pane", "get"]], [])

    def test_with_one_already_open_no_second_coordinator_starts(self):
        w, path = self.world()
        with store.locked(w.herdr) as state:
            _, pane = store.new_pane(state, HOME)
            state["panes"][pane]["agent"] = store.new_agent("hw", "claude", [])
        for inside in (False, True):
            r = self.open(w, path, inside=inside)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn("already open", r.stdout)
        self.assertNotIn(["workspace", "create"], [c[:2] for c in self.calls(w)])
        self.assertEqual(self.calls(w).count([]), 1)  # attached, from outside only
        self.assertFalse(self.started.exists())

    def test_on_opencode_the_pane_runs_the_coordinator_with_a_first_message(self):
        w, path = self.world("opencode")
        (w.herdr / "herdr-refuses").write_text("pane run\n")  # what it types is the point: not run here
        r = self.open(w, path)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertEqual(next(c for c in self.calls(w) if c[:2] == ["pane", "run"])[3], f"{HOME}/bin/hw coordinator --greet")


class StartTests(CoordinatorCase):
    def start(self, env=None, herdr_session=None, branch="profile/me", watcher=None, comes_up=True, hook=None, said=None):
        """`bin/hw start` as the shell tool of an OpenCode session runs it: `env` is what that shell carries.
        `watcher`: the pid of the watcher already running; `self.armed` counts the ones `start` started (`comes_up`:
        whether one it starts gets going). `hook`: run Claude Code's SessionStart hook instead, with these arguments
        after `hook session-start` and `said` as the JSON Claude Code hands it."""
        env = {"OPENCODE_SESSION_ID": "ses_test1", "HW_COORDINATOR": str(self.record)} if env is None else env
        real_git = self.z.hwlib.git

        def git(path, *args, **kwargs):
            if args == ("branch", "--show-current"):
                return subprocess.CompletedProcess(args, 0, branch + "\n", "")
            return real_git(path, *args, **kwargs)

        self.output.seek(0)
        self.output.truncate(0)
        # ZED_: HW_ before the rename; `start` names those still set, also to a new user
        clean = {k: v for k, v in os.environ.items() if not k.startswith(("OPENCODE_", "HW_", "ZED_", "HERDR_", "CLAUDE"))}
        with (
            patch.dict(os.environ, clean | env, clear=True),
            patch.object(self.z, "cmd_lock") as lock,
            patch.object(self.z, "holds_lock", return_value=True),
            patch.object(self.z, "live_agents", return_value={}),
            patch.object(self.z, "watcher_alive", return_value=watcher),
            patch.object(self.z.hwlib, "git", side_effect=git),
            patch.object(self.z, "arm_watcher", side_effect=lambda: self.armed.append(1) or ((watcher or 4321) if comes_up else None)),
            patch.object(self.z, "pane_session", return_value=herdr_session),
            patch.object(self.z, "script_findings", return_value=[]),
            patch.object(self.z, "hook_input", return_value=said or {}),
        ):
            lock.side_effect = lambda args: self.holders.append(self.z.me()["agent_session"])
            self.z.cmd_start([]) if hook is None else self.z.cmd_hook(["session-start", *hook])
        return lock

    armed = []

    def setUp(self):
        super().setUp()
        self.armed, self.holders = [], []

    def test_the_watchers_log_is_cut_back_when_it_has_grown_and_keeps_its_last_words(self):
        log = self.profile / ".cache" / "watch.log"
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text("x" * 100 + "é\nwhy the last watcher ended\n")
        with (
            patch.object(self.z, "WATCH_LOG_BYTES", 58),
            patch.object(self.z.hwlib, "ensure_keeper", return_value=True) as ensured,
            patch.object(self.z, "watcher_alive", return_value=4321),
        ):
            self.assertEqual(self.z.arm_watcher(), 4321)
            self.assertEqual(log.read_text(), "why the last watcher ended\n")  # the whole lines in the last half of the limit
            self.assertEqual(ensured.call_args.args[1][-3:], ["watch", "--keep", "3.0"])  # a user's watcher looks every 3 s
            log.write_text("short\n")
            self.z.arm_watcher()
            self.assertEqual(log.read_text(), "short\n")

    def test_the_watcher_is_reported_by_its_pid_not_the_moment_it_holds_the_lock_before_writing_it(self):
        """T394: `claim_watcher` takes the lock, then writes its pid file; a look in between sees -1 (busy machine)."""
        (self.profile / ".cache").mkdir(parents=True, exist_ok=True)
        with (
            patch.object(self.z.hwlib, "ensure_keeper", return_value=True),
            patch.object(self.z.time, "sleep"),
            patch.object(self.z, "watcher_alive", side_effect=[None, -1, 4321]),
        ):
            self.assertEqual(self.z.arm_watcher(), 4321)

    def test_start_starts_the_long_lived_watcher_when_none_runs_and_says_so(self):
        """`start` is what starts it, with or without tracked work, and has its keeper run when it is already there."""
        self.proven()
        self.start()
        self.assertEqual(self.armed, [1])
        self.assertIn("watcher: was NOT RUNNING; started now, pid 4321", self.output.getvalue())
        self.start(watcher=77)
        self.assertIn("watcher: alive, pid 77", self.output.getvalue())
        self.start(comes_up=False)
        self.assertIn(f"watcher: NOT RUNNING and it did not start: read {self.profile / '.cache' / 'watch.log'}", self.output.getvalue())

    def proven(self, **changes):
        self.record.parent.mkdir(parents=True, exist_ok=True)
        self.record.write_text(
            json.dumps({"runtime": "opencode", "session": "ses_test1", "server_pid": os.getpid(), "guard": "live", "started_at": "2026-11-11 10:00"} | changes)
        )

    def test_start_refuses_an_opencode_session_the_coordinator_command_did_not_open(self):
        refusal = "was not opened by `bin/hw coordinator`, so its guard (bin/hw-pretool) is not proven"
        self.dies(lambda: self.start(env={"OPENCODE_SESSION_ID": "ses_test1"}), refusal)  # plain `opencode`
        self.dies(self.start, refusal)  # the record is gone (its server stopped)
        self.proven(session="ses_other")
        self.dies(self.start, refusal)  # another session's proof
        self.proven(guard="unknown")
        self.dies(self.start, refusal)
        self.proven(server_pid=2**22 + 12345)  # no such process
        self.dies(self.start, refusal)
        self.assertFalse((self.profile / ".cache" / "hw.lock").exists())

    def test_an_unproven_opencode_session_makes_no_profile(self):
        """A first run writes nothing before OpenCode's guard is proven."""
        for path in ("profile.md", "config/projects.json"):
            (self.profile / path).unlink()
        before = sorted(p.relative_to(self.profile) for p in self.profile.rglob("*"))
        self.dies(lambda: self.start(env={"OPENCODE_SESSION_ID": "ses_test1"}), "its guard (bin/hw-pretool) is not proven")
        self.assertEqual(sorted(p.relative_to(self.profile) for p in self.profile.rglob("*")), before)

    def test_a_proven_session_starts_with_the_lock_and_a_digest_that_names_runtime_and_guard(self):
        self.proven()
        lock = self.start()
        lock.assert_called_once_with(["acquire"])
        out = self.output.getvalue()
        self.assertIn("runtime: opencode · session ses_test1 · guard proven live at 2026-11-11 10:00", out)
        self.assertIn(f"already in your instructions: {self.profile / 'profile.md'}\n", out)
        self.assertNotIn("read now:", out)
        self.assertNotIn("ON `main`", out)

    def test_the_guard_must_know_the_lock_holder_by_the_id_herdr_reports(self):
        self.proven()
        with patch.dict(os.environ, {"HERDR_PANE_ID": "w1:p1"}):
            self.dies(
                lambda: self.start(
                    env={"OPENCODE_SESSION_ID": "ses_test1", "HW_COORDINATOR": str(self.record), "HERDR_PANE_ID": "w1:p1"},
                    herdr_session="herdr-knows-another-id",
                ),
                "is ses_test1 to OpenCode but herdr-knows-another-id to herdr",
            )

    def first_run_note(self, then, hook=False):
        return (
            f"FIRST RUN: there is no profile at {self.profile}. Ask the user one thing: a short name for their profile "
            "branch (lowercase letters, digits and hyphens, e.g. their first name). Then run `bin/hw first-run <name>`, "
            f"then {then}. Run the `onboarding` skill only if the user asks for it."
            + (" Whatever the user's first message says, ask for the name first." if hook else "")
        )

    def files(self):
        return {p.relative_to(self.profile): p.read_bytes() for p in self.profile.rglob("*") if p.is_file()}

    def test_a_new_user_on_opencode_is_asked_for_a_name_and_nothing_else_happens(self):
        (self.profile / "profile.md").unlink()
        self.proven()
        before = self.files()
        lock = self.start()
        lock.assert_not_called()
        self.assertEqual(self.output.getvalue().strip(), self.first_run_note("tell the user to quit and run `bin/hw coordinator` again"))
        self.assertEqual(self.files(), before)

    def test_a_first_start_asks_for_a_name_and_nothing_else(self):
        self.settings({"runtime": "claude"})
        (self.profile / "profile.md").unlink()
        before = self.files()
        lock = self.start(env=self.CLAUDE)
        lock.assert_not_called()
        out = self.output.getvalue()
        self.assertEqual(out.strip(), self.first_run_note("`bin/hw start` again, and ask them for a first task"))
        self.assertNotIn("NEW USER", out)
        self.assertNotIn("Run the `onboarding` skill and", out)
        self.assertEqual(self.files(), before)

    def test_start_after_first_run_takes_the_lock_and_prints_the_digest(self):
        """The checkout is a throwaway copy: `first-run` switches its branch."""
        self.settings({"runtime": "claude"})
        (self.profile / "profile.md").unlink()
        checkout = throwaway_checkout(self.root)
        with patch.object(self.z, "HW_HOME", checkout), patch.object(self.z, "PROFILE_TEMPLATE", checkout / "profile.template"):
            self.z.cmd_first_run(["sam"])
            lock = self.start(env=self.CLAUDE, branch="profile/sam")
        lock.assert_called_once_with(["acquire"])
        out = self.output.getvalue()
        self.assertIn("\nlock: held by this session\n", out)
        self.assertRegex(out, rf"\nread now: {re.escape(str(self.profile / 'profile.md'))}[,\n]")
        self.assertNotIn("ON `main`", out)
        self.assertNotIn("FIRST RUN", out)

    SETUP_PENDING = (
        "SETUP PENDING: account checks were skipped at first run. Optional: back up your profile to a private "
        "remote of your own; nothing is pushed unless you say yes. Say \"set up my profile\" to run onboarding."
    )

    def test_a_first_run_marks_setup_pending_and_does_not_remind_yet(self):
        self.settings({"runtime": "claude"})
        (self.profile / "profile.md").unlink()
        self.conn.execute("DELETE FROM tasks")
        self.conn.commit()
        checkout = throwaway_checkout(self.root)
        with patch.object(self.z, "HW_HOME", checkout), patch.object(self.z, "PROFILE_TEMPLATE", checkout / "profile.template"):
            self.z.cmd_first_run(["sam"])
            self.start(env=self.CLAUDE, branch="profile/sam")
        self.assertNotIn("SETUP PENDING", self.output.getvalue())
        self.assertIs(json.loads((self.profile / "config" / "settings.json").read_text())["setup_pending"], True)

    def test_a_first_run_profile_with_a_task_is_reminded_of_setup_at_start(self):
        self.settings({"runtime": "claude", "setup_pending": True})  # task T20 is recorded (AssignCase)
        self.start(env=self.CLAUDE)
        self.assertIn(self.SETUP_PENDING, self.output.getvalue().splitlines())

    def test_setup_done_ends_the_reminder(self):
        self.settings({"runtime": "claude", "setup_pending": True})
        self.z.cmd_setup_done([])
        self.assertNotIn("setup_pending", json.loads((self.profile / "config" / "settings.json").read_text()))
        self.start(env=self.CLAUDE)
        self.assertNotIn("SETUP PENDING", self.output.getvalue())

    def test_a_filled_profile_is_never_reminded_of_setup(self):
        self.settings({"runtime": "claude"})
        self.start(env=self.CLAUDE)
        self.assertNotIn("SETUP PENDING", self.output.getvalue())

    def test_claude_code_needs_no_coordinator_command_and_is_told_what_to_read_and_when_it_is_on_main(self):
        self.settings({"runtime": "claude"})
        (self.profile / "lessons.md").write_text("# Lessons\n")
        self.start(env={"CLAUDE_CODE_SESSION_ID": "c1"}, branch="main")
        out = self.output.getvalue()
        self.assertIn("\nruntime: claude\n", out)
        self.assertIn(f"read now: {self.profile / 'profile.md'}, {self.profile / 'lessons.md'}\n", out)
        self.assertIn("ON `main`: it holds core only.", out)
        (self.profile / "profile.md").unlink()
        self.start(env={"CLAUDE_CODE_SESSION_ID": "c1"})
        self.assertEqual(self.output.getvalue().strip(), self.first_run_note("`bin/hw start` again, and ask them for a first task"))

    def test_no_main_warning_when_profile_is_outside_the_checkout(self):
        self.settings({"runtime": "claude"})
        self.start(env={"CLAUDE_CODE_SESSION_ID": "c1", "HW_PROFILE_DIR": str(self.profile)}, branch="main")
        self.assertNotIn("ON `main`: it holds core only.", self.output.getvalue())

    CLAUDE = {"CLAUDE_CODE_SESSION_ID": "c1"}

    def test_the_session_start_hook_runs_start_for_a_known_user_under_the_session_claude_code_names(self):
        self.settings({"runtime": "claude"})
        lock = self.start(env={}, hook=[], said={"session_id": "from-the-hook", "source": "startup"})
        lock.assert_called_once_with(["acquire"])
        self.assertEqual(self.holders, ["from-the-hook"])
        out = self.output.getvalue()
        self.assertTrue(out.startswith("Herdwright session start: the SessionStart hook has run `bin/hw start`"), out)
        self.assertIn("\nruntime: claude\n", out)
        self.assertIn("\nlock: held by this session\n", out)

    def test_the_start_after_a_compaction_names_every_open_thread(self):
        """T448: a compacted session gets `start` again, which is its record of what is open."""
        self.settings({"runtime": "claude", "plan_approval": True})
        ts = "2026-10-27 09:00"
        for tid, title in ((21, "Waits for a slot"), (22, "Plan to approve")):
            self.conn.execute(
                "INSERT INTO tasks(id,title,worktype,status,size,created_at,updated_at) VALUES (?,?,'story','active','normal',?,?)", (tid, title, ts, ts)
            )
        for sid, tid, agent, status, hat in (
            (1, 20, "build-t20", "running", "build"),
            (2, 20, "qa-t20", "waiting_user", "qa"),
            (3, 22, "plan-t22", "closed", "plan"),
        ):
            self.conn.execute(
                "INSERT INTO sessions(id,task_id,repo,base,branch,worktree,agent,status,hat,plan,created_at,updated_at) "
                "VALUES (?,?,'api','main','b','w',?,?,?,?,?,?)",
                (sid, tid, agent, status, hat, str(self.root / "T22-plan.md"), ts, ts),
            )
        self.z.add_question(self.conn, 20, 2, "Red or blue?")
        self.conn.execute("UPDATE questions SET asked_at=?", (ts,))  # past the two minutes a new one is held
        for tid, kind, text in (
            (21, "queued", self.z.hwconductor.queue_text("review", ["21", "repo=api", "base=main", "branch=b", f"brief={self.brief}", "hat=review"])),
            (22, "finish", self.z.hwlib.finish_event_text(3, "plan")),
            (22, "plan-check", self.z.hwlib.plan_event_text(self.root / "T22-plan.md", "checked")),
        ):
            self.conn.execute("INSERT INTO events(task_id, ts, kind, text) VALUES (?,?,?,?)", (tid, ts, kind, text))
        self.conn.commit()
        self.z.queue_add(["S9 T20 review-t20 · status file: HW:DONE"])
        self.start(env=self.CLAUDE, hook=[], said={"session_id": "c1", "source": "compact"})
        out = self.output.getvalue()
        for thread in (
            "T20 question (2026-10-27 09:00): Q1 Red or blue?",  # an open question
            "S1 T20 build-t20 running",  # a running session
            "S2 T20 qa-t20 waiting_user",  # a session waiting on the user
            "[E1] ",
            "S9 T20 review-t20",  # an un-acked wake event
            "Waiting for a slot:",
            "T21 review",  # a queued spawn
            "T22 plan awaiting approval (",
        ):
            self.assertIn(thread, out)

    def test_the_manual_asks_for_a_few_plain_lines_without_ids(self):
        manual = (HOME / "manual.md").read_text()
        self.assertIn("a few plain lines", manual.lower())
        self.assertNotIn("in full", manual)
        for text in (manual, (HOME / ".claude" / "skills" / "check-workers" / "SKILL.md").read_text()):
            self.assertNotIn("Q-ids", text)

    def test_the_session_start_hook_starts_a_first_run_without_onboarding(self):
        self.settings({"runtime": "claude"})
        (self.profile / "profile.md").unlink()
        lock = self.start(env=self.CLAUDE, hook=[])
        lock.assert_not_called()
        self.assertIn(self.first_run_note("`bin/hw start` again, and ask them for a first task", hook=True), self.output.getvalue())
        self.assertNotIn("NEW USER", self.output.getvalue())
        for n in "12":  # no start-of-session file before the first run: nothing else happens
            self.start(env=self.CLAUDE, hook=[n])
            self.assertEqual(self.output.getvalue(), "")

    def test_the_session_start_hook_puts_each_start_file_in_context_and_start_names_only_one_too_long_for_a_hook(self):
        self.settings({"runtime": "claude"})
        lessons = self.profile / "lessons.md"
        lessons.write_text("# Lessons\nAt most two fix rounds per task.\n")
        files = [self.profile / "profile.md", lessons]
        for n, path in enumerate(files, 1):
            self.start(env=self.CLAUDE, hook=[str(n)])
            self.assertEqual(
                self.output.getvalue(),
                f"Start-of-session file {path}, in your context from the SessionStart hook (no need to read it again):\n\n{path.read_text()}\n",
            )
        self.start(env=self.CLAUDE, hook=[])
        self.assertIn("\nin your context from this session start: " + ", ".join(map(str, files)) + "\n", self.output.getvalue())
        self.assertNotIn("read now:", self.output.getvalue())
        lessons.write_text("x" * self.z.HOOK_OUTPUT_CAP)  # Claude Code would hand the model a preview of it only
        self.start(env=self.CLAUDE, hook=["2"])
        self.assertEqual(self.output.getvalue(), "")
        self.start(env=self.CLAUDE, hook=[])
        self.assertIn(f"\nread now: {lessons}\n", self.output.getvalue())
        self.assertNotIn(f"{lessons},", self.output.getvalue())

    def test_the_session_start_hook_does_nothing_in_a_worker_session(self):
        self.settings({"runtime": "claude"})
        for worker in ({"HW_SESSION": "S3"}, {"ZED_SESSION": "S3"}):  # the second: started by an install from before the rename
            for hook in ([], ["1"], ["2"]):
                lock = self.start(env=self.CLAUDE | worker, hook=hook)
                lock.assert_not_called()
                self.assertEqual(self.output.getvalue(), "")

    def test_a_non_interactive_run_takes_no_lock_and_is_told_it_is_read_only(self):
        """`claude -p` in the install's folder took the lock for a run nobody attends."""
        self.settings({"runtime": "claude"})
        for hook in ([], None):  # from the hook, and `bin/hw start` run by the model
            lock = self.start(env=self.CLAUDE | {"CLAUDE_CODE_ENTRYPOINT": "sdk-cli"}, hook=hook)
            lock.assert_not_called()
            self.assertIn(
                "\nNON-INTERACTIVE RUN (`claude -p`): it takes no lock. Read-only: no watcher, no prompting workers, no commits.\n", self.output.getvalue()
            )
        self.start(env=self.CLAUDE | {"CLAUDE_CODE_ENTRYPOINT": "cli"}, hook=[]).assert_called_once_with(["acquire"])

    def test_an_sdk_run_that_claims_to_be_the_app_is_unattended(self):
        """T525: the app's variable no longer makes an SDK run an attended one."""
        self.settings({"runtime": "claude"})
        app = self.CLAUDE | {"CLAUDE_CODE_ENTRYPOINT": "sdk-ts", APP_VARIABLE: "1"}
        for hook in ([], None):
            self.start(env=app, hook=hook).assert_not_called()
            self.assertIn("it takes no lock. Read-only", self.output.getvalue())

    def test_a_non_interactive_start_makes_no_copy(self):
        """T400 D6: the day's copy of the database is made only by an attended start; `claude -p` changes nothing."""
        self.settings({"runtime": "claude"})
        self.start(env=self.CLAUDE | {"CLAUDE_CODE_ENTRYPOINT": "sdk-cli"}, hook=[])
        self.assertFalse((self.profile / ".cache" / "db-backups").exists())

    def copies(self):
        folder = self.profile / ".cache" / "db-backups"
        return sorted(p.name for p in folder.iterdir()) if folder.exists() else []

    def today_copy(self):
        return f"hw-{datetime.now():%Y-%m-%d}.db"

    def test_start_makes_one_copy_a_day(self):
        self.settings({"runtime": "claude"})
        conn = self.z.db()
        conn.execute("INSERT INTO tasks (title, created_at, updated_at) VALUES ('Keep me', 'now', 'now')")
        conn.commit()
        conn.close()
        self.start(env=self.CLAUDE, hook=[])
        self.assertEqual(self.copies(), [self.today_copy()])
        copy = self.profile / ".cache" / "db-backups" / self.today_copy()
        with contextlib.closing(sqlite3.connect(copy)) as read:
            self.assertIn(("Keep me",), read.execute("SELECT title FROM tasks").fetchall())
        made = copy.stat().st_mtime_ns
        self.start(env=self.CLAUDE, hook=[])
        self.assertEqual(copy.stat().st_mtime_ns, made)  # the second start of the day copies nothing

    def test_the_first_start_on_a_new_database_makes_its_copy_without_waiting(self):
        """The suite hung (2026-12-14): on a new database `db` returns with a write still open, and a copy made through
        that connection (`Connection.backup`) waited on it for ever."""
        self.settings({"runtime": "claude"})
        self.z.DB_PATH.unlink(missing_ok=True)
        run = threading.Thread(target=self.start, kwargs={"env": self.CLAUDE, "hook": []}, daemon=True)
        run.start()
        run.join(30)
        self.assertFalse(run.is_alive(), "start hung on the day's copy")
        self.assertEqual(self.copies(), [self.today_copy()])

    def old_copy(self):
        folder = self.profile / ".cache" / "db-backups"
        folder.mkdir(parents=True)
        self.z.db().close()
        shutil.copy(self.z.DB_PATH, folder / "hw-2026-01-01.db")
        return folder / "hw-2026-01-01.db"

    def test_only_the_newest_copies_are_kept(self):
        """Seven daily copies (T536, user 2026-12-22): the eighth day's replaces the oldest."""
        self.settings({"runtime": "claude"})
        first = self.old_copy()
        for day in range(2, 8):
            shutil.copy(first, first.with_name(f"hw-2026-01-0{day}.db"))
        self.start(env=self.CLAUDE, hook=[])
        self.assertEqual(self.copies(), [f"hw-2026-01-0{day}.db" for day in range(2, 8)] + [self.today_copy()])

    def test_a_damaged_database_is_not_copied(self):
        """A file that opens but fails its check must never replace a good copy."""
        self.settings({"runtime": "claude"})
        old = self.old_copy()
        conn = self.z.db()
        conn.execute("CREATE TABLE junk (x)")
        conn.executemany("INSERT INTO junk VALUES (?)", [("y" * 500,)] * 200)
        conn.commit()
        conn.close()
        size = self.z.DB_PATH.stat().st_size
        with open(self.z.DB_PATH, "r+b") as f:  # a page of the junk table: start reads the rest as before
            f.seek(size - 4096 * 3)
            f.write(os.urandom(4096))
        self.start(env=self.CLAUDE, hook=[])
        self.assertEqual(self.copies(), [old.name])
        self.assertIn(f"failed its check, so no copy was made today; the latest copy is {old}", self.output.getvalue())

    def test_playbook_and_failure_modes_are_not_loaded_at_start(self):
        """They apply at a spawn or a watcher event, so the skills of those moments name them (new-task, check-workers)."""
        self.assertEqual(self.z.start_reading(), [self.profile / "profile.md", self.profile / "lessons.md", self.profile / "memory" / "index.md"])
        for skill in ("new-task", "check-workers"):
            self.assertIn("failure-modes.md", (HOME / ".claude" / "skills" / skill / "SKILL.md").read_text(), skill)
        self.assertIn("playbook.md", (HOME / ".claude" / "skills" / "check-workers" / "SKILL.md").read_text())

    def test_claude_code_runs_the_session_start_hook_once_and_once_per_start_file(self):
        hooks = json.loads((HOME / ".claude" / "settings.json").read_text())["hooks"]["SessionStart"]
        commands = [h["command"] for group in hooks for h in group["hooks"]]
        self.assertTrue(all("matcher" not in group for group in hooks))  # every kind of start: new, resumed, cleared, compacted
        base = '"$CLAUDE_PROJECT_DIR"/bin/hw hook session-start'
        manual = sum(c.startswith(f"{base} manual ") for c in commands)
        self.assertEqual(
            commands,
            [base, *(f"{base} manual {n}" for n in range(1, manual + 1)), *(f"{base} {n}" for n in range(1, len(self.z.start_reading()) + 1))],
        )
        self.assertLessEqual(len(self.z.manual_parts()), manual)

    def test_the_manual_hooks_hold_at_a_short_and_a_long_checkout_path(self):
        """How many parts the manual makes depends on how long the checkout's path is (each part's header names it),
        while .claude/settings.json has a fixed number of hooks: every part has one, and a hook past the last part
        says nothing and exits 0."""
        self.settings({"runtime": "claude"})
        hooks = (HOME / ".claude" / "settings.json").read_text().count("hook session-start manual ")
        manual = (HOME / "manual.md").read_text()

        class ManualAt:
            def __init__(self, path):
                self.path = path

            def __str__(self):
                return self.path

            def read_text(self):
                return manual

        def said_by_the_hooks(path):
            printed = []
            with patch.object(self.z, "manual_file", return_value=ManualAt(path)):
                for n in range(1, hooks + 1):
                    self.start(env=self.CLAUDE, hook=["manual", str(n)])
                    printed.append(self.output.getvalue().partition(":\n\n")[2][:-1])
            return "".join(printed)

        for path in ("/h/manual.md", "/long" * 40 + "/manual.md"):
            self.assertEqual(said_by_the_hooks(path), manual, path)

    def test_every_manual_part_fits_one_hook_output(self):
        """Claude Code hands the model one hook's output whole only below its limit, and the manual is over it: it is
        printed in parts, each whole `## ` sections, that join back to the file."""
        parts = self.z.manual_parts()
        self.assertEqual("".join(parts), (HOME / "manual.md").read_text())
        self.assertTrue(all(p.startswith(("# ", "## ")) for p in parts), [p[:40] for p in parts])
        for n in range(1, len(parts) + 1):
            self.assertLess(len(self.z.manual_part_text(n)) + 1, self.z.HOOK_OUTPUT_CAP, n)  # + the line's end

    def test_the_session_start_hook_prints_the_whole_manual_for_every_start_source(self):
        """No matcher on the hook: new, resumed, cleared and compacted sessions all get every part."""
        self.settings({"runtime": "claude"})
        manual = (HOME / "manual.md").read_text()
        for source in ("startup", "resume", "clear", "compact"):
            printed = []
            for n in range(1, len(self.z.manual_parts()) + 1):
                self.start(env=self.CLAUDE, hook=["manual", str(n)], said={"source": source})
                out = self.output.getvalue()
                self.assertLess(len(out), self.z.HOOK_OUTPUT_CAP, (source, n))
                self.assertTrue(out.startswith(f"Start-of-session file {HOME / 'manual.md'} (part {n} of "), out[:200])
                printed.append(out.split(":\n\n", 1)[1][:-1])  # after the header, without print's line end
            self.assertEqual("".join(printed), manual, source)
        (self.profile / "profile.md").unlink()  # a new user, before onboarding, still gets the manual
        self.start(env=self.CLAUDE, hook=["manual", "1"])
        self.assertIn("# Herdwright — operating manual", self.output.getvalue())

    def test_a_worker_session_gets_no_manual_from_hook_or_claude_md(self):
        self.settings({"runtime": "claude"})
        for hook in (["manual", "1"], ["manual", "2"]):
            self.start(env=self.CLAUDE | {"HW_SESSION": "S3"}, hook=hook)
            self.assertEqual(self.output.getvalue(), "")
        first = (HOME / "manual.md").read_text().splitlines()[0]
        loaded, todo = set(), [HOME / "CLAUDE.md"]
        while todo:  # CLAUDE.md and every file it imports, as Claude Code loads them in a worktree of this repo
            path = todo.pop()
            if path in loaded or not path.exists():
                continue
            loaded.add(path)
            text = path.read_text()
            self.assertNotIn(first, text, path)
            todo += [(path.parent / m).resolve() for m in re.findall(r"(?m)^@(\S+)", text)]
        self.assertIn(HOME / "AGENTS.md", loaded)


class WakeTests(CoordinatorCase):
    """What the long-lived watcher does with an event (tests/test_e2e_wake.py runs it whole; tests/smoke_opencode.py on the real runtime)."""

    RECORD = {"runtime": "opencode", "session": "ses_test1", "server": {"url": "http://127.0.0.1:1", "password": "x"}}

    def test_the_servers_message_id_is_the_receipt(self):
        receipt = self.z.wake_coordinator(self.RECORD, "w1:p1", ["[E1] S1 asks", "[E2] S2 is gone"])
        ((method, path, body),) = self.server.calls
        self.assertEqual((method, path), ("POST", "/session/ses_test1/prompt"))
        self.assertEqual(body["text"].splitlines(), [self.z.WAKE_HEADING, "[E1] S1 asks", "[E2] S2 is gone"])
        self.assertEqual((receipt["via"], receipt["message"]), ("api", "msg_1"))
        self.assertEqual([c for c in self.herdr_calls if c[0] == "herdr"], [])  # nothing typed

    def test_a_server_that_fails_leaves_the_prompt_to_herdr_and_both_failing_is_said(self):
        self.server.up = False
        receipt = self.z.wake_coordinator(self.RECORD, "w1:p1", ["[E1] S1 asks"])
        self.assertEqual((receipt["via"], receipt["api_error"]), ("herdr", "ConnectionRefusedError: connection refused"))
        self.assertEqual(self.herdr_calls[-1], ["herdr", "agent", "prompt", "w1:p1", f"{self.z.WAKE_HEADING}\n[E1] S1 asks"])
        failed = subprocess.CompletedProcess([], 1, "", "agent_not_found")
        with patch.object(self.z.hwrunner, "run", return_value=failed):
            receipt = self.z.wake_coordinator(self.RECORD, "w1:p1", ["[E1] S1 asks"])
        self.assertEqual((receipt["via"], receipt["error"]), (None, "ConnectionRefusedError: connection refused; herdr: agent_not_found"))
        self.assertIn("this session is in no herdr pane", self.z.wake_coordinator(self.RECORD, None, ["[E1] S1 asks"])["error"])

    def session_messages(self, *messages):
        """The coordinator's session as its server lists it (OpenCode v2.2.7, seen 2026-11-12): newest first; a
        turn's end is an `idle` message; a prompt keeps the id its admission returned."""
        listed = [{"id": i, "type": kind} for i, kind in messages]
        calls = []

        def api(server, method, path, body=None, timeout=30):
            calls.append(path)
            limit = re.search(r"\?limit=(\d+)$", path)
            return listed[: int(limit.group(1))] if limit else listed

        return patch.object(hwopencode, "_api", side_effect=api), calls

    def queue_sql(self, statement):
        with contextlib.closing(self.z.db()) as conn:
            conn.execute(statement)
            conn.commit()

    def test_a_receipt_is_kept_and_an_event_is_shown_again_once_a_turn_has_ended_with_it(self):
        """Not after five minutes but after the coordinator's session ended a turn with the wake in front of it,
        however long that turn ran; a wake typed into the pane has no message to follow and keeps the timer."""
        shown = self.z.queue_add(["S1 asks", "S2 is gone"])
        self.z.queue_receipt(shown[:1], {"via": "api", "message": "msg_9"})
        self.z.queue_receipt(shown[1:], {"via": "herdr", "api_error": "HTTPError"})
        first, second = self.z.queue_pending()
        self.assertEqual((first["wake"], second["wake"]["via"]), ({"via": "api", "message": "msg_9"}, "herdr"))
        self.queue_sql("UPDATE wake_events SET shown_at = shown_at - 3600")  # an hour: a long turn is no reason to show it again
        running, calls = self.session_messages(("msg_10", "assistant"), ("msg_9", "user"), ("msg_8", "idle"))
        with running:  # the turn that took the wake in has not ended: only the typed wake's timer has run out
            (again,) = self.z.deliver(self.z.due_by_reply(self.RECORD))
        self.assertRegex(again, r"^\[E2\] \(again, un-acked since .*\) S2 is gone$")
        self.assertEqual(calls, [f"/session/{self.RECORD['session']}/message?limit={hwopencode._REPLY_WINDOW}"])
        ended, _ = self.session_messages(("msg_11", "idle"), ("msg_10", "assistant"), ("msg_9", "user"), ("msg_8", "idle"))
        with ended:
            (again,) = self.z.deliver(self.z.due_by_reply(self.RECORD))
            self.assertRegex(again, r"^\[E1\] \(again, un-acked since .*\) S1 asks$")
            self.z.queue_receipt([again], {"via": "api", "message": "msg_12"})  # the new wake is a new message to follow
            self.assertEqual(self.z.deliver(self.z.due_by_reply(self.RECORD)), [])

    def test_an_acked_event_or_an_unanswering_server_shows_nothing_again(self):
        shown = self.z.queue_add(["S1 asks"])
        self.z.queue_receipt(shown, {"via": "api", "message": "msg_9"})
        down = patch.object(hwopencode, "_api", side_effect=OSError("connection refused"))
        with down:
            self.assertEqual(self.z.deliver(self.z.due_by_reply(self.RECORD)), [])
        ended, calls = self.session_messages(("msg_11", "idle"), ("msg_9", "user"))
        self.queue_sql("UPDATE wake_events SET acked = 1")
        with ended:
            self.assertEqual(self.z.deliver(self.z.due_by_reply(self.RECORD)), [])
        self.assertEqual(calls, [])  # nothing waits: the server is not asked

    def test_a_wake_older_than_the_window_is_found_in_the_whole_list(self):
        shown = self.z.queue_add(["S1 asks"])
        self.z.queue_receipt(shown, {"via": "api", "message": "msg_old"})
        newer = [(f"msg_{i}", "assistant") for i in range(hwopencode._REPLY_WINDOW)]
        ended, calls = self.session_messages(*newer[:1], ("msg_idle", "idle"), *newer[1:], ("msg_old", "user"))
        with ended:
            self.assertEqual(len(self.z.deliver(self.z.due_by_reply(self.RECORD))), 1)
        self.assertEqual(calls[-1], f"/session/{self.RECORD['session']}/message")


class RelayTests(CoordinatorCase):
    def setUp(self):
        super().setUp()
        self.settings({"runtime": "claude"})
        self.brief.write_text(
            "# Brief\n\n## Goal\nx\n\n## Decisions already made by the user\n- User (earlier): \"ship it\"\n\n## Plan\n- one\n\n## Definition of done\n- done\n"
        )
        self.sid = self.spawn("build")
        self.q1 = self.z.add_question(self.conn, 20, self.sid, "Which port?\nOptions: 9000 or 9196.")
        self.q2 = self.z.add_question(self.conn, 20, self.sid, "Rename the flag?")
        self.conn.commit()
        self.mock_prompt_worker.reset_mock()
        self.state = patch.object(self.z, "session_agent_state", return_value="idle")
        self.state.start()
        self.addCleanup(self.state.stop)

    def question(self, qid):
        return self.conn.execute("SELECT * FROM questions WHERE id=?", (qid,)).fetchone()

    def test_a_relay_sends_the_users_words_verbatim(self):
        words = "use port 9196, not 9000"
        self.z.cmd_relay([f"Q{self.q1}", words])
        ((_, text),) = [c.args for c in self.mock_prompt_worker.call_args_list]
        self.assertIn(f": {words}\nContinue.", text)

    def test_one_command_prompts_the_worker_records_the_answers_and_notes_them_in_the_brief(self):
        self.assertEqual(self.session(self.sid)["status"], "waiting_user")
        self.z.cmd_relay([f"Q{self.q1}", "use port 9196", f"Q{self.q2}", "No, keep --dry-run."])
        ((agent, text),) = [c.args for c in self.mock_prompt_worker.call_args_list]  # one prompt for the worker's two answers
        self.assertEqual(agent, "build-t20")
        self.assertEqual(
            text,
            f"Answer from the user to your question Q{self.q1} (Which port?): use port 9196\n"
            f"Answer from the user to your question Q{self.q2} (Rename the flag?): No, keep --dry-run.\nContinue.",
        )
        self.assertEqual(
            [(q["status"], q["answer"]) for q in map(self.question, (self.q1, self.q2))], [("answered", "use port 9196"), ("answered", "No, keep --dry-run.")]
        )
        self.assertEqual(self.session(self.sid)["status"], "running")
        self.assertEqual(self.conn.execute("SELECT status FROM tasks WHERE id=20").fetchone()[0], "active")
        brief = self.brief.read_text()
        decisions = brief[brief.index("## Decisions already made by the user") : brief.index("## Plan")]  # the section's end
        self.assertRegex(
            decisions,
            r'- User \(earlier\): "ship it"\n- User \(\d{4}-\d\d-\d\d \d\d:\d\d\), Q%d "Which port\?": "use port 9196"\n'
            r'- User \([^)]+\), Q%d "Rename the flag\?": "No, keep --dry-run\."\n\n$' % (self.q1, self.q2),
        )
        self.assertIn(f"recorded Q{self.q1}, Q{self.q2}", self.output.getvalue())

    def test_a_working_session_is_not_interrupted_and_its_answer_waits_for_it_in_the_record(self):
        self.state.stop()
        with patch.object(self.z, "session_agent_state", return_value="working"):
            self.z.cmd_relay([f"Q{self.q1}", "use port 9196"])
            self.mock_prompt_worker.assert_not_called()
            q = self.question(self.q1)
            self.assertEqual((q["status"], q["answer"], q["delivered_at"]), ("answered", "use port 9196", None))  # for it to read
            self.assertIn('"Which port?": "use port 9196"', self.brief.read_text())
            self.assertIn(f"S{self.sid} is working, so it was not prompted with Q{self.q1}: it reads them with `hw-employee answers`", self.output.getvalue())
            self.z.cmd_relay([f"Q{self.q2}", "No.", "--redirect"])  # meant to interrupt: prompted at once
        self.state.start()
        self.mock_prompt_worker.assert_called_once()
        self.assertIsNotNone(self.question(self.q2)["delivered_at"])

    def test_an_answer_left_for_a_working_worker_is_prompted_by_the_watcher_once_it_is_idle(self):
        self.state.stop()
        with patch.object(self.z, "session_agent_state", return_value="working"):
            self.z.cmd_relay([f"Q{self.q1}", "use port 9196"])
        self.state.start()
        self.mock_prompt_worker.assert_not_called()
        self.assertIsNone(self.z.deliver_answers(self.conn, self.session(self.sid), 1, {}))
        ((agent, text),) = [c.args for c in self.mock_prompt_worker.call_args_list]
        self.assertEqual(agent, "build-t20")
        self.assertIn("use port 9196", text)
        self.assertIsNotNone(self.question(self.q1)["delivered_at"])

    def test_with_every_slot_taken_an_answer_is_held_and_given_when_a_slot_frees(self):
        with patch.object(self.z, "slot_free", return_value=False):
            self.z.cmd_relay([f"Q{self.q1}", "use port 9196", f"Q{self.q2}", "No."])
            self.mock_prompt_worker.assert_not_called()
            self.assertEqual(self.session(self.sid)["status"], "waiting_user")  # still not working: holds no slot
            self.assertEqual(
                [(self.question(q)["status"], self.question(q)["delivered_at"]) for q in (self.q1, self.q2)], [("answered", None), ("answered", None)]
            )
            self.assertIn(
                f"S{self.sid}: every slot is taken, so the answers to Q{self.q1}, Q{self.q2} are held; the watcher gives them when a slot frees",
                self.output.getvalue(),
            )
            self.assertIsNone(self.z.deliver_answers(self.conn, self.session(self.sid), 1, {}))  # the watcher holds them too
            self.mock_prompt_worker.assert_not_called()
        with patch.object(self.z, "slot_free", return_value=True):
            self.assertIsNone(self.z.deliver_answers(self.conn, self.session(self.sid), 2, {}))
        ((agent, text),) = [c.args for c in self.mock_prompt_worker.call_args_list]
        self.assertIn("use port 9196", text)
        self.assertEqual(self.session(self.sid)["status"], "running")

    def test_an_answer_recorded_by_q_answer_leaves_the_worker_waiting_until_the_watcher_gives_it(self):
        self.z.answer_question(self.conn, self.question(self.q1), "9196")
        self.z.answer_question(self.conn, self.question(self.q2), "No.")
        self.assertEqual(self.session(self.sid)["status"], "waiting_user")
        with patch.object(self.z, "slot_free", return_value=True):
            self.z.deliver_answers(self.conn, self.session(self.sid), 1, {})
        self.assertEqual(self.session(self.sid)["status"], "running")

    def test_an_answer_prompted_to_an_idle_worker_counts_as_given(self):
        self.z.cmd_relay([f"Q{self.q1}", "use port 9196"])
        self.assertIsNotNone(self.question(self.q1)["delivered_at"])
        self.assertEqual(self.z.hwlib.take_answers(self.conn, self.sid, "now"), [])  # nothing left for the watcher to send again

    def second_worker(self):
        """A second session with a question of its own (a copy of the first, in another pane); returns (session, question)."""
        row = dict(self.session(self.sid)) | {"id": None, "agent": "build-two", "pane_id": "pane-two"}
        other = self.conn.execute(f"INSERT INTO sessions({','.join(row)}) VALUES ({','.join('?' * len(row))})", list(row.values())).lastrowid
        q = self.z.add_question(self.conn, 20, other, "Which region?")
        self.conn.commit()
        return other, q

    def test_two_workers_are_both_checked_before_either_is_prompted(self):
        """With the second worker not promptable, the first had already received its answer and nothing was recorded."""
        other, q3 = self.second_worker()
        ts = "2026-10-27 09:00"
        self.conn.execute("INSERT INTO tasks(id,title,status,created_at,updated_at) VALUES (21,'Other','active',?,?)", (ts, ts))
        self.conn.execute("UPDATE sessions SET task_id=21 WHERE id=?", (other,))
        self.conn.execute("UPDATE questions SET task_id=21 WHERE id=?", (q3,))
        self.conn.commit()
        self.conn.execute("UPDATE sessions SET external=1 WHERE id=?", (other,))  # the user's own: never prompted
        self.conn.commit()
        self.dies(
            lambda: self.z.cmd_relay([f"Q{self.q1}", "use port 9196", f"Q{q3}", "eu"]),
            "is external",
            "Nothing was sent and nothing recorded.",
        )
        self.mock_prompt_worker.assert_not_called()
        self.assertEqual([self.question(q)["status"] for q in (self.q1, q3)], ["open", "open"])
        self.assertNotIn("9196", self.brief.read_text())
        self.conn.execute("UPDATE sessions SET external=0 WHERE id=?", (other,))
        self.conn.commit()
        self.state.stop()
        with patch.object(self.z, "session_agent_state", side_effect=lambda s: "working" if s["id"] == other else "idle"):
            self.z.cmd_relay([f"Q{self.q1}", "use port 9196", f"Q{q3}", "eu"])  # one idle, one working: only the idle one is prompted
        self.state.start()
        self.assertEqual([c.args[0] for c in self.mock_prompt_worker.call_args_list], ["build-t20"])
        self.assertEqual(
            [(self.question(q)["status"], self.question(q)["delivered_at"] is None) for q in (self.q1, q3)], [("answered", False), ("answered", True)]
        )

    def gone(self, spawned=(0, '{"task": "T20", "session": "S9", "agent": "plan-t20"}\n')):
        """A plan session of the task whose agent is gone, with a question; relay's `bin/hw` children are faked, the
        spawn answering `spawned`. Returns (session, question, the children's arguments)."""
        self.conn.execute("UPDATE sessions SET status='closed' WHERE id=?", (self.sid,))  # one writer per worktree
        self.conn.commit()
        sid = self.spawn("plan")
        qid = self.z.add_question(self.conn, 20, sid, "Which copy?")
        self.conn.commit()
        self.mock_prompt_worker.reset_mock()  # its first prompt
        calls = []
        cli = lambda args: calls.append(args) or ((0, "closed") if args[0] == "close" else spawned)  # noqa: E731
        for name, kwargs in (("hw_cli", {"side_effect": cli}), ("session_agent_state", {"side_effect": lambda s: "gone" if s["id"] == sid else "idle"})):
            self.enterContext(patch.object(self.z, name, **kwargs))
        return sid, qid, calls

    def test_an_answer_to_a_gone_agent_is_recorded_and_a_fresh_session_of_its_hat_takes_it(self):
        sid, qid, calls = self.gone()
        s = self.session(sid)
        self.z.cmd_relay([f"Q{qid}", "the short one"])
        self.mock_prompt_worker.assert_not_called()
        self.assertEqual((self.question(qid)["status"], self.question(qid)["answer"]), ("answered", "the short one"))
        self.assertIn(f'Q{qid} "Which copy?": "the short one"', self.brief.read_text())
        self.assertEqual(
            calls,
            [
                ["close", f"S{sid}", "keep-worktree"],
                ["spawn", "20", f"repo={s['repo']}", f"base={s['base']}", f"branch={s['branch']}", f"brief={s['brief']}", "hat=plan", "runtime=claude"],
            ],
        )
        self.assertIn(
            f"S{sid} had no live agent: closed it, keeping its worktree, and started S9 (plan) on T20, which reads "
            f"the answer with `hw-employee answers --task`",
            self.output.getvalue(),
        )

    def test_a_fresh_session_that_does_not_start_is_named_with_its_spawn_line(self):
        sid, qid, calls = self.gone(spawned=(75, "hw: queued: 3 of 3 sessions are open"))
        s = self.session(sid)
        self.z.cmd_relay([f"Q{qid}", "the short one"])
        self.assertEqual(self.question(qid)["answer"], "the short one")
        self.assertIn('"the short one"', self.brief.read_text())
        self.assertIn(
            f"S{sid} had no live agent: closed it, keeping its worktree; its fresh plan session did not start: it "
            f"waits for a slot (queued) (bin/hw spawn 20 repo={s['repo']} base={s['base']} branch={s['branch']} "
            f"brief={s['brief']} hat=plan runtime=claude)",
            self.output.getvalue(),
        )

    def test_a_prompt_that_fails_for_the_second_worker_leaves_the_first_recorded_and_not_prompted_again(self):
        other, q3 = self.second_worker()
        self.mock_prompt_worker.side_effect = lambda agent, text: (agent != "build-two", "agent_prompt_stalled")
        self.dies(
            lambda: self.z.cmd_relay([f"Q{self.q1}", "use port 9196", f"Q{q3}", "eu"]),
            f"prompt to S{other} failed: agent_prompt_stalled",
            f"recorded before this failure: Q{self.q1}. Not sent and not recorded: Q{q3}.",
        )  # what to run again
        self.assertEqual([(self.question(q)["status"], self.question(q)["answer"]) for q in (self.q1, q3)], [("answered", "use port 9196"), ("open", None)])
        self.assertIn('"Which port?": "use port 9196"', self.brief.read_text())
        self.mock_prompt_worker.side_effect = None
        self.mock_prompt_worker.reset_mock()
        self.z.cmd_relay([f"Q{q3}", "eu"])  # the rest, again: the first worker hears nothing twice
        self.assertEqual([c.args[0] for c in self.mock_prompt_worker.call_args_list], ["build-two"])
        self.assertEqual(self.question(q3)["answer"], "eu")

    def test_an_answer_of_several_lines_stays_one_item_in_the_brief(self):
        self.z.cmd_relay([f"Q{self.q1}", "use port 9196\n\nand keep 9000 as a fallback"])
        self.assertEqual(self.question(self.q1)["answer"], "use port 9196\n\nand keep 9000 as a fallback")  # the record is verbatim
        self.assertIn('"Which port?": "use port 9196 and keep 9000 as a fallback"\n\n## Plan', self.brief.read_text())

    def test_a_prompt_that_fails_leaves_the_question_open(self):
        self.mock_prompt_worker.return_value = (False, "agent_prompt_stalled")
        self.dies(lambda: self.z.cmd_relay([f"Q{self.q1}", "use port 9196"]), "failed: agent_prompt_stalled")
        self.assertEqual(self.question(self.q1)["status"], "open")
        self.assertNotIn("9196", self.brief.read_text())

    def test_a_question_no_session_asked_is_only_recorded_and_bad_input_changes_nothing(self):
        own = self.z.add_question(self.conn, None, None, "Herdwright's own question")
        self.conn.commit()
        self.z.cmd_relay([f"Q{own}", "yes"])
        self.assertEqual(self.question(own)["answer"], "yes")
        self.mock_prompt_worker.assert_not_called()
        self.dies(lambda: self.z.cmd_relay([f"Q{self.q1}"]), "one quoted answer after each question id")
        self.dies(lambda: self.z.cmd_relay([f"Q{self.q1}", "a", "Q999", "b"]), "no question Q999")
        self.dies(lambda: self.z.cmd_relay([f"Q{self.q1}", "  "]), f"no answer given for Q{self.q1}")
        self.assertEqual(self.question(self.q1)["status"], "open")
        self.mock_prompt_worker.assert_not_called()

    def test_herdwrights_own_answer_is_noted_and_sent_as_herdwrights(self):
        self.z.cmd_relay([f"Q{self.q1}", "use port 9196", "--herdwright"])
        ((agent, text),) = [c.args for c in self.mock_prompt_worker.call_args_list]
        self.assertEqual(text, f"Answer from Herdwright to your question Q{self.q1} (Which port?): use port 9196\nContinue.")
        self.assertEqual(self.question(self.q1)["answered_by"], "herdwright")
        brief = self.brief.read_text()
        users = brief[brief.index("## Decisions already made by the user") : brief.index("## Plan")]
        self.assertNotIn("9196", users)
        self.assertRegex(
            brief,
            r'\n## Decisions Herdwright made\n- Herdwright \(\d{4}-\d\d-\d\d \d\d:\d\d\), Q%d "Which port\?": '
            r'"use port 9196"\n$' % self.q1,
        )

    def test_q_answer_marks_herdwrights_own_answer(self):
        self.z.cmd_q(["answer", f"Q{self.q1}", "--herdwright", "use port 9196"])
        q = self.question(self.q1)
        self.assertEqual((q["answer"], q["answered_by"]), ("use port 9196", "herdwright"))
        self.z.cmd_q(["answer", f"Q{self.q2}", "No."])
        self.assertIsNone(self.question(self.q2)["answered_by"])  # the user's
        with patch.object(self.z, "slot_free", return_value=True):
            self.z.deliver_answers(self.conn, self.session(self.sid), 1, {})
        ((agent, text),) = [c.args for c in self.mock_prompt_worker.call_args_list]
        self.assertEqual(
            text,
            f"Answer from Herdwright to your question Q{self.q1} (Which port?): use port 9196\n"
            f"Answer from the user to your question Q{self.q2} (Rename the flag?): No.\nContinue.",
        )

    def test_an_external_sessions_question_is_still_refused(self):
        self.conn.execute("UPDATE sessions SET external=1 WHERE id=?", (self.sid,))
        self.conn.commit()
        for state in ("idle", "gone"):
            with patch.object(self.z, "session_agent_state", return_value=state):
                self.dies(lambda: self.z.cmd_relay([f"Q{self.q1}", "use port 9196"]), f"S{self.sid} is external", "Nothing was sent and nothing recorded.")
        self.mock_prompt_worker.assert_not_called()
        self.assertEqual(self.question(self.q1)["status"], "open")
        self.assertNotIn("9196", self.brief.read_text())
        self.assertEqual(self.session(self.sid)["status"], "waiting_user")

    def test_a_brief_without_the_section_gets_one(self):
        self.brief.write_text("# Brief\n\n## Plan\n- one\n")
        self.z.cmd_relay([f"Q{self.q2}", "yes"])
        self.assertRegex(
            self.brief.read_text(), r'## Plan\n- one\n\n## Decisions already made by the user\n- User \([^)]+\), Q%d "Rename the flag\?": "yes"\n$' % self.q2
        )


if __name__ == "__main__":
    unittest.main()
