"""The skills the hats ship: each one is listed, shown and named in a worker's first prompt on both runtimes; none
carries an instruction that contradicts how a worker works here; the review skill, the hat and `hw-review` state one
definition of a blocker; and the README says nothing about them that a test here does not prove. No model."""

import contextlib
import io
import re
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import _load

import test_hw_assign as assign
import hwemployee as emp

cli = _load.load("hw-employee")
review = _load.load("hw-review")
qa = _load.load("hw-qa")

SKILLS = {
    "plan": ["plan-change", "completion-evidence", "finish"],
    "build": ["implement", "plan-change", "code-rules", "completion-evidence", "raise-pr", "address-findings", "finish"],
    "review": ["review-maintainability", "code-rules", "completion-evidence", "helpers", "finish"],
    "qa": ["qa-web", "bug-report", "completion-evidence", "helpers", "finish"],
    "analyst": ["analysis", "completion-evidence", "finish"],
}
RULE_COUNT = 21
# the code rules a script can check on a diff, each with the words of its row and the `hw-review prep` fact that
# checks it. This repo's commands print their output, so `print(` is not a leftover here.
SCRIPT_CHECKED_RULES = {10: ("debug output", "debug_leftovers"), 13: ("No new dependency", "new_dependencies"), 18: ("no secret in code or logs", "secrets")}
# dependencies a brief or plan records, which rule 13 allows: the desktop app's (T417 plan, "New dependencies")
RECORDED_DEPENDENCIES = {("app/package.json", name) for name in ("@anthropic-ai/claude-agent-sdk", "electron", "electron-builder", "marked", "typescript")}
BASE_BRANCHES = ("herdwright", "origin/herdwright", "main", "origin/main")
QA_REPORT = """# QA report: T9

URL: none
Branch: feature/export
Commit: abc1234
Console errors: none

## Cases
### 1. CSV downloads
Result: {result}
Evidence: none
Notes: the export server was not reachable

Verdict: {verdict}
"""
README_SENTENCES = (
    "A worker's first prompt names its hat's skills on either runtime, and `hw-employee skill show <name>` prints one",
    "`check-draft` refuses a review blocker that names no ground (`requirement`, `bug` or `rule <n>`)",
    "**The plan is test first.** It lists the existing behaviour to protect with the test that pins each, one new test",
)
# what the source text told an agent to do and a worker here must not: ask in a dialog, keep a second plan, hold back
# the commit, report in the chat only, wait for an approval in the chat, hand the review to a subagent
REMOVED = {
    "a built-in question tool": r"ask-the-user|askuserquestion|question tool|question dialog",
    "a second plan location": r"ai-workspace|addendum|changes/\S*plan\.md",
    "do not commit": r"(do not|don't|never) commit|without committing",
    "a chat-only report": r"in the chat|write no (report |findings )?file|report in chat",
    "waiting for approval in chat": r"wait(s|ing)? for (the user's |your |an )?approval|ask the user to approve|user approves",
    "the source's verdict words": r"request_changes|(?-i:\bAPPROVE\b)|awaiting-user",
    "a subagent": r"subagent",
    "one browser tool only": r"do not fall back",
}
NAMES = {
    "a ticket key": r"\b[A-Z]{2,10}-\d+\b",
    "an email address": r"[\w.+-]+@[\w-]+\.\w+",
    "a URL": r"https?://",
}


def skill_text(name, hat):
    return emp.skill_path(name, hat).read_text()


def shipped_texts():
    """Every skill and charter a hat session can read: {path relative to templates/: text}."""
    files = [p for root in (emp.HATS, emp.SHARED_SKILLS) for p in root.rglob("*.md")]
    return {str(p.relative_to(emp.HATS.parent)): p.read_text() for p in files}


def run(*argv):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = cli.main(list(argv))
    return code, out.getvalue()


class ListedAndShownTests(unittest.TestCase):
    def test_each_hat_lists_exactly_its_skills(self):
        for hat, skills in SKILLS.items():
            self.assertEqual(emp.load_manifest(hat)["skills"], skills, hat)
            self.assertEqual(emp.validate_manifest(emp.load_manifest(hat), emp.HATS / hat), [], hat)

    def test_the_analysis_skill_states_the_report_rules_and_plan_shape(self):
        """An analyst's report rules and plan shape live in its hat's skill, read when it applies, never in always-loaded text."""
        text = emp.skill_path("analysis", "analyst").read_text()
        for rule in (
            "bottom line first",
            "file:line",
            "commit",
            "log",
            "proven",
            "inferred",
            "## not established",
            "more access should check",
            "## questions",
            "## sources",
            "## evidence",
            "## out of scope",
            "## verifying a report",
            "confirmed",
            "not confirmed",
        ):
            self.assertIn(rule, text.lower(), rule)
        home = Path(_load.HOME)
        for always_loaded in (home / "manual.md", home / "AGENTS.md", home / "templates" / "worker-rules.md"):
            self.assertNotIn("Not established", always_loaded.read_text(), always_loaded.name)

    def test_skill_list_and_show_print_each_one(self):
        for hat, skills in SKILLS.items():
            listed = run("skill", "list", "--hat", hat)[1].split()
            for skill in skills:
                self.assertIn(skill, listed, f"{hat}/{skill}")
                code, out = run("skill", "show", skill, "--hat", hat)
                self.assertEqual(code, 0, f"{hat}/{skill}")
                self.assertEqual(out.rstrip(), skill_text(skill, hat).rstrip(), f"{hat}/{skill}")
                self.assertTrue(out.startswith(f"---\nname: {skill}\ndescription: "), f"{hat}/{skill}")

    def test_the_command_a_worker_runs_takes_the_hat_from_its_environment(self):
        for hat, skills in SKILLS.items():
            r = subprocess.run(
                [str(_load.HOME / "bin" / "hw-employee"), "skill", "show", skills[0]],
                capture_output=True,
                text=True,
                env={"PATH": "/usr/bin:/bin:/usr/local/bin", "HW_HAT": hat},
            )
            self.assertEqual((r.returncode, r.stdout.rstrip()), (0, skill_text(skills[0], hat).rstrip()), hat)


class FirstPromptTests(assign.AssignCase):
    """`bin/hw spawn` on each runtime, with herdr and the OpenCode server stubbed: the brief handover names the skills."""

    def assert_names_the_skills(self, hat, prompt):
        self.assertIn(f"You wear the {hat} hat. Skills load when they apply (`hw-employee skill show <name>`): {', '.join(SKILLS[hat])}. ", prompt, hat)
        lines = emp.finish_lines(hat)  # the exact command, so no worker reads `finish --help`
        self.assertEqual(len(lines), 2 if hat in emp.VERDICT_HATS else 1, hat)
        self.assertIn("Before HW:DONE run " + " or ".join(f"`{line}`" for line in lines) + ". ", prompt, hat)

    def setUp(self):
        super().setUp()  # the brief every hat is spawned on names an analyst's report and evidence folder too
        self.brief.write_text(
            self.brief.read_text() + f"\n## Report\n- Report: `{self.profile / 'briefs' / 'T20-api-report.md'}`\n"
            f"- Evidence folder: `{self.profile / '.cache' / 'evidence' / 'T20'}`\n"
        )

    def test_claude_code(self):
        for hat in SKILLS:
            sid = self.spawn(hat)
            self.assert_names_the_skills(hat, self.mock_prompt_worker.call_args.args[1])
            self.finish(sid)  # one build writes a worktree at a time

    def test_opencode(self):
        for hat in SKILLS:
            server = assign.FakeOpenCodeServer(self)  # each worker has its own server
            with patch.object(self.z, "opencode_api", side_effect=server):
                sid = self.spawn(hat, runtime="opencode")
            self.assert_names_the_skills(hat, server.prompts()[-1])
            self.finish(sid)
        self.mock_prompt_worker.assert_not_called()  # the brief went through the worker's server


class RemovedInstructionTests(unittest.TestCase):
    def test_no_shipped_text_carries_a_removed_instruction(self):
        for path, text in shipped_texts().items():
            for what, pattern in REMOVED.items():
                self.assertIsNone(re.search(pattern, text, re.I), f"{path}: {what}")

    def test_no_shipped_text_names_a_ticket_an_address_or_the_source(self):
        for path, text in shipped_texts().items():
            for what, pattern in NAMES.items():
                self.assertIsNone(re.search(pattern, text), f"{path}: {what}")

    def test_the_patterns_catch_the_source_wording(self):
        source = (
            "Ask with your ask-the-user tool (`AskUserQuestion` in Claude Code) and wait for the answer",
            "Change folder: `ai-workspace/changes/<slug>/`",
            "Do not commit.",
            "Report in the chat. Write no file",
            "the user approves each stage",
            "REQUEST_CHANGES",
            "Verdict: APPROVE",
            "`changes/<slug>/plan.md`",
            "Delegate to a subagent",
            "Do not fall back to anything else.",
        )
        for line in source:
            self.assertTrue([w for w, p in REMOVED.items() if re.search(p, line, re.I)], line)


class GuaranteeTests(unittest.TestCase):
    """The four things a worker does here that the source text contradicted, each stated by the skill that needs it."""

    def assert_says(self, name, hat, *phrases):
        text = skill_text(name, hat)
        for phrase in phrases:
            self.assertIn(phrase, text, f"{hat}/{name}")

    def test_one_plan_the_file_the_brief_names(self):
        self.assert_says(
            "implement",
            "build",
            "Write the plan file the brief names",
            "`hw-plan lint` must pass",
            "It\n   is the only plan",
            "tick the step and say where its evidence is",
        )

    def test_the_plan_and_the_build_work_test_first_from_one_plan(self):
        """The plan lists what the build then adds first: the tests that protect, and the tests that must fail."""
        for hat in ("plan", "build"):  # one copy: a plan session writes it, the build of a small task writes it itself
            self.assert_says(
                "plan-change",
                hat,
                "**Existing behaviour to protect.**",
                "every \"no test\" row gets a test to add that passes on today's code",
                "**New tests.** One row per requirement or scenario of the brief",
                "why it fails today",
                "`- [ ] 1. <step> — done when <check>. Tests: <names>.\n   ~<time>`",
                "`Tests: none`",
                "`hw-plan check <plan file>` must pass",
                "`hw-plan tick <plan> <n> --evidence \"<test name or commit>\"`",
                "`- [x] … Evidence: …`",
            )
        self.assertEqual(skill_text("plan-change", "plan"), skill_text("plan-change", "build"))
        self.assert_says(
            "implement",
            "build",
            "A plan session wrote the file the brief names: read it and follow it.",
            "a ticked step is done and its evidence is on its line, so do not redo it",
            "Add the tests the plan lists under \"Existing behaviour to protect\"",
            "The tests the plan lists under \"New tests\"",
            "`hw-plan tick <plan> <n> --evidence \"<test name or commit>\"`",
        )
        self.assertIn("You decide nothing the brief leaves open.", emp.hat_charter("plan"))
        brief = (_load.HOME / "templates" / "brief.md").read_text()
        self.assertIn("A plan session writes it and a build follows it; the build of a small task\n  writes it itself", brief)

    def test_questions_go_through_the_relay(self):
        for hat, name in (
            ("build", "implement"),
            ("build", "code-rules"),
            ("build", "completion-evidence"),
            ("review", "review-maintainability"),
            ("qa", "qa-web"),
        ):
            self.assert_says(name, hat, "`HW:QUESTION`")
        self.assert_says("implement", "build", "What an existing convention of the codebase settles, you decide.")

    def test_a_build_commits_and_a_review_changes_nothing(self):
        self.assert_says("implement", "build", "Commit on your branch", "`HW:DONE`")
        self.assert_says("review-maintainability", "review", "change no file", "Never post it anywhere.")

    def test_review_and_qa_end_in_the_checked_file_and_finish(self):
        self.assert_says("review-maintainability", "review", "`hw-review check-draft`", "Verdict: clean | blockers", "`hw-employee finish --verdict ...`")
        self.assert_says("qa-web", "qa", "`hw-qa report-check <dir>` must pass before `hw-employee finish`")
        self.assert_says("completion-evidence", "qa", "`clean`", "`blockers`", "`HW:BLOCKED`")
        # a QA whose environment is down read both "blocked case → blockers" and "unavailable → HW:BLOCKED"
        self.assert_says(
            "completion-evidence",
            "qa",
            "A QA that could not run a case (its environment is down, a login is "
            "missing) records the case as\n  blocked and gives `blockers`; `HW:BLOCKED` is for a QA that could "
            "write no report at all.",
        )


class ContentTests(unittest.TestCase):
    def test_the_code_rules_are_numbered_and_each_has_a_check_and_an_example(self):
        text = skill_text("code-rules", "build")
        rows = re.findall(r"^\| (\d+) \| (.+?) \| (.+?) \|$", text, re.M)
        self.assertEqual([int(n) for n, _, _ in rows], list(range(1, RULE_COUNT + 1)))
        self.assertTrue(all(rule.strip() and check.strip() for _, rule, check in rows))
        examples = re.findall(r"^(\d+)\. Bad: .+ Good: .+$", text, re.M)
        self.assertEqual([int(n) for n in examples], list(range(1, RULE_COUNT + 1)))
        self.assertEqual(skill_text("code-rules", "review"), text)  # author and reviewer read one copy

    def test_test_first_is_asked_where_the_repository_has_tests(self):
        text = skill_text("implement", "build")
        self.assertIn("Where the repository has tests, work test first:", text)
        self.assertIn("Where\nthe repository has no tests for the code you change, say so in your report", text)

    def test_a_repository_without_tests_is_not_blocked_for_lacking_them(self):
        """What the build skill tells the builder to do, no reviewer may block: every statement of the ground agrees."""
        self.assertIn("say so in your report instead of inventing a test framework", skill_text("implement", "build"))
        text = skill_text("review-maintainability", "review")
        self.assertIn(
            "Where the repository has\n   tests, a requirement without one is a finding. Where it has none "
            "for the changed code, that is no finding: list the\n   requirement under not checked, as "
            "`not-applicable`, and say the repository has no tests.",
            text,
        )
        self.assertIn("- `Ground: requirement`: where the repository has tests, a requirement of the brief has no passing test; or", text)
        self.assertIn("where the repository has tests, a requirement\nwithout a passing test", emp.hat_charter("review"))
        self.assertIn("where the repository has tests, a requirement without a passing test", review.__doc__)
        self.assertIn("Where the repository has no tests for the changed code, say so; that alone fails nothing.", skill_text("completion-evidence", "review"))
        for path, text in shipped_texts().items():  # no text left that blocks on a missing test without the condition
            for m in re.finditer(r"(?:requirement[^.]*?|\bA requirement )without (?:one|a passing test)", text):
                self.assertRegex(text[max(0, m.start() - 60) : m.start() + 12], r"(?i)where the repository has\s+tests", path)

    def test_qa_keeps_its_browser_tools_and_acts_like_a_user(self):
        text = skill_text("qa-web", "qa")
        self.assertIn("use `playwright-cli`, or `agent-browser`", text)
        self.assertIn("`playwright-cli`, or `agent-browser` as fallback", emp.hat_charter("qa"))
        for phrase in ("## Act like a user", "never by CSS or XPath selectors", "Judge it only by what is on screen"):
            self.assertIn(phrase, text)


class UnfinishedWorkTests(unittest.TestCase):
    """How the completion-evidence skill reports a review or QA that could not finish is what the scripts accept."""

    def test_the_skill_says_what_the_scripts_accept(self):
        text = skill_text("completion-evidence", "review")
        self.assertEqual(text, skill_text("completion-evidence", "qa"))
        self.assertIn(
            "- `blockers`, with the findings file, is for what was checked and failed: in a review a "
            "`[blocker]` finding, in QA a\n  case that failed or is blocked.",
            text,
        )
        self.assertIn("- A review that could not be completed, with no `[blocker]` found, gives no verdict: `HW:BLOCKED` or `HW:QUESTION`,\n  as below.", text)
        self.assertNotIn("Anything else is `blockers`", text)

    def test_a_review_with_work_left_and_no_blocker_cannot_say_blockers(self):
        draft = "## Not checked\n- the migration on a real database: required, no database here\n\nVerdict: blockers\n"
        self.assertEqual(review.check_draft(draft)["problems"], ["verdict is blockers but no finding is a blocker"])

    def test_a_qa_with_a_case_it_could_not_run_says_blockers(self):
        def verdict_problems(result, verdict):
            report = QA_REPORT.format(result=result, verdict=verdict)
            return [p for p in qa.check_report(report, Path("."))["problems"] if p.startswith("verdict is")]

        self.assertEqual(verdict_problems("blocked", "blockers"), [])
        self.assertEqual(verdict_problems("blocked", "clean"), ["verdict is clean but a case failed or is blocked"])
        self.assertEqual(verdict_problems("pass", "blockers"), ["verdict is blockers but no case failed or is blocked"])


def own_change(repo, bases=BASE_BRANCHES):
    """The diff of the checkout's own core change (`profile/` left out): its working tree against where it forked from the first base branch
    found (None when there is none). Once the change is merged HEAD is that fork point, so the diff would be empty and
    prove nothing: the last change merged (from HEAD's first parent) is read instead. A root commit has no first
    parent and so no change to read: None, so the caller skips rather than passes on an empty diff."""
    git = lambda *args: subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True)
    base = next((b for b in bases if git("rev-parse", "--verify", "--quiet", b).returncode == 0), None)
    if base is None:
        return None
    fork = git("merge-base", "HEAD", base).stdout.strip()
    if fork == git("rev-parse", "HEAD").stdout.strip():
        parent = git("rev-parse", "--verify", "--quiet", "HEAD^1")
        if parent.returncode:
            return None
        fork = parent.stdout.strip()
    return git("diff", fork, "--", ".", ":(exclude)profile").stdout  # core's change: a profile branch also tracks profile/


class OwnDiffTests(unittest.TestCase):
    """This repository's own change passes the code rules a script can check."""

    def test_the_own_change_is_read_before_and_after_it_is_merged(self):
        """After the merge the check compared HEAD with itself and passed on an empty diff."""
        with tempfile.TemporaryDirectory() as tmp:
            git = lambda *a: subprocess.run(["git", "-C", tmp, *a], check=True, capture_output=True, text=True)
            git("init", "-q", "-b", "herdwright")
            git("config", "user.email", "t@t")
            git("config", "user.name", "t")
            (Path(tmp) / "a.py").write_text("x = 1\n")
            git("add", ".")
            git("commit", "-qm", "init")
            git("checkout", "-qb", "feature")
            (Path(tmp) / "a.py").write_text("x = 1\nbreakpoint()\n")
            git("commit", "-qam", "change")
            kinds = lambda: [f["kind"] for f in review.analyze(own_change(tmp, ("herdwright",)))["debug_leftovers"]]
            self.assertEqual(kinds(), ["debugger"])  # on the branch
            git("checkout", "-q", "herdwright")
            git("merge", "-q", "--no-ff", "-m", "merge", "feature")
            self.assertEqual(kinds(), ["debugger"])  # merged: HEAD is the base branch
            git("checkout", "-q", "--orphan", "fresh")
            git("commit", "-qm", "root")
            self.assertIsNone(own_change(tmp, ("fresh",)))  # a root commit on its base: nothing to read, not an empty pass
        self.assertIsNone(own_change(_load.HOME, ("no-such-branch",)))

    def test_rule_11_asks_what_this_repository_does(self):
        row = re.search(r"^\| 11 \| (.+?) \| (.+?) \|$", skill_text("code-rules", "build"), re.M)
        self.assertEqual(
            row.groups(),
            (
                "A comment only explains a why the code cannot show.",
                "No new comment restates what its code does. Where a ticket, the brief or the user is the source of the why, the comment names it.",
            ),
        )

    def test_the_change_on_this_branch_passes_the_script_checked_rules(self):
        """Reads the tracked files only: a file never added is not in the diff. A dependency a brief records is
        allowed by rule 13; one would have to be listed here."""
        rows = dict(re.findall(r"^\| (\d+) \| (.+?) \| .+? \|$", skill_text("code-rules", "build"), re.M))
        for number, (words, _) in SCRIPT_CHECKED_RULES.items():
            self.assertIn(words, rows[str(number)], number)
        diff = own_change(_load.HOME)
        if diff is None:
            self.skipTest("no base branch in this checkout")
        facts = review.analyze(diff)
        leftovers = [f for f in facts["debug_leftovers"] if f["kind"] != "print("]
        unrecorded = [d for d in facts["new_dependencies"] if (d["file"], d["name"]) not in RECORDED_DEPENDENCIES]
        for number, (_, fact) in SCRIPT_CHECKED_RULES.items():
            found = leftovers if fact == "debug_leftovers" else unrecorded if fact == "new_dependencies" else facts[fact]
            self.assertEqual(found, [], f"rule {number}")


class BlockerDefinitionTests(unittest.TestCase):
    """One definition, stated by the review skill, the review hat and `hw-review`, and read by `check-draft`."""

    def test_the_skill_names_the_grounds_check_draft_accepts(self):
        text = skill_text("review-maintainability", "review")
        grounds = re.findall(r"^- `(Ground: [^`]+)`: ", text, re.M)
        self.assertEqual(grounds, ["Ground: requirement", "Ground: bug", "Ground: rule <n>"])
        for ground in grounds:
            self.assertTrue(review.GROUND.search(ground.replace("<n>", "7")), ground)
            self.assertIn(ground.split(": ")[1].split()[0], review.__doc__)
        self.assertIn("Only an objective failure is a `[blocker]`", text)
        self.assertIn("are never a\n`[blocker]`", text)

    def test_the_hat_and_hw_review_state_the_same_definition(self):
        self.assertIn("Only an objective failure is a blocker", emp.hat_charter("review"))
        self.assertIn("Only an objective failure is a blocker", review.__doc__)

    def test_the_draft_the_skill_shows_passes_check_draft(self):
        text = skill_text("review-maintainability", "review")
        draft = re.search(r"```\n(- \[blocker\].*?)```", text, re.S).group(1)
        result = review.check_draft(draft.replace("clean | blockers", "blockers"))
        self.assertEqual((result["problems"], result["findings"], result["verdict"]), ([], 2, "blockers"))
        self.assertEqual({f for f in re.findall(r"\[([a-z-]+)\]", text)} - {"blocker", "should-fix", "nit"}, set())

    def test_no_shipped_text_sets_a_score_threshold(self):
        for path, text in shipped_texts().items():
            self.assertIsNone(re.search(r"\d\s*/\s*10\b|\bscore\b", text, re.I), path)


class ReadmeTests(unittest.TestCase):
    def test_the_readme_says_only_what_the_tests_above_prove(self):
        readme = "\n".join((_load.HOME / doc).read_text() for doc in ("README.md", "docs/reference.md"))
        for sentence in README_SENTENCES:
            self.assertIn(sentence, readme)
        lines = [
            ln
            for ln in readme.splitlines()
            if re.search(
                r"code[- ]rules|completion[- ]evidence|test[- ]first|"
                r"act like a user|review blocker|worker skill|hat's skills",
                ln,
                re.I,
            )
            and not ln.lstrip().startswith("<!--")
        ]  # a comment names the tests behind a line: test_readme_claims.py
        for line in lines:
            self.assertTrue([s for s in README_SENTENCES if s in line], line)


if __name__ == "__main__":
    unittest.main()
