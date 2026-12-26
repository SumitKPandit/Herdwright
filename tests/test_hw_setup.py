"""bin/hw-setup, run for real in a throwaway checkout with a PATH that holds exactly the tools a test wants found.

The script works on the checkout it lives in, so the throwaway checkout links to this one's bin/: nothing here touches
this checkout's own git config."""

import atexit
import json
import os
import pty
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from _e2e import FAKES, clean_env

HOME = Path(__file__).resolve().parents[1]
REQUIRED = ("herdr", "git", "gh", "python3")  # gh: only pull requests need it (--github installs it)
USAGE = "usage: hw-setup [--runtime claude|opencode] [--start] | --github\n"
RUNTIMES = ("claude", "opencode")  # one of them is enough: an install runs on one
SHELL_TOOLS = (
    "dirname",
    "head",
    "env",
    "sh",
    "bash",
    "grep",
    "tail",
    "sed",
    "cat",
    "mkdir",
    "chmod",
)  # what the script and the install lines run besides the tools it checks

# Fakes of what setup installs with and asks, linked into the test's PATH folder: each logs its call to $FAKE_LOG, so a
# test reads what was run; an installer "installs" a tool by linking its fake from $FAKE_STATE/fakes into $FAKE_TOOLS (on
# PATH), or $FAKE_ELSEWHERE for a tool named in $FAKE_OFF_PATH; one named in $FAKE_FAIL fails with the output "boom".
# There is no real curl, brew or xcode-select on that PATH, so no test can install anything real.
DESTINATION = """dest=$FAKE_TOOLS; case " $FAKE_OFF_PATH " in *" $tool "*) dest=$FAKE_ELSEWHERE;; esac"""
FAKE_CURL = f"""#!/bin/sh
echo "curl $*" >> "$FAKE_LOG"
case "$2" in
  *herdr*) tool=herdr;; *claude.ai*) tool=claude;; *opencode*) tool=opencode;; *Homebrew*) tool=brew;; *) exit 22;;
esac
case " $FAKE_FAIL " in *" $tool "*) echo boom >&2; exit 22;; esac
{DESTINATION}
[ "$tool" = brew ] && dest=$HW_HOMEBREW_BINS
echo "/bin/ln -s '$FAKE_STATE/fakes/$tool' '$dest/$tool'"
"""
FAKE_BREW = f"""#!/bin/sh
echo "brew $*" >> "$FAKE_LOG"
case "$1 $2" in "install gh") tool=gh;; "install python@3.14") tool=python3;; *) exit 1;; esac
case " $FAKE_FAIL " in *" $tool "*) echo boom; exit 1;; esac
{DESTINATION}
/bin/ln -s "$FAKE_STATE/fakes/$tool" "$dest/$tool"
"""
# Apple's installer runs in a window of its own: `--install` opens it, `pgrep` sees it, and the first `sleep` of the wait
# ends it, with the tools installed unless $FAKE_APPLE_CANCELLED (the person closed it).
FAKE_XCODE_SELECT = """#!/bin/sh
echo "xcode-select $*" >> "$FAKE_LOG"
[ "$1" = -p ] && [ -n "$FAKE_NO_APPLE_TOOLS" ] && [ ! -f "$FAKE_STATE/apple-installed" ] && exit 2
[ "$1" = --install ] && : > "$FAKE_STATE/apple-installing"
exit 0
"""
FAKE_PGREP = """#!/bin/sh
[ -f "$FAKE_STATE/apple-installing" ]
"""
FAKE_SLEEP = """#!/bin/sh
if [ -f "$FAKE_STATE/apple-installing" ]; then
  [ -z "$FAKE_APPLE_CANCELLED" ] && : > "$FAKE_STATE/apple-installed"
  /bin/rm "$FAKE_STATE/apple-installing"
fi
"""
FAKE_GH = """#!/bin/sh
case "$1 $2" in
  "auth status") [ -f "$FAKE_STATE/gh-logged-in" ];;
  "auth login") echo "gh $*" >> "$FAKE_LOG"; [ -n "$FAKE_LOGIN_FAILS" ] || : > "$FAKE_STATE/gh-logged-in";;
  *) exit 1;;
esac
"""
FAKE_OPENCODE = """#!/bin/sh
case "$1 $2" in
  "auth login") echo "opencode $*" >> "$FAKE_LOG"; [ -z "$FAKE_LOGIN_FAILS" ];;
  "auth list") echo "${FAKE_LOGINS:-[]}";;
  *) echo 'opencode v9.9.9 (fake)';;
esac
"""
FAKE_UNAME = '#!/bin/sh\necho "$FAKE_PLATFORM"\n'
SCRIPTS = {
    "uname": FAKE_UNAME,
    "curl": FAKE_CURL,
    "xcode-select": FAKE_XCODE_SELECT,
    "gh": FAKE_GH,
    "brew": FAKE_BREW,
    "opencode": FAKE_OPENCODE,
    "pgrep": FAKE_PGREP,
    "sleep": FAKE_SLEEP,
}

_scripts = None


def scripts():
    """One folder of the fake scripts for the whole run: macOS checks a newly written program on its first run (about
    0.3 s), so no test writes its own."""
    global _scripts
    if _scripts is None:
        _scripts = tempfile.TemporaryDirectory()
        atexit.register(_scripts.cleanup)
        for name, text in SCRIPTS.items():
            path = Path(_scripts.name) / name
            path.write_text(text)
            path.chmod(0o755)
    return Path(_scripts.name)


IDENTITY = "[user]\n\tname = Ada\n\temail = ada@example.invalid\n"


class SetupCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.repo = self.root / "hw"
        self.repo.mkdir()
        (self.repo / "bin").symlink_to(HOME / "bin")
        self.gitconfig = self.root / "gitconfig"
        self.gitconfig.write_text(IDENTITY)  # as a set-up Mac has one: without it setup asks
        self.env = clean_env(self.root / "home") | {"GIT_CONFIG_GLOBAL": str(self.gitconfig)}
        self.git("init", "-q", "-b", "main")

    def git(self, *args):
        return subprocess.run(["git", *args], cwd=self.repo, env=self.env, capture_output=True, text=True, check=True).stdout.strip()

    def hooks_path(self):
        r = subprocess.run(["git", "config", "--get", "core.hooksPath"], cwd=self.repo, env=self.env, capture_output=True, text=True)
        return r.stdout.strip()

    def setup(
        self,
        missing=(),
        cwd=None,
        runtimes=("claude",),
        stdin=subprocess.DEVNULL,
        args=(),
        platform="Darwin",
        homebrew=True,
        apple_tools=True,
        logged_in=True,
        failing=(),
        off_path=(),
        elsewhere_dir=None,
        extra_path=(),
    ):
        """Run hw-setup with every required tool on PATH except `missing` (herdr, gh and claude are fakes) and with
        `runtimes` installed, on `platform` (what uname says); `homebrew`: brew on PATH; `apple_tools`: what
        `xcode-select -p` says; `logged_in`: what `gh auth status` says; `failing` and `off_path`: tools whose install
        fails, or lands off PATH."""
        tools, homebrew_bin, elsewhere = self.root / "tools", self.root / "homebrew" / "bin", self.root / "elsewhere"
        for folder in (tools, homebrew_bin, elsewhere):
            shutil.rmtree(folder, ignore_errors=True)
            folder.mkdir(parents=True)
        fakes = self.fakes()
        for tool in (*REQUIRED, *SHELL_TOOLS, *runtimes, *(["brew"] if homebrew else [])):
            if tool not in missing:
                (tools / tool).symlink_to(fakes / tool if (fakes / tool).exists() else shutil.which(tool))
        for name in ("uname", "curl", "xcode-select", "pgrep", "sleep"):
            (tools / name).symlink_to(scripts() / name)
        for name in ("gh-logged-in", "apple-installed", "apple-installing"):
            (self.root / name).unlink(missing_ok=True)
        if logged_in:
            (self.root / "gh-logged-in").touch()
        env = self.env | {
            "PATH": os.pathsep.join([str(tools), *map(str, extra_path)]),
            "FAKE_LOG": str(self.log),
            "FAKE_PLATFORM": platform,
            "FAKE_STATE": str(self.root),
            "FAKE_TOOLS": str(tools),
            "FAKE_ELSEWHERE": str(elsewhere_dir or elsewhere),
            "HW_HOMEBREW_BINS": str(homebrew_bin),
            "FAKE_FAIL": " ".join(failing),
            "FAKE_OFF_PATH": " ".join(off_path),
            "FAKE_NO_APPLE_TOOLS": "" if apple_tools else "1",
        }
        command = [str(self.repo / "bin" / "hw-setup"), *args]  # the limit: a question nothing answers must fail, not hang
        return subprocess.run(command, cwd=cwd or self.root, env=env, capture_output=True, text=True, stdin=stdin, timeout=60)

    def fakes(self):
        """The folder of the fakes an installer links into place (and setup() links for a tool already there)."""
        fakes = self.root / "fakes"
        if not fakes.exists():
            fakes.mkdir()
            for tool in ("herdr", "claude"):
                (fakes / tool).symlink_to(FAKES / "bin" / tool)
            (fakes / "python3").symlink_to(shutil.which("python3"))
            for tool in ("gh", "brew", "opencode"):
                (fakes / tool).symlink_to(scripts() / tool)
        return fakes

    @property
    def log(self):
        return self.root / "calls.log"

    def installs(self):
        """What the run started that changes the machine: every logged call but the read-only `xcode-select -p`."""
        lines = self.log.read_text().splitlines() if self.log.exists() else []
        return [line for line in lines if line != "xcode-select -p"]

    def test_a_complete_machine_passes_and_gets_the_guard_hooks(self):
        r = self.setup()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        for tool in ("herdr", "git", "gh", "python3"):
            self.assertRegex(r.stdout, rf"(?m)^ok +{tool}$")
        self.assertRegex(r.stdout, r"(?m)^ok +claude \(9\.9\.9 \(fake Claude Code\)\)$")
        self.assertNotIn("MISSING", r.stdout)
        self.assertNotIn("install:", r.stdout)
        self.assertIn("git guard hooks installed (core.hooksPath=hooks)", r.stdout)
        self.assertEqual(self.hooks_path(), "hooks")
        self.assertIn(
            "note     no profile yet: start Herdwright here (inside herdr): it asks you for a name, makes your profile "
            "and asks for a first task. 'claude' on Claude Code,",
            r.stdout,
        )
        self.assertNotIn("onboard", r.stdout)

    def test_each_missing_tool_is_named_with_its_install_line_and_fails_the_run(self):
        reference = (HOME / "docs" / "reference.md").read_text()
        for tool in ("herdr", "git", "python3"):
            with self.subTest(tool=tool):
                r = self.setup(missing=[tool])
                self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
                self.assertRegex(r.stdout, rf"(?m)^MISSING +{tool}\n +install: `.+`")
                command = re.search(r"install: `([^`]+)`", r.stdout)[1]
                self.assertIn(f"`{command}`", reference)  # the macOS line the reference gives, word for word
                self.assertEqual(len([line for line in r.stdout.splitlines() if line.startswith("MISSING")]), 1)
                if tool != "git":  # the hooks are installed all the same (by git, when there is one)
                    self.assertEqual(self.hooks_path(), "hooks")
                self.assertEqual(self.installs(), [])  # without a terminal it only prints

    def test_one_runtime_is_enough_and_none_fails_the_run(self):
        r = self.setup(runtimes=("opencode",))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertRegex(r.stdout, r"(?m)^ok +opencode \(opencode v9\.9\.9 \(fake\)\)$")
        self.assertNotIn("MISSING", r.stdout)
        self.assertRegex(r.stdout, r"(?m)^runtime +opencode \(the only one installed\)$")
        self.assertIn("'bin/hw coordinator' on OpenCode", r.stdout)
        r = self.setup(runtimes=())
        self.assertEqual(r.returncode, 1)
        self.assertRegex(
            r.stdout,
            r"(?m)^MISSING +a runtime: claude \(Claude Code\) or opencode \(OpenCode\)\n"
            r" +install: `curl -fsSL https://claude\.ai/install\.sh \| bash`, then run `claude` once to log in\n"
            r" +or: `curl -fsSL https://opencode\.ai/v2/install \| bash`$",
        )
        reference = (HOME / "docs" / "reference.md").read_text()
        for line in re.findall(r"(?m)^ +(?:install|or): (.+)$", r.stdout):
            self.assertIn(line, reference)  # each runtime's macOS line, word for word as the reference gives it
        self.assertRegex(
            r.stdout,
            r"(?m)^MISSING +the runtime: Neither Claude Code nor OpenCode is installed: install one with a line above$",
        )

    def test_elsewhere_a_missing_tool_points_to_its_site(self):
        r = self.setup(missing=["gh"], platform="Linux", args=("--github",))
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertRegex(r.stdout, r"(?m)^MISSING +gh\n +install: see https://cli\.github\.com$")
        self.assertEqual(self.log.exists(), False)  # nothing installed, and xcode-select is not asked
        r = self.in_a_terminal("y\n", missing=["herdr"], platform="Linux")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertRegex(r.stdout, r"(?m)^MISSING +herdr\n +install: see https://herdr\.dev$")
        self.assertEqual(self.log.exists(), False)

    def test_homebrew_is_not_installed_when_nothing_needs_it(self):
        r = self.in_a_terminal("y\n", homebrew=False)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertNotIn("Homebrew", r.stdout + r.stderr)
        self.assertEqual(self.installs(), [])

    def profile_settings(self, settings=None):
        (self.repo / "profile" / "config").mkdir(parents=True, exist_ok=True)
        (self.repo / "profile" / "profile.md").write_text("# A profile\n")
        path = self.repo / "profile" / "config" / "settings.json"
        if settings is not None:
            path.write_text(json.dumps(settings))
        return path

    def test_the_runtime_key_is_set_from_the_one_runtime_installed_and_other_settings_stay(self):
        path = self.profile_settings({"guard": {"protected": ["main"]}})
        r = self.setup(runtimes=("opencode",))
        self.assertRegex(r.stdout, rf'(?m)^runtime +opencode \(the only one installed; "runtime" in {path}\)$')
        self.assertEqual(json.loads(path.read_text()), {"guard": {"protected": ["main"]}, "runtime": "opencode"})
        r = self.setup(runtimes=RUNTIMES)  # set once, it is the user's: a later run does not change it
        self.assertRegex(r.stdout, r"(?m)^runtime +opencode \(as stored; ")
        r = self.setup(runtimes=("claude",))  # until it is gone: a stored runtime that is not installed traps nobody
        self.assertRegex(r.stdout, r"(?m)^runtime +claude \(the only one installed; ")
        self.assertEqual(json.loads(path.read_text())["runtime"], "claude")

    def test_with_both_runtimes_installed_it_asks_in_a_terminal_which_one_and_stores_the_answer(self):
        path = self.profile_settings({"assistant_name": "Ada"})
        r = self.in_a_terminal("opencode\n", runtimes=RUNTIMES)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(r.stderr, "Claude Code and OpenCode are both installed, and an install uses one. Which one (claude or opencode)? ")
        self.assertRegex(r.stdout, r"(?m)^runtime +opencode \(your answer; ")
        self.assertEqual(json.loads(path.read_text()), {"assistant_name": "Ada", "runtime": "opencode"})
        self.assertEqual(self.in_a_terminal("claude\n", runtimes=RUNTIMES).stderr, "")  # asked once

    def test_with_both_runtimes_and_no_answer_nothing_is_chosen_and_the_run_fails_until_one_is_named(self):
        path = self.profile_settings({"assistant_name": "Ada"})
        for r in (self.setup(runtimes=RUNTIMES), self.in_a_terminal("\n", runtimes=RUNTIMES)):  # no terminal; a bare Enter
            self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
            self.assertRegex(
                r.stdout,
                r"(?m)^MISSING +the runtime: Claude Code and OpenCode are both installed, and an install uses one\. "
                r"Choose it: bin/hw-setup --runtime claude\|opencode$",
            )
            self.assertNotIn("runtime", json.loads(path.read_text()))
        r = self.setup(runtimes=RUNTIMES, args=("--runtime", "claude"))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(json.loads(path.read_text())["runtime"], "claude")
        r = self.setup(runtimes=RUNTIMES, args=("--runtime", "pi"))
        self.assertEqual((r.returncode, r.stderr), (1, "hw: 'pi' is not a runtime: claude or opencode\n"))
        r = self.setup(args=("--model", "opus"))  # models are not setup's business
        self.assertEqual((r.returncode, r.stderr), (2, USAGE))
        for args in (("--yes",), ("--runtime",), ("--runtime", ""), ("--runtime", "claude", "extra")):  # one value, nothing else
            r = self.setup(runtimes=RUNTIMES, args=args)
            self.assertEqual((r.returncode, r.stderr), (2, USAGE), args)

    def test_it_asks_nothing_about_models_and_writes_none(self):
        self.profile_settings({"runtime": "claude", "assistant_name": "Ada"})
        r = self.in_a_terminal("opus\n")
        self.assertEqual((r.returncode, r.stderr), (0, ""))
        self.assertEqual(sorted(p.name for p in (self.repo / "profile" / "config").iterdir()), ["settings.json"])

    def in_a_terminal(self, typed, **kwargs):
        """Run hw-setup with a terminal as its input, in which the user types `typed`."""
        user, terminal = pty.openpty()
        self.addCleanup(os.close, terminal)
        self.addCleanup(os.close, user)  # closed first: with output unread, macOS holds up the other end's close
        os.write(user, typed.encode())
        return self.setup(stdin=terminal, **kwargs)

    QUESTION = "Install what is missing now, with the lines above? [y/N] "
    HERDR = "curl -fsSL https://herdr.dev/install.sh"
    HOMEBREW = "/bin/bash -c \"$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)\""

    def test_in_a_terminal_one_yes_installs_every_missing_tool(self):
        r = self.in_a_terminal("y\n", missing=["herdr", "python3"])
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        for tool in ("herdr", "python3"):
            self.assertRegex(r.stdout, rf"(?m)^MISSING +{tool}\n +install: `")
            self.assertRegex(r.stdout, rf"(?m)^ok +{tool}$")
        self.assertEqual(r.stderr, self.QUESTION)
        self.assertEqual(self.installs(), ["brew install python@3.14", self.HERDR])
        self.assertRegex(r.stdout, rf"(?m)^install +herdr: {re.escape(self.HERDR)} \| sh$")

    def test_a_no_installs_nothing_and_names_each_install_line(self):
        for typed in ("n\n", "\n"):
            with self.subTest(typed=typed):
                r = self.in_a_terminal(typed, missing=["herdr", "python3"])
                self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
                self.assertEqual(r.stderr, self.QUESTION)
                for tool in ("herdr", "python3"):
                    self.assertRegex(r.stdout, rf"(?m)^MISSING +{tool}\n +install: `")
                self.assertEqual(self.installs(), [])

    def test_a_complete_machine_in_a_terminal_asks_nothing_and_installs_nothing(self):
        path = [self.root / "home" / ".local" / "bin"]  # on PATH, so no line for later terminals
        first, again = self.in_a_terminal("", extra_path=path), self.in_a_terminal("", extra_path=path)
        self.assertEqual((first.returncode, first.stderr), (0, ""), first.stdout)
        self.assertRegex(first.stdout, r"(?m)^ok +GitHub login$")
        self.assertEqual(again.stdout, first.stdout)
        self.assertEqual(self.installs(), [])

    def test_a_first_run_without_gh_installs_neither_it_nor_homebrew_and_logs_in_to_nothing(self):
        for kwargs in ({"missing": ["gh"], "homebrew": False}, {"logged_in": False}):
            with self.subTest(kwargs):
                r = self.in_a_terminal("y\n", **kwargs)
                self.assertEqual((r.returncode, r.stderr), (0, ""), r.stdout)
                self.assertRegex(r.stdout, r"(?m)^later +(gh|GitHub login) \(only pull requests need it\): bin/hw-setup --github$")
                self.assertNotIn("MISSING", r.stdout)
                self.assertEqual(self.installs(), [])

    def test_github_installs_gh_and_homebrew_under_one_yes_then_logs_in(self):
        brew_bin = self.root / "homebrew" / "bin"
        r = self.in_a_terminal("y\n", missing=["gh"], homebrew=False, logged_in=False, off_path=["gh"], elsewhere_dir=brew_bin, args=("--github",))
        self.assertEqual((r.returncode, r.stderr), (0, self.QUESTION), r.stdout)
        self.assertRegex(r.stdout, rf"(?m)^MISSING +Homebrew \(it installs gh\)\n +install: `{re.escape(self.HOMEBREW)}`$")
        self.assertIn(f"`{self.HOMEBREW}`", (HOME / "docs" / "reference.md").read_text())  # word for word
        self.assertEqual(
            self.installs(), ["curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh", "brew install gh", "gh auth login"]
        )  # the brew it just installed, off PATH at its prefix
        self.assertRegex(r.stdout, r"(?m)^ok +Homebrew$")
        self.assertRegex(r.stdout, r"(?m)^ok +GitHub login$")
        self.assertNotIn("herdr", r.stdout)  # only what a pull request needs
        self.assertEqual(self.hooks_path(), "")

    def test_github_that_cannot_log_in_leaves_the_step_to_the_person(self):
        self.env |= {"FAKE_LOGIN_FAILS": "1"}
        for r in (self.in_a_terminal("", logged_in=False, args=("--github",)), self.setup(logged_in=False, args=("--github",))):
            self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
            self.assertRegex(r.stdout, r"(?m)^MISSING +GitHub login\n +left for you: gh auth login$")

    def test_a_failed_install_is_reported_with_its_output_and_the_others_still_run(self):
        r = self.in_a_terminal("y\n", missing=["herdr", "python3"], failing=["herdr"])
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertRegex(r.stdout, rf"(?m)^FAILED +herdr \(exit 22\): {re.escape(self.HERDR)} \| sh$")
        self.assertIn("boom", r.stdout + r.stderr)
        self.assertEqual(self.installs(), ["brew install python@3.14", self.HERDR])
        self.assertRegex(r.stdout, r"(?m)^ok +python3$")

    def test_a_failed_homebrew_download_is_reported_as_failed_and_its_tools_are_not_installed(self):
        r = self.in_a_terminal("y\n", missing=["gh"], homebrew=False, failing=["brew"], args=("--github",))
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertRegex(r.stdout, rf"(?m)^FAILED +Homebrew \(exit 22\): {re.escape(self.HOMEBREW)}$")
        self.assertIn("boom", r.stdout + r.stderr)
        self.assertNotIn("not on PATH", r.stdout)

    def test_a_failed_runtime_download_is_reported_as_failed(self):
        for runtime, line in (("claude", "https://claude.ai/install.sh"), ("opencode", "https://opencode.ai/v2/install")):
            with self.subTest(runtime):
                r = self.in_a_terminal(f"{runtime}\ny\n\n", runtimes=(), failing=[runtime])  # the last Enter: bin/hw runtime asks
                self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
                self.assertRegex(r.stdout, rf"(?m)^FAILED +{runtime} \(exit 22\): curl -fsSL {re.escape(line)} \| bash$")

    def test_an_unknown_runtime_answer_is_said_and_installs_nothing(self):
        r = self.in_a_terminal("Claude\n", runtimes=())
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertRegex(r.stdout, r"(?m)^ +no runtime chosen: install one with a line above$")
        self.assertEqual(self.installs(), [])

    def test_an_install_that_is_not_on_path_says_open_a_new_terminal(self):
        r = self.in_a_terminal("y\n", missing=["herdr"], off_path=["herdr"])
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertRegex(r.stdout, r"(?m)^MISSING +herdr: installed, but not on PATH: open a new terminal and run bin/hw-setup again$")

    def test_a_tool_in_its_own_folder_is_found_without_a_new_terminal(self):
        home = self.root / "home"
        for runtime, folder in (("claude", ".local/bin"), ("opencode", ".opencode/bin")):
            with self.subTest(runtime):
                shutil.rmtree(home, ignore_errors=True)
                (home / folder).mkdir(parents=True)
                r = self.in_a_terminal(f"{runtime}\ny\n", runtimes=(), off_path=[runtime], elsewhere_dir=home / folder)
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
                self.assertRegex(r.stdout, rf"(?m)^ok +{runtime}$")
                self.assertNotIn("new terminal", r.stdout)

    def test_herdr_and_claude_are_found_in_later_terminals_through_one_line_in_zprofile(self):
        home, line = self.root / "home", 'export PATH="$HOME/.local/bin:$PATH"\n'
        local = home / ".local" / "bin"
        local.mkdir(parents=True)
        zprofile = home / ".zprofile"
        for before in (None, "alias x=y\n", "alias x=y"):  # none; a file; one without a last newline
            with self.subTest(before=before):
                zprofile.unlink(missing_ok=True)
                (local / "herdr").unlink(missing_ok=True)
                if before is not None:
                    zprofile.write_text(before)
                r = self.in_a_terminal("y\n", missing=["herdr"], off_path=["herdr"], elsewhere_dir=local)
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
                kept = "" if before is None else before.removesuffix("\n") + "\n"
                self.assertEqual(zprofile.read_text(), kept + line)
                self.assertRegex(r.stdout, r"(?m)^added +.*~/\.zprofile.* find herdr and herdwright: ")  # claude is elsewhere
                again = self.in_a_terminal("y\n", missing=["herdr"])  # the same terminal: its PATH still lacks the folder
                self.assertNotIn("added", again.stdout)
                self.assertEqual(zprofile.read_text(), kept + line)
        (local / "claude").symlink_to(self.fakes() / "claude")  # there before this run, which installs nothing
        for name in ("herdr", "claude"):
            with self.subTest(already_there=name):
                zprofile.unlink()
                if name == "claude":
                    (local / "herdr").unlink()
                else:
                    (local / "claude").rename(self.root / "claude.aside")
                r = self.in_a_terminal("", missing=[name], runtimes=() if name == "claude" else ("claude",))
                self.assertEqual((r.returncode, zprofile.read_text()), (0, line), r.stdout)
                self.assertIn(f"find {name} and herdwright: ", r.stdout)
                if name == "herdr":
                    (self.root / "claude.aside").rename(local / "claude")
        (local / "claude").unlink()
        zprofile.write_text("x\n")
        r = self.in_a_terminal("y\n", missing=["herdr"], off_path=["herdr"], elsewhere_dir=local, extra_path=[local])
        self.assertEqual((r.returncode, zprofile.read_text()), (0, "x\n"), r.stdout)

    def test_without_apples_command_line_tools_it_waits_for_them_and_installs_the_rest(self):
        r = self.in_a_terminal("y\n", missing=["herdr"], apple_tools=False, homebrew=False)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertRegex(r.stdout, r"(?m)^MISSING +git\n +install: `xcode-select --install`$")
        self.assertRegex(r.stdout, r"(?m)^MISSING +python3\n +install: `xcode-select --install`$")
        self.assertNotIn("Homebrew", r.stdout)
        self.assertEqual([c for c in self.installs()], ["xcode-select --install", self.HERDR])
        self.assertRegex(r.stdout, r"(?m)^ok +git$")
        self.assertEqual(self.hooks_path(), "hooks")

    def test_apples_dialog_closed_without_installing_says_to_run_it_again(self):
        self.env |= {"FAKE_APPLE_CANCELLED": "1"}
        r = self.in_a_terminal("y\n", missing=["herdr"], apple_tools=False)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertRegex(r.stdout, r"(?m)^MISSING +git: Apple's tools were not installed: run bin/hw-setup again$")
        self.assertEqual(self.hooks_path(), "")

    def test_with_no_runtime_it_asks_which_to_install_installs_it_and_logs_opencode_in(self):
        r = self.in_a_terminal("opencode\ny\n", runtimes=())
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(r.stderr, "Which runtime should setup install (claude or opencode)? " + self.QUESTION)
        self.assertEqual(self.installs(), ["curl -fsSL https://opencode.ai/v2/install", "opencode auth login"])
        self.assertRegex(r.stdout, r"(?m)^ok +opencode$")
        self.assertRegex(r.stdout, r"(?m)^runtime +opencode \(the only one installed\)$")
        r = self.in_a_terminal("claude\ny\n", runtimes=())
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)  # Claude Code asks for its login when it starts
        self.assertEqual(self.installs()[-1], "curl -fsSL https://claude.ai/install.sh")
        self.assertNotIn("left for you", r.stdout)
        self.env |= {"FAKE_LOGIN_FAILS": "1"}
        r = self.in_a_terminal("opencode\ny\n", runtimes=())
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertRegex(r.stdout, r"(?m)^MISSING +OpenCode login\n +left for you: opencode auth login$")

    def test_until_there_is_a_profile_an_opencode_without_a_login_is_offered_it_again_and_never_blocks(self):
        def run(**env):
            self.log.unlink(missing_ok=True)
            self.env |= {"FAKE_LOGIN_FAILS": "", "FAKE_LOGINS": ""} | env
            r = self.in_a_terminal("", runtimes=("opencode",))
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            return self.installs()

        self.assertEqual(run(), ["opencode auth login"])
        self.assertEqual(run(FAKE_LOGIN_FAILS="1"), ["opencode auth login"])  # free and config-file models need none
        self.assertEqual(run(FAKE_LOGINS='[{"id": "anthropic"}]'), [])
        self.profile_settings({"assistant_name": "Ada"})
        self.assertEqual(run(), [])  # set up: a run over it asks nothing

    def test_start_opens_herdwright_only_after_a_clean_run(self):
        calls = lambda: json.loads((self.root / "state.json").read_text())["calls"] if (self.root / "state.json").exists() else []
        self.env |= {"FAKE_HERDR_DIR": str(self.root), "HW_PROFILE_DIR": str(self.root / "profile")}
        r = self.setup(missing=["herdr"], args=("--start",))
        self.assertEqual((r.returncode, calls()), (1, []), r.stdout + r.stderr)
        r = self.setup(args=("--start",))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(calls()[-1], [])  # `herdr`: attached
        self.assertIn(["workspace", "create"], [c[:2] for c in calls()])
        self.assertNotIn("no profile yet", r.stdout)

    NAME, EMAIL = "What name should git put on your commits? ", "What email should git put on your commits? "

    def test_git_name_and_email_are_asked_for_only_when_git_has_none(self):
        identity = lambda: [self.git("config", "--global", "--default", "", "--get", f"user.{key}") for key in ("name", "email")]
        for before, typed, asked, after in (
            ("", "Grace\ngrace@example.invalid\n", self.NAME + self.EMAIL, ["Grace", "grace@example.invalid"]),
            ("[user]\n\tname = Ada\n", "grace@example.invalid\n", self.EMAIL, ["Ada", "grace@example.invalid"]),
            (IDENTITY, "", "", ["Ada", "ada@example.invalid"]),
            ("", "\nGrace\n\ng@example.invalid\n", self.NAME * 2 + self.EMAIL * 2, ["Grace", "g@example.invalid"]),  # empty: again
        ):
            with self.subTest(before=before, typed=typed):
                self.gitconfig.write_text(before)
                r = self.in_a_terminal(typed)
                self.assertEqual((r.returncode, r.stderr), (0, asked), r.stdout)
                self.assertEqual(identity(), after)
                if before == IDENTITY:
                    self.assertEqual(self.gitconfig.read_text(), IDENTITY)  # byte for byte
        self.gitconfig.write_text("")
        r = self.setup()  # no terminal: nobody to ask
        self.assertEqual((r.returncode, r.stderr, self.gitconfig.read_text()), (0, "", ""), r.stdout)

    def test_in_a_terminal_it_asks_once_what_to_call_the_assistant_and_stores_the_answer(self):
        path = self.profile_settings({"runtime": "claude"})
        r = self.in_a_terminal("Ada\n")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(r.stderr, "What should your assistant be called? [Herdwright] ")
        self.assertRegex(r.stdout, r"(?m)^name +Ada \(change it: bin/hw name --set <name>\)$")
        self.assertEqual(json.loads(path.read_text()), {"runtime": "claude", "assistant_name": "Ada"})
        again = self.in_a_terminal("Grace\n")  # asked once: the stored name is the user's
        self.assertEqual(again.stderr, "")
        self.assertRegex(again.stdout, r"(?m)^name +Ada \(")
        self.assertEqual(json.loads(path.read_text())["assistant_name"], "Ada")

    def test_no_answer_or_no_terminal_keeps_the_default_name_and_stores_nothing(self):
        path = self.profile_settings({"runtime": "claude"})
        for r in (self.in_a_terminal("\n"), self.setup()):
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertRegex(r.stdout, r"(?m)^name +Herdwright \(change it: bin/hw name --set <name>\)$")
            self.assertEqual(json.loads(path.read_text()), {"runtime": "claude"})

    def test_without_a_profile_it_does_not_ask(self):
        r = self.in_a_terminal("Ada\n")
        self.assertEqual(r.stderr, "")
        self.assertNotRegex(r.stdout, r"(?m)^name ")

    def test_asked_for_help_it_says_what_it_does_and_changes_nothing(self):
        for flag in ("--help", "-h"):
            r = subprocess.run([str(self.repo / "bin" / "hw-setup"), flag], cwd=self.repo, env=self.env, capture_output=True, text=True)
            self.assertEqual(r.returncode, 0)
            self.assertIn("--github", r.stdout)
            self.assertIn("hw-setup: check Herdwright's prerequisites", r.stdout)
            self.assertIn("on macOS, in a terminal, it asks once and installs what is missing", r.stdout)
            self.assertNotIn("installs nothing", r.stdout)
            self.assertNotIn("ok ", r.stdout)
        self.assertEqual(self.hooks_path(), "")

    def test_running_it_again_changes_nothing(self):
        first, again = self.setup(), self.setup()
        self.assertEqual((again.returncode, again.stdout), (first.returncode, first.stdout))
        self.assertEqual(self.hooks_path(), "hooks")

    def spaced_checkout(self, name="my checkout"):
        """Move the checkout to a path with a space; returns where setup writes the `herdwright` command."""
        self.repo = self.repo.rename(self.root / name)
        return self.root / "home" / ".local" / "bin" / "herdwright"

    def test_setup_makes_a_herdwright_command_that_opens_this_checkout_from_anywhere(self):
        command = self.spaced_checkout("it's my checkout")
        r = self.setup()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("herdwright", "\n".join(r.stdout.splitlines()[-4:]))
        (self.repo / "bin").unlink()
        (self.repo / "bin").mkdir()
        (self.repo / "bin" / "hw").write_text('#!/bin/sh\necho "$0 $*"\n')
        (self.repo / "bin" / "hw").chmod(0o755)
        ran = subprocess.run([command, "--more"], cwd=self.root, env=self.env, capture_output=True, text=True, timeout=60)
        self.assertEqual((ran.stdout, ran.stderr), (f"{self.repo}/bin/hw open --more\n", ""))

    def test_running_setup_again_leaves_the_herdwright_command_as_it_was(self):
        command = self.spaced_checkout()
        first = self.setup()
        before = (command.read_bytes(), command.stat().st_mtime_ns)
        again = self.setup()
        self.assertEqual((command.read_bytes(), command.stat().st_mtime_ns), before)
        self.assertEqual(again.stdout, first.stdout)

    def test_a_herdwright_that_is_not_ours_is_named_and_left_alone(self):
        command = self.spaced_checkout()
        command.parent.mkdir(parents=True)
        own = self.root / "own-herdwright"
        own.write_text("#!/bin/sh\necho mine\n")
        own.chmod(0o755)
        for name, make in (("file", lambda: command.write_text("#!/bin/sh\necho mine\n")), ("link", lambda: command.symlink_to(own))):
            with self.subTest(name):
                command.unlink(missing_ok=True)
                make()
                before = (command.is_symlink(), command.read_bytes())
                r = self.setup()
                self.assertEqual((r.returncode, command.is_symlink(), command.read_bytes()), (0, *before), r.stdout)
                self.assertIn(str(command), r.stdout)
                self.assertIn(f"{self.repo}/bin/hw open", r.stdout)
        with self.subTest("earlier on PATH"):
            command.unlink()
            ahead = self.root / "ahead"
            ahead.mkdir()
            own.rename(ahead / "herdwright")
            r = self.setup(extra_path=[ahead])
            self.assertEqual((ahead / "herdwright").read_text(), "#!/bin/sh\necho mine\n")
            self.assertIn(str(ahead / "herdwright"), r.stdout)
            self.assertIn(f"{self.repo}/bin/hw open", r.stdout)

    def test_another_checkouts_command_stays_until_that_checkout_is_gone(self):
        command = self.spaced_checkout("the first")
        self.setup()
        first, written = self.repo, command.read_bytes()
        self.repo = self.root / "the second"
        self.repo.mkdir()
        (self.repo / "bin").symlink_to(HOME / "bin")
        self.git("init", "-q", "-b", "main")
        r = self.setup()
        self.assertEqual(command.read_bytes(), written)
        self.assertIn(str(first), r.stdout)
        self.assertIn(f"rm '{command}' && '{self.repo}/bin/hw-setup'", r.stdout)
        first.rename(self.root / "gone")
        self.setup()
        self.assertIn(str(self.repo), command.read_text())
        self.assertNotIn(str(first), command.read_text())

    def test_a_later_terminal_finds_herdwright(self):
        zprofile, line = self.root / "home" / ".zprofile", 'export PATH="$HOME/.local/bin:$PATH"'
        r = self.setup()
        self.assertFalse(zprofile.exists())  # without a terminal the line is only printed
        self.assertIn(line, r.stdout)
        r = self.in_a_terminal("")
        self.assertEqual(zprofile.read_text(), line + "\n", r.stdout)
        self.assertIn("find herdwright: ", r.stdout)

    def test_it_works_on_its_own_checkout_wherever_it_is_run_from(self):
        elsewhere = self.root / "elsewhere"
        elsewhere.mkdir()
        subprocess.run(["git", "init", "-q"], cwd=elsewhere, env=self.env, check=True)
        self.assertEqual(self.setup(cwd=elsewhere).returncode, 0)
        self.assertEqual(self.hooks_path(), "hooks")
        r = subprocess.run(["git", "config", "--get", "core.hooksPath"], cwd=elsewhere, env=self.env, capture_output=True, text=True)
        self.assertEqual(r.stdout, "")

    def test_a_hooks_path_someone_else_set_is_left_alone(self):
        self.git("config", "core.hooksPath", ".husky")
        r = self.setup()
        self.assertIn("WARNING  core.hooksPath is '.husky'; not changing it", r.stderr)
        self.assertNotIn("git guard hooks installed", r.stdout)
        self.assertEqual(self.hooks_path(), ".husky")

    def test_hooks_that_will_stop_running_are_named(self):
        old = self.repo / ".git" / "hooks" / "pre-commit"
        old.parent.mkdir(exist_ok=True)
        old.write_text("#!/bin/sh\n")
        r = self.setup()
        self.assertIn("note     .git/hooks/pre-commit will no longer run (core.hooksPath=hooks)", r.stdout)
        self.assertNotIn(".sample will no longer run", r.stdout)

    def test_an_existing_profile_is_reported_with_its_branch(self):
        (self.repo / "profile").mkdir()
        (self.repo / "profile" / "profile.md").write_text("# A profile\n")
        self.git("checkout", "-q", "-b", "profile/me")
        r = self.setup()
        self.assertRegex(r.stdout, rf"(?m)^ok +profile present at {self.repo}/profile \(branch: profile/me\)$")
        self.assertNotIn("no profile yet", r.stdout)

    def test_an_existing_profile_is_left_byte_for_byte(self):
        self.profile_settings({"runtime": "claude"})
        profile = self.repo / "profile" / "profile.md"
        profile.write_bytes(b"# Mine\r\n\n  no newline at the end")
        self.in_a_terminal("y\nAda\n", missing=["herdr"])
        self.assertEqual(profile.read_bytes(), b"# Mine\r\n\n  no newline at the end")

    def test_a_profile_kept_elsewhere_is_found_through_its_variable(self):
        """The script looked under the checkout only, said "no profile yet" and wrote no runtime."""
        elsewhere = self.root / "my-profile"
        (elsewhere / "config").mkdir(parents=True)
        (elsewhere / "profile.md").write_text("# A profile\n")
        self.env |= {"HW_PROFILE_DIR": str(elsewhere)}
        r = self.setup(runtimes=("opencode",))
        self.assertRegex(r.stdout, rf"(?m)^ok +profile present at {elsewhere} ")
        self.assertNotIn("no profile yet", r.stdout)
        self.assertEqual(json.loads((elsewhere / "config" / "settings.json").read_text()), {"runtime": "opencode"})


if __name__ == "__main__":
    unittest.main()
