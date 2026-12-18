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

const hasHw = (folder: string, deps: SetupDeps) => deps.exists(`${folder}/bin/hw`);

/** The remembered folder while it still holds bin/hw, else ~/herdwright if it does, else none. */
export function findFolder(deps: SetupDeps): string | null {
  const kept = deps.remembered.get();
  if (kept && hasHw(kept, deps)) return kept;
  const usual = `${deps.home}/herdwright`;
  return hasHw(usual, deps) ? usual : null;
}

export function pickFolder(folder: string, deps: SetupDeps): { folder: string } | { problem: string } {
  if (!hasHw(folder, deps)) return { problem: `${folder} is not a Herdwright folder: it has no bin/hw.` };
  deps.remembered.set(folder);
  return { folder };
}

/** Clones the README's repository to ~/herdwright. */
export async function cloneFolder(deps: SetupDeps, onLine: (line: string) => void): Promise<{ folder: string } | { problem: string }> {
  const folder = `${deps.home}/herdwright`;
  const result = await deps.run("git", ["clone", REPOSITORY, folder], { onLine });
  if (result.code !== 0) return { problem: `git clone failed: ${result.output.trim()}` };
  deps.remembered.set(folder);
  return { folder };
}

/** Reads hw-setup's lines: `ok`, `MISSING` (with its `install:` and `or:` lines), `FAILED` and `left for you:`. */
export function readReport(output: string): SetupReport {
  const report: SetupReport = { ok: [], missing: [], failed: [], leftForYou: [] };
  for (const line of output.split("\n")) {
    const [, word, rest] = /^(ok|MISSING|FAILED) +(.*)$/.exec(line) ?? [];
    const detail = /^ +(install|or|left for you): (.*)$/.exec(line);
    if (word === "ok") report.ok.push(rest);
    else if (word === "MISSING") report.missing.push({ what: rest, install: [] });
    else if (word === "FAILED") report.failed.push(rest);
    else if (detail?.[1] === "left for you") report.leftForYou.push(detail[2]);
    else if (detail && report.missing.length) {
      const command = /`([^`]+)`/.exec(detail[2]);
      if (command) report.missing.at(-1)!.install.push(command[1]);
    }
  }
  return report;
}

/** Why setup must not touch the folder: its profile is held by a live session other than this app (`bin/hw lock
 * status`), or nobody can tell. Null when it is free. A lock needs a profile (bin/hw lock: require_profile). */
export async function profileHolder(folder: string, deps: SetupDeps): Promise<string | null> {
  if (!deps.exists(`${folder}/profile/profile.md`)) return null;
  const result = await deps.run(`${folder}/bin/hw`, ["lock", "status"], { cwd: folder });
  const unknown = `Could not tell whether another session holds this profile: ${result.output.trim()}`;
  if (result.code !== 0) return unknown;
  let status: { holder: Record<string, unknown> | null; holder_alive: boolean | null; you_hold_it: boolean };
  try {
    status = JSON.parse(result.output.slice(result.output.indexOf("{"))); // after any "cleared stale lock" line
  } catch {
    return unknown;
  }
  const { holder } = status;
  if (!holder || status.you_hold_it) return null;
  if (holder.corrupt) return "The profile's lock file is corrupt, so who holds it is unknown.";
  if (!status.holder_alive) return null;
  return `Another Herdwright session holds this profile (pane ${holder.pane ?? "-"}, pid ${holder.pid}, since ${holder.acquired_at}).`;
}

async function setup(folder: string, args: string[], deps: SetupDeps, onLine: (line: string) => void): Promise<SetupReport & { code: number; held?: string }> {
  const held = await profileHolder(folder, deps);
  if (held) return { ...readReport(""), code: 1, held };
  const result = await deps.run(`${folder}/bin/hw-setup`, args, { cwd: folder, onLine });
  return { ...readReport(result.output), code: result.code };
}

const runtimeArgs = (runtime: Runtime | null) => (runtime ? ["--runtime", runtime] : []);

/** bin/hw-setup without --yes: checks and names each install line, installs nothing. */
export async function checkTools(
  folder: string,
  runtime: Runtime | null,
  deps: SetupDeps,
  onLine: (line: string) => void,
): Promise<SetupReport & { code: number; held?: string }> {
  return setup(folder, runtimeArgs(runtime), deps, onLine);
}

/** The user's one yes: bin/hw-setup --yes. */
export async function installTools(
  folder: string,
  runtime: Runtime | null,
  deps: SetupDeps,
  onLine: (line: string) => void,
): Promise<SetupReport & { code: number; held?: string }> {
  return setup(folder, ["--yes", ...runtimeArgs(runtime)], deps, onLine);
}

/** The runtime to use when one is installed; "ask" when both or neither are. */
export function runtimeChoice(installed: { claude: boolean; opencode: boolean }, configured: Runtime | null): Runtime | "ask" {
  if (configured) return configured;
  if (installed.claude !== installed.opencode) return installed.claude ? "claude" : "opencode";
  return "ask";
}

/** The models `opencode models` lists, the one last used in OpenCode's own TUI first. */
export async function modelChoices(folder: string, deps: SetupDeps): Promise<string[]> {
  const listed = (await deps.run("opencode", ["models"], { cwd: folder })).output
    .split("\n")
    .map((l) => l.trim())
    .filter((l) => l.includes("/"));
  let last: string | null = null;
  try {
    const recent = JSON.parse(deps.readText(`${deps.home}/.local/state/opencode/model.json`) ?? "{}").recent?.[0];
    if (recent?.providerID && recent?.modelID) last = `${recent.providerID}/${recent.modelID}`;
  } catch {
    // no usable state file: the list keeps opencode's order
  }
  return last && listed.includes(last) ? [last, ...listed.filter((m) => m !== last)] : listed;
}

export async function storeModel(folder: string, model: string, variant: string | null, deps: SetupDeps): Promise<RunResult> {
  return deps.run(`${folder}/bin/hw`, ["configure", "--model", model, ...(variant ? ["--variant", variant] : [])], { cwd: folder });
}

/** T455: the assistant's pick, saved for its next start only (workers stay set in chat); no effort keeps the saved one (Q1323). */
export async function saveAssistantChoice(folder: string, model: string, effort: string | undefined, deps: SetupDeps): Promise<string | null> {
  const saved = await deps.run(`${folder}/bin/hw`, ["configure", "--step", "coordinator", "--model", model, ...(effort ? ["--effort", effort] : [])], {
    cwd: folder,
  });
  return saved.code === 0 ? null : saved.output.trim();
}

/** The profile, named after the user (`bin/hw first-run`), then what the assistant is called (`bin/hw name --set`;
 * blank keeps the default, as `name --ask` does). User, Q1163: the name screen asks both. */
export async function makeProfile(folder: string, userName: string, assistantName: string, deps: SetupDeps): Promise<{ problem: string } | null> {
  const held = await profileHolder(folder, deps);
  if (held) return { problem: held };
  const made = await deps.run(`${folder}/bin/hw`, ["first-run", userName.trim()], { cwd: folder });
  if (made.code !== 0) return { problem: made.output.trim() };
  if (!assistantName.trim()) return null;
  const named = await deps.run(`${folder}/bin/hw`, ["name", "--set", assistantName.trim()], { cwd: folder });
  return named.code === 0 ? null : { problem: named.output.trim() };
}

export function nextStep(state: {
  folder: string | null;
  report: SetupReport | null;
  runtime: Runtime | "ask" | null;
  modelNeeded: boolean;
  profile: boolean;
}): Step {
  const { report } = state;
  if (!state.folder) return "folder";
  if (state.runtime === "ask") return "runtime";
  if (!report || report.missing.length || report.failed.length || report.leftForYou.length) return "tools";
  if (state.modelNeeded) return "model";
  return state.profile ? "done" : "name";
}
