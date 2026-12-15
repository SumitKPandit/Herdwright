// OpenCode: `bin/hw coordinator --serve` opens the proven session; the app talks to it through its server's API
// (plan: "How the app drives each runtime"; event shapes in the plan's Decisions, "OpenCode check").
import { spawn as spawnProcess, type ChildProcess, type SpawnOptions } from "node:child_process";
import type { Driver, DriverEvent } from "./driver.ts";

export type Spawn = (command: string, args: string[], options: SpawnOptions) => ChildProcess;

type Opened = Record<"url" | "password" | "session", string>; // what `--serve` prints
type ServerEvent = { type?: string; data?: { sessionID?: string; text?: string; id?: string; action?: string; resources?: string[] } };

const TURN_ENDS = new Set(["session.execution.succeeded", "session.execution.failed", "session.execution.interrupted"]);
const STOP_WAIT_MS = 15000;

export class OpenCodeDriver implements Driver {
  private readonly home: string;
  private readonly spawn: Spawn;
  private child: ChildProcess | null = null;
  private opened: Opened | null = null;
  private stream = new AbortController();
  private stopping = false;
  private stderr = "";
  private emit: (event: DriverEvent) => void = () => {};

  constructor(options: { home: string; spawn?: Spawn }) {
    this.home = options.home;
    this.spawn = options.spawn ?? spawnProcess;
  }

  /** Runs `coordinator --serve`, reads its JSON line and subscribes to the server's events before resolving. */
  async start(listener: (event: DriverEvent) => void): Promise<void> {
    this.emit = listener;
    const child = this.spawn(`${this.home}/bin/hw`, ["coordinator", "--serve"], { cwd: this.home, stdio: ["pipe", "pipe", "pipe"] });
    this.child = child;
    child.stderr!.on("data", (chunk: Buffer) => (this.stderr += chunk.toString()));
    this.opened = await new Promise<Opened>((resolve, reject) => {
      let out = "";
      child.stdout!.on("data", (chunk: Buffer) => {
        out += chunk.toString();
        const line = out.split("\n").slice(0, -1).find((l) => l.startsWith("{")); // whole lines only
        if (!line) return;
        try {
          resolve(JSON.parse(line));
        } catch {
          reject(new Error(`bin/hw coordinator --serve printed a line that is not JSON: ${line}`));
        }
      });
      child.on("exit", () => reject(new Error(this.stderr.trim() || "bin/hw coordinator --serve ended before it opened a session.")));
    });
    child.on("exit", () => {
      if (!this.stopping) this.emit({ type: "ended", text: this.stderr.trim() || "The coordinator stopped." });
    });
    const response = await this.api("GET", "/api/event", undefined, this.stream.signal);
    void this.read(response.body!);
  }

  async send(text: string): Promise<void> {
    await this.api("POST", `/api/session/${this.opened!.session}/prompt`, { text, delivery: "queue" });
  }

  async answerPermission(id: string, allow: boolean): Promise<void> {
    await this.api("POST", `/api/session/${this.opened!.session}/permission/${id}/reply`, { decision: allow ? "once" : "reject" });
  }

  /** Closes `--serve`'s stdin, which stops its server and removes its record; waits for it to exit. */
  async stop(): Promise<void> {
    this.stopping = true;
    this.stream.abort();
    const child = this.child;
    if (!child || child.exitCode !== null) return;
    const exited = new Promise((resolve) => child.on("exit", resolve));
    child.stdin!.end();
    const timer = setTimeout(() => child.kill(), STOP_WAIT_MS);
    await exited;
    clearTimeout(timer);
  }

  private async api(method: string, path: string, body?: unknown, signal?: AbortSignal): Promise<Response> {
    const { url, password } = this.opened!;
    const response = await fetch(url + path, {
      method, signal,
      headers: { authorization: `Basic ${Buffer.from(`opencode:${password}`).toString("base64")}`, "content-type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    if (!response.ok) throw new Error(`OpenCode server: ${method} ${path} answered ${response.status}`);
    return response;
  }

  /** Server-sent events: one `data: <json>` line each; only this session's are passed on. */
  private async read(body: ReadableStream<Uint8Array>): Promise<void> {
    const decoder = new TextDecoder();
    let buffer = "";
    try {
      for await (const chunk of body as unknown as AsyncIterable<Uint8Array>) {
        buffer += decoder.decode(chunk, { stream: true });
        const lines = buffer.split("\n");
        buffer = lines.pop()!;
        for (const line of lines) if (line.startsWith("data:")) this.translate(JSON.parse(line.slice(5)));
      }
    } catch (error) {
      if (!this.stopping) this.emit({ type: "ended", text: `The coordinator's event stream failed: ${(error as Error).message}` });
    }
  }

  private translate(event: ServerEvent): void {
    const data = event.data;
    if (!data || data.sessionID !== this.opened!.session) return;
    if (event.type === "session.execution.started") this.emit({ type: "turn-start" });
    else if (event.type === "session.text.ended" && data.text?.trim()) this.emit({ type: "reply", text: data.text });
    else if (TURN_ENDS.has(event.type ?? "")) this.emit({ type: "turn-end" });
    else if (event.type === "permission.asked") {
      this.emit({ type: "permission", request: { id: data.id!, tool: data.action ?? "", input: (data.resources ?? []).join("\n") } });
    }
  }
}
