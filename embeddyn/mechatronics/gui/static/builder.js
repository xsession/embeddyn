// embeddyn Lab: component builder. Describe a part (pins, parameters, state equations, output equations), test its
// step response and save it as a reusable library part (My parts), simulated by the python backend (gui/builder.py).
import { askSure } from './browse.js';
import { api, state as lab, toast } from './store.js';

const $ = (id) => document.getElementById(id);
const DOMAIN_COLORS = { electrical: '#e67e22', mechanical: '#2f80d1', thermal: '#d64541', environment: '#27ae60', firmware: '#8e5bd6' };
const TRACE = ['#3fa7d6', '#e3a12f', '#4caf6a', '#e5484d', '#a78bfa', '#2dd4bf'];
const b = { templates: [], parts: [], domains: [], folder: '', spec: null, dirty: false, result: null, loaded: false };

const esc = (v) => String(v ?? '').replace(/[&<>'"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', "'": '&#39;', '"': '&quot;' })[c]);
const clone = (v) => JSON.parse(JSON.stringify(v));

function blank() {
  return { id: 'new_part', name: 'New part', category: 'My parts', domain: 'electrical', icon: 'chip', description: '',
    inputs: [{ name: 'u', unit: '' }], outputs: [{ name: 'y', unit: '' }], parameters: [{ name: 'k', value: 1, unit: '' }],
    states: [], equations: { y: 'k * u' } };
}

/** What is there to begin with: never under the id of a saved part. */
function begin() { const spec = clone(b.templates[1] || blank()); return { ...spec, id: uniqueId(spec.id) }; }

async function load() {
  const data = await api('builder');
  b.templates = data.templates;
  b.parts = data.parts;
  b.libraries = data.libraries.filter((l) => !l.problem);
  b.domains = data.domains;
  b.folder = data.folder;
  $('bd-folder').textContent = data.folder;
  $('bd-folder').title = `Saved parts are written here: <id>.json (the spec) and <id>.py (the plant class)`;
  $('bd-domain').innerHTML = b.domains.map((d) => `<option>${d}</option>`).join('');
  renderList();
  if (!b.spec) edit(begin(), false);
  b.loaded = true;
}

function renderList() {
  $('bd-delete').disabled = !b.parts.some((p) => p.id === b.spec?.id);
  const row = (spec, kind) => `<div class="bd-item ${b.spec && b.spec.id === spec.id && kind === 'part' ? 'sel' : ''}" data-kind="${kind}" data-id="${esc(spec.id)}">
      <span class="bd-dot" style="background:${DOMAIN_COLORS[spec.domain] || '#777'}"></span>
      <span class="bd-name">${esc(spec.name)}<small>${esc(spec.id)} · ${spec.inputs.length} in / ${spec.outputs.length} out${spec.states.length ? ` · ${spec.states.length} states` : ''}</small></span></div>`;
  $('bd-parts').innerHTML = b.parts.map((s) => row(s, 'part')).join('') || '<div class="bd-empty">No saved parts yet.</div>';
  $('bd-templates').innerHTML = b.templates.map((s) => row(s, 'template')).join('');
  for (const item of document.querySelectorAll('#part-editor .bd-item')) item.onclick = async () => {
    if (b.dirty && !await askSure('Discard the unsaved changes of this part?')) return;
    const pool = item.dataset.kind === 'part' ? b.parts : b.templates;
    const spec = clone(pool.find((s) => s.id === item.dataset.id));
    if (item.dataset.kind === 'template') spec.id = uniqueId(spec.id);
    edit(spec, false);
  };
  const keep = $('bd-library'), own = b.parts.find((s) => s.id === b.spec?.id);
  const chosen = own ? own.library : b.libraries.find((l) => l.default)?.id || '';
  keep.hidden = !b.libraries.length;
  keep.innerHTML = `<option value="">in my own folder</option>${b.libraries.map((l) => `<option value="${esc(l.id)}" ${l.id === chosen ? 'selected' : ''}>in ${esc(l.name)}</option>`).join('')}`;
}

/** A starting spec from a schematic node: its ports, its numeric options as parameters, each output 0 (or the input). */
function fromNode(node) {
  const ports = node.ports || [], strip = (name) => String(name).split('.').pop().replace(/[^A-Za-z0-9_]/g, '_').replace(/^(\d)/, 'p$1');
  const seen = new Set(), pin = (p) => { let n = strip(p.name) || 'x', k = 2; while (seen.has(n)) n = `${strip(p.name)}_${k++}`; seen.add(n); return { name: n, unit: p.unit || '' }; };
  const inputs = ports.filter((p) => p.direction !== 'out' && !String(p.name).includes(':')).map(pin);
  const outputs = ports.filter((p) => p.direction === 'out' && !String(p.name).includes(':')).map(pin);
  const settings = { ...(node.spec?.options || {}), ...(node.settings || {}) };
  const parameters = Object.entries(settings).filter(([k, v]) => typeof v === 'number' && /^[A-Za-z_]\w*$/.test(k) && !seen.has(k)).map(([name, value]) => ({ name, value, unit: '' }));
  const equations = Object.fromEntries(outputs.map((o) => [o.name, inputs.length === 1 && outputs.length === 1 ? inputs[0].name : '0']));
  const domain = b.domains.includes(node.domain) ? node.domain : b.domains.includes(node.spec?.domain) ? node.spec.domain : b.domains[0];
  const base = String(node.id).toLowerCase().replace(/[^a-z0-9_]+/g, '_').replace(/^_+|_+$/g, '') || 'part';
  return { id: uniqueId(/^\d/.test(base) ? 'p_' + base : base), name: node.label || node.id, category: 'My parts', domain, icon: node.icon || 'chip',
    description: `From the schematic part ${node.id}${node.part ? ` (${node.part})` : ''}`,
    inputs: inputs.length ? inputs : [{ name: 'u', unit: '' }], outputs: outputs.length ? outputs : [{ name: 'y', unit: '' }],
    parameters, states: [], equations: outputs.length ? equations : { y: inputs[0]?.name || 'u' } };
}

function uniqueId(base) {
  const taken = new Set(b.parts.map((p) => p.id));
  let id = base, n = 2;
  while (taken.has(id)) id = `${base}_${n++}`;
  return id;
}

function edit(spec, dirty = true) {
  b.spec = spec;
  b.result = null;
  b.dirty = dirty;
  b.loadedId = !dirty && b.parts.some((p) => p.id === spec.id) ? spec.id : '';
  for (const key of ['id', 'name', 'category', 'domain', 'icon', 'description']) $(`bd-${key}`).value = spec[key] ?? '';
  showFirmwareHint();
  renderTables();
  renderPreview();
  drawResult();
  renderList();
  status(dirty ? 'edited' : 'loaded', '');
}

function status(text, kind) {
  const el = $('bd-status');
  el.textContent = text;
  el.className = `pill ${kind}`;
}

// a table of rows: [{key, placeholder, width, mono, number}] columns
function table(id, rows, columns, onChange, addLabel, make) {
  const host = $(id);
  host.innerHTML = `<table class="bd-table"><thead><tr>${columns.map((c) => `<th style="width:${c.width || 'auto'}">${c.label}</th>`).join('')}<th style="width:22px"></th></tr></thead>
    <tbody>${rows.map((row, i) => `<tr>${columns.map((c) => `<td><input data-row="${i}" data-key="${c.key}" ${c.number ? 'type="number" step="any"' : ''}
      class="${c.mono ? 'mono' : ''}" value="${esc(row[c.key])}" placeholder="${esc(c.placeholder || '')}" spellcheck="false"></td>`).join('')}
      <td><button class="bd-x" data-del="${i}" title="Remove">×</button></td></tr>`).join('')}</tbody></table>
    <button class="bd-add">＋ ${addLabel}</button>`;
  host.querySelectorAll('input').forEach((input) => input.oninput = () => {
    const row = rows[Number(input.dataset.row)];
    const old = row[input.dataset.key];
    row[input.dataset.key] = input.type === 'number' ? (input.value === '' ? '' : Number(input.value)) : input.value;
    onChange(row, input.dataset.key, old);
  });
  host.querySelectorAll('[data-del]').forEach((button) => button.onclick = () => {
    const [removed] = rows.splice(Number(button.dataset.del), 1);
    onChange(removed, '__removed__');
    renderTables();
  });
  host.querySelector('.bd-add').onclick = () => {
    rows.push(make());
    onChange(rows[rows.length - 1], '__added__');
    renderTables();
    host.querySelector(`tr:last-child input`)?.focus();
  };
}

function changed() {
  b.dirty = true;
  b.result = null;
  status('edited', '');
  renderPreview();
  renderNames();
}

const texts = new WeakMap();                                        // an output -> its equation, whatever it is called
function renderTables() {
  const s = b.spec;
  const pinCols = [{ key: 'name', label: 'Name', placeholder: 'name', mono: true }, { key: 'unit', label: 'Unit', placeholder: 'V, A, rad/s', width: '90px' }];
  table('bd-inputs', s.inputs, pinCols, (row, key, old) => { changed(); renderTest(key === 'name' ? [old, row.name] : []); }, 'input', () => ({ name: `in${s.inputs.length + 1}`, unit: '' }));
  for (const o of s.outputs) if (!texts.has(o)) texts.set(o, s.equations[o.name] ?? '');
  table('bd-outputs', s.outputs, pinCols, (row, key) => {
    if (key === '__removed__') texts.delete(row);
    if (key === 'name' || key === '__removed__') s.equations = Object.fromEntries(s.outputs.map((o) => [o.name, texts.get(o) ?? '']));      // while one types, two outputs can be called the same
    changed();
    renderEquations();
  }, 'output', () => ({ name: `out${s.outputs.length + 1}`, unit: '' }));
  table('bd-params', s.parameters, [{ key: 'name', label: 'Name', mono: true }, { key: 'value', label: 'Value', number: true, width: '90px' },
    { key: 'unit', label: 'Unit', width: '64px' }], changed, 'parameter', () => ({ name: `p${s.parameters.length + 1}`, value: 1, unit: '' }));
  table('bd-states', s.states, [{ key: 'name', label: 'State', mono: true, width: '90px' }, { key: 'initial', label: 'Initial', number: true, width: '80px' },
    { key: 'derivative', label: 'd/dt =', mono: true, placeholder: '(u - x) / tau' }], changed, 'state', () => ({ name: `x${s.states.length + 1}`, initial: 0, derivative: '0' }));
  renderEquations();
  renderTest();
}

function renderEquations() {
  const s = b.spec;
  $('bd-equations').innerHTML = s.outputs.map((pin, k) => `<label class="bd-eq"><code>${esc(pin.name)} =</code>
    <input class="mono" data-out="${k}" value="${esc(texts.get(pin) ?? s.equations[pin.name] ?? '')}" spellcheck="false" placeholder="expression"></label>`).join('')
    || '<div class="bd-empty">Add an output pin.</div>';
  $('bd-equations').querySelectorAll('input').forEach((input) => input.oninput = () => { const pin = s.outputs[Number(input.dataset.out)]; texts.set(pin, input.value); s.equations[pin.name] = input.value; changed(); });
  renderNames();
}

/** What an equation can use, as it is called now. */
function renderNames() {
  const s = b.spec;
  $('bd-names').innerHTML = ['t', ...s.inputs.map((p) => p.name), ...s.parameters.map((p) => p.name), ...s.states.map((p) => p.name)]
    .filter(Boolean).map((n) => `<code>${esc(n)}</code>`).join(' ');
}

function renderTest([from, to] = []) {
  const s = b.spec;
  const previous = Object.fromEntries([...document.querySelectorAll('#bd-test-inputs input')].map((i) => [i.dataset.in, i.value]));
  if (from in previous && !(to in previous)) previous[to] = previous[from];
  $('bd-test-inputs').innerHTML = s.inputs.map((pin) => `<label>${esc(pin.name)}${pin.unit ? ` [${esc(pin.unit)}]` : ''}
    <input type="number" step="any" data-in="${esc(pin.name)}" value="${esc(previous[pin.name] ?? 1)}"></label>`).join('') || '<span class="bd-empty">No inputs: the part runs on its own.</span>';
}

// the part as the schematic will draw it
function renderPreview() {
  const s = b.spec;
  const rows = Math.max(s.inputs.length, s.outputs.length, 1);
  const w = 190, head = 30, pitch = 20, h = head + rows * pitch + 10;
  const color = DOMAIN_COLORS[s.domain] || '#777';
  const pins = (list, left) => list.map((p, i) => {
    const y = head + 14 + i * pitch, x = left ? 20 : 20 + w;
    return `<line x1="${left ? 4 : x}" y1="${y}" x2="${left ? 20 : x + 16}" y2="${y}" stroke="#1d2b3a" stroke-width="1.4"/>
      <circle cx="${left ? 4 : x + 16}" cy="${y}" r="3.5" fill="#fff" stroke="#1d2b3a" stroke-width="1.2"/>
      <text x="${left ? 26 : x - 6}" y="${y + 3.5}" font-size="10.5" text-anchor="${left ? 'start' : 'end'}" fill="#1d2b3a">${esc(p.name)}${p.unit ? `<tspan fill="#7a8794"> ${esc(p.unit)}</tspan>` : ''}</text>`;
  }).join('');
  $('bd-preview').innerHTML = `<svg viewBox="-4 -4 ${w + 48} ${h + 8}" width="100%" height="${Math.min(260, h + 30)}">
    <rect x="20" y="0" width="${w}" height="${h}" fill="#fffef8" stroke="#1d2b3a" stroke-width="1.4"/>
    <rect x="20" y="0" width="${w}" height="${head - 6}" fill="${color}"/>
    <text x="28" y="16" font-size="12" font-weight="600" fill="#fff">${esc(s.name)}</text>
    ${pins(s.inputs, true)}${pins(s.outputs, false)}</svg>`;
  $('bd-summary').textContent = `${s.inputs.length} inputs · ${s.outputs.length} outputs · ${s.parameters.length} parameters · ${s.states.length} states`;
}

function readIdentity() {
  for (const key of ['id', 'name', 'category', 'domain', 'icon', 'description']) b.spec[key] = $(`bd-${key}`).value.trim();
  showFirmwareHint();
}

// "firmware" is only the part's domain: point to where firmware files are run
function showFirmwareHint() {
  $('bd-firmware-hint').classList.toggle('hidden', $('bd-domain').value !== 'firmware');
}

async function runTest() {
  readIdentity();
  const inputs = Object.fromEntries([...document.querySelectorAll('#bd-test-inputs input')].map((i) => [i.dataset.in, Number(i.value) || 0]));
  status('testing…', '');
  try {
    b.result = await api('builder/test', { spec: b.spec, inputs, duration: Number($('bd-duration').value) || 1 });
    status('test ok', 'ok');
    $('bd-error').textContent = '';
  } catch (error) {
    b.result = null;
    status('error', 'err');
    $('bd-error').textContent = error.message.replace(/^\w+Error: /, '');
  }
  drawResult();
}

function drawResult() {
  const canvas = $('bd-plot');
  const rect = canvas.getBoundingClientRect();
  const ratio = window.devicePixelRatio || 1;
  canvas.width = Math.max(1, rect.width * ratio);
  canvas.height = Math.max(1, rect.height * ratio);
  const ctx = canvas.getContext('2d');
  ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
  const W = rect.width, H = rect.height, L = 46, R = 8, T = 8, B = 20;
  ctx.fillStyle = '#0d0f12'; ctx.fillRect(0, 0, W, H);
  ctx.strokeStyle = '#262b31'; ctx.lineWidth = 1;
  for (let i = 0; i <= 4; i++) { const y = T + i * (H - T - B) / 4; ctx.beginPath(); ctx.moveTo(L, y); ctx.lineTo(W - R, y); ctx.stroke(); }
  for (let i = 0; i <= 5; i++) { const x = L + i * (W - L - R) / 5; ctx.beginPath(); ctx.moveTo(x, T); ctx.lineTo(x, H - B); ctx.stroke(); }
  $('bd-legend').innerHTML = '';
  const r = b.result;
  if (!r) {
    ctx.fillStyle = '#6b737d'; ctx.font = '11px system-ui'; ctx.fillText('Run Test to see the outputs over time (inputs held constant).', L + 6, T + 18);
    return;
  }
  const names = Object.keys(r.outputs);
  // each output on its own scale (normalized), labelled with its own min/max in the legend
  const t1 = r.time[r.time.length - 1] || 1;
  names.forEach((name, k) => {
    const ys = r.outputs[name];
    let lo = Math.min(...ys), hi = Math.max(...ys);
    if (hi - lo < 1e-12) { lo -= 1; hi += 1; }
    ctx.strokeStyle = TRACE[k % TRACE.length]; ctx.lineWidth = 1.5; ctx.beginPath();
    ys.forEach((v, i) => {
      const x = L + r.time[i] / t1 * (W - L - R), y = T + (1 - (v - lo) / (hi - lo)) * (H - T - B);
      i ? ctx.lineTo(x, y) : ctx.moveTo(x, y);
    });
    ctx.stroke();
    const last = ys[ys.length - 1];
    $('bd-legend').insertAdjacentHTML('beforeend', `<span style="--c:${TRACE[k % TRACE.length]}"><i></i>${esc(name)} <b>${fmt(last)}</b>${r.units[name] ? ` ${esc(r.units[name])}` : ''}
      <small>[${fmt(Math.min(...ys))} … ${fmt(Math.max(...ys))}]</small></span>`);
  });
  ctx.fillStyle = '#6b737d'; ctx.font = '10px ui-monospace, monospace';
  ctx.fillText('0 s', L, H - 6); ctx.textAlign = 'right'; ctx.fillText(`${fmt(t1)} s`, W - R, H - 6); ctx.textAlign = 'left';
  ctx.fillText('norm.', 4, T + 8);
}

const fmt = (v) => (Math.abs(v) >= 1e4 || (Math.abs(v) < 1e-3 && v !== 0) ? v.toExponential(3) : Number(v.toPrecision(5)).toString());

async function save() {
  readIdentity();
  const id = b.spec.id.toLowerCase();
  if (id !== b.loadedId && b.parts.some((p) => p.id === id) && !await askSure(`Replace the saved part ${id}?`)) return;
  try {
    const result = await api('builder/save', { spec: b.spec, library: $('bd-library').value });
    b.spec = clone(result.spec);
    b.loadedId = b.spec.id;
    b.dirty = false;
    lab.parts = result.parts;
    document.dispatchEvent(new Event('parts-changed'));
    const data = await api('builder');
    b.parts = data.parts;
    renderList();
    status('saved', 'ok');
    $('bd-error').textContent = '';
    toast(`${result.spec.name} saved: it is in the Design workspace under ${result.spec.category || 'My parts'}`);
    return true;
  } catch (error) {
    status('error', 'err');
    $('bd-error').textContent = error.message.replace(/^\w+Error: /, '');
  }
}

async function toSchematic() {
  if (!lab.graph) return toast('Open or create a project first', true);
  const known = !b.dirty && b.parts.some((p) => p.id === b.spec.id);
  if (!known && !await save()) return;
  try {
    const { addPart } = await import('./ops.js');
    const nodes = lab.graph.nodes || [];
    const node = await addPart(`user_${b.spec.id}`, nodes.length ? Math.min(...nodes.map((n) => n.x)) + 80 : 320, nodes.length ? Math.max(...nodes.map((n) => n.y)) + 160 : 80);
    document.dispatchEvent(new CustomEvent('catalog:added', { detail: node.id }));
  } catch (error) { toast(error.message, true); }
}

async function remove() {
  readIdentity();
  if (!b.parts.some((p) => p.id === b.spec.id)) return toast('This part is not saved', true);
  if (!await askSure(`Delete the part ${b.spec.id} (its .json and .py)?`)) return;
  try {
    const result = await api('builder/delete', { id: b.spec.id, library: b.parts.find((p) => p.id === b.spec.id).library });
    lab.parts = result.parts;
    document.dispatchEvent(new Event('parts-changed'));
    b.parts = (await api('builder')).parts;
    edit(begin(), false);
    toast('Part deleted');
  } catch (error) { toast(error.message, true); }
}

function exportSpec() {
  readIdentity();
  const link = document.createElement('a');
  link.href = URL.createObjectURL(new Blob([JSON.stringify(b.spec, null, 2)], { type: 'application/json' }));
  link.download = `${b.spec.id}.json`;
  link.click();
  URL.revokeObjectURL(link.href);
}

function importSpec(file) {
  const reader = new FileReader();
  reader.onload = () => {
    try { edit(JSON.parse(reader.result)); toast('Part spec imported: test and save it'); }
    catch (error) { toast(`Not a part spec: ${error.message}`, true); }
  };
  reader.readAsText(file);
}

/** On the screen: in the window over the schematic or in the Builder tab. */
const shown = () => Boolean($('part-editor')?.offsetParent);
async function leave(then) {
  if (b.dirty && !await askSure('Discard the unsaved changes of this part?')) return;
  if (b.dirty) { const saved = b.parts.find((p) => p.id === b.spec.id); edit(saved ? clone(saved) : begin(), false); }
  then();
}
export const session = { element: 'part-editor', editing: () => Boolean(b.spec), dirty: () => b.dirty, tested: () => Boolean(b.result), leave };
function reveal() {
  $('part-editor').classList.remove('hidden');
  document.dispatchEvent(new CustomEvent('part-studio', { detail: 'part' }));
  requestAnimationFrame(drawResult);
}
export async function openPart() {
  reveal();
  try { if (!b.loaded) await load(); } catch (error) { toast(`Builder: ${error.message}`, true); }
  requestAnimationFrame(drawResult);
}

function init() {
  $('bd-new').onclick = async () => { if (!b.dirty || await askSure('Discard the unsaved changes?')) edit({ ...blank(), id: uniqueId('new_part') }); };
  $('bd-duplicate').onclick = () => { readIdentity(); const s = clone(b.spec); s.id = uniqueId(`${s.id}_copy`); s.name += ' (copy)'; edit(s); };
  $('bd-delete').onclick = remove;
  $('bd-test').onclick = runTest;
  $('bd-save').onclick = save;
  $('bd-schematic').onclick = toSchematic;
  $('bd-import-button').onclick = () => $('bd-import').click();
  $('bd-export').onclick = exportSpec;
  $('bd-import').onchange = (e) => { if (e.target.files[0]) importSpec(e.target.files[0]); e.target.value = ''; };
  for (const key of ['id', 'name', 'category', 'domain', 'icon', 'description']) $(`bd-${key}`).oninput = () => { readIdentity(); changed(); renderList(); };
  // a part from the schematic (inspector "Component builder…"): a part saved here opens as itself; any other becomes a
  // new part with its pins, numeric options as parameters and outputs to shape
  document.addEventListener('builder:node', async (e) => {
    const node = e.detail;
    reveal();
    try {
      if (!b.loaded) await load();
      if (b.dirty && !await askSure('Discard the unsaved changes of this part?')) return;
      const own = String(node.part || '').startsWith('user_') && b.parts.find((s) => `user_${s.id}` === node.part);
      if (own) { edit(clone(own), false); renderList(); toast(`${own.name}: edit, test and save`); return; }
      edit(fromNode(node));
      renderList();
      toast(`${node.label || node.id}: a new part from its pins. Write its equations, test and save`);
    } catch (error) { toast(error.message, true); }
  });
  document.addEventListener('builder:catalog', async (e) => {
    reveal();
    try {
      if (!b.loaded) await load();
      if (b.dirty && !await askSure('Discard the unsaved changes of this part?')) return;
      const spec = await api('builder/catalog', { component: e.detail });
      const pins = spec.bus_pins || [];
      delete spec.bus_pins;
      spec.id = uniqueId(spec.id);
      edit(spec);
      if (pins.length) toast(`${e.detail.model} on ${String(e.detail.bus).toUpperCase()} (${pins.join(', ')}): shape its behaviour, test and save`);
    } catch (error) { toast(error.message, true); }
  });
  window.addEventListener('resize', () => { if (shown()) drawResult(); });
  document.addEventListener('keydown', (e) => {
    if (!shown()) return;
    if ((e.ctrlKey || e.metaKey) && e.key === 's') { e.preventDefault(); e.stopPropagation(); save(); }
    if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') { e.preventDefault(); runTest(); }
  }, true);
}

init();
