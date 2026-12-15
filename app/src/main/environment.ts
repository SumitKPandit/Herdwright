// The app starts as an app opened from Finder would: without the Herdwright, herdr or Claude Code session of whatever
// launched it. A launch from a shell would otherwise pass them on to bin/hw and the coordinator, and bin/hw would use
// that session's profile instead of the folder the user chose (QA S1557, F2 and F3).
const SESSION = /^(HW_|HERDR_|CLAUDE_CODE_)|^CLAUDECODE$/;

export function dropLauncherSession(env: Record<string, string | undefined>): void {
  for (const name of Object.keys(env)) if (SESSION.test(name)) delete env[name];
}
