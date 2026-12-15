// The Needs-you pane: the board's items as cards, the coordinator's permission requests on top, the Later pile at
// the foot. The state lives in NeedsModel; this draws it and turns clicks into the fixed coordinator messages.
import { api, byId, element } from "./api.ts";
import { NeedsModel, age, type Card } from "./needs.ts";
import type { CoordinatorEvent, NeedsItem, PermissionRequest } from "../shared/types.ts";

const POLL_MS = 5000;
const KINDS: Record<string, string> = {
  question: "question", "plan awaiting approval": "plan to approve", "ready for review": "ready for review", "waiting on you": "waits on you",
};

export class NeedsView {
  private readonly model: NeedsModel;
  private readonly assistant: string;
  private readonly drafts = new Map<string, string>(); // what the user typed in an answer box, kept across redraws
  private loaded = false;
  private shown = ""; // what the pane last drew: a poll that changes nothing redraws nothing (a redraw replays the cards' entry)

  constructor(assistant: string) {
    this.assistant = assistant;
    let store: Storage | null = null;
    try {
      store = localStorage;
    } catch {
      // no storage: the pile lives for this window only
    }
    this.model = new NeedsModel(store);
    void this.poll();
    setInterval(() => void this.poll(), POLL_MS);
  }

  /** The coordinator's permission requests, and its turn's end, which reopens a sent card the board still lists. */
  async coordinatorEvent(event: CoordinatorEvent, lastReply: string | null): Promise<void> {
    if (event.type === "permission") this.model.addPermission(event.request);
    else if (event.type === "permission-closed") this.model.closePermission(event.id);
    else if (event.type === "state" && event.state === "idle") {
      await this.poll(); // a card the turn answered leaves first, so it does not flash open again
      this.model.turnEnded(lastReply);
    } else return;
    this.draw();
  }

  private async poll(): Promise<void> {
    const answer = await api.board("/board.json");
    const note = byId("needs-note");
    if (!answer.ok) {
      note.textContent = `The board is not answering: ${answer.problem}. Retrying.`;
      note.className = "state-note error";
      note.hidden = false;
      return;
    }
    this.loaded = true;
    this.model.update((JSON.parse(answer.body) as { needs_input: NeedsItem[] }).needs_input);
    this.draw();
  }

  private draw(): void {
    const { open, later, permissions } = this.model;
    const shown = JSON.stringify([open, later, permissions, this.loaded]);
    if (shown === this.shown) return this.refreshAges(open);
    this.shown = shown;
    const note = byId("needs-note");
    note.className = "state-note";
    note.textContent = "Nothing needs you.";
    note.hidden = !this.loaded || !this.model.empty;
    byId("needs-count").textContent = open.length + permissions.length ? String(open.length + permissions.length) : "";
    byId("permissions").replaceChildren(...permissions.map((p) => this.permissionCard(p)));
    this.keepFocus(() => byId("cards").replaceChildren(...open.map((c) => this.card(c))));
    const pile = byId<HTMLDetailsElement>("later");
    pile.hidden = later.length === 0;
    byId("later-summary").textContent = `Later (${later.length})`;
    byId("later-list").replaceChildren(...later.map((c) => this.laterRow(c)));
  }

  private refreshAges(open: Card[]): void {
    const now = new Date();
    for (const card of open) {
      const cell = document.querySelector(`#cards [data-key="${CSS.escape(card.key)}"] .age`);
      if (cell) cell.textContent = age(card.since, now);
    }
  }

  /** Redraws without losing the answer box the user is typing in. */
  private keepFocus(redraw: () => void): void {
    const focused = document.activeElement as HTMLTextAreaElement | null;
    const key = focused?.dataset.key;
    const caret = focused?.selectionStart ?? null;
    redraw();
    if (!key) return;
    const box = document.querySelector<HTMLTextAreaElement>(`textarea[data-key="${CSS.escape(key)}"]`);
    box?.focus();
    if (box && caret !== null) box.setSelectionRange(caret, caret);
  }

  private card(card: Card): HTMLLIElement {
    const item = element("li", "card");
    item.dataset.key = card.key;
    const head = element("p", "head");
    head.append(element("span", "task", card.task ?? ""), element("span", "kind", KINDS[card.kind] ?? card.kind),
      element("span", "age", age(card.since, new Date())));
    item.append(head, element("p", "text", card.text));
    if (card.reply) item.append(element("p", "reply", card.reply));
    const actions = element("div", "actions");
    if (card.sent) actions.append(element("span", "sent", `Sent to ${this.assistant}.`));
    for (const action of this.model.actions(card.key)) {
      if (action === "Send") this.answerBox(card, item, actions);
      else if (action === "Approve") actions.append(this.button("Approve", "primary", () => this.sendFor(this.model.approve(card.key))));
      else if (action === "Open PR") actions.append(this.button("Open PR", "", () => void api.open(this.model.link(card.key)!)));
      else if (action === "Later") actions.append(this.button("Later", "quiet", () => { this.model.putOff(card.key); this.draw(); }));
    }
    item.append(actions);
    return item;
  }

  private answerBox(card: Card, item: HTMLLIElement, actions: HTMLElement): void {
    const box = element("textarea");
    box.dataset.key = card.key;
    box.rows = 2;
    box.setAttribute("aria-label", `Answer to ${card.key}`);
    box.value = this.drafts.get(card.key) ?? "";
    box.addEventListener("input", () => this.drafts.set(card.key, box.value));
    const problem = element("span", "problem");
    problem.setAttribute("aria-live", "polite");
    const send = () => {
      const result = this.model.answer(card.key, box.value);
      if ("problem" in result) {
        problem.textContent = result.problem;
        box.setAttribute("aria-invalid", "true");
        return;
      }
      this.drafts.delete(card.key);
      this.sendFor(result.send);
    };
    box.addEventListener("keydown", (event) => {
      if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
        event.preventDefault();
        send();
      }
    });
    item.append(box);
    actions.append(this.button("Send", "primary", send), problem);
  }

  private permissionCard(request: PermissionRequest): HTMLLIElement {
    const item = element("li", "card permission");
    item.append(element("p", "text", `${this.assistant} wants to use ${request.tool}`), element("pre", "input", request.input));
    const actions = element("div", "actions");
    const answer = (allow: boolean) => () => {
      for (const b of actions.querySelectorAll("button")) b.disabled = true;
      void api.answerPermission(request.id, allow);
    };
    for (const action of this.model.actions(request.id)) {
      actions.append(action === "Allow" ? this.button("Allow", "primary", answer(true)) : this.button("Deny", "", answer(false)));
    }
    item.append(actions);
    return item;
  }

  private laterRow(card: Card): HTMLLIElement {
    const row = element("li");
    const button = this.button("", "", () => { this.model.reopen(card.key); this.draw(); });
    button.append(element("span", "task", card.task ?? ""), element("span", "text", card.text));
    row.append(button);
    return row;
  }

  private sendFor(message: string): void {
    void api.send(message);
    this.draw();
  }

  private button(label: string, className: string, onClick: () => void): HTMLButtonElement {
    const button = element("button", className || undefined, label);
    button.type = "button";
    button.addEventListener("click", onClick);
    return button;
  }
}
