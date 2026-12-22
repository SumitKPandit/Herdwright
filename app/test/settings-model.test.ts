// T487 Story 3: the Settings page without the DOM: groups, the values they show, edits held until Save, the model and
// effort controls as choices (never typed words), and Save sending one change per changed setting.
import { test } from "node:test";
import assert from "node:assert/strict";
import { GROUPS, SettingsModel, type FieldShown, type GroupShown } from "../src/renderer/settings-model.ts";
import type { SettingChange } from "../src/main/settings.ts";
import type { ModelChoice, SettingsState, TeamList } from "../src/shared/types.ts";

const STEPS = ["plan", "build", "qa", "review", "analyst", "coordinator"];
const OPUS: ModelChoice = { value: "opus", name: "Opus 5.5", description: "", efforts: ["low", "medium", "high"] };
const HAIKU: ModelChoice = { value: "haiku", name: "Haiku 5.5", description: "", efforts: [] };
const SONNET: ModelChoice = { value: "sonnet", name: "Sonnet 5.5", description: "", efforts: ["low", "medium"] };
const MODELS = [OPUS, HAIKU, SONNET];

function stateWith(changes: Partial<SettingsState> = {}, steps: Record<string, { model?: string; effort?: string; variant?: string }> = {}): SettingsState {
  const none = { model: null, effort: null };
  return {
    runtime: "claude",
    choice_keys: ["model", "effort"],
    efforts: ["low", "medium", "high", "xhigh", "max"],
    every_session: { model: "opus", effort: "high" },
    steps: Object.fromEntries(STEPS.map((s) => [s, { ...none, ...steps[s] }])),
    levels: Object.fromEntries(["junior", "mid", "senior"].map((level) => [level, none])),
    level_problems: [],
    max_sessions: 12,
    plan_approval: false,
    team_mode: true,
    go_aheads: { auto_merge: true, auto_plan_approval: true, core_sync_after_merge: true },
    notes: { coordinator: "holds from its next start", team_mode: "team mode on" },
    ...changes,
  } as SettingsState;
}
const TEAM: TeamList = {
  teammates: [
    {
      ...{ slug: "maya", name: "Maya", colour: "teal", seniority: "senior", roles: ["build"], status: "active", model: null, effort: null },
      ...{ open_steps: [], last_active: true, level_model: null, level_effort: null, skills: [], tokens_this_month: null },
    },
  ],
  problems: [],
  former: [],
  roles: ["plan", "build", "qa", "review", "analyst"],
  all_roles_word: "all",
};
const NOBODY: TeamList = { teammates: [], problems: [], former: [], roles: TEAM.roles, all_roles_word: "all" };

function loaded(state = stateWith(), models: ModelChoice[] = MODELS, team = TEAM, groups = GROUPS) {
  const model = new SettingsModel(groups);
  model.load(state, team, models);
  return model;
}
const group = (model: SettingsModel, id: string): GroupShown => model.groups().find((g) => g.id === id)!;
const field = (model: SettingsModel, id: string): FieldShown =>
  model
    .groups()
    .flatMap((g) => g.rows.flatMap((r) => r.fields))
    .find((f) => f.id === id)!;
const values = (f: FieldShown) => f.options.map((o) => o.value);

test("the groups and their settings, in order", () => {
  const model = loaded();
  assert.deepEqual(
    model.groups().map((g) => g.id),
    ["team", "models", "go-aheads", "sessions", "skills", "levels"],
  );
  assert.deepEqual(
    model.groups().filter((g) => g.advanced).map((g) => g.id),
    ["levels"], // only Levels sits in the Advanced fold
  );
  const ids = (id: string) => group(model, id).rows.flatMap((r) => r.fields.map((f) => f.id));
  assert.deepEqual(ids("team"), ["team-mode"]);
  assert.deepEqual(ids("go-aheads"), ["plan-approval", "auto_plan_approval", "auto_merge", "core_sync_after_merge"]);
  assert.deepEqual(ids("sessions"), ["max-sessions"]);
  assert.deepEqual(
    ids("models"),
    ["all", ...STEPS].flatMap((s) => [`model:${s}`, `effort:${s}`]),
  );
  assert.equal(field(model, "team-mode").value, true);
  assert.equal(field(model, "auto_merge").value, true);
  assert.equal(field(model, "plan-approval").value, false);
  assert.equal(field(model, "max-sessions").value, 12);
  assert.equal(field(model, "model:all").value, "opus");
  assert.equal(field(model, "effort:all").value, "high");
  const every = model.groups().flatMap((g) => g.rows.flatMap((r) => r.fields.map((f) => f.id)));
  assert.equal(new Set(every).size, 1 + 6 + 14 + 4 + 1 + 1); // each setting once: team mode, 3 levels of model and effort, 7 rows of model and effort, 4 go-aheads, the limit, one teammate's skills
  assert.equal(every.length, 27);
});

test("a row for every session and each step; an unset step uses the every-session value", () => {
  const model = loaded(stateWith({}, { qa: { model: "haiku", effort: "low" } }));
  assert.deepEqual(
    group(model, "models").rows.map((r) => r.id),
    ["all", ...STEPS],
  );
  assert.equal(field(model, "model:qa").value, "haiku");
  assert.equal(field(model, "model:qa").inherited, null);
  assert.equal(field(model, "model:plan").value, null);
  assert.equal(field(model, "model:plan").inherited, "opus");
  assert.equal(field(model, "effort:plan").inherited, "high");
  assert.equal(field(model, "model:all").inherited, null);
});

test("team mode off and no teammate files", () => {
  const model = loaded(stateWith({ team_mode: false }), MODELS, NOBODY);
  assert.equal(field(model, "team-mode").value, false);
  const teammates = group(model, "team").rows.find((r) => r.id === "teammates");
  assert.deepEqual(teammates?.teammates, []);
  const listed = loaded()
    .groups()[0]
    .rows.find((r) => r.id === "teammates");
  assert.equal(listed?.teammates?.[0].name, "Maya");
});

test("a group added to the list shows without touching the others", () => {
  const extra = { id: "extra", title: "Extra", summary: () => "none yet", rows: () => [] };
  const model = loaded(stateWith(), MODELS, TEAM, [...GROUPS, extra]);
  assert.deepEqual(
    model.groups().map((g) => g.id),
    ["team", "models", "go-aheads", "sessions", "skills", "levels", "extra"],
  );
  assert.equal(group(model, "extra").summary, "none yet");
  assert.deepEqual(
    loaded()
      .groups()
      .map((g) => g.id),
    ["team", "models", "go-aheads", "sessions", "skills", "levels"],
  );
  assert.match(group(model, "sessions").summary, /12/);
});

test("an edit is held until Save and Discard restores the stored value", () => {
  const model = loaded();
  assert.equal(group(model, "go-aheads").changed, false);
  model.edit("auto_merge", false);
  assert.equal(field(model, "auto_merge").value, false);
  assert.equal(field(model, "auto_merge").edited, true);
  assert.equal(group(model, "go-aheads").changed, true);
  assert.equal(group(model, "sessions").changed, false);
  assert.equal(group(model, "team").changed, false);
  model.discard("go-aheads");
  assert.equal(field(model, "auto_merge").value, true);
  assert.equal(group(model, "go-aheads").changed, false);
  model.edit("max-sessions", 12); // putting the stored value back is no edit
  assert.equal(group(model, "sessions").changed, false);
});

test("Save sends each changed setting alone; a refusal does not stop the others", async () => {
  const model = loaded();
  model.edit("core_sync_after_merge", false);
  model.edit("plan-approval", true);
  model.edit("auto_merge", false);
  const sent: SettingChange[] = [];
  const refused = "Claude Code refuses this";
  await model.save("go-aheads", async (change) => {
    sent.push(change);
    if (change.setting === "plan-approval") return { problem: refused };
    const state = stateWith({
      go_aheads: {
        auto_merge: sent.some((c) => c.setting === "go-ahead" && c.name === "auto_merge") ? false : true,
        auto_plan_approval: true,
        core_sync_after_merge: false,
      },
    });
    return { state };
  });
  assert.deepEqual(sent, [
    { setting: "plan-approval", on: true },
    { setting: "go-ahead", name: "auto_merge", on: false },
    { setting: "go-ahead", name: "core_sync_after_merge", on: false },
  ]);
  assert.equal(field(model, "plan-approval").value, false); // back to the stored value
  assert.equal(field(model, "plan-approval").problem, refused);
  assert.equal(field(model, "auto_merge").value, false);
  assert.equal(field(model, "auto_merge").saved, true);
  assert.equal(field(model, "core_sync_after_merge").saved, true);
  assert.equal(field(model, "auto_plan_approval").saved, false); // nothing unchanged is sent
  assert.equal(group(model, "go-aheads").changed, false);
  let calls = 0;
  await model.save("go-aheads", async () => {
    calls++;
    return { problem: "x" };
  });
  assert.equal(calls, 0);
});

test("the model options are the clear and the listed models only", () => {
  const model = loaded();
  assert.deepEqual(values(field(model, "model:qa")), [null, "opus", "haiku", "sonnet"]);
  assert.deepEqual(
    field(model, "model:qa")
      .options.map((o) => o.label)
      .slice(1),
    ["Opus 5.5", "Haiku 5.5", "Sonnet 5.5"],
  );
  assert.equal(field(model, "model:qa").kind, "choice");
  assert.equal(field(model, "effort:qa").kind, "choice");
  assert.throws(() => model.edit("model:qa", "gpt-9"), /not (a )?listed|not one of/i);
  assert.equal(field(model, "model:qa").edited, false);
  model.edit("model:qa", "haiku");
  assert.equal(field(model, "model:qa").value, "haiku");
});

test("the effort options are the effective model's efforts", () => {
  const model = loaded();
  assert.deepEqual(values(field(model, "effort:qa")), [null, "low", "medium", "high"]); // qa has no model: every session's Opus
  assert.deepEqual(values(field(model, "effort:all")), [null, "low", "medium", "high"]);
  const own = loaded(stateWith({}, { review: { model: "sonnet" } }));
  assert.deepEqual(values(field(own, "effort:review")), [null, "low", "medium"]);
});

test("a model with no efforts turns the effort off and keeps the stored one", () => {
  const model = loaded(stateWith({}, { qa: { effort: "high" } }));
  model.edit("model:qa", "haiku");
  assert.equal(field(model, "effort:qa").off, true);
  assert.ok(field(model, "effort:qa").note);
  assert.equal(field(model, "effort:qa").value, "high"); // kept, not cleared
  assert.equal(field(model, "effort:qa").edited, false);
  assert.deepEqual(
    values(field(model, "effort:qa")).filter((v) => v !== null && v !== "high"),
    [],
  );
});

test("a model change moves the effort the way the coordinator's picker does", () => {
  const model = loaded(stateWith({}, { qa: { effort: "high" } }));
  model.edit("model:qa", "haiku");
  model.edit("model:qa", "sonnet"); // offers low and medium: high is not offered, so its highest
  assert.equal(field(model, "effort:qa").value, "medium");
  assert.equal(field(model, "effort:qa").edited, true);
  assert.equal(field(model, "effort:qa").off, false);
  assert.deepEqual(values(field(model, "effort:qa")), [null, "low", "medium"]);
  model.edit("model:qa", "opus"); // offers the held effort (medium): it stays
  assert.equal(field(model, "effort:qa").value, "medium");
  const kept = loaded(stateWith({}, { qa: { effort: "low" } }));
  kept.edit("model:qa", "sonnet");
  assert.equal(field(kept, "effort:qa").value, "low");
  assert.equal(field(kept, "effort:qa").edited, false);
});

test("an inherited effort the new model does not offer is replaced by its highest", () => {
  const fable: ModelChoice = { value: "claude-fable-5-2", name: "Fable 5.2", description: "", efforts: ["low", "medium", "high", "xhigh"] };
  const both = loaded(stateWith({ every_session: { model: "claude-fable-5-2", effort: "xhigh" } }), [fable, OPUS, HAIKU]);
  both.edit("model:qa", "opus"); // qa inherits xhigh: Opus does not offer it
  assert.equal(field(both, "effort:qa").value, "high");
  assert.equal(field(both, "effort:qa").edited, true);
  both.edit("model:qa", "claude-fable-5-2"); // high is offered by Fable too: the held effort stays
  assert.equal(field(both, "effort:qa").value, "high");
});

test("a stored value the list lacks is shown as stored and kept until changed", async () => {
  const model = loaded(stateWith({ every_session: { model: "claude-opus-4-1", effort: "max" } }));
  const stored = field(model, "model:all");
  assert.equal(stored.value, "claude-opus-4-1");
  assert.deepEqual(
    stored.options.find((o) => o.value === "claude-opus-4-1"),
    { value: "claude-opus-4-1", label: "claude-opus-4-1", listed: false },
  );
  assert.deepEqual(values(field(model, "effort:all")), [null, "max"]); // an unlisted model offers no efforts of its own: the clear and the stored one
  assert.equal(field(model, "effort:all").value, "max");
  let calls = 0;
  await model.save("models", async () => {
    calls++;
    return { problem: "x" };
  });
  assert.equal(calls, 0);
  model.edit("model:all", "opus");
  assert.equal(values(field(model, "model:all")).includes("claude-opus-4-1"), false);
  const listedModel = loaded(stateWith({ every_session: { model: "opus", effort: "max" } }));
  assert.deepEqual(values(field(listedModel, "effort:all")), [null, "low", "medium", "high", "max"]);
  assert.equal(field(listedModel, "effort:all").options.at(-1)!.listed, false);
});

test("with no models listed the model controls show the stored values and are off", () => {
  const model = loaded(stateWith(), []);
  assert.equal(model.modelsUnread, true);
  for (const id of ["all", ...STEPS]) {
    assert.equal(field(model, `model:${id}`).off, true, id);
    assert.equal(field(model, `effort:${id}`).off, true, id);
  }
  assert.equal(field(model, "model:all").value, "opus");
  assert.equal(field(model, "effort:all").value, "high");
  assert.deepEqual(values(field(model, "model:all")), [null, "opus"]); // nothing to pick but the clear and what is stored
  assert.equal(field(model, "auto_merge").off, false);
  assert.equal(field(model, "max-sessions").off, false);
  assert.equal(loaded().modelsUnread, false);
});

test("on OpenCode the variant is shown as stored and can only be cleared", async () => {
  const opencode = stateWith(
    { runtime: "opencode", choice_keys: ["model", "variant"], efforts: null, every_session: { model: "acme/m-1", variant: "low" } },
    {},
  );
  const lines: ModelChoice[] = [{ value: "acme/m-1", name: "acme/m-1", description: "", efforts: [] }];
  const model = loaded(opencode, lines);
  assert.deepEqual(values(field(model, "model:all")), [null, "acme/m-1"]);
  const variant = field(model, "variant:all");
  assert.equal(variant.kind, "clear-only");
  assert.equal(variant.value, "low");
  assert.equal(field(model, "effort:all"), undefined);
  assert.throws(() => model.edit("variant:all", "high"));
  model.edit("variant:all", null);
  const sent: SettingChange[] = [];
  await model.save("models", async (change) => {
    sent.push(change);
    return { state: opencode };
  });
  assert.deepEqual(sent, [{ setting: "variant", step: null, value: null }]);
  const none = loaded(
    stateWith({ runtime: "opencode", choice_keys: ["model", "variant"], efforts: null, every_session: { model: "acme/m-1", variant: null } }),
    lines,
  );
  assert.equal(field(none, "variant:all").value, null);
  assert.deepEqual(field(none, "variant:all").options, []);
});
