// T505: what a teammate's face is, without the DOM: her own picture, else the friendly face her number draws, else the letter
// on her colour (what every teammate had before). One function decides, and the window draws what it says.
import { test } from "node:test";
import assert from "node:assert/strict";
import { faceLook } from "../src/renderer/face-look.ts";

test("test_no_number_and_no_picture_is_the_letter", () => {
  assert.deepEqual(faceLook({ name: "iris", colour: "violet" }), { kind: "letter", letter: "I", colour: "violet" });
  assert.deepEqual(faceLook({ name: "Maya", colour: null, face: null, face_image: null }), { kind: "letter", letter: "M", colour: null });
});

test("a number draws a face: the same number the same face, and sixty-four numbers sixty-four faces", () => {
  const look = (n: number) => faceLook({ name: "Kai", colour: "#2f9e8f", face: n });
  assert.deepEqual(look(17), look(17));
  assert.equal(look(17).kind, "drawing");
  const keys = new Set(Array.from({ length: 64 }, (_, n) => JSON.stringify(look(n))));
  assert.equal(keys.size, 64);
  assert.equal(JSON.stringify(look(3)), JSON.stringify(look(3 + 64))); // shortcut: 64 looks, numbers repeat after that
});

test("the six faces the dialog offers at once are six different faces, from any start", () => {
  for (const start of [0, 6, 40, 62, 120]) {
    const six = Array.from({ length: 6 }, (_, i) => JSON.stringify(faceLook({ name: "Kai", colour: "red", face: start + i })));
    assert.equal(new Set(six).size, 6, `from ${start}`);
  }
});

test("her own picture wins over her number, and a face is drawn on her colour", () => {
  const look = faceLook({ name: "Kai", colour: "#2f9e8f", face: 5, face_image: "data:image/png;base64,QQ==" });
  assert.deepEqual(look, { kind: "picture", url: "data:image/png;base64,QQ==" });
  const drawn = faceLook({ name: "Kai", colour: "#2f9e8f", face: 5 });
  assert.equal(drawn.kind === "drawing" && drawn.colour, "#2f9e8f");
});
