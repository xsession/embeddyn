// The breadboard in 3-D, to build on and to watch while it runs: the same board document as the flat view. Parts, jumpers
// and the modules behind the board are drawn by parts3d.js; a click or a drag goes as a hit on a part, a wire or a hole to
// the editor in breadboard.js, which both views share. Beside the board stand the bench instruments (`bench`) and Arduino
// catalog parts (`props: [{component, x, z, yaw}]`), in millimetres from the board's centre, saved with the layout.
// livebench.js keeps the circuit running; here it becomes light, colours, moving charge and smoke.
import { RY, T, apply, chain, dot, loadShapes, mul, orbit, paint, patternFor, primBodies, rgb, shapes, sub } from './render3d.js';
import * as P3 from './parts3d.js';
import * as live from './livebench.js';
import { state } from './store.js';

const MM = 0.001, BOARD_H = 8.5, DESK = -BOARD_H;      // the board's top is y = 0
const PITCH = 2.54;
export const camera = { yaw: 0, pitch: 0.92, dist: 0.2, target: [0, 0, 0] };
let host = null, canvas = null, on = false, picture = null, drawn = [], act = null, hover = null, wanted = false, seen = null;
let mode = 'normal';                                      // normal | voltage | current | logic

const $ = (id) => document.getElementById(id);
const { bench } = live;

function geometry() {
  const mmPerUnit = PITCH / host.P, columns = host.columns(), cx = ((columns + 3) * host.P) / 2, cz = 9 * host.P;
  return { columns, length: (columns + 2) * PITCH, width: 18 * PITCH + 9,
    mm: (pt) => [(pt.x - cx) * mmPerUnit, (pt.y - cz) * mmPerUnit], units: (x, z) => ({ x: x / mmPerUnit + cx, y: z / mmPerUnit + cz }) };
}

// -- the board itself: its top is a picture, so that 800 holes cost nothing ---------------------------------------------------
let top = null;
function boardTop(geo, name) {
  const key = `${geo.columns}|${name}`;
  if (top?.key === key) return top;
  const k = 15, halves = [];
  for (const side of [-1, 1]) {
    const z0 = side < 0 ? -geo.width / 2 : 1.6, z1 = side < 0 ? -1.6 : geo.width / 2, c = document.createElement('canvas');
    c.width = Math.round(geo.length * k); c.height = Math.round((z1 - z0) * k);
    const ctx = c.getContext('2d'), X = (x) => (x + geo.length / 2) * k, Z = (z) => (z - z0) * k;
    ctx.fillStyle = '#eeede7'; ctx.fillRect(0, 0, c.width, c.height);
    ctx.fillStyle = '#e4e2da'; ctx.fillRect(0, Z(side * 16) - k * 0.25, c.width, k * 0.5);                            // the joint to the power rail
    for (const [z, colour] of [[side * 23.6, '#2a62c4'], [side * 16.9, '#d0312b']]) { ctx.fillStyle = colour; ctx.fillRect(X(-geo.length / 2 + 4), Z(z) - k * 0.2, (geo.length - 8) * k, k * 0.4); }
    for (let col = 1; col <= geo.columns; col++) for (const row of [...(side < 0 ? 'abcde' : 'fghij'), ...(side < 0 ? ['tn', 'tp'] : ['bp', 'bn'])]) {
      if (row.length === 2 && col % 6 === 0) continue;
      const [x, z] = geo.mm(host.holeXY(`${row}${col}`)), px = X(x), pz = Z(z), s = 1.15 * k, d = 0.62 * k;
      const ring = ctx.createLinearGradient(px, pz - s / 2, px, pz + s / 2); ring.addColorStop(0, '#b9b6ab'); ring.addColorStop(1, '#fbfaf6');
      ctx.fillStyle = ring; ctx.fillRect(px - s / 2, pz - s / 2, s, s);
      ctx.fillStyle = '#17171a'; ctx.fillRect(px - d / 2 - 1, pz - d / 2 - 1, d + 2, d + 2);
      ctx.fillStyle = '#5d5a52'; ctx.fillRect(px - d / 2 - 1, pz + d / 2 - 1, d + 2, 2);
    }
    ctx.textAlign = 'center'; ctx.textBaseline = 'middle'; ctx.fillStyle = '#77746b'; ctx.font = `${1.45 * k}px Arial, sans-serif`;
    for (let col = 1; col <= geo.columns; col++) if (col === 1 || col % 5 === 0) ctx.fillText(String(col), X(geo.mm(host.holeXY(`a${col}`))[0]), Z(side * 15));
    for (const row of side < 0 ? 'abcde' : 'fghij') for (const col of [1, geo.columns]) { const [x, z] = geo.mm(host.holeXY(`${row}${col}`)); ctx.fillText(row, X(x + (col === 1 ? -2.5 : 2.5)), Z(z)); }
    ctx.font = `bold ${2.6 * k}px Arial, sans-serif`;
    for (const [row, sign, colour] of [[side < 0 ? 'tp' : 'bp', '+', '#d0312b'], [side < 0 ? 'tn' : 'bn', '−', '#2a62c4']]) for (const col of [1, geo.columns]) {
      const [x, z] = geo.mm(host.holeXY(`${row}${col === 1 ? 1 : geo.columns}`) || host.holeXY(`${row}1`)); ctx.fillStyle = colour; ctx.fillText(sign, X(x + (col === 1 ? -2.6 : 2.6)), Z(z)); }
    halves.push({ canvas: c, z0, z1 });
  }
  return (top = { key, halves });
}

function boardBodies(geo, out, labels, board) {
  const { halves } = boardTop(geo, board.name || ''), white = '#eeede7', f = P3.frame(out, 0, DESK, 0, 0, { under: true });
  for (const { z0, z1, canvas: texture } of halves) {
    f.box([geo.length, BOARD_H, z1 - z0], [0, 0, (z0 + z1) / 2], white, { bevel: 0.0005 });
    out.push({ quad: [[-geo.length / 2 + 0.4, z0 + 0.4], [geo.length / 2 - 0.4, z0 + 0.4], [geo.length / 2 - 0.4, z1 - 0.4], [-geo.length / 2 + 0.4, z1 - 0.4]].map(([x, z]) => [x * MM, 0.03 * MM, z * MM]), texture, lit: true, under: true });
  }
  f.box([geo.length - 0.6, BOARD_H - 2.6, 3.4], [0, 0, 0], '#d8d6cd');
  for (const z of [-12, 12]) f.box([1.6, 2.4, 4], [geo.length / 2 + 0.7, 2, z], white);
}

// -- colours of the running circuit ------------------------------------------------------------------------------------------------
const ramp = (t, stops) => { const x = Math.max(0, Math.min(1, t)) * (stops.length - 1), k = Math.min(stops.length - 2, Math.floor(x)), f = x - k; return stops[k].map((v, i) => Math.round(v + (stops[k + 1][i] - v) * f)); };
const VOLTS = [[38, 74, 190], [42, 160, 190], [70, 190, 90], [240, 200, 40], [226, 52, 36]];
const voltColour = (v) => ramp(Math.abs(v) / bench.top, VOLTS);

function wireColour(wire) {
  const v = bench.on && mode !== 'normal' ? live.voltsOf(host.bb.conn?.groupOfHole(wire.a)) : null;
  if (mode === 'voltage' && v) return voltColour(v[1]);
  if (mode === 'current' && bench.on) { const i = Math.abs(bench.wires.get(wire.id) || 0); return i < 1e-6 ? [92, 96, 104] : ramp((Math.log10(i) + 6) / 6, [[70, 110, 130], [80, 190, 160], [250, 200, 60], [240, 70, 40]]); }
  if (mode === 'logic' && v) return v[0] > bench.top * 0.6 ? [235, 60, 45] : v[0] < bench.top * 0.25 ? [52, 92, 200] : [150, 150, 150];
  return rgb(wire.color || '#1f6fd1');
}

/** Charge that moves along points (mm) with the current, in the direction of the current. */
function charges(points, amps, out) {
  const size = Math.abs(amps);
  if (size < 1e-6 || !points) return;
  const lengths = [0]; for (let k = 1; k < points.length; k++) lengths.push(lengths[k - 1] + Math.hypot(...sub(points[k], points[k - 1])));
  const total = lengths[lengths.length - 1], gap = 7, speed = 6 + 9 * Math.max(0, Math.log10(size / 1e-5));
  let at = ((bench.travel * speed * Math.sign(amps)) % gap + gap) % gap;
  const d = 1.7 + 0.3 * Math.max(0, Math.min(3, Math.log10(size / 1e-3)));
  for (let k = 1; at < total; at += gap) {
    while (k < lengths.length - 1 && lengths[k] < at) k++;
    const f = (at - lengths[k - 1]) / (lengths[k] - lengths[k - 1] || 1), p = points[k - 1].map((v, i) => v + (points[k][i] - v) * f);
    out.push(P3.ball(...p, d, [255, 214, 70], { emissive: true, glow: 0.22, ghost: true }));
  }
}

// -- parts and wires ---------------------------------------------------------------------------------------------------------------------
const CODE = (f) => { const p = f * 1e12; if (!(p > 0)) return ''; if (p < 100) return String(Math.round(p)); const e = Math.floor(Math.log10(p)) - 1; return `${Math.round(p / 10 ** e)}${e}`; };

/** What a part does now, for its model. */
function stateOf(part) {
  const number = host.resolve(part.value || part.spice?.value), now = { heat: bench.heat[part.id] || 0, failed: bench.failed[part.id], number };
  if (live.CONTROLS.has(part.type)) now.at = now.on = live.position(part);
  if (part.type === 'resistor' || part.type === 'inductor') now.bands = host.bands(part.type === 'inductor' && number ? number * 1e6 : number) || [];
  if (part.type === 'capacitor') now.code = CODE(number);
  if (part.type === 'electrolytic') now.label = host.engineering(number, 'F');
  if (part.type === 'led') { const i = host.ledCurrent(part); now.lit = i > 2e-5 ? Math.min(1, Math.sqrt(i / 0.015)) : 0; }
  if (part.type === 'seg7' && bench.on) now.currents = Object.fromEntries(part.pins.map((p) => [p.name, live.current(part, p.name) || 0]));
  if (part.type === 'motor') { const key = part.ref.toLowerCase(); now.speed = bench.inner[`${key}.w`] || 0; now.angle = bench.angle[key] || 0; }
  if (part.type === 'buzzer') { now.sound = !!live.buzzing[part.id]; now.phase = bench.travel * 2; }
  return now;
}

const lift = (bodies, from, y, x = 0, z = 0) => { for (const b of bodies.slice(from)) { if (b.quad) b.quad = b.quad.map((p) => [p[0] + x * MM, p[1] + y * MM, p[2] + z * MM]); else b.m = mul(T(x * MM, y * MM, z * MM), b.m); } };

function ring(x, z, colour, out, y = 0) {                   // a hole that is meant: a glowing frame around it
  const f = P3.frame(out, x, y, z, 0, { ghost: true });
  for (const [sx, sz, px, pz] of [[2.5, 0.35, 0, -1.1], [2.5, 0.35, 0, 1.1], [0.35, 2.5, -1.1, 0], [0.35, 2.5, 1.1, 0]]) f.box([sx, 0.25, sz], [px, 0.05, pz], colour, { emissive: true, glow: 0.7, bevel: 0 });
}

const puffs = [];
/** A soft cloud, thinner with every step, as a picture that faces the viewer. */
function puff(step) {
  if (!puffs[step]) {
    const c = puffs[step] = Object.assign(document.createElement('canvas'), { width: 64, height: 64 }), ctx = c.getContext('2d'), g = ctx.createRadialGradient(32, 32, 2, 32, 32, 31);
    for (const [at, a] of [[0, 0.5], [0.5, 0.26], [1, 0]]) g.addColorStop(at, `rgba(150,150,154,${(a * (1 - step / 8)).toFixed(3)})`);
    ctx.fillStyle = g; ctx.fillRect(0, 0, 64, 64);
  }
  return puffs[step];
}
function smoke(x, y, z, amount, out, seed) {
  const { yaw, pitch } = camera, right = [Math.cos(yaw), 0, -Math.sin(yaw)], down = [Math.sin(pitch) * Math.sin(yaw), -Math.cos(pitch), Math.sin(pitch) * Math.cos(yaw)];
  for (let k = 0; k < 12; k++) {
    const t = (bench.travel * 0.45 + k / 12 + Math.abs(seed) * 0.37) % 1, r = 3 + t * 11, step = Math.min(7, Math.floor(8 * (1 - amount * (1 - t))));
    const p = [x + Math.sin(k * 2.4 + t * 3) * t * 5, y + t * 36, z + Math.cos(k * 1.7 + t * 2) * t * 4], at = (a, b) => p.map((v, i) => (v + right[i] * a * r + down[i] * b * r) * MM);
    out.push({ quad: [at(-1, -1), at(1, -1), at(1, 1), at(-1, 1)], texture: puff(step), ghost: true });
  }
}

function jackOf(term, layout) { const [, id, pin] = term.split(':'); return layout.jacks[id]?.[pin]; }
const endOf = (hole, geo, layout) => { if (hole?.startsWith('m:')) { const p = jackOf(hole, layout); return p && { p, jack: true }; } const xy = host.holeXY(hole); if (!xy) return null; const [x, z] = geo.mm(xy); return { p: [x, 0, z] }; };

function wireBodies(wire, geo, out, layout, selected) {
  const a = endOf(wire.a, geo, layout), b = endOf(wire.b, geo, layout);
  if (!a || !b) return;
  const tag = { wire: wire.id }, colour = wireColour(wire), span = Math.hypot(b.p[0] - a.p[0], b.p[2] - a.p[2]);
  // each wire leans a little its own way, so that a row of them does not hide itself
  const n = [...wire.id].reduce((h, c) => (h * 31 + c.charCodeAt(0)) % 97, 7), side = ((n % 7) - 3) * Math.min(1.4, span * 0.05), high = Math.min(34, 4.5 + span * 0.26 + (n % 5) * 0.7);
  const from = [a.p[0], a.p[1] + (a.jack ? 0 : 5), a.p[2]], to = [b.p[0], b.p[1] + (b.jack ? 0 : 5), b.p[2]];
  let points;
  if (a.jack || b.jack) {                                   // out of a module towards the viewer, then over to the board
    const out1 = (e) => [e.p[0], e.p[1], e.p[2] + 7];
    points = P3.bent([...(a.jack ? [from, out1(a)] : [from]), ...P3.curve(a.jack ? out1(a) : from, b.jack ? out1(b) : to, high, side), ...(b.jack ? [out1(b), to] : [to])], 3, 3);
  } else points = P3.curve(from, to, high, side);
  const thick = selected ? 1.9 : 1.5;
  out.push(P3.wire(points, thick, selected ? colour.map((c) => Math.min(255, c + 50)) : colour, { ...tag, mat: 'gloss', ...(selected ? { emissive: true, glow: 0.25 } : {}) }));
  for (const [end, at] of [[a, wire.a], [b, wire.b]]) {
    if (end.jack) { out.push(P3.wire([end.p, [end.p[0], end.p[1], end.p[2] + 5]], 3.2, colour, { ...tag, mat: 'gloss' })); continue; }
    const f = P3.frame(out, end.p[0], 0, end.p[2], 0, { ...tag, end: at === wire.a ? 'a' : 'b' });
    f.box([2.2, 6, 2.2], [0, 0.5, 0], '#1a1b1e', { bevel: 0.0002 }); f.box([0.62, 3.5, 0.62], [0, -3, 0], '#c9a85a', { mat: 'metal' });
  }
  if (bench.on && mode === 'current') charges(points, bench.wires.get(wire.id) || 0, out);
}

/** Where everything behind and beside the board stands; a place that was dragged to is kept in `at`. */
function standing(board, geo) {
  const places = {}, behind = board.parts.filter((p) => p.module && !p.bench && !host.isMcu(p)), mcus = board.parts.filter((p) => p.module && host.isMcu(p));
  benchPlaces(board, geo, places);
  const widths = behind.map((p) => (p.type === 'battery' ? (/3AA/i.test(p.spice?.model || '') ? 54 : 26) : 68)), total = widths.reduce((a, w) => a + w, 0);
  let x = -Math.max(0, Math.min(total / 2, geo.length / 2));
  behind.forEach((p, k) => { places[p.id] = p.at || [x + widths[k] / 2, -geo.width / 2 - 34]; x += widths[k]; });
  board.parts.filter((p) => p.type === 'motor').forEach((p, k) => { places[p.id] = p.at || [geo.length / 2 + 32, -20 + k * 34]; });
  mcus.forEach((p) => { places[p.id] = mcus[0].at || [-geo.length / 2 - 50, 0]; });
  return { places, mcus, jacks: {} };
}

/** The schematic's other parts (gui/bench.py): MCU boards to the left of the board, the rest in rows in front of it. */
function benchPlaces(board, geo, places) {
  const parts = board.parts.filter((p) => p.bench), boards = parts.filter((p) => p.type === 'board'), rest = parts.filter((p) => p.type !== 'board');
  let z = -geo.width / 2;
  const left = -geo.length / 2 - (board.parts.some((p) => p.module && host.isMcu(p)) ? 130 : 40);    // beyond the Uno of a circuit's MCU inputs
  for (const p of boards) { const [w, d] = P3.benchSize(p); places[p.id] = p.at || [left - w / 2, z + d / 2]; z += d + 16; }
  const row = Math.max(geo.length, 240), stands = board.parts.some((p) => p.module && !p.bench && !host.isMcu(p));
  let x = -row / 2, y = -geo.width / 2 - (stands ? 90 : 30), deep = 0;     // behind the board (and what stands there)
  for (const p of rest) {
    const [w, d] = P3.benchSize(p);
    if (x + w > row / 2 && x > -row / 2) { x = -row / 2; y -= deep + 22; deep = 0; }
    places[p.id] = p.at || [x + w / 2, y - d / 2];
    x += w + 14; deep = Math.max(deep, d);
  }
}

function moduleLines(part) {
  const volts = host.resolve((part.value || '').replace(/^dc\s+/i, '')), amps = part.type.startsWith('current'), unit = amps ? 'A' : 'V';
  const i = bench.on ? live.current(part, part.pins[0].name) : null, pins = bench.parts[part.id];
  const set = part.type === 'generator' ? (part.value || '').replace(/\(.*/, '').toUpperCase() : volts === null ? '—' : host.engineering(volts, unit);
  if (!bench.on || !pins) return [set, part.type === 'generator' ? frequencyOf(part) : 'off'];
  return [host.engineering((pins[part.pins[0].name]?.v || 0) - (pins[part.pins[1].name]?.v || 0), 'V'), i === null ? '' : host.engineering(Math.abs(i) < 1e-7 ? 0 : -i, 'A')];
}
function frequencyOf(part) {
  const pulse = /pulse\s*\(([^)]*)\)/i.exec(part.value || ''), sine = /sin\s*\(([^)]*)\)/i.exec(part.value || '');
  const n = (pulse || sine)?.[1].trim().split(/[\s,]+/).map(host.resolve), f = pulse ? 1 / n[6] : sine ? n[2] : null;
  return Number.isFinite(f) && f ? host.engineering(f, 'Hz') : '';
}

// -- instruments on the desk ------------------------------------------------------------------------------------------------------------------
const METER = { w: 74, d: 128 }, SCOPE = { w: 150, h: 92, d: 46 };
/** Where an instrument stands: where it was dragged to, else the meter to the left and the scope to the right of what is there already. */
const meterAt = (geo, m) => m.at || [-geo.length / 2 - (host.bb.board.parts.some((p) => p.module && host.isMcu(p)) ? 150 : 64), geo.width / 2 - 14];
const scopeAt = (geo, s) => {
  if (s.at) return s.at;
  const { places } = standing(host.bb.board, geo);
  return [Math.max(geo.length / 2, ...host.bb.board.parts.filter((p) => p.module && places[p.id][1] < -geo.width / 2).map((p) => places[p.id][0] + (p.type === 'battery' ? 26 : 34))) + 6 + SCOPE.w / 2, -geo.width / 2 - 40];
};

function probeBodies(key, colour, start, hole, geo, out, layout, text) {
  const tag = { probe: key }, end = hole && endOf(hole, geo, layout), clamp = key === 'meter.red' && live.instruments().meter?.mode === 'amps';
  let tip = end?.p, rest = false;
  if (clamp) {                                              // around a jumper
    const wire = drawn.find((b) => b.wire && b.wire === live.instruments().meter.wire && b.points);
    if (wire) tip = wire.points[Math.floor(wire.points.length / 2)]; else tip = null;
  }
  if (act?.probe === key && act.point) tip = act.point;
  if (!tip) { tip = key.startsWith('meter') ? [start[0] + (colour === '#222326' ? 66 : 29), DESK + 3, start[2] - 36] : [start[0], DESK + 3, start[2] + 12]; rest = true; }
  const lean = rest ? [tip[0] + 2, tip[1] + 1, tip[2] + 34] : [tip[0] + 5, tip[1] + 34, tip[2] + 9], mid = [tip[0] + (lean[0] - tip[0]) * 0.3, tip[1] + (lean[1] - tip[1]) * 0.3, tip[2] + (lean[2] - tip[2]) * 0.3];
  out.push(P3.wire([tip, mid], 1, '#d6d9dd', { ...tag, mat: 'metal' }), P3.wire([mid, lean], 5, colour, { ...tag, mat: 'gloss', sides: 16 }),
    P3.wire(P3.curve(lean, start, rest ? 4 : 18, 6), 1.8, colour, { ...tag, mat: 'rubber' }));
  if (text) out.push({ label: text, p: [lean[0], lean[1] + 5, lean[2]] });
}

function meterBodies(meter, geo, out, layout) {
  const [x, z] = meterAt(geo, meter), f = P3.frame(out, x, DESK, z, 0, { item: 'meter' }), [value, unit, note] = live.readMeter() || [null, '', ''];
  f.box([METER.w, 24, METER.d], [0, 0, 0], '#e8b21c', { bevel: 0.005 }); f.box([METER.w - 9, 2, METER.d - 9], [0, 23, 0], '#2a2d32', { bevel: 0.002 });
  const text = value === null ? (meter.mode === 'beep' ? 'OL' : '----') : host.engineering(value, unit);
  f.face(P3.display([text, `${live.METER_MODES[meter.mode] || 'V DC'}  ${note}`], { w: 460, h: 200, color: '#101810', back: '#b9c9a8', first: 0.66 }), [0, 25.1, -38], [29, 0, 0], [0, 0, 14], { lit: false });
  const dial = P3.frame(out, x, DESK + 25, z + 10, 0, { item: 'meter', dial: true }), modes = Object.keys(live.METER_MODES), turn = (modes.indexOf(meter.mode) - 1.5) * 0.7;
  dial.round(34, 5, [0, 0, 0], '#17191c', { bevel: 0.001 }); dial.box([3, 1, 13], [Math.sin(turn) * 8.5, 5, -Math.cos(turn) * 8.5], '#f4f4f0', { turn: [0, -turn, 0] });
  modes.forEach((name, k) => { const a = (k - 1.5) * 0.7; f.face(P3.print([live.METER_MODES[name] === 'Continuity' ? 'BEEP' : live.METER_MODES[name]], 12, 5, { back: '#2a2d32', color: '#f0f0ea', size: 4, bold: true }), [Math.sin(a) * 26, 25.1, 10 - Math.cos(a) * 25], [6, 0, 0], [0, 0, 2.5]); });
  const jacks = { red: [x + 14, DESK + 26, z + 48], black: [x - 14, DESK + 26, z + 48] };
  for (const [name, colour] of [['red', '#c9251d'], ['black', '#222326']]) { const p = jacks[name]; f.round(9, 2.5, [p[0] - x, 24.5, 48], colour, { mat: 'gloss' }); if (!(meter.mode === 'amps' && name === 'black')) probeBodies(`meter.${name}`, colour, p, meter[name], geo, out, layout); }
  if (meter.mode === 'beep' && value === 0) f.round(6, 0.6, [24, 25, -18], '#54ff7a', { emissive: true, glow: 1.4, light: 0.4 });
}

function scopeBodies(scope, geo, out, layout) {
  const [x, z] = scopeAt(geo, scope), f = P3.frame(out, x, DESK, z, 0, { item: 'scope' }), { w, h, d } = SCOPE;
  f.box([w, h, d], [0, 3, 0], '#dfe2e4', { bevel: 0.003 }); f.box([w - 6, h - 6, 1], [0, 6, d / 2], '#30353b', { bevel: 0.0012 });
  for (const s of [-1, 1]) f.box([10, 3, 30], [s * 55, 0, 0], '#17191c');
  f.face(live.drawScope(host.engineering), [-17, 56, d / 2 + 0.7], [52, 0, 0], [0, -33.8, 0], { lit: false, fresh: true });
  const knob = (kx, ky, dd, colour) => { const b = f.round(dd, 6, [0, 0, 0], '#cfd3d6', { bevel: 0.0008 }); b.m = chain(f.base, T(kx, ky, d / 2 + 3), [1, 0, 0, 0, 0, 0, 1, 0, 0, -1, 0, 0, 0, 0, 0, 1]); b.m = mul(b.m, [dd, 0, 0, 0, 0, 6, 0, 0, 0, 0, dd, 0, 0, 0, 0, 1]); if (colour) f.box([dd * 0.5, 0.5, 0.4], [kx, ky + dd * 0.75, d / 2 + 0.6], colour); };
  knob(55, 80, 13); knob(55, 58, 10); live.CHANNELS.forEach((c, k) => knob(45 + (k % 2) * 18, 40 - Math.floor(k / 2) * 14, 7, c));
  live.CHANNELS.forEach((colour, k) => { const p = [x - 50 + k * 22, DESK + 12, z + d / 2 + 3]; f.box([8, 8, 2.4], [-50 + k * 22, 8, d / 2 + 1], '#b9bdc1', { mat: 'metal' }); if (k < (scope.channels || 2)) probeBodies(`scope.${k}`, colour, p, scope.ch?.[k], geo, out, layout); });
}

// -- the picture --------------------------------------------------------------------------------------------------------------------------------
function compose() {
  const board = host.bb.board, out = [], labels = [], geo = geometry(), layout = standing(board, geo), selected = host.bb.selection;
  seen = { geo, layout };
  boardBodies(geo, out, labels, board);
  if (layout.mcus.length) {
    const [x, z] = layout.places[layout.mcus[0].id], uno = shapes()?.['arduino-uno-r3'];
    const mark = out.length;
    if (uno) out.push(...primBodies(uno.shape, T(x * MM, DESK * MM, z * MM))); else P3.frame(out, x, DESK, z).box([68.6, 1.6, 53.4], [0, 0, 0], '#00878f');
    for (const b of out.slice(mark)) b.part = layout.mcus[0].id;
    let n = 0;
    for (const part of layout.mcus) { layout.jacks[part.id] = {}; for (const pin of part.pins) layout.jacks[part.id][pin.name] = [x + (pin.name === '-' ? 6 : 26 - 2.54 * n++), DESK + 11, z + (pin.name === '-' ? 24 : -24)]; }
    labels.push({ text: layout.mcus.map((p) => p.ref).join(', '), p: [x * MM, 0.03, z * MM] });
  }
  for (const part of board.parts) {
    if (!part.module || host.isMcu(part)) continue;
    const [x, z] = layout.places[part.id], chosen = selected?.type === 'part' && selected.id === part.id;
    const made = P3.moduleBodies(part, x, z, DESK, { lines: moduleLines(part), title: part.ref }, out, { part: part.id });
    layout.jacks[part.id] = made.jacks;
    labels.push({ text: part.ref, p: [x * MM, made.top * MM, z * MM], ...(chosen ? { color: 'rgba(40,110,230,.95)' } : {}) });
  }
  const moving = act?.drag?.kind === 'part' && act.drag.at ? act.drag : null;
  for (const part of board.parts) {
    if (part.module || !part.pins?.length) continue;
    let pts = part.pins.map((p) => host.holeXY(p.hole)).filter(Boolean).map(geo.mm);
    if (pts.length !== part.pins.length) continue;
    const now = stateOf(part), mark = out.length, chosen = selected?.type === 'part' && selected.id === part.id;
    if (part.type === 'motor') now.place = layout.places[part.id];
    const high = P3.partBodies(part, pts, now, out, { part: part.id });
    if (moving?.part.id === part.id) { const [x, z] = geo.mm(moving.at), [x0, z0] = geo.mm(moving.start); lift(out, mark, 7, x - x0, z - z0); pts = pts.map((p) => [p[0] + x - x0, p[1] + z - z0]); }
    const cx = pts.reduce((a, p) => a + p[0], 0) / pts.length, cz = pts.reduce((a, p) => a + p[1], 0) / pts.length, place = part.type === 'motor' ? now.place : [cx, cz];
    if (now.heat > 0.6 || now.failed) smoke(place[0], 6, place[1], now.failed ? Math.max(0, 0.9 - ((bench.travel - (burning[part.id] ??= bench.travel)) / 12)) : (now.heat - 0.6) * 2, out, cx); else delete burning[part.id];
    if (chosen || now.failed) for (const p of pts) ring(p[0], p[1], now.failed ? '#ff3b2f' : '#4aa3ff', out);
    if (bench.on && mode === 'current' && pts.length === 2 && part.type !== 'motor') charges([[pts[0][0], 0, pts[0][1]], [pts[0][0], 4, pts[0][1]], [pts[1][0], 4, pts[1][1]], [pts[1][0], 0, pts[1][1]]], live.current(part) || 0, out);
    if (bench.on && mode === 'logic') part.pins.forEach((pin, k) => { const v = live.voltsOf(host.bb.conn.pinGroup.get(`${part.id}|${pin.name}`)); if (v) { const hi = v[0] > bench.top * 0.6, lo = v[0] < bench.top * 0.25; out.push(P3.ball(pts[k][0], 2.2, pts[k][1], 1.9, hi ? '#ff3a2a' : lo ? '#2f6bff' : '#8a8f95', { emissive: hi || lo, glow: hi ? 1.2 : 0.5, ghost: true })); } });
    if (chosen || names || now.failed) labels.push({ text: host.label(part), p: [place[0] * MM, (high + 2) * MM, place[1] * MM], ...(now.failed ? { color: 'rgba(200,40,30,.95)' } : chosen ? { color: 'rgba(40,110,230,.95)' } : {}) });
  }
  for (const wire of board.wires || []) wireBodies(wire, geo, out, layout, selected?.type === 'wire' && selected.id === wire.id);
  (board.props || []).forEach((prop, index) => {
    const part = shapes()?.[prop.component];
    if (!part) return;
    const low = Math.min(0, ...part.shape.map((p) => p.p[1] - p.s[1] / 2)), mark = out.length;
    out.push(...primBodies(part.shape, chain(T(prop.x * MM, (DESK - low) * MM, prop.z * MM), RY(((prop.yaw || 0) * Math.PI) / 180)), part.panel ? { panel: part.panel, texture: patternFor(part.id, part.panel) } : {}));
    for (const b of out.slice(mark)) b.prop = index;
    labels.push({ text: part.model, p: [prop.x * MM, (part.size_mm[1] - BOARD_H + 8) * MM, prop.z * MM], ...(chosenProp === index ? { color: 'rgba(40,110,230,.95)' } : {}) });
  });
  const { meter, scope } = live.instruments();
  drawn = out;                                              // the clamp looks its jumper up here
  if (meter) meterBodies(meter, geo, out, layout);
  if (scope) scopeBodies(scope, geo, out, layout);
  // what the pointer means: the holes of the net under it, the holes a drag would take
  const ghost = host.ghost(), group = !act && hover?.group;
  if (group) for (const h of host.holesOf(group)) { const [x, z] = geo.mm(host.holeXY(h)); ring(x, z, '#ffb52e', out); }
  if (ghost) {
    for (const { hole, ok } of ghost.holes || []) { const xy = host.holeXY(hole); if (xy) { const [x, z] = geo.mm(xy); ring(x, z, ok ? '#3dff7c' : '#ff4a3a', out); } }
    if (ghost.from && act?.point) {
      const a = endOf(ghost.from, geo, layout), b = ghost.to && endOf(ghost.to, geo, layout);
      if (a) out.push(P3.wire(P3.curve([a.p[0], a.p[1] + 2, a.p[2]], b ? b.p : act.point, 12), 1.4, '#4aa3ff', { alpha: 0.75, ghost: true, mat: 'gloss' }));
    }
    if (ghost.text && act?.point) labels.push({ text: ghost.text, p: [act.point[0] * MM, 0.02, act.point[2] * MM] });
  }
  for (let k = out.length - 1; k >= 0; k--) if (out[k].label) { labels.push({ text: out[k].label, p: out[k].p.map((v) => v * MM) }); out.splice(k, 1); }
  return { out, labels };
}
const burning = {};
let names = false, chosenProp = null;

export function draw() { if (wanted) return; wanted = true; requestAnimationFrame(() => { wanted = false; drawNow(); }); }
export function drawNow() {
  if (!on || !canvas?.offsetParent) return;
  if (!shapes()) loadShapes().then(draw).catch(() => undefined);
  const { out, labels } = host.bb.board ? compose() : { out: [], labels: [] };
  picture = paint(canvas, camera, out, { sky: dark ? ['#0d0f13', '#14171c'] : ['#59616d', '#2c3138'], floor: { size: 0.9, tile: 0.02, y: DESK * MM, color: dark ? '#3a3f46' : '#4a5058' }, labels, room: dark ? 0.3 : 1 });
  if (!picture) return;
  const { ctx, width, height } = picture;
  if (!host.bb.board) { ctx.fillStyle = '#cfd6e0'; ctx.font = '14px system-ui'; ctx.fillText('Open a circuit to see its breadboard in 3-D.', 16, 28); return; }
  if (bench.on && mode === 'voltage') {                     // the scale of the colours
    const w = 180, x = 14, y = height - 26, g = ctx.createLinearGradient(x, 0, x + w, 0);
    VOLTS.forEach((c, k) => g.addColorStop(k / (VOLTS.length - 1), `rgb(${c})`)); ctx.fillStyle = g; ctx.fillRect(x, y, w, 9);
    ctx.fillStyle = '#e8edf2'; ctx.font = '11px system-ui'; ctx.fillText('0 V', x, y - 4); ctx.textAlign = 'right'; ctx.fillText(host.engineering(bench.top, 'V'), x + w, y - 4); ctx.textAlign = 'left';
  }
  if (bench.on) { ctx.fillStyle = 'rgba(232,237,242,.85)'; ctx.font = '12px ui-monospace, monospace'; ctx.textAlign = 'right'; ctx.fillText(`${bench.paused ? 'paused · ' : ''}${host.engineering(bench.time, 's')}${bench.real < 0.9 && !bench.paused ? ` · ${Math.round(bench.real * 100)} % of the wanted speed` : ''}`, width - 12, height - 14); ctx.textAlign = 'left'; }
}
let dark = false;
const daylight = new WeakMap();

// -- the pointer --------------------------------------------------------------------------------------------------------------------------------------
const bounds = new WeakMap();
const limits = (mesh) => { if (!bounds.has(mesh)) { const low = [1e9, 1e9, 1e9], high = [-1e9, -1e9, -1e9]; for (const v of mesh.v) for (let k = 0; k < 3; k++) { low[k] = Math.min(low[k], v[k]); high[k] = Math.max(high[k], v[k]); } bounds.set(mesh, [low, high]); } return bounds.get(mesh); };

/** How far along the ray a body is met, or null. Bent wires by their middle line, all else by its box. */
function meets(body, ray, slack) {
  if (body.points) {
    let best = null; const reach = ((body.width || 1) / 2 + slack) * MM;
    for (let k = 1; k < body.points.length; k++) {
      const a = apply(body.m, body.points[k - 1].map((v) => v * MM)), b = apply(body.m, body.points[k].map((v) => v * MM)), u = sub(b, a), w = sub(a, ray.from);
      const uu = dot(u, u), ud = dot(u, ray.along), wu = dot(w, u), wd = dot(w, ray.along), n = uu - ud * ud || 1e-12, s = Math.max(0, Math.min(1, (ud * wd - wu) / n)), p = a.map((v, i) => v + u[i] * s), t = dot(sub(p, ray.from), ray.along);
      if (t > 0 && Math.hypot(...sub(p, ray.from.map((v, i) => v + ray.along[i] * t))) < reach && (best === null || t < best)) best = t;
    }
    return best;
  }
  const m = body.m, [low, high] = limits(body.mesh), d = sub(ray.from, [m[12], m[13], m[14]]);
  let near = 0, far = Infinity;
  for (let k = 0; k < 3; k++) {
    const axis = [m[4 * k], m[4 * k + 1], m[4 * k + 2]], s2 = dot(axis, axis); if (s2 < 1e-18) return null;
    const o = dot(d, axis) / s2, v = dot(ray.along, axis) / s2;
    if (Math.abs(v) < 1e-9) { if (o < low[k] || o > high[k]) return null; continue; }
    const t0 = (low[k] - o) / v, t1 = (high[k] - o) / v; near = Math.max(near, Math.min(t0, t1)); far = Math.min(far, Math.max(t0, t1));
  }
  return near <= far ? near : null;
}

const onPlane = (ray, y) => { const t = (y * MM - ray.from[1]) / ray.along[1]; return t > 0 ? [0, 1, 2].map((k) => (ray.from[k] + ray.along[k] * t) / MM) : null; };
function aim(event) {
  if (!picture || !seen) return null;
  const r = canvas.getBoundingClientRect(), ray = picture.ray(event.clientX - r.left, event.clientY - r.top);
  let best = Infinity, body = null, beside = false;
  for (const slack of [0.05, 0.9]) for (const b of body ? [] : drawn) {        // first what is under the pointer, then a thin thing beside it
    if (slack > 0.1 && !b.points) continue;
    if (b.quad || b.ghost || !(b.part !== undefined || b.wire || b.item || b.probe || b.prop !== undefined)) continue;
    const t = meets(b, ray, slack);
    if (t !== null && t < best - 1e-6) { best = t; body = b; beside = slack > 0.1; }
  }
  const surface = onPlane(ray, 0), desk = onPlane(ray, DESK), { geo } = seen;
  const board = surface && Math.abs(surface[0]) < geo.length / 2 && Math.abs(surface[2]) < geo.width / 2 ? surface : null;
  const hole = board && host.holeAt(...Object.values(geo.units(board[0], board[2])));
  if (beside && hole) body = null;
  if (body && surface) { const t = dot(sub(surface.map((v) => v * MM), ray.from), ray.along); if (board && t < best) body = null; }
  return { ray, body, hole, board, surface, desk, world: surface ? geo.units(surface[0], surface[2]) : { x: 0, y: 0 } };
}

/** A hit of the 3-D picture as the editor takes it. */
function hitOf(spot) {
  const b = spot.body, hit = { hole: spot.hole };
  if (b?.terminal) hit.term = b.terminal;
  else if (b?.wire) { hit.wireId = b.wire; if (b.end) hit.handle = `wire|${b.wire}|${b.end}`; }
  else if (b?.part !== undefined) {
    hit.partId = b.part;
    const part = host.bb.board.parts.find((p) => p.id === b.part), pin = spot.hole && b.points && part?.pins.find((p) => p.hole === spot.hole);
    if (pin) hit.handle = `pin|${part.id}|${pin.name}`;       // the foot of a leg: bend it to another hole
  }
  return hit;
}
const shown = (event) => { const r = canvas.getBoundingClientRect(); return [event.clientX - r.left, event.clientY - r.top]; };

function nearestTerm(event) {                                // the terminal of a module under the pointer
  if (!picture) return null;
  const [x, y] = shown(event); let best = 16, term = null;
  for (const [id, jacks] of Object.entries(seen.layout.jacks)) for (const [pin, p] of Object.entries(jacks)) { const q = picture.project(p.map((v) => v * MM)), d = Math.hypot(q.x - x, q.y - y); if (d < best) { best = d; term = `m:${id}:${pin}`; } }
  return term;
}

function onDown(event) {
  if (!host.bb.board || event.button !== 0 || event.shiftKey) return;        // the rest is the camera's
  canvas.focus();
  const spot = aim(event);
  if (!spot) return;
  const b = spot.body, part = b?.part !== undefined && host.bb.board.parts.find((p) => p.id === b.part), take = (what) => { act = what; event.preventDefault(); event.stopImmediatePropagation(); draw(); };
  chosenProp = null;
  if (b?.control && live.CONTROLS.has(part.type)) {
    host.select({ type: 'part', id: part.id });
    if (part.type === 'potentiometer') return take({ knob: part, from: live.position(part), x: event.clientX, y: event.clientY });
    if (part.type === 'slide_switch') { live.control(part, live.position(part) ? 0 : 1); return take({ nothing: true }); }
    live.control(part, 1); return take({ button: part });
  }
  if (b?.dial) { const modes = Object.keys(live.METER_MODES), { meter } = live.instruments(); meter.mode = modes[(modes.indexOf(meter.mode) + 1) % modes.length]; host.dirty(); return take({ nothing: true }); }
  if (b?.probe) return take({ probe: b.probe, point: null });
  if (b?.item) { const it = live.instruments()[b.item], at = (b.item === 'meter' ? meterAt : scopeAt)(seen.geo, it); return take({ stand: it, at, start: spot.desk }); }
  if (b?.prop !== undefined) { chosenProp = b.prop; const prop = host.bb.board.props[b.prop]; host.select(null); return take({ prop, at: [prop.x, prop.z], start: spot.desk }); }
  const term = b?.part !== undefined && part?.module && nearestTerm(event);
  if (part && (part.module || (part.type === 'motor' && !spot.board)) && !term) { host.select({ type: 'part', id: part.id }); const key = host.isMcu(part) ? seen.layout.mcus[0] : part; return take({ stand: key, at: seen.layout.places[part.id], start: spot.desk }); }
  const hit = hitOf(spot);
  if (term) hit.term = term;
  if (!b && !spot.hole) { host.select(null); return; }       // the empty desk turns the view
  const drag = host.press(hit, spot.world);
  take({ drag, point: spot.surface });
}

function onMove(event) {
  if (!on) return;
  if (!act) {
    if (event.target !== canvas || event.buttons) return;
    const spot = aim(event); if (!spot) return;
    const term = spot.body?.part !== undefined && nearestTerm(event), group = term ? host.bb.conn.groupOfHole(term) : host.groupOf(hitOf(spot));
    canvas.style.cursor = spot.body?.control || spot.body?.dial ? 'pointer' : spot.body ? 'move' : spot.hole ? 'crosshair' : 'grab';
    host.tip(event, group, spot.body?.part !== undefined && !group ? spot.body.part : null);
    if (group !== hover?.group) { hover = group ? { group } : null; draw(); }
    return;
  }
  host.tip(event, null);
  if (act.knob) { live.control(act.knob, act.from + (event.clientX - act.x - (event.clientY - act.y)) / 160); return; }
  const spot = aim(event);
  if (!spot) return;
  if (act.probe) { act.point = spot.surface; act.hole = spot.hole || nearestTerm(event); act.wire = spot.body?.wire; host.setGhost(act.hole ? { holes: [{ hole: act.hole, ok: true }] } : null); }
  else if ((act.stand || act.prop) && act.start && spot.desk) {
    const at = [act.at[0] + spot.desk[0] - act.start[0], act.at[1] + spot.desk[2] - act.start[2]].map((v) => Math.round(v));
    if (!act.moved && Math.hypot(at[0] - act.at[0], at[1] - act.at[1]) < 2) return;
    if (!act.moved) { host.snapshot(); act.moved = true; }
    if (act.prop) { act.prop.x = at[0]; act.prop.z = at[1]; } else act.stand.at = at;
  } else if (act.drag) { act.point = spot.surface; act.drag.at = spot.world; host.move(spot.world, act.drag.kind === 'pin' ? null : nearestTerm(event)); }
  draw();
}

function onUp() {
  if (!act) return;
  const done = act; act = null;
  if (done.button) live.control(done.button, 0);
  if (done.probe) {
    const bn = live.instruments(), [what, which] = done.probe.split('.');
    if (done.point) { if (what === 'scope') { bn.scope.ch ??= []; bn.scope.ch[+which] = done.hole || null; } else if (bn.meter.mode === 'amps') bn.meter.wire = done.wire || null; else bn.meter[which] = done.hole || null; }
    host.setGhost(null); host.dirty();
  }
  if (done.moved) host.dirty();
  if (done.drag) host.release();
  draw();
}

function onKey(event) {
  const key = event.key.toLowerCase();
  if (key === 'h') { home(); return; }
  if (key === 'f') { focus(); return; }
  if (key === ' ') { event.preventDefault(); if (bench.on) live.pause(); else live.start(); return; }
  const prop = chosenProp !== null && host.bb.board?.props?.[chosenProp];
  if (prop && key === 'r') { host.snapshot(); prop.yaw = ((prop.yaw || 0) + 90) % 360; host.dirty(); draw(); return; }
  if (prop && (key === 'delete' || key === 'backspace')) { host.snapshot(); host.bb.board.props.splice(chosenProp, 1); chosenProp = null; host.dirty(); draw(); return; }
  host.key(event);
}

export function home() {                                    // all of it: the board, what stands behind it and the instruments
  if (!host.bb.board) return;
  const geo = geometry(), { places } = standing(host.bb.board, geo), { meter, scope } = live.instruments();
  const box = [-geo.length / 2, geo.length / 2, -geo.width / 2, geo.width / 2], add = ([x, z], w, d) => { box[0] = Math.min(box[0], x - w); box[1] = Math.max(box[1], x + w); box[2] = Math.min(box[2], z - d); box[3] = Math.max(box[3], z + d); };
  for (const [id, at] of Object.entries(places)) { const part = host.bb.board.parts.find((p) => p.id === id); add(at, ...(part?.bench ? P3.benchSize(part).map((v) => v / 2) : [part?.type === 'battery' ? 16 : 34, 22])); }
  for (const p of host.bb.board.props || []) { const size = shapes()?.[p.component]?.size_mm || [40, 10, 40]; add([p.x, p.z], size[0] / 2, size[2] / 2); }
  if (meter) add(meterAt(geo, meter), METER.w / 2, METER.d / 2);
  if (scope) add(scopeAt(geo, scope), SCOPE.w / 2, SCOPE.h / 2 + 20);
  const wide = canvas.clientWidth / Math.max(1, canvas.clientHeight), across = (box[1] - box[0] + 16) / Math.max(0.6, wide), deep = (box[3] - box[2] + 10) * (meter || scope ? 1.12 : 0.86);
  Object.assign(camera, { yaw: 0, pitch: 0.92, dist: Math.max(0.07, (Math.max(across, deep) / 2 / Math.tan(0.45)) * MM + 0.012), target: [((box[0] + box[1]) / 2) * MM, 0, ((box[2] + box[3]) / 2) * MM] });
  draw();
}
function focus() {                                          // on the selected part, or the whole board
  const part = host.bb.selection?.type === 'part' && host.bb.board.parts.find((p) => p.id === host.bb.selection.id);
  if (!part || !seen) return home();
  const place = seen.layout.places[part.id] || (() => { const q = part.pins.map((p) => seen.geo.mm(host.holeXY(p.hole))); return [0, 1].map((k) => q.reduce((a, p) => a + p[k], 0) / q.length); })();
  Object.assign(camera, { target: [place[0] * MM, 0.004, place[1] * MM], dist: part.module ? 0.14 : 0.06 }); draw();
}

// -- toolbar ---------------------------------------------------------------------------------------------------------------------------------------------
function fillPartList() {
  const select = $('bb-3d-add');
  loadShapes().then((table) => {
    select.innerHTML = '<option value="">＋ Arduino part…</option>';
    for (const kind of ['devboard', 'sensor', 'display', 'actuator']) {
      const group = document.createElement('optgroup');
      group.label = { devboard: 'Boards', sensor: 'Sensors', display: 'Displays and LEDs', actuator: 'Actuators' }[kind];
      for (const part of Object.values(table).filter((p) => p.kind === kind)) group.append(new Option(part.model, part.id));
      select.append(group);
    }
  }).catch(() => undefined);
}

function addProp(component) {
  const board = host.bb.board, part = shapes()?.[component];
  if (!board || !part) return;
  host.snapshot();
  board.props ??= [];
  const geo = geometry();                                  // in a row in front of the board, each after the last
  const taken = board.props.reduce((x, p) => Math.max(x, p.x + (shapes()[p.component]?.size_mm[0] || 30) / 2 + 8), -geo.length / 2);
  board.props.push({ component, x: Math.round(taken + part.size_mm[0] / 2), z: Math.round(geo.width / 2 + 14 + part.size_mm[2] / 2), yaw: 0 });
  host.dirty(); draw();
}

export function setOn(value) {
  on = value;
  canvas.style.display = on ? 'block' : 'none';
  $('breadboard').style.display = on ? 'none' : 'block';
  for (const id of ['bb-3d-add', 'bb-3d-names', 'bb-3d-dark']) $(id).style.display = on ? '' : 'none';
  $('bb-3d').classList.toggle('active', on);
  $('bb-mech').style.display = on && (state.graph?.nodes || []).some((n) => n.kind === 'scene') ? '' : 'none';
  if (on) { fillPartList(); if (!setOn.once) { setOn.once = true; home(); } canvas.focus(); draw(); }
}
export const isOn = () => on;
/** 2-D or 3-D by the view tabs: the bench in 3-D is the "3-D view" tab, so the tabs show where one is. */
export function show(value) { if (value) document.getElementById('scene-bench').click(); else document.querySelector('#view-tabs [data-view="breadboard"]').click(); }
export const setMode = (value) => { mode = value; draw(); };
export const getMode = () => mode;
/** For tests and bug reports: where a hole, a terminal, a part or a probe (its resting or plugged-in tip) is in the picture, in pixels of the canvas. */
export const whereIs = (name) => {
  const { geo, layout } = seen, part = host.bb.board.parts.find((p) => p.id === name && !p.module), probe = drawn.find((b) => b.probe === name && b.points);
  let p = endOf(name, geo, layout)?.p;
  if (part) { const q = part.pins.map((pin) => geo.mm(host.holeXY(pin.hole))); p = [q.reduce((a, v) => a + v[0], 0) / q.length, { potentiometer: 14, button: 5 }[part.type] || 4, q.reduce((a, v) => a + v[1], 0) / q.length - (part.type === 'potentiometer' ? 2 : 0)]; }
  if (probe) { const all = drawn.filter((b) => b.probe === name && b.points)[1].points; p = all[Math.floor(all.length / 2)]; }
  const q = p && picture.project(p.map((v) => v * MM));
  return q && [q.x, q.y];
};

/** helpers: see breadboard.js, bind() */
export function attach(helpers) {
  host = helpers;
  canvas = $('bb-3d-canvas');
  if (!canvas) return;
  canvas.addEventListener('mousedown', onDown);            // before the camera's: what is taken does not turn the view
  orbit(canvas, camera, draw, { min: 0.025, max: 2 });
  canvas.addEventListener('keydown', onKey);
  canvas.addEventListener('mouseleave', () => { if (!act) { hover = null; host.tip(null, null); draw(); } });
  window.addEventListener('mousemove', (e) => { if (on && (act || e.target === canvas)) onMove(e); });
  window.addEventListener('mouseup', onUp);
  canvas.addEventListener('dblclick', (e) => { if (!aim(e)?.body) home(); });
  $('bb-3d').onclick = () => show(!on);
  $('bb-3d-add').onchange = (e) => { if (e.target.value) addProp(e.target.value); e.target.value = ''; };
  $('bb-3d-names').onclick = (e) => { names = !names; e.target.classList.toggle('active', names); draw(); };
  $('bb-3d-dark').onclick = (e) => {                  // the light sensors on the board see it too
    dark = !dark; e.target.classList.toggle('active', dark);
    for (const part of host.bb.board?.parts || []) if (part.type === 'ldr') {
      if (dark) { daylight.set(part, live.position(part)); live.control(part, 0.05); } else live.control(part, daylight.get(part) ?? 0.5);
    }
    draw();
  };
  window.addEventListener('resize', draw);
}
