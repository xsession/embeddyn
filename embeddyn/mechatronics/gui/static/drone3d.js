// embeddyn Lab: the 3-D view of the Drone workspace (drone.js). A camera that rolls and looks everywhere, over a field of some
// hundred metres: what gl3d.js is not made for. Instanced boxes, cylinders, balls and cones, a sun with shadows, haze, and a ground.
//
// Metres; x forward, y up, z to the right, as in mechatronics/drones/. A body is {mesh, m, color: [r, g, b], glow, alpha}.
import { chain, mul, RY, RZ, S, T } from './render3d.js';

const HEAD = '#version 300 es\nprecision highp float;\nprecision highp sampler2DShadow;\n';
const VERTEX = `${HEAD}layout(location=0) in vec3 aPos; layout(location=1) in vec3 aNor; layout(location=2) in mat4 iM; layout(location=6) in vec4 iColor; layout(location=7) in float iGlow;
uniform mat4 uView; uniform mat4 uSunView; out vec3 vPos; out vec3 vNor; out vec4 vColor; out float vGlow; out vec4 vSun;
void main() { vec4 p = iM * vec4(aPos, 1.0); vPos = p.xyz; mat3 R = mat3(iM); vNor = vec3(dot(R[0], R[0]) > 0.0 ? R[0] / dot(R[0], R[0]) * aNor.x + R[1] / dot(R[1], R[1]) * aNor.y + R[2] / dot(R[2], R[2]) * aNor.z : aNor);
  vColor = iColor; vGlow = iGlow; vSun = uSunView * p; gl_Position = uView * p; }`;
const FRAGMENT = `${HEAD}in vec3 vPos; in vec3 vNor; in vec4 vColor; in float vGlow; in vec4 vSun; out vec4 color;
uniform vec3 uEye; uniform vec3 uSun; uniform vec3 uSunColor; uniform vec3 uUp; uniform vec3 uDown; uniform vec3 uHaze; uniform float uFar; uniform sampler2DShadow uShadow; uniform int uGround; uniform vec3 uGroundA; uniform vec3 uGroundB;
float hash(vec2 p) { return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453); }
float noise(vec2 p) { vec2 i = floor(p), f = fract(p); f = f * f * (3.0 - 2.0 * f); return mix(mix(hash(i), hash(i + vec2(1, 0)), f.x), mix(hash(i + vec2(0, 1)), hash(i + vec2(1, 1)), f.x), f.y); }
float shade() { vec3 c = vSun.xyz * 0.5 + 0.5; if (c.x < 0.0 || c.y < 0.0 || c.x > 1.0 || c.y > 1.0 || c.z > 1.0) return 1.0;
  float s = 0.0, t = 1.0 / float(textureSize(uShadow, 0).x); for (int x = -1; x <= 1; x++) for (int y = -1; y <= 1; y++) s += texture(uShadow, vec3(c.xy + vec2(x, y) * t, c.z - 0.0012)); return s / 9.0; }
void main() {
  vec3 n = normalize(vNor), base = vColor.rgb; float far = length(vPos - uEye), fade = exp(-far / 28.0);
  if (uGround > 0) {
    vec2 p = vPos.xz; float big = noise(p * 0.07) * 0.6 + noise(p * 0.31) * 0.4, fine = mix(0.5, noise(p * 5.0) * 0.55 + noise(p * 17.0) * 0.45, fade);
    if (uGround == 1) { float stripe = smoothstep(-0.12, 0.12, sin(p.y * 0.785)); base = mix(uGroundA, uGroundB, big * 0.75 + fine * 0.5) * (0.93 + 0.1 * stripe); }
    else { float size = uGround == 2 ? 2.0 : 0.16; vec2 q = uGround == 2 ? p / size : vec2(p.x / 1.1 + floor(p.y / size) * 0.37, p.y / size), g = abs(fract(q) - 0.5), w = fwidth(q);
      float line = max(smoothstep(0.49 - w.x, 0.5, g.x), smoothstep((uGround == 2 ? 0.49 : 0.46) - w.y, 0.5, g.y)); base = mix(uGroundA, uGroundB, hash(floor(q)) * 0.5 + fine * 0.35) * (1.0 - 0.3 * line * clamp(1.0 - max(w.x, w.y), 0.0, 1.0)); }
  }
  base = pow(base, vec3(2.2));
  float light = max(dot(n, uSun), 0.0); if (light > 0.0) light *= shade();
  vec3 c = base * (uSunColor * light + mix(uDown, uUp, n.y * 0.5 + 0.5)) + base * vGlow * 2.6;
  float haze = 1.0 - exp(-pow(far / uFar, 1.6)); c = mix(c, uHaze, haze * (1.0 - 0.6 * min(vGlow, 1.0)));
  c = c / (1.0 + 0.28 * c); color = vec4(pow(c, vec3(1.0 / 2.2)), vColor.a);
}`;
const SKY_VERTEX = `${HEAD}out vec2 uv; void main() { uv = vec2((gl_VertexID << 1) & 2, gl_VertexID & 2) * 2.0 - 1.0; gl_Position = vec4(uv, 0.99999, 1.0); }`;
const SKY_FRAGMENT = `${HEAD}in vec2 uv; out vec4 color; uniform vec3 uF; uniform vec3 uR; uniform vec3 uU; uniform vec3 uHaze; uniform vec3 uTop; uniform vec3 uSun; uniform vec3 uSunColor; uniform float uStars;
float hash(vec3 p) { return fract(sin(dot(p, vec3(127.1, 311.7, 74.7))) * 43758.5453); }
void main() { vec3 d = normalize(uF + uv.x * uR + uv.y * uU); vec3 c = mix(uHaze, uTop, pow(clamp(d.y, 0.0, 1.0), 0.55)); float s = max(dot(d, uSun), 0.0);
  c += uSunColor * (pow(s, 900.0) * 3.0 + pow(s, 12.0) * 0.07); if (uStars > 0.0 && d.y > 0.02) c += uStars * step(0.9985, hash(floor(d * 170.0)));
  c = c / (1.0 + 0.28 * c); color = vec4(pow(c, vec3(1.0 / 2.2)), 1.0); }`;
const DEPTH = `${HEAD}void main() {}`;

/** The light and the ground of each place. */
const PLACES = {
  meadow: { sun: [0.42, 0.78, 0.36], sunColor: [2.0, 1.86, 1.6], up: [0.42, 0.52, 0.66], down: [0.17, 0.18, 0.12], haze: [0.62, 0.74, 0.86], top: [0.16, 0.34, 0.68], far: 420, ground: 1, a: [0.27, 0.42, 0.17], b: [0.42, 0.55, 0.25], stars: 0 },
  night: { sun: [-0.3, 0.8, 0.4], sunColor: [0.16, 0.2, 0.32], up: [0.05, 0.06, 0.1], down: [0.03, 0.03, 0.04], haze: [0.02, 0.026, 0.05], top: [0.004, 0.006, 0.02], far: 190, ground: 2, a: [0.3, 0.32, 0.36], b: [0.38, 0.4, 0.45], stars: 0.7 },
  hall: { sun: [0.2, 0.95, 0.15], sunColor: [0.75, 0.75, 0.72], up: [0.85, 0.88, 0.92], down: [0.4, 0.4, 0.4], haze: [0.66, 0.7, 0.74], top: [0.6, 0.64, 0.7], far: 260, ground: 2, a: [0.56, 0.58, 0.6], b: [0.68, 0.7, 0.71], stars: 0 },
  room: { sun: [0.35, 0.85, 0.3], sunColor: [0.8, 0.74, 0.64], up: [0.85, 0.83, 0.8], down: [0.48, 0.44, 0.4], haze: [0.8, 0.77, 0.72], top: [0.8, 0.77, 0.72], far: 200, ground: 3, a: [0.55, 0.38, 0.23], b: [0.72, 0.52, 0.33], stars: 0 },
};
export const hex = (text, other = '#8a93a0') => { const t = /^#[0-9a-f]{6}$/i.test(text || '') ? text : other; return [1, 3, 5].map((k) => parseInt(t.slice(k, k + 2), 16) / 255); };

// -- meshes: position and normal, unit size round the middle --------------------------------------------------------------------------
function box() { const v = []; for (let a = 0; a < 3; a++) for (const s of [-1, 1]) { const at = (p, q) => { const c = [0, 0, 0]; c[a] = s / 2; c[(a + 1) % 3] = p / 2; c[(a + 2) % 3] = q / 2; const n = [0, 0, 0]; n[a] = s; return [...c, ...n]; }; const c = [at(-1, -1), at(1, -1), at(1, 1), at(-1, 1)]; for (const k of [0, 1, 2, 0, 2, 3]) v.push(...c[k]); } return v; }
function round(profile, sides) {                              // [[radius, height]…] turned about y
  const v = [];
  for (let i = 0; i + 1 < profile.length; i++) for (let k = 0; k < sides; k++) {
    const [[r, y], [q, z]] = [profile[i], profile[i + 1]], l = Math.hypot(q - r, z - y) || 1, at = (rr, yy, a, own) => [rr * Math.cos(a), yy, rr * Math.sin(a), ...own];
    const a = (2 * Math.PI * k) / sides, b = (2 * Math.PI * (k + 1)) / sides, flat = (t) => [((z - y) / l) * Math.cos(t), (r - q) / l, ((z - y) / l) * Math.sin(t)];
    const p = [at(r, y, a, flat(a)), at(r, y, b, flat(b)), at(q, z, b, flat(b)), at(q, z, a, flat(a))]; for (const m of [0, 1, 2, 0, 2, 3]) v.push(...p[m]);
  }
  return v;
}
const MESHES = { box: box(), cylinder: round([[0, -0.5], [0.5, -0.5], [0.5, 0.5], [0, 0.5]], 20), cone: round([[0, -0.5], [0.5, -0.5], [0, 0.5]], 14),
  ball: (() => { const v = []; const p = (i, k) => { const a = (Math.PI * i) / 10 - Math.PI / 2, b = (2 * Math.PI * k) / 16, n = [Math.cos(a) * Math.cos(b), Math.sin(a), Math.cos(a) * Math.sin(b)]; return [...n.map((c) => c / 2), ...n]; }; for (let i = 0; i < 10; i++) for (let k = 0; k < 16; k++) for (const [a, b] of [[0, 0], [0, 1], [1, 1], [0, 0], [1, 1], [1, 0]]) v.push(...p(i + a, k + b)); return v; })() };

/** The turn of a quaternion (w, x, y, z) as a matrix for bodies. */
export const turnOf = ([w, x, y, z]) => [1 - 2 * (y * y + z * z), 2 * (x * y + w * z), 2 * (x * z - w * y), 0, 2 * (x * y - w * z), 1 - 2 * (x * x + z * z), 2 * (y * z + w * x), 0, 2 * (x * z + w * y), 2 * (y * z - w * x), 1 - 2 * (x * x + y * y), 0, 0, 0, 0, 1];
const D = Math.PI / 180, body = (mesh, m, color, more) => ({ mesh, m, color, glow: 0, alpha: 1, ...more });

/** A drone at the origin, looking along x: bodies to be moved with it. */
export function droneBodies(drone, ghost = false) {
  const arm = drone.arm / Math.SQRT2, r = drone.radius, [l, tall, w] = drone.body.map((v) => v / 1000), own = hex(drone.colour), dark = [0.13, 0.14, 0.16], out = [], more = ghost ? { alpha: 0.38, glow: 0.4 } : {}, col = (c) => (ghost ? [0.55, 0.8, 1] : c);
  const add = (mesh, m, c, extra) => out.push(body(mesh, m, col(c), { ...more, ...extra }));
  add('box', S(l, 0.12 * tall + 0.002, w), dark); add('box', chain(T(0, tall * 0.5, 0), S(l * 0.55, tall * 0.6, w * 0.75)), [0.24, 0.26, 0.3]); add('box', chain(T(-l * 0.05, tall + tall * 0.4, 0), S(l * 0.66, tall * 0.75, w * 0.85)), own);
  add('box', chain(T(l * 0.48, tall * 0.55, 0), RZ((drone.camera_tilt || 0) * D), S(w * 0.4, w * 0.45, w * 0.45)), [0.9, 0.55, 0.18]);
  for (const s of [1, -1]) add('box', chain(RY(s * 45 * D), S(2 * drone.arm, 0.1 * tall + 0.003, r * 0.2)), dark);
  for (const [x, z] of [[-1, 1], [1, 1], [-1, -1], [1, -1]]) {
    add('cylinder', chain(T(x * arm, r * 0.13, z * arm), S(r * 0.45, r * 0.26, r * 0.45)), [0.62, 0.65, 0.7]);
    add('cylinder', chain(T(x * arm, r * 0.3, z * arm), S(2 * r, r * 0.02 + 0.0004, 2 * r)), x > 0 ? own : [0.75, 0.78, 0.82], { alpha: ghost ? 0.2 : 0.33 });
    if (drone.ducts) for (let k = 0; k < 12; k++) add('box', chain(T(x * arm, r * 0.2, z * arm), RY(k * 30 * D), T(r * 1.07, 0, 0), S(r * 0.06, r * 0.5, r * 0.57)), dark);
  }
  return out;
}

/** What stands still on a track. */
function things(track) {
  const out = [];
  for (const t of track.things) {
    const [x, z] = t.at, [l, h, w] = t.size;
    if (t.kind === 'box') out.push(body('box', chain(T(x, t.raise + h / 2, z), RY(t.yaw * D), S(l, h, w)), hex(t.colour, '#98a0ab')));
    else if (t.kind === 'pole') out.push(body('cylinder', chain(T(x, t.raise + h / 2, z), S(l, h, l)), hex(t.colour, '#b9bec6')));
    else {
      const c = Math.min(l, h), shade = 0.8 + 0.35 * Math.abs(Math.sin(x * 12.9 + z * 78.2)), green = [0.2 * shade, 0.38 * shade, 0.15 * shade], mid = h - (c / 2) * 0.95;
      out.push(body('cylinder', chain(T(x, h * 0.25, z), S(0.12 * l + 0.1, h * 0.5, 0.12 * l + 0.1)), [0.36, 0.26, 0.18]), body('ball', chain(T(x, mid, z), S(c, c, c)), green));
      for (let k = 0; k < 5; k++) out.push(body('ball', chain(T(x + Math.cos(k * 2.5 + x) * c * 0.27, mid + Math.sin(k * 1.9) * c * 0.2, z + Math.sin(k * 2.5 + x) * c * 0.27), S(c * 0.6, c * 0.55, c * 0.6)), green.map((v) => v * (0.88 + 0.07 * k))));
    }
  }
  if (track.size) {
    const [l, h, w] = track.size, hall = track.place === 'hall', wall = hall ? [0.74, 0.77, 0.8] : [0.86, 0.84, 0.79], th = 0.2;
    for (const s of [-1, 1]) out.push(body('box', chain(T(s * (l / 2 + th / 2), h / 2, 0), S(th, h, w + 2 * th)), wall), body('box', chain(T(0, h / 2, s * (w / 2 + th / 2)), S(l, h, th)), wall.map((v) => v * 0.95)));
    out.push(body('box', chain(T(0, h + th / 2, 0), S(l, th, w)), [0.8, 0.81, 0.82]));
    if (hall) for (let k = 0; k < Math.floor(l / 8); k++) out.push(body('box', chain(T(-l / 2 + 4 + 8 * k, h - 0.06, 0), S(0.3, 0.06, w * 0.8)), [1, 0.98, 0.92], { glow: 0.8 }));
    else out.push(body('box', chain(T(l / 2 - 0.02, h * 0.55, -w * 0.18), S(0.03, h * 0.5, w * 0.36)), [0.75, 0.87, 1], { glow: 0.7 }), body('box', chain(T(0, 0.04, w / 2 - 0.01), S(l, 0.08, 0.02)), [0.95, 0.94, 0.9]));
  }
  const [sx, sz] = track.start.at, small = track.place === 'room' ? 0.35 : 1;
  out.push(body('cylinder', chain(T(sx, 0.004, sz), S(1.5 * small, 0.008, 1.5 * small)), [0.95, 0.76, 0.2]), body('box', chain(T(sx, 0.01, sz), RY(track.start.yaw * D), T(0.3 * small, 0, 0), S(0.6 * small, 0.004, 0.1 * small)), [0.15, 0.16, 0.18]));
  return out;
}

// -- without a graphics card -------------------------------------------------------------------------------------------------------------
// Flat faces from far to near on a plain canvas: no shadows and no haze but that of the colour, for a few hundred bodies at a flying pace.
const FACES = (() => {
  const ring = (n, y) => Array.from({ length: n }, (_, k) => [Math.cos((2 * Math.PI * k) / n) / 2, y, Math.sin((2 * Math.PI * k) / n) / 2]), low = ring(8, -0.5), high = ring(8, 0.5), out = { box: [], cylinder: [low, high], cone: [low] };
  for (let a = 0; a < 3; a++) for (const s of [-0.5, 0.5]) out.box.push([[-0.5, -0.5], [0.5, -0.5], [0.5, 0.5], [-0.5, 0.5]].map(([p, q]) => { const c = [0, 0, 0]; c[a] = s; c[(a + 1) % 3] = p; c[(a + 2) % 3] = q; return c; }));
  for (let k = 0; k < 8; k++) { const n = (k + 1) % 8; out.cylinder.push([low[k], low[n], high[n], high[k]]); out.cone.push([low[k], low[n], [0, 0.5, 0]]); }
  return out;
})();
const css = (c, alpha = 1) => `rgba(${c.map((v) => Math.round(255 * Math.min(1, Math.max(0, v)))).join(',')},${alpha})`, blend = (a, b, u) => a.map((v, i) => v * (1 - u) + b[i] * u);
function flatly(g, w, h, cam, view, sun, moving) {
  const { eye, fwd, up, right, k, near } = cam, L = view.light, track = view.track, night = track.place === 'night', lamp = night ? 0.4 : 1, haze = L.haze.map((v) => v ** (1 / 1.6)), dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
  const see = (p) => { const d = [p[0] - eye[0], p[1] - eye[1], p[2] - eye[2]]; return [dot(d, right), dot(d, up), dot(d, fwd)]; }, flat = (p) => [w / 2 + (p[0] / p[2]) * k, h / 2 - (p[1] / p[2]) * k];
  const cut = (points) => { const out = []; for (let i = 0; i < points.length; i++) { const a = points[i], b = points[(i + 1) % points.length]; if (a[2] >= near) out.push(a); if ((a[2] >= near) !== (b[2] >= near)) { const u = (near - a[2]) / (b[2] - a[2]); out.push(a.map((v, j) => v + (b[j] - v) * u)); } } return out; };
  const draw = (points, color) => { const q = cut(points); if (q.length < 3) return; g.beginPath(); q.forEach((p, i) => { const [x, y] = flat(p); if (i) g.lineTo(x, y); else g.moveTo(x, y); }); g.closePath(); g.fillStyle = color; g.fill(); };
  const line = (a, b) => { let p = see(a), q = see(b); if (p[2] < near && q[2] < near) return; if (p[2] < near || q[2] < near) { const u = (near - p[2]) / (q[2] - p[2]), m = p.map((v, j) => v + (q[j] - v) * u); if (p[2] < near) p = m; else q = m; } const [x, y] = flat(p), [u, v] = flat(q); g.moveTo(x, y); g.lineTo(u, v); };
  g.fillStyle = css(blend(haze, L.top.map((v) => v ** (1 / 1.6)), 0.55)); g.fillRect(0, 0, w, h);
  const size = track.size, far = size ? 0 : 900, ex = size ? size[0] / 2 : 0, ez = size ? size[2] / 2 : 0, ground = blend(L.a, L.b, 0.5).map((v) => v * (night ? 0.35 : 1)), edge = size ? [[-ex, 0, -ez], [ex, 0, -ez], [ex, 0, ez], [-ex, 0, ez]] : [[-far, 0, -far], [far, 0, -far], [far, 0, far], [-far, 0, far]].map(([x, y, z]) => [x + eye[0], y, z + eye[2]]);
  if (!size) { for (const [low, u] of [[-0.02, 0.9], [0.03, 0.6], [0.08, 0.3]]) draw([[-1, -1], [1, -1], [1, 1], [-1, 1]].map(([x, z]) => see([eye[0] + x * 900, eye[1] + low * 900 - 40, eye[2] + z * 900])), css(haze, u * 0.35)); }
  draw(edge.map(see), css(ground));
  const cell = size ? (size[0] < 20 ? 0.5 : 2) : 5, reach = size ? Math.max(ex, ez) : 90, cx = size ? 0 : Math.round(eye[0] / cell) * cell, cz = size ? 0 : Math.round(eye[2] / cell) * cell;                     // squares, for the eye to see the speed by
  g.strokeStyle = css(ground.map((v) => v * (night ? 1.7 : 0.82))); g.lineWidth = 1; g.beginPath(); for (let v = -reach; v <= reach; v += cell) { const zr = size ? ez : reach, xr = size ? ex : reach; if (Math.abs(v) <= xr) line([cx + v, 0, cz - zr], [cx + v, 0, cz + zr]); if (Math.abs(v) <= zr) line([cx - xr, 0, cz + v], [cx + xr, 0, cz + v]); } g.stroke();
  const faces = []; let own = null;
  const add = (b, moves) => {
    const m = b.m, mid = see([m[12], m[13], m[14]]), wide = Math.max(Math.hypot(m[0], m[1], m[2]), Math.hypot(m[4], m[5], m[6]), Math.hypot(m[8], m[9], m[10])); if (mid[2] < -wide || (mid[2] > 0 && (wide * k) / mid[2] < 0.7)) return;
    const air = size ? 0 : 1 - Math.exp(-((Math.max(0, mid[2]) / L.far) ** 1.6)), tint = (light) => css(blend(b.color.map((v) => Math.min(1, v * (light * lamp + b.glow))), haze, air), b.alpha);
    if (moves && !own && m[13] > 0 && wide < 0.5) own = [m[12], m[14], m[13]];
    if (b.mesh === 'ball') { if (mid[2] > near) faces.push({ z: mid[2], ball: [...flat(mid), (wide / 2 / mid[2]) * k], light: tint(1.12), dark: tint(0.62) }); return; }
    for (const f of FACES[b.mesh]) {
      const p = f.map((v) => [m[0] * v[0] + m[4] * v[1] + m[8] * v[2] + m[12], m[1] * v[0] + m[5] * v[1] + m[9] * v[2] + m[13], m[2] * v[0] + m[6] * v[1] + m[10] * v[2] + m[14]]), a = p[1].map((v, i) => v - p[0][i]), c = p[2].map((v, i) => v - p[0][i]);
      let n = [a[1] * c[2] - a[2] * c[1], a[2] * c[0] - a[0] * c[2], a[0] * c[1] - a[1] * c[0]]; const l = Math.hypot(...n) || 1, out = dot(n, p[0].map((v, i) => v - m[12 + i])) < 0 ? -1 : 1; n = n.map((v) => (v / l) * out);
      if (dot(n, p[0].map((v, i) => v - eye[i])) > 0) continue;                                 // its back
      const q = p.map(see); if (q.every((v) => v[2] < near)) continue; faces.push({ z: q.reduce((s, v) => s + v[2], 0) / q.length, q, color: tint(0.6 + 0.24 * n[1] + 0.3 * Math.max(0, dot(n, sun))) });
    }
  };
  for (const b of view.solid) add(b); for (const b of moving) add(b, true);
  if (own) { const r = 0.16 + own[2] * 0.02, deep = 0.45 / (1 + own[2] * 0.12); draw(Array.from({ length: 12 }, (_, i) => see([own[0] + r * Math.cos(i * 0.5236), 0.003, own[1] + r * Math.sin(i * 0.5236)])), `rgba(0,0,0,${deep})`); }
  faces.sort((a, b) => b.z - a.z);
  for (const f of faces) if (f.ball) { const [x, y, r] = f.ball; if (x + r < 0 || x - r > w || y + r < 0 || y - r > h) continue; const c = g.createRadialGradient(x - r * 0.3, y - r * 0.4, r * 0.1, x, y, r); c.addColorStop(0, f.light); c.addColorStop(1, f.dark); g.fillStyle = c; g.beginPath(); g.arc(x, y, r, 0, 7); g.fill(); } else draw(f.q, f.color);
}

export class DroneView {
  constructor(canvas) {
    this.canvas = canvas;
    this.gl = canvas.getContext('webgl2', { antialias: true, alpha: false, powerPreference: 'high-performance' });
    if (!this.gl) { this.flat = canvas.getContext('2d', { alpha: false }); return; }                       // no graphics card: the processor draws, see flatly()
    canvas.addEventListener('webglcontextlost', (e) => { e.preventDefault(); this.lost = true; });
    canvas.addEventListener('webglcontextrestored', () => { this.lost = false; this.setup(); if (this.track) this.show(this.track); });
    this.setup();
  }

  setup() {
    const gl = this.gl;
    this.simple = /swiftshader|llvmpipe|software/i.test(String(gl.getParameter(gl.RENDERER)));
    const program = (vertex, fragment) => {
      const p = gl.createProgram();
      for (const [type, source] of [[gl.VERTEX_SHADER, vertex], [gl.FRAGMENT_SHADER, fragment]]) { const s = gl.createShader(type); gl.shaderSource(s, source); gl.compileShader(s); if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(s)); gl.attachShader(p, s); }
      gl.linkProgram(p); if (!gl.getProgramParameter(p, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(p));
      const at = {}; for (let i = 0; i < gl.getProgramParameter(p, gl.ACTIVE_UNIFORMS); i++) { const n = gl.getActiveUniform(p, i).name; at[n] = gl.getUniformLocation(p, n); }
      return { p, at };
    };
    this.lit = program(VERTEX, FRAGMENT); this.sky = program(SKY_VERTEX, SKY_FRAGMENT); this.depth = program(VERTEX, DEPTH);
    this.empty = gl.createVertexArray(); this.meshes = {};
    for (const [name, data] of Object.entries(MESHES)) { const b = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, b); gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(data), gl.STATIC_DRAW); this.meshes[name] = { buffer: b, count: data.length / 6 }; }
    this.still = this.batches(); this.moving = this.batches(); this.clear = this.batches(); this.ground = this.batches();
    const size = (this.shadowSize = this.simple ? 1024 : 2048), t = (this.shadow = gl.createTexture());
    gl.bindTexture(gl.TEXTURE_2D, t); gl.texStorage2D(gl.TEXTURE_2D, 1, gl.DEPTH_COMPONENT24, size, size);
    for (const [k, v] of [[gl.TEXTURE_MIN_FILTER, gl.LINEAR], [gl.TEXTURE_MAG_FILTER, gl.LINEAR], [gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE], [gl.TEXTURE_COMPARE_MODE, gl.COMPARE_REF_TO_TEXTURE]]) gl.texParameteri(gl.TEXTURE_2D, k, v);
    this.target = gl.createFramebuffer(); gl.bindFramebuffer(gl.FRAMEBUFFER, this.target); gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.DEPTH_ATTACHMENT, gl.TEXTURE_2D, t, 0); gl.bindFramebuffer(gl.FRAMEBUFFER, null);
  }

  batches() {
    const gl = this.gl, out = {};
    for (const [name, mesh] of Object.entries(this.meshes)) {
      const array = gl.createVertexArray(), buffer = gl.createBuffer(); gl.bindVertexArray(array);
      gl.bindBuffer(gl.ARRAY_BUFFER, mesh.buffer); for (const k of [0, 1]) { gl.enableVertexAttribArray(k); gl.vertexAttribPointer(k, 3, gl.FLOAT, false, 24, 12 * k); }
      gl.bindBuffer(gl.ARRAY_BUFFER, buffer); for (let k = 0; k < 6; k++) { gl.enableVertexAttribArray(2 + k); gl.vertexAttribPointer(2 + k, k === 5 ? 1 : 4, gl.FLOAT, false, 84, 16 * k); gl.vertexAttribDivisor(2 + k, 1); }
      out[name] = { array, buffer, count: mesh.count, many: 0 };
    }
    gl.bindVertexArray(null); return out;
  }

  fill(batches, bodies) {
    const gl = this.gl, sorted = Object.fromEntries(Object.keys(batches).map((k) => [k, []]));
    for (const b of bodies) sorted[b.mesh].push(...b.m, ...b.color, b.alpha, b.glow);
    for (const [name, data] of Object.entries(sorted)) { const b = batches[name]; b.many = data.length / 21; if (b.many) { gl.bindBuffer(gl.ARRAY_BUFFER, b.buffer); gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(data), gl.DYNAMIC_DRAW); } }
  }

  paintAll(batches) { const gl = this.gl; for (const b of Object.values(batches)) if (b.many) { gl.bindVertexArray(b.array); gl.drawArraysInstanced(gl.TRIANGLES, 0, b.count, b.many); } }

  /** Another track. */
  show(track) {
    this.track = track; this.light = PLACES[track.place] || PLACES.meadow; this.solid = things(track);
    if (this.gl && !this.lost) this.fill(this.still, this.solid);
    if (this.gl && !this.lost) this.fill(this.ground, [body('box', chain(T(0, -0.5, 0), track.size ? S(track.size[0], 1, track.size[2]) : S(3000, 1, 3000)), [1, 1, 1])]);
    this.gates = track.gates.map((g, n) => {
      const out = track.bars[n].map((b) => ({ m: chain(T(...b.at), RY(b.yaw * D), S(...b.size)), low: b.size[1] > 1.5 * b.size[2] }));
      if (g.kind === 'flag') { const way = g.side === 'left' ? -1 : 1, tall = g.height; out.push({ m: chain(T(g.at[0], tall * 0.78, g.at[1]), RY(g.yaw * D), T(0, 0, (way * tall) / 7), S(0.03, tall * 0.42, tall / 3.6)), cloth: true }); }
      const o = track.openings[n], small = Math.min(...o.half) * 0.28, mid = g.kind === 'dive' ? o.at : [o.at[0], o.at[1] + o.half[1] + small * 2, o.at[2]],                         // over the gate, where it hides nothing
         arrow = g.kind === 'dive' ? chain(T(...mid), RZ(g.up ? 0 : Math.PI)) : chain(T(...mid), RY(g.yaw * D), RZ(-Math.PI / 2));
      return { bars: out, arrow: g.kind === 'flag' ? null : chain(arrow, S(small, small * 1.7, small)) };
    });
  }

  /** The gates in the colours of what comes next, as bodies. */
  gateBodies(next, racing) {
    const out = [], night = this.track.place === 'night' ? 0.9 : 0.12, many = this.gates.length;
    this.gates.forEach((g, n) => {
      const c = racing && n === next ? [0.2, 0.95, 0.45] : racing && many > 2 && n === (next + 1) % many ? [1, 0.72, 0.15] : [0.93, 0.36, 0.2], glow = racing && n === next ? 0.6 + night : night;
      for (const b of g.bars) out.push(body('box', b.m, b.cloth || !b.low ? c : c.map((v) => v * 0.8 + 0.12), { glow }));
      if (racing && n === next && g.arrow) out.push(body('cone', g.arrow, [0.2, 0.95, 0.45], { alpha: 0.55, glow: 0.6 }));
    });
    return out;
  }

  /** camera: {eye, fwd, up, fov: vertical, in degrees}; moving: bodies. */
  draw(camera, moving) {
    const gl = this.gl, canvas = this.canvas;
    if (this.lost || !this.track) return false;
    const dpr = Math.min(this.flat ? 1 : this.simple ? 0.7 : 2, window.devicePixelRatio || 1), w = Math.round(canvas.clientWidth * dpr), h = Math.round(canvas.clientHeight * dpr);
    if (!w || !h) return false;
    if (canvas.width !== w || canvas.height !== h) { canvas.width = w; canvas.height = h; }
    const L = this.light, len = Math.hypot(...L.sun), sun = L.sun.map((v) => v / len), { eye, fwd, up } = camera, cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]], dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
    const right = cross(fwd, up), look = (r, u, f, e) => [r[0], u[0], -f[0], 0, r[1], u[1], -f[1], 0, r[2], u[2], -f[2], 0, -dot(r, e), -dot(u, e), dot(f, e), 1];
    const near = this.track.place === 'room' ? 0.012 : 0.04, far = 1500, k = 1 / Math.tan((camera.fov * D) / 2), aspect = w / h;
    const view = mul([k / aspect, 0, 0, 0, 0, k, 0, 0, 0, 0, (far + near) / (near - far), -1, 0, 0, (2 * far * near) / (near - far), 0], look(right, up, fwd, eye));
    if (this.flat) { flatly(this.flat, w, h, { eye, fwd, up, right, k: (k * h) / 2, near }, this, sun, moving); this.view = view; return true; }
    // the sun sees what lies before the camera
    const span = this.track.size ? Math.max(...this.track.size) * 0.62 : 42, mid = this.track.size ? [0, 0, 0] : [eye[0] + fwd[0] * span * 0.6, 0, eye[2] + fwd[2] * span * 0.6], sr = (() => { const c = cross([0, 0, 1], sun), l = Math.hypot(...c); return c.map((v) => v / l); })(), su = cross(sun, sr);
    const cell = (2 * span) / this.shadowSize, snap = (v) => Math.round(v / cell) * cell, a = snap(dot(mid, sr)), b = snap(dot(mid, su)), at = [0, 1, 2].map((i) => sr[i] * a + su[i] * b + sun[i] * (dot(mid, sun) + 120));
    const sunView = mul([1 / span, 0, 0, 0, 0, 1 / span, 0, 0, 0, 0, -2 / 260, 0, 0, 0, -1, 1], look(sr, su, sun.map((v) => -v), at));
    const solid = [], clear = []; for (const q of moving) (q.alpha < 1 ? clear : solid).push(q);
    this.fill(this.moving, solid); this.fill(this.clear, clear);
    gl.enable(gl.DEPTH_TEST); gl.disable(gl.BLEND); gl.disable(gl.CULL_FACE);
    gl.bindFramebuffer(gl.FRAMEBUFFER, this.target); gl.viewport(0, 0, this.shadowSize, this.shadowSize); gl.clear(gl.DEPTH_BUFFER_BIT); gl.useProgram(this.depth.p); gl.uniformMatrix4fv(this.depth.at.uView, false, sunView);
    if (this.depth.at.uSunView) gl.uniformMatrix4fv(this.depth.at.uSunView, false, sunView);
    if (this.track.size) this.paintAll(this.moving); else { this.paintAll(this.still); this.paintAll(this.moving); }                  // under a roof the walls would shade it all
    gl.bindFramebuffer(gl.FRAMEBUFFER, null); gl.viewport(0, 0, w, h); gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
    gl.useProgram(this.sky.p); gl.depthMask(false); gl.bindVertexArray(this.empty); const s = this.sky.at;
    gl.uniform3fv(s.uF, fwd); gl.uniform3fv(s.uR, right.map((v) => (v * aspect) / k)); gl.uniform3fv(s.uU, up.map((v) => v / k)); gl.uniform3fv(s.uHaze, L.haze); gl.uniform3fv(s.uTop, L.top); gl.uniform3fv(s.uSun, sun); gl.uniform3fv(s.uSunColor, L.sunColor); gl.uniform1f(s.uStars, L.stars); gl.drawArrays(gl.TRIANGLES, 0, 3); gl.depthMask(true);
    gl.useProgram(this.lit.p); const u = this.lit.at; gl.activeTexture(gl.TEXTURE0); gl.bindTexture(gl.TEXTURE_2D, this.shadow); gl.uniform1i(u.uShadow, 0);
    gl.uniformMatrix4fv(u.uView, false, view); gl.uniformMatrix4fv(u.uSunView, false, sunView); gl.uniform3fv(u.uEye, eye); gl.uniform3fv(u.uSun, sun);
    for (const [name, value] of [['uSunColor', L.sunColor], ['uUp', L.up], ['uDown', L.down], ['uHaze', L.haze], ['uGroundA', L.a], ['uGroundB', L.b]]) gl.uniform3fv(u[name], value);
    gl.uniform1f(u.uFar, L.far); gl.uniform1i(u.uGround, 0); this.paintAll(this.still); this.paintAll(this.moving);
    gl.uniform1i(u.uGround, L.ground); this.paintAll(this.ground); gl.uniform1i(u.uGround, 0);
    gl.enable(gl.BLEND); gl.blendFunc(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA); gl.depthMask(false); this.paintAll(this.clear); gl.depthMask(true); gl.disable(gl.BLEND);
    this.view = view; return true;
  }

  /** Where a place in the world is on the view: {x, y} in CSS pixels, or null behind the camera. */
  project(p) {
    const m = this.view; if (!m) return null;
    const w = m[3] * p[0] + m[7] * p[1] + m[11] * p[2] + m[15]; if (w < 0.05) return null;
    return { x: ((m[0] * p[0] + m[4] * p[1] + m[8] * p[2] + m[12]) / w * 0.5 + 0.5) * this.canvas.clientWidth, y: (0.5 - (m[1] * p[0] + m[5] * p[1] + m[9] * p[2] + m[13]) / w * 0.5) * this.canvas.clientHeight };
  }
}
export { body };
