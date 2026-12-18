// Story 2: quitting with workers running asks first; Quit anyway ends the coordinator and nothing else.
import { test } from "node:test";
import assert from "node:assert/strict";
import { confirmQuit, quitQuestion, type QuitQuestion } from "../src/main/quit.ts";

function quitting(running: number, pressed: "Stay" | "Quit anyway" | null) {
  const asked: QuitQuestion[] = [];
  let stopped = 0;
  const result = confirmQuit({
    runningWorkers: async () => running,
    ask: async (question) => {
      asked.push(question);
      return question.buttons.indexOf(pressed!);
    },
    stopCoordinator: async () => {
      stopped++;
    },
  });
  return { result, asked, stopped: () => stopped };
}

test("with workers running quit asks with their count, and Stay changes nothing", async () => {
  const run = quitting(2, "Stay");
  assert.equal(await run.result, false);
  assert.equal(run.stopped(), 0);
  assert.deepEqual(run.asked, [quitQuestion(2)]);
  assert.deepEqual(quitQuestion(2), {
    message: "2 workers are still running.",
    detail: "They continue unwatched: no one answers their questions or starts review until you reopen Herdwright.",
    buttons: ["Stay", "Quit anyway"],
    defaultId: 0,
    cancelId: 0,
  });
  assert.equal(quitQuestion(1)!.message, "1 worker is still running.");
});

test("Quit anyway stops the coordinator and nothing else", async () => {
  const run = quitting(1, "Quit anyway");
  assert.equal(await run.result, true);
  assert.equal(run.stopped(), 1);
});

test("with no worker quit asks nothing", async () => {
  const run = quitting(0, null);
  assert.equal(await run.result, true);
  assert.deepEqual(run.asked, []);
  assert.equal(run.stopped(), 1);
  assert.equal(quitQuestion(0), null);
});
