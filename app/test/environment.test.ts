// Addendum 1, F2: the app drops the Herdwright and Claude Code session variables of whatever launched it.
import { test } from "node:test";
import assert from "node:assert/strict";
import { dropLauncherSession } from "../src/main/environment.ts";

test("the launcher's session variables are dropped and the rest kept", () => {
  const env: Record<string, string | undefined> = {
    HW_PROFILE_DIR: "/real/profile",
    HW_HAT: "build",
    HW_SESSION: "S1",
    HERDR_PANE_ID: "w1:p1",
    CLAUDE_CODE_ENTRYPOINT: "cli",
    CLAUDECODE: "1",
    PATH: "/usr/bin",
    HOME: "/Users/someone",
    SHELL: "/bin/zsh",
  };
  dropLauncherSession(env);
  assert.deepEqual(env, { PATH: "/usr/bin", HOME: "/Users/someone", SHELL: "/bin/zsh" });
});
