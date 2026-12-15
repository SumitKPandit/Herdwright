// Addendum 1, R4: the main view opens even when bin/hw fails, and says what failed in the command's own words.
import { test } from "node:test";
import assert from "node:assert/strict";
import { openMainView } from "../src/main/main-view.ts";
import type { CoordinatorEvent } from "../src/shared/types.ts";
import { settle } from "./fakes.ts";

const failing = (stderr: string) => Object.assign(new Error("Command failed: bin/hw"), { stderr: `${stderr}\n` });

test("the main view names the assistant and starts the coordinator on the runtime bin/hw names", async () => {
  const started: string[] = [];
  const hw = async (command: string) => (command === "name" ? "Juniper" : "claude");
  const view = await openMainView(hw, async (runtime) => void started.push(runtime), () => {});
  await settle();
  assert.deepEqual(view, { view: "main", assistant: "Juniper", problem: null });
  assert.deepEqual(started, ["claude"]);
});

test("a failing bin/hw name still opens the main view, with the command's words", async () => {
  const hw = async (command: string) => {
    if (command === "name") throw failing("hw: no profile at /x/profile");
    return "claude";
  };
  const view = await openMainView(hw, async () => {}, () => {});
  assert.equal(view.assistant, "Herdwright");
  assert.equal(view.problem, "bin/hw name failed: hw: no profile at /x/profile");
});

test("a failing bin/hw runtime is told to the window and the coordinator shows stopped", async () => {
  const events: CoordinatorEvent[] = [];
  const started: string[] = [];
  const hw = async (command: string) => {
    if (command === "runtime") throw failing("hw: settings.json is not JSON");
    return "Juniper";
  };
  await openMainView(hw, async (runtime) => void started.push(runtime), (e) => events.push(e));
  await settle();
  assert.deepEqual(started, []);
  assert.deepEqual(events, [
    { type: "notice", text: "bin/hw runtime failed: hw: settings.json is not JSON", takeOver: false },
    { type: "state", state: "ended" },
  ]);
});
