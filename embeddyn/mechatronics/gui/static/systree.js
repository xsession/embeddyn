// The machine tree: machine › subsystem › part, one for the whole Lab.
//
// It is made from what a project already says: the groups of the schematic (a system placed from Add component › System
// gives its groups a path, "humanoid/power"; a group made by hand is a subsystem by its name) and the blocks of a system
// file (metadata.system.instances, "gantry.drive"). Nothing is saved for it.
//
// One subsystem can be looked at alone: state.scope is its path, '' the whole machine. Every workspace that lists parts
// or signals asks here: parts() and signals() give the set to keep, or null when everything is wanted. 'scope' tells of a
// change on the shared bus, so the windows of the Lab follow too.
import { nodeColor as colorOf, emit, findNode, on, signalValue, state } from './store.js';
import { find, places, treeOf } from './clusters.js';

const h = (tag, attrs = {}, ...children) => {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) if (k.startsWith('on')) node.addEventListener(k.slice(2), v); else if (v !== undefined && v !== null && v !== false) node.setAttribute(k, v === true ? '' : v);
  node.append(...children.flat(Infinity).filter((c) => c !== null && c !== undefined && c !== false));
  return node;
};

export { find, places, treeOf };

// -- one subsystem alone -------------------------------------------------------------------------------------------------
let memo = {};
function kept() {
  const graph = state.graph, path = state.scope || '';
  if (!graph || !path) return null;
  const key = `${path}|${graph.nodes.length}|${graph.wires.length}|${JSON.stringify(graph.view?.groups || 0)}`;
  if (memo.graph !== graph || memo.key !== key || memo.nodes !== graph.nodes) {
    const here = find(treeOf(graph), path);
    memo = { graph, key, nodes: graph.nodes, parts: here ? new Set(here.all) : null };
  }
  return memo.parts;
}
/** The parts of the chosen subsystem; null: all of them. */
export const parts = () => kept();
/** The signals its parts have at their pins; null: all of them. */
export function signals() {
  const own = kept();
  if (!own) return null;
  const out = new Set();
  for (const node of state.graph.nodes) if (own.has(node.id)) for (const p of node.ports || []) if (p.signal) out.add(p.signal);
  return out;
}
/** Nodes that belong to it; with `watching` also those that show one of its signals (a scope outside looks into it). */
export function only(nodes, watching = false) {
  const own = kept();
  if (!own) return nodes;
  const seen = watching ? signals() : null;
  return nodes.filter((n) => own.has(n.id) || (seen && n.kind === 'instrument' && n.ports.some((p) => p.signal && seen.has(p.signal))));
}
/** Where a signal is: the subsystems of the parts that have it, the one that makes it first. */
let seen = {};
export function placesOf(signal) {
  const graph = state.graph;
  if (!graph) return [];
  const key = `${graph.nodes.length}|${graph.wires.length}|${JSON.stringify(graph.view?.groups || 0)}`;
  if (seen.nodes !== graph.nodes || seen.key !== key || seen.changed) {
    const at = places(graph), makes = new Map(), takes = new Map();
    for (const n of graph.nodes) for (const p of n.ports || []) if (p.signal) { const into = p.direction === 'out' ? makes : takes; if (!into.has(p.signal)) into.set(p.signal, new Set()); into.get(p.signal).add(at.get(n.id) || ''); }
    seen = { nodes: graph.nodes, key, makes, takes };
  }
  return [...new Set([...(seen.makes.get(signal) || []), ...(seen.takes.get(signal) || [])])];
}
/** Is one of these places in the chosen subsystem? null: it concerns everything. */
export const within = (at, path = chosen()) => !path || !at || at.some((p) => p === path || p.startsWith(`${path}/`));
/** The subsystem right below `path` that a place is in; `path` itself for what is in none. */
export const below = (place, path = chosen()) => {
  if (path && place !== path && !place.startsWith(`${path}/`)) return null;
  const rest = place.slice(path ? path.length + 1 : 0).split('/')[0];
  return rest ? (path ? `${path}/${rest}` : rest) : path;
};
/** Where there is something to tell apart: a project that is one machine begins at that machine's own subsystems. */
export function level(path = chosen()) {
  let here = find(treeOf(state.graph), path);
  while (here && !here.parts.length && here.children.length === 1) here = here.children[0];
  return here ? here.path : path;
}
export function choose(path) {
  if ((state.scope || '') === path) return;
  state.scope = path;
  emit('scope');
}
export const chosen = () => (kept() ? state.scope : '');

// -- how it is -------------------------------------------------------------------------------------------------------------
const TELLS = /(^|_)(alarm|fault|trip|error_flag|too_hot|hot)$/;
/** Alarm pins that are on now: [node id]. */
function alarms() {
  const out = [];
  for (const n of state.graph?.nodes || []) if ((n.ports || []).some((p) => p.direction === 'out' && p.signal && TELLS.test(p.name) && Number(signalValue(p.signal)) > 0.5)) out.push(n.id);
  return out;
}
const marks = (ids) => { let error = 0, warning = 0; for (const id of ids) { const m = state.drc?.nodes?.[id]; if (m) if (m.severity === 'error') error++; else warning++; } return { error, warning }; };

// -- drawn ------------------------------------------------------------------------------------------------------------------
const openRows = new Set();
/** The tree as a list; `actions` {show(id), edit(id)}. `words` keeps only what has them in its name. */
export function treeView(actions, words = '') {
  const tree = treeOf(state.graph), ringing = new Set(alarms()), sought = words.trim().toLowerCase();
  const has = (id) => !sought || `${id} ${findNode(id)?.label || ''} ${findNode(id)?.part || ''}`.toLowerCase().includes(sought);
  const badge = (ids) => { const m = marks(ids), loud = ids.filter((id) => ringing.has(id)).length; return [
    loud ? h('i', { class: 'st-alarm', title: `Alarm: ${ids.filter((id) => ringing.has(id)).join(', ')}` }, '●') : null,
    m.error ? h('i', { class: 'st-err', title: `${m.error} with design rule errors` }, m.error) : m.warning ? h('i', { class: 'st-warn', title: `${m.warning} with warnings` }, m.warning) : null]; };
  // "humanoid_power_battery" in humanoid › power is the battery
  const short = (id, path) => { const start = `${path.replaceAll('/', '_')}_`; return id.startsWith(start) && id.length > start.length ? id.slice(start.length) : id; };
  const part = (id, depth, path) => { const n = findNode(id), name = n.label && n.label !== id ? n.label : short(id, path); return h('div', { class: `st-part${state.selection?.id === id ? ' on' : ''}`, style: `--d:${depth}` }, h('i', { class: 'st-dot', style: `background:${colorOf(n)}` }),
    h('button', { class: 'st-name', title: `${id}: show it on the schematic`, onclick: () => actions.show(id) }, name), badge([id]),
    actions.edit ? h('button', { class: 'st-edit', title: 'Open it in its editor', 'aria-label': `Edit ${id}`, onclick: () => actions.edit(id) }, '✎') : null); };
  const row = (t, depth) => {
    const hits = sought ? t.all.filter(has) : t.all;
    if (sought && !hits.length && !t.name.toLowerCase().includes(sought)) return null;
    const open = Boolean(sought) || depth === 0 || openRows.has(t.path) !== (depth === 1 && tree.children.length === 1) || (state.scope || '').startsWith(`${t.path}/`), body = t.children.length || t.parts.length;
    return [h('div', { class: `st-sub${(state.scope || '') === t.path ? ' on' : ''}`, style: `--d:${depth}` },
      h('button', { class: 'st-fold', 'aria-label': open ? 'Fold' : 'Unfold', 'aria-expanded': String(open), disabled: !body || depth === 0, onclick: () => { if (openRows.has(t.path)) openRows.delete(t.path); else openRows.add(t.path); actions.again?.(); } }, depth === 0 ? '' : open ? '▾' : '▸'),
      h('button', { class: 'st-name', title: t.path ? 'Look at this subsystem alone' : 'Everything', onclick: () => choose(t.path) }, t.path ? t.name : 'Whole machine', t.block && t.path ? h('span', { class: 'sys-block' }, ` ${t.block}`) : null), badge(t.all), h('small', {}, t.all.length)),
    open ? [t.children.map((c) => row(c, depth + 1)), t.parts.filter((id) => !sought || has(id) || t.name.toLowerCase().includes(sought)).map((id) => part(id, depth + 1, t.path))] : null];
  };
  return h('div', { class: 'st-tree', role: 'tree' }, row(tree, 0) || h('div', { class: 'small' }, 'Nothing by that name.'));
}

// The button in the status bar: on the page of every workspace.
const button = document.getElementById('sb-scope'), panel = document.getElementById('scope-panel');
let words = '', timer = 0;
async function show(id) {
  const [{ showWorkspace }, { showNode }] = await Promise.all([import('./studio.js'), import('./schematic.js')]);
  const own = kept();
  if (own && !own.has(id)) choose('');
  showWorkspace('design');
  if (!['view-schematic', 'view-split'].some((c) => document.getElementById('views').classList.contains(c))) document.querySelector('#view-tabs [data-view="schematic"]').click();
  state.selection = { type: 'node', id };
  showNode(id);
  emit('selection'); emit('graph-changed-soft');
}
async function edit(id) {
  close();
  const [{ showWorkspace }, { openInBuilder }] = await Promise.all([import('./studio.js'), import('./inspector.js')]);
  showWorkspace('design');
  openInBuilder(findNode(id));
}
export const actions = { show, edit };
function close() { if (panel) panel.hidden = true; button?.setAttribute('aria-expanded', 'false'); clearInterval(timer); }
function paint() {
  if (!panel || panel.hidden) return;
  const list = panel.querySelector('.st-list'), top = list.scrollTop;
  list.replaceChildren(treeView({ ...actions, again: paint }, words));
  list.scrollTop = top;
}
function label() {
  if (!button) return;
  const tree = treeOf(state.graph), path = chosen();
  button.hidden = !state.graph?.nodes.length;
  const ringing = alarms(), own = kept(), loud = own ? ringing.filter((id) => own.has(id)) : ringing;
  const text = path ? path.split('/').join(' › ') : tree.children.length ? 'Whole machine' : 'All parts';
  const next = `${text}|${path}|${loud.length}`;
  if (button.dataset.said === next) return;
  button.dataset.said = next;
  button.replaceChildren(h('span', {}, '⌂ ', text, ' ▴'), loud.length ? h('i', { class: 'st-alarm', title: `Alarm: ${loud.join(', ')}` }, ` ● ${loud.length}`) : '');
  button.classList.toggle('on', Boolean(path));
}
button?.addEventListener('click', () => {
  if (!panel.hidden) return close();
  words = '';
  panel.replaceChildren(h('div', { class: 'st-head' }, h('input', { type: 'search', placeholder: 'Find a part or subsystem…', 'aria-label': 'Find a part or subsystem', oninput: (e) => { words = e.target.value; paint(); } }),
    h('button', { onclick: close, 'aria-label': 'Close' }, '✕')), h('div', { class: 'st-list' }),
  h('div', { class: 'small st-foot' }, treeOf(state.graph).children.length ? 'A click on a subsystem shows it alone: schematic, 3-D view, instruments, design rule check, LED chains, signals, metrics and runs.' : 'Select parts and press Group: a group is a subsystem. Add component › System makes a whole tree.'));
  panel.hidden = false; button.setAttribute('aria-expanded', 'true');
  paint(); panel.querySelector('input').focus();
  clearInterval(timer); timer = setInterval(() => { if (!panel.contains(document.activeElement) || document.activeElement.tagName === 'INPUT') paint(); }, 1000);
});
document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && panel && !panel.hidden) { e.stopPropagation(); close(); button.focus(); } }, true);
document.addEventListener('pointerdown', (e) => { if (panel && !panel.hidden && !panel.contains(e.target) && !button.contains(e.target)) close(); });
on('graph-loaded', () => { state.scope = ''; memo = {}; emit('scope'); });
on('graph-changed', () => { seen.changed = true; });
for (const name of ['scope', 'graph-changed', 'drc-marks']) on(name, () => { label(); paint(); });
setInterval(label, 1000);
