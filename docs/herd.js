// The herd: tasks wait in a loose herd, the coordinator gathers each one, it runs through plan and build, splits into
// QA and review side by side, and merges. The hero shows it whole and labelled; each lane between sections shows one
// moment of it (gather, split, a guard refusing a task, merge). Decoration only (every canvas is aria-hidden); the page
// reads the same without it. Colours come from the CSS tokens; under prefers-reduced-motion one still frame is drawn.
(() => {
  const still = matchMedia("(prefers-reduced-motion: reduce)");
  const dark = matchMedia("(prefers-color-scheme: dark)");
  const TRAVEL = 9000; // ms for one task's run across a canvas
  const smooth = (t) => t * t * (3 - 2 * t);
  const clamp01 = (t) => Math.min(1, Math.max(0, t));
  const lerp = (a, b, t) => a + (b - a) * t;
  const OFF = 9; // a stage past the right edge: this layout does not draw it
  const colors = {};

  function readColors() {
    const css = getComputedStyle(document.documentElement);
    for (const name of ["ink", "muted", "rule", "accent", "live"]) colors[name] = css.getPropertyValue(`--color-${name}`).trim();
  }

  // Where things sit, as fractions of the canvas width (x) and height (y).
  const LAYOUTS = {
    hero: { herd: [0.04, 0.16], start: 0.3, plan: 0.44, build: 0.56, split: 0.62, merge: 0.86, lens: 0.15, lanes: 0.035, tasks: 12, waiting: 20, labels: true },
    gather: { herd: [0.04, 0.3], start: 0.5, plan: 0.66, build: 0.8, split: OFF, merge: OFF, lens: 0, lanes: 0.08, tasks: 6, waiting: 14 },
    split: { start: -0.02, plan: 0.1, build: 0.2, split: 0.28, merge: 0.76, lens: 0.32, lanes: 0, tasks: 5, waiting: 0 },
    guard: { start: -0.02, plan: OFF, build: OFF, split: OFF, merge: OFF, guard: 0.56, lens: 0, lanes: 0, tasks: 6, waiting: 0 },
    merge: { start: -0.02, plan: OFF, build: OFF, split: 0.02, merge: 0.36, lens: 0.3, lanes: 0, tasks: 5, waiting: 0 },
  };
  for (const L of Object.values(LAYOUTS)) L.end = 1.02;

  function makeTask(L, i, now) {
    return {
      lane: L.lanes ? (i % 5) - 2 : 0,
      refused: !!L.guard && i % 2 === 1,
      begin: now + i * (TRAVEL / L.tasks),
      hx: Math.random(),
      hy: Math.random(),
      seed: Math.random() * 6.28,
    };
  }

  function herdPoint(L, task, now) {
    // a slow wander inside the herd's patch
    const t = now / 2400 + task.seed;
    return [L.herd[0] + (L.herd[1] - L.herd[0]) * task.hx + 0.012 * Math.sin(t), 0.28 + 0.44 * task.hy + 0.02 * Math.cos(t * 1.3)];
  }

  // Where a travelling task is at progress p (0..1): one point, or two while QA and review run side by side.
  function place(L, task, p, now) {
    const yo = task.lane * L.lanes;
    if (L.herd && p < 0.16) {
      const [hx, hy] = herdPoint(L, task, now),
        k = smooth(p / 0.16);
      return [[lerp(hx, L.start, k), lerp(hy, 0.5, k)]];
    }
    const q = L.herd ? (p - 0.16) / 0.84 : p;
    let x = lerp(L.start, L.end, q);
    if (task.refused && x > L.guard) x = 2 * L.guard - x; // turned back at the guard
    if (x < L.split) return [[x, 0.5 + yo * smooth(clamp01((x - L.start) / Math.max(0.05, Math.min(L.plan, 1) - L.start)))]];
    if (x < L.merge) {
      // each lane closes onto the drawn split, so QA and review ride its two curves
      const k = (x - L.split) / (L.merge - L.split),
        bulge = L.lens * Math.sin(Math.PI * k),
        y = 0.5 + yo * (1 - smooth(clamp01(k * 4)));
      return [
        [x, y - bulge],
        [x, y + bulge],
      ];
    }
    return [[x, 0.5]];
  }

  function label(ctx, text, x, y) {
    ctx.fillStyle = colors.muted;
    ctx.font = '500 12px "Red Hat Text", system-ui, sans-serif';
    ctx.textAlign = "center";
    ctx.fillText(text, x, y);
  }

  function drawTrack(ctx, L, w, h) {
    const mid = h / 2,
      lensY = (side, x) => (0.5 + side * L.lens * Math.sin((Math.PI * (x - L.split)) / (L.merge - L.split))) * h;
    ctx.lineWidth = 1;
    ctx.strokeStyle = colors.rule;
    ctx.beginPath();
    ctx.moveTo(Math.max(0, L.start) * w, mid);
    ctx.lineTo(Math.min(L.split, 1) * w, mid);
    if (L.split < 1)
      for (const side of [-1, 1]) {
        ctx.moveTo(L.split * w, mid);
        for (let x = L.split; x <= L.merge + 1e-6; x += 0.005) ctx.lineTo(x * w, lensY(side, x));
      }
    if (L.merge < 1) {
      ctx.moveTo(L.merge * w, mid);
      ctx.lineTo(w, mid);
    }
    ctx.stroke();
    ctx.strokeStyle = colors.muted;
    for (const x of [L.plan, L.build])
      if (x < 1) {
        ctx.beginPath();
        ctx.moveTo(x * w, mid - 7);
        ctx.lineTo(x * w, mid + 7);
        ctx.stroke();
      }
    if (L.merge < 1) {
      ctx.fillStyle = colors.live;
      ctx.beginPath();
      ctx.arc(L.merge * w, mid, 4, 0, 7);
      ctx.fill();
    }
    if (L.guard) {
      ctx.fillStyle = colors.accent;
      ctx.fillRect(L.guard * w - 2, mid - 18, 4, 36);
    }
    if (L.labels) {
      const below = mid + 34,
        mx = (L.split + L.merge) / 2;
      label(ctx, "coordinator", L.start * w, below);
      if (w >= 560) {
        label(ctx, "plan", L.plan * w, below - 10);
        label(ctx, "build", L.build * w, below - 10);
      } // too close on a phone
      label(ctx, "QA", mx * w, lensY(-1, mx) - 14);
      label(ctx, "review", mx * w, lensY(1, mx) + 24);
      label(ctx, "merge", L.merge * w, below - 10);
    }
  }

  function frame(scene, now) {
    const { ctx, L, w, h, tasks, waiting } = scene;
    ctx.clearRect(0, 0, w, h);
    drawTrack(ctx, L, w, h);
    const r = Math.max(3, Math.min(5, w / 180));
    ctx.fillStyle = colors.muted;
    for (const task of waiting) {
      const [x, y] = herdPoint(L, task, now);
      ctx.beginPath();
      ctx.arc(x * w, y * h, r * 0.8, 0, 7);
      ctx.fill();
    }
    for (const task of tasks) {
      if (now < task.begin) continue;
      const p = ((now - task.begin) % TRAVEL) / TRAVEL;
      const points = place(L, task, p, now);
      const x0 = lerp(L.start, L.end, L.herd ? (p - 0.16) / 0.84 : p);
      const merged = points[0][0] > L.merge,
        turned = task.refused && x0 > L.guard;
      ctx.globalAlpha = merged ? 1 - smooth(clamp01((points[0][0] - L.merge) / (L.end - L.merge))) : turned ? 1 - smooth(clamp01((x0 - L.guard) / 0.3)) : 1;
      ctx.fillStyle = merged ? colors.live : turned ? colors.accent : colors.ink;
      for (const [x, y] of points) {
        ctx.beginPath();
        ctx.arc(x * w, y * h, r, 0, 7);
        ctx.fill();
      }
      ctx.globalAlpha = 1;
    }
    if (L.herd) {
      // the coordinator, last so it sits over the tasks it gathers
      const pulse = still.matches ? 0 : 1.5 * Math.sin(now / 700);
      ctx.fillStyle = colors.accent;
      ctx.strokeStyle = colors.accent;
      ctx.beginPath();
      ctx.arc(L.start * w, h / 2, 11 + pulse, 0, 7);
      ctx.fill();
      ctx.beginPath();
      ctx.arc(L.start * w, h / 2, 20 + pulse, 0, 7);
      ctx.stroke();
    }
  }

  const scenes = [];
  let running = false;

  function loop(now) {
    // runs only while a canvas is on screen and motion is wanted; stops itself otherwise
    const live = scenes.filter((s) => s.visible);
    if (still.matches || document.hidden || !live.length) {
      running = false;
      return;
    }
    live.forEach((s) => frame(s, now));
    requestAnimationFrame(loop);
  }
  function wake() {
    if (!running && !still.matches && !document.hidden && scenes.some((s) => s.visible)) {
      running = true;
      requestAnimationFrame(loop);
    }
  }

  function setUp(canvas) {
    const L = LAYOUTS[canvas.dataset.herd] || LAYOUTS.split;
    const ctx = canvas.getContext("2d");
    const now = performance.now();
    const scene = {
      ctx,
      L,
      w: 0,
      h: 0,
      visible: false,
      tasks: Array.from({ length: L.tasks }, (_, i) => makeTask(L, i, now - TRAVEL)), // already under way
      waiting: Array.from({ length: L.waiting }, (_, i) => makeTask(L, i, now)),
    };
    new ResizeObserver(() => {
      const ratio = Math.min(2, devicePixelRatio || 1);
      scene.w = canvas.clientWidth;
      scene.h = canvas.clientHeight;
      canvas.width = Math.round(scene.w * ratio);
      canvas.height = Math.round(scene.h * ratio);
      ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
      frame(scene, performance.now());
    }).observe(canvas);
    new IntersectionObserver(([entry]) => {
      scene.visible = entry.isIntersecting;
      wake();
    }).observe(canvas);
    return scene;
  }

  function start() {
    readColors();
    scenes.push(...[...document.querySelectorAll("canvas[data-herd]")].map(setUp));
    const redraw = () => {
      readColors();
      scenes.forEach((s) => frame(s, performance.now()));
      wake();
    };
    dark.addEventListener("change", redraw);
    still.addEventListener("change", redraw);
    document.addEventListener("visibilitychange", wake);
    if (document.fonts) document.fonts.ready.then(redraw); // the hero's labels, once their font is in
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
  else start();
})();
