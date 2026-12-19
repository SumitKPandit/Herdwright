// Runs the app's coordinator module on the real `claude` in a scratch home and prints every event it gives the window
// as a JSON line. Ends at the model line after the first turn, or with `wake` after the second (a turn nobody typed),
// or after 120 s.
// Usage: node --experimental-strip-types claude-coordinator.ts <scratch home> [wake]
import { Coordinator } from "../../src/main/coordinator/coordinator.ts";
import { ClaudeCodeDriver } from "../../src/main/coordinator/claude-code.ts";

const [home, mode] = process.argv.slice(2);
let ends = 0;
const coordinator = new Coordinator(new ClaudeCodeDriver({ home }), (event) => {
  console.log(JSON.stringify(event));
  if (event.type === "state" && event.state === "idle") ends++;
  if (event.type === "model" && ends === (mode === "wake" ? 2 : 1)) void finish(); // told after the turn's idle
});
const timer = setTimeout(() => void finish(), 120_000);

async function finish() {
  clearTimeout(timer);
  await coordinator.stop();
  process.exit(0);
}

await coordinator.start();
