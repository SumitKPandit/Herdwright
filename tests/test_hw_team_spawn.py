"""Team mode at spawn (T483): a session started for a teammate is hers (name, model, effort, voice card, the record), and
with no team a spawn is exactly what it was. herdr and the host load check are stubbed as in test_hw_assign."""

import json
import unittest
from pathlib import Path
from unittest.mock import patch

import _load  # noqa: F401  (puts bin/lib on sys.path)

import hwchat
import hwconductor
import hwteam
from test_hw_assign import AssignCase, FakeOpenCodeServer
from test_hw_team import TeamCase

WORDS = 7  # words in each memory line the tests write: `entry-NNN` and six more


class SpawnWithoutATeamTests(AssignCase):
    """Existing behaviour to protect (plan T483): with team mode off, a spawn is what it was before teammates existed."""

    def test_the_rules_file_of_a_worker_is_unchanged(self):
        self.spawn("build")
        rules = (self.profile / ".cache" / "hats" / "build-t20-rules.md").read_text()
        self.assertEqual(rules, self.z.worker_rules_text("build") + "\n\n" + self.z.emp.hat_charter("build"))

    def test_a_spawn_with_team_mode_off_is_as_before(self):
        sid = self.spawn("build")
        s = self.session(sid)
        self.assertEqual((s["agent"], s["model"], s["effort"], s["hat"], s["status"]), ("build-t20", "claude-opus-5-5", "high", "build", "running"))
        self.assertIsNone(dict(s).get("teammate"))
        text = self.conn.execute("SELECT text FROM events WHERE task_id=20 AND kind='spawn'").fetchone()["text"]
        self.assertEqual(
            text, f"S{sid} build-t20 on api {self.branch} ← main ({self.worktree}); model claude-opus-5-5 effort high (claude.json); wearing build"
        )
        printed = json.loads(self.output.getvalue().strip().splitlines()[-1])
        self.assertEqual(sorted(printed), ["agent", "effort", "model", "model_choice", "pane", "prompt_ok", "session", "task", "workspace", "worktree"])

    def test_a_spawn_makes_nothing_in_the_team_folder(self):
        team = self.profile / "team"
        team.mkdir()
        (team / "ben.md").write_text("---\nname: Ben\ncolour: amber\nseniority: mid\nroles: all\nskills: \nstatus: active\n---\nYou are brisk.\n")
        before = sorted(p.relative_to(team) for p in team.rglob("*"))
        self.spawn("build")
        self.assertEqual(sorted(p.relative_to(team) for p in team.rglob("*")), before)  # a hand-made file with no folder stays so

    def test_the_handle_of_a_worker_is_still_hat_and_task(self):
        first = self.spawn("build")
        self.assertEqual(self.session(first)["agent"], "build-t20")
        self.conn.execute("UPDATE sessions SET status='finished' WHERE id=?", (first,))
        self.conn.commit()
        second = self.spawn("build")  # an earlier one of the name is open (finished, not closed): suffixed with its id
        self.assertEqual(self.session(second)["agent"], f"build-t20-{second}")


class SpawnForATeammateTests(TeamCase):
    def rules(self, agent):
        return (self.profile / ".cache" / "hats" / f"{agent}-rules.md").read_text()

    def test_each_step_is_picked_when_it_is_spawned(self):
        self.teammate("maya", roles="build")
        self.teammate("ben", roles="review")
        self.open_session("ben", 21, "review")  # ben is busy while the build is picked
        build = self.spawn("build")
        self.assertEqual(self.session(build)["teammate"], "maya")
        self.assertNotIn("ben", self.conn.execute("SELECT text FROM events WHERE kind='spawn' AND task_id=20").fetchone()["text"])
        self.finish(build)
        self.conn.execute("UPDATE sessions SET status='closed' WHERE teammate='ben'")  # free now
        self.conn.commit()
        review = self.session(self.spawn("review"))
        self.assertEqual((review["teammate"], review["agent"]), ("ben", "ben-review-t20"))  # nothing was reserved at the start

    def test_a_session_uses_her_name_model_and_effort_and_records_her(self):
        self.teammate("maya", model="claude-sonnet-5-5", effort="low")
        sid = self.spawn("build")
        s = self.session(sid)
        self.assertEqual((s["teammate"], s["agent"], s["model"], s["effort"], s["hat"]), ("maya", "maya-build-t20", "claude-sonnet-5-5", "low", "build"))
        start = next(c for c in self.herdr_calls if c[:3] == ["herdr", "agent", "start"])
        self.assertEqual((start[start.index("--model") + 1], start[start.index("--effort") + 1]), ("claude-sonnet-5-5", "low"))
        self.assertIn("-n", start)
        self.assertEqual(start[start.index("-n") + 1], "maya-build-t20")
        text = self.conn.execute("SELECT text FROM events WHERE kind='spawn' AND task_id=20").fetchone()["text"]
        self.assertIn("maya", text)
        printed = json.loads(self.output.getvalue().strip().splitlines()[-1])
        self.assertEqual(printed["teammate"], "maya")
        self.assertTrue(printed["teammate_choice"])  # why she was picked
        self.close(sid)
        explicit = self.session(self.spawn("build", model="claude-haiku-5-5", effort="max", name="custom"))  # what is given to spawn wins
        self.assertEqual((explicit["teammate"], explicit["agent"], explicit["model"], explicit["effort"]), ("maya", "custom", "claude-haiku-5-5", "max"))

    def test_the_voice_card_is_in_the_rules_file_for_both_runtimes(self):
        self.teammate("maya", voice="You are warm and precise.\nYou never pad a sentence.")
        sid = self.spawn("build")
        rules = self.rules("maya-build-t20")
        plain = self.z.worker_rules_text("build") + "\n\n" + self.z.emp.hat_charter("build")
        self.assertTrue(rules.startswith(plain))
        self.assertIn("You are Maya", rules[len(plain) :])
        self.assertIn("You are warm and precise.\nYou never pad a sentence.", rules[len(plain) :])
        self.assertEqual(self.session(sid)["teammate"], "maya")
        [maya] = hwteam.read_team(self.profile)
        kit, env = self.z.hat_kit("build", 7, "maya-build-t20", self.worktree, "opencode", teammate=maya)
        config_dir = Path(next(e for e in env if e.startswith("OPENCODE_CONFIG_DIR=")).split("=", 1)[1])
        agents = (config_dir / "AGENTS.md").read_text()
        self.assertIn("You are Maya", agents)
        self.assertIn("You never pad a sentence.", agents)

    def test_a_wait_queues_and_a_refusal_starts_nothing(self):
        self.teammate("maya")
        self.open_session("maya", 21)  # her one session is open
        self.output.seek(0)
        self.output.truncate(0)
        with self.assertRaises(SystemExit) as e:
            self.spawn("build")
        self.assertEqual(e.exception.code, 75)
        queued = self.conn.execute("SELECT text FROM events WHERE kind='queued' AND task_id=20").fetchone()["text"]
        self.assertIn("build waits for a slot; queued as: spawn 20 ", queued)
        self.assertEqual([c for c in self.herdr_calls if c[:2] == ["herdr", "workspace"]], [])
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM sessions WHERE task_id=20").fetchone()[0], 0)
        self.assertNotIn("teammate=", queued)  # a retry picks again, at that moment
        retry, why = hwconductor.queued_spawn(queued)
        self.assertIsNone(why)
        self.close(self.conn.execute("SELECT MAX(id) FROM sessions").fetchone()[0])
        built = self.z.cmd_spawn(retry)  # free now: the retry goes through
        self.assertEqual(self.session(built)["teammate"], "maya")
        self.finish(built)
        self.close(built)
        self.teammate("maya", roles="build")  # nobody left with the review role
        self.refused("review", "no active teammate has the review role")
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM sessions WHERE task_id=20 AND hat='review'").fetchone()[0], 0)

    def test_in_team_mode_the_team_size_is_the_only_limit(self):
        (self.profile / "config" / "claude.json").write_text(json.dumps({"model": "claude-opus-5-5", "effort": "high", "max_running": 1}))
        for slug in ("maya", "ben", "cara"):
            self.teammate(slug)
        for tid in (21, 22):
            self.conn.execute(
                "INSERT INTO tasks(id,title,ticket,worktype,status,created_at,updated_at) VALUES (?,'t',?,'story','active','x','x')", (tid, f"ABC-{tid}")
            )
        self.conn.commit()
        self.spawn("build")
        self.z.cmd_spawn(["21", "repo=api", "base=main", "branch=story/abc-21-other", f"brief={self.brief}", "hat=build"])
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM sessions WHERE teammate IS NOT NULL").fetchone()[0], 2)
        self.mock_require_capacity.assert_not_called()  # worker mode's cap does not apply
        self.settings()  # team mode off: a spawn asks the cap again
        self.z.cmd_spawn(["22", "repo=api", "base=main", "branch=story/abc-22-third", f"brief={self.brief}", "hat=build"])
        self.mock_require_capacity.assert_called_once()


class TeammateSkillsTests(TeamCase):
    """T499: the first prompt of a session started for a teammate names the skills in her file's header."""

    def hat_part(self):
        """The first prompt from its hat sentence on (what `hat_intro` builds)."""
        prompt = self.mock_prompt_worker.call_args.args[1]
        return prompt[prompt.index("You wear the build hat.") :]

    SKILLS = "plan-change, implement-change"

    def hat_sentence(self, hat):
        return f"Skills load when they apply (`hw-employee skill show <name>`): {', '.join(self.z.emp.hat_skills(hat, self.worktree))}. "

    def her_sentence(self, name="Maya"):
        return f"{name}'s skills: {self.SKILLS} (a skill your hat cannot load is not for this step). "

    def assert_told_after_the_hat_sentence(self, prompt, hat="build"):
        self.assertEqual(prompt.count(self.her_sentence()), 1, prompt)
        self.assertEqual(prompt.index(self.her_sentence()), prompt.index(self.hat_sentence(hat)) + len(self.hat_sentence(hat)))  # right after it
        self.assertEqual(prompt.count(self.hat_sentence(hat)), 1)  # the hat's own sentence is unchanged

    def test_her_skills_are_in_the_first_prompt_on_claude_code(self):
        self.teammate("maya", skills=self.SKILLS)
        self.spawn("build")
        self.assert_told_after_the_hat_sentence(self.mock_prompt_worker.call_args.args[1])

    def test_her_skills_are_in_the_first_prompt_on_opencode(self):
        self.teammate("maya", skills=self.SKILLS)
        server = FakeOpenCodeServer(self)
        with patch.object(self.z, "opencode_api", side_effect=server):
            self.spawn("build", runtime="opencode")
        self.assert_told_after_the_hat_sentence(server.prompts()[-1])
        self.mock_prompt_worker.assert_not_called()

    def test_every_hat_keeps_its_own_skill_sentence_and_adds_hers(self):
        self.teammate("maya", skills=self.SKILLS)
        self.brief.write_text(  # the brief every hat is spawned on names an analyst's report and evidence folder too
            self.brief.read_text() + f"\n## Report\n- Report: `{self.profile / 'briefs' / 'T20-api-report.md'}`\n"
            f"- Evidence folder: `{self.profile / '.cache' / 'evidence' / 'T20'}`\n"
        )
        for hat in ("plan", "review", "qa", "analyst", "build"):  # build last: whoever built a task cannot review or QA it
            sid = self.spawn(hat)
            self.assert_told_after_the_hat_sentence(self.mock_prompt_worker.call_args.args[1], hat)
            self.close(sid)

    def test_an_empty_list_leaves_the_prompt_as_it_is(self):
        self.teammate("maya")  # skills: (empty)
        self.close(self.spawn("build"))
        with_team = self.hat_part()
        self.settings()  # team mode off: the prompt of a plain worker
        self.spawn("build")
        self.assertEqual(with_team, self.hat_part())


class TeammateMemoryFolderTests(TeamCase):
    """T499: a teammate written by hand has no memory folder; a session started for her makes it."""

    def hand_made(self, slug, **header):
        self.teammate(slug, **header)
        (self.profile / "team" / slug).rmdir()  # as the user wrote her file: no folder beside it

    def test_a_hand_made_teammate_gets_her_folder_when_a_step_starts(self):
        self.hand_made("ben")
        file = self.profile / "team" / "ben.md"
        before = file.read_bytes()
        self.spawn("build")
        self.assertEqual(list((self.profile / "team" / "ben").iterdir()), [])  # made, and holds nothing yet
        self.assertEqual(file.read_bytes(), before)

    def test_her_learnings_are_kept_after_the_folder_was_made(self):
        self.hand_made("ben")
        sid = self.spawn("build")
        self.z.keep_notes(self.conn, self.session(sid), {"kind": "DONE", "fields": {"Learnings": "the suite needs npm ci first", "Follow-ups": "none"}})
        lines = (self.profile / "team" / "ben" / "learnings.md").read_text().splitlines()
        self.assertEqual(len(lines), 1)
        self.assertIn(f"T20 S{sid}: the suite needs npm ci first", lines[0])
        self.close(sid)
        self.spawn("build")  # the next spawn loads it in her rules
        self.assertIn("the suite needs npm ci first", (self.profile / ".cache" / "hats" / "ben-build-t20-rules.md").read_text())

    def test_an_existing_folder_and_its_memory_are_left_alone(self):
        self.teammate("maya")
        memory = self.profile / "team" / "maya" / "learnings.md"
        memory.write_text("- 2026-12-01 T9 S1: a line she kept\n")
        before = memory.read_bytes()
        self.spawn("build")
        self.assertEqual(memory.read_bytes(), before)
        self.assertEqual([p.name for p in (self.profile / "team" / "maya").iterdir()], ["learnings.md"])

    def test_a_refused_spawn_makes_no_folder(self):
        self.hand_made("ben", roles="review")
        self.refused("build", "no active teammate has the build role")  # her role does not fit
        self.hand_made("cara", roles="build")
        self.open_session("cara", 21)  # her one session is open: a build waits
        with self.assertRaises(SystemExit) as e:
            self.spawn("build")
        self.assertEqual(e.exception.code, 75)
        self.assertEqual(sorted(p.name for p in (self.profile / "team").iterdir()), ["ben.md", "cara.md"])


class LevelFollowTests(TeamCase):
    """T489: a teammate with no model or effort of their own follows their level (configure --level) at every step start:
    given to spawn, then the teammate's own, then the level's, then the step's configured one, each of model and effort."""

    A, B, OWN = "claude-sonnet-5-5", "claude-haiku-5-5", "claude-fable-5-2"
    STEP = ("claude-opus-5-5", "high")  # claude.json, which AssignCase writes

    def level(self, level, model=None, effort=None):
        self.z.cmd_configure(["--level", level, *(["--model", model] if model else []), *(["--effort", effort] if effort else [])])

    def started(self, slug, **extra):
        """(model, effort) of the build session just started for `slug`, which is then closed."""
        sid = self.spawn("build", teammate=slug, **extra)
        s = self.session(sid)
        self.close(sid)
        return s["model"], s["effort"]

    def test_a_changed_level_moves_every_teammate_who_follows_it(self):
        for slug in ("maya", "ben"):
            self.teammate(slug)
        self.teammate("iris", seniority="senior")
        self.level("mid", self.A, "high")
        self.assertEqual(self.started("ben"), (self.A, "high"))
        sid = self.spawn("build", teammate="ben")
        text = self.conn.execute("SELECT text FROM events WHERE kind='spawn' ORDER BY id DESC").fetchone()["text"]
        self.assertIn("level mid", text)
        self.assertIn("claude.json", text)
        self.close(sid)
        files = {p.name: p.read_bytes() for p in (self.profile / "team").glob("*.md")}
        self.level("mid", self.B, "low")
        self.assertEqual(self.started("maya"), (self.B, "low"))
        self.assertEqual(self.started("iris"), self.STEP)  # senior sets nothing
        self.assertEqual({p.name: p.read_bytes() for p in (self.profile / "team").glob("*.md")}, files)  # no file was edited

    def test_a_teammates_own_model_or_effort_overrides_the_level_field_by_field(self):
        self.level("mid", self.A, "medium")
        self.teammate("ben", model=self.OWN)
        self.assertEqual(self.started("ben"), (self.OWN, "medium"))
        self.teammate("ben", model=self.OWN, effort="low")
        self.assertEqual(self.started("ben"), (self.OWN, "low"))
        self.assertEqual(self.started("ben", model=self.B), (self.B, "low"))  # given to spawn beats both

    def test_an_unset_level_leaves_the_steps_own_choice(self):
        self.teammate("ben")
        self.assertEqual(self.started("ben"), self.STEP)  # no level set: as before
        self.level("mid", self.A)  # a model and no effort
        self.assertEqual(self.started("ben"), (self.A, "high"))  # the level's model, the step's effort
        self.teammate("maya", model=self.OWN)
        self.assertEqual(self.started("maya"), (self.OWN, "high"))

    def test_a_running_session_keeps_the_model_it_started_with(self):
        self.teammate("ben")
        self.level("mid", self.A, "high")
        sid = self.spawn("build", teammate="ben")
        self.level("mid", self.B, "low")
        self.assertEqual((self.session(sid)["model"], self.session(sid)["effort"]), (self.A, "high"))
        self.close(sid)
        self.assertEqual(self.started("ben"), (self.B, "low"))

    def test_a_level_the_runtime_refuses_names_the_level_and_opencode_takes_the_variant(self):
        self.teammate("ben")
        config = self.profile / "config" / "claude.json"
        config.write_text(json.dumps({"model": "claude-opus-5-5", "effort": "high", "levels": {"mid": {"effort": "extreme"}}}))
        self.refused("build", "level mid", teammate="ben")
        self.settings(team_mode=True, runtime="opencode")  # OpenCode's spawn needs its server: the choice is made by one function
        (self.profile / "config" / "opencode.json").write_text(json.dumps({"model": "acme/base", "levels": {"mid": {"model": "acme/big", "variant": "low"}}}))
        [ben] = hwteam.read_team(self.profile)
        self.assertEqual(self.z.teammate_model(ben, "opencode", "acme/base", None, "opencode.json"), ("acme/big", "low", "level mid in opencode.json"))
        self.teammate("ben", effort="high")  # a teammate's own effort stays refused on OpenCode
        [ben] = hwteam.read_team(self.profile)
        with self.assertRaises(SystemExit):
            self.z.teammate_model(ben, "opencode", "acme/base", None, "opencode.json")
        self.assertIn("takes no effort", self.output.getvalue())


class TeammateMemoryTests(TeamCase):
    def memory(self, slug="maya"):
        return self.profile / "team" / slug / "learnings.md"

    def done(self, sid, learnings="the suite needs npm ci first"):
        self.z.keep_notes(self.conn, self.session(sid), {"kind": "DONE", "fields": {"Learnings": learnings, "Follow-ups": "none"}})

    def test_a_report_learnings_are_added_to_her_memory_once(self):
        self.teammate("maya")
        sid = self.spawn("build")
        self.done(sid)
        self.done(sid)  # the same report recorded again
        lines = self.memory().read_text().splitlines()
        self.assertEqual(len(lines), 1)
        self.assertTrue(lines[0].startswith("- " + self.z.now()[:10]))
        self.assertIn(f"T20 S{sid}: the suite needs npm ci first", lines[0])
        worker = self.open_session("maya", 40, "build", "closed")
        self.conn.execute("UPDATE sessions SET teammate=NULL WHERE id=?", (worker,))
        self.conn.commit()
        self.done(worker, "a worker's note")  # no teammate: nothing in her memory
        self.assertEqual(len(self.memory().read_text().splitlines()), 1)
        self.memory().unlink()
        (self.profile / "team" / "maya").rmdir()
        self.done(sid, "written after her folder was removed")  # her folder is missing: nothing is made
        self.assertFalse((self.profile / "team" / "maya").exists())

    def test_her_rules_hold_the_newest_memory_within_its_word_limit(self):
        self.teammate("maya")
        entries = [f"- entry-{n:03d} " + " ".join(["word"] * (WORDS - 1)) for n in range(1, 201)]  # 1,400 words
        self.memory().write_text("\n".join(entries) + "\n")
        before = self.memory().read_text()
        self.spawn("build")
        rules = (self.profile / ".cache" / "hats" / "maya-build-t20-rules.md").read_text()
        block = rules[rules.index("Your memory") :]
        self.assertIn("entry-200", block)
        self.assertNotIn("entry-001", block)
        kept = [line for line in block.splitlines() if line.startswith("- entry-")]
        self.assertGreater(len(kept), 100)
        self.assertLessEqual(len(" ".join(kept).split()), hwteam.TEAMMATE_MEMORY_WORDS)
        self.assertEqual(hwteam.TEAMMATE_MEMORY_WORDS, 1000)
        self.assertEqual(self.memory().read_text(), before)  # never cut

    def test_with_no_team_keep_notes_writes_nothing_but_events(self):
        self.settings()  # team mode off, though a file is there
        self.teammate("maya")
        sid = self.spawn("build")
        self.done(sid)
        self.done(sid)  # once
        kept = self.conn.execute("SELECT kind, text FROM events WHERE kind IN ('learnings','follow-ups')").fetchall()
        self.assertEqual([tuple(r) for r in kept], [("learnings", f"S{sid}: the suite needs npm ci first")])
        self.assertFalse(self.memory().exists())


if __name__ == "__main__":
    unittest.main()


class TeammateChatRulesTests(TeamCase):
    """T501: the rules of a teammate's session tell her when to speak in the team chat and give her the thread of her task."""

    def rules(self, agent="maya-build-t20"):
        return (self.profile / ".cache" / "hats" / f"{agent}-rules.md").read_text()

    def test_the_rules_name_the_four_moments_and_say_waiting_for_zed(self):
        self.settings(team_mode=True, assistant_name="Zed")
        self.teammate("maya")
        self.spawn("build")
        rules = self.rules()
        for moment in hwchat.MOMENTS:
            self.assertIn(moment, rules)
        self.assertIn("hw-employee say", rules)
        self.assertIn("waiting for Zed", rules)
        self.assertNotIn("waiting for you", rules)
        self.assertIn(hwchat.VOICE_LIMIT, rules)

    def test_a_worker_without_a_team_gets_no_chat_rules(self):
        self.settings()  # team mode off
        self.spawn("build")
        rules = self.rules("build-t20")
        self.assertNotIn("hw-employee say", rules)
        self.assertEqual(rules, self.z.worker_rules_text("build") + "\n\n" + self.z.emp.hat_charter("build"))

    def test_a_session_holds_only_its_own_tasks_thread(self):
        self.teammate("maya")
        self.conn.execute("INSERT INTO tasks(id,title,status,created_at,updated_at) VALUES (21,'Other','active','x','x')")
        self.conn.commit()
        hwchat.post(self.conn, 20, "maya", "the guard is half done")
        hwchat.post(self.conn, 21, "maya", "somebody else's chatter")
        self.spawn("build")
        rules = self.rules()
        self.assertIn("the guard is half done", rules)
        self.assertNotIn("somebody else's chatter", rules)
