// embeddyn Lab: the page Board of the RF / EMC workspace. A KiCad board: impedance, length and coupling of its fast traces, their waveform,
// and its supplies: voltage drop in the copper and impedance over frequency (embeddyn/rf/board).
import { pickPath } from './browse.js';
import { COLORS, eng, num, plot, tip } from './rfplot.js';
import { api as call, toast } from './store.js';

const $ = (id) => document.getElementById(id), store = (k, v) => { try { if (v === undefined) return localStorage.getItem(k); localStorage.setItem(k, v); } catch { /* private window */ } return null; };
const LAYERS = ['#c8534a', '#c9a23a', '#4faa5b', '#8e7bea', '#5bc8c0', '#d27bb0', '#a8a13a', '#4a83c8'];
const HOT = [[38, 60, 140], [40, 140, 190], [70, 180, 120], [240, 200, 60], [230, 90, 50]];
const hot = (t) => { const x = Math.max(0, Math.min(0.9999, t)) * (HOT.length - 1), i = Math.floor(x); return HOT[i].map((c, k) => Math.round(c + (HOT[i + 1][k] - c) * (x - i))); };
const TABS = { signals: 'Fast signals', groups: 'Length matching', supply: 'Supplies', stack: 'Layers' }, MARK = { good: ['✓', 'Good'], bad: ['✗', 'To fix'], open: ['…', 'Not routed'], none: ['·', 'Slow'] };
const ui = { tab: 'signals', info: null, board: null, signal: null, picked: '', layers: null, view: null, drop: null, dropLayer: '', dropWhat: 'drop_mv', ac: null, net: '', off: new Set(), drive: {}, stamp: null, all: false, busy: '' };
let kit = null, map = null, turn = 0;
const act = async (what, body = {}) => { try { return await call('rfboard/act', { what, path: ui.board?.path, ...body }); } catch (error) { throw new Error(error.message.replace(/^\w+Error: /, '')); } };
const guard = (work) => async (...a) => { try { await work(...a); } catch (error) { toast(error.message, true); } };
const mm = (v, d = 2) => (v == null ? '–' : `${num(v, d)} mm`), ohm = (v) => (v == null ? '–' : `${num(v, 1)} Ω`), milli = (v) => eng(v, 'Ω', 3);

// -- the board -------------------------------------------------------------------------------------------------------------------------------
async function load(path) {
  ui.busy = path === 'live' ? 'Reading the board from KiCad…' : `Reading ${path.split(/[\\/]/).pop()}…`; page();
  const same = ui.board?.path === path;
  try {
    const b = await act('open', { path });
    if (!same) Object.assign(ui, { signal: null, picked: '', layers: null, view: null, net: '', off: new Set(), drive: {} });
    Object.assign(ui, { board: b, drop: null, ac: null }); ui.layers ||= new Set(b.copper); store('embeddynRfBoard', path);
    ui.stamp = (await act('stamp')).stamp; ui.info = await call('rfboard');
  } finally { ui.busy = ''; page(); }
  const first = ui.board.signals.find((s) => s.id === ui.picked) || ui.board.signals.find((s) => s.verdict === 'bad') || ui.board.signals[0];
  if (first && ui.tab === 'signals') await pick(first.id);
}
async function pick(id, ends = {}) {
  const mine = ++turn; ui.picked = id; if (ui.tab !== 'signals') ui.tab = 'signals'; page();
  const s = await act('signal', { signal: id, drive: ui.drive[id] || {}, ...ends });
  if (mine !== turn) return;
  ui.signal = s; page();
}
function table(r) { Object.assign(ui.board, { signals: r.signals, groups: r.groups }); }

/** The drawing: wheel zooms, dragging moves, a click chooses a net. */
function draw() {
  const canvas = map, b = ui.board; if (!canvas?.isConnected || !b) return;
  const r = canvas.getBoundingClientRect(), d = devicePixelRatio || 1; if (r.width < 40) return;
  canvas.width = Math.round(r.width * d); canvas.height = Math.round(r.height * d);
  const [x0, y0, x1, y1] = b.box, fit = Math.min((r.width - 24) / (x1 - x0), (r.height - 24) / (y1 - y0)), v = ui.view ||= { x: (x0 + x1) / 2, y: (y0 + y1) / 2, k: 1 };
  const k = fit * v.k, g = canvas.getContext('2d'), X = (x) => r.width / 2 + (x - v.x) * k, Y = (y) => r.height / 2 - (y - v.y) * k, css = getComputedStyle(document.documentElement);
  const line = (pts, close) => { pts.forEach(([x, y], i) => (i ? g.lineTo(X(x), Y(y)) : g.moveTo(X(x), Y(y)))); if (close) g.closePath(); };
  g.scale(d, d); g.lineCap = g.lineJoin = 'round';
  const shown = b.copper.map((name, i) => ({ name, color: LAYERS[i ? (i === b.copper.length - 1 ? 7 : 1 + (i - 1) % 6) : 0] })).filter((l) => ui.layers.has(l.name)), heat = ui.tab === 'supply' && ui.drop, chosen = ui.tab === 'signals' && ui.signal, quiet = heat || chosen;
  for (const l of [...shown].reverse()) {
    g.fillStyle = l.color; g.strokeStyle = l.color;
    g.globalAlpha = heat ? 0.05 : 0.12; for (const a of b.areas) if (a.layer === l.name) { g.beginPath(); line(a.points, true); a.holes.forEach((q) => line(q, true)); g.fill('evenodd'); }
    g.globalAlpha = quiet ? 0.3 : 0.85; for (const t of b.tracks) if (t.layer === l.name) { g.lineWidth = Math.max(t.w * k, 0.8); g.beginPath(); line(t.points); g.stroke(); }
    g.globalAlpha = quiet ? 0.35 : 0.8; for (const p of b.pads) if (p.layers[0] === l.name) { g.beginPath(); line(p.points, true); g.fill(); }
  }
  if (heat) {
    const s = ui.drop.supply, side = ui.dropLayer.startsWith('0:') ? ui.drop.return : s, l = side?.layers.find((q) => q.layer === ui.dropLayer.slice(2)) || s.layers[0], values = l[ui.dropWhat], top = Math.max(...side.layers.flatMap((q) => q[ui.dropWhat].reduce((p, c) => Math.max(p, c), 0)), 1e-9);
    const pic = Object.assign(document.createElement('canvas'), { width: l.nx, height: l.ny }), p = pic.getContext('2d'), img = p.createImageData(l.nx, l.ny);
    for (let j = 0; j < l.ny; j++) for (let i = 0; i < l.nx; i++) { const q = values[(l.ny - 1 - j) * l.nx + i]; if (q >= 0) img.data.set([...hot(ui.dropWhat === 'density' ? Math.sqrt(q / top) : q / top), 235], 4 * (j * l.nx + i)); }
    p.putImageData(img, 0, 0); g.globalAlpha = 1; g.imageSmoothingEnabled = false; g.drawImage(pic, X(l.x), Y(l.y + l.ny * l.cell), l.nx * l.cell * k, l.ny * l.cell * k);
    ui.heat = { l, values, top };
  }
  if (chosen) {
    const z = chosen.rule.z, tol = chosen.rule.tol; g.globalAlpha = 1;
    for (const s of chosen.shape) if (ui.layers.has(s.layer)) { const off = s.z == null ? 9 : z ? Math.abs(s.z / z - 1) * 100 / tol : 0; g.strokeStyle = off <= 1 ? css.getPropertyValue('--ok') : off <= 2 ? '#e3a12f' : css.getPropertyValue('--err'); g.lineWidth = Math.max(s.w * k, 2.5); g.beginPath(); line(s.points); g.stroke(); }
    chosen.found.forEach((f, i) => { if (!f.at) return; g.fillStyle = f.level === 'bad' ? css.getPropertyValue('--err') : '#e3a12f'; g.beginPath(); g.arc(X(f.at[0]), Y(f.at[1]), 8, 0, 7); g.fill(); g.fillStyle = '#fff'; g.font = 'bold 10px system-ui'; g.textAlign = 'center'; g.textBaseline = 'middle'; g.fillText(i + 1, X(f.at[0]), Y(f.at[1])); });
  }
  g.globalAlpha = 0.9; g.fillStyle = css.getPropertyValue('--muted'); for (const [x, y, size, drill] of b.vias) { g.beginPath(); g.arc(X(x), Y(y), Math.max(size / 2 * k, 1), 0, 7); g.arc(X(x), Y(y), Math.max(drill / 2 * k, 0.4), 0, 7, true); g.fill(); }
  g.globalAlpha = 1; g.strokeStyle = css.getPropertyValue('--text'); g.lineWidth = 1; for (const e of b.edges) { g.beginPath(); line(e); g.stroke(); }
  if (ui.tab === 'supply' && ui.ac) for (const c of ui.ac.caps) { g.strokeStyle = c.on ? css.getPropertyValue('--accent') : css.getPropertyValue('--muted'); g.lineWidth = 1.5; g.beginPath(); g.arc(X(c.x), Y(c.y), Math.max(5, k * 0.9), 0, 7); g.stroke(); }
  g.fillStyle = css.getPropertyValue('--text'); g.font = '10px system-ui'; g.textAlign = 'center'; g.textBaseline = 'middle';
  const parts = {}; for (const p of b.pads) if (p.ref) (parts[p.ref] ||= []).push(...p.points);
  for (const [ref, pts] of Object.entries(parts)) { const xs = pts.map((q) => q[0]), ys = pts.map((q) => q[1]), w = (Math.max(...xs) - Math.min(...xs)) * k; if (w > ref.length * 6) g.fillText(ref, X((Math.min(...xs) + Math.max(...xs)) / 2), Y((Math.min(...ys) + Math.max(...ys)) / 2)); }
  canvas.at = (e) => { const q = canvas.getBoundingClientRect(); return [v.x + (e.clientX - q.left - r.width / 2) / k, v.y - (e.clientY - q.top - r.height / 2) / k]; }; canvas.k = k;
}
function under(p) {
  const near = (t) => { let best = Infinity; for (let i = 1; i < t.points.length; i++) { const [a, b] = [t.points[i - 1], t.points[i]], dx = b[0] - a[0], dy = b[1] - a[1], s = Math.max(0, Math.min(1, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / (dx * dx + dy * dy || 1))); best = Math.min(best, Math.hypot(a[0] + s * dx - p[0], a[1] + s * dy - p[1])); } return best - t.w / 2; };
  let best = null, far = 4 / map.k; for (const t of ui.board.tracks) if (ui.layers.has(t.layer)) { const d = near(t); if (d < far) { far = d; best = t; } } return best;
}
function chart() {
  const { h } = kit, canvas = h('canvas', { class: 'rfb-map', tabIndex: 0, 'aria-label': 'The board' }); map = canvas; let grab = null, moved = false;
  const zoom = (by, p) => { const v = ui.view, k = Math.max(0.5, Math.min(200, v.k * by)), q = p || [v.x, v.y]; v.x = q[0] - (q[0] - v.x) * v.k / k; v.y = q[1] - (q[1] - v.y) * v.k / k; v.k = k; draw(); };
  canvas.addEventListener('wheel', (e) => { e.preventDefault(); if (canvas.at) zoom(Math.exp(-e.deltaY * 0.0015), canvas.at(e)); }, { passive: false });
  canvas.onpointerdown = (e) => { grab = [e.clientX, e.clientY]; moved = false; canvas.setPointerCapture(e.pointerId); };
  canvas.onpointermove = (e) => {
    if (grab) { const dx = e.clientX - grab[0], dy = e.clientY - grab[1]; if (moved || Math.hypot(dx, dy) > 3) { moved = true; ui.view.x -= dx / canvas.k; ui.view.y += dy / canvas.k; grab = [e.clientX, e.clientY]; draw(); tip(''); } return; }
    if (!canvas.at) return; const p = canvas.at(e), t = under(p), q = ui.tab === 'supply' && ui.drop && ui.heat, i = q && Math.floor((p[0] - q.l.x) / q.l.cell), j = q && Math.floor((p[1] - q.l.y) / q.l.cell), value = q && i >= 0 && j >= 0 && i < q.l.nx && j < q.l.ny ? q.values[j * q.l.nx + i] : -1;
    tip(value >= 0 ? (ui.dropWhat === 'density' ? `${num(value, 1)} A/mm²` : `${num(value, 2)} mV lost up to here`) : t ? `${t.net}\n${t.layer}, ${num(t.w, 3)} mm wide` : '', e);
  };
  canvas.onpointerup = (e) => { const click = grab && !moved; grab = null; if (!click) return; const t = under(canvas.at(e)), s = t && ui.board.signals.find((q) => q.nets.includes(t.net) || q.mate === t.net); if (s) guard(pick)(s.id); };
  canvas.onpointerleave = () => tip('');
  canvas.onkeydown = (e) => { const s = { '+': 1.3, '-': 1 / 1.3 }[e.key]; if (s) zoom(s); else if (e.key === '0') { ui.view = null; draw(); } else return; e.preventDefault(); };
  const layers = h('span', { class: 'rfb-layers' }, ...ui.board.copper.map((name, i, all) => h('label', {}, h('input', { type: 'checkbox', checked: ui.layers.has(name), onchange: (e) => { if (e.target.checked) ui.layers.add(name); else ui.layers.delete(name); draw(); } }), h('i', { style: `background:${LAYERS[i ? (i === all.length - 1 ? 7 : 1 + (i - 1) % 6) : 0]}` }), name)));
  return h('section', { class: 'rfd-plot rfb-board' }, h('header', {}, layers, h('span', { class: 'spacer' }), h('button', { onclick: () => zoom(1.4), title: 'Closer (wheel, +)' }, '+'), h('button', { onclick: () => zoom(1 / 1.4), title: 'Further away (−)' }, '−'), h('button', { onclick: () => { ui.view = null; draw(); }, title: 'The whole board (0)' }, 'Fit')), canvas);
}
const wide = (e) => { e.classList.add('rfb-wide'); return e; };
const show = (at) => { ui.view = { x: at[0], y: at[1], k: Math.max(ui.view?.k || 1, 5) }; draw(); map?.scrollIntoView({ block: 'nearest' }); };

// -- fast signals ----------------------------------------------------------------------------------------------------------------------------
function signalList() {
  const { h } = kit, list = ui.board.signals.filter((s) => ui.all || s.verdict !== 'none'), slow = ui.board.signals.length - ui.board.signals.filter((s) => s.verdict !== 'none').length; let kind = '';
  return h('div', { class: 'rfd-form rfb-list' }, ...list.flatMap((s) => { const head = s.rule.name !== kind && h('h3', {}, kind = s.rule.name); return [head, h('button', { class: `rfb-row ${s.verdict}${s.id === ui.picked ? ' active' : ''}`, 'aria-pressed': String(s.id === ui.picked), title: s.found.map((f) => f.text).join('\n') || MARK[s.verdict][1], onclick: guard(() => pick(s.id)) },
    h('i', { 'aria-label': MARK[s.verdict][1] }, MARK[s.verdict][0]), h('b', {}, s.mate ? `${s.id} / ${s.mate}` : s.id), h('small', {}, `${mm(s.length, 1)} · ${s.z == null ? 'no plane' : `${num(s.z, 0)} Ω`}`))]; }),
  !list.length && h('p', { class: 'rfd-note' }, 'No fast signals were recognised by their names. Show all, choose one and say what it is.'), slow > 0 && h('div', { class: 'go' }, h('button', { onclick: () => { ui.all = !ui.all; page(); } }, ui.all ? 'Hide the slow ones' : `Show ${slow} more, taken as slow`)));
}
function ruleForm(s) {
  const { h } = kit, r = s.rule, get = {}, field = (name, label, value, unit, text) => h('label', { class: 'rfd-row' }, h('span', { title: text || '' }, label), get[name] = h('input', { value: value ?? '', inputMode: 'decimal', spellcheck: false }), h('small', {}, unit));
  const kinds = h('select', { onchange: guard(async (e) => { table(await act('rule', { signal: s.id, rule: { kind: e.target.value } })); await pick(s.id); }) }, h('option', { value: 'slow', selected: !r.fast }, 'Slow: nothing to keep'), ...ui.info.kinds.filter((k) => !!k.pair === !!s.mate).map((k) => h('option', { value: k.id, selected: k.id === r.id }, k.name)));
  const read = (name, scale = 1) => { const v = get[name]?.value.trim().replace(',', '.'); if (!v) return undefined; if (!Number.isFinite(Number(v))) throw new Error(`${v} is not a number`); return Number(v) * scale; };
  return h('form', { class: 'rfd-form', onsubmit: guard(async (e) => { e.preventDefault(); const rule = { kind: r.id, z: read('z'), tol: read('tol'), skew: read('skew'), spread: read('spread'), rate: read('rate', 1e6), rise: read('rise', 1e-12), group: get.group?.value.trim() }; table(await act('rule', { signal: s.id, rule })); await pick(s.id); }) },
    h('h3', {}, 'What it must keep'), h('label', { class: 'rfd-row' }, h('span', {}, 'Kind'), kinds, ''), ...(r.fast ? [field('z', s.mate ? 'Differential' : 'Impedance', r.z, 'Ω'), field('tol', 'Tolerance', r.tol, '%'), s.mate ? field('skew', 'Skew in the pair', r.skew, 'mm') : field('spread', 'Within its group', r.spread, 'mm', 'How much shorter than the slowest line of the group it may be'), !s.mate && field('group', 'Group', r.group, '', 'Signals of the same group must arrive together'), field('rate', 'Data rate', Number((r.rate / 1e6).toPrecision(6)), 'Mbit/s'), field('rise', 'Rise time', Number((r.rise * 1e12).toPrecision(6)), 'ps', '10 to 90 %, from the chip’s data sheet')] : []),
    r.fast && h('div', { class: 'go' }, h('button', { class: 'primary' }, 'Apply'), h('button', { type: 'button', title: 'Back to what its name and kind give', onclick: guard(async () => { table(await act('rule', { signal: s.id, rule: {} })); await pick(s.id); }) }, 'Usual values')),
    r.fast && h('p', { class: 'rfd-note' }, 'Usual values of the interface; the chip maker’s layout guide comes first.'));
}
function driveForm(s) {
  const { h } = kit, w = s.waves, d = ui.drive[s.id] ||= {}, field = (name, label, value, unit) => h('label', { class: 'rfd-row' }, h('span', {}, label), h('input', { value: d[name] ?? '', placeholder: String(Number(value.toPrecision(4))), inputMode: 'decimal', onchange: guard(async (e) => { d[name] = e.target.value.trim().replace(',', '.'); await pick(s.id, { from: s.from, to: s.to }); }) }), h('small', {}, unit));
  const ends = (name, now) => h('select', { onchange: guard((e) => pick(s.id, { from: s.from, to: s.to, [name]: e.target.value })) }, ...s.pads.map((p) => h('option', { value: p, selected: p === now }, p)));
  return h('div', { class: 'rfd-form' }, h('h3', {}, 'Driver and receiver'), h('label', { class: 'rfd-row' }, h('span', {}, 'From'), ends('from', s.from), ''), h('label', { class: 'rfd-row' }, h('span', {}, 'To'), ends('to', s.to), ''), field('source', 'Driver', w.source, 'Ω'), field('swing', 'Swing', w.swing, 'V'), field('load', 'Termination', w.load, 'Ω'), field('input_pf', 'Input', w.input_pf, 'pF'));
}
function signalPage(out) {
  const { h, card, figure, key } = kit, s = ui.signal; if (!s || s.id !== ui.picked) { out.append(h('p', { class: 'empty-state' }, ui.picked ? 'Calculating…' : 'Choose a signal in the list or on the board.')); return; }
  const grid = kit.table;
  out.append(h('div', { class: 'rfb-found' }, h('h3', { class: s.verdict }, `${MARK[s.verdict][0]} ${s.mate ? `${s.id} / ${s.mate}` : s.id}: ${s.verdict === 'good' ? 'keeps what is asked of it' : s.verdict === 'none' ? 'taken as slow, not checked' : s.verdict === 'open' ? 'not routed from pad to pad' : `${s.found.filter((f) => f.level === 'bad').length} to fix`}`),
    h('ol', {}, ...s.found.map((f) => h('li', { class: f.level }, f.at ? h('button', { class: 'link', title: 'Show it on the board', onclick: () => show(f.at) }, f.text) : f.text)))));
  const w = s.waves, eye = w && figure('Eye at the receiver', h('span', {}, `${num(w.eye.open * 100, 0)} % open, ${num(w.eye.jitter_ps, 1)} ps jitter`)), edge = w && figure('One edge', h('span', {}, key(COLORS[0]), ' receiver'), h('span', {}, key(COLORS[1]), ' driver')), tdr = w && figure('Impedance along the way (TDR)'), loss = w && figure('Over frequency', h('span', {}, key(COLORS[0]), ' passes'), h('span', {}, key(COLORS[1]), ' reflected'));
  out.append(h('div', { class: 'rfd-cards' }, card('Trace', kit.rows([['From, to', `${s.from || '–'} → ${s.to || '–'}`], ['Length', mm(s.length)], ['Delay', `${num(s.delay_ps, 1)} ps`], [s.mate ? 'Differential impedance' : 'Impedance', s.z == null ? '–' : `${ohm(s.z)} (${num(s.z_min, 0)} to ${num(s.z_max, 0)})`], s.mate && ['Skew', `${mm(Math.abs(s.skew_mm))}, ${num(Math.abs(s.skew_ps), 1)} ps`], s.mate && ['Runs as a pair', mm(s.coupled)], ['Vias', String(s.vias)], s.parts.length && ['Parts in line', s.parts.join(', ')], s.stub > 0.05 && ['Beside the way', mm(s.stub)], w && ['Loss at half the rate', `${num(-w.loss.at_rate, 2)} dB`], w && ['Overshoot', `${num(w.edge.over * 100, 1)} %`]])),
    s.neighbours.length ? card('Noise from neighbours', grid(['trace', 'beside for', 'closest', 'near end', 'far end'], s.neighbours.map((n) => [n.net, mm(n.length, 1), mm(n.gap), `${num(n.near * 100, 1)} %`, `${num(n.far * 100, 1)} %`])), h('p', { class: 'rfd-note' }, `Parts of the neighbour’s swing, with an edge of ${eng(s.rule.rise, 's', 3)}.`)) : card('Noise from neighbours', h('p', { class: 'rfd-note' }, 'No other trace runs beside it.')),
    wide(card('Piece by piece', grid(['layer', 'width', 'gap', 'length', s.mate ? 'Zdiff' : 'Z', 'over'], s.steps.filter((q) => q.length > 0.01 || q.kind !== 'track').slice(0, 60).map((q) => (q.kind === 'track' ? [q.layer, num(q.w, 3), q.gap ? num(q.gap, 3) : '–', num(q.length, 2), q.z == null ? '–' : num(q.z, 1), q.refs.join(', ') || 'nothing'] : [q.kind === 'via' ? `via ${q.name}` : q.name, '', '', num(q.length, 2), '', ''])))))));
  if (!w) return;
  out.append(h('div', { class: 'rfb-plots' }, eye.e, edge.e, tdr.e, loss.e));
  requestAnimationFrame(() => {
    if (!eye.canvas.isConnected) return; const slow = w.bit_s > 2e-9, unit = slow ? 'ns' : 'ps', scale = slow ? 1e9 : 1e12, t = w.eye.lines[0].map((_, i) => (i / w.eye.per - 1) * w.bit_s * scale), ps = (q) => q.map((v) => v * scale), fine = (q) => q.map((v) => v * 1e12);
    plot(eye.canvas, { xunit: unit, ylabel: 'V', series: w.eye.lines.map((y) => ({ x: t, y, color: COLORS[1], faint: true })) });
    plot(edge.canvas, { xunit: unit, ylabel: 'V', series: [{ x: ps(w.edge.t), y: w.edge.near, color: COLORS[1], name: 'driver' }, { x: ps(w.edge.t), y: w.edge.far, color: COLORS[0], name: 'receiver' }] });
    const z = s.rule.z, low = z * (1 - s.rule.tol / 100), high = z * (1 + s.rule.tol / 100), x = fine(w.tdr.t), end = Math.max(...x);
    plot(tdr.canvas, { xunit: 'ps', ylabel: 'Ω', ylo: 0, yhi: z ? z * 2.5 : 250, series: [{ x, y: w.tdr.z, color: COLORS[0], name: 'Z' }], limits: z ? [{ from: 0, to: end, value: low, op: '' , met: true }, { from: 0, to: end, value: high, op: '', met: true }] : [] });
    plot(loss.canvas, { log: true, ylabel: 'dB', ylo: -50, series: [{ x: w.loss.f, y: w.loss.s21, color: COLORS[0], name: 'S21' }, { x: w.loss.f, y: w.loss.s11, color: COLORS[1], name: 'S11' }], marker: w.rate / 2 });
  });
}

// -- groups, layers --------------------------------------------------------------------------------------------------------------------------
function groupPage(out) {
  const { h, card } = kit, pairs = ui.board.signals.filter((s) => s.mate && s.routed);
  const bar = (v, top, ok) => h('i', { class: `rfb-bar ${ok ? 'ok' : 'bad'}`, style: `width:${Math.max(2, v / top * 100)}%` });
  for (const g of ui.board.groups) { const top = Math.max(...g.members.map((m) => m.delay_ps)); out.append(card(`${g.name}: ${g.ok ? 'matched' : `${g.members.filter((m) => !m.ok).length} to lengthen`}`, h('table', { class: 'rfd-table rfb-match' }, h('tr', {}, ...['signal', 'length', 'delay', '', 'add'].map((n) => h('th', {}, n))), ...g.members.map((m) => h('tr', { class: m.ok ? 'want' : 'miss' }, h('td', {}, h('button', { class: 'link', onclick: guard(() => pick(m.id)) }, m.id)), h('td', {}, mm(m.length)), h('td', {}, `${num(m.delay_ps, 1)} ps`), h('td', { class: 'wide' }, bar(m.delay_ps, top, m.ok)), h('td', {}, m.ok ? 'fits' : `${num(m.add_mm - g.allowed_mm, 1)} to ${num(m.add_mm, 1)} mm`)))), h('p', { class: 'rfd-note' }, `By delay, not only length: outer and inner layers are not equally fast. ${num(g.allowed_mm, 2)} mm shorter than the slowest is allowed.`))); }
  if (pairs.length) out.append(card('Inside the pairs', kit.table(['pair', 'one side', 'other side', 'difference', 'allowed'], pairs.map((s) => [h('button', { class: 'link', onclick: guard(() => pick(s.id)) }, `${s.id} / ${s.mate}`), mm(s.length), mm(s.mate_length), `${mm(Math.abs(s.skew_mm))}, ${num(Math.abs(s.skew_ps), 1)} ps`, s.rule.skew ? mm(s.rule.skew) : '–']), (i) => (pairs[i].rule.skew && Math.abs(pairs[i].skew_mm) > pairs[i].rule.skew ? 'miss' : 'want'))));
  if (!ui.board.groups.length && !pairs.length) out.append(h('p', { class: 'empty-state' }, 'No pairs and no groups. Choose a signal and give it a group; signals of one group are held against each other.'));
}
function stackPage(out) {
  const { h, card } = kit, b = ui.board;
  out.append(card(`${b.name}: ${num(b.thickness, 2)} mm thick`, kit.table(['layer', 'thickness', 'εr', 'loss tangent'], b.stack.map((r) => ('copper' in r ? [r.copper, `${num(r.t * 1000, 1)} µm`, '', ''] : [r.mask ? 'solder mask' : r.name || 'insulation', `${num(r.h * 1000, 0)} µm`, num(r.er, 2), r.tand == null ? '–' : num(r.tand, 3)])), (i) => ('copper' in b.stack[i] ? 'want' : '')), h('p', { class: 'rfd-note' }, 'From KiCad’s Board Setup, Physical Stackup. Impedances are only as right as these numbers: take them from the board maker.')));
}

// -- supplies --------------------------------------------------------------------------------------------------------------------------------
const cells = (l) => l.drop_mv.reduce((n, v) => n + (v >= 0), 0) * l.cell ** 2;
function supplyForm() {
  const { h, F, form } = kit, list = ui.board.supplies; if (!list.length) return h('p', { class: 'rfd-note' }, 'No supply net was found by its name (like +3V3, VCC, VBUS).');
  const s = list.find((q) => q.net === ui.net) || list[0]; ui.net = s.net; const id = `board:${ui.board.path}:${s.net}`;
  const pick1 = h('label', { class: 'rfd-row' }, h('span', {}, 'Supply'), h('select', { onchange: (e) => { Object.assign(ui, { net: e.target.value, drop: null, ac: null, off: new Set() }); page(); } }, ...list.map((q) => h('option', { value: q.net, selected: q.net === s.net }, q.net))), '');
  const loads = s.refs.filter((r) => r !== s.source && !/^(C|R|L|FB)\d/.test(r));
  const dc = form(`${id}:dc`, [{ head: 'Voltage drop' }, F('volts', 'Voltage', s.volts, 'V'), F('source', 'Fed by', s.source, '', { options: s.refs }), ...loads.map((r) => F(`amps_${r}`, `${r} takes`, s.loads.includes(r) ? '0.1' : '0', 'A')), F('limit', 'Allowed drop', '3', '%'), F('temperature', 'Copper at', '25', '°C')],
    [['Calculate the drop', async (v) => { ui.drop = await act('drop', { ...v, net: s.net, loads: loads.map((r) => ({ ref: r, amps: v[`amps_${r}`] || 0 })).filter((q) => Number(q.amps) && q.ref !== v.source) }); ui.dropLayer = `1:${[...ui.drop.supply.layers].sort((a, b) => cells(b) - cells(a))[0].layer}`; page(); }, true]]);
  const chips = s.loads.length ? s.loads : s.refs, run = async (v) => { ui.ac = await act('impedance', { ...v, top: Number(v.top) * 1e6, vrm_f: Number(v.vrm_f) * 1e3, net: s.net, source: kit.values(`${id}:dc`)?.source || s.source, off: [...ui.off] }); page(); $('rfb').querySelector('.rfb-ac')?.scrollIntoView({ block: 'start' }); };
  const ac = form(`${id}:ac`, [{ head: 'Impedance' }, F('volts', 'Voltage', s.volts, 'V'), F('load', 'Seen by', chips[0], '', { options: chips }), F('ripple', 'Allowed ripple', '3', '%'), F('step', 'Current step', '0.5', 'A', { text: 'How much the chip’s current changes at once' }), F('top', 'Up to', '50', 'MHz', { text: 'Above this the chip’s own package and die help it, not the board' }), F('vrm_r', 'Regulator', '5', 'mΩ'), F('vrm_f', 'Regulates up to', '100', 'kHz'), F('left', 'Capacitance left', '70', '%', { text: 'What ceramic capacitors of 0.47 µF and more keep at this voltage' })], [['Calculate the impedance', run, true]]);
  ui.again = () => run(kit.values(`${id}:ac`));
  return h('div', { class: 'rfb-supply' }, h('div', { class: 'rfd-form' }, pick1), dc, h('p', { class: 'rfd-note' }, 'Who feeds and who takes is guessed from the parts’ letters: check it, and give the real currents.'), ac);
}
function supplyPage(out) {
  const { h, card, figure, key } = kit, d = ui.drop, a = ui.ac;
  if (!d && !a) { out.append(h('p', { class: 'empty-state' }, 'Give the currents at the left and calculate the drop, or the impedance that a chip sees.')); return; }
  if (d) {
    const sides = [['1', d.supply], ['0', d.return]].filter(([, q]) => q), warm = sides.flatMap(([, q]) => [...q.vias, ...q.tracks]).filter((q) => q.rise_c > 20).length;
    out.append(h('div', { class: 'rfb-found' }, h('h3', { class: d.ok ? 'good' : 'bad' }, d.ok ? `✓ ${d.net} arrives with less than ${num(d.limit, 1)} % lost` : `✗ ${d.net} loses more than ${num(d.limit, 1)} % on its way`), warm > 0 && h('p', { class: 'rfd-note bad' }, `${warm} ${warm > 1 ? 'vias or traces get' : 'via or trace gets'} more than 20 K warmer than the board: see below, and use more vias or wider copper.`), h('div', { class: 'rfb-pick' }, h('label', {}, 'On the board ', h('select', { onchange: (e) => { ui.dropLayer = e.target.value; draw(); } }, ...sides.flatMap(([k, q]) => q.layers.map((l) => h('option', { value: `${k}:${l.layer}`, selected: ui.dropLayer === `${k}:${l.layer}` }, `${q.net} on ${l.layer}`))))), h('select', { 'aria-label': 'What the colours show', onchange: (e) => { ui.dropWhat = e.target.value; draw(); } }, h('option', { value: 'drop_mv', selected: ui.dropWhat === 'drop_mv' }, 'voltage lost'), h('option', { value: 'density', selected: ui.dropWhat === 'density' }, 'current density'))), ...d.notes.map((n) => h('p', { class: 'rfd-note bad' }, n))),
      h('div', { class: 'rfd-cards' }, card('At the parts', kit.table(['part', 'takes', 'there', 'back', 'arrives'], d.rows.map((r) => [r.ref, `${num(r.amps, 3)} A`, `${num(r.supply_mv, 1)} mV`, `${num(r.ground_mv, 1)} mV`, `${num(r.volts, 3)} V (−${num(r.percent, 2)} %)`]), (i) => (d.rows[i].ok ? 'want' : 'miss')), h('p', { class: 'rfd-note' }, `Lost as heat in the copper: ${eng(d.supply.watts + (d.return?.watts || 0), 'W', 3)}.`)),
        card('Vias that carry most', kit.table(['net', 'hole', 'current', 'warmer by'], sides.flatMap(([, q]) => q.vias.slice(0, 5).map((v) => [h('button', { class: 'link', onclick: () => show([v.x, v.y]) }, q.net), mm(v.drill), `${num(v.amps, 3)} A`, `${num(v.rise_c, 0)} K`])), (i) => (sides.flatMap(([, q]) => q.vias.slice(0, 5))[i].rise_c > 20 ? 'miss' : ''))),
        card('Traces that get warmest', kit.table(['net', 'layer', 'width', 'current', 'warmer by'], sides.flatMap(([, q]) => q.tracks.slice(0, 5).map((v) => [h('button', { class: 'link', onclick: () => show(v.at) }, q.net), v.layer, mm(v.w), `${num(v.amps, 3)} A`, `${num(v.rise_c, 0)} K`])), (i) => (sides.flatMap(([, q]) => q.tracks.slice(0, 5))[i].rise_c > 20 ? 'miss' : '')), h('p', { class: 'rfd-note' }, 'By IPC-2221, on the careful side; more than 20 K is marked.'))));
  }
  if (a) {
    const f = figure(`Impedance of ${a.net} at ${a.load}`, h('span', {}, key(COLORS[0]), ' now'), a.add?.parts.length && h('span', {}, key(COLORS[2]), ' with the parts below')), add = a.add;
    out.append(h('div', { class: 'rfb-found rfb-ac' }, h('h3', { class: a.ok ? 'good' : 'bad' }, a.ok ? `✓ Under the target of ${milli(a.target)} up to ${eng(a.top, 'Hz', 3)}` : `✗ Up to ${milli(a.worst.z)} at ${eng(a.worst.f, 'Hz', 3)}; the target is ${milli(a.target)}`), h('p', { class: 'rfd-note' }, `Target: ${num(a.volts, 2)} V × ${num(a.ripple, 1)} % ripple ÷ ${num(a.step, 2)} A step.`), ...a.notes.map((n) => h('p', { class: 'rfd-note bad' }, n))), f.e,
      h('div', { class: 'rfd-cards' }, add && card('What would help', add.parts.length ? kit.table(['add beside the chip', 'pieces'], add.parts.map((p) => [p.name, String(p.count)])) : '', h('p', { class: 'rfd-note' }, add.ok ? 'With these the impedance stays under the target.' : 'Capacitors on the board alone do not reach the target: bring the planes closer together, or allow more ripple.')),
        card('Capacitors', h('table', { class: 'rfd-table' }, h('tr', {}, ...['on', 'part', 'value', 'size', 'loop', 'best at', 'away'].map((n) => h('th', {}, n))), ...a.caps.map((c) => h('tr', {}, h('td', {}, h('input', { type: 'checkbox', checked: c.on, 'aria-label': `Count ${c.ref}`, onchange: guard(async (e) => { if (e.target.checked) ui.off.delete(c.ref); else ui.off.add(c.ref); await ui.again(); }) })), h('td', {}, h('button', { class: 'link', onclick: () => show([c.x, c.y]) }, c.ref)), h('td', {}, eng(c.farad, 'F', 3)), h('td', {}, c.size), h('td', {}, eng(c.mount + c.esl, 'H', 3)), h('td', {}, eng(c.own, 'Hz', 3)), h('td', {}, mm(c.far, 1))))), h('p', { class: 'rfd-note' }, 'Loop: the part’s own inductance with its traces and vias. Take the tick away to see what a capacitor does.')),
        a.plane && card('Planes', kit.rows([['Between', a.plane.layers.join(' and ')], ['Apart', mm(a.plane.h, 3)], ['Shared area', `${num(a.plane.area / 100, 1)} cm²`], ['Capacitance', eng(a.plane.farad, 'F', 3)], ['First resonance', eng(a.plane.resonance, 'Hz', 3)]]))));
    requestAnimationFrame(() => f.canvas.isConnected && plot(f.canvas, { log: true, ylabel: '', ytext: (v) => eng(10 ** v, 'Ω', 2), series: [{ x: a.f, y: a.z.map(Math.log10), color: COLORS[0], name: 'now' }, ...(add?.parts.length ? [{ x: a.f, y: add.z.map(Math.log10), color: COLORS[2], name: 'with more' }] : [])], limits: [{ from: a.f[0], to: a.top, value: Math.log10(a.target), op: '<', met: a.ok }] }));
  }
}

// -- the page --------------------------------------------------------------------------------------------------------------------------------
async function choose() { const got = await pickPath({ ext: '.kicad_pcb', title: 'A KiCad board', start: ui.board && ui.board.path !== 'live' ? ui.board.path : '' }); if (got) await load(got); }
async function rulesFile() {
  const r = await act('rules_file'), a = Object.assign(document.createElement('a'), { href: URL.createObjectURL(new Blob([r.text], { type: 'text/plain' })), download: r.file }); a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 2000);
  toast(`${r.file}: put its rules into Board Setup, Custom Rules, or beside the board under the board’s name`);
}
function page() {
  const { h } = kit, host = $('rfb'), b = ui.board, info = ui.info, at = host.scrollTop, side = host.querySelector('.rfb-side')?.scrollTop || 0;
  const bar = h('div', { class: 'rfb-top' }, h('button', { class: 'primary', onclick: guard(choose) }, 'Open a board…'), info?.live && h('button', { title: 'The board that KiCad’s plugin sent last', onclick: guard(() => load('live')) }, 'From KiCad'), h('button', { onclick: guard(() => load(info.example)), title: 'A small board with faults to find' }, 'Example'),
    info?.recent.length > 0 && h('select', { 'aria-label': 'Boards opened before', onchange: guard((e) => e.target.value && load(e.target.value)) }, h('option', { value: '' }, 'Opened before…'), ...info.recent.map((p) => h('option', { value: p, title: p }, p.split(/[\\/]/).pop()))),
    h('span', { class: 'spacer' }), h('span', { class: 'small muted', role: 'status' }, ui.busy || (b ? `${b.name}${b.path === 'live' ? ', from KiCad' : ''}` : '')), b && h('button', { onclick: guard(() => load(b.path)), title: 'After a change in KiCad' }, 'Read again'), b && h('button', { onclick: guard(rulesFile), title: 'Widths, gaps and skew as custom design rules for KiCad' }, 'Rules for KiCad'));
  if (!b) { host.replaceChildren(bar, h('div', { class: 'empty-state rfb-empty' }, h('p', {}, ui.busy || 'Open a KiCad board to check its fast traces and its supplies.'), !ui.busy && h('p', { class: 'small muted' }, 'From KiCad’s PCB editor the button “Check signals and power” sends the open board here; the plugin is installed under Design, Layout.'))); return; }
  const tabs = h('div', { class: 'rfd-seg', role: 'tablist' }, ...Object.entries(TABS).map(([k, t]) => { const bad = k === 'signals' ? b.signals.filter((s) => s.verdict === 'bad').length : k === 'groups' ? b.groups.filter((g) => !g.ok).length : 0; return h('button', { role: 'tab', class: k === ui.tab ? 'active' : '', 'aria-selected': String(k === ui.tab), onclick: guard(async () => { ui.tab = k; page(); if (k === 'signals' && ui.picked && !ui.signal) await pick(ui.picked); }) }, t, bad ? h('small', { class: 'rfb-count' }, bad) : ''); }));
  const out = h('div', { class: 'rfd-out rfb-out' }), left = h('div', { class: 'rfb-side' }), s = ui.signal?.id === ui.picked ? ui.signal : null;
  left.append(...(ui.tab === 'supply' ? [supplyForm()] : [signalList(), ui.tab === 'signals' && s && ruleForm(s), ui.tab === 'signals' && s?.waves && driveForm(s)]).filter(Boolean));
  host.replaceChildren(bar, tabs, ...b.notes.map((n) => h('p', { class: 'rfd-note bad' }, n)), h('div', { class: 'rfd-split' }, left, h('div', { class: 'rfb-main' }, chart(), out)));
  ({ signals: signalPage, groups: groupPage, supply: supplyPage, stack: stackPage })[ui.tab](out);
  host.scrollTop = at; left.scrollTop = side; requestAnimationFrame(draw);
}
export function openBoard(k) {
  const first = !kit; kit = k;
  if (!first) { page(); return; }
  let last = 0, timer = 0; new ResizeObserver(([e]) => { const w = Math.round(e.contentRect.width); if (w && last && w !== last) { clearTimeout(timer); timer = setTimeout(page, 150); } last = w; }).observe($('rfb'));
  window.addEventListener('focus', guard(async () => { if (!ui.board || ui.busy || !$('rfb').offsetParent) return; const { stamp } = await act('stamp'); if (stamp !== ui.stamp) { toast('The board has changed: read again'); await load(ui.board.path); } }));
  guard(async () => { ui.info = await call('rfboard'); page(); const asked = new URLSearchParams(location.search).get('board'), before = store('embeddynRfBoard'), path = asked || (before === 'live' ? ui.info.live && 'live' : [ui.info.example, ...ui.info.recent].includes(before) && before); if (path) await load(path); })();
  page();
}
