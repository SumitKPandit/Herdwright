// T509: the Board's task detail pins one step to one teammate and takes the pin back only by running `bin/hw team pin` or
// `unpin`, one command per change, and reads the pins from `bin/hw team pins --json`. Every rule (who may take a step)
// stays in bin/ and comes back in the command's own words. bin/hw is faked by its output, as it prints it.
import { test } from "node:test";
import assert from "node:assert/strict";
import { changePin, readPins } from "../src/main/pin-change.ts";
import type { SetupDeps, RunResult } from "../src/main/setup.ts";
import type { PinChange } from "../src/shared/types.ts";

const FOLDER = "/Users/someone/herdwright";
const HW = `${FOLDER}/bin/hw`;

/** Deps whose `run` answers every command with `answer`, recording each call. */
function deps(answer: RunResult) {
  const calls: { command: string; args: string[]; cwd?: string }[] = [];
  const d: SetupDeps = {
    home: "/Users/someone",
    exists: () => false,
    readText: () => null,
    remembered: { get: () => null, set: () => {} },
    run: async (command, args, options) => {
      calls.push({ command, args, cwd: options.cwd });
      return answer;
    },
  };
  return { d, calls };
}
const said = (output: string): RunResult => ({ code: 0, output });
const refused = (output: string): RunResult => ({ code: 1, output });

test("a pin is one team pin command, answered with its sentence", async () => {
  const run = deps(said("T9 review: pinned to ben\n"));
  assert.deepEqual(await changePin(FOLDER, { action: "pin", task: "T9", hat: "review", slug: "ben" }, run.d), { done: "T9 review: pinned to ben" });
  assert.deepEqual(run.calls, [{ command: HW, args: ["team", "pin", "T9", "review", "ben"], cwd: FOLDER }]);
});

test("an unpin is one team unpin command", async () => {
  const run = deps(said("T9 review: no longer pinned\n"));
  assert.deepEqual(await changePin(FOLDER, { action: "unpin", task: "T9", hat: "review" }, run.d), { done: "T9 review: no longer pinned" });
  assert.deepEqual(run.calls, [{ command: HW, args: ["team", "unpin", "T9", "review"], cwd: FOLDER }]);
});

test("a refusal is the command's sentence, less the hw: it starts with", async () => {
  const run = deps(refused("hw: refused: Ben built T9: nobody reviews their own build\n"));
  assert.deepEqual(await changePin(FOLDER, { action: "pin", task: "T9", hat: "review", slug: "ben" }, run.d), {
    problem: "refused: Ben built T9: nobody reviews their own build",
  });
  const silent = deps(refused(""));
  assert.match(JSON.stringify(await changePin(FOLDER, { action: "unpin", task: "T9", hat: "review" }, silent.d)), /could not be run/);
});

test("a value that is not a task, a hat or a handle runs nothing", async () => {
  const run = deps(said("ok\n"));
  const bad = [
    { action: "pin", task: "9; rm", hat: "review", slug: "ben" },
    { action: "pin", task: "9", hat: "review", slug: "ben" },
    { action: "pin", task: "T9", hat: "--all", slug: "ben" },
    { action: "pin", task: "T9", hat: "re view", slug: "ben" },
    { action: "pin", task: "T9", hat: "review", slug: "-" },
    { action: "pin", task: "T9", hat: "review", slug: "b en" },
    { action: "pin", task: "T9", hat: "review" },
    { action: "unpin", task: "T9" },
    { action: "dance", task: "T9", hat: "review" },
    null,
  ] as unknown as PinChange[];
  for (const change of bad)
    assert.deepEqual(await changePin(FOLDER, change, run.d), { problem: "That is not a change the page can make." }, JSON.stringify(change));
  assert.deepEqual(run.calls, []);
});

test("the pins are read with one team pins --json command", async () => {
  const pins = [{ task: "T9", hat: "review", teammate: "ben", outcome: "wait", reason: "pinned to Ben, who is busy" }];
  const run = deps(said(JSON.stringify({ pins }) + "\n"));
  assert.deepEqual(await readPins(FOLDER, run.d), { pins });
  assert.deepEqual(run.calls, [{ command: HW, args: ["team", "pins", "--json"], cwd: FOLDER }]);
  assert.deepEqual(await readPins(FOLDER, deps(refused("hw: no profile\n")).d), { problem: "no profile" });
});
