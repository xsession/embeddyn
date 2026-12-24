// embeddyn Lab: the run history (gui/runs.py), the Runs page of the dock. A click on a run compares it with the reference
// of its project, or else with the run before it: what changed in the project, the metrics, and every signal, the one
// furthest apart first.
import { api, data, emit, formatValue, on, state, toast } from './store.js';
import { askSure, askText } from './browse.js';
import * as scope from './systree.js';

const page = document.getElementById('dock-runs');
const h = (tag, attrs = {}, ...children) => {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k.startsWith('on')) node.addEventListener(k.slice(2), v);
    else if (v !== undefined && v !== null && v !== false) node.setAttribute(k, v === true ? '' : v);
  }
  node.append(...children.flat(Infinity).filter((c) => c !== null && c !== undefined && c !== false));
  return node;
};
const COLORS = ['#3fd0ff', '#ff9f43'];                                        // the first run, the second one
let runs = [], place = '', keep = 0, chosen = '', against = '', result = null, signal = '', curves = null, every = false, all = false, loading = 0;

const mine = (run) => { const g = state.graph; return !!g && (run.path || g.path ? run.path === (g.path || '') : run.title === g.name); };
const find = (id) => runs.find((r) => r.id === id);
const when = (run) => { const d = new Date(run.started), today = d.toDateString() === new Date().toDateString(); return d.toLocaleString([], today ? { hour: '2-digit', minute: '2-digit', second: '2-digit' } : { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }); };
const title = (run) => run.name || when(run);
const say = (v) => (v === null || v === undefined ? '—' : typeof v === 'number' ? String(+v.toPrecision(5)) : typeof v === 'string' ? v : JSON.stringify(v));
const short = (text) => (/^[0-9a-f]{64}$/.test(text) ? `${text.slice(0, 10)}…` : text);
const safely = (work) => async () => { try { await work(); } catch (error) { toast(error.message, true); } };

function take(answer) { ({ runs, keep, folder: place } = answer); }

export async function refresh(choose = '') {
  take(await api('runs'));
  if (choose && find(choose)) { chosen = choose; against = ''; }
  if (!find(chosen)) { chosen = ''; result = null; }
  if (!page.classList.contains('hidden')) await compare(); else result = null;
}

/** What a run is compared with when nobody says: the reference of its project, else the run before it. */
function partner(run) {
  const same = runs.filter((r) => r.id !== run.id && (run.path || r.path ? r.path === run.path : r.title === run.title));
  return (same.find((r) => r.reference) || same.find((r) => r.started <= run.started && r.rows) || same.find((r) => r.rows))?.id || '';
}

async function compare() {
  const run = find(chosen), my = ++loading;
  result = curves = null;
  if (run && !find(against)) against = partner(run);
  if (run && against && against !== chosen) {
    render();
    const answer = await api('runs', { do: 'compare', a: against, b: chosen, ...(mine(run) ? { specs: state.graph.extra?.metrics || {} } : {}) });
    if (my !== loading) return;
    result = answer;
    // who compares a measured run with an emulated one has walked the Bench's path to its end (testbench.js)
    emit('runs-compared', { measured: Boolean(run.measured) !== Boolean(find(against)?.measured) });
    const here = result.signals.filter((s) => inside(whereOf(s), run));
    if (!here.some((s) => s.name === signal)) signal = here[0]?.name || '';
    if (signal) await plot(my);
  }
  if (my === loading) render();
}

async function plot(my = ++loading) {
  const answer = await api('runs', { do: 'curves', a: against, b: chosen, signal });
  if (my !== loading) return;
  curves = answer;
  render();
}

const change = (run, values) => safely(async () => { take(await api('runs', { do: 'change', id: run.id, ...values })); await compare(); });

function row(run) {
  const pick = () => { if (chosen === run.id) return; chosen = run.id; against = ''; safely(compare)(); };
  return h('tr', { class: `${run.id === chosen ? 'chosen' : ''} ${run.id === against ? 'against' : ''}`, onclick: pick, title: run.error || run.note || '' },
    h('td', {}, h('button', { class: `runs-star ${run.reference ? 'on' : ''}`, title: run.reference ? 'The reference of its project: the others are compared with it' : 'Make it the reference of its project', 'aria-pressed': String(run.reference),
      onclick: (e) => { e.stopPropagation(); change(run, { reference: !run.reference })(); } }, run.reference ? '★' : '☆')),
    h('td', {}, run.name ? [h('b', {}, run.name), ' ', h('small', {}, when(run))] : when(run)), every && h('td', {}, run.title),
    h('td', { class: run.status }, run.status), h('td', { class: 'num' }, `${say(run.seconds)} s`), h('td', { title: run.measured || '' }, run.mock ? 'mock' : run.measured ? 'bench' : ''));
}

function buttons(run) {
  return h('div', { class: 'runs-do' },
    h('button', { title: 'A run with a name is kept until you delete it', onclick: safely(async () => { const name = await askText({ title: 'Name of the run', label: 'Name', value: run.name }); if (name !== null) await change(run, { name })(); }) }, 'Name…'),
    h('button', { title: 'What was tried, what was seen', onclick: safely(async () => { const note = await askText({ title: 'Note to the run', label: 'Note', value: run.note }); if (note !== null) await change(run, { note })(); }) }, 'Note…'),
    h('button', { disabled: !run.rows, title: 'Fills the oscilloscopes, meters and the 3-D view with this run', onclick: safely(() => show(run)) }, 'Show in the instruments'),
    h('a', { class: 'button', href: `/api/runs/csv?id=${run.id}`, download: '' }, 'CSV'),
    h('button', { onclick: safely(async () => { if (await askSure(`Delete the run ${title(run)}? This cannot be undone.`, { ok: 'Delete' })) { take(await api('runs', { do: 'delete', id: run.id })); if (against === run.id) against = ''; if (chosen === run.id) { chosen = ''; against = ''; } await compare(); } }) }, 'Delete…'));
}

async function show(run) {
  if (['starting', 'running', 'paused'].includes(state.session?.status)) return toast('Stop the present run first', true);
  const table = await api('runs', { do: 'rows', id: run.id });
  emit('stop-replay');
  data.reset(table.names, table.units);
  data.follow = true;
  data.append(table.rows);
  emit('frame');
  emit('run-shown', run.id);
  toast(`The instruments show ${title(run)}${table.every > 1 ? `, every ${table.every}th sample` : ''}. Events such as serial text are not kept`);
}

const list = (caption, changes) => changes.length > 0 && [h('h4', {}, caption), h('table', { class: 'runs-changes' }, changes.map((c) => h('tr', {}, h('td', {}, c.what), h('td', {}, c.in === 'b' ? h('i', {}, 'not there') : short(say(c.a))), h('td', {}, '→'), h('td', {}, c.in === 'a' ? h('i', {}, 'not there') : short(say(c.b))))))];

// -- along the machine tree ---------------------------------------------------------------------------------------------
// A run says itself in which subsystems its signals were (runs.py `Where`); one kept by an older Lab does not, and then the
// project that is open tells. The chosen subsystem is one of the open project: runs of others are shown whole.
const whereOf = (item) => item.where || (item.unit !== undefined ? scope.placesOf(item.name) : null);
const inside = (at, run) => !mine(run) || scope.within(at);
function subsystems(run) {
  const found = new Map(), path = mine(run) ? scope.chosen() : '', top = mine(run) ? scope.level(path) : '';
  for (const s of result.signals) {
    const home = (whereOf(s) || []).find((p) => scope.within([p], path));
    if (home === undefined) continue;
    const key = scope.below(home, top) ?? home, sum = found.get(key) || { all: 0, differ: 0, share: 0 };
    sum.all++; if (!s.same) { sum.differ++; sum.share = Math.max(sum.share, s.share || 0); }
    found.set(key, sum);
  }
  if (found.size < 2) return null;
  const known = scope.treeOf(state.graph);
  return h('div', { class: 'runs-where' }, h('span', { class: 'small' }, 'Where:'), [...found].sort((a, b) => b[1].share - a[1].share || b[1].differ - a[1].differ).map(([at, sum]) => {
    const name = at === '' ? 'in no subsystem' : at === top ? `${top.split('/').pop()} itself` : at.split('/').pop(), text = [name, ` ${sum.differ} of ${sum.all}`, sum.differ ? h('i', { style: `width:${Math.max(2, Math.round(40 * Math.min(1, sum.share)))}px` }) : ''];
    const says = sum.differ ? `${sum.differ} of ${sum.all} signals differ, at most by ${sum.share > 9.99 ? '> 999' : +(100 * sum.share).toPrecision(3)} % of the range.` : 'All signals are the same.';
    return at && at !== top && mine(run) && scope.find(known, at) ? h('button', { class: `mini${sum.differ ? '' : ' same'}`, title: `${says} Click: look at it alone`, onclick: () => scope.choose(at) }, text) : h('span', { class: 'small', title: says }, text);
  }));
}

function compared(run) {
  const options = runs.filter((r) => r.id !== run.id && r.rows), other = find(against);
  const choice = h('select', { 'aria-label': 'Compare with', onchange: (e) => { against = e.target.value; safely(compare)(); } }, options.map((r) => h('option', { value: r.id, selected: r.id === against }, `${r.reference ? '★ ' : ''}${title(r)}${r.title === run.title ? '' : ` · ${r.title}`}`)));
  const head = [h('div', { class: 'runs-head' }, h('b', { style: `color:${COLORS[1]}` }, title(run)), options.length ? ['compared with ', choice] : ' is the only run; run again to compare', run.note && h('span', { class: 'small' }, run.note)), buttons(run)];
  if (run.error) head.push(h('div', { class: 'problem' }, run.error));
  if (!result || !other) return head;
  const path = mine(run) ? scope.chosen() : '', here = result.signals.filter((s) => inside(whereOf(s), run)), differ = here.filter((s) => !s.same), shown = all ? here : differ;
  const metrics = result.metrics.filter((m) => inside(m.where, run)), changed = result.project.filter((c) => inside(c.where, run)), elsewhere = result.project.length - changed.length;
  const nothing = !result.project.length && !result.files.length;
  return [...head,
    result.notes.length > 0 && h('div', { class: 'small' }, `Cannot be repeated exactly. ${result.notes.join('; ')}.`),
    path && h('div', {}, h('button', { class: 'mini', title: 'Only what is in this subsystem. Click: the whole machine', onclick: () => scope.choose('') }, `${path.split('/').join(' › ')} ✕`)),
    subsystems(run),
    h('div', {}, differ.length ? `${differ.length} of ${here.length} signals${path ? ' of this subsystem' : ''} differ.` : here.length ? `All signals${path ? ' of this subsystem' : ''} are the same.` : path && result.signals.length ? 'This subsystem has no signal that both runs have.' : 'The two have no signal in common.', nothing ? ' The project and its files are the same.' : ''),
    here.length > 0 && h('div', { class: 'runs-pair' }, shown.length > 0 && h('table', { class: 'runs-signals' }, h('tr', {}, ['Signal', 'Furthest apart', 'at', 'RMS', 'Parts at'].map((t, i) => h('th', { title: i === 4 ? 'The first time that the two are more than 1 % of the range apart' : i === 1 ? 'In the unit of the signal, and as a share of its range' : '' }, t))),
      shown.slice(0, 200).map((s) => h('tr', { class: s.name === signal ? 'chosen' : '', onclick: () => { signal = s.name; safely(() => plot())(); } }, h('td', {}, s.name),
        h('td', { class: 'num' }, s.max === null ? 'no common time' : s.same ? 'same' : `${formatValue(s.max, s.unit)} (${s.share > 9.99 ? '> 999' : (100 * s.share).toPrecision(3)} %)`), h('td', { class: 'num' }, s.same || s.at === null ? '' : formatValue(s.at, 's')),
        h('td', { class: 'num' }, s.same || s.rms === null ? '' : formatValue(s.rms, s.unit)), h('td', { class: 'num' }, s.first === null ? '' : formatValue(s.first, 's'))))), canvas()),
    differ.length < here.length && h('button', { class: 'mini', onclick: () => { all = !all; render(); } }, all ? 'Only what differs' : `Also the ${here.length - differ.length} that are the same`),
    metrics.length > 0 && [h('h4', {}, 'Metrics'), h('table', { class: 'runs-metrics' }, metrics.map((m) => h('tr', {}, h('td', {}, m.name), h('td', { class: 'num' }, say(m.a)), h('td', {}, '→'), h('td', { class: 'num' }, say(m.b)), h('td', { class: 'num' }, m.percent === null ? '' : Math.abs(m.percent) >= 1000 ? `${m.percent > 0 ? '>' : '<'} ${m.percent > 0 ? '+' : '−'}999 %` : `${m.percent > 0 ? '+' : ''}${+m.percent.toPrecision(3)} %`))))],
    list(path ? 'Changed in this subsystem, or for all' : 'Changed in the project', changed), elsewhere > 0 && h('div', { class: 'small' }, `${elsewhere} more change${elsewhere === 1 ? '' : 's'} in other subsystems.`), list('Changed files', result.files), list('Versions', result.versions), list('Settings', result.settings),
    (result.only_a.length > 0 || result.only_b.length > 0) && h('div', { class: 'small' }, `Only in ${title(other)}: ${result.only_a.join(', ') || 'none'}. Only in ${title(run)}: ${result.only_b.join(', ') || 'none'}.`)];
}

function canvas() {
  const c = h('canvas', { class: 'runs-plot', role: 'img', 'aria-label': `${signal} in both runs` });
  requestAnimationFrame(() => draw(c));
  return c;
}

function draw(c) {
  if (!c.isConnected || !curves) return;
  const dpr = window.devicePixelRatio || 1, w = c.clientWidth, height = c.clientHeight, g = c.getContext('2d');
  c.width = Math.round(w * dpr); c.height = Math.round(height * dpr); g.scale(dpr, dpr);
  g.fillStyle = '#0d1410'; g.fillRect(0, 0, w, height);
  const both = [curves.a, curves.b], values = both.flatMap((x) => x.v), times = both.flatMap((x) => x.t);
  if (!values.length) return;
  const least = (xs) => xs.reduce((m, x) => Math.min(m, x), Infinity), most = (xs) => xs.reduce((m, x) => Math.max(m, x), -Infinity);
  let lo = least(values), hi = most(values);
  const pad = hi - lo > 1e-12 ? (hi - lo) * 0.08 : Math.abs(hi) * 0.1 || 1, t0 = least(times), t1 = most(times);
  lo -= pad; hi += pad;
  const top = 18, bottom = height - 16, X = (t) => 6 + ((t - t0) / (t1 - t0 || 1)) * (w - 12), Y = (v) => bottom - ((v - lo) / (hi - lo)) * (bottom - top);
  g.strokeStyle = '#1f3a2a'; g.lineWidth = 1;
  for (let i = 1; i < 10; i++) { const x = Math.round((w * i) / 10) + 0.5; g.beginPath(); g.moveTo(x, top); g.lineTo(x, bottom); g.stroke(); }
  both.forEach(({ t, v }, k) => {
    g.strokeStyle = COLORS[k]; g.lineWidth = k ? 1.3 : 2.6; g.globalAlpha = k ? 1 : 0.65; g.beginPath();
    t.forEach((x, i) => { if (!i) g.moveTo(X(x), Y(v[i])); else { if (curves.steps) g.lineTo(X(x), Y(v[i - 1])); g.lineTo(X(x), Y(v[i])); } });
    g.stroke();
  });
  g.globalAlpha = 1; g.font = '11px ui-monospace, monospace';
  let x = 6;
  for (const [k, id] of [against, chosen].entries()) { const text = title(find(id)); g.fillStyle = COLORS[k]; g.fillText(text, x, 12); x += g.measureText(text).width + 16; }
  g.fillStyle = '#9fc0aa'; g.fillText(signal, x, 12);
  g.textAlign = 'right'; g.fillText(`${formatValue(lo + pad, curves.unit)} … ${formatValue(hi - pad, curves.unit)}`, w - 6, 12);
  g.fillText(formatValue(t1, 's'), w - 6, height - 4); g.textAlign = 'left'; g.fillText(formatValue(t0, 's'), 6, height - 4);
}

function render() {
  if (page.classList.contains('hidden')) return;
  const shown = every ? runs : runs.filter(mine), run = find(chosen), kept = [page.querySelector('.runs-list')?.scrollTop || 0, page.querySelector('.runs-compare')?.scrollTop || 0];
  page.replaceChildren(!place ? h('div', { class: 'empty' }, 'The run history is switched off (EMBEDDYN_RUNS_DIR=off).') : h('div', { class: 'runs' },
    h('div', { class: 'runs-list' }, h('label', { class: 'small', title: `Kept in ${place}: the last ${keep}, and all that have a name or a star` }, h('input', { type: 'checkbox', checked: every, onchange: (e) => { every = e.target.checked; render(); } }), ' runs of every project'),
      shown.length ? h('table', {}, shown.map(row)) : h('div', { class: 'empty' }, 'No run of this project yet. Every run is kept here by itself.')),
    h('div', { class: 'runs-compare' }, run ? compared(run) : h('div', { class: 'empty' }, 'Click a run to compare it with the reference (★), or with the run before it.'))));
  const [a, b] = [page.querySelector('.runs-list'), page.querySelector('.runs-compare')];
  if (a) [a.scrollTop, b.scrollTop] = kept;
}

/** The dock shows this page. */
export const open = safely(() => refresh(chosen || (runs.length ? '' : state.session?.session)));
on('run-kept', (id) => safely(() => refresh(id))());
on('run-ended', (id) => safely(() => refresh(id))());
on('graph-loaded', () => { chosen = against = ''; result = null; if (!page.classList.contains('hidden')) open(); });
on('scope', () => {
  if (page.classList.contains('hidden') || !result) return;
  const run = find(chosen), here = result.signals.filter((s) => inside(whereOf(s), run));
  if (here.length && !here.some((s) => s.name === signal)) { signal = here[0].name; safely(() => plot())(); }
  render();
});
window.addEventListener('resize', () => { const c = page.querySelector('.runs-plot'); if (c) draw(c); });
