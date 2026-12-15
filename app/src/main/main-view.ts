// Opening the main view: the assistant's name and the coordinator's runtime come from bin/hw. A failure of either is
// shown in the window in the command's own words, never dropped (review S1556).
import type { Runtime } from "./coordinator/coordinator.ts";
import type { CoordinatorEvent } from "../shared/types.ts";

type Hw = (command: string) => Promise<string>;

export type MainView = { view: "main"; assistant: string; problem: string | null };

const DEFAULT_NAME = "Herdwright"; // what `bin/hw name` prints when none is set

function failure(command: string, error: unknown): string {
  const said = (error as { stderr?: string }).stderr?.trim();
  return `bin/hw ${command} failed: ${said || (error as Error).message}`;
}

/** The main view to show; starts the coordinator in the background, once the runtime is known. */
export async function openMainView(hw: Hw, start: (runtime: Runtime) => Promise<void>, tell: (event: CoordinatorEvent) => void): Promise<MainView> {
  hw("runtime").then((runtime) => start(runtime as Runtime), (error) => {
    tell({ type: "notice", text: failure("runtime", error), takeOver: false });
    tell({ type: "state", state: "ended" });
  });
  try {
    return { view: "main", assistant: await hw("name"), problem: null };
  } catch (error) {
    return { view: "main", assistant: DEFAULT_NAME, problem: failure("name", error) };
  }
}
