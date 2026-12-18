// T441 scenario 2.2: while the main view is open the app looks every 30 s and starts the runner's server again.
import { test } from "node:test";
import assert from "node:assert/strict";
import { keepRunnerServer } from "../src/main/runner-server.ts";

const failing = (stderr: string) => Object.assign(new Error("Command failed: bin/hw runner start"), { stderr: `${stderr}\n`, code: 1 });

/** A fake clock: `look()` is the next 30 s look. */
function clock() {
  let look: () => Promise<void> = async () => assert.fail("no look was armed");
  return { every: (next: () => Promise<void>) => void (look = next), look: () => look() };
}

test("a server that stopped is started again at the next look", async () => {
  const time = clock();
  let starts = 0;
  keepRunnerServer(
    async () => void starts++,
    () => assert.fail("nothing failed"),
    time.every,
  );
  assert.equal(starts, 0, "the main view started it; the first look waits its 30 s");
  await time.look();
  await time.look();
  assert.equal(starts, 2);
});

test("a start that keeps failing is said once", async () => {
  const time = clock();
  const said: string[] = [];
  let fails = true;
  keepRunnerServer(
    async () => {
      if (fails) throw failing("hw: the runner's server did not come up: no socket");
    },
    (problem) => said.push(problem),
    time.every,
  );
  await time.look();
  await time.look();
  await time.look();
  assert.deepEqual(said, ["bin/hw runner start failed: hw: the runner's server did not come up: no socket"]);
  fails = false;
  await time.look();
  fails = true;
  await time.look();
  assert.equal(said.length, 2, "a new failure after a start that worked is said again");
});

test("a look is skipped while the last one still runs", async () => {
  const time = clock();
  let starts = 0;
  let finish = () => {};
  keepRunnerServer(
    () => {
      starts++;
      return new Promise<void>((resolve) => (finish = resolve));
    },
    () => {},
    time.every,
  );
  const first = time.look();
  await time.look();
  assert.equal(starts, 1);
  finish();
  await first;
});
