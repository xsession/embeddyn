// embeddyn Lab: the FPGA debug workspace (gui/fpgadebug.py, mechatronics/fpga/). The design in an emulated FPGA is held at a clock edge while
// the whole run waits: its signals by name, a record of the last clocks, and the C program of a processor inside it.
import { pickPath } from './browse.js';
import { api, emit, on, state, toast } from './store.js';
import { showWorkspace } from './studio.js';

const $ = (id) => document.getElementById(id);
const h = (tag, attrs = {}, ...children) => {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) if (k.startsWith('on')) node[k] = v; else if (v !== undefined && v !== null && v !== false) node.setAttribute(k, v === true ? '' : v);
  node.append(...children.flat(Infinity).filter((c) => c !== null && c !== undefined && c !== false));
  return node;
};
const ask = (body) => api('fpgadebug', body).catch((error) => { throw new Error(error.message.replace(/^\w+Error: /, '')); });
const trying = (work) => async (...a) => { try { return await work(...a); } catch (error) { toast(error.message, true); return undefined; } };
const active = () => $('ws-fpgadebug').classList.contains('active');
const live = () => ['starting', 'running', 'paused'].includes(state.session?.status);
const mine = () => Boolean(run && live() && state.session?.session === run);
const stopped = () => Boolean(now?.ready && now.stopped);

let parts = [], part = '', model = '', run = null;                          // the run that was started for the debugger
let about = null, now = null, busy = false, shownWave = null;    // what stays the same; the last answer
let files = [], file = -1, source = null, shownPlace = '';
let filter = '', memory = '', base = localStorage.getItem('embeddynFpgaBase') || '16';
let view = { clocks: 60, end: null }, cursor = null;            // the record: how many clocks are shown, the last of them (null: the newest)
const editing = () => document.activeElement?.closest?.('#ws-fpgadebug') && /^(INPUT|SELECT|TEXTAREA)$/.test(document.activeElement.tagName);

// -- what is kept for the next run, for each design ----------------------------------------------------------------------------------------
const keyOf = () => `embeddynFpgaDebug.${about?.name || ''}${about && about.model !== 'rtl' ? `.${about.model}` : ''}`;
const kept = () => { try { return JSON.parse(localStorage.getItem(keyOf())) || {}; } catch { return {}; } };
function keep() {
  if (!now?.ready) return;
  localStorage.setItem(keyOf(), JSON.stringify({ watch: now.watched.map((s) => s.name), breaks: now.breaks.map((b) => b.text), stops: now.processor?.stops.map((s) => s.text) || [] }));
}
async function restore() {
  const was = kept(), names = new Set(about.signals.map((s) => s.name)), known = (n) => names.has(n) || names.has(n.replace(/\[\d+\]$/, ''));
  const top = about.signals.filter((s) => !s.name.includes('.') && !s.constant && !s.count && s.bits <= 64 && s.name !== about.clock), port = (s) => about.ports.includes(s.name);
  const first = [...top.filter(port), ...top.filter((s) => !port(s))].slice(0, 8).map((s) => s.name), wide = top.find((s) => port(s) && s.bits > 2);
  $('fgd-break').placeholder = wide ? `${wide.name} == 5` : top[0] ? `changes(${top[0].name})` : '';
  await act({ do: 'watch', names: was.watch ? was.watch.filter(known) : first }, false);
  for (const text of was.breaks || []) await act({ do: 'break-add', text }, false).catch(() => {});
  for (const where of was.stops || []) if (now.processor?.program) await act({ do: 'stop-add', where }, false).catch(() => {});
}

// -- the run -------------------------------------------------------------------------------------------------------------------------------
async function look() {
  if (busy || !mine() || (!active() && now?.ready)) return;
  busy = true;
  const asked = run, before = acted;
  try {
    const next = await ask({ do: 'look', session: run, about: !about, memory });
    if (asked !== run || before !== acted) return;               // an answer from before the last click
    const began = next.ready && !about;
    if (next.about) { about = next.about; list(); }
    now = next;
    if (began) { await restore(); list(); await openFiles(); }
    draw();
  } catch (error) { if (mine()) $('fgd-said').textContent = error.message; } finally { busy = false; }
}
let acted = 0, turn = Promise.resolve();
/** One after the other: a quick second click works on what the first one made. */
const inTurn = (work) => { const next = turn.then(work); turn = next.catch(() => {}); return next; };
async function act(body, show = true) {
  acted += 1;
  now = await ask({ session: run, memory, ...body });
  if (show) { keep(); draw(); }
  return now;
}
const doing = (what, more = {}) => trying(async () => { if (!mine() || !now?.ready) return; $('fgd-said').textContent = ''; view.end = null; await act({ do: what, ...more }); });

async function start() {
  if (!part) return;
  if (live()) {
    $('fgd-said').textContent = 'ending the run before…';
    await api('control', { session: state.session.session, action: 'stop' });
    for (let n = 0; n < 100 && live(); n += 1) await new Promise((done) => setTimeout(done, 100));
    if (live()) throw new Error('the run before does not end: press Stop in the toolbar');
  }
  forget();
  wanted = part;
  $('fgd-said').textContent = 'starting…';
  emit('run-request', { debug: part, debug_model: model });
}
let wanted = '';
function forget() { run = null; about = null; now = null; source = null; files = []; file = -1; shownPlace = ''; shownWave = null; cursor = null; view.end = null; }
on('run-started', () => {
  forget();
  if (wanted) { run = state.session.session; wanted = ''; }
  draw();
});
on('run-ended', () => { if (state.session?.session === run) { $('fgd-said').textContent = state.session.error || ''; now = null; draw(); } });

async function lookForParts() {
  const found = state.graph ? await ask({ do: 'parts', graph: state.graph }).catch(() => ({ parts: [] })) : { parts: [] };
  parts = found.parts;
  if (!parts.some((p) => p.id === part)) part = parts[0]?.id || '';
  draw();
}
/** From the schematic: this part in the debugger. */
export function debugFpga(node) { part = node.spec.options.fpga === true ? node.spec.options.of : node.id; showWorkspace('fpgadebug'); }
/** A board with an FPGA in it, or the FPGA itself as a part of its board (`fpga: true`). */
export const hasFpga = (node) => { const o = node?.kind === 'instance' ? node.spec?.options || {} : {}; return o.backend === 'renode' ? Boolean(o.fpga?.design) : o.backend === 'renode-part' && o.fpga === true; };

// -- numbers ---------------------------------------------------------------------------------------------------------------------------------
function shown(hex, bits) {
  if (bits === 1) return hex;
  const value = BigInt(`0x${hex}`);
  if (base === '10') return value.toString();
  if (base === '2') return value.toString(2).padStart(bits, '0');
  if (base === 's') return (value >> BigInt(bits - 1) ? value - (1n << BigInt(bits)) : value).toString();
  return `0x${hex.padStart(Math.ceil(bits / 4), '0')}`;
}
const time = (clock) => { const t = clock / (now?.clock_hz || about?.clock_hz || 1); return t < 1e-3 ? `${+(t * 1e6).toFixed(3)} µs` : t < 1 ? `${+(t * 1e3).toFixed(4)} ms` : `${+t.toFixed(5)} s`; };

// -- the signals ----------------------------------------------------------------------------------------------------------------------------
function list() {
  const box = $('fgd-signals'), at = box.scrollTop, words = filter.toLowerCase().split(/\s+/).filter(Boolean);
  if (!about) { box.replaceChildren(); return; }
  const watched = new Set((now?.watched || []).map((s) => s.name)), groups = new Map();
  let count = 0;
  for (const s of about.signals) {
    if (words.length ? !words.every((w) => s.name.toLowerCase().includes(w)) : s.constant) continue;
    count += 1;
    if (count > 400) continue;
    const dot = s.name.lastIndexOf('.'), where = dot < 0 ? '' : s.name.slice(0, dot);
    if (!groups.has(where)) groups.set(where, []);
    groups.get(where).push([s, s.name.slice(dot + 1)]);
  }
  const closed = new Set([...box.querySelectorAll('details:not([open])')].map((d) => d.dataset.where)), had = box.childElementCount > 0;
  const deep = (where) => (where ? where.split('.').length : 0);
  box.replaceChildren(...[...groups].sort((a, b) => a[0].localeCompare(b[0])).map(([where, rows]) => h('details', { 'data-where': where, open: words.length > 0 || (had ? !closed.has(where) : deep(where) < 2) },
    h('summary', { title: where || about.name }, where || about.name), rows.map(([s, name]) => h('button', {
      type: 'button', class: 'hl-row', 'aria-pressed': watched.has(s.name) ? 'true' : 'false',
      title: s.count ? `${s.name}: ${s.count} words of ${s.bits} bits. Click to watch one of them` : `${s.name}. Click to ${watched.has(s.name) ? 'stop watching it' : 'watch it'}`,
      onclick: trying(() => inTurn(() => toggle(s))) }, h('span', {}, name), h('small', {}, s.count ? `${s.bits} × ${s.count}` : s.bits > 1 ? `${s.bits}` : ''))))),
    count > 400 ? h('p', { class: 'hl-note fgd-pad' }, `${count - 400} more: type a part of a name.`) : count ? '' : h('p', { class: 'hl-note fgd-pad' }, 'No signal has this in its name.'));
  box.scrollTop = at;
}
async function toggle(s) {
  if (!mine() || !now?.ready) return;
  let name = s.name;
  if (s.count) name = `${s.name}[${s.first}]`;
  const names = now.watched.map((w) => w.name);
  await act({ do: 'watch', names: names.includes(name) ? names.filter((n) => n !== name) : [...names, name] });
  if (s.count && !names.includes(name)) toast(`${name} is watched. Click its name in the record to choose another word`);
  list();
}
async function rename(name) {                                   // of an array: another word
  const match = name.match(/^(.*)\[(\d+)\]$/);
  if (!match) { filter = $('fgd-filter').value = name; list(); return; }
  const { askText } = await import('./browse.js'), next = await askText({ title: match[1], label: 'Which word', value: match[2] });
  if (next === null || !/^\d+$/.test(next.trim())) return;
  await act({ do: 'watch', names: now.watched.map((w) => (w.name === name ? `${match[1]}[${next.trim()}]` : w.name)) });
}

// -- the record of the last clocks ----------------------------------------------------------------------------------------------------------
const ROW = 26, HEAD = 20;
function values() {
  const box = $('fgd-values');
  if (box.contains(document.activeElement) && document.activeElement.tagName === 'INPUT') return;
  const at = cursor !== null && shownWave ? cursor : null;
  box.replaceChildren(h('div', { class: 'fgd-head' }, at === null ? '' : `clock ${at}`), ...(now?.watched || []).map((s) => {
    const old = at === null ? null : valueAt(shownWave.signals.find((w) => w.name === s.name), at);
    const text = shown(old ?? s.value, s.bits);
    return h('div', { class: 'fgd-value' },
      h('button', { type: 'button', class: 'fgd-name', title: `${s.name}: ${s.bits} bit${s.bits > 1 ? 's' : ''}`, onclick: trying(() => inTurn(() => rename(s.name))) }, s.name),
      h('button', { type: 'button', class: 'fgd-now', disabled: !stopped() || at !== null, title: stopped() ? 'Click to set another value' : '', 'aria-label': `Value of ${s.name}`, onclick: (e) => change(e.currentTarget, s) }, text),
      h('button', { type: 'button', class: 'fgd-x', title: 'Do not watch it', 'aria-label': `Do not watch ${s.name}`, onclick: trying(() => inTurn(async () => { await act({ do: 'watch', names: now.watched.map((w) => w.name).filter((n) => n !== s.name) }); list(); })) }, '×'));
  }));
}
function change(button, s) {
  const box = h('input', { value: shown(s.value, s.bits), spellcheck: 'false', 'aria-label': `New value of ${s.name}` });
  let done = false;
  const end = trying(async (put) => {
    if (done) return;
    done = true;
    const text = box.value.trim();
    box.remove();
    if (put && text && text !== shown(s.value, s.bits)) await act({ do: 'write', name: s.name, value: base === '2' && /^[01]+$/.test(text) && s.bits > 1 ? `0b${text}` : text });
    values();
  });
  box.onkeydown = (e) => { if (e.key === 'Enter') end(true); if (e.key === 'Escape') end(false); e.stopPropagation(); };
  box.onblur = () => end(false);
  button.replaceWith(box); box.select();
}
function valueAt(signal, clock) {
  if (!signal) return null;
  let found = null;
  for (const [at, v] of signal.changes) { if (at > clock) break; found = v; }
  return found;
}
function span() {
  const w = shownWave, last = view.end ?? w.last, count = Math.max(4, view.clocks);
  return [last - count + 1, last + 1];
}
function drawWave() {
  const canvas = $('fgd-wave'), ratio = window.devicePixelRatio || 1, rows = now?.watched || [], width = canvas.parentElement.clientWidth - $('fgd-values').offsetWidth;
  const height = HEAD + ROW * rows.length + 4;
  canvas.style.width = `${Math.max(50, width)}px`; canvas.style.height = `${height}px`;
  canvas.width = Math.max(50, width) * ratio; canvas.height = height * ratio;
  const c = canvas.getContext('2d'), css = getComputedStyle(document.documentElement), color = (n) => css.getPropertyValue(n).trim();
  c.scale(ratio, ratio); c.clearRect(0, 0, width, height);
  if (!shownWave || !rows.length) return;
  c.globalAlpha = stopped() ? 1 : 0.45;
  c.font = `10px ${color('--mono') || 'monospace'}`; c.textBaseline = 'middle';
  const [from, to] = span(), x = (clock) => ((clock - from) / (to - from)) * width, one = width / (to - from);
  const step = [1, 2, 5, 10, 20, 50, 100, 200, 500, 1000].find((n) => n * one > 70) || 1000;
  for (let clock = Math.ceil(from / step) * step; clock < to; clock += step) {
    if (clock < 0) continue;
    c.strokeStyle = color('--line-soft'); c.beginPath(); c.moveTo(x(clock), HEAD - 4); c.lineTo(x(clock), height); c.stroke();
    c.fillStyle = color('--muted'); c.fillText(String(clock), x(clock) + 3, 9);
  }
  rows.forEach((row, n) => {
    const top = HEAD + n * ROW + 5, low = top + ROW - 10, signal = shownWave.signals.find((s) => s.name === row.name);
    if (!signal) { c.fillStyle = color('--muted'); c.fillText(row.bits > 64 ? 'wider than 64 bits: only its value now' : 'recorded from the next clock on', 6, (top + low) / 2); return; }
    const first = Math.max(from, shownWave.first);
    c.strokeStyle = c.fillStyle = color(row.bits === 1 ? '--ok' : '--accent2'); c.lineWidth = 1.3; c.beginPath();
    let before = null;
    signal.changes.forEach(([at, v], k) => {
      const next = signal.changes[k + 1]?.[0] ?? shownWave.last + 1;
      if (next <= first || at >= to) { before = v; return; }
      const a = x(Math.max(at, first)), b = x(Math.min(next, to));
      if (row.bits === 1) {
        const y = v === '0' ? low : top;
        if (before !== null && before !== v && at >= first) { c.moveTo(a, before === '0' ? low : top); c.lineTo(a, y); } else c.moveTo(a, y);
        c.lineTo(b, y);
      } else {
        const slope = Math.min(3, (b - a) / 3), mid = (top + low) / 2;
        c.moveTo(a, mid); c.lineTo(a + slope, top); c.lineTo(b - slope, top); c.lineTo(b, mid); c.lineTo(b - slope, low); c.lineTo(a + slope, low); c.lineTo(a, mid);
        const text = shown(v, row.bits);
        if (c.measureText(text).width < b - a - 10) { c.save(); c.fillStyle = color('--text'); c.fillText(text, a + 6, mid + 0.5); c.restore(); }
      }
      before = v;
    });
    c.stroke();
  });
  if (cursor !== null && cursor >= from && cursor < to) { c.strokeStyle = color('--accent'); c.lineWidth = 1; c.beginPath(); c.moveTo(x(cursor + 0.5), 0); c.lineTo(x(cursor + 0.5), height); c.stroke(); }
}
function zoom(factor, at = 1) {
  if (!shownWave) return;
  const [from, to] = span(), keepAt = from + at * (to - from), count = Math.min(2000, Math.max(8, Math.round(view.clocks * factor)));
  view.clocks = count;
  const end = Math.round(keepAt + (1 - at) * count) - 1;
  view.end = end >= shownWave.last - Math.max(1, count * 0.03) ? null : end;      // near the newest it stays there
  drawWave();
}
function mouse() {
  const canvas = $('fgd-wave'), clockAt = (e) => { const r = canvas.getBoundingClientRect(), [from, to] = span(); return Math.floor(from + ((e.clientX - r.left) / r.width) * (to - from)); };
  let drag = null;
  canvas.onwheel = (e) => { if (!shownWave || !(e.ctrlKey || Math.abs(e.deltaY) > Math.abs(e.deltaX))) return; e.preventDefault(); const r = canvas.getBoundingClientRect(); zoom(e.deltaY > 0 ? 1.25 : 0.8, (e.clientX - r.left) / r.width); };
  canvas.onpointerdown = (e) => { if (!shownWave) return; canvas.setPointerCapture(e.pointerId); drag = { x: e.clientX, end: view.end ?? shownWave.last, moved: false }; };
  canvas.onpointermove = (e) => {
    if (!drag) return;
    const by = Math.round(((drag.x - e.clientX) / canvas.clientWidth) * view.clocks);
    if (Math.abs(e.clientX - drag.x) > 4) drag.moved = true;
    if (!drag.moved) return;
    const end = Math.max(shownWave.first + 3, drag.end + by);
    view.end = end >= shownWave.last ? null : end; drawWave();
  };
  canvas.onpointerup = (e) => {
    if (drag && !drag.moved) { const at = clockAt(e); cursor = at === cursor || at < shownWave.first || at > shownWave.last ? null : at; values(); drawWave(); }
    drag = null;
  };
  canvas.onkeydown = (e) => {
    if (!shownWave) return;
    if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') { cursor = Math.min(shownWave.last, Math.max(shownWave.first, (cursor ?? shownWave.last) + (e.key === 'ArrowLeft' ? -1 : 1))); const [from, to] = span(); if (cursor < from) view.end = cursor + view.clocks - 1; if (cursor >= to) view.end = cursor >= shownWave.last ? null : cursor; values(); drawWave(); e.preventDefault(); }
    if (e.key === '+') zoom(0.8, 0.5); if (e.key === '-') zoom(1.25, 0.5); if (e.key === 'Escape') { cursor = null; values(); drawWave(); }
  };
}

// -- the source ------------------------------------------------------------------------------------------------------------------------------
async function openFiles() {
  files = [...(now.processor?.program?.files || []).map((f, n) => ({ n, name: f.name, missing: !f.path })), ...(about.hdl || []).map((f, n) => ({ n, name: f, hdl: true }))];
  if (file < 0 || file >= files.length) { const n = files.findIndex((f) => !f.missing); if (n >= 0) await openFile(n); }
}
async function openFile(n) {
  file = n;
  const f = files[n];
  source = { lines: [], code: new Set(), ...f };
  try {
    const got = await ask({ do: f.hdl ? 'hdl' : 'source', session: run, file: f.n });
    source = { ...source, lines: got.text.replace(/\n$/, '').split('\n'), code: new Set(got.code || []) };
  } catch (error) { source.error = error.message; }
  text();
}
function text() {
  const box = $('fgd-source');
  $('fgd-files').replaceChildren(...files.map((f, n) => h('button', { type: 'button', role: 'tab', 'aria-selected': n === file ? 'true' : 'false', title: f.hdl ? 'Of the design (only to read)' : 'Of the program', onclick: trying(() => openFile(n)) }, f.name)));
  if (!source) { box.replaceChildren(); return; }
  if (source.error) { box.replaceChildren(h('p', { class: 'hl-note fgd-pad' }, source.error)); return; }
  box.replaceChildren(...source.lines.map((row, n) => h('div', { class: 'fgd-line', 'data-line': n + 1 },
    h('button', { type: 'button', class: 'fgd-gutter', tabindex: '-1', disabled: !source.code.has(n + 1), 'aria-label': `Breakpoint at line ${n + 1}`, onclick: trying(() => mark(n + 1)) }, String(n + 1)), h('code', {}, row || ' '))));
  marks();
}
async function mark(line) {
  if (!mine() || !now?.ready) return;
  const stop = now.processor.stops.find((s) => s.file === source.n && s.line === line);
  await act(stop ? { do: 'stop-remove', id: stop.id } : { do: 'stop-add', file: source.n, line });
}
function marks() {
  if (!source || source.error) return;
  const top = stopped() ? now.processor?.stack?.[0] : null, here = top && !source.hdl && top.file === source.n ? top.line : null;
  const stops = new Set(source.hdl ? [] : (now?.processor?.stops || []).filter((s) => s.file === source.n).map((s) => s.line));
  for (const row of $('fgd-source').children) { const n = Number(row.dataset.line); row.classList.toggle('here', n === here); row.classList.toggle('stop', stops.has(n)); }
}
async function follow() {                                        // the place where the processor stands comes into view, once for each stop
  const top = now.processor?.stack?.[0];
  if (!top) return;
  const key = `${now.clock} ${top.address}`;
  if (key === shownPlace) return;
  shownPlace = key;
  if (top.file !== null) {
    const n = files.findIndex((f) => !f.hdl && f.n === top.file);
    if (n >= 0 && n !== file) await openFile(n);
    marks();
    $('fgd-source').querySelector('.here')?.scrollIntoView({ block: 'nearest' });
  }
}

// -- stops, processor ------------------------------------------------------------------------------------------------------------------------
const kill = (title, work) => h('button', { type: 'button', class: 'fgd-x', title, 'aria-label': title, onclick: trying(work) }, '×');
function side() {
  const p = now?.processor, box = $('fgd-breaks');
  box.replaceChildren(...(now?.breaks || []).map((b) => h('li', { class: stopped() && now.why === 'break' && now.id === b.id ? 'here' : null }, h('code', {}, b.text), kill('Take this stop away', () => act({ do: 'break-remove', id: b.id })))),
    ...(p?.stops || []).map((s) => h('li', {}, h('button', { type: 'button', class: 'link', disabled: s.file === null, onclick: trying(async () => { const n = files.findIndex((f) => !f.hdl && f.n === s.file); if (n >= 0) { await openFile(n); $('fgd-source').querySelector(`[data-line="${s.line}"]`)?.scrollIntoView({ block: 'center' }); } }) }, s.text), kill('Take this breakpoint away', () => act({ do: 'stop-remove', id: s.id })))));
  if (!box.childElementCount) box.replaceChildren(h('li', { class: 'hl-note' }, 'None yet.'));
  $('fgd-cpu').hidden = !about?.processor;
  if (!about?.processor) return;
  $('fgd-cpu-name').textContent = `${about.processor.title}${about.processor.at ? ` (${about.processor.at})` : ''}`;
  $('fgd-program').textContent = p?.program ? p.program.name : 'no program is open';
  $('fgd-program').title = p?.program?.path || '';
  $('fgd-differs').hidden = !p?.differs;
  $('fgd-load').disabled = !p?.program;
  const gone = !stopped() || !p?.registers;
  for (const id of ['fgd-stack', 'fgd-registers', 'fgd-memory']) $(id).classList.toggle('stale', gone);
  if (gone) return;
  $('fgd-stack').replaceChildren(...p.stack.map((f, n) => h('li', {}, h('button', { type: 'button', class: 'link', disabled: f.file === null, title: `0x${f.address.toString(16)}`, onclick: trying(async () => { const at = files.findIndex((q) => !q.hdl && q.n === f.file); if (at >= 0) { await openFile(at); $('fgd-source').querySelector(`[data-line="${f.line}"]`)?.scrollIntoView({ block: 'center' }); } }) },
    `${f.function || `0x${f.address.toString(16)}`}`), h('span', { class: 'hl-note' }, f.line ? `${p.program.files[f.file].name}:${f.line}` : `0x${f.address.toString(16)}, no source`))));
  const before = side.registers || {}, next = {};
  $('fgd-registers').replaceChildren(...p.registers.map(([name, v]) => { next[name] = v; return h('div', { class: before.clock !== now.clock && before[name] && before[name] !== v ? 'moved' : side.moved?.has(name) && before.clock === now.clock ? 'moved' : null }, h('span', {}, name), h('code', {}, v)); }));
  if (before.clock !== now.clock) side.moved = new Set(p.registers.filter(([name, v]) => before[name] && before[name] !== v).map(([name]) => name));
  side.registers = { ...next, clock: now.clock };
  const m = p.memory;
  if (!m) $('fgd-memory').replaceChildren();
  else if (m.error) $('fgd-memory').replaceChildren(h('p', { class: 'hl-note' }, m.error));
  else $('fgd-memory').replaceChildren(h('pre', {}, (m.data.match(/.{1,32}/g) || []).map((row, n) => `${(m.address + 16 * n).toString(16).padStart(8, '0')}  ${row.match(/.{8}/g).map((w) => w.match(/../g).join(' ')).join('  ')}  ${row.match(/../g).map((b) => { const c = parseInt(b, 16); return c > 31 && c < 127 ? String.fromCharCode(c) : '.'; }).join('')}`).join('\n')));
}

// -- all of it -------------------------------------------------------------------------------------------------------------------------------
function said() {
  const row = parts.find((p) => p.id === part);
  if (!mine()) return row?.note || row?.models.find((m) => m.id === model)?.note || '';
  if (!now?.ready) return 'building the design and starting the emulation…';
  if (!now.stopped) return state.session.status === 'paused' ? `the run is paused in the Lab, at clock ${now.clock}` : `running, clock ${now.clock} (${time(now.clock)})`;
  const stop = now.why === 'break' ? now.breaks.find((b) => b.id === now.id) : null;
  return `held at clock ${now.clock} (${time(now.clock)}): ${stop ? stop.text : now.why_text}`;
}
function draw() {
  const on_ = mine() && now?.ready, held = on_ && now.stopped, cpu = held && Boolean(about?.processor);
  const pick = $('fgd-part');
  if (document.activeElement !== pick) pick.replaceChildren(...(parts.length ? parts.map((p) => h('option', { value: p.id, selected: p.id === part }, `${p.label} · ${p.design}`)) : [h('option', { value: '' }, 'no FPGA in this project')]));
  pick.disabled = mine() || !parts.length;
  const kinds = parts.find((p) => p.id === part)?.models || [], as = $('fgd-model');
  if (!mine() && !kinds.some((m) => m.id === model)) model = kinds[0]?.id || '';
  if (document.activeElement !== as) as.replaceChildren(...kinds.map((m) => h('option', { value: m.id, selected: m.id === model }, m.title)));
  as.hidden = kinds.length < 2; as.disabled = mine();
  const clocks = on_ ? about?.clocks || [] : [], domain = $('fgd-domain');
  domain.hidden = clocks.length < 2; domain.disabled = !held;
  if (document.activeElement !== domain) domain.replaceChildren(...clocks.map((c) => h('option', { value: c, selected: c === now.at_clock }, c)));
  $('fgd-start').disabled = !parts.length || (mine() && !now?.ready);
  $('fgd-start').textContent = mine() ? 'Start again' : 'Start';
  $('fgd-run').disabled = !held; $('fgd-pause').disabled = !on_ || held;
  for (const id of ['fgd-clock', 'fgd-clocks']) $(id).disabled = !held;
  $('fgd-reset').disabled = !on_;
  for (const id of ['fgd-step', 'fgd-line', 'fgd-over', 'fgd-out']) { $(id).disabled = !cpu; $(id).hidden = Boolean(about && !about.processor); }
  $('fgd-gdb').hidden = Boolean(about && !about.processor); $('fgd-gdb').disabled = !on_ || !about?.processor; $('fgd-vcd').disabled = !held || !now.watched.length;
  $('fgd-said').textContent = said(); $('fgd-said').classList.toggle('fgd-held', Boolean(held));
  $('fgd-empty').hidden = Boolean(on_); $('fgd-body').hidden = !on_;
  $('fgd-none').hidden = parts.length > 0; $('fgd-some').hidden = !parts.length;
  $('fgd-wait').textContent = mine() ? 'The design is being built with all its signals in reach. The first time this takes about a minute, and some minutes for a netlist.' : state.session?.session === run && state.session?.error ? state.session.error : '';
  if (!on_) return;
  $('fgd-note').textContent = now.note || (now.gdb?.connected ? 'GDB is connected. Steps made here are not seen by GDB until its next stop.' : ''); $('fgd-note').hidden = !$('fgd-note').textContent;
  if (held && now.wave) shownWave = now.wave;
  $('fgd-source-box').hidden = !files.length;
  values(); drawWave(); side(); marks();
  if (held) follow();
}

// -- buttons -----------------------------------------------------------------------------------------------------------------------------------
function gdb() {
  return trying(async () => {
    const got = await ask({ do: 'gdb', session: run }), box = $('fgd-gdb-box');
    const row = (title, words) => [h('h4', {}, title), h('pre', {}, words), h('button', { type: 'button', onclick: trying(async () => { await navigator.clipboard.writeText(words); toast('Copied'); }) }, 'Copy')];
    box.replaceChildren(h('header', {}, h('b', {}, `GDB server on port ${got.port}`), kill('Close', () => { box.hidden = true; })), h('p', { class: 'hl-note' }, 'For local variables and expressions, use GDB or VS Code beside the Lab. The breakpoints of both work together.'),
      ...row('In a terminal', got.command), ...row('In VS Code: an entry of .vscode/launch.json (C/C++ extension)', JSON.stringify(got.vscode, null, 2)));
    box.hidden = false;
    await look();
  })();
}
async function openProgram(load) {
  const path = load && now.processor?.program ? now.processor.program.path : await pickPath({ ext: '.elf', title: 'The program of the processor (an ELF file for RISC-V)', start: now.processor?.program?.path.replace(/[\\/][^\\/]*$/, '') || state.graph.root });
  if (!path) return;
  file = -1; shownPlace = '';
  await act({ do: load ? 'load' : 'open', path });
  await openFiles(); draw();
  toast(load ? 'The program is in the memory, and the FPGA starts anew' : now.processor.differs ? 'Another program is in the memory: press Load to run this one' : 'Its source is shown');
}
const adder = (box, work) => { const put = trying(async () => { const words = box.value.trim(); if (!words) return; await work(words); box.value = ''; }); box.onkeydown = (e) => { if (e.key === 'Enter') put(); }; return put; };

function init() {
  $('fgd-start').onclick = trying(start); $('fgd-start2').onclick = trying(start);
  $('fgd-part').onchange = () => { part = $('fgd-part').value; draw(); };
  $('fgd-model').onchange = () => { model = $('fgd-model').value; draw(); };
  $('fgd-domain').onchange = () => doing('look-at', { clock: $('fgd-domain').value })();
  $('fgd-run').onclick = doing('run'); $('fgd-pause').onclick = doing('pause');
  $('fgd-clock').onclick = () => { const count = Math.max(1, Math.round(Number($('fgd-clocks').value) || 1)); return doing('clocks', { count })(); };
  for (const what of ['step', 'line', 'over', 'out', 'reset']) $(`fgd-${what}`).onclick = doing(what);
  $('fgd-gdb').onclick = gdb;
  $('fgd-vcd').onclick = trying(async () => { const got = await ask({ do: 'vcd', session: run }), a = h('a', { href: URL.createObjectURL(new Blob([got.text], { type: 'text/plain' })), download: got.name }); a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 5000); });
  $('fgd-filter').oninput = () => { filter = $('fgd-filter').value; list(); };
  $('fgd-base').value = base; $('fgd-base').onchange = () => { base = $('fgd-base').value; localStorage.setItem('embeddynFpgaBase', base); values(); drawWave(); };
  $('fgd-in').onclick = () => zoom(0.5, 1); $('fgd-less').onclick = () => zoom(2, 1); $('fgd-now').onclick = () => { view.end = null; cursor = null; values(); drawWave(); };
  const cond = $('fgd-break'), where = $('fgd-stop');
  $('fgd-break-add').onclick = adder(cond, (words) => act({ do: 'break-add', text: words }));
  $('fgd-stop-add').onclick = adder(where, (words) => act({ do: 'stop-add', where: words }));
  $('fgd-open').onclick = trying(() => openProgram(false)); $('fgd-load').onclick = trying(() => openProgram(true));
  $('fgd-address').onchange = trying(async () => { memory = $('fgd-address').value.trim(); await look(); });
  $('fgd-source').ondblclick = () => { const word = String(getSelection()).trim(); if (source?.hdl && /^\w+$/.test(word)) { filter = $('fgd-filter').value = word; list(); } };
  mouse();
  new ResizeObserver(() => { if (active() && now?.ready) drawWave(); }).observe($('fgd-body'));
  document.addEventListener('keydown', (e) => {
    if (!active() || !mine()) return;
    const id = { F8: stopped() ? 'fgd-run' : 'fgd-pause', F9: 'fgd-clock', F10: 'fgd-over', F11: e.shiftKey ? 'fgd-out' : 'fgd-line' }[e.key];
    if (id) { e.preventDefault(); if (!$(id).disabled) $(id).click(); }
  });
  document.addEventListener('workspace', (e) => { if (e.detail === 'fpgadebug') { lookForParts(); look(); } });
  on('graph-loaded', () => { if (active()) lookForParts(); });
  on('status-changed', () => { if (active()) draw(); });
  on('theme', () => { if (active()) drawWave(); });
  if (active()) lookForParts();
  (async () => { for (;;) { await new Promise((done) => setTimeout(done, stopped() ? 900 : 300)); if (!document.hidden && !editing()) await look(); } })();
}
init();
