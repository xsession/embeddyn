// What a box of a body looks like: a shape with `looks` is drawn as the thing it stands for, stretched to its box. A servo's
// shaft points along y, at the end of low x. The parts of machines and boards are in detail3d.js. `arduino:<id>` is a part of the catalogue (arduino_parts.py), to scale.
import { DETAIL_NAMES, DETAILS as THINGS } from './detail3d.js';
import { BOX, chain, CYL, CYL8, dressing, lathe, loadShapes, primBodies, rgb, S, shapes, T, mul, apply } from './render3d.js';
import { RADAR, RADAR_NAMES } from './radar3d.js';
import { ROBOT, ROBOT_NAMES } from './robot3d.js';

export const LOOKS = [['', 'as it is'], ['servo', 'Hobby servo'], ['horn', 'Servo horn'], ['controller', 'Robot controller board'], ['battery', 'Lithium battery'], ['camera', 'Camera module'], ['lidar', 'Lidar'], ['tof', 'ToF sensor board'], ['arduino:hc-sr04', 'HC-SR04 ultrasonic sensor'], ['arduino:arduino-nano', 'Arduino Nano'],
  ['arduino:pca9685-servo-driver', 'PCA9685 servo driver']];
const RING = lathe([[0.36, -0.5], [0.5, -0.5], [0.5, -0.5], [0.5, 0.5], [0.5, 0.5], [0.36, 0.5], [0.36, 0.5], [0.36, -0.5]], 28);
const put = (mesh, dims, at, color, more = {}, turn = null) => ({ mesh, m: turn ? chain(T(...at), turn, S(...dims)) : mul(T(...at), S(...dims)), color, ...more });
const box = (dims, at, color, more, turn) => put(BOX, dims, at, color, more, turn), pin = (d, h, at, color, more, turn) => put(d > 5 ? CYL : CYL8, [d, h, d], at, color, more, turn);
const METAL = { mat: 'metal' }, GLOSS = { mat: 'gloss' };

function servo([l, h, w], color) {
  const y = (f) => (f - 0.5) * h, x = -l / 2 + w / 2, out = [], small = l < 30;
  const slab = (a, b, dims, at, c, more) => out.push(box([dims[0], (b - a) * h, dims[1]], [at[0], y((a + b) / 2), at[1]], c, more));
  slab(0, 0.17, [l, w], [0, 0], color); slab(0.175, 0.68, [l, w], [0, 0], color); slab(0.685, 0.86, [l, w], [0, 0], color);                       // the case is made of three
  slab(0.625, 0.68, [l * 1.34, w * 0.95], [0, 0], color);
  for (const [a, b] of small ? [[-1, 0], [1, 0]] : [[-1, -1], [-1, 1], [1, -1], [1, 1]]) out.push(pin(w * 0.24, 0.06 * h, [a * l * 0.605, y(0.655), b * w * 0.25], '#c8a04a', METAL));      // brass bushes
  out.push(pin(w * 0.72, 0.05 * h, [x, y(0.88), 0], color), pin(w * 0.42, 0.05 * h, [x + w * 0.62, y(0.87), 0], color), pin(w * 0.3, 0.12 * h, [x, y(0.94), 0], '#d9b45a', METAL));
  for (const a of [-1, 1]) for (const b of [-1, 1]) out.push(pin(w * 0.13, 0.4, [a * l * 0.44, y(0) - 0.1, b * w * 0.38], '#8d929a', METAL));
  for (const b of [-1, 1]) out.push(box([l * 0.72, h * 0.36, 0.2], [0, y(0.43), b * (w / 2 + 0.05)], small ? '#2b62c9' : '#d9822b', GLOSS), box([l * 0.5, h * 0.09, 0.3], [0, y(0.5), b * (w / 2 + 0.06)], '#f4f1ea'));
  out.push(box([3, 4, Math.min(7, w * 0.5)], [-l / 2 - 1, y(0.1), 0], '#111214', { mat: 'rubber' }));                                             // where the lead comes out
  return out;
}
function horn([l, h]) {
  return [pin(l, h, [0, 0, 0], '#aeb4bd', METAL), pin(l * 0.3, h * 1.5, [0, 0, 0], '#8f959e', METAL), pin(l * 0.14, h * 1.7, [0, 0, 0], '#2a2c30', METAL),
    ...[0, 1, 2, 3].map((k) => pin(l * 0.13, h * 1.25, [Math.cos((k * Math.PI) / 2) * l * 0.34, 0, Math.sin((k * Math.PI) / 2) * l * 0.34], '#3a3d42', METAL))];
}
function battery([l, h, w]) {
  return [box([l * 0.97, h, w], [0, 0, 0], '#23262c', { mat: 'gloss', bevel: 0.0025 }), box([l * 0.62, 0.3, w * 0.8], [l * 0.04, h / 2 + 0.05, 0], '#2f6fdf', GLOSS), ...[-1, 1].map((b) => box([l * 0.62, h * 0.7, 0.3], [l * 0.04, 0, b * (w / 2 + 0.05)], '#2f6fdf', GLOSS)),
    ...[-1, 1].map((b) => box([l * 0.4, h * 0.2, 0.4], [l * 0.04, h * 0.12, b * (w / 2 + 0.08)], '#f2f2f2')), box([l * 0.02, h * 0.9, w * 0.92], [-l / 2 + 0.5, 0, 0], '#d8b13a')];
}
/** A camera on its little board: it looks along y. */
function camera([l, h, w]) {
  const y = -h / 2;
  return [box([l, 1.2, w], [0, y + 0.6, 0], '#17603a'), box([l * 0.36, h * 0.35, l * 0.36], [0, y + 1.2 + h * 0.175, 0], '#16171a'), pin(l * 0.32, h * 0.5, [0, y + 1.2 + h * 0.5, 0], '#1b1c20', GLOSS), put(RING, [l * 0.34, h * 0.14, l * 0.34], [0, h / 2 - h * 0.07, 0], '#0c0d0f', GLOSS),
    pin(l * 0.2, 0.6, [0, h / 2 - h * 0.12, 0], '#25304f', GLOSS), ...[-1, 1].flatMap((a) => [-1, 1].map((b) => pin(2.6, 1.5, [a * l * 0.42, y + 0.7, b * w * 0.42], '#c9a24a', METAL))), box([l * 0.7, 2, 3], [0, y + 2.2, -w * 0.42], '#e9e4d6')];
}
/** A lidar: its base, the head that turns, the window. */
function lidar([l, h, w]) {
  const d = Math.min(l, w);
  return [box([l, h * 0.34, w], [0, -h * 0.33, 0], '#22252a', { bevel: 0.002 }), pin(d * 0.94, h * 0.2, [0, -h * 0.06, 0], '#17181b', GLOSS), pin(d * 0.9, h * 0.22, [0, h * 0.14, 0], '#3a1218', GLOSS), pin(d * 0.94, h * 0.22, [0, h * 0.36, 0], '#1b1d21', GLOSS), pin(d * 0.34, 0.5, [0, h / 2, 0], '#5a6068', METAL)];
}
/** A time-of-flight sensor on its little board: it looks along y. */
function tof([l, h, w]) {
  const y = -h / 2;
  return [box([l, 1.2, w], [0, y + 0.6, 0], '#26348a'), box([6.4, 1.6, 3], [0, y + 2, 0], '#17181b', GLOSS), pin(0.9, 0.2, [-1.8, y + 2.85, 0], '#6a2030', GLOSS), pin(1.4, 0.2, [1.6, y + 2.85, 0], '#6a2030', GLOSS), ...[-1, 1].map((a) => pin(2.2, 1.4, [a * l * 0.38, y + 0.7, -w * 0.34], '#c9a24a', METAL)), ...[-2, -1, 0, 1, 2].map((k) => pin(1.2, 1.5, [k * 2, y + 0.6, w * 0.38], '#d9b45a', METAL))];
}

// -- the controller: one board with the processor, a servo driver, its plugs and the supply -------------------------------------------
const CHANNELS = [1, -1].flatMap((f) => [-1, 1].flatMap((o) => [24, 28, 32, 36].map((x, k) => ({ x: f * x, z: o * 13, n: k === 3 ? 2 : 3 }))));
let copper = null;
/** Its face: solder mask, tracks, pads and print. */
function face() {
  if (copper) return copper;
  const k = 12, c = document.createElement('canvas'), [w, h] = [100 * k, 34 * k];
  c.width = w; c.height = h; c.smooth = true;
  const g = c.getContext('2d'), at = (x, z) => [(x + 50) * k, (z + 17) * k];
  g.fillStyle = '#14573a'; g.fillRect(0, 0, w, h);
  g.strokeStyle = '#1f7550'; g.lineCap = g.lineJoin = 'round';
  const track = (wide, ...points) => { g.lineWidth = wide * k; g.beginPath(); points.forEach((p, i) => g[i ? 'lineTo' : 'moveTo'](...at(...p))); g.stroke(); };
  CHANNELS.forEach(({ x, z, n }, i) => {                                 // from each plug to the driver or the processor, at 45 degrees
    const s = Math.sign(z), lane = 3 + (i % 4) * 0.9, end = n === 3 ? [-16 + ((i % 8) - 3.5) * 0.65, 2.6 * s] : [((i >> 2) - 1.5) * 1.5, 5.4 * s];
    track(0.3, [x, z - 2.5 * s], [x, (lane + 3) * s], [x - Math.sign(x - end[0]) * 2, (lane + 1) * s], [end[0] + Math.sign(x - end[0]) * 1.5, (lane + 1) * s], [end[0], lane * s], end);
  });
  track(3.2, [-40, -3], [-31, -3], [-31, 5]); track(2.6, [-31, 6], [-24, 14], [-6, 15.4]); track(2.6, [-31, -8], [-24, -14.5], [-6, -15.4]);
  for (let i = 0; i < 9; i++) track(0.25, [-11, -2 + i * 0.5], [-6, -2 + i * 0.5]);
  const pad = (x, z, a, b, color = '#d9c07a') => { g.fillStyle = color; const [p, q] = at(x - a / 2, z - b / 2); g.fillRect(p, q, a * k, b * k); };
  for (const { x, z, n } of [...CHANNELS, { x: 44, z: -8, n: 3 }, { x: 44, z: 8, n: 4 }]) for (let j = 0; j < n; j++) { g.fillStyle = '#d9c07a'; g.beginPath(); g.arc(...at(x, z + (j - (n - 1) / 2) * 2.54), 0.95 * k, 0, 7); g.fill(); }
  for (let j = 0; j < 14; j++) for (const s of [-1, 1]) pad(-16 + (j - 6.5) * 0.65, s * 2.9, 0.35, 1.3);
  for (let j = 0; j < 16; j++) for (const s of [-1, 1]) { pad((j - 7.5) * 0.5, s * 5.6, 0.28, 1.3); pad(s * 5.6, (j - 7.5) * 0.5, 1.3, 0.28); }
  for (let j = 0; j < 14; j++) { const x = 16 + (j % 7) * 2.6, z = j < 7 ? -4 : 1; pad(x - 0.6, z, 0.6, 0.9); pad(x + 0.6, z, 0.6, 0.9); }
  g.fillStyle = '#eef3ee'; g.textAlign = 'center'; g.font = `600 ${1.7 * k}px system-ui`;
  const say = (text, x, z, big = 1) => { g.font = `600 ${1.7 * k * big}px system-ui`; g.fillText(text, ...at(x, z)); };
  CHANNELS.forEach(({ x, z, n }, i) => say(n === 3 ? `S${1 + (i >> 2) * 3 + (i % 4)}` : `F${1 + (i >> 2)}`, x, z > 0 ? 8.6 : -7.4));
  say('HEAD', 38.8, -8); say('EYES', 38.8, 9); say('6-8.4 V', -44, 9); say('robot controller', 26, 5.6, 1.1);
  g.strokeStyle = '#eef3ee'; g.lineWidth = 0.18 * k;
  for (const { x, z, n } of CHANNELS) g.strokeRect(...at(x - 1.5, z - n * 1.27 - 0.2), 3 * k, (n * 2.54 + 0.4) * k);
  return (copper = c);
}
function controller([l, h, w]) {
  const x = l / 100, z = w / 34, top = -h / 2 + 1.6, on = (dims, at, color, more) => box(dims, [at[0] * x, top + dims[1] / 2, at[1] * z], color, more), out = [];
  out.push(box([l, 1.6, w], [0, -h / 2 + 0.8, 0], '#14573a', { bevel: 0.0002 }));
  for (const a of [-1, 1]) for (const b of [-1, 1]) out.push(pin(4, 2.5, [a * l * 0.46, -h / 2 - 1.25, b * w * 0.38], '#d4d7dc', METAL), pin(4.6, 1.4, [a * l * 0.46, top + 0.7, b * w * 0.38], '#8b9098'));
  for (const c of [...CHANNELS, { x: 44, z: -8, n: 3 }, { x: 44, z: 8, n: 4 }]) { out.push(on([2.54, 2.5, c.n * 2.54], [c.x, c.z], '#1b1c1f')); for (let j = 0; j < c.n; j++) out.push(box([0.64, 8, 0.64], [c.x * x, top + 4.5, c.z * z + (j - (c.n - 1) / 2) * 2.54], '#d9b45a', { ...METAL, bevel: 0.0001 })); }
  out.push(on([10, 1.4, 10], [0, 0], '#1a1b1e'), on([9.7, 1, 4.4], [-16, 0], '#1a1b1e'), on([7, 4, 7], [-29, 6], '#3b3f45'), on([5, 1.5, 6], [-30, -2], '#1a1b1e'), on([9, 3.2, 7.4], [8, 14.6], '#858a92'), on([3.2, 1, 2.5], [9, -4], '#9a9fa7'), on([4.5, 2, 4.5], [22, -12.5], '#9a9fa7'));
  out.push(pin(0.9, 0.2, [-3.8 * x, top + 1.45, -3.8 * z], '#55595f'), pin(2.6, 1, [22 * x, top + 2.4, -12.5 * z], '#26282c'));
  for (const b of [-12, -4.5]) out.push(pin(7, 9, [-24 * x + (b + 12) * 0.2, top + 4.5, b * z], '#2a2e55', GLOSS), pin(6.6, 0.3, [-24 * x + (b + 12) * 0.2, top + 9.1, b * z], '#8b9098'));
  for (let j = 0; j < 14; j++) out.push(on([1, 0.6, 0.6], [16 + (j % 7) * 2.6, j < 7 ? -4 : 1], j % 3 ? '#b59b74' : '#1d1e21'));
  out.push(on([1.6, 0.7, 0.8], [15, 12], '#39ff6a', { emissive: true, glow: 0.5, light: 0.05, reach: 0.006 }), on([1.6, 0.7, 0.8], [18, 12], '#ffb000', { emissive: true, glow: 0.5, light: 0.04, reach: 0.005 }));
  out.push(on([12, 9, 16], [-39, 0], '#e8b91c'));                          // the supply's socket
  out.push({ quad: [[-l / 2, top + 0.03, -w / 2], [l / 2, top + 0.03, -w / 2], [l / 2, top + 0.03, w / 2], [-l / 2, top + 0.03, w / 2]], texture: face(), lit: true });
  return out;
}

const MADE = { servo, horn, battery, controller, camera, lidar, tof }, DETAILS = { ...THINGS, ...ROBOT, ...RADAR }, kept = new Map();
/** One of detail3d.js or robot3d.js: `kind:what is printed on it:how many`. */
function detail(kind, s) {
  const rest = s.looks.slice(kind.length + 1), [, text, n] = /^(.*?)(?::(\d+))?$/.exec(rest);
  return DETAILS[kind](s.dims, s.color, text, n);
}
/** A thing about its middle, in millimetres: bodies whose colours are words, or null when nobody knows the look. */
export function drawnAs(looks, dims, color) {
  const [kind] = looks.split(':'), key = `${looks}|${dims}|${color}`;
  if (!MADE[kind] && !DETAILS[kind]) return null;
  if (!kept.has(key)) { if (kept.size > 1500) kept.clear(); kept.set(key, MADE[kind] ? MADE[kind](dims, color) : detail(kind, { looks, dims, color })); }
  return kept.get(key);
}
dressing(drawnAs);
/** What the 3-D body editor offers for a shape. */
export const ALL_LOOKS = [...LOOKS, ...DETAIL_NAMES, ...ROBOT_NAMES, ...RADAR_NAMES];
/** A shape as the thing it looks like: bodies for paint(), or null: draw it as it is. `matrix(scale, lift)` is where its box is, in metres. */
export function looksOf(s, matrix, redraw) {
  const [kind, id] = s.looks.split(':');
  if (kind === 'arduino') {
    const table = shapes();
    if (!table) { loadShapes().then(redraw).catch(() => undefined); return null; }
    return table[id] ? primBodies(table[id].shape, matrix([1000, 1000, 1000], -s.dims[1] / 2)) : null;
  }
  const made = drawnAs(s.looks, s.dims, s.color), base = matrix([1, 1, 1]);
  return made && made.map((b) => (b.quad ? { ...b, quad: b.quad.map((p) => apply(base, p)) } : { ...b, m: mul(base, b.m), color: rgb(b.color) }));
}
