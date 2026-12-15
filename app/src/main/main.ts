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
import { findFolder, type SetupDeps } from "./setup.ts";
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

app.whenReady().then(() => {
  useLoginShellPath();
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
