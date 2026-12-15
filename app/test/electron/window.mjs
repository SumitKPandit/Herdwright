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
const idle = { type: "state", state: "idle" };
const said = (id, text, queued = false) => ({ type: "user", id, text, queued });
const card = (task, kind, text, since = "2026-12-16 00:20") => ({ task, kind, text, url: null, since });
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
  contrastLight: { board: [card("T422", "question", QUESTION_CARD)], events: [...opener, { type: "permission", request: { id: "p1", tool: "Bash", input: "ls" } }], probe: "probe.contrast()" },
  contrastDark: { theme: "dark", board: [card("T422", "question", QUESTION_CARD)], events: [...opener, { type: "permission", request: { id: "p1", tool: "Bash", input: "ls" } }], probe: "probe.contrast()" },
  questionCard: { board: [card("T422", "question", QUESTION_CARD)], events: [idle], probe: "probe.selected()" },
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
    ready: async () => ({ view: "main", assistant: "Zed", problem: null, stopped: false }),
    board: async (path) => path === "/board.json" ? { ok: true, body: JSON.stringify({ needs_input: S.board || [], columns: [] }) }
      : path === "/workers.json" ? { ok: true, body: "[]" }
      : path in (S.plans || {}) ? { ok: true, body: S.plans[path] } : { ok: false, problem: "the board answered 404" },
    renderCard: async (text) => window.CARD_HTML[text] ?? text,
    onCoordinator: (l) => { listener = l; },
    send: async (text) => { window.sent.push(text); return S.sends !== false; },
    answerPermission: async () => {}, open: async () => {}, openBoard: async () => {}, setup: async () => {},
    onSetupLine() {}, onToggleList() {}, listShown() {},
  };
  setTimeout(() => (S.events || []).forEach((e) => listener && listener(e)), 50);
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
  return {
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
    header: () => ({ meta: $("#content-meta").textContent, emptyTurns: $$(".turn.coordinator").filter((t) => shown(t) && !t.querySelector(".body")?.textContent.trim()).length }),
    newMark: () => { const row = $(".row.new"); return row && { title: getComputedStyle(row.querySelector(".title")).fontWeight,
      meta: getComputedStyle(row.querySelector(".meta")).fontWeight, metaColor: getComputedStyle(row.querySelector(".meta")).color,
      ink: getComputedStyle(row.querySelector(".title")).color }; },
    empty: () => $$(".empty-line").filter(shown).map((el) => el.textContent),
    names: () => {
      const outside = $$(".list *, .content-head *").filter((el) => shown(el) && [...el.childNodes].some((n) => n.nodeType === 3 && n.textContent.includes("Zed")));
      const name = $("#assistant").getBoundingClientRect(), state = $("#state").getBoundingClientRect();
      return { outside: outside.map((el) => el.id || el.className), stateBesideName: state.top < name.bottom && state.bottom > name.top };
    },
    bars: () => ({ bars: $$(".strip, .content-head").filter(shown).length, needsPrimary: $("#strip-needs").classList.contains("primary"),
      name: shown($("#strip-assistant")) || $$(".content-head .logo").some(shown) }),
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
        waiting: text($("#state")), permissionMeta: text(permission),
        logo: ratio(getComputedStyle($(".list .logo")).fill, list),
        selection: shadow === "none" ? ratio(bg(selected), list) : ratio(/rgba?\\([^)]*\\)|oklch\\([^)]*\\)|#\\w+/.exec(shadow)[0], list),
        inputBorder: ratio(getComputedStyle(box).borderTopColor, bg(box.parentElement)),
      };
    },
    selected: () => ({ title: $(".row[aria-current='true'] .title")?.textContent, meta: $(".row[aria-current='true'] .meta")?.textContent,
      head: $("#content-title").textContent, card: $("#card-view").textContent, headings: $$("#card-view h1, #card-view h2").map((h) => h.textContent) }),
  };
})();`;

app.whenReady().then(async () => {
  serveFrames(protocol, RENDERER);
  const dist = mkdtempSync(join(tmpdir(), "window-"));
  cpSync(join(RENDERER, ".."), dist, { recursive: true }); // the renderer imports ../shared
  const site = join(dist, "renderer");
  writeFileSync(join(site, "stub.js"), STUB);
  writeFileSync(join(site, "probe.js"), PROBE);
  writeFileSync(join(site, "card-html.js"), `window.CARD_HTML = ${JSON.stringify(Object.fromEntries([QUESTION_CARD, "Add retries to the Slack sync", PLAN].map((t) => [t, renderCardText(t)])))};`);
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
