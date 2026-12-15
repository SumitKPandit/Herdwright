// Claude Code: the Claude Agent SDK runs the coordinator in Herdwright's home with the same settings and hooks as
// `claude` in a terminal (decision Q4). Each turn opens with a `system init` message and closes with a `result`;
// a turn the Stop hook's asyncRewake starts arrives the same way with no input (plan, Decisions: turn markers).
import { query as sdkQuery, type Query as SdkQuery, type SDKUserMessage } from "@anthropic-ai/claude-agent-sdk";
import type { Driver, DriverEvent } from "./driver.ts";

export type Query = typeof sdkQuery;

const DENIED = "The user denied this in the Herdwright app.";
const READ_ONLY = "NOT THE ACTIVE HERDWRIGHT";
const STOP_WAIT_MS = 5000;
const STOPPED = "The coordinator stopped. Quit and reopen the app to start it again.";

type Message = {
  type: string;
  subtype?: string;
  hook_event?: string;
  stdout?: string;
  parent_tool_use_id?: string | null;
  message?: { content?: { type: string; text?: string }[] };
};

export class ClaudeCodeDriver implements Driver {
  private readonly options: { home: string; query?: Query; env?: Record<string, string | undefined> };
  private readonly inbox: string[] = [];
  private readonly waiting = new Map<string, (allow: boolean) => void>();
  private nudge: (() => void) | null = null;
  private closed = false;
  private messages: SdkQuery | null = null;
  private reading: Promise<void> = Promise.resolve();
  private emit: (event: DriverEvent) => void = () => {};

  constructor(options: { home: string; query?: Query; env?: Record<string, string | undefined> }) {
    this.options = options;
  }

  async start(listener: (event: DriverEvent) => void): Promise<void> {
    this.emit = listener;
    const query = this.options.query ?? sdkQuery;
    this.messages = query({
      prompt: this.input(),
      options: {
        cwd: this.options.home,
        settingSources: ["user", "project", "local"],
        // HW_DESKTOP_APP: `bin/hw start` treats this SDK session as attended (user, Q15)
        env: { ...(this.options.env ?? process.env), HW_DESKTOP_APP: "1" },
        canUseTool: (tool, input, { signal, toolUseID }) => this.ask(tool, input, signal, toolUseID),
      },
    });
    this.reading = this.read();
  }

  async send(text: string): Promise<void> {
    this.inbox.push(text);
    this.nudge?.();
  }

  async answerPermission(id: string, allow: boolean): Promise<void> {
    this.waiting.get(id)?.(allow);
    this.waiting.delete(id);
  }

  /** Ends the input, so the CLI ends; closes it after STOP_WAIT_MS if it is still in a turn. */
  async stop(): Promise<void> {
    this.closed = true;
    this.nudge?.();
    const timer = setTimeout(() => this.messages?.close(), STOP_WAIT_MS);
    await this.reading;
    clearTimeout(timer);
  }

  private async *input(): AsyncGenerator<SDKUserMessage> {
    while (!this.closed) {
      const text = this.inbox.shift();
      if (text !== undefined) {
        yield { type: "user", message: { role: "user", content: text }, parent_tool_use_id: null, origin: { kind: "human" } };
      } else {
        await new Promise<void>((resolve) => (this.nudge = resolve));
      }
    }
  }

  private async read(): Promise<void> {
    try {
      for await (const message of this.messages!) this.translate(message as Message);
    } catch (error) {
      if (this.closed) return;
      console.error(error); // Claude Code's raw stderr: for a developer, not the window (QA S1561 G3)
      this.emit({ type: "ended", text: STOPPED });
      return;
    }
    if (!this.closed) this.emit({ type: "ended", text: STOPPED });
  }

  private translate(message: Message): void {
    if (message.type === "system" && message.subtype === "init") {
      this.emit({ type: "turn-start" });
    } else if (message.type === "system" && message.subtype === "hook_response" && message.hook_event === "SessionStart") {
      const line = (message.stdout ?? "").split("\n").find((l) => l.startsWith(READ_ONLY));
      if (line) this.emit({ type: "notice", text: line, takeOver: true });
    } else if (message.type === "assistant" && !message.parent_tool_use_id) {
      for (const block of message.message?.content ?? []) {
        if (block.type === "text" && block.text?.trim()) this.emit({ type: "reply", text: block.text });
      }
    } else if (message.type === "result") {
      this.emit({ type: "turn-end" });
    }
  }

  private ask(tool: string, input: Record<string, unknown>, signal: AbortSignal, toolUseID?: string) {
    const id = toolUseID ?? `ask-${Date.now()}`;
    return new Promise<{ behavior: "allow"; updatedInput: Record<string, unknown> } | { behavior: "deny"; message: string }>((resolve) => {
      const aborted = () => {
        this.waiting.delete(id);
        this.emit({ type: "permission-closed", id });
        resolve({ behavior: "deny", message: DENIED });
      };
      this.waiting.set(id, (allow) => {
        signal.removeEventListener("abort", aborted);
        resolve(allow ? { behavior: "allow", updatedInput: input } : { behavior: "deny", message: DENIED });
      });
      signal.addEventListener("abort", aborted, { once: true });
      this.emit({ type: "permission", request: { id, tool, input: describe(input) } });
    });
  }
}

/** What a permission card shows of a tool's input: the command or the file, else all of it. */
function describe(input: Record<string, unknown>): string {
  if (typeof input.command === "string") return input.command;
  if (typeof input.file_path === "string") return input.file_path;
  return JSON.stringify(input, null, 2);
}
