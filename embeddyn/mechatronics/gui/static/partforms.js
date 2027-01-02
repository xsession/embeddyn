// embeddyn Lab: the specialised editors of Add component (partstudio.js), one for each category of the library:
//   electrical   a circuit, drawn (circuitsketch.js) or written as a SPICE script, run by ngspice
//   thermal      bodies that get warm and the heat paths between them
//   mechanical   inertias or masses on springs, dampers and gears
//   environment  what acts from outside, over the time: points to drag, sine, step, ramp, pulse, noise
//   source, instrument, scene   the Lab's own controls, instruments and 3-D bodies, set up, tried and named
//   bus          a named bus, with the parts that speak on it
//   mechanism    links and joints in space, and   system   parts and systems wired to a larger one (machinebuilder.js)
//   version      one's own version of a ready part: other values, other firmware
// They share one frame: a start page, then on the left what it is, in the middle its picture and its test run, on the
// right its pins and what is wrong. The server checks, runs and saves (gui/partkinds.py); a part is <id>.part.json.
import * as body from './bodybuilder.js';
import { askSure } from './browse.js';
import { ELEMENTS, sketch } from './circuitsketch.js';
import { libraryChoice } from './libraries.js';
import * as machine from './machinebuilder.js';
import * as panel from './panelbuilder.js';
import { refill } from './refill.js';
import { entries, entry, lookOfDoc, lookOfModel, lookOfPart, modelOf, picture, viewSwitch } from './partviews.js';
import { antennaKind } from './antennadesign.js';
import { detectorKind } from './detectordesign.js';
import { cameraFor, orbit, paint } from './render3d.js';
import { previewBodies } from './scene3d.js';
import { api, DOMAIN_COLORS, emit, GLYPHS, KIND_COLORS, markDirty, state as lab, toast, TRACE_COLORS } from './store.js';

const $ = (id) => document.getElementById(id);
const NS = 'http://www.w3.org/2000/svg';
function h(tag, attrs = {}, ...children) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v === undefined || v === null || v === false) continue;
    if (k.startsWith('on')) e.addEventListener(k.slice(2), v);
    else if (k === 'class') e.className = v;
    else if (k in e && k !== 'list') e[k] = v;
    else e.setAttribute(k, v);
  }
  e.append(...children.flat(Infinity).filter((c) => c !== null && c !== undefined && c !== false));
  return e;
}
const s = (tag, attrs = {}, ...children) => { const e = document.createElementNS(NS, tag); for (const [k, v] of Object.entries(attrs)) if (v !== null && v !== undefined) e.setAttribute(k, v); e.append(...children.filter((c) => c !== null && c !== undefined)); return e; };
const field = (label, input, hint) => h('label', { class: 'be-field', title: hint || null }, h('span', {}, label), input);
const slug = (text) => { const t = String(text).toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_+|_+$/g, ''); return /^[a-z]/.test(t) ? t : `part_${t}`.replace(/_$/, ''); };
const free = (base, taken) => { let n = 1, name = base; while (taken.includes(name)) name = `${base}${++n}`; return name; };
const heading = (seg, text, ...rest) => h('h3', { 'data-seg': seg, 'data-seg-own': '1' }, text, ...rest);
const short = (v) => { const n = Number(v); return Number.isFinite(n) ? String(Number(n.toPrecision(4))) : String(v); };
const select = (options, value, onchange, attrs = {}) => h('select', { ...attrs, onchange: (e) => onchange(e.target.value) }, options.map((o) => { const [v, t] = Array.isArray(o) ? o : [o, o]; return h('option', { value: v, selected: String(v) === String(value) }, t); }));

let info = null;                                             // what the server has: saved, bases, libraries
const load = async () => { info = await api('partkinds'); };

const runs = (ed) => ed.d.runs && ed.checked?.runs !== false;      // a version of a board has nothing to run alone

// -- one frame for all of them ---------------------------------------------------------------------------------------------
/** An editor for `kind`. `d` says what is special about it: starts, form(ed), picture(ed), and so on. */
function editor(kind, d) {
  const ed = { kind, doc: null, loadedId: '', library: null, dirty: false, checked: null, result: null, timer: 0, order: 0, running: false, again: false };
  const id = `made-${kind}`, put = (key) => $(`${id}-${key}`);
  Object.assign(ed, { put, changed, refresh, form, named, d });

  function build() {
    if ($(id)) return;
    $('ps-stage').append(h('div', { id, class: 'modal hidden pf', role: 'group', 'aria-label': d.title }, h('div', { class: 'be-box' },
      h('div', { class: 'modal-head' }, h('b', { id: `${id}-title` }, d.title), h('span', { class: 'be-actions' },
        h('button', { id: `${id}-start`, onclick: () => leave(start) }, 'Start over'),
        h('button', { id: `${id}-apply`, class: 'primary', hidden: true, onclick: apply }, 'Apply'),
        h('button', { id: `${id}-save`, title: 'Keep it in the library, under My parts', onclick: save }, 'Save'),
        h('button', { id: `${id}-add`, class: 'primary', title: 'Save it and put it on the schematic', onclick: toSchematic }, 'Add to the schematic'))),
      h('div', { id: `${id}-body`, class: 'pf-body' }))));
    $(id).addEventListener('keydown', (e) => { if ((e.ctrlKey || e.metaKey) && e.key === 's' && ed.doc) { e.preventDefault(); e.stopPropagation(); if (ed.shape) apply(); else save(); } });
  }
  async function leave(then) {
    if (ed.doc && ed.dirty && !await askSure(`Discard the changes to this ${d.title.toLowerCase()}?`)) return;
    ed.dirty = false; ed.doc = null; d.close?.(ed);
    then();
  }
  /** `partId`: a saved part. `ask`: {doc} to begin with it, {target} the placed part (its id) that it is for. */
  async function open(partId = '', ask = null) {
    build();
    const show = () => { $(id).classList.remove('hidden'); document.dispatchEvent(new CustomEvent('part-studio', { detail: kind })); };
    if (ed.doc && ed.dirty && !await askSure(`Discard the changes to this ${d.title.toLowerCase()}?`)) return show();
    ed.dirty = false; ed.target = ask?.target || ''; ed.shape = ask?.shape || null;
    show();
    for (const key of ['start', 'save', 'add', 'apply']) put(key).hidden = true;      // until there is something to save
    put('body').replaceChildren(h('div', { class: 'be-wait' }, 'Reading the parts…'));
    try { await load(); } catch (error) { put('body').replaceChildren(h('div', { class: 'be-wait' }, error.message)); return; }
    const found = partId && info.saved.find((p) => p.id === partId && p.kind === kind);
    if (found) { ed.loadedId = found.id; ed.library = found.library; const { library, ...doc } = found; edit(structuredClone(doc), false); } else if (ask?.doc) { fresh(ask.doc); if (ed.target || ed.shape) { ed.dirty = false; document.dispatchEvent(new CustomEvent('part-studio', { detail: kind })); } } else { ed.target = ''; ed.shape = null; start(); }
  }
  function start() {
    ed.doc = null; ed.loadedId = ''; ed.target = ''; ed.shape = null;
    d.close?.(ed);
    for (const key of ['start', 'save', 'add', 'apply']) put(key).hidden = true;
    put('title').textContent = d.title;
    const mine = info.saved.filter((p) => p.kind === kind);
    const starts = typeof d.starts === 'function' ? d.starts() : d.starts;
    const many = starts.length > 24, none = h('p', { class: 'ps-soft', hidden: true }, 'Nothing of that name.');
    const cards = starts.map((o) => entry({ look: lookOfDoc(kind, o.doc), name: o.name, text: o.text, attrs: { onclick: () => fresh(o.doc) } }));
    const search = many ? h('input', { type: 'search', placeholder: `Search ${starts.length} parts…`, 'aria-label': 'Search the parts to start from', oninput: (e) => {
      const words = e.target.value.toLowerCase().split(/\s+/).filter(Boolean);
      starts.forEach((o, k) => { const text = `${o.name} ${o.text}`.toLowerCase(); cards[k].hidden = !words.every((w) => text.includes(w)); });
      none.hidden = cards.some((c) => !c.hidden);
    } }) : null;
    const from = h('section', { class: 'be-card be-wide' }, h('h3', {}, 'Start from'), h('p', {}, d.intro), search, none, entries(cards));
    put('body').replaceChildren(h('div', { class: 'be-start' }, ...[h('div', { class: 'pv-bar be-wide' }, viewSwitch()), many ? null : from,
      mine.length ? h('section', { class: 'be-card be-wide' }, h('h3', {}, 'Made before'), entries(mine.map((p) => entry({ look: lookOfDoc(kind, p), name: p.name, text: p.description || p.id, attrs: { onclick: () => { ed.loadedId = p.id; ed.library = p.library; const { library, ...doc } = p; edit(structuredClone(doc), false); } }, actions: [
        h('button', { title: 'Delete this part', onclick: async () => {
          if (!await askSure(`Delete the part "${p.name}"?\nProjects that use it will no longer find it.`)) return;
          try { given(await api('partkind/delete', { id: p.id, library: p.library })); await load(); start(); } catch (error) { toast(error.message, true); }
        } }, 'Delete')] })))) : null, many ? from : null].filter(Boolean)));
    search?.focus();
  }
  function fresh(doc) {
    ed.loadedId = ''; ed.library = null;
    const made = structuredClone(doc);
    edit({ kind, description: '', ...made, id: free(slug(made.name), info.saved.map((p) => p.id)) }, true);
  }
  function named(name) {
    ed.doc.name = name;
    if (!ed.loadedId) ed.doc.id = free(slug(name), info.saved.map((p) => p.id));
  }
  function edit(doc, dirty) {
    ed.doc = doc; ed.dirty = dirty; ed.result = null; ed.checked = null;
    doc.test ??= { inputs: {}, duration: d.duration || 1 };
    for (const key of ['start', 'save', 'add']) put(key).hidden = false;
    put('apply').hidden = !ed.target; put('add').classList.toggle('primary', !ed.target); put('apply').textContent = `Apply to ${ed.target}`; put('apply').title = `${ed.target} on the schematic takes this over`;
    if (ed.shape) { for (const key of ['start', 'save', 'add']) put(key).hidden = true; put('apply').hidden = false; put('apply').textContent = 'Use this shape'; put('apply').title = `${ed.shape.name} looks like this from now on`; }
    put('body').replaceChildren(h('div', { class: `be-edit pf-edit pf-${kind}` }, h('div', { class: 'be-side', id: `${id}-left` }), h('div', { class: 'be-main pf-main' }, h('div', { id: `${id}-picture`, class: 'pf-picture' }), d.runs ? h('div', { id: `${id}-run`, class: 'pf-run' }) : null), h('div', { class: 'be-side', id: `${id}-right` })));
    fill(); d.picture?.(ed); right(); refresh();
  }
  /** The left side anew (after a row came or went), as soon as the browser is done with the click or the Tab that asked for it. */
  function form(done) {
    const { doc } = ed;
    refill(ed, { box: () => put('left'), still: () => ed.doc === doc && put('left'), fill: () => { fill(); done?.(); } });
  }
  function fill() {
    const { doc } = ed;
    put('title').textContent = `${d.title}: ${doc.name}`;
    put('left').replaceChildren(...[
      heading('what', 'What it is'),
      field('Name', h('input', { value: doc.name, oninput: (e) => { named(e.target.value); put('title').textContent = `${d.title}: ${doc.name}`; changed(); } })),
      field('Description', h('input', { value: doc.description || '', placeholder: 'shown in the library', oninput: (e) => { doc.description = e.target.value; changed(); } })),
      libraryChoice(info.libraries, ed.library, (l) => { ed.library = l; ed.dirty = true; }, field), ...(d.values ? valuesForm(ed) : []), ...d.form(ed).flat(Infinity)].filter(Boolean));
  }
  function changed() { ed.dirty = true; clearTimeout(ed.timer); ed.timer = setTimeout(refresh, 250); d.moved?.(ed); }
  async function refresh() {
    if (!ed.doc) return;
    const now = ++ed.order, doc = ed.doc;
    try {
      const found = await api('partkind/check', { doc });
      if (now !== ed.order || ed.doc !== doc) return;
      if (d.check) { const more = d.check(ed); found.errors.push(...more.errors.filter((t) => !found.errors.includes(t))); found.warnings.push(...more.warnings); }
      ed.checked = found;
      if (found.setup) { clearTimeout(ed.timer); ed.timer = setTimeout(refresh, 3000); }      // something it needs is being installed
      right();
      d.told?.(ed);
      if (runs(ed) && !found.errors.length) run(); else if (d.runs) drawRun();
    } catch (error) { toast(error.message, true); }
  }
  async function run() {
    if (ed.running) { ed.again = true; return; }                // one at a time; the last wish counts
    ed.running = true; ed.failed = '';
    const doc = ed.doc;
    drawRun();
    try { const result = await api('partkind/test', { doc, inputs: doc.test.inputs, duration: Number(doc.test.duration) || 1 }); if (ed.doc === doc) ed.result = result; } catch (error) { ed.failed = error.message.replace(/^\w+Error: /, ''); if (ed.doc === doc) ed.result = null; }
    ed.running = false;
    if (ed.doc === doc) { drawRun(); d.ran?.(ed); }
    if (ed.again && ed.doc) { ed.again = false; run(); }
  }
  function drawRun() {
    const box = put('run'), { doc } = ed;
    if (!box) return;
    const wait = h('small', { class: 'pf-state' }, ed.running ? 'running…' : '');
    const head = h('div', { class: 'pf-runhead' }, heading('checks', 'Test run'), h('label', {}, 'over ', h('input', { type: 'number', min: 0, step: 'any', value: doc.test.duration, onchange: (e) => { doc.test.duration = Number(e.target.value) || d.duration || 1; ed.dirty = true; refresh(); } }), ' s'), wait);
    const r = ed.result, names = r ? Object.keys(r.outputs) : [], units = [...new Set(names.map((n) => r.units[n] || ''))];
    if (r && ed.checked?.errors.length) wait.textContent = 'from before: something is wrong now';
    box.classList.toggle('pf-old', Boolean(r && ed.checked?.errors.length));
    box.replaceChildren(head, ...(r ? units.map((u) => chart(r, names.filter((n) => (r.units[n] || '') === u), u, box.clientWidth - 26)) : [h('p', { class: ed.failed ? 'be-finding error' : 'ps-soft' }, ed.failed || (ed.checked?.errors.length ? 'It runs as soon as nothing is wrong.' : ed.checked && !runs(ed) ? 'It does not run alone (a board, or a part on a bus): put it on the schematic and run the project.' : 'The test run comes here.'))]));
  }
  function right() {
    const { doc, checked } = ed;
    if (!put('right')) return;
    const pins = (list, arrow, what) => list.length ? [h('h4', {}, `${arrow} ${what}`), ...list.map((p) => h('div', { class: 'pf-pin' }, h('code', {}, p.name), h('small', {}, p.unit || ''),
      runs(ed) && arrow === '→' ? h('input', { type: 'number', step: 'any', title: `Its value in the test run${p.unit ? `, ${p.unit}` : ''}`, value: doc.test.inputs[p.name] ?? 0, onchange: (e) => { doc.test.inputs[p.name] = Number(e.target.value) || 0; ed.dirty = true; refresh(); } }) : null))] : [];
    put('right').replaceChildren(...[
      heading('checks', 'Checks'),
      h('div', { class: 'be-checked' }, !checked ? h('p', { class: 'ps-soft' }, 'Checking…') : [...checked.errors.map((t) => h('p', { class: 'be-finding error' }, t)), ...checked.warnings.map((t) => h('p', { class: 'be-finding warning' }, t)),
        checked.errors.length + checked.warnings.length ? null : h('p', { class: 'be-finding ok' }, d.good || 'Nothing missing.')]),
      ...(checked && (checked.inputs.length || checked.outputs.length) ? [heading('connects', 'Its pins'), ...pins(checked.inputs, '→', d.kind === 'electrical' ? 'in, switched on in the test to' : runs(ed) ? 'in, with their values in the test' : 'in'), ...pins(checked.outputs, '←', 'out')] : []),
      ...(d.extra ? d.extra(ed) : [])].flat(Infinity).filter(Boolean));
  }
  function given(done) { lab.parts = done.parts; document.dispatchEvent(new CustomEvent('parts-changed')); }
  async function save() {
    try {
      const wrong = d.check?.(ed).errors[0];
      if (wrong) throw new Error(wrong);
      if (ed.loadedId !== ed.doc.id && info.saved.some((p) => p.id === ed.doc.id) && !await askSure(`Replace the saved part ${ed.doc.id}?`)) return false;
      const done = await api('partkind/save', { doc: ed.doc, library: ed.library });
      ed.loadedId = done.doc.id; ed.doc.id = done.doc.id; ed.dirty = false; ed.part = done.part;
      given(done);
      await load();
      const renewed = await renew(done.part, done.doc);
      toast(`${done.doc.name} is in the library, under My parts${renewed.length ? `; ${renewed.join(', ')} on the schematic changed with it` : ''}`);
      return true;
    } catch (error) { toast(error.message.replace(/^\w+Error: /, ''), true); return false; }
  }
  /** The placed part takes over what is here: its settings or values as they are; a drawn part is saved, and changes with that. */
  async function apply() {
    if (ed.shape) {
      const wrong = d.check?.(ed).errors[0];
      if (wrong) return toast(wrong, true);
      try { await ed.shape.take(structuredClone(ed.doc.settings.model)); } catch (error) { return toast(error.message.replace(/^\w+Error: /, ''), true); }
      ed.dirty = false; ed.doc = null; ed.shape = null; d.close?.(ed);
      return;
    }
    const node = lab.graph?.nodes.find((n) => n.id === ed.target);
    if (!node) return toast(`${ed.target} is no longer on the schematic`, true);
    if (ed.checked?.errors.length) return toast(ed.checked.errors[0], true);
    if (d.apply) { try { await d.apply(ed, node); } catch (error) { return toast(error.message, true); } ed.dirty = false; markDirty(); emit('graph-changed'); toast(`${node.id} changed`); } else if (!await save()) return;
    lab.selection = { type: 'node', id: node.id };
    $(id).classList.add('hidden');
    document.dispatchEvent(new CustomEvent('catalog:added', { detail: node.id }));
  }
  async function toSchematic() {
    if (!lab.graph) return toast('Open or create a project first', true);
    if ((ed.dirty || !ed.loadedId) && !await save()) return;
    try {
      const { placePart } = await import('./place.js'), nodes = lab.graph.nodes || [];
      const node = await placePart(`made_${ed.loadedId}`, nodes.length ? Math.min(...nodes.map((n) => n.x)) + 80 : 320, nodes.length ? Math.max(...nodes.map((n) => n.y)) + 160 : 80);
      $(id).classList.add('hidden');
      document.dispatchEvent(new CustomEvent('catalog:added', { detail: node.id }));
    } catch (error) { toast(error.message, true); }
  }
  return { id: kind, open, session: { element: id, editing: () => Boolean(ed.doc), dirty: () => Boolean(ed.doc && ed.dirty), leave, restart: () => leave(start), back: () => (ed.doc && ed.shape?.back) || '' } };
}

/** The placed parts made from a saved part take its new pins and model; their wires, and what was set on them, stay. */
async function renew(partId, doc) {
  const graph = lab.graph, nodes = (graph?.nodes || []).filter((n) => n.kind === 'instance' && n.spec?.options?.made === doc.id), done = [];
  for (const node of nodes) {
    try {
      const made = await api('instantiate', { part: partId, id: node.id, root: graph.root, signals: graph.signals }), old = node.spec.options, fresh = made.node.spec.options, names = new Set(made.node.ports.map((p) => p.name));
      const same = (map) => Object.fromEntries(Object.entries(map || {}).filter(([k]) => names.has(k)));
      const options = { ...old, ...fresh, ...(old.inputs ? { inputs: same(old.inputs) } : {}), ...(old.outputs ? { outputs: { ...fresh.outputs, ...same(old.outputs) } } : {}) };
      if (doc.kind !== 'version') options.parameters = old.parameters && Object.fromEntries(Object.entries(old.parameters).filter(([k]) => k in (lab.partsById[partId]?.parameters || {})));
      if (!options.parameters) delete options.parameters;
      node.spec = { ...made.node.spec, options }; node.part = partId;
      const shape = doc.body && made.companions?.find((c) => c.id === `${node.id}_body`), shown = graph.nodes.find((n) => n.id === `${node.id}_body` && n.kind === 'scene');
      if (shape && shown) body.applyTo(shown, { ...shown.settings, model: shape.settings.model }, graph);
      for (const [k, v] of Object.entries(made.signals)) graph.signals[k] ||= v;
      node.ports = (await api('ports', { spec: node.spec, root: graph.root, signals: graph.signals, couplings: [] })).ports;
      const left = new Set(node.ports.map((p) => p.name));
      graph.wires = graph.wires.filter((w) => !((w.source.node === node.id && !left.has(w.source.port)) || (w.target.node === node.id && !left.has(w.target.port))));
      done.push(node.id);
    } catch (error) { toast(`${node.id}: ${error.message}`, true); }
  }
  if (done.length) { markDirty(); emit('graph-changed'); }
  return done;
}

/** Curves of one unit on one axis; the value under the pointer, a name for every curve. */
/** `along`: how the horizontal axis reads, when it is not the time. */
export function chart(r, names, unit, wide, along = null) {
  const W = Math.max(320, wide || 720), H = 160, L = 54, R = 16, T = 12, B = 22, t1 = r.time[r.time.length - 1] || 1;
  let lo = Infinity, hi = -Infinity;
  for (const n of names) for (const v of r.outputs[n]) { lo = Math.min(lo, v); hi = Math.max(hi, v); }
  if (hi - lo < 1e-9 * Math.max(1, Math.abs(hi))) { const p = Math.abs(hi) * 0.1 || 1; lo -= p; hi += p; }
  const pad = (hi - lo) * 0.06; lo -= pad; hi += pad;
  const x = (t) => L + (W - L - R) * t / t1, y = (v) => T + (H - T - B) * (1 - (v - lo) / (hi - lo)), time = along || ((t) => (t1 < 1e-3 ? `${short(t * 1e6)} µs` : t1 < 1 ? `${short(t * 1000)} ms` : t1 > 7200 ? `${short(t / 3600)} h` : `${short(t)} s`));
  const svg = s('svg', { viewBox: `0 0 ${W} ${H}`, class: 'ae-plot', role: 'img', 'aria-label': `${names.join(', ')}${unit ? ` in ${unit}` : ''}` });
  for (let k = 0; k <= 4; k++) { const v = lo + (hi - lo) * k / 4, t = s('text', { x: L - 6, y: y(v) + 3, 'text-anchor': 'end', class: 'ae-tick' }); t.textContent = short(Number(v.toPrecision(3))); svg.append(s('line', { x1: L, x2: W - R, y1: y(v), y2: y(v), class: 'ae-grid' }), t); }
  for (let k = 0; k <= 5; k++) { const t = s('text', { x: x(t1 * k / 5), y: H - 6, 'text-anchor': k === 5 ? 'end' : 'middle', class: 'ae-tick' }); t.textContent = time(t1 * k / 5); svg.append(t); }
  names.forEach((n, k) => svg.append(s('path', { class: 'ae-line', style: `stroke:${TRACE_COLORS[(k + 1) % TRACE_COLORS.length]}`, d: r.time.map((t, i) => `${i ? 'L' : 'M'}${x(t).toFixed(1)},${y(r.outputs[n][i]).toFixed(1)}`).join('') })));
  const last = r.time.length - 1, values = names.map(() => h('b', {})), when = h('small', {}, ''), line = s('line', { y1: T, y2: H - B, class: 'ae-grid', visibility: 'hidden' });
  const say = (i) => { values.forEach((b, k) => { const v = r.outputs[names[k]][i]; b.textContent = `${short(Math.abs(v) < 1e-7 * (hi - lo) ? 0 : v)}${unit ? ` ${unit}` : ''}`; }); when.textContent = i === last ? 'at the end' : `at ${time(r.time[i])}`; };
  svg.append(line);
  svg.addEventListener('pointermove', (e) => { const b = svg.getBoundingClientRect(), t = ((e.clientX - b.left) / b.width * W - L) / (W - L - R) * t1; let i = r.time.findIndex((v) => v >= t); if (i < 0) i = last; line.setAttribute('x1', x(r.time[i])); line.setAttribute('x2', x(r.time[i])); line.setAttribute('visibility', 'visible'); say(i); });
  svg.addEventListener('pointerleave', () => { line.setAttribute('visibility', 'hidden'); say(last); });
  say(last);
  return h('div', { class: 'pf-chart' }, h('div', { class: 'pf-keys' }, names.map((n, k) => h('span', {}, h('i', { style: `background:${TRACE_COLORS[(k + 1) % TRACE_COLORS.length]}` }), `${n} `, values[k])), when), svg);
}

/** A number; in a part with parameters (d.values) a formula over them as well. */
const numberInput = (o, key, ed, attrs = {}) => (ed.d.values
  ? h('input', { type: 'text', inputMode: 'decimal', value: o[key] ?? '', title: 'A number, or a formula over the parameters: mass * 9.81', ...Object.fromEntries(Object.entries(attrs).filter(([k]) => k !== 'min')), oninput: (e) => { const v = e.target.value.trim(); o[key] = v === '' ? '' : Number.isFinite(Number(v)) ? Number(v) : v; ed.changed(); } })
  : h('input', { type: 'number', step: 'any', value: o[key] ?? '', ...attrs, oninput: (e) => { o[key] = e.target.value === '' ? '' : Number(e.target.value); ed.changed(); } }));
/** The part's own parameters: named values that its formulas use. */
export function valuesForm(ed) {
  const rows = ed.doc.values ??= [];
  return [heading('behaves', 'Parameters'), rows.length ? null : h('p', { class: 'ps-soft' }, 'Name a value once and use it in any field: radius^2 * mass / 2. In a row that stands for many, i is 1, 2, 3 … and n is how many.'),
    ...rows.map((v) => h('div', { class: 'pf-value' }, h('input', { value: v.name, 'aria-label': 'Name of the parameter', onchange: (e) => { v.name = slug(e.target.value); e.target.value = v.name; ed.changed(); } }), '=',
      h('input', { value: v.value ?? '', 'aria-label': `${v.name}: value or formula`, oninput: (e) => { const x = e.target.value.trim(); v.value = x !== '' && Number.isFinite(Number(x)) ? Number(x) : x; ed.changed(); } }), h('input', { value: v.unit || '', placeholder: 'unit', 'aria-label': `${v.name}: unit`, oninput: (e) => { v.unit = e.target.value.trim(); ed.changed(); } }),
      h('button', { title: 'Remove it', 'aria-label': `Remove ${v.name}`, onclick: () => { rows.splice(rows.indexOf(v), 1); ed.form(); ed.changed(); } }, '✕'))),
    h('button', { onclick: () => { rows.push({ name: free('value', rows.map((v) => v.name)), value: 1, unit: '' }); ed.form(); ed.changed(); } }, '＋ Parameter')];
}
/** How many a row stands for. */
const howMany = (o, ed) => field('How many', h('input', { value: o.count ?? '', placeholder: '1', inputMode: 'numeric', onchange: (e) => { const v = e.target.value.trim(); o.count = v === '' || v === '1' ? '' : Number.isFinite(Number(v)) ? Number(v) : v; ed.form(); ed.changed(); } }), 'The row stands for that many, called name_1, name_2 …. Joined with itself it is a chain');
const times = (o) => (o.count ? ` ×${o.count}` : ''), first = (o) => (o.count ? `${o.name}_1` : o.name);
const tick = (o, key, ed, text, hint, fallback = false) => h('label', { class: 'pf-tick', title: hint }, h('input', { type: 'checkbox', checked: o[key] ?? fallback, onchange: (e) => { o[key] = e.target.checked; ed.changed(); } }), text);

// -- bodies and what joins them: thermal and mechanical -----------------------------------------------------------------------
/** The drawing both share: bodies as boxes that can be dragged, joined from their ○; `end` is the surroundings or the ground. */
function network(ed, { list, joins, end, endName, body, join, make }) {
  const { doc } = ed, bodies = doc[list], links = doc[joins], room = ed.put('picture'), W = Math.max(400, room.clientWidth || 600), H = Math.max(220, room.clientHeight || 300), across = Math.max(2, Math.floor((W - 40) / 190));
  doc.places ??= {};
  bodies.forEach((b, k) => { doc.places[b.name] ??= [100 + (k % across) * 190, 70 + Math.floor(k / across) * 90]; });
  for (const name of Object.keys(doc.places)) if (!bodies.some((b) => b.name === name)) delete doc.places[name];
  const svg = s('svg', { viewBox: `0 0 ${W} ${H}`, class: 'pf-net', role: 'img', 'aria-label': `${bodies.map((b) => b.name).join(', ')}` });
  const point = (e) => { const r = svg.getBoundingClientRect(), k = Math.min(r.width / W, r.height / H); return [(e.clientX - r.left - (r.width - W * k) / 2) / k, (e.clientY - r.top - (r.height - H * k) / 2) / k]; };
  let loose = null;
  const draw = () => {
    svg.replaceChildren(s('rect', { x: 20, y: H - 34, width: W - 40, height: 22, rx: 3, class: 'pf-end', 'data-end': end }));
    const t = s('text', { x: W / 2, y: H - 19, 'text-anchor': 'middle', class: 'pf-endname' }); t.textContent = endName(); svg.append(t);
    const seen = {};
    for (const [k, l] of links.entries()) {
      const a = doc.places[l.a] || (l.a === end ? null : undefined), b = doc.places[l.b] || (l.b === end ? null : undefined);
      if (a === undefined || b === undefined || (!a && !b)) continue;
      if (l.a === l.b) { const g = s('g', { class: 'pf-join' }); g.append(s('path', { d: `M${a[0] - 30},${a[1] - 24}c-6,-26 66,-26 60,0`, class: 'pf-line' })); svg.append(g); continue; }
      const p = a || [b[0], H - 34], q = b || [a[0], H - 34], pair = [l.a, l.b].sort().join(), shift = (seen[pair] = (seen[pair] || 0) + 1) - 1;
      const g = s('g', { class: 'pf-join', transform: `translate(${shift * 26} ${shift && a && b ? 18 : 0})` }); g.append(...join(l, p, q));
      g.addEventListener('click', () => ed.put('left').querySelectorAll(`[data-row="${joins}"]`)[k]?.scrollIntoView({ block: 'center' }));
      svg.append(g);
    }
    for (const b of bodies) {
      doc.places[b.name] = [Math.max(92, Math.min(W - 76, doc.places[b.name][0])), Math.max(30, Math.min(H - 78, doc.places[b.name][1]))];
      const [x, y] = doc.places[b.name], g = s('g', { transform: `translate(${x} ${y})`, class: 'pf-node', 'data-name': b.name }); g.append(...body(b));
      const out = s('circle', { cx: 62, cy: 0, r: 6, class: 'pf-grip', 'data-name': b.name }); out.append(s('title', {})); out.firstChild.textContent = `Drag to another body or to the ${end} to join them`; g.append(out);
      g.addEventListener('pointerdown', (e) => { e.preventDefault(); const at = point(e); loose = e.target.closest('.pf-grip') ? { from: b.name, at } : { move: b.name, dx: x - at[0], dy: y - at[1] }; svg.setPointerCapture(e.pointerId); });
      svg.append(g);
    }
    if (loose?.from) { const [x, y] = doc.places[loose.from]; svg.append(s('line', { x1: x + 62, y1: y, x2: loose.at[0], y2: loose.at[1], class: 'pf-loose' })); }
    if (!bodies.length) { const e = s('text', { x: W / 2, y: 130, 'text-anchor': 'middle', class: 'pf-endname' }); e.textContent = 'Add a body on the left'; svg.append(e); }
  };
  svg.addEventListener('pointermove', (e) => {
    if (!loose) return;
    const at = point(e);
    if (loose.from) loose.at = at; else { doc.places[loose.move] = [at[0] + loose.dx, at[1] + loose.dy]; loose.moved = true; }
    draw();
  });
  svg.addEventListener('pointerup', (e) => {
    const was = loose; loose = null;
    if (was?.from) {
      const [x, y] = point(e), to = y > H - 44 ? end : bodies.find((b) => Math.abs(doc.places[b.name][0] - x) < 60 && Math.abs(doc.places[b.name][1] - y) < 30)?.name;
      if (to && to !== was.from) { links.push(make(was.from, to)); ed.form(); ed.changed(); }
    } else if (was?.moved) ed.dirty = true;
    draw();
  });
  draw();
  ed.put('picture').replaceChildren(svg);
}
/** The value of a pin in the test run is known by the pin's name: it goes with it to a new one. */
function keepInput(ed, from, to) { const { inputs } = ed.doc.test; if (from !== to && from in inputs) { inputs[to] = inputs[from]; delete inputs[from]; } }
/** A body's name is what the joins and places know it by. */
function renamed(ed, body, to, joins) {
  const from = body.name;
  body.name = to;
  for (const l of ed.doc[joins]) for (const k of ['a', 'b']) if (l[k] === from) l[k] = to;
  for (const pin of ['heat', 'torque', 'force']) keepInput(ed, `${from}_${pin}`, `${to}_${pin}`);
  if (ed.doc.places?.[from]) { ed.doc.places[to] = ed.doc.places[from]; delete ed.doc.places[from]; }
  ed.changed();
}
const rowHead = (ed, list, item, title) => h('div', { class: 'be-row pf-rowhead' }, title, h('button', { title: 'Remove it', 'aria-label': 'Remove it', onclick: () => {
  ed.doc[list].splice(ed.doc[list].indexOf(item), 1);
  for (const joins of ['paths', 'couplings']) if (list === 'bodies' && ed.doc[joins]) ed.doc[joins] = ed.doc[joins].filter((l) => l.a !== item.name && l.b !== item.name);      // what held it goes with it
  if (list === 'signals') { ed.at = Math.max(0, Math.min(ed.at || 0, ed.doc.signals.length - 1)); ed.d.picture(ed); }
  ed.form(); ed.changed();
} }, '✕'));
const nameInput = (ed, body, joins) => h('input', { value: body.name, 'aria-label': 'Name', onchange: (e) => { const to = slug(e.target.value); if (ed.doc[joins === 'paths' || joins === 'couplings' ? 'bodies' : 'signals'].some((b) => b !== body && b.name === to)) { toast(`There is a ${to} already`, true); e.target.value = body.name; return; } renamed(ed, body, to, joins); ed.form(); } });
const label = (x, y, t, cls = 'pf-label') => { const n = s('text', { x, y, 'text-anchor': 'middle', class: cls }); n.textContent = t; return n; };

const AIR = 'surroundings', EARTH = 'ground';
const thermal = editor('thermal', {
  title: 'Thermal part', runs: true, values: true, duration: 600, good: 'Nothing missing. Its temperatures are in the test run.',
  intro: 'What gets warm (a chip, a winding, a housing) and the ways its heat takes. Heat goes in, temperatures come out.',
  starts: [
    { name: 'Chip on a heat sink', text: 'Two bodies: junction to sink, sink to air', doc: { name: 'Chip on a heat sink', ambient: 25, test: { inputs: { chip_heat: 10 }, duration: 1200 }, bodies: [{ name: 'chip', capacity: 2, heat: true, output: true }, { name: 'sink', capacity: 80, output: true }], paths: [{ a: 'chip', b: 'sink', resistance: 1.5 }, { a: 'sink', b: AIR, resistance: 4 }] } },
    { name: 'Motor winding and housing', text: 'The winding heats the housing, the air cools it', doc: { name: 'Motor thermal model', ambient: 25, test: { inputs: { winding_heat: 15 }, duration: 3600 }, bodies: [{ name: 'winding', capacity: 45, heat: true, output: true }, { name: 'housing', capacity: 400, output: true }], paths: [{ a: 'winding', b: 'housing', resistance: 1.2 }, { a: 'housing', b: AIR, resistance: 2.5 }] } },
    { name: 'One body', text: 'A single mass that cools to the air', doc: { name: 'Heated body', ambient: 25, test: { inputs: { body_heat: 5 }, duration: 600 }, bodies: [{ name: 'body', capacity: 20, heat: true, output: true }], paths: [{ a: 'body', b: AIR, resistance: 5 }] } }],
  form: (ed) => {
    const { doc } = ed, ends = [...doc.bodies.map((b) => b.name), AIR];
    return [heading('what', 'Surroundings'), doc.ambient_pin ? null : field('Temperature (°C)', numberInput(doc, 'ambient', ed)), tick(doc, 'ambient_pin', { changed: () => { ed.form(); ed.changed(); } }, 'Comes in on a pin', 'The temperature around it is a signal, for example from an Environment part'),
      heading('behaves', 'Bodies'), ...doc.bodies.map((b) => h('div', { class: 'pf-item', 'data-row': 'bodies' }, rowHead(ed, 'bodies', b, nameInput(ed, b, 'paths')),
        field('Heat capacity (J/K)', numberInput(b, 'capacity', ed, { min: 0 }), 'mass × specific heat: aluminium 0.9, copper 0.39, steel 0.5 J/(g·K). Larger: slower'),
        howMany(b, ed), field('Starts at (°C)', numberInput(b, 'initial', ed, { placeholder: 'surroundings' })), field('Own heat (W)', numberInput(b, 'power', ed, { placeholder: '0' }), 'Always put into it, without a pin'),
        field('Alarm above (°C)', numberInput(b, 'alarm', ed, { placeholder: 'none' }), 'Gives a pin that is 1 when it is hotter'), h('div', { class: 'be-row' }, tick(b, 'heat', ed, 'Heat in', 'A pin for the power put into it, in W'), b.count ? tick(b, 'shared', ed, 'One pin for all', 'The power is shared out evenly') : null, tick(b, 'output', ed, 'Temperature out', 'A pin with its temperature', true)))),
      h('button', { onclick: () => { doc.bodies.push({ name: free('body', doc.bodies.map((b) => b.name)), capacity: 10, output: true }); ed.form(); ed.changed(); } }, '＋ Body'),
      heading('connects', 'Heat paths'), ...doc.paths.map((p) => h('div', { class: 'pf-item', 'data-row': 'paths' }, rowHead(ed, 'paths', p, [select(ends, p.a, (v) => { p.a = v; ed.changed(); }, { 'aria-label': 'From' }), '↔', select(ends, p.b, (v) => { p.b = v; ed.changed(); }, { 'aria-label': 'To' })]),
        field('Way', select([['resistance', 'conduction: K/W from a data sheet'], ['convection', 'surface to air or liquid'], ['radiation', 'radiation: hot surfaces'], ['flow', 'a liquid carries it, one way']], p.kind || 'resistance', (v) => { p.kind = v; if (v !== 'resistance') p.area ??= 0.1; if (v === 'convection') p.film ??= 10; if (v === 'radiation') p.emissivity ??= 0.9; if (v === 'flow') { p.rate ??= 0.05; p.specific ??= 4180; } ed.form(); ed.changed(); })),
        ...((p.kind || 'resistance') === 'resistance' ? [field('Resistance (K/W)', numberInput(p, 'resistance', ed, { min: 0 }), 'How much warmer one end gets for each watt: data sheets give it as RthJC, RthCH, RthHA')]
          : p.kind === 'flow' ? [field('Flow (kg/s)', numberInput(p, 'rate', ed)), field('Specific heat (J/(kg·K))', numberInput(p, 'specific', ed), 'Water 4180, oil about 2000')]
            : [field('Area (m²)', numberInput(p, 'area', ed)), p.kind === 'convection' ? field('Film (W/(m²·K))', numberInput(p, 'film', ed), 'Still air 5 to 10, a fan 20 to 100, water 500 and more') : field('Emissivity (0 … 1)', numberInput(p, 'emissivity', ed), 'Polished metal 0.05, painted 0.9')]),
        field('Set by a pin', h('input', { value: p.pin || '', placeholder: 'no', onchange: (e) => { p.pin = e.target.value.trim() ? slug(e.target.value) : ''; e.target.value = p.pin; ed.form(); ed.changed(); } }), 'A fan, a pump or a valve: the pin says how much of it, 0 to 1. Not wired it is 0'),
        p.pin ? field('Power of the pin', numberInput(p, 'power', ed, { placeholder: '1', min: 0 }), '1: half the pin, half the heat. Air that a fan blows at a hot body: 0.5 to 0.8') : null, p.a === p.b ? tick(p, 'ring', ed, 'Last to first as well', 'A ring instead of a chain') : null)),
      h('button', { onclick: () => { doc.paths.push({ a: doc.bodies[0]?.name || AIR, b: AIR, resistance: 5 }); ed.form(); ed.changed(); } }, '＋ Heat path')];
  },
  picture: (ed) => network(ed, { list: 'bodies', joins: 'paths', end: AIR, endName: () => (ed.doc.ambient_pin ? 'surroundings: from the pin ambient' : `surroundings ${short(ed.doc.ambient ?? 25)} °C`), make: (a, b) => ({ a, b, resistance: 5 }),
    body: (b) => { const end = ed.result?.outputs[`${first(b)}_temp`]?.at(-1), warm = end === undefined ? 0 : Math.max(0, Math.min(1, (end - 25) / 100)); return [s('rect', { x: -56, y: -24, width: 112, height: 48, rx: 4, class: 'pf-box', style: `fill:color-mix(in srgb, ${DOMAIN_COLORS.thermal} ${Math.round(18 + warm * 70)}%, var(--panel2))` }), label(0, -5, b.name + times(b), 'pf-name'), label(0, 13, end === undefined ? `${short(b.capacity)} J/K` : `${short(end)} °C`), ...(b.heat ? [s('path', { d: 'M-86,0H-60m-6,-5l6,5l-6,5', class: 'pf-arrow' }), label(-78, -8, 'heat')] : [])]; },
    join: (l, p, q) => { const x = (p[0] + q[0]) / 2, y = (p[1] + q[1]) / 2; return [s('line', { x1: p[0], y1: p[1], x2: q[0], y2: q[1], class: 'pf-line' }), s('rect', { x: x - 30, y: y - 9, width: 60, height: 18, rx: 2, class: 'pf-chip' }), label(x, y + 4, { convection: 'surface', radiation: 'radiation', flow: 'flow →' }[l.kind] || `${short(l.resistance)} K/W`)]; } }),
  moved: (ed) => ed.d.picture(ed), ran: (ed) => ed.d.picture(ed),
});

const mechanical = editor('mechanical', {
  title: 'Mechanical part', runs: true, values: true, duration: 5, good: 'Nothing missing. How it moves is in the test run.',
  intro: 'Things with inertia, turning or sliding, and the shafts, belts, springs and gears between them. Torque or force goes in, position and speed come out.',
  starts: [
    { name: 'Two inertias on a shaft', text: 'A motor and its load on an elastic shaft: it can swing', doc: { name: 'Elastic drive', motion: 'rotary', test: { inputs: { motor_torque: 0.1 }, duration: 3 }, bodies: [{ name: 'motor', inertia: 0.0005, friction: 0.0005, push: true, place: true, speed: true }, { name: 'load', inertia: 0.002, friction: 0.002, place: true, speed: true }], couplings: [{ a: 'motor', b: 'load', stiffness: 5, damping: 0.002, ratio: 1 }] } },
    { name: 'Gear stage', text: 'A fast motor, a slow load, a ratio', doc: { name: 'Gear stage', motion: 'rotary', test: { inputs: { motor_torque: 0.02 }, duration: 2 }, bodies: [{ name: 'motor', inertia: 0.00002, friction: 0.00001, push: true, place: false, speed: true }, { name: 'output', inertia: 0.004, friction: 0.02, place: true, speed: true }], couplings: [{ a: 'motor', b: 'output', stiffness: 200, damping: 0.5, ratio: 20 }] } },
    { name: 'Mass on a spring', text: 'Sliding: a spring and a damper to the ground', doc: { name: 'Mass on a spring', motion: 'linear', test: { inputs: { mass_force: 5 }, duration: 5 }, bodies: [{ name: 'mass', inertia: 1, friction: 0, push: true, place: true, speed: true }], couplings: [{ a: 'mass', b: EARTH, stiffness: 100, damping: 4, ratio: 1 }] } }],
  form: (ed) => {
    const { doc } = ed, turning = doc.motion !== 'linear', names = doc.bodies.map((b) => b.name), force = turning ? 'N·m' : 'N', place = turning ? 'rad' : 'm';
    return [field('It', select([['rotary', 'turns (N·m, rad)'], ['linear', 'slides (N, m)']], doc.motion, (v) => { doc.motion = v; for (const b of doc.bodies) keepInput(ed, `${b.name}_${v === 'linear' ? 'torque' : 'force'}`, `${b.name}_${v === 'linear' ? 'force' : 'torque'}`); ed.form(); ed.changed(); })),
      heading('behaves', 'Bodies'), ...doc.bodies.map((b) => h('div', { class: 'pf-item', 'data-row': 'bodies' }, rowHead(ed, 'bodies', b, nameInput(ed, b, 'couplings')),
        field(turning ? 'Inertia (kg·m²)' : 'Mass (kg)', numberInput(b, 'inertia', ed, { min: 0 }), turning ? 'A disc: ½ · mass · radius²' : null), field(`Viscous friction (${force}·s/${place})`, numberInput(b, 'friction', ed, { min: 0 }), 'Grows with the speed: oil, bearings, air'),
        field(`Dry friction (${force})`, numberInput(b, 'dry', ed, { min: 0, placeholder: '0' }), 'Always there while it moves: brushes, seals'), field(`Constant load (${force})`, numberInput(b, 'load', ed, { placeholder: '0' }), 'Pulls against the positive direction: a hanging weight'),
        howMany(b, ed), turning ? field('Weight pulls (N·m)', numberInput(b, 'weight', ed, { placeholder: '0' }), 'mass × 9.81 × distance to the axis: greatest when it is level, none when it hangs down at 0') : null,
        field(`Lowest (${place})`, numberInput(b, 'low', ed, { placeholder: 'no stop' }), 'A buffer stops it there'), field(`Highest (${place})`, numberInput(b, 'high', ed, { placeholder: 'no stop' }), 'A buffer stops it there'),
        h('div', { class: 'be-row' }, tick(b, 'push', ed, turning ? 'Torque in' : 'Force in', 'A pin that drives it'), b.count ? tick(b, 'shared', ed, 'One pin for all', 'Shared out evenly') : null, tick(b, 'place', ed, turning ? 'Angle out' : 'Position out', 'A pin with where it is', true), tick(b, 'speed', ed, 'Speed out', 'A pin with its speed', true)))),
      h('button', { onclick: () => { doc.bodies.push({ name: free('body', names), inertia: turning ? 0.001 : 1, place: true, speed: true }); ed.form(); ed.changed(); } }, '＋ Body'),
      heading('connects', 'Couplings'), ...doc.couplings.map((c) => h('div', { class: 'pf-item', 'data-row': 'couplings' }, rowHead(ed, 'couplings', c, [select(names, c.a, (v) => { c.a = v; ed.changed(); }, { 'aria-label': 'From' }), '↔', select([...names, EARTH], c.b, (v) => { c.b = v; ed.changed(); }, { 'aria-label': 'To' })]),
        field(`Stiffness (${force}/${place})`, numberInput(c, 'stiffness', ed, { min: 0 }), 'Large: a rigid shaft. Very large makes the run slow'), field(`Damping (${force}·s/${place})`, numberInput(c, 'damping', ed, { min: 0 }), 'Calms the swinging'),
        field('Gear ratio', numberInput(c, 'ratio', ed), 'How many times the first turns while the second turns once'), field(`Play (${place})`, numberInput(c, 'play', ed, { placeholder: '0' }), 'Backlash: how far the second can move before the teeth touch'), c.a === c.b ? tick(c, 'ring', ed, 'Last to first as well', 'A ring instead of a chain') : null)),
      h('button', { onclick: () => { doc.couplings.push({ a: names[0], b: names[1] || EARTH, stiffness: turning ? 10 : 100, damping: turning ? 0.01 : 1, ratio: 1 }); ed.form(); ed.changed(); } }, '＋ Coupling')];
  },
  picture: (ed) => network(ed, { list: 'bodies', joins: 'couplings', end: EARTH, endName: () => 'ground', make: (a, b) => ({ a, b, stiffness: ed.doc.motion === 'linear' ? 100 : 10, damping: ed.doc.motion === 'linear' ? 1 : 0.01, ratio: 1 }),
    body: (b) => { const turning = ed.doc.motion !== 'linear', arrow = turning ? 'M-86,8a14,14 0 1,1 20,0m-2,-7l2,7l-7,0' : 'M-88,0H-60m-6,-5l6,5l-6,5'; return [s('rect', { x: -56, y: -24, width: 112, height: 48, rx: turning ? 14 : 3, class: 'pf-box', style: `fill:color-mix(in srgb, ${DOMAIN_COLORS.mechanical} 40%, var(--panel2))` }), label(0, -5, b.name + times(b), 'pf-name'), label(0, 13, `${short(b.inertia)} ${turning ? 'kg·m²' : 'kg'}`), ...(b.push ? [s('path', { d: arrow, class: 'pf-arrow' })] : [])]; },
    join: (l, p, q) => { const x = (p[0] + q[0]) / 2, y = (p[1] + q[1]) / 2, n = 9, dx = q[0] - p[0], dy = q[1] - p[1], len = Math.hypot(dx, dy) || 1, geared = Number(l.ratio || 1) !== 1;
      const pts = Array.from({ length: n + 1 }, (_, k) => { const f = 0.3 + 0.4 * k / n, off = k && k < n ? (k % 2 ? 7 : -7) : 0; return `${p[0] + dx * f - dy / len * off},${p[1] + dy * f + dx / len * off}`; });
      return [s('path', { d: `M${p.join(',')}L${pts.join('L')}L${q.join(',')}`, class: 'pf-line' }), s('rect', { x: x - 44, y: y + 11, width: 88, height: 17, rx: 2, class: 'pf-chip' }), label(x, y + 23, geared ? `${short(l.ratio)} : 1` : `k ${short(l.stiffness)}`)]; } }),
  moved: (ed) => ed.d.picture(ed),
});

// -- environment -------------------------------------------------------------------------------------------------------------
const SHAPES = { points: ['Points', 'drag them on the picture'], constant: ['Constant', ''], sine: ['Sine', 'day and night, waves'], step: ['Step', 'one jump'], ramp: ['Ramp', 'from one value to another'], pulse: ['Pulse', 'on and off, again and again'], move: ['Move', 'as a drive goes: speed up, run, slow down'], formula: ['Formula', 'over t, the parameters and the inputs'] };
const SHAPE_FIELDS = { formula: [], move: [['start', 'From', 0], ['end', 'To', 1], ['at', 'Starts at (s)', 0], ['fastest', 'Speed (per s)', 1], ['acceleration', 'Acceleration (per s²)', 5], ['repeat', 'Again after (s)', '']], constant: [['value', 'Value', 1]], sine: [['mean', 'Mean', 0], ['amplitude', 'Amplitude', 1], ['period', 'Period (s)', 10], ['phase', 'Phase (°)', 0]], step: [['before', 'Before', 0], ['after', 'After', 1], ['at', 'At (s)', 1]], ramp: [['start', 'First value', 0], ['end', 'Last value', 1], ['from', 'Starts at (s)', 0], ['to', 'Ends at (s)', 10]], pulse: [['low', 'Low', 0], ['high', 'High', 1], ['period', 'Period (s)', 1], ['width', 'High for (s)', 0.5]], points: [] };
const environment = editor('environment', {
  title: 'Environment', runs: true, values: true, duration: 10, good: 'Nothing missing. The run is the same every time, noise included.',
  intro: 'What acts on the system from outside, as a curve over the time: the weather, a load, a road, a set-point.',
  starts: [
    { name: 'Load profile', text: 'Points to drag: a torque or force over the time', doc: { name: 'Load profile', signals: [{ name: 'load', unit: 'N*m', shape: 'points', points: [[0, 0], [2, 0], [3, 1], [6, 1], [7, 0.3], [10, 0.3]] }] } },
    { name: 'Day and night', text: 'Air temperature and sun, a day long', doc: { name: 'Day and night', test: { inputs: {}, duration: 86400 }, signals: [{ name: 'air', unit: 'degC', shape: 'sine', mean: 18, amplitude: 7, period: 86400, phase: -120, noise: 0.3 }, { name: 'sun', unit: 'W/m^2', shape: 'points', points: [[0, 0], [21600, 0], [32400, 500], [46800, 900], [61200, 500], [72000, 0], [86400, 0]] }] } },
    { name: 'Set-point steps', text: 'A command that goes up, and down again', doc: { name: 'Set-point steps', signals: [{ name: 'setpoint', unit: '', shape: 'points', points: [[0, 0], [1, 0], [1.01, 1], [5, 1], [5.01, 0.5], [10, 0.5]] }] } },
    { name: 'Rough supply', text: 'A battery voltage with ripple and noise', doc: { name: 'Rough supply', signals: [{ name: 'supply', unit: 'V', shape: 'sine', mean: 12, amplitude: 0.4, period: 0.5, phase: 0, noise: 0.1 }] } }],
  form: (ed) => {
    const { doc } = ed;
    doc.inputs ??= [];
    return [heading('connects', 'Inputs'), h('p', { class: 'ps-soft' }, doc.inputs.length ? null : 'Pins that its formulas can use: a speed, a start button.'), ...doc.inputs.map((p) => h('div', { class: 'pf-value' }, h('input', { value: p.name, 'aria-label': 'Name of the input', onchange: (e) => { const to = slug(e.target.value); keepInput(ed, p.name, to); p.name = to; e.target.value = to; ed.changed(); } }), h('input', { value: p.unit || '', placeholder: 'unit', 'aria-label': 'Unit', oninput: (e) => { p.unit = e.target.value.trim(); ed.changed(); } }), h('button', { title: 'Remove it', 'aria-label': `Remove ${p.name}`, onclick: () => { doc.inputs.splice(doc.inputs.indexOf(p), 1); ed.form(); ed.changed(); } }, '✕'))),
      h('button', { onclick: () => { doc.inputs.push({ name: free('input', doc.inputs.map((p) => p.name)), unit: '' }); ed.form(); ed.changed(); } }, '＋ Input'),
      heading('behaves', 'Signals'), ...doc.signals.map((g, k) => h('div', { class: `pf-item${(ed.at || 0) === k ? ' sel' : ''}`, 'data-row': 'signals', onfocusin: () => { if (ed.at !== k) { ed.at = k; ed.put('left').querySelectorAll('[data-row]').forEach((r, i) => r.classList.toggle('sel', i === k)); ed.d.picture(ed); } } },
      rowHead(ed, 'signals', g, h('input', { value: g.name, 'aria-label': 'Name', onchange: (e) => { g.name = slug(e.target.value); e.target.value = g.name; ed.changed(); ed.d.picture(ed); } })),
      field('Unit', h('input', { value: g.unit || '', list: 'pf-units', oninput: (e) => { g.unit = e.target.value.trim(); ed.changed(); } })),
      field('Shape', select(Object.entries(SHAPES).map(([v, [t, about]]) => [v, about ? `${t}: ${about}` : t]), g.shape, (v) => { g.shape = v; if (v === 'points') g.points ??= [[0, 0], [5, 1], [10, 0]]; for (const [key, , start] of SHAPE_FIELDS[v]) g[key] ??= start; ed.at = k; ed.form(); ed.d.picture(ed); ed.changed(); })),
      howMany(g, ed), g.shape === 'formula' ? field('Formula', h('input', { value: g.formula || '', placeholder: '20 * sin(2*pi*t)', title: 'sin, cos, sqrt, exp, min, max, clamp(x, low, high), step(x), fmod(t, 2); in a row for many: i and n', oninput: (e) => { g.formula = e.target.value; ed.changed(); } })) : null,
      SHAPE_FIELDS[g.shape].map(([key, text]) => field(text, numberInput(g, key, ed))), g.shape === 'points' ? field('Again after (s)', numberInput(g, 'repeat', ed, { min: 0, placeholder: 'does not repeat' })) : null,
      field('Noise', numberInput(g, 'noise', ed, { min: 0, placeholder: '0' }), 'How far it strays, up and down. The same in every run'))),
    h('button', { onclick: () => { doc.signals.push({ name: free('signal', doc.signals.map((g) => g.name)), unit: '', shape: 'points', points: [[0, 0], [5, 1], [10, 0]] }); ed.at = doc.signals.length - 1; ed.form(); ed.d.picture(ed); ed.changed(); } }, '＋ Signal'),
    h('datalist', { id: 'pf-units' }, ['V', 'A', 'W', 'N', 'N*m', 'rad', 'deg', 'rad/s', 'm', 'm/s', 'degC', 'Pa', 'W/m^2', '%'].map((u) => h('option', { value: u })))];
  },
  picture: (ed) => {
    const g = ed.doc.signals[ed.at || 0], box = ed.put('picture');
    if (g?.shape !== 'points') return box.replaceChildren(h('p', { class: 'pf-tip' }, 'Its curve is in the test run below. For a curve of your own, choose the shape Points: they are dragged here.'));
    const W = Math.max(360, box.clientWidth), H = Math.max(180, Math.min(340, box.clientHeight - 34)), L = 50, B = 24, T = 14, R = 16, end = () => Math.max(Number(ed.doc.test.duration) || 1, ...g.points.map((p) => p[0])), pts = g.points;
    let range = null;
    const limits = () => { const v = pts.map((p) => p[1]), lo = Math.min(...v), hi = Math.max(...v), pad = (hi - lo || Math.abs(hi) || 1) * 0.3; return [lo - pad, hi + pad]; };
    const svg = s('svg', { viewBox: `0 0 ${W} ${H}`, class: 'ae-plot pf-points', style: `height:${H}px`, role: 'img', 'aria-label': `The points of ${g.name}` });
    let held = null;
    const draw = () => {
      const [lo, hi] = held ? range : (range = limits()), t1 = held ? held.t1 : end(), x = (t) => L + (W - L - R) * t / t1, y = (v) => T + (H - T - B) * (1 - (v - lo) / (hi - lo));
      Object.assign(svg, { from: (e) => { const r = svg.getBoundingClientRect(); return [((e.clientX - r.left) / r.width * W - L) / (W - L - R) * t1, lo + (hi - lo) * (1 - ((e.clientY - r.top) / r.height * H - T) / (H - T - B))]; } });
      const round = (v) => Number(v.toPrecision(3));
      svg.replaceChildren(s('rect', { x: L, y: T, width: W - L - R, height: H - T - B, class: 'pf-sheet' }), ...[0, 1, 2, 3, 4].flatMap((k) => { const v = lo + (hi - lo) * k / 4, a = label(L - 6, y(v) + 3, short(round(v)), 'ae-tick'); a.setAttribute('text-anchor', 'end'); return [s('line', { x1: L, x2: W - R, y1: y(v), y2: y(v), class: 'ae-grid' }), a, label(x(t1 * k / 4), H - 7, `${short(round(t1 * k / 4))} s`, 'ae-tick')]; }),
        s('path', { d: `M${x(0)},${y(pts[0][1])}${pts.map((p) => `L${x(p[0])},${y(p[1])}`).join('')}L${W - R},${y(pts.at(-1)[1])}`, class: 'ae-line', style: `stroke:${DOMAIN_COLORS.environment}` }),
        ...pts.map((p, k) => { const c = s('circle', { cx: x(p[0]), cy: y(p[1]), r: 6, class: 'pf-handle', 'data-k': k }); c.append(s('title', {})); c.firstChild.textContent = `${short(p[0])} s: ${short(p[1])} ${g.unit || ''} (double-click removes it)`; return c; }));
    };
    let last = { k: -1, time: -Infinity };                     // each press draws the points anew, so the browser sends no double-click: the second press is known here
    svg.addEventListener('pointerdown', (e) => {
      let k = e.target.dataset?.k;
      const again = k !== undefined && Number(k) === last.k && e.timeStamp - last.time < 450;
      last = { k: k === undefined ? -1 : Number(k), time: e.timeStamp };
      if (again && pts.length > 2) { pts.splice(Number(k), 1); last.k = -1; draw(); ed.changed(); return; }
      if (k === undefined) { if (e.target.tagName === 'text') return; const [t, v] = svg.from(e); if (t < 0) return; pts.push([Number(t.toPrecision(3)), Number(v.toPrecision(3))]); pts.sort((a, b) => a[0] - b[0]); k = pts.findIndex((p) => p[0] === Number(t.toPrecision(3))); }
      held = { k: Number(k), t1: end() }; svg.setPointerCapture(e.pointerId); draw();
    });
    svg.addEventListener('pointermove', (e) => {
      if (!held) return;
      const [t, v] = svg.from(e), k = held.k, gap = held.t1 / 1000;
      pts[k] = [Number(Math.max(k ? pts[k - 1][0] + gap : 0, Math.min(k < pts.length - 1 ? pts[k + 1][0] - gap : held.t1, t)).toPrecision(4)), Number(v.toPrecision(3))];
      draw();
    });
    svg.addEventListener('pointerup', () => { if (held) { held = null; draw(); ed.changed(); } });
    draw();
    box.replaceChildren(h('p', { class: 'pf-tip' }, `${g.name}: drag a point, click to add one, double-click to remove it.`), svg);
  },
});

// -- electrical ----------------------------------------------------------------------------------------------------------------
const P = (id, type, x, y, more = {}) => ({ id, type, at: [x, y], turn: 0, flip: false, ...more });
const SNIPPETS = [
  ['Resistor, capacitor', 'R1 in out 1k\nC1 out 0 100n\n'], ['Diode with its model', 'D1 a k DMOD\n.model DMOD D(IS=2.5n N=1.75 RS=0.5)\n'], ['MOSFET', 'M1 d g s s NFET W=1 L=1u\n.model NFET NMOS(LEVEL=1 VTO=2 KP=20u)\n'],
  ['Behavioural source', 'B1 out 0 V=limit(10*V(in), 0, 5)\n'], ['Switch', 'S1 a b ctl 0 SWMOD\n.model SWMOD SW(VT=2.5 VH=0.1 RON=0.05 ROFF=10meg)\n'], ['Subcircuit', '.subckt divider in out gnd\nR1 in out 10k\nR2 out gnd 10k\n.ends\nX1 a b 0 divider\n'], ['Current sense', 'Vsense a b 0\n']];
const electrical = editor('electrical', {
  kind: 'electrical', title: 'Electrical part', runs: true, values: true, duration: 0.01, good: 'Nothing missing. ngspice runs it with the rest of the project.',
  intro: 'A circuit as one part: draw it, or write it as a SPICE script. What you mark as input and output become its pins.',
  starts: [
    { name: 'RC low-pass', text: 'A filter: resistor, capacitor, one input, one output', doc: { name: 'RC low-pass', mode: 'drawing', test: { inputs: { vin: 5 }, duration: 0.01 }, drawing: { parts: [P('IN1', 'in_v', 0, 0, { name: 'vin' }), P('R1', 'resistor', 60, 0, { value: '1k' }), P('C1', 'capacitor', 130, 40, { value: '1u', turn: 1 }), P('GND1', 'ground', 130, 90), P('OUT1', 'out_v', 180, 0, { name: 'vout', value: 'mean' })], links: [['IN1|pin', 'R1|1'], ['R1|2', 'C1|1'], ['C1|2', 'GND1|gnd'], ['R1|2', 'OUT1|pin']] } } },
    { name: 'Amplifier', text: 'An op-amp with gain 11, limited by its supply', doc: { name: 'Sensor amplifier', mode: 'drawing', test: { inputs: { vin: 0.2 }, duration: 0.005 }, drawing: { parts: [P('IN1', 'in_v', 0, -10, { name: 'vin' }), P('U1', 'opamp', 90, 0, { value: '0 5' }), P('R1', 'resistor', 100, 60, { value: '10k' }), P('R2', 'resistor', 40, 110, { value: '1k', turn: 1 }), P('GND1', 'ground', 40, 160), P('OUT1', 'out_v', 180, 0, { name: 'vout', value: 'mean' })], links: [['IN1|pin', 'U1|+'], ['U1|out', 'OUT1|pin'], ['U1|out', 'R1|2'], ['R1|1', 'U1|-'], ['R1|1', 'R2|1'], ['R2|2', 'GND1|gnd']] } } },
    { name: 'Transistor switch', text: 'A MOSFET that switches a load, with its current', doc: { name: 'Load switch', mode: 'drawing', test: { inputs: { gate: 5, supply: 12 }, duration: 0.002 }, drawing: { parts: [P('IN1', 'in_v', 0, 100, { name: 'gate' }), P('RG', 'resistor', 50, 100, { value: '100' }), P('M1', 'nmos', 130, 100), P('GND1', 'ground', 140, 150), P('RL', 'resistor', 140, 30, { value: '12', turn: 1 }), P('A1', 'ammeter', 100, -20, { name: 'load_current' }), P('IN2', 'in_v', 40, -20, { name: 'supply' }), P('OUT1', 'out_v', 200, 65, { name: 'drain', value: 'mean' })], links: [['IN1|pin', 'RG|1'], ['RG|2', 'M1|G'], ['M1|S', 'GND1|gnd'], ['RL|2', 'M1|D'], ['A1|2', 'RL|1'], ['IN2|pin', 'A1|1'], ['M1|D', 'OUT1|pin']] } } },
    { name: 'Empty sheet', text: 'Draw it from nothing', doc: { name: 'My circuit', mode: 'drawing', drawing: { parts: [], links: [] } } },
    { name: 'SPICE script', text: 'Write or paste a netlist, name its pins', doc: { name: 'My circuit', mode: 'script', script: '* A divider with a capacitor\nVin in 0 5\nR1 in out 10k\nR2 out 0 10k\nC1 out 0 100n\n', pins: [{ name: 'vin', direction: 'in', target: 'Vin' }, { name: 'vout', direction: 'out', target: 'V(out)', mode: 'mean' }], drawing: { parts: [], links: [] }, test: { inputs: { vin: 5 }, duration: 0.01 } } }],
  form: (ed) => {
    const { doc } = ed, script = doc.mode === 'script';
    doc.drawing ??= { parts: [], links: [] };
    const way = (mode, name, about) => h('button', { type: 'button', 'aria-pressed': String((doc.mode || 'drawing') === mode), title: about, onclick: () => { doc.mode = mode; ed.form(); ed.d.picture(ed); ed.changed(); } }, name);
    const ways = h('div', { class: 'pf-ways', role: 'group', 'aria-label': 'How it is described' }, way('drawing', 'Drawing', 'Draw the circuit'), way('script', 'SPICE script', 'Write the netlist by hand'));
    if (!script) {
      const groups = [...new Set(Object.values(ELEMENTS).map((e) => e[5]))];
      return [ways, ...groups.flatMap((g) => [heading(g === 'Pins of the part' ? 'connects' : 'behaves', g), h('div', { class: 'pf-palette' }, Object.entries(ELEMENTS).filter(([, e]) => e[5] === g).map(([type, e]) => h('button', { type: 'button', title: `Put a ${e[1].toLowerCase()} on the sheet`, onclick: () => ed.sketch?.add(type) }, e[1])))]), h('div', { id: 'pf-element' })];      // below: the palette stays where it is
    }
    doc.pins ??= [];
    const known = ed.checked?.scan || { sources: [], nodes: [] };
    const pin = (p) => h('div', { class: 'pf-item' }, rowHead(ed, 'pins', p, [h('input', { value: p.name, 'aria-label': 'Name of the pin', onchange: (e) => { keepInput(ed, p.name, slug(e.target.value)); p.name = slug(e.target.value); e.target.value = p.name; ed.changed(); } }), select([['in', '→ in'], ['out', '← out']], p.direction, (v) => { p.direction = v; p.target = ''; ed.form(); ed.changed(); }, { 'aria-label': 'Direction' })]),
      p.direction === 'in' ? field('Drives', h('input', { value: p.target || '', list: 'pf-sources', placeholder: 'a source: Vin', onchange: (e) => { p.target = e.target.value.trim(); ed.changed(); } }), 'A voltage or current source of the script. Its value then comes from the pin')
        : [field('Reads', h('input', { value: p.target || '', list: 'pf-vectors', placeholder: 'V(out) or i(Vsense)', onchange: (e) => { p.target = e.target.value.trim(); ed.changed(); } })), field('As', select([['mean', 'mean of the step'], ['last', 'last value'], ['rms', 'RMS'], ['min', 'lowest'], ['max', 'highest']], p.mode || 'mean', (v) => { p.mode = v; ed.changed(); }))]);
    return [ways, heading('connects', 'Pins of the part'), ...doc.pins.map(pin), h('div', { class: 'be-row' }, h('button', { onclick: () => { doc.pins.push({ name: free('in', doc.pins.map((p) => p.name)), direction: 'in', target: '' }); ed.form(); ed.changed(); } }, '＋ Input'), h('button', { onclick: () => { doc.pins.push({ name: free('out', doc.pins.map((p) => p.name)), direction: 'out', target: '', mode: 'mean' }); ed.form(); ed.changed(); } }, '＋ Output')),
      heading('behaves', 'Put into the script'), h('div', { class: 'pf-palette' }, SNIPPETS.map(([name, text]) => h('button', { type: 'button', title: text, onclick: () => insert(ed, text) }, name))),
      h('datalist', { id: 'pf-sources' }, known.sources.map((v) => h('option', { value: v.name }))), h('datalist', { id: 'pf-vectors' }, [...known.nodes.filter((n) => n !== '0').map((n) => `V(${n})`), ...known.sources.filter((v) => /^v/i.test(v.name)).map((v) => `i(${v.name})`)].map((v) => h('option', { value: v })))];
  },
  picture: (ed) => {
    const { doc } = ed, box = ed.put('picture');
    if (doc.mode === 'script') {
      ed.sketch = null;
      const area = h('textarea', { class: 'pf-script', id: 'pf-script', spellcheck: false, 'aria-label': 'SPICE script', value: doc.script || '', oninput: (e) => { doc.script = e.target.value; ed.changed(); } });
      box.replaceChildren(h('div', { class: 'be-row pf-bar' }, h('b', {}, 'SPICE script'), h('small', {}, 'Node 0 is ground. Leave out .tran and .end: the Lab sets the time.'), h('span', { class: 'spacer' }), doc.drawing?.parts.length ? h('button', { title: 'Replace the script by what the drawing says', onclick: async () => {
        if ((doc.script || '').trim() && !await askSure('Replace the script by the drawing\'s?')) return;
        const made = await api('partkind/check', { doc: { ...doc, mode: 'drawing' } });
        if (made.errors.length) return toast(made.errors[0], true);
        doc.script = made.netlist.replace(/^\.end\s*$/m, '');
        doc.pins = [...made.inputs, ...made.outputs].map((p) => ({ name: p.name, direction: p.direction, target: p.source || p.current_source || p.vector, mode: p.mode }));
        ed.form(); ed.d.picture(ed); ed.changed();
      } }, 'Take it from the drawing') : null), area);
      return;
    }
    const sheet = h('div', { class: 'pf-sheetbox' }), tool = (text, title, work) => h('button', { type: 'button', title, onclick: () => work() }, text);
    box.replaceChildren(h('div', { class: 'be-row pf-bar' }, tool('↶', 'Undo (Ctrl+Z)', () => ed.sketch.undo()), tool('↷', 'Do it again (Ctrl+Y)', () => ed.sketch.redo()), tool('⟳ Turn', 'Turn the chosen element (R)', () => ed.sketch.turn(false)), tool('⇋ Mirror', 'Mirror it (F)', () => ed.sketch.turn(true)), tool('✕ Remove', 'Remove the chosen element or wire (Delete)', () => ed.sketch.remove()), tool('Fit', 'All of it in view', () => ed.sketch.fit()), h('small', {}, 'Click a pin, then another, to wire them.')), sheet);
    ed.sketch = sketch(sheet, { get: () => ed.doc?.drawing, changed: ed.changed, selected: (p) => element(ed, p) });
  },
  told: (ed) => { if (ed.doc.mode === 'script' && !ed.put('left').contains(document.activeElement)) ed.form(); },
  extra: (ed) => (ed.checked?.netlist ? [h('details', { class: 'pf-more' }, h('summary', {}, 'The SPICE netlist'), h('pre', {}, ed.checked.netlist))] : []),
  close: (ed) => { ed.sketch = null; },
});
function insert(ed, text) {
  const area = $('pf-script'), at = area.selectionStart, value = area.value, lead = at && value[at - 1] !== '\n' ? '\n' : '';
  area.value = value.slice(0, at) + lead + text + value.slice(area.selectionEnd);
  area.focus(); area.selectionStart = area.selectionEnd = at + lead.length + text.length;
  ed.doc.script = area.value; ed.changed();
}
/** The chosen element of the drawing: its name and value, below the palette. */
function element(ed, p) {
  const box = $('pf-element');
  if (!box) return;
  if (!p) return box.replaceChildren();
  const [, name, , , about] = ELEMENTS[p.type], redraw = () => { ed.sketch.draw(); ed.changed(); }, pin = ['in_v', 'in_i', 'out_v'].includes(p.type);
  let typing = false;                                             // one step back for all that is typed in one go
  box.replaceChildren(...[heading('what', name), pin || p.type === 'ammeter' ? field(pin ? 'Pin name' : 'Pin for its current', h('input', { value: p.name || '', placeholder: pin ? '' : 'none: only measures', onchange: (e) => { const from = p.name; ed.sketch.mark(); p.name = e.target.value.trim() ? slug(e.target.value) : ''; e.target.value = p.name; keepInput(ed, from, p.name); redraw(); } })) : null,
    p.type === 'ground' || pin ? null : field('Name', h('input', { value: p.id, onchange: (e) => { if (!ed.sketch.rename(p.id, e.target.value.trim())) e.target.value = p.id; } })),
    p.type === 'out_v' ? field('Read as', select([['mean', 'mean of the step'], ['last', 'last value'], ['rms', 'RMS'], ['min', 'lowest'], ['max', 'highest']], p.value || 'mean', (v) => { ed.sketch.mark(); p.value = v; redraw(); })) : about ? field('Value', h('input', { value: p.value || '', title: about, oninput: (e) => { if (!typing) ed.sketch.mark(); typing = true; p.value = e.target.value.trim(); redraw(); }, onchange: () => { typing = false; } })) : null,
    about && p.type !== 'out_v' ? h('p', { class: 'ps-soft' }, about) : null].filter(Boolean));
  box.scrollIntoView({ block: 'nearest' });
}

// -- sources, instruments, 3-D bodies: set up, tried, named ---------------------------------------------------------------------
const WORDS = { minimum: ['Lowest', 'the value at one end'], maximum: ['Highest', 'the value at the other end'], value: ['Starts at', 'its value before you touch it'], unit: ['Unit', 'shown beside the value'], step: ['Step', '0: any value'], off: ['Off value', ''], on: ['On value', ''], momentary: ['Springs back', 'a push button: on only while pressed'],
  timebase: ['Time shown (s)', 'how much time is on the screen'], mode: ['Mode', ''], layout: ['Traces', 'each in its own strip, or over each other'], threshold: ['Threshold', 'above it: on'], color: ['Colour', ''], length: ['Length (m)', ''], radius: ['Radius (m)', ''], offset: ['Offset (°)', 'the angle that counts as 0'], wheel_radius: ['Wheel radius (m)', ''], stroke: ['Stroke (m)', ''],
  x: ['Place x (m)', 'on the floor of the 3-D view'], z: ['Place z (m)', 'on the floor of the 3-D view'], yaw: ['Turned (°)', ''], volume: ['Volume', '0 to 1'], muted: ['Muted', ''], high_pass: ['High-pass (Hz)', 'takes a steady level away'], gain: ['Gain', ''], rotate: ['Turned (°)', ''], line_end: ['Line end', 'what Enter sends'], component: ['Catalog part', 'its id in the Arduino catalog, e.g. servo-sg90'], scale: ['Scale', '1: life size'], bias: ['Bias (V)', 'the level of silence'], swing: ['Swing (V)', 'how far sound moves it'] };
const CHOICES = { mode: { oscilloscope: ['roll', 'sweep'], multimeter: ['value', 'mean', 'rms', 'min', 'max', 'pp'] }, layout: ['stack', 'overlay'], line_end: ['CRLF', 'LF', 'none'], rotate: [0, 90, 180, 270] };
const PLACE = ['x', 'z', 'yaw'];
function settingsForm(ed) {
  const { doc } = ed, base = info.bases.find((b) => b.id === doc.base), one = (key) => {
    const start = base.settings[key], [text, hint] = WORDS[key] || [key.replace(/_/g, ' '), ''], value = doc.settings[key] ?? start, choices = Array.isArray(CHOICES[key]) ? CHOICES[key] : CHOICES[key]?.[doc.base];
    const set = (v) => { doc.settings[key] = v; ed.changed(); ed.d.picture(ed); };
    if (typeof start === 'boolean') return tick(doc.settings, key, { changed: () => set(doc.settings[key]) }, text, hint, start);
    if (choices) return field(text, select(choices, value, (v) => set(typeof start === 'number' ? Number(v) : v)), hint);
    if (key === 'color') return field(text, h('input', { type: 'color', value, oninput: (e) => set(e.target.value) }), hint);
    if (typeof start === 'number') return field(text, h('input', { type: 'number', step: 'any', value, oninput: (e) => { if (e.target.value !== '') set(Number(e.target.value)); } }), hint);
    return field(text, h('input', { value, oninput: (e) => set(e.target.value) }), hint);
  };
  const keys = Object.keys(base.settings).filter((k) => typeof base.settings[k] !== 'object'), place = keys.filter((k) => PLACE.includes(k) && doc.kind === 'scene'), look = keys.filter((k) => ['color', 'length', 'radius', 'wheel_radius', 'stroke', 'scale', 'component'].includes(k)), rest = keys.filter((k) => !place.includes(k) && !look.includes(k));
  return [h('p', { class: 'ps-soft' }, base.description), rest.length ? [heading('behaves', 'How it behaves'), rest.map(one)] : null, look.length ? [heading('looks', 'How it looks'), look.map(one)] : null, place.length ? [heading('looks', 'Where it stands'), place.map(one)] : null].flat(Infinity).filter(Boolean);
}
const setupStarts = (kind) => () => info.bases.filter((b) => b.kind === kind && !b.base).map((b) => ({ name: `${GLYPHS[b.icon] || '▢'} ${b.name}`, text: b.description, doc: { name: b.name, base: b.id, settings: { ...b.settings } } }));
/** A slider that stands for the signal, so that one sees what the part does with it. */
const tryValue = (ed, low, high, start, show) => { ed.tried = ed.tried === undefined || ed.tried < low || ed.tried > high ? start : ed.tried; const out = h('b', {}, short(ed.tried)); return h('label', { class: 'pf-try' }, 'Try a value', h('input', { type: 'range', min: low, max: high, step: (high - low) / 200, value: ed.tried, oninput: (e) => { ed.tried = Number(e.target.value); out.textContent = short(ed.tried); show(); } }), out); };

const source = editor('source', {
  apply: (ed, node) => { node.settings = { ...node.settings, ...ed.doc.settings }; },
  title: 'Source', good: 'Nothing missing. You move it while the project runs.', intro: 'Something you set by hand during a run: a potentiometer, a throttle, a switch, a push button, the microphone.', starts: setupStarts('source'), form: settingsForm,
  picture: (ed) => {
    const { doc } = ed, v = doc.settings, unit = v.unit ? ` ${v.unit}` : '', out = h('b', { class: 'pf-big' }), box = h('div', { class: 'pf-stand' });
    if (doc.base === 'slider') { const show = (x) => { out.textContent = `${short(x)}${unit}`; }; show(v.value); box.append(out, h('input', { type: 'range', min: v.minimum, max: v.maximum, step: v.step || (v.maximum - v.minimum) / 500 || 1, value: v.value, 'aria-label': doc.name, oninput: (e) => show(Number(e.target.value)) }), h('small', {}, `${short(v.minimum)} … ${short(v.maximum)}${unit}`)); }
    else if (doc.base === 'switch') { let on = v.value === v.on && v.on !== v.off; const key = h('button', { class: 'pf-key', type: 'button' }), show = () => { key.textContent = on ? 'ON' : 'OFF'; key.classList.toggle('active', on); out.textContent = `${short(on ? v.on : v.off)}${unit}`; }; show(); if (v.momentary) { key.onpointerdown = () => { on = true; show(); }; key.onpointerup = key.onpointerleave = () => { on = false; show(); }; } else key.onclick = () => { on = !on; show(); }; box.append(out, key, h('small', {}, v.momentary ? 'on while pressed' : 'stays where you put it')); }
    else box.append(h('i', { class: 'pf-glyph' }, '🎤'), out, h('small', {}, `silence is ${short(v.bias)} V, sound moves it by ${short(v.swing)} V`));
    ed.put('picture').replaceChildren(h('p', { class: 'pf-tip' }, 'This is how it feels in the Lab: try it.'), box);
  },
});
const onPanel = (ed) => ed.doc?.base === panel.PART;
const instrument = editor('instrument', {
  apply: (ed, node) => {
    const wrong = ed.d.check(ed).errors[0];
    if (wrong) throw new Error(wrong);
    if (onPanel(ed)) panel.applyTo(node, ed.doc.settings, lab.graph); else node.settings = { ...node.settings, ...ed.doc.settings };
  },
  check: (ed) => (onPanel(ed) ? panel.check(ed) : { errors: [], warnings: [] }),
  title: 'Instrument', good: 'Nothing missing. It only looks: it never changes the simulation.', intro: 'Something that shows signals. Build a front panel of your own (▤) from traces, dials, bars, lamps and numbers, or take a ready instrument: most of them can be edited as a panel too.',
  starts: () => [...panel.starts(), ...setupStarts('instrument')().filter((o) => o.doc.base !== panel.PART)],
  form: (ed) => (onPanel(ed) ? panel.form(ed) : [panel.takeOver(ed, info.bases.find((b) => b.id === ed.doc.base)), ...settingsForm(ed)]),
  picture: (ed) => {
    if (onPanel(ed)) return panel.picture(ed);
    const { doc } = ed, v = doc.settings, box = h('div', { class: 'pf-stand' }), W = 420, H = 220;
    const draw = () => {
      const x = ed.tried ?? 0, svg = s('svg', { viewBox: `0 0 ${W} ${H}`, class: 'pf-screen', role: 'img', 'aria-label': `${doc.name}, a sketch` });
      if (['oscilloscope', 'logic_analyser', 'xy_plotter'].includes(doc.base)) {
        for (let k = 0; k <= 8; k++) svg.append(s('line', { x1: k * W / 8, x2: k * W / 8, y1: 0, y2: H, class: 'pf-gridline' }), s('line', { y1: k * H / 8, y2: k * H / 8, x1: 0, x2: W, class: 'pf-gridline' }));
        const span = Number(v.timebase) || 0.5, n = doc.base === 'oscilloscope' ? 3 : doc.base === 'xy_plotter' ? 1 : 4, over = v.layout === 'overlay';
        for (let c = 0; c < n; c++) { const mid = over ? H / 2 : H * (c + 0.5) / n, amp = over ? H * 0.32 : H * 0.36 / n; svg.append(s('path', { d: Array.from({ length: 241 }, (_, i) => { const t = i / 240, w = 2 * Math.PI * (2 + c) * span * t * 2; const px = doc.base === 'xy_plotter' ? W / 2 + 120 * Math.cos(6.283 * t) : t * W, py = doc.base === 'xy_plotter' ? H / 2 - 80 * Math.sin(12.566 * t) : mid - amp * (doc.base === 'logic_analyser' ? Math.sign(Math.sin(w) || 1) : Math.sin(w)); return `${i ? 'L' : 'M'}${px.toFixed(1)},${py.toFixed(1)}`; }).join(''), class: 'pf-trace', style: `stroke:${TRACE_COLORS[c]}` })); }
        if (doc.base !== 'xy_plotter') svg.append(label(W - 60, H - 8, `${short(span)} s ${v.mode || ''}`, 'pf-onscreen'));
      } else if (doc.base === 'gauge') {
        const lo = Number(v.minimum), hi = Number(v.maximum), a = (f) => Math.PI * (1.25 - 1.5 * f), at = (f, r) => [W / 2 + r * Math.cos(a(f)), 130 - r * Math.sin(a(f))], f = Math.max(0, Math.min(1, (x - lo) / (hi - lo || 1)));
        for (let k = 0; k <= 10; k++) { const [p, q] = [at(k / 10, 90), at(k / 10, k % 5 ? 82 : 76)]; svg.append(s('line', { x1: p[0], y1: p[1], x2: q[0], y2: q[1], class: 'pf-tickline' })); if (k % 5 === 0) { const t = at(k / 10, 108); svg.append(label(t[0], t[1] + 4, short(lo + (hi - lo) * k / 10), 'pf-onscreen')); } }
        const p = at(f, 74); svg.append(s('line', { x1: W / 2, y1: 130, x2: p[0], y2: p[1], class: 'pf-needle' }), s('circle', { cx: W / 2, cy: 130, r: 6, class: 'pf-hub' }), label(W / 2, 180, short(x), 'pf-reading'));
      } else if (doc.base === 'led') { const lit = x > Number(v.threshold); svg.append(s('circle', { cx: W / 2, cy: 100, r: 46, style: `fill:${lit ? v.color : '#2a2d31'};stroke:#777;filter:${lit ? `drop-shadow(0 0 18px ${v.color})` : 'none'}` }), label(W / 2, 185, lit ? 'on' : `off until above ${short(v.threshold)}`, 'pf-onscreen')); }
      else svg.append(label(W / 2, 110, GLYPHS[info.bases.find((b) => b.id === doc.base).icon] || '▢', 'pf-bigglyph'), label(W / 2, 170, doc.base === 'multimeter' ? `shows: ${v.mode}` : doc.name, 'pf-onscreen'));
      box.firstChild ? box.firstChild.replaceWith(svg) : box.append(svg);
    };
    const range = doc.base === 'gauge' ? [Number(v.minimum), Number(v.maximum)] : doc.base === 'led' ? [Math.min(0, v.threshold * 2), Math.max(1, v.threshold * 2)] : null, slider = range && range[1] > range[0] ? tryValue(ed, ...range, (range[0] + range[1]) / 2, () => draw()) : null;
    draw(); if (slider) box.append(slider);
    ed.put('picture').replaceChildren(h('p', { class: 'pf-tip' }, 'A sketch with made-up signals. On the schematic it shows what you wire to it.'), box);
  },
});
let camera = null, turning = 0;
const own = (ed) => ed.doc?.base === body.PART;
/** The button that makes a ready body one's own: shapes, parameters, constraints and joints to change. */
function bodyChange(ed) {
  const base = info.bases.find((b) => b.id === ed.doc.base);
  if (!body.editable(base.icon)) return [];
  return [h('div', { class: 'bb-card' }, h('button', { class: 'primary', type: 'button', onclick: async () => {
    try { const settings = await body.takeOver(base, ed.doc.settings); ed.doc.base = body.PART; ed.doc.settings = settings; ed.changed(); ed.form(); ed.d.picture(ed); } catch (error) { toast(error.message, true); }
  } }, '✎ Edit its shape'), h('p', { class: 'ps-soft' }, 'Its shapes, sizes, constraints and joints become yours to change.'))];
}
const scene = editor('scene', {
  apply: (ed, node) => {
    const wrong = ed.d.check(ed).errors[0];
    if (wrong) throw new Error(wrong);
    if (own(ed)) body.applyTo(node, ed.doc.settings, lab.graph); else node.settings = { ...node.settings, ...ed.doc.settings };
  },
  check: (ed) => (own(ed) ? body.check(ed) : { errors: [], warnings: [] }), extra: (ed) => (own(ed) ? body.extra(ed) : []),
  title: '3-D body', good: 'Nothing missing. It moves in the 3-D view with the signal you wire to it.', intro: 'Something that shows the motion in the 3-D view. Build one of your own from shapes, parameters, constraints and joints, or take a ready one: its shape can be edited too.',
  starts: () => [...body.starts(), ...setupStarts('scene')().filter((o) => o.doc.base !== body.PART)],
  form: (ed) => (own(ed) ? body.form(ed) : [...bodyChange(ed), ...settingsForm(ed)]),
  picture: (ed) => {
    if (own(ed)) return body.picture(ed);
    const { doc } = ed, base = info.bases.find((b) => b.id === doc.base), box = ed.put('picture');
    const node = { id: 'preview', icon: base.icon, part: base.id, settings: { ...doc.settings, x: 0, z: 0 }, ports: base.ports.map((p) => ({ ...p })) };
    const angle = ['servo', 'motor', 'pendulum', 'part'].includes(base.icon), [low, high, start] = angle ? [-3.14, 3.14, 0.6] : base.icon === 'linear' ? [0, Number(doc.settings.stroke), doc.settings.stroke * 0.7] : base.icon === 'bar' ? [Number(doc.settings.minimum), Number(doc.settings.maximum), (Number(doc.settings.minimum) + Number(doc.settings.maximum)) * 0.6] : base.icon === 'cart' ? [-0.3, 0.3, 0] : [0, 1, 1];
    let canvas = box.querySelector('canvas');
    const again = canvas && ed.shown === doc;
    if (!again) {
      canvas = h('canvas', { class: 'pf-scene', 'aria-label': 'The body; drag to look round it' });
      camera = { ...cameraFor([300, 260, 260]), dist: 0.75, target: [0, 0.09, 0] };
      ed.shown = doc;
      orbit(canvas, camera, () => ed.paint(), { min: 0.1, max: 4 });
    }
    ed.paint = () => { if (canvas.isConnected) paint(canvas, camera, previewBodies(node, ed.tried ?? 0), { floor: 0.05 }); };
    box.replaceChildren(h('p', { class: 'pf-tip' }, `Drag to look round it. The slider stands for ${angle ? 'the angle (rad)' : `its ${base.ports[0].name}`}.`), canvas, high > low ? tryValue(ed, low, high, start, () => ed.paint()) : '');
    cancelAnimationFrame(turning); turning = requestAnimationFrame(() => { ed.paint(); setTimeout(() => ed.doc === doc && ed.paint(), 700); });      // a catalog part's shape comes a little later
  },
  close: (ed) => { ed.shown = null; },
});

// -- buses ---------------------------------------------------------------------------------------------------------------------
/** The topics the library's parts speak on by themselves: topic -> names. */
function speakers() {
  const found = new Map();
  for (const p of lab.parts) { const o = p.template?.options || {}; for (const topic of new Set([...Object.values(o.events || {}), ...Object.values(o.subscribe || {})])) if (typeof topic === 'string') found.set(topic, [...(found.get(topic) || []), p.name]); }
  return found;
}
const TECH = [[/can/i, 'CAN'], [/uart|console|serial/i, 'UART'], [/485/, 'RS-485'], [/i2c/i, 'I²C'], [/spi/i, 'SPI'], [/eth|udp|tcp/i, 'Ethernet'], [/ble|bluetooth/i, 'BLE'], [/wifi|mqtt/i, 'Wi-Fi'], [/lora/i, 'LoRa'], [/nfc|rfid/i, 'NFC']];
const tech = (topic) => TECH.find(([re]) => re.test(topic))?.[1] || 'Bus';
const bus = editor('bus', {
  title: 'Bus', good: 'Nothing missing. Parts that use the same name hear each other.', intro: 'A line or a radio channel that several parts share. What makes them meet is its name.',
  starts: () => [...[...speakers()].sort((a, b) => b[1].length - a[1].length).slice(0, 9).map(([topic, who]) => ({ name: `${topic}`, text: `${tech(topic)}: ${who.length} part${who.length === 1 ? '' : 's'} of the library speak${who.length === 1 ? 's' : ''} on it, e.g. ${who[0]}`, doc: { name: `${tech(topic)} ${topic}`, topic } })), { name: 'A name of your own', text: 'A second CAN, a private link', doc: { name: 'My bus', topic: 'bus1' } }],
  form: (ed) => [heading('connects', 'Its name on the wire'), field('Name', h('input', { id: 'pf-topic', value: ed.doc.topic || '', list: 'pf-topics', spellcheck: false, oninput: (e) => { ed.doc.topic = e.target.value.trim(); ed.changed(); } }), 'Letters, digits, . - _ /  Parts publish and listen by this name'),
    h('datalist', { id: 'pf-topics' }, [...speakers().keys()].map((t) => h('option', { value: t }))), h('p', { class: 'ps-soft' }, 'On the schematic, wire the ⇄ pins of boards to it. A name with a dot (can.tx) is one direction of a bus.')],
  picture: (ed) => {
    const who = speakers().get(ed.doc.topic) || [], W = Math.max(400, ed.put('picture').clientWidth), H = Math.max(200, Math.min(320, ed.put('picture').clientHeight - 34)), across = Math.max(2, Math.floor((W - 20) / 180)), shown = who.slice(0, across * 2), svg = s('svg', { viewBox: `0 0 ${W} ${H}`, class: 'pf-net', role: 'img', 'aria-label': `${ed.doc.topic}: ${who.join(', ') || 'no part yet'}` });
    svg.append(s('line', { x1: 30, x2: W - 30, y1: H / 2, y2: H / 2, class: 'pf-busline', style: `stroke:${KIND_COLORS.bus}` }), s('rect', { x: W / 2 - 70, y: H / 2 - 13, width: 140, height: 26, rx: 13, style: `fill:${KIND_COLORS.bus}` }), (() => { const t = label(W / 2, H / 2 + 4, `${tech(ed.doc.topic || '')} · ${ed.doc.topic || '?'}`, 'pf-name'); t.style.fill = '#fff'; return t; })());
    shown.forEach((n, k) => { const x = 95 + (k % across) * 180, up = k < across, y = up ? 40 : H - 40; svg.append(s('line', { x1: x, x2: x, y1: up ? y + 18 : H / 2, y2: up ? H / 2 : y - 18, class: 'pf-line' }), s('rect', { x: x - 84, y: y - 18, width: 168, height: 36, rx: 3, class: 'pf-box', style: `fill:color-mix(in srgb, ${DOMAIN_COLORS.firmware} 35%, var(--panel2))` }), label(x, y + 4, n.length > 27 ? `${n.slice(0, 26)}…` : n, 'pf-name')); });
    ed.put('picture').replaceChildren(h('p', { class: 'pf-tip' }, who.length ? `${who.length} part${who.length === 1 ? '' : 's'} of the library use${who.length === 1 ? 's' : ''} this name by default${who.length > across * 2 ? `; ${across * 2} are drawn` : ''}.` : 'No part of the library uses this name by itself: set it on the boards you wire to it.'), svg);
  },
  moved: (ed) => ed.d.picture(ed),
});

// -- one's own version of a ready part ---------------------------------------------------------------------------------------------
const varied = (p) => p.kind === 'instance' && !p.made && !p.id.startsWith('user_') && !p.id.startsWith('actuatormod_') && !p.template?.options?.emulation && (Object.keys(p.parameters || {}).length || p.template?.options?.backend === 'renode');
const plain = (v) => (Array.isArray(v) ? v.join(', ') : String(v));
const version = editor('version', {
  title: 'Your version', runs: true, duration: 1, good: 'Nothing missing.',
  intro: 'A ready part with values of your own: this motor with that resistance, this board with that firmware. The ready part stays as it is.',
  starts: () => lab.parts.filter(varied).sort((a, b) => a.category.localeCompare(b.category)).map((p) => ({ name: p.name, text: `${p.category}. ${p.description || ''}`.slice(0, 120), doc: versionOf(p) })),
  form: (ed) => {
    const { doc } = ed, base = lab.partsById[doc.base], own = Object.entries(base.parameters || {}).filter(([, v]) => !(Array.isArray(v) && !v.length)), renode = base.template?.options?.backend === 'renode';
    doc.values ??= {};
    const row = ([key, start]) => { const input = h('input', { value: doc.values[key] === undefined ? '' : plain(doc.values[key]), placeholder: plain(start), title: `The ready part has ${plain(start)}`, oninput: (e) => { const v = e.target.value.trim(); if (v === '' || v === plain(start)) delete doc.values[key]; else doc.values[key] = v; input.closest('.be-field').classList.toggle('pf-own', key in doc.values); ed.changed(); } }), box = field(key.replace(/_/g, ' '), input); box.classList.toggle('pf-own', key in doc.values); box.dataset.find = key.replace(/_/g, ' ').toLowerCase(); return box; };
    const list = h('div', { class: 'pf-values' }, own.map(row));
    return [h('p', { class: 'ps-soft' }, `A version of ${base.name}. ${base.description || ''}`),
      renode ? [heading('behaves', 'Firmware'), field('File (.elf)', h('input', { value: doc.firmware || '', 'data-browse': 'file', 'data-ext': '.elf,.out,.axf,.hex,.bin', placeholder: base.template.options.firmware ? 'the one the part has' : 'none', onchange: (e) => { doc.firmware = e.target.value.trim(); ed.changed(); } })), takenOver(base) ? h('button', { title: 'Opens a copy of it in the board editor: the ready board stays as it is', onclick: () => boardFrom(base) }, 'Change its LEDs, buttons and pins…') : null] : null,
      own.length ? [heading('behaves', `Values (${own.length})`), h('p', { class: 'ps-soft' }, 'Grey is what the ready part has. Write over what is different.'), own.length > 10 ? h('input', { type: 'search', placeholder: 'Find a value…', 'aria-label': 'Find a value', oninput: (e) => { const w = e.target.value.trim().toLowerCase(); for (const f of list.children) f.hidden = !f.dataset.find.includes(w); } }) : null, list] : null].flat(Infinity).filter(Boolean);
  },
  picture: (ed) => {
    const { doc } = ed, base = lab.partsById[doc.base], own = Object.entries(doc.values || {}), rows = own.map(([k, v]) => h('tr', {}, h('td', {}, k.replace(/_/g, ' ')), h('td', {}, plain(base.parameters[k])), h('td', {}, '→'), h('td', {}, h('b', {}, plain(v)))));
    if (doc.firmware) rows.push(h('tr', {}, h('td', {}, 'firmware'), h('td', {}, base.template.options.firmware ? 'the part\'s own' : 'none'), h('td', {}, '→'), h('td', {}, h('b', {}, doc.firmware.split(/[\\/]/).pop()))));
    ed.put('picture').replaceChildren(h('div', { class: 'pf-diff' }, h('p', { class: 'ps-tag' }, h('i', { class: 'ps-box', style: `background:${DOMAIN_COLORS[base.domain]}` }), h('b', {}, base.name), ' with:'), rows.length ? h('table', {}, rows) : h('p', { class: 'ps-soft' }, 'Nothing different yet: write a value on the left.')), shapeCard(ed) || '');
  },
  moved: (ed) => ed.d.picture(ed),
  close: (ed) => { ed.round = null; },
  apply: async (ed, node) => {
    const { doc } = ed, checked = await api('partkind/check', { doc }), options = node.spec.options, base = lab.partsById[doc.base];
    if (checked.errors.length) throw new Error(checked.errors[0]);
    if (base.template?.options?.backend === 'python') { options.parameters = Object.fromEntries(Object.entries(doc.values).map(([k, v]) => { const start = base.parameters[k]; return [k, Array.isArray(start) ? (Array.isArray(v) ? v : String(v).split(',').map((x) => (start.every((s) => typeof s === 'number') && start.length ? Number(x) : x.trim()))) : typeof start === 'number' && !String(v).startsWith('@') ? Number(v) : v]; })); node.ports = (await api('ports', { spec: node.spec, root: lab.graph.root, signals: lab.graph.signals, couplings: [] })).ports; }
    if (doc.firmware) options.firmware = doc.firmware;
    const shown = lab.graph.nodes.find((n) => n.id === `${node.id}_body` && n.kind === 'scene');
    if (doc.body && shown) body.applyTo(shown, { ...shown.settings, model: doc.body }, lab.graph);
  },
});
/** Inputs with which it does something in its test run: full duty at its own voltage, a servo pulse off the middle. */
function driven(part) {
  const p = part.parameters || {}, volts = Number(p.voltage || p.supply || p.bus_voltage) || 12, start = { duty: 1, supply: volts, voltage: volts, supply_voltage: volts, vbus: volts, pulse_width: 0.0018, setpoint: 1, frequency: 50, amplitude: volts };
  return Object.fromEntries((part.ports || []).filter((q) => q.direction === 'in' && q.name in start).map((q) => [q.name, start[q.name]]));
}
/** The 3-D shape of a part of the library, to be edited; a ready part gets a version of one's own with it. Null: it has none to edit. */
export function shaper(part) {
  if (part.kind !== 'instance' || part.made === 'mechanism' || !part.look || lookOfPart(part).board !== undefined || !(part.made || varied(part))) return null;
  const take = async (model) => {
    await load();
    const mine = part.made && info.saved.find((p) => p.id === part.id.slice('made_'.length)), { library = null, ...old } = mine || {};
    const doc = mine ? { ...old, body: model } : { kind: 'version', description: '', ...versionOf(part), body: model, id: free(slug(`My ${part.name}`), info.saved.map((p) => p.id)) };
    const done = await api('partkind/save', { doc, library });
    lab.parts = done.parts;
    document.dispatchEvent(new CustomEvent('parts-changed'));
    await renew(done.part, done.doc);
    document.dispatchEvent(new CustomEvent('part-show', { detail: done.part }));
    toast(`${done.doc.name} has this shape now${mine ? '' : '; it is in the library, under My parts'}`);
  };
  return async () => { const model = await modelOf(part); if (!model) return toast(`${part.name} has no shape to edit`, true); return scene.open('', shapeAsk(part.name, model, 'library', take)); };
}
const shapeAsk = (name, model, back, take) => ({ doc: { name: `Shape of ${name}`, base: body.PART, settings: { x: 0, z: 0, yaw: 0, unit: 'auto', model } }, shape: { name, back, take } });
/** The same from the editor of a version: what is edited goes back into it. */
function shapeCard(ed) {
  const { doc } = ed, base = lab.partsById[doc.base];
  if (lookOfPart(base).board !== undefined || base.made === 'mechanism' || !base.look) return null;
  const key = JSON.stringify(doc.body || 0);
  if (!ed.round || ed.round.key !== key || ed.round.doc !== doc) {
    const host = h('div', { class: 'pv-host' });
    ed.round = { key, doc, host };
    requestAnimationFrame(() => picture(host, doc.body ? lookOfModel(doc.body) : lookOfPart(base)));
  }
  const edit = async () => scene.open('', shapeAsk(doc.name, doc.body ? structuredClone(doc.body) : await modelOf(base), 'version', async (model) => { doc.body = model; ed.changed(); $('made-scene').classList.add('hidden'); $('made-version').classList.remove('hidden'); }));
  return h('div', { class: 'pf-shape' }, heading('looks', 'How it looks'), ed.round.host, h('div', { class: 'be-row' }, h('button', { type: 'button', onclick: edit }, '✎ Edit its 3-D shape…'), doc.body ? h('button', { type: 'button', title: 'The shape of the ready part again', onclick: () => { delete doc.body; ed.changed(); } }, 'As the ready part') : null));
}
/** A ready dev board that the board editor can take over. */
const takenOver = (p) => p.id.startsWith('devboard_') && !p.board_file && p.template?.options?.board && p.id !== 'devboard_artix7_riscv';
const boardFrom = async (part) => { const { openBoardEditor } = await import('./boardbuilder.js'); return openBoardEditor('', { from: part.id }); };
function versionOf(part, values = {}, firmware = '') { return { name: `My ${part.name}`, base: part.id, values: { ...values }, firmware, test: { inputs: driven(part), duration: Math.min(1, Number(((part.template?.options?.max_step || 1e-4) * 20000).toPrecision(2))) } }; }

machine.use({ h, field, heading, select, slug, free, short, numberInput, howMany, keepInput });
const machineStarts = (kind) => () => (info.starts?.[kind] || []);
const mechanism = editor('mechanism', { ...machine.mechanism, starts: machineStarts('mechanism') });
const system = editor('system', { ...machine.system, starts: machineStarts('system') });
const antenna = editor('antenna', { ...antennaKind, starts: machineStarts('antenna') });
const detector = editor('detector', { ...detectorKind, starts: machineStarts('detector') });

export const EDITORS = { mechanism, system, electrical, thermal, mechanical, environment, source, instrument, scene, bus, version, antenna, detector };

/** What opens to change a library part, or null when it has nothing of its own to change. The ready part itself stays. */
export function changer(part) {
  if (part.made) return () => EDITORS[part.made].open(part.id.slice('made_'.length));
  if (['source', 'instrument', 'scene'].includes(part.kind)) return () => EDITORS[part.kind].open('', { doc: { name: `My ${part.name}`, base: part.base || part.id, settings: { ...part.settings } } });
  if (part.kind === 'bus') return () => bus.open('', { doc: { name: 'My bus', topic: 'bus1' } });
  if (part.id === 'ngspice_circuit') return () => electrical.open();
  if (takenOver(part)) return () => boardFrom(part);
  return varied(part) ? () => version.open('', { doc: versionOf(part) }) : null;
}
/** The same for a part on the schematic: what is changed can be applied to it. */
export function changeNode(node, part) {
  const target = node.id, made = node.spec?.options?.made || node.made, saved = made && lab.partsById[`made_${made}`];
  if (node.kind === 'instance' && saved && saved.made !== 'version') return () => EDITORS[saved.made].open(made, { target });
  if (['source', 'instrument', 'scene'].includes(node.kind) && lab.partsById[node.part]) return () => EDITORS[node.kind].open('', { target, doc: { name: node.label || node.id, base: node.part, settings: { ...lab.partsById[node.part].settings, ...node.settings } } });
  const ready = saved ? lab.partsById[saved.base] : part, options = node.spec?.options || {};
  if (node.kind !== 'instance' || !ready || !varied(ready)) return null;
  return () => version.open('', { target, doc: { ...versionOf(ready, options.parameters, ''), name: node.label || node.id } });
}
