// Run by Electron from window.test.ts (T422 round 2): the built window with a stubbed bridge, one load per scenario,
// each scenario's probe run in the page. Prints one line, "RESULT <json>" (scenario name to what its probe saw), and quits.
import { app, BrowserWindow, protocol } from "electron";
import { cpSync, mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { FRAME_PRIVILEGES, serveFrames } from "../../dist/main/frame-scheme.js";
import { guardNavigation } from "../../dist/main/navigation.js";
import { renderCardText, renderReply } from "../../dist/main/reply.js";

protocol.registerSchemesAsPrivileged([FRAME_PRIVILEGES]);
process.on("unhandledRejection", (error) => { console.log("ERROR " + (error?.stack ?? error)); app.exit(1); });
setTimeout(() => { console.log("ERROR timed out"); app.exit(1); }, 100_000).unref();
const RENDERER = join(import.meta.dirname, "..", "..", "dist", "renderer");
const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

const reply = (text) => ({ type: "reply", text, html: renderReply(text) });
const PROSE = "Both workers are started. The export is building and the retries are being planned, and I will tell you "
  + "when either needs a decision from you. Nothing else is waiting on you right now, so this is a good moment to read "
  + "the plan for the board's new column and to say whether the order of its steps is the one you want.";
const QUESTION = "```question\nInclude deleted mentions?\n* Exclude them: the ticket says active mentions\n- Include them: complete export\n```";
const QUESTION_CARD = "Q1170 (Engineering): Should the CSV export include deleted mentions?\n\nThe ticket does not say.";
const PLAN = "# Plan: add retries to the Slack sync\n\n## Steps\n\n1. Add the retry test.\n2. Retry three times.";
const TABLE = "| Step | What it does, in a sentence long enough to need the room this column has | Time |\n|---|---|---|\n"
  + "| 1 | Add the retry test that fails until the sync retries a dropped request three times | 30 min |\n"
  + "| 2 | Retry three times with a growing wait, then report the failure on the card | 20 min |";
const CARD_REPLY = "**Repos for T2:** which repos should I register?\n\n1. `acme/shop`\n2. `acme/shop-api`";
const DIAGRAM = "```mermaid\nflowchart LR\n  a[Plan] --> b[Build] --> c[Review] --> d[QA] --> e[PR] --> f[Merge] --> g[Deploy]\n```";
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
const opener = [idle, said(1, "Where are we?"), { type: "turn", wake: false }, reply(PROSE), idle];

/** Each scenario: what the board and the coordinator say, then a probe (page script) whose value is the result. */
const SCENARIOS = {
  reading: { events: opener, probe: "probe.reading()" },
  queued: {
    events: [idle, said(1, "Count to five."), { type: "turn", wake: false }, { type: "state", state: "working" },
      said(2, "And then stop.", true), reply("1 2 3 4 5"), { type: "delivered", id: 2 }, idle],
    probe: "probe.turns()",
  },
  questionNotSent: { events: [idle, said(1, "Ask me."), { type: "turn", wake: false }, reply(QUESTION), idle], sends: false, probe: "probe.ownAnswer('my words')" },
  questionSent: { events: [idle, said(1, "Ask me."), { type: "turn", wake: false }, reply(QUESTION), idle], probe: "probe.ownAnswer('my words')" },
  permission: {
    events: [idle, said(1, "Push it."), { type: "turn", wake: false }, { type: "state", state: "working" },
      { type: "permission", request: { id: "p1", tool: "Bash", input: "git push" } }],
    probe: "probe.header()",
  },
  newReply: {
    board: [card("T422", "question", QUESTION_CARD)],
    events: [idle, { type: "turn", wake: false }, reply("The review found two small things."), idle],
    probe: "probe.newMark()",
  },
  empty: { events: [], probe: "probe.empty()" },
  names: { events: opener, probe: "probe.names()" },
  hidden: { board: [card("T422", "question", QUESTION_CARD)], hidden: true, width: 720, events: opener, probe: "probe.bars()" },
  hiddenConversation: { hidden: true, width: 720, events: opener, probe: "probe.top()" },
  contrastLight: { board: [card("T422", "question", QUESTION_CARD)], events: [...opener, { type: "permission", request: { id: "p1", tool: "Bash", input: "ls" } }], probe: "probe.contrast()" },
  contrastDark: { theme: "dark", board: [card("T422", "question", QUESTION_CARD)], events: [...opener, { type: "permission", request: { id: "p1", tool: "Bash", input: "ls" } }], probe: "probe.contrast()" },
  questionCard: { board: [card("T422", "question", QUESTION_CARD)], events: [idle], probe: "probe.selected()" },
  cardNotSent: { board: [card("T422", "question", QUESTION_CARD)], sends: false, events: [idle], probe: "probe.cardAnswer('my words')" },
  cardSent: { board: [card("T422", "question", QUESTION_CARD), card("T424", "question", "Q1171 (Engineering): Which branch?", "2026-12-16 00:30")], events: [idle], probe: "probe.cardAnswer('my words')" },
  stateWaiting720: { assistant: "Juniper", width: 720, events: [idle, permission], probe: "probe.top()" },
  stateWaiting1360: { assistant: "Juniper", events: [idle, permission], probe: "probe.top()" },
  stateIdle720: { assistant: "Juniper", width: 720, events: [idle], probe: "probe.top()" },
  stateStarting720: { assistant: "Juniper", width: 720, events: [], probe: "probe.top()" },
  activityLog: { events: [...opener, ...opener.slice(1), ...opener.slice(1), ...wakeReplies], probe: "probe.activity()" }, // long enough to scroll
  table: { width: 720, events: [idle, said(1, "Plan?"), { type: "turn", wake: false }, reply(TABLE), idle], probe: "probe.table()" },
  spacing: { board: [card("T422", "question", QUESTION_CARD)], events: [idle], probe: "probe.spacing()" },
  launching: { events: [{ type: "turn", wake: false }, { type: "state", state: "working" }], probe: "probe.empty()" },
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
  taskFocus: { columns: COLUMNS, workers: [session("S40", "build")], events: [idle], probe: "probe.taskFocus('T12')" },
  noBoardLink: { events: [idle], probe: "probe.noBoardLink()" },
  cardReply: { board: [card("T422", "question", QUESTION_CARD)], events: [idle], then: [{ type: "turn", wake: false }, reply(CARD_REPLY), idle], probe: "probe.cardReply('my words')" },
  frameWidth: { events: [idle, said(1, "Draw it."), { type: "turn", wake: false }, reply(PROSE + "\n\n" + DIAGRAM), idle], probe: "probe.frameWidth()" },
  selectedCardLight: { board: [card("T422", "question", QUESTION_CARD)], events: [idle], probe: "probe.selectedRow('.row:not(.permission)')" },
  selectedCardDark: { theme: "dark", board: [card("T422", "question", QUESTION_CARD)], events: [idle], probe: "probe.selectedRow('.row:not(.permission)')" },
  selectedPermissionLight: { board: [card("T422", "question", QUESTION_CARD)], events: [idle, permission], probe: "probe.selectedRow('.row.permission')" },
  selectedPermissionDark: { theme: "dark", board: [card("T422", "question", QUESTION_CARD)], events: [idle, permission], probe: "probe.selectedRow('.row.permission')" },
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
  lineQueued: { events: [idle, said(1, "Count."), working, { type: "turn", wake: false }, working, said(2, "Stop.", true), reply("1 2 3"),
    { type: "delivered", id: 2 }, working, { type: "turn", wake: false }, working], probe: "probe.line()" },
  lineWake: { events: [idle, { type: "turn", wake: true }, working, step(bash("bin/hw status"))], probe: "probe.line()" },
  lineOpening: { events: [{ type: "state", state: "starting" }, working, { type: "turn", wake: false }, working], probe: "probe.line()" },
  scrolled: { events: [...opener, ...opener.slice(1), ...opener.slice(1), ...opener.slice(1)], probe: "probe.scrolled()" },
  planCard: { board: [card("T423", "plan awaiting approval", "Add retries to the Slack sync")], plans: { "/plan/T423": PLAN }, events: [idle], probe: "probe.selected()" },
};

const STUB = `(() => {
  const S = window.SCENARIO;
  localStorage.clear();
  if (S.hidden) localStorage.setItem("herdwright-app-list-hidden", "true");
  document.documentElement.dataset.theme = S.theme || "light";
  let listener = null;
  window.sent = [];
  window.herdwright = {
    ready: async () => ({ view: "main", assistant: S.assistant || "Zed", problem: null, stopped: false }),
    board: async (path) => path === "/board.json"
        ? (window.BOARD_NEXT && S.fails ? { ok: false, problem: "connection refused" }
          : { ok: true, body: JSON.stringify({ needs_input: S.board || [], columns: (window.BOARD_NEXT && S.next) || S.columns || [] }) })
      : path === "/workers.json" ? { ok: true, body: JSON.stringify(S.workers || []) }
      : path.startsWith("/screen/") ? { ok: true, body: "screen of " + path.slice("/screen/".length) }
      : path in (S.plans || {}) ? { ok: true, body: S.plans[path] } : { ok: false, problem: "the board answered 404" },
    renderCard: async (text) => window.CARD_HTML[text] ?? text,
    onCoordinator: (l) => { listener = l; },
    send: async (text) => { window.sent.push(text); return S.sends !== false; },
    answerPermission: async () => {}, open: async () => {}, setup: async () => {},
    onSetupLine() {}, onToggleList() {}, listShown() {},
  };
  window.emit = (e) => listener && listener(e);
  setTimeout(() => (S.events || []).forEach(window.emit), 50);
})();`;

const PROBE = `window.probe = (() => {
  const $ = (s) => document.querySelector(s);
  const $$ = (s) => [...document.querySelectorAll(s)];
  const shown = (el) => Boolean(el && el.getClientRects().length && getComputedStyle(el).visibility !== "hidden");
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
    taskDetail: async (task, then) => {
      await showBoard();
      $$("#board-view .task-card").find((c) => c.querySelector(".task").textContent === task).click();
      await sleep(200);
      const screen = $("#board-screen");
      const seen = { title: $("#content-title").textContent, meta: $("#content-meta").textContent, selected: $(".row[aria-current='true'] .title")?.textContent,
        stage: $("#board-view .detail-stage")?.textContent ?? null, sessions: $$("#board-view .sessions button").map((b) => [[...b.children].map((c) => c.textContent).join(" "), b.getAttribute("aria-pressed")]),
        noWorker: $("#board-view .no-worker")?.textContent ?? null, questions: $$("#board-view .questions button").map((b) => b.textContent),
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
    header: () => ({ ...probe.top(), emptyTurns: $$(".turn.coordinator").filter((t) => shown(t) && !t.querySelector(".body")?.textContent.trim()).length }),
    newMark: () => { const row = $(".row.new"); return row && { title: getComputedStyle(row.querySelector(".title")).fontWeight,
      meta: getComputedStyle(row.querySelector(".meta")).fontWeight, metaColor: getComputedStyle(row.querySelector(".meta")).color,
      ink: getComputedStyle(row.querySelector(".title")).color }; },
    empty: () => $$(".empty-line").filter(shown).map((el) => el.textContent),
    names: () => {
      const outside = $$(".list *, .content-head *").filter((el) => shown(el) && [...el.childNodes].some((n) => n.nodeType === 3 && n.textContent.includes("Zed")));
      return { outside: outside.map((el) => el.id || el.className) };
    },
    bars: () => ({ bars: $$(".strip, .content-head").filter(shown).length, needsPrimary: $("#strip-needs").classList.contains("primary"),
      name: shown($("#strip-assistant")) || $$(".content-head .logo").some(shown) }),
    cardAnswer: async (words) => {
      const box = $("#card-view textarea");
      box.value = words;
      box.dispatchEvent(new Event("input"));
      $("#card-view .actions button.primary").click();
      await new Promise((r) => setTimeout(r, 150));
      return { selected: $(".row[aria-current='true'] .title")?.textContent ?? null, value: $("#card-view textarea")?.value ?? null,
        problem: $("#card-view .problem")?.textContent ?? null, disabled: $$("#card-view button, #card-view textarea").some((c) => c.disabled), sent: window.sent };
    },
    /** What the top says: the shown name, any shown state words beside it, and the conversation header's meta. */
    top: () => ({ assistant: window.SCENARIO.assistant || "Zed", top: { name: $$("#assistant, #strip-assistant").filter(shown).map((el) => el.textContent)[0],
      state: $$(".state").filter((el) => shown(el) && el.textContent.trim()).map((el) => el.textContent), meta: $("#content-meta").textContent } }),
    cardReply: async (words) => {
      const box = $("#card-view textarea");
      box.value = words;
      box.dispatchEvent(new Event("input"));
      $("#card-view .actions button.primary").click();
      await new Promise((r) => setTimeout(r, 150));
      window.SCENARIO.then.forEach(window.emit);
      await new Promise((r) => setTimeout(r, 150));
      $$(".row").find((r) => r.querySelector(".title")?.textContent.startsWith("Should"))?.click();
      await new Promise((r) => setTimeout(r, 300));
      const reply = $("#card-view .reply");
      if (!reply) return null;
      const style = getComputedStyle(reply);
      return { list: reply.querySelectorAll("ol > li").length, bold: reply.querySelector("strong")?.textContent ?? null,
        border: style.borderLeftStyle, filled: rgb(style.backgroundColor)[3] !== 0, label: reply.querySelector(".who")?.textContent ?? null };
    },
    frameWidth: () => {
      const p = $(".turn .prose p").getBoundingClientRect(), frame = $(".turn .prose .frame").getBoundingClientRect();
      const rem = parseFloat(getComputedStyle(document.documentElement).fontSize);
      const measure = parseFloat(getComputedStyle(document.documentElement).getPropertyValue("--measure")) * rem;
      return { right: Math.round(frame.right), limit: Math.round(p.left + measure * 4 / 3) };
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
      // T427: the Board row joins the conversation's group, so the group is what sits evenly between Needs you and Workers
      return { above: Math.round(box("#conversation-rows .title").top - box("#needs-rows li:last-child .meta").bottom),
        below: Math.round(box("#workers-title").top - box("#board-rows .meta").bottom) };
    },
    contrast: () => {
      const primary = $$("button.primary").find(shown);
      const selected = $(".row[aria-current='true']");
      const shadow = getComputedStyle(selected).boxShadow;
      const permission = $(".row.permission .meta");
      const list = bg($(".sections"));
      const box = $$("textarea").find(shown);
      return {
        primaryLabel: ratio(getComputedStyle(primary).color, getComputedStyle(primary).backgroundColor),
        rowMeta: text($$(".row:not(.permission) .meta").find(shown)), sectionHead: text($(".sections h2")),
        permissionMeta: text(permission),
        logo: ratio(getComputedStyle($(".list .logo")).fill, list),
        selection: shadow === "none" ? ratio(bg(selected), list) : ratio(/rgba?\\([^)]*\\)|oklch\\([^)]*\\)|#\\w+/.exec(shadow)[0], list),
        inputBorder: ratio(getComputedStyle(box).borderTopColor, bg(box.parentElement)),
      };
    },
    selected: () => ({ title: $(".row[aria-current='true'] .title")?.textContent, meta: $(".row[aria-current='true'] .meta")?.textContent,
      head: $("#content-title").textContent, card: $("#card-view").textContent, headings: $$("#card-view h1, #card-view h2").filter(shown).map((h) => h.textContent),
      later: $$("button").filter((b) => shown(b) && b.textContent === "Later").map((b) => b.parentElement.className) }),
  };
})();`;

app.whenReady().then(async () => {
  serveFrames(protocol, RENDERER);
  const dist = mkdtempSync(join(tmpdir(), "window-"));
  cpSync(join(RENDERER, ".."), dist, { recursive: true }); // the renderer imports ../shared
  const site = join(dist, "renderer");
  writeFileSync(join(site, "stub.js"), STUB);
  writeFileSync(join(site, "probe.js"), PROBE);
  writeFileSync(join(site, "card-html.js"), `window.CARD_HTML = ${JSON.stringify(Object.fromEntries([QUESTION_CARD, "Add retries to the Slack sync", PLAN, CARD_REPLY].map((t) => [t, renderCardText(t)])))};`);
  const index = readFileSync(join(RENDERER, "index.html"), "utf8");
  const results = {};
  const win = new BrowserWindow({ show: false, width: 1360, height: 860, webPreferences: { contextIsolation: true, sandbox: true } });
  guardNavigation(win.webContents, () => {});
  if (process.env.DEBUG) win.webContents.on("console-message", ({ message }) => console.log("console: " + message));
  for (const [name, scenario] of Object.entries(SCENARIOS)) {
    writeFileSync(join(site, `${name}.js`), `window.SCENARIO = ${JSON.stringify(scenario)};`);
    writeFileSync(join(site, `${name}.html`), index.replace('<script type="module" src="renderer.js">',
      `<script src="${name}.js"></script><script src="card-html.js"></script><script src="stub.js"></script><script src="probe.js"></script><script type="module" src="renderer.js">`));
    win.setContentSize(scenario.width ?? 1360, 860);
    await win.loadFile(join(site, `${name}.html`));
    await wait(700);
    try {
      results[name] = await win.webContents.executeJavaScript(scenario.probe);
    } catch (error) {
      results[name] = { error: String(error?.message ?? error) };
    }
  }
  console.log("RESULT " + JSON.stringify(results));
  app.quit();
});
