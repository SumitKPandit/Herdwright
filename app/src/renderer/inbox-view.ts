// The window (layout C): the list on the left, the selected item in the content area. The rules live in InboxModel;
// this polls the board, draws the rows and the count of what waits on the user, and shows the conversation, the board
// or a worker's screen.
import type { BoardColumn } from "./activity.ts";
import { api, byId, element, type ShownEvent } from "./api.ts";
import { BoardModel } from "./board.ts";
import { BoardView } from "./board-view.ts";
import { ChatView } from "./chat.ts";
import { face } from "./face.ts";
import { BOARD, CONVERSATION, InboxModel, SETTINGS, TEAM, TEAM_CHAT, type Row, type Store } from "./inbox.ts";
import { pinsShown } from "./pin-model.ts";
import { SettingsView } from "./settings-view.ts";
import { WORDS } from "./settings-words.ts";
import { WORDS as TEAM_CHAT_WORDS } from "./team-chat-words.ts";
import { WORDS as TEAM_WORDS } from "./team-words.ts";
import { TeamChatView } from "./team-chat-view.ts";
import { TeamView } from "./team-view.ts";
import { WorkerScreen } from "./workers-view.ts";
import { WorkersModel } from "./workers.ts";
import { NEXT_ITEM } from "../shared/messages.ts";
import type { NeedsItem, PinChange, PinsRead, SettingsRead, Worker } from "../shared/types.ts";

const POLL_MS = 5000;

export class InboxView {
  private readonly assistant: string;
  private readonly model: InboxModel;
  private readonly chat: ChatView;
  private needs: NeedsItem[] = []; // the board's items, for a task's open questions (T427)
  private readonly board = new BoardModel();
  private teamModeOn = false; // `/board.json` `team_mode`: the Pins section of a task's detail is read only then (T509)
  private teamRead: SettingsRead | null = null; // who the open task's steps can be given to
  private pins: PinsRead | null = null;
  private pinsFor: string | null = null; // the task whose pins were last asked for
  private pinSaid: string | null = null; // the last pin change's refusal, in the command's words
  private readonly boardView: BoardView;
  private readonly settings = new SettingsView();
  private readonly team: TeamView;
  private readonly teamChat: TeamChatView;
  private readonly screen = new WorkerScreen();
  private readonly workers = new WorkersModel();
  private workersRead = false;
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
      // no storage: the hidden list lives for this window only
    }
    this.model = new InboxModel(store, this.board);
    this.chat = new ChatView(assistant, {
      reply: (text, wake) => {
        this.model.reply(text, wake);
        this.draw();
      },
    });
    this.team = new TeamView(assistant);
    this.teamChat = new TeamChatView();
    this.boardView = new BoardView(this.board, { changed: () => this.draw(), pin: (change) => void this.changePin(change) });
    for (const id of ["assistant", "strip-assistant"]) byId(id).textContent = assistant;
    byId("hide-list").addEventListener("click", () => this.toggleList());
    byId("show-list").addEventListener("click", () => this.toggleList());
    byId("settings-open").addEventListener("click", () => this.select(SETTINGS));
    for (const id of ["needs-count", "strip-count"]) byId(id).addEventListener("click", () => void this.bringNext());
    api.onToggleList(() => this.toggleList());
    void this.pollBoard();
    void this.pollWorkers();
    setInterval(() => void this.pollBoard(), POLL_MS);
    setInterval(() => void this.pollWorkers(), POLL_MS);
    this.draw();
  }

  /** The coordinator's events: the chat shows them all; a turn's end reads the board, so an answered item leaves the count. */
  async coordinatorEvent(event: ShownEvent): Promise<void> {
    this.chat.show(event);
    if (event.type === "permission") api.needsYou(1);
    if (event.type === "permission" || event.type === "permission-closed") {
      this.model.permissionsOpen(this.chat.openPermissions);
      api.waiting(this.model.waiting);
    }
    if (event.type === "state" && event.state === "idle") await this.pollBoard();
  }

  /** The count was clicked: ask for the next item, in the conversation (T434 D2). */
  private async bringNext(): Promise<void> {
    this.select(CONVERSATION);
    await api.send(NEXT_ITEM);
  }

  private async pollBoard(): Promise<void> {
    const answer = await api.board("/board.json");
    this.problems.board = answer.ok ? null : answer.problem;
    if (!answer.ok) return this.draw();
    const board = JSON.parse(answer.body) as { updated?: string; needs_input: NeedsItem[]; needs_count: number; team_mode?: boolean; columns?: BoardColumn[] };
    this.teamModeOn = board.team_mode === true;
    this.model.teamModeRead(this.teamModeOn);
    const arrivals = this.model.boardRead(board.needs_count, board.needs_input);
    this.needs = this.model.shown; // held questions stay out of a task's detail (T476 D2)
    if (arrivals) api.needsYou(arrivals);
    api.waiting(this.model.waiting);
    this.board.update(board.columns ?? [], board.updated);
    this.chat.boardRead(board.columns ?? []);
    if (this.board.task && this.teamModeOn) void this.readPins(false);
    this.draw();
  }

  /** The open task's pins (T509), and with `team` the teammates they are chosen from; each answer redraws the detail. */
  private async readPins(team: boolean): Promise<void> {
    const [teamRead, pins] = await Promise.all([team || !this.teamRead ? api.readSettings() : this.teamRead, api.readPins()]);
    [this.teamRead, this.pins] = [teamRead, pins];
    this.draw();
  }

  private async changePin(change: PinChange): Promise<void> {
    const answer = await api.changePin(change);
    this.pinSaid = "problem" in answer ? answer.problem : null;
    await this.readPins(false);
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
    const sections = this.model.sections();
    const hidden = this.model.listHidden;
    byId("main").classList.toggle("list-hidden", hidden);
    byId("strip").hidden = !hidden; // with the list hidden, the content header holds the logo and the name
    byId("show-list").hidden = !hidden;
    for (const id of ["needs-count", "strip-count"]) {
      // beside the name, wherever the name is (T434 D2)
      const count = byId<HTMLButtonElement>(id);
      count.hidden = sections.count === null || (id === "strip-count") !== hidden;
      count.textContent = sections.count ?? "";
    }
    if (this.menuSays !== !hidden) api.listShown((this.menuSays = !hidden));

    const list = JSON.stringify([sections, this.model.heading, this.model.teamChat, this.model.selected, this.problems, this.workersRead]);
    if (list !== this.drawnList) {
      this.drawnList = list;
      this.drawList(sections);
    }
    this.drawContent();
  }

  private drawList(sections: ReturnType<InboxModel["sections"]>): void {
    byId("workers-title").textContent = this.model.heading;
    this.note("workers-note", this.problems.workers, this.model.workersNote(this.workersRead));
    byId("conversation-rows").replaceChildren(this.row(sections.conversation));
    byId("board-rows").replaceChildren(this.row(sections.board));
    byId("team-rows").replaceChildren(this.row({ key: TEAM, title: TEAM_WORDS.title, meta: [] }));
    const chat = this.model.teamChat;
    byId("team-chat-rows").replaceChildren(...(chat ? [this.row(chat)] : []));
    byId("worker-rows").replaceChildren(...sections.workers.map((r) => this.row(r)));
  }

  /** A section's note: what broke reading the board, else its empty or loading words, else nothing. */
  private note(id: string, problem: string | null, text: string | null): void {
    const note = byId(id);
    note.className = problem ? "state-note error" : "state-note";
    note.textContent = problem ? `The board is not answering: ${problem}. Retrying.` : (text ?? "");
    note.hidden = !problem && text === null;
  }

  private row(row: Row): HTMLLIElement {
    const item = element("li");
    const button = element("button", row.new ? "row new" : "row");
    button.type = "button";
    button.title = row.title;
    if (row.key === this.model.selected) button.setAttribute("aria-current", "true");
    const meta = element("span", "meta");
    row.meta.forEach((part, i) => meta.append(element("span", row.waiting && i === row.meta.length - 1 ? "waiting" : undefined, part)));
    if (row.face) {
      button.classList.add("has-face");
      button.append(face(row.face.name, row.face.colour, "small"));
    }
    button.append(element("span", "title", row.title), meta);
    button.addEventListener("click", () => this.select(row.key));
    item.append(button);
    return item;
  }

  /** The selected item in the content area; redrawn only when what it shows changed (keeps the answer box as typed). */
  private drawContent(): void {
    const key = this.model.selected;
    const kind =
      key === CONVERSATION
        ? "conversation"
        : key === BOARD
          ? "board"
          : key === TEAM
            ? "team"
            : key === TEAM_CHAT
              ? "team-chat"
              : key === SETTINGS
                ? "settings"
                : "worker";
    byId("conversation").hidden = kind !== "conversation";
    byId("settings-view").hidden = kind !== "settings";
    byId("team-view").hidden = kind !== "team";
    byId("team-chat-view").hidden = kind !== "team-chat";
    if (kind === "settings") byId("settings-open").setAttribute("aria-current", "true");
    else byId("settings-open").removeAttribute("aria-current");
    this.settings.shown(kind === "settings");
    this.teamChat.shown(kind === "team-chat");
    if (kind === "settings") {
      byId("content-title").textContent = WORDS.title;
      byId("content-meta").textContent = "";
      this.drawnContent = key;
      return;
    }
    byId("worker-view").hidden = kind !== "worker";
    byId("board-view").hidden = kind !== "board";
    this.team.shown(kind === "team");
    if (kind === "team") {
      byId("content-title").textContent = TEAM_WORDS.title;
      byId("content-meta").textContent = TEAM_WORDS.line;
      this.drawnContent = key;
      return;
    }
    if (kind === "team-chat") {
      byId("content-title").textContent = TEAM_CHAT_WORDS.title;
      byId("content-meta").textContent = "";
      this.drawnContent = key;
      return;
    }
    const worker = this.workers.rows.find((w) => `worker:${w.session}` === key) ?? null;
    if (kind === "board") return this.drawBoard();
    this.screen.show(worker);
    if (kind === "conversation") {
      byId("content-title").textContent = "Conversation"; // the name is at the list's top only (Q1205)
      byId("content-meta").textContent = ""; // no state words at the top: the status line under the message says what the assistant does (T430 D2)
      this.drawnContent = key;
      return;
    }
    if (worker) {
      byId("content-title").textContent = `${worker.session} ${worker.task} ${worker.title}`;
      byId("content-meta").textContent = `${worker.hat}, read-only`;
      this.drawnContent = key;
    }
  }

  /** The board or a task's detail; redrawn only when what it shows changed (keeps hover and focus, T427). */
  private drawBoard(): void {
    const detail = this.board.detail(this.workers.rows, this.needs);
    byId("content-title").textContent = detail ? `${detail.task} ${detail.title}` : "Board";
    byId("content-meta").textContent = !detail && this.board.updated ? `Updated ${this.board.updated}` : "";
    this.note("board-note", this.problems.board, this.board.stages.length ? null : "Reading the board…");
    this.screen.show(detail?.shown ?? null, byId("board-screen"));
    if (!detail) this.pinsFor = null;
    else if (this.teamModeOn && detail.task !== this.pinsFor) {
      [this.pinsFor, this.pins, this.pinSaid] = [detail.task, null, null];
      void this.readPins(true);
    }
    const pins = detail ? pinsShown(detail.task, this.teamRead, this.pins) : null;
    const shown = JSON.stringify([BOARD, detail ?? this.board.stages.map((s) => this.board.stage(s)), pins, this.pinSaid]);
    if (shown === this.drawnContent) return;
    this.drawnContent = shown;
    this.boardView.show(detail, pins, this.pinSaid);
  }
}
