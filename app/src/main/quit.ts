// Quitting with workers running asks first; with none it asks nothing (user, round 3: the recommended exit path).

export type QuitQuestion = { message: string; detail: string; buttons: string[]; defaultId: number; cancelId: number };

export function quitQuestion(running: number): QuitQuestion | null {
  if (running === 0) return null;
  return {
    message: running === 1 ? "1 worker is still running." : `${running} workers are still running.`,
    detail: "They continue unwatched: no one answers their questions or starts review until you reopen Herdwright.",
    buttons: ["Stay", "Quit anyway"],
    defaultId: 0,
    cancelId: 0,
  };
}

/** Whether to quit: asks when workers run, and on quit ends the coordinator and nothing else. */
export async function confirmQuit(deps: {
  runningWorkers(): Promise<number>;
  ask(question: QuitQuestion): Promise<number>;
  stopCoordinator(): Promise<void>;
}): Promise<boolean> {
  const question = quitQuestion(await deps.runningWorkers());
  if (question && question.buttons[await deps.ask(question)] !== "Quit anyway") return false;
  await deps.stopCoordinator();
  return true;
}
