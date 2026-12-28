// embeddyn Lab: the actuator identifier of Add component. One has a motor, a gearbox, a servo or a belt in the hand and wants its model.
//
// Guided: a step for each thing to measure, with what it takes and how it is done; the values, how sure they are and how the model does
// against the readings show at once. Advanced: any part's model is fitted to a recording. Both end as a version of the ready part
// (partkinds.py, kind "version"), with the readings kept in it, so that one can go on measuring later. The maths is in identify/.
import { askSure } from './browse.js';
import { libraryChoice, unusedId } from './libraries.js';
import { chart } from './partforms.js';
import { entries, entry, lookNamed, lookOfPart, modelOf, thumbnail, viewSwitch } from './partviews.js';
import { api, state as lab, toast } from './store.js';

const $ = (id) => document.getElementById(id);
const h = (tag, attrs = {}, ...children) => {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) if (k.startsWith('on')) { if (v) e[k] = v; } else if (k === 'value') e.value = v; else if (v !== undefined && v !== null && v !== false) e.setAttribute(k, v === true ? '' : v);
  e.append(...children.flat(Infinity).filter((c) => c !== null && c !== undefined && c !== false));
  return e;
};
const field = (label, input, hint) => h('label', { class: 'be-field', title: hint || null }, h('span', {}, label), input);
const say = (error) => toast(error.message.replace(/^\w+Error: /, ''), true);
const slug = (text) => { const s = String(text).toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_+|_+$/g, ''); return /^[a-z]/.test(s) ? s : `measured_${s}`.replace(/_$/, ''); };

const d = { info: null, saved: [], doc: null, mode: 'guided', at: 0, result: null, dirty: false, loadedId: '', library: null, timer: 0, order: 0, adv: null, poll: 0 };

// -- how numbers read ---------------------------------------------------------------------------------------------------------
const UNITS = { resistance: 'Ω', inductance: 'H', ld: 'H', lq: 'H', leak: 'H', ke: 'V·s/rad', kt: 'N·m/A', flux: 'V·s', inertia: 'kg·m²', motor_inertia: 'kg·m²', load_inertia: 'kg·m²', friction: 'N·m·s/rad', viscous_friction: 'N·m·s/rad', load_damping: 'N·m·s/rad',
  coulomb: 'N·m', loss: 'N·m', coulomb_friction: 'N·m', holding: 'N·m', detent: 'N·m', drag: 'N·m·s²', rated_current: 'A', max_current: 'A', supply: 'V', voltage: 'V', rated_voltage: 'V', thermal_resistance: 'K/W', heat_capacity: 'J/K', stroke: 'm', travel: 'm', pitch: 'm',
  pulley: 'm', pulley_in: 'm', pulley_out: 'm', centres: 'm', length: 'm', start: 'm', force_gap: 'm', rest_gap: 'm', force: 'N', preload: 'N', tension: 'N', stiffness: 'N', skip_force: 'N', spring: 'N/m', mass: 'kg', carriage: 'kg', belt_mass: 'kg/m', damping: 'N·s/m', shaft_stiffness: 'N·m/rad',
  shaft_damping: 'N·m·s/rad', backlash: 'rad', travel_limit: 'rad', deadband: 'rad', pulse_center: 's', pulse_per_rad: 's/rad' };
const PREFIX = [[1e6, 'M'], [1e3, 'k'], [1, ''], [1e-3, 'm'], [1e-6, 'µ'], [1e-9, 'n']], PLAIN = new Set(['Ω', 'H', 'V', 'A', 's', 'm', 'N', 'N·m', 'V·s', 'N·m/A', 'V·s/rad', 's/rad', 'N·m/rad', 'rad']);
const unitOf = (name, base = '') => (base.startsWith('belt') && name === 'backlash' ? 'm' : base === 'belt_axis' && name === 'coulomb_friction' ? 'N' : base === 'belt_axis' && name === 'load_damping' ? 'N·s/m' : UNITS[name] || '');
const digits = (v, n = 3) => { if (!v) return '0'; const size = Math.floor(Math.log10(Math.abs(v))); return size < -3 || size > 5 ? v.toExponential(n - 1).replace('e+', '·10^').replace('e', '·10^').replace(/\^(-?\d+)/, (_, p) => [...p].map((c) => '⁰¹²³⁴⁵⁶⁷⁸⁹'[c] || '⁻').join('')) : String(Number(v.toPrecision(Math.max(n, size + 1)))); };
/** 0.0009 H is 0.9 mH; the ± in the same measure. */
function nice(value, unit = '', error = null) {
  if (typeof value !== 'number') return String(value ?? '–');
  let by = 1, sign = '';
  if (PLAIN.has(unit) && value) [by, sign] = PREFIX.find(([f]) => Math.abs(value) >= f * 0.9999) || PREFIX.at(-1);
  return `${digits(value / by)}${error ? ` ± ${digits(error / by, 1)}` : ''}${unit ? ` ${sign}${unit}` : ''}`;
}
const SPOKEN = { ke: 'motor constant', kt: 'torque constant', coulomb: 'friction, constant', friction: 'friction, with speed', ld: 'inductance, d axis', lq: 'inductance, q axis', drag: 'air drag' };
const words = (name) => SPOKEN[name] || name.replace(/_/g, ' ');

// -- what each step looks like --------------------------------------------------------------------------------------------------
const box = (x, y, w, hi, text) => `<rect x="${x}" y="${y}" width="${w}" height="${hi}" rx="3"/><text x="${x + w / 2}" y="${y + hi / 2 + 4}">${text}</text>`;
const motor = (x, y) => `<rect x="${x}" y="${y}" width="46" height="34" rx="5"/><path d="M${x + 46},${y + 17}h16" class="thick"/><text x="${x + 23}" y="${y + 21}">M</text>`;
const wires = (x1, y1, x2, y2) => `<path d="M${x1},${y1}C${x1},${y1 - 22} ${x2},${y2 - 22} ${x2},${y2}"/>`;
const scales = (x, y) => `<rect x="${x}" y="${y}" width="56" height="16" rx="2"/><path d="M${x + 6},${y - 4}h44" class="thick"/><text x="${x + 28}" y="${y + 12}">g</text>`;
const DRAWN = {
  ohm: `${box(16, 40, 50, 46, 'Ω')}${motor(134, 48)}${wires(32, 40, 144, 48)}${wires(50, 40, 164, 48)}`,
  held: `${box(8, 34, 40, 24, 'V')}${box(56, 34, 40, 24, 'A')}${motor(122, 52)}<path d="M48,46h8M96,46h12v14h14M28,58v24h94"/><path d="M186,40v58M200,40v58M186,40h14M186,98h14" class="hot"/>`,
  free: `${box(8, 34, 40, 24, 'V')}${box(56, 34, 40, 24, 'A')}${motor(122, 52)}<path d="M48,46h8M96,46h12v14h14M28,58v24h94"/><path d="M192,50c16,8 16,30 0,38m10,1l-11,-1l5,-10" class="hot"/>`,
  lever: `${motor(30, 26)}<path d="M92,43h84v26" class="thick"/>${scales(148, 74)}<path d="M92,56h84m-84,-4v8m84,-8v8"/><text x="132" y="54">lever</text>`,
  rundown: `${motor(16, 48)}<path d="M104,22v76h104M104,34h24C140,80 168,94 200,96" /><path d="M104,34h24C140,80 168,94 200,96" class="hot"/><text x="190" y="114">time</text><text x="126" y="24">speed</text>`,
  coil: `${box(16, 44, 50, 40, 'mH')}<path d="M66,56h24c0,-16 16,-16 16,0c0,-16 16,-16 16,0c0,-16 16,-16 16,0c0,-16 16,-16 16,0h20v22H66"/>`,
  heat: `${motor(60, 56)}<path d="M66,46c-6,-10 6,-14 0,-26M82,46c-6,-10 6,-14 0,-26M98,46c-6,-10 6,-14 0,-26" class="hot"/><circle cx="172" cy="60" r="24"/><path d="M172,60V44M172,60l10,6"/>`,
  turns: `${motor(34, 44)}<circle cx="136" cy="61" r="30"/><path d="M136,61V31" class="hot"/><path d="M174,42a42,42 0 0 1 0,38m-6,-4l5,6l7,-5"/>`,
  stroke: `<rect x="16" y="46" width="90" height="26" rx="4"/><path d="M106,59h78" class="thick"/><path d="M106,88h78m-78,-5v10m78,-10v10"/><path d="M16,104h190M26,104v-6M46,104v-6M66,104v-6M86,104v-6M106,104v-6M126,104v-6M146,104v-6M166,104v-6M186,104v-6"/>`,
  weight: `<rect x="88" y="14" width="44" height="42" rx="4"/><path d="M110,56v22" class="thick"/><path d="M92,78h36l8,30H84z"/><text x="110" y="98">kg</text><path d="M160,84V40m-7,10l7,-10l7,10" class="hot"/>`,
  protractor: `<path d="M40,96a70,70 0 0 1 140,0z"/><path d="M110,96L152,44" class="hot"/><path d="M110,26v10M61,47l7,7M159,47l-7,7M40,96h10M170,96h10"/><circle cx="110" cy="96" r="5"/>`,
  disc: `<ellipse cx="78" cy="56" rx="22" ry="38"/><path d="M78,18h22c30,0 30,76 0,76h-22"/><path d="M40,18v76m-5,-76h10m-10,76h10"/>${scales(146, 82)}`,
  belt: `<circle cx="58" cy="62" r="18"/><circle cx="160" cy="62" r="34"/><path d="M55,44L154,28M55,80L154,96" class="thick"/><path d="M104,36q4,-14 8,0q4,14 8,-2" class="hot"/><circle cx="58" cy="62" r="3"/><circle cx="160" cy="62" r="3"/>`,
};
function drawing(key) {
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  svg.setAttribute('viewBox', '0 0 220 120'); svg.setAttribute('class', 'id-draw'); svg.setAttribute('aria-hidden', 'true');
  svg.innerHTML = DRAWN[key] || '';                                  // fixed drawings of this file, nothing from outside
  return svg;
}

// -- the window ---------------------------------------------------------------------------------------------------------------
function build() {
  if ($('identifier')) return;
  const button = (id, text, act, title, cls) => h('button', { type: 'button', id, class: cls, title, onclick: act }, text);
  const root = h('div', { id: 'identifier', class: 'modal hidden pf', role: 'dialog', 'aria-label': 'Actuator identifier' }, h('div', { class: 'be-box' },
    h('div', { class: 'modal-head' }, h('b', { id: 'id-title' }, 'Identify'), h('span', { class: 'be-actions' },
      button('id-start', 'All kinds', () => leave(start)),
      button('id-mode', '', change),
      button('id-save', 'Save', save, 'Into the library, under My parts, with its readings'),
      button('id-add', 'Add to the schematic', toSchematic, 'Save it and put it on the schematic', 'primary'),
      button('id-x', '✕', () => leave(close), 'Close', 'be-x'))),
    h('div', { id: 'id-body' })));
  ($('ps-stage') || document.body).append(root);
  for (const id of ['id-start', 'id-mode', 'id-save', 'id-add']) $(id).hidden = true;
  root.addEventListener('keydown', (e) => { e.stopPropagation(); if (e.key === 'Escape' && !e.target.matches('input, select, textarea')) leave(close); });
}
async function leave(then) {
  if (d.doc && d.dirty && !await askSure('Discard these measurements?')) return;
  halt();
  d.dirty = false;
  then();
}
export const session = { element: 'identifier', editing: () => Boolean(d.doc), dirty: () => Boolean(d.doc && d.dirty), leave,
  at: () => (d.mode === 'guided' ? (d.at < kindNow().steps.length || !d.result || d.result.missing ? 1 : d.dirty ? 2 : 3) : !d.adv?.result ? 1 : d.dirty ? 2 : 3), restart: () => leave(start) };
const reveal = () => document.dispatchEvent(new CustomEvent('part-studio', { detail: 'identify' }));
function close() { $('identifier').classList.add('hidden'); }
function halt() { clearTimeout(d.poll); if (d.adv?.running) { d.adv.running = false; api('identify/stop', {}).catch(() => undefined); } }

export async function openIdentifier(id = '') {
  build();
  $('identifier').classList.remove('hidden');
  reveal();
  if (session.dirty() && !id) return;                                 // begun earlier and kept
  if (session.dirty() && !await askSure('Discard these measurements?')) return;
  halt(); d.dirty = false;
  $('id-body').replaceChildren(h('div', { class: 'be-wait' }, 'Reading the kinds…'));
  try { await load(); } catch (error) { $('id-body').replaceChildren(h('div', { class: 'be-wait' }, error.message)); return; }
  const saved = id && d.saved.find((p) => p.id === id);
  if (saved) again(saved); else start();
}
async function load() {
  const [info, kinds] = await Promise.all([api('identify'), api('partkinds')]);
  d.info = info;
  d.all = kinds.saved;
  d.saved = kinds.saved.filter((p) => p.identified);
}

// -- the start --------------------------------------------------------------------------------------------------------------------
function start() {
  halt();
  Object.assign(d, { doc: null, result: null, adv: null, loadedId: '', library: null, dirty: false });
  for (const id of ['id-start', 'id-mode', 'id-save', 'id-add']) $(id).hidden = true;
  $('id-title').textContent = 'Identify what you have';
  const card = (title, text, ...rest) => h('section', { class: 'be-card be-wide' }, h('h3', {}, title), h('p', {}, text), ...rest);
  const pick = h('select', { id: 'id-part', 'aria-label': 'The part whose model is fitted', disabled: true }, h('option', { value: '' }, 'looking which parts run alone…')), fit = h('button', { type: 'button', class: 'primary', id: 'id-fit', disabled: true, onclick: () => record(pick.value) }, 'Fit this part…');
  api('identify/parts').then((ids) => {
    const fits = ids.map((id) => lab.partsById[id]).filter(Boolean).sort((p, q) => p.category.localeCompare(q.category) || p.name.localeCompare(q.name));
    pick.replaceChildren(...[...new Set(fits.map((p) => p.category))].map((c) => h('optgroup', { label: c }, fits.filter((p) => p.category === c).map((p) => h('option', { value: p.id, selected: p.id === 'mover_dc_385' }, p.name)))));
    pick.disabled = fit.disabled = !fits.length;
  }).catch(say);
  $('id-body').replaceChildren(h('div', { class: 'be-start' }, h('div', { class: 'pv-bar be-wide' }, viewSwitch()),
    card('Guided: measure it step by step', 'What do you have? Each step says what it takes, a multimeter, a kitchen scale, a phone, and gives its values at once. Leave out what you cannot measure: it is then estimated, and marked as such.',
      entries(Object.entries(d.info.kinds).map(([kind, k]) => entry({ look: lookNamed(k.look), name: k.name, text: k.about, facts: ['guided', `${k.steps.length} steps`], attrs: { onclick: () => fresh(kind) } })))),
    card('Advanced: fit a model to a recording', 'You recorded what the real one did: voltage, speed, current over the time. Any part of the library that runs alone can be fitted to it, the parts with several unknown values too.',
      h('div', { class: 'be-row' }, pick, fit)),
    d.saved.length ? card('Measured before', 'Go on measuring, or correct a reading.', entries(d.saved.map((p) => entry({ look: lookOfPart(lab.partsById[`made_${p.id}`] || lab.partsById[p.base]), name: p.name, text: p.identified.kind ? d.info.kinds[p.identified.kind]?.name || '' : 'fitted to a recording',
      attrs: { onclick: () => again(p) } })))) : null));
}
const newDoc = (name, base, identified) => ({ kind: 'version', id: unusedId(slug(name), d.all), name, description: '', base, values: {}, firmware: '', identified });
function fresh(kind) {
  const k = d.info.kinds[kind];
  Object.assign(d, { doc: newDoc(`My ${k.name.split(',')[0].replace(/^[A-Z](?=[a-z])/, (c) => c.toLowerCase())}`, k.base, { kind, answers: {} }), at: 0, result: null });
  guided();
}
function again(saved) {
  const { library, ...doc } = structuredClone(saved);
  Object.assign(d, { doc, loadedId: doc.id, library, at: 0, result: null, dirty: false });
  if (doc.identified.kind) { d.at = d.info.kinds[doc.identified.kind].steps.length; guided(); } else record(doc.base, doc);
}
/** What was measured, and over it what a recording told better. */
const all = () => ({ ...(d.result?.values || {}), ...(d.doc.identified.fitted || {}) });

function about(extra = []) {
  const { doc } = d;
  return [h('h3', { 'data-seg': 'what' }, 'What it is'),
    field('Name', h('input', { id: 'id-name', value: doc.name, oninput: (e) => { doc.name = e.target.value; if (!d.loadedId) doc.id = unusedId(slug(doc.name), d.all); d.dirty = true; title(); } })),
    libraryChoice(d.info.libraries, d.library, (l) => { d.library = l; d.dirty = true; }, field), ...extra];
}
function title() {
  const kind = d.doc.identified.kind;
  $('id-title').textContent = d.mode === 'guided' ? `Measure: ${d.doc.name}` : `Fit to a recording: ${d.doc.name}`;
  $('id-mode').textContent = d.mode === 'guided' ? 'Refine with a recording…' : 'Back to the steps';
  $('id-mode').title = d.mode === 'guided' ? 'Advanced: fits the values to what the real one did' : 'The guided measurements';
  $('id-mode').hidden = !kind;
  for (const id of ['id-start', 'id-save', 'id-add']) $(id).hidden = false;
  ready();
}
function ready() {
  const ok = d.mode === 'guided' ? Boolean(d.result && !d.result.missing) : Boolean(d.doc.identified.fitted || (d.doc.identified.kind && d.result?.values));
  for (const id of ['id-save', 'id-add']) $(id).disabled = !ok;
  if (d.mode === 'guided') $('id-mode').disabled = !ok;
}
function change() { halt(); if (d.mode === 'guided') record(d.result.base); else guided(); }

// -- guided ---------------------------------------------------------------------------------------------------------------------------
const kindNow = () => d.info.kinds[d.doc.identified.kind];
const complete = (s) => { const a = d.doc.identified.answers[s.id]; return (d.result?.done || []).includes(s.id) && Boolean(a); };
function guided() {
  d.mode = 'guided';
  $('id-body').replaceChildren(h('div', { class: 'be-edit pf-edit id-edit' }, h('div', { class: 'be-side', id: 'id-left' }), h('div', { class: 'be-main id-main', id: 'id-step' }), h('div', { class: 'be-side', id: 'id-right' })));
  title(); left(); stepPage(); right(); soon(0);
}
function left() {
  const steps = kindNow().steps, item = (k, name, small, cls) => h('button', { type: 'button', class: `id-item ${cls}`, 'aria-current': k === d.at ? 'step' : null, onclick: () => go(k) }, h('i', { 'aria-hidden': 'true' }), h('span', {}, h('b', {}, name), h('small', {}, small)));
  $('id-left').replaceChildren(...about([h('h3', { 'data-seg': 'behaves' }, 'Measure'), h('div', { class: 'id-steps' }, steps.map((s, k) => item(k, s.title, s.need ? `needed: ${s.gives}` : s.gives, complete(s) ? 'done' : s.need ? 'need' : '')),
    item(steps.length, 'Result', 'the values, against your readings', d.result && !d.result.missing ? 'done' : ''))]).filter(Boolean));
}
function marks() { const steps = kindNow().steps; [...document.querySelectorAll('#id-left .id-item')].forEach((b, k) => { const done = k < steps.length ? complete(steps[k]) : Boolean(d.result && !d.result.missing); b.classList.toggle('done', done); if (k < steps.length) b.classList.toggle('need', !done && steps[k].need); }); }
function go(k) { d.at = k; for (const [n, b] of [...document.querySelectorAll('#id-left .id-item')].entries()) if (n === k) b.setAttribute('aria-current', 'step'); else b.removeAttribute('aria-current'); stepPage(); $('id-step').scrollTop = 0; }

function stepPage() {
  const steps = kindNow().steps, s = steps[d.at], main = $('id-step');
  const nav = h('div', { class: 'be-row id-nav' }, d.at ? h('button', { type: 'button', onclick: () => go(d.at - 1) }, '‹ Before') : null, s ? h('button', { type: 'button', class: 'primary', id: 'id-next', onclick: () => go(d.at + 1) }, d.at + 1 < steps.length ? 'Next step ›' : 'To the result ›') : null,
    s && !s.need ? h('small', {}, 'Cannot measure this? Go on: it is estimated.') : null);
  if (!s) { main.replaceChildren(h('div', { id: 'id-result', class: 'id-page' }), nav); return outcome(); }
  const answers = d.doc.identified.answers;
  main.replaceChildren(h('div', { class: 'id-page' },
    h('div', { class: 'id-head' }, drawing(s.picture), h('div', {}, h('h2', {}, s.title), h('p', { class: 'ps-soft' }, `Gives: ${s.gives}.`), h('p', { class: 'ps-soft' }, `You need: ${s.needs}.`))),
    h('ol', { class: 'id-how' }, s.how.map((t) => h('li', {}, t))),
    s.rows ? readings(s, answers) : h('div', { class: 'id-fields' }, s.fields.map((f) => field(f.label, h('span', { class: 'id-in' }, input(f, () => answers[s.id], () => (answers[s.id] ??= {})), f.unit ? h('em', {}, f.unit) : null), f.hint))),
    h('div', { id: 'id-now' })), nav);
  here();
}
function input(f, read, write) {
  const put = (v) => { write()[f.id] = v; d.dirty = true; soon(); };
  if (f.choices) { const s = h('select', { 'aria-label': f.label, onchange: (e) => put(e.target.value) }, h('option', { value: '' }, 'choose…'), f.choices.map(([v, t]) => h('option', { value: v }, t))); s.value = read()?.[f.id] ?? ''; return s; }
  return h('input', { inputmode: 'decimal', autocomplete: 'off', 'aria-label': `${f.label}${f.unit ? `, ${f.unit}` : ''}`, title: f.hint || null, value: read()?.[f.id] ?? '', oninput: (e) => put(e.target.value.trim()) });
}
/** Several readings of the same kind, one below the other. */
function readings(s, answers) {
  const rows = (answers[s.id] ??= { rows: [] }).rows, table = h('table', { class: 'id-table' });
  while (rows.length < s.rows) rows.push({});
  const fill = () => table.replaceChildren(h('thead', {}, h('tr', {}, s.fields.map((f) => h('th', { title: f.hint || null }, f.label, f.unit ? h('small', {}, ` ${f.unit}`) : null)), h('th', {}))),
    h('tbody', {}, rows.map((row, k) => h('tr', {}, s.fields.map((f) => h('td', {}, input(f, () => row, () => row))), h('td', {}, rows.length > 1 ? h('button', { type: 'button', title: 'Remove this reading', 'aria-label': `Remove reading ${k + 1}`, onclick: () => { rows.splice(k, 1); d.dirty = true; fill(); soon(); } }, '✕') : null)))));
  fill();
  return h('div', {}, table, h('button', { type: 'button', onclick: () => { rows.push({}); fill(); table.querySelector('tbody tr:last-child input')?.focus(); } }, '＋ Another reading'));
}

function soon(wait = 250) { clearTimeout(d.timer); d.timer = setTimeout(work, wait); }
async function work() {
  const doc = d.doc, now = ++d.order;
  if (!doc?.identified.kind) return;
  try {
    const result = await api('identify/work', { kind: doc.identified.kind, answers: doc.identified.answers });
    if (now !== d.order || d.doc !== doc) return;
    d.result = result;
    if (!result.missing) doc.base = result.base;
    if (d.mode !== 'guided') return;
    marks(); right(); ready(); here(); outcome();
  } catch (error) { say(error); }
}
const finding = (n) => h('p', { class: `be-finding ${n.level}` }, n.text);
/** Under the step: what this one says now. */
function here() {
  const at = $('id-now'), s = kindNow().steps[d.at], r = d.result;
  if (!at || !s) return;
  const mine = r?.missing && r.missing.toLowerCase().startsWith(s.title.toLowerCase());
  at.replaceChildren(...(mine && Object.keys(d.doc.identified.answers[s.id] || {}).some((k) => k !== 'rows' || d.doc.identified.answers[s.id].rows.some((q) => Object.values(q).some(Boolean))) ? [finding({ level: 'warning', text: r.missing })] : []));
}
const shown = (r) => r.table.filter((v) => !(v.how === 'estimated' && v.value === 0) || v.name in (d.doc.identified.fitted || {}));
function rowsOf(r) {
  const fitted = d.doc.identified.fitted || {};
  return h('table', { class: 'id-values' }, shown(r).map((v) => { const better = v.name in fitted, unit = unitOf(v.name, r.base);
    return h('tr', { class: better ? 'fitted' : v.how, title: better ? 'found in the recording' : v.from }, h('td', {}, words(v.name)), h('td', {}, nice(better ? fitted[v.name] : v.value, unit, better ? null : v.error)), h('td', {}, better ? 'recorded' : v.how)); }));
}
function right() {
  const pane = $('id-right'), r = d.result;
  if (!pane) return;
  if (!r || r.missing) { pane.replaceChildren(h('h3', { 'data-seg': 'checks' }, 'So far'), h('p', { class: 'be-finding' }, r ? `Still needed. ${r.missing[0].toUpperCase()}${r.missing.slice(1)}.` : 'Reading…')); return; }
  pane.replaceChildren(h('h3', { 'data-seg': 'checks' }, 'So far'), rowsOf(r), h('p', { class: 'ps-soft' }, 'Point at a row to see where it comes from. ± is how far usual errors of such readings carry.'), ...r.notes.map(finding));
}
/** The last page: all values, the model against the readings, and what it does at its voltage. */
function outcome() {
  const at = $('id-result'), r = d.result;
  if (!at) return;
  if (!r || r.missing) { at.replaceChildren(h('h2', {}, 'Not yet'), h('p', { class: 'be-finding warning' }, r?.missing || 'Reading…')); return; }
  const off = (c) => (c.off === null || c.off === undefined ? '' : `${(c.off * 100).toFixed(c.off < 0.1 ? 1 : 0)} %`), count = r.table.filter((v) => v.how === 'measured').length;
  at.replaceChildren(h('h2', {}, d.doc.name), h('p', {}, `${count} values from your readings, ${shown(r).length - count} estimated.`),
    r.compare.length ? h('h3', { 'data-seg': 'checks' }, 'The model against your readings') : '',
    r.compare.length ? h('table', { class: 'id-table id-compare' }, h('thead', {}, h('tr', {}, ['', 'measured', 'model', 'off'].map((t) => h('th', {}, t)))), h('tbody', {}, r.compare.map((c) => h('tr', { class: (c.off || 0) > 0.12 ? 'far' : '' }, h('td', {}, c.what), h('td', {}, `${digits(c.measured)} ${c.unit}`), h('td', {}, `${digits(c.model)} ${c.unit}`), h('td', {}, off(c)))))) : '',
    ...(r.curve ? curve(r.curve) : []),
    h('p', { class: 'ps-soft' }, 'Save it, or add it to the schematic. For friction, inertia and play that depend on the movement, refine it with a recording.'));
}
function curve(c) {
  const wide = Math.min(760, Math.max(360, ($('id-step')?.clientWidth || 640) - 40)), of = (name, values, unit) => chart({ time: c.torque, outputs: { [name]: values } }, [name], unit, wide, (t) => nice(t, 'N·m'));
  return [h('h3', { 'data-seg': 'behaves' }, `What it does at ${digits(c.volts)} V, over the torque asked of it`), of('speed', c.rpm, 'rpm'), of('current', c.current, 'A'), of('power', c.power, 'W')];
}

// -- advanced: fit to a recording ----------------------------------------------------------------------------------------------------------
const IN = { V: [['V', 1], ['mV', 1e-3]], A: [['A', 1], ['mA', 1e-3]], 'rad/s': [['rad/s', 1], ['rpm', Math.PI / 30], ['°/s', Math.PI / 180]], rpm: [['rpm', 1], ['rad/s', 30 / Math.PI]], rad: [['rad', 1], ['°', Math.PI / 180], ['turns', 2 * Math.PI]], deg: [['°', 1], ['rad', 180 / Math.PI]],
  m: [['m', 1], ['mm', 1e-3]], 'm/s': [['m/s', 1], ['mm/s', 1e-3]], N: [['N', 1], ['g', 9.80665e-3], ['kg', 9.80665]], 'N*m': [['N·m', 1], ['mN·m', 1e-3], ['kg·cm', 0.0980665]], s: [['s', 1], ['ms', 1e-3], ['µs', 1e-6]], W: [['W', 1], ['mW', 1e-3]] };
const near = (list, factor) => list.findIndex(([, f]) => Math.abs(f / Math.abs(factor) - 1) < 1e-6);
async function record(part, doc = null) {
  halt();
  d.mode = 'advanced';
  if (!d.doc) d.doc = newDoc(`My ${lab.partsById[part]?.name || part}`, part, { kind: '', fitted: null });
  const begin = doc ? { ...doc.values, ...(doc.identified.fitted || {}) } : all();
  $('id-body').replaceChildren(h('div', { class: 'be-wait' }, 'Reading the part…'));
  title();
  try {
    const told = await api('identify/part', { id: part }), kept = d.adv?.part === part ? d.adv : null;
    d.adv = kept || { part, about: told, rec: null, time: null, inputs: {}, outputs: {}, held: {}, from: '', to: '', free: {}, start: begin, result: null, running: false, source: 'file' };
    if (!kept) for (const v of told.values) { const value = typeof begin[v.name] === 'number' ? begin[v.name] : v.value; d.adv.free[v.name] = { on: false, value, ...(value === v.value ? { low: v.low, high: v.high } : { low: value > 0 ? value / 30 : 0, high: v.name.includes('efficiency') ? 1 : value * 30 }) }; }
  } catch (error) { $('id-body').replaceChildren(h('div', { class: 'be-wait' }, error.message)); return; }
  $('id-body').replaceChildren(h('div', { class: 'be-edit pf-edit id-edit id-advanced' }, h('div', { class: 'be-side', id: 'id-left' }), h('div', { class: 'be-main id-main', id: 'id-step' }), h('div', { class: 'be-side', id: 'id-right' })));
  source(); show(); values();
}
/** The left side: the recording, and what its columns are. */
function source() {
  const v = d.adv, from = (id, name) => h('button', { type: 'button', 'aria-pressed': String(v.source === id), onclick: () => { v.source = id; source(); } }, name);
  const sources = { file: () => [h('input', { type: 'file', id: 'id-file', accept: '.csv,.tsv,.txt,.log', 'aria-label': 'The recording', onchange: async (e) => { const f = e.target.files[0]; if (f) take({ text: await f.text(), name: f.name }); } }), h('p', { class: 'ps-soft' }, 'CSV or text: a column for the time, one for each signal. Commas, semicolons or tabs, or lines like speed=12.')],
    paste: () => { const area = h('textarea', { rows: 6, placeholder: 'time_ms,voltage_V,rpm\n0,12,0\n10,12,85', 'aria-label': 'The recording as text' }); return [area, h('button', { type: 'button', onclick: () => take({ text: area.value, name: 'pasted' }) }, 'Take it')]; },
    run: () => { const pick = h('select', { 'aria-label': 'A run of the Lab' }, h('option', {}, 'reading…')); api('runs').then((list) => { const rows = Array.isArray(list) ? list : list.runs || []; pick.replaceChildren(...rows.map((r) => h('option', { value: r.id }, `${r.name || r.project || r.id} ${r.label || ''}`.trim()))); if (!rows.length) pick.replaceChildren(h('option', { value: '' }, 'none kept yet')); }).catch(say); return [pick, h('button', { type: 'button', onclick: () => pick.value && take({ run: pick.value, name: `run ${pick.value}` }) }, 'Take it')]; },
    board: () => board() };
  $('id-left').replaceChildren(...about([h('h3', { 'data-seg': 'connects' }, 'Recording'), h('div', { class: 'be-row id-tabs' }, from('file', 'File'), from('paste', 'Text'), from('run', 'Lab run'), from('board', 'Board')), ...sources[v.source](), ...(v.rec ? columns() : [])]).filter(Boolean));
}
async function take(body) {
  const v = d.adv;
  try {
    v.rec = await api('identify/read', body);
    v.time = { ...v.rec.time }; v.from = v.to = ''; v.result = null;
    if (!v.time.column) toast('Say which column is the time', true);
    Object.assign(v, await api('identify/assign', { record: v.rec.id, part: v.part }));
    source(); show(); values();
  } catch (error) { say(error); }
}
function columns() {
  const v = d.adv, { rec } = v, names = [['', '–'], ...rec.columns.map((c) => [c, c])], pick = (value, list, act, label) => h('select', { 'aria-label': label, onchange: (e) => { act(e.target.value); changed(); } }, list.map(([id, name]) => h('option', { value: id, selected: id === value }, name)));
  const changed = () => { v.result = null; source(); show(); };
  const units = (row, unit, label) => { const list = IN[unit]; if (!list) return h('span', {}, unit || ''); const at = Math.max(0, near(list, row.factor)); return pick(String(at), list.map(([n], k) => [String(k), n]), (k) => { row.factor = Math.sign(row.factor || 1) * list[k][1]; }, `Unit of ${label}`); };
  const line = (group, pin) => { const row = v[group][pin.name]; return h('div', { class: 'id-map' }, h('code', { title: pin.unit }, pin.name), pick(row?.column || '', names, (c) => { if (c) v[group][pin.name] = { factor: 1, offset: 0, ...row, column: c }; else delete v[group][pin.name]; }, `Column of ${pin.name}`),
    row ? units(row, pin.unit, pin.name) : group === 'inputs' ? h('input', { inputmode: 'decimal', placeholder: 'as usual', title: `It stays at this value${pin.unit ? `, ${pin.unit}` : ''}`, 'aria-label': `${pin.name} stays at`, value: v.held[pin.name] ?? '', onchange: (e) => { v.held[pin.name] = e.target.value.trim().replace(',', '.'); v.result = null; } }) : h('span', {}),
    row ? h('button', { type: 'button', title: 'It counts the other way round', 'aria-pressed': String(row.factor < 0), onclick: () => { row.factor = -row.factor; changed(); } }, '±') : h('span', {})); };
  const cut = (key, label) => h('input', { inputmode: 'decimal', 'aria-label': label, placeholder: key === 'from' ? '0' : digits(rec.seconds * (v.time.column === rec.time.column ? v.time.factor / (rec.time.factor || 1) : 1)), value: v[key], onchange: (e) => { v[key] = e.target.value.trim().replace(',', '.'); v.result = null; } });
  return [h('p', { class: 'ps-soft' }, `${rec.name}: ${rec.rows} lines.`), h('div', { class: 'id-map' }, h('b', {}, 'time'), pick(v.time.column, names, (c) => { v.time.column = c; }, 'Column of the time'), units(v.time, 's', 'the time'), h('span', {})),
    h('h4', {}, 'What went in'), ...v.about.inputs.map((p) => line('inputs', p)), h('h4', {}, 'What came out (at least one)'), ...v.about.outputs.map((p) => line('outputs', p)), h('h4', {}, 'Which part of it, s'), h('div', { class: 'be-row' }, cut('from', 'From, s'), ' to ', cut('to', 'To, s'))];
}
/** A board that makes the recording: the sketch, then its port. Nothing is opened before the button is pressed. */
function board() {
  const v = d.adv, s = (v.sketch ??= {}), text = h('textarea', { rows: 8, readonly: true, spellcheck: 'false', 'aria-label': 'The Arduino sketch', hidden: true }), pick = h('select', { 'aria-label': 'Port of the board' }, h('option', { value: '' }, 'reading…')), said = h('p', { class: 'ps-soft', id: 'id-heard' }, '');
  const one = (key, label, usual) => field(label, h('input', { value: s[key] ?? '', placeholder: usual, onchange: (e) => { s[key] = e.target.value.trim(); } }));
  api('identify/ports').then((list) => pick.replaceChildren(h('option', { value: '' }, list.length ? 'choose the port…' : 'nothing is plugged in'), ...list.map((p) => h('option', { value: p.port, disabled: !p.usable, title: p.note }, `${p.name} (${p.port})`)))).catch(say);
  const listen = async () => {
    if (!pick.value) return toast('Choose the port of the board first', true);
    if (!await askSure(`Record from ${pick.value}?\nThe letter g is sent to it. With the sketch from here the motor starts at once and turns both ways: hold it well, keep hands and cables away, and have its switch at hand.`)) return;
    try { await api('identify/listen', { port: pick.value, baud: 250000, seconds: 30, go: true }); heard(); } catch (error) { say(error); }
  };
  const heard = async () => {
    if (d.adv !== v || !$('id-heard')) return;
    try {
      const { listen: now } = await api('identify/now');
      $('id-heard').textContent = now.state === 'failed' ? now.said : `${now.state}, ${now.lines} lines ${now.last}`;
      if (now.state === 'done') { if (now.lines > 3) await take({ text: now.text, name: 'from the board' }); else toast('The board sent nothing to use', true); } else if (now.state !== 'failed') setTimeout(heard, 400);
    } catch (error) { say(error); }
  };
  return [h('p', { class: 'ps-soft' }, 'For a brushed motor on an H-bridge with an encoder and a current sensor. The sketch drives it through steps and prints a table.'),
    h('details', {}, h('summary', {}, '1. The sketch'), one('supply', 'Supply, V', '12'), one('counts', 'Edges a turn', '22'), one('pwm', 'PWM pin', '9'), one('way', 'Direction pin', '8'), one('a', 'Encoder A', '2'), one('b', 'Encoder B', '3'), one('amp', 'Current pin', 'A0'), one('per_amp', 'Sensor, V/A', '0.185'), one('zero', 'Sensor at 0 A, V', '2.5'), one('most', 'Largest duty', '0.8'),
      h('button', { type: 'button', onclick: async () => { try { text.value = (await api('identify/sketch', s)).text; text.hidden = false; text.select(); } catch (error) { say(error); } } }, 'Write the sketch'), text, h('p', { class: 'ps-soft' }, 'Copy it into the Arduino IDE and upload it. It moves nothing until the letter g comes.')),
    h('h4', {}, '2. Record'), pick, h('div', { class: 'be-row' }, h('button', { type: 'button', onclick: listen }, 'Start the recording…'), h('button', { type: 'button', onclick: () => api('identify/stop', { what: 'listen' }).catch(say) }, 'Stop')), said];
}

/** The middle: the recording, and the model over it. */
function show() {
  const v = d.adv, main = $('id-step');
  if (!main) return;
  const wide = Math.min(900, Math.max(360, main.clientWidth - 40)), r = v.result, page = h('div', { class: 'id-page' });
  if (!v.rec) page.append(h('h2', {}, 'Fit it to a recording'), h('p', {}, 'Take a recording of the real thing at the left. The model of this part is then run with the same inputs, and its values are changed until it does the same.'),
    h('ul', { class: 'id-how' }, h('li', {}, 'Steps of different size, both ways, with pauses in between: that shows friction, inertia and winding apart.'), h('li', {}, 'Voltage and speed are the least. With the current as well, resistance and motor constant are told apart.'), h('li', {}, '200 lines a second or more; 2 to 20 seconds are enough.')));
  else if (!r) {
    page.append(h('h2', {}, v.rec.name), h('p', { class: 'ps-soft' }, 'The recording as it is. Say at the left which column is what.'));
    const t = v.time.column && v.rec.preview[v.time.column], first = t?.find((x) => x !== null) ?? 0, k = v.time.factor || 1, time = t ? t.map((x) => ((x ?? first) - first) * k) : Object.values(v.rec.preview)[0].map((_, i) => i);
    for (const c of v.rec.columns.filter((n) => n !== v.time.column).slice(0, 6)) page.append(chart({ time, outputs: { [c]: v.rec.preview[c].map((x) => x ?? 0) } }, [c], '', wide));
  } else {
    page.append(h('h2', {}, 'The model against the recording'), ...r.fits.map((f) => h('p', {}, h('b', {}, words(f.name)), `: ${f.seen === null ? 'does not change' : `${(100 * f.seen).toFixed(1)} % fit`}${f.unseen !== null && f.unseen !== undefined ? `, ${(100 * f.unseen).toFixed(1)} % on the last part, which it had not seen` : ''}.`)), ...r.notes.map(finding));
    for (const [name, c] of Object.entries(r.curves)) page.append(h('h3', {}, words(name)), chart({ time: r.time, outputs: { measured: c.measured, model: c.model } }, ['measured', 'model'], v.about.outputs.find((p) => p.name === name)?.unit || '', wide));
    for (const [name, c] of Object.entries(r.inputs)) page.append(chart({ time: r.time, outputs: { [name]: c } }, [name], v.about.inputs.find((p) => p.name === name)?.unit || '', wide));
  }
  main.replaceChildren(page);
}
/** The right side: which values to look for, and what was found. */
function values() {
  const v = d.adv, pane = $('id-right');
  if (!pane) return;
  const found = new Map((v.result?.table || []).map((r) => [r.name, r])), on = Object.values(v.free).filter((f) => f.on).length;
  const number = (f, key, name) => h('input', { inputmode: 'decimal', 'aria-label': `${words(name)}, ${key}`, value: f[key] === 0 ? '0' : Number(Number(f[key]).toPrecision(5)), onchange: (e) => { const x = Number(e.target.value.trim().replace(',', '.')); if (Number.isFinite(x)) f[key] = x; else values(); } });
  pane.replaceChildren(h('h3', { 'data-seg': 'behaves' }, 'Which values to find'), h('p', { class: 'ps-soft' }, 'Ticked ones are looked for between their limits; the others stay as they are and count as right.'),
    h('div', { class: 'be-row' }, h('button', { type: 'button', id: 'id-choose', disabled: !v.rec || v.running, title: 'Those that this recording can tell', onclick: choose }, 'Choose for me'), h('button', { type: 'button', class: 'primary', id: 'id-find', disabled: !v.rec || v.running || !on, onclick: find }, 'Find them'), v.running ? h('button', { type: 'button', onclick: () => api('identify/stop', {}).catch(say) }, 'Stop') : null),
    h('p', { class: 'ps-soft', id: 'id-progress' }, v.said || ''),
    h('table', { class: 'id-values id-free' }, Object.entries(v.free).map(([name, f]) => { const r = found.get(name), unit = unitOf(name, v.part); return [
      h('tr', { class: f.on ? 'measured' : '' }, h('td', {}, h('label', { class: 'pf-tick' }, h('input', { type: 'checkbox', checked: f.on, disabled: v.running, onchange: (e) => { f.on = e.target.checked; values(); } }), words(name))), h('td', {}, r ? nice(r.value, unit, r.unseen ? null : r.error) : h('span', { class: 'id-in' }, number(f, 'value', name), h('em', {}, unit)))),
      f.on ? h('tr', { class: 'id-limits' }, h('td', { colspan: 2 }, 'between ', number(f, 'low', name), ' and ', number(f, 'high', name), r?.unseen ? h('b', {}, ' not seen') : null)) : null]; })),
    d.doc.identified.fitted ? h('p', { class: 'be-finding ok' }, 'Found values are in the part. ', h('button', { type: 'button', onclick: () => { d.doc.identified.fitted = null; v.result = null; d.dirty = true; show(); values(); ready(); } }, 'Forget them')) : '');
}
const asked = () => { const v = d.adv; return { part: v.part, record: v.rec.id, time: v.time, inputs: v.inputs, outputs: v.outputs, held: v.held, from: v.from, to: v.to, values: { ...v.start, ...Object.fromEntries(Object.entries(v.free).map(([n, f]) => [n, f.value])) } }; };
async function choose() {
  const v = d.adv;
  v.said = 'Trying each value on this recording…'; v.running = true; values();
  try { const { names } = await api('identify/choose', asked()); for (const [n, f] of Object.entries(v.free)) f.on = names.includes(n); v.said = names.length ? `${names.length} values show in this recording.` : 'No value shows in this recording.'; } catch (error) { v.said = ''; say(error); }
  v.running = false; if (d.adv === v) values();
}
async function find() {
  const v = d.adv, free = Object.fromEntries(Object.entries(v.free).filter(([, f]) => f.on).map(([n, f]) => [n, [f.low, f.high]]));
  v.running = true; v.said = 'Starting…'; v.result = null; values();
  try { await api('identify/fit', { ...asked(), free }); watch(v); } catch (error) { v.running = false; v.said = ''; say(error); values(); }
}
async function watch(v) {
  if (d.adv !== v || !v.running) return;
  try {
    const { fit } = await api('identify/now');
    if (d.adv !== v) return;
    if (fit.state === 'working') { v.said = `${fit.said}; ${fit.runs} runs of the model${fit.error ? `, off by ${(100 * fit.error).toFixed(1)} % of the signals` : ''}`; if ($('id-progress')) $('id-progress').textContent = v.said; d.poll = setTimeout(() => watch(v), 400); return; }
    v.running = false;
    if (fit.state === 'done') {
      v.result = fit.result; v.said = `Done: ${fit.runs} runs in ${fit.seconds.toFixed(0)} s.`;
      const kept = fit.result.table.filter((r) => !r.unseen);         // what the recording cannot tell stays as it was
      for (const r of kept) v.free[r.name].value = r.value;
      const held = Object.fromEntries(Object.entries(v.free).filter(([n, f]) => !f.on && v.about.values.find((q) => q.name === n)?.value !== f.value).map(([n, f]) => [n, f.value]));
      d.doc.identified.fitted = { ...(d.doc.identified.kind ? {} : held), ...(d.doc.identified.fitted || {}), ...Object.fromEntries(kept.map((r) => [r.name, r.value])) };
      d.dirty = true;
    } else { v.said = fit.said; if (fit.state === 'failed') toast(fit.said, true); }
    show(); values(); ready();
  } catch (error) { v.running = false; say(error); values(); }
}

// -- saving -------------------------------------------------------------------------------------------------------------------------------
/** A belt's picture gets the size of the real one. */
async function shape(doc) {
  const v = doc.values, mm = (x) => Number((x * 1000).toFixed(2)), sizes = doc.base === 'belt_axis' ? { pulley: v.pulley, length: v.length } : doc.base.startsWith('belt_') ? { small: v.pulley_in, large: v.pulley_out, centres: v.centres } : null;
  if (!sizes || (doc.body && !doc.identified.shaped)) return;
  const body = await modelOf(lab.partsById[doc.base]);
  for (const p of body?.params || []) if (sizes[p.name] > 0) Object.assign(p, { value: mm(sizes[p.name]), min: Math.min(p.min, mm(sizes[p.name])), max: Math.max(p.max, mm(sizes[p.name])) });
  if (body) { doc.body = body; doc.identified.shaped = true; }
}
async function save() {
  const { doc } = d;
  $('id-title').textContent = `Saving ${doc.name}…`;
  try {
    if (!doc.name.trim()) throw new Error('Give it a name first');
    if (d.loadedId !== doc.id && d.all.some((p) => p.id === doc.id) && !await askSure(`Replace the saved part ${doc.id}?`)) return false;
    if (d.mode === 'guided') { clearTimeout(d.timer); await work(); if (d.result?.missing) throw new Error(d.result.missing); }
    doc.values = { ...(d.adv && !doc.identified.kind ? d.adv.start : {}), ...all() };
    await shape(doc);
    const done = await api('partkind/save', { doc, library: d.library });
    d.loadedId = done.doc.id; doc.id = done.doc.id; d.dirty = false;
    lab.parts = done.parts;
    document.dispatchEvent(new CustomEvent('parts-changed'));
    await load();
    toast(`${done.doc.name} is in the library, under My parts`);
    return true;
  } catch (error) { say(error); return false; } finally { if (d.doc === doc) title(); }
}
async function toSchematic() {
  if (!lab.graph) return toast('Open or create a project first', true);
  if ((d.dirty || !d.loadedId) && !await save()) return;
  try {
    const { placePart } = await import('./place.js'), nodes = lab.graph.nodes || [];
    const node = await placePart(`made_${d.loadedId}`, nodes.length ? Math.min(...nodes.map((n) => n.x)) + 80 : 320, nodes.length ? Math.max(...nodes.map((n) => n.y)) + 160 : 80);
    close();
    document.dispatchEvent(new CustomEvent('catalog:added', { detail: node.id }));
  } catch (error) { say(error); }
}
document.addEventListener('identify-open', (e) => openIdentifier(e.detail || ''));
