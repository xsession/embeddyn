// What the right mouse button offers on the schematic: for a part, a wire, a group (or a stack of copies), several of
// them, or the empty sheet. The same is in the panel on the right and on the keys.
import { askText } from './browse.js';
import { open } from './contextmenu.js';
import { deleteWire } from './ops.js';
import { repeatDialog } from './groups.js';
import { quickAdd } from './quickadd.js';
import { editableBoard, openInBuilder } from './inspector.js';
import { editComponent } from './components.js';
import { editSource, isFirmware, openPins } from './firmwaresource.js';
import { debugFpga, hasFpga } from './fpgadebug.js';
import { api, batch, emit, findNode, markDirty, state, stepBack, toast } from './store.js';
import * as sheet from './schematic.js';

const count = (n, one) => `${n} ${one}${n === 1 ? '' : 's'}`;

/** The wires of these parts; `outer`: only those to parts that are not among them. */
export function wiresOf(ids, outer = false) {
  const inside = new Set(ids);
  return state.graph.wires.filter((w) => (outer ? inside.has(w.source.node) !== inside.has(w.target.node) : inside.has(w.source.node) || inside.has(w.target.node)));
}
function disconnect(wires) {
  const bus = wires.filter((w) => w.kind === 'bus');
  batch(() => { for (const w of [...wires.filter((x) => x.kind !== 'bus'), ...bus]) deleteWire(w.id); });
  toast(`${count(wires.length, 'wire')} removed`);
}

export function showProperties() {
  if (document.body.classList.contains('wide')) sheet.wide();
  const panel = document.getElementById('inspector');
  emit('selection');
  panel.scrollTop = 0;
  panel.classList.remove('flash'); void panel.offsetWidth; panel.classList.add('flash');
  panel.querySelector('input:not([type=checkbox]), select, textarea')?.focus({ preventScroll: true });
}

export async function duplicate(ids) {
  try {
    const result = await api('group/duplicate', { graph: state.graph, nodes: ids });
    state.graph = result.graph;
    markDirty();
    sheet.setSelection({ nodes: result.made, wires: [], groups: [] });
    toast(`${count(result.made.length, 'part')} more, on ${result.made.length === 1 ? 'its' : 'their'} own: ${result.made.slice(0, 4).join(', ')}${result.made.length > 4 ? ' …' : ''}`);
  } catch (error) { toast(error.message, true); }
}

async function rename(node) {
  const name = await askText({ title: 'Rename', label: 'Name shown on the schematic', value: node.label || node.id });
  if (name === null || !name.trim() || name.trim() === node.label) return;
  node.label = name.trim();
  markDirty();
  emit('selection');
}

function align(ids, axis) {
  const nodes = ids.map(findNode).filter(Boolean), least = Math.min(...nodes.map((n) => n[axis]));
  for (const n of nodes) n[axis] = least;
  markDirty();
}

function editor(node) {
  const options = node.spec?.options || {};
  if (node.kind === 'component') return { label: 'Edit the component…', work: () => editComponent(node) };
  if (['source', 'instrument', 'scene'].includes(node.kind) && !node.part?.startsWith('displaymod_')) return state.partsById[node.part] ? { label: 'Change…', work: () => openInBuilder(node) } : null;
  if (node.kind !== 'instance') return null;
  const what = editableBoard(options.board) ? 'Edit the board…' : options.emulation ? 'Edit the emulation…' : node.part?.startsWith('actuatormod_') ? 'Edit the actuator…'
    : node.part?.startsWith('displaymod_') ? 'Edit the display…' : 'Change…';
  return { label: what, work: () => openInBuilder(node) };
}

const remove = (label, title) => ({ label, title, keys: 'Del', danger: true, work: () => sheet.deleteSelection() });

function partItems(node) {
  const wires = wiresOf([node.id]), single = ['bus', 'terminal'].includes(node.kind);
  const near = [...new Set(wires.flatMap((w) => [w.source.node, w.target.node]))].filter((id) => findNode(id));
  return [
    `${node.label || node.id}${node.label && node.label !== node.id ? ` (${node.id})` : ''}`,
    { label: 'Properties', work: showProperties },
    editor(node) || undefined,
    isFirmware(node) && { label: 'Edit the source in VS Code', title: 'Opens the folder with the source and the build script of its program', work: () => editSource(node) },
    isFirmware(node) && { label: 'Open in the pin configurator', title: 'Its pin plan (.zpinproj); a new one with the pins used here when it has none', work: () => openPins(node) },
    hasFpga(node) && { label: 'Debug the FPGA', title: 'Hold its design at a clock, watch its signals, step through the program of a processor in it', work: () => debugFpga(node) },
    node.kind !== 'bus' && { label: 'Rename…', work: () => rename(node) },
    null,
    !single && { label: 'Duplicate', title: 'One more, on its own, fed by the same signals', work: () => duplicate([node.id]) },
    !single && { label: 'Repeat…', title: 'Many copies that stay alike', keys: 'Ctrl+D', work: () => repeatDialog() },
    { label: 'Make a group', keys: 'Ctrl+G', work: () => sheet.groupSelection() },
    null,
    { label: 'Select what it is wired to', off: near.length < 2, work: () => sheet.setSelection({ nodes: near, wires: [], groups: [] }) },
    { label: wires.length ? `Disconnect ${count(wires.length, 'wire')}` : 'Disconnect', off: !wires.length, work: () => disconnect(wires) },
    null,
    remove('Delete'),
  ];
}

function groupItems(id) {
  const info = sheet.groupInfo(id), { group } = info, stack = group.stack, outer = wiresOf(group.members, true);
  return [
    stack ? `${group.label}: ${stack.copies.length} copies` : `${group.label}: ${count(group.members.length, 'part')}`,
    { label: 'Properties', work: showProperties },
    { label: stack ? 'Show every copy' : info.collapsed ? 'Open the group' : 'Close the group', keys: 'Enter', work: () => sheet.toggleGroup(id) },
    group.hand && { label: 'Rename…', work: async () => { const name = await askText({ title: 'Rename', label: 'Name of the group', value: group.label }); if (name?.trim()) sheet.renameGroup(id, name); } },
    null,
    !stack && { label: 'Duplicate', title: 'The same parts once more, on their own', work: () => duplicate(group.members) },
    !stack && { label: 'Repeat…', title: 'Many copies that stay alike', keys: 'Ctrl+D', work: () => repeatDialog() },
    group.hand && { label: 'Ungroup', title: 'The parts stay, the group goes', keys: 'Ctrl+Shift+G', work: () => sheet.ungroup(id) },
    null,
    { label: outer.length ? `Disconnect ${count(outer.length, 'wire')} to other parts` : 'Disconnect', off: !outer.length, work: () => disconnect(outer) },
    null,
    remove(stack ? `Delete all ${stack.copies.length} copies` : `Delete the ${count(group.members.length, 'part')}`),
  ];
}

function wireItems(wire) {
  const end = (e) => ({ label: `Go to ${e.node}`, work: () => { sheet.revealNode(e.node); sheet.setSelection({ nodes: [e.node], wires: [], groups: [] }); } });
  return [`${wire.source.node}.${wire.source.port} → ${wire.target.node}.${wire.target.port}`, { label: 'Properties', work: showProperties }, null, end(wire.source), end(wire.target), null, remove('Delete the wire')];
}

function manyItems() {
  const sel = sheet.selected(), ids = sheet.selectedNodeIds(), wires = wiresOf(ids, true), inside = wiresOf(ids).length - wires.length;
  const total = sel.nodes.length + sel.groups.length;
  return [
    [ids.length && count(ids.length, 'part'), sel.wires.length && count(sel.wires.length, 'wire')].filter(Boolean).join(', '),
    { label: 'Properties', work: showProperties },
    ids.length > 0 && { label: 'Make a group', keys: 'Ctrl+G', work: () => sheet.groupSelection() },
    null,
    ids.length > 0 && { label: 'Duplicate', title: `With the ${count(inside, 'wire')} between them`, work: () => duplicate(ids) },
    ids.length > 0 && { label: 'Repeat…', keys: 'Ctrl+D', work: () => repeatDialog() },
    null,
    total > 1 && !sel.groups.length && { label: 'Align left', work: () => align(ids, 'x') },
    total > 1 && !sel.groups.length && { label: 'Align top', work: () => align(ids, 'y') },
    null,
    ids.length > 0 && { label: wires.length ? `Disconnect ${count(wires.length, 'wire')} to other parts` : 'Disconnect', off: !wires.length, work: () => disconnect(wires) },
    remove('Delete all of it'),
  ];
}

const sheetItems = (e) => [
  { label: 'Add a part…', keys: 'double-click', work: () => quickAdd(e.clientX, e.clientY, sheet.toWorld(e)) },
  { label: 'Select all', keys: 'Ctrl+A', work: () => sheet.selectAll() },
  null,
  { label: 'Undo', keys: 'Ctrl+Z', work: () => stepBack() },
  { label: 'Redo', keys: 'Ctrl+Y', work: () => stepBack(true) },
  null,
  { label: 'Arrange', work: () => sheet.arrange() },
  { label: 'Fit to the window', keys: 'F', work: () => sheet.fit() },
  { label: document.body.classList.contains('wide') ? 'Show the panels' : 'Sheet over the whole window', keys: 'W', work: () => sheet.wide() },
  { label: 'Project properties', work: () => { state.selection = null; showProperties(); } },
];

/** `e`: the right click; null: the menu key, for what is selected. */
export function schematicMenu(e, svg) {
  const KEYS = { node: 'nodes', wire: 'wires', group: 'groups' };
  if (e) {
    const item = sheet.itemAt(e), sel = sheet.selected();
    // a right click on something of the selection is for all of it; elsewhere it selects first
    if (item && !sel[KEYS[item.type]].includes(item.id)) sheet.setSelection({ nodes: [], wires: [], groups: [], [KEYS[item.type]]: [item.id] });
    if (!item) return open(e.clientX, e.clientY, sheetItems(e), svg);
  }
  const s = state.selection, r = svg.getBoundingClientRect(), at = e || { clientX: r.left + r.width / 2, clientY: r.top + 60 };
  if (!s) return open(at.clientX, at.clientY, sheetItems(at), svg);
  const node = s.type === 'node' && findNode(s.id), wire = s.type === 'wire' && state.graph.wires.find((w) => w.id === s.id);
  open(at.clientX, at.clientY, node ? partItems(node) : wire ? wireItems(wire) : s.type === 'group' ? groupItems(s.id) : manyItems(), svg);
}
