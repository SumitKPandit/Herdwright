// T489 Story 6: the Team group's roster and its dialogs without the DOM. The page offers what the commands give and
// nothing else (the stubs here hold values no real list holds, so a copied rule would fail), sends one command per change
// with only what changed, shows a refusal in the command's words, and decides nothing about the team itself.
import { test } from "node:test";
import assert from "node:assert/strict";
import { RosterModel } from "../src/renderer/roster-model.ts";
import type { Prepared } from "../src/main/face-image.ts";
import type { ModelChoice, Proposal, SettingsState, TeamChange, TeamChanged, TeamList, Teammate } from "../src/shared/types.ts";

const ALPHA: ModelChoice = { value: "model-a", name: "Model A", description: "", efforts: ["e1", "e2"] };
const BETA: ModelChoice = { value: "model-b", name: "Model B", description: "", efforts: ["e3"] };
const MODELS = [ALPHA, BETA];
const LEVELS = { first: { model: "model-a", effort: "e2" }, second: { model: "model-b", effort: "e3" }, third: { model: null, effort: null } };
const STATE = { runtime: "claude", choice_keys: ["model", "effort"], efforts: ["e1", "e2", "e3"], levels: LEVELS, team_mode: true } as unknown as SettingsState;

const mate = (slug: string, more: Partial<Teammate> = {}): Teammate => ({
  slug,
  name: slug[0].toUpperCase() + slug.slice(1),
  colour: "teal",
  seniority: "second",
  roles: ["r1", "r2", "r3"],
  status: "active",
  model: null,
  effort: null,
  open_steps: [],
  last_active: false,
  level_model: "model-b",
  level_effort: "e3",
  traits: [],
  face: null,
  face_image: null,
  card_by_hand: false,
  ...more,
});
const TEAM = (teammates: Teammate[], former: TeamList["former"] = []): TeamList => ({
  teammates,
  problems: [],
  former,
  roles: ["r1", "r2", "r3"],
  all_roles_word: "everyone",
  trait_names: ["t1", "t2", "t3", "t4"],
  max_traits: 3,
});

/** A model with scripted commands: every change and proposal it makes is recorded. */
function setup(
  team: TeamList,
  options: { teamMode?: boolean; answer?: (change: TeamChange) => TeamChanged; models?: ModelChoice[]; picked?: Prepared | null } = {},
) {
  const changes: TeamChange[] = [];
  const released: string[] = [];
  const asked: string[][] = [];
  const names = ["Kai", "Noor", "Ravi"];
  const model = new RosterModel({
    propose: async (shown): Promise<Proposal> => {
      asked.push([...shown]);
      const name = names.find((n) => !shown.includes(n.toLowerCase())) ?? null;
      return { name, slug: name?.toLowerCase() ?? null, colour: "#123456", traits: ["t1", "t2"], face: 40 };
    },
    pickFace: async () => options.picked ?? null,
    release: (path) => void released.push(path),
    change: async (change) => {
      changes.push(change);
      return options.answer ? options.answer(change) : { done: "ok" };
    },
  });
  model.load(team, { ...STATE, team_mode: options.teamMode ?? true }, options.models ?? MODELS);
  return { model, changes, asked, released };
}
const dialog = (model: RosterModel) => {
  const shown = model.dialog();
  assert.ok(shown && shown.kind !== "remove", "a form is open");
  return shown;
};

test("the dialog offers what the commands give and nothing else", async () => {
  const { model, asked } = setup(TEAM([mate("maya")]));
  await model.openAdd();
  const form = dialog(model);
  assert.deepEqual(asked, [[]]);
  assert.deepEqual(
    form.roles.hats.map((h) => h.hat),
    ["r1", "r2", "r3"], // the roles `team list --json` names, not the five hats
  );
  assert.equal(form.roles.all, true); // "All roles" is the default
  assert.deepEqual(
    form.seniorities.map((s) => s.value),
    ["first", "second", "third"],
  ); // the levels `configure --json` holds
  assert.equal(form.seniorities.find((s) => s.value === "first")!.sets, "Model A, e2");
  assert.equal(form.seniorities.find((s) => s.value === "third")!.sets, "not set");
  assert.deepEqual(
    form.model.options.map((o) => o.value),
    [null, "model-a", "model-b"],
  ); // the runtime's list; null: the level's
  assert.deepEqual(
    form.effort.options.map((o) => o.value),
    [null, "e3"],
  ); // follows the model the teammate would run: second's, Model B
  assert.equal([form.name, form.colour].join(" "), "Kai #123456"); // proposed by `team propose`
  model.setModel("model-a");
  assert.deepEqual(
    dialog(model).effort.options.map((o) => o.value),
    [null, "e1", "e2"],
  );
  await model.suggestAnother();
  assert.deepEqual(asked.at(-1), ["kai"]); // the one already shown goes with --not
  assert.equal(dialog(model).name, "Noor");
});

test("the roles are a checkbox group: ticking one unticks All roles, unticking the last puts it back", async () => {
  const { model } = setup(TEAM([]));
  await model.openAdd();
  model.toggleRole("r2");
  assert.deepEqual(
    [
      dialog(model).roles.all,
      dialog(model)
        .roles.hats.filter((h) => h.ticked)
        .map((h) => h.hat),
    ],
    [false, ["r2"]],
  );
  model.toggleRole("r3");
  assert.deepEqual(
    dialog(model)
      .roles.hats.filter((h) => h.ticked)
      .map((h) => h.hat),
    ["r2", "r3"],
  );
  model.toggleRole("r2");
  model.toggleRole("r3");
  assert.equal(dialog(model).roles.all, true);
  model.toggleRole("r1");
  model.toggleAllRoles();
  assert.deepEqual([dialog(model).roles.all, dialog(model).roles.hats.some((h) => h.ticked)], [true, false]);
});

test("an add is one team add command with the dialog's values", async () => {
  const { model, changes } = setup(TEAM([]));
  await model.openAdd();
  model.setName("Kai Lee");
  model.setColour("#2F9E8F");
  model.setSeniority("first");
  model.toggleRole("r1");
  model.toggleRole("r3");
  assert.equal(await model.submit(), true);
  assert.deepEqual(changes, [{ action: "add", name: "Kai Lee", colour: "#2f9e8f", seniority: "first", roles: ["r1", "r3"], traits: ["t1", "t2"], face: 40 }]);
  assert.equal(model.dialog(), null);
  const again = setup(TEAM([]));
  await again.model.openAdd();
  again.model.setModel("model-a");
  again.model.setEffort("e1");
  await again.model.submit();
  assert.deepEqual(again.changes, [
    { action: "add", name: "Kai", colour: "#123456", seniority: "second", roles: ["everyone"], model: "model-a", effort: "e1", traits: ["t1", "t2"], face: 40 },
  ]);
});

test("the app sends the word the command names for All roles, and keeps none of its own", async () => {
  const { model, changes } = setup(TEAM([mate("ben", { roles: ["r1"] })]));
  model.openEdit("ben");
  model.toggleAllRoles();
  await model.submit();
  assert.deepEqual(changes, [{ action: "edit", slug: "ben", roles: ["everyone"] }]);
});

test("a refused add keeps the dialog and shows the sentence", async () => {
  const { model } = setup(TEAM([mate("maya")]), { answer: () => ({ problem: "Maya is already on the team" }) });
  await model.openAdd();
  model.setName("maya");
  model.toggleRole("r2");
  assert.equal(await model.submit(), false);
  const form = dialog(model);
  assert.equal(form.problem, "Maya is already on the team");
  assert.deepEqual([form.name, form.roles.all, form.roles.hats.find((h) => h.hat === "r2")!.ticked], ["maya", false, true]);
  model.setName("Zed"); // an edit clears the sentence of the last refusal
  assert.equal(dialog(model).problem, null);
});

test("an edit sends only what changed", async () => {
  const ben = mate("ben", { colour: "amber", seniority: "first", level_model: "model-a", level_effort: "e2" });
  const { model, changes } = setup(TEAM([ben]));
  model.openEdit("ben");
  assert.equal(dialog(model).colour, "#000000"); // `amber` is a word a picker cannot show: it starts neutral and is not sent
  assert.equal(dialog(model).colourText, "amber", "and the dialog still says what is stored");
  model.toggleRole("r1");
  assert.equal(dialog(model).roleNote, "A step Ben has open carries on; the new roles apply to the steps after it.");
  await model.submit();
  model.openEdit("ben");
  model.setSeniority("third");
  await model.submit();
  model.openEdit("ben");
  model.setColour("#7a5af8");
  await model.submit();
  assert.deepEqual(changes, [
    { action: "edit", slug: "ben", roles: ["r1"] }, // from All roles, ticking one leaves that one
    { action: "edit", slug: "ben", seniority: "third" },
    { action: "edit", slug: "ben", colour: "#7a5af8" },
  ]);
  model.openEdit("ben");
  assert.equal(await model.submit(), true); // nothing changed: nothing is run
  assert.equal(changes.length, 3);
});

test("a teammate with no model of their own shows their level's, and an own model can be set or cleared", async () => {
  const ben = mate("ben", { seniority: "first", level_model: "model-a", level_effort: "e2" });
  const maya = mate("maya", { model: "legacy-model", effort: "e1", level_model: "model-b", level_effort: "e3" });
  const none = mate("zed", { seniority: "third", level_model: null, level_effort: null });
  const { model, changes } = setup(TEAM([ben, maya, none]));
  assert.deepEqual(
    model.rows().map((r) => r.modelLine),
    ["Model A, e2 · from First", "legacy-model, e1", "not set"],
  );
  model.openEdit("ben");
  assert.equal(dialog(model).model.sameAs, "Same as First: Model A");
  model.setModel("model-b");
  await model.submit();
  model.openEdit("maya");
  const form = dialog(model);
  assert.deepEqual(
    form.model.options.find((o) => o.value === "legacy-model"),
    { value: "legacy-model", label: "legacy-model", listed: false },
  ); // shown as stored
  model.setModel(null);
  model.setEffort(null);
  await model.submit();
  assert.deepEqual(changes, [
    { action: "edit", slug: "ben", model: "model-b", effort: "e3" }, // the effort followed the model
    { action: "edit", slug: "maya", model: null, effort: null },
  ]);
});

test("the removal question follows the teammate's open steps", async () => {
  const ben = mate("ben", { open_steps: [{ task: 21, hat: "build" }] });
  const { model, changes } = setup(TEAM([ben, mate("iris"), mate("cara")]));
  model.openRemove("ben");
  const busy = model.dialog();
  assert.equal(busy?.kind, "remove");
  assert.match(busy!.kind === "remove" ? busy.text : "", /Ben is on the build of T21\. Ben finishes it, then leaves/);
  assert.match(busy!.kind === "remove" ? busy.text : "", /memory of Ben is archived/);
  model.close();
  model.openRemove("iris");
  const idle = model.dialog();
  assert.match(idle!.kind === "remove" ? idle.text : "", /Iris leaves now\. The memory of Iris is archived/);
  assert.equal(await model.confirmRemove(), true);
  assert.deepEqual(changes, [{ action: "remove", slug: "iris" }]);
  assert.equal(model.dialog(), null);
});

test("the last teammate's removal warns while team mode is on", async () => {
  const maya = mate("maya", { last_active: true });
  for (const [teamMode, warned] of [
    [true, true],
    [false, false],
  ] as const) {
    const { model, changes } = setup(TEAM([maya, mate("ben", { status: "paused" })]), { teamMode });
    model.openRemove("maya");
    const question = model.dialog();
    assert.ok(question?.kind === "remove");
    assert.equal(question.warning !== null, warned);
    if (warned) assert.match(question.warning!, /new steps are refused until a teammate is added or brought back/);
    assert.equal(question.go, warned ? "Remove Maya anyway" : "Remove Maya");
    await model.confirmRemove();
    assert.deepEqual(changes, [{ action: "remove", slug: "maya" }]);
  }
});

test("a leaving teammate has no edit or remove, and a former teammate is brought back by one command", async () => {
  const ben = mate("ben", { status: "leaving", open_steps: [{ task: 21, hat: "build" }] });
  const { model, changes } = setup(TEAM([ben, mate("maya")], [{ slug: "iris", name: "Iris", colour: "#7a5af8", seniority: "second" }]));
  const [leaving, active] = model.rows();
  assert.deepEqual([leaving.editable, leaving.leaving], [false, "Leaves after the build of T21"]);
  assert.deepEqual([active.editable, active.leaving], [true, null]);
  assert.deepEqual(
    model.former().map((f) => f.slug),
    ["iris"],
  );
  assert.equal(await model.rehire("iris"), null);
  assert.deepEqual(changes, [{ action: "rehire", slug: "iris" }]);
  const refused = setup(TEAM([]), { answer: () => ({ problem: "Iris is already on the team" }) });
  assert.equal(await refused.model.rehire("iris"), "Iris is already on the team");
});

// T505: voice traits and the face in the add and edit dialogs
const faceOf = (model: RosterModel) => dialog(model).face;
const voiceOf = (model: RosterModel) => dialog(model).voice;
const ticked = (model: RosterModel) =>
  voiceOf(model)
    .options.filter((o) => o.ticked)
    .map((o) => o.id);

test("voice and face: the add dialog opens with the proposed traits ticked and six faces from the proposed one, and runs nothing", async () => {
  const { model, changes } = setup(TEAM([mate("maya")]));
  await model.openAdd();
  assert.deepEqual(
    voiceOf(model).options.map((o) => o.id),
    ["t1", "t2", "t3", "t4"],
  ); // the traits `team list --json` names
  assert.deepEqual(ticked(model), ["t1", "t2"]);
  assert.deepEqual(faceOf(model).candidates, [40, 41, 42, 43, 44, 45]);
  assert.equal(faceOf(model).chosen, 40);
  model.setFace(43);
  assert.equal(faceOf(model).chosen, 43);
  model.moreFaces();
  assert.deepEqual(faceOf(model).candidates, [46, 47, 48, 49, 50, 51]);
  assert.equal(faceOf(model).chosen, 46); // the first of the new six, as the first of the first six was
  assert.deepEqual(changes, []); // nothing is written until Add
});

test("voice and face: a fourth trait cannot be ticked while three are, and a ticked one can be unticked", async () => {
  const { model } = setup(TEAM([]));
  await model.openAdd();
  model.toggleTrait("t3");
  assert.deepEqual(ticked(model), ["t1", "t2", "t3"]);
  assert.deepEqual(
    voiceOf(model)
      .options.filter((o) => o.disabled)
      .map((o) => o.id),
    ["t4"],
  );
  model.toggleTrait("t4");
  assert.deepEqual(ticked(model), ["t1", "t2", "t3"]);
  model.toggleTrait("t1");
  assert.deepEqual(ticked(model), ["t2", "t3"]);
  assert.deepEqual(
    voiceOf(model).options.filter((o) => o.disabled),
    [],
  );
});

test("voice and face: an add carries the traits, the face and the prepared picture", async () => {
  const picked = { path: "/tmp/herdwright-face-1/face.png", preview: "data:image/png;base64,AAAA" };
  const { model, changes, released } = setup(TEAM([]), { picked });
  await model.openAdd();
  model.toggleTrait("t2");
  model.setFace(42);
  assert.equal(await model.uploadFace(), true);
  assert.equal(faceOf(model).picture, picked.preview);
  await model.submit();
  assert.deepEqual(changes, [
    { action: "add", name: "Kai", colour: "#123456", seniority: "second", roles: ["everyone"], traits: ["t1"], face: 42, faceImage: picked.path },
  ]);
  assert.deepEqual(released, [picked.path]); // the temporary file goes once the dialog is done
});

test("voice and face: an add with no traits ticked sends none", async () => {
  const { model, changes } = setup(TEAM([]));
  await model.openAdd();
  model.toggleTrait("t1");
  model.toggleTrait("t2");
  await model.submit();
  assert.equal("traits" in changes[0], false);
});

test("voice and face: an edit carries only what changed, and Use the drawn face clears the picture", async () => {
  const kai = mate("kai", { traits: ["t3"], face: 14, face_image: "data:image/png;base64,BBBB" });
  const { model, changes } = setup(TEAM([kai]));
  model.openEdit("kai");
  assert.deepEqual(ticked(model), ["t3"]);
  assert.deepEqual(faceOf(model).candidates, [12, 13, 14, 15, 16, 17]); // the six that hold hers
  assert.equal(faceOf(model).picture, "data:image/png;base64,BBBB");
  assert.equal(await model.submit(), true);
  assert.deepEqual(changes, []); // nothing changed: nothing is run
  model.openEdit("kai");
  model.toggleTrait("t1");
  model.setFace(15);
  model.useDrawnFace();
  assert.equal(faceOf(model).picture, null);
  await model.submit();
  assert.deepEqual(changes, [{ action: "edit", slug: "kai", traits: ["t3", "t1"], face: 15, faceImage: null }]);
  model.openEdit("kai");
  model.toggleTrait("t3");
  await model.submit();
  assert.deepEqual(changes[1], { action: "edit", slug: "kai", traits: null }); // none ticked clears them
});

test("voice and face: a teammate with no face starts with none chosen and the first six", async () => {
  const { model, changes } = setup(TEAM([mate("ben")]));
  model.openEdit("ben");
  assert.deepEqual(faceOf(model).candidates, [0, 1, 2, 3, 4, 5]);
  assert.equal(faceOf(model).chosen, null);
  await model.submit();
  assert.deepEqual(changes, []);
});

test("voice and face: a card written by hand shows no boxes and sends no traits", async () => {
  const maya = mate("maya", { card_by_hand: true });
  const { model, changes } = setup(TEAM([maya]));
  model.openEdit("maya");
  assert.equal(voiceOf(model).handWritten, true);
  model.toggleTrait("t1"); // a click that cannot happen on a page with no boxes changes nothing
  model.setFace(3);
  await model.submit();
  assert.deepEqual(changes, [{ action: "edit", slug: "maya", face: 3 }]);
});

test("voice and face: a picture that cannot be prepared is the dialog's sentence, and leaving the dialog releases a prepared one", async () => {
  const refused = setup(TEAM([]), { picked: { problem: "pic.png is over 20 MB: pick a smaller picture" } });
  await refused.model.openAdd();
  assert.equal(await refused.model.uploadFace(), false);
  assert.equal(dialog(refused.model).problem, "pic.png is over 20 MB: pick a smaller picture");
  const left = setup(TEAM([]), { picked: { path: "/tmp/x/face.png", preview: "data:image/png;base64,CC" } });
  await left.model.openAdd();
  await left.model.uploadFace();
  left.model.close();
  assert.deepEqual(left.released, ["/tmp/x/face.png"]);
  const cancelled = setup(TEAM([]));
  await cancelled.model.openAdd();
  assert.equal(await cancelled.model.uploadFace(), false); // the user cancelled the system dialog: nothing changes
  assert.equal(dialog(cancelled.model).problem, null);
});
