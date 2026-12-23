// Custom schematic symbols and their pin definitions.
import { uniqueNodeId } from './ops.js';
import { fit, nodeSize } from './schematic.js';
import { markDirty, showModal, state, toast } from './store.js';

/** `host`: the element the form goes to (Add component, partstudio.js) in place of a small window; `done`: what follows. */
export function editComponent(node = null, { host = null, done = null } = {}) {
  const graph = state.graph;
  const form = document.createElement('form');
  form.className = 'component-editor';
  form.innerHTML = `
    <label>Name <input name="label" required placeholder="e.g. Sensor connector"></label>
    <div class="component-pins"></div>
    <div class="component-error" role="alert"></div>
    <div class="btn-row">
      <button type="button" class="add-pin">Add pin</button>
      <button type="submit" class="primary">${node ? 'Save component' : 'Add component'}</button>
    </div>`;
  const label = form.elements.label;
  const rows = form.querySelector('.component-pins');
  const error = form.querySelector('.component-error');
  label.value = node?.label ?? '';

  function addPin(port = {}, original = null) {
    const row = document.createElement('div');
    row.className = 'component-pin';
    row.innerHTML = `
      <input name="pin" aria-label="Pin name" placeholder="Pin name" required>
      <select aria-label="Pin direction"><option value="in">Input</option><option value="out">Output</option></select>
      <input name="unit" aria-label="Unit" placeholder="Unit (optional)">
      <button type="button" aria-label="Remove pin">Remove</button>`;
    const pin = row.querySelector('[name="pin"]');
    pin.value = port.name ?? '';
    row.querySelector('select').value = port.direction ?? 'in';
    row.querySelector('[name="unit"]').value = port.unit ?? '';
    row.querySelector('button').onclick = () => row.remove();
    if (original !== null) row.dataset.original = original;
    rows.append(row);
    return pin;
  }
  if (node) {
    for (const port of node.ports) addPin(port, port.name);
  } else {
    addPin({ name: 'IN', direction: 'in' });
    addPin({ name: 'OUT', direction: 'out' });
  }
  form.querySelector('.add-pin').onclick = () => addPin().focus();
  form.onsubmit = (event) => {
    event.preventDefault();
    if (state.graph !== graph) {
      error.textContent = 'The project changed. Open the component editor again.';
      return;
    }
    const name = label.value.trim();
    const pins = [...rows.children].map((row) => ({
      original: row.dataset.original,
      port: {
        name: row.querySelector('[name="pin"]').value.trim(),
        direction: row.querySelector('select').value,
        unit: row.querySelector('[name="unit"]').value.trim(),
      },
    }));
    if (!name || pins.some(({ port }) => !port.name)) {
      error.textContent = 'Enter a component name and a name for each pin.';
      return;
    }
    if (new Set(pins.map(({ port }) => port.name)).size !== pins.length) {
      error.textContent = 'Each pin needs a unique name.';
      return;
    }
    const ports = pins.map(({ port }) => port);
    if (node) {
      const byOriginal = new Map(pins.map(({ original, port }) => [original, port]));
      const count = graph.wires.length;
      graph.wires = graph.wires.filter((wire) => {
        const fromComponent = wire.source.node === node.id;
        const end = fromComponent ? wire.source : wire.target;
        if (end.node !== node.id) return true;
        const port = byOriginal.get(end.port);
        if (port?.direction !== (fromComponent ? 'out' : 'in')) return false;
        end.port = port.name;
        return true;
      });
      Object.assign(node, { label: name, ports });
      const removed = count - graph.wires.length;
      if (removed) toast(`Removed ${removed} connection(s) from changed pins.`);
    } else {
      const y = graph.nodes.reduce((bottom, part) => Math.max(bottom, part.y + nodeSize(part).height + 40), 60);
      node = { id: uniqueNodeId(name), kind: 'component', label: name, icon: 'chip', x: 60, y, ports };
      graph.nodes.push(node);
      requestAnimationFrame(fit);
    }
    state.selection = { type: 'node', id: node.id };
    markDirty();
    if (host) done?.(); else document.getElementById('modal-close').click();
  };
  if (host) host.replaceChildren(form); else showModal(node ? 'Edit schematic component' : 'New schematic component', form);
  label.focus();
}
