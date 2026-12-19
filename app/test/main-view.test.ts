// Addendum 1, R4: the main view opens even when bin/hw fails, and says what failed in the command's own words.
import { test } from "node:test";
import assert from "node:assert/strict";
import { CoordinatorStart, openMainView } from "../src/main/main-view.ts";
import type { CoordinatorEvent } from "../src/shared/types.ts";

/** A start that only notes the runtime it was asked for: nothing started yet, nothing ended. */
const starts = (begin: (runtime: string) => void = () => {}) => ({
  begin: async (runtime: string) => begin(runtime),
  ready: false,
  ended: false,
  problem: null,
});

const failing = (stderr: string) => Object.assign(new Error("Command failed: bin/hw"), { stderr: `${stderr}\n` });

test("the main view names the assistant and starts the coordinator on the runtime bin/hw names", async () => {
  const started: string[] = [];
  const hw = async (command: string) => (command === "name" ? "Juniper" : "claude");
  const view = await openMainView(
    hw,
    starts((runtime) => void started.push(runtime)),
  );
  assert.deepEqual(view, { view: "main", assistant: "Juniper", problem: null, stopped: false, ready: false });
  assert.deepEqual(started, ["claude"]);
});

test("the coordinator starts with the size bin/hw says its conversation is compacted at (T448)", async () => {
  const asked: string[] = [];
  const started: [string, number][] = [];
  const begin = async (runtime: string, compactAt: number) => void started.push([runtime, compactAt]);
  const hw = async (command: string) => {
    asked.push(command);
    return { name: "Juniper", runtime: "opencode", "compaction-level": "100000" }[command]!;
  };
  const view = await openMainView(hw, { begin, ready: false, ended: false, problem: null });
  assert.deepEqual(started, [["opencode", 100000]]);
  assert.ok(asked.includes("compaction-level"));
  assert.equal(view.problem, null);
});

test("a failing bin/hw compaction-level is shown and the coordinator starts without compaction", async () => {
  const started: [string, number][] = [];
  const begin = async (runtime: string, compactAt: number) => void started.push([runtime, compactAt]);
  const hw = async (command: string) => {
    if (command === "compaction-level") throw failing("hw: settings.json is not JSON");
    return command === "name" ? "Juniper" : "claude";
  };
  const view = await openMainView(hw, { begin, ready: false, ended: false, problem: null });
  assert.deepEqual(started, [["claude", 0]]);
  assert.deepEqual([view.problem, view.stopped], ["bin/hw compaction-level failed: hw: settings.json is not JSON", false]);
});

test("a failing bin/hw name still opens the main view, with the command's words", async () => {
  const hw = async (command: string) => {
    if (command === "name") throw failing("hw: no profile at /x/profile");
    return "claude";
  };
  const view = await openMainView(hw, starts());
  assert.equal(view.assistant, "Herdwright");
  assert.equal(view.problem, "bin/hw name failed: hw: no profile at /x/profile");
});

test("a failing bin/hw runtime is carried in the view, so the window shows it once it listens", async () => {
  const started: string[] = [];
  const hw = async (command: string) => {
    if (command === "runtime") throw failing("hw: settings.json is not JSON");
    return "Juniper";
  };
  const view = await openMainView(
    hw,
    starts((runtime) => void started.push(runtime)),
  );
  assert.deepEqual(started, []);
  assert.deepEqual(view, { view: "main", assistant: "Juniper", problem: "bin/hw runtime failed: hw: settings.json is not JSON", stopped: true, ready: false });
});

test("when both fail, the view carries both failures", async () => {
  const hw = async (command: string) => {
    throw failing(`hw: ${command} broke`);
  };
  const view = await openMainView(hw, starts());
  assert.deepEqual(view, {
    view: "main",
    assistant: "Herdwright",
    problem: "bin/hw name failed: hw: name broke\nbin/hw runtime failed: hw: runtime broke\nbin/hw runner start failed: hw: runner broke",
    stopped: true,
    ready: false,
  });
});

// T441 Story 1: the main view starts the runner's server (bin/hw runner start) before the coordinator.
const exited = (code: number, stderr: string) => Object.assign(failing(stderr), { code });

test("the main view starts the runner's server, on Claude Code and on OpenCode", async () => {
  for (const runtime of ["claude", "opencode"]) {
    const asked: string[] = [];
    const started: string[] = [];
    const hw = async (...args: string[]) => {
      asked.push(args.join(" "));
      return args[0] === "name" ? "Juniper" : args[0] === "runtime" ? runtime : "the runner's server already runs";
    };
    const view = await openMainView(
      hw,
      starts((chosen) => void started.push(chosen)),
    );
    assert.ok(asked.includes("runner start"), `asked: ${asked.join(", ")}`);
    assert.deepEqual(started, [runtime]);
    assert.deepEqual(view, { view: "main", assistant: "Juniper", problem: null, stopped: false, ready: false });
  }
});

test("a runner's server that does not start is said in the view, and the coordinator still starts", async () => {
  const started: string[] = [];
  const hw = async (...args: string[]) => {
    if (args[0] === "runner") throw exited(1, "hw: the runner's server did not come up: error: no socket");
    return args[0] === "name" ? "Juniper" : "claude";
  };
  const view = await openMainView(
    hw,
    starts((runtime) => void started.push(runtime)),
  );
  assert.deepEqual(started, ["claude"]);
  assert.deepEqual(view, {
    view: "main",
    assistant: "Juniper",
    problem: "bin/hw runner start failed: hw: the runner's server did not come up: error: no socket",
    stopped: false,
    ready: false,
  });
});

test("without herdr the window opens setup, not the main view", async () => {
  const started: string[] = [];
  const hw = async (...args: string[]) => {
    if (args[0] === "runner") throw exited(3, "hw: herdr is not installed");
    return args[0] === "name" ? "Juniper" : "claude";
  };
  const view = await openMainView(
    hw,
    starts((runtime) => void started.push(runtime)),
  );
  assert.deepEqual(view, { view: "setup" });
  assert.deepEqual(started, []);
});

// T436: the one coordinator the app runs, and how far its start got, for a window that reloads or tries again.
/** Coordinators that start at once; each tells the window what the test makes it say. */
function coordinators() {
  const made: { runtime: string; say: (event: CoordinatorEvent) => void }[] = [];
  const told: CoordinatorEvent[] = [];
  const start = new CoordinatorStart(
    (runtime, tell) => {
      made.push({ runtime, say: tell });
      return { start: async () => {} };
    },
    (event) => told.push(event),
  );
  return { start, made, told };
}
const idle: CoordinatorEvent = { type: "state", state: "idle" };
const ended: CoordinatorEvent = { type: "state", state: "ended" };

test("a reloaded window starts no second coordinator and opens on the conversation once the assistant is ready", async () => {
  const { start, made, told } = coordinators();
  const hw = async (command: string) => (command === "name" ? "Juniper" : "claude");
  assert.equal((await openMainView(hw, start)).ready, false);
  made[0].say({ type: "state", state: "working" });
  assert.equal((await openMainView(hw, start)).ready, false); // reloaded while getting ready: the start screen again
  made[0].say(idle);
  made[0].say({ type: "state", state: "working" }); // a later turn: still ready
  const view = await openMainView(hw, start);
  assert.deepEqual(view, { view: "main", assistant: "Juniper", problem: null, stopped: false, ready: true });
  assert.equal(made.length, 1);
  assert.equal(told.length, 3); // every event still reaches the window
});

test("a window reloaded after a permission was asked while getting ready opens on the conversation (Q1267)", async () => {
  const { start, made } = coordinators();
  const hw = async (command: string) => (command === "name" ? "Juniper" : "claude");
  await openMainView(hw, start);
  made[0].say({ type: "permission", request: { id: "p", tool: "Bash", input: "ls" } });
  assert.equal((await openMainView(hw, start)).ready, true);
});

test("a window reloaded after a failed start gets the failure in its own words", async () => {
  const { start, made } = coordinators();
  const hw = async (command: string) => (command === "name" ? "Juniper" : "claude");
  await openMainView(hw, start);
  made[0].say({ type: "notice", text: "spawn claude ENOENT", takeOver: false });
  made[0].say(ended);
  assert.deepEqual(await openMainView(hw, start), { view: "main", assistant: "Juniper", problem: "spawn claude ENOENT", stopped: true, ready: false });
  assert.equal(made.length, 1);
});

test("Try again replaces an ended coordinator, on the runtime bin/hw names now", async () => {
  const { start, made } = coordinators();
  let runtime = "claude";
  const hw = async (command: string) => (command === "name" ? "Juniper" : runtime);
  await openMainView(hw, start);
  made[0].say({ type: "notice", text: "spawn claude ENOENT", takeOver: false });
  made[0].say(ended);
  runtime = "opencode"; // the setting was fixed meanwhile
  const view = await start.again(hw);
  assert.deepEqual(view, { view: "main", assistant: "Juniper", problem: null, stopped: false, ready: false });
  assert.deepEqual(
    made.map((m) => m.runtime),
    ["claude", "opencode"],
  );
  made[0].say(idle); // the replaced one is no longer heard
  assert.equal(start.ready, false);
});

test("Try again while one is already starting starts no second coordinator", async () => {
  const { start, made } = coordinators();
  const hw = async (command: string) => (command === "name" ? "Juniper" : "claude");
  await openMainView(hw, start);
  made[0].say(ended);
  await Promise.all([start.again(hw), start.again(hw)]);
  await start.again(hw);
  assert.equal(made.length, 2);
});

test("Try again after bin/hw runtime failed reads the runtime again", async () => {
  const { start, made } = coordinators();
  let broken = true;
  const hw = async (command: string) => {
    if (command === "runtime" && broken) throw failing("hw: settings.json is not JSON");
    return command === "name" ? "Juniper" : "claude";
  };
  assert.equal((await openMainView(hw, start)).stopped, true);
  broken = false;
  assert.equal((await start.again(hw)).stopped, false);
  assert.deepEqual(
    made.map((m) => m.runtime),
    ["claude"],
  );
});
