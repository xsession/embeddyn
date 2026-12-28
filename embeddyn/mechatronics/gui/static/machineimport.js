// embeddyn Lab: "Machine from CAD" of Add component. A STEP or GLB file (or the folder of a repository) and the settings
// of the firmware become a machine: gui/machineimport.py finds what moves, lays the cables and makes the controller. Here
// one sees the draft, moves its joints, corrects what was understood wrongly, and saves it as a system of the library.
import { cableBodies } from './cables3d.js';
import { frames, placed, solve } from './bodymodel.js';
import { onMeshes, solidBodies } from './bodyshapes.js';
import { askSure, pickPath } from './browse.js';
import { cameraFor, I, orbit, paint } from './render3d.js';
import { api, state as lab, toast } from './store.js';

const $ = (id) => document.getElementById(id);
const ID = 'machine-import';
const h = (tag, attrs = {}, ...children) => {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v === undefined || v === null || v === false) continue;
    if (k.startsWith('on')) e.addEventListener(k.slice(2), v); else if (k === 'class') e.className = v; else if (k in e && k !== 'list') e[k] = v; else e.setAttribute(k, v);
  }
  e.append(...children.flat(Infinity).filter((c) => c !== null && c !== undefined && c !== false));
  return e;
};
const field = (label, input, hint) => h('label', { class: 'be-field', title: hint || null }, h('span', {}, label), input);
const short = (v) => String(Number(Number(v).toFixed(1)));
const CONTROL = [['auto', 'As its settings say'], ['klipper', 'Klipper, a 3-D printer'], ['grbl', 'Grbl, a laser cutter or CNC'], ['sweep', 'None: each joint to and fro']];
const PROGRAMS = [['mcu', 'Microcontroller'], ['fpga', 'FPGA'], ['computer', 'Computer'], ['none', 'Takes no program']], RUNS = [['motion', 'Moves the axes'], ['own', 'Its own program'], ['nothing', 'Nothing yet']];
const JOINTS = [['fixed', 'fixed'], ['slide', 'slides'], ['hinge', 'turns']];
const blank = () => ({ path: '', settings: '', name: '', control: 'auto', flip: [], links: {}, joints: {}, programs: {}, wires: [] });
const m = { given: blank(), cad: '', found: null, others: [], state: '', said: '', result: null, changed: false, at: {}, sel: '', solved: null, timer: 0, camera: cameraFor([600, 600, 600]), waiting: 0, through: true };

// -- the window -------------------------------------------------------------------------------------------------------
function build() {
  if ($(ID)) return;
  const root = h('div', { id: ID, class: 'modal hidden', role: 'dialog', 'aria-label': 'Machine from CAD' }, h('div', { class: 'be-box' },
    h('div', { class: 'modal-head' }, h('b', { id: 'mi-title' }, 'Machine from CAD'), h('span', { class: 'be-actions' },
      h('button', { id: 'mi-new', title: 'Another machine', onclick: () => leave(() => { reset(); draw(); }) }, 'Another file'),
      h('button', { id: 'mi-save', title: 'Write it to your library', onclick: () => save(false) }, 'Save'),
      h('button', { id: 'mi-place', class: 'primary', title: 'Save it and put it on the schematic, wired, with its controller', onclick: () => save(true) }, 'Add to the schematic'),
      h('button', { class: 'be-x', title: 'Close', onclick: () => leave(close) }, '✕'))),
    h('div', { id: 'mi-body' })));
  ($('ps-stage') || document.body).append(root);
  root.addEventListener('keydown', (e) => { e.stopPropagation(); if (e.key === 'Escape' && !e.target.matches('input, select')) leave(close); });
  onMeshes(paintSoon);
}
const close = () => $(ID).classList.add('hidden');
function reset() { clearTimeout(m.timer); Object.assign(m, { given: blank(), cad: '', found: null, others: [], state: '', said: '', result: null, changed: false, at: {}, sel: '', board: '', solved: null }); }
async function leave(then) {
  if (session.dirty() && !await askSure('Discard this machine? It is not saved.')) return;
  if (session.dirty()) reset();
  then();
}
export const session = { element: ID, editing: () => Boolean(m.found || m.state === 'working'), dirty: () => Boolean(m.found && !m.result), leave, restart: () => leave(() => { reset(); draw(); }) };
export async function openMachineImport() { build(); $(ID).classList.remove('hidden'); document.dispatchEvent(new CustomEvent('part-studio', { detail: 'machine' })); draw(); }

// -- the work, on the server --------------------------------------------------------------------------------------------
const ask = (body) => api('machine/import', body);
const plain = (error) => String(error.message || error).replace(/^\w+Error: /, '');
/** Settings that are null: those that lie in the folder are taken. */
async function begin(what = 'draft') {
  try { take(await ask({ do: what, given: { ...m.given, wires: m.given.wires.filter(([a, b]) => a && b), settings: m.given.settings || (m.found ? '' : null) } })); } catch (error) { m.state = 'failed'; m.said = plain(error); draw(); return false; }
  while (m.state === 'working') {
    await new Promise((done) => { m.timer = setTimeout(done, 400); });
    try { take(await ask({ cad: m.cad })); } catch (error) { m.state = 'failed'; m.said = plain(error); draw(); }
  }
  return m.state === 'ready';
}
function take(now) {
  const before = m.state;
  m.cad = now.cad; m.state = now.state; m.said = now.said; m.others = now.others; m.result = now.result;
  if (now.parts) { lab.parts = now.parts; document.dispatchEvent(new CustomEvent('parts-changed')); }
  if (now.found) {
    const first = !m.found;
    m.found = now.found; m.given.name = now.given.name; m.given.settings = now.given.settings; m.changed = false;
    m.solved = solve(now.found.body);
    m.at = {};
    draw();
    if (first) fit();
  } else if (before !== m.state || !$('mi-said')) draw(); else $('mi-said').textContent = `${m.said} …`;
}
async function save(place) {
  if (!m.found) return;
  if (place && !lab.graph) { toast('Open or create a project first', true); return; }
  if (!m.result || m.changed) {
    const taken = lab.partsById[`made_${m.found.ref}`];
    if (taken && !m.result && !await askSure(`Replace the saved machine ${taken.name}?`)) return;
    if (!await begin('save')) return;
    toast(`${m.found.name} is in the library, under My parts`);
  }
  if (!place) return;
  try {
    const { placePart } = await import('./place.js'), nodes = lab.graph.nodes || [];
    const node = await placePart(m.result.part, nodes.length ? Math.min(...nodes.map((n) => n.x)) + 80 : 320, nodes.length ? Math.max(...nodes.map((n) => n.y)) + 160 : 80);
    close();
    document.dispatchEvent(new CustomEvent('catalog:added', { detail: node.id }));
  } catch (error) { toast(plain(error), true); }
}

// -- what is on it ------------------------------------------------------------------------------------------------------
function fileField(label, key, options, hint) {
  const input = h('input', { value: m.given[key], spellcheck: false, placeholder: options.placeholder, onchange: () => { m.given[key] = input.value.trim(); touched(); } });
  const pick = (mode, text, title) => h('button', { type: 'button', title, onclick: async () => {
    const got = await pickPath({ mode, ext: options.ext, title, start: (input.value || m.given.path).replace(/[\\/][^\\/]*$/, '') });
    if (got) { m.given[key] = input.value = got; touched(); }
  } }, text);
  return h('div', { class: 'mi-file' }, field(label, input, hint), pick('file', 'File…', `${label}: a file`), options.folder ? pick('dir', 'Folder…', `${label}: a folder`) : null);
}
function touched() { m.changed = true; const b = $('mi-again'); if (b) { b.disabled = false; b.classList.add('primary'); } const s = $('mi-stale'); if (s) s.hidden = false; }
const sources = () => [
  fileField('CAD', 'path', { ext: '.step,.stp,.glb,.zip', folder: true, placeholder: 'STEP, GLB, zip, or a folder' }, 'The assembly of the whole machine. In a folder the largest assembly is taken'),
  fileField('Firmware settings', 'settings', { ext: '.cfg,.txt,.nc,.settings', placeholder: 'none: usual values' }, 'printer.cfg of Klipper, or a text file with what Grbl lists for $$'),
  field('Name', h('input', { value: m.given.name, placeholder: 'from the file', onchange: (e) => { m.given.name = e.target.value; touched(); } })),
  field('Runs it', select(CONTROL, m.given.control, (v) => { m.given.control = v; touched(); }), 'The firmware of the emulated controller')];
function select(list, value, change, more = {}) { return h('select', { ...more, onchange: (e) => change(e.target.value) }, list.map(([v, text]) => h('option', { value: v, selected: v === value }, text))); }

function draw() {
  const body = $('mi-body'); if (!body) return;
  $('mi-title').textContent = m.found ? m.found.name : 'Machine from CAD';
  for (const id of ['mi-save', 'mi-place', 'mi-new']) $(id).disabled = m.state === 'working' || (id !== 'mi-new' && !m.found);
  if (m.state === 'working') { body.replaceChildren(h('div', { class: 'be-wait' }, h('p', { id: 'mi-said', 'aria-live': 'polite' }, `${m.said} …`), h('p', { class: 'ps-soft' }, 'A large STEP file takes some minutes the first time.'))); return; }
  const failed = m.state === 'failed' ? h('p', { class: 'be-finding error', role: 'alert' }, m.said) : null;
  if (!m.found) {
    body.replaceChildren(h('div', { class: 'mi-start' }, h('h3', {}, 'The files of the machine'), sources(), failed,
      h('div', { class: 'be-row' }, h('button', { id: 'mi-again', class: 'primary', onclick: () => (m.given.path ? begin() : toast('Choose the CAD first', true)) }, 'Read it')),
      h('p', { class: 'ps-soft' }, 'It looks for rails and carriages, hinges, motors, boards and switches by their names and shapes, and draws the cables between them. You see a draft and correct it before anything is saved.')));
    return;
  }
  const f = m.found, was = [...body.querySelectorAll('.be-side, .mi-tree')].map((q) => q.scrollTop);
  body.replaceChildren(h('div', { class: 'be-edit mi-edit' },
    h('div', { class: 'be-side' }, h('h4', {}, 'What moves'), f.links.map(linkRow), h('div', { class: 'be-row' }, h('button', { type: 'button', title: 'A part that moves and was not found', onclick: addLink }, '＋ Moving part')),
      h('h4', {}, 'Assemblies'), h('p', { class: 'ps-soft' }, 'Which moving part each belongs to.'), h('div', { class: 'mi-tree' }, f.tree.map(treeRow))),
    h('div', { class: 'mi-middle' }, h('canvas', { id: 'mi-canvas', class: 'pf-scene', tabIndex: 0, 'aria-label': 'The machine. Drag to look round, wheel to come nearer' }), h('div', { class: 'mi-move' }, moving().map(slider),
      h('label', { class: 'pf-tick' }, h('input', { type: 'checkbox', checked: m.through, onchange: (e) => { m.through = e.target.checked; paintSoon(); } }), 'See through the frame'))),
    h('div', { class: 'be-side' }, h('div', { class: 'be-row' }, h('button', { id: 'mi-again', class: m.changed ? 'primary' : '', disabled: !m.changed, onclick: () => begin() }, 'Work it out again')),
      h('p', { id: 'mi-stale', class: 'be-finding warning', hidden: !m.changed }, 'Changed: the picture shows it after working it out again.'), failed,
      h('h4', {}, 'Look at this'), f.notes.length + f.warnings.length ? [...f.notes, ...f.warnings].map((t) => h('p', { class: 'be-finding warning' }, t)) : h('p', { class: 'be-finding ok' }, 'Nothing doubtful.'),
      h('h4', {}, 'Files'), sources(),
      Object.keys(f.axes).length ? [h('h4', {}, 'Axes of the firmware'), Object.entries(f.axes).map(axisRow)] : null,
      h('h4', {}, 'Programmable parts'), f.boards.map(boardRow), h('div', { class: 'be-row' }, h('button', { type: 'button', title: 'A board that the CAD does not show', onclick: addBoard }, '＋ Board')),
      f.boards.filter((q) => q.runs === 'own').length ? wireRows() : null,
      h('details', {}, h('summary', {}, `${f.devices.length} motors, boards and switches`), f.devices.map((q) => h('p', { class: 'ps-soft' }, `${q.kind}: ${q.name}, on ${q.link}`))),
      h('details', {}, h('summary', {}, `${f.cables.length} cables`), f.cables.map((q) => h('p', { class: 'ps-soft' }, `${q.name}, to ${q.to}${q.over ? ', over a joint' : ''}`))))));
  [...body.querySelectorAll('.be-side, .mi-tree')].forEach((q, k) => { q.scrollTop = was[k] || 0; });
  canvasReady();
}
const names = () => m.found.links.map((q) => q.name);
const jointOf = (q) => ({ parent: q.parent, joint: q.joint, axis: q.axis, low: q.low, high: q.high, ...(m.given.joints[q.name] || {}) });
function setJoint(q, change) { m.given.joints[q.name] = { ...jointOf(q), ...change }; touched(); }
function linkRow(q) {
  const j = jointOf(q), open = m.sel === q.name, unit = j.joint === 'hinge' ? '°' : 'mm', moves = j.joint !== 'fixed' && q.parent;
  const number = (key, text) => field(text, h('input', { type: 'number', step: 'any', value: j[key] ?? '', onchange: (e) => setJoint(q, { [key]: Number(e.target.value) }) }));
  return h('div', { class: `pf-item${open ? ' sel' : ''}`, 'data-link': q.name },
    h('button', { type: 'button', class: 'mb-link', 'aria-expanded': String(open), title: q.why || null, onclick: () => { m.sel = open ? '' : q.name; draw(); } },
      h('i', { 'aria-hidden': 'true' }, { hinge: '⟲', slide: '↔' }[j.joint] || '▪'), h('span', {}, q.name), h('small', {}, moves ? `${j.axis}, ${short(j.low ?? 0)} … ${short(j.high ?? 0)} ${unit}` : `${short(q.mass)} kg`)),
    open ? [h('p', { class: 'ps-soft' }, `${q.bodies} bodies, ${short(q.mass)} kg${q.why ? `. ${q.why}` : ''}`),
      q.parent ? [field('Carried by', select(names().filter((n) => n !== q.name).map((n) => [n, n]), j.parent, (v) => setJoint(q, { parent: v }))),
        field('It', select(JOINTS, j.joint, (v) => { setJoint(q, { joint: v }); draw(); })),
        moves ? [field(j.joint === 'hinge' ? 'About' : 'Along', select([['x', 'x: right'], ['y', 'y: up'], ['z', 'z: to the front']], j.axis, (v) => setJoint(q, { axis: v }))), number('low', `From, ${unit}`), number('high', `To, ${unit}`),
          q.low_why || q.high_why ? h('p', { class: 'ps-soft' }, [q.low_why && `Stops below at ${q.low_why}`, q.high_why && `above at ${q.high_why}`].filter(Boolean).join(', ')) : null] : null] : null] : null);
}
const boardOf = (q) => ({ kind: q.kind, chip: q.chip, runs: q.runs, file: q.file, beside: q.beside, spi: q.spi, select: q.select, console: q.console, ...tidy(m.given.programs[q.id]) });
const tidy = (said = {}) => ({ ...said, ...(said.firmware || said.design ? { file: said.firmware || said.design } : {}) });
function setBoard(q, change) {
  const { file, ...now } = { ...boardOf(q), ...change }, said = Object.fromEntries(Object.entries(now).filter(([, v]) => v !== undefined && v !== null && v !== ''));
  if (file) { said[said.kind === 'fpga' ? 'design' : 'firmware'] = file; delete said[said.kind === 'fpga' ? 'firmware' : 'design']; }
  m.given.programs[q.id] = said; touched();
}
/** A board or an FPGA, and what runs on it. */
function boardRow(q) {
  const b = boardOf(q), open = m.board === q.id, fpga = b.kind === 'fpga', takes = fpga || b.kind === 'mcu';
  const text = (key, label, hint, holder) => field(label, h('input', { value: b[key] || '', placeholder: holder || '', spellcheck: false, onchange: (e) => setBoard(q, { [key]: e.target.value.trim() }) }), hint);
  const file = h('input', { value: b.file || '', spellcheck: false, placeholder: fpga ? 'Verilog, its folder, or design.json' : '.elf, .hex or .bin', onchange: () => { setBoard(q, { file: file.value.trim(), runs: file.value.trim() ? 'own' : 'nothing' }); draw(); } });
  const pick = (mode, words) => h('button', { type: 'button', onclick: async () => { const got = await pickPath({ mode, ext: fpga ? '.v,.sv,.json' : '.elf,.axf,.out,.hex,.bin', title: `The program of ${q.name}`, start: (file.value || m.given.path).replace(/[\\/][^\\/]*$/, '') }); if (got) { setBoard(q, { file: got, runs: 'own' }); draw(); } } }, words);
  return h('div', { class: `pf-item${open ? ' sel' : ''}`, 'data-board': q.id },
    h('button', { type: 'button', class: 'mb-link', 'aria-expanded': String(open), title: q.why || null, onclick: () => { m.board = open ? '' : q.id; draw(); } }, h('i', { 'aria-hidden': 'true' }, fpga ? '▦' : b.kind === 'mcu' ? '▣' : '▢'), h('span', {}, q.name), h('small', {}, b.chip || (b.kind === 'computer' ? 'computer' : takes ? 'chip?' : '')))
    , h('p', { class: 'ps-soft' }, q.says),
    open ? [field('It is', select(PROGRAMS, b.kind, (v) => { setBoard(q, { kind: v, ...(v === b.kind ? {} : { file: '', runs: 'nothing' }) }); draw(); })),
      takes ? [text('chip', 'Chip', 'What is printed on it', fpga ? 'e.g. XC7A35T' : 'e.g. STM32G0B1'), field('Runs', select(fpga ? RUNS.slice(1) : RUNS, b.runs, (v) => { setBoard(q, { runs: v }); draw(); })),
        b.runs === 'own' ? [h('div', { class: 'mi-file' }, field(fpga ? 'Design' : 'Firmware', file), pick('file', 'File…'), fpga ? pick('dir', 'Folder…') : null),
          fpga ? [field('Beside', select([['', 'on its own'], ...m.found.boards.filter((o) => boardOf(o).kind === 'mcu' && boardOf(o).runs === 'own').map((o) => [o.id, o.name])], b.beside || '', (v) => { setBoard(q, { beside: v }); draw(); }), 'The board whose firmware talks to it over SPI'), b.beside ? [text('spi', 'On', 'The SPI controller of that chip', 'e.g. spi1'), text('select', 'Chip select', 'The pin of that chip that selects the FPGA', 'e.g. PA4')] : null]
            : text('console', 'Talks on', 'The serial port of its messages. Empty: it is listened for when the machine is saved', 'found by listening')] : null] : null] : null);
}
function addBoard() {
  let k = 1; while (m.found.boards.some((q) => q.id === `board${k}`)) k += 1;
  m.found.boards.push({ id: `board${k}`, name: `board${k}`, kind: 'mcu', chip: '', runs: 'nothing', file: '', says: 'Say its chip and its program' });
  m.board = `board${k}`; m.given.programs[m.board] = { kind: 'mcu', runs: 'nothing' }; touched(); draw();
}
/** Pins of the boards joined with each other or with the machine. */
function wireRows() {
  const box = (row, k, holder) => h('input', { value: row[k], placeholder: holder, spellcheck: false, 'aria-label': holder, onchange: (e) => { row[k] = e.target.value.trim(); touched(); } });
  return h('details', { open: m.given.wires.length > 0 }, h('summary', {}, 'Wires between them'), m.given.wires.map((row, n) => h('div', { class: 'be-row' }, box(row, 0, 'tool.usart1'), '–', box(row, 1, 'panel.usart1'), h('button', { type: 'button', title: 'Remove', onclick: () => { m.given.wires.splice(n, 1); touched(); draw(); } }, '✕'))),
    h('button', { type: 'button', onclick: () => { m.given.wires.push(['', '']); draw(); } }, '＋ Wire'));
}
function addLink() {
  let k = 1; while (names().includes(`part${k}`)) k += 1;
  const name = `part${k}`;
  m.given.joints[name] = { parent: names()[0], joint: 'slide', axis: 'x', low: 0, high: 100 };
  m.found.links.push({ name, parent: names()[0], joint: 'slide', axis: 'x', low: 0, high: 100, bodies: 0, mass: 0, why: 'Say below which assemblies belong to it' });
  m.sel = name; touched(); draw();
}
function treeRow(q) {
  const now = m.given.links[q.path] ?? q.link;
  return h('label', { class: 'mi-branch', style: `padding-left:${4 + q.level * 11}px`, title: q.path }, h('span', {}, q.name), h('small', {}, q.bodies),
    select([...(q.link === '*' ? [['*', 'several']] : []), ...names().map((n) => [n, n]), ['', 'left out']], now, (v) => { if (v === '*') delete m.given.links[q.path]; else m.given.links[q.path] = v; touched(); }, { 'aria-label': `${q.name} belongs to` }));
}
function axisRow([axis, a]) {
  const flipped = m.given.flip.includes(axis);
  return h('div', { class: 'be-row' }, h('small', {}, `${axis.toUpperCase()}: ${a.link}, 0 … ${short(a.high)} mm`), h('label', { class: 'pf-tick', title: 'Its zero is at the other end' },
    h('input', { type: 'checkbox', checked: flipped, onchange: (e) => { m.given.flip = m.given.flip.filter((n) => n !== axis).concat(e.target.checked ? [axis] : []); touched(); } }), 'Other end'));
}

// -- the picture --------------------------------------------------------------------------------------------------------
const moving = () => m.found.links.filter((q) => q.parent && q.joint !== 'fixed' && q.bodies && jointId(q.name));
const jointId = (link) => (m.solved?.joints.find((j) => [`${link}_position`, `${link}_angle`].includes(j.id)) || {}).id;
const values = () => Object.fromEntries(moving().map((q) => [jointId(q.name), m.at[q.name] ?? q.start ?? 0]));
function slider(q) {
  const unit = q.joint === 'hinge' ? '°' : 'mm', said = h('output', {}, `${short(m.at[q.name] ?? q.start ?? 0)} ${unit}`);
  return h('label', {}, h('span', {}, q.name), h('input', { type: 'range', min: q.low, max: q.high, step: 0.5, value: m.at[q.name] ?? q.start ?? 0, oninput: (e) => { m.at[q.name] = Number(e.target.value); said.textContent = `${short(m.at[q.name])} ${unit}`; paintSoon(); } }), said);
}
function canvasReady() {
  const canvas = $('mi-canvas');
  orbit(canvas, m.camera, paintSoon, { min: 0.05, max: 40 });
  new ResizeObserver(paintSoon).observe(canvas);
  paintSoon();
}
function paintSoon() {
  if (m.waiting) return;
  m.waiting = requestAnimationFrame(() => {
    m.waiting = 0;
    const canvas = $('mi-canvas'); if (!canvas?.isConnected || !m.solved) return;
    const at = frames(m.solved, values()), size = Math.max(1.2, m.camera.dist * 1.6);
    paint(canvas, m.camera, [...solidBodies(m.solved, at, I(), (s) => (m.through && ['', undefined].includes(s.rides) && s.shape === 'file' ? { alpha: 0.14 } : null)), ...cableBodies(canvas, m.solved, at, values(), I(), () => null).bodies], { floor: { size, tile: size > 6 ? 0.5 : size > 2 ? 0.2 : 0.05, y: 0 } });
  });
}
function fit() {
  const box = $('mi-canvas'), at = frames(m.solved, values()), low = [1e9, 1e9, 1e9], high = [-1e9, -1e9, -1e9];
  for (const s of m.solved.solids) { const p = placed(s, at[s.rides] || at['']).at, r = Math.max(...s.dims) / 2; for (let k = 0; k < 3; k++) { low[k] = Math.min(low[k], p[k] - r); high[k] = Math.max(high[k], p[k] + r); } }
  if (high[0] > low[0]) Object.assign(m.camera, { dist: Math.max(0.15, 0.00125 * Math.hypot(...high.map((v, k) => v - low[k])) * Math.max(1, 1.1 * (box?.clientHeight || 1) / (box?.clientWidth || 1))), target: high.map((v, k) => (v + low[k]) / 2000) });
  paintSoon();
}
