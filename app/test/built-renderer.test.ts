// Checks on the built window (Q1200). F1: every classic script runs as a classic script, and the theme script
// sets light or dark before the first paint: the saved choice, else the system's. T422: the inbox layout.
import { test } from "node:test";
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { existsSync, readFileSync } from "node:fs";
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
  assert.match(rule(".turns > li > .body > .frame, .turns > li > .body > .frame-link"), /grid-column: 2 \/ -1;[^}]*max-width: calc\(var\(--measure\) \* 4 \/ 3\)/, "frames run past it, up to a third more (design F8, round 3 R2)");
  assert.doesNotMatch(rule(".worker-view pre"), /--measure/, "a worker's screen is not held to it");
});

// Design F7, F8, F10: table cells break only between words; a diagram is capped in height; an activity entry is one row.
test("tables, diagrams and the activity log keep their shape", () => {
  assert.match(rule(".prose :is(th, td)"), /overflow-wrap: normal;/);
  const frame = readFileSync(join(RENDERER, "frame.html"), "utf8");
  assert.match(frame, /svg \{[^}]*max-height: 22rem;/, "a diagram at most 22rem high");
  assert.match(rule(".activity ol > li"), /grid-template-columns: 5ch minmax\(0, 1fr\);/);
  assert.doesNotMatch(rule(".activity ol > li"), /border-top/);
});

// Story 2 (Q1a, Q1200): the frame page posts back only its height; its CSP comes only from the scheme's header
// (frame-scheme.test.ts), and the window may frame that scheme and nothing else.
test("the frame page posts back only its height, under one CSP", () => {
  const frame = readFileSync(join(RENDERER, "frame.html"), "utf8");
  assert.doesNotMatch(frame, /Content-Security-Policy/, "no second policy in the page");
  const script = readFileSync(join(RENDERER, "frame.js"), "utf8");
  const posts = [...script.matchAll(/postMessage\(([^;]*)\)/g)].map((m) => m[1]);
  assert.ok(posts.length > 0 && posts.every((p) => /^\{ (height|link): [^,}]+ \}, "\*"$/.test(p)), posts.join(" | "));
  const csp = /http-equiv="Content-Security-Policy" content="([^"]+)"/.exec(html)?.[1] ?? "";
  assert.match(csp, /frame-src herdwright-frame:(;|$)/, csp);
});

// Story 2 (Q1a): Mermaid's one browser bundle is copied; the package itself is not shipped.
test("the Mermaid bundle is copied and the package is not shipped whole", () => {
  assert.ok(existsSync(join(RENDERER, "mermaid.min.js")));
  const pkg = JSON.parse(readFileSync(join(import.meta.dirname, "..", "package.json"), "utf8"));
  assert.ok(pkg.devDependencies.mermaid, "mermaid is a dev dependency");
  assert.equal(pkg.dependencies.mermaid, undefined);
});

// Story 2 (Q1a, Q1200): in a real window, an html block's script runs but is sealed in: no window, bridge or
// storage, no request out, a link opens the system browser; a diagram draws; the scheme serves nothing else.
test("a reply's frames are sealed in a real window", { timeout: 90_000 }, () => {
  const electron = join(import.meta.dirname, "..", "node_modules", ".bin", "electron");
  const output = execFileSync(electron, [join(import.meta.dirname, "electron", "frame-sandbox.mjs")], { encoding: "utf8", timeout: 80_000 });
  const result = JSON.parse(/^RESULT (.*)$/m.exec(output)?.[1] ?? "null");
  assert.ok(result, output);
  const [sample, diagram, quadrant] = result.frames;
  assert.deepEqual(result.frames.map((f: { origin: string }) => f.origin), ["null", "null", "null", "null"], "opaque origins");
  assert.equal(sample.ran, "yes", "the block's own script runs");
  assert.deepEqual(result.seal, { parentDocument: "blocked", bridge: "blocked", storage: "blocked", fetch: "failed", img: "failed" });
  assert.deepEqual(result.hits, [], "no request reached the network: fetch, image or form");
  // the window never opens a link a frame posts (review S1585, QA S1586 1): it shows the address outside the frame,
  // and only the user's click on Open opens it; a script's click or post, window.open, another scheme and the form open nothing
  assert.deepEqual(result.afterPlainClick, [], "a real click on plain text in a block that posts links opens nothing");
  assert.deepEqual(result.afterLinkClicks, [], "a real click on a block's link opens nothing by itself");
  assert.match(result.strip ?? "", /https:\/\/example\.com\/from-frame/, "the clicked link's full address shows outside the frame");
  assert.deepEqual(result.opened, ["https://example.com/from-frame"], "only the user's click on Open opens the link; typing and clicking elsewhere while a block steals focus open nothing");
  // a block cannot keep focus the user did not give it (review S1585, Q1220): focus comes back, and of the keys typed
  // while it steals, at most one a steal is lost; the main process holds real keys (by-hand QA, addendum-3.md)
  const { text, steals } = result.typed;
  assert.ok(steals > 0, "the block stole focus while the user typed");
  let at = 0;
  for (const key of result.composer) at = text.indexOf(key, at) + 1 || Infinity;
  assert.ok(at <= text.length, `the composer holds the typed keys in order: ${result.composer}`);
  assert.ok(text.length - result.composer.length <= steals, `at most a key lost per steal: ${result.composer} (${steals} steals)`);
  assert.equal(result.focusBack, "composer", "focus is back where the user put it");
  assert.equal(result.pressedFrameKeepsFocus, "x", "a block the user pressed on keeps the focus they gave it");
  assert.equal(sample.linkColor, "rgb(18, 52, 86)", "a link in an html block takes the theme's accent, not the browser's blue (design N5)");
  assert.ok(quadrant.label >= 12, `diagram labels drawn at 12 px or more, not scaled down (design N4): ${quadrant.label}`);
  assert.equal(result.runs, 1, "a theme change recolours an html block without running its scripts again");
  assert.equal(diagram.svg, true, "the mermaid block draws");
  assert.ok(result.heights.every((h: number) => h > 20 && h !== 160), `frames take their posted height: ${result.heights}`);
  assert.deepEqual(result.notFound, { "frame.html": 200, "index.html": 404, "../package.json": 404, "%2e%2e/main/main.js": 404 });
});

await import("./window-checks.ts"); // the window as a reader sees it, on this build
