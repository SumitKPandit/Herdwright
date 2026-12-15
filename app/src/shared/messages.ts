// The fixed messages the app sends the coordinator. A card's answer goes through the coordinator, which relays it
// verbatim (decision Q7), so its wording is fixed here and nowhere else.

export const OPENING = "Opened from the Herdwright app.";

export const TAKE_OVER = "Take over as the active Herdwright (bin/hw start --take-over), from the app.";

export function answerMessage(question: string, answer: string): string {
  return `Answer to ${question}, from its card, relay verbatim: ${answer}`;
}

export function approveMessage(task: string): string {
  return `Approve ${task}'s plan (bin/hw plan approve), from its card.`;
}

/** The user answered a question block in one of the coordinator's replies (plan T422, Q1a). */
export function replyAnswerMessage(question: string, answer: string): string {
  return `Answer to "${question}", from your reply: ${answer}`;
}
