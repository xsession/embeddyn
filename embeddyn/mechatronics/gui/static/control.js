// embeddyn Lab: the Control workspace. A plant (a template such as a DC motor, a transfer function, a state space, or
// one of your actuators) sampled at Ts, and a controller designed for it: PID with a filtered derivative (gains by hand
// or from the IMC rules), LQR, LQI or pole placement with a steady-state Kalman estimator. It shows the closed loop's
// step (with a load step, noise and the command's limits), the open loop's frequency response with its margins, and
// the poles. Saved as controls/<id>.control.yaml (control.py, controlkit.py): the schematic then has the controller and
// the plant as parts, and "Code…" writes the controller in Rust (no_std), TypeScript or C: one call a sample.
import { askSure } from './browse.js';
import { api, state as lab, toast, emit, markDirty, showModal } from './store.js';

const $ = (id) => document.getElementById(id);
const h = (tag, props = {}, ...kids) => {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(props || {})) {
    if (v == null || v === false) continue;
    if (k.startsWith('on')) e[k] = v; else if (k === 'class') e.className = v; else if (k in e && k !== 'list') e[k] = v; else e.setAttribute(k, v);
  }
  e.append(...kids.flat().filter((k) => k != null && k !== false));
  return e;
};

const ui = {
  info: null,                 // /api/controls
  doc: null,                  // the design being edited
  id: '',                     // the saved design it came from ('' new)
  mine: true,
  result: null,               // /api/control/compute
  timer: 0,
  busy: 0,
  dirty: false,
};

const KINDS = { pid: 'PID', lqr: 'LQR (state feedback)', lqi: 'LQI (with integral action)', place: 'Pole placement' };

function newDoc() {
  return {
    id: 'my_motor', name: 'DC motor speed', text: '',
    plant: { kind: 'template', template: 'dc_motor_speed', parameters: {} },
    sample_time: 0.01, method: 'zoh',
    controller: { kind: 'pid', kp: 20, ki: 40, kd: 0.5, N: 10, b: 1 },
    test: { duration: 3, reference: 1, reference_at: 0, disturbance: 0, disturbance_at: 1.5, noise: 0, limits: [-24, 24] },
  };
}

// -- the side panel -----------------------------------------------------------------------------------------------------
const num = (get, set, props = {}) => h('input', { type: 'number', step: 'any', value: get() ?? '', ...props,
  oninput: (e) => { const v = e.target.value === '' ? null : Number(e.target.value); if (e.target.value === '' || Number.isFinite(v)) { set(v); changed(); } } });
const row = (label, input, unit = '', title = '') => h('label', { class: 'ct-row', title: title || label }, h('span', {}, label), input, h('small', {}, unit));
const group = (text) => h('div', { class: 'bd-group' }, text);
const note = (text) => h('div', { class: 'ct-note' }, text);
const select = (options, value, set, props = {}) => h('select', { ...props, onchange: (e) => { set(e.target.value); changed(true); } },
  ...Object.entries(options).map(([k, t]) => h('option', { value: k, selected: k === value }, t)));
const listText = (values) => (values || []).map((v) => (Array.isArray(v) ? v.join(', ') : v)).join(Array.isArray(values?.[0]) ? '\n' : ', ');
const parseList = (text) => text.split(/[,\s]+/).filter(Boolean).map(Number);
const parseMatrix = (text) => text.trim().split(/\n|;/).map((line) => parseList(line)).filter((r) => r.length);

function side() {
  const d = ui.doc;
  const p = d.plant;
  const c = d.controller;
  const t = d.test;
  const templates = Object.fromEntries((ui.info?.templates || []).map((x) => [x.id, x.title]));
  const template = (ui.info?.templates || []).find((x) => x.id === p.template);
  const kids = [
    group('Design'),
    row('Id', h('input', { value: d.id, disabled: Boolean(ui.id), oninput: (e) => { d.id = e.target.value.trim(); ui.dirty = true; state(); } }), '',
      'The file is <id>.control.yaml; the parts control_<id> and controlplant_<id>'),
    row('Name', h('input', { value: d.name || '', oninput: (e) => { d.name = e.target.value; ui.dirty = true; state(); } })),
    group('Plant'),
    row('From', select({ template: 'a template', motor: 'a motor', tf: 'a transfer function', ss: 'a state space', actuator: 'one of my actuators' },
      p.actuator !== undefined ? 'actuator' : p.motor !== undefined ? 'motor' : (p.kind || 'template'), (v) => {
        if (v === 'motor') d.plant = { kind: 'template', motor: ui.info?.motors?.[0]?.id || '' };
        else if (v === 'actuator') { d.plant = { kind: 'template', actuator: ui.info?.actuators?.[0]?.id || '' }; if (!d.plant.actuator) toast('No rotary actuator of yours yet: make one with + Actuator', true); }
        else if (v === 'tf') d.plant = { kind: 'tf', num: [1], den: [1, 3, 2] };
        else if (v === 'ss') d.plant = { kind: 'ss', A: [[0, 1], [-2, -3]], B: [[0], [1]], C: [[1, 0]], D: [[0]] };
        else d.plant = { kind: 'template', template: 'dc_motor_speed', parameters: {} };
        side();
      })),
  ];
  if (p.motor !== undefined) {
    const groups = {};
    for (const m of ui.info?.motors || []) (groups[m.kind] ||= []).push(m);
    const pick = h('select', { onchange: (e) => { p.motor = e.target.value; delete p.operating; delete p.load; side(); changed(); } },
      ...Object.entries(groups).map(([kind, list]) => h('optgroup', { label: kind }, ...list.map((m) => h('option', { value: m.id, selected: m.id === p.motor }, m.name)))));
    kids.push(row('Motor', pick, '', 'A motor of the parts library: brushed DC, synchronous (PMSM), BLDC, induction, vibration (ERM, LRA) or ultrasonic'));
    const op = (ui.info?.motors || []).find((m) => m.id === p.motor)?.operating;
    if (op) {
      kids.push(row(`At ${op.name}`, num(() => p.operating ?? op.default, (v) => { p.operating = v ?? undefined; }), op.unit,
        'The operating point the plant is identified at: the full model runs there steadily, its command is stepped a little and a second-order model fitted (a few seconds the first time)'),
      row('Load', num(() => p.load ?? 0, (v) => { p.load = v || undefined; }), 'N·m', 'The load torque at that operating point'));
    }
    kids.push(
      note('Its speed loop as the plant (an LRA: its travel): the PMSM with id = 0 and the q voltage in, the ultrasonic motor about its working frequency, a DC or vibration motor exactly. A BLDC (six-step, volts in) or induction motor (V/f, Hz in) is identified from its full model at the operating point, commutation and slip included. Its supply is the command\'s limit unless the test sets one.'));
  } else if (p.actuator !== undefined) {
    const acts = Object.fromEntries((ui.info?.actuators || []).map((a) => [a.id, a.name]));
    kids.push(row('Actuator', select(acts, p.actuator, (v) => { p.actuator = v; }), '', 'A DC motor made from its stall torque, stall current, no-load speed and voltage'),
      note('Its supply voltage is the command\'s limit unless the test sets one.'));
  } else if ((p.kind || 'template') === 'template') {
    kids.push(row('Template', select(templates, p.template, (v) => { p.template = v; p.parameters = {}; side(); })));
    for (const f of template?.parameters || []) {
      kids.push(row(f.title, num(() => p.parameters?.[f.name] ?? f.default, (v) => { p.parameters = { ...(p.parameters || {}), [f.name]: v ?? f.default }; }), f.unit));
    }
  } else if (p.kind === 'tf') {
    kids.push(row('Numerator', h('input', { value: listText(p.num), oninput: (e) => { p.num = parseList(e.target.value); changed(); } }), '', 'Coefficients of s, highest power first'),
      row('Denominator', h('input', { value: listText(p.den), oninput: (e) => { p.den = parseList(e.target.value); changed(); } }), '', 'Coefficients of s, highest power first'),
      note('G(s) = num(s) / den(s): "1" over "1, 3, 2" is 1 / (s² + 3s + 2).'));
  } else {
    for (const k of ['A', 'B', 'C', 'D']) {
      kids.push(row(k, h('textarea', { value: listText(p[k]), oninput: (e) => { p[k] = parseMatrix(e.target.value); changed(); } }), '', 'A row a line, numbers by commas'));
    }
    kids.push(note('One input and one output: B a column, C a row, D one number.'));
  }
  if (p.actuator === undefined && p.motor === undefined) kids.push(row('Output unit', h('input', { value: p.unit ?? '', placeholder: template?.unit || '', oninput: (e) => { p.unit = e.target.value; changed(); } }), '', 'The unit of the output (and of the reference)'));
  kids.push(
    group('Sampling'),
    row('Ts', num(() => d.sample_time, (v) => { d.sample_time = v; }, { min: 1e-6 }), 's', 'The controller runs once every Ts'),
    row('Discrete by', select({ zoh: 'zero-order hold', tustin: 'Tustin (bilinear)' }, d.method || 'zoh', (v) => { d.method = v; })),
    group('Controller'),
    row('Kind', select(KINDS, c.kind, (v) => {
      d.controller = v === 'pid' ? { kind: 'pid', kp: 1, ki: 0, kd: 0, N: 10, b: 1 }
        : v === 'place' ? { kind: 'place', poles: ['-10+5j', '-10-5j'], estimator: { process: 1, measurement: 0.01 } }
          : { kind: v, q: [], r: 1, ...(v === 'lqi' ? { qi: 1 } : {}), estimator: { process: 1, measurement: 0.01 } };
      side();
    })),
  );
  const n = ui.result?.plant?.continuous?.A?.length || 0;
  const names = ui.result?.discrete?.states || [];
  if (c.kind === 'pid') {
    kids.push(row('Tuning', select({ '': 'by hand', aggressive: 'IMC, aggressive', moderate: 'IMC, moderate', conservative: 'IMC, conservative' }, c.tune || '',
      (v) => { if (v) c.tune = v; else delete c.tune; side(); }), '', 'IMC: the gains from a first order plus dead time fit of the plant\'s step (needs a stable plant)'));
    for (const [k, label, unit, title] of [['kp', 'Kp', '', 'Proportional gain'], ['ki', 'Ki', '1/s', 'Integral gain'], ['kd', 'Kd', 's', 'Derivative gain'],
      ['N', 'N', '', 'Derivative filter: Td/N is its time constant'], ['b', 'Setpoint weight b', '', 'The proportional part acts on b·r − y: 1 the plain error, below 1 less overshoot on a reference step']]) {
      const tuned = c.tune && ['kp', 'ki', 'kd'].includes(k);
      kids.push(row(label, num(() => (tuned ? round(ui.result?.tuned?.[k]) : c[k]), (v) => { c[k] = v ?? 0; }, { disabled: tuned, 'data-tuned': tuned ? k : null }), unit, title));
    }
    kids.push(note('u = Kp(b·r − y) + Ki∫(r − y) − Kd·dy/dt filtered. The derivative acts on the measurement, so a reference step does not kick it. The integral holds while the command is at a limit.'));
  } else {
    if (c.kind !== 'place') {
      for (let i = 0; i < n; i++) {
        kids.push(row(`Q ${names[i] || `x${i + 1}`}`, num(() => c.q?.[i] ?? 1, (v) => { c.q = Array.from({ length: n }, (_, j) => (j === i ? v ?? 0 : c.q?.[j] ?? 1)); }, { min: 0 }), '', 'How much a deviation of this state costs'));
      }
      if (c.kind === 'lqi') kids.push(row('Q integral', num(() => c.qi ?? 1, (v) => { c.qi = v ?? 0; }, { min: 0 }), '', 'How much the integral of the error costs: more is a faster return to the reference'));
      kids.push(row('R', num(() => c.r ?? 1, (v) => { c.r = v ?? 1; }, { min: 0 }), '', 'How much the command costs: more is a gentler command'));
    } else {
      kids.push(row('Poles', h('input', { value: (c.poles || []).join(', '), oninput: (e) => { c.poles = e.target.value.split(',').map((s) => s.trim()).filter(Boolean); changed(); } }), '1/s',
        `${n || 'One a state'} poles of the closed loop in the s plane (complex ones in pairs: -10+5j, -10-5j); they are mapped to z = e^(s·Ts)`));
    }
    const est = c.estimator || (c.estimator = { process: 1, measurement: 0.01 });
    kids.push(group('Estimator (Kalman)'),
      row('Process noise', num(() => est.process, (v) => { est.process = v; }, { min: 0 }), '', 'The variance of the noise driving each state'),
      row('Measurement noise', num(() => est.measurement, (v) => { est.measurement = v; }, { min: 0 }), '', 'The variance of the measurement\'s noise: more trusts the model more'),
      note('The controller only measures the output: a steady-state Kalman filter estimates the other states from it and the command.'));
  }
  kids.push(...sensorSide());
  kids.push(
    group('Test'),
    row('Duration', num(() => t.duration, (v) => { t.duration = v; }, { min: 0 }), 's'),
    row('Reference step', num(() => t.reference, (v) => { t.reference = v ?? 0; }), ui.result?.plant?.unit || ''),
    row('Load step', num(() => t.disturbance, (v) => { t.disturbance = v ?? 0; }), '', 'Added to the plant\'s input, in the command\'s unit'),
    row('Load at', num(() => t.disturbance_at, (v) => { t.disturbance_at = v ?? 0; }), 's'),
    row('Noise', num(() => t.noise, (v) => { t.noise = v ?? 0; }, { min: 0 }), '', 'The standard deviation of the measurement noise'),
    row('Command min', num(() => t.limits?.[0], (v) => { t.limits = [v, t.limits?.[1] ?? null]; }), '', 'The command saturates here: empty for no limit'),
    row('Command max', num(() => t.limits?.[1], (v) => { t.limits = [t.limits?.[0] ?? null, v]; }), ''),
    group('Notes'),
    h('div', { class: 'ct-row', style: 'grid-template-columns: 1fr' }, h('textarea', { value: d.text || '', placeholder: 'What it is for, where the numbers come from', oninput: (e) => { d.text = e.target.value; ui.dirty = true; state(); } })),
  );
  $('ct-side').replaceChildren(...kids);
  state();
  clearTimeout(ui.timer);
  ui.timer = setTimeout(compute, 0);
}

// the encoder between the plant and the controller (encoders.py)
const ENCODER_FIELDS = {
  ppr: ['lines a turn', '', 'Lines (pulses) a revolution of the encoder disc, per channel'],
  decoding: ['decoding', '×', 'Edges counted a line: 1 (A rising), 2 (A both) or 4 (A and B both, a timer in encoder mode)'],
  index: ['index Z', '', '1: an index pulse once a turn'],
  linear: ['linear scale', '', '1: a linear scale, the input a position in metres'],
  pitch: ['pitch', 'm', 'A linear scale\'s line pitch'],
  pole_pairs: ['pole pairs', '', 'Electrical turns a mechanical turn'],
  bits: ['bits', '', 'The single-turn word'],
  multiturn_bits: ['turn counter bits', '', '0: single turn'],
  latency: ['latency', 's', 'How old the reading is when the controller gets it (the transfer time)'],
  periods: ['periods a turn', '', 'Sin/cos periods a revolution'],
  adc_bits: ['ADC bits', '', 'The converter that reads sin and cos'],
  amplitude: ['amplitude', 'V', 'Of sin and cos'],
  offset: ['offset', 'V', 'On the sin signal'],
  gain_mismatch: ['gain mismatch', '', 'sin amplitude / cos amplitude − 1'],
  phase_error: ['phase error', 'rad', 'cos is not quite 90° from sin'],
  gear_ratio: ['gear ratio', ':1', 'The encoder on the motor behind a gearbox: its turns an output turn'],
  eccentricity: ['eccentricity', 'rad', 'A once-a-turn error of a disc or magnet off centre'],
  noise: ['noise', 'V', 'On the analog signals (sin/cos)'],
};

function sensorSide() {
  const d = ui.doc;
  const E = ui.info?.encoders;
  if (!E) return [];
  const sn = d.sensor || {};
  const choice = sn.preset ? `preset:${sn.preset}` : sn.kind ? `kind:${sn.kind}` : '';
  const options = { '': 'none: the controller reads the output exactly' };
  for (const [key, p] of Object.entries(E.presets)) options[`preset:${key}`] = p.name;
  for (const [key, k] of Object.entries(E.kinds)) options[`kind:${key}`] = `Your own: ${k.title}`;
  const out = [group('Encoder'),
    row('Encoder', select(options, choice, (v) => {
      if (!v) delete d.sensor;
      else {
        const [what, key] = v.split(':');
        d.sensor = { [what === 'preset' ? 'preset' : 'kind']: key, speed: (E.presets[key]?.kind || key) === 'absolute' || ['sincos', 'resolver'].includes(E.presets[key]?.kind || key) ? 'pll' : 'period' };
      }
      side();
    }), '', 'What measures the output: the controller then gets the encoder\'s reading (a position) or its speed estimate (a speed output)')];
  if (!choice) return out;
  const kind = sn.preset ? E.presets[sn.preset].kind : sn.kind;
  const base = { ...E.kinds[kind].parameters, ...E.common, ...(sn.preset ? E.presets[sn.preset] : {}) };
  if (sn.preset) out.push(note(`${E.presets[sn.preset].note}.`));
  const analog = ['sincos', 'resolver'].includes(kind);
  const isLinear = Number(sn.linear ?? base.linear) === 1;
  const shown = [...Object.keys(E.kinds[kind].parameters), ...Object.keys(E.common)]
    .filter((key) => !(key === 'pitch' && !isLinear) && !(key === 'noise' && !analog) && !(key === 'index' && isLinear));
  for (const key of shown) {
    const [label, unit, title] = ENCODER_FIELDS[key] || [key, '', ''];
    out.push(row(label, num(() => sn[key] ?? base[key], (v) => { if (v == null) delete sn[key]; else sn[key] = v; if (key === 'linear') side(); }), unit, title));
  }
  const p = d.plant;
  if (p.kind === 'tf' || p.kind === 'ss') {
    out.push(row('Output is', select({ position: 'a position (the encoder reads it)', speed: 'a speed (the encoder reads its integral)' }, p.measures || 'position',
      (v) => { p.measures = v; })));
  }
  out.push(row('Speed by', select(E.speeds, sn.speed || 'difference', (v) => { sn.speed = v; side(); }), '', 'How the speed comes from the position, once a sample'));
  if (sn.speed === 'filtered') out.push(row('filter τ', num(() => sn.tau ?? 0.005, (v) => { sn.tau = v ?? 0.005; }, { min: 0 }), 's'));
  if (sn.speed === 'pll') out.push(row('PLL bandwidth', num(() => sn.bandwidth ?? 200, (v) => { sn.bandwidth = v ?? 200; }, { min: 0 }), 'rad/s', 'How fast the observer follows: higher is less lag and more noise'));
  if (sn.speed === 'period') out.push(row('no edge after', num(() => sn.timeout ?? 0.05, (v) => { sn.timeout = v ?? 0.05; }, { min: 0 }), 's', 'Without an edge for this long the speed reads 0'));
  const n = note('');
  n.id = 'ct-encoder-note';
  out.push(n);
  return out;
}

function encoderNote() {
  const n = $('ct-encoder-note');
  const info = ui.result?.step?.sensor;
  if (n) n.textContent = info ? `${fmt(info.counts)} counts a ${info.linear ? 'metre' : 'turn'}, ${fmt(info.resolution)} ${info.linear ? 'm' : 'rad'} a count. The controller reads ${info.measures === 'speed' ? 'the speed estimate' : 'the measured position'}.` : '';
}

const round = (v) => (v == null ? '' : Number(v.toPrecision(5)));

function changed(now = false) {
  ui.dirty = true;
  state();
  clearTimeout(ui.timer);
  ui.timer = setTimeout(compute, now ? 0 : 250);
}

function state() {
  $('ct-state').textContent = (ui.id ? (ui.mine ? '' : 'example: Save makes your copy · ') : 'not saved · ') + (ui.dirty && ui.id ? 'changed' : '');
  $('ct-delete').disabled = !ui.id || !ui.mine;
}

async function compute() {
  const ticket = ++ui.busy;
  try {
    const result = await api('control/compute', { doc: ui.doc });
    if (ticket !== ui.busy) return;
    const first = !ui.result || ui.result.plant.continuous.A.length !== result.plant.continuous.A.length || (ui.doc.controller.tune && !ui.result?.tuned);
    ui.result = result;
    ui.error = '';
    if (first) side();
    for (const input of document.querySelectorAll('#ct-side [data-tuned]')) input.value = round(result.tuned?.[input.dataset.tuned]);
    encoderNote();
    draw();
  } catch (error) {
    if (ticket !== ui.busy) return;
    ui.error = error.message.replace(/^(Control|Value)Error: /, '');
    draw();
  }
}

// -- plots --------------------------------------------------------------------------------------------------------------
const css = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
const colors = () => ({ text: css('--text'), muted: css('--muted'), line: css('--line'), y: css('--accent2') || '#3fa7d6', u: css('--accent') || '#e3a12f', err: css('--err'), ok: css('--ok'), bg: css('--panel') });

function canvas(id) {
  const c = $(id);
  const box = c.getBoundingClientRect();
  const dpr = window.devicePixelRatio || 1;
  const w = Math.max(10, Math.round(box.width)), hh = Math.max(10, Math.round(box.height));
  if (c.width !== w * dpr || c.height !== hh * dpr) { c.width = w * dpr; c.height = hh * dpr; }
  const g = c.getContext('2d');
  g.setTransform(dpr, 0, 0, dpr, 0, 0);
  g.clearRect(0, 0, w, hh);
  return { g, w, h: hh, c };
}

function nice(lo, hi, count = 5) {
  if (!(hi > lo)) { const m = Math.abs(lo) || 1; lo -= m * 0.5; hi += m * 0.5; }
  const span = hi - lo;
  const step0 = span / count;
  const mag = 10 ** Math.floor(Math.log10(step0));
  const step = [1, 2, 2.5, 5, 10].map((k) => k * mag).find((s) => s >= step0) || mag * 10;
  const a = Math.floor(lo / step) * step, b = Math.ceil(hi / step) * step;
  const ticks = [];
  for (let v = a; v <= b + step * 1e-6; v += step) ticks.push(Math.abs(v) < step * 1e-9 ? 0 : v);
  return { lo: a, hi: b, ticks };
}
const fmt = (v) => (v === 0 ? '0' : Math.abs(v) >= 1e4 || Math.abs(v) < 1e-3 ? v.toExponential(1) : String(Number(v.toPrecision(4))));

/** One plot: axes, grid, series [{x, y, color, dash}], log x when logx. Returns the mapping for the hover layer. */
function plot(target, { series, logx = false, ylabel = '', xlabel = '', box, ylo, yhi, marks = [] }) {
  const { g, w, h: hh } = target;
  const k = colors();
  const area = box || { x: 44, y: 6, w: w - 54, h: hh - 28 };
  const xs = series.flatMap((s) => s.x), ys = series.flatMap((s) => s.y).filter(Number.isFinite);
  if (!xs.length) return null;
  const xlo0 = Math.min(...xs), xhi0 = Math.max(...xs);
  const X = logx ? { lo: Math.log10(xlo0), hi: Math.log10(xhi0) } : nice(xlo0, xhi0, Math.max(2, Math.floor(area.w / 70)));
  if (!logx) { X.lo = xlo0; X.hi = xhi0 > xlo0 ? xhi0 : xlo0 + 1; }
  const Y = nice(ylo ?? Math.min(...ys), yhi ?? Math.max(...ys), Math.max(2, Math.floor(area.h / 40)));
  const px = (x) => area.x + ((logx ? Math.log10(x) : x) - X.lo) / (X.hi - X.lo) * area.w;
  const py = (y) => area.y + area.h - (y - Y.lo) / (Y.hi - Y.lo) * area.h;
  g.font = '10px ui-monospace, monospace';
  g.lineWidth = 1;
  g.strokeStyle = k.line; g.fillStyle = k.muted;
  g.textAlign = 'right'; g.textBaseline = 'middle';
  for (const v of Y.ticks) {
    const yy = Math.round(py(v)) + 0.5;
    g.globalAlpha = v === 0 ? 1 : 0.5; g.beginPath(); g.moveTo(area.x, yy); g.lineTo(area.x + area.w, yy); g.stroke(); g.globalAlpha = 1;
    g.fillText(fmt(v), area.x - 4, yy);
  }
  g.textAlign = 'center'; g.textBaseline = 'top';
  const xt = logx
    ? Array.from({ length: Math.floor(X.hi) - Math.ceil(X.lo) + 1 }, (_, i) => 10 ** (Math.ceil(X.lo) + i))
    : nice(X.lo, X.hi, Math.max(2, Math.floor(area.w / 70))).ticks.filter((v) => v >= X.lo - 1e-12 && v <= X.hi + 1e-12);
  for (const v of xt) {
    const xx = Math.round(px(v)) + 0.5;
    g.globalAlpha = 0.5; g.beginPath(); g.moveTo(xx, area.y); g.lineTo(xx, area.y + area.h); g.stroke(); g.globalAlpha = 1;
    if (!box || box.labels !== false) g.fillText(fmt(v), xx, area.y + area.h + 3);
  }
  if (xlabel) { g.textAlign = 'right'; g.fillText(xlabel, area.x + area.w, area.y + area.h + 14); }
  if (ylabel) { g.save(); g.translate(10, area.y + area.h / 2); g.rotate(-Math.PI / 2); g.textAlign = 'center'; g.fillText(ylabel, 0, -6); g.restore(); }
  g.save(); g.beginPath(); g.rect(area.x, area.y, area.w, area.h); g.clip();
  for (const m of marks) {
    g.strokeStyle = m.color || k.muted; g.setLineDash([3, 3]); g.beginPath();
    if (m.x != null) { g.moveTo(px(m.x), area.y); g.lineTo(px(m.x), area.y + area.h); } else { g.moveTo(area.x, py(m.y)); g.lineTo(area.x + area.w, py(m.y)); }
    g.stroke(); g.setLineDash([]);
  }
  for (const s of series) {
    g.strokeStyle = s.color; g.lineWidth = s.thin ? 1.25 : 2; g.setLineDash(s.dash ? [5, 4] : []);
    g.beginPath();
    s.x.forEach((x, i) => { const a = px(x), b = py(s.y[i]); if (i) g.lineTo(a, b); else g.moveTo(a, b); });
    g.stroke();
  }
  g.restore(); g.setLineDash([]);
  return { area, px, py, X, Y, logx, series };
}

function legend(id, items) {
  $(id).replaceChildren(...items.map(([label, color, dash]) => h('span', {}, h('i', { class: dash ? 'dash' : '', style: `background:${color};color:${color}` }), label)));
}

function hover(id, maps, text) {
  const c = $(id);
  c.onmousemove = (e) => {
    const box = c.getBoundingClientRect();
    const x = e.clientX - box.left;
    const map = maps.find((m) => m && e.clientY - box.top >= m.area.y - 4 && e.clientY - box.top <= m.area.y + m.area.h + 4) || maps.find(Boolean);
    if (!map || x < map.area.x || x > map.area.x + map.area.w) { $('ct-tip').classList.add('hidden'); return; }
    const xs = map.series[0].x;
    let best = 0, dist = Infinity;
    xs.forEach((v, i) => { const d = Math.abs(map.px(v) - x); if (d < dist) { dist = d; best = i; } });
    draw.cursor = { id, i: best };
    const tip = $('ct-tip');
    tip.textContent = text(best);
    tip.classList.remove('hidden');
    tip.style.left = `${Math.min(window.innerWidth - tip.offsetWidth - 8, e.clientX + 14)}px`;
    tip.style.top = `${e.clientY + 14}px`;
    redrawCursor();
  };
  c.onmouseleave = () => { $('ct-tip').classList.add('hidden'); draw.cursor = null; redrawCursor(); };
}

function redrawCursor() {
  cancelAnimationFrame(redrawCursor.frame);
  redrawCursor.frame = requestAnimationFrame(() => draw(true));
}

function cursorLine(target, map, id) {
  if (!map || draw.cursor?.id !== id) return;
  const k = colors();
  const { g } = target;
  const i = draw.cursor.i;
  const xx = map.px(map.series[0].x[i]);
  g.strokeStyle = k.muted; g.lineWidth = 1; g.beginPath(); g.moveTo(xx, map.area.y); g.lineTo(xx, map.area.y + map.area.h); g.stroke();
  for (const s of map.series) {
    if (!Number.isFinite(s.y[i])) continue;
    g.fillStyle = s.color; g.strokeStyle = k.bg; g.lineWidth = 2;
    g.beginPath(); g.arc(map.px(s.x[i]), map.py(s.y[i]), 4, 0, Math.PI * 2); g.fill(); g.stroke();
  }
}

function message(target, text, color) {
  const { g, w, h: hh } = target;
  g.fillStyle = color; g.font = '12px system-ui, sans-serif'; g.textAlign = 'center'; g.textBaseline = 'middle';
  g.fillText(text, w / 2, hh / 2);
}

function draw(cursorOnly = false) {
  if (!$('ws-control').classList.contains('active')) return;
  const k = colors();
  const r = ui.result;
  const targets = ['ct-step', 'ct-u', 'ct-bode', 'ct-poles'].map(canvas);
  if (ui.error || !r) {
    for (const t of targets) message(t, ui.error || 'Computing…', ui.error ? k.err : k.muted);
    if (!cursorOnly) report();
    return;
  }
  const unit = r.plant.unit ? ` (${r.plant.unit})` : '';
  const rows = r.step.rows;
  const t = rows.map((x) => x[0]);
  const dAt = Number(ui.doc.test?.disturbance) ? Number(ui.doc.test.disturbance_at) : null;
  const sensed = Boolean(r.step.sensor);
  const mColor = css('--firmware') || '#8e5bd6';
  const stepSeries = [{ x: t, y: rows.map((x) => x[1]), color: k.muted, dash: true }, { x: t, y: rows.map((x) => x[2]), color: k.y }];
  if (sensed) stepSeries.push({ x: t, y: rows.map((x) => x[5]), color: mColor, thin: true });
  const stepMap = plot(targets[0], { series: stepSeries, xlabel: 's', marks: dAt != null ? [{ x: dAt }] : [] });
  legend('ct-step-legend', [['reference', k.muted, true], [`output${unit}`, k.y], ...(sensed ? [['encoder', mColor]] : [])]);
  cursorLine(targets[0], stepMap, 'ct-step');
  const lim = (ui.doc.test?.limits || []).filter((v) => v != null && v !== '');
  const uMap = plot(targets[1], { series: [{ x: t, y: rows.map((x) => x[3]), color: k.u }], xlabel: 's', marks: lim.map((y) => ({ y, color: k.err })) });
  legend('ct-u-legend', [['command', k.u], ...(lim.length ? [['limit', k.err, true]] : [])]);
  cursorLine(targets[1], uMap, 'ct-u');
  const L = r.loop;
  const hz = L.w;
  const half = (targets[2].h - 46) / 2;
  const magMap = plot(targets[2], { series: [{ x: hz, y: L.mag, color: k.y }], logx: true, box: { x: 44, y: 6, w: targets[2].w - 54, h: half, labels: false }, ylabel: 'dB',
    marks: [{ y: 0 }, ...(L.gain_crossover ? [{ x: L.gain_crossover, color: k.ok }] : [])] });
  const phMap = plot(targets[2], { series: [{ x: hz, y: L.phase, color: k.u }], logx: true, box: { x: 44, y: half + 26, w: targets[2].w - 54, h: half }, ylabel: '°', xlabel: 'rad/s',
    marks: [{ y: -180 }, ...(L.phase_crossover ? [{ x: L.phase_crossover, color: k.err }] : [])] });
  legend('ct-bode-legend', [['gain', k.y], ['phase', k.u],
    [`PM ${L.phase_margin == null ? '—' : `${L.phase_margin.toFixed(1)}°`} · GM ${L.gain_margin_db == null ? '∞' : `${L.gain_margin_db.toFixed(1)} dB`}`, 'transparent']]);
  cursorLine(targets[2], magMap, 'ct-bode'); cursorLine(targets[2], phMap, 'ct-bode');
  poles(targets[3], r, k);
  legend('ct-poles-legend', [['plant ×', k.muted], ['closed loop ○', r.closed.stable ? k.y : k.err]]);
  if (!cursorOnly) {
    hover('ct-step', [stepMap], (i) => `t ${fmt(t[i])} s\nreference ${fmt(rows[i][1])}\noutput ${fmt(rows[i][2])}${r.plant.unit ? ` ${r.plant.unit}` : ''}${sensed ? `\nencoder reads ${fmt(rows[i][5])}` : ''}\ncommand ${fmt(rows[i][3])}`);
    hover('ct-u', [uMap], (i) => `t ${fmt(t[i])} s\ncommand ${fmt(rows[i][3])}${rows[i][4] ? `\nload ${fmt(rows[i][4])}` : ''}`);
    hover('ct-bode', [magMap, phMap], (i) => `ω ${fmt(hz[i])} rad/s (${fmt(hz[i] / 2 / Math.PI)} Hz)\ngain ${L.mag[i].toFixed(2)} dB\nphase ${L.phase[i].toFixed(1)}°`);
    report();
  }
}

function poles(target, r, k) {
  const { g, w, h: hh } = target;
  const size = Math.min(w - 20, hh - 20);
  const pts = [...r.discrete.poles, ...r.closed.poles];
  const reach = Math.max(1.1, ...pts.map(([a, b]) => Math.hypot(a, b) * 1.08));
  const s = size / 2 / reach;
  const cx = w / 2, cy = hh / 2;
  g.strokeStyle = k.line; g.lineWidth = 1;
  g.beginPath(); g.moveTo(cx - reach * s, cy); g.lineTo(cx + reach * s, cy); g.moveTo(cx, cy - reach * s); g.lineTo(cx, cy + reach * s); g.stroke();
  g.strokeStyle = k.muted; g.setLineDash([4, 3]); g.beginPath(); g.arc(cx, cy, s, 0, Math.PI * 2); g.stroke(); g.setLineDash([]);
  g.fillStyle = k.muted; g.font = '10px ui-monospace, monospace'; g.textAlign = 'left'; g.textBaseline = 'bottom';
  g.fillText('1', cx + s + 3, cy - 2); g.fillText('|z| = 1', cx + s * 0.72, cy - s * 0.72 - 2);
  g.lineWidth = 2;
  for (const [a, b] of r.discrete.poles) {
    const x = cx + a * s, y = cy - b * s;
    g.strokeStyle = k.muted; g.beginPath(); g.moveTo(x - 5, y - 5); g.lineTo(x + 5, y + 5); g.moveTo(x + 5, y - 5); g.lineTo(x - 5, y + 5); g.stroke();
  }
  for (const [a, b] of r.closed.poles) {
    const out = Math.hypot(a, b) >= 1;
    g.strokeStyle = out ? k.err : k.y; g.fillStyle = k.bg;
    g.beginPath(); g.arc(cx + a * s, cy - b * s, 5, 0, Math.PI * 2); g.fill(); g.stroke();
  }
  const c = $('ct-poles');
  c.onmousemove = (e) => {
    const box = c.getBoundingClientRect();
    const mx = e.clientX - box.left, my = e.clientY - box.top;
    const all = [...r.discrete.poles.map((p) => ['plant', p]), ...r.closed.poles.map((p) => ['closed loop', p])];
    const hit = all.map(([kind, [a, b]]) => [Math.hypot(cx + a * s - mx, cy - b * s - my), kind, a, b]).sort((x, y) => x[0] - y[0])[0];
    const tip = $('ct-tip');
    if (!hit || hit[0] > 12) { tip.classList.add('hidden'); return; }
    const [, kind, a, b] = hit;
    const mag = Math.hypot(a, b), ang = Math.atan2(b, a);
    const Ts = r.discrete.Ts;
    const sRe = Math.log(Math.max(mag, 1e-300)) / Ts, sIm = ang / Ts;
    const wn = Math.hypot(sRe, sIm), zeta = wn ? -sRe / wn : 1;
    tip.textContent = `${kind}\nz ${fmt(a)}${b >= 0 ? '+' : '−'}${fmt(Math.abs(b))}j  |z| ${mag.toFixed(4)}\ns ${fmt(sRe)}${sIm >= 0 ? '+' : '−'}${fmt(Math.abs(sIm))}j\nωn ${fmt(wn)} rad/s  ζ ${zeta.toFixed(3)}`;
    tip.classList.remove('hidden');
    tip.style.left = `${Math.min(window.innerWidth - tip.offsetWidth - 8, e.clientX + 14)}px`; tip.style.top = `${e.clientY + 14}px`;
  };
  c.onmouseleave = () => $('ct-tip').classList.add('hidden');
}

function table(rows) {
  return h('table', {}, ...rows.filter(Boolean).map(([a, b]) => h('tr', {}, h('td', {}, a), h('td', {}, b))));
}

const matrix = (m) => (m || []).map((r) => (Array.isArray(r) ? r : [r]).map((v) => fmt(Number(v)).padStart(10)).join(' ')).join('\n');

function report() {
  const r = ui.result;
  const cards = [];
  if (ui.error) {
    cards.push(h('div', { class: 'ct-card' }, h('h4', {}, 'The design does not compute'), h('div', { class: 'ct-finding error' }, ui.error)));
  }
  if (r) {
    const m = r.step.metrics;
    const unit = r.plant.unit ? ` ${r.plant.unit}` : '';
    const s = (v, u = ' s') => (v == null ? '—' : `${fmt(v)}${u}`);
    cards.push(h('div', { class: 'ct-card' }, h('h4', {}, 'Step'), table([
      ['Rise time 10–90 %', s(m.rise_time)], ['Settling time 2 %', s(m.settling_time)], ['Overshoot', m.overshoot == null ? '—' : `${m.overshoot.toFixed(1)} %`],
      ['Error at the end', s(m.steady_error, unit)], m.disturbance_peak != null && ['Load step: largest error', s(m.disturbance_peak, unit)],
      ['Largest command', s(m.peak_u, '')], ['At a limit', `${(r.step.saturated * 100).toFixed(0)} % of the time`]])));
    const L = r.loop;
    cards.push(h('div', { class: 'ct-card' }, h('h4', {}, 'Stability'), table([
      ['Closed loop', r.closed.stable ? 'stable' : 'UNSTABLE'],
      ['Phase margin', L.phase_margin == null ? '— (the gain never crosses 0 dB)' : `${L.phase_margin.toFixed(1)}° at ${fmt(L.gain_crossover)} rad/s`],
      ['Gain margin', L.gain_margin_db == null ? '∞ (the phase never reaches −180°)' : `${L.gain_margin_db.toFixed(1)} dB at ${fmt(L.phase_crossover)} rad/s`],
      ['Plant', `${r.plant.stable ? 'stable' : 'not stable'} · ${r.plant.controllable ? 'controllable' : 'NOT controllable'} · ${r.plant.observable ? 'observable' : 'NOT observable'}`],
      r.plant.dead_time ? ['Dead time', `${fmt(r.plant.dead_time)} s`] : null,
      r.plant.from ? [ui.doc.plant?.motor ? 'From the motor' : 'From the actuator', r.plant.from] : null,
      r.plant.identified ? ['Identified', `at ${r.plant.identified.command} ${fmt(r.plant.identified.operating)}, ${fmt(r.plant.identified.load)} N·m: ${(r.plant.identified.speed * 60 / (2 * Math.PI)).toFixed(0)} rpm, fit ${(r.plant.identified.error * 100).toFixed(1)} %`] : null])));
    const g = r.controller.gains;
    const gainRows = Object.entries(g).filter(([, v]) => typeof v === 'number').map(([k2, v]) => [k2, fmt(v)]);
    if (r.tuned) gainRows.push(['IMC fit K, τ, θ', `${fmt(r.tuned.K)}, ${fmt(r.tuned.tau)} s, ${fmt(r.tuned.theta)} s`], ['IMC λ', `${fmt(r.tuned.lambda)} s`]);
    const kids = [h('h4', {}, `${KINDS[r.controller.kind]} every ${fmt(r.controller.Ts)} s`), table(gainRows)];
    if (g.K) kids.push(h('pre', {}, `K  = ${matrix(g.K)}`));
    if (g.L) kids.push(h('pre', {}, `L  =\n${matrix(g.L)}`));
    cards.push(h('div', { class: 'ct-card' }, ...kids));
    cards.push(h('div', { class: 'ct-card' }, h('h4', {}, `Plant, discrete (${ui.doc.method === 'tustin' ? 'Tustin' : 'zero-order hold'})`),
      h('pre', {}, `states: ${r.discrete.states.join(', ')}\nAd =\n${matrix(r.discrete.A)}\nBd =\n${matrix(r.discrete.B)}\nC  = ${matrix(r.discrete.C)}`)));
    const sn = r.step.sensor;
    if (sn) {
      const E = ui.info?.encoders;
      cards.push(h('div', { class: 'ct-card' }, h('h4', {}, `Encoder: ${sn.name || E?.kinds?.[sn.kind]?.title || sn.kind}`), table([
        ['Counts', `${fmt(sn.counts)} a ${sn.linear ? 'metre' : 'turn'}`], ['Resolution', `${fmt(sn.resolution)} ${sn.linear ? 'm' : 'rad'}`],
        ['The controller reads', sn.measures === 'speed' ? `the speed, by ${E?.speeds?.[sn.speed] || sn.speed}` : 'the measured position'],
        ['Reading − true (rms)', `${fmt(sn.error_rms)}${unit}`]])));
    }
    const findings = r.findings.length ? r.findings : [{ level: 'ok', message: 'nothing to remark' }];
    cards.push(h('div', { class: 'ct-card' }, h('h4', {}, 'Checks'), ...findings.map((f) => h('div', { class: `ct-finding ${f.level}` }, h('b', {}, f.level), f.message))));
  }
  $('ct-report').replaceChildren(...cards);
}

// -- files ----------------------------------------------------------------------------------------------------------------
async function load(info) {
  ui.info = info || await api('controls');
  const sel = $('ct-design');
  const mine = ui.info.designs.filter((d) => d.mine), others = ui.info.designs.filter((d) => !d.mine);
  sel.replaceChildren(h('option', { value: '' }, ui.id ? '— a new design —' : '— new (not saved) —'),
    ...[['Mine', mine], ['Examples', others]].filter(([, l]) => l.length).map(([label, list]) => h('optgroup', { label },
      ...list.map((d) => h('option', { value: d.id, selected: d.id === ui.id }, `${d.name}${d.error ? ' (broken)' : ''}`)))));
  sel.value = ui.id;
}

async function openDesign(id) {
  if (!id) { ui.doc = newDoc(); ui.id = ''; ui.mine = true; ui.result = null; ui.dirty = false; side(); return load(ui.info); }
  try {
    const r = await api(`control?id=${encodeURIComponent(id)}`);
    ui.doc = { ...newDoc(), ...r.doc, test: { ...newDoc().test, ...(r.doc.test || {}) } };
    ui.id = id; ui.mine = r.mine; ui.result = null; ui.dirty = false;
    localStorage.setItem('embeddynControlDesign', id);
    side();
    load(ui.info);
  } catch (error) { toast(error.message, true); }
}

async function save() {
  try {
    if (!ui.mine && ui.id === ui.doc.id) ui.doc.id = `${ui.doc.id}_mine`;
    const r = await api('control/save', { doc: ui.doc });
    ui.id = r.id; ui.mine = true; ui.dirty = false;
    localStorage.setItem('embeddynControlDesign', r.id);
    await load(r);
    side();
    await partsChanged();
    await refreshNodes(r.id);
    toast(`Saved ${r.saved}`);
    return true;
  } catch (error) { toast(error.message, true); return false; }
}

async function partsChanged() {
  try {
    const info = await api('state');
    lab.parts = info.parts;
    lab.partsById = Object.fromEntries(info.parts.map((p) => [p.id, p]));
    document.dispatchEvent(new CustomEvent('parts-changed'));
  } catch { /* the list follows on the next start */ }
}

// the parts already on the schematic take the saved matrices
async function refreshNodes(id) {
  const ids = [`control_${id}`, `controlplant_${id}`];
  const nodes = (lab.graph?.nodes || []).filter((n) => ids.includes(n.spec?.options?.control));
  for (const n of nodes) {
    const part = lab.partsById?.[n.spec.options.control];
    if (part) n.spec.options.parameters = { ...part.template.options.parameters };
  }
  if (nodes.length) { markDirty(); emit('graph-changed'); toast(`${nodes.map((n) => n.id).join(', ')} now ${nodes.length > 1 ? 'have' : 'has'} the saved design`); }
}

async function toSchematic() {
  if (!lab.graph) return toast('Open or create a project first', true);
  if ((ui.dirty || !ui.id || !ui.mine) && !await save()) return;
  try {
    const { addPart, connect } = await import('./ops.js');
    const nodes = lab.graph.nodes || [];
    const x0 = nodes.length ? Math.min(...nodes.map((n) => n.x)) : 200, y0 = nodes.length ? Math.max(...nodes.map((n) => n.y)) + 180 : 80;
    const slider = await addPart('slider', x0, y0);
    const ctrl = await addPart(`control_${ui.id}`, x0 + 220, y0);
    const plant = await addPart(`controlplant_${ui.id}`, x0 + 480, y0);
    const out = (n) => n.ports.find((p) => p.direction === 'out')?.name;
    connect({ node: slider.id, port: out(slider) }, { node: ctrl.id, port: 'reference' });
    connect({ node: ctrl.id, port: 'command' }, { node: plant.id, port: 'input' });
    const sn = ui.doc.sensor;
    if (sn && (sn.preset || sn.kind)) {          // the encoder between: the plant's output in, its reading to the controller
      const speed = ui.result?.step?.sensor?.measures === 'speed';
      const enc = await addPart(sn.preset ? `encoder_${sn.preset}` : 'encoder', x0 + 480, y0 + 170);
      const { speed: method, preset, kind, ...rest } = sn;
      enc.spec.options.parameters = { ...(enc.spec.options.parameters || {}), ...(preset ? { preset } : { kind }), ...rest,
        speed_method: method || 'difference', period: ui.doc.sample_time, integrate: speed ? 1 : 0 };
      connect({ node: plant.id, port: 'output' }, { node: enc.id, port: speed ? 'speed' : 'angle' });
      connect({ node: enc.id, port: speed ? 'speed_estimate' : 'position' }, { node: ctrl.id, port: 'measured' });
    } else {
      connect({ node: plant.id, port: 'output' }, { node: ctrl.id, port: 'measured' });
    }
    markDirty();
    emit('graph-changed');
    document.dispatchEvent(new CustomEvent('catalog:added', { detail: ctrl.id }));
    const back = (lab.graph.nodes || []).find((n) => n.id.startsWith('encoder') && lab.graph.wires.some((w) => w.source.node === n.id && w.target.node === ctrl.id));
    toast(`${slider.id} → ${ctrl.id} → ${plant.id}, its output back to the controller${back ? ` through ${back.id}` : ''}: run the project and move the slider`);
  } catch (error) { toast(error.message, true); }
}

const LANGUAGES = { rust: ['Rust', '.rs', 'text/x-rust'], typescript: ['TypeScript', '.ts', 'text/typescript'], c: ['C', '.h', 'text/x-c'] };

function code() {
  if (!ui.result) return toast(ui.error || 'Nothing computed yet', true);
  const base = (ui.doc.id || 'controller').replace(/[^a-z0-9_]/gi, '_');
  let lang = localStorage.getItem('embeddynControlLanguage') || 'rust';
  if (!LANGUAGES[lang]) lang = 'rust';
  const pre = h('pre', {});
  const note = h('p', { class: 'muted small' });
  const download = h('button', { class: 'primary' });
  const show = () => {
    const [title, ext] = LANGUAGES[lang];
    pre.textContent = ui.result.code[lang];
    download.textContent = `Save ${base}${ext}`;
    note.textContent = {
      rust: 'A module with no allocation that uses only core (it works in no_std firmware): `let mut c = Controller::new();` then `c.step(reference, measurement)` every sample. f32.',
      typescript: 'An ES module with one class: `const c = new Controller();` then `c.step(reference, measurement)` every sample. Doubles, so it reproduces the step test here exactly.',
      c: 'A C99 header with no allocation: `struct … s; …_reset(&s);` then `…_step(&s, reference, measurement)` every sample. Floats.',
    }[lang] + ` Every ${fmt(ui.result.controller.Ts)} s. The same matrices run the step test here and the controller part of the schematic.`
      + (ui.doc.sensor ? ' Below it, the encoder\'s side: its position from the counter, hall levels, word or sin/cos, and the speed estimate the step test used.' : '');
    for (const b of tabs.children) b.classList.toggle('primary', b.dataset.lang === lang);
    void title;
  };
  const tabs = h('div', { style: 'display:flex;gap:6px;margin-bottom:6px' }, ...Object.entries(LANGUAGES).map(([key, [title]]) =>
    h('button', { 'data-lang': key, onclick: () => { lang = key; localStorage.setItem('embeddynControlLanguage', key); show(); } }, title)));
  download.onclick = () => {
    const [, ext, mime] = LANGUAGES[lang];
    const a = h('a', { href: URL.createObjectURL(new Blob([ui.result.code[lang]], { type: mime })), download: base + ext });
    a.click(); URL.revokeObjectURL(a.href);
  };
  const copy = h('button', { onclick: async () => { await navigator.clipboard.writeText(ui.result.code[lang]); toast('Copied'); } }, 'Copy');
  showModal(`Code: ${ui.doc.name || ui.doc.id}`, h('div', { class: 'ct-code' }, tabs, note, pre,
    h('div', { style: 'display:flex;gap:8px;justify-content:flex-end;margin-top:8px' }, copy, download)));
  show();
}

async function remove() {
  if (!ui.id || !ui.mine) return;
  if (!await askSure(`Delete the design ${ui.doc.name || ui.id}? Its file goes, and its parts leave the library.`)) return;
  try {
    const r = await api('control/delete', { id: ui.id });
    ui.info = r;
    await partsChanged();
    openDesign('');
    toast(`Deleted ${r.deleted}`);
  } catch (error) { toast(error.message, true); }
}

async function open() {
  if (ui.opened) { draw(); return; }
  ui.opened = true;
  try { await load(); } catch (error) { toast(error.message, true); }
  const last = localStorage.getItem('embeddynControlDesign');
  const first = ui.info?.designs?.find((d) => d.id === last) || ui.info?.designs?.find((d) => !d.error);
  await openDesign(first?.id || '');
}

function init() {
  $('ct-design').onchange = (e) => openDesign(e.target.value);
  $('ct-new').onclick = () => openDesign('');
  $('ct-save').onclick = save;
  $('ct-delete').onclick = remove;
  $('ct-code').onclick = code;
  $('ct-schematic').onclick = toSchematic;
  document.addEventListener('workspace', (e) => { if (e.detail === 'control') open(); });
  window.addEventListener('resize', () => draw());
  new ResizeObserver(() => draw()).observe(document.querySelector('#ws-control .ct-main'));
  if ($('ws-control').classList.contains('active')) open();
}

init();
