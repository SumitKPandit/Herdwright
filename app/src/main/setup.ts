// First launch: find or fetch the Herdwright folder, check and install the tools through bin/hw-setup, settle the
// runtime (and on OpenCode its model), sign-ins, and the names. Every rule stays in bin/; this only runs it.
import type { Runtime } from "./coordinator/coordinator.ts";

export type RunResult = { code: number; output: string };
export type Run = (command: string, args: string[], options: { cwd?: string; onLine?: (line: string) => void }) => Promise<RunResult>;

export type SetupDeps = {
  run: Run;
  exists(path: string): boolean;
  readText(path: string): string | null;
  home: string;
  remembered: { get(): string | null; set(folder: string): void };
};

/** What one run of bin/hw-setup said, from its line prefixes. */
export type SetupReport = {
  ok: string[];
  missing: { what: string; install: string[] }[];
  failed: string[];
  leftForYou: string[];
};

export type Step = "folder" | "tools" | "runtime" | "model" | "name" | "done";

export const REPOSITORY = "https://github.com/SumitKPandit/Herdwright.git";

export function findFolder(deps: SetupDeps): string | null {
  throw new Error("not built yet");
}

export function pickFolder(folder: string, deps: SetupDeps): { folder: string } | { problem: string } {
  throw new Error("not built yet");
}

export async function cloneFolder(deps: SetupDeps, onLine: (line: string) => void): Promise<{ folder: string } | { problem: string }> {
  throw new Error("not built yet");
}

export function readReport(output: string): SetupReport {
  throw new Error("not built yet");
}

/** bin/hw-setup without --yes: checks and names each install line, installs nothing. */
export async function checkTools(folder: string, runtime: Runtime | null, deps: SetupDeps, onLine: (line: string) => void): Promise<SetupReport & { code: number }> {
  throw new Error("not built yet");
}

/** The user's one yes: bin/hw-setup --yes. */
export async function installTools(folder: string, runtime: Runtime | null, deps: SetupDeps, onLine: (line: string) => void): Promise<SetupReport & { code: number }> {
  throw new Error("not built yet");
}

/** The runtime to use when one is installed; "ask" when both or neither are. */
export function runtimeChoice(installed: { claude: boolean; opencode: boolean }, configured: Runtime | null): Runtime | "ask" {
  throw new Error("not built yet");
}

/** The models `opencode models` lists, the one last used in OpenCode's own TUI first. */
export async function modelChoices(folder: string, deps: SetupDeps): Promise<string[]> {
  throw new Error("not built yet");
}

export async function storeModel(folder: string, model: string, variant: string | null, deps: SetupDeps): Promise<RunResult> {
  throw new Error("not built yet");
}

/** The profile, named after the user (`bin/hw first-run`), then what the assistant is called (`bin/hw name --set`;
 * blank keeps the default, as `name --ask` does). User, Q1163: the name screen asks both. */
export async function makeProfile(folder: string, userName: string, assistantName: string, deps: SetupDeps): Promise<{ problem: string } | null> {
  throw new Error("not built yet");
}

export function nextStep(state: {
  folder: string | null;
  report: SetupReport | null;
  runtime: Runtime | "ask" | null;
  modelNeeded: boolean;
  profile: boolean;
}): Step {
  throw new Error("not built yet");
}
