// A dependency-free 3-D drawing kit shared by the catalog's part preview, the boards, the breadboard's 3-D view and the
// "Arduino part" body of the Design workspace's 3-D view. paint() draws with WebGL (gl3d.js); where there is none, with a
// flat-shaded painter on the 2-D canvas.
//
// Catalog parts carry their shape as primitives in millimetres (embeddyn/mechatronics/arduino_parts.py):
//   { t: 'box' | 'cyl', s: [x, y, z], p: [x, y, z], c: '#rrggbb', r?: [rx, ry, rz] deg, e?: glows, m?: moves,
//     a?: 'x' | 'y' | 'z' | 'slide', o?: [x, z] pivot }
// x is the part's length, y is up, z its width. A cylinder's axis is y.
import { api } from './store.js';
import { render } from './gl3d.js';

// -- math (column-major 4x4) --------------------------------------------------------------------------------------
export const normalize = (v) => { const l = Math.hypot(...v) || 1; return v.map((x) => x / l); };
export const sub = (a, b) => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
export const cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
export const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
export const I = () => [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1];
export function mul(a, b) {
  const r = new Array(16);
  for (let c = 0; c < 4; c++) for (let k = 0; k < 4; k++) {
    r[c * 4 + k] = a[k] * b[c * 4] + a[4 + k] * b[c * 4 + 1] + a[8 + k] * b[c * 4 + 2] + a[12 + k] * b[c * 4 + 3];
  }
  return r;
}
export const T = (x, y, z) => [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, x, y, z, 1];
export const S = (x, y, z) => [x, 0, 0, 0, 0, y, 0, 0, 0, 0, z, 0, 0, 0, 0, 1];
export const RX = (a) => { const c = Math.cos(a), s = Math.sin(a); return [1, 0, 0, 0, 0, c, s, 0, 0, -s, c, 0, 0, 0, 0, 1]; };
export const RY = (a) => { const c = Math.cos(a), s = Math.sin(a); return [c, 0, -s, 0, 0, 1, 0, 0, s, 0, c, 0, 0, 0, 0, 1]; };
export const RZ = (a) => { const c = Math.cos(a), s = Math.sin(a); return [c, s, 0, 0, -s, c, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]; };
export const chain = (...ms) => ms.reduce((a, b) => mul(a, b), I());
export const apply = (m, v) => [m[0] * v[0] + m[4] * v[1] + m[8] * v[2] + m[12], m[1] * v[0] + m[5] * v[1] + m[9] * v[2] + m[13], m[2] * v[0] + m[6] * v[1] + m[10] * v[2] + m[14]];
const RAD = Math.PI / 180;

// -- meshes (unit size, centred) ------------------------------------------------------------------------------------
export const BOX = (() => {
  const v = [[-.5, -.5, -.5], [.5, -.5, -.5], [.5, .5, -.5], [-.5, .5, -.5], [-.5, -.5, .5], [.5, -.5, .5], [.5, .5, .5], [-.5, .5, .5]];
  const f = [[0, 3, 2, 1], [4, 5, 6, 7], [0, 1, 5, 4], [2, 3, 7, 6], [1, 2, 6, 5], [0, 4, 7, 3]];
  return { v, f, kind: 'box' };
})();
function cylinder(n, sides) {
  const v = [], f = [];
  for (let i = 0; i < n; i++) { const a = (i / n) * Math.PI * 2; v.push([Math.cos(a) * .5, -.5, Math.sin(a) * .5], [Math.cos(a) * .5, .5, Math.sin(a) * .5]); }
  for (let i = 0; i < n; i++) { const j = (i + 1) % n; f.push([2 * i, 2 * i + 1, 2 * j + 1, 2 * j]); }
  f.push([...Array(n).keys()].map((i) => 2 * i));
  f.push([...Array(n).keys()].map((i) => 2 * (n - 1 - i) + 1));
  return { v, f, kind: 'round', sides };
}
/** A turned body: [[radius, height], ...] from the bottom up, around y. A point given twice makes a sharp edge. */
export function lathe(profile, sides = 28) {
  const v = [], n = [], f = [];
  profile.forEach(([r, y], k) => {
    const a = profile[k - 1], b = profile[k + 1], same = (p) => p && p[0] === r && p[1] === y;
    const from = !a || same(a) ? [r, y] : a, to = !b || same(b) ? [r, y] : b;
    const slope = normalize([to[1] - from[1], -(to[0] - from[0])]);
    for (let i = 0; i < sides; i++) { const t = (i / sides) * Math.PI * 2; v.push([Math.cos(t) * r, y, Math.sin(t) * r]); n.push([Math.cos(t) * slope[0], slope[1], Math.sin(t) * slope[0]]); }
    if (a && !same(a)) for (let i = 0; i < sides; i++) { const j = (i + 1) % sides, o = (k - 1) * sides, q = k * sides; f.push(!a[0] ? [o + i, q + i, q + j] : !r ? [o + i, q + i, o + j] : [o + i, q + i, q + j, o + j]); }       // at a tip: three corners, so that it has a normal
  });
  return { v, n, f };
}
/** A round rod along points, as a bent wire has it: in metres, to draw with the unit matrix. */
export function tube(points, radius, sides = 10) {
  const v = [], n = [], f = [];
  let side = null;
  points.forEach((p, k) => {
    const along = normalize(sub(points[Math.min(k + 1, points.length - 1)], points[Math.max(k - 1, 0)]));
    side = side ? sub(side, along.map((c) => c * dot(side, along))) : cross(along, Math.abs(along[1]) < 0.9 ? [0, 1, 0] : [1, 0, 0]);     // carried along: no twist
    side = normalize(side);
    const up = cross(along, side);
    for (let i = 0; i < sides; i++) {
      const t = (i / sides) * Math.PI * 2, d = side.map((c, q) => c * Math.cos(t) + up[q] * Math.sin(t));
      v.push(p.map((c, q) => c + d[q] * radius)); n.push(d);
    }
    if (k) for (let i = 0; i < sides; i++) { const j = (i + 1) % sides, o = (k - 1) * sides, q = k * sides; f.push([o + i, o + j, q + j, q + i]); }
  });
  f.push([...Array(sides).keys()].reverse(), [...Array(sides).keys()].map((i) => (points.length - 1) * sides + i));
  return { v, n, f };
}
export const CYL = cylinder(20, 44);
export const CYL8 = cylinder(8, 18);           // for the many small round things (matrix dots, legs)

export function rgb(hex) {
  const m = /^#?([0-9a-f]{6})$/i.exec(hex || '');
  const n = m ? parseInt(m[1], 16) : 0x888888;
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
}

// -- catalog shapes ---------------------------------------------------------------------------------------------------
let shapeTable = null, shapeLoad = null;
/** The Arduino parts by id ({model, kind, shape, size_mm, pins, ...}); null until loadShapes() has answered. */
export const shapes = () => shapeTable;
export function loadShapes() {
  shapeLoad ??= api('arduino/parts').then((table) => { shapeTable = table; return table; }).catch((error) => { shapeLoad = null; throw error; });
  return shapeLoad;
}

// -- display glass ---------------------------------------------------------------------------------------------------
// A display part carries `panel` (arduino_parts.py): the dot matrix of its glass (pixels, active_mm, pitch_mm), where
// dot (0, 0) is on the part and which way columns and rows run (origin, u, v), and how one dot looks (dot, fill, on,
// off, color). glassTexture() turns a frame of the display (ImageData at the glass resolution, as the controller
// model serves it) into the picture of the glass: one block of k x k texels per dot, so a dot keeps its shape, its
// gap to the next one and its place. Without a frame it draws a test pattern that shows the matrix and its origin.
const hex = (c) => rgb(c);
function testPattern(panel) {
  const [w, h] = panel.pixels, data = new Uint8ClampedArray(w * h * 4);
  const colour = !['mono', 'bw', 'grey4', 'epaper'].includes(panel.color);
  const set = (x, y, r, g, b) => { if (x >= 0 && y >= 0 && x < w && y < h) { const o = (y * w + x) * 4; data[o] = r; data[o + 1] = g; data[o + 2] = b; data[o + 3] = 255; } };
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
    const edge = x === 0 || y === 0 || x === w - 1 || y === h - 1;
    const tile = Math.max(2, Math.round(Math.min(w, h) / 8));
    const check = ((Math.floor(x / tile) + Math.floor(y / tile)) & 1) === 0;
    if (colour) {
      const bars = [[255, 255, 255], [255, 255, 0], [0, 255, 255], [0, 255, 0], [255, 0, 255], [255, 0, 0], [0, 0, 255], [0, 0, 0]][Math.min(7, Math.floor((x * 8) / w))];
      const v = edge ? [255, 255, 255] : y < h * 0.6 ? bars : check ? [200, 200, 200] : [30, 30, 30];
      set(x, y, ...v);
    } else set(x, y, ...(edge || (check && y > h / 2) ? [255, 255, 255] : [0, 0, 0]));
  }
  // the corner of dot (0, 0): a filled block and an "F" next to it, so a turned or mirrored matrix shows at once
  const m = Math.max(2, Math.round(Math.min(w, h) / 6));
  for (let y = 1; y < 1 + m; y++) for (let x = 1; x < 1 + m; x++) set(x, y, 255, 255, 255);
  const fx = m + 3, fh = Math.min(h - 2, Math.max(5, m + 2)), fw = Math.max(3, Math.round(fh * 0.6));
  if (fx + fw < w) for (let y = 1; y < 1 + fh; y++) for (let x = 0; x < fw; x++) {
    if (x === 0 || y === 1 || (y === 1 + Math.floor(fh / 2) && x < fw - 1)) set(fx + x, y, 255, colour ? 80 : 255, colour ? 80 : 255);
  }
  return { width: w, height: h, data };
}

/** The picture of a display's glass as a canvas. frame: {width, height, data (RGBA)} at the glass resolution, or null
 *  for the test pattern. A frame of another size is shown dot for dot from dot (0, 0) and cut at the glass's edge. */
export function glassTexture(panel, frame = null) {
  const [w, h] = panel.pixels, src = frame || testPattern(panel);
  const k = Math.max(1, Math.min(12, Math.floor(1400 / Math.max(w, h))));
  const canvas = document.createElement('canvas');
  canvas.width = w * k; canvas.height = h * k;
  const ctx = canvas.getContext('2d'), out = ctx.createImageData(w * k, h * k), o = out.data;
  const on = hex(panel.on), off = hex(panel.off), mono = ['mono', 'bw', 'grey4'].includes(panel.color) || (panel.color === 'epaper' && !frame);
  const direct = ['epaper', 'rgb'].includes(panel.color) && frame;   // frames that are the colours of the glass itself (e-paper, a backlit RGB character LCD)
  const zones = (panel.zones || []).map(([a, b, c]) => [a, b, hex(c)]);
  const roundGlass = panel.round, cx = w / 2, cy = h / 2, rr = Math.min(w, h) / 2;
  const gap = k >= 3 ? Math.max(0, Math.round(k * (1 - panel.fill))) : 0, round = panel.dot === 'round' && k >= 4;
  const cells = panel.cells?.dots, radius = (k * panel.fill) / 2;
  // a backlit RGB character LCD: the gaps glow in the backlight colour, which the frame carries between the cells
  const backlit = direct && panel.color === 'rgb' && cells && src.width > cells[0] ? [0, 1, 2].map((c) => src.data[cells[0] * 4 + c]) : null;
  const base = backlit || off;
  for (let j = 0; j < h; j++) for (let i = 0; i < w; i++) {
    let r = off[0], g = off[1], b = off[2];
    const outside = roundGlass && Math.hypot(i + 0.5 - cx, j + 0.5 - cy) > rr;
    const dotHere = !outside && (!cells || (i % (cells[0] + 1) < cells[0] && j % (cells[1] + 1) < cells[1]));
    const lit = zones.find(([a, b2]) => j >= a && j < b2)?.[2] || on;
    if (dotHere && i < src.width && j < src.height) {
      const s = (j * src.width + i) * 4, R = src.data[s], G = src.data[s + 1], B = src.data[s + 2];
      if (direct) { r = R; g = G; b = B; }
      else if (mono) { const l = Math.max(R, G, B) / 255; r = off[0] + (lit[0] - off[0]) * l; g = off[1] + (lit[1] - off[1]) * l; b = off[2] + (lit[2] - off[2]) * l; }
      else { r = Math.max(R, off[0] * 0.6); g = Math.max(G, off[1] * 0.6); b = Math.max(B, off[2] * 0.6); }
    }
    for (let y = 0; y < k; y++) for (let x = 0; x < k; x++) {
      const p = ((j * k + y) * w * k + i * k + x) * 4;
      const inside = dotHere && (round ? Math.hypot(x + 0.5 - k / 2, y + 0.5 - k / 2) <= radius : x < k - gap && y < k - gap);
      const gapShade = panel.color === 'epaper' || backlit ? 1 : 0.7;
      o[p] = inside ? r : base[0] * gapShade; o[p + 1] = inside ? g : base[1] * gapShade; o[p + 2] = inside ? b : base[2] * gapShade; o[p + 3] = outside ? 0 : 255;
    }
  }
  ctx.putImageData(out, 0, 0);
  return canvas;
}

/** A frame served as PNG (/api/display) as {width, height, data}. */
export function decodeFrame(image) {
  const canvas = document.createElement('canvas');
  canvas.width = image.naturalWidth; canvas.height = image.naturalHeight;
  const ctx = canvas.getContext('2d', { willReadFrequently: true });
  ctx.drawImage(image, 0, 0);
  return ctx.getImageData(0, 0, canvas.width, canvas.height);
}

const patterns = new Map();
/** The test pattern of a panel, made once. */
export function patternFor(id, panel) {
  if (!patterns.has(id)) patterns.set(id, glassTexture(panel));
  return patterns.get(id);
}

/** Primitives as bodies for paint(). base places the part; unit is metres per shape unit (0.001: the shape is in mm).
 *  value turns (radians) or slides (metres) the moving pieces; lit scales how strongly glowing pieces glow (0..1).
 *  panel + texture put the display's picture on its glass, dot for dot; leds colours LED n ("px": n) of a NeoPixel
 *  part with [r, g, b] n of the list. */
export function primBodies(prims, base = I(), { unit = 0.001, value = 0, lit = 1, panel = null, texture = null, leds = null } = {}) {
  const out = [];
  const world = mul(base, S(unit, unit, unit));
  if (panel && texture) {
    const [aw, ah] = panel.active_mm, at = (a, b) => apply(world, [panel.origin[0] + panel.u[0] * a + panel.v[0] * b, panel.origin[1], panel.origin[2] + panel.u[2] * a + panel.v[2] * b]);
    out.push({ quad: [at(0, 0), at(aw, 0), at(aw, ah), at(0, ah)], texture });
  }
  for (const prim of prims || []) {
    if (prim.hide) continue;                     // e.g. the square behind a round glass
    let m = I();
    if (prim.m && value) {
      const [px, pz] = prim.o || [prim.p[0], prim.p[2]];
      if (prim.a === 'slide') m = T(value / unit, 0, 0);
      else if (prim.a === 'x') m = chain(T(0, prim.p[1], prim.p[2]), RX(value), T(0, -prim.p[1], -prim.p[2]));
      else if (prim.a === 'z') m = chain(T(prim.p[0], prim.p[1], 0), RZ(value), T(-prim.p[0], -prim.p[1], 0));
      else m = chain(T(px, 0, pz), RY(-value), T(-px, 0, -pz));
    }
    const r = prim.r || [0, 0, 0];
    m = chain(m, T(...prim.p), RX(r[0] * RAD), RY(r[1] * RAD), RZ(r[2] * RAD), S(...prim.s));
    const small = prim.t === 'cyl' && Math.max(prim.s[0], prim.s[2]) < 6;
    const lamp = leds && prim.px !== undefined ? leds[prim.px] : null;
    const color = lamp ? lamp.map((c) => Math.round(40 + c * 0.84)) : rgb(prim.c);
    if (lamp) { out.push({ mesh: BOX, m: mul(world, m), color, emissive: Math.max(...lamp) > 12 }); continue; }
    out.push({ mesh: prim.t === 'cyl' ? (small ? CYL8 : CYL) : BOX, m: mul(world, m),
      color: prim.e && lit < 1 ? color.map((c) => Math.round(c * (0.35 + 0.65 * lit))) : color, emissive: !!prim.e && lit > 0.05 });
  }
  return out;
}

/** A box between two points (a jumper wire segment, a leg): bodies for paint(). */
export function rod(a, b, thickness, color) {
  const d = sub(b, a), length = Math.hypot(...d) || 1e-9;
  const yaw = Math.atan2(-d[2], d[0]), pitch = Math.asin(Math.max(-1, Math.min(1, d[1] / length)));
  const m = chain(T((a[0] + b[0]) / 2, (a[1] + b[1]) / 2, (a[2] + b[2]) / 2), RY(yaw), RZ(pitch), S(length, thickness, thickness));
  return { mesh: BOX, m, color: rgb(color), emissive: false };
}

// -- camera and painting ----------------------------------------------------------------------------------------------
export const eye = (camera) => {
  const { yaw, pitch, dist, target } = camera;
  return [target[0] + dist * Math.cos(pitch) * Math.sin(yaw), target[1] + dist * Math.sin(pitch), target[2] + dist * Math.cos(pitch) * Math.cos(yaw)];
};
const LIGHT = normalize([0.4, 0.9, 0.3]);

/** Draw bodies ({mesh, m, color, emissive}) on the canvas; one with `under` (a board) comes before all that stands on it. options: sky [top, bottom], floor {size, tile, y} or null,
 *  labels [{text, p}], room (how bright it is, 1: daylight). Returns the projection so a caller can place its own overlays. */
const boxes = new WeakMap();
export function facesOf(raw) {
  let mesh = boxes.get(raw);
  if (!mesh) {
    const v = [], f = [], d = raw.data;
    for (let k = 0; k < d.length; k += 9) v.push([d[k], d[k + 1], d[k + 2]]);
    for (let k = 0; k < raw.index.length; k += 3) f.push([raw.index[k], raw.index[k + 1], raw.index[k + 2]]);
    mesh = { v, f };
    boxes.set(raw, mesh);
  }
  return mesh;
}
function boxOf([a, b]) {
  let box = boxes.get(a);
  if (!box) { box = { v: BOX.v.map((p) => p.map((c, k) => (c < 0 ? a[k] : b[k]))), f: BOX.f }; boxes.set(a, box); }
  return box;
}

export function paint(canvas, camera, bodies, { sky = ['#9cc3e6', '#e8eef3'], floor = null, labels = [], room = 1 } = {}) {
  const dpr = window.devicePixelRatio || 1, w = canvas.clientWidth, h = canvas.clientHeight;
  if (!w || !h) return null;
  if (canvas.width !== Math.round(w * dpr) || canvas.height !== Math.round(h * dpr)) { canvas.width = Math.round(w * dpr); canvas.height = Math.round(h * dpr); }
  const ctx = canvas.getContext('2d');
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  const e = eye(camera), fwd = normalize(sub(camera.target, e)), right = normalize(cross(fwd, [0, 1, 0])), up = cross(right, fwd);
  const focal = h / (2 * Math.tan(0.45));
  const project = (p) => {
    const d = sub(p, e), z = dot(d, fwd);
    return { x: w / 2 + (dot(d, right) * focal) / z, y: h / 2 - (dot(d, up) * focal) / z, z };
  };
  /** The way from the eye through a point of the view: {from, along}. */
  const ray = (x, y) => ({ from: e, along: normalize(fwd.map((c, k) => c + (right[k] * (x - w / 2)) / focal - (up[k] * (y - h / 2)) / focal)) });
  const picture = render(bodies, { eye: e, fwd, right, up, focal }, w, h, dpr, { sky: sky.map((c) => rgb(c).map((v) => v / 255)), floor, room });
  if (picture) {
    ctx.drawImage(picture, 0, 0, w, h);
    drawLabels(ctx, labels, project);
    return { ctx, project, ray, width: w, height: h };
  }
  const gradient = ctx.createLinearGradient(0, 0, 0, h);
  gradient.addColorStop(0, sky[0]); gradient.addColorStop(1, sky[1]);
  ctx.fillStyle = gradient; ctx.fillRect(0, 0, w, h);
  const faces = [];
  if (floor) {
    const n = Math.min(24, Math.round(floor.size / floor.tile / 2)), t = floor.tile, y = floor.y || 0, [oi, oj] = [0, 2].map((k) => (floor.goes ? Math.round(camera.target[k] / t) : 0));
    for (let i = oi - n; i < oi + n; i++) for (let j = oj - n; j < oj + n; j++) {
      const shade = (i + j) & 1 ? 205 : 228;
      faces.push({ pts: [[i * t, y, j * t], [(i + 1) * t, y, j * t], [(i + 1) * t, y, (j + 1) * t], [i * t, y, (j + 1) * t]], color: [shade, shade, shade - 6], floor: true });
    }
  }
  for (const body of bodies) {
    if (body.quad) {                              // a display's glass: its picture, drawn over the screen primitive
      const pts = body.quad, n = normalize(cross(sub(pts[1], pts[0]), sub(pts[3], pts[0])));
      const center = pts.reduce((a, p) => [a[0] + p[0] / 4, a[1] + p[1] / 4, a[2] + p[2] / 4], [0, 0, 0]);
      // dot (0,0) -> u -> v is clockwise seen from the front, so the front is -(u x v)
      if (dot(n, sub(e, center)) < 0) faces.push({ pts, center, texture: body.texture, bias: 2e-4, under: body.under, cells: body.cells });
      continue;
    }
    if (!body.mesh) continue;                     // a textured mesh without a stand-in
    // a mesh of its own (exact3d.js): small ones face by face, large ones as their box (the painter sorts faces)
    const mesh = body.mesh.raw ? (body.mesh.index.length <= 1200 ? facesOf(body.mesh) : boxOf(body.mesh.box)) : body.mesh;
    for (const face of mesh.f) {
      const pts = face.map((k) => apply(body.m, mesh.v[k]));
      const n = normalize(cross(sub(pts[1], pts[0]), sub(pts[2], pts[0])));
      const center = pts.reduce((a, p) => [a[0] + p[0] / pts.length, a[1] + p[1] / pts.length, a[2] + p[2] / pts.length], [0, 0, 0]);
      if (dot(n, sub(e, center)) <= 0) continue;
      const light = body.emissive ? 1.15 : 0.45 + 0.55 * Math.max(0, dot(n, LIGHT));
      faces.push({ pts, color: body.color.map((c) => Math.min(255, Math.round(c * light))), center, under: body.under, alpha: body.alpha });
    }
  }
  const projected = faces.map((f) => {
    const p = f.pts.map(project);
    // far-to-near by the face centre: small parts on a large board sort right, which the farthest corner does not give
    return { ...f, p, depth: f.floor ? Infinity : (f.under ? 1e3 : 0) + dot(sub(f.center, e), fwd) - (f.bias || 0) };
  }).filter((f) => f.p.every((q) => q.z > 1e-4));
  projected.sort((a, b) => b.depth - a.depth);
  for (const f of projected) {
    if (f.texture) { drawGlass(ctx, f.texture, f.pts, project, f.cells); continue; }
    ctx.beginPath();
    f.p.forEach((q, k) => (k ? ctx.lineTo(q.x, q.y) : ctx.moveTo(q.x, q.y)));
    ctx.closePath();
    ctx.fillStyle = `rgb(${f.color[0]},${f.color[1]},${f.color[2]})`;
    ctx.globalAlpha = f.alpha ?? 1;                // glass, and what is made see-through
    ctx.fill(); ctx.globalAlpha = 1;
    if (!f.floor && !(f.alpha < 1)) { ctx.strokeStyle = ctx.fillStyle; ctx.lineWidth = 0.7; ctx.stroke(); }
  }
  drawLabels(ctx, labels, project);
  return { ctx, project, ray, width: w, height: h };
}

function drawLabels(ctx, labels, project) {
  ctx.font = '12px system-ui'; ctx.textAlign = 'center';
  const taken = [], all = labels.map((label) => ({ ...label, q: project(label.p) })).filter((l) => l.q.z > 0).map((l) => ({ ...l, wide: ctx.measureText(l.text).width + 12, x: l.q.x, y: l.q.y }));
  // those that say `apart` move up or down until they cover no other, with a line to the place they speak of
  for (const l of all.sort((a, b) => Boolean(a.apart) - Boolean(b.apart) || a.y - b.y)) {
    const free = (y) => taken.every((o) => Math.abs(o.x - l.x) >= (o.wide + l.wide) / 2 + 2 || Math.abs(o.y - y) >= 21);
    if (l.apart) for (let k = 0; k < 40 && !free(l.y); k++) l.y = l.q.y + (k % 2 ? 1 : -1) * 21 * Math.ceil((k + 1) / 2);
    taken.push(l);
  }
  ctx.lineWidth = 1;
  for (const l of all) if (Math.abs(l.y - l.q.y) > 1) { ctx.strokeStyle = l.color || 'rgba(20,26,34,.78)'; ctx.beginPath(); ctx.moveTo(l.q.x, l.q.y); ctx.lineTo(l.x, l.y - 5); ctx.stroke(); }
  for (const l of all) {
    ctx.fillStyle = l.color || 'rgba(20,26,34,.78)'; ctx.beginPath(); ctx.roundRect(l.x - l.wide / 2, l.y - 14, l.wide, 19, 5); ctx.fill();
    ctx.fillStyle = '#fff'; ctx.fillText(l.text, l.x, l.y);
  }
  ctx.textAlign = 'left';
}

// The glass picture on its quad: the quad is cut into cells, each drawn as two triangles with an affine map, which
// follows the perspective closely enough at this size. Texels are not smoothed when magnified: a dot stays a dot.
export function drawGlass(ctx, texture, quad, project, N = 6) {
  const tw = texture.width, th = texture.height;
  const lerp = (a, b, t) => [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t];
  const at = (s, t) => project(lerp(lerp(quad[0], quad[1], s), lerp(quad[3], quad[2], s), t));
  const grid = [];
  for (let j = 0; j <= N; j++) for (let i = 0; i <= N; i++) grid.push(at(i / N, j / N));
  if (grid.some((q) => q.z <= 1e-4)) return;
  const span = Math.hypot(grid[N].x - grid[0].x, grid[N].y - grid[0].y);
  ctx.imageSmoothingEnabled = span < tw;        // smooth only when the picture is shown smaller than its texels
  const triangle = (p0, p1, p2, s0, t0, s1, t1, s2, t2) => {
    const d = (s1 - s0) * (t2 - t0) - (s2 - s0) * (t1 - t0);
    if (!d) return;
    const a = ((p1.x - p0.x) * (t2 - t0) - (p2.x - p0.x) * (t1 - t0)) / d, c = ((p2.x - p0.x) * (s1 - s0) - (p1.x - p0.x) * (s2 - s0)) / d;
    const b = ((p1.y - p0.y) * (t2 - t0) - (p2.y - p0.y) * (t1 - t0)) / d, dd = ((p2.y - p0.y) * (s1 - s0) - (p1.y - p0.y) * (s2 - s0)) / d;
    // a hair of overlap between neighbouring triangles hides the seams of the clip paths
    const cx = (p0.x + p1.x + p2.x) / 3, cy = (p0.y + p1.y + p2.y) / 3, grow = (p) => [p.x + Math.sign(p.x - cx) * 0.6, p.y + Math.sign(p.y - cy) * 0.6];
    ctx.save();
    ctx.beginPath(); ctx.moveTo(...grow(p0)); ctx.lineTo(...grow(p1)); ctx.lineTo(...grow(p2)); ctx.closePath(); ctx.clip();
    ctx.transform(a, b, c, dd, p0.x - a * s0 - c * t0, p0.y - b * s0 - dd * t0);
    ctx.drawImage(texture, 0, 0);
    ctx.restore();
  };
  for (let j = 0; j < N; j++) for (let i = 0; i < N; i++) {
    const p00 = grid[j * (N + 1) + i], p10 = grid[j * (N + 1) + i + 1], p01 = grid[(j + 1) * (N + 1) + i], p11 = grid[(j + 1) * (N + 1) + i + 1];
    const s0 = (i / N) * tw, s1 = ((i + 1) / N) * tw, t0 = (j / N) * th, t1 = ((j + 1) / N) * th;
    triangle(p00, p10, p11, s0, t0, s1, t0, s1, t1);
    triangle(p00, p11, p01, s0, t0, s1, t1, s0, t1);
  }
  ctx.imageSmoothingEnabled = true;
}

/** Mouse orbit (drag), pan (shift or right drag) and zoom (wheel) for a camera; redraw is called after each change. */
export function orbit(canvas, camera, redraw, { min = 0.02, max = 6 } = {}) {
  canvas.addEventListener('mousedown', (ev) => {
    const sx = ev.clientX, sy = ev.clientY, start = { ...camera, target: [...camera.target] };
    const pan = ev.shiftKey || ev.button === 2;
    const move = (m) => {
      const dx = m.clientX - sx, dy = m.clientY - sy;
      if (pan) {
        const s = camera.dist / 600;
        camera.target = [start.target[0] - Math.cos(camera.yaw) * dx * s, start.target[1] + dy * s, start.target[2] + Math.sin(camera.yaw) * dx * s];
      } else {
        camera.yaw = start.yaw - dx * 0.008;
        camera.pitch = Math.max(0.05, Math.min(1.5, start.pitch + dy * 0.006));
      }
      redraw();
    };
    const up = () => { window.removeEventListener('mousemove', move); window.removeEventListener('mouseup', up); };
    window.addEventListener('mousemove', move); window.addEventListener('mouseup', up);
  });
  canvas.addEventListener('contextmenu', (e) => e.preventDefault());
  canvas.addEventListener('wheel', (e) => { e.preventDefault(); camera.dist = Math.max(min, Math.min(max, camera.dist * Math.exp(e.deltaY * 0.001))); redraw(); }, { passive: false });
}

/** A camera that looks at a shape of the given size (mm) from the usual three-quarter angle. */
export function cameraFor(sizeMm, unit = 0.001) {
  const [x, y, z] = sizeMm.map((v) => v * unit);
  return { yaw: -0.7, pitch: 0.55, dist: Math.max(0.03, Math.hypot(x, y, z) * 1.7), target: [0, y * 0.35, 0] };
}
