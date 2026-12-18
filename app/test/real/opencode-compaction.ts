// Runs the app's coordinator against a real `opencode serve` that <serve command> opens in a scratch home, with a small
// compaction size, and prints every event the window gets as a JSON line. After the opening turn it asks for big.txt
// to be read, which takes the conversation past the size; the coordinator then compacts by itself, and one more
// message shows what the conversation holds after. Ends at the model line after that turn, or after 240 s.
// Usage: node --experimental-strip-types opencode-compaction.ts <scratch home> <serve command> <compact at, in tokens>
import { spawn as spawnProcess } from "node:child_process";
import { Coordinator } from "../../src/main/coordinator/coordinator.ts";
import { OpenCodeDriver } from "../../src/main/coordinator/opencode.ts";

const [home, serve, compactAt] = process.argv.slice(2);
let ends = 0;
const driver = new OpenCodeDriver({ home, spawn: (_command, _args, options) => spawnProcess(serve, [], options) });
const coordinator = new Coordinator(
  driver,
  (event) => {
    console.log(JSON.stringify(event));
    if (event.type === "permission") void coordinator.answerPermission(event.request.id, true);
    if (event.type === "model" && ends === 4) void finish(); // read again after the last turn's idle
    if (event.type !== "state" || event.state !== "idle") return;
    ends++;
    if (ends === 1) void coordinator.send("Read the whole file big.txt with your read tool, then reply with the single word READ.");
    if (ends === 3) void coordinator.send("Reply with the single word AFTER."); // the compaction's turn has ended
  },
  Number(compactAt),
);
const timer = setTimeout(() => void finish(), 240_000);

async function finish() {
  clearTimeout(timer);
  await coordinator.stop();
  process.exit(0);
}

await coordinator.start();
