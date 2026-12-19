// T428: the quiet line under the message box: the assistant's model, effort and context use, as its runtime gives them.
import type { AssistantModel } from "../shared/types.ts";

const MARK_PAST = 40; // the user's standing rule: tell them when context passes 40%

/** The line's parts in order, the context last; `marked` when the context shown is past 40%. Null: nothing known. */
export function modelLine({ model, effort, context }: AssistantModel): { words: string[]; marked: boolean } | null {
  const percent = context === undefined ? undefined : Math.round(context);
  const words = [model, effort, percent === undefined ? undefined : `context ${percent}%`].filter((w): w is string => Boolean(w));
  return words.length ? { words, marked: percent !== undefined && percent > MARK_PAST } : null;
}
