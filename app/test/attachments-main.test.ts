// T464: the main process's side of files given in the chat: what a path is, a pasted image saved (D1), old ones removed.
import { test } from "node:test";
import assert from "node:assert/strict";
import { mkdirSync, mkdtempSync, readdirSync, readFileSync, utimesSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { describeFile, removeOldPastes, savePastedImage } from "../src/main/attachments.ts";

const thumbnail = async (path: string) => `thumb:${path}`;
const folder = () => mkdtempSync(join(tmpdir(), "attach-"));

test("a path is described as an image with a thumbnail, a file, or a folder", async () => {
  const dir = folder();
  writeFileSync(join(dir, "Shot 1.PNG"), "x");
  writeFileSync(join(dir, "b.txt"), "x");
  mkdirSync(join(dir, "sub"));
  assert.deepEqual(await describeFile(join(dir, "Shot 1.PNG"), thumbnail), {
    path: join(dir, "Shot 1.PNG"),
    name: "Shot 1.PNG",
    kind: "image",
    thumbnail: `thumb:${join(dir, "Shot 1.PNG")}`,
  });
  assert.deepEqual(await describeFile(join(dir, "b.txt"), thumbnail), { path: join(dir, "b.txt"), name: "b.txt", kind: "file" });
  assert.deepEqual(await describeFile(join(dir, "sub"), thumbnail), { path: join(dir, "sub"), name: "sub", kind: "folder" });
});

// D6: a file gone by the time it is described is still a file; the assistant says it cannot read it.
test("a missing file is described as a file, with no error", async () => {
  assert.deepEqual(await describeFile("/no/such/gone.txt", thumbnail), { path: "/no/such/gone.txt", name: "gone.txt", kind: "file" });
});

test("an image whose thumbnail fails is still an image, without one", async () => {
  const dir = folder();
  writeFileSync(join(dir, "a.png"), "x");
  assert.deepEqual(
    await describeFile(join(dir, "a.png"), async () => {
      throw new Error("bad");
    }),
    { path: join(dir, "a.png"), name: "a.png", kind: "image" },
  );
});

// D1: a pasted image is a PNG in the profile's .cache/attachments/.
test("a pasted image is saved as a PNG in the folder, made if missing", () => {
  const dir = join(folder(), "attachments");
  const path = savePastedImage(new Uint8Array([1, 2, 3]), dir, new Date("2026-12-17T10:20:30.456Z"));
  assert.equal(path, join(dir, "pasted-2026-12-17-102030-456.png"));
  assert.deepEqual([...readFileSync(path)], [1, 2, 3]);
});

// D1: files older than 7 days are removed at app start.
test("pastes older than 7 days are removed; newer ones stay; a missing folder is no error", () => {
  const dir = folder();
  const now = new Date("2026-12-17T12:00:00Z");
  for (const [name, days] of [
    ["old.png", 8],
    ["new.png", 6],
  ] as const) {
    writeFileSync(join(dir, name), "x");
    const when = new Date(now.getTime() - days * 86_400_000);
    utimesSync(join(dir, name), when, when);
  }
  removeOldPastes(dir, now);
  assert.deepEqual(readdirSync(dir), ["new.png"]);
  removeOldPastes(join(dir, "none"), now);
});
