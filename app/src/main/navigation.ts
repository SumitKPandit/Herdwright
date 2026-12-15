// The window shows only the app: a link it would follow, or open in a new window, goes to the system browser when it
// is http(s), and nowhere otherwise; a form post opens nothing. A remote page in the window would have the preload bridge (review S1556).
import type { WebContents } from "electron";
import { isWebLink } from "../shared/links.ts";

export { isWebLink };

export function guardNavigation(contents: WebContents, openExternal: (url: string) => void): void {
  const open = (url: string) => isWebLink(url) && openExternal(url);
  contents.on("will-navigate", (event, url) => {
    event.preventDefault();
    open(url);
  });
  contents.setWindowOpenHandler(({ url, postBody }) => {
    if (!postBody) open(url); // a form posted from a reply's frame goes nowhere (T422 Q1200)
    return { action: "deny" };
  });
}
