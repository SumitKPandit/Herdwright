// Runs the app's coordinator on the real `claude` in a scratch home with a small compaction size and prints every event
// the window gets as a JSON line. After the opening turn it asks for big.txt to be read, which takes the conversation
// past the size; the coordinator then compacts by itself. Ends at the model line after the compaction's turn, or after 240 s.
// Usage: node --experimental-strip-types claude-compaction.ts <scratch home> <compact at, in tokens>
import { Coordinator } from "../../src/main/coordinator/coordinator.ts";
import { ClaudeCodeDriver } from "../../src/main/coordinator/claude-code.ts";

const [home, compactAt] = process.argv.slice(2);
let ends = 0;
const coordinator = new Coordinator(
  new ClaudeCodeDriver({ home }),
  (event) => {
    console.log(JSON.stringify(event));
    if (event.type === "permission") void coordinator.answerPermission(event.request.id, true);
    if (event.type === "model" && ends === 3) void finish(); // told after the compaction's idle
    if (event.type !== "state" || event.state !== "idle") return;
    ends++;
    if (ends === 1) void coordinator.send("Read the whole file big.txt with your Read tool, then reply with the single word READ.");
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
