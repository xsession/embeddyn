// embeddyn Lab: a workspace in a window of its own, the windows collected again, and which Lab a window belongs to.
//
// Any workspace opens in its own window: Shift+click or the right mouse button on its button in the bar, the ⧉ button
// next to the workspace's name, the ⧉ of its card in "All workspaces", or the Windows menu. Such a window shows that one
// workspace and works on the project of the Lab window that opened it (the same project in memory, not a second copy).
// In the Lab window the workspace's place says where it went; "Collect all windows here" in the Windows menu closes the
// windows and the workspaces are back in the one window. A window can also be sent back by itself ("Back to the Lab
// window"), and closing the Lab window closes its windows.
//
// Several Labs can run side by side (each `embeddyn lab` takes a port of its own). Each has a number, a name and a
// colour (instances.py); every window carries them in its toolbar, its status bar and its title, so a workspace's
// window says which Lab is its parent. The Windows menu lists the other Labs that run.
import { api, detachedWs, emit, on, secondary, state, toast } from './store.js';
import { showWorkspace } from './studio.js';
import * as menu from './contextmenu.js';

const $ = (id) => document.getElementById(id);
const h = (tag, attrs = {}, ...children) => {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) if (k.startsWith('on')) node[k] = v; else if (v !== undefined && v !== null && v !== false) node.setAttribute(k, v === true ? '' : v);
  node.append(...children.flat(Infinity).filter((c) => c !== null && c !== undefined && c !== false));
  return node;
};
const bar = $('activity');
const nameOf = (ws) => ((bar.querySelector(`button[data-ws="${ws}"]`)?.title || ws).replace(/ \(Alt\+\d\)$/, '').split(':')[0]).trim();
const current = () => document.body.dataset.workspace;
const ICON = '<svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="4" y="8" width="12" height="12" rx="1.5"/><path d="M9 8V5.5A1.5 1.5 0 0 1 10.500 4H18.500A1.500 1.500 0 0 1 20 5.500V13.500A1.500 1.500 0 0 1 18.500 15H16"/></svg>';

// -- which Lab this is -------------------------------------------------------------------------------------------------
let lab = { name: 'Lab', number: 1, color: '', port: location.port, others: [] };
const chip = h('span', { id: 'lab-instance', class: 'lab-chip' });
document.querySelector('#toolbar .brand').after(chip);

function projectName() {
  const graph = state.graph;
  return graph ? graph.name : '';
}

function title() {
  const parts = [detachedWs ? nameOf(detachedWs) : null, projectName(), lab.number > 1 || lab.others.length || detachedWs ? `${lab.name} :${lab.port}` : null, 'embeddyn Lab'];
  const text = parts.filter(Boolean).join(' · ');
  if (document.title !== text && !document.body.dataset.labWindow) document.title = text;
}

function showLab() {
  const several = lab.number > 1 || lab.others.length > 0;
  document.body.style.setProperty('--lab-color', lab.color || 'var(--accent)');
  document.body.classList.toggle('lab-several', several);
  const where = `port ${lab.port}`;
  chip.replaceChildren(...[h('i', { 'aria-hidden': 'true' }), detachedWs ? h('small', {}, 'window of') : null, h('b', {}, lab.name), h('span', {}, `:${lab.port}`)].filter(Boolean));
  chip.title = detachedWs
    ? `This window shows the workspace "${nameOf(detachedWs)}" of the Lab "${lab.name}" (${where}). It works on that Lab's project.`
    : `This Lab is "${lab.name}" (${where})${lab.others.length ? `. Also running: ${lab.others.map((o) => `"${o.name}" on port ${o.port}`).join(', ')}` : ''}. Its windows carry this name and colour.`;
  const last = document.querySelector('#statusbar .sb-item:last-child');
  if (last) { last.textContent = `${lab.name} · ${lab.host || location.hostname}:${lab.port}`; last.title = chip.title; }
  title();
  renderMenu();
}

async function loadLab() {
  try { lab = { ...lab, ...(await api('instance')) }; showLab(); } catch { /* an older server: the Lab stays "Lab" */ }
}

// -- a workspace's own window: this is one -----------------------------------------------------------------------------
function asWindow() {
  document.body.dataset.labDetached = detachedWs;
  const back = h('button', { id: 'btn-dock', type: 'button', title: 'Close this window and show the workspace in the Lab window again',
    onclick: () => { try { window.opener.embeddynLab.windows.dock(detachedWs); } catch { /* the Lab window is gone */ } window.close(); } }, '⇤ Back to the Lab window');
  const toLab = h('button', { id: 'btn-to-lab', type: 'button', title: 'Bring the Lab window this one belongs to to the front',
    onclick: () => {
      try { window.opener.embeddynLab.windows.front(); } catch { return toast('The Lab window is closed.', true); }
      setTimeout(() => {              // some browsers do not let a page bring another window forward
        if (document.hasFocus()) { let name = ''; try { name = window.opener.document.title; } catch { /* gone */ } toast(`The browser keeps this window in front. The Lab window is "${name}".`); }
      }, 400);
    } }, 'Show the Lab window');
  document.addEventListener('workspace-detach', (e) => { try { window.opener.embeddynLab.windows.detach(e.detail); } catch { toast('The Lab window is closed.', true); } });
  chip.after(toLab, back);
  try { window.opener.embeddynLab.windows.opened(detachedWs, window); } catch { /* shown without its Lab window */ }
  setInterval(() => { if (!window.opener || window.opener.closed) window.close(); }, 1500);      // the Lab window closes its windows; this is for a crash
}

// -- the Lab window: its workspaces' windows --------------------------------------------------------------------------
const open = new Map();                                         // workspace -> its window
const away = h('div', { id: 'ws-away', class: 'hidden' });
const stale = new Set();                                        // framed workspaces that were worked on in a window
const page = Math.random().toString(36).slice(2, 8);           // two Lab windows of one Lab must not share window names
let detachButton = null, menuBox = null;

/** The workspace's window is gone. A framed tool still shows here what it showed before it went: say so, and let the
    user reload it (not by itself: the frame may hold work that was not saved when the window was opened). */
function gone(ws) {
  open.delete(ws);
  if ([...(document.getElementById(`ws-${ws}`)?.querySelectorAll('iframe') || [])].some((frame) => frame.getAttribute('src') && frame.getAttribute('src') !== 'about:blank')) stale.add(ws);
}

function alive(ws) {
  const popup = open.get(ws);
  if (popup && popup.closed) gone(ws);
  return open.has(ws);
}

function reloadFrames(ws) {
  stale.delete(ws);
  for (const frame of document.getElementById(`ws-${ws}`)?.querySelectorAll('iframe') || []) {
    const src = frame.getAttribute('src');
    if (src && src !== 'about:blank') frame.setAttribute('src', src);
  }
  refresh();
}

function front(ws) {
  const popup = open.get(ws);
  try { popup?.focus(); } catch { /* closed meanwhile */ }
}

export function detach(ws = current()) {
  if (detachedWs) { try { window.opener.embeddynLab.windows.detach(ws); } catch { /* the Lab window is gone */ } return; }
  if (!bar.querySelector(`button[data-ws="${ws}"]`)) return;
  if (alive(ws)) return front(ws);
  const url = new URL(location.pathname, location.origin);
  url.searchParams.set('detach', ws);
  const popup = window.open(url.href, `embeddyn-lab-${location.port}-${page}-${ws}`, `popup,width=${Math.min(1400, screen.availWidth - 80)},height=${Math.min(900, screen.availHeight - 80)}`);
  if (!popup) return toast('Allow pop-ups for the Lab to open workspaces in their own windows.', true);
  open.set(ws, popup);
  stale.delete(ws);
  refresh();
}

/** Close a workspace's window; the workspace is in the Lab window again. */
export function bringBack(ws, show = true) {
  const popup = open.get(ws);
  if (open.has(ws)) gone(ws);
  try { if (popup && !popup.closed) popup.close(); } catch { /* closed meanwhile */ }
  if (show || current() === ws) showWorkspace(ws);            // shown again: the workspace reads its data anew
  refresh();
}

/** Every window closed: all workspaces (and the Design views) are in this one window again. */
export function collect() {
  const count = [...open.keys()].filter(alive).length;
  for (const ws of [...open.keys()]) bringBack(ws, false);
  emit('collect-windows');                                      // the Design views' windows (app.js)
  refresh();
  window.focus();
  toast(count ? `${count} window${count === 1 ? '' : 's'} collected into this one` : 'All windows of this Lab are closed');
}

const note = h('div', { id: 'ws-stale', class: 'hidden', role: 'status' });
function refresh() {
  if (detachedWs) return;
  for (const ws of [...open.keys()]) alive(ws);
  for (const button of bar.querySelectorAll('button[data-ws]')) button.classList.toggle('act-away', open.has(button.dataset.ws));
  const ws = current(), isAway = open.has(ws);
  away.classList.toggle('hidden', !isAway);
  if (isAway) {
    away.replaceChildren(h('div', { class: 'ws-away-box' },
      h('b', {}, `${nameOf(ws)} is open in a window of its own`),
      h('p', {}, 'It works on this Lab’s project there. Bring it back, or collect every window, from here or from the Windows menu.'),
      h('div', {},
        h('button', { type: 'button', class: 'primary', onclick: () => front(ws) }, 'Show that window'),
        h('button', { type: 'button', onclick: () => bringBack(ws) }, 'Bring it back here'),
        open.size > 1 ? h('button', { type: 'button', onclick: collect }, `Collect all ${open.size} windows here`) : null)));
  }
  const old = !isAway && stale.has(ws);
  note.classList.toggle('hidden', !old);
  if (old) {
    note.replaceChildren(h('span', {}, `${nameOf(ws)} was open in a window of its own. This view is from before: reload it to see what was done there.`),
      h('button', { type: 'button', class: 'primary', onclick: () => reloadFrames(ws) }, 'Reload'),
      h('button', { type: 'button', title: 'Keep this view as it is', onclick: () => { stale.delete(ws); refresh(); } }, '✕'));
  }
  if (detachButton) {
    detachButton.title = isAway ? `${nameOf(ws)} is in a window of its own: show it` : `Open ${nameOf(ws)} in a window of its own (also: Shift+click its button in the bar)`;
    detachButton.setAttribute('aria-pressed', String(isAway));
  }
  renderMenu();
}

function renderMenu() {
  if (!menuBox) return;
  const close = () => { $('window-picker').classList.remove('open'); $('btn-windows').setAttribute('aria-expanded', 'false'); };
  const item = (label, work, attrs = {}) => h('button', { type: 'button', ...attrs, onclick: () => { close(); work(); } }, label);
  const ws = current();
  const windows = [...open.keys()].filter(alive);
  menuBox.replaceChildren(...[
    h('hr'),
    h('div', { class: 'menu-head' }, 'Workspaces'),
    item(`${nameOf(ws)} in a window of its own`, () => detach(ws), { 'data-lab-win': 'detach' }),
    ...windows.map((w) => h('div', { class: 'menu-row' }, item(`▸ ${nameOf(w)}`, () => front(w), { title: 'Show this window' }), item('bring back', () => bringBack(w), { title: 'Close the window and show the workspace here' }))),
    item(windows.length ? `Collect all windows here (${windows.length})` : 'Collect all windows here', collect, { 'data-lab-win': 'collect', title: 'Close every window of this Lab: its workspaces and the Design views are in this one window again' }),
    h('hr'),
    h('div', { class: 'menu-head' }, 'Labs running'),
    h('div', { class: 'menu-lab' }, h('i', { style: `background:${lab.color || 'var(--accent)'}` }), h('b', {}, lab.name), h('span', {}, `:${lab.port} · this one`)),
    ...lab.others.map((o) => h('a', { class: 'menu-lab', href: `${location.protocol}//${location.hostname}:${o.port}/`, target: `embeddyn-lab-${o.port}`, rel: 'noopener', title: o.project || 'no project file open', onclick: close },
      h('i', { style: `background:${o.color}` }), h('b', {}, o.name), h('span', {}, `:${o.port}${o.project ? ` · ${o.project.split(/[\\/]/).pop()}` : ''}`))),
    lab.others.length ? null : h('div', { class: 'menu-note' }, 'Start another with `embeddyn lab`: it takes a port, a name and a colour of its own.')].filter(Boolean));
}

function asLab() {
  window.embeddynLab.windows = {
    opened(ws, popup) { open.set(ws, popup); stale.delete(ws); refresh(); },
    dock(ws) { if (open.has(ws)) gone(ws); showWorkspace(ws); refresh(); window.focus(); },
    show(ws) { if (alive(ws)) front(ws); else { showWorkspace(ws); window.focus(); } },
    detach,
    front() { window.focus(); },
  };
  document.getElementById('workspaces').append(away, note);
  detachButton = h('button', { id: 'btn-detach', type: 'button', onclick: () => detach() });
  detachButton.innerHTML = ICON;
  $('ws-title').after(detachButton);
  menuBox = h('div', { id: 'window-menu-lab' });
  $('window-menu').append(menuBox);
  $('btn-windows').addEventListener('click', loadLab);          // the list of Labs is read when the menu opens

  // the bar: Shift+click and the middle button open the workspace in a window; the right button asks
  bar.addEventListener('click', (e) => {
    const button = e.target.closest?.('button[data-ws]');
    if (button && e.shiftKey) { e.preventDefault(); e.stopImmediatePropagation(); detach(button.dataset.ws); }
  }, true);
  bar.addEventListener('auxclick', (e) => {
    const button = e.target.closest?.('button[data-ws]');
    if (button && e.button === 1) { e.preventDefault(); detach(button.dataset.ws); }
  });
  bar.addEventListener('contextmenu', (e) => {
    const button = e.target.closest?.('button[data-ws]');
    if (!button) return;
    e.preventDefault();
    const ws = button.dataset.ws, there = alive(ws);
    menu.open(e.clientX, e.clientY, [nameOf(ws),
      there ? { label: 'Show its window', work: () => front(ws) } : { label: 'Open in a window of its own', keys: 'Shift+click', work: () => detach(ws) },
      there ? { label: 'Bring it back here', work: () => bringBack(ws) } : { label: 'Open here', work: () => showWorkspace(ws) },
      null,
      { label: 'Collect all windows here', off: ![...open.keys()].some(alive), work: collect }], button);
  });
  document.addEventListener('workspace-detach', (e) => detach(e.detail));       // "All workspaces" and the search
  document.addEventListener('workspace', refresh);              // a workspace that is away shows where it is; its window is not pushed forward
  document.addEventListener('keydown', (e) => {
    if ((e.ctrlKey || e.metaKey) && e.shiftKey && e.key.toLowerCase() === 'o') { e.preventDefault(); detach(); }
  });
  setInterval(() => {                                            // a window closed by its ✕
    const closed = [...open.keys()].filter((ws) => !alive(ws));
    if (!closed.length) return;
    if (closed.includes(current())) showWorkspace(current());
    refresh();
  }, 700);
  window.addEventListener('pagehide', () => { for (const popup of open.values()) { try { popup.close(); } catch { /* gone */ } } open.clear(); });

  // the other Labs' lists name this Lab's project
  let told = null;
  const tell = () => {
    const project = state.graph?.path || state.graph?.name || '';
    if (project === told) return;
    told = project;
    api('instance/project', { project }).catch(() => {});
  };
  on('graph-loaded', tell);
  on('graph-changed', tell);
  tell();
  setInterval(loadLab, 20000);                                   // a Lab that started or stopped meanwhile
}

if (detachedWs) asWindow(); else if (!secondary) asLab();        // a Design view's window is neither
on('graph-loaded', title);
on('graph-changed', title);
new MutationObserver(title).observe(document.querySelector('title'), { childList: true });
showLab();
loadLab();
refresh();
