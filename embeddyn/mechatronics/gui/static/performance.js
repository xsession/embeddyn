// embeddyn Lab: the Performance workspace (gui/performance.py). The firmware as a map: folders hold files, files hold
// functions, as large as their code and as hot as the instructions that the emulated chip executed in them. What never ran
// is hatched. A function opens with who enters it, whom it enters, and its source with the counts of every line. The other
// views (flame graph, timeline, timing, calls, memory) are performance-views.js's. A real chip gives samples of where it is
// instead of counts.
import { api, emit, on, state, toast } from './store.js';
import { views as makeViews } from './performance-views.js';

const $ = (id) => document.getElementById(id);
const h = (tag, attrs = {}, ...children) => {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) if (k.startsWith('on')) node[k] = v; else if (v !== undefined && v !== null && v !== false) node.setAttribute(k, v === true ? '' : v);
  node.append(...children.flat(Infinity).filter((c) => c !== null && c !== undefined && c !== false));
  return node;
};
const ALWAYS = 'embeddynLabMeasureRuns', HEAD = 15, GAP = 2, ROWS = 200;
const COLOURS = {
  instructions: { of: (f) => f.instructions, text: count, name: 'instructions' },
  per: { of: (f) => (f.entered ? f.instructions / f.entered : 0), text: count, name: 'instructions per entry' },
  entered: { of: (f) => f.entered, text: count, name: 'times entered' },
  ran: { of: (f) => f.part, text: percent, name: 'part of the code that ran', linear: true },
  cycles: { of: (f) => (f.cycles ? (f.cycles[0] + f.cycles[1]) / 2 : 0), text: count, name: 'cycles' },
  stack: { of: (f) => f.stack || 0, text: (n) => `${n} bytes`, name: 'bytes of stack of one call', always: true, none: 'not known', knows: (f) => f.stack !== null && f.stack !== undefined },
  commits: { of: (f) => f.commits || 0, text: count, name: 'commits in the last year that changed the file', always: true, none: 'not in git', knows: (f) => f.commits !== undefined },
};
const columns = () => [['name', 'Function'], ['file', 'File'], ['instructions', heat?.unit === 'samples' ? 'Samples' : 'Instructions'], ['share', 'Share'], ...(others ? [['change', 'Change']] : []),
  ...(heat?.unit === 'samples' ? [] : [...(heat?.cycles ? [['middle', 'Cycles']] : []), ['entered', 'Entered'], ['part', 'Ran']])];

let sources = [], source = '', core = 0, code = null, heat = null, functions = [], byIndex = new Map(), chosen = null, zoom = '';
let boxes = [], heads = [], busy = false, turn = 0, settled = '', sort = ['instructions', -1], text = null, textKey = '', hovered = null, seenRun = '';
let other = '', others = null, otherKey = '', commits = null, view = null, wanted = '';

function count(n) {
  if (n < 1000) return n >= 100 || Number.isInteger(n) ? String(Math.round(n)) : n.toFixed(1);
  for (const [size, unit] of [[1e12, 'T'], [1e9, 'G'], [1e6, 'M'], [1e3, 'k']]) if (n >= size) return `${(n / size).toFixed(n / size >= 100 ? 0 : 1)} ${unit}`;
}
function percent(x) { return !x ? '0 %' : x < 0.001 ? '<0.1 %' : `${(100 * x).toFixed(x < 0.0995 ? 1 : 0)} %`; }
const live = (one) => ['starting', 'running', 'paused'].includes(one?.status);
const active = () => $('ws-performance').classList.contains('active') && !document.hidden;
const ask = (what, more = {}) => api(`performance/${what}?${new URLSearchParams({ source, core, ...more })}`);

// -- the numbers -------------------------------------------------------------------------------------------------------------
async function tick() {
  if (busy || !active()) return;
  busy = true;
  const my = turn;
  try {
    const found = (await api('performance/sources')).sources;
    if (my !== turn) return;
    sources = found;
    const newest = sources.find((s) => s.kind === 'run' && live(s));
    if (newest && newest.id !== seenRun) { seenRun = newest.id; if (source !== newest.id) choose(newest.id); }     // a run that has just begun is what one wants to see
    if (!sources.some((s) => s.id === source)) choose((sources.find((s) => s.measured) || sources[0])?.id || '');
    drawControls();
    const one = sources.find((s) => s.id === source);
    if (one?.measured && settled !== `${source}/${core}`) await load(one);
    else if (!heat) say(sentence(one));
    else if (wanted !== view.view) { wanted = view.view; await view.load(live(one)); }
  } catch (error) { say(error.message, true); } finally { busy = false; }
}

async function load(one) {
  const my = turn, now = await ask('heat');
  if (my !== turn) return;
  if (now.waiting) return say(now.error_text || (live(one) ? 'Renode is starting…' : 'This run ended before anything was counted.'), Boolean(now.error_text));
  if (code?.key !== now.key) { const map = await ask('map'); if (my !== turn) return; code = map; zoom = ''; }
  heat = now;
  if (other) await loadOther();
  if ($('pf-colour').value === 'commits') await loadCommits();
  if (my !== turn) return;
  if (!live(one)) settled = `${source}/${core}`;                  // it has ended: the numbers stay
  put();
  draw();
  wanted = view.view;
  await view.load(live(one));
  if (chosen !== null) await loadText();
}

/** The numbers to compare with: by file and name, for the two may be different builds. */
async function loadOther() {
  if (!other) { others = null; otherKey = ''; return; }
  const one = sources.find((s) => s.id === other);
  if (otherKey === other && !live(one)) return;
  const get = (what) => api(`performance/${what}?${new URLSearchParams({ source: other, core: 0 })}`);
  const [map, now] = await Promise.all([get('map'), get('heat')]);
  if (map.waiting || now.waiting) { others = null; return; }
  others = { rate: new Map(), unit: now.unit, seconds: now.seconds, label: one?.label || '' };
  otherKey = other;
  const total = now.instructions || 1;
  for (const [at, n] of now.heat) { const f = map.functions[at]; if (f) others.rate.set(`${f.file}/${f.name}`, { share: n / total, second: n / (now.seconds || 1) }); }
}
async function loadCommits() { if (!commits || commits.key !== code.key) commits = { key: code.key, files: (await ask('history')).files }; }
/** Two emulations are compared by instructions a second; with a real chip only the shares can be. */
const byRate = () => others.unit === heat.unit && heat.unit !== 'samples';
function changeOf(f) {
  const then = others.rate.get(`${f.file}/${f.name}`), key = byRate() ? 'second' : 'share', now = byRate() ? f.instructions / (heat.seconds || 1) : f.share;
  if (!then && !now) return 0;
  return !then ? Infinity : !now ? -Infinity : Math.log2(now / then[key]);
}
const changeText = (x) => (Math.abs(x) < 0.007 ? 'same' : x === Infinity ? 'new' : x === -Infinity ? 'gone' : x > 3.3 ? `× ${count(2 ** x)}` : `${x > 0 ? '+' : '−'}${percent(Math.abs(2 ** x - 1))}`);

/** The functions of the map with their heat. */
function put() {
  functions = [...code.functions, ...heat.extra].map((f, index) => ({ ...f, index, instructions: 0, entered: 0, bytes: 0 }));
  for (const [index, instructions, entered, bytes] of heat.heat) Object.assign(functions[index], { instructions, entered, bytes });
  const spent = new Map((heat.cycles?.functions || []).map(([at, least, most]) => [at, [least, most]]));
  for (const f of functions) {
    f.cycles = spent.get(f.index) || null; f.middle = f.cycles ? (f.cycles[0] + f.cycles[1]) / 2 : 0;
    f.commits = commits?.files[f.file];
  }
  for (const f of functions) { f.share = heat.instructions ? f.instructions / heat.instructions : 0; f.part = Math.min(1, f.bytes / f.size); if (others) f.change = changeOf(f); }
  byIndex = new Map(functions.map((f) => [f.index, f]));
  if (chosen !== null && !byIndex.has(chosen)) chosen = null;
}

function choose(id) {
  view.forget();
  source = id; core = 0; turn++; settled = ''; code = heat = text = null; functions = []; chosen = null; textKey = ''; zoom = '';
  draw();
}

// -- drawing -----------------------------------------------------------------------------------------------------------------
function sentence(one) {
  if (one && !one.measured && one.kind === 'chip') return 'This OpenOCD is connected to a real chip. Press "Measure this session" to record what the chip does from now on. It is not halted.';
  if (one && !one.measured) return 'This emulation session is running. Press "Measure this session" to count what it executes from now on.';
  if (state.session && live(state.session)) return 'The run that is going on is not measured. Stop it, then press "Run and measure".';
  if (state.session?.status === 'error') return `The run failed: ${state.session.error || 'see the console of the Design workspace'}`;
  return 'Press "Run and measure": the project runs, and every instruction of its firmware is counted. It needs a part whose firmware runs in Renode. A running session of the Emulation workspace can be measured too, and a real chip behind a debug probe with "Real chip…".';
}
function say(words, bad = false) {
  $('pf-empty').firstElementChild.textContent = words;
  $('pf-empty').classList.toggle('hidden', Boolean(heat));
  $('pf-state').textContent = heat && bad ? words : '';
}

function drawControls() {
  const list = $('pf-source'), key = JSON.stringify(sources);
  if (list.dataset.key !== key) {
    list.dataset.key = key;
    list.replaceChildren(...(sources.length ? sources.map((s) => h('option', { value: s.id }, `${s.label} (${s.status}${s.measured ? '' : ', not measured'})`)) : [h('option', { value: '' }, 'nothing measured yet')]));
  }
  list.value = source;
  const one = sources.find((s) => s.id === source), cores = heat?.cores || [];
  $('pf-measure').hidden = !one || one.measured;
  $('pf-clear').disabled = !(one?.measured && live(one));
  $('pf-keep').disabled = !heat || one?.kind === 'kept';
  $('pf-export').disabled = !heat;
  $('pf-stop').hidden = !(one?.kind === 'chip' && one.measured && live(one));
  const against = $('pf-other'), choices = sources.filter((s) => s.measured && s.id !== source), its = JSON.stringify(choices.map((s) => [s.id, s.label]));
  if (against.dataset.key !== its) { against.dataset.key = its; against.replaceChildren(h('option', { value: '' }, 'nothing'), ...choices.map((s) => h('option', { value: s.id }, s.label))); }
  if (other && !choices.some((s) => s.id === other)) { other = ''; others = null; }
  against.value = other;
  $('pf-run').disabled = !state.graph || live(state.session);
  const pick = $('pf-core');
  pick.hidden = cores.length < 2;
  if (pick.options.length !== cores.length) pick.replaceChildren(...cores.map((c, i) => h('option', { value: i }, `${c.machine} ${c.name} (${c.model})`)));
  pick.value = String(core);
}

function draw() {
  $('pf-empty').classList.toggle('hidden', Boolean(heat));
  drawControls(); drawStats(); drawPath(); drawView(); drawLegend(); drawLoad(); drawRows(); drawDetail();
}

function drawView() {
  const map = view.view === 'map';
  $('pf-map').hidden = !map;
  $('pf-views').hidden = !heat;
  for (const b of $('pf-views').children) { const on_ = b.dataset.view === view.view; b.setAttribute('aria-selected', String(on_)); b.tabIndex = on_ ? 0 : -1; }
  if (map) drawMap();
  view.draw();
}

function drawStats() {
  if (!heat) return $('pf-stats').replaceChildren();
  const own = functions.filter((f) => f.index < code.functions.length), ran = own.filter((f) => f.instructions);
  const size = own.reduce((sum, f) => sum + f.size, 0), bytes = own.reduce((sum, f) => sum + Math.min(f.bytes, f.size), 0);
  const tile = (value, name, title) => h('div', { title }, h('b', {}, value), h('span', {}, name));
  $('pf-stats').replaceChildren(...[
    heat.load !== null && tile(percent(heat.load), 'load of the core', heat.unit === 'samples' ? 'The part of the samples in which the core did not sleep' : `The part of the simulated time in which it did not sleep, at Renode's ${heat.mips} million instructions per second. A real chip has wait states, a pipeline and caches: its load is another`),
    tile(count(heat.instructions), heat.unit === 'samples' ? 'samples awake' : 'instructions', heat.instructions.toLocaleString('en')),
    heat.cycles && tile(cyclesText(heat.cycles.functions.reduce((sum, f) => [sum[0] + f[1], sum[1] + f[2]], [...heat.cycles.interrupts])), heat.cycles.exact ? 'cycles' : 'cycles, estimated',
      heat.cycles.exact ? 'Counted by the emulated core' : `The least and the most by Arm's instruction timings for a ${heat.cycles.core}${heat.cycles.remark ? ` (${heat.cycles.remark})` : ''}, with the entries and returns of interrupts, for a memory without wait states`),
    tile(`${heat.seconds.toFixed(3)} s`, heat.unit === 'samples' ? 'recorded' : 'simulated time'),
    own.length > 0 && tile(`${ran.length} of ${own.length}`, heat.unit === 'samples' ? 'functions seen' : 'functions ran', heat.unit === 'samples' ? 'Samples miss what runs briefly' : undefined),
    size > 0 && heat.exact && heat.unit !== 'samples' && tile(percent(bytes / size), 'of the code ran', `${bytes} of ${size} bytes`),
  ].filter(Boolean));
  const notes = [];
  if (!code.functions.length) notes.push(heat.unit === 'samples' && !code.loaded.length ? 'Only addresses: no ELF file of the firmware was given.' : 'The firmware file has no function names: put the ELF file beside it.');
  else if (!heat.exact) notes.push('The lengths of this chip\'s instructions are not known here: a block of code counts for its first line.');
  if (heat.unit === 'samples') notes.push(heat.way === 'SWO' ? 'Real chip, over SWO.' : 'Real chip, program counter polled: no times of interrupts.');
  if (heat.lost) notes.push(`The chip dropped packets ${heat.lost} times: more happened than SWO can carry.`);
  const note = sources.find((s) => s.id === source)?.note;
  if (note) notes.push(note);
  if (heat.skipped.length) notes.push(`Not countable: ${heat.skipped.join(', ')}.`);
  $('pf-state').textContent = notes.join(' ');
}

const metric = () => COLOURS[$('pf-colour').value];
const inZoom = (f) => !zoom || f.file === zoom || f.file.startsWith(`${zoom}/`);
const matches = (f) => { const q = $('pf-find').value.trim().toLowerCase(); return !q || `${f.name} ${f.file}`.toLowerCase().includes(q); };
/** 0 … 1 on the ramp; null for what never ran. The counts span many decades: their scale is logarithmic. */
function level(f, most) {
  if (metric().always ? !metric().knows(f) : !f.instructions) return null;
  const value = metric().of(f);
  if (metric().linear) return value;
  return most > 1 ? Math.log1p(value) / Math.log1p(most) : value ? 1 : 0;
}
/** The colour of a function: how much, or in a comparison whether it became more (orange) or less (blue). */
function colourOf(f, most) {
  if (others) {
    if (!f.instructions && f.change !== -Infinity) return null;
    const [grey, more, less] = ['--same', '--more', '--less'].map((n) => paint(n).match(/[0-9a-f]{2}/gi).map((x) => parseInt(x, 16))), x = Math.min(1, Math.abs(f.change) / 3), to = f.change > 0 ? more : less;
    return grey.map((c, k) => Math.round(c + (to[k] - c) * x));
  }
  const x = level(f, most);
  return x === null ? null : heatColour(x);
}
const paint = (name) => getComputedStyle($('ws-performance')).getPropertyValue(name).trim();
const cyclesText = ([least, most]) => (Math.round(least) === Math.round(most) ? count(least) : `${count(least)} – ${count(most)}`);
const highest = () => functions.reduce((most, f) => Math.max(most, metric().of(f)), 0);

let ramp = [], rampOf = '';
function colours() {
  const theme = document.documentElement.dataset.theme;
  if (rampOf !== theme) {
    rampOf = theme;
    const style = getComputedStyle($('ws-performance'));
    ramp = [0, 1, 2, 3, 4].map((i) => style.getPropertyValue(`--heat-${i}`).trim().match(/[0-9a-f]{2}/gi).map((x) => parseInt(x, 16)));
  }
  return ramp;
}
function heatColour(x) {
  const stops = colours(), at = Math.min(3.9999, Math.max(0, x) * 4), i = Math.floor(at), t = at - i;
  return stops[i].map((c, k) => Math.round(c + (stops[i + 1][k] - c) * t));
}
const css = (rgb) => `rgb(${rgb.join()})`;
const inkOn = ([r, g, b]) => (0.299 * r + 0.587 * g + 0.114 * b > 135 ? '#16191c' : '#f4f1ee');

/** Rectangles for values (sorted, largest first) in a box, as square as they can be (Bruls, Huizing, van Wijk). */
function squarify(items, x, y, w, hh) {
  const out = [], total = items.reduce((sum, i) => sum + i.value, 0);
  if (!total || w <= 0 || hh <= 0) return out;
  const scale = (w * hh) / total;
  let at = 0;
  while (at < items.length) {
    const side = Math.min(w, hh);
    if (side <= 0) break;
    let end = at, sum = 0, worst = Infinity;
    while (end < items.length) {
      const area = items[end].value * scale, next = sum + area, first = items[at].value * scale;
      const ratio = Math.max((side * side * first) / (next * next), (next * next) / (side * side * area));
      if (ratio > worst) break;
      worst = ratio; sum = next; end++;
    }
    const thick = sum / side;
    let along = 0;
    for (; at < end; at++) {
      const long = (items[at].value * scale) / thick;
      out.push(w >= hh ? { item: items[at], x, y: y + along, w: thick, h: long } : { item: items[at], x: x + along, y, w: long, h: thick });
      along += long;
    }
    if (w >= hh) { x += thick; w -= thick; } else { y += thick; hh -= thick; }
  }
  return out;
}

/** Folders and files as a tree; a folder with nothing but one folder in it is one with it. */
function tree(list) {
  const root = { name: '', path: '', kids: new Map(), value: 0 };
  const bySize = $('pf-size').value;
  for (const f of list) {
    const value = f[bySize];
    if (!value) continue;
    let node = root;
    node.value += value;
    let path = '';
    for (const part of f.file.split('/')) {
      path = path ? `${path}/${part}` : part;
      if (!node.kids.has(part)) node.kids.set(part, { name: part, path, kids: new Map(), value: 0 });
      node = node.kids.get(part);
      node.value += value;
    }
    node.kids.set(`\0${f.index}`, { f, value });
  }
  const tidy = (node) => {
    let kids = [...node.kids.values()].map((kid) => (kid.f ? kid : tidy(kid)));
    if (kids.length === 1 && !kids[0].f && node.name) return { ...kids[0], name: `${node.name}/${kids[0].name}` };
    kids = kids.sort((a, b) => b.value - a.value);
    return { ...node, kids };
  };
  return tidy(root);
}

function size(canvas) {
  const { clientWidth: w, clientHeight: hh } = canvas, dpr = window.devicePixelRatio || 1;
  if (canvas.width !== Math.round(w * dpr) || canvas.height !== Math.round(hh * dpr)) { canvas.width = Math.round(w * dpr); canvas.height = Math.round(hh * dpr); }
  const g = canvas.getContext('2d');
  g.setTransform(dpr, 0, 0, dpr, 0, 0);
  g.clearRect(0, 0, w, hh);
  return [g, w, hh];
}
function fitted(g, words, width) {
  if (g.measureText(words).width <= width) return words;
  let n = words.length;
  while (n > 2 && g.measureText(`${words.slice(0, n)}…`).width > width) n--;
  return n > 2 ? `${words.slice(0, n)}…` : '';
}

function drawMap() {
  const canvas = $('pf-map');
  if (!canvas.clientWidth) return;
  const [g, width, height] = size(canvas), style = getComputedStyle($('ws-performance')), paint = (name) => style.getPropertyValue(name).trim();
  boxes = []; heads = [];
  if (!heat) return;
  const most = highest(), cold = paint('--cold'), coldLine = paint('--cold-line'), panel = paint('--panel'), ink = paint('--text-soft'), muted = paint('--muted'), accent = paint('--accent');
  const place = (node, x, y, w, hh) => {
    for (const box of squarify(node.kids, x, y, w, hh)) {
      if (box.item.f) { boxes.push({ f: box.item.f, x: box.x, y: box.y, w: box.w - GAP, h: box.h - GAP }); continue; }
      const head = box.h > HEAD * 2 && box.w > 40 ? HEAD : 0;
      if (head) {
        g.fillStyle = panel; g.fillRect(box.x, box.y, box.w - GAP, box.h - GAP);
        g.font = '600 11px Inter, system-ui, sans-serif'; g.fillStyle = ink; g.textBaseline = 'middle';
        g.fillText(fitted(g, box.item.name, box.w - 10), box.x + 4, box.y + HEAD / 2 + 0.5);
        heads.push({ path: box.item.path, x: box.x, y: box.y, w: box.w, h: HEAD });
      }
      const edge = head ? 2 : 0;
      place(box.item, box.x + edge, box.y + head, box.w - GAP - edge, box.h - GAP - head);
    }
  };
  place(tree(functions.filter(inZoom)), 0, 0, width + GAP, height + GAP);
  if (!boxes.length) { g.font = '12px Inter, system-ui, sans-serif'; g.fillStyle = muted; g.fillText('Nothing here has run.', 8, 16); }
  g.textBaseline = 'top';
  for (const box of boxes) {
    if (box.w <= 0.3 || box.h <= 0.3) continue;
    const fill = colourOf(box.f, most);
    g.globalAlpha = matches(box.f) ? 1 : 0.18;
    g.fillStyle = fill ? css(fill) : cold;
    g.fillRect(box.x, box.y, box.w, box.h);
    if (!fill) {
      g.save(); g.beginPath(); g.rect(box.x, box.y, box.w, box.h); g.clip(); g.strokeStyle = coldLine; g.lineWidth = 1; g.beginPath();
      for (let d = -box.h; d < box.w; d += 7) { g.moveTo(box.x + d, box.y + box.h); g.lineTo(box.x + d + box.h, box.y); }
      g.stroke(); g.restore();
    }
    if (box.w > 34 && box.h > 14) {
      g.font = '11px ui-monospace, Menlo, Consolas, monospace';
      const name = fitted(g, box.f.name, box.w - 8);
      if (!fill && name) { g.fillStyle = cold; g.fillRect(box.x + 2, box.y + 2, g.measureText(name).width + 4, 13); }
      g.fillStyle = fill ? inkOn(fill) : muted;
      g.fillText(name, box.x + 4, box.y + 3);
      if (fill && box.h > 30) g.fillText(fitted(g, others ? changeText(box.f.change) : metric().text(metric().of(box.f)), box.w - 8), box.x + 4, box.y + 16);
    }
    g.globalAlpha = 1;
  }
  for (const box of boxes) {
    if (box.f.index !== chosen && box.f !== hovered) continue;
    g.strokeStyle = box.f.index === chosen ? accent : ink; g.lineWidth = 2; g.strokeRect(box.x + 1, box.y + 1, Math.max(1, box.w - 2), Math.max(1, box.h - 2));
  }
}

function drawPath() {
  const parts = zoom ? zoom.split('/') : [];
  const go = (path) => () => { zoom = path; draw(); };
  $('pf-path').hidden = view.view !== 'map';
  $('pf-path').replaceChildren(...(heat ? [h('button', { onclick: go(''), disabled: !zoom }, 'All code'),
    ...parts.flatMap((part, i) => ['›', h('button', { onclick: go(parts.slice(0, i + 1).join('/')), disabled: i === parts.length - 1 }, part)]),
    zoom ? '' : h('span', { class: 'small' }, 'Click the name of a folder or file to see it alone')] : []));
}

function drawLegend() {
  if (!heat) return $('pf-legend').replaceChildren();
  if (view.view !== 'map' && view.view !== 'flame' && view.view !== 'calls') return $('pf-legend').replaceChildren(...(view.view === 'time' ? [h('span', {}, h('i', { class: 'pf-key-task' }), 'program or task'), h('span', {}, h('i', { class: 'pf-key-irq' }), 'interrupt'), h('span', {}, h('i', { class: 'pf-cold' }), 'asleep'),
    h('span', {}, 'Wheel: zoom. Drag: move. Click: set a mark'), h('button', { onclick: () => view.all() }, 'Show all')] : []));
  if (others && view.view === 'map') return $('pf-legend').replaceChildren(h('span', {}, 'an eighth', h('i', { class: 'pf-ramp pf-both' }), `8 times ${others.label ? `of ${others.label}` : ''}, by ${byRate() ? 'instructions a second' : 'share'}`), h('span', {}, h('i', { class: 'pf-cold' }), 'ran in neither'));
  const m = view.view === 'map' ? metric() : { ...COLOURS.instructions, name: `${heat.unit === 'samples' ? 'samples' : 'instructions'} of its own` };
  $('pf-legend').replaceChildren(h('span', {}, m.linear ? '0 %' : m.always ? '0' : '1', h('i', { class: 'pf-ramp' }), m.linear ? '100 %' : count(view.view === 'map' ? highest() : functions.reduce((most, f) => Math.max(most, f.instructions), 0)), ` ${heat.unit === 'samples' ? m.name.replace('instructions', 'samples') : m.name}${m.linear ? '' : ' (logarithmic)'}`),
    view.view === 'map' ? h('span', {}, h('i', { class: 'pf-cold' }), m.none || (heat.unit === 'samples' ? 'not seen' : 'never ran')) : '');
}

let loadAt = null;
function drawLoad() {
  const canvas = $('pf-load');
  if (!canvas.clientWidth) return;
  const [g, w, hh] = size(canvas), style = getComputedStyle($('ws-performance')), rows = heat?.history || [];
  const paint = (name) => style.getPropertyValue(name).trim(), left = 40, right = 8, top = 6, low = hh - 14;
  if (rows.length < 2) return;
  const t0 = rows[0][0], t1 = rows.at(-1)[0], long = rows.filter((r, i) => i && r[0] - rows[i - 1][0] > (t1 - t0) / 200), most = Math.max(0, ...(long.length ? long : rows).map((r) => r[1])),   // a start-up of microseconds must not flatten the rest
    full = most > 0.5 ? 1 : most > 0 ? most * 1.1 : 1;
  const x = (t) => left + ((t - t0) / (t1 - t0 || 1)) * (w - left - right), y = (v) => low - Math.min(1, v / full) * (low - top);
  g.font = '10px Inter, system-ui, sans-serif'; g.fillStyle = paint('--muted'); g.textBaseline = 'middle'; g.textAlign = 'right';
  g.fillText(percent(full), left - 5, top + 2); g.fillText('0', left - 5, low);
  g.textBaseline = 'alphabetic'; g.textAlign = 'left'; g.fillText(`${t0.toFixed(3)} s`, left, hh - 2); g.textAlign = 'right'; g.fillText(`${t1.toFixed(3)} s`, w - right, hh - 2); g.textAlign = 'left';
  g.strokeStyle = paint('--line'); g.lineWidth = 1; g.beginPath(); g.moveTo(left, low + 0.5); g.lineTo(w - right, low + 0.5); g.stroke();
  g.strokeStyle = paint('--heat-3'); g.lineWidth = 2; g.lineJoin = 'round'; g.beginPath();
  rows.forEach(([t, v], i) => { if (i) { g.lineTo(x(rows[i - 1][0]), y(v)); g.lineTo(x(t), y(v)); } else g.moveTo(x(t), y(v)); });   // each is the mean since the one before
  g.stroke();
  if (loadAt !== null) {
    const near = rows.reduce((a, b) => (Math.abs(x(b[0]) - loadAt) < Math.abs(x(a[0]) - loadAt) ? b : a));
    g.strokeStyle = paint('--muted'); g.lineWidth = 1; g.beginPath(); g.moveTo(x(near[0]), top); g.lineTo(x(near[0]), low); g.stroke();
    return near;
  }
}

// -- table and function ------------------------------------------------------------------------------------------------------
function drawRows() {
  $('pf-head').replaceChildren(h('tr', {}, columns().map(([key, name]) => h('th', { 'aria-sort': sort[0] === key ? (sort[1] > 0 ? 'ascending' : 'descending') : 'none' },
    h('button', { onclick: () => { sort = [key, sort[0] === key ? -sort[1] : ['name', 'file'].includes(key) ? 1 : -1]; drawRows(); } }, `${name}${sort[0] === key ? (sort[1] > 0 ? ' ▲' : ' ▼') : ''}`)))));
  const [key, way] = sort, most = highest();
  const list = functions.filter((f) => inZoom(f) && matches(f)).sort((a, b) => way * (typeof a[key] === 'string' ? a[key].localeCompare(b[key]) : a[key] - b[key]) || a.index - b.index);
  $('pf-rows').replaceChildren(...list.slice(0, ROWS).map((f) => {
    const fill = colourOf(f, most);
    return h('tr', { class: f.index === chosen ? 'on' : null, tabindex: 0, 'data-index': f.index },
      h('td', { title: f.name }, h('i', { style: `background:${fill ? css(fill) : 'var(--cold)'}` }), f.name), h('td', { title: f.file }, f.file.split('/').at(-1)),
      h('td', { title: f.instructions.toLocaleString('en') }, count(f.instructions)), h('td', {}, percent(f.share)),
      others && h('td', {}, f.instructions || f.change === -Infinity ? changeText(f.change) : ''), ...(heat.unit === 'samples' ? [] : [heat.cycles && h('td', { title: f.cycles ? cyclesText(f.cycles) : null }, count(f.middle)), h('td', {}, count(f.entered)), h('td', {}, heat.exact ? percent(f.part) : '—')]));
  }));
  $('pf-more').textContent = list.length > ROWS ? `The first ${ROWS} of ${list.length}: find a name to see the others.` : heat && !list.length ? 'No function matches.' : '';
}

function select(index) {
  chosen = index; text = null; textKey = '';
  draw();
  loadText();
}

async function loadText() {
  const f = byIndex.get(chosen);
  if (!f?.source) return drawDetail();
  const key = `${turn}/${f.source}/${heat.instructions}`;
  if (key === textKey) return;
  const my = turn;
  try {
    const now = await ask('source', { file: f.source });
    if (my !== turn || byIndex.get(chosen)?.source !== f.source) return;
    text = now; textKey = key;
  } catch (error) { text = { lines: null, problem: error.message }; }
  drawDetail();
}

let shownDetail = null;
function drawDetail() {
  const box = $('pf-detail'), f = chosen === null ? null : byIndex.get(chosen);
  box.hidden = !f;
  if (!f) { shownDetail = null; return; }
  const kept = shownDetail === chosen ? [box.scrollTop, box.querySelector('.pf-code')?.scrollTop] : null;
  const link = (index, n) => h('button', { onclick: () => select(index), title: byIndex.get(index).file }, `${byIndex.get(index).name} × ${count(n)}`);
  const by = heat.edges.filter((e) => e[1] === chosen).sort((a, b) => b[2] - a[2]), to = heat.edges.filter((e) => e[0] === chosen).sort((a, b) => b[2] - a[2]);
  const interrupt = heat.interrupts.find((i) => i[0] === chosen);
  box.replaceChildren(...[h('header', {}, h('h2', {}, f.name), h('button', { title: 'Close', 'aria-label': 'Close the function', onclick: () => { chosen = null; draw(); } }, '✕')),
    h('p', {}, `${f.file}${f.line ? `:${f.line}` : ''} · 0x${f.address.toString(16).padStart(8, '0')} · ${f.size} bytes${f.stack ? ` · ${f.stack} bytes of stack` : ''}`),
    h('p', {}, f.instructions ? [`${f.instructions.toLocaleString('en')} ${heat.unit === 'samples' ? 'samples' : 'instructions'}, ${percent(f.share)} of all`, f.entered ? `, ${count(f.instructions / f.entered)} per entry (without the functions it calls)` : '',
      heat.exact && heat.unit !== 'samples' ? `. ${percent(f.part)} of its code ran.` : '.', f.cycles && f.entered ? ` ${cyclesText(f.cycles.map((x) => x / f.entered))} cycles per entry${heat.cycles.exact ? '' : ', estimated'}.` : '',
      others ? ` Against ${others.label}: ${changeText(f.change)}.` : ''] : heat.unit === 'samples' ? 'No sample has hit it.' : 'It has not run.'),
    by.length || interrupt ? [h('h3', {}, 'Entered from'), h('div', { class: 'pf-links' }, interrupt ? h('span', {}, `interrupt or exception × ${count(interrupt[1])}`) : null, by.slice(0, 30).map((e) => link(e[0], e[2])))] : null,
    to.length ? [h('h3', {}, 'Enters'), h('div', { class: 'pf-links' }, to.slice(0, 30).map((e) => link(e[1], e[2])))] : null,
    f.source ? [h('h3', {}, `Source, with the ${heat.unit === 'samples' ? 'samples' : 'instructions'} of every line`), source_(f)] : null].flat(Infinity).filter(Boolean));
  const pane = box.querySelector('.pf-code'), here = pane?.querySelector('.here');
  if (pane) pane.scrollTop = kept?.[1] ?? (here ? here.offsetTop - pane.offsetTop - 30 : 0);      // the function, or where one was reading
  box.scrollTop = kept?.[0] ?? 0;
  shownDetail = chosen;
}

function source_(f) {
  if (!text) return h('p', {}, 'Reading…');
  if (!text.lines) return h('p', {}, text.problem || `The file ${f.source} is not on this computer.`);
  const lines = new Map(text.heat), most = Math.max(1, ...lines.values()), withCode = new Set(text.code);
  const first = text.lines.length > 3000 ? Math.max(0, f.line - 400) : 0, last = text.lines.length > 3000 ? f.line + 1200 : text.lines.length;
  return [text.newer ? h('p', {}, 'The source is newer than the firmware: the lines may have moved. Build it again.') : null,
    h('div', { class: 'pf-code', tabindex: 0 }, text.lines.slice(first, last).map((words, i) => {
      const n = first + i + 1, runs = lines.get(n);
      return h('div', { class: [n === f.line && 'here', !runs && 'off'].filter(Boolean).join(' '), title: !runs && withCode.has(n) ? (heat.unit === 'samples' ? 'not seen' : 'never ran') : null,
        style: runs ? `border-color:${css(heatColour(Math.log1p(runs) / Math.log1p(most)))}` : null }, h('span', {}, String(n)), h('span', {}, runs ? count(runs) : withCode.has(n) ? '–' : ''), h('span', {}, words));
    }))];
}

// -- the pointer -------------------------------------------------------------------------------------------------------------
const within = (list, e) => { const r = e.target.getBoundingClientRect(), x = e.clientX - r.left, y = e.clientY - r.top; return list.find((b) => x >= b.x && x < b.x + b.w + GAP && y >= b.y && y < b.y + b.h + GAP); };
function tip(e, ...lines) {
  const box = $('pf-tip');
  lines = lines.filter(Boolean);
  box.hidden = !lines.length;
  if (!lines.length) return;
  box.replaceChildren(h('b', {}, lines[0]), ...lines.slice(1).map((line) => h('span', {}, line)));
  box.style.left = `${Math.min(e.clientX + 14, innerWidth - box.offsetWidth - 6)}px`;
  box.style.top = `${e.clientY + 18 + box.offsetHeight > innerHeight ? e.clientY - box.offsetHeight - 8 : e.clientY + 18}px`;
}

const doing = (what) => async () => { try { await api('performance', { source, do: what }); wanted = ''; tick(); } catch (error) { toast(error.message, true); } };

/** The dialog for a real chip. */
function connecting() {
  const box = $('pf-connect'), pick = $('pf-probe'), go = $('pf-connect-go'), told = $('pf-connect-state');
  const kind = () => { $('pf-port-row').hidden = pick.value !== 'port'; $('pf-config-row').hidden = pick.value !== 'config'; };
  $('pf-chip').onclick = async () => {
    told.textContent = '';
    let probes = [];
    try { ({ probes } = await api('performance/probes')); } catch { /* the other two ways remain */ }
    pick.replaceChildren(...probes.map((p) => h('option', { value: `probe:${p.serial}` }, `${p.model} ${p.serial.slice(-6)} (STM32)`)), h('option', { value: 'config' }, 'an OpenOCD configuration file'), h('option', { value: 'port' }, 'an OpenOCD that runs already'));
    kind(); box.showModal();
  };
  pick.onchange = kind;
  go.onclick = async (e) => {
    e.preventDefault();
    go.disabled = true; told.textContent = 'Connecting…';
    const want = { do: 'connect', firmware: $('pf-elf').value.trim() };
    if (pick.value === 'port') want.port = Number($('pf-port').value); else if (pick.value === 'config') want.config = $('pf-config').value.trim(); else want.serial = pick.value.slice(6);
    try { const made = await api('performance', want); box.close(); choose(made.source); await tick(); } catch (error) { told.textContent = error.message; } finally { go.disabled = false; }
  };
}

function init() {
  view = makeViews({ h, $, size, fitted, heatColour, css, inkOn, count, percent, paint, tip, select, ask, matches, heat: () => heat, functions: () => byIndex, chosen: () => chosen, act: (what) => doing(what)(), run: (measure) => emit('run-request', { measure }) });
  const map = $('pf-map'), load_ = $('pf-load');
  map.onpointermove = (e) => {
    const head = within(heads, e), f = head ? null : within(boxes, e)?.f || null;
    map.style.cursor = head || f ? 'pointer' : '';
    if (hovered !== f) { hovered = f; drawMap(); }
    if (f) tip(e, f.name, f.file, f.instructions ? `${count(f.instructions)} ${heat.unit === 'samples' ? 'samples' : 'instructions'} (${percent(f.share)})` : heat.unit === 'samples' ? 'not seen' : 'never ran', others ? `change: ${changeText(f.change)}` : '', f.entered ? `entered ${count(f.entered)} times` : '', `${f.size} bytes`);
    else if (head) tip(e, head.path, 'Click to see it alone');
    else tip(e);
  };
  map.onpointerleave = (e) => { hovered = null; tip(e); drawMap(); };
  map.onclick = (e) => { const head = within(heads, e), box = head ? null : within(boxes, e); if (head) { zoom = head.path; tip(e); draw(); } else if (box) select(box.f.index); };
  load_.onpointermove = (e) => { loadAt = e.clientX - load_.getBoundingClientRect().left; const near = drawLoad(); if (near) tip(e, percent(near[1]), `at ${near[0].toFixed(3)} s`); };
  load_.onpointerleave = (e) => { loadAt = null; tip(e); drawLoad(); };
  const row = (e) => { const tr = e.target.closest('tr[data-index]'); if (tr) select(Number(tr.dataset.index)); };
  $('pf-rows').onclick = row;
  $('pf-rows').onkeydown = (e) => { if (e.key === 'Enter') row(e); };
  $('pf-source').onchange = () => { choose($('pf-source').value); tick(); };
  $('pf-core').onchange = () => { turn++; view.forget(); core = Number($('pf-core').value); settled = ''; chosen = null; text = null; tick(); };
  $('pf-size').onchange = draw;
  $('pf-colour').onchange = async () => { if ($('pf-colour').value === 'commits' && code) { try { await loadCommits(); put(); } catch (error) { toast(error.message, true); } } draw(); };
  $('pf-find').oninput = () => { drawView(); drawRows(); };
  $('pf-other').onchange = async () => { other = $('pf-other').value; try { await loadOther(); if (heat) put(); } catch (error) { toast(error.message, true); } if (!others && sort[0] === 'change') sort = ['instructions', -1]; draw(); };
  for (const button of $('pf-views').children) button.onclick = () => { view.show(button.dataset.view); draw(); tick(); };
  $('pf-views').onkeydown = (e) => {
    const all = [...$('pf-views').children], to = all[all.indexOf(e.target) + ({ ArrowRight: 1, ArrowLeft: -1 }[e.key] || NaN)];
    if (to) { to.click(); to.focus(); }
  };
  $('pf-export').onchange = async () => {
    const kind = $('pf-export').value; $('pf-export').value = '';
    if (!kind) return;
    try {
      const made = await ask('export', { as: kind }), url = URL.createObjectURL(new Blob([made.text], { type: 'text/plain' }));
      h('a', { href: url, download: made.name }).click();
      setTimeout(() => URL.revokeObjectURL(url), 10000);
      toast(`${made.name} saved`);
    } catch (error) { toast(error.message, true); }
  };
  $('pf-run').onclick = () => emit('run-request', { measure: true });
  $('pf-always').checked = localStorage.getItem(ALWAYS) === '1';
  $('pf-always').onchange = () => localStorage.setItem(ALWAYS, $('pf-always').checked ? '1' : '0');
  $('pf-keep').onclick = async () => { try { const made = await api('performance', { source, do: 'keep' }); other = made.source; await tick(); await loadOther(); put(); draw(); toast('Kept. The map now shows what changes against it.'); } catch (error) { toast(error.message, true); } };
  $('pf-stop').onclick = doing('stop');
  connecting();
  $('pf-measure').onclick = doing('measure');
  $('pf-clear').onclick = doing('clear');
  new ResizeObserver(() => { drawView(); drawLoad(); }).observe(document.querySelector('.pf-map'));
  new MutationObserver(() => { if (active()) draw(); }).observe(document.documentElement, { attributeFilter: ['data-theme'] });
  document.addEventListener('workspace', (e) => { if (e.detail === 'performance') { draw(); tick(); } });
  on('run-started', () => setTimeout(tick, 100));
  setInterval(tick, 1000);
  draw();
  say(sentence());
}

init();
