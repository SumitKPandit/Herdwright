// T428 Story 3: the words of the quiet line under the message box, and when its context part is marked.
import { test } from "node:test";
import assert from "node:assert/strict";
import { modelLine } from "../src/renderer/model-line.ts";

test("the line names the model, the effort and the context in whole percent", () => {
  assert.deepEqual(modelLine({ model: "Fable 5.2", effort: "high", context: 37.6 }), { words: ["Fable 5.2", "high", "context 38%"], marked: false });
});

test("the context part is marked past 40 percent", () => {
  assert.deepEqual(modelLine({ context: 40.4 }), { words: ["context 40%"], marked: false });
  assert.deepEqual(modelLine({ context: 40.6 }), { words: ["context 41%"], marked: true });
});

test("a part not given is left out with its separator; nothing known shows no line", () => {
  assert.deepEqual(modelLine({ model: "Fable 5.2" })?.words, ["Fable 5.2"]);
  assert.deepEqual(modelLine({ context: 12 })?.words, ["context 12%"]);
  assert.equal(modelLine({}), null);
});
