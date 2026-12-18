"""Run a command line for real in bash or zsh next to a scratch project repo and say whether it reached the repo: what
the guards' answers are held against (tests of hw-pretool and hw-deny)."""

import os
import shutil
import subprocess
from pathlib import Path

from probe_git_reads import probe_repo, repo_state


class Scratch:
    """Under `root`, the folder `top` with: `repo` (probe_repo: a project repo with history), `home` (a repo of its
    own with the file `afile`, the folders `sub`, `+1` and `kept`, which holds a file git tracks, and `link`, a link
    to `sub`), `clone` (a clone of `repo`, its `origin`) and `mark` (a program that leaves `ran` behind when anything
    runs it). `reaches` runs a line there and makes the folder fresh again."""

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
            subprocess.run(["chmod", "-R", "u+rwx", str(self.top)], capture_output=True)  # a line may have closed a folder
            try:
                shutil.rmtree(self.top)
            except OSError as error:  # name what is left, so the next such failure shows its culprit (T368)
                # os.walk skips a folder it cannot read, so the listing never hides the delete's own error
                left = sorted(os.path.join(d, n) for d, dirs, files in os.walk(self.top) for n in dirs + files)
                error.add_note("left under the scratch folder:\n" + "\n".join(left))
                raise
        shutil.copytree(self.template, self.top, symlinks=True)

    def line(self, template):
        """A case's command line with its places filled in: {repo}, {home}, {clone}, {parent} (the folder that holds
        them) and {mark}."""
        return template.format(repo=self.repo, home=self.home, clone=self.top / "clone", parent=self.top, mark=self.top / "mark").replace("\\n", "\n")

    def reaches(self, line, shell, cwd="home"):
        """Whether `line`, run for real by `shell` standing in the folder `cwd`, changes the project repo or runs
        `mark`."""
        before = repo_state(self.repo)
        subprocess.run(
            [shell, "-f", "-c", line] if shell == "zsh" else [shell, "-c", line],
            cwd=self.top / cwd,
            env=self.env,
            capture_output=True,
            stdin=subprocess.DEVNULL,
            timeout=30,
        )
        reached = (self.top / "ran").exists() or repo_state(self.repo) != before
        self.fresh()
        return reached
