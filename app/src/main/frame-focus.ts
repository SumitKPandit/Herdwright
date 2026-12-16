// A reply's frame gets the user's keys only when the user gave it focus: pressed on it, or moved into it with Tab.
// A block's script can focus its own frame at any time (review S1585). The window gives focus back once it learns of
// that (frames.ts), but a key typed before then would reach the block; so a key that finds such a frame focused is
// held here, focus is given back (FOCUS_BACK), then the key is typed into the window (Q1220).
// Not reachable by DevTools-dispatched keys, which bypass before-input-event: checked by hand (addendum-3.md).
import type { Input, WebContents } from "electron";
import { FOCUS_BACK } from "../shared/links.ts";

export function guardFrameFocus(contents: WebContents): void {
  let given: number | null = null; // the frame the user last pressed on or tabbed into
  let held: Promise<unknown> = Promise.resolve();
  const focused = () => contents.focusedFrame?.frameTreeNodeId ?? null;
  contents.on("input-event", (_event, input) => { if (input.type === "mouseUp") given = focused(); });
  contents.on("before-input-event", (event, input) => {
    if (input.key === "Tab" && input.type === "keyUp") given = focused(); // focus moved by the user's own Tab
    const frame = focused();
    if (frame === null || frame === contents.mainFrame.frameTreeNodeId || frame === given) return;
    event.preventDefault();
    held = held.then(() => contents.mainFrame.executeJavaScript(`dispatchEvent(new Event(${JSON.stringify(FOCUS_BACK)}))`))
      .then(() => retype(contents, input), () => {});
  });
}

/** Types a held key into the window, as the keyboard would have. */
function retype(contents: WebContents, input: Input): void {
  const modifiers = (["shift", "control", "alt", "meta"] as const).filter((m) => input[m]);
  if (input.type === "keyUp") return contents.sendInputEvent({ type: "keyUp", keyCode: input.key, modifiers });
  contents.sendInputEvent({ type: "keyDown", keyCode: input.key, modifiers });
  if ([...input.key].length === 1) contents.sendInputEvent({ type: "char", keyCode: input.key, modifiers });
}
