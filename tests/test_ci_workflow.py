"""The pull-request checks workflow (.github/workflows/checks.yml) is the one CONTRIBUTING.md describes: it runs on every
pull request to main, as five jobs with fixed names (the maintainer makes them required), reads no secret, gives the
pull request no write access, and pins every action and tool it downloads.

The workflow is read as text: the standard library has no YAML parser, and the file keeps to a flat layout (a job's
keys at four spaces, its steps below `steps:`) that these tests rely on."""

import re
import unittest
from pathlib import Path

HOME = Path(__file__).resolve().parents[1]
WORKFLOW = HOME / ".github" / "workflows" / "checks.yml"
JOBS = ("format", "lint", "typecheck", "tests", "secrets")
FULL_SHA = re.compile(r"^[0-9a-f]{40}$")
EXACT_VERSION = re.compile(r"(==|@)\d+\.\d+\.\d+")


def jobs(text):
    """Each job's text under `jobs:`, by its name (a key at two spaces)."""
    body = text.split("\njobs:\n", 1)[1]
    parts = re.split(r"(?m)^  ([a-z0-9_-]+):\s*$", body)
    return dict(zip(parts[1::2], parts[2::2]))


def run_lines(text):
    """Every shell line a `run:` step holds, one-line and block form."""
    lines, block = [], None
    for line in text.splitlines():
        stripped = line.strip()
        if block is not None:
            if stripped and len(line) - len(line.lstrip()) > block:
                lines.append(stripped)
                continue
            block = None
        match = re.match(r"(\s*)(?:- )?run:\s*(.*)$", line)
        if match:
            if match.group(2) in ("|", ">", "|-", ">-"):
                block = len(match.group(1))
            else:
                lines.append(match.group(2))
    return lines


class ChecksWorkflow(unittest.TestCase):
    def setUp(self):
        self.assertTrue(WORKFLOW.is_file(), f"{WORKFLOW.relative_to(HOME)} does not exist")
        self.text = WORKFLOW.read_text()
        self.jobs = jobs(self.text)

    def test_runs_on_pull_requests_to_main(self):
        self.assertRegex(self.text, r"(?m)^on:\n  pull_request:\n    branches: \[main\]$")
        self.assertNotIn("pull_request_target", self.text)

    def test_installs_the_app_then_runs_the_full_suite(self):
        contributing = (HOME / "CONTRIBUTING.md").read_text()
        command = re.search(r"Run `([^`]*run_parallel\.py)`", contributing).group(1)  # `cd tests && python3 -B run_parallel.py`
        lines = run_lines(self.jobs["tests"])
        install = lines.index("npm --prefix app ci")
        self.assertEqual(command, "cd tests && python3 -B run_parallel.py")
        self.assertIn(command, lines[install + 1 :], "the suite runs after the app's packages are installed")

    def test_checkout_has_history_and_tags(self):
        # the saved-old-profile upgrade tests (T478) build old profiles from the v0.1.0 and v0.2.0 tags
        # lint needs the base commit for `git diff --check`, secrets scans the pull request's commits
        for name in ("lint", "secrets", "tests"):
            self.assertRegex(self.jobs[name], r"actions/checkout@[^\n]*\n\s+with:\n\s+fetch-depth: 0\n", f"job {name} has no full checkout")

    def test_no_secrets_read_only_bounded_and_no_injection(self):
        self.assertNotIn("secrets.", self.text)
        self.assertRegex(self.text, r"(?m)^permissions:\n  contents: read\n")
        for name, job in self.jobs.items():
            self.assertRegex(job, r"(?m)^    timeout-minutes: \d+$", f"job {name} has no timeout-minutes")
        for line in run_lines(self.text):
            self.assertNotIn("${{ github.", line, "a branch or title is attacker-chosen text: pass it through env:")

    def test_every_action_and_tool_is_pinned(self):
        uses = re.findall(r"(?m)^\s*(?:- )?uses:\s*(\S+)(.*)$", self.text)
        self.assertTrue(uses)
        for action, rest in uses:
            sha = action.split("@", 1)[1] if "@" in action else ""
            self.assertRegex(sha, FULL_SHA, f"{action} is not pinned to a full commit")
            self.assertRegex(rest, r"#\s*v?\d", f"{action} lacks its version in a trailing comment")
        for line in run_lines(self.text):
            if re.search(r"\bpip install\b|\bnpx\b", line):
                self.assertRegex(line, EXACT_VERSION, f"`{line}` does not name an exact version")

    def test_the_five_jobs_run_their_commands(self):
        self.assertEqual(tuple(self.jobs), JOBS)
        commands = {name: "\n".join(run_lines(job)) for name, job in self.jobs.items()}
        for name, expected in {
            "format": ("ruff format --check", "prettier"),
            "lint": ("ruff check", "compileall", "shellcheck", "actionlint", "git diff --check"),
            "typecheck": ("npm --prefix app ci", "npm --prefix app run typecheck"),
            "tests": ("npm --prefix app ci", "cd tests && python3 -B run_parallel.py"),
            "secrets": ("gitleaks",),
        }.items():
            for command in expected:
                self.assertIn(command, commands[name], f"job {name} does not run `{command}`")
        self.assertIn("--check", commands["format"])


if __name__ == "__main__":
    unittest.main()
