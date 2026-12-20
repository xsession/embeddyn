// The parts of a breadboard as 3-D bodies: what stands in the holes, with its real size, in millimetres. Every function
// takes where the legs go and what the part does now (current, position of its control, heat) and returns bodies for paint().
import { BOX, CYL, CYL8, I, RX, RY, RZ, S, T, chain, lathe, mul, rgb, tube } from './render3d.js';

export const MM = 0.001;
export const LED_COLORS = { red: '#f02a1c', green: '#2fd35a', blue: '#2f6bff', yellow: '#ffc61a', white: '#f6f4ff', ir: '#4a3d58' };
const LEAD = '#c9ccd0', BLACK = '#1b1c1f';

// -- building blocks ---------------------------------------------------------------------------------------------------
/** Things in a frame of their own: at (x, y, z) mm, turned by yaw. */
export function frame(out, x = 0, y = 0, z = 0, yaw = 0, tag = {}) {
  const base = chain(T(x * MM, y * MM, z * MM), RY(yaw), S(MM, MM, MM));
  const add = (mesh, m, color, more) => { const body = { mesh, m: mul(base, m), color: typeof color === 'string' ? rgb(color) : color, emissive: false, ...tag, ...more }; out.push(body); return body; };
  const put = (p, turn, s) => chain(T(...p), turn ? chain(RX(turn[0]), RY(turn[1]), RZ(turn[2])) : I(), S(...s));
  return {
    base,
    /** A box of size s whose bottom centre is at p. */
    box: (s, p, color, more = {}) => add(BOX, put([p[0], p[1] + s[1] / 2, p[2]], more.turn, s), color, more),
    /** An upright round of diameter d, height h. */
    round: (d, h, p, color, more = {}) => add(more.fine === false ? CYL8 : CYL, put([p[0], p[1] + h / 2, p[2]], more.turn, [d, h, d]), color, more),
    /** The same lying along x, centred at p. */
    rod: (d, l, p, color, more = {}) => add(CYL, put(p, [0, 0, Math.PI / 2], [d, l, d]), color, more),
    mesh: (mesh, p, color, more = {}) => add(mesh, put(p, more.turn, more.scale || [1, 1, 1]), color, more),
    /** A picture on a face: centre, half-width vector, half-height vector. */
    face: (texture, c, u, v, more = {}) => {
      const at = (a, b) => { const q = c.map((k, i) => k + u[i] * a + v[i] * b); return [0, 1, 2].map((i) => base[i] * q[0] + base[4 + i] * q[1] + base[8 + i] * q[2] + base[12 + i]); };
      out.push({ quad: [at(-1, -1), at(1, -1), at(1, 1), at(-1, 1)], texture, lit: true, ...tag, ...more });
    },
  };
}

const tubes = new Map();
/** A bent wire along points (mm); the mesh is kept, so the same wire costs nothing the next time. */
export function wire(points, diameter, color, more = {}) {
  const key = `${diameter}|${points.map((p) => p.map((v) => v.toFixed(2)).join()).join(' ')}`;
  if (!tubes.has(key)) { if (tubes.size > 900) tubes.clear(); const mesh = tube(points.map((p) => p.map((v) => v * MM)), (diameter / 2) * MM, more.sides || 10); mesh.reach = true; tubes.set(key, mesh); }
  return { mesh: tubes.get(key), m: I(), color: typeof color === 'string' ? rgb(color) : color, emissive: false, points, width: diameter, ...more };
}
/** The points of a smooth bend: straight pieces whose corners are rounded off with radius r. */
export function bent(points, r = 1.2, steps = 5) {
  const out = [points[0]];
  for (let k = 1; k < points.length - 1; k++) {
    const [a, b, c] = [points[k - 1], points[k], points[k + 1]], back = a.map((v, i) => v - b[i]), on = c.map((v, i) => v - b[i]);
    const lb = Math.hypot(...back) || 1, lo = Math.hypot(...on) || 1, q = Math.min(r, lb / 2, lo / 2);
    const p0 = b.map((v, i) => v + (back[i] / lb) * q), p2 = b.map((v, i) => v + (on[i] / lo) * q);
    for (let s = 0; s <= steps; s++) { const t = s / steps; out.push(b.map((v, i) => (1 - t) ** 2 * p0[i] + 2 * t * (1 - t) * v + t * t * p2[i])); }
  }
  out.push(points[points.length - 1]);
  return out;
}

const prints = new Map();
/** Print on a part: lines of text, as a picture with k pixels a millimetre. */
export function print(lines, w, h, { color = '#c8cacc', back = BLACK, size = 1.3, k = 26, bold = false, align = 'center' } = {}) {
  const key = JSON.stringify([lines, w, h, color, back, size, bold, align]);
  if (!prints.has(key)) {
    if (prints.size > 300) prints.clear();
    const canvas = document.createElement('canvas');
    canvas.width = Math.round(w * k); canvas.height = Math.round(h * k);
    const ctx = canvas.getContext('2d');
    ctx.fillStyle = back; ctx.fillRect(0, 0, canvas.width, canvas.height);
    ctx.fillStyle = color; ctx.textAlign = align; ctx.textBaseline = 'middle';
    lines.forEach((text, n) => {
      let px = size * k;
      ctx.font = `${bold ? 'bold ' : ''}${px}px Arial, Helvetica, sans-serif`;
      const wide = ctx.measureText(text).width, room = canvas.width * 0.94;
      if (wide > room) { px *= room / wide; ctx.font = `${bold ? 'bold ' : ''}${px}px Arial, Helvetica, sans-serif`; }
      ctx.fillText(text, align === 'center' ? canvas.width / 2 : k * 0.4, (canvas.height * (n + 0.5)) / lines.length);
    });
    prints.set(key, canvas);
  }
  return prints.get(key);
}

// -- meshes of their own ------------------------------------------------------------------------------------------------
const RESISTOR = lathe([[0, -3.15], [0.95, -3.05], [1.2, -2.6], [1.22, -2.1], [1.02, -1.6], [1.02, 1.6], [1.22, 2.1], [1.2, 2.6], [0.95, 3.05], [0, 3.15]]);
const LENS = lathe([[0, 0], [2.9, 0], [2.9, 0], [2.95, 0.5], [2.9, 1], [2.9, 1], [2.5, 1], [2.5, 1], [2.5, 5.9], [2.4, 6.8], [2.05, 7.6], [1.45, 8.2], [0.75, 8.5], [0, 8.6]], 36);
const DISC = lathe([[0, -0.9], [1.4, -0.85], [2.3, -0.6], [2.7, 0], [2.3, 0.6], [1.4, 0.85], [0, 0.9]], 30);
const GLASS = lathe([[0, -1.9], [0.6, -1.85], [0.92, -1.5], [0.95, -1], [0.95, 1], [0.92, 1.5], [0.6, 1.85], [0, 1.9]], 22);
const BALL = lathe([0, 1, 2, 3, 4, 5, 6, 7, 8].map((k) => [Math.sin((k / 8) * Math.PI) / 2, -Math.cos((k / 8) * Math.PI) / 2]), 14);
const D_SHAPE = (() => {                               // TO-92: a round with its front cut flat
  const n = 22, r = 2.4, cut = 1.25, ring = [];
  for (let i = 0; i <= n; i++) { const a = Math.asin(cut / r) + (i / n) * (Math.PI * 2 - 2 * Math.asin(cut / r) - Math.PI) + 0; ring.push([Math.cos(a) * r, -Math.sin(a) * r]); }
  const v = [], normals = [], f = [], outline = [...ring];
  outline.forEach(([x, z], i) => { const l = Math.hypot(x, z); for (const y of [0, 4.6]) { v.push([x, y, z]); normals.push([x / l, 0, z / l]); } if (i) f.push([2 * i - 2, 2 * i - 1, 2 * i + 1, 2 * i]); });
  const flat = v.length, [a, b] = [outline[0], outline[outline.length - 1]];
  const front = [(b[1] - a[1]), 0, -(b[0] - a[0])], l = Math.hypot(...front), sign = front[2] * a[1] < 0 ? -1 : 1;
  for (const [x, y, z] of [[a[0], 0, a[1]], [a[0], 4.6, a[1]], [b[0], 4.6, b[1]], [b[0], 0, b[1]]]) { v.push([x, y, z]); normals.push(front.map((c) => (c / l) * sign)); }
  f.push([flat, flat + 1, flat + 2, flat + 3]);
  for (const [y, up] of [[0, -1], [4.6, 1]]) { const o = v.length; outline.forEach(([x, z]) => { v.push([x, y, z]); normals.push([0, up, 0]); }); f.push(outline.map((_, i) => o + i)); }
  return { v, n: normals, f, front: sign * Math.sign(front[2]) * Math.abs(a[1]) };
})();
const sleeves = new Map();
const sleeve = (d, h) => {
  const key = `${d}x${h}`, r = d / 2;
  if (!sleeves.has(key)) sleeves.set(key, lathe([[0, 0], [r - 0.4, 0], [r, 0.4], [r, 1.1], [r - 0.35, 1.6], [r, 2.1], [r, h - 0.4], [r - 0.45, h], [r - 0.45, h], [r - 0.6, h - 0.15], [0, h - 0.15]], 36));
  return sleeves.get(key);
};
export const ball = (x, y, z, d, color, more = {}) => ({ mesh: BALL, m: chain(T(x * MM, y * MM, z * MM), S(d * MM, d * MM, d * MM)), color: typeof color === 'string' ? rgb(color) : color, emissive: false, ...more });

const mix = (a, b, t) => a.map((v, k) => Math.round(v + (b[k] - v) * t));
/** A hot part turns brown, a burnt one black. */
const worn = (color, now) => { const c = typeof color === 'string' ? rgb(color) : color; return now.failed ? mix(c, [18, 15, 13], 0.88) : now.heat > 0.5 ? mix(c, [110, 52, 20], Math.min(0.6, (now.heat - 0.5) * 0.9)) : c; };
const lead = (points, tag, d = 0.55) => wire(bent(points), d, LEAD, { mat: 'metal', ...tag });

export function ledColor(part) {
  const text = `${part.spice?.model || ''} ${part.value || ''}`.toLowerCase();
  return Object.keys(LED_COLORS).find((k) => (k === 'ir' ? /ir\d|_ir/.test(text) : text.includes(k))) || 'red';
}

// -- parts with two legs -------------------------------------------------------------------------------------------------
/** now: {lit 0..1, heat, failed, at, on, angle, bands}; a, b: where the legs go in, [x, z]. */
function twoLegs(part, a, b, now, out, tag) {
  const span = Math.hypot(b[0] - a[0], b[1] - a[1]) || 0.01, yaw = Math.atan2(-(b[1] - a[1]), b[0] - a[0]);
  const mx = (a[0] + b[0]) / 2, mz = (a[1] + b[1]) / 2, dir = [(b[0] - a[0]) / span, (b[1] - a[1]) / span];
  const on = (along, y, side = 0) => [mx + dir[0] * along - dir[1] * side, y, mz + dir[1] * along + dir[0] * side];
  const half = span / 2;
  const type = part.type;
  if (type === 'led' || type === 'photodiode') {
    const name = type === 'led' ? ledColor(part) : 'ir', color = rgb(LED_COLORS[name]), base = 4.2;
    out.push(lead([on(-half, -3), on(-half, 1), on(-1.27, base - 1.2), on(-1.27, base + 1)], tag), lead([on(half, -3), on(half, 1), on(1.27, base - 1.2), on(1.27, base + 1)], tag));
    const f = frame(out, mx, base, mz, yaw, tag), lit = now.failed ? 0 : now.lit || 0;
    f.box([0.5, 4.4, 0.5], [-1.0, 0.5, 0], LEAD, { mat: 'metal' });
    f.box([1.6, 3.2, 0.5], [0.7, 0.5, 0], LEAD, { mat: 'metal' });
    if (lit > 0.01) f.mesh(BALL, [0, 4.2, 0], color.map((c) => Math.min(255, c + 60)), { scale: [1.6, 1.6, 1.6], emissive: true, glow: 1 + lit * 2.2 });
    f.mesh(LENS, [0, 0, 0], worn(lit > 0.01 ? color : mix(color, name === 'white' ? [235, 235, 228] : color.map((c) => c * 0.62), 1), now), { mat: 'lens', alpha: now.failed ? 0.9 : lit > 0.01 ? 0.5 + lit * 0.3 : name === 'white' ? 0.35 : 0.55, emissive: lit > 0.01, glow: lit * 0.75, light: lit > 0.02 ? lit : 0, reach: 0.016 });
    return 14;
  }
  if (type === 'electrolytic') {
    const farads = now.number || 1e-5, [d, h] = farads >= 8e-4 ? [10, 16] : farads >= 3e-4 ? [8, 11.5] : farads >= 4e-5 ? [6.3, 11] : [5, 11];
    out.push(lead([on(-half, -3), on(-half, 0.6), on(-1.2, 1.6), on(-1.2, 2.4)], tag), lead([on(half, -3), on(half, 0.6), on(1.2, 1.6), on(1.2, 2.4)], tag));
    const f = frame(out, mx, 2, mz, yaw, tag), can = worn('#20284e', now);
    f.mesh(sleeve(d, h), [0, 0, 0], can, { mat: 'gloss' });
    f.round(d - 1.1, 0.1, [0, h - 0.14, 0], '#cfd2d6', { mat: 'metal' });
    for (const t of [0, Math.PI / 2]) f.box([d - 2.2, 0.06, 0.28], [0, h - 0.06, 0], '#7d8086', { turn: [0, t, 0] });
    for (let k = -2; k <= 2; k++) { const t = k * 0.17; f.box([0.14, h - 2.6, (d / 2) * 0.19], [Math.cos(t) * (d / 2 - 0.02), 2.1, Math.sin(t) * (d / 2 - 0.02)], '#c9cfdd', { turn: [0, -t, 0], bevel: 0 }); }
    f.face(print([now.label || '', part.ref], d * 0.75, h * 0.55, { back: '#20284e', color: '#d6dcee', size: 1.5, bold: true }), [0, h * 0.5, d / 2 + 0.06], [d * 0.36, 0, 0], [0, -h * 0.26, 0]);
    return h + 5;
  }
  if (type === 'capacitor' || type === 'ldr') {
    out.push(lead([on(-half, -3), on(-half, 0.8), on(-1.6, 2.4), on(-1.6, 4.4)], tag), lead([on(half, -3), on(half, 0.8), on(1.6, 2.4), on(1.6, 4.4)], tag));
    const f = frame(out, mx, 6.3, mz, yaw, tag);
    if (type === 'ldr') { f.mesh(DISC, [0, 0, 0], worn('#d9b98a', now), { turn: [Math.PI / 2 - 0.5, 0, 0], scale: [1, 0.8, 1] }); f.face(serpentine(), [0, 0.64, 0.4], [1.9, 0, 0], [0, -1.65, 0.93]); return 12; }
    f.mesh(DISC, [0, 0, 0], worn('#c7812c', now), { mat: 'gloss', turn: [Math.PI / 2, 0, 0] });
    f.face(print([now.code || ''], 3, 1.6, { back: '#c7812c', color: '#2a1a08', size: 1.3, bold: true }), [0, 0.2, 0.905], [1.2, 0, 0], [0, -0.64, 0]);
    return 12;
  }
  if (type === 'motor' || type === 'buzzer') {
    if (type === 'buzzer') {
      out.push(lead([on(-half, -3), on(-half, 1), on(-3.8, 2), on(-3.8, 3)], tag), lead([on(half, -3), on(half, 1), on(3.8, 2), on(3.8, 3)], tag));
      const f = frame(out, mx, 2, mz, yaw, tag);
      f.round(12, 9, [0, 0, 0], BLACK, { mat: 'plastic', bevel: 0.0007 }); f.round(2.6, 0.1, [0, 8.98, 0], '#050505', { mat: 'matte' });
      f.face(print(['+'], 2, 2, { size: 2, bold: true }), [-3.8, 9.03, 0], [0.9, 0, 0], [0, 0, 0.9]);
      if (now.sound) f.round(13 + (now.phase % 1) * 9, 0.1, [0, 10, 0], '#7fd6ff', { alpha: 0.25 * (1 - (now.phase % 1)), mat: 'lens' });
      return 15;
    }
    const [x, z] = now.place || [mx, 60], f = frame(out, x, -8.5, z, 0, tag);                  // it lies on the desk beside the board
    out.push(wire(curve([a[0], 0.5, a[1]], [x - 14.6, 4.5, z - 4], 14), 1.2, '#d12b2b', tag), wire(curve([b[0], 0.5, b[1]], [x - 14.6, 4.5, z + 4], 18), 1.2, '#1d1d1f', tag),
      lead([[a[0], -3, a[1]], [a[0], 1.2, a[1]]], tag), lead([[b[0], -3, b[1]], [b[0], 1.2, b[1]]], tag));
    f.rod(20, 25, [0, 10, 0], worn('#c4c8cc', now), { mat: 'metal', bevel: 0.0015 }); f.rod(6, 2.4, [13.4, 10, 0], '#c4c8cc', { mat: 'metal' }); f.rod(17.5, 2.4, [-13, 10, 0], '#e8e6dd'); f.rod(2, 8, [17, 10, 0], '#b9bdc1', { mat: 'metal' });
    f.rod(6, 4, [19.6, 10, 0], '#e2412f', { mat: 'gloss' });
    const turn = now.angle || 0, blades = 4, fast = Math.min(0.9, Math.abs(now.speed || 0) / 300);
    for (let k = 0; k < blades; k++) { const t = turn + (k / blades) * Math.PI * 2; f.box([0.9, 14, 5.5], [19.6, 10 + Math.cos(t) * 8.6 - 7, Math.sin(t) * 8.6], '#e2412f', { turn: [t, 0.35, 0], mat: 'gloss', ...(fast > 0.3 ? { alpha: 1 - fast * 0.75 } : {}) }); }
    if (fast > 0.3) f.rod(32, 0.8, [19.6, 10, 0], '#e2412f', { alpha: fast * 0.28, mat: 'lens' });
    f.box([24, 2, 16], [0, 0, 0], '#2b2e33');
    return 26;
  }
  // lying on the board when there is room, else upright with one leg bent over
  const long = type === 'diode' || type === 'resistor' ? 6.4 : 7.2, flat = span >= long + 1, f0 = { resistor: RESISTOR, diode: GLASS }[type];
  const centre = flat ? on(0, 1.75) : on(-half, 5.2), y0 = centre[1];
  if (flat) out.push(lead([on(-half, -3), on(-half, y0), on(-2.5, y0)], tag), lead([on(half, -3), on(half, y0), on(2.5, y0)], tag));
  else out.push(lead([on(-half, -3), on(-half, 2.6)], tag), lead([on(-half, 7.5), on(-half, 10), on(half, 10), on(half, -3)], tag));
  const f = frame(out, centre[0], y0, centre[2], yaw, tag), turn = flat ? [0, 0, Math.PI / 2] : [Math.PI, 0, 0];      // the meshes stand along y; their start is at leg a
  const band = (t, w, r, color, more = {}) => (flat ? f.rod(r * 2, w, [t, 0, 0], color, { bevel: 0.00008, ...more }) : f.round(r * 2, w, [0, t - w / 2, 0], color, { bevel: 0.00008, ...more }));
  if (type === 'resistor') {
    f.mesh(f0, [0, 0, 0], worn('#d8bb87', now), { turn, mat: 'gloss' });
    (now.bands || []).forEach((c, k) => band([-2.35, -1.05, -0.1, 2.35][k], k === 0 || k === 3 ? 0.62 : 0.5, k === 0 || k === 3 ? 1.245 : 1.045, worn(c, now), { mat: 'gloss' }));
  } else if (type === 'diode') {
    const signal = /4148|914/.test(part.spice?.model || '');
    if (signal) { f.mesh(GLASS, [0, 0, 0], worn('#c8591e', now), { turn, mat: 'lens', alpha: 0.72 }); band(0, 1.6, 0.5, '#8a8f94'); band(1.2, 0.6, 0.97, '#151515'); }
    else { band(0, 5, 1.35, worn('#1a1a1c', now)); band(1.7, 0.7, 1.37, '#c9ccd0'); }
  } else if (type === 'inductor') {
    f.mesh(RESISTOR, [0, 0, 0], worn('#4f9a5a', now), { turn, scale: [1.5, 1.1, 1.5], mat: 'gloss' });
    (now.bands || []).forEach((c, k) => band([-2.4, -1.1, -0.1, 2.4][k], 0.55, k === 0 || k === 3 ? 1.86 : 1.56, c, { mat: 'gloss' }));
  } else {
    band(0, 8, 2, worn({ ammeter: '#c79d16', behavioral: '#5b2a86' }[type] || '#6f7780', now));
    if (flat) f.face(print([part.ref], 6, 2, { back: { ammeter: '#c79d16', behavioral: '#5b2a86' }[type] || '#6f7780', color: '#fff', size: 1.5, bold: true }), [0, 2.02, 0], [2.6, 0, 0], [0, 0, 0.8]);
  }
  return flat ? 6 : 12;
}

let squiggle = null;
function serpentine() {
  if (squiggle) return squiggle;
  const c = squiggle = document.createElement('canvas'); c.width = c.height = 128;
  const ctx = c.getContext('2d'); ctx.lineWidth = 9; ctx.lineCap = ctx.lineJoin = 'round'; ctx.strokeStyle = '#c2401f';
  ctx.beginPath();
  for (let k = 0; k < 6; k++) { const x = 20 + k * 17.6; if (k % 2) { ctx.lineTo(x, 100); ctx.lineTo(x, 28); } else { if (!k) ctx.moveTo(x, 28); else ctx.lineTo(x, 28); ctx.lineTo(x, 100); } }
  ctx.stroke();
  return c;
}

// -- everything else -------------------------------------------------------------------------------------------------------
function threeLegs(part, pts, now, out, tag) {
  const order = [...pts].sort((p, q) => p[0] - q[0] || p[1] - q[1]), mid = order[Math.min(1, order.length - 1)], power = part.type.endsWith('_power');
  const model = (part.spice?.model || '').replace(/^Q(?=2N)|^N(?=2N)/, '');
  if (power) {
    order.forEach((p, k) => { const x = mid[0] + (k - 1) * 2.54; out.push(wire(bent([[p[0], -3, p[1]], [p[0], 1.5, p[1]], [x, 4, mid[1]], [x, 7, mid[1]]]), 0.8, LEAD, { mat: 'metal', ...tag })); });
    const f = frame(out, mid[0], 6.6, mid[1], 0, tag);
    f.box([10, 9.2, 4.4], [0, 0, 0.6], worn(BLACK, now), { bevel: 0.0004 });
    f.box([10, 15.6, 1.3], [0, 0, -1.7], '#b9bdc2', { mat: 'metal' });
    f.rod(3.7, 1.36, [0, 12.6, -1.7], '#23262a', { turn: undefined });
    out[out.length - 1].m = chain(f.base, T(0, 12.6, -1.7), RX(Math.PI / 2), S(3.7, 1.36, 3.7));
    f.face(print([model || part.type, part.ref], 9, 6, { size: 1.7, bold: true }), [0, 4.8, 2.83], [4.2, 0, 0], [0, -2.8, 0]);
    return 26;
  }
  order.forEach((p, k) => { const x = mid[0] + (k - 1) * 1.27; out.push(lead([[p[0], -3, p[1]], [p[0], 1.2, p[1]], [x, 3.6, mid[1]], [x, 5.2, mid[1]]], tag)); });
  const f = frame(out, mid[0], 4.8, mid[1], 0, tag);
  f.mesh(D_SHAPE, [0, 0, 0], worn(part.type === 'phototransistor' ? '#31343c' : BLACK, now), part.type === 'phototransistor' ? { mat: 'gloss' } : {});
  f.face(print([model.slice(0, 8) || part.type, part.ref], 3.6, 3, { size: 1.15 }), [0, 2.4, D_SHAPE.front + 0.03], [1.7, 0, 0], [0, -1.5, 0]);
  return 14;
}

function chip(part, pts, now, out, tag, name) {
  const xs = pts.map((p) => p[0]), zs = pts.map((p) => p[1]), x0 = Math.min(...xs), x1 = Math.max(...xs), z0 = Math.min(...zs), z1 = Math.max(...zs);
  const cx = (x0 + x1) / 2, cz = (z0 + z1) / 2, l = Math.max(x1 - x0 + 2.3, 5), two = z1 - z0 > 2, d = two ? z1 - z0 - 1.3 : 6.3;
  const f = frame(out, cx, 0.9, two ? cz : cz - 0, 0, tag);
  f.box([l, 3.3, d], [0, 0, 0], worn('#202225', now), { bevel: 0.00035 });
  f.round(1.7, 0.1, [-l / 2 + 0.1, 3.23, 0], '#0c0d0e'); f.round(0.9, 0.06, [-l / 2 + 1.6, 3.27, d / 2 - 1.2], '#0f1011');
  f.face(print([name || part.spice?.model || part.ref, part.ref], Math.max(l - 4, 3), d * 0.6, { back: '#202225', size: 1.6 }), [0.5, 3.33, 0], [Math.max(l - 4, 3) / 2, 0, 0], [0, 0, d * 0.3]);
  for (const p of pts) {
    const side = p[1] > cz ? 1 : -1;
    out.push({ mesh: BOX, m: chain(T(p[0] * MM, 1.5 * MM, p[1] * MM), S(1.4 * MM, 2.4 * MM, 0.28 * MM)), color: rgb(LEAD), mat: 'metal', bevel: 0.0001, emissive: false, ...tag },
      { mesh: BOX, m: chain(T(p[0] * MM, -1.2 * MM, p[1] * MM), S(0.5 * MM, 3.4 * MM, 0.27 * MM)), color: rgb(LEAD), mat: 'metal', bevel: 0.0001, emissive: false, ...tag },
      { mesh: BOX, m: chain(T(p[0] * MM, 2.6 * MM, (p[1] - side * 0.45) * MM), S(1.4 * MM, 0.28 * MM, 1.1 * MM)), color: rgb(LEAD), mat: 'metal', bevel: 0.0001, emissive: false, ...tag });
  }
  return 9;
}

const centreOf = (pts) => [pts.reduce((a, p) => a + p[0], 0) / pts.length, pts.reduce((a, p) => a + p[1], 0) / pts.length];
const pinsDown = (pts, out, tag, top = 1) => pts.forEach((p) => out.push(lead([[p[0], -3, p[1]], [p[0], top, p[1]]], tag, 0.7)));

const SEGMENTS = { a: [0, -6.4, 0], b: [3.5, -3.3, 1], c: [3.5, 3.3, 1], d: [0, 6.4, 0], e: [-3.5, 3.3, 1], f: [-3.5, -3.3, 1], g: [0, 0, 0] };

/** The bodies of a part that stands in holes. pts: where its legs go in, [x, z] mm. Returns how high a label goes. */
export function partBodies(part, pts, now, out, tag) {
  const type = part.type;
  if (!pts.length) return 0;
  if (pts.length === 2 && type !== 'switch') return twoLegs(part, pts[0], pts[1], now, out, tag);
  if (['npn', 'pnp', 'phototransistor', 'nmos', 'pmos', 'nmos_power', 'pmos_power', 'jfet'].includes(type)) return threeLegs(part, pts, now, out, tag);
  const [cx, cz] = centreOf(pts), control = { ...tag, control: true };
  if (type === 'button') {
    pinsDown(pts, out, tag);
    const f = frame(out, cx, 0.4, cz, 0, tag), c = frame(out, cx, 0.4, cz, 0, control), down = now.on ? 0.55 : 0;
    f.box([6.2, 3.3, 6.2], [0, 0, 0], '#1b1c1e'); f.box([6, 0.25, 6], [0, 3.2, 0], '#c3c7cb', { mat: 'metal' });
    for (const a of [-1, 1]) for (const b of [-1, 1]) f.round(0.9, 0.12, [a * 2.3, 3.42, b * 2.3], '#17181a');
    c.round(3.5, 2.2, [0, 3.3 - down, 0], '#d4382c', { mat: 'gloss', bevel: 0.0004 });
    return 11;
  }
  if (type === 'slide_switch') {
    pinsDown(pts, out, tag);
    const f = frame(out, cx, 0.4, cz, 0, tag), c = frame(out, cx, 0.4, cz, 0, control);
    f.box([8.6, 4, 4.2], [0, 0, 0], '#c3c7cb', { mat: 'metal' }); f.box([5.2, 0.1, 1.9], [0, 3.96, 0], '#0d0e0f');
    c.box([2, 3.4, 1.8], [now.on ? 1.4 : -1.4, 3.4, 0], '#202124');
    return 12;
  }
  if (type === 'potentiometer') {
    pinsDown(pts, out, tag, 2);
    const f = frame(out, cx, 1.2, cz - 2.2, 0, tag), c = frame(out, cx, 1.2, cz - 2.2, 0, control), t = ((now.at ?? 0.5) - 0.5) * (Math.PI * 1.5);
    f.box([9.6, 6, 10.6], [0, 0, 0], '#2a4f8f', { mat: 'gloss' }); f.round(7, 0.8, [0, 6, 0], '#c3c7cb', { mat: 'metal' });
    c.round(9, 8, [0, 7, 0], '#1d1e21', { mat: 'plastic', bevel: 0.0007 });
    for (let k = 0; k < 18; k++) { const q = t + (k / 18) * Math.PI * 2; c.box([0.5, 6.6, 0.5], [Math.sin(q) * 4.5, 7.2, -Math.cos(q) * 4.5], '#1d1e21', { turn: [0, -q, 0] }); }
    c.box([0.7, 0.2, 3.6], [Math.sin(t) * 2.2, 14.9, -Math.cos(t) * 2.2], '#f2f2ee', { turn: [0, -t, 0] });
    return 24;
  }
  if (type === 'seg7') {
    pinsDown(pts, out, tag);
    const f = frame(out, cx, 0.6, cz, 0, tag), currents = now.currents || {};
    f.box([12.6, 8, 19], [0, 0, 0], '#e9e8e2'); f.box([12.2, 0.12, 18.6], [0, 7.96, 0], '#26282b', { mat: 'gloss' });
    const on = (name) => Math.min(1, Math.sqrt(Math.max(0, currents[name] || 0) / 0.012));
    const segment = (name, s, p, turn) => {
      const lit = now.failed ? 0 : on(name);
      f.box(s, p, lit > 0.05 ? [255, 60 + lit * 40, 36] : [92, 74, 70], { turn, emissive: lit > 0.05, glow: lit * 1.3, light: lit * 0.16, reach: 0.008, bevel: 0.0003 });
    };
    for (const [name, [x, z, up]] of Object.entries(SEGMENTS)) segment(name, up ? [1.2, 0.2, 5.2] : [5.4, 0.2, 1.2], [x - z * 0.14, 8.05, z], up ? [0, -0.14, 0] : undefined);
    segment('dp', [1.4, 0.2, 1.4], [5.1, 8.05, 7], undefined);
    return 17;
  }
  return chip(part, pts, now, out, tag, { timer555: 'NE555P', opamp: 'LM358P', gate: 'SN74HC00N' }[type]);
}

// -- wires ----------------------------------------------------------------------------------------------------------------
/** A jumper from a to b (mm): straight up out of the hole, over, and straight down; `lift` is how high it goes. */
export function curve(a, b, lift, side = 0) {
  const n = 18, out = [], dx = b[0] - a[0], dz = b[2] - a[2], l = Math.hypot(dx, dz) || 1, sx = (-dz / l) * side, sz = (dx / l) * side;
  const p1 = [a[0] + sx, a[1] + lift * 1.33, a[2] + sz], p2 = [b[0] + sx, b[1] + lift * 1.33, b[2] + sz];
  for (let k = 0; k <= n; k++) {
    const t = k / n, u = 1 - t;
    out.push([0, 1, 2].map((i) => u ** 3 * a[i] + 3 * u * u * t * p1[i] + 3 * u * t * t * p2[i] + t ** 3 * b[i]));
  }
  return out;
}

// -- what stands beside the board -----------------------------------------------------------------------------------------------
/** A module on the desk: {bodies pushed, jacks: {pin: [x, y, z]}}. now: {volts, amps, text} for the display. y is the desk. */
/** A schematic part on the bench (gui/bench.py), in mm: its width and depth by kind and the number of pins. */
export function benchSize(part) {
  const n = part.pins?.length || 0, base = { board: [64, 46], plant: [52, 44], device: [34, 26] }[part.type] || [40, 30];
  return [Math.max(base[0], n * 5.08 + 10), base[1]];
}

/** A schematic part on the bench: an MCU board, a breakout, a plant or an instrument box, with a pin header in front. */
function benchBodies(part, x, z, y, out, tag) {
  const f = frame(out, x, y, z, 0, tag), jacks = {}, [w, d] = benchSize(part), n = part.pins.length;
  const colour = { board: '#1d5fa8', device: '#1f6b3b', plant: '#4a4f57', instrument: '#d9dbd6', source: '#d9dbd6', bus: '#6b3fa0' }[part.type] || '#555a60';
  let top;
  if (part.type === 'board' || part.type === 'device' || part.type === 'bus') {
    for (const a of [-1, 1]) for (const b of [-1, 1]) f.round(3, 8, [a * (w / 2 - 3), 0, b * (d / 2 - 3)], '#c9ccd0', { mat: 'metal' });
    f.box([w, 1.6, d], [0, 8, 0], colour, { bevel: 0.0004 });
    const chip = part.type === 'board' ? 14 : 7;
    f.box([chip, 1.6, chip], [-w / 2 + chip / 2 + 6, 9.6, -2], '#15161a', { mat: 'gloss' });
    if (part.type === 'board') { f.box([9, 3.2, 7], [w / 2 - 7, 9.6, -d / 2 + 4.5], '#c9ccd0', { mat: 'metal' }); f.box([4, 1.2, 3], [w / 2 - 18, 9.6, -d / 2 + 4], '#e8e4d6'); }
    f.face(print([part.ref, part.model || ''], 34, 9, { back: colour, color: '#f2f2ee', size: 3, bold: true }), [chip / 2 + 4, 9.65, -d / 2 + 6], [w / 2 - chip / 2 - 8, 0, 0], [0, 0, 4.5]);
    top = 9.6;
  } else {
    f.box([w, 24, d], [0, 0, 0], colour, { bevel: 0.0014 });
    if (part.type === 'plant') { f.rod(16, 24, [0, 34, 0], '#7a7f86', { mat: 'metal' }); f.rod(3, 10, [17, 34, 0], '#c9ccd0', { mat: 'metal' }); }
    else f.box([w * 0.55, 9, 0.6], [-w * 0.15, 11, d / 2], '#0c1410', { mat: 'gloss' });
    f.face(print([part.ref], 40, 5, { back: colour, color: part.type === 'plant' ? '#f2f2ee' : '#23262a', size: 3.2, bold: true }), [0, 24.05, 0], [w * 0.4, 0, 0], [0, 0, 2.5]);
    top = 24;
  }
  part.pins.forEach((pin, i) => {                    // a pin header along the front edge, one pin for each wired signal
    const px = (i - (n - 1) / 2) * 5.08, pz = d / 2 - 2.5;
    f.box([2.54, 2.5, 2.54], [px, top, pz], '#141517');
    f.box([0.64, 6, 0.64], [px, top, pz], '#d0b060', { mat: 'metal', terminal: `m:${part.id}:${pin.name}` });
    jacks[pin.name] = [x + px, y + top + 6, z + pz];
  });
  return { jacks, top: y + top + (part.type === 'plant' ? 44 : 14) };
}

export function moduleBodies(part, x, z, y, now, out, tag) {
  if (part.bench) return benchBodies(part, x, z, y, out, tag);
  const f = frame(out, x, y, z, 0, tag), jacks = {};
  const at = (name, p) => { jacks[name] = [x + p[0], y + p[1], z + p[2]]; };
  if (part.type === 'battery') {
    if (/3AA/i.test(part.spice?.model || '')) {
      f.box([48, 3, 58], [0, 0, 0], '#17181a'); for (const s of [-1, 1]) f.box([1.6, 14, 58], [s * 23.2, 0, 0], '#17181a'); for (const s of [-1, 1]) f.box([48, 14, 1.6], [0, 0, s * 28.2], '#17181a');
      for (let k = -1; k <= 1; k++) { const cell = (w, l, zz, c, m) => { const b = f.round(w, l, [0, 0, 0], c, { mat: m }); b.m = chain(f.base, T(k * 15, 9, zz), RX(Math.PI / 2 * (k ? 1 : -1)), S(w, l, w)); }; cell(14.2, 38, 0 - (k ? 5.5 : -5.5), '#2d6b3f', 'gloss'); cell(14.25, 11, (k ? 19 : -19), '#c98f3a', 'metal'); cell(5.4, 1.6, (k ? 25.4 : -25.4), '#c9ccd0', 'metal'); }
      at('+', [23, 10, -18]); at('-', [23, 10, -10]);
    } else {
      f.box([17.5, 16.6, 32], [0, 0, 7], '#1b1c1f', { mat: 'gloss', bevel: 0.0012 }); f.box([17.5, 16.6, 13.5], [0, 0, -15.6], '#c0782c', { mat: 'metal', bevel: 0.0012 });
      f.face(print(['9 V'], 12, 20, { back: '#1b1c1f', color: '#e9b04e', size: 5, bold: true }), [0, 16.65, 8], [6, 0, 0], [0, 0, 10]);
      f.box([16, 14, 3.4], [0, 1.3, -24], '#141517', { mat: 'rubber' });
      at('+', [5, 11, -25]); at('-', [5, 5, -25]);
    }
    return { jacks, top: y + 24 };
  }
  const generator = part.type === 'generator', current = part.type.startsWith('current');
  const w = 62, h = 34, d = 34;
  f.box([w, h, d], [0, 1.5, 0], '#3a4048', { bevel: 0.0015 }); f.box([w - 3, h - 3, 1], [0, 3, d / 2 - 0.2], '#d9dbd6', { bevel: 0.0006 });
  for (const a of [-1, 1]) for (const b of [-1, 1]) f.round(5, 1.8, [a * (w / 2 - 6), 0, b * (d / 2 - 6)], '#141517');
  f.box([34, 13, 0.6], [-10, 17.5, d / 2 + 0.6], '#0c1410', { mat: 'gloss' });
  f.face(display(now.lines || ['', '']), [-10, 24, d / 2 + 0.92], [16.4, 0, 0], [0, -6, 0], { lit: false });
  f.face(print([now.title || part.ref], 34, 4, { back: '#d9dbd6', color: '#23262a', size: 3, bold: true }), [-10, 13.6, d / 2 + 0.84], [16, 0, 0], [0, -1.9, 0]);
  const knob = (kx, ky, c, t) => { const b = f.round(9, 6, [0, 0, 0], c, { mat: 'plastic', bevel: 0.0007 }); b.m = chain(f.base, T(kx, ky, d / 2 + 3.6), RX(Math.PI / 2), S(9, 6, 9)); f.box([0.7, 3.4, 0.3], [kx + Math.sin(t) * 2.4, ky + Math.cos(t) * 2.4 - 1.7, d / 2 + 6.55], '#f2f2ee', { turn: [0, 0, -t] }); };
  knob(18, 26, '#23262a', generator ? 0.8 : -0.6); if (generator) knob(18, 14.6, '#23262a', -1.1);
  part.pins.forEach((pin, i) => {
    const jx = 12 + i * 12, jy = generator || current ? 6.2 : 8, colour = pin.name === '-' ? '#1b1c1f' : '#d12b2b';
    for (const [dd, l, c, o] of [[8, 3.4, colour, 1.6], [3.8, 0.5, '#d0b060', 3.5]]) { const b = f.round(dd, l, [0, 0, 0], c, { mat: dd < 5 ? 'metal' : 'gloss', terminal: `m:${part.id}:${pin.name}` }); b.m = chain(f.base, T(jx - 6, jy, d / 2 + o), RX(Math.PI / 2), S(dd, l, dd)); }
    at(pin.name, [jx - 6, jy, d / 2 + 4]);
  });
  return { jacks, top: y + h + 8 };
}

const displays = new Map();
/** The display of an instrument: two lines of digits that shine. */
export function display(lines, { w = 420, h = 154, color = '#7dffb0', back = '#07120c', first = 1 / lines.length } = {}) {
  const key = JSON.stringify([lines, w, h, color]);
  if (!displays.has(key)) {
    if (displays.size > 120) displays.delete(displays.keys().next().value);
    const c = document.createElement('canvas'); c.width = w; c.height = h;
    const ctx = c.getContext('2d'); ctx.fillStyle = back; ctx.fillRect(0, 0, w, h);
    ctx.fillStyle = color; ctx.textAlign = 'right'; ctx.textBaseline = 'middle';
    let y = 0;
    lines.forEach((text, n) => { const high = h * (n ? (1 - first) / (lines.length - 1) : first); ctx.font = `bold ${Math.round(high * 0.72)}px ui-monospace, "DejaVu Sans Mono", monospace`; ctx.fillText(text, w - 12, y + high / 2, w - 24); y += high; });
    displays.set(key, c);
  }
  return displays.get(key);
}
