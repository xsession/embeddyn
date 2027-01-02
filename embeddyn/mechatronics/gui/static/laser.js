// embeddyn Lab: the Laser workspace (gui/laser.py, mechatronics/laser/). Draw or open what a laser cuts and engraves, set speed and power by colour,
// look at the way the head goes, save the G-code, or run the machine from here. The geometry is in lasergeo.js, the dialogs in laserkit.js.
import { askFields, askSure, askText } from './browse.js';
import { at, around, box, divided, drawnLine, ellipse, filled, inverse, joined, line, lines, MADE, nearest, ONE, outline, parts, polygon, reversed, scale, shift, times, turn } from './lasergeo.js';
import { toast } from './store.js';
import { $, ask, askRaw, cardWindow, choice, extraWindow, field, fontsOf, h, libraryWindow, lasts, n3, pool, save as saveFile, tick, trying } from './laserkit.js';

const active = () => $('ws-laser').classList.contains('active');
const canvas = $('ls-canvas'), ctx = canvas.getContext('2d');
const MODES = { line: 'Line', fill: 'Fill', offset: 'Offset fill', picture: 'Picture' };
const PALETTE = ['#e02b2b', '#1f5fe0', '#1a1a1a', '#1f9d4d', '#e07b00', '#8a3fd1', '#00959c', '#d6338a', '#8a6a3a', '#7a828a'];

let known = null, doc = null, name = '', dirty = false, sel = new Set(), past = [], ahead = [];
let view = { x: 0, y: 0, k: 2 }, mode = 'draw', tab = 'layers', tool = 'select', layer = 'cut', stepAt = 0;
let drag = null, pen = null, nodeAt = null, hover = null, snapAt = null, space = false, spin = null, measured = null, typed = '';
let plan = null, shade = null, clock = 0, playing = 0, speedUp = 4, jumps = true, planTurn = 0, found = [], looks = new Map(), clip = [], burnt = false;
let machine = { connected: false }, ports = [], logAt = 0, logs = [], polling = 0, jogStep = 10, jogSpeed = 50, light = 0, haste = 10;
let snaps = { grid: true, points: true }, grid = 5;

// -- the drawing and its changes -------------------------------------------------------------------------------------------------------------
const fresh = () => ({ name: '', sheet: { x: 0, y: 0, w: 300, h: 200 }, machine: { ...known.machine, ...JSON.parse(localStorage.getItem('embeddynLaserMachine') || '{}') }, shapes: [], layers: [
  { id: 'score', name: 'Score', colour: '#1f5fe0', output: true, steps: [{ ...known.step, speed: 50, power: 15 }] },
  { id: 'engrave', name: 'Engrave', colour: '#1a1a1a', output: true, steps: [{ ...known.step, mode: 'fill', speed: 150, power: 25 }] },
  { id: 'picture', name: 'Picture', colour: '#7a828a', output: true, steps: [{ ...known.step, mode: 'picture', speed: 150, power: 30, picture: { way: 'jarvis' } }] },
  { id: 'cut', name: 'Cut', colour: '#e02b2b', output: true, steps: [{ ...known.step, speed: 8, power: 80 }] }] });
const packed = () => pool.pack(doc);
function keep() { past.push(packed()); if (past.length > 120) past.shift(); ahead = []; }
function edit(work) { keep(); work(); changed(); }
function changed() { dirty = true; plan = null; shade = null; sel = new Set([...sel].filter((id) => doc.shapes.some((s) => s.id === id))); drawAll(); if (mode === 'preview') look(); }
function back(from, to) { if (!from.length || drag) return; to.push(packed()); doc = pool.unpack(from.pop()); pen = null; changed(); }
function show(next, called) { doc = next; delete doc.schema; doc.machine = { ...known.machine, ...doc.machine }; doc.sheet = { x: 0, y: 0, w: 300, h: 200, ...doc.sheet }; name = called; dirty = false; past = []; ahead = []; sel = new Set(); pen = null; plan = null; found = []; if (!doc.layers.some((q) => q.id === layer)) layer = doc.layers[0]?.id || ''; stepAt = 0; drawAll(); fit(); if (mode === 'preview') look(); }
const newId = () => { let n = doc.shapes.length + 1; const have = new Set(doc.shapes.map((s) => s.id)); while (have.has(`s${n}`)) n++; return `s${n}`; };
const layerOf = (s) => doc.layers.find((q) => q.id === s.layer);
const chosen = () => doc.shapes.filter((s) => sel.has(s.id));
const change = (s, values) => { const i = doc.shapes.findIndex((q) => q.id === s.id); doc.shapes[i] = { ...doc.shapes[i], ...values }; return doc.shapes[i]; };
function add(shape) { const made = { id: newId(), layer, m: [...ONE], ...shape }; doc.shapes.push(made); return made; }
const whole = (s) => (s.group ? doc.shapes.filter((q) => q.group === s.group) : [s]);
function layerFor(kind) { const want = { cut: ['line', 'cut'], score: ['line', 'score'], engrave: ['fill', 'engrave'], picture: ['picture', 'picture'] }[kind];
  let q = doc.layers.find((l) => l.id === want[1]) || doc.layers.find((l) => l.steps[0].mode === want[0] && new RegExp(kind, 'i').test(l.name));
  if (!q) { q = { ...fresh().layers.find((l) => l.id === want[1]) }; if (doc.layers.some((l) => l.id === q.id)) q.id = `${q.id}2`; doc.layers.push(q); } return q.id; }

// -- view -----------------------------------------------------------------------------------------------------------------------------------
const toScreen = (x, y) => [(x - view.x) * view.k, canvas.clientHeight - (y - view.y) * view.k];
const toSheet = (px, py) => [px / view.k + view.x, (canvas.clientHeight - py) / view.k + view.y];
function fit(what) {
  const b = what || { x: 0, y: 0, w: doc.machine.width, h: doc.machine.height }, w = canvas.clientWidth, t = canvas.clientHeight; if (!w || !t) return;
  const used = !what && doc.sheet.w ? { x: Math.min(0, doc.sheet.x), y: Math.min(0, doc.sheet.y), w: Math.max(doc.sheet.w, 20), h: Math.max(doc.sheet.h, 20) } : b;
  view.k = Math.min(200, Math.min((w - 70) / Math.max(used.w, 1), (t - 60) / Math.max(used.h, 1))); view.x = used.x + used.w / 2 - w / 2 / view.k; view.y = used.y + used.h / 2 - t / 2 / view.k; paint();
}
function zoom(f, px = canvas.clientWidth / 2, py = canvas.clientHeight / 2) { const [x, y] = toSheet(px, py); view.k = Math.max(0.05, Math.min(2000, view.k * f)); view.x = x - px / view.k; view.y = y - (canvas.clientHeight - py) / view.k; paint(); }

let waiting = 0;
function paint() { if (!waiting) waiting = requestAnimationFrame(() => { waiting = 0; if (doc && active()) render(); }); }
function gridStep() { let g = grid; while (g * view.k < 7) g *= g / grid === 1 || String(g / grid).startsWith('1') ? 5 : 2; return g; }
function render() {
  const dpr = devicePixelRatio || 1, w = canvas.clientWidth, t = canvas.clientHeight, css = getComputedStyle(canvas), pick = (v) => css.getPropertyValue(v).trim();
  if (canvas.width !== Math.round(w * dpr) || canvas.height !== Math.round(t * dpr)) { canvas.width = Math.round(w * dpr); canvas.height = Math.round(t * dpr); }
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0); ctx.fillStyle = pick('--ls-outside'); ctx.fillRect(0, 0, w, t);
  const [bx, by] = toScreen(0, doc.machine.height), [cx, cy] = toScreen(doc.machine.width, 0), rotary = doc.machine.rotary?.on;
  ctx.fillStyle = pick('--ls-bed'); ctx.fillRect(bx, by, cx - bx, cy - by);
  if (doc.sheet.w) { const [sx, sy] = toScreen(doc.sheet.x, doc.sheet.y + doc.sheet.h); ctx.fillStyle = pick('--ls-sheet'); ctx.fillRect(sx, sy, doc.sheet.w * view.k, doc.sheet.h * view.k); }
  const g = gridStep(), [x0, y0] = toSheet(Math.max(0, bx), Math.min(t, cy)), [x1, y1] = toSheet(Math.min(w, cx), Math.max(0, by));
  for (const [step, color] of [[g, pick('--ls-grid')], [g * 10, pick('--ls-grid10')]]) { ctx.strokeStyle = color; ctx.lineWidth = 1; ctx.beginPath();
    for (let x = Math.ceil(x0 / step) * step; x <= x1 + 1e-9; x += step) { const [p] = toScreen(x, 0); ctx.moveTo(Math.round(p) + .5, Math.max(0, by)); ctx.lineTo(Math.round(p) + .5, Math.min(t, cy)); }
    for (let y = Math.ceil(y0 / step) * step; y <= y1 + 1e-9; y += step) { const [, p] = toScreen(0, y); ctx.moveTo(Math.max(0, bx), Math.round(p) + .5); ctx.lineTo(Math.min(w, cx), Math.round(p) + .5); } ctx.stroke(); }
  ctx.strokeStyle = pick('--ls-edge'); ctx.strokeRect(bx, by, cx - bx, cy - by);
  if (!rotary) { const z = doc.machine.zero || 'front-left', [zx, zy] = toScreen(z.endsWith('right') ? doc.machine.width : 0, z.startsWith('rear') ? doc.machine.height : 0); ctx.fillStyle = pick('--ls-zero'); ctx.beginPath(); ctx.arc(zx, zy, 5, 0, 7); ctx.fill(); }
  const view6 = [dpr * view.k, 0, 0, -dpr * view.k, -view.x * view.k * dpr, (t + view.y * view.k) * dpr];
  ctx.setTransform(...view6);
  if (mode === 'preview') preview(view6, dpr); else for (const s of doc.shapes) one(s);
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  if (mode === 'draw') { marks(pick); rulers(w, t, pick); } else if (mode === 'machine') { rulers(w, t, pick); head(pick); } else rulers(w, t, pick);
}
function one(s) {
  if (s.hidden) return;
  const q = layerOf(s), path = outline(s), px = 1 / view.k;
  if (s.picture) { const img = pictureOf(s); ctx.save(); ctx.transform(...s.m); ctx.transform(1, 0, 0, -1, 0, s.picture.h); if (img) ctx.drawImage(img, 0, 0, s.picture.w, s.picture.h); else { ctx.fillStyle = '#bbb'; ctx.fillRect(0, 0, s.picture.w, s.picture.h); } ctx.restore(); return; }
  ctx.globalAlpha = q?.output === false ? 0.3 : 1; ctx.strokeStyle = ctx.fillStyle = q?.colour || '#000';
  if (q?.steps.some((t) => t.mode === 'fill' || t.mode === 'offset')) { ctx.globalAlpha *= 0.55; ctx.fill(filled(s), 'evenodd'); ctx.globalAlpha = q.output === false ? 0.3 : 1; }
  ctx.lineWidth = (sel.has(s.id) ? 2.2 : 1.3) * px; ctx.stroke(path); ctx.globalAlpha = 1;
  for (const [x, y] of s.tabs || []) { const p = at(s.m, x, y); ctx.fillStyle = '#ffb000'; ctx.fillRect(p[0] - 3.5 * px, p[1] - 3.5 * px, 7 * px, 7 * px); }
}
function pictureOf(s) {
  const step = layerOf(s)?.steps.find((t) => t.mode === 'picture') || {}, key = burnt ? `b${pool.key(s.picture.data)}|${JSON.stringify([s.picture.w, s.picture.h, s.picture.how, step.interval, step.picture])}` : pool.key(s.picture.data);
  let held = looks.get(key); if (held) return held.ready ? held.img : held.before;
  const img = new Image(); held = { img, ready: false, before: looks.get(pool.key(s.picture.data))?.img }; looks.set(key, held); if (looks.size > 60) looks.delete(looks.keys().next().value);
  img.onload = () => { held.ready = true; paint(); };
  if (burnt) askRaw('picture', { picture: s.picture, step }).then((data) => { img.src = URL.createObjectURL(new Blob([data], { type: 'image/png' })); }).catch((e) => toast(e.message, true)); else img.src = s.picture.data;
  return held.before;
}
function rulers(w, t, pick) {
  ctx.fillStyle = pick('--panel'); ctx.fillRect(0, t - 18, w, 18); ctx.fillRect(0, 0, 30, t); ctx.fillStyle = pick('--muted'); ctx.strokeStyle = pick('--line'); ctx.font = '10px sans-serif'; ctx.lineWidth = 1;
  let g = 1; while (g * view.k < 46) g *= { 1: 2, 2: 2.5, 5: 2 }[String(g).replace(/0|\./g, '')[0]] || 2; while (g * view.k > 120 && g > 0.01) g /= 2;
  const [x0, y0] = toSheet(30, t - 18), [x1, y1] = toSheet(w, 0), say = (v) => String(+v.toFixed(3)); ctx.beginPath(); ctx.textAlign = 'center';
  for (let x = Math.ceil(x0 / g) * g; x < x1; x += g) { const [p] = toScreen(x, 0); ctx.moveTo(p, t - 18); ctx.lineTo(p, t - 13); ctx.fillText(say(x), p, t - 3); }
  ctx.textAlign = 'right'; for (let y = Math.ceil(y0 / g) * g; y < y1; y += g) { const [, p] = toScreen(0, y); ctx.moveTo(30, p); ctx.lineTo(25, p); ctx.fillText(say(y), 24, p + 3); } ctx.stroke(); ctx.textAlign = 'left';
}
/** What lies over the drawing: the frame of what is chosen, nodes, snapping, the line that is being drawn. */
function marks(pick) {
  const accent = pick('--ls-pick'), rows = chosen(); ctx.lineWidth = 1;
  if (rows.length && tool === 'select') {
    const b = box(rows); if (b) { const [x, y] = toScreen(b.x, b.y + b.h), w = b.w * view.k, t = b.h * view.k; ctx.strokeStyle = accent; ctx.setLineDash([4, 3]); ctx.strokeRect(x, y, w, t); ctx.setLineDash([]);
      if (!drag) for (const q of handles(b)) { ctx.fillStyle = '#fff'; ctx.beginPath(); if (q.turn) ctx.arc(q.px, q.py, 5, 0, 7); else ctx.rect(q.px - 4, q.py - 4, 8, 8); ctx.fill(); ctx.stroke(); } }
  }
  if (tool === 'node' && rows.length === 1 && !rows[0].picture) for (const [k, p] of rows[0].paths.entries()) p.nodes.forEach((n, i) => {
    const here = nodeAt && nodeAt.path === k && nodeAt.node === i, [x, y] = toScreen(...at(rows[0].m, n[0], n[1]));
    if (here) for (const j of [2, 4]) if (n[j] !== n[0] || n[j + 1] !== n[1]) { const [hx, hy] = toScreen(...at(rows[0].m, n[j], n[j + 1])); ctx.strokeStyle = accent; ctx.beginPath(); ctx.moveTo(x, y); ctx.lineTo(hx, hy); ctx.stroke(); ctx.fillStyle = accent; ctx.beginPath(); ctx.arc(hx, hy, 4, 0, 7); ctx.fill(); }
    ctx.fillStyle = here ? accent : '#fff'; ctx.strokeStyle = accent; ctx.fillRect(x - 3.5, y - 3.5, 7, 7); ctx.strokeRect(x - 3.5, y - 3.5, 7, 7); });
  if (drag?.kind === 'area') { const [x0, y0] = toScreen(...drag.from), [x1, y1] = toScreen(...drag.to), cross = x1 < x0; ctx.strokeStyle = accent; ctx.fillStyle = cross ? 'rgba(40,170,90,.13)' : 'rgba(40,110,230,.13)'; if (cross) ctx.setLineDash([5, 3]); ctx.fillRect(x0, y0, x1 - x0, y1 - y0); ctx.strokeRect(x0, y0, x1 - x0, y1 - y0); ctx.setLineDash([]); }
  if (pen || drag?.draft) { const draft = drag?.draft || { m: ONE, paths: [{ closed: false, nodes: [...pen.nodes, ...(hover && !drag ? [[...hover, ...hover, ...hover]] : [])] }] }; const dpr = devicePixelRatio || 1; ctx.save(); ctx.setTransform(dpr * view.k, 0, 0, -dpr * view.k, -view.x * view.k * dpr, (canvas.clientHeight + view.y * view.k) * dpr); ctx.lineWidth = 1.6 / view.k; ctx.strokeStyle = doc.layers.find((q) => q.id === layer)?.colour || accent; ctx.stroke(outline(draft)); ctx.restore();
    if (pen) for (const n of pen.nodes) { const [x, y] = toScreen(n[0], n[1]); ctx.fillStyle = accent; ctx.fillRect(x - 3, y - 3, 6, 6); } }
  if (measured) { const [a, b] = measured, [x0, y0] = toScreen(...a), [x1, y1] = toScreen(...b); ctx.strokeStyle = accent; ctx.beginPath(); ctx.moveTo(x0, y0); ctx.lineTo(x1, y1); ctx.stroke(); note(`${n3(Math.hypot(b[0] - a[0], b[1] - a[1]))} mm   ${n3(Math.atan2(b[1] - a[1], b[0] - a[0]) * 180 / Math.PI)}°   Δ ${n3(b[0] - a[0])}, ${n3(b[1] - a[1])}`, (x0 + x1) / 2, (y0 + y1) / 2, pick); }
  if (drag?.said) note(drag.said, ...toScreen(...(hover || [0, 0])), pick);
  if (snapAt) { const [x, y] = toScreen(...snapAt.p); ctx.strokeStyle = '#e07b00'; ctx.lineWidth = 2; ctx.strokeRect(x - 5, y - 5, 10, 10); }
  if (found.length && tab === 'check') for (const c of found) if (c.at) { const [x, y] = toScreen(...c.at); ctx.strokeStyle = c.level === 'note' ? '#1f5fe0' : '#d6338a'; ctx.lineWidth = 2; ctx.beginPath(); ctx.arc(x, y, 9, 0, 7); ctx.stroke(); }
}
function note(text, x, y, pick) { ctx.font = '12px sans-serif'; const w = ctx.measureText(text).width + 12; ctx.fillStyle = pick('--panel'); ctx.fillRect(x + 12, y - 28, w, 20); ctx.fillStyle = pick('--text'); ctx.fillText(text, x + 18, y - 14); }
function handles(b) { const [x, y] = toScreen(b.x, b.y + b.h), w = b.w * view.k, t = b.h * view.k, made = []; for (const i of [0, 1, 2]) for (const j of [0, 1, 2]) if ((i !== 1 || j !== 1) && (i !== 1 || w > 26) && (j !== 1 || t > 26)) made.push({ i, j, px: x + w * i / 2, py: y + t * (2 - j) / 2 }); made.push({ turn: true, px: x + w / 2, py: y - 22 }); return made; }

// -- the way of the head --------------------------------------------------------------------------------------------------------------------
async function look() {
  const mine = ++planTurn, sent = pool.plain(doc); $('ls-said').textContent = 'working out the way of the head…';
  try { const data = await askRaw('paths', { design: sent }); if (mine !== planTurn) return; const size = new DataView(data).getUint32(0, true), info = JSON.parse(new TextDecoder().decode(new Uint8Array(data, 4, size))); plan = { ...info, rows: new Float32Array(data, 4 + size) }; shade = null; clock = plan.sums.time; $('ls-said').textContent = ''; checkAll().then(() => { if (mode === 'preview') side(); }, () => {}); }
  catch (e) { if (mine !== planTurn) return; plan = null; $('ls-said').textContent = e.message; }
  side(); playBar(); paint();
}
/** All runs up to now as a few paths by colour. What is complete is kept as a picture's worth of paths. */
function preview(view6) {
  if (!plan) return; const r = plan.rows, px = 1 / view.k, most = Math.max(1, ...doc.layers.flatMap((q) => q.steps.map((t) => +t.power || 0)));
  const sets = new Map(), jump = new Path2D(), done = clock >= plan.sums.time - 1e-9; let last = null;
  if (shade && done) { for (const [key, path] of shade.sets) strokes(key, path, px); if (jumps) travel(shade.jump, px); return; }
  for (const [first, count, l] of plan.spans) {
    if (!done && r[first * 4 + 3] - 1e-9 > clock) { if (last) { const end = [r[first * 4], r[first * 4 + 1]], from = last[2], k = Math.max(0, Math.min(1, (clock - from) / Math.max(1e-9, r[first * 4 + 3] - from))); spin = [last[0] + (end[0] - last[0]) * k, last[1] + (end[1] - last[1]) * k]; } break; }
    if (last) { jump.moveTo(last[0], last[1]); jump.lineTo(r[first * 4], r[first * 4 + 1]); }
    for (let i = first + 1; i < first + count; i++) {
      const a = (i - 1) * 4, b = i * 4, p = r[b + 2]; let x = r[b], y = r[b + 1]; const part = r[b + 3] > clock && !done; if (part) { const k = (clock - r[a + 3]) / Math.max(1e-9, r[b + 3] - r[a + 3]); x = r[a] + (x - r[a]) * k; y = r[a + 1] + (y - r[a + 1]) * k; }
      if (p > 0) { const key = `${l}|${Math.ceil(p / most * 8)}`; let path = sets.get(key); if (!path) sets.set(key, path = { p: new Path2D(), x: NaN, y: NaN }); if (path.x !== r[a] || path.y !== r[a + 1]) path.p.moveTo(r[a], r[a + 1]); path.p.lineTo(x, y); path.x = x; path.y = y; } else { jump.moveTo(r[a], r[a + 1]); jump.lineTo(x, y); }
      spin = [x, y]; last = [x, y, r[b + 3]]; if (part) { last = null; break; }
    }
    if (!last) break;
  }
  const kept = [...sets].map(([k, v]) => [k, v.p]); if (done) shade = { sets: kept, jump };
  for (const [key, path] of kept) strokes(key, path, px); if (jumps) travel(jump, px);
  if (!done && spin) { ctx.fillStyle = '#ff2a00'; ctx.beginPath(); ctx.arc(spin[0], spin[1], 4 * px, 0, 7); ctx.fill(); }
}
function strokes(key, path, px) { const [l, p] = key.split('|').map(Number), q = doc.layers.find((z) => z.id === plan.layers[l]), gap = q?.steps.some((t) => t.mode !== 'line') ? Math.max(...q.steps.map((t) => +t.interval || 0.1)) * 0.9 : 0; ctx.globalAlpha = 0.45 + 0.55 * p / 8; ctx.strokeStyle = q?.colour || '#000'; ctx.lineWidth = Math.max(gap, 1.1 * px); ctx.stroke(path); ctx.globalAlpha = 1; }
function travel(path, px) { ctx.strokeStyle = '#2aa35a'; ctx.globalAlpha = 0.45; ctx.lineWidth = 0.7 * px; ctx.stroke(path); ctx.globalAlpha = 1; }
function playBar() { const bar = $('ls-play'); bar.hidden = mode !== 'preview'; if (!plan) { $('ls-time').textContent = ''; return; } const r = $('ls-clock'); r.max = plan.sums.time; r.step = Math.max(plan.sums.time / 2000, 0.001); r.value = clock; $('ls-time').textContent = `${lasts(clock)} of ${lasts(plan.sums.time)}`; $('ls-run').textContent = playing ? '❚❚' : '▶'; $('ls-run').title = playing ? 'Halt' : 'Play'; }
function play() { if (playing) { cancelAnimationFrame(playing); playing = 0; playBar(); return; } if (!plan) return; if (clock >= plan.sums.time - 1e-6) clock = 0; let was = performance.now();
  const go = (now) => { clock = Math.min(plan?.sums.time ?? 0, clock + (now - was) / 1000 * speedUp); was = now; playing = clock >= (plan?.sums.time ?? 0) || mode !== 'preview' || !active() ? 0 : requestAnimationFrame(go); render(); playBar(); }; playing = requestAnimationFrame(go); playBar(); }
function head(pick) { if (!machine.connected) return; const [mx, my] = machine.at, z = doc.machine.zero || 'front-left', x = z.endsWith('right') ? doc.machine.width - mx : mx, y = z.startsWith('rear') ? doc.machine.height - my : my, [px, py] = toScreen(x, y); ctx.strokeStyle = machine.power > 0 ? '#ff2a00' : pick('--ls-pick'); ctx.lineWidth = 2; ctx.beginPath(); ctx.arc(px, py, 7, 0, 7); ctx.moveTo(px - 13, py); ctx.lineTo(px + 13, py); ctx.moveTo(px, py - 13); ctx.lineTo(px, py + 13); ctx.stroke(); }

// -- the mouse -------------------------------------------------------------------------------------------------------------------------------
const wide = () => 6 / view.k;
function under(x, y) {                                               // the uppermost shape here; what is only an outline is met on its line
  const px = 1 / view.k; ctx.setTransform(1, 0, 0, 1, 0, 0); ctx.lineWidth = 9 * px;
  const open = doc.shapes.filter((s) => !s.hidden && !s.locked).reverse();
  return open.find((s) => !s.picture && ctx.isPointInStroke(outline(s), x, y)) || open.find((s) => (s.picture || layerOf(s)?.steps.some((t) => t.mode !== 'line')) && ctx.isPointInPath(outline(s), x, y, 'evenodd')) || open.find((s) => sel.has(s.id) && ctx.isPointInPath(outline(s), x, y)) || null;
}
function snap(x, y, e, skip = new Set()) {
  snapAt = null; if (e.altKey) return [x, y]; const reach = 9 / view.k; let best = reach, hit = null;
  const test = (px, py) => { const far = Math.hypot(px - x, py - y); if (far < best) { best = far; hit = [px, py]; } };
  if (snaps.points) {
    for (const s of doc.shapes) { if (s.hidden || skip.has(s.id)) continue; const b = box([s]); if (!b || x < b.x - reach || x > b.x + b.w + reach || y < b.y - reach || y > b.y + b.h + reach) continue; test(b.x + b.w / 2, b.y + b.h / 2);
      if (!s.picture) { let n = 0; for (const p of s.paths) for (const [i, q] of p.nodes.entries()) { if (++n > 3000) break; test(...at(s.m, q[0], q[1])); const r = p.nodes[i + 1] || (p.closed ? p.nodes[0] : null); if (r && q[4] === q[0] && q[5] === q[1] && r[2] === r[0] && r[3] === r[1]) test(...at(s.m, (q[0] + r[0]) / 2, (q[1] + r[1]) / 2)); } } }
    const { x: sx, y: sy, w, h: sh } = doc.sheet; for (const i of [0, .5, 1]) for (const j of [0, .5, 1]) test(sx + w * i, sy + sh * j);
    if (pen) test(pen.nodes[0][0], pen.nodes[0][1]);
  }
  if (hit) { snapAt = { p: hit }; return hit; }
  if (snaps.grid) { const g = Math.min(gridStep(), grid); return [Math.round(x / g) * g, Math.round(y / g) * g]; }
  return [x, y];
}
const spot = (e) => { const r = canvas.getBoundingClientRect(); return [e.clientX - r.left, e.clientY - r.top]; };
const straight = (from, p, e) => { if (!e.shiftKey) return p; const d = Math.hypot(p[0] - from[0], p[1] - from[1]), a = Math.round(Math.atan2(p[1] - from[1], p[0] - from[0]) / (Math.PI / 12)) * Math.PI / 12; return [from[0] + d * Math.cos(a), from[1] + d * Math.sin(a)]; };
const DRAWS = { rectangle: 'Rectangle', ellipse: 'Ellipse', polygon: 'Polygon', star: 'Star', slot: 'Slot' };

canvas.onpointerdown = (e) => {
  canvas.focus(); const [px, py] = spot(e), [x, y] = toSheet(px, py); if (e.button === 1 || e.button === 2 && !pen || space) { canvas.setPointerCapture(e.pointerId); drag = { kind: 'pan', px, py, view: { ...view } }; return; }
  if (e.button === 2) { finish(false); return; }
  if (e.button || mode !== 'draw') return; canvas.setPointerCapture(e.pointerId); const p = snap(x, y, e);
  if (tool === 'select') {
    const b = sel.size ? box(chosen()) : null, grip = b && handles(b).find((q) => Math.hypot(q.px - px, q.py - py) < 9);
    if (grip && chosen().some((s) => !s.locked)) { drag = { kind: grip.turn ? 'turn' : 'size', grip, box: b, shapes: chosen().filter((s) => !s.locked), before: packed(), from: [x, y] }; return; }
    const hit = under(x, y);
    if (!hit) { drag = { kind: 'area', from: [x, y], to: [x, y], more: e.shiftKey, had: new Set(sel) }; if (!e.shiftKey) { sel = new Set(); side(); } paint(); return; }
    const ids = whole(hit).map((s) => s.id);
    if (e.shiftKey) { const have = sel.has(hit.id); ids.forEach((id) => (have ? sel.delete(id) : sel.add(id))); } else if (!sel.has(hit.id)) sel = new Set(ids);
    if (!e.shiftKey && hit.layer !== layer) { layer = hit.layer; stepAt = 0; }
    side(); palette(); paint(); if (sel.has(hit.id)) drag = { kind: 'move', from: [x, y], corner: box(chosen()), shapes: chosen().filter((s) => !s.locked), before: packed(), moved: false };
  } else if (tool === 'node') {
    const s = chosen()[0], grab = s && !s.picture && gripOf(s, x, y);
    if (grab) { nodeAt = { path: grab.path, node: grab.node }; drag = { kind: 'node', grab, shape: s, before: packed(), moved: false }; side(); paint(); return; }
    const hit = under(x, y); nodeAt = null; sel = new Set(hit ? [hit.id] : []); side(); paint();
  } else if (tool === 'pen') {
    if (pen && pen.nodes.length > 1 && Math.hypot(p[0] - pen.nodes[0][0], p[1] - pen.nodes[0][1]) < wide()) { finish(true); return; }
    const q = pen ? straight(pen.nodes[pen.nodes.length - 1], p, e) : p; pen ||= { nodes: [] }; pen.nodes.push([...q, ...q, ...q]); drag = { kind: 'bend', node: pen.nodes[pen.nodes.length - 1] }; paint();
  } else if (tool === 'free') drag = { kind: 'free', points: [[x, y]], draft: { m: ONE, paths: [line([[x, y]])] } };
  else if (DRAWS[tool]) drag = { kind: 'shape', from: p };
  else if (tool === 'measure') { measured = [p, p]; drag = { kind: 'measure' }; }
  else if (tool === 'text') { tool = 'select'; trying(newText)(p); toolsBar(); }
  else if (tool === 'tab') trying(putTab)(x, y);
  else if (tool === 'start') { tool = 'select'; toolsBar(); }
};
canvas.onpointermove = (e) => {
  const [px, py] = spot(e), [x, y] = toSheet(px, py); $('ls-at').textContent = `${x.toFixed(2)}, ${y.toFixed(2)} mm`;
  if (!drag) { if (mode === 'draw') { hover = ['select', 'node', 'tab'].includes(tool) ? [x, y] : snap(x, y, e); if (pen) hover = straight(pen.nodes[pen.nodes.length - 1], hover, e); if (!['select', 'node'].includes(tool)) paint(); cursor(px, py, x, y); } return; }
  const d = drag;
  if (d.kind === 'pan') { view.x = d.view.x - (px - d.px) / view.k; view.y = d.view.y + (py - d.py) / view.k; paint(); return; }
  if (d.kind === 'area') { d.to = [x, y]; paint(); return; }
  if (d.kind === 'bend') { const n = d.node, q = snap(x, y, e); if (Math.hypot(q[0] - n[0], q[1] - n[1]) > wide()) { n[4] = q[0]; n[5] = q[1]; n[2] = 2 * n[0] - q[0]; n[3] = 2 * n[1] - q[1]; } pen.nodes[pen.nodes.length - 1] = [...n]; d.node = pen.nodes[pen.nodes.length - 1]; paint(); return; }
  if (d.kind === 'free') { const l = d.points[d.points.length - 1]; if (Math.hypot(l[0] - x, l[1] - y) * view.k > 2) { d.points.push([x, y]); d.draft = { m: ONE, paths: [line(d.points)] }; paint(); } return; }
  const skip = new Set((d.shapes || (d.shape ? [d.shape] : [])).map((s) => s.id));
  if (d.kind === 'measure') { measured[1] = straight(measured[0], snap(x, y, e), e); hover = measured[1]; paint(); return; }
  if (d.kind === 'shape') {
    const p = snap(x, y, e); let w = p[0] - d.from[0], t = p[1] - d.from[1]; if (e.shiftKey || tool === 'polygon' || tool === 'star') { const m = Math.max(Math.abs(w), Math.abs(t)); w = m * (Math.sign(w) || 1); t = m * (Math.sign(t) || 1); } const mid = e.ctrlKey || e.metaKey;
    d.w = Math.abs(w) * (mid ? 2 : 1); d.h = Math.abs(t) * (mid ? 2 : 1); d.at = mid ? d.from : [d.from[0] + w / 2, d.from[1] + t / 2]; d.draft = d.w && d.h ? { m: shift(...d.at), paths: pathsFor(tool, d.w, d.h) } : null; d.said = `${n3(d.w)} × ${n3(d.h)} mm`; hover = [x, y]; paint(); return; }
  if (d.kind === 'move') {
    if (!d.moved && Math.hypot(x - d.from[0], y - d.from[1]) * view.k < 4) return; d.moved = true;
    let dx = x - d.from[0], dy = y - d.from[1]; if (e.shiftKey) { if (Math.abs(dx) > Math.abs(dy)) dy = 0; else dx = 0; }
    if (!e.altKey) [dx, dy] = snapBox(d.corner, dx, dy, e, skip); d.said = `Δ ${n3(dx)}, ${n3(dy)}`; for (const s of d.shapes) change(s, { m: times(shift(dx, dy), s.m) }); hover = [x, y]; plan = null; paint(); return; }
  if (d.kind === 'size') {
    const { grip: q, box: b } = d, ax = q.i === 0 ? b.x + b.w : b.x, ay = q.j === 0 ? b.y + b.h : b.y, p = snap(x, y, e, skip); let kx = q.i === 1 || !b.w ? 1 : (p[0] - ax) / ((q.i === 0 ? -1 : 1) * b.w), ky = q.j === 1 || !b.h ? 1 : (p[1] - ay) / ((q.j === 0 ? -1 : 1) * b.h);
    if (q.i !== 1 && q.j !== 1 && !e.shiftKey) { const k = Math.max(Math.abs(kx), Math.abs(ky)); kx = k * (Math.sign(kx) || 1); ky = k * (Math.sign(ky) || 1); } const fx = e.ctrlKey ? b.x + b.w / 2 : ax, fy = e.ctrlKey ? b.y + b.h / 2 : ay; if (Math.abs(kx) * b.w < 1e-3 && b.w || Math.abs(ky) * b.h < 1e-3 && b.h) return;
    for (const s of d.shapes) change(s, { m: times(scale(kx, ky, fx, fy), s.m) }); d.moved = true; d.said = `${n3(Math.abs(kx) * b.w)} × ${n3(Math.abs(ky) * b.h)} mm`; hover = [x, y]; paint(); return; }
  if (d.kind === 'turn') { const cx = d.box.x + d.box.w / 2, cy = d.box.y + d.box.h / 2; let a = Math.atan2(y - cy, x - cx) - Math.PI / 2; if (!e.altKey) a = Math.round(a / (Math.PI / (e.shiftKey ? 12 : 180))) * Math.PI / (e.shiftKey ? 12 : 180); for (const s of d.shapes) change(s, { m: times(turn(a, cx, cy), s.m) }); d.moved = true; d.said = `${n3(a * 180 / Math.PI)}°`; hover = [x, y]; paint(); return; }
  if (d.kind === 'node') {
    const s = d.shape, g = d.grab, p = at(inverse(s.m), ...snap(x, y, e, skip)), paths = s.paths.map((q, k) => (k === g.path ? { ...q, nodes: q.nodes.map((n, i) => (i === g.node ? [...n] : n)) } : q)), n = paths[g.path].nodes[g.node];
    if (!g.grip) { const dx = p[0] - n[0], dy = p[1] - n[1]; for (const j of [0, 2, 4]) { n[j] += dx; n[j + 1] += dy; } } else { n[g.grip] = p[0]; n[g.grip + 1] = p[1]; const o = 6 - g.grip, far = Math.hypot(n[o] - n[0], n[o + 1] - n[1]), d0 = Math.hypot(p[0] - n[0], p[1] - n[1]); if (far > 1e-9 && d0 > 1e-9 && g.smooth && !e.ctrlKey) { n[o] = n[0] - (p[0] - n[0]) / d0 * far; n[o + 1] = n[1] - (p[1] - n[1]) / d0 * far; } }
    change(s, { paths, from: undefined }); d.moved = true; paint(); }
};
canvas.onpointerup = () => {
  const d = drag; drag = null; snapAt = null; if (!d) return;
  if (d.kind === 'area') { const [x0, x1] = [d.from[0], d.to[0]].sort((a, b) => a - b), [y0, y1] = [d.from[1], d.to[1]].sort((a, b) => a - b), cross = d.to[0] < d.from[0]; if ((x1 - x0) * view.k > 3 || (y1 - y0) * view.k > 3) { const hit = doc.shapes.filter((s) => { if (s.hidden || s.locked) return false; const b = box([s]); if (!b) return false; return cross ? b.x <= x1 && b.x + b.w >= x0 && b.y <= y1 && b.y + b.h >= y0 && lines(s).some((row) => crosses(row, x0, y0, x1, y1)) : b.x >= x0 && b.x + b.w <= x1 && b.y >= y0 && b.y + b.h <= y1; }); sel = new Set([...(d.more ? d.had : []), ...hit.flatMap(whole).map((s) => s.id)]); } side(); paint(); return; }
  if (d.kind === 'shape') { if (d.w > 0.01 && d.h > 0.01) { const kind = tool; edit(() => { const s = add({ m: shift(...d.at), paths: pathsFor(kind, d.w, d.h), from: fromFor(kind, d.w, d.h) }); sel = new Set([s.id]); }); tab = 'shape'; side(); } else paint(); return; }
  if (d.kind === 'free') { const p = d.points, closed = p.length > 8 && Math.hypot(p[0][0] - p[p.length - 1][0], p[0][1] - p[p.length - 1][1]) * view.k < 12; if (p.length > 2) edit(() => { const s = add({ paths: [drawnLine(p, 1.5 / view.k, closed)] }); sel = new Set([s.id]); }); else paint(); return; }
  if (d.moved) { past.push(d.before); if (past.length > 120) past.shift(); ahead = []; if (d.kind === 'node') side(); changed(); return; }
  paint();
};
canvas.onpointercancel = () => { const d = drag; drag = null; if (d?.before && d.moved) doc = pool.unpack(d.before); drawAll(); };
canvas.ondblclick = (e) => {
  if (mode !== 'draw') return; const [x, y] = toSheet(...spot(e));
  if (tool === 'pen') { if (pen) { pen.nodes.pop(); finish(false); } return; }
  const hit = under(x, y); if (!hit) return;
  if (tool === 'select') { if (hit.from?.type === 'text') { tab = 'shape'; side(); $('ls-side').querySelector('textarea')?.focus(); return; } if (!hit.picture) { tool = 'node'; sel = new Set([hit.id]); nodeAt = null; toolsBar(); side(); paint(); } return; }
  if (tool === 'node') { const q = nearest(hit, x, y); if (q.far < wide() * 1.5) edit(() => { change(hit, { paths: hit.paths.map((p, k) => (k === q.path ? divided(p, q.piece, q.t) : p)), from: undefined }); nodeAt = { path: q.path, node: q.piece + 1 }; }); }
};
canvas.oncontextmenu = (e) => e.preventDefault();
canvas.addEventListener('wheel', (e) => { e.preventDefault(); if (!doc) return; if (e.shiftKey) { view.x += e.deltaY / view.k; paint(); } else zoom(Math.exp(-Math.max(-60, Math.min(60, e.deltaY)) * (e.deltaMode ? 0.05 : 0.0022) * (e.deltaMode ? 1 : 1)), ...spot(e)); }, { passive: false });
function crosses(row, x0, y0, x1, y1) { for (let i = 0; i < row.length - 1; i++) { let [ax, ay] = row[i], [bx, by] = row[i + 1], t0 = 0, t1 = 1; const dx = bx - ax, dy = by - ay; let ok = true; for (const [p, q] of [[-dx, ax - x0], [dx, x1 - ax], [-dy, ay - y0], [dy, y1 - ay]]) { if (!p) { if (q < 0) ok = false; } else { const r = q / p; if (p < 0) t0 = Math.max(t0, r); else t1 = Math.min(t1, r); } } if (ok && t0 <= t1) return true; } return false; }
function snapBox(b, dx, dy, e, skip) { let best = null; for (const i of [0, .5, 1]) for (const j of [0, .5, 1]) { const x = b.x + b.w * i + dx, y = b.y + b.h * j + dy; snap(x, y, { ...e, altKey: !snaps.points }, skip); if (snapAt) { const far = Math.hypot(snapAt.p[0] - x, snapAt.p[1] - y); if (!best || far < best.far) best = { far, dx: dx + snapAt.p[0] - x, dy: dy + snapAt.p[1] - y, at: snapAt }; } } if (best) { snapAt = best.at; return [best.dx, best.dy]; } snapAt = null; if (snaps.grid) { const g = Math.min(gridStep(), grid); return [Math.round((b.x + dx) / g) * g - b.x, Math.round((b.y + dy) / g) * g - b.y]; } return [dx, dy]; }
function gripOf(s, x, y) { let best = { far: 9 / view.k }; s.paths.forEach((p, k) => p.nodes.forEach((n, i) => { const test = (j) => { const [px, py] = at(s.m, n[j], n[j + 1]), far = Math.hypot(px - x, py - y); if (far < best.far) best = { far, path: k, node: i, grip: j, smooth: smoothAt(n) }; }; if (nodeAt?.path === k && nodeAt.node === i) for (const j of [2, 4]) if (n[j] !== n[0] || n[j + 1] !== n[1]) test(j); test(0); })); return best.path === undefined ? null : best; }
const smoothAt = (n) => { const a = [n[2] - n[0], n[3] - n[1]], b = [n[4] - n[0], n[5] - n[1]], k = Math.hypot(...a) * Math.hypot(...b); return k > 1e-12 && (a[0] * b[0] + a[1] * b[1]) / k < -0.999; };
function cursor(px, py) { let c = tool === 'select' || tool === 'node' ? 'default' : 'crosshair'; if (tool === 'select' && sel.size) { const b = box(chosen()), q = b && handles(b).find((g) => Math.hypot(g.px - px, g.py - py) < 9); if (q) c = q.turn ? 'grab' : q.i === 1 ? 'ns-resize' : q.j === 1 ? 'ew-resize' : q.i === q.j ? 'nesw-resize' : 'nwse-resize'; } canvas.style.cursor = c; }
const pathsFor = (kind, w, t) => (kind === 'star' ? [polygon(5, w, t, 0.45)] : MADE[kind](fromFor(kind, w, t)));
const fromFor = (kind, w, t) => (kind === 'star' ? { type: 'polygon', w, h: t, sides: 5, inner: 0.45 } : { type: kind, w, h: t, ...(kind === 'polygon' ? { sides: 6, inner: 0 } : kind === 'rectangle' ? { r: 0 } : {}) });
function finish(closed) { const p = pen; pen = null; drag = null; if (p && p.nodes.length > 1) edit(() => { const s = add({ paths: [{ closed, nodes: p.nodes }] }); sel = new Set([s.id]); }); else paint(); }
/** Letters of a single line cannot be filled: on a layer that fills, the Lab takes a font of the computer. */
const usualFont = () => (doc.layers.find((q) => q.id === layer)?.steps.every((t) => t.mode === 'line') ?? true ? known.line : '');
async function newText(p) { const text = await askText({ title: 'Text', label: 'What should be written? \\n begins a new line', value: '', ok: 'Write' }); if (!text) return; await putText(p, { text: text.replace(/\\n/g, '\n'), font: usualFont(), size: 10, align: 'left', spacing: 0, leading: 1.6, bend: 0, weld: false }); }
async function putText(p, from, into = null) { const made = await ask({ do: 'text', ...from }); if (!made.paths.length) throw new Error('nothing of this can be written in this font'); edit(() => { const values = { paths: made.paths, from: { type: 'text', ...from, font: made.font || from.font || known.line } }; if (into) change(into, values); else sel = new Set([add({ m: shift(...p), ...values }).id]); tab = 'shape'; }); if (made.missing.length) toast(`This font has no ${made.missing.join(' ')}`, true); }
function putTab(x, y) { const open = doc.shapes.filter((s) => !s.picture && !s.hidden), best = open.map((s) => ({ s, ...nearest(s, x, y) })).sort((a, b) => a.far - b.far)[0]; if (!best || best.far > wide() * 2) { toast('Click on a line that is cut'); return; } const p = at(inverse(best.s.m), best.x, best.y), old = (best.s.tabs || []).findIndex((t) => Math.hypot(t[0] - p[0], t[1] - p[1]) < wide() * 1.5); edit(() => { change(best.s, { tabs: old >= 0 ? best.s.tabs.filter((_, i) => i !== old) : [...(best.s.tabs || []), p] }); const step = layerOf(best.s)?.steps.find((t) => t.mode === 'line'); if (step && !step.tabs?.size) { step.tabs = { ...step.tabs, size: 0.5 }; toast(`The layer “${layerOf(best.s).name}” now leaves tabs of 0.5 mm`); } }); }

// -- what can be done with the chosen shapes ------------------------------------------------------------------------------------------------
const need = (n = 1) => { const rows = chosen(); if (rows.length < n) throw new Error(n > 1 ? `Choose ${n} shapes or more first` : 'Choose something first'); return rows; };
const plainShapes = (rows) => rows.map((s) => ({ paths: s.paths, m: s.m }));
function copies(rows, m, groups = new Map()) { return rows.map((s) => { let group = s.group; if (group) { if (!groups.has(group)) groups.set(group, `g${Date.now().toString(36)}${groups.size}`); group = groups.get(group); } return add({ ...s, id: newId(), m: times(m, s.m), ...(group ? { group } : {}) }); }); }
const moveAll = (m) => edit(() => chosen().filter((s) => !s.locked).forEach((s) => change(s, { m: times(m, s.m) })));
function align(which) {
  const units = unitsOf(need()), all = units.length > 1 ? box(chosen()) : doc.sheet;
  edit(() => units.forEach((rows) => { const b = box(rows), dx = { left: all.x - b.x, centre: all.x + all.w / 2 - b.x - b.w / 2, right: all.x + all.w - b.x - b.w }[which] || 0, dy = { bottom: all.y - b.y, middle: all.y + all.h / 2 - b.y - b.h / 2, top: all.y + all.h - b.y - b.h }[which] || 0; rows.forEach((s) => change(s, { m: times(shift(dx, dy), s.m) })); }));
}
function unitsOf(rows) { const made = new Map(); for (const s of rows) { const key = s.group || `#${s.id}`; made.set(key, [...(made.get(key) || []), s]); } return [...made.values()]; }
function spread(way) { const units = unitsOf(need(3)).map((rows) => ({ rows, b: box(rows) })), x = way === 'x', size = x ? 'w' : 'h'; if (units.length < 3) throw new Error('Choose three shapes or more first'); units.sort((a, b) => a.b[way] - b.b[way]); const from = units[0].b[way], to = Math.max(...units.map((u) => u.b[way] + u.b[size])), gap = (to - from - units.reduce((s, u) => s + u.b[size], 0)) / (units.length - 1); edit(() => { let p = from; for (const u of units) { const d = p - u.b[way]; u.rows.forEach((s) => change(s, { m: times(x ? shift(d, 0) : shift(0, d), s.m) })); p += u.b[size] + gap; } }); }
const DO = {
  delete: () => { if (tool === 'node' && nodeAt) { const s = chosen()[0], q = nodeAt; edit(() => { const paths = s.paths.map((p, k) => (k === q.path ? { ...p, nodes: p.nodes.filter((_, i) => i !== q.node) } : p)).filter((p) => p.nodes.length > 1); if (paths.length) change(s, { paths, from: undefined }); else doc.shapes = doc.shapes.filter((z) => z.id !== s.id); nodeAt = null; }); return; } need(); edit(() => { doc.shapes = doc.shapes.filter((s) => !sel.has(s.id) || s.locked); }); },
  copy: () => { clip = need().map((s) => ({ ...s })); toast(`${clip.length} copied`); }, cut: () => { DO.copy(); DO.delete(); },
  paste: () => { if (!clip.length) return; edit(() => { clip = clip.map((s) => ({ ...s, m: times(shift(5, -5), s.m) })); sel = new Set(copies(clip.map((s) => ({ ...s, layer: doc.layers.some((q) => q.id === s.layer) ? s.layer : layer })), ONE).map((s) => s.id)); }); },
  duplicate: () => { const rows = need(); edit(() => { sel = new Set(copies(rows, shift(5, -5)).map((s) => s.id)); }); },
  all: () => { sel = new Set(doc.shapes.filter((s) => !s.hidden && !s.locked).map((s) => s.id)); side(); paint(); },
  group: () => { const rows = need(2), group = `g${Date.now().toString(36)}`; edit(() => rows.forEach((s) => change(s, { group }))); }, ungroup: () => { const rows = need(); edit(() => rows.forEach((s) => change(s, { group: undefined }))); },
  flipx: () => { const b = box(need()); moveAll(scale(-1, 1, b.x + b.w / 2, 0)); }, flipy: () => { const b = box(need()); moveAll(scale(1, -1, 0, b.y + b.h / 2)); }, quarter: () => { const b = box(need()); moveAll(turn(Math.PI / 2, b.x + b.w / 2, b.y + b.h / 2)); },
  front: () => { const rows = need(); edit(() => { doc.shapes = [...doc.shapes.filter((s) => !sel.has(s.id)), ...rows]; }); }, rear: () => { const rows = need(); edit(() => { doc.shapes = [...rows, ...doc.shapes.filter((s) => !sel.has(s.id))]; }); },
  lock: () => { const rows = need(); edit(() => { rows.forEach((s) => change(s, { locked: true })); sel = new Set(); }); }, hide: () => { const rows = need(); edit(() => { rows.forEach((s) => change(s, { hidden: true })); sel = new Set(); }); }, free: () => edit(() => { doc.shapes = doc.shapes.map((s) => (s.locked || s.hidden ? { ...s, locked: undefined, hidden: undefined } : s)); }),
  join: () => { const rows = need().filter((s) => !s.picture); edit(() => { const paths = joined(rows), first = rows[0]; doc.shapes = doc.shapes.filter((s) => !rows.includes(s)); sel = new Set(paths.map((p) => add({ layer: first.layer, paths: [p] }).id)); }); },
  apart: () => { const rows = need().filter((s) => !s.picture && s.paths.length > 1); if (!rows.length) throw new Error('These shapes are of one path each'); edit(() => { sel = new Set(); for (const s of rows) { doc.shapes = doc.shapes.filter((q) => q.id !== s.id); for (const p of s.paths) sel.add(add({ layer: s.layer, m: s.m, paths: [p] }).id); } }); },
  offset: async () => { const rows = need().filter((s) => !s.picture), a = await askFields({ title: 'Outline at a distance', ok: 'Draw it', fields: [{ label: 'Distance in mm (inwards: below zero)', value: '2' }, { label: 'Corners', value: 'round', options: ['round', 'sharp', 'bevel'] }, { label: 'On', value: '', options: [['', 'one side'], ['both', 'both sides']] }] }); if (!a) return; const { paths } = await ask({ do: 'offset', shapes: plainShapes(rows), far: Number(a[0]), corners: a[1], both: !!a[2] }); edit(() => { sel = new Set([add({ layer: rows[0].layer, paths }).id]); }); },
  array: async () => { const rows = need(), b = box(rows), a = await askFields({ title: 'Copies in columns and rows', ok: 'Make them', fields: [{ label: 'Columns', value: '3' }, { label: 'Rows', value: '2' }, { label: 'Gap between columns in mm', value: '2' }, { label: 'Gap between rows in mm', value: '2' }, { label: 'Every second row shifted by (share of the distance)', value: '0' }] }); if (!a) return; const [c, r, gx, gy, off] = a.map(Number); if (!(c >= 1 && r >= 1 && c * r <= 2000)) throw new Error('1 to 2000 copies'); edit(() => { const made = new Set(sel); for (let j = 0; j < r; j++) for (let i = 0; i < c; i++) if (i || j) copies(rows, shift((i + (j % 2 ? off || 0 : 0)) * (b.w + (gx || 0)), j * (b.h + (gy || 0)))).forEach((s) => made.add(s.id)); sel = made; }); },
  circle: async () => { const rows = need(), b = box(rows), a = await askFields({ title: 'Copies around a point', ok: 'Make them', fields: [{ label: 'How many', value: '6' }, { label: 'Middle, x in mm', value: n3(doc.sheet.x + doc.sheet.w / 2) }, { label: 'Middle, y in mm', value: n3(doc.sheet.y + doc.sheet.h / 2) }, { label: 'Over an angle of (°)', value: '360' }, { label: 'The copies', value: 'turn', options: [['turn', 'turn with it'], ['', 'stay upright']] }] }); if (!a) return; const [n, x, y, all] = a.map(Number); if (!(n >= 2 && n <= 1000)) throw new Error('2 to 1000 copies'); edit(() => { const made = new Set(sel), step = all * Math.PI / 180 / (Math.abs(all) >= 360 ? n : n - 1), mx = b.x + b.w / 2, my = b.y + b.h / 2; for (let k = 1; k < n; k++) { const t = turn(step * k, x, y), to = at(t, mx, my); copies(rows, a[4] ? t : shift(to[0] - mx, to[1] - my)).forEach((s) => made.add(s.id)); } sel = made; }); },
  nest: async () => { const rows = sel.size ? chosen() : doc.shapes.filter((s) => !s.hidden && !s.locked), units = parts(unitsOf(rows)); if (!units.length) throw new Error('There is nothing to lay out'); const a = await askFields({ title: `Lay ${units.length} part${units.length > 1 ? 's' : ''} close together`, ok: 'Lay out', fields: [{ label: 'Gap between parts in mm', value: '2' }, { label: 'Margin at the edge of the sheet in mm', value: '3' }, { label: 'Turn them', value: '4', options: [['1', 'not at all'], ['2', 'by 180°'], ['4', 'by 90°'], ['8', 'by 45°'], ['24', 'by 15°']] }] }); if (!a) return;
    $('ls-said').textContent = 'laying out…'; try { const r = await ask({ do: 'nest', parts: units.map((u) => u.map((s) => (s.picture ? { layer: s.layer, m: s.m, picture: { w: s.picture.w, h: s.picture.h } } : { layer: s.layer, m: s.m, paths: s.paths }))), sheet: doc.sheet, gap: Number(a[0]), margin: Number(a[1]), turns: Number(a[2]) }); edit(() => r.places.forEach((p) => units[p.part].forEach((s) => change(s, { m: times(p.m, s.m) })))); toast(r.left.length ? `${r.left.length} part${r.left.length > 1 ? 's have' : ' has'} no room on the sheet` : `${Math.round(r.used * 100)} % of the sheet is used`, !!r.left.length); } finally { $('ls-said').textContent = ''; } },
  trace: async () => { const s = need()[0]; if (!s.picture) throw new Error('Choose a picture first'); const a = await askFields({ title: 'Outlines of the picture', ok: 'Trace', fields: [{ label: 'Darker than (%)', value: '50' }, { label: 'Smoother (0 to 4)', value: '1' }, { label: 'Leave out spots below (mm²)', value: '1' }, { label: 'Give', value: '', options: [['', 'the edges'], ['line', 'the middle of thin strokes']] }] }); if (!a) return; $('ls-said').textContent = 'tracing…'; try { const { paths } = await ask({ do: 'trace', picture: s.picture, threshold: Number(a[0]), smooth: Number(a[1]), least: Number(a[2]), line: !!a[3] }); if (!paths.length) throw new Error('There is nothing darker than that'); edit(() => { sel = new Set([add({ layer, m: s.m, paths }).id]); }); toast(`${paths.length} outline${paths.length > 1 ? 's' : ''}`); } finally { $('ls-said').textContent = ''; } },
};
for (const how of ['union', 'difference', 'intersection', 'exclude']) DO[how] = async () => { const rows = need(how === 'union' ? 1 : 2).filter((s) => !s.picture), { paths } = await ask({ do: 'join', how, shapes: plainShapes(rows) }); edit(() => { doc.shapes = doc.shapes.filter((s) => !rows.includes(s)); sel = new Set([add({ layer: rows[0].layer, paths }).id]); }); };

// -- the command line: words as in drafting programs, with their numbers behind them -----------------------------------------------------------
let lastPoint = [0, 0];
function point(text) { let m = /^(@?)(-?[\d.]+)(?:,(-?[\d.]+)|<(-?[\d.]+))$/.exec(text || ''); if (!m) throw new Error(`“${text || ''}” is no point. Write 10,20, or @5,0 from the last point, or @20<45 for a distance and an angle`); const a = Number(m[2]), r = m[4] !== undefined ? [a * Math.cos(m[4] * Math.PI / 180), a * Math.sin(m[4] * Math.PI / 180)] : [a, Number(m[3])]; lastPoint = m[1] ? [lastPoint[0] + r[0], lastPoint[1] + r[1]] : r; return lastPoint; }
const number = (t, what) => { const v = Number(t); if (t === undefined || t === '' || !Number.isFinite(v)) throw new Error(`${what} is missing`); return v; };
const take = (shape) => edit(() => { sel = new Set([add(shape).id]); });
const COMMANDS = [
  ['L LINE PL PLINE', 'points, then C to close', 'line', (a) => { const closed = /^c(lose)?$/i.test(a[a.length - 1] || ''), p = (closed ? a.slice(0, -1) : a).map(point); if (p.length < 2) throw new Error('A line needs two points'); take({ paths: [line(p, closed)] }); }, 'pen'],
  ['REC RECT RECTANGLE', 'corner, corner or @width,height, radius', 'rectangle', (a) => { const p = point(a[0]), q = point(a[1]), w = Math.abs(q[0] - p[0]), t = Math.abs(q[1] - p[1]), from = { type: 'rectangle', w, h: t, r: Number(a[2]) || 0 }; take({ m: shift((p[0] + q[0]) / 2, (p[1] + q[1]) / 2), from, paths: MADE.rectangle(from) }); }, 'rectangle'],
  ['C CIRCLE', 'middle, radius', 'circle', (a) => { const p = point(a[0]), r = number(a[1], 'The radius'), from = { type: 'ellipse', w: 2 * r, h: 2 * r }; take({ m: shift(...p), from, paths: [ellipse(2 * r, 2 * r)] }); }, 'ellipse'],
  ['EL ELLIPSE', 'middle, width, height', 'ellipse', (a) => { const p = point(a[0]), w = number(a[1], 'The width'), t = number(a[2], 'The height'); take({ m: shift(...p), from: { type: 'ellipse', w, h: t }, paths: [ellipse(w, t)] }); }, 'ellipse'],
  ['POL POLYGON', 'sides, middle, radius', 'polygon', (a) => { const sides = number(a[0], 'The number of sides'), p = point(a[1]), r = number(a[2], 'The radius'), from = { type: 'polygon', w: 2 * r, h: 2 * r, sides, inner: 0 }; take({ m: shift(...p), from, paths: MADE.polygon(from) }); }, 'polygon'],
  ['A ARC', 'middle, radius, from angle, to angle', 'arc', (a) => { const p = point(a[0]), r = number(a[1], 'The radius'), b = number(a[2], 'The first angle') * Math.PI / 180; let s = number(a[3], 'The last angle') * Math.PI / 180 - b; while (s <= 0) s += 2 * Math.PI; const n = Math.ceil(s / (Math.PI / 2)), k = 4 / 3 * Math.tan(s / n / 4) * r; take({ m: shift(...p), paths: [{ closed: false, nodes: Array.from({ length: n + 1 }, (_, i) => { const t = b + s * i / n, x = r * Math.cos(t), y = r * Math.sin(t), tx = -Math.sin(t) * k, ty = Math.cos(t) * k; return [x, y, i ? x - tx : x, i ? y - ty : y, i < n ? x + tx : x, i < n ? y + ty : y]; }) }] }); }],
  ['T TEXT', 'point, height, words', 'text', (a) => { const p = point(a[0]), size = number(a[1], 'The height'), text = a.slice(2).join(' '); if (!text) throw new Error('The words are missing'); return putText(p, { text, font: usualFont(), size, align: 'left', spacing: 0, leading: 1.6, bend: 0, weld: false }); }, 'text'],
  ['M MOVE', 'by dx,dy', 'move', (a) => { need(); const p = point((a[0] || '').replace('@', '')); moveAll(shift(...p)); }], ['CO CP COPY', 'by dx,dy, how many', 'copy', (a) => { const rows = need(), p = point((a[0] || '').replace('@', '')), n = Number(a[1]) || 1; edit(() => { const made = new Set(); for (let k = 1; k <= Math.min(1000, n); k++) copies(rows, shift(p[0] * k, p[1] * k)).forEach((s) => made.add(s.id)); sel = made; }); }],
  ['RO ROTATE', 'angle, around a point', 'rotate', (a) => { const b = box(need()), p = a[1] ? point(a[1]) : [b.x + b.w / 2, b.y + b.h / 2]; moveAll(turn(number(a[0], 'The angle') * Math.PI / 180, ...p)); }], ['SC SCALE', 'factor, around a point', 'scale', (a) => { const b = box(need()), p = a[1] ? point(a[1]) : [b.x, b.y], k = number(a[0], 'The factor'); if (!k) throw new Error('The factor is not zero'); moveAll(scale(k, k, ...p)); }],
  ['MI MIRROR', 'X or Y', 'mirror', (a) => DO[/^y/i.test(a[0] || 'x') ? 'flipy' : 'flipx']()], ['O OFFSET', 'distance', 'offset', async (a) => { if (!a[0]) return DO.offset(); const rows = need().filter((s) => !s.picture), { paths } = await ask({ do: 'offset', shapes: plainShapes(rows), far: number(a[0], 'The distance') }); take({ layer: rows[0].layer, paths }); return undefined; }],
  ['AR ARRAY', 'columns rows dx dy', 'array', (a) => { if (a.length < 4) return DO.array(); const rows = need(), [c, r, dx, dy] = a.map(Number); if (!(c * r <= 2000)) throw new Error('2000 copies are the most'); edit(() => { const made = new Set(sel); for (let j = 0; j < r; j++) for (let i = 0; i < c; i++) if (i || j) copies(rows, shift(i * dx, j * dy)).forEach((s) => made.add(s.id)); sel = made; }); return undefined; }],
  ['E ERASE DEL', '', 'erase', () => DO.delete()], ['J JOIN', '', 'join lines', () => DO.join()], ['X EXPLODE', '', 'into single paths', () => DO.apart()], ['G GROUP', '', 'group', () => DO.group()], ['UNION', '', 'weld', () => DO.union()], ['SU SUBTRACT', '', 'take the others away from the first', () => DO.difference()], ['IN INTERSECT', '', 'what they share', () => DO.intersection()],
  ['LA LAYER', 'its name', 'layer', (a) => { const q = doc.layers.find((l) => l.name.toLowerCase().startsWith((a.join(' ') || '?').toLowerCase())); if (!q) throw new Error(`There is no layer “${a.join(' ')}”`); toLayer(q.id); }],
  ['DI DIST', '', 'measure', () => setTool('measure'), 'measure'], ['ALL', '', 'choose all', () => DO.all()], ['U UNDO', '', 'undo', () => back(past, ahead)], ['REDO', '', 'redo', () => back(ahead, past)], ['Z ZOOM', 'E for all that is drawn', 'zoom', (a) => { const b = /^e/i.test(a[0] || '') && box(doc.shapes); fit(b || undefined); }], ['NEST', '', 'lay out', () => DO.nest()],
];
async function command(text) {
  const [word, ...a] = text.trim().split(/\s+/); if (!word) return; const row = COMMANDS.find((c) => c[0].split(' ').includes(word.toUpperCase()));
  if (!row) throw new Error(`There is no command “${word}”. ${COMMANDS.slice(0, 12).map((c) => c[0].split(' ')[0]).join(', ')} … are known: see “Commands”`);
  if (!a.length && row[4]) { setTool(row[4]); return; } await row[3](a);
}
function toLayer(id) { layer = id; stepAt = 0; const rows = chosen(); if (rows.length && rows.some((s) => s.layer !== id)) edit(() => rows.forEach((s) => change(s, { layer: id }))); else drawAll(); }

// -- bars and panels ------------------------------------------------------------------------------------------------------------------------
const icon = (d, filled = '') => { const s = document.createElementNS('http://www.w3.org/2000/svg', 'svg'); s.setAttribute('viewBox', '0 0 20 20'); s.innerHTML = `<path d="${d}" fill="${filled || 'none'}" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round" stroke-linecap="round"/>`; return s; };
const TOOLS = [['select', 'Choose, move, size and turn (Esc)', 'M5 3l10 8-5 .6L7.5 17z'], ['node', 'Change the nodes of a shape. Double-click on a line for a new one', 'M4 15C5 6 15 14 16 5M2.5 13.5h3v3h-3zM14.5 3.5h3v3h-3z'], ['pen', 'Lines and curves: click for corners, drag for curves, Enter or a right click ends, the first point closes', 'M3 16L8 5l5 9 4-9'], ['free', 'Draw freehand', 'M3 14c3-9 5 3 8-3s4-5 6-4'],
  ['rectangle', 'Rectangle. Shift: square. Ctrl: from its middle', 'M3 5h14v10H3z'], ['ellipse', 'Ellipse. Shift: circle. Ctrl: from its middle', 'M10 4c5 0 7 3 7 6s-2 6-7 6-7-3-7-6 2-6 7-6z'], ['polygon', 'Polygon', 'M10 3l6 4v6l-6 4-6-4V7z'], ['star', 'Star', 'M10 3l2 5h5l-4 3.5 1.5 5L10 13.5 5.5 16.5 7 11.5 3 8h5z'], ['slot', 'Slot', 'M7 6h6a4 4 0 0 1 0 8H7a4 4 0 0 1 0-8z'], ['text', 'Text', 'M4 5h12M10 5v11M7.5 16h5'], ['measure', 'Measure a distance', 'M3 13L13 3l4 4L7 17zM6 10l2 2M9 7l2 2'], ['tab', 'Tabs that hold a part in the sheet: click on its line, click again to take one away', 'M2 10h6M12 10h6M8 7v6M12 7v6']];
function setTool(t) { if (pen) finish(false); tool = t; nodeAt = null; measured = null; if (mode !== 'draw') setMode('draw'); toolsBar(); paint(); canvas.focus(); }
function toolsBar() {
  const box_ = $('ls-tools'); box_.replaceChildren(...TOOLS.map(([id, title, d]) => h('button', { type: 'button', title, 'aria-label': title.split(/[.:,(]/)[0], 'aria-pressed': String(tool === id), onclick: () => setTool(id) }, icon(d))), h('hr'),
    h('button', { type: 'button', title: 'Ready things: boxes, tags, signs, gears, rulers, puzzles, QR codes …', 'aria-label': 'Ready things', onclick: trying(extras) }, icon('M10 2l7 4v8l-7 4-7-4V6zM3 6l7 4 7-4M10 10v8')), h('button', { type: 'button', title: 'Open a drawing or a picture into this one', 'aria-label': 'Import', onclick: () => $('ls-file').click() }, icon('M10 3v9M6 8l4 4 4-4M4 16h12')));
}
function palette() { $('ls-layers').replaceChildren(...doc.layers.map((q) => h('button', { type: 'button', class: 'ls-chip', 'aria-pressed': String(q.id === layer), title: `${q.name}: ${MODES[q.steps[0].mode]}. What is chosen goes to this layer`, onclick: () => toLayer(q.id) }, h('i', { style: `background:${q.colour}` }), q.name)), h('button', { type: 'button', title: 'Another layer', onclick: () => edit(() => { const id = `l${Date.now().toString(36)}`; doc.layers.push({ id, name: `Layer ${doc.layers.length + 1}`, colour: PALETTE.find((c) => !doc.layers.some((q) => q.colour === c)) || '#555555', output: true, steps: [{ ...known.step }] }); layer = id; stepAt = 0; tab = 'layers'; }) }, '+')); }
function bar() {
  $('ls-pick').replaceChildren(h('option', { value: '' }, name || (dirty ? 'not saved yet' : 'new drawing')), ...known.designs.filter((d) => d !== name).map((d) => h('option', { value: d }, d))); $('ls-pick').value = '';
  $('ls-dirty').textContent = dirty ? 'changed' : ''; $('ls-undo').disabled = !past.length; $('ls-redo').disabled = !ahead.length;
  for (const b of $('ls-modes').children) b.setAttribute('aria-selected', String(b.dataset.mode === mode)); $('ls-tools').style.visibility = mode === 'draw' ? '' : 'hidden'; $('ls-command').hidden = mode !== 'draw';
}
function drawAll() { bar(); toolsBar(); palette(); side(); playBar(); paint(); }
function setMode(next) { mode = next; if (pen) finish(false); if (next === 'preview' && !plan) look(); if (next === 'machine') { poll(); } drawAll(); }
const SIDE = { layers: 'Layers', shape: 'Shape', check: 'Checks', sheet: 'Sheet and machine' };
function side() {
  const box_ = $('ls-side'), keepAt = box_.scrollTop, was = document.activeElement?.dataset?.f;
  const rows = mode === 'preview' ? previewSide() : mode === 'machine' ? machineSide() : [h('div', { class: 'hl-tabs ls-tabs', role: 'tablist' }, Object.entries(SIDE).map(([k, t]) => h('button', { type: 'button', role: 'tab', 'aria-selected': String(tab === k), onclick: () => { tab = k; side(); paint(); if (k === 'check') trying(checkAll)(); } }, t))), ...{ layers: layerSide, shape: shapeSide, check: checkSide, sheet: sheetSide }[tab]()];
  box_.replaceChildren(...rows.flat(Infinity).filter(Boolean)); box_.scrollTop = keepAt; if (was) box_.querySelector(`[data-f="${CSS.escape(was)}"]`)?.focus();
}
const num = (row, key, label, unit, hint, more = {}) => field(label, hint, { value: row[key] ?? more.usual ?? '', unit, f: `${key}-${label}`, ...more, put: (v) => edit(() => { if (v === undefined) delete row[key]; else row[key] = v; }) });
const flag = (row, key, label, hint) => tick(label, hint, !!row[key], (v) => edit(() => { row[key] = v; }), `${key}-${label}`);
function layerSide() {
  const q = doc.layers.find((l) => l.id === layer), i = doc.layers.indexOf(q); if (!q) return [h('p', { class: 'hl-note' }, 'There is no layer.')]; stepAt = Math.min(stepAt, q.steps.length - 1); const step = q.steps[stepAt];
  const swap = (d) => edit(() => { const [l] = doc.layers.splice(i, 1); doc.layers.splice(i + d, 0, l); });
  return [h('p', { class: 'hl-note' }, 'Done from top to bottom. Numbers in a new drawing are only a start: a test card finds those of your machine.'),
    h('table', { class: 'hl-table ls-list' }, h('tbody', {}, doc.layers.map((l) => h('tr', { class: l.id === layer ? 'chosen' : '', onclick: () => { layer = l.id; stepAt = 0; palette(); side(); } }, h('td', {}, h('input', { type: 'color', value: l.colour, 'aria-label': `Colour of ${l.name}`, onchange: (e) => edit(() => { l.colour = e.target.value; }) })), h('td', {}, l.name), h('td', {}, MODES[l.steps[0].mode] + (l.steps.length > 1 ? ` +${l.steps.length - 1}` : '')), h('td', { class: 'num' }, `${n3(l.steps[0].speed)} mm/s`), h('td', { class: 'num' }, `${n3(l.steps[0].power)} %`), h('td', {}, h('input', { type: 'checkbox', checked: l.output !== false, title: 'Is burnt', 'aria-label': `${l.name} is burnt`, onclick: (e) => e.stopPropagation(), onchange: (e) => edit(() => { l.output = e.target.checked; }) })))))),
    h('div', { class: 'btn-row' }, h('button', { type: 'button', disabled: i === 0, onclick: () => swap(-1) }, 'Earlier'), h('button', { type: 'button', disabled: i === doc.layers.length - 1, onclick: () => swap(1) }, 'Later'), h('button', { type: 'button', onclick: () => { sel = new Set(doc.shapes.filter((s) => s.layer === q.id && !s.hidden).map((s) => s.id)); paint(); } }, 'Choose its shapes'), h('button', { type: 'button', disabled: doc.layers.length < 2 || doc.shapes.some((s) => s.layer === q.id), title: 'Only an empty layer can go', onclick: () => edit(() => { doc.layers.splice(i, 1); layer = doc.layers[0].id; }) }, 'Remove')),
    h('label', { class: 'hl-field' }, h('span', {}, 'Name'), h('input', { value: q.name, 'data-f': 'lname', onchange: (e) => edit(() => { q.name = e.target.value.trim() || q.name; }) }), h('i')),
    h('div', { class: 'btn-row' }, h('button', { type: 'button', onclick: trying(library) }, 'Materials…'), h('button', { type: 'button', onclick: trying(card) }, 'Test card…')),
    h('div', { class: 'hl-tabs ls-steps', role: 'tablist' }, q.steps.map((_, n) => h('button', { type: 'button', role: 'tab', 'aria-selected': String(n === stepAt), onclick: () => { stepAt = n; side(); } }, `Step ${n + 1}`)), h('button', { type: 'button', title: 'One more step for the same shapes, such as an outline after a fill', onclick: () => edit(() => { q.steps.push({ ...step, mode: step.mode === 'line' ? 'fill' : 'line' }); stepAt = q.steps.length - 1; }) }, '+'), q.steps.length > 1 ? h('button', { type: 'button', title: 'Take this step away', onclick: () => edit(() => { q.steps.splice(stepAt, 1); stepAt = 0; }) }, '−') : ''),
    choice('What it does', 'Line: along it. Fill: rows inside closed lines. Offset fill: rounds from the edge inwards. Picture: dots or greys', step.mode, Object.entries(MODES), (v) => edit(() => { step.mode = v; if (v === 'picture') step.picture ||= { way: 'jarvis' }; }), 'mode'),
    num(step, 'speed', 'Speed', 'mm/s', 'Of the head'), num(step, 'power', 'Power', '%', 'Of the full power of the machine', { high: 100 }), num(step, 'passes', 'Passes', '', 'How often it is done', { whole: true, low: 1 }),
    step.mode !== 'line' ? [num(step, 'interval', 'Distance of rows', 'mm', '0.1 mm is 254 dpi. About the width of the spot'), h('p', { class: 'hl-note' }, `${Math.round(25.4 / (step.interval || 0.1))} dpi`)] : '',
    step.mode === 'fill' ? [num(step, 'angle', 'Angle of rows', '°', '0: along x', { low: -360 }), num(step, 'turn', 'More each pass', '°', 'Turns the rows from pass to pass', { usual: 0, low: -360 }), flag(step, 'cross', 'Once more across', 'A second time with the rows turned by 90°'), flag(step, 'each', 'Shape by shape', 'Else all shapes of the layer are filled together, row by row')] : '',
    step.mode === 'fill' || step.mode === 'picture' ? [num(step, 'overscan', 'Overscan', 'mm', 'The head goes on by this much beyond each row, so that it does not brake while it burns'), flag(step, 'one_way', 'Only from left to right', 'Slower, but the rows lie exactly above each other')] : '',
    step.mode === 'picture' ? pictureStep(step) : '',
    step.mode === 'line' ? [num(step, 'kerf', 'Cut width', 'mm', 'Closed shapes are cut half of it further out, holes further in, so that parts keep their size', { usual: 0 }), num(step, 'lead', 'Lead-in', 'mm', 'The cut begins beside the part', { usual: 0 }), step.lead > 0 ? flag(step, 'lead_round', 'In an arc', 'Else straight') : '', num(step, 'overcut', 'Beyond the start', 'mm', 'A closed cut goes on over its beginning', { usual: 0 }),
      h('h4', {}, 'Tabs that hold the part'), num(step.tabs || {}, 'size', 'Length of a tab', 'mm', '0: none', { usual: 0, put: (v) => edit(() => { step.tabs = { ...step.tabs, size: v || 0 }; }) }), step.tabs?.size ? [num(step.tabs, 'every', 'One each', 'mm', 'Along the cut. Or set them by hand with the tool for tabs', { usual: 50 }), num(step.tabs, 'power', 'Power in them', '%', '0: not cut at all', { usual: 0, high: 100 })] : '',
      h('h4', {}, 'Dashed, for folds'), ...['lit', 'dark'].map((t, n) => field(t === 'lit' ? 'Dash' : 'Gap', '0: a whole line', { value: step.dash?.[n] ?? 0, unit: 'mm', f: `dash${n}`, put: (v) => edit(() => { const d = [...(step.dash || [0, 0])]; d[n] = v || 0; step.dash = d; }) }))] : '',
    step.mode === 'picture' && step.picture?.way === 'grey' || step.mode === 'picture' ? num(step, 'least', 'Least power', '%', 'Of the palest grey that still shows', { high: 100 }) : '',
    h('h4', {}, 'Machine'), flag(step, 'air', 'Air assist', 'M8 or M7, as set for the machine'), flag(step, 'constant', 'Same power at every speed', 'M3 instead of M4: for materials that need it to start burning'), num(step, 'z', 'Height of the head', 'mm', 'Moves z before this step, for the focus', { low: -500, usual: 0 }), step.passes > 1 ? num(step, 'z_step', 'Lower each pass', 'mm', 'Below zero: towards the sheet', { low: -50, usual: 0 }) : ''];
}
const WAYS = { grey: 'Greys by power', threshold: 'Black and white', floyd: 'Dots: Floyd-Steinberg', jarvis: 'Dots: Jarvis', stucki: 'Dots: Stucki', atkinson: 'Dots: Atkinson', ordered: 'Dots: ordered', halftone: 'Halftone, as in newspapers', sketch: 'Sketch: only its edges' };
function pictureStep(step) { const how = (step.picture ||= { way: 'jarvis' }); return [choice('Made of', 'Diode and CO₂ lasers show greys best as dots', how.way || 'jarvis', Object.entries(WAYS), (v) => edit(() => { how.way = v; }), 'way'), ...tuning(how), h('p', { class: 'hl-note' }, tick('Show as it will be burnt', 'Pictures are shown in dots', burnt, (v) => { burnt = v; side(); paint(); }, 'burnt'))]; }
const tuning = (how) => [num(how, 'brightness', 'Brightness', '', '−100 to 100', { usual: 0, low: -100, high: 100 }), num(how, 'contrast', 'Contrast', '', '−100 to 100', { usual: 0, low: -100, high: 100 }), num(how, 'gamma', 'Gamma', '', 'Above 1: lighter middle greys', { usual: 1, low: 0.1, high: 10 }), num(how, 'sharpen', 'Sharpen', '%', 'Makes edges clearer', { usual: 0, high: 500 }), flag(how, 'invert', 'Dark and light exchanged', 'For slate, glass or painted material'),
  ['threshold', 'sketch'].includes(how.way) ? num(how, 'threshold', 'Darker than', '%', 'is burnt', { usual: 50, high: 100 }) : '', how.way === 'halftone' ? [num(how, 'cells', 'Dots per mm', '', '', { usual: 1.5 }), num(how, 'angle', 'Their angle', '°', '', { usual: 45 })] : ''];
function shapeSide() {
  const rows = chosen(); if (!rows.length) return [h('p', { class: 'hl-note' }, doc.shapes.length ? 'Click a shape, or draw a frame around several: from left to right for what lies in it, from right to left for all it touches.' : 'Draw something with the tools on the left, take one of the ready things, or drop a file here: SVG, DXF, LightBurn, PDF, PNG, JPEG.'), doc.shapes.some((s) => s.hidden || s.locked) ? h('button', { type: 'button', onclick: () => DO.free() }, 'Show and unlock all') : ''];
  const b = box(rows), s = rows.length === 1 ? rows[0] : null, f = s?.from, place = (label, value, put, unit = 'mm') => field(label, '', { value: +value.toFixed(2), unit, f: `p-${label}`, low: -1e5, put });
  const resize = (kx, ky) => moveAll(scale(kx, ky, b.x, b.y)), remake = (key, v) => edit(() => { const next = { ...f, [key]: v }; change(s, { from: next, paths: MADE[f.type](next) }); });
  const size = (label, key) => field(label, 'Of the shape itself', { value: f[key] ?? 0, unit: 'mm', f: `s-${key}`, put: (v) => remake(key, Math.max(key === 'r' ? 0 : 0.01, v || 0)) });
  return [h('h2', {}, s ? s.name || { rectangle: 'Rectangle', ellipse: 'Ellipse', polygon: f?.inner ? 'Star' : 'Polygon', slot: 'Slot', text: 'Text' }[f?.type] || (s.picture ? 'Picture' : 'Path') : `${rows.length} shapes`),
    h('div', { class: 'ls-two' }, place('X', b.x, (v) => moveAll(shift(v - b.x, 0))), place('Y', b.y, (v) => moveAll(shift(0, v - b.y))), place('Width', b.w, (v) => v > 0 && b.w && resize(v / b.w, lockAspect ? v / b.w : 1)), place('Height', b.h, (v) => v > 0 && b.h && resize(lockAspect ? v / b.h : 1, v / b.h)), place('Turn by', 0, (v) => v && moveAll(turn(v * Math.PI / 180, b.x + b.w / 2, b.y + b.h / 2)), '°')), tick('Keep the proportions', 'Width and height change together', lockAspect, (v) => { lockAspect = v; }, 'aspect'),
    choice('Layer', '', rows.every((q) => q.layer === rows[0].layer) ? rows[0].layer : '', [...(rows.every((q) => q.layer === rows[0].layer) ? [] : [['', 'several']]), ...doc.layers.map((q) => [q.id, q.name])], (v) => v && toLayer(v), 'layer'),
    f && MADE[f.type] ? [h('h4', {}, 'Its measures'), size('Width', 'w'), size('Height', 'h'), f.type === 'rectangle' ? [size('Corner radius', 'r'), tick('Cut out round', 'The corners go inwards', !!f.inward, (v) => remake('inward', v), 'inward')] : '', f.type === 'polygon' ? [field('Corners', '', { value: f.sides, whole: true, low: 3, high: 200, f: 's-sides', put: (v) => remake('sides', v) }), field('Star: inner radius', 'Share of the outer one; 0: a polygon', { value: f.inner || 0, high: 0.99, f: 's-inner', put: (v) => remake('inner', v || 0) })] : ''] : '',
    f?.type === 'text' ? textSide(s) : '', s?.picture ? [h('h4', {}, 'This picture'), ...tuning((s.picture.how ||= {})), tick('Show as it will be burnt', '', burnt, (v) => { burnt = v; paint(); side(); }, 'burnt2'), h('button', { type: 'button', onclick: trying(DO.trace) }, 'Trace its outlines…')] : '',
    s && !s.picture && tool === 'node' ? nodeSide(s) : '',
    h('h4', {}, 'Line up'), h('div', { class: 'ls-grid' }, [['left', 'Left'], ['centre', 'Centre'], ['right', 'Right'], ['top', 'Top'], ['middle', 'Middle'], ['bottom', 'Bottom']].map(([k, t]) => h('button', { type: 'button', title: rows.length > 1 ? 'To each other' : 'On the sheet', onclick: trying(() => align(k)) }, t)), h('button', { type: 'button', onclick: trying(() => spread('x')) }, 'Spread ↔'), h('button', { type: 'button', onclick: trying(() => spread('y')) }, 'Spread ↕')),
    h('h4', {}, 'Change'), acts([['flipx', 'Flip ↔'], ['flipy', 'Flip ↕'], ['quarter', 'Turn 90°'], ['duplicate', 'Duplicate'], ['array', 'Grid…'], ['circle', 'Around…'], ['group', 'Group'], ['ungroup', 'Ungroup'], ['front', 'To the front'], ['rear', 'To the back'], ['lock', 'Lock'], ['hide', 'Hide']]),
    h('h4', {}, 'Combine'), acts([['union', 'Weld'], ['difference', 'Subtract'], ['intersection', 'Intersect'], ['exclude', 'Exclude'], ['offset', 'Offset…'], ['join', 'Join lines'], ['apart', 'Take apart'], ['nest', 'Lay out…'], ['delete', 'Delete']])];
}
let lockAspect = true;
const acts = (rows) => h('div', { class: 'ls-grid' }, rows.map(([k, t]) => h('button', { type: 'button', onclick: trying(DO[k]) }, t)));
function textSide(s) {
  const f = s.from, put = (values) => trying(putText)(null, { ...Object.fromEntries(['text', 'font', 'size', 'align', 'spacing', 'leading', 'bend', 'weld'].map((k) => [k, f[k]])), ...values }, s), fonts = fontsOf(() => { if (active() && tab === 'shape') side(); });
  return [h('h4', {}, 'Its words'), h('textarea', { rows: 3, 'data-f': 't-text', 'aria-label': 'Text', onchange: (e) => put({ text: e.target.value }) }, f.text), choice('Font', 'Of this computer. “Single line” is drawn once, which is quick', f.font, (fonts.includes(f.font) ? fonts : [f.font, ...fonts]).map((q) => [q, q]), (v) => put({ font: v }), 'font'), field('Height', 'Of a capital letter', { value: f.size, unit: 'mm', low: 0.1, f: 't-size', put: (v) => put({ size: v }) }), choice('Lines', '', f.align, [['left', 'from the left'], ['center', 'in the middle'], ['right', 'to the right']], (v) => put({ align: v }), 'align'),
    field('Between letters', '', { value: f.spacing, unit: 'mm', low: -100, f: 't-sp', put: (v) => put({ spacing: v || 0 }) }), field('Between lines', 'In letter heights', { value: f.leading, low: 0.1, f: 't-le', put: (v) => put({ leading: v }) }), field('Around a circle', 'Its radius; below zero: under it; 0: straight', { value: f.bend, unit: 'mm', low: -1e4, f: 't-be', put: (v) => put({ bend: v || 0 }) }), tick('Weld letters', 'Overlapping letters get one outline, for scripts that are cut out', !!f.weld, (v) => put({ weld: v }), 't-we')];
}
function nodeSide(s) {
  const q = nodeAt, here = (work) => () => { if (!q) { toast('Click a node first'); return; } edit(() => { const paths = s.paths.map((p) => ({ ...p, nodes: p.nodes.map((n) => [...n]) })); const more = work(paths[q.path], q.node, paths); change(s, { paths: (more || paths).filter((p) => p.nodes.length > 1), from: undefined }); }); };
  return [h('h4', {}, 'Nodes'), h('div', { class: 'ls-grid' }, [['Corner', here((p, i) => { const n = p.nodes[i]; n[2] = n[4] = n[0]; n[3] = n[5] = n[1]; })], ['Smooth', here((p, i) => { const n = p.nodes[i], a = p.nodes[(i - 1 + p.nodes.length) % p.nodes.length], b = p.nodes[(i + 1) % p.nodes.length], tx = b[0] - a[0], ty = b[1] - a[1], d = Math.hypot(tx, ty) || 1, u = Math.hypot(n[0] - a[0], n[1] - a[1]) / 3 / d, v = Math.hypot(b[0] - n[0], b[1] - n[1]) / 3 / d; n[2] = n[0] - tx * u; n[3] = n[1] - ty * u; n[4] = n[0] + tx * v; n[5] = n[1] + ty * v; })],
    ['Cut here', here((p, i, paths) => { const k = paths.indexOf(p); if (p.closed) { const n = [...p.nodes.slice(i), ...p.nodes.slice(0, i + 1).map((z) => [...z])]; paths[k] = { closed: false, nodes: n }; } else if (i > 0 && i < p.nodes.length - 1) paths.splice(k, 1, { closed: false, nodes: p.nodes.slice(0, i + 1) }, { closed: false, nodes: p.nodes.slice(i).map((z) => [...z]) }); return paths; })], ['Close or open', here((p) => { p.closed = !p.closed; })], ['Begin here', here((p, i) => { if (p.closed) p.nodes = [...p.nodes.slice(i), ...p.nodes.slice(0, i)]; })], ['Turn round', here((p, i, paths) => { paths[paths.indexOf(p)] = reversed(p); })]].map(([t, work]) => h('button', { type: 'button', onclick: work }, t))), h('p', { class: 'hl-note' }, 'Drag nodes and their handles. Double-click on the line for a new node, Delete takes one away. Ctrl moves one handle alone.')];
}
async function checkAll() { found = (await ask({ do: 'checks', design: pool.plain(doc) })).checks; if (tab === 'check') side(); paint(); }
const checkSide = () => [h('div', { class: 'btn-row' }, h('button', { type: 'button', class: 'primary', onclick: trying(checkAll) }, 'Check again')), found.length ? h('ul', { class: 'ls-found' }, found.map((c) => h('li', { class: c.level }, h('button', { type: 'button', onclick: () => { sel = new Set(c.shapes); if (c.at) { view.x = c.at[0] - canvas.clientWidth / 2 / view.k; view.y = c.at[1] - canvas.clientHeight / 2 / view.k; } paint(); } }, h('b', {}, { error: 'Wrong', warning: 'Look at this', note: 'To know' }[c.level]), ' ', c.text)))) : h('p', { class: 'hl-note' }, 'Nothing was found: closed shapes are closed, no cut lies on another, all is on the sheet.')];
function sheetSide() {
  const m = doc.machine, own = (key, label, unit, hint, more) => num(m, key, label, unit, hint, more), kind = (key, label, list, hint) => choice(label, hint, String(m[key]), list, (v) => edit(() => { m[key] = key === 'anchor' ? Number(v) : v; }), key), rot = (m.rotary ||= {});
  return [h('h4', {}, 'Sheet of material'), h('div', { class: 'ls-two' }, num(doc.sheet, 'w', 'Width', 'mm'), num(doc.sheet, 'h', 'Height', 'mm'), num(doc.sheet, 'x', 'From the left', 'mm', '', { low: -1e4 }), num(doc.sheet, 'y', 'From the front', 'mm', '', { low: -1e4 })), h('h4', {}, 'Grid'), field('Lines each', '', { value: grid, unit: 'mm', low: 0.01, f: 'grid', put: (v) => { grid = v || 5; paint(); } }), tick('Catch the grid', 'Alt lets go for a moment', snaps.grid, (v) => { snaps.grid = v; }, 'sg'), tick('Catch points and middles', '', snaps.points, (v) => { snaps.points = v; }, 'sp'),
    h('h4', {}, 'Machine'), h('div', { class: 'ls-two' }, own('width', 'Width', 'mm'), own('height', 'Depth', 'mm')), kind('dialect', 'Controller', Object.entries(known.dialects), 'Which G-code is written'), kind('zero', 'Its zero is', [['front-left', 'front left'], ['front-right', 'front right'], ['rear-left', 'rear left'], ['rear-right', 'rear right']], 'The corner it homes to'), own('full', 'S of full power', '', 'GRBL: $30. Often 1000 or 255'), own('top', 'Top speed', 'mm/s', 'While burning'), own('fast', 'Jumps', 'mm/s', 'GRBL: $110 ÷ 60'), own('pull', 'Acceleration', 'mm/s²', 'GRBL: $120. For the time it says'), own('corner', 'Corner', 'mm', 'GRBL: $11, junction deviation. For the time it says'),
    kind('start', 'The job begins', [['absolute', 'where it is drawn'], ['here', 'where the head stands'], ['zero', 'at the zero you set']], 'The last two are for machines that do not home'), m.start !== 'absolute' ? kind('anchor', 'This point of the job is there', [['6', 'rear left'], ['7', 'rear middle'], ['8', 'rear right'], ['3', 'middle left'], ['4', 'middle'], ['5', 'middle right'], ['0', 'front left'], ['1', 'front middle'], ['2', 'front right']], '') : '', kind('air', 'Air assist', [['M8', 'M8'], ['M7', 'M7']], ''), flag(m, 'doubles', 'Cut shared edges once', 'Where two lines lie on each other'), flag(m, 'home_after', 'Go to zero at the end', ''),
    h('h4', {}, 'Rotary'), flag(rot, 'on', 'Y turns a round piece', 'For glasses, bottles, pens'), rot.on ? [num(rot, 'diameter', 'Diameter of the piece', 'mm', ''), num(rot, 'per_turn', 'Y for a full turn', 'mm', 'A chuck: as calibrated. Rollers: the same as the way around the piece, π × its diameter')] : '',
    h('h4', {}, 'Rows that run back are late by'), field('At this speed', 'If edges of fills are ragged: engrave a narrow fill and measure how far its edges are apart. Half of it goes here', { value: m.late?.[0]?.[0] ?? '', unit: 'mm/s', f: 'late0', put: (v) => edit(() => { m.late = v ? [[v, m.late?.[0]?.[1] || 0]] : []; }) }), field('by', '', { value: m.late?.[0]?.[1] ?? '', unit: 'mm', low: -5, f: 'late1', put: (v) => edit(() => { m.late = [[m.late?.[0]?.[0] || 100, v || 0]]; }) }),
    h('h4', {}, 'G-code at the start'), h('textarea', { rows: 2, 'data-f': 'head', 'aria-label': 'G-code at the start', onchange: (e) => edit(() => { m.head = e.target.value; }) }, m.head || ''), h('h4', {}, 'G-code at the end'), h('textarea', { rows: 2, 'data-f': 'foot', 'aria-label': 'G-code at the end', onchange: (e) => edit(() => { m.foot = e.target.value; }) }, m.foot || ''),
    h('button', { type: 'button', onclick: () => { localStorage.setItem('embeddynLaserMachine', JSON.stringify({ ...m, rotary: {} })); toast('New drawings begin with this machine'); } }, 'Keep this machine for new drawings')];
}
function previewSide() {
  const s = plan?.sums; if (!s) return [h('p', { class: 'hl-note' }, $('ls-said').textContent || 'There is nothing to burn yet.')]; const b = plan.box, wrong = found.filter((c) => c.level !== 'note');
  return [h('div', { class: 'hl-stats' }, [[lasts(s.time), 'takes about'], [`${n3(s.burnt / 1000)} m`, 'burnt'], [`${n3(s.jumps / 1000)} m`, 'jumps'], [b ? `${n3(b[2] - b[0])} × ${n3(b[3] - b[1])} mm` : '—', 'size']].map(([v, t]) => h('div', {}, h('b', {}, v), h('span', {}, t)))),
    h('table', { class: 'hl-table hl-result' }, h('thead', {}, h('tr', {}, ['layer', 'time', 'burnt'].map((t) => h('th', {}, t)))), h('tbody', {}, doc.layers.filter((q) => s.layers[q.id]).map((q) => h('tr', {}, h('td', {}, h('i', { class: 'ls-dot', style: `background:${q.colour}` }), q.name), h('td', { class: 'num' }, lasts(s.layers[q.id].time)), h('td', { class: 'num' }, `${n3(s.layers[q.id].burnt / 1000)} m`))))),
    tick('Show the jumps', 'Green lines: the head moves without light', jumps, (v) => { jumps = v; paint(); }, 'jumps'), h('p', { class: 'hl-note' }, 'The time counts the acceleration and the corners of the machine as set under “Sheet and machine”. Darker lines have more power.'),
    wrong.length ? h('p', { class: 'hl-warn' }, `${wrong[0].text}${wrong.length > 1 ? `, and ${wrong.length - 1} more. ` : '. '}`, h('button', { type: 'button', onclick: () => { tab = 'check'; setMode('draw'); } }, 'See the checks')) : '',
    h('div', { class: 'btn-row' }, h('button', { type: 'button', class: 'primary', onclick: trying(gcode) }, 'Save the G-code'), h('button', { type: 'button', onclick: () => setMode('machine') }, 'To the machine…'))];
}

// -- the machine ------------------------------------------------------------------------------------------------------------------------------
const run = async (what, more = {}) => { const r = await ask({ do: 'machine', what, after: logAt, ...more }); if (!r.problems && r.connected !== undefined) heard(r); return r; };
function heard(r) { const was = machine; machine = r; const news = (r.log || []).filter((q) => q.n > logAt); if (news.length) { logAt = news[news.length - 1].n; logs = [...logs, ...news].slice(-200); } if (mode === 'machine' && active()) { const busy = $('ls-side').contains(document.activeElement) && document.activeElement.matches('input, select'); if (was.connected !== r.connected || was.state !== r.state || !!was.job !== !!r.job || was.fault !== r.fault || !live(r) && !busy) side(); live(r); paint(); } }
function live(r) { const at_ = $('ls-pos'); if (!at_) return false; at_.textContent = `${r.at.slice(0, 2).map((v) => v.toFixed(2)).join(', ')} mm`; $('ls-feed').textContent = `${n3(r.feed)} mm/s, S${n3(r.power)}`; const log = $('ls-log'); log.replaceChildren(...logs.map((q) => h('div', { class: q.kind }, q.kind === 'sent' ? `› ${q.text}` : q.text))); log.scrollTop = log.scrollHeight; const bar_ = $('ls-share'); if (bar_ && r.job) { bar_.value = r.job.done / r.job.lines; $('ls-job').textContent = `line ${r.job.done} of ${r.job.lines}, ${lasts(r.job.seconds)}${r.job.paused ? ', paused' : ''}`; } return true; }
async function poll() { if (polling) return; polling = 1; try { while (active() && mode === 'machine') { try { heard(await ask({ do: 'machine', what: 'status', after: logAt })); } catch { /* the Lab says so itself */ } await new Promise((r) => setTimeout(r, machine.connected ? 250 : 1500)); } } finally { polling = 0; } }
const overrides = () => h('div', { class: 'ls-over' }, [['speed', 'Speed'], ['power', 'Power']].map(([k, t]) => h('div', {}, h('span', {}, t), h('button', { type: 'button', 'aria-label': `${t} less`, onclick: trying(() => run('override', { of: k, change: -10 })) }, '−10'), h('b', {}, `${machine.over?.[k] ?? 100} %`), h('button', { type: 'button', 'aria-label': `${t} more`, onclick: trying(() => run('override', { of: k, change: 10 })) }, '+10'), h('button', { type: 'button', title: 'Back to 100 %', onclick: trying(() => run('override', { of: k, change: 0 })) }, '100'))));
async function start() {
  const r = await ask({ do: 'checks', design: pool.plain(doc) }), bad = r.checks.filter((c) => c.level === 'error'); if (bad.length && !await askSure(`${bad[0].text}${bad.length > 1 ? `, and ${bad.length - 1} more` : ''}.\nStart the job even so?`, { ok: 'Start' })) return;
  if (!await askSure('The laser will burn now.\nIs the lid closed or are goggles on, is the exhaust running, and does somebody stay beside it?', { ok: 'Start burning' })) return;
  const said = await run('start', { design: pool.plain(doc) }); if (said.problems) { if (await askSure(`${said.problems.join('.\n')}.\nStart even so?`, { ok: 'Start' })) await run('start', { design: pool.plain(doc), anyway: true }); }
}
function machineSide() {
  const m = machine, jog = (x, y) => h('button', { type: 'button', 'aria-label': `Move ${x > 0 ? 'right' : x < 0 ? 'left' : ''}${y > 0 ? ' to the rear' : y < 0 ? ' to the front' : ''}`.trim(), onclick: trying(() => { const z = doc.machine.zero || 'front-left'; return run('jog', { x: x * jogStep * (z.endsWith('right') ? -1 : 1), y: y * jogStep * (z.startsWith('rear') ? -1 : 1), speed: jogSpeed }); }) }, { '-1,1': '↖', '0,1': '↑', '1,1': '↗', '-1,0': '←', '1,0': '→', '-1,-1': '↙', '0,-1': '↓', '1,-1': '↘' }[`${x},${y}`]);
  if (!m.connected) return [h('h2', {}, 'Connect a laser'), m.fault ? h('p', { class: 'hl-warn' }, m.fault) : '', h('p', { class: 'hl-note' }, 'For controllers with GRBL 1.1, grblHAL or FluidNC.'),
    h('label', { class: 'hl-field' }, h('span', {}, 'Where'), h('select', { id: 'ls-where', onchange: (e) => { $('ls-net').hidden = e.target.value !== 'net'; $('ls-haste').hidden = e.target.value !== 'pretended'; } }, h('option', { value: 'pretended' }, 'A pretended machine, to practise'), ports.map((p) => h('option', { value: p.port }, `${p.port}${p.about ? `: ${p.about}` : ''}`)), h('option', { value: 'net' }, 'In the network')), h('button', { type: 'button', title: 'Look for ports again', onclick: trying(async () => { ports = (await ask({ do: 'machine', what: 'ports' })).ports; side(); }) }, '↻')),
    h('div', { id: 'ls-net', hidden: true }, h('label', { class: 'hl-field' }, h('span', {}, 'Address'), h('input', { id: 'ls-address', placeholder: '192.168.1.30:23' }), h('i'))), h('div', { id: 'ls-haste' }, field('Runs faster by', 'So that one need not wait', { value: haste, low: 1, high: 200, f: 'haste', put: (v) => { haste = v || 1; } })), h('label', { class: 'hl-field' }, h('span', {}, 'Speed of the port'), h('select', { id: 'ls-baud' }, ['115200', '230400', '250000', '921600', '57600'].map((v) => h('option', {}, v))), h('i', {}, 'baud')),
    h('button', { type: 'button', class: 'primary', onclick: trying(async () => { let where = $('ls-where').value; if (where === 'net') { where = $('ls-address').value.trim(); if (!/:\d+$/.test(where)) where += ':23'; } logs = []; logAt = 0; await run('connect', { where, baud: Number($('ls-baud').value), haste, width: doc.machine.width, height: doc.machine.height, full: doc.machine.full }); poll(); }) }, 'Connect')];
  const idle = m.state === 'Idle' && !m.job;
  return [h('div', { class: 'ls-state' }, h('b', { class: m.state }, { Idle: 'Ready', Run: 'Running', Hold: 'Paused', Alarm: 'Locked', Jog: 'Moving', Home: 'Homing', Check: 'Checks only', Door: 'Door is open', Connecting: 'Connecting…' }[m.state] || m.state), h('span', {}, m.version), h('button', { type: 'button', onclick: trying(() => run('disconnect')) }, 'Disconnect')), m.fault ? h('p', { class: 'hl-warn' }, m.fault) : '',
    h('dl', { class: 'ls-live' }, h('dt', {}, 'Head at'), h('dd', { id: 'ls-pos' }), h('dt', {}, 'Now'), h('dd', { id: 'ls-feed' })),
    h('div', { class: 'btn-row' }, h('button', { type: 'button', disabled: !!m.job, onclick: trying(() => run('home')) }, 'Home'), h('button', { type: 'button', disabled: m.state !== 'Alarm', onclick: trying(() => run('unlock')) }, 'Unlock'), h('button', { type: 'button', disabled: !idle, title: 'This place becomes 0, 0 for jobs that begin at the zero you set', onclick: trying(() => run('zero')) }, 'Set zero here')),
    h('div', { class: 'ls-jog' }, [[-1, 1], [0, 1], [1, 1], [-1, 0], null, [1, 0], [-1, -1], [0, -1], [1, -1]].map((q) => (q ? jog(...q) : h('button', { type: 'button', 'aria-label': 'Stop moving', onclick: trying(() => run('jog_stop')) }, '■')))), h('div', { class: 'ls-two' }, choice('Step', '', String(jogStep), ['0.1', '1', '10', '50', '100'].map((v) => [v, `${v} mm`]), (v) => { jogStep = Number(v); }, 'jogstep'), field('Speed', '', { value: jogSpeed, unit: 'mm/s', low: 0.1, high: 1000, f: 'jogspeed', put: (v) => { jogSpeed = v || 50; } })),
    h('h4', {}, 'The job'), m.job ? [h('progress', { id: 'ls-share', max: 1, value: 0 }), h('p', { class: 'hl-note', id: 'ls-job' }), h('div', { class: 'btn-row' }, m.job.paused ? h('button', { type: 'button', class: 'primary', onclick: trying(() => run('go_on')) }, 'Go on') : h('button', { type: 'button', onclick: trying(() => run('pause')) }, 'Pause'), h('button', { type: 'button', class: 'ls-stop', onclick: trying(() => run('stop')) }, 'Stop'))]
      : [h('div', { class: 'btn-row' }, h('button', { type: 'button', disabled: !idle, title: 'The head goes around the job', onclick: trying(() => run('frame', { design: pool.plain(doc), light, hull: false })) }, 'Frame'), h('button', { type: 'button', disabled: !idle, title: 'Around the outline instead of the box', onclick: trying(() => run('frame', { design: pool.plain(doc), light, hull: true })) }, 'Frame its outline'), h('button', { type: 'button', class: 'primary', disabled: !idle, onclick: trying(start) }, 'Start')), choice('Light while framing', 'A weak spot, to see where it goes. Goggles on', String(light), [['0', 'none'], ['0.5', '0.5 %'], ['1', '1 %'], ['2', '2 %']], (v) => { light = Number(v); }, 'light'), m.last ? h('p', { class: m.last.why ? 'hl-warn' : 'hl-note' }, m.last.why ? `The last job ended after line ${m.last.done} of ${m.last.lines}: ${m.last.why}` : `The last job was done in ${lasts(m.last.seconds)}.`) : ''], overrides(),
    h('h4', {}, 'Console'), h('div', { id: 'ls-log', class: 'ls-log', role: 'log' }), h('form', { onsubmit: trying(async (e) => { e.preventDefault(); const q = e.target.elements.line, v = q.value.trim(); if (!v) return; q.value = ''; await run('send', { line: v }); }) }, h('input', { name: 'line', placeholder: 'G-code or $$', 'aria-label': 'G-code for the machine', 'data-f': 'console', autocomplete: 'off', disabled: !!m.job }))];
}

// -- files and dialogs --------------------------------------------------------------------------------------------------------------------------
async function save(as) {
  let to = as ? '' : name; if (!to) { to = (await askText({ title: 'Save the drawing', label: `Its name (kept in ${known.folder})`, value: name || doc.name || 'My drawing', ok: 'Save' }) || '').trim(); if (!to) return; } const sent = () => pool.plain({ ...doc, name: to });
  let done = await ask({ do: 'save', name: to, design: sent(), over: to === name }); if (done.exists) { if (!await askSure(`There is a drawing ${to} already.\nWrite over it?`)) return; done = await ask({ do: 'save', name: to, design: sent(), over: true }); } name = to; doc.name = to; dirty = false; known.designs = done.designs; bar(); toast(`Saved: ${done.saved}`);
}
const leave = async () => !doc || !dirty || !doc.shapes.length || askSure('The drawing has changes that are not saved.\nDiscard them?');
const called = () => (name || doc.name || 'laser').replace(/[^\w.-]+/g, '-');
async function gcode() { $('ls-said').textContent = 'writing the G-code…'; let text; try { ({ text } = await ask({ do: 'gcode', design: pool.plain(doc), title: name || doc.name })); } finally { $('ls-said').textContent = ''; } saveFile(text, `${called()}.gcode`, 'text/plain'); toast(`${called()}.gcode: ${text.split('\n').length - 1} lines`); }
async function bring(files) {
  for (const file of files) { const r = await askRaw(`file?name=${encodeURIComponent(file.name)}`, file, true); if (!r.shapes.length) { toast(`${file.name}: there is nothing in it that can be drawn`, true); continue; }
    edit(() => { const map = new Map(), groups = new Map(); for (const q of r.layers) { const like = doc.layers.find((l) => l.steps[0].mode === q.steps[0].mode && (q.steps[0].mode === 'picture' || l.colour.toLowerCase() === q.colour.toLowerCase())); if (like) map.set(q.id, like.id); else { const id = `l${Date.now().toString(36)}${map.size}`; doc.layers.push({ ...q, id, steps: q.steps.map((t) => ({ ...known.step, ...doc.layers.findLast((l) => l.steps[0].mode === t.mode)?.steps[0], ...t })) }); map.set(q.id, id); } }
      const rows = copies(r.shapes.map((s) => ({ ...s, layer: map.get(s.layer) })), ONE, groups); sel = new Set(rows.map((s) => s.id)); const b = box(rows); if (b && (b.x < 0 || b.y < 0 || b.x + b.w > doc.machine.width || b.y + b.h > doc.machine.height)) rows.forEach((s) => change(s, { m: times(shift(doc.sheet.x + 5 - b.x, doc.sheet.y + 5 - b.y), s.m) })); tab = 'shape'; });
    if (r.notes.length) toast(`${file.name}: ${r.notes.join('; ')}`, true); }
}
async function extras() { const r = await extraWindow(known, fontsOf()); if (!r) return; setMode('draw'); tool = 'select'; edit(() => { const c = toSheet(canvas.clientWidth / 2, canvas.clientHeight / 2), made = []; r.parts.forEach((part, n) => { const group = `x${Date.now().toString(36)}${n}`; for (const [kind, paths] of Object.entries(part)) if (paths.length) made.push(add({ layer: layerFor(kind), paths, group })); }); const b = box(made), x = b.w <= doc.sheet.w && b.h <= doc.sheet.h ? Math.max(doc.sheet.x, Math.min(doc.sheet.x + doc.sheet.w - b.w, c[0] - b.w / 2)) : doc.sheet.x, y = b.h <= doc.sheet.h && b.w <= doc.sheet.w ? Math.max(doc.sheet.y, Math.min(doc.sheet.y + doc.sheet.h - b.h, c[1] - b.h / 2)) : doc.sheet.y; made.forEach((s) => change(s, { m: shift(x - b.x, y - b.y) })); sel = new Set(made.map((s) => s.id)); }); }
async function library() { const q = doc.layers.find((l) => l.id === layer), steps = await libraryWindow(known, q); if (steps) edit(() => { q.steps = structuredClone(steps); stepAt = 0; }); }
async function card() { const q = doc.layers.find((l) => l.id === layer), made = await cardWindow(known, { ...q.steps[stepAt] }, doc.machine); if (!made || !await leave()) return; show(made, ''); dirty = true; bar(); }
function commandsWindow() { const rows = COMMANDS.map(([words, args, what]) => h('tr', {}, h('td', {}, h('code', {}, words.split(' ').join(' or '))), h('td', {}, args), h('td', {}, what))); import('./store.js').then(({ showModal }) => showModal('Commands', h('div', {}, h('p', {}, 'Type a command in the line under the drawing, or just begin to type over the drawing. Points are 10,20; @5,0 counts from the last point; @20<45 is a distance and an angle. A drawing command without numbers takes up its tool.'), h('table', { class: 'hl-table' }, h('tbody', {}, rows)), h('p', {}, 'Keys: Ctrl+Z and Ctrl+Shift+Z, Ctrl+C, X, V, D, A, G, S; Delete; arrows move by 1 mm, with Shift by 10 mm, with Ctrl by 0.1 mm; the wheel zooms, the right or middle button or the space bar moves the view.')))); }

async function enter() { if (!known) { try { known = await ask({ do: 'list' }); } catch (e) { $('ls-said').textContent = /not found/i.test(e.message) ? 'The Lab that runs is older than this page: start it again.' : e.message; throw e; } show(fresh(), ''); ports = (await ask({ do: 'machine', what: 'ports' })).ports; machine = await ask({ do: 'machine', what: 'status' }); fontsOf(); } else { paint(); if (mode === 'machine') poll(); } }
$('ls-pick').onchange = trying(async () => { const to = $('ls-pick').value; if (!to || !await leave()) { bar(); return; } show((await ask({ do: 'open', name: to })).design, to); });
$('ls-new').onclick = trying(async () => { if (await leave()) show(fresh(), ''); }); $('ls-save').onclick = trying(() => save(false)); $('ls-saveas').onclick = trying(() => save(true));
$('ls-undo').onclick = () => back(past, ahead); $('ls-redo').onclick = () => back(ahead, past); $('ls-open').onclick = () => $('ls-file').click(); $('ls-file').onchange = trying(async (e) => { const files = [...e.target.files]; e.target.value = ''; if (files.length) { if (mode !== 'draw') setMode('draw'); await bring(files); } });
$('ls-out').onchange = trying(async () => { const to = $('ls-out').value; $('ls-out').value = ''; if (to === 'gcode') return gcode(); if (!to) return undefined; if (!doc.shapes.length) throw new Error('The drawing is empty'); saveFile(await askRaw('write', { design: pool.plain(doc), ending: to }), `${called()}${to}`, 'application/octet-stream'); return undefined; });
$('ls-extra').onclick = trying(extras); $('ls-fit').onclick = () => fit(); $('ls-help').onclick = commandsWindow;
for (const b of $('ls-modes').children) b.onclick = () => setMode(b.dataset.mode);
$('ls-run').onclick = play; $('ls-clock').oninput = () => { clock = Number($('ls-clock').value); paint(); playBar(); }; $('ls-faster').onchange = () => { speedUp = Number($('ls-faster').value); };
$('ls-type').onkeydown = (e) => { if (e.key === 'Enter') { const v = e.target.value.trim(); e.target.value = ''; if (!v && typed) trying(command)(typed); else if (v) { typed = v.split(/\s/)[0]; trying(command)(v); } } else if (e.key === 'Escape') { e.target.value = ''; canvas.focus(); } };
const stage = $('ls-stage'); stage.ondragover = (e) => { if (e.dataTransfer.types.includes('Files')) e.preventDefault(); }; stage.ondrop = trying(async (e) => { if (!e.dataTransfer.files.length) return; e.preventDefault(); if (mode !== 'draw') setMode('draw'); await bring([...e.dataTransfer.files]); });
document.addEventListener('keyup', (e) => { if (e.key === ' ') space = false; });
document.addEventListener('keydown', (e) => {
  if (!active() || !doc || e.target.matches('input, textarea, select') || document.querySelector('.picker, dialog[open], #modal:not(.hidden)')) return; const ctrl = e.ctrlKey || e.metaKey, k = e.key.toLowerCase(), stop = () => { e.preventDefault(); e.stopImmediatePropagation(); };
  const act = { z: () => (e.shiftKey ? back(ahead, past) : back(past, ahead)), y: () => back(ahead, past), s: trying(() => save(e.shiftKey)) }; if (mode === 'draw') Object.assign(act, { c: trying(DO.copy), x: trying(DO.cut), v: trying(DO.paste), d: trying(DO.duplicate), a: DO.all, g: trying(e.shiftKey ? DO.ungroup : DO.group) });
  if (ctrl && !e.altKey && act[k]) { stop(); act[k](); return; } if (mode !== 'draw' || ctrl && !k.startsWith('arrow')) return;
  if (e.key === 'Escape') { stop(); if (drag?.before) canvas.onpointercancel(); if (pen) finish(false); else if (tool !== 'select') setTool('select'); else { sel = new Set(); side(); paint(); } }
  else if (e.key === 'Enter' && pen) { stop(); finish(false); } else if (e.key === 'Enter' && typed) { stop(); trying(command)(typed); } else if ((e.key === 'Delete' || e.key === 'Backspace') && sel.size) { stop(); trying(DO.delete)(); }
  else if (k.startsWith('arrow') && sel.size) { stop(); const d = e.shiftKey ? 10 : ctrl ? 0.1 : 1; moveAll(shift({ arrowleft: -d, arrowright: d }[k] || 0, { arrowup: d, arrowdown: -d }[k] || 0)); }
  else if (e.key === ' ' && document.activeElement === canvas) { stop(); space = true; } else if (/^[a-z]$/i.test(e.key) && !e.altKey && (document.activeElement === canvas || document.activeElement === document.body)) { stop(); const q = $('ls-type'); q.focus(); q.value = e.key; }
}, true);
/** Drawings that another workspace sends here (gears.js). */
document.addEventListener('laser:add', trying(async (e) => { for (let n = 0; n < 100 && !doc; n++) await new Promise((r) => { setTimeout(r, 100); }); if (mode !== 'draw') setMode('draw'); const had = new Set(doc.layers.map((q) => q.id)); await bring(e.detail); const to = layerFor('cut'); for (const s of chosen()) change(s, { layer: to }); doc.layers = doc.layers.filter((q) => had.has(q.id) || q.id === to); changed(); }));
new ResizeObserver(() => { if (active() && doc) { if (!canvas.dataset.seen) { canvas.dataset.seen = '1'; fit(); } paint(); } }).observe(canvas);
new MutationObserver(() => { if (active()) trying(enter)(); }).observe($('ws-laser'), { attributes: true, attributeFilter: ['class'] });
new MutationObserver(paint).observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] }); if (active()) trying(enter)();
