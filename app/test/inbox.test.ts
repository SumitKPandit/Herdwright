// Story 1: the window's list, without the DOM: its rows, what is selected, and (T434) the count of what waits on the
// user, which replaced the Needs you section.
import { test } from "node:test";
import assert from "node:assert/strict";
import type { BoardColumn } from "../src/renderer/activity.ts";
import { BoardModel } from "../src/renderer/board.ts";
import { InboxModel, LIST_HIDDEN_KEY, EarlyEvents, needsLabel, notSentNotice, waitingHeading, type Store } from "../src/renderer/inbox.ts";
import * as teamWords from "../src/renderer/team-words.ts";
import { NEXT_ITEM } from "../src/shared/messages.ts";
import type { Worker } from "../src/shared/types.ts";

const worker = (session: string, task: string, state = "running"): Worker => ({ session, task, title: `${task} work`, hat: "build", state });

class MemoryStore implements Store {
  values = new Map<string, string>();
  getItem(key: string) {
    return this.values.get(key) ?? null;
  }
  setItem(key: string, value: string) {
    this.values.set(key, value);
  }
}

function inbox(store: Store | null = new MemoryStore()) {
  const board = new BoardModel();
  return { board, model: new InboxModel(store, board) };
}

const task = (n: number) => ({ task: `T${n}`, title: `Task ${n}`, ticket: null, marks: [], running: false, tokens: null, not_counted: null });
const stages = (counts: Record<string, number>): BoardColumn[] => {
  let n = 0;
  return ["Backlog", "Planning", "Building", "Verifying", "Reviewing", "Done"].map((name) => ({
    name,
    finished: name === "Done",
    more: 0,
    cards: Array.from({ length: counts[name] ?? 0 }, () => task(++n)),
  }));
};

test("the list's sections, in order: Conversation, Board, Workers; no Needs you or Later (T434)", () => {
  const { model } = inbox();
  model.boardRead(3, []);
  model.workersRead([worker("S1", "T1"), worker("S2", "T5"), worker("S3", "T6")]);
  const s = model.sections();
  assert.deepEqual(Object.keys(s), ["conversation", "board", "workers", "count"]);
  assert.equal(s.count, "3 need you");
  assert.equal(s.conversation.title, "Conversation", "the name shows only at the list's top (design F11, Q1205)");
  assert.equal(s.board.title, "Board", "the Board row sits under Conversation (T427 Q2); the view draws it there");
  assert.deepEqual(
    s.workers.map((r) => r.key),
    ["worker:S1", "worker:S2", "worker:S3"],
  );

  const empty = inbox();
  empty.model.boardRead(0, []);
  assert.equal(empty.model.sections().count, null, "no count when nothing waits");
});

test("with team mode off the heading, notes and rows are today's", () => {
  const { model } = inbox();
  model.workersRead([worker("S1", "T1"), worker("S2", "T5", "waiting_user")]);
  assert.deepEqual(model.sections().workers, [
    { key: "worker:S1", title: "T1 T1 work", meta: ["S1", "build", "working"], waiting: false },
    { key: "worker:S2", title: "T5 T5 work", meta: ["S2", "build", "waits on you"], waiting: true },
  ]); // the heading word and notes are drawn by the window: test/window-checks.ts pins them
});

const TEAM_CHAT = "team-chat"; // the Team chat row's key
// T501 Story: the sidebar in team mode (the user, 2026-12-21: under Teammates "a circle with first letter of teammate's name
// against their color and then their name and then what they're doing ... in the second line, the task").
const mate = (session: string, task: string, title: string, hat: string, teammate: string, colour: string | null, state = "running"): Worker =>
  ({ session, task, title, hat, state, teammate, colour }) as Worker;

function teamInbox() {
  const made = inbox();
  made.model.teamModeRead(true);
  return made;
}

test("in team mode the Teammates rows show a letter circle, the name, the activity and the task", () => {
  const { model } = teamInbox();
  model.workersRead([mate("S1", "T1", "Fix the board", "build", "Maya", "teal"), mate("S2", "T2", "Add retries", "review", "Iris", "violet", "waiting_user")]);
  assert.equal(model.heading, "Teammates");
  assert.deepEqual(model.sections().workers, [
    {
      key: "worker:S1",
      title: "Maya",
      meta: ["Build · T1 Fix the board"],
      face: { name: "Maya", colour: "teal", face: null, face_image: null },
      waiting: false,
    },
    {
      key: "worker:S2",
      title: "Iris",
      meta: ["Review · T2 Add retries", "waits on you"],
      face: { name: "Iris", colour: "violet", face: null, face_image: null },
      waiting: true,
    },
  ]);
});

test("the five hats are worded analysis, plan, build, review and QA", () => {
  assert.deepEqual((teamWords as Record<string, unknown>).ACTIVITY, { analyst: "Analysis", plan: "Plan", build: "Build", review: "Review", qa: "QA" });
});

test("the Teammates notes: reading, nobody working, cannot read", () => {
  const { model } = teamInbox();
  assert.equal(model.workersNote(false), "Reading teammates…");
  assert.equal(model.workersNote(true), "No teammate is working.");
  model.workersRead([mate("S1", "T1", "Fix", "build", "Maya", "teal")]);
  assert.equal(model.workersNote(true), null);
  const off = inbox().model;
  assert.deepEqual([off.workersNote(false), off.workersNote(true)], ["Reading workers…", "No worker is running."]);
  assert.equal(off.heading, "Workers");
});

test("a Teammates row keeps the worker key and its screen", () => {
  const { model } = teamInbox();
  model.workersRead([mate("S7", "T1", "Fix", "build", "Maya", "teal")]);
  model.select("worker:S7");
  assert.equal(model.selected, "worker:S7");
  model.workersRead([]);
  assert.equal(model.selected, "conversation", "a session that ended hands the selection back, as a Workers row does");
});

test("a session with no teammate is listed as a worker row below the teammates", () => {
  const { model } = teamInbox();
  model.workersRead([{ ...worker("S2", "T5"), teammate: null, colour: null } as Worker, mate("S3", "T6", "Fix", "qa", "Ben", null)]);
  assert.deepEqual(model.sections().workers, [
    { key: "worker:S3", title: "Ben", meta: ["QA · T6 Fix"], face: { name: "Ben", colour: null, face: null, face_image: null }, waiting: false },
    { key: "worker:S2", title: "T5 T5 work", meta: ["S2", "build", "working"], waiting: false },
  ]);
});

test("the Team chat row is listed in team mode only and stays selected", () => {
  const { model } = inbox();
  assert.equal(model.teamChat, null);
  model.teamModeRead(true);
  assert.deepEqual(model.teamChat, { key: TEAM_CHAT, title: "Team chat", meta: [] });
  model.select(TEAM_CHAT);
  model.boardRead(2, []);
  model.workersRead([]);
  assert.equal(model.selected, TEAM_CHAT, "what the board or the workers hold never hands the selection on");
  model.teamModeRead(false);
  assert.equal(model.selected, "conversation", "with team mode off there is no such row to stay on");
});

test("a channel read changes no count, badge or arrival", () => {
  const { model } = teamInbox();
  model.boardRead(3, [], 0);
  model.select(TEAM_CHAT);
  assert.deepEqual([model.sections().count, model.waiting], ["3 need you", 3]);
  assert.equal(model.boardRead(3, [], 1), 0, "no arrival either");
});

test("a message sent while a permission request is open says it waits, and why", () => {
  assert.equal(waitingHeading("Zed", true), "You · waits until you answer Zed’s permission request");
  assert.equal(waitingHeading("Zed", false), "You · waits until Zed finishes this turn");
});

test("a selected item that disappears hands the selection on", () => {
  const { model } = inbox();
  assert.equal(model.selected, "conversation", "the window opens on the conversation");
  model.workersRead([worker("S1", "T1")]);
  model.select("worker:S1");
  model.workersRead([]);
  assert.equal(model.selected, "conversation");
});

test("the Board row is never handed on, whatever the board holds (T427)", () => {
  const { model } = inbox();
  model.boardRead(0, []);
  model.select("board");
  model.workersRead([]);
  model.boardRead(0, []);
  model.changed();
  assert.equal(model.selected, "board");
});

test("the Team page stays selected whatever the board and workers hold (T488)", () => {
  const { model } = inbox();
  model.workersRead([worker("S1", "T1")]);
  model.select("worker:S1");
  model.select("team");
  assert.equal(model.selected, "team");
  model.workersRead([]); // a worker's row is handed on when it is gone; the Team page is not
  model.boardRead(0, []);
  model.changed();
  assert.equal(model.selected, "team");
  assert.deepEqual(Object.keys(model.sections()), ["conversation", "board", "workers", "count"]); // the Team row is no section either
  model.select("settings");
  assert.equal(model.selected, "settings");
});

test("the Settings page stays selected whatever the board and workers hold (T487)", () => {
  const { model } = inbox();
  model.workersRead([worker("S1", "T1")]);
  model.select("worker:S1");
  model.select("settings");
  assert.equal(model.selected, "settings");
  model.workersRead([]); // the worker the selection came from is gone: a worker's row is handed on, Settings is not
  model.boardRead(0, []);
  model.changed();
  assert.equal(model.selected, "settings");
  assert.deepEqual(Object.keys(model.sections()), ["conversation", "board", "workers", "count"]); // Settings is no section: it sits in the list's foot
  model.select("conversation");
  assert.equal(model.selected, "conversation");
});

test("a new reply marks the conversation row while it is not selected", () => {
  const { model } = inbox();
  model.boardRead(0, []);
  model.workersRead([worker("S1", "T1")]);
  model.select("worker:S1");
  model.reply("## Both are started\n\nT422 is building.", false);
  assert.equal(model.sections().conversation.new, true);
  assert.equal(model.sections().conversation.meta[0], "Both are started");
  model.select("conversation");
  assert.equal(model.sections().conversation.new, false);
  model.reply("Done.", false);
  assert.equal(model.sections().conversation.new, false, "a reply seen as it arrives is not new");
});

test("a new reply marks the conversation row while the Board row is selected (T427)", () => {
  const { model } = inbox();
  model.boardRead(0, []);
  model.select("board");
  model.reply("T12 moved to review.", false);
  assert.equal(model.sections().conversation.new, true);
});

test("a quiet turn does not mark the conversation new", () => {
  const { model } = inbox();
  model.boardRead(0, []);
  model.reply("T350 moved on to QA by itself.", true);
  assert.equal(model.sections().conversation.new, false);
});

test("the list can be hidden and shown, and stays as left after a restart", () => {
  const store = new MemoryStore();
  const first = inbox(store);
  assert.equal(first.model.listHidden, false);
  first.model.hideList();
  assert.equal(store.values.get(LIST_HIDDEN_KEY), "true");
  assert.equal(inbox(store).model.listHidden, true);
  const again = inbox(store);
  again.model.showList();
  assert.equal(again.model.listHidden, false);
  const throwing: Store = {
    getItem() {
      throw new Error("denied");
    },
    setItem() {
      throw new Error("denied");
    },
  };
  assert.equal(inbox(throwing).model.listHidden, false);
});

// Carried over from T417 (review S1564): a coordinator event sent before the window listens is kept and shown.
test("an event sent before the window subscribes is replayed when it does", () => {
  const early = new EarlyEvents<string>();
  early.push("state ended");
  const seen: string[] = [];
  early.listen((event) => seen.push(event));
  early.push("notice");
  assert.deepEqual(seen, ["state ended", "notice"]);
});

// Carried over from T417 (QA S1565 H1): the not-sent notice does not promise that reopening the app helps.
test("the not-sent notice promises nothing a restart may not do", () => {
  const text = notSentNotice("Zed");
  assert.match(text, /^Not sent: Zed has stopped\./);
  assert.match(text, /back in the box/);
  assert.doesNotMatch(text, /reopen|restart/i);
});

// T427 Story 1: the board in the window.
test("the board is a row under Conversation, counting the tasks in progress (T427 Q2)", () => {
  const { board, model } = inbox();
  board.update(stages({ Planning: 2, Building: 3, Reviewing: 1, Backlog: 4, Done: 9 }));
  model.boardRead(0, []);
  const row = model.sections().board;
  assert.deepEqual([row.key, row.title, row.meta], ["board", "Board", ["6 in progress"]]);
  model.select("board");
  assert.equal(model.selected, "board");
});

test("with nothing in progress the Board row says so (T427 Q2a)", () => {
  const { board, model } = inbox();
  board.update(stages({ Backlog: 4, Done: 9 }));
  model.boardRead(0, []);
  assert.deepEqual(model.sections().board.meta, ["Nothing in progress"]);
});

test("the Board row's count follows the board (T427)", () => {
  const { board, model } = inbox();
  board.update(stages({ Planning: 2, Building: 3, Reviewing: 1 }));
  model.boardRead(0, []);
  board.update(stages({ Planning: 2, Building: 3, Verifying: 1, Reviewing: 1 }));
  model.boardRead(0, []);
  assert.deepEqual(model.sections().board.meta, ["7 in progress"]);
});

// T427 Story 2: a task's detail from its card.
test("back to the columns from a task's detail, by Back or the Board row (T427 Q4b)", () => {
  const { board, model } = inbox();
  board.update(stages({ Building: 6 }));
  model.boardRead(0, []);
  model.select("board");
  board.toggle("Building");
  board.open("T1");
  board.back();
  assert.equal(board.task, null);
  board.open("T1");
  model.select("board");
  assert.equal(board.task, null, "the Board row shows the columns");
  assert.equal(board.stage(board.stages[2]).button, "Show fewer", "as they were");
});

test("a task that leaves the board closes its detail (T427)", () => {
  const { board, model } = inbox();
  board.update(stages({ Building: 1 }));
  model.boardRead(0, []);
  model.select("board");
  board.open("T1");
  board.update(stages({}));
  model.boardRead(0, []);
  assert.equal(board.task, null);
  assert.equal(model.selected, "board");
});

// T434 Story 1: a count of what waits on the user replaces the Needs you section; a click asks for the next item.
test("the count reads 'N need you', and nothing at 0", () => {
  assert.equal(needsLabel(3), "3 need you");
  assert.equal(needsLabel(1), "1 needs you");
  assert.equal(needsLabel(0), null);
});

test("the count follows the board's reads", () => {
  const { model } = inbox();
  model.boardRead(2, []);
  assert.equal(model.sections().count, "2 need you");
  model.boardRead(1, []);
  assert.equal(model.sections().count, "1 needs you", "an answered item leaves the count on the next read");
  model.hideList();
  assert.equal(model.sections().count, "1 needs you", "with the list hidden, the count still shows (in the header)");
});

test("clicking the count asks the coordinator for the next item", () => {
  assert.equal(NEXT_ITEM, "Bring me the next thing that needs me, from the app.");
});

// T476 Story 2: a new worker question shows only once its 2-minute hold ends (D2 Q1431, D3 Q1432)
const MINUTE = 60_000;
const need = (task: string, kind: string, text = "words") => ({ task, kind, text, url: null, since: "2026-12-18 07:00" });
const question = need("T7", "question", "Q7 (Engineering): which port?");
const plan = need("T8", "plan awaiting approval");

test("the count leaves a held question out until the hold ends (T476 2.1)", () => {
  const { model } = inbox();
  model.boardRead(1, [plan], 0);
  model.boardRead(2, [plan, question], 0);
  assert.equal(model.sections().count, "1 needs you");
  model.boardRead(2, [plan, question], 2 * MINUTE);
  assert.equal(model.sections().count, "2 need you");
});

test("a task's open questions leave a held question out until the hold ends (T476 2.3)", () => {
  const { model } = inbox();
  model.boardRead(1, [plan], 0);
  model.boardRead(2, [plan, question], 0);
  assert.deepEqual(model.shown, [plan]);
  model.boardRead(2, [plan, question], 2 * MINUTE);
  assert.deepEqual(model.shown, [plan, question]);
});

test("a question answered within the hold never shows (T476 2.4)", () => {
  const { model } = inbox();
  model.boardRead(0, [], 0);
  const seen: unknown[] = [];
  for (const [items, minutes] of [
    [[question], 0],
    [[question], 1],
    [[], 1.5],
    [[], 3],
  ] as const) {
    const arrivals = model.boardRead(items.length, [...items], minutes * MINUTE);
    seen.push([arrivals, model.sections().count, model.waiting, model.shown.length]);
  }
  assert.deepEqual(seen, [
    [0, null, 0, 0],
    [0, null, 0, 0],
    [0, null, 0, 0],
    [0, null, 0, 0],
  ]);
});

test("a held question under a plan awaiting approval does not lower the count (T476 2.5)", () => {
  const { model } = inbox();
  const ownPlan = need("T7", "plan awaiting approval");
  model.boardRead(1, [ownPlan], 0);
  model.boardRead(1, [ownPlan, question], 0); // needs_count counts the task once (status.py one_per_plan)
  assert.equal(model.sections().count, "1 needs you");
});

test("questions open at the first read show at once, with no chime (T476 2.6)", () => {
  const { model } = inbox();
  assert.equal(model.boardRead(2, [plan, question], 0), 0);
  assert.equal(model.sections().count, "2 need you");
  assert.deepEqual(model.shown, [plan, question]);
});
