// The start screen without the DOM (T436): the assistant is ready once it finished its first answer, the answer to
// the app's opening message, or as soon as it asks a permission. Until then the screen says what it is doing in fixed phrases the code picks (no model
// call), says so when that takes long, and fails when the coordinator ends first.
import type { CoordinatorEvent } from "../shared/types.ts";

export const LATE_AFTER_MS = 90_000; // a healthy start takes about 45-50 s (plan, "The start screen's words")

const STARTING = "Starting up…";
const NOTES = "Reading my notes…";
const CHECK = "Checking what's in progress…";
const ALMOST = "Almost ready…";
const READS = new Set(["Read", "Grep", "Glob"]);

export class StartScreen {
  ready = false; // never turns back: later turns, wakes and permissions belong to the conversation
  failed = false;
  doing = STARTING;
  problem = ""; // the failure in its own words
  private waitedLong = false;
  private readonly changed: () => void;

  constructor(changed: () => void, later: (run: () => void, ms: number) => void = (run, ms) => void setTimeout(run, ms)) {
    this.changed = changed;
    later(() => {
      this.waitedLong = true;
      this.changed();
    }, LATE_AFTER_MS);
  }

  get late(): boolean {
    return this.waitedLong && !this.ready && !this.failed;
  }

  take(event: CoordinatorEvent): void {
    if (this.ready || this.failed) return;
    if (event.type === "state" && event.state === "idle") this.ready = true;
    else if (event.type === "permission")
      this.ready = true; // the user answers it in the conversation (Q1267)
    else if (event.type === "state" && event.state === "ended") this.failed = true;
    else if (event.type === "notice")
      this.problem = event.text; // the coordinator says why just before it ends
    else if (event.type === "start-up-check") this.doing = CHECK;
    else if (event.type === "step" && event.step.kind === "tool") this.doing = READS.has(event.step.tool) ? NOTES : CHECK;
    else if (event.type === "reply") this.doing = ALMOST;
    this.changed();
  }

  /** Getting ready failed before a coordinator could say so (`bin/hw runtime`). */
  fail(problem: string): void {
    this.failed = true;
    this.problem = problem;
    this.changed();
  }
}
