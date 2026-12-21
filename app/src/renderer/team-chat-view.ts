// T501: the Team chat page: the channel (a post per task with its reply count) and, on its right, the thread of the
// post whose replies were clicked. Read only; the rules are in TeamChatModel. It reads the board's /chat.json and
// /chat/T<n>.json every POLL_MS while the page is shown, and nothing while it is away.
import { api, byId, element } from "./api.ts";
import { face } from "./face.ts";
import { TeamChatModel, messageShown, postShown, type MessageShown, type PostShown } from "./team-chat-model.ts";
import { WORDS } from "./team-chat-words.ts";
import type { TeamChatMessage, TeamChatPost } from "../shared/types.ts";

const POLL_MS = 5000;

export class TeamChatView {
  private readonly model = new TeamChatModel();
  private drawn = "";
  private toNewest = false; // the channel opens scrolled to its newest post (a stand-in, plan D1)

  constructor() {
    byId("thread-close").addEventListener("click", () => {
      const task = this.model.openTask;
      this.model.close();
      this.draw();
      if (task) this.button(task)?.focus();
    });
    setInterval(() => void this.read(), POLL_MS);
  }

  /** The page was selected or left; it reads when opened and draws its note at once. */
  shown(visible: boolean): void {
    const opened = visible && !this.model.reads().length;
    this.model.shown(visible);
    if (opened) {
      this.drawn = ""; // draw again, scrolled to the newest post
      this.toNewest = true;
    }
    if (visible) this.draw();
    if (opened) void this.read();
  }

  private async read(): Promise<void> {
    await Promise.all(this.model.reads().map((path) => this.readOne(path)));
    this.draw();
  }

  private async readOne(path: string): Promise<void> {
    const answer = await api.board(path);
    if (!answer.ok) return this.model.failed(answer.problem);
    try {
      const body = JSON.parse(answer.body);
      if (path === "/chat.json") this.model.channelRead(body as TeamChatPost[]);
      else this.model.threadRead(path.slice("/chat/".length, -".json".length), body as TeamChatMessage[]);
    } catch (error) {
      this.model.failed(String(error));
    }
  }

  private draw(): void {
    const { state, problem, posts, openTask, thread } = this.model;
    const signature = JSON.stringify([state, problem, posts, openTask, thread]);
    if (signature === this.drawn) return;
    this.drawn = signature;
    const note =
      state === "ready" ? "" : state === "reading" ? WORDS.reading : state === "empty" ? WORDS.empty : `${WORDS.cannotRead} ${problem}. ${WORDS.retrying}`;
    byId("team-chat-note").hidden = state === "ready";
    byId("team-chat-note").textContent = note;
    byId("team-chat-page").hidden = state !== "ready";
    if (state !== "ready") return;
    const now = new Date();
    byId("team-chat-posts").replaceChildren(...posts!.map((p) => this.post(postShown(p, now))));
    if (this.toNewest) {
      byId("team-chat-page").scrollTop = byId("team-chat-page").scrollHeight;
      this.toNewest = false;
    }
    const open = posts!.find((p) => p.task === openTask);
    byId("team-chat-thread").hidden = !open;
    if (!open) return;
    byId("thread-title").textContent = open.text;
    byId("thread-messages").replaceChildren(...thread.map((m) => this.message(messageShown(m, now))));
  }

  private button(task: string): HTMLButtonElement | null {
    return byId("team-chat-posts").querySelector<HTMLButtonElement>(`li[data-task="${task}"] .replies`);
  }

  private message(shown: MessageShown): HTMLLIElement {
    const item = element("li");
    const head = element("p", "head");
    head.append(element("span", "name", shown.name), element("time", undefined, shown.time));
    const body = element("div", "body");
    body.append(head, element("p", "text", shown.text));
    item.append(face(shown.face.name, shown.face.colour, "small"), body);
    return item;
  }

  private post(shown: PostShown): HTMLLIElement {
    const task = shown.key;
    const item = this.message(shown);
    item.dataset.task = task;
    if (shown.replies === null) return item;
    const button = element("button", "replies", shown.replies);
    button.type = "button";
    button.setAttribute("aria-expanded", String(this.model.openTask === task));
    button.addEventListener("click", () => {
      this.model.open(task);
      this.draw();
      this.button(task)?.focus();
      void this.read();
    });
    item.querySelector(".body")!.append(button);
    return item;
  }
}
