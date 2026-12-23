// embeddyn Lab: the Monitor's plot of a session's telemetry (gui/traces.py). It follows the newest points, or stands still
// on a part of the record: drag to zoom, two cursors, a list of channels, a trigger with its history. Histogram, bar plot
// and spectrum are drawn by studio.js from the same part and the same channels.
import { formatValue, toast } from './store.js';
import { open as openMenu, onRightClick } from './contextmenu.js';

const $ = (id) => document.getElementById(id);
const COLORS = ['#3fa7d6', '#e3a12f', '#4caf6a', '#e5484d', '#a78bfa', '#2dd4bf', '#f97316', '#f4e04d', '#ff9ff3', '#94a3b8'];
const LEFT = 62, RIGHT = 10, TOP = 16, BOTTOM = 20, MOST = 200000;
const h = (tag, attrs = {}, ...children) => {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) if (k.startsWith('on')) node.addEventListener(k.slice(2), v); else if (v !== undefined && v !== null && v !== false) node.setAttribute(k, v === true ? '' : v);
  node.append(...children.flat(Infinity).filter((c) => c !== null && c !== undefined && c !== false));
  return node;
};
const num = (v) => (v === null || v === undefined || !Number.isFinite(v) ? '—' : String(+v.toPrecision(6)));

let api, active, drawOther;
let session = '', channels = new Map(), picked = new Map(), last = 0, busy = false, again = false, turn = 0, timer = 0, failed = '', quiet = 0;
let live = true, view = null, buffer = {}, still = null, cursors = [null, null], hover = null, drag = null, values = null, scales = [];
let trig = { times: [], count: 0, last: 0, at: -1, done: false, key: '' };

const mode = () => $('plotMode').value;
const lined = () => ['time', 'scope', 'logic'].includes(mode());
const span = () => Math.max(1e-6, Number($('monitorWindow').value) || 30);
const shown = () => [...channels.values()].filter((c) => c.on && !c.text);
const color = (name) => COLORS[[...channels.keys()].indexOf(name) % COLORS.length];
const filtered = () => $('filterExpression').value.trim() || ($('filterPipeline').value.trim() || '[]') !== '[]';
const triggered = () => $('trigMode').value !== 'off' && !!$('trigChannel').value;
const newest = () => shown().reduce((most, c) => Math.max(most, c.last), -Infinity);
const steps = (name) => mode() === 'logic' || ['logic', 'digital'].includes(channels.get(name)?.kind);
const get = (what, query = {}) => { const q = new URLSearchParams(); for (const [k, v] of Object.entries(query)) for (const one of [v].flat()) q.append(k, one); return api(`/api/sessions/${encodeURIComponent(session)}/telemetry${what ? `/${what}` : ''}?${q}`); };

/** The part of the record that is on screen. */
function range() {
  if (!live && view) return view;
  const end = newest(), pre = Number($('trigPre').value) / 100;
  if (triggered() && trig.at >= 0) { const t = trig.times[trig.at]; return [t - pre * span(), t + (1 - pre) * span()]; }
  return Number.isFinite(end) ? [end - span(), end] : [0, 1];
}

// -- reading -----------------------------------------------------------------------------------------------------------------
/** Everything again: another session, other channels, or another way to read them. */
export async function reload() {
  const my = ++turn, chosen = $('monitorSession').value;
  if (chosen !== session) { session = chosen; live = true; view = null; cursors = [null, null]; channels = new Map(); trigReset(); }
  buffer = {}; still = null; values = null;
  if (!session) { channels = new Map(); side(); table(); return draw(); }
  try {
    const { last: upto, channels: list } = await get('channels');
    if (my !== turn) return;
    channels = new Map(list.map((c) => [c.channel, { ...c, on: picked.get(c.channel) ?? channels.get(c.channel)?.on ?? true }]));
    if (channels.size > 8 && ![...picked.keys()].some((name) => channels.has(name))) [...channels.values()].forEach((c, i) => { c.on = i < 8; });
    side();
    const names = shown().map((c) => c.channel), end = newest();
    const some = names.length && !filtered();                                               // else only the place in the record
    const found = await get('view', { channel: some ? names : [], since: some ? end - 1.2 * span() : 0, until: some ? end + 1e-3 : 1, pieces: 5000, upto });
    if (my !== turn) return;
    buffer = found.traces; last = upto; failed = '';                                      // the rows behind it come with the next tick
    if (triggered()) await findTriggers();
    await refresh();
  } catch (error) { complain(error); }
}
function complain(error) { if (failed !== error.message) { toast(`Monitor: ${error.message}`, true); values = null; table(); } failed = error.message; quiet = Date.now() + 2000; }      // said once, not four times a second

/** What came since the last time; the plot moves on when it is live. */
async function tick() {
  if (busy || !session || !active() || document.hidden || Date.now() < quiet) return;
  busy = true;
  const my = turn;
  try {
    const found = await get('newer', { after: last });
    if (my !== turn) return;
    last = found.last;
    let fresh = false, grown = false;
    for (const [name, { t, v, kind }] of Object.entries(found.traces)) {
      let c = channels.get(name);
      if (!c) { channels.set(name, c = { channel: name, kind, points: 0, first: t[0], last: t[0], text: false, on: picked.get(name) ?? shown().length < 8 }); fresh = true; }
      const into = (buffer[name] ??= { t: [], v: [] }), order = into.t.length && t[0] < into.t.at(-1);
      for (let i = 0; i < t.length; i++) { into.t.push(t[i]); into.v.push(v[i]); if (t[i] >= c.last) { c.last = t[i]; c.value = v[i]; } }
      if (order || t.some((x, i) => i && x < t[i - 1])) { const all = into.t.map((x, i) => [x, into.v[i]]).sort((a, b) => a[0] - b[0]); into.t = all.map((x) => x[0]); into.v = all.map((x) => x[1]); }
      c.points += t.length; c.text = false; grown = true;
    }
    if (fresh) side(); else if (grown) sideValues();
    for (const one of Object.values(buffer)) {                                             // one point before the window stays: the line begins at the edge
      let cut = Math.max(0, one.t.length - MOST); const from = newest() - 1.2 * span();
      while (cut + 1 < one.t.length && one.t[cut + 1] < from) cut++;
      if (cut > 500 || one.t.length > MOST) { one.t.splice(0, cut); one.v.splice(0, cut); }
    }
    if (grown || fresh) { if (triggered()) await findTriggers(); if (live) { if (triggered() || filtered() || !lined()) await refresh(); else { draw(); later(measure, 700); } } }
    failed = '';
    if (found.more) setTimeout(tick, 0);
  } catch (error) { complain(error); } finally { busy = false; }
}
const waiting = new Map();
function later(work, ms) { if (!waiting.has(work)) waiting.set(work, setTimeout(() => { waiting.delete(work); work(); }, ms)); }

/** The part on screen from the server: it stands still, or is filtered, or is no line. The live plot has its points already. */
async function refresh() {
  const my = turn, [since, until] = range(), names = shown().map((c) => c.channel);
  if (again) return later(refreshSafely, 60);
  draw();
  if (!session || !names.length) return table();
  if (!lined() || filtered()) {
    const kind = lined() ? 'time' : mode();
    again = true;
    try {
      const found = await get('', { channel: names, since, until, limit: 100000, expression: $('filterExpression').value, pipeline: $('filterPipeline').value || '[]', plot: kind });
      if (my !== turn) return;
      still = { since, until, other: lined() ? null : found.plot, cut: found.total > found.read ? [found.read, found.total] : null, traces: lined() ? Object.fromEntries(found.plot.series.map((s) => [s.channel, numbers(s.x, s.y)])) : {} };
    } finally { again = false; }
  } else if (!live || triggered()) {
    again = true;
    try {
      const found = await get('view', { channel: names, since, until });
      if (my !== turn) return;
      still = found;
    } finally { again = false; }
  } else still = null;
  const now = range();
  if (now[0] !== since || now[1] !== until) later(refreshSafely, 60);                        // moved on meanwhile
  draw(); measure();
}
const refreshSafely = () => refresh().catch(complain);
const numbers = (x, y) => { const t = [], v = []; x.forEach((at, i) => { const one = typeof y[i] === 'boolean' ? Number(y[i]) : y[i]; if (typeof one === 'number' && Number.isFinite(one)) { t.push(at); v.push(one); } }); return { t, v }; };

const places = () => (cursors[0] !== null && cursors[1] !== null ? [Math.min(...cursors), Math.max(...cursors)] : range());
async function measure() {
  const names = shown().map((c) => c.channel), my = turn, [since, until] = places();
  if (!session || !names.length || !lined()) { values = null; return table(); }
  try {
    if (filtered()) values = Object.fromEntries(names.map((name) => [name, measured(still?.traces[name], since, until)]));
    else { const found = await get('measure', { channel: names, since, until }); if (my !== turn) return; values = found.channels; }
    if (cursors[0] !== null && cursors[1] === null) {
      const at = filtered() ? null : (await get('measure', { channel: names, since: cursors[0], until: cursors[0] })).channels;
      if (my !== turn) return;
      for (const name of names) values[name].a = at ? at[name].a : held(still?.traces[name], cursors[0]);
    }
    if (my === turn) table();
  } catch (error) { complain(error); }
}
/** The value that holds at a time: of the last point up to it. */
function held(trace, at) {
  if (!trace?.t.length || trace.t[0] > at) return null;
  let low = 0, high = trace.t.length;
  while (high - low > 1) { const m = (low + high) >> 1; if (trace.t[m] <= at) low = m; else high = m; }
  return trace.v[low];
}
function measured(trace, since, until) {
  let n = 0, min = Infinity, max = -Infinity, sum = 0, square = 0, first = null, end = null;
  (trace?.t || []).forEach((t, i) => { if (t < since || t > until) return; const v = trace.v[i]; n++; min = Math.min(min, v); max = Math.max(max, v); sum += v; square += v * v; first ??= t; end = t; });
  return { points: n, min: n ? min : null, max: n ? max : null, mean: n ? sum / n : null, rms: n ? Math.sqrt(square / n) : null, rate: end > first ? (n - 1) / (end - first) : null, a: held(trace, since), b: held(trace, until) };
}

// -- trigger -----------------------------------------------------------------------------------------------------------------
function trigReset(armed = null) { trig = { times: [], count: 0, last: 0, at: -1, done: false, key: '', armed }; }
const trigKey = () => ['trigChannel', 'trigLevel', 'trigSlope', 'trigHyst'].map((id) => $(id).value).join('|') + `|${span()}`;
async function findTriggers() {
  if (!triggered()) return;
  if (trig.key !== trigKey()) { trigReset(trig.armed); trig.key = trigKey(); }
  const key = trig.key, single = $('trigMode').value === 'single';
  if (single && trig.done) return;
  const found = await get('triggers', { channel: $('trigChannel').value, level: Number($('trigLevel').value) || 0, slope: $('trigSlope').value, hysteresis: Math.max(0, Number($('trigHyst').value) || 0), hold: span(), after: trig.last, previous: trig.times.at(-1) ?? '' });
  if (key !== trig.key) return;
  trig.last = found.last; trig.count += found.count;
  const chosen = trig.times[trig.at];
  trig.times = [...trig.times, ...found.times].slice(-200);
  trig.at = trig.times.indexOf(chosen);
  if (live) {                                                                              // the newest one with all its points
    const rest = (1 - Number($('trigPre').value) / 100) * span(), end = newest();
    if (single) {                                                                          // the first one since it was armed
      trig.at = trig.times.findIndex((t) => t > trig.armed && t + rest <= end);
      if (trig.at >= 0) { trig.done = true; hold(); }
    } else { trig.at = trig.times.length - 1; while (trig.at > 0 && trig.times[trig.at] + rest > end) trig.at--; }
  }
  history();
}
async function triggerChanged() {
  trigReset(newest());
  if ($('trigLevel').value === '' && shown().length && !channels.get($('trigChannel').value)?.on) $('trigChannel').value = shown()[0].channel;
  $('trigSettings').classList.toggle('hidden', $('trigMode').value === 'off');
  const c = channels.get($('trigChannel').value);
  if (triggered() && $('trigLevel').value === '' && c) {                                    // half way up
    const m = values?.[c.channel];
    $('trigLevel').value = steps(c.channel) ? 0.5 : +(m?.points ? (m.min + m.max) / 2 : c.value ?? 0).toPrecision(3);
  }
  live = true; view = null;
  try { await findTriggers(); } catch (error) { complain(error); }
  history(); await refreshSafely();
}
function capture(at) {
  if (at < 0 || at >= trig.times.length) return;
  trig.at = at; live = false;
  const pre = Number($('trigPre').value) / 100, t = trig.times[at];
  zoom([t - pre * span(), t + (1 - pre) * span()]);
  history();
}
function history() {
  const box = $('trigHistory'), on = triggered();
  box.classList.toggle('hidden', !on);
  if (!on) return;
  const state = !trig.times.length ? 'Waiting: the signal has not crossed the level' : `${trig.count} trigger${trig.count === 1 ? '' : 's'}${trig.count > trig.times.length ? `, the last ${trig.times.length} listed` : ''}`;
  const top = box.querySelector('.mon-times')?.scrollTop || 0;
  box.replaceChildren(h('h4', {}, 'Triggers'), h('div', { class: 'small' }, state),
    h('div', { class: 'mon-times' }, trig.times.map((t, i) => h('button', { class: i === trig.at ? 'on' : '', title: 'Show the record around this trigger', onclick: () => capture(i) }, clock(t, 0.001))).reverse()));
  box.querySelector('.mon-times').scrollTop = top;
}

// -- moving about ------------------------------------------------------------------------------------------------------------
function zoom(to) {
  const wide = to[1] - to[0];
  if (!(wide > 1e-7)) return;
  live = false; view = to; buttons(); draw(); clearTimeout(zoom.later); zoom.later = setTimeout(refreshSafely, 120);
}
function hold() { view = range(); live = false; buttons(); refreshSafely(); }
function follow() { live = true; view = null; if (trig.done) trigReset(newest()); buttons(); findTriggers().then(refresh).catch(complain); }
function whole() {
  const all = shown(); if (!all.length) return;
  const a = Math.min(...all.map((c) => c.first)), b = Math.max(...all.map((c) => c.last)), pad = (b - a) * 0.01 || 0.5;
  zoom([a - pad, b + pad]);
}
function cursor(k, at) { cursors[k] = at; if (k === 1 && cursors[0] === null) cursors[0] = at; draw(); measure(); }
function buttons() { $('pausePlot').textContent = live ? 'Hold' : 'Live'; $('pausePlot').classList.toggle('primary', !live); $('monitorState').textContent = !session ? '' : live ? (triggered() ? 'follows the trigger' : 'follows the newest point') : 'stands still; recording goes on'; }

// -- drawing -----------------------------------------------------------------------------------------------------------------
const nice = (raw) => { const power = 10 ** Math.floor(Math.log10(raw)); return [1, 2, 5, 10].map((m) => m * power).find((s) => s >= raw * 0.999); };
/** A time of the record: of the day when it is one, else seconds. */
function clock(t, step) {
  const digits = Math.max(0, Math.min(6, -Math.floor(Math.log10(step) + 1e-9)));
  if (Math.abs(t) < 1e8) return `${t.toFixed(digits)} s`;
  const unit = 10 ** digits, ticks = Math.round(t * unit), whole = Math.floor(ticks / unit);
  return new Date(whole * 1000).toLocaleTimeString([], { hour12: false }) + (digits ? `.${String(ticks - whole * unit).padStart(digits, '0')}` : '');
}
/** A time from the trigger, in the unit that suits the steps of the axis. */
const apart = (t, step) => { const [by, unit] = step >= 0.05 ? [1, 's'] : step >= 5e-5 ? [1e3, 'ms'] : [1e6, 'µs']; return `${t > 0 ? '+' : '−'}${+Math.abs(t * by).toPrecision(6)} ${unit}`; };
const toX = (t, w) => { const [a, b] = range(); return LEFT + ((t - a) / (b - a)) * (w - LEFT - RIGHT); };
const fromX = (x, w) => { const [a, b] = range(); return a + ((x - LEFT) / (w - LEFT - RIGHT)) * (b - a); };
const trace = (name) => (still && (!live || triggered() || filtered()) ? still.traces[name] : live || !still ? buffer[name] : null);

export function draw() {
  const canvas = $('plotCanvas'), ratio = window.devicePixelRatio || 1, w = canvas.clientWidth, high = canvas.clientHeight;
  buttons();
  if (!w || !high || !active()) return;
  const names = shown().map((c) => c.channel);
  if (session && names.length && !lined() && still?.other) { drawOther(still.other, color); return note(); }
  canvas.width = w * ratio; canvas.height = high * ratio;
  const c = canvas.getContext('2d'); c.scale(ratio, ratio);
  c.fillStyle = '#0c0e11'; c.fillRect(0, 0, w, high); c.font = '10px system-ui, sans-serif'; c.fillStyle = '#8b949e'; c.textAlign = 'center';
  scales = [];
  const say = !session ? 'Choose a session. Emulation starts one, and any program can send points to it.' : !channels.size ? 'No telemetry yet. Watch a firmware variable (below), or let the firmware print a line such as  Embeddyn:temperature=21.5' : !names.length ? 'No channel is ticked in the list.' : '';
  if (say) { c.font = '12px system-ui, sans-serif'; c.fillText(say, w / 2, high / 2); return note(); }
  if (!lined()) return note();
  const [a, b] = range(), logic = mode() === 'logic', lanes = logic || $('monitorLanes').checked ? names.map((n) => [n]) : [names];
  const at0 = triggered() && trig.at >= 0 ? trig.times[trig.at] : null, zero = at0 !== null && at0 >= a && at0 <= b ? at0 : null;
  const step = nice((b - a) / Math.max(2, (w - LEFT - RIGHT) / 110)), from = zero ?? 0;
  for (let k = Math.ceil((a - from) / step - 1e-6), i = 0; from + k * step <= b && i < 100; k++, i++) {
    const x = Math.round(toX(from + k * step, w)) + 0.5;
    c.strokeStyle = '#20262d'; c.beginPath(); c.moveTo(x, TOP); c.lineTo(x, high - BOTTOM); c.stroke();
    if (x > LEFT + 20 && x < w - 40) c.fillText(zero !== null ? (k ? apart(k * step, step) : 'trigger') : clock(k * step, step), x, high - 6);
  }
  const tall = (high - TOP - BOTTOM) / lanes.length;
  lanes.forEach((list, lane) => {
    const top = TOP + lane * tall + (lane ? 4 : 0), bottom = TOP + (lane + 1) * tall - (lanes.length > 1 ? 4 : 0);
    let low = Infinity, up = -Infinity;
    if (logic) { low = -0.2; up = 1.2; } else for (const name of list) { const one = trace(name); if (one) for (let i = 0; i < one.t.length; i++) { if (one.t[i] > b) break; if (one.t[i] < a && !(one.t[i + 1] >= a || (i === one.t.length - 1 && steps(name)))) continue; low = Math.min(low, one.v[i]); up = Math.max(up, one.v[i]); } }
    if (low > up) { low = 0; up = 1; }
    if (mode() === 'scope') { up = Math.max(Math.abs(low), Math.abs(up)) || 1; low = -up; }
    if (!logic) { const pad = (up - low) * 0.06 || Math.abs(up) * 0.1 || 1; low -= pad; up += pad; }
    const Y = (v) => bottom - ((v - low) / (up - low)) * (bottom - top);
    scales.push({ list, low, up, top, bottom });
    c.textAlign = 'right';
    if (logic) { c.fillStyle = color(list[0]); c.fillText(list[0].slice(0, 10), LEFT - 6, (top + bottom) / 2 + 3); }
    else { const s = nice((up - low) / Math.max(1.2, (bottom - top) / 34)); c.fillStyle = lanes.length > 1 ? color(list[0]) : '#8b949e'; for (let k = Math.ceil(low / s); k * s <= up; k++) { const y = Math.round(Y(k * s)) + 0.5; c.strokeStyle = k ? '#20262d' : '#3a444f'; c.beginPath(); c.moveTo(LEFT, y); c.lineTo(w - RIGHT, y); c.stroke(); c.fillText(num(k * s), LEFT - 5, y + 3); } }
    if (lane) { c.strokeStyle = '#2c343d'; c.beginPath(); c.moveTo(0, top - 4); c.lineTo(w, top - 4); c.stroke(); }
    c.save(); c.beginPath(); c.rect(LEFT, top - 1, w - LEFT - RIGHT, bottom - top + 2); c.clip(); c.lineJoin = 'round';
    for (const name of list) line(c, trace(name), name, w, Y, logic, a, b);
    if (triggered() && list.includes($('trigChannel').value) && !filtered()) { const y = Y(logic ? 0.5 : Number($('trigLevel').value) || 0); c.setLineDash([5, 4]); c.strokeStyle = '#e6edf388'; c.lineWidth = 1; c.beginPath(); c.moveTo(LEFT, y); c.lineTo(w - RIGHT, y); c.stroke(); c.setLineDash([]); }
    c.restore();
  });
  c.save(); c.beginPath(); c.rect(LEFT, 0, w - LEFT - RIGHT, high - BOTTOM); c.clip(); c.lineWidth = 1; c.textAlign = 'left';
  cursors.forEach((t, k) => { if (t === null) return; const x = toX(t, w); c.strokeStyle = c.fillStyle = k ? '#ffd166' : '#e6edf3'; c.beginPath(); c.moveTo(x, TOP - 6); c.lineTo(x, high - BOTTOM); c.stroke(); c.fillText('AB'[k], x + 3, TOP - 4); });
  if (hover !== null && !drag) { const x = toX(hover, w); c.strokeStyle = '#ffffff30'; c.beginPath(); c.moveTo(x, TOP); c.lineTo(x, high - BOTTOM); c.stroke(); }
  if (drag?.kind === 'zoom') { c.fillStyle = '#4cc2ff30'; c.fillRect(Math.min(drag.from, drag.to), TOP, Math.abs(drag.to - drag.from), high - TOP - BOTTOM); }
  c.restore();
  note();
}

/** One curve; of the points that share a column of the screen only the first, the extremes and the last are drawn. */
function line(c, one, name, w, Y, logic, a, b) {
  if (!one?.t.length) return;
  const { t, v } = one, hard = steps(name), y = (i) => Y(logic ? (v[i] ? 1 : 0) : v[i]);
  let i = 0, end = t.length - 1, seen = 0;
  while (i < end && t[i + 1] < a) i++;
  while (end > i && t[end - 1] > b) end--;
  c.strokeStyle = c.fillStyle = color(name); c.lineWidth = 1.5; c.beginPath();
  const first = i;
  let before = null;
  for (; i <= end; i++) {
    const x = toX(t[i], w), column = Math.round(x), begin = i;
    let low = i, up = i;
    while (i < end && Math.round(toX(t[i + 1], w)) === column) { i++; if (v[i] < v[low]) low = i; if (v[i] > v[up]) up = i; }
    if (before === null) c.moveTo(x, y(begin)); else { if (hard) c.lineTo(x, before); c.lineTo(x, y(begin)); }
    if (i > begin) { c.lineTo(x, y(Math.min(low, up))); c.lineTo(x, y(Math.max(low, up))); c.lineTo(x, y(i)); }
    before = y(i); seen++;
  }
  if (hard && t[end] < b) c.lineTo(toX(Math.min(b, Math.max(t[end], newest())), w), before);           // a level holds
  c.stroke();
  if (seen <= 60 && !hard) for (let k = first; k <= end; k++) { c.beginPath(); c.arc(toX(t[k], w), y(k), 2.4, 0, 2 * Math.PI); c.fill(); }
}

function note() {
  const box = $('plotLegend'), [a, b] = session ? range() : [0, 1], where = [];
  if (session && lined()) {
    if (cursors[0] !== null) where.push(`A ${clock(cursors[0], 1e-4)}`);
    if (cursors[1] !== null) { const d = cursors[1] - cursors[0]; where.push(`B ${clock(cursors[1], 1e-4)}`, `B − A = ${formatValue(d, 's')}${d ? ` = ${formatValue(1 / Math.abs(d), 'Hz')}` : ''}`); }
    if (hover !== null) where.push(`${clock(hover, 1e-3)}: ${shown().map((c) => `${c.channel} ${num(held(trace(c.channel), hover))}`).join(', ')}`);
    if (!where.length) where.push('Drag to look closer, wheel to zoom, Alt+drag to move, double-click for the whole record. Click sets cursor A, Shift+click cursor B.');
    where.unshift(`${formatValue(b - a, 's')} shown`);
  }
  if (still?.cut && (filtered() || !lined())) where.push(`only the newest ${still.cut[0].toLocaleString()} of ${still.cut[1].toLocaleString()} points: choose a shorter part`);
  box.replaceChildren(...where.map((text) => h('span', {}, text)));
}

function table() {
  const box = $('plotStats'), list = shown().filter((c) => values?.[c.channel]);
  if (!list.length) return box.replaceChildren();
  const [A, B] = cursors, both = A !== null && B !== null, turned = both && A > B;
  const head = ['Channel', ...(A !== null ? ['at A'] : []), ...(both ? ['at B', 'B − A'] : []), 'Smallest', 'Largest', 'Peak to peak', 'Mean', 'RMS', 'Points', 'Points a second'];
  box.replaceChildren(h('div', { class: 'small' }, `${both ? 'Between the cursors' : 'In the part shown'}${filtered() ? ', after the filter' : ''}. Every point counts the same.`), h('table', { class: 'mon-table' }, h('tr', {}, head.map((t) => h('th', {}, t))), list.map((c) => {
    const m = values[c.channel], a = both && turned ? m.b : m.a, b = turned ? m.a : m.b;
    return h('tr', {}, h('td', { style: `color:${color(c.channel)}` }, c.channel), A !== null && h('td', {}, num(a)), both && [h('td', {}, num(b)), h('td', {}, num(a === null || b === null ? null : b - a))],
      [m.min, m.max, m.max === null ? null : m.max - m.min, m.mean, m.rms].map((v) => h('td', {}, num(v))), h('td', {}, m.points.toLocaleString()), h('td', {}, m.rate === null ? '—' : String(+m.rate.toPrecision(4))));
  })));
}

const latest = (c) => (c.text ? String(c.value) : num(c.value));
function side() {
  const all = [...channels.values()], set = (c, on) => { c.on = on; picked.set(c.channel, on); };
  $('monitorList').replaceChildren(...(all.length ? [h('div', { class: 'mon-all' }, h('button', { class: 'mini', onclick: () => { all.forEach((c) => set(c, true)); side(); reload(); } }, 'All'), h('button', { class: 'mini', onclick: () => { all.forEach((c) => set(c, false)); side(); reload(); } }, 'None')),
    all.map((c) => h('label', { title: c.text ? 'Text: it cannot be drawn' : `${c.kind}, ${c.points.toLocaleString()} points. Double-click: only this one`, ondblclick: (e) => { e.preventDefault(); all.forEach((o) => set(o, o === c)); side(); reload(); } },
      h('input', { type: 'checkbox', checked: c.on && !c.text, disabled: c.text, onchange: (e) => { set(c, e.target.checked); reload(); } }), h('i', { style: `background:${c.text ? 'transparent' : color(c.channel)}` }), h('span', {}, c.channel), h('b', { 'data-value': c.channel }, latest(c))))].flat() : [h('div', { class: 'small' }, 'No channel yet')]));
  const list = $('trigChannel'), kept = list.value, usable = all.filter((c) => !c.text);
  list.replaceChildren(...usable.map((c) => h('option', { value: c.channel }, c.channel)));
  if (usable.some((c) => c.channel === kept)) list.value = kept;
}
function sideValues() { for (const box of $('monitorList').querySelectorAll('[data-value]')) { const c = channels.get(box.dataset.value); if (c) box.textContent = latest(c); } }

// -- the page ----------------------------------------------------------------------------------------------------------------
function save() {
  const [since, until] = range(), names = shown().map((c) => c.channel);
  if (!names.length) return toast('No channel is shown', true);
  const q = new URLSearchParams({ since, until }); names.forEach((n) => q.append('channel', n));
  h('a', { href: `/api/studio/sessions/${encodeURIComponent(session)}/telemetry/csv?${q}`, download: 'telemetry.csv' }).click();
}
const picture = () => h('a', { href: $('plotCanvas').toDataURL('image/png'), download: 'monitor.png' }).click();

function menu(event) {
  const canvas = $('plotCanvas'), box = canvas.getBoundingClientRect(), e = event || { clientX: box.left + box.width / 2, clientY: box.top + box.height / 2 }, t = fromX(e.clientX - box.left, box.width), y = e.clientY - box.top;
  const lane = scales.find((s) => y >= s.top && y <= s.bottom), name = lane && (lane.list.includes($('trigChannel').value) ? $('trigChannel').value : lane.list[0]), level = lane && mode() !== 'logic' ? lane.low + ((lane.bottom - y) / (lane.bottom - lane.top)) * (lane.up - lane.low) : null;
  openMenu(e.clientX, e.clientY, ['Plot', { label: 'Follow the newest point', keys: 'Space', off: live, work: follow }, { label: 'Hold', keys: 'Space', off: !live, work: hold }, { label: 'Whole record', keys: 'F', work: whole }, null,
    { label: 'Cursor A here', keys: 'click', work: () => cursor(0, t) }, { label: 'Cursor B here', keys: 'Shift+click', work: () => cursor(1, t) }, { label: 'Zoom to the cursors', off: cursors[1] === null || cursors[0] === cursors[1], work: () => zoom([Math.min(...cursors), Math.max(...cursors)]) }, { label: 'No cursors', keys: 'Esc', off: cursors[0] === null, work: () => { cursors = [null, null]; draw(); measure(); } }, null,
    { label: level === null ? 'Trigger level here' : `Trigger on ${name} at ${num(+level.toPrecision(3))}`, off: level === null, work: () => { $('trigChannel').value = name; $('trigLevel').value = +level.toPrecision(3); if ($('trigMode').value === 'off') $('trigMode').value = 'normal'; triggerChanged(); } }, null,
    { label: 'Save this part as CSV', work: save }, { label: 'Save as picture', work: picture }], canvas);
}

export function install(host) {
  ({ api, active, drawOther } = host);
  const canvas = $('plotCanvas');
  $('monitorSession').onchange = reload;
  for (const id of ['filterExpression', 'filterPipeline', 'plotMode']) $(id).onchange = () => { still = null; reload(); };
  $('monitorWindow').onchange = () => { live = true; view = null; reload().then(triggered() ? triggerChanged : null); };
  $('monitorLanes').onchange = draw;
  $('refreshPlot').onclick = whole;
  $('pausePlot').onclick = () => (live ? hold() : follow());
  $('plotCsv').onclick = save; $('plotPng').onclick = picture;
  for (const id of ['trigMode', 'trigLevel', 'trigSlope', 'trigHyst', 'trigPre']) $(id).onchange = triggerChanged;
  $('trigChannel').onchange = () => { $('trigLevel').value = ''; triggerChanged(); };
  const place = (e) => { const w = canvas.clientWidth; return Math.max(LEFT, Math.min(w - RIGHT, e.clientX - canvas.getBoundingClientRect().left)); };
  canvas.addEventListener('mousedown', (e) => {
    if (e.button > 1 || !session || !lined() || !shown().length) return;
    e.preventDefault(); canvas.focus();
    const x = place(e), near = e.button || e.altKey || e.shiftKey ? -1 : cursors.findIndex((t) => t !== null && Math.abs(toX(t, canvas.clientWidth) - x) < 5);
    drag = near >= 0 ? { kind: 'cursor', near } : e.button === 1 || e.altKey ? { kind: 'pan', from: x, range: range() } : { kind: 'zoom', from: x, to: x };
  });
  window.addEventListener('mousemove', (e) => {
    if (!active()) return;
    const w = canvas.clientWidth;
    if (drag) {
      const x = place(e);
      if (drag.kind === 'zoom') { drag.to = x; draw(); }
      else if (drag.kind === 'cursor') { cursors[drag.near] = fromX(x, w); draw(); }
      else { const [a, b] = drag.range, d = ((drag.from - x) / (w - LEFT - RIGHT)) * (b - a); if (d) zoom([a + d, b + d]); }
      return;
    }
    const x = e.clientX - canvas.getBoundingClientRect().left, next = e.target === canvas && x >= LEFT && x <= w - RIGHT && session && lined() ? fromX(x, w) : null;
    if (next !== hover) { hover = next; draw(); }
  });
  window.addEventListener('mouseup', (e) => {
    const d = drag; drag = null;
    if (!d) return;
    const w = canvas.clientWidth;
    if (d.kind === 'cursor') return void measure();
    if (d.kind !== 'zoom') return;
    if (Math.abs(d.to - d.from) > 5) zoom([Math.min(d.from, d.to), Math.max(d.from, d.to)].map((x) => fromX(x, w)));
    else { if (live) hold(); cursor(e.shiftKey ? 1 : 0, fromX(d.from, w)); }
  });
  canvas.addEventListener('dblclick', () => { cursors = [null, null]; whole(); });
  canvas.addEventListener('wheel', (e) => { if (!session || !lined()) return; e.preventDefault(); const t = fromX(place(e), canvas.clientWidth), k = Math.exp(e.deltaY * 0.0015), [a, b] = range(); zoom([t + (a - t) * k, t + (b - t) * k]); }, { passive: false });
  canvas.addEventListener('keydown', (e) => {
    const [a, b] = range(), d = (b - a) / 5, keys = { f: whole, F: whole, ' ': () => (live ? hold() : follow()), ArrowLeft: () => zoom([a - d, b - d]), ArrowRight: () => zoom([a + d, b + d]), Escape: () => { cursors = [null, null]; draw(); measure(); } };
    if (!keys[e.key] || e.ctrlKey || e.metaKey || e.altKey || !session) return;
    e.preventDefault(); keys[e.key]();
  });
  onRightClick(canvas, menu);
  new ResizeObserver(draw).observe(canvas);
  clearInterval(timer); timer = setInterval(tick, 250);
  side(); history(); draw();
}
