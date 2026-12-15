// The fixed messages the app sends the coordinator. A card's answer goes through the coordinator, which relays it
// verbatim (decision Q7), so its wording is fixed here and nowhere else.

export const OPENING = "Opened from the Herdwright app.";

export const TAKE_OVER = "Take over as the active Herdwright (bin/hw start --take-over), from the app.";

export function answerMessage(question: string, answer: string): string {
  throw new Error("not built yet");
}

export function approveMessage(task: string): string {
  throw new Error("not built yet");
}
