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
async function onClaudeCode() {
  const fake = fakeQuery();
  const events: CoordinatorEvent[] = [];
  const coordinator = new Coordinator(new ClaudeCodeDriver({ home: HOME, query: fake.query }), (e) => events.push(e));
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

async function onOpenCode(t: { after(fn: () => unknown): void }) {
  const server = new FakeOpenCodeServer();
  const url = await server.listen();
  t.after(() => server.close());
  const { password, session } = server;
  const serve = fakeServe({ line: { url, password, session } });
  const events: CoordinatorEvent[] = [];
  const coordinator = new Coordinator(new OpenCodeDriver({ home: HOME, spawn: serve.spawn as never }), (e) => events.push(e));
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
  assert.equal(events.some((e) => e.type === "reply" && e.text === "not ours"), false);
});

for (const [name, open] of [["Claude Code", onClaudeCode], ["OpenCode", onOpenCode]] as const) {
  test(`a message sent mid-turn is queued and delivered once, on ${name}`, async (t) => {
    const { coordinator, events, runtime, ...rest } = await open(t as never);
    await runtime.turn("Working on it.");
    await coordinator.send("and T5?");
    assert.deepEqual(runtime.sent(), [OPENING]);
    assert.deepEqual(events.filter((e) => e.type === "user"), [{ type: "user", id: 1, text: "and T5?", queued: true }]);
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
  const digest = "NOT THE ACTIVE HERDWRIGHT: the lock is held by another live session. Read-only: no watcher, " +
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

test("an active session's start shows no notice, on Claude Code", async () => {
  const { events, fake } = await onClaudeCode();
  fake.push(sdk.hook("SessionStart", "Herdwright session start: …\nboard: http://127.0.0.1:8378/\n"), sdk.init(), sdk.result());
  await until(() => events.some((e) => e.type === "state" && e.state === "idle"), "the turn's end");
  assert.equal(events.some((e) => e.type === "notice"), false);
  fake.end();
});

test("a second OpenCode coordinator is refused and nothing is started", async () => {
  const refusal = "a coordinator is already open (session ses_first, server pid 77, started earlier): close it first.";
  const serve = fakeServe({ refuse: refusal });
  const events: CoordinatorEvent[] = [];
  const coordinator = new Coordinator(new OpenCodeDriver({ home: HOME, spawn: serve.spawn as never }), (e) => events.push(e));
  await coordinator.start();
  assert.deepEqual(events.filter((e) => e.type === "notice"), [{ type: "notice", text: `hw: ${refusal}`, takeOver: false }]);
  assert.deepEqual(events.at(-1), { type: "state", state: "ended" });
  await coordinator.send("hello");
  assert.equal(events.some((e) => e.type === "user"), false);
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
  assert.equal(events.some((e) => e.type === "user" && e.text === "hello"), false);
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
