// Putting a part of the library on the schematic. One part is ops.js's; a system (gui/systemparts.py) is many at once:
// the server expands, wires and groups them.
import { addPart } from './ops.js';
import { api, emit, findNode, markDirty, state, toast } from './store.js';

/** Places the part, or all parts of a system; the node to select. */
export async function placePart(partId, x, y) {
  const part = state.partsById[partId];
  if (part?.kind !== 'system') return addPart(partId, x, y);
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
