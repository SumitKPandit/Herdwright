// The selected card in the content area: its text at the reading measure, Zed's last reply, the answer box and the
// card's actions. The state lives in NeedsModel; this draws it and turns clicks into the fixed coordinator messages.
import { api, byId, element } from "./api.ts";
import { age, questionParts, type Card, type NeedsModel } from "./needs.ts";
import type { PermissionRequest } from "../shared/types.ts";

const KINDS: Record<string, string> = {
  question: "question", "plan awaiting approval": "plan to approve", "ready for review": "ready for review", "waiting on you": "waits on you",
};

export type CardEvents = {
  acted(key: string): void; // the user sent, approved, put off, allowed or denied: the inbox selects the next card
  select(key: string): void; // "See the worker's screen"
};

export class CardView {
  private readonly assistant: string;
  private readonly needs: NeedsModel;
  private readonly events: CardEvents;
  private readonly drafts = new Map<string, string>(); // what the user typed in an answer box, kept across redraws
  private readonly formatted = new Map<string, string>(); // a card's text as HTML, by text

  constructor(assistant: string, needs: NeedsModel, events: CardEvents) {
    this.assistant = assistant;
    this.needs = needs;
    this.events = events;
  }

  /** Draws a card ("card:<key>") or a permission ("permission:<id>"); worker is the row of the card's worker, if one runs. */
  show(key: string, worker: string | null): void {
    const view = byId("card-view");
    const tools = byId("content-tools");
    tools.replaceChildren();
    view.classList.toggle("permission", key.startsWith("permission:"));
    const permission = this.needs.permissions.find((p) => `permission:${p.id}` === key);
    if (permission) return this.permission(permission, view);
    const card = this.needs.open.concat(this.needs.later).find((c) => `card:${c.key}` === key);
    if (card) this.card(card, worker, view, tools);
  }

  /** The age in the header, kept current without redrawing the card (and the box the user types in). */
  refreshAge(key: string): void {
    const card = this.needs.open.concat(this.needs.later).find((c) => `card:${c.key}` === key);
    if (card) byId("content-meta").textContent = age(card.since, new Date());
  }

  private card(card: Card, worker: string | null, view: HTMLElement, tools: HTMLElement): void {
    const { number, text: words } = questionParts(card);
    byId("content-title").textContent = [card.task, KINDS[card.kind] ?? card.kind, number].filter(Boolean).join(" ");
    byId("content-meta").textContent = age(card.since, new Date());
    const measure = element("div", "measure");
    measure.append(this.formattedText(words, "text prose"));
    if (card.kind === "plan awaiting approval" && card.task) measure.append(this.plan(card.task));
    if (card.reply) measure.append(element("p", "reply", `${this.assistant}: ${card.reply}`));
    const actions = element("div", "actions");
    if (card.sent) actions.append(element("span", "sent", `Sent to ${this.assistant}.`));
    for (const action of this.needs.actions(card.key)) {
      if (action === "Send") this.answerBox(card, measure, actions);
      else if (action === "Approve") actions.append(this.button("Approve", "primary", () => this.send(card.key, this.needs.approve(card.key))));
      else if (action === "Open PR") actions.append(this.button("Open PR", "primary", () => void api.open(this.needs.link(card.key)!)));
      else if (action === "Later") tools.append(this.button("Later", "quiet", () => { this.needs.putOff(card.key); this.events.acted(`card:${card.key}`); }));
    }
    if (worker) actions.append(this.button("See the worker’s screen", "quiet", () => this.events.select(worker)));
    measure.append(actions);
    view.replaceChildren(measure);
  }

  /** Text formatted in the main process (raw HTML escaped, reply.ts); plain until it arrives. */
  private formattedText(source: string, className: string): HTMLElement {
    const text = element("div", className);
    const html = this.formatted.get(source);
    if (html !== undefined) text.innerHTML = html;
    else {
      text.append(element("p", undefined, source));
      void api.renderCard(source).then((formatted) => {
        this.formatted.set(source, formatted);
        if (text.isConnected) text.innerHTML = formatted;
      });
    }
    return text;
  }

  /** The plan a card asks the user to approve, read from the board (design F4), so it is read before Approve. */
  private plan(task: string): HTMLElement {
    const section = element("section", "plan");
    section.setAttribute("aria-label", "The plan");
    section.append(element("p", "state-note", "Reading the plan…"));
    void api.board(`/plan/${task}`).then((answer) => {
      if (!section.isConnected) return;
      if (answer.ok) section.replaceChildren(this.formattedText(answer.body, "prose"));
      else section.replaceChildren(element("p", "state-note error", `The plan could not be read: ${answer.problem}.`));
    });
    return section;
  }

  private answerBox(card: Card, measure: HTMLElement, actions: HTMLElement): void {
    const box = element("textarea");
    box.rows = 3;
    box.placeholder = "Your answer";
    box.setAttribute("aria-label", `Answer to ${card.key}`);
    box.value = this.drafts.get(card.key) ?? "";
    box.addEventListener("input", () => this.drafts.set(card.key, box.value));
    const problem = element("span", "problem");
    problem.setAttribute("aria-live", "polite");
    const send = () => {
      const result = this.needs.answer(card.key, box.value);
      if ("problem" in result) {
        problem.textContent = result.problem;
        box.setAttribute("aria-invalid", "true");
        return;
      }
      this.drafts.delete(card.key);
      this.send(card.key, result.send);
    };
    box.addEventListener("keydown", (event) => {
      if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
        event.preventDefault();
        send();
      }
    });
    measure.append(box);
    actions.append(this.button(`Send to ${this.assistant}`, "primary", send), problem);
  }

  private permission(request: PermissionRequest, view: HTMLElement): void {
    byId("content-title").textContent = "Permission request";
    byId("content-meta").textContent = "";
    const measure = element("div", "measure");
    measure.append(element("p", "lead", `${this.assistant} wants to use ${request.tool}`), element("pre", "input", request.input));
    const actions = element("div", "actions");
    const answer = (allow: boolean) => () => {
      for (const b of actions.querySelectorAll("button")) b.disabled = true;
      void api.answerPermission(request.id, allow);
      this.events.acted(`permission:${request.id}`);
    };
    for (const action of this.needs.actions(request.id)) {
      actions.append(action === "Allow" ? this.button("Allow", "primary", answer(true)) : this.button("Deny", "", answer(false)));
    }
    measure.append(actions);
    view.replaceChildren(measure);
  }

  private send(key: string, message: string): void {
    void api.send(message);
    this.events.acted(`card:${key}`);
  }

  private button(label: string, className: string, onClick: () => void): HTMLButtonElement {
    const button = element("button", className || undefined, label);
    button.type = "button";
    button.addEventListener("click", onClick);
    return button;
  }
}
