// T436: the start screen's rule without the DOM: when the assistant is ready, what the "what I'm doing" line says,
// when getting ready is late and when it failed (plan, "The start screen's words").
import { test } from "node:test";
import assert from "node:assert/strict";
import { LATE_AFTER_MS, StartScreen } from "../src/renderer/start-screen.ts";
import type { CoordinatorEvent } from "../src/shared/types.ts";

const state = (s: "starting" | "working" | "idle" | "ended"): CoordinatorEvent => ({ type: "state", state: s });
const tool = (name: string): CoordinatorEvent => ({ type: "step", step: { kind: "tool", tool: name, detail: "x" } });
const turn: CoordinatorEvent = { type: "turn", wake: false };
const reply: CoordinatorEvent = { type: "reply", text: "Good morning." };
const notice = (text: string): CoordinatorEvent => ({ type: "notice", text, takeOver: false });

/** A start screen whose 90 seconds pass when the test says so. */
function screen() {
  const timers: { run: () => void; ms: number }[] = [];
  let drawn = 0;
  const start = new StartScreen(
    () => drawn++,
    (run, ms) => void timers.push({ run, ms }),
  );
  return {
    start,
    timers,
    drawn: () => drawn,
    after: (...events: CoordinatorEvent[]) => {
      events.forEach((e) => start.take(e));
      return start;
    },
  };
}

test("the line says what the assistant is doing, one fixed phrase per stage", () => {
  const rows: [CoordinatorEvent[], string][] = [
    [[], "Starting up…"],
    [[state("starting")], "Starting up…"],
    [[state("starting"), state("working"), turn], "Starting up…"],
    [[state("starting"), { type: "start-up-check" }], "Checking what's in progress…"],
    [[turn, tool("Read")], "Reading my notes…"],
    [[turn, tool("Grep")], "Reading my notes…"],
    [[turn, tool("Glob")], "Reading my notes…"],
    [[turn, tool("Bash")], "Checking what's in progress…"],
    [[turn, tool("Agent")], "Checking what's in progress…"],
    [[turn, tool("WebFetch")], "Checking what's in progress…"],
    [[turn, tool("Read"), { type: "step", step: { kind: "thinking" } }], "Reading my notes…"], // not a tool: the line stays
    [[turn, tool("Bash"), reply], "Almost ready…"],
    [[turn, tool("Read"), tool("Bash")], "Checking what's in progress…"], // the next stage replaces the line
  ];
  for (const [events, words] of rows) assert.equal(screen().after(...events).doing, words, JSON.stringify(events));
});

test("ready turns true at the end of the first turn and never turns back", () => {
  const { start, after } = screen();
  for (const event of [state("starting"), state("working"), turn, tool("Bash"), reply, notice("a notice")]) {
    after(event);
    assert.equal(start.ready, false, JSON.stringify(event));
  }
  after(state("idle"));
  assert.equal(start.ready, true);
  after(state("working"), { type: "turn", wake: true }, { type: "permission", request: { id: "p", tool: "Bash", input: "ls" } }, state("ended"));
  assert.equal(start.ready, true);
  assert.equal(start.failed, false);
});

test("a permission asked while getting ready opens the conversation, so the user can answer it (Q1267)", () => {
  const { start, after } = screen();
  after(state("starting"), state("working"), turn, tool("Bash"), { type: "permission", request: { id: "p", tool: "Bash", input: "ls" } });
  assert.equal(start.ready, true);
});

test("the screen is drawn again after each event until it is ready", () => {
  const { drawn, after } = screen();
  after(state("starting"), turn);
  assert.equal(drawn(), 2);
});

test("getting ready is late only after 90 seconds", () => {
  const { start, timers } = screen();
  assert.equal(LATE_AFTER_MS, 90_000);
  assert.deepEqual(
    timers.map((t) => t.ms),
    [LATE_AFTER_MS],
  );
  assert.equal(start.late, false);
  timers[0].run();
  assert.equal(start.late, true);
  start.take(tool("Bash"));
  assert.equal(start.doing, "Checking what's in progress…"); // the line keeps updating
  assert.equal(start.late, true);
});

test("an assistant that is ready before the time is never late", () => {
  const { start, timers, after } = screen();
  after(state("starting"), turn, reply, state("idle"));
  timers[0].run();
  assert.equal(start.late, false);
});

test("a coordinator that ends before its first answer has failed, in its own words", () => {
  const { start, timers, after } = screen();
  timers[0].run();
  after(state("starting"), notice("spawn claude ENOENT"), state("ended"));
  assert.equal(start.failed, true);
  assert.equal(start.problem, "spawn claude ENOENT");
  assert.equal(start.ready, false);
  assert.equal(start.late, false); // the failure replaces the "taking longer" line
});

test("a failure the view carries (bin/hw runtime) fails the start too", () => {
  const { start } = screen();
  start.fail("bin/hw runtime failed: hw: settings.json is not JSON");
  assert.equal(start.failed, true);
  assert.equal(start.problem, "bin/hw runtime failed: hw: settings.json is not JSON");
});
