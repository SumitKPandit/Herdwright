// Run by Electron from window.test.ts (T422 round 2): the built window with a stubbed bridge, one load per scenario,
// each scenario's probe run in the page. Prints one line, "RESULT <json>" (scenario name to what its probe saw), and quits.
import { app, BrowserWindow } from "electron";
import { cpSync, mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { guardNavigation } from "../../dist/main/navigation.js";
import { renderCardText, renderReply } from "../../dist/main/reply.js";

process.on("unhandledRejection", (error) => { console.log("ERROR " + (error?.stack ?? error)); app.exit(1); });
setTimeout(() => { console.log("ERROR timed out"); app.exit(1); }, 300_000).unref();
const RENDERER = join(import.meta.dirname, "..", "..", "dist", "renderer");
const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

const reply = (text) => ({ type: "reply", text, html: renderReply(text) });
const PROSE = "Both workers are started. The export is building and the retries are being planned, and I will tell you "
  + "when either needs a decision from you. Nothing else is waiting on you right now, so this is a good moment to read "
  + "the plan for the board's new column and to say whether the order of its steps is the one you want.";
const QUESTION = "```question\nInclude deleted mentions?\n* Exclude them: the ticket says active mentions\n- Include them: complete export\n```";
const PLAN = "# Plan: add retries to the Slack sync\n\n## Steps\n\n1. Add the retry test.\n2. Retry three times.";
const TABLE = "| Step | What it does, in a sentence long enough to need the room this column has | Time |\n|---|---|---|\n"
  + "| 1 | Add the retry test that fails until the sync retries a dropped request three times | 30 min |\n"
  + "| 2 | Retry three times with a growing wait, then report the failure on the card | 20 min |";
const NEXT = "Bring me the next thing that needs me, from the app.";
const BROUGHT = "1 of 2 · T423 · plan to approve: Add retries to the Slack sync\n\n```plan T423\n```\n\n"
  + "```question Q1240\nRetry on every error?\n* Only timeouts: a 4xx will not pass on retry\n- Every error: simpler\n```\n\n```approve T423\n```";
const idle = { type: "state", state: "idle" };
const wakeReplies = [idle, { type: "turn", wake: true }, reply("Started S1590 on T423."), idle, { type: "turn", wake: true }, reply("T422 review is clean; QA is next."), idle];
const permission = { type: "permission", request: { id: "p1", tool: "Bash", input: "git push" } };
const said = (id, text, queued = false) => ({ type: "user", id, text, queued });
const card = (task, kind, text, since = "2026-12-16 00:20") => ({ task, kind, text, url: null, since });
const working = { type: "state", state: "working" };
const step = (s) => ({ type: "step", step: s });
const bash = (command) => ({ kind: "tool", tool: "Bash", detail: command });
const LONG = "bin/hw status T428 && git -C ../mention log --oneline -20 -- app/src/renderer/chat.ts app/src/renderer/inbox-view.ts app/src/main/coordinator/claude-code.ts";
const task = (n, title, extra = {}) => ({ task: `T${n}`, title, ticket: null, marks: [], running: false, tokens: null, not_counted: null, ...extra });
const LONG_TITLE = "A title long enough to need its full words on hover, as it does not fit on two lines of a narrow card in the pane";
const COLUMNS = [
  { name: "Backlog", finished: false, more: 0, cards: [task(30, "Export mentions as CSV")] },
  { name: "Planning", finished: false, more: 0, cards: [task(31, "Retry the Slack sync")] },
  { name: "Building", finished: false, more: 0, cards: [task(12, "Widget", { running: true, ticket: "PROJ-12", tokens: "1.2M", marks: ["analysis"], not_counted: "Tokens of S3 are not counted." }),
    task(13, "Search filters"), task(14, LONG_TITLE), task(15, "Alerts page"), task(16, "Login audit"), task(17, "Digest disclosure label")] },
  { name: "Verifying", finished: false, more: 0, cards: [task(18, "Report export", { marks: ["review also running"] })] },
  { name: "Reviewing", finished: false, more: 0, cards: [] },
  { name: "Done", finished: true, more: 3, cards: [task(9, "Landing page"), task(8, "Board tokens")] },
];
const MOVED = COLUMNS.map((c) => c.name === "Building" ? { ...c, cards: c.cards.filter((t) => t.task !== "T13") }
  : c.name === "Reviewing" ? { ...c, cards: [task(13, "Search filters")] } : c); // T13 moved on to Reviewing
const T12_QUESTION = card("T12", "question", "Q7 (Engineering): Which base branch should the widget start from?");
const session = (s, hat, state = "running") => ({ session: s, task: "T12", title: "Widget", hat, state });
// T501: the team chat's stand-ins for /chat.json and /chat/T<n>.json (a date long ago, so a time always reads as a date)
const chatPost = (n, replies, last) => ({ id: n * 100, reply_to: null, speaker: "coordinator", name: "Zed", colour: null, text: `T${n} · Task ${n}`, at: "2026-01-05 09:30:00", task: `T${n}`, replies, last_reply: last });
const chatReply = (id, post, speaker, name, colour, text) => ({ id, reply_to: post, speaker, name, colour, text, at: "2026-01-05 10:05:00" });
const { task: _t, replies: _r, last_reply: _l, ...post1 } = chatPost(1, 0, null);
const { task: _t2, replies: _r2, last_reply: _l2, ...post2 } = chatPost(2, 0, null);
const CHAT = [chatPost(1, 12, "2026-01-05 11:00:00"), chatPost(2, 1, "2026-01-05 10:05:00"), chatPost(3, 0, null)];
const THREADS = {
  "/chat/T1.json": [post1, chatReply(101, 100, "maya", "Maya", "teal", "Starting on the guard."), chatReply(102, 100, "coordinator", "Zed", null, "Merged story/x into main.")],
  "/chat/T2.json": [post2, chatReply(201, 200, "iris", "Iris", "violet", "Found a problem in the retry.")],
};
const openChat = [["press", "#team-chat-rows .row"]];
const teammateSession = (s, hat, teammate, colour, state = "running", face = {}) => ({ ...session(s, hat, state), teammate, colour, ...face }); // /workers.json in team mode (T501)
const opener = [idle, said(1, "Where are we?"), { type: "turn", wake: false }, reply(PROSE), idle];
const starting = { type: "state", state: "starting" };
const TAKEN = "NOT THE ACTIVE HERDWRIGHT: the lock is held by another live session.";
const firstAnswer = [starting, working, { type: "turn", wake: false }, working, reply("Good morning. Nothing needs you."), idle]; // the opening turn, start to ready
const ended = { type: "state", state: "ended" };
const FAILED = { type: "notice", text: "bin/hw coordinator --serve ended before it opened a session.", takeOver: false };
const model = { type: "model", model: "Fable 5.2", effort: "high", context: 44 }; // T428: past 40%, so its context part is marked
const CHOICES = [ // T455: as the driver gives Claude Code's list
  { value: "claude-fable-5-2", name: "Fable 5.2", description: "Most capable", efforts: ["low", "medium", "high", "xhigh"] },
  { value: "claude-opus-5-5", name: "Opus 5.5", description: "Deep work", efforts: ["low", "medium", "high"] },
  { value: "claude-haiku-5-5", name: "Haiku 5.5", description: "Fastest", efforts: [] },
];

// T487: what `bin/hw configure --json` and `bin/hw team list --json` hold, as the stub bridge answers the Settings page
const STEPS = ["plan", "build", "qa", "review", "analyst", "coordinator"];
const LEVELS = { junior: { model: "claude-haiku-5-5", effort: null }, mid: { model: "claude-opus-5-5", effort: "high" }, senior: { model: null, effort: null } };
const OWN = { open_steps: [], last_active: false, skills: [], tokens_this_month: null, traits: [], face: null, face_image: null, card_by_hand: false };
// T510: Maya used 1.2M this month in three tasks; Ben used 700 in seven (the panel shows the newest five)
const MAYA_MONTH = { input: 4000, output: 500, cache_read: 1200000, cache_write: 0, total: 1204500,
  tasks: [{ task: 510, title: "Team card cost", tokens: 1000500 }, { task: 502, title: "Token count fix", tokens: 200000 }, { task: 497, title: "Roster nits", tokens: 4000 }] };
const BEN_MONTH = { input: 700, output: 0, cache_read: 0, cache_write: 0, total: 700,
  tasks: [107, 106, 105, 104, 103, 102, 101].map((task) => ({ task, title: `Task ${task}`, tokens: 100 })) };
const SETTINGS = {
  state: { runtime: "claude", choice_keys: ["model", "effort"], efforts: ["low", "medium", "high", "xhigh", "max"],
    every_session: { model: "claude-fable-5-2", effort: "xhigh" }, steps: Object.fromEntries(STEPS.map((name) => [name, { model: null, effort: null }])),
    levels: structuredClone(LEVELS), level_problems: [],
    max_sessions: 12, plan_approval: true, team_mode: true, go_aheads: { auto_merge: true, auto_plan_approval: true, core_sync_after_merge: true },
    notes: { coordinator: "The coordinator's choice holds from its next start.", team_mode: "team mode on" } },
  team: { teammates: [
    { slug: "maya", name: "Maya", colour: "teal", seniority: "senior", roles: ["build", "qa"], status: "active", model: null, effort: null, ...OWN, tokens_this_month: MAYA_MONTH, level_model: null, level_effort: null },
    { slug: "ben", name: "Ben", colour: "orange", seniority: "mid", roles: ["review"], status: "active", model: "claude-opus-5-5", effort: "high", ...OWN, tokens_this_month: BEN_MONTH, level_model: "claude-opus-5-5", level_effort: "high" },
    { slug: "iris", name: "Iris", colour: "notacolour", seniority: "mid", roles: ["plan"], status: "paused", model: null, effort: null, ...OWN, level_model: "claude-opus-5-5", level_effort: "high" }],
    problems: [], former: [], roles: ["analyst", "build", "plan", "qa", "review"], all_roles_word: "all",
    trait_names: ["warm", "dry", "direct", "concise", "curious", "careful", "encouraging", "playful"], max_traits: 3,
    user_skills: ["hallmark", "notes", "sketch"] }, // T508: installed at user level, no hat follows them
};
// T508: Maya has one offered skill; Ben's file names plan-change, a hat's, which is kept and not offered
const SKILLS = { ...SETTINGS, team: { ...SETTINGS.team, teammates: [
  { ...SETTINGS.team.teammates[0], skills: ["hallmark"] },
  { ...SETTINGS.team.teammates[1], skills: ["plan-change"] },
  SETTINGS.team.teammates[2]] } };
// T489: a team with a teammate on a step, one who is leaving, one idle and a former teammate
const BUSY_TEAM = { ...SETTINGS.team, teammates: [
  { ...SETTINGS.team.teammates[1], open_steps: [{ task: 21, hat: "build" }], seniority: "mid", model: null, effort: null },
  { ...SETTINGS.team.teammates[0], status: "leaving", open_steps: [{ task: 22, hat: "qa" }] },
  SETTINGS.team.teammates[2]], former: [{ slug: "zoe", name: "Zoe", colour: "#7a5af8", seniority: "junior" }] };
const LAST_TEAM = { ...SETTINGS.team, teammates: [{ ...SETTINGS.team.teammates[0], last_active: true }] };
// T488: the Team page reads the same answer; the coordinator's own choice is in `steps.coordinator`, its name is the assistant's
const TEAM = {
  state: { ...SETTINGS.state, steps: { ...SETTINGS.state.steps, coordinator: { model: "sonnet", effort: "high" } } },
  team: { ...SETTINGS.team, teammates: [
    { ...SETTINGS.team.teammates[0], skills: ["plan-change", "implement-change"] },
    SETTINGS.team.teammates[1],
    SETTINGS.team.teammates[2]] }, // Iris: the colour word "notacolour", which the browser cannot read
};
const none = { ...SETTINGS.team, teammates: [] };
const TINY_FACE = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII=";
const FACES = { ...TEAM, team: { ...TEAM.team, teammates: [
  { ...SETTINGS.team.teammates[0], traits: ["direct", "concise"], face: 17 },
  { ...SETTINGS.team.teammates[1], face_image: TINY_FACE, face: 3 },
  SETTINGS.team.teammates[2]] } };
// T496: the mid level holds an effort the runtime refuses; `configure --json` still answered, with the problem
const STALE_LEVEL = { ...SETTINGS, state: { ...SETTINGS.state, levels: { ...LEVELS, mid: { model: "claude-opus-5-5", effort: "turbo" } },
  level_problems: [{ level: "mid", key: "effort", value: "turbo", problem: "'turbo' is not an effort of Claude Code: low, medium, high, xhigh, max" }] } };
const openTeam = [["press", "#team-rows .row"]];
const WORDS = "Claude Code keeps the effort 'max' for one session only, never as a setting";
const openSettings = [["press", "#settings-open"]];
const openGroup = (group) => [...openSettings, ["press", `#settings-groups [data-group='${group}']`]];
// T508: Levels sits in the collapsed Advanced fold under the group list: press the fold, then Levels
const openLevels = [...openSettings, ["press", "#settings-groups .fold summary"], ["press", "#settings-groups [data-group='levels']"]];

/** Each scenario: what the board and the coordinator say, then a probe (page script) whose value is the result. */
const SCENARIOS = {
  reading: { events: opener, probe: "probe.reading()" },
  queued: {
    events: [idle, said(1, "Count to five."), { type: "turn", wake: false }, { type: "state", state: "working" },
      said(2, "And then stop.", true), reply("1 2 3 4 5"), { type: "delivered", id: 2 }, idle],
    probe: "probe.turns()",
  },
  wakeAfterUser: {
    events: [idle, { type: "turn", wake: true }, reply("one"), reply("two"), said(1, "Hi.", true), reply("three"), idle],
    probe: "probe.turns()",
  },
  twoReplies: { events: [idle, said(1, "Count."), { type: "turn", wake: false }, reply("First."), reply("Second."), idle], probe: "probe.turns()" },
  questionNotSent: { events: [idle, said(1, "Ask me."), { type: "turn", wake: false }, reply(QUESTION), idle], sends: false, probe: "probe.ownAnswer('my words')" },
  // T452: a reply's question answered by real input (a press, keys), as the OS sends it
  questionClick: { events: [idle, said(1, "Ask me."), { type: "turn", wake: false }, reply(QUESTION), idle], input: [["press", ".question .option.recommended button"]], probe: "window.sent" },
  questionKeys: { events: [idle, said(1, "Ask me."), { type: "turn", wake: false }, reply(QUESTION), idle], input: [["tabTo", ".question .option button"], ["key", "Enter"]], probe: "probe.keyed()" },
  questionTyped: { events: [idle, said(1, "Ask me."), { type: "turn", wake: false }, reply(QUESTION), idle],
    input: [["press", ".question textarea"], ["type", "my words"], ["press", ".question [data-own]"]], probe: "window.sent" },
  questionSent: { events: [idle, said(1, "Ask me."), { type: "turn", wake: false }, reply(QUESTION), idle], probe: "probe.ownAnswer('my words')" },
  permission: {
    events: [idle, said(1, "Push it."), { type: "turn", wake: false }, { type: "state", state: "working" },
      { type: "permission", request: { id: "p1", tool: "Bash", input: "git push" } }],
    probe: "probe.header()",
  },
  newReply: {
    workers: [session("S40", "build")], select: "#worker-rows .row",
    events: [idle, { type: "turn", wake: false }, reply("The review found two small things."), idle],
    probe: "probe.newMark()",
  },
  empty: { events: [idle], probe: "probe.empty()" },
  names: { events: opener, probe: "probe.names()" },
  hidden: { count: 1, hidden: true, width: 720, events: opener, probe: "probe.bars()" },
  hiddenConversation: { hidden: true, width: 720, events: opener, probe: "probe.top()" },
  contrastLight: { count: 2, events: [...opener, model, { type: "permission", request: { id: "p1", tool: "Bash", input: "ls" } }], probe: "probe.contrast()" },
  contrastDark: { theme: "dark", count: 2, events: [...opener, model, { type: "permission", request: { id: "p1", tool: "Bash", input: "ls" } }], probe: "probe.contrast()" },
  send720: { width: 720, events: opener, probe: "probe.send()" },
  send1360: { events: opener, probe: "probe.send()" },
  modelLight720: { width: 720, events: [...opener, model], probe: "probe.modelLine()" },
  modelLight1360: { events: [...opener, model], probe: "probe.modelLine()" },
  modelDark720: { theme: "dark", width: 720, events: [...opener, model], probe: "probe.modelLine()" },
  modelDark1360: { theme: "dark", events: [...opener, model], probe: "probe.modelLine()" },
  pickerOpen: { choices: CHOICES, events: [...opener, model], probe: "probe.pickerOpen()" },
  pickerSwitch: { choices: CHOICES, events: [...opener, model], probe: "probe.pickerSwitch()" },
  pickerNoEffort: { choices: CHOICES, events: [...opener, model], probe: "probe.pickerNoEffort()" },
  pickerWaiting: { choices: CHOICES, events: [...opener, model, { type: "model-waiting", waiting: "Opus 5.5 · high" }], probe: "probe.pickerLine()" },
  pickerApplied: { choices: CHOICES, events: [...opener, model, { type: "model-waiting", waiting: "Opus 5.5 · high" }, { type: "model-waiting", waiting: null }], probe: "probe.pickerLine()" },
  pickerWidth: { choices: CHOICES, events: [...opener, model], probe: "probe.pickerWidth()" }, // T519
  pickerFootReplying: { choices: CHOICES, events: [...opener, model, working], probe: "probe.pickerFoot()" },
  pickerFootIdle: { choices: CHOICES, events: [...opener, model, working, idle], probe: "probe.pickerFoot()" },
  pickerNone: { events: [...opener, model], probe: "probe.pickerLine()" },
  stateWaiting720: { assistant: "Juniper", width: 720, events: [idle, permission], probe: "probe.top()" },
  stateWaiting1360: { assistant: "Juniper", events: [idle, permission], probe: "probe.top()" },
  stateIdle720: { assistant: "Juniper", width: 720, events: [idle], probe: "probe.top()" },
  activityLog: { events: [...opener, ...opener.slice(1), ...opener.slice(1), ...wakeReplies], probe: "probe.activity()" }, // long enough to scroll
  table: { width: 720, events: [idle, said(1, "Plan?"), { type: "turn", wake: false }, reply(TABLE), idle], probe: "probe.table()" },
  spacing: { workers: [session("S40", "build")], events: [idle], probe: "probe.spacing()" },
  launching: { events: [idle, { type: "turn", wake: false }, { type: "state", state: "working" }], probe: "probe.empty()" },
  boardColumns: { columns: COLUMNS, events: [idle], probe: "probe.board()" }, // not "board": each scenario writes <name>.js beside board.js
  boardCurrent: { columns: COLUMNS, next: MOVED, events: [idle], probe: "probe.boardCurrent()" },
  boardDown: { columns: COLUMNS, fails: true, events: [idle], probe: "probe.boardDown()" },
  board1360: { columns: COLUMNS, events: [idle], probe: "probe.boardLayout()" },
  board720: { columns: COLUMNS, width: 720, events: [idle], probe: "probe.boardLayout()" },
  board1360Hidden: { columns: COLUMNS, hidden: true, events: [idle], probe: "probe.boardLayout()" },
  board720Hidden: { columns: COLUMNS, hidden: true, width: 720, events: [idle], probe: "probe.boardLayout()" },
  boardContrastLight: { columns: COLUMNS, events: [idle], probe: "probe.boardContrast()" },
  boardContrastDark: { theme: "dark", columns: COLUMNS, events: [idle], probe: "probe.boardContrast()" },
  taskDetail: { columns: COLUMNS, board: [T12_QUESTION], workers: [session("S40", "build")], events: [idle], probe: "probe.taskDetail('T12')" },
  taskTwoSessions: { columns: COLUMNS, workers: [session("S40", "review"), session("S41", "qa", "waiting_user")], events: [idle], probe: "probe.taskDetail('T12', 'S41')" },
  taskNoSession: { columns: COLUMNS, workers: [session("S40", "build")], events: [idle], probe: "probe.taskDetail('T9')" },
  // T509: the Pins section of a task's detail, in team mode; a pin is applied to a copy the next read shows, as the commands would
  taskPins: { columns: COLUMNS, workers: [session("S40", "build")], teamMode: true, settings: SETTINGS, pins: [{ task: "T12", hat: "build", teammate: "maya", outcome: "pick", reason: "pinned: build of T12 was given to Maya" }],
    events: [idle], probe: "probe.pins('T12')" },
  taskPinsHeld: { columns: COLUMNS, workers: [session("S40", "build")], teamMode: true, settings: SETTINGS, probe: "probe.pins('T12', 'keep')", events: [idle],
    pins: [{ task: "T12", hat: "build", teammate: "maya", outcome: "pick", reason: "pinned: build of T12 was given to Maya" },
      { task: "T12", hat: "qa", teammate: "zoe", outcome: "refuse", reason: "no teammate zoe (hw team list)" }] },
  taskPinRefused: { columns: COLUMNS, workers: [session("S40", "build")], teamMode: true, settings: SETTINGS, refusePin: "refused: Ben built T12: nobody reviews their own build", events: [idle], probe: "probe.pins('T12', 'refuse')" },
  taskPinsOff: { columns: COLUMNS, workers: [session("S40", "build")], teamMode: false, settings: SETTINGS, events: [idle], probe: "probe.pins('T12', 'none')" },
  taskFocus: { columns: COLUMNS, workers: [session("S40", "build")], events: [idle], probe: "probe.taskFocus('T12')" },
  noBoardLink: { events: [idle], probe: "probe.noBoardLink()" },
  // T430: the status line under the sent message (plan, D1 A, D3 1, D4)
  lineAfterSend: { events: [idle, said(1, "hello"), working, { type: "turn", wake: false }, working], probe: "probe.line()" },
  lineSteps: { events: [idle, said(1, "hello"), working, { type: "turn", wake: false }, working, step({ kind: "thinking" }), step(bash("ls"))], probe: "probe.line()" },
  lineLong: { width: 720, events: [idle, said(1, "hello"), working, { type: "turn", wake: false }, working, step(bash(LONG))], probe: "probe.line()" },
  linePermission: { events: [idle, said(1, "Push it."), working, { type: "turn", wake: false }, working, step(bash("git push")), permission], probe: "probe.line()" },
  linePermissionAnswered: { events: [idle, said(1, "Push it."), working, { type: "turn", wake: false }, working, step(bash("git push")), permission,
    { type: "permission-closed", id: "p1" }, step({ kind: "tool", tool: "Read", detail: "a.md" })], probe: "probe.line()" },
  lineAfterReply: { events: [idle, said(1, "hello"), working, { type: "turn", wake: false }, working, reply("Looking."), step(bash("ls"))], probe: "probe.line()" },
  lineEnded: { events: [idle, said(1, "hello"), working, { type: "turn", wake: false }, working, reply("Done."), idle], probe: "probe.line()" },
  lineQueuedRunning: { events: [idle, said(1, "Count."), working, { type: "turn", wake: false }, working, said(2, "Stop.", true), reply("1 2 3")], probe: "probe.line()" },
  // the reply comes before the second message: one after it lands below it (T432), and the line is the chat's last item (D4)
  lineQueued: { events: [idle, said(1, "Count."), working, { type: "turn", wake: false }, working, reply("1 2 3"), said(2, "Stop.", true),
    { type: "delivered", id: 2 }, working, { type: "turn", wake: false }, working], probe: "probe.line()" },
  lineWake: { events: [idle, { type: "turn", wake: true }, working, step(bash("bin/hw status"))], probe: "probe.line()" },
  scrolled: { events: [...opener, ...opener.slice(1), ...opener.slice(1), ...opener.slice(1)], probe: "probe.scrolled()" },
  // T436: the start screen until the assistant can answer (Story 1), a failed start (Story 2), a long one (Story 3)
  startOpen: { assistant: "Juniper", events: [], probe: "probe.start()" },
  startOpening: { events: [starting, working, { type: "turn", wake: false }, working], probe: "probe.start()" }, // was lineOpening: the opening turn now shows here
  startDoing: { events: [starting], then: [{ type: "turn", wake: false }, step({ kind: "tool", tool: "Read", detail: "manual.md" }), step(bash("bin/hw status")), reply("Good morning.")], probe: "probe.startDoing()" },
  startReady: { events: firstAnswer, probe: "probe.opened()" },
  startPermission: { events: [starting, working, { type: "turn", wake: false }, working, step(bash("git push")), permission], probe: "probe.opened()" }, // Q1267
  startReloaded: { ready: { ready: true }, events: [], probe: "probe.opened()" },
  startLight: { events: [starting], probe: "probe.startContrast()" },
  startDark: { theme: "dark", events: [starting], probe: "probe.startContrast()" },
  startEnded: { events: [starting, FAILED, ended], probe: "probe.start()" },
  startEndedDark: { theme: "dark", events: [starting, FAILED, ended], probe: "probe.startContrast()" },
  startStopped: { ready: { stopped: true, problem: "bin/hw runtime failed: hw: settings.json is not JSON" }, events: [], probe: "probe.start()" },
  startAgain: { events: [starting, FAILED, ended], then: firstAnswer, probe: "probe.startAgain()" },
  startAgainStopped: { events: [starting, FAILED, ended], again: { stopped: true, problem: "bin/hw runtime failed: hw: settings.json is not JSON" }, then: [], probe: "probe.startAgain()" },
  // the new coordinator answers before startAgain does (addendum 1)
  startAgainEarly: { ready: { stopped: true, problem: "bin/hw runtime failed: hw: settings.json is not JSON" }, events: [], early: firstAnswer, probe: "probe.startAgainEarly()" },
  startAnyway: { events: [starting, FAILED, ended], sends: false, probe: "probe.startAnyway()" },
  startLate: { soon: true, events: [starting, { type: "turn", wake: false }], then: [step(bash("bin/hw start"))], probe: "probe.startLate()" },
  startLateFailed: { soon: true, events: [starting], then: [FAILED, ended], probe: "probe.startLate()" },
  // T436: what a start must keep (plan, "Existing behaviour to protect")
  startFirstAnswer: { events: firstAnswer, probe: "probe.turns()" },
  startTakeOver: { events: [starting, working, { type: "notice", text: TAKEN, takeOver: true }, ...firstAnswer.slice(2)], probe: "probe.turns()" },
  noProfile: { ready: { view: "setup" }, events: [], probe: "probe.screens()" },

  // T434: the count beside the name (D2), a brought plan with its decision and approval (D3), a permission in the chat (D4)
  needsCount: { count: 3, events: [idle], probe: "probe.needsCount()" },
  needsNone: { count: 0, events: [idle], probe: "probe.needsCount()" },
  // T501: the Workers heading, its note and its rows as they are with team mode off
  workersToday: { workers: [session("S40", "build"), session("S41", "qa", "waiting_user")], events: [idle], probe: "probe.workersToday()" },
  workersNone: { events: [idle], probe: "probe.workersToday()" },
  // T501: the sidebar in team mode: Teammates with a letter circle, name, activity and task; the Team chat entry
  teamSidebar: { teamMode: true, workers: [teammateSession("S40", "build", "Maya", "teal"), teammateSession("S41", "review", "Iris", "violet", "waiting_user"), session("S42", "qa")], events: [idle], probe: "probe.workersToday()" },
  teamSidebarFaces: { teamMode: true, workers: [teammateSession("S40", "build", "Maya", "teal", "running", { face: 17, face_image: null }), teammateSession("S41", "review", "Ben", "orange", "running", { face: null, face_image: TINY_FACE }), teammateSession("S42", "plan", "Iris", "violet")], events: [idle], probe: "probe.workersToday()" },
  teamSidebarNone: { teamMode: true, events: [idle], probe: "probe.workersToday()" },
  teamChatEntry: { teamMode: true, events: [idle], input: [["press", "#team-chat-rows .row"]], probe: "probe.teamChatEntry()" },
  // T501: the channel and a task's thread on its right
  teamChat: { teamMode: true, chat: CHAT, threads: THREADS, events: [idle], input: openChat, probe: "probe.channel()" },
  teamThread: { teamMode: true, chat: CHAT, threads: THREADS, events: [idle], input: [...openChat, ["press", "#team-chat-posts > li:nth-child(1) .replies"]], probe: "probe.channel()" },
  teamThreadSwitch: { teamMode: true, chat: CHAT, threads: THREADS, events: [idle], input: [...openChat, ["press", "#team-chat-posts > li:nth-child(1) .replies"], ["press", "#team-chat-posts > li:nth-child(2) .replies"]], probe: "probe.channel()" },
  teamThreadClosed: { teamMode: true, chat: CHAT, threads: THREADS, events: [idle], input: [...openChat, ["press", "#team-chat-posts > li:nth-child(1) .replies"], ["press", "#thread-close"]], probe: "probe.channel()" },
  teamChatAway: { teamMode: true, chat: CHAT, threads: THREADS, events: [idle], probe: "probe.channel()" },
  teamChatEmpty: { teamMode: true, chat: [], events: [idle], input: openChat, probe: "probe.channel()" },
  teamChatDown: { teamMode: true, chatFails: true, events: [idle], input: openChat, probe: "probe.channel()" },
  teamChat720: { teamMode: true, chat: CHAT, threads: THREADS, width: 720, events: [idle], input: [...openChat, ["press", "#team-chat-posts > li:nth-child(1) .replies"]], probe: "probe.channelLayout()" },
  teamChat1360: { teamMode: true, chat: CHAT, threads: THREADS, events: [idle], input: [...openChat, ["press", "#team-chat-posts > li:nth-child(1) .replies"]], probe: "probe.channelLayout()" },
  teamChatEntryOff: { events: [idle], probe: "probe.teamChatEntry()" },
  planInChat: { plans: { "/plan/T423": PLAN }, events: [idle, said(1, NEXT), { type: "turn", wake: false }, reply(BROUGHT), idle], probe: "probe.planInChat()" },
  planGone: { events: [idle, said(1, NEXT), { type: "turn", wake: false }, reply(BROUGHT), idle], probe: "probe.planInChat()" },
  broughtNotSent: { events: [idle, said(1, NEXT), { type: "turn", wake: false }, reply(BROUGHT), idle], sends: false, probe: "probe.ownAnswer('my words')" },
  permissionInChat: { events: [idle, said(1, "Push it."), working, { type: "turn", wake: false }, working, permission], probe: "probe.permissionInChat()" },
  selectedRowLight: { events: [idle], probe: "probe.selectedRow('#board-rows .row')" },
  selectedRowDark: { theme: "dark", events: [idle], probe: "probe.selectedRow('#board-rows .row')" },
  // T453: what the window reports to the main process when something new needs the user
  arrivalBoard: { board: [card("T422", "question", "Q1170 (Engineering): Should the CSV export include deleted mentions?")], nextNeeds: [card("T422", "question", "Q1170 (Engineering): Should the CSV export include deleted mentions?"), card("T423", "plan awaiting approval", "Add retries to the Slack sync")], events: [idle], probe: "probe.arrivals()" },
  arrivalPermission: { events: [...opener, permission], probe: "probe.reported()" },
  arrivalReply: { events: [...opener, { type: "turn", wake: false }, reply("Done."), idle], probe: "probe.reported()" },
  waitingBadge: { board: [card("T422", "question", "Q1170 (Engineering): Should the CSV export include deleted mentions?")], events: [idle, permission], probe: "probe.waits()" },
  // T476: a new question is held 2 minutes; the stub's clock jumps past them (S.clock)
  heldAnswered: { clock: true, nextNeeds: [card("T476", "question", "Q1428 (Engineering): Close S1840?")], events: [idle], probe: "probe.held(true)" },
  heldKept: { clock: true, nextNeeds: [card("T476", "question", "Q1428 (Engineering): Close S1840?")], events: [idle], probe: "probe.held(false)" },
  arrivalBoardDown: { board: [card("T422", "question", "Q1170 (Engineering): Should the CSV export include deleted mentions?")], nextNeeds: [card("T422", "question", "Q1170 (Engineering): Should the CSV export include deleted mentions?"), card("T424", "waiting on you", "Pick a name")], events: [idle], probe: "probe.arrivalsAfterFailure()" },
  // T464: what attaching must keep (plan, "Existing behaviour to protect")
  composerKeys: { events: opener, input: [["press", "#message"], ["type", "one"], ["shiftEnter"], ["type", "two"], ["key", "Enter"]], probe: "probe.composer()" },
  pasteText: { events: opener, probe: "probe.paste([['text/plain', 'pasted words']])" },
  // T464: give the assistant a file (plan, Stories 1-4)
  attachSend: { events: opener, picked: ["/Users/me/a.png", "/Users/me/b.txt"], probe: "probe.attach({ text: 'look' })" },
  attachCancelled: { events: opener, picked: [], probe: "probe.attach({ text: 'kept', send: false })" },
  attachRemove: { events: opener, picked: ["/Users/me/a.png", "/Users/me/b.txt"], probe: "probe.attach({ text: 'one', remove: 'a.png' })" },
  attachOnly: { events: opener, picked: ["/Users/me/b.txt"], probe: "probe.attach({ text: '' })" },
  dropTwo: { events: opener, probe: "probe.drop(['a.png', 'b.txt'])" },
  pasteImage: { events: opener, probe: "probe.paste([['image/png', { name: 'image.png', bytes: [1, 2, 3] }]])" },
  sentChips: { events: [idle, { type: "user", id: 1, text: "look", queued: false, files: [
    { path: "/Users/me/a.png", name: "a.png", kind: "image", thumbnail: "data:image/png;base64,AA" },
    { path: "/Users/me/b.txt", name: "b.txt", kind: "file" }, { path: "/Users/me/shots", name: "shots", kind: "folder" }] }], probe: "probe.sentChips()" },
  // T487: the Settings entry and page (plan, Story 4)
  // T505: a teammate with a drawn face and traits, one with her own picture, one with neither (the letter, as before)
  teamFaces: { assistant: "Aria", settings: FACES, events: [idle], input: [...openTeam, ["press", "#team-roster li:nth-child(2) .pick"]], probe: "probe.team()" },
  teamFacesOwn: { assistant: "Aria", settings: FACES, events: [idle], input: [...openTeam, ["press", "#team-roster li:nth-child(3) .pick"]], probe: "probe.team()" },
  teamFacesLetter: { assistant: "Aria", settings: FACES, events: [idle], input: [...openTeam, ["press", "#team-roster li:nth-child(4) .pick"]], probe: "probe.team()" },
  teamOpen: { assistant: "Aria", settings: TEAM, events: [idle], input: openTeam, probe: "probe.team()" },
  teamToConversation: { assistant: "Aria", settings: TEAM, events: opener, input: [...openTeam, ["press", "#conversation-rows .row"]], probe: "probe.teamLeft()" },
  teamToBoard: { assistant: "Aria", settings: TEAM, columns: COLUMNS, events: [idle], input: [...openTeam, ["press", "#board-rows .row"]], probe: "probe.teamLeft()" },
  teamToSettings: { assistant: "Aria", settings: TEAM, events: [idle], input: [...openTeam, ["press", "#settings-open"]], probe: "probe.teamLeft()" },
  teamPick: { assistant: "Aria", settings: TEAM, events: [idle], input: [...openTeam, ["press", "#team-roster li:nth-child(2) .pick"]], probe: "probe.team()" },
  teamBen: { assistant: "Aria", settings: TEAM, events: [idle], input: [...openTeam, ["press", "#team-roster li:nth-child(3) .pick"]], probe: "probe.team()" },
  teamEmptyColour: { assistant: "Aria", settings: { ...TEAM, team: { ...TEAM.team, teammates: [{ ...TEAM.team.teammates[2], colour: "" }] } }, events: [idle], input: [...openTeam, ["press", "#team-roster li:nth-child(2) .pick"]], probe: "probe.team()" },
  teamUnreadable: { assistant: "Aria", settings: TEAM, events: [idle], input: [...openTeam, ["press", "#team-roster li:nth-child(4) .pick"]], probe: "probe.team()" },
  teamOff: { assistant: "Aria", settings: { ...TEAM, state: { ...TEAM.state, team_mode: false } }, events: [idle], input: openTeam, probe: "probe.team()" },
  teamNobody: { assistant: "Aria", settings: { team: none, state: { ...TEAM.state, team_mode: false } }, events: [idle], input: openTeam, probe: "probe.team()" },
  teamRefused: { assistant: "Aria", settings: { ...TEAM, team: { ...TEAM.team, problems: [{ file: "noname.md", problem: "the header has no `name:`" }] } }, events: [idle], input: openTeam, probe: "probe.team()" },
  teamCannotRead: { assistant: "Aria", settings: { problem: "no profile: run `bin/hw first-run`" }, events: [idle], input: openTeam, probe: "probe.teamCannotRead()" },
  team720Boxes: { assistant: "Aria", settings: TEAM, width: 720, events: [idle], input: openTeam, probe: "probe.teamBoxes()" }, // T519: the Team page keeps its layout
  team1360Boxes: { assistant: "Aria", settings: TEAM, events: [idle], input: openTeam, probe: "probe.teamBoxes()" },
  teamReading: { assistant: "Aria", settings: TEAM, events: [idle], probe: "probe.teamReading()" },
  teamFocus: { assistant: "Aria", settings: TEAM, events: [idle], input: openTeam, probe: "probe.teamFocus()" },
  teamLight: { assistant: "Aria", settings: TEAM, events: [idle], input: openTeam, probe: "probe.teamContrast()" },
  teamDark: { theme: "dark", assistant: "Aria", settings: TEAM, events: [idle], input: openTeam, probe: "probe.teamContrast()" },
  team720: { assistant: "Aria", settings: TEAM, width: 720, events: [idle], input: openTeam, probe: "probe.teamLayout()" },
  team1360: { assistant: "Aria", settings: TEAM, events: [idle], input: openTeam, probe: "probe.teamLayout()" },
  settingsOpen: { settings: SETTINGS, events: [idle], input: openSettings, probe: "probe.settings()" },
  settingsToConversation: { settings: SETTINGS, events: opener, input: [...openSettings, ["press", "#conversation-rows .row"]], probe: "probe.settingsLeft()" },
  settingsToBoard: { settings: SETTINGS, columns: COLUMNS, events: [idle], input: [...openSettings, ["press", "#board-rows .row"]], probe: "probe.settingsLeft()" },
  settingsToWorker: { settings: SETTINGS, workers: [session("S40", "build")], events: [idle], input: [["press", "#worker-rows .row"], ...openSettings, ["press", "#worker-rows .row"]], probe: "probe.views()" },
  settingsFromBoard: { settings: SETTINGS, columns: COLUMNS, events: [idle], input: [["press", "#board-rows .row"]], probe: "probe.settingsFrom()" }, // T519
  settingsFromTask: { settings: SETTINGS, columns: COLUMNS, events: [idle], input: [["press", "#board-rows .row"], ["press", "#board-view .task-card"]], probe: "probe.settingsFrom()" },
  settingsFromWorker: { settings: SETTINGS, workers: [session("S40", "build")], events: [idle], input: [["press", "#worker-rows .row"]], probe: "probe.settingsFrom()" },
  settingsFromWorkerKeys: { settings: SETTINGS, workers: [session("S40", "build")], events: [idle], input: [["press", "#worker-rows .row"], ["tabTo", "#settings-open"], ["key", "Enter"]], probe: "probe.views()" },
  settingsSave: { settings: SETTINGS, events: [idle], input: [...openGroup("go-aheads"), ["press", "[data-field='auto_merge']"]], probe: "probe.settingsSave()" },
  settingsRefused: { settings: SETTINGS, refuse: WORDS, events: [idle], input: [...openGroup("go-aheads"), ["press", "[data-field='auto_merge']"]], probe: "probe.settingsRefused()" },
  settingsGroups: { settings: SETTINGS, events: [idle], input: openSettings, probe: "probe.settingsGroups()" },
  settingsModels: { settings: SETTINGS, choices: CHOICES, events: [idle], input: [...openGroup("models"), ["tabTo", "[data-field='model:qa']"], ["type", "Haiku"]], probe: "probe.settingsModels()" },
  settingsNoModels: { settings: SETTINGS, events: [idle], input: openGroup("models"), probe: "probe.settingsNoModels()" },
  settingsTeam: { settings: SETTINGS, choices: CHOICES, events: [idle], input: openSettings, probe: "probe.settingsTeam()" },
  settings720Rows: { settings: SETTINGS, width: 720, events: [idle], input: openSettings, probe: "probe.rosterRows()" }, // T519
  settings1360Rows: { settings: SETTINGS, events: [idle], input: openSettings, probe: "probe.rosterRows()" },
  settingsNobody: { settings: { ...SETTINGS, team: { ...SETTINGS.team, teammates: [], former: [] }, state: { ...SETTINGS.state, team_mode: false } }, choices: CHOICES, events: [idle], input: openSettings, probe: "probe.settingsTeam()" },
  rosterAdd: { settings: SETTINGS, choices: CHOICES, events: [idle], input: [...openSettings, ["press", "[data-add]"]], probe: "probe.roster()" },
  rosterAddFaces: { settings: SETTINGS, choices: CHOICES, events: [idle], input: [...openSettings, ["press", "[data-add]"], ["press", "[data-show-others]"], ["press", "[data-trait-chip='warm'] input"], ["press", "[data-upload]"]], probe: "probe.roster()" },
  rosterAddFacesDone: { settings: SETTINGS, choices: CHOICES, events: [idle], input: [...openSettings, ["press", "[data-add]"], ["press", "[data-upload]"], ["press", "[data-submit]"]], probe: "probe.roster()" },
  rosterAddFacesRefused: { settings: SETTINGS, choices: CHOICES, pickRefused: "big.png is over 20 MB: pick a smaller picture", events: [idle], input: [...openSettings, ["press", "[data-add]"], ["press", "[data-upload]"]], probe: "probe.roster()" },
  rosterEditByHand: { settings: { ...SETTINGS, team: { ...SETTINGS.team, teammates: [{ ...SETTINGS.team.teammates[0], card_by_hand: true }] } }, choices: CHOICES, events: [idle], input: [...openSettings, ["press", "[data-edit='maya']"]], probe: "probe.roster()" },
  rosterAdded: { settings: SETTINGS, choices: CHOICES, events: [idle], input: [...openSettings, ["press", "[data-add]"], ["press", "[data-field='roster-name']"], ["key", "End"], ["key", "Backspace"], ["key", "Backspace"], ["key", "Backspace"], ["type", "Zoe"],
    ["press", "[data-role-chip='build']"], ["press", "[data-role-chip='qa']"], ["press", "[data-seniority-chip='junior']"], ["press", "[data-submit]"]], probe: "probe.roster()" },
  rosterRefused: { settings: SETTINGS, choices: CHOICES, refuseTeam: "Maya is already on the team", events: [idle], input: [...openSettings, ["press", "[data-add]"], ["press", "[data-submit]"]], probe: "probe.roster()" },
  rosterEdited: { settings: SETTINGS, choices: CHOICES, events: [idle], input: [...openSettings, ["press", "[data-edit='ben']"], ["press", "[data-role-chip='plan']"], ["press", "[data-submit]"]], probe: "probe.roster()" },
  rosterEditOpen: { settings: { ...SETTINGS, team: BUSY_TEAM }, choices: CHOICES, events: [idle], input: [...openSettings, ["press", "[data-edit='ben']"], ["press", "[data-role-chip='plan']"]], probe: "probe.roster()" },
  rosterRemoveBusy: { settings: { ...SETTINGS, team: BUSY_TEAM }, choices: CHOICES, events: [idle], input: [...openSettings, ["press", "[data-remove='ben']"]], probe: "probe.roster()" },
  rosterRemoved: { settings: { ...SETTINGS, team: BUSY_TEAM }, choices: CHOICES, events: [idle], input: [...openSettings, ["press", "[data-remove='iris']"], ["press", "[data-confirm]"]], probe: "probe.roster()" },
  rosterRemoveLast: { settings: { ...SETTINGS, team: LAST_TEAM }, choices: CHOICES, events: [idle], input: [...openSettings, ["press", "[data-remove='maya']"]], probe: "probe.roster()" },
  rosterRemoveLastModeOff: { settings: { ...SETTINGS, team: LAST_TEAM, state: { ...SETTINGS.state, team_mode: false } }, choices: CHOICES, events: [idle], input: [...openSettings, ["press", "[data-remove='maya']"]], probe: "probe.roster()" },
  rosterFormer: { settings: { ...SETTINGS, team: BUSY_TEAM }, choices: CHOICES, events: [idle], input: [...openSettings, ["press", "[data-rehire='zoe']"]], probe: "probe.roster()" },
  rosterNobody: { settings: { ...SETTINGS, team: { ...SETTINGS.team, teammates: [], former: [] }, state: { ...SETTINGS.state, team_mode: false } }, choices: CHOICES, events: [idle], input: [...openSettings, ["press", "[data-add]"]], probe: "probe.roster()" },
  levelsSet: { settings: SETTINGS, choices: CHOICES, events: [idle], input: [...openLevels, ["tabTo", "[data-field='level-model:junior']"], ["type", "Opus"], ["press", ".pane:not([hidden]) [data-save]"]], probe: "probe.levels()" },
  levelsStale: { settings: STALE_LEVEL, choices: CHOICES, events: [idle], input: openLevels, probe: "probe.levelsStale()" },
  levelsStaleFixed: { settings: STALE_LEVEL, choices: CHOICES, events: [idle], input: [...openLevels, ["tabTo", "[data-field='level-effort:mid']"], ["type", "high"], ["press", ".pane:not([hidden]) [data-save]"]], probe: "probe.levelsStale()" },
  skillsSave: { settings: SKILLS, events: [idle], input: [...openGroup("skills"), ["press", "[data-field='skills:maya'][data-skill='notes']"], ["press", ".pane:not([hidden]) [data-save]"]], probe: "probe.skillsSave()" },
  advancedFold: { settings: SETTINGS, choices: CHOICES, events: [idle], input: openSettings, probe: "probe.advancedFold()" },
  advancedKept: { settings: SETTINGS, choices: CHOICES, events: [idle], input: [...openLevels, ["tabTo", "[data-field='level-model:junior']"], ["type", "Opus"], ["press", ".pane:not([hidden]) [data-save]"]], probe: "probe.advancedKept()" },
  levelsOpen: { settings: SETTINGS, choices: CHOICES, events: [idle], input: openLevels, probe: "probe.levels()" },
  settingsCannotRead: { settings: { problem: "no profile: run `bin/hw first-run`" }, events: [idle], input: openSettings, probe: "probe.settingsCannotRead()" },
  settingsReadAfterSave: { settings: SETTINGS, events: [idle], input: openGroup("go-aheads"), probe: "probe.settingsReadAfterSave()" },
  settingsLabels: { settings: SETTINGS, choices: CHOICES, events: [idle], input: openGroup("models"), probe: "probe.settingsLabels()" },
  settingsAnnounced: { settings: SETTINGS, refuse: WORDS, events: [idle], input: [...openGroup("go-aheads"), ["press", "[data-field='auto_merge']"]], probe: "probe.settingsAnnounced()" },
  settingsLimit: { settings: { ...SETTINGS, state: { ...SETTINGS.state, max_sessions: null } }, events: [idle], input: [...openGroup("sessions"), ["press", "[data-field='max-sessions']"], ["type", "12"]], probe: "probe.settingsLimit()" },
  settings720: { settings: SETTINGS, choices: CHOICES, width: 720, events: [idle], input: openGroup("models"), probe: "probe.settingsLayout()" },
  settings1360: { settings: SETTINGS, choices: CHOICES, events: [idle], input: openGroup("models"), probe: "probe.settingsLayout()" },
  settingsLight: { settings: SETTINGS, choices: CHOICES, events: [idle], input: openGroup("models"), probe: "probe.settingsContrast()" },
  settingsDark: { theme: "dark", settings: SETTINGS, choices: CHOICES, events: [idle], input: openGroup("models"), probe: "probe.settingsContrast()" },
};

const STUB = `(() => {
  const S = window.SCENARIO;
  localStorage.clear();
  if (S.hidden) localStorage.setItem("herdwright-app-list-hidden", "true");
  document.documentElement.dataset.theme = S.theme || "light";
  let listener = null;
  window.again = 0;
  // T436: the start screen's 90 seconds pass at once, so a scenario can see what comes after them
  if (S.soon) { const later = window.setTimeout; window.setTimeout = (run, ms, ...rest) => later(run, ms >= 60000 ? 100 : ms, ...rest); }
  if (S.clock) { const real = Date.now; window.LATER = 0; Date.now = () => real() + window.LATER; }
  window.sent = [];
  window.sentFiles = [];
  window.saved = [];
  const TINY = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII=";
  window.picked = [];
  window.reports = [];
  window.reads = 0;
  window.chatReads = []; // every chat path the window asked the board for
  window.changes = [];
  window.teamChanges = [];
  window.pinChanges = [];
  window.PINS = structuredClone(S.pins || []);
  window.proposed = [];
  window.waits = [];
  window.herdwright = {
    needsYou: (count) => { window.reports.push(count); },
    waiting: (count) => { window.waits.push(count); },
    ready: async () => ({ view: "main", assistant: S.assistant || "Zed", problem: null, stopped: false, ...S.ready }),
    board: async (path) => path === "/board.json"
        ? ((window.BOARD_NEXT && S.fails) || window.BOARD_FAILS ? { ok: false, problem: "connection refused" }
          : { ok: true, body: JSON.stringify({ team_mode: S.teamMode, needs_input: (window.BOARD_NEXT && S.nextNeeds) || S.board || [], needs_count: S.count ?? ((window.BOARD_NEXT && S.nextNeeds) || S.board || []).length, columns: (window.BOARD_NEXT && S.next) || S.columns || [] }) })
      : path === "/chat.json" ? (window.chatReads.push(path), S.chatFails ? { ok: false, problem: "connection refused" } : { ok: true, body: JSON.stringify(S.chat || []) })
      : path in (S.threads || {}) ? (window.chatReads.push(path), { ok: true, body: JSON.stringify(S.threads[path]) })
      : path === "/workers.json" ? { ok: true, body: JSON.stringify(S.workers || []) }
      : path.startsWith("/screen/") ? { ok: true, body: "screen of " + path.slice("/screen/".length) }
      : path in (S.plans || {}) ? { ok: true, body: S.plans[path] } : { ok: false, problem: "the board answered 404" },
    renderCard: async (text) => window.CARD_HTML[text] ?? text,
    onCoordinator: (l) => { listener = l; },
    send: async (text, files = []) => { window.sent.push(text); window.sentFiles.push(files.map((f) => f.path)); return S.sends !== false; },
    pickFiles: async () => window.herdwright.describe(S.picked || []),
    describe: async (paths) => paths.map((path) => ({ path, name: path.split("/").pop(), ...(path.endsWith(".png") ? { kind: "image", thumbnail: TINY } : { kind: "file" }) })),
    pathForFile: (file) => "/drop/" + file.name,
    savePastedImage: async (bytes) => { window.saved.push(bytes.length); return { path: "/cache/pasted-1.png", name: "pasted-1.png", kind: "image", thumbnail: TINY }; },
    answerPermission: async (id, allow) => { window.answered = [...(window.answered || []), [id, allow]]; }, open: async () => {}, setup: async () => {},
    modelChoices: async () => S.choices || [], pickModel: async (choice, effort) => { window.picked.push([choice.value, effort ?? null]); },
    startAgain: async () => { window.again++; (S.early || []).forEach(window.emit); return { view: "main", assistant: S.assistant || "Zed", problem: null, stopped: false, ready: false, ...S.again }; },
    // T487: the page reads and changes the settings through these; a change is applied to a copy the next read shows
    readSettings: async () => {
      window.reads++;
      const now = window.SETTINGS_NOW ?? (window.SETTINGS_NOW = structuredClone(S.settings));
      if (!window.HOLD_READ) return now;
      window.HOLD_READ = false; // one read is held: it answers what was stored when it started, once released
      const asItWas = structuredClone(now);
      await new Promise((release) => (window.RELEASE_READ = release));
      return asItWas;
    },
    changeSetting: async (change) => {
      window.changes.push(change);
      if (S.refuse) return { problem: S.refuse };
      const now = window.SETTINGS_NOW.state, own = change.level ? now.levels[change.level] : change.step ? now.steps[change.step] : now.every_session;
      if (change.setting === "go-ahead") now.go_aheads[change.name] = change.on;
      else if (change.setting === "plan-approval") now.plan_approval = change.on;
      else if (change.setting === "team-mode") now.team_mode = change.on;
      else if (change.setting === "max-sessions") now.max_sessions = change.value;
      else own[change.setting] = change.value;
      if (change.level) now.level_problems = now.level_problems.filter((p) => !(p.level === change.level && p.key === change.setting)); // the command no longer finds it refused
      return { state: now };
    },
    // T489: the roster's bridge: a change is applied to the copy the next read shows, as the commands would
    proposeTeammate: async (shown) => {
      window.proposed.push(shown);
      const name = ["Kai", "Noor"].find((n) => !shown.includes(n.toLowerCase())) ?? null;
      return { name, slug: name?.toLowerCase() ?? null, colour: "#2f9e8f", traits: ["direct", "concise"], face: 40 };
    },
    // T505: the system picker and the main process's 256 x 256 PNG, as a stub: the picture is a one-pixel PNG, its "file" a temp path
    pickFace: async () => (S.pickRefused ? { problem: S.pickRefused } : { path: "/tmp/herdwright-face-1/face.png", preview: TINY }),
    releaseFace: (path) => { window.released = [...(window.released || []), path]; },
    changeTeam: async (change) => {
      window.teamChanges.push(change);
      if (S.refuseTeam) return { problem: S.refuseTeam };
      const team = window.SETTINGS_NOW.team, mate = team.teammates.find((m) => m.slug === change.slug);
      if (change.action === "add") team.teammates.push({ slug: change.name.toLowerCase(), name: change.name, colour: change.colour, seniority: change.seniority,
        roles: change.roles[0] === "all" ? team.roles : change.roles, status: "active", model: change.model ?? null, effort: change.effort ?? null, open_steps: [], last_active: false, skills: [], tokens_this_month: null, traits: [], face: null, face_image: null, card_by_hand: false, level_model: null, level_effort: null });
      if (change.action === "edit" && change.roles) mate.roles = change.roles;
      if (change.action === "edit" && change.skills) mate.skills = change.skills;
      if (change.action === "remove") { team.teammates = team.teammates.filter((m) => m.slug !== change.slug); team.former.push({ slug: mate.slug, name: mate.name, colour: mate.colour, seniority: mate.seniority }); }
      if (change.action === "rehire") { const back = team.former.find((f) => f.slug === change.slug); team.former = team.former.filter((f) => f !== back);
        team.teammates.push({ ...back, roles: team.roles, status: "active", model: null, effort: null, open_steps: [], last_active: false, skills: [], level_model: null, level_effort: null }); }
      return { done: "done" };
    },
    readPins: async () => ({ pins: structuredClone(window.PINS) }),
    changePin: async (change) => {
      window.pinChanges.push(change);
      if (S.refusePin) return { problem: S.refusePin };
      window.PINS = window.PINS.filter((p) => !(p.task === change.task && p.hat === change.hat));
      if (change.action === "pin") window.PINS.push({ task: change.task, hat: change.hat, teammate: change.slug, outcome: "wait", reason: "pinned to " + change.slug + ", who is busy" });
      return { done: change.action };
    },
    settingsModels: async () => S.choices || [],
    onSetupLine() {}, onToggleList() {}, listShown() {},
  };
  window.emit = (e) => listener && listener(e);
  setTimeout(() => { if (S.select) document.querySelector(S.select)?.click(); (S.events || []).forEach(window.emit); }, 50);
})();`;

const PROBE = `window.probe = (() => {
  const $ = (s) => document.querySelector(s);
  const $$ = (s) => [...document.querySelectorAll(s)];
  const shown = (el) => Boolean(el && el.getClientRects().length && getComputedStyle(el).visibility !== "hidden");
  const kindOf = (face) => (face.querySelector("img") ? "picture" : face.querySelector("svg") ? "drawing" : "letter"); // T505: what a face circle holds
  const pen = document.createElement("canvas").getContext("2d", { willReadFrequently: true });
  const rgb = (color) => { pen.clearRect(0, 0, 1, 1); pen.fillStyle = "#000"; pen.fillStyle = color; pen.fillRect(0, 0, 1, 1); return [...pen.getImageData(0, 0, 1, 1).data]; };
  const lum = ([r, g, b]) => [r, g, b].map((v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; })
    .reduce((sum, v, i) => sum + v * [0.2126, 0.7152, 0.0722][i], 0);
  const ratio = (a, b) => { const [x, y] = [lum(rgb(a)), lum(rgb(b))].sort((p, q) => q - p); return Math.round(((x + 0.05) / (y + 0.05)) * 100) / 100; };
  const bg = (el) => { for (; el; el = el.parentElement) { const c = getComputedStyle(el).backgroundColor; if (rgb(c)[3] === 255 && !/^rgba\\(0, 0, 0, 0\\)$/.test(c)) return c; } return getComputedStyle(document.body).backgroundColor; };
  const text = (el) => ratio(getComputedStyle(el).color, bg(el));
  /** Characters on each rendered line of an element's text. */
  const lines = (el) => {
    const counts = new Map();
    const walker = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
    const range = document.createRange();
    for (let node; (node = walker.nextNode());) for (let i = 0; i < node.length; i++) {
      range.setStart(node, i); range.setEnd(node, i + 1);
      const box = range.getClientRects()[0];
      if (box) counts.set(Math.round(box.top), (counts.get(Math.round(box.top)) ?? 0) + 1);
    }
    return [...counts.values()];
  };
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const POLL = 5600; // the window reads the board every 5 s
  const showBoard = async () => { $("#board-rows .row").click(); await sleep(150); };
  const stages = () => $$("#board-view .stage").map((s) => ({
    name: s.querySelector("h3").textContent, count: s.querySelector(".count").textContent, finished: s.classList.contains("finished"),
    cards: [...s.querySelectorAll(".task-card")].map((c) => ({ head: [...c.querySelectorAll(".head > :not(.live)")].map((e) => e.textContent),
      live: Boolean(c.querySelector(".live")), title: c.querySelector(".title").textContent, marks: [...c.querySelectorAll(".mark")].map((m) => m.textContent), hover: c.title })),
    button: s.querySelector(".expand")?.textContent ?? null, older: s.querySelector(".more")?.textContent ?? null, none: s.querySelector(".none")?.textContent ?? null,
  }));
  return {
    reported: () => window.reports,
    waits: async () => { const first = window.waits.at(-1); window.emit({ type: "permission-closed", id: "p1" }); await sleep(50); return { first, closed: window.waits.at(-1) }; },
    arrivals: async () => {
      const first = [...window.reports];
      window.BOARD_NEXT = true;
      await sleep(POLL);
      return { first, after: window.reports.slice(first.length) };
    },
    held: async (answered) => {
      const count = () => $("#needs-count").hidden ? null : $("#needs-count").textContent;
      window.BOARD_NEXT = true;
      await sleep(POLL);
      const during = { reports: [...window.reports], count: count() };
      if (answered) window.BOARD_NEXT = false;
      window.LATER = 2 * 60_000;
      await sleep(POLL);
      return { during, after: { reports: [...window.reports], count: count() } };
    },
    arrivalsAfterFailure: async () => {
      const first = [...window.reports];
      window.BOARD_FAILS = true;
      await sleep(POLL);
      const failed = window.reports.slice(first.length);
      window.BOARD_FAILS = false;
      window.BOARD_NEXT = true;
      await sleep(POLL);
      return { first, failed, after: window.reports.slice(first.length + failed.length) };
    },
    board: async () => {
      await showBoard();
      const order = $$(".sections .row .title").map((t) => t.textContent);
      const seen = { order, boardRow: $("#board-rows .row .meta").textContent, selected: $(".row[aria-current='true'] .title")?.textContent,
        title: $("#content-title").textContent, shown: shown($("#board-view")), stages: stages(), needsStrip: $$("#board-view .needs, #board-view .row").length };
      $$("#board-view .expand").find((b) => b.textContent === "+1 more").click();
      await sleep(100);
      return { ...seen, opened: stages().find((s) => s.name === "Building") };
    },
    boardCurrent: async () => {
      await showBoard();
      $$("#board-view .expand").find((b) => b.textContent === "+1 more").click();
      await sleep(100);
      $("#board-view .expand").focus();
      window.BOARD_NEXT = true;
      await sleep(POLL);
      const after = stages();
      return { reviewing: after.find((s) => s.name === "Reviewing").cards.map((c) => c.head[0]), building: after.find((s) => s.name === "Building").button,
        focused: document.activeElement?.classList.contains("expand") ? document.activeElement.textContent : null };
    },
    boardDown: async () => {
      await showBoard();
      window.BOARD_NEXT = true;
      await sleep(POLL);
      const note = $("#board-note");
      return { note: shown(note) ? note.textContent : null, stages: stages().length };
    },
    boardLayout: async () => {
      await showBoard();
      const boxes = $$("#board-view .stage").map((s) => s.getBoundingClientRect());
      const view = $("#board-view");
      return { perRow: boxes.filter((b) => Math.abs(b.top - boxes[0].top) < 2).length, narrowest: Math.min(...boxes.map((b) => b.width)),
        rem: parseFloat(getComputedStyle(document.documentElement).fontSize), sideways: view.scrollWidth > view.clientWidth || document.body.scrollWidth > window.innerWidth,
        pane: Math.round(view.getBoundingClientRect().width), longHover: $$("#board-view .task-card").find((c) => c.textContent.includes("A title long"))?.title ?? null };
    },
    boardContrast: async () => {
      await showBoard();
      const first = (s) => $$(s).find(shown);
      const live = first("#board-view .live");
      return { cardTitle: text(first("#board-view .task-card .title")), cardHead: text(first("#board-view .task-card .head .task")),
        doneTitle: text(first("#board-view .stage.finished .title")), stageName: text(first("#board-view .stage h3")), count: text(first("#board-view .stage .count")),
        mark: text(first("#board-view .mark")), none: text(first("#board-view .none")), older: text(first("#board-view .more")), expand: text(first("#board-view .expand")),
        live: ratio(getComputedStyle(live).backgroundColor, bg(live.parentElement)) };
    },
    // T509: the Pins section: what it offers, a pin made through the choice and Pin, then taken back with Unpin
    pins: async (task, mode = "unpin") => {
      await showBoard();
      $$("#board-view .task-card").find((c) => c.querySelector(".task").textContent === task).click();
      await sleep(400);
      const rows = () => $$("#board-view .pins .pin-row").map((li) => ({ hat: li.querySelector(".hat").textContent, state: li.querySelector(".state")?.textContent ?? null,
        why: li.querySelector(".why")?.textContent ?? null, unpin: Boolean(li.querySelector("[data-key^='unpin:']")) }));
      const seen = { heading: $("#detail-pins")?.textContent ?? null, offered: $$("#board-view .pins .pin-row:first-child select option").map((o) => o.textContent), rows: rows() };
      if (mode === "none") return seen;
      const press = async (key) => { $(\`#board-view [data-key='\${key}']\`).click(); await sleep(400); };
      const choose = async (hat, value) => { const s = $(\`#board-view [data-key='pin-choice:\${hat}']\`); s.value = value; s.dispatchEvent(new Event("change", { bubbles: true })); };
      await choose("review", "ben");
      await press("pin:review");
      const pinned = { rows: rows(), said: $("#board-view .pins ~ .problem")?.textContent ?? null };
      if (mode !== "unpin") return { ...seen, pinned, changes: window.pinChanges };
      await press("unpin:review");
      return { ...seen, pinned, unpinned: rows(), changes: window.pinChanges };
    },
    taskDetail: async (task, then) => {
      await showBoard();
      $$("#board-view .task-card").find((c) => c.querySelector(".task").textContent === task).click();
      await sleep(200);
      const screen = $("#board-screen");
      const seen = { title: $("#content-title").textContent, meta: $("#content-meta").textContent, selected: $(".row[aria-current='true'] .title")?.textContent,
        stage: $("#board-view .detail-stage")?.textContent ?? null, sessions: $$("#board-view .sessions button").map((b) => [[...b.children].map((c) => c.textContent).join(" "), b.getAttribute("aria-pressed")]),
        noWorker: $("#board-view .no-worker")?.textContent ?? null, questions: $$("#board-view .questions li").map((b) => b.textContent),
        screen: shown(screen) ? screen.textContent : null, answerBoxes: $$("#board-view textarea").length,
        back: $("#board-view button.back") ? { name: $("#board-view button.back").textContent.trim() || $("#board-view button.back").getAttribute("aria-label") } : null };
      if (!then) return seen;
      $$("#board-view .sessions button").find((b) => b.textContent.includes(then)).click();
      await sleep(200);
      return { ...seen, then: $("#board-screen").textContent };
    },
    taskFocus: async (task) => {
      await showBoard();
      $$("#board-view .task-card").find((c) => c.querySelector(".task").textContent === task).click();
      await sleep(200);
      const opened = document.activeElement.id;
      $("#board-view button.back").click();
      await sleep(200);
      return { opened, back: document.activeElement.dataset.key ?? document.activeElement.tagName };
    },
    noBoardLink: () => ({ link: Boolean($("#board-link")), words: $$("a, button").filter((e) => /open the board/i.test(e.textContent)).length,
      boardAddress: $$("a[href]").filter((a) => /127\.0\.0\.1|localhost/.test(a.href)).length, theme: Boolean($("#theme")), bridge: Object.keys(window.herdwright).filter((k) => /board/i.test(k) && k !== "board") }),
    screens: () => ({ setup: shown($("#setup")), main: shown($("#main")), start: shown($("#start")) }),
    /** The start screen as drawn: each line's words, null when it is not shown. */
    start: () => {
      const words = (s) => (shown($(s)) ? $(s).textContent : null);
      return { screens: probe.screens(), name: words("#start-name"), title: words("#start-title"), doing: words("#start-doing"), late: words("#start-late"),
        problem: words("#start-problem"), buttons: $$("#start button").filter(shown).map((b) => b.textContent), focus: document.activeElement?.id ?? null };
    },
    startDoing: async () => {
      const lines = [$("#start-doing").textContent];
      for (const event of window.SCENARIO.then) { window.emit(event); await sleep(50); lines.push($("#start-doing").textContent); }
      return lines;
    },
    opened: () => ({ screens: probe.screens(), turns: probe.turns(), focus: document.activeElement?.id ?? null, title: document.title }),
    startContrast: () => ({ name: text($("#start-name")), title: text($("#start-title")), doing: shown($("#start-doing")) ? text($("#start-doing")) : null,
      problem: shown($("#start-problem")) ? text($("#start-problem")) : null, logo: ratio(getComputedStyle($("#start .logo")).fill, bg($("#start"))) }),
    startAgain: async () => {
      $("#start-again").click();
      await sleep(150);
      const again = probe.start();
      window.SCENARIO.then.forEach(window.emit);
      await sleep(150);
      return { asked: window.again, again, turns: probe.turns(), screens: probe.screens() };
    },
    startAgainEarly: async () => {
      $("#start-again").click();
      await sleep(150);
      return probe.opened();
    },
    startAnyway: async () => {
      $("#start-anyway").click();
      await sleep(150);
      const opened = probe.opened();
      $("#message").value = "Are you there?";
      $("#composer").requestSubmit();
      await sleep(150);
      return { ...opened, after: probe.turns(), box: $("#message").value };
    },
    startLate: async () => {
      const before = probe.start();
      window.SCENARIO.then.forEach(window.emit);
      await sleep(100);
      return { before, after: probe.start() };
    },
    reading: () => ({ reply: lines($(".turn .prose p")), composer: $(".composer textarea").getBoundingClientRect().width }),
    turns: () => $$("#turns > li").map((li) => [li.className, li.textContent.trim()]),
    ownAnswer: async (words) => {
      const block = $(".question");
      block.querySelector("textarea").value = words;
      block.querySelector("[data-own]").click();
      await new Promise((r) => setTimeout(r, 100));
      return { disabled: $$(".question button, .question textarea").some((c) => c.disabled), value: block.querySelector("textarea").value,
        problem: block.querySelector(".problem").textContent, answered: block.querySelector(".answered")?.textContent ?? null, sent: window.sent };
    },
    /** T464: each chip in a list as [name, kind, has a thumbnail]. */
    chips: (within) => $$(within + " .chip").map((c) => [c.querySelector(".name").textContent, c.dataset.kind, Boolean(c.querySelector("img"))]),
    attach: async ({ text, remove, send = true }) => {
      $("#message").value = text;
      $("#attach").click();
      await sleep(150);
      const before = probe.chips("#pending");
      const removeLabel = $("#pending button.remove")?.getAttribute("aria-label") ?? null;
      if (remove) $$("#pending .chip").find((c) => c.querySelector(".name").textContent === remove).querySelector("button.remove").click();
      await sleep(50);
      if (send) $("#composer").requestSubmit();
      await sleep(150);
      return { before, after: probe.chips("#pending"), sent: window.sent, files: window.sentFiles, box: $("#message").value,
        label: $("#attach").getAttribute("aria-label"), removeLabel };
    },
    drop: async (names) => {
      const data = new DataTransfer();
      for (const name of names) data.items.add(new File(["x"], name));
      const fire = (type) => { const e = new DragEvent(type, { dataTransfer: data, bubbles: true, cancelable: true }); $("#chat-scroll").dispatchEvent(e); return e.defaultPrevented; };
      const over = [fire("dragenter"), fire("dragover")];
      const showing = $("#conversation").classList.contains("dropping");
      const dropped = fire("drop");
      await sleep(150);
      return { over, showing, dropped, after: $("#conversation").classList.contains("dropping"), pending: probe.chips("#pending"), sent: window.sent };
    },
    sentChips: () => {
      const item = $("#turns > li.user");
      return { bubble: item.querySelector(".bubble").textContent, chips: probe.chips("#turns"), paths: item.textContent.includes("/Users/") };
    },
    composer: () => ({ sent: window.sent, box: $("#message").value }),
    /** A paste of the given [type, text] items into the message box: was the page's own paste (the default) stopped? */
    paste: async (items) => {
      const data = new DataTransfer();
      for (const [type, value] of items) typeof value === "string" ? data.setData(type, value) : data.items.add(new File([new Uint8Array(value.bytes)], value.name, { type }));
      const event = new ClipboardEvent("paste", { clipboardData: data, bubbles: true, cancelable: true });
      $("#message").dispatchEvent(event);
      await sleep(200);
      return { stopped: event.defaultPrevented, saved: window.saved, pending: probe.chips("#pending") };
    },
    keyed: () => ({ focused: window.FOCUSED, sent: window.sent }),
    header: () => ({ ...probe.top(), emptyTurns: $$(".turn.coordinator").filter((t) => shown(t) && !t.querySelector(".body")?.textContent.trim()).length }),
    newMark: () => { const row = $(".row.new"); return row && { title: getComputedStyle(row.querySelector(".title")).fontWeight,
      meta: getComputedStyle(row.querySelector(".meta")).fontWeight, metaColor: getComputedStyle(row.querySelector(".meta")).color,
      ink: getComputedStyle(row.querySelector(".title")).color }; },
    empty: () => $$(".empty-line").filter(shown).map((el) => el.textContent),
    names: () => {
      const outside = $$(".list *, .content-head *").filter((el) => shown(el) && [...el.childNodes].some((n) => n.nodeType === 3 && n.textContent.includes("Zed")));
      return { outside: outside.map((el) => el.id || el.className) };
    },
    bars: () => ({ bars: $$(".strip, .content-head").filter(shown).length, count: shown($("#strip-count")) ? $("#strip-count").textContent : null,
      needsPrimary: $("#strip-count").classList.contains("primary"),
      name: shown($("#strip-assistant")) || $$(".content-head .logo").some(shown) }),
    /** What the top says: the shown name, any shown state words beside it, and the conversation header's meta. */
    top: () => ({ assistant: window.SCENARIO.assistant || "Zed", top: { name: $$("#assistant, #strip-assistant").filter(shown).map((el) => el.textContent)[0],
      state: $$(".state").filter((el) => shown(el) && el.textContent.trim()).map((el) => el.textContent), meta: $("#content-meta").textContent } }),
    send: () => {
      const send = $("#composer button[type=submit]"), box = $("#message").getBoundingClientRect(), b = send.getBoundingClientRect();
      const style = getComputedStyle(send);
      return { inside: b.left >= box.left && b.right <= box.right && b.top >= box.top && b.bottom <= box.bottom, atRight: box.right - b.right <= 16,
        fill: rgb(style.backgroundColor)[3] === 0, border: parseFloat(style.borderTopWidth) === 0 || rgb(style.borderTopColor)[3] === 0, bold: Number(style.fontWeight) >= 600 };
    },
    modelLine: () => {
      const line = $("#model-line"), marked = $("#model-line .marked");
      if (!shown(line)) return null;
      const box = line.getBoundingClientRect(), composer = $("#composer").getBoundingClientRect();
      const accent = getComputedStyle(document.documentElement).getPropertyValue("--color-accent");
      const muted = getComputedStyle(document.documentElement).getPropertyValue("--color-muted");
      return { text: line.textContent, oneLine: lines(line).length === 1, under: box.top >= $("#message").getBoundingClientRect().bottom - 1,
        inside: box.left >= composer.left - 1 && box.right <= composer.right + 1,
        markedAccent: Boolean(marked) && rgb(getComputedStyle(marked).color).join() === rgb(accent).join(),
        restMuted: rgb(getComputedStyle(line).color).join() === rgb(muted).join() };
    },
    /** T455: the model line as parts: the button's words, any waiting pick, the context; or its plain text with no button. */
    pickerLine: () => {
      const pick = $("#model-line .pick");
      return pick ? { button: [...pick.querySelectorAll(".model, .effort")].map((e) => e.textContent), waits: $("#model-line .waits")?.textContent ?? null,
        context: $("#model-line .context")?.textContent ?? null, bordered: parseFloat(getComputedStyle(pick).borderTopWidth) > 0 }
        : { plain: $("#model-line").textContent };
    },
    pickerOpen: async () => {
      $("#model-line .pick").click();
      await sleep(100);
      const panel = $("#picker");
      const open = { shown: shown(panel), expanded: $("#model-line .pick").getAttribute("aria-expanded"),
        models: $$("#picker .models button").map((b) => [b.querySelector(".name").textContent, b.getAttribute("aria-checked")]),
        efforts: $$("#picker .efforts button").map((b) => [b.textContent, b.getAttribute("aria-checked")]), focused: document.activeElement?.textContent ?? null };
      document.activeElement.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowDown", bubbles: true }));
      const arrowed = document.activeElement?.querySelector(".name")?.textContent ?? null;
      document.activeElement.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
      await sleep(50);
      return { open, arrowed, closed: !shown(panel), picked: window.picked, refocused: document.activeElement === $("#model-line .pick") };
    },
    pickerFoot: async () => {
      $("#model-line .pick").click();
      await sleep(50);
      return $("#picker .foot")?.textContent ?? null;
    },
    pickerSwitch: async () => {
      $("#model-line .pick").click();
      await sleep(50);
      $$("#picker .models button").find((b) => b.textContent.startsWith("Opus 5.5")).click();
      await sleep(50);
      const efforts = $$("#picker .efforts button").map((b) => [b.textContent, b.getAttribute("aria-checked")]);
      const stillOpen = shown($("#picker"));
      $$("#picker .efforts button").find((b) => b.textContent === "medium").click();
      await sleep(50);
      return { efforts, stillOpen, closed: !shown($("#picker")), picked: window.picked };
    },
    pickerNoEffort: async () => {
      $("#model-line .pick").click();
      await sleep(50);
      $$("#picker .models button").find((b) => b.textContent.startsWith("Haiku 5.5")).click();
      await sleep(50);
      return { closed: !shown($("#picker")), picked: window.picked };
    },
    selectedRow: async (selector) => {
      $(selector).click();
      await new Promise((r) => setTimeout(r, 150));
      const row = $(".row[aria-current='true']");
      const style = getComputedStyle(row);
      const ink = getComputedStyle(document.documentElement).getPropertyValue("--color-ink").trim();
      return { shadow: style.boxShadow, fillIsInk: rgb(style.backgroundColor).join() === rgb(ink).join(),
        title: ratio(getComputedStyle(row.querySelector(".title")).color, style.backgroundColor) >= 4.5,
        meta: ratio(getComputedStyle(row.querySelector(".meta")).color, style.backgroundColor) >= 4.5 };
    },
    activity: async () => {
      $(".activity summary").click();
      await new Promise((r) => setTimeout(r, 300));
      const scroller = $("#chat-scroll").getBoundingClientRect();
      const entries = $$(".activity ol > li");
      return { entries: entries.length, oneRow: entries.every((li) => Math.abs(li.querySelector("time").getBoundingClientRect().top - li.querySelector("time + *").getBoundingClientRect().top) < 4),
        inView: entries.every((li) => li.getBoundingClientRect().bottom <= scroller.bottom + 1) };
    },
    line: () => {
      const line = $("#turns > .status-line");
      if (!line) return null;
      const before = [...$$("#turns > li")].slice(0, [...$$("#turns > li")].indexOf(line)).filter(shown).at(-1);
      const words = line.querySelector(".words");
      return { text: line.textContent.trim(), title: words.title, before: before ? [before.className, before.querySelector(".who").textContent, before.textContent.trim()] : null,
        last: line === $("#turns > li:last-child"), column: Math.round(line.getBoundingClientRect().left - $("#turns").getBoundingClientRect().left - parseFloat(getComputedStyle($("#turns")).gridTemplateColumns)), // the reading column's left edge
        indent: Math.round(words.getBoundingClientRect().left - line.getBoundingClientRect().left), oneLine: lines(words).length === 1, cut: words.scrollWidth > words.clientWidth };
    },
    scrolled: () => { const s = $("#chat-scroll"); return s.scrollHeight > s.clientHeight && s.scrollTop + s.clientHeight >= s.scrollHeight - 1; },
    table: () => $$(".prose td").filter((td) => td.textContent.trim().length <= 12).map((td) => [td.textContent.trim(), lines(td).length]),
    spacing: () => {
      // as the eye reads it: from the text of one row to the text of the next (a row's padding is space too)
      const box = (s) => $(s).getBoundingClientRect();
      // T427: the Board row joins the conversation's group, so the group is what sits evenly between Needs you and Workers (T488: the Team row is last in it)
      return { above: Math.round(box("#conversation-rows .title").top - box(".who-bar").bottom),
        below: Math.round(box("#workers-title").top - box("#team-rows .meta").bottom) };
    },
    contrast: () => {
      const primary = $$("button.primary").find(shown);
      const selected = $(".row[aria-current='true']");
      const shadow = getComputedStyle(selected).boxShadow;
      const permission = $(".turn.permission .lead");
      const count = $("#needs-count");
      const list = bg($(".sections"));
      const box = $$("textarea").find(shown);
      return {
        primaryLabel: ratio(getComputedStyle(primary).color, getComputedStyle(primary).backgroundColor),
        rowMeta: text($$(".row .meta").find(shown)), sectionHead: text($(".sections h2")),
        permission: text(permission), count: text(count),
        logo: ratio(getComputedStyle($(".list .logo")).fill, list),
        selection: shadow === "none" ? ratio(bg(selected), list) : ratio(/rgba?\\([^)]*\\)|oklch\\([^)]*\\)|#\\w+/.exec(shadow)[0], list),
        inputBorder: ratio(getComputedStyle(box).borderTopColor, bg(box.parentElement)),
        send: text($("#composer button[type=submit]")),
        modelLine: $("#model-line") ? text($("#model-line")) : 0, modelContext: $("#model-line .marked") ? text($("#model-line .marked")) : 0,
      };
    },
    // T488: the Team page
    team: () => {
      const profile = $("#team-profile");
      return {
        title: $("#content-title").textContent, meta: $("#content-meta").textContent, page: shown($("#team-view")), chat: shown($("#conversation")), board: shown($("#board-view")), settings: shown($("#settings-view")),
        selected: $$(".row[aria-current='true'], #settings-open[aria-current='true']").map((el) => el.id || el.closest("ul").id), reads: window.reads,
        roster: $$("#team-roster .pick").map((b) => ({ name: b.querySelector(".title").textContent.trim(), meta: b.querySelector(".meta").textContent.trim(), usage: b.querySelector(".usage")?.textContent.trim() ?? null, current: b.getAttribute("aria-current") === "true",
          swatch: b.querySelector(".face").style.getPropertyValue("--swatch"), initial: b.querySelector(".face").textContent.trim() })),
        profile: profile && { name: profile.querySelector("h3").textContent.trim(), line: profile.querySelector(".colour-word").textContent.trim(), swatch: profile.querySelector(".face").style.getPropertyValue("--swatch"),
          facts: $$("#team-profile .facts > div").map((d) => [d.querySelector("dt").textContent.trim(), d.querySelector("dd").textContent.trim()]),
          skills: $$("#team-profile .chip").map((c) => c.textContent.trim()), noSkills: profile.querySelector(".none")?.textContent.trim() ?? null, skillsLine: Boolean(profile.querySelector(".line")),
          usage: profile.querySelector("#team-usage") && { heading: profile.querySelector("#team-usage h4").textContent.trim(), kinds: $$("#team-usage .kinds > div").map((d) => [d.querySelector("dt").textContent.trim(), d.querySelector("dd").textContent.trim()]),
            tasks: $$("#team-usage .tasks li:not(.more)").map((li) => [...li.children].map((c) => c.textContent.trim())), more: profile.querySelector("#team-usage .more")?.textContent.trim() ?? null,
            none: profile.querySelector("#team-usage .no-usage")?.textContent.trim() ?? null } },
        faceKinds: $$("#team-roster .pick .face").map(kindOf), profileFace: profile && kindOf(profile.querySelector(".face")), traits: $$("#team-traits .chip").map((c) => c.textContent.trim()), traitsLine: Boolean($("#team-traits")),
        banner: shown($("#team-banner")) ? $("#team-banner").textContent.trim() : null, nobody: shown($("#team-nobody")) ? $("#team-nobody").textContent.trim() : null,
        refused: $$("#team-refused li").map((li) => li.textContent.trim()), controls: $$("#team-view input, #team-view select, #team-view textarea").length,
      };
    },
    teamLeft: async () => ({ page: shown($("#team-view")), selected: $$(".row[aria-current='true']").map((el) => el.closest("ul").id), entrySelected: $("#settings-open")?.getAttribute("aria-current") === "true",
      chat: shown($("#conversation")), board: shown($("#board-view")), settings: shown($("#settings-view")) }),
    teamCannotRead: async () => {
      const state = () => ({ problem: shown($("#team-problem-box")) ? $("#team-problem").textContent.trim() : null, retry: shown($("#team-retry")), roster: $$("#team-roster .pick").length, profile: Boolean($("#team-profile")) });
      const first = state();
      $("#team-retry").click();
      await sleep(300);
      return { ...first, reads: window.reads };
    },
    teamReading: async () => {
      $("#conversation-rows .row").click();
      window.HOLD_READ = true; // the next read stays open
      $("#team-rows .row").click();
      await sleep(150);
      const reading = { note: shown($("#team-note")) ? $("#team-note").textContent.trim() : null, roster: $$("#team-roster .pick").length, nobody: shown($("#team-nobody")) };
      window.RELEASE_READ();
      await sleep(300);
      return { reading, after: { note: shown($("#team-note")), roster: $$("#team-roster .pick").length } };
    },
    teamFocus: async () => {
      window.SETTINGS_NOW.team.teammates[0].skills = ["review-change"]; // a teammate file edited by hand
      const before = $$("#team-roster .pick")[1].querySelector(".title").textContent.trim();
      $$("#team-roster .pick")[1].click();
      window.dispatchEvent(new Event("focus"));
      await sleep(300);
      return { before, skills: $$("#team-profile .chip").map((c) => c.textContent.trim()), name: $("#team-profile h3").textContent.trim(), reads: window.reads };
    },
    teamContrast: async () => {
      const ratios = {}, measure = (sels) => sels.forEach((sel) => { ratios[sel] = $(sel) ? text($(sel)) : null; });
      $("#team-roster li:nth-child(2) .pick").click(); // Maya: skills as chips
      await sleep(100);
      measure(["#team-profile h3", "#team-profile .colour-word", "#team-profile .facts dd", "#team-profile .facts dt", "#team-profile .k", "#team-profile .chip",
        "#team-roster .pick:not([aria-current]) .title", "#team-roster .pick:not([aria-current]) .meta", "#team-roster .pick[aria-current='true'] .title", "#team-roster .pick[aria-current='true'] .meta"]);
      $("#team-roster li:nth-child(3) .pick").click(); // Ben: no skills, in words
      await sleep(100);
      measure(["#team-profile .none"]);
      return ratios;
    },
    teamLayout: () => { const view = $("#team-view"); return { sideways: view.scrollWidth > view.clientWidth || document.body.scrollWidth > window.innerWidth, shown: shown(view), roster: shown($("#team-roster")), profile: shown($("#team-profile")) }; },
    // T519: where things land
    views: () => ["conversation", "board-view", "settings-view", "team-view", "team-chat-view", "worker-view"].filter((id) => shown($("#" + id))),
    settingsFrom: async () => {
      const before = { title: $("#content-title").textContent, views: probe.views() };
      $("#settings-open").click();
      await sleep(150);
      return { before, after: probe.views() };
    },
    rosterRows: () => {
      const list = $("#settings-detail .roster").getBoundingClientRect();
      const rows = $$("#settings-detail .roster .mate-row").map((r) => r.getBoundingClientRect());
      return { rows: rows.length, span: rows.filter((r) => Math.abs(r.width - list.width) < 1).length, lines: new Set(rows.map((r) => Math.round(r.top))).size };
    },
    pickerWidth: () => {
      const pick = $("#model-line .pick"), drawn = pick.getBoundingClientRect().width;
      pick.style.width = "max-content";
      const natural = pick.getBoundingClientRect().width;
      pick.style.width = "";
      return { drawn, natural };
    },
    teamBoxes: () => {
      const list = $("#team-roster").getBoundingClientRect(), profile = $("#team-detail").getBoundingClientRect();
      return { fill: $$("#team-roster .pick").every((c) => Math.abs(c.getBoundingClientRect().width - c.parentElement.getBoundingClientRect().width) < 1),
        beside: profile.left >= list.right, below: profile.top >= list.bottom };
    },
    // T487: the Settings page
    settings: () => ({ title: $("#content-title").textContent, page: shown($("#settings-view")), chat: shown($("#conversation")), board: shown($("#board-view")),
      selected: $$(".row[aria-current='true'], #settings-open[aria-current='true']").map((el) => el.id || el.className), entry: $("#settings-open")?.closest(".list-foot") !== null,
      besideTheme: Boolean($("#settings-open")) && $("#settings-open").parentElement === $("#theme").parentElement }),
    settingsLeft: async () => ({ page: shown($("#settings-view")), selected: $$(".row[aria-current='true']").map((el) => el.closest("ul").id), entrySelected: $("#settings-open")?.getAttribute("aria-current") === "true",
      chat: shown($("#conversation")), board: shown($("#board-view")) }),
    settingsSave: async () => {
      const box = $("[data-field='auto_merge']"), save = $(".pane:not([hidden]) [data-save]"), discard = $(".pane:not([hidden]) [data-discard]");
      const held = { checked: box.checked, sent: window.changes.length, save: !save.disabled, discard: !discard.disabled };
      save.click();
      await sleep(300);
      const after = $("[data-field='auto_merge']");
      return { held, changes: window.changes, checked: after.checked, saveAfter: !$(".pane:not([hidden]) [data-save]").disabled, status: $(".pane:not([hidden]) [data-status]").textContent.trim() };
    },
    settingsRefused: async () => {
      $(".pane:not([hidden]) [data-save]").click();
      await sleep(300);
      return { status: $(".pane:not([hidden]) [data-status]").textContent.trim(), checked: $("[data-field='auto_merge']").checked, changes: window.changes.length };
    },
    settingsReadAfterSave: async () => {
      window.HOLD_READ = true;
      window.dispatchEvent(new Event("focus")); // the focus read starts and stays open
      await sleep(100);
      $("[data-field='auto_merge']").click();
      $(".pane:not([hidden]) [data-save]").click();
      await sleep(300);
      window.RELEASE_READ();
      await sleep(300);
      return { checked: $("[data-field='auto_merge']").checked, changes: window.changes, reads: window.reads };
    },
    settingsLabels: () => {
      const name = (el) => el.getAttribute("aria-labelledby").split(" ").map((id) => document.getElementById(id)?.textContent.trim()).join(" ");
      return ["model:qa", "effort:qa", "model:build", "effort:build"].map((id) => name($("[data-field='" + id + "']")));
    },
    settingsAnnounced: async () => {
      const live = $("#settings-live");
      $(".pane:not([hidden]) [data-save]").click();
      await sleep(300);
      return { exists: Boolean(live), same: live === $("#settings-live"), attached: document.contains(live), role: live?.getAttribute("role"), text: live?.textContent.trim() ?? null,
        rebuilt: $$("#settings-detail [aria-live]").length };
    },
    settingsLimit: async () => {
      const field = $("[data-field='max-sessions']");
      const typed = { value: field.value, focused: document.activeElement === field };
      $(".pane:not([hidden]) [data-save]").click();
      await sleep(300);
      return { typed, changes: window.changes };
    },
    settingsGroups: async () => {
      const list = () => $$("#settings-groups > ul button").map((b) => [b.dataset.group, b.querySelector(".meta")?.textContent.trim() ?? "", b.getAttribute("aria-current") === "true"]);
      const first = list();
      const panes = () => $$("#settings-detail .pane").filter(shown).map((p) => p.dataset.group);
      const opened = panes();
      $("#settings-groups [data-group='go-aheads']").click();
      await sleep(100);
      $("[data-field='auto_merge']").click();
      await sleep(100);
      $("#settings-groups [data-group='sessions']").click();
      await sleep(100);
      const sessions = panes();
      $("#settings-groups [data-group='go-aheads']").click();
      await sleep(100);
      return { first, opened, sessions, back: panes(), kept: { unticked: !$("[data-field='auto_merge']").checked, save: !$(".pane:not([hidden]) [data-save]").disabled } };
    },
    settingsModels: async () => {
      const row = (id) => $("[data-field='" + id + "']"), options = (id) => [...row(id).options].map((o) => o.textContent.trim());
      const seen = { textFields: $$("#settings-detail .pane:not([hidden]) input[type=text], #settings-detail textarea").length, model: row("model:qa").tagName, effort: row("effort:qa").tagName,
        picked: row("model:qa").selectedOptions[0]?.textContent.trim(), effortOff: row("effort:qa").disabled, note: $("[data-note='effort:qa']")?.textContent.trim() ?? null };
      const pick = async (text) => { const select = row("model:qa"); select.value = [...select.options].find((o) => o.textContent.trim() === text).value; select.dispatchEvent(new Event("change", { bubbles: true })); await sleep(100); };
      await pick("Opus 5.5");
      const opus = { effortOff: row("effort:qa").disabled, efforts: options("effort:qa").slice(1) };
      $(".pane:not([hidden]) [data-save]").click();
      await sleep(300);
      return { ...seen, opus, sent: window.changes };
    },
    settingsNoModels: () => ({ model: $("[data-field='model:all']").disabled, effort: $("[data-field='effort:all']").disabled, tag: $("[data-field='model:all']").tagName, line: $("#settings-models-unread")?.textContent.trim() ?? null, retry: Boolean($("#settings-retry")) }),
    settingsTeam: () => ({ mode: $("[data-field='team-mode']").checked,
      rows: $$("#settings-detail .roster .mate-row").map((li) => ({ name: li.querySelector(".name").textContent.trim(), colour: li.querySelector(".swatch")?.style.getPropertyValue("--swatch") ?? "", swatch: Boolean(li.querySelector(".swatch")),
        facts: [...li.querySelectorAll(".facts span")].map((f) => f.textContent.trim()), edit: Boolean(li.querySelector("[data-edit]")), remove: Boolean(li.querySelector("[data-remove]")) })),
      empty: $(".pane[data-group='team'] .note")?.textContent.trim() ?? null, add: Boolean($("[data-add]")), readOnly: Boolean($(".pane[data-group='team'] .tag")) }),
    roster: async () => {
      await sleep(300);
      const dlg = $("#roster-dialog"), open = Boolean(dlg?.open), at = (selector) => dlg?.querySelector(selector);
      return { dialog: { open, title: at("h4")?.textContent.trim() ?? null, name: at("[data-field='roster-name']")?.value ?? null, colour: at("[data-field='roster-colour']")?.value ?? null,
          problem: at("[data-problem]")?.textContent.trim() ?? "", question: at(".question")?.textContent.trim() ?? null, warning: at(".warning")?.textContent.trim() ?? null,
          confirm: at("[data-confirm]")?.textContent.trim() ?? null, keep: at("[data-keep]")?.textContent.trim() ?? null, note: at("[data-role-note]")?.textContent.trim() ?? null,
          roles: [...(dlg?.querySelectorAll("[data-role]") ?? [])].filter((c) => c.checked).map((c) => c.dataset.role), seniority: [...(dlg?.querySelectorAll("[data-seniority]") ?? [])].filter((c) => c.checked).map((c) => c.dataset.seniority),
          models: [...(at("[data-field='roster-model']")?.options ?? [])].map((o) => o.textContent.trim()), submit: at("[data-submit]")?.textContent.trim() ?? null },
        rows: $$("#settings-detail .roster .mate-row").map((li) => ({ name: li.querySelector(".name").textContent.trim(), facts: [...li.querySelectorAll(".facts span")].map((f) => f.textContent.trim()),
          edit: Boolean(li.querySelector("[data-edit]")), remove: Boolean(li.querySelector("[data-remove]")), leaving: li.querySelector(".leaving")?.textContent.trim() ?? null })),
        former: $$("#settings-detail .former .mate-row").map((li) => [li.querySelector(".name").textContent.trim(), Boolean(li.querySelector("[data-rehire]"))]),
        voice: dlg && { ticked: [...dlg.querySelectorAll("[data-trait]")].filter((c) => c.checked).map((c) => c.dataset.trait), disabled: [...dlg.querySelectorAll("[data-trait]")].filter((c) => c.disabled).map((c) => c.dataset.trait),
          boxes: dlg.querySelectorAll("[data-trait]").length, byHand: dlg.querySelector("[data-voice] .note")?.textContent.trim() ?? null,
          faces: [...dlg.querySelectorAll(".face-pick")].map((b) => [b.dataset.faceNumber, b.getAttribute("aria-pressed")]), looks: [...dlg.querySelectorAll(".face-pick")].map((b) => [b.getAttribute("aria-pressed"), getComputedStyle(b).backgroundColor, getComputedStyle(b).borderColor]), own: dlg.querySelector(".own-picture img") ? "picture" : null, released: window.released ?? [] },
        changes: window.teamChanges, proposed: window.proposed, empty: $(".pane[data-group='team'] .note")?.textContent.trim() ?? null, reads: window.reads };
    },
    levels: async () => {
      await sleep(200);
      const pane = $(".pane[data-group='levels']"), field = (id) => pane?.querySelector("[data-field='" + id + "']");
      return { shown: Boolean(pane && shown(pane)), note: pane?.querySelector("p.note")?.textContent.trim() ?? null, rows: $$(".pane[data-group='levels'] .mt-name").map((n) => n.textContent.trim()),
        tags: ["junior", "mid", "senior"].map((l) => [field("level-model:" + l)?.tagName, field("level-effort:" + l)?.tagName]), junior: [field("level-model:junior")?.value, field("level-effort:junior")?.value],
        sent: window.changes, status: pane?.querySelector("[data-status]")?.textContent.trim() ?? null };
    },
    skillsSave: async () => {
      await sleep(300);
      const ticked = (slug) => $$("[data-field='skills:" + slug + "'][data-skill]").filter((b) => b.checked).map((b) => b.dataset.skill);
      return { maya: ticked("maya"), ben: ticked("ben"), boxes: $$("[data-field='skills:maya'][data-skill]").map((b) => b.dataset.skill), kept: $("[data-kept='ben']")?.textContent.trim() ?? null,
        sent: window.teamChanges, status: $(".pane[data-group='skills'] [data-status]")?.textContent.trim() ?? null, reads: window.reads };
    },
    advancedFold: async () => {
      const listed = () => $$("#settings-groups > ul button").map((b) => b.dataset.group), fold = $("#settings-groups .fold"), levels = () => $("#settings-groups [data-group='levels']");
      const closed = { listed: listed(), open: fold.open, summary: fold.querySelector("summary").textContent.trim(), levelsShown: levels().checkVisibility(), pane: shown($(".pane[data-group='levels']")) };
      fold.querySelector("summary").click();
      await sleep(100);
      const opened = { open: fold.open, levelsShown: levels().checkVisibility(), listed: listed() };
      levels().click();
      await sleep(100);
      return { closed, opened, pane: shown($(".pane[data-group='levels']")), current: levels().getAttribute("aria-current") };
    },
    advancedKept: async () => {
      await sleep(300);
      const levels = $("#settings-groups [data-group='levels']");
      return { open: $("#settings-groups .fold").open, current: levels?.getAttribute("aria-current") ?? null, pane: shown($(".pane[data-group='levels']")), sent: window.changes, reads: window.reads };
    },
    levelsStale: async () => {
      await sleep(200);
      const pane = $(".pane[data-group='levels']");
      return { problems: $$(".pane[data-group='levels'] p.problem").map((p) => p.textContent.trim()), mid: pane?.querySelector("[data-field='level-effort:mid']")?.value ?? null, status: pane?.querySelector("[data-status]")?.textContent.trim() ?? null };
    },
    settingsCannotRead: async () => {
      const seen = { problem: $("#settings-problem")?.textContent.trim() ?? null, retry: shown($("#settings-retry")), fields: $$("[data-field]").filter(shown).length, groups: $$("#settings-groups button").filter(shown).length };
      window.SETTINGS_NOW = structuredClone(window.SCENARIO.settings);
      $("#settings-retry").click();
      await sleep(200);
      return { ...seen, reads: window.reads };
    },
    settingsLayout: () => { const view = $("#settings-view"); return { sideways: view.scrollWidth > view.clientWidth || document.body.scrollWidth > window.innerWidth, shown: shown(view) }; },
    settingsContrast: async () => {
      const ratios = {};
      for (const group of ["go-aheads", "models"]) {
        $("#settings-groups [data-group='" + group + "']").click();
        await sleep(100);
        const pane = ".pane:not([hidden]) ";
        const parts = { label: $(pane + ".label"), hint: $(pane + ".hint"), intro: $(pane + ".intro"), name: $(pane + ".mt-name"), select: $(pane + "select"), save: $(pane + "[data-save]"), discard: $(pane + "[data-discard]") };
        for (const [name, el] of Object.entries(parts)) if (el) ratios[group + " " + name] = text(el);
        const box = parts.select;
        if (box) ratios[group + " select border"] = ratio(getComputedStyle(box).borderTopColor, bg(box.parentElement));
      }
      Object.assign(ratios, { title: text($("#content-title")), group: text($("#settings-groups .title")), meta: text($("#settings-groups .meta")), current: text($("#settings-groups [aria-current='true']")) });
      return ratios;
    },
    workersToday: async () => {
      await sleep(200); // /workers.json is read after the board
      const note = $("#workers-note");
      return { heading: $("#workers-title").textContent, note: shown(note) ? note.textContent : null,
        rows: $$("#worker-rows .row").map((r) => [r.querySelector(".title").textContent.trim(), r.querySelector(".meta").textContent.trim(), Boolean(r.querySelector(".meta .waiting"))]),
        faces: $$("#worker-rows .row").map((r) => { const f = r.querySelector(".face"); return f && { initial: f.textContent.trim(), swatch: f.style.getPropertyValue("--swatch"), circle: getComputedStyle(f).borderRadius === "50%" }; }),
        faceKinds: $$("#worker-rows .row").map((r) => { const f = r.querySelector(".face"); return f && kindOf(f); }) };
    },
    channel: async () => {
      await sleep(300); // the page reads /chat.json when it opens
      const one = (li) => ({ initial: li.querySelector(".face").textContent.trim(), swatch: li.querySelector(".face").style.getPropertyValue("--swatch"), name: li.querySelector(".name").textContent.trim(),
        text: li.querySelector(".text").textContent.trim(), time: li.querySelector("time").textContent.trim(), replies: li.querySelector(".replies")?.textContent.trim() ?? null });
      const thread = $("#team-chat-thread"), posts = $("#team-chat-posts");
      const note = $("#team-chat-note");
      return { state: shown($("#team-chat-page")) ? "ready" : shown(note) ? note.textContent : null, posts: $$("#team-chat-posts > li").map(one),
        thread: shown(thread) ? { title: $("#thread-title").textContent.trim(), messages: $$("#thread-messages > li").map(one),
          onTheRight: thread.getBoundingClientRect().left >= posts.getBoundingClientRect().right - 1, replyOpen: $$("#team-chat-posts .replies[aria-expanded='true']").length } : null,
        tasksBeside: $$("#team-chat-view nav").length, reads: window.chatReads };
    },
    channelLayout: async () => { await sleep(300); const view = $("#team-chat-view"); return { sideways: view.scrollWidth > view.clientWidth || document.body.scrollWidth > window.innerWidth, shown: shown(view), thread: shown($("#team-chat-thread")) }; },
    teamChatEntry: async () => {
      await sleep(200); // team_mode comes with the board
      const view = $("#team-chat-view");
      return { rows: $$("#team-chat-rows .row").map((r) => [r.querySelector(".title").textContent.trim(), r.getAttribute("aria-current") === "true"]),
        page: shown(view), title: $("#content-title").textContent, conversation: shown($("#conversation")), selected: $$(".row[aria-current='true']").map((el) => el.closest("ul").id) };
    },
    needsCount: async () => {
      const count = $("#needs-count");
      const seen = { count: shown(count) ? count.textContent : null, sections: $$(".sections h2").map((h) => h.textContent),
        needsList: Boolean($("#needs-rows, #later, #card-view")), besideName: shown(count) && Math.abs(count.getBoundingClientRect().top - $("#assistant").getBoundingClientRect().top) < 24 };
      if (shown(count)) { count.click(); await sleep(100); }
      return { ...seen, sent: window.sent };
    },
    planInChat: async () => {
      await sleep(200); // the plan is read from the board
      const plan = $(".prose .plan");
      const seen = { plan: plan?.textContent.trim() ?? null, headings: $$(".prose .plan h1, .prose .plan h2").filter(shown).map((h) => h.textContent),
        code: $$(".prose .plan pre").length, id: $(".question[data-question-id] .question-id")?.textContent ?? null,
        approve: $$(".question.approve button").filter(shown).map((b) => b.textContent), commands: /bin\\/hw/.test($("#turns").textContent) };
      $(".question[data-question-id] .option.recommended button").click();
      await sleep(100);
      $(".question.approve .option button").click();
      await sleep(100);
      return { ...seen, sent: window.sent };
    },
    permissionInChat: async () => {
      const item = $(".turn.permission");
      const seen = { text: item?.textContent ?? null, buttons: $$(".turn.permission button").map((b) => b.textContent), line: $("#turns > .status-line")?.textContent.trim() ?? null };
      $$(".turn.permission button").find((b) => b.textContent === "Allow").click();
      await sleep(50);
      window.emit({ type: "permission-closed", id: "p1" });
      await sleep(50);
      return { ...seen, answered: window.answered, after: $(".turn.permission")?.textContent ?? null, buttonsAfter: $$(".turn.permission button").length };
    },
  };
})();`;

const centre = (page, selector) => page.executeJavaScript(`(() => { const e = document.querySelector(${JSON.stringify(selector)}); if (e.closest("dialog")) e.scrollIntoView({ block: "nearest" }); const b = e.getBoundingClientRect(); // a tall dialog scrolls: a user scrolls to the button first
  return { x: Math.round(b.left + b.width / 2), y: Math.round(b.top + b.height / 2) }; })()`);

async function click(page, { x, y }, clickCount) {
  page.sendInputEvent({ type: "mouseDown", x, y, button: "left", clickCount });
  page.sendInputEvent({ type: "mouseUp", x, y, button: "left", clickCount });
  await wait(120);
}

async function key(page, keyCode, modifiers = []) {
  page.sendInputEvent({ type: "keyDown", keyCode, modifiers });
  if (keyCode === "Enter") page.sendInputEvent({ type: "char", keyCode, modifiers }); // a key press's default action comes with its char event (T452)
  page.sendInputEvent({ type: "keyUp", keyCode, modifiers });
  await wait(60);
}

/** Real input (T452), one step each: a press at an element's centre, a key, Tab until an element has focus, typed words. */
const INPUT = {
  press: async (page, selector) => click(page, await centre(page, selector), 1),
  key,
  shiftEnter: (page) => key(page, "Enter", ["shift"]),
  tabTo: async (page, selector) => {
    const focused = () => page.executeJavaScript(`document.activeElement === document.querySelector(${JSON.stringify(selector)})`);
    for (let presses = 0; presses < 20 && !(await focused()); presses++) await key(page, "Tab");
    await page.executeJavaScript(`window.FOCUSED = ${await focused()}`);
  },
  type: async (page, words) => { for (const keyCode of words) page.sendInputEvent({ type: "char", keyCode }); await wait(60); },
};

app.whenReady().then(async () => {
  const dist = mkdtempSync(join(tmpdir(), "window-"));
  cpSync(join(RENDERER, ".."), dist, { recursive: true }); // the renderer imports ../shared
  const site = join(dist, "renderer");
  writeFileSync(join(site, "stub.js"), STUB);
  writeFileSync(join(site, "probe.js"), PROBE);
  writeFileSync(join(site, "card-html.js"), `window.CARD_HTML = ${JSON.stringify(Object.fromEntries([PLAN].map((t) => [t, renderCardText(t)])))};`);
  const index = readFileSync(join(RENDERER, "index.html"), "utf8");
  const results = {};
  const win = new BrowserWindow({ show: false, width: 1360, height: 860, webPreferences: { contextIsolation: true, sandbox: true, offscreen: Boolean(process.env.SHOTS) } }); // offscreen for SHOTS: a hidden window does not repaint what changed after its first frame
  guardNavigation(win.webContents, () => {});
  if (process.env.DEBUG) win.webContents.on("console-message", ({ message }) => console.log("console: " + message));
  for (const [name, scenario] of Object.entries(SCENARIOS)) {
    if (process.env.ONLY && !name.startsWith(process.env.ONLY)) continue; // ONLY=settings: just those scenarios, to iterate on a few
    writeFileSync(join(site, `${name}.js`), `window.SCENARIO = ${JSON.stringify(scenario)};`);
    writeFileSync(join(site, `${name}.html`), index.replace('<script type="module" src="renderer.js">',
      `<script src="${name}.js"></script><script src="card-html.js"></script><script src="stub.js"></script><script src="probe.js"></script><script type="module" src="renderer.js">`));
    win.setContentSize(scenario.width ?? 1360, 860);
    await win.loadFile(join(site, `${name}.html`));
    await wait(700);
    try {
      for (const [kind, what] of scenario.input ?? []) await INPUT[kind](win.webContents, what);
      if (scenario.input) await wait(300);
      results[name] = await win.webContents.executeJavaScript(scenario.probe);
    } catch (error) {
      results[name] = { error: String(error?.message ?? error) };
    }
    if (process.env.SHOTS) writeFileSync(join(process.env.SHOTS, `${name}.png`), (await win.capturePage()).toPNG()); // T428: screenshots for UI QA, into the folder SHOTS names
  }
  console.log("RESULT " + JSON.stringify(results));
  app.quit();
});
