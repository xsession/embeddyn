// embeddyn Lab: Help. The Help menu of the toolbar, and a window that shows the documentation (the pages of docs/, served
// by gui/helpdocs.py) inside the Lab: its contents on the left, the page on the right, links between pages followed in
// place. F1 opens the page of the workspace that is open. Without a docs folder the menu opens the documentation site.
import { api, showModal, toast } from './store.js';

const SITE = 'https://xsession.github.io/embeddyn/';
const $ = (id) => document.getElementById(id);
const h = (tag, attrs = {}, ...children) => {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) if (k.startsWith('on')) node[k] = v; else if (v !== undefined && v !== null && v !== false) node.setAttribute(k, v === true ? '' : v);
  node.append(...children.flat(Infinity).filter((c) => c !== null && c !== undefined && c !== false));
  return node;
};

let loading = null;
/** The pages of the documentation: { available, site, pages: [{ path, title, section, headings }] }. Read once. */
export function helpIndex() {
  loading ||= api('help/index').catch((error) => { loading = null; throw error; });
  return loading;
}

/** The page about a workspace, or '' if there is none. */
function pageOfWorkspace(index, ws) {
  const path = `lab/${ws}.md`;
  return index.pages.some((page) => page.path === path) ? path : '';
}

// -- the window -----------------------------------------------------------------------------------------------------------
let view = null, opener = null, current = '';
const trail = [];                                                // pages gone through, for Back

function close() {
  if (!view) return;
  view.remove();
  view = null;
  opener?.focus?.();
}

/** *target* of a link on the page *from*: a path below docs/ and an anchor; null for what is not a page of the docs. */
function resolve(from, target) {
  if (/^[a-z][a-z0-9+.-]*:/i.test(target) || target.startsWith('//')) return null;
  const [file, anchor = ''] = target.split('#');
  if (!file) return { path: from, anchor };
  const parts = from.split('/').slice(0, -1);
  for (const part of file.split('/')) {
    if (part === '..') { if (!parts.length) return null; parts.pop(); } else if (part && part !== '.') parts.push(part);
  }
  let path = parts.join('/');
  if (file.endsWith('/')) path += '/index.md';
  return { path, anchor };
}

/** Take out what could run, and point links and pictures at the Lab. */
function prepare(html, path) {
  const holder = document.createElement('template');
  holder.innerHTML = html;
  const content = holder.content;
  content.querySelectorAll('script, iframe, object, embed, link, style, form').forEach((node) => node.remove());
  for (const node of content.querySelectorAll('*')) {
    for (const attr of [...node.attributes]) if (/^on/i.test(attr.name) || (/^(href|src)$/i.test(attr.name) && /^\s*javascript:/i.test(attr.value))) node.removeAttribute(attr.name);
  }
  for (const img of content.querySelectorAll('img[src]')) {
    const to = resolve(path, img.getAttribute('src'));
    if (to) img.src = `/help/files/${to.path.split('/').map(encodeURIComponent).join('/')}`;
    img.loading = 'lazy';
  }
  for (const video of content.querySelectorAll('video, audio, source')) video.remove();
  for (const link of content.querySelectorAll('a[href]')) {
    const to = resolve(path, link.getAttribute('href'));
    if (!to) { link.target = '_blank'; link.rel = 'noopener'; continue; }
    if (to.path.endsWith('.md')) {
      link.href = '#';
      link.dataset.help = to.path;
      link.dataset.anchor = to.anchor;
    } else { link.removeAttribute('href'); link.title = 'A file of the documentation that is not a page'; }
  }
  return content;
}

function renderNav(index, filter = '') {
  const nav = view.querySelector('.hv-nav-list');
  const words = filter.trim().toLowerCase().split(/\s+/).filter(Boolean);
  const groups = new Map();
  for (const page of index.pages) {
    const text = `${page.title} ${page.section}`.toLowerCase();
    const found = words.length ? page.headings.filter((heading) => words.every((word) => `${heading.text} ${text}`.toLowerCase().includes(word))) : [];
    if (words.length && !words.every((word) => text.includes(word)) && !found.length) continue;
    const top = page.section.split(' › ')[0] || 'Home';
    if (!groups.has(top)) groups.set(top, []);
    groups.get(top).push([page, found.slice(0, 4)]);
  }
  const link = (page, anchor, text, cls) => h('a', { href: '#', class: cls, 'data-help': page.path, 'data-anchor': anchor, 'aria-current': !anchor && page.path === current ? 'page' : null }, text);
  nav.replaceChildren(...(groups.size ? [...groups].map(([section, pages]) => {
    const holds = pages.some(([page]) => page.path === current);
    return h('details', { open: words.length > 0 || holds || groups.size === 1 }, h('summary', {}, section, h('small', {}, String(pages.length))),
      pages.map(([page, found]) => [
        link(page, '', [page.section.includes(' › ') && h('small', {}, page.section.split(' › ').slice(1).join(' › ') + ' · '), page.title], 'hv-page'),
        found.map((heading) => link(page, heading.anchor, `# ${heading.text}`, 'hv-heading'))]));
  }) : [h('p', { class: 'note' }, 'Nothing in the documentation matches.')]));
}

async function show(path, anchor = '', remember = true) {
  const index = await helpIndex();
  const article = view.querySelector('.hv-article');
  article.setAttribute('aria-busy', 'true');
  try {
    const page = await api(`help/page?path=${encodeURIComponent(path)}`);
    if (!view) return;
    if (remember && current && current !== path) trail.push(current);
    current = path;
    view.querySelector('.hv-back').disabled = !trail.length;
    view.querySelector('.hv-title').textContent = page.title;
    view.querySelector('.hv-site').href = page.url;
    article.replaceChildren(prepare(page.html, path));
    renderNav(index, view.querySelector('.hv-filter').value);
    const target = anchor && article.querySelector(`#${CSS.escape(anchor)}`);
    if (target) target.scrollIntoView(); else article.scrollTop = 0;
    view.querySelector('.hv-nav-list [aria-current="page"]')?.scrollIntoView({ block: 'nearest' });
  } catch (error) {
    article.replaceChildren(h('p', { class: 'note danger-text' }, error.message));
  }
  article.removeAttribute('aria-busy');
}

/** Open the documentation at *path* (a .md below docs/), at the heading *anchor*. */
export async function openHelp(path = 'index.md', anchor = '') {
  let index;
  try { index = await helpIndex(); } catch (error) { toast(`Help: ${error.message}`, true); return; }
  if (!index.available) { window.open(index.site || SITE, '_blank', 'noopener'); return; }
  if (!view) {
    opener = document.activeElement;
    const filter = h('input', { type: 'search', class: 'hv-filter', placeholder: 'Find a page or a heading…', 'aria-label': 'Find in the documentation', oninput: () => renderNav(index, filter.value) });
    view = h('div', { class: 'overlay', id: 'help-view', role: 'dialog', 'aria-modal': 'true', 'aria-label': 'Documentation', onmousedown: (e) => { if (e.target === view) close(); } },
      h('div', { class: 'overlay-box hv-box' },
        h('header', { class: 'overlay-head' },
          h('button', { type: 'button', class: 'hv-back', title: 'Back to the page before', disabled: true, onclick: () => { const before = trail.pop(); if (before) show(before, '', false); } }, '←'),
          h('b', { class: 'hv-title' }, 'Documentation'), h('span', { class: 'spacer' }),
          h('a', { class: 'hv-site button', target: '_blank', rel: 'noopener', href: index.site, title: 'This page on the documentation site, with its videos and its search' }, 'On the web ↗'),
          h('button', { type: 'button', title: 'Close (Esc)', onclick: close }, '✕')),
        h('div', { class: 'hv-main' },
          h('nav', { class: 'hv-nav', 'aria-label': 'Contents' }, filter, h('div', { class: 'hv-nav-list' })),
          h('article', { class: 'hv-article help-doc', tabindex: '0' }))));
    view.addEventListener('click', (e) => {
      const link = e.target.closest('a[data-help]');
      if (!link) return;
      e.preventDefault();
      show(link.dataset.help, link.dataset.anchor || '');
    });
    view.addEventListener('keydown', (e) => { if (e.key === 'Escape') { e.preventDefault(); close(); } });
    document.body.append(view);
  }
  await show(path, anchor);
  view?.querySelector('.hv-article').focus();
}

/** The documentation of the workspace that is open; the Lab's overview if it has no page. */
export async function helpForWorkspace() {
  try {
    const index = await helpIndex();
    return openHelp(pageOfWorkspace(index, document.body.dataset.workspace) || (index.pages.some((p) => p.path === 'lab/index.md') ? 'lab/index.md' : 'index.md'));
  } catch (error) { toast(`Help: ${error.message}`, true); }
}

function shortcuts() {
  const rows = [
    ['Ctrl+K', 'Search: functions, workspaces, documentation'], ['Ctrl+Shift+K', 'All workspaces, and which are in the bar'], ['Ctrl+Shift+O', 'This workspace in a window of its own (Shift+click on any tab)'],
    ['F1', 'Help for the workspace that is open'], ['Alt+1 … Alt+9, Alt+0', 'Switch workspace'],
    ['F5', 'Run'], ['F8', 'Check the design'], ['Ctrl+S', 'Save'], ['Esc', 'Close a window or a menu']];
  showModal('Keyboard shortcuts', h('table', { class: 'kv' }, rows.map(([keys, what]) => h('tr', {}, h('td', {}, h('kbd', {}, keys)), h('td', {}, what)))));
}

async function about() {
  let version = '';
  try { version = (await api('health')).version || ''; } catch { /* shown without */ }
  showModal('About embeddyn Lab', h('div', {},
    h('p', {}, h('b', {}, 'embeddyn'), version ? ` ${version}` : '', ': emulate, test and tune whole embedded systems: firmware, electronics and mechanics in one co-simulation.'),
    h('p', {}, h('a', { href: SITE, target: '_blank', rel: 'noopener' }, 'Documentation site ↗'), ' · ',
      h('a', { href: 'https://github.com/xsession/embeddyn', target: '_blank', rel: 'noopener' }, 'Source ↗'))));
}

// -- the menu ---------------------------------------------------------------------------------------------------------------
const ENTRIES = [
  ['This workspace', 'What the open workspace is for and how to use it', 'F1', () => helpForWorkspace()],
  ['Getting started', 'Install, the first simulation, the core ideas', '', () => openHelp('getting-started/index.md')],
  ['The Lab, workspace by workspace', 'Every workspace on one page each', '', () => openHelp('lab/index.md')],
  ['Tutorials', 'Step by step, from a DC motor to your own hardware', '', () => openHelp('tutorials/index.md')],
  ['How-to guides', 'One task each: a plant, a sensor, a board, a circuit', '', () => openHelp('guides/index.md')],
  ['Reference', 'Project file, command line, the Lab in full', '', () => openHelp('reference/index.md')],
  ['Glossary', 'The words used here', '', () => openHelp('getting-started/glossary.md')],
  null,
  ['Search…', 'Functions, workspaces and the documentation', 'Ctrl+K', () => document.dispatchEvent(new CustomEvent('lab-search'))],
  ['Keyboard shortcuts', '', '', shortcuts],
  ['Documentation on the web ↗', 'With videos and full-text search', '', () => window.open(SITE, '_blank', 'noopener')],
  ['About', '', '', about],
];

function bindMenu() {
  const picker = $('help-picker'), button = $('btn-help'), menu = $('help-menu');
  const setOpen = (open) => { picker.classList.toggle('open', open); button.setAttribute('aria-expanded', String(open)); };
  menu.replaceChildren(...ENTRIES.map((entry) => {
    if (!entry) return h('hr');
    const [name, hint, keys, run] = entry;
    return h('button', { type: 'button', role: 'menuitem', onclick: () => { setOpen(false); run(); } },
      h('span', {}, h('b', {}, name), hint && h('small', {}, hint)), keys && h('kbd', {}, keys));
  }));
  button.onclick = () => { setOpen(!picker.classList.contains('open')); if (picker.classList.contains('open')) menu.querySelector('button')?.focus(); };
  document.addEventListener('mousedown', (e) => { if (!picker.contains(e.target)) setOpen(false); });
  picker.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') { setOpen(false); button.focus(); }
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault();
      const items = [...menu.querySelectorAll('button')], at = items.indexOf(document.activeElement);
      items[(at + (e.key === 'ArrowDown' ? 1 : -1) + items.length) % items.length]?.focus();
    }
  });
}

bindMenu();
document.addEventListener('keydown', (e) => {
  if (e.key === 'F1' && !e.ctrlKey && !e.altKey && !e.metaKey) { e.preventDefault(); helpForWorkspace(); }
});
setTimeout(() => helpIndex().catch(() => {}), 2500);            // read ahead: the first search and the first page do not wait
