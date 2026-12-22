"""docs/install.sh, the one pasted command: run for real, arriving on stdin through a pipe with a terminal to answer on,
in a throwaway HOME with a PATH that holds exactly the tools a test wants found. It clones this checkout's bin/ (through
git's `url.<base>.insteadOf`), runs its bin/hw-setup and opens the coordinator in a fake herdr. Nothing is downloaded or
installed."""

import fcntl
import os
import pty
import shutil
import subprocess
import sys
import tempfile
import termios
import unittest
from pathlib import Path

import test_hw_setup as fakes
from _e2e import FAKES, clean_env, store

HOME = Path(__file__).resolve().parents[1]
SCRIPT = HOME / "docs" / "install.sh"
UPSTREAM = "https://github.com/SumitKPandit/Herdwright.git"
SHELL_TOOLS = ("dirname", "head", "env", "sh", "bash", "grep", "tail", "git", "python3")
HERDR = "curl -fsSL https://herdr.dev/install.sh"
AGAIN = "run the same command again"
# the runtime, as the coordinator's pane runs it: what it was started with, and where
FAKE_RUNTIME = """#!/bin/sh
case "$1" in
  --version) echo '9.9.9 (fake)';;
  auth) echo "opencode $*" >> "$FAKE_LOG";;
  *) echo "$PWD: $*" >> "$FAKE_STARTED";;
esac
"""


class InstallCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.home, self.tools = self.root / "home", self.root / "tools"
        self.home.mkdir()
        self.checkout = self.home / "herdwright"
        self.herdr_world = self.root / "herdr"
        self.herdr_world.mkdir()
        self.env = clean_env(self.home)
        self.source = self.root / "source"
        for folder in ("bin", "templates", "hooks"):
            shutil.copytree(HOME / folder, self.source / folder, ignore=shutil.ignore_patterns("__pycache__"))
        for args in (("init", "-q", "-b", "main"), ("add", "."), ("commit", "-q", "-m", "x")):
            subprocess.run(["git", *args], cwd=self.source, env=self.env, check=True)
        config = self.root / "gitconfig"
        config.write_text(f'[url "{self.source}"]\n\tinsteadOf = {UPSTREAM}\n')
        self.env |= {"GIT_CONFIG_GLOBAL": str(config)}

    def machine(self, have=(), apple_tools=True, platform="Darwin"):
        """The Mac's PATH folder: the shell's tools, git, python3, and of herdr, claude and opencode those in `have`."""
        shutil.rmtree(self.tools, ignore_errors=True)
        self.tools.mkdir()
        installables = self.root / "fakes"
        installables.mkdir(exist_ok=True)
        if not (installables / "herdr").exists():
            (installables / "herdr").symlink_to(FAKES / "bin" / "herdr")
            for runtime in ("claude", "opencode"):
                (installables / runtime).write_text(FAKE_RUNTIME)
                (installables / runtime).chmod(0o755)
        for tool in SHELL_TOOLS:
            (self.tools / tool).symlink_to(sys.executable if tool == "python3" else shutil.which(tool))
        for tool in have:
            (self.tools / tool).symlink_to(installables / tool)
        for name, text in (
            ("uname", f"#!/bin/sh\necho {platform}\n"),
            ("curl", fakes.FAKE_CURL),
            ("xcode-select", fakes.FAKE_XCODE_SELECT),
            ("pgrep", fakes.FAKE_PGREP),
            ("sleep", fakes.FAKE_SLEEP),
        ):
            (self.tools / name).write_text(text)
            (self.tools / name).chmod(0o755)
        for name in ("apple-installed", "apple-installing"):
            (self.root / name).unlink(missing_ok=True)
        return self.env | {
            "PATH": str(self.tools),
            "FAKE_LOG": str(self.root / "calls.log"),
            "FAKE_STARTED": str(self.root / "started.log"),
            "FAKE_STATE": str(self.root),
            "FAKE_TOOLS": str(self.tools),
            "FAKE_HERDR_DIR": str(self.herdr_world),
            "FAKE_NO_APPLE_TOOLS": "" if apple_tools else "1",
            "HW_HOMEBREW_BINS": str(self.root / "homebrew"),
        }

    def run_script(self, typed="", env=None, terminal=True, script=None, **machine):
        """`curl ... | sh`: the script on stdin, the person's answers typed into the terminal the session has."""
        env = (self.machine(**machine)) | (env or {})
        user, slave = pty.openpty()
        self.addCleanup(os.close, user)
        self.addCleanup(os.close, slave)
        os.write(user, typed.encode())
        return subprocess.run(
            [shutil.which("sh")],
            input=SCRIPT.read_text() if script is None else script,
            cwd=self.home,
            env=env,
            capture_output=True,
            text=True,
            timeout=90,
            start_new_session=True,  # no terminal of the test's own: the script's /dev/tty is ours, or none
            pass_fds=(slave,),
            preexec_fn=(lambda: fcntl.ioctl(slave, termios.TIOCSCTTY, 0)) if terminal else None,
        )

    def lines(self, name):
        path = self.root / name
        return path.read_text().splitlines() if path.exists() else []

    def installs(self):
        return [line for line in self.lines("calls.log") if line != "xcode-select -p"]

    def herdr_calls(self):
        return store.read(self.herdr_world)["calls"]

    def opened(self, r):
        """Herdwright ran to the end: the coordinator was typed into a herdr pane for the checkout, and herdr attached."""
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        state = store.read(self.herdr_world)
        pane = next(p for p in state["panes"].values() if p["cwd"] == str(self.checkout))
        self.assertTrue(pane)
        self.assertEqual(state["calls"][-1], [])  # `herdr`
        return next(c for c in reversed(state["calls"]) if c[:2] == ["pane", "run"])[3]

    def git(self, *args):
        return subprocess.run(["git", *args], cwd=self.checkout, env=self.env, capture_output=True, text=True, check=True).stdout.strip()

    def test_nothing_installed_it_installs_each_tool_gets_the_code_and_opens_the_coordinator(self):
        for runtime, installer in (("claude", "https://claude.ai/install.sh"), ("opencode", "https://opencode.ai/v2/install")):
            with self.subTest(runtime):
                shutil.rmtree(self.checkout, ignore_errors=True)
                shutil.rmtree(self.herdr_world, ignore_errors=True)
                self.herdr_world.mkdir()
                for name in ("calls.log", "started.log"):
                    (self.root / name).unlink(missing_ok=True)
                r = self.run_script(f"{runtime}\ny\n", apple_tools=False)
                command = self.opened(r)
                login = ["opencode auth login"] if runtime == "opencode" else []
                self.assertEqual(self.installs(), ["xcode-select --install", HERDR, f"curl -fsSL {installer}", *login])
                self.assertEqual(self.git("log", "-1", "--format=%s"), "x")
                if runtime == "claude":
                    self.assertEqual(self.lines("started.log"), [f"{self.checkout}: Hello"])
                else:
                    self.assertEqual(command, f"{self.checkout}/bin/hw coordinator --greet")

    def test_with_some_or_all_installed_only_what_is_missing_is_installed_and_the_runtime_is_not_asked_for(self):
        for have, typed, installed in (
            ((), "claude\ny\n", [HERDR, "curl -fsSL https://claude.ai/install.sh"]),  # only git
            (("claude",), "y\n", [HERDR]),  # all but herdr
            (("herdr", "opencode"), "", []),  # everything, with the other runtime only
        ):
            with self.subTest(have):
                shutil.rmtree(self.checkout, ignore_errors=True)
                (self.root / "calls.log").unlink(missing_ok=True)
                r = self.run_script(typed, have=have)
                self.opened(r)
                self.assertEqual(self.installs(), installed)
                self.assertEqual("Which runtime" in r.stderr, not {"claude", "opencode"} & set(have))

    def test_run_again_it_pulls_and_asks_nothing_keeps_the_profile_and_opens_no_second_coordinator(self):
        self.opened(self.run_script("", have=("herdr", "claude")))
        profile = self.checkout / "profile"
        (profile / "profile.md").write_bytes(b"# Mine")
        (self.checkout / "local.txt").write_text("mine\n")
        self.git("add", "local.txt")
        self.git("commit", "-q", "-m", "mine")
        head = self.git("rev-parse", "HEAD")
        with store.locked(self.herdr_world) as state:  # the coordinator the first run opened is running
            next(iter(state["panes"].values()))["agent"] = store.new_agent("hw", "claude", [])
            state["calls"].clear()
        r = self.run_script("", have=("herdr", "claude"))
        self.assertEqual((r.returncode, r.stderr), (0, ""), r.stdout)
        self.assertEqual((self.git("rev-parse", "HEAD"), (profile / "profile.md").read_bytes()), (head, b"# Mine"))
        self.assertNotIn(["workspace", "create"], [c[:2] for c in self.herdr_calls()])
        self.assertEqual(self.herdr_calls()[-1], [])

    def test_something_else_at_the_folder_is_named_and_left_alone(self):
        for make in (lambda: self.checkout.write_text("mine"), lambda: (self.checkout / "notes").mkdir(parents=True)):
            with self.subTest():
                if self.checkout.is_dir():
                    shutil.rmtree(self.checkout)
                self.checkout.unlink(missing_ok=True)
                make()
                before = sorted(p.name for p in self.home.rglob("*"))
                r = self.run_script(have=("herdr", "claude"))
                self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
                self.assertIn(f"{self.checkout} exists and is not Herdwright", r.stdout.splitlines()[-1])
                self.assertEqual(sorted(p.name for p in self.home.rglob("*")), before)
                self.assertEqual(self.herdr_calls(), [])

    def test_an_older_checkout_is_named_with_the_line_that_updates_it(self):
        (self.checkout / ".git").mkdir(parents=True)
        (self.checkout / "bin").mkdir()
        (self.checkout / "bin" / "hw-setup").write_text("#!/bin/sh\n")
        r = self.run_script(have=("herdr", "claude"))
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn(f"git -C {self.checkout} pull", r.stdout.splitlines()[-1])

    def test_declined_cancelled_or_failed_it_starts_nothing_and_says_what_to_do(self):
        def last(r, words):
            self.assertNotEqual(r.returncode, 0, r.stdout)
            self.assertIn(words, r.stdout.splitlines()[-1])
            self.assertEqual(self.herdr_calls(), [])

        with self.subTest("n at the question"):
            last(self.run_script("claude\nn\n"), AGAIN)
        with self.subTest("a failed installer"):
            last(self.run_script("claude\ny\n", env={"FAKE_FAIL": "herdr"}), AGAIN)
        with self.subTest("Apple's dialog closed"):
            shutil.rmtree(self.checkout)
            last(self.run_script(env={"FAKE_APPLE_CANCELLED": "1"}, apple_tools=False), AGAIN)
            self.assertFalse(self.checkout.exists())
        with self.subTest("a failed download of the code"):
            shutil.rmtree(self.source)
            last(self.run_script(have=("herdr", "claude")), AGAIN)
            self.assertFalse(self.checkout.exists())
        with self.subTest("no terminal"):
            last(self.run_script(terminal=False), "Terminal")
        with self.subTest("Linux"):
            last(self.run_script(platform="Linux"), "reference.md")
        self.assertFalse(self.checkout.exists())

    def test_a_script_that_only_partly_arrived_does_nothing(self):
        text = SCRIPT.read_text()
        ends = [i + 1 for i, c in enumerate(text[:-1]) if c == "\n"]
        self.assertGreater(len(ends), 10)
        for end in ends:
            piece = text[:end]
            if piece.rstrip().endswith("\nmain"):
                continue
            self.run_script(script=piece, apple_tools=False)
            self.assertEqual((self.installs(), list(self.home.iterdir())), ([], []), piece[-200:])


if __name__ == "__main__":
    unittest.main()
