// T455: the picker's rules, no DOM: which choice the line shows, the effort a chosen model starts on, and how a pick reads.
import type { AssistantModel, ModelChoice } from "../shared/types.ts";

/** The choice and effort the line shows; no choice when the shown model is not in the list. */
export function chosen(choices: ModelChoice[], shown: AssistantModel): { choice: ModelChoice | undefined; effort: string | undefined } {
  return { choice: choices.find((c) => c.name === shown.model), effort: shown.effort };
}

/** A chosen model keeps the current effort when it offers it, else starts on its highest; none when it takes none. */
export function effortFor(choice: ModelChoice, current: string | undefined): string | undefined {
  if (!choice.efforts.length) return undefined;
  return current && choice.efforts.includes(current) ? current : choice.efforts.at(-1);
}

/** "Opus 5.5 · high"; the model alone when it takes no effort. */
export function pickLabel(choice: ModelChoice, effort: string | undefined): string {
  return choice.efforts.length && effort ? `${choice.name} · ${effort}` : choice.name;
}
