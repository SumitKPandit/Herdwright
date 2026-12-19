// Story 2: talk to the coordinator in the app, on either runtime.
import { test } from "node:test";
import assert from "node:assert/strict";
import { Coordinator, driverFor } from "../src/main/coordinator/coordinator.ts";
import { ClaudeCodeDriver } from "../src/main/coordinator/claude-code.ts";
import { OpenCodeDriver } from "../src/main/coordinator/opencode.ts";
import { OPENING, TAKE_OVER } from "../src/shared/messages.ts";
import type { CoordinatorEvent } from "../src/shared/types.ts";
import { FakeDriver, FakeOpenCodeServer, fakeQuery, fakeServe, sdk, settle, turnEnds, until } from "./fakes.ts";

const HOME = "/Users/someone/herdwright";

/** The coordinator on a fake runtime, with what it told the window. */
async function onClaudeCode(options: { compactAt?: number } = {}) {
  const fake = fakeQuery();
  const events: CoordinatorEvent[] = [];
  const coordinator = new Coordinator(new ClaudeCodeDriver({ home: HOME, query: fake.query }), (e) => events.push(e), options.compactAt);
  await coordinator.start();
  await until(() => fake.inputs.length === 1, "the opening message");
  const runtime = {
    sent: () => fake.inputs,
    turn: async (...texts: string[]) => {
      fake.push(sdk.init(), sdk.thinking(), ...texts.map(sdk.text));
      await until(() => events.filter((e) => e.type === "reply").length >= texts.length, "the replies");
    },
    end: async () => {
      const ends = turnEnds(events);
      fake.push(sdk.result());
      await until(() => turnEnds(events) > ends, "the turn's end");
    },
  };
  return { coordinator, events, fake, runtime };
}

async function onOpenCode(t: { after(fn: () => unknown): void }, before: (server: FakeOpenCodeServer) => void = () => {}, compactAt = 0) {
  const server = new FakeOpenCodeServer();
  before(server);
  const url = await server.listen();
  t.after(() => server.close());
  const { password, session } = server;
  const serve = fakeServe({ line: { url, password, session } });
  const events: CoordinatorEvent[] = [];
  const coordinator = new Coordinator(new OpenCodeDriver({ home: HOME, spawn: serve.spawn as never }), (e) => events.push(e), compactAt);
  t.after(() => coordinator.stop());
  await coordinator.start();
  await until(() => server.subscribed && server.prompts.length === 1, "the opening message");
  const runtime = {
    sent: () => server.prompts.map((p) => p.text),
    turn: async (...texts: string[]) => {
      const replies = events.filter((e) => e.type === "reply").length;
      server.started();
      for (const text of texts) server.text(text);
      await until(() => events.filter((e) => e.type === "reply").length >= replies + texts.length, "the replies");
    },
    end: async () => {
      const ends = turnEnds(events);
      server.succeeded();
      await until(() => turnEnds(events) > ends, "the turn's end");
    },
  };
  return { coordinator, events, server, serve, runtime };
}

const turns = (events: CoordinatorEvent[]) => events.filter((e) => e.type === "turn").map((e) => (e as { wake: boolean }).wake);

test("the runtime picks the driver", () => {
  assert.ok(driverFor("claude", HOME) instanceof ClaudeCodeDriver);
  assert.ok(driverFor("opencode", HOME) instanceof OpenCodeDriver);
});

test("the Claude Code session starts in Herdwright's home with all three setting sources and the opening message once", async () => {
  const { fake, runtime } = await onClaudeCode();
  assert.equal(fake.calls, 1);
  assert.equal(fake.options!.cwd, HOME);
  assert.deepEqual(fake.options!.settingSources, ["user", "project", "local"]);
  assert.equal((fake.options!.env as Record<string, string>).HW_DESKTOP_APP, "1");
  assert.equal(typeof fake.options!.canUseTool, "function");
  await runtime.turn("Two things need you.");
  await runtime.end();
  assert.deepEqual(fake.inputs, [OPENING]);
  fake.end();
});

test("the OpenCode coordinator is opened with coordinator --serve and gets the opening message once", async (t) => {
  const { server, serve, runtime } = await onOpenCode(t);
  assert.deepEqual(serve.calls, [{ command: `${HOME}/bin/hw`, args: ["coordinator", "--serve"], cwd: HOME }]);
  await runtime.turn("Two things need you.");
  await runtime.end();
  assert.deepEqual(server.prompts, [{ text: OPENING, delivery: "queue" }]);
  assert.equal(server.unauthorised, 0);
});

test("a turn the app did not start is shown as a wake, on Claude Code", async () => {
  const { events, fake, runtime } = await onClaudeCode();
  await runtime.turn("Two things need you.");
  await runtime.end();
  await runtime.turn("S9 finished step 2.");
  await runtime.end();
  assert.deepEqual(turns(events), [false, true]);
  assert.deepEqual(fake.inputs, [OPENING]);
  fake.end();
});

test("a turn the app did not start is shown as a wake, on OpenCode, and other sessions are ignored", async (t) => {
  const { events, server, runtime } = await onOpenCode(t);
  await runtime.turn("Two things need you.");
  await runtime.end();
  server.started("ses_other");
  server.text("not ours", "ses_other");
  await runtime.turn("S9 finished step 2.");
  await runtime.end();
  assert.deepEqual(turns(events), [false, true]);
  assert.equal(
    events.some((e) => e.type === "reply" && e.text === "not ours"),
    false,
  );
});

for (const [name, open] of [
  ["Claude Code", onClaudeCode],
  ["OpenCode", onOpenCode],
] as const) {
  // T464 D2, D3, D4: the assistant gets the text and a line per file; the window gets the files apart from the text
  test(`a message with files reaches the assistant with their paths, on ${name}`, async (t) => {
    const { coordinator, events, runtime } = await open(t as never);
    await runtime.turn("Hello.");
    await runtime.end();
    const files = [
      { path: "/Users/me/My Shots/a.png", name: "a.png", kind: "image" as const, thumbnail: "data:image/png;base64,AA" },
      { path: "/Users/me/notes", name: "notes", kind: "folder" as const },
    ];
    await coordinator.send("look", files);
    await until(() => runtime.sent().length === 2, "the message");
    assert.equal(runtime.sent()[1], "look\n\nAttached: /Users/me/My Shots/a.png\nAttached: /Users/me/notes");
    assert.deepEqual(
      events.findLast((e) => e.type === "user"),
      { type: "user", id: 1, text: "look", files, queued: false },
    );
  });

  test(`a message sent mid-turn is queued and delivered once, on ${name}`, async (t) => {
    const { coordinator, events, runtime, ...rest } = await open(t as never);
    await runtime.turn("Working on it.");
    await coordinator.send("and T5?");
    assert.deepEqual(runtime.sent(), [OPENING]);
    assert.deepEqual(
      events.filter((e) => e.type === "user"),
      [{ type: "user", id: 1, text: "and T5?", files: [], queued: true }],
    );
    await runtime.end();
    await until(() => runtime.sent().length === 2, "the queued message");
    assert.deepEqual(runtime.sent(), [OPENING, "and T5?"]);
    assert.ok(events.some((e) => e.type === "delivered" && e.id === 1));
    await runtime.turn("T5 is in review.");
    await runtime.end();
    assert.deepEqual(runtime.sent(), [OPENING, "and T5?"]);
    assert.deepEqual(turns(events), [false, false]);
    if ("fake" in rest) rest.fake.end();
  });
}

test("the read-only digest is shown with the take-over offer, on Claude Code", async () => {
  const { coordinator, events, fake } = await onClaudeCode();
  const digest =
    "NOT THE ACTIVE HERDWRIGHT: the lock is held by another live session. Read-only: no watcher, " +
    "no prompting workers, no commits. Ask the user: stay read-only or `bin/hw start --take-over`.";
  fake.push(sdk.hook("SessionStart", `Herdwright session start: …\n${digest}\n`));
  await until(() => events.some((e) => e.type === "notice"), "the notice");
  const notice = events.find((e) => e.type === "notice")!;
  assert.deepEqual(notice, { type: "notice", text: digest, takeOver: true });
  fake.push(sdk.init(), sdk.result());
  await until(() => events.some((e) => e.type === "state" && e.state === "idle"), "the turn's end");
  await coordinator.send(TAKE_OVER);
  assert.deepEqual(fake.inputs, [OPENING, TAKE_OVER]);
  fake.end();
});

// T436: Claude Code runs the start-up hooks before the opening turn; the start screen names the check while they run.
test("the start-up check is told to the window when the SessionStart hooks start, on Claude Code", async () => {
  const { events, fake } = await onClaudeCode();
  const digest = "NOT THE ACTIVE HERDWRIGHT: the lock is held by another live session.";
  fake.push(sdk.hookStarted("SessionStart"), sdk.hookStarted("Stop"), sdk.hook("SessionStart", `${digest}\n`), sdk.init(), sdk.result());
  await until(() => events.some((e) => e.type === "state" && e.state === "idle"), "the turn's end");
  assert.equal(events.filter((e) => e.type === "start-up-check").length, 1);
  assert.deepEqual(
    events.find((e) => e.type === "notice"),
    { type: "notice", text: digest, takeOver: true },
  );
  fake.end();
});

test("an active session's start shows no notice, on Claude Code", async () => {
  const { events, fake } = await onClaudeCode();
  fake.push(sdk.hook("SessionStart", "Herdwright session start: …\nboard: http://127.0.0.1:8378/\n"), sdk.init(), sdk.result());
  await until(() => events.some((e) => e.type === "state" && e.state === "idle"), "the turn's end");
  assert.equal(
    events.some((e) => e.type === "notice"),
    false,
  );
  fake.end();
});

test("a second OpenCode coordinator is refused and nothing is started", async () => {
  const refusal = "a coordinator is already open (session ses_first, server pid 77, started earlier): close it first.";
  const serve = fakeServe({ refuse: refusal });
  const events: CoordinatorEvent[] = [];
  const coordinator = new Coordinator(new OpenCodeDriver({ home: HOME, spawn: serve.spawn as never }), (e) => events.push(e));
  await coordinator.start();
  assert.deepEqual(
    events.filter((e) => e.type === "notice"),
    [{ type: "notice", text: `hw: ${refusal}`, takeOver: false }],
  );
  assert.deepEqual(events.at(-1), { type: "state", state: "ended" });
  await coordinator.send("hello");
  assert.equal(
    events.some((e) => e.type === "user"),
    false,
  );
});

/** The coordinator on a FakeDriver, after the opening message's turn. */
async function onFake() {
  const driver = new FakeDriver();
  const events: CoordinatorEvent[] = [];
  const coordinator = new Coordinator(driver, (e) => events.push(e));
  await coordinator.start();
  driver.startTurn();
  driver.endTurn();
  return { driver, events, coordinator };
}

test("a message that does not reach the coordinator is told, and the next one is delivered", async () => {
  const { driver, events, coordinator } = await onFake();
  driver.sendError = "the server answered 500";
  await coordinator.send("first");
  const notice = events.find((e) => e.type === "notice") as { text: string } | undefined;
  assert.match(notice?.text ?? "", /did not reach the coordinator: the server answered 500/);
  assert.deepEqual(events.at(-1), { type: "state", state: "idle" });
  await coordinator.send("hello");
  assert.deepEqual(driver.sent, [OPENING, "hello"]);
  assert.equal((events.findLast((e) => e.type === "user") as { queued: boolean }).queued, false);
});

test("a turn's end delivers a queued message before it reports idle", async () => {
  const { driver, events, coordinator } = await onFake();
  driver.startTurn();
  await coordinator.send("Answer to Q1");
  const from = events.length;
  driver.endTurn();
  await settle();
  assert.deepEqual(driver.sent.at(-1), "Answer to Q1");
  assert.ok(!events.slice(from).some((e) => e.type === "state" && e.state === "idle"), JSON.stringify(events.slice(from)));
});

test("messages queued behind a send that failed are delivered, in order", async () => {
  const { driver, coordinator } = await onFake();
  driver.sendError = "the server answered 500";
  const first = coordinator.send("first");
  await coordinator.send("second");
  await first;
  await settle();
  assert.deepEqual(driver.sent, [OPENING, "second"]);
});

test("a message sent after the coordinator stopped is refused, so the window keeps it", async () => {
  const { driver, events, coordinator } = await onFake();
  driver.emit({ type: "ended", text: "The coordinator stopped." });
  assert.equal(await coordinator.send("hello"), false);
  assert.equal(
    events.some((e) => e.type === "user" && e.text === "hello"),
    false,
  );
});

test("a message the coordinator takes is accepted", async () => {
  const { coordinator } = await onFake();
  assert.equal(await coordinator.send("hello"), true);
});

test("Claude Code ending with an error says so plainly, without its raw stderr", async () => {
  const { events, fake } = await onClaudeCode();
  fake.fail("Claude Code process exited with code 143. stderr: Ignoring 14 permissions.allow entries … /Users/so");
  await until(() => events.some((e) => e.type === "state" && e.state === "ended"), "the end");
  const notice = events.findLast((e) => e.type === "notice") as { text: string };
  assert.equal(notice.text, "The coordinator stopped. Quit and reopen the app to start it again.");
});

// T430: what the coordinator does at each step of a turn reaches the window.
const steps = (events: CoordinatorEvent[]) => events.filter((e) => e.type === "step").map((e) => (e as { step: unknown }).step);

test("the app's Claude Code coordinator starts without the runtime tools it never called", async () => {
  const { fake } = await onClaudeCode();
  assert.deepEqual(fake.options!.disallowedTools, ["Workflow", "ScheduleWakeup", "AskUserQuestion", "ReportFindings", "ShareOnboardingGuide", "ListAgents"]);
  assert.deepEqual(Object.keys(fake.options!).sort(), ["canUseTool", "cwd", "disallowedTools", "env", "hooks", "settingSources"]);
});

test("a tool use, the model being asked and compacting are passed on as steps, on Claude Code", async () => {
  const { events, fake } = await onClaudeCode();
  fake.push(sdk.init(), sdk.status("requesting"), sdk.tool("Bash", { command: "ls" }), sdk.status("compacting"), sdk.status(null), sdk.text("Done."));
  await until(() => events.some((e) => e.type === "reply"), "the reply");
  assert.deepEqual(steps(events), [{ kind: "thinking" }, { kind: "tool", tool: "Bash", detail: "ls" }, { kind: "compacting" }]);
  fake.end();
});

test("a tool use's detail is its file, pattern or description, else its input", async () => {
  const { events, fake } = await onClaudeCode();
  fake.push(
    sdk.init(),
    sdk.tool("Read", { file_path: "/a/b.md" }),
    sdk.tool("Grep", { pattern: "T42[0-9]" }),
    sdk.tool("Agent", { description: "Find the blocker", prompt: "…" }),
    sdk.tool("WebFetch", { url: "https://x.test" }),
    sdk.text("Done."),
  );
  await until(() => events.some((e) => e.type === "reply"), "the reply");
  assert.deepEqual(steps(events), [
    { kind: "tool", tool: "Read", detail: "/a/b.md" },
    { kind: "tool", tool: "Grep", detail: "T42[0-9]" },
    { kind: "tool", tool: "Agent", detail: "Find the blocker" },
    { kind: "tool", tool: "WebFetch", detail: '{"url":"https://x.test"}' },
  ]);
  fake.end();
});

test("a helper's inner steps are not passed on, on Claude Code", async () => {
  const { events, fake } = await onClaudeCode();
  fake.push(sdk.init(), sdk.tool("Bash", { command: "ls" }, "toolu_parent"), sdk.text("Done."));
  await until(() => events.some((e) => e.type === "reply"), "the reply");
  assert.deepEqual(steps(events), []);
  fake.end();
});

test("a wake's steps are passed on too, on Claude Code", async () => {
  const { events, fake, runtime } = await onClaudeCode();
  await runtime.turn("Opening.");
  await runtime.end();
  fake.push(sdk.init(), sdk.tool("Bash", { command: "bin/hw status" }), sdk.text("S9 finished."));
  await until(() => events.filter((e) => e.type === "reply").length === 2, "the wake's reply");
  assert.deepEqual(turns(events), [false, true]);
  assert.deepEqual(steps(events), [{ kind: "tool", tool: "Bash", detail: "bin/hw status" }]);
  fake.end();
});

// D5 = 1: on OpenCode no tool event is read, so the line says only "Working" and the permission words.
test("no step is passed on, on OpenCode", async (t) => {
  const { events, runtime } = await onOpenCode(t);
  await runtime.turn("Done.");
  await runtime.end();
  assert.deepEqual(steps(events), []);
});

test("the app's Stop hook lets every turn end as it would", async () => {
  const { events, fake, runtime } = await onClaudeCode();
  for (const answer of await fake.stop({ effort: { level: "high" } })) assert.deepEqual(answer, { continue: true });
  await runtime.turn("Done.");
  await runtime.end();
  assert.deepEqual(events.filter((e) => e.type === "state").at(-1), { type: "state", state: "idle" }); // a "model" event may follow
  fake.end();
});

test("an OpenCode server that answers 404 to other routes still chats", async (t) => {
  const { events, runtime } = await onOpenCode(t, (server) => (server.otherRoutes = false));
  await runtime.turn("Two things need you.");
  await runtime.end();
  assert.ok(events.some((e) => e.type === "state" && e.state === "idle"));
  assert.equal(
    events.some((e) => e.type === "state" && e.state === "ended"),
    false,
  );
});

// --- the model, effort and context use (T428)

const told = (events: CoordinatorEvent[]) => events.filter((e) => e.type === "model");

/** A turn on Claude Code that ends with these Stop hook input and context use. */
async function turnOnClaudeCode(at: Awaited<ReturnType<typeof onClaudeCode>>, stop: Record<string, unknown>) {
  const before = told(at.events).length;
  await at.runtime.turn("Done.");
  await at.fake.stop(stop);
  await at.runtime.end();
  await until(() => told(at.events).length > before, "the model line");
  return told(at.events).at(-1);
}

test("the model, effort and context use are told after a turn, on Claude Code", async () => {
  const at = await onClaudeCode();
  assert.deepEqual(await turnOnClaudeCode(at, { effort: { level: "high" } }), { type: "model", model: "Fable 5.2", effort: "high", context: 38 });
  assert.deepEqual(at.fake.usageAsked, [{ detail: "summary" }]);
  at.fake.end();
});

test("a wake turn updates the context use, on Claude Code", async () => {
  const at = await onClaudeCode();
  await turnOnClaudeCode(at, { effort: { level: "high" } });
  at.fake.usage = { percentage: 44 };
  assert.equal(((await turnOnClaudeCode(at, { effort: { level: "high" } })) as { context: number }).context, 44);
  assert.deepEqual(turns(at.events), [false, true]);
  at.fake.end();
});

test("what Claude Code does not give is left out", async () => {
  const at = await onClaudeCode();
  at.fake.usage = new Error("not available");
  assert.deepEqual(await turnOnClaudeCode(at, {}), { type: "model", model: "Fable 5.2" });
  assert.ok(at.events.some((e) => e.type === "state" && e.state === "idle"));
  at.fake.end();
});

test("a model with no display name is shown by its id, on Claude Code", async () => {
  const at = await onClaudeCode();
  const before = told(at.events).length;
  at.fake.push(sdk.init("claude-x-9"), sdk.text("Done."), sdk.result());
  await until(() => told(at.events).length > before, "the model line");
  assert.equal((told(at.events).at(-1) as { model: string }).model, "claude-x-9");
  at.fake.end();
});

test("the model and variant are told at start, on OpenCode", async (t) => {
  const { events } = await onOpenCode(t);
  await until(() => told(events).length > 0, "the model line");
  assert.deepEqual(told(events)[0], { type: "model", model: "Claude Haiku 4.5", effort: "high" });
});

test("a step's tokens give the context use, on OpenCode, and other sessions are ignored", async (t) => {
  const { events, server } = await onOpenCode(t);
  await until(() => told(events).length > 0, "the model line");
  server.stepEnded({ input: 1, cache: { read: 190000, write: 0 } }, "ses_other");
  server.stepEnded({ input: 1000, cache: { read: 70000, write: 5000 } });
  await until(() => told(events).some((e) => "context" in e), "the context use");
  assert.deepEqual(
    told(events).filter((e) => "context" in e),
    [{ type: "model", model: "Claude Haiku 4.5", effort: "high", context: 38 }],
  );
});

test("what OpenCode does not give is left out", async (t) => {
  const { events, server, runtime } = await onOpenCode(t, (s) => {
    s.sessionModel = { id: "claude-haiku-4.5", providerID: "github-copilot" };
    s.models = [];
  });
  await until(() => told(events).length > 0, "the model line");
  server.stepEnded({ input: 1000, cache: { read: 70000, write: 5000 } });
  await runtime.turn("Done.");
  await runtime.end();
  await until(() => told(events).length > 1, "the model line after the turn");
  for (const e of told(events)) assert.deepEqual(e, { type: "model", model: "claude-haiku-4.5" });
});

test("the model is read again at each turn's end, on OpenCode", async (t) => {
  const { events, server, runtime } = await onOpenCode(t, (s) =>
    s.models.push({ id: "gpt-5", providerID: "openai", name: "GPT-5", limit: { context: 400000 } }),
  );
  await until(() => told(events).length > 0, "the model line");
  server.sessionModel = { id: "gpt-5", providerID: "openai" };
  await runtime.turn("Done.");
  await runtime.end();
  await until(() => told(events).some((e) => (e as { model?: string }).model === "GPT-5"), "the new model");
});

// --- the model picker (T455)

const A = { value: "claude-a", displayName: "Model A", description: "Deep work", supportsEffort: true, supportedEffortLevels: ["low", "medium", "high"] };
const B = { value: "claude-b", displayName: "Model B", description: "Fast", supportsEffort: false };
const CHOICE_A = { value: "claude-a", name: "Model A", description: "Deep work", efforts: ["low", "medium", "high"] };
const CHOICE_B = { value: "claude-b", name: "Model B", description: "Fast", efforts: [] };
const notices = (events: CoordinatorEvent[]) => events.flatMap((e) => (e.type === "notice" ? [e.text] : []));
const waits = (events: CoordinatorEvent[]) => events.flatMap((e) => (e.type === "model-waiting" ? [e.waiting] : []));

/** The coordinator on a FakeDriver, idle after its opening turn, saving into `saved`. */
async function idleOnFake(save: (model: string, effort?: string) => Promise<string | null> = async () => null) {
  const driver = new FakeDriver();
  const events: CoordinatorEvent[] = [];
  const saved: string[] = [];
  const coordinator = new Coordinator(
    driver,
    (e) => events.push(e),
    0,
    async (model, effort) => {
      saved.push(`${model} ${effort ?? "-"}`);
      driver.log.push(`save ${model} ${effort ?? "-"}`);
      return save(model, effort);
    },
  );
  await coordinator.start();
  driver.startTurn();
  driver.endTurn();
  return { coordinator, driver, events, saved };
}

test("the driver tells the window Claude Code's models and their efforts", async () => {
  const at = await onClaudeCode();
  at.fake.models = [A, B];
  assert.deepEqual(await at.coordinator.choices(), [CHOICE_A, CHOICE_B]);
  at.fake.end();
});

test("a failed model list gives no choices, on Claude Code", async () => {
  const at = await onClaudeCode();
  at.fake.models = new Error("not available");
  assert.deepEqual(await at.coordinator.choices(), []);
  at.fake.end();
});

test("the OpenCode driver gives no choices", async (t) => {
  const { coordinator } = await onOpenCode(t);
  assert.deepEqual(await coordinator.choices(), []);
});

test("a pick reaches the running Claude Code session and the line shows it", async () => {
  const at = await onClaudeCode();
  at.fake.models = [A, B];
  await turnOnClaudeCode(at, { effort: { level: "low" } });
  await at.coordinator.pick(CHOICE_A, "high");
  assert.deepEqual(at.fake.switches, [
    ["setModel", "claude-a"],
    ["applyFlagSettings", { effortLevel: "high" }],
  ]);
  await until(() => (told(at.events).at(-1) as { model?: string }).model === "Model A", "the line after the switch");
  assert.deepEqual(told(at.events).at(-1), { type: "model", model: "Model A", effort: "high", context: 38 });
  await at.coordinator.pick(CHOICE_B);
  assert.deepEqual(at.fake.switches.at(-1), ["setModel", "claude-b"], "a model with no effort sets no effort");
  await until(() => (told(at.events).at(-1) as { model?: string }).model === "Model B", "the line after the second switch");
  assert.deepEqual(told(at.events).at(-1), { type: "model", model: "Model B", context: 38 });
  at.fake.end();
});

test("a failed switch is said, and the line keeps the model that still holds", async () => {
  const at = await onClaudeCode();
  at.fake.models = [A, B];
  await turnOnClaudeCode(at, { effort: { level: "low" } });
  const before = told(at.events).length;
  at.fake.setModelError = new Error("model not available");
  await at.coordinator.pick(CHOICE_B);
  assert.equal(told(at.events).length, before);
  assert.deepEqual(notices(at.events), ["The model could not be switched: model not available"]);
  at.fake.end();
});

test("a pick is saved for the next start once it switched", async () => {
  const { coordinator, saved } = await idleOnFake();
  await coordinator.pick(CHOICE_A, "high");
  await coordinator.pick(CHOICE_B);
  assert.deepEqual(saved, ["claude-a high", "claude-b -"]);
});

test("a failed switch is not saved", async () => {
  const { coordinator, driver, saved, events } = await idleOnFake();
  driver.switchError = "model not available";
  await coordinator.pick(CHOICE_A, "high");
  assert.deepEqual(saved, []);
  assert.deepEqual(notices(events), ["The model could not be switched: model not available"]);
});

test("a failed save is said; the running session keeps the pick", async () => {
  const { coordinator, driver, events } = await idleOnFake(async () => "hw: no profile");
  await coordinator.pick(CHOICE_A, "high");
  assert.deepEqual(
    driver.log.filter((l) => l.startsWith("switch")),
    ["switch claude-a high"],
  );
  assert.deepEqual(notices(events), ["The choice was not saved for the next start: hw: no profile"]);
});

test("a pick mid-reply waits for the reply to end, then goes before a queued message (Q1328)", async () => {
  const { coordinator, driver, events } = await idleOnFake();
  await coordinator.send("Count.");
  driver.startTurn();
  await coordinator.pick(CHOICE_A, "high");
  assert.deepEqual(driver.log, ["send " + OPENING, "send Count."], "nothing switched or saved mid-reply");
  assert.deepEqual(waits(events), ["Model A · high"]);
  await coordinator.send("And then stop.");
  driver.endTurn();
  await until(() => driver.log.length === 5, "the switch, the save and the queued message");
  assert.deepEqual(driver.log.slice(2), ["switch claude-a high", "save claude-a high", "send And then stop."]);
  assert.deepEqual(waits(events), ["Model A · high", null]);
});

test("a second pick mid-reply replaces the first", async () => {
  const { coordinator, driver, events, saved } = await idleOnFake();
  await coordinator.send("Count.");
  driver.startTurn();
  await coordinator.pick(CHOICE_A, "high");
  await coordinator.pick(CHOICE_B);
  assert.deepEqual(waits(events), ["Model A · high", "Model B"]);
  driver.endTurn();
  await until(() => saved.length > 0, "the save at the turn's end");
  await settle();
  assert.deepEqual(saved, ["claude-b -"]);
  assert.deepEqual(
    driver.log.filter((l) => l.startsWith("switch")),
    ["switch claude-b -"],
  );
});

// T448, Story C: the app compacts the coordinator's conversation at a turn's end past the size.
const SIZE = 100_000;
const working = (events: CoordinatorEvent[]) => events.filter((e) => e.type === "state").at(-1)?.state === "working";

test("past the size the conversation is compacted at the turn's end, once, and a message sent meanwhile waits, on Claude Code", async () => {
  const { coordinator, events, fake, runtime } = await onClaudeCode({ compactAt: SIZE });
  fake.usage = { percentage: 55, totalTokens: SIZE };
  await runtime.turn("Two things need you.");
  assert.deepEqual(fake.inputs, [OPENING]); // not while the turn runs
  await runtime.end();
  await until(() => fake.inputs.length === 2, "the compaction");
  assert.deepEqual(fake.inputs, [OPENING, "/compact"]);
  assert.ok(working(events));
  assert.deepEqual(steps(events).at(-1), { kind: "compacting" });
  assert.equal(
    events.some((e) => e.type === "user"),
    false,
  ); // nothing the user typed
  await coordinator.send("and T5?");
  await settle();
  assert.deepEqual(fake.inputs, [OPENING, "/compact"]);
  fake.usage = { percentage: 12, totalTokens: 24_000 };
  fake.push(sdk.status("compacting"), sdk.status(null), sdk.init(), { type: "system", subtype: "compact_boundary" }, sdk.result());
  await until(() => fake.inputs.length === 3, "the message that waited");
  assert.deepEqual(fake.inputs, [OPENING, "/compact", "and T5?"]);
  await runtime.turn("T5 is in review.");
  await runtime.end();
  await settle();
  assert.deepEqual(fake.inputs, [OPENING, "/compact", "and T5?"]);
  assert.deepEqual(turns(events), [false, false, false]); // the compaction is no wake
  fake.end();
});

test("below the size, or with the size 0, nothing is compacted, on Claude Code", async () => {
  for (const [compactAt, totalTokens] of [
    [SIZE, SIZE - 1],
    [0, 3 * SIZE],
  ]) {
    const { fake, runtime } = await onClaudeCode({ compactAt });
    fake.usage = { percentage: 50, totalTokens };
    await runtime.turn("Two things need you.");
    await runtime.end();
    await settle();
    assert.deepEqual(fake.inputs, [OPENING]);
    fake.end();
  }
});

test("a conversation still past the size after its compaction is compacted again only once it fell below and rose again, on Claude Code", async () => {
  const { fake, runtime } = await onClaudeCode({ compactAt: SIZE });
  const turn = async (totalTokens: number, text: string) => {
    fake.usage = { percentage: 50, totalTokens };
    await runtime.turn(text);
    const asked = fake.usageAsked.length;
    await runtime.end();
    await until(() => fake.usageAsked.length > asked, "the context after the turn");
    await settle();
  };
  const compactions = () => fake.inputs.filter((text) => text === "/compact").length;
  await turn(SIZE + 5000, "Two things need you.");
  assert.equal(compactions(), 1);
  await turn(SIZE + 1000, ""); // the compaction's own turn: it left the conversation past the size
  await turn(SIZE + 2000, "Still large.");
  assert.equal(compactions(), 1);
  await turn(SIZE - 1, "Smaller now.");
  await turn(SIZE, "Large again.");
  assert.equal(compactions(), 2);
  fake.end();
});

test("a message that waits goes before the compaction, on Claude Code", async () => {
  const { coordinator, fake, runtime } = await onClaudeCode({ compactAt: SIZE });
  fake.usage = { percentage: 55, totalTokens: SIZE };
  await runtime.turn("Two things need you.");
  await coordinator.send("and T5?");
  await runtime.end();
  await until(() => fake.inputs.length === 2, "the queued message");
  await runtime.turn("T5 is in review.");
  await runtime.end();
  await until(() => fake.inputs.length === 3, "the compaction");
  assert.deepEqual(fake.inputs, [OPENING, "and T5?", "/compact"]);
  fake.end();
});

test("past the size the conversation is compacted at the turn's end, once, and a message sent meanwhile waits, on OpenCode", async (t) => {
  const { coordinator, events, server, runtime } = await onOpenCode(t, undefined, SIZE);
  server.started();
  server.text("Two things need you.");
  server.stepEnded({ input: 1000, cache: { read: SIZE, write: 0 } });
  await settle();
  assert.equal(server.compactions, 0); // not while the turn runs
  await runtime.end();
  await until(() => server.compactions === 1, "the compaction");
  assert.ok(working(events));
  assert.deepEqual(steps(events).at(-1), { kind: "compacting" });
  await coordinator.send("and T5?");
  await settle();
  assert.deepEqual(runtime.sent(), [OPENING]);
  server.started();
  server.compacting();
  server.succeeded();
  await until(() => runtime.sent().length === 2, "the message that waited");
  assert.deepEqual(runtime.sent(), [OPENING, "and T5?"]);
  server.started();
  server.stepEnded({ input: 1000, cache: { read: 20_000, write: 0 } });
  await runtime.end();
  await settle();
  assert.equal(server.compactions, 1);
  assert.deepEqual(turns(events), [false, false, false]);
});

test("below the size nothing is compacted, on OpenCode", async (t) => {
  const { server, runtime } = await onOpenCode(t, undefined, SIZE);
  server.started();
  server.stepEnded({ input: 999, cache: { read: SIZE - 1000, write: 0 } });
  await runtime.end();
  await settle();
  assert.equal(server.compactions, 0);
});

test("a compaction the runtime refuses is said in the window and the next message still goes out, on OpenCode", async (t) => {
  const { coordinator, events, server, runtime } = await onOpenCode(
    t,
    (s) => {
      s.compactAnswer = 500;
    },
    SIZE,
  );
  server.started();
  server.stepEnded({ input: 1000, cache: { read: SIZE, write: 0 } });
  await runtime.end();
  await until(() => events.some((e) => e.type === "notice"), "the notice");
  assert.deepEqual(
    events.filter((e) => e.type === "notice").map((e) => e.text),
    ["The conversation was not compacted: OpenCode server: POST /api/session/ses_app1/compact answered 500"],
  );
  assert.equal(working(events), false);
  await coordinator.send("and T5?");
  await until(() => runtime.sent().length === 2, "the next message");
});
