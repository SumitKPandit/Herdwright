// The scene's stage: it draws only while it is seen and not paused, in the page's colours, with slabs and flat text.
import {
  AmbientLight,
  CanvasTexture,
  Color,
  DirectionalLight,
  Group,
  Mesh,
  MeshBasicMaterial,
  MeshLambertMaterial,
  PCFShadowMap,
  PlaneGeometry,
  Scene,
  ShadowMaterial,
  SRGBColorSpace,
  WebGLRenderer,
} from "three";
import { RoundedBoxGeometry } from "three/addons/geometries/RoundedBoxGeometry.js";

export const calm = matchMedia("(prefers-reduced-motion: reduce)");
const used = []; // what the scene holds on the graphics card, freed when it is built again
const pixel = Object.assign(document.createElement("canvas"), { width: 1, height: 1 }).getContext("2d", { willReadFrequently: true });

/** A CSS colour token as sRGB text, whatever colour space it is written in. */
export function token(name) {
  const probe = document.body.appendChild(document.createElement("i"));
  probe.style.color = `var(${name})`;
  pixel.clearRect(0, 0, 1, 1);
  pixel.fillStyle = getComputedStyle(probe).color;
  probe.remove();
  pixel.fillRect(0, 0, 1, 1);
  const [r, g, b] = pixel.getImageData(0, 0, 1, 1).data;
  return `rgb(${r},${g},${b})`;
}
export const colour = (name) => new Color(token(name));

export function slab(w, h, d, color, radius = 0.09) {
  const mesh = new Mesh(new RoundedBoxGeometry(w, h, d, 3, Math.min(radius, h / 2, w / 2, d / 2)), new MeshLambertMaterial({ color }));
  mesh.castShadow = mesh.receiveShadow = true;
  used.push(mesh.geometry, mesh.material);
  return mesh;
}

/** Text drawn on a flat plane. `draw(ctx, w, h)` paints in units of 100 px to one world unit. */
export function sheet(w, h, draw, scale = 2) {
  const canvas = Object.assign(document.createElement("canvas"), { width: w * 100 * scale, height: h * 100 * scale });
  const ctx = canvas.getContext("2d");
  ctx.scale(scale, scale);
  draw(ctx, w * 100, h * 100);
  const map = new CanvasTexture(canvas);
  map.colorSpace = SRGBColorSpace;
  map.anisotropy = 8;
  const mesh = new Mesh(new PlaneGeometry(w, h), new MeshBasicMaterial({ map, transparent: true, depthWrite: false }));
  used.push(mesh.geometry, mesh.material, map);
  return mesh;
}

export function flat(mesh, x, y, z) {
  mesh.rotation.x = -Math.PI / 2;
  mesh.position.set(x, y, z);
  return mesh;
}
export function group(...children) {
  const g = new Group();
  g.add(...children);
  return g;
}

export const clamp = (v, a = 0, b = 1) => Math.min(b, Math.max(a, v));
export const mix = (a, b, t) => a + (b - a) * t;
export const ease = (t) => ((t = clamp(t)) < 0.5 ? 4 * t * t * t : 1 - (-2 * t + 2) ** 3 / 2);
export const span = (t, from, to) => clamp((t - from) / (to - from));

/** Runs `make({scene})` -> `{camera, frame(seconds), resize(w, h)}` on the canvas of `figure`. */
export async function stage(figure, make, { shadow = 14, fonts = [] } = {}) {
  const canvas = figure.querySelector("canvas");
  const button = document.querySelector("[data-pause]");
  const controls = document.querySelectorAll(".switch, [data-pause]");
  await Promise.allSettled(fonts.map((f) => document.fonts.load(f)));
  const renderer = new WebGLRenderer({ canvas, antialias: true, alpha: true, powerPreference: "low-power" });
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = PCFShadowMap;
  let world,
    clock = 3.2, // the moment the still pictures show, so the scene starts where they stand
    last = 0,
    seen = true,
    live = false,
    paused = CHECK, // the build for the still pictures stands still
    raf = 0;

  function build() {
    for (const item of used.splice(0)) item.dispose();
    const scene = new Scene();
    scene.add(new AmbientLight(0xffffff, 1.9));
    const sun = new DirectionalLight(0xffffff, 1.7);
    sun.position.set(-6, 14, 7);
    sun.castShadow = true;
    sun.shadow.mapSize.set(2048, 2048);
    sun.shadow.radius = 5;
    sun.shadow.normalBias = 0.03;
    Object.assign(sun.shadow.camera, { left: -shadow, right: shadow, top: shadow, bottom: -shadow, near: 1, far: 50 });
    scene.add(sun, sun.target);
    const ground = flat(new Mesh(new PlaneGeometry(90, 60), new ShadowMaterial({ opacity: 0.16 })), 0, 0, 0);
    ground.receiveShadow = true;
    used.push(sun, ground.geometry, ground.material);
    scene.add(ground);
    world = { scene, ...make({ scene }) };
    resize();
  }
  function resize() {
    const { width, height } = figure.getBoundingClientRect();
    if (!width || !height) return;
    renderer.setPixelRatio(Math.min(devicePixelRatio, width < 700 ? 2 : 1.75));
    renderer.setSize(width, height, false);
    world.resize(width, height);
    draw();
  }
  function draw() {
    world.frame(clock);
    renderer.render(world.scene, world.camera);
  }
  function tick(now) {
    clock += clamp((now - last) / 1000, 0, 0.05); // a frame's time can be just before the performance.now() that started it
    last = now;
    draw();
    raf = requestAnimationFrame(tick);
  }
  function run() {
    cancelAnimationFrame(raf);
    if (!live || paused || !seen || document.hidden) return;
    last = performance.now();
    raf = requestAnimationFrame(tick);
  }

  /** The running scene with its controls, or the still picture alone. */
  function show(on) {
    live = on;
    figure.classList.toggle("is-live", on);
    controls.forEach((control) => (control.hidden = !on));
    run();
  }
  function pause(on) {
    paused = on;
    button.setAttribute("aria-label", paused ? "Play the animation" : "Pause the animation");
    button.classList.toggle("is-paused", paused);
    run();
  }
  function settle() {
    if (calm.matches) (pause(true), draw());
  }

  build();
  new ResizeObserver(resize).observe(figure);
  new IntersectionObserver(([entry]) => ((seen = entry.isIntersecting), run())).observe(figure);
  document.addEventListener("visibilitychange", run);
  matchMedia("(prefers-color-scheme: dark)").addEventListener("change", build);
  matchMedia(calm.media).addEventListener("change", settle); // its own list: Chrome drops the event of one whose `matches` each frame reads
  canvas.addEventListener("webglcontextlost", () => show(false));
  canvas.addEventListener("webglcontextrestored", () => (draw(), show(true)));
  button.addEventListener("click", () => pause(!paused));
  if (CHECK) window.sceneStill = () => (draw(), canvas.toDataURL("image/webp", 0.86));
  settle();
  show(true);
  return { draw, paused: () => paused };
}
