// Shared state, event bus, API helpers and the run data buffer.

const requestedView = new URLSearchParams(location.search).get('window');
const requestedWorkspace = new URLSearchParams(location.search).get('detach');      // a workspace in a window of its own (windows.js)
let workspace;
if (['schematic', 'scene', 'analysis'].includes(requestedView) || requestedWorkspace) {
  try { workspace = window.opener?.embeddynLab; } catch { /* an unrelated opener */ }
}
export const windowView = workspace && !requestedWorkspace ? requestedView : null;
/** The workspace this window shows for the Lab window that opened it, or null. It works on that window's project. */
export const detachedWs = workspace && requestedWorkspace ? requestedWorkspace : null;
/** A window of another Lab window (a Design view or a workspace): the project, its history and the run are the opener's. */
export const secondary = Boolean(workspace);
export const bus = workspace?.bus ?? new EventTarget();
const localBus = new EventTarget();
const listeners = new AbortController();
const eventBus = (name) => name === 'error' ? localBus : bus;
export const emit = (name, detail) => eventBus(name).dispatchEvent(new CustomEvent(name, { detail }));
const own = new Map();                                          // this window's listeners, for emitLocal
export const on = (name, fn) => {
  own.set(name, [...(own.get(name) || []), fn]);
  eventBus(name).addEventListener(name, (e) => fn(e.detail), { signal: listeners.signal });
};
/** Tell only this window (a window that opens on a project the others already show). */
export const emitLocal = (name, detail) => { for (const fn of own.get(name) || []) fn(detail); };
if (secondary) {
  window.addEventListener('pagehide', () => listeners.abort());
  window.addEventListener('pageshow', (e) => { if (e.persisted) location.reload(); });
}

export const state = workspace?.state ?? {
  graph: null,          // see embeddyn/mechatronics/gui/document.py
  parts: [], partsById: {},
  selection: null,      // {type: 'node'|'wire', id}
  session: null,        // run info from the server
  dirty: false,
};

export const DOMAIN_COLORS = {
  firmware: '#8e5bd6', electrical: '#e67e22', mechanical: '#2f80d1', thermal: '#d64541', environment: '#27ae60',
};
export const KIND_COLORS = { source: '#16a085', instrument: '#3d4b5c', scene: '#7a6f9b', terminal: '#6b7380', bus: '#b5651d', component: '#475569' };
export const GLYPHS = {
  mcu: '▣', chip: '◧', servo: '⟲', gear: '⚙', motor: 'M', circuit: '⏚', thermo: '♨', wave: '∿', table: '☷',
  robot: '⛭', box: '▢', model: '⬡', slider: '⊶', switch: '⏻', scope: '⌁', meter: 'Ω', logic: '⫶', xy: '⌗', gauge: '◔',
  led: '●', terminal: '⌨', lcd: '▭', pendulum: '⊥', cart: '⛟', linear: '⇿', lamp: '☀', bar: '▮', net: '⏛', bus: '═', radio: '📶', board: '▦', speaker: '🔊', camera: '📷', tof: '◫', scan: '⊕', lidar: '◎', mic: '🎤', cryocooler: '❄', coldplate: '▬', dilution: '❄', vacuum: '○', dewar: '◫', mrimagnet: '◎', strap: '▬', cryosensor: '♨', oxygen: '○', phantom: '●', dish: '📡', antenna: '⊻', array: '▤', ppi: '◉', aircraft: '✈', ship: '⛴',
};
export const TRACE_COLORS = ['#ffd60a', '#3fd0ff', '#ff6bd6', '#6bff8b', '#ff9f43', '#a29bfe', '#ff5c5c', '#e0e0e0'];

export function nodeColor(node) {
  if (node.kind === 'instance') return DOMAIN_COLORS[node.domain] || '#555';
  return KIND_COLORS[node.kind] || '#555';
}

export async function api(path, body) {
  let response;
  try {
    response = await fetch('/api/' + path, body === undefined ? {} : {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
    });
  } catch {                                            // no answer at all ("Failed to fetch"): the program behind the page is gone
    document.dispatchEvent(new CustomEvent('lab-gone'));      // windows.js says so, and looks for it again
    throw new Error('The Lab does not answer: its program was closed or has stopped');
  }
  const data = await response.json().catch(() => ({ error: response.statusText }));
  if (!response.ok || data.error) throw new Error(String(data.error || response.statusText).replace(/^(Value|Emulation)Error: (?=.)/, ''));   // the sentence, not Python's name for it
  return data;
}

export function toast(message, error = false) {
  const el = document.getElementById('toast');
  el.textContent = message;
  el.className = 'show' + (error ? ' err' : '');
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => (el.className = ''), Math.min(12000, Math.max(error ? 5000 : 2200, 55 * String(message).length)));         // long enough to read it
}

export function showModal(title, content) {
  document.getElementById('modal-title').textContent = title;
  document.getElementById('modal-body').replaceChildren(content);
  document.getElementById('modal').classList.remove('hidden');
}

const consoleLines = workspace?.consoleLines ?? [];

export function log(message, level = '') {
  const entry = { text: `[${new Date().toLocaleTimeString()}] ${message}`, level };
  consoleLines.push(entry);
  emit('log-entry', entry);
}

function renderLog({ text, level }) {
  const el = document.getElementById('console');
  const line = document.createElement('div');
  if (level) line.className = level;
  line.textContent = text;
  el.appendChild(line);
  el.parentElement.scrollTop = el.parentElement.scrollHeight;
  if (level === 'err') {
    const badge = document.getElementById('console-badge');
    badge.textContent = String(Number(badge.textContent || 0) + 1);
    badge.classList.remove('hidden');
  }
}
for (const entry of consoleLines) renderLog(entry);
on('log-entry', renderLog);

let holding = 0, changedMeanwhile = false;
/** Many edits as one: the drawing follows once, after `work`. */
export function batch(work) {
  holding++;
  try { return work(); } finally {
    holding--;
    if (!holding && changedMeanwhile) { changedMeanwhile = false; markDirty(); }
  }
}

// -- undo of the schematic: the graph as it was after each edit ------------------------------------------------------
const history = workspace?.history ?? { undo: [], redo: [], now: '' }, DEEP = 40;
/** The next change belongs to the last one (the copies that follow an edit): one step back undoes both. */
export function amend(work) { history.amend = true; try { return work(); } finally { history.amend = false; } }
on('graph-loaded', () => { if (secondary) return; Object.assign(history, { undo: [], redo: [], now: state.graph ? JSON.stringify(state.graph) : '' }); });
on('graph-changed', () => {
  if (secondary || !state.graph || history.moving) return;
  const now = JSON.stringify(state.graph);
  if (now === history.now) return;
  if (!history.amend && history.now) { history.undo.push(history.now); if (history.undo.length > DEEP) history.undo.shift(); history.redo = []; }
  history.now = now;
});
export function stepBack(forward = false) {
  const [from, to] = forward ? [history.redo, history.undo] : [history.undo, history.redo];
  if (!from.length) return toast(forward ? 'Nothing to do again' : 'Nothing to undo');
  to.push(history.now);
  history.now = from.pop();
  state.graph = JSON.parse(history.now);
  state.selection = null;
  history.moving = true;
  try { markDirty(); } finally { history.moving = false; }
  emit('selection');
}

export function markDirty() {
  state.dirty = true;
  if (holding) { changedMeanwhile = true; return; }
  emit('graph-changed');
}

/** The Lab's theme. Every embedded tool gets it in its address (themed) and when it changes (setTheme), so the
 *  tools never show another theme than the Lab: they take `theme` over their own saved or system choice. */
export const labTheme = () => document.documentElement.dataset.theme || 'dark';
export function themed(url) {
  if (!url || url === 'about:blank') return url;
  const [path, hash = ''] = url.split('#');
  const clean = path.replace(/([?&])theme=[^&]*(&|$)/, (_, a, b) => (b ? a : '')).replace(/[?&]$/, '');
  return `${clean}${clean.includes('?') ? '&' : '?'}theme=${labTheme()}${hash ? '#' + hash : ''}`;
}
export function setTheme(theme) {
  document.documentElement.dataset.theme = theme;
  for (const frame of document.querySelectorAll('iframe')) {
    try { frame.contentWindow?.postMessage({ type: 'embeddyn:theme', theme }, '*'); } catch { /* not loaded */ }
  }
}

export const findNode = (id) => state.graph?.nodes.find((n) => n.id === id);
export const findPort = (nodeId, portName) => findNode(nodeId)?.ports.find((p) => p.name === portName);

// ---------------------------------------------------------------------------
// Recorded run data: column arrays per signal, time cursor for playback.
export const data = workspace?.data ?? {
  names: [], units: {}, index: {}, time: [], columns: [], cursor: -1, follow: true, replaying: false,
  events: [],          // {time_seconds, topic, payload, source}: UART lines and other adapter events

  reset(names = [], units = {}) {
    this.names = names; this.units = units; this.time = []; this.cursor = -1; this.events = [];
    this.index = Object.fromEntries(names.map((n, i) => [n, i]));
    this.columns = names.map(() => []);
  },
  append(rows) {
    for (const row of rows) {
      this.time.push(row[0]);
      for (let i = 0; i < this.columns.length; i++) this.columns[i].push(row[i + 1]);
    }
    if (this.follow) this.cursor = this.time.length - 1;
  },
  get length() { return this.time.length; },
  column(name) { const i = this.index[name]; return i === undefined ? null : this.columns[i]; },
  value(name, at = this.cursor) {
    const col = this.column(name);
    if (!col || at < 0 || at >= col.length) return null;
    return col[at];
  },
  now() { return this.cursor >= 0 ? this.time[this.cursor] : 0; },
  // First index with time >= t (binary search).
  indexAt(t) {
    let lo = 0, hi = this.time.length;
    while (lo < hi) { const mid = (lo + hi) >> 1; if (this.time[mid] < t) lo = mid + 1; else hi = mid; }
    return lo;
  },
};
window.embeddynLab = workspace ?? { state, data, bus, consoleLines };

// Value of a signal: recorded value at the cursor, else a live control, else the initial value.
export function signalValue(name) {
  if (!name) return null;
  const recorded = data.value(name);
  if (recorded !== null && recorded !== undefined) return recorded;
  const spec = state.graph?.signals?.[name];
  return spec ? Number(spec.initial ?? 0) : null;
}

export function signalUnit(name) {
  return data.units[name] ?? state.graph?.signals?.[name]?.unit ?? '';
}

export function formatValue(value, unit = '') {
  if (value === null || value === undefined || Number.isNaN(value)) return '—';
  if (Math.abs(value) < 1e-12) value = 0;
  const abs = Math.abs(value);
  let text;
  if (abs !== 0 && (abs < 1e-3 || abs >= 1e5)) {
    const prefixes = [[1e-9, 'n'], [1e-6, 'µ'], [1e-3, 'm'], [1, ''], [1e3, 'k'], [1e6, 'M']];
    if (unit && abs < 1e5) {
      const [scale, prefix] = prefixes.filter(([s]) => abs >= s).pop() || prefixes[0];
      return `${(value / scale).toPrecision(4)} ${prefix}${unit}`;
    }
    text = value.toExponential(3);
  } else {
    text = abs >= 100 ? value.toFixed(1) : abs >= 1 ? value.toFixed(3) : value.toFixed(4);
  }
  return unit ? `${text} ${unit}` : text;
}
