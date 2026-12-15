// Checks on the built window (addendum 1). F1: every classic script runs as a classic script, and the theme script
// sets light or dark before the first paint: the saved choice, else the system's. The bar clears the window buttons.
import { test } from "node:test";
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { readFileSync } from "node:fs";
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

test("the bar's content starts right of the macOS window buttons", () => {
  const css = readFileSync(join(RENDERER, "app.css"), "utf8");
  const bar = /\n\.bar \{([^}]*)\}/.exec(css)?.[1] ?? "";
  const padding = /padding-left: var\(--window-buttons\)/.test(bar) ? /--window-buttons: (\d+)px/.exec(css)?.[1] : undefined;
  assert.ok(padding && Number(padding) > WINDOW_BUTTONS_END, `.bar {${bar}} must pad its left by --window-buttons, over ${WINDOW_BUTTONS_END}px`);
});
