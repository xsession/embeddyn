// The circuit as a schematic with standard symbols: the same document, simulation and undo as the breadboard
// (breadboard.js, livebench.js), drawn from what is connected instead of where it is plugged in. Wiring it changes the
// breadboard too (gui/circuit.py). Places of symbols and drawn connections are kept in board.drawing:
// {parts: {id: {at, turn, flip}}, links: [[pin, pin]], labels: {net: bool}, style}; a pin is "part|name".
import { askText } from './browse.js';
import { open as openMenu, onRightClick } from './contextmenu.js';
import { Tracks, layers, placeBoxes, routeAround } from './autoroute.js';
import { symbol } from './circuitsymbols.js';
import * as live from './livebench.js';
import * as waves from './waveforms.js';
import { api, toast } from './store.js';

const NS = 'http://www.w3.org/2000/svg', G = 10, $ = (id) => document.getElementById(id);
const svg = $('circuit');
const view = { x: 60, y: 60, scale: 1.2 };
let host = null, root = null, drag = null, shown = null, watched = [], order = Promise.resolve(), routes = { key: '', ways: [] };
export let on = false;

const el = (tag, attrs = {}, parent) => { const e = document.createElementNS(NS, tag); for (const [k, v] of Object.entries(attrs)) if (v !== undefined && v !== null) e.setAttribute(k, v); parent?.append(e); return e; };
const text = (parent, x, y, content, attrs = {}) => { const t = el('text', { x, y, ...attrs }, parent); t.textContent = content; return t; };
const snap = (v) => Math.round(v / G) * G;
const board = () => host.bb.board;
const sheet = () => { const d = board().drawing ??= {}; d.parts ??= {}; d.links ??= []; d.labels ??= {}; return d; };
const parts = () => board().parts.filter((p) => p.pins?.length && !p.bench);
const partOf = (id) => board().parts.find((p) => p.id === id);
const keyOf = (part, pin) => `${part.id}|${pin.name}`;

/** helpers of breadboard.js: {bb, snapshot, changed, select, remove, undo, engineering, label, inspector} */
export function attach(helpers) { host = helpers; bind(); }
export function setOn(value) { on = value; $('breadboard-wrap').classList.toggle('sheet', value); if (value) draw(); }

// -- nets --------------------------------------------------------------------------------------------------------------
/** Every net: {name, group, pins: [key], label}. Pins on their own are nets of one. */
function nets() {
  const conn = host.bb.conn, found = new Map();
  for (const part of parts()) for (const pin of part.pins) {
    const key = keyOf(part, pin), group = conn.pinGroup.get(key) || `open:${key}`;
    if (!found.has(group)) found.set(group, { group, name: group.startsWith('open:') ? '' : conn.nameOf(group), pins: [] });
    found.get(group).pins.push(key);
  }
  const labels = sheet().labels;
  for (const net of found.values()) net.label = labels[net.name] ?? (net.name === '0' || (net.pins.length > 1 && (net.name === board().supply || net.pins.length > 7)));
  return [...found.values()];
}
const netOf = (key) => nets().find((n) => n.pins.includes(key));
const own = (name) => name && !/^N\d+$/.test(name) && !name.startsWith('open:');       // a name somebody gave it
const bound = (name) => (host.bb.circuit?.outputs || []).some((o) => new RegExp(`\\(\\s*${name.replace(/[^\w]/g, '\\$&')}\\s*[,)]`, 'i').test(o.vector));
const better = (a, b) => [a, b].find((n) => n === '0') ?? [a, b].find((n) => n && bound(n)) ?? [a, b].find(own) ?? (a || b);
const freshName = (list) => { const used = new Set(list.map((n) => n.name)); let k = 1; while (used.has(`N${String(k).padStart(3, '0')}`)) k++; return `N${String(k).padStart(3, '0')}`; };

/** Change what is connected: work(list of nets) edits their names and pins; the breadboard follows. */
function rewire(work) {
  order = order.then(async () => {
    const list = nets(), before = board();
    if (work(list) === false) return;
    const want = {};
    for (const net of list) for (const key of net.pins) if (net.pins.length > 1 || own(net.name)) want[key] = net.name || freshName(list);
    try {
      const { board: made } = await api('circuit/rewire', { board: before, nets: want });
      if (board() !== before) return;                       // another circuit was opened meanwhile
      host.snapshot();
      host.bb.board = made;
      host.bb.rewired = true;
      host.changed();
    } catch (error) { toast(error.message, true); }
  });
  return order;
}

export function connect(a, b) {
  return rewire((list) => {
    const one = list.find((n) => n.pins.includes(a)), two = list.find((n) => n.pins.includes(b));
    if (!one || !two) return false;
    if (one === two) { if (a !== b) toast('These pins are connected already'); return false; }
    one.name = better(one.name, two.name) || freshName(list);
    one.pins.push(...two.pins);
    list.splice(list.indexOf(two), 1);
    sheet().links.push([a, b]);
  });
}

/** Give a pin's net a name; the name of another net joins the two. */
export function rename(key, name) {
  const text_ = name.trim().replace(/\s+/g, '_');
  if (text_ && !/^[\w+.#-]+$/.test(text_)) return toast('A net name has letters, digits and _ + - .', true);
  return rewire((list) => {
    const net = list.find((n) => n.pins.includes(key)), wanted = /^(gnd|ground)$/i.test(text_) ? '0' : text_;
    if (net.name === wanted) return false;
    const other = wanted && list.find((n) => n !== net && n.name === wanted);
    if (net.name in sheet().labels && !other) sheet().labels[wanted] = sheet().labels[net.name];
    if (other) { other.pins.push(...net.pins); list.splice(list.indexOf(net), 1); } else net.name = wanted || freshName(list);
  });
}

/** Take one pin off its net. */
export function takeOff(key) {
  return rewire((list) => {
    const net = list.find((n) => n.pins.includes(key));
    if (net.pins.length < 2) return false;
    net.pins = net.pins.filter((k) => k !== key);
    list.push({ name: '', pins: [key] });
    sheet().links = sheet().links.filter((l) => !l.includes(key));
  });
}

const sideOf = (links, from, without) => {                 // the pins still reached from one end when a link is gone
  const seen = new Set([from]), queue = [from];
  for (const at of queue) for (const link of links) if (link !== without && link.includes(at)) { const next = link[0] === at ? link[1] : link[0]; if (!seen.has(next)) { seen.add(next); queue.push(next); } }
  return seen;
};
export function cut(a, b) {
  return rewire((list) => {
    const links = sheet().links, link = links.find((l) => l.includes(a) && l.includes(b)), net = list.find((n) => n.pins.includes(a));
    if (!link || !net) return false;
    const away = sideOf(links, b, link);
    links.splice(links.indexOf(link), 1);
    const gone = net.pins.filter((k) => away.has(k)), stay = net.pins.filter((k) => !away.has(k)), name = freshName(list);
    [net.pins, net.name] = [stay, net.name];
    list.push({ name: gone.length > 1 ? name : '', pins: gone });
    if (stay.length === 1 && gone.length > 1 && own(net.name)) { list[list.length - 1].name = net.name; net.name = ''; }   // the name stays with the larger piece
  });
}

// -- places --------------------------------------------------------------------------------------------------------------
const placeOf = (part) => sheet().parts[part.id];
const symbolOf = (part) => symbol(part, placeOf(part) || {}, sheet().style || 'iec', live.CONTROLS.has(part.type) ? live.position(part) : 0);
const pinAt = (key, symbols) => { const [id, name] = [key.slice(0, key.indexOf('|')), key.slice(key.indexOf('|') + 1)], s = symbols.get(id), p = s?.pins.find((q) => q.name === name); return p && { x: s.at[0] + p.x, y: s.at[1] + p.y, d: p.d }; };

/** Every part gets a place: signals run from left to right, supply above, ground below. */
export function arrange(only = null) {
  const list = nets(), all = parts(), chosen = only || all, power = new Map(), edges = [], depth = new Map();
  for (const net of list) for (const key of net.pins) power.set(key, net.name === '0' ? 'down' : net.name === board().supply ? 'up' : '');
  const wires = list.filter((n) => !n.label && n.pins.length > 1).map((n) => [...new Set(n.pins.map((k) => k.slice(0, k.indexOf('|'))))]);
  const near = new Map(all.map((p) => [p.id, new Set()]));
  for (const ids of wires) for (const a of ids) for (const b of ids) if (a !== b) near.get(a).add(b);
  const sources = all.filter((p) => ['signal', 'generator', 'current_signal'].includes(p.type)), firsts = [...sources, ...all.filter((p) => ['supply', 'battery'].includes(p.type)), ...[...all].sort((p, q) => q.pins.length - p.pins.length)];
  const queue = sources.map((p) => p.id);
  queue.forEach((id) => depth.set(id, 0));
  const walk = () => { for (let k = 0; k < queue.length; k++) for (const next of near.get(queue[k])) if (!depth.has(next)) { depth.set(next, depth.get(queue[k]) + 1); queue.push(next); } };
  walk();
  for (const p of firsts) if (!depth.has(p.id)) { depth.set(p.id, 0); queue.push(p.id); walk(); }
  for (const [a, set] of near) for (const b of set) if (depth.get(a) < depth.get(b)) edges.push([a, b]);
  const drawing = sheet();
  for (const part of chosen) {
    const at = drawing.parts[part.id]?.at || [0, 0], place = { at, turn: 0, flip: false }, ways = part.pins.map((p) => power.get(keyOf(part, p)));
    const vertical = ['supply', 'battery', 'generator', 'signal', 'current_source', 'current_signal', 'behavioral'].includes(part.type);
    if (part.pins.length === 2 && !vertical) {
      if (ways[1] === 'down' || ways[0] === 'up') place.turn = 1; else if (ways[0] === 'down' || ways[1] === 'up') place.turn = 3;
      else {                                               // the end nearer to the source looks left
        const reach = (k) => Math.min(...(list.find((n) => n.pins.includes(keyOf(part, part.pins[k])))?.pins || []).map((key) => key.slice(0, key.indexOf('|'))).filter((id) => id !== part.id).map((id) => depth.get(id)), 99);
        if (reach(1) < reach(0)) place.flip = true;
      }
    } else if (vertical ? ways[0] === 'down' && ways[1] !== 'down' : ['npn', 'pnp', 'phototransistor', 'nmos', 'pmos', 'nmos_power', 'pmos_power', 'jfet'].includes(part.type) && (ways[2] === 'up' || ways[0] === 'down')) { place.turn = 2; place.flip = true; }
    drawing.parts[part.id] = place;
  }
  const sizes = new Map(all.map((p) => { const s = symbolOf(p); return [p.id, { s, width: s.x1 - s.x0 + 60, height: s.y1 - s.y0 + 60 }]; }));
  if (only) {
    for (const part of only) {                              // new ones: beside what is there, near the middle of the view
      const { s, width, height } = sizes.get(part.id), r = svg.getBoundingClientRect(), cx = snap((r.width / 2 - view.x) / view.scale) || 0, cy = snap((r.height / 2 - view.y) / view.scale) || 0;
      const others = all.filter((p) => p !== part && !(only.includes(p) && only.indexOf(p) > only.indexOf(part))).map((p) => ({ at: placeOf(p).at, ...sizes.get(p.id) }));
      const free = (x, y) => others.every((o) => Math.abs(o.at[0] - x) >= (o.width + width) / 2 - 20 || Math.abs(o.at[1] - y) >= (o.height + height) / 2 - 20);
      let best = [cx, cy];
      search: for (let ring = 0; ring < 80; ring++) for (let a = 0; a < Math.max(1, ring * 6); a++) { const angle = (a / Math.max(1, ring * 6)) * 2 * Math.PI, x = snap(cx + Math.cos(angle) * ring * 30), y = snap(cy + Math.sin(angle) * ring * 30); if (free(x, y)) { best = [x, y]; break search; } }
      drawing.parts[part.id].at = best;
    }
    return;
  }
  const places = placeBoxes(all.map((p) => p.id), edges, (id) => sizes.get(id), { gapX: 30, gapY: 10, x0: 0, y0: 0 });
  for (const part of all) { const { s } = sizes.get(part.id); drawing.parts[part.id].at = [snap(places[part.id][0] + 30 - s.x0), snap(places[part.id][1] + 30 - s.y0)]; }
  drawing.links = [];
}

/** The drawn connections: what was drawn as far as it still is one net, and the shortest ones for the rest. */
function linksOf(list, symbols) {
  const net = new Map(), kept = [], parent = new Map();
  const find = (k) => { while (parent.get(k) !== k) k = parent.get(k); return k; };
  for (const n of list) for (const key of n.pins) { net.set(key, n); parent.set(key, key); }
  for (const link of sheet().links) {
    const [a, b] = link;
    if (!net.has(a) || net.get(a) !== net.get(b) || net.get(a).label || find(a) === find(b)) continue;
    parent.set(find(a), find(b));
    kept.push(link);
  }
  for (const n of list) {
    if (n.label || n.pins.length < 2) continue;
    const at = new Map(n.pins.map((k) => [k, pinAt(k, symbols)])), pairs = [];
    n.pins.forEach((a, i) => n.pins.slice(i + 1).forEach((b) => pairs.push([Math.abs(at.get(a).x - at.get(b).x) + Math.abs(at.get(a).y - at.get(b).y), a, b])));
    for (const [, a, b] of pairs.sort((p, q) => p[0] - q[0])) if (find(a) !== find(b)) { parent.set(find(a), find(b)); kept.push([a, b]); }
  }
  sheet().links = kept;
  return kept.map(([a, b]) => ({ a, b, net: net.get(a) }));
}

// -- drawing ---------------------------------------------------------------------------------------------------------------
const applyView = () => root?.setAttribute('transform', `translate(${view.x},${view.y}) scale(${view.scale})`);

export function draw() {
  if (!on || !svg || !host) return;
  svg.replaceChildren();
  watched = []; shown = null;
  const defs = el('defs', {}, svg), grid = el('pattern', { id: 'ck-grid', width: G * 2, height: G * 2, patternUnits: 'userSpaceOnUse' }, defs);
  el('circle', { cx: 0.5, cy: 0.5, r: 0.7, class: 'ck-dot' }, grid);
  root = el('g', {}, svg);
  applyView();
  if (!board() || !parts().length) {
    text(root, 0, 0, board() ? 'An empty circuit: add the first part with “＋ Part”.' : 'No circuit is open: choose one in the list above, “Open a netlist or an LTspice drawing…”, or “New empty board…”.', { class: 'ck-empty' });
    return;
  }
  const missing = parts().filter((p) => !placeOf(p));
  if (missing.length) { const all = missing.length === parts().length; arrange(all ? null : missing); if (all) requestAnimationFrame(fit); }
  el('rect', { x: -4000, y: -4000, width: 12000, height: 12000, fill: 'url(#ck-grid)', class: 'ck-paper' }, root);
  const symbols = new Map(parts().map((p) => [p.id, { ...symbolOf(p), at: placeOf(p).at }])), list = nets(), links = linksOf(list, symbols);
  const wires = el('g', {}, root), flows = el('g', { class: 'ck-flows' }, root), marks = el('g', {}, root), bodies = el('g', {}, root), sel = host.bb.selection;
  route(links, symbols);
  for (const link of links) {
    const chosen = sel?.type === 'link' && sel.a === link.a && sel.b === link.b, d = `M${link.points.map((p) => p.join(',')).join('L')}`;
    const g = el('g', { class: `ck-wire${chosen ? ' selected' : ''}${link.straight ? ' straight' : ''}`, 'data-net': link.net.group, 'data-link': `${link.a}\n${link.b}` }, wires);
    el('path', { d, class: 'ck-hit' }, g);
    const line = el('path', { d, class: 'ck-line' }, g), flow = el('path', { d, class: 'ck-flow' }, flows), far = [...sideOf(sheet().links, link.b, sheet().links.find((l) => l[0] === link.a && l[1] === link.b))];
    link.line = line;
    link.amps = () => (live.bench.on ? far.reduce((sum, key) => sum + pinCurrent(key), 0) : 0);
    watched.push(() => {
      line.style.stroke = colorOf(link.net);
      const amps = link.amps(), size = Math.abs(amps);
      flow.style.display = size > 1e-7 ? '' : 'none';
      if (size > 1e-7) { flow.phase = ((flow.phase || 0) - Math.sign(amps) * Math.min(3, 0.25 + 0.5 * Math.max(0, Math.log10(size / 1e-6)))) % 16; flow.setAttribute('stroke-dashoffset', flow.phase.toFixed(2)); }
    });
  }
  junctions(links, marks);
  for (const part of parts()) drawPart(bodies, part, symbols.get(part.id), sel);
  for (const net of list) for (const key of net.pins) {
    const p = pinAt(key, symbols), chosen = sel?.type === 'pin' && sel.key === key;
    if (net.label) { powerMark(marks, net, key, p, chosen); if (net.pins.length > 1) arrow(marks, p.x - p.d[0] * 6, p.y - p.d[1] * 6, -p.d[0], -p.d[1], () => (live.bench.on ? pinCurrent(key) : 0)); }
    const dot = el('circle', { cx: p.x, cy: p.y, r: net.pins.length > 1 ? 2 : 3, class: `ck-pin${net.pins.length > 1 ? '' : ' open'}${chosen ? ' selected' : ''}`, 'data-pin': key, 'data-net': net.group }, marks);
    el('circle', { cx: p.x, cy: p.y, r: 7, class: 'ck-pin-hit', 'data-pin': key, 'data-net': net.group }, root);
    el('title', {}, dot).textContent = key.replace('|', '.');
  }
  const taken = [...symbols.values()].flatMap((s) => [[s.at[0] + s.x0, s.at[1] + s.y0 - 14, s.at[0] + s.x1, s.at[1] + s.y1 + 14], [s.at[0] + s.x1, s.at[1] - 14, s.at[0] + s.x1 + 50, s.at[1] + 14]]);
  for (const net of list) netText(marks, net, links, symbols, taken);
  for (const link of links) currentArrow(marks, link, taken);
  shown = { symbols, links, list, ghost: el('path', { class: 'ck-ghost' }, root) };
  scopePanel();
  update();
}

function route(links, symbols) {
  const boxes = [...symbols.values()].map((s) => ({ x0: s.at[0] + s.x0, y0: s.at[1] + s.y0, x1: s.at[0] + s.x1, y1: s.at[1] + s.y1 }));
  for (const link of links) Object.assign(link, { S: pinAt(link.a, symbols), T: pinAt(link.b, symbols) });
  const key = JSON.stringify([boxes, links.map((l) => [l.a, l.b, l.S, l.T, l.net.group])]);
  if (routes.key !== key) {
    const tracks = new Tracks(), length = (l) => Math.abs(l.S.x - l.T.x) + Math.abs(l.S.y - l.T.y), ways = new Map();
    const settings = { margin: 10, lane: 10, stub: 10, bend: 25, crossing: 25 };
    for (const link of [...links].sort((p, q) => length(p) - length(q))) {
      const { S, T } = link, facing = S.d[0] === -T.d[0] && S.d[1] === -T.d[1] && (S.d[0] ? S.y === T.y && (T.x - S.x) * S.d[0] >= 0 : S.x === T.x && (T.y - S.y) * S.d[1] >= 0);
      const points = facing && length(link) <= 20 ? [[S.x, S.y], [T.x, T.y]] : drag?.moved ? null : routeAround(S, T, boxes, { ...settings, net: link.net.group, tracks, leave: S.d, arrive: T.d.map((v) => -v) });
      if (points) tracks.add(points, link.net.group);
      ways.set(`${link.a}\n${link.b}`, points);
    }
    routes = { key, ways };
  }
  for (const link of links) {
    const points = routes.ways.get(`${link.a}\n${link.b}`);
    link.straight = !points;
    link.points = points || [[link.S.x, link.S.y], [link.T.x, link.T.y]];
  }
}

// a dot where three or more pieces of a net meet
function junctions(links, layer) {
  const byNet = new Map();
  for (const link of links) { if (!byNet.has(link.net)) byNet.set(link.net, []); byNet.get(link.net).push(link.points); }
  for (const [net, ways] of byNet) {
    const pieces = ways.flatMap((points) => points.slice(1).map((p, k) => [points[k], p])), seen = new Set();
    for (const [x, y] of ways.flat()) {
      if (seen.has(`${x},${y}`)) continue;
      seen.add(`${x},${y}`);
      const ways_ = new Set();
      for (const [[ax, ay], [bx, by]] of pieces) {
        if (ay === by && ay === y && x >= Math.min(ax, bx) && x <= Math.max(ax, bx)) { if (x > Math.min(ax, bx)) ways_.add('l'); if (x < Math.max(ax, bx)) ways_.add('r'); }
        if (ax === bx && ax === x && y >= Math.min(ay, by) && y <= Math.max(ay, by)) { if (y > Math.min(ay, by)) ways_.add('u'); if (y < Math.max(ay, by)) ways_.add('d'); }
      }
      if (ways_.size > 2) { const dot = el('circle', { cx: x, cy: y, r: 3, class: 'ck-junction', 'data-net': net.group }, layer); watched.push(() => { dot.style.fill = colorOf(net); }); }
    }
  }
}

function powerMark(layer, net, key, p, chosen) {
  const g = el('g', { class: `ck-power${chosen ? ' selected' : ''}`, 'data-pin': key, 'data-net': net.group }, layer), [dx, dy] = p.d;
  if (net.name === '0') {                                  // always hangs down; from a pin that looks up it goes round the corner
    const x = p.x + dx * 10 + (dy < 0 ? 10 : 0), y = p.y + (dy < 0 ? 0 : 10);
    el('path', { d: `M${p.x},${p.y}${dx ? `H${x}` : ''}${dy < 0 ? `v-6H${x}` : ''}V${y}M${x - 8},${y}h16M${x - 5},${y + 3.5}h10M${x - 2},${y + 7}h4` }, g);
    el('rect', { x: x - 9, y: Math.min(p.y, y - 10), width: 18, height: 20, class: 'ck-area' }, g);
    return;
  }
  const name = net.name, width = name.length * 6.2 + 8;
  if (dx) {
    const x = p.x + dx * 6, side = dx > 0 ? x : x - width;
    el('path', { d: `M${p.x},${p.y}H${x}M${side},${p.y - 7}h${width}v14h${-width}Z` }, g);
    text(g, side + width / 2, p.y + 3.5, name, { 'text-anchor': 'middle' });
  } else {
    const y = p.y + dy * 10;
    el('path', { d: `M${p.x},${p.y}V${y}M${p.x - 8},${y}h16` }, g);
    text(g, p.x, y + (dy < 0 ? -4 : 11), name, { 'text-anchor': 'middle' });
  }
}

// the name of a net, and its voltage while it runs, at its longest straight piece
function netText(layer, net, links, symbols, taken) {
  if (net.name === '0' || net.pins.length < 2) return;
  // the longest piece where the text is on no symbol, no text beside one and no other name
  const wide = 34 + (own(net.name) ? net.name.length * 5 : 0), spots = [];
  for (const link of links) if (link.net === net) link.points.slice(1).forEach(([bx, by], k) => {
    const [ax, ay] = link.points[k], size = Math.abs(ax - bx) * 1.5 + Math.abs(ay - by);
    for (const share of [0.5, 0.25, 0.75]) {
      const x = ax + (bx - ax) * share, y = ay + (by - ay) * share;
      spots.push(ay === by ? { size, at: [x, y - 4, 'middle'], box: [x - wide / 2, y - 13, x + wide / 2, y - 2] } : { size, at: [ax + 4, y, 'start'], box: [ax + 3, y - 9, ax + wide, y + 3] });
    }
  });
  if (net.label) { const [id] = (net.pins.find((k) => ['supply', 'battery'].includes(partOf(k.slice(0, k.indexOf('|'))).type)) || net.pins[0]).split('|'), key = net.pins.find((k) => k.startsWith(`${id}|`)), p = pinAt(key, symbols); spots.push({ size: 1, at: [p.x - 12, p.y - 8, 'end'], box: [0, 0, 0, 0] }); }
  if (!spots.length) return;
  spots.sort((p, q) => q.size - p.size);
  const clear = ({ box: [x0, y0, x1, y1] }) => !taken.some(([a0, b0, a1, b1]) => x0 < a1 && x1 > a0 && y0 < b1 && y1 > b0);
  const best = spots.find(clear) || spots[0], place = best.at;
  taken.push(best.box);
  const label = text(layer, place[0], place[1], '', { 'text-anchor': place[2], class: 'ck-net', 'data-net': net.group });
  watched.push(() => { const volts = live.voltsOf(net.group); label.textContent = [own(net.name) && !net.label ? net.name : '', volts ? host.engineering(volts[1], 'V') : ''].filter(Boolean).join(' '); });
}

// Which way the current flows (from plus to minus): a triangle that turns round with it, gone without a current.
const NO_CURRENT = 1e-7;
function arrow(layer, x, y, dx, dy, amps) {
  const turned = Math.atan2(dy, dx) * 180 / Math.PI, mark = el('path', { d: 'M-4.5,-4.5L5,0L-4.5,4.5Z', class: 'ck-arrow' }, layer);
  watched.push(() => { const i = amps(); mark.style.display = Math.abs(i) > NO_CURRENT ? '' : 'none'; mark.setAttribute('transform', `translate(${x},${y}) rotate(${i < 0 ? turned + 180 : turned})`); });
}
function currentArrow(layer, link, taken) {
  let best = null;                                         // on the longest piece; the voltage stands at its middle
  link.points.slice(1).forEach((b, k) => { const a = link.points[k], size = Math.abs(a[0] - b[0]) + Math.abs(a[1] - b[1]); if (!best || size > best.size) best = { a, b, size }; });
  if (!best?.size) return;
  const { a, b, size } = best, dx = Math.sign(b[0] - a[0]), dy = Math.sign(b[1] - a[1]), spots = size < 24 ? [0.5] : [0.3, 0.7, 0.5, 0.15, 0.85];
  const at = (share) => [a[0] + (b[0] - a[0]) * share, a[1] + (b[1] - a[1]) * share], area = ([x, y]) => (dx ? [x - 18, y + 3, x + 18, y + 14] : [x - 42, y - 6, x - 4, y + 6]);
  const clear = (share) => { const [x0, y0, x1, y1] = area(at(share)); return !taken.some(([p, q, r, s]) => x0 < r && x1 > p && y0 < s && y1 > q); }, share = spots.find(clear), [x, y] = at(share ?? spots[0]);
  arrow(layer, x, y, dx, dy, link.amps);
  if (share === undefined || size < 24) return;            // no room for the number: the panel and the pointer tell it
  taken.push(area([x, y]));
  const label = text(layer, dx ? x : x - 6, dx ? y + 13 : y + 3, '', { 'text-anchor': dx ? 'middle' : 'end', class: 'ck-amps' });
  watched.push(() => { const i = Math.abs(link.amps()); label.textContent = i > NO_CURRENT ? host.engineering(i, 'A') : ''; });
}

const GLOW = { LED_RED: '#ff2a1a', LED_GREEN: '#25e04a', LED_YELLOW: '#ffd21a', LED_BLUE: '#3a7bff', LED_WHITE: '#fff6d8' };
function drawPart(layer, part, s, sel) {
  const [x, y] = s.at, g = el('g', { class: `ck-part${sel?.type === 'part' && sel.id === part.id ? ' selected' : ''}`, 'data-part': part.id, transform: `translate(${x},${y})` }, layer);
  el('rect', { x: s.x0, y: s.y0, width: s.x1 - s.x0, height: s.y1 - s.y0, class: 'ck-area' }, g);
  const body = el('g', { transform: s.transform }, g);
  for (const d of s.paths) el('path', { d }, body);
  for (const d of s.solid) el('path', { d, class: 'solid' }, body);
  if (s.lamp) {
    const lamp = el('path', { d: s.lamp, class: 'lamp' }, body), glow = GLOW[String(part.spice?.model || '').toUpperCase()] || '#ff2a1a';
    watched.push(() => { const amps = Math.max(0, live.current(part) || 0), share = Math.min(1, Math.sqrt(amps / 0.015)); lamp.style.fill = share > 0.03 ? glow : ''; lamp.style.fillOpacity = share > 0.03 ? 0.25 + 0.75 * share : ''; });
  }
  for (const t of s.texts) { const [tx, ty] = s.turnPoint([t.at[0], t.at[1] - 3]); text(g, tx, ty + 3, t.text, { 'text-anchor': s.flip !== (s.turn === 2) && t.anchor !== 'middle' ? { start: 'end', end: 'start' }[t.anchor] : t.anchor, class: 'ck-inner' }); }
  const lines = [part.ref, host.label(part) || part.spice?.model || part.value || ''].filter(Boolean), wide = s.x1 - s.x0 > s.y1 - s.y0 && part.pins.length === 2;
  if (wide) { text(g, 0, s.y0 - 4, lines[0], { 'text-anchor': 'middle', class: 'ck-ref' }); if (lines[1]) text(g, 0, s.y1 + 12, short(lines[1]), { 'text-anchor': 'middle', class: 'ck-value' }); }
  else { const tx = s.x1 + 5, ty = part.pins.length > 3 ? s.y0 + 2 : -2; text(g, tx, ty, lines[0], { class: 'ck-ref' }); if (lines[1]) text(g, tx, ty + 12, short(lines[1]), { class: 'ck-value' }); }
  const cross = el('path', { d: `M${s.x0},${s.y0}L${s.x1},${s.y1}M${s.x1},${s.y0}L${s.x0},${s.y1}`, class: 'ck-burnt' }, g);
  watched.push(() => { cross.style.display = live.bench.failed[part.id] ? '' : 'none'; });
}
const short = (value) => (value.length > 18 ? `${value.slice(0, 17)}…` : value);

const pinCurrent = (key) => { const at = key.indexOf('|'); return live.bench.parts[key.slice(0, at)]?.[key.slice(at + 1)]?.i || 0; };
function colorOf(net) {
  const volts = live.voltsOf(net.group);
  if (!volts) return '';
  const share = Math.max(-1, Math.min(1, volts[1] / live.bench.top));
  return Math.abs(share) < 0.02 ? '#7a828a' : share > 0 ? `hsl(${130 - 5 * share} ${30 + 60 * share}% ${46 - 12 * share}%)` : `hsl(4 ${40 - 40 * share}% 48%)`;
}

/** New values while it runs. */
export function update() {
  if (!on) return;
  for (const work of watched) work();
  const scope = $('ck-scope');
  if (live.instruments().scope && scope) scope.getContext('2d').drawImage(live.drawScope(host.engineering), 0, 0, scope.width, scope.height);
}
function scopePanel() {
  let scope = $('ck-scope');
  const wanted = !!live.instruments().scope;
  if (wanted && !scope) { scope = document.createElement('canvas'); Object.assign(scope, { id: 'ck-scope', width: 800, height: 520, title: 'Click a net, then a channel in the panel on the right' }); $('breadboard-wrap').append(scope); }
  if (!wanted) scope?.remove();
}

export function fit() {
  if (!board() || !shown || !svg.clientWidth) return;
  const all = [...shown.symbols.values()], x0 = Math.min(...all.map((s) => s.at[0] + s.x0)) - 70, x1 = Math.max(...all.map((s) => s.at[0] + s.x1)) + 90, y0 = Math.min(...all.map((s) => s.at[1] + s.y0)) - 50, y1 = Math.max(...all.map((s) => s.at[1] + s.y1)) + 50;
  view.scale = Math.max(0.15, Math.min(2.2, svg.clientWidth / (x1 - x0), svg.clientHeight / (y1 - y0)));
  view.x = (svg.clientWidth - (x1 - x0) * view.scale) / 2 - x0 * view.scale;
  view.y = (svg.clientHeight - (y1 - y0) * view.scale) / 2 - y0 * view.scale;
  applyView();
}

// -- mouse and keys -----------------------------------------------------------------------------------------------------------
const toWorld = (e) => { const r = svg.getBoundingClientRect(); return [(e.clientX - r.left - view.x) / view.scale, (e.clientY - r.top - view.y) / view.scale]; };
const under = (e) => { const target = document.elementFromPoint(e.clientX, e.clientY), at = (name) => target?.closest?.(`[data-${name}]`)?.dataset[name]; return { pin: at('pin'), link: at('link'), part: at('part') }; };

function onDown(e) {
  if (!board() || e.button > 1) return;
  const at = toWorld(e), hit = under(e);
  if (waves.on && e.button === 0) { const name = hit.pin || hit.link?.split('\n')[0]; if (waves.probe({ net: name && netOf(name)?.name, part: hit.part && partOf(hit.part) }, e)) { e.preventDefault(); return; } }
  svg.focus();
  closeMenu();
  if (e.button === 1 || !(hit.pin || hit.link || hit.part)) { if (e.button === 0) host.select(null); drag = { kind: 'pan', x: e.clientX - view.x, y: e.clientY - view.y }; return; }
  if (hit.pin) { drag = { kind: 'wire', from: hit.pin, start: at, x: e.clientX, y: e.clientY }; return; }
  if (hit.link) { const [a, b] = hit.link.split('\n'); host.select({ type: 'link', a, b }); return; }
  const part = partOf(hit.part);
  host.select({ type: 'part', id: part.id });
  if (live.bench.on && ['button', 'slide_switch'].includes(part.type)) {                      // while it runs, a click works the switch
    live.control(part, part.type === 'button' ? 1 : 1 - live.position(part)); draw();
    if (part.type === 'button') window.addEventListener('mouseup', () => { live.control(part, 0); draw(); }, { once: true });
    return;
  }
  drag = { kind: 'part', part, start: at, from: [...placeOf(part).at] };
}

function onMove(e) {
  if (!on) return;
  if (!drag) { hover(e); return; }
  const [x, y] = toWorld(e);
  if (drag.kind === 'pan') { view.x = e.clientX - drag.x; view.y = e.clientY - drag.y; applyView(); return; }
  if (drag.kind === 'part') {
    const to = [snap(drag.from[0] + x - drag.start[0]), snap(drag.from[1] + y - drag.start[1])], place = placeOf(drag.part);
    if (to[0] === place.at[0] && to[1] === place.at[1]) return;
    if (!drag.moved) host.snapshot();
    drag.moved = true;
    place.at = to;
    draw();
    return;
  }
  if (Math.hypot(e.clientX - drag.x, e.clientY - drag.y) > 4) drag.moved = true;
  const from = pinAt(drag.from, shown.symbols), hit = under(e), to = hit.pin && hit.pin !== drag.from ? pinAt(hit.pin, shown.symbols) : { x, y };
  drag.to = hit.pin && hit.pin !== drag.from ? hit.pin : hit.link ? nearestEnd(hit.link, x, y) : null;
  shown.ghost.setAttribute('d', drag.moved ? `M${from.x},${from.y}${from.d[0] ? `H${(from.x + to.x) / 2}V${to.y}H${to.x}` : `V${(from.y + to.y) / 2}H${to.x}V${to.y}`}` : '');
  shown.ghost.classList.toggle('ok', !!drag.to);
}
const nearestEnd = (link, x, y) => { const [a, b] = link.split('\n'), p = pinAt(a, shown.symbols), q = pinAt(b, shown.symbols); return Math.hypot(p.x - x, p.y - y) < Math.hypot(q.x - x, q.y - y) ? a : b; };

function onUp(e) {
  const d = drag;
  drag = null;
  if (!d || !on) return;
  if (d.kind === 'part' && d.moved) { host.dirty(); draw(); host.inspector(); }
  if (d.kind !== 'wire') return;
  shown.ghost.setAttribute('d', '');
  if (!d.moved) return host.select({ type: 'pin', key: d.from });
  if (d.to) connect(d.from, d.to); else if (svg.contains(e.target)) dropMenu(e, d.from);
}

// a wire let go on the empty sheet ends in ground, the supply or a name
function dropMenu(e, key) {
  const r = $('breadboard-wrap').getBoundingClientRect(), menu = document.createElement('div'), supply = board().supply;
  menu.id = 'ck-menu';
  Object.assign(menu.style, { left: `${e.clientX - r.left}px`, top: `${e.clientY - r.top}px` });
  const item = (label, work) => { const b = document.createElement('button'); b.textContent = label; b.onclick = () => { closeMenu(); work(); }; menu.append(b); };
  item('Ground', () => rename(key, '0'));
  if (supply) item(`Supply (${supply})`, () => rename(key, supply));
  item('Net with a name…', async () => { const name = (await askText({ title: 'Name the net', label: 'Name of the net. The name of another net connects to it.' }))?.trim(); if (name) labelled(key, name); });
  $('breadboard-wrap').append(menu);
}
const closeMenu = () => $('ck-menu')?.remove();
function labelled(key, name) { sheet().labels[name.trim().replace(/\s+/g, '_')] = true; return rename(key, name); }

function hover(e) {
  if (!svg.contains(e.target)) return;
  const net = e.target.closest?.('[data-net]')?.dataset.net || '';
  if (net === hover.net) return;
  hover.net = net;
  svg.querySelectorAll('.hover').forEach((x) => x.classList.remove('hover'));
  if (net) svg.querySelectorAll('[data-net]').forEach((x) => { if (x.dataset.net === net) x.classList.add('hover'); });
}

function turn(mirror) {
  const sel = host.bb.selection, part = sel?.type === 'part' && partOf(sel.id);
  if (!part) return;
  host.snapshot();
  const place = placeOf(part);
  if (mirror) { place.flip = !place.flip; place.turn = (4 - (place.turn || 0)) % 4; } else place.turn = ((place.turn || 0) + 1) % 4;
  host.dirty();
  draw();
}

export function remove() {
  const sel = host.bb.selection;
  if (sel?.type === 'part') return host.remove();
  if (sel?.type === 'link') { host.bb.selection = null; cut(sel.a, sel.b); }
  if (sel?.type === 'pin') { host.bb.selection = null; takeOff(sel.key); }
}

function onKey(e) {
  if (e.key === 'Delete' || e.key === 'Backspace') { e.preventDefault(); remove(); }
  else if ((e.ctrlKey || e.metaKey) && e.key === 'z') { e.preventDefault(); host.undo(); }
  else if (e.ctrlKey || e.metaKey || e.altKey) return;
  else if (e.key === 'r' || e.key === 'R') turn(false);
  else if (e.key === 'm' || e.key === 'M') turn(true);
  else if (e.key === 'f' || e.key === 'F') fit();
  else if (e.key === 'Escape') { drag = null; closeMenu(); host.select(null); }
}

export function arrangeAll() { if (!board() || !parts().length) return; host.snapshot(); arrange(); host.dirty(); draw(); fit(); }

// the right mouse button: what can be done with the part, the pin or the wire under it
function menu(e) {
  if (!board()) return;
  const r = svg.getBoundingClientRect(), x = e?.clientX ?? r.left + r.width / 2, y = e?.clientY ?? r.top + 60, hit = e ? under(e) : {}, supply = board().supply;
  closeMenu();
  if (hit.pin) host.select({ type: 'pin', key: hit.pin });
  else if (hit.link) { const [a, b] = hit.link.split('\n'); host.select({ type: 'link', a, b }); }
  else if (hit.part) host.select({ type: 'part', id: partOf(hit.part).id });
  else if (e) host.select(null);
  const sel = host.bb.selection, part = sel?.type === 'part' && partOf(sel.id), key = sel?.type === 'pin' ? sel.key : sel?.type === 'link' ? sel.a : null, net = key && netOf(key);
  const properties = { label: 'Properties', work: () => { const panel = $('inspector'); host.inspector(); panel.scrollTop = 0; panel.classList.remove('flash'); void panel.offsetWidth; panel.classList.add('flash'); panel.querySelector('input:not([type=checkbox]), select')?.focus({ preventScroll: true }); } };
  const named = { label: 'Name the net…', work: async () => { const name = await askText({ title: 'Name the net', label: 'Name of the net. The name of another net connects to it.', value: net.name === '0' ? 'GND' : own(net.name) ? net.name : '' }); if (name?.trim()) labelled(key, name); } };
  const items = part ? [[...new Set([part.ref || part.id, host.label?.(part)])].filter(Boolean).join(' · '), properties, null, { label: 'Turn', keys: 'R', work: () => turn(false) }, { label: 'Mirror', keys: 'M', work: () => turn(true) }, null, { label: 'Delete', keys: 'Del', danger: true, work: remove }]
    : net ? [sel.type === 'pin' ? key.replace('|', '.') : `Net ${net.name === '0' ? 'GND' : net.name}`, properties, named, null, { label: 'Connect to ground', off: net.name === '0', work: () => rename(key, '0') }, supply && { label: `Connect to the supply (${supply})`, off: net.name === supply, work: () => rename(key, supply) }, null,
      { label: sel.type === 'pin' ? 'Take this pin off the net' : 'Remove this connection', keys: 'Del', danger: true, off: net.pins.length < 2, work: remove }]
    : [{ label: 'Undo', keys: 'Ctrl+Z', work: () => host.undo() }, null, { label: 'Arrange', work: arrangeAll }, { label: 'Fit to the window', keys: 'F', work: fit }, { label: styleNow() === 'iec' ? 'American symbols (ANSI)' : 'European symbols (IEC)', work: () => { setStyle(styleNow() === 'iec' ? 'ansi' : 'iec'); const list = $('bb-style'); if (list) list.value = styleNow(); } }];
  const plots = waves.menuItems(net?.name, part);
  if (plots.length) items.splice(1, 0, ...plots);
  openMenu(x, y, items, svg);
}

function bind() {
  if (!svg) return;
  onRightClick(svg, menu);
  svg.addEventListener('mousedown', onDown);
  window.addEventListener('mousemove', onMove);
  window.addEventListener('mouseup', onUp);
  svg.addEventListener('keydown', onKey);
  svg.addEventListener('wheel', (e) => {
    e.preventDefault();
    const r = svg.getBoundingClientRect(), mx = e.clientX - r.left, my = e.clientY - r.top, s = Math.max(0.15, Math.min(6, view.scale * Math.exp(-e.deltaY * 0.0015)));
    view.x = mx - ((mx - view.x) * s) / view.scale; view.y = my - ((my - view.y) * s) / view.scale; view.scale = s;
    applyView();
  }, { passive: false });
}

// -- the panel on the right -----------------------------------------------------------------------------------------------------
/** The inspector for a connection or a pin; false for everything else (breadboard.js shows that). */
export function panel(body, html, field) {
  const sel = host.bb.selection, key = sel?.type === 'link' ? sel.a : sel?.type === 'pin' ? sel.key : null, net = key && netOf(key);
  if (!net) return false;
  const name = html('input', { value: net.name === '0' ? 'GND' : own(net.name) ? net.name : '', placeholder: 'no name yet', 'data-ck': 'name', onchange: (e) => rename(key, e.target.value) });
  const label = html('input', { type: 'checkbox', checked: net.label, onchange: (e) => { host.snapshot(); sheet().labels[net.name] = e.target.checked; host.dirty(); draw(); } });
  const volts = live.voltsOf(net.group), hole = holeOf(net);
  const channel = (k) => html('button', { 'data-ck': `ch${k + 1}`, style: `border-bottom:3px solid ${live.CHANNELS[k]}`, onclick: () => { const set = board().bench ??= {}; set.scope ??= { channels: 2, ch: [] }; set.scope.ch[k] = hole; set.scope.channels = Math.max(set.scope.channels || 2, k + 1); host.dirty(); host.instruments(); draw(); } }, `CH${k + 1}`);
  body.append(html('h3', {}, sel.type === 'pin' ? key.replace('|', '.') : 'Connection'),
    field('net', name), net.pins.length > 1 && net.name !== '0' ? field('as labels', label) : '',
    sel.type === 'link' && live.bench.on ? field('current', html('span', { 'data-ck': 'amps' }, currentText(sel))) : sel.type === 'pin' && live.bench.on ? field('current', html('span', { 'data-ck': 'amps' }, `${host.engineering(Math.abs(pinCurrent(key)), 'A')} ${pinCurrent(key) >= 0 ? 'into' : 'out of'} ${key.split('|')[0]}`)) : '',
    volts ? field('voltage', html('span', {}, `${host.engineering(volts[1], 'V')} (${host.engineering(volts[2], 'V')} … ${host.engineering(volts[3], 'V')})`)) : '',
    html('h4', {}, `Pins (${net.pins.length})`), html('div', { class: 'note' }, net.pins.map((k) => k.replace('|', '.')).join(', ')),
    hole ? html('h4', {}, 'Oscilloscope') : '', hole ? html('div', { class: 'bb-actions' }, [0, 1, 2, 3].map(channel)) : '',
    html('div', { class: 'bb-actions' }, net.pins.length > 1 ? html('button', { onclick: remove, title: 'Del' }, sel.type === 'pin' ? 'Take this pin off the net' : '🗑 Remove this connection') : ''),
    html('div', { class: 'note' }, 'Drag from a pin to a pin or a wire to connect them; let go on the empty sheet for ground, the supply or a named net. Nets with the same name are connected.'));
  return true;
}
const currentText = (sel) => { const link = shown.links.find((l) => l.a === sel.a && l.b === sel.b), i = link?.amps() || 0, name = (k) => k.replace('|', '.'); return Math.abs(i) > NO_CURRENT ? `${host.engineering(Math.abs(i), 'A')}, ${name(i > 0 ? sel.a : sel.b)} → ${name(i > 0 ? sel.b : sel.a)}` : 'none'; };
function holeOf(net) {
  for (const key of net.pins) { const at = key.indexOf('|'), part = partOf(key.slice(0, at)), pin = part.pins.find((p) => p.name === key.slice(at + 1)); if (part.module) return `m:${part.id}:${pin.name}`; if (pin.hole) return pin.hole; }
  return null;
}
export const setStyle = (style) => { if (!board()) return; sheet().style = style; host.dirty(); draw(); };
export const styleNow = () => board()?.drawing?.style || 'iec';
