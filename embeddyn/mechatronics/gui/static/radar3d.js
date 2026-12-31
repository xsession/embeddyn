// Radar in the 3-D view: the reflector of a dish, the face of an array, aircraft and ships (looks of a shape, see detail3d.js),
// and the beam of an antenna as it is now: a lobe whose length is the gain over 30 dB, side lobes and nulls included.
import { moved } from './bodymodel.js';
import { status } from './gl3d.js';
import { apply, chain, I, lathe, rgb, RX, RY, RZ, S, T } from './render3d.js';

const METAL = { mat: 'metal' }, GLOSS = { mat: 'gloss' };
const range = (n) => Array.from({ length: n }, (_, k) => k), made = new Map();
const once = (key, make) => { if (!made.has(key)) { if (made.size > 60) made.clear(); made.set(key, make()); } return made.get(key); };
const whole = (mesh, color, more = {}, m = I()) => ({ mesh, m, color, ...more });

/** A dish that looks to -z, as wide, high and deep as its box: cut from a paraboloid, so a low one is flatter above and below. */
function reflector([l, h, w], color) {
  const mesh = (back) => once(`dish${l},${h},${w},${back}`, () => {
    const rings = 14, sides = 72, thick = back ? Math.max(2, l * 0.008) : 0, v = [], n = [], f = [], bend = 4 * w / (l * l);
    for (const r of range(rings + 1)) for (const k of range(sides)) {
      const a = (k / sides) * 2 * Math.PI, x = (r / rings) * (l / 2) * Math.cos(a), y = (r / rings) * (h / 2) * Math.sin(a), up = [2 * bend * x, 2 * bend * y, 1], s = Math.hypot(...up) * (back ? 1 : -1);
      v.push([x, y, w / 2 - bend * (x * x + y * y) + thick]); n.push(up.map((c) => c / s));
    }
    for (const r of range(rings)) for (const k of range(sides)) { const j = (k + 1) % sides, q = [r * sides + k, (r + 1) * sides + k, (r + 1) * sides + j, r * sides + j]; f.push(back ? q : q.reverse()); }
    return { v, n, f };
  });
  const rim = once(`rim${l},${h},${w}`, () => {                       // a round edge
    const sides = 72, t = Math.max(3, l * 0.009), v = [], f = [], bend = 4 * w / (l * l);
    for (const k of range(sides)) { const a = (k / sides) * 2 * Math.PI, c = Math.cos(a), s = Math.sin(a), x = l / 2 * c, y = h / 2 * s, z = w / 2 - bend * (x * x + y * y); for (const q of range(8)) { const b = (q / 8) * 2 * Math.PI; v.push([x + c * t * Math.cos(b), y + s * t * Math.cos(b), z + t * Math.sin(b)]); } }
    for (const k of range(sides)) for (const q of range(8)) { const j = (k + 1) % sides, p = (q + 1) % 8; f.push([k * 8 + q, j * 8 + q, j * 8 + p, k * 8 + p]); }
    return { v, f };
  });
  return [whole(mesh(false), color, GLOSS), whole(mesh(true), '#c9cfd4', GLOSS), whole(rim, '#c3c9cf', METAL)];
}
const block = (() => { const v = [], f = [[0, 1, 3, 2], [4, 6, 7, 5], [0, 4, 5, 1], [2, 3, 7, 6], [0, 2, 6, 4], [1, 5, 7, 3]]; for (const x of [-0.5, 0.5]) for (const y of [-0.5, 0.5]) for (const z of [-0.5, 0.5]) v.push([x, y, z]); return { v, f }; })();
const box = (dims, at, color, more = {}, turn = I()) => whole(block, color, more, chain(T(...at), turn, S(...dims)));
/** The face of an array, looking to -z: `n` patches across, as many upwards as fit. */
function patches([l, h, w], color, _text, n) {
  const across = Math.max(1, Math.min(32, Number(n) || 8)), step = l * 0.94 / across, up = Math.max(1, Math.round(h * 0.92 / step)), t = Math.min(step, h * 0.94 / up) * 0.66;
  const mesh = once(`patch${l},${h},${w},${across}`, () => {
    const v = [], f = [];
    for (const i of range(across)) for (const j of range(up)) { const x = (i - (across - 1) / 2) * step, y = (j - (up - 1) / 2) * h * 0.94 / up, k = v.length, z = -w / 2 - 0.6; v.push([x - t / 2, y - t / 2, z], [x + t / 2, y - t / 2, z], [x + t / 2, y + t / 2, z], [x - t / 2, y + t / 2, z]); f.push([k + 3, k + 2, k + 1, k]); }
    return { v, n: v.map(() => [0, 0, -1]), f };
  });
  return [box([l, h, w], [0, 0, 0], color, GLOSS), whole(mesh, '#d9b44a', METAL)];
}
/** A plate from its outline in x and z, `h` thick: wings and fins. */
const wing = (points, h) => { const n = points.length, v = points.flatMap(([x, z]) => [[x, -h / 2, z], [x, h / 2, z]]), all = range(n), area = points.reduce((a, [x, z], i) => { const [p, q] = points[(i + 1) % n]; return a + x * q - p * z; }, 0);
  const f = [...all.map((i) => { const j = (i + 1) % n; return [2 * i, 2 * i + 1, 2 * j + 1, 2 * j]; }), all.map((i) => 2 * i), [...all].reverse().map((i) => 2 * i + 1)]; return { v, f: area > 0 ? f.map((q) => [...q].reverse()) : f }; };
/** An airliner, its nose to -z: as wide as its wings, as long as it is deep. */
function aircraft([l, h, w], color) {
  const d = w * 0.105, tube = once('fuselage', () => lathe([[0, -0.5], [0.16, -0.49], [0.34, -0.46], [0.47, -0.41], [0.5, -0.35], [0.5, 0.18], [0.42, 0.3], [0.22, 0.45], [0, 0.5]].reverse().map(([r, y]) => [r, -y]), 32));
  const half = (s) => [[s * d * 0.3, -w * 0.12], [s * l / 2, w * 0.13], [s * l / 2, w * 0.17], [s * d * 0.3, w * 0.1]], small = (s) => [[0, w * 0.36], [s * l * 0.18, w * 0.45], [s * l * 0.18, w * 0.48], [0, w * 0.45]], at = -h * 0.12, out = [whole(tube, color, GLOSS, chain(RX(-Math.PI / 2), S(d, w, d)))];
  for (const s of [-1, 1]) {
    out.push(whole(once(`w${l},${w},${s}`, () => wing(half(s), d * 0.1)), '#c9d0d6', METAL, T(0, at, 0)), whole(once(`t${l},${w},${s}`, () => wing(small(s), d * 0.07)), '#c9d0d6', METAL, T(0, d * 0.18, 0)));
    out.push(whole(once('engine', () => lathe([[0, -0.4], [0.36, -0.42], [0.5, -0.5], [0.5, 0.1], [0.3, 0.5], [0, 0.5]], 20)), '#56606b', METAL, chain(T(s * l * 0.17, at - d * 0.34, w * 0.005), RX(Math.PI / 2), S(d * 0.46, w * 0.09, d * 0.46))));
  }
  out.push(whole(once(`f${w},${h}`, () => wing([[0, w * 0.33], [h * 0.62, w * 0.47], [h * 0.62, w * 0.5], [0, w * 0.46]], d * 0.08)), '#2f6fdf', GLOSS, chain(T(0, d * 0.3, 0), RZ(Math.PI / 2))));
  out.push(box([d * 0.62, d * 0.12, d * 0.3], [0, d * 0.26, -w * 0.445], '#1b2733', GLOSS));
  return out;
}
/** A freighter, its bow to -z. */
function ship([l, h, w], color) {
  const hull = once(`hull${l},${w}`, () => wing([[-l / 2, w / 2], [-l / 2, -w * 0.26], [-l * 0.3, -w * 0.4], [0, -w / 2], [l * 0.3, -w * 0.4], [l / 2, -w * 0.26], [l / 2, w / 2]], h * 0.34)), low = -h / 2 + h * 0.17, deck = -h / 2 + h * 0.34;
  const out = [whole(hull, color, GLOSS, T(0, low, 0)), whole(hull, '#8e2f2a', {}, chain(T(0, -h / 2 + h * 0.05, 0), S(1.01, 0.3, 1.01))), box([l * 0.86, h * 0.3, w * 0.1], [0, deck + h * 0.15, w * 0.36], '#eef1f3', GLOSS), box([l * 0.7, h * 0.12, w * 0.07], [0, deck + h * 0.36, w * 0.355], '#eef1f3', GLOSS), box([l * 0.71, h * 0.05, w * 0.072], [0, deck + h * 0.36, w * 0.354], '#1b2733', GLOSS),
    box([l * 0.2, h * 0.2, w * 0.05], [0, deck + h * 0.4, w * 0.43], '#d9822b', GLOSS), box([l * 0.03, h * 0.24, l * 0.03], [0, deck + h * 0.52, w * 0.35], '#8d959d', METAL)];
  const colors = ['#2f6fdf', '#b3262e', '#1f7a45', '#d9822b', '#5f7f8c'];
  for (const i of range(5)) for (const j of range(2)) out.push(box([l * 0.38, h * (0.12 + 0.05 * ((i + j) % 3)), w * 0.105], [(j - 0.5) * l * 0.42, deck + h * (0.06 + 0.025 * ((i + j) % 3)), w * (0.22 - i * 0.12)], colors[(i * 2 + j) % 5]));
  return out;
}
/** A horn that opens to -z: its mouth is the box, `text` says how wide and high the throat is of it. Thin walls, so seen from both sides. */
function funnel([l, h, w], color, text) {
  const [a, b] = String(text || '0.3x0.3').split('x').map((v) => Math.max(0.02, Math.min(1, Number(v) || 0.3))), t = Math.max(l, h) * 0.008;
  const mesh = once(`funnel${l},${h},${w},${a},${b}`, () => {
    const ring = (k, x, y, z) => [[-x, -y, z], [x, -y, z], [x, y, z], [-x, y, z]].map((p) => p), v = [...ring(0, l / 2, h / 2, -w / 2), ...ring(1, l / 2 * a, h / 2 * b, w / 2), ...ring(2, l / 2 + t, h / 2 + t, -w / 2), ...ring(3, l / 2 * a + t, h / 2 * b + t, w / 2)], f = [];
    for (const k of range(4)) { const j = (k + 1) % 4; f.push([k, j, 4 + j, 4 + k], [8 + j, 8 + k, 12 + k, 12 + j], [j, k, 8 + k, 8 + j]); }
    return { v, f };
  });
  return [whole(mesh, color, METAL)];
}
export const RADAR = { reflector, patches, aircraft, ship, funnel };
export const RADAR_NAMES = [['reflector', 'Dish, looks to the back'], ['patches::8', 'Antenna array'], ['aircraft', 'Aircraft'], ['ship', 'Ship'], ['funnel:0.3x0.3', 'Horn antenna, opens to the back']];

// -- the beam --------------------------------------------------------------------------------------------------------------------------------
const near = (x, xs, ys) => { if (x <= xs[0]) return ys[0]; let a = 0, b = xs.length - 1; if (x >= xs[b]) return ys[b]; while (b - a > 1) { const m = (a + b) >> 1; if (xs[m] <= x) a = m; else b = m; } return ys[a] + (ys[b] - ys[a]) * (x - xs[a]) / ((xs[b] - xs[a]) || 1); };
const D = Math.PI / 180;
/** The same for an antenna of one's own, whose pattern goes all around: `az` degrees to the right of ahead, `el` up. */
export function around(p, az, el) {
  const n = 360 / p.step, x = (((az + 180) % 360 + 360) % 360) / p.step, y = Math.max(0, Math.min(180, el + 90)) / p.step, i = Math.floor(x), j = Math.min(180 / p.step - 1, Math.floor(y)), a = x - i, b = y - j, v = (q, k) => p.db[q * n + (k % n)];
  return (1 - b) * ((1 - a) * v(j, i) + a * v(j, i + 1)) + b * ((1 - a) * v(j + 1, i) + a * v(j + 1, i + 1));
}
/** dB below its beam that an antenna gives towards (u right, v up), from what it tells (radar/plant.py). */
export function level(p, u, v, ahead = 1) {
  if (p.kind === 'antenna') return around(p, Math.atan2(u, ahead * Math.sqrt(Math.max(0, 1 - u * u - v * v))) / D, Math.asin(Math.max(-1, Math.min(1, v))) / D);
  if (u * u + v * v > 1) return -99;
  if (p.kind === 'dish') return near(Math.asin(Math.min(1, Math.hypot(u, v * p.squeeze))) * 180 / Math.PI, p.off, p.db);
  const line = (list, x) => { const at = (x + 1) / 2 * (list.length - 1), i = Math.min(list.length - 2, Math.floor(at)); return list[i] + (list[i + 1] - list[i]) * (at - i); };
  return line(p.u, u) + line(p.v, v);
}
const HOT = [[24, 15, 61], [84, 15, 109], [149, 27, 105], [207, 60, 77], [243, 112, 40], [251, 170, 32], [250, 238, 120]];
const shade = (t) => { const x = Math.max(0, Math.min(0.9999, t)) * (HOT.length - 1), i = Math.floor(x); return HOT[i].map((c, k) => Math.round(c + (HOT[i + 1][k] - c) * (x - i))); };
const strips = {};                                                    // a beam all around has its antenna inside: one sees through it
function colours(thin) { if (strips[thin]) return strips[thin]; const strip = strips[thin] = Object.assign(document.createElement('canvas'), { width: 256, height: 1 }); strip.smooth = true; const g = strip.getContext('2d'); for (const i of range(256)) { g.fillStyle = `rgba(${shade(i / 255).join(',')},${thin})`; g.fillRect(i, 0, 1, 1); } return strip; }

const lobes = new Map();                                              // node -> {payload, points}: worked out again when the beam changes
/** Of the lobe: points in mm from the antenna, right up out, and how strong. Rings about the beam, close together where it is. */
function shape(p, reach, plain) {
  const [u0, v0] = p.kind === 'array' ? [p.u0, p.v0] : [0, 0], w0 = Math.sqrt(Math.max(0, 1 - u0 * u0 - v0 * v0)), out = [u0, v0, w0], whole = p.kind === 'antenna';
  const side = Math.abs(v0) < 0.9 ? [0, 1, 0] : [1, 0, 0], cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]], unit = (a) => { const s = Math.hypot(...a); return a.map((c) => c / s); };
  const x = unit(cross(side, out)), y = cross(out, x), rings = plain ? 22 : 80, about = plain ? 20 : 60, points = [];
  for (const i of range(rings + 1)) { const t = whole ? (i / rings) * Math.PI : ((i / rings) ** 1.6) * Math.PI * 0.75, c = Math.cos(t), s = Math.sin(t); for (const k of range(about)) { const a = (k / about) * 2 * Math.PI, d = out.map((o, q) => o * c + s * (x[q] * Math.cos(a) + y[q] * Math.sin(a))), r = d[2] <= 0 && !whole ? 0 : Math.max(0, Math.min(1.05, (level(p, d[0], d[1], Math.sign(d[2])) + 30) / 30)); points.push({ p: d.map((q) => q * r * reach), r }); } }
  return { points, rings, about };
}
/** The beam as bodies: `beam` {rides, at, reach} of the body's model, `pattern` what its antenna told last, `now` where its joints stand. */
export function beamBodies(id, beam, pattern, now, base) {
  const plain = !!status().failed;
  let entry = lobes.get(id);
  if (entry?.pattern !== pattern || entry.plain !== plain) lobes.set(id, entry = { pattern, plain, ...shape(pattern, beam.reach || 2000, plain) });
  const frame = now[beam.rides] || now[''], at = beam.at || [0, 0, 0], world = entry.points.map(({ p }) => apply(base, moved(frame, [at[0] + p[0], at[1] + p[1], at[2] - p[2]]).map((v) => v / 1000)));
  const { rings, about, points } = entry, quads = [];
  for (const i of range(rings)) for (const k of range(about)) { const j = (k + 1) % about, q = [i * about + k, (i + 1) * about + k, (i + 1) * about + j, i * about + j]; if (q.some((c) => points[c].r > 0.002)) quads.push(q); }
  const inside = pattern.kind === 'antenna';
  if (plain) return (inside ? quads.filter((q) => (Math.floor(q[0] / about) + q[0] % about) % 2) : quads).map((q) => ({ mesh: { v: q.map((c) => world[c]), f: [[0, 1, 2, 3], [3, 2, 1, 0]] }, m: I(), color: shade(Math.max(...q.map((c) => points[c].r))), emissive: true, alpha: 0.6 }));
  const data = new Float32Array(quads.length * 32), index = new Uint32Array(quads.length * 6);
  quads.forEach((q, n) => {
    const [a, b, c, d] = q.map((k) => world[k]), e = c.map((v, k) => v - a[k]), g = d.map((v, k) => v - b[k]), up = [e[1] * g[2] - e[2] * g[1], e[2] * g[0] - e[0] * g[2], e[0] * g[1] - e[1] * g[0]], s = Math.hypot(...up) || 1;
    q.forEach((k, i) => data.set([...world[k], points[k].r * 0.97 + 0.01, 0.5, ...up.map((v) => v / s)], n * 32 + i * 8));
    index.set([0, 1, 2, 0, 2, 3].map((k) => n * 4 + k), n * 6);
  });
  return [{ tri: { data, index }, texture: colours(inside ? 0.38 : 0.85), lit: true }];
}
