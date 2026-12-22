"""The rules a worker loads before its brief (bin/lib/hw/spawn.py: hat_kit): only what its hat needs, and no rule lost (T350).
The core rules every hat loads, the profile's rules.md sections scoped to hats, and the on-demand skills a hat reads."""

import re
import unittest
from unittest.mock import patch

import _load  # noqa: F401  (puts bin/lib on the path for the imports below)
import hwemployee as emp
import hwlib
from test_hw import throwaway_checkout
from test_hw_aidlc import install
from test_hw_assign import HOME, AssignCase

HATS = ("plan", "build", "review", "qa", "analyst")
ALL = HATS
CHARS_PER_TOKEN = 4  # the token estimate the plan measured with (characters / 4)
# core rules + charter of each hat at the base commit 1a6bdcd, in tokens (no profile, plain worktree)
BASE_CORE_TOKENS = {"plan": 3509, "build": 3515, "review": 3524, "qa": 3490, "analyst": 3496}
UNSCOPED_PROFILE = "# Rules\n\n## Branches\n- story/<ticket>\n\n## Never\n- push to main\n"
SAVING = 350  # D5: each hat's core kit stays at least this far below the base commit

# The core "Before every PR" section at the base commit, word for word; it now lives where its hats read it (D2).
PR_CHECKLIST = """0. Once the PR is open, `bin/hw-pr ready-check <pr-url>` must pass before you mark it ready
   (CI green, no conflicts, title format, base branch, reviewers requested).

1. **QA like a tester.** Anything with a UI is checked in a real browser (use the browser tool the
   user's rules name; if none is named or available, ask Herdwright). Work without a UI is exercised for
   real (run the CLI, call the API, run the job). Cover the happy path, the task's edge cases and
   nearby regressions, and record what you verified. A PR without QA is not done.
2. **Self-review** for clean, readable, maintainable code that follows existing patterns; no debug
   leftovers or dead code; tests where the repo has them. Run lint, type check and tests.

Helpers that do the mechanical part without a model (each has `--help`; use them before doing it by hand):"""
HW_CHECKS = """- `bin/hw-checks run <repo> [--dir <worktree>]` runs the repo's lint, type check and tests from its `checks`
  block in `config/projects.json`; if the repo has none, say so to Herdwright and run its own commands.
  `--clone [--ref <sha>]` checks a fresh clone at that commit instead (node from nvm, frozen install), touching no
  checkout; the clone is removed after unless `--keep`."""
HW_REVIEW_PREP = """- `bin/hw-review prep <pr-url>` (or `--dir <worktree> --base <branch>`) lists debug leftovers, source files
  without a test change, new dependencies, migrations and secret-looking lines in a diff: run it on your own diff
  before raising a PR."""
CHECK_DRAFT = "`hw-review check-draft <file>` checks a review draft."
HW_QA = "- `bin/hw-qa plan <T-id>` gives the QA case skeleton for your task; `hw-qa report-check <dir>` checks a QA report."

# Every core rule (an anchor sentence of it) and the hats that need it: the plan's Rule inventory.
CORE_RULES = [
    ("You are a worker, not the coordinator", ALL),
    ("They apply to you: read them and use them, as its own engineers do.", ALL),
    ("A wrong guess costs far more than a question.", ALL),
    ("Decide yourself, like any competent engineer would, without asking:", ALL),
    ("A task runs in four steps, each a session with its own hat", ALL),
    ("Time and tokens come out of the user's plan", ALL),
    ("report each event with one command", ALL),
    ("Every turn you take resends your whole context", ALL),
    ("asking for independent reads in one turn", ALL),
    ("in the same command as its last check, never later", ALL),
    ("Never pipe that check: a pipe hides its failure.", ALL),
    ("A review or QA session runs only plain command lines", ALL),
    ("put every clone, download and temporary file there and nowhere else", ALL),
    ("Commit only on your own branch. Never push to, commit to, or rebase base/release/deploy branches", ALL),
    ("Raising your own PR is fine (follow the user's rules for it).", ALL),
    ("End your turn with exactly one of these blocks", ALL),
    (PR_CHECKLIST, ("build",)),
    (HW_CHECKS, ("build", "review", "qa")),
    (HW_REVIEW_PREP, ("build",)),
    (CHECK_DRAFT, ("build", "review")),
    (HW_QA, ("build", "qa")),
]


def flat(text):
    """`text` with every run of whitespace as one space: a moved rule may be re-wrapped, never reworded."""
    return re.sub(r"\s+", " ", text).strip()


class KitCase(AssignCase):
    def setUp(self):
        super().setUp()
        self.user_skills = self.root / "home" / ".claude" / "skills"
        self.enterContext(patch.object(hwlib, "USER_SKILLS", self.user_skills))

    def kit_text(self, hat):
        kit, _ = self.z.hat_kit(hat, 7, f"{hat}-t20", self.root / "wt")
        return kit["rules"].read_text()

    def worktrees(self):
        """Run the loop body in a plain worktree, then in an AI-DLC one (the lifecycle skills installed)."""
        yield "plain"
        install(self.user_skills)
        yield "AI-DLC"

    def skills_text(self, hat):
        """Every skill a session of `hat` can `skill show`, as one text."""
        paths = [emp.skill_path(name, hat, self.root / "wt") for name in emp.hat_skills(hat, self.root / "wt")]
        return "\n".join(p.read_text() for p in paths if p)

    def kit_tokens(self, hat):
        """The kit's estimated tokens, its filled-in paths counted as the placeholders they replace."""
        text = self.kit_text(hat).replace(str(HOME), "{{HW_HOME}}").replace(str(self.profile), "{{PROFILE}}")
        return len(text) / CHARS_PER_TOKEN


class KitSizeTests(KitCase):
    def test_each_hat_loads_less_core_text_than_before(self):
        layer = len((HOME / "templates" / "aidlc-layer.md").read_text()) + 1
        for where in self.worktrees():
            for hat in HATS:
                extra = layer if where == "AI-DLC" and hat in emp.AIDLC_HAT_SKILLS else 0
                tokens = self.kit_tokens(hat) - extra / CHARS_PER_TOKEN
                self.assertLessEqual(tokens, BASE_CORE_TOKENS[hat] - SAVING, f"{hat} ({where})")


class ProfileScopeTests(KitCase):
    def test_an_unscoped_profile_loads_whole(self):
        (self.profile / "rules.md").write_text(UNSCOPED_PROFILE)
        for hat in HATS:
            self.assertIn(UNSCOPED_PROFILE, self.kit_text(hat), hat)

    def test_placeholders_are_filled_in_scoped_text(self):
        (self.profile / "rules.md").write_text("# Rules\n\n## Pull requests\n<!-- hats: build -->\n- see {{PROFILE}}/knowledge and {{HW_HOME}}/bin\n")
        text = self.kit_text("build")
        self.assertIn(f"- see {self.profile}/knowledge and {HOME}/bin", text)
        self.assertNotIn("{{", text)

    OLD_RULES = (
        "# Rules\n\n## Reporting\n"
        "- home is {{ZED_HOME}}; read answers with `{{ZED_HOME}}/bin/zed-employee answers`\n"
        "- wait for CI with `bin/zed-pr wait <pr-url>`; start with `bin/zed start`\n"
        "- the session is named by ZED_PROFILE_DIR, ZED_SESSION and ZED_HAT\n"
        "- report with ZED:QUESTION, ZED:BLOCKED or ZED:DONE, in your ZED: block\n"
    )

    def test_old_names_in_profile_rules_reach_a_worker_rendered(self):
        (self.profile / "rules.md").write_text(self.OLD_RULES)
        text = self.kit_text("build")
        self.assertIn(f"- home is {HOME}; read answers with `{HOME}/bin/hw-employee answers`", text)
        self.assertIn("- wait for CI with `bin/hw-pr wait <pr-url>`; start with `bin/hw start`", text)
        self.assertIn("- the session is named by HW_PROFILE_DIR, HW_SESSION and HW_HAT", text)
        self.assertIn("- report with HW:QUESTION, HW:BLOCKED or HW:DONE, in your HW: block", text)
        self.assertNotRegex(text, r"ZED[:_]")
        self.assertNotRegex(text, r"(?<![A-Za-z])zed-")
        self.assertNotIn("bin/zed", text)

    def test_rendering_old_names_is_idempotent_and_leaves_rules_md_unchanged(self):
        rules = self.profile / "rules.md"
        rules.write_text(self.OLD_RULES)
        first = self.kit_text("build")
        self.assertNotIn("{{ZED_HOME}}", first)
        self.assertEqual(first, self.kit_text("build"))
        self.assertEqual(rules.read_text(), self.OLD_RULES)

    def test_a_word_that_only_contains_the_old_helper_prefix_is_left_alone(self):
        (self.profile / "rules.md").write_text("# Rules\n\n## Never\n- do not reach for a right-sized-tool when a plain one does\n")
        self.assertIn("a right-sized-tool when a plain one does", self.kit_text("build"))

    def test_a_token_that_only_contains_the_old_variable_or_marker_prefix_is_left_alone(self):
        (self.profile / "rules.md").write_text(
            "# Rules\n\n## Never\n- leave AZED_FOO and AZED:QUESTION alone; a standalone ZED_HOME and ZED:QUESTION still convert\n"
        )
        text = self.kit_text("build")
        self.assertIn("- leave AZED_FOO and AZED:QUESTION alone; a standalone HW_HOME and HW:QUESTION still convert", text)
        self.assertNotIn("AHW_FOO", text)
        self.assertNotIn("AHW:QUESTION", text)

    def test_a_scoped_section_reaches_only_its_hats(self):
        (self.profile / "rules.md").write_text("# Rules\n\n## Never\n- push to main\n\n## Branches\n<!-- hats: build -->\n- story/<ticket>\n")
        build, review = self.kit_text("build"), self.kit_text("review")
        self.assertIn("## Never\n- push to main", build)
        self.assertIn("## Branches\n- story/<ticket>", build)
        self.assertIn("## Never\n- push to main", review)
        self.assertNotIn("story/<ticket>", review)
        self.assertNotIn("<!-- hats:", build + review)

    def test_the_marker_that_keeps_a_section_out_of_a_repository_never_reaches_a_worker(self):
        (self.profile / "rules.md").write_text(
            "# Rules\n\n## Never\n<!-- not in: api zed -->\n- push to main\n\n## Branches\n<!-- hats: build -->\n<!-- not in: api -->\n- story/<ticket>\n"
        )
        build, review = self.kit_text("build"), self.kit_text("review")  # no repository: nothing is left out
        self.assertIn("## Never\n- push to main", build)
        self.assertIn("## Branches\n- story/<ticket>", build)
        self.assertNotIn("story/<ticket>", review)
        self.assertNotIn("<!-- not in:", build + review)

    def test_the_two_scope_lines_work_in_either_order(self):
        text = "## Branches\n<!-- not in: api -->\n<!-- hats: build -->\n- story/<ticket>\n"
        self.assertEqual(hwlib.profile_rules_for("review", text, "web"), "")
        self.assertEqual(hwlib.profile_rules_for("build", text, "api"), "")
        self.assertEqual(hwlib.profile_rules_for("build", text, "web"), "## Branches\n- story/<ticket>\n")

    def test_scope_names_may_be_separated_by_commas(self):
        kept_out = "## Deploy\n<!-- not in: api, web -->\n- ship by hand\n"
        for repo in ("api", "web"):
            self.assertEqual(hwlib.profile_rules_for("build", kept_out, repo), "", repo)
        both = "## Branches\n<!-- hats: build, qa -->\n- story/<ticket>\n"
        for hat in ("build", "qa"):
            self.assertIn("story/<ticket>", hwlib.profile_rules_for(hat, both), hat)

    def test_the_reference_says_a_connector_takes_hats_or_repositories(self):
        self.assertIn("**A connector is on only for the hats or repositories you name.**", (HOME / "docs" / "reference.md").read_text())


FIRST_RUN_RULES = HOME / "templates" / "first-run-rules.md"


class FirstRunRulesTests(KitCase):
    """The rules a profile made by `bin/hw first-run` hands workers: follow the repo itself (Q1038), push the task's
    own branch and open a PR only when told (the user, at plan approval)."""

    def test_a_first_run_profile_gives_workers_the_follow_the_repo_rules(self):
        (self.profile / "profile.md").unlink()
        checkout = throwaway_checkout(self.root)
        with patch.object(self.z, "HW_HOME", checkout), patch.object(self.z, "PROFILE_TEMPLATE", checkout / "profile.template"):
            self.z.cmd_first_run(["sam"])
        text = self.kit_text("build")
        profile_part = " ".join(text[text.index("# Rules for workers") :].split())
        self.assertNotRegex(profile_part, r"<[^>]*>")  # no template placeholder or guidance comment
        for rule in (
            "the way the repo's recent branches are named",
            "`git branch -a --sort=-committerdate`",
            "the way the repo's recent ones are written (`git log -10`",
            "Commit only on your own task branch.",
            "Push your own task branch to the remote without being told; never push any other branch.",
            "Open a PR only when the user says so for this task.",
            "This covers task branches in the user's project repos only: never push a branch of Herdwright's own "
            "checkout, such as its profile branch, which may hold details the user keeps local.",
            "If the repo has no remote, say so in your HW:DONE; that is not a failure.",
            "no branch besides its base, or fewer than three commits",
            "`feat/add-maintainer-line`",
            "one short line in the imperative mood",
            "Say in your HW:DONE which convention you followed and why.",
        ):
            self.assertIn(rule, profile_part)

    def test_the_first_run_rules_are_generic(self):
        text = FIRST_RUN_RULES.read_text()
        self.assertEqual(set(re.findall(r"\{\{[^}]*\}\}", text)) - {"{{HW_HOME}}", "{{PROFILE}}"}, set())
        deny_list = HOME / "profile" / "config" / "public-deny-list.txt"  # the user's terms, on a profile branch only
        if deny_list.exists():
            import hwpublic

            self.assertEqual(hwpublic.text_hits("first-run-rules.md", text, hwpublic.parse_deny_list(deny_list.read_text())), [])


class ReachTests(KitCase):
    def test_a_worker_that_finds_gh_not_set_up_is_told_what_the_user_runs(self):
        self.assertIn("bin/hw-setup --github", self.kit_text("build"))

    def test_every_core_rule_reaches_each_hat_that_needs_it(self):
        for where in self.worktrees():
            for hat in HATS:
                reachable = flat(self.kit_text(hat) + "\n" + self.skills_text(hat))
                for anchor, hats in CORE_RULES:
                    if hat in hats:
                        self.assertIn(flat(anchor), reachable, f"{hat} ({where}) misses: {anchor[:60]}")

    def test_fanning_out_names_sub_agents_only(self):
        """No worker has the `Workflow` tool (bin/lib/hwclaude.py: TOOLS_OFF), so the rule names no workflow."""
        for hat in HATS:
            self.assertIn("- **Fan out sparingly.** Use sub-agents only for many independent units of work, at most", self.kit_text(hat), hat)

    def test_the_pr_checklist_moved_word_for_word(self):
        homes = {
            "templates/hats/build/skills/raise-pr/SKILL.md": (PR_CHECKLIST, HW_CHECKS, HW_REVIEW_PREP, CHECK_DRAFT, HW_QA),
            "templates/skills/helpers/SKILL.md": (PR_CHECKLIST.splitlines()[-1], HW_CHECKS, HW_REVIEW_PREP, CHECK_DRAFT, HW_QA),
        }
        for home, parts in homes.items():
            text = flat((HOME / home).read_text())
            for part in parts:
                self.assertIn(flat(part), text, f"{home} misses: {part[:60]}")
        self.assertNotIn("## Before every PR", (HOME / "templates" / "worker-rules.md").read_text())


if __name__ == "__main__":
    unittest.main()
