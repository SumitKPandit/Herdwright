// Story 4: install and set up from screens. bin/hw-setup and bin/hw are faked by their output, as they print it.
import { test } from "node:test";
import assert from "node:assert/strict";
import {
  REPOSITORY,
  checkTools,
  cloneFolder,
  findFolder,
  installTools,
  makeProfile,
  modelChoices,
  nextStep,
  pickFolder,
  readReport,
  runtimeChoice,
  storeModel,
  type RunResult,
  type SetupDeps,
} from "../src/main/setup.ts";

const HOME = "/Users/someone";
const FOLDER = `${HOME}/herdwright`;

const CLEAN = `ok       herdr
ok       git
ok       gh
ok       python3
ok       claude (2.1.347 (Claude Code))
ok       GitHub login
ok       git guard hooks installed (core.hooksPath=hooks)
runtime: claude
note     no profile yet: start Herdwright here (inside herdr): it asks you for a name, makes your profile and asks for a first task. 'claude' on Claude Code,
         'bin/hw coordinator' on OpenCode
`;
const MISSING = `MISSING  herdr
         install: \`curl -fsSL https://releases.herdr.dev/app/install.sh | sh\`
ok       git
MISSING  gh
         install: \`brew install gh\`
ok       python3
ok       claude (2.1.347 (Claude Code))
`;
const INSTALLED_ONE_FAILED = `MISSING  herdr
         install: \`curl -fsSL https://releases.herdr.dev/app/install.sh | sh\`
install  herdr: curl -fsSL https://releases.herdr.dev/app/install.sh | sh
curl: (22) The requested URL returned error: 404 boom
FAILED   herdr (exit 22): curl -fsSL https://releases.herdr.dev/app/install.sh | sh
install  gh: brew install gh
ok       gh
`;
const LOGIN_LEFT = `ok       herdr
ok       gh
MISSING  GitHub login
         left for you: gh auth login
`;

/** Deps whose `run` answers from a script of outputs, recording each call. */
function deps(outputs: Record<string, RunResult>, files: Record<string, string> = {}, remembered: string | null = null) {
  const calls: { command: string; args: string[]; cwd?: string }[] = [];
  let kept = remembered;
  const d: SetupDeps = {
    home: HOME,
    exists: (path) => path in files,
    readText: (path) => files[path] ?? null,
    remembered: {
      get: () => kept,
      set: (folder) => {
        kept = folder;
      },
    },
    run: async (command, args, options) => {
      calls.push({ command, args, cwd: options.cwd });
      const answer = outputs[[command, ...args].join(" ")] ?? { code: 127, output: `${command}: not faked\n` };
      for (const line of answer.output.split("\n").filter(Boolean)) options.onLine?.(line);
      return answer;
    },
  };
  return { d, calls, kept: () => kept };
}

test("the folder is found, picked or cloned and remembered", async () => {
  const hw = { [`${FOLDER}/bin/hw`]: "", [`/Volumes/work/hw/bin/hw`]: "" };
  assert.equal(findFolder(deps({}, hw, "/Volumes/work/hw").d), "/Volumes/work/hw");
  assert.equal(findFolder(deps({}, hw, "/gone").d), FOLDER);
  assert.equal(findFolder(deps({}, {}).d), null);

  const picked = deps({}, hw);
  assert.deepEqual(pickFolder("/Volumes/work/hw", picked.d), { folder: "/Volumes/work/hw" });
  assert.equal(picked.kept(), "/Volumes/work/hw");
  const wrong = deps({}, hw);
  assert.deepEqual(pickFolder("/tmp", wrong.d), { problem: "/tmp is not a Herdwright folder: it has no bin/hw." });
  assert.equal(wrong.kept(), null);

  const lines: string[] = [];
  const cloned = deps({ [`git clone ${REPOSITORY} ${FOLDER}`]: { code: 0, output: "Cloning into '/Users/someone/herdwright'...\n" } });
  assert.deepEqual(await cloneFolder(cloned.d, (line) => lines.push(line)), { folder: FOLDER });
  assert.equal(cloned.kept(), FOLDER);
  assert.deepEqual(lines, ["Cloning into '/Users/someone/herdwright'..."]);
  const failed = deps({ [`git clone ${REPOSITORY} ${FOLDER}`]: { code: 128, output: "fatal: could not resolve host\n" } });
  assert.deepEqual(await cloneFolder(failed.d, () => {}), { problem: "git clone failed: fatal: could not resolve host" });
  assert.equal(failed.kept(), null);
});

test("setup output streams and a failure is shown while the others still run", async () => {
  const run = deps({ [`${FOLDER}/bin/hw-setup --yes --runtime claude`]: { code: 1, output: INSTALLED_ONE_FAILED } });
  const lines: string[] = [];
  const report = await installTools(FOLDER, "claude", run.d, (line) => lines.push(line));
  assert.deepEqual(run.calls, [{ command: `${FOLDER}/bin/hw-setup`, args: ["--yes", "--runtime", "claude"], cwd: FOLDER }]);
  assert.equal(lines.length, INSTALLED_ONE_FAILED.trim().split("\n").length);
  assert.equal(report.code, 1);
  assert.deepEqual(report.failed, ["herdr (exit 22): curl -fsSL https://releases.herdr.dev/app/install.sh | sh"]);
  assert.ok(report.ok.includes("gh"));
});

test("a clean run goes straight to the name screen", async () => {
  const run = deps({ [`${FOLDER}/bin/hw-setup --runtime claude`]: { code: 0, output: CLEAN } });
  const report = await checkTools(FOLDER, "claude", run.d, () => {});
  assert.deepEqual(
    { code: report.code, missing: report.missing, failed: report.failed, left: report.leftForYou },
    { code: 0, missing: [], failed: [], left: [] },
  );
  assert.equal(nextStep({ folder: FOLDER, report, runtime: "claude", modelNeeded: false, profile: false }), "name");
  assert.equal(nextStep({ folder: FOLDER, report, runtime: "claude", modelNeeded: false, profile: true }), "done");
});

test("declining runs hw-setup without --yes and shows its lines", async () => {
  const run = deps({ [`${FOLDER}/bin/hw-setup`]: { code: 1, output: MISSING } });
  const report = await checkTools(FOLDER, null, run.d, () => {});
  assert.deepEqual(run.calls[0].args, []);
  assert.deepEqual(report.missing, [
    { what: "herdr", install: ["curl -fsSL https://releases.herdr.dev/app/install.sh | sh"] },
    { what: "gh", install: ["brew install gh"] },
  ]);
  assert.equal(nextStep({ folder: FOLDER, report, runtime: "claude", modelNeeded: false, profile: false }), "tools");
});

test("the runtime is asked only when both or neither are installed", () => {
  assert.equal(runtimeChoice({ claude: true, opencode: false }, null), "claude");
  assert.equal(runtimeChoice({ claude: false, opencode: true }, null), "opencode");
  assert.equal(runtimeChoice({ claude: true, opencode: true }, null), "ask");
  assert.equal(runtimeChoice({ claude: false, opencode: false }, null), "ask");
  assert.equal(runtimeChoice({ claude: true, opencode: true }, "opencode"), "opencode");
  assert.equal(nextStep({ folder: FOLDER, report: null, runtime: "ask", modelNeeded: false, profile: false }), "runtime");
  assert.equal(nextStep({ folder: null, report: null, runtime: "ask", modelNeeded: false, profile: false }), "folder");
});

test("the model is asked once and stored through configure", async () => {
  const state = `${HOME}/.local/state/opencode/model.json`;
  const run = deps(
    {
      "opencode models": { code: 0, output: "acme/base\nacme/large\ngithub-copilot/claude-haiku-4.5\n" },
      [`${FOLDER}/bin/hw configure --model acme/large --variant high`]: { code: 0, output: "model acme/large\n" },
    },
    { [state]: JSON.stringify({ recent: [{ providerID: "acme", modelID: "large" }] }) },
  );
  assert.deepEqual(await modelChoices(FOLDER, run.d), ["acme/large", "acme/base", "github-copilot/claude-haiku-4.5"]);
  assert.equal((await storeModel(FOLDER, "acme/large", "high", run.d)).code, 0);
  assert.deepEqual(run.calls.at(-1), { command: `${FOLDER}/bin/hw`, args: ["configure", "--model", "acme/large", "--variant", "high"], cwd: FOLDER });
  const clean = readReport(CLEAN);
  assert.equal(nextStep({ folder: FOLDER, report: clean, runtime: "opencode", modelNeeded: true, profile: false }), "model");
  assert.equal(nextStep({ folder: FOLDER, report: clean, runtime: "opencode", modelNeeded: false, profile: false }), "name");
});

test("a login left for the user shows its command and is checked again", async () => {
  const report = readReport(LOGIN_LEFT);
  assert.deepEqual(report.leftForYou, ["gh auth login"]);
  assert.deepEqual(report.missing, [{ what: "GitHub login", install: [] }]);
  assert.equal(nextStep({ folder: FOLDER, report, runtime: "claude", modelNeeded: false, profile: false }), "tools");
  const again = deps({ [`${FOLDER}/bin/hw-setup --runtime claude`]: { code: 0, output: CLEAN } });
  const checked = await checkTools(FOLDER, "claude", again.d, () => {});
  assert.equal(nextStep({ folder: FOLDER, report: checked, runtime: "claude", modelNeeded: false, profile: false }), "name");
});

test("naming makes the profile and stores the name", async () => {
  const named = deps({
    [`${FOLDER}/bin/hw first-run sam`]: { code: 0, output: "profile made on branch profile/sam\n" },
    [`${FOLDER}/bin/hw name --set Zed`]: { code: 0, output: "Zed\n" },
  });
  assert.equal(await makeProfile(FOLDER, " sam ", " Zed ", named.d), null);
  assert.deepEqual(
    named.calls.map((c) => [c.args, c.cwd]),
    [
      [["first-run", "sam"], FOLDER],
      [["name", "--set", "Zed"], FOLDER],
    ],
  );

  const kept = deps({ [`${FOLDER}/bin/hw first-run sam`]: { code: 0, output: "" } });
  assert.equal(await makeProfile(FOLDER, "sam", "  ", kept.d), null);
  assert.deepEqual(
    kept.calls.map((c) => c.args),
    [["first-run", "sam"]],
  );

  const refused = deps({
    [`${FOLDER}/bin/hw first-run Sam K`]: {
      code: 1,
      output: "hw: usage: hw first-run <name>: a short name of lowercase letters, digits and hyphens, e.g. sam\n",
    },
  });
  assert.deepEqual(await makeProfile(FOLDER, "Sam K", "Zed", refused.d), {
    problem: "hw: usage: hw first-run <name>: a short name of lowercase letters, digits and hyphens, e.g. sam",
  });
  assert.equal(refused.calls.length, 1);
});

// Addendum 1, F3: setup never runs hw-setup or first-run in a folder whose profile a live session holds.
const PROFILE_MD = `${FOLDER}/profile/profile.md`;
const lockStatus = (holder: Record<string, unknown> | null, alive: boolean | null, mine = false) => ({
  code: 0,
  output: `${JSON.stringify({ holder, holder_alive: alive, you_hold_it: mine, you: {} }, null, 2)}\n`,
});
const LIVE = { pane: "w1:p1", pid: 12758, acquired_at: "2026-12-15 21:00" };

test("a profile a live session holds stops setup before hw-setup and first-run", async () => {
  const run = deps({ [`${FOLDER}/bin/hw lock status`]: lockStatus(LIVE, true) }, { [PROFILE_MD]: "" });
  const checked = await checkTools(FOLDER, "claude", run.d, () => {});
  assert.equal(checked.held, "Another Herdwright session holds this profile (pane w1:p1, pid 12758, since 2026-12-15 21:00).");
  const installed = await installTools(FOLDER, "claude", run.d, () => {});
  assert.equal(installed.held, checked.held);
  assert.deepEqual(await makeProfile(FOLDER, "sam", "", run.d), { problem: checked.held });
  assert.deepEqual(
    run.calls.map((c) => c.args.join(" ")),
    ["lock status", "lock status", "lock status"],
  );
});

test("a stale or own lock, or no profile yet, lets setup run", async () => {
  for (const [status, files] of [
    [lockStatus(null, null), { [PROFILE_MD]: "" }],
    [{ code: 0, output: `cleared stale lock (pane -, pid 1)\n${lockStatus(null, null).output}` }, { [PROFILE_MD]: "" }],
    [lockStatus(LIVE, true, true), { [PROFILE_MD]: "" }],
    [{ code: 1, output: "hw: no profile\n" }, {}],
  ] as const) {
    const run = deps({ [`${FOLDER}/bin/hw lock status`]: status, [`${FOLDER}/bin/hw-setup --runtime claude`]: { code: 0, output: CLEAN } }, { ...files });
    const report = await checkTools(FOLDER, "claude", run.d, () => {});
    assert.equal(report.held, undefined, status.output);
    assert.ok(
      run.calls.some((c) => c.command === `${FOLDER}/bin/hw-setup`),
      status.output,
    );
  }
});

test("a lock nobody can read stops setup, with bin/hw's words", async () => {
  const run = deps(
    { [`${FOLDER}/bin/hw lock status`]: { code: 1, output: "hw: the lock guard has been held for over 10 s by pid 9\n" } },
    { [PROFILE_MD]: "" },
  );
  const report = await checkTools(FOLDER, "claude", run.d, () => {});
  assert.equal(report.held, "Could not tell whether another session holds this profile: hw: the lock guard has been held for over 10 s by pid 9");
  const corrupt = deps({ [`${FOLDER}/bin/hw lock status`]: lockStatus({ corrupt: true }, false) }, { [PROFILE_MD]: "" });
  assert.equal((await checkTools(FOLDER, "claude", corrupt.d, () => {})).held, "The profile's lock file is corrupt, so who holds it is unknown.");
});
