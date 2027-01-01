// Virtual instruments (observers) and live controls (sources) in the dock.
import * as scope from './systree.js';
import { api, data, emit, formatValue, markDirty, on, signalUnit, signalValue, state, TRACE_COLORS } from './store.js';
import { updateValues } from './schematic.js';
import { boardCard } from './boardpanel.js';
import { Panel } from './panelview.js';
import { spanName, spans } from './panelbuilder.js';
import { cameraCard, capture, lidarCard, microphoneScopeCard } from './senses.js';
import { beamCard, radarCard } from './radarview.js';
import { microphoneCard, speakerCard } from './sound.js';
import { topologyCard } from './topology.js';
import { scanCard } from './scanview.js';
import { layout, shared } from './instrumentlayout.js';

const grid = document.getElementById('instrument-grid');
const empty = document.getElementById('instrument-empty');
let cards = new Map();        // node id -> {node, root, canvas, draw}
let signature = '';

const TIMEBASES = [0.001, 0.002, 0.005, 0.01, 0.02, 0.05, 0.1, 0.2, 0.5, 1, 2, 5, 10, 30, 60];

function h(tag, attrs = {}, ...children) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === 'class') e.className = v;
    else if (k.startsWith('on')) e.addEventListener(k.slice(2), v);
    else if (v !== undefined && v !== null && v !== false) e.setAttribute(k, v === true ? '' : v);
  }
  for (const c of children.flat()) e.append(c instanceof Node ? c : document.createTextNode(String(c)));
  return e;
}

const channels = (node) => node.ports.filter((p) => p.signal);

function select(options, value, onchange, format = (v) => v) {
  const s = h('select', { onchange: (e) => onchange(e.target.value) },
    options.map((o) => h('option', { value: o, selected: String(o) === String(value) }, format(o))));
  return s;
}

function fmtTime(t) { return t >= 1 ? `${t} s` : `${t * 1000} ms`; }

// -- canvas helpers --------------------------------------------------------------
function fitCanvas(canvas) {
  const dpr = window.devicePixelRatio || 1;
  const w = canvas.clientWidth, hgt = canvas.clientHeight;
  if (canvas.width !== Math.round(w * dpr) || canvas.height !== Math.round(hgt * dpr)) {
    canvas.width = Math.round(w * dpr); canvas.height = Math.round(hgt * dpr);
  }
  const ctx = canvas.getContext('2d');
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  return { ctx, w, h: hgt };
}

function range(col, i0, i1) {
  let lo = Infinity, hi = -Infinity;
  for (let i = i0; i < i1; i++) { const v = col[i]; if (v !== null && v < lo) lo = v; if (v !== null && v > hi) hi = v; }
  if (!Number.isFinite(lo)) return [-1, 1];
  if (hi - lo < 1e-12) { const pad = Math.abs(hi) * 0.1 || 1; return [lo - pad, hi + pad]; }
  const pad = (hi - lo) * 0.08;
  return [lo - pad, hi + pad];
}

function trace(ctx, col, i0, i1, x0, x1, t0, t1, y0, y1, lo, hi, color, step = false) {
  if (i1 - i0 < 1) return;
  const sx = (x1 - x0) / (t1 - t0 || 1), sy = (y1 - y0) / (hi - lo || 1);
  const X = (t) => x0 + (t - t0) * sx, Y = (v) => y1 - (v - lo) * sy;
  ctx.strokeStyle = color; ctx.lineWidth = 1.4; ctx.beginPath();
  const n = i1 - i0, px = Math.max(1, x1 - x0);
  if (n > px * 3) {                       // min/max per pixel column
    let col0 = -1, mn = 0, mx = 0;
    for (let i = i0; i < i1; i++) {
      const v = col[i]; if (v === null) continue;
      const c = Math.floor(X(data.time[i]));
      if (c !== col0) {
        if (col0 >= 0) { ctx.lineTo(col0, Y(mn)); ctx.lineTo(col0, Y(mx)); }
        col0 = c; mn = mx = v;
      } else { if (v < mn) mn = v; if (v > mx) mx = v; }
    }
    if (col0 >= 0) { ctx.lineTo(col0, Y(mn)); ctx.lineTo(col0, Y(mx)); }
  } else {
    let started = false, prev = null;
    for (let i = i0; i < i1; i++) {
      const v = col[i]; if (v === null) { started = false; continue; }
      const x = X(data.time[i]), y = Y(v);
      if (!started) { ctx.moveTo(x, y); started = true; } else if (step && prev !== null) { ctx.lineTo(x, Y(prev)); ctx.lineTo(x, y); } else ctx.lineTo(x, y);
      prev = v;
    }
  }
  ctx.stroke();
}

function screen(ctx, w, hgt) {
  ctx.fillStyle = '#0d1410'; ctx.fillRect(0, 0, w, hgt);
  ctx.strokeStyle = '#1f3a2a'; ctx.lineWidth = 1;
  for (let i = 1; i < 10; i++) { const x = Math.round((w * i) / 10) + 0.5; ctx.beginPath(); ctx.moveTo(x, 0); ctx.lineTo(x, hgt); ctx.stroke(); }
  for (let i = 1; i < 8; i++) { const y = Math.round((hgt * i) / 8) + 0.5; ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(w, y); ctx.stroke(); }
}

function windowOf(node) {
  const tb = node.settings.timebase === 'all' ? null : Number(node.settings.timebase || 0.5);
  const now = data.now();
  const duration = state.graph?.duration_seconds || 1;
  let t0, t1;
  if (tb === null) { t0 = 0; t1 = Math.max(duration, now); } else if (node.settings.mode === 'sweep') {
    t0 = Math.floor(now / tb) * tb; t1 = t0 + tb;
  } else { t1 = Math.max(now, tb); t0 = t1 - tb; }
  const i0 = Math.max(0, data.indexAt(t0) - 1), i1 = Math.min(data.length, data.cursor + 1);
  return { t0, t1, i0, i1 };
}

// -- instruments -----------------------------------------------------------------
const DRAW = {
  oscilloscope(node, ctx, w, hgt) {
    screen(ctx, w, hgt);
    const chans = channels(node);
    if (!data.length || !chans.length) return hint(ctx, w, hgt, chans.length ? 'run the simulation' : 'wire signals to A–D');
    const { t0, t1, i0, i1 } = windowOf(node);
    const stack = node.settings.layout !== 'overlay';
    const lanes = stack ? chans.length : 1;
    chans.forEach((port, k) => {
      const col = data.column(port.signal); if (!col) return;
      const [lo, hi] = range(col, i0, i1);
      const y0 = stack ? (hgt * k) / lanes : 0, y1 = stack ? (hgt * (k + 1)) / lanes : hgt;
      const color = TRACE_COLORS['ABCD'.indexOf(port.name)] || TRACE_COLORS[k];
      trace(ctx, col, i0, i1, 0, w, t0, t1, y0 + 4, y1 - 4, lo, hi, color);
      ctx.fillStyle = color; ctx.font = '11px ui-monospace, monospace';
      const unit = signalUnit(port.signal);
      ctx.fillText(`${port.name} ${port.signal}  ${formatValue(data.value(port.signal), unit)}`, 6, (stack ? y0 : 0) + 13 + (stack ? 0 : k * 14));
      ctx.fillStyle = '#7fa08a'; ctx.textAlign = 'right';
      ctx.fillText(`${formatValue(hi, unit)} / ${formatValue(lo, unit)}`, w - 6, (stack ? y0 : 0) + 13 + (stack ? 0 : k * 14));
      ctx.textAlign = 'left';
    });
    ctx.fillStyle = '#7fa08a'; ctx.font = '10px ui-monospace, monospace';
    ctx.fillText(`${formatValue(t0, 's')} … ${formatValue(t1, 's')}   ${node.settings.timebase === 'all' ? '' : fmtTime(Number(node.settings.timebase) / 10) + '/div'}`, 6, hgt - 5);
  },

  logic_analyser(node, ctx, w, hgt) {
    ctx.fillStyle = '#10131a'; ctx.fillRect(0, 0, w, hgt);
    const chans = channels(node);
    if (!data.length || !chans.length) return hint(ctx, w, hgt, chans.length ? 'run the simulation' : 'wire digital signals');
    const { t0, t1, i0, i1 } = windowOf(node);
    const th = Number(node.settings.threshold ?? 0.5);
    const lane = Math.min(40, hgt / chans.length);
    chans.forEach((port, k) => {
      const col = data.column(port.signal); if (!col) return;
      const y0 = k * lane + 6, y1 = (k + 1) * lane - 4;
      const color = TRACE_COLORS[k % TRACE_COLORS.length];
      ctx.strokeStyle = color; ctx.lineWidth = 1.5; ctx.beginPath();
      const X = (t) => 90 + ((t - t0) / (t1 - t0)) * (w - 96);
      let prev = null, rises = [], highTime = 0;
      for (let i = i0; i < i1; i++) {
        const v = col[i]; if (v === null) continue;
        const bit = v > th, y = bit ? y0 : y1, x = X(data.time[i]);
        if (prev === null) ctx.moveTo(x, y); else { if (bit !== prev) { ctx.lineTo(x, prev ? y0 : y1); if (bit) rises.push(data.time[i]); } ctx.lineTo(x, y); }
        if (bit && i > i0) highTime += data.time[i] - data.time[i - 1];
        prev = bit;
      }
      ctx.stroke();
      ctx.fillStyle = color; ctx.font = '11px ui-monospace, monospace';
      ctx.fillText(port.signal.length > 12 ? '…' + port.signal.slice(-11) : port.signal, 4, (y0 + y1) / 2 + 4);
      if (rises.length > 1) {
        const period = (rises[rises.length - 1] - rises[0]) / (rises.length - 1);
        ctx.fillStyle = '#9aa'; ctx.textAlign = 'right';
        ctx.fillText(`${formatValue(1 / period, 'Hz')}  duty ${(100 * highTime / (t1 - t0)).toFixed(0)}%`, w - 4, y0 + 10);
        ctx.textAlign = 'left';
      }
    });
  },

  xy_plotter(node, ctx, w, hgt) {
    screen(ctx, w, hgt);
    const [a, b] = [node.ports[0], node.ports[1]];
    if (!a?.signal || !b?.signal || !data.length) return hint(ctx, w, hgt, 'wire X to A and Y to B');
    const ca = data.column(a.signal), cb = data.column(b.signal), n = data.cursor + 1;
    const [xl, xh] = range(ca, 0, n), [yl, yh] = range(cb, 0, n);
    ctx.strokeStyle = TRACE_COLORS[1]; ctx.lineWidth = 1.2; ctx.beginPath();
    const stride = Math.max(1, Math.floor(n / 4000));
    for (let i = 0; i < n; i += stride) {
      const x = ((ca[i] - xl) / (xh - xl)) * (w - 10) + 5, y = hgt - 5 - ((cb[i] - yl) / (yh - yl)) * (hgt - 10);
      i ? ctx.lineTo(x, y) : ctx.moveTo(x, y);
    }
    ctx.stroke();
    const x = ((ca[n - 1] - xl) / (xh - xl)) * (w - 10) + 5, y = hgt - 5 - ((cb[n - 1] - yl) / (yh - yl)) * (hgt - 10);
    ctx.fillStyle = TRACE_COLORS[0]; ctx.beginPath(); ctx.arc(x, y, 4, 0, 7); ctx.fill();
    ctx.fillStyle = '#7fa08a'; ctx.font = '11px ui-monospace, monospace';
    ctx.fillText(`X ${a.signal} ${formatValue(xl)}…${formatValue(xh)}`, 6, 14);
    ctx.fillText(`Y ${b.signal} ${formatValue(yl)}…${formatValue(yh)}`, 6, 28);
  },

  gauge(node, ctx, w, hgt) {
    ctx.fillStyle = '#15181d'; ctx.fillRect(0, 0, w, hgt);
    const port = node.ports[0];
    let lo = Number(node.settings.minimum ?? -1), hi = Number(node.settings.maximum ?? 1);
    if (!(hi > lo)) [lo, hi] = [-1, 1];
    const value = signalValue(port?.signal);
    const cx = w / 2, cy = hgt * 0.62, r = Math.min(w / 2.4, hgt * 0.5);
    const a0 = Math.PI * 0.8, a1 = Math.PI * 2.2;
    ctx.lineWidth = 10; ctx.strokeStyle = '#2b3038'; ctx.beginPath(); ctx.arc(cx, cy, r, a0, a1); ctx.stroke();
    const frac = value === null ? 0 : Math.max(0, Math.min(1, (value - lo) / (hi - lo)));
    ctx.strokeStyle = '#4ea1ff'; ctx.beginPath(); ctx.arc(cx, cy, r, a0, a0 + (a1 - a0) * frac); ctx.stroke();
    ctx.strokeStyle = '#ddd'; ctx.lineWidth = 1;
    for (let i = 0; i <= 10; i++) {
      const a = a0 + ((a1 - a0) * i) / 10;
      ctx.beginPath(); ctx.moveTo(cx + Math.cos(a) * (r - 16), cy + Math.sin(a) * (r - 16)); ctx.lineTo(cx + Math.cos(a) * (r - 8), cy + Math.sin(a) * (r - 8)); ctx.stroke();
    }
    const a = a0 + (a1 - a0) * frac;
    ctx.strokeStyle = '#ff5c5c'; ctx.lineWidth = 3; ctx.beginPath(); ctx.moveTo(cx, cy); ctx.lineTo(cx + Math.cos(a) * (r - 12), cy + Math.sin(a) * (r - 12)); ctx.stroke();
    ctx.fillStyle = '#eee'; ctx.textAlign = 'center'; ctx.font = '600 18px system-ui';
    ctx.fillText(port?.signal ? formatValue(value, signalUnit(port.signal)) : 'wire a signal to A', cx, cy + r * 0.45 + 8);
    ctx.font = '11px system-ui'; ctx.fillStyle = '#889';
    ctx.fillText(`${formatValue(lo)} … ${formatValue(hi)}`, cx, hgt - 6);
    ctx.textAlign = 'left';
  },

  led(node, ctx, w, hgt) {
    ctx.fillStyle = '#15181d'; ctx.fillRect(0, 0, w, hgt);
    const port = node.ports[0];
    const value = signalValue(port?.signal);
    const lit = value !== null && value > Number(node.settings.threshold ?? 0.5);
    const color = node.settings.color || '#ff3b30';
    const flat = hgt < 70, r = flat ? hgt * 0.32 : Math.min(w, hgt) * 0.25, cx = flat ? hgt * 0.6 : w / 2, cy = flat ? hgt / 2 : hgt / 2 - 8;
    if (lit) { const g = ctx.createRadialGradient(cx, cy, r * 0.2, cx, cy, r * 2.4); g.addColorStop(0, color + 'aa'); g.addColorStop(1, color + '00'); ctx.fillStyle = g; ctx.fillRect(0, 0, w, hgt); }
    ctx.fillStyle = lit ? color : '#3a2525'; ctx.beginPath(); ctx.arc(cx, cy, r, 0, 7); ctx.fill();
    ctx.strokeStyle = '#000'; ctx.lineWidth = 2; ctx.stroke();
    ctx.fillStyle = '#aab'; ctx.textAlign = flat ? 'left' : 'center'; ctx.font = '12px system-ui';
    ctx.fillText(port?.signal ? `${port.signal} = ${formatValue(value)}` : 'wire a signal to A', flat ? hgt * 1.2 : cx, flat ? hgt / 2 + 4 : hgt - 10);
    ctx.textAlign = 'left';
  },
};

function hint(ctx, w, hgt, text) {
  ctx.fillStyle = '#5d7a68'; ctx.font = '12px system-ui'; ctx.textAlign = 'center';
  ctx.fillText(text, w / 2, hgt / 2); ctx.textAlign = 'left';
}

function meterStats(signal, seconds) {
  const col = data.column(signal); if (!col || data.cursor < 0) return null;
  const t1 = data.now(), i0 = data.indexAt(t1 - seconds), i1 = data.cursor + 1;
  let n = 0, sum = 0, sq = 0, mn = Infinity, mx = -Infinity;
  for (let i = i0; i < i1; i++) { const v = col[i]; if (v === null) continue; n++; sum += v; sq += v * v; mn = Math.min(mn, v); mx = Math.max(mx, v); }
  return n ? { mean: sum / n, rms: Math.sqrt(sq / n), min: mn, max: mx, pp: mx - mn } : null;
}

// -- cards -------------------------------------------------------------------------
function header(node, ...controls) {
  const part = state.partsById[node.part];
  return h('div', { class: 'card-head' }, h('span', { class: 'card-kind' }, part?.name || node.kind, ':'), h('b', { title: `${part?.name || node.kind}: ${node.label || node.id}` }, node.label || node.id), ...controls);
}

function setting(node, key, value) {
  node.settings[key] = value;
  state.dirty = true;
  redrawAll();
}

function canvasCard(node, controls = [], wide = false) {
  const canvas = h('canvas');
  const root = h('div', { class: 'card' + (wide ? ' wide' : '') }, header(node, ...controls), h('div', { class: 'card-body' }, canvas));
  root.style.height = wide ? '230px' : '200px';
  return { root, canvas };
}

/** A card whose code loads when it is first shown (the 3-D views). */
function lazyCard(node, load) {
  const root = h('div', { class: 'card wide board-card' }, header(node));
  let card = null;
  load().then((made) => { card = made; root.className = made.root.className; root.tabIndex = made.root.tabIndex; root.replaceChildren(...made.root.childNodes); root.style.height = ''; dress(node, root, () => card.draw()); redrawAll(); }).catch((error) => { root.append(h('div', { class: 'note' }, error.message)); });
  return { root, draw: (...args) => card?.draw(...args) };
}

function buildCard(node) {
  const kind = node.part;
  if (kind === 'oscilloscope') {
    const c = canvasCard(node, [
      select(['all', ...TIMEBASES], node.settings.timebase ?? 0.5, (v) => setting(node, 'timebase', v === 'all' ? 'all' : Number(v)), (v) => (v === 'all' ? 'whole run' : fmtTime(v))),
      select(['roll', 'sweep'], node.settings.mode || 'roll', (v) => setting(node, 'mode', v)),
      select(['stack', 'overlay'], node.settings.layout || 'stack', (v) => setting(node, 'layout', v)),
    ], true);
    return { ...c, draw: () => { const { ctx, w, h: hh } = fitCanvas(c.canvas); DRAW.oscilloscope(node, ctx, w, hh); } };
  }
  if (kind === 'logic_analyser') {
    const c = canvasCard(node, [select(['all', ...TIMEBASES], node.settings.timebase ?? 0.5, (v) => setting(node, 'timebase', v === 'all' ? 'all' : Number(v)), (v) => (v === 'all' ? 'whole run' : fmtTime(v)))], true);
    return { ...c, draw: () => { const { ctx, w, h: hh } = fitCanvas(c.canvas); DRAW.logic_analyser(node, ctx, w, hh); } };
  }
  if (kind in DRAW) {
    const c = canvasCard(node);
    return { ...c, draw: () => { const { ctx, w, h: hh } = fitCanvas(c.canvas); DRAW[kind](node, ctx, w, hh); } };
  }
  if (kind === 'multimeter') {
    const big = h('div', { class: 'big' }), stats = h('div', { class: 'note stats' });
    const root = h('div', { class: 'card' }, header(node, select(['value', 'mean', 'rms', 'min', 'max', 'pp'], node.settings.mode || 'value', (v) => setting(node, 'mode', v)),
      select([0.02, 0.1, 0.5, 1, 5], node.settings.window || 0.1, (v) => setting(node, 'window', Number(v)), (v) => 'window ' + fmtTime(v))),
    h('div', { class: 'control' }, big, stats));
    return { root, draw: () => {
      const port = node.ports[0];
      if (!port.signal) { big.textContent = '—'; stats.textContent = 'wire a signal to A'; return; }
      const unit = signalUnit(port.signal), s = meterStats(port.signal, Number(node.settings.window || 0.1));
      const mode = node.settings.mode || 'value';
      big.textContent = formatValue(mode === 'value' || !s ? signalValue(port.signal) : s[mode], unit);
      stats.textContent = s ? `${port.signal} · mean ${formatValue(s.mean, unit)} · rms ${formatValue(s.rms, unit)} · min ${formatValue(s.min, unit)} · max ${formatValue(s.max, unit)}` : port.signal;
    } };
  }
  if (kind === 'data_table') {
    const table = h('table', { class: 'kv' });
    const root = h('div', { class: 'card' }, header(node), h('div', { class: 'control' }, table));
    return { root, draw: () => {
      table.innerHTML = '';
      const chans = channels(node);
      if (!chans.length) table.append(h('tr', {}, h('td', {}, 'wire signals to A–H')));
      for (const p of chans) table.append(h('tr', {}, h('td', {}, p.signal), h('td', {}, formatValue(signalValue(p.signal), signalUnit(p.signal)))));
    } };
  }
  if (kind === 'instrument_panel') return panelCard(node);
  if (kind === 'serial_monitor') return serialCard(node);
  if (kind === 'display' || kind?.startsWith('displaymod_')) return displayCard(node);   // a display module (parts.py) too
  if (kind === 'board_panel') return boardCard(node, setControl, header);
  if (kind === 'board_3d') return lazyCard(node, () => import('./exact3d.js').then((m) => m.exactCard(node, header)));
  if (kind === 'camera_view') return cameraCard(node, header);
  if (kind === 'tof_view') return cameraCard(node, header, true);
  if (kind === 'lidar_view') return lidarCard(node, header);
  if (kind === 'radar_view') return radarCard(node, header);
  if (kind === 'beam_view') return beamCard(node, header);
  if (kind === 'scan_view') return scanCard(node, header);
  if (kind === 'topology_view') return topologyCard(node, header);
  if (kind === 'microphone_view') return microphoneScopeCard(node, header);
  if (kind === 'speaker') return speakerCard(node, header, setting);
  if (kind === 'microphone') return microphoneCard(node, header);
  if (kind === 'slider') return sliderCard(node);
  if (kind === 'switch') return switchCard(node);
  return null;
}

export async function setControl(node, value) {
  node.settings.value = value;
  const signal = node.ports[0]?.signal;
  if (!signal) return;
  if (state.graph.signals[signal]) state.graph.signals[signal].initial = value;
  state.dirty = true;
  updateValues();
  emit('control', { node, value });
  const session = state.session;
  if (session && !['done', 'stopped', 'error'].includes(session.status)) {
    try { await api('force', { session: session.session, signal, value }); } catch (error) { emit('error', error); }
  }
}

/** An instrument of one's own (panelmodel.js), or a ready panel such as the LED array. */
function panelCard(node) {
  const model = node.settings.model, turn = (key, value) => { model[key] = value; state.dirty = true; redrawAll(); };
  const c = canvasCard(node, [select(spans(model.window), model.window, (v) => turn('window', v === 'all' ? 'all' : Number(v)), spanName), select(['roll', 'sweep'], model.mode, (v) => turn('mode', v))], true);
  c.root.style.height = '300px';
  let panel = null, mouse = null;
  const draw = () => {
    const { ctx, w, h: hh } = fitCanvas(c.canvas);
    if (!w || !hh) return;
    if (!panel?.same(node.settings.model)) panel = new Panel(node.settings.model);
    panel.look(data, data.cursor, Object.fromEntries(node.ports.filter((p) => p.signal).map((p) => [p.name, p.signal])), { rest: signalValue, unit: signalUnit, whole: state.graph?.duration_seconds || 1 });
    panel.paint(ctx, w, hh, { mouse });
  };
  c.canvas.addEventListener('pointermove', (e) => { const r = c.canvas.getBoundingClientRect(); mouse = { x: e.clientX - r.left, y: e.clientY - r.top }; draw(); });
  c.canvas.addEventListener('pointerleave', () => { mouse = null; draw(); });
  return { ...c, draw };
}

// -- the whole panel used ---------------------------------------------------------------------------------------------
const page = grid.parentElement, fitBox = document.getElementById('opt-fit'), FIT = 'embeddyn-lab-fit-instruments';
let fitted = localStorage.getItem(FIT) !== '0', plan = null;
const SMALL = { slider: 1, switch: 0.8, multimeter: 1.3, led: 0.8 };           // these say all they have in one line
const VIEWS = {                                                                // [least, usual size, how much it is worth]
  serial_monitor: [[220, 96], [600, 230], 2.5], gauge: [[130, 110], [240, 190], 1.5], topology_view: [[200, 140], [600, 380], 3],
  oscilloscope: [[200, 100], [600, 230], 3], logic_analyser: [[220, 90], [600, 200], 2.5], xy_plotter: [[150, 120], [300, 260], 2], instrument_panel: [[220, 140], [600, 300], 3],
  board_panel: [[200, 150], [640, 480], 3], board_3d: [[200, 150], [640, 480], 3], speaker: [[200, 90], [320, 160], 1.5], scan_view: [[420, 300], [760, 560], 5], microphone: [[200, 90], [320, 160], 1.5],
};

/** What the layout has to know of a card. The size in the project says how large it would like to be; one that was dragged here has exactly that size. */
function wish(node, order) {
  const size = node.settings?.card, pin = size?.pin ? { w: size.w, h: size.h } : null, common = { id: node.id, order, pin };
  if (node.part in SMALL) return { ...common, control: true, min: [150, 52], ideal: [260, 52], keep: false, grow: 0, weight: SMALL[node.part] };
  if (node.part === 'data_table') { const tall = 40 + 22 * Math.max(1, channels(node).length); return { ...common, control: false, min: [160, Math.min(tall, 106)], ideal: [260, tall], keep: false, grow: 0, weight: 2 }; }
  const picture = node.part === 'display' || node.part?.startsWith('displaymod_');
  const [min, usual, weight] = picture ? [[150, 110], [400, 260], 2] : VIEWS[node.part] || [[200, 150], [600, 400], 3];
  return { ...common, control: false, min, ideal: size ? [Math.max(min[0], size.w), Math.max(min[1], size.h)] : usual, keep: picture, grow: 1, weight };
}

/** Puts every card where it shows the most. `hold`: leave each in its column, while one of them is being dragged. */
function arrange(hold = false) {
  grid.classList.toggle('fit', fitted);
  if (!fitted) { grid.style.height = ''; return; }
  if (!page.offsetWidth || !cards.size) return;
  const items = [...cards.values()].map((card, i) => wish(card.node, i)), H = page.offsetHeight - 8;
  let W = page.offsetWidth - 8, made = layout(items, W, H, { before: plan, hold });
  if (made.height > H + 1) made = layout(items, W -= 14, H, { before: made.plan, hold: true });       // the scroll bar takes some
  plan = made.plan;
  const names = [...cards.values()].map((card) => card.node.label || card.node.id), known = shared(names).length;
  for (const [id, card] of cards) {
    const r = made.rects[id], name = card.root.querySelector('.card-head > b');
    if (name && known) name.textContent = (card.node.label || id).slice(known);
    Object.assign(card.root.style, { left: `${Math.round(r.x) + 4}px`, top: `${Math.round(r.y) + 4}px`, width: `${Math.floor(r.w)}px`, height: `${Math.floor(r.h)}px` });
  }
  grid.style.height = `${Math.floor(made.height)}px`;
  redrawAll();
}
new ResizeObserver(() => arrange()).observe(page, { box: 'border-box' });
fitBox.checked = fitted;
fitBox.addEventListener('change', () => { fitted = fitBox.checked; localStorage.setItem(FIT, fitted ? '1' : '0'); plan = null; rebuild(true); });

// -- the size of a card -----------------------------------------------------------------------------------------------
const LEAST = { w: 170, h: 90 };
/** Handles at the edges of a card: it can be drawn to any size, also while the project runs. The size is kept in the project
 *  (settings.card); a double-click on a handle takes it back to the usual one. */
function dress(node, root, redraw) {
  const usual = root.style.height;
  const show = () => {
    const size = node.settings?.card;
    root.classList.toggle('sized', fitted || Boolean(size));
    if (fitted) return;
    root.style.width = size ? `${size.w}px` : ''; root.style.height = size ? `${size.h}px` : usual;
  };
  const keep = (w, h) => { (node.settings ||= {}).card = { w: Math.round(Math.max(LEAST.w, w)), h: Math.round(Math.max(LEAST.h, h)) }; if (fitted) { node.settings.card.pin = true; arrange(true); } else { show(); redraw(); } };
  const normal = () => { if (!node.settings?.card) return; delete node.settings.card; show(); arrange(); redraw(); markDirty(); };
  const grip = (kind, title) => {
    const el = h('div', { class: `card-grip ${kind}`, title: `${title}; double-click: its usual size`, role: 'separator', 'aria-label': title, tabindex: kind === 'both' ? 0 : null });
    el.addEventListener('mousedown', (e) => e.stopPropagation());          // the drag is not a click on the instrument
    el.addEventListener('pointerdown', (e) => {
      if (e.button) return;
      e.preventDefault(); e.stopPropagation(); if (kind === 'both') el.focus({ preventScroll: true });
      grid.classList.remove('solo'); root.classList.remove('full');
      const x0 = e.clientX, y0 = e.clientY, w0 = root.offsetWidth, h0 = root.offsetHeight;
      let last = e, down = 0, moved = false;
      const put = () => keep(kind === 'high' ? w0 : Math.min(w0 + last.clientX - x0, grid.clientWidth - 8), kind === 'wide' ? h0 : h0 + last.clientY - y0 + down);
      const move = (m) => { last = m; if (!moved && Math.hypot(m.clientX - x0, m.clientY - y0) < 3) return; moved = true; put(); };
      // at the foot of the panel the page goes on, so that a card can become higher than the panel
      const timer = setInterval(() => { if (!moved || kind === 'wide' || last.clientY < page.getBoundingClientRect().bottom - 14) return; down += 8; put(); page.scrollTop += 8; }, 30);
      const up = () => { clearInterval(timer); el.removeEventListener('pointermove', move); el.removeEventListener('pointerup', up); el.removeEventListener('pointercancel', up); if (moved) { arrange(); markDirty(); } };
      el.setPointerCapture(e.pointerId);
      el.addEventListener('pointermove', move); el.addEventListener('pointerup', up); el.addEventListener('pointercancel', up);
    });
    el.addEventListener('dblclick', normal);
    el.addEventListener('keydown', (e) => {
      const by = { ArrowLeft: [-20, 0], ArrowRight: [20, 0], ArrowUp: [0, -20], ArrowDown: [0, 20] }[e.key];
      if (!by) return;
      e.preventDefault(); e.stopPropagation(); keep(root.offsetWidth + by[0], root.offsetHeight + by[1]); markDirty();
    });
    return el;
  };
  const whole = h('button', { class: 'card-full', title: 'Fill the whole panel with it, or go back', 'aria-label': 'Fill the whole panel', onclick: () => { const on = root.classList.toggle('full'); grid.classList.toggle('solo', on); redrawAll(); } }, '⛶');
  root.querySelector('.card-head')?.append(whole);
  root.append(grip('wide', 'Drag: wider or narrower'), grip('high', 'Drag: higher or lower'), grip('both', 'Drag: any size'));
  show();
  if (cards.has(node.id)) arrange();                              // its own code came later
}

function serialCard(node) {
  const screenEl = h('pre', { class: 'serial' });
  const input = h('input', { placeholder: 'send to the firmware (Enter)…', style: 'flex:1' });
  const status = h('span', { class: 'note' });
  const endings = { CRLF: '\r\n', LF: '\n', none: '' };
  const send = async () => {
    const signal = node.ports[0]?.signal;
    const session = state.session;
    if (!signal) return (status.textContent = 'wire a UART pin to A');
    if (!session || ['done', 'stopped', 'error'].includes(session.status)) return (status.textContent = 'run the simulation first');
    try {
      await api('uart', { session: session.session, signal, text: input.value + (endings[node.settings.line_end] ?? '\r\n') });
      input.value = ''; status.textContent = '';
    } catch (error) { status.textContent = error.message; }
  };
  input.addEventListener('keydown', (e) => { if (e.key === 'Enter') send(); });
  const ending = select(['CRLF', 'LF', 'none'], node.settings.line_end || 'CRLF', (v) => setting(node, 'line_end', v));
  const root = h('div', { class: 'card wide' }, header(node, ending),
    h('div', { class: 'serial-body' }, screenEl, h('div', { class: 'serial-input' }, input, h('button', { onclick: send }, 'Send'), status)));
  root.style.height = '230px';
  let shown = -1;
  return { root, draw: () => {
    const signal = node.ports[0]?.signal;
    const now = data.now();
    const lines = signal ? data.events.filter((e) => (e.topic === signal || e.topic === signal + '.tx') && e.time_seconds <= now + 1e-9) : [];
    if (lines.length === shown) return;
    shown = lines.length;
    screenEl.textContent = !signal ? 'Wire a Renode UART pin (uart:…) to channel A.'
      : lines.slice(-400).map((e) => `${e.time_seconds.toFixed(3).padStart(8)}  ${e.topic.endsWith('.tx') ? '> ' : ''}${String(e.payload).replace(/[\r\n]+$/, '')}`).join('\n') || '(no data yet)';
    screenEl.scrollTop = screenEl.scrollHeight;
  } };
}

function displayCard(node) {
  // The picture is read from the emulated frame buffer by the Renode adapter; events on the signal say a new frame
  // is there (payload {frame, width, height}) and /api/display serves the latest one as PNG.
  const img = h('img', { class: 'lcd', alt: '' });
  const info = h('span', { class: 'note' });
  const body = h('div', { class: 'card-body lcd-body' }, img);
  const rotate = select([0, 90, 180, 270], Number(node.settings.rotate || 0), (v) => setting(node, 'rotate', Number(v)), (v) => `${v}°`);
  const take = capture(node);
  const root = h('div', { class: 'card wide' }, header(node, h('label', {}, 'rotate ', rotate), ...take.buttons), body, h('div', { class: 'note sense-foot' }, info, take.note));
  root.style.height = '420px';
  let shown = null;
  img.addEventListener('load', () => cards.get(node.id)?.draw());
  return { root, draw: () => {
    const signal = node.ports[0]?.signal;
    const session = state.session;
    take.tick();
    const deg = Number(node.settings.rotate || 0);
    img.style.transform = deg ? `rotate(${deg}deg)` : '';
    // a quarter turn swaps the picture's width and height: fit its unrotated box to the swapped card size
    const turned = deg === 90 || deg === 270, box = body.getBoundingClientRect();
    const across = (turned ? box.height : box.width) - 8, down = (turned ? box.width : box.height) - 8;
    img.style.maxWidth = across + 'px'; img.style.maxHeight = down + 'px';
    if (img.naturalWidth) {                                       // a small screen fills the card too, with sharp pixels
      const k = Math.min(across / img.naturalWidth, down / img.naturalHeight);
      img.style.width = Math.max(1, img.naturalWidth * k) + 'px'; img.style.imageRendering = k > 1 ? 'pixelated' : '';
    }
    if (!signal) { info.textContent = 'wire a display signal to A'; img.removeAttribute('src'); shown = null; return; }
    const now = data.now();
    let last = null;
    for (let i = data.events.length - 1; i >= 0; i--) {
      const e = data.events[i];
      if (e.topic === signal && e.time_seconds <= now + 1e-9) { last = e; break; }
    }
    if (!last || !session) { info.textContent = 'no frame yet'; return; }
    const p = last.payload || {};
    info.textContent = `frame ${p.frame} · ${p.width}×${p.height} · t ${last.time_seconds.toFixed(2)} s`;
    const key = session.session + ':' + p.frame;
    if (key === shown) return;
    shown = key;
    img.src = `/api/display?session=${encodeURIComponent(session.session)}&signal=${encodeURIComponent(signal)}&f=${p.frame}`;
  } };
}

function sliderCard(node) {
  const s = node.settings;
  const big = h('div', { class: 'big' });
  const input = h('input', { type: 'range', min: s.minimum, max: s.maximum, step: s.step || (s.maximum - s.minimum) / 1000, value: s.value });
  input.addEventListener('input', () => { setControl(node, Number(input.value)); big.textContent = formatValue(Number(input.value), s.unit); });
  const num = (key) => h('input', { type: 'number', value: s[key], style: 'width:70px', onchange: (e) => { s[key] = Number(e.target.value); input.min = s.minimum; input.max = s.maximum; input.step = s.step || (s.maximum - s.minimum) / 1000; state.dirty = true; } });
  const root = h('div', { class: 'card' }, header(node, h('label', {}, 'min ', num('minimum')), h('label', {}, 'max ', num('maximum'))),
    h('div', { class: 'control' }, big, input, h('div', { class: 'note' }, `drives ${node.ports[0].signal} live`)));
  big.textContent = formatValue(Number(s.value), s.unit);
  return { root, draw: () => {} };
}

function switchCard(node) {
  const s = node.settings;
  const toggle = h('div', { class: 'toggle' + (Number(s.value) === Number(s.on) ? ' on' : '') });
  const label = h('div', { class: 'big' });
  const paint = () => { const isOn = Number(s.value) === Number(s.on); toggle.classList.toggle('on', isOn); label.textContent = `${isOn ? 'ON' : 'OFF'}  (${formatValue(Number(s.value), s.unit)})`; };
  const set = (isOn) => { setControl(node, Number(isOn ? s.on : s.off)); paint(); };
  if (s.momentary) {
    toggle.addEventListener('mousedown', () => set(true));
    window.addEventListener('mouseup', () => { if (Number(s.value) === Number(s.on)) set(false); });
  } else toggle.addEventListener('click', () => set(Number(s.value) !== Number(s.on)));
  const momentary = h('input', { type: 'checkbox', checked: !!s.momentary, onchange: (e) => { s.momentary = e.target.checked; state.dirty = true; rebuild(true); } });
  const root = h('div', { class: 'card' }, header(node, h('label', {}, momentary, ' push button')),
    h('div', { class: 'control' }, h('div', { style: 'display:flex;gap:14px;align-items:center' }, toggle, label), h('div', { class: 'note' }, `drives ${node.ports[0].signal} live`)));
  paint();
  return { root, draw: () => {} };
}

export function rebuild(force = false) {
  const nodes = scope.only((state.graph?.nodes || []).filter((n) => n.kind === 'instrument' || n.kind === 'source'), true);
  const sig = JSON.stringify(nodes.map((n) => [n.id, n.label, n.part, n.ports.map((p) => [p.name, p.signal]), n.settings?.model?.window, n.settings?.model?.mode,
    !!state.partsById?.[`devboard_${n.settings?.board}`]?.panel]));      // a project's own board comes after the project
  // after a step back the nodes are other objects: the cards must hold on to those
  if (!force && sig === signature && nodes.every((n) => !cards.has(n.id) || cards.get(n.id).node === n)) return redrawAll();
  signature = sig;
  grid.innerHTML = '';
  grid.classList.remove('solo');
  cards = new Map();
  for (const node of nodes) {
    const card = buildCard(node);
    if (!card) continue;
    card.node = node;
    dress(node, card.root, () => card.draw());
    card.root.addEventListener('mousedown', () => { state.selection = { type: 'node', id: node.id }; emit('selection'); emit('graph-changed-soft'); });
    cards.set(node.id, card);
    grid.append(card.root);
  }
  empty.classList.toggle('hidden', cards.size > 0);
  arrange();
  redrawAll();
}

export function redrawAll() {
  for (const [id, card] of cards) {
    card.root.classList.toggle('selected', state.selection?.type === 'node' && state.selection.id === id);
    try { card.draw(); } catch (error) { console.error(error); }
  }
}

export function reveal(nodeId) {
  const card = cards.get(nodeId);
  if (card) { card.root.scrollIntoView({ behavior: 'smooth', block: 'nearest' }); card.root.classList.add('selected'); }
}

on('graph-changed', () => rebuild());
on('scope', () => rebuild());
on('selection', () => redrawAll());
