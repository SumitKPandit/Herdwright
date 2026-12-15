// Addendum 1, R1: a link in a reply opens in the system browser; the window never leaves the app.
import { test } from "node:test";
import assert from "node:assert/strict";
import { EventEmitter } from "node:events";
import { guardNavigation } from "../src/main/navigation.ts";

function fakeContents() {
  const contents = Object.assign(new EventEmitter(), {
    openHandler: null as null | ((details: { url: string; postBody?: unknown }) => { action: string }),
    setWindowOpenHandler(handler: (details: { url: string; postBody?: unknown }) => { action: string }) { contents.openHandler = handler; },
  });
  return contents;
}

test("a link the window would follow opens in the system browser instead", () => {
  const contents = fakeContents();
  const opened: string[] = [];
  guardNavigation(contents as never, (url) => opened.push(url));
  let stopped = false;
  contents.emit("will-navigate", { preventDefault: () => (stopped = true) }, "https://github.com/o/r/pull/1");
  assert.equal(stopped, true);
  assert.deepEqual(contents.openHandler!({ url: "https://example.com/x" }), { action: "deny" });
  assert.deepEqual(opened, ["https://github.com/o/r/pull/1", "https://example.com/x"]);
});

test("a link that is not http(s) opens nothing", () => {
  const contents = fakeContents();
  const opened: string[] = [];
  guardNavigation(contents as never, (url) => opened.push(url));
  let stopped = false;
  contents.emit("will-navigate", { preventDefault: () => (stopped = true) }, "file:///etc/passwd");
  assert.equal(stopped, true);
  assert.deepEqual(contents.openHandler!({ url: "javascript:alert(1)" }), { action: "deny" });
  assert.deepEqual(opened, []);
});

// T422 Q1200: a form in a reply's frame posts into a new window; nothing opens, so its data goes nowhere.
test("a form posted into a new window opens nothing", () => {
  const contents = fakeContents();
  const opened: string[] = [];
  guardNavigation(contents as never, (url) => opened.push(url));
  assert.deepEqual(contents.openHandler!({ url: "https://example.com/form", postBody: { data: [] } }), { action: "deny" });
  assert.deepEqual(opened, []);
});
