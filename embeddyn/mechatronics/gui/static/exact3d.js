// The exact 3-D board (embeddyn/mechatronics/exact3d): the board cut from its outline with its holes, both faces
// painted from its copper, mask and silkscreen, and every part as its KiCad model or a generated body. It is drawn
// live like board3d.js draws a board's picture: LEDs light their lens, displays show their frames on the top of the
// display's body, buttons go down, knobs turn. A click finds the part under the pointer by its box.
//
// The scene comes from /api/board-3d (a board of the Lab made from a .kicad_pcb) or /api/board3d-file (an imported
// board's project): meshes as base64 arrays (positions float32, normals int8, indices uint16/uint32), shared by all
// parts with the same model so that the renderer draws them in one go.
import { I, S, T, RY, chain, mul, apply, cameraFor, orbit, paint, rgb } from './render3d.js';
import { api, signalValue, state } from './store.js';

const MM = 0.001, RAD = Math.PI / 180;

function bytes(text) {
  const bin = atob(text), out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
  return out.buffer;
}

/** A mesh of the scene for the renderer: {raw, data (9 floats a vertex: point, 0 0 0, normal), index, box}, or
 *  with a picture's coordinates {tri: {data (8 floats: point, uv, normal), index}} in the given frame. */
export function meshOf(j, frame = null) {
  const p = new Float32Array(bytes(j.p)), n = new Int8Array(bytes(j.n));
  const index = j.wide ? new Uint32Array(bytes(j.i)) : Uint32Array.from(new Uint16Array(bytes(j.i)));
  const count = p.length / 3;
  if (j.uv) {
    const uv = new Float32Array(bytes(j.uv)), data = new Float32Array(count * 8);
    for (let k = 0; k < count; k++) {
      const q = apply(frame, [p[3 * k], p[3 * k + 1], p[3 * k + 2]]), nn = apply(frame, [n[3 * k] / 127, n[3 * k + 1] / 127, n[3 * k + 2] / 127]).map((v, c) => v - frame[12 + c]);
      const l = Math.hypot(...nn) || 1;
      data.set([...q, uv[2 * k], uv[2 * k + 1], ...nn.map((v) => v / l)], k * 8);
    }
    return { tri: { data, index } };
  }
  const data = new Float32Array(count * 9);
  for (let k = 0; k < count; k++) {
    data[9 * k] = p[3 * k]; data[9 * k + 1] = p[3 * k + 1]; data[9 * k + 2] = p[3 * k + 2];
    data[9 * k + 6] = n[3 * k] / 127; data[9 * k + 7] = n[3 * k + 1] / 127; data[9 * k + 8] = n[3 * k + 2] / 127;
  }
  return { raw: true, data, index, box: [j.box.slice(0, 3), j.box.slice(3)], v: [], f: [] };
}

const picture = (url) => new Promise((resolve) => { const image = new Image(); image.onload = () => resolve(image); image.onerror = () => resolve(null); image.src = url; });

/** The scene ready to draw: meshes decoded, the faces' pictures loaded. */
export async function prepare(scene) {
  if (scene.ready) return scene.ready;
  const cx = scene.centre[0], cy = scene.centre[1];
  const view = [1, 0, 0, 0, 0, 0, -1, 0, 0, 1, 0, 0, -cx, 0, cy, 1];          // board frame -> viewer frame (column-major)
  const world = mul(S(MM, MM, MM), view);
  const meshes = scene.meshes.map((j, k) => (Object.values(scene.board3d.faces).some((f) => f.mesh === k) ? null : meshOf(j)));
  const faces = {};
  for (const [side, face] of Object.entries(scene.board3d.faces)) {
    const j = scene.meshes[face.mesh], image = await picture(face.texture);
    const [x0, y0, , x1, y1] = [j.box[0], j.box[1], j.box[2], j.box[3], j.box[4]];
    const z = side === 'top' ? scene.thickness : 0, at = (x, y) => apply(world, [x, y, z]);
    // the painter's stand-in: the picture on the face's rectangle, seen from its own side
    const quad = side === 'top' ? [at(x0, y1), at(x1, y1), at(x1, y0), at(x0, y0)] : [at(x1, y1), at(x0, y1), at(x0, y0), at(x1, y0)];
    if (image) image.smooth = true;
    faces[side] = { tri: meshOf(j, world).tri, texture: image, plain: meshOf({ ...j, uv: undefined }), color: face.color, quad };
  }
  scene.ready = { meshes, faces, world };
  return scene.ready;
}

const hexOf = (c) => { const m = /rgb\((\d+),\s*(\d+),\s*(\d+)\)/.exec(c || ''); return m ? `#${m.slice(1).map((v) => Number(v).toString(16).padStart(2, '0')).join('')}` : c || '#ffffff'; };
const turnedQuad = (q, turn) => { const k = ((4 - Math.round(turn / 90)) % 4 + 4) % 4; return q.map((_, n) => q[(n + k) % 4]); };

const halos = new Map();
function halo([r, g, b]) {
  const key = `${r},${g},${b}`;
  if (!halos.has(key)) {
    const canvas = document.createElement('canvas');
    canvas.width = canvas.height = 64;
    const ctx = canvas.getContext('2d'), glow = ctx.createRadialGradient(32, 32, 3, 32, 32, 32);
    glow.addColorStop(0, `rgba(${key},0.8)`); glow.addColorStop(1, `rgba(${key},0)`);
    ctx.fillStyle = glow; ctx.fillRect(0, 0, 64, 64);
    halos.set(key, canvas);
    if (halos.size > 64) halos.delete(halos.keys().next().value);
  }
  return halos.get(key);
}

/** Where a ray (metres) first meets a box (mm): the distance, or Infinity. */
function rayBox(ray, box) {
  let near = -Infinity, far = Infinity;
  for (let k = 0; k < 3; k++) {
    const o = ray.from[k], d = ray.along[k], lo = box[k] * MM, hi = box[k + 3] * MM;
    if (Math.abs(d) < 1e-12) { if (o < lo || o > hi) return Infinity; continue; }
    let a = (lo - o) / d, b = (hi - o) / d;
    if (a > b) [a, b] = [b, a];
    near = Math.max(near, a); far = Math.min(far, b);
    if (near > far) return Infinity;
  }
  return far < 0 ? Infinity : Math.max(near, 0);
}

/** A view of an exact scene on a canvas, as board3d.js's boardView: {camera, draw(values), hit(event), dispose}.
 *  values: by the part's `live` (the board picture's shape) or, with key 'ref', by its reference: {lit, color,
 *  down, on, angle, image}. */
const NIGHT = ['#2a323c', '#15181b'];
export function exactView(canvas, scene, { camera = null, panel = null, key = 'live', sky = NIGHT } = {}) {
  let ready = null, values = {}, shown = null, last = null, gone = false;
  const boxes = scene.parts.map((p) => p.box);
  const reach = [0, 2].map((k) => [Math.min(-scene.board[k ? 1 : 0] / 2, ...boxes.map((b) => b[k])), Math.max(scene.board[k ? 1 : 0] / 2, ...boxes.map((b) => b[k + 3]))]);
  const spread = Math.hypot(...reach.map(([a, b]) => b - a));
  camera ??= Object.assign(cameraFor(scene.size), { yaw: 0.35, pitch: 0.95, target: [((reach[0][0] + reach[0][1]) / 2) * MM, 0.002, ((reach[1][0] + reach[1][1]) / 2) * MM], dist: Math.max(0.05, spread * MM * 1.12) });
  const fixed = [], moving = [];
  const keyOf = (part) => (key === 'ref' ? part.ref : part.live);
  const drawn = prepare(scene).then((r) => {
    ready = r;
    for (const wall of scene.board3d.walls) fixed.push({ mesh: r.meshes[wall.mesh], m: r.world, color: rgb(wall.color), mat: wall.mat, bevel: 0, under: true });
    for (const face of Object.values(r.faces)) {
      fixed.push({ mesh: face.plain, m: r.world, color: rgb(face.color), mat: 'matte', bevel: 0, under: true });
      if (face.texture) fixed.push({ tri: face.tri, quad: face.quad, texture: face.texture, lit: true, under: true, cells: 4 });
    }
    scene.parts.forEach((part) => {
      const live = keyOf(part) !== undefined && keyOf(part) !== null;
      if (live) { moving.push(part); return; }
      fixed.push(...partBodies(part));
    });
    redraw();
  });

  function partBodies(part, v = null) {
    const model = scene.models[part.model], out = [];
    let m = mul(S(MM, MM, MM), part.m);
    const lit = v && part.kind === 'led' && (v.lit || 0) > 0.03 ? Math.min(1, v.lit) : 0;
    const down = v && (v.down || (part.kind === 'switch' && v.on));
    const o = [part.m[12] * MM, part.m[13] * MM, part.m[14] * MM];
    model.subs.forEach((sub, k) => {
      let mk = m;
      const cap = model.cap.includes(k) || (!model.cap.length && part.kind === 'button');
      if (down && cap) mk = mul(T(0, -Math.min(0.45, (model.box[5] - model.box[2]) * 0.3) * MM, 0), m);
      if (v && v.angle && part.kind === 'knob' && cap) mk = chain(T(...o), RY(-v.angle * RAD), T(-o[0], -o[1], -o[2]), m);
      const body = { mesh: ready.meshes[sub.mesh], m: mk, color: rgb(sub.color), mat: sub.mat, bevel: 0 };
      if (sub.alpha < 0.99) body.alpha = sub.alpha;
      if (part.kind === 'led' && model.lens.includes(k)) {
        const colour = rgb(hexOf(v?.color || part.color || '#ff3b30'));
        if (lit) Object.assign(body, { color: colour.map((c) => Math.round(40 + c * 0.84)), emissive: true, glow: 0.4 + lit, light: lit * 0.8, reach: 0.008, alpha: undefined });
        else body.color = rgb(sub.color).map((c, n) => Math.round(c * 0.75 + colour[n] * 0.25));
      }
      out.push(body);
    });
    if (lit) {                                                // its light on the board around it
      const c = rgb(hexOf(v.color || part.color)), r = 4.5 * MM, x = (part.box[0] + part.box[3]) / 2 * MM, z = (part.box[2] + part.box[5]) / 2 * MM;
      const y = (part.side === 'top' ? scene.thickness / 2 + 0.05 : -scene.thickness / 2 - 0.05) * MM;
      const quad = [[x - r, y, z - r], [x + r, y, z - r], [x + r, y, z + r], [x - r, y, z + r]];
      out.push({ quad: part.side === 'top' ? quad : quad.reverse(), texture: halo(c), cells: 1 });
    }
    if (part.screen && v?.image) {
      const quad = part.screen.map((p) => p.map((c) => c * MM));
      out.push({ quad: turnedQuad(quad, panel?.shapes?.[part.live]?.rotate || 0), texture: v.image });
    }
    return out;
  }
  function bodies() {
    const out = [...fixed];
    for (const part of moving) out.push(...partBodies(part, values[keyOf(part)] || {}));
    return out;
  }
  function redraw() {
    if (gone || shown || !ready) return;
    shown = requestAnimationFrame(() => { shown = null; now(); });
  }
  function now() {
    if (gone || !canvas.isConnected || !canvas.clientHeight) return;
    if (!camera.fitted) { camera.fitted = true; camera.dist *= Math.max(1, 1.15 / (canvas.clientWidth / canvas.clientHeight)); }
    last = paint(canvas, camera, bodies(), { sky });
  }
  orbit(canvas, camera, redraw, { min: 0.02, max: 1.5 });
  const watch = new ResizeObserver(redraw);
  watch.observe(canvas);
  return {
    camera,
    ready: drawn,
    now,
    draw(state) { values = state || {}; redraw(); },
    /** The live part under the pointer (its key), or null; `any`: also parts that are not live (their reference). */
    hit(event, any = false) {
      if (!last?.ray) return null;
      const r = canvas.getBoundingClientRect(), ray = last.ray(event.clientX - r.left, event.clientY - r.top);
      let best = null;
      for (const part of scene.parts) {
        const live = keyOf(part);
        if ((live === undefined || live === null) && !any) continue;
        const d = rayBox(ray, part.box);
        if (d < Infinity && (!best || d < best.d)) best = { d, part };
      }
      if (!best) return null;
      const live = keyOf(best.part);
      return live === undefined || live === null ? best.part.ref : live;
    },
    part(ref) { return scene.parts.find((p) => p.ref === ref) || null; },
    dispose() { gone = true; watch.disconnect(); },
  };
}

/** The card of an imported board's project (instrument "board_3d"): its exact 3-D model with the LEDs the project
 *  drives (a port per LED, named by its reference). */
export function exactCard(node, header) {
  const root = document.createElement('div');
  root.className = 'card wide board-card';
  root.tabIndex = 0;
  const info = document.createElement('span');
  info.className = 'note';
  const body = document.createElement('div');
  body.className = 'card-body board-body';
  root.append(header(node, info), body);
  const canvas = document.createElement('canvas');
  canvas.className = 'board-space';
  body.append(canvas);
  let view = null, scene = null;
  const path = state.graph?.path;
  if (!path) { info.textContent = 'save the project first'; return { root, draw: () => {} }; }
  api(`board3d-file?project=${encodeURIComponent(path)}&file=${encodeURIComponent(node.settings?.model || 'board3d.json')}`).then((s) => {
    scene = s;
    view = exactView(canvas, scene, { key: 'ref' });
    info.textContent = `${scene.parts.length} parts`;
    canvas.addEventListener('dblclick', (e) => { const ref = view.hit(e, true); if (ref) { const p = view.part(ref); info.textContent = `${p.ref} ${p.value || ''} · ${p.name}`; } });
  }).catch((error) => { info.textContent = error.message; });
  return { root, draw: () => {
    if (!view) return;
    const now = {};
    for (const port of node.ports || []) {
      if (!port.signal) continue;
      const v = Number(signalValue(port.signal)) || 0, part = view.part(port.name);
      now[port.name] = { lit: v > 0.03 ? Math.sqrt(Math.min(1, v)) : 0, color: part?.color || '#ff3b30', down: v > 0.5 };
    }
    view.draw(now);
  } };
}
