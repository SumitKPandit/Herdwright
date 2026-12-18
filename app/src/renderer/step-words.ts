// The status line's words for each step of the coordinator's turn (T430, plan D1 words table). No DOM: tested alone.
import type { Step } from "../shared/types.ts";

/** What the line can show: a step the runtime reported, the turn started with no step yet, or a permission it waits on. */
export type LineStep = Step | { kind: "working" } | { kind: "permission"; tool: string };

const TOOLS: Record<string, (detail: string) => string> = {
  Bash: (d) => `Running a command: ${d}`,
  Read: (d) => `Reading ${d}`,
  Edit: (d) => `Editing ${d}`,
  Write: (d) => `Editing ${d}`,
  Grep: (d) => `Searching: ${d}`,
  Glob: (d) => `Searching: ${d}`,
  Agent: (d) => `Starting a helper: ${d}`,
};

export function stepWords(step: LineStep): string {
  switch (step.kind) {
    case "working":
      return "Working";
    case "thinking":
      return "Thinking";
    case "compacting":
      return "Compacting the conversation";
    case "permission":
      return `Waiting on your permission: ${step.tool}`;
    case "tool":
      return TOOLS[step.tool]?.(step.detail) ?? `Using ${step.tool}: ${step.detail}`;
  }
}
