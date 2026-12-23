// embeddyn Lab: the field of an antenna study in 3-D: the design's bodies with the electric or magnetic field in the board, on a cut plane, as a
// surface of equal strength, or what is radiated as a lobe. Values are effective ones for the study's power; with a phase the field can be run.
import { I, cameraFor, orbit, paint, rod } from './render3d.js';
import { status } from './gl3d.js';
import { eng, num } from './rfplot.js';

const STEPS = 24;                                                     // pictures of one period
const world = ([x, y, z]) => [x, z, -y];                              // the design's z points up
const numbers = ({ d, k }) => { const bin = atob(d), b = new Uint8Array(bin.length); for (let i = 0; i < bin.length; i++) b[i] = bin.charCodeAt(i); return { v: new Int16Array(b.buffer), k }; };
// dark violet to yellow for a strength; blue, white, red for a value with a sign
const STRENGTH = [[24, 15, 61], [84, 15, 109], [149, 27, 105], [207, 60, 77], [243, 112, 40], [251, 170, 32], [250, 238, 120]];
const SIGNED = [[24, 74, 160], [92, 146, 210], [185, 208, 232], [240, 240, 238], [240, 196, 180], [214, 112, 90], [160, 24, 36]];
const shade = (table, t) => { const x = Math.max(0, Math.min(1, t)) * (table.length - 1), i = Math.min(table.length - 2, Math.floor(x)), f = x - i; return table[i].map((c, k) => c + (table[i + 1][k] - c) * f); };
const css = (table) => `linear-gradient(90deg, ${table.map((c) => `rgb(${c.join(',')})`).join(', ')})`;

function meshOf(vertices, triangles) {
  const data = new Float32Array(triangles.length * 27), index = Uint32Array.from({ length: triangles.length * 3 }, (_, i) => i), low = [1e9, 1e9, 1e9], high = [-1e9, -1e9, -1e9];
  triangles.forEach((t, i) => {
    const [a, b, c] = t.map((k) => world(vertices[k])), u = b.map((x, k) => x - a[k]), w = c.map((x, k) => x - a[k]);
    const n = [u[1] * w[2] - u[2] * w[1], u[2] * w[0] - u[0] * w[2], u[0] * w[1] - u[1] * w[0]], l = Math.hypot(...n) || 1;
    [a, b, c].forEach((p, j) => { data.set(p, i * 27 + j * 9); data.set(n.map((x) => x / l), i * 27 + j * 9 + 6); p.forEach((x, k) => { low[k] = Math.min(low[k], x); high[k] = Math.max(high[k], x); }); });
  });
  return { raw: true, data, index, box: [low, high], v: [], f: [] };
}

/** The edges of a body as rods: a border, or where two faces meet at an angle. */
function edgesOf(vertices, triangles, r, color) {
  const seen = new Map(), out = [], id = (p) => p.map((x) => Math.round(x * 1e8)).join(' ');
  for (const t of triangles) {
    const p = t.map((k) => vertices[k]), u = p[1].map((x, k) => x - p[0][k]), w = p[2].map((x, k) => x - p[0][k]), n = [u[1] * w[2] - u[2] * w[1], u[2] * w[0] - u[0] * w[2], u[0] * w[1] - u[1] * w[0]], l = Math.hypot(...n) || 1;
    for (let i = 0; i < 3; i++) { const a = p[i], b = p[(i + 1) % 3], k = [id(a), id(b)].sort().join('|'); if (seen.has(k)) seen.get(k).n.push(n.map((x) => x / l)); else seen.set(k, { a, b, n: [n.map((x) => x / l)] }); }
  }
  for (const { a, b, n } of seen.values()) if (n.length !== 2 || n[0][0] * n[1][0] + n[0][1] * n[1][1] + n[0][2] * n[1][2] < 0.9) out.push({ ...rod(world(a), world(b), r, color), emissive: true, glow: 0.15 });
  return out;
}

/** The surface where `f` (a value for each cell middle) is `level`, by tetrahedra: a mesh for the renderer, or null. */
export function surfaceAt(f, [nx, ny, nz], low, step, level) {
  const at = (i, j, k) => f[i + nx * (j + ny * k)], data = [], index = [];
  const T = [[0, 5, 1, 6], [0, 1, 2, 6], [0, 2, 3, 6], [0, 3, 7, 6], [0, 7, 4, 6], [0, 4, 5, 6]], C = [[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0], [0, 0, 1], [1, 0, 1], [1, 1, 1], [0, 1, 1]];
  const lo = [1e9, 1e9, 1e9], hi = [-1e9, -1e9, -1e9];
  const put = (a, b, va, vb, slope) => {
    const t = (level - va) / (vb - va), p = world(a.map((x, k) => low[k] + (x + (b[k] - x) * t + 0.5) * step[k]));
    p.forEach((x, k) => { lo[k] = Math.min(lo[k], x); hi[k] = Math.max(hi[k], x); });
    data.push(...p, 0, 0, 0, ...slope);
    return data.length / 9 - 1;
  };
  for (let k = 0; k < nz - 1; k++) for (let j = 0; j < ny - 1; j++) for (let i = 0; i < nx - 1; i++) {
    const v = C.map(([a, b, c]) => at(i + a, j + b, k + c));
    let over = 0; for (const x of v) if (x > level) over++;
    if (!over || over === 8) continue;
    const g = [v[1] + v[2] + v[5] + v[6] - v[0] - v[3] - v[4] - v[7], v[2] + v[3] + v[6] + v[7] - v[0] - v[1] - v[4] - v[5], v[4] + v[5] + v[6] + v[7] - v[0] - v[1] - v[2] - v[3]].map((x) => -x);
    const l = Math.hypot(...g) || 1, slope = world(g.map((x) => x / l)), p = C.map(([a, b, c]) => [i + a, j + b, k + c]);
    for (const t of T) {
      const inn = t.filter((q) => v[q] > level), out = t.filter((q) => v[q] <= level);
      if (!inn.length || !out.length) continue;
      const cut = (a, b) => put(p[a], p[b], v[a], v[b], slope);
      if (inn.length === 2) { const q = [cut(inn[0], out[0]), cut(inn[0], out[1]), cut(inn[1], out[1]), cut(inn[1], out[0])]; index.push(q[0], q[1], q[2], q[0], q[2], q[3]); }
      else { const [one, three] = inn.length === 1 ? [inn[0], out] : [out[0], inn]; index.push(...three.map((q) => cut(one, q))); }
    }
  }
  return index.length ? { raw: true, data: Float32Array.from(data), index: Uint32Array.from(index), box: [lo, hi], v: [], f: [] } : null;
}

const VIEWS = { layer: 'In the board', cut: 'On a cut plane', iso: 'Surface of equal strength', beam: 'What it radiates' };
const kept = { key: '', view: null };

/** The view of one run as an element; the same one again while the run stays. `load` fetches its data. */
export function fieldView(h, key, load) {
  if (kept.key === key && kept.view) return kept.view.e;
  kept.view?.stop();
  kept.key = key; kept.view = build(h, load);
  return kept.view.e;
}
export function stopView() { kept.view?.stop(); }

function build(h, load) {
  const s = { view: 'layer', kind: 'e', part: 'size', f: 0, axis: 1, at: 0.5, range: '40', phase: 0, run: false, arrows: false, clear: true, level: 0.35, timer: 0 };
  const canvas = h('canvas', { class: 'rff-3d', tabindex: 0, 'aria-label': 'The field in 3-D: drag to turn, shift and drag to move, wheel to zoom' });
  const bar = h('div', { class: 'rff-3d-bar' }), scale = h('div', { class: 'rff-3d-scale' }), note = h('p', { class: 'rfd-note', role: 'status' }, 'Reading the field…');
  const e = h('section', { class: 'rfd-plot rff-3d-box' }, h('header', {}, h('b', {}, 'The field in 3-D')), bar, canvas, scale, note);
  let d = null, camera = null, bodies = [], cache = new Map(), last = null, size = 0.1, centre = [0, 0, 0], waiting = 0;
  const later = () => { if (!waiting) waiting = requestAnimationFrame(() => { waiting = 0; draw(); }); };

  // -- values ------------------------------------------------------------------------------------------------------------
  const mapOf = () => d.maps[s.view === 'layer' ? 'layer' : 'space'];
  const tag = () => d.frequencies[s.f];
  const hasPhase = () => s.view === 'layer' || (s.view !== 'beam' && s.kind === 'e' && !!d.maps.space.arrays[`e_re_${tag()}`]);
  const array = (m, name) => { const k = `${m === d.maps.layer ? 'l' : 's'}:${name}`; if (!cache.has(k)) cache.set(k, m.arrays[name] ? numbers(m.arrays[name]) : null); return cache.get(k); };
  /** A value at cell n: the effective one, or with a phase the one at that moment. */
  function reader(m) {
    const re = array(m, `${s.kind}_re_${tag()}`), im = array(m, `${s.kind}_im_${tag()}`), part = { x: 0, y: 1, z: 2 }[s.part];
    if (!re) { const v = array(m, `${s.kind === 'e' ? 'e_v_per_m' : 'h_a_per_m'}_${tag()}`); return (n) => v.v[n] * v.k; }
    const angle = s.phase / STEPS * 2 * Math.PI, c = Math.SQRT2 * Math.cos(angle), q = Math.SQRT2 * Math.sin(angle), moving = s.run || s.still;
    const now = (i) => re.v[i] * re.k * c - im.v[i] * im.k * q, mean = (i) => Math.hypot(re.v[i] * re.k, im.v[i] * im.k);
    if (part !== undefined) return moving ? (n) => now(3 * n + part) : (n) => mean(3 * n + part);
    return moving ? (n) => Math.hypot(now(3 * n), now(3 * n + 1), now(3 * n + 2)) : (n) => Math.hypot(mean(3 * n), mean(3 * n + 1), mean(3 * n + 2));
  }
  const signed = () => s.part !== 'size' && (s.run || s.still) && hasPhase();
  /** The top of the scale: what one cell in 300 exceeds, the same for every phase. */
  function top(m) {
    const k = `top:${s.view === 'layer'}:${s.kind}:${s.part}:${tag()}`;
    if (!cache.has(k)) {
      const was = [s.run, s.still]; s.run = s.still = false;
      const read = reader(m), all = Float32Array.from({ length: m.count[0] * m.count[1] * m.count[2] }, (_, n) => read(n)).sort();
      [s.run, s.still] = was;
      cache.set(k, all[Math.floor(all.length * 0.997)] || 1e-30);
    }
    return cache.get(k) * (s.run || s.still ? Math.SQRT2 : 1);
  }
  const place = (v, t) => (signed() ? 0.5 + 0.5 * v / t : s.range === 'lin' ? Math.abs(v) / t : 1 + 20 * Math.log10(Math.max(Math.abs(v) / t, 1e-9)) / Number(s.range));

  // -- what is drawn ------------------------------------------------------------------------------------------------------
  /** The plane shown: its map, axis, the cell it lies in and where that is. */
  function plane() {
    const m = mapOf(), axis = s.view === 'layer' ? m.count.indexOf(1) : s.axis, n = Math.min(m.count[axis] - 1, Math.floor(s.at * m.count[axis]));
    return { m, axis, n, where: m.low[axis] + (n + 0.5) * m.step[axis], u: (axis + 1) % 3, v: (axis + 2) % 3 };
  }
  const index = (m, p) => p[0] + m.count[0] * (p[1] + m.count[1] * p[2]);
  function sheet() {
    const p = plane(), { m, u, v, axis } = p, read = reader(m), t = top(m), nu = m.count[u], nv = m.count[v], table = signed() ? SIGNED : STRENGTH;
    const c = document.createElement('canvas'); c.width = nu; c.height = nv; c.smooth = true;
    const g = c.getContext('2d'), image = g.createImageData(nu, nv), cell = [0, 0, 0];
    cell[axis] = p.n;
    for (let j = 0; j < nv; j++) for (let i = 0; i < nu; i++) {
      cell[u] = i; cell[v] = j;
      const x = place(read(index(m, cell)), t), color = shade(table, x), o = 4 * (j * nu + i);
      image.data.set([...color, 255], o);
    }
    g.putImageData(image, 0, 0);
    const corner = (a, b) => { const q = [0, 0, 0]; q[axis] = p.where; q[u] = m.low[u] + a * nu * m.step[u]; q[v] = m.low[v] + b * nv * m.step[v]; return world(q); };
    const quad = [corner(0, 0), corner(1, 0), corner(1, 1), corner(0, 1)], back = document.createElement('canvas');
    back.width = nu; back.height = nv; back.smooth = true;                                   // seen from behind: the picture the other way round
    const b = back.getContext('2d'); b.translate(nu, 0); b.scale(-1, 1); b.drawImage(c, 0, 0);
    const under = s.view === 'layer';                                                         // for the painter, which draws far to near
    return [{ quad, texture: c, cells: 10, under }, { quad: [quad[1], quad[0], quad[3], quad[2]], texture: back, cells: 10, under }];
  }
  function arrows() {
    const { m, axis, n, where, u, v } = plane(), re = array(m, `${s.kind}_re_${tag()}`), im = array(m, `${s.kind}_im_${tag()}`), out = [];
    if (!re) return out;
    const a = s.phase / STEPS * 2 * Math.PI, c = Math.SQRT2 * Math.cos(a), q = Math.SQRT2 * Math.sin(a), long = size / 26, cell = [0, 0, 0], t = top(m), every = [u, v].map((k) => Math.max(1, Math.round(m.count[k] * m.step[k] / size * 30) && Math.round(m.count[k] / Math.max(4, m.count[k] * m.step[k] / size * 26))));
    cell[axis] = n;
    for (let j = every[1] >> 1; j < m.count[v]; j += every[1]) for (let i = every[0] >> 1; i < m.count[u]; i += every[0]) {
      cell[u] = i; cell[v] = j;
      const o = 3 * index(m, cell), now = [0, 1, 2].map((k) => re.v[o + k] * re.k * c - im.v[o + k] * im.k * q), l = Math.hypot(...now), x = Math.max(0, Math.min(1, 1 + 20 * Math.log10(l / t + 1e-12) / 40));
      if (x < 0.08) continue;
      const from = [0, 0, 0]; from[axis] = where; from[u] = m.low[u] + (i + 0.5) * m.step[u]; from[v] = m.low[v] + (j + 0.5) * m.step[v];
      const to = from.map((p, k) => p + now[k] / l * long * (0.35 + 0.65 * x)), mid = from.map((p, k) => p + (to[k] - p) * 0.65);
      out.push({ ...rod(world(from), world(to), long * 0.05, '#f4f6f8'), emissive: true, glow: 0.25 }, { ...rod(world(mid), world(to), long * 0.13, '#f4f6f8'), emissive: true, glow: 0.25 });
    }
    return out;
  }
  function lobe() {
    const b = d.beam[tag()]; if (!b) return null;
    const best = Math.max(...b.gain), low = best - 30, data = [], idx = [], reach = size * 0.62;
    const point = (i, j) => { const th = i / (b.theta - 1) * Math.PI, ph = (j % b.phi) / b.phi * 2 * Math.PI, r = Math.max(0, (b.gain[i * b.phi + (j % b.phi)] - low) / 30); return { r, p: world([Math.sin(th) * Math.cos(ph), Math.sin(th) * Math.sin(ph), Math.cos(th)].map((x) => x * r * reach)) }; };
    for (let i = 0; i < b.theta - 1; i++) for (let j = 0; j < b.phi; j++) {
      const q = [point(i, j), point(i + 1, j), point(i + 1, j + 1), point(i, j + 1)], first = data.length / 8;
      const a = q[1].p.map((x, k) => x - q[3].p[k]), c = q[2].p.map((x, k) => x - q[0].p[k]), n = [a[1] * c[2] - a[2] * c[1], a[2] * c[0] - a[0] * c[2], a[0] * c[1] - a[1] * c[0]], l = Math.hypot(...n) || 1;
      for (const x of q) data.push(...x.p.map((v, k) => v + centre[k]), x.r * 0.98 + 0.01, 0.5, ...n.map((v) => v / l));
      idx.push(first, first + 1, first + 2, first, first + 2, first + 3);
    }
    const strip = document.createElement('canvas'); strip.width = 256; strip.height = 1; strip.smooth = true;
    const g = strip.getContext('2d'); for (let i = 0; i < 256; i++) { g.fillStyle = `rgba(${shade(STRENGTH, i / 255).map(Math.round).join(',')},.82)`; g.fillRect(i, 0, 1, 1); }
    if (status().failed) {                                                                    // without WebGL: facets in their own colours
      const at = (k) => data.slice(k * 8, k * 8 + 3), bodies = [];
      for (let k = 0; k < data.length / 8; k += 4) bodies.push({ mesh: { v: [at(k), at(k + 1), at(k + 2), at(k + 3)], f: [[0, 1, 2, 3], [3, 2, 1, 0]] }, m: I(), color: shade(STRENGTH, data[k * 8 + 3]), emissive: true });
      return bodies;
    }
    return [{ tri: { data: Float32Array.from(data), index: Uint32Array.from(idx) }, texture: strip }];
  }
  /** Everything that shows the field, kept for each picture of the period. */
  function shown() {
    const k = `drawn:${JSON.stringify([s.view, s.kind, s.part, s.f, s.axis, s.at, s.range, s.phase, s.run || s.still, s.arrows, s.level])}`;
    if (!cache.has(k)) {
      const drawn = [...cache.keys()].filter((x) => x.startsWith('drawn:')); if (drawn.length > 2 * STEPS) drawn.slice(0, STEPS).forEach((x) => cache.delete(x));
      let out = [];
      if (s.view === 'beam') out = lobe() || [];
      else if (s.view === 'iso') {
        const m = mapOf(), read = reader(m), f = new Float32Array(m.count[0] * m.count[1] * m.count[2]); for (let n = 0; n < f.length; n++) f[n] = Math.abs(read(n));
        const t = top(m), level = t * 10 ** (-(1 - s.level) * 50 / 20), color = shade(STRENGTH, s.level).map(Math.round), mesh = surfaceAt(f, m.count, m.low, m.step, level);
        if (mesh && status().failed) { mesh.v = []; for (let k = 0; k < mesh.data.length; k += 9) mesh.v.push([...mesh.data.slice(k, k + 3)]); for (let k = 0; k < Math.min(mesh.index.length, 60000); k += 3) { const [a, b, c] = mesh.index.slice(k, k + 3); mesh.f.push([a, b, c], [c, b, a]); } mesh.raw = false; }
        if (mesh) out = [{ mesh, m: I(), color, alpha: 0.55, metal: 0, rough: 0.6 }];
      } else out = [...sheet(), ...(s.arrows ? arrows() : [])];
      cache.set(k, out);
    }
    return cache.get(k);
  }
  /** Metal is solid, or its edges alone when it would hide the field; a board's plastic is always seen through. */
  function solids() {
    const beam = s.view === 'beam', out = [];
    let rods = 0;
    for (const b of d.bodies) {
      const under = s.view === 'layer' && b.mesh.box[1][1] <= d.maps.layer.low[2] + 1e-9;               // the ground below the layer hides nothing
      if (beam || (b.metal && (!s.clear || under))) { out.push({ mesh: b.mesh, m: I(), color: b.metal ? [196, 128, 74] : [60, 120, 84], alpha: 1, metal: b.metal ? 0.6 : 0, rough: b.metal ? 0.4 : 0.7, under }); continue; }
      if (b.t.length > 8000 || rods > 4000) { out.push({ mesh: b.mesh, m: I(), color: b.metal ? [196, 128, 74] : [60, 120, 84], alpha: 0.18, metal: 0, rough: 0.8, under }); continue; }      // too rich for its edges
      b.edges ||= edgesOf(b.v, b.t, size / 700, b.metal ? '#ffc48a' : '#7fb69a');
      rods += b.edges.length; out.push(...b.edges);
    }
    return out;
  }
  function draw() {
    if (!d || !canvas.isConnected) return;
    const marks = d.marks.map((m) => ({ text: m.name, p: world(m.from.map((x, k) => (x + m.to[k]) / 2)).map((x, k) => x + (k === 1 ? size * 0.05 : 0)), color: m.port ? undefined : 'rgba(120,70,10,.85)' }));
    last = paint(canvas, camera, [...bodies, ...d.marks.map((m) => ({ ...rod(world(m.from), world(m.to), size / 90, m.port ? '#3fa7d6' : '#e3a12f'), emissive: true })), ...shown()], { sky: ['#1b222b', '#2b343f'], labels: marks });
    legend();
  }
  function legend() {
    const unit = s.kind === 'e' ? 'V/m' : 'A/m', table = signed() ? SIGNED : STRENGTH, bits = [];
    if (s.view === 'beam') { const b = d.beam[tag()], best = b && Math.max(...b.gain); if (b) bits.push(`${num(best - 30, 0)} dBi`, null, `${num(best, 1)} dBi`); }
    else {
      const t = top(mapOf());
      if (signed()) bits.push(eng(-t, unit, 3), null, eng(t, unit, 3)); else bits.push(s.range === 'lin' ? '0' : eng(t * 10 ** (-Number(s.range) / 20), unit, 3), null, eng(t, unit, 3));
      if (s.view === 'iso') bits.push(`the surface: ${eng(t * 10 ** (-(1 - s.level) * 50 / 20), unit, 3)}`);
    }
    scale.replaceChildren(...bits.map((b) => (b === null ? h('i', { style: `background:${css(table)}` }) : h('span', {}, b))));
  }
  /** What the pointer is on: the value and the place. */
  function look(ev) {
    if (!d || !last || !['layer', 'cut'].includes(s.view) || ev.buttons) return;
    const r = canvas.getBoundingClientRect(), { from, along } = last.ray(ev.clientX - r.left, ev.clientY - r.top), p = plane(), un = ([x, y, z]) => [x, -z, y], a = un(from), b = un(along), t = (p.where - a[p.axis]) / b[p.axis];
    const at = a.map((x, k) => x + b[k] * t), cell = at.map((x, k) => Math.floor((x - p.m.low[k]) / p.m.step[k])); cell[p.axis] = p.n;
    if (!(t > 0) || cell.some((c, k) => c < 0 || c >= p.m.count[k])) { say(); return; }
    note.textContent = `${eng(reader(p.m)(index(p.m, cell)), s.kind === 'e' ? 'V/m' : 'A/m', 3)} at X ${num(at[0] * 1e3, 2)}, Y ${num(at[1] * 1e3, 2)}, Z ${num(at[2] * 1e3, 2)} mm`;
  }
  function say() {
    const power = `for ${eng(d.power, 'W', 3)} from the source`;
    note.textContent = !d.phase ? 'This run was made before phases were kept. Run the study again to see the field inside the board and to run it through a period.'
      : s.view === 'beam' ? 'Gain in each direction over 30 dB; the lobe is drawn around the middle of the design.'
        : `${s.run || s.still ? 'The field at one moment' : 'Effective values'}, ${power}. ${s.view === 'layer' ? 'The layer between the ends of the first port: under a strip its magnetic field follows the current.' : d.maps.layer?.count.indexOf(1) === 2 ? 'The cells here are coarser than the board is thick; “In the board” shows the field under the copper.' : ''}`;
  }

  // -- controls -----------------------------------------------------------------------------------------------------------
  const pick = (title, value, options, set) => h('select', { title, 'aria-label': title, onchange: (ev) => { set(ev.target.value); controls(); later(); } }, ...options.map(([k, t]) => h('option', { value: k, selected: String(k) === String(value) }, t)));
  const check = (text, on, set, title = '') => h('label', { title }, h('input', { type: 'checkbox', checked: on, onchange: (ev) => { set(ev.target.checked); controls(); later(); } }), text);
  function play() {
    clearInterval(s.timer);
    if (s.run) s.timer = setInterval(() => { if (!canvas.isConnected) { stop(); return; } if (!canvas.offsetParent) return; s.phase = (s.phase + 1) % STEPS; const x = bar.querySelector('.phase'); if (x) x.value = s.phase; draw(); }, 80);
  }
  function stop() { s.run = false; clearInterval(s.timer); }
  function controls() {
    const views = Object.entries(VIEWS).filter(([k]) => (k !== 'layer' || d.maps.layer) && (k !== 'beam' || Object.keys(d.beam).length)), flat = s.view === 'layer' || s.view === 'cut', m = s.view !== 'beam' && mapOf();
    if (!hasPhase()) { s.still = false; stop(); }
    const vector = m && !!m.arrays[`${s.kind}_re_${tag()}`];
    if (!vector) s.part = 'size';
    bodies = solids();
    bar.replaceChildren(...[
      pick('What is shown', s.view, views, (v) => { s.view = v; }),
      d.frequencies.length > 1 ? pick('Frequency', s.f, d.frequencies.map((f, i) => [i, f.replace('mhz', ' MHz')]), (v) => { s.f = Number(v); }) : h('span', {}, d.frequencies[0].replace('mhz', ' MHz')),
      m && pick('Field', s.kind, [['e', 'Electric field'], ['h', 'Magnetic field']], (v) => { s.kind = v; }),
      vector && pick('Which part of the field', s.part, [['size', 'its strength'], ['x', 'along X'], ['y', 'along Y'], ['z', 'along Z']], (v) => { s.part = v; }),
      s.view === 'cut' && pick('The plane', s.axis, [[0, 'across X'], [1, 'across Y'], [2, 'across Z']], (v) => { s.axis = Number(v); }),
      s.view === 'cut' && h('input', { type: 'range', min: 0, max: 1, step: 0.005, value: s.at, 'aria-label': 'Where the plane is', title: 'Where the plane is', oninput: (ev) => { s.at = Math.min(0.9999, Number(ev.target.value)); later(); } }),
      s.view === 'iso' && h('input', { type: 'range', min: 0, max: 1, step: 0.02, value: s.level, 'aria-label': 'Strength of the surface', title: 'Strength of the surface', oninput: (ev) => { s.level = Number(ev.target.value); later(); } }),
      m && !signed() && s.view !== 'iso' && pick('Scale', s.range, [['20', '20 dB'], ['40', '40 dB'], ['60', '60 dB'], ['lin', 'linear']], (v) => { s.range = v; }),
      m && hasPhase() && h('button', { class: s.run ? 'active' : '', title: 'Run the field through its period', onclick: () => { s.run = !s.run; s.still = !s.run; play(); controls(); later(); } }, s.run ? 'Stop' : 'Run'),
      m && hasPhase() && h('input', { type: 'range', class: 'phase', min: 0, max: STEPS - 1, value: s.phase, 'aria-label': 'Phase', title: 'Phase', oninput: (ev) => { stop(); s.still = true; s.phase = Number(ev.target.value); later(); }, onchange: () => controls() }),
      m && s.still && !s.run && h('button', { class: 'mean', title: 'Effective values again', onclick: () => { s.still = false; controls(); later(); } }, 'Mean'),
      flat && vector && check('arrows', s.arrows, (v) => { s.arrows = v; if (v && !s.run) s.still = true; }, 'The direction of the field at this moment'),
      m && check('clear metal', s.clear, (v) => { s.clear = v; }, 'See through the metal'),
      h('button', { title: 'The first view again', onclick: () => { home(); later(); } }, 'Reset view'),
    ].filter(Boolean));
    say();
  }
  function home() {
    const box = [[1e9, 1e9, 1e9], [-1e9, -1e9, -1e9]];
    for (const b of d.bodies) b.mesh.box[0].forEach((x, k) => { box[0][k] = Math.min(box[0][k], x); box[1][k] = Math.max(box[1][k], b.mesh.box[1][k]); });
    const wide = box[1].map((x, k) => x - box[0][k]); size = Math.max(...wide); centre = box[0].map((x, k) => x + wide[k] / 2);
    camera ||= {}; Object.assign(camera, cameraFor(wide.map((x) => x * 1e3)), { dist: size * 1.75, target: [...centre], pitch: 0.75 });
  }
  (async () => {
    try {
      d = await load();
      for (const b of d.bodies) b.mesh = meshOf(b.v, b.t);
      const flat = d.maps.layer?.count.indexOf(1) === 2;                    // a board: the port stands between a strip and its ground
      if (!flat) { s.view = 'cut'; if (d.maps.layer) s.axis = 2; }
      home(); orbit(canvas, camera, later, { min: size * 0.15, max: size * 8 });
      canvas.addEventListener('mousemove', look); canvas.addEventListener('mouseleave', () => say());
      new ResizeObserver(later).observe(canvas);
      controls(); later();
    } catch (error) { note.textContent = `The field cannot be shown: ${error.message}`; }
  })();
  return { e, stop: () => { stop(); if (d) controls(); } };
}
