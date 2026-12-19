// Runs the app's OpenCode driver against a real `opencode serve` that <serve command> opens in a scratch home, and
// prints every event the window gets as a JSON line. After the opening turn another process (curl) posts a wake; after
// the wake's turn the app asks for a file to be written and answers the permission request with Allow; ends at the
// model line after that turn.
// Usage: node --experimental-strip-types opencode-coordinator.ts <scratch home> <serve command>
import { spawn as spawnProcess } from "node:child_process";
import { Coordinator } from "../../src/main/coordinator/coordinator.ts";
import { OpenCodeDriver } from "../../src/main/coordinator/opencode.ts";

const [home, serve] = process.argv.slice(2);
let opened: Record<"url" | "password" | "session", string> | null = null;
let ends = 0;
const driver = new OpenCodeDriver({
  home,
  spawn: (_command, _args, options) => {
    const child = spawnProcess(serve, [], options);
    child.stdout!.on("data", (chunk: Buffer) => {
      const line = chunk
        .toString()
        .split("\n")
        .find((l) => l.startsWith("{"));
      if (line) opened = JSON.parse(line);
    });
    return child;
  },
});
const coordinator = new Coordinator(driver, (event) => {
  console.log(JSON.stringify(event));
  if (event.type === "permission") void coordinator.answerPermission(event.request.id, true);
  if (event.type === "model" && ends === 3) void finish(); // read again after the last turn's idle
  if (event.type !== "state" || event.state !== "idle") return;
  ends++;
  if (ends === 1) {
    const { url, password, session } = opened!;
    spawnProcess(
      "curl",
      [
        "-s",
        "-u",
        `opencode:${password}`,
        "-H",
        "content-type: application/json",
        "-d",
        JSON.stringify({ text: "Watcher events for Herdwright. S9 finished. Reply with the single word WOKEN-BY-S9." }),
        `${url}/api/session/${session}/prompt`,
      ],
      { stdio: "ignore" },
    );
  } else if (ends === 2) {
    void coordinator.send("Write the single word HELLO to a new file named hello.txt with your edit or write tool, then reply DONE.");
  }
});
const timer = setTimeout(() => void finish(), 240_000);

async function finish() {
  clearTimeout(timer);
  await coordinator.stop();
  process.exit(0);
}

await coordinator.start();
