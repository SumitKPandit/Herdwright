// Claude Code: the Claude Agent SDK runs the coordinator in Herdwright's home with the same settings and hooks as
// `claude` in a terminal (decision Q4). Each turn opens with a `system init` message and closes with a `result`;
// a turn the Stop hook's asyncRewake starts arrives the same way with no input (plan, Decisions: turn markers).
import { query as sdkQuery, type ModelInfo, type Query as SdkQuery, type SDKUserMessage } from "@anthropic-ai/claude-agent-sdk";
import type { ModelChoice } from "../../shared/types.ts";
import { modelEvent, type Driver, type DriverEvent } from "./driver.ts";

export type Query = typeof sdkQuery;

const DENIED = "The user denied this in the Herdwright app.";
const READ_ONLY = "NOT THE ACTIVE HERDWRIGHT";
const STOP_WAIT_MS = 5000;
const STOPPED = "The coordinator stopped. Quit and reopen the app to start it again.";
// T448: runtime tools the coordinator never called in its transcripts; each definition costs tokens in every call
const UNUSED_TOOLS = ["Workflow", "ScheduleWakeup", "AskUserQuestion", "ReportFindings", "ShareOnboardingGuide", "ListAgents"];

type Message = {
  type: string;
  subtype?: string;
  hook_event?: string;
  stdout?: string;
  status?: string | null;
  model?: string;
  parent_tool_use_id?: string | null;
  message?: { content?: { type: string; text?: string; name?: string; input?: Record<string, unknown> }[] };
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
  private model: string | undefined; // the session's model id, from each turn's init
  private effort: string | undefined; // from the last Stop hook input; absent on a model without effort
  private models: Promise<ModelInfo[]> | null = null; // Claude Code's list, asked once
  private checking = false; // the SessionStart hooks were seen starting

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
        disallowedTools: UNUSED_TOOLS,
        // HW_DESKTOP_APP: `bin/hw start` treats this SDK session as attended (user, Q15)
        env: { ...(this.options.env ?? process.env), HW_DESKTOP_APP: "1" },
        canUseTool: (tool, input, { signal, toolUseID }) => this.ask(tool, input, signal, toolUseID),
        // T428 plan, Decisions: the Stop hook input carries the turn's effort; the settings' own Stop hooks still run beside it
        hooks: {
          Stop: [
            {
              hooks: [
                async (input) => {
                  this.effort = (input as { effort?: { level: string } }).effort?.level;
                  return { continue: true };
                },
              ],
            },
          ],
        },
      },
    });
    this.reading = this.read();
  }

  async send(text: string): Promise<void> {
    this.inbox.push(text);
    this.nudge?.();
  }

  /** `/compact` as a prompt: Claude Code compacts, runs its SessionStart hooks again and ends the turn with a `result`. */
  async compact(): Promise<void> {
    await this.send("/compact");
  }

  async answerPermission(id: string, allow: boolean): Promise<void> {
    this.waiting.get(id)?.(allow);
    this.waiting.delete(id);
  }

  async choices(): Promise<ModelChoice[]> {
    return this.messages ? choicesFrom(await this.modelList()) : [];
  }

  async switchTo(model: string, effort?: string): Promise<void> {
    await this.messages!.setModel(model);
    if (effort) await this.messages!.applyFlagSettings({ effortLevel: effort } as Parameters<SdkQuery["applyFlagSettings"]>[0]);
    this.model = model;
    this.effort = effort;
    await this.tellModel();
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
      this.model = message.model;
      this.emit({ type: "turn-start" });
    } else if (message.type === "system" && message.subtype === "hook_started" && message.hook_event === "SessionStart") {
      // every SessionStart hook starts at once under one name ("SessionStart:startup"): the check is the one that takes long
      if (!this.checking) this.emit({ type: "start-up-check" });
      this.checking = true;
    } else if (message.type === "system" && message.subtype === "hook_response" && message.hook_event === "SessionStart") {
      const line = (message.stdout ?? "").split("\n").find((l) => l.startsWith(READ_ONLY));
      if (line) this.emit({ type: "notice", text: line, takeOver: true });
    } else if (message.type === "system" && message.subtype === "status" && message.status) {
      this.emit({ type: "step", step: { kind: message.status === "compacting" ? "compacting" : "thinking" } });
    } else if (message.type === "assistant" && !message.parent_tool_use_id) {
      for (const block of message.message?.content ?? []) {
        if (block.type === "text" && block.text?.trim()) this.emit({ type: "reply", text: block.text });
        else if (block.type === "tool_use") this.emit({ type: "step", step: { kind: "tool", tool: block.name ?? "", detail: detail(block.input ?? {}) } });
      }
    } else if (message.type === "result") {
      this.emit({ type: "turn-end" });
      void this.tellModel();
    }
  }

  /** The model by Claude Code's display name, the effort and the context use; a request that fails leaves its part out. */
  private async tellModel(): Promise<void> {
    const messages = this.messages!;
    const [usage, models] = await Promise.all([messages.getContextUsage({ detail: "summary" }).catch(() => null), this.modelList()]);
    const listed = models.find((m) => m.value === this.model || m.resolvedModel === this.model);
    this.emit(modelEvent({ model: listed?.displayName ?? this.model, effort: this.effort, context: usage?.percentage }));
    if (usage?.totalTokens !== undefined) this.emit({ type: "context", tokens: usage.totalTokens });
  }

  private modelList(): Promise<ModelInfo[]> {
    return (this.models ??= this.messages!.supportedModels().catch(() => []));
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

/** T455: Claude Code's models as the picker offers them, in its order; `max` never (Q1323: it cannot be saved). */
export function choicesFrom(models: ModelInfo[]): ModelChoice[] {
  return models.map((m) => ({
    value: m.value,
    name: m.displayName,
    description: m.description ?? "",
    efforts: m.supportsEffort ? (m.supportedEffortLevels ?? []).filter((e) => e !== "max") : [],
  }));
}

/** What the status line shows of a tool's input (T430): the command, the file, the pattern or the helper's task, else all of it. */
function detail(input: Record<string, unknown>): string {
  const named = [input.command, input.file_path, input.pattern, input.description].find((v) => typeof v === "string");
  return (named as string | undefined) ?? JSON.stringify(input);
}

/** What a permission card shows of a tool's input: the command or the file, else all of it. */
function describe(input: Record<string, unknown>): string {
  if (typeof input.command === "string") return input.command;
  if (typeof input.file_path === "string") return input.file_path;
  return JSON.stringify(input, null, 2);
}
