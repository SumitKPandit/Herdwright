// Runs the app's Claude Code driver on the real `claude` in a scratch home for one turn and prints two JSON lines: the
// tools the session has (its `system init`) and the context it holds after the turn. With `plain` the driver's
// disallowedTools are left out, to compare with.
// Usage: node --experimental-strip-types claude-tools.ts <scratch home> [plain]
import { query } from "@anthropic-ai/claude-agent-sdk";
import { Coordinator } from "../../src/main/coordinator/coordinator.ts";
import { ClaudeCodeDriver, type Query } from "../../src/main/coordinator/claude-code.ts";

const [home, mode] = process.argv.slice(2);

/** The SDK's query, with what it says of its tools and its context printed on the way through. */
const listening: Query = (params) => {
  if (mode === "plain") delete params.options?.disallowedTools;
  const messages = query(params);
  const heard = async function* () {
    for await (const message of messages) {
      if (message.type === "system" && message.subtype === "init") console.log(JSON.stringify({ type: "tools", tools: message.tools }));
      yield message;
    }
  };
  return new Proxy(messages, {
    get(target, key) {
      if (key === Symbol.asyncIterator) return heard;
      if (key === "getContextUsage") {
        return async (...args: Parameters<typeof target.getContextUsage>) => {
          const usage = await target.getContextUsage(...args);
          console.log(JSON.stringify({ type: "context", tokens: usage.totalTokens }));
          return usage;
        };
      }
      const value = Reflect.get(target, key);
      return typeof value === "function" ? value.bind(target) : value;
    },
  });
};

const coordinator = new Coordinator(new ClaudeCodeDriver({ home, query: listening }), (event) => {
  if (event.type === "model") void finish(); // told after the turn's end, once the context was asked
});
const timer = setTimeout(() => void finish(), 120_000);

async function finish() {
  clearTimeout(timer);
  await coordinator.stop();
  process.exit(0);
}

await coordinator.start();
