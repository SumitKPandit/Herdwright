// T489: the Team group's roster and its dialogs without the DOM. It offers what `bin/hw` gives (the roles `team list`
// names, the levels `configure` holds, the runtime's models), holds a draft until the user approves it, and turns it into
// one TeamChange carrying only what changed. Whether a name is free, a colour valid or an effort taken is the command's
// to say: a refusal comes back as its sentence and the dialog stays as it was.
import type { FormerTeammate, ModelChoice, Proposal, SettingsState, TeamChange, TeamChanged, TeamList, Teammate } from "../shared/types.ts";
import type { Prepared } from "../main/face-image.ts";
import { effortFor } from "./model-picker.ts";
import { WORDS } from "./settings-words.ts";
import type { OptionShown } from "./settings-model.ts";

export type RosterBridge = {
  propose(shown: string[]): Promise<Proposal | { problem: string }>;
  change(change: TeamChange): Promise<TeamChanged>;
  pickFace(): Promise<Prepared | null>; // T505: the system picker and a 256 x 256 PNG made of the pick; null when cancelled
  release(path: string): void; // T505: removes a prepared picture the dialog will not use
};
export type RowShown = {
  slug: string;
  name: string;
  colour: string;
  seniority: string;
  roles: string;
  modelLine: string;
  leaving: string | null;
  editable: boolean;
};
export type FormShown = {
  kind: "add" | "edit";
  title: string;
  teammate: string; // the name of the teammate being edited, "" when adding
  name: string;
  colour: string;
  colourText: string; // what to write beside the picker: the hex, or a hand-made colour word the picker cannot show until one is picked
  roles: { all: boolean; hats: { hat: string; label: string; ticked: boolean }[] };
  seniorities: { value: string; label: string; checked: boolean; sets: string }[];
  levelHint: string;
  model: { options: OptionShown[]; value: string | null; sameAs: string };
  effort: { offered: boolean; options: OptionShown[]; value: string | null; sameAs: string };
  voice: { handWritten: boolean; max: number; options: { id: string; label: string; ticked: boolean; disabled: boolean }[] }; // T505: no boxes for a card written by hand
  face: { candidates: number[]; chosen: number | null; picture: string | null }; // T505: the six on offer, the one picked, her own picture (a data URL)
  roleNote: string | null;
  suggest: boolean;
  nameHint: string;
  problem: string | null;
  submit: string;
};
export type RemoveShown = { kind: "remove"; title: string; text: string; warning: string | null; go: string; keep: string; problem: string | null };
export type DialogShown = FormShown | RemoveShown;

type Draft = {
  name: string;
  colour: string;
  colourUsed: boolean;
  allRoles: boolean;
  roles: Set<string>;
  seniority: string;
  model: string | null;
  effort: string | null;
  traits: string[];
  face: number | null;
  faceBlock: number; // the first of the six faces on offer
  picture: { path: string; preview: string } | null; // an own picture picked in this dialog
  drawn: boolean; // "Use the drawn face": her own picture is taken away
};
type OpenForm = { kind: "add" | "edit"; slug: string | null; draft: Draft; shown: string[]; noName: boolean; problem: string | null };
type OpenRemoval = { kind: "remove"; slug: string; problem: string | null }; // a removal holds no draft
type Open = OpenForm | OpenRemoval;

const FACES_AT_ONCE = 6; // bin/lib/hwface.py: BLOCK
const PICKER_COLOUR = /^#[0-9a-f]{6}$/i; // what a colour picker can show; a colour word is kept as it is until the user picks one
const capital = (word: string) => word.charAt(0).toUpperCase() + word.slice(1);
const steps = (open: Teammate["open_steps"]) => open.map((s) => `the ${s.hat} of T${s.task}`).join(" and ");

export class RosterModel {
  private team: TeamList = { teammates: [], problems: [], former: [], roles: [], all_roles_word: "", trait_names: [], max_traits: 0, user_skills: [] };
  private state!: SettingsState;
  private models: ModelChoice[] = [];
  private open: Open | null = null;
  private readonly bridge: RosterBridge;

  constructor(bridge: RosterBridge) {
    this.bridge = bridge;
  }

  /** A read: what the commands hold now. An open dialog keeps its draft. */
  load(team: TeamList, state: SettingsState, models: ModelChoice[]): void {
    this.team = team;
    this.state = state;
    this.models = models;
  }

  private modelName = (value: string | null) => (value === null ? null : (this.models.find((m) => m.value === value)?.name ?? value));
  private levelLine = (level: string) => {
    const own = this.state.levels[level];
    const second = this.state.choice_keys[1];
    return [this.modelName(own?.model ?? null), own?.[second] ?? null].filter(Boolean).join(", ") || WORDS.teammates.notSet;
  };
  private mate = (slug: string | null) => this.team.teammates.find((m) => m.slug === slug);

  rows(): RowShown[] {
    return this.team.teammates.map((m) => {
      const line = [this.modelName(m.model ?? m.level_model), m.effort ?? m.level_effort].filter(Boolean).join(", ");
      const fromLevel = (m.model === null && m.level_model !== null) || (m.effort === null && m.level_effort !== null);
      const all = this.team.roles.length > 0 && this.team.roles.every((r) => m.roles.includes(r));
      return {
        slug: m.slug,
        name: m.name,
        colour: m.colour,
        seniority: capital(m.seniority),
        roles: all ? WORDS.teammates.allRoles : m.roles.map((r) => WORDS.models.steps[r] ?? r).join(", "),
        modelLine: line ? line + (fromLevel ? ` · ${WORDS.roster.fromLevel(capital(m.seniority))}` : "") : WORDS.teammates.notSet,
        leaving: m.status === "leaving" ? WORDS.roster.leaves(steps(m.open_steps)) : null,
        editable: m.status !== "leaving",
      };
    });
  }

  former(): FormerTeammate[] {
    return this.team.former;
  }

  // ------------------------------------------------------------------ opening and closing

  async openAdd(): Promise<void> {
    const levels = Object.keys(this.state.levels);
    const draft: Draft = {
      name: "",
      colour: "#000000",
      colourUsed: true,
      allRoles: true,
      roles: new Set(),
      seniority: levels[Math.floor(levels.length / 2)] ?? "",
      model: null,
      effort: null,
      traits: [],
      face: null,
      faceBlock: 0,
      picture: null,
      drawn: false,
    }; // the middle level, as Mid of junior, mid, senior
    const open: OpenForm = { kind: "add", slug: null, draft, shown: [], noName: false, problem: null };
    this.open = open;
    const answer = await this.propose(open);
    if (!answer) return;
    draft.traits = answer.traits;
    draft.face = draft.faceBlock = answer.face;
  }

  /** The next proposal, its name and colour put in the draft; null (the problem shown in the dialog) when there is none. */
  private async propose(open: OpenForm): Promise<Proposal | null> {
    const answer = await this.bridge.propose([...open.shown]);
    if ("problem" in answer) return void (open.problem = answer.problem), null;
    open.draft.name = answer.name ?? "";
    open.draft.colour = answer.colour;
    open.noName = answer.name === null;
    if (answer.slug) open.shown.push(answer.slug);
    return answer;
  }

  async suggestAnother(): Promise<void> {
    const open = this.open;
    if (open?.kind !== "add") return;
    open.problem = null;
    await this.propose(open);
  }

  openEdit(slug: string): void {
    const m = this.mate(slug);
    if (!m || m.status === "leaving") return;
    const all = this.team.roles.every((r) => m.roles.includes(r));
    const draft: Draft = {
      name: m.name,
      colour: PICKER_COLOUR.test(m.colour) ? m.colour.toLowerCase() : "#000000",
      colourUsed: false,
      allRoles: all,
      roles: new Set(all ? [] : m.roles),
      seniority: m.seniority,
      model: m.model,
      effort: m.effort,
      traits: [...m.traits],
      face: m.face,
      faceBlock: m.face === null ? 0 : m.face - (m.face % FACES_AT_ONCE),
      picture: null,
      drawn: false,
    };
    this.open = { kind: "edit", slug, draft, shown: [], noName: false, problem: null };
  }

  openRemove(slug: string): void {
    const m = this.mate(slug);
    if (m && m.status !== "leaving") this.open = { kind: "remove", slug, problem: null };
  }

  close(): void {
    const draft = this.open && this.open.kind !== "remove" ? this.open.draft : null;
    if (draft?.picture) this.bridge.release(draft.picture.path);
    this.open = null;
  }

  // ------------------------------------------------------------------ the draft

  private form(): Draft {
    if (this.open?.kind === "remove" || !this.open) throw new Error("no form is open");
    return this.open.draft;
  }
  private touched(): void {
    this.open!.problem = null; // an edit answers the last refusal
  }
  setName(name: string): void {
    this.form().name = name;
    this.touched();
  }
  setColour(colour: string): void {
    this.form().colour = colour.toLowerCase();
    this.form().colourUsed = true;
    this.touched();
  }
  toggleRole(hat: string): void {
    const draft = this.form();
    draft.allRoles = false;
    if (draft.roles.has(hat)) draft.roles.delete(hat);
    else draft.roles.add(hat);
    if (!draft.roles.size) draft.allRoles = true; // unticking the last puts "All roles" back
    this.touched();
  }
  toggleAllRoles(): void {
    const draft = this.form();
    draft.allRoles = true;
    draft.roles.clear();
    this.touched();
  }
  setSeniority(seniority: string): void {
    this.form().seniority = seniority;
    this.touched();
  }
  setModel(model: string | null): void {
    const draft = this.form();
    draft.model = model;
    const choice = this.models.find((m) => m.value === model);
    if (choice && this.state.choice_keys[1] === "effort") draft.effort = effortFor(choice, draft.effort ?? undefined) ?? null; // follows the model, as the pickers do
    this.touched();
  }
  setEffort(effort: string | null): void {
    this.form().effort = effort;
    this.touched();
  }
  toggleTrait(id: string): void {
    const draft = this.form();
    if (draft.traits.includes(id)) draft.traits = draft.traits.filter((t) => t !== id);
    else if (draft.traits.length < this.team.max_traits && this.team.trait_names.includes(id) && !this.handWritten()) draft.traits.push(id);
    this.touched();
  }
  setFace(face: number): void {
    this.form().face = face;
    this.touched();
  }
  /** "Show others": the next six faces, the first of them chosen. */
  moreFaces(): void {
    const draft = this.form();
    draft.faceBlock += FACES_AT_ONCE;
    draft.face = draft.faceBlock;
    this.touched();
  }
  /** "Upload your own": true when a picture was prepared; the user cancelling is no change, a refusal is the dialog's sentence. */
  async uploadFace(): Promise<boolean> {
    const draft = this.form();
    const picked = await this.bridge.pickFace();
    if (picked === null) return false;
    if ("problem" in picked) {
      this.open!.problem = picked.problem;
      return false;
    }
    if (draft.picture) this.bridge.release(draft.picture.path);
    draft.picture = picked;
    draft.drawn = false;
    this.touched();
    return true;
  }
  /** "Use the drawn face": her own picture, picked now or kept, is taken away. */
  useDrawnFace(): void {
    const draft = this.form();
    if (draft.picture) this.bridge.release(draft.picture.path);
    draft.picture = null;
    draft.drawn = true;
    this.touched();
  }
  private handWritten(): boolean {
    return this.open?.kind === "edit" && (this.mate(this.open.slug)?.card_by_hand ?? false);
  }

  // ------------------------------------------------------------------ what the dialog shows

  private options(values: string[], label: (v: string) => string, held: string | null, same: string): OptionShown[] {
    const unlisted = held !== null && !values.includes(held) ? [{ value: held, label: held, listed: false }] : [];
    return [{ value: null, label: same, listed: true }, ...values.map((value) => ({ value, label: label(value), listed: true })), ...unlisted];
  }

  dialog(): DialogShown | null {
    const open = this.open;
    if (!open) return null;
    if (open.kind === "remove") return this.removal(open);
    const draft = open.draft;
    const level = capital(draft.seniority);
    const levelChoice = this.state.levels[draft.seniority] ?? {};
    const second = this.state.choice_keys[1];
    const effective = this.models.find((m) => m.value === (draft.model ?? levelChoice.model));
    const ticked = (hat: string) => !draft.allRoles && draft.roles.has(hat);
    const mate = this.mate(open.slug);
    const changedRoles = open.kind === "edit" && mate !== undefined && this.rolesChanged(mate, draft);
    return {
      kind: open.kind,
      title: open.kind === "add" ? WORDS.roster.add : WORDS.roster.edit(mate?.name ?? ""),
      teammate: mate?.name ?? "",
      name: draft.name,
      colour: draft.colour,
      colourText: draft.colourUsed || !mate ? draft.colour : mate.colour,
      roles: { all: draft.allRoles, hats: this.team.roles.map((hat) => ({ hat, label: WORDS.models.steps[hat] ?? hat, ticked: ticked(hat) })) },
      seniorities: Object.keys(this.state.levels).map((value) => ({
        value,
        label: capital(value),
        checked: value === draft.seniority,
        sets: this.levelLine(value),
      })),
      levelHint: WORDS.roster.levelSets(level, this.levelLine(draft.seniority)),
      model: {
        options: this.options(
          this.models.map((m) => m.value),
          (v) => this.modelName(v)!,
          draft.model,
          WORDS.roster.sameAs(level, this.modelName(levelChoice.model ?? null) ?? WORDS.teammates.notSet),
        ),
        value: draft.model,
        sameAs: WORDS.roster.sameAs(level, this.modelName(levelChoice.model ?? null) ?? WORDS.teammates.notSet),
      },
      effort: {
        offered: second === "effort",
        options: this.options(effective?.efforts ?? [], (v) => v, draft.effort, WORDS.roster.sameAs(level, levelChoice[second] ?? WORDS.teammates.notSet)),
        value: draft.effort,
        sameAs: WORDS.roster.sameAs(level, levelChoice[second] ?? WORDS.teammates.notSet),
      },
      voice: {
        handWritten: this.handWritten(),
        max: this.team.max_traits,
        options: this.team.trait_names.map((id) => ({
          id,
          label: capital(id),
          ticked: draft.traits.includes(id),
          disabled: !draft.traits.includes(id) && draft.traits.length >= this.team.max_traits,
        })),
      },
      face: {
        candidates: Array.from({ length: FACES_AT_ONCE }, (_, i) => draft.faceBlock + i),
        chosen: draft.face,
        picture: draft.picture?.preview ?? (draft.drawn ? null : (mate?.face_image ?? null)),
      },
      roleNote: changedRoles ? WORDS.roster.roleNote(mate!.name) : null,
      suggest: open.kind === "add",
      nameHint: open.kind === "edit" ? "" : open.noName ? WORDS.roster.noNameLeft : WORDS.roster.proposedHint,
      problem: open.problem,
      submit: open.kind === "add" ? WORDS.roster.addSubmit : WORDS.roster.save,
    };
  }

  private removal(open: Open): RemoveShown {
    const m = this.mate(open.slug)!;
    const warn = m.last_active && this.state.team_mode;
    return {
      kind: "remove",
      title: WORDS.roster.removeQuestion(m.name),
      text: m.open_steps.length ? WORDS.roster.onSteps(m.name, steps(m.open_steps)) : WORDS.roster.leavesNow(m.name),
      warning: warn ? WORDS.roster.lastActive(m.name) : null,
      go: WORDS.roster.removeGo(m.name, warn),
      keep: WORDS.roster.keep(m.name),
      problem: open.problem,
    };
  }

  // ------------------------------------------------------------------ the commands

  private chosenRoles(draft: Draft): string[] {
    return draft.allRoles ? this.team.roles : this.team.roles.filter((r) => draft.roles.has(r));
  }
  private rolesChanged(mate: Teammate, draft: Draft): boolean {
    const now = this.chosenRoles(draft);
    return now.length !== mate.roles.length || !now.every((r) => mate.roles.includes(r));
  }

  /** Run what the dialog holds as one command. True when it is done (the dialog closes), false when a sentence was refused. */
  async submit(): Promise<boolean> {
    const open = this.open;
    if (!open || open.kind === "remove") return false;
    const change = open.kind === "add" ? this.addChange(open.draft) : this.editChange(open);
    if (change === null) {
      this.close(); // nothing changed: nothing is run
      return true;
    }
    return this.run(change);
  }

  private addChange(d: Draft): TeamChange {
    const roles = d.allRoles ? [this.team.all_roles_word] : this.chosenRoles(d);
    const own = {
      ...(d.model === null ? {} : { model: d.model }),
      ...(d.effort === null || this.state.choice_keys[1] !== "effort" ? {} : { effort: d.effort }),
    };
    const voice = {
      ...(d.traits.length ? { traits: [...d.traits] } : {}),
      ...(d.face === null ? {} : { face: d.face }),
      ...(d.picture ? { faceImage: d.picture.path } : {}),
    };
    return { action: "add", name: d.name, colour: d.colour, seniority: d.seniority, roles, ...own, ...voice };
  }

  private editChange(open: OpenForm): TeamChange | null {
    const d = open.draft;
    const m = this.mate(open.slug)!;
    const change: Extract<TeamChange, { action: "edit" }> = { action: "edit", slug: m.slug };
    if (d.name !== m.name) change.name = d.name;
    if (d.colourUsed && d.colour !== m.colour.toLowerCase()) change.colour = d.colour;
    if (this.rolesChanged(m, d)) change.roles = d.allRoles ? [this.team.all_roles_word] : this.chosenRoles(d);
    if (d.seniority !== m.seniority) change.seniority = d.seniority;
    if (d.model !== m.model) change.model = d.model;
    if (this.state.choice_keys[1] === "effort" && d.effort !== m.effort) change.effort = d.effort;
    if (!m.card_by_hand && d.traits.join() !== m.traits.join()) change.traits = d.traits.length ? [...d.traits] : null;
    if (d.face !== null && d.face !== m.face) change.face = d.face;
    if (d.picture) change.faceImage = d.picture.path;
    else if (d.drawn && m.face_image !== null) change.faceImage = null;
    return Object.keys(change).length > 2 ? change : null;
  }

  private async run(change: TeamChange): Promise<boolean> {
    const answer = await this.bridge.change(change);
    if ("problem" in answer) {
      if (this.open) this.open.problem = answer.problem;
      return false;
    }
    this.close();
    return true;
  }

  async confirmRemove(): Promise<boolean> {
    const open = this.open;
    return open?.kind === "remove" && open.slug ? this.run({ action: "remove", slug: open.slug }) : false;
  }

  /** Bring a former teammate back; null when it is done, else the command's sentence. */
  async rehire(slug: string): Promise<string | null> {
    const answer = await this.bridge.change({ action: "rehire", slug });
    return "problem" in answer ? answer.problem : null;
  }
}
