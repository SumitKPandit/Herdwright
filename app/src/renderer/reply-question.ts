// A question block in a reply, without the DOM: one answer, picked or written, sent as the fixed message.
import { replyAnswerMessage } from "../shared/messages.ts";

export class ReplyQuestion {
  private readonly question: string;
  answer: string | null = null;

  constructor(question: string) {
    this.question = question;
  }

  pick(label: string): { send: string } | { problem: string } {
    return this.give(label);
  }

  write(text: string): { send: string } | { problem: string } {
    return this.give(text.trim());
  }

  /** The answer did not reach the coordinator: the question may be answered again. */
  notSent(): void {
    this.answer = null;
  }

  private give(answer: string): { send: string } | { problem: string } {
    if (this.answer !== null) return { problem: "Already answered." };
    if (!answer) return { problem: "Write an answer first." };
    this.answer = answer;
    return { send: replyAnswerMessage(this.question, answer) };
  }
}
