// Fakes for the app's tests: a coordinator driver, the Agent SDK's query() and an OpenCode server with the
// `bin/hw coordinator --serve` process in front of it. Their messages mirror what the real ones sent (plan step 4).
import { randomBytes } from "node:crypto";
import { EventEmitter } from "node:events";
import { createServer, type IncomingMessage, type ServerResponse } from "node:http";
import { PassThrough } from "node:stream";
import type { AddressInfo } from "node:net";
import type { ChildProcess } from "node:child_process";
import type { Driver, DriverEvent } from "../src/main/coordinator/driver.ts";

export const settle = () => new Promise((resolve) => setTimeout(resolve, 20));

/** Turn ends so far: each reports idle, or delivers the next queued message instead (addendum 1, R3). */
export const turnEnds = (events: { type: string; state?: string }[]) =>
  events.filter((e) => (e.type === "state" && e.state === "idle") || e.type === "delivered").length;

export async function until(check: () => boolean, what: string): Promise<void> {
  for (let i = 0; i < 200; i++) {
    if (check()) return;
    await settle();
  }
  throw new Error(`timed out waiting for ${what}`);
}

/** A driver the test steers: it records what was sent and plays the runtime's side. */
export class FakeDriver implements Driver {
  sent: string[] = [];
  answers: [string, boolean][] = [];
  stopped = false;
  startError: string | null = null;
  sendError: string | null = null; // the next send rejects with it, once
  private listener: ((event: DriverEvent) => void) | null = null;

  async start(listener: (event: DriverEvent) => void) {
    this.listener = listener;
    if (this.startError) throw new Error(this.startError);
  }
  async send(text: string) {
    const error = this.sendError;
    this.sendError = null;
    if (error) throw new Error(error);
    this.sent.push(text);
  }
  async answerPermission(id: string, allow: boolean) { this.answers.push([id, allow]); }
  async stop() { this.stopped = true; }

  emit(event: DriverEvent) { this.listener!(event); }
  startTurn() { this.emit({ type: "turn-start" }); }
  reply(text: string) { this.emit({ type: "reply", text }); }
  endTurn() { this.emit({ type: "turn-end" }); }
}

// --- the Agent SDK

export const sdk = {
  hook: (event: string, stdout: string) => ({ type: "system", subtype: "hook_response", hook_event: event, stdout, stderr: "", output: stdout }),
  init: () => ({ type: "system", subtype: "init" }),
  text: (text: string) => ({ type: "assistant", message: { content: [{ type: "text", text }] }, parent_tool_use_id: null }),
  thinking: () => ({ type: "assistant", message: { content: [{ type: "thinking", thinking: "…" }] }, parent_tool_use_id: null }),
  result: () => ({ type: "result", subtype: "success" }),
};

type CanUseTool = (tool: string, input: Record<string, unknown>, options: { signal: AbortSignal; toolUseID?: string }) => Promise<unknown>;

/** Stands in for query(): records its options and the text of each user message, and yields what the test pushes. */
export function fakeQuery() {
  const out: unknown[] = [];
  let wake: (() => void) | null = null;
  let ended = false;
  let failure: Error | null = null;
  const fake = {
    calls: 0,
    options: null as null | Record<string, unknown> & { canUseTool?: CanUseTool },
    inputs: [] as string[],
    inputEnded: false,
    push(...messages: unknown[]) { out.push(...messages); wake?.(); },
    end() { ended = true; wake?.(); },
    fail(message: string) { failure = new Error(message); wake?.(); },
    query: (({ prompt, options }: { prompt: AsyncIterable<{ message: { content: string } }>; options: Record<string, unknown> }) => {
      fake.calls++;
      fake.options = options;
      void (async () => {
        for await (const message of prompt) fake.inputs.push(message.message.content);
        fake.inputEnded = true;
        fake.end();
      })();
      return (async function* () {
        while (true) {
          while (out.length) yield out.shift();
          if (failure) throw failure;
          if (ended) return;
          await new Promise<void>((resolve) => { wake = resolve; });
        }
      })();
    }) as never,
  };
  return fake;
}

// --- OpenCode

const pw = () => randomBytes(8).toString("hex"); // a fresh password per fake server

/** The OpenCode server's API as the driver uses it: an event stream and the prompt and permission-reply routes. */
export class FakeOpenCodeServer {
  password = pw();
  session = "ses_app1";
  prompts: { text: string; delivery?: string }[] = [];
  replies: { id: string; decision: string }[] = [];
  unauthorised = 0;
  private streams: ServerResponse[] = [];
  private server = createServer((req, res) => this.handle(req, res));

  async listen(): Promise<string> {
    await new Promise<void>((resolve) => this.server.listen(0, "127.0.0.1", resolve));
    return `http://127.0.0.1:${(this.server.address() as AddressInfo).port}`;
  }

  async close() {
    for (const stream of this.streams) stream.end();
    this.server.closeAllConnections();
    await new Promise((resolve) => this.server.close(resolve));
  }

  get subscribed() { return this.streams.length > 0; }

  /** Sends one event to every subscriber, as `data: <json>` lines. */
  event(type: string, data: Record<string, unknown>) {
    const line = `data: ${JSON.stringify({ id: `evt_${type}`, type, data })}\n\n`;
    for (const stream of this.streams) stream.write(line);
  }

  // events of this session
  started(session = this.session) { this.event("session.execution.started", { sessionID: session }); }
  text(text: string, session = this.session) { this.event("session.text.ended", { sessionID: session, assistantMessageID: "msg_1", ordinal: 0, text }); }
  succeeded(session = this.session) { this.event("session.execution.succeeded", { sessionID: session }); }
  asked(id: string, action: string, resources: string[], session = this.session) {
    this.event("permission.asked", { id, sessionID: session, action, resources });
  }

  private handle(req: IncomingMessage, res: ServerResponse) {
    if (req.headers.authorization !== `Basic ${Buffer.from(`opencode:${this.password}`).toString("base64")}`) {
      this.unauthorised++;
      res.writeHead(401).end();
      return;
    }
    if (req.method === "GET" && req.url === "/api/event") {
      res.writeHead(200, { "content-type": "text/event-stream" });
      res.write(`data: ${JSON.stringify({ id: "evt_0", type: "server.connected", data: {} })}\n\n`);
      this.streams.push(res);
      return;
    }
    let body = "";
    req.on("data", (chunk) => (body += chunk));
    req.on("end", () => {
      const prompt = req.url === `/api/session/${this.session}/prompt`;
      const reply = req.url?.match(new RegExp(`^/api/session/${this.session}/permission/([^/]+)/reply$`));
      if (req.method === "POST" && prompt) {
        this.prompts.push(JSON.parse(body));
        res.writeHead(200, { "content-type": "application/json" }).end(JSON.stringify({ data: { id: `msg_${this.prompts.length}` } }));
      } else if (req.method === "POST" && reply) {
        this.replies.push({ id: reply[1], decision: JSON.parse(body).decision });
        res.writeHead(200, { "content-type": "application/json" }).end(JSON.stringify({ data: true }));
      } else {
        res.writeHead(404).end();
      }
    });
  }
}

/** `bin/hw coordinator --serve` as the driver sees it: a process that prints one JSON line, or refuses and exits. */
export function fakeServe(behaviour: { line?: Record<string, string>; refuse?: string }) {
  const calls: { command: string; args: string[]; cwd: string | undefined }[] = [];
  const children: (ChildProcess & { stdinEnded: boolean })[] = [];
  const spawn = (command: string, args: string[], options: { cwd?: string }) => {
    calls.push({ command, args, cwd: options.cwd });
    const child = Object.assign(new EventEmitter(), {
      stdout: new PassThrough(), stderr: new PassThrough(), stdin: new PassThrough(), stdinEnded: false,
      exitCode: null as number | null, pid: 4242, kill() { return true; },
    });
    child.stdin.on("finish", () => {
      child.stdinEnded = true;
      child.exitCode = 0;
      child.emit("exit", 0, null);
    });
    setImmediate(() => {
      child.stdout.write("starting the coordinator on acme/base (its default variant) and proving its guard: one model turn …\n");
      if (behaviour.refuse) {
        child.stderr.write(`hw: ${behaviour.refuse}\n`);
        child.exitCode = 1;
        child.stdout.end();
        child.stderr.end();
        child.emit("exit", 1, null);
      } else {
        child.stdout.write(JSON.stringify(behaviour.line) + "\n");
      }
    });
    children.push(child as never);
    return child as never as ChildProcess;
  };
  return { spawn, calls, children };
}
