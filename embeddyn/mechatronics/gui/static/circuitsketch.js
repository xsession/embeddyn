// embeddyn Lab: the small circuit drawing of the electrical part editor (partforms.js). Elements on a grid, wires from pin
// to pin; what is drawn is {parts: [{id, type, value, name, at, turn, flip}], links: [["R1|2", "C1|1"]]}, which the server
// writes out as SPICE (gui/partkinds.py). The symbols are those of the Circuit view (circuitsymbols.js).
import { routeAround, Tracks } from './autoroute.js';
import { symbol } from './circuitsymbols.js';

const NS = 'http://www.w3.org/2000/svg', G = 10;
/** type: [letter, name, pins, value it starts with, what the value is, group] */
export const ELEMENTS = {
  in_v: ['IN', 'Input voltage', ['pin'], '', '', 'Pins of the part'], in_i: ['IIN', 'Input current', ['pin'], '', '', 'Pins of the part'], out_v: ['OUT', 'Output voltage', ['pin'], 'mean', 'reading', 'Pins of the part'],
  ground: ['GND', 'Ground', ['gnd'], '', '', 'Pins of the part'],
  resistor: ['R', 'Resistor', ['1', '2'], '1k', 'resistance, e.g. 4.7k', 'Passive'], capacitor: ['C', 'Capacitor', ['1', '2'], '100n', 'capacitance, e.g. 10u', 'Passive'], inductor: ['L', 'Inductor', ['1', '2'], '10m', 'inductance, e.g. 100u', 'Passive'],
  diode: ['D', 'Diode', ['A', 'K'], '', '', 'Semiconductors'], led: ['LED', 'LED', ['A', 'K'], '', '', 'Semiconductors'], zener: ['DZ', 'Zener diode', ['A', 'K'], '5.1', 'Zener voltage', 'Semiconductors'],
  npn: ['Q', 'NPN transistor', ['C', 'B', 'E'], '', '', 'Semiconductors'], pnp: ['QP', 'PNP transistor', ['C', 'B', 'E'], '', '', 'Semiconductors'],
  nmos: ['M', 'N-MOSFET', ['D', 'G', 'S'], '', '', 'Semiconductors'], pmos: ['MP', 'P-MOSFET', ['D', 'G', 'S'], '', '', 'Semiconductors'],
  opamp: ['U', 'Op-amp', ['+', '-', 'out'], '0 5', 'lowest and highest output (V)', 'Active'], switch: ['S', 'Switch by voltage', ['1', '2', 'C'], '2.5', 'closes above (V)', 'Active'],
  supply: ['V', 'Supply', ['+', '-'], '5', 'voltage', 'Active'], signal: ['VS', 'Signal source', ['+', '-'], 'SIN(0 1 1k)', 'SPICE: SIN(offset amplitude Hz) or PULSE(…)', 'Active'],
  battery: ['B', 'Battery', ['+', '-'], '24 0.05', 'voltage and inner resistance', 'Power'], transformer: ['T', 'Transformer', ['p1', 'p2', 's1', 's2'], '0.1', 'second to first winding', 'Power'], power_load: ['PL', 'Power load', ['+', '-'], '50', 'power it takes (W)', 'Power'],
  current_source: ['I', 'Current source', ['+', '-'], '10m', 'current', 'Active'], ammeter: ['A', 'Ammeter', ['1', '2'], '', '', 'Active'],
};
const LOOKS = { zener: 'diode' };
const OWN = {
  ground: { pins: [[0, 0, 0, -1]], paths: ['M0,0V8M-10,8H10M-6,12H6M-2,16H2'], box: [-10, 0, 10, 16] },
  in_v: { pins: [[0, 0, 1, 0]], paths: ['M0,0H-8M-8,-9H-58V9H-8L0,0Z'], box: [-58, -9, 0, 9], tag: -34 }, in_i: { pins: [[0, 0, 1, 0]], paths: ['M0,0H-8M-8,-9H-58V9H-8L0,0Z'], box: [-58, -9, 0, 9], tag: -34 },
  out_v: { pins: [[0, 0, -1, 0]], paths: ['M0,0L8,-9H58V9H8Z'], box: [0, -9, 58, 9], tag: 34 },
  opamp: { pins: [[-30, -10, -1, 0], [-30, 10, -1, 0], [40, 0, 1, 0]], paths: ['M-20,-22L28,0L-20,22ZM-30,-10H-20M-30,10H-20M28,0H40M-16,-10h6m-3,-3v6M-16,10h6'], box: [-20, -22, 28, 22] },
  battery: { pins: [[0, -20, 0, -1], [0, 20, 0, 1]], paths: ['M0,-20V-6M-12,-6H12M-6,0H6M-12,6H12M-6,12H6M0,12V20M8,-14h6m-3,-3v6'], box: [-12, -16, 14, 14] },
  power_load: { pins: [[0, -30, 0, -1], [0, 30, 0, 1]], paths: ['M0,-30V-16M-14,-16H14V16H-14ZM0,16V30M-4,8V-8H1a4,4 0 1,1 0,8H-4'], box: [-14, -16, 14, 16] },
  transformer: { pins: [[-30, -20, -1, 0], [-30, 20, -1, 0], [30, -20, 1, 0], [30, 20, 1, 0]], paths: ['M-30,-20H-10a5,5 0 1,1 0,10a5,5 0 1,1 0,10a5,5 0 1,1 0,10a5,5 0 1,1 0,10H-30M30,-20H10a5,5 0 1,0 0,10a5,5 0 1,0 0,10a5,5 0 1,0 0,10a5,5 0 1,0 0,10H30M-1.5,-22V22M1.5,-22V22'], box: [-16, -24, 16, 24] },
  switch: { pins: [[-30, 0, -1, 0], [30, 0, 1, 0], [0, 30, 0, 1]], paths: ['M-30,0H-12M12,0H30M-12,0L9,-10M0,30V14M-8,14H8M0,14V-4'], box: [-12, -12, 12, 16] },
};
const el = (tag, attrs, parent) => { const e = document.createElementNS(NS, tag); for (const [k, v] of Object.entries(attrs)) if (v !== null && v !== undefined) e.setAttribute(k, v); parent?.append(e); return e; };
const turnPoint = ([x, y], turn, flip) => { if (flip) x = -x; for (let k = 0; k < turn; k++) [x, y] = [-y, x]; return [x + 0, y + 0]; };

function look(part) {
  const names = ELEMENTS[part.type][2], own = OWN[part.type], turn = part.turn || 0, flip = Boolean(part.flip);
  if (!own) return symbol({ type: LOOKS[part.type] || part.type, pins: names.map((name) => ({ name })) }, { turn, flip });
  const pins = own.pins.map(([x, y, dx, dy], k) => { const [px, py] = turnPoint([x, y], turn, flip); return { name: names[k], x: px, y: py, d: turnPoint([dx, dy], turn, flip) }; });
  const [a, b] = [turnPoint(own.box.slice(0, 2), turn, flip), turnPoint(own.box.slice(2), turn, flip)];
  return { pins, paths: own.paths, solid: [], texts: [], transform: `rotate(${turn * 90})${flip ? ' scale(-1,1)' : ''}`, tag: own.tag && turnPoint([own.tag, 0], turn, flip),
    x0: Math.min(a[0], b[0]), x1: Math.max(a[0], b[0]), y0: Math.min(a[1], b[1]), y1: Math.max(a[1], b[1]) };
}

/** A small picture of a drawing: its elements, joined straight. */
export function miniature({ parts, links }) {
  const svg = el('svg', { class: 'cs-mini' }), shown = parts.map((part) => ({ part, s: look(part) })), of = (key) => { const [id, name] = key.split('|'), one = shown.find((q) => q.part.id === id), pin = one?.s.pins.find((q) => q.name === name); return pin && [one.part.at[0] + pin.x, one.part.at[1] + pin.y]; };
  const box = shown.reduce((b, { part, s }) => [Math.min(b[0], part.at[0] + s.x0), Math.min(b[1], part.at[1] + s.y0), Math.max(b[2], part.at[0] + s.x1), Math.max(b[3], part.at[1] + s.y1)], [Infinity, Infinity, -Infinity, -Infinity]);
  svg.setAttribute('viewBox', `${box[0] - 12} ${box[1] - 12} ${box[2] - box[0] + 24} ${box[3] - box[1] + 24}`);
  for (const [a, b] of (links || []).map((l) => l.map(of))) if (a && b) el('path', { d: `M${a}H${b[0]}V${b[1]}` }, svg);
  for (const { part, s } of shown) { const g = el('g', { transform: `translate(${part.at.join(' ')}) ${s.transform || ''}` }, svg); for (const d of s.paths) el('path', { d }, g); for (const d of s.solid || []) el('path', { d, class: 'cs-solid' }, g); }
  return svg;
}

/** A sketch in `host`. `get()` gives the drawing, `changed()` is told of every edit, `selected(part | null)` of the choice. */
export function sketch(host, { get, changed, selected }) {
  const svg = el('svg', { class: 'cs', tabindex: 0, role: 'application', 'aria-label': 'Circuit drawing: click a pin, then another pin, to wire them. R turns, F mirrors, Delete removes' });
  host.replaceChildren(svg);
  const view = { x: -40, y: -40, s: 1.25 }, past = [], future = [];
  let chosen = null, wiring = null, pointer = null, drag = null;
  const doc = () => get(), partOf = (id) => doc().parts.find((p) => p.id === id);
  const world = (e) => { const r = svg.getBoundingClientRect(); return [view.x + (e.clientX - r.left) / view.s, view.y + (e.clientY - r.top) / view.s]; };
  const snapshot = () => { past.push(JSON.stringify(doc())); if (past.length > 60) past.shift(); future.length = 0; };
  const restore = (from, to) => { if (!from.length) return; to.push(JSON.stringify(doc())); Object.assign(doc(), JSON.parse(from.pop())); choose(null); changed(); };
  const spot = (key) => { const [id, name] = key.split('|'), p = partOf(id), pin = p && look(p).pins.find((q) => q.name === name); return pin && { x: p.at[0] + pin.x, y: p.at[1] + pin.y, d: pin.d }; };
  function choose(what) { chosen = what; draw(); selected(what && typeof what === 'string' ? partOf(what) : null); }

  let routes = { key: '', ways: [] };
  /** A plain way of three pieces: while an element is dragged, and where there is no way round. */
  function direct(a, b) {
    const s = [a.x + a.d[0] * G, a.y + a.d[1] * G], t = [b.x + b.d[0] * G, b.y + b.d[1] * G];
    return [[a.x, a.y], s, a.d[0] ? [t[0], s[1]] : [s[0], t[1]], t, [b.x, b.y]];
  }
  /** The wires, square and round the elements (as in the Circuit view); wires of other nets are kept apart. */
  function ways() {
    const { parts, links } = doc(), ends = links.map((l) => l.map(spot));
    if (drag?.moved) return ends.map(([a, b]) => a && b && direct(a, b));
    const boxes = parts.map((q) => { const l = look(q); return { x0: q.at[0] + l.x0, y0: q.at[1] + l.y0, x1: q.at[0] + l.x1, y1: q.at[1] + l.y1 }; }), key = JSON.stringify([boxes, links, ends]);
    if (routes.key === key) return routes.ways;
    const root = {}, find = (k) => (root[k] === undefined || root[k] === k ? k : (root[k] = find(root[k])));
    for (const [a, b] of links) root[find(a)] = find(b);
    const tracks = new Tracks(), length = ([a, b]) => (a && b ? Math.abs(a.x - b.x) + Math.abs(a.y - b.y) : 0), out = [];
    for (const k of links.map((_, i) => i).sort((i, j) => length(ends[i]) - length(ends[j]))) {
      const [a, b] = ends[k];
      if (!a || !b) continue;
      const facing = a.d[0] === -b.d[0] && a.d[1] === -b.d[1] && (a.d[0] ? a.y === b.y && (b.x - a.x) * a.d[0] >= 0 : a.x === b.x && (b.y - a.y) * a.d[1] >= 0), net = find(links[k][0]);
      out[k] = facing && length(ends[k]) <= 20 ? [[a.x, a.y], [b.x, b.y]] : routeAround(a, b, boxes, { margin: 10, lane: 10, stub: 10, bend: 25, crossing: 25, net, tracks, leave: a.d, arrive: b.d.map((v) => -v) }) || direct(a, b);
      tracks.add(out[k], net);
    }
    routes = { key, ways: out };
    return out;
  }
  function draw() {
    const w = svg.clientWidth || 600, h = svg.clientHeight || 400;
    svg.setAttribute('viewBox', `${view.x} ${view.y} ${w / view.s} ${h / view.s}`);
    svg.replaceChildren();
    const defs = el('defs', {}, svg), grid = el('pattern', { id: 'cs-grid', width: G * 2, height: G * 2, patternUnits: 'userSpaceOnUse' }, defs);
    el('circle', { cx: 0, cy: 0, r: 0.7, class: 'cs-dot' }, grid);
    el('rect', { x: view.x, y: view.y, width: w / view.s, height: h / view.s, fill: 'url(#cs-grid)', class: 'cs-sheet' }, svg);
    const used = {}, way = ways();
    doc().links.forEach((link, k) => {
      const [a, b] = link.map(spot);
      if (!a || !b) return;
      for (const key of link) used[key] = (used[key] || 0) + 1;
      const d = `M${way[k].map((q) => q.join(',')).join('L')}`;
      el('path', { d, class: `cs-wire${chosen?.link === k ? ' sel' : ''}` }, svg);
      const hit = el('path', { d, class: 'cs-wirehit' }, svg);
      hit.addEventListener('pointerdown', (e) => { e.stopPropagation(); svg.focus({ preventScroll: true }); choose({ link: k }); });
    });
    for (const part of doc().parts) {
      const s = look(part), g = el('g', { transform: `translate(${part.at.join(' ')})`, class: `cs-part cs-${part.type}${chosen === part.id ? ' sel' : ''}` }, svg);
      el('rect', { x: s.x0 - 6, y: s.y0 - 6, width: s.x1 - s.x0 + 12, height: s.y1 - s.y0 + 12, class: 'cs-body' }, g);
      const body = el('g', { transform: s.transform }, g);
      for (const d of s.paths) el('path', { d, class: 'cs-line' }, body);
      for (const d of s.solid || []) el('path', { d, class: 'cs-solid' }, body);
      if (s.lamp) el('path', { d: s.lamp, class: 'cs-solid' }, body);
      for (const t of s.texts || []) { const n = el('text', { x: t.at[0], y: t.at[1], 'text-anchor': 'middle', class: 'cs-in' }, g); n.textContent = t.text ?? t.t ?? ''; }
      if (s.tag) { const n = el('text', { x: s.tag[0], y: s.tag[1] + 3.5, 'text-anchor': 'middle', class: 'cs-pinname' }, g); n.textContent = part.name || '?'; }
      else if (part.type !== 'ground') {
        const side = s.x1 - s.x0 < s.y1 - s.y0 || ['npn', 'pnp', 'nmos', 'pmos'].includes(part.type), n = el('text', side ? { x: s.x1 + 5, y: 0, class: 'cs-name' } : { x: (s.x0 + s.x1) / 2, y: s.y0 - 5, 'text-anchor': 'middle', class: 'cs-name' }, g);
        n.textContent = [part.name && part.type === 'ammeter' ? part.name : part.id, ELEMENTS[part.type][4] ? part.value : ''].filter(Boolean).join('  ');
      }
      g.addEventListener('pointerdown', (e) => {
        if (e.button || wiring) return;
        e.stopPropagation(); svg.focus({ preventScroll: true });
        const [x, y] = world(e);
        drag = { id: part.id, dx: part.at[0] - x, dy: part.at[1] - y, moved: false };
        svg.setPointerCapture(e.pointerId);
        choose(part.id);
      });
      for (const pin of s.pins) {
        const key = `${part.id}|${pin.name}`;
        if (used[key] > 1) el('circle', { cx: pin.x, cy: pin.y, r: 3, class: 'cs-joint' }, g);
        const c = el('circle', { cx: pin.x, cy: pin.y, r: used[key] ? 2.4 : 3.4, class: `cs-pin${used[key] ? ' used' : ''}${wiring === key ? ' from' : ''}` }, g);
        const hit = el('circle', { cx: pin.x, cy: pin.y, r: 8, class: 'cs-pinhit', 'data-key': key }, g);
        el('title', {}, hit).textContent = `${part.id}, pin ${pin.name}: click, then click another pin`;
        hit.addEventListener('pointerdown', (e) => { if (e.button) return; e.stopPropagation(); svg.focus({ preventScroll: true }); if (wiring && wiring !== key) return finish(key); wiring = key; pointer = world(e); void c; draw(); });
        hit.addEventListener('pointerup', (e) => { if (wiring && wiring !== key) { e.stopPropagation(); finish(key); } });
      }
    }
    if (wiring && pointer) { const a = spot(wiring); if (a) el('path', { d: `M${a.x},${a.y}L${pointer.join(',')}`, class: 'cs-wire cs-loose' }, svg); }
    if (!doc().parts.length) { const n = el('text', { x: view.x + w / view.s / 2, y: view.y + h / view.s / 2, 'text-anchor': 'middle', class: 'cs-empty' }, svg); n.textContent = 'Click an element on the left to put it here'; }
  }
  function finish(key) {
    const from = wiring;
    wiring = null;
    if (!doc().links.some((l) => l.includes(from) && l.includes(key))) { snapshot(); doc().links.push([from, key]); changed(); }
    draw();
  }
  function add(type) {
    const [letter, , , value] = ELEMENTS[type], taken = new Set(doc().parts.map((p) => p.id));
    let n = 1; while (taken.has(`${letter}${n}`)) n++;
    snapshot();
    const w = svg.clientWidth / view.s, h = svg.clientHeight / view.s, busy = (x, y) => doc().parts.some((p) => Math.abs(p.at[0] - x) < 70 && Math.abs(p.at[1] - y) < 50);
    let x = Math.round((view.x + w / 2) / G) * G, y = Math.round((view.y + h / 2) / G) * G;
    for (let k = 0; busy(x, y) && k < 40; k++) { x += 80; if (x > view.x + w - 60) { x = Math.round((view.x + 80) / G) * G; y += 60; } }
    const names = new Set(doc().parts.map((p) => p.name)), base = { in_v: 'vin', in_i: 'iin', out_v: 'vout' }[type];
    let name = base, k = 2; while (name && names.has(name)) name = `${base}${k++}`;
    const part = { id: `${letter}${n}`, type, at: [x, y], turn: 0, flip: false, ...(value ? { value } : {}), ...(name ? { name } : {}) };
    doc().parts.push(part);
    changed();
    choose(part.id);
    svg.focus({ preventScroll: true });
  }
  function remove() {
    if (!chosen) return;
    snapshot();
    if (chosen.link !== undefined) doc().links.splice(chosen.link, 1);
    else { doc().parts = doc().parts.filter((p) => p.id !== chosen); doc().links = doc().links.filter((l) => !l.some((k) => k.startsWith(`${chosen}|`))); }
    choose(null);
    changed();
  }
  function turn(mirror) { const p = typeof chosen === 'string' && partOf(chosen); if (!p) return; snapshot(); if (mirror) p.flip = !p.flip; else p.turn = ((p.turn || 0) + 1) % 4; changed(); draw(); }
  function rename(id, to) {
    if (id === to || !/^[A-Za-z]\w*$/.test(to) || partOf(to)) return false;
    snapshot(); partOf(id).id = to;
    doc().links = doc().links.map((l) => l.map((k) => (k.startsWith(`${id}|`) ? `${to}|${k.slice(id.length + 1)}` : k)));
    chosen = to; changed(); draw();
    return true;
  }
  function fit() {
    const boxes = doc().parts.map((p) => { const s = look(p); return [p.at[0] + s.x0, p.at[1] + s.y0, p.at[0] + s.x1, p.at[1] + s.y1]; });
    if (!boxes.length || !svg.clientWidth) return draw();
    const x0 = Math.min(...boxes.map((b) => b[0])) - 50, y0 = Math.min(...boxes.map((b) => b[1])) - 40, x1 = Math.max(...boxes.map((b) => b[2])) + 50, y1 = Math.max(...boxes.map((b) => b[3])) + 40;
    view.s = Math.min(1.8, Math.max(0.4, Math.min(svg.clientWidth / (x1 - x0), svg.clientHeight / (y1 - y0))));
    view.x = (x0 + x1) / 2 - svg.clientWidth / view.s / 2; view.y = (y0 + y1) / 2 - svg.clientHeight / view.s / 2;
    draw();
  }
  svg.addEventListener('pointerdown', (e) => {
    svg.focus({ preventScroll: true });
    if (wiring) { wiring = null; return draw(); }
    drag = { pan: true, x: e.clientX, y: e.clientY, vx: view.x, vy: view.y };
    svg.setPointerCapture(e.pointerId);
    choose(null);
  });
  svg.addEventListener('pointermove', (e) => {
    if (wiring) { pointer = world(e); return draw(); }
    if (drag?.pan) { view.x = drag.vx - (e.clientX - drag.x) / view.s; view.y = drag.vy - (e.clientY - drag.y) / view.s; return draw(); }
    if (!drag) return;
    const p = partOf(drag.id), [x, y] = world(e), at = [Math.round((x + drag.dx) / G) * G, Math.round((y + drag.dy) / G) * G];
    if (!p || (at[0] === p.at[0] && at[1] === p.at[1])) return;
    if (!drag.moved) { snapshot(); drag.moved = true; }
    p.at = at; draw();
  });
  const drop = () => { if (drag?.moved) changed(); drag = null; };
  svg.addEventListener('pointerup', drop); svg.addEventListener('pointercancel', drop);
  svg.addEventListener('wheel', (e) => { e.preventDefault(); const [x, y] = world(e), s = Math.min(3, Math.max(0.3, view.s * Math.exp(-e.deltaY * 0.001))), r = svg.getBoundingClientRect(); view.s = s; view.x = x - (e.clientX - r.left) / s; view.y = y - (e.clientY - r.top) / s; draw(); }, { passive: false });
  svg.addEventListener('keydown', (e) => {
    const key = e.key.toLowerCase(), command = e.ctrlKey || e.metaKey;
    if (command && key === 'z') { e.preventDefault(); if (e.shiftKey) restore(future, past); else restore(past, future); } else if (command && key === 'y') { e.preventDefault(); restore(future, past); }
    else if (command) return;
    else if (key === 'delete' || key === 'backspace') { e.preventDefault(); remove(); } else if (key === 'r') turn(false); else if (key === 'f') turn(true);
    else if (key === 'escape' && (wiring || chosen)) { e.preventDefault(); wiring = null; choose(null); }
  });
  new ResizeObserver(() => { if (svg.isConnected && get()) draw(); }).observe(svg);
  requestAnimationFrame(() => { if (get()) fit(); });
  return { add, draw, fit, remove, turn, rename, mark: snapshot, undo: () => restore(past, future), redo: () => restore(future, past) };
}
