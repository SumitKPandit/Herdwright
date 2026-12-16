// T430: the words of the status line under the user's message (plan, D1 words table).
import { test } from "node:test";
import assert from "node:assert/strict";
import { stepWords } from "../src/renderer/step-words.ts";

test("each step says what the plan's words table says", () => {
  const tool = (tool: string, detail: string) => stepWords({ kind: "tool", tool, detail });
  assert.equal(stepWords({ kind: "working" }), "Working");
  assert.equal(stepWords({ kind: "thinking" }), "Thinking");
  assert.equal(stepWords({ kind: "compacting" }), "Compacting the conversation");
  assert.equal(stepWords({ kind: "permission", tool: "Bash" }), "Waiting on your permission: Bash");
  assert.equal(tool("Bash", "ls"), "Running a command: ls");
  assert.equal(tool("Read", "a.md"), "Reading a.md");
  assert.equal(tool("Edit", "a.md"), "Editing a.md");
  assert.equal(tool("Write", "a.md"), "Editing a.md");
  assert.equal(tool("Grep", "T4"), "Searching: T4");
  assert.equal(tool("Glob", "*.md"), "Searching: *.md");
  assert.equal(tool("Agent", "Find it"), "Starting a helper: Find it");
  assert.equal(tool("WebFetch", '{"url":"x"}'), 'Using WebFetch: {"url":"x"}');
});
