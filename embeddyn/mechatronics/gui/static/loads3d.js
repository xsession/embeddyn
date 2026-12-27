// Toothed wheels, ropes, belts and springs of a mechanism in the 3-D views (couplings.py), and the forces and torques in it: an arrow
// for every force, a bent one for every torque, with their values, and a table with the greatest there have been.
import { direction, moved } from './bodymodel.js';
import { apply, chain, cross, CYL, dot, lathe, mul, normalize, rgb, S, sub, T, tube } from './render3d.js';

// -- teeth -------------------------------------------------------------------------------------------------------------------------
const PRESS = (20 * Math.PI) / 180, inv = (a) => Math.tan(a) - a;
/** The outline of a gear, [[x, z]] in mm: involute flanks of 20 degrees; `over` and `under`: how far the teeth go beyond the pitch circle. */
function outline(teeth, module, over, under, first) {
  const r = (module * teeth) / 2, base = r * Math.cos(PRESS), out = [], low = Math.max(r - under * module, 0.2 * r), steps = [low, Math.max(low, base), r, r + 0.5 * over * module, r + over * module];
  const half = (at) => Math.max(0.02 / teeth, Math.PI / (2 * teeth) + inv(PRESS) - inv(Math.acos(Math.min(1, base / Math.max(at, base)))));
  for (let k = 0; k < teeth; k++) {
    const mid = first + (2 * Math.PI * k) / teeth, put = (at, side) => out.push([at * Math.cos(mid + side * half(at)), at * Math.sin(mid + side * half(at))]);
    steps.forEach((at) => put(at, -1)); [...steps].reverse().forEach((at) => put(at, 1));
  }
  return out;
}
/** Two closed outlines of as many points, one inside the other, as a plate of this height. */
function plate(outer, inner, tall) {
  const n = outer.length, h = tall / 2, v = [...outer.map(([x, z]) => [x, -h, z]), ...outer.map(([x, z]) => [x, h, z]), ...inner.map(([x, z]) => [x, -h, z]), ...inner.map(([x, z]) => [x, h, z])], f = [];
  for (let i = 0; i < n; i++) {
    const j = (i + 1) % n;
    f.push([i, n + i, n + j, j], [2 * n + i, 2 * n + j, 3 * n + j, 3 * n + i], [i, j, 2 * n + j, 2 * n + i], [n + i, 3 * n + i, 3 * n + j, n + j]);
  }
  return { v, f };
}
const round = (points, r) => points.map(([x, z]) => { const l = Math.hypot(x, z); return [(x * r) / l, (z * r) / l]; });
/** A toothed wheel (its axle along y), a ring with teeth inside, or a rack (along x, its teeth up): in millimetres. */
export function toothed(s) {
  const m = s.module, wide = s.dims[1];
  if (s.shape === 'rack') {
    const pitch = Math.PI * m, half = s.dims[2] / 2, slope = Math.tan(PRESS) * m, left = -s.dims[0] / 2, shift = (((s.phase || 0) - left) % pitch + pitch) % pitch, top = [], end = -left;
    for (let x = left + shift - pitch; x < end + pitch; x += pitch) top.push([x - pitch / 4 - 1.25 * slope, -1.25 * m], [x - pitch / 4 + slope, m], [x + pitch / 4 - slope, m], [x + pitch / 4 + 1.25 * slope, -1.25 * m]);
    const line = [[left, -1.25 * m], ...top.filter(([x]) => x > left && x < end), [end, -1.25 * m]], n = line.length, v = [], f = [];
    for (const z of [-half, half]) for (const y of [null, -2 * m]) line.forEach(([x, t]) => v.push([x, y ?? t, z]));
    for (let i = 0; i + 1 < n; i++) f.push([i, i + 1, n + i + 1, n + i].reverse(), [2 * n + i, 2 * n + i + 1, 3 * n + i + 1, 3 * n + i], [i, i + 1, 2 * n + i + 1, 2 * n + i], [n + i, 3 * n + i, 3 * n + i + 1, n + i + 1]);
    f.push([0, 2 * n, 3 * n, n], [n - 1, 2 * n - 1, 4 * n - 1, 3 * n - 1]);
    return { v, f: f.map((q) => (outward(v, q) ? q : [...q].reverse())) };
  }
  const first = ((s.phase || 0) * Math.PI) / 180, r = (m * s.teeth) / 2;
  if (s.inside) { const gaps = outline(s.teeth, m, 1.25, 1, first + Math.PI / s.teeth); return plate(round(gaps, r + 4 * m), gaps, wide); }
  const teeth = outline(s.teeth, m, 1, 1.25, first);
  return plate(teeth, round(teeth, Math.max(0.15 * r, 0.3)), wide);
}
/** A flat face of a rack looks away from its inside, a point well below the teeth. */
function outward(v, q) {
  const n = cross(sub(v[q[1]], v[q[0]]), sub(v[q[2]], v[q[0]])), mid = [0, 1, 2].map((k) => q.reduce((a, i) => a + v[i][k], 0) / q.length), low = Math.min(...q.map((i) => v[i][1]));
  return dot(n, sub(mid, [mid[0], low - 1e-3 + (n[1] < 0 && Math.abs(n[1]) > Math.hypot(n[0], n[2]) ? 2e-3 : 0), Math.abs(n[2]) > Math.hypot(n[0], n[1]) ? 0 : mid[2]])) >= 0 || (Math.abs(n[0]) > Math.hypot(n[1], n[2]) && q.length === 4 && n[0] * mid[0] > 0);
}

// -- arrows ------------------------------------------------------------------------------------------------------------------------
const TIP = lathe([[0, 0], [0.5, 0], [0.5, 0], [0, 1]], 18);
const BENT = tube(Array.from({ length: 33 }, (_, k) => { const a = (k / 32) * 1.45 * Math.PI; return [Math.cos(a), 0, -Math.sin(a)]; }), 0.045, 8);     // about +y
const COIL = tube(Array.from({ length: 161 }, (_, k) => { const a = (k / 160) * 16 * Math.PI; return [Math.cos(a) / 2, k / 160 - 0.5, Math.sin(a) / 2]; }), 0.07, 6);
/** The matrix that puts y along `way`, at `at`. */
function upright(way, at) {
  const y = normalize(way), x = normalize(cross(Math.abs(y[1]) < 0.9 ? [0, 1, 0] : [1, 0, 0], y)), z = cross(x, y);
  return [...x, 0, ...y, 0, ...z, 0, ...at, 1];
}
const between = (a, b, thick, more) => { const d = sub(b, a), l = Math.hypot(...d); return l < 1e-7 ? [] : [{ mesh: CYL, m: chain(upright(d, a.map((v, k) => (v + b[k]) / 2)), S(thick, l, thick)), ...more }]; };
function arrow(at, way, long, thick, color) {
  const d = normalize(way), head = Math.min(0.4 * long, 3.4 * thick), neck = at.map((v, k) => v + d[k] * (long - head));
  return [...between(at, neck, thick, { color, emissive: true }), { mesh: TIP, m: chain(upright(d, neck), S(2.4 * thick, head, 2.4 * thick)), color, emissive: true }];
}
function turning(at, axis, wide, color) {
  const m = upright(axis, at), a = 1.45 * Math.PI, end = [Math.cos(a), 0, -Math.sin(a)], way = [-Math.sin(a), 0, -Math.cos(a)];
  return [{ mesh: BENT, m: mul(m, S(wide, wide, wide)), color, emissive: true }, { mesh: TIP, m: chain(m, S(wide, wide, wide), upright(way, end), S(0.24, 0.34, 0.24)), color, emissive: true }];
}

const FORCE = [38, 110, 220], TORQUE = [150, 66, 190], GOOD = [40, 160, 80], NEAR = [240, 150, 20], OVER = [214, 40, 36];
const share = (much, rated, plain) => (!rated ? plain : much > rated ? OVER : much > 0.7 * rated ? NEAR : GOOD);
const css = (c) => `rgba(${c.join(',')},.9)`;
/** A number with its unit: 1.24 kN, 86 N, 3.1 mN·m. */
export function amount(v, unit) {
  const much = Math.abs(v), [k, more] = much >= 1e6 ? [1e-6, 'M'] : much >= 1e3 ? [1e-3, 'k'] : much >= 0.1 || much < 1e-6 ? [1, ''] : [1e3, 'm'], n = v * k;
  return `${much < 1e-6 ? '0' : Math.abs(n) >= 100 ? n.toFixed(0) : Math.abs(n) >= 10 ? n.toFixed(1) : n.toFixed(2)} ${more}${unit}`;
}

/** What there is to show: [{name, what, keys, unit, rated}], the pins `keys` make its size. */
export function gauges(solved) {
  const out = [];
  for (const q of solved.loads || []) out.push({ name: q.name, what: 'force', keys: ['fx', 'fy', 'fz'].map((k) => `${q.name}_${k}`), unit: 'N', rated: q.rated_force }, { name: q.name, what: 'torque', keys: ['tx', 'ty', 'tz'].map((k) => `${q.name}_${k}`), unit: 'N·m', rated: q.rated_torque });
  for (const q of [...(solved.tooth_forces || []), ...(solved.lines || []).filter((l) => l.kind !== 'belt')]) out.push({ name: q.name, what: { mesh: 'teeth', rack: 'teeth', worm: 'teeth', belt: 'belt', screw: 'thread', rope: 'pull', rod: 'pull', spring: 'pull' }[q.kind], keys: [`${q.name}_force`], unit: 'N', rated: q.rated });
  return out;
}

const seen = new WeakMap();                                         // first column -> {n, most}: only what is new is looked through
/** The greatest there has been up to row `to` of these columns. */
export function greatest(columns, to) {
  if (!columns.length || columns.some((c) => !c)) return null;
  let e = seen.get(columns[0]);
  if (!e || e.n > to + 1) seen.set(columns[0], e = { n: 0, most: 0 });
  for (; e.n <= to; e.n++) e.most = Math.max(e.most, Math.hypot(...columns.map((c) => c[e.n] || 0)));
  return e.most;
}

/** Ropes, belts, rods and springs, and with `shown` the arrows. `now`: where the links stand; `read(pin)`: its value or null; `most(keys)`: the
 *  greatest of a pin so far, for the length of the arrows; `size`: of the whole, in metres. */
export function loadBodies(solved, now, base, read, most, size, shown = true) {
  const out = [], labels = [], thick = Math.max(0.0008, 0.0055 * size), at = (e) => apply(base, moved(now[e.rides] || now[''], e.at).map((v) => v / 1000)), way = (e, d) => { const p = direction(now[e.rides] || now[''], d); return sub(apply(base, p), apply(base, [0, 0, 0])); };
  for (const line of solved.lines || []) {
    const spots = line.path.map(at), force = read(`${line.name}_force`), much = Math.abs(force || 0), color = shown && line.rated && force !== null ? share(much, line.rated, FORCE) : null;
    if (line.kind === 'belt') { out.push(...belt(line, spots, way(line.path[0], line.axle), color || [44, 46, 50])); continue; }
    if (line.kind === 'spring') {
      const d = sub(spots.at(-1), spots[0]), l = Math.hypot(...d) || 1e-6, wide = Math.min(0.22 * l, 0.035 * size + 0.004);
      out.push({ mesh: COIL, m: chain(upright(d, spots[0].map((v, k) => (v + spots.at(-1)[k]) / 2)), S(wide, l, wide)), color: color || [176, 182, 190], mat: 'metal' });
    } else {
      const slack = line.kind === 'rope' && force !== null && much < 1e-6 && (read(`${line.name}_length`) ?? 1e9) < (read(`${line.name}_long`) ?? line.long) - 0.5;
      const all = slack ? spots.flatMap((p, k) => (k ? Array.from({ length: 10 }, (_, i) => { const t = (i + 1) / 10, a = spots[k - 1]; return p.map((v, q) => a[q] + (v - a[q]) * t - (q === 1 ? 0.12 * Math.hypot(...sub(p, a)) * 4 * t * (1 - t) : 0)); }) : [p])) : spots;
      for (let k = 1; k < all.length; k++) out.push(...between(all[k - 1], all[k], line.kind === 'rod' ? 1.8 * thick : 0.7 * thick, { color: color || (line.kind === 'rod' ? [150, 156, 164] : [92, 74, 52]) }));
    }
    if (shown && force !== null) labels.push({ apart: true, text: `${line.name} ${amount(force, 'N')}`, p: spots[0].map((v, k) => (v + spots.at(-1)[k]) / 2), color: css(share(much, line.rated, FORCE)) });
  }
  if (!shown) return { bodies: out, labels };
  const long = (much, peak) => (0.07 + 0.2 * Math.sqrt(Math.min(1, much / (peak || 1)))) * size, all = gauges(solved), peaks = { 'N': 0, 'N·m': 0 };
  for (const g of all) peaks[g.unit] = Math.max(peaks[g.unit], most(g.keys) || 0);
  for (const q of solved.loads || []) {
    const [force, torque] = [['fx', 'fy', 'fz'], ['tx', 'ty', 'tz']].map((keys) => keys.map((k) => read(`${q.name}_${k}`)));
    if (force.includes(null)) continue;
    const f = Math.hypot(...force), t = Math.hypot(...torque), spot = at(q), room = (v) => sub(apply(base, v), apply(base, [0, 0, 0]));
    const [a, b] = [share(f, q.rated_force, FORCE), share(t, q.rated_torque, TORQUE)], says = [];
    if (f > 1e-3 * peaks.N && f > 1e-6) { const l = long(f, peaks.N); out.push(...arrow(spot, room(force), l, thick, a)); says.push(amount(f, 'N')); }
    if (t > 1e-3 * peaks['N·m'] && t > 1e-6) { out.push(...turning(spot, room(torque), 0.35 * long(t, peaks['N·m']), b)); says.push(amount(t, 'N·m')); }
    if (says.length) labels.push({ apart: true, text: `${q.name} ${says.join(' · ')}`, p: spot.map((v, k) => v + (k === 1 ? 0.045 * size : 0)), color: css(a === OVER || b === OVER ? OVER : a === NEAR || b === NEAR ? NEAR : [20, 26, 34]) });
  }
  for (const q of solved.tooth_forces || []) {
    const force = read(`${q.name}_force`);
    if (force === null || Math.abs(force) < 1e-3 * peaks.N || Math.abs(force) < 1e-6) continue;
    const spot = at(q), much = Math.abs(force), color = share(much, q.rated, [230, 120, 30]), l = 0.6 * long(much, peaks.N), d = way(q, q.way).map((v) => v * Math.sign(force));
    out.push(...arrow(spot, d, l, 0.8 * thick, color));
    labels.push({ apart: true, text: `${q.name} ${amount(much, 'N')}`, p: spot.map((v, k) => v + normalize(d)[k] * l), color: css(color) });
  }
  return { bodies: out, labels };
}
/** A belt round two pulleys: two straight sides and a bow at each end. */
function belt(line, [a, b], axle, color) {
  const n = normalize(axle), along = normalize(sub(b, a)), side = cross(n, along), far = Math.hypot(...sub(b, a)), [r, q] = line.across.map((v) => v / 2000), turn = Math.asin(Math.max(-1, Math.min(1, (line.crossed ? r + q : r - q) / far)));
  const on = (p, rad, t) => p.map((v, k) => v + rad * (Math.cos(t) * along[k] + Math.sin(t) * side[k])), out = [], from = Math.PI / 2 - turn, way = line.crossed ? -1 : 1, list = [];
  for (let k = 0; k <= 12; k++) list.push(on(a, r, from + (k / 12) * (2 * Math.PI - 2 * from)));                                              // round the back of the first
  const start = way * -from, bow = 2 * from;                                                                                                      // and round the front of the second
  for (let k = 0; k <= 12; k++) list.push(on(b, q, start + way * (k / 12) * (line.crossed ? 2 * Math.PI - bow : bow) * (line.crossed ? 1 : 1)));
  for (let k = 0; k < list.length; k++) out.push(...between(list[k], list[(k + 1) % list.length], Math.max(0.0012, 0.1 * Math.min(r, q)), { color }));
  return out;
}

// -- the table -----------------------------------------------------------------------------------------------------------------------
/** Fills `box` with every force and torque: now, the greatest so far, and how much of what it stands that is. */
export function loadTable(box, rows) {
  const key = rows.map((r) => `${r.name}|${r.what}`).join();
  if (box.dataset.key !== key) {
    box.dataset.key = key;
    const cell = (tag, text = '') => Object.assign(document.createElement(tag), { textContent: text }), row = (...cells) => { const tr = document.createElement('tr'); tr.append(...cells); return tr; };
    const table = document.createElement('table'), body = document.createElement('tbody'), head = document.createElement('thead');
    head.append(row(...['Where', '', 'Now', 'Greatest', 'Rated'].map((t) => cell('th', t))));
    for (const r of rows) { const bar = cell('td'); bar.append(document.createElement('i'), document.createElement('span')); body.append(row(cell('th', r.name), cell('td', r.what), cell('td'), bar, cell('td', r.rated ? amount(r.rated, r.unit) : '–'))); }
    table.append(head, body); box.replaceChildren(table);
  }
  const lines = box.querySelectorAll('tbody tr'), top = {};
  for (const r of rows) top[r.unit] = Math.max(top[r.unit] || 0, r.most || 0);
  rows.forEach((r, k) => {
    const [, , now, most] = lines[k].children, part = r.rated ? r.most / r.rated : r.most / (top[r.unit] || 1);
    const set = (node, text) => { if (node.textContent !== text) node.textContent = text; };
    set(now, r.now === null ? '–' : amount(r.now, r.unit)); set(most.lastChild, r.most === null ? '–' : amount(r.most, r.unit));
    most.firstChild.style.width = `${Math.round(100 * Math.min(1, part || 0))}%`; most.firstChild.style.background = `rgb(${share(r.most || 0, r.rated, r.unit === 'N' ? FORCE : TORQUE)})`;
    lines[k].classList.toggle('over', Boolean(r.rated && r.most > r.rated));
  });
}
