// A coordinator reply as the window shows it: markdown turned into HTML, with the reply blocks the app draws itself
// (plan T422, "Rich replies"): a `question` block becomes a question with its options and a free-text box. A block that
// does not parse, and any other fenced block, shows as code, so nothing is dropped and nothing in a reply runs (T452).
import { Marked, type Renderer, type Tokens } from "marked";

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
const cardMarkdown = new Marked({ renderer: shared }); // a plan or a brought question: formatted, its blocks shown as code (Q12)

export function renderReply(text: string): string {
  return markdown.parse(text) as string;
}

export function renderCardText(text: string): string {
  return cardMarkdown.parse(text) as string;
}

/** A fenced block the app draws, or false for marked's own code block. `bin/hw next` (T434) names its item in the info
 * string: `question Q<n>`, `plan T<n>`, `approve T<n>`. */
function block({ lang, text }: Tokens.Code): string | false {
  if (lang === "question") return question(text);
  const named = /^(question Q|plan T|approve T)(\d+)$/.exec(lang ?? "");
  if (!named) return false;
  const id = named[1].slice(-1) + named[2];
  if (named[1] === "plan T") return `<section class="plan" data-plan="${id}" aria-label="${id}'s plan"><p class="state-note">Reading the plan…</p></section>\n`;
  if (named[1] === "approve T") return approve(id);
  return question(text, id);
}

type Option = { label: string; why: string; recommended: boolean };
const OPTION = /^([*-])\s+(.+?)(?::\s+(.+))?$/;

/** First line the question; then one option per line, `* ` the recommended one, `- ` the others, each `Label: why`.
 * A brought question (`id`) may run over several lines before its options, and may have none: own words only. */
function question(text: string, id?: string): string | false {
  const lines = text
    .split("\n")
    .map((line) => line.trim())
    .filter(Boolean);
  const askLines = id ? lines.findIndex((line) => OPTION.test(line)) : 1;
  const allOptions = askLines >= 0 && lines.slice(askLines).every((line) => OPTION.test(line));
  // A brought question whose bullets are followed by prose has no options: every line is the ask.
  const [asked, rest] = askLines < 0 || (id && !allOptions) ? [lines, []] : [lines.slice(0, askLines), lines.slice(askLines)];
  const ask = asked[0];
  const options = rest.map((line): Option | null => {
    const option = OPTION.exec(line);
    return option ? { label: option[2], why: option[3] ?? "", recommended: option[1] === "*" } : null;
  });
  if (!ask || (!id && options.length === 0) || options.includes(null)) return false;
  const sorted = (options as Option[]).sort((a, b) => Number(b.recommended) - Number(a.recommended));
  const items = sorted.map(
    (o) =>
      `<li class="option${o.recommended ? " recommended" : ""}">` +
      `<button type="button"${o.recommended ? ' class="primary"' : ""} data-answer="${escapeHtml(o.label)}">${escapeHtml(o.label)}</button>` +
      (o.recommended ? '<span class="tag">Recommended</span>' : "") +
      (o.why ? `<span class="why">${escapeHtml(o.why)}</span>` : "") +
      "</li>",
  );
  const askHtml = id ? `<div class="ask"><p class="question-id">${id}</p>${renderCardText(asked.join("\n"))}</div>` : `<p class="ask">${escapeHtml(ask)}</p>`;
  return (
    `<div class="question" data-question="${escapeHtml(ask)}"${id ? ` data-question-id="${id}"` : ""}>${askHtml}` +
    (items.length ? `<ul class="options">${items.join("")}</ul>` : "") +
    '<div class="own"><textarea rows="2" aria-label="Your own answer" placeholder="Your own answer"></textarea>' +
    '<button type="button" data-own>Send</button><span class="problem" aria-live="polite"></span></div></div>\n'
  );
}

/** A plan's approval: one click, or the changes the user wants in their own words. */
function approve(task: string): string {
  return (
    `<div class="question approve" data-approve="${task}"><p class="ask">Approve ${task}'s plan?</p>` +
    `<ul class="options"><li class="option"><button type="button" class="primary" data-answer="Approve">Approve</button></li></ul>` +
    '<div class="own"><textarea rows="2" aria-label="Changes you want" placeholder="Or ask for changes"></textarea>' +
    '<button type="button" data-own>Send</button><span class="problem" aria-live="polite"></span></div></div>\n'
  );
}

function escapeHtml(text: string): string {
  return text.replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]!);
}
