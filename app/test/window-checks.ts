// T422 round 2: the built window in Electron with a stubbed bridge (test/electron/window.mjs), checked as a reader
// sees it: line length, contrast, what the list and the header say, and what a question or a plan card does.
// Imported by built-renderer.test.ts after its build: two test files building dist at once would clobber it.
import { test } from "node:test";
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { join } from "node:path";

const APP = join(import.meta.dirname, "..");
const output = execFileSync(join(APP, "node_modules", ".bin", "electron"), [join(import.meta.dirname, "electron", "window.mjs")],
  { encoding: "utf8", timeout: 120_000 });
const seen = JSON.parse(/^RESULT (.*)$/m.exec(output)?.[1] ?? "null");
const NOT_SENT = "Not sent: Zed has stopped. Your message is back in the box.";

test("the window ran every scenario", () => assert.ok(seen, output));

// QA S1572 / design F1, Q1175, Q1198: prose holds about 68 characters a line, measured as rendered.
test("a reply's prose holds 60 to 75 characters a line", () => {
  const longest = Math.max(...seen.reading.reply);
  assert.ok(longest >= 60 && longest <= 75, `lines of ${seen.reading.reply}`);
});

// QA S1572 finding 2: a message queued during a turn does not end that turn's reply.
test("a queued message leaves the running turn's reply above it", () => {
  assert.deepEqual(seen.queued.map(([kind, text]: [string, string]) => [kind, text]), [
    ["turn user", "YouCount to five."], ["turn coordinator", "Zed1 2 3 4 5"], ["turn user", "YouAnd then stop."]]);
});

// Review S1571: a question's answer that was not sent stays editable and says why.
test("a question's answer that was not sent stays in its box", () => {
  assert.deepEqual({ ...seen.questionNotSent, sent: undefined }, { disabled: false, value: "my words", problem: NOT_SENT, answered: null, sent: undefined });
  assert.equal(seen.questionSent.disabled, true);
  assert.equal(seen.questionSent.answered, "You answered: my words");
});

// Design F9: while Zed waits on its permission request the header says so, and no empty turn label shows.
test("the header says the assistant waits on a permission; no empty turn", () => {
  assert.deepEqual(seen.permission, { meta: "Waiting on your permission", emptyTurns: 0 });
});

// Design F15 within Q1181: the new-reply mark is weight and colour: title and preview bold, the preview in ink.
test("a new reply marks the conversation row in bold ink", () => {
  const mark = seen.newReply;
  assert.ok(mark, "the row is marked");
  assert.ok(Number(mark.title) >= 700 && Number(mark.meta) >= 700, JSON.stringify(mark));
  assert.equal(mark.metaColor, mark.ink);
});

// Design F12 (Q1203): an empty conversation shows one plain line.
test("an empty conversation shows one plain line", () => {
  assert.deepEqual(seen.empty, ["Ask Zed anything, or answer what needs you in the list."]);
});

// Design F11, F14 (Q1177, Q1204): the name shows once, at the list's top, with the state beside it.
test("the assistant's name shows once, its state beside it", () => {
  assert.deepEqual(seen.names, { outside: ["assistant"], stateBesideName: true });
});

// Design F13: with the list hidden there is one bar, with the logo and the name, and its Needs you button is quiet.
test("with the list hidden one bar holds the name and a quiet Needs you", () => {
  assert.deepEqual(seen.hidden, { bars: 1, needsPrimary: false, name: true });
});

// Design F2, F3 (brief round 2): text 4.5:1, marks, the selected row and input borders 3:1, light and dark.
for (const theme of ["contrastLight", "contrastDark"]) {
  test(`contrast holds in ${theme === "contrastLight" ? "light" : "dark"}`, () => {
    const ratios = seen[theme] as Record<string, number>;
    const low = Object.entries(ratios).filter(([name, r]) => r < (["logo", "selection", "inputBorder"].includes(name) ? 3 : 4.5));
    assert.deepEqual(low, [], JSON.stringify(ratios));
  });
}

// Design F5: a question's number and owner move out of its title.
test("a question card's row leads with the question", () => {
  assert.equal(seen.questionCard.title, "Should the CSV export include deleted mentions?");
  assert.match(seen.questionCard.meta, /Engineering/);
  assert.match(seen.questionCard.head, /Q1170/);
});

// Design F4 (brief round 2): a plan card shows the plan, formatted, before Approve.
test("a plan card shows the plan to approve", () => {
  assert.ok(seen.planCard.headings.includes("Plan: add retries to the Slack sync"), JSON.stringify(seen.planCard));
  assert.match(seen.planCard.card, /Retry three times\./);
});
