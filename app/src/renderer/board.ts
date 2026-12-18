// The board in the window and a task's detail, without the DOM (T427): the stages as `/board.json` gives them, the
// tasks in progress, the stages opened past their first cards, and the task whose detail is open.
import type { BoardCard, BoardColumn } from "./activity.ts";
import type { NeedsItem } from "../shared/types.ts";
import type { Worker } from "../shared/types.ts";

/** The stages counted as in progress on the Board row (T427 Q2a); keep in step with `bin/lib/hw/status.py: BOARD_COLUMNS`. */
export const IN_PROGRESS_STAGES = ["Planning", "Building", "Verifying", "Reviewing"];
const CARDS_SHOWN = 5; // as board/index.html's CARD_LIMIT

export type StageView = { cards: BoardCard[]; button: string | null; older: string | null };
export type TaskDetail = { task: string; title: string; stage: string; sessions: Worker[]; shown: Worker | null; questions: NeedsItem[] };

export class BoardModel {
  stages: BoardColumn[] = [];
  updated = "";
  task: string | null = null; // the task whose detail is open, else the stages show
  private session: string | null = null; // the session whose screen the detail shows, once one is clicked
  private readonly opened = new Set<string>();

  /** The board was read; a task no longer on it closes its detail. */
  update(stages: BoardColumn[], updated = ""): void {
    this.stages = stages;
    this.updated = updated;
    if (this.task && !this.find(this.task)) this.back();
  }

  inProgress(): number {
    return this.stages.filter((s) => IN_PROGRESS_STAGES.includes(s.name)).reduce((sum, s) => sum + s.cards.length, 0);
  }

  /** A stage's cards as shown: the first five and "+N more", or all of them and "Show fewer" (board/index.html: limited). */
  stage(stage: BoardColumn): StageView {
    const isOpen = this.opened.has(stage.name);
    const hidden = isOpen ? 0 : Math.max(stage.cards.length - CARDS_SHOWN, 0);
    const button = isOpen ? "Show fewer" : hidden ? `+${hidden + stage.more} more` : null;
    return {
      cards: hidden ? stage.cards.slice(0, CARDS_SHOWN) : stage.cards,
      button,
      older: stage.more && (!hidden || isOpen) ? `+${stage.more} older` : null,
    };
  }

  toggle(stage: string): void {
    if (!this.opened.delete(stage)) this.opened.add(stage);
  }

  open(task: string): void {
    this.task = task;
    this.session = null;
  }

  back(): void {
    this.task = null;
    this.session = null;
  }

  showSession(session: string): void {
    this.session = session;
  }

  /** The open task's detail: its stage, its running and waiting sessions, its questions; null when none is open. */
  detail(workers: Worker[], needs: NeedsItem[]): TaskDetail | null {
    const found = this.task ? this.find(this.task) : null;
    if (!found) return null;
    const sessions = workers.filter((w) => w.task === found.card.task);
    return {
      task: found.card.task,
      title: found.card.title,
      stage: found.stage,
      sessions,
      shown: sessions.find((w) => w.session === this.session) ?? sessions[0] ?? null,
      questions: needs.filter((c) => c.task === found.card.task && c.kind === "question"),
    };
  }

  private find(task: string): { card: BoardCard; stage: string } | null {
    for (const stage of this.stages) {
      const card = stage.cards.find((c) => c.task === task);
      if (card) return { card, stage: stage.name };
    }
    return null;
  }
}

/** An open question's words, its "Q<n> (<owner>):" lead taken off (design F5). */
export function questionWords(item: NeedsItem): string {
  return item.text.replace(/^Q\d+\s+(?:\([^)]+\):?\s*)?/, "");
}
