// Addendum 1, R4: the main view opens even when bin/hw fails, and says what failed in the command's own words.
import { test } from "node:test";
import assert from "node:assert/strict";
import { openMainView } from "../src/main/main-view.ts";

const failing = (stderr: string) => Object.assign(new Error("Command failed: bin/hw"), { stderr: `${stderr}\n` });

test("the main view names the assistant and starts the coordinator on the runtime bin/hw names", async () => {
  const started: string[] = [];
  const hw = async (command: string) => (command === "name" ? "Juniper" : "claude");
  const view = await openMainView(hw, async (runtime) => void started.push(runtime));
  assert.deepEqual(view, { view: "main", assistant: "Juniper", problem: null, stopped: false });
  assert.deepEqual(started, ["claude"]);
});

test("a failing bin/hw name still opens the main view, with the command's words", async () => {
  const hw = async (command: string) => {
    if (command === "name") throw failing("hw: no profile at /x/profile");
    return "claude";
  };
  const view = await openMainView(hw, async () => {});
  assert.equal(view.assistant, "Herdwright");
  assert.equal(view.problem, "bin/hw name failed: hw: no profile at /x/profile");
});

test("a failing bin/hw runtime is carried in the view, so the window shows it once it listens", async () => {
  const started: string[] = [];
  const hw = async (command: string) => {
    if (command === "runtime") throw failing("hw: settings.json is not JSON");
    return "Juniper";
  };
  const view = await openMainView(hw, async (runtime) => void started.push(runtime));
  assert.deepEqual(started, []);
  assert.deepEqual(view, { view: "main", assistant: "Juniper", problem: "bin/hw runtime failed: hw: settings.json is not JSON", stopped: true });
});

test("when both fail, the view carries both failures", async () => {
  const hw = async (command: string) => { throw failing(`hw: ${command} broke`); };
  const view = await openMainView(hw, async () => {});
  assert.deepEqual(view, { view: "main", assistant: "Herdwright", problem: "bin/hw name failed: hw: name broke\nbin/hw runtime failed: hw: runtime broke", stopped: true });
});
