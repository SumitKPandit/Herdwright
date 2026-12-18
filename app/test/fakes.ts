// Fakes for the app's tests: a coordinator driver, the Agent SDK's query() and an OpenCode server with the
// `bin/hw coordinator --serve` process in front of it. Their messages mirror what the real ones sent (plan step 4).
import { randomBytes } from "node:crypto";
import { EventEmitter } from "node:events";
import { createServer, type IncomingMessage, type ServerResponse } from "node:http";
import { PassThrough } from "node:stream";
import type { AddressInfo } from "node:net";
import type { ChildProcess } from "node:child_process";
import type { Driver, DriverEvent } from "../src/main/coordinator/driver.ts";
import type { ModelChoice } from "../src/shared/types.ts";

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
  choiceList: ModelChoice[] = [];
  switchError: string | null = null; // the next switch rejects with it, once
  /** What happened, in order: "switch <model> <effort>" and "send <text>" (T455: a waiting pick goes before a queued message). */
  log: string[] = [];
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
    this.log.push(`send ${text}`);
  }
  async choices() {
    return this.choiceList;
  }
  async switchTo(model: string, effort?: string) {
    const error = this.switchError;
    this.switchError = null;
    if (error) throw new Error(error);
    this.log.push(`switch ${model} ${effort ?? "-"}`);
  }
  async answerPermission(id: string, allow: boolean) {
    this.answers.push([id, allow]);
  }
  async compact() {
    this.sent.push("(compact)");
  }
  async stop() {
    this.stopped = true;
  }

  emit(event: DriverEvent) {
    this.listener!(event);
  }
  startTurn() {
    this.emit({ type: "turn-start" });
  }
  reply(text: string) {
    this.emit({ type: "reply", text });
  }
  endTurn() {
    this.emit({ type: "turn-end" });
  }
}

// --- the Agent SDK

export const sdk = {
  hook: (event: string, stdout: string) => ({ type: "system", subtype: "hook_response", hook_event: event, stdout, stderr: "", output: stdout }),
  hookStarted: (event: string) => ({ type: "system", subtype: "hook_started", hook_id: "h1", hook_name: `${event}:startup`, hook_event: event }),
  init: (model = "claude-fable-5-2") => ({ type: "system", subtype: "init", model }),
  text: (text: string) => ({ type: "assistant", message: { content: [{ type: "text", text }] }, parent_tool_use_id: null }),
  thinking: () => ({ type: "assistant", message: { content: [{ type: "thinking", thinking: "…" }] }, parent_tool_use_id: null }),
  result: () => ({ type: "result", subtype: "success" }),
  status: (status: "requesting" | "compacting" | null) => ({ type: "system", subtype: "status", status }),
  tool: (name: string, input: Record<string, unknown>, parent: string | null = null) => ({
    type: "assistant",
    message: { content: [{ type: "tool_use", id: "toolu_1", name, input }] },
    parent_tool_use_id: parent,
  }),
};

type StopHook = (input: Record<string, unknown>) => Promise<unknown>;
type CanUseTool = (tool: string, input: Record<string, unknown>, options: { signal: AbortSignal; toolUseID?: string }) => Promise<unknown>;

/** Stands in for query(): records its options and the text of each user message, and yields what the test pushes. */
export function fakeQuery() {
  const out: unknown[] = [];
  let wake: (() => void) | null = null;
  let ended = false;
  let failure: Error | null = null;
  const fake = {
    calls: 0,
    options: null as null | (Record<string, unknown> & { canUseTool?: CanUseTool; hooks?: { Stop?: { hooks: StopHook[] }[] } }),
    inputs: [] as string[],
    /** What getContextUsage() and supportedModels() answer; an Error makes the request fail. */
    usage: { percentage: 38 } as { percentage: number; totalTokens?: number } | Error,
    models: [{ value: "claude-fable-5-2", displayName: "Fable 5.2", description: "" }] as
      | { value: string; resolvedModel?: string; displayName: string; description?: string; supportsEffort?: boolean; supportedEffortLevels?: string[] }[]
      | Error,
    /** T455: the live switches asked for, as ["setModel", value] and ["applyFlagSettings", settings]. */
    switches: [] as unknown[][],
    setModelError: null as Error | null,
    usageAsked: [] as unknown[],
    /** Runs the session's Stop hooks with this input, as Claude Code does at a turn's end. */
    async stop(input: Record<string, unknown>) {
      const hooks = (fake.options!.hooks?.Stop ?? []).flatMap((m) => m.hooks);
      return Promise.all(hooks.map((hook) => hook({ hook_event_name: "Stop", ...input })));
    },
    inputEnded: false,
    push(...messages: unknown[]) {
      out.push(...messages);
      wake?.();
    },
    end() {
      ended = true;
      wake?.();
    },
    fail(message: string) {
      failure = new Error(message);
      wake?.();
    },
    query: (({ prompt, options }: { prompt: AsyncIterable<{ message: { content: string } }>; options: Record<string, unknown> }) => {
      fake.calls++;
      fake.options = options;
      void (async () => {
        for await (const message of prompt) fake.inputs.push(message.message.content);
        fake.inputEnded = true;
        fake.end();
      })();
      const answer = <T>(value: T | Error) => (value instanceof Error ? Promise.reject(value) : Promise.resolve(value));
      return Object.assign(
        (async function* () {
          while (true) {
            while (out.length) yield out.shift();
            if (failure) throw failure;
            if (ended) return;
            await new Promise<void>((resolve) => {
              wake = resolve;
            });
          }
        })(),
        {
          getContextUsage: (opts: unknown) => {
            fake.usageAsked.push(opts);
            return answer(fake.usage);
          },
          supportedModels: () => answer(fake.models),
          setModel: (model: string) => {
            fake.switches.push(["setModel", model]);
            return answer(fake.setModelError ?? undefined);
          },
          applyFlagSettings: (settings: unknown) => {
            fake.switches.push(["applyFlagSettings", settings]);
            return Promise.resolve();
          },
        },
      );
    }) as never,
  };
  return fake;
}

// --- OpenCode

const pw = () => randomBytes(8).toString("hex"); // a fresh password per fake server

/** The OpenCode server's API as the driver uses it: an event stream, the prompt and permission-reply routes, the session and the model list. */
export class FakeOpenCodeServer {
  password = pw();
  session = "ses_app1";
  sessionModel: { id: string; providerID: string; variant?: string } = { id: "claude-haiku-4.5", providerID: "github-copilot", variant: "high" };
  models: { id: string; providerID: string; name: string; limit: { context: number } }[] = [
    { id: "claude-haiku-4.5", providerID: "github-copilot", name: "Claude Haiku 4.5", limit: { context: 200000 } },
  ];
  otherRoutes = true; // false: 404 for every route but event, prompt and reply
  prompts: { text: string; delivery?: string }[] = [];
  replies: { id: string; decision: string }[] = [];
  compactions = 0; // POSTs to the session's compact route
  compactAnswer = 200;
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

  get subscribed() {
    return this.streams.length > 0;
  }

  /** Sends one event to every subscriber, as `data: <json>` lines. */
  event(type: string, data: Record<string, unknown>) {
    const line = `data: ${JSON.stringify({ id: `evt_${type}`, type, data })}\n\n`;
    for (const stream of this.streams) stream.write(line);
  }

  // events of this session
  started(session = this.session) {
    this.event("session.execution.started", { sessionID: session });
  }
  text(text: string, session = this.session) {
    this.event("session.text.ended", { sessionID: session, assistantMessageID: "msg_1", ordinal: 0, text });
  }
  succeeded(session = this.session) {
    this.event("session.execution.succeeded", { sessionID: session });
  }
  stepEnded(tokens: { input: number; cache: { read: number; write: number } }, session = this.session) {
    this.event("session.step.ended", {
      sessionID: session,
      assistantMessageID: "msg_1",
      finish: "stop",
      cost: 0,
      tokens: { output: 10, reasoning: 0, ...tokens },
    });
  }
  compacting(session = this.session) {
    this.event("session.compaction.started", { sessionID: session, reason: "manual" });
  }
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
      } else if (req.method === "GET" && this.otherRoutes && req.url === `/api/session/${this.session}`) {
        res.writeHead(200, { "content-type": "application/json" }).end(JSON.stringify({ data: { id: this.session, model: this.sessionModel } }));
      } else if (req.method === "GET" && this.otherRoutes && req.url === "/api/model") {
        res.writeHead(200, { "content-type": "application/json" }).end(JSON.stringify({ location: {}, data: this.models }));
      } else if (req.method === "POST" && req.url === `/api/session/${this.session}/compact`) {
        this.compactions++;
        res.writeHead(this.compactAnswer, { "content-type": "application/json" }).end(JSON.stringify({ data: { type: "compaction", delivery: "steer" } }));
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
      stdout: new PassThrough(),
      stderr: new PassThrough(),
      stdin: new PassThrough(),
      stdinEnded: false,
      exitCode: null as number | null,
      pid: 4242,
      kill() {
        return true;
      },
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
