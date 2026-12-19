// The Workers pane's list, without the DOM.
import type { Worker } from "../shared/types.ts";

export class WorkersModel {
  private current: Worker[] = [];

  get rows(): Worker[] {
    return this.current;
  }

  /** `/workers.json` as polled: the board already lists them oldest first. */
  update(rows: Worker[]): void {
    this.current = rows;
  }
}
