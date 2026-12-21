// embeddyn Lab: the board editor ("+ Board…"). Brings a real board into the Lab: from its KiCad layout, its CubeMX
// project, a board Renode knows, or a photo and a few clicks. Each part gets its pins, the board is tried in Renode and
// saved as a dev board (boardkit, gui/boards.py).
import { api, emit, state as lab, toast } from './store.js';
import { drawBoard } from './boardpanel.js';
import { boardView } from './board3d.js';
import { documentRows } from './boarddocs.js';
import { librariesCard, libraryChoice } from './libraries.js';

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
          h('button', { id: 'be-save', onclick: () => save(false) }, 'Save'),
          h('button', { id: 'be-insert', class: 'primary', onclick: () => save(true) }, 'Save and add to the schematic'),
          h('button', { id: 'be-close', title: 'Close', onclick: () => leave(close) }, '✕'))),
      h('div', { id: 'be-body' })),
    h('datalist', { id: 'be-pins' }), h('datalist', { id: 'be-chips' }));
  document.body.append(root);
  root.addEventListener('keydown', (e) => {
    e.stopPropagation();                                  // the schematic's shortcuts stay out of it
    if (e.target.matches('input, select, textarea')) return;
    if (e.key === 'Escape') leave(close);
    const part = partOf(b.selected), move = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[e.key];
    if (part && move) { e.preventDefault(); part.at = part.at.map((v, k) => Math.round((v + move[k] * (e.shiftKey ? 0.1 : 1)) * 100) / 100); changed(); }
    if (part && (e.key === 'Delete' || e.key === 'Backspace')) { e.preventDefault(); remove(part); }
  });
}

function leave(then) {
  if (b.dirty && !confirm('Discard the changes to this board?')) return;
  b.dirty = false;
  then();
}

function close() { $('board-editor').classList.add('hidden'); }

// `add`: a part kind put on the board as soon as one is open (the display editor's "Put on a board…")
// `screen`: the schematic node of that display module, which then shows the frames of the placed board
// `node`: the placed board this was opened from (inspector "Edit the board"): saving updates it instead of adding one
export async function openBoardEditor(id = '', { add = '', screen = '', node = '' } = {}) {
  build();
  b.pending = add;
  b.screen = add ? screen : '';
  b.node = id ? node : '';
  $('board-editor').classList.remove('hidden');
  $('board-editor').tabIndex = -1;
  $('board-editor').focus();
  $('be-body').replaceChildren(h('div', { class: 'be-wait' }, 'Reading the chips and boards of Renode…'));
  try { b.info = await api('boards'); } catch (error) { $('be-body').replaceChildren(h('div', { class: 'be-wait' }, error.message)); return; }
  $('be-chips').replaceChildren(...b.info.platforms.filter((p) => p.kind === 'chip').map((p) => h('option', { value: p.name.toUpperCase() })));
  if (id) await openSaved(id); else start();
}

// -- where a board comes from -----------------------------------------------------------------------------------------
function start() {
  b.board = null;
  b.node = '';
  for (const id of ['be-start', 'be-check', 'be-save', 'be-insert']) $(id).hidden = true;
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
  const blank = () => edit({ board: { id: 'my_board', name: 'My board', mcu: chip.value.trim(), size: [80, 50], parts: [] }, findings: [], files: {} }, true);
  const card = (title, text, ...rest) => h('section', { class: 'be-card' }, h('h3', {}, title), h('p', {}, text), ...rest);
  const photo = h('input', { type: 'file', id: 'be-photo-start', accept: 'image/*', onchange: async () => {
    const file = photo.files[0];
    if (!file) return;
    await edit({ board: { id: slug(file.name.replace(/\.\w+$/, '')), name: file.name.replace(/\.\w+$/, ''), mcu: '', parts: [] }, findings: [], files: {} }, true);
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
      ...mine.map((row) => h('div', { class: 'be-row' }, h('button', { onclick: () => openSaved(row.id) }, row.name), h('small', {}, row.error || row.mcu || ''),
        row.library ? h('small', { class: 'be-library', title: row.folder }, named[row.library] || row.library) : null,
        row.mine ? h('button', { title: 'Delete this board', onclick: async () => {
          if (!confirm(`Delete the board "${row.name}" and its folder?\n${row.folder}`)) return;
          try { const done = await api('board/delete', { id: row.folder.split(/[\\/]/).pop(), library: row.library }); lab.parts = done.parts; document.dispatchEvent(new CustomEvent('parts-changed')); openBoardEditor(); } catch (error) { toast(error.message, true); }
        } }, 'Delete') : h('small', {}, 'comes with embeddyn or the project')))) : null,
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
    dirty, photo: true, answers: null, documents: found.documents || (found.board.documents || []).map((d) => ({ ...d, href: d.url })), solid: null });
  b.board.parts ||= [];
  for (const id of ['be-start', 'be-check', 'be-save', 'be-insert']) $(id).hidden = false;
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
  else for (const k of [0, 1]) {                           // someone types in it: only the place may be new
    const field = $('be-part').querySelector(`[data-place=at${k}]`), part = partOf(b.selected);
    if (field && part?.at && field !== document.activeElement) field.value = part.at[k];
  }
  if (!$('be-board').contains(document.activeElement)) renderBoard();
}

const field = (label, input, hint = '') => h('label', { class: 'be-field', title: hint }, h('span', {}, label), input);

function renderBoard() {
  const board = b.board;
  const text = (key, attrs = {}) => h('input', { value: board[key] ?? '', 'data-key': key, onchange: (e) => { board[key] = e.target.value.trim(); changed(); }, ...attrs });
  const size = (k) => h('input', { type: 'number', min: 5, step: 0.1, value: (board.size || [80, 50])[k], onchange: (e) => { board.size = [...(board.size || [80, 50])]; board.size[k] = Number(e.target.value) || 10; board.outline = undefined; changed(); } });
  const platforms = h('select', { id: 'be-platform', onchange: (e) => { board.platform = e.target.value; board.console = ''; changed(); } },
    h('option', { value: '' }, board.mcu ? 'the one closest to the name' : 'choose…'),
    ...['chip', 'board'].map((kind) => h('optgroup', { label: kind === 'chip' ? 'Chips' : 'Boards' }, ...b.info.platforms.filter((p) => p.kind === kind)
      .map((p) => h('option', { value: p.platform, selected: p.platform === board.platform }, `${p.name} (${p.vendor || p.kind})`)))));
  const consoles = h('select', { onchange: (e) => { board.console = e.target.value; changed(); } }, h('option', { value: '' }, 'the first one'),
    ...(b.chip?.uart || []).map((name) => h('option', { value: name, selected: name === board.console }, name)));
  const photo = h('input', { type: 'file', accept: 'image/*', onchange: () => photo.files[0] && addPhoto(photo.files[0]) });
  $('be-board').replaceChildren(h('h3', {}, 'Board'),
    field('Name', h('input', { value: board.name || '', onchange: (e) => { const own = slug(board.name || 'my_board') === board.id || board.id === 'my_board'; board.name = e.target.value.trim(); if (own) board.id = slug(board.name); changed(); renderBoard(); } })),
    field('Id', text('id'), 'Letters, digits and _: the name of its signals and of its folder'),
    libraryChoice(b.info.libraries, b.library, (id) => { b.library = id; b.dirty = true; }, field) || '',
    field('Microcontroller', text('mcu', { list: 'be-chips', onchange: (e) => { board.mcu = e.target.value.trim(); board.platform = ''; board.console = ''; changed(); renderBoard(); } })),
    field('Renode model', platforms, 'What emulates the microcontroller'),
    field('Console', consoles, 'The serial port shown in the board\'s serial monitor'),
    field('Size (mm)', h('span', { class: 'be-row' }, size(0), '×', size(1))),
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

async function addPhoto(file) {
  toast('Straightening the photo…');
  try {
    const [width, height] = b.board.size || [0, 0], sized = b.board.parts.some((p) => p.at) || b.board.outline;
    const made = await api('board/photo', { name: file.name, data: await base64(file), width: sized ? width : 0, height: sized ? height : 0 });
    b.board.photo = 'photo.jpg';
    b.files['photo.jpg'] = made.file;
    if (made.size && !sized) b.board.size = made.size;
    if (made.notes?.length) b.imported = [...b.imported, ...made.notes.map((message) => ({ level: 'info', part: '', message }))];
    changed();
    renderBoard();
  } catch (error) { toast(error.message, true); }
}

function renderTools() {
  const add = h('select', { id: 'be-add', onchange: () => {
    if (add.value === '+display') document.dispatchEvent(new CustomEvent('display-editor'));
    else if (add.value) addKind(add.value);
    add.value = '';
  } }, h('option', { value: '' }, '＋ Add a part…'),
    ...GROUPS.map((group) => h('optgroup', { label: group }, ...b.info.kinds.filter((k) => k.group === group).map((k) => h('option', { value: k.id }, k.title)),
      group === 'Displays' ? h('option', { value: '+display' }, '＋ New display module (controller, touch, pins, 3-D)…') : null)));
  $('be-tools').replaceChildren(add,
    h('label', {}, h('input', { type: 'checkbox', checked: b.photo, onchange: (e) => { b.photo = e.target.checked; renderCanvas(); } }), ' photo'),
    h('label', { title: 'Drag to turn it, wheel to zoom, shift-drag to move' }, h('input', { type: 'checkbox', id: 'be-space', checked: !!b.space, onchange: (e) => { b.space = e.target.checked; renderCanvas(); } }), ' 3-D'),
    h('small', {}, 'Click a part to edit it, drag it to its place, arrow keys move it 1 mm (with Shift 0.1 mm).'),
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

function addKind(id) {
  const kind = kindOf(id), base = { led: 'led', button: 'button', rgb_led: 'rgb' }[id] || id.replace(/^(tft|oled|lcd)_.*/, '$1').replace(/^display:.*/, 'display').replace(/^actuator:.*/, 'actuator');
  let n = 1;
  while (partOf(`${base}${n}`)) n++;
  const part = { id: `${base}${n}`, kind: id, label: `${kind.title.split(/[,(]/)[0].trim()} ${n}` };
  if (!kind.offboard) {                                  // the middle, or the next free place from it: not on top of another part
    const [w, hh] = b.board.size || [80, 50], taken = (x, y) => b.board.parts.some((p) => p.at && Math.abs(p.at[0] - x) < 5 && Math.abs(p.at[1] - y) < 5);
    let [x, y] = [Math.round(w / 2), Math.round(hh / 2)];
    for (let k = 0; k < 200 && taken(x, y); k++) { x += 6; if (x > w - 3) { x = 4; y = y + 6 > hh - 3 ? 4 : y + 6; } }
    part.at = [x, y]; part.placed = true;
  }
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
  $('be-pins').replaceChildren(...pins.map((value) => h('option', { value })));
}

const findingsOf = (id) => [...b.findings, ...b.imported].filter((f) => f.part === id);

function renderList() {
  const rows = b.board.parts.filter((p) => p.kind !== 'picture'), drawn = b.board.parts.length - rows.length;
  $('be-list').replaceChildren(h('h3', {}, `Parts (${rows.length})`), ...rows.map((part) => {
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

// one part: its kind, pins and options
function renderPart() {
  const part = partOf(b.selected), box = $('be-part');
  if (!part) {
    box.replaceChildren(h('h3', {}, 'Part'), h('p', { class: 'be-note' }, b.board.parts.length ? 'Click a part on the board or in the list.' : 'Add the first part with "＋ Add a part…" above the board.'));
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
        renderPart();
      };
      const buses = role.what === 'bus' ? [...(b.chip?.i2c || []), ...(b.chip?.spi || [])].filter((name) => !sensor || sensor.buses.some((s) => (b.chip[s] || []).includes(name)))
        : ['i2c', 'spi', 'uart'].includes(role.what) ? b.chip?.[role.what] || [] : null;
      const input = buses ? h('select', { 'data-role': role.name, onchange: (e) => write(e.target.value) }, h('option', { value: '' }, role.required ? 'choose…' : 'none'),
        ...buses.map((name) => h('option', { value: name, selected: name === value }, name)))
        : h('input', { 'data-role': role.name, list: 'be-pins', value: value ?? '', placeholder: role.what === 'analog' ? 'PA1 or adc1 1' : role.required ? 'PA5' : 'optional', onchange: (e) => write(e.target.value.trim()) });
      return field(role.title + (role.required ? ' *' : ''), input);
    });
  const options = kind.options.map((option) => {
    const value = part[option.name] ?? (option.name === 'address' && sensor?.address ? `0x${sensor.address.toString(16).toUpperCase()}` : option.default);
    let input;
    if (typeof option.default === 'boolean') input = h('input', { type: 'checkbox', checked: !!value, onchange: (e) => set(option.name, e.target.checked) });
    else if (option.choices.length) {
      const choices = option.choices.includes(value) ? option.choices : [value, ...option.choices];
      input = h('select', { onchange: (e) => { const found = choices.find((c) => String(c) === e.target.value); set(option.name, found); if (option.name === 'chip') { delete part.address; delete part.model; renderPart(); } } },
        ...choices.map((c) => h('option', { value: String(c), selected: c === value }, c === '' ? (option.name === 'chip' && part.model) || 'choose…' : String(c))));
    } else if (typeof option.default === 'number') input = h('input', { type: 'number', step: 'any', value, onchange: (e) => { set(option.name, e.target.value === '' ? undefined : Number(e.target.value)); if (option.name === 'digits') renderPart(); } });
    else input = h('input', { value: value ?? '', onchange: (e) => set(option.name, e.target.value.trim()) });
    return field(option.title, input);
  });
  const number = (key, k, fallback) => h('input', { type: 'number', step: 0.1, 'data-place': `${key}${k}`, value: (part[key] || fallback)[k], onchange: (e) => { const v = [...(part[key] || fallback)]; v[k] = Number(e.target.value); set(key, v); } });
  box.replaceChildren(h('h3', {}, kind.title),
    ...findingsOf(part.id).map((f) => h('p', { class: `be-finding ${f.level}` }, f.message)),
    field('Kind', h('select', { onchange: (e) => { part.kind = e.target.value; delete part.emulate; changed(); renderPart(); } }, ...GROUPS.map((group) => h('optgroup', { label: group },
      ...b.info.kinds.filter((k) => k.group === group).map((k) => h('option', { value: k.id, selected: k.id === part.kind }, k.title)))))),
    field('Label', h('input', { value: part.label || '', onchange: (e) => set('label', e.target.value.trim()) })),
    field('Id', h('input', { value: part.id, onchange: (e) => { const id = slug(e.target.value); if (partOf(id) && id !== part.id) return toast(`There already is a part called ${id}`, true); part.id = id; b.selected = id; changed(); renderPart(); } }), 'The name of its signals'),
    ...roles, ...options,
    field('Place (mm)', h('span', { class: 'be-row' }, number('at', 0, [0, 0]), number('at', 1, [0, 0]))),
    field('Size (mm)', h('span', { class: 'be-row' }, number('size', 0, kind.size), number('size', 1, kind.size))),
    field('Turned (°)', h('input', { type: 'number', step: 90, value: part.turn || 0, onchange: (e) => set('turn', Number(e.target.value) || undefined) })),
    screenKind(part) ? h('div', { class: 'be-row' }, h('button', { class: 'primary', 'data-screen': part.id, title: 'Design what this display shows in the UI designer, at its real size, as an LVGL screen; then draw it with LVGL and run it on this board in Renode', onclick: () => designScreen(part) }, 'Design the screen (LVGL)…')) : '',            // nothing for a part without a screen
    h('div', { class: 'be-row' }, h('button', { onclick: () => { const copy = JSON.parse(JSON.stringify(part)); let n = 2; const stem = part.id.replace(/\d+$/, ''); while (partOf(`${stem}${n}`)) n++; copy.id = `${stem}${n}`; copy.label = copy.id; copy.at = [part.at[0] + 8, part.at[1]]; delete copy.pin; delete copy.pins; b.board.parts.push(copy); b.selected = copy.id; changed(); renderPart(); } }, 'Copy'),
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
      if (d.moved) { part.at = d.to; part.placed = true; b.selected = part.id; changed(); renderPart(); } else select(part.id);
    };
    hit.addEventListener('pointerup', drop);
    hit.addEventListener('pointercancel', drop);
  }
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
      if (!/already is a board/.test(error.message) || !confirm(`${error.message}\n\nSave over it?`)) throw error;
      done = await api('board/save', { ...body, replace: true });
    }
    lab.parts = done.parts;
    document.dispatchEvent(new CustomEvent('parts-changed'));
    Object.assign(b, { dirty: false, folder: done.folder, loadedId: b.board.id });
    const updated = await refreshPlaced([...new Set([before, b.board.id].filter(Boolean))], done.id);
    toast(`Saved in ${done.folder}${updated.length ? `; ${updated.join(', ')} on the schematic ${updated.length > 1 ? 'are' : 'is'} updated` : ''}`);
    if (!insert) return;
    if (!lab.graph) { toast('Saved. Open or create a project, then drag the board from "Dev boards".'); return close(); }
    if (from && placedFrom()) { close(); lab.selection = { type: 'node', id: from.id }; emit('selection'); return; }
    await place(done.id);
  } catch (error) { toast(error.message, true); }
}

// What the board itself decides in a placed board's options; the rest (its firmware, port, variables…) the user set.
const FROM_BOARD = new Set(['backend', 'launch', 'machine', 'script', 'board', 'inline_bindings', 'uarts', 'displays', 'speakers', 'microphones', 'can', 'fpga']);

// The boards of the schematic made from this board take its saved parts: their pins, and the LEDs, buttons and
// monitors beside them (a new part gets its companion, a removed one loses it). Their place, wires and firmware stay.
async function refreshPlaced(ids, partId) {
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

async function place(partId) {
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

document.addEventListener('click', (e) => { if (e.target.closest('#btn-board')) openBoardEditor(); });
// a display module saved or deleted (displaybuilder.js): its part kind comes or goes
document.addEventListener('displays-changed', async () => {
  if (!b.info || $('board-editor')?.classList.contains('hidden')) return;
  try { b.info = { ...b.info, kinds: (await api('boards')).kinds }; if (b.board) { renderTools(); renderPart(); } } catch { /* the next opening reads them */ }
});
