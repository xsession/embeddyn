// The links of a mechanism as GLB models, with the looks the 3-D view gives them (looks3d.js): for RouteCore's bench (jointcables.py).
// Run by Node:  node linkglb.mjs <in.json> <folder>      in: { shapes: {<part>: {shape}}, links: [{ name, solids }] }, a file <name>.glb for each.
import { readFileSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';

const [, , input, folder] = process.argv, given = JSON.parse(readFileSync(input, 'utf8'));
// what the modules of the page ask a browser for
globalThis.location = { search: '', origin: '', href: '' };
globalThis.window = globalThis;
const ink = new Proxy(() => ink, { get: (_, key) => (key === Symbol.toPrimitive ? () => 0 : ink), set: () => true });      // what is printed on a board is a picture: left out
globalThis.document = { createElement: () => ({ getContext: () => ink, style: {} }), addEventListener() {}, getElementById: () => null, body: {} };
globalThis.localStorage = { getItem: () => null, setItem() {}, removeItem() {} };
globalThis.fetch = async () => ({ ok: true, status: 200, headers: { get: () => 'application/json' }, json: async () => given.shapes, text: async () => JSON.stringify(given.shapes) });
const { loadShapes } = await import('./render3d.js');
const { frames, placed, solve } = await import('./bodymodel.js'), { solidBodies } = await import('./bodyshapes.js'), { looksOf } = await import('./looks3d.js');
await loadShapes();

const I = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1];
const linear = (c) => { const v = c / 255; return v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; };
function bodiesOf(solids) {
  const solved = solve({ params: [], solids: solids.map((s) => ({ ...s, looks: undefined })), rules: [], joints: [] }), at = frames(solved), out = [];
  for (const s of solved.solids) {
    const looks = solids.find((o) => o.id === s.id)?.looks, { rot, at: p } = placed(s, at[s.rides] || at['']), k = 0.001;
    const matrix = (scale, lift = 0) => [...[0, 1, 2].flatMap((c) => [...[0, 1, 2].map((r) => rot[r][c] * scale[c] * k), 0]), ...[0, 1, 2].map((r) => (p[r] + rot[r][1] * lift) * k), 1];
    out.push(...((looks && looksOf({ ...s, looks }, matrix, () => undefined)) || solidBodies({ ...solved, solids: [s] }, at, I)));
  }
  return out.filter((b) => b.mesh && b.color && !(b.alpha < 0.05));
}
function glb(bodies) {
  const groups = new Map();
  for (const b of bodies) {
    const key = `${b.color}|${b.mat || ''}|${b.alpha ?? 1}`, g = groups.get(key) || groups.set(key, { body: b, points: [], normals: [] }).get(key), m = b.m;
    const at = (v) => [0, 1, 2].map((r) => m[r] * v[0] + m[4 + r] * v[1] + m[8 + r] * v[2] + m[12 + r]);
    const [a, c, d] = [[m[0], m[1], m[2]], [m[4], m[5], m[6]], [m[8], m[9], m[10]]], x = (p, q) => [p[1] * q[2] - p[2] * q[1], p[2] * q[0] - p[0] * q[2], p[0] * q[1] - p[1] * q[0]], cof = [x(c, d), x(d, a), x(a, c)];
    const flips = a[0] * cof[0][0] + a[1] * cof[0][1] + a[2] * cof[0][2] < 0, unit = (v) => { const l = Math.hypot(...v) || 1; return v.map((q) => q / l); };
    for (const face of b.mesh.f) for (let k = 2; k < face.length; k += 1) {
      const tri = flips ? [face[0], face[k], face[k - 1]] : [face[0], face[k - 1], face[k]], p = tri.map((i) => at(b.mesh.v[i])), e = [0, 1, 2].map((q) => p[1][q] - p[0][q]), f = [0, 1, 2].map((q) => p[2][q] - p[0][q]), flat = x(e, f);
      if (Math.hypot(...flat) < 1e-14) continue;
      tri.forEach((i, q) => { const n = b.mesh.n?.[i]; g.points.push(...p[q]); g.normals.push(...unit(n ? [0, 1, 2].map((r) => (cof[0][r] * n[0] + cof[1][r] * n[1] + cof[2][r] * n[2]) * (flips ? -1 : 1)) : flat)); });
    }
  }
  const chunks = [], views = [], accessors = [], materials = [], primitives = [];
  let size = 0;
  const store = (list, bounds) => {
    const data = Buffer.from(new Float32Array(list).buffer), rows = new Float32Array(list), lo = [Infinity, Infinity, Infinity], hi = [-Infinity, -Infinity, -Infinity];
    if (bounds) rows.forEach((v, i) => { lo[i % 3] = Math.min(lo[i % 3], v); hi[i % 3] = Math.max(hi[i % 3], v); });
    views.push({ buffer: 0, byteOffset: size, byteLength: data.length, target: 34962 }); chunks.push(data); size += data.length;
    accessors.push({ bufferView: views.length - 1, componentType: 5126, count: list.length / 3, type: 'VEC3', ...(bounds ? { min: lo, max: hi } : {}) });
    return accessors.length - 1;
  };
  for (const { body, points, normals } of groups.values()) {
    if (!points.length) continue;
    const metal = body.mat === 'metal', gloss = body.mat === 'gloss', alpha = body.alpha ?? 1;
    materials.push({ pbrMetallicRoughness: { baseColorFactor: [...body.color.map((c) => linear(c)), alpha], metallicFactor: metal ? 0.7 : 0, roughnessFactor: metal ? 0.4 : gloss ? 0.35 : 0.75 }, ...(alpha < 1 ? { alphaMode: 'BLEND' } : {}) });
    primitives.push({ attributes: { POSITION: store(points, true), NORMAL: store(normals) }, material: materials.length - 1 });
  }
  const text = Buffer.from(JSON.stringify({ asset: { version: '2.0', generator: 'embeddyn' }, scene: 0, scenes: [{ nodes: [0] }], nodes: [{ mesh: 0 }], meshes: [{ primitives }], materials, accessors, bufferViews: views, buffers: [{ byteLength: size }] }));
  const json = Buffer.concat([text, Buffer.alloc((4 - (text.length % 4)) % 4, 0x20)]), head = Buffer.alloc(20), mid = Buffer.alloc(8);
  head.write('glTF', 0, 'latin1'); head.writeUInt32LE(2, 4); head.writeUInt32LE(28 + json.length + size, 8); head.writeUInt32LE(json.length, 12); head.write('JSON', 16, 'latin1');
  mid.writeUInt32LE(size, 0); mid.write('BIN\0', 4, 'latin1');
  return Buffer.concat([head, json, mid, ...chunks]);
}
for (const link of given.links) { const bodies = bodiesOf(link.solids); if (bodies.length) writeFileSync(join(folder, `${link.name}.glb`), glb(bodies)); }
