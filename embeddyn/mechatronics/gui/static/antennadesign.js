// embeddyn Lab: the antenna designer. A ready shape with its sizes, or wires drawn freely; the server solves it (embeddyn/rf/design/
// ownantenna.py, wires.py) and it shows match, beam and currents. One designer in two places: the page Arrays and radar of the RF / EMC
// workspace (rfarrays.js) and the Antenna builder of Add component (partforms.js), which makes a part of the schematic of it.
import { COLORS, num, plot, smith } from './rfplot.js';
import { api, toast } from './store.js';

const h = (tag, attrs = {}, ...children) => {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) if (v === undefined || v === null || v === false) continue; else if (k.startsWith('on')) e.addEventListener(k.slice(2), v); else if (k === 'class') e.className = v; else if (k in e) e[k] = v; else e.setAttribute(k, v);
  e.append(...children.flat(Infinity).filter((c) => c !== null && c !== undefined && c !== false));
  return e;
};
const HOT = [[24, 15, 61], [84, 15, 109], [149, 27, 105], [207, 60, 77], [243, 112, 40], [251, 170, 32], [250, 238, 120]], RAD = Math.PI / 180;
const hot = (t) => { const x = Math.max(0, Math.min(0.9999, t)) * (HOT.length - 1), i = Math.floor(x); return `rgb(${HOT[i].map((c, k) => Math.round(c + (HOT[i + 1][k] - c) * (x - i))).join(',')})`; };
const tool = (name, args = {}) => api('rfdesign/tool', { tool: name, args });
const short = (v) => String(Number(Number(v).toPrecision(4))), len = (mm) => (mm >= 1000 ? `${short(mm / 1000)} m` : `${short(mm)} mm`);
const field = (label, input, hint) => h('label', { class: 'be-field', title: hint }, h('span', {}, label), input);
const save = (name, text, type = 'text/plain') => { const a = Object.assign(document.createElement('a'), { href: URL.createObjectURL(new Blob([text], { type })), download: name }); a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 2000); };
let known = null;
export const shapes = () => (known ??= tool('antenna_shapes').catch((error) => { known = null; throw error; }));
export const startOf = (shape, frequency) => tool('antenna_start', { shape, frequency });
const VIEWS = { '3-D': [0.6, 0.42], Front: [0, 0], Side: [-Math.PI / 2, 0], Top: [0, Math.PI / 2] }, MOVES = { Front: [0, 2], Side: [1, 2], Top: [0, 1] };

/** A designer for `doc`, which it changes. `on.change()`: a number is another one; `on.rebuild()`: its form must be built anew; `on.done(result)`. */
export class Designer {
  constructor(doc, info, on = {}) {
    Object.assign(this, { doc, info, on, view: '3-D', turn: [...VIEWS['3-D']], zoom: 1, lobe: true, picked: '', result: null, order: 0, timer: 0, goal: 'match', before: null });
    this.canvas = h('canvas', { class: 'an-space', role: 'img' });
    this.state = h('small', { class: 'pf-state' });
    const pick = (name) => h('button', { type: 'button', 'data-view': name, onclick: () => { this.view = name; this.turn = [...VIEWS[name]]; this.zoom = 1; this.bar(); this.draw(); } }, name);
    this.views = Object.keys(VIEWS).map(pick);
    this.figures = Object.fromEntries([['match', 'Match over the frequency'], ['chart', 'Smith chart'], ['cuts', 'Beam, across and upwards'], ['gain', 'Gain over the frequency']].map(([k, title]) => { const canvas = h('canvas'), extra = h('span', { class: 'an-key' }); return [k, { canvas, extra, e: h('section', { class: 'rfd-plot' }, h('header', {}, h('b', {}, title), extra), canvas) }]; }));
    this.cards = h('div', { class: 'rfd-cards' });
    this.box = h('div', { class: 'an-view' }, h('section', { class: 'rfd-plot an-space-box' }, h('header', {}, ...this.views, h('label', {}, h('input', { type: 'checkbox', checked: true, onchange: (e) => { this.lobe = e.target.checked; this.draw(); } }), 'Beam'), this.hint = h('span', {}), this.state), this.canvas), this.cards,
      h('div', { class: 'an-figures' }, ...Object.values(this.figures).map((f) => f.e)));
    this.mouse(); this.bar();
    let last = 0;
    new ResizeObserver(([e]) => { const w = Math.round(e.contentRect.width); if (w && w !== last) { last = w; requestAnimationFrame(() => this.show()); } }).observe(this.box);
  }
  get shape() { return this.info.shapes.find((s) => s.id === this.doc.shape); }
  bar() {
    for (const b of this.views) b.classList.toggle('active', b.dataset.view === this.view);
    this.hint.textContent = this.doc.shape === 'free' ? (this.view === '3-D' ? 'Front, Side and Top: drag the ends of wires there' : 'drag an end; ends that touch move together') : 'drag to turn, wheel to zoom';
  }

  // -- solving
  changed(now = false) { this.on.change?.(); clearTimeout(this.timer); this.timer = setTimeout(() => this.solve(), now ? 0 : 300); }
  async solve() {
    const mine = ++this.order;
    this.state.textContent = 'solving…';
    try {
      const r = await tool('antenna_solve', { doc: this.doc });
      if (mine !== this.order) return;
      this.result = r; this.wrong = ''; this.state.textContent = '';
    } catch (error) { if (mine !== this.order) return; this.wrong = error.message.replace(/^\w+Error: /, ''); this.state.textContent = ''; }
    this.show(); this.on.done?.(this.result, this.wrong);
  }
  async tune(button) {
    const mine = ++this.order, old = structuredClone(this.doc);
    button.disabled = true; this.state.textContent = 'tuning…';
    try {
      const r = await tool('antenna_tune', { doc: this.doc, goal: this.goal, keep: this.doc.hold || [] });
      if (mine !== this.order) return;
      Object.assign(this.doc, r.doc); this.before = { ...r, doc: old };
      this.on.rebuild?.(); this.changed(true);
    } catch (error) { toast(error.message.replace(/^\w+Error: /, ''), true); this.state.textContent = ''; } finally { button.disabled = false; }
  }

  // -- the form
  form() {
    const { doc, info } = this, shape = this.shape, number = (o, key, more = {}) => h('input', { type: 'number', step: 'any', min: 0, value: o[key] ?? '', oninput: (e) => { o[key] = e.target.value === '' ? '' : Number(e.target.value); this.changed(); }, ...more });
    const metal = h('select', { onchange: (e) => { doc.metal = e.target.value; this.changed(true); } }, info.metals.map((m) => h('option', { value: m, selected: m === (doc.metal || 'copper') }, m === 'ideal' ? 'without losses' : m)));
    const out = [h('p', { class: 'ps-soft' }, shape.text), field('Frequency (MHz)', number(doc, 'frequency')), field('Line (Ω)', number(doc, 'z0'), 'What it is connected to: a cable has 50 or 75 Ω, a ribbon line 300'), doc.shape === 'horn' ? null : field('Metal', metal)];
    if (doc.shape === 'free') out.push(...this.wires(number));
    else {
      const hold = new Set(doc.hold || []);
      out.push(h('h3', { 'data-seg': 'looks', 'data-seg-own': '1' }, 'Sizes'), ...shape.sizes.map((s) => h('div', { class: 'an-size' }, field(`${s.label}${s.unit ? ` (${s.unit})` : ''}`, number(doc.sizes, s.key, { 'aria-label': s.label })),
        s.tuned ? h('label', { class: 'pf-tick', title: 'Held: tuning leaves it as it is' }, h('input', { type: 'checkbox', checked: hold.has(s.key), 'aria-label': `Hold ${s.label}`, onchange: (e) => { if (e.target.checked) hold.add(s.key); else hold.delete(s.key); doc.hold = [...hold]; this.on.change?.(); } }), 'hold') : h('span', {}))),
      h('div', { class: 'be-row' }, h('button', { type: 'button', title: 'Usual sizes of this shape at the frequency above', onclick: async () => { try { const r = await startOf(doc.shape, Number(doc.frequency)); doc.sizes = r.sizes; this.on.rebuild?.(); this.changed(true); } catch (error) { toast(error.message, true); } } }, 'Sizes for this frequency'),
        shape.solved ? h('button', { type: 'button', title: 'From now on every wire can be moved by hand; the sizes above are gone', onclick: async () => { try { const r = await tool('antenna_wires', { doc }); delete doc.sizes; delete doc.hold; Object.assign(doc, r); this.view = 'Top'; this.turn = [...VIEWS.Top]; this.bar(); this.on.rebuild?.(); this.changed(true); } catch (error) { toast(error.message.replace(/^\w+Error: /, ''), true); } } }, 'Change it wire by wire') : null));
    }
    const goals = [['match', 'match'], ['gain', 'gain, with a good match'], ['front', 'gain, and quiet behind']].filter(([k]) => doc.shape !== 'horn' || k !== 'match');
    if (!goals.some(([k]) => k === this.goal)) this.goal = goals[0][0];
    const swr = (s) => `SWR ${num(s.swr, 2)}${s.gain === undefined ? '' : `, ${num(s.gain, 1)} dBi`}${s.front_to_back === undefined ? '' : `, ${num(s.front_to_back, 0)} dB front to back`}`;
    out.push(h('h3', { 'data-seg': 'behaves', 'data-seg-own': '1' }, 'Tune the sizes'), field('For', h('select', { onchange: (e) => { this.goal = e.target.value; } }, goals.map(([k, t]) => h('option', { value: k, selected: k === this.goal }, t)))),
      h('div', { class: 'be-row' }, h('button', { type: 'button', class: 'primary', title: 'Tries sizes until it gets no better; held ones stay', onclick: (e) => this.tune(e.currentTarget) }, 'Tune'),
        this.before ? h('button', { type: 'button', title: 'The sizes from before tuning', onclick: () => { const old = this.before.doc; this.before = null; for (const k of Object.keys(this.doc)) delete this.doc[k]; Object.assign(this.doc, old); this.on.rebuild?.(); this.changed(true); } }, 'Undo tuning') : null),
      this.before ? h('p', { class: 'ps-soft an-tuned' }, `Before: ${swr(this.before.before)}`, h('br'), `After: ${swr(this.before.after)} (${this.before.tried} tried)`) : null);
    return out;
  }
  wires(number) {
    const { doc } = this, again = () => { this.on.rebuild?.(); this.changed(true); };
    const spot = (w, end) => h('span', { class: 'an-point' }, [0, 1, 2].map((k) => number(w[end], k, { min: undefined, 'aria-label': `${w.name}: ${end === 'a' ? 'from' : 'to'} ${['right', 'ahead', 'up'][k]}, mm`, title: ['to the right', 'ahead', 'up'][k] })));
    const names = doc.wires.map((w) => w.name);
    return [h('label', { class: 'pf-tick' }, h('input', { type: 'checkbox', checked: Boolean(doc.ground), onchange: (e) => { doc.ground = e.target.checked; this.changed(true); } }), 'Over a large metal ground at height 0'),
      field('Fed wire', h('select', { onchange: (e) => { doc.feed.wire = e.target.value; this.changed(true); } }, names.map((n) => h('option', { value: n, selected: n === doc.feed.wire }, n)))),
      field('Fed at (0 … 1)', number(doc.feed, 'at', { max: 1 }), 'Where along the wire: 0 its first end, 0.5 the middle'),
      h('h3', { 'data-seg': 'looks', 'data-seg-own': '1' }, `${doc.wires.length} wires`), h('p', { class: 'ps-soft' }, 'Each end in mm: right, ahead, up. Ends at the same place are joined.'),
      h('div', { class: 'an-wires' }, doc.wires.map((w) => h('div', { class: `pf-item${w.name === this.picked ? ' an-picked' : ''}`, 'data-wire': w.name, onfocusin: () => this.pick(w.name) },
        h('div', { class: 'pf-rowhead' }, h('input', { value: w.name, 'aria-label': 'Name of the wire', onchange: (e) => { const name = e.target.value.trim(); if (!name || names.includes(name)) { e.target.value = w.name; return; } if (doc.feed.wire === w.name) doc.feed.wire = name; w.name = name; this.picked = name; again(); } }),
          h('button', { type: 'button', title: 'Remove it', 'aria-label': `Remove ${w.name}`, onclick: () => { doc.wires.splice(doc.wires.indexOf(w), 1); if (doc.feed.wire === w.name) doc.feed.wire = doc.wires[0]?.name || ''; again(); } }, '✕')),
        field('From', spot(w, 'a')), field('To', spot(w, 'b')), field('Thick (mm)', number(w, 'd'))))),
      h('button', { type: 'button', onclick: () => { const last = doc.wires.at(-1), k = 0.2 * (this.result?.wavelength || 300); let n = names.length + 1; while (names.includes(`wire ${n}`)) n++; const [a, b] = last ? [last.a, last.b] : [[-k, 0, 0], [k, 0, 0]], y = last ? Number(short(k)) : 0;
        doc.wires.push({ name: `wire ${n}`, a: [a[0], a[1] + y, a[2]], b: [b[0], b[1] + y, b[2]], d: last?.d || 2 }); doc.feed.wire ||= `wire ${n}`; this.picked = `wire ${n}`; again(); } }, '＋ Wire')];
  }
  pick(name) { if (this.picked === name) return; this.picked = name; for (const row of document.querySelectorAll('.an-wires [data-wire]')) row.classList.toggle('an-picked', row.dataset.wire === name); this.draw(); }

  // -- what it shows
  show() {
    this.draw();
    const r = this.result, card = (title, list) => h('div', { class: 'ct-card' }, h('h4', {}, title), h('table', {}, list.filter(Boolean).map(([a, b]) => h('tr', {}, h('td', {}, a), h('td', {}, b)))));
    if (this.wrong) { this.cards.replaceChildren(h('p', { class: 'be-finding error' }, this.wrong)); this.box.classList.toggle('pf-old', Boolean(r)); return; }
    this.box.classList.remove('pf-old');
    if (!r) return;
    const mhz = (v) => `${short(v)} MHz`, deg = (v) => (v == null ? 'all around' : `${num(v, 0)}°`), [az, el] = r.at;
    this.cards.replaceChildren(...r.notes.map((t) => h('p', { class: 'be-finding warning an-note' }, t)),
      card(`At ${mhz(r.frequency)}`, [r.z && ['Impedance', `${num(r.z[0], 1)} ${r.z[1] < 0 ? '−' : '+'} j${num(Math.abs(r.z[1]), 1)} Ω`], r.z && ['SWR', `${num(r.swr, 2)} on ${short(r.z0)} Ω`], r.z && ['Comes back', `${num(100 * r.back, 1)} %`], r.band && ['SWR below 2', `${r.band.open ? 'at least ' : ''}${mhz(r.band.low)} to ${mhz(r.band.high)}, ${num(100 * r.band.part, 1)} %`], r.resonances.length && ['Resonant at', r.resonances.slice(0, 3).map(mhz).join(', ')], ['Efficiency', `${num(100 * r.efficiency, 1)} %`]]),
      card('Beam', [['Gain', `${num(r.gain, 2)} dBi`], r.z && ['With the mismatch', `${num(r.realised, 2)} dBi`], ['Strongest', Math.abs(el) > 85 ? (el > 0 ? 'upwards' : 'downwards') : `${num(az, 0)}° across, ${num(el, 0)}° up`], ['Wide', deg(r.width)], ['High', deg(r.height)], r.front_to_back !== null && ['Front to back', `${num(r.front_to_back, 1)} dB`], ['Waves', r.polar.name]]),
      card('Building it', [['Size', r.size.map(len).join(' × ')], ['Wavelength', len(r.wavelength)], r.wire_length && ['Wire', len(r.wire_length)], r.pieces && ['Solved as', `${r.pieces} pieces`], r.check && ['Power radiated / sent', num(r.check, 3)], ['As an array element', `cos^q, q = ${num(r.element, 1)}`]]),
      h('div', { class: 'be-row an-files' }, r.z && h('button', { type: 'button', title: 'The match over the frequency, for the RF design page and other programs', onclick: () => this.file('s1p') }, 'Touchstone .s1p'), r.wires && h('button', { type: 'button', title: 'The wires for NEC2 and programs that read its cards', onclick: () => this.file('nec') }, 'NEC file'), r.wires && h('button', { type: 'button', title: 'A cutting list: every wire with its length', onclick: () => this.cutting() }, 'Cutting list')));
    const { match, chart, cuts, gain } = this.figures, s = r.sweep, dot = (c, t) => h('span', {}, h('i', { style: `background:${c}` }), t);
    match.e.hidden = chart.e.hidden = !s.swr;
    if (s.swr) {
      match.extra.replaceChildren(dot(COLORS[0], 'SWR'), dot(COLORS[1], 'returned, dB'));
      plot(match.canvas, { xunit: 'MHz', ylabel: 'SWR', y2label: 'dB', ylo: 1, yhi: 6, marker: r.frequency, series: [{ x: s.f, y: s.swr, color: COLORS[0], name: 'SWR' }, { x: s.f, y: s.s11, color: COLORS[1], name: 'S11 dB', right: true }], limits: [{ from: s.f[0], to: s.f.at(-1), value: 2, op: '<', met: r.swr <= 2 }] });
      const g = s.r.map((a, i) => { const b = s.x[i], d = (a + r.z0) ** 2 + b * b; return [(a * a + b * b - r.z0 ** 2) / d, 2 * b * r.z0 / d]; }), here = s.f.reduce((p, f, i) => (Math.abs(f - r.frequency) < Math.abs(s.f[p] - r.frequency) ? i : p), 0);
      smith(chart.canvas, { z0: r.z0, curves: [{ re: g.map((q) => q[0]), im: g.map((q) => q[1]), color: COLORS[0], name: 'S11', f: s.f.map((f) => f * 1e6) }], points: [{ g: g[here], color: COLORS[3], name: short(r.frequency) }] });
    }
    gain.extra.replaceChildren(dot(COLORS[2], 'gain'));
    plot(gain.canvas, { xunit: 'MHz', ylabel: 'dBi', marker: r.frequency, series: [{ x: s.gain_f, y: s.gain, color: COLORS[2], name: 'gain' }] });
    cuts.extra.replaceChildren(dot(COLORS[0], `across, ${num(r.cuts.across_at, 0)}° up`), dot(COLORS[1], `upwards, ${num(r.cuts.up_at, 0)}° across`));
    polar(cuts.canvas, r.cuts);
  }
  async file(kind) { try { save(`${(this.doc.name || this.shape.name).replace(/\W+/g, '_').toLowerCase()}.${kind}`, (await tool('antenna_files', { doc: this.doc, kind })).text); } catch (error) { toast(error.message.replace(/^\w+Error: /, ''), true); } }
  cutting() {
    const sums = new Map();
    for (const w of this.result.wires) { const row = sums.get(w.wire) || { d: w.d, long: 0, a: w.a }; row.long += Math.hypot(...w.a.map((v, k) => v - w.b[k])); row.b = w.b; sums.set(w.wire, row); }
    save('cutting_list.csv', ['wire,length mm,thickness mm,from x,from y,from z,to x,to y,to z', ...[...sums].map(([n, w]) => [n + 1, w.long.toFixed(2), w.d.toFixed(2), ...w.a, ...w.b].join(','))].join('\n') + '\n', 'text/csv');
  }

  // -- the drawing
  /** Millimetres to the canvas, and back for a flat view. */
  frame() {
    const c = this.canvas.getBoundingClientRect(), r = this.result, d = devicePixelRatio || 1;
    if (c.width < 40 || !r) return null;
    const lines = this.lines(), points = lines.flatMap((l) => [l.a, l.b]), low = [0, 1, 2].map((k) => Math.min(...points.map((p) => p[k]))), high = [0, 1, 2].map((k) => Math.max(...points.map((p) => p[k])));
    if (!this.fit || !this.held) this.fit = { mid: low.map((v, k) => (v + high[k]) / 2), size: Math.max(...low.map((v, k) => high[k] - v), 1) };
    const { mid, size } = this.fit, [yaw, pitch] = this.turn, reach = this.lobe ? size * 0.85 : size * 0.6, scale = Math.min(c.width, c.height) / 2 / reach * 0.9 * this.zoom, sy = Math.sin(yaw), cy = Math.cos(yaw), sp = Math.sin(pitch), cp = Math.cos(pitch);
    const to = (p) => { const [x, y, z] = p.map((v, k) => v - mid[k]), across = x * cy - y * sy, deep = x * sy + y * cy; return [c.width / 2 + across * scale, c.height / 2 - (z * cp + deep * sp) * scale, deep * cp - z * sp]; };
    return { c, d, to, mid, size, scale, lines };
  }
  lines() {
    const r = this.result;
    if (this.doc.shape === 'free' && this.held) return this.doc.wires.map((w, k) => ({ a: w.a.map(Number), b: w.b.map(Number), i: 0.3, wire: k }));      // as it is being dragged
    if (r.wires) return r.wires;
    const box = (x, y, z0, z1) => [[[-x, y, z0], [x, y, z0]], [[x, y, z0], [x, y, z1]], [[x, y, z1], [-x, y, z1]], [[-x, y, z1], [-x, y, z0]]], s = this.result.shape === this.doc.shape ? this.doc.sizes : null, flat = (list, i) => list.map(([a, b]) => ({ a, b, i, wire: 0 }));
    if (!s) return [{ a: [0, 0, 0], b: [1, 0, 0], i: 0, wire: 0 }];
    if (r.shape === 'patch') return [...flat(box(s.width / 2, 0, -s.length / 2, s.length / 2), 0.9), ...flat(box(s.width * 0.85, -s.height, -s.length * 0.85, s.length * 0.85), 0.15)];
    const mouth = box(s.wide / 2, s.length, -s.high / 2, s.high / 2), throat = box(s.a / 2, 0, -s.b / 2, s.b / 2), back = box(s.a / 2, -s.a, -s.b / 2, s.b / 2), join = (p, q) => p.map(([a], k) => [a, q[k][0]]);
    return [...flat(mouth, 0.9), ...flat(throat, 0.5), ...flat(back, 0.3), ...flat(join(mouth, throat), 0.7), ...flat(join(throat, back), 0.3)];
  }
  draw() {
    const f = this.frame(), g = this.canvas.getContext('2d');
    if (!f) return;
    const { c, d, to, mid, size, scale, lines } = f, r = this.result, items = [];
    this.canvas.width = Math.round(c.width * d); this.canvas.height = Math.round(c.height * d); g.scale(d, d);
    const css = getComputedStyle(document.documentElement), muted = css.getPropertyValue('--muted'), start = r.ground ? [0, 0, 0] : r.wires ? mid : [0, r.shape === 'horn' ? Number(this.doc.sizes?.length) || 0 : 0, 0];
    if (r.ground) {                                      // the ground as a disc: behind a helix, below the others
      const R = size * 0.55, up = this.info.shapes.find((s) => s.id === r.shape) && r.shape === 'helix', ring = Array.from({ length: 60 }, (_, k) => { const a = k * 6 * RAD, p = [R * Math.cos(a), R * Math.sin(a)]; return to(up ? [p[0], 0, p[1]] : [p[0], p[1], 0]); });
      g.beginPath(); ring.forEach(([x, y], k) => (k ? g.lineTo(x, y) : g.moveTo(x, y))); g.closePath(); g.fillStyle = 'rgba(140,155,170,.16)'; g.fill(); g.strokeStyle = 'rgba(140,155,170,.5)'; g.lineWidth = 1; g.stroke();
    }
    if (this.lobe && !this.held) {
      const step = r.grid.step, skip = Math.max(1, Math.round((this.moving ? 10 : 6) / step)), across = 360 / step, tall = 180 / step, R = size * 0.72, far = (j, i) => Math.max(0, (r.grid.db[j * across + (i % across)] + 30) / 30);
      const at = (j, i) => { const v = far(j, i) * R, a = (i * step - 180) * RAD, e = (j * step - 90) * RAD; return to([start[0] + v * Math.sin(a) * Math.cos(e), start[1] + v * Math.cos(a) * Math.cos(e), start[2] + v * Math.sin(e)]); };
      for (let j = 0; j < tall; j += skip) for (let i = 0; i < across; i += skip) {
        const k = Math.min(tall, j + skip), q = [[j, i], [j, i + skip], [k, i + skip], [k, i]], most = Math.max(...q.map(([a, b]) => far(a, b)));
        if (most < 0.02) continue;
        const p = q.map(([a, b]) => at(a, b)); items.push({ deep: (p[0][2] + p[1][2] + p[2][2] + p[3][2]) / 4, p, color: hot(most) });
      }
    }
    for (const l of lines) { const p = to(l.a), q = to(l.b); items.push({ deep: (p[2] + q[2]) / 2, line: [p, q], color: hot(0.25 + 0.75 * l.i), wire: l.wire }); }
    items.sort((a, b) => b.deep - a.deep);
    g.lineCap = 'round';
    for (const o of items) if (o.p) { g.beginPath(); o.p.forEach(([x, y], k) => (k ? g.lineTo(x, y) : g.moveTo(x, y))); g.closePath(); g.globalAlpha = 0.34; g.fillStyle = o.color; g.fill(); g.globalAlpha = 0.5; g.strokeStyle = o.color; g.lineWidth = 0.4; g.stroke(); g.globalAlpha = 1; }
    const chosen = this.doc.shape === 'free' ? this.doc.wires.findIndex((w) => w.name === this.picked) : -1;
    for (const o of items) if (o.line) { const [p, q] = o.line; for (const [w, color] of [[o.wire === chosen ? 8 : 5, o.wire === chosen ? '#3fa7d6' : 'rgba(10,14,18,.8)'], [3, o.color]]) { g.strokeStyle = color; g.lineWidth = w; g.beginPath(); g.moveTo(p[0], p[1]); g.lineTo(q[0], q[1]); g.stroke(); } }
    if (!this.held) for (const p of r.feeds || []) { const [x, y] = to(p); g.fillStyle = '#fff'; g.strokeStyle = '#d65cc0'; g.lineWidth = 2.5; g.beginPath(); g.arc(x, y, 5, 0, 7); g.fill(); g.stroke(); }
    if (this.doc.shape === 'free' && MOVES[this.view]) for (const w of this.doc.wires) for (const e of [w.a, w.b]) { const [x, y] = to(e.map(Number)); g.fillStyle = css.getPropertyValue('--panel'); g.strokeStyle = '#3fa7d6'; g.lineWidth = 2; g.beginPath(); g.rect(x - 4, y - 4, 8, 8); g.fill(); g.stroke(); }
    // which way is ahead, and how large it is
    const o = [46, c.height - 40], [yaw, pitch] = this.turn, arrow = (v, name) => { const [x, y, z] = v, a = x * Math.cos(yaw) - y * Math.sin(yaw), b = x * Math.sin(yaw) + y * Math.cos(yaw), p = [a * 26, -(z * Math.cos(pitch) + b * Math.sin(pitch)) * 26]; if (Math.hypot(...p) < 6) return; g.beginPath(); g.moveTo(...o); g.lineTo(o[0] + p[0], o[1] + p[1]); g.stroke(); g.fillText(name, o[0] + p[0] * 1.35, o[1] + p[1] * 1.35 + 3); };
    g.strokeStyle = muted; g.fillStyle = muted; g.lineWidth = 1.4; g.font = '11px system-ui'; g.textAlign = 'center'; arrow([1, 0, 0], 'right'); arrow([0, 1, 0], 'ahead'); arrow([0, 0, 1], 'up');
    const raw = 90 / scale, p10 = 10 ** Math.floor(Math.log10(raw)), bar = [5, 2, 1].map((m) => m * p10).find((v) => v <= raw) || p10, x1 = c.width - 14, y1 = c.height - 14;
    g.beginPath(); g.moveTo(x1 - bar * scale, y1 - 4); g.lineTo(x1 - bar * scale, y1); g.lineTo(x1, y1); g.lineTo(x1, y1 - 4); g.stroke(); g.textAlign = 'right'; g.fillText(len(bar), x1, y1 - 8);
    this.canvas.setAttribute('aria-label', `${this.shape.name}, ${num(r.gain, 1)} dBi`);
  }
  mouse() {
    const { canvas } = this;
    let from = null;
    canvas.addEventListener('pointerdown', (e) => {
      const f = this.frame(); if (!f || e.button) return;
      const at = [e.clientX - f.c.left, e.clientY - f.c.top], free = this.doc.shape === 'free';
      from = { x: e.clientX, y: e.clientY, turn: [...this.turn], ends: null, moved: false };
      if (free && MOVES[this.view]) {
        let best = 11;
        for (const w of this.doc.wires) for (const end of ['a', 'b']) { const [x, y] = f.to(w[end].map(Number)), gap = Math.hypot(x - at[0], y - at[1]); if (gap < best) { best = gap; from.grab = w[end].map(Number); from.name = w.name; } }
        if (from.grab) { const near = 1e-3 * f.size; from.ends = this.doc.wires.flatMap((w) => ['a', 'b'].filter((end) => Math.hypot(...w[end].map((v, k) => v - from.grab[k])) < near).map((end) => w[end])); this.held = true; this.pick(from.name); }
      }
      if (free && !from.ends) { let best = 9, name = ''; this.doc.wires.forEach((w) => { const p = f.to(w.a.map(Number)), q = f.to(w.b.map(Number)), l = (q[0] - p[0]) ** 2 + (q[1] - p[1]) ** 2 || 1, t = Math.max(0, Math.min(1, ((at[0] - p[0]) * (q[0] - p[0]) + (at[1] - p[1]) * (q[1] - p[1])) / l)), gap = Math.hypot(p[0] + t * (q[0] - p[0]) - at[0], p[1] + t * (q[1] - p[1]) - at[1]); if (gap < best) { best = gap; name = w.name; } }); if (name) { this.pick(name); document.querySelector('.an-wires .an-picked')?.scrollIntoView({ block: 'nearest' }); } }
      from.scale = f.scale; canvas.setPointerCapture(e.pointerId);
    });
    canvas.addEventListener('pointermove', (e) => {
      if (!from) return;
      const dx = e.clientX - from.x, dy = e.clientY - from.y;
      if (Math.hypot(dx, dy) > 2) from.moved = true;
      if (from.ends) {
        const [p, q] = MOVES[this.view], raw = this.result.wavelength / 200, p10 = 10 ** Math.floor(Math.log10(raw)), grid = [5, 2, 1].map((m) => m * p10).find((v) => v <= raw) || p10, snap = (v) => Number((Math.round(v / grid) * grid).toPrecision(8));
        for (const end of from.ends) { end[p] = snap(from.grab[p] + dx / from.scale); end[q] = snap(from.grab[q] - dy / from.scale); if (this.doc.ground && q === 2) end[2] = Math.max(0, end[2]); }
      } else if (from.moved) { this.moving = true; if (this.view !== '3-D') { this.view = '3-D'; this.bar(); } this.turn = [from.turn[0] - dx * 0.01, Math.max(-Math.PI / 2, Math.min(Math.PI / 2, from.turn[1] + dy * 0.01))]; }
      this.draw();
    });
    const drop = () => { if (!from) return; const { ends, moved } = from; from = null; this.moving = false; if (ends) { this.held = false; this.fit = null; if (moved) { this.on.rebuild?.(); this.changed(true); } } this.draw(); };
    canvas.addEventListener('pointerup', drop); canvas.addEventListener('pointercancel', drop);
    canvas.addEventListener('wheel', (e) => { e.preventDefault(); this.zoom = Math.max(0.3, Math.min(12, this.zoom * Math.exp(-e.deltaY * 0.0012))); this.draw(); }, { passive: false });
  }
}

/** Both cuts round about: ahead is up in the one across, and to the right in the one upwards. */
function polar(canvas, cuts) {
  const c = canvas.getBoundingClientRect(), d = devicePixelRatio || 1; if (c.width < 40) return;
  canvas.width = Math.round(c.width * d); canvas.height = Math.round(c.height * d);
  const g = canvas.getContext('2d'), css = getComputedStyle(document.documentElement), pair = c.width > 1.45 * c.height, R = Math.min(c.height / 2 - 16, c.width / (pair ? 4 : 2) - 14), top = Math.max(...cuts.across, ...cuts.up), low = -30;
  const places = pair ? [[c.width / 4, c.height / 2], [c.width * 3 / 4, c.height / 2]] : [[c.width / 2, c.height / 2], [c.width / 2, c.height / 2]];
  g.scale(d, d); g.font = '10px system-ui'; g.lineWidth = 1;
  [[cuts.across, COLORS[0], (a) => [Math.sin(a * RAD), -Math.cos(a * RAD)]], [cuts.up, COLORS[1], (a) => [Math.cos(a * RAD), -Math.sin(a * RAD)]]].forEach(([db, color, way], k) => {
    const [x, y] = places[k];
    if (!k || pair) {
      g.strokeStyle = css.getPropertyValue('--line'); g.fillStyle = css.getPropertyValue('--muted'); g.textAlign = 'left';
      for (const q of [-20, -10, 0]) { g.beginPath(); g.arc(x, y, R * (q - low) / -low, 0, 7); g.stroke(); g.fillText(String(Math.round(top + q)), x + 3, y - R * (q - low) / -low + 10); }
      g.beginPath(); g.moveTo(x - R, y); g.lineTo(x + R, y); g.moveTo(x, y - R); g.lineTo(x, y + R); g.stroke();
      if (pair) { g.textAlign = 'center'; g.fillText('ahead', x + way(0)[0] * (R - 16), y + way(0)[1] * (R + 9) + (k ? -5 : 0)); }
    }
    g.strokeStyle = color; g.lineWidth = 1.8; g.beginPath();
    db.forEach((v, i) => { const r = R * Math.max(0, (v - top - low) / -low), [a, b] = way(cuts.angle[i]); if (i) g.lineTo(x + a * r, y + b * r); else g.moveTo(x + a * r, y + b * r); });
    g.closePath(); g.stroke(); g.lineWidth = 1;
  });
  canvas.setAttribute('role', 'img'); canvas.setAttribute('aria-label', `Beam: ${num(top, 1)} dBi at its strongest`);
}

/** For the shared editor of partforms.js: what is special about an antenna. */
export const antennaKind = {
  title: 'Antenna', good: 'Nothing missing. It can go on the schematic.',
  intro: 'Choose what comes closest. Its sizes are for 433 MHz at first (patch 2450, horn 10 000): write your frequency and press "Sizes for this frequency".',
  close: (ed) => { ed.designer = null; },
  form: (ed) => (ed.designer ? ed.designer.form() : [h('p', { class: 'ps-soft' }, 'Reading the shapes…')]),
  picture: (ed) => {
    const { doc } = ed, host = ed.put('picture');
    shapes().then((info) => {
      if (ed.doc !== doc) return;
      const design = ed.designer = new Designer(doc.antenna, info, { change: () => ed.changed(), rebuild: () => { ed.form(); ed.changed(); } });
      host.replaceChildren(design.box); ed.form(); design.solve();
    }).catch((error) => toast(error.message, true));
  },
};
