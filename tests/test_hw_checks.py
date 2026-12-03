import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import _load

checks = _load.load("hw-checks")


class ChecksTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repo = Path(self.tmp.name) / "fake"
        (self.repo / "sub").mkdir(parents=True)
        self.repos = {"fake": {"path": str(self.repo), "checks": {
            "lint": "echo linting && true",
            "types": {"cmd": "echo bad type >&2; exit 3", "timeout": 5},
            "test": {"cmd": "pwd", "cwd": "sub"}}}}

    def run_main(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with patch.object(checks.hwlib, "projects", return_value=self.repos), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = checks.main(list(argv))
        return code, out.getvalue(), err.getvalue()

    def test_stops_at_first_failure_and_shows_the_tail(self):
        code, out, _ = self.run_main("run", "fake")
        self.assertEqual(code, 1)
        self.assertIn("PASS lint", out)
        self.assertIn("FAIL types", out)
        self.assertIn("bad type", out)
        self.assertIn("skipped after the first failure: test", out)
        self.assertIn("CHECKS FAILED", out)

    def test_keep_going_runs_all_and_cwd_is_honoured(self):
        code, out, _ = self.run_main("run", "fake", "--keep-going")
        self.assertEqual(code, 1)
        self.assertIn(f"PASS test", out)
        report = json.loads(self.run_main("run", "fake", "--keep-going", "--json")[1])
        self.assertEqual([r["ok"] for r in report["results"]], [True, False, True])
        self.assertEqual(report["results"][1]["exit"], 3)
        self.assertTrue(report["results"][2]["tail"][0].endswith("/sub"))

    def test_only_selects_checks_and_all_pass_exits_zero(self):
        code, out, _ = self.run_main("run", "fake", "--only", "lint,test")
        self.assertEqual(code, 0)
        self.assertIn("all checks passed", out)
        code, _, err = self.run_main("run", "fake", "--only", "nope")
        self.assertEqual(code, 2)
        self.assertIn("no such check: nope", err)

    def test_dir_overrides_the_repo_folder(self):
        wt = Path(self.tmp.name) / "wt"
        wt.mkdir()
        self.repos["fake"]["checks"] = {"where": "pwd"}
        code, out, _ = self.run_main("run", "fake", "--dir", str(wt), "--json")
        self.assertEqual(code, 0)
        self.assertTrue(json.loads(out)["results"][0]["tail"][0].endswith("/wt"))

    def test_dir_without_clone_runs_in_place_and_makes_no_clone(self):
        wt = Path(self.tmp.name) / "wt"
        wt.mkdir()
        (wt / "file.txt").write_text("unchanged\n")
        scratch = Path(self.tmp.name) / "scratch"
        scratch.mkdir()
        self.repos["fake"]["checks"] = {"where": "pwd && cat file.txt"}
        with patch.dict(checks.os.environ, {"HW_SCRATCH": str(scratch), "TMPDIR": str(scratch)}), \
                patch.object(tempfile, "tempdir", str(scratch)):
            code, out, _ = self.run_main("run", "fake", "--dir", str(wt), "--json")
        self.assertEqual(code, 0)
        tail = json.loads(out)["results"][0]["tail"]
        self.assertTrue(tail[0].endswith("/wt"))
        self.assertEqual(tail[1], "unchanged")
        self.assertEqual(list(scratch.iterdir()), [])
        self.assertEqual(sorted(p.name for p in wt.iterdir()), ["file.txt"])

    def test_a_check_is_run_so_that_python_writes_no_bytecode_into_the_worktree(self):
        """Herdwright's own check command left `__pycache__/` in the worktree it then found unclean."""
        self.repos["fake"]["checks"] = {"test": "python3 -c 'import sys; print(sys.dont_write_bytecode)'"}
        code, out, _ = self.run_main("run", "fake", "--json")
        self.assertEqual(json.loads(out)["results"][0]["tail"], ["True"])

    def test_timeout_is_reported_as_a_failure(self):
        self.repos["fake"]["checks"] = {"slow": {"cmd": "sleep 5", "timeout": 1}}
        code, out, _ = self.run_main("run", "fake")
        self.assertEqual(code, 1)
        self.assertIn("timed out after 1s", out)

    def test_config_errors_exit_two(self):
        self.assertEqual(self.run_main("run", "nope")[0], 2)
        self.repos["fake"].pop("checks")
        code, _, err = self.run_main("run", "fake")
        self.assertEqual(code, 2)
        self.assertIn("no `checks` block", err)
        self.repos["fake"]["checks"] = {"x": {"cwd": "sub"}}
        self.assertIn("no command", self.run_main("show", "fake")[2])

    def test_a_child_left_running_by_a_check_neither_stalls_it_nor_outlives_it(self):
        """A test runner left worker processes behind that held the output open: hw-checks waited on them forever."""
        pidfile = Path(self.tmp.name) / "child.pid"
        self.repos["fake"]["checks"] = {"spawns": {"cmd": f"sleep 30 & echo $! > {pidfile}; echo started", "timeout": 20}}
        started = time.monotonic()
        code, out, _ = self.run_main("run", "fake")
        self.assertLess(time.monotonic() - started, 10)
        self.assertEqual(code, 0, out)
        with self.assertRaises(ProcessLookupError):
            os.kill(int(pidfile.read_text()), 0)

    def test_missing_cwd_fails_clearly_and_show_lists_checks(self):
        self.repos["fake"]["checks"] = {"x": {"cmd": "true", "cwd": "gone"}}
        code, out, _ = self.run_main("run", "fake")
        self.assertEqual(code, 1)
        self.assertIn("working directory not found", out)
        self.assertIn("x: true  (in gone)", self.run_main("show", "fake")[1])

    def skip_setup(self):
        """A `setup` check that skips while its lockfile is unchanged; each real run appends to runs.log."""
        state = patch.object(checks, "STATE_DIR", Path(self.tmp.name) / "state")
        state.start()
        self.addCleanup(state.stop)
        (self.repo / "sub" / "lock.txt").write_text("v1\n")
        self.repos["fake"]["checks"] = {
            "setup": {"cmd": "echo ran >> ../runs.log", "cwd": "sub", "skip_unchanged": "lock.txt"},
            "test": "true"}
        return self.repo / "runs.log"

    def test_skip_unchanged_skips_a_passed_check_while_its_files_are_unchanged(self):
        runs = self.skip_setup()
        self.assertEqual(self.run_main("run", "fake")[0], 0)
        code, out, _ = self.run_main("run", "fake")
        self.assertEqual(code, 0, out)
        self.assertIn("SKIP setup: lock.txt unchanged since it last passed here", out)
        self.assertIn("PASS test", out)
        self.assertEqual(runs.read_text().splitlines(), ["ran"])
        report = json.loads(self.run_main("run", "fake", "--json")[1])
        self.assertEqual([(r["name"], r["ok"], r.get("unchanged", False)) for r in report["results"]],
                         [("setup", True, True), ("test", True, False)])

    def test_skip_unchanged_reruns_when_a_file_or_the_command_changes(self):
        runs = self.skip_setup()
        self.run_main("run", "fake")
        (self.repo / "sub" / "lock.txt").write_text("v2\n")
        self.run_main("run", "fake")
        self.assertEqual(len(runs.read_text().splitlines()), 2)
        self.repos["fake"]["checks"]["setup"]["cmd"] = "echo ran again >> ../runs.log"
        self.run_main("run", "fake")
        self.assertEqual(len(runs.read_text().splitlines()), 3)
        (self.repo / "sub" / "lock.txt").unlink()
        self.run_main("run", "fake")
        self.assertEqual(len(runs.read_text().splitlines()), 4)

    def test_skip_unchanged_is_per_folder_and_never_skips_after_a_failure(self):
        runs = self.skip_setup()
        self.run_main("run", "fake")
        other = Path(self.tmp.name) / "other"
        (other / "sub").mkdir(parents=True)
        (other / "sub" / "lock.txt").write_text("v1\n")
        self.run_main("run", "fake", "--dir", str(other))
        self.assertEqual((other / "runs.log").read_text().splitlines(), ["ran"])
        self.repos["fake"]["checks"]["setup"]["cmd"] = "exit 1"
        (self.repo / "sub" / "lock.txt").write_text("v3\n")
        self.assertEqual(self.run_main("run", "fake")[0], 1)
        self.assertEqual(self.run_main("run", "fake")[0], 1)
        self.assertEqual(runs.read_text().splitlines(), ["ran"])

    def test_skip_unchanged_must_name_files(self):
        self.repos["fake"]["checks"] = {"setup": {"cmd": "true", "skip_unchanged": []}}
        code, _, err = self.run_main("run", "fake")
        self.assertEqual(code, 2)
        self.assertIn("skip_unchanged", err)


FAKE_NVM = """nvm() {
  [ "$1" = which ] || return 3
  bin="$NVM_DIR/versions/node/v$2/bin"
  if [ -x "$bin/node" ]; then echo "$bin/node"; else echo "N/A: version \\"$2\\" is not yet installed." >&2; return 1; fi
}
"""
FAKE_TOOL = """#!/bin/sh
echo "$(basename "$0") $*" >> "$HW_TEST_LOG"
exit "${HW_TEST_INSTALL_EXIT:-0}"
"""


def git(path, *args):
    subprocess.run(["git", "-C", str(path), "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false",
                    *args], check=True, capture_output=True, text=True)


def git_out(path, *args):
    return subprocess.run(["git", "-C", str(path), *args], check=True, capture_output=True, text=True).stdout


class CloneTests(unittest.TestCase):
    """--ref/--clone: check a fresh clone at a ref, with the repo's node version, never touching the source."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.src = self.root / "src"
        self.src.mkdir()
        git(self.src, "init", "-q", "-b", "main")
        (self.src / "ver.txt").write_text("one\n")
        (self.src / ".nvmrc").write_text("20.1.0\n")
        (self.src / "package.json").write_text("{}\n")
        (self.src / "pnpm-lock.yaml").write_text("lockfileVersion: '9.0'\n")
        git(self.src, "add", "-A")
        git(self.src, "commit", "-q", "-m", "one")
        self.first = git_out(self.src, "rev-parse", "HEAD").strip()
        (self.src / "ver.txt").write_text("two\n")
        git(self.src, "commit", "-q", "-am", "two")
        self.nvm = self.root / "nvm"
        for version in ("20.1.0", "21.0.0"):
            bin_dir = self.nvm / "versions" / "node" / f"v{version}" / "bin"
            bin_dir.mkdir(parents=True)
            self.tool(bin_dir / "node", f"#!/bin/sh\necho v{version}\n")
            for name in ("pnpm", "npm", "corepack"):
                self.tool(bin_dir / name, FAKE_TOOL)
        (self.nvm / "nvm.sh").write_text(FAKE_NVM)
        self.scratch = self.root / "scratch"
        self.scratch.mkdir()
        self.log = self.root / "install.log"
        self.repos = {"fake": {"path": str(self.src), "checks": {
            "show": "cat ver.txt && node --version && command -v node"}}}
        self.env = {"NVM_DIR": str(self.nvm), "HW_SCRATCH": str(self.scratch), "HW_TEST_LOG": str(self.log)}

    @staticmethod
    def tool(path, text):
        path.write_text(text)
        path.chmod(0o755)

    def run_main(self, *argv, env=None):
        out, err = io.StringIO(), io.StringIO()
        with patch.object(checks.hwlib, "projects", return_value=self.repos), \
                patch.dict(os.environ, env if env is not None else self.env), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = checks.main(list(argv))
        return code, out.getvalue(), err.getvalue()

    def run_json(self, *argv, env=None):
        code, out, err = self.run_main(*argv, "--json", env=env)
        return code, (json.loads(out) if out.strip() else None), err

    def installs(self):
        return self.log.read_text().splitlines() if self.log.exists() else []

    def test_clone_runs_the_checks_at_the_given_ref(self):
        code, report, _ = self.run_json("run", "fake", "--ref", self.first, "--clone")
        self.assertEqual(code, 0, report)
        self.assertEqual(report["results"][-1]["tail"][0], "one")
        code, report, _ = self.run_json("run", "fake", "--ref", "main", "--clone")
        self.assertEqual(report["results"][-1]["tail"][0], "two")

    def test_clone_leaves_the_source_checkout_untouched(self):
        before = (git_out(self.src, "rev-parse", "HEAD"), git_out(self.src, "branch", "--show-current"),
                  git_out(self.src, "status", "--porcelain", "--ignored"), sorted(p.name for p in self.src.iterdir()))
        code, _, _ = self.run_main("run", "fake", "--ref", self.first, "--clone")
        self.assertEqual(code, 0)
        after = (git_out(self.src, "rev-parse", "HEAD"), git_out(self.src, "branch", "--show-current"),
                 git_out(self.src, "status", "--porcelain", "--ignored"), sorted(p.name for p in self.src.iterdir()))
        self.assertEqual(before, after)

    def test_clone_puts_the_nvmrc_node_first_on_path_for_install_and_checks(self):
        code, report, _ = self.run_json("run", "fake", "--ref", "main", "--clone")
        self.assertEqual(code, 0, report)
        tail = report["results"][-1]["tail"]
        self.assertEqual(tail[1], "v20.1.0")
        self.assertEqual(tail[2], str(self.nvm / "versions/node/v20.1.0/bin/node"))

    def test_clone_installs_with_the_frozen_lockfile_command(self):
        code, report, _ = self.run_json("run", "fake", "--ref", "main", "--clone")
        self.assertEqual(code, 0, report)
        self.assertEqual([r["name"] for r in report["results"]], ["install", "show"])
        self.assertEqual(self.installs(), ["pnpm install --frozen-lockfile"])
        (self.src / "package.json").write_text('{"packageManager": "pnpm@12.16.1"}\n')
        git(self.src, "commit", "-q", "-am", "pin pnpm")
        self.run_json("run", "fake", "--ref", "main", "--clone")
        self.assertEqual(self.installs()[-1], "corepack pnpm install --frozen-lockfile")
        git(self.src, "rm", "-q", "pnpm-lock.yaml")
        (self.src / "package-lock.json").write_text("{}\n")
        (self.src / "package.json").write_text("{}\n")
        git(self.src, "add", "-A")
        git(self.src, "commit", "-q", "-m", "npm")
        self.run_json("run", "fake", "--ref", "main", "--clone")
        self.assertEqual(self.installs()[-1], "npm ci")

    def test_clone_with_a_malformed_package_json_fails_clearly(self):
        for text in ("{ not json\n", "[]\n"):
            (self.src / "package.json").write_text(text)
            git(self.src, "commit", "-q", "-am", "broken package.json")
            code, _, err = self.run_main("run", "fake", "--ref", "main", "--clone")
            self.assert_fails_before_any_check(code, err, "package.json", "not a JSON object")
            self.assertNotIn("Traceback", err)

    def test_clone_install_uses_the_largest_check_timeout(self):
        self.repos["fake"]["checks"] = {"quick": "true", "slow": {"cmd": "true", "timeout": 900}}
        seen = []
        real = checks.run_check
        with patch.object(checks, "run_check", lambda c, *rest, **kw: seen.append((c["name"], c["timeout"])) or real(c, *rest, **kw)):
            code, report, _ = self.run_json("run", "fake", "--ref", "main", "--clone", "--timeout", "30")
        self.assertEqual(code, 0, report)
        self.assertEqual(seen[0], ("install", 900))
        self.repos["fake"]["checks"] = {"quick": "true"}
        seen.clear()
        with patch.object(checks, "run_check", lambda c, *rest, **kw: seen.append((c["name"], c["timeout"])) or real(c, *rest, **kw)):
            self.run_json("run", "fake", "--ref", "main", "--clone", "--timeout", "30")
        self.assertEqual(seen[0], ("install", None))  # None: the run's --timeout

    def test_failed_install_is_reported_and_skips_the_checks(self):
        code, report, _ = self.run_json("run", "fake", "--ref", "main", "--clone", "--keep-going",
                                        env=self.env | {"HW_TEST_INSTALL_EXIT": "4"})
        self.assertEqual(code, 1)
        self.assertEqual([(r["name"], r["ok"]) for r in report["results"]], [("install", False)])
        self.assertEqual(report["skipped"], ["show"])

    def assert_fails_before_any_check(self, code, err, *phrases):
        self.assertEqual(code, 2, err)
        for phrase in phrases:
            self.assertIn(phrase, err)
        self.assertEqual(self.installs(), [])
        self.assertEqual(list(self.scratch.iterdir()), [])

    def test_clone_without_nvm_fails_clearly(self):
        code, _, err = self.run_main("run", "fake", "--ref", "main", "--clone",
                                     env=self.env | {"NVM_DIR": str(self.root / "no-nvm")})
        self.assert_fails_before_any_check(code, err, "nvm", "20.1.0")

    def test_clone_with_an_uninstalled_node_version_fails_clearly(self):
        (self.src / ".nvmrc").write_text("19.9.9\n")
        git(self.src, "commit", "-q", "-am", "old node")
        code, _, err = self.run_main("run", "fake", "--ref", "main", "--clone")
        self.assert_fails_before_any_check(code, err, "nvm install 19.9.9")

    def test_clone_prefers_the_repo_node_value_over_nvmrc(self):
        self.repos["fake"]["node"] = "21.0.0"
        code, report, _ = self.run_json("run", "fake", "--ref", "main", "--clone")
        self.assertEqual(code, 0, report)
        self.assertEqual(report["results"][-1]["tail"][1], "v21.0.0")

    def test_clone_uses_the_repo_node_value_without_nvmrc(self):
        git(self.src, "rm", "-q", ".nvmrc")
        git(self.src, "commit", "-q", "-m", "no nvmrc")
        self.repos["fake"]["node"] = "21.0.0"
        code, report, _ = self.run_json("run", "fake", "--ref", "main", "--clone")
        self.assertEqual(code, 0, report)
        self.assertEqual(report["results"][-1]["tail"][1], "v21.0.0")

    def test_clone_without_any_node_version_in_a_node_repo_fails_clearly(self):
        git(self.src, "rm", "-q", ".nvmrc")
        git(self.src, "commit", "-q", "-m", "no nvmrc")
        code, _, err = self.run_main("run", "fake", "--ref", "main", "--clone")
        self.assert_fails_before_any_check(code, err, "`node`", "projects.json", ".nvmrc")

    def test_clone_of_a_repo_without_package_json_skips_node_and_install(self):
        git(self.src, "rm", "-q", "package.json", "pnpm-lock.yaml", ".nvmrc")
        git(self.src, "commit", "-q", "-m", "not node")
        self.repos["fake"]["checks"] = {"show": "cat ver.txt"}
        code, report, _ = self.run_json("run", "fake", "--ref", "main", "--clone",
                                        env=self.env | {"NVM_DIR": str(self.root / "no-nvm")})
        self.assertEqual(code, 0, report)
        self.assertEqual([r["name"] for r in report["results"]], ["show"])
        self.assertEqual(self.installs(), [])

    def test_clone_is_removed_after_the_run_even_when_a_check_fails(self):
        self.repos["fake"]["checks"] = {"fail": "exit 1"}
        code, _, _ = self.run_main("run", "fake", "--ref", "main", "--clone")
        self.assertEqual(code, 1)
        self.assertEqual(list(self.scratch.iterdir()), [])

    def test_a_terminated_run_still_removes_its_clone(self):
        self.repos["fake"]["checks"] = {"slow": "sleep 30"}
        config = self.root / "repos.json"
        config.write_text(json.dumps(self.repos))
        driver = ("import json, sys; from importlib.machinery import SourceFileLoader; "
                  "from importlib.util import module_from_spec, spec_from_loader; sys.path.insert(0, sys.argv[1] + '/lib'); "
                  "loader = SourceFileLoader('hw_checks', sys.argv[1] + '/hw-checks'); "
                  "c = module_from_spec(spec_from_loader(loader.name, loader)); loader.exec_module(c); "
                  "c.hwlib.projects = lambda: json.load(open(sys.argv[2])); sys.exit(c.main(sys.argv[3:]))")
        proc = subprocess.Popen([sys.executable, "-c", driver, str(_load.HOME / "bin"), str(config), "run", "fake",
                                 "--ref", "main", "--clone"], env=os.environ | self.env,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        deadline = time.monotonic() + 15
        while not (list(self.scratch.iterdir()) and self.installs()) and time.monotonic() < deadline:
            time.sleep(0.1)  # the clone exists and its install ran: the check is running
        self.assertTrue(self.installs(), "the run never reached its check")
        proc.terminate()
        proc.wait(timeout=10)
        self.assertEqual(list(self.scratch.iterdir()), [])

    def test_keep_leaves_the_clone_and_prints_its_path(self):
        code, out, err = self.run_main("run", "fake", "--ref", self.first, "--clone", "--keep")
        self.assertEqual(code, 0, out + err)
        kept = list(self.scratch.iterdir())
        self.assertEqual(len(kept), 1)
        self.assertEqual((out + err).count(str(kept[0])), 1)
        self.assertEqual((kept[0] / "ver.txt").read_text(), "one\n")

    def test_clone_goes_in_hw_scratch_when_set_else_the_temp_folder(self):
        code, out, err = self.run_main("run", "fake", "--ref", "main", "--clone", "--keep")
        self.assertEqual(code, 0, out + err)
        self.assertTrue(list(self.scratch.iterdir())[0].name.startswith("hw-checks-"))
        temp = self.root / "temp"
        temp.mkdir()
        env = {k: v for k, v in self.env.items() if k != "HW_SCRATCH"}
        with patch.object(tempfile, "tempdir", str(temp)):  # _load removed any HW_SCRATCH the session carries
            code, out, err = self.run_main("run", "fake", "--ref", "main", "--clone", "--keep", env=env)
        self.assertEqual(code, 0, out + err)
        kept = list(temp.iterdir())
        self.assertEqual(len(kept), 1)
        self.assertTrue(kept[0].name.startswith("hw-checks-"))

    def test_ref_without_clone_is_a_usage_error(self):
        code, _, err = self.run_main("run", "fake", "--ref", "main")
        self.assert_fails_before_any_check(code, err, "--ref", "--clone")

    def test_clone_with_an_unknown_ref_fails_clearly(self):
        code, _, err = self.run_main("run", "fake", "--ref", "no-such-ref", "--clone")
        self.assert_fails_before_any_check(code, err, "no-such-ref")

    def test_help_describes_clone_ref_and_keep(self):
        for flag in ("--ref", "--clone", "--keep", "nvm", ".nvmrc", '"node"'):
            self.assertIn(flag, checks.__doc__)


class BaseTests(unittest.TestCase):
    """--base REF: a check red at REF too is never called clean: it is not judged, and its new output is shown."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.src = self.root / "src"
        self.src.mkdir()
        git(self.src, "init", "-q", "-b", "main")
        (self.src / "old.txt").write_text("bad\n")
        (self.src / "new.txt").write_text("ok\n")
        git(self.src, "add", "-A")
        git(self.src, "commit", "-q", "-m", "base")
        git(self.src, "checkout", "-q", "-b", "change")
        self.scratch = self.root / "scratch"
        self.scratch.mkdir()
        state = patch.object(checks, "STATE_DIR", self.root / "state")
        state.start()
        self.addCleanup(state.stop)
        self.repos = {"fake": {"path": str(self.src), "checks": {
            "old": "grep -q ok old.txt", "new": "grep -q ok new.txt", "last": "echo reached"}}}
        self.clones = []
        real = checks.make_clone
        clones = patch.object(checks, "make_clone", lambda *args: self.clones.append(args) or real(*args))
        clones.start()
        self.addCleanup(clones.stop)

    def run_main(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with patch.object(checks.hwlib, "projects", return_value=self.repos), \
                patch.dict(os.environ, {"HW_SCRATCH": str(self.scratch), "NVM_DIR": str(self.root / "no-nvm")}), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = checks.main(list(argv))
        return code, out.getvalue(), err.getvalue()

    def break_new(self):
        (self.src / "new.txt").write_text("bad\n")
        git(self.src, "commit", "-q", "-am", "break new")

    def test_a_check_failing_on_the_base_too_does_not_fail_the_run_or_stop_it(self):
        code, out, err = self.run_main("run", "fake", "--base", "main")
        self.assertEqual(code, 0, out + err)
        base = git_out(self.src, "rev-parse", "main").strip()
        self.assertIn(f"FAIL old", out)
        self.assertIn(f"red on the base too ({base[:12]}): not judged", out)
        self.assertIn("output identical to the base", out)
        self.assertIn("PASS new", out)
        self.assertIn("PASS last", out)
        self.assertIn(f"passed, except 1 check not judged (red on the base too, {base[:12]}): old", out)
        self.assertNotIn("CHECKS FAILED", out)
        self.assertNotIn("no new failures", out)
        self.assertEqual(list(self.scratch.iterdir()), [])

    def test_a_check_broken_by_this_change_fails_the_run(self):
        self.break_new()
        code, out, _ = self.run_main("run", "fake", "--base", "main")
        self.assertEqual(code, 1)
        self.assertIn("broken by this change", out)
        self.assertIn("skipped after the first failure: last", out)
        self.assertIn("CHECKS FAILED", out)
        report = json.loads(self.run_main("run", "fake", "--base", "main", "--json")[1])
        self.assertEqual(report["base"], git_out(self.src, "rev-parse", "main").strip())
        self.assertEqual([(r["name"], r["ok"], r.get("on_base")) for r in report["results"]],
                         [("old", False, "failed"), ("new", False, "passed")])
        self.assertFalse(report["passed"])

    def test_the_base_result_is_recorded_once_per_commit_and_command(self):
        self.run_main("run", "fake", "--base", "main")
        self.run_main("run", "fake", "--base", "main")
        self.assertEqual(len(self.clones), 1)
        self.repos["fake"]["checks"]["new"] = "grep -q ok new.txt && true"
        self.run_main("run", "fake", "--base", "main")
        self.assertEqual(len(self.clones), 2)
        (self.src / "old.txt").write_text("ok\n")
        git(self.src, "commit", "-q", "-am", "fix old")
        git(self.src, "checkout", "-q", "-b", "next")
        code, out, _ = self.run_main("run", "fake", "--base", "change")
        self.assertEqual(code, 0, out)
        self.assertEqual(len(self.clones), 3)
        self.assertNotIn("base too", out)

    def test_base_works_with_only_dir_and_clone(self):
        self.break_new()
        code, out, _ = self.run_main("run", "fake", "--base", "main", "--only", "old")
        self.assertEqual(code, 0, out)
        wt = self.root / "wt"
        git(self.src, "worktree", "add", "-q", str(wt), "main")
        code, out, _ = self.run_main("run", "fake", "--base", "main", "--dir", str(wt))
        self.assertEqual(code, 0, out)
        code, out, _ = self.run_main("run", "fake", "--base", "main", "--clone", "--ref", "change")
        self.assertEqual(code, 1, out)
        self.assertIn("broken by this change", out)

    def test_base_with_an_unknown_ref_fails_clearly(self):
        code, _, err = self.run_main("run", "fake", "--base", "no-such-ref")
        self.assertEqual(code, 2)
        self.assertIn("no-such-ref", err)

    def commit(self, name, text, message):
        (self.src / name).write_text(text)
        git(self.src, "add", "-A")
        git(self.src, "commit", "-q", "-m", message)

    def new_lines(self, out):
        """The lines printed under a not-judged check, without their indent."""
        return [ln.strip() for ln in out.split("red on the base too", 1)[1].splitlines()[1:] if ln.startswith("    ")]

    def test_a_new_failure_inside_a_check_red_on_the_base_is_printed(self):
        self.repos["fake"]["checks"] = {"test": "for f in a.txt b.txt; do grep -q ok $f || echo FAIL $f; done; "
                                                "! grep -q bad a.txt b.txt"}
        self.commit("a.txt", "bad\n", "a")
        self.commit("b.txt", "ok\n", "b")
        git(self.src, "branch", "-f", "main")
        self.commit("b.txt", "bad\n", "break b")
        code, out, _ = self.run_main("run", "fake", "--base", "main")
        self.assertEqual(code, 0, out)  # the same exit code: shown, not judged
        self.assertIn("red on the base too", out)
        self.assertIn("new output since the base (1 line):", out)
        self.assertEqual(self.new_lines(out), ["FAIL b.txt"])
        self.assertNotIn("no new failures", out)
        report = json.loads(self.run_main("run", "fake", "--base", "main", "--json")[1])
        self.assertEqual((report["results"][0]["on_base"], report["results"][0]["new_output"]), ("failed", ["FAIL b.txt"]))
        self.assertEqual(report["not_judged"], ["test"])
        self.assertEqual(len(self.clones), 1)

    def test_new_output_with_another_exit_code_fails_the_run(self):
        self.repos["fake"]["checks"] = {"test": "grep -q ok old.txt || { test -f worse && echo worse && exit 2; exit 1; }"}
        self.commit("worse", "", "worse")
        code, out, _ = self.run_main("run", "fake", "--base", "main")
        self.assertEqual(code, 1, out)
        self.assertIn("not judged; fails the run: exit 2, on the base 1", out)
        self.assertEqual(self.new_lines(out), ["worse"])
        self.assertIn("CHECKS FAILED: test (red on the base too, output differs and exit 2, on the base 1)", out)
        self.assertNotIn("not judged (red on the base too): test", out)
        report = json.loads(self.run_main("run", "fake", "--base", "main", "--json")[1])
        self.assertEqual((report["fails_run"], report["not_judged"]), (["test"], []))

    def test_another_exit_code_with_identical_output_is_not_judged_and_passes(self):
        self.repos["fake"]["checks"] = {"test": "grep -q ok old.txt || { test -f worse && exit 2; exit 1; }"}
        self.commit("worse", "", "worse")
        code, out, _ = self.run_main("run", "fake", "--base", "main")
        self.assertEqual(code, 0, out)
        self.assertIn("output identical to the base", out)

    def test_a_new_warning_behind_a_wrapper_failure_line_is_printed(self):
        """Review S1073 probe P1: a linter whose finding names no failure, behind a wrapper's generic failure line."""
        self.repos["fake"]["checks"] = {"lint": "for f in old.txt new.txt; do grep -q ok $f || echo \"[warn] $f\"; done; "
                                                "echo 'ELIFECYCLE  Command failed with exit code 1.'; exit 1"}
        self.break_new()
        code, out, _ = self.run_main("run", "fake", "--base", "main")
        self.assertEqual(code, 0, out)
        self.assertIn("not judged", out)
        self.assertEqual(self.new_lines(out), ["[warn] new.txt"])
        self.assertNotIn("no new failures", out)

    def test_a_count_on_a_failure_summary_line_differs_only_in_numbers(self):
        """Review S1073 probe P2: a pytest-style summary whose passed count grew by an added passing test."""
        self.repos["fake"]["checks"] = {"test": "echo 'FAILED test_a.py::test_one - assert 1 == 2'; "
                                                "echo \"== 1 failed, $(ls pass_*.txt | wc -l | tr -d ' ') passed in 0.02s ==\"; exit 1"}
        self.commit("pass_1.txt", "x\n", "p1")
        git(self.src, "branch", "-f", "main")
        self.commit("pass_2.txt", "x\n", "an added passing test")
        code, out, _ = self.run_main("run", "fake", "--base", "main")
        self.assertEqual(code, 0, out)
        self.assertIn("differs from the base only in numbers (1 line):", out)
        self.assertEqual(self.new_lines(out), ["== 1 failed, 2 passed in 0.02s =="])
        self.assertNotIn("output identical", out)

    def test_a_fixed_test_swapped_for_another_number_is_shown(self):
        """Review S1077 probe q1: the change fixes test_t1 and breaks test_t2; the line is printed, never hidden."""
        self.repos["fake"]["checks"] = {"test": "cat failing; exit 1"}
        self.commit("failing", "FAIL test_t1\n", "t1 fails")
        git(self.src, "branch", "-f", "main")
        self.commit("failing", "FAIL test_t2\n", "t1 fixed, t2 broken")
        code, out, _ = self.run_main("run", "fake", "--base", "main")
        self.assertEqual(code, 0, out)  # the same exit code: shown, not judged
        self.assertIn("differs from the base only in numbers (1 line):", out)
        self.assertEqual(self.new_lines(out), ["FAIL test_t2"])
        self.assertNotIn("output identical", out)

    def test_a_fixed_finding_swapped_for_the_same_finding_at_another_line_is_shown(self):
        """Review S1077 probe q2: a lint finding fixed at line 10 and the same finding added at line 20."""
        self.repos["fake"]["checks"] = {"lint": "cat findings; test ! -s findings"}
        self.commit("findings", "a.py:10:1: E302 expected 2 blank lines\n", "a finding")
        git(self.src, "branch", "-f", "main")
        self.commit("findings", "a.py:20:1: E302 expected 2 blank lines\n", "moved")
        code, out, _ = self.run_main("run", "fake", "--base", "main")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.new_lines(out), ["a.py:20:1: E302 expected 2 blank lines"])
        self.assertNotIn("output identical", out)

    def test_a_number_only_change_with_another_exit_code_fails_the_run(self):
        self.repos["fake"]["checks"] = {"test": "cat failing; test -f worse && exit 2; exit 1"}
        self.commit("failing", "FAIL test_t1\n", "t1 fails")
        git(self.src, "branch", "-f", "main")
        self.commit("failing", "FAIL test_t2\n", "t2 fails")
        self.commit("worse", "", "worse")
        code, out, _ = self.run_main("run", "fake", "--base", "main")
        self.assertEqual(code, 1, out)
        self.assertIn("fails the run: exit 2, on the base 1", out)
        self.assertEqual(self.new_lines(out), ["FAIL test_t2"])

    def test_new_lines_beside_number_only_lines_count_the_others(self):
        self.repos["fake"]["checks"] = {"test": "cat failing; exit 1"}
        self.commit("failing", "FAIL test_t1\nRan 3 tests\n", "base")
        git(self.src, "branch", "-f", "main")
        self.commit("failing", "FAIL test_t2\nRan 4 tests\n[warn] new\n", "change")
        code, out, _ = self.run_main("run", "fake", "--base", "main")
        self.assertEqual(code, 0, out)
        self.assertIn("new output since the base (1 line):", out)
        self.assertEqual(self.new_lines(out), ["[warn] new", "and 2 more lines that differ from the base only in numbers (not shown)"])

    def test_more_than_30_new_lines_are_capped(self):
        self.repos["fake"]["checks"] = {"lint": "grep -q ok old.txt || { test -f many && for i in $(seq 40); do "
                                                "echo warn line$i | tr 0-9 a-j; done; exit 1; }"}
        self.commit("many", "", "many")
        code, out, _ = self.run_main("run", "fake", "--base", "main")
        self.assertEqual(code, 0, out)
        self.assertIn("new output since the base (40 lines):", out)
        self.assertEqual(len(self.new_lines(out)), 31)
        self.assertIn("... and 10 more", out)

    def test_a_timeout_here_on_a_check_red_on_the_base_fails_the_run(self):
        self.repos["fake"]["checks"] = {"slow": "test -f slow && sleep 5; exit 1"}
        self.run_main("run", "fake", "--base", "main")
        self.commit("slow", "", "slow")
        code, out, _ = self.run_main("run", "fake", "--base", "main", "--timeout", "1")
        self.assertEqual(code, 1, out)
        self.assertIn("timed out after 1s", self.new_lines(out))

    def test_a_change_that_only_adds_a_passing_test_is_not_judged_and_passes(self):
        self.repos["fake"]["checks"] = {"test": "python3 -m unittest discover -p 'test_*.py'"}
        self.commit("test_one.py", "import unittest\nclass One(unittest.TestCase):\n"
                                   "    def test_one(self):\n        self.assertEqual(1, 2)\n", "a failing test")
        git(self.src, "branch", "-f", "main")
        self.commit("test_two.py", "import unittest\nclass Two(unittest.TestCase):\n"
                                   "    def test_two(self):\n        pass\n", "a passing test")
        code, out, _ = self.run_main("run", "fake", "--base", "main")
        self.assertEqual(code, 0, out)
        self.assertIn("not judged", out)
        self.assertFalse([ln for ln in self.new_lines(out) if "FAIL" in ln or "Error" in ln], out)
        self.commit("test_three.py", "import unittest\nclass Three(unittest.TestCase):\n"
                                     "    def test_three(self):\n        self.fail('new')\n", "a new failing test")
        code, out, _ = self.run_main("run", "fake", "--base", "main")
        self.assertEqual(code, 0, out)  # the same exit code: shown, not judged
        self.assertIn("FAIL: test_three (test_three.Three.test_three)", self.new_lines(out))
        self.assertEqual(len(self.clones), 1)

    def test_a_check_named_install_is_not_recorded_with_the_install_row(self):
        self.repos["fake"]["checks"] = {"install": "false"}
        with patch.object(checks, "prepare_node", return_value=(None, {"name": "install", "cmd": "false", "cwd": None,
                                                                       "timeout": None})):
            code, out, _ = self.run_main("run", "fake", "--base", "main")
        self.assertEqual(code, 1, out)
        self.assertIn("not run on the base", out)
        record = json.loads(next((self.root / "state" / "base").iterdir()).read_text())
        self.assertEqual(record, {})

    def test_the_same_failure_in_another_folder_reads_as_identical(self):
        self.repos["fake"]["checks"] = {"old": "pwd; ls; grep -q ok old.txt"}
        code, out, _ = self.run_main("run", "fake", "--base", "main")
        self.assertEqual(code, 0, out)
        self.assertIn("output identical to the base", out)

    def test_a_duration_that_moved_differs_only_in_numbers(self):
        self.repos["fake"]["checks"] = {"old": "echo took 0.$$s in $$ms; grep -q ok old.txt"}
        code, out, _ = self.run_main("run", "fake", "--base", "main")
        self.assertEqual(code, 0, out)
        self.assertIn("differs from the base only in numbers (1 line):", out)

    def test_a_base_check_that_timed_out_is_not_recorded_or_excused(self):
        self.repos["fake"]["checks"] = {"slow": "test -f fast && exit 1; sleep 5"}
        self.commit("fast", "", "fail fast")
        code, out, _ = self.run_main("run", "fake", "--base", "main", "--timeout", "1")
        self.assertEqual(code, 1, out)
        self.assertIn("not run on the base", out)
        self.assertIn("timed out", out)
        self.run_main("run", "fake", "--base", "main", "--timeout", "1")
        self.assertEqual(len(self.clones), 2)

    def test_a_base_check_that_did_not_run_is_not_recorded(self):
        with patch.object(checks, "prepare_node", return_value=(None, {"name": "install", "cmd": "false", "cwd": None,
                                                                       "timeout": None})):
            code, out, _ = self.run_main("run", "fake", "--base", "main")
            self.assertEqual(code, 1, out)
            self.assertIn("not run on the base", out)
            self.run_main("run", "fake", "--base", "main")
        self.assertEqual(len(self.clones), 2)
        record = json.loads(next((self.root / "state" / "base").iterdir()).read_text())
        self.assertEqual(record, {})

    def test_refresh_base_runs_the_base_again(self):
        self.run_main("run", "fake", "--base", "main")
        code, out, _ = self.run_main("run", "fake", "--base", "main", "--refresh-base")
        self.assertEqual(code, 0, out)
        self.assertEqual(len(self.clones), 2)
        self.run_main("run", "fake", "--base", "main")
        self.assertEqual(len(self.clones), 2)
        self.assertEqual(self.run_main("run", "fake", "--refresh-base")[0], 2)

    def test_a_malformed_base_record_entry_is_run_again(self):
        self.run_main("run", "fake", "--base", "main")
        path = next((self.root / "state" / "base").iterdir())
        path.write_text(json.dumps({"old": "half-written", "new": None}))
        code, out, err = self.run_main("run", "fake", "--base", "main")
        self.assertEqual(code, 0, out + err)
        self.assertIn("red on the base too", out)
        self.assertEqual(len(self.clones), 2)

    def test_a_base_record_from_before_whole_output_was_kept_is_run_again(self):
        self.run_main("run", "fake", "--base", "main")
        path = next((self.root / "state" / "base").iterdir())
        record = json.loads(path.read_text())
        path.write_text(json.dumps({name: {k: v for k, v in entry.items() if k != "comparable_output"}
                                    for name, entry in record.items()}))
        code, out, _ = self.run_main("run", "fake", "--base", "main")
        self.assertEqual(code, 0, out)
        self.assertEqual(len(self.clones), 2)
        self.assertIn("comparable_output", json.loads(path.read_text())["old"])

    def test_a_base_record_with_numbers_masked_is_run_again(self):
        """A round-4 record kept its output with every number written N: it cannot be compared exactly."""
        self.run_main("run", "fake", "--base", "main")
        path = next((self.root / "state" / "base").iterdir())
        record = json.loads(path.read_text())
        path.write_text(json.dumps({name: {"check": entry["check"], "exit": entry["exit"], "output": []}
                                    for name, entry in record.items()}))
        self.run_main("run", "fake", "--base", "main")
        self.assertEqual(len(self.clones), 2)

    def test_help_describes_base(self):
        doc = " ".join(checks.__doc__.split())
        for phrase in ("--base", "red on the base too", "not judged", "output identical to the base",
                       "differs from the base only in numbers", "compared as text", "cannot be seen",
                       "fails the run: exit", "broken by this change", "skip_unchanged", "--refresh-base",
                       ".cache/hw-checks/base", "may be deleted"):
            self.assertIn(phrase, doc)
        for claim in ("no new failures", "differently", "still match", "any new finding is among them"):
            self.assertNotIn(claim, doc)


if __name__ == "__main__":
    unittest.main()
