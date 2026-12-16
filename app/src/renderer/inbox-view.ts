// The window (layout C): the list on the left, the selected item in the content area. The rules live in InboxModel
// and NeedsModel; this polls the board, draws the rows and shows the conversation, a card or a worker's screen.
import type { BoardColumn } from "./activity.ts";
import { api, byId, element, type ShownEvent } from "./api.ts";
import { BoardModel } from "./board.ts";
import { BoardView } from "./board-view.ts";
import { ChatView } from "./chat.ts";
import { BOARD, CONVERSATION, InboxModel, type Row } from "./inbox.ts";
import { NeedsModel, type Store } from "./needs.ts";
import { CardView } from "./needs-view.ts";
import { WorkerScreen } from "./workers-view.ts";
import { WorkersModel } from "./workers.ts";
import type { NeedsItem, Worker } from "../shared/types.ts";

const POLL_MS = 5000;
const STATES = { starting: "Starting", working: "Working", idle: "Idle", ended: "Stopped" } as const;
const WAITING_ON_PERMISSION = "Waiting on your permission";
const WAITING_SHORT = "Waiting on you"; // the list's narrow top; the full words on hover and in the header (design N1)

export class InboxView {
  private readonly assistant: string;
  private readonly needs: NeedsModel;
  private readonly model: InboxModel;
  private readonly chat: ChatView;
  private readonly cards: CardView;
  private readonly board = new BoardModel();
  private readonly boardView: BoardView;
  private readonly screen = new WorkerScreen();
  private readonly workers = new WorkersModel();
  private workersRead = false;
  private state: keyof typeof STATES = "starting";
  private drawnList = ""; // what the list last drew: a poll that changes nothing redraws nothing (keeps hover and focus)
  private drawnContent = "";
  private problems: Record<"board" | "workers", string | null> = { board: null, workers: null };
  private menuSays: boolean | null = null; // what the View menu item last said: list shown or hidden

  constructor(assistant: string) {
    this.assistant = assistant;
    let store: Store | null = null;
    try {
      store = localStorage;
    } catch {
      // no storage: the Later pile and the hidden list live for this window only
    }
    this.needs = new NeedsModel(store);
    this.model = new InboxModel(this.needs, store, assistant, this.board);
    this.chat = new ChatView(assistant, {
      reply: (text, wake) => { this.model.reply(text, wake); this.draw(); },
      showPermission: () => this.select(this.needs.permissions[0] ? `permission:${this.needs.permissions[0].id}` : CONVERSATION),
    });
    this.cards = new CardView(assistant, this.needs, {
      acted: (key) => { this.model.acted(key); this.draw(); },
      select: (key) => this.select(key),
    });
    this.boardView = new BoardView(this.board, {
      changed: () => this.draw(),
      selectCard: (key) => { this.model.selectCard(key); this.draw(); },
    });
    for (const id of ["assistant", "strip-assistant"]) byId(id).textContent = assistant;
    byId("hide-list").addEventListener("click", () => this.toggleList());
    byId("show-list").addEventListener("click", () => this.toggleList());
    byId("strip-needs").addEventListener("click", () => this.toggleList());
    api.onToggleList(() => this.toggleList());
    void this.pollBoard();
    void this.pollWorkers();
    setInterval(() => void this.pollBoard(), POLL_MS);
    setInterval(() => void this.pollWorkers(), POLL_MS);
    this.draw();
  }

  /** The coordinator's events: the chat's turns, its state, its permission requests and its turn's end. */
  async coordinatorEvent(event: ShownEvent): Promise<void> {
    this.chat.show(event);
    if (event.type === "permission") this.needs.addPermission(event.request);
    else if (event.type === "permission-closed") this.needs.closePermission(event.id);
    else if (event.type === "state") {
      this.state = event.state;
      if (event.state === "idle") {
        await this.pollBoard(); // a card the turn answered leaves first, so it does not flash open again
        this.needs.turnEnded(this.chat.lastReply);
      }
    } else return;
    this.chat.permissions(this.needs.permissions.length > 0);
    this.model.changed();
    this.draw();
  }

  private stateWords(): string {
    return this.needs.permissions.length ? WAITING_ON_PERMISSION : STATES[this.state];
  }

  private async pollBoard(): Promise<void> {
    const answer = await api.board("/board.json");
    this.problems.board = answer.ok ? null : answer.problem;
    if (!answer.ok) return this.draw();
    const board = JSON.parse(answer.body) as { updated?: string; needs_input: NeedsItem[]; columns?: BoardColumn[] };
    this.needs.update(board.needs_input);
    this.board.update(board.columns ?? [], board.updated);
    this.chat.boardRead(board.columns ?? []);
    this.model.boardRead();
    this.draw();
  }

  private async pollWorkers(): Promise<void> {
    const answer = await api.board("/workers.json");
    this.problems.workers = answer.ok ? null : answer.problem;
    if (answer.ok) {
      this.workers.update(JSON.parse(answer.body) as Worker[]);
      this.workersRead = true;
      this.model.workersRead(this.workers.rows);
    }
    this.draw();
  }

  private select(key: string): void {
    this.model.select(key);
    this.draw();
  }

  private toggleList(): void {
    if (this.model.listHidden) this.model.showList();
    else this.model.hideList();
    this.draw();
  }

  private draw(): void {
    const sections = this.model.sections(new Date());
    const state = this.stateWords();
    for (const id of ["state", "strip-state"]) {
      byId(id).textContent = id === "state" && state === WAITING_ON_PERMISSION ? WAITING_SHORT : state;
      byId(id).title = state;
      byId(id).classList.toggle("waiting", state === WAITING_ON_PERMISSION);
    }
    const hidden = this.model.listHidden;
    byId("main").classList.toggle("list-hidden", hidden);
    byId("strip").hidden = !hidden; // with the list hidden, the content header holds the logo, the name and the state
    byId("show-list").hidden = !hidden;
    const strip = byId<HTMLButtonElement>("strip-needs");
    strip.hidden = !hidden || sections.waiting === 0;
    strip.textContent = `Needs you (${sections.waiting})`;
    if (this.menuSays !== !hidden) api.listShown((this.menuSays = !hidden));

    const list = JSON.stringify([sections, this.model.selected, this.problems, this.workersRead]);
    if (list !== this.drawnList) {
      this.drawnList = list;
      this.drawList(sections);
    }
    this.drawContent();
  }

  private drawList(sections: ReturnType<InboxModel["sections"]>): void {
    this.note("needs-note", this.problems.board, sections.needsNote);
    this.note("workers-note", this.problems.workers, !this.workersRead ? "Reading workers…" : this.workers.rows.length ? null : "No worker is running.");
    byId("needs-rows").replaceChildren(...sections.needs.map((r) => this.row(r)));
    byId("later").hidden = sections.later.length === 0;
    byId("later-rows").replaceChildren(...sections.later.map((r) => this.row(r, true)));
    byId("conversation-rows").replaceChildren(this.row(sections.conversation));
    byId("board-rows").replaceChildren(this.row(sections.board));
    byId("worker-rows").replaceChildren(...sections.workers.map((r) => this.row(r)));
  }

  /** A section's note: what broke reading the board, else its empty or loading words, else nothing. */
  private note(id: string, problem: string | null, text: string | null): void {
    const note = byId(id);
    note.className = problem ? "state-note error" : "state-note";
    note.textContent = problem ? `The board is not answering: ${problem}. Retrying.` : text ?? "";
    note.hidden = !problem && text === null;
  }

  private row(row: Row, later = false): HTMLLIElement {
    const item = element("li");
    const button = element("button", ["row", row.accent ? "permission" : "", row.new ? "new" : ""].filter(Boolean).join(" "));
    button.type = "button";
    button.title = row.title;
    if (row.key === this.model.selected) button.setAttribute("aria-current", "true");
    const meta = element("span", "meta");
    row.meta.forEach((part, i) => meta.append(element("span", row.waiting && i === row.meta.length - 1 ? "waiting" : undefined, part)));
    button.append(element("span", "title", row.title), meta);
    if (row.age) button.append(element("span", "age", row.age));
    button.addEventListener("click", () => {
      if (later) this.model.selectCard(row.key.slice("card:".length)); // back to Needs you, then selected
      else this.model.select(row.key);
      this.draw();
    });
    item.append(button);
    return item;
  }

  /** The selected item in the content area; redrawn only when what it shows changed (keeps the answer box as typed). */
  private drawContent(): void {
    const key = this.model.selected;
    const kind = key === CONVERSATION ? "conversation" : key === BOARD ? "board" : key.startsWith("worker:") ? "worker" : "card";
    byId("conversation").hidden = kind !== "conversation";
    byId("card-view").hidden = kind !== "card";
    byId("worker-view").hidden = kind !== "worker";
    byId("board-view").hidden = kind !== "board";
    const worker = this.workers.rows.find((w) => `worker:${w.session}` === key) ?? null;
    if (kind === "board") return this.drawBoard();
    this.screen.show(worker);
    if (kind === "conversation") {
      byId("content-title").textContent = "Conversation"; // the name is at the list's top only (Q1205)
      byId("content-meta").textContent = this.model.listHidden ? "" : this.stateWords(); // one state in the window (design F9); hidden, the bar's own says it (QA S1576 6)
      this.drawnContent = key;
      return;
    }
    if (worker) {
      byId("content-title").textContent = `${worker.session} ${worker.task} ${worker.title}`;
      byId("content-meta").textContent = `${worker.hat}, read-only`;
      this.drawnContent = key;
      return;
    }
    const card = this.needs.open.concat(this.needs.later).find((c) => `card:${c.key}` === key);
    const shown = JSON.stringify([key, card?.text, card?.sent, card?.reply, this.needs.permissions, this.model.workerFor(key)]);
    if (shown === this.drawnContent) return this.cards.refreshAge(key);
    this.drawnContent = shown;
    this.cards.show(key, this.model.workerFor(key));
  }

  /** The board or a task's detail; redrawn only when what it shows changed (keeps hover and focus, T427). */
  private drawBoard(): void {
    const detail = this.board.detail(this.workers.rows, this.needs.open.concat(this.needs.later));
    byId("content-title").textContent = detail ? `${detail.task} ${detail.title}` : "Board";
    byId("content-meta").textContent = !detail && this.board.updated ? `Updated ${this.board.updated}` : "";
    this.note("board-note", this.problems.board, this.board.stages.length ? null : "Reading the board…");
    this.screen.show(detail?.shown ?? null, byId("board-screen"));
    const shown = JSON.stringify([BOARD, detail ?? this.board.stages.map((s) => this.board.stage(s))]);
    if (shown === this.drawnContent) return;
    this.drawnContent = shown;
    this.boardView.show(detail);
  }
}
