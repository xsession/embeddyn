// embeddyn Lab: how the lists of Add component look. Every part has a small picture (its 3-D shape, its circuit, its curve), and the
// lists have three views: cards, details (one line each) and large icons. The view is one choice for the library and for the
// start pages of all builders; it only changes the style (studio.css, .pv), so a list stays as it is, scrolled where it was.
//
// The 3-D shapes come from the server once (gui/partlooks.py): models of the 3-D body editor. A picture is drawn when it comes on
// the screen, one a frame, and kept.
import { extent, frames, pins, solve } from './bodymodel.js';
import { onMeshes, solidBodies } from './bodyshapes.js';
import { miniature } from './circuitsketch.js';
import { I, loadShapes, orbit, paint, shapes } from './render3d.js';
import { previewBodies } from './scene3d.js';
import { api, GLYPHS, nodeColor, state } from './store.js';

const h = (tag, attrs = {}, ...children) => {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) if (k.startsWith('on')) { if (v) e[k] = v; } else if (v !== undefined && v !== null && v !== false) e.setAttribute(k, v === true ? '' : v);
  e.append(...children.flat(Infinity).filter((c) => c !== null && c !== undefined && c !== false));
  return e;
};
const SKY = ['#e6edf3', '#b4c0cc'], WIDE = 264, HIGH = 198;

// -- the view -------------------------------------------------------------------------------------------------------------------
const VIEWS = [['cards', '▤', 'Cards', 'A small picture, the name and two lines about it'], ['list', '☰', 'Details', 'One line each: what it is, its pins, its values'], ['icons', '▦', 'Large icons', 'Large pictures with the name']];
const KEEP = 'lab-parts-view';
let view = 'cards';
try { view = localStorage.getItem(KEEP) || view; } catch { /* no storage: cards */ }
function choose(id) {
  view = VIEWS.some(([v]) => v === id) ? id : 'cards';
  document.documentElement.dataset.partsView = view;
  try { localStorage.setItem(KEEP, view); } catch { /* it holds until the window closes */ }
  for (const b of document.querySelectorAll('.pv-switch button')) b.setAttribute('aria-pressed', String(b.dataset.view === view));
}
choose(view);
/** The three buttons; all of them on the page say the same. */
export const viewSwitch = () => h('div', { class: 'pv-switch', role: 'group', 'aria-label': 'How the list looks' }, VIEWS.map(([id, sign, name, about]) =>
  h('button', { type: 'button', 'data-view': id, 'aria-pressed': String(view === id), title: about, onclick: () => choose(id) }, h('i', { 'aria-hidden': 'true' }, sign), name)));

// -- what a part looks like: {key, model} | {key, node} | {key, board} | {key, display} | {svg} -----------------------------------------
let known = null, asked = null;
const looks = () => (asked ??= api('partlooks').then((found) => (known = found)).catch((error) => { asked = null; throw error; }));
const named = (key) => ({ key: `look:${key}`, model: () => known.looks[key] || known.looks.box });
const print = (value) => { const text = JSON.stringify(value); let n = 7; for (let i = 0; i < text.length; i++) n = (n * 31 + text.charCodeAt(i)) | 0; return `${text.length}:${n}`; };
/** A 3-D model of one's own. */
export const lookOfModel = (model) => ({ key: `model:${print(model)}`, model: () => model });

/** A machine shows its mechanism; if it has none, the actuator in it. */
function lookOfSystem(doc, deep = 0) {
  let second = null;
  for (const m of doc?.members || []) {
    const inner = m.doc, part = state.partsById[m.part];
    if (inner?.kind === 'mechanism') return { key: `mechanism:${inner.name}:${doc.name}`, model: () => known.mechanisms[inner.name] || known.looks.machine };
    if (part?.made === 'mechanism') return lookOfPart(part);
    const below = deep < 4 ? inner?.kind === 'system' ? inner : part?.system : null;
    if (below) { const found = lookOfSystem(below, deep + 1); if (found.key.startsWith('m')) return found; if (!second && found.key !== 'look:machine') second = found; }
    if (['dish', 'radar_dish_round', 'array'].includes(part?.look)) return named(part.look);      // a radar is known by its antenna
    if (part?.category === 'Actuators' && part.look !== 'chip' && !['mover_tank', 'mover_brake'].includes(part.look)) second ||= named(part.look);
  }
  return second || named('machine');
}

export function lookOfPart(part) {
  if (!part) return named('box');
  if (part.body) return lookOfModel(part.body);
  const board = part.template?.options?.board;
  if (part.category === 'Dev boards' || part.board_file) return { key: `board:${board || part.id}`, board: board || part.id.replace(/^devboard_/, '') };
  if (part.module) return { key: `display:${part.module}`, display: part.module };
  if (part.kind === 'system') return lookOfSystem(part.system);
  if (part.kind === 'scene') return part.settings?.model ? lookOfModel(part.settings.model) : { key: `scene:${part.icon}:${print(part.settings)}`, node: part };
  return named(part.look || part.icon);
}

/** What a builder's start or saved document looks like. */
export function lookOfDoc(kind, doc) {
  const base = state.partsById[doc.base];
  if (doc.body?.solids) return lookOfModel(doc.body);
  if (kind === 'system') return lookOfSystem(doc);
  if (kind === 'mechanism') { const own = state.partsById[`made_${doc.id}`]; return own?.body ? lookOfModel(own.body) : { key: `mechanism:${doc.name}`, model: () => known.mechanisms[doc.name] || known.looks.gear }; }
  if (kind === 'version') return lookOfPart(base);
  if (kind === 'antenna') { const own = state.partsById[`made_${doc.id}`]; return own?.body ? lookOfModel(own.body) : { key: `antenna:${doc.antenna?.shape}`, model: () => known.antennas[doc.antenna?.shape] || known.looks.array }; }
  if (kind === 'detector') { const own = state.partsById[`made_${doc.id}`]; return own?.body ? lookOfModel(own.body) : { key: `detector:${doc.detector?.module}`, model: () => known.detectors[doc.detector?.module] || known.looks.array }; }
  if (['source', 'instrument', 'scene'].includes(kind)) return doc.settings?.model ? lookOfModel(doc.settings.model) : base ? lookOfPart({ ...base, settings: { ...base.settings, ...doc.settings } }) : named('box');
  if (kind === 'electrical') return doc.drawing?.parts?.length ? { svg: () => miniature(doc.drawing) } : named(doc.script ? 'terminal' : 'circuit');
  if (kind === 'environment') return { svg: () => curves(doc) };
  if (kind === 'thermal') return lookOfModel(warm(doc));
  if (kind === 'mechanical') return lookOfModel(turning(doc));
  return named(kind === 'bus' ? 'bus' : 'box');
}
const MOTION = { servo: 'mover_servo_sg90', stepper: 'mover_stepper_nema17', solenoid: 'mover_solenoid', bldc: 'motor_square', pmsm: 'mover_servo_400w', induction: 'mover_three_phase', erm: 'mover_vibration_coin', lra: 'mover_vibration_coin', ultrasonic: 'motor_ring' };
/** One of the actuator designer. */
export const lookOfActuator = ({ mode, type }) => named(type === 'linear' && mode !== 'solenoid' ? 'mover_linear_12v' : MOTION[mode] || 'mover_tt_gear');
export const lookOfBoard = (id) => ({ key: `board:${id}`, board: id });
export const lookOfDisplay = (id) => ({ key: `display:${id}`, display: id });
export const lookNamed = named;

// what has no shape of its own: made from its document
const solid = (id, shape, size, at, color, more = {}) => ({ id, shape, size, at, turn: [0, 0, 0], color, ...more });
const number = (v, fallback) => (Number.isFinite(Number(v)) && Number(v) > 0 ? Number(v) : fallback);
/** Bodies that turn on a shaft, or slide on a rail with springs between them: larger is heavier. */
function turning(doc) {
  const list = (doc.bodies || []).slice(0, 6), sizes = list.map((b) => Math.cbrt(number(b.inertia, 1))), most = Math.max(...sizes, 1e-9), solids = [];
  const slides = doc.motion === 'linear', step = 46, at = (k) => (k - (list.length - 1) / 2) * step;
  list.forEach((b, k) => {
    const d = 26 + 34 * (sizes[k] / most), color = ['#2f6fdf', '#e8872b', '#2f9e4f', '#8d5bd1', '#c9a24a', '#b3262e'][k];
    if (slides) solids.push(solid(`body_${k}`, 'box', [d * 0.7, d * 0.7, 40], [at(k) + 20, d * 0.35 + 8, 0], color, { finish: 'gloss' }));
    else solids.push(solid(`body_${k}`, 'cylinder', [d, 14, ''], [at(k), 36, 0], color, { turn: [0, 0, 90], finish: 'metal' }));
  });
  if (!slides) return { params: [], rules: [], joints: [], solids: [...solids, solid('shaft', 'cylinder', [7, step * list.length + 30, ''], [0, 36, 0], '#b9c0c8', { turn: [0, 0, 90], finish: 'metal' })] };
  const wall = at(0) - 46, coils = Array.from({ length: 6 }, (_, k) => solid(`coil_${k}`, 'tube', [16, 2.6, ''], [wall + 7 + k * 6.4, 26, 0], '#b9c0c8', { turn: [0, 0, 78], wall: 2, finish: 'metal' }));
  return { params: [], rules: [], joints: [], solids: [solid('rail', 'box', [step * list.length + 70, 7, 50], [-8, 3.5, 0], '#3a3f46'), solid('wall', 'box', [6, 58, 50], [wall, 29, 0], '#3a3f46'), ...coils, ...solids] };
}
/** Bodies on each other: the warmer the redder. */
function warm(doc) {
  const list = (doc.bodies || []).slice(0, 6), solids = [], colors = ['#d0342c', '#e8872b', '#f2c230', '#8fb7c9', '#6f9fc0', '#5a86ad'];
  let y = 0;
  [...list].reverse().forEach((b, n) => {
    const k = list.length - 1 - n, wide = 34 + 26 * n * -0.6 + (list.length - 1) * 16, high = 16 + 4 * (n === 0 ? 1 : 0);
    solids.push(solid(`body_${k}`, 'box', [Math.max(20, wide), high, Math.max(20, wide) * 0.8], [0, y + high / 2, 0], colors[k], { finish: 'gloss' }));
    y += high;
  });
  for (let k = 0; k < 3; k++) solids.push(solid(`ray_${k}`, 'cylinder', [3, 20, ''], [(k - 1) * 13, y + 16, 0], '#f0755b', { finish: 'glass' }));
  return { params: [], rules: [], joints: [], solids };
}
const NS = 'http://www.w3.org/2000/svg';
const COLORS = ['#1f77b4', '#d1495b', '#2f9e4f', '#b07d2b'];
/** The signals of an environment over the time. */
function curves(doc) {
  const svg = document.createElementNS(NS, 'svg'), list = (doc.signals || []).slice(0, 4), plain = (v, other = 0) => (Number.isFinite(Number(v)) ? Number(v) : other);
  svg.setAttribute('viewBox', '0 0 120 90');
  list.forEach((g, k) => {
    const end = g.shape === 'points' ? Math.max(...(g.points || [[1]]).map((p) => plain(p[0])), 1e-9) : 2 * plain(g.period, 1);
    const points = g.shape === 'points' ? (g.points || []).map((p) => [plain(p[0]) / end, plain(p[1])]) : Array.from({ length: 49 }, (_, i) => [i / 48, g.shape === 'sine' || !g.shape ? Math.sin((i / 24 + plain(g.phase) / 360) * 2 * Math.PI) : i % 24 < 12 ? 1 : 0]);
    const low = Math.min(0, ...points.map((p) => p[1])), high = Math.max(...points.map((p) => p[1]), low + 1e-9), tall = 74 / list.length, path = document.createElementNS(NS, 'path');
    path.setAttribute('d', `M${points.map(([x, y]) => `${(8 + 104 * x).toFixed(1)},${(8 + tall * (k + 1) - 5 - ((y - low) / (high - low)) * (tall - 10)).toFixed(1)}`).join('L')}`);
    path.setAttribute('fill', 'none'); path.setAttribute('stroke', COLORS[k]); path.setAttribute('stroke-width', 2.4); path.setAttribute('stroke-linejoin', 'round');
    svg.append(path);
  });
  return svg;
}

// -- drawing ------------------------------------------------------------------------------------------------------------------------
/** A camera from which all of a box (mm) is seen, as large as it goes. */
export function cameraOn({ low, high }, aspect, pitched = 0.42) {
  const mid = low.map((v, k) => (v + high[k]) / 2000), size = low.map((v, k) => (high[k] - v) / 1000);
  const camera = { yaw: -0.65, pitch: pitched, dist: Math.max(0.001, Math.hypot(...size)) * 1.6, target: mid };
  const s = Math.sin, c = Math.cos, { yaw, pitch } = camera, back = [c(pitch) * s(yaw), s(pitch), c(pitch) * c(yaw)], right = [c(yaw), 0, -s(yaw)], up = [-s(pitch) * s(yaw), c(pitch), -s(pitch) * c(yaw)];
  const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2], tan = Math.tan(0.45);
  let far = 0;
  for (let n = 0; n < 8; n++) { const p = size.map((v, k) => (n >> k & 1 ? v : -v) / 2); far = Math.max(far, dot(p, back) + Math.abs(dot(p, up)) / tan, dot(p, back) + Math.abs(dot(p, right)) / (tan * aspect)); }
  camera.dist = Math.max(0.002, far * 1.06);
  return camera;
}
const moving = new Set();                                            // called when a model file or a catalog shape has come
let heard = 0;
onMeshes(() => { clearTimeout(heard); heard = setTimeout(() => moving.forEach((f) => f()), 250); });

/** The bodies of a look, and the box around them; `values`: what stands on its pins. */
function scene(look, values = {}) {
  if (look.node) {
    const node = { id: 'picture', icon: look.node.icon, part: look.node.base || look.node.id, settings: { ...look.node.settings, x: 0, z: 0 }, ports: (look.node.ports || []).map((p) => ({ ...p })) };
    const bodies = previewBodies(node, values.value ?? 0.5), low = [Infinity, Infinity, Infinity], high = [-Infinity, -Infinity, -Infinity];
    for (const b of bodies) for (const [x, y, z] of b.quad || (b.mesh.v || b.mesh.positions || [])) {
      if (z === undefined) continue;
      const m = b.quad ? null : b.m, p = m ? [0, 1, 2].map((r) => m[r] * x + m[4 + r] * y + m[8 + r] * z + m[12 + r]) : [x, y, z];
      p.forEach((v, k) => { low[k] = Math.min(low[k], v * 1000); high[k] = Math.max(high[k], v * 1000); });
    }
    return { bodies, box: Number.isFinite(low[0]) ? { low, high } : { low: [-60, 0, -60], high: [60, 120, 60] }, waits: true, joints: [] };
  }
  const model = look.model(), solved = look.solved ??= solve(model);
  const pose = frames(solved, { ...model.shown, ...values });
  return { bodies: solidBodies(solved, pose, I()), box: extent(solved, model.shown ? pose : null), waits: solved.solids.some((s) => s.file || s.looks), joints: solved.joints.filter((j) => j.drive === 'pin') };
}

const done = new Map(), queue = [];                                  // key -> its picture (a canvas)
let working = false, bench = null;
/** A canvas off the screen of the size of a picture: paint() asks how large it is. */
const easel = () => { const canvas = h('canvas', { style: `position:fixed;left:-9999px;top:0;width:${WIDE}px;height:${HIGH}px;visibility:hidden`, 'aria-hidden': 'true' }); document.body.append(canvas); return canvas; };
const copied = (from) => { const to = document.createElement('canvas'); to.width = from.width; to.height = from.height; to.getContext('2d').drawImage(from, 0, 0); return to; };

async function solidOf(look) {
  if (look.board !== undefined) {
    const part = state.partsById[`devboard_${look.board}`];
    if (part && !part.panel) throw new Error('no picture of this board');      // the server has none either
  }
  if (look.board !== undefined) return { solid: await api(`board-3d?board=${encodeURIComponent(look.board)}`), panel: state.partsById[`devboard_${look.board}`]?.panel };
  const { doc } = await api(`display-module?id=${encodeURIComponent(look.display)}`), found = await api('displaymod/preview', { doc, id: look.display, upload: '' });
  return { solid: found.solid, panel: found.panel };
}
/** The board as it was measured or designed; without that data it is drawn as a board like others. */
async function boardOn(canvas, look, options = {}) {
  const [{ boardView }, { solid, panel }] = await Promise.all([import('./board3d.js'), solidOf(look)]);
  if (!solid || !panel) throw new Error('no picture of this board');
  return boardView(canvas, panel, solid, { photo: look.board !== undefined, sky: SKY, ...options });
}
const plainOf = (look) => named(look.board !== undefined ? 'board' : 'lcd');

async function draw(look) {
  if (look.board !== undefined || look.display !== undefined) {
    const canvas = easel();
    let view = null;
    try { view = await boardOn(canvas, look); await view.ready; view.now(); return copied(canvas); } catch { return await draw(plainOf(look)); } finally { view?.dispose(); canvas.remove(); }
  }
  if (!known) await looks();
  if (look.node?.icon === 'part' && !shapes()) await loadShapes();      // the catalogue has its shape
  bench ||= easel();
  const { bodies, box, waits } = scene(look);
  if (!paint(bench, cameraOn(box, WIDE / HIGH), bodies, { sky: SKY, fine: true })) throw new Error('nothing to draw on');
  if (waits && !look.again) {                                        // its files come later: drawn again then, on the same place
    look.again = () => { const kept = done.get(look.key); if (!kept || !document.contains(kept.last)) return; const { bodies: more, box: room } = scene(look); if (paint(bench, cameraOn(room, WIDE / HIGH), more, { sky: SKY, fine: true })) { kept.picture = copied(bench); kept.shown.forEach((c) => c.isConnected ? show(c, kept.picture) : kept.shown.delete(c)); } };
    moving.add(look.again);
  }
  return copied(bench);
}
function show(canvas, picture) { canvas.width = picture.width; canvas.height = picture.height; canvas.getContext('2d').drawImage(picture, 0, 0); canvas.parentElement?.classList.add('pv-drawn'); }
async function work() {
  if (working) return;
  working = true;
  while (queue.length) {
    const { canvas, look } = queue.pop();                            // the last asked for is what one looks at now
    if (!canvas.isConnected) { seen.observe(canvas); continue; }
    let kept = done.get(look.key);
    if (!kept) {
      try { kept = { picture: await draw(look), shown: new Set() }; } catch { kept = { picture: null, shown: new Set() }; if (!known) { canvas.parentElement?.classList.add('pv-none'); continue; } }
      done.set(look.key, kept);
      if (done.size > 500) done.delete(done.keys().next().value);
      await new Promise((resolve) => { const t = setTimeout(resolve, 60); requestAnimationFrame(() => { clearTimeout(t); resolve(); }); });
    }
    if (kept.picture) { show(canvas, kept.picture); kept.shown.add(canvas); kept.last = canvas; } else canvas.parentElement?.classList.add('pv-none');
  }
  working = false;
}
const lookFor = new WeakMap();
const seen = new IntersectionObserver((entries) => {
  for (const { isIntersecting, target } of [...entries].reverse()) if (isIntersecting) { seen.unobserve(target); queue.push({ canvas: target, look: lookFor.get(target) }); }
  work();
}, { rootMargin: '120px' });

/** The small picture of a look. Until it is drawn, and where it cannot be, the sign of the part stands there. */
export function thumbnail(look, { sign = '▢', color = '' } = {}) {
  const box = h('span', { class: 'pv-pic', 'aria-hidden': 'true' }, h('i', { style: color ? `color:${color}` : null }, sign));
  if (look?.svg) { try { box.append(look.svg()); box.classList.add('pv-drawn', 'pv-line'); } catch { /* the sign stays */ } return box; }
  if (!look) return box;
  const canvas = h('canvas');
  box.append(canvas);
  const kept = done.get(look.key);
  if (kept?.picture) { kept.shown.add(canvas); kept.last = canvas; show(canvas, kept.picture); box.classList.add('pv-drawn'); } else { lookFor.set(canvas, look); seen.observe(canvas); }
  return box;
}

// -- an entry of a list ---------------------------------------------------------------------------------------------------------------
/** One thing to choose. `facts`: short words that the detailed list has in columns. `actions`: buttons beside it (delete…). */
export function entry({ look, name, text = '', facts = [], sign, color, actions = [], attrs = {} }) {
  const main = h('button', { type: 'button', title: text || null, ...attrs, class: `pv-item ${attrs.class || ''}`.trim() }, thumbnail(look, { sign, color }), h('span', { class: 'pv-text' }, h('b', {}, name), h('small', {}, text)), facts.map((f) => h('em', { class: 'pv-fact' }, f || '')));
  return actions.length ? h('div', { class: 'pv-row' }, main, h('span', { class: 'pv-do' }, actions)) : main;
}
export const entries = (...children) => h('div', { class: 'pv' }, children);
export const signOf = (part) => ({ sign: GLYPHS[part.icon] || '▢', color: nodeColor(part) });

const NAMES = 21;
/** A part as the schematic draws it: a box with its name, `left` and `right` its pins as {name, unit?}. */
export function block(name, color, left, right, { most = 12, words = '' } = {}) {
  const rows = Math.min(most, Math.max(left.length, right.length)), high = 34 + rows * 17, svg = document.createElementNS(NS, 'svg');
  const put = (tag, attrs, text) => { const n = document.createElementNS(NS, tag); for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, v); if (text) n.textContent = text; svg.append(n); return n; };
  svg.setAttribute('viewBox', `0 0 280 ${high + 4}`); svg.setAttribute('role', 'img'); svg.setAttribute('aria-label', words || `${name}: ${left.length + right.length} pins`);
  put('rect', { x: 14, y: 2, width: 252, height: high, rx: 3, fill: '#fffef8', stroke: '#1d2b3a' });
  put('rect', { x: 14, y: 2, width: 252, height: 20, rx: 3, fill: color });
  put('text', { x: 22, y: 16, fill: '#fff', 'font-size': 11, 'font-weight': 600 }, name.slice(0, 38));
  const short = (p) => { const t = `${p.name.replace(/^preview\./, '')}${p.unit ? ` [${p.unit}]` : ''}`; return t.length > NAMES ? `${t.slice(0, NAMES - 1)}…` : t; };
  for (const [list, x, anchor, tx] of [[left, 14, 'start', 24], [right, 266, 'end', 256]]) list.slice(0, rows).forEach((p, i) => {
    const y = 34 + i * 17;
    put('circle', { cx: x, cy: y, r: 4, fill: '#fff', stroke: '#1d2b3a', 'stroke-width': 1.4 });
    put('text', { x: tx, y: y + 3.5, 'text-anchor': anchor, 'font-size': 10, fill: '#1d2b3a' }, short(p));
  });
  return svg;
}

// -- the large picture ----------------------------------------------------------------------------------------------------------------------
const large = new WeakMap();                                         // host -> what turns in it
/** The part in the round, in `host`: drag to look round it, the wheel to come nearer, a slider for each joint. */
export function picture(host, look) {
  large.get(host)?.stop();
  const mine = { stand() { clearTimeout(mine.later); mine.later = setTimeout(() => mine.draw?.(), 300); }, stop() { mine.gone = true; mine.view?.dispose(); moving.delete(mine.draw); mine.watch?.disconnect(); } }, tip = h('p', { class: 'ps-soft' }, 'Drag to look round it, turn the wheel to come nearer.');
  large.set(host, mine);
  if (look.svg) { host.replaceChildren(h('div', { class: 'pv-large pv-line' }, look.svg())); return; }
  const canvas = h('canvas', { class: 'pv-large', role: 'img', 'aria-label': 'The part in 3-D; drag to look round it' });
  host.replaceChildren(canvas, tip);
  const failed = (error) => { if (!mine.gone) host.replaceChildren(h('p', { class: 'ps-soft' }, `No picture: ${error.message}`)); };
  if (look.board !== undefined || look.display !== undefined) { boardOn(canvas, look).then((view) => { if (mine.gone) view.dispose(); else mine.view = view; }).catch(() => {
    if (mine.gone) return;
    picture(host, plainOf(look));
    host.append(h('p', { class: 'ps-soft' }, 'The shape of this one is not measured: this is a stand-in.'));
  }); return; }
  (known ? Promise.resolve() : looks()).then(() => {
    if (mine.gone) return;
    const values = {}, first = scene(look);
    let camera = null;
    mine.draw = () => {
      if (mine.gone || !canvas.clientWidth) return;
      const now = scene(look, values);
      if (!camera) { camera = cameraOn(now.box, canvas.clientWidth / canvas.clientHeight); orbit(canvas, camera, mine.draw, { min: camera.dist * 0.15, max: camera.dist * 5, under: true }); }
      paint(canvas, camera, now.bodies, { sky: SKY });
    };
    moving.add(mine.draw);
    mine.watch = new ResizeObserver(mine.draw); mine.watch.observe(canvas);
    const params = look.model ? pins(look.model()) : [];
    for (const j of first.joints.slice(0, 4)) {
      const reach = Math.max(...first.box.high.map((v, k) => v - first.box.low[k])), [low, high] = j.type === 'turn' ? [j.min ?? -180, j.max ?? 180] : [j.min ?? 0, j.max ?? (j.id === 'opening' ? 1000 : reach / 2)];
      if (params.length) host.append(h('label', { class: 'pv-move' }, h('span', {}, j.id.replace(/_/g, ' ')), h('input', { type: 'range', min: low, max: high, step: (high - low) / 200, value: Math.min(high, Math.max(low, 0)), 'aria-label': `Move ${j.id}`, oninput: (e) => { values[j.id] = Number(e.target.value); mine.draw(); mine.stand(); } })));
    }
    const still = look.node?.icon === 'part' && !shapes()?.[look.node.settings.component]?.shape.some((p) => p.m);
    if (look.node && !still && first.bodies.length && ['servo', 'motor', 'pendulum', 'part', 'linear', 'cart', 'bar', 'lamp'].includes(look.node.icon)) host.append(h('label', { class: 'pv-move' }, h('span', {}, 'its signal'), h('input', { type: 'range', min: look.node.icon === 'linear' || look.node.icon === 'lamp' ? 0 : -3.1, max: look.node.icon === 'linear' ? 0.1 : look.node.icon === 'lamp' ? 1 : 3.1, step: 0.005, value: 0.5, 'aria-label': 'Move it', oninput: (e) => { values.value = Number(e.target.value); mine.draw(); mine.stand(); } })));
    mine.draw();
  }).catch(failed);
}
/** The model a part has, to be edited: its own, or the one the Lab draws it with. */
export async function modelOf(part) {
  if (part.body) return structuredClone(part.body);
  if (!known) await looks();
  const found = known.looks[part.look];
  return found ? structuredClone(found) : null;
}
/** Can its 3-D shape be edited (partforms.js)? Boards and displays have the shape of their design. */
export const shaped = (part) => part.kind === 'instance' && lookOfPart(part).board === undefined && Boolean(part.look) && part.made !== 'mechanism';
