// The Needs-you pane's state, without the DOM: the open cards, the Later pile (kept in storage, Q13) and the
// permission cards.
import type { NeedsItem, PermissionRequest } from "../shared/types.ts";

export type Store = { getItem(key: string): string | null; setItem(key: string, value: string): void };
export type Card = NeedsItem & { key: string; sent: boolean; reply: string | null };

export const LATER_KEY = "herdwright-app-later";

export function cardKey(item: NeedsItem): string {
  throw new Error("not built yet");
}

export function age(since: string, now: Date): string {
  throw new Error("not built yet");
}

export class NeedsModel {
  constructor(store: Store | null) {
    throw new Error("not built yet");
  }

  /** The board's items, polled. */
  update(items: NeedsItem[]): void {
    throw new Error("not built yet");
  }

  get open(): Card[] {
    throw new Error("not built yet");
  }

  get later(): Card[] {
    throw new Error("not built yet");
  }

  get permissions(): PermissionRequest[] {
    throw new Error("not built yet");
  }

  /** The message to send for an answer, or why it cannot be sent. */
  answer(key: string, text: string): { send: string } | { problem: string } {
    throw new Error("not built yet");
  }

  approve(key: string): string {
    throw new Error("not built yet");
  }

  link(key: string): string | null {
    throw new Error("not built yet");
  }

  actions(key: string): string[] {
    throw new Error("not built yet");
  }

  putOff(key: string): void {
    throw new Error("not built yet");
  }

  reopen(key: string): void {
    throw new Error("not built yet");
  }

  /** The coordinator's turn ended: a sent card still listed opens again, with its last reply. */
  turnEnded(lastReply: string | null): void {
    throw new Error("not built yet");
  }

  addPermission(request: PermissionRequest): void {
    throw new Error("not built yet");
  }

  closePermission(id: string): void {
    throw new Error("not built yet");
  }
}
