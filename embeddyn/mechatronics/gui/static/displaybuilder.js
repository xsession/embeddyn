// embeddyn Lab: the display editor ("+ Display…"). A display module by hand: the glass and its controller chip, the parts
// on the module (a touch panel, the backlight, buttons), its connector pin by pin, and its 3-D look: drawn from its sizes
// or a model file of its own (.wrl, .stl, .obj, .glb). Saved as <id>.display.yaml (boardkit/displays.py); boards then
// have it as the part kind display:<id>, which the board editor (boardbuilder.js) offers among the displays.
import { entries, entry, lookOfDisplay, viewSwitch } from './partviews.js';
import { askSure } from './browse.js';
import { api, state as lab, toast } from './store.js';
import { drawBoard } from './boardpanel.js';
import { boardView } from './board3d.js';
import { libraryChoice, unusedId } from './libraries.js';
import { refill } from './refill.js';

const $ = (id) => document.getElementById(id);
const SEVERITY = { error: 0, warning: 1, info: 2 };
const POWER = [['power', 'power (VCC)'], ['ground', 'ground'], ['nc', 'not connected']];
const d = { info: null, doc: null, loadedId: '', upload: '', library: null, dirty: false, view: null, space: false, shown: null, drag: null, timer: 0, preview: null, order: 0 };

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
const field = (label, input, hint) => h('label', { class: 'be-field', title: hint || null }, h('span', {}, label), input);
const kindOf = (id) => [...(d.info?.controllers || []), ...(d.info?.parts || [])].find((k) => k.id === id);
const slug = (text) => { const s = String(text).toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_+|_+$/g, ''); return /^[a-z]/.test(s) ? s : `display_${s}`.replace(/_$/, ''); };
const round = (v) => Math.round(v * 100) / 100;
const base64 = async (file) => {
  const bytes = new Uint8Array(await file.arrayBuffer());
  let text = '';
  for (let i = 0; i < bytes.length; i += 0x8000) text += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
  return btoa(text);
};

const GLASS = { tft_st7789: [240, 240], lcd_nokia: [84, 48] };      // controllers whose title does not say it

/** Pixels of the glass: the controller's width/height options, else the size in its title (240 × 320). */
function pixels(doc = d.doc) {
  const kind = kindOf(doc.controller.kind), options = doc.controller.options || {};
  const of = (name) => Number(options[name] ?? kind?.options.find((o) => o.name === name)?.default) || 0;
  const said = /(\d+)\s*[×x]\s*(\d+)/.exec(kind?.title || '')?.slice(1).map(Number) || GLASS[doc.controller.kind] || [];
  return [of('width') || said[0] || 128, of('height') || said[1] || 64];
}

// -- the window ------------------------------------------------------------------------------------------------------
function build() {
  if ($('display-editor')) return;
  const root = h('div', { id: 'display-editor', class: 'modal hidden', role: 'dialog', 'aria-label': 'Display editor' },
    h('div', { class: 'be-box' },
      h('div', { class: 'modal-head' }, h('b', { id: 'de-title' }, 'Display editor'),
        h('span', { class: 'be-actions' },
          h('button', { id: 'de-start', onclick: () => leave(start) }, 'All displays'),
          h('button', { id: 'de-text', title: 'The module as its .display.yaml', onclick: showText }, 'As text'),
          h('button', { id: 'de-save', onclick: save }, 'Save'),
          h('button', { id: 'de-board', class: 'primary', title: 'Save it, then choose a board for it (one of yours, a board Renode knows or a new one): the board editor adds it there, you wire its pins, and the board goes to the schematic', onclick: putOnBoard }, 'Put on a board…'),
          h('button', { class: 'be-x', title: 'Close', onclick: () => leave(close) }, '✕'))),
      h('div', { id: 'de-body' })));
  (document.getElementById('ps-stage') || document.body).append(root);      // the stage of Add component (partstudio.js)
  root.addEventListener('keydown', (e) => {
    e.stopPropagation();                                  // the schematic's shortcuts stay out of it
    if (e.key === 'Escape' && !e.target.matches('input, select, textarea')) leave(close);
  });
}

async function leave(then) {
  if (d.dirty && !await askSure('Discard the changes to this display?')) return;
  d.dirty = false;
  then();
}

/** What the window around it asks (partstudio.js): is something begun, is it not saved, and may it be left. */
export const session = { element: 'display-editor', editing: () => Boolean(d.doc), dirty: () => Boolean(d.doc && d.dirty), leave, restart: () => leave(start) };
const reveal = () => document.dispatchEvent(new CustomEvent('part-studio', { detail: 'display' }));

function close() {
  d.view?.dispose(); d.view = null;
  $('display-editor').classList.add('hidden');
}

export async function openDisplayEditor(id = '', controller = '') {
  build();
  if (session.dirty() && !await askSure('Discard the changes to this display?')) {      // begun earlier and kept
    $('display-editor').classList.remove('hidden');
    return reveal();
  }
  d.dirty = false;
  $('display-editor').classList.remove('hidden');
  reveal();
  $('display-editor').tabIndex = -1;
  $('display-editor').focus();
  $('de-body').replaceChildren(h('div', { class: 'be-wait' }, 'Reading the display modules…'));
  try { d.info = await api('displays'); } catch (error) { $('de-body').replaceChildren(h('div', { class: 'be-wait' }, error.message)); return; }
  if (id) await openSaved(id); else if (controller) fresh(controller); else start();
}

// -- the list and a new one ------------------------------------------------------------------------------------------
function start() {
  d.doc = null; d.loadedId = ''; d.upload = '';
  d.view?.dispose(); d.view = null;
  for (const id of ['de-start', 'de-text', 'de-save', 'de-board']) $(id).hidden = true;
  $('de-title').textContent = 'Display modules';
  const pick = h('select', { id: 'de-new-kind' }, h('option', { value: '' }, 'choose the controller chip…'),
    ...d.info.controllers.map((k) => h('option', { value: k.id }, k.title)));
  const name = h('input', { id: 'de-new-name', placeholder: 'e.g. 3.5 in TFT with touch' });
  const card = (title, text, ...rest) => h('section', { class: 'be-card' }, h('h3', {}, title), h('p', {}, text), ...rest);
  const rows = d.info.displays.map((row) => entry({ look: row.error ? null : lookOfDisplay(row.id), name: row.name || row.id, text: row.error || [kindOf(row.controller)?.title || row.controller, ...(row.peripherals || []).map((k) => kindOf(k)?.title || k)].join(' + '), facts: [row.library || '', row.mine ? 'yours' : 'comes with it'],
    attrs: { onclick: () => openSaved(row.id), title: row.mine ? row.file : 'Comes with embeddyn or the project: open it and save a copy' }, actions: [row.error ? null : h('button', { title: 'Choose a board for it: the board editor adds it there, and the board goes to the schematic', onclick: () => boardFor(row.id) }, 'Put on a board…'),
    row.mine ? h('button', { title: 'Delete this display module', onclick: async () => {
      if (!await askSure(`Delete the display module "${row.name}"?\n${row.file}\nBoards that use it will no longer load it.`)) return;
      try { d.info = { ...d.info, ...(await api('displaymod/delete', { id: row.id })) }; changedOutside(); start(); } catch (error) { toast(error.message, true); }
    } }, 'Delete') : null].filter(Boolean) }));
  $('de-body').replaceChildren(h('div', { class: 'be-start' }, h('div', { class: 'pv-bar be-wide' }, viewSwitch()),
    card('A new display module', 'Choose the chip that drives the glass. Then add what else is on the module (touch panel, backlight, buttons), name its connector pins and give it a 3-D look.',
      field('Controller', pick), field('Name', name),
      h('div', { class: 'be-row' }, h('button', { class: 'primary', onclick: () => { if (!pick.value) return toast('Choose the controller chip first', true); fresh(pick.value, name.value.trim()); } }, 'Start'))),
    card('How a board uses it', `A display goes to the schematic on a board: "Put on a board…" (here, or on a module above) opens the board editor with it added. A saved module is also a part of the board editor ("＋ Board…", Add a part → Displays). There you say which pins and buses of the microcontroller its connector goes to; the display, its touch panel and the rest are then emulated together. Your own are kept in ${d.info.folder}.`),
    h('section', { class: 'be-card be-wide' }, h('h3', {}, `Display modules (${d.info.displays.length})`), rows.length ? entries(rows) : h('p', {}, 'None yet.'))));
  pick.focus();
}

/** A new module around a controller: a glass the controller's size, a board a bit larger, the connector filled in. */
function fresh(controller, name = '') {
  const kind = kindOf(controller);
  const [gw, gh] = kind.size, size = [round(gw + 6), round(gh + 14)];
  const title = name || kind.title.split(',')[0];
  d.doc = { id: unusedId(slug(title), d.info.displays), name: title, text: '', controller: { kind: controller, options: {} }, peripherals: [],
    module: { size, thickness: 1.6, color: '#1d3f8f', stand: 0 }, glass: { at: [3, 4], size: [gw, gh], bezel: 1.0, rotate: 0 },
    connector: { at: [0, 0], pitch: 2.54, direction: 'right', style: 'pins' }, pins: [] };
  fillPins();
  d.loadedId = ''; d.upload = ''; d.library = null;
  edit(true);
}

async function openSaved(id) {
  try {
    const found = await api(`display-module?id=${encodeURIComponent(id)}`);
    d.doc = found.doc; d.loadedId = found.mine ? id : ''; d.upload = ''; d.library = null;
    if (!found.mine) { d.doc.id = `${id}_copy`; d.doc.name = `${d.doc.name} (copy)`; toast('This one comes with embeddyn: you edit a copy of your own'); }
    edit(!found.mine, found);
  } catch (error) { toast(error.message, true); }
}

// -- the connector ----------------------------------------------------------------------------------------------------
/** Every role of every part on the module, as connector targets: [[value, label, required]]. */
function targets() {
  const out = [];
  for (const part of [{ id: 'screen', kind: d.doc.controller.kind }, ...d.doc.peripherals]) {
    for (const role of kindOf(part.kind)?.roles || []) out.push([`${part.id}.${role.name}`, `${part.id}: ${role.title}`, role.required, role.what]);
  }
  return out;
}

/** Pin names for every role that no pin carries yet: VCC and GND, the screen's, then the other parts' (an I2C part
 *  shares the screen's SCL/SDA when both are on I2C). */
function fillPins() {
  const doc = d.doc, used = new Set(doc.pins.flatMap((p) => p.to));
  const add = (name, to) => {
    const same = doc.pins.find((p) => p.name === name);
    if (same) { if (!same.to.includes(to)) same.to.push(to); } else doc.pins.push({ name, to: [to] });
    used.add(to);
  };
  if (!doc.pins.some((p) => p.to.includes('power'))) add('VCC', 'power');
  if (!doc.pins.some((p) => p.to.includes('ground'))) add('GND', 'ground');
  const screenBus = kindOf(doc.controller.kind)?.roles.find((r) => r.name === 'bus')?.what;
  for (const part of [{ id: 'screen', kind: doc.controller.kind }, ...doc.peripherals]) {
    const prefix = part.id === 'screen' ? '' : `${part.id.toUpperCase()}_`;
    for (const role of kindOf(part.kind)?.roles || []) {
      const to = `${part.id}.${role.name}`;
      if (used.has(to)) continue;
      if (['spi', 'i2c', 'bus'].includes(role.what)) {
        const i2c = role.what === 'i2c' || (role.what === 'bus' && /0x/.test(String(doc.controller.options?.address || kindOf(part.kind)?.options.find((o) => o.name === 'address')?.default || '')));
        if (part.id !== 'screen' && i2c && (screenBus === 'i2c' || screenBus === 'bus')) { add('SCL', to); add('SDA', to); continue; }
        const names = i2c ? ['SCL', 'SDA'] : ['SCK', 'MOSI', 'MISO'];
        for (const n of names) add(`${prefix}${n}`, to);
      } else add(`${prefix}${{ dc: 'DC', cs: 'CS', reset: 'RES', rst: 'RST', int: 'INT', pin: part.id === 'light' ? 'LED' : 'PIN' }[role.name] || role.name.toUpperCase()}`, to);
    }
  }
  placeConnector();
}

/** The connector along the module's bottom edge (or its side), centred. */
function placeConnector() {
  const doc = d.doc, [w, hh] = doc.module.size, n = Math.max(1, doc.pins.length), pitch = doc.connector.pitch || 2.54;
  doc.connector.at = doc.connector.direction === 'down' ? [round(w - 2.5), round(Math.max(2, (hh - (n - 1) * pitch) / 2))]
    : [round(Math.max(2, (w - (n - 1) * pitch) / 2)), round(hh - 2.5)];
}

// -- editing ----------------------------------------------------------------------------------------------------------
function changed(again = true) {
  d.dirty = true;
  clearTimeout(d.timer);
  d.timer = setTimeout(refresh, again ? 200 : 0);
}

function edit(dirty, ready = null) {
  for (const id of ['de-start', 'de-text', 'de-save', 'de-board']) $(id).hidden = false;
  d.dirty = dirty;
  $('de-title').textContent = `Display module: ${d.doc.name || d.doc.id}`;
  $('de-body').replaceChildren(h('div', { class: 'be-edit de-edit' },
    h('div', { class: 'be-side', id: 'de-left' }),
    h('div', { class: 'be-main' }, h('div', { class: 'be-row de-tools', id: 'de-tools' }), h('div', { id: 'de-canvas' })),
    h('div', { class: 'be-side', id: 'de-right' })));
  fillLeft(); fillRight(); renderTools();
  if (ready?.panel) show(ready); else refresh();
}

function number(get, set, step = 0.1) {
  return h('input', { type: 'number', step, value: get(), onchange: (e) => { set(e.target.value === '' ? 0 : Number(e.target.value)); changed(); } });
}

function pair(obj, key, step = 0.1, after = null) {
  return h('span', { class: 'be-row' }, number(() => obj[key][0], (v) => { obj[key] = [v, obj[key][1]]; after?.(); }, step), '×',
    number(() => obj[key][1], (v) => { obj[key] = [obj[key][0], v]; after?.(); }, step));
}

function optionFields(kind, options, onchange) {
  return (kind?.options || []).filter((o) => o.name !== 'screen').map((option) => {
    const value = options[option.name] ?? option.default;
    const set = (v) => { if (v === '' || v === undefined || v === option.default) delete options[option.name]; else options[option.name] = v; onchange(); };
    let input;
    if (typeof option.default === 'boolean') input = h('input', { type: 'checkbox', checked: !!value, onchange: (e) => set(e.target.checked) });
    else if (option.choices.length) input = h('select', { onchange: (e) => set(option.choices.find((c) => String(c) === e.target.value)) },
      ...option.choices.map((c) => h('option', { value: String(c), selected: c === value }, String(c))));
    else if (typeof option.default === 'number') input = h('input', { type: 'number', step: 'any', value, onchange: (e) => set(e.target.value === '' ? undefined : Number(e.target.value)) });
    else input = h('input', { value: value ?? '', onchange: (e) => set(e.target.value.trim()) });
    return field(option.title, input);
  });
}

const LEFT = {}, RIGHT = {};
function renderLeft() { const { doc } = d; refill(LEFT, { box: () => $('de-left'), still: () => d.doc === doc && doc, fill: fillLeft }); }
function renderRight() { const { doc } = d; refill(RIGHT, { box: () => $('de-right'), still: () => d.doc === doc && doc, fill: fillRight }); }
function fillLeft() {
  const doc = d.doc, kind = kindOf(doc.controller.kind);
  const model = doc.model;
  const file = h('input', { type: 'file', id: 'de-model', accept: [...d.info.models, '.zip'].join(','), onchange: async (e) => {
    const chosen = e.target.files[0];
    if (!chosen) return;
    toast(`Reading ${chosen.name}…`);
    try {
      const made = await api('displaymod/upload', { name: chosen.name, data: await base64(chosen) });
      d.upload = made.upload;
      doc.model = { file: made.upload, scale: made.scale, rotate: [0, 0, 0], offset: [0, 0, 0] };
      toast(`${made.upload}: ${made.triangles} triangles, ${made.box.map((v) => round(v * made.scale)).join(' × ')} mm at scale ${made.scale}`);
      if (!d.space) d.space = true;
      changed(false); renderLeft(); renderTools();
    } catch (error) { toast(error.message, true); }
  } });
  const triple = (key, step) => h('span', { class: 'be-row' }, ...[0, 1, 2].map((k) => number(() => model[key][k], (v) => { const t = [...model[key]]; t[k] = v; model[key] = t; }, step)));
  $('de-left').replaceChildren(...[
    h('h3', {}, 'The module'),
    field('Name', h('input', { value: doc.name, onchange: (e) => { doc.name = e.target.value.trim(); if (!d.loadedId) doc.id = unusedId(slug(doc.name), d.info.displays); $('de-title').textContent = `Display module: ${doc.name}`; renderLeft(); changed(); } })),
    field('Id', h('input', { value: doc.id, disabled: !!d.loadedId, onchange: (e) => { doc.id = slug(e.target.value); changed(); renderLeft(); } }), 'Boards name it display:<id>'),
    field('Notes', h('input', { value: doc.text || '', onchange: (e) => { doc.text = e.target.value; changed(); } })),
    libraryChoice(d.info.libraries, d.library, (id) => { d.library = id; d.dirty = true; }, field),
    h('h3', {}, 'Controller chip'),
    field('Chip', h('select', { id: 'de-controller', onchange: (e) => { doc.controller = { kind: e.target.value, options: {} }; changed(); renderLeft(); renderRight(); } },
      ...d.info.controllers.map((k) => h('option', { value: k.id, selected: k.id === doc.controller.kind }, k.title)))),
    ...optionFields(kind, doc.controller.options, () => changed()),
    h('h3', {}, 'Board and glass (mm)'),
    field('Board size', pair(doc.module, 'size', 0.1)),
    field('Thickness', number(() => doc.module.thickness, (v) => { doc.module.thickness = v; })),
    field('Over the board', number(() => doc.module.stand, (v) => { doc.module.stand = v; }), 'How high the module sits over the board it is plugged into (a header is about 8.5 mm)'),
    field('Colour', h('input', { type: 'color', value: doc.module.color, onchange: (e) => { doc.module.color = e.target.value; changed(); } })),
    field('Glass at', pair(doc.glass, 'at'), 'The active area\'s top left corner, from the board\'s top left; or drag the glass'),
    field('Glass size', pair(doc.glass, 'size')),
    field('Bezel', number(() => doc.glass.bezel, (v) => { doc.glass.bezel = v; }), 'The black frame around the active area; 0 for none'),
    field('Picture turned', h('select', { onchange: (e) => { doc.glass.rotate = Number(e.target.value); changed(); } },
      ...[0, 90, 180, 270].map((v) => h('option', { value: v, selected: v === doc.glass.rotate }, `${v}°`))), 'How the controller\'s frame sits on the glass'),
    h('h3', {}, '3-D model'),
    model ? h('div', { class: 'be-row' }, h('small', { title: model.file }, model.file), h('button', { onclick: () => { delete doc.model; d.upload = ''; changed(); renderLeft(); } }, 'Remove')) : null,
    field(model ? 'Other file' : 'Model file', file, `A model of the module: ${d.info.models.join(', ')} or a .zip with one (STEP: export VRML or STL from the CAD program). Without one the module is drawn from its sizes.`),
    ...(model ? [
      field('Scale', number(() => model.scale, (v) => { model.scale = v || 1; }, 'any'), 'mm a unit of the file: KiCad VRML 2.54, glTF 1000, STL usually 1'),
      field('Turn x y z (°)', triple('rotate', 90)),
      field('Move x y z', triple('offset', 0.1), 'mm, after the model is centred on the board with its foot at 0'),
      field('Glass height', number(() => model.glass ?? '', (v) => { if (v) model.glass = v; else delete model.glass; }), 'Where the live picture lies, mm over the module\'s foot; empty: on top of the model'),
    ] : [h('p', { class: 'be-note' }, 'Drawn from its sizes: the board, the glass in its bezel and the connector.')])].filter(Boolean));
}

function fillRight() {
  const doc = d.doc, list = targets();
  const partRows = doc.peripherals.map((part, k) => {
    const kind = kindOf(part.kind);
    return h('div', { class: 'de-part' },
      h('div', { class: 'be-row' }, h('b', {}, part.id), h('small', {}, kind?.title || part.kind),
        h('button', { title: 'Remove this part and its pins', onclick: () => {
          doc.peripherals.splice(k, 1);
          for (const pin of doc.pins) pin.to = pin.to.filter((t) => !t.startsWith(`${part.id}.`));
          doc.pins = doc.pins.filter((p) => p.to.length);
          changed(); renderRight();
        } }, '✕')),
      field('Id', h('input', { value: part.id, onchange: (e) => {
        const id = slug(e.target.value);
        if (id === 'screen' || doc.peripherals.some((p) => p !== part && p.id === id)) return toast(`There already is a part called ${id}`, true);
        for (const pin of doc.pins) pin.to = pin.to.map((t) => (t.startsWith(`${part.id}.`) ? `${id}.${t.slice(part.id.length + 1)}` : t));
        part.id = id; changed(); renderRight();
      } })),
      ...optionFields(kind, part.options, () => changed()),
      kind && !kind.id.startsWith('touch_') ? field('Place', part.at ? pair(part, 'at') : h('button', { onclick: () => { part.at = [round(doc.module.size[0] - 6), round(6)]; changed(); renderRight(); } }, 'Put it on the module'),
        'Where it sits on the module; without a place it is emulated but not drawn (a backlight)') : null);
  });
  const add = h('select', { id: 'de-add', onchange: () => {
    const kind = kindOf(add.value);
    if (!kind) return;
    const stem = kind.id.startsWith('touch_') ? 'touch' : kind.id === 'led' ? 'light' : kind.id.replace(/_.*/, '');
    let id = stem, n = 2;
    while (doc.peripherals.some((p) => p.id === id)) id = `${stem}${n++}`;
    const options = {};
    if (kind.id.startsWith('touch_')) { const [w, hh] = pixels(); options.width = w; options.height = hh; }
    if (kind.id === 'led') options.color = 'white';
    doc.peripherals.push({ id, kind: kind.id, options });
    fillPins();
    changed(); renderRight();
  } }, h('option', { value: '' }, '＋ Add a part…'),
  ...['Touch', 'Indicators', 'Controls', 'Sensors', 'Sound', 'Actuators', 'Other'].map((group) => h('optgroup', { label: group },
    ...d.info.parts.filter((k) => k.group === group).map((k) => h('option', { value: k.id }, k.title)))));
  const choice = (pin, k) => h('select', { onchange: (e) => {
    const t = [...pin.to];
    if (e.target.value) t[k] = e.target.value; else t.splice(k, 1);
    pin.to = t.length ? t : ['nc'];
    changed(); renderRight();
  } }, k > 0 ? h('option', { value: '' }, '(remove)') : null,
  ...POWER.map(([v, label]) => h('option', { value: v, selected: pin.to[k] === v }, label)),
  ...list.map(([v, label]) => h('option', { value: v, selected: pin.to[k] === v }, label)),
  pin.to[k] && !POWER.some(([v]) => v === pin.to[k]) && !list.some(([v]) => v === pin.to[k]) ? h('option', { value: pin.to[k], selected: true }, `${pin.to[k]} (unknown)`) : null);
  const move = (k, by) => { const pins = doc.pins, j = k + by; if (j < 0 || j >= pins.length) return; [pins[k], pins[j]] = [pins[j], pins[k]]; changed(); renderRight(); };
  const pinRows = doc.pins.map((pin, k) => h('div', { class: 'de-pin' },
    h('span', { class: 'de-n' }, String(k + 1)),
    h('input', { value: pin.name, 'aria-label': `pin ${k + 1} name`, onchange: (e) => { pin.name = e.target.value.trim(); changed(); } }),
    h('span', { class: 'de-to' }, ...pin.to.map((_, n) => choice(pin, n)),
      h('button', { title: 'This pin also carries another part\'s signal (e.g. one SDA for the screen and its touch panel)', onclick: () => { pin.to.push(list[0]?.[0] || 'nc'); changed(); renderRight(); } }, '+')),
    h('span', { class: 'de-move' }, h('button', { title: 'Up', onclick: () => move(k, -1) }, '↑'), h('button', { title: 'Down', onclick: () => move(k, 1) }, '↓'),
      h('button', { title: 'Remove the pin', onclick: () => { doc.pins.splice(k, 1); changed(); renderRight(); } }, '✕'))));
  const missing = list.filter(([v, , required]) => required && !doc.pins.some((p) => p.to.includes(v)));
  $('de-right').replaceChildren(...[
    h('h3', {}, 'Parts on the module'),
    h('p', { class: 'be-note' }, `screen: ${kindOf(doc.controller.kind)?.title || doc.controller.kind}`),
    ...partRows, add,
    h('h3', {}, `Connector (${doc.pins.length} pins)`),
    field('Pitch (mm)', number(() => doc.connector.pitch, (v) => { doc.connector.pitch = v || 2.54; }, 0.01)),
    field('Pins run', h('select', { onchange: (e) => { doc.connector.direction = e.target.value; placeConnector(); changed(); renderRight(); } },
      h('option', { value: 'right', selected: doc.connector.direction === 'right' }, 'in a row, left to right'), h('option', { value: 'down', selected: doc.connector.direction === 'down' }, 'in a column, top to bottom'))),
    field('Connector', h('select', { onchange: (e) => { doc.connector.style = e.target.value; changed(); } },
      ...[['pins', 'header pins'], ['holes', 'holes'], ['socket', 'socket']].map(([v, label]) => h('option', { value: v, selected: doc.connector.style === v }, label)))),
    field('First pin at', pair(doc.connector, 'at'), 'The first pin\'s middle, from the board\'s top left; or drag the connector'),
    ...pinRows,
    h('div', { class: 'be-row' },
      h('button', { onclick: () => { doc.pins.push({ name: `P${doc.pins.length + 1}`, to: ['nc'] }); changed(); renderRight(); } }, '＋ Pin'),
      h('button', { title: 'Add a pin for every signal of the parts that no pin carries yet', onclick: () => { fillPins(); changed(); renderRight(); } }, 'Fill from the parts'),
      h('button', { title: 'Centre the connector on the board\'s edge', onclick: () => { placeConnector(); changed(); renderRight(); } }, 'Centre')),
    missing.length ? h('p', { class: 'be-finding warning' }, `No pin carries: ${missing.map(([, label]) => label).join(', ')}`) : null,
    h('h3', {}, 'What a board connects'), h('div', { id: 'de-signals' }),
    h('h3', {}, 'Checks'), h('div', { id: 'de-findings' })].filter(Boolean));
  if (d.preview) renderChecks(d.preview);
}

function renderChecks(result) {
  const box = $('de-findings'), signals = $('de-signals');
  if (!box) return;
  const findings = [...result.findings].sort((x, y) => SEVERITY[x.level] - SEVERITY[y.level]);
  box.replaceChildren(...(findings.length ? findings.map((f) => h('p', { class: `be-finding ${f.level}` }, f.part ? `${f.part}: ${f.message}` : f.message))
    : [h('p', { class: 'be-finding ok' }, 'Nothing missing: save it and add it to a board.')]));
  signals.replaceChildren(...result.signals.map((s) => h('p', { class: 'be-note de-signal' }, h('code', {}, s.name), ` ${s.pins.join(', ')}`, s.required ? ' · needed' : ' · optional',
    s.what !== 'pin' ? ` · ${s.what === 'bus' ? 'I2C or SPI' : s.what.toUpperCase()} bus` : '')));
}

function renderTools() {
  $('de-tools').replaceChildren(
    h('label', { title: 'Drag to turn it, wheel to zoom, shift-drag to move' }, h('input', { type: 'checkbox', id: 'de-space', checked: d.space, onchange: (e) => { d.space = e.target.checked; draw(); } }), ' 3-D'),
    h('small', {}, d.space ? 'The glass shows a test picture the size of the controller\'s frame.' : 'Drag the glass or the connector to place it; the picture is the controller\'s frame size.'));
}

// -- the picture -------------------------------------------------------------------------------------------------------
async function refresh() {
  if (!d.doc) return;
  const order = ++d.order;
  try {
    const result = await api('displaymod/preview', { doc: d.doc, id: d.loadedId, upload: d.upload });
    if (order !== d.order) return;
    show(result);
  } catch (error) { toast(error.message, true); }
}

function show(result) {
  d.preview = result;
  renderChecks(result);
  draw();
}

/** A test picture the size of the controller's frame: colour bars, a grid and the size. */
function pattern() {
  const [w, hh] = pixels(), canvas = document.createElement('canvas');
  canvas.width = w; canvas.height = hh;
  const ctx = canvas.getContext('2d'), mono = /oled|lcd_(st75|uc|ks|nokia|sharp)|epaper|character|matrix|segment/.test(d.doc.controller.kind) && !/ssd1351|ssd1331/.test(d.doc.controller.kind);
  const bars = mono ? ['#ffffff', '#000000'] : ['#ffffff', '#ffd60a', '#40c8ff', '#34c759', '#bf5af2', '#ff3b30', '#0a84ff', '#000000'];
  bars.forEach((c, k) => { ctx.fillStyle = c; ctx.fillRect(Math.floor((k * w) / bars.length), 0, Math.ceil(w / bars.length), hh * 0.55); });
  ctx.fillStyle = '#000'; ctx.fillRect(0, hh * 0.55, w, hh * 0.45);
  ctx.strokeStyle = mono ? '#fff' : '#8fd8ff'; ctx.lineWidth = 1;
  ctx.strokeRect(0.5, 0.5, w - 1, hh - 1);
  ctx.fillStyle = '#fff'; ctx.font = `${Math.max(8, Math.round(hh * 0.14))}px sans-serif`; ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
  ctx.fillText(`${w} × ${hh}`, w / 2, hh * 0.78);
  return canvas;
}

function draw() {
  const box = $('de-canvas'), result = d.preview;
  if (!box || !result) return;
  d.view?.dispose(); d.view = null;
  const picture = pattern(), screen = result.panel.shapes.findIndex((s) => s.type === 'display');
  if (d.space) {
    const canvas = h('canvas', { class: 'de-space' });
    box.replaceChildren(canvas);
    d.view = boardView(canvas, result.panel, result.solid, { photo: false, camera: d.camera || null });
    d.camera = d.view.camera;
    d.view.draw({ [screen]: { image: picture } });
    return;
  }
  const { svg, live } = drawBoard(result.panel, false);
  svg.classList.add('be-svg');
  const glass = live.find((s) => s.type === 'display');
  if (glass?.shown) glass.shown.setAttribute('href', picture.toDataURL());
  const doc = d.doc, el = (tag, attrs) => { const e = document.createElementNS('http://www.w3.org/2000/svg', tag); for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v); return e; };
  const [gx, gy] = doc.glass.at, [gw, gh] = doc.glass.size, pitch = doc.connector.pitch || 2.54, n = Math.max(1, doc.pins.length);
  const [cx, cy] = doc.connector.at, down = doc.connector.direction === 'down';
  const handles = [
    ['glass', el('rect', { x: gx, y: gy, width: gw, height: gh, fill: 'transparent', class: 'be-hit', 'stroke-width': 0.3 }), doc.glass],
    ['connector', el('rect', { x: cx - pitch / 2, y: cy - pitch / 2, width: down ? pitch : n * pitch, height: down ? n * pitch : pitch, fill: 'transparent', class: 'be-hit' }), doc.connector],
    ...doc.peripherals.filter((p) => p.at).map((p) => { const [w, hh] = kindOf(p.kind)?.size || [4, 4]; return [p.id, el('rect', { x: p.at[0] - w / 2, y: p.at[1] - hh / 2, width: w, height: hh, fill: 'transparent', class: 'be-hit' }), p]; }),
  ];
  for (const [what, rect, target] of handles) {
    const tip = el('title', {}); tip.textContent = `${what}: drag to move it (0.1 mm steps)`; rect.append(tip);
    rect.addEventListener('pointerdown', (e) => {
      e.preventDefault(); rect.setPointerCapture(e.pointerId);
      const start = toSvg(svg, e), from = [...target.at];
      d.drag = { rect, move: (ev) => {
        const now = toSvg(svg, ev);
        target.at = [round(from[0] + now.x - start.x), round(from[1] + now.y - start.y)];
        rect.setAttribute('transform', `translate(${target.at[0] - from[0]} ${target.at[1] - from[1]})`);
      } };
    });
    rect.addEventListener('pointermove', (e) => d.drag?.rect === rect && d.drag.move(e));
    rect.addEventListener('pointerup', () => { if (d.drag?.rect === rect) { d.drag = null; changed(false); renderLeft(); renderRight(); } });
    svg.append(rect);
  }
  box.replaceChildren(svg);
}

function toSvg(svg, e) {
  const p = svg.createSVGPoint();
  p.x = e.clientX; p.y = e.clientY;
  return p.matrixTransform(svg.getScreenCTM().inverse());
}

// -- text and saving ----------------------------------------------------------------------------------------------------
function showText() {
  const area = h('textarea', { class: 'be-yaml', value: d.preview?.yaml || '', spellcheck: false });
  const apply = h('button', { class: 'primary', onclick: async () => {
    try {
      const { value } = await api('yaml/parse', { text: area.value });
      const result = await api('displaymod/preview', { doc: value, id: d.loadedId, upload: d.upload });
      d.doc = result.doc; panel.remove(); changed(false); renderLeft(); renderRight(); show(result);
    } catch (error) { toast(error.message, true); }
  } }, 'Apply');
  const panel = h('div', { class: 'be-text' }, h('p', { class: 'be-note' }, 'The module as its file. Edit it here or in any editor: the file is in your displays folder once saved.'), area,
    h('div', { class: 'be-row' }, apply, h('button', { onclick: () => panel.remove() }, 'Close')));
  document.querySelector('#display-editor .be-main').append(panel);
  area.focus();
}

// the display goes to the schematic on a board: the board editor opens with it added (boardbuilder.js)
async function boardFor(id) {
  d.dirty = false;
  close();
  const { openBoardEditor } = await import('./boardbuilder.js');
  await openBoardEditor('', { add: `display:${id}` });
}

async function putOnBoard() {
  if (d.dirty || !d.loadedId || d.upload) { if (!await save()) return; }
  await boardFor(d.loadedId);
}

async function save() {
  if (d.doc.id !== d.loadedId && d.info.displays.some((row) => row.id === d.doc.id) && !await askSure(`Replace the saved display module ${d.doc.id}?`)) return false;
  try {
    const made = await api('displaymod/save', { doc: d.doc, upload: d.upload, library: d.library });
    d.info = { ...d.info, ...made };
    d.loadedId = made.id; d.upload = ''; d.dirty = false;
    toast(`Saved: ${made.saved}. Boards have it as the part kind display:${made.id}`);
    changedOutside();
    renderLeft(); refresh();
    return true;
  } catch (error) { toast(error.message, true); return false; }
}

function changedOutside() {
  document.dispatchEvent(new CustomEvent('displays-changed'));
  api('state').then((info) => { lab.parts = info.parts; document.dispatchEvent(new CustomEvent('parts-changed')); })   // its schematic part (Displays)
    .catch(() => undefined);
}

document.addEventListener('display-editor', (e) => openDisplayEditor(e.detail?.id || '', e.detail?.controller || ''));
