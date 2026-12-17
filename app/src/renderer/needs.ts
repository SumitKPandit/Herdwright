// The Needs-you pane's state, without the DOM: the open cards, the Later pile (kept in storage, Q13) and the
// permission cards.
import { answerMessage, approveMessage } from "../shared/messages.ts";
import type { NeedsItem, PermissionRequest } from "../shared/types.ts";

export type Store = { getItem(key: string): string | null; setItem(key: string, value: string): void };
export type Card = NeedsItem & { key: string; sent: boolean; reply: string | null };

export type Action = "Send" | "Approve" | "Open PR" | "Later" | "Allow" | "Deny";

export const LATER_KEY = "herdwright-app-later";

const QUESTION = /^(Q\d+)\b/;

/** A question is known by its number; anything else by its task and kind (one of each per task on the board). */
export function cardKey(item: NeedsItem): string {
  const question = item.kind === "question" ? QUESTION.exec(item.text) : null;
  return question ? question[1] : `${item.task} ${item.kind}`;
}

/** A card's text as it is shown: a question's "Q<n> (<owner>):" lead taken off its words (design F5). */
export function questionParts(card: NeedsItem): { number: string | null; owner: string | null; text: string } {
  const lead = card.kind === "question" ? /^(Q\d+)\s+(?:\(([^)]+)\):?\s*)?/.exec(card.text) : null;
  return lead ? { number: lead[1], owner: lead[2] ?? null, text: card.text.slice(lead[0].length) } : { number: null, owner: null, text: card.text };
}

/** How long ago `since` (the board's local "YYYY-MM-DD HH:MM") was. */
export function age(since: string, now: Date): string {
  const minutes = Math.floor((now.getTime() - new Date(since.replace(" ", "T")).getTime()) / 60000);
  if (minutes < 1) return "just now";
  if (minutes < 60) return `${minutes} min ago`;
  if (minutes < 24 * 60) return `${Math.floor(minutes / 60)} h ago`;
  return `${Math.floor(minutes / (24 * 60))} d ago`;
}

const oldestFirst = (a: Card, b: Card) => a.since.localeCompare(b.since);

export class NeedsModel {
  private readonly store: Store | null;
  private cards: Card[] = [];
  private readonly putOffKeys: Set<string>;
  private readonly asks: PermissionRequest[] = [];
  private read = false;

  constructor(store: Store | null) {
    this.store = store;
    this.putOffKeys = new Set(this.load());
  }

  /** The board's items, polled. A card keeps its sent state and reply; a put-off key whose item is gone is dropped.
   *  Returns the arrivals: keys the read before did not list (none on the first read, T453 Q1320). */
  update(items: NeedsItem[]): number {
    const before = new Map(this.cards.map((c) => [c.key, c]));
    this.cards = items.map((item) => {
      const key = cardKey(item);
      return { ...item, key, sent: before.get(key)?.sent ?? false, reply: before.get(key)?.reply ?? null };
    });
    const listed = new Set(this.cards.map((c) => c.key));
    for (const key of this.putOffKeys) if (!listed.has(key)) this.putOffKeys.delete(key);
    this.save();
    const arrivals = this.read ? [...listed].filter((key) => !before.has(key)).length : 0;
    this.read = true;
    return arrivals;
  }

  get open(): Card[] {
    return this.cards.filter((c) => !this.putOffKeys.has(c.key)).sort(oldestFirst);
  }

  get later(): Card[] {
    return this.cards.filter((c) => this.putOffKeys.has(c.key)).sort(oldestFirst);
  }

  get permissions(): PermissionRequest[] {
    return [...this.asks];
  }

  /** The message to send for an answer, or why it cannot be sent. */
  answer(key: string, text: string): { send: string } | { problem: string } {
    const answer = text.trim();
    if (!answer) return { problem: "Write an answer first." };
    const card = this.card(key);
    if (!card || card.kind !== "question" || !QUESTION.test(key)) return { problem: "This card takes no answer." };
    card.sent = true;
    return { send: answerMessage(key, answer) };
  }

  /** The message for a card was not sent: the card takes its actions back (review S1575). */
  notSent(key: string): void {
    const card = this.card(key);
    if (card) card.sent = false;
  }

  approve(key: string): string {
    const card = this.card(key)!;
    card.sent = true;
    return approveMessage(card.task ?? "");
  }

  link(key: string): string | null {
    return this.card(key)?.url ?? null;
  }

  /** The card's buttons, in order: the view draws exactly these. */
  actions(key: string): Action[] {
    if (this.asks.some((p) => p.id === key)) return ["Allow", "Deny"];
    const card = this.card(key);
    if (!card || card.sent) return [];
    const first: Action[] = card.kind === "question" ? ["Send"] : card.kind === "plan awaiting approval" ? ["Approve"]
      : card.kind === "ready for review" && card.url ? ["Open PR"] : [];
    return [...first, "Later"];
  }

  /** Every item waiting on the user, put off or not, and the permission requests: the Dock badge (T453 Q1367). */
  get waiting(): number {
    return this.cards.length + this.asks.length;
  }

  /** Nothing open, put off or asking: the pane may say nothing needs the user. */
  get empty(): boolean {
    return this.cards.length + this.asks.length === 0;
  }

  putOff(key: string): void {
    this.putOffKeys.add(key);
    this.save();
  }

  reopen(key: string): void {
    this.putOffKeys.delete(key);
    this.save();
  }

  /** The coordinator's turn ended: a sent card still listed opens again, with its last reply. */
  turnEnded(lastReply: string | null): void {
    for (const card of this.cards) {
      if (!card.sent) continue;
      card.sent = false;
      card.reply = lastReply;
    }
  }

  addPermission(request: PermissionRequest): void {
    this.asks.push(request);
  }

  closePermission(id: string): void {
    const at = this.asks.findIndex((p) => p.id === id);
    if (at >= 0) this.asks.splice(at, 1);
  }

  private card(key: string): Card | undefined {
    return this.cards.find((c) => c.key === key);
  }

  private load(): string[] {
    try {
      const keys = JSON.parse(this.store?.getItem(LATER_KEY) ?? "[]");
      return Array.isArray(keys) ? keys.filter((k) => typeof k === "string") : [];
    } catch {
      return []; // storage refused or held something else: the pile starts empty
    }
  }

  private save(): void {
    try {
      this.store?.setItem(LATER_KEY, JSON.stringify([...this.putOffKeys]));
    } catch {
      // not remembered across a restart; the pile still works in this window
    }
  }
}
