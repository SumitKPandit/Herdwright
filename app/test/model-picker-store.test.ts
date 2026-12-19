// T455 Story 3: a pick is saved for the coordinator's next start through bin/hw configure, as setup stores its model.
import { test } from "node:test";
import assert from "node:assert/strict";
import { saveAssistantChoice, type RunResult, type SetupDeps } from "../src/main/setup.ts";

const FOLDER = "/Users/someone/herdwright";

function runs(answer: RunResult) {
  const calls: { command: string; args: string[]; cwd?: string }[] = [];
  const d = {
    run: async (command: string, args: string[], options: { cwd?: string }) => {
      calls.push({ command, args, cwd: options.cwd });
      return answer;
    },
  } as unknown as SetupDeps;
  return { calls, d };
}

test("a pick is saved for the coordinator only", async () => {
  const run = runs({ code: 0, output: "" });
  assert.equal(await saveAssistantChoice(FOLDER, "claude-b", "high", run.d), null);
  assert.deepEqual(run.calls, [
    { command: `${FOLDER}/bin/hw`, args: ["configure", "--step", "coordinator", "--model", "claude-b", "--effort", "high"], cwd: FOLDER },
  ]);
});

test("a model without effort keeps the saved effort (Q1323)", async () => {
  const run = runs({ code: 0, output: "" });
  await saveAssistantChoice(FOLDER, "claude-b", undefined, run.d);
  assert.deepEqual(run.calls[0].args, ["configure", "--step", "coordinator", "--model", "claude-b"]);
});

test("a failed save gives bin/hw's own words", async () => {
  const run = runs({ code: 2, output: "hw: no profile\n" });
  assert.equal(await saveAssistantChoice(FOLDER, "claude-b", "high", run.d), "hw: no profile");
});
