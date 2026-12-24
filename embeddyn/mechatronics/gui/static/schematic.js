// Schematic editor (SVG): parts with pins, wires, pan/zoom, drag & drop from the library.
// Large drawings: parts gather in groups (clusters.js) that collapse to one box; wires run square, and the wires
// leaving one pin (or reaching one) share a trunk with junction dots.
// Selection: a click selects one part, wire or group; Shift/Ctrl+click adds or removes; dragging on the empty sheet
// draws a selection box (left to right: what is wholly inside, right to left: what it touches). The middle or right
// button, or Alt+drag, pans. Ctrl+G makes a group of the selection, Ctrl+Shift+G takes a hand-made group apart.
import * as scope from './systree.js';
import { connect, deleteNode, deleteWire } from './ops.js';
import { placePart } from './place.js';
import { drawLegend } from './legend.js';
import { batch, emit, findNode, findPort, formatValue, GLYPHS, markDirty, nodeColor, on, stepBack, signalUnit, signalValue, state } from './store.js';
import { Tracks, hitsBox, routeAround } from './autoroute.js';
import { connectStacked, repeatDialog } from './groups.js';
import { quickAdd } from './quickadd.js';
import { onRightClick } from './contextmenu.js';
import { schematicMenu } from './schematicmenu.js';
import { BIG, FRAME_HEAD, FRAME_PAD, HAND, bbox, clusterMode, computeGroups, flow, handGroups, isCollapsed, setCollapsed } from './clusters.js';

const NS = 'http://www.w3.org/2000/svg';
const HEAD = 36, PITCH = 20, PAD = 10, GROUP_W = 250, LANE = 10;
const svg = document.getElementById('schematic');
const view = { x: 20, y: 20, scale: 1 };
let root, frameLayer, wireLayer, nodeLayer, dragLayer;
let valueTags = [];          // [{el, signal}]
let busTags = [];            // [{el, topic}]: live traffic of bus nodes
let busTraffic = {};         // topic -> {frames, rate_hz, lost, errors, impaired}
let showValues = true;
let clusters = { mode: 'off', groups: [], of: new Map() };
let collapsedBox = new Map(); // group id -> the box drawn for it (a node-like object)
let moving = false;            // parts are being dragged
let hiddenIn = new Map();     // node id -> the box of the collapsed group it is in
let drawn = [];               // what is on the sheet (nodes, boxes, frames) for Fit: {x0, y0, x1, y1, kind, id}
let drawnWires = [];          // the wires as drawn, for the selection box: {id, S, T}

const el = (tag, attrs = {}, parent) => {
  const e = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v);
  if (parent) parent.appendChild(e);
  return e;
};

// -- selection ---------------------------------------------------------------------------------------------------
const KEYS = { node: 'nodes', wire: 'wires', group: 'groups' };
export function selected() {
  const s = state.selection;
  if (!s) return { nodes: [], wires: [], groups: [] };
  if (s.type === 'many') return { nodes: [...s.nodes], wires: [...s.wires], groups: [...s.groups] };
  return { nodes: s.type === 'node' ? [s.id] : [], wires: s.type === 'wire' ? [s.id] : [], groups: s.type === 'group' ? [s.id] : [] };
}
const isSelected = (type, id) => selected()[KEYS[type]].includes(id);
const additive = (e) => e.shiftKey || e.ctrlKey || e.metaKey;

/** One item as {type, id} (what the rest of the Lab reads), several as {type: 'many', nodes, wires, groups}. */
export function setSelection(sel) {
  const total = sel.nodes.length + sel.wires.length + sel.groups.length;
  state.selection = total === 0 ? null
    : total > 1 ? { type: 'many', nodes: sel.nodes, wires: sel.wires, groups: sel.groups }
      : sel.nodes.length ? { type: 'node', id: sel.nodes[0] } : sel.wires.length ? { type: 'wire', id: sel.wires[0] } : { type: 'group', id: sel.groups[0] };
  emit('selection');
  render();
}

function toggleSelected(type, id) {
  const sel = selected();
  const list = sel[KEYS[type]];
  const at = list.indexOf(id);
  if (at >= 0) list.splice(at, 1); else list.push(id);
  setSelection(sel);
}

/** Every part the selection holds: its parts, and the parts of its groups. */
export function selectedNodeIds() {
  const sel = selected();
  const ids = new Set(sel.nodes);
  for (const id of sel.groups) for (const member of clusters.groups.find((g) => g.id === id)?.members || []) ids.add(member);
  return [...ids].filter((id) => findNode(id));
}

export function selectAll() {
  if (!state.graph) return;
  setSelection({ nodes: state.graph.nodes.filter((n) => !hiddenIn.has(n.id)).map((n) => n.id),
                 wires: drawnWires.map((w) => w.id), groups: [...collapsedBox.keys()] });
}

// -- groups made by hand ---------------------------------------------------------------------------------------------
/** A group of the selected parts (taken out of the groups they were in); selects it. */
export function groupSelection(label) {
  const ids = selectedNodeIds();
  if (!ids.length || !state.graph) return null;
  const view = state.graph.view = state.graph.view || {};
  // a hand-made group grown by more parts keeps its name
  const absorbed = selected().groups.filter((id) => id.startsWith(HAND)).map((id) => handGroups(state.graph).find((g) => HAND + g.id === id));
  if (!(label || '').trim() && absorbed.length === 1 && absorbed[0]) label = absorbed[0].label;
  const others = handGroups(state.graph).map((g) => ({ ...g, members: g.members.filter((id) => !ids.includes(id)) }))
    .filter((g) => g.members.length);
  const taken = new Set(others.map((g) => g.id));
  let n = 1;
  while (taken.has(`g${n}`)) n++;
  const group = { id: `g${n}`, label: (label || '').trim() || `Group ${n}`, members: ids };
  view.groups = [...others, group];
  reflowIfArranged();
  markDirty();
  setSelection({ nodes: [], wires: [], groups: [HAND + group.id] });
  return HAND + group.id;
}

/** Take a hand-made group apart; its parts stay selected. */
export function ungroup(groupId) {
  if (!state.graph || !groupId.startsWith(HAND)) return;
  const group = handGroups(state.graph).find((g) => HAND + g.id === groupId);
  if (!group) return;
  state.graph.view.groups = handGroups(state.graph).filter((g) => g !== group);
  if (state.graph.view.collapsed) delete state.graph.view.collapsed[groupId];
  markDirty();
  setSelection({ nodes: group.members.filter((id) => findNode(id)), wires: [], groups: [] });
}

export function renameGroup(groupId, label) {
  const group = state.graph && handGroups(state.graph).find((g) => HAND + g.id === groupId);
  if (!group || !label.trim()) return;
  group.label = label.trim();
  markDirty();
  emit('selection');
}

/** Delete every selected part and wire (a group's parts with it). */
export function deleteSelection() {
  const wires = selected().wires, nodes = selectedNodeIds();
  const bus = (id) => findNode(id)?.kind === 'bus';
  batch(() => {
  for (const id of wires) if (state.graph.wires.some((w) => w.id === id && w.kind !== 'bus')) deleteWire(id);
  for (const id of nodes.filter((id) => !bus(id))) deleteNode(id);
  for (const id of wires) if (state.graph.wires.some((w) => w.id === id)) deleteWire(id);      // bus wires: a regraph
  for (const id of nodes.filter(bus)) deleteNode(id);
  });
  state.selection = null;
  emit('selection');
}

const LABEL_CHAR = 6.1;                       // average advance of a .pin-label character
export function nodeSize(node) {
  const ins = node.ports.filter((p) => p.direction === 'in').length;
  const outs = node.ports.filter((p) => p.direction === 'out').length;
  if (node.kind === 'group') return { width: GROUP_W, height: HEAD + (node.group.stack ? Math.max(ins, outs) + node.lines.length : Math.max(ins, outs, node.lines.length, 1)) * PITCH + PAD };
  const wide = node.kind === 'instance' && node.ports.some((p) => !p.mappable && p.kind !== 'event');
  let width = node.kind === 'terminal' ? 170 : node.kind === 'bus' ? 150 : node.kind === 'instance' ? (wide ? 250 : 210) : 160;
  if (node.kind === 'instance') {             // room for the longest input and output labels side by side
    const longest = (dir) => Math.max(0, ...node.ports.filter((p) => p.direction === dir).map((p) => pinLabel(node, p).length));
    width = Math.min(440, Math.max(width, Math.ceil(((longest('in') + longest('out')) * LABEL_CHAR + 34) / 10) * 10));
  }
  return { width, height: HEAD + Math.max(ins, outs, 1) * PITCH + PAD + (node.kind === 'bus' ? 16 : 0) };
}

function pinLabel(node, port) {
  let text = port.mappable || node.kind !== 'instance' ? port.name : (port.signal || port.name);
  if (port.display) text = port.display;
  if (node.kind === 'terminal') text = port.signal;
  if (port.kind === 'event' && node.kind === 'instance') text = `⇄ ${port.name.replace(/^event:/, '')}${port.signal ? ' · ' + port.signal : ''}`;
  if (node.kind === 'bus') text = port.name === 'tx' ? 'from boards' : 'to boards';
  if (text.length > 28) text = '…' + text.slice(-27);
  return text;
}

export function pinPosition(node, portName) {
  const { width } = nodeSize(node);
  const port = node.ports.find((p) => p.name === portName);
  if (!port) return { x: node.x, y: node.y };
  const list = node.ports.filter((p) => p.direction === port.direction);
  const index = list.indexOf(port);
  const y = node.y + HEAD + PITCH / 2 + index * PITCH;
  return port.direction === 'in' ? { x: node.x - 14, y } : { x: node.x + width + 14, y };
}

function wirePath(a, b) {
  const dx = Math.max(40, Math.abs(b.x - a.x) / 2);
  return `M${a.x},${a.y} C${a.x + dx},${a.y} ${b.x - dx},${b.y} ${b.x},${b.y}`;
}

export function toWorld(event) {
  const rect = svg.getBoundingClientRect();
  return { x: (event.clientX - rect.left - view.x) / view.scale, y: (event.clientY - rect.top - view.y) / view.scale };
}

function applyView() {
  root?.setAttribute('transform', `translate(${view.x},${view.y}) scale(${view.scale})`);
  const g = 10 * view.scale;
  svg.style.backgroundImage =
    `linear-gradient(#e4e6dc 1px, transparent 1px), linear-gradient(90deg, #e4e6dc 1px, transparent 1px),` +
    `linear-gradient(#d3d6c8 1px, transparent 1px), linear-gradient(90deg, #d3d6c8 1px, transparent 1px)`;
  svg.style.backgroundSize = `${g}px ${g}px, ${g}px ${g}px, ${g * 10}px ${g * 10}px, ${g * 10}px ${g * 10}px`;
  svg.style.backgroundPosition = `${view.x}px ${view.y}px`;
}

// -- groups ----------------------------------------------------------------------------------------------------
const portKey = (dir, wire) => `${dir}:${wire.signal || (dir === 'out' ? wire.source.port : wire.target.port)}`;

function modelName(node) {
  if (node.kind === 'bus') return `${node.protocol || ''} bus`.trim();
  if (node.kind !== 'instance') return state.partsById[node.part]?.name || node.kind;
  return state.partsById[node.part]?.name || String(node.spec?.model || node.part || 'part').split(/[:.]/).pop();
}

// The same pin of all the copies in a stack is one connection point.
const stackKey = (group, end) => { const k = group.stack.pin.get(`${end.node}\u0000${end.port}`); return k && `stack:${k}`; };
function stackPort(group, ports, dir, end) {
  const key = stackKey(group, end), first = group.stack.copies[0], role = group.stack.role.get(end.node)?.role, node = findNode(first.reuse.map[role]) || findNode(end.node);
  if (!key) return null;
  if (!ports.has(key)) {
    const port = node.ports[Number(key.slice(key.lastIndexOf('#') + 1))], point = group.points.find((p) => p.node === node.id && p.port === port?.name);
    if (!port) return null;
    ports.set(key, { name: key, direction: dir, signal: null, kind: port.kind === 'event' ? 'event' : undefined, unit: port.unit, display: point?.name || port.display || port.name.replace(/^event:/, ''), count: 0, copies: new Set(), end: { node: node.id, port: port.name } });
  }
  return ports.get(key);
}

// The connection point of a group an end of a wire belongs to: one given a name, else the signal's own.
function groupPort(group, dir, wire) {
  const end = dir === 'out' ? wire.source : wire.target;
  if (group.stack) return stackKey(group, end) || portKey(dir, wire);
  const point = (group.points || []).find((p) => p.node === end.node && p.port === end.port);
  return point ? `point:${point.name}` : portKey(dir, wire);
}

// The box a collapsed group is drawn as: a pin for every signal that leaves or enters it, a line per kind of part.
function groupBox(group) {
  const members = new Set(group.members);
  const ports = new Map();
  if (group.stack) return stackBox(group, members, ports);
  for (const point of group.points || []) {                // the named ones, wired or not
    const port = findPort(point.node, point.port);
    if (port) ports.set(`point:${point.name}`, { name: `point:${point.name}`, direction: port.direction, signal: port.signal || null, kind: port.kind === 'event' ? 'event' : undefined, display: point.name, count: 0, end: { node: point.node, port: point.port } });
  }
  let inner = 0;
  for (const wire of state.graph.wires) {
    const a = members.has(wire.source.node), b = members.has(wire.target.node);
    if (a && b) { inner++; continue; }
    if (!a && !b) continue;
    const dir = a ? 'out' : 'in';
    const key = groupPort(group, dir, wire);
    if (!ports.has(key)) {
      ports.set(key, { name: key, direction: dir, signal: wire.signal || null, kind: wire.kind === 'bus' ? 'event' : undefined,
                       display: wire.signal || (a ? wire.source.port : wire.target.port), count: 0, end: a ? { ...wire.source } : { ...wire.target } });
    }
    ports.get(key).count++;
  }
  const kinds = new Map();
  for (const id of group.members) {
    const node = findNode(id);
    if (node) kinds.set(modelName(node), (kinds.get(modelName(node)) || 0) + 1);
  }
  const lines = [...kinds].sort((p, q) => q[1] - p[1]).map(([name, n]) => `${n} × ${name}`);
  const box = bbox(state.graph, group.members, nodeSize);
  return { id: `group:${group.id}`, kind: 'group', group, label: group.label, x: box.x0, y: box.y0, inner,
           ports: [...ports.values()], lines: lines.length > 6 ? [...lines.slice(0, 5), `… ${lines.length - 5} more kinds`] : lines };
}

function stackBox(group, members, ports) {
  const { stack } = group, count = stack.copies.length, links = new Map();
  for (const point of group.points) { const port = findPort(point.node, point.port); if (port) stackPort(group, ports, port.direction, point); }
  let inner = 0;
  for (const wire of state.graph.wires) {
    const a = members.has(wire.source.node), b = members.has(wire.target.node);
    if (!a && !b) continue;
    if (a && b) {
      const from = stack.role.get(wire.source.node)?.copy, to = stack.role.get(wire.target.node)?.copy;
      if (from === to || !from || !to) { inner++; continue; }
      const out = stackPort(group, ports, 'out', wire.source), into = stackPort(group, ports, 'in', wire.target);
      const key = `${out?.display} → ${into?.display}`, link = links.get(key) || { n: 0, chain: true };
      link.n++; link.chain &&= to.reuse.n === from.reuse.n + 1;
      links.set(key, link);
      continue;
    }
    const port = stackPort(group, ports, a ? 'out' : 'in', a ? wire.source : wire.target);
    if (port) { port.count++; port.copies.add(stack.role.get(a ? wire.source.node : wire.target.node)?.copy.reuse.n); }
  }
  for (const port of ports.values()) if (port.copies.size) port.display += port.copies.size === count ? ` ×${count}` : port.copies.size === 1 ? ` (${[...port.copies][0]})` : ` ×${port.copies.size}`;
  const kinds = new Map();
  for (const id of stack.copies[0].members) { const node = findNode(id); if (node) kinds.set(modelName(node), (kinds.get(modelName(node)) || 0) + 1); }
  const lines = [...[...links].map(([key, { n, chain }]) => (chain ? `⛓ ${key}: 1 → 2 … ${n + 1}` : `${n} × ${key}`)), ...[...kinds].map(([name, n]) => `${n > 1 ? `${n} × ` : ''}${name}`)];
  const box = bbox(state.graph, group.members, nodeSize);
  return { id: `group:${group.id}`, kind: 'group', group, label: group.label, x: box.x0, y: box.y0, inner, ports: [...ports.values()], lines: lines.length > 7 ? [...lines.slice(0, 6), `… ${lines.length - 6} more`] : lines };
}

const boxSize = (group) => nodeSize(groupBox(group));

export function groupInfo(id) {
  const group = clusters.groups.find((g) => g.id === id);
  if (!group) return null;
  const box = groupBox(group);
  return { group, collapsed: isCollapsed(state.graph, group), inner: box.inner, ports: box.ports, lines: box.lines };
}

function reflowIfArranged() {
  if (state.graph.view?.arranged) flow(state.graph, clusters, nodeSize, boxSize, false);
}

export function toggleGroup(id, collapsed) {
  const group = clusters.groups.find((g) => g.id === id);
  if (!group) return;
  if (group.stack) return stackView(group.stack.of, false);
  setCollapsed(state.graph, id, collapsed ?? !isCollapsed(state.graph, group));
  reflowIfArranged();
  state.dirty = true;
  render();
  emit('selection');                               // the inspector says open or closed
}

/** All copies as one box, or each on its own (closed, laid out afresh). */
export function stackView(of, together) {
  const view = state.graph.view, copies = handGroups(state.graph).filter((g) => g.reuse?.of === of);
  view.stacks = { ...(view.stacks || {}), [of]: together };
  for (const g of copies) setCollapsed(state.graph, HAND + g.id, true);
  state.selection = null;
  arrange();
  emit('selection');
}

export function setAllGroups(collapsed) {
  if (collapsed) for (const of of Object.keys(state.graph.view?.stacks || {})) state.graph.view.stacks[of] = true;
  for (const group of clusters.groups) setCollapsed(state.graph, group.id, collapsed);
  reflowIfArranged();
  state.dirty = true;
  render();
  fit();
}

// Show a part that is inside a collapsed group (the system tree, the inspector): open its group.
export function revealNode(id) {
  const box = hiddenIn.get(id);
  if (box?.group.stack) { stackView(box.group.stack.of, false); setCollapsed(state.graph, HAND + box.group.stack.role.get(id)?.copy.id, false); arrange(); } else if (box) toggleGroup(box.group.id, false);
}

/** Brings a part into sight; the view stays as it is when the part is in it already. */
export function showNode(id) {
  revealNode(id);
  requestAnimationFrame(() => {
    const box = drawn.find((b) => b.id === id && b.kind !== 'frame') || drawn.find((b) => b.id === id), rect = svg.getBoundingClientRect();
    if (!box || !rect.width) return;
    const x0 = box.x0 * view.scale + view.x, x1 = box.x1 * view.scale + view.x, y0 = box.y0 * view.scale + view.y, y1 = box.y1 * view.scale + view.y;
    if (x0 >= 0 && y0 >= 0 && x1 <= rect.width && y1 <= rect.height && view.scale >= 0.35) return;
    view.scale = Math.max(view.scale, 0.6);
    view.x = rect.width / 2 - (box.x0 + box.x1) / 2 * view.scale; view.y = rect.height / 2 - (box.y0 + box.y1) / 2 * view.scale;
    applyView();
  });
}

export function arrange() {
  if (!state.graph) return;
  clusters = computeGroups(state.graph);
  flow(state.graph, clusters, nodeSize, boxSize, true);
  state.graph.view = { ...(state.graph.view || {}), arranged: true };
  markDirty();
  fit();
}

export function setCluster(mode) {
  state.graph.view = { ...(state.graph.view || {}), cluster: mode };
  state.dirty = true;
  clusters = computeGroups(state.graph);
  if (state.graph.view.arranged) flow(state.graph, clusters, nodeSize, boxSize, true);
  render();
  fit();
}

export function setWireStyle(style) {
  state.graph.view = { ...(state.graph.view || {}), wires: style };
  state.dirty = true;
  render();
}

const wireStyle = () => (state.graph?.view?.wires === 'curved' ? 'curved' : 'square');

// -- drawing ---------------------------------------------------------------------------------------------------
export function render() {
  svg.innerHTML = '';
  valueTags = [];
  busTags = [];
  drawn = [];
  drawnWires = [];
  root = el('g', {}, svg);
  frameLayer = el('g', {}, root);
  wireLayer = el('g', {}, root);
  nodeLayer = el('g', {}, root);
  dragLayer = el('g', {}, root);
  applyView();
  const graph = state.graph;
  syncToolbar();
  queueMicrotask(() => drawLegend(state.graph, svg));      // once everything is drawn
  if (!graph) return;
  if (!graph.nodes.length) {
    const t = el('text', { x: 40, y: 60, class: 'sch-empty' }, root);
    t.textContent = 'Empty project: drag parts from the library on the left.';
  }
  clusters = computeGroups(graph);
  if (!graph.view?.arranged && graph.nodes.length > BIG && clusters.groups.length) {   // a big drawing: lay it out by group
    flow(graph, clusters, nodeSize, boxSize, true);
    graph.view = { ...(graph.view || {}), arranged: true };
    requestAnimationFrame(fit);
  }
  collapsedBox = new Map();
  hiddenIn = new Map();
  for (const group of clusters.groups) {
    if (!isCollapsed(graph, group)) continue;
    const box = groupBox(group);
    collapsedBox.set(group.id, box);
    for (const id of group.members) hiddenIn.set(id, box);
  }
  const wires = visibleWires(graph);
  const connected = new Set();
  for (const w of wires) {
    connected.add(w.a.node.id + '\u0000' + w.a.port);
    connected.add(w.b.node.id + '\u0000' + w.b.port);
  }
  for (const group of clusters.groups) if (!collapsedBox.has(group.id)) drawFrame(group);
  for (const node of graph.nodes) if (!hiddenIn.has(node.id)) drawNode(node, connected);
  for (const box of collapsedBox.values()) drawGroupBox(box, connected);
  drawWires(wires);
  setAside();
  updateValues();
}

/** One subsystem is looked at alone (systree.js): the rest of the drawing steps back. */
function setAside() {
  const own = scope.parts();
  if (!own) return;
  const groups = new Map(clusters.groups.map((g) => [g.id, g.members]));
  for (const g of root.querySelectorAll('.sch-node, .sch-frame')) { const members = g.dataset.node ? [g.dataset.node] : groups.get(g.dataset.group) || []; g.classList.toggle('away', !members.some((id) => own.has(id))); }
}
on('scope', () => {
  const own = scope.parts();
  if (!state.graph) return;
  if (own) for (const group of computeGroups(state.graph).groups) if (!group.stack && isCollapsed(state.graph, group) && group.members.some((id) => own.has(id))) setCollapsed(state.graph, group.id, false);
  render();
  requestAnimationFrame(fit);
});

// Wires as drawn: an end inside a collapsed group moves to that group's pin; wires inside one disappear, and the
// same pin-to-pin connection is drawn once.
function visibleWires(graph) {
  const result = new Map(), own = scope.parts();
  for (const wire of graph.wires) {
    if (own && !own.has(wire.source.node) && !own.has(wire.target.node)) continue;      // nothing to do with the subsystem that is looked at
    const boxA = hiddenIn.get(wire.source.node), boxB = hiddenIn.get(wire.target.node);
    if (boxA && boxA === boxB) continue;
    const a = boxA ? { node: boxA, port: groupPort(boxA.group, 'out', wire) } : { node: findNode(wire.source.node), port: wire.source.port };
    const b = boxB ? { node: boxB, port: groupPort(boxB.group, 'in', wire) } : { node: findNode(wire.target.node), port: wire.target.port };
    if (!a.node || !b.node) continue;
    const key = `${a.node.id}|${a.port}|${b.node.id}|${b.port}`;
    if (result.has(key)) result.get(key).merged++;
    else result.set(key, { wire, a, b, merged: 1 });
  }
  return [...result.values()];
}

function note(node, kind = 'node', id = node.id) {
  const { width, height } = nodeSize(node);
  drawn.push({ x0: node.x, y0: node.y, x1: node.x + width, y1: node.y + height, kind, id });
}

function drawNode(node, connected) {
  const { width, height } = nodeSize(node);
  note(node);
  const g = el('g', { class: 'sch-node' + (isSelected('node', node.id) ? ' selected' : ''), transform: `translate(${node.x},${node.y})` }, nodeLayer);
  g.dataset.node = node.id;
  el('rect', { class: 'body', x: 0, y: 0, width, height, rx: 4 }, g);
  el('rect', { class: 'head', x: 0.7, y: 0.7, width: width - 1.4, height: HEAD - 6, rx: 3, fill: nodeColor(node) }, g);
  const glyph = el('text', { x: 9, y: 21, class: 'title', 'font-size': 15 }, g);
  glyph.textContent = GLYPHS[node.icon] || '▢';
  const title = el('text', { x: 30, y: 14, class: 'title' }, g);
  const name = node.label || node.id;
  const room = Math.max(8, Math.floor((width - 38) / 6.6));   // characters of the bold title that fit the header
  title.textContent = name.length > room ? name.slice(0, room - 1) + '…' : name;
  if (name.length > room) el('title', {}, title).textContent = name;
  const sub = el('text', { x: 30, y: 26, class: 'subtitle' }, g);
  const part = state.partsById[node.part];
  sub.textContent = node.kind === 'instance'
    ? `${node.domain} · ${node.spec?.options?.backend || 'auto'}${part ? ' · ' + part.name : ''}`
    : node.kind === 'bus'
      ? `${node.protocol ? node.protocol + ' ' : ''}bus · ${busBoards(node)} boards${node.impaired ? ' · ⚡ impaired' : ''}`
      : (part?.name || node.kind);
  if (node.kind === 'bus') {
    g.classList.add('sch-bus');
    const traffic = el('text', { class: 'bus-traffic', x: width / 2, y: height - 7, 'text-anchor': 'middle' }, g);
    busTags.push({ el: traffic, topic: node.topic || node.label });
  }
  const ins = node.ports.filter((p) => p.direction === 'in');
  const outs = node.ports.filter((p) => p.direction === 'out');
  ins.forEach((port, i) => drawPin(g, node, port, 0, HEAD + PITCH / 2 + i * PITCH, -1, width, connected));
  outs.forEach((port, i) => drawPin(g, node, port, width, HEAD + PITCH / 2 + i * PITCH, 1, width, connected));
  drawFinding(g, [node.id], width);
  g.addEventListener('mousedown', (e) => startNodeDrag(e, node));
  g.addEventListener('dblclick', () => emit('node-open', node.id));
}

/** A mark on the corner of a part (or a closed group) the design rule check found something on (drc.js). */
function drawFinding(g, ids, width) {
  const found = ids.map((id) => state.drc?.nodes[id]).filter(Boolean);
  if (!found.length) return;
  const count = found.reduce((n, f) => n + f.count, 0), mark = el('g', { class: `drc-mark ${found.some((f) => f.severity === 'error') ? 'error' : 'warning'}`, transform: `translate(${width},0)` }, g);
  el('circle', { r: 8 }, mark);
  el('text', { y: 3.5, 'text-anchor': 'middle' }, mark).textContent = count > 9 ? '9+' : String(count);
  el('title', {}, mark).textContent = found.flatMap((f) => f.texts).slice(0, 12).join('\n');
  mark.addEventListener('mousedown', (e) => { if (e.button) return; e.stopPropagation(); emit('drc-show', ids); });
}

function drawGroupBox(box, connected) {
  const { width, height } = nodeSize(box);
  const group = box.group;
  note(box, 'group', group.id);
  const g = el('g', { 'data-group': group.id, class: 'sch-node sch-group' + (isSelected('group', group.id) ? ' selected' : ''), transform: `translate(${box.x},${box.y})` }, nodeLayer);
  el('rect', { class: 'stack', x: 5, y: 5, width, height, rx: 5 }, g);           // a stack: there is more inside
  el('rect', { class: 'body', x: 0, y: 0, width, height, rx: 5 }, g);
  el('rect', { class: 'head', x: 0.7, y: 0.7, width: width - 1.4, height: HEAD - 6, rx: 4 }, g);
  const title = el('text', { x: 10, y: 14, class: 'title' }, g);
  title.textContent = group.label.length > 30 ? group.label.slice(0, 29) + '…' : group.label;
  const sub = el('text', { x: 10, y: 26, class: 'subtitle' }, g);
  sub.textContent = group.stack ? `${group.stack.copies.length} copies of ${group.stack.copies[0].members.length} parts · ${group.members.length} in all` : `${group.block ? group.block + ' · ' : ''}${group.members.length} parts · ${box.inner} wires inside`;
  const open = el('text', { x: width - 10, y: 20, class: 'title toggle', 'text-anchor': 'end' }, g);
  open.textContent = '⊞';
  el('title', {}, open).textContent = group.stack ? 'Show every copy (or double-click)' : 'Open the group (or double-click it)';
  if (group.stack) { g.classList.add('sch-stack'); el('rect', { class: 'stack', x: 10, y: 10, width, height, rx: 5 }, g).parentNode.prepend(g.lastChild); }
  open.addEventListener('mousedown', (e) => { e.stopPropagation(); toggleGroup(group.id, false); });
  const below = group.stack ? Math.max(...['in', 'out'].map((dir) => box.ports.filter((p) => p.direction === dir).length)) : 0, room = group.stack ? 40 : 26;   // under the pins, clear of their names
  box.lines.forEach((line, i) => {
    const t = el('text', { class: 'group-line', x: width / 2, y: HEAD + PITCH / 2 + 4 + (i + below) * PITCH, 'text-anchor': 'middle' }, g);
    t.textContent = line.length > room ? line.slice(0, room - 1) + '…' : line;
  });
  const ins = box.ports.filter((p) => p.direction === 'in');
  const outs = box.ports.filter((p) => p.direction === 'out');
  ins.forEach((port, i) => drawPin(g, box, port, 0, HEAD + PITCH / 2 + i * PITCH, -1, width, connected));
  outs.forEach((port, i) => drawPin(g, box, port, width, HEAD + PITCH / 2 + i * PITCH, 1, width, connected));
  drawFinding(g, group.members.map((m) => m.id ?? m), width);
  g.addEventListener('mousedown', (e) => startGroupDrag(e, group));
}

function drawFrame(group) {
  const b = bbox(state.graph, group.members, nodeSize);
  if (!Number.isFinite(b.x0)) return;
  const x = b.x0 - FRAME_PAD, y = b.y0 - FRAME_PAD - FRAME_HEAD;
  const width = b.x1 - b.x0 + 2 * FRAME_PAD, height = b.y1 - b.y0 + 2 * FRAME_PAD + FRAME_HEAD;
  drawn.push({ x0: x, y0: y, x1: x + width, y1: y + height, kind: 'frame', id: group.id });
  const g = el('g', { 'data-group': group.id, class: 'sch-frame' + (isSelected('group', group.id) ? ' selected' : '') + (group.hand ? ' hand' : ''), transform: `translate(${x},${y})` }, frameLayer);
  el('rect', { class: 'frame', x: 0, y: 0, width, height, rx: 8 }, g);
  const text = `▾ ${group.label}${group.block ? ' · ' + group.block : ''} · ${group.members.length} parts`;
  const tab = el('g', { class: 'tab' }, g);
  el('rect', { x: 0, y: 0, width: Math.min(width, text.length * 6.8 + 20), height: FRAME_HEAD - 4, rx: 6 }, tab);
  el('text', { x: 10, y: 15 }, tab).textContent = text;
  el('title', {}, tab).textContent = 'Drag to move the group; click ▾ or double-click to close it';
  tab.addEventListener('mousedown', (e) => {
    if (e.offsetX !== undefined && toWorld(e).x - x < 18) { e.stopPropagation(); return toggleGroup(group.id, true); }
    startGroupDrag(e, group);
  });
}

function drawPin(g, node, port, x, y, side, width, connected) {
  el('line', { class: 'pin-line', x1: x, y1: y, x2: x + side * 14, y2: y }, g);
  const isConnected = connected.has(node.id + '\u0000' + port.name);
  const cls = 'pin' + (isConnected ? ' connected' : '') + (!port.signal && node.kind !== 'group' ? ' unmapped' : '');
  const pin = port.kind === 'event'
    ? el('rect', { class: cls + ' event', x: x + side * 14 - 4, y: y - 4, width: 8, height: 8, transform: `rotate(45 ${x + side * 14} ${y})` }, g)
    : el('circle', { class: cls, cx: x + side * 14, cy: y, r: 4.2 }, g);
  const label = el('text', { class: 'pin-label', x: x - side * 5, y: y + 3.5, 'text-anchor': side < 0 ? 'start' : 'end' }, g);
  label.textContent = pinLabel(node, port);
  const tip = el('title', {}, pin);
  if (node.kind === 'group') {
    tip.textContent = `${port.display}: ${port.count} wire${port.count === 1 ? '' : 's'} ${port.direction === 'out' ? 'leave' : 'enter'} the group\n${port.end.node}.${port.end.port}: drag to connect it`;
    pin.dataset.node = port.end.node; pin.dataset.port = port.end.port;
    if (node.group.stack) { pin.dataset.stack = node.group.stack.of; tip.textContent = `${port.display}: this pin of every copy\nDrag to connect: an input takes the wire in all copies, an output goes to an input of the same box as a chain 1 → 2 → 3 …`; }
    pin.addEventListener('mousedown', (e) => startWireDrag(e, node, port));
  } else {
    pin.dataset.node = node.id; pin.dataset.port = port.name;
    tip.textContent = `${port.name}${port.signal ? ' → ' + port.signal : ' (unconnected)'}${port.unit ? ' [' + port.unit + ']' : ''}${port.label ? '\n' + port.label : ''}`;
    pin.addEventListener('mousedown', (e) => startWireDrag(e, node, port));
  }
  if (port.signal && port.kind !== 'event' && (port.direction === 'out' || node.kind === 'terminal')) {
    const value = el('text', { class: 'value', x: x + side * 18, y: y - 6, 'text-anchor': side < 0 ? 'end' : 'start' }, g);
    valueTags.push({ el: value, signal: port.signal });
  }
}

// -- wires: square routing, shared trunks ---------------------------------------------------------------------
function edges(node) {
  const { width, height } = nodeSize(node);
  return { top: node.y, bottom: node.y + height, left: node.x, right: node.x + width };
}

// The points of one wire from S (an output pin) to T (an input pin) over a vertical trunk at x = X.
function route(S, T, X, a, b, side, k) {
  const lane = 12 + LANE * k;
  if (side === 'out' && X > T.x - 8) {          // the trunk is right of the target: go round the target part
    const e = edges(b);
    const y = S.y <= T.y ? e.top - lane : e.bottom + lane;
    const back = Math.min(T.x - 16, e.left - lane);
    return { points: [[S.x, S.y], [X, S.y], [X, y], [back, y], [back, T.y], [T.x, T.y]], branch: y };
  }
  if (side === 'in' && X < S.x + 8) {           // the trunk is left of the source: go round the source part
    const e = edges(a);
    const y = T.y <= S.y ? e.top - lane : e.bottom + lane;
    const ahead = Math.max(S.x + 16, e.right + lane);
    return { points: [[S.x, S.y], [ahead, S.y], [ahead, y], [X, y], [X, T.y], [T.x, T.y]], branch: y };
  }
  return { points: [[S.x, S.y], [X, S.y], [X, T.y], [T.x, T.y]], branch: side === 'out' ? T.y : S.y };
}

const pathOf = (points) => 'M' + points.filter((p, i) => i === 0 || p[0] !== points[i - 1][0] || p[1] !== points[i - 1][1])
  .map(([x, y]) => `${Math.round(x * 10) / 10},${Math.round(y * 10) / 10}`).join(' L');

let routed = { shape: '', ways: new Map() };
const CLEAR = 7;                                            // free space between a wire and a box it passes
function wayRound(w, tree, boxes, tracks) {
  const key = `${w.wire.id}|${w.S.x},${w.S.y}|${w.T.x},${w.T.y}`;
  if (!routed.ways.has(key)) {
    const go = (clear, stub) => routeAround(w.S, w.T, boxes, { net: tree.x + tree.tree, tracks, clear, stub });
    routed.ways.set(key, go(CLEAR, 14) || go(2, 6) || go(0, 6));     // boxes close together leave less room
  }
  return routed.ways.get(key);
}

/** Does a wire touch a box or run along its edge? At its own two boxes the pieces at the pins do not count. */
function touches(points, w, boxes) {
  const last = points.length - 1;
  for (let k = 1; k <= last; k++) {
    const own = (b) => (k === 1 && b.id === w.a.node.id) || (k === last && b.id === w.b.node.id);
    const piece = [points[k - 1], points[k]];
    if (hitsBox(piece, boxes.filter((b) => !own(b)), CLEAR) || hitsBox(piece, boxes.filter(own))) return true;
  }
  return false;
}

/** A curved wire as short straight pieces. */
function alongCurve(d) {
  const path = document.createElementNS('http://www.w3.org/2000/svg', 'path');
  path.setAttribute('d', d);
  const length = path.getTotalLength(), n = Math.max(8, Math.min(80, Math.round(length / 12)));
  return Array.from({ length: n + 1 }, (_, k) => { const p = path.getPointAtLength(length * k / n); return [p.x, p.y]; });
}

/** Square points with round corners. */
function rounded(points, radius = 14) {
  let d = `M${points[0]}`;
  for (let k = 1; k < points.length - 1; k++) {
    const [p, c, n] = [points[k - 1], points[k], points[k + 1]];
    const before = Math.hypot(c[0] - p[0], c[1] - p[1]), after = Math.hypot(n[0] - c[0], n[1] - c[1]), q = Math.min(radius, before / 2, after / 2);
    if (!before || !after) continue;
    d += ` L${c[0] - (c[0] - p[0]) / before * q},${c[1] - (c[1] - p[1]) / before * q} Q${c} ${c[0] + (n[0] - c[0]) / after * q},${c[1] + (n[1] - c[1]) / after * q}`;
  }
  return `${d} L${points.at(-1)}`;
}

function drawWires(list) {
  const square = wireStyle() === 'square';
  const fromCount = new Map(), toCount = new Map();
  const endKey = (end) => end.node.id + '\u0000' + end.port;
  for (const w of list) {
    w.S = pinPosition(w.a.node, w.a.port); w.T = pinPosition(w.b.node, w.b.port);
    fromCount.set(endKey(w.a), (fromCount.get(endKey(w.a)) || 0) + 1);
    toCount.set(endKey(w.b), (toCount.get(endKey(w.b)) || 0) + 1);
  }
  // a trunk per output pin (fan-out), else per input pin (fan-in); lanes side by side per part
  const trees = new Map();
  for (const w of list) {
    const fanIn = fromCount.get(endKey(w.a)) === 1 && toCount.get(endKey(w.b)) > 1;
    w.side = fanIn ? 'in' : 'out';
    w.tree = (fanIn ? 'i' : 'o') + (fanIn ? endKey(w.b) : endKey(w.a));
    if (!trees.has(w.tree)) trees.set(w.tree, { side: w.side, node: fanIn ? w.b.node : w.a.node, y: fanIn ? w.T.y : w.S.y, wires: [] });
    trees.get(w.tree).wires.push(w);
  }
  const lanes = new Map();
  for (const tree of [...trees.values()].sort((p, q) => p.y - q.y)) {
    const key = tree.side + tree.node.id;
    tree.k = lanes.get(key) || 0;
    lanes.set(key, tree.k + 1);
    tree.tree = tree.wires[0].tree;
    const root = tree.side === 'out' ? tree.wires[0].S : tree.wires[0].T;
    tree.x = tree.side === 'out' ? root.x + 16 + LANE * tree.k : root.x - 16 - LANE * tree.k;
  }
  // wires go round the parts; while something is dragged they take the short way
  const boxes = !moving && list.length <= 600 ? drawn.filter((b) => b.kind !== 'frame') : [], tracks = new Tracks();
  const shape = boxes.map((b) => `${b.x0},${b.y0},${b.x1},${b.y1}`).join(';') + '|' + list.map((w) => `${w.tree}:${w.S.x},${w.S.y},${w.T.x},${w.T.y}`).join(';');
  if (routed.shape !== shape) routed = { shape, ways: new Map() };        // nothing moved: the ways are known
  for (const tree of trees.values()) {
    const ys = [tree.y];
    for (const w of tree.wires) {
      const selected = isSelected('wire', w.wire.id);
      drawnWires.push({ id: w.wire.id, S: w.S, T: w.T });
      let d;
      if (square) {
        const r = route(w.S, w.T, tree.x, w.a.node, w.b.node, tree.side, tree.k);
        const round = boxes.length && touches(r.points, w, boxes) ? wayRound(w, tree, boxes, tracks) : null;
        const points = round || r.points;
        tracks.add(points, tree.x + tree.tree);
        d = pathOf(points);
        if (!round) ys.push(r.branch);
      } else {
        d = wirePath(w.S, w.T);
        const round = boxes.length && touches(alongCurve(d), w, boxes) ? wayRound(w, tree, boxes, tracks) : null;
        if (round) { tracks.add(round, tree.x + tree.tree); d = rounded(round); }
      }
      drawWire(w, d, selected);
    }
    if (square && tree.wires.length > 1) {        // junction dots where a branch leaves a trunk that goes on
      const lo = Math.min(...ys), hi = Math.max(...ys);
      const kind = tree.wires[0].wire.kind;
      for (const y of new Set(ys)) {
        if (y > lo && y < hi) el('circle', { class: `sch-junction ${kind}`, cx: tree.x, cy: y, r: kind === 'bus' ? 4 : 3.2 }, wireLayer);
      }
    }
  }
}

function drawWire(w, d, selected) {
  const wire = w.wire;
  const a = w.a.node, b = w.b.node;
  const pa = a.ports.find((x) => x.name === w.a.port), pb = b.ports.find((x) => x.name === w.b.port);
  const mismatch = (wire.kind === 'net' || wire.kind === 'probe') && pa?.unit && pb?.unit && pa.unit !== pb.unit;
  el('path', { d, class: `sch-wire ${wire.kind}${selected ? ' selected' : ''}${mismatch ? ' mismatch' : ''}${state.drc?.wires[wire.id] ? ` drc-${state.drc.wires[wire.id]}` : ''}` }, wireLayer);
  const hit = el('path', { d, class: 'sch-wire-hit', 'data-wire': wire.id }, wireLayer);
  const tip = el('title', {}, hit);
  tip.textContent = (wire.kind === 'coupling' ? `${wire.signal} → ${wire.target_signal}`
    : wire.kind === 'bus' ? `bus ${wire.signal}: ${wire.source.node}.${wire.source.port} → ${wire.target.node}.${wire.target.port}`
      : wire.kind === 'schematic' ? 'Schematic connection'
      : `${wire.signal} (${wire.kind})${mismatch ? `\nunits differ: ${pa.unit} → ${pb.unit}` : ''}`)
    + (w.merged > 1 ? `\n${w.merged} wires drawn as one (a group is closed)` : '');
  hit.addEventListener('mousedown', (e) => {
    if (e.button !== 0) return;
    e.stopPropagation();
    if (additive(e)) return toggleSelected('wire', wire.id);
    state.selection = { type: 'wire', id: wire.id };
    emit('selection');
    render();
  });
  const t = wire.spec?.transform || wire.spec;
  if (wire.kind === 'coupling' && t && (Number(t.gain ?? 1) !== 1 || Number(t.offset ?? 0) !== 0)) {
    const label = el('text', { class: 'sch-wire-label', x: (w.S.x + w.T.x) / 2, y: (w.S.y + w.T.y) / 2 - 4, 'text-anchor': 'middle' }, wireLayer);
    label.textContent = `×${t.gain ?? 1}${Number(t.offset ?? 0) ? ' + ' + t.offset : ''}`;
  }
}

function busBoards(node) {
  const ids = new Set();
  for (const wire of state.graph.wires) {
    if (wire.kind !== 'bus') continue;
    if (wire.source.node === node.id) ids.add(wire.target.node);
    if (wire.target.node === node.id) ids.add(wire.source.node);
  }
  return ids.size;
}

export function updateValues() {
  for (const tag of valueTags) {
    tag.el.textContent = showValues ? formatValue(signalValue(tag.signal), signalUnit(tag.signal)) : '';
  }
  for (const tag of busTags) {
    const t = busTraffic[tag.topic];
    tag.el.textContent = !t ? (state.session ? 'no traffic' : '') : `${t.frames} frames · ${t.rate_hz} /s`
      + (t.lost ? ` · ${t.lost} lost` : '') + (t.errors ? ` · ${t.errors} err` : '') + (t.impaired ? ` · ${t.impaired} ⚡` : '');
    tag.el.classList.toggle('bad', !!(t && (t.lost || t.errors)));
  }
}

// Live bus traffic while a run goes (and once more when it ends): frames, rate, lost and error frames.
let busSession = null, busDone = false, busBusy = false;
setInterval(async () => {
  const session = state.session?.session;
  if (!session || !state.graph?.nodes.some((n) => n.kind === 'bus') || busBusy) return;
  if (session !== busSession) { busSession = session; busDone = false; busTraffic = {}; }
  if (busDone) return;
  busBusy = true;
  try {
    const response = await fetch(`/api/buses?session=${session}`);
    const result = await response.json();
    if (!result.error && session === busSession) {
      busTraffic = result.topics || {};
      busDone = ['done', 'stopped', 'error'].includes(result.status);
      updateValues();
    }
  } catch { /* the server restarted */ } finally { busBusy = false; }
}, 700);

// -- interaction --------------------------------------------------------------
function startNodeDrag(e, node) {
  if (e.button !== 0 || e.target.classList.contains('pin')) return;
  e.stopPropagation();
  if (additive(e)) return toggleSelected('node', node.id);
  const many = state.selection?.type === 'many' && selectedNodeIds().includes(node.id);
  if (!many) { state.selection = { type: 'node', id: node.id }; emit('selection'); }
  moveNodes(e, many ? selectedNodeIds() : [node.id]);
}

// Drag parts by the mouse: one part snaps to the 10 grid, several keep their places to each other.
function moveNodes(e, ids) {
  const nodes = ids.map(findNode).filter(Boolean);
  if (!nodes.length) return render();
  const start = toWorld(e);
  const origin = nodes.map((n) => [n.x, n.y]);
  let moved = false;
  const move = (ev) => {
    const p = toWorld(ev);
    let dx = p.x - start.x, dy = p.y - start.y;
    if (nodes.length === 1) { dx = Math.round((origin[0][0] + dx) / 10) * 10 - origin[0][0]; dy = Math.round((origin[0][1] + dy) / 10) * 10 - origin[0][1]; }
    else { dx = Math.round(dx / 10) * 10; dy = Math.round(dy / 10) * 10; }
    if (dx !== nodes[0].x - origin[0][0] || dy !== nodes[0].y - origin[0][1]) {
      nodes.forEach((n, i) => { n.x = origin[i][0] + dx; n.y = origin[i][1] + dy; });
      moved = moving = true;
      render();
    }
  };
  const up = () => {
    window.removeEventListener('mousemove', move); window.removeEventListener('mouseup', up);
    moving = false;
    if (moved) markDirty(); else render();
  };
  window.addEventListener('mousemove', move); window.addEventListener('mouseup', up);
}

// A group (its box, or the tab of its frame) moves all its parts; a second click soon after opens or closes it.
// (The sheet is drawn again after each click, so the browser's own dblclick never reaches the same element.)
let lastGroupClick = { id: null, at: 0 };
function startGroupDrag(e, group) {
  if (e.button !== 0 || e.target.classList.contains('pin')) return;
  e.stopPropagation();
  const now = performance.now();
  if (lastGroupClick.id === group.id && now - lastGroupClick.at < 450) {
    lastGroupClick = { id: null, at: 0 };
    return toggleGroup(group.id);
  }
  lastGroupClick = { id: group.id, at: now };
  if (additive(e)) return toggleSelected('group', group.id);
  const many = state.selection?.type === 'many' && isSelected('group', group.id);
  if (!many) { state.selection = { type: 'group', id: group.id }; emit('selection'); }
  const ids = many ? selectedNodeIds() : group.members;
  moveNodes(e, ids.length > 1 ? ids : [...ids, ...ids]);   // a group of one still moves by whole grid steps
}

function startWireDrag(e, node, port) {
  e.stopPropagation(); e.preventDefault();
  const from = pinPosition(node, port.name), end = port.end || { node: node.id, port: port.name };   // of a closed group: the part inside
  const line = el('path', { class: 'sch-drag' }, dragLayer);
  const move = (ev) => {
    const p = toWorld(ev);
    line.setAttribute('d', port.direction === 'out' ? wirePath(from, p) : wirePath(p, from));
    svg.querySelectorAll('.pin.hot').forEach((c) => c.classList.remove('hot'));
    if (ev.target.classList?.contains('pin') && ev.target.dataset.node) ev.target.classList.add('hot');
  };
  const up = (ev) => {
    window.removeEventListener('mousemove', move); window.removeEventListener('mouseup', up);
    line.remove();
    const target = ev.target;
    if (target.classList?.contains('pin') && target.dataset.node && !(target.dataset.node === end.node && target.dataset.port === end.port)) {
      const other = { node: target.dataset.node, port: target.dataset.port }, stacks = [node.group?.stack?.of, target.dataset.stack];
      if (stacks.some(Boolean)) connectStacked({ ...end }, other, stacks[0], stacks[1]).catch((error) => emit('error', error)); else connect({ ...end }, other);
    } else render();
  };
  window.addEventListener('mousemove', move); window.addEventListener('mouseup', up);
}

/** What is under the pointer: {type: node, group or wire, id}; null on the empty sheet. */
export function itemAt(e) {
  const p = toWorld(e), inside = (d) => p.x >= d.x0 && p.x <= d.x1 && p.y >= d.y0 && p.y <= d.y1;
  const box = [...drawn].reverse().find((d) => d.kind !== 'frame' && inside(d));
  if (box) return { type: box.kind, id: box.id };
  const wire = e.target.closest?.('[data-wire]')?.dataset.wire;
  if (wire) return { type: 'wire', id: wire };
  const tab = drawn.find((d) => d.kind === 'frame' && inside(d) && p.y < d.y0 + FRAME_HEAD);
  return tab ? { type: 'group', id: tab.id } : null;
}
onRightClick(svg, (e) => state.graph && schematicMenu(e, svg));
svg.addEventListener('mousedown', (e) => {
  if (e.target !== svg && (e.target.closest('.sch-node') || e.target.closest('.sch-frame .tab'))) return;
  svg.focus();
  if (e.button === 0 && !e.altKey) return startBand(e);
  e.preventDefault();
  const sx = e.clientX, sy = e.clientY, vx = view.x, vy = view.y;
  let moved = false;
  const move = (ev) => {
    if (Math.abs(ev.clientX - sx) + Math.abs(ev.clientY - sy) > 3) moved = true;
    view.x = vx + ev.clientX - sx; view.y = vy + ev.clientY - sy; applyView();
  };
  const up = () => {
    window.removeEventListener('mousemove', move); window.removeEventListener('mouseup', up);
    if (!moved && state.selection) { state.selection = null; emit('selection'); render(); }
  };
  window.addEventListener('mousemove', move); window.addEventListener('mouseup', up);
});

// The selection box. Left to right: what lies wholly inside; right to left (dashed): whatever it touches.
function startBand(e) {
  const a = toWorld(e);
  const rect = el('rect', { class: 'sch-band' }, dragLayer);
  let moved = false, b = a;
  const keep = additive(e) ? selected() : { nodes: [], wires: [], groups: [] };
  const move = (ev) => {
    b = toWorld(ev);
    if (!moved && Math.hypot(b.x - a.x, b.y - a.y) * view.scale < 4) return;
    moved = true;
    rect.setAttribute('x', Math.min(a.x, b.x)); rect.setAttribute('y', Math.min(a.y, b.y));
    rect.setAttribute('width', Math.abs(b.x - a.x)); rect.setAttribute('height', Math.abs(b.y - a.y));
    rect.classList.toggle('touch', b.x < a.x);
  };
  const up = () => {
    window.removeEventListener('mousemove', move); window.removeEventListener('mouseup', up);
    rect.remove();
    if (!moved) { if (state.selection && !additive(e)) { state.selection = null; emit('selection'); render(); } return; }
    const box = { x0: Math.min(a.x, b.x), y0: Math.min(a.y, b.y), x1: Math.max(a.x, b.x), y1: Math.max(a.y, b.y) };
    const touch = b.x < a.x;
    const inside = (p) => p.x >= box.x0 && p.x <= box.x1 && p.y >= box.y0 && p.y <= box.y1;
    const hit = (d) => touch ? d.x0 <= box.x1 && d.x1 >= box.x0 && d.y0 <= box.y1 && d.y1 >= box.y0
      : d.x0 >= box.x0 && d.x1 <= box.x1 && d.y0 >= box.y0 && d.y1 <= box.y1;
    const add = (list, id) => { if (!list.includes(id)) list.push(id); };
    for (const d of drawn) {
      if (!hit(d)) continue;
      if (d.kind === 'node') add(keep.nodes, d.id);
      else if (d.kind === 'group') add(keep.groups, d.id);
      else if (d.kind === 'frame' && !touch) add(keep.groups, d.id);          // a whole open group inside the box
    }
    for (const w of drawnWires) {
      const ends = [inside(w.S), inside(w.T)];
      if (touch ? ends[0] || ends[1] || crosses(w.S, w.T, box) : ends[0] && ends[1]) add(keep.wires, w.id);
    }
    setSelection(keep);
  };
  window.addEventListener('mousemove', move); window.addEventListener('mouseup', up);
}

// Does the square route between two pins (out of S, across, into T) cross the box?
function crosses(S, T, box) {
  const mx = (S.x + T.x) / 2;
  const segments = [[S, { x: mx, y: S.y }], [{ x: mx, y: S.y }, { x: mx, y: T.y }], [{ x: mx, y: T.y }, T]];
  return segments.some(([p, q]) => Math.min(p.x, q.x) <= box.x1 && Math.max(p.x, q.x) >= box.x0
    && Math.min(p.y, q.y) <= box.y1 && Math.max(p.y, q.y) >= box.y0);
}

svg.addEventListener('wheel', (e) => {
  e.preventDefault();
  const rect = svg.getBoundingClientRect();
  const mx = e.clientX - rect.left, my = e.clientY - rect.top;
  const factor = Math.exp(-e.deltaY * 0.0015);
  const scale = Math.min(3, Math.max(0.1, view.scale * factor));
  view.x = mx - (mx - view.x) * (scale / view.scale);
  view.y = my - (my - view.y) * (scale / view.scale);
  view.scale = scale;
  applyView();
}, { passive: false });

svg.addEventListener('keydown', (e) => {
  const ctrl = e.ctrlKey || e.metaKey;
  if (ctrl && (e.key === 'a' || e.key === 'A')) { e.preventDefault(); selectAll(); }
  else if (ctrl && (e.key === 'z' || e.key === 'Z')) { e.preventDefault(); stepBack(e.shiftKey); }
  else if (ctrl && (e.key === 'y' || e.key === 'Y')) { e.preventDefault(); stepBack(true); }
  else if (ctrl && (e.key === 'd' || e.key === 'D')) { e.preventDefault(); repeatDialog(); }
  else if (!ctrl && (e.key === 'w' || e.key === 'W')) wide();
  else if (ctrl && (e.key === 'g' || e.key === 'G')) {
    e.preventDefault();
    if (e.shiftKey) for (const id of selected().groups) ungroup(id); else groupSelection();
  } else if (e.key === 'Escape' && state.selection) { state.selection = null; emit('selection'); render(); }
  else if ((e.key === 'Delete' || e.key === 'Backspace') && state.selection?.type === 'many') { e.preventDefault(); deleteSelection(); }
  else if ((e.key === 'Delete' || e.key === 'Backspace') && state.selection && state.selection.type !== 'group') {
    e.preventDefault();
    if (state.selection.type === 'node') deleteNode(state.selection.id); else deleteWire(state.selection.id);
    emit('selection');
  } else if (e.key === 'f' || e.key === 'F') fit();
  else if ((e.key === 'Enter' || e.key === ' ') && state.selection?.type === 'group') { e.preventDefault(); toggleGroup(state.selection.id); }
});

// two clicks on the empty sheet: type what goes there
let lastEmpty = { at: 0, x: 0, y: 0 };
svg.addEventListener('mouseup', (e) => {
  if (e.button !== 0 || e.target !== svg || !state.graph) return;
  const now = performance.now(), twice = now - lastEmpty.at < 450 && Math.hypot(e.clientX - lastEmpty.x, e.clientY - lastEmpty.y) < 5;
  lastEmpty = { at: twice ? 0 : now, x: e.clientX, y: e.clientY };
  if (twice) quickAdd(e.clientX, e.clientY, toWorld(e));
});

/** The sheet over the whole window, without the panels beside and below it; again: back. */
export function wide() { document.body.classList.toggle('wide'); $('sch-wide')?.classList.toggle('active', document.body.classList.contains('wide')); requestAnimationFrame(fit); }

svg.addEventListener('dragover', (e) => { e.preventDefault(); e.dataTransfer.dropEffect = 'copy'; });
svg.addEventListener('drop', async (e) => {
  e.preventDefault();
  const partId = e.dataTransfer.getData('text/x-embeddyn-part');
  if (!partId || !state.graph) return;
  const p = toWorld(e);
  try { await placePart(partId, p.x - 80, p.y - 20); emit('selection'); } catch (error) { emit('error', error); }
});

export function fit() {
  if (!state.graph?.nodes.length || !drawn.length) { view.x = 20; view.y = 20; view.scale = 1; return applyView(); }
  let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
  const own = scope.parts(), mine = own ? drawn.filter((b) => own.has(b.id)) : [];
  for (const b of mine.length ? mine : drawn) {
    x0 = Math.min(x0, b.x0 - 60); y0 = Math.min(y0, b.y0 - 20); x1 = Math.max(x1, b.x1 + 90); y1 = Math.max(y1, b.y1 + 20);
  }
  const rect = svg.getBoundingClientRect();
  if (!rect.width || !rect.height) return;
  view.scale = Math.min(1.4, Math.max(0.1, Math.min(rect.width / (x1 - x0), rect.height / (y1 - y0))));
  view.x = (rect.width - (x1 - x0) * view.scale) / 2 - x0 * view.scale;
  view.y = (rect.height - (y1 - y0) * view.scale) / 2 - y0 * view.scale;
  applyView();
}

export function setShowValues(value) { showValues = value; updateValues(); }

// -- toolbar: groups and wires ----------------------------------------------------------------------------------
const $ = (id) => document.getElementById(id);
function syncToolbar() {
  const mode = $('sch-cluster'), wires = $('sch-wires');
  if (mode) mode.value = clusterMode(state.graph);
  if (wires) wires.value = wireStyle();
}
$('sch-cluster')?.addEventListener('change', (e) => state.graph && setCluster(e.target.value));
$('sch-wires')?.addEventListener('change', (e) => state.graph && setWireStyle(e.target.value));
$('sch-collapse')?.addEventListener('click', () => state.graph && setAllGroups(true));
$('sch-expand')?.addEventListener('click', () => state.graph && setAllGroups(false));
$('sch-arrange')?.addEventListener('click', () => arrange());
$('sch-group')?.addEventListener('click', () => state.graph && groupSelection());
$('sch-repeat')?.addEventListener('click', () => state.graph && repeatDialog());
$('sch-undo')?.addEventListener('click', () => state.graph && stepBack());
$('sch-redo')?.addEventListener('click', () => state.graph && stepBack(true));
$('sch-wide')?.addEventListener('click', wide);
$('sch-ungroup')?.addEventListener('click', () => { for (const id of selected().groups) ungroup(id); });

on('graph-changed', render);
on('drc-marks', () => { if (state.graph) render(); });
on('groups-made', () => requestAnimationFrame(fit));
