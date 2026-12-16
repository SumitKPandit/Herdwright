// The conversation: the user's messages and the coordinator's turns in a reading column, notices, the quiet activity
// line (a wake turn's replies, folded) with the board's finished tasks, and the composer.
import { ActivityModel, clock, type ActivityGroup, type BoardColumn } from "./activity.ts";
import { api, byId, element, type ShownEvent } from "./api.ts";
import { notSentNotice, waitingHeading } from "./inbox.ts";
import { ReplyQuestion } from "./reply-question.ts";
import { drawFrames, watchFrames } from "./frames.ts";
import { stepWords, type LineStep } from "./step-words.ts";
import { modelLine } from "./model-line.ts";
import { TAKE_OVER } from "../shared/messages.ts";
import type { AssistantModel } from "../shared/types.ts";

export type ChatEvents = {
  reply(text: string, wake: boolean): void; // a reply arrived: the inbox marks the conversation row
  showPermission(): void; // "permission request" in a waiting message's heading selects that card
};

export class ChatView {
  private readonly turns = byId<HTMLOListElement>("turns");
  private readonly scroller = byId("chat-scroll");
  private readonly waiting = new Map<number, HTMLLIElement>(); // messages not delivered yet, by id
  private readonly assistant: string;
  private readonly events: ChatEvents;
  private wake = false;
  private permissionOpen = false;
  private line: HTMLLIElement | null = null; // what the assistant does now, while a turn runs (T430)
  private step: LineStep = { kind: "working" };
  private readonly asking = new Map<string, string>(); // open permission requests' tools, by id
  private readonly questions = new WeakMap<Element, ReplyQuestion>(); // a reply's question blocks, by element
  private readonly activity = new ActivityModel();
  private readonly logLines = new Map<ActivityGroup, HTMLLIElement>(); // each folded line, by its group
  lastReply: string | null = null;

  constructor(assistant: string, events: ChatEvents) {
    this.assistant = assistant;
    this.events = events;
    const box = byId<HTMLTextAreaElement>("message");
    byId("empty-line").textContent = `Ask ${assistant} anything, or answer what needs you in the list.`; // Q1203
    box.placeholder = `Message ${assistant}`;
    byId("message-label").textContent = `Message to ${assistant}`;
    byId<HTMLFormElement>("composer").addEventListener("submit", (event) => {
      event.preventDefault();
      void this.submit(box);
    });
    this.turns.addEventListener("click", (event) => void this.answer(event.target as Element));
    watchFrames();
    box.addEventListener("keydown", (event) => {
      if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
        event.preventDefault();
        void this.submit(box);
      }
    });
  }

  show(event: ShownEvent): void {
    switch (event.type) {
      case "state":
        if (event.state === "working") {
          if (!this.line) this.step = { kind: "working" };
          this.drawLine(true);
        } else {
          this.line?.remove();
          this.line = null;
        }
        break;
      case "step":
        this.step = event.step;
        this.drawLine();
        break;
      case "permission":
        this.asking.set(event.request.id, event.request.tool);
        this.drawLine();
        break;
      case "permission-closed":
        this.asking.delete(event.id);
        this.drawLine();
        break;
      case "turn":
        this.step = { kind: "working" }; // a turn after a queued message: no idle between, the line stays
        this.drawLine();
        this.wake = event.wake;
        this.activity.turnStarted(event.wake);
        this.lastReply = null;
        break;
      case "reply": {
        const group = this.activity.reply(event.text);
        // each reply is a new message, below anything the user sent: a shown message never changes (T432)
        const body = group ? this.logEntry(group) : this.addTurn("coordinator", this.assistant);
        body.insertAdjacentHTML("beforeend", event.html ?? "");
        drawFrames(body);
        this.lastReply = event.text;
        this.events.reply(event.text, this.wake);
        break;
      }
      case "user": {
        this.activity.userSent();
        const item = this.addItem("turn user", "You");
        item.append(element("p", "bubble", event.text));
        if (event.queued) {
          item.classList.add("queued");
          this.waiting.set(event.id, item);
          this.heading(item);
          this.placeLine(); // above it: the running turn keeps the line
        }
        break;
      }
      case "delivered": {
        const item = this.waiting.get(event.id);
        this.waiting.delete(event.id);
        item?.classList.remove("queued");
        if (item) item.querySelector(".who")!.textContent = "You";
        this.placeLine();
        break;
      }
      case "notice":
        this.notice(event.text, event.takeOver);
        break;
      case "model":
        this.drawModelLine(event);
        return;
      default:
        return;
    }
    this.scroller.scrollTop = this.scroller.scrollHeight;
  }

  /** "Fable 5.2 · high · context 38%" under the message box; the context part in the accent past 40%. */
  private drawModelLine(event: AssistantModel): void {
    const target = byId("model-line");
    const line = modelLine(event);
    target.hidden = !line;
    if (!line) return;
    const last = line.words.length - 1;
    target.replaceChildren(...line.words.flatMap((word, i) => [
      ...(i ? [" · "] : []),
      i === last && line.marked ? element("span", "marked", word) : word,
    ]));
  }

  /** The board was read: a task newly in its Done column is one line in the chat (Q2a). */
  boardRead(columns: BoardColumn[]): void {
    const lines = this.activity.done(columns);
    for (const line of lines) {
      const at = line.indexOf(":") + 1; // "T325 is done:" in bold, then the title
      const text = element("p");
      text.append(element("b", undefined, line.slice(0, at)), line.slice(at));
      this.addItem("turn done", "Herdwright").append(text);
    }
    if (lines.length) this.scroller.scrollTop = this.scroller.scrollHeight;
  }

  /** The body of the newest entry in its folded line, made when it arrives; the line's summary redrawn. */
  private logEntry(group: ActivityGroup): HTMLElement {
    let line = this.logLines.get(group);
    if (!line) {
      line = this.addItem("turn activity", this.assistant);
      const details = element("details");
      details.append(element("summary"), element("ol"));
      details.addEventListener("toggle", () => details.open && details.scrollIntoView({ block: "nearest" })); // the opened entries in view (QA S1576 6)
      line.append(details);
      this.logLines.set(group, line);
    }
    const entry = group.entries.at(-1)!;
    const body = element("div", "body prose");
    const item = element("li");
    item.append(element("time", undefined, clock(entry.time)), body);
    line.querySelector("ol")!.append(item);
    const fold = this.activity.fold(group);
    const summary = line.querySelector("summary")!;
    const icon = byId<HTMLTemplateElement>("fold-icon").content.cloneNode(true);
    summary.replaceChildren(icon, element("b", undefined, fold.label), ` · ${fold.count}`,
      element("time", undefined, fold.from === fold.to ? fold.from : `${fold.from}–${fold.to}`));
    return body;
  }

  /** A permission request opened or closed: waiting messages say what they wait on (Q8). */
  permissions(open: boolean): void {
    this.permissionOpen = open;
    for (const item of this.waiting.values()) this.heading(item);
  }

  /** A click in a reply's question block: an option, or Send under the free-text box (plan T422, Q1a). */
  private async answer(target: Element): Promise<void> {
    const button = target.closest("button");
    const block = button?.closest(".question");
    if (!button || !block) return;
    let question = this.questions.get(block);
    if (!question) this.questions.set(block, (question = new ReplyQuestion(block.getAttribute("data-question") ?? "")));
    const box = block.querySelector("textarea")!;
    const result = button.hasAttribute("data-own") ? question.write(box.value) : question.pick(button.dataset.answer ?? "");
    if ("problem" in result) {
      block.querySelector(".problem")!.textContent = result.problem;
      return;
    }
    const controls = block.querySelectorAll<HTMLButtonElement | HTMLTextAreaElement>("button, textarea");
    const enable = (on: boolean) => controls.forEach((control) => (control.disabled = !on));
    enable(false); // one answer: no second click while it is sent
    if (!(await api.send(result.send))) {
      question.notSent(); // the typed words stay in the box, as the composer keeps them (review S1571)
      enable(true);
      block.querySelector(".problem")!.textContent = notSentNotice(this.assistant);
      return;
    }
    block.querySelector(".problem")!.textContent = "";
    block.append(element("p", "answered", `You answered: ${question.answer}`));
  }

  private heading(item: HTMLLIElement): void {
    const who = item.querySelector(".who")!;
    const text = waitingHeading(this.assistant, this.permissionOpen);
    const link = "permission request";
    if (!text.endsWith(link)) return void (who.textContent = text);
    const select = element("a", undefined, link);
    select.href = "#";
    select.addEventListener("click", (event) => {
      event.preventDefault();
      this.events.showPermission();
    });
    who.replaceChildren(text.slice(0, -link.length), select);
  }

  private async submit(box: HTMLTextAreaElement): Promise<void> {
    const text = box.value.trim();
    if (!text) return;
    box.value = "";
    if (await api.send(text)) return;
    if (!box.value) box.value = text; // never lose what the user typed (QA S1561 G1)
    this.notice(notSentNotice(this.assistant), false);
  }

  private notice(text: string, takeOver: boolean): void {
    const item = this.addItem("turn notice", "Herdwright");
    item.append(element("p", "bubble", text));
    if (takeOver) {
      const button = element("button", "primary", "Take over");
      button.type = "button";
      button.addEventListener("click", () => {
        button.disabled = true;
        void api.send(TAKE_OVER);
      });
      item.append(button);
    }
  }

  private addTurn(kind: string, who: string): HTMLElement {
    const item = this.addItem(`turn ${kind}`, who);
    const body = element("div", "body prose");
    item.append(body);
    return body;
  }

  private addItem(className: string, who: string): HTMLLIElement {
    const item = element("li", className);
    item.append(element("p", "who", who));
    this.turns.append(item);
    this.placeLine();
    return item;
  }

  /** The status line's words: a permission it waits on, else the turn's latest step. Made only as a turn runs (D3). */
  private drawLine(make = false): void {
    if (!this.line) {
      if (!make) return;
      this.line = element("li", "status-line");
      this.line.setAttribute("role", "status");
      this.line.append(element("span", "words"));
    }
    const tool = [...this.asking.values()].at(-1);
    const words = stepWords(tool ? { kind: "permission", tool } : this.step);
    const span = this.line.querySelector<HTMLElement>(".words")!;
    span.textContent = span.title = words;
    this.placeLine();
  }

  /** The line sits under the newest item that is not a queued message: the sent message, then the turn's latest reply,
   *  which lands below a message queued meanwhile (D3, D4, T432). */
  private placeLine(): void {
    if (!this.line) return;
    const last = [...this.turns.children].filter((item) => item !== this.line && !item.classList.contains("queued")).at(-1);
    this.turns.insertBefore(this.line, last ? last.nextSibling : this.turns.firstChild);
  }
}
