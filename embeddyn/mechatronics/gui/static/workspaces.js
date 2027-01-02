// embeddyn Lab: the workspaces in groups, and the choice of which of them are in the activity bar.
//
// The bar orders its buttons by the kind of work (project, firmware, run and debug, FPGA, electronics and mechanics, test)
// with a small caption above each group. "All workspaces" (the grid button, Ctrl+Shift+K) shows every workspace with its
// name and what it is for, and lets one take those out of the bar that today's work does not need: one by one, or by a
// kind of work ("Firmware", "FPGA", …). A workspace that is not in the bar is still there: it opens from that window and
// from the search, and its button shows for as long as it is open.
import { showWorkspace } from './studio.js';

const KEY = 'embeddynLabHiddenWorkspaces';
/** id, name, caption in the bar, what it is for, its workspaces in order */
export const GROUPS = [
  ['project', 'Project', 'PROJ', 'Draw the system, run it, and describe the parts it is made of', ['design', 'catalog', 'builder']],
  ['firmware', 'Firmware', 'FW', 'What runs on the chip: pins and clocks, state machines, screens, lights, control loops', ['pins', 'states', 'uidesign', 'leds', 'control', 'firmware']],
  ['run', 'Run and debug', 'RUN', 'Run the firmware emulated or on the board, and watch what it does', ['emulation', 'monitor', 'performance', 'power', 'realparts', 'hall', 'drone', 'disc', 'floppy', 'probe', 'logs']],
  ['fpga', 'FPGA', 'FPGA', 'Logic: design, simulate, debug, build and program it', ['hdl', 'fpgadebug', 'loader']],
  ['hardware', 'Electronics and mechanics', 'HW', 'Wiring, the enclosure and its physics, antennas and EMC', ['harness', 'mechanical', 'fan', 'cryo', 'rf', 'gears', 'watch', 'laser', 'slicer']],
  ['test', 'Test and measure', 'TEST', 'The real board on the bench, the radio spectrum, and this computer', ['bench', 'sdr', 'computer']],
  ['plugins', 'Plugins', 'PLUG', 'Workspaces that plugins add', [...document.querySelectorAll('#activity [data-ws^="plugin-"]')].map((button) => button.dataset.ws)],
];
/** Kinds of work, and the workspaces each needs in the bar. */
export const PRESETS = [
  ['Everything', null],
  ['Firmware', ['design', 'pins', 'states', 'control', 'emulation', 'monitor', 'performance', 'power', 'realparts', 'probe', 'firmware', 'logs']],
  ['FPGA', ['design', 'hdl', 'fpgadebug', 'loader', 'emulation', 'monitor', 'logs']],
  ['Electronics', ['design', 'catalog', 'builder', 'pins', 'harness', 'power', 'rf', 'bench', 'sdr']],
  ['Control and mechanics', ['design', 'control', 'mechanical', 'gears', 'watch', 'laser', 'slicer', 'fan', 'cryo', 'emulation', 'monitor', 'power', 'realparts', 'hall', 'drone', 'disc', 'floppy']],
  ['HMI and lights', ['design', 'uidesign', 'leds', 'states', 'pins', 'emulation']],
  ['Test bench', ['design', 'realparts', 'bench', 'sdr', 'probe', 'loader', 'monitor', 'computer', 'logs']],
];
// what a workspace is for, where its button's tooltip is only its name
const ABOUT = {
  design: 'the system as a schematic: parts, wires and firmware; run it, look at the results, compare runs',
  catalog: 'the parts, boards and models that can be placed in a design',
  builder: 'Add component: ready parts, and an editor for every kind of part of your own',
  logs: 'what the Lab and its tools wrote: runs, builds, errors',
  rf: 'design a filter, a match or an amplifier; analyse an antenna or a noise spectrum against EMC limits',
  settings: 'tool paths, the look of the Lab, shortcuts',
};
const ALWAYS = ['design', 'settings'];                          // these stay in the bar whatever is chosen

const bar = document.getElementById('activity');
const h = (tag, attrs = {}, ...children) => {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) if (k.startsWith('on')) node[k] = v; else if (v !== undefined && v !== null && v !== false) node.setAttribute(k, v === true ? '' : v);
  node.append(...children.flat(Infinity).filter((c) => c !== null && c !== undefined && c !== false));
  return node;
};
const buttonOf = (ws) => bar.querySelector(`button[data-ws="${ws}"]`);

function hidden() {
  try { const kept = JSON.parse(localStorage.getItem(KEY) || '[]'); return new Set(Array.isArray(kept) ? kept.filter((ws) => !ALWAYS.includes(ws)) : []); } catch { return new Set(); }
}
function keep(set) { localStorage.setItem(KEY, JSON.stringify([...set])); applyHidden(); }

// workspaces of modules that this computer does not have (modules.js); they are not in the bar, the window and the search
let absent = new Set();
export function setAbsent(names) {
  absent = new Set((names || []).filter((ws) => !ALWAYS.includes(ws)));
  document.getElementById('station-picker').classList.toggle('hidden', absent.has('realparts'));      // the menu belongs to the Hardware workspace
  if (absent.has(document.body.dataset.workspace) && !document.body.dataset.labDetached) showWorkspace('design');
  applyHidden();
  renderLauncher();
}

/** Every workspace: { ws, name, about, group, groupName, button }. */
export function workspaceList() {
  const grouped = new Map(GROUPS.flatMap(([id, name, , , members]) => members.map((ws) => [ws, [id, name]])));
  return [...bar.querySelectorAll('button[data-ws]')].filter((button) => !absent.has(button.dataset.ws)).map((button) => {
    const title = (button.title || button.dataset.ws).replace(/ \(Alt\+\d\)$/, '');
    const [name, ...rest] = title.split(':');
    const [group, groupName] = grouped.get(button.dataset.ws) || ['more', button.dataset.ws === 'settings' ? 'Lab' : 'More'];
    return { ws: button.dataset.ws, name: name.trim(), about: rest.join(':').trim() || ABOUT[button.dataset.ws] || '', group, groupName, button };
  });
}

function applyHidden() {
  const off = hidden();
  for (const button of bar.querySelectorAll('button[data-ws]')) button.classList.toggle('act-hidden', off.has(button.dataset.ws) || absent.has(button.dataset.ws));
  for (const caption of bar.querySelectorAll('.act-group')) {         // a caption with nothing below it says nothing
    let shown = false;
    for (let node = caption.nextElementSibling; node && node.matches('button[data-ws]'); node = node.nextElementSibling) {
      if (!node.classList.contains('act-hidden') || node.classList.contains('active')) shown = true;
    }
    caption.classList.toggle('hidden', !shown);
  }
  const count = [...off].filter((ws) => !absent.has(ws)).length;
  const all = document.getElementById('act-all');
  all.classList.toggle('act-some', count > 0);
  all.title = `All workspaces: every workspace by kind of work, and which are in this bar${count ? ` (${count} not shown)` : ''} (Ctrl+Shift+K)`;
}

function arrangeBar() {
  const settings = buttonOf('settings'), spacer = bar.querySelector('.act-spacer');
  const placed = new Set();
  const order = [];
  for (const [id, name, caption, about, members] of GROUPS) {
    const buttons = members.map(buttonOf).filter(Boolean);
    if (!buttons.length) continue;
    order.push(h('span', { class: 'act-group', 'data-group': id, title: `${name}: ${about}`, 'aria-hidden': 'true' }, h('span', { class: 'act-short' }, caption), h('span', { class: 'act-name' }, name)), ...buttons);
    buttons.forEach((button) => placed.add(button));
  }
  const rest = [...bar.querySelectorAll('button[data-ws]')].filter((button) => !placed.has(button) && button !== settings);
  if (rest.length) order.push(h('span', { class: 'act-group', 'data-group': 'more', title: 'More', 'aria-hidden': 'true' }, h('span', { class: 'act-short' }, 'MORE'), h('span', { class: 'act-name' }, 'More')), ...rest);
  const all = h('button', { id: 'act-all', type: 'button', 'aria-haspopup': 'dialog', onclick: () => openLauncher() });
  all.innerHTML = '<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="4" y="4" width="6" height="6" rx="1"/><rect x="14" y="4" width="6" height="6" rx="1"/><rect x="4" y="14" width="6" height="6" rx="1"/><rect x="14" y="14" width="6" height="6" rx="1"/></svg>';
  const names = h('button', { id: 'act-names', type: 'button', onclick: () => setBarWidth(barWidth() > NARROW ? NARROW : WIDE) });
  names.innerHTML = '<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3" y="4" width="18" height="16"/><path d="M9 4v16"/><path d="M13 9l3 3-3 3"/></svg>';
  bar.replaceChildren(names, ...order, spacer, all, settings);
  for (const { button, name } of workspaceList()) button.append(h('span', { class: 'act-name' }, name));
  all.append(h('span', { class: 'act-name' }, 'All workspaces'));
  names.append(h('span', { class: 'act-name' }, 'Collapse'));
  addBarEdge();
  setBarWidth(Number(localStorage.getItem(WIDTH_KEY)) || NARROW, false);
}

// -- the bar with names: the button at its top, or its right edge, makes it wider ------------------------------------------
const WIDTH_KEY = 'embeddynLabBarWidth', NARROW = 40, WIDE = 156;
const barWidth = () => bar.getBoundingClientRect().width;

function setBarWidth(px, save = true) {
  // too narrow for a name: only the symbols
  const width = px < 90 ? NARROW : Math.min(260, Math.round(px)), wide = width > NARROW;
  document.body.style.setProperty('--act-w', `${width}px`);
  document.body.classList.toggle('act-wide', wide);
  const names = document.getElementById('act-names');
  names.title = wide ? 'Show only the symbols' : 'Show the names of the workspaces';
  names.setAttribute('aria-label', names.title);
  names.setAttribute('aria-expanded', String(wide));
  document.getElementById('act-edge')?.setAttribute('aria-valuenow', String(width));
  if (save) { localStorage.setItem(WIDTH_KEY, String(width)); window.dispatchEvent(new Event('resize')); }
}

function addBarEdge() {
  const edge = h('div', { id: 'act-edge', role: 'separator', tabindex: '0', 'aria-orientation': 'vertical', 'aria-label': 'Width of the bar', 'aria-valuemin': NARROW, 'aria-valuemax': 260, title: 'Drag to resize. Double click: usual width' });
  edge.onpointerdown = (event) => {
    event.preventDefault();
    edge.setPointerCapture(event.pointerId);
    edge.classList.add('dragging');
    edge.onpointermove = (move) => setBarWidth(move.clientX);
    edge.onpointerup = edge.onpointercancel = () => { edge.onpointermove = null; edge.classList.remove('dragging'); };
  };
  edge.ondblclick = () => setBarWidth(NARROW);
  edge.onkeydown = (event) => {
    const by = { ArrowLeft: -10, ArrowRight: 10 }[event.key];
    if (!by) return;
    event.preventDefault();
    const now = barWidth();
    setBarWidth(now === NARROW && by > 0 ? 90 : now + by);
  };
  bar.after(edge);
}

// -- the window of all workspaces ---------------------------------------------------------------------------------------
let launcher = null, opener = null;

function closeLauncher() {
  if (!launcher) return;
  launcher.remove();
  launcher = null;
  opener?.focus?.();
}

function card(item, off) {
  const inBar = h('input', { type: 'checkbox', 'aria-label': `${item.name} in the bar`, disabled: ALWAYS.includes(item.ws) });
  inBar.checked = !off.has(item.ws);
  inBar.onchange = () => { const set = hidden(); if (inBar.checked) set.delete(item.ws); else set.add(item.ws); keep(set); renderLauncher(); };
  const icon = h('span', { class: 'wl-icon', 'aria-hidden': 'true' });
  icon.append(...[...item.button.children].filter((child) => !child.matches('.act-name')).map((child) => child.cloneNode(true)));
  const open = h('button', { type: 'button', class: 'wl-open', 'data-ws': item.ws, onclick: () => { closeLauncher(); showWorkspace(item.ws); } },
    icon, h('span', { class: 'wl-text' }, h('b', {}, item.name), h('small', {}, item.about || item.name)));
  return h('div', { class: `wl-card${off.has(item.ws) ? ' wl-off' : ''}${document.body.dataset.workspace === item.ws ? ' wl-current' : ''}`, 'data-find': `${item.name} ${item.about} ${item.groupName}`.toLowerCase() },
    open, h('button', { type: 'button', class: 'wl-detach', title: `Open ${item.name} in a window of its own`, 'aria-label': `Open ${item.name} in a window of its own`,
      onclick: () => { closeLauncher(); document.dispatchEvent(new CustomEvent('workspace-detach', { detail: item.ws })); } }, '⧉'),
    h('label', { class: 'wl-pin', title: ALWAYS.includes(item.ws) ? 'Always in the bar' : 'Show this workspace in the bar' }, inBar, 'in bar'));
}

function renderLauncher(keepFilter = true) {
  if (!launcher) return;
  const off = hidden(), items = workspaceList(), body = launcher.querySelector('.wl-body');
  const filter = launcher.querySelector('.wl-filter');
  const needle = keepFilter ? filter.value.trim().toLowerCase() : '';
  const shownSet = new Set(items.filter((item) => !off.has(item.ws)).map((item) => item.ws));
  launcher.querySelector('.wl-presets').replaceChildren(h('span', {}, 'In the bar, for:'), ...PRESETS.map(([name, members]) => {
    const wanted = new Set(members ? [...members, ...ALWAYS] : items.map((item) => item.ws));
    const current = wanted.size === shownSet.size && [...wanted].every((ws) => shownSet.has(ws));
    return h('button', { type: 'button', 'aria-pressed': String(current), title: members ? `Only: ${items.filter((i) => wanted.has(i.ws)).map((i) => i.name).join(', ')}` : 'Every workspace',
      onclick: () => { keep(new Set(items.map((item) => item.ws).filter((ws) => !wanted.has(ws)))); renderLauncher(); } }, name);
  }));
  const sections = [...GROUPS.map(([id, name, , about]) => [id, name, about]), ['more', 'Lab', 'The Lab itself']].map(([id, name, about]) => {
    const cards = items.filter((item) => item.group === id && (!needle || needle.split(/\s+/).every((word) => `${item.name} ${item.about} ${item.groupName}`.toLowerCase().includes(word))));
    return cards.length ? h('section', { class: 'wl-group' }, h('h3', {}, name, h('small', {}, about)), h('div', { class: 'wl-cards' }, cards.map((item) => card(item, off)))) : null;
  }).filter(Boolean);
  body.replaceChildren(...(sections.length ? sections : [h('p', { class: 'note' }, 'No workspace matches. The search (Ctrl+K) also looks into the functions of every workspace and the documentation.')]));
}

export function openLauncher() {
  if (launcher) return closeLauncher();
  opener = document.activeElement;
  const filter = h('input', { type: 'search', class: 'wl-filter', placeholder: 'Filter workspaces…', 'aria-label': 'Filter workspaces', oninput: () => renderLauncher() });
  launcher = h('div', { class: 'overlay', id: 'ws-launcher', role: 'dialog', 'aria-modal': 'true', 'aria-label': 'All workspaces', onmousedown: (e) => { if (e.target === launcher) closeLauncher(); } },
    h('div', { class: 'overlay-box wl-box' },
      h('header', { class: 'overlay-head' }, h('b', {}, 'All workspaces'), filter, h('button', { type: 'button', title: 'Close (Esc)', onclick: closeLauncher }, '✕')),
      h('div', { class: 'wl-presets', role: 'group', 'aria-label': 'Workspaces in the bar, by kind of work' }),
      h('div', { class: 'wl-body' }),
      h('footer', { class: 'wl-foot' }, 'A workspace taken out of the bar stays in the Lab: it opens from here and from the search (Ctrl+K), with its project and its state. ',
        h('button', { type: 'button', title: 'Add workspaces, parts and tools that others made', onclick: () => { closeLauncher(); document.dispatchEvent(new CustomEvent('plugins-open')); } }, 'Plugins…'), ' ',
        h('button', { type: 'button', title: 'Choose what of embeddyn this computer has: workspaces with their tools and packages', onclick: () => { closeLauncher(); document.dispatchEvent(new CustomEvent('open-modules')); } }, 'Modules…'))));
  launcher.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') { e.preventDefault(); closeLauncher(); }
    if (e.key === 'Enter' && e.target === filter) launcher.querySelector('.wl-open')?.click();
  });
  document.body.append(launcher);
  renderLauncher(false);
  filter.focus();
}

arrangeBar();
applyHidden();
document.addEventListener('workspace', applyHidden);
document.addEventListener('keydown', (e) => {
  if ((e.ctrlKey || e.metaKey) && e.shiftKey && e.key.toLowerCase() === 'k') { e.preventDefault(); openLauncher(); }
});
