// Keeping the runner's server running while the main view is open (T441 E2): every look runs `bin/hw runner start`,
// which starts herdr's server only when none runs. A failure is said once, until a start works again.
import { failure } from "./main-view.ts";

const LOOK_SECONDS = 30;

/** `every` arms the look (setInterval in the app, a fake clock in tests). A look is skipped while the last one runs. */
export function keepRunnerServer(
  start: () => Promise<unknown>,
  say: (problem: string) => void,
  every: (look: () => Promise<void>) => void = (look) => void setInterval(look, LOOK_SECONDS * 1000),
): void {
  let looking = false;
  let said = false;
  every(async () => {
    if (looking) return;
    looking = true;
    try {
      await start();
      said = false;
    } catch (error) {
      if (!said) say(failure("runner start", error));
      said = true;
    } finally {
      looking = false;
    }
  });
}
