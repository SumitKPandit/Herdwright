// A teammate's picture (T501 moved it out of the Team page: the sidebar, the Team page and the team chat draw the same one).
import { element } from "./api.ts";

/** A disc in the teammate's colour with their first letter; a colour the browser cannot read, or none, leaves it neutral (the app keeps no list of colours). */
export function face(name: string, colour: string | null | undefined, size: "small" | "big"): HTMLElement {
  const disc = element("span", `face ${size}`, name.slice(0, 1).toUpperCase());
  disc.setAttribute("aria-hidden", "true");
  if (colour && CSS.supports("color", colour)) disc.style.setProperty("--swatch", colour);
  return disc;
}
