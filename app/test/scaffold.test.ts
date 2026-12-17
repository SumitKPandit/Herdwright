import { test } from "node:test";
import assert from "node:assert/strict";

test("the app's tests run under node:test", () => {
  assert.equal(1 + 1, 2);
});

test("the preload gives the window every call of its Api type", async () => {
  const { readFile } = await import("node:fs/promises");
  const api = await readFile(new URL("../src/renderer/api.ts", import.meta.url), "utf8");
  const preload = await readFile(new URL("../src/preload/preload.cts", import.meta.url), "utf8");
  const type = api.slice(api.indexOf("export type Api = {"), api.indexOf("\n};", api.indexOf("export type Api = {")));
  const calls = [...type.matchAll(/^\s+(\w+)\(/gm)].map((m) => m[1]);
  assert.ok(calls.length > 5);
  for (const call of calls) assert.match(preload, new RegExp(`^\\s+${call}: `, "m"), call);
});
