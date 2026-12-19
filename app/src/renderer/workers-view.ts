// A worker's live screen in the content area, read-only, refreshed while it is shown: a worker's row or a task's
// detail on the board (T427). One screen is read at a time.
import { api, byId } from "./api.ts";
import type { Worker } from "../shared/types.ts";

const SCREEN_MS = 2000;

export class WorkerScreen {
  private watching: string | null = null;
  private target: HTMLElement | null = null;
  private timer: ReturnType<typeof setInterval> | null = null;

  /** Shows one worker's screen in `text`; null stops reading it. */
  show(worker: Worker | null, text = byId("screen-text")): void {
    if (worker?.session === this.watching && text === this.target) return;
    this.watching = worker?.session ?? null;
    this.target = text;
    if (this.timer) clearInterval(this.timer);
    this.timer = null;
    if (!worker) return;
    text.textContent = "Reading the screen…";
    const read = async () => {
      const answer = await api.board(`/screen/${worker.session}`);
      if (this.watching !== worker.session || this.target !== text) return;
      text.textContent = answer.ok ? answer.body : `The screen could not be read: ${answer.problem}.`;
    };
    void read();
    this.timer = setInterval(() => void read(), SCREEN_MS);
  }
}
