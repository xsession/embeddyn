// The covers and joints of robots, for shapes whose `looks` names one: a chest, a head, limbs, joint housings, an arm's links, a
// cat. Each fills the box of its shape. Millimetres, the middle of the box at 0; x is forward, y up, z to the right.
import { box, cached, GLOSS, MATTE, METAL, put, range, rod, RUBBER, turned } from './detail3d.js';
import { mul, RX, RY, RZ, T } from './render3d.js';

const SIDEWAYS = RX(Math.PI / 2), ALONG = RZ(-Math.PI / 2), DARK = '#2a2f36', STEEL = '#b9c0c8', INK = '#0c0e12', GLOW = '#58d0ff';
/** A colour nearer to black (by < 0) or to white. */
const tint = (hex, by) => `#${[1, 3, 5].map((k) => { const v = parseInt(hex.slice(k, k + 2), 16); return Math.round(by < 0 ? v * (1 + by) : v + (255 - v) * by).toString(16).padStart(2, '0'); }).join('')}`;
const shines = (light = 0.05, reach = 0.05) => ({ emissive: true, glow: 0.5, light, reach });
/** Bodies set elsewhere, as one. */
const set = (matrix, bodies) => bodies.map((b) => ({ ...b, m: mul(matrix, b.m) }));

/** A smooth skin through rounded sections, from the lowest up: [y, half length, half width, x, z, how square: 2 is an ellipse]. Between the
 *  sections it bends without overshooting. */
const skin = cached('skin', (sections, sides = 48, fine = 5) => {
  const rows = [], last = sections.length - 1, full = sections.map(([y, a, b, x = 0, z = 0, e = 2]) => [y, a, b, x, z, e]);
  const slope = (k, c) => {
    if (!k || k === last) return 0;
    const [p, q, r] = [full[k - 1], full[k], full[k + 1]], u = (q[c] - p[c]) / (q[0] - p[0] || 1e-6), v = (r[c] - q[c]) / (r[0] - q[0] || 1e-6);
    return u * v <= 0 ? 0 : (2 * u * v) / (u + v);
  };
  for (let k = 0; k < last; k++) for (let s = 0; s < fine; s++) {
    const t = s / fine, d = full[k + 1][0] - full[k][0], h = [2 * t ** 3 - 3 * t ** 2 + 1, t ** 3 - 2 * t ** 2 + t, 3 * t ** 2 - 2 * t ** 3, t ** 3 - t ** 2];
    rows.push(full[k].map((v, c) => (c ? h[0] * v + h[1] * d * slope(k, c) + h[2] * full[k + 1][c] + h[3] * d * slope(k + 1, c) : v + t * d)));
  }
  rows.push(full[last]);
  const power = (c, e) => Math.sign(c) * Math.abs(c) ** (2 / e), v = [], n = [], f = [];
  const at = (r, i) => { const [y, a, b, x, z, e] = rows[r], q = ((i + 0.5) / sides) * 2 * Math.PI; return [x + a * power(Math.cos(q), e), y, z - b * power(Math.sin(q), e)]; };
  const less = (p, q) => p.map((w, k) => w - q[k]);
  rows.forEach((row, r) => { for (let i = 0; i < sides; i++) {
    const p = at(r, i), u = less(at(r, i + 1), at(r, i - 1)), w = less(at(Math.min(r + 1, rows.length - 1), i), at(Math.max(r - 1, 0), i));
    const c = [u[1] * w[2] - u[2] * w[1], u[2] * w[0] - u[0] * w[2], u[0] * w[1] - u[1] * w[0]], out = (p[0] - row[3]) * c[0] + (p[2] - row[4]) * c[2] < 0 ? -1 : 1, long = (Math.hypot(...c) || 1) * out;
    v.push(p); n.push(c.map((q) => q / long));
    if (r) { const j = (i + 1) % sides, o = (r - 1) * sides, q = r * sides; f.push([o + i, q + i, q + j, o + j]); }
  } });
  for (const [r, way] of [[0, -1], [rows.length - 1, 1]]) {                // closed below and above
    const from = v.length; for (let i = 0; i < sides; i++) { v.push(at(r, i)); n.push([0, way, 0]); }
    f.push(way < 0 ? range(sides).map((i) => from + i) : range(sides).map((i) => from + sides - 1 - i));
  }
  return { v, n, f };
});
/** A skin whose sections are in parts of the box: 0.5 is its edge. */
const shell = ([l, h, w], sections, color, more = GLOSS, turn = null, at = [0, 0, 0]) => put(skin(sections), [l, h, w], at, color, more, turn);
const RIM = [[0, -0.5], [0.45, -0.5], [0.5, -0.42], [0.5, 0.42], [0.45, 0.5], [0, 0.5]];
/** A motor's housing about z, as wide as `w`: two caps with screws, a groove between them. */
function drum(d, w, color, accent = STEEL) {
  const out = [put(turned(RIM), [d * 0.92, w * 0.9, d * 0.92], [0, 0, 0], tint(color, -0.25), METAL, SIDEWAYS)];
  for (const s of [-1, 1]) {
    out.push(put(turned(RIM), [d, w * 0.36, d], [0, 0, s * w * 0.26], color, GLOSS, SIDEWAYS), put(turned([[0.3, -0.5], [0.36, -0.5], [0.36, 0.5], [0.3, 0.5], [0.3, -0.5]]), [d, w * 0.03, d], [0, 0, s * w * 0.448], accent, METAL, SIDEWAYS), rod(d * 0.34, w * 0.03, [0, 0, s * w * 0.442], tint(color, 0.12), METAL, SIDEWAYS));
    for (const k of range(6)) { const a = (k + 0.5) * Math.PI / 3; out.push(rod(d * 0.055, w * 0.02, [Math.cos(a) * d * 0.41, Math.sin(a) * d * 0.41, s * w * 0.446], STEEL, METAL, SIDEWAYS)); }
  }
  return out;
}
/** A joint's housing in its ball; `text` is the axis it turns about. */
const joint = ([d], color, text) => set(text === 'x' ? RY(Math.PI / 2) : text === 'y' ? RX(Math.PI / 2) : T(0, 0, 0), drum(d * 0.96, d * 0.92, color));

// -- a humanoid ------------------------------------------------------------------------------------------------------------------------
/** Chest, belly and what it carries on its back. */
function torso([l, h, w], color) {
  const S = [l, h, w], out = [
    shell(S, [[-0.64, 0.3, 0.24, 0, 0, 2.6], [-0.42, 0.36, 0.3, 0, 0, 2.6], [0, 0.36, 0.33, 0, 0, 2.6]], DARK, RUBBER),
    shell(S, [[-0.16, 0.36, 0.35, 0.02, 0, 3], [-0.13, 0.41, 0.38, 0.03, 0, 3], [0.06, 0.45, 0.47, 0.03, 0, 3.4], [0.24, 0.46, 0.5, 0.03, 0, 3.4], [0.36, 0.42, 0.47, 0.02, 0, 3], [0.45, 0.32, 0.34, 0, 0, 2.6], [0.49, 0.2, 0.2, 0, 0, 2.2]], color),
    shell(S, [[-0.1, 0.05, 0.27, -0.42, 0, 4], [-0.06, 0.08, 0.3, -0.42, 0, 4], [0.27, 0.08, 0.3, -0.42, 0, 4], [0.32, 0.05, 0.27, -0.42, 0, 4]], DARK, MATTE)];
  for (const k of range(6)) out.push(shell(S, [[-0.015, 0.365, 0.31, 0, 0, 2.6], [0, 0.385, 0.33, 0, 0, 2.6], [0.015, 0.365, 0.31, 0, 0, 2.6]], '#3b424c', RUBBER, null, [0, h * (-0.59 + k * 0.075), 0]));
  for (const k of range(5)) out.push(box([l * 0.012, h * 0.012, w * 0.36], [-l * 0.5, h * (0.03 + k * 0.035), 0], INK, MATTE));
  out.push(rod(w * 0.26, h * 0.03, [0, h * 0.485, 0], DARK, METAL));
  for (const s of [-1, 1]) out.push(put(turned(RIM), [l * 0.5, w * 0.05, l * 0.5], [0, h * 0.42 - 6, s * w * 0.475], DARK, METAL, SIDEWAYS));
  return out;
}
/** A dark window on the front, with a light in it. */
const badge = ([l, h, w]) => [shell([l, h, w], [[-0.5, 0.3, 0.38, 0, 0, 4], [-0.4, 0.48, 0.48, 0, 0, 5], [0.4, 0.48, 0.48, 0, 0, 5], [0.5, 0.3, 0.38, 0, 0, 4]], INK),
  put(turned([[0.38, -0.5], [0.5, -0.5], [0.5, 0.5], [0.38, 0.5], [0.38, -0.5]]), [h * 0.42, 1, h * 0.42], [l * 0.49, h * 0.08, 0], GLOW, shines(0.03), ALONG), rod(h * 0.14, 1, [l * 0.49, h * 0.08, 0], GLOW, shines(0.02), ALONG),
  ...range(4).map((k) => box([0.8, h * 0.05, w * 0.09], [l * 0.49, -h * 0.29, (k - 1.5) * w * 0.12], k < 3 ? '#5fe08a' : '#2b3a33', k < 3 ? { emissive: true, glow: 0.3 } : MATTE))];
const pelvis = ([l, h, w], color) => [shell([l, h, w], [[-0.5, 0.22, 0.2, 0, 0, 2.6], [-0.36, 0.38, 0.32, 0, 0, 2.8], [-0.05, 0.46, 0.46, 0, 0, 3], [0.2, 0.48, 0.5, 0, 0, 3.2], [0.4, 0.42, 0.4, 0, 0, 3], [0.5, 0.34, 0.3, 0, 0, 2.6]], color),
  shell([l, h, w], [[-0.06, 0.05, 0.2, 0.44, 0, 4], [0, 0.06, 0.24, 0.44, 0, 4], [0.2, 0.06, 0.24, 0.45, 0, 4], [0.26, 0.05, 0.2, 0.44, 0, 4]], '#e8eaee'), ...[-1, 1].map((s) => put(turned(RIM), [l * 0.5, w * 0.03, l * 0.5], [0, h * 0.12, s * w * 0.5], STEEL, METAL, SIDEWAYS))];
const neck = ([d, h], color) => [rod(d * 0.72, h * 1.3, [0, -h * 0.15, 0], color, METAL), ...range(5).map((k) => put(turned([[0, -0.5], [0.42, -0.5], [0.5, 0], [0.42, 0.5], [0, 0.5]]), [d, h * 0.2, d], [0, h * (-0.6 + k * 0.24), 0], tint(color, -0.2), RUBBER))];
/** A head without its face: looks `visor` is that. */
const head = ([l, h, w], color) => [shell([l, h, w], [[-0.5, 0.2, 0.2, 0.02, 0, 2.2], [-0.44, 0.3, 0.3, 0.04, 0, 2.3], [-0.25, 0.41, 0.41, 0.03, 0, 2.5], [0.05, 0.48, 0.47, 0, 0, 2.5], [0.25, 0.47, 0.46, -0.01, 0, 2.4], [0.4, 0.37, 0.36, -0.03, 0, 2.2], [0.47, 0.22, 0.22, -0.04, 0, 2], [0.5, 0.04, 0.04, -0.05, 0, 2]], color),
  ...[-1, 1].flatMap((s) => [put(turned(RIM), [l * 0.4, w * 0.07, l * 0.4], [-l * 0.04, 0, s * w * 0.47], DARK, GLOSS, SIDEWAYS), put(turned([[0.4, -0.5], [0.5, -0.5], [0.5, 0.5], [0.4, 0.5], [0.4, -0.5]]), [l * 0.28, w * 0.012, l * 0.28], [-l * 0.04, 0, s * w * 0.506], GLOW, shines(0.02), SIDEWAYS)])];
/** The curved window before its eyes: it reaches back into the head from the front of its box. */
const visor = ([l, h, w]) => { const deep = w * 0.75, x = l / 2 - deep / 2, S = [deep, h, w]; return [shell(S, [[-0.5, 0.42, 0.44, 0, 0, 2.6], [-0.38, 0.47, 0.49, 0, 0, 2.7], [0, 0.5, 0.5, 0, 0, 2.7], [0.38, 0.47, 0.49, 0, 0, 2.7], [0.5, 0.42, 0.44, 0, 0, 2.6]], INK, { mat: 'gloss' }, null, [x, 0, 0]),
  ...[-1, 1].map((s) => put(turned([[0, -0.5], [0.5, -0.5], [0.4, 0.5], [0, 0.5]]), [h * 0.3, 2, h * 0.3], [l / 2 - w * 0.012, 0, s * w * 0.21], GLOW, shines(0.04), ALONG))]; };
const LIMBS = {
  upper: [[-0.52, 0.3, 0.3], [-0.46, 0.38, 0.38], [-0.1, 0.43, 0.43], [0.25, 0.5, 0.48], [0.46, 0.44, 0.42], [0.52, 0.32, 0.32]],
  fore: [[-0.52, 0.28, 0.28], [-0.46, 0.36, 0.36], [0, 0.45, 0.43], [0.25, 0.5, 0.48], [0.45, 0.42, 0.42], [0.52, 0.3, 0.3]],
  thigh: [[-0.52, 0.3, 0.32], [-0.46, 0.4, 0.4, 0], [-0.1, 0.45, 0.45, 0.01], [0.22, 0.5, 0.5, 0], [0.44, 0.48, 0.47, 0], [0.52, 0.36, 0.36, 0]],
  shin: [[-0.52, 0.24, 0.26], [-0.46, 0.31, 0.32], [-0.2, 0.36, 0.38, -0.02], [0.15, 0.49, 0.47, -0.05], [0.33, 0.48, 0.47, -0.03], [0.46, 0.4, 0.42], [0.52, 0.3, 0.32]],
};
/** The cover of an upright limb, thicker above, over a dark tube; `text`: one of LIMBS. */
const limb = ([d, h, w], color, text) => [shell([d, h, w], LIMBS[text] || LIMBS.upper, color, GLOSS), rod(d * 0.42, h * 1.12, [0, 0, 0], DARK, METAL),
  shell([d, h, w], [[-0.32, 0.02, 0.03, 0.34, 0, 2.2], [-0.27, 0.06, 0.12, 0.39, 0, 2.6], [-0.2, 0.07, 0.17, 0.4, 0, 2.8], [0.17, 0.07, 0.18, 0.455, 0, 2.8], [0.24, 0.06, 0.12, 0.445, 0, 2.6], [0.29, 0.02, 0.03, 0.4, 0, 2.2]], DARK, MATTE)];
/** A shoe with its sole; the toes are at high x. */
const foot = ([l, h, w], color) => [shell([l, h, w], [[-0.5, 0.485, 0.46, 0, 0, 4], [-0.4, 0.5, 0.5, 0, 0, 4], [-0.22, 0.5, 0.5, 0, 0, 4], [-0.18, 0.48, 0.48, 0, 0, 4]], '#17191d', RUBBER),
  shell([l, h, w], [[-0.2, 0.485, 0.47, 0, 0, 3.6], [0, 0.48, 0.47, 0, 0, 3.4], [0.3, 0.4, 0.42, -0.07, 0, 3], [0.7, 0.22, 0.34, -0.17, 0, 2.6], [0.95, 0.16, 0.28, -0.17, 0, 2.4]], '#dfe2e7'), shell([l, h, w], [[-0.17, 0.13, 0.485, 0.37, 0, 3], [0.1, 0.13, 0.475, 0.365, 0, 3], [0.34, 0.1, 0.41, 0.33, 0, 2.6], [0.42, 0.05, 0.3, 0.29, 0, 2.2]], color, RUBBER)];
/** A hand that hangs down, its thumb to the front. */
function hand([l, h, w], color) {
  const out = [shell([l, h, w], [[-0.06, 0.42, 0.36, 0, 0, 3], [0, 0.46, 0.42, 0, 0, 3], [0.25, 0.42, 0.44, 0, 0, 3], [0.42, 0.3, 0.42, 0, 0, 2.6], [0.52, 0.26, 0.4, 0, 0, 2.4]], '#dfe2e7')];
  const bone = (d, long, at, turn = null) => put(turned([[0, -0.5], [0.3, -0.5], [0.46, -0.42], [0.5, -0.3], [0.5, 0.4], [0.42, 0.5], [0, 0.5]], 20), [d, long, d], at, color, RUBBER, turn);
  for (const k of range(4)) { const x = (k - 1.5) * l * 0.21, long = h * [0.2, 0.23, 0.24, 0.21][k]; out.push(bone(l * 0.19, long, [x, -h * 0.05 - long / 2, 0]), bone(l * 0.17, long, [x, -h * 0.03 - long * 1.45, w * 0.03])); }
  out.push(bone(l * 0.2, h * 0.27, [l * 0.52, h * 0.06, 0], RZ(0.45)), bone(l * 0.18, h * 0.22, [l * 0.64, -h * 0.13, 0], RZ(0.12)));
  return out;
}

// -- an arm on a post -----------------------------------------------------------------------------------------------------------------
/** The post of an arm: a flange with its bolts, a column, the bearing on top. */
const pedestal = ([d, h], color) => [put(turned([[0, -0.5], [0.5, -0.5], [0.5, 0.42], [0.47, 0.5], [0, 0.5]]), [d, d * 0.12, d], [0, -h / 2 + d * 0.06, 0], color, METAL), ...range(6).map((k) => put(turned(RIM), [d * 0.08, d * 0.05, d * 0.08], [Math.cos(k * Math.PI / 3) * d * 0.43, -h / 2 + d * 0.14, Math.sin(k * Math.PI / 3) * d * 0.43], STEEL, METAL)),
  put(turned([[0, -0.5], [0.37, -0.5], [0.33, -0.36], [0.33, 0.3], [0.43, 0.42], [0.43, 0.5], [0, 0.5]]), [d, h - d * 0.2, d], [0, d * 0.02, 0], '#e8eaee', GLOSS), put(turned(RIM), [d * 0.94, d * 0.075, d * 0.94], [0, h / 2 - d * 0.04, 0], color, METAL),
  box([d * 0.05, h * 0.16, d * 0.26], [d * 0.325, h * 0.08, 0], INK, GLOSS), rod(d * 0.05, 1, [d * 0.352, h * 0.12, 0], '#5fe08a', shines(0.02), ALONG), rod(d * 0.13, d * 0.14, [-d * 0.36, -h / 2 + d * 0.26, 0], INK, RUBBER, ALONG)];
/** What turns on the post: a round plate with two cheeks for the shoulder, whose axis is z at its top. */
const turret = ([d, h], color) => [put(turned(RIM), [d, h * 0.4, d], [0, -h * 0.29, 0], color, GLOSS), ...[-1, 1].flatMap((s) => [box([d * 0.6, h * 0.62, d * 0.1], [0, h * 0.19, s * d * 0.415], color, { ...GLOSS, bevel: 0.002 }), rod(d * 0.6, d * 0.1, [0, h * 0.5, s * d * 0.415], color, GLOSS, SIDEWAYS), rod(d * 0.36, d * 0.03, [0, h * 0.5, s * d * 0.475], DARK, METAL, SIDEWAYS)])];
/** A link of an arm along the longest side of its box: the joint's motor at the low end, a beam that gets thinner, the fork of the next one. */
function link(dims, color) {
  const [l, h, w] = dims, up = h > l, long = up ? h : l, tall = up ? l : h, S = [tall, long, w];
  const bodies = [shell(S, [[-0.46, 0.44, 0.44, 0, 0, 3.4], [-0.38, 0.5, 0.5, 0, 0, 3.6], [0.2, 0.41, 0.43, 0, 0, 3.6], [0.44, 0.37, 0.38, 0, 0, 3.4], [0.5, 0.3, 0.32, 0, 0, 3]], color),
    ...[-1, 1].map((s) => shell(S, [[-0.28, 0.1, 0.03, 0, s * 0.48, 4], [-0.24, 0.24, 0.03, 0, s * 0.48, 4], [0.12, 0.17, 0.03, 0, s * 0.43, 4], [0.17, 0.08, 0.03, 0, s * 0.42, 4]], tint(color, -0.45), MATTE)),
    ...set(T(0, -long / 2, 0), drum(tall * 1.28, w * 1.12, DARK, color)),
    rod(tall * 0.13, long * 0.66, [-tall * 0.52, -long * 0.02, 0], INK, RUBBER), ...[-0.24, 0.02, 0.26].map((k) => box([tall * 0.22, tall * 0.12, w * 0.24], [-tall * 0.49, long * k, 0], STEEL, METAL))];
  return up ? bodies : set(ALONG, bodies);
}
/** A gripper that holds its load; it comes from low x. */
function gripper([d], color) {
  const out = [put(turned([[0, -0.5], [0.5, -0.5], [0.5, 0.5], [0, 0.5]]), [d * 0.62, d * 0.62, d * 0.62], [0, 0, 0], color, GLOSS), put(turned(RIM), [d * 0.6, d * 0.16, d * 0.6], [-d * 0.56, 0, 0], STEEL, METAL, ALONG), box([d * 0.2, d * 0.34, d * 0.9], [-d * 0.41, 0, 0], DARK, METAL)];
  for (const s of [-1, 1]) out.push(box([d * 0.8, d * 0.26, d * 0.07], [0, 0, s * d * 0.41], DARK, METAL), box([d * 0.42, d * 0.24, d * 0.07], [d * 0.12, 0, s * d * 0.345], '#16181b', RUBBER));
  return out;
}

// -- a cat ----------------------------------------------------------------------------------------------------------------------------
/** The body of a cat, its head at high x. */
const catbody = ([l, h, w], color) => {
  const S = [h, l, w], lay = (rows) => rows.map(([y, a, b, x = 0, z = 0, e = 2.3]) => [y, a, b, -x, z, e]);                 // drawn upright, laid down: -x is up
  return [shell(S, lay([[-0.52, 0.08, 0.1, 0.24], [-0.5, 0.2, 0.26, 0.16], [-0.44, 0.36, 0.43, 0.06], [-0.32, 0.46, 0.52, 0], [-0.1, 0.41, 0.46, 0.05], [0.1, 0.43, 0.46, 0.03], [0.3, 0.49, 0.52, 0], [0.41, 0.42, 0.44, 0.06], [0.48, 0.32, 0.33, 0.16], [0.52, 0.2, 0.22, 0.26]]), color, GLOSS, ALONG),
    shell(S, lay([[-0.2, 0.12, 0.2, -0.28], [-0.16, 0.14, 0.28, -0.3], [0.24, 0.14, 0.3, -0.36], [0.34, 0.1, 0.18, -0.32]]), '#f0e6d8', GLOSS, ALONG),
    ...[-0.32, 0.31].map((x) => shell(S, lay([[x - 0.012, x < 0 ? 0.468 : 0.497, x < 0 ? 0.528 : 0.53, 0], [x + 0.012, x < 0 ? 0.468 : 0.497, x < 0 ? 0.528 : 0.53, 0]]), DARK, RUBBER, ALONG))];
};
/** The hatch on its back: the electronics under a dark window. */
const hatch = ([l, h, w], color) => [shell([l, h, w], [[-0.5, 0.5, 0.5, 0, 0, 5], [0.2, 0.49, 0.48, 0, 0, 5], [0.5, 0.46, 0.4, 0, 0, 5]], color), box([l * 0.4, 0.8, w * 0.5], [l * 0.2, h / 2, 0], INK, GLOSS), ...range(3).map((k) => box([l * 0.03, 1, w * 0.1], [l * (0.08 + k * 0.06), h / 2 + 0.3, 0], '#5fe08a', { emissive: true, glow: 0.4 })), ...range(6).map((k) => box([l * 0.02, 0.8, w * 0.5], [-l * (0.12 + k * 0.05), h / 2, 0], INK, MATTE))];
/** The head in its ball, the neck down and back to the body, the eyes in front. */
const cathead = ([d], color) => [shell([d, d, d], [[-0.46, 0.2, 0.2, 0.06], [-0.4, 0.34, 0.33, 0.05], [-0.15, 0.47, 0.49, 0.02], [0.08, 0.5, 0.52, 0], [0.28, 0.43, 0.46, -0.02], [0.42, 0.28, 0.32, -0.04], [0.49, 0.08, 0.1, -0.05]], color),
  put(skin([[-0.5, 0.2, 0.2], [-0.4, 0.42, 0.42], [-0.2, 0.5, 0.5], [0.5, 0.42, 0.42]]), [d * 0.62, d * 0.86, d * 0.62], [-d * 0.36, -d * 0.32, 0], DARK, RUBBER, RZ(-0.85)),
  ...[-1, 1].flatMap((s) => { const turn = mul(RY(-s * 0.5), ALONG), at = (r) => [Math.cos(0.5) * r * d, d * 0.09, s * Math.sin(0.5) * r * d]; return [put(turned(RIM), [d * 0.25, d * 0.06, d * 0.25], at(0.485), INK, GLOSS, turn), put(turned(RIM), [d * 0.18, d * 0.03, d * 0.18], at(0.515), '#8fe36a', shines(0.02, 0.02), turn), put(turned(RIM), [d * 0.17, d * 0.02, d * 0.05], at(0.532), INK, GLOSS, turn)]; })];
const muzzle = ([l, h, w], color) => [shell([l, h, w], [[-0.5, 0.3, 0.3, -0.06], [-0.3, 0.44, 0.44, 0], [0.05, 0.5, 0.5, 0], [0.35, 0.36, 0.36, -0.08], [0.5, 0.14, 0.16, -0.16]], color), put(skin([[-0.5, 0.1, 0.1], [0, 0.4, 0.38], [0.4, 0.5, 0.5], [0.5, 0.36, 0.4]]), [l * 0.16, h * 0.28, w * 0.28], [l * 0.42, h * 0.24, 0], '#3a2622', GLOSS),
  ...[-1, 1].flatMap((s) => [-0.18, 0, 0.18].map((k) => rod(0.6, w * 0.8, [l * 0.2, h * (0.02 + k * 0.3), s * w * 0.72], '#f4f4f4', GLOSS, mul(RY(s * 0.25), RX(Math.PI / 2 - s * k)))))];
const ear = ([l, h, w], color) => [[1, color, 0, GLOSS], [0.72, '#f0b9a0', l * 0.24, MATTE]].map(([k, c, x, more]) => shell([l * k, h * k, w * k * 1.35], [[-0.5, 0.5, 0.5, 0, 0, 2.4], [-0.3, 0.48, 0.48, 0, 0, 2.4], [0.2, 0.3, 0.26, 0, 0, 2.2], [0.46, 0.12, 0.08, 0, 0, 2], [0.5, 0.04, 0.03, 0, 0, 2]], c, more, null, [x, -h * (1 - k) * 0.4, 0]));
const paw = ([d], color) => [shell([d, d, d], [[-0.5, 0.42, 0.4, 0.06, 0, 2.6], [-0.38, 0.54, 0.48, 0.08, 0, 2.6], [-0.1, 0.5, 0.46, 0.06], [0.2, 0.36, 0.36, 0], [0.5, 0.24, 0.24, 0]], color, RUBBER), ...[-1, 0, 1].map((k) => put(turned([[0, -0.5], [0.35, -0.42], [0.5, 0], [0.35, 0.42], [0, 0.5]], 20), [d * 0.34, d * 0.5, d * 0.32], [d * (0.52 - Math.abs(k) * 0.08), -d * 0.24, k * d * 0.27], color, RUBBER, ALONG))];
/** A piece of a tail, its thin end at high y. */
const tail = ([d, h], color) => [put(turned([[0, -0.52], [0.36, -0.52], [0.5, -0.4], [0.47, 0.42], [0.34, 0.52], [0, 0.52]]), [d, h, d], [0, 0, 0], color, GLOSS), rod(d * 0.62, h * 1.1, [0, 0, 0], DARK, RUBBER)];
/** A finger over its ball: `size` is the straight piece above the tip. */
const fingertip = ([d, h], color) => { const w = d * 1.03; return [shell([w, h, w], [[-0.5 - d * 0.5 / h, 0.1, 0.1, 0.02], [-0.5 - d * 0.44 / h, 0.28, 0.27, 0.01], [-0.5 - d * 0.28 / h, 0.44, 0.42], [-0.5, 0.52, 0.5], [-0.2, 0.53, 0.52], [0.05, 0.49, 0.49], [0.2, 0.53, 0.53], [0.5, 0.52, 0.52]], color, { mat: 'plastic' }),
  put(skin([[-0.5, 0.2, 0.2, 0, 0, 2.2], [-0.3, 0.44, 0.44, 0, 0, 2.6], [0.3, 0.5, 0.48, 0, 0, 2.8], [0.5, 0.3, 0.36, 0, 0, 2.4]]), [w * 0.12, h * 0.26, w * 0.6], [w * 0.49, -h * 0.42, 0], '#f0cdbd', GLOSS, RZ(-0.06)), put(turned(RIM), [w * 1.2, h * 0.16, w * 1.2], [0, h * 0.46, 0], DARK, RUBBER)]; };

export const ROBOT = { joint, torso, badge, pelvis, neck, head, visor, limb, foot, hand, pedestal, turret, link, gripper, catbody, hatch, cathead, muzzle, ear, paw, tail, fingertip };
/** What the editors offer of them. */
export const ROBOT_NAMES = [['joint:z', 'Joint housing, about z'], ['joint:x', 'Joint housing, about x'], ['joint:y', 'Joint housing, about y'], ['torso', 'Robot chest'], ['badge', 'Lit window'], ['pelvis', 'Robot hips'], ['neck', 'Robot neck'], ['head', 'Robot head'], ['visor', 'Robot face'], ['limb:upper', 'Upper arm'], ['limb:fore', 'Forearm'], ['limb:thigh', 'Thigh'], ['limb:shin', 'Shin'], ['foot', 'Robot foot'], ['hand', 'Robot hand'],
  ['pedestal', 'Post of an arm'], ['turret', 'Turning base of an arm'], ['link', 'Link of an arm'], ['gripper', 'Gripper with its load'], ['catbody', 'Cat: body'], ['hatch', 'Cat: hatch on its back'], ['cathead', 'Cat: head'], ['muzzle', 'Cat: muzzle'], ['ear', 'Cat: ear'], ['paw', 'Cat: paw'], ['tail', 'Cat: piece of the tail'], ['fingertip', 'Finger']];
