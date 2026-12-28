// embeddyn Lab: the actuator designer ("+ Actuator…"). An actuator from its datasheet values: what drives it on a board
// (a part kind of the Actuators), how it moves (a DC gearmotor, a position servo, a stepper or a solenoid; rotary or
// linear), its body and its wires. Saved as <id>.actuator.yaml (boardkit/actuators.py); the schematic then has it among
// the Actuators (a physics model with its values) and boards as the part kind actuator:<id>.
import { entries, entry, lookOfActuator, viewSwitch } from './partviews.js';
import { askSure } from './browse.js';
import { api, state as lab, toast } from './store.js';
import { libraryChoice, unusedId } from './libraries.js';
import { refill } from './refill.js';

const $ = (id) => document.getElementById(id);
const SEVERITY = { error: 0, warning: 1, info: 2 };
const POWER = [['power', 'power (V+)'], ['ground', 'ground'], ['nc', 'not connected']];
const a = { info: null, doc: null, loadedId: '', library: null, dirty: false, timer: 0, order: 0, preview: null };

// starting points: typical datasheet values of common parts, to change to one's own
const STARTS = [
  { label: 'RC servo (SG90 class)', doc: { name: 'Micro servo', drive: { kind: 'servo' }, motion: { type: 'rotary', mode: 'servo', voltage: 5, no_load_speed: 83, stall_effort: 0.18, stall_current: 0.65, inertia: 2e-5, friction: 2e-4, limits: [-90, 90] },
    body: { size: [22.5, 12, 22.7], color: '#1f5fbf', shaft: 4.8 }, pins: [{ name: 'GND', color: 'brown', to: ['ground'] }, { name: 'V+', color: 'red', to: ['power'] }, { name: 'PWM', color: 'orange', to: ['drive.pin'] }] } },
  { label: 'DC gearmotor on an H-bridge', doc: { name: 'Gearmotor 1:48', drive: { kind: 'dc_motor' }, motion: { type: 'rotary', mode: 'dc', voltage: 6, no_load_speed: 200, stall_effort: 0.08, stall_current: 1.5, inertia: 5e-5, friction: 2e-4 },
    body: { size: [70, 22, 18], color: '#e0c020', shaft: 5.4 }, pins: [{ name: 'IN1', to: ['drive.in1'] }, { name: 'IN2', to: ['drive.in2'] }, { name: 'EN', to: ['drive.enable'] }] } },
  { label: 'Stepper (NEMA 17) on STEP/DIR', doc: { name: 'NEMA 17 stepper', drive: { kind: 'stepper' }, motion: { type: 'rotary', mode: 'stepper', voltage: 12, no_load_speed: 300, stall_effort: 0.45, stall_current: 1.7, inertia: 8e-6, friction: 1e-4, steps: 200 },
    body: { size: [42.3, 42.3, 40], color: '#303030', shaft: 5 }, pins: [{ name: 'STEP', to: ['drive.step'] }, { name: 'DIR', to: ['drive.dir'] }, { name: 'EN', to: ['drive.enable'] }] } },
  { label: 'Linear actuator (lead screw)', doc: { name: 'Linear actuator 50 mm', drive: { kind: 'dc_motor' }, motion: { type: 'linear', mode: 'dc', voltage: 12, no_load_speed: 15, stall_effort: 200, stall_current: 2, inertia: 0.5, friction: 400, limits: [0, 50] },
    body: { size: [120, 30, 30], color: '#9aa0a6', shaft: 8 }, pins: [{ name: 'M+', color: 'red', to: ['drive.in1'] }, { name: 'M-', color: 'black', to: ['drive.in2'] }] } },
  { label: 'Push-pull solenoid', doc: { name: 'Solenoid 10 mm', drive: { kind: 'relay' }, motion: { type: 'linear', mode: 'solenoid', voltage: 12, no_load_speed: 300, stall_effort: 5, stall_current: 0.8, inertia: 0.015, friction: 2, limits: [0, 10], return_force: 1 },
    body: { size: [30, 16, 14], color: '#8a8f95', shaft: 4 }, pins: [{ name: 'IN', to: ['drive.pin'] }, { name: 'GND', to: ['ground'] }] } },
  { label: 'BLDC motor (hall sensors)', doc: { name: 'BLDC 42 mm 24 V', drive: { kind: 'bldc_driver' }, motion: { type: 'rotary', mode: 'bldc', voltage: 24, no_load_speed: 3900, stall_effort: 2.3, stall_current: 40, inertia: 2.4e-5, friction: 2e-5, motor: { pole_pairs: 4, inductance: 4e-4 } },
    body: { size: [42, 42, 60], color: '#2b2b2b', shaft: 8 }, pins: [] } },
  { label: 'Synchronous servo motor (PMSM)', doc: { name: 'PMSM 400 W', drive: { kind: 'gate_driver' }, motion: { type: 'rotary', mode: 'pmsm', voltage: 310, no_load_speed: 4500, stall_effort: 3.8, stall_current: 12, inertia: 3.7e-5, friction: 1e-4, motor: { pole_pairs: 4, resistance: 0.9, inductance: 3.2e-3 } },
    body: { size: [60, 60, 110], color: '#20242a', shaft: 14 }, pins: [] } },
  { label: 'Induction motor (nameplate)', doc: { name: 'Induction 0.75 kW', drive: { kind: 'relay' }, motion: { type: 'rotary', mode: 'induction', voltage: 400, no_load_speed: 1433, stall_effort: 5, stall_current: 1.87, inertia: 0.0025, friction: 0.002, motor: { pole_pairs: 2, frequency: 50 } },
    body: { size: [120, 120, 220], color: '#3a5a7a', shaft: 19 }, pins: [] } },
  { label: 'Vibration motor (ERM)', doc: { name: 'Coin ERM 10 mm', drive: { kind: 'haptic' }, motion: { type: 'rotary', mode: 'erm', voltage: 3, no_load_speed: 12400, stall_effort: 0.0002, stall_current: 0.15, inertia: 2e-9, friction: 2e-8, motor: { mass: 0.1, radius: 2, body_mass: 100 } },
    body: { size: [10, 10, 3], color: '#b0b4b8', shaft: 1 }, pins: [] } },
  { label: 'Linear resonant actuator (LRA)', doc: { name: 'Coin LRA 175 Hz', drive: { kind: 'haptic' }, motion: { type: 'linear', mode: 'lra', voltage: 2, no_load_speed: 1, stall_effort: 1, stall_current: 0.08, inertia: 1.5e-3, friction: 1, motor: { resonance: 175, q: 15, resistance: 25, mass: 1.5, acceleration: 1, body_mass: 100 } },
    body: { size: [10, 10, 3], color: '#b0b4b8', shaft: 1 }, pins: [] } },
  { label: 'Ultrasonic motor', doc: { name: 'Ultrasonic 60 mm', drive: { kind: 'dc_motor' }, motion: { type: 'rotary', mode: 'ultrasonic', voltage: 130, no_load_speed: 150, stall_effort: 1, stall_current: 0.1, inertia: 1e-4, friction: 0, motor: { frequency: 40000, q: 20, holding: 1 } },
    body: { size: [60, 60, 30], color: '#8a8f95', shaft: 6 }, pins: [] } },
];
// the motor modes: the datasheet values each shows (motion keys relabelled), and its own (motion.motor)
const MOTOR = {
  bldc: { labels: {}, own: [['pole_pairs', 'Pole pairs', ''], ['inductance', 'Phase inductance', 'H']],
    note: 'Six-step on its halls: the constants follow from the no-load speed and the stall current (two phases conduct). Change the drive (inverter: three duties) in the inspector.' },
  pmsm: { labels: { voltage: 'DC bus (V)', stall_current: 'Current limit (A, peak)' }, hide: ['stall_effort'],
    own: [['pole_pairs', 'Pole pairs', ''], ['resistance', 'Phase resistance', 'Ω'], ['inductance', 'Phase inductance', 'H']],
    note: 'Field-oriented: its flux from the no-load speed at the bus voltage (V/√3 a phase); the current limit is the FOC loop\'s.' },
  induction: { labels: { voltage: 'Line voltage (V rms)', no_load_speed: 'Rated speed (rpm)', stall_effort: 'Rated torque (N·m)', stall_current: 'Rated current (A)' },
    own: [['frequency', 'Rated frequency', 'Hz'], ['pole_pairs', 'Pole pairs', '']],
    note: 'Its equivalent circuit is solved from the nameplate: the rated speed under the rated torque, drawing the rated current.' },
  erm: { labels: { stall_effort: 'Stall torque (N·m, unused)' }, own: [['mass', 'Eccentric mass', 'g'], ['radius', 'Its radius', 'mm'], ['body_mass', 'Body it shakes', 'g']],
    note: 'A small DC motor turning an eccentric mass: the shake is m r ω² on the body.' },
  lra: { labels: { voltage: 'Drive (V rms)' }, hide: ['no_load_speed', 'stall_effort', 'stall_current', 'inertia', 'friction'],
    own: [['resonance', 'Resonance', 'Hz'], ['q', 'Quality Q', ''], ['resistance', 'Coil resistance', 'Ω'], ['mass', 'Moving mass', 'g'], ['acceleration', 'Acceleration', 'g peak'], ['body_mass', 'Test body', 'g']],
    note: 'A mass on a spring moved by a coil: its coil constant is solved from the datasheet\'s acceleration with that drive.' },
  ultrasonic: { labels: { voltage: 'Drive (V rms)', no_load_speed: 'No-load speed (rpm)', stall_effort: 'Max torque (N·m)', stall_current: 'Drive current (A, unused)' },
    own: [['frequency', 'Working frequency', 'Hz'], ['q', 'Quality Q', ''], ['holding', 'Holding torque', 'N·m']],
    note: 'Speed and torque at its working frequency; below the speed\'s peak it pulls out. In the inspector: drive cycles for the 40 kHz cycles, voltages for firmware\'s bridges.' },
};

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
const svgEl = (tag, attrs = {}) => { const e = document.createElementNS('http://www.w3.org/2000/svg', tag); for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v); return e; };
const field = (label, input, hint) => h('label', { class: 'be-field', title: hint || null }, h('span', {}, label), input);
const driveOf = (id) => (a.info?.drives || []).find((k) => k.id === id);
const slug = (text) => { const s = String(text).toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_+|_+$/g, ''); return /^[a-z]/.test(s) ? s : `actuator_${s}`.replace(/_$/, ''); };
const linear = () => a.doc.motion.type === 'linear';
const U = () => linear() ? { position: 'mm', speed: 'mm/s', effort: 'N', inertia: 'kg', friction: 'N·s/m' } : { position: '°', speed: 'rpm', effort: 'N·m', inertia: 'kg·m²', friction: 'N·m·s/rad' };

// -- the window ------------------------------------------------------------------------------------------------------
function build() {
  if ($('actuator-editor')) return;
  const root = h('div', { id: 'actuator-editor', class: 'modal hidden', role: 'dialog', 'aria-label': 'Actuator designer' },
    h('div', { class: 'be-box' },
      h('div', { class: 'modal-head' }, h('b', { id: 'ae-title' }, 'Actuator designer'),
        h('span', { class: 'be-actions' },
          h('button', { id: 'ae-start', onclick: () => leave(start) }, 'All actuators'),
          h('button', { id: 'ae-text', title: 'The actuator as its .actuator.yaml', onclick: showText }, 'As text'),
          h('button', { id: 'ae-save', onclick: save }, 'Save'),
          h('button', { id: 'ae-schematic', title: 'Save it and drop it on the schematic: its physics model, driven by a signal (no board needed)', onclick: toSchematic }, 'Add to the schematic'),
          h('button', { id: 'ae-board', class: 'primary', title: 'Save it, then choose a board for it: the board editor adds it there (actuator:<id>), you wire its pins, and the firmware drives it', onclick: putOnBoard }, 'Put on a board…'),
          h('button', { class: 'be-x', title: 'Close', onclick: () => leave(close) }, '✕'))),
      h('div', { id: 'ae-body' })));
  (document.getElementById('ps-stage') || document.body).append(root);      // the stage of Add component (partstudio.js)
  root.addEventListener('keydown', (e) => {
    e.stopPropagation();                                  // the schematic's shortcuts stay out of it
    if (e.key === 'Escape' && !e.target.matches('input, select, textarea')) leave(close);
  });
}

async function leave(then) {
  if (a.dirty && !await askSure('Discard the changes to this actuator?')) return;
  a.dirty = false;
  then();
}

/** What the window around it asks (partstudio.js): is something begun, is it not saved, and may it be left. */
export const session = { element: 'actuator-editor', editing: () => Boolean(a.doc), dirty: () => Boolean(a.doc && a.dirty), leave, restart: () => leave(start) };
const reveal = () => document.dispatchEvent(new CustomEvent('part-studio', { detail: 'actuator' }));

function close() { $('actuator-editor').classList.add('hidden'); }

export async function openActuatorEditor(id = '') {
  build();
  if (session.dirty() && !await askSure('Discard the changes to this actuator?')) {      // begun earlier and kept
    $('actuator-editor').classList.remove('hidden');
    return reveal();
  }
  a.dirty = false;
  $('actuator-editor').classList.remove('hidden');
  reveal();
  $('actuator-editor').tabIndex = -1;
  $('actuator-editor').focus();
  $('ae-body').replaceChildren(h('div', { class: 'be-wait' }, 'Reading the actuators…'));
  try { a.info = await api('actuators'); } catch (error) { $('ae-body').replaceChildren(h('div', { class: 'be-wait' }, error.message)); return; }
  if (id) await openSaved(id); else start();
}

// -- the list and a new one ------------------------------------------------------------------------------------------
function start() {
  a.doc = null; a.loadedId = '';
  for (const id of ['ae-start', 'ae-text', 'ae-save', 'ae-schematic', 'ae-board']) $(id).hidden = true;
  $('ae-title').textContent = 'Actuators';
  const name = h('input', { id: 'ae-new-name', placeholder: 'e.g. MG996R servo' });
  const card = (title, text, ...rest) => h('section', { class: 'be-card' }, h('h3', {}, title), h('p', {}, text), ...rest);
  const wide = (title, text, ...rest) => h('section', { class: 'be-card be-wide' }, h('h3', {}, title), h('p', {}, text), ...rest);
  const rows = a.info.actuators.map((row) => entry({ look: lookOfActuator(row), name: row.name || row.id, text: row.error || [row.mode, row.type, driveOf(row.drive)?.title || row.drive].filter(Boolean).join(' · '), facts: [row.library || '', row.mine ? 'yours' : 'comes with it'],
    attrs: { onclick: () => openSaved(row.id), title: row.mine ? row.file : 'Comes with embeddyn or the project: open it and save a copy' }, actions: [row.mine ? h('button', { title: 'Delete this actuator', onclick: async () => {
      if (!await askSure(`Delete the actuator "${row.name}"?\n${row.file}\nBoards and projects that use it will no longer load it.`)) return;
      try { a.info = { ...a.info, ...(await api('actuatormod/delete', { id: row.id })) }; changedOutside(); start(); } catch (error) { toast(error.message, true); }
    } }, 'Delete') : null].filter(Boolean) }));
  $('ae-body').replaceChildren(h('div', { class: 'be-start' }, h('div', { class: 'pv-bar be-wide' }, viewSwitch()),
    wide('A new actuator', 'Start from the closest kind and put in the values of its datasheet: the designer runs its model as you type, so you see how fast it moves and what current it draws.',
      field('Name', name),
      entries(STARTS.map((s) => entry({ look: lookOfActuator(s.doc.motion), name: s.label, text: `${s.doc.motion.voltage} V, ${s.doc.motion.no_load_speed} ${s.doc.motion.type === 'linear' ? 'mm/s' : 'rpm'}`, attrs: { onclick: () => fresh(s.doc, name.value.trim()) } })))),
    card('No datasheet?', 'If you have it in your hand, measure it: step by step with a multimeter, a kitchen scale and a phone, or from a recording.', h('button', { id: 'ae-identify', onclick: () => leave(() => { close(); document.dispatchEvent(new CustomEvent('identify-open')); }) }, '⌕ Identify it…')),
    card('How it is used', `On the schematic it is a part of the Actuators: a physics model of it, driven by a signal (a duty, a target position or on/off), its position, speed and current out. On a board it is the part kind actuator:<id> in the board editor: its drive (a servo, a motor on an H-bridge, a stepper, a relay) is emulated in Renode and the firmware moves it. Your own are kept in ${a.info.folder}.`),
    h('section', { class: 'be-card be-wide' }, h('h3', {}, `Actuators (${a.info.actuators.length})`), rows.length ? entries(rows) : h('p', {}, 'None yet.'))));
}

function fresh(base, name) {
  const doc = structuredClone(base);
  doc.name = name || doc.name;
  doc.id = unusedId(slug(doc.name), a.info.actuators);
  a.doc = doc; a.loadedId = ''; a.library = null;
  edit(true);
}

async function openSaved(id) {
  try {
    const found = await api(`actuator?id=${encodeURIComponent(id)}`);
    a.doc = found.doc;
    a.loadedId = found.mine ? id : '';
    if (!found.mine) { a.doc.id = `${id}_copy`; a.doc.name = `${a.doc.name} (copy)`; toast('This one comes with embeddyn: you edit a copy of your own'); }
    edit(!found.mine, found);
  } catch (error) { toast(error.message, true); }
}

// -- editing ----------------------------------------------------------------------------------------------------------
function changed(again = true) {
  a.dirty = true;
  clearTimeout(a.timer);
  a.timer = setTimeout(refresh, again ? 200 : 0);
}

function edit(dirty, ready = null) {
  for (const id of ['ae-start', 'ae-text', 'ae-save', 'ae-schematic', 'ae-board']) $(id).hidden = false;
  a.dirty = dirty;
  $('ae-title').textContent = `Actuator: ${a.doc.name || a.doc.id}`;
  $('ae-body').replaceChildren(h('div', { class: 'be-edit ae-edit' },
    h('div', { class: 'be-side', id: 'ae-left' }),
    h('div', { class: 'be-main' }, h('div', { class: 'be-row de-tools', id: 'ae-tools' }), h('div', { id: 'ae-chart' })),
    h('div', { class: 'be-side', id: 'ae-right' })));
  fillLeft(); fillRight();
  if (ready?.doc) show(ready); else refresh();
}

function number(get, set, attrs = {}) {
  const take = (e) => { if (e.target.value === '' || !Number.isFinite(Number(e.target.value))) return; set(Number(e.target.value)); changed(); };
  return h('input', { type: 'number', step: 'any', value: get(), ...attrs, oninput: take, onchange: take });   // the test reruns as one types
}

function optionFields(kind, options) {
  return (kind?.options || []).map((option) => {
    const value = options[option.name] ?? '';
    const set = (v) => { if (v === '' || v === undefined) delete options[option.name]; else options[option.name] = v; changed(); };
    const shown = a.preview?.drive_options?.[option.name];
    let input;
    if (option.choices.length) input = h('select', { onchange: (e) => set(e.target.value) }, h('option', { value: '' }, `(${shown ?? option.default})`), ...option.choices.map((c) => h('option', { value: c, selected: String(value) === String(c) }, c)));
    else if (typeof option.default === 'boolean') input = h('input', { type: 'checkbox', checked: value === '' ? option.default : !!value, onchange: (e) => set(e.target.checked) });
    else if (typeof option.default === 'number') input = h('input', { type: 'number', step: 'any', value, placeholder: `${shown ?? option.default}`, onchange: (e) => set(e.target.value === '' ? '' : Number(e.target.value)) });
    else input = h('input', { value, placeholder: `${shown ?? option.default}`, onchange: (e) => set(e.target.value.trim()) });
    input.dataset.option = option.name;
    return field(option.title, input, 'empty: what follows from the motion values, else the drive\'s own default');
  });
}

const LEFT = {}, RIGHT = {};
function renderLeft() { const { doc } = a; refill(LEFT, { box: () => $('ae-left'), still: () => a.doc === doc && doc, fill: fillLeft }); }
function renderRight() { const { doc } = a; refill(RIGHT, { box: () => $('ae-right'), still: () => a.doc === doc && doc, fill: fillRight }); }
function fillLeft() {
  const doc = a.doc, m = doc.motion, u = U();
  const drive = driveOf(doc.drive.kind);
  const set = (key) => (v) => { m[key] = v; };
  const motor = MOTOR[m.mode];
  const shown = (key) => !motor?.hide?.includes(key);
  const label = (key, text) => motor?.labels?.[key] || text;
  $('ae-left').replaceChildren(...[
    h('h3', {}, 'The actuator'),
    field('Name', h('input', { value: doc.name, oninput: (e) => { doc.name = e.target.value; if (!a.loadedId) { doc.id = unusedId(slug(doc.name), a.info.actuators); $('ae-id').value = doc.id; } $('ae-title').textContent = `Actuator: ${doc.name}`; changed(); } })),
    field('Id', h('input', { id: 'ae-id', value: doc.id, onchange: (e) => { doc.id = e.target.value.trim(); changed(); } }), 'the part kind on a board is actuator:<id>'),
    libraryChoice(a.info.libraries, a.library, (id) => { a.library = id; a.dirty = true; }, field),
    field('Motion', h('select', { onchange: (e) => { m.type = e.target.value; changed(); renderLeft(); } },
      ...[['rotary', 'rotary (°, rpm, N·m)'], ['linear', 'linear (mm, mm/s, N)']].map(([v, t]) => h('option', { value: v, selected: m.type === v }, t)))),
    field('Model', h('select', { onchange: (e) => { m.mode = e.target.value; changed(); renderLeft(); } },
      ...[['actuators', [['dc', 'DC motor (duty in)'], ['servo', 'position servo (target in)'], ['stepper', 'stepper (target in)'], ['solenoid', 'solenoid (on/off in)']]],
        ['motors', [['bldc', 'BLDC motor'], ['pmsm', 'synchronous motor (PMSM)'], ['induction', 'induction motor'], ['erm', 'vibration motor (ERM)'], ['lra', 'linear resonant actuator (LRA)'], ['ultrasonic', 'ultrasonic motor']]]]
        .map(([label, list]) => h('optgroup', { label }, ...list.map(([v, t]) => h('option', { value: v, selected: m.mode === v }, t))))),
      'its physics on the schematic and in the test on the right'),
    motor ? h('small', { class: 'note' }, motor.note) : null,
    h('h3', {}, 'Datasheet values'),
    shown('voltage') ? field(label('voltage', 'Voltage (V)'), number(() => m.voltage, set('voltage'), { min: 0 }), 'the values below hold at this voltage') : null,
    shown('no_load_speed') ? field(label('no_load_speed', `No-load speed (${u.speed})`), number(() => m.no_load_speed, set('no_load_speed'), { min: 0 })) : null,
    shown('stall_effort') ? field(label('stall_effort', `Stall ${linear() ? 'force' : 'torque'} (${u.effort})`), number(() => m.stall_effort, set('stall_effort'), { min: 0 }), m.mode === 'stepper' ? 'its holding effort: more load and it slips' : null) : null,
    shown('stall_current') ? field(label('stall_current', 'Stall current (A)'), number(() => m.stall_current, set('stall_current'), { min: 0 })) : null,
    ...(motor?.own || []).map(([key, text, unit]) => field(`${text}${unit ? ` (${unit})` : ''}`, number(() => (m.motor ||= {})[key] ?? '', (v) => { (m.motor ||= {})[key] = v; }, { min: 0 }))),
    shown('inertia') ? field(`${linear() ? 'Moving mass' : 'Inertia'} (${u.inertia})`, number(() => m.inertia, set('inertia'), { min: 0 }), 'what moves, at the output: rotor through the gears and the load') : null,
    shown('friction') ? field(`Friction (${u.friction})`, number(() => m.friction, set('friction'), { min: 0 }), 'viscous, at the output') : null,
    motor ? null : field(`Limits (${u.position})`, h('span', { class: 'be-row' },
      number(() => m.limits?.[0] ?? '', (v) => { m.limits = [v, m.limits?.[1] ?? v + (linear() ? 50 : 180)]; }),
      '…', number(() => m.limits?.[1] ?? '', (v) => { m.limits = [m.limits?.[0] ?? 0, v]; }),
      h('button', { title: 'No end stops: it turns on and on', onclick: () => { m.limits = []; changed(); renderLeft(); } }, '∞')), 'end stops; a servo\'s travel, a solenoid\'s stroke'),
    m.mode === 'stepper' ? field(`Steps a ${linear() ? 'mm' : 'turn'}`, number(() => m.steps || 0, set('steps'), { min: 0 })) : null,
    m.mode === 'solenoid' ? field(`Return spring (${u.effort})`, number(() => m.return_force || 0, set('return_force'), { min: 0 })) : null,
    h('h3', {}, 'On a board'),
    field('Driven by', h('select', { onchange: (e) => { doc.drive = { kind: e.target.value, options: {} }; changed(); renderLeft(); renderRight(); } },
      h('option', { value: '' }, 'choose…'), ...a.info.drives.map((k) => h('option', { value: k.id, selected: k.id === doc.drive.kind }, k.title))),
      'the part kind Renode emulates for it: the firmware drives this'),
    ...optionFields(drive, doc.drive.options ||= {}),
    h('h3', {}, 'Body'),
    field('Size (mm)', h('span', { class: 'be-row' }, ...[0, 1, 2].map((k) => number(() => doc.body?.size?.[k] ?? '', (v) => { doc.body ||= {}; doc.body.size = [0, 1, 2].map((j) => j === k ? v : (doc.body.size?.[j] ?? 20)); }, { title: ['width', 'depth', 'height'][k] })))),
    field('Colour', h('input', { type: 'color', value: doc.body?.color || '#2b2b2b', onchange: (e) => { (doc.body ||= {}).color = e.target.value; changed(); } })),
    field(`${linear() ? 'Rod' : 'Shaft'} ⌀ (mm)`, number(() => doc.body?.shaft ?? '', (v) => { (doc.body ||= {}).shaft = v; })),
    field('Notes', h('textarea', { rows: 3, value: doc.text || '', onchange: (e) => { doc.text = e.target.value; changed(); } }))].filter(Boolean));
}

function fillRight() {
  const doc = a.doc, drive = driveOf(doc.drive.kind);
  const targets = [...POWER, ...(drive?.roles || []).map((r) => [`drive.${r.name}`, `${r.title}${r.required ? '' : ' (optional)'}`])];
  const pin = (p, k) => h('div', { class: 'ae-pin' },
    h('span', { class: 'de-n' }, k + 1),
    h('input', { value: p.name, placeholder: 'name', onchange: (e) => { p.name = e.target.value.trim(); changed(); } }),
    h('input', { value: p.color || '', placeholder: 'colour', list: 'ae-colors', onchange: (e) => { p.color = e.target.value.trim(); if (!p.color) delete p.color; changed(); } }),
    h('select', { onchange: (e) => { p.to = [e.target.value]; changed(); } }, ...targets.map(([v, t]) => h('option', { value: v, selected: (p.to || [])[0] === v }, t))),
    h('button', { title: 'Remove the pin', onclick: () => { doc.pins.splice(k, 1); changed(); renderRight(); } }, '✕'));
  const fill = () => {
    for (const role of drive?.roles || []) {
      if (!doc.pins.some((p) => (p.to || []).includes(`drive.${role.name}`)) && role.required) doc.pins.push({ name: role.name.toUpperCase(), to: [`drive.${role.name}`] });
    }
    changed(); renderRight();
  };
  $('ae-right').replaceChildren(
    h('h3', {}, 'Wires / connector'),
    h('small', { class: 'note' }, 'First first. On a board, the drive\'s pins are named by these.'),
    ...(doc.pins ||= []).map(pin),
    h('datalist', { id: 'ae-colors' }, ...['black', 'brown', 'red', 'orange', 'yellow', 'green', 'blue', 'white'].map((c) => h('option', { value: c }))),
    h('div', { class: 'be-row' },
      h('button', { onclick: () => { doc.pins.push({ name: `P${doc.pins.length + 1}`, to: ['nc'] }); changed(); renderRight(); } }, '＋ Pin'),
      h('button', { title: 'A pin for each pin the drive needs that no wire carries yet', onclick: fill }, 'Fill from the drive')),
    h('h3', {}, 'Checks'), h('div', { id: 'ae-findings', class: 'be-checked' }));
  renderFindings();
}

function renderFindings() {
  const list = [...(a.preview?.findings || [])].sort((x, y) => SEVERITY[x.level] - SEVERITY[y.level]);
  $('ae-findings')?.replaceChildren(...(list.length ? list.map((f) => h('p', { class: `be-finding ${f.level}` }, f.message))
    : [h('p', { class: 'be-finding ok' }, 'Nothing missing: save it, then put it on a board or the schematic.')]));
}

// -- the test run ------------------------------------------------------------------------------------------------------
async function refresh() {
  if (!a.doc) return;
  const order = ++a.order;
  try {
    const result = await api('actuatormod/preview', { doc: a.doc });
    if (order !== a.order) return;
    show(result);
  } catch (error) { toast(error.message, true); }
}

function show(result) {
  a.preview = result;
  renderFindings();
  for (const input of document.querySelectorAll('#ae-left [data-option]')) {     // what follows from the motion, as the hint
    const kind = driveOf(a.doc.drive.kind), option = kind?.options.find((o) => o.name === input.dataset.option);
    const value = result.drive_options?.[input.dataset.option] ?? option?.default;
    if ('placeholder' in input && input.tagName === 'INPUT') input.placeholder = value ?? '';
    else if (input.tagName === 'SELECT' && input.options[0]) input.options[0].textContent = `(${value ?? ''})`;
  }
  const r = result.response, s = r?.summary;
  const u = { ...U(), ...(r?.units?.position === 'g' || r?.units?.speed === 'g' ? { position: r.units.position, speed: r.units.speed } : {}) };
  const fmt = (v, unit) => `${Math.abs(v) >= 100 ? v.toFixed(0) : Math.abs(v) >= 10 ? v.toFixed(1) : v.toFixed(3).replace(/\.?0+$/, '')} ${unit}`;
  $('ae-tools').replaceChildren(r ? h('small', {}, `Test: ${r.what} · ${s.duration >= 1 ? fmt(s.duration, 's') : fmt(s.duration * 1000, 'ms')}`) : h('small', {}, 'Fix the values marked on the right to see it move.'));
  const chart = $('ae-chart');
  if (!r) return chart.replaceChildren();
  const stats = [
    [u.speed === 'g' ? 'peak vibration' : 'top speed', fmt(s.top_speed, u.speed)], ['peak current', fmt(s.peak_current, 'A')],
    s.settled !== undefined ? ['settles (±2 %)', s.settled === null ? 'not in the test' : fmt(s.settled * 1000, 'ms')] : ['ends at', fmt(s.final_position, u.position)],
  ];
  chart.replaceChildren(
    h('div', { class: 'ae-stats' }, ...stats.map(([k, v]) => h('div', { class: 'ae-stat' }, h('small', {}, k), h('b', {}, v)))),
    plot(r, 1, `${a.doc.motion.mode === 'erm' ? 'vibration' : a.doc.motion.mode === 'lra' ? 'displacement' : 'position'} (${u.position})`, 4),
    plot(r, 2, `${u.speed === 'g' ? 'vibration' : 'speed'} (${u.speed})`), plot(r, 3, 'current (A)'));
}

// one measure, one axis: the series over time; `dashed` a second column of the same unit (the command)
function plot(r, column, title, dashed = null) {
  const W = Math.max(300, Math.min(900, ($('ae-chart').clientWidth || 640) - 24)), H = 150, L = 52, R = 10, T = 18, B = 22;
  const rows = r.rows, t1 = rows[rows.length - 1][0] || 1;
  const values = rows.map((row) => row[column]).concat(dashed && (a.doc.motion.mode === 'servo' || a.doc.motion.mode === 'stepper') ? rows.map((row) => row[dashed]) : []);
  let lo = Math.min(0, ...values), hi = Math.max(0, ...values);
  if (hi - lo < 1e-9) hi = lo + 1;
  const pad = (hi - lo) * 0.08; lo -= lo < 0 ? pad : 0; hi += pad;
  const x = (t) => L + (W - L - R) * t / t1, y = (v) => T + (H - T - B) * (1 - (v - lo) / (hi - lo));
  const svg = svgEl('svg', { viewBox: `0 0 ${W} ${H}`, class: 'ae-plot', role: 'img', 'aria-label': title });
  const ticks = (n, a0, a1) => Array.from({ length: n + 1 }, (_, k) => a0 + (a1 - a0) * k / n);
  for (const v of ticks(4, lo, hi)) {
    svg.append(svgEl('line', { x1: L, x2: W - R, y1: y(v), y2: y(v), class: 'ae-grid' }));
    const label = svgEl('text', { x: L - 6, y: y(v) + 3, 'text-anchor': 'end', class: 'ae-tick' }); label.textContent = +v.toPrecision(3); svg.append(label);
  }
  for (const t of ticks(5, 0, t1)) {
    const label = svgEl('text', { x: x(t), y: H - 6, 'text-anchor': t === t1 ? 'end' : 'middle', class: 'ae-tick' }); label.textContent = t1 < 1 ? `${+(t * 1000).toPrecision(3)} ms` : `${+t.toPrecision(3)} s`; svg.append(label);
  }
  const head = svgEl('text', { x: L, y: 12, class: 'ae-title' }); head.textContent = title; svg.append(head);
  const path = (col, cls) => svgEl('path', { d: rows.map((row, k) => `${k ? 'L' : 'M'}${x(row[0]).toFixed(1)},${y(row[col]).toFixed(1)}`).join(''), class: cls });
  if (dashed && (a.doc.motion.mode === 'servo' || a.doc.motion.mode === 'stepper')) svg.append(path(dashed, 'ae-line ae-command'));
  svg.append(path(column, 'ae-line'));
  // hover: the value at the time under the pointer
  const dot = svgEl('circle', { r: 4, class: 'ae-dot', visibility: 'hidden' }), tip = svgEl('text', { class: 'ae-tip', visibility: 'hidden' });
  const hit = svgEl('rect', { x: L, y: T, width: W - L - R, height: H - T - B, fill: 'transparent' });
  hit.addEventListener('pointermove', (e) => {
    const box = svg.getBoundingClientRect(), t = (e.clientX - box.left) / box.width * W;
    const row = rows.reduce((best, q) => Math.abs(x(q[0]) - t) < Math.abs(x(best[0]) - t) ? q : best, rows[0]);
    dot.setAttribute('cx', x(row[0])); dot.setAttribute('cy', y(row[column])); dot.setAttribute('visibility', 'visible');
    tip.textContent = `${t1 < 1 ? `${(row[0] * 1000).toFixed(1)} ms` : `${row[0].toFixed(3)} s`}: ${+row[column].toPrecision(4)}`;
    tip.setAttribute('x', Math.min(x(row[0]) + 8, W - 120)); tip.setAttribute('y', T + 12); tip.setAttribute('visibility', 'visible');
  });
  hit.addEventListener('pointerleave', () => { dot.setAttribute('visibility', 'hidden'); tip.setAttribute('visibility', 'hidden'); });
  svg.append(dot, tip, hit);
  return svg;
}

// -- saving and using it ------------------------------------------------------------------------------------------------
function showText() {
  const text = a.preview?.yaml || '';
  const panel = h('div', { class: 'be-card ae-text' }, h('h3', {}, `${a.doc.id}.actuator.yaml`), h('pre', {}, text),
    h('div', { class: 'be-row' }, h('button', { onclick: () => navigator.clipboard?.writeText(text).then(() => toast('Copied')) }, 'Copy'), h('button', { onclick: () => panel.remove() }, 'Close')));
  $('ae-chart').prepend(panel);
}

async function save() {
  if (a.doc.id !== a.loadedId && a.info.actuators.some((row) => row.id === a.doc.id) && !await askSure(`Replace the saved actuator ${a.doc.id}?`)) return false;
  try {
    const made = await api('actuatormod/save', { doc: a.doc, library: a.library });
    a.info = { ...a.info, ...made };
    a.loadedId = made.id; a.dirty = false;
    toast(`Saved: ${made.saved}. The schematic has it among the Actuators, boards as actuator:${made.id}`);
    changedOutside();
    return true;
  } catch (error) { toast(error.message, true); return false; }
}

async function ready() {
  if (a.dirty || !a.loadedId) return save();
  return true;
}

async function toSchematic() {
  if (!lab.graph) return toast('Open or create a project first', true);
  if (!await ready()) return;
  try {
    const info = await api('state');
    lab.parts = info.parts;
    document.dispatchEvent(new CustomEvent('parts-changed'));
    const { addPart } = await import('./ops.js');
    const nodes = lab.graph.nodes || [];
    const node = await addPart(`actuatormod_${a.loadedId}`, nodes.length ? Math.min(...nodes.map((n) => n.x)) + 80 : 320, nodes.length ? Math.max(...nodes.map((n) => n.y)) + 160 : 80);
    close();
    document.dispatchEvent(new CustomEvent('catalog:added', { detail: node.id }));
  } catch (error) { toast(error.message, true); }
}

async function putOnBoard() {
  if (!await ready()) return;
  close();
  const { openBoardEditor } = await import('./boardbuilder.js');
  await openBoardEditor('', { add: `actuator:${a.loadedId}` });
}

function changedOutside() {
  document.dispatchEvent(new CustomEvent('displays-changed'));         // the board editor reads its part kinds again
  api('state').then((info) => { lab.parts = info.parts; document.dispatchEvent(new CustomEvent('parts-changed')); }).catch(() => undefined);
}

document.addEventListener('actuator-editor', (e) => openActuatorEditor(e.detail?.id || ''));
