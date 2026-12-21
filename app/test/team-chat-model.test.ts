// T501: the Team chat page without the DOM: one channel with a post per task, its reply count, and the thread of the post
// whose replies were clicked, shown on the right. The user (2026-12-21): "zed post something like we have a new task and
// the name and id of task and then other members post reply to it and it shows like 12 replies and on clicking on the
// replies, we see the thread on the right side."
import { test } from "node:test";
import assert from "node:assert/strict";
import { TeamChatModel, messageShown, postShown, timeText } from "../src/renderer/team-chat-model.ts";
import type { TeamChatMessage, TeamChatPost } from "../src/shared/types.ts";

const NOW = new Date(2026, 11, 21, 15, 0, 0); // 2026-12-21 15:00, local time
const post = (n: number, replies: number, last: string | null = null): TeamChatPost => ({
  id: n * 100,
  reply_to: null,
  speaker: "coordinator",
  name: "Zed",
  colour: null,
  text: `T${n} · Task ${n}`,
  at: "2026-12-21 09:30:00",
  task: `T${n}`,
  replies,
  last_reply: last,
});
const reply = (id: number, speaker: string, name: string, colour: string | null, text: string): TeamChatMessage => ({
  id,
  reply_to: 100,
  speaker,
  name,
  colour,
  text,
  at: "2026-12-21 10:05:00",
});

test("a post is its picture, name, text, time and reply count and carries no label", () => {
  assert.deepEqual(postShown(post(1, 12, "2026-12-21 11:00:00"), NOW), {
    key: "T1",
    face: { name: "Zed", colour: null, face: null, face_image: null },
    name: "Zed",
    text: "T1 · Task 1",
    time: "09:30",
    replies: "12 replies",
  });
});

test("the reply count reads 12 replies, 1 reply, none", () => {
  assert.deepEqual(
    [12, 1, 0].map((n) => postShown(post(1, n), NOW).replies),
    ["12 replies", "1 reply", null],
  );
});

test("a time is the clock for today and the date for an older day", () => {
  assert.deepEqual([timeText("2026-12-21 09:05:59", NOW), timeText("2026-12-19 23:10:00", NOW)], ["09:05", "2026-12-19"]);
});

test("Zed's replies have the shape of a teammate's", () => {
  const zed = messageShown(reply(1, "coordinator", "Zed", null, "Merged story/x into main."), NOW);
  const maya = messageShown(reply(2, "maya", "Maya", "teal", "Starting on the guard."), NOW);
  assert.deepEqual(Object.keys(zed), Object.keys(maya));
  assert.deepEqual(maya, {
    key: "2",
    face: { name: "Maya", colour: "teal", face: null, face_image: null },
    name: "Maya",
    text: "Starting on the guard.",
    time: "10:05",
  });
});

test("a click on the replies opens that task's thread, another replaces it, closing hides it", () => {
  const model = new TeamChatModel();
  model.shown(true);
  assert.equal(model.openTask, null);
  model.open("T1");
  assert.equal(model.openTask, "T1");
  assert.deepEqual(model.reads(), ["/chat.json", "/chat/T1.json"]);
  model.open("T2");
  assert.deepEqual(model.reads(), ["/chat.json", "/chat/T2.json"]);
  model.close();
  assert.equal(model.openTask, null);
  assert.deepEqual(model.reads(), ["/chat.json"]);
});

test("the channel's three states", () => {
  const model = new TeamChatModel();
  assert.equal(model.state, "reading");
  model.channelRead([]);
  assert.equal(model.state, "empty");
  model.channelRead([post(1, 2)]);
  assert.equal(model.state, "ready");
  model.failed("connection refused");
  assert.deepEqual([model.state, model.problem], ["cannot-read", "connection refused"]);
  model.channelRead([post(1, 2)]);
  assert.deepEqual([model.state, model.problem], ["ready", null], "a read that answers clears the problem");
});

test("nothing is read while the page is not shown", () => {
  const model = new TeamChatModel();
  assert.deepEqual(model.reads(), []);
  model.open("T1");
  assert.deepEqual(model.reads(), [], "an open thread is not read while the page is away");
  model.shown(true);
  assert.deepEqual(model.reads(), ["/chat.json", "/chat/T1.json"]);
  model.shown(false);
  assert.deepEqual(model.reads(), []);
});

test("the open thread stays open when the page is left and comes back (a stand-in, D1)", () => {
  const model = new TeamChatModel();
  model.shown(true);
  model.open("T3");
  model.shown(false);
  model.shown(true);
  assert.equal(model.openTask, "T3");
});
