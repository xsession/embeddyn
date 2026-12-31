// The source of a firmware part: its folder in VS Code, its pin plan in the pin configurator (gui/firmwaresource.py). The same from the
// menu of the right button (schematicmenu.js) and from the properties (inspector.js).
import { pickPath } from './browse.js';
import { api, emit, markDirty, state, toast } from './store.js';

export const isFirmware = (node) => node?.kind === 'instance' && node.spec?.options?.backend === 'renode';

function el(tag, attrs = {}, ...children) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) { if (k.startsWith('on')) e.addEventListener(k.slice(2), v); else if (v !== null && v !== undefined && v !== false) e.setAttribute(k, v === true ? '' : v); }
  e.append(...children.flat().filter((c) => c !== null && c !== undefined && c !== false));
  return e;
}
const ask = (what, node, more = {}) => api(`firmware/${what}`, { graph: state.graph, node: node.id, ...more });

export async function editSource(node, program = '') {
  try {
    const done = await ask('edit', node, { program });
    toast(`Opened in the editor: ${done.folder}`);
  } catch (error) { toast(error.message.replace(/^\w+Error: /, ''), true); }
}

export async function openPins(node, path = '') {
  const { openFirmwarePins } = await import('./pins.js');
  await openFirmwarePins(node.id, path);
}

function keep(node, folder) {
  const meta = ((state.graph.extra ||= {}).metadata ||= {}), all = (meta.sources ||= {});
  if (folder) all[node.id] = folder; else delete all[node.id];
  if (!Object.keys(all).length) delete meta.sources;
  markDirty();
  emit('selection');
}

async function choose(node, start) {
  const folder = await pickPath({ mode: 'dir', start: start || state.graph.root, title: 'The folder with the source of this program' });
  if (!folder) return;
  const root = String(state.graph.root || '').replace(/[\\/]+$/, '');
  keep(node, root && state.graph.path && folder.startsWith(`${root}/`) ? folder.slice(root.length + 1) : folder);
}

/** What the properties of a firmware part show of its source. */
export function sourcePanel(node) {
  const holder = el('div', { class: 'fw-source' }, el('h4', {}, 'Source'),
    el('div', { class: 'btn-row' },
      el('button', { 'data-fw': 'edit', title: 'Opens the folder with the source and the build script', onclick: () => editSource(node) }, 'Edit in VS Code'),
      el('button', { 'data-fw': 'pins', title: 'Its pin plan (.zpinproj); a new one with the pins used here when it has none', onclick: () => openPins(node) }, 'Pin configurator')));
  const more = el('div', { class: 'note' }, 'Looking for it…');
  holder.append(more);
  ask('source', node).then((seen) => {
    const short = (path) => { const root = `${state.graph.root}/`; return path.startsWith(root) ? path.slice(root.length) : path; };
    const link = (text, title, work) => el('button', { class: 'link', title, onclick: work }, text);
    holder.querySelector('[data-fw="edit"]').disabled = !seen.folder || seen.missing;
    more.replaceChildren(...[
      seen.folder ? el('div', { title: seen.folder }, seen.missing ? 'Not there: ' : '', el('code', {}, short(seen.folder)), seen.scripts.length ? ` · built by ${seen.scripts.join(', ')}` : '')
        : el('div', {}, 'No source found for this program.'),
      seen.programs.length > 1 && el('div', {}, 'Programs: ', ...seen.programs.flatMap((p, i) => [i ? ', ' : '', p.main ? link(p.name, p.main, () => editSource(node, p.name)) : p.name])),
      seen.plans.length > 0 && el('div', {}, 'Pin plans: ', ...seen.plans.flatMap((p, i) => [i ? ', ' : '', link(p.name, p.path, () => openPins(node, p.path))])),
      el('div', {}, link('Choose the folder…', 'When the source is somewhere else', () => choose(node, seen.folder)), seen.chosen ? ' · ' : '', seen.chosen && link('Find it again', 'Forget the chosen folder', () => keep(node, ''))),
    ].filter(Boolean));
  }).catch((error) => { more.textContent = error.message; });
  return holder;
}
