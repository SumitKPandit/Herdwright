// Story 2: answering a reply's question sends one fixed message, once.
import { test } from "node:test";
import assert from "node:assert/strict";
import { ReplyQuestion } from "../src/renderer/reply-question.ts";

test("answering a reply's question sends the fixed message once", () => {
  const picked = new ReplyQuestion("Include deleted mentions?");
  assert.deepEqual(picked.pick("Exclude them"), { send: 'Answer to "Include deleted mentions?", from your reply: Exclude them' });
  assert.equal(picked.answer, "Exclude them");
  assert.deepEqual(picked.pick("Include them"), { problem: "Already answered." });
  assert.deepEqual(picked.write("something else"), { problem: "Already answered." });

  const written = new ReplyQuestion("Include deleted mentions?");
  assert.deepEqual(written.write("   "), { problem: "Write an answer first." });
  assert.equal(written.answer, null);
  assert.deepEqual(written.write("  Only the last 7 days  "), { send: 'Answer to "Include deleted mentions?", from your reply: Only the last 7 days' });
});

test("an answer that was not sent may be given again", () => {
  const question = new ReplyQuestion("Include deleted mentions?");
  question.pick("Exclude them");
  question.notSent();
  assert.equal(question.answer, null);
  assert.deepEqual(question.write("my words"), { send: 'Answer to "Include deleted mentions?", from your reply: my words' });
});
