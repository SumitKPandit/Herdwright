// Story 1: the coordinator's permission requests are answered with Allow or Deny, on either runtime; T434 Story 4:
// they show in the conversation, held by `Permissions`.
import { test } from "node:test";
import assert from "node:assert/strict";
import { Coordinator } from "../src/main/coordinator/coordinator.ts";
import { ClaudeCodeDriver } from "../src/main/coordinator/claude-code.ts";
import { OpenCodeDriver } from "../src/main/coordinator/opencode.ts";
import { Permissions } from "../src/renderer/permissions.ts";
import { OPENING } from "../src/shared/messages.ts";
import type { CoordinatorEvent, PermissionRequest } from "../src/shared/types.ts";
import { FakeOpenCodeServer, fakeQuery, fakeServe, sdk, settle, turnEnds, until } from "./fakes.ts";

const HOME = "/Users/someone/herdwright";

async function claudeCode() {
  const fake = fakeQuery();
  const events: CoordinatorEvent[] = [];
  const coordinator = new Coordinator(new ClaudeCodeDriver({ home: HOME, query: fake.query }), (e) => events.push(e));
  await coordinator.start();
  await until(() => fake.inputs.length === 1, "the opening message");
  fake.push(sdk.init());
  await until(() => events.some((e) => e.type === "turn"), "the turn");
  let decision: Promise<unknown> | null = null;
  return {
    coordinator,
    events,
    sent: () => fake.inputs,
    done: () => fake.end(),
    ask: async () => {
      decision = fake.options!.canUseTool!("Bash", { command: "git push origin feat/x" }, { signal: new AbortController().signal, toolUseID: "toolu_1" });
      await until(() => events.some((e) => e.type === "permission"), "the permission card");
    },
    decision: () => decision!,
    endTurn: async () => {
      fake.push(sdk.result());
      await until(() => turnEnds(events) > 0, "the turn's end");
    },
  };
}

async function openCode(t: { after(fn: () => unknown): void }) {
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
  server.started();
  await until(() => events.some((e) => e.type === "turn"), "the turn");
  return {
    coordinator,
    events,
    server,
    sent: () => server.prompts.map((p) => p.text),
    done: () => {},
    ask: async () => {
      server.asked("per_1", "edit", ["hello.txt"]);
      await until(() => events.some((e) => e.type === "permission"), "the permission card");
    },
    endTurn: async () => {
      server.succeeded();
      await until(() => turnEnds(events) > 0, "the turn's end");
    },
  };
}

const request = (events: CoordinatorEvent[]) => (events.find((e) => e.type === "permission") as { request: PermissionRequest }).request;

test("a permission request waits for the card's answer, on Claude Code", async () => {
  for (const [allow, expected] of [
    [true, { behavior: "allow", updatedInput: { command: "git push origin feat/x" } }],
    [false, { behavior: "deny", message: "The user denied this in the Herdwright app." }],
  ] as const) {
    const run = await claudeCode();
    await run.ask();
    const card = request(run.events);
    assert.deepEqual({ tool: card.tool, input: card.input }, { tool: "Bash", input: "git push origin feat/x" });
    let answered = false;
    void run.decision().then(() => (answered = true));
    await settle();
    assert.equal(answered, false, "the coordinator waits");
    await run.coordinator.answerPermission(card.id, allow);
    assert.deepEqual(await run.decision(), expected);
    assert.ok(run.events.some((e) => e.type === "permission-closed" && e.id === card.id));
    run.done();
  }
});

test("a permission request waits for the card's answer, on OpenCode", async (t) => {
  const run = await openCode(t);
  await run.ask();
  const card = request(run.events);
  assert.deepEqual(card, { id: "per_1", tool: "edit", input: "hello.txt" });
  await settle();
  assert.deepEqual(run.server.replies, []);
  await run.coordinator.answerPermission("per_1", true);
  run.server.asked("per_2", "shell", ["rm -rf build"]);
  await until(() => run.events.filter((e) => e.type === "permission").length === 2, "the second card");
  await run.coordinator.answerPermission("per_2", false);
  assert.deepEqual(run.server.replies, [
    { id: "per_1", decision: "once" },
    { id: "per_2", decision: "reject" },
  ]);
});

for (const [name, open] of [
  ["Claude Code", claudeCode],
  ["OpenCode", openCode],
] as const) {
  test(`a permission request is held until answered and a message typed meanwhile is queued, on ${name}`, async (t) => {
    const run = await open(t as never);
    await run.ask();
    const card = request(run.events);
    const model = new Permissions();
    model.add(card);
    assert.deepEqual(model.open, [card]);
    await run.coordinator.send("while you wait");
    assert.deepEqual(
      run.events.filter((e) => e.type === "user"),
      [{ type: "user", id: 1, text: "while you wait", files: [], queued: true }],
    );
    await run.coordinator.answerPermission(card.id, true);
    model.close(card.id);
    assert.deepEqual(model.open, []);
    assert.deepEqual(run.sent(), [OPENING]);
    await run.endTurn();
    await until(() => run.sent().length === 2, "the queued message");
    assert.deepEqual(run.sent(), [OPENING, "while you wait"]);
    run.done();
  });
}
