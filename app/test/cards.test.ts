// Story 1: answer what needs me on its card.
import { test } from "node:test";
import assert from "node:assert/strict";
import { LATER_KEY, NeedsModel, age, type Store } from "../src/renderer/needs.ts";
import { Coordinator } from "../src/main/coordinator/coordinator.ts";
import type { NeedsItem } from "../src/shared/types.ts";
import { FakeDriver } from "./fakes.ts";
import { answerMessage } from "../src/shared/messages.ts";

const question = (n: number, since = "2026-12-15 09:00", task = "T1"): NeedsItem =>
  ({ task, kind: "question", text: `Q${n} (Engineering): which base branch?`, url: null, since });
const plan: NeedsItem = { task: "T2", kind: "plan awaiting approval", text: "Board shows token caps", url: null, since: "2026-12-15 08:00" };
const pr: NeedsItem = { task: "T3", kind: "ready for review", text: "Fix the flaky test", url: "https://github.com/o/r/pull/3", since: "2026-12-15 07:00" };
const waiting: NeedsItem = { task: "T4", kind: "waiting on you", text: "Pick a name", url: null, since: "2026-12-15 06:00" };

class MemoryStore implements Store {
  values = new Map<string, string>();
  getItem(key: string) { return this.values.get(key) ?? null; }
  setItem(key: string, value: string) { this.values.set(key, value); }
}

const keyOf = (model: NeedsModel, text: string) => model.open.concat(model.later).find((c) => c.text.startsWith(text))!.key;

test("an open question is a card with its task, text and age, oldest card first", () => {
  const model = new NeedsModel(new MemoryStore());
  model.update([question(2, "2026-12-15 10:00"), question(1, "2026-12-15 09:00")]);
  assert.deepEqual(model.open.map((c) => [c.task, c.text]), [
    ["T1", "Q1 (Engineering): which base branch?"], ["T1", "Q2 (Engineering): which base branch?"]]);
  assert.equal(age(model.open[0].since, new Date(2026, 11, 15, 9, 12)), "12 min ago");
  assert.equal(age("2026-12-15 07:00", new Date(2026, 11, 15, 9, 12)), "2 h ago");
  assert.equal(age("2026-12-15 09:12", new Date(2026, 11, 15, 9, 12, 30)), "just now");
});

test("a card answer is sent to the coordinator in the fixed form and the card shows sent", () => {
  const model = new NeedsModel(new MemoryStore());
  model.update([question(1)]);
  const key = keyOf(model, "Q1");
  assert.deepEqual(model.answer(key, "  main, as always  "), { send: "Answer to Q1, from its card, relay verbatim: main, as always" });
  assert.equal(model.open[0].sent, true);
});

test("a sent card leaves when the board drops it and reopens with the last reply when it does not", () => {
  const model = new NeedsModel(new MemoryStore());
  model.update([question(1), question(2)]);
  model.answer(keyOf(model, "Q1"), "main");
  model.answer(keyOf(model, "Q2"), "dev");
  model.update([question(2)]);
  assert.deepEqual(model.open.map((c) => c.text.slice(0, 2)), ["Q2"]);
  model.turnEnded("Which Q2 did you mean?");
  assert.equal(model.open[0].sent, false);
  assert.equal(model.open[0].reply, "Which Q2 did you mean?");
});

test("an empty answer is not sent", () => {
  const model = new NeedsModel(new MemoryStore());
  model.update([question(1)]);
  for (const blank of ["", "   \n "]) {
    assert.deepEqual(model.answer(keyOf(model, "Q1"), blank), { problem: "Write an answer first." });
  }
  assert.equal(model.open[0].sent, false);
});

test("approve sends the fixed approval message", () => {
  const model = new NeedsModel(new MemoryStore());
  model.update([plan]);
  assert.deepEqual(model.actions(model.open[0].key), ["Approve", "Later"]);
  assert.equal(model.approve(model.open[0].key), "Approve T2's plan (bin/hw plan approve), from its card.");
});

test("a PR card opens its link and sends nothing", () => {
  const model = new NeedsModel(new MemoryStore());
  model.update([pr, waiting]);
  const [prCard, waitingCard] = [model.open[1], model.open[0]];
  assert.equal(model.link(prCard.key), "https://github.com/o/r/pull/3");
  assert.deepEqual(model.actions(prCard.key), ["Open PR", "Later"]);
  assert.deepEqual(model.actions(waitingCard.key), ["Later"]);
  assert.equal(prCard.sent, false);
});

test("a chat message is sent while cards are open and leaves them open", async () => {
  const model = new NeedsModel(new MemoryStore());
  model.update([question(1), plan]);
  const driver = new FakeDriver();
  const coordinator = new Coordinator(driver, () => {});
  await coordinator.start();
  driver.endTurn();
  const before = JSON.stringify(model.open);
  await coordinator.send("what is T5 doing?");
  assert.equal(driver.sent.at(-1), "what is T5 doing?");
  assert.equal(JSON.stringify(model.open), before);
});

test("Later moves the card to the pile, counts it and sends nothing", () => {
  const model = new NeedsModel(new MemoryStore());
  model.update([question(1), plan, pr, waiting]);
  for (const text of ["Q1", "Board", "Fix", "Pick"]) {
    assert.ok(model.actions(keyOf(model, text)).includes("Later"), text);
  }
  model.putOff(keyOf(model, "Q1"));
  assert.equal(model.open.some((c) => c.text.startsWith("Q1")), false);
  assert.deepEqual(model.later.map((c) => c.text.slice(0, 2)), ["Q1"]);
  assert.equal(model.open[0].sent || model.later[0].sent, false);
});

test("a chat message leaves the Later pile as it is", async () => {
  const model = new NeedsModel(new MemoryStore());
  model.update([question(1)]);
  model.putOff(keyOf(model, "Q1"));
  const driver = new FakeDriver();
  const coordinator = new Coordinator(driver, () => {});
  await coordinator.start();
  driver.endTurn();
  await coordinator.send("hello");
  assert.equal(driver.sent.at(-1), "hello");
  assert.deepEqual(model.later.map((c) => c.text.slice(0, 2)), ["Q1"]);
});

test("a polled item already in the pile stays there", () => {
  const model = new NeedsModel(new MemoryStore());
  model.update([question(1), question(2)]);
  model.putOff(keyOf(model, "Q1"));
  model.update([question(1), question(2)]);
  assert.deepEqual(model.later.map((c) => c.text.slice(0, 2)), ["Q1"]);
  assert.deepEqual(model.open.map((c) => c.text.slice(0, 2)), ["Q2"]);
});

test("opening a card from the pile returns it to the open cards", () => {
  const model = new NeedsModel(new MemoryStore());
  model.update([question(1, "2026-12-15 09:00"), question(2, "2026-12-15 10:00")]);
  model.putOff(keyOf(model, "Q1"));
  model.reopen(keyOf(model, "Q1"));
  assert.deepEqual(model.open.map((c) => c.text.slice(0, 2)), ["Q1", "Q2"]);
  assert.equal(model.later.length, 0);
});

test("a pile card whose item is gone leaves the pile", () => {
  const model = new NeedsModel(new MemoryStore());
  model.update([question(1)]);
  model.putOff(keyOf(model, "Q1"));
  model.update([]);
  assert.equal(model.later.length, 0);
  model.update([question(1)]);
  assert.deepEqual(model.open.map((c) => c.text.slice(0, 2)), ["Q1"]);
  assert.equal(model.later.length, 0);
});

test("the pile is restored from storage after a restart", () => {
  const store = new MemoryStore();
  const first = new NeedsModel(store);
  first.update([question(1), question(2), plan]);
  first.putOff(keyOf(first, "Q1"));
  first.putOff(keyOf(first, "Board"));
  const again = new NeedsModel(store);
  again.update([question(1), question(2), plan]);
  assert.deepEqual(again.later.map((c) => c.text.slice(0, 5)), ["Board", "Q1 (E"]);
  assert.deepEqual(again.open.map((c) => c.text.slice(0, 2)), ["Q2"]);
});

test("a stored key whose item the board no longer lists is dropped at start", () => {
  const store = new MemoryStore();
  const first = new NeedsModel(store);
  first.update([question(1), question(2)]);
  first.putOff(keyOf(first, "Q1"));
  first.putOff(keyOf(first, "Q2"));
  const again = new NeedsModel(store);
  again.update([question(2)]);
  assert.deepEqual(again.later.map((c) => c.text.slice(0, 2)), ["Q2"]);
  assert.equal(again.open.length, 0);
  assert.deepEqual(JSON.parse(store.getItem(LATER_KEY)!), [keyOf(again, "Q2")]);
});

test("Later works when storage throws", () => {
  const broken: Store = { getItem() { throw new Error("denied"); }, setItem() { throw new Error("denied"); } };
  const model = new NeedsModel(broken);
  model.update([question(1)]);
  model.putOff(keyOf(model, "Q1"));
  assert.deepEqual(model.later.map((c) => c.text.slice(0, 2)), ["Q1"]);
  assert.equal(model.open.length, 0);
});

test("a question's card is keyed by its number and others by task and kind", () => {
  const model = new NeedsModel(new MemoryStore());
  model.update([question(7, "2026-12-15 09:00", "T9"), plan]);
  assert.deepEqual(model.open.map((c) => c.key), ["T2 plan awaiting approval", "Q7"]);
});

test("a card's buttons follow its state: none once sent, no Open PR without a link", () => {
  const model = new NeedsModel(new MemoryStore());
  const unlinked: NeedsItem = { ...pr, task: "T5", url: null };
  model.update([question(1), unlinked]);
  assert.deepEqual(model.actions("Q1"), ["Send", "Later"]);
  model.answer("Q1", "main");
  assert.deepEqual(model.actions("Q1"), []);
  assert.deepEqual(model.actions(keyOf(model, unlinked.text)), ["Later"]);
});

test("the pane is empty only when nothing is open, put off or asking", () => {
  const model = new NeedsModel(new MemoryStore());
  assert.equal(model.empty, true);
  model.update([question(1)]);
  assert.equal(model.empty, false);
  model.putOff("Q1");
  assert.equal(model.empty, false, "a card in Later is not 'nothing needs you'");
});

// T423: a worker's question with options, as the board gives them (plan, "The board item").
const withOptions = (): NeedsItem => ({
  ...question(5), text: "Q5 Engineering: Which cache?",
  options: [{ label: "Redis", why: "already deployed", recommended: true }, { label: "Memcached", why: "lighter", recommended: false }],
});

test("choosing a card's option sends the same answer as typing it", () => {
  const model = new NeedsModel(new MemoryStore());
  model.update([withOptions()]);
  const chosen = model.open[0].options![0].label;
  assert.deepEqual(model.answer("Q5", chosen), { send: answerMessage("Q5", "Redis") });
  assert.equal(model.open[0].sent, true);
});

test("a card with options still takes an own answer", () => {
  const model = new NeedsModel(new MemoryStore());
  model.update([withOptions()]);
  assert.deepEqual(model.answer("Q5", "  Neither: use the CDN  "), { send: answerMessage("Q5", "Neither: use the CDN") });
});

test("a sent card with options offers nothing more", () => {
  const model = new NeedsModel(new MemoryStore());
  model.update([withOptions()]);
  model.answer("Q5", "Redis");
  model.update([withOptions()]);
  assert.deepEqual(model.actions("Q5"), []);
});

// Review S1575 nit: a send that fails leaves the card as it was, its actions back.
test("a card whose message was not sent takes its actions back", () => {
  const model = new NeedsModel(new MemoryStore());
  model.update([question(1), plan]);
  const key = keyOf(model, "Q1");
  model.answer(key, "main");
  model.notSent(key);
  assert.deepEqual(model.actions(key), ["Send", "Later"]);
  const planKey = keyOf(model, "Board shows");
  model.approve(planKey);
  model.notSent(planKey);
  assert.deepEqual(model.actions(planKey), ["Approve", "Later"]);
});
