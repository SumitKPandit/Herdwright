// The app's main process: one window, one coordinator on the install's runtime, the board read for the count, tasks and workers.
import { app, BrowserWindow, dialog, ipcMain, Menu, MenuItem, nativeImage, shell } from "electron";
import { execFile } from "node:child_process";
import { existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { promisify } from "node:util";
import { boardGet } from "./board.ts";
import { Coordinator, driverFor, type Runtime } from "./coordinator/coordinator.ts";
import { CoordinatorStart, openMainView } from "./main-view.ts";
import { dropLauncherSession } from "./environment.ts";
import { guardNavigation, isWebLink } from "./navigation.ts";
import { announceArrivals, showWaiting } from "./arrival.ts";
import { confirmQuit } from "./quit.ts";
import { keepRunnerServer } from "./runner-server.ts";
import { renderCardText, renderReply } from "./reply.ts";
import { describeFile, removeOldPastes, savePastedImage } from "./attachments.ts";
import { addFaceImages, Pictures, realDeps, withFaceImages } from "./face-image.ts";
import {
  checkTools,
  cloneFolder,
  findFolder,
  installTools,
  makeProfile,
  modelChoices,
  pickFolder,
  runtimeChoice,
  saveAssistantChoice,
  storeModel,
  type SetupDeps,
  type SetupReport,
} from "./setup.ts";
import { changeSetting, listModels, readSettings } from "./settings.ts";
import { changePin, readPins } from "./pin-change.ts";
import { changeTeam, proposeTeammate } from "./team-change.ts";
import { useLoginShellPath } from "./shell-path.ts";
import type { Attachment, CoordinatorEvent, ModelChoice, PinChange, SettingChange, TeamChange } from "../shared/types.ts";

dropLauncherSession(process.env); // before anything runs bin/hw or the coordinator
const run = promisify(execFile);
const here = (path: string) => fileURLToPath(new URL(path, import.meta.url));

let window: BrowserWindow | null = null;
let folder: string | null = null;
let lookingAfterRunner = false; // the 30 s look is armed once, at the first main view; a reload keeps it

function memoryFile(): string {
  return join(app.getPath("userData"), "herdwright-app.json");
}

export const remembered = {
  get(): string | null {
    try {
      return (JSON.parse(readFileSync(memoryFile(), "utf8")) as { folder?: string }).folder ?? null;
    } catch {
      return null;
    }
  },
  set(value: string): void {
    mkdirSync(dirname(memoryFile()), { recursive: true });
    writeFileSync(memoryFile(), JSON.stringify({ folder: value }, null, 2) + "\n");
  },
};

export function setupDeps(): SetupDeps {
  return {
    home: app.getPath("home"),
    exists: existsSync,
    readText: (path) => {
      try {
        return readFileSync(path, "utf8");
      } catch {
        return null;
      }
    },
    remembered,
    run: (command, args, options) =>
      new Promise((resolve) => {
        const child = execFile(command, args, { cwd: options.cwd, maxBuffer: 16 * 1024 * 1024 }, (error) => {
          resolve({ code: error ? (typeof error.code === "number" ? error.code : 1) : 0, output });
        });
        let output = "";
        let partial = "";
        const take = (chunk: Buffer) => {
          output += chunk;
          const lines = (partial + chunk).split("\n");
          partial = lines.pop() ?? "";
          for (const line of lines) options.onLine?.(line);
        };
        child.stdout?.on("data", take);
        child.stderr?.on("data", take);
        child.on("close", () => partial && options.onLine?.(partial));
      }),
  };
}

async function hw(...args: string[]): Promise<string> {
  const { stdout } = await run(join(folder!, "bin", "hw"), args, { cwd: folder! });
  return stdout.trim();
}

function tell(event: CoordinatorEvent): void {
  const shown = event.type === "reply" ? { ...event, html: renderReply(event.text) } : event;
  window?.webContents.send("coordinator", shown);
}

const started = new CoordinatorStart(
  (runtime, heard, compactAt) =>
    new Coordinator(driverFor(runtime, folder!), heard, compactAt, (model, effort) => saveAssistantChoice(folder!, model, effort, setupDeps())),
  tell,
);

function openWindow(): void {
  window = new BrowserWindow({
    width: 1360,
    height: 860,
    minWidth: 720,
    minHeight: 520,
    title: "Herdwright",
    titleBarStyle: "hiddenInset",
    icon: here("../icon.png"),
    webPreferences: { preload: here("../preload/preload.cjs"), contextIsolation: true, sandbox: true },
  });
  guardNavigation(window.webContents, (url) => void shell.openExternal(url));
  void window.loadFile(here("../renderer/index.html"));
  window.on("closed", () => (window = null));
}

ipcMain.handle("window:ready", async () => {
  folder = findFolder(setupDeps());
  if (!folder || !existsSync(join(folder, "profile", "profile.md"))) return { view: "setup" };
  removeOldPastes(pastes());
  const view = await openMainView(hw, started);
  if (view.view === "main" && !lookingAfterRunner) {
    lookingAfterRunner = true;
    keepRunnerServer(
      () => hw("runner", "start"),
      (problem) => tell({ type: "notice", text: problem, takeOver: false }),
    );
  }
  return view;
});
ipcMain.handle("start:again", () => started.again(hw));
ipcMain.handle("card:render", (_event, text: string) => renderCardText(text)); // a brought plan, formatted as replies are, its blocks as code (Q12, T434)
ipcMain.handle("chat:send", (_event, text: string, files?: Attachment[]) => started.coordinator?.send(text, files) ?? false);
// T464: files given to the assistant in the chat, described for their chips; a pasted image saved first (D1)
const pastes = () => join(folder!, "profile", ".cache", "attachments");
const thumbnail = async (path: string) => (await nativeImage.createThumbnailFromPath(path, { width: 64, height: 64 })).toDataURL();
const describeAll = (paths: string[]) => Promise.all(paths.map((path) => describeFile(path, thumbnail)));
ipcMain.handle("files:describe", (_event, paths: string[]) => describeAll(paths));
ipcMain.handle("files:pick", async () => {
  const chosen = await dialog.showOpenDialog(window!, { properties: ["openFile", "openDirectory", "multiSelections"], message: "Attach files" });
  return chosen.canceled ? [] : describeAll(chosen.filePaths);
});
ipcMain.handle("files:paste", (_event, bytes: Uint8Array) => describeFile(savePastedImage(bytes, pastes()), thumbnail));
ipcMain.handle("model:choices", () => started.coordinator?.choices() ?? []);
ipcMain.handle("model:pick", (_event, choice: ModelChoice, effort?: string) => started.coordinator?.pick(choice, effort));
ipcMain.handle("permission:answer", (_event, id: string, allow: boolean) => started.coordinator?.answerPermission(id, allow));
ipcMain.handle("board:get", async (_event, path: string) =>
  folder ? withFaceImages(await boardGet(join(folder, "profile"), path), path) : { ok: false, problem: "no Herdwright folder" },
);
ipcMain.handle("open:external", (_event, url: string) => {
  if (isWebLink(url)) void shell.openExternal(url);
});

// First launch (Story 4): the window drives the steps; each call runs bin/ through setup.ts.
const lines = (line: string) => window?.webContents.send("setup:line", line);
const readJson = (path: string): Record<string, unknown> => {
  try {
    return JSON.parse(readFileSync(path, "utf8")) as Record<string, unknown>;
  } catch {
    return {};
  }
};
ipcMain.handle("setup:find", () => (folder = findFolder(setupDeps())));
ipcMain.handle("setup:pick", async () => {
  const chosen = await dialog.showOpenDialog(window!, { properties: ["openDirectory"], message: "Pick your Herdwright folder" });
  if (chosen.canceled || !chosen.filePaths[0]) return null;
  const picked = pickFolder(chosen.filePaths[0], setupDeps());
  if ("folder" in picked) folder = picked.folder;
  return picked;
});
ipcMain.handle("setup:clone", async () => {
  const cloned = await cloneFolder(setupDeps(), lines);
  if ("folder" in cloned) folder = cloned.folder;
  return cloned;
});
ipcMain.handle("setup:check", (_event, runtime: Runtime | null) => checkTools(folder!, runtime, setupDeps(), lines));
ipcMain.handle("setup:install", (_event, runtime: Runtime | null) => installTools(folder!, runtime, setupDeps(), lines));
ipcMain.handle("setup:runtime", (_event, report: SetupReport) => {
  const installed = (name: string) => report.ok.some((line) => line === name || line.startsWith(`${name} (`));
  const configured = readJson(join(folder!, "profile", "config", "settings.json")).runtime;
  return runtimeChoice(
    { claude: installed("claude"), opencode: installed("opencode") },
    configured === "claude" || configured === "opencode" ? configured : null,
  );
});
ipcMain.handle(
  "setup:modelNeeded",
  (_event, runtime: Runtime) => runtime === "opencode" && !readJson(join(folder!, "profile", "config", "opencode.json")).model,
);
ipcMain.handle("setup:models", () => modelChoices(folder!, setupDeps()));
// T505: a teammate's own picture is made here from the one the user picks, and reaches the window as a data URL
const pictures = new Pictures(realDeps((path) => nativeImage.createFromPath(path)));
ipcMain.handle("settings:read", async () => addFaceImages(await readSettings(folder!, setupDeps())));
ipcMain.handle("settings:change", (_event, change: SettingChange) => changeSetting(folder!, change, setupDeps()));
ipcMain.handle("team:change", (_event, change: TeamChange) => changeTeam(folder!, change, setupDeps(), pictures));
ipcMain.handle("team:pick-face", async () => {
  const chosen = await dialog.showOpenDialog(window!, {
    properties: ["openFile"],
    message: "Pick a picture for the face",
    filters: [{ name: "Pictures", extensions: ["png", "jpg", "jpeg", "gif", "webp", "heic", "bmp", "tif", "tiff"] }],
  });
  return chosen.canceled ? null : pictures.prepare(chosen.filePaths[0]);
});
ipcMain.on("team:release-face", (_event, path: string) => pictures.release(path));
ipcMain.handle("team:propose", (_event, shown: string[]) => proposeTeammate(folder!, shown, setupDeps()));
ipcMain.handle("pin:change", (_event, change: PinChange) => changePin(folder!, change, setupDeps()));
ipcMain.handle("pin:read", () => readPins(folder!, setupDeps()));
ipcMain.handle("settings:models", (_event, runtime: Runtime) =>
  listModels(runtime, folder!, setupDeps(), async () => (await started.coordinator?.choices()) ?? []),
);
ipcMain.handle("setup:storeModel", (_event, model: string, variant: string | null) => storeModel(folder!, model, variant, setupDeps()));
ipcMain.handle("setup:profile", () => existsSync(join(folder!, "profile", "profile.md")));
ipcMain.handle("setup:makeProfile", (_event, user: string, assistant: string) => makeProfile(folder!, user, assistant, setupDeps()));
ipcMain.handle("setup:finish", () => window?.reload());
const GLASS = "/System/Library/Sounds/Glass.aiff";
ipcMain.on("needs:arrived", (_event, count: unknown) =>
  announceArrivals(count, {
    chime: () => execFile("afplay", [GLASS], () => {}), // shortcut: no chime when the sound or afplay is missing; nothing else depends on it
    bounce: () => app.dock?.bounce("informational"),
  }),
);
ipcMain.on("needs:waiting", (_event, count: unknown) => showWaiting(count, { badge: (n) => app.setBadgeCount(n) }));

app.whenReady().then(() => {
  useLoginShellPath();
  if (!app.isPackaged) app.dock?.setIcon(here("../icon.png")); // the packaged app's bundle carries it
  openWindow();
  addSidebarItem();
});

// View > Hide Sidebar / Show Sidebar with ⌃⌘S, as Finder has it (T422 O3); the window owns the list's state.
function addSidebarItem(): void {
  const menu = Menu.getApplicationMenu();
  const view = menu?.items.find((item) => item.role?.toLowerCase() === "viewmenu")?.submenu;
  if (!menu || !view) return;
  const item = new MenuItem({ label: "Hide Sidebar", accelerator: "Control+Command+S", click: () => window?.webContents.send("list:toggle") });
  view.insert(0, new MenuItem({ type: "separator" }));
  view.insert(0, item);
  Menu.setApplicationMenu(menu);
  ipcMain.on("list:shown", (_event, shown: boolean) => {
    item.label = shown ? "Hide Sidebar" : "Show Sidebar";
    Menu.setApplicationMenu(menu); // macOS redraws a menu item's words only when the menu is set again
  });
}
app.on("window-all-closed", () => app.quit());
app.on("will-quit", () => pictures.releaseAll()); // a picture prepared and never used

let quitting = false;
app.on("before-quit", (event) => {
  if (quitting || !started.coordinator) return;
  event.preventDefault();
  void confirmQuit({
    runningWorkers: async () => {
      const answer = await boardGet(join(folder!, "profile"), "/workers.json");
      // shortcut: a board that does not answer counts as no worker running, so quit never hangs on it
      return answer.ok ? (JSON.parse(answer.body) as unknown[]).length : 0;
    },
    ask: async (question) => (await (window ? dialog.showMessageBox(window, question) : dialog.showMessageBox(question))).response,
    stopCoordinator: async () => {
      await started.coordinator?.stop();
    },
  }).then((quit) => {
    if (!quit) return;
    quitting = true;
    app.quit();
  });
});
