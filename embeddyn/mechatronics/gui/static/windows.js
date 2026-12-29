// embeddyn Lab: a workspace in a window of its own, the windows collected again, and which Lab a window belongs to.
//
// Any workspace opens in its own window: Shift+click or the right mouse button on its button in the bar, the ⧉ button
// next to the workspace's name, the ⧉ of its card in "All workspaces", or the Windows menu. Such a window shows that one
// workspace and works on the project of the Lab window that opened it (the same project in memory, not a second copy).
// In the Lab window the workspace's place says where it went; "Collect all windows here" in the Windows menu closes the
// windows and the workspaces are back in the one window. A window can also be sent back by itself ("Back to the Lab
// window"). What was typed into a workspace's fields goes along, to the window and back. When the Lab window is loaded
// again its windows stay and join it; when it is closed they stay too, and one of them carries on as the Lab window
// while a Lab window takes the others over.
//
// Several Labs can run side by side (each `embeddyn lab` takes a port of its own). Each has a number, a name and a
// colour (instances.py); every window carries them in its toolbar, its status bar and its title, so a workspace's
// window says which Lab is its parent. The Windows menu lists the other Labs that run.
import { askSure } from './browse.js';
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

const channel = 'BroadcastChannel' in window ? new BroadcastChannel('embeddyn-lab-windows') : null;      // the windows of this Lab (one origin)
const detachUrl = (ws) => { const url = new URL(location.pathname, location.origin); url.searchParams.set('detach', ws); return url.href; };

// -- what is typed into a workspace goes along with it ---------------------------------------------------------------
// The project is shared by the windows; what a workspace holds in its fields is not. So the fields' values are taken
// from the window the workspace leaves and set in the one it arrives in, as if typed there (input and change events).
const SKIP = new Set(['file', 'password', 'button', 'submit', 'reset', 'image', 'hidden']);
const fieldsOf = (ws) => ws === 'design' ? [] : [...(document.getElementById(`ws-${ws}`)?.querySelectorAll('input, select, textarea') || [])].filter((el) => !SKIP.has(el.type));
function takeFields(ws) {
  return JSON.stringify(fieldsOf(ws).map((el, index) => [el.id ? `#${el.id}` : `@${index}`, el.tagName + (el.type || '') + (el.name || ''),
    el.type === 'checkbox' || el.type === 'radio' ? el.checked : el.multiple ? [...el.selectedOptions].map((o) => o.value) : el.value]));
}
function giveFields(ws, json, tries = 16) {
  let list;
  try { list = JSON.parse(json || '[]'); } catch { return; }
  const all = fieldsOf(ws), later = [];
  for (const [key, kind, value] of list) {
    const el = key.startsWith('#') ? document.getElementById(key.slice(1)) : all[Number(key.slice(1))];
    if (!el || el.tagName + (el.type || '') + (el.name || '') !== kind) { if (key.startsWith('#')) later.push([key, kind, value]); continue; }
    if (typeof value === 'boolean') { if (el.checked === value) continue; el.checked = value; }
    else if (Array.isArray(value)) { let changed = false; for (const o of el.options) { const on = value.includes(o.value); if (o.selected !== on) { o.selected = on; changed = true; } } if (!changed) continue; }
    else {
      if (el.value === value) continue;
      if (el.tagName === 'SELECT' && ![...el.options].some((o) => o.value === value)) { later.push([key, kind, value]); continue; }    // its list is still loading
      el.value = value;
    }
    el.dispatchEvent(new Event('input', { bubbles: true }));
    el.dispatchEvent(new Event('change', { bubbles: true }));
  }
  if (later.length && tries > 0) setTimeout(() => giveFields(ws, JSON.stringify(later), tries - 1), 300);
}

// -- which Lab this is -------------------------------------------------------------------------------------------------
let pagesAt;                                                    // when the pages were changed that this window shows
let lab = { name: 'Lab', number: 1, color: '', port: location.port, others: [] };
const chip = h('span', { id: 'lab-instance', class: 'lab-chip' });
document.querySelector('#toolbar .brand').after(chip);

function projectName() {
  const graph = state.graph;
  return graph ? graph.name : '';
}

let blink = 0;
function title() {
  const parts = [blink % 2 ? '◉ HERE ◉' : null, detachedWs ? nameOf(detachedWs) : null, projectName(), lab.number > 1 || lab.others.length || detachedWs ? `${lab.name} :${lab.port}` : null, 'embeddyn Lab'];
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
  renderNotes();
}

/** The browser did not bring this window forward: its title blinks, to be found among the windows and tabs. */
function attention() {
  if (blink) return;
  const timer = setInterval(() => { blink += 1; if (blink > 12) { blink = 0; clearInterval(timer); } title(); }, 450);
}
/** After asking for `target` (a window) to come forward: when this one still has the focus, the other one blinks. */
function orBlink(target, call) {
  setTimeout(() => {
    if (!document.hasFocus()) return;
    try { call(); } catch { return; }
    toast('The browser keeps this window in front. The other window\'s title is blinking: ◉ HERE ◉');
  }, 450);
}

let gone_ = false;
/** No answer from the Lab: said above everything, an open window too, and looked for every second until it is back. */
async function lost() {
  if (gone_) return;
  try { if ((await fetch('/api/health')).ok) return; } catch { /* gone indeed */ }
  if (gone_) return;
  gone_ = true;
  const note = h('div', { id: 'lab-gone', class: 'ws-note ws-old', role: 'alert' }, h('span', {}, h('b', {}, 'The Lab does not answer. '), 'Its program was closed or has stopped, so nothing can be read or saved. Start it again and leave this page open: it carries on by itself, with your project.'));
  document.body.append(note);
  for (;;) {
    await new Promise((r) => setTimeout(r, 1000));
    try { if ((await fetch('/api/health')).ok) break; } catch { /* not yet */ }
  }
  gone_ = false; note.remove();
  toast('The Lab is back');
  document.dispatchEvent(new CustomEvent('lab-back'));
  loadLab();
}
document.addEventListener('lab-gone', lost);

let arrived = [];
/** A board was made or changed outside this page (the pin configurator in its own window, another Lab): the library has it. */
async function newBoards() {
  const had = new Set(state.parts.map((p) => p.id)), { parts } = await api('state');
  state.parts = parts;
  document.dispatchEvent(new CustomEvent('parts-changed'));
  const fresh = parts.filter((p) => !had.has(p.id));
  arrived = fresh.filter((p) => p.board_file);                    // offered for the schematic (renderNotes)
  if (arrived.length) renderNotes(); else if (fresh.length) toast(`New in the library: ${fresh.map((p) => p.name).join(', ')}`);
}

const KEPT_PROJECT = 'embeddynLabKeptProject';                  // read by app.js when the page loads
/** The same page, new, with the project as it was. */
async function loadAgain() {
  try { if (state.graph) sessionStorage.setItem(KEPT_PROJECT, JSON.stringify({ graph: state.graph, dirty: state.dirty })); } catch { if (state.dirty) return toast('The project is too large to keep: save it first', true); }
  state.dirty = false; location.reload();
}
/** The Lab's program starts again on the same port; the page waits, loads, and has the project as it was, unsaved changes too. */
async function restart() {
  if (['running', 'paused', 'starting'].includes(state.session?.status) && !await askSure('A run is going on. Start the Lab again and end it?', { ok: 'Start again' })) return;
  try { if (state.graph) sessionStorage.setItem(KEPT_PROJECT, JSON.stringify({ graph: state.graph, dirty: state.dirty })); } catch { if (state.dirty) return toast('The project is too large to keep over the restart: save it first', true); }
  try { await api('restart', {}); } catch (error) { sessionStorage.removeItem(KEPT_PROJECT); return toast(error.message, true); }
  state.dirty = false;                                         // the browser need not ask: it is kept
  const cover = h('div', { id: 'lab-veil' }, h('div', { class: 'ws-away-box' }, h('b', {}, 'The Lab starts again'), h('p', {}, 'This page comes back by itself, with your project.')));
  document.body.append(cover);
  const began = Date.now();
  await new Promise((r) => setTimeout(r, 1500));
  for (;;) {
    try { const r = await fetch('/api/instance'); if (r.ok && (await r.json()).outdated === false) return location.reload(); } catch { /* not there yet */ }
    if (Date.now() - began > 90000) { cover.querySelector('p').textContent = 'It does not answer. Close the Lab and open it; your project is kept in this window until then.'; return; }
    await new Promise((r) => setTimeout(r, 500));
  }
}

async function loadLab() {
  try { const before = lab.boards; lab = { ...lab, outdated: undefined, ...(await api('instance')), asked: true }; showLab(); if (before !== undefined && lab.boards !== before) await newBoards(); } catch { /* an older server: the Lab stays "Lab" */ }
}

// -- a workspace's own window: this is one -----------------------------------------------------------------------------
const KEPT = 'embeddynLabWindowFields';
// A browser lets windows reach each other only when one opened the other (or the same window opened both). So a window
// left by a closed Lab window can be taken over by another such window that carries on as the Lab, not by a Lab opened
// anew in a tab of its own: that one can only close them (and gets what was typed in them).
const KIN = 'embeddynLabKin';
function veil(text, ...buttons) {
  let box = $('lab-veil');
  if (!box) { box = h('div', { id: 'lab-veil' }); document.body.append(box); }
  box.replaceChildren(h('div', { class: 'ws-away-box' }, h('b', {}, text[0]), h('p', {}, text[1]), h('div', {}, buttons)));
}

function asWindow() {
  const ws = detachedWs, mine = window.embeddynLab;             // the Lab window's shared object, as it was when this window loaded
  document.body.dataset.labDetached = ws;
  window.labFields = () => takeFields(ws);
  window.labAttention = attention;
  const hooks = () => window.opener.embeddynLab.windows;
  const back = h('button', { id: 'btn-dock', type: 'button', title: 'Close this window and show the workspace in the Lab window again',
    onclick: () => { try { hooks().dock(ws, takeFields(ws)); } catch { /* the Lab window is gone */ } window.close(); } }, '⇤ Back to the Lab window');
  const toLab = h('button', { id: 'btn-to-lab', type: 'button', title: 'Bring the Lab window this one belongs to to the front',
    onclick: () => {
      try {
        const parent = window.opener;
        hooks().front();
        if (parent.name) window.open('', parent.name)?.focus();    // a window found by its name comes forward where focus() alone does not
        orBlink(parent, () => hooks().attention());
      } catch { toast('The Lab window is closed.', true); }
    } }, 'Show the Lab window');
  chip.after(toLab, back);
  document.addEventListener('workspace-detach', (e) => { try { hooks().detach(e.detail); } catch { toast('The Lab window is closed.', true); } });
  try { hooks().opened(ws, window); } catch { /* shown without its Lab window */ }

  // what was typed in the Lab window's copy of the workspace (or here, before this window loaded again) is here too
  setTimeout(() => {
    let kept = sessionStorage.getItem(KEPT);
    sessionStorage.removeItem(KEPT);
    try { kept = kept || hooks().fields(ws); } catch { /* none */ }
    giveFields(ws, kept);
  }, 700);
  window.addEventListener('pagehide', () => { try { hooks().leaving(ws, takeFields(ws)); } catch { /* the Lab window is gone */ } });

  // the Lab window: still there, loaded again, or closed
  let missed = 0, away = 0, orphan = false;
  const watch = setInterval(() => {
    let now = null, dead = false;
    try { const parent = window.opener; if (!parent || parent.closed) dead = true; else now = parent.embeddynLab; } catch { dead = true; }
    if (dead) { if (++missed >= 3) orphaned(); return; }
    missed = 0;
    if (now === mine) { away = 0; return; }
    veil(['The Lab window is loading again', 'This window joins it as soon as it is there.']);
    if (now?.windows) { sessionStorage.setItem(KEPT, takeFields(ws)); clearInterval(watch); location.reload(); }
    else if (++away > 40) orphaned();                             // it went to another page
  }, 400);
  function orphaned() {
    if (orphan) return;
    orphan = true;
    clearInterval(watch);
    veil(['The Lab window was closed', `${nameOf(ws)} was working on its project. Carry on here as the Lab window: the project opens as it was last saved, and the other windows that are left can join this one.`],
      h('button', { type: 'button', class: 'primary', onclick: () => { sessionStorage.setItem(KIN, '1'); const url = new URL(location.pathname, location.origin); url.searchParams.set('ws', ws); location.href = url.href; } }, 'Carry on here as the Lab window'),
      h('button', { type: 'button', onclick: () => window.close() }, 'Close this window'));
    if (!window.name) window.name = `embeddyn-lab-${location.port}-orphan-${Math.random().toString(36).slice(2, 8)}`;
    const say = () => channel?.postMessage({ type: 'orphan', ws, name: window.name });
    say();
    setInterval(say, 2000);
    channel?.addEventListener('message', (e) => {
      if (e.data?.type === 'who') say();
      if (e.data?.type === 'close-orphans') { channel.postMessage({ type: 'orphan-fields', ws, fields: takeFields(ws) }); window.close(); }     // what was typed here goes to the Lab window
    });
  }
}

// -- the Lab window: its workspaces' windows --------------------------------------------------------------------------
const open = new Map();                                         // workspace -> its window
const away = h('div', { id: 'ws-away', class: 'hidden' });
const stale = new Set();                                        // framed workspaces that were worked on in a window
const left = new Map();                                         // workspace -> the fields of its window, as it closed
const orphans = new Map();                                      // window name -> {ws, seen}: windows of a Lab window that was closed
const hushed = new Set(JSON.parse(sessionStorage.getItem('embeddynLabHushed') || '[]'));       // notes the user closed
const page = Math.random().toString(36).slice(2, 8);           // two Lab windows of one Lab must not share window names
let detachButton = null, menuBox = null;

/** The workspace's window is gone. A framed tool still shows here what it showed before it went: say so, and let the
    user reload it (not by itself: the frame may hold work that was not saved when the window was opened). */
function gone(ws) {
  const popup = open.get(ws);
  let fields = left.get(ws);
  try { if (popup && !popup.closed && popup.labFields) fields = popup.labFields(); } catch { /* closed meanwhile */ }
  left.delete(ws);
  if (fields) giveFields(ws, fields);                           // what was typed there is typed here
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
  try { popup?.focus(); orBlink(popup, () => popup.labAttention()); } catch { /* closed meanwhile */ }
}

export function detach(ws = current()) {
  if (detachedWs) { try { window.opener.embeddynLab.windows.detach(ws); } catch { /* the Lab window is gone */ } return; }
  if (!bar.querySelector(`button[data-ws="${ws}"]`)) return;
  if (alive(ws)) return front(ws);
  const popup = window.open(detachUrl(ws), `embeddyn-lab-${location.port}-${page}-${ws}`, `popup,width=${Math.min(1400, screen.availWidth - 80)},height=${Math.min(900, screen.availHeight - 80)}`);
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
const notes = h('div', { id: 'ws-notes' });
const HARDWARE = { probe: 'a debug probe', loader: 'a programming cable', bench: 'the instruments and the board on the bench', sdr: 'a radio' };

/** What the other Labs mean for this window: the same project open twice, hardware that only one can use, and windows
    left by a Lab window that was closed. Each note can be closed; it stays closed for this window. */
function renderNotes() {
  const hush = (key) => { hushed.add(key); sessionStorage.setItem('embeddynLabHushed', JSON.stringify([...hushed])); renderNotes(); };
  const line = (key, text, ...buttons) => hushed.has(key) ? null : h('div', { class: 'ws-note', role: 'status' }, h('span', {}, text), buttons,
    h('button', { type: 'button', title: 'Close this note', onclick: () => hush(key) }, '✕'));
  const ws = current(), project = state.graph?.path || '';
  const same = project ? lab.others.filter((o) => o.project === project) : [];
  const now = Date.now();
  for (const [name, o] of orphans) if (now - o.seen > 6000) orphans.delete(name);
  const lost = detachedWs ? [] : [...orphans];
  pagesAt ??= lab.pages; const stalePage = lab.pages !== undefined && lab.pages !== pagesAt;
  const old = lab.asked && lab.outdated !== false;             // undefined: so old that it does not know the question
  notes.replaceChildren(...[
    detachedWs ? null : note,
    old && !detachedWs ? h('div', { class: 'ws-note ws-old', role: 'alert' }, h('span', {}, h('b', {}, 'This Lab still runs the program from before its update. '), lab.can_restart ? 'What is new does not work until it starts again. Your project stays open.' : 'What is new does not work until you close it and open it again. Save your project first.'),
      lab.can_restart ? h('button', { type: 'button', class: 'primary', id: 'lab-restart', onclick: restart }, 'Start it again now') : null) : null,
    stalePage && !old && !detachedWs ? h('div', { class: 'ws-note ws-old', role: 'alert' }, h('span', {}, h('b', {}, 'This page is from before the last update. '), 'What is new is missing until it loads again. Your project stays open.'),
      h('button', { type: 'button', class: 'primary', onclick: loadAgain }, 'Load it again now')) : null,
    ...(detachedWs ? [] : arrived.map((p) => h('div', { class: 'ws-note', role: 'status' }, h('span', {}, `The board ${p.name} was made in the pin configurator.`),
      h('button', { type: 'button', class: 'primary', onclick: async () => { arrived = arrived.filter((q) => q !== p); renderNotes(); showWorkspace('design'); try { const { place } = await import('./boardbuilder.js'); await place(p.id); } catch (error) { toast(error.message, true); } } }, 'Put it on the schematic'),
      h('button', { type: 'button', title: 'Leave it in the library', onclick: () => { arrived = arrived.filter((q) => q !== p); renderNotes(); } }, '✕')))),
    lost.length ? h('div', { class: 'ws-note', role: 'status' },
      h('span', {}, `${lost.length === 1 ? 'A window' : `${lost.length} windows`} of a Lab window that was closed ${lost.length === 1 ? 'is' : 'are'} still open: ${lost.map(([, o]) => nameOf(o.ws)).join(', ')}.`),
      sessionStorage.getItem(KIN) ? h('button', { type: 'button', class: 'primary', title: 'They become windows of this Lab window', onclick: () => {
        for (const [name, o] of lost) { const popup = window.open(detachUrl(o.ws), name); if (popup) { open.set(o.ws, popup); stale.delete(o.ws); } }
        orphans.clear(); refresh();
      } }, 'Take them over') : h('small', {}, 'They cannot join a Lab opened anew.'),
      h('button', { type: 'button', title: 'What was typed in them is set in this window', onclick: () => { channel?.postMessage({ type: 'close-orphans' }); orphans.clear(); refresh(); } }, 'Close them')) : null,
    ...same.map((o) => line(`same:${project}:${o.port}`, `This project is also open in the Lab "${o.name}" (:${o.port}). Work on it in one of them: the Lab that saves second is asked before it writes over the other's file.`)),
    HARDWARE[ws] && lab.others.length ? line(`hw:${ws}`, `${lab.others.length === 1 ? `The Lab "${lab.others[0].name}" runs` : `${lab.others.length} other Labs run`} too. ${HARDWARE[ws][0].toUpperCase()}${HARDWARE[ws].slice(1)} can be used by one Lab at a time: use it here or there, not in both.`) : null,
  ].filter(Boolean));
}
function refresh() {
  renderNotes();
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
    dock(ws, fields) { if (fields) left.set(ws, fields); if (open.has(ws)) gone(ws); showWorkspace(ws); refresh(); window.focus(); },
    fields(ws) { const kept = left.get(ws); left.delete(ws); return kept || takeFields(ws); },     // for a window that opens (or loads again): what is typed
    leaving(ws, fields) { left.set(ws, fields); },                // from a window that closes: what was typed there
    attention,
    show(ws) { if (alive(ws)) front(ws); else { showWorkspace(ws); window.focus(); } },
    detach,
    front() { window.focus(); },
  };
  if (!window.name) window.name = `embeddyn-lab-${location.port}-${page}`;      // its windows find it by this name
  document.getElementById('workspaces').append(away);
  channel?.addEventListener('message', (e) => {
    if (e.data?.type === 'orphan-fields') return giveFields(String(e.data.ws), e.data.fields);
    if (e.data?.type !== 'orphan' || typeof e.data.name !== 'string') return;
    const fresh = !orphans.has(e.data.name);
    orphans.set(e.data.name, { ws: String(e.data.ws), seen: Date.now() });
    if (fresh) renderNotes();
  });
  channel?.postMessage({ type: 'who' });
  setInterval(() => { if (orphans.size) renderNotes(); }, 3000);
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
  // The windows are not closed with this one: when it loads again they join it, when it is closed they say so (asWindow).

  // the other Labs' lists name this Lab's project
  let told = null;
  const tell = () => {
    const project = state.graph?.path || state.graph?.name || '';
    if (project === told) return;
    told = project;
    api('instance/project', { project }).catch(() => {});
  };
  on('graph-loaded', () => { tell(); setTimeout(loadLab, 300); });      // and whether another Lab has this project open
  on('graph-changed', tell);
  tell();
  window.addEventListener('focus', loadLab);
  setInterval(loadLab, 20000);                                   // a Lab that started or stopped meanwhile
}

if (detachedWs) asWindow(); else if (!secondary) asLab();        // a Design view's window is neither
document.getElementById('workspaces').append(notes);
document.addEventListener('workspace', renderNotes);
on('graph-loaded', title);
on('graph-changed', title);
new MutationObserver(title).observe(document.querySelector('title'), { childList: true });
showLab();
loadLab();
refresh();
