// Claude Code: the Claude Agent SDK runs the coordinator in Herdwright's home with the same settings and hooks as
// `claude` in a terminal (decision Q4).
import { query as sdkQuery } from "@anthropic-ai/claude-agent-sdk";
import type { Driver, DriverEvent } from "./driver.ts";

export type Query = typeof sdkQuery;

export class ClaudeCodeDriver implements Driver {
  constructor(options: { home: string; query?: Query; env?: Record<string, string | undefined> }) {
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
