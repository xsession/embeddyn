// embeddyn Lab: the geometry of the Laser workspace (laser.js). A shape is as in mechatronics/laser/shapes.py: paths of nodes [x, y, inx, iny, outx, outy],
// and a matrix [a, b, c, d, e, f] that brings them onto the sheet. Lengths are mm, y grows upwards.
export const ONE = [1, 0, 0, 1, 0, 0];
export const times = (p, q) => [p[0] * q[0] + p[2] * q[1], p[1] * q[0] + p[3] * q[1], p[0] * q[2] + p[2] * q[3], p[1] * q[2] + p[3] * q[3], p[0] * q[4] + p[2] * q[5] + p[4], p[1] * q[4] + p[3] * q[5] + p[5]];
export const at = (m, x, y) => [m[0] * x + m[2] * y + m[4], m[1] * x + m[3] * y + m[5]];
export function inverse(m) { const k = m[0] * m[3] - m[1] * m[2] || 1e-12; return [m[3] / k, -m[1] / k, -m[2] / k, m[0] / k, (m[2] * m[5] - m[3] * m[4]) / k, (m[1] * m[4] - m[0] * m[5]) / k]; }
export const shift = (x, y) => [1, 0, 0, 1, x, y];
export const around = (m, x, y) => times(shift(x, y), times(m, shift(-x, -y)));
export const turn = (a, x = 0, y = 0) => around([Math.cos(a), Math.sin(a), -Math.sin(a), Math.cos(a), 0, 0], x, y);
export const scale = (kx, ky, x = 0, y = 0) => around([kx, 0, 0, ky, 0, 0], x, y);

const node = (x, y, ix = x, iy = y, ox = x, oy = y) => [x, y, ix, iy, ox, oy];
export const line = (points, closed = false) => ({ closed, nodes: points.map(([x, y]) => node(x, y)) });
const K = 0.5522847498307936;
/** A rectangle around 0, 0. */
export function rectangle(w, h, r = 0, inward = false) {
  const x = -w / 2, y = -h / 2; r = Math.max(0, Math.min(r, w / 2, h / 2));
  if (!r) return line([[x, y], [x + w, y], [x + w, y + h], [x, y + h]], true);
  const nodes = [], k = K * r;
  for (const [cx, cy, ux, uy] of [[x + w, y, 1, 0], [x + w, y + h, 0, 1], [x, y + h, -1, 0], [x, y, 0, -1]]) {
    const vx = -uy, vy = ux, ax = cx - ux * r, ay = cy - uy * r, bx = cx + vx * r, by = cy + vy * r, [p, q] = inward ? [[vx, vy], [ux, uy]] : [[ux, uy], [vx, vy]];
    nodes.push(node(ax, ay, ax, ay, ax + p[0] * k, ay + p[1] * k), node(bx, by, bx - q[0] * k, by - q[1] * k));
  }
  return { closed: true, nodes };
}
export function ellipse(w, h) {
  const a = w / 2, b = h / 2, p = a * K, q = b * K;
  return { closed: true, nodes: [node(a, 0, a, -q, a, q), node(0, b, p, b, -p, b), node(-a, 0, -a, q, -a, -q), node(0, -b, -p, -b, p, -b)] };
}
export function polygon(sides, w, h, inner = 0) {
  const count = inner ? sides * 2 : sides;
  return line(Array.from({ length: count }, (_, n) => { const r = inner && n % 2 ? inner : 1, a = Math.PI / 2 + 2 * Math.PI * n / count; return [r * w / 2 * Math.cos(a), r * h / 2 * Math.sin(a)]; }), true);
}
/** What a ready shape is made of again after one of its measures has changed. */
export const MADE = {
  rectangle: (f) => [rectangle(f.w, f.h, f.r || 0, !!f.inward)],
  ellipse: (f) => [ellipse(f.w, f.h)],
  polygon: (f) => [polygon(Math.max(3, Math.min(200, Math.round(f.sides) || 6)), f.w, f.h, f.inner || 0)],
  slot: (f) => [rectangle(f.w, f.h, Math.min(f.w, f.h) / 2)],
};

const flats = new WeakMap(), drawn = new WeakMap();
/** The path as points, in its own frame: [[x, y], …]. */
export function flat(path) {
  let out = flats.get(path); if (out) return out;
  const n = path.nodes; out = n.length ? [[n[0][0], n[0][1]]] : [];
  for (let i = 0; i < n.length - (path.closed ? 0 : 1); i++) {
    const a = n[i], b = n[(i + 1) % n.length], [x0, y0, , , x1, y1] = a, [x3, y3, x2, y2] = b;
    const bend = Math.max(Math.hypot(x0 - 2 * x1 + x2, y0 - 2 * y1 + y2), Math.hypot(x1 - 2 * x2 + x3, y1 - 2 * y2 + y3)), straight = x0 === x1 && y0 === y1 && x2 === x3 && y2 === y3;
    const count = straight ? 1 : Math.max(2, Math.min(64, Math.ceil(Math.sqrt(bend * 15))));
    for (let k = 1; k <= count; k++) { const t = k / count, u = 1 - t, p = u * u * u, q = 3 * u * u * t, r = 3 * u * t * t, s = t * t * t; out.push([p * x0 + q * x1 + r * x2 + s * x3, p * y0 + q * y1 + r * y2 + s * y3]); }
  }
  flats.set(path, out); return out;
}
export const corners = (s) => { const { w, h } = s.picture; return [[0, 0], [w, 0], [w, h], [0, h]]; };
/** The shape's points on the sheet, a list for each path. */
export const lines = (s) => (s.picture ? [[...corners(s), [0, 0]]] : s.paths.map(flat)).map((row) => row.map(([x, y]) => at(s.m, x, y)));
export function box(shapes) {
  let a = Infinity, b = Infinity, c = -Infinity, d = -Infinity;
  for (const s of shapes) for (const row of (s.picture ? [corners(s)] : s.paths.map(flat))) for (const p of row) {
    const x = s.m[0] * p[0] + s.m[2] * p[1] + s.m[4], y = s.m[1] * p[0] + s.m[3] * p[1] + s.m[5];
    if (x < a) a = x; if (x > c) c = x; if (y < b) b = y; if (y > d) d = y;
  }
  return a > c ? null : { x: a, y: b, w: c - a, h: d - b };
}
const inner = new WeakMap();
/** What a layer that fills can fill of it: its closed lines. */
export function filled(s) {
  if (s.picture || s.paths.every((p) => p.closed)) return outline(s);
  const held = inner.get(s), some = held && held.paths === s.paths && held.m === s.m ? held.some : { m: s.m, paths: s.paths.filter((p) => p.closed) };
  inner.set(s, { paths: s.paths, m: s.m, some }); return outline(some);
}
/** The shape as a Path2D on the sheet. */
export function outline(s) {
  const held = drawn.get(s); if (held && held.paths === s.paths && held.m === s.m) return held.path;
  const path = new Path2D();
  if (s.picture) corners(s).forEach(([x, y], i) => { const p = at(s.m, x, y); if (i) path.lineTo(...p); else path.moveTo(...p); }), path.closePath();
  else for (const p of s.paths) {
    if (!p.nodes.length) continue;
    path.moveTo(...at(s.m, p.nodes[0][0], p.nodes[0][1]));
    for (let i = 0; i < p.nodes.length - (p.closed ? 0 : 1); i++) {
      const a = p.nodes[i], b = p.nodes[(i + 1) % p.nodes.length];
      if (a[4] === a[0] && a[5] === a[1] && b[2] === b[0] && b[3] === b[1]) path.lineTo(...at(s.m, b[0], b[1]));
      else path.bezierCurveTo(...at(s.m, a[4], a[5]), ...at(s.m, b[2], b[3]), ...at(s.m, b[0], b[1]));
    }
    if (p.closed) path.closePath();
  }
  drawn.set(s, { paths: s.paths, m: s.m, path }); return path;
}
/** The nearest place of a shape to a point: {far, path, piece, t, x, y}. */
export function nearest(s, x, y) {
  let best = { far: Infinity };
  s.paths.forEach((p, k) => p.nodes.forEach((a, i) => {
    if (i === p.nodes.length - 1 && !p.closed) return;
    const b = p.nodes[(i + 1) % p.nodes.length], q = [[a[0], a[1]], [a[4], a[5]], [b[2], b[3]], [b[0], b[1]]].map((v) => at(s.m, ...v));
    for (let n = 0; n <= 24; n++) { const t = n / 24, [px, py] = bezier(q, t), far = Math.hypot(px - x, py - y); if (far < best.far) best = { far, path: k, piece: i, t, x: px, y: py, q }; }
  }));
  if (best.q) for (let d = 1 / 48; d > 1e-5; d /= 2) for (const t of [best.t - d, best.t + d]) if (t >= 0 && t <= 1) { const [px, py] = bezier(best.q, t), far = Math.hypot(px - x, py - y); if (far < best.far) best = { ...best, far, t, x: px, y: py }; }
  return best;
}
const bezier = (q, t) => { const u = 1 - t, w = [u * u * u, 3 * u * u * t, 3 * u * t * t, t * t * t]; return [0, 1].map((k) => w.reduce((sum, v, i) => sum + v * q[i][k], 0)); };
/** A path with one node more, its form as it was. */
export function divided(path, piece, t) {
  const n = path.nodes.map((q) => [...q]), a = n[piece], b = n[(piece + 1) % n.length], mix = (p, q) => [p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t];
  const p0 = [a[0], a[1]], p1 = [a[4], a[5]], p2 = [b[2], b[3]], p3 = [b[0], b[1]];
  if (p0[0] === p1[0] && p0[1] === p1[1] && p2[0] === p3[0] && p2[1] === p3[1]) { n.splice(piece + 1, 0, node(...mix(p0, p3))); return { ...path, nodes: n }; }
  const q0 = mix(p0, p1), q1 = mix(p1, p2), q2 = mix(p2, p3), r0 = mix(q0, q1), r1 = mix(q1, q2), m = mix(r0, r1);
  a[4] = q0[0]; a[5] = q0[1]; b[2] = q2[0]; b[3] = q2[1];
  n.splice(piece + 1, 0, [...m, ...r0, ...r1]); return { ...path, nodes: n };
}
export function reversed(path) { return { ...path, nodes: path.nodes.slice().reverse().map(([x, y, a, b, c, d]) => [x, y, c, d, a, b]) }; }
/** A drawn line with few nodes: Ramer, Douglas and Peucker, then a smooth curve through what is left. */
export function drawnLine(points, off, closed) {
  const keep = new Set([0, points.length - 1]), todo = [[0, points.length - 1]];
  while (todo.length) { const [i, j] = todo.pop(); let worst = 0, k = -1; const [x0, y0] = points[i], [x1, y1] = points[j], d = Math.hypot(x1 - x0, y1 - y0);
    for (let n = i + 1; n < j; n++) { const [x, y] = points[n], far = d ? Math.abs((x1 - x0) * (y0 - y) - (x0 - x) * (y1 - y0)) / d : Math.hypot(x - x0, y - y0); if (far > worst) { worst = far; k = n; } }
    if (worst > off) { keep.add(k); todo.push([i, k], [k, j]); } }
  const p = [...keep].sort((a, b) => a - b).map((i) => points[i]); if (closed) p.pop();
  return { closed, nodes: p.map(([x, y], i) => {
    const a = p[i - 1] || (closed ? p[p.length - 1] : p[i]), b = p[i + 1] || (closed ? p[0] : p[i]), tx = b[0] - a[0], ty = b[1] - a[1], far = Math.hypot(tx, ty) || 1, u = Math.hypot(x - a[0], y - a[1]) / 3 / far, v = Math.hypot(b[0] - x, b[1] - y) / 3 / far;
    return [x, y, x - tx * u, y - ty * u, x + tx * v, y + ty * v]; }) };
}
/** Open lines whose ends meet become one. Gives the new shapes' paths, on the sheet. */
export function joined(shapes, reach = 0.5) {
  const open = [], closed = [];
  for (const s of shapes) for (const p of s.paths) { const q = { closed: p.closed, nodes: p.nodes.map((n) => [...at(s.m, n[0], n[1]), ...at(s.m, n[2], n[3]), ...at(s.m, n[4], n[5])]) }; (p.closed ? closed : open).push(q); }
  const far = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1]);
  for (let again = true; again;) { again = false; let best = [reach, null];
    for (let i = 0; i < open.length; i++) for (let j = i + 1; j < open.length; j++) for (const fi of [0, 1]) for (const fj of [0, 1]) {
      const a = open[i].nodes, b = open[j].nodes, d = far(fi ? a[0] : a[a.length - 1], fj ? b[b.length - 1] : b[0]); if (d <= best[0]) best = [d, [i, j, fi, fj]]; }
    if (best[1]) { const [i, j, fi, fj] = best[1], a = (fi ? reversed(open[i]) : open[i]).nodes, b = (fj ? reversed(open[j]) : open[j]).nodes, end = a[a.length - 1];
      end[4] = b[0][4]; end[5] = b[0][5]; open.splice(j, 1); open[i] = { closed: false, nodes: [...a, ...b.slice(1)] }; again = true; } }
  for (const p of open) { const a = p.nodes[0], b = p.nodes[p.nodes.length - 1]; if (p.nodes.length > 2 && far(a, b) <= reach) { a[2] = b[2]; a[3] = b[3]; p.nodes.pop(); p.closed = true; } }
  return [...closed, ...open];
}
/** Units of shapes put together into parts: what lies inside a closed line of a larger one belongs to it, as an engraving to its tag. */
export function parts(units) {
  const made = [], rows = units.map((unit) => ({ unit, b: box(unit), points: unit.flatMap(lines).flat() })).filter((r) => r.b).sort((a, b) => b.b.w * b.b.h - a.b.w * a.b.h);
  const within = (ring, [x, y]) => { let odd = false; for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) { const [a, b] = ring[i], [c, d] = ring[j]; if (b > y !== d > y && x < (c - a) * (y - b) / (d - b) + a) odd = !odd; } return odd; };
  for (const r of rows) {
    const few = r.points.filter((_, k) => k % Math.ceil(r.points.length / 40) === 0);
    const home = made.find((m) => r.b.x >= m.b.x && r.b.y >= m.b.y && r.b.x + r.b.w <= m.b.x + m.b.w && r.b.y + r.b.h <= m.b.y + m.b.h && m.rings.some((ring) => few.every((p) => within(ring, p))));
    if (home) home.unit.push(...r.unit); else made.push({ unit: [...r.unit], b: r.b, rings: r.unit.flatMap((s) => (s.picture ? [] : lines(s).filter((_, k) => s.paths[k].closed))) });
  }
  return made.map((m) => m.unit);
}
