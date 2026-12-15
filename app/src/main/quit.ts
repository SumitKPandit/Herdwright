// Quitting with workers running asks first; with none it asks nothing (user, round 3: the recommended exit path).

export type QuitQuestion = { message: string; detail: string; buttons: string[]; defaultId: number; cancelId: number };

export function quitQuestion(running: number): QuitQuestion | null {
  throw new Error("not built yet");
}

/** Whether to quit: asks when workers run, and on quit ends the coordinator and nothing else. */
export async function confirmQuit(deps: {
  runningWorkers(): Promise<number>;
  ask(question: QuitQuestion): Promise<number>;
  stopCoordinator(): Promise<void>;
}): Promise<boolean> {
  throw new Error("not built yet");
}
