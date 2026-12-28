// The renderer behind paint() of render3d.js where there is no WebGL 2: the picture of gl3d.js, worked out by the processor.
// Every point has its own depth, so nothing shows through however a thing is turned; surfaces are shaded smoothly, in the
// same studio, with shadows. While one turns the thing a point is a pixel; the picture that stays has four points to a pixel.
import { geometryOf, MATERIALS, metalLook } from './gl3d.js';

const SHADOW = 640, MOST = 260000;                                   // the size of the shadow's picture; triangles drawn in full
const GAMMA = new Uint8ClampedArray(4097), LINEAR = new Float32Array(256);
for (let k = 0; k <= 4096; k++) GAMMA[k] = Math.round(255 * (k / 4096) ** (1 / 2.2));
for (let k = 0; k < 256; k++) LINEAR[k] = (k / 255) ** 2.2;
const norm = (v) => { const l = Math.hypot(...v) || 1; return v.map((c) => c / l); };
const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
const SUN = norm([0.42, 0.86, 0.3]), BOX_A = norm([0.45, 0.9, 0.25]), BOX_B = norm([-0.9, 0.5, -0.5]);

let canvas = null, ctx = null, image = null, W = 0, H = 0, depth, normal, owner, shade = new Float32Array(SHADOW * SHADOW), scratch = new Float32Array(0);
function room(w, h) {
  if (w === W && h === H) return;
  canvas ||= document.createElement('canvas'); canvas.width = W = w; canvas.height = H = h;
  ctx = canvas.getContext('2d'); image = ctx.createImageData(w, h);
  depth = new Float32Array(w * h); normal = new Float32Array(3 * w * h); owner = new Int32Array(w * h);
}

/** The points of a body in the world, as the vertex shader of gl3d.js places them: x y z and the normal, six a vertex. */
function points(body, geometry) {
  const { data } = geometry, n = data.length / 9, m = body.m;
  if (scratch.length < n * 6) scratch = new Float32Array(n * 6);
  const sx = Math.hypot(m[0], m[1], m[2]) || 1e-9, sy = Math.hypot(m[4], m[5], m[6]) || 1e-9, sz = Math.hypot(m[8], m[9], m[10]) || 1e-9, r = Math.min(body.bevel ?? 0.00035, 0.3 * Math.min(sx, sy, sz));
  const r0 = m[0] / sx, r1 = m[1] / sx, r2 = m[2] / sx, r4 = m[4] / sy, r5 = m[5] / sy, r6 = m[6] / sy, r8 = m[8] / sz, r9 = m[9] / sz, r10 = m[10] / sz;
  for (let k = 0, i = 0, o = 0; k < n; k++, i += 9, o += 6) {
    const x = data[i] * sx + data[i + 3] * r, y = data[i + 1] * sy + data[i + 4] * r, z = data[i + 2] * sz + data[i + 5] * r;
    let a = data[i + 6] / sx, b = data[i + 7] / sy, c = data[i + 8] / sz;
    const l = Math.sqrt(a * a + b * b + c * c) || 1; a /= l; b /= l; c /= l;
    scratch[o] = r0 * x + r4 * y + r8 * z + m[12]; scratch[o + 1] = r1 * x + r5 * y + r9 * z + m[13]; scratch[o + 2] = r2 * x + r6 * y + r10 * z + m[14];
    scratch[o + 3] = r0 * a + r4 * b + r8 * c; scratch[o + 4] = r1 * a + r5 * b + r9 * c; scratch[o + 5] = r2 * a + r6 * b + r10 * c;
  }
  return scratch;
}

/** Walk a triangle: `row(y, from, to)` for each of its lines, in points. */
function rows(ax, ay, bx, by, cx, cy, w, h, row) {
  if (ay > by) { let t = ax; ax = bx; bx = t; t = ay; ay = by; by = t; }
  if (ay > cy) { let t = ax; ax = cx; cx = t; t = ay; ay = cy; cy = t; }
  if (by > cy) { let t = bx; bx = cx; cx = t; t = by; by = cy; cy = t; }
  const first = Math.max(0, Math.ceil(ay - 0.5)), last = Math.min(h - 1, Math.ceil(cy - 0.5) - 1);
  for (let y = first; y <= last; y++) {
    const v = y + 0.5, p = ax + ((cx - ax) * (v - ay)) / (cy - ay), q = v < by ? ax + ((bx - ax) * (v - ay)) / (by - ay) : bx + ((cx - bx) * (v - by)) / (cy - by);
    const from = Math.max(0, Math.ceil(Math.min(p, q) - 0.5)), to = Math.min(w - 1, Math.ceil(Math.max(p, q) - 0.5) - 1);
    if (from <= to) row(y, from, to);
  }
}
/** A value that runs evenly over the picture: [at 0 0, a step in x, a step in y]. */
const plane = (ax, ay, a, bx, by, b, cx, cy, c, area) => {
  const gx = ((b - a) * (cy - ay) - (c - a) * (by - ay)) / area, gy = ((c - a) * (bx - ax) - (b - a) * (cx - ax)) / area;
  return [a - gx * ax - gy * ay, gx, gy];
};
/** What of a polygon lies before the eye. A corner: [x, y, z in the camera, then whatever goes with it]. */
function clip(corners, near) {
  if (corners.every((p) => p[2] >= near)) return corners;
  const out = [];
  corners.forEach((p, k) => {
    const q = corners[(k + 1) % corners.length], t = (near - p[2]) / (q[2] - p[2]);
    if (p[2] >= near) out.push(p);
    if ((p[2] >= near) !== (q[2] >= near)) out.push(p.map((v, i) => v + (q[i] - v) * t));
  });
  return out;
}

const soften = (x, a, b) => { const t = Math.min(1, Math.max(0, (x - a) / (b - a))); return t * t * (3 - 2 * t); };
const tone = new Float32Array(3);
/** Khronos' neutral tone map, as gl3d.js ends. */
function finish(r, g, b, to, o) {
  const x = Math.min(r, g, b), off = x < 0.08 ? x - 6.25 * x * x : 0.04;
  r -= off; g -= off; b -= off;
  const peak = Math.max(r, g, b);
  if (peak > 0.76) { const p = 1 - 0.0576 / (peak - 0.52), k = p / peak, t = 1 - 1 / (0.15 * (peak - p) + 1); r = r * k + (p - r * k) * t; g = g * k + (p - g * k) * t; b = b * k + (p - b * k) * t; }
  to[o] = GAMMA[Math.min(4096, Math.max(0, r * 4096)) | 0]; to[o + 1] = GAMMA[Math.min(4096, Math.max(0, g * 4096)) | 0]; to[o + 2] = GAMMA[Math.min(4096, Math.max(0, b * 4096)) | 0];
}

// the scene that light() works in: the sun's picture, how to come into it, the lamps
let r0x, r0y, r0z, u0x, u0y, u0z, f0x, f0y, f0z, sunX, sunY, sunPer, texel, fineShade = false, roomLight = 1, bulbs = [];
const [S0, S1, S2] = SUN, [A0, A1, A2] = BOX_A, [B20, B21, B22] = BOX_B;
/** How much of the sun comes to a point. */
function lit(x, y, z, nx, ny, nz, slope) {                      
  const s = texel * 1.4; x += nx * s; y += ny * s; z += nz * s;
  const a = (x * r0x + y * r0y + z * r0z) * sunPer + sunX, b = (x * u0x + y * u0y + z * u0z) * sunPer + sunY, q = x * f0x + y * f0y + z * f0z - texel * (0.4 + 1.2 * slope);
  const i = Math.floor(a), j = Math.floor(b);
  if (i < 1 || j < 1 || i > SHADOW - 3 || j > SHADOW - 3) return 1;
  const o = j * SHADOW + i, f = a - i, g = b - j;
  if (!fineShade) return (shade[o] >= q ? (1 - f) * (1 - g) : 0) + (shade[o + 1] >= q ? f * (1 - g) : 0) + (shade[o + SHADOW] >= q ? (1 - f) * g : 0) + (shade[o + SHADOW + 1] >= q ? f * g : 0);
  let sum = 0;                                                     // nine places around, the outer ones by how near they are
  for (let v = -1; v <= 2; v++) for (let u = -1; u <= 2; u++) if (shade[o + v * SHADOW + u] >= q) sum += (u === -1 ? 1 - f : u === 2 ? f : 1) * (v === -1 ? 1 - g : v === 2 ? g : 1);
  return sum / 9;
}

/** The colour of a point, into `tone`: the light of gl3d.js's fragment shader. Gives how squarely one looks at it. */
function light(x, y, z, nx, ny, nz, vx, vy, vz, R, G, B, rough, metal, glow) {
  let nv = nx * vx + ny * vy + nz * vz;
  if (nv < 0) { nx = -nx; ny = -ny; nz = -nz; nv = -nv; }
  nv = Math.max(nv, 0.001);
  const nl = nx * S0 + ny * S1 + nz * S2, fr = 0.04 + (R - 0.04) * metal, fg = 0.04 + (G - 0.04) * metal, fb = 0.04 + (B - 0.04) * metal, dr = R * (1 - metal), dg = G * (1 - metal), db = B * (1 - metal);
  let r = 0, g = 0, b = 0;
  if (nl > 0) {
    const sun = lit(x, y, z, nx, ny, nz, 1 - nl);
    if (sun > 0) {
      let hx = S0 + vx, hy = S1 + vy, hz = S2 + vz; const l = Math.sqrt(hx * hx + hy * hy + hz * hz) || 1; hx /= l; hy /= l; hz /= l;
      const nh = Math.max(0, nx * hx + ny * hy + nz * hz), vh = Math.max(0, vx * hx + vy * hy + vz * hz), a = Math.max(rough * rough, 0.01), a2 = a * a, d = nh * nh * (a2 - 1) + 1, k = ((rough + 1) * (rough + 1)) / 8;
      const spec = Math.min(a2 / (3.14159 * d * d) / ((nl * (1 - k) + k) * (nv * (1 - k) + k) * 4), 0.5), q = 1 - vh, f = q * q * q * q * q, s = nl * sun;
      r = (dr * 0.33 + spec * (fr + (1 - fr) * f)) * 2.3 * s; g = (dg * 0.33 + spec * (fg + (1 - fg) * f)) * 2.23 * s; b = (db * 0.33 + spec * (fb + (1 - fb) * f)) * 2.12 * s;
    }
  }
  const t = ny * 0.5 + 0.5, n2 = 2 * nv, mx = n2 * nx - vx, my = n2 * ny - vy, mz = n2 * nz - vz;
  const e = soften(my, -0.25 - rough * 0.5, 0.25 + rough * 0.5), top = Math.min(1, Math.max(0, my)), soft = 0.03 + rough * 0.3;
  const one = 0.7 * soften(mx * A0 + my * A1 + mz * A2, 0.93 - soft, 0.93 + soft) * (1 - rough * 0.75), two = 0.45 * soften(mx * B20 + my * B21 + mz * B22, 0.95 - soft, 0.95 + soft) * (1 - rough * 0.8);
  const sr0 = 0.24 + (0.78 - 0.2 * top - 0.24) * e + one, sg0 = 0.235 + (0.8 - 0.19 * top - 0.235) * e + one * 0.97 + two * 0.1, sb0 = 0.23 + (0.84 - 0.18 * top - 0.23) * e + one * 0.92 + two * 0.2;
  const q = 1 - nv, f = q * q * q * q * q, m = 1 + 0.1 * metal, dull = 1 - rough;
  r += dr * (0.24 + 0.36 * t) * 0.72 + (sr0 + two * 0.9) * (fr + Math.max(0, dull - fr) * f) * m;
  g += dg * (0.235 + 0.395 * t) * 0.72 + (sg0 + two * 0.9) * (fg + Math.max(0, dull - fg) * f) * m;
  b += db * (0.23 + 0.47 * t) * 0.72 + (sb0 + two * 0.95) * (fb + Math.max(0, dull - fb) * f) * m;
  r *= roomLight; g *= roomLight; b *= roomLight;
  for (const bulb of bulbs) {
    const px = bulb.at[0] - x, py = bulb.at[1] - y, pz = bulb.at[2] - z, r2 = px * px + py * py + pz * pz; let fall = 1 / (1 + (r2 / (bulb.reach * bulb.reach)) * 6); fall *= fall;
    const s = fall * (0.25 + 0.75 * Math.max(0, (nx * px + ny * py + nz * pz) / Math.sqrt(r2 + 1e-9)));
    r += dr * bulb.color[0] * s; g += dg * bulb.color[1] * s; b += db * bulb.color[2] * s;
  }
  tone[0] = r + R * glow * 1.5; tone[1] = g + G * glow * 1.5; tone[2] = b + B * glow * 1.5;
  return nv;
}

const skyAt = (sky, y, k) => 255 * (sky[0][k] + ((sky[1][k] - sky[0][k]) * (y + 0.5)) / H);
function backdrop(out, sky) {
  const four = new Uint8ClampedArray(4), one = new Uint32Array(four.buffer);
  for (let y = 0; y < H; y++) { four[0] = skyAt(sky, y, 0); four[1] = skyAt(sky, y, 1); four[2] = skyAt(sky, y, 2); four[3] = 255; out.fill(one[0], y * W, (y + 1) * W); }
}
/** The desk: a fine grid that fades out. */
function desk(out, lens, ground, centre, sky) {
  const [ex, ey, ez, f0, f1, f2, r0, r1, r2, u0, u1, u2, focal] = lens, { size, tile, c: [R, G, B] } = ground, Y = ground.y, high = Y - ey;
  for (let y = 0; y < H; y++) {
    const sv = (H / 2 - y - 0.5) / focal, lx = f0 + u0 * sv, ly = f1 + u1 * sv, lz = f2 + u2 * sv, s0 = skyAt(sky, y, 0), s1 = skyAt(sky, y, 1), s2 = skyAt(sky, y, 2);
    for (let x = 0, o = y * W; x < W; x++, o++) {
      const su = (x + 0.5 - W / 2) / focal, dy = ly + r1 * su, g = dy / high;       // one over how far the desk is here
      if (g <= depth[o] || g <= 0) continue;
      const dx = lx + r0 * su, dz = lz + r2 * su, d = 1 / g, X = ex + dx * d, Z = ez + dz * d, qx = X - centre[0], qz = Z - centre[2], seen = 1 - soften(Math.sqrt(qx * qx + qz * qz) / size, 0.35, 1);
      depth[o] = g; owner[o] = 0;
      if (seen <= 0) continue;
      const wide = (d / focal) * 1.5, gx = Math.abs(X / tile - Math.round(X / tile)) * tile, gz = Math.abs(Z / tile - Math.round(Z / tile)) * tile, line = 1 + 0.16 * (1 - Math.min(soften(gx, 0, wide), soften(gz, 0, wide / Math.max(0.08, Math.abs(dy)))));
      const l = Math.sqrt(dx * dx + dy * dy + dz * dz), p = o * 4;
      light(X, Y, Z, 0, 1, 0, -dx / l, -dy / l, -dz / l, R * line, G * line, B * line, 0.55, 0, 0);
      finish(tone[0], tone[1], tone[2], out, p);
      if (seen < 1) { out[p] = out[p] * seen + s0 * (1 - seen); out[p + 1] = out[p + 1] * seen + s1 * (1 - seen); out[p + 2] = out[p + 2] * seen + s2 * (1 - seen); }
    }
  }
}
/** Light on all that stands there. */
function surfaces(out, lens, look) {
  const ex = lens[0], ey = lens[1], ez = lens[2], r0 = lens[6], r1 = lens[7], r2 = lens[8], focal = lens[12];
  for (let y = 0; y < H; y++) {
    const sv = (H / 2 - y - 0.5) / focal, lx = lens[3] + lens[9] * sv, ly = lens[4] + lens[10] * sv, lz = lens[5] + lens[11] * sv;
    for (let x = 0, o = y * W; x < W; x++, o++) {
      const id = owner[o];
      if (!id) continue;
      const su = (x + 0.5 - W / 2) / focal, dx = lx + r0 * su, dy = ly + r1 * su, dz = lz + r2 * su, d = 1 / depth[o], q = o * 3, m = (id - 1) * 6, l = 1 / Math.sqrt(dx * dx + dy * dy + dz * dz);
      const a = normal[q], b = normal[q + 1], c = normal[q + 2], n = 1 / (Math.sqrt(a * a + b * b + c * c) || 1);
      light(ex + dx * d, ey + dy * d, ez + dz * d, a * n, b * n, c * n, -dx * l, -dy * l, -dz * l, look[m], look[m + 1], look[m + 2], look[m + 3], look[m + 4], look[m + 5]);
      finish(tone[0], tone[1], tone[2], out, o * 4);
    }
  }
}

const numbered = new WeakMap(), bits = { f: new Float32Array(1) }; bits.i = new Int32Array(bits.f.buffer);
let numbers = 0, shaded = 0;                                           // whose shadow `shade` holds
/** Bodies as paint() describes them; returns the canvas with the picture. `fine`: four points to a pixel. */
export function render(bodies, view, w, h, dpr, { sky, floor, room: bright = 1, fine = true }) {
  const { eye, fwd, right, up } = view, pixels = w * h * dpr * dpr, k2 = fine ? Math.max(1, Math.min(2, Math.sqrt(1.3e6 / pixels))) : Math.max(0.5, Math.min(1, Math.sqrt(2.6e5 / pixels))), scale = dpr * k2;
  room(Math.max(2, Math.round(w * scale)), Math.max(2, Math.round(h * scale)));
  const focal = view.focal * scale, cx = W / 2, cy = H / 2;
  depth.fill(0); owner.fill(0);

  // what there is, and the box around it
  const solids = [], clear = [], quads = [], lights = [], low = [Infinity, Infinity, Infinity], high = [-Infinity, -Infinity, -Infinity];
  let much = 0;
  for (const body of bodies) {
    if (body.tri || body.quad) { quads.push(body); continue; }
    if (!body.mesh) continue;
    if (body.light > 0) lights.push(body);
    const geometry = geometryOf(body.mesh), one = { body, geometry };
    much += geometry.index.length / 3;
    const m = body.m, [a, b] = geometry.box;
    for (let n = 0; n < 8; n++) { const x = n & 1 ? b[0] : a[0], y = n & 2 ? b[1] : a[1], z = n & 4 ? b[2] : a[2]; for (let c = 0; c < 3; c++) { const v = m[c] * x + m[4 + c] * y + m[8 + c] * z + m[12 + c]; if (v < low[c]) low[c] = v; if (v > high[c]) high[c] = v; } }
    (body.alpha < 1 ? clear : solids).push(one);
  }
  if (!Number.isFinite(low[0])) { low.fill(-0.05); high.fill(0.05); }
  if (much > MOST) {                                                 // too much for the processor: the largest meshes become their boxes
    for (const one of [...solids].sort((a, b) => b.geometry.index.length - a.geometry.index.length)) {
      if (much <= MOST) break;
      much -= one.geometry.index.length / 3; one.geometry = one.geometry.plain ||= boxAround(one.geometry.box);
    }
  }
  const centre = low.map((v, c) => (v + high[c]) / 2), radius = Math.max(0.005, Math.hypot(...low.map((v, c) => (high[c] - v) / 2))), away = Math.hypot(...centre.map((v, c) => v - eye[c]));
  const near = Math.max(1e-4, away * 0.004);

  // the shadow: what the sun sees
  const sf = SUN.map((v) => -v), sr = norm([SUN[2], 0, -SUN[0]]), su = [sr[1] * sf[2] - sr[2] * sf[1], sr[2] * sf[0] - sr[0] * sf[2], sr[0] * sf[1] - sr[1] * sf[0]];
  const per = SHADOW / (2.04 * radius), ox = SHADOW / 2 - dot(sr, centre) * per, oy = SHADOW / 2 - dot(su, centre) * per;
  // it stays while only the eye moves
  let same = 17; const mix = (v) => { same = (Math.imul(same, 31) + v) | 0; };
  for (const { body, geometry } of [...solids, ...clear]) { if (!numbered.has(geometry)) numbered.set(geometry, (numbers += 1)); mix(numbered.get(geometry)); for (const v of body.m) { bits.f[0] = v; mix(bits.i[0]); } }
  const stays = same === shaded; shaded = same;
  if (!stays) shade.fill(1e9);
  const list = solids.map(({ body, geometry }) => ({ body, index: geometry.index, at: Float32Array.from(points(body, geometry).subarray(0, (geometry.data.length / 9) * 6)) }));
  if (!stays) for (const { at, index } of list) for (let t = 0; t < index.length; t += 3) {
    const [a, b, c] = [index[t] * 6, index[t + 1] * 6, index[t + 2] * 6], u = (o) => at[o] * sr[0] + at[o + 1] * sr[1] + at[o + 2] * sr[2], v = (o) => at[o] * su[0] + at[o + 1] * su[1] + at[o + 2] * su[2], q = (o) => at[o] * sf[0] + at[o + 1] * sf[1] + at[o + 2] * sf[2];
    const ax = u(a) * per + ox, ay = v(a) * per + oy, bx = u(b) * per + ox, by = v(b) * per + oy, dx = u(c) * per + ox, dy = v(c) * per + oy, area = (bx - ax) * (dy - ay) - (dx - ax) * (by - ay);
    if (Math.abs(area) < 1e-6) continue;
    const [z0, zx, zy] = plane(ax, ay, q(a), bx, by, q(b), dx, dy, q(c), area);
    rows(ax, ay, bx, by, dx, dy, SHADOW, SHADOW, (y, from, to) => { let z = z0 + zx * (from + 0.5) + zy * (y + 0.5); for (let o = y * SHADOW + from, e = y * SHADOW + to; o <= e; o++, z += zx) if (z < shade[o]) shade[o] = z; });
  }
  [r0x, r0y, r0z] = sr; [u0x, u0y, u0z] = su; [f0x, f0y, f0z] = sf; sunX = ox - 0.5; sunY = oy - 0.5; sunPer = per; texel = 1 / per; fineShade = fine; roomLight = bright;
  bulbs = lights.sort((a, b) => b.light - a.light).slice(0, 8).map((b) => ({ at: [b.m[12], b.m[13], b.m[14]], reach: b.reach ?? 0.02, color: b.color.map((c) => (c / 255) ** 2.2 * b.light * 5) }));

  // which body is seen at each point, how far, and which way its surface looks there
  const camera = (at, o) => { const x = at[o] - eye[0], y = at[o + 1] - eye[1], z = at[o + 2] - eye[2]; return [x * right[0] + y * right[1] + z * right[2], x * up[0] + y * up[1] + z * up[2], x * fwd[0] + y * fwd[1] + z * fwd[2]]; };
  let sx = new Float32Array(0), sy = sx, sz = sx;
  function triangles(at, index, each) {
    const n = at.length / 6;
    if (sx.length < n) { sx = new Float32Array(n); sy = new Float32Array(n); sz = new Float32Array(n); }
    for (let k = 0, o = 0; k < n; k++, o += 6) {
      const x = at[o] - eye[0], y = at[o + 1] - eye[1], z = at[o + 2] - eye[2], d = x * fwd[0] + y * fwd[1] + z * fwd[2];
      sz[k] = d; if (d >= near) { const f = focal / d; sx[k] = cx + (x * right[0] + y * right[1] + z * right[2]) * f; sy[k] = cy - (x * up[0] + y * up[1] + z * up[2]) * f; }
    }
    for (let t = 0; t < index.length; t += 3) {
      const a = index[t], b = index[t + 1], c = index[t + 2];
      if (sz[a] >= near && sz[b] >= near && sz[c] >= near) {
        each(sx[a], sy[a], 1 / sz[a], sx[b], sy[b], 1 / sz[b], sx[c], sy[c], 1 / sz[c], at[a * 6 + 3], at[a * 6 + 4], at[a * 6 + 5], at[b * 6 + 3], at[b * 6 + 4], at[b * 6 + 5], at[c * 6 + 3], at[c * 6 + 4], at[c * 6 + 5]);
        continue;
      }
      if (sz[a] < near && sz[b] < near && sz[c] < near) continue;
      const cut = clip([a, b, c].map((k) => [...camera(at, k * 6), at[k * 6 + 3], at[k * 6 + 4], at[k * 6 + 5]]), near), px = (p) => [cx + (p[0] * focal) / p[2], cy - (p[1] * focal) / p[2], 1 / p[2]];
      for (let k = 2; k < cut.length; k++) each(...px(cut[0]), ...px(cut[k - 1]), ...px(cut[k]), ...cut[0].slice(3), ...cut[k - 1].slice(3), ...cut[k].slice(3));
    }
  }
  list.forEach(({ at, index }, k) => {
    const id = k + 1;
    triangles(at, index, (ax, ay, az, bx, by, bz, dx, dy, dz, a1, a2, a3, b1, b2, b3, c1, c2, c3) => {
      const area = (bx - ax) * (dy - ay) - (dx - ax) * (by - ay);
      if (Math.abs(area) < 1e-9 || Math.max(ax, bx, dx) < 0 || Math.min(ax, bx, dx) > W || Math.max(ay, by, dy) < 0 || Math.min(ay, by, dy) > H) return;
      const zx = ((bz - az) * (dy - ay) - (dz - az) * (by - ay)) / area, zy = ((dz - az) * (bx - ax) - (bz - az) * (dx - ax)) / area, z0 = az - zx * ax - zy * ay, flat = a1 === b1 && a2 === b2 && a3 === b3 && a1 === c1 && a2 === c2 && a3 === c3;
      const n1 = flat ? null : plane(ax, ay, a1, bx, by, b1, dx, dy, c1, area), n2 = flat ? null : plane(ax, ay, a2, bx, by, b2, dx, dy, c2, area), n3 = flat ? null : plane(ax, ay, a3, bx, by, b3, dx, dy, c3, area);
      rows(ax, ay, bx, by, dx, dy, W, H, (y, from, to) => {
        const v = y + 0.5; let z = z0 + zx * (from + 0.5) + zy * v;
        for (let x = from, o = y * W + from; x <= to; x++, o++, z += zx) if (z > depth[o]) {
          depth[o] = z; owner[o] = id; const q = o * 3;
          if (flat) { normal[q] = a1; normal[q + 1] = a2; normal[q + 2] = a3; } else { const u = x + 0.5; normal[q] = n1[0] + n1[1] * u + n1[2] * v; normal[q + 1] = n2[0] + n2[1] * u + n2[2] * v; normal[q + 2] = n3[0] + n3[1] * u + n3[2] * v; }
        }
      });
    });
  });

  // the picture
  const out = image.data, look = list.map(({ body }) => { const [rough, metal] = body.mat ? MATERIALS[body.mat] || MATERIALS.plastic : metalLook(body.color) ? MATERIALS.metal : MATERIALS.plastic; return { r: LINEAR[body.color[0] | 0] ?? 1, g: LINEAR[body.color[1] | 0] ?? 1, b: LINEAR[body.color[2] | 0] ?? 1, rough, metal, glow: body.emissive ? body.glow ?? 1 : 0 }; });
  const ground = floor ? { y: floor.y || 0, size: floor.size * 0.9, tile: floor.tile, c: [1, 3, 5].map((k) => (parseInt((floor.color || '#4a5058').slice(k, k + 2), 16) / 255) ** 2.2) } : null;
  backdrop(new Uint32Array(out.buffer), sky);
  const lens = Float64Array.of(...eye, ...fwd, ...right, ...up, focal);
  if (ground) desk(out, lens, ground, centre, sky);
  surfaces(out, lens, Float64Array.from(look.flatMap((m) => [m.r, m.g, m.b, m.rough, m.metal, m.glow])));
  const over = new Uint8ClampedArray(3), blend = (p, alpha) => { out[p] += (over[0] - out[p]) * alpha; out[p + 1] += (over[1] - out[p + 1]) * alpha; out[p + 2] += (over[2] - out[p + 2]) * alpha; };

  // pictures on things: the glass of a display, the print on a board
  for (const body of quads) {
    const texture = pixelsOf(body.texture, body.fresh);
    if (!texture) continue;
    let sets;
    if (body.tri) { const { data, index } = body.tri; sets = []; for (let t = 0; t < index.length; t += 3) sets.push([0, 1, 2].map((k) => { const o = index[t + k] * 8; return [...camera(data, o), data[o + 3], data[o + 4], data[o + 5], data[o + 6], data[o + 7]]; })); }
    else {
      const [a, b, , d] = body.quad, u = b.map((v, k) => v - a[k]), v = d.map((c, k) => c - a[k]), n = norm([v[1] * u[2] - v[2] * u[1], v[2] * u[0] - v[0] * u[2], v[0] * u[1] - v[1] * u[0]]);
      if (dot(n, a.map((c, k) => eye[k] - c)) <= 0) continue;        // seen from its front only
      sets = [body.quad.map((p, k) => [...camera(p, 0), k === 1 || k === 2 ? 1 : 0, k > 1 ? 1 : 0, ...n])];
    }
    const own = !body.tri && !body.lit;
    for (const set of sets) {
      const cut = clip(set, near), at = cut.map((p) => [cx + (p[0] * focal) / p[2], cy - (p[1] * focal) / p[2], 1 / p[2]]);
      for (let k = 2; k < cut.length; k++) {
        const [A, B, C] = [at[0], at[k - 1], at[k]], [a, b, c] = [cut[0], cut[k - 1], cut[k]], area = (B[0] - A[0]) * (C[1] - A[1]) - (C[0] - A[0]) * (B[1] - A[1]);
        if (Math.abs(area) < 1e-9) continue;
        const f = (i) => plane(A[0], A[1], a[i] * A[2], B[0], B[1], b[i] * B[2], C[0], C[1], c[i] * C[2], area), Z = plane(A[0], A[1], A[2], B[0], B[1], B[2], C[0], C[1], C[2], area), U = f(3), V = f(4), face = norm(a.slice(5, 8));
        // how many dots of the picture lie under a point: the picture that is as coarse
        const mid = (at.reduce((s, p) => s + p[2], 0) / at.length) || 1, dots = Math.sqrt(Math.abs((((b[3] - a[3]) * (c[4] - a[4]) - (c[3] - a[3]) * (b[4] - a[4])) * texture[0].w * texture[0].h) / area)), level = texture[Math.max(0, Math.min(texture.length - 1, Math.round(Math.log2(Math.max(1, dots)))))];
        rows(A[0], A[1], B[0], B[1], C[0], C[1], W, H, (y, from, to) => {
          const v = y + 0.5;
          for (let x = from, o = y * W + from; x <= to; x++, o++) {
            const e = x + 0.5, z = Z[0] + Z[1] * e + Z[2] * v;
            if (z * 1.0006 < depth[o] || !mid) continue;
            const d = 1 / z; sample(level, (U[0] + U[1] * e + U[2] * v) * d, (V[0] + V[1] * e + V[2] * v) * d);
            if (texel4[3] < 0.004) continue;
            const alpha = texel4[3], r = texel4[0], g = texel4[1], b4 = texel4[2];
            if (own) finish(r * 1.15, g * 1.15, b4 * 1.15, over, 0);
            else {
              const s = (e - cx) / focal, t = (cy - v) / focal, dx = fwd[0] + right[0] * s + up[0] * t, dy = fwd[1] + right[1] * s + up[1] * t, dz = fwd[2] + right[2] * s + up[2] * t, l = Math.sqrt(dx * dx + dy * dy + dz * dz);
              light(eye[0] + dx * d, eye[1] + dy * d, eye[2] + dz * d, face[0], face[1], face[2], -dx / l, -dy / l, -dz / l, r, g, b4, 0.55, 0, 0);
              finish(tone[0], tone[1], tone[2], over, 0);
              if (alpha > 0.5) depth[o] = Math.max(z, depth[o]);
            }
            blend(o * 4, alpha);
          }
        });
      }
    }
  }

  // what is clear, the farthest first
  const far = (one) => dot([one.body.m[12] - eye[0], one.body.m[13] - eye[1], one.body.m[14] - eye[2]], fwd);
  for (const { body, geometry } of clear.sort((a, b) => far(b) - far(a))) {
    const at = Float32Array.from(points(body, geometry).subarray(0, (geometry.data.length / 9) * 6)), [rough, metal] = MATERIALS[body.mat] || MATERIALS.plastic, [R, G, B] = body.color.map((c) => LINEAR[c | 0] ?? 1), glow = body.emissive ? body.glow ?? 1 : 0;
    for (const side of [1, -1]) triangles(at, geometry.index, (ax, ay, az, bx, by, bz, dx, dy, dz, a1, a2, a3, b1, b2, b3, c1, c2, c3) => {      // its far side, then its near one
      const area = (bx - ax) * (dy - ay) - (dx - ax) * (by - ay);
      if (area * side < 1e-9) return;
      const Z = plane(ax, ay, az, bx, by, bz, dx, dy, dz, area), N1 = plane(ax, ay, a1, bx, by, b1, dx, dy, c1, area), N2 = plane(ax, ay, a2, bx, by, b2, dx, dy, c2, area), N3 = plane(ax, ay, a3, bx, by, b3, dx, dy, c3, area);
      rows(ax, ay, bx, by, dx, dy, W, H, (y, from, to) => {
        const v = y + 0.5;
        for (let x = from, o = y * W + from; x <= to; x++, o++) {
          const e = x + 0.5, z = Z[0] + Z[1] * e + Z[2] * v;
          if (z <= depth[o]) continue;
          const d = 1 / z, s = (e - cx) / focal, t = (cy - v) / focal, vx = fwd[0] + right[0] * s + up[0] * t, vy = fwd[1] + right[1] * s + up[1] * t, vz = fwd[2] + right[2] * s + up[2] * t, l = Math.sqrt(vx * vx + vy * vy + vz * vz);
          const a = N1[0] + N1[1] * e + N1[2] * v, b = N2[0] + N2[1] * e + N2[2] * v, c = N3[0] + N3[1] * e + N3[2] * v, n = Math.sqrt(a * a + b * b + c * c) || 1;
          const nv = light(eye[0] + vx * d, eye[1] + vy * d, eye[2] + vz * d, a / n, b / n, c / n, -vx / l, -vy / l, -vz / l, R, G, B, rough, metal, glow);
          finish(tone[0], tone[1], tone[2], over, 0);
          blend(o * 4, Math.min(1, body.alpha + (1 - nv) ** 3 * 0.6 + glow * 0.3));
        }
      });
    });
  }
  ctx.putImageData(image, 0, 0);
  return canvas;
}

function boxAround([a, b]) {
  const data = [], index = [];
  for (let axis = 0; axis < 3; axis++) for (const s of [0, 1]) {
    const o = data.length / 9, n = [0, 0, 0]; n[axis] = s ? 1 : -1;
    for (const [i, j] of [[0, 0], [1, 0], [1, 1], [0, 1]]) { const p = [0, 0, 0]; p[axis] = s ? b[axis] : a[axis]; const u = (axis + 1) % 3, v = (axis + 2) % 3; p[u] = i ? b[u] : a[u]; p[v] = j ? b[v] : a[v]; data.push(...p, 0, 0, 0, ...n); }
    index.push(o, o + 1, o + 2, o, o + 2, o + 3);
  }
  return { data: Float32Array.from(data), index: Uint32Array.from(index), box: [a, b] };
}

// -- the pictures on things: read once, with coarser ones for what is far --------------------------------------------------------
const read = new WeakMap(), texel4 = new Float32Array(4);
function pixelsOf(source, fresh) {
  let levels = read.get(source);
  if (levels && !fresh) return levels;
  const w = source.naturalWidth || source.width, h = source.naturalHeight || source.height;
  if (!w || !h) return null;
  levels = [];
  let from = source, a = Math.min(w, 2048), b = Math.max(1, Math.round((h * a) / w));
  try {
    for (;;) {
      const c = document.createElement('canvas'); c.width = a; c.height = b;
      const x = c.getContext('2d', { willReadFrequently: true }); x.drawImage(from, 0, 0, a, b);
      levels.push({ w: a, h: b, data: x.getImageData(0, 0, a, b).data });
      if (Math.min(a, b) < 8 || levels.length > 7) break;
      from = c; a >>= 1; b >>= 1;
    }
  } catch { return null; }
  read.set(source, levels);
  return levels;
}
function sample({ w, h, data }, u, v) {
  const x = Math.min(w - 1, Math.max(0, u * w - 0.5)), y = Math.min(h - 1, Math.max(0, v * h - 0.5)), i = x | 0, j = y | 0, f = x - i, g = y - j, a = (j * w + i) * 4, b = i < w - 1 ? a + 4 : a, c = j < h - 1 ? a + w * 4 : a, d = c + b - a;
  const p = (1 - f) * (1 - g), q = f * (1 - g), r = (1 - f) * g, s = f * g;
  for (let k = 0; k < 3; k++) texel4[k] = LINEAR[data[a + k]] * p + LINEAR[data[b + k]] * q + LINEAR[data[c + k]] * r + LINEAR[data[d + k]] * s;
  texel4[3] = (data[a + 3] * p + data[b + 3] * q + data[c + 3] * r + data[d + 3] * s) / 255;
}
