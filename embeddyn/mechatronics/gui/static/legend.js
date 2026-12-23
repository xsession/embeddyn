// What the colours of the schematic mean: a small list in its corner. The samples are drawn with the colours and the
// style classes of the drawing itself, so they cannot differ from it. It lists what is in the drawing, or everything.
import { DOMAIN_COLORS, KIND_COLORS, nodeColor } from './store.js';

export const DOMAINS = {
  firmware: ['Firmware', 'a controller: its program runs in an emulator or as a model'],
  electrical: ['Electrical', 'a circuit or an electrical model'],
  mechanical: ['Mechanical', 'motors, gears, bodies'],
  thermal: ['Thermal', 'heat and temperature'],
  environment: ['Environment', 'what acts on the system from outside'],
};
export const KINDS = {
  source: ['Source', 'you set its value: slider, switch, signal generator'],
  instrument: ['Instrument', 'shows signals: scope, meter, gauge'],
  scene: ['3-D body', 'moves in the 3-D view'],
  terminal: ['Named net', 'joins pins by name'],
  bus: ['Bus', 'CAN, UART, I²C, radio …: boards send and receive on it'],
  component: ['Drawn symbol', 'your own symbol: it is not simulated'],
};
const WIRES = {
  net: ['Signal', 'the input reads the output directly'],
  coupling: ['Coupling', 'the value is passed on to the input’s own signal, with gain, offset and limits'],
  probe: ['Probe', 'an instrument or a 3-D body looks at the signal'],
  bus: ['Bus', 'messages to and from a bus'],
  schematic: ['Drawn wire', 'only in the drawing: it is not simulated'],
  mismatch: ['Units differ', 'the two ends have different units'],
};
const KEY = 'embeddynLabLegend';
const kept = (() => { try { return JSON.parse(localStorage.getItem(KEY)) || {}; } catch { return {}; } })();
const NS = 'http://www.w3.org/2000/svg';
const h = (tag, attrs = {}, ...children) => {
  const node = document.createElement(tag);
  for (const [name, value] of Object.entries(attrs)) if (name.startsWith('on')) node[name] = value; else node.setAttribute(name, value);
  node.append(...children);
  return node;
};
const drawn = (tag, attrs, parent) => { const node = document.createElementNS(NS, tag); for (const [name, value] of Object.entries(attrs)) node.setAttribute(name, value); return parent.appendChild(node); };
function sample() { const svg = document.createElementNS(NS, 'svg'); svg.setAttribute('width', 26); svg.setAttribute('height', 12); return svg; }
function box(color) {
  const svg = sample(), g = drawn('g', { class: color ? 'sch-node' : 'sch-group' }, svg);
  drawn('rect', { class: 'body', x: 1, y: 1, width: 24, height: 10, rx: 2 }, g);
  drawn('rect', { class: 'head', x: 1.7, y: 1.7, width: 22.6, height: 5.5, rx: 1.5, ...(color ? { fill: color } : {}) }, g);
  return svg;
}
function wire(kind) { const svg = sample(); drawn('path', { class: `sch-wire ${kind}`, d: 'M1,6H25' }, svg); return svg; }

/** Draws the legend of ``graph`` into the schematic's frame. ``svg`` is the finished drawing. */
export function drawLegend(graph, svg) {
  let panel = document.getElementById('sch-legend');
  if (!graph?.nodes.length) { panel?.remove(); return; }
  if (!panel) panel = svg.parentElement.appendChild(h('div', { id: 'sch-legend' }));
  const change = (what) => { Object.assign(kept, what); try { localStorage.setItem(KEY, JSON.stringify(kept)); } catch { /* only for this visit */ } drawLegend(graph, svg); };
  const nodes = graph.nodes, all = Boolean(kept.all), closed = kept.closed ?? svg.clientWidth < 700;      // a small sheet: folded at first
  const row = (picture, [name, text]) => h('div', { class: 'row', title: text }, picture, name);
  const boxes = [
    ...Object.keys(DOMAIN_COLORS).filter((d) => all || nodes.some((n) => n.kind === 'instance' && n.domain === d)).map((d) => row(box(nodeColor({ kind: 'instance', domain: d })), DOMAINS[d] || [d, ''])),
    ...Object.keys(KIND_COLORS).filter((k) => all || nodes.some((n) => n.kind === k)).map((k) => row(box(nodeColor({ kind: k })), KINDS[k] || [k, ''])),
    ...(all || svg.querySelector('.sch-group') ? [row(box(null), ['Closed group', 'several parts in one box: open it with its ⊞ or a double-click'])] : []),
  ];
  const wires = Object.keys(WIRES).filter((k) => all || svg.querySelector(`.sch-wire.${k}`)).map((k) => row(wire(k), WIRES[k]));
  panel.replaceChildren(
    h('button', { class: 'title', 'aria-expanded': String(!closed), title: closed ? 'What the colours mean' : 'Close the legend', onclick: () => change({ closed: !closed }) }, `${closed ? '▸' : '▾'} Colours`),
    ...(closed ? [] : [
      h('div', { class: 'columns' }, h('div', {}, h('b', {}, 'Boxes'), ...boxes), ...(wires.length ? [h('div', {}, h('b', {}, 'Wires'), ...wires)] : [])),
      h('button', { class: 'more', onclick: () => change({ all: !all }) }, all ? 'Only those in this drawing' : 'Show all'),
    ]));
}
