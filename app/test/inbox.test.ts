// Story 1: an inbox of what needs me. The list's sections and what is selected, without the DOM.
import { test } from "node:test";
import assert from "node:assert/strict";
import type { BoardColumn } from "../src/renderer/activity.ts";
import { BoardModel } from "../src/renderer/board.ts";
import { InboxModel, LIST_HIDDEN_KEY, EarlyEvents, needsLabel, notSentNotice, waitingHeading } from "../src/renderer/inbox.ts";
import { NEXT_ITEM } from "../src/shared/messages.ts";
import { NeedsModel, type Store } from "../src/renderer/needs.ts";
import type { NeedsItem, Worker } from "../src/shared/types.ts";

const question = (n: number, since: string, task = "T1"): NeedsItem =>
  ({ task, kind: "question", text: `Q${n} (Engineering): which base branch?`, url: null, since });
const plan: NeedsItem = { task: "T2", kind: "plan awaiting approval", text: "Board shows token caps", url: null, since: "2026-12-15 08:00" };
const worker = (session: string, task: string, state = "running"): Worker => ({ session, task, title: `${task} work`, hat: "build", state });
const permission = { id: "p1", tool: "Bash", input: "ls" };

class MemoryStore implements Store {
  values = new Map<string, string>();
  getItem(key: string) { return this.values.get(key) ?? null; }
  setItem(key: string, value: string) { this.values.set(key, value); }
}

function inbox(store: Store | null = new MemoryStore()) {
  const needs = new NeedsModel(store);
  const board = new BoardModel();
  return { needs, board, model: new InboxModel(needs, store, "Zed", board) };
}

const task = (n: number) => ({ task: `T${n}`, title: `Task ${n}`, ticket: null, marks: [], running: false, tokens: null, not_counted: null });
const stages = (counts: Record<string, number>): BoardColumn[] => {
  let n = 0;
  return ["Backlog", "Planning", "Building", "Verifying", "Reviewing", "Done"].map((name) => ({
    name, finished: name === "Done", more: 0, cards: Array.from({ length: counts[name] ?? 0 }, () => task(++n)),
  }));
};

const NOW = new Date(2026, 11, 15, 10, 0);

test("the list's sections, in order", () => {
  const { needs, model } = inbox();
  needs.update([question(2, "2026-12-15 09:00"), question(1, "2026-12-15 08:30"), plan]);
  needs.putOff("T2 plan awaiting approval");
  model.boardRead();
  model.workersRead([worker("S1", "T1"), worker("S2", "T5"), worker("S3", "T6")]);
  const s = model.sections(NOW);
  assert.deepEqual(s.needs.map((r) => r.title), ["which base branch?", "which base branch?"], "the number and owner leave the title (design F5)");
  assert.deepEqual(s.later.map((r) => r.title), ["Board shows token caps"]);
  assert.equal(s.conversation.title, "Conversation", "the name shows only at the list's top (design F11, Q1205)");
  assert.equal(s.board.title, "Board", "the Board row sits under Conversation (T427 Q2); the view draws it there");
  assert.deepEqual(s.workers.map((r) => r.key), ["worker:S1", "worker:S2", "worker:S3"]);
  assert.deepEqual(s.needs[0].meta, ["T1", "question", "Engineering"]);
  assert.equal(s.needs[0].age, "1 h ago");

  const empty = inbox();
  empty.model.boardRead();
  assert.equal(empty.model.sections(NOW).needsNote, "Nothing. You are free.");
  assert.deepEqual(empty.model.sections(NOW).later, []);
});

test("a question's number and owner leave its title; one without an owner keeps its words", () => {
  const { needs, model } = inbox();
  needs.update([{ ...question(3, "2026-12-15 09:00"), text: "Q3 Which base branch? …" }, { ...question(4, "2026-12-15 09:10"), text: "Q4 (Product, Design): Which colour?" }]);
  model.boardRead();
  const rows = model.sections(NOW).needs;
  assert.deepEqual(rows.map((r) => [r.title, r.meta]), [["Which base branch? …", ["T1", "question"]], ["Which colour?", ["T1", "question", "Product, Design"]]]);
  assert.deepEqual(rows.map((r) => r.number), ["Q3", "Q4"]);
});

test("a permission card leads Needs you and takes no selection", () => {
  const { needs, model } = inbox();
  needs.update([question(1, "2026-12-15 08:30")]);
  model.boardRead();
  model.select("conversation");
  needs.addPermission(permission);
  model.changed();
  const s = model.sections(NOW);
  assert.equal(s.needs[0].key, "permission:p1");
  assert.equal(s.needs[0].accent, true);
  assert.equal(s.needs[0].title, "Zed wants to use Bash");
  assert.equal(model.selected, "conversation");
});

test("a message sent while a permission request is open says it waits, and why", () => {
  assert.equal(waitingHeading("Zed", true), "You · waits until you answer Zed’s permission request");
  assert.equal(waitingHeading("Zed", false), "You · waits until Zed finishes this turn");
});

test("what is selected when the window opens", () => {
  const one = inbox();
  assert.equal(one.model.selected, "conversation");
  one.needs.update([question(2, "2026-12-15 09:00"), question(1, "2026-12-15 08:30")]);
  one.model.boardRead();
  assert.equal(one.model.selected, "card:Q1");

  const none = inbox();
  none.needs.update([]);
  none.model.boardRead();
  assert.equal(none.model.selected, "conversation");
  none.needs.update([question(1, "2026-12-15 08:30")]);
  none.model.boardRead();
  assert.equal(none.model.selected, "conversation", "only the window's opening selects a card by itself");
});

test("after a card is sent, approved or put off, the next one is selected", () => {
  const { needs, model } = inbox();
  needs.update([question(1, "2026-12-15 07:00"), question(2, "2026-12-15 07:30"), plan]);
  model.boardRead();
  assert.equal(model.selected, "card:Q1");
  needs.answer("Q1", "main");
  model.acted("card:Q1");
  assert.equal(model.selected, "card:Q2");
  needs.putOff("Q2");
  model.acted("card:Q2");
  assert.equal(model.selected, "card:T2 plan awaiting approval");
  needs.approve("T2 plan awaiting approval");
  model.acted("card:T2 plan awaiting approval");
  assert.equal(model.selected, "conversation");
});

test("a selected item that disappears hands the selection on", () => {
  const { needs, model } = inbox();
  needs.update([question(1, "2026-12-15 07:00")]);
  model.boardRead();
  needs.update([]);
  model.boardRead();
  assert.equal(model.selected, "conversation");
  model.workersRead([worker("S1", "T1")]);
  model.select("worker:S1");
  model.workersRead([]);
  assert.equal(model.selected, "conversation");
});

test("the Board row is never handed on, whatever the board holds (T427)", () => {
  const { needs, model } = inbox();
  needs.update([]);
  model.boardRead();
  model.select("board");
  model.workersRead([]);
  model.boardRead();
  model.changed();
  assert.equal(model.selected, "board");
});

test("a new reply marks the conversation row while it is not selected", () => {
  const { needs, model } = inbox();
  needs.update([question(1, "2026-12-15 07:00")]);
  model.boardRead();
  model.reply("## Both are started\n\nT422 is building.", false);
  assert.equal(model.sections(NOW).conversation.new, true);
  assert.equal(model.sections(NOW).conversation.meta[0], "Both are started");
  model.select("conversation");
  assert.equal(model.sections(NOW).conversation.new, false);
  model.reply("Done.", false);
  assert.equal(model.sections(NOW).conversation.new, false, "a reply seen as it arrives is not new");
});

test("a new reply marks the conversation row while the Board row is selected (T427)", () => {
  const { needs, model } = inbox();
  needs.update([]);
  model.boardRead();
  model.select("board");
  model.reply("T12 moved to review.", false);
  assert.equal(model.sections(NOW).conversation.new, true);
});

test("a quiet turn does not mark the conversation new", () => {
  const { needs, model } = inbox();
  needs.update([question(1, "2026-12-15 07:00")]);
  model.boardRead();
  model.reply("T350 moved on to QA by itself.", true);
  assert.equal(model.sections(NOW).conversation.new, false);
});

test("a question card links to its worker's screen", () => {
  const { needs, model } = inbox();
  needs.update([question(1, "2026-12-15 07:00", "T422")]);
  model.boardRead();
  model.workersRead([worker("S9", "T422")]);
  assert.equal(model.workerFor("card:Q1"), "worker:S9");
  model.workersRead([worker("S9", "T7")]);
  assert.equal(model.workerFor("card:Q1"), null);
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

test("with the list hidden, a new card is still noticed", () => {
  const { needs, model } = inbox();
  needs.update([]);
  model.boardRead();
  model.hideList();
  assert.equal(model.sections(NOW).waiting, 0);
  needs.update([question(1, "2026-12-15 07:00")]);
  model.boardRead();
  needs.addPermission(permission);
  model.changed();
  assert.equal(model.sections(NOW).waiting, 2);
  assert.equal(model.listHidden, true);
  assert.equal(model.selected, "conversation");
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
  model.boardRead();
  const row = model.sections(NOW).board;
  assert.deepEqual([row.key, row.title, row.meta], ["board", "Board", ["6 in progress"]]);
  model.select("board");
  assert.equal(model.selected, "board");
});

test("with nothing in progress the Board row says so (T427 Q2a)", () => {
  const { board, model } = inbox();
  board.update(stages({ Backlog: 4, Done: 9 }));
  model.boardRead();
  assert.deepEqual(model.sections(NOW).board.meta, ["Nothing in progress"]);
});

test("the Board row's count follows the board (T427)", () => {
  const { board, model } = inbox();
  board.update(stages({ Planning: 2, Building: 3, Reviewing: 1 }));
  model.boardRead();
  board.update(stages({ Planning: 2, Building: 3, Verifying: 1, Reviewing: 1 }));
  model.boardRead();
  assert.deepEqual(model.sections(NOW).board.meta, ["7 in progress"]);
});

// T427 Story 2: a task's detail from its card.
test("an open question in a task's detail selects its card, from Needs you or Later (T427 Q4b)", () => {
  const { needs, board, model } = inbox();
  needs.update([question(7, "2026-12-15 07:00", "T12"), question(8, "2026-12-15 07:10", "T12")]);
  needs.putOff("Q8");
  board.update(stages({ Building: 1 }).map((c) => c.name === "Building" ? { ...c, cards: [{ ...task(12), title: "Widget" }] } : c));
  model.boardRead();
  model.select("board");
  board.open("T12");
  model.selectCard("Q7");
  assert.equal(model.selected, "card:Q7");
  model.select("board");
  board.open("T12");
  model.selectCard("Q8");
  assert.equal(model.selected, "card:Q8");
  assert.deepEqual(needs.later, [], "Q8 left Later, as clicking its Later row does");
});

test("back to the columns from a task's detail, by Back or the Board row (T427 Q4b)", () => {
  const { board, model } = inbox();
  board.update(stages({ Building: 6 }));
  model.boardRead();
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
  model.boardRead();
  model.select("board");
  board.open("T1");
  board.update(stages({}));
  model.boardRead();
  assert.equal(board.task, null);
  assert.equal(model.selected, "board");
});

// T434 Story 1: a count of what waits on the user replaces the Needs you section; a click asks for the next item.
test("the count reads 'N need you', and nothing at 0", () => {
  assert.equal(needsLabel(3), "3 need you");
  assert.equal(needsLabel(1), "1 needs you");
  assert.equal(needsLabel(0), null);
});

test("clicking the count asks the coordinator for the next item", () => {
  assert.equal(NEXT_ITEM, "Bring me the next thing that needs me, from the app.");
});
