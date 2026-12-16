// Copies the window's HTML, CSS, theme script, icon licence, icon, and the board's Hallmark fonts next to the compiled scripts.
import { cpSync, mkdirSync } from "node:fs";

mkdirSync("dist/renderer", { recursive: true });
cpSync("src/renderer/index.html", "dist/renderer/index.html");
cpSync("src/renderer/app.css", "dist/renderer/app.css");
cpSync("src/renderer/theme.js", "dist/renderer/theme.js");
cpSync("src/renderer/ICONOIR-LICENSE", "dist/renderer/ICONOIR-LICENSE"); // the window's icons are Iconoir's (MIT)
cpSync("build/icon.png", "dist/icon.png"); // the window's icon (the packaged app takes build/icon.png)
cpSync("../board/fonts", "dist/renderer/fonts", { recursive: true });
