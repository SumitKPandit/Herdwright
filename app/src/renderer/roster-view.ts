// T489: the Team group's roster and its dialogs, drawn from RosterModel. One persistent <dialog> lives in the document, not
// in the pane, because the Settings page rebuilds its panes on every draw. The rules (what a dialog offers, what a change
// sends) are the model's; this file only draws them and passes the user's input back.
import { api, element } from "./api.ts";
import { face } from "./face.ts";
import type { FormShown, RemoveShown } from "./roster-model.ts";
import { RosterModel } from "./roster-model.ts";
import type { OptionShown } from "./settings-model.ts";
import { WORDS } from "./settings-words.ts";

const swatch = (colour: string): HTMLElement | null => {
  if (!CSS.supports("color", colour)) return null; // a word the browser cannot read gets none; the app keeps no list of colours
  const dot = element("span", "swatch");
  dot.style.setProperty("--swatch", colour);
  dot.setAttribute("aria-hidden", "true");
  return dot;
};

const button = (text: string, attributes: Record<string, string>, className?: string): HTMLButtonElement => {
  const node = element("button", className, text);
  node.type = "button";
  Object.assign(node.dataset, attributes);
  return node;
};

export class RosterView {
  private readonly model = new RosterModel({
    propose: (shown) => api.proposeTeammate(shown),
    change: (change) => api.changeTeam(change),
    pickFace: () => api.pickFace(),
    release: (path) => api.releaseFace(path),
  });
  private readonly dialog = element("dialog");
  private readonly onChanged: () => void;
  private busy = false;
  private advanced: boolean | null = null; // the advanced part's open state, kept across redraws; null until the user toggles it
  private rehireProblem: string | null = null;

  constructor(onChanged: () => void) {
    this.onChanged = onChanged;
    this.dialog.id = "roster-dialog";
    this.dialog.addEventListener("close", () => this.model.close()); // Escape, or our own close
    document.body.append(this.dialog);
  }

  load(...read: Parameters<RosterModel["load"]>): void {
    this.model.load(...read);
    if (this.dialog.open) this.drawDialog();
  }

  // ------------------------------------------------------------------ the roster

  list(): HTMLElement {
    const wrap = element("div", "teammates");
    const head = element("div", "hire-head");
    head.append(element("h4", undefined, WORDS.teammates.title), button(WORDS.roster.add, { add: "" }, "outline"));
    head.querySelector("button")!.addEventListener("click", () => void this.open(() => this.model.openAdd()));
    wrap.append(head);
    const rows = this.model.rows();
    if (!rows.length) wrap.append(element("p", "note", WORDS.teammates.none));
    else {
      const roster = element("ul", "roster");
      for (const row of rows) roster.append(this.mateRow(row));
      wrap.append(roster);
    }
    const former = this.model.former();
    if (former.length) wrap.append(this.formerList(former));
    return wrap;
  }

  private mateRow(row: ReturnType<RosterModel["rows"]>[number]): HTMLElement {
    const item = element("li", "mate-row");
    const name = element("span", "name");
    const dot = swatch(row.colour);
    if (dot) name.append(dot);
    name.append(row.name);
    const facts = element("span", "facts");
    for (const fact of [row.seniority, row.modelLine, row.roles]) facts.append(element("span", undefined, fact));
    const who = element("div", "who");
    who.append(name, facts);
    if (row.leaving) who.append(element("span", "leaving", row.leaving));
    item.append(who);
    if (row.editable) {
      const edit = button(WORDS.roster.editButton, { edit: row.slug }, "quiet");
      edit.setAttribute("aria-label", WORDS.roster.edit(row.name));
      edit.addEventListener("click", () => void this.open(async () => this.model.openEdit(row.slug)));
      const remove = button(WORDS.roster.removeButton, { remove: row.slug }, "quiet danger");
      remove.setAttribute("aria-label", WORDS.roster.remove(row.name));
      remove.addEventListener("click", () => void this.open(async () => this.model.openRemove(row.slug)));
      const acts = element("div", "acts");
      acts.append(edit, remove);
      item.append(acts);
    }
    return item;
  }

  private formerList(former: ReturnType<RosterModel["former"]>): HTMLElement {
    const wrap = element("div", "former-group");
    wrap.append(element("h4", "sub", WORDS.roster.former), element("p", "note", WORDS.roster.formerHint));
    const list = element("ul", "former");
    for (const mate of former) {
      const item = element("li", "mate-row");
      const name = element("span", "name");
      const dot = swatch(mate.colour);
      if (dot) name.append(dot);
      name.append(mate.name);
      const who = element("div", "who");
      who.append(name, element("span", "facts", WORDS.roster.memoryArchived));
      const back = button(WORDS.roster.bringBack, { rehire: mate.slug }, "quiet");
      back.setAttribute("aria-label", `${WORDS.roster.bringBack} ${mate.name}`);
      back.addEventListener("click", () => void this.rehire(mate.slug));
      item.append(who, back);
      list.append(item);
    }
    wrap.append(list);
    if (this.rehireProblem) {
      const problem = element("p", "err", this.rehireProblem);
      problem.setAttribute("role", "alert");
      wrap.append(problem);
    }
    return wrap;
  }

  private async rehire(slug: string): Promise<void> {
    this.rehireProblem = await this.model.rehire(slug);
    this.onChanged();
  }

  // ------------------------------------------------------------------ the dialog

  /** Run a model step that opens a dialog, then show it. */
  private async open(step: () => Promise<void>): Promise<void> {
    this.advanced = null;
    this.rehireProblem = null;
    await step();
    if (!this.model.dialog()) return;
    this.drawDialog();
    if (!this.dialog.open) this.dialog.showModal();
  }

  private drawDialog(): void {
    const shown = this.model.dialog();
    if (!shown) return;
    const focused =
      document.activeElement instanceof HTMLElement && this.dialog.contains(document.activeElement) ? document.activeElement.dataset.focus : undefined;
    this.dialog.replaceChildren(shown.kind === "remove" ? this.removeForm(shown) : this.form(shown));
    if (focused) this.dialog.querySelector<HTMLElement>(`[data-focus="${focused}"]`)?.focus();
  }

  private removeForm(shown: RemoveShown): HTMLElement {
    const box = element("div", "card-form confirm");
    box.append(element("h4", undefined, shown.title));
    if (shown.warning) box.append(element("p", "warning", shown.warning));
    box.append(element("p", "question", shown.text), this.problem(shown.problem));
    const confirm = button(shown.go, { confirm: "", focus: "confirm" }, "primary danger");
    confirm.disabled = this.busy;
    confirm.addEventListener("click", () => void this.finish(() => this.model.confirmRemove()));
    const keep = button(shown.keep, { keep: "", focus: "keep" });
    keep.addEventListener("click", () => this.dialog.close());
    box.append(this.actions(keep, confirm));
    return box;
  }

  private form(shown: FormShown): HTMLElement {
    const form = element("form", "card-form");
    form.noValidate = true;
    form.setAttribute("aria-labelledby", "roster-title");
    const title = element("h4", undefined, shown.title);
    title.id = "roster-title";
    form.append(
      title,
      this.nameField(shown),
      this.colourField(shown),
      this.rolesField(shown),
      this.seniorityField(shown),
      this.voiceField(shown),
      this.faceField(shown),
      this.advancedPart(shown),
    );
    if (shown.roleNote) {
      const note = element("p", "note", shown.roleNote);
      note.dataset.roleNote = "";
      form.append(note);
    }
    const cancel = button(WORDS.roster.cancel, { cancel: "", focus: "cancel" });
    cancel.addEventListener("click", () => this.dialog.close());
    const submit = element("button", "primary", shown.submit);
    submit.type = "submit";
    submit.dataset.submit = "";
    submit.dataset.focus = "submit";
    submit.disabled = this.busy;
    form.append(this.problem(shown.problem), this.actions(cancel, submit));
    form.addEventListener("submit", (event) => {
      event.preventDefault();
      void this.finish(() => this.model.submit());
    });
    return form;
  }

  private problem(text: string | null): HTMLElement {
    const line = element("p", "err", text ?? "");
    line.dataset.problem = "";
    line.setAttribute("role", "alert");
    return line;
  }

  private actions(...buttons: HTMLElement[]): HTMLElement {
    const bar = element("div", "form-actions");
    const right = element("div", "right");
    right.append(...buttons);
    bar.append(right);
    return bar;
  }

  /** Run what the dialog holds; closed and re-read when it is done, kept with the command's sentence when it is refused. */
  private async finish(run: () => Promise<boolean>): Promise<void> {
    this.busy = true;
    this.drawDialog();
    const done = await run();
    this.busy = false;
    if (done) {
      this.dialog.close();
      this.onChanged();
    } else this.drawDialog();
  }

  private field(label: string, ...controls: Node[]): HTMLLabelElement {
    const wrap = element("label", "field");
    wrap.append(element("span", "label", label), ...controls);
    return wrap;
  }

  private nameField(shown: FormShown): HTMLElement {
    const input = element("input");
    input.type = "text";
    input.value = shown.name;
    input.autocomplete = "off";
    input.dataset.field = "roster-name";
    input.dataset.focus = "name";
    input.addEventListener("input", () => {
      this.model.setName(input.value); // no redraw: it would take the caret away
      this.dialog.querySelector("[data-problem]")!.textContent = "";
    });
    const hint = element("span", "note", shown.nameHint);
    hint.hidden = !shown.nameHint;
    if (shown.suggest) {
      const another = button(WORDS.roster.suggest, { suggest: "", focus: "suggest" }, "inline");
      another.addEventListener("click", () => void this.suggest());
      hint.append(" ", another);
    }
    return this.field(WORDS.roster.nameLabel, input, hint);
  }

  private async suggest(): Promise<void> {
    await this.model.suggestAnother();
    this.drawDialog();
  }

  private colourField(shown: FormShown): HTMLElement {
    const picker = element("input");
    picker.type = "color";
    picker.value = shown.colour;
    picker.dataset.field = "roster-colour";
    picker.dataset.focus = "colour";
    const hex = element("code", undefined, shown.colourText);
    picker.addEventListener("input", () => {
      this.model.setColour(picker.value);
      hex.textContent = picker.value;
    });
    const row = element("span", "colour");
    row.append(picker, hex);
    return this.field(WORDS.roster.colourLabel, row);
  }

  private chip(
    kind: "checkbox" | "radio",
    chipKey: string,
    value: string,
    label: string,
    checked: boolean,
    change: () => void,
    name?: string,
  ): HTMLLabelElement {
    const chip = element("label", "choice");
    chip.dataset[`${chipKey}Chip`] = value;
    const input = element("input", "visually-hidden");
    input.type = kind;
    input.checked = checked;
    input.dataset[chipKey] = value;
    input.dataset.focus = `${chipKey}:${value}`;
    if (name) input.name = name;
    input.addEventListener("change", () => {
      change();
      this.drawDialog();
    });
    chip.append(input, element("span", undefined, label));
    return chip;
  }

  private rolesField(shown: FormShown): HTMLElement {
    const set = element("fieldset", "field");
    set.append(element("legend", "label", WORDS.roster.rolesLegend), element("span", "note", WORDS.roster.rolesHint));
    const choices = element("div", "choices");
    choices.append(this.chip("checkbox", "role", "all", WORDS.teammates.allRoles, shown.roles.all, () => this.model.toggleAllRoles()));
    for (const hat of shown.roles.hats) choices.append(this.chip("checkbox", "role", hat.hat, hat.label, hat.ticked, () => this.model.toggleRole(hat.hat)));
    set.append(choices);
    return set;
  }

  private seniorityField(shown: FormShown): HTMLElement {
    const set = element("fieldset", "field");
    set.append(element("legend", "label", WORDS.roster.seniorityLegend));
    const choices = element("div", "choices");
    for (const s of shown.seniorities)
      choices.append(this.chip("radio", "seniority", s.value, s.label, s.checked, () => this.model.setSeniority(s.value), "roster-seniority"));
    set.append(choices, element("span", "note", shown.levelHint));
    return set;
  }

  private voiceField(shown: FormShown): HTMLElement {
    const set = element("fieldset", "field");
    set.dataset.voice = "";
    set.append(element("legend", "label", WORDS.roster.voiceLegend));
    if (shown.voice.handWritten) {
      set.append(element("span", "note", WORDS.roster.voiceByHand(shown.title.replace(/^Edit /, ""))));
      return set;
    }
    set.append(element("span", "note", WORDS.roster.voiceHint(shown.voice.max)));
    const choices = element("div", "choices");
    for (const option of shown.voice.options) {
      const chip = this.chip("checkbox", "trait", option.id, option.label, option.ticked, () => this.model.toggleTrait(option.id));
      chip.querySelector("input")!.disabled = option.disabled;
      choices.append(chip);
    }
    set.append(choices);
    return set;
  }

  private faceField(shown: FormShown): HTMLElement {
    const set = element("fieldset", "field");
    set.dataset.face = "";
    set.append(element("legend", "label", WORDS.roster.faceLegend), element("span", "note", WORDS.roster.faceHint));
    const choices = element("div", "faces");
    for (const number of shown.face.candidates) {
      const pick = button("", { faceNumber: String(number), focus: `face:${number}` }, "face-pick");
      pick.setAttribute("aria-label", WORDS.roster.faceChoice(number));
      pick.setAttribute("aria-pressed", String(shown.face.picture === null && shown.face.chosen === number));
      pick.append(face({ name: shown.name, colour: shown.colourText, face: number }, "small"));
      pick.addEventListener("click", () => {
        this.model.setFace(number);
        this.model.useDrawnFace();
        this.drawDialog();
      });
      choices.append(pick);
    }
    const others = button(WORDS.roster.showOthers, { showOthers: "", focus: "others" }, "outline");
    others.addEventListener("click", () => {
      this.model.moreFaces();
      this.drawDialog();
    });
    const upload = button(WORDS.roster.upload, { upload: "", focus: "upload" }, "outline");
    upload.addEventListener("click", () => void this.upload());
    const row = element("div", "face-actions");
    row.append(others, upload);
    if (shown.face.picture) {
      const own = element("div", "own-picture");
      own.append(face({ name: shown.name, colour: shown.colourText, face_image: shown.face.picture }, "big"), element("span", "note", WORDS.roster.ownPicture));
      const drawn = button(WORDS.roster.useDrawn, { useDrawn: "", focus: "drawn" }, "outline");
      drawn.addEventListener("click", () => {
        this.model.useDrawnFace();
        this.drawDialog();
      });
      own.append(drawn);
      set.append(choices, row, own);
    } else set.append(choices, row);
    return set;
  }

  private async upload(): Promise<void> {
    await this.model.uploadFace();
    this.drawDialog();
  }

  private select(id: string, label: string, options: OptionShown[], value: string | null, change: (value: string | null) => void): HTMLElement {
    const select = element("select");
    select.dataset.field = id;
    select.dataset.focus = id;
    for (const option of options) {
      const choice = element("option", undefined, option.listed ? option.label : `${option.label} (${WORDS.roster.notInList})`);
      choice.value = option.value ?? "";
      choice.selected = option.value === value;
      select.append(choice);
    }
    select.addEventListener("change", () => {
      change(select.value === "" ? null : select.value);
      this.drawDialog();
    });
    return this.field(label, select);
  }

  private advancedPart(shown: FormShown): HTMLElement {
    const details = element("details", "advanced");
    const own = shown.model.value !== null || shown.effort.value !== null;
    details.open = this.advanced ?? own;
    details.addEventListener("toggle", () => (this.advanced = details.open));
    details.append(element("summary", undefined, WORDS.roster.advanced));
    const level = shown.seniorities.find((s) => s.checked)?.label ?? "";
    if (!own) details.append(element("p", "note", WORDS.roster.followsLevel(level)));
    const two = element("div", "two");
    two.append(this.select("roster-model", WORDS.roster.modelLabel, shown.model.options, shown.model.value, (v) => this.model.setModel(v)));
    if (shown.effort.offered)
      two.append(this.select("roster-effort", WORDS.roster.effortLabel, shown.effort.options, shown.effort.value, (v) => this.model.setEffort(v)));
    details.append(two);
    if (!shown.effort.offered) details.append(element("p", "note", WORDS.roster.noEffort));
    return details;
  }
}
