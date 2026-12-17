// T453: the app chimes, bounces its Dock icon and badges it when something new needs the user.
import { test } from "node:test";
import assert from "node:assert/strict";
import { NeedsModel } from "../src/renderer/needs.ts";
import { announceArrivals, showWaiting } from "../src/main/arrival.ts";
import type { NeedsItem } from "../src/shared/types.ts";

const item = (task: string, kind: string, text = "words"): NeedsItem => ({ task, kind, text, url: null, since: "2026-12-16 09:00" });
const question = item("T1", "question", "Q1 (Engineering): which base branch?");
const plan = item("T2", "plan awaiting approval");
const waiting = item("T4", "waiting on you");
const review = item("T3", "ready for review");

// Story 1: a board read's arrivals
test("a new item on a later read is one arrival (1.1)", () => {
  const needs = new NeedsModel(null);
  needs.update([question]);
  assert.equal(needs.update([question, plan]), 1);
});

test("each of the board's four kinds counts (1.2)", () => {
  const needs = new NeedsModel(null);
  needs.update([]);
  assert.equal(needs.update([question, waiting, plan, review]), 4);
});

test("items already waiting at the first read do not count (1.3)", () => {
  assert.equal(new NeedsModel(null).update([question, plan, waiting]), 0);
});

test("an item seen before does not count again, in Later or not (1.4)", () => {
  const needs = new NeedsModel(null);
  needs.update([question, plan]);
  needs.putOff("T2 plan awaiting approval");
  assert.equal(needs.update([question, plan]), 0);
});

test("an item that left and comes back is an arrival (1.5)", () => {
  const needs = new NeedsModel(null);
  needs.update([waiting]);
  needs.update([]);
  assert.equal(needs.update([waiting]), 1);
});

test("the badge counts every item waiting, permissions too, and drops as they are answered (Q1367)", () => {
  const needs = new NeedsModel(null);
  needs.update([question, plan, waiting]);
  needs.putOff("T2 plan awaiting approval");
  needs.addPermission({ id: "p1", tool: "Bash", input: "ls" });
  assert.equal(needs.waiting, 4);
  needs.closePermission("p1");
  needs.update([question]);
  assert.equal(needs.waiting, 1);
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
