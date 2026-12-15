// The Workers pane: each running worker by task, hat and state; a row opens its live screen, read-only.
import { api, byId, element } from "./api.ts";
import { WorkersModel } from "./workers.ts";
import type { Worker } from "../shared/types.ts";

const POLL_MS = 5000;
const SCREEN_MS = 2000;
const STATES: Record<string, string> = { running: "working", waiting_user: "waits on you" };

export class WorkersView {
  private readonly model = new WorkersModel();
  private watching: Worker | null = null;
  private screenTimer: ReturnType<typeof setInterval> | null = null;
  private shown = "";

  constructor() {
    byId("screen-back").addEventListener("click", () => this.watch(null));
    for (const id of ["open-board", "board-link"]) {
      byId(id).addEventListener("click", (event) => {
        event.preventDefault();
        void api.openBoard();
      });
    }
    void this.poll();
    setInterval(() => void this.poll(), POLL_MS);
  }

  private async poll(): Promise<void> {
    const answer = await api.board("/workers.json");
    const note = byId("workers-note");
    if (!answer.ok) {
      note.textContent = `The board is not answering: ${answer.problem}. Retrying.`;
      note.className = "state-note error";
      note.hidden = false;
      return;
    }
    if (answer.body === this.shown) return; // nothing changed: keep the rows (and the row under the pointer) as they are
    this.shown = answer.body;
    this.model.update(JSON.parse(answer.body) as Worker[]);
    const rows = this.model.rows;
    note.className = "state-note";
    note.textContent = "No worker is running.";
    note.hidden = rows.length > 0 || this.watching !== null;
    byId("workers-count").textContent = rows.length ? String(rows.length) : "";
    byId("workers").replaceChildren(...rows.map((w) => this.row(w)));
    if (this.watching && !rows.some((w) => w.session === this.watching!.session)) this.watch(null);
  }

  private row(worker: Worker): HTMLLIElement {
    const item = element("li");
    const button = element("button", "worker");
    button.type = "button";
    const state = element("span", worker.state === "waiting_user" ? "meta waiting" : "meta", STATES[worker.state] ?? worker.state);
    button.append(element("span", "title", `${worker.task} ${worker.title}`), element("span", "meta", `${worker.session} · ${worker.hat}`), state);
    button.addEventListener("click", () => this.watch(worker));
    item.append(button);
    return item;
  }

  /** Shows one worker's screen, refreshed while it is open; null goes back to the list. */
  private watch(worker: Worker | null): void {
    this.watching = worker;
    if (this.screenTimer) clearInterval(this.screenTimer);
    this.screenTimer = null;
    byId("screen").hidden = !worker;
    byId("workers").hidden = !!worker;
    byId("workers-note").hidden = !!worker || this.model.rows.length > 0;
    if (!worker) return;
    byId("screen-title").textContent = `${worker.session} · ${worker.task} ${worker.title}`;
    byId("screen-text").textContent = "Reading the screen…";
    const read = async () => {
      const answer = await api.board(`/screen/${worker.session}`);
      if (this.watching !== worker) return;
      byId("screen-text").textContent = answer.ok ? answer.body : `The screen could not be read: ${answer.problem}.`;
    };
    void read();
    this.screenTimer = setInterval(() => void read(), SCREEN_MS);
  }
}
