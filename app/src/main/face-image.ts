// T505: the main process's side of a teammate's own picture. The window never reads a file: the user picks one in the system
// dialog, this makes a 256 x 256 PNG of it in a temporary file (the only file `bin/hw team ... --face-image` is given, and
// removed after the command), and a picture `bin/hw` keeps reaches the window as a data URL (its CSP allows no file path).
import { mkdtempSync, readFileSync, rmSync, statSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { basename, join } from "node:path";

const SIDE = 256;
export const MAX_PICKED_BYTES = 20 * 1024 * 1024; // what the app reads from the user's disk; `bin/hw` takes at most 300 KB of the PNG made here
const FACE_FILE = "face.png"; // bin/lib/hwface.py: FACE_FILE

/** What this needs of Electron's `NativeImage`, so a test can give it a fake. */
export type Picture = {
  isEmpty(): boolean;
  getSize(): { width: number; height: number };
  crop(area: { x: number; y: number; width: number; height: number }): Picture;
  resize(size: { width: number; height: number; quality?: "best" }): Picture;
  toPNG(): Uint8Array;
};
export type PictureDeps = {
  size(path: string): number; // throws when the file cannot be read
  load(path: string): Picture;
  write(bytes: Uint8Array): string; // a new temporary file, its path
  remove(path: string): void;
};
export type Prepared = { path: string; preview: string } | { problem: string };

export const realDeps = (load: (path: string) => Picture): PictureDeps => ({
  size: (path) => statSync(path).size,
  load,
  write: (bytes) => {
    const path = join(mkdtempSync(join(tmpdir(), "herdwright-face-")), FACE_FILE);
    writeFileSync(path, bytes);
    return path;
  },
  remove: (path) => rmSync(join(path, ".."), { recursive: true, force: true }),
});

/** The pictures this app prepared and has not yet handed to a command: the only paths a team change may name. */
export class Pictures {
  private made = new Set<string>();
  private readonly deps: PictureDeps;

  constructor(deps: PictureDeps) {
    this.deps = deps;
  }

  /** The picture at `path` made a centred 256 x 256 PNG in a temporary file; or one sentence of why not. */
  prepare(path: string): Prepared {
    try {
      if (this.deps.size(path) > MAX_PICKED_BYTES) return { problem: `${basename(path)} is over 20 MB: pick a smaller picture` };
      const image = this.deps.load(path);
      const { width, height } = image.isEmpty() ? { width: 0, height: 0 } : image.getSize();
      if (!width || !height) return { problem: `${basename(path)} is not a picture the app can read` };
      const side = Math.min(width, height);
      const png = image
        .crop({ x: Math.floor((width - side) / 2), y: Math.floor((height - side) / 2), width: side, height: side })
        .resize({ width: SIDE, height: SIDE, quality: "best" })
        .toPNG();
      const prepared = this.deps.write(png);
      this.made.add(prepared);
      return { path: prepared, preview: dataUrl(png) };
    } catch (error) {
      return { problem: `${basename(path)} could not be read as a picture (${(error as Error).message})` };
    }
  }

  owns(path: string): boolean {
    return this.made.has(path);
  }

  /** Removes a prepared picture (once its command has run, or the dialog was left). */
  release(path: string): void {
    if (this.made.delete(path)) this.deps.remove(path);
  }

  releaseAll(): void {
    for (const path of [...this.made]) this.release(path);
  }
}

const dataUrl = (png: Uint8Array) => `data:image/png;base64,${Buffer.from(png).toString("base64")}`;

/** `value` with `face_image` (a data URL, or null) in place of every `face_file` in it: what `bin/hw` prints as a path the window
 * cannot load. Only a file named face.png is read; one that cannot be read is no picture. */
export function addFaceImages<T>(value: T, read: (path: string) => string | null = readFaceImage): T {
  if (Array.isArray(value)) return value.map((item) => addFaceImages(item, read)) as T;
  if (typeof value !== "object" || value === null) return value;
  const entries = Object.entries(value).map(([key, inner]) => [key, addFaceImages(inner, read)]);
  const out = Object.fromEntries(entries);
  if ("face_file" in out) {
    out.face_image = typeof out.face_file === "string" && basename(out.face_file) === FACE_FILE ? read(out.face_file) : null;
    delete out.face_file; // a path on disk the window never needs
  }
  return out as T;
}

const FACE_PAGES = /^\/(workers\.json|chat\.json|chat\/T\d+\.json)$/; // the board's answers that name teammates (bin/lib/hw/board.py)

/** A board answer for `path` with each teammate's picture added when the page names teammates; any other answer as it is. */
export function withFaceImages(answer: { ok: true; body: string } | { ok: false; problem: string }, path: string, read = readFaceImage) {
  if (!answer.ok || !FACE_PAGES.test(path)) return answer;
  return { ok: true as const, body: JSON.stringify(addFaceImages(JSON.parse(answer.body), read)) };
}

const cache = new Map<string, { stamp: string; url: string }>();

/** The picture at `path` as a data URL (read again only when it changed: the sidebar and chat ask every few seconds). */
export function readFaceImage(path: string): string | null {
  try {
    const { mtimeMs, size } = statSync(path);
    const stamp = `${mtimeMs}:${size}`;
    const seen = cache.get(path);
    if (seen?.stamp === stamp) return seen.url;
    const url = dataUrl(readFileSync(path));
    cache.set(path, { stamp, url });
    return url;
  } catch {
    return null;
  }
}
