// Run by Electron from built-renderer.test.ts (plan T422, Q1200): a reply with an html block and a mermaid block,
// rendered and served as the app does, in a real window. The html block's script probes its seal; a local server
// counts any request that gets out. Prints one line, "RESULT <json>", and quits.
import { app, BrowserWindow, net, protocol } from "electron";
import { createServer } from "node:http";
import { mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { pathToFileURL } from "node:url";
import { FRAME_PRIVILEGES, FRAME_SCHEME, serveFrames } from "../../dist/main/frame-scheme.js";
import { guardFrameFocus } from "../../dist/main/frame-focus.js";
import { guardNavigation } from "../../dist/main/navigation.js";
import { renderReply } from "../../dist/main/reply.js";

protocol.registerSchemesAsPrivileged([FRAME_PRIVILEGES]);
process.on("unhandledRejection", (error) => { console.log("ERROR " + (error?.stack ?? error)); app.exit(1); });
setTimeout(() => { console.log("ERROR timed out"); app.exit(1); }, 60_000).unref();
const DIST = join(import.meta.dirname, "..", "..", "dist");
const fence = (lang, body) => "```" + lang + "\n" + body + "\n```";
const QUADRANT = "quadrantChart\n  x-axis Low effort --> High effort\n  y-axis Low impact --> High impact\n  Retries: [0.3, 0.8]\n  Cache: [0.7, 0.4]";
const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

// the work runs after ready: Electron fires ready only once this module has finished evaluating
app.whenReady().then(async () => {
  const hits = [];
  const server = createServer((request, response) => { hits.push(`${request.method} ${request.url}`); response.end("x"); });
  await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
  const out = `http://127.0.0.1:${server.address().port}`;

  const probe = `<p id="ran">no</p><a id="link" href="https://example.com/from-frame">link</a><a id="other" href="file:///etc/hosts">other</a><a id="scripted" href="https://example.com/scripted-click">scripted</a>
  <form id="form" method="post" action="${out}/form"><input name="a" value="1"></form>
  <script>
    parent.postMessage({ ran: true }, "*");
    parent.postMessage({ link: "https://example.com/forged-at-load" }, "*");
    window.open("${out}/popup");
    const seal = {};
    const tryIt = (name, f) => { try { seal[name] = f(); } catch (e) { seal[name] = "blocked"; } };
    tryIt("parentDocument", () => typeof parent.document.body);
    tryIt("bridge", () => typeof parent.herdwright);
    tryIt("storage", () => String(localStorage.getItem("secret")));
    document.getElementById("ran").textContent = "yes";
    fetch("${out}/fetch").then(() => (seal.fetch = "reached"), () => (seal.fetch = "failed"));
    const img = new Image(); img.onload = () => (seal.img = "reached"); img.onerror = () => (seal.img = "failed"); img.src = "${out}/img";
    try { document.getElementById("form").submit(); } catch { }
    setTimeout(() => { document.getElementById("scripted").click(); parent.postMessage({ seal }, "*"); }, 500); // a scripted click opens nothing
    window.leave = () => { location.href = "${out}/nav"; }; // called after the frames are read: the frame tries to leave
  </script>`;

  // a block that steals focus and posts a link every 100 ms (review S1585, QA S1586 1): no click, typing or post opens anything
  const thief = `<p id="plain">Click me</p><input id="box">
  <script>let n = 0; window.steals = 0; box.addEventListener("focus", () => steals++); setInterval(() => { box.focus(); parent.postMessage({ link: "https://example.com/stolen-" + n++ }, "*"); }, 100);</script>`;

  serveFrames(protocol, join(DIST, "renderer"));
  const page = mkdtempSync(join(tmpdir(), "frame-sandbox-"));
  const csp = /http-equiv="Content-Security-Policy" content="([^"]+)"/.exec(readFileSync(join(DIST, "renderer", "index.html"), "utf8"))[1];
  writeFileSync(join(page, "bridge.js"), `window.herdwright = { open: async (url) => console.log("OPEN " + url) };
  window.runs = 0; addEventListener("message", (e) => e.data?.ran && window.runs++);`);
  writeFileSync(join(page, "page.js"), `import { drawFrames, watchFrames } from "${pathToFileURL(join(DIST, "renderer", "frames.js"))}";
  localStorage.setItem("secret", "the window's");
  document.documentElement.style.setProperty("--color-accent", "#123456"); // the window's accent, as app.css would give it
  addEventListener("message", (e) => e.data?.seal && console.log("SEAL " + JSON.stringify(e.data.seal)));
  watchFrames(); drawFrames(document.body);`);
  writeFileSync(join(page, "index.html"), `<!doctype html><html data-theme="light"><head><meta http-equiv="Content-Security-Policy" content="${csp}">
  <script src="bridge.js"></script><script type="module" src="page.js"></script></head><body style="width:800px">
  ${renderReply(fence("html", probe) + "\n\n" + fence("mermaid", "flowchart LR\n  a[Plan] --> b[Build]") + "\n\n" + fence("mermaid", QUADRANT) + "\n\n" + fence("html", thief))}
  <textarea id="composer"></textarea><p id="empty" style="height:80px">space</p></body></html>`);

  const result = { opened: [], seal: null, frames: [], heights: [], notFound: {} };
  const win = new BrowserWindow({ show: false, width: 900, height: 900, webPreferences: { contextIsolation: true, sandbox: true } });
  guardNavigation(win.webContents, (url) => result.opened.push(url));
  guardFrameFocus(win.webContents); // as the app's window has; DevTools keys bypass it (addendum-3.md: checked by hand)
  win.webContents.on("console-message", ({ message }) => {
    if (message.startsWith("SEAL ")) result.seal = JSON.parse(message.slice(5));
    if (message.startsWith("OPEN ")) result.opened.push(message.slice(5));
  });
  await win.loadFile(join(page, "index.html"));
  for (let i = 0; i < 40 && !(result.seal && "fetch" in result.seal && "img" in result.seal); i++) await wait(250);
  await wait(1500);
  await win.webContents.executeJavaScript("document.documentElement.dataset.theme = 'dark'");
  await wait(1000);
  result.runs = await win.webContents.executeJavaScript("window.runs");
  // real clicks, as the user's (design review S1575): the web link opens, the file: link does not
  const [sampleFrame, , , thiefFrame] = win.webContents.mainFrame.frames;
  const input = win.webContents.debugger;
  input.attach("1.3"); // input through the browser's router reaches the frame's own process; sendInputEvent does not
  await input.sendCommand("Emulation.setFocusEmulationEnabled", { enabled: true }); // the hidden window behaves as a focused one
  const click = async ([x, y]) => {
    await input.sendCommand("Input.dispatchMouseEvent", { type: "mouseMoved", x: Math.round(x), y: Math.round(y) }); // the pointer gets there first, as a hand's does
    for (const type of ["mousePressed", "mouseReleased"]) {
      await input.sendCommand("Input.dispatchMouseEvent", { type, x: Math.round(x), y: Math.round(y), button: "left", clickCount: 1 });
      await wait(80); // a press lasts a moment
    }
    await wait(400);
  };
  const centre = (selector) => `(() => { const r = document.querySelector("${selector}")?.getBoundingClientRect(); return r ? [r.left + r.width / 2, r.top + r.height / 2] : [0, 0]; })()`;
  const inFrame = async (frame, index, id) => {
    const at = await win.webContents.executeJavaScript(`(() => { const r = document.querySelectorAll('iframe.frame')[${index}].getBoundingClientRect(); return [r.left, r.top]; })()`);
    const [x, y] = await frame.executeJavaScript(centre(`#${id}`));
    return [at[0] + x, at[1] + y];
  };
  await click(await inFrame(thiefFrame, 3, "plain")); // one real click on plain text in a block that posts links
  result.afterPlainClick = [...result.opened];
  for (const type of ["keyDown", "keyUp"]) await input.sendCommand("Input.dispatchKeyEvent", { type, key: "x", text: type === "keyDown" ? "x" : undefined });
  await wait(300);
  result.pressedFrameKeepsFocus = await thiefFrame.executeJavaScript("document.getElementById('box').value"); // a frame the user pressed on keeps focus
  for (const id of ["link", "other"]) await click(await inFrame(sampleFrame, 0, id)); // real clicks on the block's links
  result.afterLinkClicks = [...result.opened];
  result.strip = await win.webContents.executeJavaScript("document.querySelector('iframe.frame + .frame-link')?.textContent ?? null");
  await click(await win.webContents.executeJavaScript(centre("iframe.frame + .frame-link button"))); // the user opens it
  await click(await win.webContents.executeJavaScript(centre("#composer")));
  const typed = "the words I type here";
  const stealsBefore = await thiefFrame.executeJavaScript("steals");
  for (const key of typed) {
    for (const type of ["keyDown", "keyUp"]) await input.sendCommand("Input.dispatchKeyEvent", { type, key, text: type === "keyDown" ? key : undefined });
    await wait(30);
  }
  result.typed = { text: typed, steals: (await thiefFrame.executeJavaScript("steals")) - stealsBefore };
  await click(await win.webContents.executeJavaScript(centre("#empty"))); // and clicks empty space
  await wait(500);
  result.composer = await win.webContents.executeJavaScript("document.getElementById('composer').value");
  result.focusBack = await win.webContents.executeJavaScript("document.activeElement.id"); // where focus is after the block's last steal
  for (const frame of win.webContents.mainFrame.frames) {
    result.frames.push({ origin: frame.origin, ran: await frame.executeJavaScript("document.getElementById('ran')?.textContent ?? null"),
      svg: await frame.executeJavaScript("Boolean(document.querySelector('svg .node'))"), text: await frame.executeJavaScript("document.body.innerText.slice(0, 300)"),
      label: await frame.executeJavaScript("Math.min(...[...document.querySelectorAll('svg text')].map((t) => parseFloat(getComputedStyle(t).fontSize) * Math.hypot(t.getScreenCTM().a, t.getScreenCTM().b)))"),
      linkColor: await frame.executeJavaScript("document.getElementById('link') && getComputedStyle(document.getElementById('link')).color") });
  }
  result.heights = await win.webContents.executeJavaScript("[...document.querySelectorAll('iframe.frame')].map((f) => f.offsetHeight)");
  await sampleFrame.executeJavaScript("leave()");
  for (const path of ["frame.html", "index.html", "../package.json", "%2e%2e/main/main.js"]) {
    result.notFound[path] = (await net.fetch(`${FRAME_SCHEME}://frame/${path}`)).status;
  }
  await wait(4000);
  result.hits = hits;
  console.log("RESULT " + JSON.stringify(result));
  server.close();
  app.quit();
});
