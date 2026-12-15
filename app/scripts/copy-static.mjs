// Copies the window's HTML, CSS and the board's Hallmark fonts next to the compiled scripts.
import { cpSync, mkdirSync } from "node:fs";

mkdirSync("dist/renderer", { recursive: true });
cpSync("src/renderer/index.html", "dist/renderer/index.html");
cpSync("src/renderer/app.css", "dist/renderer/app.css");
cpSync("../board/fonts", "dist/renderer/fonts", { recursive: true });
