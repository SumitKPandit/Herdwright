// T464: the main process's side of files given in the chat: what a path is (with a thumbnail for an image), a pasted
// image saved as a file the assistant can read (D1), and old pastes removed.
import { mkdirSync, readdirSync, rmSync, statSync, writeFileSync } from "node:fs";
import { basename, extname, join } from "node:path";
import type { Attachment } from "../shared/types.ts";

const IMAGES = new Set([".png", ".jpg", ".jpeg", ".gif", ".webp", ".heic", ".bmp", ".tif", ".tiff"]);
const KEEP_DAYS = 7; // D1

/** A path as the chat shows it. A path gone or unreadable is a file: it is sent anyway (D6). */
export async function describeFile(path: string, thumbnail: (path: string) => Promise<string>): Promise<Attachment> {
  const name = basename(path);
  let folder = false;
  try {
    folder = statSync(path).isDirectory();
  } catch {
    return { path, name, kind: "file" };
  }
  if (folder) return { path, name, kind: "folder" };
  if (!IMAGES.has(extname(path).toLowerCase())) return { path, name, kind: "file" };
  try {
    return { path, name, kind: "image", thumbnail: await thumbnail(path) };
  } catch {
    return { path, name, kind: "image" };
  }
}

/** Writes a pasted image to `folder` as a PNG named by the time; its path. */
export function savePastedImage(bytes: Uint8Array, folder: string, now = new Date()): string {
  mkdirSync(folder, { recursive: true });
  const stamp = now.toISOString().replace("T", "-").replace(/:/g, "").replace(".", "-").slice(0, -1);
  const path = join(folder, `pasted-${stamp}.png`);
  writeFileSync(path, bytes);
  return path;
}

/** Removes pastes older than seven days (D1); run at app start. */
export function removeOldPastes(folder: string, now = new Date()): void {
  let names: string[];
  try {
    names = readdirSync(folder);
  } catch {
    return; // nothing pasted yet
  }
  const before = now.getTime() - KEEP_DAYS * 86_400_000;
  for (const name of names) {
    const path = join(folder, name);
    if (statSync(path).mtimeMs < before) rmSync(path, { force: true });
  }
}
