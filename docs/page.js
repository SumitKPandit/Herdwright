// The 3D scene comes after the page, and only where it can run: with reduced motion, without WebGL2 or without this script
// the still picture stays in its place.
const figure = document.querySelector("[data-scene]");
const still = matchMedia("(prefers-reduced-motion: reduce)").matches || !document.createElement("canvas").getContext("webgl2");
if (!still) addEventListener("load", () => document.body.append(Object.assign(document.createElement("script"), { src: figure.dataset.scene })));
