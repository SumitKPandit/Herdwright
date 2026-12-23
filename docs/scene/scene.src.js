// The landing page's scene: the same twelve tasks on their own, asking you at any time, or with Herdwright, in three lanes through
// plan, build, QA and review to merged. Both share one grid of four rows, so a switch moves nothing across anything else.
// docs/scene/build.sh bundles this file into docs/scene.js; run it after any change here.
import { PerspectiveCamera, Vector3 } from "three";
import { clamp, colour, ease, flat, group, mix, sheet, slab, span, stage, token } from "./stage.js";

const HEAD = "Piazzolla",
  BODY = '"Hanken Grotesk"';
const N = 12,
  RING = [-6, -2, 2, 6],
  ROWS = [-6.4, -3.55, 0, 6],
  COLS = [-5.25, -1.75, 1.75, 5.25],
  LANES = COLS.slice(1),
  GATE = 4.2,
  CHECKS = [1.85, 3];
const CARD = [3, 0.3, 2.2],
  CHECK = [3, 0.24, 0.98],
  ASK = 0.84,
  STEP = 6.5; // STEP: seconds a card spends per step
const NAMES = [
  "CSV export",
  "Upload progress",
  "Sign-in lockout",
  "Dark theme",
  "Webhook retries",
  "Weekly digest",
  "Search index",
  "Audit log",
  "Invoice PDF",
  "Password reset",
  "Team invites",
  "Date picker",
  "Image resize",
  "Email replies",
  "Rate limits",
  "Usage chart",
];
const PASS_TURN = 0.04; // how long a check takes to turn green
// when QA and review pass, as parts of the step: they run side by side, either may be first, and the gate waits for the later one
const PASS = [
  [0.17, 0.44],
  [0.42, 0.34],
  [0.36, 0.15],
  [0.3, 0.4],
  [0.44, 0.2],
];
// parts of the step: the gate opens and closes over the same span with the same easing, and closes once the card is clear of it
const OPEN = [0.48, 0.6],
  GO = [0.66, 0.88],
  SHUT = [0.86, 0.98];
const HOLD = [7, 13]; // seconds the switch rests on each side while nobody has chosen
// the rim of the 4 by 4 grid: twelve places around an empty middle
const RIM = RING.flatMap((z, r) =>
  COLS.map((x, c) => ({ x, z, dx: [-1.95, -0.65, 0.65, 1.95][c], dz: [-1.75, -0.58, 0.58, 1.75][r], rim: r % 3 === 0 || c % 3 === 0 })),
).filter((s) => s.rim);

let goal = 1; // 0: on their own, 1: with Herdwright
let chosen = false; // until the visitor picks a side, the switch moves by itself
let jump = false,
  scene3d;
const buttons = [...document.querySelectorAll("[data-mode]")];
const press = () => buttons.forEach((b) => b.setAttribute("aria-pressed", String(Number(b.dataset.mode) === goal)));
for (const b of buttons)
  b.addEventListener("click", () => {
    chosen = true;
    goal = Number(b.dataset.mode);
    press();
    if (scene3d?.paused()) ((jump = true), scene3d.draw()); // paused: the switch still answers, without motion
  });
document.querySelector(".switch").hidden = false;
press();

const lines = (words, { w, h, size, weight, color, font, align = "center" }) =>
  sheet(w, h, (c, W, H) => {
    c.fillStyle = color;
    c.font = `${weight} ${size}px ${font}`;
    c.textAlign = align;
    c.textBaseline = "alphabetic";
    const low = c.measureText("H").actualBoundingBoxAscent / 2; // centred by its capitals, not by the font's box
    words.forEach((line, i) => c.fillText(line, align === "center" ? W / 2 : 0, H / 2 + low + (i - (words.length - 1) / 2) * size * 1.06));
  });

// the camera also sees a tile's front side, so its lettering moves down by half of that to look centred
const front = (thick) => thick * 0.245;

function world({ scene }) {
  const c = Object.fromEntries(["tile", "lane", "ask", "ok", "gate"].map((n) => [n, colour(`--s-${n}`)]));
  const ink = token("--s-ink"),
    onTile = token("--s-on-tile"),
    onAsk = token("--s-on-ask");

  const lanes = LANES.map((x) => {
    const m = slab(3.3, 0.08, 15.4, c.lane, 0.04);
    m.position.set(x, 0.04, 0);
    m.castShadow = false;
    return m;
  });
  const steps = [["Plan"], ["Build"], ["Both", "must pass"], ["Merged"]].map((words, i) =>
    flat(
      lines(words, { size: i === 2 ? 62 : 78, weight: 800, color: ink, font: HEAD, w: 3.2, h: 1.9, align: "left" }),
      COLS[0] + 0.15,
      0.03,
      i === 2 ? (CHECKS[0] + CHECKS[1]) / 2 : ROWS[i],
    ),
  );
  // a gate across each lane: two leaves that draw back to the lane's edges before a card moves, so nothing passes over a name
  const leaves = LANES.flatMap((x) => [-1, 1].map((side) => Object.assign(slab(1.65, 0.5, 0.3, c.gate, 0.08), { userData: { x, side } })));
  const you = group(
    slab(2.8, 0.44, 1.8, c.ask, 0.2),
    flat(lines(["You"], { size: 104, weight: 850, color: onAsk, font: HEAD, w: 2.6, h: 1.5 }), 0, 0.23, front(0.44)),
  );
  const maps = NAMES.map((n) => {
    const at = n.lastIndexOf(" ");
    return lines([n.slice(0, at), n.slice(at + 1)], { size: 54, weight: 650, color: onTile, font: BODY, w: 2.9, h: 1.7 }).material.map;
  });
  const tiles = Array.from({ length: N }, () => {
    const name = flat(
      sheet(2.9, 1.7, () => {}),
      0,
      0.16,
      front(CARD[1]),
    );
    return Object.assign(group(slab(...CARD, c.tile.clone(), 0.12), name), { name: "card" });
  });
  // under each task being checked: one plate for QA and one for review; a turning ring while it runs, a tick once it has passed
  const sign = (draw) =>
    sheet(0.8, 0.8, (c, W, H) => {
      Object.assign(c, { strokeStyle: onTile, lineWidth: 10, lineCap: "round", lineJoin: "round" });
      c.translate(W / 2, H / 2);
      c.beginPath();
      draw(c);
      c.stroke();
    });
  const checks = LANES.flatMap((x) =>
    ["QA", "Review"].map((name, which) => {
      const text = flat(lines([name], { size: 58, weight: 750, color: onTile, font: BODY, w: 2, h: 0.9, align: "left" }), -0.3, 0.13, front(CHECK[1]));
      const ring = flat(
        sign((c) => c.arc(0, 0, 21, 0, Math.PI * 1.45)),
        1.02,
        0.13,
        front(CHECK[1]),
      );
      const tick = flat(
        sign((c) => (c.moveTo(-24, 2), c.lineTo(-7, 19), c.lineTo(25, -18))),
        1.02,
        0.13,
        front(CHECK[1]),
      );
      const m = Object.assign(group(slab(...CHECK, c.tile.clone(), 0.1), text, ring, tick), { userData: { x, which } });
      m.position.set(x, 0.2, CHECKS[which]);
      return m;
    }),
  );
  const mark = () =>
    group(slab(ASK, 0.3, ASK, c.ask, 0.14), flat(lines(["?"], { size: 76, weight: 850, color: onAsk, font: HEAD, w: 0.8, h: 0.84 }), 0, 0.16, front(0.3)));
  const asks = RIM.map(mark),
    one = mark();
  scene.add(...lanes, ...steps, ...leaves, you, ...tiles, ...checks, ...asks, one);

  /** Where card i is in the lanes at lane time l: it rests at a step, then moves on; a new task takes its place after the last. */
  const inLane = (i, l) => {
    const p = l / (4 * STEP) + i / N,
      turn = Math.floor(p),
      u = (p - turn) * 4,
      step = Math.floor(u),
      go = ease(span(u - step, ...GO));
    return {
      x: LANES[i % 3],
      z: mix(ROWS[step], ROWS[step + 1] ?? ROWS[3], step < 3 ? go : 0),
      step,
      part: u - step,
      size: ease(span(u, 0, 0.1)) * (1 - ease(span(u, 3.5, 3.6))),
      task: (((turn * N - i) % NAMES.length) + NAMES.length) % NAMES.length,
    };
  };
  const camera = new PerspectiveCamera(16, 1, 1, 200);
  let k = goal,
    before = 0,
    since = 0,
    laneTime = 1.56; // opens on one check passed, the other running, the gate shut

  return {
    camera,
    frame(time) {
      const dt = clamp(time - before, 0, 0.1);
      before = time;
      since ||= time;
      if (!chosen && time - since > HOLD[goal]) ((since = time), (goal = 1 - goal), press());
      k = jump ? goal : clamp(k + (goal ? dt : -dt) / 1.7);
      jump = false;
      if (k === 1) laneTime += dt; // the lanes stand still while cards travel to or from them
      // each thing shrinks away where it was, then grows where it belongs, so nothing ever crosses
      const apart = 1 - ease(span(k, 0, 0.45)),
        joined = ease(span(k, 0.55, 1)),
        here = k > 0.5;

      const at = tiles.map((tile, i) => inLane(i, laneTime));
      tiles.forEach((tile, i) => {
        const own = RIM[i],
          l = at[i],
          [body, name] = tile.children;
        tile.position.set(here ? l.x : own.x, 0.24, here ? l.z : own.z);
        tile.rotation.y = here ? 0 : Math.sin(i * 2.7) * 0.075 + Math.sin(time * 0.8 + i) * 0.012;
        tile.scale.setScalar(Math.max(0.001, here ? joined * l.size : apart));
        tile.visible = tile.scale.x > 0.01;
        name.material.map = maps[l.task];
        body.material.color.lerpColors(c.tile, c.ok, here * (l.step === 3 ? 1 : l.step === 2 ? span(l.part, 0.6, 0.66) : 0));
      });

      for (const m of [...lanes, ...steps, ...leaves]) m.visible = joined > 0.01;
      lanes.forEach((m) => m.scale.set(1, 1, Math.max(0.001, joined)));
      steps.forEach((m) => (m.material.opacity = joined));
      leaves.forEach((m) => {
        const part = at.find((l) => l.x === m.userData.x && l.step === 2)?.part ?? 0;
        const open = ease(span(part, ...OPEN)) * (1 - ease(span(part, ...SHUT)));
        const size = joined * mix(1, 0.08, open);
        m.scale.set(Math.max(0.001, size), 1, 1);
        m.position.set(m.userData.x + m.userData.side * 1.65 * (1 - size / 2), 0.3, GATE);
      });

      checks.forEach((m) => {
        const l = at.find((l) => l.x === m.userData.x && l.step === 2),
          [body, , ring, tick] = m.children;
        const size = l ? joined * ease(span(l.part, 0.02, 0.08)) * (1 - ease(span(l.part, 0.6, 0.66))) : 0;
        const passed = l ? ease(span(l.part, PASS[l.task % PASS.length][m.userData.which], PASS[l.task % PASS.length][m.userData.which] + PASS_TURN)) : 0;
        m.visible = size > 0.01;
        m.scale.setScalar(Math.max(0.001, size));
        body.material.color.lerpColors(c.tile, c.ok, passed);
        ring.rotation.z = -time * 2.6;
        ring.scale.setScalar(Math.max(0.001, 1 - passed));
        tick.scale.setScalar(Math.max(0.001, passed));
      });

      const aside = ease(span(k, 0.3, 0.7));
      you.position.set(mix(0, COLS[0] + 0.02, aside), 0.24, -1.55 * aside);
      you.scale.setScalar(mix(1, 0.92, aside));

      // on their own: any session asks at any time, and the questions queue around you
      asks.forEach((m, i) => {
        const s = RIM[i],
          u = ((time + 5) / 12 + ((i * 5) % N) / N) % 1,
          go = ease(span(u, 0.04, 0.3));
        const size = Math.min(ease(span(u, 0, 0.05)), 1 - ease(span(u, 0.68, 0.73))) * apart;
        // it starts just clear of its own card, on the side facing you
        const reach = Math.min((CARD[0] / 2 + 0.62) / Math.abs(s.x - s.dx), (CARD[2] / 2 + 0.72) / Math.abs(s.z - s.dz));
        m.visible = size > 0.01;
        m.scale.setScalar(Math.max(0.001, size));
        m.position.set(mix(mix(s.x, s.dx, reach), s.dx, go), 0.24, mix(mix(s.z, s.dz, reach), s.dz, go));
      });
      // with Herdwright: one question at a time, from the build in the first lane, while its card rests
      const build = at.find((l) => l.x === LANES[0] && l.step === 1),
        u = build ? build.part : 0;
      const size = Math.min(ease(span(u, 0.06, 0.14)), 1 - ease(span(u, 0.52, 0.6))) * joined;
      one.visible = size > 0.01;
      one.scale.setScalar(Math.max(0.001, size));
      one.position.set(mix(LANES[0], COLS[0] + 1.92, ease(span(u, 0.16, 0.42))), 0.24, -1.75);
    },
    resize(w, h) {
      camera.aspect = w / h;
      const corners = [-7.1, 7.1].flatMap((x) => [-7.7, 7.7].map((z) => new Vector3(x, 0, z)));
      let near = 20,
        far = 160;
      for (let i = 0; i < 24; i++) {
        const d = (near + far) / 2;
        camera.position.set(0, d * 0.9, d * 0.44 + 0.2);
        camera.lookAt(0, 0, 0.2);
        camera.updateProjectionMatrix();
        camera.updateMatrixWorld();
        const fits = corners.every((p) => ((p = p.clone().project(camera)), Math.abs(p.x) < 0.985 && Math.abs(p.y) < 0.97));
        if (fits) far = d;
        else near = d;
      }
    },
  };
}
stage(document.querySelector("[data-scene]"), world, { shadow: 13, fonts: [`800 60px ${HEAD}`, `650 50px ${BODY}`, `750 50px ${BODY}`] }).then(
  (s) => (scene3d = s),
);
