// The breadboard as a running circuit: the board goes to ngspice on the server (livecircuit.py), which answers step after
// step with the voltage of every net, the current into every pin, and what got too hot. This module keeps that loop going,
// knows the controls (buttons, knobs), shares the currents out over the jumpers and reads the bench instruments.
// breadboard.js owns the document; both its views show what is kept here.
import { api, log, toast } from './store.js';

export const bench = {
  on: false, paused: false, rate: 1, time: 0, real: 0,    // real: the share of the wanted speed that is reached
  nets: {}, parts: {}, heat: {}, failed: {}, inner: {},   // the last answer; parts: id -> pin -> {v, i, p}
  pins: {},                                               // id -> pin -> name of its net in the simulation
  wires: new Map(), top: 0,                               // current of each jumper from a to b; the highest voltage
  angle: {}, travel: 0, error: null, muted: false,
};
export const RATES = [[1, 'real time'], [0.1, '1/10 speed'], [0.01, '1/100 speed'], [0.001, '1/1000 speed'], [0.0001, '1/10 000 speed']];
let host = null, pending = {}, busy = false, queued = null, last = 0, generation = 0;
const history = new Map();                                // net -> {t: [], v: []} of the probed nets

/** helpers: {bb, values(), resolve(text), redraw(), state()} */
export function attach(helpers) { host = helpers; }

// -- controls ------------------------------------------------------------------------------------------------------------
export const CONTROLS = new Set(['button', 'slide_switch', 'potentiometer', 'ldr']);
const setting = (part, name, otherwise) => { const m = new RegExp(`\\b${name}\\s*=\\s*([^\\s]+)`, 'i').exec(part.value || ''); const n = m ? host.resolve(m[1]) : null; return n ?? otherwise; };
/** Where a control stands: 0 or 1 for a switch, 0..1 for a knob and for the light on an LDR. */
export const position = (part) => (part.type === 'potentiometer' ? setting(part, 'at', 0.5) : part.type === 'ldr' ? setting(part, 'light', 0.5) : setting(part, 'on', 0));
/** Moves a control. The circuit goes on; the new position is kept in the part's value, so that the netlist has it. */
export function control(part, to) {
  const name = part.type === 'potentiometer' ? 'at' : part.type === 'ldr' ? 'light' : 'on', value = Math.max(0, Math.min(1, to));
  const text = `${name}=${Number(value.toFixed(3))}`, pattern = new RegExp(`\\b${name}\\s*=\\s*[^\\s]+`, 'i');
  part.value = pattern.test(part.value || '') ? part.value.replace(pattern, text) : `${part.value || ''} ${text}`.trim();
  const x = part.ref.toLowerCase();
  if (part.type === 'button') pending[`r.${x}.rs`] = value > 0.5 ? 0.05 : 1e9;
  else if (part.type === 'slide_switch') { pending[`r.${x}.ra`] = value > 0.5 ? 1e9 : 0.03; pending[`r.${x}.rb`] = value > 0.5 ? 0.03 : 1e9; }
  else if (part.type === 'potentiometer') { const r = setting(part, 'r', 1e4); pending[`r.${x}.ra`] = r * value + 1; pending[`r.${x}.rb`] = r * (1 - value) + 1; }
  else pending[`r.${x}.rl`] = 300 * 10 ** (3.2 * (1 - value));
  host.redraw();
}
/** The level of a source that a firmware pin or a signal would set. */
export function level(part, volts) { pending[part.ref.toLowerCase()] = volts; }

// -- the loop --------------------------------------------------------------------------------------------------------------
async function load(keep) {
  const mine = ++generation, board = JSON.parse(JSON.stringify(host.bb.board));
  const answer = await api('breadboard/live', { do: 'start', path: host.bb.path, root: host.root(), board, values: host.values(), keep });
  if (mine !== generation) return;
  bench.pins = answer.pins; bench.error = null;
}

export async function start() {
  if (!host.bb.board || bench.on) return;
  try {
    Object.assign(bench, { on: true, paused: false, time: 0, real: 0, nets: {}, parts: {}, heat: {}, failed: {}, inner: {}, angle: {}, travel: 0, error: null });
    pending = {}; history.clear(); bench.wires.clear();
    await load(false);
    last = performance.now();
    tick();
  } catch (error) { bench.on = false; bench.error = error.message; toast(error.message, true); log(error.message, 'err'); }
  host.state();
}

export function stop() {
  if (!bench.on) return;
  bench.on = false; generation += 1;
  Object.assign(bench, { nets: {}, parts: {}, heat: {}, failed: {}, inner: {}, pins: {} });
  bench.wires.clear(); hush();
  api('breadboard/live', { do: 'stop' }).catch(() => undefined);
  host.state();
}

export function pause(value = !bench.paused) { bench.paused = value; last = performance.now(); if (value) hush(); host.state(); }

/** The board was changed while it runs: it goes on with the charge its capacitors have. */
export function changed() {
  if (!bench.on) return;
  clearTimeout(queued);
  queued = setTimeout(() => load(true).catch((error) => { bench.error = error.message; host.state(); }), 120);
}

export async function repair(part = null) {
  if (!bench.on) return;
  await api('breadboard/live', { do: 'repair', part }).catch((error) => toast(error.message, true));
  if (part) { delete bench.failed[part]; delete bench.heat[part]; } else { bench.failed = {}; bench.heat = {}; }
  host.state();
}

async function tick() {
  if (!bench.on) return;
  const now = performance.now(), passed = Math.min(0.2, (now - last) / 1000);
  if (!bench.paused && !busy && passed > 0.012) {
    busy = true; last = now;
    const mine = generation, set = pending; pending = {};
    try {
      const want = passed * bench.rate, answer = await api('breadboard/live', { do: 'run', seconds: want, set, scope: probed() });
      if (bench.on && mine === generation) take(answer, want, passed);
    } catch (error) {
      if (bench.on && mine === generation) { bench.error = error.message; bench.paused = true; hush(); log(`Breadboard: ${error.message}`, 'err'); host.state(); }
    }
    busy = false;
  }
  if (bench.on) requestAnimationFrame(tick);
}

function take(answer, want, passed) {
  Object.assign(bench, { time: answer.time, nets: answer.nets, parts: answer.parts, heat: answer.heat, inner: answer.inner });
  bench.real = bench.real * 0.9 + Math.min(1, answer.seconds / want) * 0.1 || 1;
  bench.top = Math.max(0.5, ...Object.values(answer.nets).map((n) => Math.abs(n[1])));
  bench.travel += passed;
  const burnt = Object.keys(answer.failed).length !== Object.keys(bench.failed).length;
  bench.failed = answer.failed;
  for (const key of answer.broken) { const why = `${key} burnt out: ${answer.failed[key]}`; toast(why, true); log(why, 'err'); }
  for (const [name, speed] of Object.entries(answer.inner)) { const ref = name.split('.')[0]; bench.angle[ref] = (bench.angle[ref] || 0) + speed * passed * Math.min(1, bench.rate); }
  for (const [net, [t, v]] of Object.entries(answer.waves)) {
    const kept = history.get(net) || { t: [], v: [] };
    if (kept.t.length && t[0] < kept.t[kept.t.length - 1] - 1e-9) { kept.t = []; kept.v = []; }
    kept.t.push(...t.slice(1)); kept.v.push(...v.slice(1));
    if (kept.t.length > 6000) { kept.t.splice(0, kept.t.length - 4000); kept.v.splice(0, kept.v.length - 4000); }
    history.set(net, kept);
  }
  share();
  sound();
  if (burnt) host.state(); else host.redraw();
}

// -- what is where ------------------------------------------------------------------------------------------------------------
/** The simulation's net at a connection group of the board; null where nothing is connected. */
export function netOf(group) {
  if (!group || !host.bb.conn) return null;
  for (const part of host.bb.board.parts) for (const pin of part.pins || []) if (host.bb.conn.pinGroup.get(`${part.id}|${pin.name}`) === group) { const net = bench.pins[part.id]?.[pin.name]; if (net !== undefined) return net; }
  return null;
}
/** [now, mean, lowest, highest] of the last step, in volts. */
export const voltsOf = (group) => (bench.on ? bench.nets[netOf(group)] || null : null);
export const current = (part, pin = null) => { const p = bench.parts[part.id]; return p ? (p[pin ?? part.pins[0].name]?.i ?? null) : null; };

/** Currents of the jumpers: the strips conduct perfectly, all jumpers alike, so a net is a small network of equal resistors. */
function share() {
  const { board, conn } = host.bb, strips = new Map(), list = board.wires.filter((w) => !w.bench && host.bus(w.a) && host.bus(w.b));
  const strip = (hole) => { const key = host.bus(hole); if (!strips.has(key)) strips.set(key, { links: [], into: 0, v: 0 }); return strips.get(key); };
  for (const w of list) { const a = strip(w.a), b = strip(w.b); if (a !== b) { a.links.push(b); b.links.push(a); } }
  for (const part of board.parts) for (const pin of part.pins || []) {
    const i = bench.parts[part.id]?.[pin.name]?.i, key = part.module ? `m:${part.id}:${pin.name}` : host.bus(pin.hole);
    if (i && strips.has(key)) strips.get(key).into -= i;
  }
  const all = [...strips.values()].filter((s) => s.links.length);
  all.forEach((s, k) => { s.n = k; });
  // what flows into a piece must flow out of it: the means of a step are off by a hair, which has no solution
  const met = new Set();
  for (const first of all) {
    if (met.has(first)) continue;
    const piece = [first]; met.add(first);
    for (const s of piece) for (const o of s.links) if (!met.has(o)) { met.add(o); piece.push(o); }
    const off = piece.reduce((a, s) => a + s.into, 0) / piece.length;
    for (const s of piece) s.into -= off;
  }
  // conjugate gradients on the graph's Laplacian; exact after as many steps as there are strips, small boards need few
  const times = (x) => all.map((s, k) => s.links.reduce((sum, o) => sum + x[k] - x[o.n], 0));
  const x = all.map(() => 0);
  let r = all.map((s) => s.into), d = [...r], rr = r.reduce((a, v) => a + v * v, 0);
  for (let step = 0; step < all.length * 2 && rr > 1e-22; step++) {
    const q = times(d), dq = d.reduce((a, v, k) => a + v * q[k], 0);
    if (dq <= 1e-30) break;
    const alpha = rr / dq;
    for (let k = 0; k < x.length; k++) { x[k] += alpha * d[k]; r[k] -= alpha * q[k]; }
    const next = r.reduce((a, v) => a + v * v, 0);
    d = r.map((v, k) => v + (next / rr) * d[k]); rr = next;
  }
  bench.wires.clear();
  for (const w of list) { const a = strip(w.a), b = strip(w.b); bench.wires.set(w.id, a === b ? 0 : x[a.n] - x[b.n]); }
  bench.conn = conn;
}

// -- instruments --------------------------------------------------------------------------------------------------------------------
export const CHANNELS = ['#ffd60a', '#3fd0ff', '#ff6bd6', '#6bff8b'];
export const METER_MODES = { dcv: 'V DC', acv: 'V AC', amps: 'A', beep: 'Continuity' };
/** The instruments of a board: kept in its document, so that they are saved with the layout. */
export const instruments = () => host.bb.board?.bench || {};

function probed() {
  const { meter, scope } = instruments(), nets = new Set(), at = (hole) => { const net = hole && netOf(host.bb.conn.groupOfHole(hole)); if (net) nets.add(net); };
  if (scope) (scope.ch || []).forEach(at);
  if (meter?.mode === 'acv') { at(meter.red); at(meter.black); }
  for (const part of host.bb.board.parts) if (part.type === 'buzzer') for (const name of Object.values(bench.pins[part.id] || {})) nets.add(name);
  return [...nets];
}
const waveAt = (hole) => { const net = hole && host.bb.conn ? netOf(host.bb.conn.groupOfHole(hole)) : null; return net ? history.get(net) : null; };

/** What the multimeter shows: [value, unit, note]. The A mode is a clamp: its red probe holds a jumper. */
export function readMeter() {
  const { meter } = instruments();
  if (!meter) return null;
  const red = host.bb.conn?.groupOfHole(meter.red), black = host.bb.conn?.groupOfHole(meter.black);
  if (meter.mode === 'beep') { const same = !!red && red === black; return [same ? 0 : null, 'Ω', same ? 'connected' : 'open']; }
  if (!bench.on) return [null, meter.mode === 'amps' ? 'A' : 'V', 'press Run'];
  if (meter.mode === 'amps') { const i = bench.wires.get(meter.wire); return i === undefined ? [null, 'A', 'red probe on a jumper'] : [i, 'A', '']; }
  if (!red || !black) return [null, 'V', 'set both probes'];
  const a = voltsOf(red), b = voltsOf(black);
  if (!a || !b) return [null, 'V', 'nothing connected'];
  if (meter.mode === 'dcv') return [a[1] - b[1], 'V', 'DC'];
  const p = waveAt(meter.red), q = waveAt(meter.black);
  if (!p || p.t.length < 8) return [null, 'V', 'AC'];
  const n = p.t.length, from = Math.max(1, n - 3000), level2 = (k) => p.v[k] - (q && q.v.length === n ? q.v[k] : b[0]);
  let time = 0, sum = 0, square = 0;
  for (let k = from; k < n; k++) { const dt = p.t[k] - p.t[k - 1], v = level2(k); time += dt; sum += v * dt; square += v * v * dt; }
  return [Math.sqrt(Math.max(0, square / time - (sum / time) ** 2)), 'V', 'AC, true RMS'];
}

/** The rising edges of a wave through its middle: {frequency, at (the last edge but a screen), low, high}. */
export function measure(wave, before = Infinity) {
  const n = wave.t.length;
  let low = Infinity, high = -Infinity;
  for (let k = Math.max(0, n - 3000); k < n; k++) { low = Math.min(low, wave.v[k]); high = Math.max(high, wave.v[k]); }
  const middle = (low + high) / 2, slack = (high - low) * 0.1, edges = [];
  let armed = false;
  for (let k = Math.max(1, n - 3000); k < n; k++) {
    if (wave.v[k] < middle - slack) armed = true;
    if (armed && wave.v[k] >= middle && high - low > 0.02) { edges.push(wave.t[k]); armed = false; }
  }
  const frequency = edges.length > 2 ? (edges.length - 1) / (edges[edges.length - 1] - edges[0]) : null;
  return { low, high, frequency, at: edges.filter((t) => t <= before).pop() ?? null };
}

let screen = null;
/** The oscilloscope's screen as a canvas of 10 x 8 divisions. */
export function drawScope(engineering) {
  const { scope } = instruments();
  screen ??= Object.assign(document.createElement('canvas'), { width: 800, height: 520 });
  const ctx = screen.getContext('2d'), W = 800, H = 460, shown = [];
  ctx.fillStyle = '#05090c'; ctx.fillRect(0, 0, 800, 520);
  ctx.strokeStyle = '#1b3038'; ctx.lineWidth = 1.5; ctx.beginPath();
  for (let k = 0; k <= 10; k++) { ctx.moveTo(k * 80, 0); ctx.lineTo(k * 80, H); }
  for (let k = 0; k <= 8; k++) { ctx.moveTo(0, (k * H) / 8); ctx.lineTo(W, (k * H) / 8); }
  ctx.stroke(); ctx.strokeStyle = '#33535e'; ctx.beginPath(); ctx.moveTo(0, H / 2); ctx.lineTo(W, H / 2); ctx.moveTo(W / 2, 0); ctx.lineTo(W / 2, H); ctx.stroke();
  const waves = (scope?.ch || []).map(waveAt), first = waves.find((w) => w && w.t.length > 4);
  let perDiv = scope?.tdiv;
  if (first) {
    const facts = measure(first), end = first.t[first.t.length - 1];
    if (!perDiv) { const span = facts.frequency ? 3 / facts.frequency : Math.max(1e-6, end - first.t[0]); perDiv = [1, 2, 5].flatMap((m) => Array.from({ length: 9 }, (_, e) => m * 10 ** (e - 7))).sort((a, b) => a - b).find((d) => d * 10 >= span) || 0.5; }
    const trigger = measure(first, end - perDiv * 5).at, from = trigger !== null && trigger - perDiv * 5 >= first.t[0] ? trigger - perDiv * 5 : Math.max(end - perDiv * 10, first.t[0]);
    waves.forEach((wave, ch) => {
      if (!wave || wave.t.length < 2) return;
      const { low, high, frequency } = measure(wave), reach = Math.max(Math.abs(low), Math.abs(high), 0.01);
      const vdiv = scope.vdiv || [1, 2, 5].flatMap((m) => [-3, -2, -1, 0, 1].map((e) => m * 10 ** e)).sort((a, b) => a - b).find((d) => d * 3.7 >= reach) || 50;
      ctx.strokeStyle = CHANNELS[ch]; ctx.lineWidth = 3; ctx.lineJoin = 'round'; ctx.beginPath();
      let started = false;
      for (let k = 0; k < wave.t.length; k++) {
        const x = ((wave.t[k] - from) / (perDiv * 10)) * W;
        if (x < -80 || x > W + 80) continue;
        const y = H / 2 - (wave.v[k] / vdiv) * (H / 8);
        if (started) ctx.lineTo(x, y); else { ctx.moveTo(x, y); started = true; }
      }
      ctx.stroke();
      shown.push([ch, `${engineering(vdiv, 'V')}/div  ${engineering(high - low, 'Vpp')}${frequency ? `  ${engineering(frequency, 'Hz')}` : ''}`]);
    });
  }
  ctx.font = 'bold 19px ui-monospace, monospace'; ctx.textBaseline = 'middle';
  shown.slice(0, 4).forEach(([ch, text], k) => { ctx.fillStyle = CHANNELS[ch]; ctx.fillText(`${ch + 1}: ${text}`, 12 + (k % 2) * 400, 476 + Math.floor(k / 2) * 26, 300 + (k % 2 ? 0 : 80)); });
  ctx.fillStyle = '#d8e6ea'; ctx.textAlign = 'right';
  ctx.fillText(perDiv ? `${engineering(perDiv, 's')}/div` : bench.on ? 'put a probe on a hole' : 'press Run', 790, 20); ctx.textAlign = 'left';
  return screen;
}

// -- a buzzer is heard ------------------------------------------------------------------------------------------------------------------
let audio = null, tone = null, gain = null;
/** The sounding buzzers: id -> frequency. */
export const buzzing = {};
function sound() {
  let heard = null;
  for (const key of Object.keys(buzzing)) delete buzzing[key];
  for (const part of host.bb.board.parts) {
    if (part.type !== 'buzzer' || bench.failed[part.id]) continue;
    const [p, n] = part.pins.map((pin) => history.get(bench.pins[part.id]?.[pin.name]));
    if (!p && !n) continue;
    const wave = p && measure(p).high - measure(p).low > 0.3 ? p : n;
    if (!wave || wave.t.length < 12) continue;
    const { frequency, low, high } = measure(wave);
    if (frequency > 30 && frequency < 18000 && high - low > 0.3) { buzzing[part.id] = frequency; heard ??= frequency; }
  }
  if (!heard || bench.muted) return hush();
  try {
    if (!audio) { audio = new AudioContext(); gain = audio.createGain(); gain.gain.value = 0; gain.connect(audio.destination); tone = audio.createOscillator(); tone.type = 'square'; tone.connect(gain); tone.start(); }
    tone.frequency.setTargetAtTime(heard, audio.currentTime, 0.01); gain.gain.setTargetAtTime(0.03, audio.currentTime, 0.02);
  } catch { /* no sound device */ }
}
function hush() { if (gain) gain.gain.setTargetAtTime(0, audio.currentTime, 0.02); }
