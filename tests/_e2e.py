"""The end-to-end harness: a throwaway profile, a throwaway git repo, and the fakes in tests/fakes/ first on PATH.

A `World` is everything one test needs. The real `bin/hw` runs as a subprocess against it, as a coordinator session
would run it: in a (fake) herdr pane, with its own agent session. Nothing here reads or writes the real profile, the
real herdr or the network: the environment of every command is built from scratch (see `World.env`).
"""

import atexit
import contextlib
import json
import os
import re
import shutil
import signal
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime, timedelta
from pathlib import Path

HOME = Path(__file__).resolve().parents[1]
FAKES = HOME / "tests" / "fakes"
sys.path.insert(0, str(FAKES))
import store  # noqa: E402

HW = str(HOME / "bin" / "hw")
RUN_HW = [sys.executable, str(FAKES / "run_hw.py")]  # the real `bin/hw`, without spawn's wait for a pane's shell
REPO = "demo"
PYCACHE = tempfile.mkdtemp(prefix="hw-test-pycache-")  # where run_hw.py keeps bin/hw compiled, for this test run only
atexit.register(shutil.rmtree, PYCACHE, True)
BASE = "main"
# The one limit of every end-to-end wait: it only catches a hang, so a busy machine never reaches it.
HANG_SECONDS = 120
RUNTIMES = {"claude": "OnClaude", "opencode": "OnOpenCode"}  # what a test class is called for each (per_runtime)
# never inherited from the shell that runs the tests: a worker session carries all of these
FOREIGN = ("HW_", "ZED_", "CLAUDE", "OPENCODE", "HERDR", "GIT_", "FAKE_")  # ZED_: HW_ before the rename; `start` names them
# The model and effort (Claude Code) or variant (OpenCode) of a world's profile: Herdwright ships none, hw-setup asks.
MODELS = {"claude": {"model": "claude-test-1", "effort": "low"}, "opencode": {"model": "acme/m-1", "variant": "minimal"}}
FILL = re.compile(r"<FILL\b[^>\n]*>")  # what `bin/hw brief` leaves for the coordinator to write


def ask(*questions):
    """Acts of a worker asking: it reports its questions, then prints the HW:QUESTION block in the same words."""
    return [{"report": ["needs-decision", *questions]}, {"block": "QUESTION", "text": "\n".join(f"{n}. {q}" for n, q in enumerate(questions, 1))}]


def done(summary, qa, pr="not raised", branch="task/demo"):
    """Acts of a worker reporting it is done: `report done`, then the HW:DONE block."""
    url = pr if pr.startswith("http") else "none"
    return [
        {"report": ["done", summary, "--pr", url, "--qa", qa, "--follow-ups", "none", "--learnings", "none"]},
        {"block": "DONE", "text": f"Summary: {summary}\nBranch: {branch}  Commits: abc1234\nPR: {pr}\nQA: {qa}\nFollow-ups: none\nLearnings: none"},
    ]


def clean_env(home, **extra):
    """An environment built from scratch for a command under test: the fakes first on PATH, a throwaway HOME, git
    without the user's own config, and none of the caller's Herdwright, Claude, herdr or git variables."""
    env = {k: v for k, v in os.environ.items() if not k.startswith(FOREIGN)}
    return (
        env
        | {
            "PATH": f"{FAKES / 'bin'}{os.pathsep}{env['PATH']}",
            "HOME": str(home),
            "PYTHONDONTWRITEBYTECODE": "1",
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_AUTHOR_NAME": "Test",
            "GIT_AUTHOR_EMAIL": "test@example.invalid",
            "GIT_COMMITTER_NAME": "Test",
            "GIT_COMMITTER_EMAIL": "test@example.invalid",
            "FAKE_PYCACHE_DIR": PYCACHE,
            # a detached `git maintenance run --auto` outlives its command and writes into the world while the
            # test removes it (T394); origin.git sets it too, as a push's receiving side drops GIT_CONFIG_*
            "GIT_CONFIG_COUNT": "1",
            "GIT_CONFIG_KEY_0": "maintenance.autoDetach",
            "GIT_CONFIG_VALUE_0": "false",
        }
        | extra
    )


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def per_runtime(namespace, *cases):
    """Replace each test class in a module's `namespace` by one per runtime (`WatchOnClaude`, `WatchOnOpenCode`): the
    same tests, in a world whose coordinator and workers run on that runtime."""
    for case in cases:
        del namespace[case.__name__]
        for runtime, suffix in RUNTIMES.items():
            name = case.__name__ + suffix
            namespace[name] = type(name, (case,), {"RUNTIME": runtime, "__module__": case.__module__, "__qualname__": name})


_template = None  # the folder every World copies its git repo and origin from, built once per test run


def template():
    """A folder with the demo repo (one commit on BASE, pushed) and its bare origin."""
    global _template
    if _template is None:
        _template = tempfile.TemporaryDirectory()
        atexit.register(_template.cleanup)  # removed when the test run ends
        root = Path(_template.name).resolve()

        def git(*args, cwd):
            subprocess.run(["git", *args], cwd=cwd, env=clean_env(root), check=True, capture_output=True)

        (root / REPO).mkdir()
        git("init", "-q", "-b", BASE, cwd=root / REPO)
        (root / REPO / "README.md").write_text("demo\n")
        git("add", "-A", cwd=root / REPO)
        git("commit", "-q", "-m", "Start", cwd=root / REPO)
        git("init", "-q", "--bare", "origin.git", cwd=root)
        git("config", "maintenance.autoDetach", "false", cwd=root / "origin.git")
        git("remote", "add", "origin", str(root / "origin.git"), cwd=root / REPO)
        git("push", "-q", "origin", BASE, cwd=root / REPO)
    return Path(_template.name).resolve()


class World:
    """`runtime`: the one this install runs on, coordinator and workers alike (`runtime` in the profile's settings)."""

    def __init__(self, case, runtime="claude"):
        self.case, self.runtime = case, runtime
        tmp = tempfile.TemporaryDirectory()
        case.addCleanup(tmp.cleanup)
        case.addCleanup(self.end_processes)  # runs just before the folder is removed, after every other cleanup
        self.root = Path(tmp.name).resolve()
        self.profile = self.root / "profile"
        self.herdr = self.root / "herdr"
        self.repo = self.root / "repos" / REPO
        self.worktrees = self.root / "worktrees"
        self.script_path = self.root / "agent-script.json"
        self.coordinators, self.servers, self.daemon, self.path = {}, {}, False, None  # path: set by `without`
        self.watch_seconds = None  # the long-lived watcher's interval when not the fake world's 0.1 s (run_hw.py)
        self.program_dir = None  # the folder whose changes restart the watcher, when not the checkout's `bin`
        case.addCleanup(self.stop_watcher)
        for d in (self.profile / "config", self.herdr, self.root / "home"):
            d.mkdir(parents=True)
        (self.profile / "profile.md").write_text("# Throwaway test profile\n")
        (self.profile / "config" / "settings.json").write_text(json.dumps({"runtime": runtime}))
        (self.profile / "config" / f"{runtime}.json").write_text(json.dumps(MODELS[runtime]))  # what bin/hw-setup asks for
        (self.profile / "config" / "projects.json").write_text(
            json.dumps({"worktree_root": str(self.worktrees), "repos": {REPO: {"path": str(self.repo), "role": "demo repo"}}})
        )
        shutil.copytree(template() / REPO, self.repo)
        shutil.copytree(template() / "origin.git", self.root / "origin.git")
        self.git("remote", "set-url", "origin", str(self.root / "origin.git"))
        sockets = tempfile.TemporaryDirectory(prefix="hw-s-", dir="/tmp")  # a socket's path holds 104 characters at most
        case.addCleanup(sockets.cleanup)
        server = store.serve_socket(Path(sockets.name) / "herdr.sock", self.herdr)
        case.addCleanup(server.server_close)
        case.addCleanup(server.shutdown)
        self.me = self.coordinator("hw")
        case.assertEqual(shutil.which("herdr", path=self.env()["PATH"]), str(FAKES / "bin" / "herdr"))

    # ------------------------------------------------------------ running things

    def env(self, coordinator=None):
        """The environment of a command run by `coordinator` (default: the first one). On OpenCode `start` and `spawn`
        start the long-lived watcher only in a world that is about it (`self.daemon`): the other tests look through a
        watcher of their own (`watch_once`, `watch_ticks`), and a profile has one watcher at a time."""
        return clean_env(
            self.root / "home",
            HW_PROFILE_DIR=str(self.profile),
            FAKE_HERDR_DIR=str(self.herdr),
            FAKE_AGENT_SCRIPT=str(self.script_path),
            FAKE_LOOKS=str(self.herdr / "looks"),
            **({} if self.daemon else {"FAKE_NO_WATCHER": "1"}),
            **({"FAKE_WATCH_SECONDS": str(self.watch_seconds)} if self.watch_seconds else {}),
            **({"FAKE_PROGRAM_DIR": str(self.program_dir)} if self.program_dir else {}),
            **({"PATH": self.path} if self.path else {}),
        ) | (coordinator or getattr(self, "me", {}))

    def without(self, tool):
        """From now on the commands of this world find no `tool`: not the fake, not the real one. Its PATH is a folder of
        links to every other program the real PATH offers, so only the one program is missing."""
        folder_of_links = tempfile.TemporaryDirectory()  # not in the world's folder: a thousand links slow its removal
        self.case.addCleanup(folder_of_links.cleanup)
        links = Path(folder_of_links.name)
        for folder in [FAKES / "bin", *os.environ["PATH"].split(os.pathsep)]:
            for entry in Path(folder).glob("*") if Path(folder).is_dir() else []:
                if entry.name != tool and not (links / entry.name).exists():
                    (links / entry.name).symlink_to(entry)
        self.path = str(links)

    def git(self, *args, cwd=None, check=True):
        r = subprocess.run(["git", *args], cwd=cwd or self.repo, env=self.env(), capture_output=True, text=True)
        if check:
            self.case.assertEqual(r.returncode, 0, f"git {' '.join(args)}\n{r.stdout}{r.stderr}")
        return r

    def hw(self, *args, coordinator=None, check=True, timeout=HANG_SECONDS):
        """Run `bin/hw <args>` as a coordinator session. With check, a failure fails the test with the output."""
        r = subprocess.run([*RUN_HW, *args], env=self.env(coordinator), capture_output=True, text=True, timeout=timeout, cwd=self.root)
        if check:
            self.case.assertEqual(r.returncode, 0, f"bin/hw {' '.join(args)}\n{r.stdout}{r.stderr}")
        return r

    def watcher_pid(self):
        """The pid of the profile's running watcher, or None."""
        path = self.profile / ".cache" / "watch.pid"
        try:
            pid = json.loads(path.read_text())["pid"]
            os.kill(pid, 0)
        except (OSError, ValueError, KeyError):
            return None
        return pid

    def stop_watcher(self, sig=signal.SIGTERM):
        """End the profile's watcher and its keeper, if they run, and wait until they are gone. The keeper `start`
        leaves leads a process group of its own, the watcher in it: the whole group is ended, so no child of it still
        writes into the world's folder when the folder is removed. The keeper first, or it starts the watcher again."""
        with contextlib.suppress(OSError, ValueError, KeyError):
            keeper = json.loads((self.profile / ".cache" / "keeper.lock").read_text())["pid"]

            def ended():  # signalled until it is gone, as the watcher below: one signal was once not enough
                with contextlib.suppress(OSError):
                    os.killpg(keeper, sig)
                return not self.group_alive(keeper)

            self.wait_for("the keeper's processes to end", ended)
        pid, deadline = self.watcher_pid(), time.time() + HANG_SECONDS
        while pid and self.watcher_pid() == pid:
            try:
                os.kill(pid, sig)
            except OSError:
                break
            self.case.assertLess(time.time(), deadline, "the watcher did not stop")
            time.sleep(0.02)
        while pid:
            try:
                os.killpg(pid, sig)
            except OSError:  # no group led by it, or none of it left
                break
            self.case.assertLess(time.time(), deadline, "the watcher's processes did not stop")
            time.sleep(0.02)

    def end_processes(self):
        """End everything the world started that still runs, and wait until it is gone: what is left writes into the
        world's folder while the test removes it, `Directory not empty` at cleanup (T394, T409, T549). A pane's server,
        a detached watcher or check and a herdr call orphaned by a kill all carry the world's folder in their
        environment (`processes`). Each one's group goes with it, for what hides its environment (`sh`), except the
        test's own group."""
        groups = set()

        def ended():
            left = self.processes()
            for line in left:
                pid = int(line.split()[0])
                with contextlib.suppress(ProcessLookupError):
                    group = os.getpgid(pid)
                    if group == os.getpgrp():
                        os.kill(pid, signal.SIGKILL)
                    else:
                        groups.add(group)
            for group in groups:
                with contextlib.suppress(OSError):  # none of it left; EPERM: only zombies (`group_alive`)
                    os.killpg(group, signal.SIGKILL)
            return not left and not any(map(self.group_alive, groups))

        self.wait_for("the processes of the world to end", ended)

    def coordinator(self, name):
        """A coordinator session in its own pane of the fake herdr, mid-turn (it is the one running the commands).
        Returns the environment that identifies it, as its runtime and herdr set it in a real pane. On OpenCode it is a
        session of its own server, opened as `bin/hw coordinator` leaves it: the TUI on the session and the record of
        a proven guard."""
        with store.locked(self.herdr) as state:
            _, pane = store.new_pane(state, HOME, label=name, shell_pid=os.getpid())
            agent = store.new_agent(name, self.runtime, [])
            agent["status"] = "working"
            state["panes"][pane]["agent"] = agent
        if self.runtime == "claude":
            identity = {"CLAUDE_CODE_SESSION_ID": agent["session"], "CLAUDE_PID": str(os.getpid())}
        else:
            server = {"url": f"http://127.0.0.1:{free_port()}", "password": f"pw-{name}"}
            session, record = f"ses_{name}", self.root / f"coordinator-{name}.json"
            job = subprocess.Popen(
                ["opencode", "serve", "--port", server["url"].rsplit(":", 1)[1]],
                stdin=subprocess.DEVNULL,
                env=self.env({}) | {"FAKE_AGENT_PANE": pane, "OPENCODE_PASSWORD": server["password"]},
            )
            self.servers[name] = job
            self.case.addCleanup(job.wait, HANG_SECONDS)
            self.case.addCleanup(job.terminate)
            deadline = time.time() + HANG_SECONDS
            while "server" not in store.read(self.herdr)["panes"][pane]:
                self.case.assertLess(time.time(), deadline, "the fake OpenCode server did not come up")
                time.sleep(0.02)
            with store.locked(self.herdr) as state:
                state["panes"][pane]["agent"]["argv"] = ["--server", server["url"], "--session", session]
                state["panes"][pane]["opencode"] = {session: {"directory": str(HOME), "model": None, "messages": []}}
            store.agent_event(pane, "start", env=self.env({}), root=self.herdr)  # the TUI opens: herdr learns its session
            record.write_text(
                json.dumps(
                    {"runtime": "opencode", "session": session, "server": server, "server_pid": job.pid, "guard": "live", "started_at": "2026-01-01 00:00"}
                )
            )
            identity = {"OPENCODE_SESSION_ID": session, "OPENCODE_PID": str(os.getpid()), "HW_COORDINATOR": str(record)}
        self.coordinators[name] = {"HERDR_PANE_ID": pane} | identity
        return self.coordinators[name]

    # ------------------------------------------------------------ the loop's steps

    def start(self, coordinator=None):
        return self.hw("start", coordinator=coordinator)

    def task(self, title="Add a greeting", size="small", **fields):
        """A recorded task; small unless a test is about the plan step: its build then writes its own plan."""
        out = self.hw("task", "add", f"title={title}", f"size={size}", *(f"{k}={v}" for k, v in fields.items())).stdout
        return int(out.strip().lstrip("T"))

    def brief(self, tid, branch, fill="none", name=None):
        """Scaffold the brief with the real `bin/hw brief`; `fill` replaces every <FILL: …> (None leaves them). With
        `name` (a review or QA session's brief) it is a brief of its own, with its own plan file."""
        self.hw("brief", f"T{tid}", f"repo={REPO}", f"base={BASE}", f"branch={branch}", "force")
        path = self.profile / "briefs" / f"T{tid}-{REPO}.md"
        text = path.read_text() if fill is None else FILL.sub(fill, path.read_text())
        if name:
            path = path.with_name(f"T{tid}-{REPO}-{name}.md")
            text = text.replace(f"T{tid}-{REPO}-plan.md", f"T{tid}-{REPO}-{name}-plan.md")
        path.write_text(text)
        return path

    def script(self, **agents):
        """What each agent does, by agent name (see fakes/agent.py); `default=` is for any other agent."""
        scripts = {name: {"turns": []} for name in self.coordinators}  # a coordinator that is prompted just ends its turn
        scripts |= {("*" if name == "default" else name.replace("_", "-")): s for name, s in agents.items()}
        self.script_path.write_text(json.dumps(scripts))

    def spawn(self, tid, branch, hat="build", check=True, brief=None, start=None):
        """`bin/hw spawn` (`start`: its from=); returns the JSON line it prints (session, agent, pane, worktree) when it
        succeeds."""
        brief = brief or self.profile / "briefs" / f"T{tid}-{REPO}.md"
        r = self.hw(
            "spawn",
            f"T{tid}",
            f"repo={REPO}",
            f"base={BASE}",
            f"branch={branch}",
            f"brief={brief}",
            f"hat={hat}",
            *([f"from={start}"] if start else []),
            check=check,
        )
        if r.returncode:
            return r
        return json.loads(next(line for line in r.stdout.splitlines() if line.startswith("{")))

    def started(self, branch="task/demo", turns=(), **script):
        """A task with a build worker already spawned on `branch`, whose turns do `turns`. Returns the spawn record."""
        tid = self.task()
        self.brief(tid, branch)
        self.script(default={"turns": list(turns), **script})
        return self.spawn(tid, branch) | {"tid": tid}

    # ------------------------------------------------------------ the watcher

    def watch_once(self):
        """`bin/hw watch --once`: returns when the watcher has something for the coordinator (the process result).
        A watcher with nothing to say never returns: that fails the test at the time limit."""
        try:
            return self.hw("watch", "--once", "0.05")
        except subprocess.TimeoutExpired as e:
            self.case.fail(f"the watcher reported nothing in {e.timeout} s; it printed:\n{e.stdout or ''}{e.stderr or ''}")

    def watch_state_changes(self, count, running=None, timeout=HANG_SECONDS):
        """Wait until the watcher has finished `count` more looks at the sessions. The harness counts each look as it
        ends (fakes/run_hw.py; a quiet look writes nothing to see); one more is waited for, as the look under way may
        have started before this call.
        The limit is for the time without a look, not for all of them: looks that keep coming are not a hang."""
        looks = self.herdr / "looks"
        looked = lambda: looks.stat().st_size if looks.exists() else 0  # noqa: E731
        first = last = looked()
        deadline = time.time() + timeout
        while last < first + count + 1 and (running is None or running.poll() is None):
            self.case.assertLess(time.time(), deadline, "the watcher did not look in time")
            time.sleep(0.02)
            if looked() != last:
                last, deadline = looked(), time.time() + timeout

    def watch_ticks(self, ticks=3, coordinator=None):
        """Let a watcher look at every session `ticks` times, then stop it. Returns what it printed."""
        p = self.watcher(coordinator)
        try:
            self.watch_state_changes(ticks, running=p)
        finally:
            out = self.stop(p)
        return out

    def watcher(self, coordinator=None, options=()):
        """A watcher that looks every 0.05 s, until `stop`. It leads a process group of its own (see `stop`)."""
        return subprocess.Popen(
            [*RUN_HW, "watch", *options, "0.05"],
            env=self.env(coordinator),
            cwd=self.root,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            start_new_session=True,
        )

    def stop(self, watcher):
        """Stop a watcher from `watcher` with everything it started, and wait until all of it is gone: stopped alone,
        it left the `herdr` call it was making running, which wrote into the world's folder while the test removed it
        (T409). Returns what it printed."""
        with contextlib.suppress(ProcessLookupError):
            os.killpg(watcher.pid, signal.SIGTERM)
        out = self.output(watcher)
        self.wait_for("the watcher's processes to end", lambda: not self.group_alive(watcher.pid))
        return out

    def output(self, watcher):
        """What `watcher` printed, once it has ended."""
        return watcher.communicate(timeout=HANG_SECONDS)[0]

    def processes(self, program=""):
        """The processes still running that this world started (they carry its folder in their environment) and whose
        command line holds `program`, as `pid command`: none may be left when the test ends."""
        ps = subprocess.run(["ps", "-E", "-ww", "-axo", "pid,stat,command"], capture_output=True, text=True).stdout
        return [line[:200] for line in ps.splitlines() if program in line and f"FAKE_HERDR_DIR={self.herdr} " in f"{line} " and " Z" not in line[:12]]

    @staticmethod
    def group_alive(group):
        try:
            os.killpg(group, 0)
        except OSError:  # none of it left; EPERM on macOS when only exiting (zombie) members remain, as in `stop_watcher`
            return False
        return True

    def age_questions(self):
        """Stand in for waiting: the open questions were asked before the two minutes a new one is held."""
        with contextlib.closing(sqlite3.connect(self.profile / "db" / "hw.db")) as conn:
            earlier = f"{datetime.now() - timedelta(minutes=3):%Y-%m-%d %H:%M}"
            conn.execute("UPDATE questions SET asked_at=?", (earlier,))
            conn.commit()

    def ack_all(self):
        self.hw("ack", "--all")

    def wait_for(self, what, test):
        """Wait until `test()` is true (for what a background watcher does); fails with `what` at the hang limit."""
        deadline = time.time() + HANG_SECONDS
        while not test():
            self.case.assertLess(time.time(), deadline, f"waited {HANG_SECONDS} s for {what}")
            time.sleep(0.05)

    def sql(self, statement, *args):
        """Write the record directly, to stand in for waiting; returns the statement's rows."""
        with contextlib.closing(sqlite3.connect(self.profile / "db" / "hw.db", timeout=HANG_SECONDS)) as conn, conn:
            return conn.execute(statement, args).fetchall()

    def age_wakes(self, seconds=600):
        """Stand in for waiting: time passes since each event was last shown (a wake typed into the pane is shown
        again five minutes on; one admitted by the server only once a turn has ended with it)."""
        self.sql("UPDATE wake_events SET shown_at = shown_at - ?", seconds)

    def turns_pass(self, turns=2):
        """Stand in for the coordinator's turns (Claude Code: its prompt hook and Stop hook count them): `turns` whole
        turns end, so an un-acked event is due to be shown again (bin/hw queue_end_turn)."""
        kept = self.sql("SELECT value FROM watch_memory WHERE key='turns'")
        counted = (json.loads(kept[0][0])["turn"] if kept else 0) + turns
        self.sql("INSERT OR REPLACE INTO watch_memory VALUES ('turns', ?)", json.dumps({"turn": counted, "running": False}))

    def restart(self):
        """herdr, the terminal or the Mac restarts under the workers (store.restart); the coordinator goes on."""
        store.restart(keep=[c["HERDR_PANE_ID"] for c in self.coordinators.values()], root=self.herdr)

    def herdr_state(self):
        """The fake herdr's world, to change it under its lock."""
        return store.locked(self.herdr)

    def pane_of(self, sid):
        """The fake pane of session `sid` as the world holds it, or None once its workspace is closed."""
        return store.read(self.herdr)["panes"].get(self.session(sid)["pane_id"])

    def rest(self, name="hw"):
        """A coordinator's turn ends: it is idle, as herdr reports its runtime after a turn, and on OpenCode its
        session lists the turn's end."""
        with store.locked(self.herdr) as state:
            _, pane = store.find_agent(state, name)
            store.end_turn(pane)

    # ------------------------------------------------------------ reading the record and the world

    def rows(self, sql, *args):
        conn = sqlite3.connect(f"file:{self.profile / 'db' / 'hw.db'}?mode=ro", uri=True)
        conn.row_factory = sqlite3.Row
        try:
            return [dict(r) for r in conn.execute(sql, args)]
        finally:
            conn.close()

    def session(self, sid):
        return self.rows("SELECT * FROM sessions WHERE id=?", int(str(sid).lstrip("S")))[0]

    def events(self, kind):
        return [r["text"] for r in self.rows("SELECT text FROM events WHERE kind=? ORDER BY id", kind)]

    def wakes(self):
        """The wake queue: every event the watcher has raised for the coordinator."""
        if not (self.profile / "db" / "hw.db").exists() or not self.rows("SELECT 1 FROM sqlite_master WHERE name='wake_events'"):
            return []
        events = self.rows("SELECT * FROM wake_events ORDER BY id")
        for e in events:
            receipt = e.pop("wake")
            if receipt:
                e["wake"] = json.loads(receipt)
        return events

    def remembered(self, session):
        """What the watcher remembers of a session."""
        rows = self.rows("SELECT value FROM watch_memory WHERE key=?", str(session).lstrip("S"))
        return json.loads(rows[0]["value"]) if rows else {}

    def agent(self, name):
        """The fake agent's state (None once its pane is gone or the CLI quit)."""
        _, pane = store.find_agent(store.read(self.herdr), name)
        return pane["agent"] if pane else None

    def pane(self, pane_id):
        return store.read(self.herdr)["panes"][pane_id]

    def worker_rules(self, name):
        """The file a worker's CLI loads as its rules: the one named at its launch (Claude Code), or the instruction
        file of its own config directory (OpenCode)."""
        _, pane = store.find_agent(store.read(self.herdr), name)
        if self.runtime == "claude":
            return Path(pane["agent"]["launch"]["rules"])
        return Path(pane["env"]["OPENCODE_CONFIG_DIR"]) / "AGENTS.md"

    def server_messages(self, name):
        """The messages every session of the OpenCode server in an agent's pane holds, oldest first."""
        _, pane = store.find_agent(store.read(self.herdr), name)
        return [m for session in pane.get("opencode", {}).values() for m in session["messages"]]

    def stop_server(self, name):
        """The OpenCode server in an agent's pane stops (its TUI was closed)."""
        _, pane = store.find_agent(store.read(self.herdr), name)
        os.kill(pane["server"]["pid"], signal.SIGKILL)
        self.wait_for("the server to stop", lambda: not self.servers[name].poll() is None)

    def herdr_calls(self, *prefix):
        """The herdr commands received so far that start with `prefix`."""
        return [c for c in store.read(self.herdr)["calls"] if c[: len(prefix)] == list(prefix)]

    # ------------------------------------------------------------ making things happen

    def advance(self, name):
        """Time passes for an agent paused mid-turn: it goes on with its script."""
        pane_id, _ = store.find_agent(store.read(self.herdr), name)
        store.agent_event(pane_id, "advance", env=self.env(), root=self.herdr)

    def kill_pane(self, name):
        """The agent's pane disappears (the user closed it, or herdr lost it)."""
        with store.locked(self.herdr) as state:
            pane_id, pane = store.find_agent(state, name)
            del state["panes"][pane_id]
            del state["workspaces"][pane["workspace_id"]]

    def adopted(self, sid):
        """The session is one of the user's own that Herdwright only tracks (`bin/hw adopt`): never prompted."""
        conn = sqlite3.connect(self.profile / "db" / "hw.db")
        with conn:
            conn.execute("UPDATE sessions SET external=1 WHERE id=?", (int(str(sid).lstrip("S")),))
        conn.close()

    def age_sessions(self, minutes=10):
        """Stand in for waiting: the watcher treats a session younger than three minutes as still reading its brief."""
        conn = sqlite3.connect(self.profile / "db" / "hw.db")
        with conn:
            conn.execute("UPDATE sessions SET created_at = strftime('%Y-%m-%d %H:%M', created_at, ?)", (f"-{minutes} minutes",))
        conn.close()

    def age_files(self, folder, minutes):
        """Stand in for waiting: every file under `folder` last changed `minutes` ago (the stall alarm counts a file
        changed within STALL_MINUTES as progress)."""
        then = time.time() - minutes * 60
        for root, _, files in os.walk(folder):
            for f in files:
                os.utime(os.path.join(root, f), (then, then), follow_symlinks=False)

    def age_lapses(self, seconds=60):
        """Stand in for waiting: the watcher nudges a worker that stays idle with no report for half a minute. Call it
        while no watcher runs."""
        lapses = 0
        for key, value in self.sql("SELECT key, value FROM watch_memory"):
            seen = json.loads(value)
            if isinstance(seen, dict) and "lapse" in seen:
                seen["lapse"]["since"] -= seconds
                self.sql("UPDATE watch_memory SET value=? WHERE key=?", json.dumps(seen), key)
                lapses += 1
        self.case.assertTrue(lapses, "the watcher holds no lapse to age")


class LoopCase(unittest.TestCase):
    """A test case with a fresh world whose coordinator already holds the profile lock."""

    RUNTIME = "claude"

    def setUp(self):
        self.w = World(self, self.RUNTIME)
        self.w.hw("lock", "acquire")
