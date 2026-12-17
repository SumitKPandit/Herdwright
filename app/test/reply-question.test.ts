// Story 2: answering a reply's question sends one fixed message, once.
import { test } from "node:test";
import assert from "node:assert/strict";
import { PlanApproval, ReplyQuestion } from "../src/renderer/reply-question.ts";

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

// T434 Story 3: an item brought by `bin/hw next` is answered in the conversation and relayed by its id.
test("answering a brought question names its Q-id, once, by click or own words", () => {
  const picked = new ReplyQuestion("Which log entry keeps one?", "Q12");
  assert.deepEqual(picked.pick("Keep it"), { send: "Answer to Q12, from the conversation, relay verbatim: Keep it" });
  assert.deepEqual(picked.pick("Merge it"), { problem: "Already answered." });
  const written = new ReplyQuestion("Which log entry keeps one?", "Q12");
  assert.deepEqual(written.write(" neither "), { send: "Answer to Q12, from the conversation, relay verbatim: neither" });
});

test("a plan is approved with one click, or changes are asked in the user's words", () => {
  assert.deepEqual(new PlanApproval("T9").pick("Approve"), { send: "Approve T9's plan (bin/hw plan approve), from the conversation." });
  const changes = new PlanApproval("T9");
  assert.deepEqual(changes.write("Split step 3"), { send: "Changes to T9's plan, relay verbatim: Split step 3" });
  assert.deepEqual(changes.pick("Approve"), { problem: "Already answered." });
});
