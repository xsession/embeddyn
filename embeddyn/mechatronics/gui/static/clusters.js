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
      groups.set(key, made ? { id: key, label: made.label || made.id, members: [], hand: true } : { id: key, label: key, members: [] });
    }
    groups.get(key).members.push(node.id);
  }
  const list = [...groups.values()].filter((g) => g.members.length >= (g.hand ? 1 : 2));
  const of = new Map();
  for (const group of list) for (const id of group.members) of.set(id, group.id);
  const elements = graph.system?.tree?.children || [];
  for (const group of list) {                     // a system block names its block type
    const element = elements.find((e) => e.name === group.id);
    if (element?.block) group.block = element.block;
  }
  return { mode, groups: list, of };
}

export function isCollapsed(graph, group) {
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
  const inside = new Set(ids);
  const depth = new Map(members.map((n) => [n.id, 0]));
  const nets = graph.wires.filter((w) => w.kind !== 'bus' && inside.has(w.source.node) && inside.has(w.target.node)
    && w.source.node !== w.target.node);
  for (let round = 0; round < members.length; round++) {   // longest path; a loop stops growing after n rounds
    let changed = false;
    for (const w of nets) {
      const d = depth.get(w.source.node) + 1;
      if (d > depth.get(w.target.node) && d < members.length) { depth.set(w.target.node, d); changed = true; }
    }
    if (!changed) break;
  }
  const maxDepth = Math.max(0, ...members.filter((n) => n.kind !== 'bus').map((n) => depth.get(n.id)));
  for (const n of members) if (n.kind === 'bus') depth.set(n.id, maxDepth + 1);
  const columns = [];
  for (const n of members) (columns[depth.get(n.id)] ||= []).push(n);
  let x = x0;
  for (const column of columns.filter(Boolean)) {
    let y = y0;
    let widest = 0;
    for (const n of column) {
      const s = size(n);
      n.x = Math.round(x / 10) * 10; n.y = Math.round(y / 10) * 10;
      y += s.height + 24;
      widest = Math.max(widest, s.width);
    }
    x += widest + 130;                                     // room for the wire lanes between columns
  }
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

// Groups (and the parts in no group) flowed in rows, keeping their order on the sheet. With `inner`, the parts of
// each group are first laid out afresh.
export function flow(graph, clusters, size, boxSize, inner = false) {
  const items = [];
  const grouped = new Set();
  for (const group of clusters.groups) {
    group.members.forEach((id) => grouped.add(id));
    if (inner) arrangeMembers(graph, group.members, size, 0, 0);
    const b = bbox(graph, group.members, size);
    const collapsed = isCollapsed(graph, group);
    const box = collapsed ? boxSize(group) : { width: b.x1 - b.x0 + 2 * FRAME_PAD, height: b.y1 - b.y0 + 2 * FRAME_PAD + FRAME_HEAD };
    items.push({ ids: group.members, b, width: box.width + (collapsed ? 120 : 60), height: box.height + 50,
                 dx: collapsed ? 0 : FRAME_PAD, dy: collapsed ? 0 : FRAME_PAD + FRAME_HEAD });
  }
  for (const n of graph.nodes) {
    if (grouped.has(n.id)) continue;
    const s = size(n);
    items.push({ ids: [n.id], b: { x0: n.x, y0: n.y }, width: s.width + 120, height: s.height + 40, dx: 0, dy: 0 });
  }
  if (!items.length) return;
  items.sort((a, b) => (a.b.y0 - b.b.y0) || (a.b.x0 - b.b.x0));
  const area = items.reduce((sum, i) => sum + i.width * i.height, 0);
  const rowWidth = Math.max(1400, Math.sqrt(area) * 1.6);
  let x = 40, y = 40, rowHeight = 0;
  for (const item of items) {
    if (x > 40 && x + item.width > rowWidth) { x = 40; y += rowHeight; rowHeight = 0; }
    const shiftX = x + item.dx - item.b.x0, shiftY = y + item.dy - item.b.y0;
    for (const id of item.ids) {
      const n = graph.nodes.find((m) => m.id === id);
      n.x = Math.round((n.x + shiftX) / 10) * 10; n.y = Math.round((n.y + shiftY) / 10) * 10;
    }
    x += item.width;
    rowHeight = Math.max(rowHeight, item.height);
  }
}
