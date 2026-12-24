// The editor of a 3-D body of one's own, inside the "3-D body" part of Add component (partforms.js): shapes that are clicked,
// moved and sized in the picture, parameters and formulas behind their measures, constraints that hold them to each other,
// and joints that signals move. What it all adds up to is worked out by bodymodel.js; the server checks and saves.
import { askSure, pickPath, projectFolder } from './browse.js';
import { AXES, direction, evaluate, extent, faceHit, FACES, frames, fromReady, HOLDS, moved, pins, plain, placed, rename, ROUND, said, settle, SHAPES, snap, solve, TEMPLATES, uses } from './bodymodel.js';
import { modelFile, onMeshes, readAgain, solidBodies } from './bodyshapes.js';
import { cameraFor, I, loadShapes, orbit, paint } from './render3d.js';
import { api, state, toast } from './store.js';

function h(tag, attrs = {}, ...children) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v === undefined || v === null || v === false) continue;
    if (k.startsWith('on')) e.addEventListener(k.slice(2), v);
    else if (k === 'class') e.className = v;
    else if (k.startsWith('data-') || k.startsWith('aria-') || k === 'list' || k === 'style') e.setAttribute(k, v);
    else if (k in e) e[k] = v;
    else e.setAttribute(k, v);
  }
  e.append(...children.flat(Infinity).filter((c) => c !== null && c !== undefined && c !== false));
  return e;
}
export const PART = 'scene_model';
export const starts = () => Object.values(TEMPLATES).map(([name, text, make]) => ({ name, text, doc: { name: name.replace(/^\S+ /, ''), base: PART, settings: { x: 0, z: 0, yaw: 0, unit: 'auto', model: make() } } }));
const short = (v) => String(Number(Number(v).toFixed(2)));
const AXIS_COLOR = { x: '#e0484d', y: '#3fa34d', z: '#3d7be0' }, UNDO = 80;
const KINDS = 'STEP, SolidCraft, GLB, OBJ, STL or VRML', FILES = '.step,.sc,.stp,.glb,.obj,.stl,.wrl,.vrml,.zip';
const TABS = [['solids', 'Shapes'], ['params', 'Parameters'], ['rules', 'Constraints'], ['joints', 'Motion']];

/** What the editor remembers of the part that is open: the tab, what is selected, where the joints are, what can be undone. */
const views = new WeakMap();
function viewOf(ed) {
  let ui = views.get(ed.doc);
  if (!ui) {
    views.set(ed.doc, ui = { tab: 'solids', sel: null, tool: 'move', snap: 1, values: {}, undo: [], redo: [], last: '', at: 0, hold: 'onto', a: '', b: '', unit: '', up: '', pick: null, over: null, centre: true });
    ui.solved = settle(ed.doc.settings.model);
  }
  return ui;
}
const modelOf = (ed) => ed.doc.settings.model;
const find = (ed) => { const { sel } = viewOf(ed), m = modelOf(ed); return !sel ? null : sel.type === 'solid' ? m.solids.find((s) => s.id === sel.id) : sel.type === 'joint' ? m.joints.find((j) => j.id === sel.id) : m.rules[sel.id]; };

/** Change the model: `key` joins the steps of one drag into one undo, `held` is the shape that others follow. */
function change(ed, work, { key = '', held = '', quiet = false } = {}) {
  const ui = viewOf(ed), before = JSON.stringify(modelOf(ed));
  try { work(modelOf(ed)); } catch (error) { ed.doc.settings.model = JSON.parse(before); toast(error.message, true); redrawForm(ed); return false; }
  if (JSON.stringify(modelOf(ed)) === before) { if (!quiet) redrawForm(ed); return true; }
  if (!key || key !== ui.last || performance.now() - ui.at > 1200) { ui.undo.push(before); if (ui.undo.length > UNDO) ui.undo.shift(); }
  ui.redo = []; ui.last = key; ui.at = performance.now();
  ui.solved = settle(modelOf(ed), held);
  ed.changed();
  if (!quiet) redrawForm(ed);
  ed.bodyPaint?.();
  return true;
}
function step(ed, from, to) {
  const ui = viewOf(ed), text = ui[from].pop();
  if (!text) return;
  ui[to].push(JSON.stringify(modelOf(ed)));
  ed.doc.settings.model = JSON.parse(text);
  ui.last = ''; ui.solved = solve(modelOf(ed));
  if (!find(ed)) ui.sel = null;
  ed.changed(); redrawForm(ed); ed.bodyPaint?.();
}
let pressed = false;                                               // the mouse button is down: what it presses must still be there when it comes up
window.addEventListener('mousedown', () => { pressed = true; }, true);
for (const over of ['mouseup', 'dragend', 'blur']) window.addEventListener(over, () => { pressed = false; }, true);
const FIELDS = 'input, select, textarea, button';
/** Right after what the browser is doing now; a timer can come a second late, when the next field is being written in already. */
const next = new MessageChannel(), soon = [];
next.port1.onmessage = () => soon.shift()?.();
const after = (work) => { soon.push(work); next.port2.postMessage(0); };
/** The left side anew, with the field one was in still in hand. It waits a moment: a Tab first gets to the next field, a click to its button. */
function redrawForm(ed) {
  const doc = ed.doc, turn = ed.bodyForm = (ed.bodyForm || 0) + 1;
  after(() => {
    if (ed.doc !== doc || ed.bodyForm !== turn) return;
    if (pressed) return window.addEventListener('mouseup', () => redrawForm(ed), { once: true });
    const left = ed.put('left'), was = left.contains(document.activeElement) ? document.activeElement : null, key = was?.dataset.k, top = left.scrollTop;
    const before = [...left.querySelectorAll(FIELDS)], nth = before.indexOf(was), marked = was?.matches('input:not([type]), input[type=text]') ? [was.selectionStart, was.selectionEnd, was.value.length] : null;
    ed.form(); left.scrollTop = top;
    const chosen = left.querySelector('.bb-list .sel'), list = chosen?.parentElement;
    if (chosen) list.scrollTop = Math.max(0, chosen.offsetTop - list.offsetTop - list.clientHeight / 2);
    const fields = [...left.querySelectorAll(FIELDS)], now = !was ? null : key ? left.querySelector(`[data-k="${CSS.escape(key)}"]`) : fields.length === before.length ? fields[nth] : null;
    now?.focus({ preventScroll: true });
    if (marked && now?.setSelectionRange) { if (marked[0] === 0 && marked[1] === marked[2]) now.select(); else now.setSelectionRange(marked[0], marked[1]); }   // a Tab marks all of a field: what is typed next takes its place
    tools(ed);
  });
}
function select(ed, type, id, tab = true) {
  const ui = viewOf(ed);
  ui.sel = type ? { type, id } : null;
  if (type && tab) ui.tab = { solid: 'solids', joint: 'joints', rule: 'rules' }[type];
  redrawForm(ed); ed.bodyPaint?.();
}
const fresh = (model, base) => { const taken = new Set([...model.params.map((p) => p.name), ...model.solids.map((s) => s.id), ...model.joints.map((j) => j.id)]); let n = 1, name = base; while (taken.has(name)) name = `${base}_${++n}`; return name; };

// -- fields ------------------------------------------------------------------------------------------------------------------
const row = (label, ...inputs) => h('div', { class: 'be-field' }, h('span', {}, label), inputs.length > 1 ? h('span', { class: 'bb-triple' }, inputs) : inputs[0]);
/** A number or a formula. What a formula comes to is shown behind it; a wrong one says so where it stands. */
function measure(ed, key, value, set, { title = '', placeholder = '', unit = 'mm', extra = {} } = {}) {
  const ui = viewOf(ed), formula = value !== '' && value !== undefined && value !== null && !plain(value);
  let result = '', wrong = '';
  if (formula) try { result = short(evaluate(value, (name) => extra[name] ?? ui.solved.get(name))); } catch (error) { wrong = error.message; }
  const input = h('input', { value: value ?? '', placeholder, spellcheck: false, autocomplete: 'off', 'data-k': key, class: wrong ? 'bad' : formula ? 'fx' : '', title: wrong || [title, 'A number or a formula: length/2 + 5'].filter(Boolean).join('. '), 'aria-label': title,
    onchange: (e) => { const text = e.target.value.trim(); set(text !== '' && plain(text) ? Number(text) : text); },
    onkeydown: (e) => {
      if (!['ArrowUp', 'ArrowDown'].includes(e.key) || !plain(e.target.value)) return;
      e.preventDefault(); e.target.value = short(Number(e.target.value) + (e.key === 'ArrowUp' ? 1 : -1) * (e.shiftKey ? 10 : e.altKey ? 0.1 : 1)); set(Number(e.target.value));
    } });
  return h('span', { class: 'bb-measure' }, input, formula && !wrong ? h('small', { title: `${value} is ${result} ${unit}` }, `= ${result}`) : null);
}
const choose = (key, options, value, set, title = '') => h('select', { 'data-k': key, title, 'aria-label': title, onchange: (e) => set(e.target.value) }, options.map(([v, t]) => h('option', { value: v, selected: v === value }, t)));
const nameField = (ed, kind, name) => row('Name', h('input', { value: name, 'data-k': `${kind}-name`, spellcheck: false, 'aria-label': 'Name', onchange: (e) => {
  const to = e.target.value.trim(), ui = viewOf(ed);
  if (change(ed, (m) => rename(m, kind, name, to)) && ui.sel?.id === name) ui.sel.id = to;
} }));
/** Take something away; what still names it is told, and stays to be put right. */
function remove(ed, kind, name, work) {
  const others = kind === 'rule' ? [] : uses(modelOf(ed), kind, name), ui = viewOf(ed);
  if (kind === 'param' && others.length) return toast(`${name} is used by ${others.join(', ')}: write something else there first`, true);
  ui.sel = null;
  change(ed, work);
  toast(`${name} removed${others.length ? `; ${others.join(', ')} went or changed with it` : ''}. Ctrl+Z takes it back`);
}
const removeSolid = (ed, id) => remove(ed, 'solid', id, (m) => {
  if (m.solids.length === 1) throw new Error('A body needs one shape at least');
  const s = settle(m), was = Object.fromEntries(s.solids.map((q) => [q.id, q]));
  m.solids = m.solids.filter((q) => q.id !== id);
  m.rules = m.rules.filter((r) => r.a !== id && r.b !== id);
  for (const j of m.joints) if (j.of === id) { j.of = ''; j.at = j.at.map((_, k) => s.joints.find((q) => q.id === j.id).at[k]); }
  for (const [o, keys] of [...m.params.map((p) => [p, ['value']]), ...m.solids.map((q) => [q, ['size', 'at', 'turn', 'wall', 'top']]), ...m.rules.map((r) => [r, ['gap']]), ...m.joints.map((j) => [j, ['at', 'min', 'max', 'drive']])]) for (const key of keys) {
    const put = (v) => (typeof v === 'string' ? v.replace(new RegExp(`(?<![\\w.])${id}\\.([xyz])(?!\\w)`, 'g'), (_, axis) => short(was[id].dims[AXES.indexOf(axis)])) : v);       // its sizes in formulas become numbers
    o[key] = Array.isArray(o[key]) ? o[key].map(put) : put(o[key]);
  }
});

// -- the left side ---------------------------------------------------------------------------------------------------------------
export function form(ed) {
  const ui = viewOf(ed), m = modelOf(ed), wrong = (kind) => ui.solved.findings.some((f) => f.level === 'error' && f.of?.startsWith(`${kind}:`));
  const kinds = { solids: 'solid', params: 'param', rules: 'rule', joints: 'joint' };
  return [h('h3', { 'data-seg': 'looks', 'data-seg-own': '1' }, 'The body'),
    h('div', { class: 'bb-tabs', role: 'tablist' }, TABS.map(([id, name]) => h('button', { type: 'button', role: 'tab', 'aria-selected': String(ui.tab === id), class: `${ui.tab === id ? 'active' : ''} ${wrong(kinds[id]) ? 'bad' : ''}`, onclick: () => { if (ui.sel?.type === 'solid') { ui.recent = ui.sel.id; ui.a = ui.sel.id; } ui.tab = id; ui.sel = null; redrawForm(ed); ed.bodyPaint?.(); } }, name, h('small', {}, m[id].length)))),
    { solids: solidsTab, params: paramsTab, rules: rulesTab, joints: jointsTab }[ui.tab](ed, ui, m),
    h('h3', { 'data-seg': 'behaves', 'data-seg-own': '1' }, 'On the schematic'),
    row('Angles come in', choose('unit', [['auto', 'as the signal says'], ['rad', 'radians'], ['deg', 'degrees']], ed.doc.settings.unit || 'auto', (v) => { ed.doc.settings.unit = v; ed.changed(); }, 'Slides are in metres, or in millimetres when the signal says mm')),
    row('Place x, z (m)', ...['x', 'z'].map((k) => h('input', { type: 'number', step: 0.05, value: ed.doc.settings[k] || 0, 'aria-label': `place ${k}, metres`, onchange: (e) => { ed.doc.settings[k] = Number(e.target.value) || 0; ed.changed(); } }))),
    row('Turned (°)', h('input', { type: 'number', step: 15, value: ed.doc.settings.yaw || 0, 'aria-label': 'turned', onchange: (e) => { ed.doc.settings.yaw = Number(e.target.value) || 0; ed.changed(); } }))];
}
const note = (text) => h('p', { class: 'ps-soft' }, text);
const adders = (label, list) => h('div', { class: 'bb-add', role: 'group', 'aria-label': label }, list.map(([text, title, work]) => h('button', { type: 'button', title, onclick: work }, `＋ ${text}`)));
const wrongOf = (ui, of) => ui.solved.findings.filter((f) => f.of === of).map((f) => h('p', { class: 'be-finding error' }, f.text));
const pick = (ed, active, dot, name, detail, onclick) => h('button', { type: 'button', class: `bb-item ${active ? 'sel' : ''}`, 'aria-pressed': String(active), onclick }, dot ? h('i', { style: `background:${dot}` }) : null, h('b', {}, name), h('small', {}, detail));

function solidsTab(ed, ui, m) {
  const told = [ui.unit, ui.up].filter(Boolean).join(' ');            // what the file does not say: "cm", "y" (y is up in it), "cm y"
  const add = async (shape) => {
    let more = {};
    if (shape === 'file') {
      const file = await pickPath({ title: `A model file as one shape: ${KINDS}`, ext: FILES, start: projectFolder() || '' });
      if (!file) return;
      const got = await arrived(file, '', told);
      if (got.error) return toast(got.error, true);
      const [x, y, z] = got.box.map((v) => Math.max(v, 0.1)), id = fresh(m, 'model');
      more = { id, file, ...(told ? { unit: told } : {}), color: got.shown || '#8a93a0', made: [...got.box, ...got.place], size: [Number(short(x)), `${id}.x*${Number((y / x).toPrecision(6))}`, `${id}.x*${Number((z / x).toPrecision(6))}`] };      // one size: the others keep its form
    }
    const box = extent(ui.solved), id = more.id || fresh(m, { box: 'box', ball: 'ball' }[shape] || shape), size = more.size || (ROUND.has(shape) ? [30, 30, ''] : shape === 'ball' ? [30, '', ''] : [30, 30, 30]);
    const tall = more.size ? (await arrived(more.file, '', told)).box[1] : 30, wide = plain(size[0]) ? size[0] : 30;
    if (change(ed, (q) => q.solids.push({ id, shape, size, at: [Math.round(m.solids.length ? box.high[0] + wide / 2 + 10 : 0), tall / 2, 0], turn: [0, 0, 0], color: '#8a93a0', ...(shape === 'tube' ? { wall: 3 } : shape === 'cone' ? { top: 0 } : shape === 'prism' ? { sides: 6 } : {}), ...more }))) { select(ed, 'solid', id); ed.bodyFit?.(); }
  };
  /** Every part of an assembly as a shape of its own, where it was in the file. */
  const assembly = async () => {
    const file = await pickPath({ title: `An assembly, part by part: ${KINDS}`, ext: FILES, start: projectFolder() || '' });
    if (!file) return;
    toast(`Reading ${file.split(/[\\/]/).pop()}…`);
    const got = await arrived(file, '', `${told}*`);
    if (got.error) return toast(got.error, true);
    if (m.solids.length + got.parts.size > 400) return toast(`That makes ${m.solids.length + got.parts.size} shapes; 400 are the most in one body`, true);
    const alone = m.solids.length === 1 && m.solids[0].id === 'body' && !m.joints.length;         // the box of an empty start makes room
    if (change(ed, (q) => {
      if (alone) { q.solids = []; q.rules = []; }
      (q.known ??= {})[file] = [...got.parts.keys()];
      for (const [piece, part] of got.parts) q.solids.push({ id: fresh(q, piece), shape: 'file', file, piece, ...(told ? { unit: told } : {}), size: part.box.map((v) => Math.max(v, 0.01)), made: [...part.box, ...part.place], at: part.at, turn: [0, 0, 0], color: part.shown || '#8a93a0' });
    })) { select(ed, null); ed.bodyFit?.(); toast(`${got.parts.size} part${got.parts.size === 1 ? '' : 's'} read. Motion: add a joint, then tick the parts that ride on it`); }
  };
  const s = ui.sel?.type === 'solid' ? find(ed) : null, now = s && ui.solved.solids.find((q) => q.id === s.id);
  const put = (key, k) => (v) => change(ed, (q) => { const t = q.solids.find((x) => x.id === s.id); if (k === undefined) t[key] = v; else { t[key] = [...(t[key] || [0, 0, 0])]; t[key][k] = v; } }, { held: s.id });
  const parts = [adders('Add a shape', Object.entries(SHAPES).map(([shape, name]) => [name, shape === 'file' ? 'A file from a CAD program as one shape' : `Add a ${name.toLowerCase()}`, () => add(shape)])),
    h('div', { class: 'bb-add' }, h('button', { type: 'button', title: `Every part of the file becomes a shape of its own, in its place: ${KINDS}`, onclick: assembly }, '＋ Assembly, part by part…'),
      h('label', { class: 'bb-held' }, 'files in ', choose('unit-file', [['', 'their usual unit'], ['mm', 'mm'], ['cm', 'cm'], ['m', 'm'], ['in', 'inches']], ui.unit, (v) => { ui.unit = v; redrawForm(ed); }, 'STL and OBJ do not say their unit: mm is usual. GLB is in metres; STEP says its own')),
      h('label', { class: 'bb-held' }, 'with ', choose('up-file', [['', 'z up'], ['y', 'y up']], ui.up, (v) => { ui.up = v; redrawForm(ed); }, 'Which way is up in the file. Most CAD programs have z up; some, and most 3-D drawing programs, have y up. A model that lies on its side: undo, choose the other, read it again. GLB is always right'))),
    h('div', { class: 'bb-list' }, m.solids.map((q) => pick(ed, ui.sel?.type === 'solid' && ui.sel.id === q.id, q.color, q.id, `${SHAPES[q.shape] || q.shape}${q.rides ? ` · moves with ${q.rides}` : ''}`, () => select(ed, 'solid', q.id))))];
  if (!s) return [...parts, note('Click a shape here or in the picture to change it.')];
  const round = ROUND.has(s.shape), sizes = s.shape === 'ball' ? [['Diameter', 0]] : round ? [['Diameter', 0], ['Height', 1]] : [['Length x', 0], ['Height y', 1], ['Width z', 2]];
  const holding = m.rules.filter((r) => r.a === s.id || r.b === s.id).length, tied = AXES.filter((_, k) => !now.free[k]);
  return [...parts, h('div', { class: 'bb-card' }, ...wrongOf(ui, `solid:${s.id}`), nameField(ed, 'solid', s.id),
    s.shape === 'file' ? h('p', { class: 'ps-soft', title: s.file }, `${s.file.split(/[\\/]/).pop()}${s.piece ? `, part ${s.piece}` : ''}${modelFile(s.file, s.piece, s.unit)?.error ? `: ${modelFile(s.file, s.piece, s.unit).error}` : ''}`)
      : row('Shape', choose('shape', Object.entries(SHAPES).filter(([k]) => k !== 'file'), s.shape, (v) => change(ed, (q) => { const t = q.solids.find((x) => x.id === s.id); t.shape = v; if (ROUND.has(v) || v === 'ball') t.size[2] = ''; else if (t.size[2] === '' || t.size[2] === undefined) t.size[2] = t.size[0]; if (v !== 'ball' && (t.size[1] === '' || t.size[1] === undefined)) t.size[1] = t.size[0]; if (v === 'tube') t.wall ??= 3; if (v === 'cone') t.top ??= 0; if (v === 'prism') t.sides ??= 6; }), 'Shape')),
    ...sizes.map(([label, k]) => row(`${label}`, measure(ed, `size${k}`, s.size[k], put('size', k), { title: `${label}, mm` }))),
    s.shape === 'tube' ? row('Wall', measure(ed, 'wall', s.wall, put('wall'), { title: 'Wall thickness, mm' })) : null,
    s.shape === 'cone' ? row('Top diameter', measure(ed, 'top', s.top, put('top'), { title: 'Diameter at the top, mm; 0: a point' })) : null,
    s.shape === 'prism' ? row('Sides', measure(ed, 'sides', s.sides, put('sides'), { title: '3 to 24', unit: '' })) : null,
    row('Place', ...AXES.map((axis, k) => measure(ed, `at${k}`, s.at[k], put('at', k), { title: `Its middle along ${axis}, mm` }))),
    h('small', { class: `bb-held ${tied.length ? 'on' : ''}` }, s.fixed ? 'Fixed where it is.' : tied.length === 3 ? `Held in every direction${holding ? ` by ${holding} constraint${holding > 1 ? 's' : ''}` : ''}.` : tied.length ? `Held along ${tied.join(' and ')}; free along ${AXES.filter((a) => !tied.includes(a)).join(' and ')}.` : 'Free: nothing holds it yet.'),
    row('Turned (°)', ...AXES.map((axis, k) => measure(ed, `turn${k}`, s.turn?.[k] || 0, put('turn', k), { title: `Turned about ${axis}, degrees`, unit: '°' }))),
    row('Moves with', choose('rides', [['', 'nothing: it stands still'], ...m.joints.map((j) => [j.id, j.id])], s.rides || '', put('rides'), 'The joint that carries it')),
    row('Colour', h('input', { type: 'color', value: s.color || '#8a93a0', 'data-k': 'color', 'aria-label': 'Colour', oninput: (e) => change(ed, (q) => { q.solids.find((x) => x.id === s.id).color = e.target.value; }, { key: 'color', quiet: true }), onchange: () => redrawForm(ed) }),
      choose('finish', [['', 'plastic'], ['metal', 'metal'], ['gloss', 'glossy'], ['rubber', 'rubber'], ['glass', 'clear']], s.finish || '', put('finish'), 'Surface')),
    h('label', { class: 'pf-tick' }, h('input', { type: 'checkbox', checked: Boolean(s.fixed), 'data-k': 'fixed', onchange: (e) => put('fixed')(e.target.checked) }), 'Fixed: constraints move the others, not this one'),
    isCad(s) || ['box', 'cylinder', 'tube'].includes(s.shape) ? h('button', { type: 'button', class: 'primary', title: s.shape === 'file' ? 'Open its design in SolidCraft; what you save there comes back into this body' : 'It becomes a SolidCraft design: holes, roundings, sketches... What you save there comes back into this body', onclick: () => toSolidCraft(ed, s.id) }, '✎ Edit in SolidCraft') : s.shape === 'file' ? note('A mesh: only its size can change here. To edit its shape, bring the STEP file.') : null,
    h('div', { class: 'be-row' }, h('button', { type: 'button', title: 'Ctrl+D', onclick: () => duplicate(ed, s.id) }, 'Duplicate'), h('button', { type: 'button', class: 'danger', title: 'Delete', onclick: () => removeSolid(ed, s.id) }, 'Remove')))];
}
function duplicate(ed, id) {
  const name = fresh(modelOf(ed), id.replace(/_\d+$/, ''));
  if (change(ed, (m) => { const s = structuredClone(m.solids.find((x) => x.id === id)), now = viewOf(ed).solved.solids.find((x) => x.id === id); s.id = name; s.fixed = false; s.at = [now.at[0] + now.high[0] - now.low[0] + 5, now.at[1], now.at[2]]; s.size = s.size.map((v) => (typeof v === 'string' ? v.replace(new RegExp(`(?<![\\w.])${id}(?=\\.)`, 'g'), name) : v)); m.solids.push(s); })) select(ed, 'solid', name);
}
const arrived = (file, piece = '', unit = '') => new Promise((resolve) => { const look = () => { const got = modelFile(file, piece, unit); if (got) resolve(got); else setTimeout(look, 60); }; look(); });

function paramsTab(ed, ui, m) {
  const set = (nr, key) => (v) => change(ed, (q) => { q.params[nr][key] = v; });
  return [note('A named measure. Use its name in any size, place, distance or limit, also inside a formula: length/2 + 5.'),
    adders('Add a parameter', [['Parameter', 'A named measure', () => change(ed, (q) => q.params.push({ name: fresh(q, 'size'), value: 50, unit: 'mm', min: '', max: '' }))]]),
    m.params.map((p, nr) => {
      const slides = plain(p.value) && plain(p.min) && plain(p.max) && Number(p.max) > Number(p.min), out = uses(m, 'param', p.name);
      return h('div', { class: 'bb-card' }, ...wrongOf(ui, `param:${p.name}`),
        h('div', { class: 'bb-param' }, h('input', { value: p.name, 'data-k': `p-${nr}-name`, spellcheck: false, 'aria-label': 'Name', title: 'Its name', onchange: (e) => change(ed, (q) => rename(q, 'param', q.params[nr].name, e.target.value.trim())) }), h('span', {}, '='),
          measure(ed, `p-${nr}-value`, p.value, set(nr, 'value'), { title: `${p.name}`, unit: p.unit || '' }), choose(`p-${nr}-unit`, [['mm', 'mm'], ['°', '°'], ['', '–']], p.unit ?? 'mm', set(nr, 'unit'), 'Unit'),
          h('button', { type: 'button', title: 'Remove', 'aria-label': `Remove ${p.name}`, onclick: () => remove(ed, 'param', p.name, (q) => { q.params = q.params.filter((x) => x.name !== p.name); }) }, '×')),
        slides ? h('input', { type: 'range', min: p.min, max: p.max, step: (p.max - p.min) / 200 >= 1 ? 1 : (p.max - p.min) / 200, value: p.value, 'aria-label': `${p.name}, by hand`, 'data-k': `p-${nr}-range`,
          oninput: (e) => { change(ed, (q) => { q.params[nr].value = Number(e.target.value); }, { key: `param ${p.name}`, quiet: true }); e.target.parentElement.querySelector('.bb-measure input').value = e.target.value; }, onchange: () => redrawForm(ed) }) : null,
        h('div', { class: 'bb-limits' }, h('span', {}, 'from'), measure(ed, `p-${nr}-min`, p.min, set(nr, 'min'), { title: 'Its least', placeholder: 'any' }), h('span', {}, 'to'), measure(ed, `p-${nr}-max`, p.max, set(nr, 'max'), { title: 'Its most', placeholder: 'any' })),
        h('small', { class: 'bb-held' }, out.length ? `Used by ${out.join(', ')}` : 'Not used yet: write its name in a size'));
    })];
}

function rulesTab(ed, ui, m) {
  const ids = m.solids.map((s) => [s.id, s.id]), ground = [['', 'the origin']], from = (v, other) => (v && m.solids.some((s) => s.id === v) ? v : m.solids.find((s) => s.id !== other)?.id || '');
  ui.a = from(ui.a || (ui.sel?.type === 'solid' ? ui.sel.id : ''), ''); if (ui.b !== '-') ui.b = from(ui.b === ui.a ? '' : ui.b, ui.a) || '-';         // the other shape first, the origin when there is none
  const set = (i, key) => (v) => change(ed, (q) => { q.rules[i][key] = v; });
  const quick = h('div', { class: 'bb-card' }, h('b', {}, 'Hold a shape'), h('div', { class: 'bb-say' }, choose('r-a', ids, ui.a, (v) => { ui.a = v; redrawForm(ed); }, 'The shape that is held'), choose('r-how', Object.entries(HOLDS).map(([k, [words]]) => [k, words]), ui.hold, (v) => { ui.hold = v; }, 'How'),
    choose('r-b', [...ids.filter(([v]) => v !== ui.a), ['-', 'the origin']], ui.b || '-', (v) => { ui.b = v; }, 'What it is held to')),
    h('button', { type: 'button', class: 'primary', onclick: () => {
      const b = ui.b === '-' || !m.solids.some((s) => s.id === ui.b) ? '' : ui.b, made = HOLDS[ui.hold][1](ui.a, b);
      if (change(ed, (q) => { q.rules.push(...made); }, { held: b })) { const against = ui.solved.rules.slice(-made.length).some((r) => r.state === 'against'); if (against) toast('That cannot be together with the constraints there are; it is marked below', true); }
    } }, 'Add'));
  return [note('What must stay true, however the measures change. A constraint speaks of the body at rest, before its joints move.'), quick,
    m.rules.map((r, i) => {
      const state = ui.solved.rules[i].state, chosen = ui.sel?.type === 'rule' && ui.sel.id === i, f = Object.entries(FACES[r.axis]);
      return h('div', { class: `bb-card bb-rule ${state} ${chosen ? 'sel' : ''}` }, h('button', { type: 'button', class: 'bb-item', 'aria-expanded': String(chosen), onclick: () => (chosen ? select(ed, null) : select(ed, 'rule', i)) }, h('i', { style: `background:${AXIS_COLOR[r.axis]}`, title: `along ${r.axis}` }), h('span', {}, said(r)),
        h('small', { title: { ok: 'It holds', follows: 'The others say this already', against: 'It cannot be' }[state] }, { ok: '✓', follows: '≡', against: '✕' }[state])),
        ...wrongOf(ui, `rule:${i}`), state === 'follows' ? h('small', { class: 'bb-held' }, 'The others say this already: it can go.') : null,
        chosen ? [row('Along', choose(`r${i}-axis`, AXES.map((a) => [a, { x: 'x: left to right', y: 'y: up', z: 'z: back to front' }[a]]), r.axis, set(i, 'axis'), 'Direction')),
          row('The', choose(`r${i}-af`, f, r.af || 'mid', set(i, 'af'), 'Which side'), choose(`r${i}-a`, ids, r.a, set(i, 'a'), 'of which shape')),
          row('is at the', choose(`r${i}-bf`, r.b ? f : [['mid', 'origin']], r.b ? r.bf || 'mid' : 'mid', set(i, 'bf'), 'Which side'), choose(`r${i}-b`, [...ids.filter(([v]) => v !== r.a), ...ground], r.b, set(i, 'b'), 'of which shape')),
          row('and further by', measure(ed, `r${i}-gap`, r.gap ?? 0, set(i, 'gap'), { title: `Distance along ${r.axis}, mm; below 0: the other way` })),
          h('div', { class: 'be-row' }, h('button', { type: 'button', class: 'danger', onclick: () => remove(ed, 'rule', 'The constraint', (q) => { q.rules.splice(i, 1); }) }, 'Remove'))] : null);
    })];
}

function jointsTab(ed, ui, m) {
  const add = (type) => {
    const id = fresh(m, type === 'turn' ? 'hinge' : 'slide'), on = m.solids.some((s) => s.id === ui.recent) ? ui.recent : m.solids.find((s) => !s.fixed && !s.rides)?.id || m.solids.at(-1).id;
    if (change(ed, (q) => { q.joints.push({ id, type, axis: type === 'turn' ? 'z' : 'x', of: type === 'turn' ? on : '', at: [0, 0, 0], rides: '', min: type === 'turn' ? -90 : 0, max: type === 'turn' ? 90 : 50, reverse: false, drive: 'pin' }); const s = q.solids.find((x) => x.id === on); if (!s.rides) s.rides = id; })) select(ed, 'joint', id);
  };
  const j = ui.sel?.type === 'joint' ? find(ed) : null, put = (key, k) => (v) => change(ed, (q) => { const t = q.joints.find((x) => x.id === j.id); if (k === undefined) t[key] = v; else { t[key] = [...t[key]]; t[key][k] = v; } });
  const parts = [note('A joint moves the shapes that ride on it. Each one driven by a signal becomes a pin on the schematic.'),
    adders('Add a joint', [['Hinge', 'It turns about an axis', () => add('turn')], ['Slide', 'It moves along an axis', () => add('slide')]]),
    h('div', { class: 'bb-list' }, m.joints.map((q) => pick(ed, j?.id === q.id, AXIS_COLOR[q.axis], q.id, `${q.type === 'turn' ? 'turns about' : 'slides along'} ${q.axis}${q.drive === 'pin' ? ' · pin' : ` · = ${q.drive}`}`, () => select(ed, 'joint', q.id))))];
  if (!j) return parts;
  const unit = j.type === 'turn' ? '°' : 'mm', byPin = !j.drive || j.drive === 'pin', riders = m.solids.filter((s) => s.rides === j.id), others = m.joints.filter((q) => q.id !== j.id);
  return [...parts, h('div', { class: 'bb-card' }, ...wrongOf(ui, `joint:${j.id}`), nameField(ed, 'joint', j.id),
    row('It', choose('j-type', [['turn', 'turns about'], ['slide', 'slides along']], j.type, put('type'), 'Kind of motion')), row('Axis', choose('j-axis', AXES.map((a) => [a, { x: 'x (length)', y: 'y (up)', z: 'z (width)' }[a]]), j.axis, put('axis'), 'Axis')),
    j.type === 'turn' ? [row('Axis through', choose('j-of', [...m.solids.map((s) => [s.id, `the middle of ${s.id}`]), ['', 'the origin']], j.of || '', put('of'), 'Where the axis is')), row('and further by', ...AXES.map((a, k) => measure(ed, `j-at${k}`, j.at[k], put('at', k), { title: `along ${a}, mm` })))] : null,
    row(`From, to (${unit})`, measure(ed, 'j-min', j.min, put('min'), { title: `Its least, ${unit}`, placeholder: 'no limit', unit }), measure(ed, 'j-max', j.max, put('max'), { title: `Its most, ${unit}`, placeholder: 'no limit', unit })),
    row('Moved by', choose('j-drive', [['pin', 'a signal: a pin'], ['formula', 'a formula']], byPin ? 'pin' : 'formula', (v) => put('drive')(v === 'pin' ? 'pin' : others[0] ? `-${others[0].id}` : 0), 'What moves it')),
    byPin ? null : [row('Formula', measure(ed, 'j-formula', j.drive, put('drive'), { title: `${unit}, over other joints and parameters`, unit, extra: Object.fromEntries(m.joints.map((q) => [q.id, ui.values[q.id] || 0])) })), note(`A gear with half the speed: ${others[0]?.id || 'motor'}/2. The other jaw: -${others[0]?.id || 'jaw'}. Turned the other way than the wheel it rolls on, and so on.`)],
    row('Carried by', choose('j-rides', [['', 'nothing: it stands still'], ...others.map((q) => [q.id, q.id])], j.rides || '', put('rides'), 'The joint that moves this one')),
    h('label', { class: 'pf-tick' }, h('input', { type: 'checkbox', checked: Boolean(j.reverse), 'data-k': 'j-reverse', onchange: (e) => put('reverse')(e.target.checked) }), 'The other way round'),
    h('div', { class: 'bb-riders' }, h('b', {}, 'What rides on it'), m.solids.map((s) => h('label', { class: 'pf-tick' }, h('input', { type: 'checkbox', checked: s.rides === j.id, 'data-k': `j-r-${s.id}`, onchange: (e) => change(ed, (q) => { q.solids.find((x) => x.id === s.id).rides = e.target.checked ? j.id : ''; }) }), s.id, s.rides && s.rides !== j.id ? h('small', {}, ` (now ${s.rides})`) : null)), riders.length ? null : note('Nothing yet: tick a shape.')),
    h('div', { class: 'be-row' }, h('button', { type: 'button', class: 'danger', onclick: () => {
      if (m.joints.some((q) => q.id !== j.id && typeof q.drive === 'string' && new RegExp(`(?<![\\w.])${j.id}(?![\\w.])`).test(q.drive))) return toast(`Another joint follows ${j.id}: change its formula first`, true);
      remove(ed, 'joint', j.id, (q) => { q.joints = q.joints.filter((x) => x.id !== j.id); for (const o of [...q.solids, ...q.joints]) if (o.rides === j.id) o.rides = j.rides || ''; });
    } }, 'Remove')))];
}

// -- the picture --------------------------------------------------------------------------------------------------------------------
export function picture(ed) {
  const ui = viewOf(ed), box = ed.put('picture');
  if (ed.bodyDoc === ed.doc && box.querySelector('.bb-canvas')) { tools(ed); ed.bodyPaint(); return; }
  ed.bodyDoc = ed.doc;
  const canvas = h('canvas', { class: 'pf-scene bb-canvas', tabIndex: 0, 'aria-label': 'The body. Click a shape to select it, drag its arrows to move or size it, drag elsewhere to look round' });
  const camera = { ...cameraFor([300, 260, 260]) };
  let view = null, handles = [], over = null, waiting = 0;
  box.replaceChildren(h('div', { class: 'bb-tools' }), h('div', { class: 'bb-stage' }, canvas, h('div', { class: 'bb-read', 'aria-live': 'polite' })), h('div', { class: 'bb-tries' }));

  ed.bodyFit = () => { const b = extent(ui.solved); Object.assign(camera, { dist: Math.max(0.06, 0.00165 * Math.hypot(...b.high.map((v, k) => v - b.low[k]))), target: b.high.map((v, k) => (v + b.low[k]) / 2000) }); ed.bodyPaint(); };
  ed.bodyPaint = () => { if (!waiting) waiting = requestAnimationFrame(() => { waiting = 0; if (canvas.isConnected) draw(); }); };
  const metres = (p) => p.map((v) => v / 1000);
  function draw() {
    const { solved, sel } = ui, at = frames(solved, ui.values), b = extent(solved), size = Math.max(0.3, ...[0, 2].map((k) => (3 * Math.max(Math.abs(b.high[k]), Math.abs(b.low[k]))) / 1000));
    const chosen = sel?.type === 'joint' ? new Set(modelOf(ed).solids.filter((s) => s.rides === sel.id).map((s) => s.id)) : sel?.type === 'rule' ? new Set([modelOf(ed).rules[sel.id]?.a, modelOf(ed).rules[sel.id]?.b]) : null;
    view = paint(canvas, camera, solidBodies(solved, at, I(), chosen ? (s) => (chosen.has(s.id) ? null : { alpha: 0.3 }) : null), { floor: { size, tile: size > 1.2 ? 0.1 : size > 0.5 ? 0.05 : 0.01, y: Math.min(0, b.low[1] / 1000) } });
    handles = [];
    if (!view) return;
    const g = view.ctx, line = (p, q, color, width = 1.5, dash = []) => { const a = view.project(metres(p)), c = view.project(metres(q)); if (a.z <= 0 || c.z <= 0) return; g.strokeStyle = color; g.lineWidth = width; g.setLineDash(dash); g.beginPath(); g.moveTo(a.x, a.y); g.lineTo(c.x, c.y); g.stroke(); g.setLineDash([]); };
    const label = (p, text, color) => { const a = view.project(metres(p)); if (a.z <= 0) return; g.font = '11px system-ui'; const w = g.measureText(text).width + 10; g.fillStyle = color; g.beginPath(); g.roundRect(a.x + 8, a.y - 9, w, 17, 4); g.fill(); g.fillStyle = '#fff'; g.fillText(text, a.x + 13, a.y + 4); };
    const reach = camera.dist * 150;                             // the length of an arrow, always the same on the screen, mm
    const s = sel?.type === 'solid' ? solved.solids.find((q) => q.id === sel.id) : null;
    if (s) {
      const frame = at[s.rides] || at[''], put = placed(s, frame), half = s.dims.map((v) => v / 2), world = (p) => put.rot.map((r, i) => r[0] * p[0] + r[1] * p[1] + r[2] * p[2] + put.at[i]);
      for (let k = 0; k < 3; k++) for (const u of [-1, 1]) for (const v of [-1, 1]) { const p = [0, 0, 0], q = [0, 0, 0]; p[k] = -half[k]; q[k] = half[k]; p[(k + 1) % 3] = q[(k + 1) % 3] = u * half[(k + 1) % 3]; p[(k + 2) % 3] = q[(k + 2) % 3] = v * half[(k + 2) % 3]; line(world(p), world(q), '#f0b429', 1.3); }
      if (ui.tool === 'move') AXES.forEach((axis, k) => {
        const e = [0, 0, 0]; e[k] = 1; const d = direction(frame, e), from = put.at, to = from.map((c, i) => c + d[i] * (reach + Math.max(...s.high))), free = s.free[k];
        arrow(line, from, to, free ? AXIS_COLOR[axis] : '#7a828d', axis, k, 'move');
      }); else if (ui.tool === 'size') AXES.forEach((axis, k) => {
        if (k === 2 && (ROUND.has(s.shape)) || k > 0 && s.shape === 'ball') return;
        const e = [0, 0, 0]; e[k] = half[k]; const from = world(e); e[k] = half[k] + reach * 0.45; arrow(line, from, world(e), AXIS_COLOR[axis], axis, k, 'size');
      });
    }
    const j = sel?.type === 'joint' ? solved.joints.find((q) => q.id === sel.id) : null;
    if (j) {
      const frame = at[j.rides] || at[''], d = [0, 0, 0]; d[AXES.indexOf(j.axis)] = 1;
      const centre = j.type === 'turn' ? j.at : solved.solids.find((q) => q.rides === j.id)?.at || j.at, p = moved(frame, centre), w = direction(frame, d), out = (t) => p.map((c, i) => c + w[i] * t);
      line(out(-reach * 1.4), out(reach * 1.4), '#c77dff', 2.5, j.type === 'turn' ? [10, 4, 2, 4] : []);
      if (j.type === 'turn') { const a = view.project(metres(p)); g.fillStyle = '#c77dff'; g.beginPath(); g.arc(a.x, a.y, 4.5, 0, 7); g.fill(); }
      label(out(reach * 1.4), j.type === 'turn' ? `${j.id}: turns about ${j.axis}` : `${j.id}: slides along ${j.axis}`, '#7b3fb5');
    }
    const r = sel?.type === 'rule' ? modelOf(ed).rules[sel.id] : null;
    if (r) {
      const k = AXES.indexOf(r.axis), face = (id, f) => { const q = solved.solids.find((x) => x.id === id); if (!q) return [0, 0, 0]; const p = [...q.at]; p[k] += f === 'low' ? q.low[k] : f === 'high' ? q.high[k] : 0; return p; }, p = face(r.a, r.af), q = face(r.b, r.bf), bend = [...p]; bend[k] = q[k];
      line(p, bend, AXIS_COLOR[r.axis], 3); line(bend, q, AXIS_COLOR[r.axis], 1.5, [5, 4]);
      for (const c of [p, q]) { const a = view.project(metres(c)); g.fillStyle = AXIS_COLOR[r.axis]; g.beginPath(); g.arc(a.x, a.y, 4.5, 0, 7); g.fill(); }
      label(p, `${short(solved.rules[sel.id]?.gap ?? 0)} mm`, AXIS_COLOR[r.axis]);
    }
    if (ui.tool === 'snap') for (const [q, color] of [[ui.pick, '#f0b429'], [ui.over, '#35c4d6']]) {      // the faces: the one clicked first, and the one under the pointer
      const o = q && solved.solids.find((x) => x.id === q.id);
      if (!o || q === ui.over && same(ui.pick, ui.over)) continue;
      const put = placed(o, at[o.rides] || at['']), i = (q.k + 1) % 3, j = (q.k + 2) % 3;
      const points = [[-1, -1], [1, -1], [1, 1], [-1, 1]].map(([u, v]) => { const p = [0, 0, 0]; p[q.k] = (q.side * o.dims[q.k]) / 2; p[i] = (u * o.dims[i]) / 2; p[j] = (v * o.dims[j]) / 2; return view.project(metres(put.rot.map((r, c) => r[0] * p[0] + r[1] * p[1] + r[2] * p[2] + put.at[c]))); });
      if (points.some((p) => p.z <= 0)) continue;
      g.beginPath(); points.forEach((p, c) => (c ? g.lineTo(p.x, p.y) : g.moveTo(p.x, p.y))); g.closePath();
      g.fillStyle = `${color}73`; g.fill(); g.strokeStyle = color; g.lineWidth = 2.5; g.stroke();
    }
    const n = AXES.map((_, k) => short(b.high[k] - b.low[k]));
    box.querySelector('.bb-read').textContent = over ? over : ui.tool === 'snap' ? (ui.pick ? `Now the face ${ui.pick.id} goes to. The same one again: its opposite side. Esc: none` : 'Click a face of the shape that is to move') : s ? `${s.id}: ${s.dims.map(short).join(' × ')} mm, at ${s.at.map(short).join(', ')}` : `${n.join(' × ')} mm over all, ${solved.solids.length} shape${solved.solids.length === 1 ? '' : 's'}`;
    function arrow(stroke, from, to, color, axis, k, kind) {
      const a = view.project(metres(from)), c = view.project(metres(to));
      if (a.z <= 0 || c.z <= 0) return;
      stroke(from, to, color, 3);
      g.fillStyle = color; g.beginPath();
      if (kind === 'move') { const t = Math.atan2(c.y - a.y, c.x - a.x); g.moveTo(c.x + Math.cos(t) * 11, c.y + Math.sin(t) * 11); g.lineTo(c.x + Math.cos(t + 2.4) * 7, c.y + Math.sin(t + 2.4) * 7); g.lineTo(c.x + Math.cos(t - 2.4) * 7, c.y + Math.sin(t - 2.4) * 7); } else g.rect(c.x - 5, c.y - 5, 10, 10);
      g.fill();
      g.font = 'bold 11px system-ui'; g.fillText(axis, c.x + 13, c.y + 4);
      handles.push({ a, c, k, kind, mm: Math.hypot(...to.map((v, i) => v - from[i])) });
    }
  }
  const spot = (e) => { const r = canvas.getBoundingClientRect(); return [e.clientX - r.left, e.clientY - r.top]; };
  const handleAt = ([x, y]) => handles.map((q) => { const dx = q.c.x - q.a.x, dy = q.c.y - q.a.y, t = Math.max(0.25, Math.min(1.12, ((x - q.a.x) * dx + (y - q.a.y) * dy) / (dx * dx + dy * dy || 1))); return [Math.hypot(q.a.x + dx * t - x, q.a.y + dy * t - y), q]; }).filter(([d]) => d < 9).sort((p, q) => p[0] - q[0])[0]?.[1];
  /** What is under the pointer: the shape whose box the line of sight meets first, and which face of it: {id, k, side}. */
  function hitAt([x, y]) {
    if (!view) return null;
    const { from, along } = view.ray(x, y), at = frames(ui.solved, ui.values), eye = from.map((v) => v * 1000);
    let best = null;
    for (const s of ui.solved.solids) { const f = faceHit(s, placed(s, at[s.rides] || at['']), eye, along); if (f && (!best || f.near < best.near)) best = { id: s.id, ...f }; }
    return best;
  }
  const solidAt = (p) => hitAt(p)?.id || null;
  const same = (p, q) => Boolean(p && q && p.id === q.id && p.k === q.k && p.side === q.side);
  /** A click with the Snap tool: the first face is of the shape that moves, the second is where it goes. */
  function snapAt(p) {
    const q = hitAt(p);
    if (!q || q.k < 0) { ui.pick = null; return ed.bodyPaint(); }
    if (ui.pick?.id === q.id && ui.pick.k === q.k) { ui.pick = { ...q, side: -ui.pick.side }; return ed.bodyPaint(); }     // again: the one opposite, which is hidden
    if (!ui.pick || ui.pick.id === q.id || !ui.solved.solids.some((s) => s.id === ui.pick.id)) { ui.pick = q; return ed.bodyPaint(); }
    let rules;
    try { rules = snap(modelOf(ed), ui.solved, ui.pick, q, ui.centre); } catch (error) { return toast(error.message, true); }
    const at = modelOf(ed).rules.length, a = ui.pick.id;
    ui.pick = ui.over = null;
    if (change(ed, (m) => { m.rules.push(...rules); }, { held: q.id })) { select(ed, 'rule', at); toast(`${a} is held to ${q.id}. A distance between them: "and further by"`); }
  }
  // before orbit(): what begins on an arrow is a drag of the shape, not of the camera
  canvas.addEventListener('mousedown', (e) => {
    canvas.focus({ preventScroll: true });
    const start = spot(e), handle = e.button === 0 && !e.shiftKey && handleAt(start);
    if (!handle) { const up = (u) => { window.removeEventListener('mouseup', up); const end = spot(u); if (e.button === 0 && Math.hypot(end[0] - start[0], end[1] - start[1]) < 4) { if (ui.tool === 'snap') return snapAt(end); const id = solidAt(end); select(ed, id ? 'solid' : null, id); } }; window.addEventListener('mouseup', up); return; }
    e.preventDefault(); e.stopImmediatePropagation();
    const id = ui.sel.id, { k, kind } = handle, now = ui.solved.solids.find((q) => q.id === id), raw = find(ed), dx = handle.c.x - handle.a.x, dy = handle.c.y - handle.a.y, scale = handle.mm / (dx * dx + dy * dy || 1), begin = { at: now.at[k], size: now.dims[k] };
    const named = kind === 'size' && !plain(raw.size[k]) && modelOf(ed).params.find((p) => p.name === String(raw.size[k]).trim() && plain(p.value)), key = `drag ${id} ${k} ${performance.now()}`;
    if (kind === 'move' && !now.free[k]) return toast(raw.fixed ? `${id} is fixed: take the tick away to move it` : plain(raw.at[k]) ? `${id} is held along ${AXES[k]} by constraints: change their distance` : `${id}: its place along ${AXES[k]} is the formula ${raw.at[k]}`, true);
    if (kind === 'size' && !named && !plain(raw.size[k])) return toast(`${id}: this size is the formula ${raw.size[k]}. Change what is in it`, true);
    const move = (m) => {
      const [x, y] = spot(m), t = ((x - start[0]) * dx + (y - start[1]) * dy) * scale, grid = m.altKey ? 0.1 : ui.snap, to = (v) => Number((Math.round(v / grid) * grid).toFixed(3));
      change(ed, (q) => {
        const s = q.solids.find((o) => o.id === id);
        if (kind === 'move') s.at[k] = to(begin.at + t);
        else if (named) { const p = q.params.find((o) => o.name === named.name); p.value = Math.max(plain(p.min) ? Number(p.min) : grid, Math.min(plain(p.max) ? Number(p.max) : Infinity, to(begin.size + t))); }
        else { s.size[k] = Math.max(grid, to(begin.size + t)); }
      }, { key, held: id, quiet: true });
      const s = ui.solved.solids.find((q) => q.id === id);
      over = kind === 'move' ? `${id}: ${AXES[k]} = ${short(s.at[k])} mm` : `${id}: ${short(s.dims[k])} mm${named ? `, the parameter ${named.name}` : ''}`;
    };
    const up = () => { window.removeEventListener('mousemove', move); window.removeEventListener('mouseup', up); over = null; redrawForm(ed); ed.bodyPaint(); };
    window.addEventListener('mousemove', move); window.addEventListener('mouseup', up);
  });
  orbit(canvas, camera, () => ed.bodyPaint(), { min: 0.02, max: 12 });
  canvas.addEventListener('mousemove', (e) => {
    if (e.buttons || ui.tool !== 'snap') return;
    const q = hitAt(spot(e)), now = q && q.k >= 0 ? q : null;
    canvas.style.cursor = now ? 'crosshair' : 'grab';
    if (!same(now, ui.over) && (now || ui.over)) { ui.over = now; ed.bodyPaint(); }
  });
  canvas.addEventListener('mouseleave', () => { if (ui.over) { ui.over = null; ed.bodyPaint(); } });
  canvas.addEventListener('mousemove', (e) => { if (!e.buttons && ui.tool !== 'snap') canvas.style.cursor = handleAt(spot(e)) ? 'move' : solidAt(spot(e)) ? 'pointer' : 'grab'; });
  canvas.addEventListener('dblclick', () => { if (ui.tool !== 'snap') ed.bodyFit(); });
  canvas.addEventListener('keydown', (e) => {
    const s = ui.sel?.type === 'solid' ? find(ed) : null, far = e.shiftKey ? 10 : e.altKey ? 0.1 : ui.snap, ways = { ArrowLeft: [0, -far], ArrowRight: [0, far], ArrowUp: [2, -far], ArrowDown: [2, far], PageUp: [1, far], PageDown: [1, -far] }[e.key];
    if (e.ctrlKey || e.metaKey) { if (e.key === 'd' && s) { e.preventDefault(); duplicate(ed, s.id); } return; }
    if (ways && s) { e.preventDefault(); if (!ui.solved.solids.find((q) => q.id === s.id).free[ways[0]]) return toast(`${s.id} is held along ${AXES[ways[0]]}`, true); change(ed, (m) => { const q = m.solids.find((o) => o.id === s.id); q.at[ways[0]] = Number(q.at[ways[0]]) + ways[1]; }, { key: `nudge ${s.id}`, held: s.id }); }
    else if ((e.key === 'Delete' || e.key === 'Backspace') && ui.sel) { e.preventDefault(); if (s) removeSolid(ed, s.id); else if (ui.sel.type === 'rule') remove(ed, 'rule', 'The constraint', (m) => { m.rules.splice(ui.sel === null ? 0 : ui.sel.id, 1); }); }
    else if (e.key === 'Escape' && ui.pick) { e.stopPropagation(); ui.pick = null; ed.bodyPaint(); }
    else if (e.key === 'Escape' && ui.sel) { e.stopPropagation(); select(ed, null); }
    else if (e.key === 'f') ed.bodyFit(); else if (e.key === 'm') { ui.tool = 'move'; tools(ed); ed.bodyPaint(); } else if (e.key === 's') { ui.tool = 'size'; tools(ed); ed.bodyPaint(); } else if (e.key === 'n') { ui.tool = 'snap'; ui.pick = null; tools(ed); ed.bodyPaint(); }
  });
  if (!ed.bodyKeys) {                                           // undo anywhere in the editor, but not while one types
    ed.bodyKeys = true;
    box.closest('.pf').addEventListener('keydown', (e) => {
      if (!(e.ctrlKey || e.metaKey) || !['z', 'y', 'Z'].includes(e.key) || !ed.doc?.settings?.model || (e.target.matches?.('input:not([type=range],[type=checkbox],[type=color]), textarea') && e.target.value !== e.target.defaultValue)) return;
      e.preventDefault(); e.stopPropagation();
      if (e.key === 'z' && !e.shiftKey) step(ed, 'undo', 'redo'); else step(ed, 'redo', 'undo');
    });
  }
  new ResizeObserver(() => ed.bodyPaint()).observe(canvas);
  tools(ed);
  ed.bodyFit();
  bringBack(ed);
}
/** The bar over the picture, and a slider for each joint below it. */
function tools(ed) {
  const ui = viewOf(ed), box = ed.put('picture'), bar = box?.querySelector('.bb-tools');
  if (!bar) return;
  const tool = (id, text, title) => h('button', { type: 'button', class: ui.tool === id ? 'active' : '', 'aria-pressed': String(ui.tool === id), title, onclick: () => { ui.tool = id; ui.pick = ui.over = null; tools(ed); ed.bodyPaint(); } }, text);
  bar.replaceChildren(h('span', { class: 'bb-seg' }, tool('move', '✥ Move', 'Arrows move the selected shape (m)'), tool('size', '⤢ Size', 'Handles change its size; a size that is a parameter changes the parameter (s)'), tool('snap', '⊹ Snap', 'Click a face of one shape, then a face of another: the first goes there and is held there (n)')),
    ...(ui.tool === 'snap' ? [h('label', { title: 'Where two faces touch, their middles come together too, unless a constraint holds them elsewhere. Without it, only the distance between the faces changes' }, h('input', { type: 'checkbox', checked: ui.centre, onchange: (e) => { ui.centre = e.target.checked; } }), ' and centre it')] : []),
    h('label', {}, 'Steps of ', choose('snap', [['0.1', '0.1 mm'], ['1', '1 mm'], ['5', '5 mm'], ['10', '10 mm']], String(ui.snap), (v) => { ui.snap = Number(v); }, 'How finely a drag moves; Alt: 0.1 mm')),
    h('button', { type: 'button', title: 'Ctrl+Z', disabled: !ui.undo.length, onclick: () => step(ed, 'undo', 'redo') }, '↶ Undo'), h('button', { type: 'button', title: 'Ctrl+Y', disabled: !ui.redo.length, onclick: () => step(ed, 'redo', 'undo') }, '↷ Redo'), h('span', { class: 'spacer' }), h('button', { type: 'button', title: 'All of it (f, or double click)', onclick: () => ed.bodyFit() }, 'Fit'));
  const driven = ui.solved.joints.filter((j) => j.drive === 'pin'), tries = box.querySelector('.bb-tries'), key = JSON.stringify(driven.map((j) => [j.id, j.type, j.min, j.max]));
  if (tries.dataset.key === key) return;
  tries.dataset.key = key;
  for (const id of Object.keys(ui.values)) if (!driven.some((j) => j.id === id)) delete ui.values[id];
  tries.replaceChildren(...driven.map((j) => {
    const wide = j.type === 'turn' ? 180 : 100, low = j.min ?? Math.min(-wide, (j.max ?? 0) - wide), high = j.max ?? Math.max(wide, low + wide), start = Math.max(low, Math.min(high, ui.values[j.id] || 0)), out = h('b', {}, `${short(start)} ${j.type === 'turn' ? '°' : 'mm'}`);
    ui.values[j.id] = start;
    return h('label', { class: 'pf-try' }, h('span', { title: 'Stands for the signal on this pin' }, j.id), h('input', { type: 'range', min: low, max: high, step: (high - low) / 400, value: start, 'aria-label': `${j.id}, by hand`, oninput: (e) => { ui.values[j.id] = Number(e.target.value); out.textContent = `${short(e.target.value)} ${j.type === 'turn' ? '°' : 'mm'}`; ed.bodyPaint(); } }), out);
  }), ...(driven.length ? [h('button', { type: 'button', title: 'Every joint back to 0', onclick: () => { ui.values = {}; tries.dataset.key = ''; tools(ed); ed.bodyPaint(); } }, 'Rest')] : []));
}
let shownIn = null;
onMeshes(() => { if (shownIn?.doc?.settings?.model) { shownIn.bodyPaint?.(); } });

// -- what is wrong, and how it stands -------------------------------------------------------------------------------------------------------
/** Findings that only the drawing knows, for the checks on the right. */
export function check(ed) {
  shownIn = ed;
  const ui = viewOf(ed), model = modelOf(ed), loose = model.solids.filter((s) => s.rides === '' || !s.rides).length === model.solids.length && model.joints.length;
  return { errors: ui.solved.findings.filter((f) => f.level === 'error').map((f) => f.text),
    warnings: [...ui.solved.rules.map((r, i) => (r.state === 'follows' ? `"${said(model.rules[i])}": the other constraints say this already` : '')).filter(Boolean), ...model.solids.map((s) => (s.shape === 'file' && modelFile(s.file, s.piece, s.unit)?.error ? `${s.id}: ${modelFile(s.file, s.piece, s.unit).error}` : '')).filter(Boolean),
      ...(loose ? ['nothing rides on a joint yet, so nothing moves: choose "Moves with" on a shape'] : []), ...(model.joints.length ? [] : ['it has no joint: it stands still and has no pins'])] };
}
export function extra(ed) {
  const { solved } = viewOf(ed), b = extent(solved), free = solved.solids.filter((s) => s.free.some(Boolean));
  return [h('h3', { 'data-seg': 'looks', 'data-seg-own': '1' }, 'How it stands'), h('p', { class: 'ps-soft' }, `${b.high.map((v, k) => short(v - b.low[k])).join(' × ')} mm (length, height, width)`),
    free.length ? h('div', { class: 'bb-free' }, h('small', {}, 'Not held yet, so a drag moves it:'), free.map((s) => h('button', { type: 'button', class: 'bb-item', onclick: () => select(ed, 'solid', s.id) }, h('b', {}, s.id), h('small', {}, `along ${AXES.filter((_, k) => s.free[k]).join(', ')}`)))) : note('Every shape is held: only parameters change it.')];
}

// -- SolidCraft: a shape's design is edited there, and comes back ------------------------------------------------------------
const isCad = (s) => s.shape === 'file' && /\.(sc|solidcraft|step|stp)$/i.test(s.file || '');
let away = null;                                                   // the editor that waits while SolidCraft is in front
async function toSolidCraft(ed, id) {
  const s = modelOf(ed).solids.find((q) => q.id === id), now = viewOf(ed).solved.solids.find((q) => q.id === id), old = s.file;
  toast('Getting it ready for SolidCraft…');
  let design;
  try {
    design = await api('body/design', old ? { file: old, root: state.graph?.root } : { name: id, shape: { shape: s.shape, size: now.dims, wall: now.wall, color: now.color } });
    if (design.file !== old) {
      const parts = Boolean(s.piece), upOf = (o) => (/\by$/.test(o.unit || '') ? 'y' : ''), up = upOf(s), got = await arrived(design.file, '', `${up}${parts ? '*' : ''}`);
      if (got.error) throw new Error(got.error);
      change(ed, (q) => {
        if (parts && q.known?.[old]) { q.known[design.file] = q.known[old]; delete q.known[old]; }
        for (const o of q.solids) if (old ? o.file === old && upOf(o) === up : o.id === id) { o.shape = 'file'; o.file = design.file; if (up) o.unit = up; else delete o.unit; delete o.wall; const one = o.piece ? got.parts?.get(o.piece) : got; if (one?.box) o.made = [...one.box, ...one.place]; if (!old) o.size = now.dims.map((v) => v); }
      });
    }
  } catch (error) { return toast(error.message.replace(/^\w+Error: /, ''), true); }
  away = ed;
  localStorage.setItem('embeddynLabMechDesign', design.name);
  document.getElementById('part-studio').classList.add('hidden');
  document.getElementById('bb-return')?.remove();
  document.body.append(h('div', { id: 'bb-return', role: 'status' }, h('span', {}, 'Editing ', h('b', {}, design.name), ` for the 3-D body "${ed.doc.name}". Save with Ctrl+S.`), h('button', { class: 'primary', type: 'button', onclick: back }, '↩ Back to the body')));
  const { showWorkspace } = await import('./studio.js');
  away.from = document.querySelector('.workspace.active')?.id?.replace('ws-', '') || 'design';
  showWorkspace('mechanical');
}
async function back() {
  let shown = null;
  try { shown = document.getElementById('mech-frame').contentWindow?.solidcraft?.hosted?.(); } catch { /* it does not run in this tab */ }
  if (shown?.unsaved && !await askSure('The design has changes that are not saved (Ctrl+S in SolidCraft).\nGo back without them?')) return;
  const ed = away;
  away = null;
  document.getElementById('bb-return')?.remove();
  const { showWorkspace } = await import('./studio.js');
  showWorkspace(ed.from === 'mechanical' ? 'design' : ed.from);
  document.dispatchEvent(new CustomEvent('part-studio', { detail: 'scene' }));
  ed.bodyPaint?.();
  await bringBack(ed);
}
/** What changed in the files since their shapes were taken from them: sizes and places follow, joints and constraints stay. */
async function bringBack(ed) {
  const doc = ed.doc, files = [...new Set(modelOf(ed).solids.filter(isCad).map((s) => JSON.stringify([s.file, `${s.unit || ''}${s.piece ? '*' : ''}`])))].map((t) => JSON.parse(t));
  if (!files.length || ed.bodyReading) return;
  ed.bodyReading = true;
  try {
    for (const [file, unit] of files) {
      await readAgain(file, unit);
      const got = await arrived(file, '', unit);
      if (ed.doc !== doc) return;
      if (got.error) { toast(got.error, true); continue; }
      const { solved } = viewOf(ed), news = [];
      let count = 0;
      change(ed, (q) => {
        let guide = null;
        for (const s of q.solids) {
          if (s.file !== file || `${s.unit || ''}${s.piece ? '*' : ''}` !== unit) continue;
          const one = s.piece ? got.parts.get(s.piece) : got;
          if (!one) continue;
          const now = [...one.box, ...one.place], was = s.made, before = solved.solids.find((o) => o.id === s.id), k = was ? before.dims[0] / Math.max(1e-6, was[0]) : 1;
          s.made = now;
          if (was && now.some((v, i) => Math.abs(v - was[i]) > 0.002)) {
            count += 1;
            s.size = s.size.map((v, i) => (plain(v) ? Number((Number(v) * now[i] / Math.max(1e-6, was[i])).toFixed(4)) : i && String(v).startsWith(`${s.id}.x*`) ? `${s.id}.x*${Number((now[i] / now[0]).toPrecision(6))}` : v));
            if (!(s.turn || []).some((v) => Number(v) !== 0)) s.at = s.at.map((v, i) => (plain(v) ? Number((Number(v) + (now[3 + i] - was[3 + i]) * k).toFixed(4)) : v));
          }
          guide ??= { at: s.at.map((v, i) => (plain(v) ? Number(v) : before.at[i])), place: one.place, k };
        }
        if (!unit.endsWith('*') || !guide) return;
        const known = (q.known ??= {})[file] || [...got.parts.keys()];
        for (const [piece, part] of got.parts) if (!known.includes(piece)) {
          const id = fresh(q, piece);
          news.push(id);
          q.solids.push({ id, shape: 'file', file, piece, size: part.box.map((v) => Math.max(v * guide.k, 0.01)), made: [...part.box, ...part.place], at: part.place.map((v, i) => guide.at[i] + (v - guide.place[i]) * guide.k), turn: [0, 0, 0], color: part.shown || '#8a93a0' });
        }
        q.known[file] = [...new Set([...known, ...got.parts.keys()])];
      });
      if (count || news.length) toast(`From ${file.split(/[\\/]/).pop()}: ${[count ? `${count} shape${count > 1 ? 's' : ''} changed` : '', news.length ? `${news.join(', ')} added` : ''].filter(Boolean).join(', ')}`);
    }
  } finally { ed.bodyReading = false; }
}
window.addEventListener('focus', () => { if (!away && shownIn?.doc?.settings?.model && !document.getElementById('part-studio')?.classList.contains('hidden')) bringBack(shownIn); });   // from SolidCraft's own window

// -- a ready body that becomes one's own ---------------------------------------------------------------------------------------------------------
const READY = ['servo', 'motor', 'pendulum', 'cart', 'linear', 'part'];
export const editable = (icon) => READY.includes(icon);
/** The ready body of these settings as a model; throws with the reason when it cannot be one. */
export async function takeOver(base, settings) {
  const part = base.icon === 'part' ? (await loadShapes())[settings.component] : null;
  if (base.icon === 'part' && !part) throw new Error(`There is no part ${settings.component}`);
  const model = fromReady(base.icon, settings, part);
  if (!model) throw new Error(part ? `${part.name || settings.component} shows a live picture or lights, which shapes of one's own cannot` : 'This body is more than shapes that move');
  return { x: settings.x || 0, z: settings.z || 0, yaw: settings.yaw || 0, unit: settings.unit || 'auto', model };
}
/** What is edited goes to a placed body: its settings and pins; wires stay on pins that keep their name, or on the only one there is. */
export function applyTo(node, settings, graph) {
  const before = node.ports, now = pins(settings.model), only = before.filter((p) => p.signal).length === 1 && now.length === 1 ? before.find((p) => p.signal) : null;
  node.part = PART; node.icon = 'model'; node.settings = structuredClone(settings);
  node.ports = now.map((p) => { const old = before.find((q) => q.name === p.name) || only; return { ...p, ...(old?.signal ? { signal: old.signal } : {}) }; });
  if (only && only.name !== now[0].name) for (const w of graph.wires) if (w.target.node === node.id && w.target.port === only.name) w.target.port = now[0].name;
  const names = new Set(now.map((p) => p.name));
  graph.wires = graph.wires.filter((w) => w.target.node !== node.id || names.has(w.target.port));
}
