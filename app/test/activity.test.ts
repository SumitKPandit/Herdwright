// Story 3: quiet activity instead of noise. Wake turns go to a log folded into one line; the board's finished tasks
// become one line each in the chat.
import { test } from "node:test";
import assert from "node:assert/strict";
import { ActivityModel, type BoardColumn } from "../src/renderer/activity.ts";

const at = (h: number, m: number) => new Date(2026, 11, 16, h, m);
const board = (...done: [string, string][]): BoardColumn[] => [
  { name: "Building", finished: false, cards: [{ task: "T9", title: "Still going" }] },
  { name: "Done", finished: true, cards: done.map(([task, title]) => ({ task, title })) },
];

test("a wake turn goes to the log, whatever it says", () => {
  const model = new ActivityModel();
  model.turnStarted(true, at(13, 58));
  const group = model.reply("The plan for T267 is ready. It needs your approval.");
  assert.ok(group, "the reply goes to the log, not the chat");
  assert.deepEqual(group.entries.map((e) => [e.text, e.time.getTime()]), [["The plan for T267 is ready. It needs your approval.", at(13, 58).getTime()]]);
  model.reply("Second part of the same turn.");
  assert.equal(group.entries.length, 1, "one entry per turn");
  assert.match(group.entries[0].text, /Second part/);
});

test("a turn the user started stays in the chat", () => {
  const model = new ActivityModel();
  model.turnStarted(false, at(14, 0));
  assert.equal(model.reply("Here is the answer."), null);
  assert.equal(model.groups.length, 0);
});

test("a task newly done on the board is one line in the chat", () => {
  const model = new ActivityModel();
  assert.deepEqual(model.done(board(["T300", "Old work"])), [], "tasks already done when the window opened add no line");
  assert.deepEqual(model.done(board(["T325", "Role analysis"], ["T300", "Old work"])), ["T325 is done: Role analysis"]);
  assert.deepEqual(model.done(board(["T325", "Role analysis"], ["T300", "Old work"])), [], "once");
});

test("a new needs-you item adds no chat line", () => {
  const model = new ActivityModel();
  model.done(board());
  model.turnStarted(true, at(14, 10));
  assert.ok(model.reply("T422 asks which base branch to use."));
  assert.deepEqual(model.done(board()), [], "a needs-you item is a row in the list, not a chat line");
});

test("several entries fold into one line", () => {
  const model = new ActivityModel();
  const times = [at(13, 58), at(14, 2), at(14, 26), at(14, 27), at(14, 41)];
  let group = null;
  for (const [i, time] of times.entries()) {
    model.turnStarted(true, time);
    group = model.reply(`update ${i + 1}`);
  }
  assert.equal(model.groups.length, 1);
  assert.deepEqual(model.fold(group!), { label: "While you were away", count: "5 updates", from: "13:58", to: "14:41" });
  assert.deepEqual(group!.entries.map((e) => e.text), ["update 1", "update 2", "update 3", "update 4", "update 5"]);
});

test("the line resets when the user writes", () => {
  const model = new ActivityModel();
  model.turnStarted(true, at(13, 58));
  const first = model.reply("one")!;
  model.userSent();
  model.turnStarted(true, at(15, 0));
  const second = model.reply("two")!;
  assert.notEqual(second, first);
  assert.deepEqual(model.fold(second), { label: "While you were away", count: "1 update", from: "15:00", to: "15:00" });
  assert.equal(first.entries.length, 1, "the earlier line stays as it was");
});
