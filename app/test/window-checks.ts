// T501: the sidebar in team mode (the user, 2026-12-21): Teammates, each a letter on the colour in a circle, the name, then what they do and the task.
test("sidebar in team mode: Teammates rows with a circle, the name, the activity and the task", () => {
  const t = seen.teamSidebar;
  assert.deepEqual([t.heading, t.note], ["Teammates", null]);
  assert.deepEqual(t.rows, [
    ["Maya", "Build · T12 Widget", false],
    ["Iris", "Review · T12 Widgetwaits on you", true],
    ["T12 Widget", "S42qaworking", false], // a session with no teammate is listed below, as a worker row
  ]);
  assert.deepEqual(t.faces, [{ initial: "M", swatch: "teal", circle: true }, { initial: "I", swatch: "violet", circle: true }, null]);
  assert.deepEqual([seen.teamSidebarNone.heading, seen.teamSidebarNone.note, seen.teamSidebarNone.rows], ["Teammates", "No teammate is working.", []]);
});

test("team chat entry: a row under Team in team mode only, and it opens the page", () => {
  const e = seen.teamChatEntry;
  assert.deepEqual(e.rows, [["Team chat", true]]);
  assert.deepEqual([e.page, e.title, e.conversation, e.selected], [true, "Team chat", false, ["team-chat-rows"]]);
  assert.deepEqual(seen.teamChatEntryOff.rows, [], "with team mode off the row is not listed");
});

// T501: the channel (one post per task, Zed shaped like a teammate) and a task's thread on its right.
const POSTS = [
  { initial: "Z", swatch: "", name: "Zed", text: "T1 · Task 1", time: "2026-01-05", replies: "12 replies" },
  { initial: "Z", swatch: "", name: "Zed", text: "T2 · Task 2", time: "2026-01-05", replies: "1 reply" },
  { initial: "Z", swatch: "", name: "Zed", text: "T3 · Task 3", time: "2026-01-05", replies: null },
];
const message = (name: string, swatch: string, text: string, time = "2026-01-05") => ({ initial: name[0], swatch, name, text, time, replies: null });

test("the channel: a post per task with its picture, name, text, time and reply count, and no list of tasks beside it", () => {
  const c = seen.teamChat;
  assert.equal(c.state, "ready");
  assert.deepEqual(c.posts, POSTS);
  assert.deepEqual([c.thread, c.tasksBeside], [null, 0]);
  assert.deepEqual(c.reads, ["/chat.json"], "opening the channel reads the channel and no thread");
});

test("a thread opens on the right and shows the post and its replies, each with picture, name, text and time", () => {
  const t = seen.teamThread;
  assert.deepEqual(t.thread.messages, [
    message("Zed", "", "T1 · Task 1"),
    message("Maya", "teal", "Starting on the guard."),
    message("Zed", "", "Merged story/x into main."),
  ]);
  assert.deepEqual([t.thread.title, t.thread.onTheRight, t.thread.replyOpen], ["T1 · Task 1", true, 1]);
  assert.deepEqual(t.posts, POSTS, "the channel stays as it was");
  assert.ok(t.reads.includes("/chat/T1.json") && !t.reads.includes("/chat/T2.json"));
  const s = seen.teamThreadSwitch.thread;
  assert.deepEqual(
    s.messages.map((m: { name: string }) => m.name),
    ["Zed", "Iris"],
    "another post's replies replace the first thread",
  );
  assert.equal(s.title, "T2 · Task 2");
  assert.equal(seen.teamThreadClosed.thread, null, "closing leaves the right side empty");
});

test("the channel says why it is empty or cannot be read, and reads nothing while the page is away", () => {
  assert.equal(seen.teamChatEmpty.state, "No task has been posted yet. A task the team runs gets one.");
  assert.equal(seen.teamChatDown.state, "The board is not answering: connection refused. Retrying.");
  assert.deepEqual(seen.teamChatAway.reads, [], "the chat is silent: nothing is read until the page is opened");
});

for (const width of ["teamChat720", "teamChat1360"]) {
  test(`the Team chat page does not scroll sideways at ${width.slice(8)} wide`, () => {
    assert.deepEqual(seen[width], { sideways: false, shown: true, thread: true });
  });
}

// T422 round 2: the built window in Electron with a stubbed bridge (test/electron/window.mjs), checked as a reader
// sees it: line length, contrast, what the list and the header say, and what a brought question or plan does (T434).
// Imported by built-renderer.test.ts after its build: two test files building dist at once would clobber it.
import { test } from "node:test";
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { join } from "node:path";

const APP = join(import.meta.dirname, "..");
const output = execFileSync(join(APP, "node_modules", ".bin", "electron"), [join(import.meta.dirname, "electron", "window.mjs")], {
  encoding: "utf8",
  timeout: 330_000,
});
const seen = JSON.parse(/^RESULT (.*)$/m.exec(output)?.[1] ?? "null");
const NOT_SENT = "Not sent: Zed has stopped. Your message is back in the box.";

test("the window ran every scenario", () => assert.ok(seen, output));

// T431, Q1224 ("Twice of now"): prose holds about twice Q1198's 68 characters a line, measured as rendered.
test("a reply's prose holds about twice the old 68 characters a line", () => {
  const longest = Math.max(...seen.reading.reply);
  assert.ok(longest >= 125 && longest <= 145, `lines of ${seen.reading.reply}`);
});

// T432, the user (2026-12-16): "If user has sent another message then your next message should appear after it."
test("text that arrives after a queued message appears below it", () => {
  assert.deepEqual(
    seen.queued.map(([kind, text]: [string, string]) => [kind, text]),
    [
      ["turn user", "YouCount to five."],
      ["turn user", "YouAnd then stop."],
      ["turn coordinator", "Zed1 2 3 4 5"],
    ],
  );
});

// T432, the user (2026-12-16): "You shouldn't update your messages, send a new message if you've to say something else."
test("later text in the same turn is a new message below; the first stays as it was", () => {
  assert.deepEqual(seen.twoReplies, [
    ["turn user", "YouCount."],
    ["turn coordinator", "ZedFirst."],
    ["turn coordinator", "ZedSecond."],
  ]);
});

// T432: a wake turn's text after the user wrote starts a new folded line below their message; the first line keeps its entries.
test("a wake turn's text after the user's message is a new line below it", () => {
  assert.deepEqual(
    seen.wakeAfterUser.map(([kind]: [string]) => kind),
    ["turn activity", "turn user queued", "turn activity"],
  );
  assert.match(seen.wakeAfterUser[0][1], /2 updates.*one.*two/s);
  assert.match(seen.wakeAfterUser[2][1], /1 update(?!s).*three/s);
});

// Review S1571: a question's answer that was not sent stays editable and says why.
test("a question's answer that was not sent stays in its box", () => {
  assert.deepEqual({ ...seen.questionNotSent, sent: undefined }, { disabled: false, value: "my words", problem: NOT_SENT, answered: null, sent: undefined });
  assert.equal(seen.questionSent.disabled, true);
  assert.equal(seen.questionSent.answered, "You answered: my words");
});

// T452 (brief): a reply's question is answered by real input: a mouse press, the keyboard, typed words.
const PICKED = ['Answer to "Include deleted mentions?", from your reply: Exclude them'];

test("a real click on a reply's option sends its answer", () => assert.deepEqual(seen.questionClick, PICKED));

test("Tab and Enter answer a reply's question", () => assert.deepEqual(seen.questionKeys, { focused: true, sent: PICKED }));

test("typed words in a reply's own-answer box are sent", () => {
  assert.deepEqual(seen.questionTyped, ['Answer to "Include deleted mentions?", from your reply: my words']);
});

// Design F9: while Zed waits on its permission request no empty turn label shows.
test("no empty turn while the assistant waits on a permission", () => {
  assert.equal(seen.permission.emptyTurns, 0);
});

// Design F15 within Q1181: the new-reply mark is weight and colour: title and preview bold, the preview in ink.
test("a new reply marks the conversation row in bold ink", () => {
  const mark = seen.newReply;
  assert.ok(mark, "the row is marked");
  assert.ok(Number(mark.title) >= 700 && Number(mark.meta) >= 700, JSON.stringify(mark));
  assert.equal(mark.metaColor, mark.ink);
});

// Design F12 (Q1203): an empty conversation shows one plain line.
test("an empty conversation shows one plain line", () => {
  assert.deepEqual(seen.empty, ["Ask Zed anything."]);
});

// Design F11 (Q1177): the name shows once, at the list's top.
test("the assistant's name shows once", () => {
  assert.deepEqual(seen.names, { outside: ["assistant"] });
});

// Design F13: with the list hidden there is one bar, with the logo and the name, and the count beside it is quiet (T434 D2).
test("with the list hidden one bar holds the name and a quiet count", () => {
  assert.deepEqual(seen.hidden, { bars: 1, count: "1 needs you", needsPrimary: false, name: true });
});

// T430 D2, D2a (Q1234): no state words at the top, only the logo and the name, whatever the state or what is open.
test("the top shows the name and no state words", () => {
  for (const name of ["stateWaiting720", "stateWaiting1360", "stateIdle720", "hiddenConversation", "permission"]) {
    const { assistant, top } = seen[name];
    assert.deepEqual(top, { name: assistant, state: [], meta: "" }, name);
  }
});

// Design F2, F3 (brief round 2): text 4.5:1, marks, the selected row and input borders 3:1, light and dark.
for (const theme of ["contrastLight", "contrastDark"]) {
  test(`contrast holds in ${theme === "contrastLight" ? "light" : "dark"}`, () => {
    const ratios = seen[theme] as Record<string, number>;
    const low = Object.entries(ratios).filter(([name, r]) => r < (["logo", "selection", "inputBorder"].includes(name) ? 3 : 4.5));
    assert.deepEqual(low, [], JSON.stringify(ratios));
  });
}

// QA S1576 4, design N2 (F10): an activity entry is one row, its time on the left; unfolding shows the entries.
test("an activity entry is one row, and unfolding shows it", () => {
  assert.deepEqual(seen.activityLog, { entries: 2, oneRow: true, inView: true });
});

// Design N6: short table cells keep their words on one line.
test("short table cells do not wrap", () => {
  assert.deepEqual(
    seen.table.filter(([, n]: [string, number]) => n !== 1),
    [],
    JSON.stringify(seen.table),
  );
});

// Design N8: the conversation row has as much space above it as below; with the Board row under it (T427 Q2), the two as a group.
test("the conversation row is spaced evenly", () => {
  assert.ok(Math.abs(seen.spacing.above - seen.spacing.below) <= 4, JSON.stringify(seen.spacing));
});

// QA S1576 5: while the first turn has no text yet, the empty conversation still shows its line.
test("the empty line shows until the first words arrive", () => {
  assert.deepEqual(seen.launching, ["Ask Zed anything."]);
});

// T428 Story 3: the model line sits under the message box on one line, its context part in the accent past 40%.
test("the model line sits under the message box on one line", () => {
  for (const name of ["modelLight720", "modelLight1360", "modelDark720", "modelDark1360"]) {
    assert.deepEqual(
      seen[name],
      { text: "Fable 5.2 · high · context 44%", oneLine: true, under: true, inside: true, markedAccent: true, restMuted: true },
      name,
    );
  }
});

// T455 Story 1, round 2 design: the model and effort are one bordered button; the context stands apart.
test("the model line's model and effort are a button that opens the picker", () => {
  assert.deepEqual(seen.pickerNone, { plain: "Fable 5.2 · high · context 44%" }, "no choices (OpenCode): plain text as today");
  assert.deepEqual(seen.pickerApplied, { button: ["Fable 5.2", "high"], waits: null, context: "context 44%", bordered: true });
  const { open, arrowed, closed, picked, refocused } = seen.pickerOpen;
  assert.deepEqual(open, {
    shown: true,
    expanded: "true",
    models: [
      ["Fable 5.2", "true"],
      ["Opus 5.5", "false"],
      ["Haiku 5.5", "false"],
    ],
    efforts: [
      ["low", "false"],
      ["medium", "false"],
      ["high", "true"],
      ["xhigh", "false"],
    ],
    focused: open.focused,
  });
  assert.match(open.focused, /^Fable 5\.2/, "the current model has focus");
  assert.equal(arrowed, "Opus 5.5", "arrow keys move within a row");
  assert.deepEqual([closed, picked, refocused], [true, [], true], "Esc closes unchanged");
});

// T455 Story 2: clicking a model moves to its efforts (the current one kept, else its highest); an effort picks.
test("a model then an effort picks both; a model with no effort picks at once", () => {
  assert.deepEqual(seen.pickerSwitch, {
    efforts: [
      ["low", "false"],
      ["medium", "false"],
      ["high", "true"],
    ],
    stillOpen: true,
    closed: true,
    picked: [["claude-opus-5-5", "medium"]],
  });
  assert.deepEqual(seen.pickerNoEffort, { closed: true, picked: [["claude-haiku-5-5", null]] });
});

// T455 Q1328: a pick made mid-reply shows beside the button until it applies.
test("a waiting pick is drawn beside the button", () => {
  assert.deepEqual(seen.pickerWaiting, {
    button: ["Fable 5.2", "high"],
    waits: "Opus 5.5 · high applies after this reply",
    context: "context 44%",
    bordered: true,
  });
});

// T455 S1744#1: mid-reply the footer says the pick waits for the reply's end (plan, Q1328).
test("the picker's footer says when a pick applies", () => {
  assert.equal(seen.pickerFootReplying, "Applies after this reply, and at the next start.");
  assert.equal(seen.pickerFootIdle, "Applies to the next reply, and at the next start.");
});

// T428 addendum 1 (the user, 2026-12-16): Send sits inside the message box, at its right edge, as plain bold text.
test("Send sits inside the message box as plain bold text", () => {
  for (const name of ["send720", "send1360"]) {
    assert.deepEqual(seen[name], { inside: true, atRight: true, fill: true, border: true, bold: true }, name);
  }
});

// T427 Story 1: the board in the window (Q1-Q3).
test("the board is a row under Conversation and opens in the pane", () => {
  const b = seen.boardColumns;
  assert.deepEqual(b.order, ["Conversation", "Board", "Team"], "the Board row sits directly under Conversation, the Team row (T488) under it");
  assert.deepEqual([b.boardRow, b.selected, b.title, b.shown], ["8 in progress", "Board", "Board", true]);
});

test("the stages, as the board gives them", () => {
  const b = seen.boardColumns;
  assert.deepEqual(
    b.stages.map((s: { name: string; count: string }) => [s.name, s.count]),
    [
      ["Backlog", "1"],
      ["Planning", "1"],
      ["Building", "6"],
      ["Verifying", "1"],
      ["Reviewing", "0"],
      ["Done", "5"],
    ],
  );
  const building = b.stages[2];
  assert.deepEqual(building.cards[0], {
    head: ["T12", "PROJ-12", "1.2M tokens"],
    live: true,
    title: "Widget",
    marks: ["analysis"],
    hover: "Widget\nTokens of S3 are not counted.",
  });
  assert.deepEqual([building.cards.length, building.button], [5, "+1 more"]);
  assert.deepEqual([b.opened.cards.length, b.opened.button], [6, "Show fewer"]);
  assert.deepEqual([b.stages[5].finished, b.stages[5].older], [true, "+3 older"]);
  assert.equal(b.stages[4].none, "None");
  assert.equal(b.needsStrip, 0, "no Needs input strip in the pane (Q3)");
});

test("the board stays current without a reload, keeping open lists and focus", () => {
  assert.deepEqual(seen.boardCurrent, { reviewing: ["T13"], building: "Show fewer", focused: "Show fewer" });
});

test("when the board stops answering, the last read stays with a note", () => {
  assert.deepEqual(seen.boardDown, { note: "The board is not answering: connection refused. Retrying.", stages: 6 });
});

// Q5, Q5a: a grid of columns of at least 12rem, as many as the pane holds; nothing scrolls sideways.
for (const name of ["board1360", "board720", "board1360Hidden", "board720Hidden"]) {
  test(`the stages wrap to the pane (${name})`, () => {
    const l = seen[name];
    assert.equal(l.sideways, false, JSON.stringify(l));
    assert.ok(l.narrowest >= 12 * l.rem - 0.5, JSON.stringify(l));
    assert.ok(l.perRow >= 1 && l.perRow <= 6, JSON.stringify(l));
    assert.match(l.longHover, /^A title long enough/, "a card's whole title on hover");
  });
}
test("wider panes hold more stages a row", () => {
  assert.ok(seen.board1360Hidden.perRow > seen.board720.perRow, JSON.stringify([seen.board1360Hidden, seen.board720]));
});

for (const theme of ["boardContrastLight", "boardContrastDark"]) {
  test(`the board's contrast holds in ${theme.endsWith("Light") ? "light" : "dark"}`, () => {
    const ratios = seen[theme] as Record<string, number>;
    assert.ok(
      Object.values(ratios).every((r) => typeof r === "number"),
      JSON.stringify(ratios),
    );
    const low = Object.entries(ratios).filter(([name, r]) => r < (name === "live" ? 3 : 4.5));
    assert.deepEqual(low, [], JSON.stringify(ratios));
  });
}

// T427 Story 2: a task's detail from its card (Q4, Q4a, Q4b).
test("a card opens its task's detail", () => {
  const d = seen.taskDetail;
  assert.deepEqual([d.title, d.stage, d.selected], ["T12 Widget", "Building", "Board"]);
  assert.deepEqual(d.sessions, [["S40 build, working", "true"]]);
  assert.deepEqual(d.questions, ["Which base branch should the widget start from?"]);
  assert.equal(d.screen, "screen of S40");
  assert.equal(d.answerBoxes, 0, "answered in the conversation only (T434)");
  assert.deepEqual(d.back, { name: "Back to the board" });
});

test("with several sessions, all are listed and the one clicked shows", () => {
  const d = seen.taskTwoSessions;
  assert.deepEqual(d.sessions, [
    ["S40 review, working", "true"],
    ["S41 qa, waits on you", "false"],
  ]);
  assert.deepEqual([d.screen, d.then], ["screen of S40", "screen of S41"]);
});

test("a task with no running session says so, with no screen", () => {
  const d = seen.taskNoSession;
  assert.deepEqual([d.title, d.stage, d.sessions, d.screen], ["T9 Landing page", "Done", [], null]);
  assert.equal(d.noWorker, "No worker is running on this task.");
});

// T509: a step is given to one teammate in the Board's task detail (the user, 2026-12-21: "In the Board task detail").
const PIN_ROWS = (build: string | null, review: string | null, reviewWhy: string | null = null) => [
  { hat: "Analysis", state: null, why: null, unpin: false },
  { hat: "Build", state: build, why: null, unpin: build !== null },
  { hat: "Plan", state: null, why: null, unpin: false },
  { hat: "QA", state: null, why: null, unpin: false },
  { hat: "Review", state: review, why: reviewWhy, unpin: review !== null },
];

test("a task's detail lists the steps and gives one to a teammate, shows the pin and takes it back", () => {
  const p = seen.taskPins;
  assert.deepEqual([p.heading, p.offered], ["Pins", ["Give it to…", "Maya", "Ben", "Iris"]]); // every teammate, paused or not: the command refuses
  assert.deepEqual(p.rows, PIN_ROWS("Maya: Ready to start", null));
  assert.deepEqual(p.changes, [
    { action: "pin", task: "T12", hat: "review", slug: "ben" },
    { action: "unpin", task: "T12", hat: "review" },
  ]);
  assert.deepEqual(p.pinned.rows, PIN_ROWS("Maya: Ready to start", "Ben: Waiting", "pinned to ben, who is busy")); // the reason is the command's
  assert.equal(p.pinned.said, null);
  assert.deepEqual(p.unpinned, PIN_ROWS("Maya: Ready to start", null));
});

test("a refused pin shows the command's sentence and keeps the pin it had", () => {
  const p = seen.taskPinRefused;
  assert.equal(p.pinned.said, "refused: Ben built T12: nobody reviews their own build");
  assert.deepEqual(p.pinned.rows, PIN_ROWS(null, null));
});

test("a pin that cannot hold shows the command's reason and can be taken back", () => {
  const rows = seen.taskPinsHeld.pinned.rows;
  assert.deepEqual(rows[3], { hat: "QA", state: "zoe: Cannot hold", why: "no teammate zoe (hw team list)", unpin: true });
  assert.deepEqual(rows[4], { hat: "Review", state: "Ben: Waiting", why: "pinned to ben, who is busy", unpin: true });
});

test("with team mode off a task's detail has no Pins section", () => {
  assert.deepEqual([seen.taskPinsOff.heading, seen.taskPinsOff.rows], [null, []]);
});

// T427 review: keyboard focus is not lost: the detail's heading takes it on open, the task's card on Back.
test("focus goes to the detail's heading on open and back to the task's card on Back", () => {
  assert.deepEqual(seen.taskFocus, { opened: "content-title", back: "task:T12" });
});

// T427 Story 3: nothing opens the board in the browser.
test("the list's foot has no link to the browser board; the theme switch stays", () => {
  assert.deepEqual(seen.noBoardLink, { link: false, words: 0, boardAddress: 0, theme: true, bridge: [] });
});

// Design round 3 R1 (user: the side stripe "looks like cheap ai slop"): the selected row is a solid ink fill with
// inverted text, no stripe; its text reads at 4.5:1.
for (const name of ["selectedRowLight", "selectedRowDark"]) {
  test(`the selected row is an ink fill with inverted text (${name})`, () => {
    assert.deepEqual(seen[name], { shadow: "none", fillIsInk: true, title: true, meta: true });
  });
}

// T430 (plan, D1 A, D3 1, D4): one status line says what the assistant does, under the sent message, then the turn's latest reply.
const line = (name: string) => seen[name] as { text: string; title: string; before: string[] | null; last: boolean; oneLine: boolean; cut: boolean } | null;

test("a status line shows under the sent message as the turn starts", () => {
  assert.equal(line("lineAfterSend")?.text, "Working");
  assert.deepEqual(line("lineAfterSend")?.before?.slice(0, 2), ["turn user", "You"]);
});

test("the line follows the steps, one line replaced", () => {
  assert.equal(line("lineSteps")?.text, "Running a command: ls");
  assert.deepEqual(line("lineSteps")?.before?.slice(0, 2), ["turn user", "You"]);
});

test("a long step stays on one line, cut, with its full words on hover", () => {
  const long = line("lineLong")!;
  assert.ok(long.oneLine && long.cut, JSON.stringify(long));
  assert.match(long.title, /^Running a command: bin\/hw status T428 .*claude-code\.ts$/);
});

test("a permission request shows on the line, and the next step replaces it", () => {
  assert.equal(line("linePermission")?.text, "Waiting on your permission: Bash");
  assert.equal(line("linePermissionAnswered")?.text, "Reading a.md");
});

test("after a reply the line sits under that reply", () => {
  assert.deepEqual(line("lineAfterReply")?.before, ["turn coordinator", "Zed", "ZedLooking."]);
  assert.equal(line("lineAfterReply")?.text, "Running a command: ls");
});

// QA S1618: the line's dot sits at the reading column's left edge, before the words, at any width.
test("the line's dot and words sit in the reading column", () => {
  for (const name of ["lineSteps", "lineLong"]) {
    const { column, indent } = seen[name] as { column: number; indent: number };
    assert.ok(column === 0 && indent >= 8 && indent <= 24, `${name}: ${JSON.stringify({ column, indent })}`);
  }
});

test("the line goes at the turn's end", () => assert.equal(line("lineEnded"), null));

test("a queued message gets the line when its turn starts; the running turn keeps it until then", () => {
  assert.deepEqual(line("lineQueuedRunning")?.before?.slice(0, 2), ["turn coordinator", "Zed"]);
  assert.deepEqual(line("lineQueued")?.before, ["turn user", "You", "YouStop."]);
  assert.equal(line("lineQueued")?.last, true);
});

test("a wake turn and the opening turn show the line at the chat's end", () => {
  assert.deepEqual({ text: line("lineWake")?.text, last: line("lineWake")?.last }, { text: "Running a command: bin/hw status", last: true });
  assert.equal(seen.startOpening.doing, "Starting up…"); // T436: the opening turn is behind the start screen, which says what it does
});

// Protects (T430 plan): the chat stays scrolled to its newest item.
test("the chat is scrolled to its newest item", () => assert.equal(seen.scrolled, true));

// T436, "Existing behaviour to protect": the opening turn's answer is the assistant's turn, and the opening message is not shown.
test("the first answer shows as the assistant's turn, with no message of the user's", () => {
  assert.deepEqual(seen.startFirstAnswer, [["turn coordinator", "ZedGood morning. Nothing needs you."]]);
});

test("a take-over notice from start-up reaches the conversation", () => {
  const notice = seen.startTakeOver.find(([kind]: [string]) => kind.startsWith("turn notice"));
  assert.match(notice?.[1] ?? "", /NOT THE ACTIVE HERDWRIGHT/, JSON.stringify(seen.startTakeOver));
});

test("without a profile the window shows the setup screens", () => {
  assert.deepEqual(seen.noProfile, { setup: true, main: false, start: false });
});

// T436, Story 1: a start screen until the assistant can take a message and answer it.
const GETTING_READY = { screens: { setup: false, main: false, start: true }, title: "Getting ready…", late: "", problem: null, buttons: [] as string[] };
const FAILURE = "bin/hw coordinator --serve ended before it opened a session.";
const COULD_NOT = {
  screens: { setup: false, main: false, start: true },
  name: "Zed",
  title: "Couldn't get ready.",
  doing: null,
  late: null,
  buttons: ["Try again", "Open the app anyway"],
  focus: "start-again",
};

test("the app opens on the start screen, with the assistant's name and no conversation", () => {
  assert.deepEqual(seen.startOpen, { ...GETTING_READY, name: "Juniper", doing: "Starting up…", focus: seen.startOpen.focus });
});

test("with no step reported yet the line says only that it is starting up", () => {
  assert.equal(seen.startOpen.doing, "Starting up…");
  assert.equal(seen.startOpening.doing, "Starting up…");
});

test("the start screen says what the assistant is doing, each stage replacing the last", () => {
  assert.deepEqual(seen.startDoing, ["Starting up…", "Starting up…", "Reading my notes…", "Checking what's in progress…", "Almost ready…"]);
});

test("the conversation opens once the assistant finished its first answer, with the cursor in the message box", () => {
  assert.deepEqual(seen.startReady, {
    screens: { setup: false, main: true, start: false },
    turns: [["turn coordinator", "ZedGood morning. Nothing needs you."]],
    focus: "message",
    title: "Zed",
  });
});

test("a permission asked while getting ready opens the conversation (Q1267)", () => {
  assert.deepEqual(seen.startPermission.screens, { setup: false, main: true, start: false }, JSON.stringify(seen.startPermission));
});

test("a reloaded window opens on the conversation when the assistant is already ready", () => {
  assert.deepEqual(seen.startReloaded.screens, { setup: false, main: true, start: false });
  assert.equal(seen.startReloaded.focus, "message");
});

test("the start screen's words and mark are readable, light and dark", () => {
  for (const name of ["startLight", "startDark", "startEndedDark"]) {
    const { logo, ...words } = seen[name];
    for (const [part, contrast] of Object.entries(words)) if (contrast !== null) assert.ok((contrast as number) >= 4.5, `${name} ${part} ${contrast}`);
    assert.ok(logo >= 3, `${name} logo ${logo}`);
  }
});

// T436, Story 2: getting ready fails.
test("a coordinator that ends before its first answer stays on the start screen, with the error and both buttons", () => {
  assert.deepEqual(seen.startEnded, { ...COULD_NOT, problem: FAILURE });
});

test("a failing bin/hw runtime shows the same failure screen, in the command's words", () => {
  assert.deepEqual(seen.startStopped, { ...COULD_NOT, problem: "bin/hw runtime failed: hw: settings.json is not JSON" });
});

test("Try again goes back to getting ready, and nothing of the failed try shows once the conversation opens", () => {
  const { asked, again, turns, screens } = seen.startAgain;
  assert.equal(asked, 1);
  assert.deepEqual({ ...again, focus: undefined }, { ...GETTING_READY, name: "Zed", doing: "Starting up…", focus: undefined });
  assert.deepEqual(turns, [["turn coordinator", "ZedGood morning. Nothing needs you."]]);
  assert.deepEqual(screens, { setup: false, main: true, start: false });
});

test("Try again that fails again shows the new failure", () => {
  assert.deepEqual(seen.startAgainStopped.again, { ...COULD_NOT, problem: "bin/hw runtime failed: hw: settings.json is not JSON" });
});

test("Try again shows nothing of the failed try when the new assistant answers before the start is confirmed", () => {
  const { screens, turns } = seen.startAgainEarly;
  assert.deepEqual(screens, { setup: false, main: true, start: false });
  assert.deepEqual(turns, [["turn coordinator", "ZedGood morning. Nothing needs you."]]);
});

test("Open the app anyway opens the conversation with the error in it, and a message is not sent", () => {
  const { screens, turns, focus, after, box } = seen.startAnyway;
  assert.deepEqual(screens, { setup: false, main: true, start: false });
  assert.deepEqual(turns, [["turn notice", `Herdwright${FAILURE}`]]);
  assert.equal(focus, "message");
  assert.equal(after.at(-1)[1], `Herdwright${NOT_SENT}`);
  assert.equal(box, "Are you there?");
});

// T436, Story 3: getting ready takes very long.
test("after 90 seconds the start screen says it is taking longer than usual, and keeps saying what it does", () => {
  const { before, after } = seen.startLate;
  assert.deepEqual(
    { ...before, focus: undefined },
    { ...GETTING_READY, name: "Zed", doing: "Starting up…", late: "This is taking longer than usual.", focus: undefined },
  );
  assert.deepEqual([after.doing, after.late, after.screens.start], ["Checking what's in progress…", "This is taking longer than usual.", true]);
});

test("a failure after the taking-longer line replaces it", () => {
  assert.equal(seen.startLateFailed.before.late, "This is taking longer than usual.");
  assert.deepEqual(seen.startLateFailed.after, { ...COULD_NOT, problem: FAILURE });
});

// T434 Story 1 (D2): no Needs you section; a count beside the name, hidden at 0, asks for the next item when clicked.
test("a count beside the name replaces the Needs you section", () => {
  assert.deepEqual(seen.needsCount, {
    count: "3 need you",
    sections: ["Workers"],
    needsList: false,
    besideName: true,
    sent: ["Bring me the next thing that needs me, from the app."],
  });
  assert.deepEqual(seen.needsNone, { count: null, sections: ["Workers"], needsList: false, besideName: false, sent: [] });
});

// T501 protection: with team mode off the heading, its note and its rows are the Workers list as it is today.
test("with team mode off the sidebar's Workers heading, note and rows are today's", () => {
  assert.deepEqual(seen.workersToday, {
    heading: "Workers",
    note: null,
    rows: [
      ["T12 Widget", "S40buildworking", false],
      ["T12 Widget", "S41qawaits on you", true],
    ],
    faces: [null, null],
    faceKinds: [null, null],
  });
  assert.deepEqual([seen.workersNone.heading, seen.workersNone.note, seen.workersNone.rows], ["Workers", "No worker is running.", []]);
});

// T434 Story 3 (D3, T433): a brought plan reads in full, formatted; its decision and its approval are answered in the chat.
test("a brought plan is drawn in full, and its decision and approval are clicks", () => {
  const plan = seen.planInChat;
  assert.match(plan.plan, /Steps[\s\S]*Retry three times\./);
  assert.deepEqual(
    [plan.headings, plan.code, plan.id, plan.approve, plan.commands],
    [["Steps"], 0, "Q1240", ["Approve", "Send"], false],
    "the plan's title is not repeated (design N3); nothing asks the user to run a command",
  );
  assert.deepEqual(plan.sent, [
    "Answer to Q1240, from the conversation, relay verbatim: Only timeouts",
    "Approve T423's plan (bin/hw plan approve), from the conversation.",
  ]);
  assert.equal(seen.planGone.plan, "T423's plan is no longer waiting for approval.");
});

test("a brought question's answer that was not sent stays in its box", () => {
  assert.deepEqual({ ...seen.broughtNotSent, sent: undefined }, { disabled: false, value: "my words", problem: NOT_SENT, answered: null, sent: undefined });
});

// T434 Story 4 (D4): a permission request shows at once in the chat; a click answers it and the buttons go.
test("a permission request is answered in the conversation", () => {
  const p = seen.permissionInChat;
  assert.deepEqual([p.text, p.buttons, p.line], ["ZedAsks to use Bashgit pushAllowDeny", ["Allow", "Deny"], "Waiting on your permission: Bash"]);
  assert.deepEqual([p.answered, p.after, p.buttonsAfter], [[["p1", true]], "ZedAsks to use Bashgit pushYou allowed it.", 0]);
});

// T453: the window reports what newly needs the user, as a count; the main process words and shows it.
test("the window reports a board read's arrivals, once per read (1.10)", () => {
  assert.deepEqual(seen.arrivalBoard, { first: [], after: [1] });
});

// T476: a new worker question is held 2 minutes, so one Zed answers himself never chimes or shows (D1-D3)
test("a question answered within the hold is never reported or counted (T476 1.1, 1.5)", () => {
  assert.deepEqual(seen.heldAnswered, { during: { reports: [], count: null }, after: { reports: [], count: null } });
});

test("a question still open after the hold is reported once and counted then (T476 1.2, 1.5)", () => {
  assert.deepEqual(seen.heldKept, { during: { reports: [], count: null }, after: { reports: [1], count: "1 needs you" } });
});

test("a permission request is reported (1.11)", () => {
  assert.deepEqual(seen.arrivalPermission, [1]);
});

test("a reply of the assistant is not reported (1.12)", () => {
  assert.deepEqual(seen.arrivalReply, []);
});

test("a failed board read reports nothing and loses nothing (1.13)", () => {
  assert.deepEqual(seen.arrivalBoardDown, { first: [], failed: [], after: [1] });
});

test("the window reports every item waiting for the badge, dropping as one is answered (Q1367)", () => {
  assert.deepEqual(seen.waitingBadge, { first: 2, closed: 1 });
});

// T464: what attaching a file must keep (plan, "Existing behaviour to protect").
test("Enter sends the message; Shift+Enter makes a new line in it", () => {
  assert.deepEqual(seen.composerKeys, { sent: ["one\ntwo"], box: "" });
});

test("pasted text goes into the message box as the page pastes it", () => {
  assert.equal(seen.pasteText.stopped, false);
});

// T464 Story 1: attach with the button.
test("two attached files and words are sent as one message; the chips show before sending and clear after", () => {
  const seenAttach = seen.attachSend;
  assert.deepEqual(seenAttach.before, [
    ["a.png", "image", true],
    ["b.txt", "file", false],
  ]);
  assert.deepEqual(seenAttach.sent.at(-1), "look");
  assert.deepEqual(seenAttach.files.at(-1), ["/Users/me/a.png", "/Users/me/b.txt"]);
  assert.deepEqual({ after: seenAttach.after, box: seenAttach.box, label: seenAttach.label }, { after: [], box: "", label: "Attach files" });
});

test("a cancelled picker leaves the message box as it was", () => {
  assert.deepEqual(
    { ...seen.attachCancelled, label: undefined, removeLabel: undefined },
    { before: [], after: [], sent: [], files: [], box: "kept", label: undefined, removeLabel: undefined },
  );
});

test("a file removed before sending is not sent", () => {
  assert.equal(seen.attachRemove.removeLabel, "Remove a.png");
  assert.deepEqual(seen.attachRemove.files.at(-1), ["/Users/me/b.txt"]);
});

test("files are sent with an empty message box", () => {
  assert.deepEqual([seen.attachOnly.sent.at(-1), seen.attachOnly.files.at(-1)], ["", ["/Users/me/b.txt"]]);
});

// Story 2: drag and drop.
test("dropped files become pending chips, nothing sent, and the window stays", () => {
  assert.deepEqual(seen.dropTwo, {
    over: [true, true],
    showing: true,
    dropped: true,
    after: false,
    pending: [
      ["a.png", "image", true],
      ["b.txt", "file", false],
    ],
    sent: [],
  });
});

// Story 3: paste a screenshot (D1: saved by the main process).
test("a pasted image is saved and pending as a chip with its thumbnail", () => {
  assert.deepEqual(seen.pasteImage, { stopped: true, saved: [3], pending: [["pasted-1.png", "image", true]] });
});

// Story 4 (D4): the sent message shows its words and a chip per file, never the paths.
test("a sent message shows its words and a chip per file, not the paths", () => {
  assert.deepEqual(seen.sentChips, {
    bubble: "look",
    paths: false,
    chips: [
      ["a.png", "image", true],
      ["b.txt", "file", false],
      ["shots", "folder", false],
    ],
  });
});

// T487 Story 4: the Settings entry and page.
test("the Settings entry opens the page and the other rows bring theirs back", () => {
  const open = seen.settingsOpen;
  assert.deepEqual(
    { title: open.title, page: open.page, chat: open.chat, board: open.board, entry: open.entry, besideTheme: open.besideTheme },
    { title: "Settings", page: true, chat: false, board: false, entry: true, besideTheme: true },
  );
  assert.deepEqual(open.selected, ["settings-open"], "only the Settings entry is marked selected");
  assert.deepEqual(seen.settingsToConversation, { page: false, selected: ["conversation-rows"], entrySelected: false, chat: true, board: false });
  assert.deepEqual(seen.settingsToBoard, { page: false, selected: ["board-rows"], entrySelected: false, chat: false, board: true });
});

test("an edit is saved by Save through the bridge and shows the answer", () => {
  const s = seen.settingsSave;
  assert.deepEqual(s.held, { checked: false, sent: 0, save: true, discard: true }, "nothing is sent before Save");
  assert.deepEqual(s.changes, [{ setting: "go-ahead", name: "auto_merge", on: false }]);
  assert.equal(s.checked, false);
  assert.equal(s.saveAfter, false, "saved: nothing left to save");
  assert.ok(s.status.length > 0, "the status line says it was saved");
});

test("a refused value shows the commands words and keeps the stored value", () => {
  const s = seen.settingsRefused;
  assert.ok(s.status.includes("Claude Code keeps the effort 'max' for one session only"), JSON.stringify(s));
  assert.equal(s.checked, true, "the control shows the stored value again");
  assert.equal(s.changes, 1);
});

test("a group opens its detail and the list names current values", () => {
  const g = seen.settingsGroups;
  assert.deepEqual(
    g.first.map(([id]: [string]) => id),
    ["team", "models", "go-aheads", "sessions", "skills"], // Levels is under the Advanced fold, not in this list
  );
  assert.match(g.first.find(([id]: [string]) => id === "sessions")[1], /12 at once/);
  assert.deepEqual([g.opened, g.sessions, g.back], [["team"], ["sessions"], ["go-aheads"]]);
  assert.deepEqual(g.kept, { unticked: true, save: true }, "an unsaved edit survives moving between groups");
});

test("the model and effort are lists, and the effort follows the model", () => {
  const m = seen.settingsModels;
  assert.deepEqual([m.model, m.effort, m.textFields], ["SELECT", "SELECT", 0]);
  assert.equal(m.picked, "Haiku 5.5");
  assert.deepEqual([m.effortOff, typeof m.note], [true, "string"], "Haiku 5.5 takes no effort: the control is off and says so");
  assert.deepEqual(m.opus, { effortOff: false, efforts: ["low", "medium", "high"] });
  assert.deepEqual(m.sent, [
    { setting: "model", step: "qa", value: "claude-opus-5-5" },
    { setting: "effort", step: "qa", value: "high" },
  ]);
});

test("with no list of models the Models controls are off and say why", () => {
  const n = seen.settingsNoModels;
  assert.deepEqual([n.model, n.effort, n.tag, n.retry], [true, true, "SELECT", true]);
  assert.ok(n.line, "one plain line says the list could not be read");
});

test("teammates are listed with Edit, Remove and an Add, and no read only tag", () => {
  const t = seen.settingsTeam;
  assert.equal(t.mode, true);
  assert.deepEqual(
    t.rows.map((r: { name: string; colour: string; swatch: boolean; facts: string[]; edit: boolean; remove: boolean }) => [
      r.name,
      r.colour,
      r.swatch,
      r.facts,
      r.edit,
      r.remove,
    ]),
    [
      ["Maya", "teal", true, ["Senior", "not set", "Build, QA"], true, true],
      ["Ben", "orange", true, ["Mid", "Opus 5.5, high", "Review"], true, true],
      ["Iris", "", false, ["Mid", "Opus 5.5, high · from Mid", "Plan"], true, true], // a word the browser cannot read as a colour: no swatch
    ],
  );
  assert.deepEqual([t.add, t.readOnly], [true, false]);
  const none = seen.settingsNobody;
  assert.deepEqual([none.mode, none.rows, none.add], [false, [], true]);
  assert.ok(none.empty, "an empty team says so");
});

// T489 Story 6: the Team group's dialogs, by real input.
test("adding a teammate through the real dialog is one team add", () => {
  const open = seen.rosterAdd;
  assert.equal(open.dialog.open, true);
  assert.deepEqual(
    [open.dialog.title, open.dialog.name, open.dialog.colour, open.dialog.roles, open.dialog.seniority],
    ["Add a teammate", "Kai", "#2f9e8f", ["all"], ["mid"]],
  );
  assert.deepEqual(open.proposed, [[]], "the name and colour were asked of bin/hw");
  const added = seen.rosterAdded;
  assert.deepEqual(added.changes, [
    { action: "add", name: "Zoe", colour: "#2f9e8f", seniority: "junior", roles: ["build", "qa"], traits: ["direct", "concise"], face: 40 },
  ]);
  assert.equal(added.dialog.open, false);
  assert.deepEqual(
    added.rows.map((r: { name: string }) => r.name),
    ["Maya", "Ben", "Iris", "Zoe"],
    "the page read again and lists the new teammate",
  );
});

// T505 (D2, D4): a drawn face, her own picture or the letter, wherever the circle is drawn; the traits on the Team page; the dialog's voice and face
test("the Team page draws a teammate's drawn face and lists her traits; one with neither looks as before", () => {
  assert.deepEqual(seen.teamFaces.faceKinds, ["letter", "drawing", "picture", "letter"]); // Aria (the coordinator), Maya, Ben, Iris
  assert.deepEqual([seen.teamFaces.profileFace, seen.teamFaces.traits], ["drawing", ["direct", "concise"]]);
  assert.deepEqual([seen.teamFacesOwn.profileFace, seen.teamFacesOwn.traitsLine], ["picture", false]); // her picture wins over her number
  assert.deepEqual([seen.teamFacesLetter.profileFace, seen.teamFacesLetter.traitsLine], ["letter", false]);
  assert.deepEqual(
    seen.teamOpen.roster.map((p: Pick) => p.initial),
    ["A", "M", "B", "I"],
    "no face anywhere: the letters of today",
  );
});

test("the sidebar's Teammates rows draw the same face: drawn, her own picture, or the letter", () => {
  assert.deepEqual(seen.teamSidebarFaces.faceKinds, ["drawing", "picture", "letter"]);
});

test("the add dialog offers the proposed traits and six faces, and Upload shows her own picture", () => {
  const r = seen.rosterAddFaces.voice;
  assert.deepEqual(r.ticked, ["warm", "direct", "concise"]); // two proposed, one ticked (listed in the traits' order)
  assert.equal(r.boxes, 8);
  assert.equal(r.disabled.length, 5, "a fourth cannot be ticked while three are");
  assert.deepEqual(
    r.faces.map(([n]: string[]) => n),
    ["46", "47", "48", "49", "50", "51"],
  ); // Show others: the next six
  assert.equal(r.own, "picture");
  assert.ok(
    r.faces.every(([, pressed]: string[]) => pressed === "false"),
    "her own picture is in use, so no drawn face is the chosen one",
  );
});

test("Add carries the traits, the face and the prepared picture, and the dialog's temporary file is released", () => {
  const done = seen.rosterAddFacesDone;
  assert.deepEqual(done.changes, [
    {
      action: "add",
      name: "Kai",
      colour: "#2f9e8f",
      seniority: "mid",
      roles: ["all"],
      traits: ["direct", "concise"],
      face: 40,
      faceImage: "/tmp/herdwright-face-1/face.png",
    },
  ]);
  assert.equal(done.dialog.open, false);
  assert.deepEqual(done.voice.released, ["/tmp/herdwright-face-1/face.png"]);
  assert.equal(seen.rosterAdd.voice.faces.length, 6);
  assert.deepEqual(seen.rosterAdd.voice.faces[0], ["40", "true"], "the proposed face is the chosen one");
  assert.deepEqual(seen.rosterAdd.voice.ticked, ["direct", "concise"]);
});

test("the chosen face looks chosen: its button differs from the other five, as a ticked trait box does", () => {
  const { looks } = seen.rosterAdd.voice;
  const chosen = looks.filter(([pressed]: string[]) => pressed === "true");
  const others = looks.filter(([pressed]: string[]) => pressed === "false");
  assert.equal(chosen.length, 1);
  assert.equal(others.length, 5);
  assert.ok(
    others.every((o: string[]) => o[1] !== chosen[0][1] && o[2] !== chosen[0][2]),
    "the chosen face has its own background and border",
  );
});

test("the edit dialog draws the same face buttons; a teammate with no face has none chosen, so none looks chosen", () => {
  const { looks } = seen.rosterEditOpen.voice;
  assert.equal(looks.length, 6);
  assert.ok(looks.every(([pressed, background, border]: string[]) => pressed === "false" && background === looks[0][1] && border === looks[0][2]));
});

test("a picture the app cannot use is the dialog's sentence", () => {
  assert.equal(seen.rosterAddFacesRefused.dialog.problem, "big.png is over 20 MB: pick a smaller picture");
  assert.equal(seen.rosterAddFacesRefused.voice.own, null);
});

test("a voice card written by hand shows no boxes and says it is hers to edit", () => {
  const edit = seen.rosterEditByHand.voice;
  assert.equal(edit.boxes, 0);
  assert.match(edit.byHand, /Maya's voice card is written by hand/);
});

test("a refused add keeps the dialog and shows the command's sentence", () => {
  const r = seen.rosterRefused;
  assert.deepEqual([r.dialog.open, r.dialog.problem, r.dialog.name], [true, "Maya is already on the team", "Kai"]);
  assert.equal(r.changes.length, 1);
});

test("an edit sends only the roles changed, and says a step in progress carries on", () => {
  assert.deepEqual(seen.rosterEdited.changes, [{ action: "edit", slug: "ben", roles: ["plan", "review"] }]);
  const open = seen.rosterEditOpen;
  assert.deepEqual([open.dialog.open, open.dialog.title, open.dialog.roles], [true, "Edit Ben", ["plan", "review"]]);
  assert.match(open.dialog.note, /carries on/);
});

test("a removal names what will happen, and the last teammate's warns while team mode is on", () => {
  const busy = seen.rosterRemoveBusy.dialog;
  assert.match(busy.question, /Ben is on the build of T21\. Ben finishes it, then leaves/);
  assert.deepEqual([busy.confirm, busy.keep], ["Remove Ben", "Keep Ben"]);
  const removed = seen.rosterRemoved;
  assert.deepEqual(removed.changes, [{ action: "remove", slug: "iris" }]);
  assert.deepEqual([removed.dialog.open, removed.former.map(([name]: [string]) => name)], [false, ["Zoe", "Iris"]]);
  const last = seen.rosterRemoveLast.dialog;
  assert.match(last.warning, /new steps are refused until a teammate is added or brought back/);
  assert.equal(last.confirm, "Remove Maya anyway");
  const off = seen.rosterRemoveLastModeOff.dialog;
  assert.deepEqual([off.warning, off.confirm], [null, "Remove Maya"]);
});

test("a leaving teammate has no Edit or Remove, and a former teammate is brought back by one command", () => {
  const r = seen.rosterFormer;
  const maya = r.rows.find((row: { name: string }) => row.name === "Maya");
  assert.deepEqual([maya.edit, maya.remove, maya.leaving], [false, false, "Leaves after the qa of T22"]);
  assert.deepEqual(r.changes, [{ action: "rehire", slug: "zoe" }]);
  assert.deepEqual(r.former, []);
  assert.ok(r.rows.some((row: { name: string }) => row.name === "Zoe"));
});

test("with nobody on the team Add works", () => {
  const n = seen.rosterNobody;
  assert.equal(n.dialog.open, true);
  assert.ok(n.empty);
});

test("setting a level through the real page is one configure --level command", () => {
  const open = seen.levelsOpen;
  assert.equal(open.shown, true);
  assert.deepEqual(open.rows, ["Junior", "Mid", "Senior"]);
  assert.deepEqual(
    open.tags,
    [
      ["SELECT", "SELECT"],
      ["SELECT", "SELECT"],
      ["SELECT", "SELECT"],
    ],
    "the model and effort are choices, never typed",
  );
  assert.match(
    open.note,
    /moves every teammate at that level who has no model or effort of their own, from their next step\. A step already running is not changed\./,
  );
  const set = seen.levelsSet;
  assert.deepEqual(set.sent, [
    { setting: "model", level: "junior", value: "claude-opus-5-5" },
    { setting: "effort", level: "junior", value: "high" }, // the effort follows the model, as in Models (the same pair of changes)
  ]);
});

// T508: the Settings page's Skills group and its Advanced fold, in the real window
test("a skill ticked for a teammate is saved", () => {
  const k = seen.skillsSave;
  assert.deepEqual(k.boxes, ["hallmark", "notes", "sketch"], "the user-level skills no hat follows, each a box");
  assert.deepEqual(k.sent, [{ action: "edit", slug: "maya", skills: ["hallmark", "notes"] }], "one team edit, with her whole list");
  assert.deepEqual([k.maya, k.ben], [["hallmark", "notes"], []], "the read after the save shows it; Ben has none ticked");
  assert.equal(k.kept, "also kept: plan-change", "a name in his file that is not offered stays, with no box");
  assert.equal(k.status, "Saved");
});

test("the Advanced fold starts collapsed and Levels shows only after opening it", () => {
  const f = seen.advancedFold;
  assert.deepEqual(f.closed.listed, ["team", "models", "go-aheads", "sessions", "skills"]);
  assert.deepEqual([f.closed.open, f.closed.summary, f.closed.levelsShown, f.closed.pane], [false, "Advanced", false, false]);
  assert.deepEqual([f.opened.open, f.opened.levelsShown, f.opened.listed.length], [true, true, 5]);
  assert.deepEqual([f.pane, f.current], [true, "true"]);
});

test("the Advanced fold stays open across a redraw", () => {
  const k = seen.advancedKept;
  assert.deepEqual([k.open, k.current, k.pane], [true, "true", true], "a saved Levels edit redraws the page and keeps the fold and Levels");
  assert.equal(k.sent.length, 2, "the save did send its changes before that read");
  assert.ok(k.reads >= 2, "and the page read again after it");
});

test("a level the runtime refuses opens the page, says why, and can be corrected there (T496)", () => {
  const stale = seen.levelsStale;
  assert.equal(stale.problems.length, 1);
  assert.match(
    stale.problems[0],
    /^Mid sets the effort turbo, which this runtime refuses: 'turbo' is not an effort of Claude Code.*Choose another below, or Not set\.$/,
  );
  assert.equal(stale.mid, "turbo", "the stored value stays in the select, so the page shows what is held");
  const fixed = seen.levelsStaleFixed;
  assert.deepEqual([fixed.problems, fixed.mid, fixed.status], [[], "high", "Saved"]);
});

test("a read that fails says so and offers Try again", () => {
  const c = seen.settingsCannotRead;
  assert.deepEqual({ retry: c.retry, fields: c.fields, groups: c.groups }, { retry: true, fields: 0, groups: 0 });
  assert.match(c.problem, /could not be read.*no profile: run `bin\/hw first-run`$/, "the page says so, in the command's words");
  assert.equal(c.reads, 2, "Try again reads once more");
});

// T487 fix round 2 (review S1919, QA S1920)
test("a read asked while one runs is not lost: the page ends on the saved value", () => {
  const r = seen.settingsReadAfterSave;
  assert.deepEqual(r.changes, [{ setting: "go-ahead", name: "auto_merge", on: false }]);
  assert.equal(r.checked, false, "the held read's old value does not replace what the command stored");
  assert.equal(r.reads, 3, "the page read when opened, on focus, and once more after the Save");
});

test("the two selects of a Models row have different names, each saying row and column", () => {
  assert.deepEqual(seen.settingsLabels, ["QA Model", "QA Effort", "Build Model", "Build Effort"]);
});

test("a Save's answer is announced by one status region that stays in the page", () => {
  const a = seen.settingsAnnounced;
  assert.deepEqual(
    { exists: a.exists, same: a.same, attached: a.attached, role: a.role, rebuilt: a.rebuilt },
    { exists: true, same: true, attached: true, role: "status", rebuilt: 0 },
  );
  assert.ok(a.text.includes("Claude Code keeps the effort 'max' for one session only"), JSON.stringify(a));
});

test("a multi-digit session limit is typed whole and Save sends it", () => {
  const l = seen.settingsLimit;
  assert.deepEqual(l.typed, { value: "12", focused: true });
  assert.deepEqual(l.changes, [{ setting: "max-sessions", value: 12 }]);
});

for (const theme of ["settingsLight", "settingsDark"]) {
  test(`the Settings page's contrast holds in ${theme.endsWith("Light") ? "light" : "dark"}`, () => {
    const ratios = seen[theme] as Record<string, number>;
    assert.ok(
      Object.values(ratios).every((r) => typeof r === "number"),
      JSON.stringify(ratios),
    );
    const low = Object.entries(ratios).filter(([name, r]) => r < (name.endsWith("select border") ? 3 : 4.5));
    assert.deepEqual(low, [], JSON.stringify(ratios));
  });
}

for (const width of ["settings720", "settings1360"]) {
  test(`the Settings page does not scroll sideways at ${width.slice(8)} wide`, () => {
    assert.deepEqual(seen[width], { sideways: false, shown: true });
  });
}

// T488 Story 1: the Team entry and page (the entry is a row under Board, in the look of mock-up B, D2).
test("the Team entry opens the page and the other rows bring theirs back", () => {
  const open = seen.teamOpen;
  assert.deepEqual(
    { title: open.title, meta: open.meta, page: open.page, chat: open.chat, board: open.board, settings: open.settings },
    { title: "Team", meta: "Who is on the team", page: true, chat: false, board: false, settings: false },
  );
  assert.deepEqual(open.selected, ["team-rows"], "only the Team entry is marked selected");
  assert.deepEqual(seen.teamToConversation, { page: false, selected: ["conversation-rows"], entrySelected: false, chat: true, board: false, settings: false });
  assert.deepEqual(seen.teamToBoard, { page: false, selected: ["board-rows"], entrySelected: false, chat: false, board: true, settings: false });
  assert.deepEqual(seen.teamToSettings, { page: false, selected: [], entrySelected: true, chat: false, board: false, settings: true });
});

// T488 Story 2 and 5: the roster, and the profile of the selected one.
type Pick = { name: string; meta: string; usage: string | null; current: boolean; swatch: string; initial: string };
test("teammates show as cards with no control, the coordinator first, and the first one is selected", () => {
  const t = seen.teamOpen;
  assert.deepEqual(
    t.roster.map((p: Pick) => [p.name, p.meta, p.current, p.swatch, p.initial]),
    [
      ["Aria", "Coordinator", true, "", "A"], // the name the assistant has (the stub's), no colour of its own
      ["Maya", "senior", false, "teal", "M"],
      ["Ben", "mid", false, "orange", "B"],
      ["Iris", "mid", false, "", "I"], // "notacolour": the browser cannot read it, so the face is neutral
    ],
  );
  assert.equal(t.controls, 0, "read only: no input, select or text box");
  assert.equal(t.reads, 1, "the coordinator comes from the same read as the teammates (no second call)");
  assert.deepEqual([t.banner, t.nobody, t.refused], [null, null, []]);
});

// T510 Stories 3 and 4 (Q1504, Q1505)
test("teammates' cards show the month's total, their panels the four kinds and the tasks", () => {
  assert.deepEqual(
    seen.teamOpen.roster.map((p: Pick) => [p.name, p.usage]),
    [
      ["Aria", null],
      ["Maya", "1.2M"],
      ["Ben", "700"],
      ["Iris", null],
    ], // the card has the total only; nothing for none counted
  );
  assert.deepEqual(seen.teamPick.profile.usage, {
    heading: "This month",
    kinds: [
      ["Input", "4.0k"],
      ["Output", "500"],
      ["Cache read", "1.2M"],
      ["Cache write", "0"],
    ],
    tasks: [
      ["T510", "Team card cost", "1.0M"],
      ["T502", "Token count fix", "200.0k"],
      ["T497", "Roster nits", "4.0k"],
    ],
    more: null,
    none: null,
  });
  const ben = seen.teamBen.profile.usage;
  assert.deepEqual(
    ben.tasks.map((row: string[]) => row[0]),
    ["T107", "T106", "T105", "T104", "T103"],
    "a short list: the newest five",
  );
  assert.equal(ben.more, "and 2 more");
  assert.deepEqual(seen.teamUnreadable.profile.usage, { heading: "This month", kinds: [], tasks: [], more: null, none: "No tokens counted this month" });
});

test("the coordinator shows no figure: no total on its card and no 'This month' block in its panel", () => {
  assert.equal(seen.teamOpen.roster[0].usage, null);
  assert.equal(seen.teamOpen.profile.usage, null);
});

test("the coordinator is on the team: its own model and effort, no seniority, skills or colour", () => {
  assert.deepEqual(seen.teamOpen.profile, {
    name: "Aria",
    line: "Coordinator",
    swatch: "",
    facts: [
      ["Model", "sonnet"],
      ["Effort", "high"],
    ],
    skills: [],
    noSkills: null,
    skillsLine: false,
    usage: null,
  });
});

test("choosing a teammate shows her profile: colour, seniority, model, effort and skills as chips", () => {
  const { usage: _usage, ...profile } = seen.teamPick.profile; // the month's usage has its own test
  assert.deepEqual(profile, {
    name: "Maya",
    line: "teal · senior",
    swatch: "teal",
    facts: [
      ["Seniority", "senior"],
      ["Model", "default"],
      ["Effort", "default"],
    ],
    skills: ["plan-change", "implement-change"],
    noSkills: null,
    skillsLine: true,
  });
  assert.deepEqual(
    seen.teamPick.roster.map((p: Pick) => p.current),
    [false, true, false, false],
  );
  assert.deepEqual(seen.teamBen.profile.facts, [
    ["Seniority", "mid"],
    ["Model", "claude-opus-5-5"],
    ["Effort", "high"],
  ]);
});

test("a teammate with no skills says so in words, and a colour the browser cannot read shows as the word alone", () => {
  const iris = seen.teamUnreadable.profile;
  assert.deepEqual([iris.name, iris.line, iris.swatch, iris.skills, iris.noSkills], ["Iris", "notacolour · mid", "", [], "No skills listed"]);
  const empty = seen.teamEmptyColour.profile;
  assert.deepEqual([empty.line, empty.swatch], ["mid", ""], "an empty colour shows nothing");
});

// T488 Story 4
test("team mode off: the teammates and the coordinator show with a plain line saying so", () => {
  const t = seen.teamOff;
  assert.equal(t.roster.length, 4);
  assert.equal(t.banner, "Team mode is off. Herdwright’s workers run as always. These teammates take no step until you turn it on in Settings.");
});

test("no teammate file: the coordinator is there and the page says there is no teammate", () => {
  const t = seen.teamNobody;
  assert.deepEqual(
    t.roster.map((p: Pick) => p.name),
    ["Aria"],
  );
  assert.equal(t.nobody, "No teammate yet. A teammate is one file in profile/team/.");
  assert.ok(t.banner, "team mode is off here too, and it says so");
});

test("a file bin/hw refuses is named with its problem beside the valid teammates", () => {
  const t = seen.teamRefused;
  assert.equal(t.roster.length, 4);
  assert.deepEqual(t.refused, ["noname.md: the header has no `name:`"]);
});

test("the Team page says a failed read and offers Try again", () => {
  const c = seen.teamCannotRead;
  assert.deepEqual({ retry: c.retry, roster: c.roster, profile: c.profile }, { retry: true, roster: 0, profile: false });
  assert.match(c.problem, /^The team could not be read\. no profile: run `bin\/hw first-run`$/, "in the command's words");
  assert.equal(c.reads, 2, "Try again reads once more");
});

test("the Team page says it is reading, not an empty team, until the read answers", () => {
  const r = seen.teamReading;
  assert.deepEqual(r.reading, { note: "Reading the team…", roster: 0, nobody: false });
  assert.deepEqual(r.after, { note: false, roster: 4 });
});

test("the Team page reads again when the window is focused, and keeps the teammate chosen", () => {
  assert.deepEqual(seen.teamFocus, { before: "Maya", skills: ["review-change"], name: "Maya", reads: 2 });
});

for (const theme of ["teamLight", "teamDark"]) {
  test(`the Team page's contrast holds in ${theme.endsWith("Light") ? "light" : "dark"}`, () => {
    const ratios = seen[theme] as Record<string, number | null>;
    assert.ok(
      Object.values(ratios).every((r) => typeof r === "number"),
      JSON.stringify(ratios),
    );
    assert.deepEqual(
      Object.entries(ratios).filter(([, r]) => (r as number) < 4.5),
      [],
      JSON.stringify(ratios),
    );
  });
}

for (const width of ["team720", "team1360"]) {
  test(`the Team page does not scroll sideways at ${width.slice(4)} wide`, () => {
    assert.deepEqual(seen[width], { sideways: false, shown: true, roster: true, profile: true });
  });
}

// T519: the Team page's rules are scoped to it, and it keeps its layout.
test("the Team page keeps its layout: cards span the list, the profile beside it, or below it when narrow", () => {
  assert.deepEqual(seen.team1360Boxes, { fill: true, beside: true, below: false });
  assert.equal(seen.team720Boxes.beside, false);
  assert.equal(seen.team720Boxes.below, true);
});

test("Settings shows alone, and leaving it restores the view", () => {
  const { settingsFromBoard: board, settingsFromTask: task, settingsFromWorker: worker } = seen;
  assert.deepEqual([board.before.title, board.before.views], ["Board", ["board-view"]]);
  assert.match(task.before.title, /^T\d+ /, "a task's detail was open");
  assert.deepEqual(worker.before.views, ["worker-view"]);
  assert.deepEqual([board.after, task.after, worker.after, seen.settingsFromWorkerKeys], Array(4).fill(["settings-view"]));
  assert.deepEqual(seen.settingsToWorker, ["worker-view"]);
});

test("the model picker button is its natural width", () => {
  const { drawn, natural } = seen.pickerWidth;
  assert.ok(Math.abs(drawn - natural) < 1, `the button is ${drawn} px wide, its content ${natural} px`);
});

test("each teammate row in Settings spans the list", () => {
  for (const name of ["settings1360Rows", "settings720Rows"]) assert.deepEqual(seen[name], { rows: 3, span: 3, lines: 3 }, name);
});
