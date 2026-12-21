// The window's only way to reach the main process: a few named calls (context isolation on, no Node in the page).
const { contextBridge, ipcRenderer, webUtils } = require("electron") as typeof import("electron");

contextBridge.exposeInMainWorld("herdwright", {
  send: (text: string, files?: unknown[]) => ipcRenderer.invoke("chat:send", text, files),
  pickFiles: () => ipcRenderer.invoke("files:pick"),
  describe: (paths: string[]) => ipcRenderer.invoke("files:describe", paths),
  pathForFile: (file: File) => webUtils.getPathForFile(file),
  savePastedImage: (bytes: Uint8Array) => ipcRenderer.invoke("files:paste", bytes),
  answerPermission: (id: string, allow: boolean) => ipcRenderer.invoke("permission:answer", id, allow),
  onCoordinator: (listener: (event: unknown) => void) => {
    ipcRenderer.on("coordinator", (_event, value) => listener(value));
  },
  ready: () => ipcRenderer.invoke("window:ready"),
  startAgain: () => ipcRenderer.invoke("start:again"),
  renderCard: (text: string) => ipcRenderer.invoke("card:render", text),
  board: (path: string) => ipcRenderer.invoke("board:get", path),
  open: (url: string) => ipcRenderer.invoke("open:external", url),
  setup: (call: string, ...args: unknown[]) => ipcRenderer.invoke(`setup:${call}`, ...args),
  onSetupLine: (listener: (line: string) => void) => {
    ipcRenderer.on("setup:line", (_event, line) => listener(line));
  },
  onToggleList: (listener: () => void) => {
    ipcRenderer.on("list:toggle", () => listener());
  },
  listShown: (shown: boolean) => ipcRenderer.send("list:shown", shown),
  modelChoices: () => ipcRenderer.invoke("model:choices"),
  pickModel: (choice: unknown, effort?: string) => ipcRenderer.invoke("model:pick", choice, effort),
  readSettings: () => ipcRenderer.invoke("settings:read"),
  changeSetting: (change: unknown) => ipcRenderer.invoke("settings:change", change),
  changeTeam: (change: unknown) => ipcRenderer.invoke("team:change", change),
  proposeTeammate: (shown: string[]) => ipcRenderer.invoke("team:propose", shown),
  pickFace: () => ipcRenderer.invoke("team:pick-face"),
  releaseFace: (path: string) => ipcRenderer.send("team:release-face", path),
  changePin: (change: unknown) => ipcRenderer.invoke("pin:change", change),
  readPins: () => ipcRenderer.invoke("pin:read"),
  settingsModels: (runtime: string) => ipcRenderer.invoke("settings:models", runtime),
  needsYou: (count: number) => ipcRenderer.send("needs:arrived", count),
  waiting: (count: number) => ipcRenderer.send("needs:waiting", count),
});
