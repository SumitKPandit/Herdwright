# bin/hw part: store. It runs inside bin/hw's own namespace (see PARTS there), not as a module of its own.
HW_HOME = Path(__file__).resolve().parent.parent
PROFILE_DIR = Path(os.environ.get("HW_PROFILE_DIR") or HW_HOME / "profile").expanduser().resolve()
DB_PATH = PROFILE_DIR / "db" / "hw.db"
DB_WAIT_SECONDS = 10  # how long a command waits for another process writing the database
DB_COPIES_PATH = hwlib.db_copies_path(DB_PATH)  # the daily copies
DB_COPIES = 7  # how many daily copies are kept (T536)
STATUS_PATH = PROFILE_DIR / "STATUS.md"
PROJECTS_PATH = PROFILE_DIR / "config" / "projects.json"
CORE_WORKER_RULES = HW_HOME / "templates" / "worker-rules.md"
PROFILE_RULES = PROFILE_DIR / "rules.md"
LOCK_PATH = PROFILE_DIR / ".cache" / "hw.lock"
CLAUDE_CONFIG_PATH = PROFILE_DIR / "config" / "claude.json"
OPENCODE_CONFIG_PATH = PROFILE_DIR / "config" / "opencode.json"
# the three files the watcher kept before the database did: imported once (import_watcher_files)
WAKE_QUEUE_PATH = PROFILE_DIR / ".cache" / "wake-queue.json"
WATCH_STATE_PATH = PROFILE_DIR / ".cache" / "watch-state.json"
WATCH_ALERTS_PATH = PROFILE_DIR / ".cache" / "watch-alerts.json"
WATCHER_PID_PATH = PROFILE_DIR / ".cache" / "watch.pid"
WATCHER_LOCK_PATH = PROFILE_DIR / ".cache" / "watch.lock"
WAITER_LOCK_PATH = PROFILE_DIR / ".cache" / "waiter.lock"  # held by the turn-end hook that waits to wake Herdwright
AWAKE_PROBLEM_PATH = PROFILE_DIR / ".cache" / "awake-problem"  # why the keeper cannot hold the computer awake
CLOSED_WORK_STAMP_PATH = PROFILE_DIR / ".cache" / "closed-work-check.stamp"  # the day the closed-work check last started
ARM_STAMP_PATH = PROFILE_DIR / ".cache" / "hook-arm.stamp"  # touched by the Stop hook's arm step on every firing

RUNTIMES = ("claude", "opencode")  # an install runs on one of them, Herdwright and its workers alike: install_runtime()
RUNTIME_NAMES = {"claude": "Claude Code", "opencode": "OpenCode"}
# Claude Code workers: the model, effort ceiling and capacity live in <profile>/config/claude.json.
EFFORTS = hwlib.EFFORTS
# What the user may choose per runtime: the profile's file and its two keys. Herdwright ships no value for either
# and never fills one in: a key that is not set is not passed (model_choice()). Claude Code then runs the user's own
# default; OpenCode's server would pick a model of its own, so there a model must be chosen once (choose_opencode_model()).
# The user changes them by telling the assistant, who stores them with `bin/hw configure`.
MODEL_CONFIG = {"claude": (CLAUDE_CONFIG_PATH, ("model", "effort")), "opencode": (OPENCODE_CONFIG_PATH, ("model", "variant"))}
# The four steps of a task, each a hat, and the coordinator: the user may set a model and an effort or variant for
# each (`configure --step`), kept under "steps" in the runtime's config file. What a step lacks falls back to what is
# set for every session.
STEPS = ("plan", "build", "qa", "review", "analyst", "coordinator")
COORDINATOR = STEPS[-1]
# Claude Code's coordinator is the `claude` the user starts in Herdwright's home: its own choice reaches it through
# the project's local settings, which Claude Code reads at start. `max` is an effort of one session there, never a setting.
COORDINATOR_CLAUDE_SETTINGS = HW_HOME / ".claude" / "settings.local.json"
CLAUDE_SETTING = {"model": "model", "effort": "effortLevel"}
SESSION_ONLY_EFFORT = "max"
OPENCODE_MODEL = re.compile(r"[^/\s]+/\S+")  # provider/model
PROFILE_TEMPLATE = HW_HOME / "profile.template"
# Claude Code started with no model runs the user's own default. OpenCode does not: see choose_opencode_model().
# What applies to a choice the user has not made, per runtime: `configure` shows it per key, `start` in one line.
MODEL_UNSET = {
    "claude": {"model": "not set: Claude Code's own default applies", "effort": "not set: Claude Code's own default applies"},
    "opencode": {"model": "NOT SET: `bin/hw coordinator` asks for it, or --model <provider/model>", "variant": "not set: the model's default variant applies"},
}
NOTHING_SET = {
    "claude": "model and effort are Claude Code's own defaults",
    "opencode": "model NOT SET: `bin/hw coordinator` asks for it, or `bin/hw configure --model <provider/model>`",
}
NO_OPENCODE_MODEL = (
    "no model is set for OpenCode (config/opencode.json), and a session created without one runs whatever "
    "OpenCode's server picks, not the user's choice. Ask the user which model to use, then "
    "`bin/hw configure --model <provider/model>` (`bin/hw coordinator` asks for it when none is set)."
)
# Dialogs Claude Code can show before its first prompt, in the order it shows them.
# Claude Code documents no flag or setting that answers either one in advance (code.claude.com/docs/en/memory and
# /cli-reference, read 2026-11-11; dialogs observed on v2.1.322), so spawn answers them with key presses.
# - Folder trust: Herdwright created the worktree from a configured repo, so it accepts ("No, exit" is preselected).
# - External imports: a CLAUDE.md, here or in a parent folder, imports a file from outside the worktree. Herdwright declines
#   ("No, disable external imports" is preselected): the worktree's own instructions and their imports still load, only
#   files outside it are refused, so a folder the user never delegated cannot instruct the worker.
StartDialog = namedtuple("StartDialog", "name text keys note")  # text: what the screen shows; keys: the answer
START_DIALOGS = [
    StartDialog("folder trust", "Yes, I trust this folder", ["down", "enter"], "accepted"),
    StartDialog(
        "external CLAUDE.md imports", "No, disable external imports", ["enter"], "declined: instructions imported from outside the worktree are not loaded"
    ),
    # the one folder a worker is started with besides its worktree (claude_launch: --add-dir): a profile outside
    # Herdwright's home ($HW_PROFILE_DIR) is not covered by the trust of that home
    StartDialog("profile folder", "Yes, add it", ["down", "enter"], "accepted: the worker reads its brief and rules there"),
    # asked by `--resume` of a large or old session, when a restarted worker is started again; the second option
    StartDialog("resume question", "Resume full session as-is", ["down", "enter"], "the whole conversation is kept"),
    # folder trust as Claude Code words it for a repository new to it
    StartDialog("folder trust", "Yes, I trust this repository", ["down", "enter"], "accepted"),
]
# `claude --resume` of a conversation it cannot find looks ready for a moment, then exits (seen: about 1 s after herdr's idle)
RESTART_SETTLE_SECONDS = 10
INPUT_BOX_FOOTER = "shift+tab to cycle"  # under Claude Code's input box, which is not drawn while a dialog is up
# e.g. "You've hit your session limit · resets 3pm", "Usage limit reached · continuing automatically at …"
LIMIT_PATTERNS = [r"hit your \w+ limit", r"usage limit reached", r"limit reached\b.*\breset"]
# OpenCode V2 workers (`spawn runtime=opencode`), observed on v2.2.7. Each worker has its own server (`opencode serve`),
# because only a server started with the worker's OPENCODE_CONFIG_DIR loads its deny plugin and rules, and a `--standalone`
# TUI opens no port spawn could reach. The server is a background job of the worker's pane: OpenCode runs the worker's
# shell commands in the server, and a hat session is known by the pane that hosts its processes (hwemployee.process_pane).
# The TUI takes no model flag, so spawn creates the session through the server's API with the model and variant from
# <profile>/config/opencode.json and attaches the TUI to it. The TUI showed no dialog at start.
OPENCODE_START_TIMEOUT_MS = 180000
OPENCODE_SERVER_SECONDS = 60  # for the server to answer after `opencode serve`
OPENCODE_CANARY_SECONDS = 180  # for the one model turn that makes the canary call
# The coordinator on OpenCode (`bin/hw coordinator`): its own server too, so the canary runs in the very server and
# session Herdwright then works in, and the watcher has an address to wake it at. The session's shell commands carry
# COORDINATOR_ENV, the path of the record `start` checks before it lets the session act as Herdwright.
COORDINATOR_ENV = "HW_COORDINATOR"
# The repository section of the worker rules names Claude Code's files; this says what OpenCode reads instead.
OPENCODE_RULES_NOTE = """## You run on OpenCode

Where these rules name `CLAUDE.md`, `.claude/rules` or Claude Code settings: OpenCode reads the repository's `AGENTS.md`
files and its skills (`.opencode/skills`, `.claude/skills`) instead, and does not read `CLAUDE.md`.
"""

TASK_STATES = ["intake", "active", "waiting_user", "in_review", "pr_open", "parked", "done", "cancelled"]
SESSION_STATES = ["running", "waiting_user", "finished", "failed", "closed"]  # failed: never briefed (start checks)
OPEN_TASK_STATES = ["intake", "active", "waiting_user", "in_review", "pr_open", "parked"]
# How STATUS.md groups the open tasks; finished ones (done, cancelled) follow separately.
TASK_GROUPS = [("In progress", ["active", "waiting_user", "in_review"]), ("PR open", ["pr_open"]), ("Not started / parked", ["intake", "parked"])]
SCHEMA = """
CREATE TABLE IF NOT EXISTS tasks (
  id INTEGER PRIMARY KEY,
  title TEXT NOT NULL,
  ticket TEXT,  -- the tracker's id for this work, if it has one
  worktype TEXT,
  description TEXT,
  status TEXT NOT NULL DEFAULT 'intake',
  size TEXT,  -- normal: plan, build, qa, review; small: the build writes its own plan (hwlib.TASK_SIZES)
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
  id INTEGER PRIMARY KEY,
  task_id INTEGER NOT NULL REFERENCES tasks(id),
  repo TEXT NOT NULL,
  base TEXT NOT NULL,
  branch TEXT NOT NULL,
  worktree TEXT NOT NULL,
  agent TEXT NOT NULL,
  workspace_id TEXT,
  pane_id TEXT,
  claude_session_id TEXT,  -- the runtime's own session id (Claude Code's, or OpenCode's `ses_…`)
  pr_url TEXT,
  status TEXT NOT NULL DEFAULT 'running',
  external INTEGER NOT NULL DEFAULT 0,
  model TEXT,
  effort TEXT,
  brief TEXT,
  pr_state TEXT,  -- open | merged | closed, as last polled by the watcher
  pr_seen TEXT,  -- JSON {checks, review_decision, mergeable, at}: the watcher's last look at the PR, for `status`
  scratch TEXT,  -- per-session scratch folder in an in-place (non-git) project; removed on close
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS reserved_session_numbers (id INTEGER PRIMARY KEY);  -- reserve_session_number
CREATE TABLE IF NOT EXISTS questions (
  id INTEGER PRIMARY KEY,
  task_id INTEGER REFERENCES tasks(id),
  session_id INTEGER REFERENCES sessions(id),
  question TEXT NOT NULL,
  answer TEXT,
  status TEXT NOT NULL DEFAULT 'open',
  asked_at TEXT NOT NULL,
  answered_at TEXT,
  answered_by TEXT  -- NULL: the user's answer; 'herdwright': Herdwright's own (hwlib.HERDWRIGHT_ANSWER)
);
CREATE TABLE IF NOT EXISTS events (
  id INTEGER PRIMARY KEY,
  task_id INTEGER REFERENCES tasks(id),
  ts TEXT NOT NULL,
  kind TEXT NOT NULL,
  text TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS wake_events (  -- the watcher's wake queue (bin/lib/hw/reports.py)
  id INTEGER PRIMARY KEY AUTOINCREMENT,  -- an id is never used twice, also after its event is removed
  ts TEXT NOT NULL,
  text TEXT NOT NULL,
  shown INTEGER NOT NULL DEFAULT 0,  -- how often Herdwright was shown it; 0: not yet
  shown_at REAL NOT NULL DEFAULT 0,  -- epoch
  due_turn INTEGER NOT NULL DEFAULT 0,  -- the turn count at which an un-acked event is shown again
  acked INTEGER NOT NULL DEFAULT 0,
  wake TEXT  -- JSON: the receipt of the prompt that woke an OpenCode coordinator with it
);
CREATE TABLE IF NOT EXISTS watch_memory (  -- what the watcher remembers between looks, and the turn count (`turns`)
  key TEXT PRIMARY KEY,  -- a session id, `conductor`, `keep_awake`, `watching` or `turns`
  value TEXT NOT NULL  -- JSON
);
CREATE TABLE IF NOT EXISTS notified (item TEXT PRIMARY KEY);  -- what waits on the user that they were told of (notify_new)
"""


def now():
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def require_profile():
    if not (PROFILE_DIR / "profile.md").exists():
        die(f"no profile at {PROFILE_DIR}. Start `claude` in {HW_HOME} to run onboarding, or set HW_PROFILE_DIR.")


PROFILE_NAME = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")
REPO_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
FIRST_RUN_PROFILE = """# {name} — profile

Made by `bin/hw first-run` on {date}, without the onboarding interview: it grows from the user's answers (the `learn`
skill). The `onboarding` skill fills it in full when the user asks to set up their profile.

## Who
- Name: {name}.

## Herdwright housekeeping
- Profile branch: `profile/{name}`, kept local: Herdwright never pushes it.
"""


def first_run_note(record, from_hook):
    """What `start` says when there is no profile: ask one thing, a name, and let `first-run` make the profile."""
    then = "tell the user to quit and run `bin/hw coordinator` again" if record else "`bin/hw start` again, and ask them for a first task"
    return (
        f"FIRST RUN: there is no profile at {PROFILE_DIR}. Ask the user one thing: a short name for their profile branch "
        f"(lowercase letters, digits and hyphens, e.g. their first name). Then run `bin/hw first-run <name>`, then {then}. "
        "Run the `onboarding` skill only if the user asks for it." + (" Whatever the user's first message says, ask for the name first." if from_hook else "")
    )


def cmd_first_run(args):
    """first-run <name> — a new user's profile without the interview: branch profile/<name> made from `main` in
    Herdwright's checkout, the template's files copied to the profile (none it already holds, nor the template's example
    projects.json), a profile.md naming the user and the follow-the-repo rules.md; committed on that branch, not pushed."""
    if len(args) != 1 or len(args[0]) > 30 or not PROFILE_NAME.fullmatch(args[0]):
        die("usage: hw first-run <name>: a short name of lowercase letters, digits and hyphens, e.g. sam")
    name, branch = args[0], f"profile/{args[0]}"
    if (PROFILE_DIR / "profile.md").exists():
        die(f"there is a profile at {PROFILE_DIR} already: first-run is for a new user only (extend it with onboarding)")
    if hwlib.git(HW_HOME, "rev-parse", "--verify", "-q", f"refs/heads/{branch}").returncode == 0:
        die(f"branch {branch} exists already in {HW_HOME}: pick another name")
    inside = PROFILE_DIR.is_relative_to(HW_HOME.resolve())
    outside_profile = [".", f":(exclude){PROFILE_DIR.relative_to(HW_HOME.resolve())}"] if inside else ["."]
    if changes := hwlib.git(HW_HOME, "status", "--porcelain", "--", *outside_profile).stdout.rstrip():
        die(f"{HW_HOME} has changes outside the profile, which the switch to {branch} would carry along; commit or set them aside first:\n{changes}")
    if inside and any(hwlib.git(HW_HOME, "var", ident).returncode for ident in ("GIT_AUTHOR_IDENT", "GIT_COMMITTER_IDENT")):
        die(
            'git has no user name or email: run `git config --global user.name "Your Name"` and '
            f"`git config --global user.email you@example.com`, then `bin/hw first-run {name}` again"
        )
    rules = (HW_HOME / "templates" / "first-run-rules.md").read_text()
    for switch in (["switch", "-q", "main"], ["switch", "-q", "-c", branch]):
        if (r := hwlib.git(HW_HOME, *switch)).returncode:
            die(f"git {' '.join(switch)} failed in {HW_HOME}: {r.stderr.strip()}")
    for source in PROFILE_TEMPLATE.rglob("*"):
        relative = source.relative_to(PROFILE_TEMPLATE)
        target = PROFILE_DIR / relative
        if source.is_file() and not target.exists() and relative != Path("config/projects.json"):  # example repo: `repo add`
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
    (PROFILE_DIR / "profile.md").write_text(FIRST_RUN_PROFILE.format(name=name, date=now()[:10]))
    (PROFILE_DIR / "rules.md").write_text(rules)
    (PROFILE_DIR / "lessons.md").write_text((PROFILE_DIR / "lessons.md").read_text().replace("<name>", name))
    store_config(PROFILE_DIR / "config" / "settings.json", {"setup_pending": True})  # account checks, backup: onboarding
    kept = "outside this checkout, so not committed"
    if inside:
        hwlib.git(HW_HOME, "add", "--", str(PROFILE_DIR))
        r = hwlib.git(HW_HOME, "commit", "-q", "-m", f"Start the profile of {name}")
        kept = "committed there and not pushed" if r.returncode == 0 else f"NOT COMMITTED ({r.stderr.strip()}): commit it by hand"
    nxt = "tell the user to quit and run `bin/hw coordinator` again" if install_runtime() == "opencode" else "run `bin/hw start`"
    print(f"profile made at {PROFILE_DIR} on branch {branch}, {kept}.\nNext: {nxt}, then ask the user for a first task.")


# Before it was renamed, Herdwright was called Zed and named its files after that. A profile from then still carries
# those names; `start` and `coordinator` rename each one once (old name, new name).
OLD_LOCK_PATH = PROFILE_DIR / ".cache" / "zed.lock"
OLD_DB_SIDE_FILES = ("-journal",)  # what a crashed write leaves next to the database: it moves with the database only
OLD_LOCK_GUARD_PATH = OLD_LOCK_PATH.with_suffix(".guard")  # the empty file the old lock was serialised on: the new lock has its own
OLD_PLUGIN_FOLDERS = {"zed-deny": "hw-deny", "zed-pretool": "hw-pretool"}  # in an OpenCode config folder under .cache
OLD_SYNC_REF, SYNC_REF = "refs/zed/core-sync/", "refs/hw/core-sync/"  # hw-core-sync's sync point, a ref of the checkout
OLD_VARIABLES = "ZED_"


OLD_PROFILE_VARIABLE = OLD_VARIABLES + "PROFILE_DIR"


def non_interactive():
    """Whether Claude Code runs this session with nobody attending (`claude -p`, the SDK): it names its entry point
    `sdk-…` then and `cli` in a terminal (seen on 2.1.328; not in its documentation, so without the variable a
    session counts as attended, as it did before)."""
    return os.environ.get("CLAUDE_CODE_ENTRYPOINT", "").startswith("sdk")


def old_variables_note():
    """The old environment variables are not read; those still set are named. Only the profile's has a new name the
    user sets (the others are a worker session's own, set by spawn)."""
    stale = sorted(k for k in os.environ if k.startswith(OLD_VARIABLES))
    instead = " Set HW_PROFILE_DIR instead." if OLD_PROFILE_VARIABLE in stale else ""
    return [f"NOT READ: {', '.join(stale)} (the old names).{instead}"] if stale else []


def old_profile_variable_note():
    """What to do when no profile is found while the old variable still names one: that is an upgrade with the
    variable not renamed yet, not a new user, so nobody is onboarded into a second profile. None otherwise."""
    old = os.environ.get(OLD_PROFILE_VARIABLE)
    if not old or (PROFILE_DIR / "profile.md").exists():
        return None
    return (
        f"OLD VARIABLE, NO PROFILE: {OLD_PROFILE_VARIABLE}={old} is set and no longer read, and there is no profile at "
        f"{PROFILE_DIR}. Do not onboard. Tell the user to set HW_PROFILE_DIR to that folder and start again; run the "
        "`onboarding` skill only if they say there is no earlier profile."
    )


def old_coordinator():
    """The live session of the code from before the rename that holds this profile's old lock, or None. This session
    holding it (the code was upgraded under it) is not another coordinator."""
    try:
        h = json.loads(OLD_LOCK_PATH.read_text())
    except (FileNotFoundError, ValueError):  # empty or cut short by a crashed write: no holder (migrate_old_names drops it)
        return None
    if not isinstance(h, dict) or "pid" not in h or same_holder(h, me()):
        return None
    return h if holder_alive(h) else None


def old_lock_readable():
    try:
        return isinstance(json.loads(OLD_LOCK_PATH.read_text()), dict)
    except ValueError:
        return False


def old_coordinator_note(holder):
    return (
        f"OLD COORDINATOR STILL RUNNING: {OLD_LOCK_PATH} is held by a live session of the code from before the "
        f"rename to Herdwright ({describe(holder)}). Nothing was renamed, so that session keeps working, and this one "
        "does not act as Herdwright. Tell the user to close that session, then run this again."
    )


def tasks_in(database):
    """What a database file holds, for the user who has two: its number of tasks, or that it cannot be read."""
    try:
        with contextlib.closing(sqlite3.connect(f"file:{database}?mode=ro", uri=True)) as conn:
            has_tasks = conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'tasks'").fetchone()
            count = conn.execute("SELECT COUNT(*) FROM tasks").fetchone()[0] if has_tasks else 0
    except sqlite3.Error:
        return f"{database.name} could not be read"
    return f"{database.name} holds {count} task(s)"


def migrate_old_sync_ref():
    """Rename the sync point of the branch checked out here. A ref is the checkout's, not the profile's: only the
    branch checked out here is this checkout's own (git's other worktrees share the refs), and only a checkout that
    runs on its own `profile/` folder is the one being upgraded; with a profile elsewhere no ref is touched."""
    branch = hwlib.git(HW_HOME, "branch", "--show-current").stdout.strip()
    if not branch:
        return []
    old, new = OLD_SYNC_REF + branch, SYNC_REF + branch
    sha = hwlib.git(HW_HOME, "rev-parse", "--verify", "--quiet", old).stdout.strip()
    if not sha:
        return []
    if hwlib.git(HW_HOME, "rev-parse", "--verify", "--quiet", new).returncode == 0:
        return [
            f"OLD NAME LEFT ALONE: git refs {old} and {new} both exist; {new} is the one in use. "
            f"Once the old one is not needed, drop it: `git update-ref -d {old}`."
        ]
    if PROFILE_DIR != (HW_HOME / "profile").resolve():
        return [
            f"OLD NAME LEFT ALONE: git ref {old} ({sha[:9]}): the profile in use is outside this checkout, so no ref "
            f"of it is renamed. If this checkout's branch belongs to that profile, record its sync point under the "
            f"new name: `bin/hw-core-sync --mark {sha[:9]}`."
        ]
    hwlib.git(HW_HOME, "update-ref", new, sha)
    hwlib.git(HW_HOME, "update-ref", "-d", old)
    return [f"renamed git ref {old} to {new}"]


def migrate_old_database():
    """Rename the old database, with the side file a crashed write left next to it. Next to a new one it is left
    alone and both are reported with what they hold: which one is current is the user's call."""
    old, new = hwlib.OLD_DB_PATH, DB_PATH
    if not old.exists():
        return []
    if new.exists():
        return [
            f"OLD NAME LEFT ALONE: {old} and {new} both exist ({tasks_in(old)}; {tasks_in(new)} and is the one in use); "
            "keep the one that is current and delete the other."
        ]
    old.rename(new)
    for suffix in OLD_DB_SIDE_FILES:
        if old.with_name(old.name + suffix).exists():
            old.with_name(old.name + suffix).rename(new.with_name(new.name + suffix))
    return [f"renamed {old} to {new.name} (a profile from before the rename to Herdwright)"]


def migrate_old_names():
    """Rename what a profile created before the rename still calls by the old name; returns one line per thing
    renamed or left alone. An old name next to its new one is left alone and reported: which one is current is the
    user's call. Not for a profile whose old lock a live session still holds (`old_coordinator`): ask that first."""
    pairs = [(OLD_LOCK_PATH, LOCK_PATH)]
    for old_name, new_name in OLD_PLUGIN_FOLDERS.items():
        pairs += [(folder, folder.with_name(new_name)) for folder in sorted((PROFILE_DIR / ".cache").glob(f"**/plugins/{old_name}"))]
    notes = migrate_old_database()
    if OLD_LOCK_PATH.exists() and not old_lock_readable():  # renamed, it would read as a corrupt lock held by nobody known
        OLD_LOCK_PATH.unlink()
        notes.append(f"removed {OLD_LOCK_PATH} (the old lock, empty or cut short: it had no holder)")
    for old, new in pairs:
        if not old.exists():
            continue
        if new.exists():
            notes.append(f"OLD NAME LEFT ALONE: {old} and {new} both exist; keep the one that is current and delete the other.")
            continue
        old.rename(new)
        notes.append(f"renamed {old} to {new.name} (a profile from before the rename to Herdwright)")
    if OLD_LOCK_GUARD_PATH.exists():
        OLD_LOCK_GUARD_PATH.unlink()
        notes.append(f"removed {OLD_LOCK_GUARD_PATH} (the old lock's empty guard file)")
    return notes + migrate_old_sync_ref() + old_variables_note()


def db(factory=sqlite3.Connection):
    require_profile()
    hwlib.refuse_old_database("hw")
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    if not (ignore := DB_PATH.parent / ".gitignore").exists():  # git keeps none of what a program writes here (T536)
        ignore.write_text("*\n")
    hwlib.refuse_missing_database(DB_PATH)
    with open(DB_PATH.with_name("setup.lock"), "a") as setup:
        fcntl.flock(setup, fcntl.LOCK_EX)  # one process at a time creates and migrates: a column is looked for, then added
        conn = sqlite3.connect(DB_PATH, timeout=DB_WAIT_SECONDS, factory=factory)
        conn.row_factory = sqlite3.Row
        conn.executescript(SCHEMA)
        task_cols = [r["name"] for r in conn.execute("PRAGMA table_info(tasks)")]
        if "jira" in task_cols and "ticket" not in task_cols:  # the ticket id was once stored under one tracker's name
            conn.execute("ALTER TABLE tasks RENAME COLUMN jira TO ticket")
        cols = [r["name"] for r in conn.execute("PRAGMA table_info(sessions)")]
        # migrate DBs created before these columns existed
        for col, decl in [
            ("external", "INTEGER NOT NULL DEFAULT 0"),
            ("model", "TEXT"),
            ("effort", "TEXT"),
            ("brief", "TEXT"),
            ("pr_state", "TEXT"),
            ("scratch", "TEXT"),
            ("pr_seen", "TEXT"),
            ("summary", "TEXT"),
        ]:
            if col not in cols:
                conn.execute(f"ALTER TABLE sessions ADD COLUMN {col} {decl}")
        hwlib.ensure_session_schema(conn)
        conn.commit()  # what a migration wrote: the caller starts with no write open
    import_watcher_files(conn)
    import_record_files(conn)  # after: it needs how far the old watcher had read
    return conn


def reserve_session_number(conn):
    """The next session number, taken for good: one write reads it and records it, so two spawns at once get two. A spawn
    writes its session's row only once the agent is up, and one that fails leaves its number unused."""
    sid = conn.execute(
        "INSERT INTO reserved_session_numbers(id) SELECT MAX(COALESCE((SELECT MAX(id) FROM sessions), 0), "
        "COALESCE((SELECT MAX(id) FROM reserved_session_numbers), 0)) + 1"
    ).lastrowid
    conn.commit()
    return sid


def import_once(conn, paths, insert):
    """Take an old profile's files into the database: `insert(conn, those of `paths` that are there)` in one transaction,
    then each is renamed `<name>.imported`, never deleted. A stop in between imports them again, so `insert` adds
    nothing twice."""
    if found := [p for p in paths if p.exists()]:
        with conn:
            insert(conn, found)
        for path in found:
            set_aside(path)


def set_aside(path):
    """Rename an imported file; an earlier one of the name is never overwritten."""
    aside = path.with_name(path.name + ".imported")
    path.rename(aside if not aside.exists() else aside.with_name(f"{aside.name}-{int(time.time())}"))


def import_watcher_files(conn):
    """The wake queue and the watcher's memory of a profile from before the database held them."""
    paths = (WAKE_QUEUE_PATH, WATCH_STATE_PATH, WATCH_ALERTS_PATH)
    if not any(p.exists() for p in paths):
        return
    stop_old_watcher()
    stop_old_waiter()
    with open(WAKE_QUEUE_PATH.with_suffix(".guard"), "w") as guard:  # the lock the old code writes the queue under
        fcntl.flock(guard, fcntl.LOCK_EX)
        import_once(conn, paths, insert_watcher_files)


def end_process(pid):
    with contextlib.suppress(ProcessLookupError):  # already gone
        os.kill(pid, signal.SIGTERM)


def stop_old_watcher():
    """End a watcher of the old code: it writes the files nobody would read again. Only the holder of the watcher's lock
    is signalled, by a pid above 0."""
    deadline, stopped = time.monotonic() + 2, None  # 2 s for a watcher that just took the lock to write its pid
    while (pid := watcher_alive()) and pid != os.getpid() and time.monotonic() < deadline:
        if pid > 0 and pid != stopped:
            end_process(pid)
            stopped, deadline = pid, time.monotonic() + DB_WAIT_SECONDS
        time.sleep(0.05)


def waiting_hooks(path):
    """The pids of the turn-end hooks that have `path` open: lsof names them, and only a `hook arm` counts."""
    opened = subprocess.run([shutil.which("lsof") or "/usr/sbin/lsof", "-t", str(path)], capture_output=True, text=True, timeout=10)
    for pid in map(int, opened.stdout.split()):
        command = subprocess.run(["ps", "-o", "command=", "-p", str(pid)], capture_output=True, text=True, timeout=10).stdout
        if pid != os.getpid() and command.rstrip().endswith("hook arm"):
            yield pid


def stop_old_waiter():
    """End a turn-end hook of the old code that still waits: it reads and rewrites the queue file, and holds the lock
    that keeps the new hook and the typed wake out."""
    if not hwlib.flock_held(WAITER_LOCK_PATH):
        return
    with contextlib.suppress(OSError, subprocess.TimeoutExpired):  # no lsof: it ends once no work is tracked
        for pid in waiting_hooks(WAITER_LOCK_PATH):
            end_process(pid)


def insert_watcher_files(conn, paths):
    read, cut = {}, []
    for path in paths:
        try:
            read[path] = json.loads(path.read_text())
        except ValueError as e:  # cut short by a kill or a full disk: said once, and the rest is imported
            cut.append(f"STATE FILE CUT: {path.name} could not be read ({e}); kept as {path.name}.imported")
    queue, state, alerts = (read.get(p, {}) for p in (WAKE_QUEUE_PATH, WATCH_STATE_PATH, WATCH_ALERTS_PATH))
    conn.executemany(
        "INSERT OR IGNORE INTO wake_events(id, ts, text, shown, shown_at, due_turn, acked, wake) VALUES (?,?,?,?,?,?,?,?)",
        [
            (e["id"], e["ts"], e["text"], 0 if e.get("pending") else e.get("shown", 0), e.get("shown_at", 0), e.get("due_turn", 0), e["acked"],
             json.dumps(e["wake"]) if e.get("wake") else None)
            for e in queue.get("events", [])
        ],
    )  # fmt: skip
    if queue:  # the next id and the turn count carry on
        conn.execute("INSERT INTO sqlite_sequence SELECT 'wake_events', 0 WHERE NOT EXISTS (SELECT 1 FROM sqlite_sequence WHERE name='wake_events')")
        conn.execute("UPDATE sqlite_sequence SET seq=MAX(seq, ?) WHERE name='wake_events'", (queue.get("next", 1) - 1,))
    for said in cut:  # after the old events, so a notice takes a new id and never one of theirs
        conn.execute("INSERT INTO wake_events(ts, text) SELECT ?, ? WHERE NOT EXISTS (SELECT 1 FROM wake_events WHERE text=?)", (now(), said, said))
    memory = dict(alerts)
    for sid, snapshot in state.items():
        memory[sid] = memory.get(sid, {}) | {"state": snapshot}
    if WATCH_STATE_PATH in read:
        memory["watching"] = True  # not this profile's first watcher
    if queue:
        memory["turns"] = {"turn": queue.get("turn", 0), "running": queue.get("running", True)}
    conn.executemany("INSERT OR IGNORE INTO watch_memory VALUES (?,?)", [(key, json.dumps(value)) for key, value in memory.items()])


def import_record_files(conn):
    """The worker reports, spend ledger, suite passes and accepted leftovers of a profile from before the database held
    them, carried in once. `PRAGMA user_version` says how far that got: 1 committed, renames pending; 2 done, so what a
    worker of the old code writes afterwards is left alone."""

    def version():
        return conn.execute("PRAGMA user_version").fetchone()[0]

    if version() == 2:
        return
    profile = DB_PATH.parent.parent
    cache = profile / ".cache"
    ledger, accepted = profile / "db" / "spend.jsonl", cache / "crew-accepted.json"
    passes = [p for p in cache.glob("suite-passed/*") if not p.suffix]  # not the locks, nor what was imported
    logs = sorted(cache.glob("status/S*.log"))
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        if version() == 0:  # another command may have imported while this one waited
            insert_record_files(conn, ledger, passes, accepted, logs)
            conn.execute("PRAGMA user_version=1")
    for found in (ledger, accepted, *passes, *logs):
        with contextlib.suppress(FileNotFoundError):  # not there, or another command renamed it
            set_aside(found)
    conn.execute("PRAGMA user_version=2")
    conn.commit()


def insert_record_files(conn, ledger, passes, accepted, logs):
    cut = []  # what could not be read: said once, and the rest is imported
    for line in ledger.read_text(errors="replace").splitlines() if ledger.exists() else []:
        try:
            save_spend(conn, json.loads(line))
        except (ValueError, KeyError, TypeError, AttributeError):
            cut.append(ledger.name)
    for path in passes:
        record = path.read_text(errors="replace")
        try:
            json.loads(record)
        except ValueError:
            cut.append(path.name)
        else:
            conn.execute("INSERT OR IGNORE INTO suite_passes(tree, record) VALUES (?,?)", (path.name, record))
    try:
        for record in json.loads(accepted.read_text()) if accepted.exists() else []:
            conn.execute("UPDATE sessions SET leftover_accepted=? WHERE id=? AND leftover_accepted IS NULL", (json.dumps(record), record["session"]))
    except (ValueError, KeyError, TypeError):
        cut.append(accepted.name)
    for path in logs:
        named = re.fullmatch(r"S(\d+)", path.stem)
        if named and conn.execute("SELECT 1 FROM sessions WHERE id=? AND status!='closed'", (int(named[1]),)).fetchone():
            insert_unread_reports(conn, int(named[1]), path.read_bytes())
    if cut:
        said = f"OLD RECORDS CUT: {', '.join(dict.fromkeys(cut))} could not be read whole; each file is kept as <name>.imported"
        conn.execute("INSERT INTO wake_events(ts, text) VALUES (?,?)", (now(), said))


def insert_unread_reports(conn, sid, data):
    """The reports in a session's old status file that the watcher had not read. It kept a byte offset with a hash of
    those bytes, and before that a line count."""
    row = conn.execute("SELECT value FROM watch_memory WHERE key=?", (str(sid),)).fetchone()
    seen = json.loads(row[0]) if row else {}
    if "status_lines" in seen:
        offset = len(b"".join(data.splitlines(keepends=True)[: seen["status_lines"]]))
    else:
        offset, digest = seen.get("status_read", [0, None])
        offset = offset if hashlib.sha1(data[:offset]).hexdigest() == digest else 0
    for line in data[offset:].decode(errors="replace").splitlines():
        if not (match := re.match(r"(done|needs-decision|blocked):\s*(.*)", line.strip(), re.I)):
            continue
        kind, text, pr, qa = match[1].lower(), match[2], None, None
        if kind == "done":
            pr, qa = re.search(r";\s*pr=([^\s;]+)", text), re.search(r";\s*qa=(.*)", text)
            pr, qa = pr and pr[1], qa and qa[1].strip()
            text = re.split(r";\s*(?:pr|qa)=", text, maxsplit=1)[0].strip()
        conn.execute("INSERT INTO reports(session_id, kind, text, pr, qa, at) VALUES (?,?,?,?,?,?)", (sid, kind, text, pr, qa, now()))


def keep_daily_copy():
    """On the first start of a day, copy the database once it passes its check, then delete all but the newest
    DB_COPIES. A file that fails its check is not copied, so a good copy is never lost. Returns the start note when no
    copy could be made."""
    today = DB_COPIES_PATH / f"hw-{datetime.now():%Y-%m-%d}.db"
    if today.exists():
        return []
    partial = today.with_suffix(".part")  # renamed only once whole, so a cut-off copy never counts as the day's
    try:
        # its own connection: start's may hold an open write, which a copy through it waits on for ever
        # (Connection.backup retries without end); VACUUM INTO gives up after the busy timeout instead
        with contextlib.closing(sqlite3.connect(DB_PATH, timeout=DB_WAIT_SECONDS)) as source:
            check = source.execute("PRAGMA quick_check").fetchone()[0]
            if check == "ok":
                DB_COPIES_PATH.mkdir(parents=True, exist_ok=True)
                partial.unlink(missing_ok=True)
                source.execute("VACUUM INTO ?", (str(partial),))
    except sqlite3.DatabaseError as e:
        check = str(e)
    if check != "ok":
        return [
            f"THE TASK DATABASE {DB_PATH} failed its check, so no copy was made today; the latest copy is "
            f"{hwlib.latest_copy(DB_PATH) or 'none'}. Reason: {check}. Tell the user."
        ]
    partial.replace(today)
    for old in sorted(DB_COPIES_PATH.glob("hw-*.db"))[:-DB_COPIES]:  # named by date: the oldest first
        old.unlink()
    return []


def die(msg):
    print(f"hw: {msg}", file=sys.stderr)
    sys.exit(1)


def task_number(text):
    """The id of the task a command names as `T<number>` or `<number>`."""
    if not re.fullmatch(r"T?[0-9]+", text):
        die(f"'{text}' is not a task id: write T<number>")
    return int(text.lstrip("T"))


def run(cmd, check=True, cwd=None):
    r = subprocess.run(cmd, capture_output=True, text=True, cwd=cwd)
    if check and r.returncode != 0:
        die(f"command failed: {' '.join(cmd)}\n{r.stdout}{r.stderr}")
    return r
