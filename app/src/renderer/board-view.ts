// The board in the content area (T427): the stages and their cards, or a task's detail. The rules live in BoardModel;
// this draws them and keeps the focused control across redraws.
import { byId, element } from "./api.ts";
import type { BoardCard, BoardColumn } from "./activity.ts";
import { questionWords, type BoardModel, type TaskDetail } from "./board.ts";
import { firstLine, WORKER_STATES } from "./inbox.ts";

export type BoardEvents = {
  changed(): void; // a list was opened, a task or a session chosen, or Back: redraw
};

const NO_WORKER = "No worker is running on this task.";

export class BoardView {
  private readonly model: BoardModel;
  private readonly events: BoardEvents;

  constructor(model: BoardModel, events: BoardEvents) {
    this.model = model;
    this.events = events;
  }

  /** Draws the stages, or the open task's detail; a control focused before is focused again. */
  show(detail: TaskDetail | null): void {
    const focused = (document.activeElement as HTMLElement | null)?.dataset.key;
    byId("stages").hidden = detail !== null;
    byId("task-detail").hidden = detail === null;
    byId("board-screen").hidden = !detail?.shown;
    if (detail) this.detail(detail);
    else byId("stages").replaceChildren(...this.model.stages.map((s, i) => this.stage(s, i)));
    if (focused)
      byId("board-view")
        .querySelector<HTMLElement>(`[data-key="${CSS.escape(focused)}"]`)
        ?.focus();
  }

  private stage(stage: BoardColumn, index: number): HTMLElement {
    const section = element("section", ["stage", stage.finished ? "finished" : "", stage.cards.length ? "" : "empty"].filter(Boolean).join(" "));
    const top = element("div", "top");
    const title = element("h3", undefined, stage.name);
    title.id = `stage-${index}`;
    section.setAttribute("aria-labelledby", title.id);
    top.append(title, element("span", "count", String(stage.cards.length + stage.more)));
    section.append(top);
    if (!stage.cards.length) {
      section.append(element("p", "none", "None"));
      return section;
    }
    const shown = this.model.stage(stage);
    const cards = element("ul", "cards");
    cards.append(...shown.cards.map((c) => this.card(c)));
    section.append(cards);
    if (shown.older) section.append(element("p", "more", shown.older));
    if (shown.button)
      section.append(
        this.button(["quiet", "expand"], shown.button, `stage:${stage.name}`, () => this.model.toggle(stage.name), {
          "aria-expanded": String(shown.button === "Show fewer"),
        }),
      );
    return section;
  }

  /** A task's card, as board/index.html draws it: live dot, task, ticket, tokens, title, marks; the whole title on hover. */
  private card(card: BoardCard): HTMLLIElement {
    const head = element("span", "head");
    if (card.running) {
      const live = element("span", "live");
      live.title = "A worker is on it now";
      live.append(element("span", "visually-hidden", "Working now."));
      head.append(live);
    }
    head.append(element("span", "task", card.task));
    if (card.ticket) head.append(element("span", "ticket", card.ticket));
    if (card.tokens) head.append(element("span", "tokens", `${card.tokens} tokens`));
    const button = this.button(
      ["task-card"],
      null,
      `task:${card.task}`,
      () => this.model.open(card.task),
      {},
      () => byId("content-title").focus(),
    ); // the card is gone once the detail draws: focus its heading
    button.append(head, element("span", "title", card.title));
    if (card.marks.length) {
      const marks = element("span", "marks");
      marks.append(...card.marks.map((m) => element("span", "mark", m)));
      button.append(marks);
    }
    if (card.not_counted) button.append(element("span", "visually-hidden", card.not_counted));
    button.title = [card.title, card.not_counted].filter(Boolean).join("\n");
    const item = element("li");
    item.append(button);
    return item;
  }

  private detail(detail: TaskDetail): void {
    const parts: HTMLElement[] = [
      this.button(
        ["quiet", "back"],
        "Back to the board",
        "back",
        () => this.model.back(),
        {},
        () =>
          byId("board-view")
            .querySelector<HTMLElement>(`[data-key="${CSS.escape(`task:${detail.task}`)}"]`)
            ?.focus(),
      ),
      element("p", "detail-stage", detail.stage),
    ];
    if (detail.sessions.length) {
      parts.push(
        this.list(
          "Sessions",
          "sessions",
          detail.sessions.map((w) => {
            const button = this.button([], null, `session:${w.session}`, () => this.model.showSession(w.session), {
              "aria-pressed": String(w.session === detail.shown?.session),
            });
            button.append(element("span", undefined, w.session), element("span", "meta", `${w.hat}, ${WORKER_STATES[w.state] ?? w.state}`));
            return button;
          }),
        ),
      );
    } else parts.push(element("p", "no-worker", NO_WORKER));
    if (detail.questions.length) {
      parts.push(
        this.list(
          "Open questions",
          "questions",
          detail.questions.map((q) => {
            const text = element("span", undefined, firstLine(questionWords(q))); // answered in the conversation (T434)
            text.title = questionWords(q);
            return text;
          }),
        ),
      );
    }
    byId("task-detail").replaceChildren(...parts);
  }

  private list(heading: string, className: string, buttons: HTMLElement[]): HTMLElement {
    const section = element("section");
    const title = element("h3", undefined, heading);
    title.id = `detail-${className}`;
    section.setAttribute("aria-labelledby", title.id);
    const list = element("ul", className);
    list.append(
      ...buttons.map((b) => {
        const item = element("li");
        item.append(b);
        return item;
      }),
    );
    section.append(title, list);
    return section;
  }

  /** A button the board draws: its key keeps focus across redraws; a click changes the model, the window redraws, then
   * `focusAfter` places focus when the button itself is gone (open, Back). */
  private button(
    classes: string[],
    text: string | null,
    key: string,
    act: () => void,
    attributes: Record<string, string> = {},
    focusAfter?: () => void,
  ): HTMLButtonElement {
    const button = element("button", classes.join(" ") || undefined, text ?? undefined);
    button.type = "button";
    button.dataset.key = key;
    for (const [name, value] of Object.entries(attributes)) button.setAttribute(name, value);
    button.addEventListener("click", () => {
      act();
      this.events.changed();
      focusAfter?.();
    });
    return button;
  }
}
