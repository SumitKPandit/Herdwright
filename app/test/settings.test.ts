// T487 Story 2: the app reads and changes settings only through bin/hw. bin/hw is faked by its output, as it prints it.
import { test } from "node:test";
import assert from "node:assert/strict";
import { changeSetting, listModels, readSettings, type SettingChange } from "../src/main/settings.ts";
import type { SetupDeps, RunResult } from "../src/main/setup.ts";
import type { ModelChoice, SettingsState, TeamList } from "../src/shared/types.ts";

const FOLDER = "/Users/someone/herdwright";
const HW = `${FOLDER}/bin/hw`;

const state: SettingsState = {
  runtime: "claude",
  choice_keys: ["model", "effort"],
  efforts: ["low", "medium", "high", "xhigh", "max"],
  every_session: { model: "opus", effort: "high" },
  steps: Object.fromEntries(["plan", "build", "qa", "review", "analyst", "coordinator"].map((s) => [s, { model: null, effort: null }])),
  levels: Object.fromEntries(["junior", "mid", "senior"].map((s) => [s, { model: null, effort: null }])),
  level_problems: [],
  max_sessions: 12,
  plan_approval: false,
  team_mode: true,
  go_aheads: { auto_merge: true, auto_plan_approval: true, core_sync_after_merge: true },
  notes: { coordinator: "holds from its next start", team_mode: "team mode on" },
};
const team: TeamList = {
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
const ok = (value: unknown): RunResult => ({ code: 0, output: JSON.stringify(value) + "\n" });

/** Deps whose `run` answers from a script of outputs keyed by the command line, recording each call. */
function deps(outputs: Record<string, RunResult>, files: Record<string, string> = {}) {
  const calls: { command: string; args: string[]; cwd?: string }[] = [];
  const d: SetupDeps = {
    home: "/Users/someone",
    exists: (path) => path in files,
    readText: (path) => files[path] ?? null,
    remembered: { get: () => null, set: () => {} },
    run: async (command, args, options) => {
      calls.push({ command, args, cwd: options.cwd });
      return outputs[[command, ...args].join(" ")] ?? { code: 127, output: `${command}: not faked\n` };
    },
  };
  return { d, calls };
}

test("reading runs the two commands and returns what they print", async () => {
  const run = deps({ [`${HW} configure --json`]: ok(state), [`${HW} team list --json`]: ok(team) });
  assert.deepEqual(await readSettings(FOLDER, run.d), { state, team });
  assert.deepEqual(
    run.calls.map((c) => [c.command, c.args, c.cwd]),
    [
      [HW, ["configure", "--json"], FOLDER],
      [HW, ["team", "list", "--json"], FOLDER],
    ],
  );
});

test("a command that fails or prints no JSON gives a problem", async () => {
  const failing = deps({ [`${HW} configure --json`]: { code: 1, output: "hw: no profile: run `bin/hw first-run`\n" }, [`${HW} team list --json`]: ok(team) });
  assert.deepEqual(await readSettings(FOLDER, failing.d), { problem: "no profile: run `bin/hw first-run`" });
  const noJson = deps({ [`${HW} configure --json`]: { code: 0, output: "runtime claude\n" }, [`${HW} team list --json`]: ok(team) });
  const answer = await readSettings(FOLDER, noJson.d);
  assert.ok("problem" in answer && answer.problem.length > 0);
  const teamFails = deps({ [`${HW} configure --json`]: ok(state), [`${HW} team list --json`]: { code: 1, output: "hw: boom\n" } });
  assert.deepEqual(await readSettings(FOLDER, teamFails.d), { problem: "boom" });
});

test("a command that fails with no words gives a sentence naming the command", async () => {
  const silent = deps({
    [`${HW} configure --json`]: { code: 1, output: "" },
    [`${HW} team list --json`]: ok(team),
    [`${HW} configure --team-mode on --json`]: { code: 1, output: "  \n" },
  });
  assert.deepEqual(await readSettings(FOLDER, silent.d), { problem: "bin/hw configure --json could not be run" });
  assert.deepEqual(await changeSetting(FOLDER, { setting: "team-mode", on: true }, silent.d), {
    problem: "bin/hw configure --team-mode on --json could not be run",
  });
});

// every change the page can name, and the one command it becomes (E8: one command per changed setting)
const CHANGES: [SettingChange, string[]][] = [
  [{ setting: "go-ahead", name: "auto_merge", on: false }, ["--auto-merge", "off"]],
  [{ setting: "go-ahead", name: "auto_plan_approval", on: true }, ["--auto-plan-approval", "on"]],
  [{ setting: "go-ahead", name: "core_sync_after_merge", on: false }, ["--core-sync-after-merge", "off"]],
  [{ setting: "plan-approval", on: true }, ["--plan-approval", "on"]],
  [{ setting: "team-mode", on: true }, ["--team-mode", "on"]],
  [{ setting: "max-sessions", value: 8 }, ["--max-sessions", "8"]],
  [{ setting: "max-sessions", value: null }, ["--clear", "max-sessions"]],
  [{ setting: "model", step: null, value: "opus" }, ["--model", "opus"]],
  [{ setting: "model", step: "qa", value: "haiku" }, ["--step", "qa", "--model", "haiku"]],
  [{ setting: "model", step: "qa", value: null }, ["--step", "qa", "--clear", "model"]],
  [{ setting: "effort", step: "build", value: "low" }, ["--step", "build", "--effort", "low"]],
  [{ setting: "effort", step: "review", value: null }, ["--step", "review", "--clear", "effort"]],
  [{ setting: "variant", step: null, value: null }, ["--clear", "variant"]],
];

test("each change is one configure command (table of changes)", async () => {
  for (const [change, flags] of CHANGES) {
    const run = deps({ [`${HW} configure ${flags.join(" ")} --json`]: ok(state) });
    assert.deepEqual(await changeSetting(FOLDER, change, run.d), { state }, JSON.stringify(change));
    assert.deepEqual(run.calls, [{ command: HW, args: ["configure", ...flags, "--json"], cwd: FOLDER }], JSON.stringify(change));
  }
});

test("a refused change returns the commands words and no state", async () => {
  const words = "'turbo' is not an effort of Claude Code: low, medium, high, xhigh, max";
  const run = deps({ [`${HW} configure --effort turbo --json`]: { code: 1, output: `hw: ${words}\n` } });
  assert.deepEqual(await changeSetting(FOLDER, { setting: "effort", step: null, value: "turbo" }, run.d), { problem: words });
  const unreadable = deps({ [`${HW} configure --team-mode on --json`]: { code: 0, output: "not json\n" } });
  const answer = await changeSetting(FOLDER, { setting: "team-mode", on: true }, unreadable.d);
  assert.ok("problem" in answer && answer.problem.length > 0);
});

test("an unknown change runs nothing", async () => {
  const run = deps({});
  const unknown = [
    { setting: "token-cap", on: false },
    { setting: "go-ahead", name: "--auto-merge", on: true },
    { setting: "go-ahead", name: "auto_merge", on: "off" },
    { setting: "go-ahead", name: "constructor", on: true },
    { setting: "model", step: "--clear", value: "opus" },
    { setting: "model", step: null, value: "--effort" },
    { setting: "max-sessions", value: 0 },
    { setting: "max-sessions", value: "8; rm -rf" },
    null,
    "configure",
  ];
  for (const change of unknown) {
    const answer = await changeSetting(FOLDER, change as unknown as SettingChange, run.d);
    assert.ok("problem" in answer && answer.problem.length > 0, JSON.stringify(change));
  }
  assert.deepEqual(run.calls, []);
});

const OPUS: ModelChoice = { value: "opus", name: "Opus 5.5", description: "", efforts: ["low", "medium", "high"] };
const HAIKU: ModelChoice = { value: "haiku", name: "Haiku 5.5", description: "", efforts: [] };

test("the models are the runtime's own list: Claude Code's choices, OpenCode's models", async () => {
  const run = deps({});
  assert.deepEqual(await listModels("claude", FOLDER, run.d, async () => [OPUS, HAIKU]), [OPUS, HAIKU]);
  assert.deepEqual(run.calls, []);
  const opencode = deps(
    { "opencode models": { code: 0, output: "github-copilot/claude-opus-5.5\nacme/m-1\nnot a model line\n" } },
    { "/Users/someone/.local/state/opencode/model.json": JSON.stringify({ recent: [{ providerID: "acme", modelID: "m-1" }] }) },
  );
  const never = async () => {
    throw new Error("OpenCode's list does not ask the coordinator");
  };
  assert.deepEqual(await listModels("opencode", FOLDER, opencode.d, never), [
    { value: "acme/m-1", name: "acme/m-1", description: "", efforts: [] },
    { value: "github-copilot/claude-opus-5.5", name: "github-copilot/claude-opus-5.5", description: "", efforts: [] },
  ]);
});

test("no running coordinator or a failing opencode gives no models", async () => {
  assert.deepEqual(await listModels("claude", FOLDER, deps({}).d, async () => []), []);
  assert.deepEqual(
    await listModels("claude", FOLDER, deps({}).d, async () => {
      throw new Error("the coordinator ended");
    }),
    [],
  );
  assert.deepEqual(
    await listModels("opencode", FOLDER, deps({ "opencode models": { code: 127, output: "opencode: command not found\n" } }).d, async () => []),
    [],
  );
});
