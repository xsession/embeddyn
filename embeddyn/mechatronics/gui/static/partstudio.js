// embeddyn Lab: "Add component", the one window for getting a part onto the schematic. Take one from the library, or make
// one. Every category has an editor of its own: circuits, thermal and mechanical parts, the environment, sources,
// instruments, 3-D bodies and buses (partforms.js), and the larger builders below.
//
// The window has a rail (what to add), a line that says what the chosen kind is, four steps (choose, describe, check,
// add) and the stage. The builders are the Lab's own editors (builder.js, actuatorbuilder.js, boardbuilder.js,
// displaybuilder.js, emulationbuilder.js, components.js): they put their element on the stage (#ps-stage) and call
// `part-studio` when they open, so the inspector, the pin plan or the harness open them in this window too. Going from
// one builder to another keeps what was begun; a dot on the rail says where something is not saved.
//
// It is a popup over the schematic. The Builder tab shows the very same element, filling the tab.
//
// Two colour languages, told apart by their shape: a square is the colour the part's box has on the schematic (the
// drawing's own legend); a bar beside a heading is what a group of fields is about (SEGMENTS), the same in every builder.
import { askSure } from './browse.js';
import * as equation from './builder.js';
import * as actuator from './actuatorbuilder.js';
import * as board from './boardbuilder.js';
import * as display from './displaybuilder.js';
import * as emulation from './emulationbuilder.js';
import * as identify from './identifier.js';
import * as machine from './machineimport.js';
import { editComponent } from './components.js';
import { DOMAINS, KINDS as BOXES } from './legend.js';
import { changer, EDITORS, shaper } from './partforms.js';
import { block, entries, entry, lookOfPart, picture, signOf, viewSwitch } from './partviews.js';
import { DOMAIN_COLORS, GLYPHS, KIND_COLORS, api, emit, nodeColor, state, toast } from './store.js';

const $ = (id) => document.getElementById(id);
const h = (tag, attrs = {}, ...children) => {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) if (k.startsWith('on')) node[k] = v; else if (v !== undefined && v !== null && v !== false) node.setAttribute(k, v === true ? '' : v);
  node.append(...children.flat(Infinity).filter((c) => c !== null && c !== undefined && c !== false));
  return node;
};

// the symbol editor is a small form: it gets its element here
const symbol = {
  begun: false,
  blank: '',
  /** All that is written in it. */
  written: () => [...$('symbol-editor').querySelectorAll('input, select')].map((f) => f.value).join('\n'),
  session: { element: 'symbol-editor', editing: () => symbol.begun, dirty: () => symbol.begun && symbol.written() !== symbol.blank,
    leave: async (then) => { if (symbol.session.dirty() && !await askSure('Discard this symbol?')) return; symbol.begun = false; then(); } },
  open() {
    if (!$('symbol-editor')) $('ps-stage').append(h('div', { id: 'symbol-editor', class: 'modal hidden' }, h('div', { class: 'be-box' }, h('div', { class: 'ps-symbol' }))));
    $('symbol-editor').classList.remove('hidden');
    reveal('symbol');
    symbol.begun = true;
    editComponent(null, { host: $('symbol-editor').querySelector('.ps-symbol'), done: () => { symbol.begun = false; hide(); toSheet(); } });
    symbol.blank = symbol.written();
  },
};

/** What can be made. `box`: the colour of its box on the schematic. `when`: how one knows that this is the one. */
const BUILDERS = [
  { id: 'system', name: 'System', icon: '⧉', box: 'var(--accent)', group: 'machine', session: EDITORS.system.session, open: EDITORS.system.open,
    when: 'A whole machine', what: 'Many parts as one: members from the library or other systems, so many of each, wired by patterns. A humanoid, a robot cat, a CT.',
    needs: 'the parts it is made of', steps: ['Choose a start', 'Add its members', 'Wire them', 'Add it'] },
  { id: 'machine', name: 'Machine from CAD', icon: '⛶', box: 'var(--accent)', group: 'machine', session: machine.session, open: machine.openMachineImport,
    when: 'You have its CAD', what: 'A printer, a laser cutter, a CNC table from its STEP or GLB file and the settings of its firmware: moving parts, cables, and the controller that runs it.',
    needs: 'the CAD, better with printer.cfg or the $$ list', steps: ['Choose the files', 'Correct what moves', 'Move it by hand', 'Add it'] },
  { id: 'electrical', name: 'Electrical', icon: '⏚', box: DOMAIN_COLORS.electrical, group: 'model', session: EDITORS.electrical.session, open: EDITORS.electrical.open,
    when: 'You have its circuit', what: 'A circuit as one part: drawn with symbols, or written as a SPICE script. ngspice runs it with the project.',
    needs: 'the circuit, or its netlist', steps: ['Choose a start', 'Describe it', 'Look at its test run', 'Add it'] },
  { id: 'mechanical', name: 'Mechanical', icon: '⚙', box: DOMAIN_COLORS.mechanical, group: 'model', session: EDITORS.mechanical.session, open: EDITORS.mechanical.open,
    when: 'You know what it weighs', what: 'What moves: inertias or masses on shafts, springs, dampers and gears.',
    needs: 'inertias and stiffnesses', steps: ['Choose a start', 'Describe it', 'Look at its test run', 'Add it'] },
  { id: 'mechanism', name: 'Mechanism', icon: '⛓', box: DOMAIN_COLORS.mechanical, group: 'model', session: EDITORS.mechanism.session, open: EDITORS.mechanism.open,
    when: 'It moves in space', what: 'Links and joints with weight, drives and contact with the floor: a robot, a gantry, a table. With its 3-D body.',
    needs: 'lengths, masses, joints', steps: ['Choose a start', 'Build its links', 'Play its test run', 'Add it'] },
  { id: 'actuator', name: 'Actuator', icon: '⟲', box: DOMAIN_COLORS.mechanical, group: 'model', session: actuator.session, open: actuator.openActuatorEditor,
    when: 'You have its datasheet', what: 'A servo, motor, stepper, linear actuator or solenoid from its datasheet values, with its physics.',
    needs: 'speed, torque, current', steps: ['Choose the closest kind', 'Fill in the datasheet values', 'Look at its test run', 'Add it'] },
  { id: 'identify', name: 'Identify', icon: '⌕', box: DOMAIN_COLORS.mechanical, group: 'model', session: identify.session, open: identify.openIdentifier,
    when: 'You have it in your hand', what: 'A real motor, gearbox, servo, stepper, solenoid or belt drive: its values from what you measure on it, step by step, or from a recording.',
    needs: 'a multimeter, a kitchen scale, a phone', steps: ['Choose what you have', 'Measure it', 'Compare the model', 'Add it'] },
  { id: 'antenna', name: 'Antenna', icon: '⊻', box: DOMAIN_COLORS.electrical, group: 'model', session: EDITORS.antenna.session, open: EDITORS.antenna.open,
    when: 'It sends or hears radio', what: 'An antenna from its sizes or wire by wire: solved for match and beam, tuned, and then a part with a 3-D body, a radio link and a beam for a radar.',
    needs: 'the frequency', steps: ['Choose a shape', 'Set and tune its sizes', 'Look at match and beam', 'Add it'] },
  { id: 'detector', name: 'X-ray detector', icon: '▤', box: DOMAIN_COLORS.electrical, group: 'model', session: EDITORS.detector.session, open: EDITORS.detector.open,
    when: 'It looks with X-rays', what: 'A detector of real modules by Detection Technology: CT tiles on an arc, line cameras over a belt, flat panels. What it sees, what it needs, and what would not work.',
    needs: 'what it should look at', steps: ['Choose a module', 'Say how many and how far', 'Look at checks and image', 'Add it'] },
  { id: 'thermal', name: 'Thermal', icon: '♨', box: DOMAIN_COLORS.thermal, group: 'model', session: EDITORS.thermal.session, open: EDITORS.thermal.open,
    when: 'Something gets warm', what: 'What gets warm: bodies with a heat capacity and the ways their heat takes.',
    needs: 'thermal resistances, K/W', steps: ['Choose a start', 'Describe it', 'Look at its test run', 'Add it'] },
  { id: 'environment', name: 'Environment', icon: '∿', box: DOMAIN_COLORS.environment, group: 'model', session: EDITORS.environment.session, open: EDITORS.environment.open,
    when: 'It acts from outside', what: 'What acts on the system over the time: weather, loads, set-points, with noise if you like.',
    needs: 'its course over the time', steps: ['Choose a start', 'Describe it', 'Look at its test run', 'Add it'] },
  { id: 'part', name: 'Equation part', icon: 'ƒ', box: null, group: 'model', session: equation.session, open: equation.openPart,
    when: 'You know how it behaves', what: 'A part from its equations: inputs, parameters, states and outputs. For a sensor, a filter, a load, a control law.',
    needs: 'its equations or a template', steps: ['Choose a template', 'Write its pins and equations', 'Test it', 'Add it'] },
  { id: 'version', name: 'Your version', icon: '✎', box: null, group: 'model', session: EDITORS.version.session, open: EDITORS.version.open,
    when: 'A ready part, other values', what: 'A ready part with values of your own: a motor, a sensor, a controller, or a board with your firmware.',
    needs: 'the ready part, and what differs', steps: ['Choose the ready part', 'Write what is different', 'Look at its test run', 'Add it'] },
  { id: 'board', name: 'Board', icon: '▦', box: DOMAIN_COLORS.firmware, group: 'hardware', session: board.session, open: board.openBoardEditor,
    when: 'You have a board', what: 'A development or production board with its chip, LEDs, buttons and sensors where they really are.',
    needs: 'its name, KiCad or CubeMX files, or a photo', steps: ['Say where it comes from', 'Place its parts and pins', 'Try it in Renode', 'Add it'] },
  { id: 'display', name: 'Display module', icon: '▭', box: KIND_COLORS.instrument, group: 'hardware', session: display.session, open: display.openDisplayEditor,
    when: 'You have a screen', what: 'A display module: controller chip, glass, touch panel and connector. It goes to the schematic on a board.',
    needs: 'the controller chip and the pinout', steps: ['Choose the controller', 'Describe glass and connector', 'Look at the checks', 'Put it on a board'] },
  { id: 'emulation', name: 'Emulation', icon: '▣', box: DOMAIN_COLORS.firmware, group: 'hardware', session: emulation.session, open: emulation.openEmulationEditor,
    when: 'You have a firmware file', what: 'A chip that Renode runs with your firmware; the pins and variables you choose become its signals. No board needed.',
    needs: 'the firmware (.elf) and the chip', steps: ['Choose the chip', 'Assign firmware and signals', 'Try it in Renode', 'Add it'] },
  { id: 'source', name: 'Source', icon: '⊶', box: KIND_COLORS.source, group: 'use', session: EDITORS.source.session, open: EDITORS.source.open,
    when: 'You set it by hand', what: 'Something you move during a run: a slider, a switch, a push button, the microphone.',
    needs: 'its range', steps: ['Choose which', 'Set it up', 'Try it', 'Add it'] },
  { id: 'instrument', name: 'Instrument', icon: '◔', box: KIND_COLORS.instrument, group: 'use', session: EDITORS.instrument.session, open: EDITORS.instrument.open,
    when: 'You want to watch', what: 'Something that shows signals: scope, meter, gauge, LED, table, serial monitor.',
    needs: 'what you want to see', steps: ['Choose which', 'Set it up', 'Try it', 'Add it'] },
  { id: 'scene', name: '3-D body', icon: '⛭', box: KIND_COLORS.scene, group: 'use', session: EDITORS.scene.session, open: EDITORS.scene.open,
    when: 'You want to see it move', what: 'A body in the 3-D view that follows signals: your own, from shapes with parameters, constraints and joints, or a ready one.',
    needs: 'its shapes and what moves', steps: ['Choose a start', 'Shape it', 'Move its joints', 'Add it'] },
  { id: 'bus', name: 'Bus', icon: '═', box: KIND_COLORS.bus, group: 'join', session: EDITORS.bus.session, open: EDITORS.bus.open,
    when: 'Parts talk to each other', what: 'A line or radio channel that parts share: CAN, UART, I²C, Ethernet, BLE.',
    needs: 'its name', steps: ['Choose a name', 'Check who speaks on it', null, 'Add it'] },
  { id: 'symbol', name: 'Symbol only', icon: '▢', box: KIND_COLORS.component, group: 'join', session: symbol.session, open: symbol.open,
    when: 'You only want to draw it', what: 'A box with named pins, for a connector or a part that is not modelled. It is not simulated.',
    needs: 'a name and its pins', steps: ['Start with a box', 'Name its pins', null, 'Add it'] },
];
const GROUPS = [['machine', 'Build a machine', 'Parts and subsystems put together'], ['model', 'Make a model', 'It is simulated from what you describe'], ['hardware', 'Bring in hardware', 'It runs firmware, or belongs to a board that does'], ['use', 'Operate and watch', 'Your hands and eyes during a run'], ['join', 'Connect and draw', 'Buses are real, a symbol is only drawn']];
const builderOf = (id) => BUILDERS.find((b) => b.id === id);

/** What a group of fields is about, by its heading in any of the builders. */
const SEGMENTS = {
  what: ['What it is', /^(identity|the actuator|the module|board$|emulation$|part$|boards you have|what renode runs|controller chip)/i],
  connects: ['How it connects', /^(input pins|output pins|connector|wires|what a board connects|signals|on a board|parts? on the module|parts \(|the platform)/i],
  behaves: ['How it behaves', /^(parameters|states|output equations|datasheet values|firmware variables)/i],
  looks: ['How it looks', /^(symbol|body|board and glass|3-d model|documents)/i],
  checks: ['Is it right?', /^(checks|test)/i],
};

let root = null, mode = 'library', watcher = null, timer = 0;
let came = '';                                                       // how the builder was opened: '' from the rail, 'library' for a part of it, 'outside' from a part on the schematic
const isOpen = () => root && !root.classList.contains('hidden');
const docked = () => root?.parentElement?.id === 'ws-builder';
const elementOf = (b) => $(b.session.element);
const visible = (b) => { const el = elementOf(b); return Boolean(el && !el.classList.contains('hidden')); };
/** The builder on top: a display module opened from the board editor lies over the board. */
const top = () => builderOf('display') && [builderOf('display'), ...BUILDERS].find(visible);

// -- the window ---------------------------------------------------------------------------------------------------------
function build() {
  const own = [...$('ws-builder').childNodes];                       // the equation builder's markup (index.html)
  const swatch = (b) => h('i', { class: `ps-box${b.box ? '' : ' ps-any'}`, style: b.box ? `background:${b.box}` : null, 'aria-hidden': 'true' }, b.icon);
  const item = (b, id = null) => h('button', { type: 'button', class: 'ps-item', 'data-kind': b.id, id, title: b.what || null, onclick: () => go(b.id) },
    swatch(b), h('span', {}, h('b', {}, b.name), h('small', {}, b.when)), h('em', { class: 'ps-dot', title: 'Begun, not saved' }));
  const ids = { board: 'btn-board', display: 'btn-display', actuator: 'btn-actuator', emulation: 'btn-emulation' };
  root = h('div', { id: 'part-studio', class: 'hidden', role: 'dialog', 'aria-label': 'Add component' },
    h('div', { class: 'ps-window' },
      h('header', { class: 'ps-head' },
        h('button', { type: 'button', id: 'ps-back', hidden: true, onclick: back }, '‹ Back'),
        h('b', {}, 'Add component'), h('span', { id: 'ps-what' }), h('ol', { id: 'ps-steps', 'aria-label': 'Steps' }),
        h('button', { type: 'button', id: 'ps-close', title: 'Close without adding anything (Esc)', onclick: closeTop }, '✕ Cancel')),
      h('nav', { class: 'ps-rail', 'aria-label': 'What to add' },
        h('div', { class: 'ps-group' }, 'Take one'),
        item({ id: 'library', name: 'Library', icon: '☰', box: 'var(--accent)', when: 'Ready parts, searchable' }),
        GROUPS.map(([id, name, about]) => [h('div', { class: 'ps-group', title: about }, name), BUILDERS.filter((b) => b.group === id).map((b) => item(b, ids[b.id] || null))]),
        h('details', { class: 'ps-legend' }, h('summary', {}, 'What the colours mean'),
          h('p', {}, h('i', { class: 'ps-box ps-any' }), 'a square: the colour of its box on the schematic'),
          h('p', {}, 'a bar: what the fields are about'),
          Object.entries(SEGMENTS).map(([id, [name]]) => h('p', { 'data-seg': id }, name)))),
      h('div', { id: 'ps-stage' }, h('section', { id: 'ps-library' }), h('div', { id: 'part-editor', class: 'modal hidden' }, h('div', { class: 'be-box ps-part' }, own)))));
  $('ws-builder').append(root);                                      // its home: the search and the Builder tab find it there
  root.addEventListener('mousedown', (e) => { if (e.target === root && !docked()) closeTop(); });
  root.addEventListener('keydown', (e) => {
    e.stopPropagation();                                             // the schematic's shortcuts stay out of it
    if (e.key === 'Escape' && !e.defaultPrevented) { if (e.target.matches('input, select, textarea') && mode !== 'library') e.target.blur(); else if (!docked()) closeTop(); }
  });
  const stage = $('ps-stage');
  watcher = new MutationObserver((changes) => {
    if (changes.some((c) => c.type === 'childList' && c.target === stage)) follow();
    if (changes.some((c) => c.type === 'attributes' && c.target.parentElement === stage)) sync();
    clearTimeout(timer);
    timer = setTimeout(describe, 80);
  });
  watcher.observe(stage, { childList: true, subtree: true });
  follow();
  stage.addEventListener('input', () => { clearTimeout(timer); timer = setTimeout(describe, 250); });
}
/** The builders open and close by their element's class: watch it on each of them. */
function follow() { for (const child of $('ps-stage').children) watcher.observe(child, { attributes: true, attributeFilter: ['class'] }); }

function show() {
  const inTab = document.body.dataset.workspace === 'builder', home = inTab ? $('ws-builder') : document.body;
  if (root.parentElement !== home) home.append(root);
  root.classList.toggle('ps-docked', inTab);
  if (inTab) root.removeAttribute('aria-modal'); else root.setAttribute('aria-modal', 'true');
  root.classList.remove('hidden');
}
/** Off the screen. What was begun in a builder stays in it. */
function hide() {
  for (const b of BUILDERS) elementOf(b)?.classList.add('hidden');
  mode = 'library';
  if (docked() && document.body.dataset.workspace === 'builder') { renderLibrary(); return describe(); }
  root.classList.add('hidden');
  if (!docked()) $('ws-builder').append(root);
}

/** A builder opens (its open function says so before it takes the focus). */
function reveal(id) {
  mode = id;
  show();
  $('ps-library').hidden = true;
  describe();
}
// the Lab answers again after a break: what could not be read then is read now
document.addEventListener('lab-back', () => { const now = top(); if (!isOpen()) return; if (now && elementOf(now)?.querySelector('.be-wait')) now.open(); else if (mode === 'library') { lib.nodes.clear(); drawDetail(); } });
document.addEventListener('part-show', async (e) => { lib.part = e.detail; await go('library'); drawDetail(); document.querySelector(`.ps-card[data-part="${CSS.escape(e.detail)}"]`)?.scrollIntoView({ block: 'center' }); });
document.addEventListener('part-made', (e) => { const p = state.partsById[`made_${e.detail.id}`]; if (p) EDITORS[p.made].open(e.detail.id); else toast('This part is no longer in the library', true); });
document.addEventListener('part-studio', (e) => { if (!root) return; if (!isOpen()) came = 'outside'; reveal(e.detail); });

function sync() {
  const now = top();
  if (now) { if (mode !== now.id) reveal(now.id); return; }
  if (mode === 'library') return;
  if (docked()) go('library'); else hide();                          // the last builder was closed
}

/** Where Back leads from here: [what it says, what it does], or null in the library. */
function way() {
  const now = top();
  if (!now) return mode === 'library' ? null : ['To the library', () => go('library')];
  const { session } = now, own = session.back?.(), under = BUILDERS.some((b) => b !== now && visible(b));
  if (own) return [own === 'library' ? 'To the library; its shape stays as it was' : `To ${builderOf(own).name.toLowerCase()}`, () => session.leave(() => { elementOf(now).classList.add('hidden'); go(own); })];
  if (under) return ['To the board', closeTop];
  if (came === 'outside') return ['To the schematic', closeTop];
  if (session.editing() && session.restart && came !== 'library') return ['To the start page of this builder', session.restart];
  return ['To the library', () => {
    if (!session.dirty()) { if (session.restart) return session.leave(() => go('library')); return go('library'); }
    toast(`${now.name}: not saved yet, and kept. It is still there, with a dot on the left.`);
    return go('library');
  }];
}
function back() { way()?.[1](); }

/** The rail: to the library or to a builder. The one that is left keeps what was begun. */
async function go(id) {
  const target = builderOf(id);
  if (target && visible(target) && top() === target) return;
  came = '';
  mode = id;
  for (const b of BUILDERS) if (b !== target) elementOf(b)?.classList.add('hidden');
  if (!target) { show(); $('ps-library').hidden = false; renderLibrary(); describe(); $('ps-search')?.focus(); return; }
  if (target.session.editing()) { elementOf(target).classList.remove('hidden'); reveal(id); return; }
  await target.open();
}

/** ✕ and Esc: the builder on top asks about what is not saved, then closes. */
function closeTop() {
  const now = top(), done = () => {
    if (now) elementOf(now).classList.add('hidden');
    if (top()) return sync();                                        // the board under the display module
    hide();
    const kept = BUILDERS.filter((b) => b.session.dirty());
    if (kept.length) toast(`Not saved yet, and kept: ${kept.map((b) => b.name).join(', ')}. It is still there in Add component.`);
  };
  if (now) now.session.leave(done); else done();
}

export function openStudio(id = 'library') { return go(id); }

/** The sheet of the schematic, where the new part is. */
function toSheet() {
  document.querySelector('#activity [data-ws="design"]')?.click();
  if (!['view-schematic', 'view-split'].some((c) => $('views').classList.contains(c))) document.querySelector('#view-tabs [data-view="schematic"]')?.click();
}

// -- the line and the steps of the head, the rail, the headings -------------------------------------------------------------
function describe() {
  if (!root) return;
  const now = builderOf(mode);
  for (const item of root.querySelectorAll('.ps-item')) {
    const b = builderOf(item.dataset.kind);
    if (item.dataset.kind === mode) item.setAttribute('aria-current', 'true'); else item.removeAttribute('aria-current');
    item.classList.toggle('ps-unsaved', Boolean(b?.session.dirty()));
  }
  $('ps-what').textContent = now ? now.what : 'Take a ready part, or make your own with one of the builders on the left.';
  const leads = way();
  $('ps-back').hidden = !leads;
  if (leads) $('ps-back').title = leads[0];
  root.classList.toggle('ps-first', !leads);
  root.style.setProperty('--ps-kind', now ? now.box || 'var(--accent2)' : 'var(--accent)');
  const steps = $('ps-steps');
  steps.hidden = !now;
  if (now) {
    const el = elementOf(now), editing = now.session.editing();
    const errors = el ? new Set([...el.querySelectorAll('.be-finding.error, .bd-error:not(:empty)')].map((e) => e.textContent.trim())).size : 0;   // the same fault stands by its field and among the checks
    const at = !editing ? 0 : now.session.at ? now.session.at() : errors || now.id === 'symbol' ? 1 : now.session.tested ? (now.session.tested() ? 3 : 1) : now.session.dirty() ? 2 : 3;
    const live = now.steps.map((text, i) => [text, i]).filter(([text]) => text);
    steps.replaceChildren(...live.map(([text, i], n) => h('li', { class: i < at ? 'done' : i === at ? 'now' : null, 'aria-current': i === at ? 'step' : null },
      h('i', {}, i < at ? '✓' : String(n + 1)), text, i === 1 && errors ? h('em', {}, `${errors} to put right`) : null)));
  }
  for (const heading of $('ps-stage').querySelectorAll('h3, legend, .ps-part .ws-toolbar > b')) {
    const text = heading.textContent.trim();
    if (heading.dataset.segFor === text || heading.dataset.segOwn || heading.closest('.be-start, #ps-library')) continue;
    heading.dataset.segFor = text;
    const found = Object.entries(SEGMENTS).find(([, [, pattern]]) => pattern.test(text));
    if (found) heading.dataset.seg = found[0]; else delete heading.dataset.seg;
  }
}

// -- the library ---------------------------------------------------------------------------------------------------------
const lib = { filter: 'all', part: null, nodes: new Map() };
const boxOf = (part) => part.kind === 'instance' ? part.domain : part.kind;
const boxText = (id) => DOMAINS[id] || BOXES[id] || [id, ''];
const colorOf = (part) => nodeColor(part);
const glyph = (part) => h('i', { class: 'ps-box', style: `background:${colorOf(part)}`, 'aria-hidden': 'true' }, GLYPHS[part.icon] || '▢');

function renderLibrary() {
  const host = $('ps-library');
  host.hidden = false;
  if (!$('ps-search')) {
    host.append(
      h('div', { class: 'ps-find' }, h('input', { id: 'ps-search', type: 'search', placeholder: 'What do you need? servo, encoder, nucleo, scope…', 'aria-label': 'Search the library', oninput: () => { drawParts(); $('ps-parts').scrollTop = 0; } }), viewSwitch(), h('div', { id: 'ps-chips', role: 'group', 'aria-label': 'Kind of part' })),
      h('div', { id: 'ps-parts' }), h('aside', { id: 'ps-detail', 'aria-live': 'polite' }));
    $('ps-search').addEventListener('keydown', (e) => {
      if (e.key === 'ArrowDown') { e.preventDefault(); host.querySelector('.ps-card')?.focus(); }
      if (e.key === 'Enter') host.querySelector('.ps-card')?.click();
    });
    $('ps-parts').addEventListener('keydown', (e) => {
      const cards = [...host.querySelectorAll('.ps-card')], at = cards.indexOf(document.activeElement);
      const next = { ArrowDown: at + 1, ArrowRight: at + 1, ArrowUp: at - 1, ArrowLeft: at - 1 }[e.key];
      if (at >= 0 && next !== undefined) { e.preventDefault(); (cards[next] || (next < 0 ? $('ps-search') : cards[at])).focus(); }
    });
  }
  drawParts();
  drawDetail();
}

function drawParts() {
  const words = $('ps-search').value.trim().toLowerCase().split(/\s+/).filter(Boolean);
  const hits = state.parts.filter((p) => { const text = `${p.name} ${p.id} ${p.description || ''} ${p.category}`.toLowerCase(); return words.every((w) => text.includes(w)); });
  const order = [...Object.keys(DOMAIN_COLORS), ...Object.keys(KIND_COLORS)], counts = new Map();
  for (const p of hits) counts.set(boxOf(p), (counts.get(boxOf(p)) || 0) + 1);
  const kinds = [...new Set(state.parts.map(boxOf))].sort((x, y) => order.indexOf(x) - order.indexOf(y));
  const chip = (id, name, about, color, count) => h('button', { type: 'button', class: 'ps-chip', 'aria-pressed': String(lib.filter === id), title: about, disabled: !count && lib.filter !== id, onclick: () => { lib.filter = lib.filter === id ? 'all' : id; drawParts(); $('ps-parts').scrollTop = 0; } },
    color ? h('i', { class: 'ps-box', style: `background:${color}` }) : null, name, h('small', {}, String(count || 0)));
  $('ps-chips').replaceChildren(chip('all', 'All', 'Every part', null, hits.length), ...kinds.map((id) => chip(id, boxText(id)[0], boxText(id)[1], DOMAIN_COLORS[id] || KIND_COLORS[id], counts.get(id))));
  const shown = hits.filter((p) => lib.filter === 'all' || boxOf(p) === lib.filter), groups = new Map();
  for (const p of shown) groups.set(p.category, [...(groups.get(p.category) || []), p]);
  const list = $('ps-parts');
  if (!state.parts?.length) { list.replaceChildren(h('p', { class: 'ps-soft' }, 'The library is being read…')); return; }
  if (!shown.length) {
    list.replaceChildren(h('div', { class: 'ps-none' }, h('b', {}, 'No such part in the library'), h('p', {}, 'Try fewer words, or make it:'), chooser()));
    return;
  }
  list.replaceChildren(h('div', { class: 'pv-head', 'aria-hidden': 'true' }, ['', 'Name', 'What it is', 'Kind', 'Pins', 'Values'].map((t) => h('span', {}, t))), ...[...groups].map(([category, parts]) => h('section', {}, h('h4', {}, category, h('small', {}, String(parts.length))),
    entries(parts.map((p) => entry({ look: lookOfPart(p), ...signOf(p), name: p.name, text: p.description || '', facts: facts(p), attrs: { class: 'ps-card', style: `--box:${colorOf(p)}`, 'data-part': p.id, 'aria-pressed': String(lib.part === p.id), title: p.description || null,
      onclick: () => { lib.part = p.id; for (const c of list.querySelectorAll('.ps-card')) c.setAttribute('aria-pressed', String(c.dataset.part === p.id)); drawDetail(); }, ondblclick: () => add(p, true) } }))))));
}

/** What the detailed list says of a part: its kind, its pins, how many values. */
function facts(p) {
  const pins = p.ports || [], ins = pins.filter((q) => q.direction !== 'out').length, values = Object.keys(p.parameters || {}).length;
  return [boxText(boxOf(p))[0], pins.length ? `${ins} in, ${pins.length - ins} out` : p.kind === 'system' ? `${p.system?.members?.length || 0} members` : '', values ? String(values) : ''];
}

/** Which builder: by what one has in hand. */
function chooser() {
  return h('div', { class: 'ps-choose' }, BUILDERS.map((b) => h('button', { type: 'button', onclick: () => go(b.id) },
    h('i', { class: `ps-box${b.box ? '' : ' ps-any'}`, style: b.box ? `background:${b.box}` : null }, b.icon),
    h('span', {}, h('b', {}, b.when), h('small', {}, `${b.name}. Needs ${b.needs}.`)))));
}

async function drawDetail() {
  const pane = $('ps-detail'), part = state.partsById[lib.part];
  if (!part) { pane.replaceChildren(h('h3', {}, 'Choose a part'), h('p', {}, 'Its pins and values show here before you add it.'), h('h3', {}, 'Not in the library? Make it'), chooser()); return; }
  const [box, about] = boxText(boxOf(part)), pins = h('div', { class: 'ps-pins' }, h('p', { class: 'ps-soft' }, 'Reading its pins…'));
  const values = Object.entries(part.parameters || {}).filter(([, v]) => typeof v === 'number' || typeof v === 'string' || typeof v === 'boolean');
  const change = variant(part), form = shaper(part), from = (open) => () => { came = 'library'; return open(); }, own = change && from(change), view = h('div', { class: 'pv-host', id: 'ps-picture' });
  pane.replaceChildren(...[
    h('div', { class: 'ps-title' }, glyph(part), h('b', {}, part.name)), view,
    h('p', { class: 'ps-tag' }, h('i', { class: 'ps-box', style: `background:${colorOf(part)}` }), h('b', {}, box), ` ${about}`),
    part.description ? h('p', {}, part.description) : null,
    h('div', { class: 'ps-do' }, h('button', { type: 'button', class: 'primary', id: 'ps-add', onclick: () => add(part) }, 'Add to the schematic'),
      h('button', { type: 'button', title: 'Add it and leave this window open for the next one (or double-click its card)', onclick: () => add(part, true) }, 'Add, and choose another'),
      own ? h('button', { type: 'button', id: 'ps-change', title: mine(part) ? 'Opens it in the editor it was made in' : 'Opens it in its editor, to save one of your own; the ready part stays as it is', onclick: own }, mine(part) ? '✎ Change it…' : '✎ Change it into my own…') : null,
      form ? h('button', { type: 'button', id: 'ps-shape', title: mine(part) ? 'Its 3-D model: sizes, shapes, colours, joints' : 'Its 3-D model: sizes, shapes, colours, joints. The ready part stays as it is, a version of your own gets the shape', onclick: from(form) }, '✎ Edit its 3-D shape…') : null,
      part.id.startsWith('devboard_') && !part.board_file && !part.made ? h('button', { type: 'button', title: 'The same board with a firmware file of yours', onclick: from(() => EDITORS.version.open('', { doc: { name: `My ${part.name}`, base: part.id, values: {}, firmware: '' } })) }, 'Only other firmware…') : null),
    h('h3', { 'data-seg': 'connects' }, 'How it connects'), pins,
    values.length ? h('h3', { 'data-seg': 'behaves' }, `Values you can change (${values.length})`) : null,
    values.length ? h('table', { class: 'ps-values' }, values.slice(0, 14).map(([k, v]) => h('tr', {}, h('td', {}, k.replace(/_/g, ' ')), h('td', {}, typeof v === 'number' ? String(Number(v.toPrecision(5))) : String(v))))) : null,
    values.length > 14 ? h('p', { class: 'ps-soft' }, `and ${values.length - 14} more, in the inspector once it is on the schematic`) : null,
    own ? null : h('p', { class: 'ps-soft' }, fixed(part))].filter(Boolean));
  picture(view, lookOfPart(part));
  if (part.kind === 'bus') { pins.replaceChildren(h('p', { class: 'ps-soft' }, 'Wire the ⇄ pins of the parts that share it. Parts that use the same name meet on it.')); return; }
  try {
    if (!lib.nodes.has(part.id)) lib.nodes.set(part.id, (await api('instantiate', { part: part.id, id: 'preview', root: state.graph?.root || '', signals: {} })).node);
    if (lib.part === part.id) pins.replaceChildren(...drawPins(lib.nodes.get(part.id).ports || [], part));
  } catch { if (lib.part === part.id) pins.replaceChildren(h('p', { class: 'ps-soft' }, 'Its pins depend on the project: they show once it is on the schematic.')); }
}

/** The part as it will be drawn: inputs left, outputs right. */
function drawPins(ports, part) {
  if (!ports.length) return [h('p', { class: 'ps-soft' }, 'No pins of its own.')];
  const inputs = ports.filter((p) => p.direction !== 'out'), outputs = ports.filter((p) => p.direction === 'out'), most = 12;
  const rows = Math.min(most, Math.max(inputs.length, outputs.length)), svg = block(part.name, colorOf(part), inputs, outputs, { most, words: `${part.name}: ${inputs.length} inputs, ${outputs.length} outputs` });
  const hiddenPins = Math.max(0, inputs.length - rows) + Math.max(0, outputs.length - rows);
  return [svg, h('p', { class: 'ps-soft' }, `${inputs.length} in on the left, ${outputs.length} out on the right${hiddenPins ? `; ${hiddenPins} more not drawn here` : ''}`)];
}

/** Opens the part in the builder it can be changed in, or null. */
function variant(part) {
  const { options = {} } = part.template || {};
  if (part.id.startsWith('actuatormod_')) return () => actuator.openActuatorEditor(part.id.slice('actuatormod_'.length));
  if (part.id.startsWith('displaymod_')) return () => display.openDisplayEditor(part.id.slice('displaymod_'.length));
  if (options.emulation) return () => emulation.openEmulationEditor(options.emulation);
  if (part.board_file) return () => board.openBoardEditor(options.board);
  if (part.id.startsWith('user_')) return () => { const node = lib.nodes.get(part.id); if (node) document.dispatchEvent(new CustomEvent('builder:node', { detail: { ...node, part: part.id } })); else toast('Its pins are still being read', true); };
  return changer(part);
}
/** What the button to it says, and why there is none. */
const mine = (part) => part.category === 'My parts' || Boolean(part.made || part.board_file);
const fixed = (part) => (part.kind === 'instance' && !Object.keys(part.parameters || {}).length ? 'It has no values to change here: its file is chosen in the panel on the right of the schematic, once it is placed.' : '');

let adding = false;
async function add(part, stay = false) {
  if (!state.graph) return toast('Open or create a project first', true);
  if (adding) return;                                                // a double-click on the button is one part
  adding = true;
  try {
    const { placePart } = await import('./place.js');
    const nodes = state.graph.nodes;
    const x = nodes.length ? Math.min(...nodes.map((n) => n.x)) + 80 : 140;
    const y = nodes.length ? Math.max(...nodes.map((n) => n.y + 60 + 10 * (n.ports?.length || 0))) + 60 : 80;
    const node = await placePart(part.id, x, y);
    if (stay) { emit('selection'); toast(`${part.name} is on the schematic`); } else document.dispatchEvent(new CustomEvent('catalog:added', { detail: node.id }));
  } catch (error) { toast(error.message, true); } finally { adding = false; }
}

// -- how it opens ----------------------------------------------------------------------------------------------------------
build();
$('btn-add')?.addEventListener('click', () => openStudio());
document.addEventListener('workspace', (e) => {
  if (e.detail === 'builder') { const now = top(); if (now) reveal(now.id); else go('library'); } else if (isOpen()) hide();
});
document.addEventListener('catalog:added', () => { if (isOpen()) hide(); });      // the new part is shown on the sheet
document.addEventListener('parts-changed', () => { lib.nodes.clear(); if (isOpen() && mode === 'library') { drawParts(); drawDetail(); } });
if (document.body.dataset.workspace === 'builder') go('library');
