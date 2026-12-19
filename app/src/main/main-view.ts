// Opening the main view: the assistant's name, the coordinator's runtime and the size its conversation is compacted
// at (T448) come from bin/hw, which also starts the runner's server (T441). A failure of any is shown in the window in
// the command's own words, never dropped (review S1556).
import type { Runtime } from "./coordinator/coordinator.ts";
import type { CoordinatorEvent } from "../shared/types.ts";

type Hw = (...args: string[]) => Promise<string>;

/** `ready`: the assistant finished its first answer or asked a permission (Q1267), so the window opens on the conversation, not the start screen (T436). */
export type MainView = { view: "main"; assistant: string; problem: string | null; stopped: boolean; ready: boolean };

/** How far the coordinator's start got: what a window that opens, reloads or tries again is told. */
type Started = { begin(runtime: Runtime, compactAt: number): Promise<void>; ready: boolean; ended: boolean; problem: string | null };

const DEFAULT_NAME = "Herdwright"; // what `bin/hw name` prints when none is set
const NO_RUNNER = 3; // `bin/hw runner start`'s exit when herdr is not installed: setup's Tools step installs it (T441 D2)

export function failure(command: string, error: unknown): string {
  const said = (error as { stderr?: string }).stderr?.trim();
  return `bin/hw ${command} failed: ${said || (error as Error).message}`;
}

/** The main view to show, with any failure in it: the window listens only once it has the view (review S1560).
 * Without herdr it is the setup view instead, and no coordinator starts. */
export async function openMainView(hw: Hw, start: Started): Promise<MainView | { view: "setup" }> {
  const [asked, runner] = await Promise.all([
    ask(hw),
    hw("runner", "start").then(
      () => null,
      (error: unknown) => error,
    ),
  ]);
  if ((runner as { code?: unknown } | null)?.code === NO_RUNNER) return { view: "setup" };
  return mainView(asked, start, runner ? failure("runner start", runner) : null);
}

const ask = (hw: Hw) => Promise.allSettled([hw("name"), hw("runtime"), hw("compaction-level")]);

function mainView([name, runtime, level]: Awaited<ReturnType<typeof ask>>, start: Started, runnerProblem: string | null): MainView {
  // without the size the coordinator still starts: its conversation is then never compacted by the app
  if (runtime.status === "fulfilled") void start.begin(runtime.value as Runtime, level.status === "fulfilled" ? Number(level.value) || 0 : 0);
  const problems = [
    name.status === "rejected" ? failure("name", name.reason) : null,
    runtime.status === "rejected" ? failure("runtime", runtime.reason) : null,
    level.status === "rejected" && runtime.status === "fulfilled" ? failure("compaction-level", level.reason) : null, // it matters only to a coordinator that starts
    runnerProblem,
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
  private readonly make: (runtime: Runtime, tell: (event: CoordinatorEvent) => void, compactAt: number) => C;
  private readonly tell: (event: CoordinatorEvent) => void;

  constructor(make: (runtime: Runtime, tell: (event: CoordinatorEvent) => void, compactAt: number) => C, tell: (event: CoordinatorEvent) => void) {
    this.make = make;
    this.tell = tell;
  }

  async begin(runtime: Runtime, compactAt: number): Promise<void> {
    if (this.coordinator) return; // the window reloaded, or one is already starting: the coordinator runs on
    const coordinator: C = this.make(
      runtime,
      (event) => {
        if (this.coordinator === coordinator) this.heard(event); // a replaced one is no longer heard
      },
      compactAt,
    );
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
    return mainView(await ask(hw), this, null); // the runner's server is kept by its own look (runner-server.ts)
  }

  private heard(event: CoordinatorEvent): void {
    if ((event.type === "state" && event.state === "idle") || event.type === "permission") this.ready = true;
    if (event.type === "state" && event.state === "ended") this.ended = true;
    if (event.type === "notice") this.problem = event.text;
    this.tell(event);
  }
}
