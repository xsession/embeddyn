// The editor of an instrument of one's own, inside Add component › Instrument (partforms.js): its front panel on a grid,
// where displays are put, moved and sized with the mouse, its channels, and the channels calculated from them. What the
// panel is: panelmodel.js; how it is drawn, here and on the card of a placed one: panelview.js.
import { data, state as lab, toast } from './store.js';
import * as pm from './panelmodel.js';
import { boxOf, Panel } from './panelview.js';

export const PART = pm.PART, editable = pm.editable;
export const starts = () => Object.values(pm.TEMPLATES).map(([name, text, make]) => ({ name: `▤ ${name}`, text, doc: { name, base: PART, settings: { model: make() } } }));
const TABS = [['widgets', 'Displays'], ['channels', 'Channels'], ['math', 'Calculated'], ['screen', 'Screen']], UNDO = 80, GRIP = 12;
const TIMES = [0.001, 0.002, 0.005, 0.01, 0.02, 0.05, 0.1, 0.2, 0.5, 1, 2, 5, 10, 30, 60];
export const spanName = (v) => (v === 'all' ? 'whole run' : v >= 1 ? `${v} s` : `${Number((v * 1000).toPrecision(3))} ms`);
export const spans = (now) => ['all', ...new Set([...TIMES, ...(now === 'all' ? [] : [Number(now)])].sort((a, b) => a - b))];
function h(tag, attrs = {}, ...children) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v === undefined || v === null || v === false) continue;
    if (k.startsWith('on')) e.addEventListener(k.slice(2), v);
    else if (k === 'class') e.className = v;
    else if (k in e && k !== 'list') e[k] = v;
    else e.setAttribute(k, v);
  }
  e.append(...children.flat(Infinity).filter((c) => c !== null && c !== undefined && c !== false));
  return e;
}

/** What the editor remembers of the instrument that is open. */
const views = new WeakMap();
function viewOf(ed) {
  let ui = views.get(ed.doc);
  if (!ui) views.set(ed.doc, ui = { tab: 'widgets', sel: ed.doc.settings.model.widgets[0]?.id || '', undo: [], redo: [], last: '', at: 0, paused: false, clock: 2, real: true, trials: new Set() });
  return ui;
}
const modelOf = (ed) => ed.doc.settings.model;
const target = (ed) => (ed.target ? lab.graph?.nodes.find((n) => n.id === ed.target) : null);
/** Is there a run whose signals the placed instrument shows? */
const recorded = (ed) => Boolean(data.length && target(ed)?.ports.some((p) => p.signal && modelOf(ed).channels.some((c) => c.name === p.name)));

/** Change the panel: `key` joins the steps of one drag or one word into one undo; `quiet`: the form stays as it is. */
function change(ed, work, { key = '', quiet = false } = {}) {
  const ui = viewOf(ed), before = JSON.stringify(modelOf(ed));
  work(modelOf(ed));
  if (JSON.stringify(modelOf(ed)) !== before) {
    if (!key || key !== ui.last || performance.now() - ui.at > 1200) { ui.undo.push(before); if (ui.undo.length > UNDO) ui.undo.shift(); }
    ui.redo = []; ui.last = key; ui.at = performance.now();
    ed.changed();
  }
  if (!quiet) ed.form();
  ed.panelPaint?.();
}
function step(ed, from, to) {
  const ui = viewOf(ed), text = ui[from].pop();
  if (!text) return;
  ui[to].push(JSON.stringify(modelOf(ed)));
  ed.doc.settings.model = JSON.parse(text); ui.last = '';
  ed.changed(); ed.form(); ed.panelPaint?.();
}
const selected = (ed) => modelOf(ed).widgets.find((w) => w.id === viewOf(ed).sel);
function choose(ed, id) { const ui = viewOf(ed); if (ui.sel === id && ui.tab === 'widgets') return; ui.sel = id; ui.tab = 'widgets'; ed.form(); ed.panelPaint?.(); }
function drop(ed) {
  const ui = viewOf(ed), gone = selected(ed);
  if (!gone) return;
  change(ed, (m) => { m.widgets = m.widgets.filter((w) => w !== gone); ui.sel = m.widgets.at(-1)?.id || ''; });
}
function twin(ed) {
  const o = selected(ed);
  if (!o) return;
  if (modelOf(ed).widgets.length >= pm.LIMITS.widgets) return toast(`${pm.LIMITS.widgets} displays are the most`, true);
  change(ed, (m) => { const made = pm.add(m, o.type), { id, x, y, w, h: tall, ...rest } = structuredClone(o); m.widgets.pop(); Object.assign(made, rest, pm.place(m, w, tall)); m.widgets.push(made); viewOf(ed).sel = made.id; });
}

// -- the left side ---------------------------------------------------------------------------------------------------------------
const row = (text, ...controls) => h('label', { class: 'be-field' }, h('span', {}, text), controls.length > 1 ? h('span', { class: 'bb-triple' }, controls) : controls);
const note = (text) => h('p', { class: 'ps-soft' }, text);
const wrongOf = (found, of) => found.findings.filter((f) => f.of === of).map((f) => h('p', { class: 'be-finding error' }, f.text));
const words = (ed, o, key, more = {}) => h('input', { value: o[key] ?? '', ...more, oninput: (e) => change(ed, () => { o[key] = e.target.value; }, { key: `${o.id || o.name}.${key}`, quiet: true }) });
const amount = (ed, o, key, more = {}) => h('input', { type: 'number', step: 'any', value: o[key] ?? '', ...more, oninput: (e) => { if (!e.target.validity.badInput) change(ed, () => { o[key] = e.target.value === '' ? more.must ?? '' : Number(e.target.value); }, { key: `${o.id || o.name}.${key}`, quiet: true }); } });
const pickOne = (list, value, onpick, more = {}) => h('select', { ...more, onchange: (e) => onpick(e.target.value) }, list.map(([v, t]) => h('option', { value: v, selected: String(v) === String(value) }, t)));
const colour = (ed, o) => h('input', { type: 'color', class: 'pn-colour', value: o.color, 'aria-label': `colour of ${o.name || o.title || 'the lamp'}`, oninput: (e) => change(ed, () => { o.color = e.target.value; }, { key: `${o.id || o.name}.color`, quiet: true }) });

export function form(ed) {
  const ui = viewOf(ed), m = modelOf(ed), found = pm.solve(m), kinds = { widgets: /^widget/, channels: /^channel/, math: /^math/ };
  return [h('h3', { 'data-seg': 'looks', 'data-seg-own': '1' }, 'The front panel'),
    h('div', { class: 'bb-tabs', role: 'tablist' }, TABS.map(([id, name]) => h('button', { type: 'button', role: 'tab', 'aria-selected': String(ui.tab === id), class: `${ui.tab === id ? 'active' : ''} ${kinds[id] && found.findings.some((f) => kinds[id].test(f.of)) ? 'bad' : ''}`, onclick: () => { ui.tab = id; ed.form(); } }, name, h('small', {}, m[id] ? m[id].length : `${m.cols} × ${m.rows}`)))),
    { widgets: widgetsTab, channels: channelsTab, math: mathTab, screen: screenTab }[ui.tab](ed, ui, m, found)];
}

function widgetsTab(ed, ui, m, found) {
  const o = selected(ed), all = [...m.channels, ...m.math];
  return [h('div', { class: 'bb-add', role: 'group', 'aria-label': 'Add a display' }, Object.entries(pm.WIDGETS).map(([type, k]) => h('button', { type: 'button', title: `Add: ${k.about}`, onclick: () => {
    if (m.widgets.length >= pm.LIMITS.widgets) return toast(`${pm.LIMITS.widgets} displays are the most`, true);
    if (m.rows >= pm.LIMITS.cells) return toast('The panel is full: make something smaller first', true);
    change(ed, () => { ui.sel = pm.add(m, type).id; });
  } }, `＋ ${k.name}`))),
  h('div', { class: 'bb-list' }, m.widgets.map((w) => h('button', { type: 'button', class: `bb-item ${w.id === ui.sel ? 'sel' : ''}`, 'aria-pressed': String(w.id === ui.sel), onclick: () => choose(ed, w.id) }, h('b', {}, w.title || pm.WIDGETS[w.type]?.name || w.type), h('small', {}, w.of.join(', '))))),
  o ? widgetCard(ed, o, all, found) : note('Click a display here or in the picture to change it.')];
}
function widgetCard(ed, o, all, found) {
  const kind = pm.WIDGETS[o.type], set = (key, v) => change(ed, () => { o[key] = v; }), names = all.map((c) => [c.name, c.name]);
  const signals = kind.most === 0 ? null : kind.most === 1 ? row('Shows', pickOne([...(o.of.length ? [] : [['', 'choose…']]), ...names], o.of[0] || '', (v) => change(ed, () => { o.of = v ? [v] : []; })))
    : o.type === 'xy' ? [row('Across', pickOne([['', '—'], ...names], o.of[0] || '', (v) => change(ed, () => { o.of = [v, o.of[1]].filter(Boolean); }))), row('Upwards', pickOne([['', '—'], ...names], o.of[1] || '', (v) => change(ed, () => { o.of = [o.of[0], v].filter(Boolean); })))]
      : h('div', { class: 'pn-ticks', role: 'group', 'aria-label': 'Signals it shows' }, all.map((c) => h('label', { class: 'pf-tick' }, h('input', { type: 'checkbox', checked: o.of.includes(c.name), onchange: (e) => {
        if (e.target.checked && o.of.length >= kind.most) { e.target.checked = false; return toast(`It shows ${kind.most} signals at the most`, true); }
        change(ed, () => { const on = new Set(o.of); if (e.target.checked) on.add(c.name); else on.delete(c.name); o.of = all.map((q) => q.name).filter((n) => on.has(n)); });
      } }), h('i', { style: `background:${c.color}` }), c.name)));
  const show = ['value', 'gauge', 'bar'].includes(o.type) ? row('Reading', pickOne(Object.entries(pm.MEASURES), o.show, (v) => set('show', v), { title: 'All but the value now are measured over the time shown' })) : null;
  const limits = ['value', 'gauge', 'bar'].includes(o.type) ? row('Red below, above', amount(ed, o, 'min', { placeholder: 'never', 'aria-label': 'red below' }), amount(ed, o, 'max', { placeholder: 'never', 'aria-label': 'red above' })) : null;
  const more = {
    trace: () => [row('Traces', pickOne([['overlay', 'over each other'], ['stack', 'each in its own strip']], o.layout, (v) => set('layout', v))), row('Scale from, to', amount(ed, o, 'low', { placeholder: 'fits', 'aria-label': 'scale from' }), amount(ed, o, 'high', { placeholder: 'fits', 'aria-label': 'scale to' })),
      row('Trigger', pickOne([['', 'none: it runs on'], ...names], o.trigger, (v) => set('trigger', v), { title: 'The picture stands still: it begins where this signal crosses the level' })),
      o.trigger ? row('at level', amount(ed, o, 'level', { must: 0, 'aria-label': 'trigger level' }), pickOne([['rise', 'rising ↗'], ['fall', 'falling ↘']], o.edge, (v) => set('edge', v), { 'aria-label': 'trigger edge' })) : null],
    value: () => [row('Decimals', amount(ed, o, 'digits', { min: 0, max: 9, step: 1, placeholder: 'as it fits' }))],
    gauge: () => [row('Scale from, to', amount(ed, o, 'low', { 'aria-label': 'scale from' }), amount(ed, o, 'high', { 'aria-label': 'scale to' }))],
    bar: () => [row('Scale from, to', amount(ed, o, 'low', { 'aria-label': 'scale from' }), amount(ed, o, 'high', { 'aria-label': 'scale to' }))],
    lamp: () => [row('On above', amount(ed, o, 'level', { must: 0 })), row('Colour', colour(ed, o))],
    leds: () => [row('On above', amount(ed, o, 'level', { must: 0 })), row('Lamps across', pickOne([1, 2, 3, 4, 6, 8].map((n) => [n, n === 1 ? 'one below the other' : String(n)]), o.across, (v) => set('across', Number(v)))),
      h('label', { class: 'pf-tick', title: 'A strip beside each lamp: when it was on' }, h('input', { type: 'checkbox', checked: o.plot !== false, onchange: (e) => set('plot', e.target.checked) }), 'Time plot beside each lamp'),
      o.of.length ? h('h4', {}, 'Labels') : null, ...o.of.map((n) => { const c = all.find((q) => q.name === n); return c ? h('div', { class: 'pn-label' }, colour(ed, c), h('code', {}, n), words(ed, c, 'label', { placeholder: n, 'aria-label': `label of ${n}` })) : null; })],
    logic: () => [row('High above', amount(ed, o, 'level', { must: 0 }))],
    spectrum: () => [row('Up to (Hz)', amount(ed, o, 'top', { min: 0, placeholder: 'as it fits' })), h('label', { class: 'pf-tick' }, h('input', { type: 'checkbox', checked: o.db, onchange: (e) => set('db', e.target.checked) }), 'In decibels, 80 dB high')],
  }[o.type];
  return h('div', { class: 'bb-card sel' }, h('b', {}, kind.name), note(`${kind.about[0].toUpperCase()}${kind.about.slice(1)}.`), row(o.type === 'text' ? 'Text' : 'Title', words(ed, o, 'title', { placeholder: o.type === 'text' ? '' : o.of.join(', ') })), signals, show, more?.(), limits,
    wrongOf(found, `widget:${o.id}`), h('div', { class: 'be-row' }, h('button', { type: 'button', title: 'Another one like it (Ctrl+D)', onclick: () => twin(ed) }, 'Duplicate'), h('button', { type: 'button', class: 'danger', title: 'Delete', onclick: () => drop(ed) }, 'Remove')));
}

/** A new name for a channel, when it can have it; formulas and displays follow. */
function named(ed, item) {
  return h('input', { value: item.name, class: 'pn-name', 'aria-label': `name of ${item.name}`, onchange: (e) => {
    const m = modelOf(ed), to = e.target.value.trim();
    if (to === item.name) return;
    const no = !/^[A-Za-z_]\w*$/.test(to) ? 'A name begins with a letter and has letters, digits and _ only' : [...m.channels, ...m.math].some((c) => c !== item && c.name === to) ? `There is a channel ${to} already` : to === 'pi' || pm.FUNCTIONS.includes(to) ? `${to} is a function: choose another name` : '';
    if (no) { toast(no, true); e.target.value = item.name; return; }
    change(ed, () => pm.rename(m, item, to));
  } });
}
const freeName = (m, list) => list.find((n) => ![...m.channels, ...m.math].some((c) => c.name === n));
function without(m, name) { for (const w of m.widgets) { w.of = w.of.filter((n) => n !== name); if (w.trigger === name) w.trigger = ''; } }

function channelsTab(ed, ui, m, found) {
  return [note('Each channel is a pin: on the schematic you wire a signal to it.'), ...m.channels.map((c, k) => h('div', { class: 'bb-card' },
    h('div', { class: 'pn-head' }, colour(ed, c), named(ed, c), words(ed, c, 'unit', { class: 'pn-unit', placeholder: 'unit', title: 'Empty: the unit of the signal', 'aria-label': `unit of ${c.name}` }), h('button', { type: 'button', title: `Remove ${c.name}`, 'aria-label': `Remove ${c.name}`, onclick: () => change(ed, () => { m.channels.splice(k, 1); without(m, c.name); }) }, '✕')),
    row('Label', words(ed, c, 'label', { placeholder: c.name })),
    row('Times, plus', amount(ed, c, 'gain', { must: 1, title: 'What the signal is multiplied by', 'aria-label': `gain of ${c.name}` }), amount(ed, c, 'offset', { must: 0, title: 'What is added then', 'aria-label': `offset of ${c.name}` })),
    h('details', { open: ui.trials.has(k), ontoggle: (e) => { if (e.target.open) ui.trials.add(k); else ui.trials.delete(k); } }, h('summary', {}, 'Made-up signal for this picture'),
      row('Shape', pickOne(Object.entries(pm.WAVES), c.wave || 'sine', (v) => change(ed, () => { c.wave = v; }))), row('From, to', amount(ed, c, 'low', { 'aria-label': 'made-up from' }), amount(ed, c, 'high', { 'aria-label': 'made-up to' })), row('Hz', amount(ed, c, 'hz', { min: 0, placeholder: 'as it fits' }))),
    wrongOf(found, `channel:${k}`))),
  h('div', { class: 'bb-add' }, h('button', { type: 'button', disabled: m.channels.length >= pm.LIMITS.channels, onclick: () => change(ed, () => { m.channels.push(pm.newChannel(m, freeName(m, [...'ABCDEFGHIJKLMNOP'].concat(Array.from({ length: 40 }, (_, i) => `ch${i + 1}`))))); }) }, '＋ Channel')), wrongOf(found, 'channels')];
}
function mathTab(ed, ui, m, found) {
  const first = m.channels[0]?.name || 'A';
  return [note('A calculated channel is a formula over the others. It can be shown like any channel, and used in the next formula.'), ...m.math.map((c, k) => h('div', { class: 'bb-card' },
    h('div', { class: 'pn-head' }, colour(ed, c), named(ed, c), words(ed, c, 'unit', { class: 'pn-unit', placeholder: 'unit', 'aria-label': `unit of ${c.name}` }), h('button', { type: 'button', title: `Remove ${c.name}`, 'aria-label': `Remove ${c.name}`, onclick: () => change(ed, () => { m.math.splice(k, 1); without(m, c.name); }) }, '✕')),
    h('label', { class: 'pn-eq' }, '=', h('input', { value: c.formula, class: 'pn-formula', spellcheck: false, 'aria-label': `formula of ${c.name}`, oninput: (e) => change(ed, () => { c.formula = e.target.value; }, { key: `${c.name}.formula`, quiet: true }), onchange: () => ed.form() })),
    wrongOf(found, `math:${k}`))),
  h('div', { class: 'bb-add' }, h('button', { type: 'button', disabled: m.math.length >= pm.LIMITS.math, onclick: () => change(ed, () => { m.math.push({ name: freeName(m, Array.from({ length: 40 }, (_, i) => `M${i + 1}`)), formula: m.channels.length > 1 ? `${first} - ${m.channels[1].name}` : `abs(${first})`, unit: '', color: pm.freeColor(m) }); }) }, '＋ Calculated channel')),
  h('details', {}, h('summary', {}, 'What a formula can have'), note('+ − * / ^ ( ) < > <= >= and pi. Angles are in radians.'), note('Over the time: ddt(A) change per second, integral(A), lowpass(A, seconds), peak(A) the largest so far.'), note('if(A > 2, 1, 0), min, max, abs, sqrt, exp, log, log10, round, floor, ceil, sign, sin, cos, tan, asin, acos, atan, atan2, deg, rad.'))];
}
function screenTab(ed, ui, m) {
  const size = (key) => h('input', { type: 'number', min: 1, max: pm.LIMITS.cells, step: 1, value: m[key], 'aria-label': key === 'cols' ? 'columns' : 'rows', onchange: (e) => {
    const least = Math.max(1, ...m.widgets.map((w) => (key === 'cols' ? w.x + w.w : w.y + w.h))), n = Math.round(Number(e.target.value) || least);
    if (n < least) toast(`The displays reach to ${least}: move them first`, true);
    e.target.value = Math.max(least, Math.min(pm.LIMITS.cells, n));
    change(ed, () => { m[key] = Number(e.target.value); });
  } });
  return [row('Time shown', pickOne(spans(m.window).map((v) => [v, spanName(v)]), m.window, (v) => change(ed, () => { m.window = v === 'all' ? 'all' : Number(v); }))),
    row('It', pickOne([['roll', 'rolls: now is at the right'], ['sweep', 'sweeps: from left to right']], m.mode, (v) => change(ed, () => { m.mode = v; }))),
    row('Grid', size('cols'), size('rows')), h('div', { class: 'bb-add' }, h('button', { type: 'button', title: 'Take away the empty rows at the foot', onclick: () => change(ed, () => { m.rows = Math.max(1, ...m.widgets.map((w) => w.y + w.h)); }) }, 'Cut off empty rows')),
    note('Time shown can also be changed on the card while the project runs. The card can be drawn to any size there: the panel fills it.')];
}

// -- the picture ------------------------------------------------------------------------------------------------------------------
export function picture(ed) {
  const ui = viewOf(ed), canvas = h('canvas', { class: 'pn-canvas', tabIndex: 0, 'aria-label': 'The front panel. Arrow keys move the selected display, with Shift they size it, Delete removes it.' }), stage = h('div', { class: 'pn-stage' }, canvas);
  const back = h('button', { type: 'button', title: 'Take back (Ctrl+Z)', onclick: () => step(ed, 'undo', 'redo') }, '↶ Undo'), again = h('button', { type: 'button', title: 'Do again (Ctrl+Y)', onclick: () => step(ed, 'redo', 'undo') }, '↷ Redo');
  const hold = h('button', { type: 'button', title: 'The made-up signals', onclick: () => { ui.paused = !ui.paused; bar(); } }), tip = h('span', { class: 'ps-soft' });
  const from = recorded(ed) ? h('label', { class: 'pf-tick', title: 'Off: made-up signals' }, h('input', { type: 'checkbox', checked: ui.real, onchange: (e) => { ui.real = e.target.checked; bar(); paint(); } }), 'Signals of the run') : null;
  let panel = null, mouse = null, drag = null, over = '';
  /** The page is only touched where something changed: this runs with every picture. */
  const put = (el, key, v) => { if (el[key] !== v) el[key] = v; };
  function bar() {
    const real = Boolean(from && ui.real);
    put(back, 'disabled', !ui.undo.length); put(again, 'disabled', !ui.redo.length); put(hold, 'hidden', real);
    put(hold, 'textContent', ui.paused ? '▶ Go on' : '❚❚ Hold');
    put(tip, 'textContent', real ? '' : 'Made-up signals. On the schematic it shows what you wire to it.');
  }
  const size = () => ({ w: canvas.clientWidth, h: canvas.clientHeight });
  function paint() {
    if (!canvas.isConnected || !canvas.clientWidth || !ed.doc) return;
    const m = modelOf(ed), { w, h: tall } = size(), dpr = window.devicePixelRatio || 1, ctx = canvas.getContext('2d');
    if (canvas.width !== Math.round(w * dpr) || canvas.height !== Math.round(tall * dpr)) { canvas.width = Math.round(w * dpr); canvas.height = Math.round(tall * dpr); }
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    const node = from && ui.real ? target(ed) : null;
    if (!panel?.same(m) || panel.real !== Boolean(node)) { panel = new Panel(m); panel.real = Boolean(node); }
    if (node) panel.look(data, data.cursor, Object.fromEntries(node.ports.filter((p) => p.signal).map((p) => [p.name, p.signal])), { unit: (s) => data.units[s] || '', whole: lab.graph?.duration_seconds || 1 });
    else { const run = pm.trial(m, ui.clock); panel.look(run, run.length - 1, Object.fromEntries(m.channels.map((c) => [c.name, c.name]))); }
    panel.paint(ctx, w, tall, { grid: true, mouse: drag ? null : mouse });
    const o = selected(ed);
    for (const widget of m.widgets) if (widget === o || widget.id === over) {
      const b = boxOf(m, widget, w, tall);
      ctx.strokeStyle = widget === o ? '#e3a12f' : '#e3a12f66'; ctx.lineWidth = widget === o ? 2 : 1; ctx.strokeRect(b.x, b.y, b.w, b.h);
      if (widget === o) { ctx.fillStyle = '#e3a12f'; for (const [x, y] of [[b.x + b.w, b.y + b.h], [b.x + b.w, b.y + b.h / 2], [b.x + b.w / 2, b.y + b.h]]) ctx.fillRect(x - 7, y - 7, 7, 7); }
    }
    bar();
  }
  /** What is under the mouse: a display, and which of its edges. */
  function hit(e) {
    const r = canvas.getBoundingClientRect(), { w, h: tall } = size(), p = { x: (e.clientX - r.left) * w / r.width, y: (e.clientY - r.top) * tall / r.height }, m = modelOf(ed);
    const o = m.widgets.find((q) => { const b = boxOf(m, q, w, tall); return p.x >= b.x && p.y >= b.y && p.x <= b.x + b.w && p.y <= b.y + b.h; });
    if (!o) return { p };
    const b = boxOf(m, o, w, tall), wide = b.x + b.w - p.x < GRIP, high = b.y + b.h - p.y < GRIP;
    return { p, o, wide, high };
  }
  canvas.addEventListener('pointerdown', (e) => {
    if (e.button) return;
    const { p, o, wide, high } = hit(e);
    canvas.focus();
    if (!o) return;
    choose(ed, o.id);
    drag = { p, id: o.id, wide, high, box: { x: o.x, y: o.y, w: o.w, h: o.h }, key: `drag ${performance.now()}` };
    canvas.setPointerCapture(e.pointerId);
  });
  canvas.addEventListener('pointermove', (e) => {
    const { p, o, wide, high } = hit(e), m = modelOf(ed), { w, h: tall } = size();
    mouse = p;
    if (!drag) { over = o?.id || ''; canvas.style.cursor = !o ? 'default' : wide && high ? 'nwse-resize' : wide ? 'ew-resize' : high ? 'ns-resize' : 'grab'; return paint(); }
    const dx = Math.round((p.x - drag.p.x) / (w / m.cols)), dy = Math.round((p.y - drag.p.y) / (tall / m.rows)), b = drag.box, it = m.widgets.find((q) => q.id === drag.id);
    if (!it) return;
    const keep = (v, least, most) => Math.max(least, Math.min(most, v));
    const want = drag.wide || drag.high ? { ...b, w: drag.wide ? keep(b.w + dx, 1, m.cols - b.x) : b.w, h: drag.high ? keep(b.h + dy, 1, m.rows - b.y) : b.h } : { ...b, x: keep(b.x + dx, 0, m.cols - b.w), y: keep(b.y + dy, 0, m.rows - b.h) };
    if (want.x === it.x && want.y === it.y && want.w === it.w && want.h === it.h) return;
    if (pm.fits(m, it.id, want)) change(ed, () => Object.assign(it, want), { key: drag.key, quiet: true });
  });
  const end = () => { if (drag) { drag = null; paint(); } };
  canvas.addEventListener('pointerup', end); canvas.addEventListener('pointercancel', end);
  canvas.addEventListener('pointerleave', () => { mouse = null; over = ''; paint(); });
  canvas.addEventListener('keydown', (e) => {
    const o = selected(ed), m = modelOf(ed), by = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[e.key], ctrl = e.ctrlKey || e.metaKey, key = e.key.toLowerCase();
    if (ctrl && key === 'z') step(ed, ...(e.shiftKey ? ['redo', 'undo'] : ['undo', 'redo']));
    else if (ctrl && key === 'y') step(ed, 'redo', 'undo');
    else if (ctrl && key === 'd') twin(ed);
    else if (e.key === 'Delete' || e.key === 'Backspace') drop(ed);
    else if (by && o) { const want = e.shiftKey ? { x: o.x, y: o.y, w: o.w + by[0], h: o.h + by[1] } : { x: o.x + by[0], y: o.y + by[1], w: o.w, h: o.h }; if (pm.fits(m, o.id, want)) change(ed, () => Object.assign(o, want), { key: 'nudge', quiet: true }); }
    else return;
    e.preventDefault(); e.stopPropagation();
  });
  ed.panelPaint = paint;
  ed.put('picture').replaceChildren(h('div', { class: 'bb-tools' }, back, again, hold, from, h('span', { class: 'spacer' }), tip), stage);
  bar();
  clearInterval(ed.panelClock);
  let then = performance.now();
  ed.panelClock = setInterval(() => {
    if (!ed.doc || !canvas.isConnected) return clearInterval(ed.panelClock);
    const now = performance.now(), m = modelOf(ed);
    // short stretches of time go by slowly, so that one can follow them
    if (!ui.paused) ui.clock += Math.min(0.2, (now - then) / 1000) * Math.min(1, (m.window === 'all' ? 2 : Number(m.window)) / 2);
    then = now;
    if (canvas.offsetParent && !(ui.paused && !from)) paint();
  }, 80);
  new ResizeObserver(paint).observe(stage);
}

// -- for the frame of the editors ----------------------------------------------------------------------------------------------------
export const check = (ed) => ({ errors: pm.solve(modelOf(ed)).findings.map((f) => f.text), warnings: [] });
/** The button that makes a ready instrument a panel of one's own. */
export function takeOver(ed, base) {
  if (!editable(base.id)) return null;
  return h('div', { class: 'bb-card' }, h('button', { class: 'primary', type: 'button', onclick: () => {
    const used = (target(ed)?.ports || []).filter((p) => p.signal).map((p) => p.name);
    ed.doc.settings = { ...(ed.doc.settings.card ? { card: ed.doc.settings.card } : {}), model: pm.fromReady(base.id, ed.doc.settings, base.ports, used) }; ed.doc.base = PART;
    ed.changed(); ed.form(); ed.d.picture(ed);
  } }, '✎ Edit its front panel'), note('It becomes a panel of your own: more channels, calculated ones, measurements, dials, bars, lamps and limits.'));
}
/** What is edited goes to a placed instrument: its panel and pins; wires stay on pins that keep their name, or on the only one there is. */
export function applyTo(node, settings, graph) {
  const before = node.ports, now = pm.pins(settings.model), only = before.filter((p) => p.signal).length === 1 && now.length === 1 ? before.find((p) => p.signal) : null;
  node.part = PART; node.icon = lab.partsById[PART]?.icon || 'scope'; node.settings = { ...(node.settings?.card ? { card: node.settings.card } : {}), model: structuredClone(settings.model) };
  node.ports = now.map((p) => { const old = before.find((q) => q.name === p.name) || only; return { ...p, signal: old?.signal || null }; });
  if (only && only.name !== now[0].name) for (const w of graph.wires) if (w.target.node === node.id && w.target.port === only.name) w.target.port = now[0].name;
  const names = new Set(now.map((p) => p.name));
  graph.wires = graph.wires.filter((w) => w.target.node !== node.id || names.has(w.target.port));
}
