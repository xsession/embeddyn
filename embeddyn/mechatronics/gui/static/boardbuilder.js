// embeddyn Lab: the board editor ("+ Board…"). Brings a real board into the Lab: from its KiCad layout, its CubeMX
// project, a board Renode knows, or a photo and a few clicks. Each part gets its pins, the board is tried in Renode and
// saved as a dev board (boardkit, gui/boards.py).
import { entries, entry, lookOfBoard, viewSwitch } from './partviews.js';
import { askSure } from './browse.js';
import { api, emit, state as lab, toast } from './store.js';
import { drawBoard } from './boardpanel.js';
import { boardView } from './board3d.js';
import { Tracks, routeAround } from './autoroute.js';
import { documentRows } from './boarddocs.js';
import { librariesCard, libraryChoice, unusedId } from './libraries.js';
import { refill } from './refill.js';

const $ = (id) => document.getElementById(id);
const GROUPS = ['Indicators', 'Controls', 'Displays', 'Touch', 'Actuators', 'Sensors', 'Sound', 'Other'];
const SEVERITY = { error: 0, warning: 1, info: 2 };
const b = { info: null, board: null, files: {}, folder: '', loadedId: '', findings: [], imported: [], chip: null, panel: null, selected: '', dirty: false,
  order: 0, shown: 0, photo: true, drag: null, scale: 1 };

const kindOf = (id) => b.info.kinds.find((k) => k.id === id);
const partOf = (id) => b.board?.parts.find((p) => p.id === id);
const slug = (text) => { const s = String(text).toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_+|_+$/g, ''); return /^[a-z]/.test(s) ? s : `board_${s}`.replace(/_$/, ''); };

function h(tag, attrs = {}, ...children) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v === undefined || v === null || v === false) continue;
    if (k.startsWith('on')) e.addEventListener(k.slice(2), v);
    else if (k === 'class') e.className = v;
    else if (k in e && k !== 'list') e[k] = v;
    else e.setAttribute(k, v);
  }
  e.append(...children.filter((c) => c !== null && c !== undefined && c !== false));
  return e;
}

// -- the window ------------------------------------------------------------------------------------------------------
function build() {
  if ($('board-editor')) return;
  const root = h('div', { id: 'board-editor', class: 'modal hidden', role: 'dialog', 'aria-label': 'Board editor' },
    h('div', { class: 'be-box' },
      h('div', { class: 'modal-head' }, h('b', { id: 'be-title' }, 'Board editor'),
        h('span', { class: 'be-actions' },
          h('button', { id: 'be-start', onclick: () => leave(start) }, 'Start over'),
          h('button', { id: 'be-check', title: 'Load the board in Renode and ask every part for an answer', onclick: check }, 'Try in Renode'),
          h('button', { id: 'be-pins', title: 'Save, and open this board in the pin configurator: chip, wires, clocks, devicetree. Both stay the same from then on', onclick: toPins }, 'Pins'),
          h('button', { id: 'be-save', onclick: () => save(false) }, 'Save'),
          h('button', { id: 'be-insert', class: 'primary', onclick: () => save(true) }, 'Save and add to the schematic'),
          h('button', { id: 'be-close', class: 'be-x', title: 'Close', onclick: () => leave(close) }, '✕'))),
      h('div', { id: 'be-body' })),
    h('datalist', { id: 'be-pinlist' }), h('datalist', { id: 'be-chips' }));
  (document.getElementById('ps-stage') || document.body).append(root);      // the stage of Add component (partstudio.js)
  root.addEventListener('keydown', (e) => {
    e.stopPropagation();                                  // the schematic's shortcuts stay out of it
    if (e.target.matches('input, select, textarea')) return;
    if (e.key === 'Escape') leave(close);
    const part = partOf(b.selected), move = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[e.key];
    if (part && move) { e.preventDefault(); part.at = part.at.map((v, k) => Math.round((v + move[k] * (e.shiftKey ? 0.1 : 1)) * 100) / 100); changed(); }
    if (part && (e.key === 'Delete' || e.key === 'Backspace')) { e.preventDefault(); remove(part); }
  });
}

async function leave(then) {
  if (b.dirty && !await askSure('Discard the changes to this board?')) return;
  b.dirty = false;
  then();
}

/** What the window around it asks (partstudio.js): is something begun, is it not saved, and may it be left. */
export const session = { element: 'board-editor', editing: () => Boolean(b.board), dirty: () => Boolean(b.board && b.dirty), leave, restart: () => leave(start) };
const reveal = () => document.dispatchEvent(new CustomEvent('part-studio', { detail: 'board' }));

function close() { $('board-editor')?.classList.add('hidden'); }          // not there yet when a board is placed from the pin plan

// `add`: a part kind put on the board as soon as one is open (the display editor's "Put on a board…")
// `screen`: the schematic node of that display module, which then shows the frames of the placed board
// `from`: a ready dev board, to make one of your own from it
// `node`: the placed board this was opened from (inspector "Edit the board"): saving updates it instead of adding one
export async function openBoardEditor(id = '', { add = '', screen = '', node = '', from = '' } = {}) {
  build();
  if (session.dirty() && !await askSure('Discard the changes to this board?')) {      // begun earlier and kept
    $('board-editor').classList.remove('hidden');
    return reveal();
  }
  b.dirty = false;
  b.pending = add;
  b.screen = add ? screen : '';
  b.node = id ? node : '';
  $('board-editor').classList.remove('hidden');
  reveal();
  $('board-editor').tabIndex = -1;
  $('board-editor').focus();
  $('be-body').replaceChildren(h('div', { class: 'be-wait' }, 'Reading the chips and boards of Renode…'));
  try { b.info = await api('boards'); } catch (error) { $('be-body').replaceChildren(h('div', { class: 'be-wait' }, error.message)); return; }
  $('be-chips').replaceChildren(...b.info.platforms.filter((p) => p.kind === 'chip').map((p) => h('option', { value: p.name.toUpperCase() })));
  if (id) await openSaved(id); else { start(); if (from) await bring({ devboard: from }, 'Taking the ready board over…'); }
}

// -- where a board comes from -----------------------------------------------------------------------------------------
function start() {
  b.board = null;
  b.node = '';
  for (const id of ['be-start', 'be-check', 'be-pins', 'be-save', 'be-insert']) $(id).hidden = true;
  $('be-title').textContent = 'Bring a board into the Lab';
  const pending = b.pending && kindOf(b.pending);
  const note = pending ? h('p', { class: 'be-finding ok be-wide' }, `Choose the board for ${pending.title}: one of yours below, a board Renode knows, or a new one. `
    + 'It is added to the board, and the board goes to the schematic.') : null;
  const path = h('input', { id: 'be-path', 'data-browse': 'any', placeholder: '/path/to/project, board.kicad_pcb, project.ioc or .zip', onkeydown: (e) => { if (e.key === 'Enter') fromPath(); } });
  const fromPath = () => { if (path.value.trim()) bring({ path: path.value.trim() }, `Reading ${path.value.trim()}…`); };
  const boards = b.info.platforms.filter((p) => p.kind === 'board');
  const known = h('input', { id: 'be-known', list: 'be-known-list', placeholder: `search ${boards.length} boards…`, onchange: () => {
    const found = boards.find((p) => `${p.name} (${p.vendor})` === known.value);
    if (found) bring({ board: found.platform }, `Reading ${found.name}…`);
  } });
  const chip = h('input', { id: 'be-new-chip', list: 'be-chips', placeholder: 'STM32F411CE, RP2040, ATmega328P…', onkeydown: (e) => { if (e.key === 'Enter') blank(); } });
  const blank = () => edit({ board: { id: freeId('My board'), name: 'My board', mcu: chip.value.trim(), size: [80, 50], parts: [] }, findings: [], files: {} }, true);
  const card = (title, text, ...rest) => h('section', { class: 'be-card' }, h('h3', {}, title), h('p', {}, text), ...rest);
  const photo = h('input', { type: 'file', id: 'be-photo-start', accept: 'image/*', onchange: async () => {
    const file = photo.files[0];
    if (!file) return;
    await edit({ board: { id: freeId(file.name.replace(/\.\w+$/, '')), name: file.name.replace(/\.\w+$/, ''), mcu: '', parts: [] }, findings: [], files: {} }, true);
    await addPhoto(file);
  } });
  const results = h('div', { id: 'be-results' }), byName = h('input', { id: 'be-name', placeholder: 'nucleo f411, pico, esp32 devkit, frdm…', oninput: () => {
    clearTimeout(byName.timer);
    byName.timer = setTimeout(async () => {
      const text = byName.value.trim();
      if (text.length < 2) return results.replaceChildren();
      try {
        const { boards: found } = await api(`board-search?q=${encodeURIComponent(text)}`);
        if (byName.value.trim() !== text) return;
        results.replaceChildren(...(found.length ? found.map((row) => h('button', { class: 'be-found', onclick: () => fetchBoard(row) }, h('b', {}, row.title), h('small', {}, `${row.vendor} · ${row.socs.slice(0, 2).join(', ')} · ${
          { exact: 'runs in Renode', similar: 'a similar chip runs in Renode' }[row.chip] || 'picture and documents only: Renode has no such chip yet'}`))) : [h('p', {}, 'No board of that name.')]));
      } catch (error) { toast(error.message, true); }
    }, 200);
  } });
  const mine = b.info.boards, named = Object.fromEntries((b.info.libraries || []).map((l) => [l.id, l.name]));
  $('be-body').replaceChildren(h('div', { class: 'be-start' }, note,
    card('A dev board, by its name', 'Fetches its description, manual, schematic and the datasheets of its chips from the makers\' sites, and builds the board from them: parts, pins, photo, places and 3-D model.', byName, results),
    card('From the design files', 'A KiCad layout gives the outline, every part where it sits and its pins. A CubeMX project (.ioc) gives the pins and their labels. Best is the whole project folder or a .zip of it: then both are used.',
      h('div', { class: 'be-row' }, path, h('button', { class: 'primary', onclick: fromPath }, 'Import')),
      h('div', { class: 'be-row' }, h('input', { type: 'file', id: 'be-file', accept: '.kicad_pcb,.ioc,.zip', onchange: (e) => upload(e.target.files[0]) }))),
    card('A board Renode knows', 'Its LEDs, buttons and displays are taken over; place them and add what is missing.', known,
      h('datalist', { id: 'be-known-list' }, ...boards.map((p) => h('option', { value: `${p.name} (${p.vendor})` })))),
    card('From a photo', 'A photo from above is straightened and becomes the board\'s background; then click the LEDs, buttons and displays onto it.', photo),
    card('From scratch', 'Name the microcontroller and add the parts.', h('div', { class: 'be-row' }, chip, h('button', { class: 'primary', onclick: blank }, 'Start'))),
    mine.length ? h('section', { class: 'be-card be-wide' }, h('h3', {}, 'Boards you have'), h('p', {}, `Your own are kept in ${b.info.folder}`),
      h('div', { class: 'pv-bar' }, viewSwitch()), entries(mine.map((row) => entry({ look: row.error ? null : lookOfBoard(row.id), name: row.name, text: row.error || row.mcu || '', facts: [row.library ? named[row.library] || row.library : '', row.mine ? 'yours' : 'comes with it'], attrs: { onclick: () => openSaved(row.id), title: row.folder || null }, actions: [row.mine ? h('button', { title: 'Delete this board', onclick: async () => {
          if (!await askSure(`Delete the board "${row.name}" and its folder?\n${row.folder}`)) return;
          try { const done = await api('board/delete', { id: row.folder.split(/[\\/]/).pop(), library: row.library }); lab.parts = done.parts; document.dispatchEvent(new CustomEvent('parts-changed')); openBoardEditor(); } catch (error) { toast(error.message, true); }
        } }, 'Delete') : null].filter(Boolean) })))) : null,
    librariesCard(b.info, () => openBoardEditor())));
  byName.focus();
}

async function fetchBoard(row) {
  const before = [...$('be-body').childNodes], say = h('div', { class: 'be-wait' }, `Fetching ${row.title}…`);
  $('be-body').replaceChildren(say);
  const watch = setInterval(() => api('board-progress').then(({ text }) => { if (text) say.textContent = `${row.title}: ${text}…`; }).catch(() => undefined), 700);
  try { await edit(await api('board/fetch', { name: row.name }), true); } catch (error) { $('be-body').replaceChildren(...before); toast(error.message, true); } finally { clearInterval(watch); }
}

const base64 = async (file) => {
  const bytes = new Uint8Array(await file.arrayBuffer());
  let text = '';
  for (let i = 0; i < bytes.length; i += 0x8000) text += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
  return btoa(text);
};

async function upload(file) {
  if (!file) return;
  if (file.size > 22e6) return toast('The file is too large to send: enter its path instead', true);
  bring({ name: file.name, data: await base64(file) }, `Reading ${file.name}…`);
}

async function bring(body, message) {
  const before = [...$('be-body').childNodes];
  $('be-body').replaceChildren(h('div', { class: 'be-wait' }, message));
  try { await edit(await api('board/import', body), true); } catch (error) { $('be-body').replaceChildren(...before); toast(error.message, true); }
}

async function openSaved(id) {
  try {
    const found = await api(`board?id=${encodeURIComponent(id)}`);
    await edit(found, false);
    b.loadedId = found.mine ? found.board.id : '';        // saving over one's own board is what "Save" means
  } catch (error) { toast(error.message, true); start(); }
}

// -- editing ----------------------------------------------------------------------------------------------------------
async function edit(found, dirty) {
  Object.assign(b, { board: found.board, files: found.files || {}, folder: found.folder || '', loadedId: '', library: found.folder && found.mine ? found.library : (b.info.libraries || []).find((l) => l.default)?.id || '', imported: found.findings || [], findings: [], selected: '',
    undoPlace: null, dirty, photo: true, answers: null, documents: found.documents || (found.board.documents || []).map((d) => ({ ...d, href: d.url })), solid: null });
  b.board.parts ||= [];
  for (const id of ['be-start', 'be-check', 'be-pins', 'be-save', 'be-insert']) $(id).hidden = false;
  $('be-title').textContent = `Board: ${b.board.name || b.board.id}`;
  $('be-insert').textContent = placedFrom() ? 'Save and update the schematic' : 'Save and add to the schematic';
  $('be-body').replaceChildren(h('div', { class: 'be-edit' },
    h('div', { class: 'be-side' }, h('div', { id: 'be-board' }), h('div', { id: 'be-list' }), h('div', { id: 'be-docs' })),
    h('div', { class: 'be-main' }, h('div', { id: 'be-tools' }), h('div', { id: 'be-canvas' }), h('div', { id: 'be-findings' })),
    h('div', { class: 'be-side', id: 'be-part' })));
  renderBoard();
  renderTools();
  renderDocuments();
  await refresh();
  if (b.pending && kindOf(b.pending)) {                  // handed over by the display editor: on the board, ready to wire
    const kind = b.pending;
    b.pending = '';
    addKind(kind);
    b.added = b.selected;                               // the part the schematic's screen shows
    renderList();
    toast(`${kindOf(kind).title} is on the board: wire its pins on the right, then "Save and add to the schematic"`);
  }
}

function changed(quick = false) {
  b.dirty = true;
  b.answers = null;
  clearTimeout(changed.timer);
  changed.timer = setTimeout(refresh, quick ? 350 : 0);
}

async function refresh() {
  const order = ++b.order;
  let found;
  try { found = await api('board/preview', { board: b.board, files: b.files, folder: b.folder }); } catch (error) { found = { board: b.board, panel: b.panel, findings: [{ level: 'error', part: '', message: error.message }], chip: b.chip }; }
  if (order < b.shown || !b.board) return;
  b.shown = order;
  // the server gives parts without a place one; what was typed meanwhile stays
  for (const part of found.board.parts || []) { const mine = partOf(part.id); if (mine && !mine.at) mine.at = part.at; }
  b.board.size ||= found.board.size;
  if (!b.board.parts.some((p) => p.placed)) b.board.size = found.board.size;
  Object.assign(b, { findings: found.findings, chip: found.chip, panel: found.panel, solid: found.solid, yaml: found.yaml });
  renderPins();
  renderCanvas();
  renderList();
  renderFindings();
  if (!$('be-part').contains(document.activeElement)) renderPart();
  else for (const k of [0, 1]) {                           // someone types in it: only the place and what is wrong with it may be new
    const field = $('be-part').querySelector(`[data-place=at${k}]`), part = partOf(b.selected);
    if (part && !k) $('be-part-findings')?.replaceChildren(...partFindings(part));
    if (field && part?.at && field !== document.activeElement) field.value = part.at[k];
  }
  if (!$('be-board').contains(document.activeElement) || document.activeElement.id === 'be-shape') renderBoard();
}

const field = (label, input, hint = '') => h('label', { class: 'be-field', title: hint }, h('span', {}, label), input);

/** The id a new board gets from its name: not one that another board has. */
const freeId = (name) => unusedId(slug(name), b.info.boards);
// made anew from one of its own fields: when the browser is done with the Tab or the click that left the field
const BOARD = {}, PART = {};
function boardAgain() { const { board } = b; refill(BOARD, { box: () => $('be-board'), still: () => b.board === board && $('be-board'), fill: renderBoard }); }
function partAgain() { const { board } = b; refill(PART, { box: () => $('be-part'), still: () => b.board === board && $('be-part'), fill: renderPart }); }

function renderBoard() {
  const board = b.board;
  const text = (key, attrs = {}) => h('input', { value: board[key] ?? '', 'data-key': key, onchange: (e) => { board[key] = e.target.value.trim(); changed(); }, ...attrs });
  const size = (k) => h('input', { type: 'number', min: 5, step: 0.1, value: (board.size || [80, 50])[k], onchange: (e) => { board.size = [...(board.size || [80, 50])]; const old = board.size[k]; board.size[k] = Number(e.target.value) || 10;
    // an outline of its own keeps its form
    if (board.outline) board.outline = board.outline.map((p) => p.map((v, n) => (n === k ? round2(v * board.size[k] / old) : v)));
    changed(); } });
  const platforms = h('select', { id: 'be-platform', onchange: (e) => { board.platform = e.target.value; board.console = ''; changed(); } },
    h('option', { value: '' }, board.mcu ? 'the one closest to the name' : 'choose…'),
    ...['chip', 'board'].map((kind) => h('optgroup', { label: kind === 'chip' ? 'Chips' : 'Boards' }, ...b.info.platforms.filter((p) => p.kind === kind)
      .map((p) => h('option', { value: p.platform, selected: p.platform === board.platform }, `${p.name} (${p.vendor || p.kind})`)))));
  const consoles = h('select', { onchange: (e) => { board.console = e.target.value; changed(); } }, h('option', { value: '' }, 'the first one'),
    ...(b.chip?.uart || []).map((name) => h('option', { value: name, selected: name === board.console }, name)));
  const photo = h('input', { type: 'file', accept: 'image/*', onchange: () => photo.files[0] && addPhoto(photo.files[0]) });
  $('be-board').replaceChildren(h('h3', {}, 'Board'),
    field('Name', h('input', { value: board.name || '', onchange: (e) => { const own = !b.loadedId && [slug(board.name || 'my_board'), freeId(board.name || 'my_board')].includes(board.id); board.name = e.target.value.trim(); if (own) board.id = freeId(board.name); $('be-title').textContent = `Board: ${board.name || board.id}`; changed(); boardAgain(); } })),
    field('Id', text('id'), 'Letters, digits and _: the name of its signals and of its folder'),
    libraryChoice(b.info.libraries, b.library, (id) => { b.library = id; b.dirty = true; }, field) || '',
    field('Microcontroller', text('mcu', { list: 'be-chips', onchange: (e) => { board.mcu = e.target.value.trim(); board.platform = ''; board.console = ''; changed(); boardAgain(); } })),
    field('Renode model', platforms, 'What emulates the microcontroller'),
    field('Console', consoles, 'The serial port shown in the board\'s serial monitor'),
    field('Size (mm)', h('span', { class: 'be-row' }, size(0), '×', size(1))),
    field('Shape', h('select', { id: 'be-shape', onchange: (e) => setShape(e.target.value) },
      ...[['', 'Rectangle'], ['rounded', 'Rounded corners'], ['round', 'Round'], ['custom', 'Own outline…']].map(([value, title]) => h('option', { value, selected: value === shapeOf(board) }, title))),
    'The edge of the board. Round follows the size: the same width and height make a circle'),
    board.shape === 'rounded' ? field('Corner (mm)', h('input', { id: 'be-corner', type: 'number', min: 0, step: 0.5, value: board.corner ?? 3, onchange: (e) => { board.corner = Number(e.target.value) || 0; changed(); } })) : '',
    shapeOf(board) === 'custom' ? field('Outline', h('textarea', { id: 'be-outline', rows: 4, spellcheck: false, value: board.outline.map((p) => p.join(', ')).join('\n'), onchange: (e) => setOutline(e.target.value) }),
      'One point per line: x, y in mm from the top left corner. On the board: drag a point, click a small one to add a corner there, double-click to remove') : '',
    field('Colour', h('input', { type: 'color', value: board.color || '#12513c', onchange: (e) => { board.color = e.target.value; changed(); } })),
    field('Photo', board.photo ? h('span', { class: 'be-row' }, h('small', {}, board.photo), h('button', { onclick: () => { board.photo = undefined; changed(); renderBoard(); } }, 'Remove')) : photo,
      'A photo from above, straightened, becomes the background. Enter the board\'s size first.'),
    field('Firmware', h('input', { value: board.firmware || '', placeholder: 'path of an .elf or .hex (optional)', id: 'be-firmware', 'data-browse': 'file', 'data-ext': '.elf,.hex,.bin,.uf2,.axf,.out', onchange: (e) => {
      const path = e.target.value.trim();
      board.firmware = path ? path.split(/[\\/]/).pop() : undefined;
      if (path.includes('/') || path.includes('\\')) b.files[board.firmware] = path;
      changed();
    } }), 'What it runs when nothing else is chosen. Saved with the board.'));
}

// -- the edge of the board ---------------------------------------------------------------------------------------------
const round2 = (v) => Math.round(v * 100) / 100;
const shapeOf = (board) => board.shape || (board.outline?.length > 2 ? 'custom' : '');

function setShape(shape) {
  const board = b.board, [w, hh] = board.size || [80, 50], now = b.panel?.outline;
  board.outline = undefined;
  board.shape = undefined;
  if (shape !== 'rounded') board.corner = undefined;
  if (shape === 'custom') {                              // from what it is now; a circle's many points are thinned out
    const step = Math.max(1, Math.ceil((now?.length || 0) / 24));
    board.outline = now?.length > 2 ? now.filter((_, n) => n % step === 0).map((p) => p.map(round2)) : [[0, 0], [w, 0], [w, hh], [0, hh]];
  } else if (shape) board.shape = shape;
  changed();
  renderBoard();
}

function setOutline(text) {
  const points = text.split(/\n|;/).map((line) => line.trim()).filter(Boolean).map((line) => line.split(/[\s,]+/).map(Number));
  if (points.length < 3 || points.some((p) => p.length !== 2 || !p.every(Number.isFinite))) { toast('Give three points or more, one "x, y" per line', true); renderBoard(); return; }
  const left = Math.min(...points.map((p) => p[0])), top = Math.min(...points.map((p) => p[1]));
  if (left < 0 || top < 0) { toast('The outline starts at 0, 0: the top left corner of the board', true); renderBoard(); return; }
  b.board.outline = points;
  b.board.size = [0, 1].map((k) => Math.max(5, round2(Math.max(...points.map((p) => p[k])))));
  changed();
  renderBoard();
}

// the points of an own outline, to drag; between two of them a small one that becomes a new corner
function outlineHandles(svg) {
  const board = b.board, ns = 'http://www.w3.org/2000/svg';
  if (shapeOf(board) !== 'custom') return;
  const points = board.outline, [w, hh] = board.size, r = Math.max(w, hh) / 90;
  const clamp = (v, k) => round2(Math.min([w, hh][k], Math.max(0, v)));
  const edge = document.createElementNS(ns, 'polygon');
  const draw = () => edge.setAttribute('points', points.map((p) => p.join(',')).join(' '));
  edge.setAttribute('class', 'be-edge');
  draw();
  svg.append(edge);
  const handle = (at, n, fresh) => {
    const dot = document.createElementNS(ns, 'circle');
    const move = (p) => { dot.setAttribute('cx', p[0]); dot.setAttribute('cy', p[1]); };
    dot.setAttribute('r', fresh ? r * 0.6 : r);
    dot.setAttribute('class', `be-corner${fresh ? ' new' : ''}`);
    const name = document.createElementNS(ns, 'title');
    name.textContent = fresh ? 'Click or drag: a new corner' : 'Drag; double-click removes it';
    dot.append(name);
    move(at);
    let index = n;
    dot.addEventListener('pointerdown', (e) => {
      e.preventDefault();
      dot.setPointerCapture(e.pointerId);
      if (fresh) points.splice(index = n + 1, 0, [...at]);
      b.drag = { corner: true };
    });
    dot.addEventListener('pointermove', (e) => {
      if (!b.drag?.corner) return;
      const p = new DOMPoint(e.clientX, e.clientY).matrixTransform(svg.getScreenCTM().inverse());
      points[index] = [clamp(p.x, 0), clamp(p.y, 1)];
      b.drag.moved = true;
      move(points[index]);
      draw();
    });
    const drop = () => {
      const d = b.drag;
      b.drag = null;
      if (!d?.corner || !(d.moved || fresh)) return;
      changed();
      renderBoard();
    };
    dot.addEventListener('pointerup', drop);
    dot.addEventListener('pointercancel', drop);
    if (!fresh) dot.addEventListener('dblclick', () => {
      if (points.length < 4) return toast('An outline needs three points or more', true);
      points.splice(n, 1);
      changed();
      renderBoard();
    });
    svg.append(dot);
  };
  points.forEach((p, n) => { const next = points[(n + 1) % points.length]; handle([(p[0] + next[0]) / 2, (p[1] + next[1]) / 2], n, true); });
  points.forEach((p, n) => handle(p, n, false));
}

async function addPhoto(file) {
  toast('Reading the photo…');
  try {
    const [width, height] = b.board.size || [0, 0];
    // a size that was entered stays; only the one a new board starts with gives way to the photo's proportions
    const sized = width && (b.board.parts.some((p) => p.at) || shapeOf(b.board) || width !== 80 || height !== 50);
    const made = await api('board/photo', { name: file.name, data: await base64(file), width: sized ? width : 0, height: sized ? height : 0 });
    b.board.photo = made.name;
    b.files[made.name] = made.file;
    if (!sized) {
      const bitmap = made.size ? null : await createImageBitmap(file);
      b.board.size = made.size || [80, Math.round(800 * bitmap.height / bitmap.width) / 10];
    }
    if (made.notes?.length) b.imported = [...b.imported, ...made.notes.map((message) => ({ level: 'info', part: '', message }))];
    changed();
    renderBoard();
  } catch (error) { toast(error.message, true); }
}

// the list of part kinds to add one from: above the board, over the parts list and next to Copy and Remove
function addMenu(attrs = {}) {
  const add = h('select', { title: 'Add a new part to the board', ...attrs, onchange: () => {
    if (add.value === '+display') document.dispatchEvent(new CustomEvent('display-editor'));
    else if (add.value) addKind(add.value);
    add.value = '';
  } }, h('option', { value: '' }, '＋ Add a part…'),
    ...GROUPS.map((group) => h('optgroup', { label: group }, ...b.info.kinds.filter((k) => k.group === group).map((k) => h('option', { value: k.id }, k.title)),
      group === 'Displays' ? h('option', { value: '+display' }, '＋ New display module (controller, touch, pins, 3-D)…') : null)));
  return add;
}

function renderTools() {
  $('be-tools').replaceChildren(addMenu({ id: 'be-add' }),
    h('label', {}, h('input', { type: 'checkbox', checked: b.photo, onchange: (e) => { b.photo = e.target.checked; renderCanvas(); } }), ' photo'),
    h('label', { title: 'Drag to turn it, wheel to zoom, shift-drag to move' }, h('input', { type: 'checkbox', id: 'be-space', checked: !!b.space, onchange: (e) => { b.space = e.target.checked; renderCanvas(); } }), ' 3-D'),
    h('small', {}, 'Click a part to edit it, drag it to its place, arrow keys move it 1 mm (with Shift 0.1 mm).'),
    h('label', { title: 'Lines from every part to its pins of the microcontroller, led round the other parts. A drawing of the wiring, not copper tracks' }, h('input', { type: 'checkbox', id: 'be-wiring', checked: !!b.wiring, onchange: (e) => { b.wiring = e.target.checked; renderCanvas(); } }), ' wiring'),
    b.undoPlace ? h('button', { id: 'be-unplace', title: 'Every part back to where it was', onclick: () => b.undoPlace() }, 'Undo placing')
      : h('button', { id: 'be-place', title: 'Give every part a free place on the board, round the microcontroller', onclick: placeAll }, 'Place all'),
    h('button', { id: 'be-power', title: 'What each part takes and how warm it gets: the board as a SPICE circuit', onclick: showPower }, 'Power and heat'),
    h('button', { onclick: () => showText() }, 'As text'));
}

function showText() {
  const area = h('textarea', { class: 'be-yaml', value: b.yaml || '', spellcheck: false });
  const apply = h('button', { class: 'primary', onclick: async () => {
    try { const { value } = await api('yaml/parse', { text: area.value }); b.board = { parts: [], ...value }; panel.remove(); changed(); renderBoard(); } catch (error) { toast(error.message, true); }
  } }, 'Apply');
  const panel = h('div', { class: 'be-text' }, area, h('div', { class: 'be-row' }, apply, h('button', { onclick: () => panel.remove() }, 'Close')));
  document.querySelector('.be-main').append(panel);
  area.focus();
}

// -- the electrical and thermal side (boardkit/spice.py) -----------------------------------------------------------------
// a part's own SPICE model and figures; what is left empty is a typical value for its kind
function spiceFields(part, kind) {
  const own = part.spice || {}, ports = (String(own.model || '').match(/^\s*\.subckt\s+\S+\s+(.*)$/im)?.[1] || '').split(/\s+/).filter((w) => w && !w.includes('=') && !/^params:/i.test(w));
  const put = (key, value) => {
    const next = { ...(part.spice || {}) };
    if (value === '' || value === undefined || value === null || (key === 'nodes' && !Object.keys(value).length)) delete next[key]; else next[key] = value;
    if (Object.keys(next).length) part.spice = next; else delete part.spice;
    changed();
  };
  const number = (key, title, hint) => field(title, h('input', { type: 'number', step: 'any', min: 0, 'data-spice': key, value: own[key] ?? '', placeholder: 'typical', onchange: (e) => put(key, e.target.value === '' ? '' : Number(e.target.value)) }), hint);
  const controls = kind.group === 'Controls';
  return h('details', { class: 'be-spice', open: b.spiceOpen || !!part.spice, ontoggle: (e) => { b.spiceOpen = e.target.open; } }, h('summary', {}, 'Electrical and thermal (SPICE)'),
    field('Simulate it', h('input', { type: 'checkbox', checked: !own.off, 'data-spice': 'off', onchange: (e) => put('off', e.target.checked ? '' : true) }), 'Is it in the board\'s SPICE circuit?'),
    field(controls ? 'Pressed / on' : 'Working', h('input', { type: 'checkbox', checked: own.on ?? !controls, 'data-spice': 'on', onchange: (e) => put('on', e.target.checked === !controls ? '' : e.target.checked) })),
    /^(led|rgb_led|relay|potentiometer)$/.test(kind.id) ? number('ohm', part.kind === 'relay' ? 'Coil (Ω)' : part.kind === 'potentiometer' ? 'Track (Ω)' : 'Resistor (Ω)') : controls ? '' : number('current_ma', 'Current (mA)', 'What it draws from its supply; not used with a model of its own'),
    number('rth', 'Rth (K/W)', 'Thermal resistance from its inside to the board'),
    number('cth', 'Cth (J/K)', 'Its heat capacity: how fast it warms up in a .tran simulation'),
    h('textarea', { rows: 5, spellcheck: false, 'data-spice': 'model', value: own.model || '', placeholder: '.subckt … or .model … from the maker\'s SPICE file', onchange: (e) => { put('model', e.target.value.trim()); partAgain(); } }),
    ...ports.map((port) => field(`port ${port}`, h('input', { 'data-port': port, list: 'be-pinlist', value: own.nodes?.[port.toLowerCase()] || '', placeholder: `${kind.roles.map((r) => r.name).join(', ')}, vdd, v5, gnd, temp`, onchange: (e) => {
      const nodes = { ...(part.spice?.nodes || {}) }, text = e.target.value.trim();
      if (text) nodes[port.toLowerCase()] = text; else delete nodes[port.toLowerCase()];
      put('nodes', nodes);
    } }), 'What this port of the model is connected to')),
    ports.length ? field('Parameters', h('input', { 'data-spice': 'params', value: own.params || '', placeholder: 'R=10 C=1u', onchange: (e) => put('params', e.target.value.trim()) })) : '');
}

async function showPower() {
  const button = $('be-power'), board = b.board;
  button.disabled = true;
  try {
    const r = await api('board/spice', { board: tidy() });
    if (b.board !== board) return;
    document.querySelector('.be-text')?.remove();
    const base = board.spice || {};
    const set = (key, title, hint, usual) => h('label', { title: hint }, `${title} `, h('input', { type: 'number', step: 'any', 'data-base': key, value: base[key] ?? '', placeholder: usual, onchange: (e) => {
      board.spice = { ...(board.spice || {}) };
      if (e.target.value === '') delete board.spice[key]; else board.spice[key] = Number(e.target.value);
      if (!Object.keys(board.spice).length) board.spice = undefined;
      changed(true);
      showPower();
    } }));
    const estimated = r.parts.filter((p) => p.estimated.length).length, solved = r.board_celsius !== undefined;
    const rows = [...r.parts].sort((m, n) => (n.celsius ?? 0) - (m.celsius ?? 0)).map((p) => h('tr', { onclick: () => partOf(p.id) && select(p.id) }, h('td', {}, p.label), h('td', {}, p.model),
      h('td', { class: 'num' }, solved ? p.mw.toFixed(1) : '–'), h('td', { class: `num ${p.celsius > 85 ? 'hot' : ''}` }, solved ? p.celsius.toFixed(1) : '–'), h('td', {}, p.estimated.length ? `typical: ${p.estimated.join(', ')}` : 'given')));
    const save = h('a', { class: 'button', download: `${board.id}.cir`, href: URL.createObjectURL(new Blob([r.netlist], { type: 'text/plain' })) }, 'Download the .cir');
    const panel = h('div', { class: 'be-text be-power' },
      h('div', { class: 'be-row be-base' }, set('supply', 'Supply (V)', 'VDD of the board', 3.3), set('ambient', 'Air (°C)', '', 25), set('mcu_ma', 'MCU (mA)', 'What the chip draws without its pins', 20), set('mcu_rth', 'MCU Rth (K/W)', '', 40)),
      r.error ? h('p', { class: 'be-finding error' }, r.error) : h('p', { class: 'be-finding ok' }, `The board settles at ${r.board_celsius.toFixed(1)} °C and takes ${r.supply_ma.toFixed(1)} mA at ${r.supply} V${r.supply5_ma > 0.01 ? ` and ${r.supply5_ma.toFixed(1)} mA at 5 V` : ''}, with every working part on at once.`),
      estimated ? h('p', { class: 'be-finding info' }, `${estimated} of ${r.parts.length} rows use typical values, not datasheet ones: good for a first look, not for a decision about cooling. Enter the real ones in the part's "Electrical and thermal".`) : '',
      ...r.notes.map((note) => h('p', { class: 'be-finding warning' }, note)),
      h('div', { class: 'be-table' }, h('table', {}, h('thead', {}, h('tr', {}, ...['Part', 'Model', 'Heat (mW)', '°C', 'Values'].map((t) => h('th', {}, t)))), h('tbody', {}, ...rows))),
      h('details', {}, h('summary', {}, 'SPICE circuit (saved with the board)'), h('pre', {}, r.netlist)),
      h('div', { class: 'be-row' }, save, h('button', { onclick: () => panel.remove() }, 'Close')));
    document.querySelector('.be-main').append(panel);
  } catch (error) { toast(error.message, true); } finally { button.disabled = false; }
}

// is the point on the board? A rectangle when it has no edge of its own
function onBoard(x, y) {
  const [w, hh] = b.board.size || [80, 50], edge = b.panel?.outline;
  if (x < 0 || y < 0 || x > w || y > hh) return false;
  if (!(edge?.length > 2)) return true;
  let inside = false;
  edge.forEach(([x1, y1], n) => { const [x2, y2] = edge[(n + 1) % edge.length]; if ((y1 <= y) !== (y2 <= y) && x < x1 + (y - y1) * (x2 - x1) / (y2 - y1)) inside = !inside; });
  return inside;
}

// the free place nearest to the middle for a new part of this size: on the board and beside the other parts
const extent = (p) => { const [a, c] = p.size || kindOf(p.kind)?.size || [2, 2]; return (p.turn || 0) % 180 ? [c, a] : [a, c]; };
const taken = (p) => { const [w, hh] = extent(p); return { x: p.at[0], y: p.at[1], w, h: hh }; };
function freePlace([pw, ph], others = b.board.parts.filter((p) => p.at).map(taken), strict = false, gap = 1.5) {
  const [w, hh] = b.board.size || [80, 50];
  const free = (x, y) => others.every((o) => Math.abs(o.x - x) >= (o.w + pw) / 2 + gap || Math.abs(o.y - y) >= (o.h + ph) / 2 + gap);
  const fits = (x, y) => [-1, 1].every((i) => [-1, 1].every((j) => onBoard(x + i * pw / 2, y + j * ph / 2)));
  const step = Math.max(1, Math.max(w, hh) / 80), spots = [];
  for (let x = 0; x <= w; x += step) for (let y = 0; y <= hh; y += step) spots.push([x, y]);
  const far = ([x, y]) => Math.hypot(x - w / 2, y - hh / 2);
  spots.push([w / 2, hh / 2]);
  spots.sort((m, n) => far(m) - far(n));
  const at = spots.find(([x, y]) => free(x, y) && fits(x, y)) || (strict ? null : spots.find(([x, y]) => free(x, y)) || [w / 2, hh / 2]);
  return at && at.map((v) => Math.round(v * 10) / 10);
}

const MCU = [10, 10];                                      // the drawing's box for the microcontroller: its real place is not in the file
const drawnParts = () => b.board.parts.filter((p) => p.kind !== 'picture' && !kindOf(p.kind)?.offboard);

/** Every part gets a place of its own round the microcontroller, the large ones first; what does not fit stays. */
function placeAll() {
  const parts = drawnParts(), before = parts.map((p) => [p, p.at && [...p.at], p.placed]);
  if (!parts.length) return toast('Add parts first', true);
  const attempt = (gap) => {
    const others = b.board.parts.filter((p) => p.at && !parts.includes(p)).map(taken), found = new Map();
    const mcu = freePlace(MCU, others, true, gap);
    if (mcu) others.push({ x: mcu[0], y: mcu[1], w: MCU[0], h: MCU[1] });
    for (const part of [...parts].sort((p, q) => extent(q)[0] * extent(q)[1] - extent(p)[0] * extent(p)[1])) {
      const at = freePlace(extent(part), others, true, gap);
      if (at) { found.set(part, at); others.push(taken({ ...part, at })); }
    }
    return found;
  };
  let best = new Map();
  for (const gap of [4, 2.5, 1.5, 0.6]) { const found = attempt(gap); if (found.size > best.size) best = found; if (best.size === parts.length) break; }
  for (const [part, at] of best) { part.at = at; part.placed = true; }
  b.undoPlace = () => { for (const [p, at, placed] of before) { if (at) p.at = at; else delete p.at; p.placed = placed; } b.undoPlace = null; changed(); renderTools(); renderPart(); };
  changed();
  renderTools();
  renderPart();
  const left = parts.length - best.size;
  toast(left ? `${best.size} parts placed; ${left} do not fit on this board and stayed where they were` : `${parts.length} parts placed`, left > 0);
}

/** Lines from the pins of every part to the microcontroller, round the parts in between. A picture of the wiring, no copper. */
function drawWiring(svg, live) {
  const ns = 'http://www.w3.org/2000/svg', K = 10, layer = document.createElementNS(ns, 'g');    // the router counts in 0.1 mm
  const boxes = new Map();
  for (const s of live) { const part = s.part && partOf(s.part); if (part?.at) { const [w, hh] = extent(part); boxes.set(part.id, { x: part.at[0], y: part.at[1], w, h: hh }); } }
  const mcu = freePlace(MCU, [...boxes.values()], true, 1) || freePlace(MCU, [...boxes.values()], false, 0.5), centre = { x: mcu[0], y: mcu[1], w: MCU[0], h: MCU[1] };
  const wall = (o) => ({ x0: (o.x - o.w / 2) * K, y0: (o.y - o.h / 2) * K, x1: (o.x + o.w / 2) * K, y1: (o.y + o.h / 2) * K });
  const walls = [...boxes.values(), centre].map(wall), tracks = new Tracks(), wires = [];
  // the side of a box that looks at a point, and places along it
  const side = (o, to) => { const dx = (to.x - o.x) / o.w, dy = (to.y - o.y) / o.h; return Math.abs(dx) > Math.abs(dy) ? [Math.sign(dx) || 1, 0] : [0, Math.sign(dy) || 1]; };
  const spot = (o, [dx, dy], share) => (dx ? { x: (o.x + dx * o.w / 2) * K, y: (o.y + (share - 0.5) * o.h) * K } : { x: (o.x + (share - 0.5) * o.w) * K, y: (o.y + dy * o.h / 2) * K });
  for (const [id, o] of boxes) {
    const part = partOf(id), pins = Object.entries(part.pins || {}).filter(([, v]) => v);
    if (part.pin && !pins.some(([, v]) => v === part.pin)) pins.unshift(['pin', part.pin]);
    const out = side(o, centre), into = side(centre, o);
    pins.forEach(([role, pin], k) => wires.push({ part, role, pin: String(pin), S: spot(o, out, (k + 1) / (pins.length + 1)), out, into, order: out[0] ? o.y + (k / 100) : o.x + (k / 100) }));
  }
  for (const [dx, dy] of [[1, 0], [-1, 0], [0, 1], [0, -1]]) {
    const here = wires.filter((w) => w.into[0] === dx && w.into[1] === dy).sort((p, q) => (dx ? p.S.y - q.S.y : p.S.x - q.S.x)), names = [...new Set(here.map((w) => w.pin))];
    for (const w of here) w.T = spot(centre, w.into, (names.indexOf(w.pin) + 1) / (names.length + 1));
  }
  const make = (tag, attrs, title) => { const e = document.createElementNS(ns, tag); for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v); if (title) { const t = document.createElementNS(ns, 'title'); t.textContent = title; e.append(t); } layer.append(e); return e; };
  let missing = 0;
  const length = (w) => Math.hypot(w.S.x - w.T.x, w.S.y - w.T.y), names = [...new Set(wires.map((w) => w.pin))];
  for (const w of wires.sort((p, q) => length(p) - length(q))) {
    const path = routeAround(w.S, w.T, walls, { net: w.pin, tracks, margin: 7, lane: 6, stub: 6, bend: 20, leave: w.out, arrive: w.into.map((v) => -v) });
    if (path) tracks.add(path, w.pin); else missing++;
    make('path', { d: (path || [[w.S.x, w.S.y], [w.T.x, w.T.y]]).map(([x, y], k) => `${k ? 'L' : 'M'}${round2(x / K)} ${round2(y / K)}`).join(''), class: `be-wire ${path ? '' : 'straight'} ${w.part.id === b.selected ? 'sel' : ''}`,
      stroke: `hsl(${Math.round(names.indexOf(w.pin) * 137.5) % 360} 75% 62%)` }, `${w.part.label || w.part.id} · ${w.role}: ${w.pin}`);
  }
  make('rect', { x: centre.x - MCU[0] / 2, y: centre.y - MCU[1] / 2, width: MCU[0], height: MCU[1], rx: 0.5, class: 'be-mcu' }, 'The microcontroller (drawn here for the wiring; its place is not part of the board file)');
  const label = make('text', { x: centre.x, y: centre.y + 0.6, class: 'be-mcu-name' });
  label.textContent = 'MCU';
  svg.append(layer);
  return { wires: wires.length, missing };
}

function addKind(id) {
  const kind = kindOf(id), base = { led: 'led', button: 'button', rgb_led: 'rgb' }[id] || id.replace(/^(tft|oled|lcd)_.*/, '$1').replace(/^display:.*/, 'display').replace(/^actuator:.*/, 'actuator');
  let n = 1;
  while (partOf(`${base}${n}`)) n++;
  const part = { id: `${base}${n}`, kind: id, label: `${kind.title.split(/[,(]/)[0].trim()} ${n}` };
  if (!kind.offboard) { part.at = freePlace(kind.size); part.placed = true; }
  b.board.parts.push(part);
  b.selected = part.id;
  changed();
  renderPart();
  $('be-part').querySelector('[data-role]')?.focus();
}

function remove(part) {
  b.board.parts = b.board.parts.filter((p) => p !== part);
  b.selected = '';
  changed();
}

function renderPins() {
  const pins = [];
  for (const port of b.chip?.gpio || []) {
    const letter = port.match(/(?:port|gpio_?|^p)([a-z])$/i), count = letter ? 16 : 32;
    const name = letter ? (k) => `P${letter[1].toUpperCase()}${k}` : /^(gpio|io_bank0)$/.test(port) ? (k) => `GPIO${k}` : /\d$/.test(port) ? (k) => `P${port.match(/(\d+)$/)[1]}.${k}` : (k) => `${port} ${k}`;
    for (let k = 0; k < count; k++) pins.push(name(k));
  }
  $('be-pinlist').replaceChildren(...pins.map((value) => h('option', { value })));
}

const findingsOf = (id) => [...b.findings, ...b.imported].filter((f) => f.part === id);

function renderList() {
  const rows = b.board.parts.filter((p) => p.kind !== 'picture'), drawn = b.board.parts.length - rows.length;
  $('be-list').replaceChildren(h('div', { class: 'be-row be-head' }, h('h3', {}, `Parts (${rows.length})`), addMenu({ id: 'be-add-list' })), ...rows.map((part) => {
    const worst = b.findings.filter((f) => f.part === part.id).sort((x, y) => SEVERITY[x.level] - SEVERITY[y.level])[0];
    const answer = b.answers && Object.keys(b.answers).some((name) => name === part.id || name.startsWith(`${part.id}_`));
    const mark = part.emulate === false ? '◌' : worst?.level === 'error' ? '✕' : answer ? '✓' : '•';
    return h('div', { class: `be-item ${part.id === b.selected ? 'sel' : ''} ${worst?.level === 'error' ? 'bad' : part.emulate === false ? 'off' : answer ? 'good' : ''}`,
      title: worst?.message || (part.emulate === false ? 'Only drawn: it has no pin yet' : ''), onclick: () => select(part.id) },
    h('i', {}, mark), h('span', {}, part.label || part.id), h('small', {}, kindOf(part.kind)?.title || part.kind));
  }), drawn ? h('small', { class: 'be-note' }, `and ${drawn} chips and connectors that are only drawn`) : '');
}

function select(id) {
  b.selected = id;
  renderCanvas();
  renderList();
  renderPart();
}

const partFindings = (part) => findingsOf(part.id).map((f) => h('p', { class: `be-finding ${f.level}` }, f.message));
// one part: its kind, pins and options
function renderPart() {
  const part = partOf(b.selected), box = $('be-part');
  if (!part) {
    box.replaceChildren(h('h3', {}, 'Part'), h('p', { class: 'be-note' }, b.board.parts.length ? 'Click a part on the board or in the list.' : 'Add the first part:'),
      h('div', { class: 'be-row' }, addMenu({ id: 'be-add-part' })));
    return;
  }
  const kind = kindOf(part.kind) || b.info.kinds[0];
  const set = (key, value) => { if (value === '' || value === undefined) delete part[key]; else part[key] = value; changed(); };
  const only = kind.roles.length === 1 && kind.roles[0].name === 'pin';
  const sensor = part.kind === 'sensor' ? b.info.sensors[part.chip] : null;
  const roles = kind.roles.filter((r) => !(part.kind === 'seven_segment' && /^digit/.test(r.name) && Number(r.name.slice(5)) > Math.max(1, part.digits || 1)))
    .map((role) => {
      const value = only ? part.pin : part.pins?.[role.name] ?? (role.name === 'pin' ? part.pin : undefined);
      const write = (text) => {
        delete part.emulate;
        if (only) { set('pin', text); return; }
        part.pins = { ...(part.pins || {}) };
        if (text) part.pins[role.name] = text; else delete part.pins[role.name];
        changed();
        partAgain();
      };
      const buses = role.what === 'bus' ? [...(b.chip?.i2c || []), ...(b.chip?.spi || [])].filter((name) => !sensor || sensor.buses.some((s) => (b.chip[s] || []).includes(name)))
        : ['i2c', 'spi', 'uart'].includes(role.what) ? b.chip?.[role.what] || [] : null;
      const input = buses ? h('select', { 'data-role': role.name, onchange: (e) => write(e.target.value) }, h('option', { value: '' }, role.required ? 'choose…' : 'none'),
        ...buses.map((name) => h('option', { value: name, selected: name === value }, name)))
        : h('input', { 'data-role': role.name, list: 'be-pinlist', value: value ?? '', placeholder: role.what === 'analog' ? 'PA1 or adc1 1' : role.required ? 'PA5' : 'optional', onchange: (e) => write(e.target.value.trim()) });
      return field(role.title + (role.required ? ' *' : ''), input);
    });
  const options = kind.options.map((option) => {
    const value = part[option.name] ?? (option.name === 'address' && sensor?.address ? `0x${sensor.address.toString(16).toUpperCase()}` : option.default);
    let input;
    if (typeof option.default === 'boolean') input = h('input', { type: 'checkbox', checked: !!value, onchange: (e) => set(option.name, e.target.checked) });
    else if (option.choices.length) {
      const choices = option.choices.includes(value) ? option.choices : [value, ...option.choices];
      input = h('select', { onchange: (e) => { const found = choices.find((c) => String(c) === e.target.value); set(option.name, found); if (option.name === 'chip') { delete part.address; delete part.model; partAgain(); } } },
        ...choices.map((c) => h('option', { value: String(c), selected: c === value }, c === '' ? (option.name === 'chip' && part.model) || 'choose…' : String(c))));
    } else if (typeof option.default === 'number') input = h('input', { type: 'number', step: 'any', value, onchange: (e) => { set(option.name, e.target.value === '' ? undefined : Number(e.target.value)); if (option.name === 'digits') partAgain(); } });
    else input = h('input', { value: value ?? '', onchange: (e) => set(option.name, e.target.value.trim()) });
    return field(option.title, input);
  });
  const number = (key, k, fallback) => h('input', { type: 'number', step: 0.1, 'data-place': `${key}${k}`, value: (part[key] || fallback)[k], onchange: (e) => { const v = [...(part[key] || fallback)]; v[k] = Number(e.target.value); set(key, v); } });
  box.replaceChildren(h('h3', {}, kind.title),
    h('div', { id: 'be-part-findings' }, partFindings(part)),
    field('Kind', h('select', { onchange: (e) => { part.kind = e.target.value; delete part.emulate; changed(); partAgain(); } }, ...GROUPS.map((group) => h('optgroup', { label: group },
      ...b.info.kinds.filter((k) => k.group === group).map((k) => h('option', { value: k.id, selected: k.id === part.kind }, k.title)))))),
    field('Label', h('input', { value: part.label || '', onchange: (e) => set('label', e.target.value.trim()) })),
    field('Id', h('input', { value: part.id, onchange: (e) => { const id = slug(e.target.value); if (partOf(id) && id !== part.id) return toast(`There already is a part called ${id}`, true); part.id = id; b.selected = id; changed(); partAgain(); } }), 'The name of its signals'),
    ...roles, ...options,
    field('Place (mm)', h('span', { class: 'be-row' }, number('at', 0, [0, 0]), number('at', 1, [0, 0]))),
    field('Size (mm)', h('span', { class: 'be-row' }, number('size', 0, kind.size), number('size', 1, kind.size))),
    field('Turned (°)', h('input', { type: 'number', step: 90, value: part.turn || 0, onchange: (e) => set('turn', Number(e.target.value) || undefined) })),
    screenKind(part) ? h('div', { class: 'be-row' }, h('button', { class: 'primary', 'data-screen': part.id, title: 'Design what this display shows in the UI designer, at its real size, as an LVGL screen; then draw it with LVGL and run it on this board in Renode', onclick: () => designScreen(part) }, 'Design the screen (LVGL)…')) : '',            // nothing for a part without a screen
    kind.id === 'picture' ? '' : spiceFields(part, kind),
    h('div', { class: 'be-row be-part-actions' }, addMenu({ id: 'be-add-part' }), h('button', { onclick: () => { const copy = JSON.parse(JSON.stringify(part)); let n = 2; const stem = part.id.replace(/\d+$/, ''); while (partOf(`${stem}${n}`)) n++; copy.id = `${stem}${n}`; copy.label = copy.id; copy.at = [part.at[0] + 8, part.at[1]]; delete copy.pin; delete copy.pins; b.board.parts.push(copy); b.selected = copy.id; changed(); renderPart(); } }, 'Copy'),
      h('button', { onclick: () => remove(part) }, 'Remove')));
}

// -- the screen of a display: designed in the UI workspace (uidesign.js, lvglscreens.py) ----------------------------------
const screenKind = (part) => (kindOf(part.kind)?.group === 'Displays') && (/^display:/.test(part.kind) || /^(tft_|oled)/.test(part.kind));

async function designScreen(part) {
  const button = document.querySelector(`[data-screen="${part.id}"]`);
  if (button) { button.disabled = true; button.textContent = 'Opening the designer…'; }
  try {
    const made = await api('lvgl/design', { board: tidy(), files: b.files, folder: b.folder, part: part.id });
    b.screen = { part: part.id, folder: made.folder };
    $('board-editor').classList.add('hidden');            // kept as it is: "Back to the board" shows it again
    const { openDisplay } = await import('./uidesign.js');
    await openDisplay(made.folder, { fromEditor: true });
    if (made.setup?.firmware?.length) toast(`The screen can be designed and drawn, but not built for this board yet: ${made.setup.firmware.join('; ')}`, true);
  } catch (error) { toast(error.message, true); }
  if (button) { button.disabled = false; button.textContent = 'Design the screen (LVGL)…'; }
}

// back from the designer: the firmware built for the screen becomes the board's firmware
document.addEventListener('screen-done', (e) => {
  if (!b.board || !b.screen) return;
  const { firmware } = e.detail || {};
  if (firmware) {
    const name = `${b.screen.part}-screen.elf`;
    b.files = { ...b.files, [name]: firmware };
    b.board.firmware = name;
    changed();
    toast(`${name} is the board's firmware now: Try in Renode runs it, Save keeps it with the board`);
  }
  $('board-editor').classList.remove('hidden');
  reveal();
  $('board-editor').focus();
  renderBoard();
  renderPart();
});

// -- the picture ------------------------------------------------------------------------------------------------------
function renderDocuments() {
  const board = b.board;
  if (!b.documents.length && !board.mcu) return $('be-docs').replaceChildren();
  const missing = b.documents.some((d) => !d.file && !d.problem && !['page', 'reference'].includes(d.kind)) || !b.documents.length;
  const get = h('button', { onclick: async () => {
    get.disabled = true; get.textContent = 'Fetching…';
    try { const found = await api('board/datasheets', { board }); if (b.board === board) { b.documents = found.documents; if (!found.documents.length) toast('No address of a datasheet is known for its parts', true); } } catch (error) { toast(error.message, true); }
    if (b.board === board) renderDocuments();
  } }, 'Fetch datasheets');
  $('be-docs').replaceChildren(h('h3', {}, 'Documents'), ...documentRows(b.documents), ...(missing ? [get] : []));
}

function renderCanvas() {
  if (!b.panel || b.drag) return;
  b.view?.dispose();
  b.view = null;
  if (b.space && b.solid) {
    const canvas = h('canvas', { class: 'board-space' });
    $('be-canvas').replaceChildren(canvas);
    b.view = boardView(canvas, b.panel, b.solid, { photo: b.photo, camera: b.camera });
    b.camera = b.view.camera;
    canvas.addEventListener('click', (e) => { const n = b.view?.hit(e), part = n === null || n === undefined ? null : b.panel.shapes[n].part; if (part) select(part, false); });
    return;
  }
  const { svg, live } = drawBoard(b.panel, b.photo);
  svg.classList.add('be-svg');
  const ns = 'http://www.w3.org/2000/svg';
  for (const shape of live) {
    if (!shape.part) continue;
    const part = partOf(shape.part);
    if (!part) continue;
    const g = shape.g, pad = 0.6, w = Math.max(shape.w || 2, 1.6) + pad, hh = Math.max(shape.h || 2, 1.6) + pad;
    const box = document.createElementNS(ns, 'rect');
    for (const [k, v] of Object.entries({ x: shape.x - w / 2, y: shape.y - hh / 2, width: w, height: hh, rx: 0.4, fill: 'transparent', class: `be-hit ${part.id === b.selected ? 'sel' : ''}` })) box.setAttribute(k, v);
    if (shape.turn && shape.turn % 180) box.setAttribute('transform', `rotate(${shape.turn} ${shape.x} ${shape.y})`);
    const hit = document.createElementNS(ns, 'g');
    const name = document.createElementNS(ns, 'title');
    name.textContent = part.label || part.id;
    hit.setAttribute('data-part', part.id);
    g.style.pointerEvents = 'none';
    hit.append(name, box);
    svg.append(hit);
    hit.addEventListener('pointerdown', (e) => {
      e.preventDefault();
      hit.setPointerCapture(e.pointerId);
      const matrix = svg.getScreenCTM();
      b.drag = { part, from: [e.clientX, e.clientY], at: [...(part.at || [shape.x, shape.y])], scale: 1 / matrix.a, moved: false };
      $('board-editor').focus({ preventScroll: true });
    });
    hit.addEventListener('pointermove', (e) => {
      const d = b.drag;
      if (!d || d.part !== part) return;
      const dx = (e.clientX - d.from[0]) * d.scale, dy = (e.clientY - d.from[1]) * d.scale;
      if (!d.moved && Math.hypot(e.clientX - d.from[0], e.clientY - d.from[1]) < 4) return;
      d.moved = true;
      d.to = [Math.round((d.at[0] + dx) * 10) / 10, Math.round((d.at[1] + dy) * 10) / 10];
      const shift = `translate(${d.to[0] - d.at[0]} ${d.to[1] - d.at[1]})`;
      hit.setAttribute('transform', shift);
      g.style.translate = `${d.to[0] - d.at[0]}px ${d.to[1] - d.at[1]}px`;
    });
    const drop = () => {
      const d = b.drag;
      b.drag = null;
      if (!d) return;
      if (d.moved) { if (b.undoPlace) { b.undoPlace = null; renderTools(); } part.at = d.to; part.placed = true; b.selected = part.id; changed(); renderPart(); } else select(part.id);
    };
    hit.addEventListener('pointerup', drop);
    hit.addEventListener('pointercancel', drop);
  }
  if (b.wiring && !b.space) drawWiring(svg, live);
  outlineHandles(svg);
  $('be-canvas').replaceChildren(svg);
}

function renderFindings() {
  const all = [...b.findings, ...b.imported.filter((f) => !f.part || partOf(f.part)?.emulate === false || f.level === 'info')];
  const seen = new Set(), rows = all.filter((f) => !seen.has(f.message) && seen.add(f.message)).sort((x, y) => SEVERITY[x.level] - SEVERITY[y.level]);
  $('be-findings').replaceChildren(...(b.result ? [b.result] : []), ...(rows.length ? rows.map((f) => h('p', { class: `be-finding ${f.level}`, onclick: f.part ? () => select(f.part) : null }, f.message))
    : [h('p', { class: 'be-finding ok' }, 'Every part is wired. Try the board in Renode, then save it.')]));
}

const tidy = () => ({ ...b.board, parts: b.board.parts.map(({ placed, ...part }) => part) });

async function check() {
  const button = $('be-check');
  button.disabled = true;
  button.textContent = 'Trying…';
  try {
    const result = await api('board/check', { board: tidy(), files: b.files, folder: b.folder, firmware: b.files[b.board.firmware] || '' });
    b.answers = result.ok ? result.parts : null;
    const count = Object.keys(result.parts).length, console = result.console.filter(Boolean);
    b.result = h('div', { class: `be-finding ${result.ok ? 'ok' : 'error'}` },
      result.ok ? `Renode runs the board: ${count} signals answer${result.firmware ? ', and the firmware starts' : '. Choose a firmware to see it run'}.` : `Renode: ${result.problem}`,
      console.length ? h('pre', {}, console.join('\n')) : null,
      result.messages.length ? h('details', {}, h('summary', {}, `${result.messages.length} messages from Renode`), h('pre', {}, result.messages.join('\n'))) : null);
  } catch (error) { b.result = h('div', { class: 'be-finding error' }, error.message); }
  button.disabled = false;
  button.textContent = 'Try in Renode';
  renderFindings();
  renderList();
  b.result = null;
}

// the placed board the editor was opened from, while it is still on the schematic
const placedFrom = () => (b.node && lab.graph?.nodes.find((n) => n.id === b.node)) || null;

async function save(insert) {
  try {
    const known = lab.partsById?.[`devboard_${b.board.id}`], from = placedFrom();
    if (insert && !b.dirty && b.folder && known) {                                   // nothing to save
      if (from) { close(); lab.selection = { type: 'node', id: from.id }; emit('selection'); return; }
      return await place(known.id);
    }
    const before = b.loadedId;
    const body = { board: tidy(), files: b.files, folder: b.folder, library: b.library, replace: b.loadedId === b.board.id };
    let done;
    try { done = await api('board/save', body); } catch (error) {
      if (!/already is a board/.test(error.message) || !await askSure(`${error.message}\n\nSave over it?`)) throw error;
      done = await api('board/save', { ...body, replace: true });
    }
    lab.parts = done.parts;
    document.dispatchEvent(new CustomEvent('parts-changed'));
    Object.assign(b, { dirty: false, folder: done.folder, loadedId: b.board.id });
    const updated = await refreshPlaced([...new Set([before, b.board.id].filter(Boolean))], done.id);
    toast(`Saved in ${done.folder}${updated.length ? `; ${updated.join(', ')} on the schematic ${updated.length > 1 ? 'are' : 'is'} updated` : ''}${done.plan ? done.plan.problem ? `; ${done.plan.problem}` : done.plan.plan_changed ? '; its pin plan too' : '' : ''}`, Boolean(done.plan?.problem));
    if (!insert) return true;
    if (!lab.graph) { toast('Saved. Open or create a project, then drag the board from "Dev boards".'); return close(); }
    if (from && placedFrom()) { close(); lab.selection = { type: 'node', id: from.id }; emit('selection'); return; }
    await place(done.id);
  } catch (error) { toast(error.message, true); }
}

// What the board itself decides in a placed board's options; the rest (its firmware, port, variables…) the user set.
const FROM_BOARD = new Set(['backend', 'launch', 'machine', 'script', 'board', 'inline_bindings', 'uarts', 'displays', 'speakers', 'microphones', 'can', 'fpga']);

// The boards of the schematic made from this board take its saved parts: their pins, and the LEDs, buttons and
// monitors beside them (a new part gets its companion, a removed one loses it). Their place, wires and firmware stay.
export async function refreshPlaced(ids, partId) {
  const graph = lab.graph;
  if (!graph) return [];
  const nodes = graph.nodes.filter((n) => n.kind === 'instance' && ids.includes(n.spec?.options?.board));
  if (!nodes.length) return [];
  const { deleteNode, regraph } = await import('./ops.js');
  const done = [];
  for (const node of nodes) {
    let made;
    try { made = await api('instantiate', { part: partId, id: node.id, root: graph.root, signals: graph.signals }); } catch (error) { toast(`${node.id}: ${error.message}`, true); continue; }
    const before = node.spec?.options || {}, options = { ...made.node.spec.options };
    for (const [key, value] of Object.entries(before)) if (!FROM_BOARD.has(key) && !(key === 'firmware' && !value)) options[key] = value;
    const wired = Object.fromEntries((node.ports || []).filter((p) => p.signal).map((p) => [p.name, p.signal]));
    node.spec = { ...node.spec, ...made.node.spec, options };
    node.ports = made.node.ports.map((p) => (wired[p.name] ? { ...p, signal: wired[p.name] } : p));
    for (const [name, signal] of Object.entries(made.signals || {})) graph.signals[name] ||= signal;
    const fresh = new Set(Object.keys(made.signals || {})), companions = made.companions || [], kept = new Set(companions.map((c) => c.id));
    for (const { dx = 0, dy = 0, ...companion } of companions) {
      const old = graph.nodes.find((n) => n.id === companion.id);
      if (old) Object.assign(old, { ports: companion.ports, settings: { ...companion.settings, ...(old.settings || {}) }, ...(companion.channels ? { channels: companion.channels } : {}) });
      else graph.nodes.push({ ...companion, x: node.x + dx, y: node.y + dy });
    }
    const gone = (n) => n.id.startsWith(`${node.id}_`) && !kept.has(n.id) && (n.ports || []).some((p) => p.signal)
      && (n.ports || []).every((p) => !p.signal || (p.signal.startsWith(`${node.id}.`) && !fresh.has(p.signal)));
    for (const old of graph.nodes.filter(gone)) deleteNode(old.id);
    done.push(node.id);
  }
  await regraph();
  return done;
}

async function toPins() {
  if ((b.dirty || !b.loadedId) && !await save(false)) return;
  const { id, mcu } = b.board;
  close();
  const { openBoard } = await import('./pins.js');
  await openBoard(id, mcu);
}

/** The board was changed from its pin plan while the editor may have it open. */
export async function boardChanged(id) {
  if (b.loadedId !== id || $('board-editor')?.classList.contains('hidden')) return;
  if (b.dirty) toast(`${id} was changed in the pin configurator while you edit it here: what you save here counts where both changed`, true);
  else await openBoardEditor(id, { node: b.node });
}

export async function place(partId) {
  if (!lab.graph) return toast('Open or create a project first', true);
  const { addPart } = await import('./ops.js');
  const nodes = lab.graph.nodes;
  close();
  const node = await addPart(partId, nodes.length ? Math.min(...nodes.map((n) => n.x)) + 80 : 320, nodes.length ? Math.max(...nodes.map((n) => n.y)) + 160 : 80);
  await showOn(node);
  emit('selection');
}

// The display module that was on the schematic before its board (inspector, "Put on a board…") shows the board's
// frames in place of the display card the board brings along.
async function showOn(board) {
  const screen = b.screen && lab.graph.nodes.find((n) => n.id === b.screen), part = b.added && partOf(b.added);
  b.screen = '';
  if (!screen || !part || !board) return;
  const prefix = `${board.id}.${part.id}`;               // the module's screen, e.g. board1.display1_screen
  const card = lab.graph.nodes.find((n) => n.id !== screen.id && n.part === 'display' && (n.ports[0]?.signal || '').startsWith(prefix));
  if (!card) return;
  const signal = card.ports[0].signal;
  const { deleteNode, regraph } = await import('./ops.js');
  deleteNode(card.id);
  Object.assign(screen.ports[0], { signal, kind: 'event' });   // frames are events: wired through the board's bus node
  screen.settings = { ...screen.settings, rotate: card.settings?.rotate ?? screen.settings?.rotate ?? 0 };
  await regraph();
  toast(`${screen.id} shows ${part.label || part.id} of ${board.id}`);
}

// a display module saved or deleted (displaybuilder.js): its part kind comes or goes
document.addEventListener('displays-changed', async () => {
  if (!b.info || $('board-editor')?.classList.contains('hidden')) return;
  try { b.info = { ...b.info, kinds: (await api('boards')).kinds }; if (b.board) { renderTools(); renderPart(); } } catch { /* the next opening reads them */ }
});
