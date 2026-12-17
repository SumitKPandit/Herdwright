// Story 1: the window's list, without the DOM: its rows, what is selected, and (T434) the count of what waits on the
// user, which replaced the Needs you section.
import { test } from "node:test";
import assert from "node:assert/strict";
import type { BoardColumn } from "../src/renderer/activity.ts";
import { BoardModel } from "../src/renderer/board.ts";
import { InboxModel, LIST_HIDDEN_KEY, EarlyEvents, needsLabel, notSentNotice, waitingHeading, type Store } from "../src/renderer/inbox.ts";
import { NEXT_ITEM } from "../src/shared/messages.ts";
import type { Worker } from "../src/shared/types.ts";

const worker = (session: string, task: string, state = "running"): Worker => ({ session, task, title: `${task} work`, hat: "build", state });

class MemoryStore implements Store {
  values = new Map<string, string>();
  getItem(key: string) { return this.values.get(key) ?? null; }
  setItem(key: string, value: string) { this.values.set(key, value); }
}

function inbox(store: Store | null = new MemoryStore()) {
  const board = new BoardModel();
  return { board, model: new InboxModel(store, board) };
}

const task = (n: number) => ({ task: `T${n}`, title: `Task ${n}`, ticket: null, marks: [], running: false, tokens: null, not_counted: null });
const stages = (counts: Record<string, number>): BoardColumn[] => {
  let n = 0;
  return ["Backlog", "Planning", "Building", "Verifying", "Reviewing", "Done"].map((name) => ({
    name, finished: name === "Done", more: 0, cards: Array.from({ length: counts[name] ?? 0 }, () => task(++n)),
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
  assert.deepEqual(s.workers.map((r) => r.key), ["worker:S1", "worker:S2", "worker:S3"]);

  const empty = inbox();
  empty.model.boardRead(0, []);
  assert.equal(empty.model.sections().count, null, "no count when nothing waits");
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
  const throwing: Store = { getItem() { throw new Error("denied"); }, setItem() { throw new Error("denied"); } };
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
