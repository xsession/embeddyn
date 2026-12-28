// embeddyn Lab: what a component of the catalog looks like, in its list and at its side: the block with its pins and the thing in 3-D.
//
// The Arduino parts carry both of their own. A chip that sits on one of them (a BME280 on its breakout) shows that module. For the others,
// mostly debug targets and memories, the catalog knows neither: they show a usual package and the pins of their bus, and it is said so.
import { block, entries, entry, lookNamed, picture, thumbnail } from './partviews.js';
import { loadShapes, shapes } from './render3d.js';
import { api } from './store.js';

const COLOR = { sensor: '#2e7d4f', actuator: '#b5542a', display: '#2f5fa8', devboard: '#1d6fa5', mcu: '#26435f', fpga: '#5b3f8c', memory: '#5f6670' };
const SIGN = { sensor: '◉', actuator: '⚙', display: '▭', devboard: '▦', mcu: '▣', fpga: '▩', memory: '▤' };
const PACKAGE = { pack_bga: 'a chip with balls below', pack_qfp: 'a chip with legs on four sides', pack_soic: 'a chip with eight legs', pack_tsop: 'a flat memory chip', breakout: 'a small sensor board', lcd: 'a display module',
  driver_a4988: 'a stepper driver', driver_relay_5v: 'a relay module', mover_valve_direct: 'a valve', mover_servo_bus: 'a bus servo', driver_tb6612: 'a driver board' };
const plain = (text) => String(text || '').toLowerCase().replace(/[^a-z0-9]/g, '');
const slugOf = (c) => c.metadata?.slug || c.id.split(':').pop();
export const colorOfKind = (kind) => COLOR[kind] || '#5f6670';

/** The catalog can only tell once the shapes are there. */
export const ready = () => loadShapes().then(() => true, () => false);

let named = null;
/** The simplest module that carries this chip. */
function carrier(component) {
  const table = shapes(), model = plain(component.model);
  if (!table || model.length < 5 || !['sensor', 'actuator', 'display'].includes(component.kind)) return null;
  named ||= Object.values(table).map((p) => ({ part: p, text: plain(p.model) })).sort((a, b) => a.text.length - b.text.length);
  const on = named.filter((n) => n.text.includes(model));
  return (on.find((n) => n.part.kind === component.kind) || on[0])?.part || null;
}
function usual({ kind, bus, model }) {
  if (kind === 'mcu') return bus === 'swd' ? 'pack_qfp' : 'pack_bga';
  if (kind === 'fpga') return 'pack_bga';
  if (kind === 'memory') return bus === 'nand' ? 'pack_tsop' : 'pack_soic';
  if (kind === 'display') return 'lcd';
  if (kind === 'actuator') return /relay/i.test(model) ? 'driver_relay_5v' : /valve/i.test(model) ? 'mover_valve_direct' : /servo|lx16|dynamixel|sts?\d{4}/i.test(model) ? 'mover_servo_bus' : bus === 'step_dir' ? 'driver_a4988' : 'driver_tb6612';
  return 'breakout';
}
const partLook = (slug) => ({ key: `part:${slug}`, node: { id: slug, icon: 'part', settings: { component: slug }, ports: [] } });

/** {look, how: 'own' | 'module' | 'usual', module?, words} */
export function seen(component) {
  const table = shapes(), slug = slugOf(component);
  if (table?.[slug]?.shape && component.metadata?.shape) return { look: partLook(slug), how: 'own', words: '' };
  const on = carrier(component);
  if (on) return { look: partLook(on.id), how: 'module', module: on, words: `Shown on a module that carries it: ${on.model}.` };
  const key = usual(component);
  return { look: lookNamed(key), how: 'usual', words: `A stand-in, ${PACKAGE[key]}: the catalog has no shape of this one.` };
}

const POWER = /^(v\+?$|v[a-z]*\d*$|vcc|vdd|vin|gnd|com$|[35]v3?$|\d+v$|g$|\+|-$|aref|led[ak]$|blk?$)/i;
/** Its pins on both sides of the block: supply first. */
async function pinsOf(component, found) {
  const own = (found.how === 'own' ? component.metadata.pins : found.module?.pins) || [];
  if (own.length) {
    const power = own.filter((p) => POWER.test(p)), rest = own.filter((p) => !POWER.test(p)), all = [...power, ...rest], half = own.length < 13 && power.length && rest.length ? power.length : Math.ceil(all.length / 2);
    return { left: all.slice(0, half), right: all.slice(half), words: found.how === 'module' ? 'The pins of that module.' : '' };
  }
  const { bus_pins: pins = [] } = await api('builder/catalog', { component });
  return { left: pins.filter((_, k) => k < Math.ceil(pins.length / 2)), right: pins.slice(Math.ceil(pins.length / 2)), words: `The usual pins of ${String(component.bus).toUpperCase()}: supply and others are in its data sheet.` };
}

/** Block and picture of the chosen component, into two hosts. `drawn`: its shape is already there. */
export async function show(component, { block: at, picture: host, drawn = false }) {
  await ready();
  if (!at.isConnected) return;
  const found = seen(component), said = (text) => Object.assign(document.createElement('p'), { className: 'ps-soft', textContent: text });
  if (!drawn) { const room = document.createElement('div'); host.replaceChildren(room, ...(found.words ? [said(found.words)] : [])); picture(room, found.look); }
  try {
    const { left, right, words } = await pinsOf(component, found);
    if (!at.isConnected) return;
    const most = 14, more = Math.max(0, left.length - most) + Math.max(0, right.length - most), list = (names) => names.map((name) => ({ name }));
    at.replaceChildren(block(component.model, colorOfKind(component.kind), list(left), list(right), { most }), said([words, more ? `${more} more pins are not drawn here.` : ''].filter(Boolean).join(' ')));
  } catch (error) { at.replaceChildren(said(`Its pins could not be read: ${error.message}`)); }
}

const usualOnly = (component) => (seen(component).how === 'usual' ? 'cat-usual' : '');
const pictureOf = (component) => thumbnail(seen(component).look, { sign: SIGN[component.kind] || '▢', color: colorOfKind(component.kind) });
/** The small pictures of a table: one into each `.cat-pic` of its rows. */
export const fill = (rows, components) => rows.forEach((row) => { const c = components[Number(row.dataset.index)]; if (usualOnly(c)) row.classList.add('cat-usual'); row.querySelector('.cat-pic')?.replaceChildren(pictureOf(c)); });
/** The same list as cards or large pictures. */
export const cards = (components, { choose, open }) => entries(components.map((c, index) => entry({ look: seen(c).look, name: c.model, text: [c.kind, c.vendor, c.bus && c.bus.toUpperCase()].filter(Boolean).join(' · '), sign: SIGN[c.kind], color: colorOfKind(c.kind),
  attrs: { class: usualOnly(c), 'data-index': index, 'aria-pressed': 'false', onclick: () => choose(index), ondblclick: () => open(index) } })));
