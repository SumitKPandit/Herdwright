// T489: the Team group adds, edits, removes and brings back a teammate only by running `bin/hw team ...`, one command per
// change; every rule (a name taken, a colour's form, an effort) stays in bin/ and comes back in the command's own words.
// bin/hw is faked by its output, as it prints it.
import { test } from "node:test";
import assert from "node:assert/strict";
import { changeTeam, proposeTeammate } from "../src/main/team-change.ts";
import { changeSetting } from "../src/main/settings.ts";
import type { SetupDeps, RunResult } from "../src/main/setup.ts";
import type { SettingsState, TeamChange } from "../src/shared/types.ts";

const FOLDER = "/Users/someone/herdwright";
const HW = `${FOLDER}/bin/hw`;

/** Deps whose `run` answers every command with `answer`, recording each call. */
function deps(answer: RunResult) {
  const calls: { command: string; args: string[]; cwd?: string }[] = [];
  const d: SetupDeps = {
    home: "/Users/someone",
    exists: () => false,
    readText: () => null,
    remembered: { get: () => null, set: () => {} },
    run: async (command, args, options) => {
      calls.push({ command, args, cwd: options.cwd });
      return answer;
    },
  };
  return { d, calls };
}
const said = (output: string): RunResult => ({ code: 0, output });
const refused = (output: string): RunResult => ({ code: 1, output });

test("an add is one team add command", async () => {
  const run = deps(said("Kai joined the team (mid); their memory folder is team/kai/\n"));
  const change: TeamChange = { action: "add", name: "Kai Lee", colour: "#2f9e8f", seniority: "mid", roles: ["all"] };
  assert.deepEqual(await changeTeam(FOLDER, change, run.d), { done: "Kai joined the team (mid); their memory folder is team/kai/" });
  assert.deepEqual(run.calls, [
    { command: HW, args: ["team", "add", "--name", "Kai Lee", "--colour", "#2f9e8f", "--seniority", "mid", "--roles", "all"], cwd: FOLDER },
  ]);
});

test("an add with its own model and effort passes them; roles are one comma list", async () => {
  const run = deps(said("ok\n"));
  await changeTeam(
    FOLDER,
    { action: "add", name: "Kai", colour: "#2f9e8f", seniority: "senior", roles: ["build", "review"], model: "opus", effort: "high" },
    run.d,
  );
  assert.deepEqual(run.calls[0].args, [
    ...["team", "add", "--name", "Kai", "--colour", "#2f9e8f", "--seniority", "senior", "--roles", "build,review"],
    ...["--model", "opus", "--effort", "high"],
  ]);
});

test("a refusal is the command's sentence, less the hw: it starts with", async () => {
  const run = deps(refused("hw: Maya is already on the team\n"));
  assert.deepEqual(await changeTeam(FOLDER, { action: "add", name: "maya", colour: "#2f9e8f", seniority: "mid", roles: ["all"] }, run.d), {
    problem: "Maya is already on the team",
  });
  const silent = deps(refused(""));
  assert.match(("problem" in (await changeTeam(FOLDER, { action: "remove", slug: "ben" }, silent.d)) && "found") || "", /found/);
});

test("an edit of skills is one command", async () => {
  const run = deps(said("ok\n"));
  await changeTeam(FOLDER, { action: "edit", slug: "ben", skills: ["a", "b"] }, run.d);
  await changeTeam(FOLDER, { action: "edit", slug: "ben", skills: [] }, run.d);
  assert.deepEqual(
    run.calls.map((c) => c.args),
    [
      ["team", "edit", "ben", "--skills", "a,b"],
      ["team", "edit", "ben", "--clear", "skills"],
    ],
  );
  for (const skills of [["not a word"], ["--x"], "a"] as unknown as string[][]) {
    assert.deepEqual(await changeTeam(FOLDER, { action: "edit", slug: "ben", skills }, run.d), { problem: "That is not a change the Settings page can make." });
  }
  assert.equal(run.calls.length, 2); // a skill that is not a word never reaches the command
});

test("an edit sends only what changed", async () => {
  const run = deps(said("ben changed: roles\n"));
  await changeTeam(FOLDER, { action: "edit", slug: "ben", roles: ["plan", "qa"] }, run.d);
  await changeTeam(FOLDER, { action: "edit", slug: "ben", seniority: "senior" }, run.d);
  await changeTeam(FOLDER, { action: "edit", slug: "ben", name: "Benny", colour: "#7a5af8", model: "haiku", effort: null }, run.d);
  await changeTeam(FOLDER, { action: "edit", slug: "ben", model: null, effort: null }, run.d);
  assert.deepEqual(
    run.calls.map((c) => c.args),
    [
      ["team", "edit", "ben", "--roles", "plan,qa"],
      ["team", "edit", "ben", "--seniority", "senior"],
      ["team", "edit", "ben", "--name", "Benny", "--colour", "#7a5af8", "--model", "haiku", "--clear", "effort"],
      ["team", "edit", "ben", "--clear", "model", "--clear", "effort"],
    ],
  );
});

test("a removal and a re-hire are each one command", async () => {
  const run = deps(said("done\n"));
  assert.deepEqual(await changeTeam(FOLDER, { action: "remove", slug: "ben" }, run.d), { done: "done" });
  await changeTeam(FOLDER, { action: "rehire", slug: "iris" }, run.d);
  assert.deepEqual(
    run.calls.map((c) => c.args),
    [
      ["team", "remove", "ben"],
      ["team", "rehire", "iris"],
    ],
  );
});

test("a change of a shape the page never makes runs nothing", async () => {
  const run = deps(said("ok\n"));
  const bad = [
    { action: "remove", slug: "--all" },
    { action: "remove", slug: "ben maya" },
    { action: "add", name: "", colour: "#2f9e8f", seniority: "mid", roles: ["all"] },
    { action: "add", name: "Kai", colour: "#2f9e8f", seniority: "mid", roles: [] },
    { action: "edit", slug: "ben" },
    { action: "edit", slug: "ben", roles: [] },
    { action: "dance", slug: "ben" },
    null,
  ] as unknown as TeamChange[];
  for (const change of bad)
    assert.deepEqual(await changeTeam(FOLDER, change, run.d), { problem: "That is not a change the Settings page can make." }, JSON.stringify(change));
  assert.deepEqual(run.calls, []);
});

test("a proposal is one team propose command and the slugs already shown go with --not", async () => {
  const proposal = { name: "Noor", slug: "noor", colour: "#8c33cc", traits: ["dry", "concise"], face: 12 };
  const run = deps(said(JSON.stringify(proposal) + "\n"));
  assert.deepEqual(await proposeTeammate(FOLDER, ["kai", "noor"], run.d), proposal);
  assert.deepEqual(run.calls[0].args, ["team", "propose", "--json", "--not", "kai", "--not", "noor"]);
  const none = deps(refused("hw: nothing\n"));
  assert.deepEqual(await proposeTeammate(FOLDER, [], none.d), { problem: "nothing" });
  assert.deepEqual(await proposeTeammate(FOLDER, ["--json"], none.d), { problem: "That is not a change the Settings page can make." });
});

test("a level's model is one configure --level command", async () => {
  const state = { runtime: "claude" } as unknown as SettingsState;
  const run = deps(said(JSON.stringify(state) + "\n"));
  assert.deepEqual(await changeSetting(FOLDER, { setting: "model", level: "junior", value: "haiku" }, run.d), { state });
  await changeSetting(FOLDER, { setting: "effort", level: "mid", value: null }, run.d);
  assert.deepEqual(
    run.calls.map((c) => c.args),
    [
      ["configure", "--level", "junior", "--model", "haiku", "--json"],
      ["configure", "--level", "mid", "--clear", "effort", "--json"],
    ],
  );
  const bad = await changeSetting(FOLDER, { setting: "model", level: "--step", value: "haiku" }, run.d);
  assert.deepEqual(bad, { problem: "That is not a change the Settings page can make." });
});

// T505
const PICTURE = "/tmp/herdwright-face-9/face.png";
const owning = (...paths: string[]) => {
  const released: string[] = [];
  return { pictures: { owns: (path: string) => paths.includes(path), release: (path: string) => void released.push(path) }, released };
};

test("traits and faces become flags", async () => {
  const run = deps(said("ok\n"));
  const { pictures, released } = owning(PICTURE);
  await changeTeam(
    FOLDER,
    { action: "add", name: "Kai", colour: "#2f9e8f", seniority: "mid", roles: ["all"], traits: ["direct", "concise"], face: 17, faceImage: PICTURE },
    run.d,
    pictures,
  );
  await changeTeam(FOLDER, { action: "edit", slug: "kai", traits: ["warm"], face: 18, faceImage: PICTURE }, run.d, pictures);
  await changeTeam(FOLDER, { action: "edit", slug: "kai", traits: null, face: null, faceImage: null }, run.d, pictures);
  assert.deepEqual(
    run.calls.map((c) => c.args),
    [
      [
        ...["team", "add", "--name", "Kai", "--colour", "#2f9e8f", "--seniority", "mid", "--roles", "all"],
        ...["--traits", "direct,concise", "--face", "17", "--face-image", PICTURE],
      ],
      ["team", "edit", "kai", "--traits", "warm", "--face", "18", "--face-image", PICTURE],
      ["team", "edit", "kai", "--clear", "traits", "--clear", "face", "--clear", "face-image"],
    ],
  );
  assert.deepEqual(released, [PICTURE, PICTURE]); // a picture is removed once its command has been run
});

test("a picture the app did not prepare, or a trait or face of a shape the page never sends, runs nothing", async () => {
  const run = deps(said("ok\n"));
  const { pictures } = owning(PICTURE);
  const base = { action: "edit", slug: "kai" } as const;
  const bad = [
    { ...base, faceImage: "/Users/someone/secret.png" },
    { ...base, faceImage: "../../etc/passwd" },
    { ...base, face: -1 },
    { ...base, face: 1.5 },
    { ...base, face: "3" },
    { ...base, traits: ["--face"] },
    { ...base, traits: [] },
    { ...base, traits: "warm" },
  ] as unknown as TeamChange[];
  for (const change of bad)
    assert.deepEqual(
      await changeTeam(FOLDER, change, run.d, pictures),
      { problem: "That is not a change the Settings page can make." },
      JSON.stringify(change),
    );
  assert.deepEqual(run.calls, []);
});

test("a refused change keeps its prepared picture so the dialog can try again", async () => {
  const run = deps(refused("hw: Kai is already on the team\n"));
  const { pictures, released } = owning(PICTURE);
  await changeTeam(FOLDER, { action: "add", name: "kai", colour: "#2f9e8f", seniority: "mid", roles: ["all"], faceImage: PICTURE }, run.d, pictures);
  assert.deepEqual(released, []);
});
