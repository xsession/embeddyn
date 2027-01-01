// embeddyn Lab: the 3-D view of the Slicer workspace (slicer.js): models as triangles, and the way of the nozzle as tubes, millions of them.
// Where the browser has no WebGL 2, slicersoft.js draws the same with the processor. Millimetres, z up. A matrix for a model is nine numbers, row by row, and a place.
import { Soft } from './slicersoft.js';
const sub = (a, b) => [a[0] - b[0], a[1] - b[1], a[2] - b[2]], dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2], cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
const unit = (v) => { const l = Math.hypot(...v) || 1; return v.map((x) => x / l); };
export const vec = { sub, dot, cross, unit };
export const E9 = [1, 0, 0, 0, 1, 0, 0, 0, 1];
export const mul9 = (a, b) => [0, 1, 2].flatMap((r) => [0, 1, 2].map((c) => a[r * 3] * b[c] + a[r * 3 + 1] * b[c + 3] + a[r * 3 + 2] * b[c + 6]));
export const on9 = (m, v) => [0, 1, 2].map((r) => m[r * 3] * v[0] + m[r * 3 + 1] * v[1] + m[r * 3 + 2] * v[2]);
export function inv9(m) { const [a, b, c, d, e, f, g, h, i] = m, k = a * (e * i - f * h) - b * (d * i - f * g) + c * (d * h - e * g) || 1e-12; return [e * i - f * h, c * h - b * i, b * f - c * e, f * g - d * i, a * i - c * g, c * d - a * f, d * h - e * g, b * g - a * h, a * e - b * d].map((v) => v / k); }
export function turn9(axis, a) { const [x, y, z] = unit(axis), c = Math.cos(a), s = Math.sin(a), t = 1 - c; return [t * x * x + c, t * x * y - s * z, t * x * z + s * y, t * x * y + s * z, t * y * y + c, t * y * z - s * x, t * x * z - s * y, t * y * z + s * x, t * z * z + c]; }

const HEAD = '#version 300 es\nprecision highp float; precision highp int;\n';
const MESH_V = `${HEAD}layout(location=0) in vec3 p; layout(location=1) in float s; uniform mat4 vp; uniform mat3 m; uniform vec3 at; out vec3 w; flat out int st; void main() { w = m * p + at; st = int(s + .5); gl_Position = vp * vec4(w, 1.); }`;
const MESH_F = `${HEAD}in vec3 w; flat in int st; uniform vec3 eye, color; uniform float alpha, hang; uniform int flat_; uniform vec3 paint[17]; out vec4 o;
void main() { if (flat_ == 1) { o = vec4(color, alpha); return; } vec3 n = normalize(cross(dFdx(w), dFdy(w))), v = normalize(eye - w); if (dot(n, v) < 0.) n = -n;
  vec3 c = st > 0 ? paint[st] : color; if (hang > 0. && n.z < -hang && w.z > .05) c = mix(c, vec3(.9, .15, .1), .75); if (w.z < -.01) c = mix(c, vec3(.15), .6);
  vec3 l = normalize(vec3(-.35, -.55, .8)); float d = .34 + .42 * max(dot(n, l), 0.) + .22 * max(dot(n, v), 0.) + .1 * n.z; float g = pow(max(dot(reflect(-l, n), v), 0.), 24.) * .12; o = vec4(c * d + g, alpha); }`;
const WAY_V = `${HEAD}layout(location=0) in vec3 p; layout(location=1) in vec3 a; layout(location=2) in vec3 b; layout(location=3) in vec4 q; layout(location=4) in vec3 r; uniform mat4 vp; uniform uint mask; uniform int by; uniform vec3 pal[20]; uniform vec2 span; uniform float dim; out vec3 c; out vec3 n;
vec3 ramp(float t) { t = clamp(t, 0., 1.); vec3 k[6] = vec3[6](vec3(.16,.22,.65), vec3(.1,.55,.8), vec3(.1,.7,.45), vec3(.75,.8,.15), vec3(.95,.55,.1), vec3(.85,.12,.12)); float u = t * 5.; int i = int(min(floor(u), 4.)); return mix(k[i], k[i + 1], u - float(i)); }
void main() { int f = int(q.x + .5); vec3 d = b - a; float l = length(d); if (((mask >> uint(f)) & 1u) == 0u || l < 1e-5) { gl_Position = vec4(2., 2., 2., 1.); c = vec3(0.); n = vec3(0., 0., 1.); return; }
  d /= l; float w = f == 0 ? .07 : q.y, h = f == 0 ? .07 : q.z; vec3 s = abs(d.z) > .99 ? vec3(1., 0., 0.) : normalize(cross(d, vec3(0., 0., 1.))), u = cross(s, d); float e = f == 0 ? 0. : .2 * w;
  vec3 at = mix(a - d * e, b + d * e, p.x) + s * p.y * w * .5 + u * p.z * h * .5 - vec3(0., 0., h * .5); n = normalize(s * p.y + u * p.z);
  float v = by == 1 ? q.w : by == 2 ? q.y : by == 3 ? q.z : by == 4 ? r.x : by == 5 ? r.y : 0.; c = by == 0 ? pal[f] : by == 6 ? pal[int(r.z + .5) % 16] : f == 0 ? pal[0] : ramp((v - span.x) / max(span.y - span.x, 1e-6)); c *= dim; gl_Position = vp * vec4(at, 1.); }`;
const WAY_F = `${HEAD}in vec3 c; in vec3 n; uniform vec3 eye; out vec4 o; void main() { vec3 k = normalize(n); o = vec4(c * (.45 + .5 * max(dot(k, normalize(vec3(-.35, -.55, .8))), 0.) + .15 * k.z), 1.); }`;
const LINE_V = `${HEAD}layout(location=0) in vec3 p; uniform mat4 vp; void main() { gl_Position = vp * vec4(p, 1.); }`, LINE_F = `${HEAD}uniform vec4 color; out vec4 o; void main() { o = color; }`;
const STRIDE = 44;

export class View {
  constructor(canvas) {
    this.canvas = canvas; this.camera = { yaw: -0.5, pitch: 0.6, dist: 500, target: [125, 125, 20] }; this.meshes = new Map(); this.way = null;
    const gl = this.gl = canvas.getContext('webgl2', { antialias: true, alpha: false }); if (!gl) { this.soft = new Soft(canvas); return; }
    const program = (v, f) => { const p = gl.createProgram(); for (const [t, s] of [[gl.VERTEX_SHADER, v], [gl.FRAGMENT_SHADER, f]]) { const q = gl.createShader(t); gl.shaderSource(q, s); gl.compileShader(q); if (!gl.getShaderParameter(q, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(q)); gl.attachShader(p, q); } gl.linkProgram(p); const u = {}; for (let i = 0; i < gl.getProgramParameter(p, gl.ACTIVE_UNIFORMS); i++) { const name = gl.getActiveUniform(p, i).name; u[name.replace('[0]', '')] = gl.getUniformLocation(p, name); } return { p, u }; };
    this.mesh = program(MESH_V, MESH_F); this.tube = program(WAY_V, WAY_F); this.line = program(LINE_V, LINE_F);
    const form = [], ring = [[1, 0], [0, 1], [-1, 0], [0, -1]]; for (let k = 0; k < 4; k++) { const a = ring[k], b = ring[(k + 1) % 4]; form.push(0, ...a, 1, ...a, 1, ...b, 0, ...a, 1, ...b, 0, ...b); }
    this.form = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, this.form); gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(form), gl.STATIC_DRAW); this.formCount = form.length / 3; this.scratch = gl.createBuffer();
  }
  stored(data) { const { gl } = this; if (!gl) return null; const buffer = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, buffer); gl.bufferData(gl.ARRAY_BUFFER, data, gl.STATIC_DRAW); return buffer; }
  /** A model's triangles (nine numbers each) under a name. */
  keep(name, data) {
    if (this.meshes.has(name)) return this.meshes.get(name); const buffer = this.stored(data);
    const low = [Infinity, Infinity, Infinity], high = [-Infinity, -Infinity, -Infinity]; for (let i = 0; i < data.length; i += 3) for (let k = 0; k < 3; k++) { const v = data[i + k]; if (v < low[k]) low[k] = v; if (v > high[k]) high[k] = v; }
    const made = { data, buffer, count: data.length / 3, low, high, states: new Map() }; this.meshes.set(name, made); return made;
  }
  /** The states of painted triangles as a buffer; `paint` is an object that is replaced when it changes. */
  states(mesh, paint) {
    let held = mesh.states.get('now'); if (held?.paint === paint) return held.buffer; const { gl } = this, rows = new Uint8Array(mesh.count); for (const [t, s] of Object.entries(paint)) rows.fill(s, t * 3, t * 3 + 3);
    if (!held) { held = { buffer: gl.createBuffer() }; mesh.states.set('now', held); } held.paint = paint; gl.bindBuffer(gl.ARRAY_BUFFER, held.buffer); gl.bufferData(gl.ARRAY_BUFFER, rows, gl.DYNAMIC_DRAW); return held.buffer;
  }
  setWay(rows) { const { gl } = this; if (this.way && gl) gl.deleteBuffer(this.way.buffer); this.way = rows ? { rows, buffer: this.stored(rows), count: rows.length / 11 } : null; }
  lens() {
    const { yaw, pitch, dist, target } = this.camera, w = this.canvas.clientWidth, h = this.canvas.clientHeight, cp = Math.cos(pitch), out = [cp * Math.sin(yaw), -cp * Math.cos(yaw), Math.sin(pitch)], eye = target.map((v, k) => v + out[k] * dist), fwd = out.map((v) => -v);
    const right = [Math.cos(yaw), Math.sin(yaw), 0], up = cross(right, fwd), focal = 1 / Math.tan(0.35), near = Math.max(dist / 200, 0.1), far = dist * 6 + 2000;
    const P = (v) => { const d = sub(v, eye), z = dot(d, fwd); return { x: w / 2 + dot(d, right) / z * focal * h / 2, y: h / 2 - dot(d, up) / z * focal * h / 2, z }; };
    const a = focal * h / w, c = (far + near) / (far - near), d = -2 * far * near / (far - near), r = right, u = up, f = fwd, vp = [r[0] * a, u[0] * focal, f[0] * c, f[0], r[1] * a, u[1] * focal, f[1] * c, f[1], r[2] * a, u[2] * focal, f[2] * c, f[2], -dot(r, eye) * a, -dot(u, eye) * focal, -dot(f, eye) * c + d, -dot(f, eye)];
    return { eye, fwd, right, up, vp, project: P, scale: dist / (focal * h / 2), ray: (x, y) => ({ from: eye, along: unit(fwd.map((v, k) => v + (right[k] * (x - w / 2) - up[k] * (y - h / 2)) / (focal * h / 2))) }), w, h };
  }
  /** bodies: [{mesh, m, at, color, alpha, paint, colors, hang, box}], bed: {outline, low, size}, way: {from, top, end, mask, by, palette, span} */
  draw({ bodies = [], bed = null, way = null, sky = [0.1, 0.11, 0.13], light = false, lines = [] }) {
    if (this.soft) return this.slowly({ bodies, bed, way, sky, light, lines });
    const { gl, canvas } = this, dpr = Math.min(devicePixelRatio || 1, 2), w = Math.round(canvas.clientWidth * dpr), h = Math.round(canvas.clientHeight * dpr); if (!w || !h) return null; if (canvas.width !== w || canvas.height !== h) { canvas.width = w; canvas.height = h; }
    const lens = this.lens(); gl.viewport(0, 0, w, h); gl.clearColor(...sky, 1); gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT); gl.enable(gl.DEPTH_TEST); gl.blendFunc(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA);
    if (bed) this.bed(bed, lens, light);
    gl.useProgram(this.mesh.p); const { u } = this.mesh; gl.uniformMatrix4fv(u.vp, false, lens.vp); gl.uniform3fv(u.eye, lens.eye); gl.uniform1i(u.flat_, 0);
    for (const clear of [false, true]) for (const b of bodies) { const mesh = this.meshes.get(b.mesh); if (!mesh || (b.alpha ?? 1) < 1 !== clear) continue; if (clear) { gl.enable(gl.BLEND); gl.depthMask(false); }
      const m = b.m || E9; gl.uniformMatrix3fv(u.m, true, m); gl.uniform3fv(u.at, b.at); gl.uniform3fv(u.color, b.color); gl.uniform1f(u.alpha, b.alpha ?? 1); gl.uniform1f(u.hang, b.hang || 0); if (b.colors) gl.uniform3fv(u.paint, b.colors.flat());
      gl.bindBuffer(gl.ARRAY_BUFFER, mesh.buffer); gl.enableVertexAttribArray(0); gl.vertexAttribPointer(0, 3, gl.FLOAT, false, 0, 0); gl.vertexAttribDivisor(0, 0); if (b.paint) { gl.bindBuffer(gl.ARRAY_BUFFER, this.states(mesh, b.paint)); gl.enableVertexAttribArray(1); gl.vertexAttribPointer(1, 1, gl.UNSIGNED_BYTE, false, 0, 0); gl.vertexAttribDivisor(1, 0); } else { gl.disableVertexAttribArray(1); gl.vertexAttrib1f(1, 0); }
      gl.drawArrays(gl.TRIANGLES, 0, mesh.count); gl.disable(gl.BLEND); gl.depthMask(true); }
    if (way && this.way) this.tubes(way, lens);
    for (const l of lines) this.strokes(l.points, l.color, lens, l.over); return lens;
  }
  /** By the processor: fewer points while things move, if a full picture takes long, and a full one as soon as they stand. */
  slowly(scene) {
    const lens = this.lens(); if (!lens.w || !lens.h) return lens; const now = performance.now(), rough = this.slow > 45 && now - (this.drawn || 0) < 250 && !this.whole; clearTimeout(this.later);
    this.soft.draw({ ...scene, topEnd: this.topEnd }, lens, this.meshes, this.way, rough); this.drawn = performance.now(); if (!rough) this.slow = this.drawn - now; else this.later = setTimeout(() => { this.whole = true; this.slowly(scene); this.whole = false; }, 260); return lens;
  }
  tubes({ from, top, end, mask, by, palette, span }, lens) {
    const { gl } = this, { u } = this.tube; gl.useProgram(this.tube.p); gl.uniformMatrix4fv(u.vp, false, lens.vp); gl.uniform3fv(u.eye, lens.eye); gl.uniform1ui(u.mask, mask >>> 0); gl.uniform1i(u.by, by); gl.uniform3fv(u.pal, palette.flat()); gl.uniform2fv(u.span, span);
    gl.bindBuffer(gl.ARRAY_BUFFER, this.form); gl.enableVertexAttribArray(0); gl.vertexAttribPointer(0, 3, gl.FLOAT, false, 0, 0); gl.vertexAttribDivisor(0, 0); gl.bindBuffer(gl.ARRAY_BUFFER, this.way.buffer);
    const some = (a, b, dim) => { a = Math.max(1, a); if (b <= a) return; for (const [at, size, off] of [[1, 3, (a - 1) * STRIDE], [2, 3, a * STRIDE], [3, 4, a * STRIDE + 12], [4, 3, a * STRIDE + 28]]) { gl.enableVertexAttribArray(at); gl.vertexAttribPointer(at, size, gl.FLOAT, false, STRIDE, off); gl.vertexAttribDivisor(at, 1); } gl.uniform1f(u.dim, dim); gl.drawArraysInstanced(gl.TRIANGLES, 0, this.formCount, b - a); };
    const whole = end >= this.topEnd; some(from, top, whole ? 1 : 0.5); some(top, end, 1); for (const k of [1, 2, 3, 4]) { gl.vertexAttribDivisor(k, 0); gl.disableVertexAttribArray(k); }
  }
  bed({ outline, low, size }, lens, light) {
    const { gl } = this, { u } = this.mesh, mid = [low[0] + size[0] / 2, low[1] + size[1] / 2], tri = []; outline.forEach((p, i) => { const q = outline[(i + 1) % outline.length]; tri.push(mid[0], mid[1], -0.06, p[0], p[1], -0.06, q[0], q[1], -0.06); });
    gl.useProgram(this.mesh.p); gl.uniformMatrix4fv(u.vp, false, lens.vp); gl.uniformMatrix3fv(u.m, false, E9); gl.uniform3f(u.at, 0, 0, 0); gl.uniform3fv(u.color, light ? [0.95, 0.96, 0.97] : [0.19, 0.21, 0.24]); gl.uniform1i(u.flat_, 1); gl.uniform1f(u.alpha, lens.eye[2] < 0 ? 0.35 : 1); gl.uniform1f(u.hang, 0); gl.vertexAttrib1f(1, 0); gl.disableVertexAttribArray(1);
    gl.bindBuffer(gl.ARRAY_BUFFER, this.scratch); gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(tri), gl.DYNAMIC_DRAW); gl.enableVertexAttribArray(0); gl.vertexAttribPointer(0, 3, gl.FLOAT, false, 0, 0); gl.vertexAttribDivisor(0, 0); gl.enable(gl.BLEND); gl.depthMask(lens.eye[2] >= 0); gl.drawArrays(gl.TRIANGLES, 0, tri.length / 3); gl.disable(gl.BLEND); gl.depthMask(true);
    const fine = [], bold = [], round = outline.length > 4, rx = size[0] / 2, ry = size[1] / 2; for (const [k, o] of [[0, 1], [1, 0]]) for (let v = Math.ceil(low[k] / 10) * 10; v <= low[k] + size[k] + 1e-6; v += 10) { let a = low[o], b = low[o] + size[o]; if (round) { const t = (v - mid[k]) / (k ? ry : rx), r = Math.sqrt(Math.max(0, 1 - t * t)) * (o ? ry : rx); a = mid[o] - r; b = mid[o] + r; } const row = v % 50 === 0 ? bold : fine; row.push(...(k ? [a, v, 0, b, v, 0] : [v, a, 0, v, b, 0])); }
    const c = light ? 0 : 1; this.strokes(fine, [c, c, c, 0.07], lens); this.strokes(bold, [c, c, c, 0.2], lens); this.strokes(outline.flatMap((p, i) => [p[0], p[1], 0, ...outline[(i + 1) % outline.length], 0]), [c, c, c, 0.55], lens);
  }
  strokes(points, color, lens, over = false) { if (!points.length) return; const { gl } = this; gl.useProgram(this.line.p); gl.uniformMatrix4fv(this.line.u.vp, false, lens.vp); gl.uniform4fv(this.line.u.color, color); gl.bindBuffer(gl.ARRAY_BUFFER, this.scratch); gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(points), gl.DYNAMIC_DRAW); gl.enableVertexAttribArray(0); gl.vertexAttribPointer(0, 3, gl.FLOAT, false, 0, 0); gl.vertexAttribDivisor(0, 0); gl.disableVertexAttribArray(1); gl.enable(gl.BLEND); if (over) gl.disable(gl.DEPTH_TEST); gl.drawArrays(gl.LINES, 0, points.length / 3); gl.disable(gl.BLEND); gl.enable(gl.DEPTH_TEST); }
  /** What lies under this point of the canvas: {body, tri, far, point, normal (both on the plate)} or null. */
  pick(x, y, bodies) {
    const ray = this.lens().ray(x, y); let best = null;
    for (const b of bodies) { const mesh = this.meshes.get(b.mesh); if (!mesh) continue; const back = inv9(b.m || E9), o = on9(back, sub(ray.from, b.at)), d = on9(back, ray.along); let near = -Infinity, far = Infinity;
      for (let k = 0; k < 3; k++) { if (Math.abs(d[k]) < 1e-12) { if (o[k] < mesh.low[k] - 1e-6 || o[k] > mesh.high[k] + 1e-6) far = -1; } else { const s = (mesh.low[k] - o[k]) / d[k], t = (mesh.high[k] - o[k]) / d[k]; near = Math.max(near, Math.min(s, t)); far = Math.min(far, Math.max(s, t)); } } if (far < near - 1e-6 || far < 0 || best && near > best.far) continue;
      const v = mesh.data; let hit = -1, at = best ? best.far : Infinity; for (let i = 0; i < v.length; i += 9) { const ax = v[i], ay = v[i + 1], az = v[i + 2], e1x = v[i + 3] - ax, e1y = v[i + 4] - ay, e1z = v[i + 5] - az, e2x = v[i + 6] - ax, e2y = v[i + 7] - ay, e2z = v[i + 8] - az, px = d[1] * e2z - d[2] * e2y, py = d[2] * e2x - d[0] * e2z, pz = d[0] * e2y - d[1] * e2x, det = e1x * px + e1y * py + e1z * pz; if (det > -1e-14 && det < 1e-14) continue; const tx = o[0] - ax, ty = o[1] - ay, tz = o[2] - az, p = (tx * px + ty * py + tz * pz) / det; if (p < 0 || p > 1) continue; const qx = ty * e1z - tz * e1y, qy = tz * e1x - tx * e1z, qz = tx * e1y - ty * e1x, q = (d[0] * qx + d[1] * qy + d[2] * qz) / det; if (q < 0 || p + q > 1) continue; const t = (e2x * qx + e2y * qy + e2z * qz) / det; if (t > 1e-6 && t < at) { at = t; hit = i; } }
      if (hit >= 0) best = { body: b, tri: hit / 9, far: at, point: ray.from.map((c, k) => c + ray.along[k] * at), local: o.map((c, k) => c + d[k] * at), ray }; }
    if (best) { const v = this.meshes.get(best.body.mesh).data, i = best.tri * 9, m = best.body.m || E9, a = on9(m, [v[i + 3] - v[i], v[i + 4] - v[i + 1], v[i + 5] - v[i + 2]]), b = on9(m, [v[i + 6] - v[i], v[i + 7] - v[i + 1], v[i + 8] - v[i + 2]]); best.normal = unit(cross(a, b)); if (dot(best.normal, best.ray.along) > 0) best.normal = best.normal.map((c) => -c); }
    return best;
  }
  /** Where the ray meets a plane. */
  plane(x, y, point, normal) { const r = this.lens().ray(x, y), k = dot(r.along, normal); if (Math.abs(k) < 1e-6) return null; const t = dot(sub(point, r.from), normal) / k; return t > 0 ? r.from.map((c, i) => c + r.along[i] * t) : null; }
}
