import contextlib
import json
import os
import re
import sqlite3
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

import _load
import hwlib

crew = _load.load("hw-crew")
SCHEMA = re.search(r'SCHEMA = """(.*?)"""', (_load.HOME / "bin" / "lib" / "hw" / "store.py").read_text(), re.S).group(1)


def sh(*cmd, cwd=None):
    subprocess.run(
        cmd,
        cwd=cwd,
        check=True,
        capture_output=True,
        env={**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"},
    )


class CrewTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        sh("git", "init", "-q", "--bare", "-b", "main", str(root / "origin.git"))
        sh("git", "clone", "-q", str(root / "origin.git"), str(root / "clone"))
        sh("git", "commit", "-q", "--allow-empty", "-m", "init", cwd=root / "clone")
        sh("git", "push", "-q", "origin", "main", cwd=root / "clone")
        self.wt = root / "wt"
        sh("git", "worktree", "add", "-q", "-b", "feat/x", str(self.wt), "origin/main", cwd=root / "clone")
        (self.wt / "a.txt").write_text("a\n")
        sh("git", "add", "a.txt", cwd=self.wt)
        sh("git", "commit", "-q", "-m", "ABC-1 | Add a", cwd=self.wt)
        self.briefs = root / "briefs"
        self.briefs.mkdir()
        old = (hwlib.BRIEFS_DIR, hwlib.PROJECTS_PATH)
        hwlib.BRIEFS_DIR, hwlib.PROJECTS_PATH = self.briefs, root / "none.json"
        self.addCleanup(lambda: setattr(hwlib, "BRIEFS_DIR", old[0]) or setattr(hwlib, "PROJECTS_PATH", old[1]))
        self.root = root

    def session(self, **kw):
        s = {
            "id": 1,
            "task_id": 9,
            "agent": "t9-x",
            "repo": "r",
            "base": "main",
            "branch": "feat/x",
            "worktree": str(self.wt),
            "pane_id": "p1",
            "pr_url": None,
            "hat": None,
            "plan": None,
            "status": "running",
            "external": 0,
            "runtime": "claude",
            "created_at": time.strftime("%Y-%m-%d %H:%M", time.localtime(time.time() - 3600)),
        }
        s.update(kw)
        return s

    LIVE = {"p1": {"agent_status": "working"}}

    def flags(self, **kw):
        return crew.facts(self.session(**kw), kw.pop("live", self.LIVE))["flags"]

    def test_healthy_with_plan(self):
        (self.briefs / "T9-r-plan.md").write_text("- [x] 1. a\n- [ ] 2. b\n")
        (self.briefs / "T9-review-plan.md").write_text("- [ ] 1. other session's plan\n")
        f = crew.facts(self.session(plan=str(self.briefs / "T9-r-plan.md")), self.LIVE)
        self.assertEqual(f["flags"], [])
        self.assertEqual((f["plan"]["done"], f["plan"]["total"]), (1, 2))  # its own plan, not every plan of the task
        self.assertEqual((f["git"]["branch"], f["git"]["dirty"], f["git"]["ahead_of_base"]), ("feat/x", 0, 1))
        self.assertEqual(f["git"]["unpushed"], 1)  # the worktree tracks origin/main, yet the commit is on no remote branch
        sh("git", "push", "-q", "origin", "feat/x", cwd=self.wt)
        self.assertEqual(crew.facts(self.session(plan=str(self.briefs / "T9-r-plan.md")), self.LIVE)["git"]["unpushed"], 0)
        self.assertIn("1 file changed", f["git"]["diffstat"])
        self.assertTrue(any("build plan 1/2" in ln for ln in crew.render_session(f)))

    def test_no_plan_and_pane_gone(self):
        self.assertTrue(any(x.startswith("no-plan") for x in self.flags()))
        self.assertIn("pane-gone", crew.facts(self.session(), {})["flags"])

    def test_wrong_and_protected_branch(self):
        sh("git", "checkout", "-q", "-b", "other", cwd=self.wt)
        self.assertTrue(any(x.startswith("wrong-branch") for x in self.flags()))
        sh("git", "checkout", "-q", "-b", "deploy", cwd=self.wt)
        flags = crew.facts(self.session(branch="deploy"), self.LIVE)["flags"]
        self.assertTrue(any(x.startswith("on-protected-branch") for x in flags))

    def test_finished_with_work_at_risk(self):
        (self.wt / "dirty.txt").write_text("x")
        flags = crew.facts(self.session(status="finished", pane_id=None), {})["flags"]
        self.assertTrue(any(x.startswith("finished-unpushed (1 uncommitted, 1 unpushed)") for x in flags), flags)

    def test_closed_session_is_reported_only_while_its_worktree_holds_unlanded_work(self):
        closed = lambda: crew.facts(self.session(status="closed", pane_id=None), {})["flags"]  # noqa: E731
        self.assertEqual(closed(), ["closed-with-unlanded-work (0 uncommitted, 1 unpushed, on no other branch)"])
        (self.wt / "dirty.txt").write_text("x")
        self.assertEqual(closed(), ["closed-with-unlanded-work (1 uncommitted, 1 unpushed, on no other branch)"])
        (self.wt / "dirty.txt").unlink()
        sh("git", "branch", "landed-here", cwd=self.wt)  # merged into another local branch: landed, though on no remote
        self.assertEqual(closed(), [])
        sh("git", "branch", "-D", "landed-here", cwd=self.wt)
        sh("git", "push", "-q", "origin", "feat/x", cwd=self.wt)
        self.assertEqual(closed(), [])  # pushed: landed

    def test_a_branch_cut_from_an_unpushed_base_counts_only_its_own_commits(self):
        commit = lambda name: (  # noqa: E731
            (self.wt / name).write_text("x"),
            sh("git", "add", ".", cwd=self.wt),
            sh("git", "commit", "-q", "-m", name, cwd=self.wt),
        )
        sh("git", "checkout", "-q", "-b", "base-local", cwd=self.wt)  # a local base holding history that is on no remote
        commit("b1.txt"), commit("b2.txt")
        sh("git", "checkout", "-q", "-b", "feat/y", cwd=self.wt)
        commit("own.txt")
        self.assertEqual(crew.git_facts(self.wt, "base-local")["unpushed"], 1)  # its own commit, not the base's history
        self.assertEqual(crew.git_facts(self.wt, "main")["unpushed"], 4)  # against a base it was not cut from, all of it is unpushed

    def test_missing_worktree(self):
        self.assertIn("worktree-missing", crew.facts(self.session(worktree=str(self.root / "nope")), self.LIVE)["flags"])

    def test_external_and_non_git_sessions_have_no_git_flags(self):
        self.assertEqual(crew.facts(self.session(external=1), self.LIVE)["git"], None)
        self.assertEqual([f for f in crew.facts(self.session(base="-", branch="-"), self.LIVE)["flags"] if "worktree" in f], [])

    def test_reconcile_reads_a_shared_worktree_once(self):
        rows = [self.session(id=n, status="closed") for n in (1, 2, 3)]
        calls, real = [], crew.git_facts
        old = (crew.load_sessions, hwlib.live_agents, crew.git_facts)
        self.addCleanup(lambda: setattr(crew, "load_sessions", old[0]) or setattr(hwlib, "live_agents", old[1]) or setattr(crew, "git_facts", old[2]))
        crew.load_sessions, hwlib.live_agents = (lambda **k: rows), (lambda: {})
        crew.git_facts = lambda wt, base: calls.append((wt, base)) or real(wt, base)
        out = __import__("io").StringIO()
        with __import__("contextlib").redirect_stdout(out):
            code = crew.cmd_reconcile(__import__("argparse").Namespace(prs=False, json=False, accept=None))
        self.assertEqual(len(calls), 1)  # three sessions on one worktree and base: one read
        self.assertEqual(code, 1)
        lines = out.getvalue().splitlines()
        self.assertEqual([ln.split(":")[0] for ln in lines], ["S1 T9 t9-x", "S2 T9 t9-x", "S3 T9 t9-x"])
        self.assertTrue(all("closed-with-unlanded-work (0 uncommitted, 1 unpushed" in ln for ln in lines))

    def reconcile(self, rows, *args):
        """`hw-crew reconcile <args>` over the sessions `rows`: (exit code, what it printed, the worktrees whose git
        facts it read)."""
        read, real = [], crew.git_facts
        old = (crew.load_sessions, hwlib.live_agents, crew.git_facts)
        self.addCleanup(lambda: setattr(crew, "load_sessions", old[0]) or setattr(hwlib, "live_agents", old[1]) or setattr(crew, "git_facts", old[2]))
        crew.load_sessions = lambda ref=None, statuses=crew.LIVE_STATUSES: [r for r in rows if r["status"] in statuses]
        hwlib.live_agents = lambda: {}
        crew.git_facts = lambda wt, base: read.append(str(wt)) or real(wt, base)
        out = __import__("io").StringIO()
        with __import__("contextlib").redirect_stdout(out), __import__("contextlib").redirect_stderr(out):
            code = crew.main(["reconcile", *args])
        return code, out.getvalue(), read

    def running_and_closed(self):
        """A running session whose pane is gone, and a closed one whose worktree holds an unpushed commit."""
        other = self.root / "wt2"
        sh("git", "worktree", "add", "-q", "-b", "feat/y", str(other), "origin/main", cwd=self.root / "clone")
        return [self.session(id=1, branch="feat/y", worktree=str(other)), self.session(id=2, status="closed", pane_id=None)]

    def test_reconcile_without_scope_reports_live_and_closed_together(self):
        code, out, _ = self.reconcile(self.running_and_closed())
        self.assertEqual(code, 1)
        self.assertRegex(out, r"S1 T9 t9-x: .*pane-gone")
        self.assertRegex(out, r"S2 T9 t9-x: closed-with-unlanded-work")

    def test_reconcile_only_live_skips_closed_sessions(self):
        code, out, read = self.reconcile(self.running_and_closed(), "--only", "live")
        self.assertEqual(code, 1)
        self.assertRegex(out, r"S1 T9 t9-x: .*pane-gone")
        self.assertNotIn("closed-with-unlanded-work", out)
        self.assertNotIn(str(self.wt), read)  # the closed session's worktree is not read

    def test_reconcile_only_live_reports_finished_unpushed(self):
        code, out, _ = self.reconcile([self.session(status="finished", pane_id=None)], "--only", "live")
        self.assertEqual(code, 1)
        self.assertRegex(out, r"S1 T9 t9-x: .*finished-unpushed")

    def test_reconcile_only_closed_reports_unlanded_work_only(self):
        code, out, _ = self.reconcile(self.running_and_closed(), "--only", "closed")
        self.assertEqual(code, 1)
        self.assertRegex(out, r"S2 T9 t9-x: closed-with-unlanded-work")
        self.assertNotIn("pane-gone", out)

    def test_pr_flags(self):
        f = {"pr": "u"}
        self.assertEqual(crew.pr_flags(f, lambda u: "merged"), ["pr-merged (close the session and task?)"])
        self.assertEqual(crew.pr_flags(f, lambda u: "green"), [])
        self.assertTrue(crew.pr_flags(f, lambda u: 1 / 0)[0].startswith("pr-lookup-failed"))

    def temp_profile(self, sessions):
        prof = self.root / "profile"
        (prof / "db").mkdir(parents=True)
        conn = sqlite3.connect(prof / "db" / "hw.db")
        conn.executescript(SCHEMA)
        conn.execute("INSERT INTO tasks (id,title,status,created_at,updated_at) VALUES (9,'t','active','x','x')")
        for s in sessions:
            conn.execute(
                "INSERT INTO sessions (task_id,repo,base,branch,worktree,agent,pane_id,status,created_at,updated_at) "
                "VALUES (9,'r','main',?,?,?,?,?,'2000-01-01 00:00','x')",
                (s["branch"], str(s["worktree"]), s["agent"], "zz:nope", s["status"]),
            )
        conn.commit()
        conn.close()
        return prof, {**os.environ, "HW_PROFILE_DIR": str(prof)}

    def crew_cli(self, env, *args):
        return subprocess.run([str(_load.HOME / "bin" / "hw-crew"), *args], env=env, capture_output=True, text=True)

    def closed_profile(self):
        return self.temp_profile([{"worktree": self.wt, "branch": "feat/x", "agent": "t9-x", "status": "closed"}])

    def test_accepted_closed_finding_is_quiet_in_reconcile_and_state(self):
        prof, env = self.closed_profile()
        acc = self.crew_cli(env, "accept", "S1", "read-only report, local only")
        self.assertEqual(acc.returncode, 0, acc.stderr)
        self.assertIn("S1", acc.stdout)
        rec = self.crew_cli(env, "reconcile")
        self.assertEqual(rec.returncode, 0, rec.stdout + rec.stderr)
        self.assertNotIn("closed-with-unlanded-work (", rec.stdout)  # the accepted-count line names the flag type; no finding line does
        self.assertIn("accepted: 1", rec.stdout)
        st = self.crew_cli(env, "state", "S1")
        self.assertEqual(st.returncode, 0, st.stderr)
        self.assertIn("accepted", st.stdout)
        self.assertIn("read-only report, local only", st.stdout)
        again = self.crew_cli(env, "accept", "S1", "read-only report, local only")
        self.assertEqual(again.returncode, 0, again.stderr)
        rec = self.crew_cli(env, "reconcile")
        self.assertIn("accepted: 1", rec.stdout)  # idempotent: still one acceptance, not two

    def test_new_commit_re_reports_after_accept(self):
        prof, env = self.closed_profile()
        self.assertEqual(self.crew_cli(env, "accept", "S1", "local only").returncode, 0)
        self.assertEqual(self.crew_cli(env, "reconcile").returncode, 0)
        (self.wt / "b.txt").write_text("b\n")
        sh("git", "add", "b.txt", cwd=self.wt)
        sh("git", "commit", "-q", "-m", "more work", cwd=self.wt)
        rec = self.crew_cli(env, "reconcile")
        self.assertEqual(rec.returncode, 1)
        self.assertIn("closed-with-unlanded-work", rec.stdout)
        self.assertEqual(self.crew_cli(env, "accept", "S1", "local only, reviewed again").returncode, 0)
        rec = self.crew_cli(env, "reconcile")
        self.assertEqual(rec.returncode, 0, rec.stdout)
        self.assertIn("accepted: 1", rec.stdout)  # replaced, not doubled

    def test_new_dirty_change_re_reports_after_accept(self):
        prof, env = self.closed_profile()
        self.assertEqual(self.crew_cli(env, "accept", "S1", "local only").returncode, 0)
        self.assertEqual(self.crew_cli(env, "reconcile").returncode, 0)
        (self.wt / "dirty.txt").write_text("x")
        rec = self.crew_cli(env, "reconcile")
        self.assertEqual(rec.returncode, 1)
        self.assertIn("closed-with-unlanded-work (1 uncommitted", rec.stdout)
        (self.wt / "dirty.txt").unlink()
        self.assertEqual(self.crew_cli(env, "accept", "S1", "local only").returncode, 0)
        self.assertEqual(self.crew_cli(env, "reconcile").returncode, 0)
        (self.wt / "a.txt").write_text("changed\n")  # editing an already-tracked dirty file is new dirty work too
        rec = self.crew_cli(env, "reconcile")
        self.assertEqual(rec.returncode, 1, rec.stdout)
        self.assertIn("closed-with-unlanded-work (1 uncommitted", rec.stdout)

    def test_acceptance_for_one_session_does_not_quiet_another(self):
        wt2 = self.root / "wt2"
        sh("git", "worktree", "add", "-q", "-b", "feat/y", str(wt2), "origin/main", cwd=self.root / "clone")
        (wt2 / "c.txt").write_text("c\n")
        sh("git", "add", "c.txt", cwd=wt2)
        sh("git", "commit", "-q", "-m", "ABC-2 | Add c", cwd=wt2)
        prof, env = self.temp_profile(
            [
                {"worktree": self.wt, "branch": "feat/x", "agent": "t9-x", "status": "closed"},
                {"worktree": wt2, "branch": "feat/y", "agent": "t9-y", "status": "closed"},
            ]
        )
        self.assertEqual(self.crew_cli(env, "accept", "S1", "deliberate").returncode, 0)
        rec = self.crew_cli(env, "reconcile")
        self.assertEqual(rec.returncode, 1, rec.stdout)
        self.assertIn("accepted: 1", rec.stdout)
        self.assertIn("S2", rec.stdout)
        self.assertIn("closed-with-unlanded-work", rec.stdout)
        self.assertNotIn("S1 T9", rec.stdout)

    def test_accept_refuses_unknown_and_findingless_sessions(self):
        prof, env = self.temp_profile([{"worktree": self.wt, "branch": "feat/x", "agent": "t9-x", "status": "running"}])
        unknown = self.crew_cli(env, "accept", "S999", "nope")
        self.assertEqual(unknown.returncode, 2)
        self.assertIn("no session S999", unknown.stderr)
        findingless = self.crew_cli(env, "accept", "S1", "nothing to accept")
        self.assertEqual(findingless.returncode, 2)
        self.assertIn("no closed-with-unlanded-work", findingless.stderr)
        self.assertEqual(self.accepted(prof), {})

    def accepted(self, prof):
        """{session id: the accepted record} on the session rows."""
        with contextlib.closing(sqlite3.connect(prof / "db" / "hw.db")) as conn:
            if "leftover_accepted" not in [r[1] for r in conn.execute("PRAGMA table_info(sessions)")]:
                return {}
            return {i: json.loads(v) for i, v in conn.execute("SELECT id, leftover_accepted FROM sessions WHERE leftover_accepted IS NOT NULL")}

    def test_an_accepted_leftover_is_stored_with_its_session_and_in_no_file(self):
        prof, env = self.closed_profile()
        self.assertEqual(self.crew_cli(env, "accept", "S1", "local only").returncode, 0)
        self.assertEqual({i: r["reason"] for i, r in self.accepted(prof).items()}, {1: "local only"})
        self.assertFalse((prof / ".cache" / "crew-accepted.json").exists())
        self.assertEqual(self.crew_cli(env, "unaccept", "S1").returncode, 0)
        self.assertEqual(self.accepted(prof), {})

    def test_unaccept_restores_the_finding(self):
        prof, env = self.closed_profile()
        self.assertEqual(self.crew_cli(env, "accept", "S1", "local only").returncode, 0)
        self.assertEqual(self.crew_cli(env, "reconcile").returncode, 0)
        un = self.crew_cli(env, "unaccept", "S1")
        self.assertEqual(un.returncode, 0, un.stderr)
        rec = self.crew_cli(env, "reconcile")
        self.assertEqual(rec.returncode, 1)
        self.assertIn("closed-with-unlanded-work", rec.stdout)
        again = self.crew_cli(env, "unaccept", "S1")
        self.assertEqual(again.returncode, 2)
        self.assertIn("no accepted", again.stderr)

    def test_reconcile_json_reports_accepted(self):
        prof, env = self.closed_profile()
        self.assertEqual(self.crew_cli(env, "accept", "S1", "read-only report").returncode, 0)
        rec = self.crew_cli(env, "reconcile", "--json")
        self.assertEqual(rec.returncode, 0, rec.stderr)
        data = json.loads(rec.stdout)
        self.assertEqual(data["findings"], [])
        self.assertEqual(data["accepted_count"], 1)
        self.assertEqual(data["accepted"][0]["session"], 1)
        self.assertEqual(data["accepted"][0]["task"], 9)
        self.assertEqual(data["accepted"][0]["reason"], "read-only report")

    def test_reconcile_accept_flag(self):
        prof, env = self.closed_profile()
        acc = self.crew_cli(env, "reconcile", "--accept", "S1", "deliberate local work")
        self.assertEqual(acc.returncode, 0, acc.stderr)
        rec = self.crew_cli(env, "reconcile")
        self.assertEqual(rec.returncode, 0, rec.stdout)
        self.assertNotIn("closed-with-unlanded-work (", rec.stdout)  # the accepted-count line names the flag type; no finding line does
        self.assertIn("accepted: 1", rec.stdout)

    def test_edit_inside_untracked_subdirectory_re_reports_after_accept(self):
        prof, env = self.closed_profile()
        (self.wt / "notes").mkdir()
        (self.wt / "notes" / "a.md").write_text("one\n")
        self.assertEqual(self.crew_cli(env, "accept", "S1", "local only").returncode, 0)
        self.assertEqual(self.crew_cli(env, "reconcile").returncode, 0)
        (self.wt / "notes" / "a.md").write_text("one, edited with new work\n")
        rec = self.crew_cli(env, "reconcile")
        self.assertEqual(rec.returncode, 1, rec.stdout + rec.stderr)
        self.assertIn("closed-with-unlanded-work", rec.stdout)

    def test_edit_to_non_ascii_untracked_file_re_reports_after_accept(self):
        prof, env = self.closed_profile()
        (self.wt / "caf\u00e9.txt").write_text("one\n")
        self.assertEqual(self.crew_cli(env, "accept", "S1", "local only").returncode, 0)
        self.assertEqual(self.crew_cli(env, "reconcile").returncode, 0)
        (self.wt / "caf\u00e9.txt").write_text("one, edited with new work\n")
        rec = self.crew_cli(env, "reconcile")
        self.assertEqual(rec.returncode, 1, rec.stdout + rec.stderr)
        self.assertIn("closed-with-unlanded-work", rec.stdout)

    def test_accept_and_unaccept_by_agent_name(self):
        session = {"worktree": self.wt, "branch": "feat/x", "agent": "t9-x", "status": "closed"}
        prof, env = self.temp_profile([session, session])
        for ref in ("S1", "S2"):
            self.assertEqual(self.crew_cli(env, "accept", ref, "local only").returncode, 0)
        self.assertEqual(self.crew_cli(env, "reconcile").returncode, 0)
        un = self.crew_cli(env, "unaccept", "t9-x")
        self.assertEqual(un.returncode, 0, un.stderr)
        self.assertEqual([line.split()[0] for line in un.stdout.splitlines()], ["S1", "S2"])
        rec = self.crew_cli(env, "reconcile")
        self.assertEqual(rec.returncode, 1)
        self.assertIn("closed-with-unlanded-work", rec.stdout)

    def test_unreadable_accepted_store_fails_towards_reporting(self):
        prof, env = self.closed_profile()
        self.assertEqual(self.crew_cli(env, "accept", "S1", "local only").returncode, 0)
        with contextlib.closing(sqlite3.connect(prof / "db" / "hw.db")) as conn, conn:
            conn.execute("UPDATE sessions SET leftover_accepted='{'")
        rec = self.crew_cli(env, "reconcile")
        self.assertEqual(rec.returncode, 1, rec.stdout + rec.stderr)
        self.assertIn("closed-with-unlanded-work", rec.stdout)
        self.assertNotIn("Traceback", rec.stderr)

    def test_state_and_reconcile_leave_the_database_unchanged(self):
        prof, env = self.closed_profile()
        dump = lambda: list(sqlite3.connect(prof / "db" / "hw.db").iterdump())  # noqa: E731
        before = dump()
        self.assertEqual(self.crew_cli(env, "state", "S1").returncode, 0)
        self.assertEqual(self.crew_cli(env, "reconcile").returncode, 1)
        self.assertEqual(dump(), before)

    def test_cli_against_a_temp_profile(self):
        prof = self.root / "profile"
        (prof / "db").mkdir(parents=True)
        conn = sqlite3.connect(prof / "db" / "hw.db")
        conn.executescript(SCHEMA)
        conn.execute("INSERT INTO tasks (id,title,status,created_at,updated_at) VALUES (9,'t','active','x','x')")
        conn.execute(
            "INSERT INTO sessions (task_id,repo,base,branch,worktree,agent,pane_id,status,created_at,updated_at) "
            "VALUES (9,'r','main','feat/x',?,'t9-x','zz:nope','running','2000-01-01 00:00','x')",
            (str(self.wt),),
        )
        conn.commit()
        env = {**os.environ, "HW_PROFILE_DIR": str(prof)}
        out = subprocess.run([str(_load.HOME / "bin" / "hw-crew"), "state", "--json"], env=env, capture_output=True, text=True)
        self.assertEqual(out.returncode, 0, out.stderr)
        data = json.loads(out.stdout)
        self.assertEqual(data[0]["git"]["branch"], "feat/x")
        rec = subprocess.run([str(_load.HOME / "bin" / "hw-crew"), "reconcile"], env=env, capture_output=True, text=True)
        self.assertEqual(rec.returncode, 1)
        self.assertIn("pane-gone", rec.stdout)


if __name__ == "__main__":
    unittest.main()
