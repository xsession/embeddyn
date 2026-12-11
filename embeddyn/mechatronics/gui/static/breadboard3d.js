// The breadboard in 3-D: the same board document as the flat view (parts in holes, modules beside the board, jumper
// wires), drawn as bodies, plus Arduino catalog parts set next to the board ("props": a dev board, a servo, a display).
// Props live in the board document (`props: [{component, x, z, yaw}]`, millimetres from the board's centre) and are
// saved with the layout. breadboard.js owns the document and hands its helpers to attach().
import { BOX, CYL, CYL8, I, RY, S, T, chain, loadShapes, mul, orbit, paint, patternFor, primBodies, rgb, rod, shapes } from './render3d.js';

const MM = 0.001;
const BOARD_H = 8.5;                      // board thickness, mm; its top surface is y = 0
const TWO_LEG = new Set(['resistor', 'capacitor', 'electrolytic', 'inductor', 'diode', 'led', 'photodiode', 'ammeter', 'behavioral']);
const THREE_LEG = new Set(['npn', 'pnp', 'phototransistor', 'nmos', 'pmos', 'nmos_power', 'pmos_power', 'jfet']);
const LED_COLORS = { red: '#e02020', green: '#22b84a', blue: '#2a60e8', yellow: '#e8c820', white: '#f4f4ee' };
const camera = { yaw: -0.5, pitch: 0.7, dist: 0.27, target: [0, 0.005, 0] };
let host = null, canvas = null, on = false;

const $ = (id) => document.getElementById(id);
const body = (mesh, m, color, emissive = false) => ({ mesh, m, color: rgb(color), emissive });
const boxAt = (sx, sy, sz, x, y, z, color, emissive) => body(BOX, chain(T(x * MM, (y + sy / 2) * MM, z * MM), S(sx * MM, sy * MM, sz * MM)), color, emissive);
const cylAt = (d, h, x, y, z, color, emissive, mesh = CYL) => body(mesh, chain(T(x * MM, (y + h / 2) * MM, z * MM), S(d * MM, h * MM, d * MM)), color, emissive);

function geometry() {
  const mmPerUnit = 2.54 / host.P, columns = host.columns();
  const cx = ((columns + 3) * host.P) / 2, cz = 9 * host.P;
  return { columns, length: (columns + 2) * 2.54, width: 18 * 2.54,
    mm: (pt) => [(pt.x - cx) * mmPerUnit, (pt.y - cz) * mmPerUnit] };
}

function leg(x, z, top, out) { out.push(rod([x * MM, -3 * MM, z * MM], [x * MM, top * MM, z * MM], 0.6 * MM, '#b8bcc0')); }

function partBodies(part, geo, out) {
  const pts = part.pins.map((p) => host.holeXY(p.hole)).filter(Boolean).map(geo.mm);
  if (!pts.length) return;
  if (TWO_LEG.has(part.type) && pts.length >= 2) {
    const [a, b] = pts, mx = (a[0] + b[0]) / 2, mz = (a[1] + b[1]) / 2, span = Math.hypot(b[0] - a[0], b[1] - a[1]);
    const yaw = Math.atan2(-(b[1] - a[1]), b[0] - a[0]);
    const along = (len, d, y, color, mesh = CYL8) => body(mesh, chain(T(mx * MM, y * MM, mz * MM), RY(yaw), [0, 1, 0, 0, -1, 0, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1], S(d * MM, len * MM, d * MM)), color);
    if (part.type === 'led' || part.type === 'photodiode') {
      const name = Object.keys(LED_COLORS).find((k) => `${part.value || ''} ${part.spice?.model || ''}`.toLowerCase().includes(k)) || 'red';
      const current = host.ledCurrent(part), lit = current === null ? 0.35 : Math.max(0.08, Math.min(1, Math.abs(current) / 0.01));
      const color = rgb(part.type === 'led' ? LED_COLORS[name] : '#30343a').map((c) => Math.round(c * (0.35 + 0.65 * lit)));
      leg(a[0], a[1], 9, out); leg(b[0], b[1], 9, out);
      out.push({ ...cylAt(5.8, 1, mx, 9, mz, '#000'), color, emissive: lit > 0.5 }, { ...cylAt(5, 7.5, mx, 10, mz, '#000'), color, emissive: lit > 0.5 });
      return;
    }
    if (part.type === 'electrolytic') {
      leg(a[0], a[1], 2, out); leg(b[0], b[1], 2, out);
      out.push(cylAt(6.3, 11, mx, 2, mz, '#1d2f6b'), cylAt(6.3, 0.4, mx, 13, mz, '#c8ccd0'));
      return;
    }
    if (part.type === 'capacitor') {
      leg(a[0], a[1], 3, out); leg(b[0], b[1], 3, out);
      out.push(body(BOX, chain(T(mx * MM, 6 * MM, mz * MM), RY(yaw), S(Math.min(span, 5) * MM, 6 * MM, 2.4 * MM)), '#c98a2b'));
      return;
    }
    const style = { resistor: ['#d9c08a', 2.4, 6.5], diode: ['#18181a', 2.6, 5], inductor: ['#3f8f4a', 3.2, 7], ammeter: ['#d8b020', 4, 8], behavioral: ['#5b2a86', 4, 8] }[part.type] || ['#888888', 3, 6];
    const lift = 4.5;
    out.push(rod([a[0] * MM, -3 * MM, a[1] * MM], [a[0] * MM, lift * MM, a[1] * MM], 0.6 * MM, '#b8bcc0'), rod([b[0] * MM, -3 * MM, b[1] * MM], [b[0] * MM, lift * MM, b[1] * MM], 0.6 * MM, '#b8bcc0'),
      rod([a[0] * MM, lift * MM, a[1] * MM], [b[0] * MM, lift * MM, b[1] * MM], 0.6 * MM, '#b8bcc0'), along(Math.min(style[2], span * 0.75), style[1], lift, style[0]));
    if (part.type === 'diode') out.push(along(1, 2.7, lift, '#c8ccd0'));
    return;
  }
  if (THREE_LEG.has(part.type)) {
    const mid = pts[Math.min(1, pts.length - 1)];
    for (const p of pts) leg(p[0], p[1], 6, out);
    const power = part.type.endsWith('_power');
    if (power) out.push(boxAt(10, 9, 4.5, mid[0], 6, mid[1], '#18181a'), boxAt(10, 6.5, 1.3, mid[0], 15, mid[1] - 1.6, '#c8ccd0'));
    else out.push(cylAt(4.8, 4.8, mid[0], 6, mid[1], '#18181a'));
    return;
  }
  // everything else stands on its pins as a DIP body
  const xs = pts.map((p) => p[0]), zs = pts.map((p) => p[1]);
  const w = Math.max(...xs) - Math.min(...xs) + 2.54, d = Math.max(Math.max(...zs) - Math.min(...zs) - 1.2, 2.5);
  out.push(boxAt(w, 3.3, d, (Math.max(...xs) + Math.min(...xs)) / 2, 1, (Math.max(...zs) + Math.min(...zs)) / 2, '#222428'));
  for (const p of pts) out.push(boxAt(0.5, 3.4, 0.3, p[0], -1, p[1], '#c8ccd0'));
}

function moduleBodies(part, geo, out, labels, state) {
  const [mx, my] = part.pos || [-15, 0];
  const [x0, z0] = geo.mm({ x: mx * host.P, y: my * host.P });
  const [x1, z1] = geo.mm({ x: (mx + 12) * host.P, y: (my + 4.6) * host.P });
  const cx = (x0 + x1) / 2, cz = (z0 + z1) / 2, y = -BOARD_H;
  const firmware = host.isMcu(part);
  if (firmware) {
    if (!state.mcu) {                                 // one board for all the MCU pins of the circuit
      state.mcu = [cx - 25, cz];
      const uno = shapes()?.['arduino-uno-r3'];
      if (uno) out.push(...primBodies(uno.shape, chain(T((cx - 25) * MM, y * MM, cz * MM))));
      else out.push(boxAt(68.6, 1.6, 53.4, cx - 25, y, cz, '#00878f'));
      labels.push({ text: 'MCU', p: [(cx - 25) * MM, 0.03, cz * MM] });
    }
    return;
  }
  const color = part.type === 'supply' ? '#2c3e50' : part.type === 'generator' ? '#34495e' : '#3d4a3a';
  out.push(boxAt(30, 14, 22, cx, y, cz, color), boxAt(18, 0.3, 8, cx, y + 14, cz - 3, '#0f2a1a', true));
  part.pins.forEach((pin, i) => out.push(cylAt(4, 5, cx + 11, y + 14, cz - 5 + i * 9, i ? '#222222' : '#d12b2b')));
  labels.push({ text: part.ref || part.id, p: [cx * MM, (y + 24) * MM, cz * MM] });
}

function wireBodies(wire, geo, out, state) {
  const ends = [wire.a, wire.b].map((h) => {
    if (h?.startsWith('m:')) {
      const part = host.bb.board.parts.find((p) => p.id === h.split(':')[1] && p.module);
      if (part && host.isMcu(part) && state.mcu) return [state.mcu[0] + 20, 8 - BOARD_H, state.mcu[1] + 24];
      const xy = host.holeXY(h); if (!xy) return null;
      const [x, z] = geo.mm(xy); return [x - 12, 14 - BOARD_H, z];
    }
    const xy = host.holeXY(h); if (!xy) return null;
    const [x, z] = geo.mm(xy); return [x, 0, z];
  });
  if (!ends[0] || !ends[1]) return;
  const [a, b] = ends, span = Math.hypot(b[0] - a[0], b[2] - a[2]), rise = Math.min(22, 5 + span * 0.22), steps = 6;
  let prev = null;
  for (let i = 0; i <= steps; i++) {
    const t = i / steps, p = [(a[0] + (b[0] - a[0]) * t) * MM, (a[1] + (b[1] - a[1]) * t + rise * Math.sin(Math.PI * t)) * MM, (a[2] + (b[2] - a[2]) * t) * MM];
    if (prev) out.push(rod(prev, p, 1.1 * MM, wire.color || '#1f6fd1'));
    prev = p;
  }
}

export function draw() {
  if (!on || !canvas?.offsetParent) return;
  const board = host.bb.board, out = [], labels = [];
  if (!shapes()) loadShapes().then(draw).catch(() => undefined);
  if (board) {
    const geo = geometry(), state = { mcu: null };
    out.push(boxAt(geo.length, BOARD_H, geo.width + 9, 0, -BOARD_H, 0, '#f2f2f0'), boxAt(geo.length, 0.15, 3, 0, 0, 0, '#d4d2c8'));
    for (const [z, c] of [[-geo.width / 2 - 1.2, '#d12b2b'], [geo.width / 2 + 1.2, '#d12b2b'], [-geo.width / 2 + 2.6, '#1f6fd1'], [geo.width / 2 - 2.6, '#1f6fd1']]) out.push(boxAt(geo.length - 8, 0.12, 0.5, 0, 0, z, c));
    for (const part of board.parts) if (part.module) moduleBodies(part, geo, out, labels, state);
    for (const part of board.parts) if (!part.module) partBodies(part, geo, out);
    for (const wire of board.wires || []) wireBodies(wire, geo, out, state);
    for (const prop of board.props || []) {
      const part = shapes()?.[prop.component];
      if (!part) continue;
      const low = Math.min(0, ...part.shape.map((p) => p.p[1] - p.s[1] / 2));
      out.push(...primBodies(part.shape, chain(T(prop.x * MM, (-BOARD_H - low) * MM, prop.z * MM), RY(((prop.yaw || 0) * Math.PI) / 180)),
        part.panel ? { panel: part.panel, texture: patternFor(part.id, part.panel) } : {}));
      labels.push({ text: part.model, p: [prop.x * MM, (part.size_mm[1] - BOARD_H + 8) * MM, prop.z * MM] });
    }
  }
  const view = paint(canvas, camera, out, { sky: ['#3b4250', '#262a31'], floor: { size: 1.2, tile: 0.02, y: -BOARD_H * MM }, labels });
  if (view && !board) { view.ctx.fillStyle = '#cfd6e0'; view.ctx.font = '14px system-ui'; view.ctx.fillText('Open a circuit to see its breadboard in 3-D.', 16, 28); }
}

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
  // in a row in front of the board, each after the last
  const geo = geometry();
  const taken = board.props.reduce((x, p) => Math.max(x, p.x + (shapes()[p.component]?.size_mm[0] || 30) / 2 + 8), -geo.length / 2);
  board.props.push({ component, x: Math.round(taken + part.size_mm[0] / 2), z: Math.round(geo.width / 2 + 18 + part.size_mm[2] / 2), yaw: 0 });
  host.changed();
  draw();
}

export function setOn(value) {
  on = value;
  canvas.style.display = on ? 'block' : 'none';
  $('breadboard').style.display = on ? 'none' : 'block';
  for (const id of ['bb-3d-add', 'bb-3d-undo']) $(id).style.display = on ? '' : 'none';
  $('bb-3d').classList.toggle('active', on);
  if (on) { fillPartList(); draw(); }
}
export const isOn = () => on;

/** helpers: {bb, P, columns(), holeXY(hole), ledCurrent(part), isMcu(part), snapshot(), changed()} */
export function attach(helpers) {
  host = helpers;
  canvas = $('bb-3d-canvas');
  if (!canvas) return;
  orbit(canvas, camera, draw, { min: 0.05, max: 2 });
  canvas.addEventListener('dblclick', () => { Object.assign(camera, { yaw: -0.5, pitch: 0.7, dist: 0.27, target: [0, 0.005, 0] }); draw(); });
  $('bb-3d').onclick = () => setOn(!on);
  $('bb-3d-add').onchange = (e) => { if (e.target.value) addProp(e.target.value); e.target.value = ''; };
  $('bb-3d-undo').onclick = () => { const props = host.bb.board?.props; if (props?.length) { host.snapshot(); props.pop(); host.changed(); draw(); } };
  window.addEventListener('resize', draw);
}
