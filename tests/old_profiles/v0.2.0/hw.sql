BEGIN TRANSACTION;
CREATE TABLE events (
  id INTEGER PRIMARY KEY,
  task_id INTEGER REFERENCES tasks(id),
  ts TEXT NOT NULL,
  kind TEXT NOT NULL,
  text TEXT NOT NULL
);
INSERT INTO "events" VALUES(1,1,'2026-01-01 00:00','created','Add the digest');
INSERT INTO "events" VALUES(2,2,'2026-01-01 00:00','created','Tidy the settings');
INSERT INTO "events" VALUES(3,1,'2026-01-01 00:00','question','Q1: Which day does the digest cover?');
INSERT INTO "events" VALUES(4,1,'2026-01-01 00:00','question','Q2: Should it mention parked tasks?');
INSERT INTO "events" VALUES(5,1,'2026-01-01 00:00','answer','Q1: The day before.');
INSERT INTO "events" VALUES(6,1,'2026-01-01 00:00','note','Started on the digest.');
INSERT INTO "events" VALUES(7,NULL,'2026-01-01 00:00','note','A note about no task.');
CREATE TABLE questions (
  id INTEGER PRIMARY KEY,
  task_id INTEGER REFERENCES tasks(id),
  session_id INTEGER REFERENCES sessions(id),
  question TEXT NOT NULL,
  answer TEXT,
  status TEXT NOT NULL DEFAULT 'open',
  asked_at TEXT NOT NULL,
  answered_at TEXT
, delivered_at TEXT);
INSERT INTO "questions" VALUES(1,1,NULL,'Which day does the digest cover?','The day before.','answered','2026-01-01 00:00','2026-01-01 00:00','2026-01-01 00:00');
INSERT INTO "questions" VALUES(2,1,NULL,'Should it mention parked tasks?',NULL,'open','2026-01-01 00:00',NULL,NULL);
CREATE TABLE sessions (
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
, summary TEXT, hat TEXT, verdict TEXT, verdict_tree TEXT, plan TEXT, core_start TEXT);
INSERT INTO "sessions" VALUES(1,1,'demo','main','story/abc-1-digest','/saved/demo-repo/.worktrees/abc-1','build-t1',NULL,NULL,NULL,'https://example.invalid/demo/pull/1','closed',0,'claude-test','high',NULL,'merged',NULL,NULL,'2026-01-01 00:00','2026-01-01 00:00',NULL,'build',NULL,NULL,NULL,NULL);
INSERT INTO "sessions" VALUES(2,1,'demo','main','story/abc-1-digest','/saved/demo-repo/.worktrees/abc-1','review-t1',NULL,NULL,NULL,NULL,'closed',0,NULL,NULL,NULL,NULL,NULL,NULL,'2026-01-01 00:00','2026-01-01 00:00',NULL,'review','clean','0000000000000000000000000000000000000000',NULL,NULL);
CREATE TABLE tasks (
  id INTEGER PRIMARY KEY,
  title TEXT NOT NULL,
  ticket TEXT,  -- the tracker's id for this work, if it has one
  worktype TEXT,
  description TEXT,
  status TEXT NOT NULL DEFAULT 'intake',
  size TEXT,  -- normal: plan, build, qa, review; small: the build writes its own plan (hwlib.TASK_SIZES)
  token_cap INTEGER,  -- tokens (all four kinds) the task may use before the watcher stops it and asks; NULL: no cap
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
INSERT INTO "tasks" VALUES(1,'Add the digest','ABC-1','story','Summarise the day''s work.','intake','normal',NULL,'2026-01-01 00:00','2026-01-01 00:00');
INSERT INTO "tasks" VALUES(2,'Tidy the settings',NULL,NULL,NULL,'parked','small',NULL,'2026-01-01 00:00','2026-01-01 00:00');
COMMIT;
