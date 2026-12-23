// embeddyn Lab: the Design page of the RF / EMC workspace. A circuit of lumped parts, lines, S-parameter files and transistors is a list of
// parts between named nodes; it is drawn by itself (rfsheet.js) and simulated after every change (rfdesign.py, embeddyn/rf/design).
import { askFields as askList, askSure } from './browse.js';
import { open as openMenu, onRightClick } from './contextmenu.js';
import { draw as drawSheet } from './rfsheet.js';
import { COLORS, eng, num, plot, smith, tip } from './rfplot.js';
import { leaveField, openField } from './rffield.js';
import { api as call, toast } from './store.js';

const $ = (id) => document.getElementById(id);
const h = (tag, props = {}, ...kids) => {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(props || {})) {
    if (v == null || v === false) continue;
    if (k.startsWith('on')) e[k] = v; else if (k === 'class') e.className = v; else if (k in e && k !== 'list') e[k] = v; else e.setAttribute(k, v);
  }
  e.append(...kids.flat(3).filter((k) => k != null && k !== false));
  return e;
};
const ui = { info: null, doc: null, id: '', mine: false, saved: '', past: [], future: [], sel: '', result: null, f: 0, seq: 0, timer: 0, tab: 'sim', traces: null,
  show: { stability: true, gain: false, noise: false, match: true }, compare: null, forms: {}, outs: {}, opened: false, error: '' };
const api = async (path, body) => { try { return await call(path, body); } catch (error) { throw new Error(error.message.replace(/^\w+Error: /, '')); } };
/** The dialog's values by field name. */
const askFields = async (q) => { const a = await askList(q); return a && Object.fromEntries(q.fields.map((f, i) => [f.name, a[i].trim()])); };
const store = (k, v) => { try { if (v === undefined) return localStorage.getItem(k); localStorage.setItem(k, v); } catch { /* private window */ } return null; };
const blank = () => ({ id: 'my_rf_design', name: 'New RF design', z0: 50, substrate: { er: 4.3, h: '1.6mm', t: '35um', tand: 0.02 }, sweep: { start: '100M', stop: '6G', points: 201 }, variables: {},
  ports: [{ node: 'in' }, { node: 'out' }], parts: [{ id: 'L1', type: 'L', nodes: ['in', 'out'], l: '3.3n' }, { id: 'C1', type: 'C', nodes: ['out', '0'], c: '1.5p' }], goals: [] });

// -- changes -----------------------------------------------------------------------------------------------------------
const text = () => JSON.stringify(ui.doc);
let before = '';
/** After `work` the page follows: what = 'value' leaves the form fields alone while someone types in them. */
function change(work, what = 'all') {
  if (!before) before = text();
  work?.();
  clearTimeout(ui.keep);
  ui.keep = setTimeout(remember, what === 'value' ? 600 : 0);
  if (what !== 'value') side();
  sheet();
  bar();
  simulate(what === 'value' ? 70 : 0);
}
function remember() {
  clearTimeout(ui.keep);
  if (before && before !== text()) { ui.past.push(before); ui.past.splice(0, ui.past.length - 100); ui.future = []; }
  before = '';
  bar();
}
function step(from, to) {
  remember();
  if (!from.length) return;
  to.push(text());
  ui.doc = JSON.parse(from.pop());
  all();
}
function all() { side(); sheet(); bar(); page(); simulate(0); }
function bar() {
  const dirty = ui.saved !== text();
  $('rfd-state').textContent = ui.error || `${dirty ? 'not saved' : ui.mine ? 'saved' : 'an example'}`;
  $('rfd-state').style.color = ui.error ? 'var(--err)' : '';
  $('rfd-undo').disabled = !ui.past.length && !before; $('rfd-redo').disabled = !ui.future.length;
  $('rfd-delete').disabled = !ui.mine || !ui.id;
}
function simulate(wait = 60) {
  clearTimeout(ui.timer);
  ui.timer = setTimeout(async () => {
    const seq = ++ui.seq;
    try {
      const r = await api('rfdesign/run', { doc: ui.doc, f: ui.f || undefined });
      if (seq !== ui.seq) return;
      ui.result = r; ui.error = '';
      if (!ui.f || ui.f < r.f[0] || ui.f > r.f.at(-1)) ui.f = r.circles?.f || r.f[r.f.length >> 1];
    } catch (error) { if (seq !== ui.seq) return; ui.error = error.message; }
    bar();
    goals();
    if (ui.tab === 'sim') simPage();
  }, wait);
}

// -- the side: values, parts, goals --------------------------------------------------------------------------------------------
const spec = (type) => ui.info.parts[type];
const field = (value, set, props = {}) => h('input', { value: value ?? '', spellcheck: false, ...props, oninput: (e) => change(() => set(e.target.value.trim()), 'value') });
const row = (name, input, unit = '', title = '') => h('label', { class: 'rfd-row', title }, h('span', {}, name), input, h('small', {}, unit));
const head = (name, ...buttons) => h('h3', {}, name, h('span', { class: 'spacer' }), ...buttons);
const part = () => ui.doc.parts.find((p) => p.id === ui.sel);
const listed = (id, values) => h('datalist', { id }, ...values.map((v) => h('option', { value: v })));

const SI = { f: 1e-15, p: 1e-12, n: 1e-9, u: 1e-6, µ: 1e-6, m: 1e-3, k: 1e3, M: 1e6, G: 1e9, T: 1e12, '': 1 };
const parse = (t) => { const m = /^\s*([-+]?[\d.]+(?:e[-+]?\d+)?)\s*(mm|mil|[fpnuµmkMGT]?)\w*\s*$/i.exec(String(t)); return m ? Number(m[1]) * (m[2] === 'mm' ? 1e-3 : m[2] === 'mil' ? 25.4e-6 : SI[m[2]] ?? 1) : NaN; };
const written = (v, like) => { const unit = /(mm|mil)\s*$/.exec(String(like))?.[1]; if (unit) return `${Number((v / (unit === 'mm' ? 1e-3 : 25.4e-6)).toPrecision(4))}${unit}`; return eng(v, '', 4).replace(' ', '').replace('µ', 'u'); };

function side() {
  const d = ui.doc, sub = (d.substrate ||= {}), sw = (d.sweep ||= {}), p = part(), box = $('rfd-side'), top = box.scrollTop;
  const vars = Object.entries(d.variables || {});
  box.replaceChildren(...[
    h('p', { class: 'rfd-note' }, d.text || ''),
    p ? partForm(p) : null,
    head('Variables', h('button', { onclick: addVariable, title: 'A value several parts share, with a slider' }, '+ Variable')),
    vars.length ? vars.map(([name, v]) => {
      const item = typeof v === 'object' ? v : (d.variables[name] = { value: v });
      const lo = parse(item.min), hi = parse(item.max), at = parse(item.value), log = lo > 0;
      const value = field(item.value, (t) => { item.value = t; const q = parse(t); if (slider && q) slider.value = place(q); }, { 'aria-label': `${name}, value` });
      const place = (q) => 1000 * (log ? Math.log(q / lo) / Math.log(hi / lo) : (q - lo) / (hi - lo));
      const slider = hi > lo ? h('input', { type: 'range', min: 0, max: 1000, value: place(at), 'aria-label': `${name}, tune`, title: 'Tune', oninput: (e) => { const t = e.target.value / 1000; item.value = written(log ? lo * (hi / lo) ** t : lo + t * (hi - lo), item.value); value.value = item.value; change(null, 'value'); } }) : h('span', { class: 'muted' }, 'no limits');
      return h('div', { class: 'rfd-var' }, h('b', { title: name }, name), value, slider, h('button', { class: 'x', title: `Remove ${name}`, onclick: () => change(() => { const now = item.value; delete d.variables[name]; for (const q of d.parts) for (const k of Object.keys(q)) if (q[k] === name && k !== 'id' && k !== 'type') q[k] = now; }) }, '×'),
        h('span', { class: 'limits' }, field(item.min, (t) => { item.min = t; }, { placeholder: 'lowest', 'aria-label': `${name}, lowest` }), field(item.max, (t) => { item.max = t; }, { placeholder: 'highest', 'aria-label': `${name}, highest` })));
    }) : h('p', { class: 'rfd-note' }, 'Select a part and press “Tune” at a value to give it a slider.'),
    head('Goals', h('button', { onclick: () => change(() => (d.goals ||= []).push({ measure: 's21_db', op: '>', from: sw.start, to: sw.stop, value: -1 })) }, '+ Goal'), h('button', { class: 'primary', title: 'Change the variables that have limits until every goal is met', onclick: optimise, disabled: !(d.goals || []).length }, 'Optimise')),
    (d.goals || []).map((g, i) => h('div', { class: 'rfd-goal', 'data-goal': i },
      field(g.measure, (t) => { g.measure = t; }, { list: 'rfd-measures', title: 'What: s21_db, s11_db, nf_db, vswr1, gd21_ns, mu …' }),
      h('select', { onchange: (e) => change(() => { g.op = e.target.value; }), 'aria-label': 'Condition' }, ...['<', '>', '='].map((o) => h('option', { selected: o === g.op }, o))),
      field(g.value, (t) => { g.value = t; }, { 'aria-label': 'Limit' }), field(g.from, (t) => { g.from = t; }, { title: 'From this frequency' }), field(g.to, (t) => { g.to = t; }, { title: 'To this frequency' }),
      h('button', { class: 'x', title: 'Remove the goal', onclick: () => change(() => d.goals.splice(i, 1)) }, '×'))),
    listed('rfd-measures', ['s11_db', 's21_db', 's12_db', 's22_db', 's31_db', 's21_deg', 'gd21_ns', 'vswr1', 'vswr2', 'zin1_re', 'zin1_im', 'nf_db', 'fmin_db', 'gmax_db', 'k', 'mu']),
    head('Ports', h('button', { onclick: () => change(() => d.ports.push({ node: nodeNames()[0] || 'in' })) }, '+ Port')),
    d.ports.map((q, i) => h('div', { class: 'rfd-var', style: 'grid-template-columns:58px 1fr 80px 24px' }, h('b', {}, `Port ${i + 1}`), field(q.node, (t) => { q.node = t; }, { list: 'rfd-nodes', title: 'Node' }),
      field(q.z, (t) => { if (t) q.z = t; else delete q.z; }, { placeholder: `${d.z0} Ω`, title: 'Impedance, Ω' }), h('button', { class: 'x', title: 'Remove the port', onclick: () => change(() => d.ports.splice(i, 1)) }, '×'))),
    listed('rfd-nodes', ['0', ...nodeNames()]),
    head('Sweep'), row('From', field(sw.start, (t) => { sw.start = t; }), 'Hz'), row('To', field(sw.stop, (t) => { sw.stop = t; }), 'Hz'), row('Points', field(sw.points, (t) => { sw.points = t; })),
    row('Logarithmic', h('input', { type: 'checkbox', checked: !!sw.log, onchange: (e) => change(() => { sw.log = e.target.checked; }) })), row('Impedance', field(d.z0, (t) => { d.z0 = t; }), 'Ω'),
    head('Board'), row('εr', field(sub.er, (t) => { sub.er = t; })), row('Height', field(sub.h, (t) => { sub.h = t; }), 'm', 'Between the line and its ground, with unit: 0.508mm'), row('Copper', field(sub.t, (t) => { sub.t = t; }), 'm', '35um is one ounce'),
    row('Loss tangent', field(sub.tand, (t) => { sub.tand = t; })), row('Roughness', field(sub.rough, (t) => { if (t) sub.rough = t; else delete sub.rough; }, { placeholder: '0' }), 'm', 'RMS roughness of the copper, e.g. 2um'),
    head('Design'), row('Temperature', field(d.temperature ?? 25, (t) => { d.temperature = t; }), '°C', 'Of the parts and the copper: noise, transistors, line loss'), row('Id', field(d.id, (t) => { d.id = t; }), '', 'The file is <id>.rf.yaml'), row('Name', field(d.name, (t) => { d.name = t; })), row('Note', field(d.text, (t) => { d.text = t; })),
  ].flat(3).filter(Boolean));
  box.scrollTop = top;
  goals();
}
const nodeNames = () => [...new Set(ui.doc.parts.flatMap((p) => p.nodes || []).filter((n) => n && n !== '0'))];
function goals() {
  document.querySelectorAll('#rfd-side [data-goal]').forEach((e) => { const g = ui.error ? null : ui.result?.goals?.[e.dataset.goal]; e.classList.toggle('met', g?.met === true); e.classList.toggle('missed', g?.met === false); e.title = g ? `${g.met ? 'Met' : 'Missed'}: the worst value is ${num(g.worst, 3)}` : ''; });
}
function partForm(p) {
  const s = spec(p.type), names = p.type === 'SNP' ? p.nodes.map((_, i) => `port ${i + 1}`) : s.nodes, d = ui.doc;
  const files = Object.keys(d.files || {});
  return [head(`${s.title} ${p.id}`, h('button', { onclick: () => change(() => { p.off = !p.off || undefined; }), title: 'Leave it out of the circuit without deleting it' }, p.off ? 'Turn on' : 'Turn off'), h('button', { onclick: () => remove(p) }, 'Delete')),
    row('Name', h('input', { value: p.id, onchange: (e) => { const t = e.target.value.trim(); if (!t || d.parts.some((q) => q !== p && q.id === t)) { toast(`${t || 'an empty name'} cannot be used`, true); e.target.value = p.id; return; } change(() => { p.id = t; ui.sel = t; }); } })),
    names.map((n, i) => row(`Node ${n}`, field(p.nodes[i], (t) => { p.nodes[i] = t; }, { list: 'rfd-nodes' }), '', '0 is ground')),
    s.params.map((q) => (q.kind === 'file'
      ? row(q.label, h('select', { onchange: (e) => (e.target.value === '+' ? addFile(p) : change(() => { p.file = e.target.value; ports(p); })) }, h('option', { value: '' }, 'choose…'), ...files.map((f) => h('option', { selected: f === p.file }, f)), h('option', { value: '+' }, 'Add a file…')), '', q.text)
      : row(q.label, field(p[q.name] ?? q.default, (t) => { p[q.name] = t; }), h('button', { class: 'x', title: 'Give this value a slider: it becomes a variable', onclick: () => tuneValue(p, q) }, `${q.unit || ''} ⇄`), q.text))),
    ['R', 'L', 'C'].includes(p.type) ? row('Tolerance', field(p.tol, (t) => { if (t) p.tol = t; else delete p.tol; }, { placeholder: String(d.tolerance?.[p.type] ?? 'none') }), '%', 'For the yield') : null];
}
const ports = (p) => { const n = Number(/\.s(\d)p$/i.exec(p.file || '')?.[1] || p.nodes.length); while (p.nodes.length < n) p.nodes.push(fresh()); p.nodes.length = n; };
const fresh = () => { const used = new Set([...nodeNames(), ...ui.doc.ports.map((p) => p.node)]); let i = 1; while (used.has(`n${i}`)) i++; return `n${i}`; };
const freshId = (stem) => { let i = 1; while (ui.doc.parts.some((p) => p.id === `${stem}${i}`)) i++; return `${stem}${i}`; };
function tuneValue(p, q) {
  const now = p[q.name] ?? q.default, v = parse(now), d = ui.doc;
  if (d.variables?.[now]) return toast(`${now} is a variable already`);
  if (!Number.isFinite(v) || v === 0) return toast('Only a number above 0 gets a slider', true);
  let name = `${p.id}_${q.name}`.replace(/\W/g, '_'); if (/^\d/.test(name)) name = `v${name}`;
  change(() => { (d.variables ||= {})[name] = { value: String(now), min: written(v > 0 ? v / 3 : v * 3, now), max: written(v > 0 ? v * 3 : v / 3, now) }; p[q.name] = name; });
}
async function addVariable() {
  const got = await askFields({ title: 'New variable', ok: 'Add', fields: [{ name: 'name', label: 'Name', value: 'x1' }, { name: 'value', label: 'Value', value: '1n' }, { name: 'min', label: 'Lowest', value: '' }, { name: 'max', label: 'Highest', value: '' }] });
  if (!got?.name) return;
  if (!/^[A-Za-z_]\w*$/.test(got.name) || ui.doc.variables?.[got.name]) return toast(`${got.name}: letters, digits and _, and not used yet`, true);
  change(() => { (ui.doc.variables ||= {})[got.name] = { value: got.value, ...(got.min && { min: got.min }), ...(got.max && { max: got.max }) }; });
}
function readFile(accept, then) {
  const input = h('input', { type: 'file', accept });
  input.onchange = async () => { const f = input.files[0]; if (f) { if (f.size > 8e6) return toast('The file is larger than 8 MB', true); try { await then(f.name, await f.text()); } catch (error) { toast(error.message, true); } } };
  input.click();
}
const addFile = (p) => readFile('.s1p,.s2p,.s3p,.s4p,.s5p,.s6p,.s7p,.s8p', async (name, body) => { await api('rfdesign/tool', { tool: 'file', args: { name, text: body } }); change(() => { (ui.doc.files ||= {})[name] = body; p.file = name; ports(p); }); });

// -- the schematic ---------------------------------------------------------------------------------------------------------------
function sheet() {
  const groups = {};
  for (const [k, s] of Object.entries(ui.info.parts)) (groups[s.group] ||= []).push([k, s.title]);
  const mode = store('embeddynRfAdd') || 'series';
  const where = h('select', { title: 'Where a new part goes', onchange: (e) => store('embeddynRfAdd', e.target.value) }, ...[['series', 'before port 2, in line'], ['shunt', 'from port 2 to ground'], ['input', 'after port 1, in line'], ['inshunt', 'from port 1 to ground'], ['parallel', 'parallel to the selected part'], ['loose', 'on new nodes']].map(([k, t]) => h('option', { value: k, selected: k === mode }, t)));
  $('rfd-sheet-bar').replaceChildren(
    h('select', { 'aria-label': 'Add a part', onchange: (e) => { const t = e.target.value; e.target.value = ''; if (t) add(t, where.value); } }, h('option', { value: '' }, '+ Add a part'), ...Object.entries(groups).map(([g, list]) => h('optgroup', { label: g }, ...list.map(([k, t]) => h('option', { value: k }, t))))),
    ...['L', 'C', 'R', 'TLIN', 'MLIN'].map((t) => h('button', { onclick: () => add(t, where.value), title: `Add: ${spec(t).title}` }, t)), where,
    h('button', { onclick: microstrip, title: 'Every ideal line becomes microstrip on this board', disabled: !ui.doc.parts.some((p) => /^(TL|CLIN)/.test(p.type)) }, 'Lines to microstrip'),
    h('span', { class: 'muted' }, `${ui.doc.parts.length} parts`));
  drawSheet($('rfd-drawing'), ui.doc, { selected: part(), onselect: select, onmenu: menu });
}
function select(p) { ui.sel = p?.id || ''; side(); if (p) $('rfd-side').scrollTop = 0; drawSheet($('rfd-drawing'), ui.doc, { selected: part(), onselect: select, onmenu: menu }); }
function remove(p) { change(() => { ui.doc.parts.splice(ui.doc.parts.indexOf(p), 1); ui.sel = ''; }); }
/** Takes a part out and joins its two nodes. */
function bridge(p) {
  const [a, b] = p.nodes;
  change(() => { ui.doc.parts.splice(ui.doc.parts.indexOf(p), 1); ui.sel = ''; const named = ui.doc.ports.some((q) => q.node === b); const [keep, lose] = named ? [b, a] : [a, b]; for (const q of [...ui.doc.parts]) q.nodes = q.nodes.map((n) => (n === lose ? keep : n)); for (const q of ui.doc.ports) if (q.node === lose) q.node = keep; });
}
function menu(e, p) {
  const two = p.nodes.length === 2 && !p.nodes.includes('0');
  openMenu(e?.clientX ?? 400, e?.clientY ?? 200, [`${spec(p.type).title} ${p.id}`,
    { label: 'Properties', work: () => { select(p); $('rfd-side').querySelector('input')?.focus(); } },
    { label: 'Duplicate in parallel', work: () => change(() => { const c = { ...p, nodes: [...p.nodes], id: freshId(p.id.replace(/\d+$/, '')) }; ui.doc.parts.push(c); ui.sel = c.id; }) },
    { label: 'Swap its ends', off: p.nodes.length !== 2, work: () => change(() => p.nodes.reverse()) },
    { label: p.off ? 'Turn on' : 'Turn off', work: () => change(() => { p.off = !p.off || undefined; }) },
    null, { label: 'Replace by a wire', off: !two, work: () => bridge(p) }, { label: 'Delete', danger: true, keys: 'Del', work: () => remove(p) }], $('rfd-drawing'));
}
function add(type, where) {
  const s = spec(type), d = ui.doc, p = { id: freshId({ TLIN: 'TL', MLIN: 'TL', TLOC: 'ST', TLSC: 'ST', MLOC: 'ST', MLSC: 'ST', NPN: 'Q', FET: 'Q', VDC: 'V', SNP: 'X', AMP: 'A', MCLIN: 'CL', CLIN: 'CL' }[type] || type), type, nodes: [] };
  for (const q of s.params) if (q.kind !== 'file') p[q.name] = q.default;
  for (const q of s.params) if (q.kind !== 'file' && q.default === 0) delete p[q.name];
  const n = type === 'SNP' ? 2 : s.nodes.length, port = d.ports[where.startsWith('in') ? 0 : Math.min(1, d.ports.length - 1)], chosen = part();
  change(() => {
    if (!port || where === 'loose') p.nodes = Array.from({ length: n }, (_, i) => `${fresh()}${i ? `_${i + 1}` : ''}`);
    else if (where === 'parallel' && chosen && n === 2) p.nodes = chosen.nodes.slice(0, 2);
    else if (n === 1) p.nodes = [port.node];
    else if (where.endsWith('shunt') && n === 2) p.nodes = [port.node, '0'];
    else {
      const old = port.node, mid = fresh(), first = where === 'input', rest = (i) => `${mid}_${i}`;
      // the port keeps its node's name, the circuit's side gets a new one
      for (const q of d.parts) q.nodes = q.nodes.map((x) => (x === old ? mid : x));
      const [a, b] = first ? [old, mid] : [mid, old];
      p.nodes = type === 'NPN' || type === 'FET' ? [b, a, '0'] : n === 4 ? [a, rest(1), rest(2), b] : [a, b, ...Array.from({ length: Math.max(0, n - 2) }, (_, i) => rest(i + 1))];
    }
    d.parts.push(p); ui.sel = p.id;
  });
  if (type === 'SNP') addFile(p);
}
async function microstrip() { try { const r = await api('rfdesign/act', { action: 'microstrip', doc: ui.doc, args: {} }); change(() => { ui.doc.parts = r.parts; }); toast('Lines are now microstrip on this board'); } catch (error) { toast(error.message, true); } }

// -- pages ------------------------------------------------------------------------------------------------------------------------------
const TABS = { sim: 'S-parameters', synth: 'Synthesis', power: 'Power and load pull', yield: 'Yield', layout: 'Layout and files', system: 'Radio system' };
function page() {
  $('rfd-tabs').replaceChildren(...Object.entries(TABS).map(([k, t]) => h('button', { class: k === ui.tab ? 'active' : '', role: 'tab', 'aria-selected': k === ui.tab, onclick: () => { ui.tab = k; store('embeddynRfTab', k); page(); } }, t)));
  $('rfd-page').replaceChildren();
  tip('');
  ({ sim: simPage, synth: synthPage, power: powerPage, yield: yieldPage, layout: layoutPage, system: systemPage })[ui.tab]();
}
const figure = (title, ...extra) => { const canvas = h('canvas'); const e = h('section', { class: 'rfd-plot' }, h('header', {}, h('b', {}, title), ...extra), canvas); return { e, canvas }; };
const card = (title, ...kids) => h('div', { class: 'ct-card' }, h('h4', {}, title), ...kids);
const rows = (list) => h('table', {}, ...list.filter(Boolean).map(([a, b]) => h('tr', {}, h('td', {}, a), h('td', {}, b))));
const table = (names, list, mark) => h('table', { class: 'rfd-table' }, h('tr', {}, ...names.map((n) => h('th', {}, n))), ...list.map((r, i) => h('tr', { class: mark?.(i) || '' }, ...r.map((c) => h('td', {}, c)))));
const later = (work) => requestAnimationFrame(work);
const dbOf = ([re, im]) => re.map((v, i) => 20 * Math.log10(Math.max(Math.hypot(v, im[i]), 1e-9)));
const key = (color) => h('i', { class: 'rfd-key', style: `background:${color}` });
const zText = (z) => (z ? `${num(z[0], 1)} ${z[1] < 0 ? '−' : '+'} j${num(Math.abs(z[1]), 1)} Ω` : '∞');
const zWrite = (z) => `${num(z[0], 3)}${z[1] < 0 ? '-' : '+'}j${num(Math.abs(z[1]), 3)}`;

function simPage() {
  const r = ui.result, host = $('rfd-page');
  if (!r) { host.replaceChildren(h('p', { class: 'empty-state' }, ui.error || 'Simulating…')); return; }
  const names = Object.keys(r.s), extra = r.ports === 2 ? { nf_db: 'NF', gmax_db: 'Gmax', mu: 'μ', delay_ns: 'delay' } : {};
  const on = (ui.traces ||= new Set(['s11', 's21', 's31', 's41', 's22']));
  const shown = [...names, ...Object.keys(extra).filter((k) => r[k])];
  const color = (k) => COLORS[(shown.indexOf(k)) % COLORS.length];
  const curves = plotBox('Magnitude', shown.map((k) => h('label', {}, h('input', { type: 'checkbox', checked: on.has(k), onchange: (e) => { if (e.target.checked) on.add(k); else on.delete(k); simPage(); } }), key(color(k)), extra[k] || k.toUpperCase())),
    ui.compare ? h('button', { onclick: () => { ui.compare = null; simPage(); }, title: 'Remove the comparison' }, `${ui.compare.name} ×`) : h('button', { title: 'Lay a measured or field-simulated S-parameter file over the curves (dashed)', onclick: () => readFile('.s1p,.s2p,.s3p,.s4p', layOver) }, 'Compare with a file…'));
  const c = r.circles;
  const chart = plotBox('Smith chart', c ? Object.entries({ match: 'best match', stability: 'stability', gain: 'gain', noise: 'noise' }).map(([k, t]) => h('label', {}, h('input', { type: 'checkbox', checked: ui.show[k], onchange: (e) => { ui.show[k] = e.target.checked; simPage(); } }), t)) : []);
  const i = r.f.reduce((b, v, j) => (Math.abs(v - ui.f) < Math.abs(r.f[b] - ui.f) ? j : b), 0);
  const cards = [card(`At ${eng(r.f[i], 'Hz', 5)}`, h('p', { class: 'rfd-note', style: 'padding:0 0 4px' }, 'Click a curve to move the frequency.'), rows([
    ...names.slice(0, 9).map((k) => [k.toUpperCase(), `${num(dbOf(r.s[k])[i])} dB  ∠ ${num(Math.atan2(r.s[k][1][i], r.s[k][0][i]) * 180 / Math.PI, 1)}°`]),
    ...[...Array(r.ports).keys()].slice(0, 4).map((p) => { const [re, im] = r.s[`s${p + 1}${p + 1}`], u = re[i], v = im[i], q = (1 - u) ** 2 + v * v; return [`Z into port ${p + 1}`, zText([r.z[p] * (1 - u * u - v * v) / q, r.z[p] * 2 * v / q])]; }),
    r.delay_ns && ['Group delay', `${num(r.delay_ns[i], 3)} ns`]]))];
  if (c) cards.push(card('Two-port', rows([['Stability', c.mu > 1 ? `unconditional (μ ${num(c.mu, 3)})` : `conditional (μ ${num(c.mu, 3)}, K ${num(c.k, 3)})`],
    r.stability.unstable.length ? ['μ below 1', r.stability.unstable.map((x) => `${eng(x[0], 'Hz', 3)}–${eng(x[1], 'Hz', 3)}`).join(', ')] : ['Over the sweep', 'stable with any passive load'], [c.stable ? 'Highest gain' : 'Highest stable gain', `${num(c.gmax_db)} dB`],
    c.nf_db != null && ['Noise figure', `${num(c.nf_db, 3)} dB, at best ${num(c.fmin_db, 3)} dB`], c.match && ['Best source, load', `${zText(c.match.zs)}; ${zText(c.match.zl)}`],
    c.low_noise && ['For lowest noise', `${zText(c.low_noise.zs)}; ${zText(c.low_noise.zl)}: ${num(c.low_noise.gain_db, 1)} dB`]]),
  h('div', { style: 'display:flex;flex-wrap:wrap;gap:6px;margin-top:6px' }, c.match && Math.hypot(...c.match.source) < .999 && h('button', { onclick: () => toMatch(0, c.match.zs, c.f) }, 'Match port 1…'), c.match && Math.hypot(...c.match.load) < .999 && h('button', { onclick: () => toMatch(1, c.match.zl, c.f) }, 'Match port 2…'), c.low_noise && h('button', { onclick: () => toMatch(0, c.low_noise.zs, c.f) }, 'Port 1 for low noise…'))));
  else if (r.ports === 1) { const [re, im] = r.s.s11, u = re[i], v = im[i], q = (1 - u) ** 2 + v * v; cards.push(card('Matching', h('button', { onclick: () => toMatch(0, [r.z[0] * (1 - u * u - v * v) / q, -r.z[0] * 2 * v / q], r.f[i]) }, 'Match this port…'))); }
  if (r.bias) cards.push(card('Bias', rows([...Object.entries(r.bias.devices).map(([k, d]) => [k, Object.entries(d).map(([n, v]) => `${n} ${eng(v, /^v/.test(n) ? 'V' : n === 'gm' ? 'S' : 'A', 3)}`).join(', ')]), ...Object.entries(r.bias.supply).map(([k, s]) => [k, `${eng(s.i, 'A', 3)}, ${eng(s.w, 'W', 3)}`])])));
  if (r.goals.length) cards.push(card('Goals', table(['', 'range', 'goal', 'worst'], r.goals.map((g) => [g.measure, `${eng(g.from, 'Hz', 3)}–${eng(g.to, 'Hz', 3)}`, `${g.op} ${g.value}`, h('span', { style: `color:var(--${g.met ? 'ok' : 'err'})` }, `${num(g.worst, 3)} ${g.met ? 'met' : 'missed'}`)]))));
  if (r.warnings.length || ui.error) cards.push(card('Look at', ...[ui.error, ...r.warnings].filter(Boolean).map((w) => h('p', { class: 'rfd-warn' }, w))));
  const top = host.scrollTop;
  host.replaceChildren(h('div', { class: 'rfd-cols' }, curves.e, chart.e, h('div', { class: 'rfd-cards' }, ...cards)));
  host.scrollTop = top;
  const axis = (k) => k === 'mu' || k === 'delay_ns';
  const measureOf = (m) => (/^s\d\d_db$/.test(m) ? m.slice(0, 3) : m === 'nf_db' || m === 'gmax_db' || m === 'mu' ? m : m === 'gd21_ns' ? 'delay_ns' : null);
  plot(curves.canvas, { marker: r.f[i], onpick: (f) => { ui.f = f; simulate(0); }, log: !!ui.doc.sweep.log, ylo: -120, y2label: 'μ, ns',
    series: [...shown.filter((k) => on.has(k)).map((k) => ({ x: r.f, y: r.s[k] ? dbOf(r.s[k]) : k === 'mu' ? r.mu.map((v) => Math.min(v ?? 0, 5)) : r[k], color: color(k), name: extra[k] || k.toUpperCase(), right: axis(k) })),
      ...(ui.compare ? Object.keys(ui.compare.s).filter((k) => on.has(k)).map((k) => ({ x: ui.compare.f, y: dbOf(ui.compare.s[k]), color: color(k), dash: true, name: `${k.toUpperCase()} file` })) : [])],
    limits: r.goals.filter((g) => on.has(measureOf(g.measure))).map((g) => ({ ...g, right: axis(measureOf(g.measure)) })) });
  const pts = [];
  names.filter((k) => k[1] === k[2]).slice(0, 4).forEach((k) => pts.push({ g: [r.s[k][0][i], r.s[k][1][i]], color: color(k), name: k.toUpperCase() }));
  if (c && ui.show.match && c.match) pts.push({ g: c.match.source, color: '#d65cc0', name: 'ΓS best' }, { g: c.match.load, color: '#8e7bea', name: 'ΓL best' });
  if (c?.gopt && (ui.show.noise)) pts.push({ g: c.gopt, color: '#5bc8c0', name: 'ΓS low noise' });
  const st = c && ui.show.stability ? [['source', '#d65cc0', 'source'], ['load', '#8e7bea', 'load']].filter(([k]) => c.stability[k] && !c.stable) : [];
  smith(chart.canvas, { z0: r.z[0], points: pts, curves: names.filter((k) => k[1] === k[2]).slice(0, 4).map((k) => ({ re: r.s[k][0], im: r.s[k][1], color: color(k), name: k.toUpperCase(), f: r.f })),
    shade: st.map(([k]) => c.stability[k]), circles: [...st.map(([k, col, n]) => ({ ...c.stability[k], color: col, name: `${n} edge` })),
      ...(c && ui.show.gain ? c.gain.map((g) => ({ ...g, color: '#e3a12f', name: `${num(g.db, 1)} dB` })) : []), ...(c && ui.show.noise ? c.noise.map((g) => ({ ...g, color: '#5bc8c0', dash: true, name: `${num(g.db, 2)}` })) : [])] });
}
const plotBox = (title, ...extra) => figure(title, ...extra);

/** A form: fields {name, label, value, unit, options, when, text}; what was typed stays. */
function form(id, fields, buttons) {
  const v = (ui.forms[id] ||= {}), e = h('div', { class: 'rfd-form' });
  for (const f of fields) if (v[f.name] === undefined) v[f.name] = f.value;
  const show = () => e.replaceChildren(...fields.filter((f) => !f.when || f.when(v)).map((f) => (f.head ? h('h3', {}, f.head)
    : row(f.label, f.options ? h('select', { onchange: (x) => { v[f.name] = x.target.value; show(); } }, ...f.options.map((o) => { const [k, t] = Array.isArray(o) ? o : [o, o]; return h('option', { value: k, selected: String(k) === String(v[f.name]) }, t); }))
      : f.check ? h('input', { type: 'checkbox', checked: !!v[f.name], onchange: (x) => { v[f.name] = x.target.checked; show(); } })
        : h('input', { value: v[f.name] ?? '', spellcheck: false, placeholder: f.hint || '', oninput: (x) => { v[f.name] = x.target.value; } }), f.unit || '', f.text || ''))),
  h('div', { class: 'go' }, ...buttons.map(([t, work, main]) => h('button', { class: main ? 'primary' : '', onclick: async (x) => { const b = x.currentTarget; b.disabled = true; try { await work(v); } catch (error) { toast(error.message, true); } finally { b.disabled = false; } } }, t))));
  show();
  e.addEventListener('keydown', (x) => { if (x.key === 'Enter' && x.target.tagName === 'INPUT') e.querySelector('.go .primary')?.click(); });
  return e;
}
const tool = (name, args) => api('rfdesign/tool', { tool: name, args });
const act = (action, args) => api('rfdesign/act', { action, doc: ui.doc, args });
/** Page of several tools: choose one, its form at the left, its result (kept) at the right. */
function tools(kind, list) {
  let now = store(`embeddynRf_${kind}`); if (!list[now]) now = Object.keys(list)[0];
  const out = h('div', { class: 'rfd-out' });
  const pick = h('select', { onchange: (e) => { store(`embeddynRf_${kind}`, e.target.value); page(); } }, ...Object.entries(list).map(([k, t]) => h('option', { value: k, selected: k === now }, t.title)));
  const t = list[now], name = `${kind}:${now}`;
  const show = (r) => {
    ui.outs[name] = r;
    if (!out.isConnected) { if (ui.tab === kind) page(); return; }                 // the page was drawn again while it was computed
    out.replaceChildren(); if (r) t.show(r, out, ui.forms[name]);
  };
  const buttons = t.run ? [[t.go || 'Calculate', async (v) => show(await t.run(v)), true]] : [];
  $('rfd-page').replaceChildren(h('div', { class: 'rfd-split' }, h('div', {}, h('div', { class: 'rfd-form', style: 'margin-bottom:8px' }, row('Tool', pick), h('p', { class: 'rfd-note' }, t.text)), t.form ? t.form(show) : form(name, t.fields, buttons)), out));
  if (ui.outs[name]) later(() => show(ui.outs[name])); else out.append(h('p', { class: 'empty-state' }, t.empty || 'Fill in the values and calculate.'));
}

// -- synthesis --------------------------------------------------------------------------------------------------------------------------------
const NEW_ID = (name) => name.toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_|_$/g, '');
function useDesign(r, name) {
  const sw = r.sweep || {};
  change(() => { ui.doc = { ...ui.doc, id: NEW_ID(name), name, text: (r.notes || []).join(' '), parts: r.parts, ports: r.ports, variables: {}, goals: [], sweep: { start: written(sw.start, ''), stop: written(sw.stop, ''), points: sw.points || 201 } }; ui.sel = ''; ui.f = 0; ui.id = ''; ui.mine = false; });
  ui.tab = 'sim'; page(); $('rfd-pick').value = ''; toast(`${name}: now the design. Undo brings the old one back.`);
}
/** Puts a matching network between a port and the circuit. */
function insert(parts, at) {
  const d = ui.doc, port = d.ports[at];
  change(() => {
    const old = port.node, mid = fresh(), names = {}, map = new Map([['0', '0'], ['in', old], ['out', mid]]);
    for (const q of d.parts) q.nodes = q.nodes.map((n) => (n === old ? mid : n));
    for (const p of parts) { const id = freshId(`M${at + 1}${p.id.replace(/\d+$/, '')}`); names[p.id] = id; d.parts.push({ ...p, id, nodes: p.nodes.map((n) => { if (!map.has(n)) map.set(n, `${mid}_${n}`); return map.get(n); }) }); }
  });
  ui.tab = 'sim'; page(); toast(`The network is in front of port ${at + 1}`);
}
function toMatch(port, z, f) {
  ui.forms['synth:match'] = { ...(ui.forms['synth:match'] || {}), zs: String(ui.result.z[port]), zl: zWrite([z[0], -z[1]]), f: written(f, ''), port: String(port + 1) };
  ui.outs['synth:match'] = null; store('embeddynRf_synth', 'match'); ui.tab = 'synth'; page();
  $('rfd-page').querySelector('.go .primary')?.click();
}
const partsTable = (parts) => table(['part', 'type', 'nodes', 'values'], parts.map((p) => [p.id, ui.info.parts[p.type].title, p.nodes.join(' – '), Object.entries(p).filter(([k]) => !['id', 'type', 'nodes'].includes(k)).map(([k, v]) => `${k} ${v}`).join('  ')]));
const notes = (list) => (list || []).map((n) => h('p', { class: 'rfd-warn' }, n));
async function preview(r, out, name) {
  const fig = figure('Response', h('span', {}, key(COLORS[0]), ' S11'), h('span', {}, key(COLORS[1]), ' S21'));
  out.append(h('div', { class: 'go', style: 'display:flex;gap:6px' }, h('button', { class: 'primary', onclick: () => useDesign(r, name) }, 'Use as the design')), fig.e, ...notes(r.notes), card(r.order ? `Parts, order ${r.order}` : 'Parts', partsTable(r.parts)));
  try {
    const s = await api('rfdesign/run', { doc: { ...ui.doc, variables: {}, goals: [], parts: r.parts, ports: r.ports, sweep: r.sweep } });
    plot(fig.canvas, { series: ['s11', 's21', ...Object.keys(s.s).filter((k) => /^s[3-8]1$/.test(k))].map((k, i) => ({ x: s.f, y: dbOf(s.s[k]), color: COLORS[i], name: k.toUpperCase() })), ylo: -100 });
  } catch (error) { out.append(h('p', { class: 'rfd-warn' }, error.message)); }
}
const board = () => ({ substrate: ui.doc.substrate });
const mm = (v) => (v == null ? '–' : `${num(v * 1e3, 3)} mm`);
function synthPage() {
  const wide = (v) => v.band === 'bandpass' || v.band === 'bandstop', lump = (v) => v.kind === 'lumped', two = (v) => (lump(v) ? wide(v) : v.kind !== 'stepped');
  tools('synth', {
    filter: { title: 'Filter', text: 'Lumped filters of every band, and three kinds made of lines.', fields: [
      { name: 'kind', label: 'Made of', value: 'lumped', options: [['lumped', 'coils and capacitors'], ['stepped', 'stepped-impedance lines (low-pass)'], ['coupled', 'edge-coupled lines (band-pass)'], ['stubs', 'quarter-wave stubs (band-pass)']] },
      { name: 'band', label: 'Band', value: 'lowpass', options: [['lowpass', 'low-pass'], ['highpass', 'high-pass'], ['bandpass', 'band-pass'], ['bandstop', 'band-stop']], when: lump },
      { name: 'shape', label: 'Shape', value: 'chebyshev', options: [['butterworth', 'Butterworth'], ['chebyshev', 'Chebyshev'], ['bessel', 'Bessel'], ['elliptic', 'elliptic (low- and high-pass)']] },
      { name: 'f1', label: 'Passband edge', value: '1G', unit: 'Hz' }, { name: 'f2', label: 'Upper edge', value: '1.2G', unit: 'Hz', when: two },
      { name: 'ripple', label: 'Ripple', value: 0.1, unit: 'dB', when: (v) => ['chebyshev', 'elliptic'].includes(v.shape) },
      { name: 'order', label: 'Order', value: '', hint: 'from the stop frequency' }, { name: 'stop_f', label: 'Stop frequency', value: '2G', unit: 'Hz', text: 'Used when the order is empty' }, { name: 'stop', label: 'Attenuation there', value: 40, unit: 'dB', text: 'Also the stopband floor of an elliptic filter' },
      { name: 'z0', label: 'Impedance', value: 50, unit: 'Ω' }, { name: 'first', label: 'Begins with', value: 'shunt', options: [['shunt', 'a part to ground'], ['series', 'a part in line']], when: lump },
      { name: 'series', label: 'Values', value: '', options: [['', 'exact'], 'E12', 'E24', 'E96'], when: lump }, { name: 'ql', label: 'Q of the coils', value: '', hint: 'no loss', when: lump }, { name: 'qc', label: 'Q of the capacitors', value: '', hint: 'no loss', when: lump },
      { name: 'microstrip', label: 'As microstrip', check: true, value: true, when: (v) => ['coupled', 'stubs'].includes(v.kind) }],
    run: (v) => tool('filter', { ...v, ...board(), series: lump(v) ? v.series : '' }), show: (r, out, v) => preview(r, out, `${lump(v) ? { lowpass: 'Low-pass', highpass: 'High-pass', bandpass: 'Band-pass', bandstop: 'Band-stop' }[v.band] : v.kind === 'stepped' ? 'Stepped low-pass' : v.kind === 'coupled' ? 'Edge-coupled band-pass' : 'Stub band-pass'} ${v.f1}`) },
    match: { title: 'Impedance matching', text: 'Every simple network between a source and a load, the widest band first. The load is what the network ends in: the impedance into a port of the design, say.', fields: [
      { name: 'zs', label: 'Source', value: '50', unit: 'Ω', text: '25-j10' }, { name: 'zl', label: 'Load', value: '10+j15', unit: 'Ω' }, { name: 'f', label: 'Frequency', value: '2.4G', unit: 'Hz' }, { name: 'q', label: 'Q of Pi and T', value: 3, text: 'Higher is narrower; 0 leaves them out' },
      { name: 'series', label: 'Values', value: '', options: [['', 'exact'], 'E12', 'E24', 'E96'] }, { name: 'port', label: 'In front of port', value: '1' }], run: (v) => tool('match', v), show: (r, out, v) => {
      const fig = figure('Return loss', ...r.networks.slice(0, 8).map((n, i) => h('span', {}, key(COLORS[i % 8]), ` ${i + 1}`)));
      out.append(fig.e, card('Networks', table(['', 'network', 'parts, from the source', 'at f', '10 dB band', ''], r.networks.map((n, i) => [String(i + 1), n.name, n.values, `${num(-n.return_loss_db, 1)} dB`, n.bandwidth ? `${num(100 * n.bandwidth, 0)} %` : '–', h('button', { onclick: () => { const at = Number(v.port) - 1; if (!ui.doc.ports[at]) return toast(`The design has no port ${v.port}`, true); insert(n.parts, at); } }, `Put at port ${v.port}`)]))));
      plot(fig.canvas, { series: r.networks.slice(0, 8).map((n, i) => ({ x: r.f, y: n.curve, color: COLORS[i % 8], name: `${i + 1}` })), ylo: -50 }); } },
    line: { title: 'Line calculator', text: 'Leave the impedance empty to get it from the width.', fields: [
      { name: 'kind', label: 'Line', value: 'microstrip', options: ['microstrip', ['coupled', 'coupled microstrip'], 'stripline', ['cpwg', 'coplanar over ground'], ['cpw', 'coplanar'], ['coax', 'coaxial (board εr)'], ['waveguide', 'rectangular waveguide']] },
      { name: 'z', label: 'Impedance', value: 50, unit: 'Ω', when: (v) => ['microstrip', 'stripline', 'cpwg', 'cpw'].includes(v.kind) }, { name: 'ze', label: 'Even impedance', value: '', unit: 'Ω', when: (v) => v.kind === 'coupled' }, { name: 'zo', label: 'Odd impedance', value: '', unit: 'Ω', when: (v) => v.kind === 'coupled', text: 'Half the differential impedance' },
      { name: 'w', label: 'Width', value: '1mm', unit: 'm', text: 'Coaxial: inner diameter. Waveguide: wide side' }, { name: 'b', label: 'Shield, height', value: '3mm', unit: 'm', when: (v) => ['coax', 'waveguide'].includes(v.kind) }, { name: 'gap', label: 'Gap', value: '0.2mm', unit: 'm', when: (v) => ['coupled', 'cpwg', 'cpw'].includes(v.kind) },
      { name: 'f', label: 'Frequency', value: '2.4G', unit: 'Hz' }, { name: 'deg', label: 'Electrical length', value: 90, unit: '°' }], run: (v) => tool('line', { ...v, ...board() }), show: (r, out) => out.append(card('Line', rows([
      ['Width', mm(r.w)], r.gap != null && ['Gap', mm(r.gap)], r.z != null && ['Impedance', `${num(r.z)} Ω`], r.ze != null && ['Even, odd', `${num(r.ze)} Ω, ${num(r.zo)} Ω`], r.zdiff != null && ['Differential, common', `${num(r.zdiff)} Ω, ${num(r.zcommon)} Ω`], r.coupling_db != null && ['Coupling', `${num(r.coupling_db, 1)} dB`],
      r.eeff != null && ['Effective εr', num(r.eeff, 3)], r.loss_db_per_m != null && ['Loss', `${num(r.loss_db_per_m / 100, 4)} dB/cm`], r.length != null && ['Length', mm(r.length)], r.quarter != null && ['Quarter wave', mm(r.quarter)], r.delay_ps_per_mm != null && ['Delay', `${num(r.delay_ps_per_mm, 3)} ps/mm`],
      r.cutoff_hz != null && ['Cut-off, next mode', `${eng(r.cutoff_hz, 'Hz')}, ${eng(r.next_mode_hz, 'Hz')}`], r.guide_wavelength != null && ['Wavelength inside', mm(r.guide_wavelength)], r.z_te != null && ['Wave impedance', `${num(r.z_te, 1)} Ω`]])), h('p', { class: 'rfd-note' }, 'Closed formulas, good to a few percent. The board comes from the left side.')) },
    passive: { title: 'Dividers, couplers, pads', text: 'Ideal parts; “Lines to microstrip” then makes them real.', fields: [{ name: 'kind', label: 'Kind', value: 'wilkinson', options: [['wilkinson', 'Wilkinson divider'], ['branchline', 'branch-line coupler, 3 dB 90°'], ['ratrace', 'rat-race, 3 dB 180°'], ['coupler', 'coupled-line coupler'], ['pi_pad', 'attenuator, Pi'], ['t_pad', 'attenuator, T']] },
      { name: 'f', label: 'Frequency', value: '2.4G', unit: 'Hz', when: (v) => !v.kind.endsWith('pad') }, { name: 'value', label: 'Coupling, loss', value: 10, unit: 'dB', when: (v) => /pad|coupler/.test(v.kind) }, { name: 'z0', label: 'Impedance', value: 50, unit: 'Ω' }], run: (v) => tool('passive', v), show: (r, out, v) => preview(r, out, `${v.kind.replace('_', ' ')} ${v.f}`) },
    transformer: { title: 'Quarter-wave transformer', text: 'Sections between two resistances: maximally flat, or wider with a small reflection.', fields: [{ name: 'z1', label: 'From', value: 50, unit: 'Ω' }, { name: 'z2', label: 'To', value: 100, unit: 'Ω' }, { name: 'f', label: 'Centre', value: '2.4G', unit: 'Hz' }, { name: 'sections', label: 'Sections', value: 3 }, { name: 'ripple', label: 'Largest reflection', value: '', hint: 'maximally flat', text: '0.05, say' }], run: (v) => tool('transformer', v), show: (r, out, v) => preview(r, out, `Transformer ${v.z1} to ${v.z2} ohm`) },
  });
}

// -- large signals ----------------------------------------------------------------------------------------------------------------------------------
const io = [{ name: 'source', label: 'Source port', value: 1 }, { name: 'load', label: 'Load port', value: 2 }];
const spectrumTable = (list) => card('Spectrum', table(['f', 'mix', 'dBm'], list.filter((s) => s.dbm > -150).slice(0, 30).map((s) => [eng(s.f, 'Hz', 6), s.mix.join(', '), num(s.dbm, 1)])));
function powerPage() {
  const mid = written(ui.f || 1e9, '');
  tools('power', {
    sweep: { title: 'Power sweep, two tones', text: 'Harmonic balance with the design’s diodes and transistors.', go: 'Run', fields: [{ name: 'f', label: 'Frequency', value: mid, unit: 'Hz' }, { name: 'from', label: 'From', value: -20, unit: 'dBm' }, { name: 'to', label: 'To', value: 15, unit: 'dBm' }, { name: 'step', label: 'Step', value: 1, unit: 'dB' }, { name: 'order', label: 'Harmonics', value: 7 }, ...io,
      { name: 'tones', label: 'Two tones too', check: true, value: true }, { name: 'spacing', label: 'Spacing', value: '1M', unit: 'Hz', when: (v) => v.tones }, { name: 'tone_dbm', label: 'Each tone', value: -10, unit: 'dBm', when: (v) => v.tones }], run: (v) => act('power', v), show: (r, out) => {
      const x = r.rows.map((p) => p.pin), a = figure('Output power and gain', ...['Pout', 'gain', 'PAE'].map((t, i) => h('span', {}, key(COLORS[i]), ` ${t}`))), names = Object.keys(r.waves), b = figure('Voltages at the highest power', ...names.map((n, i) => h('span', {}, key(COLORS[i]), ` ${n}`))), t = r.two_tone;
      out.append(h('div', { class: 'rfd-pair' }, a.e, b.e), h('div', { class: 'rfd-cards' }, card('Compression', rows([['Gain', `${num(r.gain)} dB`], ['1 dB compression', r.p1db ? `${num(r.p1db.pin, 1)} dBm in, ${num(r.p1db.pout, 1)} dBm out` : 'not reached'], ['Highest output', `${num(Math.max(...r.rows.map((p) => p.pout)), 1)} dBm`], r.rows.some((p) => p.pae != null) && ['Highest PAE', `${num(Math.max(...r.rows.map((p) => p.pae ?? -999)), 1)} %`],
        ['Phase shift', `${num(r.rows.at(-1).phase - r.rows[0].phase, 1)}°`], r.rows.at(-1).h2 != null && ['Harmonics at the top', `${num(r.rows.at(-1).h2 - r.rows.at(-1).pout, 1)}, ${num(r.rows.at(-1).h3 - r.rows.at(-1).pout, 1)} dBc`]])), t && card('Two tones', rows([['Each tone out', `${num(t.tone_dbm, 1)} dBm`], ['IM3', `${num(t.im3_dbc, 1)} dBc`], t.im5_dbc != null && ['IM5', `${num(t.im5_dbc, 1)} dBc`], ['OIP3', `${num(t.oip3, 1)} dBm`], ['IIP3', `${num(t.iip3, 1)} dBm`]])), spectrumTable(r.spectrum)), ...notes(r.warnings));
      plot(a.canvas, { xunit: 'dBm', xname: 'available input power, dBm', ylabel: 'dBm, dB', y2label: '%', series: [{ x, y: r.rows.map((p) => p.pout), color: COLORS[0], name: 'Pout dBm' }, { x, y: r.rows.map((p) => p.gain), color: COLORS[1], name: 'gain dB' }, ...(r.rows.some((p) => p.pae != null) ? [{ x, y: r.rows.map((p) => (p.pae == null ? null : Math.max(p.pae, 0))), color: COLORS[2], name: 'PAE %', right: true }] : [])] });
      plot(b.canvas, { xunit: '°', xname: 'phase, °', ylabel: 'V', series: names.map((n, i) => ({ x: r.waves[n].phase_deg, y: r.waves[n].v, color: COLORS[i], name: n })) }); } },
    pull: { title: 'Load pull, source pull', text: 'One harmonic balance for every termination on a grid; the lines join equal results.', go: 'Run', fields: [{ name: 'f', label: 'Frequency', value: mid, unit: 'Hz' }, { name: 'pin', label: 'Drive', value: 10, unit: 'dBm' }, { name: 'side', label: 'Vary the', value: 'load', options: ['load', 'source'] }, { name: 'rings', label: 'Grid', value: 15 }, { name: 'radius', label: 'Radius', value: 0.9 }, { name: 'z2', label: '2nd harmonic', value: '', unit: 'Ω', hint: 'port impedance', text: '0 is a short' }, { name: 'z3', label: '3rd harmonic', value: '', unit: 'Ω', hint: 'port impedance' }, ...io], run: (v) => act('loadpull', v), show: (r, out) => {
      const units = { pout: 'dBm', gain: 'dB', pae: '%' }, title = { pout: 'Output power', gain: 'Gain', pae: 'Efficiency (PAE)' }, shown = ['pout', 'pae'].filter((k) => r.contours[k]);
      const figs = shown.map((k) => [k, figure(title[k], ...r.contours[k].map((c, i) => h('span', {}, key(COLORS[i]), ` ${num(c.level, 1)}`)))]);
      out.append(h('div', { class: 'rfd-pair' }, ...figs.map(([, f]) => f.e)), card('Best terminations', table(['', 'value', r.side, ''], Object.entries(r.best).map(([k, b]) => [title[k], `${num(b.value)} ${units[k]}`, zText(b.z), h('button', { onclick: () => toMatch(r.side === 'load' ? Number(ui.forms['power:pull'].load) - 1 : Number(ui.forms['power:pull'].source) - 1, b.z, r.f) }, 'Match to it…')]))), r.failed ? h('p', { class: 'rfd-warn' }, `${r.failed} terminations did not converge`) : '', ...notes(r.warnings));
      for (const [k, f] of figs) smith(f.canvas, { z0: r.z0, contours: r.contours[k].map((c, i) => ({ lines: c.lines, color: COLORS[i], wide: i === 0 })), points: [{ g: r.best[k].gamma, color: '#4caf6a', name: num(r.best[k].value, 1) }] }); } },
    mixer: { title: 'Mixer', text: 'A design with three ports: LO, RF and IF.', go: 'Run', fields: [{ name: 'lo', label: 'LO', value: '2.3G', unit: 'Hz' }, { name: 'rf', label: 'RF', value: '2.4G', unit: 'Hz' }, { name: 'lo_dbm', label: 'LO power', value: 7, unit: 'dBm' }, { name: 'rf_dbm', label: 'RF power', value: -30, unit: 'dBm' }, { name: 'order', label: 'Order', value: 7 }, { name: 'lo_port', label: 'LO port', value: 1 }, { name: 'rf_port', label: 'RF port', value: 2 }, { name: 'if_port', label: 'IF port', value: 3 }], run: (v) => act('mixer', v),
      show: (r, out) => out.append(h('div', { class: 'rfd-cards' }, card('Conversion', rows([['Difference', `${eng(r.if_down, 'Hz')}: ${num(r.gain_down, 1)} dB`], ['Sum', `${eng(r.if_up, 'Hz')}: ${num(r.gain_up, 1)} dB`], ['LO at the IF port', `${num(r.lo_to_if, 1)} dB`], ['RF at the IF port', `${num(r.rf_to_if, 1)} dB`], ['LO at the RF port', `${num(r.lo_to_rf, 1)} dB`]])), spectrumTable(r.spectrum))) },
  });
}

// -- yield ---------------------------------------------------------------------------------------------------------------------------------------------
async function optimise(e) {
  const b = e.currentTarget; b.disabled = true;
  try {
    const r = await act('optimise', { effort: 2 }), met = r.goals.every((g) => g.met);
    change(() => { for (const [k, v] of Object.entries(r.variables)) ui.doc.variables[k].value = v; });
    toast(`${met ? `Every goal is met${r.margin ? `, with ${num(100 * r.margin, 0)} % to spare` : ''}` : `${r.goals.filter((g) => !g.met).length} of ${r.goals.length} goals are still missed`} after ${r.runs} circuits${r.at_limit.length ? `. At its limit: ${r.at_limit.join(', ')}` : ''}`, !met);
  } catch (error) { toast(error.message, true); } finally { b.disabled = false; }
}
function yieldPage() {
  const d = ui.doc, t = (d.tolerance ||= {});
  tools('yield', {
    monte: { title: 'Yield', text: 'Circuits with random parts and boards, against the goals. A part’s own tolerance, set at the part, goes before these.', empty: 'Press Run to build some hundred circuits.', form: (show) => h('div', { class: 'rfd-form' },
      ...[['R', 'Resistors', '%'], ['L', 'Coils', '%'], ['C', 'Capacitors', '%'], ['er', 'Board εr', '%'], ['h', 'Board height', '%'], ['etch_um', 'Line width', 'µm']].map(([k, n, u]) => row(n, field(t[k], (v) => { if (v) t[k] = v; else delete t[k]; }, { placeholder: '0' }), `± ${u}`)),
      row('Distribution', h('select', { onchange: (e) => change(() => { d.distribution = e.target.value; }) }, ...[['normal', 'normal, ± is 3σ'], ['uniform', 'uniform']].map(([k, n]) => h('option', { value: k, selected: (d.distribution || 'normal') === k }, n)))),
      form('yield:monte', [{ name: 'runs', label: 'Circuits', value: 300 }, { name: 'plot', label: 'Curves', value: 's21_db', options: ['s21_db', 's11_db', 's22_db', 'nf_db'] }], [['Run', async (v) => show(await act('yield', v)), true]])),
    show: (r, out) => {
      const f = figure(`${r.curves.length} of ${r.runs} circuits`);
      out.append(f.e, h('div', { class: 'rfd-cards' }, r.yield != null ? card('Yield', rows([['Good circuits', `${num(100 * r.yield, 1)} %`], ['95 % sure between', `${num(100 * r.interval[0], 1)} and ${num(100 * r.interval[1], 1)} %`]]), table(['goal', '', 'met by'], r.goals.map((g) => [g.measure, `${g.op} ${g.value}, ${eng(g.from, 'Hz', 3)}–${eng(g.to, 'Hz', 3)}`, `${num(100 * g.yield, 1)} %`]))) : card('Yield', h('p', { class: 'rfd-note' }, 'The design has no goals, so there is nothing to pass or fail.')),
        r.culprits && card('The failures go with', table(['part', 'correlation'], r.culprits.map((c) => [c.part, num(c.correlation)])))));
      plot(f.canvas, { ylo: -100, series: r.curves.map((y) => ({ x: r.f, y, color: COLORS[1], faint: true })), limits: r.goals.filter((g) => g.measure === r.plot).map((g) => ({ ...g, met: g.yield > .99 })) }); } },
    sense: { title: 'Sensitivity', text: 'How much a quantity moves when one value rises by 1 %.', fields: [{ name: 'measure', label: 'Quantity', value: 's21_db' }, { name: 'f', label: 'Frequency', value: written(ui.f || 1e9, ''), unit: 'Hz' }], run: (v) => act('sensitivity', v), show: (r, out) => out.append(card('For 1 % more', table(['part', 'value', 'change'], r.rows.slice(0, 40).map((x) => [x.part, x.value, x.change.toPrecision(3)])))) },
  });
}

// -- layout and files -------------------------------------------------------------------------------------------------------------------------------------
async function layoutPage() {
  const host = $('rfd-page'), out = h('div', { class: 'rfd-out' });
  const file = (format, name, title) => h('button', { title, onclick: async () => { try { const r = await act('export', { format }); const a = h('a', { href: URL.createObjectURL(new Blob([r.text])), download: r.file }); a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 1000); toast(`${r.file}${r.notes.length ? `: ${r.notes[0]}` : ''}`); } catch (error) { toast(error.message, true); } } }, name);
  host.replaceChildren(h('div', { class: 'rfd-split' }, h('div', { class: 'rfd-form' }, h('h3', {}, 'The circuit'), h('div', { class: 'go' }, file('touchstone', 'Touchstone', 'S-parameters over the sweep'), file('spice', 'SPICE', 'Netlist with an AC analysis; lines are lossless')),
    h('h3', {}, 'The copper'), h('div', { class: 'go' }, file('kicad', 'KiCad footprint', 'Copper, ports as pads, vias'), file('dxf', 'DXF', 'Millimetres'), file('gerber', 'Gerber', 'Top copper, RS-274X'), file('drill', 'Drill file', 'Vias, Excellon')),
    h('h3', {}, 'Field simulation'), h('div', { class: 'go' }, h('button', { class: 'primary', title: 'The copper as a CAD design with an antenna study in SolidCraft', onclick: () => { localStorage.setItem('embeddynRffSource', 'layout'); mode('field'); } }, '3-D field study…'), file('openems', 'openEMS model', 'A Python script that solves the copper and writes a Touchstone file')), h('p', { class: 'rfd-note' }, 'The circuit model leaves out steps, junctions and the coupling between neighbours. The 3-D field study includes them and shows both answers together. The openEMS model does the same with a program of its own: lay its file over the curves with “Compare with a file…”.')), out));
  try {
    const r = await act('layout', {}), [x0, y0, x1, y1] = r.box, pad = Math.max(x1 - x0, y1 - y0) * .06 + 1e-3, k = 1e3, NS = 'http://www.w3.org/2000/svg';
    const svg = document.createElementNS(NS, 'svg'); svg.setAttribute('class', 'rfd-copper'); svg.setAttribute('viewBox', `${(x0 - pad) * k} ${(-y1 - pad) * k} ${(x1 - x0 + 2 * pad) * k} ${(y1 - y0 + 2 * pad) * k}`);
    const put = (tag, attrs, name) => { const e = document.createElementNS(NS, tag); for (const [a, v] of Object.entries(attrs)) e.setAttribute(a, v); if (name) { const t = document.createElementNS(NS, 'title'); t.textContent = name; e.append(t); } svg.append(e); };
    for (const s of r.shapes) put('polygon', { points: s.points.map(([x, y]) => `${x * k},${-y * k}`).join(' ') }, s.part);
    for (const v of r.vias) put('circle', { cx: v.x * k, cy: -v.y * k, r: v.d * k / 2, 'stroke-width': .1 }, 'via');
    for (const p of r.ports) put('circle', { cx: p.x * k, cy: -p.y * k, r: Math.max(p.w * k / 3, .2), style: 'fill:var(--accent2);stroke:none' }, `port ${p.n}`);
    out.replaceChildren(svg, h('p', { class: 'rfd-note' }, `${num((x1 - x0) * k, 1)} × ${num((y1 - y0) * k, 1)} mm, ${r.vias.length} vias. Blue: the ports.`), ...notes(r.notes));
  } catch (error) { out.replaceChildren(h('p', { class: 'empty-state' }, error.message)); }
}

// -- radio systems -------------------------------------------------------------------------------------------------------------------------------------------
const CHAIN = () => ({ pin: -90, bw: '1M', snr: 10, stages: [{ name: 'filter', gain: -1.5 }, { name: 'LNA', gain: 15, nf: 1.2, oip3: 20, op1db: 8 }, { name: 'mixer', gain: -7, nf: 7.5, oip3: 8 }, { name: 'IF amplifier', gain: 30, nf: 4, oip3: 30, op1db: 18 }] });
function budgetForm(show) {
  const clean = ui.saved === text(), b = (ui.doc.budget ||= CHAIN());
  if (clean) ui.saved = text();                                          // the example chain is not a change
  const e = h('div', { class: 'rfd-form' });
  const put = (o, k, cls) => h('input', { class: cls || '', value: o[k] ?? '', oninput: (x) => { if (x.target.value.trim()) o[k] = x.target.value.trim(); else delete o[k]; bar(); } });
  const view = () => e.replaceChildren(h('div', { style: 'overflow-x:auto;padding:6px' }, h('table', { class: 'rfd-table' }, h('tr', {}, ...['stage', 'gain dB', 'NF dB', 'OIP3', 'OP1dB', 'BW Hz', ''].map((n) => h('th', {}, n))),
    ...b.stages.map((s, i) => h('tr', {}, ...['name', 'gain', 'nf', 'oip3', 'op1db', 'bw'].map((k) => h('td', {}, put(s, k, k))), h('td', {}, h('button', { class: 'x', title: 'Remove', onclick: () => { b.stages.splice(i, 1); view(); } }, '×')))))),
  ...[['pin', 'Input', 'dBm'], ['bw', 'Bandwidth', 'Hz'], ['snr', 'SNR needed', 'dB']].map(([k, n, u]) => row(n, put(b, k), u)),
  h('div', { class: 'go' }, h('button', { onclick: () => { b.stages.push({ name: 'stage', gain: 0 }); view(); } }, '+ Stage'), h('button', { title: 'This design’s gain and noise figure at the marked frequency', onclick: () => { const c = ui.result?.circles; if (!c) return toast('The design needs two ports', true); b.stages.push({ name: ui.doc.name, gain: num(c.gt_db), nf: num(c.nf_db ?? Math.max(-c.gt_db, 0)) }); view(); } }, '+ This design'),
    h('button', { class: 'primary', onclick: async () => { try { show(await tool('budget', b)); } catch (error) { toast(error.message, true); } } }, 'Calculate')));
  view();
  return e;
}
const F = (name, label, value, unit = '', more = {}) => ({ name, label, value, unit, ...more });
function systemPage() {
  tools('system', {
    budget: { title: 'Cascade budget', text: 'Gain, noise, compression and intercept point through a chain. Empty noise figure: the stage’s own loss. Kept with the design.', form: budgetForm, show: (r, out) => {
      const x = [0, ...r.rows.map((_, i) => i + 1)], f = figure('Through the chain', h('span', {}, key(COLORS[0]), ' signal'), h('span', {}, key(COLORS[1]), ' noise')), pin = parse(ui.doc.budget.pin);
      out.append(f.e, h('div', { class: 'rfd-cards' }, card('Whole chain', rows([['Gain', `${num(r.gain)} dB`], ['Noise figure', `${num(r.nf)} dB`], ['Noise floor', `${num(r.noise_floor, 1)} dBm`], ['Sensitivity', `${num(r.sensitivity, 1)} dBm`], ['SNR', `${num(r.snr, 1)} dB`], r.iip3 != null && ['IIP3, OIP3', `${num(r.iip3, 1)}, ${num(r.oip3, 1)} dBm`], r.ip1db != null && ['Input P1dB', `${num(r.ip1db, 1)} dBm`], r.sfdr != null && ['Spurious-free range', `${num(r.sfdr, 1)} dB`]]))),
        card('After each stage', table(['stage', 'gain', 'NF', 'signal', 'noise', 'SNR', 'IIP3', 'IP1dB'], r.rows.map((s) => [s.name, num(s.gain, 1), num(s.nf), num(s.pout, 1), num(s.noise, 1), num(s.snr, 1), num(s.iip3, 1), num(s.ip1db, 1)]))), ...notes(r.warnings));
      plot(f.canvas, { xunit: '', xname: 'after stage', ylabel: 'dBm', series: [{ x, y: [pin, ...r.rows.map((s) => s.pout)], color: COLORS[0], name: 'signal' }, { x: x.slice(1), y: r.rows.map((s) => s.noise), color: COLORS[1], name: 'noise' }] }); } },
    spurs: { title: 'Mixer spurs', text: 'Which products m·RF ± n·LO fall into the IF band while both sweep.', fields: [F('rf_low', 'RF from', '2.4G', 'Hz'), F('rf_high', 'RF to', '2.4835G', 'Hz'), F('lo_low', 'LO from', '2.26G', 'Hz'), F('lo_high', 'LO to', '2.3435G', 'Hz'), F('if_low', 'IF from', '139M', 'Hz'), F('if_high', 'IF to', '141M', 'Hz'), F('order', 'Order up to', 7)], run: (v) => tool('spurs', v),
      show: (r, out) => out.append(card('In the IF band', table(['m·RF', 'n·LO', 'order', 'lands on'], r.products.map((p) => [p.m, p.n, p.order, `${eng(p.low, 'Hz', 5)} – ${eng(p.high, 'Hz', 5)}`]), (i) => (r.products[i].wanted ? 'want' : '')), h('p', { class: 'rfd-note' }, `Green is the wanted product. Image at mid-band: ${eng(r.image, 'Hz', 5)}.`))) },
    link: { title: 'Radio link', text: 'Free space, or a steeper path loss beyond a reference distance.', fields: [F('f', 'Frequency', '2.4G', 'Hz'), F('distance', 'Distance', 100, 'm'), F('ptx', 'Transmit power', 10, 'dBm'), F('gtx', 'Transmit antenna', 2, 'dBi'), F('grx', 'Receive antenna', 2, 'dBi'), F('losses', 'Other losses', 3, 'dB'), F('sensitivity', 'Sensitivity', -95, 'dBm'), F('fade', 'Fade margin', 10, 'dB'), F('exponent', 'Path exponent', 2.7, '', { text: '2 free space, 2.7 to 4 in towns and buildings' }), F('d0', 'beyond', 1, 'm')], run: (v) => tool('link', v),
      show: (r, out) => out.append(card('Link', rows([['Path loss', `${num(r.path_loss, 1)} dB`], ['Received', `${num(r.prx, 1)} dBm`], ['Margin after fading', `${num(r.margin, 1)} dB`], ['Range', `${eng(r.range, 'm', 3)}`], ['EIRP', `${num(r.eirp, 1)} dBm`]]))) },
    radar: { title: 'Radar', text: 'The radar equation for one target.', fields: [F('f', 'Frequency', '24G', 'Hz'), F('ptx', 'Peak power', 20, 'dBm'), F('gain', 'Antenna gain', 25, 'dBi'), F('rcs', 'Target', 1, 'm²'), F('distance', 'Distance', 100, 'm'), F('bw', 'Bandwidth', '100M', 'Hz'), F('nf', 'Noise figure', 8, 'dB'), F('losses', 'Losses', 3, 'dB'), F('pulses', 'Pulses added up', 1000, '', { text: 'Coherently; for FMCW the time-bandwidth product' }), F('snr', 'SNR needed', 13, 'dB'), F('prf', 'Pulse rate', '', 'Hz')], run: (v) => tool('radar', v),
      show: (r, out) => out.append(card('Radar', rows([['Echo', `${num(r.prx, 1)} dBm`], ['Noise', `${num(r.noise, 1)} dBm`], ['SNR', `${num(r.snr, 1)} dB`], ['Range', eng(r.range, 'm', 3)], ['Range resolution', eng(r.resolution, 'm', 3)], r.single_echo_unambiguous != null && ['Unambiguous range', eng(r.single_echo_unambiguous, 'm', 3)]]))) },
    signal: { title: 'Modulated signal', text: 'A modulated carrier through an amplifier: this design’s own compression, or a model.', go: 'Run', fields: [F('scheme', 'Modulation', '16qam', '', { options: ui.info.schemes }), F('rate', 'Symbol rate', '1M', 'Hz'), F('rolloff', 'Roll-off', 0.25, '', { when: (v) => !v.scheme.startsWith('ofdm') }), F('pin', 'Mean input', -10, 'dBm'), F('circuit', 'This design', false, '', { check: true }), F('f', 'Carrier', written(ui.f || 1e9, ''), 'Hz', { when: (v) => v.circuit }), F('gain', 'Gain', 15, 'dB', { when: (v) => !v.circuit }), F('op1db', 'Output P1dB', 10, 'dBm', { when: (v) => !v.circuit, hint: 'ideal' }), F('snr', 'Receiver SNR', '', 'dB', { hint: 'no noise' }), F('spacing', 'Channel spacing', '', 'Hz', { hint: '1.2 × occupied' })], run: (v) => act('modulated', v), show: (r, out) => {
      const a = figure('Spectrum'), b = figure('Constellation'), m = 1.25 * Math.max(...r.points.map((p) => Math.max(Math.abs(p[0]), Math.abs(p[1]))));
      out.append(h('div', { class: 'rfd-pair' }, a.e, b.e), h('div', { class: 'rfd-cards' }, card('Signal', rows([['Output', `${num(r.pout)} dBm`], ['Peak to average', `${num(r.papr, 1)} dB`], ['EVM', `${num(r.evm_percent)} % (${num(r.evm_db, 1)} dB)`], ['of it, the amplifier', `${num(r.evm_amplifier_percent)} %`], r.acpr && ['Adjacent channels', `${num(r.acpr.low, 1)}, ${num(r.acpr.high, 1)} dBc`], ['Bit errors', `${r.errors} of ${r.bits}`]]), r.beyond_curve > 0 ? h('p', { class: 'rfd-warn' }, `${num(100 * r.beyond_curve, 1)} % of the samples lie beyond the simulated powers`) : '')), h('p', { class: 'rfd-note' }, 'The amplifier has no memory: bias and matching that change within the signal’s bandwidth are not in it.'));
      plot(a.canvas, { ylabel: 'dBm per bin', series: [{ x: r.spectrum.f, y: r.spectrum.dbm, color: COLORS[1], name: 'dBm' }], ylo: Math.max(...r.spectrum.dbm) - 100 }); dots(b.canvas, r.points, m); } },
    array: { title: 'Phased array', text: 'Pattern and directivity of a flat array; spacing in wavelengths. Elements do not couple.', fields: [F('nx', 'Elements across', 8), F('ny', 'Elements up', 1), F('dx', 'Spacing across', 0.5, 'λ'), F('dy', 'Spacing up', 0.5, 'λ'), F('theta', 'Steer to', 0, '°'), F('phi', 'in the plane', 0, '°'), F('taper', 'Taper', 'uniform', '', { options: ['uniform', 'cosine', 'chebyshev', 'taylor'] }), F('sidelobe', 'Side lobes', 25, 'dB', { when: (v) => ['chebyshev', 'taylor'].includes(v.taper) }), F('bits', 'Phase shifter bits', '', '', { hint: 'exact' }), F('failed', 'Failed elements', 0, '%'), F('element', 'Element cos^q', 1, '', { text: '0: equal in all directions' })], run: (v) => tool('array', v), show: (r, out) => {
      const f = figure('Pattern in the steering plane');
      out.append(f.e, h('div', { class: 'rfd-cards' }, card('Array', rows([['Directivity', `${num(r.directivity_db, 1)} dBi`], ['Beam', `${num(r.peak_theta, 1)}°, ${num(r.beam_width, 1)}° wide`], ['Highest side lobe', r.sidelobe_db == null ? '–' : `${num(r.sidelobe_db, 1)} dB`], ['Taper efficiency', `${num(100 * r.taper_efficiency, 0)} %`], ['Grating lobes', r.grating.length ? r.grating.slice(0, 4).map((g) => `${num(g.theta, 0)}° in ${num(g.phi, 0)}°`).join('; ') : 'none']]))));
      plot(f.canvas, { xunit: '°', xname: 'θ, °', ylo: -60, series: [{ x: r.theta, y: r.db, color: COLORS[0], name: 'dB' }] }); } },
  });
}
function dots(canvas, points, m) {
  const r = canvas.getBoundingClientRect(), k = devicePixelRatio || 1, g = canvas.getContext('2d'), s = Math.min(r.width, r.height) / 2;
  canvas.width = r.width * k; canvas.height = r.height * k; g.scale(k, k); g.fillStyle = COLORS[1]; g.globalAlpha = .55;
  for (const [x, y] of points) g.fillRect(r.width / 2 + x / m * s - 1, r.height / 2 - y / m * s - 1, 2, 2);
}

// -- files --------------------------------------------------------------------------------------------------------------------------------------------------------
function picker() {
  const list = ui.info.designs;
  $('rfd-pick').replaceChildren(h('option', { value: '' }, ui.id ? 'new design' : `${ui.doc?.name || 'new design'} (new)`), ...[[true, 'Yours'], [false, 'Examples']].map(([m, t]) => h('optgroup', { label: t }, ...list.filter((x) => x.mine === m).map((x) => h('option', { value: x.id, disabled: !!x.error, title: x.error || x.file }, x.name)))));
  $('rfd-pick').value = ui.id;
}
async function leave() { remember(); return ui.saved === text() || await askSure('This design has changes that are not saved. Leave them?', { ok: 'Leave them' }); }
async function load(id) {
  if (id) { const r = await api(`rfdesign?id=${encodeURIComponent(id)}`); ui.doc = r.doc; ui.mine = r.mine; ui.id = id; } else { ui.doc = blank(); ui.mine = false; ui.id = ''; }
  for (const k of ['parts', 'ports', 'goals']) ui.doc[k] ||= [];
  ui.doc.sweep ||= {}; ui.doc.substrate ||= {}; ui.doc.z0 ??= 50;
  if (!id) ui.doc.tolerance = {}; ui.doc.tolerance ||= {};
  store('embeddynRfDesign', id); Object.assign(ui, { past: [], future: [], sel: '', f: 0, result: null, compare: null, outs: {}, forms: {}, error: '' }); before = '';
  ui.saved = text(); picker(); all();
}
async function save(as) {
  remember();
  let id = ui.doc.id;
  if (as || !ui.mine) { const got = await askFields({ title: 'Save the RF design', ok: 'Save', fields: [{ name: 'name', label: 'Name', value: ui.doc.name || '' }, { name: 'id', label: 'Id (small letters, digits, _)', value: as ? `${ui.doc.id}_2` : ui.doc.id }] }); if (!got) return; id = got.id.trim(); ui.doc.name = got.name; }
  ui.doc.id = id;
  try {
    let r = await api('rfdesign/save', { doc: ui.doc, replace: ui.mine && id === ui.id });
    if (r.exists) { if (!await askSure(`${id} exists already. Replace it?`, { ok: 'Replace' })) return; r = await api('rfdesign/save', { doc: ui.doc, replace: true }); }
    ui.info.designs = r.designs; ui.id = r.id; ui.mine = true; ui.saved = text(); store('embeddynRfDesign', r.id); picker(); bar(); side(); toast(`Saved ${r.saved}`);
  } catch (error) { toast(error.message, true); }
}
async function open() {
  if (ui.opened) { page(); return; }
  ui.opened = true;
  try {
    ui.info = await api('rfdesigns');
    ui.tab = TABS[store('embeddynRfTab')] ? store('embeddynRfTab') : 'sim';
    const last = store('embeddynRfDesign'), known = ui.info.designs.filter((x) => !x.error);
    await load((known.find((x) => x.id === last) || known.find((x) => x.id === 'lna_2g4') || known[0])?.id || '');
  } catch (error) { ui.opened = false; toast(error.message, true); }
}
async function layOver(name, body) { ui.compare = await api('rfdesign/tool', { tool: 'file', args: { name, text: body } }); page(); }
/** The 3-D field page: it needs the open design for its layout. */
async function fieldStudies() {
  if (!ui.doc) await open();
  openField({ h, form, figure, card, rows, table, api, doc: () => ui.doc, setTemperature: (t) => change(() => { ui.doc.temperature = Number(t.toFixed(1)); }),
    compare: async (name, text) => { mode('design'); ui.tab = 'sim'; await layOver(name, text); } });
}
function mode(m) {
  if ($('ws-rf').dataset.mode === 'field' && m !== 'field') leaveField();
  $('ws-rf').dataset.mode = m; store('embeddynRfMode', m);
  for (const b of $('rfd-mode').children) { b.classList.toggle('active', b.dataset.mode === m); b.setAttribute('aria-selected', b.dataset.mode === m); }
  if (m === 'design') open(); else if (m === 'field') fieldStudies(); else window.dispatchEvent(new Event('resize'));
}
function init() {
  $('rfd-mode').onclick = (e) => { if (e.target.dataset.mode) mode(e.target.dataset.mode); };
  $('rfd-pick').onchange = async (e) => { const id = e.target.value; if (await leave()) load(id).catch((error) => toast(error.message, true)); else picker(); };
  $('rfd-new').onclick = async () => { if (await leave()) load(''); };
  $('rfd-save').onclick = () => save(false); $('rfd-saveas').onclick = () => save(true);
  $('rfd-undo').onclick = () => step(ui.past, ui.future); $('rfd-redo').onclick = () => step(ui.future, ui.past);
  $('rfd-delete').onclick = async () => { if (!await askSure(`Delete the design ${ui.doc.name || ui.id}? Its file goes.`)) return; try { ui.info.designs = (await api('rfdesign/delete', { id: ui.id })).designs; await load(''); } catch (error) { toast(error.message, true); } };
  onRightClick($('rfd-drawing'), (e) => { if (e?.target?.closest?.('.rf-part')) return; const p = !e && part(); if (p) return menu(null, p); const at = e || { clientX: 420, clientY: 160 }; openMenu(at.clientX, at.clientY, ['Add before port 2', ...['L', 'C', 'R', 'TLIN', 'MLIN', 'SNP'].map((t) => ({ label: spec(t).title, work: () => add(t, 'series') })), null, { label: 'Undo', keys: 'Ctrl+Z', off: !ui.past.length, work: () => step(ui.past, ui.future) }], $('rfd-drawing')); });
  $('rfd-drawing').addEventListener('click', (e) => { if (!e.target.closest('.rf-part') && ui.sel) select(null); });
  document.addEventListener('keydown', (e) => {
    if (document.body.dataset.workspace !== 'rf' || $('ws-rf').dataset.mode !== 'design' || !ui.doc || document.querySelector('dialog[open], .modal:not(.hidden)')) return;
    const typing = /^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName) && e.target.type !== 'range', k = e.key.toLowerCase();
    if ((e.ctrlKey || e.metaKey) && k === 's') { e.preventDefault(); e.stopImmediatePropagation(); save(false); }
    else if (typing) return;
    else if ((e.ctrlKey || e.metaKey) && (k === 'z' || k === 'y')) { e.preventDefault(); e.stopImmediatePropagation(); if (k === 'y' || e.shiftKey) step(ui.future, ui.past); else step(ui.past, ui.future); }
    else if (e.key === 'Delete' && part()) { e.preventDefault(); e.stopImmediatePropagation(); remove(part()); }
  }, true);
  document.addEventListener('workspace', (e) => { if (e.detail === 'rf') mode($('ws-rf').dataset.mode || store('embeddynRfMode') || 'design'); });
  let wait = 0; const again = () => { clearTimeout(wait); wait = setTimeout(() => { if (ui.doc && $('ws-rf').classList.contains('active') && $('ws-rf').dataset.mode === 'design') page(); }, 120); };
  let was = ''; new ResizeObserver(([e]) => { const now = `${Math.round(e.contentRect.width)} ${Math.round(e.contentRect.height)}`; if (now !== was) { was = now; again(); } }).observe($('rfd-page'));
  window.addEventListener('beforeunload', (e) => { if (ui.doc && ui.saved !== text()) e.preventDefault(); });
  $('ws-rf').dataset.mode = store('embeddynRfMode') || 'design';
  if ($('ws-rf').classList.contains('active')) mode($('ws-rf').dataset.mode);
}
init();
