// embeddyn Lab: the Power workspace (gui/power.py). Where, when and for what a machine needs power: a tree of machine,
// subsystem, part and load, each row with its average, peak, energy and share, and a strip of colour that says when.
// The curve above the strips is the whole machine; both have the same time axis, which can be zoomed by dragging.
// What a load is worked out from can be changed in the panel at the right; that is kept in graph.view.power.
import { api, emit, findNode, markDirty, on, state, toast } from './store.js';
import { lasting, stamp, tickStep, ticks } from './timeaxis.js';
import { actions } from './systree.js';

const $ = (id) => document.getElementById(id);
const h = (tag, attrs = {}, ...children) => {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) if (k.startsWith('on')) node[k] = v; else if (v !== undefined && v !== null && v !== false) node.setAttribute(k, v === true ? '' : v);
  node.append(...children.flat(Infinity).filter((c) => c !== null && c !== undefined && c !== false));
  return node;
};
const BINS = 300, MANY = 60;
const KINDS = { measured: ['measured', 'From pins of the run: watts, or volts times amperes'], mechanical: ['calculated', 'From the work that the drive does, and its efficiency'],
  estimate: ['estimate', 'A usual rating, not a measurement. Put in your own number'], own: ['by hand', 'You added it'], inside: ['heat', 'Heat that is left from power counted elsewhere'], sum: ['sum', 'A sum of other rows'] };

let runs = [], run = '', found = null, busy = false, again = false, settled = '', seen = '', zoom = null, chosen = '/', cursor = null, pinned = false, folded = new Map(), sort = ['joules', -1], rowsKey = '', sideKey = '', failed = '';

const active = () => $('ws-power').classList.contains('active') && !document.hidden;
const live = (one = found) => ['starting', 'running', 'paused'].includes(one?.status);
const scaled = (v, unit) => {
  const a = Math.abs(v);
  if (!a) return `0 ${unit}`;
  const [size, prefix] = a >= 1e6 ? [1e6, 'M'] : a >= 1e3 ? [1e3, 'k'] : a >= 0.0995 ? [1, ''] : a >= 1e-4 ? [1e-3, 'm'] : [1e-6, 'µ'];
  const x = v / size, digits = Math.abs(x) >= 99.95 ? 0 : Math.abs(x) >= 9.995 ? 1 : 2;
  return `${x.toFixed(digits)} ${prefix}${unit}`;
};
const watts = (v) => scaled(v, 'W');
const energy = (j) => ((found?.tree?.joules || 0) >= 360 ? scaled(j / 3600, 'Wh') : scaled(j, 'J'));
const hours = (s) => (s >= 172800 ? `${(s / 86400).toFixed(1)} days` : s >= 3600 ? `${(s / 3600).toFixed(1)} h` : s >= 60 ? `${(s / 60).toFixed(1)} min` : `${s.toFixed(0)} s`);
const paint = (name) => getComputedStyle($('ws-power')).getPropertyValue(name).trim();
const settings = () => state.graph?.view?.power || {};

// -- the numbers -----------------------------------------------------------------------------------------------------------
function sources() {
  const out = [], now = state.session;
  if (now?.session && !runs.some((r) => r.id === now.session)) out.push({ id: now.session, status: now.status, title: state.graph?.name });
  return [...out, ...runs.filter((r) => r.rows)];
}
const mine = (r) => { const g = state.graph; return !!g && (r.path || g.path ? (r.path || '') === (g.path || '') : r.title === g.name); };

async function tick() {
  if (!active()) return;
  if (busy) { again = true; return; }
  busy = true;
  try {
    const now = state.session?.session || '', fresh = now && now !== seen;
    if (fresh || !runs.length || settled === '') runs = (await api('runs')).runs;
    if (fresh) { seen = now; pick(now); }                                                      // a run that has just begun is what one wants to see
    const list = sources();
    if (run && !list.some((r) => r.id === run)) pick('');
    if (!run) pick((list.find(mine) || {}).id || '');
    const key = JSON.stringify([run, zoom, settings()]);
    if (run ? live() || settled !== key : settled !== key || !found) {
      const graph = run ? { name: state.graph?.name, path: state.graph?.path, view: { power: settings() } } : state.graph || {};
      const answer = await api('power', { run, graph, from: zoom?.[0], to: zoom?.[1], bins: BINS });
      if (key === JSON.stringify([run, zoom, settings()])) { found = answer; settled = live() ? 'live' : key; failed = ''; }
      if (!live() && state.session?.session === run) runs = (await api('runs')).runs;
    }
  } catch (error) { failed = error.message; found = null; settled = 'failed'; } finally { busy = false; }
  draw();
  if (again) { again = false; tick(); }
}
function pick(id) { if (id === run) return; run = id; found = null; settled = ''; zoom = null; cursor = null; pinned = false; folded = new Map(); chosen = '/'; }

// -- the tree --------------------------------------------------------------------------------------------------------------
const all = (branch) => [branch, ...branch.children.flatMap(all)];
function isOpen(branch) {
  if (folded.has(branch.key)) return !folded.get(branch.key);
  if (branch.kind !== 'part') return true;
  return branch.children.filter((c) => c.load?.counted).length > 1 && all(found.tree).length <= MANY;
}
function visible() {
  const out = [], aside = $('pw-aside').checked, words = $('pw-find').value.trim().toLowerCase();
  const hit = (b) => `${b.label} ${b.part || ''}`.toLowerCase().includes(words);
  const any = (b) => hit(b) || b.children.some(any);
  const add = (b, depth, shown) => {
    if (b.load && !b.load.counted && !aside) return;
    if (!aside && b.kind === 'part' && !b.children.some((c) => c.load.counted)) return;       // only heat or sums in it
    if (words && !shown && !any(b)) return;
    const below = b.children.filter((c) => aside || !c.load || c.load.counted), open = words ? true : isOpen(b);
    out.push({ b, depth, open, folds: below.length > 0 });
    const by = sort[0] === 'label' ? (x, y) => sort[1] * x.label.localeCompare(y.label, undefined, { numeric: true }) : (x, y) => sort[1] * (x[sort[0]] - y[sort[0]]);
    if (open) below.sort(by).forEach((c) => add(c, depth + 1, shown || hit(b)));
  };
  if (found?.tree) add(found.tree, 0, false);
  return out;
}
const heading = [['label', 'What', 'Machine, subsystem, part, load'], ['average', 'Average', 'Over the time that is seen'], ['peak', 'Peak', 'The highest value, at any single step'], ['peak_at', 'Peak at', 'When the peak was'], ['joules', 'Energy', 'Over the time that is seen'], ['joules', 'Share', 'Of the energy of the whole machine']];
const sameSort = (key) => sort[0] === key;

function row({ b, depth, open, folds }) {
  const load = b.load, badge = load && KINDS[load.kind];
  const strip = h('canvas', { class: 'pw-strip' });
  return h('div', { class: `pw-row pw-${b.kind}${load && !load.counted ? ' aside' : ''}`, role: 'row', tabindex: b.key === chosen ? 0 : -1, 'data-key': b.key, 'aria-level': depth + 1, 'aria-expanded': folds ? String(open) : null, 'aria-selected': String(b.key === chosen), onclick: () => choose(b.key) },
    h('div', { role: 'gridcell', class: 'pw-name', style: `--d:${depth}` },
      folds && depth ? h('button', { class: 'pw-fold', tabindex: -1, 'aria-label': `${open ? 'Fold' : 'Unfold'} ${b.label}`, onclick: (e) => { e.stopPropagation(); fold(b, open); } }, open ? '▾' : '▸') : h('span', { class: 'pw-fold' }),
      h('span', { class: 'pw-label', title: b.part || b.label }, b.label), badge ? h('small', { class: `pw-kind pw-is-${load.kind}`, title: badge[1] }, load.counted ? badge[0] : 'not counted') : null),
    ...['average', 'peak', 'at', 'energy'].map((k) => h('div', { role: 'gridcell', class: 'num', 'data-cell': k })),
    h('div', { role: 'gridcell', class: 'pw-share' }, h('i'), h('span', { 'data-cell': 'share' })), h('div', { role: 'gridcell', class: 'pw-when' }, strip));
}
function fold(b, open) { folded.set(b.key, open); draw(); }
function choose(key) { chosen = key; draw(); }

function drawRows() {
  const list = $('pw-rows'), shown = visible(), key = JSON.stringify([run, shown.map(({ b, depth, open, folds }) => [b.key, b.label, depth, open, folds, b.load?.counted])]);
  if (!shown.some(({ b }) => b.key === chosen) && found?.tree) chosen = '/';
  if (key !== rowsKey) { const focus = list.contains(document.activeElement); rowsKey = key; list.replaceChildren(...shown.map(row)); if (focus) list.querySelector(`[data-key="${CSS.escape(chosen)}"]`)?.focus({ preventScroll: true }); }
  const whole = found?.tree?.joules || 0;
  shown.forEach(({ b }, k) => {
    const node = list.children[k], cell = (name, text) => { const c = node.querySelector(`[data-cell=${name}]`); if (c.textContent !== text) c.textContent = text; };
    node.setAttribute('aria-selected', String(b.key === chosen)); node.tabIndex = b.key === chosen ? 0 : -1;
    cell('average', cursor === null ? watts(b.average) : watts(b.curve[cursor] || 0)); cell('peak', watts(b.peak)); cell('at', b.peak > 1.001 * b.average ? stamp(b.peak_at, Math.max(1e-6, (found.to - found.from) / 1000)) : '–'); cell('energy', energy(b.joules));
    const part = whole && !(b.load && !b.load.counted) ? b.joules / whole : null;
    cell('share', part === null ? '–' : part && part < 0.001 ? '<0.1 %' : `${(100 * part).toFixed(part < 0.0995 ? 1 : 0)} %`);
    node.querySelector('.pw-share i').style.width = `${100 * (part || 0)}%`;
    drawStrip(node.querySelector('.pw-strip'), b);
  });
}

// -- pictures ---------------------------------------------------------------------------------------------------------------
function size(canvas) {
  const w = canvas.clientWidth, hh = canvas.clientHeight, ratio = window.devicePixelRatio || 1;
  if (canvas.width !== Math.round(w * ratio) || canvas.height !== Math.round(hh * ratio)) { canvas.width = Math.round(w * ratio); canvas.height = Math.round(hh * ratio); }
  const g = canvas.getContext('2d'); g.setTransform(ratio, 0, 0, ratio, 0, 0); g.clearRect(0, 0, w, hh);
  return [g, w, hh];
}
/** What the full colour or height stands for: a short spike, as of the first step of a run, must not hide the rest. */
function top(curve) {
  const sorted = curve.filter((v) => v > 0).sort((a, b) => a - b), most = sorted[sorted.length - 1] || 0, usual = sorted[Math.floor(0.97 * (sorted.length - 1))] || 0;
  return most > 3 * usual ? usual * 1.25 : most;
}
let ramp = [];
function readRamp() { ramp = ['--cold', '--heat-0', '--heat-1', '--heat-2', '--heat-3', '--heat-4'].map(paint); }
/** Six steps of one colour: none, up to 5, 20, 45, 75 % and more of the row's own highest. */
const colour = (v, high) => ramp[!v || !high ? 0 : v < 0.05 * high ? 1 : v < 0.2 * high ? 2 : v < 0.45 * high ? 3 : v < 0.75 * high ? 4 : 5];
function drawStrip(canvas, b) {
  const [g, w, hh] = size(canvas), high = $('pw-scale').value === 'machine' ? top(found.tree.curve) : top(b.curve), n = b.curve.length;
  let from = 0;
  for (let k = 1; k <= n; k++) {
    const c = colour(b.curve[from], high);
    if (k < n && colour(b.curve[k], high) === c) continue;
    g.fillStyle = c; g.fillRect((from / n) * w, 0, ((k - from) / n) * w + 0.4, hh); from = k;
  }
  if (cursor !== null) { g.fillStyle = paint('--text'); g.fillRect(((cursor + 0.5) / n) * w - 0.5, 0, 1, hh); }
}
function drawCurve(canvas, b, room = 16) {
  const [g, w, hh] = size(canvas), curve = b?.curve || [], n = curve.length, high = top(curve) * 1.08 || 1, foot = hh - room, y = (v) => foot - Math.min(1, v / high) * (foot - 14), x = (k) => ((k + 0.5) / n) * w;
  if (!n) return;
  const span = found.to - found.from, step = tickStep(span, w), muted = paint('--muted'), line = paint('--line');
  g.font = `10px ${paint('--mono')}`; g.textBaseline = 'alphabetic';
  g.fillStyle = line; g.fillRect(0, foot, w, 1);
  for (const t of ticks(found.from, found.to, step)) {
    const at = ((t - found.from) / span) * w, words = stamp(t, step), wide = g.measureText(words).width;
    g.fillStyle = line; g.fillRect(at, 14, 1, foot - 14); g.fillStyle = muted; g.fillText(words, Math.max(0, Math.min(w - wide, at - wide / 2)), hh - 4);
  }
  g.beginPath(); g.moveTo(0, foot); g.lineTo(0, y(curve[0])); curve.forEach((v, k) => g.lineTo(x(k), y(v))); g.lineTo(w, y(curve[n - 1])); g.lineTo(w, foot); g.closePath();
  g.globalAlpha = 0.18; g.fillStyle = paint('--power'); g.fill(); g.globalAlpha = 1;
  g.beginPath(); curve.forEach((v, k) => g[k ? 'lineTo' : 'moveTo'](x(k), y(v))); g.strokeStyle = paint('--power'); g.lineWidth = 2; g.lineJoin = 'round'; g.stroke();
  const mean = y(b.average); g.setLineDash([4, 4]); g.strokeStyle = muted; g.lineWidth = 1; g.beginPath(); g.moveTo(0, mean); g.lineTo(w, mean); g.stroke(); g.setLineDash([]);
  const cut = Math.max(...curve) > high;
  g.fillStyle = paint('--text-soft'); g.fillText(cut ? `top of the picture: ${watts(high)}; ▴ goes on up to ${watts(b.peak)}` : `top: ${watts(high)}`, 2, 10);
  if (cut) curve.forEach((v, k) => { if (v > high && !(curve[k - 1] > high)) g.fillText('▴', Math.min(w - 8, Math.max(0, x(k) - 3)), 22); });
  if (cursor !== null) { g.fillStyle = paint('--text'); g.fillRect(x(cursor) - 0.5, 14, 1, foot - 14); }
}

// -- what is said ------------------------------------------------------------------------------------------------------------
function drawStats() {
  const tree = found?.tree, box = $('pw-stats');
  if (!tree) return box.replaceChildren();
  const one = (name, value, note, attrs = {}) => h('div', attrs, h('span', {}, name), h('b', {}, value), h('small', {}, note)), capacity = found.battery_wh;
  const supplied = found.supplies || [], width = (found.to - found.from) / BINS, big = all(tree).filter((b) => b.kind === 'load' && b.load.counted).sort((a, b) => (cursor === null ? b.joules - a.joules : b.curve[cursor] - a.curve[cursor]))[0];
  box.replaceChildren(...[
    cursor === null ? one('Average', watts(tree.average), `over ${lasting(found.to - found.from)}`) : one('At the cursor', watts(tree.curve[cursor]), stamp(found.from + (cursor + 0.5) * width, width)),
    one('Peak', watts(tree.peak), `at ${stamp(tree.peak_at, Math.max(1e-6, (found.to - found.from) / 1000))}`),
    one('Energy', energy(tree.joules), `${scaled(tree.average * 24 / 1000, 'kWh').replace(' kkWh', ' MWh').replace(' mkWh', ' Wh').replace(' µkWh', ' mWh')} in a day like this`),
    big ? one('Needs the most', big.label, watts(cursor === null ? big.average : big.curve[cursor])) : null,
    capacity ? one('Battery lasts', tree.average > 0 ? hours(capacity * 3600 / tree.average) : '–', `${capacity} Wh at this average`) : null,
    supplied.map((s) => one(`From ${s.label}`, watts(s.average), `${s.volts.toFixed(1)} V, lowest ${s.lowest.toFixed(1)} V`))].flat().filter(Boolean));
}
function notes() {
  const out = [];
  for (const s of found?.supplies || []) if (s.lowest < 0.8 * s.volts) out.push(`The voltage of ${s.label} breaks down to ${s.lowest.toFixed(1)} V at ${stamp(s.lowest_at, 0.001)}: it cannot give what is asked of it there. So the parts add up to more than it gave.`);
  if (found?.silent?.length) out.push(`Not recorded in this run, so missing here: ${found.silent.slice(0, 5).join(', ')}${found.silent.length > 5 ? ` and ${found.silent.length - 5} more` : ''}.`);
  const guesses = found?.tree ? all(found.tree).filter((b) => b.load?.counted && b.load.kind === 'estimate' && !b.load.changed).length : 0;
  if (guesses) out.push(`${guesses} ${guesses === 1 ? 'row is an estimate' : 'rows are estimates'} from usual ratings. Choose one to put in your own number.`);
  const others = runs.find((r) => r.id === run);
  if (others && !mine(others)) out.push('This run is of another project: your settings for loads are not used.');
  return out;
}

function change(id, key, value) {
  const graph = state.graph;
  if (!graph) return;
  graph.view ||= {}; const kept = graph.view.power ||= {}, loads = kept.loads ||= {}, one = loads[id] ||= {};
  if (value === null || value === undefined || value === '') delete one[key]; else one[key] = value;
  if (!Object.keys(one).length) delete loads[id];
  if (!Object.keys(loads).length) delete kept.loads;
  tidy(); sideKey = ''; markDirty(); tick();
}
function tidy() { const kept = state.graph.view.power; if (kept && !Object.keys(kept).length) delete state.graph.view.power; }
function number(label, value, unit, apply, hint, attrs = {}) {
  return h('label', { class: 'pw-field', title: hint }, h('span', {}, label), h('input', { type: 'number', step: 'any', min: 0, value, ...attrs, onchange: (e) => { const v = e.target.value.trim(); if (v !== '' && !(Number(v) >= 0)) { toast('A number of 0 or more is needed', true); return; } apply(v === '' ? null : Number(v)); } }), h('small', {}, unit));
}
function drawSide() {
  const side = $('pw-side'), b = found?.tree && all(found.tree).find((one) => one.key === chosen);
  if (!b) { sideKey = ''; side.replaceChildren(h('p', { class: 'pw-soft' }, 'Choose a row to see how its power is worked out.')); return; }
  const key = JSON.stringify([run, b.key, b.load, notes(), Boolean(b.part && findNode(b.part))]);
  if (key !== sideKey && !(sideKey && side.contains(document.activeElement) && document.activeElement.matches('input') && live())) {
    sideKey = key;
    const load = b.load, id = load?.id, ours = !runs.find((r) => r.id === run) || mine(runs.find((r) => r.id === run)), can = (k) => load.tunable.includes(k);
    const own = load?.own && (settings().own || []).find((o) => o.id === id);
    side.replaceChildren(...[h('header', {}, h('h2', {}, b.label), b.part && findNode(b.part) ? h('button', { onclick: () => actions.show(b.part), title: 'Show its part on the schematic' }, 'Show the part') : null),
      h('canvas', { class: 'pw-detail', id: 'pw-detail', 'aria-label': `Power of ${b.label} over time`, role: 'img' }),
      h('div', { class: 'pw-facts', id: 'pw-facts' }),
      load ? h('p', {}, h('small', { class: `pw-kind pw-is-${load.kind}` }, KINDS[load.kind][0]), ' ', load.why) : h('p', { class: 'pw-soft' }, b.kind === 'part' ? 'The sum of the loads of this part.' : 'The sum of everything below it.'),
      load?.signal ? h('p', { class: 'pw-soft' }, 'Signal: ', h('code', {}, load.signal)) : null,
      load && !ours ? h('p', { class: 'pw-soft' }, 'Open its project to change how it is worked out.') : null,
      load && ours ? [h('label', { class: 'pw-tick' }, h('input', { type: 'checkbox', checked: load.counted, onchange: (e) => change(id, 'counted', e.target.checked) }), 'Counted in the sums'),
        can('efficiency') ? number('Efficiency', +(100 * load.efficiency).toPrecision(4), '%', (v) => { if (v !== null && !(v > 0 && v <= 100)) { toast('An efficiency is more than 0 and at most 100 %', true); return; } change(id, 'efficiency', v === null ? null : v / 100); }, 'What comes out, of what goes in. Empty: as it was') : null,
        can('idle') ? number('At rest', load.idle, 'W', (v) => change(id, 'idle', v), 'Taken all the time, also when nothing moves: holding current, electronics') : null,
        can('watts') && !own ? number(load.signal ? 'When it is on' : 'Takes', load.watts, 'W', (v) => change(id, 'watts', v), 'From its data sheet, or measured. Empty: the usual value') : null,
        own ? [number('Takes', own.watts, 'W', (v) => { own.watts = v ?? 0; sideKey = ''; markDirty(); tick(); }, 'Watts'), h('button', { onclick: () => { settings().own = settings().own.filter((o) => o !== own); if (!settings().own.length) delete settings().own; tidy(); chosen = '/'; markDirty(); tick(); } }, 'Remove this load')] : null,
        load.changed ? h('button', { onclick: () => { delete settings().loads[id]; if (!Object.keys(settings().loads).length) delete settings().loads; tidy(); sideKey = ''; markDirty(); tick(); } }, 'Back to how it was') : null] : null,
      b.key === '/' && notes().length ? h('ul', { class: 'pw-notes' }, notes().map((n) => h('li', {}, n))) : null].flat(Infinity).filter(Boolean));
  }
  const canvas = $('pw-detail'), facts = $('pw-facts');
  if (canvas) drawCurve(canvas, b);
  facts?.replaceChildren(...[['Average', watts(b.average)], ['Peak', `${watts(b.peak)} at ${stamp(b.peak_at, Math.max(1e-6, (found.to - found.from) / 1000))}`], ['Energy', energy(b.joules)], ['Takes power', `${Math.round(100 * b.busy)} % of the time`]].map(([k, v]) => h('div', {}, h('span', {}, k), h('b', {}, v))));
}

function draw() {
  if (!active()) return;
  readRamp();
  const list = sources(), box = $('pw-run'), key = JSON.stringify(list.map((r) => [r.id, r.status, r.name])), has = Boolean(found?.tree);
  if (box.dataset.key !== key) {
    box.dataset.key = key;
    const name = (r) => `${r.name || r.title || 'run'}${r.started ? `, ${new Date(r.started).toLocaleString([], { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })}` : ''}${r.status && r.status !== 'done' ? ` (${r.status})` : ''}`;
    const group = (label, some) => (some.length ? h('optgroup', { label }, some.map((r) => h('option', { value: r.id }, name(r)))) : null), here = (r) => r.id === state.session?.session || mine(r);
    box.replaceChildren(...(list.length ? [group('This project', list.filter(here)), group('Other projects', list.filter((r) => !here(r)))].filter(Boolean) : [h('option', { value: '' }, 'no run yet')]));
  }
  if (!run && list.length && !box.querySelector('option[value=""]')) box.prepend(h('option', { value: '' }, 'choose a run'));
  if (run) box.querySelector('option[value=""]')?.remove();
  box.value = run;
  $('pw-start').disabled = !state.graph || live(state.session);
  $('pw-add').disabled = !state.graph;
  $('pw-all').hidden = !zoom; $('pw-csv').disabled = !has;
  if (document.activeElement !== $('pw-battery')) $('pw-battery').value = settings().battery_wh ?? '';
  $('pw-empty').hidden = has; $('pw-table').hidden = !has; $('pw-legend').hidden = !has;
  if (!has) $('pw-empty').textContent = failed || (run && !found ? 'Reading the run…' : live() ? 'The run has just begun…' : !state.graph ? 'Open a project first.' : found?.loads ? `${found.loads} loads found in this project. Run it to see what they take.` : 'Nothing here says what it takes: no pin in watts, no volts and amperes of one part, no processor. Add a load by hand.');
  $('pw-first').textContent = cursor === null ? 'Average' : 'At cursor';
  for (const b of $('pw-head').querySelectorAll('button')) b.parentElement.setAttribute('aria-sort', sameSort(b.dataset.sort) ? (sort[1] < 0 ? 'descending' : 'ascending') : 'none');
  drawStats();
  if (has) { drawRows(); drawCurve($('pw-curve'), found.tree); } else { rowsKey = ''; $('pw-rows').replaceChildren(); }
  drawSide();
  const warn = has && (found.supplies || []).some((s) => s.lowest < 0.8 * s.volts);
  $('pw-warn').hidden = !warn; if (warn) $('pw-warn').textContent = `⚠ ${notes()[0]}`;
}

// -- hands --------------------------------------------------------------------------------------------------------------------
function overCurve(canvas) {
  const at = (e) => { const r = canvas.getBoundingClientRect(); return Math.min(1, Math.max(0, (e.clientX - r.left) / r.width)); }, mark = $('pw-mark');
  let from = null;
  const move = (e) => {
    if (!found?.tree) return;
    const x = at(e);
    if (from !== null && Math.abs(x - from) > 0.01) { Object.assign(mark.style, { left: `${100 * Math.min(x, from)}%`, width: `${100 * Math.abs(x - from)}%` }); mark.hidden = false; }
    if (!pinned) { cursor = Math.min(found.tree.curve.length - 1, Math.floor(x * found.tree.curve.length)); draw(); }
  };
  canvas.onpointerdown = (e) => { if (e.button || !found?.tree) return; from = at(e); canvas.setPointerCapture(e.pointerId); };
  canvas.onpointermove = move;
  canvas.onpointerup = (e) => {
    if (from === null) return;
    const to = at(e), start = from; from = null; mark.hidden = true;
    if (Math.abs(to - start) > 0.01) { const span = found.to - found.from; zoom = [found.from + Math.min(start, to) * span, found.from + Math.max(start, to) * span]; cursor = null; pinned = false; tick(); return; }
    const hold = !pinned; pinned = false; move(e); pinned = hold;
  };
  canvas.onpointercancel = () => { from = null; mark.hidden = true; };
  canvas.onpointerleave = () => { if (!pinned && from === null) { cursor = null; draw(); } };
  canvas.ondblclick = () => { zoom = null; pinned = false; cursor = null; tick(); };
  canvas.onkeydown = (e) => {
    const n = found?.tree?.curve.length, step = { ArrowLeft: -1, ArrowRight: 1, PageUp: -20, PageDown: 20 }[e.key];
    if (step && n) { cursor = Math.min(n - 1, Math.max(0, (cursor ?? 0) + step)); pinned = true; } else if (e.key === 'Escape') { cursor = null; pinned = false; if (zoom) { zoom = null; tick(); } } else return;
    e.preventDefault(); draw();
  };
}
function addLoad() {
  const box = h('dialog', { id: 'pw-dialog' }), parts = (state.graph.nodes || []).filter((n) => n.kind === 'instance');
  const name = h('input', { required: true, maxlength: 60, placeholder: 'Wi-Fi module' }), takes = h('input', { type: 'number', step: 'any', min: 0, required: true, placeholder: '0.8' });
  const part = h('select', {}, h('option', { value: '' }, 'the whole machine'), parts.map((n) => h('option', { value: n.id }, n.label || n.id))), signal = h('input', { list: 'pw-signals', placeholder: 'all the time' });
  const known = new Set((state.graph.nodes || []).flatMap((n) => (n.ports || []).filter((p) => p.direction === 'out' && p.signal).map((p) => p.signal)));
  if (b_part()) part.value = b_part();
  box.append(h('form', { method: 'dialog', onsubmit: (e) => {
    if (e.submitter?.value !== 'ok') return;
    if (signal.value.trim() && !known.has(signal.value.trim())) { e.preventDefault(); toast('This project has no such signal', true); return; }
    const id = `own-${Date.now().toString(36)}`; state.graph.view ||= {}; const kept = state.graph.view.power ||= {};
    (kept.own ||= []).push({ id, label: name.value.trim(), watts: Number(takes.value), ...(part.value ? { part: part.value } : {}), ...(signal.value.trim() ? { signal: signal.value.trim() } : {}) });
    chosen = `load:${id}`; if (part.value) folded.set(`part:${part.value}`, false); markDirty(); tick();
  } }, h('h2', {}, 'Add a load'), h('p', {}, 'Something that takes power and is not in the model.'), h('label', {}, 'Name', name), h('label', {}, 'Takes, in watts', takes), h('label', {}, 'Belongs to', part),
  h('label', {}, 'Times this signal (0…1 for on and off)', signal), h('datalist', { id: 'pw-signals' }, [...known].map((s) => h('option', { value: s }))),
  h('div', { class: 'row' }, h('button', { value: 'cancel', formnovalidate: true }, 'Cancel'), h('button', { value: 'ok', class: 'primary' }, 'Add'))));
  box.onclose = () => box.remove();
  document.body.append(box); box.showModal();
}
const b_part = () => (found?.tree && all(found.tree).find((one) => one.key === chosen)?.part) || '';
function saveCsv() {
  const quoted = (v) => (/[",\n]/.test(v) ? `"${String(v).replaceAll('"', '""')}"` : v), width = (found.to - found.from) / BINS, lines = [];
  const add = (b, way) => { const path = [...way, b.label]; lines.push([path.join(' > '), b.load ? b.load.kind : b.kind, b.load && !b.load.counted ? 'no' : 'yes', b.average, b.peak, b.peak_at, b.joules / 3600, ...b.curve].map(quoted).join(',')); b.children.forEach((c) => add(c, path)); };
  add(found.tree, []);
  const head = ['what', 'kind', 'counted', 'average W', 'peak W', 'peak at s', 'energy Wh', ...found.tree.curve.map((_, k) => `W at ${+(found.from + (k + 0.5) * width).toPrecision(6)} s`)].join(',');
  const url = URL.createObjectURL(new Blob([`${head}\n${lines.join('\n')}\n`], { type: 'text/csv' }));
  h('a', { href: url, download: `${(state.graph?.name || 'run').replace(/[^\w-]+/g, '-')}-power.csv` }).click();
  setTimeout(() => URL.revokeObjectURL(url), 10000);
}

function init() {
  $('pw-head').append(...heading.map(([key, name, hint], k) => h('div', { role: 'columnheader' }, h('button', { id: k === 1 ? 'pw-first' : null, 'data-sort': key, title: `${hint}. Click to sort`, onclick: () => { sort = [key, sameSort(key) ? -sort[1] : key === 'label' ? 1 : -1]; draw(); } }, name))), h('div', { role: 'columnheader', class: 'pw-when' }, 'When'));
  $('pw-run').onchange = () => { pick($('pw-run').value); tick(); };
  $('pw-start').onclick = () => emit('run-request');
  $('pw-all').onclick = () => { zoom = null; tick(); };
  $('pw-aside').onchange = $('pw-find').oninput = $('pw-scale').onchange = draw;
  $('pw-battery').onchange = (e) => {
    if (!state.graph) return;
    const v = Number(e.target.value); state.graph.view ||= {}; const kept = state.graph.view.power ||= {};
    if (v > 0) kept.battery_wh = v; else delete kept.battery_wh;
    tidy(); markDirty(); tick();
  };
  $('pw-add').onclick = addLoad; $('pw-csv').onclick = saveCsv;
  $('pw-rows').onkeydown = (e) => {
    if (e.target.closest('.pw-row') !== e.target) return;
    const shown = visible(), k = shown.findIndex(({ b }) => b.key === chosen), now = shown[k], to = { ArrowDown: k + 1, ArrowUp: k - 1, Home: 0, End: shown.length - 1 }[e.key];
    if (to !== undefined) { if (shown[to]) choose(shown[to].b.key); } else if (e.key === 'ArrowRight' && now.folds && !now.open) fold(now.b, false); else if (e.key === 'ArrowLeft' && now.folds && now.open && now.depth) fold(now.b, true); else return;
    e.preventDefault(); $('pw-rows').querySelector(`[data-key="${CSS.escape(chosen)}"]`)?.focus();
  };
  overCurve($('pw-curve'));
  new ResizeObserver(draw).observe($('pw-table'));
  new MutationObserver(draw).observe(document.documentElement, { attributeFilter: ['data-theme'] });
  document.addEventListener('workspace', (e) => { if (e.detail === 'power') { draw(); tick(); } });
  on('run-started', () => setTimeout(tick, 100));
  on('graph-loaded', () => { pick(''); found = null; settled = ''; tick(); });
  on('graph-changed', () => { if (active()) tick(); });
  setInterval(tick, 1000);
  tick();
}

init();
