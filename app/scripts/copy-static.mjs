// Copies the window's HTML, CSS, theme script, icon and the board's Hallmark fonts next to the compiled scripts.
import { cpSync, mkdirSync } from "node:fs";

mkdirSync("dist/renderer", { recursive: true });
cpSync("src/renderer/index.html", "dist/renderer/index.html");
cpSync("src/renderer/app.css", "dist/renderer/app.css");
cpSync("src/renderer/theme.js", "dist/renderer/theme.js");
cpSync("build/icon.png", "dist/icon.png"); // the window's icon (the packaged app takes build/icon.png)
cpSync("../board/fonts", "dist/renderer/fonts", { recursive: true });
