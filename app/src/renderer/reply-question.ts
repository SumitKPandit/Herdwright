// A question block in a reply, without the DOM: one answer, picked or written, sent as the fixed message. A question
// `bin/hw next` brought carries its Q-id, and its answer is relayed by it (T434).
import { answerMessage, approveMessage, changesMessage, replyAnswerMessage } from "../shared/messages.ts";

export class ReplyQuestion {
  answer: string | null = null;
  private readonly message: (answer: string) => string;

  constructor(question: string, id?: string | null) {
    this.message = id ? (answer) => answerMessage(id, answer) : (answer) => replyAnswerMessage(question, answer);
  }

  pick(label: string): { send: string } | { problem: string } {
    return this.give(label, this.message(label));
  }

  write(text: string): { send: string } | { problem: string } {
    return this.give(text.trim(), this.message(text.trim()));
  }

  /** The answer did not reach the coordinator: the question may be answered again. */
  notSent(): void {
    this.answer = null;
  }

  protected give(answer: string, message: string): { send: string } | { problem: string } {
    if (this.answer !== null) return { problem: "Already answered." };
    if (!answer) return { problem: "Write an answer first." };
    this.answer = answer;
    return { send: message };
  }
}

/** A plan's approve block: Approve, or changes in the user's words. */
export class PlanApproval extends ReplyQuestion {
  private readonly task: string;

  constructor(task: string) {
    super(task);
    this.task = task;
  }

  override pick(label: string): { send: string } | { problem: string } {
    return this.give(label, approveMessage(this.task));
  }

  override write(text: string): { send: string } | { problem: string } {
    return this.give(text.trim(), changesMessage(this.task, text.trim()));
  }
}
