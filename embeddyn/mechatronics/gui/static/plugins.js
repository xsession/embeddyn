// embeddyn Lab: plugins (embeddyn/plugins.py). The card in Settings lists them, switches them on and off, and adds or makes
// one. The workspaces of plugins are frames that the server puts into this page; a frame loads when it is first shown.
import { api, state, toast } from './store.js';
import { askSure } from './browse.js';
import { showWorkspace } from './studio.js';

const h = (tag, attrs = {}, ...children) => {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k.startsWith('on')) node[k] = v;
    else if (k in node && typeof v === 'boolean') node[k] = v;
    else if (v !== undefined && v !== null && v !== false) node.setAttribute(k, v);
  }
  node.append(...children.flat(Infinity).filter((c) => c !== null && c !== undefined && c !== false));
  return node;
};
const card = document.getElementById('pluginSettings');
const SOURCES = { example: 'comes with embeddyn', package: 'installed with pip', environment: 'on by $EMBEDDYN_PLUGINS', folder: '' };
const BACK = 'embeddynLabBackToPlugins';
let rows = [];

function showFrame() {
  const frame = document.querySelector('.workspace.active.ws-plugin iframe[data-src]');
  if (frame && !frame.src) frame.src = frame.dataset.src;
}
document.addEventListener('workspace', showFrame);
showFrame();

// The page is made again when a plugin with a page of its own comes or goes; the open project stays, unsaved changes too.
function pageAgain() {
  if (['running', 'paused', 'starting'].includes(state.session?.status)) return toast('A run is going on: load this page again when it is over, to see the change of the workspaces');
  try { if (state.graph) sessionStorage.setItem('embeddynLabKeptProject', JSON.stringify({ graph: state.graph, dirty: state.dirty })); } catch { if (state.dirty) return toast('The project is too large to keep: save it, then load this page again'); }
  state.dirty = false;
  sessionStorage.setItem(BACK, '1');
  location.reload();
}

document.addEventListener('plugins-open', () => { showWorkspace('settings'); setTimeout(() => card.scrollIntoView({ block: 'start' }), 60); });      // from All workspaces

const pages = (list) => JSON.stringify(list.filter((p) => p.on && !p.problem && p.page).map((p) => p.id).sort());

async function change(what) {
  card.classList.add('pg-busy');                       // loading plugins and the parts of the library can take seconds
  card.setAttribute('aria-busy', 'true');
  try {
    const before = pages(rows), done = await api('plugins', what);
    rows = done.plugins;
    state.parts = done.parts;
    state.designs = done.designs;
    document.dispatchEvent(new CustomEvent('parts-changed'));
    document.dispatchEvent(new CustomEvent('libraries-changed'));
    render();
    const one = rows.find((p) => p.id === what.plugin);
    if (what.do === 'on' && one?.problem) toast(`${one.name} does not work: ${one.problem}`, true); else toast(done.said);
    if (pages(rows) !== before || (['update', 'reload'].includes(what.do) && before !== '[]')) pageAgain();
  } catch (error) { toast(error.message, true); } finally { card.classList.remove('pg-busy'); card.removeAttribute('aria-busy'); }
}

async function turnOn(p) {
  const sure = p.source === 'example' || !p.code || await askSure(`Switch on ${p.name}?\nIt is program code and runs with your rights: it can read and change your files.\nIts code is in ${p.path}`, { ok: 'Switch on' });
  if (sure) change({ do: 'on', plugin: p.id });
}

async function install(p) {
  const sure = await askSure(`Install ${p.missing.join(', ')}?\npip gets ${p.missing.length > 1 ? 'them' : 'it'} and what ${p.missing.length > 1 ? 'they need' : 'it needs'} from its package index (PyPI, unless you set another) into the Python of embeddyn.\nPackages that are there already keep their versions.`, { ok: 'Install' });
  if (!sure) return;
  toast(`Installing ${p.missing.join(', ')}. That can take minutes`);
  change({ do: 'install', plugin: p.id });
}

function settingsOf(p) {
  if (!p.on || p.problem || !p.settings.length) return null;
  const edits = {};
  const save = h('button', { disabled: true, onclick: () => change({ do: 'settings', plugin: p.id, values: edits }) }, 'Save');
  return h('div', { class: 'pg-set' }, p.settings.map((s) => {
    const box = h('input', s.kind === 'bool' ? { type: 'checkbox' } : s.kind === 'number' ? { type: 'number', step: 'any', class: 'ls-num' } : { 'data-browse': { file: 'file', folder: 'dir' }[s.kind] });
    if (s.kind === 'bool') box.checked = s.value; else box.value = s.value;
    box.setAttribute('data-key', `${p.id}.${s.key}`);
    box.oninput = box.onchange = () => { edits[s.key] = s.kind === 'bool' ? box.checked : box.value; save.disabled = false; };
    return h('label', { title: s.hint }, s.title, box);
  }), save);
}

function row(p) {
  const about = [SOURCES[p.source], p.author && `by ${p.author}`, p.path].filter(Boolean).join(' · ');
  return h('div', { class: 'pg-row', 'data-plugin': p.id },
    h('div', {}, h('p', {}, h('b', {}, p.name), ` ${p.version} `, p.on && !p.problem ? h('span', { class: 'pg-state' }, 'on') : null), p.description ? h('p', {}, p.description) : null,
      p.missing.length && !p.problem ? h('p', { class: 'pg-problem' }, `needs the Python package${p.missing.length > 1 ? 's' : ''} ${p.missing.join(', ')}`) : null,
      p.problem ? h('p', { class: 'pg-problem' }, p.problem) : p.on && p.has.length ? h('small', {}, `${p.has.join(', ')}. `) : null, h('small', {}, about)),
    h('div', { class: 'pg-do' },
      p.missing.length ? h('button', { class: 'primary', onclick: () => install(p) }, p.missing.length > 1 ? 'Install packages' : 'Install package') : null,
      p.on ? (p.source === 'environment' ? null : h('button', { onclick: () => change({ do: 'off', plugin: p.id }) }, 'Switch off'))
        : h('button', { class: p.missing.length ? '' : 'primary', disabled: Boolean(p.problem) || p.missing.length > 0, onclick: () => turnOn(p) }, 'Switch on'),
      p.git && p.source === 'folder' ? h('button', { title: 'git pull', onclick: () => change({ do: 'update', plugin: p.id }) }, 'Update') : null,
      p.source === 'folder' ? h('button', { title: 'embeddyn stops using it; its files stay', onclick: () => change({ do: 'remove', plugin: p.problem && !p.on ? p.path : p.id }) }, 'Remove') : null),
    settingsOf(p));
}

function render() {
  const path = h('input', { id: 'pg-path', 'data-browse': 'dir', placeholder: 'folder of a plugin, or the address of its git repository' });
  const name = h('input', { id: 'pg-name', placeholder: 'name of a new one, e.g. Motor tests' });
  const remote = (text) => /^(\w+:\/\/|[\w.-]+@[\w.-]+:)/.test(text);
  const add = () => { const text = path.value.trim(); if (!text) return toast('Enter the folder of the plugin', true); change(remote(text) ? { do: 'clone', url: text } : { do: 'add', path: text }); };
  const make = () => { const text = path.value.trim(); if (!text || remote(text)) return toast('Enter an empty folder: the new plugin is made there', true); change({ do: 'new', path: text, name: name.value.trim() }); };
  card.replaceChildren(h('div', { class: 'ls-head' }, h('h2', {}, 'Plugins'), h('button', { title: 'Read the code of the plugins again, after you changed it', onclick: () => change({ do: 'reload' }) }, 'Load again')),
    h('p', { class: 'note' }, 'They add parts, workspaces, checks, AI tools and commands to embeddyn. A plugin runs nothing until you switch it on.'),
    ...rows.map(row), h('div', { class: 'pg-add' }, path, h('button', { id: 'pg-add', onclick: add }, 'Add'), name, h('button', { id: 'pg-new', onclick: make }, 'Make a new one')));
}

// down to this card again, once the settings above it are there
function back(times) { if (times && !document.getElementById('ls-save')) setTimeout(() => back(times - 1), 100); else setTimeout(() => card.scrollIntoView({ block: 'start' }), 50); }

async function load() {
  try { rows = (await api('plugins')).plugins; render(); if (sessionStorage.getItem(BACK)) { sessionStorage.removeItem(BACK); back(40); } } catch (error) { card.replaceChildren(h('p', { class: 'note' }, `Plugins: ${error.message}`)); }
}
load();
