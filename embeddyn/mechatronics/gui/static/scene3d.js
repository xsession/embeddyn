// The 3-D view of the machine in the Design workspace, drawn by paint() of render3d.js.
// Bodies come from "scene" parts on the schematic; their pose follows wired signals.
import * as scope from './systree.js';
import { data, on, signalUnit, signalValue, state } from './store.js';
import { apply, BOX, chain, CYL, CYL8, decodeFrame, glassTexture, lathe, loadShapes, mul, paint, patternFor, primBodies, rgb, RX, RY, RZ, S, shapes, T } from './render3d.js';
import { cableBodies } from './cables3d.js';
import { matrixPart } from './ledfx.js';
import { mechPart } from './ledmech.js';
import { extent, frames, moved, solve } from './bodymodel.js';
import { onMeshes, solidBodies } from './bodyshapes.js';
import { drawnAs } from './looks3d.js';
import { newest } from './senses.js';
import { heatScale, showHeat, solidWork } from './solidwork.js';
import { gauges, greatest, loadBodies, loadTable } from './loads3d.js';
import { beamBodies } from './radar3d.js';

const canvas = document.getElementById('scene');
const HOME = { yaw: -0.7, pitch: 0.5, dist: 0.35, target: [0, 0.03, 0] };
const camera = { ...HOME, target: [...HOME.target] };
let framed = '';

// -- bodies ---------------------------------------------------------------------------
let forced = null;               // the value every pin has while a body is drawn for its editor (partforms.js)
/** The bodies of a node that is not on the schematic, as they stand at `value`. */
export function previewBodies(node, value) { forced = value; try { return bodies(node); } finally { forced = null; } }
function angleOf(node, portName) {
  if (forced !== null) return portName === 'heading' ? 0 : forced;
  const port = node.ports.find((p) => p.name === portName);
  if (!port?.signal) return 0;
  const v = Number(signalValue(port.signal) ?? 0);
  const unit = node.settings.unit && node.settings.unit !== 'auto' ? node.settings.unit : signalUnit(port.signal);
  return unit === 'deg' ? (v * Math.PI) / 180 : v;
}
function valueOf(node, portName) {
  if (forced !== null) return forced;
  const port = node.ports.find((p) => p.name === portName);
  return port?.signal ? Number(signalValue(port.signal) ?? 0) : 0;
}

// The picture a display part shows: the latest frame on the signal wired to its `frame` pin (the same events and
// /api/display pictures as the LCD instrument), put on the glass dot for dot; the test pattern until a frame is there.
// A NeoPixel part reads the same kind of frame as the colours of its LEDs, in chain order.
const glass = new Map();        // node id -> {key, texture, chain}
function picture(node, part) {
  const signal = node.ports.find((p) => p.name === 'frame')?.signal, session = state.session;
  // A chain the LEDs workspace lights (leds.js) shows its colours until the firmware sends a frame of its own.
  const preview = part.chain && state.ledPreview?.[node.id];
  const idle = { texture: part.panel ? patternFor(part.id, part.panel) : null, chain: preview || null };
  if (!signal || !session) return idle;
  const now = data.now();
  let last = null;
  for (let i = data.events.length - 1; i >= 0; i--) {
    const e = data.events[i];
    if (e.topic === signal && e.time_seconds <= now + 1e-9) { last = e; break; }
  }
  if (!last) return idle;
  const key = `${session.session}:${signal}:${last.payload?.frame}`;
  let entry = glass.get(node.id);
  if (entry?.key !== key) {
    entry = { key, texture: entry?.texture || idle.texture, chain: entry?.chain || null };
    glass.set(node.id, entry);
    const image = new Image();
    image.onload = () => {
      if (glass.get(node.id) !== entry) return;        // a newer frame overtook this one
      const frame = decodeFrame(image);
      if (part.panel) entry.texture = glassTexture(part.panel, frame);
      else if (part.chain) entry.chain = Array.from({ length: part.chain.leds }, (_, n) => [frame.data[n * 4], frame.data[n * 4 + 1], frame.data[n * 4 + 2]]);
      draw();
    };
    image.src = `/api/display?session=${encodeURIComponent(session.session)}&signal=${encodeURIComponent(signal)}&f=${last.payload?.frame}`;
  }
  return entry;
}

const round = (n, r, from = 0) => Array.from({ length: n + 1 }, (_, k) => { const a = from + (Math.PI - from) * (k / n); return [Math.max(0, Math.sin(a) * r), -Math.cos(a) * 0.5]; });
const ORB = lathe(round(14, 0.5)), BULB = lathe([[0, -0.5], [0.34, -0.5], [0.34, -0.5], ...round(14, 0.5, 0.9).slice(1)]);
const ring = (inside, bevel) => lathe([[inside, -0.5], [0.5 - bevel, -0.5], [0.5, -0.5 + bevel * 4], [0.5, 0.5 - bevel * 4], [0.5 - bevel, 0.5], [inside, 0.5], [inside, 0.5], [inside, -0.5]], 48);
const TYRE = ring(0.38, 0.04), RIM = ring(0.38, 0.01), BOB = lathe([[0, -0.5], [0.44, -0.5], [0.5, -0.3], [0.5, 0.3], [0.44, 0.5], [0, 0.5]], 48);
function bodies(node) {
  const s = node.settings, base = chain(T(Number(s.x || 0), 0, Number(s.z || 0)), RY((Number(s.yaw || 0) * Math.PI) / 180));
  const color = s.color || '#888';
  const out = [];
  const add = (mesh, m, c, emissive = false) => out.push({ mesh, m: mul(base, m), color: rgb(c), emissive });
  /** A thing from the detail kit, its middle where `m` says. Its size is in millimetres. */
  const look = (name, dims, c, m) => { const at = chain(base, m, S(0.001, 0.001, 0.001)); for (const b of drawnAs(name, dims, c)) out.push(b.quad ? { ...b, quad: b.quad.map((p) => apply(at, p)) } : { ...b, m: mul(at, b.m), color: rgb(b.color) }); };
  switch (node.icon) {
    case 'servo': {
      const a = angleOf(node, 'angle'), L = Number(s.length || 0.12);
      look('servo', [40, 41, 20], '#1d2733', T(0, 0.0205, 0));
      look('arm', [L * 1000 + 2, 5, 12], s.color || '#2f6fdf', chain(T(-0.01, 0.0435, 0), RY(-a), T(L / 2 - 0.005, 0, 0)));
      break;
    }
    case 'motor': {
      const a = angleOf(node, 'angle'), R = Number(s.radius || 0.05), y = R + 0.01, shaft = chain(T(0.05, y, 0), RX(a));
      add(BOX, chain(T(0, 0.004, 0), S(0.09, 0.008, 0.07)), '#3b424b');
      for (const x of [-0.034, 0.034]) { add(BOX, chain(T(x * 0.75, (y - 0.02) / 2 + 0.004, 0), S(0.008, y - 0.02, 0.046)), '#4b535e'); for (const z of [-0.028, 0.028]) look('screw', [8, 8, 4], '#c4c9cf', chain(T(x * 1.1, 0.01, z), RX(-Math.PI / 2))); }
      look('motor', [50, 50, 80], color, chain(T(0, y, 0), RY(Math.PI / 2)));
      add(CYL, mul(shaft, chain(RZ(Math.PI / 2), S(0.008, 0.06, 0.008))), '#c9ced4');
      add(RIM, mul(shaft, chain(T(0.03, 0, 0), RZ(Math.PI / 2), S(2 * R, 0.014, 2 * R))), '#8b949f');
      add(CYL, mul(shaft, chain(T(0.03, 0, 0), RZ(Math.PI / 2), S(R * 0.4, 0.02, R * 0.4))), '#5d656f');
      for (let k = 0; k < 5; k++) add(BOX, mul(shaft, chain(T(0.03, 0, 0), RX((k * 2 * Math.PI) / 5), T(0, R * 0.47, 0), S(0.007, R * 0.66, R * 0.16))), '#8b949f');
      add(BOX, mul(shaft, chain(T(0.0375, R * 0.9, 0), S(0.0014, R * 0.16, 0.007))), '#ff5c5c');                       // the mark that shows the turn
      break;
    }
    case 'pendulum': {
      const a = angleOf(node, 'angle') + (Number(s.offset || 0) * Math.PI) / 180, L = Number(s.length || 0.25), H = L + 0.08;
      add(BOX, chain(T(0, 0.005, 0), S(0.12, 0.01, 0.08)), '#3d434c');
      add(BOX, chain(T(0, H / 2 + 0.005, -0.03), S(0.015, H - 0.01, 0.015)), '#59616b');
      add(CYL, chain(T(0, H, -0.03), RX(Math.PI / 2), S(0.026, 0.018, 0.026)), '#4a515b');
      add(CYL, chain(T(0, H, -0.008), RX(Math.PI / 2), S(0.007, 0.036, 0.007)), '#c9ced4');
      const rod = chain(T(0, H, 0), RZ(a));
      add(CYL, mul(rod, chain(RX(Math.PI / 2), S(0.016, 0.011, 0.016))), '#8b949f');
      add(CYL, mul(rod, chain(T(0, -L / 2, 0), S(0.0065, L, 0.0065))), '#c4c9cf');
      add(BOB, mul(rod, chain(T(0, -L, 0), RX(Math.PI / 2), S(0.045, 0.02, 0.045))), color);
      break;
    }
    case 'cart': {
      const x = valueOf(node, 'position'), r = Number(s.wheel_radius || 0.04), heading = angleOf(node, 'heading'), body = chain(T(x, 0, 0), RY(heading));
      add(BOX, mul(body, chain(T(0, r + 0.012, 0), S(0.16, 0.016, 0.1))), color);
      add(BOX, mul(body, chain(T(0, r + 0.0225, 0), S(0.15, 0.005, 0.092))), '#2a2f36');
      look('battery', [62, 18, 40], '#23262c', mul(body, T(-0.036, r + 0.034, 0)));
      look('pcb:cart', [58, 1.6, 52], '#14573a', mul(body, T(0.038, r + 0.0302, 0)));
      look('qfp:MCU:12', [14, 1.8, 14], '#1d2024', mul(body, T(0.034, r + 0.0319, 0)));
      add(ORB, mul(body, chain(T(0.062, 0.012, 0), S(0.024, 0.024, 0.024))), '#c4c9cf');                                // the ball it leans on
      add(BOX, mul(body, chain(T(0.062, 0.02 + (r - 0.016) / 2, 0), S(0.02, Math.max(0.002, r - 0.016), 0.02))), '#2a2f36');
      add(CYL, mul(body, chain(T(0, r, 0), RX(Math.PI / 2), S(0.007, 0.13, 0.007))), '#c9ced4');
      for (const side of [-1, 1]) {
        const wheel = mul(body, chain(T(0, r, side * 0.06), RZ(-x / r), RX(Math.PI / 2)));
        add(TYRE, mul(wheel, S(2 * r, 0.02, 2 * r)), '#1b1d20'); out[out.length - 1].mat = 'rubber';
        add(CYL, mul(wheel, S(r * 0.42, 0.021, r * 0.42)), '#d8dce0');
        for (let k = 0; k < 5; k++) add(BOX, mul(wheel, chain(RY((k * 2 * Math.PI) / 5), T(r * 0.46, 0, 0), S(r * 0.62, 0.012, r * 0.2))), k ? '#c4c9cf' : '#e8703a');      // one spoke shows the turn
      }
      break;
    }
    case 'linear': {
      const stroke = Number(s.stroke || 0.3), x = Math.max(-stroke / 2, Math.min(stroke / 2, valueOf(node, 'position') - stroke / 2)), long = stroke + 0.07;
      add(BOX, chain(T(0, 0.005, 0), S(long, 0.01, 0.05)), '#4b535e');
      add(BOX, chain(T(0, 0.014, 0), S(long, 0.008, 0.008)), '#c4c9cf'); add(BOX, chain(T(0, 0.02, 0), S(long, 0.004, 0.012)), '#c4c9cf');       // the rail
      for (const side of [-1, 1]) add(BOX, chain(T(side * (long / 2 - 0.004), 0.018, 0), S(0.008, 0.026, 0.05)), '#2a2f36');
      const holes = Math.max(2, Math.min(24, Math.round(long / 0.03)));
      for (let k = 0; k < holes; k++) add(CYL8, chain(T(((k + 0.5) / holes - 0.5) * (long - 0.02), 0.0221, 0), S(0.005, 0.0004, 0.005)), '#22262b');
      add(BOX, chain(T(x, 0.0275, 0), S(0.048, 0.017, 0.034)), '#9aa2ab'); add(BOX, chain(T(x, 0.039, 0), S(0.05, 0.006, 0.056)), color);
      for (const a of [-1, 1]) for (const b of [-1, 1]) look('screw', [5, 5, 2.4], '#c4c9cf', chain(T(x + a * 0.017, 0.0432, b * 0.02), RX(-Math.PI / 2)));
      break;
    }
    case 'lamp': {
      const v = valueOf(node, 'value'), th = Number(s.threshold ?? 0.5), level = Math.max(0, Math.min(1, th > 0 && th < 1 ? v : v > th ? 1 : 0));
      add(CYL, chain(T(0, 0.004, 0), S(0.05, 0.008, 0.05)), '#3d434c'); add(CYL, chain(T(0, 0.04, 0), S(0.008, 0.07, 0.008)), '#8b949f'); add(CYL, chain(T(0, 0.08, 0), S(0.03, 0.012, 0.03)), '#c4c9cf');
      const c = rgb(color), dim = c.map((q) => Math.round(40 + (q - 40) * level));
      out.push({ mesh: BULB, m: mul(base, chain(T(0, 0.106, 0), S(0.036, 0.04, 0.036))), color: dim, emissive: level > 0.05, glow: 0.4 + level, mat: 'lens', alpha: 0.86 });
      break;
    }
    case 'bar': {
      const lo = Number(s.minimum ?? 0), hi = Number(s.maximum ?? 1), v = valueOf(node, 'value');
      const hgt = Math.max(0.002, Math.min(1, (v - lo) / (hi - lo || 1)) * 0.2);
      add(BOX, chain(T(0, hgt / 2, 0), S(0.03, hgt, 0.03)), color);
      break;
    }
    case 'part': {                 // a catalog part to scale: the value turns its moving piece or lights its LEDs
      const table = shapes();
      if (!table) { loadShapes().then(draw).catch(() => undefined); break; }
      const part = mechPart(matrixPart(table[s.component], s), s);   // a matrix wired, sized and built by its settings (ledfx.js, ledmech.js)
      if (!part) break;
      const wired = forced !== null || node.ports.find((p) => p.name === 'value')?.signal;
      const slides = part.shape.some((p) => p.m && p.a === 'slide'), moves = part.shape.some((p) => p.m);
      const value = !wired ? 0 : slides ? valueOf(node, 'value') : angleOf(node, 'value');
      const low = Math.min(0, ...part.shape.map((p) => p.p[1] - p.s[1] / 2)), k = 0.001 * Number(s.scale || 1);
      const shown = part.panel || part.chain ? picture(node, part) : null;
      out.push(...primBodies(part.shape, mul(base, T(0, -low * k, 0)), { unit: k, value: moves ? value : 0,
        lit: !wired || moves ? 1 : Math.max(0, Math.min(1, valueOf(node, 'value'))),
        panel: part.panel, texture: shown?.texture, leds: shown?.chain }));
      break;
    }
    case 'model': {                // a body of one's own: what its joints' pins say, in the pins' units
      const now = stands(node), solved = solvedOf(node);
      out.push(...solidBodies(solved, now, base));
      if (forced === null && state.session && node.settings.model?.beam) {      // the beam of an antenna, as its part tells it
        const moves = node.ports.find((p) => p.signal)?.signal, told = moves && newest(`${moves.slice(0, moves.lastIndexOf('.'))}.pattern`);
        if (told) out.push(...beamBodies(node.id, node.settings.model.beam, told.payload, now, base));
      }
      if (solved.cables.length) {
        const cables = cableBodies(node, solved, now, now.values, base, (name) => lifeLeft(node, name));
        out.push(...cables.bodies); out.broken = cables.broken;
      }
      if (solved.lines.length || solved.loads.length || solved.tooth_forces.length) {
        const pins = loadPins(node), box = extent(solved), seen = loadBodies(solved, now, base, pins.read, pins.most, Math.max(...box.low.map((v, k) => box.high[k] - v)) / 1000, forces);
        out.push(...seen.bodies); out.loads = seen.labels;
      }
      for (const work of solved.works) {               // what it makes lies on its table: the sheet it burns, the layers it lays down
        if (work.kind === 'solid') {
          const moves = node.ports.find((p) => p.signal)?.signal, topic = moves ? `${moves.slice(0, moves.lastIndexOf('.'))}.${work.name}` : '';
          out.push(...solidWork(node, work, forced === null && state.session?.session && topic ? newest(topic) : null, topic, base, now, draw));
          continue;
        }
        const texture = workPicture(node, work), under = now[work.rides] || now[''];
        if (texture) out.push({ quad: work.corners.map((c) => apply(base, moved(under, c).map((v) => v / 1000))), texture, lit: true });
        if (texture && work.grid) out.push(...cellBodies(work, texture, base, under));
        const glow = texture && work.kind === 'burn' ? lightOn(node, work) : 0;
        if (glow > 0) {                                // the light of a laser, from the lens down to the sheet
          const tip = apply(base, moved(now[work.tool] || now[''], work.tip).map((v) => v / 1000)), floor = apply(base, moved(under, work.corners[0]).map((v) => v / 1000))[1], tall = tip[1] - floor;
          if (tall > 0) out.push({ mesh: CYL, m: chain(T(tip[0], floor + tall / 2, tip[2]), S(0.0016, tall, 0.0016)), color: [255, 60, 40], emissive: true },
            { mesh: CYL, m: chain(T(tip[0], floor + 0.0006, tip[2]), S(0.007, 0.0012, 0.007)), color: [255, 214, 120], emissive: true });
        }
      }
      break;
    }
    default: break;
  }
  return out;
}
/** The cells of a haptic panel as they stand: their heights are the red in the middle of each in its picture (haptics.py). */
function cellBodies(work, texture, base, under) {
  const [columns, rows, wide, most, dots] = work.grid, [a, b, , d] = work.corners, out = [];
  const image = texture.getContext('2d', { willReadFrequently: true }).getImageData(0, 0, texture.width, texture.height).data;
  for (let r = 0; r < rows; r++) for (let c = 0; c < columns; c++) {
    const k = 4 * ((r * dots + (dots >> 1)) * texture.width + c * dots + (dots >> 1)), tall = Math.max(0, (image[k] - 64) / 190) * most;
    if (tall < 0.05) continue;
    const at = a.map((v, i) => v + (b[i] - v) * (c + 0.5) / columns + (d[i] - v) * (r + 0.5) / rows), spot = apply(base, moved(under, at).map((v) => v / 1000));
    for (const [size, high] of [[1, 0.36], [0.86, 0.64], [0.62, 0.86], [0.32, 1]]) out.push({ mesh: CYL, m: chain(T(spot[0], spot[1] + tall * high / 2000, spot[2]), S(wide * size / 1000, tall * high / 1000, wide * size / 1000)), color: [image[k], image[k + 1], image[k + 2]] });
  }
  return out;
}
/** The light on the work now, in W: what is wired to its pin on the mechanism that moves this body. */
function lightOn(node, work) {
  const moves = node.ports.find((p) => p.signal)?.signal, owner = state.graph?.nodes.find((n) => n.id === moves?.slice(0, moves.lastIndexOf('.')));
  const signal = owner?.ports.find((p) => p.name === `${work.name}_power`)?.signal;
  return forced === null && signal ? Number(signalValue(signal)) || 0 : 0;
}
/** The newest picture of what a machine makes, up to the time that is shown; the one before while it is on its way. Null: nothing made yet. */
const made = new Map();         // node id and work -> {key, session, texture}
function workPicture(node, work) {
  const moves = node.ports.find((p) => p.signal)?.signal, session = state.session?.session;
  if (forced !== null || !moves || !session) return null;
  const signal = `${moves.slice(0, moves.lastIndexOf('.'))}.${work.name}`, last = newest(signal), at = `${node.id}:${work.name}`;
  if (!last) return null;
  let entry = made.get(at);
  const key = `${session}:${last.payload?.frame}`;
  if (entry?.session !== session) made.set(at, entry = { session, key: '', texture: null });
  if (entry.key !== key && !entry.busy) {
    entry.key = key; entry.busy = true;
    const image = new Image();
    image.onload = () => {
      const canvas = Object.assign(document.createElement('canvas'), { width: image.width, height: image.height, smooth: true }), g = canvas.getContext('2d', { willReadFrequently: true });
      g.drawImage(image, 0, 0);
      if (work.kind === 'bead') {                      // where nothing was laid down the bed is seen
        const dots = g.getImageData(0, 0, canvas.width, canvas.height);
        for (let k = 0; k < dots.data.length; k += 4) if (dots.data[k] - dots.data[k + 2] < 40) dots.data[k + 3] = 0;
        g.putImageData(dots, 0, 0);
      }
      Object.assign(entry, { texture: canvas, busy: false }); draw();
    };
    image.onerror = () => { entry.busy = false; };
    image.src = `/api/display?session=${encodeURIComponent(session)}&signal=${encodeURIComponent(signal)}&f=${last.payload?.frame}`;
  }
  return entry.texture;
}
const solvedModels = new Map();       // node id -> {key, solved}: worked out again when the model changes, not for every picture
function solvedOf(node) {
  const key = JSON.stringify(node.settings.model || {});
  let entry = solvedModels.get(node.id);
  if (entry?.key !== key) solvedModels.set(node.id, entry = { key, solved: solve(node.settings.model || {}) });
  return entry.solved;
}
/** Where the joints of a body of one's own stand now. */
function stands(node) {
  const solved = solvedOf(node), values = {};
  for (const j of solved.joints) if (j.drive === 'pin') {
    const port = node.ports.find((p) => p.name === j.id);
    values[j.id] = j.type === 'turn' ? (angleOf(node, j.id) * 180) / Math.PI : valueOf(node, j.id) * (forced === null && port?.signal && signalUnit(port.signal) === 'mm' ? 1 : 1000);
  }
  return Object.defineProperty(frames(solved, values), 'values', { value: values });
}
/** How much of the life of a cable is left, 0 … 1: its mechanism says so on a pin beside those that move the body. Null: not known. */
function lifeLeft(node, name) {
  const moves = node.ports.find((p) => p.signal)?.signal;
  if (forced !== null || !moves || !state.session) return null;
  const left = data.value(`${moves.slice(0, moves.lastIndexOf('.'))}.${name}_left`);
  return left === null || left === undefined ? null : Number(left) / 100;
}
/** The forces and torques of a mechanism, on the pins beside those that move its body. */
function loadPins(node) {
  const moves = node.ports.find((p) => p.signal)?.signal, from = forced === null && moves && state.session ? moves.slice(0, moves.lastIndexOf('.')) : null;
  const read = (pin) => { const v = from === null ? null : data.value(`${from}.${pin}`); return v === null || v === undefined ? null : Number(v); };
  return { read, most: (keys) => (from === null ? null : greatest(keys.map((k) => data.column(`${from}.${k}`)), data.cursor)) };
}
// The button "Forces": arrows with their values, and the table with the greatest of each.
const forcesButton = document.getElementById('scene-forces'), forcesTable = document.getElementById('scene-loads');
let forces = true;
forcesButton?.addEventListener('click', () => { forces = !forces; forcesButton.classList.toggle('on', forces); draw(); });
// The button "Heat": the temperature of what is milled, and its scale.
const heatButton = document.getElementById('scene-heat'), heatBox = document.getElementById('scene-scale');
let warm = false;
heatButton?.addEventListener('click', () => { warm = !warm; showHeat(warm); heatButton.classList.toggle('on', warm); draw(); });
function showScale(nodes) {
  if (!heatButton) return;
  heatButton.hidden = !nodes.some((n) => n.icon === 'model' && solvedOf(n).works.some((w) => w.material));
  const scale = warm && !heatButton.hidden && state.session ? heatScale() : null;
  heatBox.hidden = !scale;
  if (!scale) return;
  const [low, bar, high] = heatBox.children;
  low.textContent = `${scale.low.toFixed(0)} °C`; high.textContent = `${scale.high.toFixed(0)} °C`; bar.style.background = scale.css;
}
function showLoads(nodes) {
  showScale(nodes);
  if (!forcesButton) return;
  const rows = nodes.filter((n) => n.icon === 'model').flatMap((n) => { const pins = loadPins(n); return gauges(solvedOf(n)).map((g) => { const all = g.keys.map(pins.read); return { ...g, now: all.includes(null) ? null : Math.hypot(...all), most: pins.most(g.keys) }; }); });
  forcesButton.hidden = !rows.length; forcesTable.hidden = !rows.length || !forces;
  if (!forcesTable.hidden) loadTable(forcesTable, rows);
}
/** The box around the bodies of one's own as they stand now, in metres; null without any. */
function boxNow(nodes) {
  const own = nodes.filter((n) => n.icon === 'model');
  if (!own.length) return null;
  const low = [Infinity, Infinity, Infinity], high = [-Infinity, -Infinity, -Infinity];
  for (const n of own) {
    const b = extent(solvedOf(n), stands(n)), at = [Number(n.settings.x || 0), 0, Number(n.settings.z || 0)];
    for (let k = 0; k < 3; k++) { low[k] = Math.min(low[k], b.low[k] / 1000 + at[k]); high[k] = Math.max(high[k], b.high[k] / 1000 + at[k]); }
  }
  return { low, high, centre: low.map((v, k) => (v + high[k]) / 2), size: Math.max(...low.map((v, k) => high[k] - v)) };
}
onMeshes(() => draw());

// The camera goes with a machine that walks away; the button "Follow" keeps it where it is.
const follow = document.getElementById('scene-follow');
let following = true, last = null;
follow?.addEventListener('click', () => { following = !following; last = null; follow.classList.toggle('on', following); draw(); });
function goAlong(box) {
  if (follow) follow.hidden = !box;
  if (!box || !following) { last = null; return; }
  if (last) for (const k of [0, 2]) camera.target[k] += box.centre[k] - last[k];
  last = box.centre;
}

function frame(nodes) {
  // Aim at the bodies' centre, far enough back to see all of them.
  Object.assign(camera, { ...HOME, target: [...HOME.target] });
  if (!nodes.length) return;
  const xs = nodes.map((n) => Number(n.settings.x || 0)), zs = nodes.map((n) => Number(n.settings.z || 0));
  const span = Math.max(Math.max(...xs) - Math.min(...xs), Math.max(...zs) - Math.min(...zs));
  const big = nodes.some((n) => ['pendulum', 'cart', 'linear'].includes(n.icon));
  camera.target = [(Math.max(...xs) + Math.min(...xs)) / 2, big ? 0.16 : 0.03, (Math.max(...zs) + Math.min(...zs)) / 2];
  const own = boxNow(nodes);
  const small = nodes.every((n) => n.icon === 'part');          // catalog parts are a few centimetres: come closer
  camera.dist = Math.max(big ? 0.8 : small ? 0.2 : 0.35, span * (small ? 1.25 : 1.6));
  if (small) camera.target[1] = 0.01;
  if (own) { camera.dist = Math.max(camera.dist, 1.7 * own.size); camera.target = nodes.every((n) => n.icon === 'model') ? [...own.centre] : [camera.target[0], Math.max(camera.target[1], own.centre[1]), camera.target[2]]; }
  last = own?.centre || null;
}

// -- rendering -------------------------------------------------------------------------
on('leds', () => draw());
on('scope', () => { framed = ''; draw(); });

/** The bodies that stand on the floor now, and what is written beside them. Also what a camera in the scene sees (camera3d.js). */
export function sceneBodies(nodes) {
  const out = [], labels = [], broken = [], loads = [];
  for (const node of nodes) {
    const mine = bodies(node);
    out.push(...mine); broken.push(...(mine.broken || [])); loads.push(...(mine.loads || []));
    if (node.icon === 'model') { const own = boxNow([node]); labels.push({ text: node.label || node.id, p: [own.centre[0], own.high[1] + 0.02, own.centre[2]] }); continue; }
    const tall = node.icon === 'part' ? ((shapes()?.[node.settings.component]?.size_mm[1] || 30) * Number(node.settings.scale || 1)) / 1000 + 0.015 : 0.17;
    labels.push({ text: node.label || node.id, p: [Number(node.settings.x || 0), tall, Number(node.settings.z || 0)] });
  }
  return { bodies: out, labels: [...labels, ...loads, ...broken.slice(0, 6).map((b) => ({ text: `${b.name} cracked${b.feeds ? `: ${b.feeds} is limp` : ''}`, p: b.p, color: 'rgba(190,30,30,.88)' }))] };
}
export function sceneNodes() {
  const all = (state.graph?.nodes || []).filter((n) => n.kind === 'scene'), some = scope.only(all);
  return some.length ? some : all;                   // a subsystem without a body: the whole machine
}

let painted = '', when = 0;
export function draw() {
  if (!canvas.offsetParent) return;          // hidden tab
  const nodes = sceneNodes(), box = boxNow(nodes), key = nodes.map((n) => `${n.id}:${n.settings.x}:${n.settings.z}`).join('|');
  if (key !== framed) { framed = key; frame(nodes); }
  goAlong(box);
  // called for every picture of the browser: while nothing moves a few a second are enough
  const look = `${warm}|${forces}|${data.now()}|${JSON.stringify(camera)}|${canvas.clientWidth}|${canvas.clientHeight}|${key}`, now = performance.now();
  if (look === painted && now - when < 200) return;
  painted = look; when = now;
  showLoads(nodes);
  const { bodies: all, labels } = sceneBodies(nodes), tile = box && box.size > 0.8 ? 0.5 : 0.1;
  const view = paint(canvas, camera, all, { labels: camera.dist < 0.45 * (box?.size || 0) ? labels.slice(nodes.length) : labels, floor: { size: Math.max(20 * tile, 4 * camera.dist), tile, y: 0, goes: true, color: '#878d95' } });
  if (!view) return;
  const { ctx, project } = view, o = project([0, 0.0005, 0]);
  for (const [v, c, t] of [[[0.05, 0, 0], '#d33', 'x'], [[0, 0.05, 0], '#3a3', 'y'], [[0, 0, 0.05], '#33d', 'z']]) {
    const q = project(v); if (q.z <= 0 || o.z <= 0) continue;
    ctx.strokeStyle = c; ctx.lineWidth = 2; ctx.beginPath(); ctx.moveTo(o.x, o.y); ctx.lineTo(q.x, q.y); ctx.stroke();
    ctx.fillStyle = c; ctx.font = '11px system-ui'; ctx.fillText(t, q.x + 3, q.y);
  }
  if (!nodes.length) {
    ctx.fillStyle = '#334'; ctx.font = '14px system-ui';
    ctx.fillText('Add bodies from "3-D bodies" in the library and wire angle/position signals to them.', 16, 28);
  }
}

// -- camera interaction --------------------------------------------------------------
canvas.addEventListener('mousedown', (ev) => {
  const sx = ev.clientX, sy = ev.clientY, start = { ...camera, target: [...camera.target] };
  const pan = ev.shiftKey || ev.button === 2;
  const move = (m) => {
    const dx = m.clientX - sx, dy = m.clientY - sy;
    if (pan) {
      const s = camera.dist / 600, yaw = camera.yaw;
      camera.target = [start.target[0] - (Math.cos(yaw) * dx) * s, start.target[1] + dy * s, start.target[2] + (Math.sin(yaw) * dx) * s];
    } else {
      camera.yaw = start.yaw - dx * 0.008;
      camera.pitch = Math.max(0.05, Math.min(1.5, start.pitch + dy * 0.006));
    }
  };
  const up = () => { window.removeEventListener('mousemove', move); window.removeEventListener('mouseup', up); };
  window.addEventListener('mousemove', move); window.addEventListener('mouseup', up);
});
canvas.addEventListener('contextmenu', (e) => e.preventDefault());
const farthest = () => Math.max(6, 6 * (boxNow((state.graph?.nodes || []).filter((n) => n.kind === 'scene'))?.size || 0));
canvas.addEventListener('wheel', (e) => { e.preventDefault(); camera.dist = Math.max(0.04, Math.min(farthest(), camera.dist * Math.exp(e.deltaY * 0.001))); }, { passive: false });
canvas.addEventListener('dblclick', () => { framed = ''; });
