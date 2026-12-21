// T505: the main process prepares the user's own picture (256 x 256 PNG, in a temporary file) and gives the window the pictures
// `bin/hw` keeps as data URLs. Electron's image and the disk are replaced by fakes that record what they were asked.
import { test } from "node:test";
import assert from "node:assert/strict";
import { addFaceImages, MAX_PICKED_BYTES, Pictures, type Picture, type PictureDeps } from "../src/main/face-image.ts";

/** A fake picture of `width` x `height`: it records the crop and resize asked of it and gives bytes of that size. */
function fakePicture(width: number, height: number, log: string[] = []): Picture {
  const make = (w: number, h: number): Picture => ({
    isEmpty: () => w === 0,
    getSize: () => ({ width: w, height: h }),
    crop: (area) => (log.push(`crop ${area.x},${area.y} ${area.width}x${area.height}`), make(area.width, area.height)),
    resize: (size) => (log.push(`resize ${size.width}x${size.height}`), make(size.width, size.height)),
    toPNG: () => Uint8Array.from([137, 80, 78, 71, w & 255, h & 255]),
  });
  return make(width, height);
}
function setup(image: Picture | Error, bytes = 1000) {
  const written: Uint8Array[] = [];
  const removed: string[] = [];
  const deps: PictureDeps = {
    size: () => bytes,
    load: () => {
      if (image instanceof Error) throw image;
      return image;
    },
    write: (data) => (written.push(data), `/tmp/herdwright-face-${written.length}/face.png`),
    remove: (path) => void removed.push(path),
  };
  return { pictures: new Pictures(deps), written, removed };
}

// Story: the picture is made and refused in the main process
test("preparing a picture: a wide one is cropped to its centre square and made 256 x 256", () => {
  const log: string[] = [];
  const { pictures, written } = setup(fakePicture(600, 400, log));
  const made = pictures.prepare("/Users/someone/me.jpg");
  assert.deepEqual(log, ["crop 100,0 400x400", "resize 256x256"]);
  assert.ok("path" in made);
  assert.equal(made.path, "/tmp/herdwright-face-1/face.png");
  assert.equal(made.preview, `data:image/png;base64,${Buffer.from(written[0]).toString("base64")}`);
  assert.equal(pictures.owns(made.path), true);
  assert.equal(pictures.owns("/Users/someone/me.jpg"), false);
});

test("preparing a picture: a tall one is cropped to its centre square", () => {
  const log: string[] = [];
  setup(fakePicture(300, 500, log)).pictures.prepare("/x/tall.png");
  assert.deepEqual(log, ["crop 0,100 300x300", "resize 256x256"]);
});

test("preparing a picture: a file over 20 MB or one that cannot be read as a picture is one sentence and writes nothing", () => {
  const big = setup(fakePicture(10, 10), MAX_PICKED_BYTES + 1);
  assert.deepEqual(big.pictures.prepare("/x/huge.png"), { problem: "huge.png is over 20 MB: pick a smaller picture" });
  const empty = setup(fakePicture(0, 0));
  assert.deepEqual(empty.pictures.prepare("/x/doc.pdf"), { problem: "doc.pdf is not a picture the app can read" });
  const broken = setup(new Error("no such file"));
  assert.deepEqual(broken.pictures.prepare("/x/gone.png"), { problem: "gone.png could not be read as a picture (no such file)" });
  for (const one of [big, empty, broken]) assert.deepEqual(one.written, []);
});

test("preparing a picture: a prepared picture is removed once released, once, and never one the app did not make", () => {
  const { pictures, removed } = setup(fakePicture(300, 300));
  const made = pictures.prepare("/x/a.png");
  assert.ok("path" in made);
  pictures.release("/Users/someone/me.jpg");
  pictures.release(made.path);
  pictures.release(made.path);
  assert.deepEqual(removed, [made.path]);
  assert.equal(pictures.owns(made.path), false);
  const two = setup(fakePicture(300, 300));
  two.pictures.prepare("/x/a.png");
  two.pictures.prepare("/x/b.png");
  two.pictures.releaseAll();
  assert.equal(two.removed.length, 2);
});

test("a face_file is replaced by a face_image, read as a data URL, null when it is not a picture the app may read", () => {
  const read = (path: string) => (path.endsWith("kai/face.png") ? "data:image/png;base64,QQ==" : null);
  const listed = {
    teammates: [
      { slug: "kai", face_file: "/p/team/kai/face.png" },
      { slug: "ben", face_file: null },
      { slug: "eve", face_file: "/p/team/eve/face.png" }, // unreadable: no picture
      { slug: "mal", face_file: "/etc/passwd" }, // not named face.png: never read
    ],
    problems: [],
  };
  const out = addFaceImages(listed, read);
  assert.deepEqual(
    out.teammates.map((t) => (t as { face_image?: string | null }).face_image),
    ["data:image/png;base64,QQ==", null, null, null],
  );
  assert.ok(out.teammates.every((t) => !("face_file" in t)), "the path on disk is not passed on");
  assert.deepEqual(addFaceImages([{ speaker: "maya", face_file: "/p/team/kai/face.png" }, { speaker: "coordinator" }], read), [
    { speaker: "maya", face_image: "data:image/png;base64,QQ==" },
    { speaker: "coordinator" },
  ]);
});
