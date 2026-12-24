// Groups of parts on the schematic: what belongs together, collapsed to one box or drawn in a frame.
//
// A group comes from (graph.view.cluster):
//   block — the element of a system file each part was built from (metadata.system.instances, system.py)
//   bus   — the bus a part talks on (its bus node and every board wired to it)
//   name  — the shared start of the part names (table_height_master, table_height_drive → table_height)
//   auto  — block for a system file, else (more than BIG parts) name, else bus;  off — no groups.
// Bus nodes, terminals and gadgets join the group all their wired neighbours are in.
// Groups made by hand (select parts, Group) are kept in graph.view.groups [{id, label, members}]: they take their parts
// out of any automatic group and are drawn in every mode, "off" included. Their ids on the sheet are "hand:<id>".
// The view state lives in graph.view (saved as metadata.gui.view): cluster, collapsed {group: bool}, wires, groups.

import { placeBoxes } from './autoroute.js';

export const MODES = ['auto', 'block', 'bus', 'name', 'off'];
export const BIG = 40;               // parts from which groups start collapsed and the drawing is arranged by group

export function clusterMode(graph) {
  return MODES.includes(graph?.view?.cluster) ? graph.view.cluster : 'auto';
}

function byBlock(graph) {
  const where = graph.extra?.metadata?.system?.instances || {};
  const found = new Map();
  for (const node of graph.nodes) {
    const path = where[node.id];
    if (path) found.set(node.id, path.split('.')[0]);
  }
  return found;
}

function byBus(graph) {
  const found = new Map();
  const ids = new Set(graph.nodes.map((n) => n.id));
  for (const bus of graph.nodes.filter((n) => n.kind === 'bus')) {
    const key = String(bus.topic || bus.label || bus.id).replace(/\.(tx|rx)$/, '');   // a bus and its send side are one
    for (const wire of graph.wires) {
      if (wire.kind !== 'bus') continue;
      const other = wire.source.node === bus.id ? wire.target.node : wire.target.node === bus.id ? wire.source.node : null;
      if (other && ids.has(other) && !found.has(other) && findKind(graph, other) !== 'bus') found.set(other, key);
    }
  }
  return found;
}

const findKind = (graph, id) => graph.nodes.find((n) => n.id === id)?.kind;

function byName(graph) {
  // the longest start (in _-separated words) that at least one other part shares
  const instances = graph.nodes.filter((n) => n.kind === 'instance');
  const count = new Map();
  const starts = (id) => { const w = id.split('_'); return w.slice(1).map((_, k) => w.slice(0, k + 1).join('_')); };
  for (const node of instances) for (const s of starts(node.id)) count.set(s, (count.get(s) || 0) + 1);
  const found = new Map();
  for (const node of instances) {
    const best = starts(node.id).filter((s) => count.get(s) >= 2).pop();
    if (best) found.set(node.id, best);
  }
  return found;
}

// Nodes without a group of their own (buses, terminals, instruments) join the one all their neighbours are in.
function attachRest(graph, found) {
  for (let pass = 0; pass < 2; pass++) {
    for (const node of graph.nodes) {
      if (found.has(node.id)) continue;
      const groups = new Set();
      for (const wire of graph.wires) {
        const other = wire.source.node === node.id ? wire.target.node : wire.target.node === node.id ? wire.source.node : null;
        if (other) groups.add(found.get(other) ?? null);
      }
      if (groups.size === 1 && !groups.has(null)) found.set(node.id, [...groups][0]);
    }
  }
  return found;
}

// {mode, groups: [{id, label, members: [node ids]}], of: Map(node id -> group id)}
export function computeGroups(graph) {
  let mode = clusterMode(graph);
  let found = new Map();
  const system = Object.keys(graph.extra?.metadata?.system?.instances || {}).length > 0;
  if (mode === 'auto' && !system && graph.nodes.length <= BIG) mode = 'off';     // a small drawing stays as it is
  if (mode === 'auto') {
    for (const candidate of ['block', 'name', 'bus']) {
      const trial = candidate === 'block' ? byBlock(graph) : candidate === 'name' ? byName(graph) : byBus(graph);
      if (trial.size >= Math.min(4, graph.nodes.length)) { found = trial; break; }
    }
  } else if (mode !== 'off') {
    found = mode === 'block' ? byBlock(graph) : mode === 'bus' ? byBus(graph) : byName(graph);
  }
  if (mode !== 'off') attachRest(graph, found);
  const hand = handGroups(graph);
  const ids = new Set(graph.nodes.map((n) => n.id));
  for (const group of hand) for (const id of group.members) if (ids.has(id)) found.set(id, HAND + group.id);
  const groups = new Map();
  for (const node of graph.nodes) {               // in drawing order, so groups come in file order
    const key = found.get(node.id);
    if (key === undefined) continue;
    if (!groups.has(key)) {
      const made = key.startsWith(HAND) ? hand.find((g) => HAND + g.id === key) : null;
      groups.set(key, made ? { id: key, label: made.label || made.id, members: [], hand: true, points: made.ports || [], reuse: made.reuse } : { id: key, label: key, members: [] });
    }
    groups.get(key).members.push(node.id);
  }
  const list = [...groups.values()].filter((g) => g.members.length >= (g.hand ? 1 : 2));
  stackCopies(graph, list, hand);
  const of = new Map();
  for (const group of list) for (const id of group.members) of.set(id, group.id);
  const elements = graph.system?.tree?.children || [];
  for (const group of list) {                     // a system block names its block type
    const element = elements.find((e) => e.name === group.id);
    if (element?.block) group.block = element.block;
  }
  return { mode, groups: list, of };
}

// Many copies of one group are drawn as one box, "× 123", until somebody wants to see each (graph.view.stacks).
export const STACK = 'stack:', STACK_FROM = 3;
export const stacked = (graph, of) => graph.view?.stacks?.[of] !== false;
function stackCopies(graph, list, hand) {
  const families = new Map();
  for (const g of hand) if (g.reuse?.of && !g.reuse.only) { if (!families.has(g.reuse.of)) families.set(g.reuse.of, []); families.get(g.reuse.of).push(g); }
  for (const [of, copies] of families) {
    if (copies.length < STACK_FROM || !stacked(graph, of)) continue;
    copies.sort((a, b) => a.reuse.n - b.reuse.n);
    const ids = new Set(copies.map((g) => HAND + g.id)), at = list.findIndex((g) => ids.has(g.id)), nodes = new Map(graph.nodes.map((n) => [n.id, n]));
    if (at < 0) continue;
    const role = new Map(), pin = new Map();
    for (const g of copies) for (const [r, node] of Object.entries(g.reuse.map || {})) {
      role.set(node, { role: r, copy: g });
      nodes.get(node)?.ports.forEach((p, k) => pin.set(`${node}\u0000${p.name}`, `${r}#${k}`));
    }
    const first = copies[0], label = first.label.replace(/[\s_-]*\d+$/, '') || first.label;
    list[at] = { id: STACK + of, label: `${label} × ${copies.length}`, members: copies.flatMap((g) => g.members.filter((id) => nodes.has(id))), points: first.ports || [], stack: { of, copies, role, pin } };
    for (let k = list.length - 1; k > at; k--) if (ids.has(list[k].id)) list.splice(k, 1);
  }
}

export function isCollapsed(graph, group) {
  if (group.stack) return true;
  const saved = graph.view?.collapsed?.[group.id];
  return saved === undefined ? !group.hand && graph.nodes.length > BIG : !!saved;
}

export const HAND = 'hand:';
export function handGroups(graph) {
  return (graph.view?.groups || []).filter((g) => g && g.id && Array.isArray(g.members));
}

export function setCollapsed(graph, groupId, collapsed) {
  graph.view = graph.view || {};
  graph.view.collapsed = { ...(graph.view.collapsed || {}), [groupId]: collapsed };
}

// -- layout ------------------------------------------------------------------------------------------------------
// Parts of one group in columns from sources to sinks (by their signal wires); buses in a column of their own.
export function arrangeMembers(graph, ids, size, x0, y0) {
  const members = ids.map((id) => graph.nodes.find((n) => n.id === id)).filter(Boolean);
  const nodes = new Map(members.map((n) => [n.id, n])), widest = Math.max(0, ...members.map((n) => size(n).width));
  const edges = graph.wires.filter((w) => nodes.has(w.source.node) && nodes.has(w.target.node)).map((w) => [w.source.node, w.target.node]);
  const places = placeBoxes(members.map((n) => n.id), edges, (id) => { const s = size(nodes.get(id)); return { width: Math.max(s.width, Math.min(widest, 200)), height: s.height }; }, { x0, y0 });
  for (const n of members) [n.x, n.y] = places[n.id];
}

export function bbox(graph, ids, size) {
  let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
  for (const id of ids) {
    const n = graph.nodes.find((m) => m.id === id);
    if (!n) continue;
    const s = size(n);
    x0 = Math.min(x0, n.x); y0 = Math.min(y0, n.y); x1 = Math.max(x1, n.x + s.width); y1 = Math.max(y1, n.y + s.height);
  }
  return { x0, y0, x1, y1 };
}

export const FRAME_PAD = 34, FRAME_HEAD = 26;

// Groups (and the parts in no group) placed by what feeds what. With `inner`, the parts of each group are first laid
// out afresh; without it everything keeps its order on the sheet and only moves apart (a group was opened or closed).
export function flow(graph, clusters, size, boxSize, inner = false) {
  const items = new Map(), itemOf = new Map();
  for (const group of clusters.groups) {
    if (inner) arrangeMembers(graph, group.members, size, 0, 0);
    const b = bbox(graph, group.members, size);
    const collapsed = isCollapsed(graph, group);
    const box = collapsed ? boxSize(group) : { width: b.x1 - b.x0 + 2 * FRAME_PAD, height: b.y1 - b.y0 + 2 * FRAME_PAD + FRAME_HEAD };
    group.members.forEach((id) => itemOf.set(id, group.id));
    items.set(group.id, { ids: group.members, b, width: box.width + (collapsed ? 120 : 60), height: box.height + 50,
                          dx: collapsed ? 0 : FRAME_PAD, dy: collapsed ? 0 : FRAME_PAD + FRAME_HEAD });
  }
  for (const n of graph.nodes) {
    if (itemOf.has(n.id)) continue;
    const s = size(n), key = `part:${n.id}`;
    itemOf.set(n.id, key);
    items.set(key, { ids: [n.id], b: { x0: n.x, y0: n.y }, width: s.width + 120, height: s.height + 40, dx: 0, dy: 0 });
  }
  if (!items.size) return;
  const move = (item, x, y) => {
    const shiftX = x + item.dx - item.b.x0, shiftY = y + item.dy - item.b.y0;
    for (const id of item.ids) {
      const n = graph.nodes.find((m) => m.id === id);
      n.x = Math.round((n.x + shiftX) / 10) * 10; n.y = Math.round((n.y + shiftY) / 10) * 10;
    }
  };
  if (inner) {
    const edges = graph.wires.map((w) => [itemOf.get(w.source.node), itemOf.get(w.target.node)]);
    const places = placeBoxes([...items.keys()], edges, (key) => items.get(key), { gapX: 40, gapY: 10 });
    for (const [key, item] of items) move(item, ...places[key]);
    return;
  }
  const list = [...items.values()].sort((a, b) => (a.b.x0 - b.b.x0) || (a.b.y0 - b.b.y0));
  const placed = [];
  for (const item of list) {                               // push right and down only what would lie on something
    let x = item.b.x0 - item.dx, y = item.b.y0 - item.dy, over;
    for (let k = 0; k < 400 && (over = placed.find((p) => x < p.x1 && x + item.width - 50 > p.x0 && y < p.y1 && y + item.height - 20 > p.y0)); k++) y = over.y1;
    placed.push({ x0: x, y0: y, x1: x + item.width - 50, y1: y + item.height - 20 });
    move(item, x, y);
  }
}

/** Room for the wires in a drawing whose boxes lie on each other or side by side without a gap: what stands further right
 *  moves right (whole columns, so they stay columns); a box on top of another moves down. Returns whether anything moved. */
export function pullApart(nodes, size, gap = 24, lane = 44) {
  const list = nodes.map((node) => ({ node, ...size(node) })).sort((p, q) => p.node.x - q.node.x || p.node.y - q.node.y);
  const level = (a, b) => a.node.y < b.node.y + b.height && b.node.y < a.node.y + a.height;
  let moved = false;
  for (const box of list) {
    // how far must this column go so that wires fit between it and what is left of it?
    const left = list.filter((o) => o.node.x + o.width / 2 < box.node.x && level(o, box));
    const need = Math.max(0, ...left.map((o) => o.node.x + o.width + lane - box.node.x));
    if (!need) continue;
    const from = box.node.x, by = Math.ceil(need / 10) * 10;
    for (const o of list) if (o.node.x >= from) o.node.x += by;
    moved = true;
  }
  const placed = [];
  for (const box of [...list].sort((p, q) => p.node.y - q.node.y || p.node.x - q.node.x)) {
    for (let again = true; again;) {
      again = false;
      for (const other of placed) {
        if (box.node.x >= other.node.x + other.width || other.node.x >= box.node.x + box.width || !level(box, other)) continue;
        box.node.y = Math.ceil((other.node.y + other.height + gap) / 10) * 10;
        moved = again = true;
      }
    }
    placed.push(box);
  }
  return moved;
}

// -- the machine tree (systree.js) ----------------------------------------------------------------------------------------------------------
/** The place of every part that has one: Map(node id -> path), "machine/subsystem/...". */
export function places(graph) {
  const at = new Map(), ids = new Set((graph?.nodes || []).map((n) => n.id));
  for (const [id, path] of Object.entries(graph?.extra?.metadata?.system?.instances || {})) {
    const up = String(path).split('.').slice(0, -1).join('/') || String(path).split('.')[0];
    if (ids.has(id)) at.set(id, up);
  }
  // the deepest group a part is in is its own place
  const groups = handGroups(graph || {}).map((g) => ({ path: String(g.path || g.label || g.id).replace(/^\/+|\/+$/g, ''), members: g.members }));
  for (const g of groups.sort((a, b) => a.path.split('/').length - b.path.split('/').length)) for (const id of g.members) if (ids.has(id) && g.path) at.set(id, g.path);
  return at;
}
/** {name, path, parts: [id], children: [...], all: [id]}: `all` with everything below. */
export function treeOf(graph) {
  const at = places(graph), root = { name: graph?.name || 'project', path: '', parts: [], children: [], all: [] };
  for (const node of graph?.nodes || []) {
    let here = root;
    here.all.push(node.id);
    const way = (at.get(node.id) || '').split('/').filter(Boolean);
    way.forEach((name, k) => {
      const path = way.slice(0, k + 1).join('/');
      let next = here.children.find((c) => c.path === path);
      if (!next) here.children.push(next = { name, path, parts: [], children: [], all: [] });
      (here = next).all.push(node.id);
    });
    here.parts.push(node.id);
  }
  const blocks = (element, path) => { const t = find(root, path); if (t && element.block) t.block = element.block; for (const c of element.children || []) blocks(c, path ? `${path}/${c.name}` : c.name); };
  if (graph?.system?.tree) blocks(graph.system.tree, '');
  return root;
}
export const find = (tree, path) => (tree.path === path ? tree : tree.children.map((c) => find(c, path)).find(Boolean) || null);
