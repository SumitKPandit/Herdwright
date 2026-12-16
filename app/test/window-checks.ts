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
test("with the list hidden one bar holds the name and a quiet Needs you, and says the state once", () => {
  assert.deepEqual(seen.hidden, { bars: 1, needsPrimary: false, name: true, stateSaid: 1 });
  assert.equal(seen.hiddenConversation.stateSaid, 1, "with the conversation selected too (QA S1576 6)");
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
  assert.match(seen.planCard.card, /Retry three times\./);
});

// T423 Story 2: a worker's question with options draws them like the chat's question block, in light and dark.
for (const theme of ["optionCardLight", "optionCardDark"]) {
  test(`a question card with options draws them like the chat (${theme === "optionCardLight" ? "light" : "dark"})`, () => {
    const card = seen[theme];
    assert.equal(card.ask, "Engineering: Which cache?", JSON.stringify(card));
    assert.deepEqual(card.options, [
      { label: "Redis", primary: true, tag: "Recommended", why: "already deployed" },
      { label: "Memcached", primary: false, tag: null, why: "lighter" }]);
    assert.deepEqual(card.own, { box: true, send: "Send to Zed" });
    const low = Object.entries(card.contrast as Record<string, number>).filter(([, r]) => r < 4.5);
    assert.deepEqual(low, [], JSON.stringify(card.contrast));
    assert.equal(card.withinMeasure, true);
    assert.deepEqual(card.sent, ["Answer to Q1210, from its card, relay verbatim: Redis"], "an option sends the typed answer's message");
  });
}

// Design N3: the plan's own title is not shown a third time; the plan starts at its body.
test("a plan card does not repeat the plan's title", () => {
  assert.deepEqual(seen.planCard.headings, ["Steps"], JSON.stringify(seen.planCard));
});

// Design N7 (Zed): Later is a quiet button beside the card's main action, not in the header.
test("Later sits beside the card's main action", () => {
  assert.deepEqual(seen.questionCard.later, ["actions"]);
  assert.deepEqual(seen.planCard.later, ["actions"]);
});

// Review S1575 nit: a card's answer that was not sent stays on the card, in its box, and says why.
test("a card's answer that was not sent stays on the card", () => {
  assert.deepEqual({ ...seen.cardNotSent, sent: undefined },
    { selected: "Should the CSV export include deleted mentions?", value: "my words", problem: NOT_SENT, disabled: false, sent: undefined });
  assert.equal(seen.cardSent.selected, "Which branch?", "a sent answer moves on to the next card (Q1180)");
});

// QA S1576 2, design N1 (Q1177, Q1179): the state beside the name is never cut, the waiting state least of all.
test("the state beside the name is never cut short", () => {
  for (const name of ["stateWaiting720", "stateWaiting1360", "stateIdle720", "stateStarting720"]) {
    assert.equal(seen[name].whole, true, `${name}: ${JSON.stringify(seen[name])}`);
  }
  assert.equal(seen.stateWaiting720.title, "Waiting on your permission", "the full words on hover");
});

// QA S1576 4, design N2 (F10): an activity entry is one row, its time on the left; unfolding shows the entries.
test("an activity entry is one row, and unfolding shows it", () => {
  assert.deepEqual(seen.activityLog, { entries: 2, oneRow: true, inView: true });
});

// Design N6: short table cells keep their words on one line.
test("short table cells do not wrap", () => {
  assert.deepEqual(seen.table.filter(([, n]: [string, number]) => n !== 1), [], JSON.stringify(seen.table));
});

// Design N8: the conversation row has as much space above it as below.
test("the conversation row is spaced evenly", () => {
  assert.ok(Math.abs(seen.spacing.above - seen.spacing.below) <= 4, JSON.stringify(seen.spacing));
});

// QA S1576 5: while the first turn has no text yet, the empty conversation still shows its line.
test("the empty line shows until the first words arrive", () => {
  assert.deepEqual(seen.launching, ["Ask Zed anything, or answer what needs you in the list."]);
});

// QA S1586 2: a card that opens again shows Zed's reply formatted, as the card text is: a list is a list, bold is bold.
// Design round 3 R4: the reply is plain text under a quiet label, with no fill and no coloured side rule.
test("a reopened card shows its reply formatted, under a quiet label", () => {
  assert.deepEqual(seen.cardReply, { list: 2, bold: "Repos for T2:", border: "none", filled: false, label: "Zed" });
});

// Design round 3 R2: a diagram stops at the reading column plus a third (design F8), not at the window's edge.
test("a diagram is no wider than the column plus a third", () => {
  assert.ok(seen.frameWidth.right <= seen.frameWidth.limit, JSON.stringify(seen.frameWidth));
});

// Design round 3 R1 (user: the side stripe "looks like cheap ai slop"): the selected row is a solid ink fill with
// inverted text, no stripe; its text reads at 4.5:1, a permission row's too.
for (const name of ["selectedCardLight", "selectedCardDark", "selectedPermissionLight", "selectedPermissionDark"]) {
  test(`the selected row is an ink fill with inverted text (${name})`, () => {
    assert.deepEqual(seen[name], { shadow: "none", fillIsInk: true, title: true, meta: true });
  });
}

// Design round 3 R3: no dot before the state, so nothing dangles when it wraps under the name.
// QA S1586 3: at 720 px the waiting state stays clear of the Hide sidebar button.
test("the state has no leading dot and stays clear of the Hide sidebar button", () => {
  for (const name of ["stateWaiting720", "stateWaiting1360", "stateIdle720"]) {
    assert.equal(seen[name].dot, "none", name);
    assert.equal(seen[name].clearOfHide, true, `${name}: ${JSON.stringify(seen[name])}`);
  }
});
