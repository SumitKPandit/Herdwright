// An app opened from Finder must find herdr, claude and Homebrew even when asking the login shell for its PATH fails.
import { test } from "node:test";
import assert from "node:assert/strict";
import { useLoginShellPath } from "../src/main/shell-path.ts";

test("the login shell's PATH replaces the app's", () => {
  const env = { PATH: "/usr/bin:/bin", HOME: "/Users/someone" };
  useLoginShellPath(env, () => "/Users/someone/.local/bin:/usr/bin");
  assert.equal(env.PATH, "/Users/someone/.local/bin:/usr/bin");
});

test("a login shell that fails or times out leaves the usual tool folders on the PATH", () => {
  const env = { PATH: "/usr/bin:/bin", HOME: "/Users/someone" };
  useLoginShellPath(env, () => {
    throw new Error("spawnSync /bin/zsh ETIMEDOUT");
  });
  assert.equal(env.PATH, "/usr/bin:/bin:/Users/someone/.local/bin:/opt/homebrew/bin:/usr/local/bin");
});

test("a login shell that prints nothing leaves the usual tool folders on the PATH", () => {
  const env = { PATH: "/usr/bin:/bin", HOME: "/Users/someone" };
  useLoginShellPath(env, () => "");
  assert.equal(env.PATH, "/usr/bin:/bin:/Users/someone/.local/bin:/opt/homebrew/bin:/usr/local/bin");
});
