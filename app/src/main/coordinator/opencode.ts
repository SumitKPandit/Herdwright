// OpenCode: `bin/hw coordinator --serve` opens the proven session; the app talks to it through its server's API.
import type { ChildProcess, SpawnOptions } from "node:child_process";
import type { Driver, DriverEvent } from "./driver.ts";

export type Spawn = (command: string, args: string[], options: SpawnOptions) => ChildProcess;

export class OpenCodeDriver implements Driver {
  constructor(options: { home: string; spawn?: Spawn }) {
    throw new Error("not built yet");
  }

  async start(listener: (event: DriverEvent) => void): Promise<void> {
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
