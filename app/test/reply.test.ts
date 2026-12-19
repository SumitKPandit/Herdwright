// Story 2: a coordinator reply rendered for the window.
import { test } from "node:test";
import assert from "node:assert/strict";
import { renderCardText, renderReply } from "../src/main/reply.ts";

test("raw HTML in a reply is shown as text", () => {
  const html = renderReply('Look: <img src=x onerror="alert(1)"> and\n\n<script>alert(2)</script>');
  assert.ok(!html.includes("<img"), html);
  assert.ok(!html.includes("<script"), html);
  assert.ok(html.includes("&lt;img"), html);
  assert.ok(html.includes("&lt;script&gt;"), html);
});

const fence = (kind: string, body: string) => "```" + kind + "\n" + body + "\n```";
const unescape = (s: string) =>
  s
    .replace(/&quot;/g, '"')
    .replace(/&#39;/g, "'")
    .replace(/&lt;/g, "<")
    .replace(/&gt;/g, ">")
    .replace(/&amp;/g, "&");
const attr = (html: string, name: string) => [...html.matchAll(new RegExp(`${name}="([^"]*)"`, "g"))].map((m) => unescape(m[1]));

test("markdown headings, lists and tables keep their structure", () => {
  const html = renderReply("## Plan\n\n### Steps\n\n- one\n- two\n\n1. first\n\n| a | b |\n|---|---|\n| 1 | 2 |\n\n<b>raw</b>");
  for (const tag of ["<h2", "<h3", "<ul>", "<ol>", "<table>"]) assert.ok(html.includes(tag), `${tag} in ${html}`);
  assert.ok(html.includes("&lt;b&gt;raw&lt;/b&gt;"), html);
});

const QUESTION = ["Include deleted mentions?", "* Exclude them: matches the ticket", "- Include them: 30 days kept", "- Add a filter: one more <setting>"].join(
  "\n",
);

test("a question block becomes a question with a recommended option, other options and a free-text box", () => {
  const html = renderReply("Before I go on:\n\n" + fence("question", QUESTION));
  assert.deepEqual(attr(html, "data-question"), ["Include deleted mentions?"]);
  assert.deepEqual(attr(html, "data-answer"), ["Exclude them", "Include them", "Add a filter"], "the recommended option first");
  assert.match(html, /class="option recommended"[\s\S]*Recommended[\s\S]*matches the ticket/);
  assert.match(html, /30 days kept[\s\S]*one more &lt;setting&gt;/, "every why shown, escaped");
  assert.ok(html.includes("<textarea"), "a free-text box");
  assert.ok(html.includes("Before I go on"), html);
  assert.ok(!html.includes("<setting>"), html);
});

test("a malformed block shows as plain code", () => {
  const html = renderReply(fence("question", "Include deleted mentions?\nno options here"));
  assert.ok(!html.includes("data-question"), html);
  assert.ok(html.includes("<pre><code") && html.includes("no options here"), html);
});

// T452 (user, 2026-12-16): a reply draws no diagram and no preview; their blocks read as code.
test("a mermaid block shows as code", () => {
  const html = renderReply("Text before\n\n" + fence("mermaid", 'flowchart LR\n  a["Plan"] --> b') + "\n\n**after**");
  assert.ok(html.includes('<pre><code class="language-mermaid">flowchart LR\n  a[&quot;Plan&quot;] --&gt; b'), html);
  assert.ok(!html.includes("<iframe"), html);
  assert.ok(html.includes("Text before") && html.includes("<strong>after</strong>"), html);
});

test("an html block shows as code", () => {
  const html = renderReply(fence("html", "<svg viewBox='0 0 10 10'><circle r='4'/></svg><script>parent.herdwright</script>"));
  assert.ok(html.includes('<pre><code class="language-html">&lt;svg') && html.includes("&lt;script&gt;parent.herdwright"), html);
  assert.ok(!html.includes("<iframe") && !html.includes("<script>"), html);
});

test("a card's text is formatted, its blocks shown as code", () => {
  const html = renderCardText("Q7 (Design): pick one\n\n- `main`\n- `deploy`\n\n<img src=x onerror=alert(1)>\n\n" + fence("mermaid", "flowchart LR\n a --> b"));
  assert.ok(html.includes("<ul>") && html.includes("<code>main</code>"), html);
  assert.ok(html.includes("&lt;img"), html);
  assert.ok(!html.includes("<iframe") && html.includes("<pre><code"), html);
});

// Design N6: a short cell ("30 min") keeps its words on one line; a long one may wrap.
test("short table cells are marked to stay whole", () => {
  const html = renderReply("| Step | What | Time |\n|---|---|---|\n| 1 | Add the retry test that fails until the sync retries | 30 min |");
  assert.match(html, /<td class="short">30 min<\/td>/);
  assert.match(html, /<td>Add the retry test/);
  assert.match(renderCardText("| A | B |\n|---|:-:|\n| x | 20 min |"), /<td class="short" align="center">20 min<\/td>/);
});

// T434 Story 3: the blocks `bin/hw next` prints.
test("a question block with a Q-id carries it, and needs no options", () => {
  const html = renderReply(fence("question Q12", QUESTION));
  assert.deepEqual(attr(html, "data-question-id"), ["Q12"]);
  assert.deepEqual(attr(html, "data-answer"), ["Exclude them", "Include them", "Add a filter"]);
  const open = renderReply(fence("question Q13", "Which log entry keeps one?\nThe old one changed."));
  assert.deepEqual(attr(open, "data-question-id"), ["Q13"]);
  assert.ok(open.includes("The old one changed.") && open.includes("<textarea"), open);
  assert.ok(!open.includes("data-answer"), open);
  // S1742#1: a bullet line followed by prose is part of the ask, not options.
  const prose = renderReply(fence("question Q5", "Which store should T9 use?\n- Postgres is what we run today\nPlease decide before Friday."));
  assert.ok(prose.includes("Please decide before Friday.") && prose.includes("<textarea") && !prose.includes("<pre"), prose);
  assert.ok(!prose.includes("data-answer"), prose);
});

test("a plan block is a place the window reads the plan into", () => {
  const html = renderReply(fence("plan T9", ""));
  assert.deepEqual(attr(html, "data-plan"), ["T9"]);
  assert.ok(!html.includes("<pre"), html);
});

test("an approve block offers Approve and a box for changes", () => {
  const html = renderReply(fence("approve T9", ""));
  assert.deepEqual(attr(html, "data-approve"), ["T9"]);
  assert.ok(html.includes(">Approve</button>") && html.includes("<textarea"), html);
});

test("a block with a malformed id shows as code", () => {
  for (const kind of ["question Q", "plan 9", "approve T9 x"]) assert.ok(renderReply(fence(kind, "x\n* a")).includes("<pre"), kind);
});
