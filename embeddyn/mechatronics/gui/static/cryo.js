// embeddyn Lab: the Cryo workspace (gui/cryo.py, mechatronics/cryo/). A cryostat as stages of falling temperature: its cut is drawn, its heat loads,
// magnet, signal lines and cool-down are worked out, and it says what to buy and how to build it.
import { askSure, askText } from './browse.js';
import { api, on, toast } from './store.js';

const $ = (id) => document.getElementById(id);
const fill = (node, children) => { node.append(...children.flat(Infinity).filter((c) => c !== null && c !== undefined && c !== false)); return node; };
const h = (tag, attrs = {}, ...children) => {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) if (k.startsWith('on')) node[k] = v; else if (v !== undefined && v !== null && v !== false) node.setAttribute(k, v === true ? '' : v);
  return fill(node, children);
};
const s = (tag, attrs = {}, ...children) => {
  const node = document.createElementNS('http://www.w3.org/2000/svg', tag);
  for (const [k, v] of Object.entries(attrs)) if (k.startsWith('on')) node[k] = v; else if (v !== undefined && v !== null && v !== false) node.setAttribute(k, v);
  return fill(node, children);
};
const ask = (body) => api('cryo', body).catch((error) => { throw new Error(error.message.replace(/^\w+Error: /, '')); });
const trying = (work) => async (...a) => { try { return await work(...a); } catch (error) { toast(error.message, true); return undefined; } };
const active = () => $('ws-cryo').classList.contains('active');
const digits = (v, n = 3) => (!Number.isFinite(v) ? '—' : Math.abs(v) >= 1000 ? Math.round(v).toLocaleString('en') : String(+v.toPrecision(n)));
const kelvin = (t) => (!Number.isFinite(t) ? '—' : t < 1 ? `${digits(t * 1000)} mK` : `${digits(t)} K`);
const watts = (w) => { const a = Math.abs(w); return !Number.isFinite(w) ? '—' : a >= 1000 ? `${digits(w / 1000)} kW` : a >= 1 ? `${digits(w)} W` : a >= 1e-3 ? `${digits(w * 1e3)} mW` : a >= 1e-6 ? `${digits(w * 1e6)} µW` : a > 0 ? `${digits(w * 1e9)} nW` : '0'; };
const lasts = (t) => (t < 120 ? `${digits(t)} s` : t < 7200 ? `${digits(t / 60)} min` : t < 172800 ? `${digits(t / 3600)} h` : `${digits(t / 86400)} days`);

const KINDS = { radiation: ['Radiation', 'works'], support: ['Supports and necks', 'served'], wires: ['Wires', 'waits'], signal: ['Signals', 'broken'], gas: ['Gas in the vacuum', 'blocked'], own: ['Of its own', 'closed'] };
const TABS = { heat: 'Heat loads', magnet: 'Magnet', lines: 'Signal lines', cool: 'Cool-down', what: 'What if', parts: 'Material list', checks: 'Checks', steps: 'How to build it', draw: 'Drawings', stuff: 'Materials' };

let known = null, doc = null, name = '', dirty = false, pick = ['general', 0], found = null, wrong = '', tab = 'heat', past = [], ahead = [], turn = 0;

// -- the design and its changes -------------------------------------------------------------------------------------------------------------
function keep() { past.push(JSON.stringify(doc)); if (past.length > 100) past.shift(); ahead = []; }
function edit(work) { keep(); work(); dirty = true; draw(); work_out(); }
function back(from, to) { if (!from.length) return; to.push(JSON.stringify(doc)); doc = JSON.parse(from.pop()); dirty = true; draw(); work_out(); }
function show(next, called) { doc = next; delete doc.schema; name = called; dirty = false; past = []; ahead = []; found = null; wrong = ''; pick = ['stages', doc.stages.length - 1]; tab = 'heat'; draw(); work_out(); }

async function work_out() {
  const mine = ++turn, sent = JSON.stringify(doc);
  $('cr-said').textContent = 'working it out…';
  try {
    for (const deep of [false, true]) {                         // first the temperatures, then what takes longer
      const next = await ask({ do: 'study', design: JSON.parse(sent), deep });
      if (mine !== turn) return;
      found = next; wrong = ''; if (!deep) draw(); else { answer(); bar(); }
    }
  } catch (error) { if (mine !== turn) return; wrong = error.message; found = null; draw(); }
  $('cr-said').textContent = '';
}

// -- fields ----------------------------------------------------------------------------------------------------------------------------------
const line = (label, hint, box, unit = '') => h('label', { class: 'hl-field', title: hint }, h('span', {}, label), box, h('i', {}, unit));
function number(row, key, label, unit, hint, scale = 1, more = {}) {
  const box = h('input', { type: 'number', step: 'any', min: 0, value: row[key] === undefined ? '' : +(row[key] / scale).toPrecision(8), 'data-f': `${key}${label}`, ...more });
  box.onchange = () => { if (box.value === '' || !Number.isFinite(Number(box.value))) { box.value = +((row[key] || 0) / scale).toPrecision(8); return; } edit(() => { row[key] = Number(box.value) * scale; }); };
  return line(label, hint, box, unit);
}
function words(row, key, label, hint) { const box = h('input', { value: row[key] ?? '', 'data-f': key }); box.onchange = () => { const v = box.value.trim(); if (!v) { box.value = row[key]; return; } edit(() => { row[key] = v; }); }; return line(label, hint, box); }
function choice(value, label, hint, list, put, key = label) { const box = h('select', { 'data-f': key }, list.map(([v, t]) => h('option', { value: v, selected: String(value ?? '') === String(v) }, t))); box.onchange = () => edit(() => put(box.value)); return line(label, hint, box); }
const stuff = () => known.materials.map((m) => [m.id, m.title]);
const stageNames = () => doc.stages.map((q) => [q.name, q.title || q.name]);
const small = (value, put, label, more = {}) => { const b = h('input', { type: 'number', step: 'any', value: +(+value).toPrecision(7), 'aria-label': label, ...more }); b.onchange = () => { const v = Number(b.value); if (b.value === '' || !Number.isFinite(v)) { b.value = value; return; } edit(() => put(v)); }; return b; };
const COOL = [['', 'nothing: it floats'], ['c1', 'first stage of the cooler'], ['c2', 'second stage of the cooler'], ['helium', 'liquid helium'], ['nitrogen', 'liquid nitrogen'], ['helium+', 'liquid helium, vapour turned back by the cooler'], ['still', 'evaporating helium-3 (still)'], ['plate', 'the streams of the dilution unit (cold plate)'], ['mix', 'dilution (mixing chamber)']];
const coolOf = (q) => (q.bath === 'helium' && q.cooler ? 'helium+' : q.bath || q.by || (q.cooler ? `c${q.cooler}` : ''));
function cooledBy(q, v) {
  delete q.bath; delete q.by; delete q.cooler;
  if (v === 'c1' || v === 'c2') q.cooler = Number(v[1]); else if (v === 'helium+') { q.bath = 'helium'; q.cooler = 2; } else if (v === 'helium' || v === 'nitrogen') q.bath = v; else if (v) q.by = v;
  if (q.bath) q.litres ??= 50;
  if (q.cooler) doc.cooler ||= { model: 'pt15', count: 1 };
  if (q.by) doc.dilution ||= { rated: 500, base: 8 };
}

const FORMS = {
  general: () => [
    words(doc, 'name', 'Name', ''), doc.text && h('p', { class: 'hl-note' }, doc.text),
    h('h4', {}, 'Cooler'), ...(doc.cooler ? [choice(doc.cooler.model, 'Machine', 'What makes cold', Object.entries(known.coolers).map(([k, c]) => [k, c.title]), (v) => { doc.cooler.model = v; }), number(doc.cooler, 'count', 'How many', '', 'Side by side'),
      line('Health', '100 % is new; a worn one has 70', small(100 * (doc.cooler.health ?? 1), (v) => { doc.cooler.health = v / 100; }, 'Health of the cooler'), '%'),
      h('p', { class: 'hl-note' }, `${known.coolers[doc.cooler.model]?.kw ?? '?'} kW of electricity each. From: ${known.coolers[doc.cooler.model]?.basis ?? '?'}.`)] : [h('p', { class: 'hl-note' }, 'None. Choose “cooler” at a stage to have one.')]),
    doc.dilution && [h('h4', {}, 'Dilution'), number(doc.dilution, 'rated', 'Flow', 'µmol/s', 'Helium-3 that its pumps move with the still at 0.8 K'), number(doc.dilution, 'base', 'Coldest', 'mK', 'Without any load. Its heat exchangers decide this')],
    h('h4', {}, 'Vacuum and insulation'), line('Helium in it', 'What is left when all is cold. Good: 1e-7 mbar', small(doc.vacuum?.pressure ?? 1e-7, (v) => { doc.vacuum = { pressure: v }; }, 'Pressure', { 'data-f': 'pressure' }), 'mbar'),
    line('Workmanship', 'How much more heat comes through the layers than the formula for perfect ones says. 2 is careful work, 4 is hasty', small(doc.wrap ?? 2, (v) => { doc.wrap = v; }, 'Workmanship'), 'times'),
    doc.signal && [h('h4', {}, 'Qubits'), number(doc.signal, 'ghz', 'Readout at', 'GHz', 'The qubit is taken 1 GHz lower'), number(doc.signal, 't1', 'T1 when cold', 'µs', ''), number(doc.signal, 'chi', 'Shift χ', 'MHz', 'By how much the qubit moves its readout resonator'), number(doc.signal, 'kappa', 'Width κ', 'MHz', 'Of the readout resonator')],
    doc.room && [h('h4', {}, 'The room'), number(doc.room, 'volume', 'Volume', 'm³', 'For the oxygen that is left when helium comes out')],
  ],
  stages: (q, n) => [
    words(q, 'title', 'Shown as', ''), n > 0 && choice(coolOf(q), 'Cooled by', 'What takes its heat away', COOL, (v) => cooledBy(q, v)), n > 0 && line('Heat of its own', 'Amplifiers, a detector, the heater of the still', small(q.load || 0, (v) => { q.load = v; }, 'Heat of its own', { min: 0, 'data-f': 'load' }), 'W'),
    q.bath && number(q, 'litres', 'Holds', 'litres', 'Of liquid'), n === 0 && line('Room', '', small(q.t ?? 293, (v) => { q.t = v; }, 'Room temperature'), 'K'),
    n > 0 && line('Insulation', 'Layers of aluminised film around it. 30 outside, 10 around 4 K', small(q.layers || 0, (v) => { q.layers = Math.max(0, Math.round(v)); }, 'Layers', { min: 0, step: 1, 'data-f': 'layers' }), 'layers'), n > 0 && !q.layers && choice(q.surface || 'clean', 'Surface', 'Bare metal shines and takes up heat by its finish', Object.entries(known.surfaces), (v) => { q.surface = v; }),
    h('h4', {}, 'Shell'), q.shell ? [number(q.shell, 'diameter', 'Outside Ø', 'mm', ''), number(q.shell, 'length', 'Length', 'mm', ''), number(q.shell, 'bore', 'Bore Ø', 'mm', 'A tube through the middle, as an MRI magnet has. 0: none'), number(q.shell, 'wall', 'Wall', 'mm', 'The tab Checks says how thick it must be'), choice(q.shell.material, 'Material', '', stuff(), (v) => { q.shell.material = v; }, 'shellmat'),
      n > 0 && h('button', { type: 'button', onclick: () => edit(() => { delete q.shell; if (!Object.keys(q.mass || {}).length) q.mass = { cu: 5 }; }) }, 'Without a shell')] : h('button', { type: 'button', onclick: () => edit(() => { const o = [...doc.stages.slice(0, n)].reverse().find((x) => x.shell)?.shell || { diameter: 400, length: 800 }; q.shell = { diameter: Math.round(o.diameter * 0.85), length: Math.round(o.length * 0.85), bore: 0, wall: 1.5, material: 'al1100' }; }) }, '＋ Shell around what is colder'),
    h('h4', {}, 'Mass besides the shell'), h('table', { class: 'hl-table' }, h('tbody', {}, Object.entries(q.mass || {}).map(([m, kg]) => h('tr', {}, h('td', {}, known.materials.find((x) => x.id === m)?.title || m), h('td', { class: 'hl-narrow' }, small(kg, (v) => { q.mass[m] = v; }, `kg of ${m}`)), h('td', {}, 'kg'), h('td', {}, h('button', { type: 'button', title: 'Remove', 'aria-label': `Remove ${m}`, onclick: () => edit(() => { delete q.mass[m]; }) }, '✕')))))),
    (() => { const add = h('select', { 'aria-label': 'Add a material' }, h('option', { value: '' }, '＋ Material…'), stuff().filter(([m]) => !(m in (q.mass || {}))).map(([m, t]) => h('option', { value: m }, t))); add.onchange = () => edit(() => { (q.mass ||= {})[add.value] = 1; }); return add; })(),
  ],
  links: (r) => [words(r, 'name', 'Name', ''), choice(r.from, 'From', 'The warmer end', stageNames(), (v) => { r.from = v; }), choice(r.to, 'To', 'The colder end', stageNames(), (v) => { r.to = v; }), choice(r.material, 'Material', '', stuff(), (v) => { r.material = v; }),
    number(r, 'area', 'Section', 'mm²', 'Of one: only the material, not the hole of a tube'), number(r, 'length', 'Length', 'mm', 'Between the two ends'), number(r, 'count', 'How many', '', ''), h('p', { class: 'hl-note' }, known.materials.find((m) => m.id === r.material)?.use || '')],
  wires: (r) => [words(r, 'name', 'Name', ''), choice(r.type, 'Kind', '', Object.entries(known.wires).map(([k, w]) => [k, w.title]), (v) => { r.type = v; }), h('p', { class: 'hl-note' }, known.wires[r.type]?.text || ''), number(r, 'count', 'How many', '', ''),
    choice(r.from || doc.stages[0].name, 'From', '', stageNames(), (v) => { r.from = v; }), choice(r.to || doc.stages.at(-1).name, 'To', 'They are clamped at every stage on the way', stageNames(), (v) => { r.to = v; }), number(r, 'length', 'Each span', 'mm', 'From one stage to the next'),
    !known.wires[r.type]?.rf && line('Current', 'In each', small(r.current || 0, (v) => { r.current = v; }, 'Current', { min: 0 }), 'A'),
    known.wires[r.type]?.rf && [h('h4', {}, 'Attenuators'), ...doc.stages.slice(1).map((q) => line(q.title || q.name, 'They take noise out of the line, and become warm by the signal', small(r.db?.[q.name] || 0, (v) => { r.db ||= {}; if (v) r.db[q.name] = v; else delete r.db[q.name]; }, `Attenuation at ${q.title}`, { min: 0 }), 'dB')),
      line('Level at the end', 'While a signal is there', small(r.level ?? -200, (v) => { r.level = v; }, 'Level'), 'dBm'), line('Signal is there', 'Part of the time', small(100 * (r.duty ?? 1), (v) => { r.duty = v / 100; }, 'Duty'), '%')]],
  magnet: () => { const m = doc.magnet; return [
    choice(m.wire, 'Wire', '', Object.entries(known.superconductors), (v) => { m.wire = v; }), number(m, 'current', 'Current', 'A', ''), number(m, 'copper', 'Copper', ': 1', 'Parts of copper for one of superconductor. More: safer in a quench, larger'), number(m, 'fill', 'Wire in the winding', '%', 'The rest is insulation and epoxy', 0.01), number(m, 'volume', 'Even over Ø', 'mm', 'The ball in which the field is compared'),
    choice(m.protection, 'In a quench', '', [['heaters', 'heaters make all of it normal'], ['dump', 'a resistor outside takes the energy'], ['none', 'nothing is done']], (v) => { m.protection = v; if (v === 'dump') m.dump ||= 2; }), m.protection === 'dump' && number(m, 'dump', 'Resistor', 'Ω', ''),
    h('h4', {}, 'Coils'), h('table', { class: 'hl-table cr-coils' }, h('thead', {}, h('tr', {}, ['middle', 'inner radius', 'thick', 'long', 'turns', 'way', ''].map((t) => h('th', {}, t)))), h('tbody', {}, m.coils.map((c, n) => h('tr', {}, ['z', 'r', 'wide', 'long', 'turns'].map((k) => h('td', {}, small(c[k], (v) => { c[k] = v; }, `${k} of coil ${n + 1}`))),
      h('td', {}, h('button', { type: 'button', title: 'Which way the current goes round', 'aria-label': `Direction of coil ${n + 1}`, onclick: () => edit(() => { c.sign = -(c.sign || 1); }) }, (c.sign || 1) > 0 ? '+' : '−')), h('td', {}, h('button', { type: 'button', title: 'Remove', 'aria-label': `Remove coil ${n + 1}`, disabled: m.coils.length < 2, onclick: () => edit(() => m.coils.splice(n, 1)) }, '✕')))))),
    h('button', { type: 'button', onclick: () => edit(() => m.coils.push({ ...m.coils.at(-1), z: m.coils.at(-1).z + m.coils.at(-1).long + 20 })) }, '＋ Coil'), h('p', { class: 'hl-note' }, 'Sizes in mm.')]; },
};
const LISTS = { stages: 'Stages, warm to cold', links: 'Supports and necks', wires: 'Wires and lines' };
const START = {
  stages: () => { let n = 1; while (doc.stages.some((q) => q.name === `stage${n}`)) n += 1; return { name: `stage${n}`, title: `Stage ${n}`, mass: { cu: 5 }, layers: 0 }; },
  links: () => ({ name: 'Posts', from: doc.stages.at(-2).name, to: doc.stages.at(-1).name, material: 'g10', area: 50, length: 100, count: 3 }), wires: () => ({ name: 'Wires', type: 'pair_phbronze', count: 4, length: 300, to: doc.stages.at(-1).name }),
};
const brief = (list, r, n) => (list === 'stages' ? kelvin(found?.balance.stages[n]?.t ?? NaN) : `× ${r.count ?? 1}`);

function bar() {
  const own = known?.designs || [], box = $('cr-pick');
  box.replaceChildren(h('option', { value: '' }, doc ? name || `${doc.name}` : 'choose…'), h('optgroup', { label: 'To begin from' }, (known?.ready || []).map((r) => h('option', { value: `ready:${r.id}` }, r.name))), own.length ? h('optgroup', { label: 'Yours' }, own.map((n) => h('option', { value: `own:${n}` }, n))) : '');
  $('cr-dirty').textContent = doc && dirty ? 'changed' : '';
  $('cr-save').disabled = $('cr-saveas').disabled = !doc; $('cr-csv').disabled = !found; $('cr-undo').disabled = !past.length; $('cr-redo').disabled = !ahead.length;
}
function draw() {
  if (!known) return;
  bar(); $('cr-empty').hidden = Boolean(doc); $('cr-body').hidden = !doc;
  if (!doc) { $('cr-cards').replaceChildren(...known.ready.map((r) => h('button', { type: 'button', class: 'cr-card', onclick: trying(async () => show((await ask({ do: 'ready', id: r.id })).design, '')) }, h('b', {}, r.name), h('span', {}, r.text)))); return; }
  if (pick[0] !== 'general' && pick[0] !== 'magnet' && !doc[pick[0]]?.[pick[1]]) pick = ['general', 0];
  if (pick[0] === 'magnet' && !doc.magnet) pick = ['general', 0];
  const row = (list, n, title, note) => h('button', { type: 'button', class: 'hl-row', 'aria-current': pick[0] === list && pick[1] === n ? 'true' : null, onclick: () => { pick = [list, n]; draw(); } }, h('span', {}, title), h('small', {}, note));
  const tree = $('cr-tree'), at = tree.scrollTop;
  tree.replaceChildren(row('general', 0, 'Cooler, vacuum, room', ''), doc.magnet ? row('magnet', 0, 'Magnet', found?.magnet ? `${digits(found.magnet.field)} T` : '') : '', ...Object.entries(LISTS).map(([list, title]) => h('section', {}, h('header', {}, h('h3', {}, title), h('button', { type: 'button', title: `Add to: ${title.toLowerCase()}`, 'aria-label': `Add to: ${title.toLowerCase()}`, onclick: () => edit(() => { (doc[list] ||= []).push(START[list]()); pick = [list, doc[list].length - 1]; }) }, '＋')),
    (doc[list] || []).map((r, n) => row(list, n, r.title || r.name, brief(list, r, n))))));
  tree.scrollTop = at; form(); cut(); answer();
}
function form() {
  const [list, n] = pick, box = $('cr-form'), was = box.contains(document.activeElement) ? document.activeElement.dataset.f : null, at = box.scrollTop;
  if (list === 'general' || list === 'magnet') box.replaceChildren(h('h2', {}, list === 'magnet' ? 'Magnet' : 'The whole'), ...FORMS[list]().flat(Infinity).filter(Boolean));
  else {
    const r = doc[list][n], used = list === 'stages' && [...(doc.links || []), ...(doc.wires || [])].some((x) => x.from === r.name || x.to === r.name || x.db?.[r.name]);
    const gone = h('button', { type: 'button', disabled: list === 'stages' && (n === 0 || doc.stages.length < 3), title: used ? 'Supports and wires end here: change them first' : 'Remove it', onclick: () => { if (used) { toast('Supports or wires end at this stage. Change them first', true); return; } edit(() => { doc[list].splice(n, 1); pick = [list, Math.max(0, n - 1)]; }); } }, 'Remove');
    box.replaceChildren(h('header', {}, h('h2', { class: 'cr-grow' }, r.title || r.name), list !== 'stages' && h('button', { type: 'button', title: 'One more like this', onclick: () => edit(() => { doc[list].splice(n + 1, 0, JSON.parse(JSON.stringify(r))); pick = [list, n + 1]; }) }, 'Copy') || '', gone), ...FORMS[list](r, n).flat(Infinity).filter(Boolean));
  }
  box.scrollTop = at; if (was) box.querySelector(`[data-f="${CSS.escape(was)}"]`)?.focus();
}

// -- the cut ---------------------------------------------------------------------------------------------------------------------------------
// one hue for each decade of temperature would be guesswork for the eye, so it goes from warm to cold along the logarithm, and every stage has its number beside it
const tint = (t) => { const f = Math.max(0, Math.min(1, (Math.log10(Math.max(t, 0.005)) + 2.3) / 4.77)); const a = [58, 92, 214], b = [96, 178, 214], c = [232, 118, 60], m = f < 0.6 ? [a, b, f / 0.6] : [b, c, (f - 0.6) / 0.4]; return `rgb(${m[0].map((v, k) => Math.round(v + (m[1][k] - v) * m[2])).join(',')})`; };
function cut() {
  const svg = $('cr-cut'), wide = svg.clientWidth || 600, high = svg.clientHeight || 300, first = doc.stages[0].shell;
  if (!first) { svg.replaceChildren(); return; }
  svg.setAttribute('viewBox', `0 0 ${wide} ${high}`);
  const lying = first.bore > 0, [across, along] = lying ? [first.length, first.diameter] : [first.diameter, first.length], room = Math.min(250, wide * 0.42), k = Math.min((wide - room - 40) / across, (high - 24) / along), mid = 20 + across * k / 2, axis = high / 2;
  const temp = (n) => found?.balance.stages[n]?.t ?? NaN, look = (n) => ({ fill: Number.isFinite(temp(n)) ? tint(temp(n)) : 'var(--panel2)', class: `cr-stage${pick[0] === 'stages' && pick[1] === n ? ' chosen' : ''}`, onclick: () => { pick = ['stages', n]; draw(); } });
  const parts = [], marks = [];
  const shells = doc.stages.filter((q) => q.shell).length, floor = [];
  let top = (high - along * k) / 2, bottom = top + along * k, seen = 0, inner = null;
  doc.stages.forEach((q, n) => {
    if (!q.shell) { floor.push(n); return; }
    const g = q.shell, thick = Math.max(3, g.wall * k);
    if (lying) {
      const w = g.length * k, x = mid - w / 2;
      for (const up of [-1, 1]) { const far = g.diameter / 2 * k, near = g.bore / 2 * k, y = up < 0 ? axis - far : axis + near; parts.push(s('path', { d: `M${x} ${y}h${w}v${far - near}h${-w}ZM${x + thick} ${y + thick}v${far - near - 2 * thick}h${w - 2 * thick}v${-(far - near - 2 * thick)}Z`, 'fill-rule': 'evenodd', ...look(n) }, s('title', {}, q.title || q.name))); }
      marks.push([n, mid + w / 2 - thick / 2, axis - g.diameter / 2 * k + (seen + 0.5) * 6 + 4]);
    } else {
      const w = g.diameter * k, x = mid - w / 2, tall = g.length * k;
      const y0 = seen ? Math.max(top + 10, bottom - tall - 6) : top, y1 = seen ? bottom - 5 - thick : bottom;
      parts.push(s('path', { d: `M${x} ${y0}h${w}v${y1 - y0}h${-w}ZM${x + thick} ${y0 + thick * 1.8}v${y1 - y0 - 2.8 * thick}h${w - 2 * thick}v${-(y1 - y0 - 2.8 * thick)}Z`, 'fill-rule': 'evenodd', ...look(n) }, s('title', {}, q.title || q.name)));
      marks.push([n, x + w, y0 + thick]); top = y0; bottom = y1; inner = { x: x + thick, w: w - 2 * thick, y0: y0 + 1.8 * thick, y1: y1 - thick };
    }
    seen += 1;
  });
  if (inner) floor.forEach((n, j) => { const y = inner.y0 + (inner.y1 - inner.y0) * (0.62 / Math.max(floor.length, 1)) * (j + 0.8), w = inner.w * (0.9 - 0.06 * j); parts.push(s('rect', { x: inner.x + (inner.w - w) / 2, y, width: w, height: 7, rx: 1, ...look(n) }, s('title', {}, doc.stages[n].title))); marks.push([n, inner.x + (inner.w + w) / 2, y + 3.5]);
    for (const f of [0.2, 0.8]) parts.push(s('line', { x1: inner.x + inner.w * f, x2: inner.x + inner.w * f, y1: j ? inner.y0 + (inner.y1 - inner.y0) * (0.62 / floor.length) * (j - 0.2) + 7 : inner.y0, y2: y, class: 'cr-post' })); });
  const lowest = doc.stages.map((q, n) => (q.bath && q.shell && !lying ? n : -1)).filter((n) => n >= 0).at(-1);
  if (lowest !== undefined && inner) parts.push(s('rect', { x: inner.x, y: inner.y0 + (inner.y1 - inner.y0) * 0.3, width: inner.w, height: (inner.y1 - inner.y0) * 0.7, class: 'cr-liquid' }));
  if (doc.magnet) for (const c of doc.magnet.coils) for (const up of [-1, 1]) { const w = c.long * k, d = c.wide * k; parts.push(lying ? s('rect', { x: mid + c.z * k - w / 2, y: up < 0 ? axis - (c.r + c.wide) * k : axis + c.r * k, width: w, height: d, class: `cr-coil${(c.sign || 1) < 0 ? ' back' : ''}`, onclick: () => { pick = ['magnet', 0]; draw(); } }, s('title', {}, 'Coil')) : s('rect', { x: up < 0 ? mid - (c.r + c.wide) * k : mid + c.r * k, y: (inner?.y1 ?? high) - 14 - w - c.z * k, width: d, height: w, class: 'cr-coil', onclick: () => { pick = ['magnet', 0]; draw(); } }, s('title', {}, 'Coil'))); }
  const gap = Math.min(34, (high - 16) / doc.stages.length), left = mid + across * k / 2 + 24;
  marks.sort((a, b) => a[0] - b[0]).forEach(([n, x, y], j) => {
    const ty = 16 + j * gap, r = found?.balance.stages[n], tail = !r || n === 0 ? '' : r.boils ? `boils ${digits(r.boils)} l/h` : r.spare !== null && r.spare !== undefined ? (r.spare >= 0 ? `${watts(r.spare)} to spare` : `${watts(-r.spare)} too much`) : `${watts(r.watts)} in`;
    parts.push(s('path', { d: `M${x} ${y}L${left - 8} ${ty - 4}h5`, class: 'cr-lead' }), s('g', { class: 'cr-mark', tabindex: 0, role: 'button', 'aria-label': `${doc.stages[n].title}, ${kelvin(temp(n))}`, onclick: () => { pick = ['stages', n]; draw(); }, onkeydown: (e) => { if (e.key === 'Enter') { pick = ['stages', n]; draw(); } } }, s('text', { x: left, y: ty }, s('tspan', { class: 'cr-t' }, kelvin(temp(n))), s('tspan', { dx: 7 }, doc.stages[n].title || doc.stages[n].name)), gap >= 26 && tail ? s('text', { x: left, y: ty + 12, class: `cr-sub${r?.spare < 0 ? ' bad' : ''}` }, tail) : ''));
  });
  svg.replaceChildren(...parts);
}

// -- charts ----------------------------------------------------------------------------------------------------------------------------------
const nice = (lo, hi, n) => { const raw = (hi - lo) / n || 1, p = 10 ** Math.floor(Math.log10(raw)), step = [1, 2, 5, 10].map((m) => m * p).find((v) => v >= raw); const out = []; for (let v = Math.ceil(lo / step) * step; v <= hi + step * 1e-6; v += step) out.push(+v.toPrecision(10)); return out; };
/** Lines over x: rows [{name, color, points: [[x, y]]}]. ``log``: y along its logarithm. */
function chart(title, rows, { x, y, log = false, fx = digits, fy = digits, marks = [] }) {
  const W = 420, H = 180, L = 50, R = 12, T = 10, B = 26, all = rows.flatMap((r) => r.points), xs = all.map((p) => p[0]), ys = all.map((p) => p[1]).filter((v) => !log || v > 0);
  if (!ys.length) return h('span', {});
  let [x0, x1] = [Math.min(...xs), Math.max(...xs)], [y0, y1] = [Math.min(...ys, ...(log ? [] : [0])), Math.max(...ys)];
  if (x1 === x0) x1 = x0 + 1; if (log) { y0 = Math.log10(y0) - 0.05; y1 = Math.log10(y1) + 0.05; } else y1 += (y1 - y0) * 0.05 || 1;
  const X = (v) => L + (v - x0) / (x1 - x0) * (W - L - R), Y = (v) => H - B - ((log ? Math.log10(Math.max(v, 10 ** y0)) : v) - y0) / (y1 - y0) * (H - T - B);
  const yt = log ? nice(Math.ceil(y0), Math.floor(y1), 5).filter(Number.isInteger).map((e) => 10 ** e) : nice(y0, y1, 4);
  const cursor = s('line', { y1: T, y2: H - B, class: 'cr-cursor', visibility: 'hidden' }), tip = h('div', { class: 'hl-tip', hidden: true });
  const svg = s('svg', { viewBox: `0 0 ${W} ${H}`, role: 'img', 'aria-label': title }, ...yt.map((v) => s('g', {}, s('line', { x1: L, x2: W - R, y1: Y(v), y2: Y(v), class: 'cr-grid' }), s('text', { x: L - 5, y: Y(v) + 3, 'text-anchor': 'end' }, fy(v)))), ...nice(x0, x1, 5).map((v) => s('text', { x: X(v), y: H - 9, 'text-anchor': 'middle' }, fx(v))),
    ...marks.map((m) => s('line', { x1: L, x2: W - R, y1: Y(m), y2: Y(m), class: 'cr-limit' })), ...rows.map((r) => s('polyline', { points: r.points.map((p) => `${X(p[0]).toFixed(1)},${Y(p[1]).toFixed(1)}`).join(' '), style: `stroke:${r.color}`, class: 'cr-line' })), cursor);
  svg.onpointermove = (e) => { const b = svg.getBoundingClientRect(), at = x0 + ((e.clientX - b.left) / b.width * W - L) / (W - L - R) * (x1 - x0); if (at < x0 || at > x1) return; cursor.setAttribute('x1', X(at)); cursor.setAttribute('x2', X(at)); cursor.setAttribute('visibility', 'visible'); tip.hidden = false;
    tip.replaceChildren(h('b', {}, `${fx(at)} ${x}`), ...rows.map((r) => { const p = r.points.reduce((a, c) => (Math.abs(c[0] - at) < Math.abs(a[0] - at) ? c : a)); return h('div', {}, h('i', { class: 'cr-dot', style: `background:${r.color}` }), `${r.name}: ${fy(p[1])}`); })); const left = e.clientX - b.left; tip.style.left = left > b.width * 0.6 ? 'auto' : `${left + 14}px`; tip.style.right = left > b.width * 0.6 ? `${b.width - left + 14}px` : 'auto'; };
  svg.onpointerleave = () => { cursor.setAttribute('visibility', 'hidden'); tip.hidden = true; };
  return h('figure', { class: 'dc-chart cr-chart' }, h('figcaption', {}, title, ' ', h('small', {}, `${y}, over ${x}`)), svg, tip, rows.length > 1 && h('div', { class: 'hl-legend' }, rows.map((r) => h('span', {}, h('i', { style: `background:${r.color}` }), r.name))));
}
const HUES = ['works', 'served', 'waits', 'blocked', 'broken', 'closed'].map((k) => `var(--h-${k})`);
const stat = (value, label) => h('div', {}, h('b', {}, value), h('span', {}, label));
const table = (head, rows, more = '') => h('div', { class: 'cr-scroll' }, h('table', { class: `hl-table hl-result cr-table ${more}` }, h('thead', {}, h('tr', {}, head.map((t) => h('th', {}, t)))), h('tbody', {}, rows)));
const SIGN = { good: ['✓', 'fine'], info: ['i', 'to know'], warn: ['!', 'look at this'], bad: ['✕', 'does not work'] };
const said = (rows) => h('ul', { class: 'cr-said' }, rows.map((r) => h('li', { class: r.level }, h('i', { title: SIGN[r.level][1], 'aria-label': SIGN[r.level][1], role: 'img' }, SIGN[r.level][0]), h('div', {}, r.what && h('b', {}, `${r.what}. `), r.text))));
const waiting = () => h('p', { class: 'hl-note' }, 'Working it out…');

const ANSWERS = {
  heat: () => { const b = found.balance, kinds = new Set(b.stages.flatMap((q) => q.heats.filter((x) => KINDS[x.kind]).map((x) => x.kind)));
    return [b.remarks.length ? said(b.remarks) : '', h('div', { class: 'hl-legend' }, [...kinds].map((k) => h('span', {}, h('i', { style: `background:var(--h-${KINDS[k][1]})` }), KINDS[k][0]))),
      h('div', { class: 'cr-loads' }, b.stages.slice(1).map((q, n) => { const into = q.heats.filter((x) => x.watts > 0), whole = into.reduce((a, x) => a + x.watts, 0), sums = Object.keys(KINDS).map((k) => [k, into.filter((x) => x.kind === k).reduce((a, x) => a + x.watts, 0)]).filter(([, w]) => w > 0);
        return h('details', { open: pick[0] === 'stages' && pick[1] === n + 1 }, h('summary', {}, h('span', {}, q.title), h('b', {}, kelvin(q.t)), h('div', { class: 'cr-stack' }, sums.map(([k, w]) => h('i', { style: `flex:${w / whole} 0 0;background:var(--h-${KINDS[k][1]})`, title: `${KINDS[k][0]}: ${watts(w)}, ${Math.round(100 * w / whole)} %` }))), h('span', { class: 'num' }, watts(whole))),
          table(['', 'heat', 'share'], q.heats.map((x) => h('tr', {}, h('td', {}, x.what), h('td', { class: 'num' }, watts(x.watts)), h('td', { class: 'num' }, x.watts > 0 ? `${digits(100 * x.watts / whole, 2)} %` : 'goes on')))),
          h('p', { class: 'hl-note' }, [q.goal ? `At ${kelvin(q.goal)} ${watts(q.can)} can be taken away, which leaves ${watts(q.spare)}. ` : '', `${digits(q.area)} m² of surface, ${digits(q.kg)} kg.`].join(''))); })),
      h('div', { class: 'hl-stats' }, b.power ? stat(`${digits(b.power)} kW`, 'electricity for the coolers') : '', b.flow ? stat(`${digits(b.flow)} µmol/s`, 'helium-3 goes round') : '', stat(`${digits(found.kg)} kg`, 'weight'), stat(`${digits(Math.round(found.price / 1000))} k€`, 'material, roughly')),
      b.curve ? h('div', { class: 'hl-two' }, chart('First stage of the cooler', [{ name: 'it takes away', color: HUES[0], points: b.curve.first }], { x: 'K', y: 'W' }), chart('Second stage of the cooler', [{ name: 'it takes away', color: HUES[0], points: b.curve.second }], { x: 'K', y: 'W' })) : '']; },
  magnet: () => { const m = found.magnet, q = found.quench; if (!m) return [h('p', { class: 'hl-note' }, 'This cryostat has no magnet.'), h('button', { type: 'button', onclick: () => edit(() => { doc.magnet = { wire: 'nbti', current: 80, copper: 1.5, fill: 0.7, rrr: 100, volume: 10, protection: 'dump', dump: 2, coils: [{ z: 0, r: 30, wide: 40, long: 200, turns: 12000, sign: 1 }] }; pick = ['magnet', 0]; }) }, '＋ Put one coil into the coldest stage')];
    const col = (k) => q.rows.map((r) => [r[0], r[k]]);
    return [h('div', { class: 'hl-stats' }, stat(`${digits(m.field, 4)} T`, 'in the middle'), stat(`${digits(m.larmor, 5)} MHz`, 'protons turn'), stat(`${digits(m.ppm)} ppm`, `differs over Ø ${doc.magnet.volume} mm, before shims`), stat(`${digits(m.peak)} T`, 'on the wire'), stat(`${digits(100 * m.margin.load_line, 2)} %`, 'of the way to its limit'), stat(`${digits(m.margin.kelvin)} K`, 'may it get warmer'), stat(m.energy > 1e5 ? `${digits(m.energy / 1e6)} MJ` : `${digits(m.energy / 1000)} kJ`, 'stored'), stat(`${digits(m.henry)} H`, 'inductance'), stat(`${digits(m.km)} km`, `of wire, ${digits(m.kg)} kg`)),
      h('div', { class: 'hl-two' }, chart('Field along the axis', [{ name: 'field', color: HUES[0], points: m.axis }], { x: 'm', y: 'T' }), chart('A quench: current', [{ name: 'current', color: HUES[0], points: col(1) }], { x: 's', y: 'A' }), chart('A quench: hottest place', [{ name: 'hottest place', color: HUES[1], points: col(2) }], { x: 's', y: 'K', marks: q.hot > 100 ? [150] : [] }), chart('A quench: voltage inside', [{ name: 'voltage', color: HUES[2], points: col(3) }], { x: 's', y: 'V' })),
      h('p', { class: 'hl-note' }, `The field stays below 0.5 mT from ${digits(m.stray_axis)} m along the axis${m.stray_side ? ` and ${digits(m.stray_side)} m beside it` : ''}. The model of the quench has no cooling by helium, so the real one stays a little cooler.`)]; },
  lines: () => { const q = found.qubit; if (!found.lines.length) return [h('p', { class: 'hl-note' }, 'No coaxial line with attenuators here. Give one its dB in the panel at the right.')];
    return [q && h('div', { class: 'hl-stats' }, stat(`${digits(q.t1)} µs`, `T1 of a qubit at ${q.ghz} GHz`), stat(`${digits(q.t2)} µs`, 'T2'), stat(`${digits(100 * q.excited, 2)} %`, 'found excited by noise alone'), stat(`${digits(q.dephasing)} µs`, 'if only noise of the readout disturbed it')),
      table(['line', ...doc.stages.slice(1).map((x) => x.title), 'in all'], found.lines.map((l) => h('tr', {}, h('td', {}, l.name), doc.stages.slice(1).map((x) => { const p = l.stages.find((y) => y.title === (x.title || x.name)); return h('td', { class: 'num' }, p ? [`${digits(p.photons, 2)}`, h('small', {}, p.db ? ` ${p.db} dB` : '')] : ''); }), h('td', { class: 'num' }, `${digits(l.db)} dB + ${digits(l.loss, 2)} dB of cable`)))),
      h('p', { class: 'hl-note' }, 'Noise photons after each stage. Room temperature gives about 1000 at 6 GHz. For drive and readout aim at 0.001; a flux line may have more, as a filter keeps it from the qubit’s frequency. Attenuators do not only weaken the noise: each adds that of its own temperature, so the last one must be on the coldest plate.')]; },
  cool: () => { const c = found.cooldown; if (!c) return [waiting()];
    return [c.fluids.length ? table(['', 'mass', 'nitrogen to 77 K', 'then helium, slowly', 'then helium, in a hurry', 'helium alone'], c.fluids.map((f) => h('tr', {}, h('td', {}, f.stage), h('td', { class: 'num' }, `${digits(f.kg)} kg`), h('td', { class: 'num' }, `${digits(f.nitrogen)} l`), ...['helium_best', 'helium_worst', 'helium_only'].map((k) => h('td', { class: 'num' }, f[k] ? `${digits(f[k])} l` : ''))))) : '',
      c.rows.length ? chart(`Cool-down by the cooler: ${lasts(c.seconds)}${c.reached ? '' : ' and not there yet'}`, c.names.map((t, n) => ({ name: t, color: HUES[n % 6], points: c.rows.map((r) => [r[0] / 3600, r[n + 1]]) })), { x: 'h', y: 'temperature', log: true, fy: kelvin }) : '', c.condensed && h('p', { class: 'hl-note' }, `After ${lasts(c.condensed)} everything is below 10 K and the mixture is condensed, which takes two hours; then the dilution begins.`)]; },
  what: () => { if (!found.changes.length) return [waiting()];
    return [h('p', { class: 'hl-note' }, 'The same cryostat with one thing changed.'), table(['change', ...doc.stages.slice(1).map((x) => x.title)], [h('tr', { class: 'cr-now' }, h('td', {}, 'as it is'), found.balance.stages.slice(1).map((q) => h('td', { class: 'num' }, kelvin(q.t), q.boils ? h('small', {}, ` ${digits(q.boils)} l/h`) : ''))), ...found.changes.map((c) => h('tr', {}, h('td', {}, c.what), c.stages.map((q) => { const worse = q.t > q.was * 1.05 || (q.boils || 0) > (q.boiled || 0) * 1.05 + 1e-9, better = q.t < q.was * 0.95 || (q.boils || 0) < (q.boiled || 0) * 0.95; return h('td', { class: `num${worse ? ' cr-worse' : better ? ' cr-better' : ''}` }, worse ? '▲ ' : better ? '▼ ' : '', kelvin(q.t), q.boils ? h('small', {}, ` ${digits(q.boils)} l/h`) : ''); })))])]; },
  parts: () => { const groups = [...new Set(found.parts.map((p) => p.group))];
    return [h('div', { class: 'hl-stats' }, stat(`${digits(found.kg)} kg`, 'weight'), stat(`${Math.round(found.price).toLocaleString('en')} €`, 'about, without work')), table(['part', 'material and size', 'amount', 'kg', 'about €'], groups.flatMap((g) => [h('tr', { class: 'cr-group' }, h('td', { colspan: 5 }, g)), ...found.parts.filter((p) => p.group === g).map((p) => h('tr', { title: p.why }, h('td', {}, p.what), h('td', {}, [p.material, p.size].filter(Boolean).join(', ')), h('td', { class: 'num' }, `${digits(p.amount)} ${p.unit}`), h('td', { class: 'num' }, p.kg ? digits(p.kg) : ''), h('td', { class: 'num' }, p.price ? Math.round(p.price).toLocaleString('en') : '')))]), 'cr-list'), h('p', { class: 'hl-note' }, 'Prices are only for orientation: what such things usually cost, not offers. Hold the mouse over a row to see what the part is for.')]; },
  checks: () => [said(found.checks), h('p', { class: 'hl-note' }, 'Textbook formulas, to see whether a size is about right. Vessels under pressure and magnets near people are calculated and accepted by those who are allowed to (EN 13458, EN 13445, ASME VIII).')],
  steps: () => [h('ol', { class: 'cr-steps' }, found.steps.map((q) => h('li', {}, h('h3', {}, q.title), h('ul', {}, q.do.map((t) => h('li', {}, t))), h('p', {}, h('b', {}, 'Go on when: '), q.test)))) ],
  draw: () => { const now = JSON.stringify(doc);
    if (drawn.of !== now) { drawn = { of: now }; ask({ do: 'drawings', design: doc }).then((d) => { if (drawn.of === now) { drawn.is = d; if (tab === 'draw') answer(); } }, (e) => { if (drawn.of === now) { drawn.is = { none: e.message }; if (tab === 'draw') answer(); } }); }
    const d = drawn.is; if (!d) return [waiting()];
    if (d.none) return [h('p', { class: 'hl-note' }, d.none), Object.keys(doc.drawing || {}).length ? h('button', { type: 'button', onclick: () => edit(() => { delete doc.drawing; }) }, 'Back to the usual sizes') : ''];
    return [d.problems.length ? said(d.problems.map((text) => ({ level: 'bad', what: 'Does not fit', text }))) : '',
      h('p', { class: 'hl-note' }, `${d.sheets.length} sheets A3, and ${d.flat.length} flat parts 1:1 as DXF for the laser, the water jet or the mill. Click a sheet to see it large.`), h('div', {}, h('button', { type: 'button', class: 'primary', onclick: trying(zipped) }, 'Save all of them (ZIP)')),
      h('details', { class: 'cr-assumed', open: assumedOpen, ontoggle: (e) => { assumedOpen = e.target.open; } }, h('summary', {}, 'Sizes that the design does not say'), h('p', { class: 'hl-note' }, 'Those of the cooler are placeholders: take them from the drawing that comes with yours. All in mm.'),
        h('div', { class: 'cr-sizes' }, d.assumed.map((a) => h('label', {}, h('span', {}, a.text), small(a.value, (v) => { doc.drawing = { ...doc.drawing, [a.key]: v }; }, a.text, { min: 1, 'data-f': `draw-${a.key}` }))))),
      h('div', { class: 'cr-sheets' }, d.sheets.map((q) => h('button', { type: 'button', class: large === q.key ? 'large' : '', 'aria-label': `${q.title}: ${large === q.key ? 'smaller' : 'larger'}`, onclick: () => { large = large === q.key ? '' : q.key; answer(); } }, h('img', { alt: q.title, src: `data:image/svg+xml;charset=utf-8,${encodeURIComponent(q.svg)}` }))))]; },
  stuff: () => [table(['material', '4 K', '20 K', '77 K', '300 K', '300 to 77 K', '77 to 4 K', 'shrinks', 'heat to 4 K', '€/kg', 'from'], known.materials.map((m) => h('tr', { title: `${m.use} Mind: ${m.avoid}` }, h('td', {}, h('b', {}, m.title), h('br'), h('small', {}, m.use)), ...['4', '20', '77', '300'].map((t) => h('td', { class: 'num' }, digits(m.k[t]))), h('td', { class: 'num' }, digits(m.warm)), h('td', { class: 'num' }, digits(m.cold)), h('td', { class: 'num' }, `${digits(m.shrink)} mm/m`), h('td', { class: 'num' }, `${digits(m.heat)} kJ/kg`), h('td', { class: 'num' }, digits(m.price)), h('td', {}, m.source))), 'cr-wide'),
    h('p', { class: 'hl-note' }, 'Conductivity at four temperatures in W/(m·K), and summed up between two temperatures in kW/m: that number times section by length is the heat through a support. Handbook values differ by 20 % from lot to lot.')],
};
let drawn = {}, large = '', assumedOpen = false;
async function zipped() {
  const { zip } = await ask({ do: 'drawings_zip', design: doc }), url = URL.createObjectURL(new Blob([Uint8Array.from(atob(zip), (c) => c.charCodeAt(0))], { type: 'application/zip' }));
  h('a', { href: url, download: `${(name || doc.name || 'cryostat').replace(/[^\w.-]+/g, '-')}-drawings.zip` }).click(); setTimeout(() => URL.revokeObjectURL(url), 10000);
}
function answer() {
  const box = $('cr-answer'), at = box.scrollTop;
  $('cr-tabs').replaceChildren(...Object.entries(TABS).map(([k, t]) => h('button', { type: 'button', role: 'tab', 'aria-selected': String(tab === k), onclick: () => { tab = k; box.scrollTop = 0; answer(); } }, t)));
  if (wrong) box.replaceChildren(said([{ level: 'bad', what: 'It cannot be worked out', text: wrong }])); else if (!found && tab !== 'stuff') box.replaceChildren(waiting()); else box.replaceChildren(...ANSWERS[tab]().flat(Infinity).filter(Boolean));
  box.scrollTop = at;
}

// -- files -----------------------------------------------------------------------------------------------------------------------------------
async function save(as) {
  let to = as ? '' : name; if (!to) { to = (await askText({ title: 'Save the cryostat', label: `Its name (kept in ${known.folder})`, value: name || doc.name || 'My cryostat', ok: 'Save' }) || '').trim(); if (!to) return; }
  let done = await ask({ do: 'save', name: to, design: doc, over: to === name });
  if (done.exists) { if (!await askSure(`There is a design ${to} already.\nWrite over it?`)) return; done = await ask({ do: 'save', name: to, design: doc, over: true }); }
  name = to; dirty = false; known = await ask({ do: 'list' }); bar(); toast(`Saved: ${done.saved}`);
}
const leave = async () => !doc || !dirty || askSure('The design has changes that are not saved.\nDiscard them?');
async function enter() { if (!known) { known = await ask({ do: 'list' }); draw(); } else if (doc) cut(); }

$('cr-pick').onchange = trying(async () => { const [kind, ...rest] = $('cr-pick').value.split(':'), what = rest.join(':'); if (!kind || !await leave()) { bar(); return; } if (kind === 'ready') show((await ask({ do: 'ready', id: what })).design, ''); else show((await ask({ do: 'open', name: what })).design, what); });
$('cr-save').onclick = trying(() => save(false)); $('cr-saveas').onclick = trying(() => save(true));
$('cr-undo').onclick = () => back(past, ahead); $('cr-redo').onclick = () => back(ahead, past);
$('cr-csv').onclick = trying(async () => { const { text } = await ask({ do: 'csv', design: doc }), url = URL.createObjectURL(new Blob([text], { type: 'text/csv' })); h('a', { href: url, download: `${(name || doc.name || 'cryostat').replace(/[^\w.-]+/g, '-')}.csv` }).click(); setTimeout(() => URL.revokeObjectURL(url), 10000); });
document.addEventListener('keydown', (e) => { if (!active() || e.target.matches('input, textarea, select') || !(e.ctrlKey || e.metaKey) || e.key.toLowerCase() !== 'z') return; e.preventDefault(); e.stopImmediatePropagation(); if (e.shiftKey) back(ahead, past); else back(past, ahead); }, true);
new ResizeObserver(() => { if (active() && doc) cut(); }).observe($('cr-cut'));
new MutationObserver(() => { if (active()) trying(enter)(); }).observe($('ws-cryo'), { attributes: true, attributeFilter: ['class'] });
on('theme', () => { if (doc) draw(); });
if (active()) trying(enter)();
