// The front panel of an instrument of one's own (panelmodel.js), drawn: the same picture on the card of a placed one while the
// project runs (instruments.js) and in its editor (panelbuilder.js).
import { formatValue } from './store.js';
import { COLORS, indexAt, measure, series, solve, spectrum, stretch, triggered } from './panelmodel.js';

const MONO = 'ui-monospace, monospace', SANS = 'system-ui, sans-serif', INK = '#e8edf3', SOFT = '#93a1ad', LINE = '#26323b', SCREEN = '#0d1410', RED = '#ff5c5c';
const has = (v) => v !== '' && v !== null && v !== undefined && Number.isFinite(Number(v));
const clamp = (v, a, b) => Math.max(a, Math.min(b, v));

/** What a panel shows now. `run`: { time, length, column(signal) } with the row `cursor` as the present; `signals`: {channel: signal};
 *  `rest(signal)`: a value while there is no run; `unit(signal)`: for channels that name none; `whole`: how long the run will be. */
export class Panel {
  constructor(model) { this.model = model; this.found = solve(model); this.series = series(model, this.found); this.text = shape(model); }
  /** Is the model still the one this was made for? Displays may have changed; channels and formulas may not. */
  same(model) { return this.model === model && this.text === shape(model); }
  look(run, cursor, signals, { rest = () => null, unit = () => '', whole = 1 } = {}) {
    const { model } = this, calm = cursor < 0 || !run.length;
    this.series.update(run, signals);
    const still = calm ? this.series.atRest(signals, rest) : null, byName = new Map([...model.channels, ...model.math].map((c) => [c.name, c]));
    this.now = {
      time: run.time, cursor, calm, ...stretch(model, run.time, calm ? -1 : cursor, whole),
      column: (n) => (calm ? null : this.series.column(n)),
      value: (n) => (calm ? still[n] ?? null : this.series.column(n)?.[cursor] ?? null),
      unit: (n) => byName.get(n)?.unit || (signals[n] ? unit(signals[n]) : ''),
      label: (n) => byName.get(n)?.label || n, wired: (n) => !model.channels.some((c) => c.name === n) || Boolean(signals[n]),
      color: (n) => byName.get(n)?.color || COLORS[0],
    };
    this.now.measure = (n, what) => (!what || what === 'value' ? this.now.value(n) : calm ? null : measure(this.now.column(n), run.time, this.now.i0, this.now.i1, what));
    return this.now;
  }
  /** `mouse`: {x, y} in pixels, for the reading under it. */
  paint(ctx, w, h, { mouse = null, grid = false } = {}) {
    const { model, now } = this;
    ctx.fillStyle = '#15181d'; ctx.fillRect(0, 0, w, h);
    if (grid) {
      ctx.strokeStyle = '#232a31'; ctx.lineWidth = 1; ctx.beginPath();
      for (let x = 0; x <= model.cols; x++) { const at = Math.round(x * w / model.cols) + 0.5; ctx.moveTo(at, 0); ctx.lineTo(at, h); }
      for (let y = 0; y <= model.rows; y++) { const at = Math.round(y * h / model.rows) + 0.5; ctx.moveTo(0, at); ctx.lineTo(w, at); }
      ctx.stroke();
    }
    for (const widget of model.widgets) {
      const box = boxOf(model, widget, w, h), draw = DRAW[widget.type];
      if (!draw || box.w < 8 || box.h < 8) continue;
      ctx.save();
      ctx.beginPath(); ctx.rect(box.x, box.y, box.w, box.h); ctx.clip(); ctx.translate(box.x, box.y);
      const inside = mouse && mouse.x >= box.x && mouse.x < box.x + box.w && mouse.y >= box.y && mouse.y < box.y + box.h ? { x: mouse.x - box.x, y: mouse.y - box.y } : null;
      if (widget.type !== 'text') { ctx.fillStyle = '#101418'; ctx.fillRect(0, 0, box.w, box.h); }
      try { draw(ctx, box.w, box.h, widget, now, inside); } catch (error) { console.error(error); }
      ctx.restore();
    }
  }
}
const shape = (m) => JSON.stringify([m.channels.map((c) => [c.name, c.gain, c.offset]), m.math.map((c) => [c.name, c.formula])]);
export const boxOf = (model, o, w, h) => { const gap = 2, cw = w / model.cols, ch = h / model.rows; return { x: o.x * cw + gap, y: o.y * ch + gap, w: o.w * cw - 2 * gap, h: o.h * ch - 2 * gap }; };

// -- small things ------------------------------------------------------------------------------------------------------------
function write(ctx, text, x, y, { size = 11, color = SOFT, align = 'left', mono = false, bold = false, width = 0, back = '' } = {}) {
  ctx.fillStyle = color; ctx.textAlign = align;
  const font = (s) => `${bold ? '600 ' : ''}${s}px ${mono ? MONO : SANS}`;
  ctx.font = font(size);
  if (width > 0) { const real = ctx.measureText(text).width; if (real > width) { ctx.font = font(Math.max(7, size * width / real)); if (size * width / real < 7) while (text.length > 2 && ctx.measureText(`${text}…`).width > width) text = text.slice(0, -1); if (ctx.measureText(text).width > width + 1) text += '…'; } }
  if (back) { const wide = ctx.measureText(text).width; ctx.fillStyle = back; ctx.fillRect((align === 'right' ? x - wide : align === 'center' ? x - wide / 2 : x) - 2, y - size, wide + 4, size + 3); ctx.fillStyle = color; }
  ctx.fillText(text, x, y); ctx.textAlign = 'left';
}
const hint = (ctx, w, h, text) => write(ctx, text, w / 2, h / 2 + 4, { align: 'center', width: w - 8 });
const titleOf = (o, now) => o.title || (o.of || []).map(now.label).join(', ');
/** Outside its limits? */
const beyond = (o, v) => v !== null && ((has(o.min) && v < Number(o.min)) || (has(o.max) && v > Number(o.max)));
const digits = (o, v, unit) => (v === null ? '—' : has(o.digits) ? `${v.toFixed(clamp(Math.round(o.digits), 0, 9))}${unit ? ` ${unit}` : ''}` : formatValue(v, unit));
const unitOf = (o, now, name) => ({ freq: 'Hz', duty: '%', slope: now.unit(name) ? `${now.unit(name)}/s` : '1/s' }[o.show] || now.unit(name));
function range(col, i0, i1, low, high) {
  let lo = Infinity, hi = -Infinity;
  for (let i = i0; i < i1; i++) { const v = col[i]; if (v === null || v === undefined) continue; if (v < lo) lo = v; if (v > hi) hi = v; }
  if (!Number.isFinite(lo)) [lo, hi] = [-1, 1];
  const pad = hi - lo < 1e-12 ? Math.abs(hi) * 0.1 || 1 : (hi - lo) * 0.08;
  return [has(low) ? Number(low) : lo - pad, has(high) ? Number(high) : hi + pad];
}
function screen(ctx, x, y, w, h) {
  ctx.fillStyle = SCREEN; ctx.fillRect(x, y, w, h);
  ctx.strokeStyle = '#1f3a2a'; ctx.lineWidth = 1; ctx.beginPath();
  for (let k = 1; k < 10; k++) { const at = Math.round(x + w * k / 10) + 0.5; ctx.moveTo(at, y); ctx.lineTo(at, y + h); }
  const lines = clamp(Math.round(h / 24), 2, 8);
  for (let k = 1; k < lines; k++) { const at = Math.round(y + h * k / lines) + 0.5; ctx.moveTo(x, at); ctx.lineTo(x + w, at); }
  ctx.stroke();
}
/** A signal over the time, at most four strokes for each pixel. */
function curve(ctx, col, time, i0, i1, X, Y, color) {
  ctx.strokeStyle = color; ctx.lineWidth = 1.5; ctx.beginPath();
  let at = null, low = 0, high = 0, last = 0, pen = false;
  const drop = () => { if (at === null) return; if (pen) ctx.lineTo(at, Y(low)); else ctx.moveTo(at, Y(low)); if (high !== low) ctx.lineTo(at, Y(high)); if (last !== high) ctx.lineTo(at, Y(last)); pen = true; at = null; };
  for (let i = i0; i < i1; i++) {
    const v = col[i];
    if (v === null || v === undefined) { drop(); pen = false; continue; }
    const x = Math.round(X(time[i]) * 2) / 2;
    if (x !== at) { drop(); at = x; low = high = last = v; } else { if (v < low) low = v; if (v > high) high = v; last = v; }
  }
  drop(); ctx.stroke();
}
const seconds = (t) => formatValue(t, 's');
/** Times when a signal is above a level, as [from, to]. */
function spans(col, time, i0, i1, level) {
  const out = [];
  let from = null;
  for (let i = i0; i < i1; i++) { const on = col[i] !== null && col[i] !== undefined && col[i] > level; if (on && from === null) from = time[i]; if (!on && from !== null) { out.push([from, time[i]]); from = null; } }
  if (from !== null) out.push([from, time[i1 - 1]]);
  return out;
}
/** Spans as blocks from y0 to y1; what is thinner than a pixel is joined. */
function blocks(ctx, list, X, x0, x1, y0, y1, color) {
  ctx.fillStyle = color;
  let a = null, b = null;
  const put = () => { if (a !== null) ctx.fillRect(a, y0, Math.max(1, b - a), y1 - y0); };
  for (const [from, to] of list) { const p = clamp(X(from), x0, x1), q = clamp(X(to), x0, x1); if (a !== null && p - b < 0.5) b = Math.max(b, q); else { put(); a = p; b = q; } }
  put();
}
function lamp(ctx, cx, cy, r, on, color) {
  if (on) { const g = ctx.createRadialGradient(cx, cy, r * 0.3, cx, cy, r * 2); g.addColorStop(0, `${color}aa`); g.addColorStop(1, `${color}00`); ctx.fillStyle = g; ctx.fillRect(cx - 2 * r, cy - 2 * r, 4 * r, 4 * r); }
  ctx.beginPath(); ctx.arc(cx, cy, r, 0, 7); ctx.fillStyle = '#23282e'; ctx.fill();
  if (on) { ctx.fillStyle = color; ctx.fill(); } else { ctx.globalAlpha = 0.18; ctx.fillStyle = color; ctx.fill(); ctx.globalAlpha = 1; }
  ctx.strokeStyle = '#59636d'; ctx.lineWidth = 1; ctx.stroke();
}
function timeAxis(ctx, x, w, y, view) { write(ctx, seconds(view.t0), x + 2, y, { size: 10, mono: true }); write(ctx, seconds(view.t1), x + w - 2, y, { size: 10, mono: true, align: 'right' }); }

/** How far a spectrum has something to show, as a round frequency (1, 2, 5, 10…) so that the scale does not tremble. */
function reach(s) {
  const least = Math.max(...s.bins) * 0.12, end = s.step * (s.bins.length - 1);
  let last = s.bins.length - 1;
  while (last > 8 && s.bins[last] < least) last--;
  const f = last * s.step * 1.3, ten = 10 ** Math.floor(Math.log10(f));
  return Math.min(end, ten * [1, 2, 5, 10].find((k) => k * ten >= f));
}

// -- the displays ---------------------------------------------------------------------------------------------------------------
const DRAW = {
  text(ctx, w, h, o) { write(ctx, o.title || 'Text', 6, h / 2 + Math.min(h * 0.6, 26) * 0.36, { size: Math.min(h * 0.6, 26), color: INK, bold: true, width: w - 12 }); },

  value(ctx, w, h, o, now) {
    const name = o.of[0], v = name ? now.measure(name, o.show) : null, text = digits(o, v, unitOf(o, now, name)), red = beyond(o, v), head = Math.min(13, h * 0.24);
    if (red) { ctx.fillStyle = '#5a1d1d'; ctx.fillRect(0, 0, w, h); }
    write(ctx, titleOf(o, now), 7, head + 3, { size: head, width: w - 14 });
    const size = Math.min((h - head) * 0.55, 64);
    write(ctx, now.wired(name) || !name ? text : 'not wired', w / 2, head + (h - head) / 2 + size * 0.36, { size, color: red ? '#ffd2d2' : now.color(name), align: 'center', mono: true, bold: true, width: w - 14 });
  },

  gauge(ctx, w, h, o, now) {
    const name = o.of[0], v = name ? now.measure(name, o.show) : null, lo = Number(o.low), hi = Number(o.high), red = beyond(o, v), head = Math.min(13, h * 0.12);
    const from = Math.PI * 0.8, turn = Math.PI * 1.4, r = Math.max(8, Math.min(w / 2 - 14, (h - head - 8) / 1.62)), cx = w / 2, cy = head + 8 + r, wide = clamp(r * 0.12, 3, 14), at = (x) => from + turn * clamp((x - lo) / (hi - lo || 1), 0, 1);
    const arc = (a, b, color) => { if (b > a) { ctx.strokeStyle = color; ctx.lineWidth = wide; ctx.beginPath(); ctx.arc(cx, cy, r - wide / 2, a, b); ctx.stroke(); } };
    arc(from, from + turn, '#2b3038');
    if (has(o.min)) arc(from, at(Number(o.min)), '#6e2a2a');
    if (has(o.max)) arc(at(Number(o.max)), from + turn, '#6e2a2a');
    if (v !== null) arc(from, at(v), red ? RED : now.color(name));
    ctx.strokeStyle = INK; ctx.lineWidth = 1; ctx.beginPath();
    for (let k = 0; k <= 10; k++) { const a = from + turn * k / 10, p = r - wide - 2, q = p - (k % 5 ? 0.05 : 0.1) * r; ctx.moveTo(cx + Math.cos(a) * p, cy + Math.sin(a) * p); ctx.lineTo(cx + Math.cos(a) * q, cy + Math.sin(a) * q); }
    ctx.stroke();
    if (r > 40) for (const k of [0, 5, 10]) { const a = from + turn * k / 10, p = r * 0.68 - wide; write(ctx, String(Number((lo + (hi - lo) * k / 10).toPrecision(4))), cx + Math.cos(a) * p, cy + Math.sin(a) * p + 4, { size: clamp(r * 0.1, 9, 14), align: 'center' }); }
    if (v !== null) { const a = at(v), p = r - wide - 4; ctx.strokeStyle = red ? RED : INK; ctx.lineWidth = clamp(r * 0.035, 1.5, 4); ctx.beginPath(); ctx.moveTo(cx, cy); ctx.lineTo(cx + Math.cos(a) * p, cy + Math.sin(a) * p); ctx.stroke(); }
    ctx.fillStyle = INK; ctx.beginPath(); ctx.arc(cx, cy, clamp(r * 0.06, 2, 7), 0, 7); ctx.fill();
    write(ctx, titleOf(o, now), 7, head + 3, { size: head, width: w - 14 });
    write(ctx, now.wired(name) || !name ? digits(o, v, unitOf(o, now, name)) : 'not wired', cx, cy + r * 0.56, { size: clamp(r * 0.24, 9, 34), color: red ? RED : INK, align: 'center', mono: true, bold: true, width: r * 1.3 });
  },

  bar(ctx, w, h, o, now) {
    const name = o.of[0], v = name ? now.measure(name, o.show) : null, lo = Number(o.low), hi = Number(o.high), red = beyond(o, v), f = (x) => clamp((x - lo) / (hi - lo || 1), 0, 1), up = h > w;
    const head = Math.min(13, h * 0.24), foot = clamp(h * 0.12, 11, 20), text = now.wired(name) || !name ? digits(o, v, unitOf(o, now, name)) : 'not wired', zero = f(0);
    write(ctx, titleOf(o, now), 7, head + 3, { size: head, width: w - 14 });
    write(ctx, text, w / 2, h - foot * 0.35, { size: foot, color: red ? RED : INK, align: 'center', mono: true, bold: true, width: w - 8 });
    const x = up ? w / 2 - clamp(w * 0.2, 5, 26) : 8, y = head + 10, bw = up ? clamp(w * 0.4, 10, 52) : w - 16, bh = h - foot - head - 18;
    if (bh < 4) return;
    const part = (a, b, color) => { if (b < a) [a, b] = [b, a]; ctx.fillStyle = color; if (up) ctx.fillRect(x, y + bh * (1 - b), bw, bh * (b - a)); else ctx.fillRect(x + bw * a, y, bw * (b - a), bh); };
    part(0, 1, '#2b3038');
    if (has(o.min)) part(0, f(Number(o.min)), '#4a2222');
    if (has(o.max)) part(f(Number(o.max)), 1, '#4a2222');
    if (v !== null) part(zero, f(v), red ? RED : now.color(name));
    const small = (n) => String(Number(n.toPrecision(3)));
    if (up && w > 70) { write(ctx, small(hi), x - 4, y + 8, { size: 10, align: 'right' }); write(ctx, small(lo), x - 4, y + bh, { size: 10, align: 'right' }); }
  },

  lamp(ctx, w, h, o, now) {
    const name = o.of[0], v = name ? now.value(name) : null, head = Math.min(13, h * 0.24);
    lamp(ctx, w / 2, head + (h - head) / 2, Math.max(4, Math.min(w, h - head) * 0.28), v !== null && v > Number(o.level), o.color || RED);
    write(ctx, titleOf(o, now), w / 2, head + 3, { size: head, align: 'center', width: w - 10 });
  },

  leds(ctx, w, h, o, now, mouse) {
    const list = o.of || [];
    if (!list.length) return hint(ctx, w, h, 'tick its signals');
    const top = o.title ? 18 : 4, across = clamp(Math.round(Number(o.across) || 1), 1, list.length), plot = o.plot !== false, foot = plot ? 14 : 2, rows = Math.ceil(list.length / across), lane = (h - top - foot) / rows, cell = w / across;
    if (o.title) write(ctx, o.title, 7, 13, { size: 12, width: w - 14 });
    const r = clamp(Math.min(lane * 0.34, cell * 0.12), 2, 26), size = clamp(lane * 0.5, 7, 15);
    ctx.font = `${size}px ${SANS}`;
    const names = Math.min(cell * (plot ? 0.34 : 0.75), Math.max(...list.map((n) => ctx.measureText(now.label(n)).width)) + 6), head = r * 2 + 14;
    list.forEach((n, k) => {
      const x = (k % across) * cell, y = top + Math.floor(k / across) * lane, middle = y + lane / 2, v = now.value(n), on = v !== null && v > Number(o.level);
      lamp(ctx, x + 6 + r, middle, r, on, now.color(n));
      write(ctx, now.label(n), x + head, middle + size * 0.36, { size, color: !now.wired(n) ? '#5b6670' : on ? INK : SOFT, width: names });
      if (!plot) return;
      const x0 = x + head + names + 4, x1 = x + cell - 6, y0 = y + Math.max(1, lane * 0.16), y1 = y + lane - Math.max(1, lane * 0.16), col = now.column(n);
      if (x1 - x0 < 12) return;
      ctx.fillStyle = SCREEN; ctx.fillRect(x0, y0, x1 - x0, y1 - y0);
      ctx.fillStyle = LINE; ctx.fillRect(x0, y1 - 1, x1 - x0, 1);
      if (!now.wired(n)) return write(ctx, 'not wired', x0 + 5, middle + 3, { size: Math.min(10, lane * 0.5), color: '#5b6670' });
      if (!col) return;
      const X = (t) => x0 + (t - now.t0) / (now.t1 - now.t0 || 1) * (x1 - x0), lit = spans(col, now.time, now.i0, now.i1, Number(o.level));
      blocks(ctx, lit, X, x0, x1, y0 + 1, y1 - 1, now.color(n));
      if (mouse && mouse.x > x0 && mouse.x < x1) {
        const t = now.t0 + (mouse.x - x0) / (x1 - x0) * (now.t1 - now.t0), span = lit.find(([a, b]) => t >= a && t <= b);
        ctx.fillStyle = '#ffffff88'; ctx.fillRect(mouse.x, y0, 1, y1 - y0);
        if (mouse.y >= y && mouse.y < y + lane) now.said = `${now.label(n)}: ${span ? `on for ${seconds(span[1] - span[0])}` : 'off'} at ${seconds(t)}`;
      }
      if (k < across) { write(ctx, seconds(now.t0), x0, h - 3, { size: 10, mono: true }); write(ctx, seconds(now.t1), x1, h - 3, { size: 10, mono: true, align: 'right' }); }
    });
    if (now.said) { ctx.fillStyle = '#000c'; ctx.fillRect(0, h - 15, w, 15); write(ctx, now.said, 6, h - 4, { size: 11, color: INK, width: w - 12 }); now.said = ''; }
  },

  trace(ctx, w, h, o, now, mouse) {
    screen(ctx, 0, 0, w, h);
    const list = o.of || [], wired = list.filter(now.wired);
    if (!wired.length) return hint(ctx, w, h, list.length ? 'wire its signals' : 'tick its signals');
    if (now.calm) return hint(ctx, w, h, 'run the simulation');
    const span = now.t1 - now.t0, by = o.trigger && now.column(o.trigger), held = by ? triggered(by, now.time, now.cursor, span, Number(o.level) || 0, o.edge) : null, view = held || now;
    const stack = o.layout === 'stack', lane = stack ? h / wired.length : h, X = (t) => (t - view.t0) / (view.t1 - view.t0 || 1) * w, own = !stack && has(o.low) && has(o.high);
    // over each other: signals of one unit share a scale, so that they can be compared
    const units = new Map();
    if (!stack) for (const n of wired) { const col = now.column(n), [a, b] = col ? range(col, view.i0, view.i1, o.low, o.high) : [Infinity, -Infinity], u = now.unit(n), s = units.get(u); units.set(u, s ? [Math.min(s[0], a), Math.max(s[1], b)] : [a, b]); }
    const small = lane < 34 ? 9 : 11, read = mouse ? indexAt(now.time, view.t0 + mouse.x / w * (view.t1 - view.t0), now.cursor + 1) : -1;
    if (o.title) write(ctx, o.title, w / 2, 12, { size: 11, align: 'center', width: w / 3 });
    wired.forEach((n, k) => {
      const col = now.column(n), y0 = stack ? k * lane : 0, y1 = y0 + lane, color = now.color(n), unit = now.unit(n);
      if (!col) return;
      const [lo, hi] = stack ? range(col, view.i0, view.i1, o.low, o.high) : units.get(unit), Y = (v) => y1 - 3 - (v - lo) / (hi - lo || 1) * (lane - 6);
      ctx.save(); ctx.beginPath(); ctx.rect(0, y0, w, lane); ctx.clip();
      curve(ctx, col, now.time, view.i0, view.i1, X, Y, color);
      if (by && n === o.trigger) { ctx.strokeStyle = `${color}88`; ctx.setLineDash([4, 4]); ctx.beginPath(); ctx.moveTo(0, Y(Number(o.level) || 0)); ctx.lineTo(w, Y(Number(o.level) || 0)); ctx.stroke(); ctx.setLineDash([]); }
      ctx.restore();
      const line = stack ? y0 + small + 2 : (k + 1) * (small + 3), v = read >= 0 && read <= now.cursor ? col[read] : now.value(n);
      write(ctx, `${now.label(n)}  ${formatValue(v, unit)}`, 5, line, { size: small, color, mono: true, width: w * 0.6, back: '#0d1410cc' });
      if (stack || k === 0 || !own) write(ctx, `${formatValue(hi)} / ${formatValue(lo)}`, w - 5, line, { size: small - 1, mono: true, align: 'right', color: '#7fa08a', width: w * 0.36, back: '#0d1410cc' });
      if (read >= 0 && read <= now.cursor && col[read] !== null) { ctx.fillStyle = color; ctx.beginPath(); ctx.arc(X(now.time[read]), Y(col[read]), 3, 0, 7); ctx.fill(); }
    });
    if (stack) { ctx.fillStyle = LINE; for (let k = 1; k < wired.length; k++) ctx.fillRect(0, Math.round(k * lane), w, 1); }
    if (mouse) { ctx.fillStyle = '#ffffff66'; ctx.fillRect(mouse.x, 0, 1, h); }
    if (h > 60) { timeAxis(ctx, 0, w, h - 4, view); write(ctx, mouse ? `at ${seconds(view.t0 + mouse.x / w * (view.t1 - view.t0))}` : by && !held ? `no ${o.edge === 'fall' ? 'falling' : 'rising'} edge through ${formatValue(Number(o.level) || 0)} yet` : '', w / 2, h - 4, { size: 10, align: 'center', color: INK, width: w / 2 }); }
  },

  logic(ctx, w, h, o, now, mouse) {
    const list = o.of || [], left = clamp(w * 0.2, 30, 110), foot = 13, lane = (h - foot) / Math.max(1, list.length), X = (t) => left + (t - now.t0) / (now.t1 - now.t0 || 1) * (w - left - 4);
    if (!list.length) return hint(ctx, w, h, 'tick its signals');
    list.forEach((n, k) => {
      const col = now.column(n), y0 = k * lane + lane * 0.2, y1 = (k + 1) * lane - lane * 0.12, color = now.color(n);
      write(ctx, now.label(n), 5, (y0 + y1) / 2 + 4, { size: clamp(lane * 0.4, 7, 12), color, width: left - 9 });
      ctx.fillStyle = LINE; ctx.fillRect(left, Math.round((k + 1) * lane), w - left, 1);
      if (!col) { if (!now.wired(n)) write(ctx, 'not wired', left + 4, (y0 + y1) / 2 + 3, { size: 10, color: '#5b6670' }); return; }
      ctx.save(); ctx.beginPath(); ctx.rect(left, 0, w - left, h); ctx.clip();
      ctx.strokeStyle = color; ctx.lineWidth = 1.5; ctx.beginPath();
      let bit = null;
      for (let i = now.i0; i < now.i1; i++) { const v = col[i]; if (v === null || v === undefined) continue; const b = v > Number(o.level), x = X(now.time[i]); if (bit === null) ctx.moveTo(x, b ? y0 : y1); else if (b !== bit) { ctx.lineTo(x, bit ? y0 : y1); ctx.lineTo(x, b ? y0 : y1); } bit = b; }
      if (bit !== null) ctx.lineTo(X(now.time[now.i1 - 1]), bit ? y0 : y1);
      ctx.stroke(); ctx.restore();
    });
    if (now.calm) return hint(ctx, w + left, h, 'run the simulation');
    timeAxis(ctx, left, w - left, h - 3, now);
    if (mouse && mouse.x > left) { ctx.fillStyle = '#ffffff66'; ctx.fillRect(mouse.x, 0, 1, h); write(ctx, `at ${seconds(now.t0 + (mouse.x - left) / (w - left - 4) * (now.t1 - now.t0))}`, (left + w) / 2, h - 3, { size: 10, align: 'center', color: INK }); }
  },

  xy(ctx, w, h, o, now) {
    screen(ctx, 0, 0, w, h);
    const [a, b] = o.of || [], p = a && now.column(a), q = b && now.column(b);
    if (!p || !q) return hint(ctx, w, h, !a || !b ? 'tick two signals' : now.calm && now.wired(a) && now.wired(b) ? 'run the simulation' : 'wire both signals');
    const [xl, xh] = range(p, now.i0, now.i1), [yl, yh] = range(q, now.i0, now.i1), X = (v) => (v - xl) / (xh - xl) * w, Y = (v) => h - (v - yl) / (yh - yl) * h, by = Math.max(1, Math.floor((now.i1 - now.i0) / 4000));
    ctx.strokeStyle = now.color(b); ctx.lineWidth = 1.3; ctx.beginPath();
    let pen = false;
    for (let i = now.i0; i < now.i1; i += by) { if (p[i] === null || q[i] === null) { pen = false; continue; } if (pen) ctx.lineTo(X(p[i]), Y(q[i])); else ctx.moveTo(X(p[i]), Y(q[i])); pen = true; }
    ctx.stroke();
    if (p[now.cursor] !== null && q[now.cursor] !== null) { ctx.fillStyle = COLORS[0]; ctx.beginPath(); ctx.arc(X(p[now.cursor]), Y(q[now.cursor]), 4, 0, 7); ctx.fill(); }
    if (h > 50) { write(ctx, `→ ${now.label(a)}  ${formatValue(xl)} … ${formatValue(xh, now.unit(a))}`, 5, h - 5, { size: 10, mono: true, width: w - 10 }); write(ctx, `↑ ${o.title ? `${o.title}: ` : ''}${now.label(b)}  ${formatValue(yl)} … ${formatValue(yh, now.unit(b))}`, 5, 12, { size: 10, mono: true, width: w - 10 }); }
  },

  spectrum(ctx, w, h, o, now, mouse) {
    screen(ctx, 0, 0, w, h);
    const list = (o.of || []).filter(now.wired);
    if (!list.length) return hint(ctx, w, h, (o.of || []).length ? 'wire its signals' : 'tick its signals');
    const found = list.map((n) => [n, spectrum(now.column(n), now.time, now.i0, now.i1)]).filter(([, s]) => s && s.bins.length > 2);
    if (!found.length) return hint(ctx, w, h, now.calm ? 'run the simulation' : 'too few samples yet');
    const top = has(o.top) && Number(o.top) > 0 ? Number(o.top) : Math.max(...found.map(([, s]) => reach(s))), most = Math.max(1e-12, ...found.flatMap(([, s]) => s.bins)), X = (f) => f / top * w;
    const Y = (v) => (o.db ? h - 14 - clamp(1 + 20 * Math.log10(Math.max(v, 1e-12) / most) / 80, 0, 1) * (h - 20) : h - 14 - v / most * (h - 20));
    found.forEach(([n, s], k) => {
      ctx.strokeStyle = now.color(n); ctx.lineWidth = 1.4; ctx.beginPath();
      let best = 1;
      s.bins.forEach((v, i) => { if (i && v > s.bins[best]) best = i; if (s.step * i <= top * 1.01) i ? ctx.lineTo(X(s.step * i), Y(v)) : ctx.moveTo(0, Y(v)); });
      ctx.stroke();
      write(ctx, `${now.label(n)}  most at ${formatValue(best * s.step, 'Hz')}`, w - 5, (k + 1) * 13, { size: 10.5, color: now.color(n), mono: true, align: 'right', width: w * 0.7, back: '#0d1410cc' });
    });
    if (o.title) write(ctx, o.title, 6, 12, { size: 11, width: w * 0.28 });
    write(ctx, '0', 2, h - 3, { size: 10, mono: true }); write(ctx, formatValue(top, 'Hz'), w - 2, h - 3, { size: 10, mono: true, align: 'right' });
    if (mouse) { ctx.fillStyle = '#ffffff66'; ctx.fillRect(mouse.x, 0, 1, h); write(ctx, formatValue(mouse.x / w * top, 'Hz'), w / 2, h - 3, { size: 10, align: 'center', color: INK }); }
  },

  table(ctx, w, h, o, now) {
    const list = o.of || [], lane = Math.min(24, h / (list.length + 1)), size = clamp(lane * 0.55, 7, 13), at = [0.42, 0.61, 0.8, 0.99];
    if (!list.length) return hint(ctx, w, h, 'tick its signals');
    write(ctx, o.title || '', 6, lane * 0.7, { size, width: w * 0.2 });
    ['now', 'least', 'most', 'mean'].forEach((t, k) => write(ctx, t, at[k] * w - 3, lane * 0.7, { size: size * 0.85, align: 'right' }));
    list.forEach((n, k) => {
      const y = (k + 1) * lane; ctx.fillStyle = LINE; ctx.fillRect(0, y, w, 1);
      write(ctx, now.label(n), 6, y + lane * 0.7, { size, color: now.color(n), width: w * 0.22 });
      ['value', 'min', 'max', 'mean'].forEach((m, j) => write(ctx, now.wired(n) ? formatValue(now.measure(n, m), j ? '' : now.unit(n)) : j ? '' : 'not wired', at[j] * w - 3, y + lane * 0.7, { size, color: j ? SOFT : INK, mono: true, align: 'right', width: w * 0.18 }));
    });
  },
};
