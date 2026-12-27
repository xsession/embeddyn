// A block that a machine mills from several sides (solidwork.py), in the 3-D view: what is left of it, what holds it, the tool.
import { state } from './store.js';
import { BOX, chain, CYL, mul, S, T } from './render3d.js';
import { forget, usable } from './gl3d.js';

const KINDS = [[222, 178, 112], [150, 176, 196], [226, 62, 48]];      // still too much, as wanted, cut away wrongly
const shown = new Map();         // node id and work -> {session, key, meshes}

/** Its temperature in place of what is still to go: the button "Heat". */
let heat = false;
export const showHeat = (on) => { heat = on; };
/** The colour of a share of the way from the coldest to the hottest. */
const STOPS = [[44, 62, 140], [38, 130, 190], [70, 180, 150], [240, 210, 80], [240, 130, 40], [220, 40, 40]];
const warmth = (part) => { const x = Math.min(0.9999, Math.max(0, part)) * (STOPS.length - 1), k = Math.floor(x); return STOPS[k].map((v, q) => Math.round(v + (STOPS[k + 1][q] - v) * (x - k))); };
export const heatScale = () => { const seen = [...shown.values()].find((e) => e.heat); return seen ? { low: seen.heat[0], high: seen.heat[1], css: `linear-gradient(90deg, ${STOPS.map((c) => `rgb(${c})`).join(', ')})` } : null; };

/** What the server sends: four counts, the points, the normals, the triangles of each kind. One mesh for each kind, with the points it needs.
 *  With `warm`: how many points and bands, the coldest and the hottest, a count for each band, then the same. */
function read(buffer, warm = false) {
  const head = new Uint32Array(buffer, 0, 4), points = head[0], many = warm ? new Uint32Array(buffer, 16, head[1]) : head.slice(1), first = 16 + (warm ? 4 * head[1] : 0);
  const at = new Float32Array(buffer, first, 3 * points), turn = new Float32Array(buffer, first + 12 * points, 3 * points), out = [], COLORS = warm ? Array.from(many, (_, k) => warmth((k + 0.5) / many.length)) : KINDS;
  if (warm) out.heat = [...new Float32Array(buffer, 8, 2)];
  let start = first + 24 * points;
  many.forEach((count, kind) => {
    const all = new Uint32Array(buffer, start, 3 * count), own = new Int32Array(points).fill(-1), data = [], index = new Uint32Array(all.length), low = [Infinity, Infinity, Infinity], high = [-Infinity, -Infinity, -Infinity];
    start += 12 * count;
    let made = 0;
    all.forEach((p, k) => {
      if (own[p] < 0) {
        own[p] = made++; data.push(at[3 * p], at[3 * p + 1], at[3 * p + 2], 0, 0, 0, turn[3 * p], turn[3 * p + 1], turn[3 * p + 2]);
        for (let q = 0; q < 3; q++) { low[q] = Math.min(low[q], at[3 * p + q]); high[q] = Math.max(high[q], at[3 * p + q]); }
      }
      index[k] = own[p];
    });
    if (count) out.push({ color: COLORS[kind], mesh: { raw: true, data: Float32Array.from(data), index, box: [low, high], v: [], f: [] } });
  });
  return out;
}

// -- liquid and chips: many small eight-sided bodies in one mesh -------------------------------------------------------------------------
const CORNERS = [[1, 0, 0], [-1, 0, 0], [0, 1, 0], [0, -1, 0], [0, 0, 1], [0, 0, -1]], FACES = [[0, 2, 4], [2, 1, 4], [1, 3, 4], [3, 0, 4], [2, 0, 5], [1, 2, 5], [3, 1, 5], [0, 3, 5]].flat();
function crowd(rows) {
  const data = new Float32Array(rows.length * 54), index = new Uint32Array(rows.length * 24), low = [Infinity, Infinity, Infinity], high = [-Infinity, -Infinity, -Infinity];
  rows.forEach(([x, y, z, a, b, c], n) => {
    CORNERS.forEach((p, k) => data.set([x + p[0] * a, y + p[1] * b, z + p[2] * c, 0, 0, 0, ...p], 54 * n + 9 * k));
    FACES.forEach((f, k) => { index[24 * n + k] = 6 * n + f; });
    [x, y, z].forEach((v, q) => { low[q] = Math.min(low[q], v - 5); high[q] = Math.max(high[q], v + 5); });
  });
  return { raw: true, data, index, box: [low, high], v: [], f: [] };
}
/** Droplets in blue, longer the faster they are; chips in the colour of the material, those that fly lighter. */
function loose(buffer, color) {
  const drops = new Uint32Array(buffer, 0, 1)[0], d = new Float32Array(buffer, 4, 6 * drops), from = 4 + 24 * drops, chips = new Uint32Array(buffer, from, 1)[0], c = new Float32Array(buffer, from + 4, 5 * chips), wet = [], fly = [], lie = [];
  for (let k = 0; k < drops; k++) { const [x, y, z, u, v, w] = d.subarray(6 * k, 6 * k + 6), long = (q) => 0.5 + Math.min(2.5, Math.abs(q) / 1500); wet.push([x, y, z, long(u), long(v), long(w)]); }
  for (let k = 0; k < chips; k++) { const [x, y, z, size, state] = c.subarray(5 * k, 5 * k + 5), r = Math.min(3, Math.max(0.55, size / 2)), t = k % 3; (state ? lie : fly).push([x, y, z, t === 0 ? 0.35 * r : r, t === 1 ? 0.35 * r : r, t === 2 ? 0.35 * r : r]); }
  return [[wet, { color: [70, 160, 235], alpha: 0.55 }], [fly, { color: color.map((v) => Math.min(255, v + 30)) }], [lie, { color }]].filter(([rows]) => rows.length).map(([rows, look]) => ({ mesh: crowd(rows), ...look }));
}

const matrix = (rows, at) => [rows[0][0], rows[1][0], rows[2][0], 0, rows[0][1], rows[1][1], rows[2][1], 0, rows[0][2], rows[1][2], rows[2][2], 0, ...at, 1];
const boxOf = (low, high) => chain(T(...low.map((v, k) => (v + high[k]) / 2)), S(...low.map((v, k) => high[k] - v)));

/** `now`: where the links stand; `last`: the newest picture of the work, with the clamping and the tool of then; `signal`: its topic. */
export function solidWork(node, work, last, signal, base, now, redraw) {
  const place = (link) => { const f = now[link] || now['']; return chain(base, S(0.001, 0.001, 0.001), matrix(f.rot, f.move)); };
  const session = state.session?.session, held = work.clampings[(last?.payload?.clamping || 1) - 1] || work.clampings[0], part = mul(place(work.rides), matrix(held.turn, held.at)), out = [], id = `${node.id}:${work.name}`;
  held.hold.forEach(([low, high], k) => out.push({ mesh: BOX, m: mul(part, boxOf(low, high)), color: k ? [96, 104, 116] : [122, 130, 142] }));
  let entry = shown.get(id);
  if (last && entry?.session !== session) { entry?.meshes.forEach((m) => forget(m.mesh)); entry?.loose?.forEach((m) => forget(m.mesh)); shown.set(id, entry = { session, key: '', meshes: [], loose: [] }); }
  const warm = heat && Boolean(work.material), key = `${session}:${last?.payload?.frame}:${warm}`;
  if (last && usable() && entry.key !== key && !entry.busy) {
    entry.key = key; entry.busy = true;
    fetch(`/api/solid?session=${encodeURIComponent(session)}&signal=${encodeURIComponent(signal)}${warm ? '&view=heat' : ''}`).then((r) => (r.ok ? r.arrayBuffer() : null)).then((b) => {
      if (b) { entry.meshes.forEach((m) => forget(m.mesh)); entry.meshes = read(b, warm); entry.heat = entry.meshes.heat || null; }
    }).catch(() => undefined).finally(() => { entry.busy = false; redraw(); });
  }
  if (last && work.material && usable() && !entry.asked && performance.now() - (entry.at || 0) > 120) {
    entry.asked = true; entry.at = performance.now();
    fetch(`/api/solid?session=${encodeURIComponent(session)}&signal=${encodeURIComponent(signal)}&view=loose`).then((r) => (r.ok ? r.arrayBuffer() : null)).then((b) => {
      if (b?.byteLength) { entry.loose.forEach((m) => forget(m.mesh)); entry.loose = loose(b, last.payload?.color || work.color); }
    }).catch(() => undefined).finally(() => { entry.asked = false; redraw(); });
  }
  for (const m of last ? entry?.loose || [] : []) out.push({ ...m, m: chain(base, S(0.001, 0.001, 0.001)) });
  if (last && entry?.meshes.length) for (const m of entry.meshes) out.push({ mesh: m.mesh, m: part, color: m.color });
  else out.push({ mesh: BOX, m: mul(part, boxOf(...work.stock)), color: KINDS[0] });
  if (work.coolant && work.coolant.kind !== 'none') {                // the nozzle, or the hose, looks at the tip
    const d = work.tip.map((v, k) => v - work.coolant.at[k]), l = Math.hypot(...d) || 1, y = d.map((v) => v / l), s = Math.abs(y[1]) < 0.9 ? [0, 1, 0] : [1, 0, 0], a = [s[1] * y[2] - s[2] * y[1], s[2] * y[0] - s[0] * y[2], s[0] * y[1] - s[1] * y[0]], w = Math.hypot(...a), x = a.map((v) => v / w);
    const z = [x[1] * y[2] - x[2] * y[1], x[2] * y[0] - x[0] * y[2], x[0] * y[1] - x[1] * y[0]], wide = work.coolant.nozzle + 4;
    out.push({ mesh: CYL, m: chain(place(work.tool), matrix([0, 1, 2].map((r) => [x[r], y[r], z[r]]), work.coolant.at), T(0, -20, 0), S(wide, 40, wide)), color: [232, 120, 40] });
  }
  const tool = work.tools[(last?.payload?.tool || 0) - 1];
  if (tool) {
    const up = work.up, side = Math.abs(up[0]) < 0.9 ? [1, 0, 0] : [0, 0, 1], dot = side[0] * up[0] + side[2] * up[2], a = side.map((v, k) => v - dot * up[k]), l = Math.hypot(...a), x = a.map((v) => v / l);
    const z = [x[1] * up[2] - x[2] * up[1], x[2] * up[0] - x[0] * up[2], x[0] * up[1] - x[1] * up[0]];
    out.push({ mesh: CYL, m: chain(place(work.tool), matrix([0, 1, 2].map((r) => [x[r], up[r], z[r]]), work.tip), T(0, tool.long / 2, 0), S(tool.across, tool.long, tool.across)), color: [214, 184, 92], mat: 'metal' });
  }
  return out;
}
