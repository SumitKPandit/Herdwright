// A coordinator reply as the window shows it: markdown turned into HTML, with the reply blocks the app draws itself
// (plan T422, "Rich replies"): a `question` block becomes a question with its options and a free-text box; a `mermaid`
// or `html` block becomes a sandboxed frame (no `allow-same-origin`) that the window posts the source to. A block that
// does not parse, and any other fenced block, shows as code, so nothing is dropped.
import { Marked, type Renderer, type Tokens } from "marked";
import { FRAME_PAGE } from "./frame-scheme.ts";

// the coordinator's raw HTML is shown as text, never as markup
function rawHtmlAsText({ text }: { text: string }): string {
  return escapeHtml(text);
}
const SHORT_CELL = 12; // characters: "30 min", "2026-12-16", "T423" stay on one line; a sentence may wrap (design N6)

/** A short body cell, marked so it does not wrap; marked draws every other cell itself. */
function tablecell(this: Renderer, cell: Tokens.TableCell): string | false {
  if (cell.header || cell.text.trim().length > SHORT_CELL) return false;
  return `<td class="short"${cell.align ? ` align="${cell.align}"` : ""}>${this.parser.parseInline(cell.tokens)}</td>\n`;
}

const shared = { html: rawHtmlAsText, tablecell };
const markdown = new Marked({ renderer: { ...shared, code: block } });
const cardMarkdown = new Marked({ renderer: shared }); // a card's text: formatted, its blocks shown as code (Q12)

export function renderReply(text: string): string {
  return markdown.parse(text) as string;
}

export function renderCardText(text: string): string {
  return cardMarkdown.parse(text) as string;
}

/** A fenced block the app draws, or false for marked's own code block. */
function block({ lang, text }: Tokens.Code): string | false {
  if (lang === "question") return question(text);
  if (lang === "mermaid" || lang === "html") return frame(lang, text);
  return false;
}

type Option = { label: string; why: string; recommended: boolean };

/** First line the question; then one option per line, `* ` the recommended one, `- ` the others, each `Label: why`. */
function question(text: string): string | false {
  const [ask, ...rest] = text.split("\n").map((line) => line.trim()).filter(Boolean);
  const options = rest.map((line): Option | null => {
    const option = /^([*-])\s+(.+?)(?::\s+(.+))?$/.exec(line);
    return option ? { label: option[2], why: option[3] ?? "", recommended: option[1] === "*" } : null;
  });
  if (!ask || options.length === 0 || options.includes(null)) return false;
  const sorted = (options as Option[]).sort((a, b) => Number(b.recommended) - Number(a.recommended));
  const items = sorted.map((o) => `<li class="option${o.recommended ? " recommended" : ""}">`
    + `<button type="button"${o.recommended ? ' class="primary"' : ""} data-answer="${escapeHtml(o.label)}">${escapeHtml(o.label)}</button>`
    + (o.recommended ? '<span class="tag">Recommended</span>' : "")
    + (o.why ? `<span class="why">${escapeHtml(o.why)}</span>` : "") + "</li>");
  return `<div class="question" data-question="${escapeHtml(ask)}"><p class="ask">${escapeHtml(ask)}</p>`
    + `<ul class="options">${items.join("")}</ul>`
    + '<div class="own"><textarea rows="2" aria-label="Your own answer" placeholder="Your own answer"></textarea>'
    + '<button type="button" data-own>Send</button><span class="problem" aria-live="polite"></span></div></div>\n';
}

function frame(kind: string, source: string): string {
  return `<iframe class="frame" sandbox="allow-scripts" src="${FRAME_PAGE}" data-kind="${kind}"`
    + ` data-source="${escapeHtml(source)}" title="${kind === "mermaid" ? "Diagram" : "Sample"}"></iframe>\n`;
}

function escapeHtml(text: string): string {
  return text.replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]!);
}
