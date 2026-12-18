// T455: the model line under the message box, and the picker it opens (design: round 2, approved Q1333/Q1339). With
// choices the model and effort are one button and the context stands apart; without (OpenCode, Q1327) the line is text.
import { api, byId, element } from "./api.ts";
import { modelLine } from "./model-line.ts";
import { chosen, effortFor } from "./model-picker.ts";
import type { AssistantModel, ModelChoice } from "../shared/types.ts";

// Iconoir (MIT), regular set, as the app's other icons: nav-arrow-down and check
const ICON = {
  down: '<path d="M6 9L12 15L18 9" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round"/>',
  check: '<path d="M5 13L9 17L19 7" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round"/>',
};
const STEP: Record<string, number> = { ArrowDown: 1, ArrowRight: 1, ArrowUp: -1, ArrowLeft: -1 };

function icon(name: keyof typeof ICON): Element {
  const t = document.createElement("template");
  t.innerHTML = `<svg class="icon" viewBox="0 0 24 24" fill="none" stroke-width="1.5" aria-hidden="true" focusable="false">${ICON[name]}</svg>`;
  return t.content.firstElementChild!;
}

export class ModelPickerView {
  private readonly line = byId("model-line");
  private readonly panel = byId("picker");
  private choices: ModelChoice[] = [];
  private asked = false;
  private shown: AssistantModel = {};
  private waiting: string | null = null;
  private draft: { choice: ModelChoice | undefined; effort: string | undefined } | null = null; // set while open
  private replying = false;

  constructor() {
    this.panel.addEventListener("keydown", (event) => this.key(event));
    document.addEventListener("mousedown", (event) => {
      const target = event.target as Element;
      if (this.draft && !this.panel.contains(target) && !target.closest?.(".pick")) this.close(false);
    });
  }

  /** The assistant's model, effort and context, as the last `"model"` event told them. */
  show(model: AssistantModel): void {
    this.shown = model;
    if (!this.asked) {
      this.asked = true;
      void api.modelChoices().then((choices) => {
        this.choices = choices;
        this.draw();
      });
    }
    this.draw();
  }

  /** A pick made mid-reply ("Opus 5.5 · high"), or null once it applied. */
  wait(waiting: string | null): void {
    this.waiting = waiting;
    this.draw();
  }

  /** Whether a reply runs: a pick then waits for its end (Q1328), and the open panel's footer says so. */
  setReplying(replying: boolean): void {
    this.replying = replying;
    const foot = this.panel.querySelector(".foot");
    if (foot) foot.textContent = this.footText();
  }

  private footText(): string {
    return this.replying ? "Applies after this reply, and at the next start." : "Applies to the next reply, and at the next start.";
  }

  private draw(): void {
    const line = modelLine(this.shown);
    this.line.hidden = !line;
    if (!line) return;
    if (!this.choices.length || !this.shown.model) {
      const last = line.words.length - 1;
      this.line.replaceChildren(
        ...line.words.flatMap((word, i) => [...(i ? [" · "] : []), i === last && line.marked ? element("span", "marked", word) : word]),
      );
      return;
    }
    const pick = element("button", "pick");
    pick.type = "button";
    pick.append(element("span", "model", this.shown.model));
    if (this.shown.effort) pick.append(element("span", "effort", this.shown.effort));
    pick.append(icon("down"));
    pick.setAttribute("aria-haspopup", "dialog");
    pick.setAttribute("aria-expanded", String(Boolean(this.draft)));
    pick.setAttribute("aria-label", `Model ${[this.shown.model, this.shown.effort].filter(Boolean).join(" · ")}. Change model and effort`);
    pick.title = "Change the assistant's model and effort";
    pick.addEventListener("click", () => (this.draft ? this.close() : this.open()));
    const parts: Node[] = [pick];
    if (this.waiting) parts.push(element("span", "waits", `${this.waiting} applies after this reply`));
    if (this.shown.context !== undefined) parts.push(element("span", "context" + (line.marked ? " marked" : ""), line.words.at(-1)));
    this.line.replaceChildren(...parts);
  }

  private open(): void {
    this.draft = chosen(this.choices, this.shown);
    this.panel.hidden = false;
    this.draw();
    this.drawPanel("model");
  }

  private close(refocus = true): void {
    this.draft = null;
    this.panel.hidden = true;
    this.draw();
    if (refocus) this.line.querySelector<HTMLButtonElement>(".pick")?.focus();
  }

  private drawPanel(focus: "model" | "effort"): void {
    const draft = this.draft!;
    const models = this.group("models", "Model");
    for (const choice of this.choices) models.append(this.radio(choice.name, choice === draft.choice, () => this.chooseModel(choice), choice.description));
    const parts: Node[] = [element("h3", undefined, "Model"), models];
    const choice = draft.choice;
    if (choice?.efforts.length) {
      const efforts = this.group("efforts", "Effort");
      for (const effort of choice.efforts) efforts.append(this.radio(effort, effort === draft.effort, () => this.apply(choice, effort)));
      parts.push(element("hr"), element("h3", undefined, "Effort"), efforts);
    } else if (choice) {
      parts.push(
        element("hr"),
        element("h3", undefined, "Effort"),
        element("p", "none", "This model has no effort setting. Your saved effort is kept for later."),
      );
    }
    parts.push(element("p", "foot", this.footText()));
    this.panel.replaceChildren(...parts);
    const target =
      focus === "effort"
        ? this.panel.querySelector<HTMLElement>(".efforts [aria-checked=true]")
        : (this.panel.querySelector<HTMLElement>(".models [aria-checked=true]") ?? this.panel.querySelector<HTMLElement>(".models button"));
    target?.focus();
  }

  private group(className: string, label: string): HTMLDivElement {
    const group = element("div", className);
    group.setAttribute("role", "radiogroup");
    group.setAttribute("aria-label", label);
    return group;
  }

  private radio(text: string, checked: boolean, onPick: () => void, description?: string): HTMLButtonElement {
    const button = element("button");
    button.type = "button";
    button.setAttribute("role", "radio");
    button.setAttribute("aria-checked", String(checked));
    button.tabIndex = checked ? 0 : -1;
    button.append(element("span", "name", text));
    if (description !== undefined) {
      button.append(icon("check"));
      if (description) button.append(element("span", "desc", description));
    }
    button.addEventListener("click", onPick);
    return button;
  }

  /** A model with efforts moves to its Effort row; one with none is picked at once. */
  private chooseModel(choice: ModelChoice): void {
    const draft = this.draft!;
    draft.choice = choice;
    draft.effort = effortFor(choice, draft.effort ?? this.shown.effort);
    if (!choice.efforts.length) this.apply(choice, undefined);
    else this.drawPanel("effort");
  }

  private apply(choice: ModelChoice, effort: string | undefined): void {
    this.close();
    void api.pickModel(choice, effort);
  }

  private key(event: KeyboardEvent): void {
    if (event.key === "Escape") {
      event.preventDefault();
      this.close();
      return;
    }
    const target = event.target as HTMLElement;
    const group = target.closest("[role=radiogroup]");
    if (!group) return;
    const items = [...group.querySelectorAll<HTMLButtonElement>("button")];
    const step = STEP[event.key];
    if (step) {
      event.preventDefault();
      const next = items[(items.indexOf(target as HTMLButtonElement) + step + items.length) % items.length];
      for (const item of items) item.tabIndex = -1;
      next.tabIndex = 0;
      next.focus();
    } else if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      target.click();
    }
  }
}
