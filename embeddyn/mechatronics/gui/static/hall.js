// embeddyn Lab: the Hall workspace (gui/hall.py, mechatronics/hall/). A production hall as a plan that is edited in tables and by dragging,
// its estimate (when the orders are ready, which tools go), and one run of it that can be played back.
import { askSure, askText } from './browse.js';
import { api, on, toast } from './store.js';

const $ = (id) => document.getElementById(id);
const h = (tag, attrs = {}, ...children) => {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) if (k.startsWith('on')) node[k] = v; else if (v !== undefined && v !== null && v !== false) node.setAttribute(k, v === true ? '' : v);
  node.append(...children.flat(Infinity).filter((c) => c !== null && c !== undefined && c !== false));
  return node;
};
const s = (tag, attrs = {}, ...children) => {
  const node = document.createElementNS('http://www.w3.org/2000/svg', tag);
  for (const [k, v] of Object.entries(attrs)) if (v !== undefined && v !== null) node.setAttribute(k, v);
  node.append(...children); return node;
};
const ask = (body) => api('hall', body).catch((error) => { throw new Error(error.message.replace(/^\w+Error: /, '')); });
const trying = (work) => async (...a) => { try { return await work(...a); } catch (error) { toast(error.message, true); } };
const active = () => $('ws-hall').classList.contains('active');
const DAY = 86400, WEEK = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];
const when = (t) => `${WEEK[Math.floor(t / DAY) % 7]} ${Math.floor((t % DAY) / 3600)}:${String(Math.floor((t % 3600) / 60)).padStart(2, '0')}, week ${Math.floor(t / DAY / 7) + 1}`;
const num = (v, places = 1) => (v === null || v === undefined || !Number.isFinite(v) ? '—' : v.toLocaleString('en', { maximumFractionDigits: Math.abs(v) >= 100 ? 0 : places }));
const pc = (v) => `${Math.round(100 * v)} %`;
const days = (v) => (v === null || v === undefined ? '—' : `${num(v, 1)} days`);

// what a machine does, in the seven kinds that are told apart by colour
const DOES = [['works', 'works', ['works']], ['served', 'set up, loaded, tools', ['setup', 'load', 'tool']], ['waits', 'waits for a person or a crane', ['walk', 'waits', 'crane']], ['blocked', 'no place for its lot', ['blocked']], ['broken', 'broken', ['broken']],
  ['closed', 'waits for the shift or a break', ['break', 'closed']], ['idle', 'no work', ['idle']]];
const KIND = Object.fromEntries(DOES.flatMap(([k, , all]) => all.map((x) => [x, k])));
const COLOR = {};
const colours = () => { const css = getComputedStyle($('ws-hall')); for (const [k] of DOES) COLOR[k] = css.getPropertyValue(`--h-${k}`).trim(); COLOR.text = css.getPropertyValue('--text').trim(); COLOR.muted = css.getPropertyValue('--muted').trim(); COLOR.line = css.getPropertyValue('--line').trim(); };

let known = null, doc = null, name = '', dirty = false, pick = ['products', 0], result = null, stale = false, job = null, tab = 'ready', time = 0, playing = 0, spans = null, view = [0, 1], past = [], ahead = [];

const LISTS = { products: 'Orders', machines: 'Machines', programs: 'Programs', tools: 'Tools', people: 'People' };
const START = {
  products: (n) => ({ name: n, pieces: 100, lot: 20, route: [{ machine: doc.machines?.[0]?.name || '', seconds: 60 }] }),
  machines: (n) => { const last = doc.machines?.at(-1); return { name: n, kind: 'mill', count: 1, at: [last ? last.at?.[0] ?? 0 : 2, last ? (last.at?.[1] ?? 0) + (last.size?.[1] ?? 3) + 2 : 2], people: doc.people?.[0]?.name || '' }; },
  programs: (n) => ({ name: n, seconds: 60 }), tools: (n) => ({ name: n, price: 20 }), people: (n) => ({ name: n, count: 2, shifts: Object.keys(doc.shifts || {}) }),
};

// -- the plan and its changes ----------------------------------------------------------------------------------------------------------------
function keep() { past.push(JSON.stringify(doc)); if (past.length > 100) past.shift(); ahead = []; }
function changed(redraw = true) { dirty = true; if (result) stale = true; if (redraw) draw(); else bar(); }
function edit(work) { keep(); work(); changed(); }
function back(from, to) { if (!from.length) return; to.push(JSON.stringify(doc)); doc = JSON.parse(from.pop()); changed(); }
function show(next, called) { doc = next; delete doc.schema; name = called; dirty = false; past = []; ahead = []; result = null; stale = false; spans = null; pick = doc.products?.length ? ['products', 0] : ['machines', 0]; stop_(); draw(); }
const clean = (row, key, value) => { if (value === '' || value === null || value === undefined || (typeof value === 'number' && !Number.isFinite(value))) delete row[key]; else row[key] = value; };

function renamed(list, from, to) {
  if (list === 'machines') for (const p of doc.products || []) for (const q of p.route || []) if (q.machine === from) q.machine = to;
  if (list === 'programs') for (const p of doc.products || []) for (const q of p.route || []) if (q.program === from) q.program = to;
  if (list === 'people') for (const m of doc.machines || []) for (const k of ['people', 'repaired_by']) if (m[k] === from) m[k] = to;
  if (list === 'tools') for (const p of doc.programs || []) if (p.tools && from in p.tools) p.tools = Object.fromEntries(Object.entries(p.tools).map(([k, v]) => [k === from ? to : k, v]));
}
const usedBy = (list, n) => (list === 'machines' || list === 'programs' ? (doc.products || []).filter((p) => (p.route || []).some((q) => q[list === 'machines' ? 'machine' : 'program'] === n)).map((p) => p.name)
  : list === 'people' ? (doc.machines || []).filter((m) => m.people === n || m.repaired_by === n).map((m) => m.name) : list === 'tools' ? (doc.programs || []).filter((p) => p.tools && n in p.tools).map((p) => p.name) : []);

// -- fields -----------------------------------------------------------------------------------------------------------------------------------------
const line = (label, hint, box, unit = '') => h('label', { class: 'hl-field', title: hint }, h('span', {}, label), box, h('i', {}, unit));
function number(row, key, label, unit, hint, usual, scale = 1, more = {}) {
  const box = h('input', { type: 'number', step: 'any', min: 0, value: row[key] === undefined ? '' : +(row[key] / scale).toPrecision(8), placeholder: usual === undefined ? '' : String(+(usual / scale).toPrecision(8)), 'data-f': key, ...more });
  box.onchange = () => edit(() => clean(row, key, box.value === '' ? '' : Number(box.value) * scale));
  return line(label, hint, box, unit);
}
function words(row, key, label, hint, more = {}) {
  const box = h('input', { value: row[key] ?? '', 'data-f': key, ...more });
  box.onchange = () => edit(() => clean(row, key, box.value.trim()));
  return line(label, hint, box);
}
function choice(row, key, label, hint, list, usual = '') {
  const box = h('select', { 'data-f': key }, list.map(([v, t]) => h('option', { value: v, selected: String(row[key] ?? usual) === String(v) }, t)));
  box.onchange = () => edit(() => clean(row, key, box.value === usual ? '' : box.value));
  return line(label, hint, box);
}
function tick(row, key, label, hint) {
  const box = h('input', { type: 'checkbox', checked: row[key], 'data-f': key });
  box.onchange = () => edit(() => clean(row, key, box.checked || ''));
  return h('label', { class: 'hl-tick', title: hint }, box, label);
}
const some = (list) => (doc[list] || []).map((r) => [r.name, r.title || r.name]);
const usual = (list, key) => known?.usual?.[list]?.[key];

function lines(row, key, label, hint, columns, read, write) {
  const box = h('textarea', { rows: 3, spellcheck: 'false', placeholder: columns, 'data-f': key }); box.value = (row[key] || []).map(write).join('\n');
  box.onchange = () => { try { const rows = box.value.split('\n').filter((t) => t.trim()).map(read); edit(() => clean(row, key, rows.length ? rows : '')); } catch (error) { toast(error.message, true); } };
  return h('label', { class: 'hl-lines', title: hint }, h('span', {}, label), box);
}
const three = (text) => { const v = text.split(/[\s,;]+/).filter(Boolean).map(Number); if (v.length !== 3 || v.some((x) => !Number.isFinite(x))) throw new Error('write three numbers: x y z'); return v; };

// what makes the people of a group more than a number. Empty: they are there at once, and work like clockwork
const HUMAN = (r) => [h('h4', {}, 'What is human about them'),
  number(r, 'walk', 'They walk', 'm/s', 'From where they are to the machine. Usual is 1.2. 0: they are there at once', 0), ...['x', 'y'].map((a, k) => { const box = h('input', { type: 'number', step: 0.5, value: r.at?.[k] ?? 0, 'data-f': `at${a}` }); box.onchange = () => edit(() => { r.at = [...(r.at || [0, 0])]; r.at[k] = Number(box.value) || 0; }); return line(a === 'x' ? 'Their room, from the left' : 'Their room, from the front', 'Where they come from at the begin of a shift and after a break', box, 'm'); }),
  number(r, 'cover', 'Stay in the breaks', 'people', 'So many of each shift go on while the others rest', 0), number(r, 'varies', 'Work by hand differs by', '%', 'One standard deviation, from one time to the next: change-overs, loads and tool changes', 0, 0.01), number(r, 'differ', 'They differ by', '%', 'One standard deviation from person to person', 0, 0.01),
  number(r, 'learns', 'New work takes', '% longer', 'The first change-over to a program. It halves each time that a person has done it', 0, 0.01), number(r, 'tires', 'Slower after 8 h', '%', 'It grows over the shift', 0, 0.01), number(r, 'night', 'Slower at night', '%', '22:00 to 6:00', 0, 0.01),
  number(r, 'absent', 'Absent', '% of shifts', 'Ill, or away: each person and shift by chance', 0, 0.01), number(r, 'errors', 'Change-over goes wrong', '% of them', 'It is done again. In the afternoon 18 % and at night 30 % more often', 0, 0.01), number(r, 'slips', 'Load goes wrong', '% of them', 'Its parts are lost, which is seen when they are done', 0, 0.01)];
const rests = (sh) => { const b = h('input', { value: (sh.breaks || []).map((r) => `${r.at} ${r.minutes ?? 30}`).join(', '), placeholder: '9:00 15, 11:30 30', title: 'Breaks: when, and how many minutes', 'aria-label': 'Breaks' });
  b.onchange = () => { try { const rows = b.value.split(',').filter((t) => t.trim()).map((t) => { const m = t.trim().match(/^(\d{1,2}(?::\d{2})?)\s+(\d+)$/); if (!m) throw new Error(`“${t.trim()}”: write when and how many minutes, like 9:00 15`); return { at: m[1], minutes: +m[2] }; }); edit(() => clean(sh, 'breaks', rows.length ? rows : '')); } catch (error) { toast(error.message, true); } }; return b; };

const FORMS = {
  products: (r) => [
    words(r, 'title', 'Shown as', 'A longer name, if you like'), number(r, 'pieces', 'Pieces', '', 'How many good parts are ordered', 1), number(r, 'lot', 'Lot', 'pieces', 'So many go through the hall together. A small lot is ready sooner, and needs more change-overs', r.pieces),
    number(r, 'start_day', 'Comes on day', '', 'When the raw parts are there. 0 is Monday, 0:00', 0), number(r, 'due_day', 'Due on day', '', 'When it must be ready. Leave out if there is no date'),
    tick(r, 'again', 'what is lost is made again', 'New raw parts go through the hall for the parts that were scrapped, until the order is whole'), r.again && number(r, 'again_days', 'New raw parts after', 'days', '', 0),
    h('h4', {}, 'Its way through the hall'),
    h('table', { class: 'hl-table' }, h('thead', {}, h('tr', {}, ['', 'machine', 'program', 'scrap %', ''].map((t) => h('th', {}, t)))), h('tbody', {}, (r.route || []).map((q, n) => {
      const machine = h('select', { 'aria-label': `Machine of step ${n + 1}` }, some('machines').map(([v, t]) => h('option', { value: v, selected: v === q.machine }, t))); machine.onchange = () => edit(() => { q.machine = machine.value; });
      const program = h('select', { 'aria-label': `Program of step ${n + 1}` }, [['', 'by hand:'], ...some('programs')].map(([v, t]) => h('option', { value: v, selected: v === (q.program || '') }, t))); program.onchange = () => edit(() => { clean(q, 'program', program.value); if (!q.program) q.seconds ||= 60; else delete q.seconds; });
      const seconds = h('input', { type: 'number', min: 0, step: 'any', value: q.seconds ?? '', 'aria-label': `Seconds of step ${n + 1}`, title: 'Seconds for a part' }); seconds.onchange = () => edit(() => clean(q, 'seconds', seconds.value === '' ? '' : Number(seconds.value)));
      const scrap = h('input', { type: 'number', min: 0, max: 95, step: 'any', value: q.scrap ? +(q.scrap * 100).toPrecision(6) : '', placeholder: '0', 'aria-label': `Scrap of step ${n + 1}` }); scrap.onchange = () => edit(() => clean(q, 'scrap', scrap.value === '' ? '' : Number(scrap.value) / 100));
      const move = (d) => edit(() => { r.route.splice(n + d, 0, r.route.splice(n, 1)[0]); });
      return h('tr', {}, h('td', {}, String(n + 1)), h('td', {}, machine), h('td', {}, program, !q.program && seconds), h('td', { class: 'hl-narrow' }, scrap),
        h('td', { class: 'hl-tools' }, h('button', { type: 'button', title: 'Earlier', disabled: !n, onclick: () => move(-1) }, '↑'), h('button', { type: 'button', title: 'Later', disabled: n === r.route.length - 1, onclick: () => move(1) }, '↓'), h('button', { type: 'button', title: 'Remove this step', disabled: r.route.length < 2, onclick: () => edit(() => r.route.splice(n, 1)) }, '✕')));
    }))), h('button', { type: 'button', onclick: () => edit(() => (r.route ||= []).push({ machine: doc.machines?.at(-1)?.name || '', seconds: 60 })) }, '＋ Step'),
  ],
  machines: (r) => [
    words(r, 'title', 'Shown as', 'A longer name, if you like'), choice(r, 'kind', 'Kind', 'Only for the picture and the words', Object.entries(known.kinds), 'other'), number(r, 'count', 'How many', 'side by side', 'Equal machines that share one line of lots', 1),
    choice(r, 'people', 'Served by', 'Who loads it, changes it over and brings tools', [['', 'nobody: by itself'], ...some('people')]), tick(r, 'attended', 'somebody stays while it works', 'A bench or a hand press. Without the tick the machine goes on alone, also after the shift'),
    r.people && [tick(r, 'by_hand', 'the work is done by hand', 'It goes at the pace of the person, and rests in the breaks. Welding, deburring, assembly'), number(r, 'hands', 'People at once', '', 'So many come together to change it over and to load it', 1), tick(r, 'crane', 'loaded with a crane', 'It waits for one of the cranes of the hall')],
    number(r, 'setup', 'Change-over', 'min', 'When another program than before comes: clamps, zero, first part', 0, 60), number(r, 'load', 'Load and unload', 's', 'Each time', 0), number(r, 'hold', 'Parts in a load', '', 'How many parts are clamped at once. The machine works on them one after another', 1),
    number(r, 'swap', 'Swaps tables in', 's', 'The next load of a lot is laid on while the machine works, and only this swap stops it. 0: it has one table', 0), tick(r, 'together', 'all of a load at the same time', 'A washing machine, an oven, a printer with a full plate: one program for all'), number(r, 'room', 'Places before it', 'lots', 'How many lots can wait here. If they are full, the machine before cannot give its lot away. 0: as many as come', 0),
    h('h4', {}, 'Failures'), number(r, 'fails_every_h', 'Fails every', 'h of work', 'On average. 0: never', 0), number(r, 'repair_h', 'Repair takes', 'h', 'On average', 2), choice(r, 'repaired_by', 'Repaired by', 'It waits until one of them is in the hall and free', [['', 'somebody who is always there'], ...some('people')]),
    h('h4', {}, 'Power'), number(r, 'kw_ready', 'Switched on', 'kW', 'While it is loaded, waits or works', 0), number(r, 'kw_works', 'More while it works', 'kW', 'Pumps, drives, heaters. The cutting itself is added from the program', 0),
    h('h4', {}, 'Place'), ...['x', 'y'].map((a, k) => { const box = h('input', { type: 'number', step: 0.5, value: r.at?.[k] ?? 0, 'data-f': a }); box.onchange = () => edit(() => { r.at = [...(r.at || [0, 0])]; r.at[k] = Number(box.value) || 0; }); return line(a === 'x' ? 'From the left' : 'From the front', 'Middle of the first one. You can also drag it in the plan', box, 'm'); }),
  ],
  programs: (r) => {
    const kind = r.ready ? 'ready' : r.file !== undefined ? (r.axes ? 'mill' : 'move') : 'hand';
    const box = h('select', { 'data-f': 'how' }, [['hand', 'said by hand'], ['mill', 'G-code that mills a block'], ['move', 'G-code of a printer, a laser, a plotter'], ['ready', 'the bracket of the Lab’s mills']].map(([v, t]) => h('option', { value: v, selected: v === kind }, t)));
    box.onchange = () => edit(() => { for (const k of ['file', 'ready', 'axes', 'material', 'coolant', 'stock', 'cutters', 'tools']) delete r[k]; if (box.value === 'hand') r.seconds ||= 60; else delete r.seconds; if (box.value === 'mill') Object.assign(r, { file: '', axes: 3, material: 'aluminium', coolant: 'emulsion' }); if (box.value === 'move') r.file = ''; if (box.value === 'ready') Object.assign(r, { ready: 3, material: 'aluminium', coolant: 'emulsion' }); });
    const file = h('input', { value: r.file || '', placeholder: '/path/to/part.gcode', 'data-f': 'file', 'data-browse': 'file', 'data-ext': '.gcode,.nc,.ngc,.tap,.cnc,.g' }); file.onchange = () => edit(() => { r.file = file.value.trim(); });
    const cutting = [choice(r, 'material', 'Material', 'Of the block', Object.entries(known.materials), ''), choice(r, 'coolant', 'Coolant', '', known.coolants.map((c) => [c, c]), 'none')];
    const axes = (key) => { const b = h('select', { 'data-f': key }, [3, 4, 5].map((n) => h('option', { value: n, selected: r[key] === n }, `${n} axes`))); b.onchange = () => edit(() => { r[key] = Number(b.value); }); return line('Mill', '', b); };
    const made = result?.programs.find((p) => p.name === r.name);
    return [line('Its time', 'Where the time of a part comes from', box),
      kind === 'hand' && [number(r, 'seconds', 'Seconds a part', 's', '', undefined), h('h4', {}, 'Tools that it wears'), h('table', { class: 'hl-table' }, h('tbody', {}, Object.entries(r.tools || {}).map(([t, parts]) => {
        const many = h('input', { type: 'number', min: 0, step: 'any', value: parts, 'aria-label': `Parts that ${t} lasts` }); many.onchange = () => edit(() => { r.tools[t] = Number(many.value) || 1; });
        return h('tr', {}, h('td', {}, t), h('td', {}, 'lasts'), h('td', { class: 'hl-narrow' }, many), h('td', {}, 'parts'), h('td', {}, h('button', { type: 'button', title: 'It does not use this tool', onclick: () => edit(() => { delete r.tools[t]; if (!Object.keys(r.tools).length) delete r.tools; }) }, '✕')));
      }))), (() => { const add = h('select', { 'aria-label': 'Add a tool' }, h('option', { value: '' }, '＋ Tool…'), (doc.tools || []).filter((t) => !(t.name in (r.tools || {}))).map((t) => h('option', {}, t.name))); add.onchange = () => edit(() => { (r.tools ||= {})[add.value] = 100; }); return add; })()],
      kind === 'ready' && [axes('ready'), cutting], (kind === 'mill' || kind === 'move') && line('File', 'On this computer, or beside the hall’s file', file),
      kind === 'mill' && [axes('axes'), cutting, ...[0, 1].map((k) => { const b = h('input', { value: (r.stock || [])[k]?.join(' ') ?? '', placeholder: ['-20 -20 0', '20 20 48'][k], 'data-f': `stock${k}` }); b.onchange = trying(() => { const v = b.value.trim() ? three(b.value) : null; edit(() => { if (!v) { delete r.stock; return; } r.stock = [...(r.stock || [[-20, -20, 0], [20, 20, 48]])]; r.stock[k] = v; }); }); return line(k ? 'Block to' : 'Block from', 'A corner of the raw block in mm: x y z, seen from the zero of the program', b, 'mm'); }),
        lines(r, 'cutters', 'Cutters T1, T2, …', 'One line each: flat or ball, across in mm, how far it stands out in mm, teeth. Its name may follow', 'flat 10 40 4 end mill', (t) => { const m = t.trim().match(/^(flat|ball)\s+([\d.]+)\s+([\d.]+)\s+(\d+)\s*(.*)$/i); if (!m) throw new Error(`“${t}”: write flat or ball, across, length, teeth`); return { shape: m[1].toLowerCase(), across: +m[2], long: +m[3], teeth: +m[4], ...(m[5] ? { name: m[5] } : {}) }; }, (c) => `${c.shape} ${c.across} ${c.long} ${c.teeth ?? 2}${c.name ? ` ${c.name}` : ''}`)],
      kind === 'move' && [number(r, 'rate', 'Fastest', 'mm/min', '', 12000), number(r, 'pull', 'Acceleration', 'mm/s²', '', 1500)],
      h('h4', {}, 'From the hall'), number(r, 'spread', 'Differs by', '%', 'One standard deviation from part to part. For work by hand 10 to 30', 0, 0.01), number(r, 'speed', 'Speeds and feeds', '% of the program', 'The override of the machine. Faster cuts sooner and wears more', 1, 0.01),
      lines(r, 'measured', 'Measured times of a part, s', 'One in a line. The estimate is moved to their mean, and takes their spread', 'e.g. 182', (t) => { const v = Number(t.trim().replace(',', '.')); if (!(v > 0)) throw new Error(`“${t}” is no time`); return v; }, String),
      made && !stale && h('p', { class: 'hl-note' }, made.from === 'by hand' ? '' : `The program asks for ${num(made.asked)} s. With the ramps of the machine it takes ${num(made.seconds)} s, of which the tool cuts ${num(made.cuts)} s. `, made.from === 'milled' && (r.speed ?? 1) !== 1 ? `At ${num(100 * r.speed)} % speed: ${num(made.used / made.fits)} s. ` : '', made.fits !== 1 ? `Measured: ${num(made.used)} s, ${num(made.fits, 2)} times that. ` : '', Object.entries(made.wear).map(([t, w]) => `${t}: ${num(100 * w, 2)} % of its life in a part. `))];
  },
  tools: (r) => {
    const own = result && !stale ? Object.values(result.lines).filter((l) => l.tool === r.name) : [];
    return [number(r, 'price', 'Price', '', 'In your currency', 0), number(r, 'change', 'A change takes', 's', 'With measuring it', 180), number(r, 'change_at', 'Changed at', '% of its life', 'Early changes cost tools, late ones break them in the part', 0.8, 0.01), number(r, 'off', 'Lives differ by', 'times', 'One standard deviation: at 1.35 two of three tools last between 74 and 135 % of the usual', 1.35),
      number(r, 'breaks_part', 'A break costs the part in', '% of cases', '', 0.5, 0.01), number(r, 'sisters', 'More in the magazine', '', 'Equal tools beside it: the machine changes to them by itself, also without a shift', 0),
      h('h4', {}, 'Store'), number(r, 'stock', 'In store', '', 'When half are gone, as many are ordered. 0: there are always enough', 0), number(r, 'lead_days', 'New ones come after', 'days', '', 5),
      lines(r, 'measured', 'Tools that were worn out', 'One in a line: cutting speed in m/min, minutes of cutting, and the material if it is not the same for all. One speed moves the life of the table, two or more also give how it falls with speed', '180 42 steel', (t) => { const m = t.trim().split(/[\s,;]+/); if (!(Number(m[0]) > 0 && Number(m[1]) > 0)) throw new Error(`“${t}”: write the speed and the minutes`); return { speed: +m[0], minutes: +m[1], ...(m[2] ? { material: m[2] } : {}) }; }, (m) => `${m.speed} ${m.minutes}${m.material ? ` ${m.material}` : ''}`),
      own.map((l) => h('p', { class: 'hl-note' }, `In ${known.materials[l.material] || l.material}: ${num(l.minutes)} min at ${num(l.speed)} m/min, and ${num(100 * (2 ** -l.steep), 0)} % of that at double speed (exponent ${num(l.steep, 2)}${l.slope === 'measured' ? ', measured' : ''}). `, l.from === 'book' ? 'From a table, not from your tools.' : `From ${l.tools} measured tools${l.off ? `, which lie a factor ${num(l.off, 2)} beside the line` : ''}.`))];
  },
  people: (r) => [number(r, 'count', 'How many', 'in each shift', '', 1), number(r, 'pay', 'An hour costs', '', 'In your currency', 0), HUMAN(r), h('h4', {}, 'Works in'), Object.keys(doc.shifts || {}).map((n) => { const box = h('input', { type: 'checkbox', checked: (r.shifts || Object.keys(doc.shifts)).includes(n) }); box.onchange = () => edit(() => { const now = new Set(r.shifts || Object.keys(doc.shifts)); if (box.checked) now.add(n); else now.delete(n); r.shifts = [...now]; }); return h('label', { class: 'hl-tick' }, box, n); })],
  hall: () => [
    line('Name', '', (() => { const b = h('input', { value: doc.name || '' }); b.onchange = () => edit(() => clean(doc, 'name', b.value.trim())); return b; })()), choice(doc, 'rule', 'Which lot first', 'What a machine takes when several lots wait', Object.entries(known.rules), 'first'), number(doc, 'days', 'Look at most', 'days', '', 60), number(doc, 'repeats', 'Runs', '', 'Each with other chances. The spread of the answer comes from them', 20), number(doc, 'kwh_price', 'A kWh costs', '', '', 0),
    h('h4', {}, 'Shifts'), h('table', { class: 'hl-table' }, h('tbody', {}, Object.entries(doc.shifts || {}).map(([n, sh]) => { const f = (k) => { const b = h('input', { value: sh[k], 'aria-label': `${n} ${k}` }); b.onchange = () => edit(() => { sh[k] = b.value.trim(); }); return b; };
      return h('tr', {}, h('td', {}, n), h('td', {}, f('from')), h('td', {}, f('to')), h('td', { class: 'hl-days' }, known.days.map((d) => h('button', { type: 'button', 'aria-pressed': String((sh.days || known.days.slice(0, 5)).includes(d)), title: d, onclick: () => edit(() => { const now = new Set(sh.days || known.days.slice(0, 5)); if (now.has(d)) now.delete(d); else now.add(d); sh.days = known.days.filter((x) => now.has(x)); }) }, d[0].toUpperCase()))),
        h('td', {}, h('button', { type: 'button', title: 'Remove this shift', disabled: Object.keys(doc.shifts).length < 2, onclick: () => edit(() => { delete doc.shifts[n]; for (const g of doc.people || []) if (g.shifts) g.shifts = g.shifts.filter((x) => x !== n); }) }, '✕'))); }))),
    h('button', { type: 'button', onclick: () => edit(() => { doc.shifts ||= {}; let n = 1; while (doc.shifts[`shift ${n}`]) n += 1; doc.shifts[`shift ${n}`] = { days: known.days.slice(0, 5), from: '22:00', to: '6:00' }; }) }, '＋ Shift'),
    h('h4', {}, 'Breaks'), Object.entries(doc.shifts || {}).map(([n, sh]) => line(n, 'When, and how many minutes: 9:00 15, 11:30 30', rests(sh))),
    line('Holidays', 'Days from the start on which no shift begins. 0 is the first Monday, 7 the next one', (() => { const b = h('input', { value: (doc.holidays || []).join(', '), placeholder: '4, 21' }); b.onchange = () => { const v = b.value.split(/[\s,;]+/).filter(Boolean).map(Number); if (v.some((x) => !Number.isInteger(x) || x < 0)) { toast('Write whole days, like 4, 21', true); return; } edit(() => clean(doc, 'holidays', v.length ? v : '')); }; return b; })()),
    h('h4', {}, 'Cranes'), number(doc.cranes ||= {}, 'count', 'Cranes', '', 'For the machines that are loaded with a crane', 0), number(doc.cranes, 'speed', 'Speed', 'm/s', '', 0.7), number(doc.cranes, 'handling', 'Sling and unsling', 's', 'Each time', 120),
    h('h4', {}, 'Carts between the machines'), number(doc.carts ||= {}, 'count', 'Carts', '', '0: lots are at the next machine at once', 0), number(doc.carts, 'speed', 'Speed', 'm/s', '', 1), number(doc.carts, 'handling', 'On and off', 's', 'Each', 30)],
};

// -- drawing the plan -----------------------------------------------------------------------------------------------------------------------------------
function bar() {
  const pickName = $('hl-pick'), halls = known?.halls || [];
  pickName.replaceChildren(h('option', { value: '' }, name && halls.includes(name) ? name : doc ? `${name || 'not saved yet'}` : 'choose…'), ...halls.filter((n) => n !== name).map((n) => h('option', { value: n }, n)));
  $('hl-dirty').textContent = doc && dirty ? 'changed' : '';
  const works = job?.state === 'working';
  $('hl-run').disabled = !doc || works; $('hl-stop').hidden = !works; $('hl-save').disabled = $('hl-saveas').disabled = !doc; $('hl-csv').disabled = !result; $('hl-undo').disabled = !past.length; $('hl-redo').disabled = !ahead.length;
  $('hl-said').textContent = works ? `${job.what}, ${pc(job.share)}` : stale ? 'The plan has changed since this estimate' : '';
}
function draw() {
  if (!known) return;
  colours(); bar();
  $('hl-empty').hidden = Boolean(doc); $('hl-body').hidden = !doc;
  if (!doc) return;
  if (pick[0] !== 'hall' && !doc[pick[0]]?.[pick[1]]) pick = ['hall', 0];
  const at = $('hl-tree').scrollTop;
  $('hl-tree').replaceChildren(h('button', { class: 'hl-row', 'aria-current': pick[0] === 'hall' ? 'true' : null, onclick: () => { pick = ['hall', 0]; draw(); } }, h('b', {}, 'Hall, shifts, carts')), ...Object.entries(LISTS).map(([list, title]) => h('section', {}, h('header', {}, h('h3', {}, title), h('button', { type: 'button', title: `Add to ${title.toLowerCase()}`, 'aria-label': `Add to ${title.toLowerCase()}`, onclick: () => add(list) }, '＋')),
    (doc[list] || []).map((r, n) => h('button', { class: 'hl-row', 'aria-current': pick[0] === list && pick[1] === n ? 'true' : null, onclick: () => { pick = [list, n]; draw(); } }, h('span', {}, r.title || r.name), h('small', {}, brief(list, r)))))));
  $('hl-tree').scrollTop = at; form(); floor(); answer();
}
const brief = (list, r) => (list === 'machines' ? `× ${r.count || 1}` : list === 'products' ? num(r.pieces || 1) : list === 'people' ? `× ${r.count || 1}` : list === 'programs' ? (r.seconds ? `${num(r.seconds)} s` : result && !stale ? `${num(result.programs.find((p) => p.name === r.name)?.used)} s` : 'G-code') : r.price ? num(r.price) : '');
function add(list) {
  const word = { products: 'order', machines: 'machine', programs: 'program', tools: 'tool', people: 'group' }[list]; let n = 1;
  while ((doc[list] || []).some((r) => r.name === `${word} ${n}`)) n += 1;
  edit(() => { (doc[list] ||= []).push(START[list](`${word} ${n}`)); pick = [list, doc[list].length - 1]; });
}
function form() {
  const [list, n] = pick, box = $('hl-form'), was = box.contains(document.activeElement) ? document.activeElement.dataset.f : null, at = box.scrollTop;
  if (list === 'hall') box.replaceChildren(h('h2', {}, 'The hall'), ...FORMS.hall().flat(Infinity).filter(Boolean));
  else {
    const row = doc[list][n], title = h('input', { value: row.name, 'aria-label': 'Name', class: 'hl-name' });
    title.onchange = () => { const to = title.value.trim(); if (!to || doc[list].some((r) => r !== row && r.name === to)) { title.value = row.name; toast(to ? 'This name is taken' : 'It needs a name', true); return; } edit(() => { renamed(list, row.name, to); row.name = to; }); };
    const copy = () => edit(() => { let k = 2; while (doc[list].some((r) => r.name === `${row.name} ${k}`)) k += 1; const other = { ...JSON.parse(JSON.stringify(row)), name: `${row.name} ${k}` }; if (other.at) other.at = [other.at[0], other.at[1] + (other.size?.[1] ?? 3) + 1.5]; doc[list].splice(n + 1, 0, other); pick = [list, n + 1]; });
    const gone = () => { const used = usedBy(list, row.name); if (used.length) { toast(`${row.name} is used by ${used.join(', ')}`, true); return; } edit(() => { doc[list].splice(n, 1); pick = [list, Math.max(0, n - 1)]; }); };
    box.replaceChildren(h('header', {}, title, h('button', { type: 'button', title: 'One more like this', onclick: copy }, 'Copy'), h('button', { type: 'button', title: 'Remove it from the hall', onclick: gone }, 'Remove')), ...FORMS[list](row).flat(Infinity).filter(Boolean));
  }
  box.scrollTop = at; if (was) box.querySelector(`[data-f="${CSS.escape(was)}"]`)?.focus();
}

// -- the floor -------------------------------------------------------------------------------------------------------------------------------------------------
const spots = (m) => { const [w] = m.size || [3, 3], gap = m.gap ?? 1; return Array.from({ length: m.count || 1 }, (_, n) => [(m.at?.[0] ?? 0) + n * (w + gap), m.at?.[1] ?? 0]); };
const labelOf = (m, n) => ((m.count || 1) > 1 ? `${m.name} ${n + 1}` : m.name);
let scale = 20, box = [0, 0, 10, 10];
function floor() {
  const svg = $('hl-floor'), all = (doc.machines || []).flatMap((m) => { const [w, d] = m.size || [3, 3]; return spots(m).map(([x, y]) => [x - w / 2, y - d / 2, x + w / 2, y + d / 2]); });
  if (!all.length) { svg.replaceChildren(); return; }
  const low = [Math.min(...all.map((r) => r[0])) - 1.5, Math.min(...all.map((r) => r[1])) - 2.4], high = [Math.max(...all.map((r) => r[2])) + 1.5, Math.max(...all.map((r) => r[3])) + 1.5];
  if (!drag) box = [low[0], low[1], high[0] - low[0], high[1] - low[1]];
  svg.setAttribute('viewBox', box.join(' ')); scale = Math.min(svg.clientWidth / box[2], svg.clientHeight / box[3]) || 20;
  const size = 11 / scale;
  svg.replaceChildren(s('defs', {}, s('pattern', { id: 'hl-grid', width: 1, height: 1, patternUnits: 'userSpaceOnUse' }, s('path', { d: 'M1 0H0V1', fill: 'none', class: 'hl-grid' }))), s('rect', { x: box[0], y: box[1], width: box[2], height: box[3], fill: 'url(#hl-grid)' }),
    ...(doc.machines || []).map((m, n) => { const [w, d] = m.size || [3, 3], first = spots(m)[0];
      const g = s('g', { class: `hl-machine${pick[0] === 'machines' && pick[1] === n ? ' chosen' : ''}`, 'data-n': n, tabindex: 0, role: 'button', 'aria-label': `${m.title || m.name}, ${m.count || 1}` }, s('text', { x: first[0] - w / 2, y: first[1] - d / 2 - 0.35, 'font-size': size }, document.createTextNode(`${m.title || m.name}${(m.count || 1) > 1 ? ` × ${m.count}` : ''}`)),
        ...spots(m).map(([x, y], k) => s('rect', { x: x - w / 2, y: y - d / 2, width: w, height: d, rx: 0.12, 'data-machine': labelOf(m, k) })));
      return g; }), s('g', { id: 'hl-lots' }));
  paint();
}
let drag = null;
function grab(event) {
  const g = event.target.closest('.hl-machine'); if (!g) return;
  const n = Number(g.dataset.n), m = doc.machines[n]; drag = { n, x: event.clientX, y: event.clientY, at: [...(m.at || [0, 0])], moved: false };
  $('hl-floor').setPointerCapture(event.pointerId); event.preventDefault();
}
function pull(event) {
  if (!drag) { tip(event); return; }
  const dx = (event.clientX - drag.x) / scale, dy = (event.clientY - drag.y) / scale;
  if (!drag.moved && Math.hypot(event.clientX - drag.x, event.clientY - drag.y) < 4) return;
  if (!drag.moved) { drag.moved = true; keep(); }
  doc.machines[drag.n].at = [drag.at[0] + dx, drag.at[1] + dy].map((v) => Math.round(v * 2) / 2); floor();
}
function drop() { if (!drag) return; const { n, moved } = drag; drag = null; pick = ['machines', n]; if (moved) changed(); else draw(); }

// -- playing a run back -------------------------------------------------------------------------------------------------------------------------------------------
function ready() { spans = new Map(); for (const [m, a, b, state, what] of result.trace) { if (!spans.has(m)) spans.set(m, []); spans.get(m).push([a, b, state, what]); } view = [0, Math.max(...result.trace.map((r) => r[2]), 1)]; time = 0; }
function at(machine, t) { const rows = spans?.get(machine); if (!rows) return null; let a = 0, b = rows.length - 1; while (a <= b) { const m = (a + b) >> 1; if (rows[m][1] <= t) a = m + 1; else if (rows[m][0] > t) b = m - 1; else return rows[m]; } return null; }
function paint() {
  const live = Boolean(spans);
  for (const r of $('hl-floor').querySelectorAll('[data-machine]')) r.style.fill = live ? COLOR[KIND[at(r.dataset.machine, time)?.[2]] || 'idle'] : '';
  const lots = $('hl-lots'); if (lots) lots.replaceChildren(...(live ? result.moves.filter((m) => m[0] <= time && time < m[1]).map(([a, b, , , from, to]) => { const f = (time - a) / (b - a), way = Math.abs(to[0] - from[0]) + Math.abs(to[1] - from[1]), gone = f * way, first = Math.abs(to[1] - from[1]) / 2, sy = Math.sign(to[1] - from[1]), sx = Math.sign(to[0] - from[0]), across = Math.abs(to[0] - from[0]);
    const x = from[0] + sx * Math.min(across, Math.max(0, gone - first)), y = from[1] + sy * (Math.min(first, gone) + Math.max(0, gone - first - across)); return s('circle', { cx: x, cy: y, r: 6 / scale }); }) : []));
  $('hl-play').disabled = $('hl-time').disabled = !live; $('hl-clock').textContent = live ? when(time) : 'Estimate the hall to play a run back';
  if (live) { $('hl-time').max = Math.ceil(view[1] === 1 ? 1 : Math.max(...[...spans.values()].map((r) => r.at(-1)[1]))); $('hl-time').value = time; }
  $('hl-play').textContent = playing ? '❚❚' : '▶'; if (tab === 'time') cursor();
}
function stop_() { playing = 0; }
function play() {
  if (playing) { stop_(); paint(); return; }
  const end = Number($('hl-time').max); if (time >= end) time = 0;
  playing = performance.now(); const turn = (now) => { if (!playing || !active() || document.hidden) { stop_(); paint(); return; } time += (now - playing) / 1000 * Number($('hl-pace').value); playing = now; if (time >= end) { time = end; stop_(); } paint(); if (playing) requestAnimationFrame(turn); }; requestAnimationFrame(turn);
}
function tip(event) { const r = event.target.closest?.('[data-machine]'), t = $('hl-tip'); if (!r) { t.hidden = true; return; } const now = at(r.dataset.machine, time); say(event, spans ? `${r.dataset.machine} ${now ? `${SAID[now[2]]}: ${now[3]}` : 'has no work'}` : r.dataset.machine); }
const SAID = { works: 'works on', setup: 'is changed over for', load: 'is loaded', tool: 'gets a tool', walk: 'has somebody on the way for', waits: 'waits for a person', crane: 'waits for a crane', break: 'waits for the end of a break', closed: 'waits for the next shift', blocked: 'has no place for', broken: 'is broken' };
function say(event, text) { const t = $('hl-tip'), r = $('ws-hall').getBoundingClientRect(); t.textContent = text; t.hidden = false; t.style.left = `${Math.min(event.clientX - r.left + 12, r.width - t.offsetWidth - 8)}px`; t.style.top = `${event.clientY - r.top + 14}px`; }

// -- the estimate --------------------------------------------------------------------------------------------------------------------------------------------------------
const TABS = { ready: 'When it is ready', machines: 'Machines', tools: 'Tools', changes: 'What if', time: 'Hour by hour' };
const legend = () => h('div', { class: 'hl-legend' }, DOES.map(([k, t]) => h('span', {}, h('i', { style: `background:var(--h-${k})` }), t)));
const table = (head, rows) => h('table', { class: 'hl-table hl-result' }, h('thead', {}, h('tr', {}, head.map((t, k) => h('th', { class: k ? 'num' : null }, t)))), h('tbody', {}, rows.map((r) => h('tr', {}, r.map((c, k) => h('td', { class: k ? 'num' : null }, c))))));
function answer() {
  $('hl-tabs').replaceChildren(...Object.entries(TABS).map(([k, t]) => h('button', { type: 'button', role: 'tab', 'aria-selected': String(k === tab), onclick: () => { tab = k; answer(); } }, t)));
  const out = $('hl-answer'); out.classList.toggle('stale', stale);
  if (!result) { out.replaceChildren(h('p', { class: 'hl-note' }, job?.state === 'failed' ? job.error : 'Press Estimate. Every program is then worked out, and the hall runs through all its orders many times.')); return; }
  const r = result.runs, e = result.estimate;
  if (tab === 'ready') {
    const close = r.days.high - r.days.low < 0.3 ? 2 : 1, most = Math.max(e.days, e.days_ramps, e.days_served, r.days.high), row = (t, v, hint, high) => h('div', { class: 'hl-bar', title: hint }, h('span', {}, t), h('div', {}, h('i', { style: `width:${100 * v / most}%` }), high && h('u', { style: `left:${100 * r.days.low / most}%;width:${100 * (r.days.high - r.days.low) / most}%` })), h('b', {}, days(v)));
    out.replaceChildren(h('div', { class: 'hl-stats' }, h('div', {}, h('b', {}, days(r.days.middle)), h('span', {}, r.finished < 1 ? `not all runs get ready: ${pc(r.finished)}` : `all is ready: ${r.ends.middle}`)), h('div', {}, h('b', {}, `${num(r.days.low, close)} to ${num(r.days.high, close)}`), h('span', {}, `days in eight of ten runs`)), h('div', {}, h('b', {}, num(r.tools.reduce((a, t) => a + t.used.mean, 0))), h('span', {}, 'tools used')), h('div', {}, h('b', {}, num(r.scrap)), h('span', {}, 'parts lost')), h('div', {}, h('b', {}, `${num(r.kwh)} kWh`), h('span', {}, 'energy')), h('div', {}, h('b', {}, num(r.cost.tools + r.cost.energy + r.cost.people)), h('span', {}, `tools ${num(r.cost.tools)}, energy ${num(r.cost.energy)}, people ${num(r.cost.people)}`))),
      h('div', { class: 'hl-two' }, h('section', {}, h('h3', {}, 'From the sum to the hall'), row('The programs as written', e.days, `The slowest machines alone (${e.slowest}): the feeds that the programs ask for, in the hours of the shifts`), row('… with ramps and measured times', e.days_ramps, 'What the machines really need for the programs'), row('… with loading and change-overs', e.days_served, 'Still each row of machines alone, with one change-over of each machine for a program'), row('The hall', r.days.middle, 'With waiting, failures, tools, carts and scrap. The line shows eight of ten runs', true)),
        h('section', {}, h('h3', {}, 'What holds it up'), h('ul', {}, r.holds_up.map((t) => h('li', {}, t))))),
      table(['Order', 'pieces', 'good', 'ready (middle)', 'ready in 9 of 10 runs', 'due', 'in time', 'a lot takes'], r.products.map((p) => [p.title, num(p.pieces), num(p.good), p.days ? days(p.days.middle) : 'not ready', p.days ? `${days(p.days.high)}, ${p.when}` : '—', p.due ? `day ${num(p.due)}` : '—', p.in_time === null ? '—' : pc(p.in_time), `${num(p.through_h)} h`])));
  } else if (tab === 'machines') {
    out.replaceChildren(legend(), h('div', { class: 'hl-stack' }, r.machines.map((m) => h('div', {}, h('span', {}, `${m.title}${m.count > 1 ? ` × ${m.count}` : ''}`), h('div', {}, DOES.map(([k, t, all]) => { const v = all.reduce((a, x) => a + m.states[x], 0); return v > 0.001 && h('i', { style: `width:${100 * v}%;background:var(--h-${k})`, title: `${m.title}: ${t}, ${(100 * v).toFixed(1)} %` }); }))))),
      table(['Machines', ...DOES.map(([, t]) => t), 'lots waiting', 'a lot waits', 'failures'], r.machines.map((m) => [m.title, ...DOES.map(([, , all]) => `${num(100 * all.reduce((a, x) => a + m.states[x], 0))} %`), num(m.line), `${num(m.waits_h)} h`, num(m.failed)])),
      table(['People', 'at work', 'hours', 'cost', 'walked', 'absent', 'change-overs done twice', 'loads lost'], r.people.map((p) => [`${p.name} × ${p.count}`, pc(p.busy), num(p.hours), num(p.cost), ...(p.human ? [`${num(p.human.km)} km`, pc(p.human.absent), num(p.human.errors), num(p.human.slips)] : ['—', '—', '—', '—'])])), r.cranes !== undefined ? h('p', { class: 'hl-note' }, `The cranes are busy ${pc(r.cranes)} of the time.`) : '', r.carts !== undefined ? h('p', { class: 'hl-note' }, `The carts are on their way ${pc(r.carts)} of the time.`) : '');
  } else if (tab === 'tools') {
    const book = Object.values(result.lines).filter((l) => l.from === 'book');
    out.replaceChildren(table(['Tool', 'used', 'in 8 of 10 runs', 'worn by cutting alone', 'broken', 'cost', 'waited for it'], r.tools.map((t) => [t.name, num(t.used.mean), `${num(t.used.low)} to ${num(t.used.high)}`, num(t.worn), num(t.broke), num(t.cost), `${num(t.waits_h)} h`])),
      h('p', { class: 'hl-note' }, 'More tools are used than are worn out: they are changed before the end of their life, each machine has its own, and some break early.'), book.length ? h('p', { class: 'hl-note hl-warn' }, `The life of ${book.map((l) => `${l.tool} in ${known.materials[l.material] || l.material}`).join(', ')} comes from a table. Put in tools that you wore out (Tools, at the right) to make it yours: it can differ by a factor of two and more.`) : '');
  } else if (tab === 'changes') {
    const base = result.changes[0];
    out.replaceChildren(result.changes.length ? table(['One thing changed', 'ready', 'sooner', 'tools', 'tool cost', 'broken', 'parts lost'], result.changes.map((c, n) => [c.what, c.finished < 1 ? 'not ready' : days(c.days), n ? (c.finished < 1 || base.finished < 1 ? '' : !c.sure ? 'within chance' : `${c.sooner > 0 ? '' : '−'}${num(Math.abs(c.sooner))} days`) : '', num(c.tools), num(c.cost), num(c.broke), num(c.scrap)])) : h('p', {}, 'Nothing to change.'), h('p', { class: 'hl-note' }, 'Sooner is the mean over runs that have the same chances. Within chance: these runs cannot tell the difference from luck; more runs can.'));
  } else {
    out.replaceChildren(legend(), h('p', { class: 'hl-note' }, 'One run. Turn the wheel to zoom, drag to move, click to see that moment in the plan above.'), h('div', { class: 'hl-gantt' }, h('canvas', { id: 'hl-chart', tabindex: 0, role: 'img', 'aria-label': 'What each machine does over the time of one run' }), h('b', { id: 'hl-cursor' }))); chart();
  }
}
const LEFT = 118, HIGH = 13;
function chart() {
  const canvas = $('hl-chart'); if (!canvas || !spans) return;
  const list = result.plan.machines.flatMap((m) => Array.from({ length: m.count }, (_, n) => labelOf(m, n))), wide = canvas.parentElement.clientWidth, tall = list.length * HIGH + 20, dpr = devicePixelRatio || 1;
  canvas.width = wide * dpr; canvas.height = tall * dpr; canvas.style.height = `${tall}px`; const c = canvas.getContext('2d'); c.scale(dpr, dpr); c.font = '10px sans-serif'; c.textBaseline = 'middle';
  const x = (t) => LEFT + (t - view[0]) / (view[1] - view[0]) * (wide - LEFT), step = [3600, 4 * 3600, DAY, 2 * DAY, 7 * DAY, 28 * DAY].find((d) => (view[1] - view[0]) / d < wide / 90) || 28 * DAY;
  for (let t = Math.ceil(view[0] / step) * step; t < view[1]; t += step) { c.fillStyle = COLOR.line; c.fillRect(x(t), 0, 1, tall - 18); c.fillStyle = COLOR.muted; c.fillText(step < DAY ? when(t).split(',')[0] : `day ${Math.round(t / DAY)}`, x(t) + 3, tall - 9); }
  list.forEach((m, n) => { c.fillStyle = COLOR.muted; c.fillText(m, 0, n * HIGH + HIGH / 2, LEFT - 8); 
    // a column has the colour of what took most of its time: many short spells do not blend into one colour that means nothing
    const cols = new Map(), dx = (view[1] - view[0]) / (wide - LEFT);
    for (const [a, b, state] of spans.get(m) || []) { if (b < view[0] || a > view[1]) continue; const k = KIND[state], from_ = Math.max(0, (a - view[0]) / dx), to = Math.min(wide - LEFT, (b - view[0]) / dx);
      for (let q = Math.floor(from_); q < to; q += 1) { let col = cols.get(q); if (!col) cols.set(q, col = {}); col[k] = (col[k] || 0) + Math.min(to, q + 1) - Math.max(from_, q); } }
    for (const [q, col] of cols) { const [k, share] = Object.entries(col).reduce((x, y) => (y[1] > x[1] ? y : x)); if (share < 0.2) continue; c.fillStyle = COLOR[k]; c.fillRect(LEFT + q, n * HIGH + 1, 1, HIGH - 3); }
  });
  const spot = (e) => { const r = canvas.getBoundingClientRect(); return [view[0] + (e.clientX - r.left - LEFT) / (wide - LEFT) * (view[1] - view[0]), list[Math.floor((e.clientY - r.top) / HIGH)]]; };
  const all = Number($('hl-time').max); let from = null;
  const set = (a, b) => { const w = Math.min(all, Math.max(600, b - a)); a = Math.min(Math.max(0, a), all - w); view = [a, a + w]; chart(); };
  canvas.onwheel = (e) => { e.preventDefault(); const [t] = spot(e), f = e.deltaY > 0 ? 1.25 : 0.8; set(t - (t - view[0]) * f, t + (view[1] - t) * f); };
  canvas.onpointerdown = (e) => { from = [e.clientX, ...view, false]; canvas.setPointerCapture(e.pointerId); };
  canvas.onpointermove = (e) => { if (from) { const d = e.clientX - from[0]; if (Math.abs(d) > 3) from[3] = true; if (from[3]) { const w = (from[2] - from[1]) * d / (wide - LEFT), keepFrom = from; set(from[1] - w, from[2] - w); $('hl-chart').onpointermove && (from = keepFrom); } return; } const [t, m] = spot(e), now = m && t >= 0 && at(m, t); if (m && t >= view[0]) say(e, `${m}, ${when(t)}: ${now ? `${SAID[now[2]]} ${now[3]}` : 'no work'}`); else $('hl-tip').hidden = true; };
  canvas.onpointerup = (e) => { if (from && !from[3]) { time = Math.min(all, Math.max(0, spot(e)[0])); paint(); } from = null; }; canvas.onpointerleave = () => { $('hl-tip').hidden = true; };
  canvas.onkeydown = (e) => { const w = view[1] - view[0], to = { ArrowLeft: [-0.1, -0.1], ArrowRight: [0.1, 0.1], '+': [0.1, -0.1], '-': [-0.1, 0.1] }[e.key]; if (to) { e.preventDefault(); set(view[0] + to[0] * w, view[1] + to[1] * w); } };
  cursor();
}
function cursor() { const mark = $('hl-cursor'), canvas = $('hl-chart'); if (!mark || !canvas) return; const f = (time - view[0]) / (view[1] - view[0]); mark.hidden = f < 0 || f > 1; mark.style.left = `${LEFT + f * (canvas.clientWidth - LEFT)}px`; }

// -- doing ------------------------------------------------------------------------------------------------------------------------------------------------------------------
async function estimate() {
  const { id } = await ask({ do: 'start', hall: doc }); const sent = JSON.stringify(doc);
  job = { id, state: 'working', what: 'reading the hall', share: 0 }; bar();
  while (job.state === 'working') { await new Promise((done) => setTimeout(done, 400)); job = await ask({ do: 'status', id }); bar(); }
  if (job.state === 'done') { result = job.result; delete job.result; stale = JSON.stringify(doc) !== sent; ready(); }
  else if (job.state === 'failed') { toast(job.error, true); }
  draw();
}
async function save(as) {
  let to = as ? '' : name; if (!to) { to = (await askText({ title: 'Save the hall', label: `Its name (kept in ${known.folder})`, value: name || doc.name || 'My hall', ok: 'Save' }) || '').trim(); if (!to) return; }
  let done = await ask({ do: 'save', name: to, hall: doc, over: to === name });
  if (done.exists) { if (!await askSure(`There is a hall ${to} already.\nWrite over it?`)) return; done = await ask({ do: 'save', name: to, hall: doc, over: true }); }
  name = to; dirty = false; known = await ask({ do: 'list' }); bar(); toast(`Saved: ${done.saved}`);
}
const leave = async () => !doc || !dirty || askSure('The hall has changes that are not saved.\nDiscard them?');
const EMPTY = { name: 'My hall', shifts: { early: { days: ['mon', 'tue', 'wed', 'thu', 'fri'], from: '6:00', to: '14:00' } }, people: [{ name: 'operators', count: 2, shifts: ['early'] }], machines: [{ name: 'machine 1', kind: 'mill', count: 2, at: [2, 3], people: 'operators', load: 60 }], programs: [], tools: [], products: [] };

async function enter() { if (!known) { known = await ask({ do: 'list' }); draw(); } else if (doc) { floor(); if (tab === 'time') chart(); } }
$('hl-pick').onchange = trying(async () => { const to = $('hl-pick').value; if (to && await leave()) show((await ask({ do: 'open', name: to })).hall, to); else bar(); });
for (const [id, which] of [['hl-ready', 'shop'], ['hl-ready2', 'shop'], ['hl-heavy', 'heavy'], ['hl-heavy2', 'heavy']]) $(id).onclick = trying(async () => { if (await leave()) show((await ask({ do: 'ready', which })).hall, ''); });
for (const id of ['hl-new', 'hl-new2']) $(id).onclick = trying(async () => { if (await leave()) show(JSON.parse(JSON.stringify(EMPTY)), ''); });
$('hl-save').onclick = trying(() => save(false)); $('hl-saveas').onclick = trying(() => save(true)); $('hl-run').onclick = trying(estimate); $('hl-stop').onclick = trying(() => ask({ do: 'stop', id: job.id }));
$('hl-undo').onclick = () => back(past, ahead); $('hl-redo').onclick = () => back(ahead, past);
$('hl-csv').onclick = trying(async () => { const { text } = await ask({ do: 'csv', id: job.id }), url = URL.createObjectURL(new Blob([text], { type: 'text/csv' })); h('a', { href: url, download: `${(name || doc.name || 'hall').replace(/[^\w.-]+/g, '-')}.csv` }).click(); setTimeout(() => URL.revokeObjectURL(url), 10000); });
$('hl-floor').onpointerdown = grab; $('hl-floor').onpointermove = pull; $('hl-floor').onpointerup = drop; $('hl-floor').onpointerleave = () => { $('hl-tip').hidden = true; };
$('hl-floor').onkeydown = (e) => { const g = e.target.closest('.hl-machine'); if (g && (e.key === 'Enter' || e.key === ' ')) { e.preventDefault(); pick = ['machines', Number(g.dataset.n)]; draw(); } };
$('hl-play').onclick = play; $('hl-time').oninput = () => { time = Number($('hl-time').value); paint(); };
document.addEventListener('keydown', (e) => { if (!active() || e.target.matches('input, textarea, select') || !(e.ctrlKey || e.metaKey) || e.key.toLowerCase() !== 'z') return; e.preventDefault(); e.stopImmediatePropagation(); if (e.shiftKey) back(ahead, past); else back(past, ahead); }, true);
new ResizeObserver(() => { if (active() && doc) { floor(); if (tab === 'time') chart(); } }).observe($('hl-floor'));
new MutationObserver(() => { if (active()) trying(enter)(); }).observe($('ws-hall'), { attributes: true, attributeFilter: ['class'] });
on('theme', () => { if (doc) draw(); });
if (active()) trying(enter)();
