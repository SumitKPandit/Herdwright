// T489 Story 7c and 7e: the Levels group of the Settings page, without the DOM. It is the Models group's pattern: held
// edits, one change per changed setting on Save, the model a choice from the runtime's list and the effort following it,
// a refusal in the command's words that returns the row to what is stored.
import { test } from "node:test";
import assert from "node:assert/strict";
import { SettingsModel, type FieldShown, type GroupShown } from "../src/renderer/settings-model.ts";
import { WORDS } from "../src/renderer/settings-words.ts";
import type { ModelChoice, SettingChange, SettingsState, TeamList } from "../src/shared/types.ts";

const OPUS: ModelChoice = { value: "opus", name: "Opus 5.5", description: "", efforts: ["low", "medium", "high"] };
const HAIKU: ModelChoice = { value: "haiku", name: "Haiku 5.5", description: "", efforts: [] };
const SONNET: ModelChoice = { value: "sonnet", name: "Sonnet 5.5", description: "", efforts: ["low", "medium"] };
const MODELS = [OPUS, HAIKU, SONNET];
const NONE = { model: null, effort: null };
const TEAM: TeamList = { teammates: [], problems: [], former: [], roles: ["plan", "build"], all_roles_word: "all" };

function loaded(levels: SettingsState["levels"] = { junior: NONE, mid: { model: "sonnet", effort: "medium" }, senior: NONE }) {
  const state = {
    runtime: "claude",
    choice_keys: ["model", "effort"],
    efforts: ["low", "medium", "high", "xhigh", "max"],
    every_session: NONE,
    steps: {},
    levels,
    level_problems: [],
    max_sessions: null,
    plan_approval: false,
    team_mode: true,
    go_aheads: { auto_merge: true, auto_plan_approval: true, core_sync_after_merge: true },
    notes: { coordinator: "", team_mode: "" },
  } as unknown as SettingsState;
  const model = new SettingsModel();
  model.load(state, TEAM, MODELS);
  return { model, state };
}
const levels = (model: SettingsModel): GroupShown => model.groups().find((g) => g.id === "levels")!;
const field = (model: SettingsModel, id: string): FieldShown =>
  levels(model)
    .rows.flatMap((r) => r.fields)
    .find((f) => f.id === id)!;

test("the Levels group has a row for each level the command holds, each with a model and an effort", () => {
  const { model } = loaded();
  assert.deepEqual(
    levels(model).rows.map((r) => [r.id, r.label, r.fields.map((f) => f.id)]),
    [
      ["junior", "Junior", ["level-model:junior", "level-effort:junior"]],
      ["mid", "Mid", ["level-model:mid", "level-effort:mid"]],
      ["senior", "Senior", ["level-model:senior", "level-effort:senior"]],
    ],
  );
  assert.equal(field(model, "level-model:mid").value, "sonnet");
  assert.equal(field(model, "level-effort:mid").value, "medium");
  assert.deepEqual(
    field(model, "level-model:mid").options.map((o) => o.value),
    [null, "opus", "haiku", "sonnet"], // the runtime's own list, and nothing typed
  );
  assert.deepEqual(
    field(model, "level-effort:mid").options.map((o) => o.value),
    [null, "low", "medium"], // the effort follows the model
  );
});

test("changing a level's model holds an edit and the effort follows the model", () => {
  const { model } = loaded();
  model.edit("level-model:mid", "opus");
  assert.equal(levels(model).changed, true);
  assert.equal(field(model, "level-effort:mid").value, "medium"); // kept: Opus offers it
  model.edit("level-model:mid", "haiku");
  assert.equal(field(model, "level-effort:mid").off, true);
  assert.throws(() => model.edit("level-model:mid", "not-a-model"), /not one of the choices/);
});

test("Save sends one configure --level change per changed setting", async () => {
  const { model } = loaded();
  model.edit("level-model:junior", "haiku");
  model.edit("level-model:senior", "opus");
  model.edit("level-effort:senior", "high");
  const sent: SettingChange[] = [];
  await model.save("levels", async (change) => {
    sent.push(change);
    return { problem: "never reached for the saved ones" } as never;
  });
  assert.deepEqual(sent, [
    { setting: "model", level: "junior", value: "haiku" },
    { setting: "model", level: "senior", value: "opus" },
    { setting: "effort", level: "senior", value: "high" },
  ]);
});

test("a refusal shows the command's words and returns the row to what is stored; Discard puts the stored values back", async () => {
  const { model, state } = loaded();
  model.edit("level-model:mid", "opus");
  await model.save("levels", async () => ({ problem: "'opus' is not a model of this runtime" }));
  assert.equal(field(model, "level-model:mid").value, "sonnet");
  assert.equal(field(model, "level-model:mid").problem, "'opus' is not a model of this runtime");
  assert.match(levels(model).status, /not a model of this runtime/);
  model.edit("level-model:mid", "haiku");
  assert.equal(levels(model).changed, true);
  model.discard("levels");
  assert.equal(levels(model).changed, false);
  assert.equal(field(model, "level-model:mid").value, "sonnet");
  await model.save("levels", async () => ({ state: { ...state, levels: { ...state.levels, mid: { model: "opus", effort: "medium" } } } }));
  assert.equal(levels(model).changed, false);
});

test("the group's summary and the note under its table say what a level change does", () => {
  const { model } = loaded();
  assert.equal(levels(model).summary, "Junior, Mid, Senior");
  assert.equal(
    WORDS.levels.note,
    "A change moves every teammate at that level who has no model or effort of their own, from their next step. A step already running is not changed.",
  );
});

test("on OpenCode a level holds a model and a variant, and the variant can only be cleared", () => {
  const { model, state } = loaded();
  const opencode = {
    ...state,
    runtime: "opencode",
    choice_keys: ["model", "variant"],
    efforts: null,
    levels: { junior: { model: "acme/big", variant: "high" }, mid: { model: null, variant: null }, senior: { model: null, variant: null } },
  } as unknown as SettingsState;
  model.load(opencode, TEAM, [{ value: "acme/big", name: "acme/big", description: "", efforts: [] }]);
  assert.equal(field(model, "level-variant:junior").kind, "clear-only");
  assert.equal(field(model, "level-variant:junior").value, "high");
});

// T496: a level the runtime refuses must not stop the page opening: it is shown with the command's reason, and its selects still change it.
test("a level the runtime refuses is named with the command's reason, and none is named without one", () => {
  const { model, state } = loaded();
  assert.deepEqual(model.levelProblems(), []);
  const stale = { level: "mid", key: "model", value: "big", problem: "an OpenCode model is written provider/model, not 'big'" };
  model.load({ ...state, levels: { ...state.levels, mid: { model: "big", effort: null } }, level_problems: [stale] }, TEAM, MODELS);
  assert.deepEqual(model.levelProblems(), [WORDS.levels.refused("Mid", "model", "big", stale.problem)]);
  assert.match(model.levelProblems()[0], /Mid.*model.*big.*provider\/model/);
  const shown = field(model, "level-model:mid");
  assert.equal(shown.value, "big");
  assert.deepEqual(shown.options.find((o) => o.value === "big"), { value: "big", label: "big", listed: false }); // the stale value stays a choice the page can show
  model.edit("level-model:mid", "opus");
  assert.equal(levels(model).changed, true);
});
