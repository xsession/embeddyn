// Putting a part of the library on the schematic. One part is ops.js's; a system (gui/systemparts.py) is many at once:
// the server expands, wires and groups them.
import { addPart } from './ops.js';
import { extent, solve } from './bodymodel.js';
import { api, emit, findNode, markDirty, state, toast } from './store.js';

/** Places the part, or all parts of a system; the node to select. */
export async function placePart(partId, x, y) {
  const part = state.partsById[partId];
  if (part?.kind !== 'system') {
    const before = new Set(state.graph.nodes.map((n) => n.id)), node = await addPart(partId, x, y);
    beside(node, before);
    return node;
  }
  const { graph, made, name, notes, step } = await api('partkind/place', { graph: state.graph, part: partId, x: Math.round(x / 10) * 10, y: Math.round(y / 10) * 10 });
  const first = !state.graph.nodes.length;
  const finer = !first && step && graph.step_seconds < state.graph.step_seconds;
  state.graph = graph;
  // machines take their time: a new project stops after 2 s
  if (first && graph.duration_seconds <= 2) { graph.duration_seconds = 3600; graph.step_seconds = step || Math.max(graph.step_seconds, 0.004); }
  state.selection = { type: 'node', id: made[0] };
  markDirty();
  emit('selection');
  const groups = new Set((graph.view?.groups || []).filter((g) => g.path?.split('/')[0] === name).map((g) => g.path)).size;
  const converted = notes.filter((n) => n.endsWith('converted')).length;
  toast(`${part.name} is on the schematic as ${name}: ${made.length} parts in ${groups} group${groups === 1 ? '' : 's'}${converted ? `; units converted on ${converted} connection${converted === 1 ? '' : 's'}` : ''}${finer ? `; the step is now ${step * 1000} ms, its firmware needs that` : ''}`);
  return findNode(made[0]);
}

/** The 3-D body that an actuator brought stands to the right of those that were there. */
function beside(node, before) {
  const body = state.graph.nodes.find((n) => n.id === `${node?.id}_body` && n.kind === 'scene' && !before.has(n.id)), room = (n) => { try { return n.settings.model ? extent(solve(n.settings.model)) : { low: [-50], high: [50] }; } catch { return { low: [-50], high: [50] }; } };
  if (!body) return;
  const edges = state.graph.nodes.filter((n) => n.kind === 'scene' && n !== body).map((n) => Number(n.settings.x || 0) * 1000 + room(n).high[0]);
  if (edges.length) { body.settings.x = Math.round(Math.max(...edges) - room(body).low[0] + 20) / 1000; markDirty(); }
}
