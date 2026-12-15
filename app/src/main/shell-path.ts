// An app opened from Finder gets launchd's short PATH, without herdr, claude, opencode or Homebrew. Take the user's
// login shell's PATH once, as a terminal would have it.
import { execFileSync } from "node:child_process";

export function useLoginShellPath(): void {
  try {
    const shell = process.env.SHELL || "/bin/zsh";
    const path = execFileSync(shell, ["-ilc", "printf %s \"$PATH\""], { encoding: "utf8", timeout: 10_000 }).trim();
    if (path) process.env.PATH = path;
  } catch {
    // keep the PATH the app has: setup's checks then name what is missing
  }
}
