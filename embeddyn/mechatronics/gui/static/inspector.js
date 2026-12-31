// Property inspector: project, part, wire.
import * as scope from './systree.js';
import { deleteNode, deleteWire, dropSignal, refreshPorts, regraph, renameBus } from './ops.js';
import { FAULT_PRESETS } from './analyzer.js';
import { inspectorPanel } from './breadboard.js';
import { groupTools } from './groups.js';
import { HAND, stacked } from './clusters.js';
import { editComponent } from './components.js';
import { changeNode } from './partforms.js';
import { jobButton, mills } from './gcodeui.js';
import { firmwareForm, fold, modelForm, useTools } from './nodeform.js';
import { sourcePanel } from './firmwaresource.js';
import { debugFpga, hasFpga } from './fpgadebug.js';
import { api, data, emit, findNode, formatValue, markDirty, nodeColor, on, signalUnit, state, toast } from './store.js';
import { deleteSelection, groupInfo, groupSelection, renameGroup, revealNode, selectedNodeIds, stackView, toggleGroup, ungroup } from './schematic.js';

const body = document.getElementById('inspector-body');

function h(tag, attrs = {}, ...children) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === 'class') e.className = v;
    else if (k.startsWith('on')) e.addEventListener(k.slice(2), v);
    else if (v !== undefined && v !== null && v !== false) e.setAttribute(k, v === true ? '' : v);
  }
  for (const c of children.flat()) if (c !== null && c !== undefined) e.append(c instanceof Node ? c : document.createTextNode(String(c)));
  return e;
}

const field = (label, input) => h('div', { class: 'field' }, h('span', { title: label }, label), input);

function input(value, onchange, type = 'text', extra = {}) {
  const el = h('input', { type, value: value ?? '', ...extra });
  el.addEventListener('change', () => onchange(type === 'number' ? (el.value === '' ? null : Number(el.value)) : el.value));
  return el;
}

useTools({ h, input, render });

function signalSelect(value, onchange) {
  const names = Object.keys(state.graph.signals).sort();
  const s = h('select', {}, h('option', { value: '' }, '— none —'),
    names.map((n) => h('option', { value: n, selected: n === value }, n)));
  s.addEventListener('change', () => onchange(s.value || null));
  return s;
}

export function render() {
  body.innerHTML = '';
  const graph = state.graph;
  if (!graph) return;
  if (inspectorPanel(body)) return;           // breadboard view: its own parts and wires
  const sel = state.selection;
  if (sel?.type === 'node') {
    const node = findNode(sel.id);
    if (node) return node.kind === 'instance' ? instancePanel(node) : node.kind === 'terminal' ? terminalPanel(node)
      : node.kind === 'bus' ? busPanel(node) : node.kind === 'component' ? componentPanel(node) : gadgetPanel(node);
  }
  if (sel?.type === 'wire') {
    const wire = graph.wires.find((w) => w.id === sel.id);
    if (wire) return wirePanel(wire);
  }
  if (sel?.type === 'group') {
    const info = groupInfo(sel.id);
    if (info) return groupPanel(info);
  }
  if (sel?.type === 'many') return manyPanel(sel);
  projectPanel();
}

// Several parts, wires and groups (a selection box, Shift/Ctrl+click): make a group of them, or delete them.
function manyPanel(sel) {
  const parts = selectedNodeIds();
  const name = h('input', { type: 'text', placeholder: 'Group name', value: '' });
  const make = () => groupSelection(name.value);
  name.addEventListener('keydown', (e) => { if (e.key === 'Enter') make(); });
  const counts = [parts.length && `${parts.length} part${parts.length === 1 ? '' : 's'}`,
    sel.wires.length && `${sel.wires.length} wire${sel.wires.length === 1 ? '' : 's'}`,
    sel.groups.length && `${sel.groups.length} group${sel.groups.length === 1 ? '' : 's'}`].filter(Boolean).join(', ');
  const hand = sel.groups.filter((id) => groupInfo(id)?.group.hand);
  body.append(
    h('h3', {}, 'Selection'),
    h('div', { class: 'note' }, counts || 'nothing'),
    parts.length ? field('group name', name) : null,
    h('div', { class: 'btn-row' },
      parts.length ? h('button', { class: 'primary', onclick: make, title: 'Ctrl+G' }, 'Make a group') : null,
      hand.length ? h('button', { onclick: () => hand.forEach(ungroup), title: 'Ctrl+Shift+G' }, `Ungroup ${hand.length === 1 ? '' : hand.length}`.trim()) : null,
      h('button', { class: 'danger', onclick: () => deleteSelection(), title: 'Delete' }, 'Delete selected')),
  );
  if (parts.length) {
    body.append(h('h4', {}, 'Parts'), h('ul', { class: 'sys-parts' }, parts.map((id) => h('li', {},
      h('a', { href: '#', title: 'Select only this part', onclick: (e) => { e.preventDefault(); revealNode(id); state.selection = { type: 'node', id }; emit('selection'); emit('graph-changed-soft'); } }, id)))));
  }
  body.append(h('div', { class: 'note', style: 'margin-top:8px' },
    'Drag on the empty sheet to select (left to right: wholly inside; right to left: touching). Shift or Ctrl+click adds or removes. ',
    'Ctrl+A all, Ctrl+G group, Ctrl+Shift+G ungroup, Delete, Esc. Pan with the middle or right button, or Alt+drag.'));
}

function projectPanel() {
  const g = state.graph;
  body.append(
    h('h3', {}, 'Project'),
    field('name', input(g.name, (v) => { g.name = v; markDirty(); })),
    field('macro step [s]', input(g.step_seconds, (v) => { g.step_seconds = v; markDirty(); }, 'number', { step: 'any' })),
    field('duration [s]', input(g.duration_seconds, (v) => { g.duration_seconds = v; markDirty(); }, 'number', { step: 'any' })),
    h('div', { class: 'field' }, h('span', {}, 'description'),
      (() => { const t = h('textarea', { rows: 4 }); t.value = g.description || ''; t.onchange = () => { g.description = t.value; state.dirty = true; }; return t; })()),
    h('div', { class: 'note' }, g.path ? `File: ${g.path}` : `Unsaved. Relative paths resolve against ${g.root}`),
  );
  if (g.system) body.append(...systemTree(g.system));
  const own = scope.signals(), names = Object.entries(g.signals).filter(([name]) => !own || own.has(name)).sort();
  if (scope.treeOf(g).children.length) body.append(h('h4', {}, 'The machine'), scope.treeView({ ...scope.actions, again: render }));
  body.append(h('h4', {}, own ? `Signals of ${scope.chosen().split('/').pop()} (${names.length} of ${Object.keys(g.signals).length})` : `Signals (${names.length})`));
  const table = h('table', { class: 'kv signals' }, h('tr', {}, h('td', {}, 'name'), h('td', {}, 'unit'), h('td', {}, 'initial'), h('td', {}, 'now')));
  for (const [name, spec] of names) {
    table.append(h('tr', {},
      h('td', { title: `${name} (${spec.domain || 'environment'})` }, name),
      h('td', {}, input(spec.unit || '', (v) => { spec.unit = v; state.dirty = true; }, 'text', { style: 'width:46px' })),
      h('td', {}, input(spec.initial ?? 0, (v) => { spec.initial = v ?? 0; state.dirty = true; }, 'number', { step: 'any', style: 'width:64px' })),
      h('td', { 'data-now': name }, formatValue(data.value(name), spec.unit || ''))));
  }
  body.append(table, h('div', { class: 'note', style: 'margin-top:8px' },
    'Select a part or a wire to edit it. Sections such as metrics, verification and scheduler are kept as they are in the file.'));
}

// A group of parts on the schematic (clusters.js): what is in it, and open / close.
function groupPanel(info) {
  const { group } = info;
  if (group.stack) return stackPanel(info);
  const pick = (name) => { revealNode(name); state.selection = { type: 'node', id: name }; emit('selection'); emit('graph-changed-soft'); };
  body.append(
    h('h3', {}, `Group ${group.label}`),
    group.hand ? field('name', input(group.label, (v) => renameGroup(group.id, v || ''))) : null,
    h('div', { class: 'note' }, `${group.hand ? 'Made by hand: ' : ''}${group.members.length} parts${group.block ? ', built from block ' + group.block : ''}; `,
      `${info.inner} wires inside, ${info.ports.length} signals in or out.`),
    h('div', { class: 'btn-row' },
      h('button', { onclick: () => toggleGroup(group.id, !info.collapsed) }, info.collapsed ? 'Open the group' : 'Close the group'),
      group.hand ? h('button', { onclick: () => ungroup(group.id), title: 'Ctrl+Shift+G: the parts stay, the group goes' }, 'Ungroup') : null),
    group.reuse && !stacked(state.graph, group.reuse.of) ? h('div', { class: 'btn-row' }, h('button', { onclick: () => stackView(group.reuse.of, true) }, 'Show all copies as one box')) : null,
    ...(group.hand ? groupTools(group.id) : []),
    h('h4', {}, 'Parts'),
    h('div', { class: 'note' }, info.lines.join(' · ')),
    h('ul', { class: 'sys-parts' }, group.members.map((name) => h('li', {},
      h('a', { href: '#', onclick: (e) => { e.preventDefault(); pick(name); }, title: 'Select this part' }, name)))),
  );
  if (info.ports.length) {
    body.append(h('h4', {}, 'Signals in and out'));
    const table = h('table', { class: 'kv' });
    for (const port of info.ports) table.append(h('tr', {}, h('td', {}, port.direction === 'out' ? 'out' : 'in'),
      h('td', {}, port.display), h('td', {}, `${port.count} wire${port.count === 1 ? '' : 's'}`)));
    body.append(table);
  }
}

// Many copies drawn as one box: what holds for all of them, and the way to a single one.
function stackPanel({ group }) {
  const { copies, of } = group.stack;
  const number = h('input', { type: 'number', min: 1, max: copies.length, value: 1, 'data-grp': 'which' });
  const look = () => { const copy = copies[Math.min(copies.length, Math.max(1, Number(number.value) || 1)) - 1]; revealNode(copy.members[0]); state.selection = { type: 'group', id: HAND + copy.id }; emit('selection'); emit('graph-changed-soft'); };
  number.addEventListener('keydown', (e) => { if (e.key === 'Enter') look(); });
  body.append(
    h('h3', {}, group.label),
    h('div', { class: 'note' }, `${copies.length} copies of ${copies[0].members.length} parts. A change in one is made in all.`),
    field('look at copy', number),
    h('div', { class: 'btn-row' }, h('button', { onclick: look }, 'Show this copy'), h('button', { onclick: () => stackView(of, false) }, 'Show every copy')),
    ...groupTools(HAND + copies[0].id));
}

// A system file (system.py): its tree is the machine tree below (systree.js).
function systemTree(system) {
  return [
    h('h4', {}, `System (${system.instances} parts, ${system.signals} signals)`),
    h('div', { class: 'note' }, 'Built from blocks. Change the block files and open the project again; Save is refused here ',
      'because it would flatten the system, while Save as writes a flat copy.'),
  ];
}

// A placed board made in the board editor (its board.yaml in a board folder): the editor opens it as it is
export const editableBoard = (board) => Boolean(board && state.partsById[`devboard_${board}`]?.board_file);
async function editBoard(board, node) {
  const { openBoardEditor } = await import('./boardbuilder.js');
  await openBoardEditor(board, { node });
}
const boardButton = (board, node) => h('button', { title: 'Open this board in the board editor as it is: add, wire or move its parts; saving updates it here', onclick: () => editBoard(board, node) }, 'Edit the board');

/** The part in the editor it was made in: a board, emulation, actuator or display module opens in its own editor as
 * it is; any other part in the Component builder (Alt+7), where a part saved there opens as itself and any other
 * becomes a new part with its pins. */
export function openInBuilder(node) {
  const options = node.spec?.options || {}, editor = (name, id) => document.dispatchEvent(new CustomEvent(name, { detail: { id } }));
  if (editableBoard(options.board)) return editBoard(options.board, node.id);
  if (options.emulation) return editor('emulation-editor', options.emulation);
  if (node.part?.startsWith('actuatormod_')) return editor('actuator-editor', node.part.slice('actuatormod_'.length));
  if (node.part?.startsWith('displaymod_')) return editor('display-editor', node.settings?.module || node.part.slice('displaymod_'.length));
  const part = partOfModel(node.spec?.model) || state.partsById[node.part], change = changeNode(node, part);      // the specialised editors
  if (part?.id.startsWith('user_')) node = { ...node, part: part.id };
  else if (change) return change();
  document.dispatchEvent(new CustomEvent('builder:node', { detail: node }));
}
const builderButton = (node) => editableBoard(node.spec?.options?.board) ? '' : h('button', { class: 'primary', title: 'Open this part in its editor, change it there and apply that to it', onclick: () => openInBuilder(node) }, '✎ Change…');

function partOfModel(model) {
  const same = (tail) => state.parts.find((p) => p.kind === 'instance' && p.template?.model && tail(p.template.model));
  // A part of one's own is a file: the project names it relative to itself, the library by its full path.
  const own = String(model || '').match(/([^/\\]+\.py:\w+)$/)?.[1];
  return same((m) => m === model) || (own && same((m) => m.split(/[\\/]/).pop() === own));
}

// A board's connectors (board.yaml) and where they lead: the harness that plugs in (Harness workspace, RouteCore),
// the board editor, the BOM. harness.js opens the links.
function boardLinks(node, board) {
  const open = (link) => document.dispatchEvent(new CustomEvent('harness:open', { detail: { app: 'embeddyn', ...link } }));
  const list = h('div', { class: 'note' }, 'Reading its connectors…');
  const row = h('div', { class: 'btn-row' },
    h('button', { title: 'The board connectors of this project: pick plug, contact, wire and length (Harness workspace)', onclick: () => open({ ws: 'harness', node: node.id }) }, 'Harness connectors'),
    h('button', { title: 'Bill of materials of the project, with the harness (Harness workspace)', onclick: () => { open({ ws: 'harness', node: node.id }); document.querySelector('#harness-tabs [data-tab="bom"]')?.click(); } }, 'BOM'));
  body.append(h('h4', {}, 'Connectors'), list, row);
  api(`harness/connectors?board=${encodeURIComponent(board)}`).then((connectors) => {
    if (!Array.isArray(connectors) || !connectors.length) {
      list.textContent = 'No connectors listed for this board (board.yaml: connectors).';
      return;
    }
    list.replaceChildren(h('table', { class: 'kv' }, ...connectors.map((c) => h('tr', {},
      h('td', {}, c.id), h('td', {}, h('code', {}, c.mpn || '—'), ' ', c.label || ''),
      h('td', {}, h('button', { class: 'link', title: `The plug on ${c.id} in the harness`, onclick: () => open({ ws: 'harness', node: node.id, connector: c.id }) }, 'harness ⇢'))))));
  }).catch(() => { list.textContent = ''; });
}

function instancePanel(node) {
  const spec = node.spec;
  spec.options = spec.options || {};
  const options = spec.options;
  body.append(
    h('h3', {}, h('span', { class: 'tag', style: `background:${nodeColor(node)}` }, node.domain), ' ', node.id),
    node.part?.startsWith('actuatormod_') ? h('div', { class: 'btn-row' },              // an actuator of the designer (parts.py)
      h('button', { title: 'Open it in the actuator designer: its values, its test run, its wires', onclick: () => document.dispatchEvent(new CustomEvent('actuator-editor', { detail: { id: node.part.slice('actuatormod_'.length) } })) }, 'Edit the actuator')) : '',
    spec.options?.emulation ? h('div', { class: 'btn-row' },                         // an emulation of the assigner (parts.py)
      h('button', { title: 'Open it in the emulation assigner: its platform, firmware and signals', onclick: () => document.dispatchEvent(new CustomEvent('emulation-editor', { detail: { id: spec.options.emulation } })) }, 'Edit the emulation')) : '',
    editableBoard(options.board) ? h('div', { class: 'btn-row' }, boardButton(options.board, node.id)) : '',   // a board of the board editor
    mills(node) ? h('div', { class: 'btn-row' }, jobButton(node)) : '',               // what it mills can be tried and its program improved
    field('label', input(node.label, (v) => { node.label = v || node.id; markDirty(); })),
  );
  if (options.backend === 'python') {
    const part = partOfModel(spec.model);
    if (part?.parameters && Object.keys(part.parameters).length) {
      body.append(h('h4', {}, 'Plant parameters'));
      const params = options.parameters = options.parameters || {};
      const table = h('table', { class: 'kv' });
      for (const [name, def] of Object.entries(part.parameters)) {
        const current = params[name];
        const el = h('input', { value: current === undefined ? '' : (Array.isArray(current) ? current.join(', ') : current), placeholder: Array.isArray(def) ? def.join(', ') : String(def) });
        el.onchange = async () => {
          const raw = el.value.trim();
          if (raw === '') delete params[name];
          else if (Array.isArray(def) || typeof def === 'number') {
            const numbers = raw.split(Array.isArray(def) ? ',' : '\n').map((x) => (x.trim() === '' ? NaN : Number(x)));
            if (!raw.startsWith('@') && !numbers.every(Number.isFinite)) { toast(`${name}: "${raw}" is not a number`, true); render(); return; }
            params[name] = raw.startsWith('@') ? raw : Array.isArray(def) ? numbers : numbers[0];
          }
          else params[name] = raw;
          state.dirty = true;
          // a model whose pins follow its parameters (a motor's drive, an encoder's kind): ask for them again
          const before = node.ports.map((port) => port.name).join();
          try { const left = await fitPins(node); await refreshPorts(node); left.forEach(dropSignal); } catch (error) { toast(error.message, true); return; }
          if (node.ports.map((port) => port.name).join() !== before) render();
        };
        table.append(h('tr', { class: current === undefined ? '' : 'nf-own', title: current === undefined ? '' : `Changed: the part's own value is ${Array.isArray(def) ? def.join(', ') : def}. Empty it to go back` }, h('td', {}, name), h('td', {}, el)));
      }
      body.append(table, h('div', { class: 'note' }, 'Empty = plant default. "@name" uses a project parameter.'));
    }
  }
  if (options.backend === 'renode-part') {
    body.append(h('div', { class: 'note' }, `Runs inside ${options.of}: one Renode emulates both.`));
  }
  if (options.backend === 'renode') {
    const part = state.partsById[node.part];
    if (hasFpga(node)) body.append(h('h4', {}, 'FPGA'), h('div', { class: 'btn-row' }, h('button', { title: 'Hold its design at a clock, watch its signals, step through the program of a processor in it', onclick: () => debugFpga(node) }, 'Debug the FPGA')));
    body.append(sourcePanel(node), firmwareForm(node, part?.template?.options?.firmware || '', part?.category === 'Dev boards' ? part.description : ''));
  } else {
    const form = modelForm(node);
    if (form) body.append(form);
  }
  if (options.board) boardLinks(node, options.board);
  const table = h('table', { class: 'kv' });
  for (const port of options.backend === 'renode' ? [] : node.ports) {                   // a firmware part's are its signals, above
    table.append(h('tr', {}, h('td', {}, (port.direction === 'in' ? '→ ' : '← ') + port.name),
      h('td', { title: port.label || '' }, port.signal ? `${port.signal}${port.unit ? ' [' + port.unit + ']' : ''}` : h('i', {}, port.direction === 'in' ? 'unconnected (default)' : 'not mapped'))));
  }
  const pins = node.ports.length;
  if (options.backend !== 'renode') body.append(...(pins > 16 ? [fold(node, 'pins', 'Pins', () => table, { count: pins })] : [h('h4', {}, `Pins (${pins})`), table]));
  body.append(fold(node, 'how', 'How it is simulated', () => howSimulated(node), { hint: 'Which program works this part out, and its place in the project' }),
    fold(node, 'text', 'Options as text (YAML)', () => optionsText(node), { hint: 'Everything the part has, also what the form has no field for' }),
    h('div', { class: 'btn-row' }, builderButton(node), h('button', { class: 'danger', onclick: () => { deleteNode(node.id); emit('selection'); } }, 'Delete part')));
}

// A simulator of a plugin: what it no longer has loses its signal, and a new output gets one, as when the part was placed.
export async function fitPins(node) {
  const options = node.spec.options, { pins } = await api('enginepins', { spec: node.spec, root: state.graph.root });
  if (!pins) return [];
  const before = Object.values(options.outputs || {});
  for (const side of ['inputs', 'outputs']) {
    options[side] = Object.fromEntries(Object.entries(options[side] || {}).filter(([name]) => name in pins[side]));
  }
  for (const [name, unit] of Object.entries(pins.outputs)) {
    if (options.outputs[name]) continue;
    const signal = options.outputs[name] = `${node.id}.${name}`;
    state.graph.signals[signal] ??= { domain: node.domain || 'environment', unit, initial: 0 };
  }
  return before.filter((signal) => signal.startsWith(`${node.id}.`) && !Object.values(options.outputs).includes(signal));
}

const BACKENDS = [['python', 'Python model'], ['renode', 'Renode: firmware'], ['renode-part', 'part of another Renode'], ['ngspice-shared', 'ngspice: circuit'], ['ngspice', 'ngspice, a run of its own'],
  ['ltspice', 'LTspice'], ['webots', 'Webots'], ['mujoco', 'MuJoCo'], ['fmu', 'FMU'], ['replay', 'recording (CSV)'], ['mock', 'stand-in without a simulator'], ['auto', 'chosen by its domain']];
function howSimulated(node) {
  const spec = node.spec, options = spec.options;
  const set = async (target, key, value) => {
    const before = target[key];
    if (value === undefined) delete target[key]; else target[key] = value;
    try { await refreshPorts(node); } catch (error) { target[key] = before; toast(error.message, true); }
    render();
  };
  const pick = (value, list, change) => { const s = h('select', {}, list.map(([v, t]) => h('option', { value: v, selected: v === value }, t))); s.onchange = () => change(s.value); return s; };
  return [
    field('worked out by', pick(options.backend || 'auto', BACKENDS, (v) => set(options, 'backend', v))),
    field('model', input(spec.model || '', (v) => set(spec, 'model', v.trim() || undefined))),
    field('domain', pick(spec.domain, ['firmware', 'electrical', 'mechanical', 'thermal', 'environment'].map((d) => [d, d]), (v) => { spec.domain = v; node.domain = v; markDirty(); render(); })),
  ];
}

function optionsText(node) {
  const area = h('textarea', { rows: 14, spellcheck: 'false', 'aria-label': 'Options as text (YAML)' });
  api('yaml/dump', { value: node.spec.options }).then((r) => (area.value = r.text)).catch((error) => toast(error.message, true));
  return [area, h('div', { class: 'btn-row' }, h('button', { onclick: async () => {
    const before = node.spec.options;
    try {
      const { value } = await api('yaml/parse', { text: area.value });
      if (!value || typeof value !== 'object' || Array.isArray(value)) throw new Error('The options are a list of "name: value" lines');
      node.spec.options = value;
      await refreshPorts(node);
      toast('Options applied');
      render();
    } catch (error) { node.spec.options = before; toast(error.message, true); }
  } }, 'Apply options'))];
}

function terminalPanel(node) {
  const port = node.ports[0];
  body.append(h('h3', {}, 'Net label'), h('div', { class: 'note' },
    `Signal ${port.signal} is ${port.direction === 'out' ? 'read by a coupling' : 'driven by a coupling'} but no part exposes it as a pin.`));
}

function busPanel(node) {
  const topic = node.topic || node.label;
  const boards = (end) => state.graph.wires.filter((w) => w.kind === 'bus' && w[end].node === node.id)
    .map((w) => { const other = end === 'target' ? w.source : w.target; return `${other.node}.${other.port.replace(/^event:/, '')}`; });
  const metadata = state.graph.extra.metadata = state.graph.extra.metadata || {};
  const analyzer = metadata.analyzer = metadata.analyzer || {};
  const decoded = (analyzer.topics || []).includes(topic);
  const extra = state.graph.extra;
  const medium = (extra.media || {})[topic];
  body.append(
    h('h3', {}, h('span', { class: 'tag', style: `background:${nodeColor(node)}` }, 'bus'), ' ', topic),
    field('topic', input(topic, (v) => renameBus(topic, v).catch((error) => toast(error.message, true)), 'text',
      { title: 'Renaming moves every board on the bus, its medium and the analyzer topic to the new name' })),
    field('protocol', (() => {
      const names = { can: 'CAN', ble: 'BLE', wifi: 'Wi-Fi', nfc: 'NFC', rfid: 'RFID', lora: 'LoRa', i2c: 'I2C', spi: 'SPI', uart: 'UART', rs485: 'RS-485', eth: 'Ethernet' };
      const set = (extra.media || {})[topic]?.protocol || '';
      const s = h('select', { title: 'Which bus this is, when the topic name does not say (cable checks and faults follow it)' },
        h('option', { value: '' }, `from the topic${node.protocol && !set ? ' (' + node.protocol + ')' : ''}`),
        Object.entries(names).map(([k, v]) => h('option', { value: k, selected: k === set }, v)));
      s.onchange = () => {
        extra.media = extra.media || {};
        const spec = { ...(extra.media[topic] || {}) };
        if (s.value) spec.protocol = s.value; else delete spec.protocol;
        if (Object.keys(spec).length) extra.media[topic] = spec; else delete extra.media[topic];
        regraph().catch((error) => toast(error.message, true));
      };
      return s;
    })()),
    field('publishers', h('code', {}, boards('target').join(', ') || 'none')),
    field('subscribers', h('code', {}, boards('source').join(', ') || 'none')),
    field('medium', h('code', { title: medium ? JSON.stringify(medium, null, 1) : '' }, medium
      ? Object.keys(medium).filter((k) => !['seed', 'protocol', 'kind'].includes(k)).join(', ') || 'ideal (no impairments)' : 'ideal (no impairments)')),
    h('div', { class: 'note' }, 'Wire a board\'s ⇄ event output to "from boards" and "to boards" to its ⇄ event inputs. '
      + 'Cables, radio links and the full set of impairments: Analyzer → ⚡ Medium (topic ' + topic + ').'),
    mediumEditor(topic),
    h('div', { class: 'btn-row' },
      h('button', { disabled: decoded, title: 'Add this topic to metadata.analyzer.topics', onclick: () => {
        analyzer.topics = [...(analyzer.topics || []), topic]; markDirty(); render(); toast(`The analyzer decodes ${topic} on the next run`);
      } }, decoded ? 'Decoded in the analyzer' : 'Decode in the analyzer'),
      h('button', { class: 'danger', onclick: () => { deleteNode(node.id); emit('selection'); } }, 'Delete bus')));
}

// Quick impairments of a bus (the project's media: section): bit error rate, loss and wired-bus faults.
function mediumEditor(topic) {
  const extra = state.graph.extra;
  const get = () => (extra.media || {})[topic] || {};
  const put = (spec) => {
    const clean = Object.fromEntries(Object.entries(spec).filter(([, v]) => v !== undefined && v !== null && v !== ''));
    extra.media = extra.media || {};
    if (Object.keys(clean).filter((k) => k !== 'seed').length) extra.media[topic] = { seed: 1, ...clean };
    else delete extra.media[topic];
    if (!Object.keys(extra.media).length) delete extra.media;
    regraph().catch((error) => toast(error.message, true));        // the bus node's ⚡ follows
  };
  const spec = get();
  const faults = h('textarea', { rows: 3, class: 'json', spellcheck: 'false', placeholder: '{"baud_error_pct": 5}' },
    spec.faults ? JSON.stringify(spec.faults) : '');
  faults.addEventListener('change', () => {
    const text = faults.value.trim();
    try { put({ ...get(), faults: text ? JSON.parse(text) : undefined }); faults.classList.remove('bad'); }
    catch { faults.classList.add('bad'); toast('faults: a JSON object', true); }
  });
  const presets = h('select', {}, h('option', { value: '' }, 'add a fault preset…'),
    Object.keys(FAULT_PRESETS).map((name) => h('option', { value: name }, name)));
  presets.addEventListener('change', () => {
    const preset = FAULT_PRESETS[presets.value];
    if (preset) put({ ...get(), kind: get().kind || 'wired', faults: { ...(get().faults || {}), ...preset } });
  });
  return h('div', {},
    h('h4', {}, 'Impairments'),
    field('bit error rate', input(spec.bit_error_rate ?? '', (v) => put({ ...get(), bit_error_rate: v ?? undefined }), 'number', { step: 'any', min: 0 })),
    field('loss (0..1)', input(spec.loss ?? '', (v) => put({ ...get(), loss: v ?? undefined }), 'number', { step: 'any', min: 0, max: 1 })),
    field('faults', presets), faults,
    h('div', { class: 'btn-row' }, h('button', { disabled: !Object.keys(spec).some((k) => !['seed', 'protocol'].includes(k)), onclick: () => put({ protocol: get().protocol }) }, 'Clean medium')));
}

function componentPanel(node) {
  body.append(h('h3', {}, node.label), h('div', { class: 'note' }, 'Custom schematic component'));
  for (const port of node.ports) {
    body.append(field(port.name, h('span', {}, `${port.direction === 'in' ? 'Input' : 'Output'}${port.unit ? ' · ' + port.unit : ''}`)));
  }
  body.append(h('div', { class: 'btn-row' },
    h('button', { onclick: () => editComponent(node), title: 'Its name and pins on the schematic' }, 'Edit symbol…'), builderButton(node),
    h('button', { class: 'danger', onclick: () => deleteNode(node.id) }, 'Delete')));
}

function gadgetPanel(node) {
  const part = state.partsById[node.part];
  node.settings = node.settings || {};
  body.append(
    h('h3', {}, h('span', { class: 'tag', style: `background:${nodeColor(node)}` }, node.kind), ' ', node.id),
    h('div', { class: 'note' }, part?.description || ''),
    field('label', input(node.label, (v) => { node.label = v || node.id; markDirty(); })),
    h('h4', {}, node.kind === 'source' ? 'Output' : 'Channels'),
  );
  if (node.part?.startsWith('displaymod_')) {        // a display module (parts.py): it is emulated on a board
    const module = node.settings.module || node.part.slice('displaymod_'.length);
    body.append(h('div', { class: 'btn-row' },
      h('button', { class: 'primary', title: 'Choose its board (one of yours, a board Renode knows or a new one) and wire its pins there; the board comes onto the schematic with this screen showing its frames',
        onclick: async () => { const { openBoardEditor } = await import('./boardbuilder.js'); openBoardEditor('', { add: `display:${module}`, screen: node.id }); } }, 'Put on a board…'),
      h('button', { title: 'Open the module in the display editor', onclick: () => document.dispatchEvent(new CustomEvent('display-editor', { detail: { id: module } })) }, 'Edit the module')));
    if (!node.ports[0]?.signal) body.append(h('div', { class: 'note' }, 'Not on a board yet: it shows nothing until a board drives it.'));
  }
  if (node.part === 'board_panel' && editableBoard(node.settings.board)) {     // the picture of a placed board
    const owner = state.graph.nodes.find((n) => n.spec?.options?.board === node.settings.board && node.id.startsWith(`${n.id}_`));
    body.append(h('div', { class: 'btn-row' }, boardButton(node.settings.board, owner?.id || '')));
  }
  for (const port of node.ports) {
    if (node.kind === 'source') {
      body.append(field(port.name, h('code', {}, port.signal)));
      continue;
    }
    body.append(field(port.name, signalSelect(port.signal, (signal) => {
      state.graph.wires = state.graph.wires.filter((w) => w.kind === 'schematic' || !(w.target.node === node.id && w.target.port === port.name));
      port.signal = signal;
      if (signal) {
        const producer = state.graph.nodes.find((n) => n.id !== node.id && n.ports.some((p) => p.direction === 'out' && p.signal === signal));
        if (producer) {
          const p = producer.ports.find((q) => q.direction === 'out' && q.signal === signal);
          state.graph.wires.push({ id: 'p' + Date.now().toString(36), kind: 'probe', signal, source: { node: producer.id, port: p.name }, target: { node: node.id, port: port.name } });
        }
      }
      markDirty();
    })));
  }
  body.append(h('h4', {}, 'Settings'));
  for (const [key, value] of Object.entries(node.settings || {})) {
    if (value !== null && typeof value === 'object') continue;
    let el;
    if (key === 'card' || key === 'timebase' || key === 'mode' || key === 'layout' || key === 'window') continue;   // set on the instrument card
    if (key === 'module' && node.part?.startsWith('displaymod_')) continue;                          // which module it is
    if (typeof value === 'boolean') {
      el = h('input', { type: 'checkbox', checked: value });
      el.onchange = () => { node.settings[key] = el.checked; markDirty(); };
    } else if (typeof value === 'number') {
      el = input(value, (v) => { node.settings[key] = v ?? 0; markDirty(); }, 'number', { step: 'any' });
    } else if (key === 'color') {
      el = input(value, (v) => { node.settings[key] = v; markDirty(); }, 'color');
    } else if (key === 'unit' && node.kind === 'scene') {
      el = h('select', {}, ['auto', 'rad', 'deg'].map((u) => h('option', { selected: u === value }, u)));
      el.onchange = () => { node.settings[key] = el.value; state.dirty = true; };
    } else {
      el = input(value, (v) => {
        node.settings[key] = v;
        if (key === 'unit' && node.kind === 'source' && state.graph.signals[node.ports[0].signal]) state.graph.signals[node.ports[0].signal].unit = v;
        markDirty();
      }, 'text', /(^|_)(path|file|folder|dir)$/.test(key) ? { 'data-browse': /folder|dir/.test(key) ? 'dir' : 'file', 'data-base': 'project' } : {});
    }
    body.append(field(key, el));
  }
  const params = node.part === 'scene_model' ? node.settings.model?.params || [] : [];
  if (params.length) body.append(h('h4', {}, 'Its parameters'), ...params.map((p) => field(`${p.name}${p.unit ? ` [${p.unit}]` : ''}`, input(p.value, (v) => { p.value = v !== '' && Number.isFinite(Number(v)) ? Number(v) : v; markDirty(); }))));
  if (node.kind === 'scene') body.append(h('div', { class: 'note' }, 'x, z: position on the floor [m]; yaw [deg]. Angles in deg or rad follow the signal unit unless "unit" is set.'));
  body.append(h('div', { class: 'btn-row' }, builderButton(node), h('button', { class: 'danger', onclick: () => { deleteNode(node.id); emit('selection'); } }, 'Delete')));
}

function wirePanel(wire) {
  body.append(h('h3', {}, `Wire · ${wire.kind}`));
  body.append(field('from', h('code', {}, `${wire.source.node}.${wire.source.port}`)), field('to', h('code', {}, `${wire.target.node}.${wire.target.port}`)));
  if (wire.kind === 'schematic') {
    body.append(h('div', { class: 'note' }, 'Schematic connection saved with the drawing.'));
  } else {
    body.append(field('signal', h('code', {}, wire.signal + (signalUnit(wire.signal) ? ` [${signalUnit(wire.signal)}]` : ''))));
  }
  if (wire.kind === 'coupling') {
    body.append(field('target signal', h('code', {}, wire.target_signal)));
    const spec = wire.spec = wire.spec || {};
    if (!spec.transform && ('gain' in spec || 'offset' in spec)) {      // shorthand -> explicit transform
      spec.transform = { type: 'affine', gain: spec.gain ?? 1, offset: spec.offset ?? 0 };
      delete spec.gain; delete spec.offset;
    }
    const t = spec.transform = spec.transform || {};
    body.append(h('h4', {}, 'Transform (target = f(source))'),
      field('type', (() => {
        const s = h('select', {}, ['affine', 'identity', 'clamp', 'deadband', 'quantize'].map((x) => h('option', { selected: x === (t.type || 'affine') }, x)));
        s.onchange = () => { t.type = s.value; markDirty(); };
        return s;
      })()),
      // A number, or a project parameter: @name, -@name, 1/@name (e.g. gain @motor.kt).
      ...['gain', 'offset', 'min', 'max', 'deadband'].map((k) => field(k, input(t[k], (v) => {
        const text = String(v ?? '').trim();
        if (text === '') delete t[k];
        else if (Number.isFinite(Number(text))) t[k] = Number(text);
        else if (/^-?\s*(1\s*\/\s*)?@[A-Za-z_][\w.\-]*$/.test(text)) t[k] = text;
        else { toast(`${k}: a number or @parameter`, true); return; }
        markDirty();
      }, 'text', { placeholder: k === 'gain' ? '1 or @param' : k === 'offset' ? '0 or @param' : '' }))),
      field('delay steps', input(spec.delay_steps ?? 0, (v) => { spec.delay_steps = v || 0; markDirty(); }, 'number', { min: 0, step: 1 })));
  } else if (wire.kind === 'bus') {
    body.append(h('div', { class: 'note' }, `Event connection on bus ${wire.signal}: frames (CAN, UART, I2C, Ethernet…) as events, `
      + 'not a sampled signal. Deleting the wire takes the pin off the bus.'));
  } else if (wire.kind === 'net') {
    body.append(h('div', { class: 'note' }, 'The input reads this signal directly. To scale it, map the input to its own signal in the options and add a coupling.'));
  } else if (wire.kind === 'probe') {
    body.append(h('div', { class: 'note' }, 'Probe: the instrument or body observes the signal; the simulation is unchanged.'));
  }
  body.append(h('div', { class: 'btn-row' }, h('button', { class: 'danger', onclick: () => { deleteWire(wire.id); emit('selection'); } }, 'Delete wire')));
}

on('selection', render);
on('graph-loaded', render);
on('scope', render);

/** The present values in the project's signal list, while a run goes on and after it. */
export function updateNow() {
  for (const cell of document.querySelectorAll('#inspector [data-now]')) cell.textContent = formatValue(data.value(cell.dataset.now), state.graph?.signals[cell.dataset.now]?.unit || '');
}
