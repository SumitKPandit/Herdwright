// T453: the app chimes, bounces its Dock icon and badges it when something new needs the user.
import { test } from "node:test";
import assert from "node:assert/strict";
import { InboxModel } from "../src/renderer/inbox.ts";
import { BoardModel } from "../src/renderer/board.ts";
import { announceArrivals, showWaiting } from "../src/main/arrival.ts";
import type { NeedsItem } from "../src/shared/types.ts";

const item = (task: string, kind: string, text = "words"): NeedsItem => ({ task, kind, text, url: null, since: "2026-12-16 09:00" });
const question = item("T1", "question", "Q1 (Engineering): which base branch?");
const plan = item("T2", "plan awaiting approval");
const waiting = item("T4", "waiting on you");
const review = item("T3", "ready for review");

// Story 1: a board read's arrivals, counted by the list's model (T434 moved them off the Needs you section)
const read = (model: InboxModel, items: NeedsItem[]) => model.boardRead(items.length, items);
const fresh = () => new InboxModel(null, new BoardModel());

test("a new item on a later read is one arrival (1.1)", () => {
  const model = fresh();
  read(model, [question]);
  assert.equal(read(model, [question, plan]), 1);
});

test("each of the board's four kinds counts; a question once its hold ends (1.2, T476)", () => {
  const model = fresh();
  model.boardRead(0, [], 0);
  assert.equal(model.boardRead(4, [question, waiting, plan, review], 0), 3);
  assert.equal(model.boardRead(4, [question, waiting, plan, review], 2 * 60_000), 1);
});

test("a plan, a waiting task and a review chime on the read they appear in (T476)", () => {
  const model = fresh();
  read(model, []);
  assert.equal(read(model, [waiting, plan, review]), 3);
});

test("items already waiting at the first read do not count (1.3)", () => {
  assert.equal(read(fresh(), [question, plan, waiting]), 0);
});

test("an item seen before does not count again (1.4)", () => {
  const model = fresh();
  read(model, [question, plan]);
  assert.equal(read(model, [question, plan]), 0);
});

test("an item that left and comes back is an arrival (1.5)", () => {
  const model = fresh();
  read(model, [waiting]);
  read(model, []);
  assert.equal(read(model, [waiting]), 1);
});

test("the badge counts every item waiting, permissions too, and drops as they are answered (Q1367)", () => {
  const model = fresh();
  model.boardRead(3, [question, plan, waiting]);
  model.permissionsOpen(1);
  assert.equal(model.waiting, 4);
  model.permissionsOpen(0);
  model.boardRead(1, [question]);
  assert.equal(model.waiting, 1);
});

// Story 1: the main process (Q1364: the Glass chime, a Dock bounce and a badge; no banner)
function fakes() {
  const calls: string[] = [];
  return { calls, deps: { chime: () => calls.push("chime"), bounce: () => calls.push("bounce"), badge: (n: number) => calls.push(`badge ${n}`) } };
}

test("three arrivals are one chime and one bounce (Q1318)", () => {
  const f = fakes();
  announceArrivals(3, f.deps);
  assert.deepEqual(f.calls, ["chime", "bounce"]);
});

test("only a positive whole count of arrivals chimes", () => {
  const f = fakes();
  for (const count of [0, -1, 1.5, "2", null, undefined, NaN]) announceArrivals(count, f.deps);
  assert.deepEqual(f.calls, []);
});

test("the badge shows the waiting count and clears at none", () => {
  const f = fakes();
  for (const count of [3, 0, -1, 1.5, "2", null]) showWaiting(count, f.deps);
  assert.deepEqual(f.calls, ["badge 3", "badge 0"]);
});

// T476: a new worker question is held 2 minutes (D1, Q1430): Zed answers his own within it, so only the user's chime
const MINUTE = 60_000;
const question2 = item("T5", "question", "Q2 (Engineering): which port?");
const readAt = (model: InboxModel, items: NeedsItem[], minutes: number) => model.boardRead(items.length, items, minutes * MINUTE);

test("a question answered within the hold never chimes (T476 1.1)", () => {
  const model = fresh();
  readAt(model, [], 0);
  assert.equal(readAt(model, [question], 0), 0);
  assert.equal(readAt(model, [], 1), 0);
  assert.equal(readAt(model, [], 3), 0);
});

test("a question still open when the hold ends chimes once (T476 1.2)", () => {
  const model = fresh();
  readAt(model, [], 0);
  assert.equal(readAt(model, [question], 0), 0);
  assert.equal(readAt(model, [question], 1.9), 0);
  assert.equal(readAt(model, [question], 2), 1);
  assert.equal(readAt(model, [question], 2.1), 0);
});

test("questions held together are one chime when the hold ends (T476 1.3)", () => {
  const model = fresh();
  readAt(model, [], 0);
  readAt(model, [question, question2], 0);
  assert.equal(readAt(model, [question, question2], 2), 2, "one read's arrivals: announceArrivals makes them one chime (Q1318)");
});

test("of two held questions, the one answered is left out of the chime (T476 1.4)", () => {
  const model = fresh();
  readAt(model, [], 0);
  readAt(model, [question, question2], 0);
  readAt(model, [question2], 1);
  assert.equal(readAt(model, [question2], 2), 1);
});

test("the badge leaves a held question out until the hold ends (T476 2.2)", () => {
  const model = fresh();
  readAt(model, [], 0);
  model.permissionsOpen(1);
  readAt(model, [question], 0);
  assert.equal(model.waiting, 1);
  readAt(model, [question], 2);
  assert.equal(model.waiting, 2);
});
