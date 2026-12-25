// embeddyn Lab: the Performance workspace (gui/performance.py). The firmware as a map: folders hold files, files hold
// functions, as large as their code and as hot as the instructions that the emulated chip executed in them. What never ran
// is hatched. A function opens with who enters it, whom it enters, and its source with the counts of every line.
import { api, emit, on, state, toast } from './store.js';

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
};
const COLUMNS = [['name', 'Function'], ['file', 'File'], ['instructions', 'Instructions'], ['share', 'Share'], ['entered', 'Entered'], ['part', 'Ran']];

let sources = [], source = '', core = 0, code = null, heat = null, functions = [], byIndex = new Map(), chosen = null, zoom = '';
let boxes = [], heads = [], busy = false, turn = 0, settled = '', sort = ['instructions', -1], text = null, textKey = '', hovered = null, seenRun = '';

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
  } catch (error) { say(error.message, true); } finally { busy = false; }
}

async function load(one) {
  const my = turn, now = await ask('heat');
  if (my !== turn) return;
  if (now.waiting) return say(now.error_text || (live(one) ? 'Renode is starting…' : 'This run ended before anything was counted.'), Boolean(now.error_text));
  if (code?.key !== now.key) { const map = await ask('map'); if (my !== turn) return; code = map; zoom = ''; }
  heat = now;
  if (!live(one)) settled = `${source}/${core}`;                  // it has ended: the numbers stay
  put();
  draw();
  if (chosen !== null) await loadText();
}

/** The functions of the map with their heat. */
function put() {
  functions = [...code.functions, ...heat.extra].map((f, index) => ({ ...f, index, instructions: 0, entered: 0, bytes: 0 }));
  for (const [index, instructions, entered, bytes] of heat.heat) Object.assign(functions[index], { instructions, entered, bytes });
  for (const f of functions) { f.share = heat.instructions ? f.instructions / heat.instructions : 0; f.part = Math.min(1, f.bytes / f.size); }
  byIndex = new Map(functions.map((f) => [f.index, f]));
  if (chosen !== null && !byIndex.has(chosen)) chosen = null;
}

function choose(id) {
  source = id; core = 0; turn++; settled = ''; code = heat = text = null; functions = []; chosen = null; textKey = ''; zoom = '';
  draw();
}

// -- drawing -----------------------------------------------------------------------------------------------------------------
function sentence(one) {
  if (one && !one.measured) return 'This emulation session is running. Press "Measure this session" to count what it executes from now on.';
  if (state.session && live(state.session)) return 'The run that is going on is not measured. Stop it, then press "Run and measure".';
  return 'Press "Run and measure": the project runs, and every instruction of its firmware is counted. It needs a part whose firmware runs in Renode. A running session of the Emulation workspace can be measured too.';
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
  $('pf-run').disabled = !state.graph || live(state.session);
  const pick = $('pf-core');
  pick.hidden = cores.length < 2;
  if (pick.options.length !== cores.length) pick.replaceChildren(...cores.map((c, i) => h('option', { value: i }, `${c.machine} ${c.name} (${c.model})`)));
  pick.value = String(core);
}

function draw() {
  $('pf-empty').classList.toggle('hidden', Boolean(heat));
  drawControls(); drawStats(); drawPath(); drawMap(); drawLegend(); drawLoad(); drawRows(); drawDetail();
}

function drawStats() {
  if (!heat) return $('pf-stats').replaceChildren();
  const own = functions.filter((f) => f.index < code.functions.length), ran = own.filter((f) => f.instructions);
  const size = own.reduce((sum, f) => sum + f.size, 0), bytes = own.reduce((sum, f) => sum + Math.min(f.bytes, f.size), 0);
  const tile = (value, name, title) => h('div', { title }, h('b', {}, value), h('span', {}, name));
  $('pf-stats').replaceChildren(...[
    heat.load !== null && tile(percent(heat.load), 'load of the core', `The part of the simulated time in which it did not sleep, at Renode's ${heat.mips} million instructions per second. A real chip has wait states, a pipeline and caches: its load is another`),
    tile(count(heat.instructions), 'instructions', heat.instructions.toLocaleString('en')),
    tile(`${heat.seconds.toFixed(3)} s`, 'simulated time'),
    own.length > 0 && tile(`${ran.length} of ${own.length}`, 'functions ran'),
    size > 0 && heat.exact && tile(percent(bytes / size), 'of the code ran', `${bytes} of ${size} bytes`),
  ].filter(Boolean));
  const notes = [];
  if (!code.functions.length) notes.push('The firmware file has no function names: put the ELF file beside it.');
  else if (!heat.exact) notes.push('The lengths of this chip\'s instructions are not known here: a block of code counts for its first line.');
  if (heat.skipped.length) notes.push(`Not countable: ${heat.skipped.join(', ')}.`);
  $('pf-state').textContent = notes.join(' ');
}

const metric = () => COLOURS[$('pf-colour').value];
const inZoom = (f) => !zoom || f.file === zoom || f.file.startsWith(`${zoom}/`);
const matches = (f) => { const q = $('pf-find').value.trim().toLowerCase(); return !q || `${f.name} ${f.file}`.toLowerCase().includes(q); };
/** 0 … 1 on the ramp; null for what never ran. The counts span many decades: their scale is logarithmic. */
function level(f, most) {
  if (!f.instructions) return null;
  const value = metric().of(f);
  if (metric().linear) return value;
  return most > 1 ? Math.log1p(value) / Math.log1p(most) : 1;
}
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
    const x = level(box.f, most), fill = x === null ? null : heatColour(x);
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
      if (fill && box.h > 30) g.fillText(fitted(g, metric().text(metric().of(box.f)), box.w - 8), box.x + 4, box.y + 16);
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
  $('pf-path').replaceChildren(...(heat ? [h('button', { onclick: go(''), disabled: !zoom }, 'All code'),
    ...parts.flatMap((part, i) => ['›', h('button', { onclick: go(parts.slice(0, i + 1).join('/')), disabled: i === parts.length - 1 }, part)]),
    zoom ? '' : h('span', { class: 'small' }, 'Click the name of a folder or file to see it alone')] : []));
}

function drawLegend() {
  if (!heat) return $('pf-legend').replaceChildren();
  const m = metric();
  $('pf-legend').replaceChildren(h('span', {}, m.linear ? '0 %' : '1', h('i', { class: 'pf-ramp' }), m.linear ? '100 %' : count(highest()), ` ${m.name}${m.linear ? '' : ' (logarithmic)'}`),
    h('span', {}, h('i', { class: 'pf-cold' }), 'never ran'));
}

let loadAt = null;
function drawLoad() {
  const canvas = $('pf-load');
  if (!canvas.clientWidth) return;
  const [g, w, hh] = size(canvas), style = getComputedStyle($('ws-performance')), rows = heat?.history || [];
  const paint = (name) => style.getPropertyValue(name).trim(), left = 40, right = 8, top = 6, low = hh - 14;
  if (rows.length < 2) return;
  const t0 = rows[0][0], t1 = rows.at(-1)[0], most = Math.max(...rows.map((r) => r[1])), full = most > 0.5 ? 1 : most > 0 ? most * 1.1 : 1;
  const x = (t) => left + ((t - t0) / (t1 - t0 || 1)) * (w - left - right), y = (v) => low - (v / full) * (low - top);
  g.font = '10px Inter, system-ui, sans-serif'; g.fillStyle = paint('--muted'); g.textBaseline = 'middle'; g.textAlign = 'right';
  g.fillText(percent(full), left - 5, top + 2); g.fillText('0', left - 5, low);
  g.textBaseline = 'alphabetic'; g.textAlign = 'left'; g.fillText(`${t0.toFixed(3)} s`, left, hh - 2); g.textAlign = 'right'; g.fillText(`${t1.toFixed(3)} s`, w - right, hh - 2); g.textAlign = 'left';
  g.strokeStyle = paint('--line'); g.lineWidth = 1; g.beginPath(); g.moveTo(left, low + 0.5); g.lineTo(w - right, low + 0.5); g.stroke();
  g.strokeStyle = paint('--heat-3'); g.lineWidth = 2; g.lineJoin = 'round'; g.beginPath();
  rows.forEach(([t, v], i) => (i ? g.lineTo(x(t), y(v)) : g.moveTo(x(t), y(v))));
  g.stroke();
  if (loadAt !== null) {
    const near = rows.reduce((a, b) => (Math.abs(x(b[0]) - loadAt) < Math.abs(x(a[0]) - loadAt) ? b : a));
    g.strokeStyle = paint('--muted'); g.lineWidth = 1; g.beginPath(); g.moveTo(x(near[0]), top); g.lineTo(x(near[0]), low); g.stroke();
    return near;
  }
}

// -- table and function ------------------------------------------------------------------------------------------------------
function drawRows() {
  $('pf-head').replaceChildren(h('tr', {}, COLUMNS.map(([key, name]) => h('th', { 'aria-sort': sort[0] === key ? (sort[1] > 0 ? 'ascending' : 'descending') : 'none' },
    h('button', { onclick: () => { sort = [key, sort[0] === key ? -sort[1] : ['name', 'file'].includes(key) ? 1 : -1]; drawRows(); } }, `${name}${sort[0] === key ? (sort[1] > 0 ? ' ▲' : ' ▼') : ''}`)))));
  const [key, way] = sort, most = highest();
  const list = functions.filter((f) => inZoom(f) && matches(f)).sort((a, b) => way * (typeof a[key] === 'string' ? a[key].localeCompare(b[key]) : a[key] - b[key]) || a.index - b.index);
  $('pf-rows').replaceChildren(...list.slice(0, ROWS).map((f) => {
    const x = level(f, most);
    return h('tr', { class: f.index === chosen ? 'on' : null, tabindex: 0, 'data-index': f.index },
      h('td', { title: f.name }, h('i', { style: `background:${x === null ? 'var(--cold)' : css(heatColour(x))}` }), f.name), h('td', { title: f.file }, f.file.split('/').at(-1)),
      h('td', { title: f.instructions.toLocaleString('en') }, count(f.instructions)), h('td', {}, percent(f.share)), h('td', {}, count(f.entered)), h('td', {}, heat.exact ? percent(f.part) : '—'));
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
    h('p', {}, `${f.file}${f.line ? `:${f.line}` : ''} · 0x${f.address.toString(16).padStart(8, '0')} · ${f.size} bytes`),
    h('p', {}, f.instructions ? [`${f.instructions.toLocaleString('en')} instructions, ${percent(f.share)} of all`, f.entered ? `, ${count(f.instructions / f.entered)} per entry (without the functions it calls)` : '',
      heat.exact ? `. ${percent(f.part)} of its code ran.` : '.'] : 'It has not run.'),
    by.length || interrupt ? [h('h3', {}, 'Entered from'), h('div', { class: 'pf-links' }, interrupt ? h('span', {}, `interrupt or exception × ${count(interrupt[1])}`) : null, by.slice(0, 30).map((e) => link(e[0], e[2])))] : null,
    to.length ? [h('h3', {}, 'Enters'), h('div', { class: 'pf-links' }, to.slice(0, 30).map((e) => link(e[1], e[2])))] : null,
    f.source ? [h('h3', {}, 'Source, with the instructions of every line'), source_(f)] : null].flat(Infinity).filter(Boolean));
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
      return h('div', { class: [n === f.line && 'here', !runs && 'off'].filter(Boolean).join(' '), title: !runs && withCode.has(n) ? 'never ran' : null,
        style: runs ? `border-color:${css(heatColour(Math.log1p(runs) / Math.log1p(most)))}` : null }, h('span', {}, String(n)), h('span', {}, runs ? count(runs) : withCode.has(n) ? '–' : ''), h('span', {}, words));
    }))];
}

// -- the pointer -------------------------------------------------------------------------------------------------------------
const within = (list, e) => { const r = e.target.getBoundingClientRect(), x = e.clientX - r.left, y = e.clientY - r.top; return list.find((b) => x >= b.x && x < b.x + b.w + GAP && y >= b.y && y < b.y + b.h + GAP); };
function tip(e, ...lines) {
  const box = $('pf-tip');
  box.hidden = !lines.length;
  if (!lines.length) return;
  box.replaceChildren(h('b', {}, lines[0]), ...lines.slice(1).map((line) => h('span', {}, line)));
  box.style.left = `${Math.min(e.clientX + 14, innerWidth - box.offsetWidth - 6)}px`;
  box.style.top = `${e.clientY + 18 + box.offsetHeight > innerHeight ? e.clientY - box.offsetHeight - 8 : e.clientY + 18}px`;
}

function init() {
  const map = $('pf-map'), load_ = $('pf-load');
  map.onpointermove = (e) => {
    const head = within(heads, e), f = head ? null : within(boxes, e)?.f || null;
    map.style.cursor = head || f ? 'pointer' : '';
    if (hovered !== f) { hovered = f; drawMap(); }
    if (f) tip(e, f.name, f.file, f.instructions ? `${count(f.instructions)} instructions (${percent(f.share)})` : 'never ran', f.entered ? `entered ${count(f.entered)} times` : '', `${f.size} bytes`);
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
  $('pf-core').onchange = () => { const wanted = Number($('pf-core').value); turn++; core = wanted; settled = ''; chosen = null; text = null; tick(); };
  for (const id of ['pf-colour', 'pf-size']) $(id).onchange = draw;
  $('pf-find').oninput = () => { drawMap(); drawRows(); };
  $('pf-run').onclick = () => emit('run-request', { measure: true });
  $('pf-always').checked = localStorage.getItem(ALWAYS) === '1';
  $('pf-always').onchange = () => localStorage.setItem(ALWAYS, $('pf-always').checked ? '1' : '0');
  const doing = (what) => async () => { try { await api('performance', { source, do: what }); tick(); } catch (error) { toast(error.message, true); } };
  $('pf-measure').onclick = doing('measure');
  $('pf-clear').onclick = doing('clear');
  new ResizeObserver(() => { drawMap(); drawLoad(); }).observe(document.querySelector('.pf-map'));
  new MutationObserver(() => { if (active()) draw(); }).observe(document.documentElement, { attributeFilter: ['data-theme'] });
  document.addEventListener('workspace', (e) => { if (e.detail === 'performance') { draw(); tick(); } });
  on('run-started', () => setTimeout(tick, 100));
  setInterval(tick, 1000);
  draw();
  say(sentence());
}

init();
