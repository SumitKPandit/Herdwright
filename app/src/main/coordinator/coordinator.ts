// The coordinator as the window sees it: one session on the install's runtime. Messages typed while it works wait
// here and go one at a time; a turn the app did not start is a wake.
import type { CoordinatorEvent } from "../../shared/types.ts";
import type { Driver } from "./driver.ts";

export type Runtime = "claude" | "opencode";

export class Coordinator {
  constructor(driver: Driver, listener: (event: CoordinatorEvent) => void) {
    throw new Error("not built yet");
  }

  async start(): Promise<void> {
    throw new Error("not built yet");
  }

  async send(text: string): Promise<void> {
    throw new Error("not built yet");
  }

  async answerPermission(id: string, allow: boolean): Promise<void> {
    throw new Error("not built yet");
  }

  async stop(): Promise<void> {
    throw new Error("not built yet");
  }
}

export function driverFor(runtime: Runtime, home: string): Driver {
  throw new Error("not built yet");
}
