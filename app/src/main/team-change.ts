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
const faceNumber = (value: unknown): value is number => Number.isInteger(value) && (value as number) >= 0;
/** The pictures the main process prepared: the only paths a change may name, removed once a command has used them. */
export type PictureKeeper = { owns(path: string): boolean; release(path: string): void };
const NO_PICTURES: PictureKeeper = { owns: () => false, release: () => {} };

/** The `bin/hw team` arguments of a change; null when it is not one the page makes. */
function argumentsFor(change: TeamChange, pictures: PictureKeeper): string[] | null {
  if (typeof change !== "object" || change === null) return null;
  if ((change.action === "remove" || change.action === "rehire") && word(change.slug)) return ["team", change.action, change.slug];
  if (change.action === "add") {
    const { name, colour, seniority, model, effort } = change;
    if (!text(name) || !text(colour) || !word(seniority) || !roles(change.roles)) return null;
    if ((model !== undefined && !word(model)) || (effort !== undefined && !word(effort))) return null;
    const own = [...(model === undefined ? [] : ["--model", model]), ...(effort === undefined ? [] : ["--effort", effort])];
    const voice = voiceAndFace(change, pictures);
    if (voice === null) return null;
    return ["team", "add", "--name", name, "--colour", colour, "--seniority", seniority, "--roles", change.roles.join(","), ...own, ...voice];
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
    if (change.skills !== undefined) {
      if (!Array.isArray(change.skills) || !change.skills.every(word)) return null;
      flags.push(...(change.skills.length ? ["--skills", change.skills.join(",")] : ["--clear", "skills"]));
    }
    const voice = voiceAndFace(change, pictures);
    if (voice === null) return null;
    flags.push(...voice);
    return flags.length ? ["team", "edit", change.slug, ...flags] : null;
  }
  return null;
}

/** The flags for a change's traits, face number and picture (T505); null for a value of a shape the page never sends. In an
 * edit a null clears; a picture is one this app prepared, never a path the window made up. */
function voiceAndFace(change: { traits?: string[] | null; face?: number | null; faceImage?: string | null }, pictures: PictureKeeper): string[] | null {
  const flags: string[] = [];
  const { traits, face, faceImage } = change;
  if (traits === null) flags.push("--clear", "traits");
  else if (traits !== undefined) {
    if (!Array.isArray(traits) || !traits.length || !traits.every(word)) return null;
    flags.push("--traits", traits.join(","));
  }
  if (face === null) flags.push("--clear", "face");
  else if (face !== undefined) {
    if (!faceNumber(face)) return null;
    flags.push("--face", String(face));
  }
  if (faceImage === null) flags.push("--clear", "face-image");
  else if (faceImage !== undefined) {
    if (typeof faceImage !== "string" || !pictures.owns(faceImage)) return null;
    flags.push("--face-image", faceImage);
  }
  return flags;
}

/** One change, as one `bin/hw team` command, answered with its sentence or its refusal. */
export async function changeTeam(folder: string, change: TeamChange, deps: SetupDeps, pictures: PictureKeeper = NO_PICTURES): Promise<TeamChanged> {
  const args = argumentsFor(change, pictures);
  if (!args) return { problem: NOT_A_CHANGE };
  const result = await deps.run(`${folder}/bin/hw`, args, { cwd: folder });
  const sentence = words(result.output);
  if (result.code !== 0) return { problem: sentence || `bin/hw ${args.join(" ")} could not be run` };
  if ("faceImage" in change && typeof change.faceImage === "string") pictures.release(change.faceImage); // the command has kept its own copy
  return { done: sentence };
}

/** A name and a colour to start the add dialog with; `shown` are the handles it already offered. */
export async function proposeTeammate(folder: string, shown: string[], deps: SetupDeps): Promise<Proposal | { problem: string }> {
  if (!Array.isArray(shown) || !shown.every(word)) return { problem: NOT_A_CHANGE };
  const answer = await printed<Proposal>(folder, ["team", "propose", "--json", ...shown.flatMap((slug) => ["--not", slug])], deps);
  return "problem" in answer ? answer : answer.value;
}
