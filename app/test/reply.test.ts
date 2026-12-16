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
const unescape = (s: string) => s.replace(/&quot;/g, '"').replace(/&#39;/g, "'").replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&amp;/g, "&");
const attr = (html: string, name: string) => [...html.matchAll(new RegExp(`${name}="([^"]*)"`, "g"))].map((m) => unescape(m[1]));

test("markdown headings, lists and tables keep their structure", () => {
  const html = renderReply("## Plan\n\n### Steps\n\n- one\n- two\n\n1. first\n\n| a | b |\n|---|---|\n| 1 | 2 |\n\n<b>raw</b>");
  for (const tag of ["<h2", "<h3", "<ul>", "<ol>", "<table>"]) assert.ok(html.includes(tag), `${tag} in ${html}`);
  assert.ok(html.includes("&lt;b&gt;raw&lt;/b&gt;"), html);
});

const QUESTION = ["Include deleted mentions?", "* Exclude them: matches the ticket", "- Include them: 30 days kept",
  "- Add a filter: one more <setting>"].join("\n");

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

test("a mermaid block and an html block become sandboxed frames", () => {
  const diagram = "flowchart LR\n  a[\"Plan\"] --> b";
  const sample = "<svg viewBox='0 0 10 10'><circle r='4'/></svg><script>parent.herdwright</script>";
  const html = renderReply("Text before\n\n" + fence("mermaid", diagram) + "\n\n**between**\n\n" + fence("html", sample));
  const frames = [...html.matchAll(/<iframe[^>]*>/g)].map((m) => m[0]);
  assert.equal(frames.length, 2, html);
  for (const frame of frames) {
    assert.match(frame, / sandbox="allow-scripts"/, "no popups: a block opens a page only through a clicked link (Q1201)");
    assert.doesNotMatch(frame, /allow-same-origin/);
    assert.match(frame, / src="herdwright-frame:\/\/frame\/frame\.html"/);
  }
  assert.deepEqual(attr(html, "data-kind"), ["mermaid", "html"]);
  assert.deepEqual(attr(html, "data-source"), [diagram, sample]);
  assert.ok(!html.includes("<script>"), "the source is carried escaped");
  assert.ok(html.includes("<strong>between</strong>") && html.includes("Text before"), html);
});

test("a large embedded image reaches its frame whole", () => {
  const png = Buffer.alloc(2 * 1024 * 1024, 7).toString("base64");
  const sample = `<img alt="logo" src="data:image/png;base64,${png}">`;
  const [source] = attr(renderReply(fence("html", sample)), "data-source");
  assert.equal(source.length, sample.length);
  assert.equal(source.slice(-40), sample.slice(-40));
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
