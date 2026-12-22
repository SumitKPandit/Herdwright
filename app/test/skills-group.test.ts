// T508: the Skills group of the Settings page, without the DOM. One row per teammate; the user ticks among the skills installed
// at user level that no hat follows (`user_skills`, from `team list --json`); a skill already in her file that is not offered is
// kept and written back unchanged. Save sends one `team edit` per changed teammate with her whole list.
import { test } from "node:test";
import assert from "node:assert/strict";
import { SettingsModel, type FieldShown, type GroupShown } from "../src/renderer/settings-model.ts";
import type { SettingsState, Teammate, TeamList, TeamChange } from "../src/shared/types.ts";

const none = { model: null, effort: null };
const STATE = {
  runtime: "claude",
  choice_keys: ["model", "effort"],
  efforts: [],
  every_session: none,
  steps: {},
  levels: { junior: none, mid: none, senior: none },
  level_problems: [],
  max_sessions: null,
  plan_approval: false,
  team_mode: true,
  go_aheads: { auto_merge: true, auto_plan_approval: true, core_sync_after_merge: true },
  notes: { coordinator: "", team_mode: "" },
} as unknown as SettingsState;

const mate = (slug: string, skills: string[], status = "active") =>
  ({ slug, name: slug.toUpperCase(), colour: "teal", seniority: "mid", roles: ["build"], status, skills }) as unknown as Teammate;
const teamOf = (teammates: Teammate[], user_skills?: string[]) =>
  ({ teammates, problems: [], former: [], roles: ["build"], all_roles_word: "all", ...(user_skills ? { user_skills } : {}) }) as unknown as TeamList;
const MAYA = mate("maya", ["hallmark"]);
const BEN = mate("ben", ["plan-change", "hallmark"]); // plan-change is a hat's: in her file, never offered
const OFFERED = ["hallmark", "notes", "sketch"];

function loaded(team: TeamList) {
  const model = new SettingsModel();
  model.load(STATE, team, []);
  return model;
}
const skills = (model: SettingsModel): GroupShown => model.groups().find((g) => g.id === "skills")!;
const field = (model: SettingsModel, slug: string): FieldShown => skills(model).rows.find((r) => r.id === slug)!.fields[0];

test("a row per teammate, ticked as stored, an unlisted skill kept", () => {
  const model = loaded(teamOf([MAYA, BEN], OFFERED));
  assert.deepEqual(
    skills(model).rows.map((r) => [r.id, r.fields.map((f) => f.id)]),
    [
      ["maya", ["skills:maya"]],
      ["ben", ["skills:ben"]],
    ],
  );
  assert.equal(skills(model).summary, "2 teammates");
  assert.deepEqual(field(model, "maya").value, ["hallmark"]);
  assert.deepEqual(
    field(model, "maya").options.map((o) => [o.value, o.listed]),
    OFFERED.map((v) => [v, true]),
  );
  // her file's plan-change is not offered: shown after the boxes, no checkbox (listed false), and still in her list
  assert.deepEqual(
    field(model, "ben").options.map((o) => [o.value, o.listed]),
    [...OFFERED.map((v) => [v, true]), ["plan-change", false]],
  );
  assert.deepEqual(field(model, "ben").value, ["plan-change", "hallmark"]);
});

test("a read without user_skills offers no checkbox and keeps the names already in the files", () => {
  const model = loaded(teamOf([MAYA, BEN]));
  assert.deepEqual(
    field(model, "maya").options.map((o) => [o.value, o.listed]),
    [["hallmark", false]],
  );
  assert.deepEqual(field(model, "ben").value, ["plan-change", "hallmark"]);
});

test("Save sends one team edit per changed teammate; a refusal returns the row", async () => {
  const mia = mate("mia", ["notes"]);
  const model = loaded(teamOf([MAYA, BEN, mia], OFFERED));
  model.edit("skills:maya", []);
  model.edit("skills:ben", ["plan-change", "hallmark", "notes"]);
  assert.equal(skills(model).changed, true);
  model.edit("skills:mia", ["notes"]); // the stored list put back is no edit
  assert.throws(() => model.edit("skills:mia", ["notes", "made-up"]), /not one of the choices/);
  const sent: TeamChange[] = [];
  await model.save("skills", async (change) => {
    sent.push(change as TeamChange);
    return (change as { slug: string }).slug === "ben" ? { problem: "Ben is leaving" } : { done: "changed" };
  });
  assert.deepEqual(sent, [
    { action: "edit", slug: "maya", skills: [] },
    { action: "edit", slug: "ben", skills: ["plan-change", "hallmark", "notes"] },
  ]);
  assert.deepEqual(field(model, "maya").value, []); // saved
  assert.equal(field(model, "maya").saved, true);
  assert.deepEqual(field(model, "ben").value, ["plan-change", "hallmark"]); // refused: back to stored
  assert.equal(field(model, "ben").problem, "Ben is leaving");
  assert.match(skills(model).status, /Ben is leaving/);
  model.edit("skills:maya", ["notes"]);
  model.discard("skills");
  assert.deepEqual(field(model, "maya").value, []);
  assert.equal(skills(model).changed, false);
});

test("a leaving teammate is read-only; nobody says so", () => {
  const model = loaded(teamOf([MAYA, mate("ben", ["hallmark"], "leaving")], OFFERED));
  assert.equal(field(model, "maya").off, false);
  assert.equal(field(model, "ben").off, true);
  assert.deepEqual(field(model, "ben").value, ["hallmark"]);
  const nobody = loaded(teamOf([], OFFERED));
  assert.deepEqual(skills(nobody).rows, []);
  assert.equal(skills(nobody).summary, "0 teammates");
});
