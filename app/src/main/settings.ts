// T487: the Settings page reads and changes what `bin/hw configure` holds, only by running it. Every rule (a value's
// validity, a default) stays in bin/; this turns a named change into one command and the command's answer into data.
import { modelChoices, type SetupDeps } from "./setup.ts";
import type { Runtime } from "./coordinator/coordinator.ts";
import type { ModelChoice, SettingChange, SettingsChanged, SettingsRead, SettingsState, TeamList } from "../shared/types.ts";

export type { SettingChange } from "../shared/types.ts";

const GO_AHEADS: Record<string, string> = {
  auto_merge: "--auto-merge",
  auto_plan_approval: "--auto-plan-approval",
  core_sync_after_merge: "--core-sync-after-merge",
};
const onOff = (on: unknown) => (on === true ? "on" : on === false ? "off" : null);
/** A word the command may take as a value: not empty and not a flag. */
const word = (value: unknown): value is string => typeof value === "string" && /^[^\s-]\S*$/.test(value);

/** The `configure` flags of a named change; null when it is not one the page may make. */
function flagsFor(change: SettingChange): string[] | null {
  if (typeof change !== "object" || change === null) return null;
  if (change.setting === "go-ahead") return Object.hasOwn(GO_AHEADS, change.name) && onOff(change.on) ? [GO_AHEADS[change.name], onOff(change.on)!] : null;
  if (change.setting === "plan-approval" || change.setting === "team-mode") return onOff(change.on) ? [`--${change.setting}`, onOff(change.on)!] : null;
  if (change.setting === "max-sessions") {
    if (change.value === null) return ["--clear", "max-sessions"];
    return Number.isInteger(change.value) && change.value >= 1 ? ["--max-sessions", String(change.value)] : null;
  }
  if (change.setting === "model" || change.setting === "effort" || change.setting === "variant") {
    const scope = "level" in change ? ["--level", change.level] : change.step === null ? [] : ["--step", change.step];
    if (scope.length && !word(scope[1])) return null;
    if (change.value !== null && !word(change.value)) return null;
    return [...scope, ...(change.value === null ? ["--clear", change.setting] : [`--${change.setting}`, change.value])];
  }
  return null;
}

/** The command's own sentence: what it printed, less the `hw: ` it starts an error with. */
export const words = (output: string) => output.trim().replace(/^hw: /, "");

export type Parsed<T> = { value: T } | { problem: string };

export async function printed<T>(folder: string, args: string[], deps: SetupDeps): Promise<Parsed<T>> {
  const result = await deps.run(`${folder}/bin/hw`, args, { cwd: folder });
  if (result.code !== 0) return { problem: words(result.output) || `bin/hw ${args.join(" ")} could not be run` }; // empty when bin/hw could not even start
  try {
    return { value: JSON.parse(result.output.slice(result.output.indexOf("{"))) as T };
  } catch {
    return { problem: `bin/hw ${args.join(" ")} printed something the app cannot read: ${result.output.trim().slice(0, 200)}` };
  }
}

/** Every setting and the teammates, from `configure --json` and `team list --json`. */
export async function readSettings(folder: string, deps: SetupDeps): Promise<SettingsRead> {
  const [state, team] = await Promise.all([
    printed<SettingsState>(folder, ["configure", "--json"], deps),
    printed<TeamList>(folder, ["team", "list", "--json"], deps),
  ]);
  if ("problem" in state) return state;
  if ("problem" in team) return team;
  return { state: state.value, team: team.value };
}

/** One change, as one `bin/hw configure` command, answered with the state it left or the command's refusal. */
export async function changeSetting(folder: string, change: SettingChange, deps: SetupDeps): Promise<SettingsChanged> {
  const flags = flagsFor(change);
  if (!flags) return { problem: "That is not a change the Settings page can make." };
  const answer = await printed<SettingsState>(folder, ["configure", ...flags, "--json"], deps);
  return "problem" in answer ? answer : { state: answer.value };
}

/** The models the page may offer: Claude Code's own list (the running coordinator's choices) or `opencode models`. An
 * unreadable list is empty, and the page says so. */
export async function listModels(runtime: Runtime, folder: string, deps: SetupDeps, claudeChoices: () => Promise<ModelChoice[]>): Promise<ModelChoice[]> {
  try {
    if (runtime === "claude") return await claudeChoices();
    return (await modelChoices(folder, deps)).map((value) => ({ value, name: value, description: "", efforts: [] }));
  } catch {
    return [];
  }
}
