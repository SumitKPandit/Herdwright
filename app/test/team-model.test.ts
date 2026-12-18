// T488: the Team view without the DOM: who is on the team (the coordinator, then each teammate `bin/hw team list --json`
// gives, in its order) and which state the page is in. The app copies no team rule: nothing here filters or sorts.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { teamShown } from "../src/renderer/team-model.ts";
import type { SettingsRead, SettingsState, TeamList, Teammate } from "../src/shared/types.ts";

const mate = (slug: string, changes: Partial<Teammate> = {}): Teammate => ({
  slug,
  name: slug[0].toUpperCase() + slug.slice(1),
  colour: "teal",
  seniority: "mid",
  roles: ["build"],
  status: "active",
  model: null,
  effort: null,
  skills: [],
  ...changes,
});
const state = (team_mode = true, coordinator: { model: string | null; effort: string | null } = { model: "sonnet", effort: "high" }) =>
  ({ team_mode, steps: { plan: { model: null, effort: null }, coordinator } }) as unknown as SettingsState;
const read = (team: TeamList, team_mode = true, coordinator?: { model: string | null; effort: string | null }): SettingsRead => ({
  state: state(team_mode, coordinator),
  team,
});
const TEAM: TeamList = {
  teammates: [
    mate("maya", { seniority: "senior", skills: ["plan-change", "implement-change"] }),
    mate("ben", { colour: "amber", model: "claude-opus-5-5", effort: "high" }),
    mate("iris", { colour: "violet", status: "paused", roles: ["plan"] }),
  ],
  problems: [],
};
const ready = (shown: ReturnType<typeof teamShown>) => {
  assert.equal(shown.state, "ready");
  return shown as Extract<typeof shown, { state: "ready" }>;
};

// Story 2a, 2b, 2d
test("a card per teammate, in the order bin/hw gave, with what the file says and 'default' where nothing is set", () => {
  const { members } = ready(teamShown("Aria", read(TEAM)));
  assert.deepEqual(
    members.filter((m) => m.role === "teammate").map((m) => [m.name, m.colour, m.seniority, m.model, m.effort, m.skills]),
    [
      ["Maya", "teal", "senior", "default", "default", ["plan-change", "implement-change"]],
      ["Ben", "amber", "mid", "claude-opus-5-5", "high", []],
      ["Iris", "violet", "mid", "default", "default", []],
    ],
  );
});

test("a paused teammate is listed like the others: the app filters, sorts and labels nothing by a rule", () => {
  const { members } = ready(teamShown("Aria", read(TEAM)));
  assert.deepEqual(
    members.map((m) => m.name),
    ["Aria", "Maya", "Ben", "Iris"],
  );
  assert.deepEqual(Object.keys(members[3]).sort(), Object.keys(members[1]).sort());
});

// Story 4
test("team mode off: the teammates are still there and the page knows it is off", () => {
  const shown = ready(teamShown("Aria", read(TEAM, false)));
  assert.equal(shown.modeOff, true);
  assert.equal(shown.members.length, 4);
});

test("no teammate files: no card, 'nobody' is said, and no refusal", () => {
  const shown = ready(teamShown("Aria", read({ teammates: [], problems: [] })));
  assert.deepEqual([shown.nobody, shown.refused], [true, []]);
  assert.equal(ready(teamShown("Aria", read(TEAM))).nobody, false);
});

test("a file bin/hw refuses is named with its problem, and the valid teammates show", () => {
  const problems = [{ file: "noname.md", problem: "the header has no `name:`" }];
  const shown = ready(teamShown("Aria", read({ teammates: [mate("maya")], problems })));
  assert.deepEqual(shown.refused, problems);
  assert.deepEqual(
    shown.members.map((m) => m.name),
    ["Aria", "Maya"],
  );
  assert.equal(shown.nobody, false);
});

test("reading, and a read that failed with the command's own words", () => {
  assert.deepEqual(teamShown("Aria", null), { state: "reading" });
  assert.deepEqual(teamShown("Aria", { problem: "no profile: run `bin/hw first-run`" }), {
    state: "cannot-read",
    problem: "no profile: run `bin/hw first-run`",
  });
});

// Story 5
test("the coordinator is first, under the assistant's name, with its own model and effort and no seniority, colour or skills", () => {
  const [first] = ready(teamShown("Aria", read(TEAM))).members;
  assert.deepEqual(
    { ...first },
    { key: "coordinator", role: "coordinator", name: "Aria", colour: null, seniority: null, model: "sonnet", effort: "high", skills: null },
  );
  assert.equal(ready(teamShown("Rhea", read(TEAM))).members[0].name, "Rhea");
});

test("a coordinator with no model or effort of its own reads 'default'", () => {
  const [first] = ready(teamShown("Aria", read(TEAM, true, { model: null, effort: null }))).members;
  assert.deepEqual([first.model, first.effort], ["default", "default"]);
});

test("the coordinator is there with team mode off and with no teammate files", () => {
  assert.deepEqual(
    ready(teamShown("Aria", read({ teammates: [], problems: [] }, false))).members.map((m) => m.name),
    ["Aria"],
  );
});

test("no file of the app writes the user's own name for the coordinator", () => {
  const files = (dir: string): string[] =>
    readdirSync(dir).flatMap((name) => (statSync(join(dir, name)).isDirectory() ? files(join(dir, name)) : [join(dir, name)]));
  const own = String.fromCharCode(90, 101, 100); // spelled so this file does not hold it either
  const found = files(join(import.meta.dirname, "..", "src")).filter((file) => new RegExp(`\\b${own}\\b`).test(readFileSync(file, "utf8")));
  assert.deepEqual(found, []);
});
