// T453: the app chimes and notifies when something new needs the user.
import { test } from "node:test";
import assert from "node:assert/strict";
import { NeedsModel } from "../src/renderer/needs.ts";
import { arrivalWords, notifyArrivals, type ArrivalNotice } from "../src/main/notification.ts";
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

// Story 1: the main process's notification
function fakes(minimised = false) {
  const shown: ArrivalNotice[] = [];
  const clicks: (() => void)[] = [];
  const window = { calls: [] as string[], isMinimized: () => minimised,
    restore() { this.calls.push("restore"); }, show() { this.calls.push("show"); }, focus() { this.calls.push("focus"); } };
  const deps = {
    notice(options: ArrivalNotice) { shown.push(options); return { on(_: "click", run: () => void) { clicks.push(run); }, show() {} }; },
    window: () => window,
  };
  return { shown, clicks, window, deps };
}

test("the words: Herdwright needs you, with the count (1.6)", () => {
  assert.deepEqual(arrivalWords(1), { title: "Herdwright needs you", body: "1 new item" });
  assert.deepEqual(arrivalWords(3), { title: "Herdwright needs you", body: "3 new items" });
});

test("three arrivals are one notification with the Glass chime (1.7)", () => {
  const f = fakes();
  notifyArrivals(3, f.deps);
  assert.deepEqual(f.shown, [{ title: "Herdwright needs you", body: "3 new items", sound: "Glass", silent: false }]);
});

test("a click brings the window to the front and nothing else (1.8)", () => {
  for (const [minimised, calls] of [[false, ["show", "focus"]], [true, ["restore", "show", "focus"]]] as const) {
    const f = fakes(minimised);
    notifyArrivals(1, f.deps);
    f.clicks.forEach((run) => run());
    assert.deepEqual(f.window.calls, calls);
  }
});

test("only a positive whole count notifies (1.9)", () => {
  const f = fakes();
  for (const count of [0, -1, 1.5, "2", null, undefined, NaN]) notifyArrivals(count, f.deps);
  assert.deepEqual(f.shown, []);
});
