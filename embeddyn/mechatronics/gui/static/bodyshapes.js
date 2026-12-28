// The shapes of a 3-D body of one's own (bodymodel.js) as meshes for paint() of render3d.js and the 3-D view.
import { corners, placed } from './bodymodel.js';
import { meshOf } from './exact3d.js';
import { forget } from './gl3d.js';
import { BOX, cylinder, lathe, mul, rgb } from './render3d.js';
import { toothed } from './loads3d.js';
import { looksOf } from './looks3d.js';
import { api, state } from './store.js';

const FINISH = { metal: { mat: 'metal' }, gloss: { mat: 'gloss' }, rubber: { mat: 'rubber' }, glass: { mat: 'lens', alpha: 0.35 } };
const made = new Map(), MOST = 300;                                  // key -> mesh; the oldest go
function kept(key, make) {
  let mesh = made.get(key);
  if (mesh) made.delete(key); else mesh = make();
  made.set(key, mesh);
  if (made.size > MOST) { const [first, old] = made.entries().next().value; made.delete(first); forget(old); }
  return mesh;
}
const ROUND = cylinder(24, 64), SIDES = 64;
const twice = (points) => points.flatMap((p) => [p, p]);             // sharp edges

/** The mesh of a shape in millimetres, and the scale it wants on top. */
function meshFor(s) {
  const [x, y, z] = s.dims, h = y / 2, one = [1, 1, 1];
  switch (s.shape) {
    case 'cylinder': return [ROUND, s.dims];                         // its rims are rounded like the edges of a box (bevel)
    case 'tube': { const r = x / 2, q = r - s.wall, e = Math.min(0.4, s.wall * 0.2, y * 0.1);          // a ring with broken edges
      return [kept(`t${x},${y},${s.wall}`, () => lathe([[q, -h + e], ...twice([[q + e, -h], [r - e, -h], [r, -h + e], [r, h - e], [r - e, h], [q + e, h], [q, h - e]]), [q, -h + e]], SIDES)), one]; }
    case 'cone': { const r = x / 2, t = s.top / 2; return [kept(`c${x},${y},${s.top}`, () => lathe([[0, -h], ...twice([[r, -h], [t, h]]), [0, h]], SIDES)), one]; }
    case 'ball': return [kept('b', () => lathe(Array.from({ length: 19 }, (_, i) => { const a = (i / 18 - 0.5) * Math.PI; return [i % 18 ? Math.cos(a) / 2 : 0, Math.sin(a) / 2]; }), 32)), s.dims];
    case 'wedge': return [kept(`w${s.dims}`, () => ({ v: corners(s), f: [[0, 2, 1], [3, 4, 5], [0, 1, 4, 3], [0, 3, 5, 2], [1, 2, 5, 4]] })), one];
    case 'prism': return [kept(`p${s.dims},${s.sides}`, () => { const n = s.sides, all = [...Array(n).keys()]; return { v: corners(s), f: [...all.map((i) => [2 * i, 2 * i + 1, 2 * ((i + 1) % n) + 1, 2 * ((i + 1) % n)]), all.map((i) => 2 * i), all.map((i) => 2 * (n - 1 - i) + 1)] }; }), one];
    case 'gear': case 'rack': return [kept(`g${s.shape},${s.teeth},${s.module},${s.dims},${s.inside},${s.phase}`, () => toothed(s)), one];
    default: return [BOX, [x, y, z]];
  }
}

// -- model files: read by the server once, drawn stretched to the size the model says ---------------------------------------
const files = new Map(), waiting = new Set();                        // file -> {box, meshes} | {error} | 'reading'
/** Called when a model file has arrived. */
export const onMeshes = (callback) => waiting.add(callback);
export function modelFile(file, piece = '', unit = '') {
  if (!file) return null;
  if (piece) {                                                       // one part of an assembly: the file is read once for all of them
    const all = modelFile(file, '', `${unit}*`);
    return !all || all.error ? all : all.parts.get(piece) || { error: `the file has no part ${piece} any more` };
  }
  const key = `${state.graph?.root || ''}|${unit}|${file}`, found = files.get(key);
  if (found) return found === 'reading' ? null : found;
  files.set(key, 'reading');
  readFile(file, unit).then((got) => files.set(key, got), (error) => files.set(key, { error: error.message.replace(/^\w+Error: /, '') })).finally(() => waiting.forEach((f) => f()));
  return null;
}
/** Read a file again if it has changed; the shapes stay as they were until it is here. True: it is another one now. */
export async function readAgain(file, unit = '') {
  const key = `${state.graph?.root || ''}|${unit}|${file}`, old = files.get(key);
  if (old === 'reading') return false;
  let got;
  try { got = await readFile(file, unit, old?.stamp); } catch (error) { got = { error: error.message.replace(/^\w+Error: /, '') }; }
  if (!got) return false;
  files.set(key, got);
  for (const one of old?.parts ? old.parts.values() : old?.meshes ? [old] : []) for (const m of one.meshes) forget(m.mesh);
  waiting.forEach((f) => f());
  return true;
}
async function readFile(file, unit, have = '') {
  const parts = unit.endsWith('*'), got = await api('body/mesh', { file, root: state.graph?.root, unit: unit.replace('*', ''), parts, have });
  if (got.same) return null;
  const read = (one) => ({ box: one.box, at: one.at, place: one.place, shown: one.meshes[0]?.color, meshes: one.meshes.map((m) => ({ mesh: meshOf(m.mesh), color: rgb(m.color), alpha: m.alpha })) });
  return parts ? { parts: new Map(got.parts.map((p) => [p.name, read(p)])), triangles: got.triangles, stamp: got.stamp } : { ...read(got), triangles: got.triangles, stamp: got.stamp };
}

/** The shapes of a solved model as bodies: `base` places the whole (a matrix in metres). `looks` can change one: (shape) => {color, alpha} | null. */
export function solidBodies(solved, frames, base, looks = null) {
  const out = [];
  for (const s of solved.solids) {
    const { rot, at } = placed(s, frames[s.rides] || frames['']), k = 0.001, own = looks?.(s) || {};
    const matrix = (scale, lift = 0) => { const p = [0, 1, 2].map((r) => at[r] + rot[r][1] * lift); return mul(base, [...[0, 1, 2].flatMap((c) => [...[0, 1, 2].map((r) => rot[r][c] * scale[c] * k), 0]), ...p.map((v) => v * k), 1]); };
    const file = s.shape === 'file' ? modelFile(s.file, s.piece, s.unit) : null;
    if (file?.meshes) {
      const scale = s.dims.map((v, c) => v / Math.max(1e-6, file.box[c]));       // its foot is at 0: down by half its height
      for (const m of file.meshes) out.push({ mesh: m.mesh, m: matrix(scale, -s.dims[1] / 2), color: own.color ? rgb(own.color) : file.meshes.length === 1 ? rgb(s.color) : m.color, alpha: own.alpha ?? (m.alpha < 1 ? m.alpha : undefined), solid: s.id });
      continue;
    }
    const seen = s.looks ? looksOf(s, matrix, () => waiting.forEach((f) => f())) : null;
    if (seen) { for (const b of seen) out.push({ ...b, solid: s.id, ...(own.color && b.color ? { color: rgb(own.color).map((c, k) => Math.round(0.6 * c + 0.4 * b.color[k])) } : {}) }); continue; }
    const [mesh, scale] = meshFor(s);
    out.push({ mesh, m: matrix(scale), color: rgb(own.color || s.color), emissive: false, solid: s.id, bevel: s.shape === 'box' || s.shape === 'cylinder' ? Math.min(0.0008, Math.min(...s.dims) * 0.0001) : undefined, ...(FINISH[s.finish] || {}), ...(own.alpha ? { mat: 'lens', alpha: own.alpha } : {}) });
  }
  return out;
}
