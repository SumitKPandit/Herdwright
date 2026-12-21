// What the preload bridge gives the window (src/preload/preload.cts).
import type {
  Attachment,
  CoordinatorEvent,
  ModelChoice,
  PinChange,
  PinChanged,
  PinsRead,
  Proposal,
  SettingChange,
  SettingsChanged,
  SettingsRead,
  TeamChange,
  TeamChanged,
} from "../shared/types.ts";
import type { MainView } from "../main/main-view.ts";
import type { Prepared } from "../main/face-image.ts";

export type ShownEvent = CoordinatorEvent & { html?: string };
export type BoardAnswer = { ok: true; body: string } | { ok: false; problem: string };

export type Api = {
  send(text: string, files?: Attachment[]): Promise<boolean>; // false: not sent, the coordinator has stopped
  pickFiles(): Promise<Attachment[]>; // T464: the system picker; none when cancelled
  describe(paths: string[]): Promise<Attachment[]>; // T464: dropped paths as chips show them
  pathForFile(file: File): string; // T464: a dropped file's path ("" when it has none)
  savePastedImage(bytes: Uint8Array): Promise<Attachment>; // T464: a pasted image, saved as a PNG (D1)
  answerPermission(id: string, allow: boolean): Promise<void>;
  onCoordinator(listener: (event: ShownEvent) => void): void;
  ready(): Promise<MainView | { view: "setup" }>;
  startAgain(): Promise<MainView>; // the start screen's Try again: a coordinator that ended is replaced
  renderCard(text: string): Promise<string>; // a brought plan as formatted HTML, raw HTML escaped, its blocks as code (T434)
  board(path: string): Promise<BoardAnswer>;
  open(url: string): Promise<void>;
  setup(call: string, ...args: unknown[]): Promise<unknown>;
  onSetupLine(listener: (line: string) => void): void;
  onToggleList(listener: () => void): void; // the View menu's Hide Sidebar / Show Sidebar
  listShown(shown: boolean): void; // keeps the menu item's words in step with the list
  modelChoices(): Promise<ModelChoice[]>; // T455: none where the runtime has no picker
  pickModel(choice: ModelChoice, effort?: string): Promise<void>;
  readSettings(): Promise<SettingsRead>; // T487: every setting and the teammates, as `bin/hw` prints them
  changeSetting(change: SettingChange): Promise<SettingsChanged>; // T487: one change, one `bin/hw configure` command
  changeTeam(change: TeamChange): Promise<TeamChanged>; // T489: one change of the team, one `bin/hw team` command
  pickFace(): Promise<Prepared | null>; // T505: the system picker, and a 256 x 256 PNG made of the pick in a temporary file; null when cancelled
  releaseFace(path: string): void; // T505: removes a prepared picture the dialog will not use
  proposeTeammate(shown: string[]): Promise<Proposal | { problem: string }>; // T489: a name and a colour to start the add dialog with
  changePin(change: PinChange): Promise<PinChanged>; // T509: pin or unpin one step, one `bin/hw team` command
  readPins(): Promise<PinsRead>; // T509: the pins that hold, from `bin/hw team pins --json`
  settingsModels(runtime: "claude" | "opencode"): Promise<ModelChoice[]>; // T487: the models the page may offer; none when unread
  needsYou(count: number): void; // T453: this many new items need the user; the main process chimes and bounces the Dock
  waiting(count: number): void; // T453: how many items wait on the user, for the Dock badge
};

export const api = (window as unknown as { herdwright: Api }).herdwright;

/** An element by id; the page's HTML has every one the views use. */
export function byId<T extends HTMLElement = HTMLElement>(id: string): T {
  return document.getElementById(id) as T;
}

export function element<K extends keyof HTMLElementTagNameMap>(tag: K, className?: string, text?: string): HTMLElementTagNameMap[K] {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}
