// embeddyn Lab: the picture of slicerview.js worked out by the processor, where the browser has no WebGL 2. Each point has its own depth (1 / distance).
const unit = (v) => { const l = Math.hypot(...v) || 1; return v.map((x) => x / l); }, LIGHT = unit([-0.35, -0.55, 0.8]);
const RAMP = [[41, 56, 166], [26, 140, 204], [26, 178, 115], [191, 204, 38], [242, 140, 26], [217, 31, 31]];
export class Soft {
  constructor(canvas) { this.canvas = canvas; this.ctx = canvas.getContext('2d'); this.w = 0; this.h = 0; this.last = 0; this.part = document.createElement('canvas'); }
  size(w, h) { if (w === this.w && h === this.h) return; this.w = w; this.h = h; this.part.width = w; this.part.height = h; this.pctx = this.part.getContext('2d'); this.image = this.pctx.createImageData(w, h); this.px = new Uint32Array(this.image.data.buffer); this.depth = new Float32Array(w * h); }
  /** `rough`: fewer points, while something moves. */
  draw(scene, lens, meshes, way, rough) {
    const k = rough ? 0.5 : 1, w = Math.max(1, Math.round(lens.w * k)), h = Math.max(1, Math.round(lens.h * k)), { canvas } = this; if (canvas.width !== Math.round(lens.w) || canvas.height !== Math.round(lens.h)) { canvas.width = Math.round(lens.w); canvas.height = Math.round(lens.h); }
    this.size(w, h); this.lens = lens; this.f = h / 2 / Math.tan(0.35); const [r, g, b] = scene.sky.map((v) => v * 255); this.px.fill(0xff000000 | b << 16 | g << 8 | r); this.depth.fill(0);
    if (scene.bed) this.bed(scene.bed, scene.light);
    for (const clear of [false, true]) for (const q of scene.bodies || []) if (((q.alpha ?? 1) < 1) === clear && meshes.get(q.mesh)) this.body(q, meshes.get(q.mesh));
    if (scene.way && way) this.tubes(scene.way, way, scene.topEnd); for (const l of scene.lines || []) this.strokes(l.points, l.color);
    this.pctx.putImageData(this.image, 0, 0); this.ctx.imageSmoothingEnabled = true; this.ctx.drawImage(this.part, 0, 0, canvas.width, canvas.height);
  }
  /** A filled triangle of points on the screen with their depths. */
  tri(ax, ay, az, bx, by, bz, cx, cy, cz, color, alpha) {
    const { w, h, px, depth } = this, area = (bx - ax) * (cy - ay) - (by - ay) * (cx - ax); if (!area || !Number.isFinite(area)) return;
    const y0 = Math.max(0, Math.ceil(Math.min(ay, by, cy) - 0.5)), y1 = Math.min(h - 1, Math.floor(Math.max(ay, by, cy) - 0.5)), dx = ((bz - az) * (cy - ay) - (cz - az) * (by - ay)) / area, dy = ((cz - az) * (bx - ax) - (bz - az) * (cx - ax)) / area;
    for (let y = y0; y <= y1; y++) {
      const q = y + 0.5; let from = Infinity, to = -Infinity, t;
      if ((ay <= q) !== (by <= q)) { t = ax + (q - ay) / (by - ay) * (bx - ax); if (t < from) from = t; if (t > to) to = t; } if ((by <= q) !== (cy <= q)) { t = bx + (q - by) / (cy - by) * (cx - bx); if (t < from) from = t; if (t > to) to = t; } if ((cy <= q) !== (ay <= q)) { t = cx + (q - cy) / (ay - cy) * (ax - cx); if (t < from) from = t; if (t > to) to = t; }
      const x0 = Math.max(0, Math.ceil(from - 0.5)), x1 = Math.min(w - 1, Math.ceil(to - 0.5) - 1); let z = az + dx * (x0 + 0.5 - ax) + dy * (q - ay);
      for (let i = y * w + x0, n = x0; n <= x1; n++, i++, z += dx) if (z > depth[i]) { if (alpha >= 1) { depth[i] = z; px[i] = color; } else px[i] = mix(px[i], color, alpha); }
    }
  }
  body(q, mesh) {
    const { lens, f, w, h } = this, v = mesh.data, m = q.m || [1, 0, 0, 0, 1, 0, 0, 0, 1], { eye, right: R, up: U, fwd: F } = lens, alpha = q.alpha ?? 1, states = q.paint, p = new Float64Array(9), s = new Float64Array(9), near = 1;
    for (let i = 0, t = 0; i < v.length; i += 9, t++) {
      let out = false; for (let k = 0; k < 9; k += 3) { const a = v[i + k], b = v[i + k + 1], c = v[i + k + 2], x = p[k] = m[0] * a + m[1] * b + m[2] * c + q.at[0], y = p[k + 1] = m[3] * a + m[4] * b + m[5] * c + q.at[1], z = p[k + 2] = m[6] * a + m[7] * b + m[8] * c + q.at[2], ex = x - eye[0], ey = y - eye[1], ez = z - eye[2], d = ex * F[0] + ey * F[1] + ez * F[2]; if (d < near) { out = true; break; } s[k] = w / 2 + (ex * R[0] + ey * R[1] + ez * R[2]) / d * f; s[k + 1] = h / 2 - (ex * U[0] + ey * U[1] + ez * U[2]) / d * f; s[k + 2] = 1 / d; } if (out) continue;
      if (Math.max(s[0], s[3], s[6]) < 0 || Math.min(s[0], s[3], s[6]) > w || Math.max(s[1], s[4], s[7]) < 0 || Math.min(s[1], s[4], s[7]) > h) continue;
      const ux = p[3] - p[0], uy = p[4] - p[1], uz = p[5] - p[2], vx = p[6] - p[0], vy = p[7] - p[1], vz = p[8] - p[2]; let nx = uy * vz - uz * vy, ny = uz * vx - ux * vz, nz = ux * vy - uy * vx; const l = Math.sqrt(nx * nx + ny * ny + nz * nz) || 1; nx /= l; ny /= l; nz /= l;
      let ex = eye[0] - p[0], ey = eye[1] - p[1], ez = eye[2] - p[2]; const el = Math.sqrt(ex * ex + ey * ey + ez * ez); ex /= el; ey /= el; ez /= el; let face = nx * ex + ny * ey + nz * ez; if (face < 0) { nx = -nx; ny = -ny; nz = -nz; face = -face; }
      let c = states?.[t] ? q.colors[states[t]] : q.color, hang = q.hang && nz < -q.hang && Math.max(p[2], p[5], p[8]) > 0.05 ? 0.75 : 0; const light = 0.34 + 0.42 * Math.max(0, nx * LIGHT[0] + ny * LIGHT[1] + nz * LIGHT[2]) + 0.22 * face + 0.1 * nz, low = Math.max(p[2], p[5], p[8]) < -0.01 ? 0.5 : 1;
      const r = (c[0] * (1 - hang) + 0.9 * hang) * light * low * 255, g = (c[1] * (1 - hang) + 0.15 * hang) * light * low * 255, b = (c[2] * (1 - hang) + 0.1 * hang) * light * low * 255; this.tri(s[0], s[1], s[2], s[3], s[4], s[5], s[6], s[7], s[8], 0xff000000 | Math.min(255, b) << 16 | Math.min(255, g) << 8 | Math.min(255, r), alpha);
    }
  }
  spot(x, y, z) { const { eye, right: R, up: U, fwd: F } = this.lens, ex = x - eye[0], ey = y - eye[1], ez = z - eye[2], d = ex * F[0] + ey * F[1] + ez * F[2]; return d < 1 ? null : [this.w / 2 + (ex * R[0] + ey * R[1] + ez * R[2]) / d * this.f, this.h / 2 - (ex * U[0] + ey * U[1] + ez * U[2]) / d * this.f, 1 / d]; }
  /** The plate in small squares, so that one behind the eye does not take the others with it. */
  bed({ outline, low, size }, light) {
    const color = light ? 0xfff7f5f2 : 0xff3d3630, alpha = this.lens.eye[2] < 0 ? 0.35 : 1, step = Math.max(10, Math.max(...size) / 30), round = outline.length > 4, mid = [low[0] + size[0] / 2, low[1] + size[1] / 2], own = new Map(), at = (x, y) => { const k = `${x},${y}`; if (!own.has(k)) { let a = x, b = y; if (round) { const u = (x - mid[0]) / size[0] * 2, v = (y - mid[1]) / size[1] * 2; a = mid[0] + u * Math.sqrt(1 - v * v / 2) * size[0] / 2; b = mid[1] + v * Math.sqrt(1 - u * u / 2) * size[1] / 2; } own.set(k, this.spot(a, b, -0.06)); } return own.get(k); };
    const ends = (k) => Array.from({ length: Math.ceil(size[k] / step) + 1 }, (_, n) => Math.min(low[k] + size[k], low[k] + n * step)), xs = ends(0), ys = ends(1); for (let i = 0; i + 1 < xs.length; i++) for (let j = 0; j + 1 < ys.length; j++) { const a = at(xs[i], ys[j]), b = at(xs[i + 1], ys[j]), c = at(xs[i + 1], ys[j + 1]), d = at(xs[i], ys[j + 1]); if (a && b && c) this.tri(...a, ...b, ...c, color, alpha); if (a && c && d) this.tri(...a, ...c, ...d, color, alpha); }
    const t = light ? 0 : 1; for (const [k, o] of [[0, 1], [1, 0]]) for (let v = Math.ceil(low[k] / 10) * 10; v <= low[k] + size[k] + 1e-6; v += 10) { let a = low[o], b = low[o] + size[o]; if (round) { const u = (v - mid[k]) / (size[k] / 2), r = Math.sqrt(Math.max(0, 1 - u * u)) * size[o] / 2; a = mid[o] - r; b = mid[o] + r; } const row = []; for (let n = 0; n < 12; n++) { const p = a + (b - a) * n / 12, q = a + (b - a) * (n + 1) / 12; row.push(...(k ? [p, v, 0, q, v, 0] : [v, p, 0, v, q, 0])); } this.strokes(row, [t, t, t, v % 50 ? 0.07 : 0.2]); }
    this.strokes(outline.flatMap((p, i) => [p[0], p[1], 0, ...outline[(i + 1) % outline.length], 0]), [t, t, t, 0.55]);
  }
  strokes(points, [r, g, b, alpha]) {
    const { w, h, px, depth } = this, color = 0xff000000 | b * 255 << 16 | g * 255 << 8 | r * 255;
    for (let i = 0; i < points.length; i += 6) { const a = this.spot(points[i], points[i + 1], points[i + 2]), c = this.spot(points[i + 3], points[i + 4], points[i + 5]); if (!a || !c) continue; const n = Math.ceil(Math.max(Math.abs(c[0] - a[0]), Math.abs(c[1] - a[1]))); if (n > 8000) continue; for (let k = 0; k <= n; k++) { const t = n ? k / n : 0, x = Math.floor(a[0] + (c[0] - a[0]) * t), y = Math.floor(a[1] + (c[1] - a[1]) * t); if (x < 0 || y < 0 || x >= w || y >= h) continue; const at = y * w + x; if ((a[2] + (c[2] - a[2]) * t) * 1.0005 >= depth[at]) px[at] = mix(px[at], color, alpha); } }
  }
  /** Each line of plastic as a band that faces the eye, darker at its rims. */
  tubes({ from, top, end, mask, by, palette, span }, { rows: v }, topEnd) {
    const { w, h, px, depth, f, lens } = this, { eye, right: R, up: U, fwd: F } = lens, steep = Math.abs(F[2]), col = [0, 6, 4, 5, 7, 8][by] ?? 0, dark = end >= topEnd ? 1 : 0.5;
    for (let k = Math.max(1, from); k < end; k++) {
      const i = k * 11, ft = v[i + 3]; if (!(mask >>> ft & 1)) continue; const ax = v[i - 11], ay = v[i - 10], az = v[i - 9], bx = v[i], by_ = v[i + 1], bz = v[i + 2], lx = bx - ax, ly = by_ - ay, lz = bz - az; if (!lx && !ly && !lz) continue; const half = ft ? v[i + 5] / 2 : 0;
      let ex = ax - eye[0], ey = ay - eye[1], ez = az - half - eye[2]; const da = ex * F[0] + ey * F[1] + ez * F[2], x0 = w / 2 + (ex * R[0] + ey * R[1] + ez * R[2]) / da * f, y0 = h / 2 - (ex * U[0] + ey * U[1] + ez * U[2]) / da * f; ex = bx - eye[0]; ey = by_ - eye[1]; ez = bz - half - eye[2]; const db = ex * F[0] + ey * F[1] + ez * F[2], x1 = w / 2 + (ex * R[0] + ey * R[1] + ez * R[2]) / db * f, y1 = h / 2 - (ex * U[0] + ey * U[1] + ez * U[2]) / db * f; if (da < 1 || db < 1) continue;
      if (Math.max(x0, x1) < -9 || Math.max(y0, y1) < -9 || Math.min(x0, x1) > w + 9 || Math.min(y0, y1) > h + 9) continue;
      let r, g, b; if (by === 6 || by === 0 || !ft) { const c = palette[by === 6 ? v[i + 9] & 15 : ft]; r = c[0] * 255; g = c[1] * 255; b = c[2] * 255; } else { const t = Math.max(0, Math.min(1, (v[i + col] - span[0]) / (span[1] - span[0] || 1))) * 5, n = Math.min(4, Math.floor(t)), p = RAMP[n], q = RAMP[n + 1]; r = p[0] + (q[0] - p[0]) * (t - n); g = p[1] + (q[1] - p[1]) * (t - n); b = p[2] + (q[2] - p[2]) * (t - n); }
      const flat = Math.hypot(lx, ly) || 1, light = (0.72 + 0.28 * Math.abs((-ly * LIGHT[0] + lx * LIGHT[1]) / flat)) * (k < top ? dark : 1), rim = light * 0.55, full = 0xff000000 | b * light << 16 | g * light << 8 | r * light, edge = 0xff000000 | b * rim << 16 | g * rim << 8 | r * rim;
      const wide = ft ? (v[i + 4] * steep + v[i + 5] * (1 - steep)) * f / ((da + db) / 2) : 1, sx = x1 - x0, sy = y1 - y0, flatter = Math.abs(sx) >= Math.abs(sy), n = Math.max(1, Math.ceil(flatter ? Math.abs(sx) : Math.abs(sy))); if (n > 20000) continue; const long = Math.hypot(sx, sy) || 1, thick = Math.min(400, Math.max(1, wide * long / Math.max(Math.abs(sx), Math.abs(sy), 1e-6) )), t0 = long < 1 ? Math.min(thick, wide + 1) : thick, za = 1 / da, zb = 1 / db, rough = t0 < 3;
      for (let s = 0; s <= n; s++) { const t = s / n, x = x0 + sx * t, y = y0 + sy * t, z = za + (zb - za) * t; let c = Math.round((flatter ? y : x) - t0 / 2), m = Math.max(1, Math.round(t0)); const o = Math.floor(flatter ? x : y); if (o < 0 || o >= (flatter ? w : h)) continue; for (let e = 0; e < m; e++, c++) { if (c < 0 || c >= (flatter ? h : w)) continue; const at = flatter ? c * w + o : o * w + c; if (z > depth[at]) { depth[at] = z; px[at] = !rough && (e === 0 || e === m - 1) ? edge : full; } } }
    }
  }
}
function mix(a, b, t) { const s = 1 - t; return 0xff000000 | (a >> 16 & 255) * s + (b >> 16 & 255) * t << 16 | (a >> 8 & 255) * s + (b >> 8 & 255) * t << 8 | (a & 255) * s + (b & 255) * t; }
