// T487: the Settings page without the DOM. What the commands hold is shown in groups; an edit is held until its group's
// Save, which sends one change per changed setting through the bridge (each alone: `--step` takes one step a command).
// The model and effort are choices from the runtime's own list, never typed; the effort follows the model as the
// coordinator's picker does (`effortFor`). The rules about a value stay in bin/: a refusal comes back in its words.
import type { ModelChoice, SettingChange, SettingsChanged, SettingsState, TeamChange, TeamChanged, TeamList, Teammate } from "../shared/types.ts";
import { effortFor } from "./model-picker.ts";
import { WORDS } from "./settings-words.ts";

type Value = string | boolean | number | string[] | null;
export type OptionShown = { value: string | null; label: string; listed: boolean };
export type FieldShown = {
  id: string;
  kind: "toggle" | "count" | "choice" | "clear-only" | "skills"; // skills: a list, each option a box
  value: Value;
  options: OptionShown[];
  off: boolean;
  note: string | null;
  inherited: string | null; // the every-session value a step's empty choice uses
  edited: boolean;
  problem: string | null;
  saved: boolean;
};
type FieldSpec = Pick<FieldShown, "id" | "kind"> & Partial<Pick<FieldShown, "options" | "off" | "note" | "inherited">>;
type RowSpec = { id: string; label: string; fields: FieldSpec[]; teammates?: Teammate[] };
export type RowShown = Omit<RowSpec, "fields"> & { fields: FieldShown[] };
export type GroupShown = { id: string; title: string; summary: string; rows: RowShown[]; changed: boolean; status: string; advanced: boolean };

/** What a group is built from: the commands' answers, the models, and each setting's held value (an edit, else the stored one). */
export type Context = { state: SettingsState; team: TeamList; models: ModelChoice[]; value(id: string): Value };
export type GroupDefinition = { id: string; title: string; summary(context: Context): string; rows(context: Context): RowSpec[]; advanced?: boolean };
/** What a change is sent through: a setting goes to `configure`, a teammate's skills to `team edit`. */
export type Apply = (change: SettingChange | TeamChange) => Promise<SettingsChanged | TeamChanged>;

const GO_AHEADS = ["plan-approval", "auto_plan_approval", "auto_merge", "core_sync_after_merge"];
const toggle = (id: string): FieldSpec => ({ id, kind: "toggle" });
const split = (id: string) => id.split(":") as [string, string]; // "model:qa" -> ["model", "qa"]
const LEVEL = "level-"; // a level's field ids: "level-model:junior"
const SKILLS = "skills:"; // a teammate's skills: "skills:maya"
const sameWords = (a: Value, b: Value) => (Array.isArray(a) && Array.isArray(b) ? [...a].sort().join() === [...b].sort().join() : a === b);
const capital = (word: string) => word.charAt(0).toUpperCase() + word.slice(1);

/** The stored value of a setting, by its field id. */
function stored(state: SettingsState, team: TeamList, id: string): Value {
  if (id.startsWith(SKILLS)) return team.teammates.find((m) => m.slug === id.slice(SKILLS.length))?.skills ?? [];
  if (id === "team-mode") return state.team_mode;
  if (id === "plan-approval") return state.plan_approval;
  if (id === "max-sessions") return state.max_sessions;
  if (id in state.go_aheads) return state.go_aheads[id as keyof SettingsState["go_aheads"]];
  const [key, step] = split(id);
  if (key.startsWith(LEVEL)) return state.levels[step]?.[key.slice(LEVEL.length)] ?? null;
  return (step === "all" ? state.every_session : state.steps[step])?.[key] ?? null;
}

/** The change a field's new value is. */
function changeFor(id: string, value: Value): SettingChange | TeamChange {
  if (id.startsWith(SKILLS)) return { action: "edit", slug: id.slice(SKILLS.length), skills: value as string[] };
  if (id === "team-mode" || id === "plan-approval") return { setting: id, on: value === true };
  if (id === "max-sessions") return { setting: "max-sessions", value: value as number | null };
  if (GO_AHEADS.includes(id)) return { setting: "go-ahead", name: id as "auto_merge", on: value === true };
  const [key, step] = split(id);
  if (key.startsWith(LEVEL)) return { setting: key.slice(LEVEL.length) as "model", level: step, value: value as string | null };
  return { setting: key as "model", step: step === "all" ? null : step, value: value as string | null };
}

const optionsOf = (values: string[], labels: (v: string) => string, held: Value): OptionShown[] => {
  const listed = values.map((value) => ({ value, label: labels(value), listed: true }));
  const unlisted = typeof held === "string" && !values.includes(held) ? [{ value: held, label: held, listed: false }] : [];
  return [{ value: null, label: WORDS.models.notSet, listed: true }, ...listed, ...unlisted];
};

/** The model and effort fields of one row. `scope` is "" for a step and "level-" for a level: a step with nothing of its
 * own uses the every-session value, a level with nothing set is not set. */
function choiceFields(c: Context, scope: string, name: string): FieldSpec[] {
  const unread = !c.models.length;
  const inheriting = scope === "" && name !== "all";
  const id = (key: string) => `${scope}${key}:${name}`;
  const inherited = (key: string) => (inheriting && c.value(id(key)) === null ? ((c.value(`${key}:all`) as string | null) ?? null) : null);
  const modelValue = c.value(id("model")) ?? (inheriting ? c.value("model:all") : null);
  const choice = c.models.find((m) => m.value === modelValue);
  const efforts = choice?.efforts ?? [];
  const second = c.state.choice_keys[1];
  const effort: FieldSpec =
    second === "variant"
      ? { id: id("variant"), kind: "clear-only", inherited: inherited("variant") }
      : {
          id: id("effort"),
          kind: "choice",
          options: optionsOf(efforts, (v) => v, c.value(id("effort"))),
          off: unread || (choice !== undefined && !efforts.length),
          note: choice && !efforts.length ? WORDS.models.noEffort : null,
          inherited: inherited("effort"),
        };
  const model: FieldSpec = {
    id: id("model"),
    kind: "choice",
    options: optionsOf(
      c.models.map((m) => m.value),
      (v) => c.models.find((m) => m.value === v)!.name,
      c.value(id("model")),
    ),
    off: unread,
    inherited: inherited("model"),
  };
  return [model, effort];
}

function modelsRows(c: Context): RowSpec[] {
  return ["all", ...Object.keys(c.state.steps)].map((step) => ({
    id: step,
    label: step === "all" ? WORDS.models.everySession : (WORDS.models.steps[step] ?? step),
    fields: choiceFields(c, "", step),
  }));
}

/** One row per teammate: the user-level skills offered as boxes, and the names already in her file that are not offered, kept
 * as they are (a hat's own, or one installed elsewhere): they have no box and are written back with the ticked ones. */
function skillsRows(c: Context): RowSpec[] {
  return c.team.teammates.map((m) => {
    const offered = c.team.user_skills ?? []; // an answer from before the page had this group has none
    const kept = m.skills.filter((name) => !offered.includes(name));
    const options = [...offered.map((value) => ({ value, label: value, listed: true })), ...kept.map((value) => ({ value, label: value, listed: false }))];
    return { id: m.slug, label: m.name, fields: [{ id: `${SKILLS}${m.slug}`, kind: "skills", options, off: m.status === "leaving" }] };
  });
}

const levelsRows = (c: Context): RowSpec[] =>
  Object.keys(c.state.levels).map((level) => ({ id: level, label: capital(level), fields: choiceFields(c, LEVEL, level) }));

export const GROUPS: GroupDefinition[] = [
  {
    id: "team",
    title: WORDS.groups.team,
    summary: (c) => `${WORDS.summary.teamMode(c.state.team_mode)} · ${WORDS.summary.teammates(c.team.teammates.length)}`,
    rows: (c) => [
      { id: "team-mode", label: WORDS.teamMode.label, fields: [toggle("team-mode")] },
      { id: "teammates", label: WORDS.teammates.title, fields: [], teammates: c.team.teammates },
    ],
  },
  {
    id: "models",
    title: WORDS.groups.models,
    summary: (c) => {
      const name = (v: Value) => c.models.find((m) => m.value === v)?.name ?? (typeof v === "string" ? v : WORDS.teammates.notSet);
      return `${name(c.value("model:all"))}${c.value("effort:all") ? `, ${c.value("effort:all")}` : ""}`;
    },
    rows: modelsRows,
  },
  {
    id: "go-aheads",
    title: WORDS.groups.goAheads,
    summary: (c) => WORDS.summary.goAheadsOn(GO_AHEADS.filter((id) => c.value(id) === true).length),
    rows: () => GO_AHEADS.map((id) => ({ id, label: WORDS.goAheads[id].label, fields: [toggle(id)] })),
  },
  {
    id: "sessions",
    title: WORDS.groups.sessions,
    summary: (c) => (c.value("max-sessions") === null ? WORDS.sessions.none : WORDS.sessions.at(c.value("max-sessions") as number)),
    rows: () => [{ id: "max-sessions", label: WORDS.sessions.label, fields: [{ id: "max-sessions", kind: "count" }] }],
  },
  {
    id: "skills",
    title: WORDS.groups.skills,
    summary: (c) => WORDS.summary.teammates(c.team.teammates.length),
    rows: skillsRows,
  },
  {
    id: "levels",
    title: WORDS.groups.levels,
    summary: (c) => Object.keys(c.state.levels).map(capital).join(", "),
    rows: levelsRows,
    advanced: true,
  },
];

export class SettingsModel {
  private state!: SettingsState;
  private team: TeamList = { teammates: [], problems: [], former: [], roles: [], all_roles_word: "", trait_names: [], max_traits: 0, user_skills: [] };
  private models: ModelChoice[] = [];
  private edits = new Map<string, Value>();
  private problems = new Map<string, string>();
  private saved = new Set<string>();

  private readonly definitions: GroupDefinition[];

  constructor(definitions: GroupDefinition[] = GROUPS) {
    this.definitions = definitions;
  }

  /** True while no model list could be read: the model and effort controls are off. */
  get modelsUnread(): boolean {
    return !this.models.length;
  }

  /** What each level the runtime refuses says, for the page to show above the Levels table. */
  levelProblems(): string[] {
    return this.state.level_problems.map((p) => WORDS.levels.refused(capital(p.level), p.key, p.value, p.problem));
  }

  /** A read: the stored values replace what was shown; edits not yet saved stay. */
  load(state: SettingsState, team: TeamList, models: ModelChoice[]): void {
    this.state = state;
    this.team = team;
    this.models = models;
  }

  private value = (id: string): Value => (this.edits.has(id) ? this.edits.get(id)! : stored(this.state, this.team, id));
  private context = (): Context => ({ state: this.state, team: this.team, models: this.models, value: this.value });

  private shown(spec: FieldSpec): FieldShown {
    return {
      options: [],
      off: false,
      note: null,
      inherited: null,
      ...spec,
      value: this.value(spec.id),
      edited: this.edits.has(spec.id),
      problem: this.problems.get(spec.id) ?? null,
      saved: this.saved.has(spec.id),
    };
  }

  groups(): GroupShown[] {
    const context = this.context();
    return this.definitions.map((group) => {
      const rows = group.rows(context).map((row) => ({ ...row, fields: row.fields.map((spec) => this.shown(spec)) }));
      const fields = rows.flatMap((row) => row.fields);
      const problems = fields.flatMap((f) => (f.problem ? [f.problem] : []));
      const status = problems.length ? problems.join(" ") : fields.some((f) => f.saved) ? WORDS.saved : "";
      return { id: group.id, title: group.title, summary: group.summary(context), rows, changed: fields.some((f) => f.edited), status, advanced: group.advanced === true };
    });
  }

  private fieldsOf(groupId: string): FieldShown[] {
    return (
      this.groups()
        .find((g) => g.id === groupId)
        ?.rows.flatMap((r) => r.fields) ?? []
    );
  }

  /** Hold a new value for one setting; a value equal to the stored one is no edit. */
  edit(id: string, value: Value): void {
    const field = this.groups()
      .flatMap((g) => g.rows.flatMap((r) => r.fields))
      .find((f) => f.id === id);
    if (!field) throw new Error(`no setting ${id}`);
    if (field.kind === "clear-only" && value !== null) throw new Error(`${id} can only be cleared`);
    if (field.kind === "choice" && value !== null && !field.options.some((o) => o.value === value))
      throw new Error(`${value} is not one of the choices of ${id}`);
    if (field.kind === "skills") {
      const unknown = (value as string[]).find((name) => !field.options.some((o) => o.value === name));
      if (unknown !== undefined) throw new Error(`${unknown} is not one of the choices of ${id}`);
    }
    this.hold(id, value);
    const [key, step] = split(id);
    const scope = key.startsWith(LEVEL) ? LEVEL : "";
    if (key !== `${scope}model` || value === null) return;
    // the effort follows the model as in the coordinator's picker: kept when offered, else the model's highest
    const choice = this.models.find((m) => m.value === value);
    const effortId = `${scope}effort:${step}`;
    const current = (this.value(effortId) ?? (step === "all" || scope ? null : this.value("effort:all"))) as string | null;
    const wanted = choice ? effortFor(choice, current ?? undefined) : undefined;
    if (wanted && wanted !== current) this.hold(effortId, wanted);
  }

  private hold(id: string, value: Value): void {
    this.problems.delete(id);
    this.saved.delete(id);
    if (sameWords(value, stored(this.state, this.team, id))) this.edits.delete(id);
    else this.edits.set(id, value);
  }

  private keepSkills(id: string, skills: string[]): void {
    const slug = id.slice(SKILLS.length);
    this.team = { ...this.team, teammates: this.team.teammates.map((m) => (m.slug === slug ? { ...m, skills } : m)) };
  }

  /** Put the stored values back for one group; nothing runs. */
  discard(groupId: string): void {
    for (const field of this.fieldsOf(groupId)) {
      this.edits.delete(field.id);
      this.problems.delete(field.id);
      this.saved.delete(field.id);
    }
  }

  /** Send each changed setting of the group alone, in the page's order; a refusal returns that setting to its stored value
   * with the command's words, and the others are still saved. */
  async save(groupId: string, apply: Apply): Promise<void> {
    for (const field of this.fieldsOf(groupId).filter((f) => f.edited)) {
      const answer = await apply(changeFor(field.id, field.value));
      this.edits.delete(field.id);
      if ("problem" in answer) this.problems.set(field.id, answer.problem);
      else {
        if ("state" in answer) this.state = answer.state;
        else this.keepSkills(field.id, field.value as string[]); // a team change answers with its sentence: the list she has now is the saved one
        this.saved.add(field.id);
      }
    }
  }
}
