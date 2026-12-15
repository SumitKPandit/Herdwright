// A worker's live screen in the content area, read-only, refreshed while it is shown.
import { api, byId } from "./api.ts";
import type { Worker } from "../shared/types.ts";

const SCREEN_MS = 2000;

export class WorkerScreen {
  private watching: string | null = null;
  private timer: ReturnType<typeof setInterval> | null = null;

  /** Shows one worker's screen; null stops reading it. */
  show(worker: Worker | null): void {
    if (worker?.session === this.watching) return;
    this.watching = worker?.session ?? null;
    if (this.timer) clearInterval(this.timer);
    this.timer = null;
    if (!worker) return;
    const text = byId("screen-text");
    text.textContent = "Reading the screen…";
    const read = async () => {
      const answer = await api.board(`/screen/${worker.session}`);
      if (this.watching !== worker.session) return;
      text.textContent = answer.ok ? answer.body : `The screen could not be read: ${answer.problem}.`;
    };
    void read();
    this.timer = setInterval(() => void read(), SCREEN_MS);
  }
}
