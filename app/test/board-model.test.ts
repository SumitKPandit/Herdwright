// T427: the board in the window and a task's detail, without the DOM (src/renderer/board.ts). The board's reading
// from the main process is tested in board.test.ts.
import { test } from "node:test";
import assert from "node:assert/strict";
import type { BoardColumn } from "../src/renderer/activity.ts";
import { BoardModel } from "../src/renderer/board.ts";
import { NeedsModel } from "../src/renderer/needs.ts";
import type { NeedsItem, Worker } from "../src/shared/types.ts";

const card = (n: number, title = `Task ${n}`, extra = {}) =>
  ({ task: `T${n}`, title, ticket: null, marks: [], running: false, tokens: null, not_counted: null, ...extra });
const column = (name: string, cards: ReturnType<typeof card>[], more = 0): BoardColumn => ({ name, finished: name === "Done", more, cards });
const worker = (session: string, task: string, hat: string, state = "running"): Worker => ({ session, task, title: "Widget", hat, state });
const question = (n: number, task: string): NeedsItem => ({ task, kind: "question", text: `Q${n} (Engineering): which branch?`, url: null, since: "2026-12-15 07:00" });

const BOARD = [
  column("Backlog", [card(30)]),
  column("Building", [card(12, "Widget", { running: true }), card(13), card(14), card(15), card(16), card(17)]),
  column("Reviewing", []),
  column("Done", [card(9, "Landing page"), card(8)], 3),
];

function cardsOf(needs: NeedsModel) {
  return [...needs.open, ...needs.later];
}

test("a stage shows five cards, then +N more, which opens to Show fewer", () => {
  const board = new BoardModel();
  board.update(BOARD);
  const building = board.stage(board.stages[1]);
  assert.deepEqual([building.cards.length, building.button, building.older], [5, "+1 more", null]);
  board.toggle("Building");
  assert.deepEqual([board.stage(board.stages[1]).cards.length, board.stage(board.stages[1]).button], [6, "Show fewer"]);
  const done = board.stage(board.stages[3]);
  assert.deepEqual([done.cards.length, done.button, done.older], [2, null, "+3 older"]);
  assert.deepEqual(board.stage(board.stages[2]).cards, []);
});

test("a card opens its task's detail: stage, sessions, questions, the first session's screen", () => {
  const board = new BoardModel();
  const needs = new NeedsModel(null);
  needs.update([question(7, "T12"), question(5, "T30")]);
  board.update(BOARD);
  board.open("T12");
  const detail = board.detail([worker("S40", "T12", "build"), worker("S50", "T30", "plan")], cardsOf(needs));
  assert.ok(detail);
  assert.deepEqual([detail.task, detail.title, detail.stage], ["T12", "Widget", "Building"]);
  assert.deepEqual(detail.sessions.map((s) => s.session), ["S40"]);
  assert.equal(detail.shown?.session, "S40");
  assert.deepEqual(detail.questions.map((q) => q.key), ["Q7"]);
});

test("with several sessions the first one's screen shows, then the one clicked (Q4b)", () => {
  const board = new BoardModel();
  board.update(BOARD);
  board.open("T12");
  const workers = [worker("S40", "T12", "review"), worker("S41", "T12", "qa", "waiting_user")];
  assert.deepEqual(board.detail(workers, [])?.sessions.map((s) => s.session), ["S40", "S41"]);
  assert.equal(board.detail(workers, [])?.shown?.session, "S40");
  board.showSession("S41");
  assert.equal(board.detail(workers, [])?.shown?.session, "S41");
});

test("a task with no running session shows its stage and no screen (Q4a)", () => {
  const board = new BoardModel();
  board.update(BOARD);
  board.open("T9");
  const detail = board.detail([worker("S40", "T12", "build")], []);
  assert.deepEqual([detail?.stage, detail?.sessions, detail?.shown], ["Done", [], null]);
});

test("the detail stays current: stage, questions and sessions follow the polls", () => {
  const board = new BoardModel();
  const needs = new NeedsModel(null);
  needs.update([question(7, "T12")]);
  board.update(BOARD);
  board.open("T12");
  assert.equal(board.detail([worker("S40", "T12", "build")], cardsOf(needs))?.shown?.session, "S40");
  board.update([column("Building", []), column("Reviewing", [card(12, "Widget")])]);
  needs.update([]);
  const detail = board.detail([], cardsOf(needs));
  assert.deepEqual([detail?.stage, detail?.questions, detail?.sessions, detail?.shown], ["Reviewing", [], [], null]);
});

test("the in-progress count takes Planning, Building, Verifying and Reviewing (Q2a)", () => {
  const board = new BoardModel();
  board.update([column("Backlog", [card(1)]), column("Planning", [card(2)]), column("Building", [card(3)]),
    column("Verifying", [card(4)]), column("Reviewing", [card(5)]), column("Done", [card(6)], 4)]);
  assert.equal(board.inProgress(), 4);
});
