// Analyses of the circuit as in LTspice: AC, DC, noise, transient, operating point; steps, tolerances, measurements;
// waveforms by expression with cursors, spectrum and frequency response. The work is done by importer/spice_lab.py. What is
// asked is kept with the circuit in board.analysis: {kind, cards: {kind: card}, directives, panes: {kind: [[expr]]}, spread}.
import { open as openMenu, onRightClick } from './contextmenu.js';
import { askText, pickPath } from './browse.js';
import { api, toast } from './store.js';

const $ = (id) => document.getElementById(id);
const KINDS = [['tran', 'Transient'], ['ac', 'AC response'], ['dc', 'DC sweep'], ['noise', 'Noise'], ['tf', 'DC transfer'], ['op', 'Operating point']];
const FIELDS = {
  tran: [['stop', 'Run for (s)', '10m'], ['start', 'Record from (s)', ''], ['step', 'Longest step (s)', ''], ['uic', 'Start from zero', false]],
  ac: [['points', 'Points per decade', '50'], ['from', 'From (Hz)', '1'], ['to', 'To (Hz)', '10meg'], ['source', 'Drive with 1 V at', '']],
  dc: [['source', 'Source', ''], ['from', 'From', '0'], ['to', 'To', '5'], ['step', 'Increment', '0.05']],
  noise: [['out', 'Output node', ''], ['source', 'Input source', ''], ['points', 'Points per decade', '20'], ['from', 'From (Hz)', '10'], ['to', 'To (Hz)', '100k']],
  tf: [['out', 'Output node', ''], ['source', 'Input source', '']], op: [],
};
const COLORS = ['#4cc2ff', '#ffb454', '#7ddf64', '#ff6b81', '#c792ea', '#f4e04d', '#5ee6c5', '#ff9ff3', '#a0aec0', '#ff7b39'];
const LEFT = 66, RIGHT = 66, TOP = 18, BOTTOM = 20;
let host = null, box = null, run = null, traces = {}, range = null, cursors = [null, null], fft = null, drag = null, waiting = 0, held = 0, asking = 0, timer = 0, hoverX = null, steps = null, size = 0.55, widened = false;
export let on = false;

const html = (tag, attrs = {}, ...children) => { const e = document.createElement(tag); for (const [k, v] of Object.entries(attrs)) if (k.startsWith('on')) e[k] = v; else if (k === 'value') e.value = v; else if (k === 'checked') e.checked = v; else if (v !== undefined && v !== null && v !== false) e.setAttribute(k, v); e.append(...children.flat().filter((c) => c !== null && c !== undefined && c !== '')); return e; };
const board = () => host.bb.board;
const set = () => { const a = board().analysis ??= fromNetlist(); a.kind ??= 'tran'; a.fields ??= {}; a.panes ??= {}; a.directives ??= ''; return a; };
/** The analysis a netlist (or an LTspice drawing) asks for itself fills the form at first. */
function fromNetlist() {
  const lines = (host.bb.original || '').split('\n').map((l) => l.trim()), of = (kind) => lines.findLast((l) => new RegExp(`^\\.${kind}\\b`, 'i').test(l))?.split(/\s;/)[0].split(/\s+/).slice(1), fields = {};
  let kind;
  const take = (name, make) => { const w = of(name); const made = w && make(w); if (made) { fields[name] = made; kind = name; } };
  if (of('op')) kind = 'op';
  take('tf', (w) => w.length === 2 && { out: w[0], source: w[1] });
  take('noise', (w) => w.length === 6 && w[2].toLowerCase() === 'dec' && { out: w[0], source: w[1], points: w[3], from: w[4], to: w[5] });
  take('dc', (w) => w.length === 4 && { source: w[0], from: w[1], to: w[2], step: w[3] });
  take('ac', (w) => w.length === 4 && w[0].toLowerCase() === 'dec' && { points: w[1], from: w[2], to: w[3] });
  take('tran', (w) => { const n = w.filter((v) => /^[\d.]/.test(v)); return n.length && { stop: n[1] || n[0], start: +n[2] === 0 ? '' : n[2] || '', step: n[3] && parseFloat(n[3]) ? n[3] : '', uic: w.some((v) => /^uic$/i.test(v)) }; });
  return kind ? { kind, fields } : {};
}
const kindOf = () => (fft ? 'fft' : run?.kind || set().kind);
const panes = () => { const all = set().panes, kind = kindOf(); all[kind] ??= [[]]; if (!all[kind].length) all[kind].push([]); return all[kind]; };
const every = () => [...new Set(panes().flat())];
const eng = (v, unit = '') => host.engineering(v, unit);
const color = (expr) => COLORS[Math.max(0, every().indexOf(expr)) % COLORS.length];

export function attach(helpers) { host = helpers; bind(); }
const sources = () => board().parts.filter((p) => ['V', 'I'].includes((p.ref || p.id)[0]?.toUpperCase())).map((p) => p.ref || p.id);
const values = (kind) => {
  const all = set().fields, out = { ...Object.fromEntries(FIELDS[kind].map(([k, , v]) => [k, v])), ...all[kind] };
  if ('out' in out && !out.out) out.out = all[kind === 'tf' ? 'noise' : 'tf']?.out || '';       // the output is the same one for both
  return out;
};
/** The source that most likely is the signal: one with an AC value, one that moves, one called so. */
function likely(kind) {
  const all = board().parts.filter((p) => sources().includes(p.ref || p.id)), name = (p) => (p ? p.ref || p.id : ''), says = (p, what) => what.test(String(p.value || ''));
  if (kind === 'ac' && all.some((p) => says(p, /\bac\b/i))) return '';
  return name(all.find((p) => says(p, /\bac\b/i)) || all.find((p) => says(p, /^(sin|sine|pulse|pwl)\b/i)) || all.find((p) => /^v(in|sig)/i.test(name(p))) || all[0]);
}
const outNode = (text) => { const t = text.trim(); return /^[vi]\(/i.test(t) ? t : `V(${t})`; };

/** The analysis card the form stands for. */
function card(kind) {
  const f = values(kind), need = (key, what) => { if (!String(f[key]).trim()) throw new Error(what); return String(f[key]).trim(); };
  if (kind === 'tran') return `.tran 0 ${need('stop', 'How long shall it run?')} ${f.start || 0} ${f.step || 0}${f.uic ? ' uic' : ''}`;
  if (kind === 'ac') return `.ac dec ${need('points', 'Points per decade?')} ${need('from', 'From which frequency?')} ${need('to', 'To which frequency?')}`;
  if (kind === 'dc') return `.dc ${need('source', 'Which source shall be swept?')} ${need('from', 'From?')} ${need('to', 'To?')} ${need('step', 'Which increment?')}`;
  if (kind === 'noise') return `.noise ${outNode(need('out', 'Noise at which node? Click a wire while the field has the focus, or type its name.'))} ${need('source', 'Which source is the input?')} dec ${f.points} ${f.from} ${f.to}`;
  if (kind === 'tf') return `.tf ${outNode(need('out', 'Which node is the output?'))} ${need('source', 'Which source is the input?')}`;
  return '.op';
}

/** For AC the source that drives gets AC 1, only for this run; the others none. */
function driven() {
  const a = set();
  if (a.kind !== 'ac' || !values('ac').source) return board();
  const copy = structuredClone(board());
  for (const part of copy.parts) {
    const ref = part.ref || part.id;
    if (!sources().includes(ref)) continue;
    const plain = String(part.value || '').replace(/\bac\s+\S+(\s+[-\d.]+(?![\w(]))?/i, '').trim();
    part.value = ref === values('ac').source ? `${plain || 'dc 0'} ac 1` : plain;
  }
  return copy;
}

export async function start() {
  if (!board() || waiting) return;
  if (!host.bb.path) return toast('Open or make a circuit first', true);
  const a = set();
  let analysis;
  try { analysis = card(a.kind); } catch (error) { return toast(error.message, true); }
  waiting = 1; steps = null; bar();
  timer = setInterval(async () => { try { const p = await api('spice/progress', {}); if (waiting && p.total > 1) $('wv-state').textContent = `${p.done} of ${p.total}…`; } catch { /* the run tells */ } }, 500);
  try {
    const s = a.spread?.on ? { ...a.spread } : null;
    const answer = await api('spice/run', { path: host.bb.path, root: host.root(), board: driven(), values: host.values(), analysis, directives: a.directives, spread: s });
    const same = run && run.kind === answer.kind;
    run = answer;
    if (!same) { range = null; cursors = [null, null]; }
    fft = null;
    if (!['op', 'tf'].includes(run.kind) && !every().length) { const first = run.kind === 'noise' ? 'V(onoise)' : suggestion(); if (first) panes()[0].push(first); }
    waiting = 0;
    await fetchTraces();
  } catch (error) { waiting = 0; run = run || null; toast(error.message.split('\n').slice(-4).join('\n'), true); $('wv-error').textContent = error.message; $('wv-error').style.display = ''; bar(); return; }
  finally { clearInterval(timer); }
  $('wv-error').style.display = 'none';
  bar(); render();
}

/** A first curve to look at: the net somebody named, else the last one. */
function suggestion() {
  const named = run.nodes.filter((n) => !/^(n\d+|nc_.*)$/i.test(n)), nice = named.find((n) => /^(v?out|output|aus|ki)$/i.test(n)) || named.find((n) => /out/i.test(n)) || named.at(-1) || run.nodes.at(-1);
  return nice ? `V(${nice})` : null;
}

async function fetchTraces() {
  if (!run || ['op', 'tf'].includes(run.kind)) return;
  const mine = ++asking, wanted = every();
  if (!wanted.length) { traces = {}; draw(); return; }
  try {
    const answer = await api('spice/traces', { run: run.run, expressions: wanted, pixels: Math.round($('wv-plots').clientWidth) || 900, from: range?.[0], to: range?.[1], fft, ...(steps ? { steps } : {}) });
    if (mine !== asking) return;
    traces = answer.traces; held = answer.shown < answer.steps ? answer.shown : 0;
    draw();
  } catch (error) { if (mine === asking) toast(error.message, true); }
}

// -- putting curves on the screen -------------------------------------------------------------------------------------------
export function add(expr, { alone = false, pane = 0 } = {}) {
  if (!board()) return;
  if (run && ['op', 'tf'].includes(run.kind)) return toast('Run a transient, AC, DC or noise analysis to see curves');
  if (run?.kind === 'noise' && !/onoise|inoise/i.test(expr)) { const ref = /^[ip]\w?\(([^:)]+)/i.exec(expr)?.[1]; expr = ref ? `V(${ref})` : 'V(onoise)'; }
  const list = panes();
  if (alone) list.push([expr]);
  else if (!list.flat().includes(expr)) { const at = list[pane] ? pane : 0; list[at].push(expr); }
  else return;
  host.dirty(); render(); fetchTraces();
}
function drop(expr, pane) { const list = panes(); list[pane] = list[pane].filter((e) => e !== expr); if (list.length > 1 && !list[pane].length) list.splice(pane, 1); host.dirty(); render(); fetchTraces(); }

/** The circuit view tells which net or part was clicked; true when it was taken as a probe. */
export function probe(hit, event) {
  if (!on) return false;
  const active = document.activeElement;
  if (hit.net && active?.dataset?.wv === 'out') { active.value = hit.net === '0' ? '0' : hit.net; active.dispatchEvent(new Event('change')); return true; }
  if (!run || !(event.ctrlKey || event.metaKey || event.altKey)) return false;
  if (hit.net) add(`V(${hit.net})`, { alone: event.shiftKey });
  else if (hit.part) add(event.altKey ? `P(${hit.part.ref || hit.part.id})` : `I(${hit.part.ref || hit.part.id})`, { alone: event.shiftKey });
  return true;
}
/** Entries for the circuit's right-click menu. */
export function menuItems(net, part) {
  if (!on || !run || ['op', 'tf'].includes(run.kind)) return [];
  const ref = part && (part.ref || part.id), known = ref && run.parts.find((p) => p.ref.toLowerCase() === ref.toLowerCase());
  if (net) return [{ label: `Plot V(${net})`, keys: 'Ctrl+click', work: () => add(`V(${net})`) }, { label: `Plot V(${net}) in a pane of its own`, work: () => add(`V(${net})`, { alone: true }) }, null];
  if (!known) return [];
  return [...(known.pins.length > 2 ? known.pins.map((pin) => ({ label: `Plot the current into ${pin}`, work: () => add(`Ix(${known.ref}:${pin})`) })) : [{ label: `Plot I(${known.ref})`, keys: 'Ctrl+click', work: () => add(`I(${known.ref})`) }]),
    { label: `Plot its power P(${known.ref})`, keys: 'Alt+click', work: () => add(`P(${known.ref})`) }, null];
}

// -- the panel ------------------------------------------------------------------------------------------------------------------
export function show(value = !on) {
  on = value && !!board();
  $('breadboard-wrap').classList.toggle('waves', on);
  $('bb-analyze').classList.toggle('active', on);
  box.style.height = on ? `${Math.round(size * 100)}%` : '';
  // curves need room: the panels at the sides give way as long as the analyses are open
  const wide = document.body.classList.contains('wide');
  if (on && !wide) { widened = true; $('sch-wide').click(); } else if (!on && widened) { widened = false; if (wide) $('sch-wide').click(); }
  if (on) render();
  host.resized();
}
/** Another circuit was opened: its runs are not this one's. */
export function reset() { run = null; traces = {}; range = null; fft = null; steps = null; cursors = [null, null]; if (on) render(); }

function bar() {
  if (!on || !board()) return;
  const go = $('wv-run');
  go.textContent = waiting ? '■ Stop' : '▶ Run'; go.classList.toggle('active', !!waiting);
  const bad = run ? Object.keys(run.errors).length : 0;
  $('wv-state').textContent = waiting ? 'Running…' : !run ? '' : `${run.analysis.split(' ')[0]} · ${run.steps.length > 1 ? `${run.steps.length} steps · ` : ''}${run.points} points · ${run.seconds.toFixed(1)} s${bad ? ` · ${bad} without a solution` : ''}${held ? ` · ${held} curves shown` : ''}`;
  $('wv-state').classList.toggle('bad', !!bad); $('wv-state').title = run ? Object.values(run.errors).slice(0, 3).join('\n') : '';
}

function render() {
  if (!on || !board()) return;
  const a = set(), f = values(a.kind);
  $('wv-kinds').replaceChildren(...KINDS.map(([kind, name]) => html('button', { class: a.kind === kind ? 'active' : '', onclick: () => { a.kind = kind; host.dirty(); render(); } }, name)));
  const keep = (key) => (e) => { const v = e.target.type === 'checkbox' ? e.target.checked : e.target.value.trim(); (a.fields[a.kind] ??= {})[key] = v; host.dirty(); };
  const field = ([key, label]) => {
    if (key === 'source') {
if (!f.source) { f.source = likely(a.kind); if (f.source) (a.fields[a.kind] ??= {}).source = f.source; }
      const list = html('select', { 'data-wv': key, onchange: keep(key) }, a.kind === 'ac' ? html('option', { value: '' }, 'as its value says') : '', sources().map((r) => html('option', { value: r }, r)));
      list.value = f.source; return html('label', {}, label, list);
    }
    if (key === 'uic') return html('label', { title: 'Capacitors and coils start empty instead of at rest (uic)' }, html('input', { type: 'checkbox', 'data-wv': key, checked: !!f[key], onchange: keep(key) }), label);
    return html('label', {}, label, html('input', { 'data-wv': key, size: 7, value: f[key] ?? '', placeholder: key === 'start' ? '0' : key === 'step' ? 'auto' : '', onchange: keep(key), onkeydown: (e) => { if (e.key === 'Enter') { keep(key)(e); start(); } } }));
  };
  $('wv-fields').replaceChildren(...FIELDS[a.kind].map(field));
  const s = a.spread ??= { on: false, runs: 100, percent: { R: 1, C: 10, L: 10 } }, tol = (key) => html('label', {}, `${key} ±%`, html('input', { size: 3, value: s.percent[key] ?? '', 'data-wv': `tol-${key}`, onchange: (e) => { s.percent[key] = e.target.value.trim(); host.dirty(); } }));
  const how = html('select', { 'data-wv': 'spread', title: 'What the values do within their tolerance', onchange: (e) => { Object.assign(s, { worst: e.target.value === 'worst', normal: e.target.value === 'normal' }); host.dirty(); render(); } }, [['flat', 'random, all alike'], ['normal', 'random, bell curve (3σ)'], ['worst', 'every worst case']].map(([v, t]) => html('option', { value: v }, t)));
  how.value = s.worst ? 'worst' : s.normal ? 'normal' : 'flat';
  $('wv-spread').replaceChildren(html('label', { title: 'Runs the circuit many times with part values within their tolerances' }, html('input', { type: 'checkbox', 'data-wv': 'spread-on', checked: s.on, onchange: (e) => { s.on = e.target.checked; host.dirty(); render(); } }), 'Tolerances'), ...(s.on ? [tol('R'), tol('C'), tol('L'), how, s.worst ? '' : html('label', {}, 'runs', html('input', { size: 4, value: s.runs, 'data-wv': 'runs', onchange: (e) => { s.runs = Math.max(1, +e.target.value || 100); host.dirty(); } }))] : []));
  $('wv-spread').querySelectorAll(':scope > :not(label):not(select)').forEach((e) => e.remove());
  const text = $('wv-directives'); if (document.activeElement !== text) text.value = a.directives;
  bar(); results(); buildPlots(); draw();
}

/** Tables: operating point, transfer, measurements, harmonics, noise shares, notes. */
function results() {
  const out = [], table = (head, rows) => html('table', {}, html('tr', {}, head.map((h) => html('th', {}, h))), rows.slice(0, 400).map((r) => html('tr', {}, r.map((c) => html('td', {}, c ?? '—')))));
  if (run) {
    for (const note of run.notes) out.push(html('div', { class: 'note' }, note));
    if (run.op) {
      out.push(html('h4', {}, 'Voltages'), table(['Net', 'V'], Object.entries(run.op.nodes).filter(([n]) => !n.startsWith('nc_')).map(([n, v]) => [n, eng(v, 'V')])));
      out.push(html('h4', {}, 'Currents and power'), table(['Part', 'Current', 'Power'], Object.entries(run.op.parts).map(([ref, p]) => { const pins = Object.entries(p.currents); return [ref, pins.length > 2 ? pins.map(([k, i]) => `${k} ${eng(i, 'A')}`).join(', ') : eng(pins[0]?.[1], 'A'), eng(p.power, 'W')]; })));
    }
    if (run.kind === 'tf') out.push(html('h4', {}, 'DC transfer'), table(['', ...run.values.map((_, i) => (run.values.length > 1 ? stepName(i) : ''))], [['Gain', 'transfer_function', ''], ['Input resistance', 'input_impedance', 'Ω'], ['Output resistance', 'output_impedance', 'Ω']].map(([label, key, unit]) => [label, ...run.values.map((v) => { const k = v && Object.keys(v).find((n) => n.includes(key)); return k ? eng(v[k], unit) : '—'; })])));
    if (run.measures.length && run.steps.length > 2 && 'run' in run.steps[0]) out.push(table(['', 'Lowest', 'Mean', 'Highest', 'σ'], run.measures.map((m) => { const v = m.values.filter((x) => x !== null), mean = v.reduce((x, y) => x + y, 0) / v.length; return [m.name, ...(v.length ? [Math.min(...v), mean, Math.max(...v), Math.sqrt(v.reduce((x, y) => x + (y - mean) ** 2, 0) / Math.max(1, v.length - 1))].map(number) : ['—', '—', '—', '—'])]; })));
    if (run.measures.length) out.push(html('h4', {}, 'Measurements'), table(run.steps.length > 1 ? ['Step', ...run.measures.map((m) => m.name)] : ['Name', 'Value'], run.steps.length > 1 ? run.steps.map((_, i) => [stepName(i), ...run.measures.map((m) => number(m.values[i]))]) : run.measures.map((m) => [html('span', { title: m.text }, m.name), m.values[0] === null ? `— ${m.error || ''}` : number(m.values[0])])));
    for (const h of run.harmonics.slice(0, 20)) out.push(html('h4', {}, `${h.expression} at ${eng(h.frequency, 'Hz')}${run.steps.length > 1 ? `, ${stepName(h.step)}` : ''}: distortion ${h.thd === null ? '—' : `${(h.thd * 100).toPrecision(4)} %`}`), table(['Harmonic', 'Amplitude', 'of the first'], h.amplitudes.map((v, k) => [String(k + 1), eng(v), h.amplitudes[0] ? `${((v / h.amplitudes[0]) * 100).toPrecision(3)} %` : '—'])));
    const noise = run.noise?.find(Boolean);
    if (noise) out.push(html('h4', {}, `Noise over the band: ${eng(noise.onoise, 'V')} rms at the output, ${eng(noise.inoise, /^i/i.test(values('noise').source) ? 'A' : 'V')} at the input`), table(['Part', 'rms at the output'], noise.parts.slice(0, 30).map(([ref, v]) => [html('a', { href: '#', onclick: (e) => { e.preventDefault(); add(`V(${ref})`); } }, ref), eng(v, 'V')])));
    if (kindOf() === 'ac') for (const expr of every()) {
      const g = traces[expr]?.figures; if (!g) continue;
      const rows = [['Highest', `${(20 * Math.log10(g.peak)).toFixed(2)} dB at ${eng(g.peak_at, 'Hz')}`], g.low_3db && ['−3 dB, lower', eng(g.low_3db, 'Hz')], g.high_3db && ['−3 dB, upper', eng(g.high_3db, 'Hz')], g.unity && ['0 dB at', eng(g.unity, 'Hz')], g.unity && ['Phase there', `${g.phase_at_unity.toFixed(1)}°`]].filter(Boolean);
      out.push(html('h4', {}, `${expr}${run.steps.length > 1 ? `, ${stepName(0)}` : ''}`), table(['', ''], rows));
    }
  }
  const side = $('wv-results'); side.replaceChildren(...out); side.style.display = out.length ? '' : 'none';
}
const number = (v) => (v === null || v === undefined ? '—' : v === 0 ? '0' : eng(v));
const stepName = (i) => { const s = run.steps[i] || {}; const t = Object.entries(s).map(([k, v]) => (k === 'run' ? (v === 0 ? 'nominal' : `run ${v}`) : `${k}=${eng(v)}`)).join(', '); return t || `step ${i + 1}`; };

function buildPlots() {
  const area = $('wv-plots');
  if (!run || ['op', 'tf'].includes(run.kind)) {
    area.replaceChildren(html('div', { class: 'wv-empty' }, !run ? 'Choose an analysis and run it. Then Ctrl+click a wire for its voltage, a part for its current, Alt+click a part for its power; or type an expression below.' : run.kind === 'op' ? 'The resting voltages and currents are in the table.' : 'Gain and resistances are in the table.'));
    return;
  }
  area.replaceChildren(...panes().map((list, pane) => {
    const names = html('div', { class: 'wv-names' }, list.map((expr) => html('span', { class: 'wv-name', style: `color:${color(expr)}`, title: traces[expr]?.error || 'Click for its menu', onclick: (e) => traceMenu(e, expr, pane) }, traces[expr]?.error ? `⚠ ${expr}` : expr)),
      html('input', { class: 'wv-expr', 'data-wv': `expr-${pane}`, list: 'wv-known', placeholder: '+ V(out), I(R1), V(a)-V(b), db(…)', onkeydown: (e) => { if (e.key === 'Enter' && e.target.value.trim()) { add(e.target.value.trim(), { pane }); $('wv-plots').querySelector(`[data-wv="expr-${pane}"]`)?.focus(); } } }));
    const canvas = html('canvas', { tabindex: 0 });
    canvas.dataset.pane = pane;
    onRightClick(canvas, (e) => plotMenu(e, pane));
    return html('div', { class: 'wv-pane' }, names, canvas);
  }));
  const known = $('wv-known'); known.replaceChildren(...[...run.nodes.filter((n) => !n.startsWith('nc_')).map((n) => `V(${n})`), ...run.parts.flatMap((p) => (p.pins.length > 2 ? p.pins.map((pin) => `Ix(${p.ref}:${pin})`) : [`I(${p.ref})`]).concat(`P(${p.ref})`))].map((v) => html('option', { value: v })));
}

const isLog = () => ['ac', 'noise', 'fft'].includes(kindOf());
function fullRange() {
  let low = Infinity, high = -Infinity;
  for (const t of Object.values(traces)) for (const c of t.curves || []) {
    const from = isLog() ? c.x.find((x) => x > 0) : c.x[0];                  // zero has no place on a logarithmic axis
    if (from !== undefined) { low = Math.min(low, from); high = Math.max(high, c.x.at(-1)); }
  }
  return low < high ? [low, high] : null;
}
const shownRange = () => { const shown = range || fullRange(); return shown && (!isLog() || shown[0] > 0) ? shown : isLog() ? [1, 10] : [0, 1]; };
const toX = (x, w) => { const [a, b] = shownRange(), f = isLog() ? Math.log(x / a) / Math.log(b / a) : (x - a) / (b - a); return LEFT + f * (w - LEFT - RIGHT); };
const fromX = (px, w) => { const [a, b] = shownRange(), f = (px - LEFT) / (w - LEFT - RIGHT); return isLog() ? a * (b / a) ** f : a + f * (b - a); };
const niceStep = (span, count) => { const raw = span / count, power = 10 ** Math.floor(Math.log10(raw)); return [1, 2, 5, 10].map((m) => m * power).find((s) => s >= raw * 0.999); };
/** An axis label with as many digits as the grid's step needs, all of one axis with the same prefix. */
function mark(v, step, most, unit) {
  const names = { '-15': 'f', '-12': 'p', '-9': 'n', '-6': 'µ', '-3': 'm', 0: '', 3: 'k', 6: 'M', 9: 'G' }, e = most > 0 ? Math.max(-15, Math.min(9, Math.floor(Math.log10(most) / 3 + 1e-9) * 3)) : 0;
  return `${(v / 10 ** e).toFixed(Math.max(0, Math.min(8, -Math.floor(Math.log10(step / 10 ** e) + 1e-9))))} ${names[e]}${unit}`.trim();
}
const inDb = (t) => (kindOf() === 'ac' && t.curves?.[0]?.phase) || kindOf() === 'fft';
const level = (v) => (v > 0 ? 20 * Math.log10(v) : null);

function draw() {
  if (!on || !run) return;
  for (const canvas of $('wv-plots').querySelectorAll('canvas')) drawPane(canvas, panes()[+canvas.dataset.pane] || []);
  for (const name of $('wv-plots').querySelectorAll('.wv-name')) { const bad = traces[name.textContent.replace(/^⚠ /, '')]?.error; if (bad) { name.title = bad; if (!name.textContent.startsWith('⚠')) name.textContent = `⚠ ${name.textContent}`; } }
  // several steps of one curve have a colour each: say which is which
  for (const names of $('wv-plots').querySelectorAll('.wv-names')) {
    names.querySelectorAll('.wv-step').forEach((e) => e.remove());
    const list = panes()[+names.parentElement.querySelector('canvas').dataset.pane] || [], curves = list.length === 1 && traces[list[0]]?.curves;
    if (curves && curves.length > 1 && curves.length <= COLORS.length) names.append(...curves.map((curve, k) => html('span', { class: 'wv-step', style: `color:${COLORS[k]}` }, `— ${stepName(curve.step)}`)));
  }
  readout();
}

function drawPane(canvas, list) {
  const ratio = window.devicePixelRatio || 1, w = canvas.clientWidth, h = canvas.clientHeight;
  if (!w || !h) return;
  canvas.width = w * ratio; canvas.height = h * ratio;
  const c = canvas.getContext('2d'); c.scale(ratio, ratio);
  c.fillStyle = '#0c0e11'; c.fillRect(0, 0, w, h);
  c.font = '10px system-ui, sans-serif';
  const [a, b] = shownRange(), good = list.filter((e) => traces[e]?.curves?.length), db = good.some((e) => inDb(traces[e]));
  // axis on the left: what most curves have; volts and amperes in one pane get an axis each
  const units = [...new Set(good.map((e) => (db ? 'dB' : traces[e].unit)))], scale = {};
  for (const unit of units.slice(0, 2)) {
    let low = Infinity, high = -Infinity;
    for (const expr of good) if ((db ? 'dB' : traces[expr].unit) === unit) for (const curve of traces[expr].curves) curve.x.forEach((x, i) => { if (x < a * (1 - 1e-12) || x > b * (1 + 1e-12)) return; const v = db ? level(curve.y[i]) : curve.y[i]; if (v !== null && Number.isFinite(v)) { low = Math.min(low, v); high = Math.max(high, v); } });
    if (low > high) { low = 0; high = 1; }
    if (kindOf() === 'fft') low = Math.max(low, high - 140);
    const least = Math.max(Math.abs(low), Math.abs(high)) * 1e-5;      // under the solver's accuracy: a constant, drawn as one
    if (!db && high > low && high - low < least) { const middle = (low + high) / 2; low = middle - least * 50; high = middle + least * 50; }
    const pad = (high - low) * 0.06 || Math.abs(high) * 0.1 || 1; scale[unit] = [low - pad, high + pad];
  }
  for (const unit of units.slice(2)) scale[unit] = scale[units[1]];
  const yOf = (v, unit) => { const [low, high] = scale[unit]; return h - BOTTOM - ((v - low) / (high - low)) * (h - TOP - BOTTOM); };
  c.strokeStyle = '#232930'; c.fillStyle = '#8b949e'; c.lineWidth = 1; c.textAlign = 'center';
  const vertical = (x, bright, text) => { const px = Math.round(toX(x, w)) + 0.5; if (px < LEFT - 1 || px > w - RIGHT + 1) return; c.strokeStyle = bright ? '#2c343d' : '#1a1f25'; c.beginPath(); c.moveTo(px, TOP); c.lineTo(px, h - BOTTOM); c.stroke(); if (text) c.fillText(text, px, h - 6); };
  const axisUnit = { time: 's', frequency: 'Hz' }[run.axis] && kindOf() !== 'fft' ? { time: 's', frequency: 'Hz' }[run.axis] : kindOf() === 'fft' ? 'Hz' : '';
  if (isLog()) { const first = Math.floor(Math.log10(a)), last = Math.ceil(Math.log10(b)), wide = last - first <= 1; for (let e = first; e <= last; e++) for (let m = 1; m < 10; m++) vertical(m * 10 ** e, m === 1, m === 1 || (wide && [2, 5].includes(m)) ? eng(m * 10 ** e, axisUnit) : ''); }
  else { const s = niceStep(b - a, Math.max(2, (w - LEFT - RIGHT) / 90)); for (let x = Math.ceil(a / s - 1e-9) * s; x <= b + s * 1e-6; x += s) vertical(Math.abs(x) < s * 1e-6 ? 0 : x, true, mark(Math.abs(x) < s * 1e-6 ? 0 : x, s, Math.max(Math.abs(a), Math.abs(b)), axisUnit)); }
  units.slice(0, 2).forEach((unit, side) => {
    const [low, high] = scale[unit], s = niceStep(high - low, Math.max(2, (h - TOP - BOTTOM) / 32)); c.textAlign = side ? 'left' : 'right';
    for (let v = Math.ceil(low / s) * s; v <= high; v += s) { const y = Math.round(yOf(v, unit)) + 0.5, value = Math.abs(v) < s * 1e-6 ? 0 : v; if (!side) { c.strokeStyle = value === 0 ? '#3a444f' : '#20262d'; c.beginPath(); c.moveTo(LEFT, y); c.lineTo(w - RIGHT, y); c.stroke(); } c.fillStyle = '#8b949e'; c.fillText(unit === 'dB' ? `${+value.toFixed(3)} dB` : mark(value, s, Math.max(Math.abs(low), Math.abs(high)), unit), side ? w - RIGHT + 4 : LEFT - 4, y + 3); }
  });
  const phases = db ? good.filter((e) => traces[e].curves[0].phase) : [];
  let turn = null;
  if (phases.length) {
    let low = Infinity, high = -Infinity; for (const e of phases) for (const k of traces[e].curves) k.px.forEach((x, i) => { if (x >= a && x <= b) { low = Math.min(low, k.phase[i]); high = Math.max(high, k.phase[i]); } });
    low = Math.floor(low / 45 - 0.01) * 45; high = Math.ceil(high / 45 + 0.01) * 45; turn = (p) => h - BOTTOM - ((p - low) / (high - low)) * (h - TOP - BOTTOM);
    const s = [45, 90, 180, 360].find((d) => (high - low) / d <= Math.max(3, h / 40)) || 720; c.textAlign = 'left'; c.fillStyle = '#6e7781';
    for (let p = Math.ceil(low / s) * s; p <= high; p += s) c.fillText(`${p}°`, w - RIGHT + 4, turn(p) + 3);
  }
  c.save(); c.beginPath(); c.rect(LEFT, TOP - 4, w - LEFT - RIGHT, h - TOP - BOTTOM + 8); c.clip(); c.lineJoin = 'round';
  const line = (xs, ys, dash = []) => { c.setLineDash(dash); c.beginPath(); let pen = false; for (let i = 0; i < xs.length; i++) { const y = ys(i); if (y === null) { pen = false; continue; } const x = toX(xs[i], w); if (pen) c.lineTo(x, y); else c.moveTo(x, y); pen = true; } c.stroke(); };
  for (const expr of good) {
    const t = traces[expr], unit = db ? 'dB' : t.unit, many = t.curves.length;
    for (const [k, curve] of t.curves.entries()) {
      c.strokeStyle = many > 1 && good.length === 1 && many <= COLORS.length ? COLORS[k] : color(expr); c.lineWidth = curve.step === 0 && many > 8 ? 2 : 1.4; c.globalAlpha = many > 8 && curve.step ? 0.35 : 1;
      line(curve.x, (i) => { const v = db ? level(curve.y[i]) : curve.y[i]; return v === null || !Number.isFinite(v) ? null : yOf(v, unit); });
      if (turn && curve.phase) { c.globalAlpha *= 0.6; c.lineWidth = 1; line(curve.px, (i) => (curve.phase[i] === null ? null : turn(curve.phase[i])), [4, 4]); }
    }
  }
  c.setLineDash([]); c.globalAlpha = 1;
  cursors.forEach((x, k) => { if (x === null) return; const px = toX(x, w); c.strokeStyle = k ? '#ffd166' : '#e6edf3'; c.beginPath(); c.moveTo(px, TOP - 4); c.lineTo(px, h - BOTTOM); c.stroke(); c.fillStyle = c.strokeStyle; c.textAlign = 'left'; c.fillText(String(k + 1), px + 3, TOP + 6); });
  if (hoverX !== null && !drag) { const px = toX(hoverX, w); c.strokeStyle = '#ffffff30'; c.beginPath(); c.moveTo(px, TOP); c.lineTo(px, h - BOTTOM); c.stroke(); }
  if (drag?.kind === 'zoom') { c.fillStyle = '#4cc2ff30'; c.fillRect(Math.min(drag.from, drag.to), TOP, Math.abs(drag.to - drag.from), h - TOP - BOTTOM); }
  c.restore();
}

/** A curve's value at x, straight between its points. */
function valueAt(curve, x, key = 'y') {
  const xs = key === 'phase' ? curve.px : curve.x, ys = curve[key];
  let low = 0, high = xs.length - 1;
  if (high < 0 || x < xs[0] || x > xs[high]) return null;
  while (high - low > 1) { const m = (low + high) >> 1; if (xs[m] <= x) low = m; else high = m; }
  if (ys[low] === null || ys[high] === null) return null;
  return xs[high] === xs[low] ? ys[low] : ys[low] + ((ys[high] - ys[low]) * (x - xs[low])) / (xs[high] - xs[low]);
}

function readout() {
  const show = $('wv-cursor'), unit = run.axis === 'time' && !fft ? 's' : isLog() ? 'Hz' : '';
  const places = cursors[0] !== null ? cursors.filter((x) => x !== null) : hoverX !== null ? [hoverX] : [];
  if (!places.length) { show.replaceChildren(html('span', { class: 'note' }, 'Drag over a curve to look closer, double-click for all. Click sets cursor 1, Shift+click cursor 2.')); return; }
  const text = (t, x) => { const c = t.curves[0], v = valueAt(c, x); if (v === null) return '—'; if (inDb(t)) { const p = c.phase ? valueAt(c, x, 'phase') : null; return `${level(v)?.toFixed(2) ?? '—'} dB${p === null ? '' : ` ${p.toFixed(1)}°`}`; } return eng(v, t.unit); };
  const two = places.length === 2, d = two ? places[1] - places[0] : 0;
  show.replaceChildren(html('span', {}, places.map((x) => eng(x, unit)).join('  |  ') + (two ? `  Δ ${eng(d, unit)}${unit === 's' && d ? ` = ${eng(1 / Math.abs(d), 'Hz')}` : ''}` : '')), ...every().filter((e) => traces[e]?.curves?.length).map((e) => {
    const t = traces[e], both = places.map((x) => text(t, x)), v = two && !inDb(t) ? places.map((x) => valueAt(t.curves[0], x)) : null, l = two && inDb(t) ? places.map((x) => level(valueAt(t.curves[0], x))) : null;
    return html('span', { style: `color:${color(e)}` }, `${e}: ${both.join('  |  ')}${v && v.every((n) => n !== null) ? `  Δ ${eng(v[1] - v[0], t.unit)}` : l && l.every((n) => n !== null) ? `  Δ ${(l[1] - l[0]).toFixed(2)} dB` : ''}`);
  }));
}

// -- menus -------------------------------------------------------------------------------------------------------------------------
function traceMenu(e, expr, pane) {
  const more = (text) => () => add(text, { pane });
  openMenu(e.clientX, e.clientY, [expr, { label: 'Change…', work: async () => { const text = await askText({ title: 'Change the curve', label: 'Expression', value: expr }); if (!text?.trim() || text === expr) return; panes()[pane] = panes()[pane].map((x) => (x === expr ? text.trim() : x)); host.dirty(); render(); fetchTraces(); } },
    { label: 'Into a pane of its own', work: () => { drop(expr, pane); add(expr, { alone: true }); } }, null,
    ...(run.kind === 'tran' ? [{ label: 'Spectrum (FFT)', work: () => spectrum(expr) }, { label: 'Its average', work: more(`avg(${expr})`) }, { label: 'Its effective value (RMS)', work: more(`rms(${expr})`) }, { label: 'Its slope d/dt', work: more(`d(${expr})`) }, null] : run.kind === 'ac' ? [{ label: 'Its phase only', work: more(`ph(${expr})`) }, { label: 'Its size, not in dB', work: more(`mag(${expr})`) }, null] : []),
    { label: 'Remove', danger: true, work: () => drop(expr, pane) }], e.target);
}
function plotMenu(e, pane) {
  const x = fromX(e.offsetX, e.target.clientWidth);
  openMenu(e.clientX, e.clientY, ['Waveforms', { label: 'Show everything', keys: 'F', off: !range, work: () => zoom(null) }, { label: 'Cursor 1 here', keys: 'click', work: () => { cursors[0] = x; draw(); } }, { label: 'Cursor 2 here', keys: 'Shift+click', work: () => { cursors[1] = x; cursors[0] ??= x; draw(); } }, { label: 'No cursors', off: cursors[0] === null, work: () => { cursors = [null, null]; draw(); } }, null,
    { label: 'New pane below', work: () => { panes().splice(pane + 1, 0, []); render(); } }, { label: 'Remove this pane', off: panes().length < 2, work: () => { panes().splice(pane, 1); host.dirty(); render(); fetchTraces(); } }, null,
    ...(run.steps.length > 1 ? [{ label: steps ? 'Show every step' : 'Only the first step', work: () => { steps = steps ? null : [0]; fetchTraces(); } }] : []),
    ...(fft ? [{ label: 'Back to the waveforms', work: () => { fft = null; range = null; traces = {}; cursors = [null, null]; render(); fetchTraces(); } }] : run.kind === 'tran' ? [{ label: 'Spectrum of the part shown (FFT)', off: !every().length, work: () => spectrum() }] : []),
    { label: 'Save as CSV', off: !every().length, work: csv }, { label: 'Save as picture', work: () => picture(e.target) }], e.target);
}
function spectrum(expr = null) {
  const wanted = expr ? [expr] : every(), shown = range;
  fft = { window: 'hann', ...(shown ? { from: shown[0], to: shown[1] } : {}) };
  range = null; cursors = [null, null];
  set().panes.fft = [wanted.filter((e) => !traces[e]?.error)];
  traces = {};                                                                // the curves over time are not a spectrum
  render(); fetchTraces();
}
function save(name, data) { const link = html('a', { download: name, href: typeof data === 'string' && data.startsWith('data:') ? data : URL.createObjectURL(new Blob([data], { type: 'text/csv' })) }); link.click(); }
const stem = () => (host.bb.path || 'circuit').split(/[\\/]/).pop().replace(/\.\w+$/, '');
async function csv() {
  if (fft) { const rows = [['frequency', ...every()].join(',')], first = traces[every()[0]]; first.curves[0].x.forEach((x, i) => rows.push([x, ...every().map((e) => traces[e].curves[0].y[i])].join(','))); return save(`${stem()}-spectrum.csv`, rows.join('\n')); }
  try { const { text } = await api('spice/csv', { run: run.run, expressions: every().filter((e) => !traces[e]?.error) }); save(`${stem()}-${run.kind}.csv`, text); } catch (error) { toast(error.message, true); }
}
const picture = (canvas) => save(`${stem()}-${kindOf()}.png`, canvas.toDataURL('image/png'));

function zoom(to) { range = to; draw(); clearTimeout(zoom.later); zoom.later = setTimeout(fetchTraces, 120); }

export async function importDrawing(given = null) {
  const path = typeof given === 'string' ? given : await pickPath({ mode: 'file', start: host.root() || '', ext: '.asc', title: 'Open an LTspice drawing' });
  if (!path) return;
  const target = await pickPath({ mode: 'save', start: path.replace(/[\\/][^\\/]*$/, ''), name: path.split(/[\\/]/).pop().replace(/\.asc$/i, '.cir'), ext: '.cir', title: 'Keep the circuit as' });
  if (!target) return;
  try { const made = await api('spice/import', { path, target, root: host.root() }); await host.open(made.path); toast(`${made.parts} parts read${made.notes.length ? `; look at: ${made.notes.slice(0, 5).join('; ')}` : ''}`, made.notes.some((n) => n.includes('missing'))); } catch (error) { toast(error.message, true); }
}

function bind() {
  box = $('waves');
  if (!box) return;
  $('bb-analyze').onclick = () => { if (!board()) return toast('Open a circuit first: in the list on the left, “Open a netlist or an LTspice drawing…” or “New empty board…”', true); host.sheet(); show(); };
  $('wv-run').onclick = () => (waiting ? api('spice/stop', {}) : start());
  $('wv-import').onclick = () => importDrawing();
  $('wv-close').onclick = () => show(false);
  $('wv-directives').onchange = (e) => { set().directives = e.target.value; host.dirty(); };
  $('wv-directives').onkeydown = (e) => { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) { set().directives = e.target.value; start(); } };
  const plots = $('wv-plots'), at = (e) => { const c = e.target.closest?.('canvas'); return c && { canvas: c, x: e.clientX - c.getBoundingClientRect().left }; };
  plots.addEventListener('mousedown', (e) => { const p = at(e); if (!p || e.button > 1) return; p.canvas.focus(); e.preventDefault(); drag = e.button === 1 || e.altKey ? { kind: 'pan', from: p.x, range: shownRange(), ...p } : { kind: 'zoom', from: p.x, to: p.x, ...p }; });
  window.addEventListener('mousemove', (e) => {
    if (drag?.kind === 'size') { const all = $('breadboard-wrap').getBoundingClientRect(); size = Math.max(0.2, Math.min(0.85, (all.bottom - e.clientY) / all.height)); box.style.height = `${size * 100}%`; draw(); host.resized(); return; }
    if (drag) {
      const w = drag.canvas.clientWidth, x = Math.max(LEFT, Math.min(w - RIGHT, e.clientX - drag.canvas.getBoundingClientRect().left));
      if (drag.kind === 'zoom') { drag.to = x; drawPane(drag.canvas, panes()[+drag.canvas.dataset.pane] || []); }
      else { const [a, b] = drag.range, f = (drag.from - x) / (w - LEFT - RIGHT); zoom(isLog() ? [a * (b / a) ** f, b * (b / a) ** f] : [a + (b - a) * f, b + (b - a) * f]); }
      return;
    }
    const p = on && at(e), next = p && p.x >= LEFT && p.x <= p.canvas.clientWidth - RIGHT ? fromX(p.x, p.canvas.clientWidth) : null;
    if (next !== hoverX) { hoverX = next; if (run) draw(); }
  });
  window.addEventListener('mouseup', (e) => {
    const d = drag; drag = null;
    if (!d || d.kind !== 'zoom') return;
    const w = d.canvas.clientWidth;
    if (Math.abs(d.to - d.from) > 5) zoom([Math.min(d.from, d.to), Math.max(d.from, d.to)].map((x) => fromX(x, w)));
    else if (every().length) { const x = fromX(Math.max(LEFT, Math.min(w - RIGHT, d.from)), w); if (e.shiftKey) { cursors[1] = x; cursors[0] ??= x; } else cursors[0] = x; draw(); }
  });
  plots.addEventListener('dblclick', (e) => { if (at(e)) { cursors = [null, null]; zoom(null); } });
  plots.addEventListener('wheel', (e) => { const p = at(e); if (!p || !run) return; e.preventDefault(); const w = p.canvas.clientWidth, x = fromX(p.x, w), k = Math.exp(e.deltaY * 0.0015), [a, b] = shownRange(), all = fullRange(); const next = isLog() ? [x * (a / x) ** k, x * (b / x) ** k] : [x + (a - x) * k, x + (b - x) * k]; if (next[1] > next[0] && all) zoom(next); }, { passive: false });
  plots.addEventListener('keydown', (e) => { if (e.target.tagName === 'CANVAS' && (e.key === 'f' || e.key === 'F')) zoom(null); });
  $('wv-grip').addEventListener('mousedown', (e) => { e.preventDefault(); drag = { kind: 'size' }; });
  new ResizeObserver(() => { if (on && !drag) draw(); }).observe(plots);
}
