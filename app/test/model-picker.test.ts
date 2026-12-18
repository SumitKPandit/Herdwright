// T455 Story 1: the picker's choices, from Claude Code's own model list, and what it marks.
import { test } from "node:test";
import assert from "node:assert/strict";
import { choicesFrom } from "../src/main/coordinator/claude-code.ts";
import { chosen, effortFor, pickLabel } from "../src/renderer/model-picker.ts";

const A = { value: "a", displayName: "Model A", description: "Deep work", supportsEffort: true, supportedEffortLevels: ["low", "medium", "high"] as const };
const B = { value: "b", displayName: "Model B", description: "Fast" };
const C = {
  value: "c",
  displayName: "Model C",
  description: "",
  supportsEffort: true,
  supportedEffortLevels: ["low", "medium", "high", "xhigh", "max"] as const,
};
const CHOICES = choicesFrom([A, B, C] as never);

test("the list is Claude Code's, in its order and with its display names", () => {
  assert.deepEqual(
    CHOICES.map((c) => [c.value, c.name, c.efforts]),
    [
      ["a", "Model A", ["low", "medium", "high"]],
      ["b", "Model B", []],
      ["c", "Model C", ["low", "medium", "high", "xhigh"]],
    ],
  );
});

test("max is never offered (Q1323)", () => {
  assert.ok(!CHOICES[2].efforts.includes("max"));
});

test("a model that says it supports no effort offers none, whatever its list says", () => {
  assert.deepEqual(choicesFrom([{ ...A, supportsEffort: false }] as never)[0].efforts, []);
});

test("the current choice is marked", () => {
  assert.deepEqual(chosen(CHOICES, { model: "Model A", effort: "high", context: 38 }), { choice: CHOICES[0], effort: "high" });
  assert.deepEqual(chosen(CHOICES, { model: "claude-unknown" }), { choice: undefined, effort: undefined });
});

test("choosing a model keeps the current effort when it has it, else takes its highest", () => {
  assert.equal(effortFor(CHOICES[2], "medium"), "medium");
  assert.equal(effortFor(CHOICES[0], "xhigh"), "high");
  assert.equal(effortFor(CHOICES[0], undefined), "high");
  assert.equal(effortFor(CHOICES[1], "high"), undefined, "a model with no effort takes none");
});

test("a pick reads as the model and its effort", () => {
  assert.equal(pickLabel(CHOICES[0], "high"), "Model A · high");
  assert.equal(pickLabel(CHOICES[1], "high"), "Model B");
});
