// The window's side of a reply's sandboxed frames (plan T422, Q1a): it posts each frame its block and the theme's
// colours, and takes back only a height or a web link to offer the user (Q1201, review S1585). A frame's origin is opaque, so its messages are
// matched by their source.
import { api, element } from "./api.ts";
import { FOCUS_BACK, isWebLink } from "../shared/links.ts";
const TOKENS = { paper: "--color-paper", paper2: "--color-paper-2", paper3: "--color-paper-3", ink: "--color-ink",
  muted: "--color-muted", rule: "--color-rule", accent: "--color-accent", accentSoft: "--color-accent-soft" };

/** Draws the frames under `root` once each has loaded. */
export function drawFrames(root: Element): void {
  for (const frame of root.querySelectorAll<HTMLIFrameElement>("iframe.frame:not([data-drawn])")) {
    frame.dataset.drawn = "";
    frame.addEventListener("load", () => post(frame, colors()), { once: true });
  }
}

/** Sizes frames from their posted heights, shows their posted web links for the user to open, keeps them from taking
 *  focus the user did not give them, and recolours them when the theme changes. */
export function watchFrames(): void {
  addEventListener("message", (event) => {
    const frame = [...document.querySelectorAll<HTMLIFrameElement>("iframe.frame")]
      .find((f) => f.contentWindow === event.source);
    if (!frame) return;
    const height = Number(event.data?.height);
    if (Number.isFinite(height) && height >= 0) frame.style.height = `${Math.min(height, 20000)}px`;
    const link = event.data?.link;
    if (typeof link === "string" && isWebLink(link)) offer(frame, link); // checked again: the frame's word is not trusted
  });
  keepFocus();
  new MutationObserver(() => {
    const theme = colors();
    for (const frame of document.querySelectorAll<HTMLIFrameElement>("iframe.frame")) {
      if (frame.dataset.kind === "html") frame.contentWindow?.postMessage({ colors: theme }, "*"); // not drawn again: its scripts would rerun
      else post(frame, theme);
    }
  }).observe(document.documentElement, { attributeFilter: ["data-theme"] });
}

/** A frame's posted link is never opened by the window: a block's script shares frame.js's window and can post any
 *  link at any time (review S1585). The window draws the full address under the frame, and only the user's click on
 *  its Open button opens it. A new post replaces the address, except while the pointer or focus is on the strip, so
 *  the address cannot change under the click. */
function offer(frame: HTMLIFrameElement, link: string): void {
  let strip = frame.nextElementSibling;
  if (!strip?.classList.contains("frame-link")) {
    strip = element("p", "frame-link");
    const address = element("span", "address");
    address.id = `frame-link-${++strips}`;
    const open = element("button", "quiet", "Open");
    open.type = "button";
    open.setAttribute("aria-describedby", address.id);
    open.addEventListener("click", () => { void api.open(address.textContent!); strip!.remove(); });
    strip.append(address, open);
    frame.after(strip);
  } else if (strip.matches(":hover, :focus-within")) return;
  strip.querySelector(".address")!.textContent = link;
}
let strips = 0;

/** A frame keeps keyboard focus only when the user gave it: the pointer is on it (they pressed on it) or they moved
 *  there with Tab. Focus a block's script takes otherwise goes back to where it was (review S1585). The window learns
 *  of the move only after it; a real key typed meanwhile is held by the main process, which then asks for focus back
 *  (FOCUS_BACK, main/frame-focus.ts, Q1220). */
function keepFocus(): void {
  let last: HTMLElement | null = null;
  let tabbed = -Infinity;
  const giveBack = () => {
    (document.activeElement as HTMLElement | null)?.blur(); // out of the frame
    last?.isConnected && last.focus();
  };
  addEventListener("focusin", (event) => { if (!(event.target instanceof HTMLIFrameElement)) last = event.target as HTMLElement; });
  addEventListener("keydown", (event) => { if (event.key === "Tab") tabbed = event.timeStamp; }, true);
  addEventListener("blur", (event) => setTimeout(() => { // the frame is the active element only after the blur
    const frame = document.activeElement;
    if (frame instanceof HTMLIFrameElement && frame.classList.contains("frame") && !frame.matches(":hover")
      && event.timeStamp - tabbed >= 500) giveBack();
  }));
  addEventListener(FOCUS_BACK, giveBack);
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
