// An app opened from Finder gets launchd's short PATH, without herdr, claude, opencode or Homebrew. Take the user's
// login shell's PATH once, as a terminal would have it. When the shell fails or takes too long (a busy machine), add
// the folders those tools install to, so the coordinator still finds them.
import { execFileSync } from "node:child_process";

type Env = Record<string, string | undefined>;

export function useLoginShellPath(env: Env = process.env, ask: (shell: string) => string = askLoginShell): void {
  env.PATH = loginShellPath(env, ask) || [env.PATH, `${env.HOME}/.local/bin`, "/opt/homebrew/bin", "/usr/local/bin"].join(":");
}

function loginShellPath(env: Env, ask: (shell: string) => string): string {
  try {
    return ask(env.SHELL || "/bin/zsh").trim();
  } catch {
    return "";
  }
}

function askLoginShell(shell: string): string {
  return execFileSync(shell, ["-ilc", "printf %s \"$PATH\""], { encoding: "utf8", timeout: 10_000 });
}
