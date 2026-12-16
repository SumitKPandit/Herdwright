// Checks on the built window (Q1200). F1: every classic script runs as a classic script, and the theme script
// sets light or dark before the first paint: the saved choice, else the system's. T422: the inbox layout.
import { test } from "node:test";
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { existsSync, readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { runInNewContext } from "node:vm";

const RENDERER = join(import.meta.dirname, "..", "dist", "renderer");
execFileSync("npm", ["run", "build"], { cwd: join(import.meta.dirname, ".."), stdio: "ignore" });

const html = readFileSync(join(RENDERER, "index.html"), "utf8");
const classic = [...html.matchAll(/<script(?![^>]*type="module")[^>]*src="([^"]+)"/g)].map((m) => m[1]);

/** Runs one built classic script in a page stand-in; returns the theme it set. */
function themeAfter(file: string, saved: string | null, systemDark: boolean): string | undefined {
  const root = { dataset: {} as Record<string, string> };
  runInNewContext(readFileSync(join(RENDERER, file), "utf8"), {
    document: { documentElement: root },
    localStorage: { getItem: () => saved },
    matchMedia: () => ({ matches: systemDark }),
  }, { filename: file });
  return root.dataset.theme;
}

test("the window loads a classic theme script", () => {
  assert.ok(classic.some((file) => file.startsWith("theme.")), html);
});

test("the theme follows the system when nothing is saved, and the saved choice over it", () => {
  const theme = classic.find((file) => file.startsWith("theme."))!;
  assert.equal(themeAfter(theme, null, true), "dark");
  assert.equal(themeAfter(theme, null, false), "light");
  assert.equal(themeAfter(theme, "dark", false), "dark");
  assert.equal(themeAfter(theme, "light", true), "light");
});

// The window has titleBarStyle "hiddenInset": macOS draws close, minimise and zoom over the bar's top left, ending
// about 78 px in (the user saw the assistant's name under them, round 2).
const WINDOW_BUTTONS_END = 78;

const css = readFileSync(join(RENDERER, "app.css"), "utf8");
const rule = (selector: string) => new RegExp(`\\n${selector.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")} \\{([^}]*)\\}`).exec(css)?.[1] ?? "";

// Story 1 (Q6): the logo sits beside the assistant's name, at the top of the list, right of the window buttons.
test("the logo and the assistant's name clear the macOS window buttons", () => {
  const top = /<header class="who-bar"[^>]*>([\s\S]*?)<\/header>/.exec(html)?.[1] ?? "";
  assert.match(top, /<svg class="logo"[\s\S]*<\/svg><div class="who"><h1 id="assistant">/, "the logo right before the name");
  const padding = /padding: [^;]* var\(--window-buttons\);/.test(rule(".who-bar")) ? /--window-buttons: (\d+)px/.exec(css)?.[1] : undefined;
  assert.ok(padding && Number(padding) > WINDOW_BUTTONS_END, `.who-bar {${rule(".who-bar")}} must pad its left by --window-buttons, over ${WINDOW_BUTTONS_END}px`);
  assert.match(rule(".window.list-hidden .content-head"), /padding-left: var\(--window-buttons\);/, "with the list hidden, the one bar clears them too (design F13)");
  assert.doesNotMatch(css, /\n\.bar \{/, "no other bar is drawn under the buttons");
});

// Story 1 (Q4a): two columns, the list clamped, the content the rest.
test("the content area takes the rest of the window, also on a 13-inch screen", () => {
  assert.match(css, /--list: clamp\(16rem, 24vw, 22rem\);/);
  assert.match(rule(".window"), /grid-template-columns: var\(--list\) minmax\(0, 1fr\);/);
  assert.doesNotMatch(css, /--pane-side/);
});

// Story 1 (Q4a): prose at about 68 characters a line (counted as rendered in window.test.ts); wide content is not held to it.
test("prose keeps a readable line length; wide content does not", () => {
  assert.match(css, /--measure: \d+(\.\d+)?rem;/, "a measure sized to Red Hat Text, not to the width of its zero (QA S1572)");
  assert.match(rule(".turns"), /var\(--measure\)/, "the chat's turns");
  assert.match(rule(".composer"), /max-width: [^;]*var\(--measure\)/, "the composer");
  assert.match(rule(".card-view .measure"), /max-width: 30\.5rem;/, "a card's text keeps Q1198's width (T431: out of scope, going with T434)");
  assert.match(css, /\.turns > li > \.body > :is\(table, pre[^)]*\) \{[^}]*grid-column: 2 \/ -1;/, "tables and code run past the measure");
  assert.doesNotMatch(rule(".worker-view pre"), /--measure/, "a worker's screen is not held to it");
});

// Design F7, F10: table cells break only between words; an activity entry is one row.
test("tables and the activity log keep their shape", () => {
  assert.match(rule(".prose :is(th, td)"), /overflow-wrap: normal;/);
  assert.match(rule(".activity ol > li"), /grid-template-columns: 5ch minmax\(0, 1fr\);/);
  assert.doesNotMatch(rule(".activity ol > li"), /border-top/);
});

// T452: the app ships no embedded frames and no diagram bundle.
test("the built window has no frames and no Mermaid", () => {
  const dist = join(RENDERER, "..");
  for (const file of ["renderer/frame.html", "renderer/frame.js", "renderer/mermaid.min.js", "main/frame-scheme.js", "main/frame-focus.js"]) {
    assert.ok(!existsSync(join(dist, file)), file);
  }
  for (const file of ["package.json", "package-lock.json"]) {
    assert.doesNotMatch(readFileSync(join(dist, "..", file), "utf8"), /mermaid/i, file);
  }
  assert.doesNotMatch(html, /frame-src/);
  const scripts = (readdirSync(dist, { recursive: true }) as string[]).filter((file) => file.endsWith(".js"));
  const framed = scripts.filter((file) => /iframe|herdwright-frame/.test(readFileSync(join(dist, file), "utf8")));
  assert.deepEqual(framed, []);
});

await import("./window-checks.ts"); // the window as a reader sees it, on this build
