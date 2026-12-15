// The Workers pane's list, without the DOM.
import type { Worker } from "../shared/types.ts";

export class WorkersModel {
  get rows(): Worker[] {
    throw new Error("not built yet");
  }

  update(rows: Worker[]): void {
    throw new Error("not built yet");
  }
}
