"""A Claude Code worker and the target repo's own instructions: the startup dialogs spawn answers, the precedence the
worker rules state, the coordinator manual that a worker in this repo cannot follow, and the launch that lets Claude
Code pick up the repo's `CLAUDE.md`, `.claude/rules`, `.claude/skills` and `.claude/settings.json` by itself.
herdr is stubbed (test_hw_assign.AssignCase); the dialog texts are the ones Claude Code v2.1.322 shows."""

import json
import re
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import _load
from test_hw_assign import HOME, AssignCase
import hwclaude

TRUST_SCREEN = " Accessing workspace:\n ❯ No, exit\n   Yes, I trust this folder\n Enter to confirm · Esc to cancel"
IMPORT_SCREEN = (
    "  Allow external CLAUDE.md file imports?\n  External imports:\n    /elsewhere/AGENTS.md\n"
    "  ❯ No, disable external imports\n    Yes, allow external imports\n Enter to confirm · Esc to cancel"
)
ADD_DIR_SCREEN = (
    " Adding a new directory:\n\n /elsewhere/profile\n\n This session hasn't worked here before. Is this a directory "
    "you created or one you trust?\n ❯ No, exit\n   Yes, add it\n Enter to confirm · Esc to cancel"
)
READY_SCREEN = "❯ \n  ⏵⏵ auto mode on"
MANUAL = HOME / "manual.md"  # the coordinator's; AGENTS.md is the repo file every agent reads


class StartupDialogTests(AssignCase):
    def spawn_through(self, *screens):
        """Spawn against a fake CLI that shows `screens` in order before its prompt; each key press closes the one on
        screen. Returns the keys spawn sent, one list per press."""
        screens, keys = [*screens, READY_SCREEN], []
        blocked, stubbed_run = len(screens) > 1, self.mock_run.side_effect

        def run(cmd, check=True, cwd=None):
            done = stubbed_run(cmd, check=check, cwd=cwd)  # records herdr calls; git stays real
            if cmd[:3] == ["herdr", "agent", "start"] and blocked:
                return subprocess.CompletedProcess(cmd, 1, "", '{"error":{"code":"agent_not_ready"}}')
            if cmd[:3] == ["herdr", "agent", "read"]:
                return subprocess.CompletedProcess(cmd, 0, screens[0], "")
            if cmd[:3] == ["herdr", "agent", "send-keys"]:
                keys.append(cmd[4:])
                screens.pop(0)
            return done

        def herdr_json(args):
            if args[:2] == ["agent", "get"]:
                return {"result": {"agent": {"agent_status": "idle" if screens[0] == READY_SCREEN else "blocked"}}}
            return {"result": {"workspace": {"workspace_id": "w1"}, "root_pane": {"pane_id": "p1"}}}

        self.mock_run.side_effect = run
        self.mock_herdr_json.side_effect = herdr_json
        self.sid = self.spawn("build")
        return keys

    def test_no_dialog_sends_no_keys(self):
        self.assertEqual(self.spawn_through(), [])
        self.assertNotIn("startup dialog", self.output.getvalue())
        self.assertIn(["herdr", "agent", "read"], [c[:3] for c in self.herdr_calls])  # idle alone is not ready: the screen is read
        self.mock_prompt_worker.assert_called_once()

    def idle_with(self, *screens):
        """herdr reports the agent started and idle the whole time, whatever `screens` show in order before the prompt
        (the gap a review named: idle between two dialogs). Returns the keys sent, one list per press."""
        screens, keys = [*screens, READY_SCREEN], []
        stubbed_run = self.mock_run.side_effect

        def run(cmd, check=True, cwd=None):
            if cmd[:3] == ["herdr", "agent", "read"]:
                return subprocess.CompletedProcess(cmd, 0, screens[0], "")
            if cmd[:3] == ["herdr", "agent", "send-keys"]:
                keys.append(cmd[4:])
                screens.pop(0)
            return stubbed_run(cmd, check=check, cwd=cwd)

        self.mock_run.side_effect = run
        self.mock_prompt_worker.side_effect = lambda agent, text: self.assertEqual(screens, [READY_SCREEN]) or (True, "")
        return keys

    def test_idle_with_a_dialog_on_screen_is_not_ready_the_dialog_is_answered_before_the_brief(self):
        keys = self.idle_with(IMPORT_SCREEN)
        self.spawn("build")
        self.assertEqual(keys, [["enter"]])
        self.assertIn("startup dialog: external CLAUDE.md imports: declined", self.output.getvalue())
        self.mock_prompt_worker.assert_called_once()  # typed only once the prompt, not the dialog, was on screen

    def test_idle_between_two_dialogs_answers_both_before_the_brief(self):
        keys = self.idle_with(TRUST_SCREEN, IMPORT_SCREEN)
        self.spawn("build")
        self.assertEqual(keys, [["down", "enter"], ["enter"]])
        self.mock_prompt_worker.assert_called_once()

    def test_idle_with_a_dialog_that_never_closes_gets_no_brief(self):
        keys = self.idle_with(IMPORT_SCREEN, IMPORT_SCREEN, IMPORT_SCREEN)  # the same dialog is still there after the answer
        with patch.object(self.z.time, "monotonic", side_effect=iter(range(0, 10000, 10)).__next__), self.assertRaises(SystemExit):
            self.spawn("build")
        self.assertEqual(keys, [["enter"]])  # answered once, never pressed again
        self.assertIn("agent start did not report ready", self.output.getvalue())
        self.mock_prompt_worker.assert_not_called()

    def test_folder_trust_is_accepted(self):
        self.assertEqual(self.spawn_through(TRUST_SCREEN), [["down", "enter"]])
        self.assertIn("startup dialog: folder trust: accepted", self.output.getvalue())

    def test_a_profile_folder_outside_herdwrights_home_is_accepted(self):
        """A real worker on a throwaway profile stopped at Claude Code's question about the folder --add-dir names."""
        self.assertEqual(self.spawn_through(TRUST_SCREEN, ADD_DIR_SCREEN), [["down", "enter"], ["down", "enter"]])
        self.assertIn("startup dialog: profile folder: accepted", self.output.getvalue())
        self.mock_prompt_worker.assert_called_once()

    def test_external_imports_are_declined_and_reported(self):
        self.assertEqual(self.spawn_through(IMPORT_SCREEN), [["enter"]])  # "No, disable external imports" is preselected
        self.assertIn(
            "startup dialog: external CLAUDE.md imports: declined: instructions imported from outside the worktree are not loaded", self.output.getvalue()
        )
        self.assertEqual(self.session(self.sid)["status"], "running")
        self.mock_prompt_worker.assert_called_once()  # the brief was handed over

    def test_both_dialogs_in_a_row_are_answered(self):
        self.assertEqual(self.spawn_through(TRUST_SCREEN, IMPORT_SCREEN), [["down", "enter"], ["enter"]])
        out = self.output.getvalue()
        self.assertLess(out.index("startup dialog: folder trust"), out.index("startup dialog: external CLAUDE.md imports"))

    def test_a_dialog_that_stays_on_screen_is_answered_once(self):
        keys = []

        def run(cmd, check=True, cwd=None):
            if cmd[:3] == ["herdr", "agent", "send-keys"]:
                keys.append(cmd[4:])
            return subprocess.CompletedProcess(cmd, 0, IMPORT_SCREEN, "")

        self.mock_run.side_effect = run
        self.mock_herdr_json.side_effect = lambda args: {"result": {"agent": {"agent_status": "blocked"}}}
        with patch.object(self.z.time, "monotonic", side_effect=iter(range(0, 10000, 10)).__next__):  # 10 s a look
            self.assertEqual(self.z.answer_start_dialogs("build-t20", started=False, seconds=60), ([hwclaude.DIALOGS[1]], False))
        self.assertEqual(keys, [["enter"]])

    def test_a_typed_agents_dialogs_are_read_with_its_own_adapter(self):
        dialog = SimpleNamespace(name="other question", text="Proceed with the other agent?", keys=["y"], note="yes")
        other = SimpleNamespace(KEY="other", START_TIMEOUT_MS=1000, DIALOGS=[dialog], SCREEN={"input_footer": "other>"})
        keys = self.idle_with(dialog.text)
        r, dialogs, failure = self.z.start_typed_agent(other, "build-t20", "p1", ["other"])
        self.assertEqual((dialogs, keys, failure), ([dialog], [["y"]], ""))

    def test_an_unknown_dialog_is_left_blocked_for_hw(self):
        with self.assertRaises(SystemExit):
            self.spawn_through(" Some new dialog\n ❯ Yes\n   No")
        self.assertIn("agent start did not report ready", self.output.getvalue())
        self.assertNotIn(["herdr", "agent", "send-keys"], [c[:3] for c in self.herdr_calls])
        self.mock_prompt_worker.assert_not_called()


class PrecedenceTests(AssignCase):
    def test_worker_rules_state_which_rules_win(self):
        kit, _ = self.z.hat_kit("build", 7, "build-t20", self.worktree)
        rules = " ".join(kit["rules"].read_text().split())
        section = rules[rules.index("## The repository's own instructions") : rules.index("## The no-assumption rule")]
        self.assertIn("They apply to you: read them and use them", section)
        for name in ("`CLAUDE.md`", "`.claude/rules`", "`.claude/skills`"):
            self.assertIn(name, section)
        self.assertIn("these rules win, and you report the conflict to Herdwright", section)
        enforced = section[section.index("these rules win") : section.index("Nothing else is overridden")]
        self.assertEqual(enforced.count(" - "), 4)
        for point in ("the commit format guard", "no outward posting without the user's approval", "QA before a PR", "your hat's deny rules"):
            self.assertIn(f" - {point}", enforced)
        self.assertIn("Nothing else is overridden: on every other point the repository's instructions stand.", section)


class ToolInsideItselfTests(AssignCase):
    def test_start_refuses_a_worker_before_touching_the_lock(self):
        with patch.dict(os.environ, {"HW_SESSION": "S7"}), patch.object(self.z, "cmd_lock") as lock, self.assertRaises(SystemExit) as e:
            self.z.cmd_start(["--take-over"])
        self.assertEqual(e.exception.code, 1)
        lock.assert_not_called()
        self.assertIn("this is worker session S7, not Herdwright", self.output.getvalue())

    def test_the_real_command_refuses_with_the_environment_spawn_gives_a_worker(self):
        _, env = self.z.hat_kit("build", 7, "build-t20", self.worktree)
        self.assertIn("HW_SESSION=S7", env)
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "profile.md").write_text("# throwaway\n")
            worker = {**os.environ, **dict(e.split("=", 1) for e in env), "HW_PROFILE_DIR": tmp}
            for args in (["start"], ["start", "--take-over"]):
                r = subprocess.run([sys.executable, str(HOME / "bin" / "hw"), *args], env=worker, capture_output=True, text=True, timeout=30)
                self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
                self.assertIn("not Herdwright", r.stderr)
            self.assertEqual([p.name for p in Path(tmp).rglob("*") if p.is_file()], ["profile.md"])  # no lock, no DB

    def test_the_manual_lives_in_its_own_file_and_agents_md_does_not_hold_it(self):
        self.assertTrue(MANUAL.read_text().startswith("# Herdwright — operating manual\n"))
        self.assertNotIn("You are a personal assistant", (HOME / "AGENTS.md").read_text())

    def test_directive_4_says_one_line_after_a_wake_and_the_user_asks_for_the_next(self):
        """T434, T525: the sentence of the approved plan, word for word."""
        self.assertIn(
            "After a wake, one line per new item or finished task, nothing else; asked what needs them, bring the next (`relay`).",
            " ".join(MANUAL.read_text().split()),
        )

    def test_agents_md_is_under_two_thousand_tokens(self):
        """The repo file maintain-context owns, held to that skill's budget (tokens estimated as characters / 4)."""
        self.assertLess(len((HOME / "AGENTS.md").read_text()) / 4, 2000)

    def test_no_shipped_file_calls_agents_md_the_manual(self):
        shipped = [
            HOME / "README.md",
            HOME / "docs" / "reference.md",
            HOME / "bin" / "hw",
            HOME / "ai-workspace" / "context" / "README.md",
            *(HOME / ".claude" / "skills").glob("*/SKILL.md"),
            *(HOME / "templates").rglob("*.md"),
            *(p for p in (HOME / "profile.template").rglob("*") if p.is_file()),
        ]
        pattern = re.compile(r"manual[^.\n]{0,40}AGENTS\.md|AGENTS\.md[^.\n]{0,40}manual", re.I)
        found = [f"{p.relative_to(HOME)}: {m.group(0)}" for p in shipped for m in pattern.finditer(" ".join(p.read_text().split()))]
        self.assertEqual(found, [])

    def test_the_manual_says_who_it_is_for_before_it_says_who_you_are_and_takes_your_name_from_the_profile(self):
        manual = MANUAL.read_text()
        you_are = manual.index("You are a personal assistant")
        self.assertLess(manual.index("If `HW_SESSION` is set"), you_are)
        self.assertLess(manual.index("nothing below applies to you"), you_are)
        self.assertIn('Your name is the one in the\nprofile: `bin/hw start` prints it ("Herdwright" when none is set)', manual)

    def test_a_worker_that_waits_on_its_own_run_ends_with_hw_waiting_not_a_question(self):
        """Waiting workers ended their turns with an HW:QUESTION that asked nothing and woke the coordinator."""
        rules = " ".join((HOME / "templates" / "worker-rules.md").read_text().split())
        self.assertIn("`HW:WAITING`: `… report waiting '<what you wait on, in one line>'`", rules)
        self.assertNotIn("end your turn with HW:QUESTION saying what you're waiting for", rules)

    def test_one_manual_serves_both_runtimes(self):
        # The manual reaches the coordinator from Herdwright itself (Claude Code: the SessionStart hook; OpenCode: the
        # coordinator's instructions), not from CLAUDE.md or AGENTS.md, which every agent in the repo reads
        # (test_hw_coordinator proves the delivery, tests/smoke_opencode.py and a Claude Code run the loading itself)
        self.assertEqual((HOME / "CLAUDE.md").read_text(), "@AGENTS.md\n")
        # The runtime differences live in the reference, and `bin/hw start` prints what this runtime needs (T424:
        # the always-loaded word budget had no room for them)
        manual = MANUAL.read_text()
        self.assertIn('`docs/reference.md` ("On Claude Code", "On OpenCode")', manual)
        reference = (HOME / "docs" / "reference.md").read_text()
        for heading in ("## On Claude Code", "## On OpenCode"):
            self.assertIn(heading, reference)
        for runtime_only in ("Stop hook", "run_in_background", "PreToolUse", "bin/hw coordinator", "claude.json", "opencode.json"):
            self.assertNotIn(runtime_only, manual, "runtime-specific text belongs in docs/reference.md")
        self.assertIn("Skills in `.claude/skills/` (both runtimes load them from there)", manual)

    def test_the_manual_and_the_skills_run_a_task_in_four_steps_and_say_when_it_is_small(self):
        manual = " ".join(MANUAL.read_text().split())
        for part in (
            "A task runs four steps: **plan** (a session that writes the plan and no code), **build**, then **qa** "
            "(verifying like a user from outside the system) and **review** together; both clean before a merge.",
            "I read its plan against the brief (`bin/hw plan check <T>`: every requirement has a test, the behaviour "
            "to protect is listed) and record it with `bin/hw plan check <T> ok`, or send it back; the build starts only then.",
            "Under plan approval, a plan I mark `open=<Product|Design|Business>` or with an open question or follow-ups I show them, then record their words: `bin/hw plan approve`.",
            "A **small** task (one repo, no decision left open in the brief, about an hour of work or less) skips the plan "
            "session: I mark it at intake (`task add … size=small`), tell the user, and its build writes the plan itself; "
            "they can overrule me (`task set <T> size=normal|small`).",
            "A choice for one step (plan, build, qa, review) or me (coordinator) takes `--step <step>`; mine holds "
            "from my next start, which I tell the user. Plan approval: `--plan-approval on|off`.",
        ):
            self.assertIn(part, manual)
        intake = " ".join((HOME / ".claude" / "skills" / "new-task" / "SKILL.md").read_text().split())
        self.assertIn("gets `size=small`: say so to the user, who can overrule it.", intake)
        self.assertIn("brief=profile/briefs/T<id>-<repo>.md hat=plan`", intake)
        self.assertIn("then spawn `hat=build`. The watcher starts `hat=qa` and `hat=review` after a finished build;", intake)
        check = " ".join((HOME / ".claude" / "skills" / "check-workers" / "SKILL.md").read_text().split())
        self.assertIn("`Plan written` (a plan session's `HW:DONE`) → `bin/hw plan check T<id>`", check)
        rules = " ".join((HOME / "templates" / "worker-rules.md").read_text().split())
        self.assertIn(
            "A task runs in four steps, each a session with its own hat: plan, build, qa (verifying like a user from outside the system) and review.", rules
        )
        self.assertIn("the build follows it from its first unticked step and never redoes a ticked one", rules)

    def test_a_worker_that_still_waits_is_told_to_end_its_turn_with_the_same_question_word_for_word(self):
        """A turn must end with a report, so a worker still waiting asked again in new words."""
        rules = " ".join((HOME / "templates" / "worker-rules.md").read_text().split())
        self.assertIn(
            "If a later turn ends while you still wait for that answer, report the same question again, word for word: "
            "it is then known as the question already asked, and the user is not asked twice. Other words make "
            "a new question.",
            rules,
        )

    def test_the_manual_and_onboarding_leave_model_effort_and_sessions_to_the_user_and_name_the_command(self):
        manual = " ".join(MANUAL.read_text().split())
        for part in (
            "Herdwright ships no model or effort; I never pick one.",
            "I run `bin/hw configure --model <m> --effort <e> --max-sessions <n>` with their values",
            "`--clear <key>` drops a choice) and tell them its output. It holds for every later spawn.",
        ):
            self.assertIn(part, manual)
        reference = " ".join((HOME / "docs" / "reference.md").read_text().split())  # the runtime differences (T424)
        for part in ("so it runs on the default of your own Claude Code settings", "the first `bin/hw coordinator` asks once which model and variant to use"):
            self.assertIn(part, reference)
        onboarding = " ".join((HOME / ".claude" / "skills" / "onboarding" / "SKILL.md").read_text().split())
        for part in (
            "Model and effort: do not ask and do not choose.",
            "`bin/hw-setup --runtime claude|opencode`",
            "`cp -Rn profile.template/. profile/`",
            "only for what the user asked for",
        ):
            self.assertIn(part, onboarding)
        self.assertNotIn("cp -R profile.template profile", onboarding)  # it would overwrite what setup stored

    def test_onboardings_claude_code_check_runs_outside_herdwrights_folder_and_the_guard_lets_it(self):
        text = (HOME / ".claude" / "skills" / "onboarding" / "SKILL.md").read_text()
        commands = re.findall(r"`([^`]*claude -p [^`]*)`", text)
        self.assertEqual(len(commands), 1, commands)
        with tempfile.TemporaryDirectory() as tmp:
            fake = Path(tmp) / "claude"
            fake.write_text("#!/bin/sh\npwd -P\n")  # where the check's session would start, and so which manual it reads
            fake.chmod(0o755)
            r = subprocess.run(["sh", "-c", commands[0]], cwd=HOME, capture_output=True, text=True, env={**os.environ, "PATH": f"{tmp}:{os.environ['PATH']}"})
        where = Path(r.stdout.strip())
        self.assertEqual(r.returncode, 0, r.stderr)
        for folder in (where, *where.parents):
            self.assertFalse(
                {"AGENTS.md", "CLAUDE.md"} & {p.name for p in folder.iterdir()} if folder.is_dir() else set(),
                f"the check starts in {where}, under {folder}, which holds a manual",
            )
        pretool = _load.load("hw-pretool")
        self.assertIsNone(
            pretool.decide({"tool_name": "Bash", "tool_input": {"command": commands[0]}, "cwd": str(HOME), "session_id": "me"}, holder="me", protected=[])
        )  # the coordinator may run it

    def flat(self, path):
        return " ".join((HOME / path).read_text().split())

    def test_new_task_names_a_branch_after_the_repos_own_when_no_format_is_set(self):
        text = self.flat(".claude/skills/new-task/SKILL.md")
        for part in (
            "When `profile/rules.md` gives no branch format of the user's own, name the branch the way the repo's recent branches are named",
            "`git -C <path> branch -a --sort=-committerdate`",
            "with nothing to copy, the fallback in `profile/rules.md`",
        ):
            self.assertIn(part, text)

    def test_new_task_records_an_unknown_repo_with_repo_add(self):
        text = self.flat(".claude/skills/new-task/SKILL.md")
        self.assertIn(
            "A repo not in `profile/config/projects.json`: ask the user for its path and base branch only, then "
            "`bin/hw repo add <name> path=<path> base=<branch>`",
            text,
        )

    def test_new_task_asks_a_repos_recipe_once(self):
        text = self.flat(".claude/skills/new-task/SKILL.md")
        for part in (
            "A repo whose entry has no `setup` key: ask once what a new worktree needs before it runs",
            "offering a draft from the repo's knowledge file and README",
            "`bin/hw repo setup <name> \"<command>\"` or `bin/hw repo setup <name> none`",
            "First run and onboarding never ask it",
        ):
            self.assertIn(part, text)

    def test_onboarding_ends_setup_pending_and_new_task_checks_a_needed_account(self):
        onboarding = self.flat(".claude/skills/onboarding/SKILL.md")
        self.assertIn("`bin/hw setup-done`", onboarding[onboarding.index("6. **Wrap up.**") :])
        self.assertIn(
            "When `setup_pending` is set in `profile/config/settings.json`, check the one account the task needs "
            "before the spawn (e.g. `gh auth status` before a task that raises a PR) as onboarding step 4 does, "
            "and record it in `profile.md`",
            self.flat(".claude/skills/new-task/SKILL.md"),
        )

    def test_onboarding_runs_on_request_not_on_a_missing_profile(self):
        description = (HOME / ".claude" / "skills" / "onboarding" / "SKILL.md").read_text().split("\n---", 1)[0]
        self.assertNotIn("profile.md doesn't exist", description)
        self.assertIn("Use when the user asks to set up their profile", description)
        manual = self.flat("manual.md")
        self.assertNotIn("when the user is new (run the `onboarding` skill", manual)
        self.assertIn("It flags a first run (ask a name, then `bin/hw first-run <name>`; `onboarding` only on request)", manual)

    def test_the_manual_gives_one_command_per_ordered_routine(self):
        manual = MANUAL.read_text()
        start = manual[manual.index("**At the start of every session**") : manual.index("## One active Herdwright per profile")]
        self.assertIn("`bin/hw start` comes first: do what it prints, nothing before it", start)
        self.assertNotRegex(start, r"(?m)^\d+\. ")  # no numbered steps for the model to keep in order
        self.assertIn('`bin/hw relay Q<id> "<the user\'s answer, verbatim>"`', manual)


class LaunchTests(AssignCase):
    # Flags that would stop Claude Code loading the repo's own files or change where it starts.
    ISOLATING = {"--bare", "--safe-mode", "--setting-sources", "--system-prompt", "--system-prompt-file", "--cwd"}

    def test_the_worker_starts_in_the_worktree_with_the_repo_files_left_to_claude_code(self):
        self.spawn("build")
        create = next(c for c in self.herdr_calls if c[:3] == ["herdr", "workspace", "create"])
        self.assertEqual(create[create.index("--cwd") + 1], str(self.worktree))
        start = next(c for c in self.herdr_calls if c[:3] == ["herdr", "agent", "start"])
        self.assertEqual(start[start.index("--kind") + 1], "claude")
        self.assertEqual(start[start.index("--pane") + 1], "p1")  # the pane that was opened in the worktree
        cli = start[start.index("--") + 1 :]
        self.assertEqual(self.ISOLATING & set(cli), set())
        self.assertEqual([cli[i + 1] for i, a in enumerate(cli) if a == "--add-dir"], [str(self.profile)])
        self.assertIn("--append-system-prompt-file", cli)  # the worker rules are added to the prompt, not put in its place

    def test_the_per_session_settings_only_add_the_deny_list_hooks_and_compaction(self):
        kit, _ = self.z.hat_kit("build", 7, "build-t20", self.worktree)
        cli = hwclaude.launch("build-t20", None, None, kit)
        settings = json.loads(Path(cli[cli.index("--settings") + 1]).read_text())
        self.assertEqual(sorted(settings), ["autoCompactEnabled", "autoCompactWindow", "hooks", "permissions"])
        self.assertEqual(sorted(settings["permissions"]), ["deny"])  # no allow list, no mode: the repo's own stay
        self.assertEqual(sorted(settings["hooks"]), ["PreToolUse", "SessionStart", "Stop"])
        self.assertFalse(str(kit["claude_settings"]).startswith(str(self.worktree)))  # the repo's .claude/ is untouched
        self.assertEqual(list(self.worktree.glob(".claude/*")), [])


if __name__ == "__main__":
    unittest.main()
