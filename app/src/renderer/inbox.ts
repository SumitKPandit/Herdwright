// The window's list (layout C) without the DOM: its sections, what is selected, the conversation's new-reply mark and
// whether the list is hidden. Cards and permissions come from NeedsModel, workers from /workers.json.
import type { BoardModel } from "./board.ts";
import { age, questionParts, type Card, type NeedsModel, type Store } from "./needs.ts";
import type { Worker } from "../shared/types.ts";

/** A row's key: "conversation", "board", "card:<card key>", "permission:<id>" or "worker:<session>". */
export type RowKey = string;
export type Row = { key: RowKey; title: string; meta: string[]; age?: string; accent?: boolean; waiting?: boolean; new?: boolean; number?: string };
export type Sections = { needs: Row[]; needsNote: string | null; later: Row[]; conversation: Row; board: Row; workers: Row[]; waiting: number };

export const LIST_HIDDEN_KEY = "herdwright-app-list-hidden";
export const CONVERSATION = "conversation";
export const BOARD = "board";

const KINDS: Record<string, string> = {
  question: "question", "plan awaiting approval": "plan to approve", "ready for review": "ready for review", "waiting on you": "waits on you",
};
export const WORKER_STATES: Record<string, string> = { running: "working", waiting_user: "waits on you" };

export const firstLine = (text: string) => text.split("\n").map((l) => l.replace(/^\s*(#+|[*>-]|\d+\.)\s+/, "").replace(/[*_`]/g, "").trim()).find(Boolean) ?? "";

export class InboxModel {
  private readonly needs: NeedsModel;
  private readonly board: BoardModel;
  private readonly store: Store | null;
  private readonly assistant: string;
  private workers: Worker[] = [];
  private opened = false;
  private preview = "";
  private unread = false;
  selected: RowKey = CONVERSATION;
  listHidden: boolean;

  constructor(needs: NeedsModel, store: Store | null, assistant: string, board: BoardModel) {
    this.needs = needs;
    this.board = board;
    this.store = store;
    this.assistant = assistant;
    try {
      this.listHidden = store?.getItem(LIST_HIDDEN_KEY) === "true";
    } catch {
      this.listHidden = false; // storage refused: the list is shown
    }
  }

  /** The board was read (NeedsModel updated). The window's first read selects the first card (Q5). */
  boardRead(): void {
    if (!this.opened) {
      this.opened = true;
      const first = this.needs.open[0];
      if (first) this.selected = `card:${first.key}`;
    }
    this.changed();
  }

  workersRead(rows: Worker[]): void {
    this.workers = rows;
    this.changed();
  }

  /** Something the list shows changed: a selected item that is gone hands the selection to the conversation (O1). */
  changed(): void {
    if (!this.listed(this.selected)) this.selected = CONVERSATION;
  }

  /** Selecting the Board row shows the stages, from a task's detail too (T427 Q4b). */
  select(key: RowKey): void {
    this.selected = key;
    if (key === CONVERSATION) this.unread = false;
    if (key === BOARD) this.board.back();
  }

  /** A card selected from elsewhere (a Later row, a task's detail): one in Later goes back to Needs you first. */
  selectCard(cardKey: string): void {
    if (this.needs.later.some((c) => c.key === cardKey)) this.needs.reopen(cardKey);
    this.select(`card:${cardKey}`);
  }

  /** The user answered, approved, put off or allowed the item: the next card, else the conversation (Q9). */
  acted(key: RowKey): void {
    const all = [...this.needs.open, ...this.needs.later].sort((a, b) => a.since.localeCompare(b.since));
    const waiting = (c: Card) => !c.sent && this.needs.open.includes(c) && `card:${c.key}` !== key;
    const at = all.findIndex((c) => `card:${c.key}` === key);
    const next = all.slice(at + 1).find(waiting) ?? all.find(waiting);
    this.select(next ? `card:${next.key}` : CONVERSATION);
  }

  /** A reply: a wake turn's goes to the activity log and marks nothing; any other marks the row unless it is open (Q10). */
  reply(text: string, wake: boolean): void {
    if (wake) return;
    this.preview = firstLine(text) || this.preview;
    if (this.selected !== CONVERSATION) this.unread = true;
  }

  /** The worker on a card's task, for "See the worker's screen". */
  workerFor(key: RowKey): RowKey | null {
    const card = this.needs.open.concat(this.needs.later).find((c) => `card:${c.key}` === key);
    const worker = card && this.workers.find((w) => w.task === card.task);
    return worker ? `worker:${worker.session}` : null;
  }

  hideList(): void {
    this.remember(true);
  }

  showList(): void {
    this.remember(false);
  }

  sections(now: Date): Sections {
    const { open, later, permissions } = this.needs;
    const card = (c: Card): Row => {
      const { number, owner, text } = questionParts(c);
      return { key: `card:${c.key}`, title: firstLine(text), meta: [c.task ?? "", KINDS[c.kind] ?? c.kind, owner ?? ""].filter(Boolean),
        age: age(c.since, now), ...(number ? { number } : {}) };
    };
    const needs = [
      ...permissions.map((p): Row => ({ key: `permission:${p.id}`, title: `${this.assistant} wants to use ${p.tool}`, meta: ["permission"], accent: true })),
      ...open.map(card),
    ];
    return {
      needs,
      needsNote: !this.opened ? "Reading the board…" : needs.length ? null : "Nothing. You are free.",
      later: later.map(card),
      conversation: { key: CONVERSATION, title: "Conversation", meta: this.preview ? [this.preview] : [], new: this.unread }, // the name is at the list's top only (Q1205)
      board: { key: BOARD, title: "Board", meta: this.opened ? [this.inProgress()] : [] },
      workers: this.workers.map((w) => ({
        key: `worker:${w.session}`, title: `${w.task} ${w.title}`, meta: [w.session, w.hat, WORKER_STATES[w.state] ?? w.state],
        waiting: w.state === "waiting_user",
      })),
      waiting: needs.length,
    };
  }

  private listed(key: RowKey): boolean {
    const [kind, id] = [key.slice(0, key.indexOf(":")), key.slice(key.indexOf(":") + 1)];
    if (kind === "card") return this.needs.open.concat(this.needs.later).some((c) => c.key === id);
    if (kind === "permission") return this.needs.permissions.some((p) => p.id === id);
    if (kind === "worker") return this.workers.some((w) => w.session === id);
    return key === CONVERSATION || key === BOARD;
  }

  private inProgress(): string {
    const count = this.board.inProgress();
    return count ? `${count} in progress` : "Nothing in progress"; // T427 Q2, Q2a
  }

  private remember(hidden: boolean): void {
    this.listHidden = hidden;
    try {
      this.store?.setItem(LIST_HIDDEN_KEY, String(hidden));
    } catch {
      // not remembered across a restart; the list still hides in this window
    }
  }
}

/** The heading of a message waiting to be delivered, and why it waits (Q8, Q1197). */
export function waitingHeading(assistant: string, permissionOpen: boolean): string {
  return permissionOpen ? `You · waits until you answer ${assistant}’s permission request` : `You · waits until ${assistant} finishes this turn`;
}

/** Said when a message cannot be sent because the coordinator has stopped (T417 QA H1: no promise that reopening helps). */
export function notSentNotice(assistant: string): string {
  return `Not sent: ${assistant} has stopped. Your message is back in the box.`;
}

/** Coordinator events that arrive before the window listens are kept and replayed (T417 review S1564). */
export class EarlyEvents<T> {
  private kept: T[] = [];
  private listener: ((event: T) => void) | null = null;

  push(event: T): void {
    if (this.listener) this.listener(event);
    else this.kept.push(event);
  }

  listen(listener: (event: T) => void): void {
    this.listener = listener;
    for (const event of this.kept.splice(0)) listener(event);
  }
}
