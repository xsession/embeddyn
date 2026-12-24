// embeddyn Lab: the Metrics page of the dock. Two tables, both along the machine tree (systree.js):
//   Metrics   what the project asks of a run (its metrics: section, metrics.py), written here and worked out at the end
//             of a run, or at once from the run that is shown
//   Signals   least, greatest, mean, rms and last value of every signal, from the samples the page has, also while it runs
import { api, data, formatValue, markDirty, on, signalUnit, state, toast } from './store.js';
import * as scope from './systree.js';

const page = document.getElementById('metrics'), dock = document.getElementById('dock-metrics');
const h = (tag, attrs = {}, ...children) => {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) if (k.startsWith('on')) node.addEventListener(k.slice(2), v); else if (v !== undefined && v !== null && v !== false) node.setAttribute(k, v === true ? '' : v);
  node.append(...children.flat(Infinity).filter((c) => c !== null && c !== undefined && c !== false));
  return node;
};
const TYPES = [['stats', 'Peak, RMS, mean, least, greatest'], ['step_response', 'How it reaches a target: rise, overshoot, settling'], ['integral', 'Sum over the time (power gives energy)'], ['threshold', 'When it crosses a level']];
const WORDS = { final_value: 'final value', steady_state_error: 'remaining error', iae: 'IAE', ise: 'ISE', itae: 'ITAE', rise_time: 'rise time', overshoot: 'overshoot', peak_time: 'peak at', settling_time: 'settled after',
  peak: 'peak', rms: 'RMS', mean: 'mean', min: 'least', max: 'greatest', integral: 'integral', time: 'at', delay: 'after', crossings: 'crossings' };
const SECONDS = new Set(['rise_time', 'peak_time', 'settling_time', 'time', 'delay']);
const LIVE = ['starting', 'running', 'paused'];
let shown = '', worked = {}, asked = '', form = null, cells = null, drawnFor = '';
const folded = new Map();                                                     // group -> open or not, as the user left it

const live = () => shown === state.session?.session && LIVE.includes(state.session?.status);
const specs = () => state.graph?.extra?.metrics || {};
const figure = (key, value, unit) => {
  if (value === null || value === undefined) return 'never';
  if (key === 'crossings') return String(value);
  if (key === 'overshoot') return `${+value.toPrecision(4)} %`;
  const of = SECONDS.has(key) ? 's' : key === 'integral' && unit === 'W' ? 'J' : !unit ? '' : key === 'integral' || key === 'iae' ? `${unit}·s` : key === 'ise' ? `${unit}²·s` : key === 'itae' ? `${unit}·s²` : unit;
  return formatValue(value, of);
};

/** [[path of the subsystem, items]] below the chosen one, in the order of the tree; what is not in it is left out. */
export function grouped(items, signalOf) {
  const path = scope.chosen(), top = scope.level(path), out = new Map();
  for (const item of items) {
    const at = scope.placesOf(signalOf(item)), home = at.find((p) => scope.within([p], path));
    if (home === undefined && (path || at.length)) continue;
    const key = home === undefined ? '' : scope.below(home, top) ?? home;
    if (!out.has(key)) out.set(key, []);
    out.get(key).push(item);
  }
  const order = ['', top, ...(scope.find(scope.treeOf(state.graph), top)?.children || []).map((c) => c.path)];
  return [...out].sort((a, b) => order.indexOf(a[0]) - order.indexOf(b[0]));
}
const heading = (path) => (path === '' || path === scope.level() ? (path ? `${path.split('/').pop()}${scope.find(scope.treeOf(state.graph), path)?.children.length ? ' itself' : ''}` : 'Whole machine') : path.split('/').pop());
const into = (path) => path && path !== scope.level() && h('button', { class: 'mini', title: 'Look at this subsystem alone', onclick: (e) => { e.preventDefault(); scope.choose(path); } }, 'alone');

// -- the metrics of the project ----------------------------------------------------------------------------------------
async function work() {
  const wanted = specs(), key = `${shown}|${JSON.stringify(wanted)}`;
  if (!shown || live() || !Object.keys(wanted).length || key === asked) return;
  asked = key;
  try {
    const { metrics } = await api('metrics', { run: shown, specs: wanted });
    if (asked === key) { worked = metrics; render(); }
  } catch (error) { if (asked === key) { worked = {}; asked = ''; toast(error.message, true); } }
}
function save(old, name, spec) {
  const extra = state.graph.extra ||= {}, list = Object.entries(extra.metrics || {}), k = list.findIndex(([n]) => n === old);
  if (spec) { if (k < 0) list.push([name, spec]); else list[k] = [name, spec]; } else if (k >= 0) list.splice(k, 1);
  if (list.length) extra.metrics = Object.fromEntries(list); else delete extra.metrics;
  form = null;
  markDirty();
}
function begin(old, signal = '') {
  const values = data.column(signal) || [], onOff = values.length > 0 && values.every((v) => v === 0 || v === 1 || v === null);
  const spec = specs()[old] || { type: onOff ? 'threshold' : 'stats', signal };       // of an alarm one asks when it came
  let name = old || '';
  if (!old && signal) { const base = signal.split('.').pop().replace(/\W+/g, '_'); name = base; for (let i = 2; specs()[name]; i++) name = `${base}_${i}`; }
  form = { old, name, spec: { ...spec }, wrong: '' };
  render();
  page.querySelector('.mt-form input')?.focus();
}
function editor() {
  const f = form, s = f.spec, own = scope.signals(), names = Object.keys(state.graph.signals).filter((n) => !own || own.has(n) || n === s.signal);
  const field = (label, key, hint = '', list = false) => h('label', { title: hint }, label, h('input', { value: s[key] ?? '', list: list && 'mt-signals', placeholder: hint, spellcheck: 'false', oninput: (e) => { s[key] = e.target.value.trim(); } }));
  const done = () => {
    const out = { type: s.type, signal: s.signal }, number = (key, label) => { if (s[key] === undefined || s[key] === '') return; const v = Number(String(s[key]).replace(',', '.')); if (!Number.isFinite(v)) throw new Error(`${label} must be a number`); out[key] = v; };
    try {
      if (!f.name) throw new Error('It needs a name');
      if (f.name !== f.old && specs()[f.name]) throw new Error(`There is a metric ${f.name} already`);
      if (!state.graph.signals[s.signal]) throw new Error(s.signal ? `There is no signal ${s.signal}` : 'Which signal?');
      if (s.type === 'step_response') {
        if (s.target === undefined || s.target === '') throw new Error('Which target: a number or a signal?');
        if (state.graph.signals[s.target]) out.target = s.target; else if (Number.isFinite(Number(s.target))) out.target = Number(s.target); else throw new Error(`The target ${s.target} is neither a number nor a signal`);
        number('settling_band', 'The band');
        if (out.settling_band !== undefined && !(out.settling_band > 0 && out.settling_band < 1)) throw new Error('The band is a share between 0 and 1');
      }
      if (s.type === 'threshold') { number('threshold', 'The level'); if (s.direction && s.direction !== 'rising') out.direction = s.direction; }
      number('start', 'From'); number('end', 'To');
      if (out.end !== undefined && out.end <= (out.start ?? 0)) throw new Error('To must be later than from');
      save(f.old, f.name, out);
    } catch (error) { f.wrong = error.message; render(); }
  };
  return h('form', { class: 'mt-form', onsubmit: (e) => { e.preventDefault(); done(); }, onkeydown: (e) => { if (e.key === 'Escape') { e.stopPropagation(); form = null; render(); } } },
    h('datalist', { id: 'mt-signals' }, names.map((n) => h('option', { value: n }))),
    h('label', {}, 'Name', h('input', { value: f.name, spellcheck: 'false', oninput: (e) => { f.name = e.target.value.trim(); } })),
    field('Signal', 'signal', 'type to search', true),
    h('label', {}, 'What', h('select', { onchange: (e) => { s.type = e.target.value; render(); } }, TYPES.map(([v, t]) => h('option', { value: v, selected: v === s.type }, t)))),
    s.type === 'step_response' && [field('Target', 'target', 'number or signal', true), field('Settled within', 'settling_band', '0.02 of the step')],
    s.type === 'threshold' && [field('Level', 'threshold', '0.5'), h('label', {}, 'Direction', h('select', { onchange: (e) => { s.direction = e.target.value; } }, ['rising', 'falling', 'either'].map((d) => h('option', { selected: d === (s.direction || 'rising') }, d))))],
    field('From (s)', 'start', 'the start'), field('To (s)', 'end', 'the end'),
    h('button', { class: 'primary', type: 'submit' }, f.old ? 'Change' : 'Add'), h('button', { type: 'button', onclick: () => { form = null; render(); } }, 'Cancel'),
    f.wrong && h('span', { class: 'mt-wrong', role: 'alert' }, f.wrong));
}
function metricRow([name, spec]) {
  const found = worked[name], unit = signalUnit(spec.signal), gone = !state.graph.signals[spec.signal];
  return h('tr', {}, h('td', {}, h('b', {}, name)), h('td', { title: TYPES.find(([t]) => t === (spec.type || 'stats'))?.[1] }, h('code', {}, spec.signal)),
    h('td', { class: 'mt-figures' }, gone ? h('span', { class: 'mt-wrong' }, 'This signal is no longer in the project: a run will be refused') : !shown ? h('small', {}, 'after a run') : live() ? h('small', {}, 'when the run ends') : !found ? h('small', {}, '…')
      : found.error ? h('span', { class: 'mt-wrong' }, found.error) : Object.entries(found.figures).map(([k, v]) => h('span', {}, h('small', {}, WORDS[k] || k), ' ', figure(k, v, unit)))),
    h('td', {}, h('button', { class: 'mini', title: 'Change it', 'aria-label': `Change the metric ${name}`, onclick: () => begin(name) }, '✎'), h('button', { class: 'mini', title: 'Remove it from the project (Ctrl+Z in the schematic brings it back)', 'aria-label': `Remove the metric ${name}`, onclick: () => save(name) }, '✕')));
}

// -- every signal ----------------------------------------------------------------------------------------------------------
/** The figures of metrics.py signal_stats, over the samples that have a value. */
export function statistics(times, values) {
  let min = Infinity, max = -Infinity, sum = 0, square = 0, span = 0, t0 = null, v0 = 0, last = null;
  for (let i = 0; i < values.length; i++) {
    const v = values[i], t = times[i];
    if (v === null || v === undefined || Number.isNaN(v)) { t0 = null; continue; }
    if (v < min) min = v;
    if (v > max) max = v;
    if (t0 !== null) { const d = t - t0; span += d; sum += d * (v0 + v) / 2; square += d * (v0 * v0 + v * v) / 2; }
    t0 = t; v0 = last = v;
  }
  return last === null ? null : { min, max, mean: span > 0 ? sum / span : last, rms: span > 0 ? Math.sqrt(square / span) : Math.abs(last), last };
}
const sofar = () => (data.length ? `${live() ? 'so far: ' : ''}${formatValue(data.time.at(-1), 's')}, ${data.length} samples` : '');
function numbers() {
  const head = page.querySelector('.mt-sofar');
  if (head) head.textContent = sofar();
  for (const [name, row] of cells || []) {
    if (!row.group.open) continue;
    const found = statistics(data.time, data.column(name) || []);
    row.cells.forEach((cell, i) => { const text = found ? formatValue(found[['min', 'max', 'mean', 'rms', 'last'][i]], signalUnit(name)) : '—'; if (cell.textContent !== text) cell.textContent = text; });
  }
}
function signalTables() {
  cells = new Map();
  const known = state.graph.signals, names = data.names.filter((n) => known[n]), groups = grouped(names, (n) => n);
  return groups.map(([path, own]) => {
    const key = `${scope.chosen()}|${path}`, group = h('details', { class: 'mt-group', open: folded.get(key) ?? (groups.length === 1 || names.length <= 24), ontoggle: () => { folded.set(key, group.open); numbers(); } },
      h('summary', {}, h('b', {}, heading(path)), h('small', {}, ` ${own.length} signal${own.length === 1 ? '' : 's'} `), into(path)),
      h('table', {}, h('tr', {}, ['Signal', 'Least', 'Greatest', 'Mean', 'RMS', 'Last', ''].map((t) => h('th', {}, t))), own.map((name) => {
        const five = Array.from({ length: 5 }, () => h('td', { class: 'num' }, '—'));
        cells.set(name, { cells: five, get group() { return group; } });
        return h('tr', {}, h('td', {}, name), five, h('td', {}, h('button', { class: 'mini', title: 'Make a metric of it: it is then worked out for every run, and compared in Runs', 'aria-label': `Metric of ${name}`, onclick: () => begin('', name) }, '＋')));
      })));
    return group;
  });
}

// -- the page ------------------------------------------------------------------------------------------------------------------
function render() {
  if (dock.classList.contains('hidden') || !state.graph) return;
  const path = scope.chosen(), list = Object.entries(specs()), groups = grouped(list.filter(([, s]) => state.graph.signals[s?.signal]), ([, s]) => s.signal), lost = list.filter(([, s]) => !state.graph.signals[s?.signal]);
  const seen = groups.reduce((n, [, g]) => n + g.length, 0) + lost.length, top = dock.scrollTop;
  page.replaceChildren(
    h('div', { class: 'mt-head' }, h('b', {}, 'Metrics'), path && h('button', { class: 'mini', title: 'Only what is in this subsystem. Click: the whole machine', onclick: () => scope.choose('') }, `${path.split('/').pop()}${list.length ? `: ${seen} of ${list.length}` : ''} ✕`),
      !form && h('button', { class: 'mini', onclick: () => begin('') }, '＋ Metric'), h('small', {}, 'Figures of a run, worked out when it ends, kept with it and compared in Runs. They are saved in the project.')),
    form ? editor() : '',
    seen ? h('table', { class: 'mt-metrics' }, [...groups, ...(lost.length ? [[null, lost]] : [])].map(([at, own]) => [(groups.length > 1 || at === null) && h('tr', { class: 'mt-at' }, h('td', { colspan: 4 }, at === null ? 'Without a signal' : heading(at), ' ', at !== null && into(at))), own.map(metricRow)]))
      : h('div', { class: 'small' }, list.length ? 'None of the metrics is in this subsystem.' : 'The project has no metrics yet. ＋ beside a signal makes one.'),
    h('div', { class: 'mt-head' }, h('b', {}, 'Signals'), h('small', { class: 'mt-sofar' }, sofar())),
    ...(data.length ? signalTables() : [h('div', { class: 'small' }, 'Run the project: least, greatest, mean and RMS of every signal stand here, also while it runs.')]));
  drawnFor = data.names.length && data.length ? shown || 'data' : '';
  numbers();
  dock.scrollTop = top;
  work();
}
/** The dock shows this page. */
export function open() { shown ||= state.session?.session || ''; render(); }

on('run-started', () => { shown = state.session?.session || ''; worked = {}; asked = ''; render(); });
on('run-ended', (id) => { shown = id; asked = ''; render(); });
on('run-shown', (id) => { shown = id; worked = {}; asked = ''; render(); });
on('graph-loaded', () => { shown = asked = ''; worked = {}; form = null; render(); });
for (const name of ['scope', 'graph-changed']) on(name, () => { if (!form || name === 'scope') render(); });
setInterval(() => {
  if (dock.classList.contains('hidden') || !live() || !data.length) return;
  if (!drawnFor && !form) render(); else numbers();
}, 1000);
