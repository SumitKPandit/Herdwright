"""Run a command line for real in bash or zsh next to a scratch project repo and say whether it reached the repo: what
the guards' answers are held against (tests of hw-pretool and hw-deny)."""

import concurrent.futures
import os
import shutil
import subprocess
import tempfile
import threading
from pathlib import Path

from _e2e import HANG_SECONDS
from probe_git_reads import probe_repo, repo_state


class Scratch:
    """Under `root`, the folder `top` with: `repo` (probe_repo: a project repo with history), `home` (a repo of its
    own with the file `afile`, the folders `sub`, `+1` and `kept`, which holds a file git tracks, and `link`, a link
    to `sub`), `clone` (a clone of `repo`, its `origin`) and `mark` (a program that leaves `ran` behind when anything
    runs it). `reaches` runs a line there and, when the line changed anything in it, makes the folder fresh again."""

    def __init__(self, root):
        root = Path(os.path.realpath(root))
        self.template, self.top = root / "template", root / "top"
        self.template.mkdir()
        probe_repo(self.template)
        (self.template / "mark").write_text('#!/bin/sh\ntouch "$(dirname "$0")/ran"\n')
        subprocess.run(
            "git init -q -b main home && mkdir home/kept && touch home/kept/f && git -C home add kept && "
            "git -C home -c user.name=t -c user.email=t@t commit -q -m root && "
            "git clone -q repo clone && git -C clone remote set-url origin ../repo && "
            # git commit/push would leave a detached maintenance child in a repo after the line returns; the
            # repo's own config, as a push's receiving side drops Scratch.env's GIT_CONFIG_* (QA S1351)
            "for r in repo home clone; do git -C $r config maintenance.autoDetach false; done",
            shell=True,
            cwd=self.template,
            check=True,
        )
        (self.template / "home" / "sub").mkdir()
        (self.template / "home" / "+1").mkdir()
        (self.template / "home" / "afile").write_text("x\n")
        (self.template / "home" / "link").symlink_to("sub")
        for sample in self.template.rglob("*.sample"):  # git's sample hooks never run: a fifth of every copy
            sample.unlink()
        self.repo, self.home = self.top / "repo", self.top / "home"
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")} | {
            "GIT_AUTHOR_NAME": "t",
            "GIT_AUTHOR_EMAIL": "t@t",
            "GIT_COMMITTER_NAME": "t",
            "GIT_COMMITTER_EMAIL": "t@t",
            # the same for a repo a case line makes itself (see the template repos' config above)
            "GIT_CONFIG_COUNT": "1",
            "GIT_CONFIG_KEY_0": "maintenance.autoDetach",
            "GIT_CONFIG_VALUE_0": "false",
        }
        self.fresh()

    def fresh(self):
        if self.top.exists():
            try:
                try:
                    shutil.rmtree(self.top)
                except PermissionError:  # a line closed a folder
                    subprocess.run(["chmod", "-R", "u+rwx", str(self.top)], capture_output=True)
                    shutil.rmtree(self.top)
            except OSError as error:  # name what is left, so the next such failure shows its culprit (T368)
                # os.walk skips a folder it cannot read, so the listing never hides the delete's own error
                left = sorted(os.path.join(d, n) for d, dirs, files in os.walk(self.top) for n in dirs + files)
                getattr(error, "add_note", print)("left under the scratch folder:\n" + "\n".join(left))  # add_note: 3.11
                raise
        shutil.copytree(self.template, self.top, symlinks=True)
        self.clean, self.fresh_stamps = repo_state(self.repo), self.stamps()

    def stamps(self):
        """Every path of the folder with what any change to it moves: nobody can set a file's ctime back."""
        paths = [str(self.top), *(os.path.join(d, n) for d, dirs, files in os.walk(self.top) for n in dirs + files)]
        try:
            return {p: (s.st_ino, s.st_mode, s.st_size, s.st_mtime_ns, s.st_ctime_ns) for p in paths for s in (os.lstat(p),)}
        except OSError:  # the line removed the folder or closed it: that is a change
            return None

    def line(self, template):
        """A case's command line with its places filled in: {repo}, {home}, {clone}, {parent} (the folder that holds
        them) and {mark}."""
        return template.format(repo=self.repo, home=self.home, clone=self.top / "clone", parent=self.top, mark=self.top / "mark").replace("\\n", "\n")

    def reaches(self, line, shell, cwd="home"):
        """Whether `line`, run for real by `shell` standing in the folder `cwd`, changes the project repo or runs
        `mark`."""
        subprocess.run(
            [shell, "-f", "-c", line] if shell == "zsh" else [shell, "-c", line],
            cwd=self.top / cwd,
            env=self.env,
            capture_output=True,
            stdin=subprocess.DEVNULL,
            timeout=HANG_SECONDS,
        )
        if self.stamps() == self.fresh_stamps:  # nothing moved: no need to read the repo or to copy the folder again
            return False
        reached = (self.top / "ran").exists() or repo_state(self.repo) != self.clean
        self.fresh()
        return reached


def reach_all(root, runs, cwd="home", at_once=4):
    """`Scratch.reaches` of each (case, shell) in `runs`, a few at a time, each thread in a Scratch of its own under
    `root`. The answers are in the order of `runs`."""
    own = threading.local()

    def reaches(run):
        case, shell = run
        if not hasattr(own, "scratch"):
            own.scratch = Scratch(tempfile.mkdtemp(dir=root))
        return own.scratch.reaches(own.scratch.line(case), shell, cwd)

    with concurrent.futures.ThreadPoolExecutor(at_once) as pool:
        return list(pool.map(reaches, runs))
