// The one small interface both runtimes' drivers implement (plan: "How the app drives each runtime").
import type { AssistantModel, PermissionRequest, Step } from "../../shared/types.ts";

export type DriverEvent =
  | { type: "turn-start" }
  | { type: "reply"; text: string }
  | { type: "turn-end" }
  | { type: "permission"; request: PermissionRequest }
  | { type: "permission-closed"; id: string }
  | { type: "notice"; text: string; takeOver: boolean }
  | { type: "ended"; text: string }
  | { type: "step"; step: Step }
  | { type: "start-up-check" }
  | { type: "context"; tokens: number } // what the session's conversation holds now (T448)
  | ({ type: "model" } & AssistantModel);

/** The `"model"` event with only the parts the runtime gave. */
export function modelEvent(parts: AssistantModel): DriverEvent {
  return { type: "model", ...Object.fromEntries(Object.entries(parts).filter(([, value]) => value !== undefined)) };
}

export interface Driver {
  /** Starts the coordinator; rejects with the runtime's own words when it cannot. */
  start(listener: (event: DriverEvent) => void): Promise<void>;
  send(text: string): Promise<void>;
  answerPermission(id: string, allow: boolean): Promise<void>;
  /** Asks the runtime to compact the conversation. It does so as a turn of its own: a turn start, then a turn end. */
  compact(): Promise<void>;
  /** Ends the coordinator and nothing else: workers keep running. */
  stop(): Promise<void>;
}
