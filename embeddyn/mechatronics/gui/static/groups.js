// Schematic groups as building blocks: named connection points, wiring one group to another, and one group used many
// times (gui/groups.py): an edit of one copy is in all of them.
import { askSure } from './browse.js';
import { connectMany } from './ops.js';
import { HAND, handGroups } from './clusters.js';
import { groupSelection, selectedNodeIds } from './schematic.js';
import { api, amend, emit, findNode, markDirty, on, showModal, state, toast } from './store.js';

function h(tag, attrs = {}, ...children) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v === undefined || v === null || v === false) continue;
    if (k.startsWith('on')) e.addEventListener(k.slice(2), v);
    else if (k === 'class') e.className = v;
    else if (k in e && k !== 'list') e[k] = v;
    else e.setAttribute(k, v);
  }
  e.append(...children.flat().filter((c) => c !== null && c !== undefined && c !== false));
  return e;
}

const handOf = (id) => state.graph && handGroups(state.graph).find((g) => HAND + g.id === id);
/** The copies of a group in the order of their numbers; the group alone when it has none. */
export function family(group) {
  if (!group?.reuse) return [group];
  return handGroups(state.graph).filter((g) => g.reuse?.of === group.reuse.of).sort((a, b) => a.reuse.n - b.reuse.n);
}

/** Every pin of a group that can be connected: its named points first, then the other pins of its parts. */
export function pinsOf(group) {
  const named = (group.ports || []).map((p) => ({ ...p, given: p.name, info: findNode(p.node)?.ports.find((q) => q.name === p.port) })).filter((p) => p.info);
  const taken = new Set(named.map((p) => `${p.node}\u0000${p.port}`));
  const rest = group.members.map(findNode).filter((n) => n && n.kind !== 'bus').flatMap((n) => n.ports.filter((q) => !taken.has(`${n.id}\u0000${q.name}`))
    .map((q) => ({ node: n.id, port: q.name, name: `${n.label || n.id} · ${q.display || q.name.replace(`${n.id}.`, '')}`, info: q })));
  return [...named, ...rest].map((p) => ({ ...p, direction: p.info.direction, event: p.info.kind === 'event', unit: p.info.unit || '' }));
}

// the pin of another copy that is this one: the same part of the group, the same pin of it
function samePin(from, to, end) {
  if (from === to) return end;
  const role = Object.entries(from.reuse?.map || {}).find(([, node]) => node === end.node)?.[0];
  const node = findNode(to.reuse?.map?.[role]), at = findNode(end.node)?.ports.findIndex((p) => p.name === end.port);
  const port = node?.ports[at];
  return port ? { node: node.id, port: port.name } : null;
}

const PATTERNS = {
  one: 'this group to that one',
  pairs: 'each copy to the copy with its number (1→1, 2→2 …)',
  all: 'this group to every copy',
  chain: 'one after the other (1→2→3 …)',
};

/** Connect groups: pairs [{out, in}] of pins of `from` and `to`, repeated over the copies by `pattern`. */
export async function connectGroups(from, to, pairs, pattern = 'one') {
  const a = family(from), b = family(to), steps = [];
  if (pattern === 'one') steps.push([from, to]);
  else if (pattern === 'all') for (const g of b) { if (g !== from) steps.push([from, g]); }
  else if (pattern === 'chain') for (let k = 0; k + 1 < a.length; k++) steps.push([a[k], a[k + 1]]);
  else for (const g of a) { const twin = b.find((x) => (x.reuse?.n ?? 1) === (g.reuse?.n ?? 1)); if (twin && twin !== g) steps.push([g, twin]); }
  const wires = [];
  for (const [x, y] of steps) {
    for (const pair of pairs) {
      // a pair may run back: an output of `to` into an input of `from`
      const back = pair.back, src = samePin(back ? to : from, back ? y : x, pair.out), dst = samePin(back ? from : to, back ? x : y, pair.in);
      if (src && dst) wires.push([src, dst]);
    }
  }
  const made = await connectMany(wires);
  toast(made ? `${made} connection${made === 1 ? '' : 's'} between ${steps.length} pair${steps.length === 1 ? '' : 's'} of groups` : 'Nothing was connected', !made);
  return made;
}

/** A wire drawn to or from a box of many copies: into all of them; from one box into itself a chain; between two boxes
 *  each copy to the one with its number (one source feeds all). `of...`: the stack an end is in, if it is in one. */
export async function connectStacked(a, b, ofA, ofB) {
  const direction = (end) => findNode(end.node)?.ports.find((p) => p.name === end.port)?.direction;
  if (direction(a) === 'in') [a, b, ofA, ofB] = [b, a, ofB, ofA];
  if (direction(a) === direction(b)) { toast('An output goes to an input', true); return; }
  const copies = (of) => handGroups(state.graph).filter((g) => g.reuse?.of === of).sort((p, q) => p.reuse.n - q.reuse.n), from = copies(ofA), to = copies(ofB), pairs = [];
  if (ofA && ofA === ofB) for (let k = 0; k + 1 < from.length; k++) pairs.push([samePin(from[0], from[k], a), samePin(to[0], to[k + 1], b)]);
  else if (ofA && ofB) to.forEach((g, k) => { if (from[k]) pairs.push([samePin(from[0], from[k], a), samePin(to[0], g, b)]); });
  else if (ofB) for (const g of to) pairs.push([a, samePin(to[0], g, b)]);
  else pairs.push([samePin(from[0], from[from.length - 1], a), b]);             // the end of the row goes on
  const made = await connectMany(pairs.filter(([p, q]) => p && q));
  toast(ofA && ofA === ofB ? `Chained: ${made} connections, 1 → 2 → 3 …` : ofB ? `Connected in ${made} copies` : `Connected from copy ${from.length}`);
}

const plain = (text) => String(text).toLowerCase().split('·').pop().replace(/[^a-z0-9]+/g, '');

// the table of the "connect to" part: every free or named input of one group, and which output of the other feeds it
function connectForm(group) {
  const others = handGroups(state.graph), box = h('div', { class: 'grp-connect' });
  const target = h('select', { 'data-grp': 'target', title: 'The group to connect to', onchange: () => draw() }, h('option', { value: '' }, 'choose a group…'),
    others.map((g) => h('option', { value: g.id }, g === group ? `${g.label} (its own copies)` : g.label)));
  const draw = () => {
    const to = others.find((g) => g.id === target.value);
    if (!to) return box.replaceChildren();
    const same = to === group || (to.reuse && to.reuse.of === group.reuse?.of), mine = pinsOf(group), theirs = pinsOf(to), rows = [];
    const add = (into, outs, back) => {
      for (const pin of into.filter((p) => p.direction === 'in')) {
        const fit = outs.filter((o) => o.direction === 'out' && o.event === pin.event);
        if (!fit.length) continue;
        const guess = pin.info.signal && !pin.event ? null : fit.find((o) => plain(o.name) === plain(pin.name)) || (pin.unit && fit.filter((o) => o.unit === pin.unit).length === 1 ? fit.find((o) => o.unit === pin.unit) : null);
        const pick = h('select', { 'data-pin': pin.name }, h('option', { value: '' }, '—'), fit.map((o, k) => h('option', { value: k, selected: o === guess }, `${o.name}${o.unit ? ` [${o.unit}]` : ''}`)));
        rows.push({ named: !!pin.given, el: h('tr', { class: pin.given ? '' : 'rest' }, h('td', {}, pick), h('td', {}, back ? '⇠' : '→'), h('td', { title: pin.info.signal ? `now fed by ${pin.info.signal}` : 'free' }, `${pin.name}${pin.unit ? ` [${pin.unit}]` : ''}`)),
          get: () => (pick.value === '' ? null : { out: { node: fit[pick.value].node, port: fit[pick.value].port }, in: { node: pin.node, port: pin.port }, back }) });
      }
    };
    add(theirs, mine, false);
    if (!same) add(mine, theirs, true);
    const several = family(group).length > 1 || family(to).length > 1;
    const patterns = Object.entries(PATTERNS).filter(([id]) => (same ? id === 'chain' || (id === 'one' && to !== group) : id === 'one' || (id === 'pairs' && several) || (id === 'all' && family(to).length > 1)));
    const pattern = h('select', { 'data-grp': 'pattern' }, patterns.map(([id, title]) => h('option', { value: id }, title)));
    const outputs = h('tr', {}, h('th', {}, `out of ${group.label}`), h('th', {}, ''), h('th', {}, `into ${to.label}`));
    box.replaceChildren(rows.length ? h('table', { class: 'kv' }, outputs, rows.map((r) => r.el)) : h('div', { class: 'note' }, 'No output of one fits an input of the other.'),
      patterns.length ? h('div', { class: 'field' }, h('span', {}, 'which'), pattern) : h('div', { class: 'note' }, 'Make copies first to chain them.'),
      h('div', { class: 'btn-row' }, h('button', { class: 'primary', 'data-grp': 'connect', disabled: !rows.length || !patterns.length, onclick: async () => {
        const pairs = rows.map((r) => r.get()).filter(Boolean);
        if (!pairs.length) return toast('Choose what feeds an input first', true);
        try { await connectGroups(group, to, pairs, pattern.value); } catch (error) { toast(error.message, true); }
      } }, 'Connect')));
  };
  return [target, box];
}

async function replaceGraph(result) {
  if (!result.graph) return;
  const selection = state.selection;
  state.graph = result.graph;
  if (selection?.type === 'node' && !findNode(selection.id)) state.selection = null;
  markDirty();
  emit('selection');
}

export async function makeCopies(groupId, count, outside) {
  const result = await api('group/copies', { graph: state.graph, group: groupId, count, outside });
  await replaceGraph(result);
  emit('groups-made');
  toast(result.made.length ? `${result.made.length} more: ${count} copies in all. A change in one is made in every one.` : `There already are ${count}`);
}

/** From a selection to many connected copies in one step. */
export function repeatDialog(count = 10) {
  const sel = state.selection, whole = sel?.type === 'group' && sel.id.startsWith(HAND) ? handOf(sel.id) : null, ids = selectedNodeIds();
  if (sel?.type === 'group' && sel.id.startsWith('stack:')) return toast('These are copies already: set how many in the panel on the right');
  if (!ids.length) return toast('Select the parts to repeat first', true);
  if (whole?.reuse) return toast('This is a copy already: set how many in the panel on the right');
  const trial = whole || { label: '', members: ids, ports: [] }, pins = pinsOf(trial), inside = new Set(trial.members);
  const name = h('input', { value: whole?.label || (ids.length === 1 ? findNode(ids[0]).label || ids[0] : 'Unit'), 'data-rep': 'name' }), many = h('input', { type: 'number', min: 2, max: 200, value: count, 'data-rep': 'count' });
  // what can go on from one copy to the next: an output into an input of the same unit that comes from outside
  const drives = (pin) => pin.info.signal && ![...inside].some((id) => findNode(id)?.ports.some((p) => p.direction === 'out' && p.signal === pin.info.signal));
  const chains = pins.filter((p) => p.direction === 'in' && (drives(p) || !p.info.signal)).flatMap((into) => pins.filter((o) => o.direction === 'out' && o.event === into.event && o.unit === into.unit)
    .map((out) => ({ into, out, score: (plain(out.port.split('.').pop()) === plain(into.port.split('.').pop()) ? 2 : 0) + (drives(into) ? 1 : 0) + (out.given && into.given ? 2 : 0) }))).sort((p, q) => q.score - p.score);
  const link = h('select', { 'data-rep': 'link' }, h('option', { value: 'same' }, 'All fed by the same signals'), h('option', { value: 'open' }, 'Inputs left open'),
    chains.length ? h('optgroup', { label: 'In a row: each feeds the next' }, chains.slice(0, 40).map((c, k) => h('option', { value: k }, `${c.out.name} → next ${c.into.name}`))) : null);
  const go = async () => {
    const total = Math.round(Number(many.value));
    if (!(total >= 2 && total <= 200)) return toast('From 2 to 200 copies', true);
    document.getElementById('modal').classList.add('hidden');
    const choice = chains[link.value], shown = [];
    try {
      const id = whole ? sel.id : groupSelection(name.value), group = handOf(id);
      group.label = name.value.trim() || group.label;
      // the pins that go in or out get names, so that the box can be read
      const used = new Set((group.ports || []).map((p) => p.name)), has = (pin) => (group.ports || []).some((p) => p.node === pin.node && p.port === pin.port);
      const wired = (pin) => state.graph.wires.some((w) => [[w.source, w.target], [w.target, w.source]].some(([p, q]) => p.node === pin.node && p.port === pin.port && !group.members.includes(q.node)));
      for (const pin of pinsOf(group)) {
        if (has(pin) || !(wired(pin) || (choice && [choice.into, choice.out].some((c) => c.node === pin.node && c.port === pin.port)))) continue;
        const base = pin.port.split('.').pop().replace(/^event:/, '');
        let text = used.has(base) ? `${base}_${pin.direction}` : base, k = 2;
        while (used.has(text)) text = `${base}${k++}`;
        used.add(text); shown.push({ name: text, node: pin.node, port: pin.port });
      }
      if (shown.length) group.ports = [...(group.ports || []), ...shown];
      const result = await api('group/copies', { graph: state.graph, group: id, count: total, outside: link.value === 'open' ? 'open' : 'same' });
      state.graph = result.graph;
      if (choice) { const first = handOf(id); batchConnect(first, choice); }
      state.selection = null;
      amend(() => markDirty());
      const { arrange, setSelection } = await import('./schematic.js');
      amend(() => arrange());
      setSelection({ nodes: [], wires: [], groups: [total >= 3 ? `stack:${handOf(id).reuse.of}` : id] });
      toast(`${total} copies of ${group.label}${choice ? ', each feeding the next' : ''}`);
    } catch (error) { toast(error.message, true); }
  };
  const form = h('div', { class: 'grp-repeat', onkeydown: (e) => { if (e.key === 'Enter') { e.preventDefault(); go(); } } },
    h('div', { class: 'field' }, h('span', {}, 'How many'), many), h('div', { class: 'field' }, h('span', {}, 'Name'), name), h('div', { class: 'field' }, h('span', {}, 'Connected'), link),
    h('div', { class: 'note' }, `${ids.length} part${ids.length === 1 ? '' : 's'} per copy. All copies are drawn as one box and stay alike: edit one, and every one changes.`),
    h('div', { class: 'btn-row' }, h('button', { class: 'primary', 'data-rep': 'go', onclick: go }, 'Make them')));
  showModal('Repeat', form);
  many.focus(); many.select();
}
const batchConnect = (first, { into, out }) => {
  const all = family(first), pairs = [];
  for (let k = 0; k + 1 < all.length; k++) pairs.push([samePin(first, all[k], out), samePin(first, all[k + 1], into)]);
  return connectMany(pairs.filter(([p, q]) => p && q));
};

/** The part of the inspector for a group made by hand. */
export function groupTools(id) {
  const group = handOf(id);
  if (!group) return [];
  const copies = family(group), pins = pinsOf(group), points = group.ports || [];
  const act = (work) => async () => { try { await work(); } catch (error) { toast(error.message, true); } };
  const count = h('input', { type: 'number', min: 1, max: 200, value: Math.max(2, copies.length), 'data-grp': 'count' });
  const feed = h('select', { 'data-grp': 'outside', title: 'What the inputs of the new copies are connected to' }, h('option', { value: 'same' }, 'inputs fed like this one'), h('option', { value: 'open' }, 'inputs left open'));
  const setPoints = (list) => { if (list.length) group.ports = list; else delete group.ports; markDirty(); };
  const free = pins.filter((p) => !p.given);
  const name = (pin) => { const base = pin.port.split('.').pop().replace(/^event:/, ''), used = new Set(points.map((p) => p.name)); let text = base, k = 2; while (used.has(text)) text = `${base}${k++}`; return text; };
  const add = h('select', { 'data-grp': 'point', onchange: () => { const pin = free[add.value]; if (pin) setPoints([...points, { name: name(pin), node: pin.node, port: pin.port }]); } },
    h('option', { value: '' }, '＋ Add a connection point…'), ['in', 'out'].map((dir) => h('optgroup', { label: dir === 'in' ? 'Inputs' : 'Outputs' }, free.map((p, k) => (p.direction === dir ? h('option', { value: k }, p.name) : null)))));
  return [
    h('h4', {}, `Connection points (${points.length})`),
    h('div', { class: 'note' }, 'Pins of the closed group, wired or not. Drag from one to connect it.'),
    points.length ? h('table', { class: 'kv' }, points.map((p) => h('tr', {}, h('td', {}, findNode(p.node)?.ports.find((q) => q.name === p.port)?.direction || '?'),
      h('td', {}, h('input', { value: p.name, title: `${p.node}.${p.port}`, onchange: (e) => {
        const text = e.target.value.trim();
        if (!text || points.some((q) => q !== p && q.name === text)) { toast(text ? `There already is a point ${text}` : 'A point needs a name', true); e.target.value = p.name; return; }
        p.name = text; markDirty();
      } })), h('td', {}, h('button', { title: 'Take the point off (the pin stays)', onclick: () => setPoints(points.filter((q) => q !== p)) }, '✕'))))) : null,
    add,
    h('h4', {}, 'Connect to another group'),
    ...connectForm(group),
    h('h4', {}, group.reuse ? `Copy ${copies.indexOf(group) + 1} of ${copies.length}` : 'Use it many times'),
    h('div', { class: 'note' }, group.reuse ? (group.reuse.only ? 'Edits here stay in this copy.' : 'An edit of this copy is made in all of them; what each is connected to is its own.')
      : 'Copies stay alike: edit one, and all of them change.'),
    h('div', { class: 'field' }, h('span', {}, 'how many in all'), count),
    h('div', { class: 'field' }, h('span', {}, 'connections'), feed),
    h('div', { class: 'btn-row' }, h('button', { class: 'primary', 'data-grp': 'copies', onclick: act(() => makeCopies(id, Number(count.value), feed.value)) }, group.reuse ? 'Add copies' : 'Make copies'),
      group.reuse ? h('button', { title: 'It stays as it is and no longer follows the others', onclick: () => { delete group.reuse; markDirty(); } }, 'Make independent') : null),
    group.reuse ? h('label', { class: 'small' }, h('input', { type: 'checkbox', 'data-grp': 'only', checked: !!group.reuse.only, onchange: act(async () => {
      if (!group.reuse.only) { group.reuse.only = true; markDirty(); return; }
      if (!await askSure('Give up the edits of this copy and make it like the others again?')) { markDirty(); return; }
      await replaceGraph(await api('group/follow', { graph: state.graph, group: id }));
    }) }), ' keep edits of this copy to itself') : null,
  ];
}

// -- an edit of one copy goes to the others --------------------------------------------------------------------------------
let edits = 0, timer = null, working = '';
on('selection', () => {                                    // the copy that is worked on
  const sel = state.selection;
  if (!state.graph || !sel) return;
  const groups = handGroups(state.graph);
  const found = sel.type === 'group' ? groups.find((g) => HAND + g.id === sel.id) : sel.type === 'node' ? groups.find((g) => g.members.includes(sel.id)) : null;
  if (found) working = found.id;
});

async function sync() {
  const at = edits, graph = state.graph;
  if (!graph?.view?.blocks) return;
  try {
    const result = await api('group/sync', { graph, prefer: working });
    if (at !== edits || graph !== state.graph) return;       // edited meanwhile: that edit asks again
    if (result.graph) { amend(() => replaceGraph(result)); if (result.said) toast(result.said); }
  } catch (error) { toast(`The copies were not updated: ${error.message}`, true); }
}

on('graph-changed', () => {
  edits++;
  clearTimeout(timer);
  if (state.graph?.view?.blocks) timer = setTimeout(sync, 400);
});
