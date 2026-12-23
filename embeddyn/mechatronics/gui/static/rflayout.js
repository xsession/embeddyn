// embeddyn Lab: the layout editor of the RF design. The copper is made by the server from the circuit (embeddyn/rf/design/layout.py); what is moved,
// turned, bent or drawn here is kept in the design under `layout`, in millimetres and degrees, so every export and the field study follow it.
import { open as openMenu } from './contextmenu.js';

const NS = 'http://www.w3.org/2000/svg', DEG = 180 / Math.PI;
const round = (v, d = 4) => Number(v.toFixed(d));
const view = { key: '', x: 0, y: 0, k: 20, tool: 'select', grid: '0.1' };           // the middle of the picture in mm, pixels per mm
let ed = null;                                                                      // the editor on screen
const s = { sel: null, r: null, drag: null, draft: null, hover: null, busy: false, again: false, error: '' };

export const layoutOpen = () => !!ed?.svg.isConnected;
export function layoutRefresh() { if (layoutOpen()) load(); }
/** Something was chosen in the schematic. */
export function layoutSelect(id) { if (layoutOpen() && (s.sel?.kind !== 'part' ? id : s.sel.id !== id)) { s.sel = id ? { kind: 'part', id } : null; panel(); draw(); } }

export function openLayout(host, kit) {
  const { h } = kit, svg = document.createElementNS(NS, 'svg');
  svg.setAttribute('class', 'rfd-copper'); svg.setAttribute('tabindex', '0'); svg.setAttribute('role', 'application');
  svg.setAttribute('aria-label', 'The copper. Drag a part to move it, R turns it, arrows shift it; the wheel zooms, dragging an empty place moves the picture.');
  ed = { kit, svg, side: h('div', { class: 'rfd-form' }), checks: h('div', { class: 'rfd-form' }), tools: h('div', { class: 'rfl-bar' }), where: h('span', { class: 'rfl-where', role: 'status' }) };
  host.replaceChildren(h('div', { class: 'rfd-split rfl' }, h('div', { class: 'rfl-side' }, ed.side, ed.checks, kit.files), h('div', { class: 'rfl-main' }, ed.tools, svg, ed.where)));
  const key = `${kit.doc().id}`;
  if (view.key !== key) { view.key = ''; s.sel = null; s.r = null; }
  s.draft = null; s.drag = null;
  if (kit.selected()) s.sel = { kind: 'part', id: kit.selected() };
  svg.addEventListener('pointerdown', down); svg.addEventListener('pointermove', move); svg.addEventListener('pointerup', up); svg.addEventListener('pointercancel', up);
  svg.addEventListener('wheel', (e) => { e.preventDefault(); const a = at(e); view.k = Math.max(0.5, Math.min(4000, view.k * 1.0015 ** -e.deltaY)); const b = at(e); view.x += a[0] - b[0]; view.y += a[1] - b[1]; draw(); }, { passive: false });
  svg.addEventListener('pointerleave', () => { if (!s.drag) { s.hover = null; where(); } }); svg.addEventListener('contextmenu', menu); svg.addEventListener('dblclick', (e) => { if (s.draft?.points) { e.preventDefault(); finish(); } }); svg.addEventListener('keydown', keys);
  new ResizeObserver(() => { if (layoutOpen()) { if (s.r && !view.key) fit(); draw(); } }).observe(svg);
  bar(); panel(); load();
}

// -- the design ---------------------------------------------------------------------------------------------------------------------------
const have = () => ed.kit.doc().layout || {};
const kept = () => (ed.kit.doc().layout ||= {});
const own = (id) => ((kept().parts ||= {})[id] ||= {});
const partOf = (id) => s.r?.parts.find((p) => p.id === id);
const rawOf = (id) => ed.kit.doc().parts.find((p) => p.id === id);
const extraOf = (sel = s.sel) => (sel?.kind === 'copper' ? (have().copper || []) : sel?.kind === 'via' ? (have().vias || []) : []).find((c) => c.id === sel.id);
/** Drops what says nothing, so that an untouched design has no layout at all. */
function tidy() {
  const doc = ed.kit.doc(), l = doc.layout; if (!l) return;
  for (const [id, o] of Object.entries(l.parts || {})) { for (const [k, v] of Object.entries(o)) if (v == null || v === 0 || v === '' || (Array.isArray(v) && !v.length)) delete o[k]; if (!Object.keys(o).length || !rawOf(id)) delete l.parts[id]; }
  for (const k of ['parts', 'copper', 'vias']) if (l[k] && !(Array.isArray(l[k]) ? l[k].length : Object.keys(l[k]).length)) delete l[k];
  if (!Object.keys(l).length) delete doc.layout;
}
function edit(work, done = true) { ed.kit.edit(() => { work(); tidy(); }, done); load(); }
/** The copper again; while one answer is on its way only the newest question waits. */
async function load() {
  if (s.busy) { s.again = true; return; }
  s.busy = true;
  const e = ed;
  try { s.r = await e.kit.act('layout', {}); s.error = ''; } catch (error) { s.error = error.message; }
  s.busy = false;
  if (e !== ed) { s.r = null; s.again = false; if (layoutOpen()) load(); return; }              // the page was opened anew meanwhile: ask for its own
  if (!layoutOpen()) { s.again = false; return; }
  if (s.again) { s.again = false; load(); if (!s.drag) return; }
  if (s.drag?.start && s.r) s.drag.moving ||= new Set(s.r.parts.filter((p) => { const q = s.drag.start.parts.find((x) => x.id === p.id); return q && Math.hypot(q.at[0] - p.at[0], q.at[1] - p.at[1]) > 1e-8; }).map((p) => p.id));
  if (!view.key && s.r) fit();
  if (!s.drag) { if (s.sel?.kind === 'part' ? !partOf(s.sel.id) : s.sel && !extraOf()) s.sel = null; renew(); checks(); }
  draw();
}

/** The side panel again, unless somebody is typing in it; the same field keeps the focus. */
function renew() {
  const all = () => [...ed.side.querySelectorAll('input, select, button')], now = document.activeElement, i = all().indexOf(now);
  if (now?.dataset?.typing && i >= 0) return;
  panel(); if (i >= 0) all()[i]?.focus({ preventScroll: true });
}

// -- the picture ---------------------------------------------------------------------------------------------------------------------------
const size = () => { const r = ed.svg.getBoundingClientRect(); return [r.width || 600, r.height || 400]; };
/** The place under the pointer in mm, y up. */
function at(e) { const r = ed.svg.getBoundingClientRect(); return [view.x + (e.clientX - r.left - r.width / 2) / view.k, view.y - (e.clientY - r.top - r.height / 2) / view.k]; }
function fit() {
  const b = s.r?.box; if (!b) return;
  const [w, hgt] = size(), x = b.map((v) => v * 1e3);
  if (w < 40) return;
  view.key = `${ed.kit.doc().id}`; view.x = (x[0] + x[2]) / 2; view.y = (x[1] + x[3]) / 2;
  view.k = Math.max(0.5, Math.min(400, 0.82 * w / Math.max(x[2] - x[0], 1), 0.82 * hgt / Math.max(x[3] - x[1], 1)));
}
const el = (tag, attrs, ...kids) => { const e = document.createElementNS(NS, tag); for (const [k, v] of Object.entries(attrs)) if (v != null && v !== false) e.setAttribute(k, v); e.append(...kids); return e; };
const flat = (points) => points.map(([x, y]) => `${round(x * 1e3, 5)},${round(-y * 1e3, 5)}`).join(' ');
const nice = (v) => { const p = 10 ** Math.floor(Math.log10(v)), q = v / p; return (q > 5 ? 10 : q > 2 ? 5 : q > 1 ? 2 : 1) * p; };
function draw() {
  if (!layoutOpen()) return;
  const { svg } = ed, [w, hgt] = size(), px = 1 / view.k, x0 = view.x - w / 2 * px, y0 = -view.y - hgt / 2 * px, r = s.r;
  svg.setAttribute('viewBox', `${x0} ${y0} ${w * px} ${hgt * px}`);
  const step = nice(28 * px), out = [];
  let grid = '';
  if (w * px / step < 300) { for (let x = Math.ceil(x0 / step) * step; x < x0 + w * px; x += step) grid += `M${round(x, 5)} ${y0}v${hgt * px}`; for (let y = Math.ceil(y0 / step) * step; y < y0 + hgt * px; y += step) grid += `M${x0} ${round(y, 5)}h${w * px}`; }
  out.push(el('path', { class: 'grid', d: grid }), el('path', { class: 'axes', d: `M${x0} 0h${w * px}M0 ${y0}v${hgt * px}` }));
  if (r) {
    const bad = new Set(r.checks.flatMap((c) => (c.kind === 'open' ? [] : [c.part])));
    const top = (q) => s.sel?.id === q.part;                                            // what is chosen lies on top, so that it can be taken hold of
    for (const q of [...r.shapes.filter((q) => !top(q)), ...r.shapes.filter(top)]) {
      const kind = q.extra ? 'copper' : 'part', on = s.sel?.kind === kind && s.sel.id === q.part;
      out.push(el('polygon', { points: flat(q.points), class: `cu ${kind}${on ? ' sel' : ''}${bad.has(q.part) ? ' bad' : ''}`, 'data-kind': kind, 'data-id': q.part }, el('title', {}, title(q.part, kind))));
    }
    for (const v of r.vias) { const on = v.id && s.sel?.kind === 'via' && s.sel.id === v.id; out.push(el('circle', { cx: v.x * 1e3, cy: -v.y * 1e3, r: v.d * 500 + 0.15, class: `ring${on ? ' sel' : ''}`, 'data-kind': v.id ? 'via' : 'part', 'data-id': v.id || v.part }), el('circle', { cx: v.x * 1e3, cy: -v.y * 1e3, r: v.d * 500, class: 'hole' })); }
    for (const c of r.checks) if (c.to) out.push(el('path', { class: 'open', d: `M${c.x * 1e3} ${-c.y * 1e3}L${c.to[0] * 1e3} ${-c.to[1] * 1e3}` }));
    for (const p of r.ports) { const x = p.x * 1e3, y = -p.y * 1e3, m = [(r.box[0] + r.box[2]) * 500, (r.box[1] + r.box[3]) * 500], a = Math.atan2(p.y * 1e3 - m[1], x - m[0]); out.push(el('circle', { cx: x, cy: y, r: 5 * px, class: 'port' }), el('text', { x: x + 14 * px * Math.cos(a), y: y - 14 * px * Math.sin(a) + 4 * px, 'font-size': 11 * px, class: 'port-name' }, `P${p.n}`)); }
    if (view.k > 9 || r.parts.length < 14) for (const p of r.parts) { const m = middle(p); if (m) out.push(el('text', { x: m[0], y: m[1] + 4 * px, 'font-size': 11 * px, class: `name${s.sel?.id === p.id ? ' sel' : ''}` }, p.id)); }
    out.push(...handles(px));
  }
  if (s.draft) {
    const d = s.draft, p = d.rect ? [d.rect[0], [d.to[0], d.rect[0][1]], d.to, [d.rect[0][0], d.to[1]]] : [...(d.points || []), d.to].filter(Boolean);
    if (p.length) out.push(el(d.rect || p.length > 2 ? 'polygon' : 'polyline', { class: 'draft', points: p.map(([x, y]) => `${x},${-y}`).join(' ') }));
    if (d.ruler && d.to) { const [a, b] = [d.ruler, d.to]; out.push(el('path', { class: 'ruler', d: `M${a[0]} ${-a[1]}L${b[0]} ${-b[1]}` }), el('text', { x: b[0] + 8 * px, y: -b[1] - 8 * px, 'font-size': 12 * px, class: 'ruler-text' }, `${Math.hypot(b[0] - a[0], b[1] - a[1]).toFixed(3)} mm`)); }
  }
  svg.replaceChildren(...out);
  svg.dataset.tool = view.tool;
  if (s.error) ed.where.textContent = s.error; else where(s.hover);
}
const title = (id, kind) => { const p = kind === 'part' && rawOf(id); return p ? `${id}: ${ed.kit.spec(p.type).title}, ${p.nodes.join(' – ')}` : `${id}: copper drawn by hand`; };
function middle(p) {
  if (p.middle) { const t = along(p, 0.5 * p.length); return [t.x * 1e3, -t.y * 1e3]; }
  return p.pads ? [p.at[0] * 1e3, -p.at[1] * 1e3] : null;
}
/** The place `way` metres along a line, and its direction there. */
function along(p, way) {
  const m = p.middle; let left = way;
  for (let i = 1; i < m.length; i++) { const [a, b] = [m[i - 1], m[i]], l = Math.hypot(b[0] - a[0], b[1] - a[1]); if (left <= l || i === m.length - 1) { const t = l ? left / l : 0; return { x: a[0] + (b[0] - a[0]) * t, y: a[1] + (b[1] - a[1]) * t, turn: Math.atan2(b[1] - a[1], b[0] - a[0]) }; } left -= l; }
  return { x: m[0][0], y: m[0][1], turn: 0 };
}
/** How far along its line a place in mm lies. */
function wayAt(p, [x, y]) {
  let best = { d: 1e9, way: 0 }, gone = 0;
  p.middle.slice(1).forEach((b, i) => { const a = p.middle[i], u = [b[0] - a[0], b[1] - a[1]], l = Math.hypot(...u) || 1e-12, t = Math.max(0, Math.min(l, ((x / 1e3 - a[0]) * u[0] + (y / 1e3 - a[1]) * u[1]) / l)), d = Math.hypot(a[0] + u[0] / l * t - x / 1e3, a[1] + u[1] / l * t - y / 1e3); if (d < best.d) best = { d, way: gone + t }; gone += l; });
  return best.way;
}
function handles(px) {
  const out = [], put = (x, y, name, cls = '', tip = '') => out.push(el('circle', { cx: x, cy: -y, r: 5.5 * px, class: `grip ${cls}`, 'data-grip': name }, el('title', {}, tip)));
  if (s.sel?.kind === 'part') {
    const p = partOf(s.sel.id); if (!p) return out;
    const t = p.at[2], [cx, cy] = p.middle ? [p.at[0] * 1e3, p.at[1] * 1e3] : [p.at[0] * 1e3, p.at[1] * 1e3];
    if (p.type === 'VIA') return out;
    const far = p.middle ? -26 * px : 26 * px + Math.max(...p.pads.map((q) => Math.abs(q.x) + q.w / 2));
    out.push(el('path', { class: 'arm', d: `M${cx} ${-cy}L${cx + far * Math.cos(t)} ${-(cy + far * Math.sin(t))}` }));
    put(cx + far * Math.cos(t), cy + far * Math.sin(t), 'turn', 'turn', 'Turn (hold Shift for any angle)');
    if (p.middle && p.type !== 'MCLIN') {
      const e = p.middle.at(-1), m = along(p, p.length / 2);
      put(e[0] * 1e3, e[1] * 1e3, 'length', '', 'Length');
      put(m.x * 1e3 - (p.width * 500 + 9 * px) * Math.sin(m.turn), m.y * 1e3 + (p.width * 500 + 9 * px) * Math.cos(m.turn), 'width', '', 'Width');
      (have().parts?.[p.id]?.corners || []).forEach((c, i) => { const q = along(p, c.at / 1e3); put(q.x * 1e3, q.y * 1e3, `corner:${i}`, 'corner', 'Move the bend along the line'); });
    }
  } else if (s.sel?.kind === 'copper') (extraOf()?.points || []).forEach(([x, y], i) => put(x, y, `point:${i}`, '', 'Move the corner'));
  return out;
}
function where(p) {
  const r = s.r; if (!r || s.error) return;
  const [a, b, c, d] = r.box.map((v) => v * 1e3), n = r.checks.length;
  ed.where.textContent = `${p ? `X ${p[0].toFixed(3)}  Y ${p[1].toFixed(3)} mm  ·  ` : ''}${(c - a).toFixed(1)} × ${(d - b).toFixed(1)} mm, ${r.vias.length} via${r.vias.length === 1 ? '' : 's'}, ${n ? `${n} thing${n > 1 ? 's' : ''} to look at` : 'everything meets as in the circuit'}`;
}

// -- the pointer ---------------------------------------------------------------------------------------------------------------------------
const snap = (v) => { const g = Number(view.grid); return g ? round(Math.round(v / g) * g, 4) : round(v, 4); };
const spot = ([x, y]) => [snap(x), snap(y)];
function choose(sel) { s.sel = sel; ed.kit.select(sel?.kind === 'part' ? sel.id : ''); panel(); draw(); }
function down(e) {
  ed.svg.focus({ preventScroll: true });
  const p = at(e), t = e.target;
  if (e.button === 1 || (e.button === 0 && view.tool === 'select' && !t.dataset.id && !t.dataset.grip)) { e.preventDefault(); s.drag = { pan: [e.clientX, e.clientY, view.x, view.y] }; ed.svg.setPointerCapture(e.pointerId); return; }
  if (e.button) return;
  const q = spot(near(p));
  if (view.tool === 'copper') { if (e.detail > 1) return; (s.draft ||= { points: [] }).points.push(q); s.draft.to = q; draw(); return; }
  if (view.tool === 'rect') { s.draft = { rect: [q], to: q }; ed.svg.setPointerCapture(e.pointerId); return; }
  if (view.tool === 'ruler') { s.draft = { ruler: p, to: p }; ed.svg.setPointerCapture(e.pointerId); return; }
  if (view.tool === 'via') { const id = free('via'); edit(() => (kept().vias ||= []).push({ id, x: q[0], y: q[1], d: 0.3 })); choose({ kind: 'via', id }); return; }
  if (t.dataset.grip) { grip(t.dataset.grip, p); ed.svg.setPointerCapture(e.pointerId); return; }
  const sel = { kind: t.dataset.kind, id: t.dataset.id };
  if (s.sel?.id !== sel.id || s.sel.kind !== sel.kind) choose(sel);
  const o = sel.kind === 'part' ? partOf(sel.id) : extraOf(sel);
  if (o) { s.drag = { sel, from: p, start: s.r, was: sel.kind === 'part' ? [o.at[0] * 1e3, o.at[1] * 1e3, o.at[2] * DEG] : JSON.parse(JSON.stringify(o)), px: [e.clientX, e.clientY] }; ed.svg.setPointerCapture(e.pointerId); }
}
/** A copper corner or an end of a part close to the pointer draws it on. */
function near(p, reach = 9) {
  let best = null, d = reach / view.k;
  for (const q of s.r?.parts.flatMap((x) => x.pins) || []) { const l = Math.hypot(q.x * 1e3 - p[0], q.y * 1e3 - p[1]); if (l < d) { d = l; best = [q.x * 1e3, q.y * 1e3]; } }
  return best || p;
}
function grip(name, from) {
  const p = s.sel.kind === 'part' && partOf(s.sel.id), raw = p && rawOf(p.id);
  if (['length', 'width'].includes(name) && !(ed.kit.parse(raw[name === 'length' ? 'l' : 'w']) > 0)) { ed.kit.toast(`${p.id}’s ${name} is a variable: change it at the left, under Variables`, true); return; }
  s.drag = { grip: name, from, part: p, start: s.r, sel: s.sel };
}
function move(e) {
  const p = at(e), d = s.drag;
  if (s.draft && !s.draft.done) { s.draft.to = s.draft.ruler ? p : spot(near(p)); draw(); where(p); return; }
  s.hover = p; where(p);
  if (!d) return;
  if (d.pan) { view.x = d.pan[2] - (e.clientX - d.pan[0]) / view.k; view.y = d.pan[3] + (e.clientY - d.pan[1]) / view.k; d.moved = true; draw(); return; }
  if (d.px && !d.moved && Math.hypot(e.clientX - d.px[0], e.clientY - d.px[1]) < 4) return;
  d.moved = true;
  if (d.grip) pull(d, p, e.shiftKey); else carry(d, p);
}
/** A part, a piece of copper or a via follows the pointer; an end near one it belongs to snaps onto it. */
function carry(d, p) {
  const by = [p[0] - d.from[0], p[1] - d.from[1]];
  if (d.sel.kind === 'copper') { const to = spot([d.was.points[0][0] + by[0], d.was.points[0][1] + by[1]]), m = [to[0] - d.was.points[0][0], to[1] - d.was.points[0][1]]; edit(() => { extraOf(d.sel).points = d.was.points.map(([x, y]) => [round(x + m[0]), round(y + m[1])]); }, false); return; }
  if (d.sel.kind === 'via') { const q = spot(near([d.was.x + by[0], d.was.y + by[1]])); edit(() => { const v = extraOf(d.sel); [v.x, v.y] = q; }, false); return; }
  const old = d.start.parts.find((q) => q.id === d.sel.id), goal = [d.was[0] + by[0], d.was[1] + by[1]];
  let best = null, reach = 10 / view.k;
  for (const mine of old.pins) for (const q of d.start.parts) if (q.id !== old.id && !d.moving?.has(q.id)) for (const pin of q.pins) if (pin.node === mine.node) {
    const l = [pin.x * 1e3 - mine.x * 1e3 - by[0], pin.y * 1e3 - mine.y * 1e3 - by[1]], dist = Math.hypot(...l);
    if (dist < reach) { reach = dist; best = [goal[0] + l[0], goal[1] + l[1]]; }
  }
  const to = best ? best.map((v) => round(v, 5)) : spot(goal);
  edit(() => { const o = own(d.sel.id); o.at = [...to, round(d.was[2], 3)]; delete o.bend; }, false);
}
function pull(d, p, any) {
  const name = d.grip;
  if (name.startsWith('point:')) { const q = spot(near(p)); edit(() => { extraOf(d.sel).points[Number(name.slice(6))] = q; }, false); return; }
  const o = d.part, t = o.at[2], c = [o.at[0] * 1e3, o.at[1] * 1e3];
  if (name === 'turn') { let a = Math.atan2(p[1] - c[1], p[0] - c[0]) * DEG + (o.middle ? 180 : 0); a = any ? round(a, 1) : Math.round(a / 15) * 15; turnTo(o, a, false); return; }
  if (name.startsWith('corner:')) { const i = Number(name.slice(7)), l = ed.kit.parse(rawOf(o.id).l) * 1e3; edit(() => { own(o.id).corners[i].at = Math.max(0.01, Math.min(round(l - 0.01), snap(wayAt(o, p) * 1e3))); }, false); return; }
  const raw = rawOf(o.id);
  if (name === 'width') { const m = along(o, o.length / 2), wide = 2 * Math.abs(-(p[0] - m.x * 1e3) * Math.sin(m.turn) + (p[1] - m.y * 1e3) * Math.cos(m.turn)) - 18 / view.k; edit(() => { raw.w = `${Math.max(0.05, snap(wide))}mm`; }, false); return; }
  const last = o.middle.at(-2), e = o.middle.at(-1), turn = Math.atan2(e[1] - last[1], e[0] - last[0]), more = (p[0] - e[0] * 1e3) * Math.cos(turn) + (p[1] - e[1] * 1e3) * Math.sin(turn);
  edit(() => { raw.l = `${Math.max(0.05, snap(o.length * 1e3 + more))}mm`; }, false);
}
/** Turns a part: in the chain by its bend, so what follows it stays on; one that was put down by its own angle. */
function turnTo(p, degrees, done = true) {
  edit(() => {
    const o = own(p.id), now = s.drag?.start?.parts.find((q) => q.id === p.id) || p;
    if (o.at) { o.at = [o.at[0], o.at[1], round(((degrees % 360) + 540) % 360 - 180, 3)]; return; }
    const was = s.drag ? (s.drag.bend ??= o.bend || 0) : o.bend || 0, by = degrees - now.at[2] * DEG;
    o.bend = round((((was + by) % 360) + 540) % 360 - 180, 3);
  }, done);
}
function up(e) {
  const d = s.drag; s.drag = null;
  if (s.draft?.rect) {
    const [a, b] = [s.draft.rect[0], s.draft.to]; s.draft = null;
    if (Math.abs(a[0] - b[0]) > 1e-3 && Math.abs(a[1] - b[1]) > 1e-3) drawn([a, [b[0], a[1]], b, [a[0], b[1]]]); else draw();
    return;
  }
  if (s.draft?.ruler) { s.draft.done = true; return; }
  if (d?.pan && !d.moved && e.button === 0 && s.sel) choose(null);
  if (d && !d.pan && d.moved) { ed.kit.edit(() => {}, true); if (d.grip === 'length' || d.grip === 'width') ed.kit.valued(); load(); }
}
const free = (name) => { const used = new Set([...(have().copper || []), ...(have().vias || []), ...ed.kit.doc().parts].map((c) => c.id)); let i = 1; while (used.has(`${name}${i}`)) i++; return `${name}${i}`; };
function drawn(points) { const id = free('copper'); edit(() => (kept().copper ||= []).push({ id, points })); view.tool = 'select'; bar(); choose({ kind: 'copper', id }); }
function finish() { const p = (s.draft?.points || []).filter((q, i, all) => !i || Math.hypot(q[0] - all[i - 1][0], q[1] - all[i - 1][1]) > 1e-3); s.draft = null; if (p.length > 2) drawn(p); else draw(); }
function keys(e) {
  const p = s.sel?.kind === 'part' && partOf(s.sel.id);
  if (s.drag && !s.drag.pan) return;                                                 // first let go of it
  if (e.key === 'Escape') { if (s.draft) { s.draft = null; draw(); } else if (view.tool !== 'select') { view.tool = 'select'; bar(); draw(); } else choose(null); }
  else if (e.key === 'Enter' && s.draft?.points) finish();
  else if (e.ctrlKey || e.metaKey || e.altKey) return;
  else if (e.key.toLowerCase() === 'r' && p) turnTo(p, p.at[2] * DEG + (e.shiftKey ? -90 : 90));
  else if (e.key.toLowerCase() === 'f') { fit(); draw(); }
  else if (e.key.startsWith('Arrow') && s.sel) {
    const g = Number(view.grid) || 0.01, by = { ArrowLeft: [-g, 0], ArrowRight: [g, 0], ArrowUp: [0, g], ArrowDown: [0, -g] }[e.key]; shift(by);
  } else if (['Delete', 'Backspace'].includes(e.key) && s.sel && !p) drop();
  else return;
  e.preventDefault(); e.stopPropagation();
}
function shift(by) {
  const sel = s.sel, p = sel.kind === 'part' && partOf(sel.id);
  edit(() => {
    if (p) { const o = own(p.id); o.at = o.at ? [round(o.at[0] + by[0]), round(o.at[1] + by[1]), o.at[2]] : [round(p.at[0] * 1e3 + by[0]), round(p.at[1] * 1e3 + by[1]), round(p.at[2] * DEG, 3)]; delete o.bend; }
    else if (sel.kind === 'via') { const v = extraOf(); v.x = round(v.x + by[0]); v.y = round(v.y + by[1]); }
    else { const c = extraOf(); c.points = c.points.map(([x, y]) => [round(x + by[0]), round(y + by[1])]); }
  });
}
function drop() { const sel = s.sel; edit(() => { const l = kept(), k = sel.kind === 'via' ? 'vias' : 'copper'; l[k] = l[k].filter((c) => c.id !== sel.id); }); choose(null); }

function menu(e) {
  e.preventDefault();
  if (s.draft?.points) { finish(); return; }
  const t = e.target, p = at(e);
  if (t.dataset.id) choose({ kind: t.dataset.kind, id: t.dataset.id });
  const sel = t.dataset.id || t.dataset.grip ? s.sel : null, o = sel?.kind === 'part' && partOf(sel.id), items = [];
  if (o) {
    const mine = have().parts?.[o.id] || {}, line = o.middle && o.type !== 'MCLIN';
    items.push(title(o.id, 'part'), { label: 'Turn left', keys: 'R', work: () => turnTo(o, o.at[2] * DEG + 90) }, { label: 'Turn right', keys: 'Shift+R', work: () => turnTo(o, o.at[2] * DEG - 90) });
    if (line) { const way = round(snap(wayAt(o, p) * 1e3)); for (const [name, a] of [['left', 90], ['right', -90]]) items.push({ label: `Bend ${name} here`, off: way <= 0 || way >= o.length * 1e3, work: () => bend(o, way, a) }); }
    items.push(null, { label: 'Straighten', off: !mine.corners, work: () => edit(() => delete own(o.id).corners) }, { label: 'Back to its automatic place', off: !mine.at && !mine.bend, work: () => edit(() => { delete own(o.id).at; delete own(o.id).bend; }) });
  } else if (sel) items.push(`${sel.id}`, { label: 'Delete', keys: 'Del', danger: true, work: drop });
  else items.push('The layout', { label: 'Show all', keys: 'F', work: () => { fit(); draw(); } }, { label: 'Join what should meet', off: !s.r?.checks.some((c) => c.to), work: joinAll }, null, { label: 'Everything back to automatic', danger: true, off: !ed.kit.doc().layout, work: () => edit(() => delete ed.kit.doc().layout) });
  openMenu(e.clientX, e.clientY, items, ed.svg);
}
function bend(p, way, turn) { edit(() => { const o = own(p.id); (o.corners ||= []).push({ at: way, turn }); o.corners.sort((a, b) => a.at - b.at); }); panel(); }
/** A strip of copper between two ends that belong together. */
const strap = (c) => { const [a, b] = [[c.x * 1e3, c.y * 1e3], [c.to[0] * 1e3, c.to[1] * 1e3]], l = Math.hypot(b[0] - a[0], b[1] - a[1]) || 1, w = Math.max(0.15, c.w * 1e3) / 2, n = [-(b[1] - a[1]) / l * w, (b[0] - a[0]) / l * w]; return [[a[0] + n[0], a[1] + n[1]], [a[0] - n[0], a[1] - n[1]], [b[0] - n[0], b[1] - n[1]], [b[0] + n[0], b[1] + n[1]]].map((q) => q.map((v) => round(v))); };
function joinAll() { edit(() => { for (const c of s.r.checks) if (c.to) { const id = free('copper'); (kept().copper ||= []).push({ id, points: strap(c) }); } }); }

// -- beside it -----------------------------------------------------------------------------------------------------------------------------
function bar() {
  const { h } = ed.kit, tool = (k, text, tip) => h('button', { class: view.tool === k ? 'active' : '', 'aria-pressed': view.tool === k, title: tip, onclick: () => { view.tool = k; s.draft = null; bar(); draw(); ed.svg.focus(); } }, text);
  ed.tools.replaceChildren(tool('select', 'Move', 'Choose, move and turn'), tool('rect', 'Rectangle', 'Draw a rectangle of copper'), tool('copper', 'Polygon', 'Draw copper corner by corner; a double click or Enter ends it'), tool('via', 'Via', 'Put down a via to ground'), tool('ruler', 'Measure', 'Measure a distance'),
    h('label', {}, 'Grid', h('select', { onchange: (e) => { view.grid = e.target.value; } }, ...['0', '0.01', '0.05', '0.1', '0.25', '0.5', '1'].map((g) => h('option', { value: g, selected: g === view.grid }, g === '0' ? 'off' : `${g} mm`)))),
    h('button', { title: 'Show the whole layout (F)', onclick: () => { fit(); draw(); } }, 'Show all'), h('button', { class: ed.kit.isTall() ? 'active' : '', 'aria-pressed': ed.kit.isTall(), title: 'More room: hides the circuit; again shows it', onclick: ed.kit.tall }, 'Large'));
}
const input = (value, set, props = {}) => ed.kit.h('input', { value, spellcheck: false, ...props, oninput: (e) => { e.target.dataset.typing = 1; }, onblur: (e) => { delete e.target.dataset.typing; }, onchange: (e) => { delete e.target.dataset.typing; const v = Number(e.target.value.replace(',', '.')); if (!Number.isFinite(v)) { e.target.classList.add('bad'); return; } e.target.classList.remove('bad'); set(v); } });
function panel() {
  if (!layoutOpen()) return;
  const { h, row } = ed.kit, sel = s.sel, p = sel?.kind === 'part' && partOf(sel.id), x = extraOf(), out = [];
  if (p) {
    const raw = rawOf(p.id), mine = have().parts?.[p.id] || {};
    const place = (i, v) => edit(() => { const o = own(p.id); o.at = o.at || [round(p.at[0] * 1e3), round(p.at[1] * 1e3), round(p.at[2] * DEG, 3)]; o.at[i] = v; delete o.bend; });
    out.push(h('h3', {}, `${p.id}, ${ed.kit.spec(raw.type).title}`), row(p.middle ? 'Start X' : 'Middle X', input(round(p.at[0] * 1e3), (v) => place(0, v)), 'mm'), row(p.middle ? 'Start Y' : 'Middle Y', input(round(p.at[1] * 1e3), (v) => place(1, v)), 'mm'));
    if (p.type !== 'VIA') out.push(row('Direction', input(round(p.at[2] * DEG, 2), (v) => turnTo(p, v)), '°'), h('div', { class: 'go' }, h('button', { title: 'R', onclick: () => turnTo(partOf(p.id), partOf(p.id).at[2] * DEG + 90) }, 'Turn left'), h('button', { title: 'Shift+R', onclick: () => turnTo(partOf(p.id), partOf(p.id).at[2] * DEG - 90) }, 'Turn right'), (mine.at || mine.bend) && h('button', { title: 'Where the circuit puts it', onclick: () => edit(() => { delete own(p.id).at; delete own(p.id).bend; }) }, 'Automatic place')));
    if (p.middle && p.type !== 'MCLIN') {
      out.push(h('h3', {}, 'Bends', h('span', { class: 'spacer' }), h('button', { title: 'In the middle of the line; or right-click the line where it should bend', onclick: () => bend(p, round(p.length * 500), 90) }, '+ Bend')));
      (mine.corners || []).forEach((c, i) => out.push(h('div', { class: 'rfl-row' }, input(c.at, (v) => edit(() => { own(p.id).corners[i].at = v; }), { title: 'Along the line, mm', 'aria-label': `Bend ${i + 1}, along the line in mm` }), h('small', {}, 'mm'), input(c.turn, (v) => edit(() => { own(p.id).corners[i].turn = v; }), { title: 'Turn, degrees to the left', 'aria-label': `Bend ${i + 1}, turn in degrees` }), h('small', {}, '°'), h('button', { class: 'x', title: 'Remove the bend', onclick: () => edit(() => own(p.id).corners.splice(i, 1)) }, '×'))));
      out.push(h('p', { class: 'rfd-note' }, 'The length is counted along the middle and stays. Corners are cut for the least reflection.'));
    }
    if (p.pads) pads(out, p, raw, mine);
  } else if (x) {
    out.push(h('h3', {}, sel.kind === 'via' ? `Via ${x.id}` : `Copper ${x.id}`));
    if (sel.kind === 'via') for (const [k, t] of [['x', 'X'], ['y', 'Y'], ['d', 'Hole']]) out.push(row(t, input(x[k], (v) => edit(() => { extraOf()[k] = v; })), 'mm'));
    else x.points.forEach((q, i) => out.push(h('div', { class: 'rfl-row' }, input(q[0], (v) => edit(() => { extraOf().points[i][0] = v; }), { 'aria-label': `Corner ${i + 1}, X in mm` }), h('small', {}, 'X'), input(q[1], (v) => edit(() => { extraOf().points[i][1] = v; }), { 'aria-label': `Corner ${i + 1}, Y in mm` }), h('small', {}, 'Y'),
      h('button', { class: 'x', title: 'Remove the corner', disabled: x.points.length < 4, onclick: () => edit(() => extraOf().points.splice(i, 1)) }, '×'))));
    out.push(h('div', { class: 'go' }, sel.kind === 'copper' && h('button', { title: 'Between the last corner and the first', onclick: () => edit(() => { const c = extraOf().points, [a, b] = [c.at(-1), c[0]]; c.push([round((a[0] + b[0]) / 2), round((a[1] + b[1]) / 2)]); }) }, '+ Corner'), h('button', { onclick: drop }, 'Delete')));
  } else out.push(h('h3', {}, 'Layout'), h('p', { class: 'rfd-note' }, 'Choose a part to move, turn or bend it. What hangs on it follows. Lines you do not touch are laid end to end from port 1.'),
    row('Clearance', input(have().clearance ?? 0.1, (v) => edit(() => { kept().clearance = v; })), 'mm', 'Copper of parts that share no node must be this far apart'));
  ed.side.replaceChildren(...out.filter(Boolean));
}
/** The footprint of a soldered part: a known one, or pads of its own. */
function pads(out, p, raw, mine) {
  const { h, row } = ed.kit, custom = !!mine.pads, set = (work) => edit(() => { const o = own(p.id); o.pads ||= p.pads.map((q) => Object.fromEntries(Object.entries(q).map(([k, v]) => [k, round(v)]))); work(o.pads); });
  out.push(h('h3', {}, 'Footprint'), row('Kind', h('select', { onchange: (e) => { const v = e.target.value; if (v === 'own') set(() => {}); else edit(() => { const o = own(p.id); delete o.pads; o.footprint = v; }); } }, ...p.footprints.map((f) => h('option', { value: f, selected: !custom && f === p.footprint }, f === 'row' ? 'two rows of pads' : f)), h('option', { value: 'own', selected: custom }, 'own pads'))));
  out.push(h('div', { class: 'rfl-pads' }, ...['node', 'X', 'Y', 'width', 'height', ''].map((t) => h('small', {}, t)), ...p.pads.flatMap((q, i) => [
    h('select', { 'aria-label': `Pad ${i + 1}, node`, onchange: (e) => { const v = Number(e.target.value); set((all) => { all[i].pin = v; }); } }, ...raw.nodes.map((n, k) => h('option', { value: k + 1, selected: k + 1 === q.pin }, n))),
    ...['x', 'y', 'w', 'h'].map((k) => input(round(q[k], 3), (v) => set((all) => { all[i][k] = v; }), { 'aria-label': `Pad ${i + 1}, ${k} in mm` })), h('button', { class: 'x', title: 'Remove the pad', disabled: p.pads.length < 2, onclick: () => set((all) => all.splice(i, 1)) }, '×')])),
  h('div', { class: 'go' }, h('button', { onclick: () => set((all) => { const q = all.at(-1); all.push({ ...q, y: round(q.y - 1.5 * q.h) }); }) }, '+ Pad'), h('span', { class: 'rfd-note' }, 'mm, from the part’s middle')));
}
function checks() {
  const { h } = ed.kit, list = s.r?.checks || [], rest = (s.r?.notes || []).filter((n) => !list.some((c) => c.text === n));
  ed.checks.replaceChildren(h('h3', {}, 'Against the circuit', h('span', { class: 'spacer' }), list.some((c) => c.to) && h('button', { title: 'A strip of copper between all ends that belong together', onclick: joinAll }, 'Join all')),
    ...(list.length ? list.map((c) => h('div', { class: `rfl-check ${c.kind}` }, h('button', { class: 'link', title: 'Show it', onclick: () => { view.x = c.x * 1e3; view.y = c.y * 1e3; view.k = Math.max(view.k, 40); choose(rawOf(c.part) ? { kind: 'part', id: c.part } : { kind: 'copper', id: c.part }); } }, c.text), c.to && h('button', { title: 'Draw a strip of copper between them', onclick: () => edit(() => { const id = free('copper'); (kept().copper ||= []).push({ id, points: strap(c) }); }) }, 'Join')))
      : [h('p', { class: 'rfd-note' }, s.error || 'All ends that share a node meet, and nothing else touches.')]), ...rest.map((n) => h('p', { class: 'rfd-warn', style: 'padding:0 8px' }, n)));
}
