// T489: the Team group changes the team only by running `bin/hw team ...`, one command per change. Every rule (a name
// taken, a colour's form, an effort the runtime takes) stays in bin/ and comes back in the command's own words; this
// checks only that each value is a word the command can take as one, never what it means.
import { printed, words } from "./settings.ts";
import type { SetupDeps } from "./setup.ts";
import type { Proposal, TeamChange, TeamChanged } from "../shared/types.ts";

const NOT_A_CHANGE = "That is not a change the Settings page can make.";
/** A word the command may take as a value: not empty, not a flag, no space. */
export const word = (value: unknown): value is string => typeof value === "string" && /^[^\s-]\S*$/.test(value);
/** Free text (a name, a colour): not empty and not a flag; the command says whether it is a name or a colour. */
const text = (value: unknown): value is string => typeof value === "string" && /^[^\s-]/.test(value) && value.length <= 200;
const roles = (value: unknown): value is string[] => Array.isArray(value) && value.length > 0 && value.every(word);

/** The `bin/hw team` arguments of a change; null when it is not one the page makes. */
function argumentsFor(change: TeamChange): string[] | null {
  if (typeof change !== "object" || change === null) return null;
  if ((change.action === "remove" || change.action === "rehire") && word(change.slug)) return ["team", change.action, change.slug];
  if (change.action === "add") {
    const { name, colour, seniority, model, effort } = change;
    if (!text(name) || !text(colour) || !word(seniority) || !roles(change.roles)) return null;
    if ((model !== undefined && !word(model)) || (effort !== undefined && !word(effort))) return null;
    const own = [...(model === undefined ? [] : ["--model", model]), ...(effort === undefined ? [] : ["--effort", effort])];
    return ["team", "add", "--name", name, "--colour", colour, "--seniority", seniority, "--roles", change.roles.join(","), ...own];
  }
  if (change.action === "edit" && word(change.slug)) {
    const flags: string[] = [];
    for (const [flag, value, check] of [
      ["--name", change.name, text],
      ["--colour", change.colour, text],
      ["--roles", change.roles, roles],
      ["--seniority", change.seniority, word],
    ] as const) {
      if (value === undefined) continue;
      if (!check(value)) return null;
      flags.push(flag, Array.isArray(value) ? value.join(",") : value);
    }
    for (const [key, value] of [
      ["model", change.model],
      ["effort", change.effort],
    ] as const) {
      if (value === undefined) continue;
      if (value === null) flags.push("--clear", key);
      else if (word(value)) flags.push(`--${key}`, value);
      else return null;
    }
    return flags.length ? ["team", "edit", change.slug, ...flags] : null;
  }
  return null;
}

/** One change, as one `bin/hw team` command, answered with its sentence or its refusal. */
export async function changeTeam(folder: string, change: TeamChange, deps: SetupDeps): Promise<TeamChanged> {
  const args = argumentsFor(change);
  if (!args) return { problem: NOT_A_CHANGE };
  const result = await deps.run(`${folder}/bin/hw`, args, { cwd: folder });
  const sentence = words(result.output);
  return result.code === 0 ? { done: sentence } : { problem: sentence || `bin/hw ${args.join(" ")} could not be run` };
}

/** A name and a colour to start the add dialog with; `shown` are the handles it already offered. */
export async function proposeTeammate(folder: string, shown: string[], deps: SetupDeps): Promise<Proposal | { problem: string }> {
  if (!Array.isArray(shown) || !shown.every(word)) return { problem: NOT_A_CHANGE };
  const answer = await printed<Proposal>(folder, ["team", "propose", "--json", ...shown.flatMap((slug) => ["--not", slug])], deps);
  return "problem" in answer ? answer : answer.value;
}
