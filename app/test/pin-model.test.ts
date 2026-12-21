// T509: the Pins section of the Board's task detail without the DOM: one row per step (`team list --json`'s roles) with
// the teammates the command lists, the one pinned, and the command's own words of why. The app keeps no team rule: it
// filters nothing by role or status and words nothing of a refusal or a wait.
import { test } from "node:test";
import assert from "node:assert/strict";
import { pinsShown } from "../src/renderer/pin-model.ts";
import type { Pin, SettingsRead, SettingsState, TeamList, Teammate } from "../src/shared/types.ts";

const mate = (slug: string, changes: Partial<Teammate> = {}): Teammate =>
  ({ slug, name: slug[0].toUpperCase() + slug.slice(1), colour: "teal", seniority: "mid", roles: ["build"], status: "active", ...changes }) as Teammate;
const TEAM = {
  teammates: [mate("maya"), mate("ben", { status: "paused", roles: ["qa"] })],
  problems: [],
  former: [],
  roles: ["plan", "build", "qa", "review", "analyst"],
  all_roles_word: "all",
} as unknown as TeamList;
const read = (team: TeamList = TEAM, team_mode = true): SettingsRead => ({ state: { team_mode } as SettingsState, team });
const pin = (changes: Partial<Pin> = {}): Pin => ({ task: "T9", hat: "review", teammate: "ben", outcome: "pick", reason: "pinned: review of T9 was given to Ben", ...changes });
const rows = (shown: ReturnType<typeof pinsShown>) => {
  assert.ok(shown && "rows" in shown, JSON.stringify(shown));
  return shown.rows;
};

test("one row per step, every teammate offered, the pinned one marked, every word of why kept", () => {
  const shown = rows(pinsShown("T9", read(), { pins: [pin(), pin({ task: "T20", hat: "build", teammate: "maya" })] }));
  assert.deepEqual(
    shown.map((r) => r.hat),
    ["plan", "build", "qa", "review", "analyst"],
  );
  for (const row of shown) assert.deepEqual(row.offered, [{ slug: "maya", name: "Maya" }, { slug: "ben", name: "Ben" }]); // no filter by role or status
  const review = shown.find((r) => r.hat === "review")!;
  assert.deepEqual([review.pinned, review.outcome, review.why], ["ben", "pick", "pinned: review of T9 was given to Ben"]);
  assert.deepEqual(shown.find((r) => r.hat === "build")!, { hat: "build", offered: review.offered, pinned: null, outcome: null, why: null }); // T20's pin is not T9's
});

test("a waiting pin shows the command's reason, not an app wording", () => {
  const row = rows(pinsShown("T9", read(), { pins: [pin({ outcome: "wait", reason: "pinned to Ben, who is busy" })] })).find((r) => r.hat === "review")!;
  assert.deepEqual([row.pinned, row.outcome, row.why], ["ben", "wait", "pinned to Ben, who is busy"]);
});

test("a stale pin shows its reason and can still be taken back", () => {
  const row = rows(pinsShown("T9", read(), { pins: [pin({ teammate: "zoe", outcome: "refuse", reason: "no teammate zoe (hw team list)" })] })).find((r) => r.hat === "review")!;
  assert.deepEqual([row.pinned, row.outcome, row.why], ["zoe", "refuse", "no teammate zoe (hw team list)"]);
});

test("team mode off, nobody on the team, or a settings read that has not come shows no section", () => {
  assert.equal(pinsShown("T9", read(TEAM, false), { pins: [pin()] }), null);
  assert.equal(pinsShown("T9", read({ ...TEAM, teammates: [] }), { pins: [] }), null);
  assert.equal(pinsShown("T9", null, { pins: [] }), null);
  assert.equal(pinsShown("T9", { problem: "no profile" }, { pins: [] }), null);
});

test("pins that cannot be read say why in the command's words, and the steps still show", () => {
  const shown = pinsShown("T9", read(), { problem: "no profile" });
  assert.ok(shown && "problem" in shown);
  assert.equal(shown.problem, "no profile");
});
