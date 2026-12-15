// Opening the main view: the assistant's name and the coordinator's runtime come from bin/hw. A failure of either is
// shown in the window in the command's own words, never dropped (review S1556).
import type { Runtime } from "./coordinator/coordinator.ts";

type Hw = (command: string) => Promise<string>;

export type MainView = { view: "main"; assistant: string; problem: string | null; stopped: boolean };

const DEFAULT_NAME = "Herdwright"; // what `bin/hw name` prints when none is set

function failure(command: string, error: unknown): string {
  const said = (error as { stderr?: string }).stderr?.trim();
  return `bin/hw ${command} failed: ${said || (error as Error).message}`;
}

/** The main view to show, with any failure in it: the window listens only once it has the view (review S1560). */
export async function openMainView(hw: Hw, start: (runtime: Runtime) => Promise<void>): Promise<MainView> {
  const [name, runtime] = await Promise.allSettled([hw("name"), hw("runtime")]);
  if (runtime.status === "fulfilled") void start(runtime.value as Runtime);
  const problems = [
    name.status === "rejected" ? failure("name", name.reason) : null,
    runtime.status === "rejected" ? failure("runtime", runtime.reason) : null,
  ].filter((problem) => problem !== null);
  return {
    view: "main",
    assistant: name.status === "fulfilled" ? name.value : DEFAULT_NAME,
    problem: problems.length ? problems.join("\n") : null,
    stopped: runtime.status === "rejected",
  };
}
