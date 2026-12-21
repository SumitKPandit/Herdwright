// A teammate's picture (T501 moved it out of the Team page: the sidebar, the Team page and the team chat draw the same one).
// T505: her own picture, else the face her number draws, else the letter on her colour (`face-look.ts` decides which).
import { element } from "./api.ts";
import { faceLook, type FaceOf } from "./face-look.ts";

const SVG = "http://www.w3.org/2000/svg";
const INK = { stroke: "currentColor", "stroke-width": "4", fill: "none", "stroke-linecap": "round" };
// Each drawing is a list of [tag, attributes] on a 100 x 100 face; the ink is the disc's own text colour, so it reads on any colour.
type Part = [string, Record<string, string>];
const dot = (cx: number, cy: number, rx: number, ry = rx): Part => [
  "ellipse",
  { cx: String(cx), cy: String(cy), rx: String(rx), ry: String(ry), fill: "currentColor" },
];
const line = (d: string, extra: Record<string, string> = {}): Part => ["path", { d, ...INK, ...extra }];
const EYES: Part[][] = [
  [dot(36, 44, 5), dot(64, 44, 5)],
  [line("M30 45 q6 -8 12 0 M58 45 q6 -8 12 0")],
  [dot(36, 44, 4.5, 7), dot(64, 44, 4.5, 7)],
  [line("M30 44 h12 M58 44 h12")],
];
const MOUTHS: Part[][] = [
  [line("M34 64 q16 16 32 0")],
  [line("M38 68 h24")],
  [line("M36 64 q14 6 28 -4")],
  [["path", { d: "M38 62 q12 18 24 0 z", fill: "currentColor" }]],
];
const EXTRAS: Part[][] = [
  [],
  [
    ["circle", { cx: "36", cy: "44", r: "11", ...INK, "stroke-width": "3" }],
    ["circle", { cx: "64", cy: "44", r: "11", ...INK, "stroke-width": "3" }],
    line("M47 44 h6", { "stroke-width": "3" }),
  ],
  [
    ["circle", { cx: "26", cy: "58", r: "5", fill: "currentColor", opacity: ".3" }],
    ["circle", { cx: "74", cy: "58", r: "5", fill: "currentColor", opacity: ".3" }],
  ],
  [
    ...[
      [30, 56],
      [36, 59],
      [64, 59],
      [70, 56],
    ].map(([x, y]): Part => ["circle", { cx: String(x), cy: String(y), r: "1.6", fill: "currentColor", opacity: ".55" }]),
  ],
];

function drawing(eyes: number, mouth: number, extra: number): SVGSVGElement {
  const svg = document.createElementNS(SVG, "svg");
  svg.setAttribute("viewBox", "0 0 100 100");
  svg.setAttribute("aria-hidden", "true");
  for (const [tag, attributes] of [...EYES[eyes], ...MOUTHS[mouth], ...EXTRAS[extra]]) {
    const part = document.createElementNS(SVG, tag);
    for (const [name, value] of Object.entries(attributes)) part.setAttribute(name, value);
    svg.append(part);
  }
  return svg;
}

/** A disc in the teammate's colour: her own picture, else the face her number draws, else her first letter; a colour the
 * browser cannot read, or none, leaves it neutral (the app keeps no list of colours). */
export function face(who: FaceOf, size: "small" | "big"): HTMLElement {
  const look = faceLook(who);
  const disc = element("span", `face ${size}`, look.kind === "letter" ? look.letter : undefined);
  disc.setAttribute("aria-hidden", "true");
  if (look.kind === "picture") {
    disc.classList.add("picture");
    const image = element("img");
    image.src = look.url;
    image.alt = "";
    disc.append(image);
  } else {
    if (look.kind === "drawing") disc.append(drawing(look.eyes, look.mouth, look.extra));
    if (look.colour && CSS.supports("color", look.colour)) disc.style.setProperty("--swatch", look.colour);
  }
  return disc;
}
