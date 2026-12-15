// Story 2 (Q1a, Q1200): the reply frame's own files come through an app-private scheme that serves exactly three
// files by name, the frame page with its CSP as a header; any other path is 404, never a file looked up from the URL.
import { test } from "node:test";
import assert from "node:assert/strict";
import { mkdirSync, mkdtempSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { FRAME_CSP, FRAME_PAGE, FRAME_SCHEME, frameResponse } from "../src/main/frame-scheme.ts";

const dir = mkdtempSync(join(tmpdir(), "frame-scheme-"));
mkdirSync(join(dir, "fonts"));
for (const name of ["frame.html", "frame.js", "mermaid.min.js", "index.html", "package.json", "fonts/RedHatText.ttf", "fonts/RedHatDisplay.ttf"]) writeFileSync(join(dir, name), name);

test("the scheme serves the frame page, its script and Mermaid, the page with its CSP", async () => {
  const page = await frameResponse(FRAME_PAGE, dir);
  assert.equal(page.status, 200);
  assert.equal(await page.text(), "frame.html");
  assert.match(page.headers.get("content-type")!, /^text\/html/);
  assert.equal(page.headers.get("content-security-policy"), FRAME_CSP);
  for (const name of ["frame.js", "mermaid.min.js"]) {
    const script = await frameResponse(`${FRAME_SCHEME}://frame/${name}`, dir);
    assert.equal(await script.text(), name);
    assert.match(script.headers.get("content-type")!, /^text\/javascript/);
  }
  const font = await frameResponse(`${FRAME_SCHEME}://frame/fonts/RedHatText.ttf`, dir);
  assert.equal(await font.text(), "fonts/RedHatText.ttf", "the window's own text face, the fourth file (Q1202)");
  assert.equal(font.headers.get("content-type"), "font/ttf");
});

test("any other path is 404, ../ ones included", async () => {
  for (const url of ["index.html", "fonts/RedHatDisplay.ttf", "RedHatText.ttf", "../package.json", "..%2fpackage.json", "%2e%2e/package.json", "frame.html/", "FRAME.HTML", ""]
    .map((path) => `${FRAME_SCHEME}://frame/${path}`).concat(`${FRAME_SCHEME}://other/frame.html`, `file://${dir}/frame.html`)) {
    assert.equal((await frameResponse(url, dir)).status, 404, url);
  }
});

test("the frame's CSP: inline and scheme scripts, inline styles, data: images; no network, frames or forms", () => {
  const rules = Object.fromEntries(FRAME_CSP.split(";").map((r) => r.trim().split(/\s+/)).map(([k, ...v]) => [k, v.join(" ")]));
  assert.deepEqual(rules, {
    "default-src": "'none'", "script-src": `${FRAME_SCHEME}: 'unsafe-inline'`, "style-src": "'unsafe-inline'", "font-src": `${FRAME_SCHEME}:`,
    "img-src": "data:", "form-action": "'none'",
  });
});
