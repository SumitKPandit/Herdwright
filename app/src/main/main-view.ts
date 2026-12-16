// Opening the main view: the assistant's name and the coordinator's runtime come from bin/hw. A failure of either is
// shown in the window in the command's own words, never dropped (review S1556).
import type { Runtime } from "./coordinator/coordinator.ts";
import type { CoordinatorEvent } from "../shared/types.ts";

type Hw = (command: string) => Promise<string>;

/** `ready`: the assistant finished its first answer or asked a permission (Q1267), so the window opens on the conversation, not the start screen (T436). */
export type MainView = { view: "main"; assistant: string; problem: string | null; stopped: boolean; ready: boolean };

/** How far the coordinator's start got: what a window that opens, reloads or tries again is told. */
type Started = { begin(runtime: Runtime): Promise<void>; ready: boolean; ended: boolean; problem: string | null };

const DEFAULT_NAME = "Herdwright"; // what `bin/hw name` prints when none is set

function failure(command: string, error: unknown): string {
  const said = (error as { stderr?: string }).stderr?.trim();
  return `bin/hw ${command} failed: ${said || (error as Error).message}`;
}

/** The main view to show, with any failure in it: the window listens only once it has the view (review S1560). */
export async function openMainView(hw: Hw, start: Started): Promise<MainView> {
  const [name, runtime] = await Promise.allSettled([hw("name"), hw("runtime")]);
  if (runtime.status === "fulfilled") void start.begin(runtime.value as Runtime);
  const problems = [
    name.status === "rejected" ? failure("name", name.reason) : null,
    runtime.status === "rejected" ? failure("runtime", runtime.reason) : null,
    start.ended ? start.problem : null,
  ].filter((problem) => problem !== null);
  return {
    view: "main",
    assistant: name.status === "fulfilled" ? name.value : DEFAULT_NAME,
    problem: problems.length ? problems.join("\n") : null,
    stopped: runtime.status === "rejected" || start.ended,
    ready: start.ready,
  };
}

/** The one coordinator the app runs. It outlives a window reload, and only one that ended is replaced (T436). */
export class CoordinatorStart<C extends { start(): Promise<void> }> implements Started {
  coordinator: C | null = null;
  ready = false; // it finished its first answer, or asked a permission
  ended = false;
  problem: string | null = null; // its last notice: why it ended
  private readonly make: (runtime: Runtime, tell: (event: CoordinatorEvent) => void) => C;
  private readonly tell: (event: CoordinatorEvent) => void;

  constructor(make: (runtime: Runtime, tell: (event: CoordinatorEvent) => void) => C, tell: (event: CoordinatorEvent) => void) {
    this.make = make;
    this.tell = tell;
  }

  async begin(runtime: Runtime): Promise<void> {
    if (this.coordinator) return; // the window reloaded, or one is already starting: the coordinator runs on
    const coordinator: C = this.make(runtime, (event) => {
      if (this.coordinator === coordinator) this.heard(event); // a replaced one is no longer heard
    });
    this.coordinator = coordinator;
    await coordinator.start();
  }

  /** Try again: an ended coordinator is dropped and a new one starts on the runtime `bin/hw runtime` names now. */
  async again(hw: Hw): Promise<MainView> {
    if (this.ended) {
      this.coordinator = null;
      this.ended = false;
      this.problem = null;
    }
    return openMainView(hw, this);
  }

  private heard(event: CoordinatorEvent): void {
    if ((event.type === "state" && event.state === "idle") || event.type === "permission") this.ready = true;
    if (event.type === "state" && event.state === "ended") this.ended = true;
    if (event.type === "notice") this.problem = event.text;
    this.tell(event);
  }
}
