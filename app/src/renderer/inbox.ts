// The window's list (layout C) without the DOM: its rows, what is selected, the conversation's new-reply mark, the
// count of what waits on the user (T434: items come in the conversation, the count says how many) and whether the list
// is hidden. Workers come from /workers.json.
import type { BoardModel } from "./board.ts";
import type { FaceOf } from "./face-look.ts";
import type { NeedsItem, Worker } from "../shared/types.ts";
import { WORDS as TEAM_CHAT_WORDS } from "./team-chat-words.ts";
import { ACTIVITY, SIDEBAR } from "./team-words.ts";

export type Store = { getItem(key: string): string | null; setItem(key: string, value: string): void };

/** A row's key: "conversation", "board" or "worker:<session>"; or "team", the row under Board, or "settings", the entry in the list's foot. */
export type RowKey = string;
export type Row = { key: RowKey; title: string; meta: string[]; waiting?: boolean; new?: boolean; face?: FaceOf };
export type Sections = { conversation: Row; board: Row; workers: Row[]; count: string | null };

/** How long a new worker question waits unseen, so the coordinator can answer its own first (T476 D1, Q1430). */
export const HOLD_MS = 2 * 60_000;

export const LIST_HIDDEN_KEY = "herdwright-app-list-hidden";
export const CONVERSATION = "conversation";
export const BOARD = "board";
export const SETTINGS = "settings"; // the entry in the list's foot: selected like a row, never handed on, no section
export const TEAM = "team"; // the Team row under Board: the same, never handed on, no section (T488)
export const TEAM_CHAT = "team-chat"; // the Team chat row under Team, listed in team mode only: the same, never handed on (T501)

export const WORKER_STATES: Record<string, string> = { running: "working", waiting_user: "waits on you" };

export const firstLine = (text: string) =>
  text
    .split("\n")
    .map((l) =>
      l
        .replace(/^\s*(#+|[*>-]|\d+\.)\s+/, "")
        .replace(/[*_`]/g, "")
        .trim(),
    )
    .find(Boolean) ?? "";

/** The count's words, or null when nothing waits (T434 D2: hidden at 0). */
export function needsLabel(count: number): string | null {
  return count ? `${count} ${count === 1 ? "needs" : "need"} you` : null;
}

/** An item's identity across board reads: a question by its Q-id, anything else by its task and kind. */
function itemKey(item: NeedsItem): string {
  const question = item.kind === "question" ? /^(Q\d+)\b/.exec(item.text) : null;
  return question ? question[1] : `${item.task} ${item.kind}`;
}

export class InboxModel {
  private readonly board: BoardModel;
  private readonly store: Store | null;
  private workers: Worker[] = [];
  private teamMode = false; // `/board.json` `team_mode`: the heading says Teammates and the Team chat row is listed (T501)
  private opened = false;
  private preview = "";
  private unread = false;
  private count = 0;
  private seen: Set<string> | null = null; // the items' keys at the last board read; null before the first
  private held = new Map<string, number>(); // a new question's key to when it first showed, until its hold ends
  shown: NeedsItem[] = []; // the board's items less the held questions: a task's open questions (T427)
  private asks = 0;
  selected: RowKey = CONVERSATION;
  listHidden: boolean;

  constructor(store: Store | null, board: BoardModel) {
    this.board = board;
    this.store = store;
    try {
      this.listHidden = store?.getItem(LIST_HIDDEN_KEY) === "true";
    } catch {
      this.listHidden = false; // storage refused: the list is shown
    }
  }

  /** The board was read: how many items wait on the user (`/board.json` `needs_count`), and its items.
   *  Returns the arrivals: items the read before did not list (none on the first read, T453 Q1320). A new question
   *  is held instead: unshown and uncounted until HOLD_MS after it first showed, an arrival then if still listed, and
   *  never seen at all if answered within it (T476 D1-D3). */
  boardRead(count: number, items: NeedsItem[], now = Date.now()): number {
    this.opened = true;
    const byKey = new Map(items.map((item) => [itemKey(item), item]));
    const keys = new Set(byKey.keys());
    for (const key of this.held.keys()) if (!keys.has(key)) this.held.delete(key); // answered within its hold
    let arrivals = 0;
    for (const [key, item] of byKey) {
      const since = this.held.get(key);
      if (since !== undefined && now - since >= HOLD_MS) {
        this.held.delete(key);
        arrivals++;
      } else if (since === undefined && this.seen && !this.seen.has(key)) {
        if (item.kind === "question") this.held.set(key, now);
        else arrivals++;
      }
    }
    this.seen = keys;
    this.shown = items.filter((item) => !this.held.has(itemKey(item)));
    // needs_count counts a question under its task's plan awaiting approval with the plan (status.py one_per_plan)
    const planned = new Set(items.filter((item) => item.kind === "plan awaiting approval").map((item) => item.task));
    this.count = count - items.filter((item) => this.held.has(itemKey(item)) && !planned.has(item.task)).length;
    return arrivals;
  }

  /** How many permission requests are open: the badge counts them too (T453 Q1367). */
  permissionsOpen(count: number): void {
    this.asks = count;
  }

  /** Everything waiting on the user: the Dock badge. */
  get waiting(): number {
    return this.count + this.asks;
  }

  workersRead(rows: Worker[]): void {
    this.workers = rows;
    this.changed();
  }

  teamModeRead(on: boolean): void {
    this.teamMode = on;
    this.changed();
  }

  /** The heading over the running sessions. */
  get heading(): string {
    return (this.teamMode ? SIDEBAR.on : SIDEBAR.off).heading;
  }

  /** The Team chat row, or null with team mode off (no task has a thread then). */
  get teamChat(): Row | null {
    return this.teamMode ? { key: TEAM_CHAT, title: TEAM_CHAT_WORDS.title, meta: [] } : null;
  }

  /** The note under the heading: while reading, or when no session runs; null when there are rows. */
  workersNote(read: boolean): string | null {
    const words = this.teamMode ? SIDEBAR.on : SIDEBAR.off;
    return !read ? words.reading : this.workers.length ? null : words.nobody;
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

  /** A reply: a wake turn's goes to the activity log and marks nothing; any other marks the row unless it is open (Q10). */
  reply(text: string, wake: boolean): void {
    if (wake) return;
    this.preview = firstLine(text) || this.preview;
    if (this.selected !== CONVERSATION) this.unread = true;
  }

  hideList(): void {
    this.remember(true);
  }

  showList(): void {
    this.remember(false);
  }

  sections(): Sections {
    return {
      conversation: { key: CONVERSATION, title: "Conversation", meta: this.preview ? [this.preview] : [], new: this.unread }, // the name is at the list's top only (Q1205)
      board: { key: BOARD, title: "Board", meta: this.opened ? [this.inProgress()] : [] },
      workers: this.workerRows(),
      count: needsLabel(this.count),
    };
  }

  /** Today's worker rows; in team mode a teammate's session is a row with their picture, name, activity and task, listed before the sessions with no teammate. */
  private workerRows(): Row[] {
    const waiting = (w: Worker) => w.state === "waiting_user";
    const worker = (w: Worker): Row => ({
      key: `worker:${w.session}`,
      title: `${w.task} ${w.title}`,
      meta: [w.session, w.hat, WORKER_STATES[w.state] ?? w.state],
      waiting: waiting(w),
    });
    if (!this.teamMode) return this.workers.map(worker);
    const teammate = (w: Worker): Row => ({
      key: `worker:${w.session}`,
      title: w.teammate ?? "",
      meta: [`${ACTIVITY[w.hat] ?? w.hat} · ${w.task} ${w.title}`, ...(waiting(w) ? [WORKER_STATES[w.state]] : [])],
      face: { name: w.teammate ?? "", colour: w.colour ?? null, face: w.face ?? null, face_image: w.face_image ?? null },
      waiting: waiting(w),
    });
    return [...this.workers.filter((w) => w.teammate).map(teammate), ...this.workers.filter((w) => !w.teammate).map(worker)];
  }

  private listed(key: RowKey): boolean {
    if (key.startsWith("worker:")) return this.workers.some((w) => `worker:${w.session}` === key);
    if (key === TEAM_CHAT) return this.teamMode;
    return key === CONVERSATION || key === BOARD || key === TEAM || key === SETTINGS;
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
