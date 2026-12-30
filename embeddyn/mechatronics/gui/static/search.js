// embeddyn Lab: the search (Ctrl+K). One field that finds
//   - workspaces, by name and by what they are for;
//   - functions: every button, tab, field and section of every workspace, by its label and its explanation
//     (its tooltip). Choosing one opens its workspace and marks it; it is not pressed for you;
//   - the tools of the test bench (HIL Dashboard, FlowLab, SDR, …);
//   - the documentation: pages and their headings, opened in the help window.
// The functions are read from the page when the search opens, so what a workspace adds later is found too.
import { toast } from './store.js';
import { showWorkspace } from './studio.js';
import { helpIndex, openHelp } from './help.js';
import { openLauncher, workspaceList } from './workspaces.js';

const h = (tag, attrs = {}, ...children) => {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) if (k.startsWith('on')) node[k] = v; else if (v !== undefined && v !== null && v !== false) node.setAttribute(k, v === true ? '' : v);
  node.append(...children.flat(Infinity).filter((c) => c !== null && c !== undefined && c !== false));
  return node;
};
const KINDS = { workspace: 'Workspace', function: 'Function', tool: 'Bench tool', action: 'Lab', page: 'Documentation', heading: 'Documentation' };
// The pages of the test bench (pyontrust): they are inside a frame, so the Lab names them itself.
const BENCH_TOOLS = [
  ['HIL Dashboard', 'run a test profile: steps, power measured meanwhile, limits, PASS or FAIL', 'bench', 'test script hardware in the loop'],
  ['Lab Bench', 'the instruments on the bench: load a bench definition, connect, see what answers', 'bench', 'psu supply meter instruments'],
  ['Configuration: visual editor', 'edit test profiles (scripts), bench definitions and limits as forms and a timeline', 'bench', 'script editor profile steps actions limits json'],
  ['FlowLab', 'build a test or a receiver from connected blocks', 'bench', 'dataflow blocks diagram visual'],
  ['Oscilloscope', 'oscilloscope, spectrum and generator of an Analog Discovery', 'bench', 'scope ad3 waveforms'],
  ['CAN Bus', 'capture, send, decode and replay CAN frames', 'bench', 'canopen pcan'],
  ['Thermal', 'a thermal camera: temperatures of the parts', 'bench', 'seek heat'],
  ['Microscopy · 3D Scan · Spectroscopy', 'cameras as instruments', 'bench', 'focus stacking depth stereo'],
  ['CSV Plotter', 'recorded signals: explore, compare, export', 'bench', 'plot csv'],
  ['Test results', 'everything a test run left behind', 'bench', 'artifacts files reports'],
  ['Diagnostic', 'what is plugged in, and whether it answers', 'bench', 'usb devices'],
  ['SDR: live spectrum', 'HackRF One: spectrum, waterfall, sweep, IQ recording, FM / AM reception', 'sdr', 'radio rf hackrf spectrum analyser waterfall'],
  ['SDR blocks in FlowLab', 'receive, select a channel, demodulate, measure channel power', 'sdr', 'gnuradio gnu radio flowgraph'],
];

let box = null, opener = null, entries = [], shown = [], cursor = 0;

function label(el) {
  const text = (el.matches('input, select, textarea') ? '' : el.textContent || '').replace(/\s+/g, ' ').trim();
  return (text.length <= 60 ? text : '') || el.getAttribute('aria-label') || el.getAttribute('placeholder') || '';
}

/** Everything that can be found. Functions come from the page as it is now. */
function collect() {
  const found = [];
  const names = new Map();
  for (const item of workspaceList()) {
    names.set(item.ws, item.name);
    found.push({ kind: 'workspace', label: item.name, detail: item.about, where: item.groupName, ws: item.ws, more: item.ws });
  }
  const seen = new Set();
  const add = (el, ws, where) => {
    const title = (el.getAttribute('title') || '').trim(), text = label(el).replace(/^[^\p{L}\p{N}]+/u, '').trim();
    const name = text || title.split(/[:.]/)[0];
    if (!name || name.length < 2 || (!title && !text)) return;
    const key = `${ws}|${name}|${title}`.toLowerCase();
    if (seen.has(key)) return;
    seen.add(key);
    found.push({ kind: 'function', label: name, detail: title && title !== name ? title : '', where, ws, el });
  };
  for (const panel of document.querySelectorAll('#workspaces > .workspace')) {
    const ws = panel.id.replace(/^ws-/, ''), where = names.get(ws) || ws;
    if (!names.has(ws)) continue;                      // of a module this computer does not have
    for (const el of panel.querySelectorAll('button, [role="tab"], select, input:not([type="hidden"]):not([type="file"]), textarea, summary, label[title], a[title], h2, h3, .bd-group')) {
      if (el.closest('[data-lab-search="off"]')) continue;
      add(el, ws, where);
    }
  }
  for (const el of document.querySelectorAll('#toolbar button, #toolbar label[title], #toolbar input[title], #statusbar [title]')) {
    if (el.closest('#help-picker') || el.id === 'btn-search') continue;
    add(el, '', el.closest('#statusbar') ? 'Status bar' : 'Toolbar');
  }
  for (const [name, about, ws, more] of BENCH_TOOLS) if (names.has(ws)) found.push({ kind: 'tool', label: name, detail: about, where: names.get(ws) || ws, ws, more });
  found.push({ kind: 'action', label: 'All workspaces', detail: 'every workspace by kind of work; choose which are in the bar', where: 'Lab', run: openLauncher, more: 'categories groups hide show' });
  found.push({ kind: 'action', label: 'Modules', detail: 'choose what of embeddyn this computer has: workspaces with their tools and packages', where: 'Lab', run: () => document.dispatchEvent(new CustomEvent('open-modules')), more: 'install remove components services download' });
  found.push({ kind: 'action', label: 'Documentation', detail: 'open the documentation in the Lab', where: 'Help', run: () => openHelp('index.md'), more: 'help manual docs' });
  return found;
}

function addDocs(index) {
  if (!index.available || entries.some((entry) => entry.kind === 'page')) return;
  for (const page of index.pages) {
    entries.push({ kind: 'page', label: page.title, detail: page.section, where: 'Help', path: page.path, anchor: '' });
    for (const heading of page.headings) entries.push({ kind: 'heading', label: heading.text, detail: `${page.title}${page.section ? ' · ' + page.section : ''}`, where: 'Help', path: page.path, anchor: heading.anchor });
  }
  for (const entry of entries) prepareEntry(entry);
}

function prepareEntry(entry) {
  entry.l ??= entry.label.toLowerCase();
  entry.hay ??= `${entry.label} ${entry.detail || ''} ${entry.where || ''} ${entry.more || ''}`.toLowerCase();
}

const WEIGHT = { workspace: 60, tool: 30, action: 25, function: 20, page: 12, heading: 0 };
function rank(query) {
  const words = query.toLowerCase().split(/\s+/).filter(Boolean);
  if (!words.length) return entries.filter((entry) => entry.kind === 'workspace' || entry.kind === 'action');
  const whole = words.join(' ');
  const scored = [];
  for (const entry of entries) {
    if (!words.every((word) => entry.hay.includes(word))) continue;
    let score = WEIGHT[entry.kind];
    if (entry.l === whole) score += 200; else if (entry.l.startsWith(whole)) score += 120; else if (entry.l.includes(whole)) score += 70;
    for (const word of words) {
      if (new RegExp(`(^|[^\\p{L}\\p{N}])${word.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}`, 'u').test(entry.l)) score += 40; else if (entry.l.includes(word)) score += 20;
    }
    score -= Math.min(20, entry.l.length / 6);
    scored.push([score, entry]);
  }
  return scored.sort((a, b) => b[0] - a[0]).slice(0, 60).map((pair) => pair[1]);
}

function mark(text, words) {
  if (!words.length || !text) return [text || ''];
  const pattern = new RegExp(`(${words.map((w) => w.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('|')})`, 'ig');
  return text.split(pattern).map((part, i) => (i % 2 ? h('mark', {}, part) : part));
}

function render() {
  const input = box.querySelector('.sr-input'), listBox = box.querySelector('.sr-list');
  const words = input.value.toLowerCase().split(/\s+/).filter(Boolean);
  shown = rank(input.value);
  cursor = Math.min(cursor, Math.max(0, shown.length - 1));
  listBox.replaceChildren(...(shown.length ? shown.map((entry, at) => h('li', { role: 'option', id: `sr-${at}`, 'aria-selected': String(at === cursor), class: `sr-${entry.kind}`,
    onmousemove: () => { if (cursor !== at) { cursor = at; highlight(); } }, onclick: () => choose(entry) },
    h('span', { class: 'sr-kind' }, KINDS[entry.kind]),
    h('span', { class: 'sr-text' }, h('b', {}, mark(entry.label, words)), entry.detail && h('small', {}, mark(entry.detail, words))),
    h('span', { class: 'sr-where' }, entry.where || ''))) : [h('li', { class: 'sr-none' }, 'Nothing found. Try another word: the search looks at the names and explanations of functions, at workspaces and at the headings of the documentation.')]));
  box.querySelector('.sr-count').textContent = input.value.trim() ? `${shown.length}${shown.length === 60 ? '+' : ''} found` : 'Type to search functions, workspaces and the documentation';
  input.setAttribute('aria-activedescendant', shown.length ? `sr-${cursor}` : '');
}

function highlight() {
  box.querySelectorAll('.sr-list li[role="option"]').forEach((item, at) => item.setAttribute('aria-selected', String(at === cursor)));
  box.querySelector(`#sr-${cursor}`)?.scrollIntoView({ block: 'nearest' });
  box.querySelector('.sr-input').setAttribute('aria-activedescendant', `sr-${cursor}`);
}

/** Bring a function on screen and mark it. */
function reveal(entry) {
  const el = entry.el;
  if (!el?.isConnected) return toast(`${entry.label} is in ${entry.where}`);
  for (let node = el.parentElement; node; node = node.parentElement) if (node.tagName === 'DETAILS') node.open = true;
  requestAnimationFrame(() => {
    if (el.offsetParent === null && getComputedStyle(el).position !== 'fixed') {
      return toast(`"${entry.label}" is in ${entry.where}, in a view or mode that is not shown now${entry.detail ? `: ${entry.detail}` : ''}`);
    }
    el.scrollIntoView({ block: 'center', inline: 'nearest' });
    el.classList.add('search-flash');
    setTimeout(() => el.classList.remove('search-flash'), 2600);
    if (typeof el.focus === 'function') el.focus({ preventScroll: true });
  });
}

function choose(entry) {
  close(false);
  if (entry.kind === 'page' || entry.kind === 'heading') return openHelp(entry.path, entry.anchor);
  if (entry.run) return entry.run();
  if (entry.ws) showWorkspace(entry.ws);
  if (entry.kind === 'function') reveal(entry);
}

function close(refocus = true) {
  if (!box) return;
  box.remove();
  box = null;
  if (refocus) opener?.focus?.();
}

export function openSearch(text = '') {
  if (box) return close();
  opener = document.activeElement;
  entries = collect();
  entries.forEach(prepareEntry);
  cursor = 0;
  const input = h('input', { type: 'search', class: 'sr-input', placeholder: 'Search functions, workspaces, documentation…', role: 'combobox', 'aria-expanded': 'true', 'aria-controls': 'sr-list',
    'aria-label': 'Search the Lab', autocomplete: 'off', spellcheck: 'false', oninput: () => { cursor = 0; render(); } });
  input.value = text;
  box = h('div', { class: 'overlay overlay-top', id: 'lab-search', role: 'dialog', 'aria-modal': 'true', 'aria-label': 'Search', onmousedown: (e) => { if (e.target === box) close(); } },
    h('div', { class: 'overlay-box sr-box' }, input,
      h('ul', { class: 'sr-list', id: 'sr-list', role: 'listbox', 'aria-label': 'Found' }),
      h('footer', { class: 'sr-foot' }, h('span', { class: 'sr-count' }), h('span', {}, h('kbd', {}, '↑ ↓'), ' choose ', h('kbd', {}, 'Enter'), ' open ', h('kbd', {}, 'Esc'), ' close'))));
  box.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') { e.preventDefault(); close(); }
    else if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); if (shown.length) { cursor = (cursor + (e.key === 'ArrowDown' ? 1 : -1) + shown.length) % shown.length; highlight(); } }
    else if (e.key === 'Enter') { e.preventDefault(); if (shown[cursor]) choose(shown[cursor]); }
  });
  document.body.append(box);
  render();
  input.focus();
  helpIndex().then((index) => { if (box) { addDocs(index); render(); } }).catch(() => {});
}

document.getElementById('btn-search').onclick = () => openSearch();
document.addEventListener('lab-search', () => openSearch());
document.addEventListener('keydown', (e) => {
  if ((e.ctrlKey || e.metaKey) && !e.shiftKey && !e.altKey && e.key.toLowerCase() === 'k') { e.preventDefault(); openSearch(); }
});
