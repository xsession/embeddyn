// Two clicks on the empty schematic: type the part, Enter puts it there; "servo *12" goes on to twelve of them.
import { placePart } from './place.js';
import { repeatDialog } from './groups.js';
import { setSelection } from './schematic.js';
import { state, toast } from './store.js';

let box = null;
const close = () => { box?.remove(); box = null; };

/** The parts whose name has every word, the best first. */
export function match(parts, words) {
  const score = (p) => {
    const name = `${p.name || ''} ${p.id}`.toLowerCase(), rest = `${name} ${p.category || ''} ${p.description || ''}`.toLowerCase();
    let sum = 0;
    for (const w of words) { if (!rest.includes(w)) return -1; sum += name.startsWith(w) ? 4 : new RegExp(`(^|[^a-z0-9])${w.replace(/[^a-z0-9]/g, '\\$&')}`).test(name) ? 3 : name.includes(w) ? 2 : 1; }
    return sum - name.length / 200;
  };
  return parts.map((p) => [score(p), p]).filter(([s]) => s >= 0).sort((a, b) => b[0] - a[0]).slice(0, 12).map(([, p]) => p);
}

export function quickAdd(x, y, at) {
  close();
  box = document.createElement('div');
  box.id = 'quick-add';
  const input = Object.assign(document.createElement('input'), { placeholder: 'Type a part: servo, pico, scope … *12 for twelve' }), list = document.createElement('div');
  box.append(input, list);
  Object.assign(box.style, { left: `${Math.min(x, innerWidth - 330)}px`, top: `${Math.min(y, innerHeight - 330)}px` });
  document.body.append(box);
  let found = [], pick = 0;
  const count = () => Number(/[*x×]\s*(\d+)\s*$/i.exec(input.value)?.[1]) || 1;
  const show = () => {
    const words = input.value.replace(/(^|\s)[*x×]\s*\d*\s*$/i, ' ').toLowerCase().split(/\s+/).filter(Boolean);
    found = words.length ? match(state.parts, words) : [];
    pick = Math.min(pick, Math.max(0, found.length - 1));
    list.replaceChildren(...found.map((p, k) => { const row = document.createElement('div'); row.className = k === pick ? 'sel' : ''; row.append(Object.assign(document.createElement('b'), { textContent: p.name || p.id }), Object.assign(document.createElement('small'), { textContent: ` ${p.category || ''}` })); row.onmousedown = (e) => { e.preventDefault(); pick = k; go(); }; return row; }));
  };
  const go = async () => {
    const part = found[pick], many = count();
    if (!part) return;
    close();
    try {
      const before = new Set(state.graph.nodes.map((n) => n.id));
      await placePart(part.id, at.x, at.y);
      setSelection({ nodes: state.graph.nodes.filter((n) => !before.has(n.id)).map((n) => n.id), wires: [], groups: [] });
      if (many > 1) repeatDialog(many);
      document.getElementById('schematic').focus();
    } catch (error) { toast(error.message, true); }
  };
  input.addEventListener('input', () => { pick = 0; show(); });
  input.addEventListener('keydown', (e) => {
    e.stopPropagation();
    if (e.key === 'Escape') close();
    else if (e.key === 'Enter') go();
    else if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); pick = Math.max(0, Math.min(found.length - 1, pick + (e.key === 'ArrowDown' ? 1 : -1))); show(); }
  });
  input.addEventListener('blur', () => setTimeout(close, 100));
  input.focus();
}
