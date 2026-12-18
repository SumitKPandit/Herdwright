"""AI-DLC repos: where the five lifecycle skills are installed, each hat names them in place of Herdwright's
overlapping ones, the plan is the change folder's plan in the worktree, and the worker's rules carry the layer that
keeps Herdwright's contract. Elsewhere nothing changes. herdr is stubbed; git is real, in a throwaway repo and profile."""

import contextlib
import io
import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import _load

import hwdeny
import hwemployee as emp
import hwlib
import test_hw_assign as assign
import test_hw_worker_skills as skills_tests

cli = _load.load("hw-employee")
LAYER = _load.HOME / "templates" / "aidlc-layer.md"
CHANGE_PLAN = "ai-workspace/changes/abc-20-guard/plan.md"
AIDLC_SKILLS = {
    "plan": ["plan-change", "maintain-context", "finish"],
    "build": ["implement-change", "maintain-context", "raise-pr", "finish"],
    "review": ["review-change", "helpers", "finish"],
    "qa": ["verify-change", "bug-report", "completion-evidence", "helpers", "finish"],
}
OVERLAPPING = ("implement", "address-findings", "review-maintainability", "code-rules", "qa-web")
AIDLC_PLAN = """# Guard refuses guests
Status: draft
Mode: feature
Size: {size}

## User stories and tests
Approved on 2026-12-10

### Story: guests are refused
As an admin, I can keep guests out, so that the data stays private.

Scenario: a guest is refused
  Given a guest
  When they open the page
  Then they are refused
  Test: tests/test_guard.py test_a_guest_is_refused. Fails today because there is no check.

### Existing behaviour to protect
| Behaviour that must stay | Covered by | Test to add (passes today) |
|---|---|---|
| an admin passes | no test | test_an_admin_passes |

## Steps
- [ ] 1. Add the tests in "Existing behaviour to protect". Verify: they pass. ~10 min
- [ ] 2. Refuse a guest — guard.py: require_role.
   Depends on: 1
   Verify: test_a_guest_is_refused passes. ~20 min
   Rollback: revert guard.py
"""


def install(folder, names=None):
    """The named lifecycle skills (all five by default), each a folder with its SKILL.md, under `folder`."""
    for name in hwlib.AIDLC_SKILLS if names is None else names:
        (folder / name).mkdir(parents=True, exist_ok=True)
        (folder / name / "SKILL.md").write_text(f"---\nname: {name}\ndescription: the {name} of {folder.name}\n---\nBody.\n")


def run(*argv, **env):
    out, err = io.StringIO(), io.StringIO()
    with patch.dict(os.environ, env), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cli.main(list(argv))
    return code, out.getvalue(), err.getvalue()


class AidlcCase(assign.AssignCase):
    """A normal task on a throwaway repo, with a user-level skills folder of its own (empty until a test installs)."""

    size, hw, first_prompt = assign.FourStepTests.size, assign.FourStepTests.hw, assign.FourStepTests.first_prompt

    def setUp(self):
        super().setUp()
        self.size("normal")
        self.user_skills = self.root / "home" / ".claude" / "skills"
        self.enterContext(patch.object(hwlib, "USER_SKILLS", self.user_skills))
        self.change_plan = self.worktree / CHANGE_PLAN

    def aidlc(self):
        install(self.user_skills)
        self.brief.write_text(assign.BRIEF.replace("- one", f"- the plan is `{CHANGE_PLAN}` in the worktree"))

    def env_of_spawn(self):
        workspace = [c for c in self.herdr_calls if c[:3] == ["herdr", "workspace", "create"]][-1]
        return dict(workspace[i + 1].split("=", 1) for i, a in enumerate(workspace) if a == "--env")

    def write_plan(self, text=None):
        self.change_plan.parent.mkdir(parents=True, exist_ok=True)
        self.change_plan.write_text(text or AIDLC_PLAN.format(size="full"))


class DetectionTests(AidlcCase):
    def test_a_repo_with_the_five_skills_installed_at_user_level_is_aidlc(self):
        install(self.user_skills)
        self.assertEqual(hwlib.aidlc_skills(self.worktree), {n: self.user_skills / n / "SKILL.md" for n in hwlib.AIDLC_SKILLS})
        install(self.worktree / ".claude" / "skills")  # both: the user-level copy is the one used
        self.assertEqual(hwlib.aidlc_skills(self.worktree)["plan-change"], self.user_skills / "plan-change" / "SKILL.md")

    def test_a_repo_with_the_five_skills_in_the_worktree_is_aidlc(self):
        for folder in (".claude/skills", ".opencode/skills", ".agents/skills"):
            with tempfile.TemporaryDirectory() as wt:
                install(Path(wt) / folder)
                self.assertEqual(hwlib.aidlc_skills(wt)["review-change"], Path(wt) / folder / "review-change" / "SKILL.md", folder)

    def test_with_any_of_the_five_missing_herdwrights_own_skills_apply(self):
        self.assertIsNone(hwlib.aidlc_skills(self.worktree))
        for missing in hwlib.AIDLC_SKILLS:
            with tempfile.TemporaryDirectory() as home:
                install(Path(home), [n for n in hwlib.AIDLC_SKILLS if n != missing])
                with patch.object(hwlib, "USER_SKILLS", Path(home)):
                    self.assertIsNone(hwlib.aidlc_skills(self.worktree), missing)
                    for hat in emp.hat_names():
                        self.assertEqual(emp.hat_skills(hat, self.worktree), emp.load_manifest(hat)["skills"], hat)


class SkillTests(AidlcCase):
    def test_in_an_aidlc_worktree_each_hat_lists_the_aidlc_skill_and_not_the_overlapping_one(self):
        install(self.user_skills)
        for hat, skills in AIDLC_SKILLS.items():
            self.assertEqual(emp.hat_skills(hat, self.worktree), skills, hat)
            listed = run("skill", "list", HW_HAT=hat, HW_WORKTREE=str(self.worktree))[1].split()
            self.assertEqual(listed, sorted(skills), hat)
            self.assertFalse(set(OVERLAPPING) & set(listed), hat)
        self.assertEqual(emp.hat_skills("analyst", self.worktree), emp.load_manifest("analyst")["skills"])
        self.size("small")  # a build that writes its plan itself: the first prompt names the skills
        self.aidlc()
        self.spawn("build")
        self.assertIn(
            "Skills load when they apply (`hw-employee skill show <name>`): implement-change, maintain-context, raise-pr, finish. ", self.first_prompt()
        )

    def test_skill_show_in_an_aidlc_worktree_prints_the_found_copy(self):
        install(self.user_skills)
        code, out, _ = run("skill", "show", "plan-change", HW_HAT="plan", HW_WORKTREE=str(self.worktree))
        self.assertEqual(code, 0)
        self.assertIn(f"Skill folder: {self.user_skills / 'plan-change'}", out)
        self.assertIn((self.user_skills / "plan-change" / "SKILL.md").read_text().rstrip(), out)
        code, _, err = run("skill", "show", "implement", HW_HAT="build", HW_WORKTREE=str(self.worktree))
        self.assertEqual(code, 2)
        self.assertIn("no skill 'implement'", err)
        code, out, _ = run("skill", "show", "implement", HW_HAT="build")  # no worktree: Herdwright's own
        self.assertEqual(code, 0)


class PlanPlaceTests(AidlcCase):
    def test_a_change_folder_plan_is_recorded_inside_the_worktree(self):
        self.aidlc()
        self.assertEqual(hwlib.brief_plan_file(self.brief.read_text()), Path(CHANGE_PLAN))
        s = self.session(self.spawn("plan"))
        self.assertEqual(s["plan"], str(self.change_plan))
        self.assertIn(f"Your plan file is {self.change_plan}", self.first_prompt())

    def test_spawn_refuses_a_plan_in_the_wrong_place(self):
        install(self.user_skills)  # AI-DLC, and the brief names a profile plan file
        self.refused("plan", "the plan belongs in the worktree, at ai-workspace/changes/<change>/plan.md")
        self.user_skills = self.root / "nowhere"
        with patch.object(hwlib, "USER_SKILLS", self.user_skills):  # not AI-DLC, and the brief names a change folder plan
            self.brief.write_text(assign.BRIEF.replace("- one", f"- `{CHANGE_PLAN}`"))
            self.refused("plan", "this repository is not AI-DLC: the plan belongs in the profile")

    def scaffold(self):
        """The brief `bin/hw brief` writes for this task, its <FILL: …> parts filled; spawn then reads it."""
        self.z.cmd_brief(["20", "repo=api", "base=main", f"branch={self.branch}", "force"])
        self.brief = self.profile / "briefs" / "T20-api.md"
        self.brief.write_text(self.z.FILL.sub("filled", self.brief.read_text()))
        return self.brief.read_text().split("## Plan")[1].split("\n## ")[0]

    def test_a_scaffolded_brief_names_a_plan_spawn_accepts(self):
        install(self.user_skills)
        self.assertIn("`ai-workspace/changes/abc-20-guard/plan.md`", self.scaffold())
        self.assertEqual(self.session(self.spawn("plan"))["plan"], str(self.worktree / "ai-workspace/changes/abc-20-guard/plan.md"))
        with patch.object(hwlib, "USER_SKILLS", self.root / "nowhere"):
            self.assertIn(f"`{self.profile / 'briefs' / 'T20-api-plan.md'}`", self.scaffold())
            self.conn.execute("UPDATE sessions SET status='finished'")
            self.conn.commit()
            self.assertEqual(self.session(self.spawn("plan"))["plan"], str(self.profile / "briefs" / "T20-api-plan.md"))

    def test_an_analysts_brief_keeps_its_plan_in_the_profile(self):
        install(self.user_skills)
        self.z.cmd_brief(["20", "repo=api", "base=main", f"branch={self.branch}", "hat=analyst"])
        self.assertIn(f"`{self.profile / 'briefs' / 'T20-api-plan.md'}`", (self.profile / "briefs" / "T20-api.md").read_text())

    def test_a_scaffolded_brief_gives_one_plan_shape(self):
        finish_line = "`- [ ] Run hw-employee finish and report (HW:DONE)`"
        install(self.user_skills)
        plan = self.scaffold()
        self.assertIn("plan-change", plan)
        self.assertNotIn(finish_line, plan)
        self.assertNotIn("<!--", plan)
        with patch.object(hwlib, "USER_SKILLS", self.root / "nowhere"):
            plan = self.scaffold()
        self.assertIn(finish_line, plan)
        self.assertNotIn("ai-workspace/changes", plan)
        self.assertNotIn("<!--", plan)


class PlanShapeTests(unittest.TestCase):
    def test_plan_check_accepts_an_aidlc_plan(self):
        for size in ("full", "quick"):
            self.assertEqual(hwlib.plan_check_problems(AIDLC_PLAN.format(size=size)), [], size)

    def test_plan_check_refuses_an_aidlc_plan_missing_tests_verify_or_estimate(self):
        plan = AIDLC_PLAN.format(size="full")
        cases = {
            "no scenario": (re.sub(r"Scenario:.*?Fails today because there is no check\.\n", "", plan, flags=re.S), "no scenario"),
            "no test": (
                plan.replace("  Test: tests/test_guard.py test_a_guest_is_refused. Fails today because there is no check.\n", ""),
                "scenario 'a guest is refused' names no 'Test:'",
            ),
            "no verify": (plan.replace("Verify: they pass. ", ""), "step 1: no 'Verify:' or 'done when'"),
            "no estimate": (plan.replace(" ~20 min", ""), "step 2: no time estimate"),
            "no protect": (plan.replace("### Existing behaviour to protect", "### Something else"), "no section '## Existing behaviour to protect'"),
        }
        for what, (text, problem) in cases.items():
            self.assertTrue([p for p in hwlib.plan_check_problems(text) if problem in p], (what, hwlib.plan_check_problems(text)))


class PlanSessionTests(AidlcCase):
    def spawn_plan(self):
        self.aidlc()
        sid = self.spawn("plan")
        return sid, self.env_of_spawn()

    def edit(self, env, path):
        with patch.dict(os.environ, env):
            return hwdeny.decide(
                {"tool_name": "Write", "tool_input": {"file_path": str(path)}, "cwd": str(self.worktree)},
                emp.load_manifest("plan"),
                self.worktree,
                self.profile,
            )

    def test_an_aidlc_plan_session_writes_only_its_plan_and_context(self):
        _, env = self.spawn_plan()
        self.assertEqual(env["HW_PLAN"], CHANGE_PLAN)
        self.assertIsNone(self.edit(env, self.change_plan))
        self.assertIsNone(self.edit(env, self.worktree / "ai-workspace" / "context" / "overview.md"))
        self.assertIn("denied", self.edit(env, self.worktree / "guard.py"))
        self.assertIn("denied", self.edit(env, self.worktree / "ai-workspace" / "changes" / "other" / "plan.md"))
        self.assertIn("denied", self.edit(env, self.worktree / "AGENTS.md"))
        plain = {k: v for k, v in env.items() if k != "HW_PLAN"}  # a plan session outside AI-DLC: its spawn sets none
        self.assertIn("denied", self.edit(plain, self.worktree / "ai-workspace" / "context" / "overview.md"))
        self.assertIn("denied", self.edit({**env, "HW_PLAN": "ai-workspace/**"}, self.worktree / "guard.py"))  # no glob widens it

    def test_an_aidlc_plan_session_finishes_with_its_plan_and_context_written(self):
        sid, _ = self.spawn_plan()
        self.write_plan()
        (self.worktree / "ai-workspace" / "context").mkdir(parents=True)
        (self.worktree / "ai-workspace" / "context" / "overview.md").write_text("# Overview\n")
        self.assertIn(f"finished S{sid} (plan, T20)", emp.finish(sid))

    def test_an_aidlc_plan_session_that_changed_other_code_is_refused(self):
        sid, _ = self.spawn_plan()
        self.write_plan()
        (self.worktree / "guard.py").write_text("changed\n")
        with self.assertRaises(emp.FinishRefused) as e:
            emp.finish(sid)
        self.assertIn("changed during this plan session", str(e.exception))


class GateTests(AidlcCase):
    def test_plan_check_and_the_build_gate_read_the_change_folder_plan(self):
        self.spawn_plan_and_finish()
        shown = self.hw(self.z.cmd_plan, "check", "T20")
        self.assertIn("## User stories and tests\na guest is refused | tests/test_guard.py test_a_guest_is_refused.", shown)
        self.assertIn("| an admin passes | no test | test_an_admin_passes |", shown)
        self.assertIn("recorded; a build may start on T20", self.hw(self.z.cmd_plan, "check", "T20", "ok"))
        build = self.session(self.spawn("build"))
        self.assertEqual(build["plan"], str(self.change_plan))
        self.assertIn(f"The plan is written: {self.change_plan}. Follow it and tick it", self.first_prompt())
        self.assertIn("not ticked individually", hwlib.plan_gate_problem(self.conn, 20))
        self.finish(build["id"])
        self.refused("review", "not ticked individually")
        self.change_plan.write_text(self.change_plan.read_text().replace("- [ ]", "- [x]"))
        self.assertIsNone(hwlib.plan_gate_problem(self.conn, 20))
        self.assertEqual(self.session(self.spawn("review"))["hat"], "review")

    def spawn_plan_and_finish(self):
        self.aidlc()
        sid = self.spawn("plan")
        self.write_plan()
        emp.finish(sid)
        self.finish(sid)
        return sid


class LayerTests(AidlcCase):
    def rules(self, sid):
        return (self.profile / ".cache" / "hats" / f"{self.session(sid)['agent']}-rules.md").read_text()

    def test_only_an_aidlc_workers_rules_carry_the_layer(self):
        layer = LAYER.read_text().strip()
        self.size("small")
        plain = self.spawn("build")
        self.assertNotIn(layer, self.rules(plain))
        self.finish(plain)
        self.aidlc()
        self.assertIn(layer, self.rules(self.spawn("build")))

    def test_the_layer_states_each_override(self):
        text = " ".join(LAYER.read_text().split()).lower()  # as a reader reads it: across line breaks, any case
        for phrase in (
            "`HW:QUESTION`",
            "never the dialog",
            "`Status: draft`",
            "`~<time>`",
            "`approved on <date>`",
            "`bin/hw plan check`",
            "`bin/hw plan approve`",
            "`hw-plan tick",
            "maintain-context",
            "APPROVE",
            "REQUEST_CHANGES",
            "[Question]",
            "missing evidence",
            "`clean`",
            "`blockers`",
            "`hw-review check-draft`",
            "`hw-qa report-check`",
            "a command or a job",
            "never edit",
            "outside the repository",
        ):
            self.assertIn(phrase.lower(), text, phrase)
        raw = LAYER.read_text()  # it names no source: no library, ticket key, address or URL
        self.assertNotIn("library", text)
        for what, pattern in skills_tests.NAMES.items():
            self.assertIsNone(re.search(pattern, raw), what)


if __name__ == "__main__":
    unittest.main()
