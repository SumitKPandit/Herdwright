"""`hw-employee finish`: how a hat session ends (plan ticked, verdict stored with the code it is about) and the Stop guard."""

import gc
import io
import json
import shutil
import os
import shlex
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

import _load  # noqa: F401

import hwemployee as emp
import hwlib
from test_hw_employee import ProfileCase, run

SESSIONS = """CREATE TABLE IF NOT EXISTS sessions (id INTEGER PRIMARY KEY, task_id INTEGER, repo TEXT, base TEXT, branch TEXT,
  worktree TEXT, agent TEXT, pane_id TEXT, scratch TEXT, brief TEXT, pr_url TEXT, pr_state TEXT, status TEXT DEFAULT 'running', created_at TEXT, updated_at TEXT);
CREATE TABLE IF NOT EXISTS tasks (id INTEGER PRIMARY KEY, title TEXT, status TEXT DEFAULT 'active');
CREATE TABLE IF NOT EXISTS events (id INTEGER PRIMARY KEY, task_id INTEGER, ts TEXT, kind TEXT, text TEXT);"""


class AssignDb(ProfileCase):
    """A profile with a task DB and helpers that seed hat sessions straight into it."""

    def setUp(self):
        super().setUp()
        self.enterContext(patch.dict(os.environ))
        for k in ("HW_SESSION", "HW_HAT", "HERDR_PANE_ID"):  # a test run inside a worker session must not inherit its identity
            os.environ.pop(k, None)
        gc.collect()  # connections other test modules leaked warn when collected: not inside a captured `finish` run
        self.conn = emp.connect()
        self.addCleanup(self.conn.close)
        self.conn.executescript(SESSIONS)
        hwlib.ensure_session_schema(self.conn)
        self.conn.execute("INSERT INTO tasks(id, title) VALUES (20, 'Role guard'), (21, 'Other')")
        self.conn.commit()
        self.n = 0
        (self.profile / ".cache").mkdir()  # Herdwright: the session holding the lock, in the pane `hwpane` (herdr says so)
        self.lock = {"pane": "hwpane", "agent_session": "hw-agent", "pid": 4242}
        (self.profile / ".cache" / "hw.lock").write_text(json.dumps(self.lock))
        self.enterContext(patch.object(emp, "herdr_session", {"hwpane": "hw-agent"}.get))
        # the process tree, as herdr and the kernel report it: the pane this test's process runs in (None: in no pane) and its ancestors
        self.proc_pane, self.ancestry = None, [999, 4242]
        self.enterContext(patch.object(emp, "process_pane", lambda hint=None: self.proc_pane))
        self.enterContext(patch.object(emp, "ancestors", lambda pid=None: self.ancestry))

    def hw_shell(self, **env):
        """Herdwright's own shell: its process runs in the herdr pane of the session holding the lock (the lock's pid is an ancestor)."""
        self.proc_pane = "hwpane"
        return patch.dict(os.environ, {"HERDR_PANE_ID": "hwpane", **env})

    def as_hw(self, *argv):
        with self.hw_shell():
            return run("finish", "--as-hw", *argv)

    def seed(self, hat, status="running", tid=20, branch="story/abc-20-guard", repo="api", verdict=None, pr=None, pr_state=None, plan=None, core_start=None):
        """`plan` is the session's own plan file name under briefs/ (what spawn records from the brief)."""
        self.n += 1
        self.conn.execute(
            "INSERT INTO sessions(id,task_id,repo,base,branch,worktree,agent,status,hat,verdict,pr_url,pr_state,plan,core_start,created_at,updated_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                self.n,
                tid,
                repo,
                "main",
                branch,
                "/wt",
                f"{hat}-t{tid}-{self.n}",
                status,
                hat,
                verdict,
                pr,
                pr_state,
                str(self.profile / "briefs" / plan) if plan else None,
                core_start,
                f"2026-10-2{self.n % 10} 09:00",
                "x",
            ),
        )
        self.conn.commit()
        return self.n


class ProcessTreeTests(unittest.TestCase):
    """`process_pane` and `ancestors` against a fake `herdr` and the real process tree."""

    def fake_herdr(self, panes):
        """A `herdr` that lists `panes` ({id: shell_pid}) and answers process-info for each."""
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        script = Path(tmp.name) / "herdr"
        script.write_text(
            "#!/usr/bin/env python3\nimport json, sys\npanes = %r\na = sys.argv[1:]\n"
            "if a[:2] == ['pane', 'list']:\n    r = {'panes': [{'pane_id': p} for p in panes]}\n"
            "else:\n    r = {'process_info': {'shell_pid': panes[a[3]], 'foreground_processes': []}}\n"
            "print(json.dumps({'result': r}))\n" % panes
        )
        script.chmod(0o755)
        self.enterContext(patch.dict(os.environ, {"PATH": f"{tmp.name}:{os.environ['PATH']}"}))

    def test_the_pane_is_the_one_whose_shell_is_an_ancestor_whatever_the_hint_says(self):
        chain = emp.ancestors()
        self.assertEqual(chain[0], os.getpid())
        self.assertIn(os.getppid(), chain)
        self.fake_herdr({"w1:p1": 999999, "w1:p2": os.getppid(), "w1:p3": 888888})
        for hint in (None, "w1:p1", "w1:p3", "w1:p2"):  # a forged hint changes nothing
            self.assertEqual(emp.process_pane(hint), "w1:p2", hint)

    def test_a_fake_ps_first_on_path_does_not_change_the_ancestors(self):
        real = emp.ancestors()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        fake = Path(tmp.name) / "ps"
        fake.write_text("#!/bin/sh\necho 4242\n")  # every pid's parent is the lock's pid
        fake.chmod(0o755)
        with patch.dict(os.environ, {"PATH": f"{tmp.name}:{os.environ['PATH']}"}):
            self.assertEqual(emp.ancestors(), real)
            self.assertNotIn(4242, emp.ancestors())

    def test_a_process_in_no_pane_or_without_herdr_has_none(self):
        self.fake_herdr({"w1:p1": 999999})
        self.assertIsNone(emp.process_pane("w1:p1"))
        with patch.dict(os.environ, {"PATH": "/nonexistent"}):
            self.assertIsNone(emp.process_pane())


class StopGuardTests(AssignDb):
    def stop(self, payload=None, env=None):
        env = {"HW_HAT": "build", "HW_SESSION": "S1"} if env is None else env
        with patch.dict(os.environ, env), patch.object(sys, "stdin", io.StringIO(json.dumps(payload or {}))):
            return run("stop-guard")

    def report_done(self):
        with patch.object(emp, "target_session", lambda *a, **k: 1):
            self.assertEqual(run("report", "needs-decision", "x")[0], 0)
            self.assertEqual(run("report", "done", "built", "--pr", "none", "--qa", "ran it", "--follow-ups", "none", "--learnings", "none")[0], 0)

    def test_a_turn_that_reported_done_without_finish_is_blocked_and_after_finish_it_is_not(self):
        self.seed("build")
        self.assertEqual(self.stop(), (0, "", ""))  # nothing reported yet
        self.report_done()
        code, out, _ = self.stop()
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["decision"], "block")
        self.assertIn("hw-employee finish", json.loads(out)["reason"])
        self.assertEqual(self.as_hw("--session", "S1")[0], 0)
        self.assertEqual(self.stop(), (0, "", ""))

    def test_a_second_stop_in_a_row_and_a_session_without_a_hat_pass(self):
        self.seed("build")
        self.report_done()
        self.assertEqual(self.stop({"stop_hook_active": True})[1], "")
        self.assertEqual(self.stop(env={"HW_SESSION": "S1"})[1], "")

    def test_a_broken_input_fails_open(self):
        with patch.dict(os.environ, {"HW_HAT": "build", "HW_SESSION": "S1"}), patch.object(sys, "stdin", io.StringIO("not json")):
            self.assertEqual(run("stop-guard"), (0, "", ""))


class FinishTests(AssignDb):
    def checkout(self, sid):
        """Make session `sid`'s worktree a real checkout with one commit; returns its path."""
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.git(tmp.name, "init", "-q")
        self.git(tmp.name, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "--allow-empty", "-m", "init")
        self.conn.execute("UPDATE sessions SET worktree=? WHERE id=?", (tmp.name, sid))
        self.conn.commit()
        return tmp.name

    @staticmethod
    def git(path, *a):
        return subprocess.run(["git", "-C", path, *a], check=True, capture_output=True, text=True).stdout.strip()

    def finish(self, *argv, session=1):
        """Herdwright's own shell finishing session `session`."""
        return self.as_hw("--session", f"S{session}", *argv)

    def in_pane(self, sid, pane, hat="build", **env):
        """The environment of a shell inside session `sid`'s herdr pane."""
        self.conn.execute("UPDATE sessions SET pane_id=? WHERE id=?", (pane, sid))
        self.conn.commit()
        self.proc_pane = pane
        return patch.dict(os.environ, {"HERDR_PANE_ID": pane, "HW_HAT": hat, **env})

    def test_a_build_finishes_ticks_its_last_step_and_records_the_finish(self):
        sid = self.seed("build", pr="https://github.com/o/r/pull/5", plan="T20-api-plan.md")
        plan = self.profile / "briefs" / "T20-api-plan.md"
        plan.parent.mkdir()
        plan.write_text("- [x] 1. a\n- [x] 2. b\n- [ ] 3. Raise the PR\n- [ ] 4. Run hw-employee finish and report (HW:DONE)\n")
        code, out, err = self.finish()
        self.assertEqual((code, err), (0, ""), out)
        self.assertEqual(out.splitlines()[0], f"finished S{sid} (build, T20)")
        self.assertIn("plan 3/4 steps ticked (only merge/push/raise-PR steps open)", out)
        self.assertIn("- [x] 4. Run hw-employee finish", plan.read_text())
        self.assertIn(("finish", f"S{sid} build"), [tuple(r) for r in self.conn.execute("SELECT kind, text FROM events")])
        self.assertEqual(self.conn.execute("SELECT verdict, verdict_tree FROM sessions").fetchone()[:], (None, None))

    PLAN = (
        "## Existing behaviour to protect\nNone: the repository has no tests for this code\n\n## New tests\n"
        "| Requirement | Test | Fails today because |\n|---|---|---|\n| greets by name | test_greets_by_name | no name |\n\n## Steps\n"
        "- [{0}] 1. Greet by name. Done when: the test passes. Tests: test_greets_by_name. (~20 min){1}\n"
        "- [ ] 2. Raise a draft PR against main [after-review]. Done when: it is open. (~5 min)\n"
        "- [ ] 3. Run hw-employee finish and report (HW:DONE)\n"
    )

    def planned(self, hat="plan", text=None):
        """A session of `hat` on a real checkout whose plan file holds `text` (default: a test-first plan, nothing ticked)."""
        sid = self.seed(hat, plan="T20-api-plan.md")
        wt = self.checkout(sid)
        self.conn.execute("UPDATE sessions SET core_start=? WHERE id=?", (hwlib.worktree_state(wt) if hat == "plan" else None, sid))
        self.conn.commit()
        plan = self.profile / "briefs" / "T20-api-plan.md"
        plan.parent.mkdir(exist_ok=True)
        plan.write_text(self.PLAN.format(" ", "") if text is None else text)
        return sid, wt, plan

    def test_a_plan_session_finishes_on_a_written_plan_and_leaves_its_steps_to_the_build(self):
        sid, _, plan = self.planned()
        code, out, err = self.finish()
        self.assertEqual((code, err), (0, ""), out)
        self.assertIn(f"plan written: 3 steps for the build ({plan})", out)
        self.assertEqual(plan.read_text(), self.PLAN.format(" ", ""))  # nothing ticked, not even the finish line: it is the build's
        self.assertIn(("finish", f"S{sid} plan"), [tuple(r) for r in self.conn.execute("SELECT kind, text FROM events")])

    def test_a_plan_session_takes_no_verdict(self):
        self.planned()
        self.assertIn("--verdict is for review and qa sessions; this one wore plan", self.finish("--verdict", "clean")[2])

    def test_a_plan_session_finishes_on_what_hw_plan_check_holds(self):
        self.planned(text=self.PLAN.format(" ", "").replace(" Done when: the test passes.", "").replace(" (~20 min)", ""))
        code, _, err = self.finish()
        self.assertEqual(code, 1)
        self.assertIn("step 1: no 'Done when'", err)
        self.assertIn("step 1: no time estimate", err)

    def test_a_plan_session_that_left_an_uncommitted_or_untracked_change_is_refused(self):
        _, wt, _ = self.planned()
        Path(wt, "seen.py").write_text("x = 1\n")
        self.git(wt, "add", ".")
        self.git(wt, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "-m", "a file")
        Path(wt, "left.txt").write_text("from the session before\n")  # what lay there when the plan session began
        self.conn.execute("UPDATE sessions SET core_start=? WHERE id=1", (hwlib.worktree_state(wt),))
        self.conn.commit()
        Path(wt, "x.txt").write_text("untracked\n")
        self.assertIn("changed during this plan session: a plan session writes the plan file only", self.finish()[2])
        Path(wt, "x.txt").unlink()
        Path(wt, "seen.py").write_text("x = 2\n")
        self.assertIn("changed during this plan session", self.finish()[2])
        Path(wt, "seen.py").write_text("x = 1\n")
        self.assertEqual(self.finish()[0], 0)

    def test_a_plan_session_is_not_told_a_gone_start_file_was_committed(self):
        """Nothing uncommitted now, yet the state differs: either a change was committed, or something
        uncommitted at the start is gone now. The refusal must not claim the committed one for the gone case."""
        _, wt, _ = self.planned()
        Path(wt, "seen.py").write_text("x = 1\n")
        self.git(wt, "add", ".")
        self.git(wt, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "-m", "a file")
        Path(wt, "before.txt").write_text("lay there when the session began\n")  # uncommitted at the start
        self.conn.execute("UPDATE sessions SET core_start=? WHERE id=1", (hwlib.worktree_state(wt),))
        self.conn.commit()
        Path(wt, "before.txt").unlink()  # gone now; nothing is uncommitted there
        code, _, err = self.finish()
        self.assertEqual(code, 1)
        self.assertIn("changed during this plan session", err)
        self.assertIn("Nothing is uncommitted there now: the difference is a committed change, or something uncommitted at the start that is gone now.", err)
        self.assertNotIn("the change is committed.", err)
        self.conn.execute("UPDATE sessions SET core_start=? WHERE id=1", (hwlib.worktree_state(wt),))
        self.conn.commit()  # a clean start, then a committed change: the same true sentence
        Path(wt, "seen.py").write_text("x = 2\n")
        self.git(wt, "add", ".")
        self.git(wt, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "-m", "a change")
        code, _, err = self.finish()
        self.assertEqual(code, 1)
        self.assertIn("Nothing is uncommitted there now: the difference is a committed change, or something uncommitted at the start that is gone now.", err)

    def test_a_cache_folder_a_test_run_leaves_behind_does_not_hold_a_plan_session_back_and_any_other_change_still_does(self):
        """A project whose `.gitignore` does not name `__pycache__/` stalled on it. A cache folder no
        file of which is tracked is not a change; a tracked file in a folder of that name is code like any other."""
        _, wt, _ = self.planned()
        self.git(wt, "config", "status.showUntrackedFiles", "all")  # a common setting of the user's: the rule holds under it
        for path in ("pkg/mod.py", "gen/__pycache__/kept.py"):
            Path(wt, path).parent.mkdir(parents=True, exist_ok=True)
            Path(wt, path).write_text("x = 1\n")
        self.git(wt, "add", ".")
        self.git(wt, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "-m", "code")
        self.conn.execute("UPDATE sessions SET core_start=? WHERE id=1", (hwlib.worktree_state(wt),))
        self.conn.commit()
        for path in (
            "__pycache__/test_x.cpython-314.pyc",
            "pkg/__pycache__/mod.cpython-314.pyc",
            ".pytest_cache/v/lastfailed",
            ".mypy_cache/3.14/x.json",
            ".ruff_cache/0.1/y",
        ):
            Path(wt, path).parent.mkdir(parents=True, exist_ok=True)
            Path(wt, path).write_text("cache\n")
        Path(wt, "notes.txt").write_text("a change\n")
        refusal = self.finish()[2]
        self.assertIn("changed during this plan session: a plan session writes the plan file only", refusal)
        self.assertIn("Uncommitted there now: notes.txt.", refusal)  # the refusal names the file, and no cache folder
        self.assertIn("Revert an edit you made; a file that should not be there is removed by a build session or the user", refusal)
        self.assertNotIn("Undo the change", refusal)  # one instruction, and none this session's guard refuses
        Path(wt, "notes.txt").unlink()
        Path(wt, "gen/__pycache__/kept.py").write_text("x = 2\n")
        self.assertIn("Uncommitted there now: gen/__pycache__/kept.py.", self.finish()[2])
        Path(wt, "gen/__pycache__/kept.py").write_text("x = 1\n")
        self.assertEqual(self.finish()[0], 0)

    def test_a_plan_session_removes_the_untracked_files_it_left_with_remove_untracked(self):
        """T314: a plan session's probe of `playwright-cli` left `.playwright-cli/` in the worktree; its guard may delete
        nothing there, so `finish` refused until the user removed it."""
        sid, wt, _ = self.planned()
        Path(wt, ".playwright-cli").mkdir()
        Path(wt, ".playwright-cli", "page.yml").write_text("probe\n")
        Path(wt, "probe.log").write_text("probe\n")
        refusal = self.finish()[2]
        self.assertIn("changed during this plan session", refusal)
        self.assertIn("--remove-untracked", refusal)  # the refusal says how the session clears it itself
        code, out, err = self.finish("--remove-untracked")
        self.assertEqual((code, err), (0, ""), out)
        self.assertIn("removed what appeared untracked since the session started: .playwright-cli/, probe.log", out)
        self.assertFalse(Path(wt, ".playwright-cli").exists() or Path(wt, "probe.log").exists())
        self.assertEqual(hwlib.worktree_state(wt), self.conn.execute("SELECT core_start FROM sessions WHERE id=?", (sid,)).fetchone()[0])

    def test_remove_untracked_removes_nothing_unless_that_alone_restores_the_start(self):
        sid, wt, _ = self.planned()
        Path(wt, "seen.py").write_text("x = 1\n")
        self.git(wt, "add", ".")
        self.git(wt, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "-m", "a file")
        Path(wt, "before.txt").write_text("lay there when the session began\n")
        os.utime(Path(wt, "before.txt"), (1e9, 1e9))  # written before the session started
        self.conn.execute(
            "UPDATE sessions SET core_start=?, created_at=? WHERE id=?", (hwlib.worktree_state(wt), datetime.now().strftime("%Y-%m-%d %H:%M"), sid)
        )
        self.conn.commit()
        Path(wt, "new.txt").write_text("left by this session\n")
        Path(wt, "seen.py").write_text("x = 2\n")  # a tracked file changed too: removing the untracked does not restore the start
        code, _, err = self.finish("--remove-untracked")
        self.assertEqual(code, 1)
        self.assertIn("changed during this plan session", err)
        self.assertTrue(Path(wt, "new.txt").exists() and Path(wt, "before.txt").exists())
        self.assertEqual(Path(wt, "seen.py").read_text(), "x = 2\n")  # tracked code is never touched
        Path(wt, "seen.py").write_text("x = 1\n")
        Path(wt, "before.txt").unlink()  # the start's untracked file is gone: putting it back is not removing
        self.assertEqual(self.finish("--remove-untracked")[0], 1)
        self.assertTrue(Path(wt, "new.txt").exists())
        Path(wt, "before.txt").write_text("lay there when the session began\n")
        os.utime(Path(wt, "before.txt"), (1e9, 1e9))
        (self.profile / "config").mkdir(exist_ok=True)  # an in-place project: other sessions share the checkout
        (self.profile / "config" / "projects.json").write_text(json.dumps({"repos": {"api": {"path": wt, "worktrees": False}}}))
        code, _, err = self.finish("--remove-untracked")
        self.assertEqual(code, 1)
        self.assertIn("--remove-untracked is for a worktree of its own", err)
        self.assertTrue(Path(wt, "new.txt").exists() and Path(wt, "before.txt").exists())
        (self.profile / "config" / "projects.json").write_text(json.dumps({"repos": {}}))
        self.assertEqual(self.finish("--remove-untracked")[:3:2], (0, ""))
        self.assertTrue(Path(wt, "before.txt").exists())
        self.assertFalse(Path(wt, "new.txt").exists())

    def test_another_sessions_scratch_folder_does_not_hold_a_plan_session_back(self):
        sid, wt, _ = self.planned()
        own, other = Path(wt, "T20-plan-t20"), Path(wt, "T2-qa-t2")  # an in-place project: every session's scratch lies in the one checkout
        own.mkdir()
        self.conn.execute("UPDATE sessions SET scratch=?, core_start=? WHERE id=?", (str(own), hwlib.worktree_state(wt, [own]), sid))
        self.conn.execute("UPDATE sessions SET worktree=?, scratch=? WHERE id=?", (wt, str(other), self.seed("qa", tid=2)))
        self.conn.commit()
        other.mkdir()
        (other / "report.md").write_text("another session's notes\n")
        (own / "notes.md").write_text("its own notes\n")
        Path(wt, "x.txt").write_text("outside every scratch folder\n")
        Path(wt, "profile").mkdir()
        Path(wt, "profile", "profile.md").write_text("a profile kept in the checkout\n")
        refusal = self.finish()[2]
        self.assertIn("changed during this plan session", refusal)
        self.assertIn("Uncommitted there now: x.txt.", refusal)  # what the comparison leaves out is not named as the reason
        Path(wt, "x.txt").unlink()
        unowned = Path(wt, "T77-someone")  # named like a scratch folder, but no session is recorded with it
        unowned.mkdir()
        (unowned / "new.py").write_text("x = 1\n")
        self.assertIn("changed during this plan session", self.finish()[2])
        (unowned / "new.py").unlink()
        # `close` removed a session's folder and no longer records it; a new file in a folder of that name is nobody's scratch
        self.conn.execute("UPDATE sessions SET status='closed', scratch=NULL WHERE scratch=?", (str(other),))
        self.conn.commit()
        self.assertIn("changed during this plan session", self.finish()[2])
        shutil.rmtree(other)
        self.assertEqual(self.finish()[0], 0)

    def test_a_scratch_folder_that_close_kept_does_not_hold_a_plan_session_back(self):
        """`close` keeps a scratch folder that holds unique work. The session is closed, the folder is still its
        scratch: a plan session that ran meanwhile changed nothing and finishes."""
        sid, wt, _ = self.planned()
        other = Path(wt, "T2-qa-t2")
        self.conn.execute("UPDATE sessions SET worktree=?, scratch=? WHERE id=?", (wt, str(other), self.seed("qa", tid=2)))
        self.conn.execute("UPDATE sessions SET core_start=? WHERE id=?", (hwlib.worktree_state(wt, [other]), sid))
        other.mkdir()
        (other / "report.md").write_text("notes the QA session left before it was closed\n")
        self.conn.execute("UPDATE sessions SET status='closed' WHERE scratch=?", (str(other),))
        self.conn.commit()
        self.assertEqual(self.finish()[0], 0)

    def test_a_worktree_whose_state_cannot_be_read_is_a_refusal_of_its_own(self):
        _, wt, _ = self.planned()
        with patch.object(hwlib, "worktree_state", return_value=None):
            code, _, err = self.finish()
        self.assertEqual(code, 1)
        self.assertIn(f"could not read the state of {wt}", err)
        self.assertNotIn("changed during this plan session", err)

    def test_a_finished_plan_session_is_found_by_the_wording_finish_wrote(self):
        sid, _, plan = self.planned()
        self.finish()
        self.assertEqual(self.conn.execute("SELECT text FROM events WHERE kind='finish'").fetchone()[0], hwlib.finish_event_text(sid, "plan"))
        self.assertEqual([(s["id"], s["plan"]) for s in hwlib.written_plans(self.conn, 20)], [(sid, str(plan))])

    def test_a_plan_session_without_a_plan_a_build_can_follow_is_refused(self):
        _, _, plan = self.planned(text="- [ ] 1. Greet by name. Done when: it does (~20 min)\n")
        code, _, err = self.finish()
        self.assertEqual(code, 1)
        self.assertIn("is not one a build can follow: no section '## Existing behaviour to protect'", err)
        self.assertIn("step 1: names no tests", err)
        plan.unlink()
        self.assertIn("has not written the plan file", self.finish()[2])
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM events").fetchone()[0], 0)

    def test_a_plan_session_that_changed_the_code_is_refused(self):
        _, wt, _ = self.planned()
        Path(wt, "fix.py").write_text("x = 1\n")
        self.git(wt, "add", ".")
        self.git(wt, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "-m", "do it myself")
        code, _, err = self.finish()
        self.assertEqual(code, 1)
        self.assertIn("changed during this plan session: a plan session writes the plan file only", err)

    def test_a_build_on_a_test_first_plan_finishes_only_with_evidence_on_each_tick(self):
        self.planned("build", self.PLAN.format("x", ""))
        code, _, err = self.finish()
        self.assertEqual(code, 1)
        self.assertIn("step 1: ticked without 'Evidence: <test name or commit>'", err)
        self.planned("build", self.PLAN.format("x", " Evidence: test_greets_by_name, commit abc1234"))
        self.assertEqual(self.finish(session=2)[0], 0)

    def test_the_build_of_a_task_with_a_size_finishes_only_on_a_test_first_plan(self):
        """A small task's build writes the plan itself, to the same rules; a task from before the four steps has no size."""
        bare = "- [x] 1. Greet by name. Done when: it does (~20 min)\n- [ ] 2. Run hw-employee finish and report (HW:DONE)\n"
        for sid, size in enumerate(("small", "normal"), 1):
            self.conn.execute("UPDATE tasks SET size=? WHERE id=20", (size,))
            self.planned("build", bare)
            code, _, err = self.finish(session=sid)
            self.assertEqual(code, 1, size)
            self.assertIn(f"S{sid}'s plan (T20-api-plan.md): no section '## Existing behaviour to protect'", err)
        (self.profile / "briefs" / "T20-api-plan.md").unlink()  # no plan at all is not a plan that holds the rules
        self.assertIn("S2's plan (T20-api-plan.md): no section", self.finish(session=2)[2])
        (self.profile / "briefs" / "T20-api-plan.md").write_text(bare)
        self.conn.execute("UPDATE tasks SET size=NULL WHERE id=20")
        self.conn.commit()
        self.assertEqual(self.finish()[0], 0)

    def test_a_build_plan_with_an_analyst_section_is_still_held_to_test_first(self):
        """Which rules a plan is held to comes from the session's hat, never from the sections the plan carries."""
        self.conn.execute("UPDATE tasks SET size='normal' WHERE id=20")
        self.planned(
            "build",
            "## Questions\n1. Why?\n\n## Sources\n- a.py\n\n## Evidence\nfile:line\n\n## Out of scope\nNone\n\n"
            "## Steps\n- [x] 1. Answer why. Done when: answered (~20 min) Evidence: notes\n"
            "- [ ] 2. Run hw-employee finish and report (HW:DONE)\n",
        )
        code, _, err = self.finish()
        self.assertEqual(code, 1)
        self.assertIn("S1's plan (T20-api-plan.md): no section '## Existing behaviour to protect'", err)

    ANALYSIS = (
        "## Questions\n1. Why does the guard refuse admins?\n\n## Sources\n- guard.py\n\n"
        "## Evidence\nfile:line for each claim\n\n## Out of scope\n- Fixing it\n\n## Steps\n"
        "- [x] 1. Read guard.py. Done when: the line is found. (~20 min) Evidence: guard.py:1\n"
        "- [x] 2. Write the report. Done when: it answers question 1. (~20 min) Evidence: the report\n"
        "- [ ] 3. Run hw-employee finish and report (HW:DONE)\n"
    )
    REPORT = "# Why\n\n## Bottom line\nThe guard refuses admins (guard.py:1).\n\n## Not established\n- Nothing.\n"

    def analysed(self, report=REPORT, plan=ANALYSIS):
        """An analyst session on a real checkout whose brief names its report; `report` None: no report file written."""
        sid = self.seed("analyst", plan="T20-api-plan.md")
        wt = self.checkout(sid)
        briefs = self.profile / "briefs"
        briefs.mkdir(exist_ok=True)
        report_file, brief = briefs / "T20-api-report.md", briefs / "T20-api.md"
        brief.write_text(
            f"# Brief\n\n## Report\n- Report: `{report_file}`\n- Evidence folder: "
            f"`{self.profile / '.cache' / 'evidence' / 'T20'}`\n\n## Plan\n- `{briefs / 'T20-api-plan.md'}`\n"
        )
        self.conn.execute("UPDATE sessions SET core_start=?, brief=? WHERE id=?", (hwlib.worktree_state(wt), str(brief), sid))
        self.conn.commit()
        (briefs / "T20-api-plan.md").write_text(plan)
        if report is not None:
            report_file.write_text(report)
        return sid, wt, report_file

    def test_an_analyst_without_a_report_or_with_an_empty_one_is_refused(self):
        _, _, report = self.analysed(report=None)
        code, _, err = self.finish()
        self.assertEqual(code, 1)
        self.assertIn(f"report {report} does not exist", err)
        report.write_text("  \n")
        self.assertIn(f"report {report} is empty", self.finish()[2])
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM events").fetchone()[0], 0)

    def test_an_analyst_report_without_not_established_is_refused(self):
        _, _, report = self.analysed(report="# Why\n\nThe guard refuses admins (guard.py:1). Not established: nothing.\n")
        code, _, err = self.finish()
        self.assertEqual(code, 1)
        self.assertIn("has no '## Not established' section", err)
        report.write_text("# Why\n\nQuoting the template:\n\n```\n## Not established\n```\n")  # a quoted heading is no section
        self.assertIn("has no '## Not established' section", self.finish()[2])
        report.write_text(self.REPORT.replace("## Not established", "### Not established"))
        self.assertEqual(self.finish()[0], 0)

    def test_an_analyst_that_changed_the_worktree_is_refused(self):
        _, wt, _ = self.analysed()
        Path(wt, "x.txt").write_text("untracked\n")
        self.assertIn("changed during this analyst session: an analyst writes its plan, report and evidence only", self.finish()[2])
        Path(wt, "x.txt").unlink()
        Path(wt, "fix.py").write_text("x = 1\n")
        self.git(wt, "add", ".")
        self.git(wt, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "-m", "do it myself")
        self.assertIn("changed during this analyst session", self.finish()[2])

    def test_an_analyst_removes_what_appeared_untracked_with_remove_untracked(self):
        _, wt, report = self.analysed()
        Path(wt, ".playwright-cli").mkdir()
        Path(wt, ".playwright-cli", "page.yml").write_text("probe\n")
        self.assertIn("--remove-untracked", self.finish()[2])
        code, out, err = self.finish("--remove-untracked")
        self.assertEqual((code, err), (0, ""), out)
        self.assertIn("removed what appeared untracked since the session started: .playwright-cli/", out)
        self.assertIn(f"  report {report}", out)
        self.assertFalse(Path(wt, ".playwright-cli").exists())

    def test_remove_untracked_is_refused_for_a_hat_that_may_change_or_judge_the_code(self):
        for hat, verdict in (("build", ()), ("review", ("--verdict", "clean"))):
            with self.subTest(hat=hat):
                self.conn.execute("DELETE FROM sessions")
                self.conn.commit()
                self.n = 0
                self.seed(hat)
                code, _, err = self.finish("--remove-untracked", *verdict)
                self.assertEqual(code, 1)
                self.assertIn(f"--remove-untracked is for a plan or analyst session; this one wore {hat}", err)

    def test_an_analyst_finishes_on_its_report_and_prints_the_report_line(self):
        _, _, report = self.analysed(plan=self.ANALYSIS.replace(" Evidence: the report", ""))
        self.assertIn("step 2: ticked without 'Evidence:", self.finish()[2])
        (self.profile / "briefs" / "T20-api-plan.md").write_text(self.ANALYSIS.replace("- [x] 2.", "- [ ] 2."))
        self.assertIn("step 2: Write the report", self.finish()[2])
        (self.profile / "briefs" / "T20-api-plan.md").write_text(self.ANALYSIS.replace("## Sources", "## Reading"))
        self.assertIn("no section '## Sources'", self.finish()[2])
        (self.profile / "briefs" / "T20-api-plan.md").write_text(self.ANALYSIS)
        code, out, err = self.finish()
        self.assertEqual((code, err), (0, ""), out)
        self.assertEqual(out.splitlines(), ["finished S1 (analyst, T20)", "  plan 3/3 steps ticked", f"  report {report}"])
        self.assertIn("- [x] 3. Run hw-employee finish", (self.profile / "briefs" / "T20-api-plan.md").read_text())
        self.assertIn(("finish", "S1 analyst"), [tuple(r) for r in self.conn.execute("SELECT kind, text FROM events")])

    def test_an_analyst_takes_no_verdict(self):
        self.analysed()
        self.assertIn("--verdict is for review and qa sessions; this one wore analyst", self.finish("--verdict", "clean")[2])

    def test_the_lessons_and_memory_flags_are_gone(self):
        self.seed("build")
        for argv in (["--lesson", "x"], ["--none", "x"], ["--note", "x"], ["-e", "juno"]):
            with self.assertRaises(SystemExit):
                run("finish", "--session", "S1", *argv)

    def test_a_build_with_an_unticked_plan_step_is_refused_until_it_is_ticked(self):
        self.seed("build", plan="T20-api-plan.md")
        plan = self.profile / "briefs" / "T20-api-plan.md"
        plan.parent.mkdir(exist_ok=True)
        plan.write_text("- [x] 1. a\n- [ ] 2. Fix the parser. Done when: tests\n- [ ] 3. Push and raise PR\n")
        code, out, err = self.finish()
        self.assertEqual(code, 1)
        self.assertIn("step 2: Fix the parser", err)
        self.assertNotIn("step 3", err)
        plan.write_text("- [x] 1-2 done\n- [ ] 3. Push and raise PR\n")
        self.assertIn("catch-all tick", self.finish()[2])
        plan.write_text("- [x] 1. a\n- [x] 2. Fix the parser. Done when: tests\n- [ ] 3. Push and raise PR\n")
        self.assertEqual(self.finish()[0], 0)

    def test_review_and_qa_finish_only_with_their_own_plan_ticked(self):
        self.seed("review", plan="T20-api-review-plan.md")
        plan = self.profile / "briefs" / "T20-api-review-plan.md"
        plan.parent.mkdir(exist_ok=True)
        plan.write_text("- [ ] 1. Read the diff\n- [x] 2. Run the suite\n- [ ] 3. Run hw-employee finish and report (HW:DONE)\n")
        self.checkout(1)
        code, _, err = self.finish("--verdict", "clean")
        self.assertEqual(code, 1)
        self.assertIn("step 1: Read the diff", err)
        self.assertNotIn("step 3", err)  # finish ticks that one itself
        self.assertIn("- [ ] 3.", plan.read_text())  # and a refusal changed nothing
        plan.write_text("- [x] 1. Read the diff\n- [x] 2. Run the suite\n- [ ] 3. Run hw-employee finish and report (HW:DONE)\n")
        code, out, _ = self.finish("--verdict", "clean")
        self.assertEqual(code, 0)
        self.assertEqual(plan.read_text().count("- [x]"), 3)
        self.assertIn("plan 3/3 steps ticked", out)

    def test_each_hats_finish_line_is_one_finish_accepts(self):
        """The lines a worker's first prompt shows (emp.finish_lines) finish a ready session of that hat as they stand."""
        draft = self.profile / "findings.md"
        draft.write_text("finding\n")
        ticked = "- [x] 1. Do it\n- [ ] 2. Run hw-employee finish and report (HW:DONE)\n"
        for hat in emp.hat_names():
            for line in emp.finish_lines(hat):
                argv = shlex.split(line.replace("<findings file>", str(draft)))
                self.assertEqual(argv[:2], ["hw-employee", "finish"], line)
                if hat == "plan":
                    sid, _, _ = self.planned()
                elif hat == "analyst":
                    sid, _, _ = self.analysed()
                else:
                    sid = self.seed(hat, plan=f"T20-{hat}-{self.n + 1}-plan.md")
                    (self.profile / "briefs").mkdir(exist_ok=True)
                    (self.profile / "briefs" / f"T20-{hat}-{sid}-plan.md").write_text(ticked)
                    self.checkout(sid)
                code, out, err = self.finish(*argv[2:], session=sid)
                self.assertEqual((code, err), (0, ""), f"{hat}: {line}: {out}")

    def test_a_review_or_qa_that_never_wrote_its_own_plan_is_refused(self):
        """A missing own plan read as no open steps, so finish passed without any plan."""
        for sid, hat in ((self.seed("review", plan="T20-review-S1-plan.md"), "review"), (self.seed("qa", plan="T20-qa-S2-plan.md"), "qa")):
            self.checkout(sid)
            plan = self.profile / "briefs" / f"T20-{hat}-S{sid}-plan.md"
            code, _, err = self.finish("--verdict", "clean", session=sid)
            self.assertEqual(code, 1, hat)
            self.assertIn(f"S{sid}'s own plan {plan} does not exist", err)
            self.assertFalse(self.conn.execute("SELECT 1 FROM events WHERE kind='finish' AND text LIKE ?", (f"S{sid} %",)).fetchone())
            plan.parent.mkdir(exist_ok=True)
            plan.write_text("- [x] 1. Read the diff\n- [ ] 2. Run hw-employee finish and report (HW:DONE)\n")
            self.assertEqual(self.finish("--verdict", "clean", session=sid)[0], 0, hat)

    def test_another_sessions_plan_never_blocks_a_finish(self):
        self.seed("build", plan="T20-api-plan.md")
        self.seed("review", plan="T20-api-review-plan.md")
        (self.profile / "briefs").mkdir()
        (self.profile / "briefs" / "T20-api-plan.md").write_text("- [x] 1. a\n")
        (self.profile / "briefs" / "T20-api-review-plan.md").write_text("- [ ] 1. Still reading\n")
        self.assertEqual(self.finish()[0], 0)

    def test_a_second_finish_is_refused(self):
        self.seed("build")
        self.assertEqual(self.finish()[0], 0)
        code, _, err = self.finish()
        self.assertEqual(code, 1)
        self.assertIn("S1 is already finished", err)

    def test_which_session_the_flag_and_the_environment_pick(self):
        self.seed("build")
        with self.hw_shell():
            self.assertIn("not a hat session", run("finish")[2])  # Herdwright's shell without --as-hw
        self.assertIn("S9 is not a hat session", self.finish(session=9)[2])
        self.assertIn("needs --session", self.as_hw()[2])
        with self.hw_shell():
            self.assertIn("is not this session", run("finish", "--session", "S1")[2])  # naming one is not enough in Herdwright's shell either
        with self.in_pane(1, "p1"):
            self.assertEqual(run("finish")[0], 0)

    def reviewed_by_author_setup(self):
        author, review, qa = self.seed("build"), self.seed("review"), self.seed("qa")
        self.checkout(review)
        return author, review, qa

    def assertNothingRecorded(self):
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM sessions WHERE verdict IS NOT NULL").fetchone()[0], 0)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM events WHERE kind='finish'").fetchone()[0], 0)

    def test_a_session_finishes_only_itself(self):
        author, review, qa = self.reviewed_by_author_setup()
        with self.in_pane(author, "p1"):
            for sid in (review, qa):
                for argv in (["--session", f"S{sid}"], ["--as-hw", "--session", f"S{sid}"]):
                    code, _, err = run("finish", "--verdict", "clean", *argv)
                    self.assertEqual(code, 1, argv)
                    self.assertTrue("finishes only itself" in err or "--as-hw is for Herdwright" in err, err)
        self.assertNothingRecorded()
        with self.in_pane(review, "p2", "review"):  # its own pane: its id, named or not
            self.assertEqual(run("finish", "--verdict", "clean", "--session", f"S{review}")[0], 0)

    def test_the_author_cannot_spoof_the_environment_to_finish_another_session(self):
        author, review, qa = self.reviewed_by_author_setup()
        for spoof in ({"HW_SESSION": f"S{review}"}, {"HW_SESSION": f"S{qa}"}, {"HW_SESSION": ""}, {"HW_SESSION": None}):
            with self.in_pane(author, "p1", HW_SESSION=f"S{author}"):
                for key, value in spoof.items():  # the author's shell after `HW_SESSION=... cmd`, `export` or `env -u`
                    os.environ.pop(key) if value is None else os.environ.__setitem__(key, value)
                for argv in (["--session", f"S{review}"], ["--as-hw", "--session", f"S{review}"], ["--as-hw", "--session", f"S{qa}"]):
                    code, _, err = run("finish", "--verdict", "clean", *argv)
                    self.assertEqual(code, 1, (spoof, argv))
        self.assertNothingRecorded()

    def test_a_pane_and_a_hw_session_that_disagree_are_refused(self):
        author, review, _ = self.reviewed_by_author_setup()
        with self.in_pane(author, "p1", HW_SESSION=f"S{review}"):
            self.assertIn("runs in the pane of S1 but HW_SESSION says S2", run("finish", "--verdict", "clean")[2])
        self.assertNothingRecorded()

    def test_a_hat_claim_that_disagrees_with_the_panes_session_is_refused(self):
        sid = self.seed("build")
        with self.in_pane(sid, "p1", HW_HAT="review", HW_SESSION=f"S{sid}"):
            code, _, err = run("finish")
        self.assertEqual(code, 1)
        self.assertIn(f"runs in the pane of S{sid} (build) but HW_HAT says review", err)
        self.assertNothingRecorded()

    def test_a_hat_shell_that_lost_its_identity_or_claims_to_be_hw_is_refused(self):
        self.reviewed_by_author_setup()
        with patch.dict(os.environ, {"HW_HAT": "build"}):  # no pane, no HW_SESSION: cannot be told from Herdwright's shell by the id alone
            for argv in (["--as-hw", "--session", "S2"], ["--session", "S2"], []):
                code, _, err = run("finish", "--verdict", "clean", *argv)
                self.assertEqual(code, 1, argv)
            self.assertIn("cannot be read", err)
        self.assertNothingRecorded()

    def test_a_hat_shell_in_no_herdr_pane_has_no_identity_and_hw_still_finishes_a_stuck_worker(self):
        author, review, _ = self.reviewed_by_author_setup()
        for env in ({"HW_HAT": "build", "HW_SESSION": f"S{author}"}, {"HW_SESSION": f"S{author}"}):  # claims, but no pane hosts this process
            with patch.dict(os.environ, env):
                self.assertIn("cannot be read", run("finish", "--verdict", "clean", "--session", f"S{review}")[2])
                self.assertIn("cannot be read", run("finish", "--verdict", "clean")[2])
        self.assertNothingRecorded()
        self.assertEqual(self.finish("--verdict", "clean", session=review)[0], 0)  # Herdwright's shell: --as-hw names the session

    def test_the_identity_comes_from_the_process_not_from_the_variables(self):
        """Forged HERDR_PANE_ID / HW_SESSION / HW_HAT (`V=HERDR_PANE_ID; export $V=...`) from a process that is not in that pane."""
        author, review, qa = self.reviewed_by_author_setup()
        self.conn.execute("UPDATE sessions SET pane_id='p2' WHERE id=?", (review,))
        self.conn.execute("UPDATE sessions SET pane_id='p3' WHERE id=?", (qa,))
        self.conn.commit()
        forged = {"HERDR_PANE_ID": "p3", "HW_SESSION": f"S{qa}", "HW_HAT": "qa"}  # all three: the QA session's
        for label, pane in (("a process in the author's pane", "p1"), ("a process in no pane", None), ("a process in Herdwright's pane", "hwpane")):
            self.conn.execute("UPDATE sessions SET pane_id='p1' WHERE id=?", (author,))
            self.conn.commit()
            self.proc_pane = pane
            with patch.dict(os.environ, forged):
                for argv in ([], ["--session", f"S{qa}"], ["--as-hw", "--session", f"S{qa}"]):
                    code, _, err = run("finish", "--verdict", "clean", *argv)
                    self.assertEqual(code, 1, (label, argv))
                    self.assertIn("HERDR_PANE_ID says p3 but this process runs in", err, label)
        self.assertNothingRecorded()
        with self.in_pane(review, "p2", "review"):  # the real thing, from inside its own pane, still works
            self.assertEqual(run("finish", "--verdict", "clean")[0], 0)

    def test_a_forged_hw_pane_without_the_locks_process_among_the_ancestors_is_refused(self):
        _, review, _ = self.reviewed_by_author_setup()
        for env in ({"HERDR_PANE_ID": "hwpane"}, {}):  # the pane named in the lock (readable by anyone), claimed or not
            for label, ancestry in (("pid not an ancestor", [999, 1234]), ("no ancestry", [])):
                self.ancestry = ancestry
                self.proc_pane = "hwpane"  # even a process that really is in Herdwright's pane (the lock's pid is not above it)
                with patch.dict(os.environ, env):
                    code, _, err = run("finish", "--as-hw", "--verdict", "clean", "--session", f"S{review}")
                self.assertEqual((code, "--as-hw is for Herdwright" in err), (1, True), (env, label))
        self.assertNothingRecorded()
        self.ancestry = [999, 4242]
        self.assertEqual(self.finish("--verdict", "clean", session=review)[0], 0)  # the real lock holder: its pid is an ancestor

    def test_as_hw_needs_a_positive_identity_not_just_the_absence_of_one(self):
        """The author strips every identity variable (`env -uHW_SESSION -uHW_HAT -uHERDR_PANE_ID ...`): that must not read as Herdwright."""
        author, review, qa = self.reviewed_by_author_setup()
        shells = {
            "every variable stripped": ({}, None),
            "only HW_HAT left": ({"HW_HAT": "build"}, None),
            "only HW_SESSION left": ({"HW_SESSION": f"S{author}"}, None),
            "an unknown pane": ({"HERDR_PANE_ID": "elsewhere"}, None),
            "the pane of a hat session": ({"HERDR_PANE_ID": "p1"}, "p1"),
            "stripped, in the hat's own pane": ({}, "p1"),
        }
        self.conn.execute("UPDATE sessions SET pane_id='p1' WHERE id=?", (author,))
        self.conn.commit()
        for label, (env, pane) in shells.items():
            self.proc_pane = pane
            with patch.dict(os.environ, env):
                for sid in (review, qa):
                    code, _, err = run("finish", "--as-hw", "--verdict", "clean", "--session", f"S{sid}")
                    self.assertEqual(code, 1, label)
                    self.assertTrue(any(m in err for m in ("--as-hw is for Herdwright", "cannot be read", "HERDR_PANE_ID says")), (label, err))
        self.assertNothingRecorded()

    def test_as_hw_is_refused_when_the_lock_or_herdr_cannot_confirm_the_pane(self):
        _, review, _ = self.reviewed_by_author_setup()
        lock = self.profile / ".cache" / "hw.lock"
        for label, content, herdr in (
            ("no lock file", None, "hw-agent"),
            ("a lock without a session", {"pane": "hwpane"}, "hw-agent"),
            ("another pane holds it", {"pane": "other", "agent_session": "hw-agent"}, "hw-agent"),
            ("herdr says another session", {"pane": "hwpane", "agent_session": "hw-agent"}, "someone-else"),
            ("herdr cannot say", {"pane": "hwpane", "agent_session": "hw-agent"}, None),
            ("a lock without a pid", {"pane": "hwpane", "agent_session": "hw-agent"}, "hw-agent"),
            ("another pid holds it", {"pane": "hwpane", "agent_session": "hw-agent", "pid": 1234}, "hw-agent"),
        ):
            lock.unlink(missing_ok=True) if content is None else lock.write_text(json.dumps(content))
            with patch.object(emp, "herdr_session", lambda pane, herdr=herdr: herdr):
                code, _, err = self.as_hw("--verdict", "clean", "--session", f"S{review}")
            self.assertEqual(code, 1, label)
            self.assertIn("--as-hw is for Herdwright", err, label)
        self.assertNothingRecorded()

    def test_malformed_session_ids_are_refused_with_a_message_not_a_traceback(self):
        self.seed("build")
        for env, argv in (
            ({"HW_SESSION": "abc"}, []),
            ({"HW_SESSION": "s2"}, []),
            ({"HW_SESSION": "2x"}, []),
            ({"HERDR_PANE_ID": "hwpane"}, ["--as-hw", "--session", "s2"]),
            ({"HERDR_PANE_ID": "hwpane"}, ["--as-hw", "--session", "S"]),
            ({"HW_SESSION": "S1 "}, []),
        ):
            pane = "hwpane" if "--as-hw" in argv else "p1"
            self.conn.execute("UPDATE sessions SET pane_id='p1' WHERE id=1")
            self.conn.commit()
            self.proc_pane = pane  # in the pane that fits the call: only the id is malformed
            with patch.dict(os.environ, {"HERDR_PANE_ID": pane, **env}):
                code, _, err = run("finish", *argv)
            self.assertEqual(code, 1, (env, argv))
            self.assertNotIn("Traceback", err)
            self.assertIn("not a session id", err)

    def test_review_and_qa_need_a_verdict_and_blockers_need_a_draft(self):
        self.seed("review")
        wt = self.checkout(1)
        code, _, err = self.finish()
        self.assertEqual((code, "needs --verdict clean|blockers" in err), (1, True))
        code, _, err = self.finish("--verdict", "blockers")
        self.assertIn("needs --draft", err)
        code, _, err = self.finish("--verdict", "blockers", "--draft", str(self.root / "missing.md"))
        self.assertIn("does not exist", err)
        draft = self.root / "findings.md"
        draft.write_text("- src/a.py:3 high: fix\nverdict: blockers\n")
        code, out, err = self.finish("--verdict", "blockers", "--draft", str(draft))
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(
            tuple(self.conn.execute("SELECT verdict, verdict_tree FROM sessions WHERE id=1").fetchone()), ("blockers", self.git(wt, "rev-parse", "HEAD^{tree}"))
        )  # a repo that is not Herdwright: its tree id
        placed = self.profile / "briefs" / "T20-review-S1-findings.md"  # copied to where the hat may write and fixers look
        self.assertEqual(placed.read_text(), draft.read_text())
        self.assertEqual(self.conn.execute("SELECT text FROM events WHERE kind='findings'").fetchone()[0], f"S1 review blockers: {placed}")
        self.assertIn("verdict blockers, findings", out)

    def test_a_plan_file_commit_does_not_refuse_a_verdict(self):
        self.seed("review")
        wt = self.checkout(1)
        started = hwlib.core_tree(wt)
        self.conn.execute("UPDATE sessions SET core_start=? WHERE id=1", (started,))
        self.conn.commit()
        plan = Path(wt) / "ai-workspace" / "changes" / "t20" / "plan.md"
        plan.parent.mkdir(parents=True)
        plan.write_text("- [x] 1. done\n")
        self.git(wt, "add", ".")
        self.git(wt, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "tick")
        code, out, err = self.finish("--verdict", "clean")
        self.assertEqual((code, err), (0, ""), out)
        self.assertEqual(self.conn.execute("SELECT verdict_tree FROM sessions WHERE id=1").fetchone()[0], started)

    def test_a_draft_already_in_place_is_left_alone(self):
        self.seed("review")
        self.checkout(1)
        placed = self.profile / "briefs" / "T20-review-S1-findings.md"
        placed.parent.mkdir()
        placed.write_text("- a.py:1 high: x\n")
        self.assertEqual(self.finish("--verdict", "blockers", "--draft", str(placed))[0], 0)
        self.assertEqual(placed.read_text(), "- a.py:1 high: x\n")

    def test_a_clean_review_needs_no_draft_and_a_build_takes_no_verdict(self):
        self.seed("qa")
        self.checkout(1)
        self.assertEqual(self.finish("--verdict", "clean")[0], 0)
        self.seed("build")
        code, _, err = self.finish("--verdict", "clean", session=2)
        self.assertEqual(code, 1)
        self.assertIn("--verdict is for review and qa sessions; this one wore build", err)

    def test_a_review_that_left_the_code_as_it_found_it_gives_its_verdict(self):
        self.seed("review")
        wt = self.checkout(1)
        self.conn.execute("UPDATE sessions SET core_start=? WHERE id=1", (hwlib.core_tree(wt),))
        self.conn.commit()
        Path(wt, "notes.txt").write_text("untracked scratch\n")  # a file that is not committed does not change the code
        self.assertEqual(self.finish("--verdict", "clean")[0], 0)

    def test_a_review_that_changed_the_code_is_its_author_and_gives_no_verdict(self):
        self.seed("review")
        wt = self.checkout(1)
        self.conn.execute("UPDATE sessions SET core_start=? WHERE id=1", (hwlib.core_tree(wt),))
        self.conn.commit()
        Path(wt, "fix.py").write_text("x = 1\n")
        self.git(wt, "add", ".")
        self.git(wt, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "-m", "fix it myself")
        code, _, err = self.finish("--verdict", "clean")
        self.assertEqual(code, 1)
        self.assertIn("changed during this review session: whoever changes it is its author", err)
        self.assertEqual(self.conn.execute("SELECT verdict, verdict_tree FROM sessions").fetchone()[:], (None, None))
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM events").fetchone()[0], 0)

    def test_a_verdict_is_refused_when_the_commit_cannot_be_read(self):
        self.seed("qa")  # its worktree /wt is not a checkout
        code, _, err = self.finish("--verdict", "clean")
        self.assertEqual(code, 1)
        self.assertIn("cannot read the commit", err)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM events").fetchone()[0], 0)

    def set_in_place(self):
        path = self.profile / "config" / "projects.json"
        path.write_text(json.dumps({"repos": {"api": {"path": "/wt", "worktrees": False}}}))

    def test_a_verdict_in_a_non_git_in_place_project_records_a_nogit_stand_in(self):
        self.set_in_place()
        self.seed("qa")
        self.assertEqual(self.finish("--verdict", "clean")[0], 0)
        row = self.conn.execute("SELECT verdict, verdict_tree FROM sessions WHERE id=1").fetchone()
        self.assertEqual(row[0], "clean")
        self.assertRegex(row[1], r"^nogit:[0-9a-f]{64}$")

    def test_the_nogit_stand_in_hashes_the_findings_draft(self):
        self.set_in_place()
        self.seed("review")
        draft = self.profile / "d.md"
        draft.write_text("- a.py:1 high: x\n")
        self.assertEqual(self.finish("--verdict", "blockers", "--draft", str(draft))[0], 0)
        self.assertEqual(self.conn.execute("SELECT verdict_tree FROM sessions WHERE id=1").fetchone()[0], emp.nogit_stand_in(1, draft))
        self.assertNotEqual(emp.nogit_stand_in(1, draft), emp.nogit_stand_in(1, None))

    def blocked(self, draft, hat="review", verdict="blockers", tid=20):
        """A `hat` session of task `tid` that finished with `verdict` on a findings draft holding `draft`; returns its id."""
        sid = self.seed(hat, tid=tid)
        self.checkout(sid)
        path = self.root / f"draft-{sid}.md"
        path.write_text(draft)
        code, out, err = self.finish("--verdict", verdict, "--draft", str(path), session=sid)
        self.assertEqual((code, err), (0, ""), out)
        return sid

    def fix_build(self, *ticked, tid=20):
        """A build of task `tid` whose plan holds the steps `ticked`, each ticked, and the finish line; returns (id, plan)."""
        sid = self.seed("build", tid=tid, plan=f"T{tid}-fix-{self.n + 1}-plan.md")
        plan = self.profile / "briefs" / f"T{tid}-fix-{sid}-plan.md"
        plan.write_text(
            "".join(f"- [x] {n}. {step}\n" for n, step in enumerate(ticked, 1)) + f"- [ ] {len(ticked) + 1}. Run hw-employee finish and report (HW:DONE)\n"
        )
        return sid, plan

    TWO_BLOCKERS = (
        "# Review\n\n- [blocker] src/a.py:3 ground: bug. The guard lets an admin without a role through\n"
        "- [nit] src/a.py:9 a name\n- [blocker] src/b.py:7 ground: requirement. The export drops the last row\n"
        "Verdict: blockers\n"
    )

    def test_a_clean_verdicts_notes_draft_asks_a_build_nothing(self):
        self.blocked(self.TWO_BLOCKERS, verdict="clean")  # recorded as `S1 review clean: <file>`: notes, whatever they hold
        sid, _ = self.fix_build("Fix the parser. Evidence: test_parser")
        code, out, err = self.finish(session=sid)
        self.assertEqual((code, err), (0, ""), out)
        self.assertEqual(out.splitlines(), [f"finished S{sid} (build, T20)", "  plan 2/2 steps ticked"])

    def test_only_a_build_is_held_to_the_tasks_blockers(self):
        self.blocked(self.TWO_BLOCKERS)  # S1: two blockers nobody answered
        self.blocked(self.TWO_BLOCKERS)  # S2: a review finishes on the same task
        self.blocked("### 1. Login\nResult: fail\n", hat="qa")  # S3: so does a QA
        sid = self.seed("review")
        self.checkout(sid)
        self.assertEqual(self.finish("--verdict", "clean", session=sid)[0], 0)
        (self.profile / "briefs" / "T20-api-plan.md").unlink(missing_ok=True)
        sid, _, _ = self.planned()
        self.assertEqual(self.finish(session=sid)[0], 0)
        sid, _, _ = self.analysed()
        code, out, err = self.finish(session=sid)
        self.assertEqual((code, err), (0, ""), out)

    def state(self):
        """Everything a finish may change: the events, the sessions' rows and the plan files."""
        return (
            [tuple(r) for r in self.conn.execute("SELECT * FROM events")],
            [tuple(r) for r in self.conn.execute("SELECT * FROM sessions")],
            {f.name: f.read_text() for f in (self.profile / "briefs").glob("*-plan.md")},
        )

    def test_a_fix_build_with_an_unanswered_blocker_is_refused_and_names_it(self):
        self.blocked(self.TWO_BLOCKERS)
        sid, _ = self.fix_build("Close S1#1: the guard asks for a role. Evidence: test_an_admin_without_a_role_is_refused")
        before = self.state()
        code, out, err = self.finish(session=sid)
        self.assertEqual((code, out), (1, ""), err)
        self.assertIn("S1#2 (src/b.py:7 ground: requirement. The export drops the last row)", err)
        self.assertNotIn("S1#1", err)
        self.assertIn("tick a step of your plan that names it", err)
        self.assertIn("--evidence", err)
        self.assertEqual(self.state(), before)

    def test_a_fix_build_finishes_when_each_blocker_has_a_ticked_step_with_evidence(self):
        self.blocked(self.TWO_BLOCKERS)
        sid, _ = self.fix_build(
            "Close S1#1: the guard asks for a role. Evidence: test_an_admin_without_a_role_is_refused", "S1#2 stays as it is. Evidence: not fixed: Q12"
        )
        code, out, err = self.finish(session=sid)
        self.assertEqual((code, err), (0, ""), out)
        self.assertIn("  blockers answered: 2", out.splitlines())

    def test_a_blocker_named_in_an_unticked_step_or_one_without_evidence_is_unanswered(self):
        self.blocked(self.TWO_BLOCKERS)
        sid, plan = self.fix_build("Close S1#1. Evidence: test_a", "Close S1#2")
        self.assertIn("S1#2", self.finish(session=sid)[2])
        plan.write_text("- [x] 1. Close S1#1. Evidence: test_a\n- [ ] 2. Push `S1#2`. Evidence: test_b\n")  # open: a push step may be
        self.assertIn("S1#2", self.finish(session=sid)[2])

    def test_a_qa_reports_failed_and_blocked_cases_are_blockers_to_answer(self):
        self.blocked(
            "# QA\n\n### 1. Login\nResult: pass\nEvidence: a.png\n\n### 2. Export a report\nResult: fail\n\n"
            "### 3. Reset the password\n- **Result**: `blocked`\n\n## Verdict\nblockers\n",
            hat="qa",
        )
        sid, _ = self.fix_build("Fix it. Evidence: test_export")
        code, _, err = self.finish(session=sid)
        self.assertEqual(code, 1)
        self.assertIn("S1#1 (Export a report)", err)
        self.assertIn("S1#2 (Reset the password)", err)
        self.assertNotIn("Login", err)
        self.assertNotIn("S1#3", err)

    def test_a_numbered_or_capitalised_blocker_tag_is_read(self):
        self.blocked(
            "## Findings\n1. [Blocker] ground: requirement (Q1201). A script opens the browser\n   with no click\n"
            "2. [Blocker] ground: requirement. The button is hidden\n3. [Should-fix] a name\n* [ blocker ] c.py:1 a third\n",
            hat="qa",
        )
        sid, _ = self.fix_build("Fix it. Evidence: test_frames")
        code, _, err = self.finish(session=sid)
        self.assertEqual(code, 1)
        for named in (
            "S1#1 (ground: requirement (Q1201). A script opens the browser)",
            "S1#2 (ground: requirement. The button is hidden)",
            "S1#3 (c.py:1 a third)",
        ):
            self.assertIn(named, err)
        self.assertNotIn("S1#4", err)

    def test_a_blockers_file_with_no_readable_blocker_needs_one_proof_for_the_file(self):
        self.blocked("- src/a.py:3 high: fix\nverdict: blockers\n")
        sid, plan = self.fix_build("Fix it. Evidence: test_a")
        code, _, err = self.finish(session=sid)
        self.assertEqual(code, 1)
        self.assertIn(f"S1 (no blocker could be read in {self.profile / 'briefs' / 'T20-review-S1-findings.md'})", err)
        self.assertNotIn("S1#", err)
        plan.write_text("- [x] 1. Fix what S1#1 would be. Evidence: test_a\n")  # the name of a blocker is not the file's
        self.assertEqual(self.finish(session=sid)[0], 1)
        plan.write_text("- [x] 1. Fix what S1 found. Evidence: test_a\n")
        code, out, err = self.finish(session=sid)
        self.assertEqual((code, err), (0, ""), out)
        self.assertIn("  blockers answered: 1", out.splitlines())

    def test_a_findings_file_that_is_gone_needs_one_proof_for_the_file(self):
        self.blocked(self.TWO_BLOCKERS)
        (self.profile / "briefs" / "T20-review-S1-findings.md").unlink()
        sid, plan = self.fix_build("Close S1#1 and S1#2. Evidence: test_a")
        self.assertIn("S1 (no blocker could be read in ", self.finish(session=sid)[2])
        plan.write_text("- [x] 1. Answer S1. Evidence: Q12\n")
        self.assertEqual(self.finish(session=sid)[0], 0)

    def test_a_step_naming_one_blocker_does_not_answer_another_whose_name_it_contains(self):
        self.blocked("".join(f"- [blocker] a.py:{n} finding {n}\n" for n in range(1, 13)))
        sid, _ = self.fix_build("Close S1#12 and TS1#2, S1#3x. Evidence: test_twelve")
        code, _, err = self.finish(session=sid)
        self.assertEqual(code, 1)
        self.assertIn("S1#1 (a.py:1 finding 1)", err)
        self.assertIn("S1#2 (", err)
        self.assertIn("S1#3 (", err)
        self.assertNotIn("S1#12", err)

    def test_only_the_blockers_since_the_last_finished_build_are_asked(self):
        one = "- [blocker] a.py:1 the first\n"
        self.blocked(one)  # S1
        sid, _ = self.fix_build("Close S1#1. Evidence: test_a")  # S2 answers it and finishes
        self.assertEqual(self.finish(session=sid)[0], 0)
        self.blocked(one)  # S3
        sid, _ = self.fix_build("Close S3#1. Evidence: test_b")  # S4
        code, out, err = self.finish(session=sid)
        self.assertEqual((code, err), (0, ""), out)
        self.assertIn("  blockers answered: 1", out.splitlines())
        # a build that never finished wrote no `finish` event: the round is not over, its successor answers both
        self.blocked(one, tid=21)  # S5
        self.fix_build("Close S5#1. Evidence: test_a", tid=21)  # S6 never finished
        self.blocked(one, tid=21)  # S7
        sid, plan = self.fix_build("Close S7#1. Evidence: test_b", tid=21)  # S8
        code, _, err = self.finish(session=sid)
        self.assertEqual(code, 1)
        self.assertIn("S5#1 (a.py:1 the first)", err)
        self.assertNotIn("S7#1", err)
        self.assertNotIn("S1#1", err)  # another task's blockers are never asked
        plan.write_text("- [x] 1. Close S7#1. Evidence: test_b\n- [x] 2. Close S5#1. Evidence: test_a\n")
        self.assertIn("  blockers answered: 2", self.finish(session=sid)[1].splitlines())

    def test_refusals_change_nothing(self):
        self.seed("review")
        self.checkout(1)
        self.finish("--verdict", "blockers")
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM events").fetchone()[0], 0)
        self.assertEqual(self.conn.execute("SELECT verdict FROM sessions").fetchone()[0], None)


if __name__ == "__main__":
    unittest.main()
