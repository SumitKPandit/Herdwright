// Copies the window's HTML, CSS, theme script, icon licence, icon, the board's Hallmark fonts and the reply frame next to the compiled scripts.
import { cpSync, mkdirSync } from "node:fs";

mkdirSync("dist/renderer", { recursive: true });
cpSync("src/renderer/index.html", "dist/renderer/index.html");
cpSync("src/renderer/app.css", "dist/renderer/app.css");
cpSync("src/renderer/theme.js", "dist/renderer/theme.js");
cpSync("src/renderer/ICONOIR-LICENSE", "dist/renderer/ICONOIR-LICENSE"); // the window's icons are Iconoir's (MIT)
cpSync("build/icon.png", "dist/icon.png"); // the window's icon (the packaged app takes build/icon.png)
cpSync("../board/fonts", "dist/renderer/fonts", { recursive: true });
// A reply's diagrams and HTML samples draw in a sandboxed frame; Mermaid's one browser bundle draws the diagrams (Q1a).
cpSync("src/renderer/frame.html", "dist/renderer/frame.html");
cpSync("src/renderer/frame.js", "dist/renderer/frame.js");
cpSync("node_modules/mermaid/dist/mermaid.min.js", "dist/renderer/mermaid.min.js");
