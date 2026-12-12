"""The real-shell helper (real_shell.Scratch) the guard tests hold their answers against: each case starts from the
same scratch folder, whatever the case before it did there."""
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from real_shell import Scratch


def tree(folder):
    """Every path under `folder` with its type, mode, size and link target."""
    out = {}
    for path in sorted(Path(folder).rglob("*")):
        st = path.lstat()
        out[str(path.relative_to(folder))] = (st.st_mode, None if path.is_dir() else st.st_size,
                                              os.readlink(path) if path.is_symlink() else None)
    return out


class ScratchTests(unittest.TestCase):
    def setUp(self):
        root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, root)
        self.s = Scratch(root)
        self.clean = tree(self.s.top)

    def test_a_case_that_changed_the_folder_never_leaks_into_the_next(self):
        for line in ("echo y > x", "chmod 000 sub", "rm afile", "ln -sfn afile link", "touch ../repo/new && git -C ../repo add new"):
            with self.subTest(line):
                self.s.reaches(line, "bash")
                self.assertEqual(tree(self.s.top), self.clean)

    def test_a_failed_delete_names_every_path_left(self):
        left = [str(path) for path in self.s.top.rglob("*")]
        with mock.patch("real_shell.shutil.rmtree", side_effect=OSError(66, "Directory not empty")):
            with self.assertRaises(OSError) as raised:
                self.s.fresh()
        self.assertEqual(raised.exception.errno, 66)
        notes = "\n".join(getattr(raised.exception, "__notes__", []))
        for path in left:
            self.assertIn(path, notes)

    def test_case_lines_run_git_maintenance_in_the_foreground(self):
        trace = self.s.top.parent / "trace"
        env = self.s.env | {"GIT_TRACE": str(trace)}  # unlike GIT_CONFIG_*, git passes it to the receiving side too
        for line in ("git commit -q --allow-empty -m x", "git push -q ../repo HEAD:refs/heads/evil",
                     "git push -q origin HEAD:refs/heads/evil2"):
            subprocess.run(line, shell=True, cwd=self.s.top / "clone", env=env, check=True, capture_output=True)
        runs = [l for l in trace.read_text().splitlines() if "maintenance run" in l]
        self.assertTrue(runs)
        self.assertEqual([l for l in runs if "--detach" in l], [])
