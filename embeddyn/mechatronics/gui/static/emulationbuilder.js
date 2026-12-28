// embeddyn Lab: the emulation assigner ("+ Emulation…"). A Renode platform (a chip or board Renode knows, a .repl or a
// .resc of one's own), the firmware that runs on it, and which of its pins, analog inputs, variables and consoles are
// the component's signals. Saved as <id>.emulation.yaml (boardkit/emulations.py); the schematic then has it among the
// Controllers as emulation_<id>: Renode launched with it, one pin a signal.
import { entries, entry, lookNamed, viewSwitch } from './partviews.js';
import { api, state as lab, toast, emit, markDirty } from './store.js';
import { libraryChoice, unusedId } from './libraries.js';
import { askSure, pickPath } from './browse.js';

const $ = (id) => document.getElementById(id);
const put = (el, ...kids) => el.replaceChildren(...kids.filter((k) => k !== null && k !== undefined && k !== false));   // null: nothing
const SEVERITY = { error: 0, warning: 1, info: 2 };
const KIND_TITLES = { gpio: 'GPIO ports', adc: 'Analog inputs (ADC)', uart: 'Consoles (UART)', pwm: 'PWM', i2c: 'I²C', spi: 'SPI', can: 'CAN', '': 'Other' };
const m = { info: null, doc: null, folder: '', loadedId: '', library: null, dirty: false, timer: 0, order: 0, preview: null, platforms: null, filter: '' };

// starting points
const STARTS = [
  { label: 'STM32L476 (Renode chip)', doc: { name: 'My controller', platform: 'cpus/st/stm32l476', signals: [{ name: 'led', what: 'digital_out', pin: 'PA5' }, { name: 'button', what: 'digital_in', pin: 'PC13', invert: true }], uarts: [{ name: 'console', peripheral: 'usart2' }] } },
  { label: 'STM32F4 Discovery (Renode board)', doc: { name: 'F4 controller', platform: 'boards/st/stm32f4_discovery', signals: [{ name: 'led', what: 'digital_out', pin: 'PD12' }], uarts: [{ name: 'console', peripheral: 'usart2' }] } },
  { label: 'Nordic nRF52840', doc: { name: 'nRF52 node', platform: 'cpus/nordic/nrf52840', signals: [{ name: 'led', what: 'digital_out', pin: 'P0.13' }], uarts: [{ name: 'console', peripheral: 'uart0' }] } },
  { label: 'Empty: choose everything', doc: { name: 'My emulation', platform: '', signals: [], uarts: [] } },
];

function h(tag, attrs = {}, ...children) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v === undefined || v === null || v === false) continue;
    if (k.startsWith('on')) e.addEventListener(k.slice(2), v);
    else if (k === 'class') e.className = v;
    else if (k in e && k !== 'list') e[k] = v;
    else e.setAttribute(k, v);
  }
  e.append(...children.filter((c) => c !== null && c !== undefined && c !== false));
  return e;
}
const field = (label, input, hint) => h('label', { class: 'be-field', title: hint || null }, h('span', {}, label), input);
const slug = (text) => { const s = String(text).toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_+|_+$/g, ''); return /^[a-z]/.test(s) ? s : `emu_${s}`.replace(/_$/, ''); };
const whatOf = (id) => (m.info?.whats || []).find((w) => w.id === id) || {};
const hex = (n) => `0x${Number(n).toString(16).toUpperCase().padStart(8, '0')}`;

// -- the window ------------------------------------------------------------------------------------------------------
function build() {
  if ($('emulation-editor')) return;
  const root = h('div', { id: 'emulation-editor', class: 'modal hidden', role: 'dialog', 'aria-label': 'Emulation assigner' },
    h('div', { class: 'be-box' },
      h('div', { class: 'modal-head' }, h('b', { id: 'ee-title' }, 'Emulation assigner'),
        h('span', { class: 'be-actions' },
          h('button', { id: 'ee-start', onclick: () => leave(start) }, 'All emulations'),
          h('button', { id: 'ee-text', title: 'The emulation as its .emulation.yaml, and the Renode script made from it', onclick: showText }, 'As text'),
          h('button', { id: 'ee-try', title: 'Load the platform and the firmware in Renode, run half a second and read the variables (Renode only, no Lab)', onclick: tryIt }, 'Try in Renode'),
          h('button', { id: 'ee-save', onclick: save }, 'Save'),
          h('button', { id: 'ee-schematic', class: 'primary', title: 'Save it and drop it on the schematic: Renode runs the firmware, its signals are the part\'s pins', onclick: toSchematic }, 'Add to the schematic'),
          h('button', { class: 'be-x', title: 'Close', onclick: () => leave(close) }, '✕'))),
      h('div', { id: 'ee-body' })));
  (document.getElementById('ps-stage') || document.body).append(root);      // the stage of Add component (partstudio.js)
  root.addEventListener('keydown', (e) => {
    e.stopPropagation();
    if (e.key === 'Escape' && !e.target.matches('input, select, textarea')) leave(close);
  });
}

async function leave(then) {
  if (m.dirty && !await askSure('Discard the changes to this emulation?')) return;
  m.dirty = false;
  then();
}

/** What the window around it asks (partstudio.js): is something begun, is it not saved, and may it be left. */
export const session = { element: 'emulation-editor', editing: () => Boolean(m.doc), dirty: () => Boolean(m.doc && m.dirty), leave, restart: () => leave(start) };
const reveal = () => document.dispatchEvent(new CustomEvent('part-studio', { detail: 'emulation' }));

function close() { $('emulation-editor').classList.add('hidden'); }

export async function openEmulationEditor(id = '') {
  build();
  if (session.dirty() && !await askSure('Discard the changes to this emulation?')) {      // begun earlier and kept
    $('emulation-editor').classList.remove('hidden');
    return reveal();
  }
  m.dirty = false;
  $('emulation-editor').classList.remove('hidden');
  reveal();
  $('emulation-editor').tabIndex = -1;
  $('emulation-editor').focus();
  $('ee-body').replaceChildren(h('div', { class: 'be-wait' }, 'Reading the emulations…'));
  try { m.info = await api('emulations'); } catch (error) { $('ee-body').replaceChildren(h('div', { class: 'be-wait' }, error.message)); return; }
  if (!m.platforms) api('emulation-platforms').then((r) => { m.platforms = r.platforms; fillPlatforms(); }).catch(() => {});
  if (id) await openSaved(id); else start();
}

function fillPlatforms() {
  const list = $('ee-platforms');
  if (!list || !m.platforms) return;
  list.replaceChildren(...m.platforms.map((p) => h('option', { value: p.platform }, `${p.kind} · ${p.vendor} · ${p.name}`)));
}

// -- the list and a new one ------------------------------------------------------------------------------------------
function start() {
  m.doc = null; m.loadedId = '';
  for (const id of ['ee-start', 'ee-text', 'ee-try', 'ee-save', 'ee-schematic']) $(id).hidden = true;
  $('ee-title').textContent = 'Emulations';
  const name = h('input', { id: 'ee-new-name', placeholder: 'e.g. Motor controller' });
  const card = (title, text, ...rest) => h('section', { class: 'be-card' }, h('h3', {}, title), h('p', {}, text), ...rest);
  const wide = (title, text, ...rest) => h('section', { class: 'be-card be-wide' }, h('h3', {}, title), h('p', {}, text), ...rest);
  const rows = m.info.emulations.map((row) => entry({ look: lookNamed('mcu'), name: row.name || row.id, text: row.error || [row.platform, `${row.signals ?? 0} signals`].filter(Boolean).join(' · '), facts: [row.library || '', row.mine ? 'yours' : 'comes with it'],
    attrs: { onclick: () => openSaved(row.id), title: row.mine ? row.file : 'Comes with embeddyn or the project: open it and save a copy' }, actions: [row.mine ? h('button', { title: 'Delete this emulation', onclick: async () => {
      if (!await askSure(`Delete the emulation "${row.name}"?\n${row.file}\nProjects that use it will no longer find it.`)) return;
      try { m.info = { ...m.info, ...(await api('emulationmod/delete', { id: row.id })) }; partsChanged(); start(); } catch (error) { toast(error.message, true); }
    } }, 'Delete') : null].filter(Boolean) }));
  $('ee-body').replaceChildren(h('div', { class: 'be-start' }, h('div', { class: 'pv-bar be-wide' }, viewSwitch()),
    wide('A new emulation', 'Choose what Renode emulates, the firmware it runs, and assign its pins, analog inputs, variables and consoles to signals: those become the component\'s pins on the schematic.',
      field('Name', name),
      entries(STARTS.map((s) => entry({ look: lookNamed(s.doc.platform.startsWith('boards') ? 'board' : s.doc.platform ? 'mcu' : 'chip'), name: s.label, text: s.doc.platform || 'Nothing is chosen yet', attrs: { onclick: () => fresh(s.doc, name.value.trim()) } })))),
    card('How it is used', `On the schematic it is a part of the Controllers: Renode runs the firmware on the platform, in step with the rest of the project. An output signal (a pin level, a PWM duty, a pulse width, a variable) goes out of a pin of the part; an input (a button, an ADC channel, a variable written) comes in. Your own are kept in ${m.info.folder}.${m.info.renode ? '' : ' Renode is not found: set its path in Settings → Tools to list its platforms.'}`),
    h('section', { class: 'be-card be-wide' }, h('h3', {}, `Emulations (${m.info.emulations.length})`), rows.length ? entries(rows) : h('p', {}, 'None yet.'))));
}

function fresh(base, name) {
  const doc = structuredClone(base);
  doc.name = name || doc.name;
  doc.id = unusedId(slug(doc.name), m.info.emulations);
  m.doc = { machine: 'mcu', firmware: '', quantum: 1e-5, monitor: [], text: '', ...doc };
  m.folder = ''; m.loadedId = ''; m.library = null;
  edit(true);
}

async function openSaved(id) {
  try {
    const found = await api(`emulation?id=${encodeURIComponent(id)}`);
    m.doc = found.doc;
    m.folder = found.folder;
    m.loadedId = found.mine ? id : '';
    if (!found.mine) { m.doc.id = `${id}_copy`; m.doc.name = `${m.doc.name} (copy)`; toast('This one comes with embeddyn: you edit a copy of your own'); }
    edit(!found.mine, found);
  } catch (error) { toast(error.message, true); }
}

// -- editing ----------------------------------------------------------------------------------------------------------
function changed(again = true) {
  m.dirty = true;
  clearTimeout(m.timer);
  m.timer = setTimeout(refresh, again ? 300 : 0);
}

function edit(dirty, ready = null) {
  for (const id of ['ee-start', 'ee-text', 'ee-try', 'ee-save', 'ee-schematic']) $(id).hidden = false;
  m.dirty = dirty;
  $('ee-title').textContent = `Emulation: ${m.doc.name || m.doc.id}`;
  $('ee-body').replaceChildren(h('div', { class: 'be-edit ee-edit' },
    h('div', { class: 'be-side', id: 'ee-left' }),
    h('div', { class: 'be-main ee-main' }, h('div', { id: 'ee-signals' }), h('div', { id: 'ee-result' })),
    h('div', { class: 'be-side', id: 'ee-right' })));
  renderLeft();
  renderSignals();
  if (ready) show(ready); else refresh();
}

function text(get, set, attrs = {}) {
  return h('input', { value: get() ?? '', spellcheck: 'false', ...attrs, oninput: (e) => { set(e.target.value); changed(); } });
}

function renderLeft() {
  const d = m.doc;
  const browse = (title, mode, ext, set, start) => h('button', { onclick: async () => {
    const chosen = await pickPath({ mode, ext, title, start: start() || m.folder || lab.graph?.root || '' });
    if (chosen) { set(chosen); renderLeft(); changed(false); }
  } }, 'Browse…');
  const firmwareDir = () => (d.firmware || '').replace(/[\\/][^\\/]*$/, '');
  put($('ee-left'), 
    h('h3', {}, 'Emulation'),
    field('Name', text(() => d.name, (v) => { const before = unusedId(slug(d.name), m.info.emulations); d.name = v; if (!m.loadedId && (d.id === before || !d.id)) { d.id = unusedId(slug(v), m.info.emulations); $('ee-id').value = d.id; } $('ee-title').textContent = `Emulation: ${v}`; })),
    field('Id', text(() => d.id, (v) => { d.id = v.trim(); }, { id: 'ee-id', disabled: Boolean(m.loadedId) }), 'Its file is <id>.emulation.yaml; the schematic part emulation_<id>'),
    libraryChoice(m.info.libraries, m.library, (v) => { m.library = v; changed(false); }, field),
    h('h3', {}, 'What Renode runs'),
    field('Platform', h('span', { class: 'be-row' },
      text(() => d.platform, (v) => { d.platform = v.trim(); }, { list: 'ee-platforms', placeholder: 'cpus/st/stm32l476, boards/…, or a .repl / .resc', class: 'grow' }),
      browse('Your own platform (.repl) or script (.resc)', 'file', '.repl,.resc', (v) => { d.platform = v; }, () => d.platform.startsWith('/') ? d.platform.replace(/[\\/][^\\/]*$/, '') : '')),
    'A chip or board of Renode\'s tree (type to search), or a .repl / .resc file of your own'),
    h('datalist', { id: 'ee-platforms' }),
    field('Machine', text(() => d.machine, (v) => { d.machine = v.trim() || 'mcu'; }), 'The machine\'s name in Renode; a .resc of your own says it'),
    field('Firmware', h('span', { class: 'be-row' },
      text(() => d.firmware, (v) => { d.firmware = v.trim(); }, { placeholder: '.elf, .out, .hex or .bin', class: 'grow' }),
      browse('Firmware (.elf, .out, .axf, .hex, .bin)', 'file', '.elf,.out,.axf,.hex,.bin,.ihex', (v) => { d.firmware = v; }, firmwareDir)),
    'An ELF file (.elf, .out, .axf) also lists its variables, to assign'),
    /\.bin$/i.test(d.firmware || '') ? field('Load address', text(() => (d.load_address == null ? '' : hex(d.load_address)), (v) => { d.load_address = v.trim() || null; }, { placeholder: '0x08000000' })) : null,
    field('Quantum (s)', h('input', { type: 'number', step: 'any', value: d.quantum ?? 1e-5, oninput: (e) => { if (Number(e.target.value) > 0) { d.quantum = Number(e.target.value); changed(); } } }),
      'How finely Renode and the Lab meet: smaller is more exact and slower'),
    field('Monitor lines', h('textarea', { rows: 3, spellcheck: 'false', value: (d.monitor || []).join('\n'), placeholder: 'sysbus.cpu PerformanceInMips 80',
      oninput: (e) => { d.monitor = e.target.value.split('\n').filter((x) => x.trim()); changed(); } }), 'Renode monitor commands, run after the platform is loaded'),
    field('Notes', h('textarea', { rows: 2, value: d.text || '', oninput: (e) => { d.text = e.target.value; changed(); } })));
  fillPlatforms();
}

// the table of signals: one row a pin of the part
function renderSignals() {
  const d = m.doc;
  const pins = Object.fromEntries((m.preview?.pins || []).map((p) => [p.signal.split('.').pop(), p]));
  const findings = (name) => (m.preview?.findings || []).filter((f) => f.part === name && f.level !== 'info');
  const row = (s, k) => {
    const what = whatOf(s.what);
    const where = what.where;
    const resolved = pins[s.name];
    const located = where === 'address'
      ? h('span', { class: 'be-row' },
        text(() => s.symbol || '', (v) => { s.symbol = v.trim(); if (s.symbol) delete s.address; }, { list: 'ee-symbols', placeholder: 'variable (tm+16)', class: 'ee-sym' }),
        text(() => (s.address == null ? '' : hex(s.address)), (v) => { s.address = v.trim() || undefined; if (s.address) delete s.symbol; }, { placeholder: 'or 0x2000…', class: 'ee-addr' }),
        h('select', { onchange: (e) => { s.format = e.target.value; changed(false); } }, ...m.info.formats.map((f) => h('option', { value: f, selected: (s.format || 'uint32') === f }, f))))
      : text(() => s.pin || '', (v) => { s.pin = v.trim(); }, { placeholder: where === 'pins' ? (s.what === 'hall_in' ? 'U, V, W: PB6, PB7, PB8' : 'A, B (, Z): PA0, PA1') : where === 'analog' ? 'PA1, or adc1 5' : 'PA5, P0.13, gpioPortA 5', class: 'ee-pin' });
    const extra = [];
    if (s.what === 'pulse_width') extra.push(h('label', { title: 'Seconds without a pulse that count as none' }, 'timeout ', h('input', { type: 'number', step: 'any', class: 'ee-small', value: s.timeout ?? '', oninput: (e) => { s.timeout = e.target.value === '' ? undefined : Number(e.target.value); changed(); } })));
    if (['digital_out', 'digital_in', 'pwm_duty'].includes(s.what)) extra.push(h('label', { title: 'Active low: 1 when the pin is low' }, h('input', { type: 'checkbox', checked: Boolean(s.invert), onchange: (e) => { s.invert = e.target.checked || undefined; changed(false); } }), ' inverted'));
    if (s.what === 'encoder_in') extra.push(h('label', { title: 'Counts from one index pulse (Z) to the next: lines × 4 for a quadrature encoder. Only with a third pin' }, 'index every ', h('input', { type: 'number', step: '1', class: 'ee-small', value: s.index_every ?? '', oninput: (e) => { s.index_every = e.target.value === '' ? undefined : Number(e.target.value); changed(); } })));
    if (where === 'pins') extra.push(h('label', { title: 'The signal is the count (an encoder part\'s count): its change since the last step becomes that many pin changes, spread through the step so the firmware sees each edge' }, h('small', {}, 'signal = count')));
    if (where === 'address' || where === 'analog') extra.push(h('label', { title: where === 'analog' ? 'The signal times this is the voltage on the pin' : 'The value times this is the signal' }, 'scale ', h('input', { type: 'number', step: 'any', class: 'ee-small', value: s.scale ?? '', placeholder: '1', oninput: (e) => { s.scale = e.target.value === '' ? undefined : Number(e.target.value); changed(); } })));
    if (what.direction === 'input') extra.push(h('label', { title: 'What it has until something is wired to it: a gain, a set-point, a room temperature' }, 'unwired ', h('input', { type: 'number', step: 'any', class: 'ee-small', value: s.initial ?? '', placeholder: '0', oninput: (e) => { s.initial = e.target.value === '' ? undefined : Number(e.target.value); changed(); } })));
    return h('div', { class: `ee-signal ${findings(s.name).some((f) => f.level === 'error') ? 'bad' : ''}` },
      h('span', { class: `ee-dir ${what.direction === 'input' ? 'in' : 'out'}`, title: what.direction === 'input' ? 'into the emulation: a pin on the left of the part' : 'out of the emulation: a pin on the right of the part' }, what.direction === 'input' ? '→' : '←'),
      text(() => s.name, (v) => { s.name = v.trim(); }, { placeholder: 'name', class: 'ee-name' }),
      h('select', { onchange: (e) => { s.what = e.target.value; renderSignals(); changed(false); } }, ...m.info.whats.map((w) => h('option', { value: w.id, selected: w.id === s.what }, w.title))),
      located,
      text(() => s.unit || '', (v) => { s.unit = v.trim() || undefined; }, { placeholder: what.unit || 'unit', class: 'ee-unit' }),
      ...extra,
      h('small', { class: 'ee-resolved' }, resolved ? `${resolved.object}${resolved.pin != null ? ` pin ${resolved.pin}` : ''}${resolved.channel != null ? ` channel ${resolved.channel}` : ''}${resolved.address != null ? ` @ ${hex(resolved.address)}` : ''}` : ''),
      h('button', { title: 'Remove this signal', onclick: () => { d.signals.splice(k, 1); renderSignals(); changed(false); } }, '✕'),
      ...findings(s.name).map((f) => h('div', { class: `be-finding ${f.level} ee-wide` }, f.message)));
  };
  const uarts = (m.preview?.peripherals || []).filter((p) => p.kind === 'uart').map((p) => p.name);
  const uartRow = (u, k) => h('div', { class: 'ee-signal' },
    h('span', { class: 'ee-dir out', title: 'what the firmware prints comes out as events' }, '⇄'),
    text(() => u.name, (v) => { u.name = v.trim(); }, { class: 'ee-name' }),
    h('span', {}, 'console on'),
    uarts.length ? h('select', { onchange: (e) => { u.peripheral = e.target.value; changed(false); } }, ...[...new Set([u.peripheral, ...uarts])].filter(Boolean).map((n) => h('option', { value: n, selected: n === u.peripheral }, n)))
      : text(() => u.peripheral, (v) => { u.peripheral = v.trim(); }, { placeholder: 'usart2' }),
    h('button', { title: 'Remove this console', onclick: () => { d.uarts.splice(k, 1); renderSignals(); changed(false); } }, '✕'),
    ...findings(u.name).map((f) => h('div', { class: `be-finding ${f.level} ee-wide` }, f.message)));
  put($('ee-signals'), 
    h('div', { class: 'be-row ee-head' }, h('h3', {}, `Signals (${d.signals.length + d.uarts.length})`),
      h('button', { onclick: () => { d.signals.push({ name: `signal${d.signals.length + 1}`, what: 'digital_out', pin: '' }); renderSignals(); changed(false); } }, '＋ Signal'),
      h('button', { onclick: () => { d.uarts.push({ name: d.uarts.length ? `console${d.uarts.length + 1}` : 'console', peripheral: uarts[0] || '' }); renderSignals(); changed(false); } }, '＋ Console')),
    h('p', { class: 'note' }, '← comes out of the emulation (a pin on the right of the part), → goes into it. Pins by their name on the chip (PA5, P0.13) or as "gpioPortA 5"; variables by name (an ELF lists them on the right), a field of a struct as name+offset.'),
    h('datalist', { id: 'ee-symbols' }, ...(m.preview?.symbols || []).map((s) => h('option', { value: s.name }, `${hex(s.address)} · ${s.size} B`))),
    ...d.signals.map(row), ...d.uarts.map(uartRow),
    d.signals.length + d.uarts.length ? null : h('p', {}, 'No signals yet: add one, or click a peripheral or a variable on the right.'));
}

function renderRight() {
  const p = m.preview || {};
  const general = (p.findings || []).filter((f) => !f.part || f.part === 'platform' || f.part === 'firmware').sort((x, y) => SEVERITY[x.level] - SEVERITY[y.level]);
  const groups = {};
  for (const item of p.peripherals || []) (groups[item.kind] ||= []).push(item);
  const add = (item) => {
    const d = m.doc;
    const taken = new Set([...d.signals.map((s) => s.name), ...d.uarts.map((u) => u.name)]);
    const unique = (base) => { let n = base, k = 2; while (taken.has(n)) n = `${base}${k++}`; return n; };
    if (item.kind === 'uart') d.uarts.push({ name: unique(d.uarts.length ? item.name : 'console'), peripheral: item.name });
    else if (item.kind === 'adc') d.signals.push({ name: unique('analog'), what: 'analog_in', pin: `${item.name} 0`, unit: 'V' });
    else if (item.kind === 'gpio') d.signals.push({ name: unique('pin'), what: 'digital_out', pin: `${item.name} 0` });
    else return toast('Only GPIO ports, ADCs and UARTs are assigned this way; a register goes in as a variable at its address', true);
    renderSignals(); changed(false);
  };
  const addSymbol = (s) => {
    const taken = new Set(m.doc.signals.map((x) => x.name));
    let name = s.name.replace(/[^A-Za-z0-9_]/g, '_'), k = 2; while (taken.has(name)) name = `${s.name}${k++}`;
    m.doc.signals.push({ name, what: 'variable_out', symbol: s.name, format: { 1: 'uint8', 2: 'uint16' }[s.size] || 'uint32' });
    renderSignals(); changed(false);
  };
  const symbols = (p.symbols || []).filter((s) => !m.filter || s.name.toLowerCase().includes(m.filter.toLowerCase()));
  put($('ee-right'), 
    h('h3', {}, 'Checks'),
    ...general.map((f) => h('p', { class: `be-finding ${f.level}` }, f.message)),
    (() => {                                       // the signals' own findings are on their rows
      const rows = new Set((p.findings || []).filter((f) => f.part && !['platform', 'firmware'].includes(f.part) && f.level === 'error').map((f) => f.part));
      if (rows.size) return h('p', { class: 'be-finding error' }, `${rows.size} signal${rows.size > 1 ? 's need' : ' needs'} a fix: ${[...rows].join(', ')} (red)`);
      return general.length ? null : h('p', { class: 'be-finding ok' }, 'Nothing to change.');
    })(),
    h('h3', {}, `The platform (${(p.peripherals || []).length})`),
    (p.peripherals || []).length ? null : h('p', { class: 'note' }, m.doc.platform ? 'A .resc of your own is not read: write the pins as "gpioPortA 5" and the converters as "adc1 3".' : 'Choose a platform.'),
    ...Object.keys(KIND_TITLES).filter((k) => groups[k]).map((k) => h('details', { open: ['gpio', 'adc', 'uart'].includes(k) },
      h('summary', {}, `${KIND_TITLES[k]} (${groups[k].length})`),
      h('div', { class: 'ee-chips' }, ...groups[k].map((item) => h('button', { class: 'ee-chip', title: `${item.model}${['gpio', 'adc', 'uart'].includes(k) ? ' - click to assign' : ''}`, onclick: () => add(item) }, item.name))))),
    h('h3', {}, `Firmware variables (${(p.symbols || []).length})`),
    (p.symbols || []).length ? h('input', { type: 'search', placeholder: 'filter', value: m.filter, oninput: (e) => { m.filter = e.target.value; renderRight(); $('ee-sym-filter')?.focus(); }, id: 'ee-sym-filter' })
      : h('p', { class: 'note' }, 'An ELF firmware (.elf, .out, .axf) lists its global variables here: click one to assign it.'),
    h('div', { class: 'ee-symbols' }, ...symbols.slice(0, 300).map((s) => h('button', { class: 'ee-sym-row', title: 'Assign it as a signal (read)', onclick: () => addSymbol(s) },
      h('code', {}, s.name), h('small', {}, `${hex(s.address)} · ${s.size} B`)))));
}

async function refresh() {
  const order = ++m.order;
  try {
    const result = await api('emulationmod/preview', { doc: m.doc, folder: m.folder });
    if (order !== m.order) return;
    show(result);
  } catch (error) { toast(error.message, true); }
}

function show(result) {
  m.preview = result;
  const focused = document.activeElement;
  const inSignals = focused && $('ee-signals')?.contains(focused);
  renderRight();
  if (!inSignals) renderSignals();             // typing in a row keeps its field; the rows follow on the next pause
  else clearTimeout(m.again), m.again = setTimeout(() => { if (!$('ee-signals')?.contains(document.activeElement)) renderSignals(); }, 1500);
}

function showText() {
  const p = m.preview || {};
  put($('ee-result'), h('div', { class: 'ee-text' },
    h('div', { class: 'be-row' }, h('b', {}, `${m.doc.id}.emulation.yaml`), h('button', { onclick: () => put($('ee-result'), ) }, 'Hide')),
    h('pre', {}, p.yaml || ''), h('b', {}, 'The Renode script it makes'), h('pre', {}, p.script || '(fix the checks first)')));
}

async function tryIt() {
  const button = $('ee-try');
  button.disabled = true; button.textContent = 'Renode is running…';
  put($('ee-result'), h('p', { class: 'be-wait' }, 'Loading the platform and the firmware in Renode and running half a second…'));
  try {
    const r = await api('emulationmod/trial', { doc: m.doc, folder: m.folder, seconds: 0.5 });
    put($('ee-result'), h('div', { class: 'ee-trial' },
      h('p', { class: `be-finding ${r.ok ? 'ok' : 'error'}` }, r.ok ? `Renode loaded it and ran 0.5 s (${r.seconds} s here).` : r.error),
      Object.keys(r.values || {}).length ? h('table', { class: 'kv' }, ...Object.entries(r.values).map(([k, v]) => h('tr', {}, h('td', {}, k), h('td', {}, h('code', {}, v))))) : null,
      r.console?.length ? h('div', {}, h('b', {}, 'Console'), h('pre', {}, r.console.join('\n'))) : null,
      r.messages?.length ? h('details', {}, h('summary', {}, `Renode said (${r.messages.length})`), h('pre', {}, r.messages.join('\n'))) : null));
  } catch (error) { put($('ee-result'), h('p', { class: 'be-finding error' }, error.message)); }
  finally { button.disabled = false; button.textContent = 'Try in Renode'; }
}

async function save() {
  if (m.doc.id !== m.loadedId && m.info.emulations.some((row) => row.id === m.doc.id) && !await askSure(`Replace the saved emulation ${m.doc.id}?`)) return false;
  try {
    const result = await api('emulationmod/save', { doc: m.doc, folder: m.folder, library: m.loadedId ? null : m.library });
    m.info = { ...m.info, ...result };
    m.loadedId = result.id;
    m.folder = result.folder;
    m.dirty = false;
    $('ee-id')?.setAttribute('disabled', '');
    toast(`Saved ${result.saved}`);
    await partsChanged();
    await refreshNodes(result.id);
    return true;
  } catch (error) { toast(error.message, true); return false; }
}

async function ready() {
  if (m.dirty || !m.loadedId) return save();
  return true;
}

async function toSchematic() {
  if (!lab.graph) return toast('Open or create a project first', true);
  if (!await ready()) return;
  try {
    const { addPart } = await import('./ops.js');
    const nodes = lab.graph.nodes || [];
    const node = await addPart(`emulation_${m.loadedId}`, nodes.length ? Math.min(...nodes.map((n) => n.x)) + 80 : 320, nodes.length ? Math.max(...nodes.map((n) => n.y)) + 160 : 80);
    close();
    document.dispatchEvent(new CustomEvent('catalog:added', { detail: node.id }));
  } catch (error) { toast(error.message, true); }
}

async function partsChanged() {
  try {
    const info = await api('state');
    lab.parts = info.parts;
    lab.partsById = Object.fromEntries(info.parts.map((p) => [p.id, p]));
    document.dispatchEvent(new CustomEvent('parts-changed'));
  } catch { /* the parts list follows on the next start */ }
}

// the instances already on the schematic take the saved signals (their wires stay where the pins still are)
async function refreshNodes(id) {
  const nodes = (lab.graph?.nodes || []).filter((n) => n.spec?.options?.emulation === id);
  for (const n of nodes) {
    try {
      const r = await api('emulationmod/node', { id, node: n.id, root: lab.graph.root, signals: lab.graph.signals });
      n.spec = r.spec; n.ports = r.ports;
      for (const [k, v] of Object.entries(r.signals)) if (!lab.graph.signals[k]) lab.graph.signals[k] = v;
    } catch (error) { toast(`${n.id}: ${error.message}`, true); }
  }
  if (nodes.length) { markDirty(); emit('graph-changed'); toast(`${nodes.map((n) => n.id).join(', ')} now ${nodes.length > 1 ? 'have' : 'has'} the saved signals`); }
}

document.addEventListener('emulation-editor', (e) => openEmulationEditor(e.detail?.id || ''));
