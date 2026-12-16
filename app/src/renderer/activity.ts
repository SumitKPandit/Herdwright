// The quiet activity log without the DOM (plan T422, Story 3, Q2a and Q11): a wake turn's reply goes to the log, not
// the chat; the log entries since the user last wrote fold into one line; a task newly in the board's Done column is
// one line in the chat. Kept only while the window is open.
/** A task's card as `/board.json` gives it (`bin/hw: board_card`). */
export type BoardCard = { task: string; title: string; ticket: string | null; marks: string[]; running: boolean; tokens: string | null; not_counted: string | null };
/** A stage column as `/board.json` gives it (`bin/hw: board_data`); only Done is finished and has `more`. */
export type BoardColumn = { name: string; finished: boolean; more: number; cards: BoardCard[] };
export type ActivityEntry = { text: string; time: Date };
export type ActivityGroup = { entries: ActivityEntry[] };

export class ActivityModel {
  readonly groups: ActivityGroup[] = [];
  private open: ActivityGroup | null = null; // the group new entries join, until the user writes
  private wake = false;
  private started = new Date();
  private entry: ActivityEntry | null = null; // this turn's entry: one per turn
  private finished: Set<string> | null = null; // tasks seen in Done; null until the first poll

  turnStarted(wake: boolean, time = new Date()): void {
    this.wake = wake;
    this.started = time;
    this.entry = null;
  }

  /** A reply of the current turn: null when it belongs in the chat, else the log group it joined. */
  reply(text: string): ActivityGroup | null {
    if (!this.wake) return null;
    if (!this.open) this.groups.push((this.open = { entries: [] }));
    if (this.entry) this.entry.text += `\n\n${text}`;
    else this.open.entries.push((this.entry = { text, time: this.started }));
    return this.open;
  }

  /** The user wrote: the next log entry starts a new line; the earlier one stays as it was. */
  userSent(): void {
    this.open = null;
  }

  /** The chat lines for tasks newly in a finished column; those there at the first poll add none. */
  done(columns: BoardColumn[]): string[] {
    const cards = columns.filter((c) => c.finished).flatMap((c) => c.cards);
    const first = this.finished === null;
    const seen = (this.finished ??= new Set());
    const fresh = cards.filter((c) => !seen.has(c.task));
    for (const card of fresh) seen.add(card.task);
    return first ? [] : fresh.map((c) => `${c.task} is done: ${c.title}`);
  }

  fold(group: ActivityGroup): { label: string; count: string; from: string; to: string } {
    const n = group.entries.length;
    return { label: "While you were away", count: `${n} update${n === 1 ? "" : "s"}`,
      from: clock(group.entries[0].time), to: clock(group.entries[n - 1].time) };
  }
}

export const clock = (time: Date) => `${String(time.getHours()).padStart(2, "0")}:${String(time.getMinutes()).padStart(2, "0")}`;
