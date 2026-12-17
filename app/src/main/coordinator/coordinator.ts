// The coordinator as the window sees it: one session on the install's runtime. Messages typed while it works, or
// while it waits on a permission card, wait here and go one at a time; a turn the app did not start is a wake.
// Once its conversation holds `compactAt` tokens it is compacted at a turn's end, when nothing waits to be sent (T448).
import { OPENING } from "../../shared/messages.ts";
import type { Attachment, CoordinatorEvent, ModelChoice } from "../../shared/types.ts";
import { pickLabel } from "../../renderer/model-picker.ts";
import { messageWithFiles } from "../../renderer/attachments.ts";
import { ClaudeCodeDriver } from "./claude-code.ts";
import type { Driver, DriverEvent } from "./driver.ts";
import { OpenCodeDriver } from "./opencode.ts";

export type Runtime = "claude" | "opencode";

export function driverFor(runtime: Runtime, home: string): Driver {
  return runtime === "opencode" ? new OpenCodeDriver({ home }) : new ClaudeCodeDriver({ home });
}

/** Saves the assistant's model and effort for its next start; the problem in words, or null. */
export type SaveChoice = (model: string, effort?: string) => Promise<string | null>;

export class Coordinator {
  private busy = false; // a turn runs, or the message the app sent has not started one yet
  private appTurn = false; // the next turn is the one the app's message starts
  private ended = false;
  private nextId = 0;
  private readonly queued: { id: number; text: string }[] = [];
  private readonly permissions = new Set<string>();
  private waiting: { choice: ModelChoice; effort?: string } | null = null; // T455: a pick made mid-reply, applied at its end (Q1328)
  private context = 0; // what the conversation holds, in tokens, as the driver last said
  private compactionAsked = false; // since the conversation last grew past compactAt
  private readonly driver: Driver;
  private readonly emit: (event: CoordinatorEvent) => void;
  private readonly compactAt: number; // 0: never

  private readonly save: SaveChoice;

  constructor(driver: Driver, listener: (event: CoordinatorEvent) => void, compactAt = 0, save: SaveChoice = async () => null) {
    this.driver = driver;
    this.emit = listener;
    this.compactAt = compactAt;
    this.save = save;
  }

  /** Starts the coordinator and sends the opening message, so it leads with what needs the user. */
  async start(): Promise<void> {
    this.emit({ type: "state", state: "starting" });
    try {
      await this.driver.start((event) => this.handle(event));
    } catch (error) {
      this.end((error as Error).message);
      return;
    }
    await this.deliver(OPENING);
  }

  /** False when the coordinator has stopped: the message was not taken. */
  async send(text: string, files: Attachment[] = []): Promise<boolean> {
    if (this.ended) return false;
    const id = ++this.nextId;
    const wait = this.busy || this.permissions.size > 0;
    this.emit({ type: "user", id, text, files, queued: wait });
    const message = messageWithFiles(text, files);
    if (wait) this.queued.push({ id, text: message });
    else await this.deliver(message);
    return true;
  }

  async answerPermission(id: string, allow: boolean): Promise<void> {
    await this.driver.answerPermission(id, allow);
    this.closePermission(id);
  }

  choices(): Promise<ModelChoice[]> {
    return this.driver.choices();
  }

  /** Switches the assistant and saves the pick for its next start; mid-reply, the last pick waits for the reply to end. */
  async pick(choice: ModelChoice, effort?: string): Promise<void> {
    if (this.busy) {
      this.waiting = { choice, effort };
      this.emit({ type: "model-waiting", waiting: pickLabel(choice, effort) });
      return;
    }
    await this.apply(choice, effort);
  }

  async stop(): Promise<void> {
    if (this.ended) return;
    this.ended = true;
    await this.driver.stop();
    this.emit({ type: "state", state: "ended" });
  }

  private deliver(text: string): Promise<void> {
    return this.startTurn(() => this.driver.send(text), "The message did not reach the coordinator");
  }

  /** Starts a turn of the app's own: `ask` hands the runtime what starts it; `failed` is said when it does not arrive. */
  private async startTurn(ask: () => Promise<void>, failed: string): Promise<void> {
    this.busy = true;
    this.appTurn = true;
    this.emit({ type: "state", state: "working" });
    try {
      await ask();
    } catch (error) {
      this.busy = false;
      this.appTurn = false;
      this.emit({ type: "notice", text: `${failed}: ${(error as Error).message}`, takeOver: false });
      this.emit({ type: "state", state: "idle" });
      this.sendNext();
    }
  }

  /** Compacts the conversation once it holds compactAt tokens, between turns and when no message or card waits; once
   *  for each time it grows past that size, so a compaction that leaves it as large is not asked for again. */
  private compactIfDue(): void {
    if (!this.compactAt || this.context < this.compactAt || this.compactionAsked) return;
    if (this.ended || this.busy || this.permissions.size > 0) return;
    this.compactionAsked = true;
    void this.startTurn(() => this.driver.compact(), "The conversation was not compacted");
    this.emit({ type: "step", step: { kind: "compacting" } }); // the window's line says so from the start
  }

  private handle(event: DriverEvent): void {
    switch (event.type) {
      case "turn-start":
        this.emit({ type: "turn", wake: !this.appTurn });
        this.appTurn = false;
        this.busy = true;
        this.emit({ type: "state", state: "working" });
        break;
      case "reply":
        this.emit({ type: "reply", text: event.text });
        break;
      case "turn-end":
        if (this.waiting) {
          void this.applyWaiting(); // busy until the pick holds, so a queued message runs on it
          break;
        }
        this.busy = false;
        this.sendNext(); // before idle: a card answered mid-turn must not reopen on this turn's end
        if (!this.busy) this.emit({ type: "state", state: "idle" });
        this.compactIfDue();
        break;
      case "context":
        this.context = event.tokens;
        if (event.tokens < this.compactAt) this.compactionAsked = false;
        this.compactIfDue();
        break;
      case "permission":
        this.permissions.add(event.request.id);
        this.emit({ type: "permission", request: event.request });
        break;
      case "permission-closed":
        this.closePermission(event.id);
        break;
      case "notice":
        this.emit({ type: "notice", text: event.text, takeOver: event.takeOver });
        break;
      case "step": // every turn's, a wake's too (D4)
      case "start-up-check":
      case "model":
        this.emit(event);
        break;
      case "ended":
        if (!this.ended) this.end(event.text);
        break;
    }
  }

  private async apply(choice: ModelChoice, effort?: string): Promise<void> {
    try {
      await this.driver.switchTo(choice.value, effort);
    } catch (error) {
      this.emit({ type: "notice", text: `The model could not be switched: ${(error as Error).message}`, takeOver: false });
      return;
    }
    const problem = await this.save(choice.value, effort);
    if (problem) this.emit({ type: "notice", text: `The choice was not saved for the next start: ${problem}`, takeOver: false });
  }

  private async applyWaiting(): Promise<void> {
    while (this.waiting) {
      const { choice, effort } = this.waiting;
      this.waiting = null;
      await this.apply(choice, effort);
    }
    this.emit({ type: "model-waiting", waiting: null });
    this.handle({ type: "turn-end" });
  }

  private closePermission(id: string): void {
    if (!this.permissions.delete(id)) return;
    this.emit({ type: "permission-closed", id });
    if (!this.busy) this.sendNext();
  }

  private sendNext(): void {
    if (this.ended || this.busy || this.permissions.size > 0) return;
    const next = this.queued.shift();
    if (!next) return;
    this.emit({ type: "delivered", id: next.id });
    void this.deliver(next.text);
  }

  private end(text: string): void {
    this.ended = true;
    this.emit({ type: "notice", text, takeOver: false });
    this.emit({ type: "state", state: "ended" });
  }
}
