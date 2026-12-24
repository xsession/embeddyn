// An instrument of one's own: channels, calculated channels and the displays on its front panel, and what the recorded run
// gives for them. No page and no drawing in here: the editor (panelbuilder.js), the drawing (panelview.js) and the card of a
// placed one (instruments.js) ask it, and tests/mechatronics/test_panelmodel.py runs it alone. gui/panelmodel.py checks the
// same on the server and derives the pins.
//
//   { window: seconds | 'all', mode: 'roll'|'sweep', cols, rows,
//     channels: [{ name, label?, unit?, gain?, offset?, color, wave?, low?, high?, hz? }],      each is a pin; the last four are the trial signal
//     math:     [{ name, formula, unit?, color }],                         a formula over channels and other calculated ones
//     widgets:  [{ id, type, x, y, w, h, title?, of: [names], ... }] }      in cells of the panel's grid

export const PART = 'instrument_panel';
export const COLORS = ['#ffd60a', '#3fd0ff', '#ff6bd6', '#6bff8b', '#ff9f43', '#a29bfe', '#ff5c5c', '#e0e0e0'];
/** What can stand on the panel: its name, how many signals it takes, its first size, and what it begins with. */
export const WIDGETS = {
  trace: { name: 'Trace', about: 'signals over the time', most: 8, size: [8, 4], start: { layout: 'overlay', low: '', high: '', trigger: '', level: 0, edge: 'rise' } },
  value: { name: 'Value', about: 'a number, or what is measured of it', most: 1, size: [3, 2], start: { show: 'value', digits: '', min: '', max: '' } },
  gauge: { name: 'Gauge', about: 'a dial', most: 1, size: [4, 4], start: { show: 'value', low: 0, high: 1, min: '', max: '' } },
  bar: { name: 'Bar', about: 'a level; upright when it is higher than wide', most: 1, size: [2, 4], start: { show: 'value', low: 0, high: 1, min: '', max: '' } },
  lamp: { name: 'Lamp', about: 'lights above a level', most: 1, size: [2, 2], start: { level: 0.5, color: '#ff3b30' } },
  leds: { name: 'LED array', about: 'a lamp for each signal, with its label and when it was on', most: 16, size: [8, 4], start: { level: 0.5, plot: true, across: 1 } },
  logic: { name: 'Logic', about: 'signals as high and low', most: 8, size: [8, 4], start: { level: 0.5 } },
  xy: { name: 'X-Y', about: 'the second signal against the first', most: 2, size: [4, 4], start: {} },
  spectrum: { name: 'Spectrum', about: 'which frequencies are in it', most: 4, size: [6, 4], start: { db: false, top: '' } },
  table: { name: 'Table', about: 'value, least, most and mean of each', most: 16, size: [6, 4], start: {} },
  text: { name: 'Text', about: 'a heading', most: 0, size: [4, 1], start: {} },
};
export const MEASURES = { value: 'value now', mean: 'mean', rms: 'RMS', min: 'least', max: 'most', pp: 'peak to peak', freq: 'frequency', duty: 'duty (%)', slope: 'change per second' };
export const WAVES = { sine: 'sine', square: 'square', ramp: 'ramp', noise: 'noise', steady: 'steady' };
export const LIMITS = { channels: 16, math: 16, widgets: 40, cells: 48 };
const empty = (v) => v === undefined || v === null || String(v).trim() === '';
const number = (v, other) => (empty(v) || !Number.isFinite(Number(v)) ? other : Number(v));

// -- formulas ------------------------------------------------------------------------------------------------------------
const PURE = { min: [Math.min, 1, 9], max: [Math.max, 1, 9], abs: [Math.abs, 1], sqrt: [Math.sqrt, 1], exp: [Math.exp, 1], log: [Math.log, 1], log10: [Math.log10, 1], round: [Math.round, 1], floor: [Math.floor, 1], ceil: [Math.ceil, 1],
  sign: [Math.sign, 1], sin: [Math.sin, 1], cos: [Math.cos, 1], tan: [Math.tan, 1], asin: [Math.asin, 1], acos: [Math.acos, 1], atan: [Math.atan, 1], atan2: [Math.atan2, 2], deg: [(v) => v * 180 / Math.PI, 1], rad: [(v) => v * Math.PI / 180, 1], if: [(c, a, b) => (c ? a : b), 3] };
/** These remember what came before: [make its step (value, seconds since the last row, further arguments), arguments]. */
const LASTING = {
  ddt: [() => { let old = null; return (v, dt) => { const d = old === null || !(dt > 0) ? 0 : (v - old) / dt; old = v; return d; }; }, 1],
  integral: [() => { let sum = 0, old = null; return (v, dt) => { if (old !== null) sum += (v + old) / 2 * dt; old = v; return sum; }; }, 1],
  lowpass: [() => { let y = null; return (v, dt, tau) => (y = y === null || !(tau > 0) ? v : y + (v - y) * (1 - Math.exp(-dt / tau))); }, 2],
  peak: [() => { let top = -Infinity; return (v) => (top = Math.max(top, v)); }, 1],
};
export const FUNCTIONS = [...Object.keys(PURE), ...Object.keys(LASTING)];
/** A formula made ready to run over many rows: { names, begin() } where begin() gives a function (get(name), dt) for one pass. */
export function compile(text) {
  const src = String(text ?? '').trim(), tokens = src.match(/\d+\.?\d*(?:[eE][+-]?\d+)?|\.\d+|[A-Za-z_]\w*|[<>]=?|\S/g) || [], names = new Set();
  let k = 0;
  const wrong = (what) => { throw new Error(`"${src}": ${what}`); };
  const take = (...list) => (list.includes(tokens[k]) ? tokens[k++] : null);
  // every node is a maker: () => (get, dt) => number, so that a pass begins with nothing remembered
  const two = (a, b, f) => () => { const x = a(), y = b(); return (get, dt) => f(x(get, dt), y(get, dt)); };
  const OPS = { '+': (a, b) => a + b, '-': (a, b) => a - b, '*': (a, b) => a * b, '/': (a, b) => a / b, '<': (a, b) => Number(a < b), '>': (a, b) => Number(a > b), '<=': (a, b) => Number(a <= b), '>=': (a, b) => Number(a >= b) };
  const chain = (next, ...ops) => () => { let v = next(); for (let op; (op = take(...ops));) v = two(v, next(), OPS[op]); return v; };
  const sign = () => { if (take('-')) { const v = sign(); return () => { const x = v(); return (get, dt) => -x(get, dt); }; } take('+'); return power(); };
  const product = chain(sign, '*', '/'), sum = chain(product, '+', '-'), whole = chain(sum, '<', '>', '<=', '>=');
  const power = () => { const v = one(); return take('^') ? two(v, sign(), (a, b) => a ** b) : v; };
  function one() {
    const t = tokens[k++];
    if (t === undefined) throw new Error(src ? `"${src}" ends too early` : 'the formula is missing');
    if (t === '(') { const v = whole(); if (!take(')')) wrong(') is missing'); return v; }
    if (/^[\d.]/.test(t) && Number.isFinite(Number(t))) { const v = Number(t); return () => () => v; }
    if (!/^[A-Za-z_]/.test(t)) wrong(`${t} does not belong there`);
    if (take('(')) {
      const pure = Object.hasOwn(PURE, t) && PURE[t], lasting = Object.hasOwn(LASTING, t) && LASTING[t];
      if (!pure && !lasting) wrong(`there is no function ${t}`);
      const args = [whole()];
      while (take(',')) args.push(whole());
      if (!take(')')) wrong(') is missing');
      const [f, least, most = least] = pure || lasting;
      if (args.length < least || args.length > most) wrong(`${t} takes ${least} value${least > 1 ? 's' : ''}`);
      return () => {
        const list = args.map((a) => a()), step = lasting ? f() : null;
        return (get, dt) => { const v = list.map((a) => a(get, dt)); return step ? step(v[0], dt, ...v.slice(1)) : f(...v); };
      };
    }
    if (t === 'pi') return () => () => Math.PI;
    names.add(t);
    return () => (get) => get(t);
  }
  const root = whole();
  if (k < tokens.length) wrong(`${tokens[k]} does not belong there`);
  return { names: [...names], begin: root };
}

// -- is it whole -----------------------------------------------------------------------------------------------------------
const NAME = /^[A-Za-z_]\w*$/;
/** { findings: [{text, of}], order: the calculated channels that work, each after those it needs, with their formula ready }. */
export function solve(model) {
  const findings = [], tell = (text, of) => { findings.push({ text, of }); }, known = new Set(), ready = new Map(), order = [];
  const channels = model.channels || [], math = model.math || [], widgets = model.widgets || [];
  for (const [list, kind] of [[channels, 'channel'], [math, 'math']]) list.forEach((c, k) => {
    const of = `${kind}:${k}`;
    if (!NAME.test(c.name || '')) tell(`${c.name || 'a name that is empty'}: a name begins with a letter and has letters, digits and _ only`, of);
    else if (known.has(c.name)) tell(`there are two channels called ${c.name}`, of);
    else if (c.name === 'pi' || FUNCTIONS.includes(c.name)) tell(`${c.name} is a function: choose another name`, of);
    known.add(c.name);
  });
  math.forEach((m, k) => {
    try {
      const f = compile(m.formula), strange = f.names.find((n) => !known.has(n));
      if (strange) throw new Error(`"${m.formula}": there is no channel ${strange}`);
      ready.set(m.name, { ...f, name: m.name, of: `math:${k}` });
    } catch (error) { tell(`${m.name}: ${error.message}`, `math:${k}`); }
  });
  const state = new Map();
  const visit = (name) => {                                     // false: it goes round in a circle or needs one that does not work
    if (channels.some((c) => c.name === name)) return true;
    if (state.has(name)) return state.get(name) === 'done';
    const f = ready.get(name);
    if (!f) return false;
    state.set(name, 'open');
    if (f.names.every(visit)) { state.set(name, 'done'); order.push(f); return true; }
    if (f.names.some((n) => state.get(n) === 'open')) tell(`${name} depends on itself`, f.of);
    state.set(name, 'bad');
    return false;
  };
  for (const name of ready.keys()) visit(name);
  widgets.forEach((w, k) => {
    const kind = WIDGETS[w.type], of = `widget:${w.id}`, what = w.title || kind?.name || w.type;
    if (!kind) return tell(`there is no display ${w.type}`, of);
    for (const n of [...(w.of || []), w.type === 'trace' ? w.trigger : ''].filter(Boolean)) if (!known.has(n)) tell(`${what} shows ${n}, which is not there`, of);
    if (kind.most && !(w.of || []).length) tell(`${what} shows nothing yet: tick a signal`, of);
    if (w.type === 'xy' && (w.of || []).length === 1) tell(`${what} needs two signals`, of);
    if (['gauge', 'bar'].includes(w.type) && !(number(w.high, NaN) > number(w.low, NaN))) tell(`${what}: the top must be above the foot`, of);
    if (w.type === 'trace' && !empty(w.low) && !empty(w.high) && !(Number(w.high) > Number(w.low))) tell(`${what}: the top must be above the foot`, of);
    if (widgets.slice(0, k).some((o) => overlap(o, w))) tell(`${what} lies over another display`, of);
  });
  if (!channels.length) tell('the instrument has no channel yet: add one', 'channels');
  if (!widgets.length) tell('the panel is empty: add a display', 'widgets');
  return { findings, order };
}
export const pins = (model) => (model.channels || []).map((c) => ({ name: c.name, direction: 'in', unit: c.unit || '' }));

// -- the grid -----------------------------------------------------------------------------------------------------------------
export const overlap = (a, b) => a !== b && a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h;
/** Can this display stand there? */
export const fits = (model, id, box) => box.w >= 1 && box.h >= 1 && box.x >= 0 && box.y >= 0 && box.x + box.w <= model.cols && box.y + box.h <= model.rows && !model.widgets.some((w) => w.id !== id && overlap(w, box));
/** The first free place for a display of this size; the panel grows downwards when it has none. */
export function place(model, w, h) {
  w = Math.min(w, model.cols);
  for (let y = 0; ; y++) for (let x = 0; x + w <= model.cols; x++) {
    const box = { x, y, w, h };
    if (!model.widgets.some((o) => overlap(o, box))) { model.rows = Math.max(model.rows, y + h); return box; }
  }
}
export function add(model, type, of) {
  const kind = WIDGETS[type];
  let k = 1;
  while (model.widgets.some((w) => w.id === `${type}${k}`)) k++;
  const names = [...model.channels, ...model.math].map((c) => c.name);
  const widget = { id: `${type}${k}`, type, title: type === 'text' ? 'Heading' : '', of: of || (kind.most ? names.slice(0, type === 'xy' ? 2 : type === 'leds' ? 8 : kind.most > 1 ? 4 : 1) : []), ...kind.start, ...place(model, ...kind.size) };
  model.widgets.push(widget);
  return widget;
}
/** A channel gets another name; formulas and displays follow. */
export function rename(model, item, to) {
  const from = item.name, twice = [...model.channels, ...model.math].filter((c) => c.name === from).length > 1;
  item.name = to;
  if (!from || !to || twice) return;
  const word = new RegExp(`\\b${from}\\b`, 'g');
  for (const m of model.math) m.formula = String(m.formula ?? '').replace(word, to);
  for (const w of model.widgets) { w.of = w.of.map((n) => (n === from ? to : n)); if (w.trigger === from) w.trigger = to; }
}

// -- what the run gives ---------------------------------------------------------------------------------------------------------
/** The columns of all channels, kept up to date with the rows of a run that grow.
 *  `run`: { time, length, column(signal) }; `signals`: {channel: signal}; `rest(signal)`: its value before there is a run. */
export function series(model, found = solve(model)) {
  let time = null, columns = new Map(), steps = null, done = 0;
  const scale = (c) => [number(c.gain, 1), number(c.offset, 0)], plain = (c) => { const [g, o] = scale(c); return g === 1 && o === 0; };
  return {
    update(run, signals) {
      if (run.time !== time || run.length < done) {             // another run: begin again
        time = run.time; done = 0; columns = new Map();
        steps = found.order.map((f) => ({ name: f.name, step: f.begin() }));
      }
      const raw = model.channels.map((c) => [c, signals[c.name] ? run.column(signals[c.name]) : null]);
      for (const [c, col] of raw) if (!col) columns.delete(c.name); else if (plain(c)) columns.set(c.name, col); else if (!columns.has(c.name)) columns.set(c.name, []);
      for (const s of steps) if (!columns.has(s.name)) columns.set(s.name, []);
      for (let i = done; i < run.length; i++) {
        for (const [c, col] of raw) if (col && !plain(c)) { const [g, o] = scale(c); columns.get(c.name).push(col[i] === null || col[i] === undefined ? null : col[i] * g + o); }
        const dt = i ? time[i] - time[i - 1] : 0;
        let missing = false;
        const get = (n) => { const v = columns.get(n)?.[i]; if (v === null || v === undefined) missing = true; return v ?? 0; };
        for (const s of steps) { missing = false; const v = s.step(get, dt); columns.get(s.name).push(missing || !Number.isFinite(v) ? null : v); }
      }
      done = run.length;
    },
    column: (name) => columns.get(name) || null,
    /** The values with no run: what the signals start with. */
    atRest(signals, rest) {
      const out = {};
      for (const c of model.channels) { const v = signals[c.name] ? rest(signals[c.name]) : null, [g, o] = scale(c); out[c.name] = v === null || v === undefined ? null : v * g + o; }
      for (const f of found.order) { let missing = false; const v = f.begin()((n) => { if (out[n] === null || out[n] === undefined) missing = true; return out[n] ?? 0; }, 0); out[f.name] = missing || !Number.isFinite(v) ? null : v; }
      return out;
    },
  };
}
/** Where a time is among the rows: the first that is not before it. */
export function indexAt(time, t, n = time.length) { let lo = 0, hi = n; while (lo < hi) { const mid = (lo + hi) >> 1; if (time[mid] < t) lo = mid + 1; else hi = mid; } return lo; }
/** The stretch of time on the screen: {t0, t1, i0, i1}, the rows i0 up to i1 (not included). */
export function stretch(model, time, cursor, whole = 1) {
  const now = cursor >= 0 ? time[cursor] : 0, span = model.window === 'all' ? null : number(model.window, 0.5) || 0.5;
  let t0 = 0, t1 = Math.max(whole, now);
  if (span !== null) { if (model.mode === 'sweep') { t0 = Math.floor(now / span + 1e-9) * span; t1 = t0 + span; } else { t1 = Math.max(now, span); t0 = t1 - span; } }
  return { t0, t1, i0: Math.max(0, indexAt(time, t0, cursor + 1) - 1), i1: cursor + 1 };
}
/** The latest whole screen that begins where the signal crosses the level; null when it does not. A tenth of it is before the crossing. */
export function triggered(col, time, cursor, span, level, edge) {
  const last = indexAt(time, time[cursor] - span * 0.9 + 1e-12, cursor + 1), first = Math.max(1, indexAt(time, time[cursor] - span * 6, cursor + 1));
  for (let i = Math.min(last, cursor); i >= first; i--) {
    const a = col[i - 1], b = col[i];
    if (time[i] > time[cursor] - span * 0.9 + 1e-9 || a === null || b === null) continue;
    if (edge === 'fall' ? a > level && b <= level : a < level && b >= level) {
      const t0 = time[i] - span * 0.1, t1 = t0 + span;
      return { t0, t1, i0: Math.max(0, indexAt(time, t0, cursor + 1) - 1), i1: Math.min(cursor + 1, indexAt(time, t1, cursor + 1) + 1) };
    }
  }
  return null;
}
/** What is measured of a column between two rows; null: nothing to measure. */
export function measure(col, time, i0, i1, what) {
  if (!col || i1 <= i0) return null;
  if (what === 'value') return col[i1 - 1] ?? null;
  let n = 0, sum = 0, square = 0, low = Infinity, high = -Infinity;
  for (let i = i0; i < i1; i++) { const v = col[i]; if (v === null || v === undefined) continue; n++; sum += v; square += v * v; if (v < low) low = v; if (v > high) high = v; }
  if (!n) return null;
  if (what === 'mean') return sum / n;
  if (what === 'rms') return Math.sqrt(square / n);
  if (what === 'min') return low;
  if (what === 'max') return high;
  if (what === 'pp') return high - low;
  if (what === 'slope') { const a = col[i0], b = col[i1 - 1], dt = time[i1 - 1] - time[i0]; return a === null || b === null || !(dt > 0) ? null : (b - a) / dt; }
  // frequency and duty: whole periods between rising edges, with a band round the middle so that noise is not counted
  const middle = (low + high) / 2, band = (high - low) * 0.1;
  if (!(high > low)) return what === 'freq' ? 0 : null;
  let up = null, first = null, latest = null, rises = 0, on = 0, sinceFirst = 0;
  for (let i = i0; i < i1; i++) {
    const v = col[i];
    if (v === null || v === undefined) continue;
    if (first !== null && up && i > i0) sinceFirst += time[i] - time[i - 1];
    if (up !== true && v > middle + band) { if (up === false) { if (first === null) { first = time[i]; sinceFirst = 0; } else { rises++; on = sinceFirst; } latest = time[i]; } up = true; } else if (up !== false && v < middle - band) up = false;
  }
  if (!rises) return what === 'freq' ? 0 : null;
  return what === 'freq' ? rises / (latest - first) : 100 * on / (latest - first);
}
/** The amplitudes over the frequency: { step: Hz between two, bins: [amplitude] } of `points` (a power of two) samples. */
export function spectrum(col, time, i0, i1, points = 1024) {
  if (!col || i1 - i0 < 8) return null;
  const t0 = time[i0], span = time[i1 - 1] - t0, re = new Float64Array(points), im = new Float64Array(points);
  if (!(span > 0)) return null;
  let mean = 0;
  for (let k = 0, i = i0; k < points; k++) {
    const t = t0 + span * k / points;
    while (i < i1 - 2 && time[i + 1] <= t) i++;
    const a = col[i] ?? 0, b = col[i + 1] ?? a, dt = time[i + 1] - time[i];
    re[k] = dt > 0 ? a + (b - a) * (t - time[i]) / dt : a;
    mean += re[k] / points;
  }
  for (let k = 0; k < points; k++) re[k] = (re[k] - mean) * (0.5 - 0.5 * Math.cos(2 * Math.PI * k / points));
  for (let i = 1, j = 0; i < points; i++) { let bit = points >> 1; for (; j & bit; bit >>= 1) j ^= bit; j ^= bit; if (i < j) [re[i], re[j]] = [re[j], re[i]]; }
  for (let size = 2; size <= points; size *= 2) for (let k = 0; k < size / 2; k++) {
    const angle = -2 * Math.PI * k / size, c = Math.cos(angle), s = Math.sin(angle);
    for (let a = k; a < points; a += size) { const b = a + size / 2, x = re[b] * c - im[b] * s, y = re[b] * s + im[b] * c; re[b] = re[a] - x; im[b] = im[a] - y; re[a] += x; im[a] += y; }
  }
  // no more than the run was sampled with: above half its rate there is nothing real
  const rate = (i1 - i0 - 1) / span, bins = [];
  for (let k = 0; k < points / 2 && k / span <= rate / 2; k++) bins.push(4 * Math.hypot(re[k], im[k]) / points);
  return { step: 1 / span, bins };
}

// -- trial signals for the editor --------------------------------------------------------------------------------------------------
/** A made-up run of the channels: `seconds` long up to the time `now`. The signal of a channel has the channel's name. */
export function trial(model, now = 2) {
  const span = model.window === 'all' ? 2 : number(model.window, 0.5) || 0.5, from = Math.max(0, now - span * 2.5), n = 1200, time = Array.from({ length: n }, (_, i) => from + (now - from) * i / (n - 1));
  const columns = Object.fromEntries(model.channels.map((c, k) => {
    const low = number(c.low, -1), high = number(c.high, 1), hz = number(c.hz, 0) || (k % 3 + 2) / span, wave = c.wave || 'sine';
    return [c.name, time.map((t, i) => {
      const turn = t * hz, part = turn - Math.floor(turn), noise = Math.abs(Math.sin((i + Math.round(from * 997)) * 12.9898 + k * 78.233) * 43758.5453) % 1;
      const f = wave === 'square' ? Number(part < 0.4) : wave === 'ramp' ? part : wave === 'noise' ? noise : wave === 'steady' ? 0.6 : 0.5 + 0.5 * Math.sin(2 * Math.PI * turn);
      return low + (high - low) * f;
    })];
  }));
  return { time, length: n, column: (name) => columns[name] || null };
}

// -- to begin with -------------------------------------------------------------------------------------------------------------------
const channel = (name, k, more = {}) => ({ name, label: '', unit: '', gain: 1, offset: 0, color: COLORS[k % COLORS.length], wave: 'sine', low: -1, high: 1, hz: '', ...more });
/** A colour that no channel has yet, as long as there is one. */
export const freeColor = (model) => { const all = [...model.channels, ...model.math]; return COLORS.find((c) => !all.some((o) => o.color === c)) || COLORS[(all.length * 3 + 1) % COLORS.length]; };
export const newChannel = (model, name) => channel(name, 0, { color: freeColor(model) });
const panel = (channels, math, widgets, more = {}) => {
  const count = {};
  return { window: 0.5, mode: 'roll', cols: 12, rows: 8, channels, math, ...more,
    widgets: widgets.map(([type, of, x, y, w, h, opt = {}]) => ({ id: `${type}${count[type] = (count[type] || 0) + 1}`, type, title: '', of: [of].flat().filter(Boolean), ...WIDGETS[type].start, x, y, w, h, ...opt })) };
};
/** Eight lamps; `STARTERS` in gui/panelmodel.py has the same for the library's LED array. */
const ledArray = () => panel([...'ABCDEFGH'].map((n, k) => channel(n, k, { label: `LED ${k + 1}`, wave: 'square', low: 0, high: 1, hz: k + 1 })), [], [['leds', [...'ABCDEFGH'], 0, 0, 12, 8]], { window: 2 });
export const TEMPLATES = {
  scope: ['Scope that measures', 'Two channels with a trigger, their spectrum, and frequency, RMS and peak to peak as numbers.', () => panel(
    [channel('A', 0), channel('B', 1, { wave: 'square', low: 0, high: 1 })], [],
    [['trace', ['A', 'B'], 0, 0, 9, 5, { trigger: 'A' }], ['spectrum', ['A', 'B'], 0, 5, 9, 3], ['value', 'A', 9, 0, 3, 2, { show: 'freq', title: 'A frequency' }], ['value', 'A', 9, 2, 3, 2, { show: 'rms', title: 'A RMS' }], ['value', 'B', 9, 4, 3, 2, { show: 'duty', title: 'B duty' }], ['value', 'B', 9, 6, 3, 2, { show: 'pp', title: 'B peak to peak' }]])],
  power: ['Power meter', 'Voltage and current in; power and energy are calculated.', () => panel(
    [channel('U', 0, { unit: 'V', low: 11, high: 12.6 }), channel('I', 1, { unit: 'A', low: 0, high: 3 })],
    [{ name: 'P', formula: 'U*I', unit: 'W', color: COLORS[2] }, { name: 'E', formula: 'integral(P)', unit: 'J', color: COLORS[3] }],
    [['value', 'U', 0, 0, 3, 2], ['value', 'I', 3, 0, 3, 2], ['value', 'P', 6, 0, 3, 2, { show: 'mean', title: 'Power, mean' }], ['value', 'E', 9, 0, 3, 2, { title: 'Energy' }], ['trace', ['U', 'I', 'P'], 0, 2, 12, 6, { layout: 'stack' }]])],
  machine: ['Machine dashboard', 'Dial, level, warning lamp and a trace, with limits that turn red.', () => panel(
    [channel('speed', 0, { unit: 'rpm', low: 500, high: 3200 }), channel('current', 1, { unit: 'A', low: 0, high: 6 }), channel('temperature', 4, { unit: '°C', low: 30, high: 80, hz: 0.5 })], [],
    [['gauge', 'speed', 0, 0, 5, 5, { low: 0, high: 4000, max: 3000 }], ['bar', 'current', 5, 0, 2, 5, { low: 0, high: 8, max: 5 }], ['bar', 'temperature', 7, 0, 2, 5, { low: 0, high: 100, max: 70 }], ['lamp', 'temperature', 9, 0, 3, 3, { level: 70, title: 'Too hot' }], ['value', 'speed', 9, 3, 3, 2, { show: 'mean', title: 'Mean speed' }], ['trace', ['speed', 'current', 'temperature'], 0, 5, 12, 3, { layout: 'stack' }]])],
  control: ['Control loop', 'What was asked and what came: the error, its RMS and the largest one.', () => panel(
    [channel('wanted', 0, { wave: 'square' }), channel('actual', 1)], [{ name: 'error', formula: 'wanted - actual', unit: '', color: COLORS[6] }, { name: 'worst', formula: 'peak(abs(error))', unit: '', color: COLORS[4] }],
    [['trace', ['wanted', 'actual'], 0, 0, 9, 5], ['trace', 'error', 0, 5, 9, 3], ['value', 'error', 9, 0, 3, 3, { show: 'rms', title: 'Error, RMS' }], ['value', 'worst', 9, 3, 3, 3, { title: 'Largest error' }], ['value', 'actual', 9, 6, 3, 2]])],
  leds: ['LED array with time plot', 'Eight lamps, each with its label and a plot of when it was on.', () => ledArray()],
  blank: ['Empty panel', 'One channel and one number; add what you need.', () => panel([channel('A', 0)], [], [['value', 'A', 0, 0, 4, 3]])],
};
/** A ready instrument with its settings as a panel, or null for one that is no picture of signals. Its channels keep their names, so wires stay. */
export function fromReady(base, s = {}, ports = [], used = []) {
  const all = ports.map((p) => p.name), names = used.length ? all.filter((n, k) => used.includes(n) || k < 1) : all.slice(0, base === 'logic_analyser' || base === 'data_table' ? 4 : 8);
  const channels = names.map((n) => channel(n, Math.max(0, all.indexOf(n)))), more = { window: s.timebase ?? 0.5, mode: s.mode === 'sweep' ? 'sweep' : 'roll' };
  if (base === 'oscilloscope') return panel(channels, [], [['trace', names, 0, 0, 12, 8, { layout: s.layout || 'stack' }]], more);
  if (base === 'logic_analyser') return panel(channels.map((c) => ({ ...c, wave: 'square', low: 0 })), [], [['logic', names, 0, 0, 12, 8, { level: number(s.threshold, 0.5) }]], more);
  if (base === 'xy_plotter') { const two = all.slice(0, 2); return panel(two.map((n, k) => channel(n, k, { hz: 2 + k * 2 })), [], [['xy', two, 0, 0, 12, 8]], { window: 'all' }); }
  if (base === 'gauge') { const low = number(s.minimum, -1), high = number(s.maximum, 1); return panel([{ ...channels[0], low, high }], [], [['gauge', names[0], 0, 0, 12, 8, { low, high }]]); }
  if (base === 'led') { const level = number(s.threshold, 0.5); return panel([{ ...channels[0], wave: 'square', low: 0, high: level * 2 || 1 }], [], [['lamp', names[0], 0, 0, 12, 8, { level, color: s.color || '#ff3b30' }]]); }
  if (base === 'multimeter') { const show = Object.hasOwn(MEASURES, s.mode) ? s.mode : 'value'; return panel(channels.slice(0, 1), [], [['value', names[0], 0, 0, 12, 5, { show }], ...['min', 'mean', 'max'].map((m, k) => ['value', names[0], k * 4, 5, 4, 3, { show: m, title: MEASURES[m] }])], { window: number(s.window, 0.1) }); }
  if (base === 'data_table') return panel(channels, [], [['table', names, 0, 0, 12, 8]]);
  return null;
}
export const editable = (base) => ['oscilloscope', 'logic_analyser', 'xy_plotter', 'gauge', 'led', 'multimeter', 'data_table'].includes(base);
