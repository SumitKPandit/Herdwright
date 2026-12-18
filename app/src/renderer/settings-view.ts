// T487: the Settings page: a list of groups, the selected group's settings beside it, a Save and Discard per group. The
// rules are in SettingsModel; the values and every change come from the bridge, which runs `bin/hw configure`.
import { api, byId, element } from "./api.ts";
import { SettingsModel, type FieldShown, type GroupShown, type RowShown } from "./settings-model.ts";
import { WORDS } from "./settings-words.ts";
import type { ModelChoice } from "../shared/types.ts";

const COLUMNS = ["session", "model", "effort"]; // the ids of the Models table's header cells, in WORDS.models.columns order

export class SettingsView {
  private readonly model = new SettingsModel();
  private group = "team";
  private visible = false;
  private loaded = false; // the commands answered: until then, and after a failed read, no value is shown as current
  private problem: string | null = null;
  private reading = false;
  private again: boolean | null = null; // a read asked while one runs (and whether it wants the models): run once more when that one ends
  private lastModels: ModelChoice[] = []; // the models of the last open: a re-read after a change keeps them

  constructor() {
    byId("settings-retry").addEventListener("click", () => void this.read(true));
    window.addEventListener("focus", () => this.visible && this.loaded && void this.read(false)); // the coordinator can change the same values in chat (E4)
  }

  /** The page was selected or left; it reads when opened. */
  shown(visible: boolean): void {
    const opened = visible && !this.visible;
    this.visible = visible;
    if (opened) void this.read(true);
  }

  private async read(withModels: boolean): Promise<void> {
    if (this.reading) {
      this.again = withModels || this.again === true;
      return;
    }
    this.reading = true;
    this.draw();
    for (let wanted: boolean | null = withModels; wanted !== null; wanted = this.takeAgain()) await this.load(wanted);
    this.reading = false;
    this.draw();
  }

  private takeAgain(): boolean | null {
    const again = this.again;
    this.again = null;
    return again;
  }

  private async load(withModels: boolean): Promise<void> {
    const answer = await api.readSettings();
    if ("problem" in answer) {
      this.loaded = false;
      this.problem = answer.problem;
    } else {
      const models = withModels || this.model.modelsUnread ? await api.settingsModels(answer.state.runtime) : this.lastModels;
      this.lastModels = models;
      this.model.load(answer.state, answer.team, models);
      this.loaded = true;
      this.problem = null;
    }
  }

  private draw(): void {
    byId("settings-note").hidden = !this.reading || this.loaded;
    byId("settings-note").textContent = WORDS.reading;
    byId("settings-problem-box").hidden = this.loaded || this.reading || this.problem === null;
    byId("settings-problem").textContent = this.problem ? `${WORDS.cannotRead} ${this.problem}` : "";
    byId("settings-split").hidden = !this.loaded;
    if (!this.loaded) return;
    const groups = this.model.groups();
    if (!groups.some((g) => g.id === this.group)) this.group = groups[0].id;
    const focused = document.activeElement instanceof HTMLElement ? document.activeElement.dataset.field : undefined;
    const list = element("ul");
    list.append(...groups.map((g) => this.groupLink(g)));
    byId("settings-groups").replaceChildren(list);
    byId("settings-detail").replaceChildren(...groups.map((g) => this.pane(g)));
    if (focused) byId("settings-detail").querySelector<HTMLElement>(`[data-field="${focused}"]`)?.focus();
  }

  private groupLink(group: GroupShown): HTMLLIElement {
    const item = element("li");
    const button = element("button", "group-link");
    button.type = "button";
    button.dataset.group = group.id;
    if (group.id === this.group) button.setAttribute("aria-current", "true");
    button.append(element("span", "title", group.title), element("span", "meta", group.summary));
    button.addEventListener("click", () => {
      this.group = group.id;
      this.draw();
    });
    item.append(button);
    return item;
  }

  private pane(group: GroupShown): HTMLElement {
    const pane = element("section", "pane");
    pane.dataset.group = group.id;
    pane.hidden = group.id !== this.group;
    pane.append(element("h3", undefined, group.title));
    if (group.id === "models") pane.append(this.modelsIntro(), this.modelsTable(group));
    else for (const row of group.rows) pane.append(this.setting(row));
    pane.append(this.saveBar(group));
    return pane;
  }

  private setting(row: RowShown): HTMLElement {
    if (row.teammates) return this.teammates(row);
    const wrap = element("div", "setting");
    const what = element("div", "what");
    const text =
      WORDS.goAheads[row.id] ?? (row.id === "team-mode" ? WORDS.teamMode : { label: row.label, hint: row.id === "max-sessions" ? WORDS.sessions.hint : "" });
    const label = element("span", "label", text.label);
    label.id = `label-${row.id}`;
    what.append(label);
    if (text.hint) what.append(element("span", "hint", text.hint));
    const control = element("div", "ctl");
    for (const field of row.fields) control.append(this.control(field, label.id));
    wrap.append(what, control);
    return wrap;
  }

  private teammates(row: RowShown): HTMLElement {
    const wrap = element("div", "teammates");
    const head = element("h4", undefined, WORDS.teammates.title);
    head.append(element("span", "tag", WORDS.teammates.readOnly));
    wrap.append(head);
    if (!row.teammates!.length) return (wrap.append(element("p", "note", WORDS.teammates.none)), wrap);
    const table = element("table", "people");
    const body = element("tbody");
    table.append(element("caption", "visually-hidden", `${WORDS.teammates.title}, ${WORDS.teammates.readOnly}`));
    const header = element("tr");
    WORDS.teammates.columns.forEach((name) => header.append(Object.assign(element("th", undefined, name), { scope: "col" })));
    const thead = element("thead");
    thead.append(header);
    table.append(thead);
    for (const mate of row.teammates!) {
      const tr = element("tr");
      const colour = element("td", "colour");
      if (CSS.supports("color", mate.colour)) {
        const swatch = element("span", "swatch");
        swatch.style.setProperty("--swatch", mate.colour); // the browser reads the word; the app keeps no list of colours (E9)
        swatch.setAttribute("aria-hidden", "true");
        colour.append(swatch);
      }
      colour.append(mate.colour);
      tr.append(Object.assign(element("th", undefined, mate.name), { scope: "row" }), colour);
      for (const value of [mate.seniority, mate.model ?? WORDS.teammates.notSet, mate.effort ?? WORDS.teammates.notSet])
        tr.append(element("td", undefined, value));
      body.append(tr);
    }
    table.append(body);
    wrap.append(table);
    return wrap;
  }

  private modelsIntro(): HTMLElement {
    const intro = element("div");
    intro.append(element("p", "intro", WORDS.models.intro));
    if (this.model.modelsUnread) {
      const line = element("p", "problem", WORDS.models.unread);
      line.id = "settings-models-unread";
      intro.append(line);
    }
    return intro;
  }

  private modelsTable(group: GroupShown): HTMLElement {
    const table = element("div", "models");
    table.setAttribute("role", "table");
    table.setAttribute("aria-label", "Model and effort for every session and for each step");
    const head = element("div", "mt-head");
    head.setAttribute("role", "row");
    WORDS.models.columns.forEach((name, i) =>
      head.append(Object.assign(element("span", undefined, name), { role: "columnheader", id: `header-${COLUMNS[i]}` })),
    );
    table.append(head);
    for (const row of group.rows) {
      const line = element("div", row.id === "all" ? "mt-row every" : "mt-row");
      line.setAttribute("role", "row");
      const name = element("span", "mt-name", row.label);
      name.id = `label-${row.id}`;
      line.append(name);
      for (const field of row.fields) {
        const cell = element("span");
        cell.setAttribute("role", "cell");
        cell.append(this.control(field, name.id));
        line.append(cell);
      }
      table.append(line);
    }
    return table;
  }

  /** The control of one field, drawn from the model; its changes go to the model, which holds them until Save. */
  private control(field: FieldShown, labelId: string): HTMLElement {
    const edit = (value: string | boolean | number | null) => {
      this.model.edit(field.id, value);
      this.draw();
    };
    if (field.kind === "toggle") {
      const box = element("input", "box");
      box.type = "checkbox";
      box.checked = field.value === true;
      box.dataset.field = field.id;
      box.setAttribute("aria-labelledby", labelId);
      box.addEventListener("change", () => edit(box.checked));
      return box;
    }
    if (field.kind === "count") {
      const count = element("input", "count");
      count.type = "number";
      count.min = "1";
      count.inputMode = "numeric";
      count.placeholder = WORDS.sessions.none;
      count.value = field.value === null ? "" : String(field.value);
      count.dataset.field = field.id;
      count.setAttribute("aria-labelledby", labelId);
      count.addEventListener("input", () => edit(count.value === "" ? null : Number(count.value)));
      return count;
    }
    if (field.kind === "clear-only") {
      const wrap = element("span", "clear-only", typeof field.value === "string" ? field.value : WORDS.models.variantNotSet);
      const clear = element("button", "quiet", WORDS.models.variantClear);
      clear.type = "button";
      clear.dataset.field = field.id;
      clear.disabled = field.value === null;
      clear.addEventListener("click", () => edit(null));
      wrap.append(clear);
      return wrap;
    }
    const select = element("select");
    select.dataset.field = field.id;
    select.setAttribute("aria-labelledby", `${labelId} header-${field.id.split(":")[0]}`); // row, then column: "QA Model"
    select.disabled = field.off;
    for (const option of field.options) {
      const choice = element("option", undefined, this.optionLabel(field, option.label, option.value, option.listed));
      choice.value = option.value ?? "";
      choice.selected = option.value === field.value;
      select.append(choice);
    }
    select.addEventListener("change", () => edit(select.value === "" ? null : select.value));
    if (!field.note) return select;
    const wrap = element("span", "with-note");
    const note = element("span", "note", field.note);
    note.dataset.note = field.id;
    wrap.append(select, note);
    return wrap;
  }

  /** The words of the empty choice: a step's reads as using the every-session value, every session's as not set. */
  private optionLabel(field: FieldShown, label: string, value: string | null, listed: boolean): string {
    if (value === null && field.inherited) return `${WORDS.models.sameAsEverySession} (${field.inherited})`;
    if (value === null && field.id.endsWith(":all")) return WORDS.models.notSet;
    if (value === null) return WORDS.models.sameAsEverySession;
    return listed ? label : `${label} (${WORDS.models.notInList})`;
  }

  private saveBar(group: GroupShown): HTMLElement {
    const bar = element("div", "savebar");
    const status = element("p", "status", group.status);
    status.dataset.status = group.id;
    status.classList.toggle(
      "refused",
      group.rows.some((r) => r.fields.some((f) => f.problem)),
    );
    const actions = element("span", "actions");
    const discard = element("button", undefined, WORDS.discard);
    discard.type = "button";
    discard.disabled = !group.changed;
    discard.dataset.discard = group.id;
    discard.addEventListener("click", () => {
      this.model.discard(group.id);
      this.draw();
    });
    const save = element("button", "primary", WORDS.save);
    save.type = "button";
    save.disabled = !group.changed;
    save.dataset.save = group.id;
    save.addEventListener("click", () => void this.save(group.id));
    actions.append(discard, save);
    bar.append(status, actions);
    return bar;
  }

  private async save(group: string): Promise<void> {
    await this.model.save(group, (change) => api.changeSetting(change));
    this.draw();
    // `draw` rebuilds the visible status line, so a screen reader hears this one region, which is never rebuilt
    byId("settings-live").textContent = this.model.groups().find((g) => g.id === group)?.status ?? "";
    await this.read(false); // the commands' own answer: what they hold now, not what the page thinks
  }
}
