// The board server `bin/hw start` runs on this machine: the app reads what needs the user, the running workers and a
// worker's screen from it (read only, decision Q7).
import { readFileSync } from "node:fs";
import { join } from "node:path";

const DEFAULT_PORT = 8378; // bin/lib/hw/board.py: BOARD_PORT

/** The board's address: the port its server recorded, else `board_port` in the profile's settings, else the default. */
export function boardUrl(profile: string): string {
  const read = (path: string) => {
    try {
      return JSON.parse(readFileSync(join(profile, path), "utf8")) as { port?: unknown; board_port?: unknown };
    } catch {
      return {};
    }
  };
  const port = read(".cache/board.json").port ?? read("config/settings.json").board_port ?? DEFAULT_PORT;
  return `http://127.0.0.1:${port}`;
}

export async function boardGet(profile: string, path: string): Promise<{ ok: true; body: string } | { ok: false; problem: string }> {
  try {
    const response = await fetch(`${boardUrl(profile)}${path}`, { signal: AbortSignal.timeout(5000) });
    if (!response.ok) return { ok: false, problem: `the board answered ${response.status}` };
    const body = await response.text();
    if (path.endsWith(".json") && !parses(body)) return { ok: false, problem: "the board's answer is not JSON" };
    return { ok: true, body };
  } catch (error) {
    return { ok: false, problem: `the board is not answering (${(error as Error).message})` };
  }
}

function parses(body: string): boolean {
  try {
    JSON.parse(body);
    return true;
  } catch {
    return false;
  }
}
