// The parts of a thing drawn as one knows them, stretched to the box of their shape: looks3d.js gives them to a shape whose
// `looks` says `kind:text:number`. Millimetres, the middle of the box at 0, y up; what is written reads from the front or above.
import { BOX, chain, CYL8, cylinder, lathe, mul, RX, RY, RZ, S, T } from './render3d.js';

export const METAL = { mat: 'metal' }, GLOSS = { mat: 'gloss' }, MATTE = { mat: 'matte' }, RUBBER = { mat: 'rubber' };
const ROUND = cylinder(24, 56);
const TIN = '#c4c9cf', STEEL = '#b9c0c8', GOLD = '#d9b44a', BLACK = '#1d2024', INK = '#d5d9de', PIT = '#0d0f12';
export const put = (mesh, dims, at, color, more = {}, turn = null) => ({ mesh, m: turn ? chain(T(...at), turn, S(...dims)) : mul(T(...at), S(...dims)), color, ...more });
export const box = (dims, at, color, more, turn) => put(BOX, dims, at, color, more, turn);
export const rod = (d, h, at, color, more, turn) => put(d > 3 ? ROUND : CYL8, [d, h, d], at, color, more, turn);
const LYING = RX(Math.PI / 2), ALONG = RZ(Math.PI / 2);
export const range = (n) => Array.from({ length: n }, (_, k) => k), between = (n, k, step) => (k - (n - 1) / 2) * step;
const count = (text, fallback, most = 40) => Math.max(1, Math.min(most, Math.round(Number(text)) || fallback));

// -- meshes -------------------------------------------------------------------------------------------------------------------------
const kept = new Map();
const once = (key, make) => { if (!kept.has(key)) { if (kept.size > 400) kept.clear(); kept.set(key, make()); } return kept.get(key); };
export const cached = (kind, make) => (...a) => once(`${kind}|${JSON.stringify(a)}`, () => make(...a));
/** A turned body with sharp edges where the outline bends much. */
export const turned = cached('turned', (outline, sides = 56) => lathe(outline.flatMap((p, k) => {
  const a = outline[k - 1], b = outline[k + 1];
  if (!a || !b) return [p];
  const u = [p[0] - a[0], p[1] - a[1]], v = [b[0] - p[0], b[1] - p[1]], c = (u[0] * v[0] + u[1] * v[1]) / (Math.hypot(...u) * Math.hypot(...v) || 1);
  return c < 0.8 ? [p, p] : [p];
}), sides));
/** An outline seen from above, [x, z] against the clock, as high as `h`. */
const extruded = cached('extruded', (outline, h) => {
  const n = outline.length, v = outline.flatMap(([x, z]) => [[x, -h / 2, z], [x, h / 2, z]]), all = range(n);
  const side = all.map((i) => { const j = (i + 1) % n; return [2 * i, 2 * i + 1, 2 * j + 1, 2 * j]; });
  return { v, f: [...side, all.map((i) => 2 * i), [...all].reverse().map((i) => 2 * i + 1)] };
});
/** A plate in the plane x y with a round hole through it. */
const holed = cached('holed', (w, h, thick, d, x0, y0) => {
  const n = 48, v = [], f = [], z = thick / 2;
  for (const s of [-1, 1]) for (let i = 0; i < n; i++) {
    const a = ((i + 0.5) / n) * 2 * Math.PI, c = Math.cos(a), q = Math.sin(a), t = Math.min(((c > 0 ? w / 2 - x0 : w / 2 + x0)) / Math.abs(c), ((q > 0 ? h / 2 - y0 : h / 2 + y0)) / Math.abs(q));
    v.push([x0 + (c * d) / 2, y0 + (q * d) / 2, s * z], [x0 + c * t, y0 + q * t, s * z]);
  }
  for (const [x, y] of [[1, 1], [-1, 1], [-1, -1], [1, -1]]) v.push([(x * w) / 2, (y * h) / 2, -z], [(x * w) / 2, (y * h) / 2, z]);
  for (let i = 0; i < n; i++) {
    const j = (i + 1) % n, o = 2 * n, e = 4 * n, corner = [0, 1, 2, 3].find((k) => { const [x, y] = v[e + 2 * k]; return Math.abs(v[2 * i + 1][0] - x) > 1e-6 && Math.abs(v[2 * j + 1][0] - x) < 1e-6 && Math.abs(v[2 * i + 1][1] - y) < 1e-6 && Math.abs(v[2 * j + 1][1] - y) > 1e-6 || Math.abs(v[2 * i + 1][0] - x) < 1e-6 && Math.abs(v[2 * j + 1][0] - x) > 1e-6 && Math.abs(v[2 * i + 1][1] - y) > 1e-6 && Math.abs(v[2 * j + 1][1] - y) < 1e-6; });
    f.push([2 * i, 2 * j, 2 * j + 1, 2 * i + 1], [o + 2 * i, o + 2 * i + 1, o + 2 * j + 1, o + 2 * j], [2 * i, o + 2 * i, o + 2 * j, 2 * j]);
    if (corner === undefined) f.push([2 * i + 1, 2 * j + 1, o + 2 * j + 1, o + 2 * i + 1]);
    else { const k = e + 2 * corner; f.push([2 * i + 1, 2 * j + 1, k], [o + 2 * i + 1, k + 1, o + 2 * j + 1], [2 * i + 1, k, k + 1, o + 2 * i + 1], [k, 2 * j + 1, o + 2 * j + 1, k + 1]); }
  }
  return { v, f };
});
/** A blade from the middle out along x: wide in the middle of its length, twisted, arched. */
const blade = cached('blade', (from, to, wide, root, tip, thick) => {
  const long = 14, across = 7, v = [], n = [], f = [];
  for (const s of [1, -1]) for (let i = 0; i <= long; i++) {
    const t = i / long, x = from + (to - from) * t, chord = wide * (0.55 + 1.15 * Math.sin(Math.PI * Math.min(1, 0.18 + t * 0.62))) * 0.62 * (t > 0.9 ? Math.sqrt(1 - ((t - 0.9) / 0.1) ** 2 * 0.75) : 1), a = root + (tip - root) * Math.sqrt(t);
    for (let k = 0; k <= across; k++) {
      const u = k / across - 0.45, body = thick * (1 - t * 0.6) * Math.sqrt(Math.max(0, Math.sin(Math.PI * (k / across)))) / 2, arch = 0.09 * chord * (1 - (2 * k / across - 1) ** 2), y = arch + s * body, z = u * chord, slope = Math.atan(-0.36 * (2 * k / across - 1));
      v.push([x, y * Math.cos(a) - z * Math.sin(a), y * Math.sin(a) + z * Math.cos(a)]);
      const p = s * Math.cos(slope), q = -s * Math.sin(slope); n.push([0, p * Math.cos(a) - q * Math.sin(a), p * Math.sin(a) + q * Math.cos(a)]);
    }
  }
  const row = across + 1, half = (long + 1) * row;
  for (const s of [0, half]) for (let i = 0; i < long; i++) for (let k = 0; k < across; k++) { const o = s + i * row + k; f.push(s ? [o, o + 1, o + row + 1, o + row] : [o, o + row, o + row + 1, o + 1]); }
  const end = long * row; for (let k = 0; k < across; k++) f.push([end + k, end + k + 1, half + end + k + 1, half + end + k]);
  return { v, n, f };
});

// -- what is printed ----------------------------------------------------------------------------------------------------------------
/** A picture `w` by `h` mm, drawn by draw(ctx, wide, high) with `dots` to the millimetre. */
function picture(key, w, h, draw) {
  return once(`picture|${key}|${w.toFixed(2)}|${h.toFixed(2)}`, () => {
    const k = Math.min(640 / Math.max(w, h), 60), c = document.createElement('canvas');
    c.width = Math.max(8, Math.round(w * k)); c.height = Math.max(8, Math.round(h * k)); c.smooth = true;
    draw(c.getContext('2d'), c.width, c.height, k);
    return c;
  });
}
const lines = (text) => String(text || '').split('|').map((t) => t.trim()).filter(Boolean);
/** Lines of text as large as they go, in the middle. */
function write(ctx, w, h, text, ink, weight = 600, fill = 0.8) {
  const all = lines(text);
  if (!all.length) return;
  let size = (h * fill) / (all.length * 1.2);
  const font = (s) => { ctx.font = `${weight} ${s}px "DejaVu Sans", "Segoe UI", Arial, sans-serif`; };
  font(size); size *= Math.min(1, (w * fill * 1.05) / Math.max(...all.map((t) => ctx.measureText(t).width))); font(size);
  ctx.fillStyle = ink; ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
  all.forEach((t, k) => ctx.fillText(t, w / 2, h / 2 + between(all.length, k, size * 1.2)));
}
/** The four corners of a face of a box: '+y' above, '+z' the front…; `lift` off it. */
export function face([l, h, w], side, lift = 0.02) {
  const x = l / 2, y = h / 2, z = w / 2, o = lift;
  return { '+y': [[-x, y + o, -z], [x, y + o, -z], [x, y + o, z], [-x, y + o, z]], '-y': [[-x, -y - o, z], [x, -y - o, z], [x, -y - o, -z], [-x, -y - o, -z]],
    '+z': [[-x, y, z + o], [x, y, z + o], [x, -y, z + o], [-x, -y, z + o]], '-z': [[x, y, -z - o], [-x, y, -z - o], [-x, -y, -z - o], [x, -y, -z - o]],
    '+x': [[x + o, y, z], [x + o, y, -z], [x + o, -y, -z], [x + o, -y, z]], '-x': [[-x - o, y, -z], [-x - o, y, z], [-x - o, -y, z], [-x - o, -y, -z]] }[side];
}
const moved = (quad, at) => quad.map((p) => p.map((v, k) => v + at[k]));
const printed = (dims, side, at, text, ink = INK, fill = 0.8, weight = 600) => {
  const [l, h, w] = dims, [a, b] = side[1] === 'y' ? [l, w] : side[1] === 'z' ? [l, h] : [w, h];
  return { quad: moved(face(dims, side), at), lit: true, texture: picture(`${text}|${ink}|${fill}|${weight}`, a, b, (ctx, W, H) => write(ctx, W, H, text, ink, weight, fill)) };
};
const lighter = (hex, by) => `rgb(${[1, 3, 5].map((k) => Math.max(0, Math.min(255, Math.round(parseInt(hex.slice(k, k + 2), 16) * (1 + by) + 255 * Math.max(0, by) * 0.12)))).join(',')})`;
const chance = (seed) => { let s = seed || 7; return () => { s = (s * 16807) % 2147483647; return s / 2147483647; }; };
const bright = (hex) => 0.3 * parseInt(hex.slice(1, 3), 16) + 0.6 * parseInt(hex.slice(3, 5), 16) + 0.1 * parseInt(hex.slice(5, 7), 16) > 120;

// -- electronics --------------------------------------------------------------------------------------------------------------------
/** A board: laminate, lacquer with traces, vias and print, on both sides. `text`: its name on it; `holes`: 4 in the corners. */
function pcb([l, h, w], color, text, holes) {
  const side = (back) => picture(`pcb|${color}|${text}|${holes}|${back}`, l, w, (ctx, W, H, k) => {
    const dice = chance(Math.round(l * 37 + w * 101) + back * 17), lane = k * Math.max(0.5, Math.min(l, w) / 46), at = (n) => Math.round(dice() * n) * lane * 2;
    ctx.fillStyle = color; ctx.fillRect(0, 0, W, H);
    ctx.strokeStyle = lighter(color, 0.16); ctx.lineCap = 'round'; ctx.lineJoin = 'round';
    const vias = [], NX = Math.floor(W / lane / 2), NY = Math.floor(H / lane / 2);
    for (let n = 0; n < Math.min(90, 16 + (l * w) / 28); n++) {
      ctx.lineWidth = lane * (dice() < 0.14 ? 1.5 : 0.6);
      let x = at(NX), y = at(NY); ctx.beginPath(); ctx.moveTo(x, y); vias.push([x, y]);
      let turn = Math.floor(dice() * 4) * 2;
      for (let s = 0; s < 3; s++) { const go = (2 + Math.floor(dice() * 7)) * lane * 2, a = (turn * Math.PI) / 4; x += Math.cos(a) * go; y += Math.sin(a) * go; ctx.lineTo(x, y); turn += dice() < 0.5 ? 1 : -1; }
      ctx.stroke(); if (dice() < 0.6) vias.push([x, y]);
    }
    for (const [x, y] of vias) { ctx.fillStyle = lighter(color, 0.3); ctx.beginPath(); ctx.arc(x, y, lane * 0.8, 0, 7); ctx.fill(); ctx.fillStyle = '#15181c'; ctx.beginPath(); ctx.arc(x, y, lane * 0.36, 0, 7); ctx.fill(); }
    if (Number(holes)) for (const x of [0, 1]) for (const y of [0, 1]) {
      const r = Math.min(1.6, Math.min(l, w) * 0.055) * k, X = x ? W - r * 2 : r * 2, Y = y ? H - r * 2 : r * 2;
      ctx.fillStyle = '#d8b75c'; ctx.beginPath(); ctx.arc(X, Y, r * 1.45, 0, 7); ctx.fill(); ctx.fillStyle = '#0c0e11'; ctx.beginPath(); ctx.arc(X, Y, r, 0, 7); ctx.fill();
    }
    if (text && !back) {
      const size = Math.max(1.1, Math.min(l, w) * 0.062) * k; ctx.font = `600 ${size}px "DejaVu Sans", Arial, sans-serif`; ctx.fillStyle = bright(color) ? '#20262c' : '#eef1f3'; ctx.textAlign = 'left'; ctx.textBaseline = 'middle';
      ctx.fillText(text, W * 0.12, H * 0.8, W * 0.7);
    }
  });
  return [box([l, h * 0.86, w], [0, 0, 0], '#b8a468', MATTE), box([l, h, w].map((v, k) => (k === 1 ? v : v - 0.12)), [0, 0, 0], color, { ...GLOSS, bevel: 0.00005 }),
    { quad: face([l - 0.12, h, w - 0.12], '+y'), texture: side(0), lit: true }, { quad: face([l - 0.12, h, w - 0.12], '-y'), texture: side(1), lit: true }];
}
/** The bent leg of a chip on the side of +z: from the case down to the board. */
const leg = (x, out, foot, wide, up, down, turn = null) => {
  const place = (b) => (turn ? { ...b, m: mul(turn, b.m) } : b), t = Math.max(0.08, Math.min(0.3, up * 0.1)), step = (foot - out) * 0.42, high = up - down, slope = Math.atan2(high, step * 0.6);
  return [box([wide, t, step + t], [x, up, out + step / 2 - t], TIN, METAL), box([wide, t, Math.hypot(high, step * 0.6) + t * 0.6], [x, (up + down) / 2, out + step * 1.3 - t], TIN, METAL, RX(slope)), box([wide, t, foot - out - step * 1.5 + t], [x, down, (foot + out + step * 1.5) / 2], TIN, METAL)].map(place);
};
/** A chip with `n` legs on two sides (or on four). The box has the legs in it. */
function ic([l, h, w], color, text, n, four = false) {
  const legs = count(n, 8), foot = Math.min(w * 0.13, four ? l * 0.13 : 9, h * 1.1), a = four ? l - 2 * foot : l, d = w - 2 * foot, gap = h * 0.07, out = [], y = -h / 2 + gap, high = h - gap;
  out.push(box([a, high * 0.52, d], [0, y + high * 0.26, 0], color, { bevel: 0.00012 }), box([a * 0.985, high * 0.56, d * 0.98], [0, h / 2 - high * 0.28, 0], color, { bevel: Math.min(0.0004, high * 0.00018) }));
  const step = a / (legs + (four ? 1.6 : 0.4)), wide = step * 0.42, up = y + high * 0.42, down = -h / 2 + Math.min(0.1, h * 0.05);
  for (const s of [0, 1]) for (const k of range(legs)) out.push(...leg(between(legs, k, step), d / 2, w / 2, wide, up, down, s ? RY(Math.PI) : null));
  if (four) for (const s of [1, -1]) for (const k of range(legs)) out.push(...leg(between(legs, k, (d / (legs + 1.6))), a / 2, l / 2, wide, up, down, RY((s * Math.PI) / 2)));
  const r = Math.min(a, d) * 0.1; out.push(rod(r, 0.06, [-a / 2 + r * 1.3, h / 2 + 0.005, d / 2 - r * 1.3], '#34383e', MATTE));
  if (text) out.push(printed([a * 0.86, 0, d * 0.5], '+y', [0, h / 2 + 0.01, -d * 0.04], text));
  return out;
}
/** Pins in a row through a black strip, their solder on top. */
function header([l, h, w], color, _text, n) {
  const pins = count(n, 8), step = l / pins, thick = Math.min(0.64, step * 0.28), strip = Math.min(2.5, h * 0.4), y = h / 2 - 2.3 - strip / 2, out = [];
  for (const k of range(pins)) {
    const x = between(pins, k, step);
    out.push(box([step * 0.98, strip, Math.min(w, step)], [x, y, 0], color, { bevel: 0.0003 }), box([thick, h * 0.98, thick], [x, -h * 0.01, 0], GOLD, { ...METAL, bevel: 0.0001 }), put(turned([[0, -0.5], [0.5, -0.5], [0.3, -0.1], [0.16, 0.5], [0, 0.5]], 20), [step * 0.6, 0.7, step * 0.6], [x, h / 2 - 0.35, 0], TIN, METAL));
  }
  return out;
}
/** Screw terminals side by side along x, the wires come in at the front. */
function terminal([l, h, w], color, _text, n) {
  const poles = count(n, 2), step = l / poles, out = [], low = h * 0.7, d = Math.min(step, w) * 0.6;
  for (const k of range(poles)) {
    const x = between(poles, k, step);
    out.push(box([step * 0.985, low, w], [x, -h / 2 + low / 2, 0], color, { ...GLOSS, bevel: 0.0003 }), box([step * 0.985, h * 0.3 + 0.2, w * 0.74], [x, h / 2 - h * 0.15 - 0.1, -w * 0.05], color, { ...GLOSS, bevel: 0.0004 }));
    out.push(rod(d * 1.18, 0.1, [x, h / 2 + 0.01, -w * 0.05], PIT, MATTE), rod(d, 0.5, [x, h / 2 - 0.05, -w * 0.05], STEEL, METAL), box([d * 0.92, 0.12, d * 0.17], [x, h / 2 + 0.2, -w * 0.05], '#3c4148', MATTE, RY(0.5 + k * 0.7)));
    out.push(box([step * 0.62, low * 0.62, 0.3], [x, -h / 2 + low * 0.45, w / 2 - 0.1], PIT, MATTE), box([step * 0.5, low * 0.1, 0.32], [x, -h / 2 + low * 0.22, w / 2 - 0.08], TIN, METAL));
  }
  return out;
}
/** An electrolytic capacitor: a sleeve with its stripe, the metal top with the cross that may burst. */
function electrolytic([d, h, w], color, text) {
  const r = 0.5, bead = Math.min(0.06, 1.2 / h), out = [
    put(turned([[0, -0.5], [r * 0.94, -0.5], [r, -0.5 + bead * 0.6], [r, -0.5 + bead * 1.5], [r * 0.93, -0.5 + bead * 2], [r, -0.5 + bead * 2.5], [r, 0.5 - bead * 0.6], [r * 0.93, 0.5]]), [d, h, w], [0, 0, 0], color, GLOSS),
    rod(d * 0.86, 0.3, [0, h / 2 - 0.05, 0], '#cfd3d8', METAL), box([d * 0.6, 0.06, d * 0.03], [0, h / 2 + 0.11, 0], '#858b93', METAL), box([d * 0.03, 0.06, d * 0.6], [0, h / 2 + 0.11, 0], '#858b93', METAL)];
  // the stripe with the minus signs lies round the sleeve
  const n = 6, arc = 0.9, tall = h * (1 - bead * 5);
  for (const k of range(n)) { const a = between(n, k, arc / n) + 0.5; out.push(box([d * 0.5 * (arc / n) * 1.02, tall, 0.06], [(Math.sin(a) * d) / 2, h * bead * 0.6, (Math.cos(a) * d) / 2], '#cdd5de', GLOSS, RY(a))); }
  for (const k of range(3)) out.push(box([d * 0.16, h * 0.03, 0.08], [Math.sin(0.5) * (d / 2 + 0.03), between(3, k, h * 0.22), Math.cos(0.5) * (d / 2 + 0.03)], '#20242a', GLOSS, RY(0.5)));
  if (text) out.push(...round(d, d * 0.8, h * 0.5, 0, text, '#e8ecf0', -0.55));
  return out;
}
const shade = (hex, f) => `#${[1, 3, 5].map((k) => Math.round(parseInt(hex.slice(k, k + 2), 16) * f).toString(16).padStart(2, '0')).join('')}`;
/** A plate in the plane x y with a round hole, `n` per cent of its height across. */
const plate = ([l, h, w], color, _text, n) => [{ ...put(holed(l, h, w, h * Math.min(0.98, count(n, 60, 98) / 100), 0, 0), [1, 1, 1], [0, 0, 0], color, GLOSS) }];
/** Thin fins on a plate, along z; darker between them, where little light comes. */
function fins([l, h, w], color, _text, n) {
  const many = count(n, 8), base = Math.min(h * 0.24, 6), step = l / many, thin = Math.min(step * 0.34, 2);
  return [box([l, base, w], [0, -h / 2 + base / 2, 0], color, METAL), ...range(many).flatMap((k) => { const x = between(many, k, (l - thin) / Math.max(1, many - 1)); return [box([thin, h - base - 0.1, w - 0.4], [x, base / 2 - 0.1, 0], shade(color, 0.62), { ...METAL, bevel: 0.0001 }), box([thin * 0.94, h - base + 0.1, w], [x, base / 2 - 0.05, 0], color, { ...METAL, bevel: 0.0001 })]; })];
}
/** A transistor or regulator in a TO-220 case, its text to the front. */
function to220([l, h, w], color, text) {
  const tab = h * 0.62, low = h * 0.38, lie = w * 0.28, out = [], body = { bevel: 0.0004 };             // from the feet up: legs, case, tab
  out.push({ ...put(holed(l, tab * 0.98, lie, l * 0.36, 0, tab * 0.31), [1, 1, 1], [0, h / 2 - tab / 2, -w / 2 + lie / 2], TIN, METAL) });
  out.push(box([l, h * 0.31, w * 0.52], [0, -h / 2 + low + h * 0.155, w * 0.02], color, body), box([l * 0.94, h * 0.29, w * 0.3], [0, -h / 2 + low + h * 0.15, w * 0.33], color, body));
  for (const k of [-1, 0, 1]) out.push(box([l * 0.13, h * 0.13, w * 0.12], [k * l * 0.254, -h / 2 + low - h * 0.06, w * 0.08], TIN, METAL), box([l * 0.075, low * 0.75, w * 0.11], [k * l * 0.254, -h / 2 + low * 0.375, w * 0.08], TIN, METAL));
  if (text) out.push(printed([l * 0.84, h * 0.2, 0], '+z', [0, -h / 2 + low + h * 0.16, w * 0.482], text));
  return out;
}
/** A USB socket that opens to -x: type b, c or a. */
function usb([l, h, w], _color, kind) {
  const t = Math.min(0.6, h * 0.09), c = kind === 'c', out = [];
  if (c) {
    const oval = (b, k) => range(24).map((i) => { const a = (i / 24) * 2 * Math.PI, r = h / 2 - k, z = Math.max(0, w / 2 - h / 2); return [Math.cos(a) * r, Math.sin(a) * r + (Math.sin(a) >= 0 ? z : -z)].map((v) => Number(v.toFixed(3))); });
    out.push(put(extruded(oval(h, 0), l), [1, 1, 1], [0, 0, 0], TIN, METAL, ALONG), put(extruded(oval(h, t), 0.1), [1, 1, 1], [-l / 2 - 0.02, 0, 0], PIT, MATTE, ALONG), box([l * 0.4, h * 0.2, w * 0.66], [-l * 0.31, 0, 0], '#2b2f35'));
    return out;
  }
  for (const s of [-1, 1]) out.push(box([l, t, w], [0, s * (h / 2 - t / 2), 0], TIN, METAL), box([l, h, t], [0, 0, s * (w / 2 - t / 2)], TIN, METAL));
  out.push(box([t, h, w], [l / 2 - t / 2, 0, 0], TIN, METAL), box([l * 0.5, h - 2 * t, w - 2 * t], [l * 0.2, 0, 0], '#30343a', MATTE), box([l * 0.7, h * (kind === 'a' ? 0.22 : 0.34), w * (kind === 'a' ? 0.7 : 0.46)], [-l * 0.1, 0, 0], kind === 'a' ? '#3b78d6' : '#e9ecef'));
  return out;
}
/** A small lamp with a round top; its clear body glows a little in its colour. */
function led([d, h, w], color) {
  return [put(turned([[0, -0.5], [0.5, -0.5], [0.5, -0.38], [0.42, -0.38], ...range(9).map((k) => { const a = (k / 8) * (Math.PI / 2); return [0.42 * Math.cos(a), 0.5 - 0.42 * (d / h) * (1 - Math.sin(a))]; })].map(([r, y]) => [Math.max(0, Number(r.toFixed(4))), Number(y.toFixed(4))]), 40), [d, h, w], [0, 0, 0], color, { mat: 'lens', alpha: 0.72, emissive: true, glow: 0.12, lamp: true }),
    box([d * 0.22, h * 0.42, d * 0.1], [-d * 0.12, -h * 0.14, 0], TIN, METAL), box([d * 0.1, h * 0.36, d * 0.1], [d * 0.14, -h * 0.16, 0], TIN, METAL)];
}
/** A small part to solder on: tin at its ends. */
const smd = ([l, h, w], color) => [box([l * 0.62, h, w], [0, 0, 0], color, { bevel: 0.00008 }), ...[-1, 1].map((s) => box([l * 0.22, h * 1.03, w * 1.02], [s * l * 0.39, 0, 0], TIN, { ...METAL, bevel: 0.00008 }))];
/** A push button: a metal case with rivets, its key. */
const button = ([l, h, w], color) => [box([l, h * 0.62, w], [0, -h * 0.19, 0], TIN, METAL), ...[[-1, -1], [1, 1], [-1, 1], [1, -1]].map(([x, z]) => rod(l * 0.14, 0.12, [x * l * 0.36, h * 0.13, z * w * 0.36], '#6e747c', METAL)), rod(l * 0.56, h * 0.42, [0, h * 0.29, 0], color, GLOSS)];
/** A radio module: a tin lid with its name, the antenna's trace beside it (at +x). */
function radio([l, h, w], color, text) {
  const lid = l * 0.74, x = -l / 2 + lid / 2 + l * 0.02, out = [box([l, h * 0.3, w], [0, -h * 0.35, 0], color, GLOSS), box([lid, h * 0.72, w * 0.92], [x, h * 0.14, 0], TIN, { ...METAL, bevel: 0.0004 })];
  const wide = l * 0.2;
  out.push({ quad: moved(face([wide, 0, w * 0.9], '+y'), [l / 2 - wide / 2 - l * 0.01, -h * 0.2, 0]), lit: true, texture: picture(`antenna|${color}`, wide, w * 0.9, (ctx, W, H) => {
    ctx.fillStyle = color; ctx.fillRect(0, 0, W, H); ctx.strokeStyle = '#d8b75c'; ctx.lineWidth = H * 0.035; ctx.beginPath(); ctx.moveTo(W * 0.1, H * 0.06);
    for (let k = 0; k < 6; k++) { const y = H * (0.06 + k * 0.15); ctx.lineTo(W * 0.85, y); ctx.lineTo(W * 0.85, y + H * 0.075); ctx.lineTo(W * 0.25, y + H * 0.075); ctx.lineTo(W * 0.25, y + H * 0.15); }
    ctx.stroke();
  }) }, printed([lid * 0.86, 0, w * 0.5], '+y', [x, h / 2 + 0.01, 0], text || 'RF', '#4a5058'));
  return out;
}

// -- motors and what turns -------------------------------------------------------------------------------------------------------------
/** The can of a small motor, lying along z: drawn steel with a round shoulder, its bearing, its plastic end at -z. */
function motor([d, _h, l], color, text) {
  const r = 0.5, k = d / l, out = [put(turned([[0, 0.5], [r * 0.24, 0.5], [r * 0.24, 0.5 - 0.05 * k], [r * 0.84, 0.5 - 0.05 * k], [r * 0.95, 0.5 - 0.08 * k], [r, 0.5 - 0.15 * k], [r, -0.5], [0, -0.5]].reverse()), [d, l, d], [0, 0, 0], color, METAL, LYING)];
  for (const a of [0.6, 2.54, 3.74, 5.68]) out.push(box([d * 0.09, d * 0.2, 0.1], [Math.cos(a) * d * 0.34, Math.sin(a) * d * 0.34, l / 2 - 0.05 * d + 0.01], PIT, MATTE, RZ(a)));
  for (const s of [-1, 1]) out.push(box([d * 0.02, d * 0.16, l * 0.1], [s * d * 0.495, 0, -l * 0.42], '#7d848c', METAL));
  if (text) for (const q of label(d, l * 0.42, text, '#e9ecef', '#2a2e34')) out.push(q);
  return out;
}
/** A picture cut into `n` strips, to lie round something: across its width, or down its height. */
const strips = (key, art, n, down) => range(n).map((k) => once(`strip|${key}|${n}|${down}|${k}`, () => {
  const c = document.createElement('canvas'), whole = down ? art.height : art.width, from = Math.floor((k / n) * whole), to = Math.ceil(((k + 1) / n) * whole);
  c.width = down ? art.width : to - from; c.height = down ? to - from : art.height; c.smooth = true;
  c.getContext('2d').drawImage(art, down ? 0 : -from, down ? -from : 0);
  return c;
}));
/** A paper label round a lying cylinder, read from above. */
function label(d, long, text, paper, ink, arc = 1.5) {
  const n = 12, w = (d / 2) * arc, key = `label|${text}|${paper}|${ink}|${long.toFixed(2)}|${w.toFixed(2)}`, art = picture(key, long, w, (ctx, W, H) => { ctx.fillStyle = paper; ctx.fillRect(0, 0, W, H); write(ctx, W, H, text, ink); });
  const at = (i) => { const a = between(n + 1, i, arc / n), q = d / 2 + 0.06; return [Math.sin(a) * q, Math.cos(a) * q]; }, z = long / 2;
  return strips(key, art, n, true).map((texture, k) => { const [xa, ya] = at(k), [xb, yb] = at(k + 1); return { quad: [[xa, ya, z], [xa, ya, -z], [xb, yb, -z], [xb, yb, z]], texture, lit: true }; });
}
/** Words on the side of a standing cylinder, their middle at the angle `a0` from the front. */
function round(d, w, h, y, text, ink, a0) {
  const n = 10, arc = w / (d / 2), key = `round|${text}|${ink}|${w.toFixed(2)}|${h.toFixed(2)}`, art = picture(key, w, h, (ctx, W, H) => write(ctx, W, H, text, ink, 600, 0.95));
  const at = (i) => { const a = a0 + between(n + 1, i, arc / n), q = d / 2 + 0.05; return [Math.sin(a) * q, Math.cos(a) * q]; };
  return strips(key, art, n, false).map((texture, k) => { const [xa, za] = at(k), [xb, zb] = at(k + 1); return { quad: [[xa, y + h / 2, za], [xb, y + h / 2, zb], [xb, y - h / 2, zb], [xa, y - h / 2, za]], texture, lit: true }; });
}
/** A propeller of `n` blades across the box, its hub in the middle. */
function propeller([d, h, _w], color, _text, n) {
  const many = count(n, 2, 12), b = blade(d * 0.035, d / 2, d * 0.1, 0.62, 0.2, d * 0.014);
  return [...range(many).map((k) => ({ mesh: b, m: RY((k / many) * 2 * Math.PI), color, ...GLOSS })), put(turned([[0, -0.5], [0.42, -0.5], [0.5, -0.4], [0.5, 0.36], [0.42, 0.5], [0, 0.5]]), [d * 0.12, h, d * 0.12], [0, 0, 0], color, GLOSS)];
}
/** The wheel of a fan, its axis along z. */
function fan([d, _h, l], color, _text, n) {
  const many = count(n, 7, 16), b = blade(d * 0.17, d / 2, d * 0.27, 0.95, 0.55, d * 0.02), stand = RX(Math.PI / 2);
  return [...range(many).map((k) => ({ mesh: b, m: mul(stand, RY((k / many) * 2 * Math.PI)), color, ...GLOSS })), put(turned([[0, -0.5], [0.48, -0.5], [0.5, -0.4], [0.5, 0.3], [0.44, 0.5], [0, 0.5]]), [d * 0.38, l, d * 0.38], [0, 0, 0], color, GLOSS, stand), rod(d * 0.24, 0.2, [0, 0, l / 2 + 0.05], '#dfe4e8', GLOSS, LYING)];
}
/** A stepper's square body, upright: laminations between two cast ends with cut corners, four screws. */
function stepper([l, h, w], color, text) {
  const cut = l * 0.12, square = (a, c) => [[a / 2, -a / 2 + c], [a / 2, a / 2 - c], [a / 2 - c, a / 2], [-a / 2 + c, a / 2], [-a / 2, a / 2 - c], [-a / 2, -a / 2 + c], [-a / 2 + c, -a / 2], [a / 2 - c, -a / 2]].map((p) => p.map((v) => Number(v.toFixed(3)))).reverse();
  const out = [], cap = h * 0.2;
  for (const s of [-1, 1]) out.push(put(extruded(square(l, cut), cap), [1, 1, 1], [0, s * (h / 2 - cap / 2), 0], '#c9cdd2', METAL));
  out.push(put(extruded(square(l * 0.985, cut * 1.5), h - 2 * cap), [1, 1, 1], [0, 0, 0], color, GLOSS));
  const n = Math.min(14, Math.max(5, Math.round((h - 2 * cap) / 2)));
  for (const k of range(n)) out.push(put(extruded(square(l * 0.99, cut * 1.5), 0.25), [1, 1, 1], [0, between(n, k, (h - 2 * cap) / n), 0], '#3a3f46', METAL));
  for (const x of [-1, 1]) for (const z of [-1, 1]) out.push(rod(l * 0.085, 0.12, [x * l * 0.366, h / 2 + 0.01, z * l * 0.366], PIT, MATTE), rod(l * 0.12, l * 0.06, [x * l * 0.366, -h / 2, z * l * 0.366], '#7d848c', METAL));
  if (text) { const t = [l * 0.7, (h - 2 * cap) * 0.7, 0.2]; out.push(box(t, [0, 0, l * 0.4925 + 0.1], '#e8ebee', GLOSS), printed([t[0], t[1], 0], '+z', [0, 0, l * 0.4925 + 0.21], text, '#20242a')); }
  return out;
}
/** The end of a large motor that the fan sits under, open to -z: ribs round a dark hole. */
function cowl([d, _h, l], color) {
  const out = [put(turned([[0, -0.5], [0.34, -0.5], [0.46, -0.44], [0.5, -0.3], [0.5, 0.5], [0, 0.5]]), [d, l, d], [0, 0, 0], color, GLOSS, LYING), rod(d * 0.66, 0.2, [0, 0, -l / 2 - 0.05], PIT, MATTE, LYING)];
  for (const r of [0.13, 0.21, 0.29]) out.push(put(turned([[r - 0.011, -0.5], [r + 0.011, -0.5], [r + 0.011, 0.5], [r - 0.011, 0.5], [r - 0.011, -0.5]]), [d, d * 0.012, d], [0, 0, -l / 2 - 0.3], color, METAL, LYING));
  for (const k of range(6)) out.push(box([d * 0.66, d * 0.02, d * 0.012], [0, 0, -l / 2 - 0.3], color, METAL, RZ((k * Math.PI) / 6)));
  out.push(rod(d * 0.16, d * 0.014, [0, 0, -l / 2 - 0.35], color, METAL, LYING));
  return out;
}

// -- batteries, labels, screens ----------------------------------------------------------------------------------------------------------
/** A round cell lying along x, its plus at +x: `18650` or `AA`. */
function cell([l, d, _w], color, text) {
  const out = [put(turned([[0, -0.5], [0.45, -0.5], [0.5, -0.492], [0.5, 0.47], [0.44, 0.482], [0.2, 0.482], [0.2, 0.5], [0, 0.5]]), [d, l, d], [0, 0, 0], color, GLOSS, RZ(-Math.PI / 2)),
    rod(d * 0.4, 0.3, [l / 2 - 0.05, 0, 0], TIN, METAL, ALONG), rod(d * 0.78, 0.2, [-l / 2 - 0.02, 0, 0], TIN, METAL, ALONG), rod(d * 1.004, l * 0.05, [l * 0.4, 0, 0], '#e8ecef', GLOSS, ALONG)];
  if (/^AA/.test(text)) out.push(rod(d * 1.006, l * 0.24, [l * 0.32, 0, 0], '#c98a3a', METAL, ALONG));
  return [...out, ...label(d, l * 0.5, text, color, '#eef1f4').map((q) => ({ ...q, quad: q.quad.map(([x, y, z]) => [-z - l * 0.05, y, x]) }))];
}
/** A box with something printed on one face: `text` is `+z the words|second line`; without a face it is the top. */
function print(dims, color, text) {
  const [, side, words] = /^([+-][xyz])?\s*(.*)$/.exec(text || ''), ink = bright(color) ? '#20262c' : '#eceff2';
  return [box(dims, [0, 0, 0], color, GLOSS), printed(dims, side || '+y', [0, 0, 0], words, ink)];
}
const GREEN = '#39d353', AMBER = '#f2c230', CYAN = '#4fc3f7', PINK = '#ff6fae';
const SCREENS = {
  /** Curves over a grid. */
  scope(ctx, W, H) {
    ctx.fillStyle = '#07131c'; ctx.fillRect(0, 0, W, H); ctx.strokeStyle = '#1c3b4b'; ctx.lineWidth = W / 500;
    for (let k = 1; k < 10; k++) { ctx.beginPath(); ctx.moveTo((W * k) / 10, 0); ctx.lineTo((W * k) / 10, H * 0.88); ctx.stroke(); }
    for (let k = 1; k < 8; k++) { ctx.beginPath(); ctx.moveTo(0, (H * 0.88 * k) / 8); ctx.lineTo(W, (H * 0.88 * k) / 8); ctx.stroke(); }
    [[AMBER, 0.3, 0.17, (x) => Math.sin(x * 12.6)], [CYAN, 0.64, 0.11, (x) => (Math.sin(x * 25) > 0 ? 1 : -1) * (1 - 0.12 * Math.exp(-((x * 4) % 0.5) * 9))]].forEach(([c, y, a, f]) => { ctx.strokeStyle = c; ctx.lineWidth = W / 130; ctx.beginPath(); for (let k = 0; k <= 300; k++) ctx.lineTo((W * k) / 300, H * (y - a * f(k / 300))); ctx.stroke(); });
    ctx.fillStyle = '#0e2230'; ctx.fillRect(0, H * 0.88, W, H * 0.12); ctx.font = `600 ${H * 0.07}px sans-serif`; ctx.textBaseline = 'middle'; ctx.fillStyle = AMBER; ctx.fillText('CH1 1 V', W * 0.03, H * 0.94); ctx.fillStyle = CYAN; ctx.fillText('CH2 2 V', W * 0.33, H * 0.94); ctx.fillStyle = '#cfe3ee'; ctx.fillText('500 µs', W * 0.72, H * 0.94);
  },
  /** The screen of a radar: rings, a beam that has just passed, and what it found. */
  radar(ctx, W, H) {
    const x = W / 2, y = H / 2, R = Math.min(W, H) * 0.46; ctx.fillStyle = '#04100a'; ctx.fillRect(0, 0, W, H);
    for (let k = 0; k < 60; k++) { ctx.fillStyle = `rgba(60,220,120,${0.32 * (1 - k / 60)})`; ctx.beginPath(); ctx.moveTo(x, y); ctx.arc(x, y, R, -0.6 - (k + 1) * 0.02, -0.6 - k * 0.02 + 0.004); ctx.fill(); }
    ctx.strokeStyle = '#2f7a50'; ctx.lineWidth = W / 220; for (let k = 1; k < 5; k++) { ctx.beginPath(); ctx.arc(x, y, (R * k) / 4, 0, 7); ctx.stroke(); } for (let a = 0; a < 6; a++) { const c = Math.cos((a * Math.PI) / 6) * R, s = Math.sin((a * Math.PI) / 6) * R; ctx.beginPath(); ctx.moveTo(x - c, y - s); ctx.lineTo(x + c, y + s); ctx.stroke(); }
    for (const [a, r, d] of [[-0.9, 0.7, 1], [-1.5, 0.42, 0.8], [2.4, 0.62, 0.6], [0.7, 0.8, 0.5]]) { ctx.fillStyle = `rgba(190,255,190,${d})`; ctx.beginPath(); ctx.arc(x + Math.cos(a) * R * r, y + Math.sin(a) * R * r, R * 0.045, 0, 7); ctx.fill(); }
    ctx.strokeStyle = '#9dffc4'; ctx.lineWidth = W / 110; ctx.beginPath(); ctx.moveTo(x, y); ctx.lineTo(x + Math.cos(-0.6) * R, y + Math.sin(-0.6) * R); ctx.stroke();
  },
  wave(ctx, W, H) { ctx.fillStyle = '#07131c'; ctx.fillRect(0, 0, W, H); ctx.strokeStyle = GREEN; ctx.lineWidth = W / 70; ctx.beginPath(); for (let k = 0; k <= 200; k++) ctx.lineTo(W * (0.05 + (0.9 * k) / 200), H * (0.6 - 0.24 * Math.sin((k / 200) * 12.6))); ctx.stroke(); ctx.font = `600 ${H * 0.15}px sans-serif`; ctx.fillStyle = '#cfe3ee'; ctx.fillText('1.000 kHz', W * 0.06, H * 0.2); },
  logic(ctx, W, H) {
    ctx.fillStyle = '#0a141d'; ctx.fillRect(0, 0, W, H);
    [GREEN, AMBER, CYAN, PINK, '#b39ddb', '#ff8a65'].forEach((c, row) => { const y = H * (0.13 + row * 0.15), dice = chance(row * 91 + 5); ctx.font = `${H * 0.05}px sans-serif`; ctx.fillStyle = '#8fa6b5'; ctx.fillText(`D${row}`, W * 0.02, y); ctx.strokeStyle = c; ctx.lineWidth = W / 260; ctx.beginPath(); let up = 0; ctx.moveTo(W * 0.09, y); for (let x = 0.09; x < 0.97; x += row ? 0.02 + dice() * 0.06 : 0.028) { ctx.lineTo(W * x, y - up * H * 0.08); up = 1 - up; ctx.lineTo(W * x, y - up * H * 0.08); } ctx.lineTo(W * 0.97, y - up * H * 0.08); ctx.stroke(); });
  },
  xy(ctx, W, H) { SCREENS.scope(ctx, W, H); ctx.fillStyle = '#07131c'; ctx.fillRect(0, 0, W, H); ctx.strokeStyle = '#1c3b4b'; ctx.lineWidth = W / 400; for (let k = 1; k < 8; k++) { ctx.beginPath(); ctx.moveTo((W * k) / 8, 0); ctx.lineTo((W * k) / 8, H); ctx.moveTo(0, (H * k) / 8); ctx.lineTo(W, (H * k) / 8); ctx.stroke(); } ctx.strokeStyle = CYAN; ctx.lineWidth = W / 150; ctx.beginPath(); for (let k = 0; k <= 400; k++) { const t = (k / 400) * 2 * Math.PI; ctx.lineTo(W * (0.5 + 0.36 * Math.sin(3 * t + 0.6)), H * (0.5 + 0.4 * Math.sin(2 * t))); } ctx.stroke(); },
  table(ctx, W, H) { ctx.fillStyle = '#f7f9fb'; ctx.fillRect(0, 0, W, H); ctx.fillStyle = '#2f6fdf'; ctx.fillRect(0, 0, W, H * 0.14); const rows = [['signal', 'value', 'unit'], ['speed', '1 482', 'rpm'], ['current', '0.73', 'A'], ['voltage', '11.98', 'V'], ['torque', '0.041', 'N·m'], ['temp', '41.6', '°C'], ['position', '92.4', '°']]; ctx.font = `${H * 0.075}px sans-serif`; ctx.textBaseline = 'middle'; rows.forEach((r, k) => { if (k && k % 2 === 0) { ctx.fillStyle = '#e6edf5'; ctx.fillRect(0, (H * k) / 7, W, H / 7); } ctx.fillStyle = k ? '#24303c' : '#fff'; r.forEach((t, c) => ctx.fillText(t, W * (0.05 + c * 0.36), (H * (k + 0.5)) / 7)); }); },
  terminal(ctx, W, H) { ctx.fillStyle = '#0b0f14'; ctx.fillRect(0, 0, W, H); ctx.font = `${H * 0.07}px "DejaVu Sans Mono", monospace`; ctx.textBaseline = 'middle'; [['*** boot: ok', '#8fa6b5'], ['clock  80 MHz', GREEN], ['i2c    0x68 found', GREEN], ['imu    ready', GREEN], ['motor  1480 rpm', GREEN], ['battery 11.9 V', AMBER], ['> set speed 1500', '#e6edf3'], ['ok', GREEN], ['> _', '#e6edf3']].forEach(([t, c], k) => { ctx.fillStyle = c; ctx.fillText(t, W * 0.05, H * (0.09 + k * 0.103)); }); },
  panel(ctx, W, H) { ctx.fillStyle = '#10202c'; ctx.fillRect(0, 0, W, H); ctx.fillStyle = '#1b5fae'; ctx.fillRect(0, 0, W, H * 0.17); ctx.fillStyle = '#fff'; ctx.textBaseline = 'middle'; ctx.font = `600 ${H * 0.09}px sans-serif`; ctx.fillText('Room 1', W * 0.05, H * 0.09); ctx.font = `600 ${H * 0.25}px sans-serif`; ctx.fillText('21.5°', W * 0.07, H * 0.42); ctx.strokeStyle = GREEN; ctx.lineWidth = H * 0.05; ctx.beginPath(); ctx.arc(W * 0.76, H * 0.44, H * 0.17, 2.4, 6.2); ctx.stroke(); [['#2f9e4f', 'On'], ['#33475a', 'Timer'], ['#e8872b', 'Heat']].forEach(([c, t], k) => { ctx.fillStyle = c; ctx.beginPath(); ctx.roundRect(W * (0.05 + k * 0.31), H * 0.72, W * 0.28, H * 0.2, H * 0.03); ctx.fill(); ctx.fillStyle = '#fff'; ctx.font = `${H * 0.09}px sans-serif`; ctx.textAlign = 'center'; ctx.fillText(t, W * (0.19 + k * 0.31), H * 0.82); }); },
};
const SEGMENTS = { 0: 'abcdef', 1: 'bc', 2: 'abged', 3: 'abgcd', 4: 'fgbc', 5: 'afgcd', 6: 'afgedc', 7: 'abc', 8: 'abcdefg', 9: 'abcdfg', '-': 'g', ' ': '', r: 'eg', d: 'bcdeg', y: 'fgbcd', E: 'adefg', P: 'abefg', H: 'fgbce' };
/** Digits of seven strokes. */
function digits(ctx, W, H, text, ink, back) {
  ctx.fillStyle = back; ctx.fillRect(0, 0, W, H);
  const all = [...text].filter((c) => c !== '.'), wide = Math.min((W * 0.9) / all.length, H * 0.62), high = Math.min(H * 0.74, wide * 1.7), t = high * 0.1; let k = 0;
  for (const c of text) {
    if (c === '.') { ctx.fillStyle = ink; ctx.beginPath(); ctx.arc(W / 2 + (k - all.length / 2) * wide - wide * 0.04, H / 2 + high / 2 - t * 0.4, t * 0.65, 0, 7); ctx.fill(); continue; }
    const x = W / 2 + (k - all.length / 2) * wide + wide * 0.17, y = (H - high) / 2, w = wide * 0.62, m = high / 2, on = SEGMENTS[c] ?? '', bar = (id, X, Y, a, b) => { ctx.fillStyle = ink; ctx.globalAlpha = on.includes(id) ? 1 : 0.09; ctx.beginPath(); ctx.roundRect(X, Y, a, b, t * 0.45); ctx.fill(); ctx.globalAlpha = 1; };
    bar('a', x + t * 0.6, y, w - t * 1.2, t); bar('g', x + t * 0.6, y + m - t / 2, w - t * 1.2, t); bar('d', x + t * 0.6, y + high - t, w - t * 1.2, t); bar('f', x, y + t * 0.6, t, m - t * 0.9); bar('b', x + w - t, y + t * 0.6, t, m - t * 0.9); bar('e', x, y + m + t * 0.3, t, m - t * 0.9); bar('c', x + w - t, y + m + t * 0.3, t, m - t * 0.9);
    k++;
  }
}
/** A screen that shines, on the front: one of SCREENS, or `red 12.04`, `green …`, `grey …` for digits. */
function screen(dims, _color, text) {
  const [l, h] = dims, own = SCREENS[text], [, tint, value] = /^(red|green|blue|grey)\s+(.*)$/.exec(text || '') || [null, 'green', text || '0'], [ink, back] = { red: ['#ff4a3d', '#1c0807'], green: ['#4be36a', '#06150b'], blue: ['#7fd6ff', '#071623'], grey: ['#1b2420', '#a9b8a2'] }[tint];
  return [box(dims, [0, 0, 0], BLACK, GLOSS), { quad: face([l * 0.97, h * 0.96, dims[2]], '+z', 0.05), lit: tint === 'grey' && !own, texture: picture(`screen|${text}`, l, h, (ctx, W, H) => (own ? own(ctx, W, H) : digits(ctx, W, H, value, ink, back))) }];
}
/** Slots or holes in a row over a face at +z (or the top): `text` is the face, the number how many. */
function vents(dims, color, text, n) {
  const side = text || '+y', [l, h, w] = dims, [a, b] = side[1] === 'y' ? [l, w] : side[1] === 'z' ? [l, h] : [w, h], many = count(n, 8, 24);
  return [box(dims, [0, 0, 0], color, METAL), { quad: face(dims, side), lit: true, texture: picture(`vents|${many}|${side}`, a, b, (ctx, W, H, k) => { const cols = many, step = W / cols, rows = Math.max(1, Math.round((H * 0.9) / step)); ctx.fillStyle = '#14171b'; for (let i = 0; i < cols; i++) for (let j = 0; j < rows; j++) { ctx.beginPath(); ctx.arc((i + 0.5) * step, H / 2 + between(rows, j, step), step * 0.32, 0, 7); ctx.fill(); } }) }];
}
/** A round knob with a grip, its axis along z, its line up. */
const knob = ([d, _h, l], color) => [put(turned([[0, -0.5], [0.5, -0.5], [0.5, -0.2], [0.44, -0.12], [0.42, 0.44], [0.36, 0.5], [0, 0.5]]), [d, l, d], [0, 0, 0], color, GLOSS, LYING), ...range(18).map((k) => box([d * 0.035, d * 0.03, l * 0.55], [Math.cos((k / 18) * 6.2832) * d * 0.425, Math.sin((k / 18) * 6.2832) * d * 0.425, l * 0.15], color, RUBBER, RZ((k / 18) * 6.2832))), box([d * 0.05, d * 0.34, 0.12], [0, d * 0.2, l / 2 + 0.03], '#f2f4f6')];
/** A cable lug's screw with a cross, looking along z. */
const screw = ([d, _h, l], color) => [put(turned([[0, -0.5], [0.5, -0.5], [0.5, 0.2], [0.4, 0.5], [0, 0.5]]), [d, l, d], [0, 0, 0], color, METAL, LYING), box([d * 0.62, d * 0.13, 0.1], [0, 0, l / 2 + 0.01], '#3c4148', MATTE), box([d * 0.13, d * 0.62, 0.1], [0, 0, l / 2 + 0.012], '#3c4148', MATTE)];
/** A wound coil, its wire round z. */
function coil([d, _h, l], color) { const n = Math.min(26, Math.max(6, Math.round(l / Math.max(0.5, d * 0.05)))), t = l / n, ring = turned([[0.4, 0], ...range(9).map((k) => { const a = (k / 8 - 0.5) * Math.PI; return [0.47 + 0.03 * Math.cos(a), 0.5 * Math.sin(a)].map((v) => Number(v.toFixed(4))); }), [0.4, 0]], 40); return [rod(d * 0.93, l, [0, 0, 0], color, METAL, LYING), ...range(n).map((k) => put(ring, [d, t, d], [0, 0, between(n, k, t)], color, METAL, LYING))]; }

/** kind -> its bodies: (size, colour, text, number). */

// -- what modules of the catalogue are made of (arduino_parts.py names them), upright: y is up ----------------------------------------------------
const PITCH = 2.54, holes = (l, w) => [Math.max(1, Math.round((l + 1.2) / PITCH)), Math.max(1, Math.round((w + 1.2) / PITCH))];
const grid = (l, w, each) => { const [a, b] = [Math.max(1, Math.round(l / PITCH)), Math.max(1, Math.round(w / PITCH))]; return range(a).flatMap((i) => range(b).map((j) => each(between(a, i, l / a), between(b, j, w / b), l / a, w / b))); };
/** The plastic of a pin header: a bead for every pin. */
const strip = ([l, h, w], color) => grid(l, w, (x, z, a, b) => put(extruded([[-0.5, 0.25], [-0.25, 0.5], [0.25, 0.5], [0.5, 0.25], [0.5, -0.25], [0.25, -0.5], [-0.25, -0.5], [-0.5, -0.25]], 1), [a * 0.99, h, b], [x, 0, z], color));
/** Its pins. */
const pins = ([l, h, w]) => { const [a, b] = holes(l, w); return range(a).flatMap((i) => range(b).map((j) => box([0.64, h, 0.64], [between(a, i, PITCH), 0, between(b, j, PITCH)], GOLD, { ...METAL, bevel: 0.00012 }))); };
/** A row of sockets, open above. */
const sockets = ([l, h, w], color) => [box([l, h, w], [0, 0, 0], color, { bevel: 0.0002 }), ...grid(l, w, (x, z) => box([1.15, 0.1, 1.15], [x, h / 2 + 0.01, z], '#050607', { ...MATTE, bevel: 0 })), ...grid(l, w, (x, z) => box([0.8, 0.1, 0.25], [x, h / 2 + 0.03, z], GOLD, { ...METAL, bevel: 0 }))];
/** Pins in a block, as for servos: rows of three. */
const pinblock = ([l, h, w], color) => [...strip([l, 2.5, w], color).map((b) => ({ ...b, m: mul(T(0, 1.25 - h / 2, 0), b.m) })), ...pins([l - 1.2, h - 1, w - 1.2])];
/** The round supply socket, open to -x. */
const jack = ([l, h, w], color) => [box([l * 0.26, h, w], [-l * 0.37, 0, 0], color, GLOSS), box([l * 0.74, h * 0.62, w], [l * 0.13, -h * 0.19, 0], color, GLOSS), rod(w * 0.94, l * 0.72, [l * 0.12, h * 0.07, 0], color, GLOSS, ALONG), rod(w * 0.72, 0.2, [-l / 2 - 0.02, h * 0.05, 0], '#050607', MATTE, ALONG), rod(w * 0.2, 1, [-l / 2 + 0.3, h * 0.05, 0], TIN, METAL, ALONG)];
/** An ultrasonic can: its rolled edge and the mesh. */
const sonar = ([d, h]) => [put(turned([[0, -0.5], [0.5, -0.5], [0.5, 0.47], [0.485, 0.5], [0.42, 0.5], [0.42, 0.42], [0, 0.42]]), [d, h, d], [0, 0, 0], TIN, METAL),
  { quad: moved(face([d * 0.84, 0, d * 0.84], '+y'), [0, h * 0.42 + 0.03, 0]), lit: true, texture: mesh(d) }, rod(d * 0.84, 0.05, [0, h * 0.42 + 0.01, 0], '#4a5057', METAL)];
const mesh = (d) => picture(`mesh|${d}`, d, d, (ctx, W, H) => { ctx.beginPath(); ctx.arc(W / 2, H / 2, W * 0.49, 0, 7); ctx.clip(); ctx.fillStyle = '#23272c'; ctx.fillRect(0, 0, W, H); ctx.strokeStyle = '#9aa1a8'; ctx.lineWidth = W / 90; for (let k = 0; k <= 22; k++) { const q = (k / 22) * W; ctx.beginPath(); ctx.moveTo(q, 0); ctx.lineTo(q, H); ctx.moveTo(0, q); ctx.lineTo(W, q); ctx.stroke(); } });
/** Round above: a lens of a motion sensor, a stick's cap. */
const dome = ([d, h], color) => [put(turned([[0, -0.5], [0.5, -0.5], [0.5, -0.32], ...range(10).map((k) => { const a = ((k + 1) / 10) * (Math.PI / 2); return [0.5 * Math.cos(a), -0.32 + 0.82 * Math.sin(a)]; })].map((p) => p.map((v) => Number(v.toFixed(4))))), [d, h, d], [0, 0, 0], color, GLOSS)];
/** A lens in its ribbed barrel, looking up. */
const lens = ([d, h], color) => [put(turned([[0, -0.5], [0.5, -0.5], [0.5, 0.46], [0.47, 0.5], [0.36, 0.5], [0.3, 0.3], [0, 0.3]]), [d, h, d], [0, 0, 0], color, GLOSS), ...range(5).map((k) => put(turned([[0.49, -0.5], [0.515, -0.5], [0.515, 0.5], [0.49, 0.5], [0.49, -0.5]]), [d, h * 0.05, d], [0, h * (0.05 + 0.08 * k), 0], color, METAL)),
  put(turned([[0, -0.5], [0.5, -0.5], [0.42, 0.05], [0.24, 0.4], [0, 0.5]]), [d * 0.6, d * 0.16, d * 0.6], [0, h * 0.3 + d * 0.08, 0], '#1c2450', { mat: 'gloss' })];
/** The square frame of a fan that blows up, its struts below, and the wheel in it. */
function casing([l, h, w], color) {
  const flat = RX(Math.PI / 2), out = [], t = h * 0.16;
  for (const s of [-1, 1]) out.push(put(holed(l, w, t, l * 0.93, 0, 0), [1, 1, 1], [0, s * (h - t) / 2, 0], color, GLOSS, flat));
  out.push(put(turned([[0.465, -0.5], [0.49, -0.5], [0.49, 0.5], [0.465, 0.5], [0.465, -0.5]]), [l, h - 2 * t - 0.02, l], [0, 0, 0], color, GLOSS));
  for (const x of [-1, 1]) for (const z of [-1, 1]) for (const s of [-1, 1]) out.push(rod(l * 0.08, 0.06, [x * l * 0.42, s * (h / 2 + 0.01), z * w * 0.42], '#050607', MATTE));
  for (const x of [-1, 1]) for (const z of [-1, 1]) out.push(rod(l * 0.11, h - 2 * t, [x * l * 0.42, 0, z * w * 0.42], color, GLOSS));
  for (const a of [0.25, 0.75, 1.25, 1.75]) out.push(box([l * 0.94, t * 0.7, l * 0.03], [0, -h / 2 + t / 2, 0], color, GLOSS, RY(a * Math.PI)));
  out.push(rod(l * 0.4, t * 0.9, [0, -h / 2 + t * 0.62, 0], color, GLOSS));
  return out;
}
const wheel = ([d, h], color, text, n) => fan([d, d, h], color, text, n).map((b) => ({ ...b, m: mul(RX(-Math.PI / 2), b.m) }));
/** A servo's horn: round ends, a row of holes, the screw at its low x. */
const arm = ([l, h, w], color) => {
  const ends = range(20).map((k) => { const a = -Math.PI / 2 + ((k % 10) / 9) * Math.PI + (k > 9 ? Math.PI : 0), r = (k > 9 ? 0.5 : 0.34) * w; return [(k > 9 ? -l / 2 + w / 2 : l / 2 - w * 0.34) + Math.cos(a) * r, -Math.sin(a) * r].map((v) => Number(v.toFixed(3))); });
  return [put(extruded(ends, h), [1, 1, 1], [0, 0, 0], color, GLOSS), rod(w * 1.25, h * 1.3, [-l / 2 + w * 0.62, 0, 0], color, GLOSS), rod(w * 0.5, 0.3, [-l / 2 + w * 0.62, h * 0.72, 0], STEEL, METAL),
    ...range(5).map((k) => rod(1, 0.05, [l / 2 - w * 0.4 - k * l * 0.11, h / 2 + 0.02, 0], '#5b6168', MATTE))];
};
/** One digit of seven segments, all lit. */
const digit = ([l, h, w], color) => [box([l, h, w], [0, 0, 0], BLACK, MATTE), { quad: face([l, h, w], '+y', 0.04), lit: false, texture: picture(`digit|${color}`, l, w, (ctx, W, H) => {
  ctx.fillStyle = '#160505'; ctx.fillRect(0, 0, W, H); ctx.strokeStyle = '#ff3b2e'; ctx.lineWidth = W * 0.15; ctx.lineCap = 'round';
  const [a, b, c] = [W * 0.2, W * 0.78, H * 0.5], g = W * 0.13;
  for (const [x0, y0, x1, y1] of [[a + g, H * 0.1, b - g, H * 0.1], [a + g, c, b - g, c], [a + g, H * 0.9, b - g, H * 0.9], [a, H * 0.1 + g, a, c - g], [b, H * 0.1 + g, b, c - g], [a, c + g, a, H * 0.9 - g], [b, c + g, b, H * 0.9 - g]]) { ctx.beginPath(); ctx.moveTo(x0, y0); ctx.lineTo(x1, y1); ctx.stroke(); }
}) }];
/** A light with its own controller: what glows takes the colour it is told. */
const pixel = ([l, h, w], color) => [box([l, h * 0.92, w], [0, -h * 0.04, 0], '#f4f4f1', { bevel: 0.0002 }), rod(Math.min(l, w) * 0.76, h * 0.1, [0, h * 0.44, 0], color, { ...GLOSS, lamp: true })];
export const DETAILS = { strip, pins, sockets, pinblock, jack, sonar, dome, lens, casing, wheel, arm, digit, pixel, pcb, plate, ic: (s, c, t, n) => ic(s, c, t, n), qfp: (s, c, t, n) => ic(s, c, t, n, true), header, terminal, electrolytic, fins, to220, usb, led, smd, button, radio, motor, propeller, fan, stepper, cowl, cell, print, screen, vents, knob, screw, coil };
/** What the 3-D body editor offers of them. */
export const DETAIL_NAMES = [['pcb::4', 'Circuit board'], ['ic:CHIP:8', 'Chip, legs on two sides'], ['qfp:MCU:12', 'Chip, legs on four sides'], ['to220:IRFZ44N', 'Transistor, TO-220'], ['smd', 'Small part to solder'], ['electrolytic:470 µF|35 V', 'Electrolytic capacitor'], ['header::8', 'Pin header'], ['terminal::3', 'Screw terminals'], ['usb:b', 'USB socket'], ['led', 'LED'], ['button', 'Push button'], ['radio:ESP32', 'Radio module'], ['plate::60', 'Plate with a round hole'], ['fins::8', 'Heat sink'], ['motor', 'Small motor, lying'], ['stepper:NEMA 17', 'Stepper motor'], ['coil', 'Coil'], ['propeller::2', 'Propeller'], ['fan::7', 'Fan wheel'], ['cell:18650', 'Round battery cell'], ['screen:scope', 'Screen with curves'], ['screen:red 12.04', 'Digits'], ['print:+z label', 'Printed label'], ['vents:+y:8', 'Sheet with holes'], ['knob', 'Knob'], ['screw', 'Screw']];
