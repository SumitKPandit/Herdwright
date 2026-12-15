// Story 1: an inbox of what needs me. The list's sections and what is selected, without the DOM.
import { test } from "node:test";
import assert from "node:assert/strict";
import { InboxModel, LIST_HIDDEN_KEY, EarlyEvents, notSentNotice, waitingHeading } from "../src/renderer/inbox.ts";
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
  return { needs, model: new InboxModel(needs, store, "Zed") };
}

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
