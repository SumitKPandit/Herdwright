// Addendum 1, R8: a board answer that is not JSON where JSON is asked is a problem the panes show, not a throw.
import { test } from "node:test";
import assert from "node:assert/strict";
import { mkdtempSync, mkdirSync, writeFileSync } from "node:fs";
import { createServer } from "node:http";
import type { AddressInfo } from "node:net";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { boardGet } from "../src/main/board.ts";

async function boardAnswering(body: string, t: { after(fn: () => unknown): void }): Promise<string> {
  const server = createServer((_req, res) => res.end(body));
  await new Promise<void>((resolve) => server.listen(0, "127.0.0.1", resolve));
  t.after(() => new Promise((resolve) => server.close(resolve)));
  const profile = mkdtempSync(join(tmpdir(), "hw-app-board-"));
  mkdirSync(join(profile, ".cache"));
  writeFileSync(join(profile, ".cache", "board.json"), JSON.stringify({ port: (server.address() as AddressInfo).port }));
  return profile;
}

test("a .json path whose body is not JSON is a problem", async (t) => {
  const profile = await boardAnswering("<html>oops</html>", t);
  const answer = await boardGet(profile, "/board.json");
  assert.equal(answer.ok, false);
  assert.match((answer as { problem: string }).problem, /not JSON/);
});

test("a JSON body and a screen's text pass through", async (t) => {
  const profile = await boardAnswering('{"needs_input": []}', t);
  assert.deepEqual(await boardGet(profile, "/board.json"), { ok: true, body: '{"needs_input": []}' });
  const screen = await boardAnswering("plain screen text", t);
  assert.deepEqual(await boardGet(screen, "/screen/S1"), { ok: true, body: "plain screen text" });
});
