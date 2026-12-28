// The 3-D view of a board: the pieces of boardkit/solid.py with the board's own picture (its photo, or the drawing of
// boardpanel.js) on the board and on the tops of its parts. LEDs light, displays show their frames, buttons go down and
// motors turn with the values the board card hands over.
import { I, S, T, RY, chain, cameraFor, orbit, paint, primBodies, rgb } from './render3d.js';
import { meshOf } from './exact3d.js';
import { drawBoard } from './boardpanel.js';

const FLAT = new Set(['module', 'text', 'rect', 'polygon', 'hole', 'pad', 'chip', 'boxheader', 'header', 'plug', 'body', 'sensor', 'key', 'lamp']);
const RAD = Math.PI / 180, MM = 0.001;

const picture = (url) => new Promise((resolve) => { const image = new Image(); image.onload = () => resolve(image); image.onerror = () => resolve(null); image.src = url; });

/** The board seen from above as a canvas, `k` pixels a millimetre. */
async function artwork(panel, photo) {
  const [w, h] = panel.board || [panel.width, panel.height], k = Math.min(14, 1500 / Math.max(w, h));
  const canvas = document.createElement('canvas');
  canvas.width = Math.round(w * k); canvas.height = Math.round(h * k);
  const ctx = canvas.getContext('2d');
  const image = photo && panel.photo ? await picture(panel.photo) : null;
  if (image) {
    if (panel.outline?.length > 2) { ctx.beginPath(); panel.outline.forEach(([x, y], n) => (n ? ctx.lineTo(x * k, y * k) : ctx.moveTo(x * k, y * k))); ctx.clip(); }
    ctx.drawImage(image, 0, 0, canvas.width, canvas.height);
    return { canvas, k };
  }
  const { svg } = drawBoard({ ...panel, photo: null, shapes: panel.shapes.filter((s) => FLAT.has(s.type)) }, false);
  svg.setAttribute('viewBox', `0 0 ${w} ${h}`);
  svg.setAttribute('width', canvas.width); svg.setAttribute('height', canvas.height);
  svg.setAttribute('font-family', 'Arial, Helvetica, sans-serif');
  const drawn = await picture(`data:image/svg+xml;charset=utf-8,${encodeURIComponent(new XMLSerializer().serializeToString(svg))}`);
  if (drawn) ctx.drawImage(drawn, 0, 0, canvas.width, canvas.height);
  return { canvas, k };
}

/** The part of the picture under a piece's top. */
function cut(art, prim, [w, h]) {
  const turn = -(prim.r?.[1] || 0) * RAD, [sx, , sz] = prim.s, k = art.k;
  const canvas = document.createElement('canvas');
  canvas.width = Math.max(1, Math.round(sx * k)); canvas.height = Math.max(1, Math.round(sz * k));
  const ctx = canvas.getContext('2d');
  ctx.fillStyle = prim.c; ctx.fillRect(0, 0, canvas.width, canvas.height);
  ctx.translate(canvas.width / 2, canvas.height / 2); ctx.rotate(-turn);
  ctx.drawImage(art.canvas, -(prim.p[0] + w / 2) * k, -(prim.p[2] + h / 2) * k);
  return canvas;
}

/** The corners of a piece's top, as paint() wants a picture: along its width, then down. */
function top(prim, lift = 0) {
  const turn = -(prim.r?.[1] || 0) * RAD, [sx, sy, sz] = prim.s, c = Math.cos(turn), s = Math.sin(turn);
  return [[-1, -1], [1, -1], [1, 1], [-1, 1]].map(([a, b]) => {
    const x = (a * sx) / 2, z = (b * sz) / 2;
    return [(prim.p[0] + x * c - z * s) * MM, (prim.p[1] + sy / 2 + lift) * MM, (prim.p[2] + x * s + z * c) * MM];
  });
}

/** The exact board (made from its .kicad_pcb, exact3d.js), with the same interface. */
function exactBoard(canvas, panel, solid, camera, sky) {
  let view = null, pending = null, gone = false;
  const ready = import('./exact3d.js').then(({ exactView }) => {
    if (gone) return;
    view = exactView(canvas, solid, { camera, panel, sky });
    if (pending) view.draw(pending);
    return view.ready;
  });
  return {
    get camera() { return view?.camera; },
    ready,
    now() { view?.now(); },
    draw(values) { if (view) view.draw(values); else pending = values; },
    hit(event) { return view ? view.hit(event) : null; },
    dispose() { gone = true; view?.dispose(); },
  };
}

/** A display module's own model file (displaymods.py): its meshes, fetched once an address. */
const models = new Map();
function modelOf(url) {
  if (!models.has(url)) {
    models.set(url, fetch(url).then((r) => r.json()).then((scene) => {
      if (scene.error) throw new Error(scene.error);
      return scene.meshes.map((part) => ({ ...part, decoded: meshOf(part.mesh) }));
    }));
    if (models.size > 24) models.delete(models.keys().next().value);
  }
  return models.get(url);
}

/** A view on a canvas: {draw(values), hit(event), dispose}. values: what shape n of the picture shows now,
 *  {lit: 0..1, color, angle (degrees), down, on, image}. */
export function boardView(canvas, panel, solid, { photo = true, camera = null, sky = ['#2a323c', '#15181b'] } = {}) {
  if (solid.exact) return exactBoard(canvas, panel, solid, camera, sky);
  const base = I();
  const reach = [0, 2].map((k) => [Math.min(...solid.shape.map((p) => p.p[k] - p.s[k] / 2)), Math.max(...solid.shape.map((p) => p.p[k] + p.s[k] / 2))]);      // with what hangs beside the board
  const spread = Math.hypot(...reach.map(([a, b]) => b - a));
  camera ??= Object.assign(cameraFor(solid.size), { yaw: 0.35, pitch: 0.95, target: [((reach[0][0] + reach[0][1]) / 2) * MM, 0.002, ((reach[1][0] + reach[1][1]) / 2) * MM], dist: Math.max(0.05, spread * MM * 1.12) });
  const fixed = [], live = [], coming = [];
  let values = {}, shown = null, last = null, gone = false;
  for (const prim of solid.shape) {
    if (prim.t === 'model') {                             // a module's model: its foot on the place of the piece
      const m = chain(S(MM, MM, MM), T(prim.p[0], prim.p[1] - prim.s[1] / 2, prim.p[2]), RY((prim.r?.[1] || 0) * RAD));
      coming.push(modelOf(prim.url).then((parts) => {
        // under: the painter (no WebGL) draws it before the glass and parts that lie on it
        for (const part of parts) fixed.push({ mesh: part.decoded, m, color: rgb(part.color), mat: part.metal ? 'metal' : undefined, bevel: 0, under: true, ...(part.alpha < 0.99 ? { alpha: part.alpha } : {}) });
        redraw();
      }).catch(() => { fixed.push(...primBodies([{ ...prim, t: 'box', c: '#3a3f46' }], base)); redraw(); }));
      continue;
    }
    if (prim.live !== undefined) { live.push(prim); continue; }
    fixed.push(...primBodies([prim], base).map((body) => ({ ...body, under: !!(prim.board || prim.under) })));
  }
  coming.push(artwork(panel, photo).then((art) => {
    const [w, h] = solid.board;
    if (!solid.bare) fixed.push({ quad: [[-w / 2, -h / 2], [w / 2, -h / 2], [w / 2, h / 2], [-w / 2, h / 2]].map(([x, z]) => [x * MM, 1.62 * MM, z * MM]), texture: art.canvas, under: true, lit: true });
    for (const prim of solid.shape) if (prim.skin && Math.abs(prim.p[0]) <= w / 2 && Math.abs(prim.p[2]) <= h / 2) fixed.push({ quad: top(prim), texture: cut(art, prim, solid.board), cells: Math.max(prim.s[0], prim.s[2]) > 25 ? 3 : 1, lit: true });
    redraw();
  }));

  const ready = Promise.all(coming);

  function moved(prim) {
    const v = values[prim.live] || {};
    if (prim.glow) {
      const lit = Math.max(0, Math.min(1, v.lit || 0));
      return lit > 0.03 ? { ...prim, c: v.color || '#ffffff', e: true } : prim;
    }
    if (prim.press && v.down) return { ...prim, p: [prim.p[0], prim.p[1] - prim.s[1] * 0.45, prim.p[2]] };
    if (prim.slide && v.on) { const a = -(prim.r?.[1] || 0) * RAD; return { ...prim, p: [prim.p[0] + prim.slide * Math.cos(a), prim.p[1], prim.p[2] + prim.slide * Math.sin(a)] }; }
    if (prim.dial) return { ...prim, m: true };
    return prim;
  }
  function bodies() {
    const out = [...fixed];
    for (const prim of live) {
      const v = values[prim.live] || {};
      out.push(...primBodies([moved(prim)], base, { value: prim.dial ? (v.angle || 0) * RAD : 0 }));
      if (prim.glow && v.lit > 0.03) {                    // its light on the board around it
        const c = rgb(hexOf(v.color)), r = 5 * MM, [x, , z] = prim.p.map((p) => p * MM);
        out.push({ quad: [[x - r, 0, z - r], [x + r, 0, z - r], [x + r, 0, z + r], [x - r, 0, z + r]].map((q) => [q[0], (prim.p[1] + prim.s[1] / 2 + 0.1) * MM, q[2]]), texture: halo(c), cells: 1 });
      }
      if (prim.screen && v.image) out.push({ quad: turnedQuad(top(prim, 0.03), panel.shapes[prim.live].rotate || 0), texture: v.image });
    }
    return out;
  }
  function redraw() {
    if (gone || shown) return;
    shown = requestAnimationFrame(() => { shown = null; now(); });
  }
  function now() {
    if (gone || !canvas.isConnected || !canvas.clientHeight) return;
    if (!camera.fitted) { camera.fitted = true; camera.dist *= Math.max(1, 1.15 / (canvas.clientWidth / canvas.clientHeight)); }
    last = paint(canvas, camera, bodies(), { sky });
  }
  orbit(canvas, camera, redraw, { min: 0.03, max: 1.5 });
  const watch = new ResizeObserver(redraw);
  watch.observe(canvas);
  return {
    camera,
    ready,
    now,
    draw(state) { values = state; redraw(); },
    /** The live part under the pointer: the number of its shape, or null. */
    hit(event) {
      if (!last) return null;
      const r = canvas.getBoundingClientRect(), x = event.clientX - r.left, y = event.clientY - r.top;
      let best = null;
      for (const prim of live) {
        const q = last.project(prim.p.map((p) => p * MM)), edge = last.project([prim.p[0] * MM + (Math.max(prim.s[0], prim.s[2]) / 2) * MM, prim.p[1] * MM, prim.p[2] * MM]);
        const far = Math.hypot(q.x - x, q.y - y), reach = Math.max(12, Math.hypot(edge.x - q.x, edge.y - q.y) * 1.15);
        if (far < reach && (!best || far < best.far)) best = { far, live: prim.live };
      }
      return best ? best.live : null;
    },
    dispose() { gone = true; watch.disconnect(); },
  };
}

const hexOf = (c) => { const m = /rgb\((\d+),\s*(\d+),\s*(\d+)\)/.exec(c || ''); return m ? `#${m.slice(1).map((v) => Number(v).toString(16).padStart(2, '0')).join('')}` : c || '#ffffff'; };
const turnedQuad = (q, turn) => { const k = ((4 - Math.round(turn / 90)) % 4 + 4) % 4; return q.map((_, n) => q[(n + k) % 4]); };

const halos = new Map();
function halo([r, g, b]) {
  const key = `${r},${g},${b}`;
  if (!halos.has(key)) {
    const canvas = document.createElement('canvas');
    canvas.width = canvas.height = 64;
    const ctx = canvas.getContext('2d'), glow = ctx.createRadialGradient(32, 32, 4, 32, 32, 32);
    glow.addColorStop(0, `rgba(${key},0.75)`); glow.addColorStop(1, `rgba(${key},0)`);
    ctx.fillStyle = glow; ctx.fillRect(0, 0, 64, 64);
    halos.set(key, canvas);
    if (halos.size > 64) halos.delete(halos.keys().next().value);
  }
  return halos.get(key);
}
