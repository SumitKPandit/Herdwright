import { app, BrowserWindow } from "electron";
import { fileURLToPath } from "node:url";

function openWindow(): void {
  const window = new BrowserWindow({
    width: 1280,
    height: 820,
    title: "Herdwright",
    webPreferences: { preload: fileURLToPath(new URL("../preload/preload.cjs", import.meta.url)), contextIsolation: true },
  });
  void window.loadFile(fileURLToPath(new URL("../renderer/index.html", import.meta.url)));
}

app.whenReady().then(openWindow);
