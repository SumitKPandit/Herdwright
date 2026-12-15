// The app's main process: one window, one coordinator on the install's runtime, the board read for cards and workers.
import { app, BrowserWindow, dialog, ipcMain, shell } from "electron";
import { execFile } from "node:child_process";
import { existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { promisify } from "node:util";
import { Marked } from "marked";
import { boardGet, boardUrl } from "./board.ts";
import { Coordinator, driverFor, type Runtime } from "./coordinator/coordinator.ts";
import { confirmQuit } from "./quit.ts";
import {
  checkTools, cloneFolder, findFolder, installTools, makeProfile, modelChoices, pickFolder, runtimeChoice, storeModel, type SetupDeps,
  type SetupReport,
} from "./setup.ts";
import { useLoginShellPath } from "./shell-path.ts";
import type { CoordinatorEvent } from "../shared/types.ts";

const run = promisify(execFile);
const here = (path: string) => fileURLToPath(new URL(path, import.meta.url));
// the coordinator's raw HTML is shown as text, never as markup
const markdown = new Marked({ renderer: { html: ({ text }) => escapeHtml(text) } });

let window: BrowserWindow | null = null;
let coordinator: Coordinator | null = null;
let folder: string | null = null;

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
    run: (command, args, options) => new Promise((resolve) => {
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
  const shown = event.type === "reply" ? { ...event, html: markdown.parse(event.text) as string } : event;
  window?.webContents.send("coordinator", shown);
}

async function startCoordinator(): Promise<void> {
  const runtime = (await hw("runtime")) as Runtime;
  coordinator = new Coordinator(driverFor(runtime, folder!), tell);
  await coordinator.start();
}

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
  void window.loadFile(here("../renderer/index.html"));
  window.on("closed", () => (window = null));
}

ipcMain.handle("window:ready", async () => {
  folder = findFolder(setupDeps());
  if (!folder || !existsSync(join(folder, "profile", "profile.md"))) return { view: "setup" };
  const assistant = await hw("name");
  if (!coordinator) void startCoordinator();
  return { view: "main", assistant };
});
ipcMain.handle("chat:send", (_event, text: string) => coordinator?.send(text));
ipcMain.handle("permission:answer", (_event, id: string, allow: boolean) => coordinator?.answerPermission(id, allow));
ipcMain.handle("board:get", (_event, path: string) => folder ? boardGet(join(folder, "profile"), path) : { ok: false, problem: "no Herdwright folder" });
ipcMain.handle("open:external", (_event, url: string) => {
  if (/^https?:\/\//.test(url)) void shell.openExternal(url);
});
ipcMain.handle("board:open", () => folder && shell.openExternal(boardUrl(join(folder, "profile"))));

// First launch (Story 4): the window drives the steps; each call runs bin/ through setup.ts.
const lines = (line: string) => window?.webContents.send("setup:line", line);
const readJson = (path: string): Record<string, unknown> => {
  try {
    return JSON.parse(readFileSync(path, "utf8")) as Record<string, unknown>;
  } catch {
    return {};
  }
};
const setupCalls: Record<string, (...args: never[]) => unknown> = {
  find: () => (folder = findFolder(setupDeps())),
  pick: async () => {
    const chosen = await dialog.showOpenDialog(window!, { properties: ["openDirectory"], message: "Pick your Herdwright folder" });
    if (chosen.canceled || !chosen.filePaths[0]) return null;
    const picked = pickFolder(chosen.filePaths[0], setupDeps());
    if ("folder" in picked) folder = picked.folder;
    return picked;
  },
  clone: async () => {
    const cloned = await cloneFolder(setupDeps(), lines);
    if ("folder" in cloned) folder = cloned.folder;
    return cloned;
  },
  check: (runtime: Runtime | null) => checkTools(folder!, runtime, setupDeps(), lines),
  install: (runtime: Runtime | null) => installTools(folder!, runtime, setupDeps(), lines),
  runtime: (report: SetupReport) => {
    const installed = (name: string) => report.ok.some((line) => line === name || line.startsWith(`${name} (`));
    const configured = readJson(join(folder!, "profile", "config", "settings.json")).runtime;
    return runtimeChoice({ claude: installed("claude"), opencode: installed("opencode") },
      configured === "claude" || configured === "opencode" ? configured : null);
  },
  modelNeeded: (runtime: Runtime) => runtime === "opencode" && !readJson(join(folder!, "profile", "config", "opencode.json")).model,
  models: () => modelChoices(folder!, setupDeps()),
  storeModel: (model: string, variant: string | null) => storeModel(folder!, model, variant, setupDeps()),
  profile: () => existsSync(join(folder!, "profile", "profile.md")),
  makeProfile: (user: string, assistant: string) => makeProfile(folder!, user, assistant, setupDeps()),
  finish: () => window?.reload(),
};
for (const [name, call] of Object.entries(setupCalls)) ipcMain.handle(`setup:${name}`, (_event, ...args) => call(...(args as never[])));

app.whenReady().then(() => {
  useLoginShellPath();
  if (!app.isPackaged) app.dock?.setIcon(here("../icon.png")); // the packaged app's bundle carries it
  openWindow();
});
app.on("window-all-closed", () => app.quit());

let quitting = false;
app.on("before-quit", (event) => {
  if (quitting || !coordinator) return;
  event.preventDefault();
  void confirmQuit({
    runningWorkers: async () => {
      const answer = await boardGet(join(folder!, "profile"), "/workers.json");
      // shortcut: a board that does not answer counts as no worker running, so quit never hangs on it
      return answer.ok ? (JSON.parse(answer.body) as unknown[]).length : 0;
    },
    ask: async (question) => (await (window ? dialog.showMessageBox(window, question) : dialog.showMessageBox(question))).response,
    stopCoordinator: async () => {
      await coordinator?.stop();
    },
  }).then((quit) => {
    if (!quit) return;
    quitting = true;
    app.quit();
  });
});

function escapeHtml(text: string): string {
  return text.replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]!);
}
