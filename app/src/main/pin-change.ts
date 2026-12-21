// T509: the Board's task detail pins one step to one teammate, or takes the pin back, only by running `bin/hw team pin` or
// `unpin`, one command per change, and reads the pins from `bin/hw team pins --json`. Every rule (who may take a step)
// stays in bin/ and comes back in the command's own words; this checks only that each value is a word the command can
// take as one, never what it means.
import { printed, words } from "./settings.ts";
import { word } from "./team-change.ts";
import type { SetupDeps } from "./setup.ts";
import type { Pin, PinChange, PinChanged, PinsRead } from "../shared/types.ts";

const NOT_A_CHANGE = "That is not a change the page can make.";
const task = (value: unknown): value is string => typeof value === "string" && /^T\d+$/.test(value);

/** The `bin/hw team` arguments of a change; null when it is not one the page makes. */
function argumentsFor(change: PinChange): string[] | null {
  if (typeof change !== "object" || change === null || !task(change.task) || !word(change.hat)) return null;
  if (change.action === "unpin") return ["team", "unpin", change.task, change.hat];
  if (change.action === "pin" && word(change.slug)) return ["team", "pin", change.task, change.hat, change.slug];
  return null;
}

/** One change, as one `bin/hw team` command, answered with its sentence or its refusal. */
export async function changePin(folder: string, change: PinChange, deps: SetupDeps): Promise<PinChanged> {
  const args = argumentsFor(change);
  if (!args) return { problem: NOT_A_CHANGE };
  const result = await deps.run(`${folder}/bin/hw`, args, { cwd: folder });
  const sentence = words(result.output);
  return result.code === 0 ? { done: sentence } : { problem: sentence || `bin/hw ${args.join(" ")} could not be run` };
}

/** The pins that hold now, as `bin/hw team pins --json` prints them. */
export async function readPins(folder: string, deps: SetupDeps): Promise<PinsRead> {
  const answer = await printed<{ pins: Pin[] }>(folder, ["team", "pins", "--json"], deps);
  return "problem" in answer ? answer : answer.value;
}
