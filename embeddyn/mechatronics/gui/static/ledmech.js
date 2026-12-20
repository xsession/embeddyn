// The mechanics of an LED matrix module: what sits on the panel (LED packages and the capacitor next to each LED), the
// diffuser in front of it (an optional grid of walls between the LEDs, a sheet at some distance) and the joint points
// that make the panels modules: posts where the grid walls cross, with a screw hole into a back frame, a tab / slot or a
// magnet to the next module. Pure functions, no DOM: the LEDs workspace, the 3-D view and the tests use them.
//
// Units are millimetres. Panel coordinates: x to the right, y down, (0, 0) the top-left corner of the panel, LED (c, r)
// at ((c + 1/2) pitch, (r + 1/2) pitch). The module edge runs along the outer grid line, so modules side by side keep
// the pitch across the seam and their two half walls make one wall.

import { layoutFromShape, normWiring } from './ledfx.js';

export const LED_PACKAGES = { '5050': [5, 5, 1.6], '3535': [3.5, 3.5, 1.0], '2020': [2.0, 2.0, 0.9] };   // x, y, height
export const CAP_SIZES = { '0402': [1.0, 0.5, 0.5], '0603': [1.6, 0.8, 0.8], '0805': [2.0, 1.25, 1.25], '1206': [3.2, 1.6, 1.1] };
// How much light a sheet lets through and how much it scatters (blur per mm of sheet).
export const MATERIALS = { opal: { transmit: 0.5, scatter: 1.0, label: 'opal acrylic' }, frosted: { transmit: 0.8, scatter: 0.45, label: 'frosted' },
  paper: { transmit: 0.35, scatter: 1.6, label: 'paper / fabric' }, clear: { transmit: 0.92, scatter: 0.05, label: 'clear' } };
export const JOINTS = ['none', 'screws', 'tabs', 'magnets'];
export const MECH_KEYS = ['pitch', 'led_package', 'caps', 'cap_x', 'cap_y', 'cap_turn', 'cap_side', 'diffuser', 'diffuser_gap', 'diffuser_sheet',
  'diffuser_material', 'grid', 'grid_wall', 'clearance', 'joints', 'joint_every', 'boss', 'hole'];
const HALF_ANGLE = 60;            // the LEDs' half angle (120 degree beam of the usual 5050 parts)
const WALL_WHITE = 0.8;           // what a white grid wall gives back of the light that hits it

const num = (v, lo, hi, d) => { const n = Number(v); return v === '' || v === null || v === undefined || !Number.isFinite(n) ? d : Math.max(lo, Math.min(hi, n)); };
const yes = (v, d) => (v === undefined || v === '' ? d : v === true || v === 'true' || v === 1);

/** Every field set and in range. pitch: the part's own when it is not given. */
export function normMech(m = {}, pitch = 10) {
  const p = num(m.pitch, 2, 100, pitch);
  const led = LED_PACKAGES[m.led_package] ? m.led_package : '5050';
  const caps = m.caps === 'none' || CAP_SIZES[m.caps] ? m.caps : '0603';
  const [lx, ly] = LED_PACKAGES[led], [, cw] = CAP_SIZES[caps === 'none' ? '0603' : caps];
  const joints = JOINTS.includes(m.joints) ? m.joints : 'none';
  return { pitch: p, led_package: led, caps,
    cap_x: num(m.cap_x, -p, p, 0), cap_y: num(m.cap_y, -p, p, Math.round((ly / 2 + cw / 2 + 0.5) * 100) / 100),   // just below the LED
    cap_turn: yes(m.cap_turn, false), cap_side: m.cap_side === 'back' ? 'back' : 'front',
    diffuser: yes(m.diffuser, false), diffuser_gap: num(m.diffuser_gap, 0, 200, Math.max(6, Math.round(p * 1.0))),
    diffuser_sheet: num(m.diffuser_sheet, 0.1, 20, 3), diffuser_material: MATERIALS[m.diffuser_material] ? m.diffuser_material : 'opal',
    grid: yes(m.grid, true), grid_wall: num(m.grid_wall, 0.2, p / 2, Math.min(1.2, p / 6)), clearance: num(m.clearance, 0, 3, 0.3),
    joints, joint_every: Math.round(num(m.joint_every, 1, 64, 4)),
    boss: num(m.boss, 0.5, p * 2, Math.round(Math.min(6, (Math.SQRT2 * (p - Math.max(lx, ly)) / 2 - 0.4) * 2) * 10) / 10),
    hole: num(m.hole, 0, p * 2, joints === 'magnets' ? 2 : 1.8) };
}

/** The mechanics a node's settings give (null when they say nothing about it). */
export function mechOf(settings, pitch = 10) {
  if (!settings || !MECH_KEYS.some((k) => settings[k] !== undefined && settings[k] !== '')) return null;
  return normMech(settings, pitch);
}

/** The LED pitch of a catalog part's 3-D shape (the distance between neighbouring LEDs), or `d`. */
export function shapePitch(part, d = 10) {
  const xs = [...new Set((part?.shape || []).filter((p) => Number.isInteger(p.px)).map((p) => Math.round(p.p[0] * 100) / 100))].sort((a, b) => a - b);
  return xs.length > 1 ? Math.round((xs[1] - xs[0]) * 100) / 100 : d;
}

// -- geometry ---------------------------------------------------------------------------------------------------------
const rect = (cx, cy, hx, hy) => ({ x0: cx - hx, x1: cx + hx, y0: cy - hy, y1: cy + hy });
const grow = (r, d) => ({ x0: r.x0 - d, x1: r.x1 + d, y0: r.y0 - d, y1: r.y1 + d });
const overlap = (a, b) => a.x0 < b.x1 && b.x0 < a.x1 && a.y0 < b.y1 && b.y0 < a.y1;
const circleRect = (x, y, rad, r) => Math.hypot(Math.max(r.x0 - x, 0, x - r.x1), Math.max(r.y0 - y, 0, y - r.y1)) < rad;

/** The LED and the capacitor of the cell (c, r), as rectangles in panel coordinates, and their heights. */
export function cellParts(m, c, r) {
  const [lx, ly, lh] = LED_PACKAGES[m.led_package], cx = (c + 0.5) * m.pitch, cy = (r + 0.5) * m.pitch;
  const led = { ...rect(cx, cy, lx / 2, ly / 2), h: lh };
  if (m.caps === 'none') return { led, cap: null };
  const [cl, cw, ch] = CAP_SIZES[m.caps], [hx, hy] = m.cap_turn ? [cw / 2, cl / 2] : [cl / 2, cw / 2];
  return { led, cap: { ...rect(cx + m.cap_x, cy + m.cap_y, hx, hy), h: ch, side: m.cap_side } };
}

/** The notches the grid walls need over the capacitor of a cell (the same in every cell), in cell coordinates:
 *  {wall: 'left'|'right'|'top'|'bottom', from, to (along the wall), height}. */
export function wallNotches(m) {
  if (!m.grid || m.caps === 'none' || m.cap_side === 'back') return [];
  const { cap } = cellParts(m, 0, 0), half = m.grid_wall / 2, p = m.pitch, out = [], c = grow(cap, m.clearance);
  const height = Math.round((cap.h + m.clearance) * 100) / 100;
  if (c.x0 < half) out.push({ wall: 'left', from: round(c.y0), to: round(c.y1), height });
  if (c.x1 > p - half) out.push({ wall: 'right', from: round(c.y0), to: round(c.y1), height });
  if (c.y0 < half) out.push({ wall: 'top', from: round(c.x0), to: round(c.x1), height });
  if (c.y1 > p - half) out.push({ wall: 'bottom', from: round(c.x0), to: round(c.x1), height });
  return out;
}

/** The joint points of one module of cols x rows LEDs: posts where the grid lines cross, every `joint_every` cells.
 *  screws: inner crossings (a hole into the back frame); tabs and magnets: on the module's edges, shared with the next
 *  module (a tab on the right and bottom edges, a slot on the left and top ones; magnets N on right and bottom, S on
 *  left and top, so identical modules attract). {x, y, kind, edge, half} in panel coordinates. */
export function jointPoints(m, cols, rows) {
  if (m.joints === 'none') return [];
  const e = m.joint_every, out = [], p = m.pitch;
  if (m.joints === 'screws') {
    for (let j = e; j < rows; j += e) for (let i = e; i < cols; i += e) out.push({ x: i * p, y: j * p, kind: 'screw', edge: null });
    if (!out.length) out.push({ x: Math.round(cols / 2) * p, y: Math.round(rows / 2) * p, kind: 'screw', edge: null });   // small module: one in the middle
    return out;
  }
  const along = (n) => { const at = []; for (let k = e; k < n; k += e) at.push(k); return at.length ? at : [n / 2]; };
  const male = m.joints === 'tabs' ? 'tab' : 'magnet-N', female = m.joints === 'tabs' ? 'slot' : 'magnet-S';
  for (const k of along(rows)) { out.push({ x: cols * p, y: k * p, kind: male, edge: 'right' }); out.push({ x: 0, y: k * p, kind: female, edge: 'left' }); }
  for (const k of along(cols)) { out.push({ x: k * p, y: rows * p, kind: male, edge: 'bottom' }); out.push({ x: k * p, y: 0, kind: female, edge: 'top' }); }
  return out;
}

// -- optics -----------------------------------------------------------------------------------------------------------
/** How one LED lights the diffuser at distance r (mm) from the point over it, relative to the middle: a Lambert
 *  emitter at height H, E = 1 / (1 + (r/H)^2)^2, H from the free height and the sheet's own scattering. */
export function spotHeight(m) {
  const free = Math.max(0, m.diffuser_gap - LED_PACKAGES[m.led_package][2]), scatter = MATERIALS[m.diffuser_material].scatter * m.diffuser_sheet;
  return Math.max(0.25, Math.hypot(free, 1.5 * scatter));
}
const lambert = (r2, H2) => { const q = 1 + r2 / H2; return 1 / (q * q); };

/** The light on the diffuser over one cell, sampled s x s: per sample the weights of the LEDs of the cells around
 *  (dc, dr within +-reach). With a grid an LED lights only its own cell: what hits the walls comes back evenly.
 *  Normalised so that all LEDs at one colour give that colour times the light the sheet lets through, on average. */
export function diffusionKernel(m, s = 6) {
  const p = m.pitch, H2 = spotHeight(m) ** 2, transmit = MATERIALS[m.diffuser_material].transmit;
  const reach = m.grid ? 0 : Math.min(6, Math.ceil((3 * Math.sqrt(H2)) / p));
  const at = (k) => ((k + 0.5) / s) * p;
  let inside = 1;
  if (m.grid) {                       // the share of an LED's light that reaches its cell's opening without a wall
    const N = 24, h = (p - m.grid_wall) / 2; let a = 0;
    for (let i = 0; i < N; i++) for (let j = 0; j < N; j++) a += lambert(((i + 0.5) / N * 2 * h - h) ** 2 + ((j + 0.5) / N * 2 * h - h) ** 2, H2);
    inside = Math.min(1, (a * (2 * h / N) ** 2) / (Math.PI * H2));
  }
  const weights = [];
  for (let sy = 0; sy < s; sy++) for (let sx = 0; sx < s; sx++) {
    const w = [];
    for (let dr = -reach; dr <= reach; dr++) for (let dc = -reach; dc <= reach; dc++) {
      const x = at(sx) - p / 2 - dc * p, y = at(sy) - p / 2 - dr * p;
      w.push(lambert(x * x + y * y, H2));
    }
    weights.push(w);
  }
  if (m.grid) {                       // light that hit a wall, back evenly over the cell
    const mean = weights.reduce((a, w) => a + w[0], 0) / weights.length;
    const even = (WALL_WHITE * (1 - inside) / Math.max(inside, 1e-6)) * mean;
    for (const w of weights) w[0] += even;
  }
  const total = weights.reduce((a, w) => a + w.reduce((b, v) => b + v, 0), 0) / weights.length;
  const gain = (transmit * (m.grid ? inside + WALL_WHITE * (1 - inside) : 1)) / total;
  for (const w of weights) for (let i = 0; i < w.length; i++) w[i] *= gain;
  return { s, reach, weights, inside, gain };
}

/** Numbers that say how the diffuser looks: hotspots (min / max over a cell, all LEDs alike), crosstalk (share of one
 *  LED's light outside its own cell), how much light comes through, and the spot size. */
export function optics(m) {
  const H = spotHeight(m), k = diffusionKernel(m, 12), sums = k.weights.map((w) => w.reduce((a, b) => a + b, 0));
  const uniformity = Math.min(...sums) / Math.max(...sums);
  let crosstalk = 0;
  if (!m.grid) {                      // share of a lone LED's light that falls outside its cell
    const N = 40, h = m.pitch / 2, H2 = H * H; let a = 0;
    for (let i = 0; i < N; i++) for (let j = 0; j < N; j++) a += lambert(((i + 0.5) / N * 2 * h - h) ** 2 + ((j + 0.5) / N * 2 * h - h) ** 2, H2);
    crosstalk = Math.max(0, 1 - (a * (2 * h / N) ** 2) / (Math.PI * H2));
  }
  const through = MATERIALS[m.diffuser_material].transmit * (m.grid ? k.inside + WALL_WHITE * (1 - k.inside) : 1);
  return { spot_mm: Math.round(2 * H * Math.tan((HALF_ANGLE * Math.PI) / 180) * 10) / 10, uniformity: Math.round(uniformity * 100) / 100,
    crosstalk: Math.round(crosstalk * 100) / 100, through: Math.round(through * 100) / 100 };
}

/** The diffused picture of a matrix frame: an RGBA image of (cols * s) x (rows * s) pixels, LED (c, r) the colour
 *  rgb[3 * index] where index is its place in the chain (cells: [col, row] per LED in chain order). */
export function diffuse(kernel, cols, rows, cells, rgb, out = null) {
  const { s, reach, weights } = kernel, W = cols * s, img = out || new Uint8ClampedArray(W * rows * s * 4);
  const at = new Int32Array(cols * rows).fill(-1);
  cells.forEach(([c, r], i) => { at[r * cols + c] = i; });
  const span = 2 * reach + 1;
  for (let r = 0; r < rows; r++) for (let c = 0; c < cols; c++) for (let sy = 0; sy < s; sy++) for (let sx = 0; sx < s; sx++) {
    const w = weights[sy * s + sx]; let R = 0, G = 0, B = 0;
    for (let dr = -reach; dr <= reach; dr++) {
      const rr = r + dr; if (rr < 0 || rr >= rows) continue;
      for (let dc = -reach; dc <= reach; dc++) {
        const cc = c + dc; if (cc < 0 || cc >= cols) continue;
        const i = at[rr * cols + cc]; if (i < 0) continue;
        const k = w[(dr + reach) * span + dc + reach];
        R += rgb[3 * i] * k; G += rgb[3 * i + 1] * k; B += rgb[3 * i + 2] * k;
      }
    }
    const o = (((r * s + sy) * W) + c * s + sx) * 4;
    img[o] = 255 * Math.pow(Math.min(1, R / 255), 0.6); img[o + 1] = 255 * Math.pow(Math.min(1, G / 255), 0.6);
    img[o + 2] = 255 * Math.pow(Math.min(1, B / 255), 0.6); img[o + 3] = 255;
  }
  return img;
}

// -- checks -----------------------------------------------------------------------------------------------------------
/** Does the module go together? [{level: 'error'|'warn'|'ok', text}] for a module of cols x rows LEDs. */
export function checkModule(m, cols, rows) {
  const out = [], say = (level, text) => out.push({ level, text }), p = m.pitch;
  const { led, cap } = cellParts(m, 0, 0), inner = p - (m.grid ? m.grid_wall : 0);
  const [lx, ly] = LED_PACKAGES[m.led_package];
  if (Math.max(lx, ly) > p) say('error', `the ${m.led_package} LED (${lx} mm) is wider than the pitch (${p} mm)`);
  if (m.grid && Math.max(lx, ly) + 2 * m.clearance > inner) say('error', `the LED does not fit between the grid walls: ${Math.max(lx, ly)} + 2 × ${m.clearance} mm clearance > ${round(inner)} mm`);
  if (cap) {
    if (cap.side === 'front' && overlap(cap, led)) say('error', 'the capacitor overlaps the LED: move it (cap x / cap y)');
    if (cap.x0 < 0 || cap.y0 < 0 || cap.x1 > p || cap.y1 > p) say('warn', 'the capacitor reaches into the next cell');
    if (cap.side === 'front' && cap.h > led.h) say('warn', `the capacitor (${cap.h} mm) is taller than the LED (${led.h} mm): it shades part of the cell`);
    else if (cap.side === 'front') say('ok', `capacitors are lower than the LED tops (${cap.h} < ${led.h} mm): no shadow`);
    else say('ok', `capacitors on the back: leave ${round(cap.h + m.clearance)} mm under the panel (standoffs)`);
  }
  if (m.diffuser) {
    const tallest = Math.max(led.h, cap && cap.side === 'front' ? cap.h : 0);
    if (m.diffuser_gap < tallest + m.clearance) say('error', `the diffuser gap (${m.diffuser_gap} mm) is lower than the parts under it (${round(tallest + m.clearance)} mm with clearance)`);
  }
  const notches = wallNotches(m);
  for (const n of notches) {
    const left = (m.diffuser ? m.diffuser_gap : Infinity) - n.height;
    say(left < 1 ? 'warn' : 'ok', `the ${n.wall} wall of each cell needs a notch ${round(n.to - n.from)} mm wide, ${n.height} mm high over the capacitor` +
      (left < 1 ? ` (only ${round(left)} mm of wall left above it)` : ''));
  }
  if (m.grid && cap && cap.side === 'front' && !notches.length) say('ok', 'the capacitors sit inside the cells: the walls need no notches');
  // The joint posts must clear the LEDs and the capacitors of the cells around them (the cells repeat across seams).
  const joints = jointPoints(m, cols, rows), r = m.boss / 2;
  if (m.joints !== 'none') {
    let hits = 0;
    for (const j of joints) {
      for (let dc = -1; dc <= 0; dc++) for (let dr = -1; dr <= 0; dr++) {
        const { led: L2, cap: C2 } = cellParts(m, Math.round(j.x / p) + dc, Math.round(j.y / p) + dr);
        if (circleRect(j.x, j.y, r + m.clearance, L2) || (C2 && C2.side === 'front' && circleRect(j.x, j.y, r + m.clearance, C2))) hits++;
      }
    }
    const room = Math.SQRT2 * (p - Math.max(lx, ly)) / 2 - m.clearance;
    if (hits) say('error', `${m.joints} posts (Ø ${m.boss} mm) hit LEDs or capacitors: at most Ø ${round(2 * room)} mm fits between the LEDs here`);
    else say('ok', `${joints.length} ${m.joints === 'screws' ? 'screw post' : m.joints === 'tabs' ? 'tab / slot post' : 'magnet post'}${joints.length === 1 ? '' : 's'} per module, clear of LEDs and capacitors`);
    if (m.hole > 0 && m.boss - m.hole < 1) say('warn', `only ${round((m.boss - m.hole) / 2)} mm of post around the ${m.joints === 'magnets' ? 'magnet' : 'hole'}`);
  }
  return out;
}
const round = (v) => Math.round(v * 100) / 100;

/** The joints between the modules of a panel set (panels_x x panels_y of cols x rows): one entry per mated pair. */
export function seams(m, wiring) {
  if (m.joints !== 'tabs' && m.joints !== 'magnets') return [];
  const pts = jointPoints(m, wiring.cols, wiring.rows), out = [];
  for (let y = 0; y < wiring.panels_y; y++) for (let x = 0; x < wiring.panels_x; x++) {
    const W = wiring.cols * m.pitch, Hh = wiring.rows * m.pitch, ox = x * W, oy = y * Hh;
    for (const j of pts) {
      if (j.edge === 'right' && x + 1 < wiring.panels_x) out.push({ a: `${x},${y}`, b: `${x + 1},${y}`, x: ox + j.x, y: oy + j.y, kind: m.joints });
      if (j.edge === 'bottom' && y + 1 < wiring.panels_y) out.push({ a: `${x},${y}`, b: `${x},${y + 1}`, x: ox + j.x, y: oy + j.y, kind: m.joints });
    }
  }
  return out;
}

// -- 3-D --------------------------------------------------------------------------------------------------------------
/** A matrix part (as matrixPart() of ledfx.js made it) with the mechanics its node's settings give: pitch, capacitors,
 *  grid, joints and diffuser. Other parts, and matrices whose settings say nothing about mechanics, come back as they are. */
export function mechPart(part, settings) {
  if (!part?.chain) return part;
  const own = shapePitch(part, 8), m = mechOf(settings, own);
  if (!m) return part;
  const grid = layoutFromShape(part);
  if (grid.kind !== 'matrix') return part;
  const wiring = part.wiring || grid.wiring || normWiring({ cols: grid.cols, rows: grid.rows });
  const k = m.pitch / own, scale = (q) => ({ ...q, s: [q.s[0] * k, q.s[1], q.s[2] * k], p: [q.p[0] * k, q.p[1], q.p[2] * k] });
  const leds = part.shape.filter((q) => Number.isInteger(q.px)).map((q) => ({ ...q, p: [q.p[0] * k, q.p[1], q.p[2] * k], s: [...LED_PACKAGES[m.led_package].slice(0, 1), q.s[1], LED_PACKAGES[m.led_package][1]] }));
  const boards = part.shape.filter((q) => !Number.isInteger(q.px)).map(scale);
  const board = boards.find((q) => q.t === 'box') || { s: [0, 1.6, 0], p: [0, 0.8, 0] };
  const { add, lights } = mechShape(m, { ...wiring, panels_x: wiring.panels_x || 1, panels_y: wiring.panels_y || 1 }, leds, board);
  return { ...part, shape: [...boards, ...add, ...lights], size_mm: [(part.size_mm?.[0] ?? 0) * k, part.size_mm?.[1] ?? 3, (part.size_mm?.[2] ?? 0) * k], mech: m };
}

/** The primitives (render3d boxes / cylinders, millimetres, y up) the mechanics add to a matrix part of panels_x x
 *  panels_y modules of cols x rows, centred like matrixPart(): capacitors, grid walls, joint posts and tabs, and the
 *  diffuser. With a diffuser the LED primitives move up to the sheet and take the size of the lit area (a cell with
 *  a grid, the pitch without): the chain's frames light the diffuser. `board` is the PCB's box primitive. */
export function mechShape(m, wiring, leds, board) {
  const p = m.pitch, cols = wiring.cols * wiring.panels_x, rows = wiring.rows * wiring.panels_y;
  const x0 = -(cols * p) / 2, z0 = -(rows * p) / 2, top = board.p[1] + board.s[1] / 2, bottom = board.p[1] - board.s[1] / 2;
  const add = [], X = (x) => x0 + x, Z = (y) => z0 + y;
  if (m.caps !== 'none') {
    for (let r = 0; r < rows; r++) for (let c = 0; c < cols; c++) {
      const { cap } = cellParts(m, c % wiring.cols, r % wiring.rows), ox = Math.floor(c / wiring.cols) * wiring.cols * p, oy = Math.floor(r / wiring.rows) * wiring.rows * p;
      const y = cap.side === 'front' ? top + cap.h / 2 : bottom - cap.h / 2;
      add.push({ t: 'box', s: [cap.x1 - cap.x0, cap.h, cap.y1 - cap.y0], p: [X(ox + (cap.x0 + cap.x1) / 2), y, Z(oy + (cap.y0 + cap.y1) / 2)], c: '#b8946a' });
    }
  }
  const height = m.diffuser ? m.diffuser_gap : Math.max(4, LED_PACKAGES[m.led_package][2] + 2);
  if (m.grid) {                       // one box per grid line; the notches are in the .scad export
    for (let i = 0; i <= cols; i++) add.push({ t: 'box', s: [i % cols ? m.grid_wall : m.grid_wall / 2, height, rows * p], p: [X(i * p) + (i === 0 ? m.grid_wall / 4 : i === cols ? -m.grid_wall / 4 : 0), top + height / 2, 0], c: '#e6e4df' });
    for (let j = 0; j <= rows; j++) add.push({ t: 'box', s: [cols * p, height, j % rows ? m.grid_wall : m.grid_wall / 2], p: [0, top + height / 2, Z(j * p) + (j === 0 ? m.grid_wall / 4 : j === rows ? -m.grid_wall / 4 : 0)], c: '#e6e4df' });
  }
  for (let py = 0; py < wiring.panels_y; py++) for (let px = 0; px < wiring.panels_x; px++) {
    const ox = px * wiring.cols * p, oy = py * wiring.rows * p;
    for (const j of jointPoints(m, wiring.cols, wiring.rows)) {
      const colour = j.kind === 'screw' ? '#9aa3ad' : j.kind.startsWith('magnet') ? (j.kind.endsWith('N') ? '#c0392b' : '#2e6fb5') : '#d0c8a0';
      add.push({ t: 'cyl', s: [m.boss, height, m.boss], p: [X(ox + j.x), top + height / 2, Z(oy + j.y)], c: colour });
      if (j.kind === 'tab') {         // the tab sticks out of the edge into the next module's slot
        const out = m.boss / 2, [dx, dz] = j.edge === 'right' ? [out / 2 + m.boss / 2, 0] : [0, out / 2 + m.boss / 2];
        add.push({ t: 'box', s: [j.edge === 'right' ? out : m.boss * 0.6, height * 0.5, j.edge === 'right' ? m.boss * 0.6 : out], p: [X(ox + j.x) + dx, top + height / 2, Z(oy + j.y) + dz], c: colour });
      }
    }
  }
  let lights = leds;
  if (m.diffuser) {
    const y = top + m.diffuser_gap + m.diffuser_sheet / 2, size = m.grid ? p - m.grid_wall : p;
    lights = leds.map((led) => ({ ...led, s: [size, m.diffuser_sheet, size], p: [led.p[0], y, led.p[2]], c: '#f4f2ee', e: true }));
  }
  return { add, lights, height: top + (m.diffuser ? m.diffuser_gap + m.diffuser_sheet : height) };
}

// -- export -----------------------------------------------------------------------------------------------------------
/** One module as an OpenSCAD file: the grid with its notches over the capacitors and its joint posts (holes, tabs,
 *  slots, magnet pockets), the diffuser sheet, and the panel with its LEDs and capacitors as a see-through reference.
 *  Every module of a panel set is the same part. */
export function moduleScad(m, cols, rows, title = 'LED matrix module') {
  const p = m.pitch, f = (v) => String(round(v)), notches = wallNotches(m), joints = jointPoints(m, cols, rows);
  const [lx, ly, lh] = LED_PACKAGES[m.led_package], H = m.diffuser ? m.diffuser_gap : Math.max(4, lh + 2), w = m.grid_wall;
  const L = [];
  L.push(`// ${title}: ${cols} x ${rows} LEDs at ${f(p)} mm, made by the embeddyn Lab (LEDs workspace).`);
  L.push(`// Modules of the same size line up edge to edge: their half walls make one wall and the pitch runs on across the seam.`);
  L.push(`// Parts: grid() to print, diffuser() to cut, board() a reference only. Units: mm; the grid stands on the panel (z = 0).`);
  L.push('$fn = 32;');
  L.push(`pitch = ${f(p)}; cols = ${cols}; rows = ${rows}; wall = ${f(w)}; height = ${f(H)}; sheet = ${f(m.diffuser_sheet)};`);
  L.push(`boss = ${f(m.boss)}; hole = ${f(m.hole)}; clearance = ${f(m.clearance)};`);
  L.push('');
  L.push('module grid() {');
  L.push('  difference() {');
  L.push('    union() {');
  if (m.grid) {
    L.push('      for (i = [0 : cols]) translate([max(0, min(i * pitch - wall / 2, cols * pitch - wall / 2)), 0, 0]) cube([(i == 0 || i == cols) ? wall / 2 : wall, rows * pitch, height]);');
    L.push('      for (j = [0 : rows]) translate([0, max(0, min(j * pitch - wall / 2, rows * pitch - wall / 2)), 0]) cube([cols * pitch, (j == 0 || j == rows) ? wall / 2 : wall, height]);');
  } else {
    L.push('      difference() { cube([cols * pitch, rows * pitch, height]); translate([wall, wall, -1]) cube([cols * pitch - 2 * wall, rows * pitch - 2 * wall, height + 2]); }   // a frame only');
  }
  for (const j of joints) {
    const half = j.edge ? ` // ${j.kind}, ${j.edge} edge (the other half is on the next module)` : ' // screw post';
    L.push(`      intersection() { translate([${f(j.x)}, ${f(j.y)}, 0]) cylinder(d = boss, h = height); cube([cols * pitch, rows * pitch, height]); }${half}`);
    if (j.kind === 'tab') {
      const [sx, sy, tx, ty] = j.edge === 'right' ? [m.boss / 2, m.boss * 0.6, j.x, j.y - m.boss * 0.3] : [m.boss * 0.6, m.boss / 2, j.x - m.boss * 0.3, j.y];
      L.push(`      translate([${f(tx)}, ${f(ty)}, ${f(H / 4)}]) cube([${f(sx)}, ${f(sy)}, ${f(H / 2)}]);  // tab`);
    }
  }
  L.push('    }');
  if (m.grid && notches.length) {
    L.push('    // notches over the capacitors, the same in every cell');
    for (const n of notches) {
      const vertical = n.wall === 'left' || n.wall === 'right', at = n.wall === 'left' || n.wall === 'top' ? 0 : p;
      const [tx, ty, sx, sy] = vertical ? [`c * pitch + ${f(at)} - wall`, `r * pitch + ${f(n.from)}`, '2 * wall', f(n.to - n.from)]
        : [`c * pitch + ${f(n.from)}`, `r * pitch + ${f(at)} - wall`, f(n.to - n.from), '2 * wall'];
      L.push(`    for (c = [0 : cols - 1], r = [0 : rows - 1]) translate([${tx}, ${ty}, -1]) cube([${sx}, ${sy}, ${f(n.height + 1)}]);  // ${n.wall} wall`);
    }
  }
  for (const j of joints) {
    if (j.kind === 'screw' && m.hole > 0) L.push(`    translate([${f(j.x)}, ${f(j.y)}, -1]) cylinder(d = hole, h = height + 2);  // screw`);
    if (j.kind.startsWith('magnet') && m.hole > 0) {
      const [rx, ry] = j.edge === 'right' ? [0, -90] : j.edge === 'left' ? [0, 90] : j.edge === 'bottom' ? [90, 0] : [-90, 0];   // into the post
      L.push(`    translate([${f(j.x)}, ${f(j.y)}, height / 2]) rotate([${rx}, ${ry}, 0]) cylinder(d = hole + clearance, h = ${f(m.boss / 2 + 0.01)});  // ${j.kind} pocket`);
    }
    if (j.kind === 'slot') {
      const [sx, sy, tx, ty] = j.edge === 'left' ? [m.boss / 2 + m.clearance, m.boss * 0.6 + 2 * m.clearance, -0.01, j.y - m.boss * 0.3 - m.clearance] : [m.boss * 0.6 + 2 * m.clearance, m.boss / 2 + m.clearance, j.x - m.boss * 0.3 - m.clearance, -0.01];
      L.push(`    translate([${f(tx)}, ${f(ty)}, ${f(H / 4 - m.clearance)}]) cube([${f(sx)}, ${f(sy)}, ${f(H / 2 + 2 * m.clearance)}]);  // slot`);
    }
  }
  L.push('  }');
  L.push('}');
  L.push('');
  L.push(`module diffuser() { translate([0, 0, height]) cube([cols * pitch, rows * pitch, sheet]); }  // ${MATERIALS[m.diffuser_material].label}`);
  L.push('');
  L.push('module board() {');
  L.push('  translate([0, 0, -1.6]) cube([cols * pitch, rows * pitch, 1.6]);');
  L.push(`  for (c = [0 : cols - 1], r = [0 : rows - 1]) translate([(c + 0.5) * pitch - ${f(lx / 2)}, (r + 0.5) * pitch - ${f(ly / 2)}, 0]) cube([${f(lx)}, ${f(ly)}, ${f(lh)}]);  // ${m.led_package} LED`);
  if (m.caps !== 'none') {
    const { cap } = cellParts(m, 0, 0), z = cap.side === 'front' ? '0' : `-1.6 - ${f(cap.h)}`;
    L.push(`  for (c = [0 : cols - 1], r = [0 : rows - 1]) translate([c * pitch + ${f(cap.x0)}, r * pitch + ${f(cap.y0)}, ${z}]) cube([${f(cap.x1 - cap.x0)}, ${f(cap.y1 - cap.y0)}, ${f(cap.h)}]);  // ${m.caps} capacitor`);
  }
  L.push('}');
  L.push('');
  L.push('grid();');
  if (m.diffuser) L.push('%diffuser();');
  L.push('%board();');
  return `${L.join('\n')}\n`;
}
