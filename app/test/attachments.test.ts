// T464: files given to the assistant in the chat, before the DOM: the pending list and the message the assistant gets.
import { test } from "node:test";
import assert from "node:assert/strict";
import { messageWithFiles, PendingFiles } from "../src/renderer/attachments.ts";
import type { Attachment } from "../src/shared/types.ts";

const a: Attachment = { path: "/Users/me/a.png", name: "a.png", kind: "image", thumbnail: "data:image/png;base64,AA" };
const b: Attachment = { path: "/Users/me/Work Files/b.txt", name: "b.txt", kind: "file" };
const folder: Attachment = { path: "/Users/me/shots", name: "shots", kind: "folder" };

// D2: one line per file after the text, the absolute path unquoted, spaces and all.
test("the message is the text, then a line per file", () => {
  assert.equal(messageWithFiles("look", [a, b]), "look\n\nAttached: /Users/me/a.png\nAttached: /Users/me/Work Files/b.txt");
});

test("files with no text are sent as their lines alone", () => assert.equal(messageWithFiles("", [a]), "Attached: /Users/me/a.png"));

test("text with no files is sent as it is", () => assert.equal(messageWithFiles("hi", []), "hi"));

// D5: a folder goes in the message like a file.
test("a folder's path goes in the message like a file's", () => {
  assert.equal(messageWithFiles("", [folder]), "Attached: /Users/me/shots");
});

test("files are pending in the order given, once each, until removed or sent", () => {
  const pending = new PendingFiles();
  pending.add([a, b]);
  pending.add([a]);
  assert.deepEqual(pending.files, [a, b]);
  pending.remove(a.path);
  assert.deepEqual(pending.files, [b]);
  pending.clear();
  assert.deepEqual(pending.files, []);
});
