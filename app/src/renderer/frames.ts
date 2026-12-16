// The window's side of a reply's sandboxed frames (plan T422, Q1a): it posts each frame its block and the theme's
// colours, and takes back only a height or a clicked web link (Q1201). A frame's origin is opaque, so its messages are
// matched by their source.
import { api } from "./api.ts";
import { isWebLink } from "../shared/links.ts";
const TOKENS = { paper: "--color-paper", paper2: "--color-paper-2", paper3: "--color-paper-3", ink: "--color-ink",
  muted: "--color-muted", rule: "--color-rule", accent: "--color-accent", accentSoft: "--color-accent-soft" };

/** Draws the frames under `root` once each has loaded. */
export function drawFrames(root: Element): void {
  for (const frame of root.querySelectorAll<HTMLIFrameElement>("iframe.frame:not([data-drawn])")) {
    frame.dataset.drawn = "";
    frame.addEventListener("load", () => post(frame, colors()), { once: true });
  }
}

/** Sizes frames from their posted heights, opens their clicked web links, and recolours them when the theme changes. */
export function watchFrames(): void {
  addEventListener("message", (event) => {
    const frame = [...document.querySelectorAll<HTMLIFrameElement>("iframe.frame")]
      .find((f) => f.contentWindow === event.source);
    if (!frame) return;
    const height = Number(event.data?.height);
    if (Number.isFinite(height) && height >= 0) frame.style.height = `${Math.min(height, 20000)}px`;
    const link = event.data?.link;
    if (typeof link === "string" && isWebLink(link) && clicked(frame)) void api.open(link); // checked again: the frame's word is not trusted
  });
  new MutationObserver(() => {
    const theme = colors();
    for (const frame of document.querySelectorAll<HTMLIFrameElement>("iframe.frame")) {
      if (frame.dataset.kind === "html") frame.contentWindow?.postMessage({ colors: theme }, "*"); // not drawn again: its scripts would rerun
      else post(frame, theme);
    }
  }).observe(document.documentElement, { attributeFilter: ["data-theme"] });
}

/** The user has just clicked in this frame: a real click activates the window and focuses the frame; a block's
 *  script can do neither, as it shares frame.js's window and could post a link itself (review S1575). */
function clicked(frame: HTMLIFrameElement): boolean {
  return navigator.userActivation.isActive && document.activeElement === frame;
}

function post(frame: HTMLIFrameElement, theme: Record<string, string | boolean>): void {
  frame.contentWindow?.postMessage({ kind: frame.dataset.kind, source: frame.dataset.source, colors: theme }, "*");
}

/** The theme's colours as hex: Mermaid derives shades from them and does not read oklch(). */
function colors(): Record<string, string | boolean> {
  const style = getComputedStyle(document.documentElement);
  const pen = document.createElement("canvas").getContext("2d", { willReadFrequently: true })!;
  const hex = (value: string) => {
    pen.clearRect(0, 0, 1, 1);
    pen.fillStyle = value;
    pen.fillRect(0, 0, 1, 1);
    return "#" + [...pen.getImageData(0, 0, 1, 1).data.slice(0, 3)].map((n) => n.toString(16).padStart(2, "0")).join("");
  };
  const theme: Record<string, string | boolean> = { dark: document.documentElement.dataset.theme === "dark" };
  for (const [name, token] of Object.entries(TOKENS)) theme[name] = hex(style.getPropertyValue(token).trim());
  return theme;
}
