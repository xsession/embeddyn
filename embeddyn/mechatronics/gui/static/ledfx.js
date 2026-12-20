// embeddyn Lab: the light engine of the LEDs workspace (leds.js). No DOM here: tests run it under Node.
//
// A *show* is what one LED chain displays: power, master brightness, a current limit, and segments. A segment is a
// run of LEDs [start, stop) with its own effect, palette, speed, intensity and three colours. A *layout* says where
// each LED of the chain sits (normalised x, y in 0..1, its angle and radius around the centre, its column and row on
// a grid), so the same effect works on a strip, a ring and a matrix; layoutFromShape() reads it from a catalog
// part's 3-D shape (arduino_parts.py: primitives with "px": n are LED n).
//
// render(show, layout, t) gives the colours of every LED at t milliseconds as RGB bytes in chain order, which is the
// order the WS2812 / APA102 models of the emulated firmware use for their frames.

export const clamp = (v, lo = 0, hi = 255) => (v < lo ? lo : v > hi ? hi : v);
const frac = (v) => v - Math.floor(v);

/** Hex "#rrggbb" -> [r, g, b]. */
export function hexRgb(hex) {
  const m = /^#?([0-9a-f]{6})$/i.exec(String(hex || '').trim());
  if (!m) return [0, 0, 0];
  const n = parseInt(m[1], 16);
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
}
export const rgbHex = (c) => '#' + c.map((v) => Math.round(clamp(v)).toString(16).padStart(2, '0')).join('');

/** Hue 0..1 (wraps), saturation and value 0..1 -> [r, g, b]. */
export function hsv(h, s = 1, v = 1) {
  h = frac(h) * 6;
  const i = Math.floor(h), f = h - i, p = v * (1 - s), q = v * (1 - s * f), t = v * (1 - s * (1 - f));
  const [r, g, b] = [[v, t, p], [q, v, p], [p, v, t], [p, q, v], [t, p, v], [v, p, q]][i % 6];
  return [r * 255, g * 255, b * 255];
}
export const mix = (a, b, t) => [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t];
export const scale = (c, k) => [c[0] * k, c[1] * k, c[2] * k];
const add = (a, b) => [Math.min(255, a[0] + b[0]), Math.min(255, a[1] + b[1]), Math.min(255, a[2] + b[2])];
const BLACK = [0, 0, 0];

// -- palettes ---------------------------------------------------------------------------------------------------------
// Gradients by stops (position 0..1, colour), or made from the segment's own colours ("from": how many of them).
export const PALETTES = [
  { id: 'auto', name: 'Effect default', from: 0 },
  { id: 'c1', name: 'Colour 1', from: 1 },
  { id: 'c12', name: 'Colours 1 → 2', from: 2 },
  { id: 'c123', name: 'Colours 1 → 2 → 3', from: 3 },
  { id: 'spectrum', name: 'Spectrum', stops: [[0, '#ff0000'], [0.17, '#ffff00'], [0.33, '#00ff00'], [0.5, '#00ffff'], [0.67, '#0000ff'], [0.83, '#ff00ff'], [1, '#ff0000']] },
  { id: 'embers', name: 'Embers', stops: [[0, '#000000'], [0.3, '#7a0a00'], [0.6, '#ff5a00'], [0.85, '#ffc040'], [1, '#fff8e0']] },
  { id: 'lagoon', name: 'Lagoon', stops: [[0, '#001a33'], [0.35, '#0060a0'], [0.6, '#00b3b3'], [0.8, '#70ffe0'], [1, '#001a33']] },
  { id: 'meadow', name: 'Meadow', stops: [[0, '#0a3300'], [0.4, '#2e8b00'], [0.7, '#a8d800'], [1, '#0a3300']] },
  { id: 'dusk', name: 'Dusk', stops: [[0, '#200040'], [0.3, '#a0005a'], [0.55, '#ff4a1c'], [0.8, '#ffb000'], [1, '#200040']] },
  { id: 'glacier', name: 'Glacier', stops: [[0, '#ffffff'], [0.3, '#a0e0ff'], [0.6, '#2060ff'], [0.85, '#000a60'], [1, '#ffffff']] },
  { id: 'carnival', name: 'Carnival', stops: [[0, '#ff0050'], [0.2, '#ffd000'], [0.4, '#00e070'], [0.6, '#0090ff'], [0.8, '#b000ff'], [1, '#ff0050']] },
  { id: 'candy', name: 'Candy', stops: [[0, '#ffb3d9'], [0.33, '#b3ffec'], [0.66, '#fff2b3'], [1, '#ffb3d9']] },
  { id: 'aurora', name: 'Aurora', stops: [[0, '#00140a'], [0.25, '#00ff80'], [0.5, '#0040ff'], [0.75, '#a000ff'], [1, '#00140a']] },
  { id: 'heat', name: 'Heat', stops: [[0, '#000000'], [0.33, '#ff0000'], [0.66, '#ffff00'], [1, '#ffffff']] },
  { id: 'mono', name: 'White ramp', stops: [[0, '#000000'], [1, '#ffffff']] },
];
export const PALETTE_BY_ID = Object.fromEntries(PALETTES.map((p) => [p.id, p]));

/** A 256-entry table of the palette; the segment's colours fill the "from" palettes. */
export function paletteTable(id, colors) {
  const pal = PALETTE_BY_ID[id] || PALETTE_BY_ID.spectrum;
  let stops = pal.stops?.map(([at, hex]) => [at, hexRgb(hex)]);
  if (!stops) {
    const cs = colors.slice(0, pal.from || 1).map(hexRgb);
    stops = cs.length === 1 ? [[0, cs[0]], [1, cs[0]]] : [...cs, cs[0]].map((c, i, all) => [i / (all.length - 1), c]);
  }
  const table = new Array(256);
  for (let i = 0; i < 256; i++) {
    const at = i / 256;
    let k = 0;
    while (k < stops.length - 2 && at > stops[k + 1][0]) k++;
    const [a0, c0] = stops[k], [a1, c1] = stops[k + 1];
    table[i] = mix(c0, c1, a1 > a0 ? clamp((at - a0) / (a1 - a0), 0, 1) : 0);
  }
  return table;
}

// -- small helpers for effects ------------------------------------------------------------------------------------------
function random(seed) {                          // mulberry32: the same seed, the same show (tests, exports)
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}
const lattice = (i, seed) => { const x = Math.sin(i * 127.1 + seed * 311.7) * 43758.5453; return x - Math.floor(x); };
function noise1(x, seed = 0) {                     // smooth value noise, 0..1
  const i = Math.floor(x), f = x - i, s = f * f * (3 - 2 * f);
  return lattice(i, seed) * (1 - s) + lattice(i + 1, seed) * s;
}
const tri = (x) => 1 - Math.abs(frac(x) * 2 - 1);
const ease = (x) => 0.5 - 0.5 * Math.cos(Math.PI * clamp(x, 0, 1));

/** Speed 0..255 -> a rate; 128 is the effect's natural pace (1x), 0 nearly still, 255 about 6x. */
const rate = (speed) => 0.05 + Math.pow(clamp(speed) / 128, 1.6) * 0.95;

// -- effects --------------------------------------------------------------------------------------------------------------
// Each effect fills out[0..n) for one segment. c is the segment's three colours; pal(pos) reads its palette at
// pos (wraps); at(i) is the layout of the segment's LED i; mem keeps what the effect needs from frame to frame;
// rnd() is the segment's seeded random. t is milliseconds since the show started, s the effect time (t scaled by
// speed), k the intensity 0..1. "pal" says which palette the effect uses when the segment's palette is "auto".
export const EFFECTS = [
  { id: 'solid', name: 'Solid', pal: 'c1', fn: ({ n, out, pal }) => { for (let i = 0; i < n; i++) out[i] = pal(0); } },
  { id: 'blink', name: 'Blink', pal: 'c1', fn: ({ n, out, c, s, k }) => {
    const on = frac(s / 1000) < 0.1 + 0.8 * k;
    for (let i = 0; i < n; i++) out[i] = on ? c[0] : c[1];
  } },
  { id: 'breathe', name: 'Breathe', pal: 'c1', fn: ({ n, out, c, s, pal }) => {
    const level = ease(tri(s / 4000));
    for (let i = 0; i < n; i++) out[i] = mix(c[1], pal(i / n), level);
  } },
  { id: 'wipe', name: 'Colour wipe', pal: 'c1', fn: ({ n, out, c, s, pal }) => {
    const phase = frac(s / 4000) * 2, edge = (phase % 1) * n, first = phase < 1;
    for (let i = 0; i < n; i++) out[i] = (i < edge) === first ? pal(i / n) : c[1];
  } },
  { id: 'scanner', name: 'Scanner', pal: 'c1', fn: ({ n, out, c, s, k, pal }) => {
    const head = tri(s / 3000) * (n - 1), width = 1 + k * n * 0.4;
    for (let i = 0; i < n; i++) {
      const d = Math.abs(i - head);
      out[i] = mix(c[1], pal(i / n), clamp(1 - d / width, 0, 1) ** 2);
    }
  } },
  { id: 'rainbow', name: 'Hue cycle', pal: 'spectrum', fn: ({ n, out, s, pal }) => {
    const col = pal(s / 8000);
    for (let i = 0; i < n; i++) out[i] = col;
  } },
  { id: 'flow', name: 'Palette flow', pal: 'spectrum', fn: ({ n, out, s, k, pal }) => {
    const repeat = 0.25 + k * 3.75;
    for (let i = 0; i < n; i++) out[i] = pal((i / n) * repeat - s / 5000);
  } },
  { id: 'chase', name: 'Marquee', pal: 'spectrum', fn: ({ n, out, c, s, k, pal }) => {
    const gap = 2 + Math.round(k * 6), step = Math.floor(s / 120);
    for (let i = 0; i < n; i++) out[i] = (i + step) % gap === 0 ? pal(i / n + s / 20000) : c[1];
  } },
  { id: 'twinkle', name: 'Twinkle', pal: 'carnival', fn: ({ n, out, c, s, k, pal, mem, rnd }) => {
    mem.stars ??= Array.from({ length: n }, () => ({ start: -1e9, hue: 0, life: 1 }));
    for (let i = 0; i < n; i++) {
      const star = mem.stars[i], age = (s - star.start) / star.life;
      if (age > 1 && rnd() < 0.002 + k * 0.05) Object.assign(star, { start: s, hue: rnd(), life: 600 + rnd() * 1400 });
      const glow = age >= 0 && age <= 1 ? Math.sin(Math.PI * age) : 0;
      out[i] = mix(c[1], pal(star.hue), glow);
    }
  } },
  { id: 'sparkle', name: 'Glitter', pal: 'c12', fn: ({ n, out, c, k, pal, rnd, t }) => {
    for (let i = 0; i < n; i++) out[i] = scale(pal(i / n + t / 30000), 0.6);
    const flashes = Math.max(1, Math.round(n * k * 0.15));
    for (let f = 0; f < flashes; f++) if (rnd() < 0.5) out[Math.floor(rnd() * n)] = c[2][0] + c[2][1] + c[2][2] ? c[2] : [255, 255, 255];
  } },
  { id: 'fire', name: 'Flames', pal: 'embers', fn: ({ n, out, k, pal, mem, rnd, dt, at, layout }) => {
    // Heat columns: cooling everywhere, heat drifting up, new sparks near the base. Along the chain on a strip or
    // ring (LED 0 is the base); one column per grid column on a matrix, burning from the bottom row up.
    if (!mem.cols) {
      const groups = new Map();
      for (let i = 0; i < n; i++) { const key = layout.cols ? at(i).col : 0; if (!groups.has(key)) groups.set(key, []); groups.get(key).push(i); }
      mem.cols = [...groups.values()].map((ids) => {
        if (layout.cols) ids.sort((a, b) => at(b).row - at(a).row);
        return { ids, heat: new Float32Array(ids.length) };
      });
    }
    const steps = Math.max(1, Math.round(dt / 16));
    for (const { ids, heat: h } of mem.cols) {
      const m = ids.length;
      for (let st = 0; st < steps; st++) {
        for (let i = 0; i < m; i++) h[i] = Math.max(0, h[i] - rnd() * (0.02 + (1 - k) * 0.12) * (30 / Math.max(m, 10)));
        for (let i = m - 1; i >= 2; i--) h[i] = (h[i - 1] + h[i - 2] * 2) / 3;
        if (m === 2) h[1] = (h[1] + h[0]) / 2;
        if (rnd() < 0.3 + k * 0.5) { const y = Math.floor(rnd() * Math.min(m, layout.cols ? 2 : 4)); h[y] = Math.min(1, h[y] + 0.4 + rnd() * 0.5); }
      }
      for (let j = 0; j < m; j++) out[ids[j]] = pal(Math.min(0.99, h[j]));
    }
  } },
  { id: 'comet', name: 'Comet', pal: 'c1', fn: ({ n, out, s, k, pal, mem, dt }) => {
    mem.trail ??= Array.from({ length: n }, () => [0, 0, 0]);
    const fade = Math.pow(0.5 + 0.48 * k, dt / 16), head = Math.floor(frac(s / 2500) * n);
    for (let i = 0; i < n; i++) mem.trail[i] = scale(mem.trail[i], fade);
    mem.trail[head] = pal(head / n);
    for (let i = 0; i < n; i++) out[i] = mem.trail[i];
  } },
  { id: 'bounce', name: 'Bouncing dots', pal: 'carnival', fn: ({ n, out, c, s, k, pal }) => {
    const dots = 1 + Math.round(k * 6);
    for (let i = 0; i < n; i++) out[i] = c[1];
    for (let d = 0; d < dots; d++) {
      const period = 1600 + d * 370, y = 1 - (2 * frac(s / period) - 1) ** 2;      // a parabola: thrown up, falls back
      const at = Math.round(y * (n - 1));
      out[at] = pal(d / dots);
    }
  } },
  { id: 'confetti', name: 'Confetti', pal: 'carnival', fn: ({ n, out, k, pal, mem, rnd, dt }) => {
    mem.dots ??= Array.from({ length: n }, () => [0, 0, 0]);
    const fade = Math.pow(0.94, dt / 16);
    for (let i = 0; i < n; i++) mem.dots[i] = scale(mem.dots[i], fade);
    if (rnd() < 0.2 + k * 0.8) mem.dots[Math.floor(rnd() * n)] = pal(rnd());
    for (let i = 0; i < n; i++) out[i] = mem.dots[i];
  } },
  { id: 'gradient', name: 'Gradient', pal: 'c123', fn: ({ n, out, s, k, pal }) => {
    for (let i = 0; i < n; i++) out[i] = pal((i / n) * (0.5 + k) + s / 30000);
  } },
  { id: 'waves', name: 'Swell', pal: 'lagoon', fn: ({ n, out, s, k, pal }) => {
    for (let i = 0; i < n; i++) {
      const x = i / n, w = 0.5 + 0.25 * Math.sin(2 * Math.PI * (x * (1 + 3 * k) - s / 3000)) + 0.25 * Math.sin(2 * Math.PI * (x * 2.3 + s / 4700));
      out[i] = scale(pal(x + s / 20000), 0.15 + 0.85 * w);
    }
  } },
  { id: 'drift', name: 'Drift (noise)', pal: 'aurora', fn: ({ n, out, s, k, pal, at }) => {
    for (let i = 0; i < n; i++) {
      const p = at(i), v = noise1(p.x * (2 + 10 * k) + s / 1500, 1) * 0.6 + noise1(p.y * (2 + 10 * k) - s / 2100, 7) * 0.4;
      out[i] = pal(v);
    }
  } },
  { id: 'heartbeat', name: 'Heartbeat', pal: 'c1', fn: ({ n, out, c, s, k, pal }) => {
    const p = frac(s / 1200), beat = Math.max(Math.exp(-((p - 0.05) ** 2) / 0.002), 0.7 * Math.exp(-((p - 0.28) ** 2) / 0.003));
    const level = (1 - k * 0.8) * 0.1 + beat * 0.9;
    for (let i = 0; i < n; i++) out[i] = mix(c[1], pal(i / n), level);
  } },
  { id: 'beacon', name: 'Beacon (two-tone)', pal: 'c12', fn: ({ n, out, c, s }) => {
    const p = frac(s / 1000), left = p < 0.5, strobe = frac(p * 6) < 0.5;
    for (let i = 0; i < n; i++) out[i] = (i < n / 2) === left && strobe ? (left ? c[0] : c[1]) : BLACK;
  } },
  { id: 'plasma', name: 'Plasma', pal: 'spectrum', two: true, fn: ({ n, out, s, k, pal, at }) => {
    const z = 2 + k * 8;
    for (let i = 0; i < n; i++) {
      const { x, y } = at(i), u = s / 2000;
      const v = Math.sin(x * z + u) + Math.sin(y * z * 0.8 - u * 1.3) + Math.sin((x + y) * z * 0.6 + u * 0.7)
        + Math.sin(Math.hypot(x - 0.5, y - 0.5) * z * 1.5 - u);
      out[i] = pal(v / 8 + 0.5);
    }
  } },
  { id: 'rain', name: 'Rain', pal: 'meadow', two: true, fn: ({ n, out, s, k, pal, at, mem, rnd, layout }) => {
    // Drops fall down the columns of a grid (along the chain on a strip or ring, several at once) and leave a
    // fading trace; intensity makes them denser and their traces longer.
    const cols = layout.cols || 1, rows = layout.rows || n, per = layout.cols ? 1 : 2 + Math.round(k * 4);
    const spawn = (d, first) => Object.assign(d, { y: -rnd() * rows * (first ? 0.6 : 1 - 0.7 * k), v: 0.5 + rnd() });
    mem.drops ??= Array.from({ length: cols * per }, (_, i) => spawn({ col: i % cols }, true));
    mem.last ??= s;
    const fall = (s - mem.last) / 120, tail = 2 + k * 6;
    mem.last = s;
    for (const d of mem.drops) { d.y += fall * d.v; if (d.y > rows + tail) spawn(d, false); }
    for (let i = 0; i < n; i++) {
      const p = at(i), col = layout.cols ? p.col : 0, row = layout.cols ? p.row : i;
      let c = BLACK;
      for (const d of mem.drops) {
        if (d.col !== col) continue;
        const behind = d.y - row;
        if (behind >= 0 && behind <= tail) c = add(c, behind < 1 ? [200, 255, 200] : scale(pal(row / rows), 1 - behind / tail));
      }
      out[i] = c;
    }
  } },
  { id: 'radar', name: 'Radar sweep', pal: 'meadow', two: true, fn: ({ n, out, s, k, pal, at }) => {
    const beam = frac(s / 3000), width = 0.05 + k * 0.6;
    for (let i = 0; i < n; i++) {
      const behind = frac(beam - at(i).a);
      out[i] = behind < width ? scale(pal(1 - behind / width), (1 - behind / width) ** 1.5) : BLACK;
    }
  } },
  { id: 'ripple', name: 'Ripples', pal: 'lagoon', two: true, fn: ({ n, out, s, k, pal, at, mem, rnd }) => {
    mem.drops ??= [];
    if (!mem.drops.length || s - mem.drops[mem.drops.length - 1].t > 2200 - k * 1800) mem.drops.push({ t: s, x: rnd(), y: rnd(), hue: rnd() });
    mem.drops = mem.drops.filter((d) => s - d.t < 3000);
    for (let i = 0; i < n; i++) {
      const p = at(i);
      let c = BLACK;
      for (const d of mem.drops) {
        const age = (s - d.t) / 3000, ring = Math.abs(Math.hypot(p.x - d.x, p.y - d.y) - age * 1.2);
        if (ring < 0.12) c = add(c, scale(pal(d.hue), (1 - ring / 0.12) * (1 - age)));
      }
      out[i] = c;
    }
  } },
  { id: 'spin', name: 'Colour wheel', pal: 'spectrum', two: true, fn: ({ n, out, s, k, pal, at }) => {
    for (let i = 0; i < n; i++) { const p = at(i); out[i] = pal(p.a + p.r * k * 0.8 - s / 4000); }
  } },
];
export const EFFECT_BY_ID = Object.fromEntries(EFFECTS.map((e) => [e.id, e]));

// -- layouts ----------------------------------------------------------------------------------------------------------------
function finish(points, kind, extra = {}) {
  // points: [x, y] in any unit, in chain order. Normalised into 0..1 keeping the aspect ratio.
  const xs = points.map((p) => p[0]), ys = points.map((p) => p[1]);
  const x0 = Math.min(...xs), y0 = Math.min(...ys), span = Math.max(Math.max(...xs) - x0, Math.max(...ys) - y0) || 1;
  const w = (Math.max(...xs) - x0) / span, h = (Math.max(...ys) - y0) / span;
  const leds = points.map(([px, py], i) => {
    const x = (px - x0) / span + (1 - w) / 2, y = (py - y0) / span + (1 - h) / 2;
    return { i, x, y, a: frac(Math.atan2(y - 0.5, x - 0.5) / (2 * Math.PI)), r: Math.min(1, Math.hypot(x - 0.5, y - 0.5) * 2), col: i, row: 0 };
  });
  return { kind, n: leds.length, leds, ...extra };
}

/** A straight strip of n LEDs. */
export const stripLayout = (n) => finish(Array.from({ length: n }, (_, i) => [i, 0]), 'strip');

/** n LEDs on a circle, LED 0 at three o'clock, counting clockwise on screen. */
export const ringLayout = (n) => finish(Array.from({ length: n }, (_, i) => [Math.cos((2 * Math.PI * i) / n), Math.sin((2 * Math.PI * i) / n)]), 'ring');

// -- matrix wiring ----------------------------------------------------------------------------------------------------------
// How the chain runs through a matrix, seen from the LED side: the corner where the data comes in (LED 0), whether it
// runs along the rows or down the columns, and whether every other line runs back (zigzag, the usual wiring of
// flexible panels) or all lines run the same way (progressive). The corner where the data goes out follows from these
// and the size.
//
// A large matrix is made of panels chained one after the other: panels_x across and panels_y down, each cols x rows.
// The data goes out of one panel into the next; the panels follow each other from the corner panel_in, along the
// rows or down the columns of panels (panel_runs), in zigzag or not (panel_zigzag), just as LEDs do in one panel. All
// panels are wired alike unless panel_wiring says otherwise for some: "1,0=bottom-right columns zigzag; 0,1=top-left rows"
// (panel at column 1, row 0 of the panel grid; any of data_in, runs, zigzag / progressive). A node of the schematic
// keeps all of it in its settings.
export const CORNERS = ['top-left', 'top-right', 'bottom-left', 'bottom-right'];
export const WIRING_KEYS = ['cols', 'rows', 'data_in', 'runs', 'zigzag', 'panels_x', 'panels_y', 'panel_in', 'panel_runs', 'panel_zigzag', 'panel_wiring'];
const intIn = (v, lo, hi, d) => { const n = Math.round(Number(v)); return Number.isFinite(n) ? Math.max(lo, Math.min(hi, n)) : d; };
const yes = (v) => v === true || v === 'true' || v === 1;

/** "1,0=bottom-right columns zigzag; ..." -> {"1,0": {data_in, runs, zigzag}} (only what each entry names). */
export function parsePanelWiring(text) {
  if (text && typeof text === 'object') return text;
  const out = {};
  for (const entry of String(text || '').split(';')) {
    const m = /^\s*(\d+)\s*,\s*(\d+)\s*=\s*(.*)$/.exec(entry);
    if (!m) continue;
    const w = {};
    for (const word of m[3].trim().split(/\s+/)) {
      if (CORNERS.includes(word)) w.data_in = word;
      else if (word === 'rows' || word === 'columns') w.runs = word;
      else if (word === 'zigzag') w.zigzag = true;
      else if (word === 'progressive') w.zigzag = false;
    }
    if (Object.keys(w).length) out[`${Number(m[1])},${Number(m[2])}`] = w;
  }
  return out;
}
/** The other way: {"1,0": {...}} -> "1,0=bottom-right columns zigzag; ...". */
export function formatPanelWiring(map) {
  return Object.entries(map || {}).sort(([a], [b]) => a.localeCompare(b, undefined, { numeric: true }))
    .map(([tile, w]) => `${tile}=${[w.data_in, w.runs, w.zigzag === undefined ? '' : w.zigzag ? 'zigzag' : 'progressive'].filter(Boolean).join(' ')}`).join('; ');
}

/** A wiring with every field set and in range. */
export function normWiring(w = {}) {
  const panels_x = intIn(w.panels_x, 1, 32, 1), panels_y = intIn(w.panels_y, 1, 32, 1);
  const tiles = parsePanelWiring(w.panel_wiring), panel_wiring = {};
  for (const [tile, o] of Object.entries(tiles)) {
    const [x, y] = tile.split(',').map(Number);
    if (x < panels_x && y < panels_y) panel_wiring[tile] = { ...o };
  }
  return { cols: intIn(w.cols, 1, 128, 8), rows: intIn(w.rows, 1, 128, 8), data_in: CORNERS.includes(w.data_in) ? w.data_in : 'top-left',
    runs: w.runs === 'columns' ? 'columns' : 'rows', zigzag: yes(w.zigzag),
    panels_x, panels_y, panel_in: CORNERS.includes(w.panel_in) ? w.panel_in : 'top-left',
    panel_runs: w.panel_runs === 'columns' ? 'columns' : 'rows', panel_zigzag: yes(w.panel_zigzag), panel_wiring };
}
/** The fields a node's settings keep for a wiring (panel_wiring as text). */
export const wiringSettings = (w) => { const n = normWiring(w); return { ...n, panel_wiring: formatPanelWiring(n.panel_wiring) }; };

/** [col, row] of each LED of ONE panel in chain order (its own cols, rows, data_in, runs, zigzag). */
function panelCells(w) {
  const { cols, rows, data_in: start, runs, zigzag } = w, cells = [];
  const along = runs === 'rows' ? cols : rows, lines = runs === 'rows' ? rows : cols;
  for (let line = 0; line < lines; line++) for (let k = 0; k < along; k++) {
    const pos = zigzag && line % 2 ? along - 1 - k : k;
    let [col, row] = runs === 'rows' ? [pos, line] : [line, pos];
    if (start.endsWith('right')) col = cols - 1 - col;
    if (start.startsWith('bottom')) row = rows - 1 - row;
    cells.push([col, row]);
  }
  return cells;
}
/** The corner of ONE panel where its data goes out. */
function panelOut(w) {
  const cells = panelCells(w), [col, row] = cells[cells.length - 1];
  const v = w.rows === 1 ? (w.data_in.startsWith('bottom') ? 'bottom' : 'top') : row === 0 ? 'top' : 'bottom';
  const h = w.cols === 1 ? (w.data_in.endsWith('right') ? 'right' : 'left') : col === 0 ? 'left' : 'right';
  return `${v}-${h}`;
}

/** The wiring of the panel at tile "x,y": the common one with what panel_wiring says for it. */
export function tileWiring(wiring, tile) {
  const w = normWiring(wiring);
  return { ...w, ...(w.panel_wiring[tile] || {}) };
}

/** The panels in chain order: {n, tile: "x,y", x, y, first (index of its LED 0), count, wiring, in, out (corners of
 *  the panel), own (true when panel_wiring changes it), cells ([col, row] of its LEDs in the whole matrix)}. */
export function matrixPanels(wiring) {
  const w = normWiring(wiring);
  const order = panelCells({ cols: w.panels_x, rows: w.panels_y, data_in: w.panel_in, runs: w.panel_runs, zigzag: w.panel_zigzag });
  let first = 0;
  return order.map(([x, y], n) => {
    const tile = `${x},${y}`, pw = tileWiring(w, tile), own = panelCells(pw);
    const panel = { n, tile, x, y, first, count: own.length, wiring: pw, in: pw.data_in, out: panelOut(pw), own: Boolean(w.panel_wiring[tile]),
      cells: own.map(([c, r]) => [x * w.cols + c, y * w.rows + r]) };
    first += own.length;
    return panel;
  });
}

/** [col, row] of each LED in chain order (col 0 on the left, row 0 at the top of the whole matrix). */
export const matrixCells = (wiring) => matrixPanels(wiring).flatMap((p) => p.cells);

/** The corner where the data goes out of the last panel (of the only one for a single matrix). */
export function wiringOut(wiring) {
  const panels = matrixPanels(wiring);
  return panels[panels.length - 1].out;
}

/** The ways (runs, zigzag) the data can take through one panel from its data_in to the corner `out`, the current one
 *  first. With panels: through the panel at `tile` (default: the common wiring). */
export function wiringsTo(wiring, out, tile = null) {
  const w = tile ? tileWiring(wiring, tile) : normWiring(wiring), found = [];
  for (const runs of [w.runs, w.runs === 'rows' ? 'columns' : 'rows']) for (const zigzag of [w.zigzag, !w.zigzag]) {
    if (panelOut({ ...w, runs, zigzag }) === out && !found.some((f) => f.runs === runs && f.zigzag === zigzag)) found.push({ runs, zigzag });
  }
  return found;
}

/** The wiring a node's settings give a matrix part (null when they say nothing about it: the part as it comes). */
export function wiringOf(settings, part) {
  const given = (k) => settings[k] !== undefined && settings[k] !== '';
  if (!settings || !WIRING_KEYS.some(given)) return null;
  const grid = part ? layoutFromShape(part) : null;
  return normWiring({ ...(grid?.wiring || { cols: grid?.cols, rows: grid?.rows }), ...Object.fromEntries(WIRING_KEYS.filter(given).map((k) => [k, settings[k]])) });
}

/** A matrix in chain order: w x h LEDs per panel, the third argument a wiring (with panels, if any) or, as before, true
 *  for rows from the top left in zigzag. The layout keeps the wiring, its panels and the corner the data goes out. */
export function matrixLayout(w, h, wiring = false) {
  const wire = normWiring({ ...(typeof wiring === 'object' && wiring ? wiring : { zigzag: Boolean(wiring) }), cols: w, rows: h });
  const panels = matrixPanels(wire), cells = panels.flatMap((p) => p.cells);
  const layout = finish(cells, 'matrix', { cols: wire.cols * wire.panels_x, rows: wire.rows * wire.panels_y, serpentine: wire.zigzag,
    wiring: wire, panels, out: panels[panels.length - 1].out });
  layout.leds.forEach((led, i) => { [led.col, led.row] = cells[i]; });
  return layout;
}

/** A matrix part as a node's wiring makes it: its 3-D shape rebuilt for the size and the panels (a board each), with
 *  LED n (the primitive with "px": n) where LED n of the chain is, so the frames of the chain light the right places.
 *  Other parts come back as they are. */
export function matrixPart(part, settings) {
  const wiring = part?.chain ? wiringOf(settings, part) : null;
  if (!wiring) return part;
  const leds = part.shape.filter((p) => Number.isInteger(p.px));
  const xs = [...new Set(leds.map((p) => p.p[0]))].sort((a, b) => a - b);
  const pitch = xs.length > 1 ? xs[1] - xs[0] : 8, dot = leds[0] || { s: [5, 1.5, 5], p: [0, 2.35, 0], c: '#f2f2f0' };
  const board = part.shape.find((p) => !Number.isInteger(p.px) && p.t === 'box') || { s: [0, 1.6, 0], p: [0, 0.8, 0], c: '#1c1c1e' };
  const cols = wiring.cols * wiring.panels_x, rows = wiring.rows * wiring.panels_y, gap = 0.6;
  const width = cols * pitch, depth = rows * pitch, x0 = -width / 2, z0 = -depth / 2;
  const shape = [];
  for (let py = 0; py < wiring.panels_y; py++) for (let px = 0; px < wiring.panels_x; px++) {
    shape.push({ ...board, s: [wiring.cols * pitch - gap, board.s[1], wiring.rows * pitch - gap],
      p: [x0 + (px + 0.5) * wiring.cols * pitch, board.p[1], z0 + (py + 0.5) * wiring.rows * pitch] });
  }
  matrixCells(wiring).forEach(([col, row], n) => shape.push({ ...dot, p: [x0 + (col + 0.5) * pitch, dot.p[1], z0 + (row + 0.5) * pitch], px: n }));
  return { ...part, shape, size_mm: [width, part.size_mm?.[1] ?? 3, depth], chain: { ...part.chain, leds: cols * rows }, wiring };
}

/** The layout of a catalog part from its 3-D shape (/api/arduino/parts): LED n is the primitive with "px": n, at its
 *  (x, z) in millimetres. A circle of LEDs is a ring, a full grid a matrix (with the wiring that gives its order);
 *  anything else keeps the measured places. */
export function layoutFromShape(part) {
  const prims = (part?.shape || []).filter((p) => Number.isInteger(p.px)).sort((a, b) => a.px - b.px);
  const count = part?.chain?.leds || prims.length;
  if (!prims.length || prims.length !== count) return stripLayout(count || 1);
  const points = prims.map((p) => [p.p[0], p.p[2]]);
  const uniq = (v) => [...new Set(v.map((x) => Math.round(x * 10)))].sort((a, b) => a - b);
  const xs = uniq(points.map((p) => p[0])), ys = uniq(points.map((p) => p[1]));
  if (xs.length > 1 && ys.length > 1 && xs.length * ys.length === count) {
    const layout = finish(points, 'matrix', { cols: xs.length, rows: ys.length });
    layout.leds.forEach((led, i) => { led.col = xs.indexOf(Math.round(points[i][0] * 10)); led.row = ys.indexOf(Math.round(points[i][1] * 10)); });
    for (const data_in of CORNERS) for (const runs of ['rows', 'columns']) for (const zigzag of [false, true]) {     // how it is wired
      const wiring = normWiring({ cols: xs.length, rows: ys.length, data_in, runs, zigzag });
      if (!layout.wiring && matrixCells(wiring).every(([c, r], i) => layout.leds[i].col === c && layout.leds[i].row === r)) {
        Object.assign(layout, { wiring, out: wiringOut(wiring), serpentine: zigzag, panels: matrixPanels(wiring) });
      }
    }
    return layout;
  }
  const cx = points.reduce((a, p) => a + p[0], 0) / count, cy = points.reduce((a, p) => a + p[1], 0) / count;
  const radii = points.map(([x, y]) => Math.hypot(x - cx, y - cy)), mean = radii.reduce((a, b) => a + b, 0) / count;
  const ring = count >= 6 && mean > 0 && Math.max(...radii.map((r) => Math.abs(r - mean))) < 0.1 * mean;
  return finish(points, ring ? 'ring' : ys.length === 1 || xs.length === 1 ? 'strip' : 'free');
}

// -- shows --------------------------------------------------------------------------------------------------------------------
export function newSegment(start, stop, over = {}) {
  return { start, stop, on: true, effect: 'flow', palette: 'auto', speed: 128, intensity: 128, opacity: 255,
    colors: ['#ff6a00', '#000000', '#ffffff'], reverse: false, mirror: false, ...over };
}
export function newShow(n) {
  return { on: true, brightness: 160, limit_mA: 0, mA_per_channel: 20, idle_mA: 1, segments: [newSegment(0, n)] };
}

/** A show made fit for a chain of n LEDs: segments clipped to the chain, at least one segment. */
export function fitShow(show, n) {
  const out = { ...newShow(n), ...show };
  out.segments = (show?.segments || []).map((s) => newSegment(0, n, s)).filter((s) => s.start < n)
    .map((s) => ({ ...s, start: clamp(Math.round(s.start), 0, n - 1), stop: clamp(Math.round(s.stop), 1, n) }))
    .filter((s) => s.stop > s.start);
  if (!out.segments.length) out.segments = [newSegment(0, n)];
  return out;
}

/** A player keeps the per-segment memory of a show between frames. */
export function player(seed = 1) {
  const mems = new Map();
  let last = null;
  return {
    reset() { mems.clear(); last = null; },
    frame(show, layout, t) {
      const n = layout.n, rgb = new Float32Array(n * 3), dt = last === null ? 16 : clamp(t - last, 0, 250);
      last = t;
      show.segments.forEach((seg, si) => {
        if (!seg.on) return;
        const fx = EFFECT_BY_ID[seg.effect] || EFFECT_BY_ID.solid;
        const start = clamp(seg.start, 0, n), stop = clamp(seg.stop, start, n);
        const len = stop - start;
        if (len <= 0) return;
        const half = seg.mirror ? Math.ceil(len / 2) : len;
        const key = `${si}:${fx.id}:${start}:${stop}:${seg.mirror ? 1 : 0}`;
        if (!mems.has(key)) mems.set(key, { mem: {}, rnd: random(seed * 7919 + si * 104729 + start) });
        const m = mems.get(key);
        const colors = seg.colors.map(hexRgb);
        const table = paletteTable(seg.palette === 'auto' ? fx.pal : seg.palette, seg.colors);
        const pal = (pos) => table[Math.floor(frac(pos) * 256) & 255];
        const index = (i) => start + (seg.reverse ? half - 1 - i : i);
        const out = new Array(half).fill(BLACK);
        fx.fn({ n: half, out, c: colors, pal, s: t * rate(seg.speed), t, dt: dt * rate(seg.speed),
          k: clamp(seg.intensity) / 255, at: (i) => layout.leds[index(i)], mem: m.mem, rnd: m.rnd, layout });
        const alpha = clamp(seg.opacity ?? 255) / 255;
        const put = (led, c) => { for (let ch = 0; ch < 3; ch++) rgb[led * 3 + ch] = rgb[led * 3 + ch] * (1 - alpha) + clamp(c[ch] || 0) * alpha; };
        for (let i = 0; i < half; i++) {
          const c = out[i] || BLACK;
          put(index(i), c);
          if (seg.mirror) put(stop - 1 - (index(i) - start), c);
        }
      });
      return finishFrame(show, rgb);
    },
  };
}

/** Master brightness and the current limit applied to a frame; the colours as bytes and the estimated current. */
export function finishFrame(show, rgb) {
  const n = rgb.length / 3, master = show.on ? clamp(show.brightness) / 255 : 0;
  let sum = 0;
  for (let i = 0; i < rgb.length; i++) sum += rgb[i];
  const perChannel = show.mA_per_channel ?? 20, idle = (show.idle_mA ?? 1) * n;
  let gain = master, mA = idle + (sum * master * perChannel) / 255;
  const limited = show.limit_mA > 0 && mA > show.limit_mA;
  if (limited) {
    gain = Math.max(0, (show.limit_mA - idle) * 255) / Math.max(1, sum * perChannel);
    mA = idle + (sum * gain * perChannel) / 255;
  }
  const bytes = new Uint8Array(rgb.length);
  for (let i = 0; i < rgb.length; i++) bytes[i] = Math.round(clamp(rgb[i] * gain));
  return { rgb: bytes, mA: Math.round(mA), limited };
}

/** One frame of a show at t ms (a fresh player: effects with memory start from nothing). */
export const render = (show, layout, t, seed = 1) => player(seed).frame(show, layout, t);

/** frames frames of a show at fps, from t = 0, as RGB bytes each: what an exported sketch plays. */
export function renderFrames(show, layout, fps, count, seed = 1) {
  const p = player(seed), frames = [];
  for (let f = 0; f < count; f++) frames.push(p.frame(show, layout, (f * 1000) / fps).rgb);
  return frames;
}

/** Which preset a playlist shows at t ms: {index, item, until} (null for an empty list). */
export function playlistAt(list, t) {
  const items = (list?.items || []).filter((it) => Number(it.seconds) > 0);
  if (!items.length) return null;
  const total = items.reduce((a, it) => a + Number(it.seconds) * 1000, 0);
  if (!list.repeat && t >= total) return { index: items.length - 1, item: items[items.length - 1], until: Infinity, done: true };
  let at = t % total;
  for (let i = 0; i < items.length; i++) {
    const span = Number(items[i].seconds) * 1000;
    if (at < span) return { index: i, item: items[i], until: t - at + span };
    at -= span;
  }
  return { index: 0, item: items[0], until: t + 1 };
}
