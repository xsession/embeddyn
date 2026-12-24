// The properties of a placed part as a form: what its options say in the words of the part (a firmware board: its
// program, its signals on the chip's pins, its serial ports; a circuit, an FMU, a recording…: their few settings).
// The options as text stay below it (inspector.js), for what the form has no field for.
import { dropSignal, refreshPorts } from './ops.js';
import { api, state, toast } from './store.js';

let h, input, render;                             // the inspector's own (inspector.js hands them over)
export const useTools = (tools) => ({ h, input, render } = tools);

// Which folds and signals stand open, by part: the panel is drawn again after each change.
const open = new Map();
const opened = (node, key) => open.get(`${node.id}|${key}`);
export function fold(node, key, title, content, { wide = true, hint = '', count = '', start = false } = {}) {
  const box = h('details', { class: `nf-fold ${wide ? '' : 'nf-inner'}`, open: Boolean(opened(node, key) ?? start) },
    h('summary', { title: hint }, title, count === '' ? '' : h('small', {}, ` ${count}`)));
  const fill = () => { if (box.open && box.children.length === 1) box.append(...[content()].flat().filter(Boolean)); };
  box.addEventListener('toggle', () => { open.set(`${node.id}|${key}`, box.open); fill(); });
  fill();
  return box;
}

const line = (label, control, hint = '') => h('label', { class: 'nf-line', title: hint }, h('span', {}, label), control);
const note = (text, level = '') => h('div', { class: `note ${level && `nf-${level}`}`, role: level === 'error' ? 'alert' : undefined }, text);
const body = (node, more = {}) => ({ spec: node.spec, root: state.graph.root, node: node.id, ...more });

let devices = null;                               // the chips there are models of, asked for once
const deviceDrafts = new Map();                   // the device being put on a bus, by part

/** The part with other options: its pins are asked for again; refused ones leave it as it was. */
async function put(node, options) {
  const before = node.spec.options, wires = state.graph.wires.length, had = node.ports.map((p) => p.signal);
  node.spec.options = options;
  try { await refreshPorts(node); } catch (error) { node.spec.options = before; throw error; }
  const now = new Set(node.ports.map((p) => p.signal));
  for (const name of had) if (name && !now.has(name)) dropSignal(name);
  return wires - state.graph.wires.length;
}

function choice(value, options, onchange, attrs = {}) {
  const known = options.some(([v]) => String(v) === String(value ?? ''));
  const s = h('select', attrs, known ? [] : h('option', { value: value ?? '', selected: true }, value ? `${value}` : '— choose —'),
    options.map(([v, t]) => h('option', { value: v, selected: String(v) === String(value ?? '') }, t)));
  s.addEventListener('change', () => onchange(s.value));
  return s;
}

// -- a firmware part ----------------------------------------------------------------------------------------------

const kilo = (bytes) => (bytes < 1024 ? `${bytes} B` : bytes < 1048576 ? `${Math.round(bytes / 1024)} KB` : `${(bytes / 1048576).toFixed(1)} MB`);
let shown = null;
const drafts = new Map();                         // the signal being added, by part

export function firmwareForm(node, demo, about) {
  // drawn again after a change: the last picture stays until the new one is there, so nothing jumps
  const last = shown?.id === node.id ? [...shown.holder.childNodes] : [];
  const holder = h('div', { class: 'nf' }, last.length ? last : h('div', { class: 'note' }, 'Reading the board…'));
  shown = { id: node.id, holder };
  api('nodeform/look', body(node)).then((seen) => holder.replaceChildren(...firmwareParts(node, seen, demo, about)))
    .catch((error) => holder.replaceChildren(note(/not found/i.test(error.message)
      ? 'The Lab\'s program is older than this page: restart the Lab for the form. Until then, the options are below as text.' : error.message, 'error')));
  return holder;
}

function firmwareParts(node, seen, demo, about) {
  const options = node.spec.options, rows = seen.rows.map((r, key) => ({ ...r, key }));
  const consoles = (options.uarts || []).map((u, key) => ({ key, name: u.name, peripheral: String(u.peripheral || '').replace('sysbus.', '') }));
  const say = (part) => seen.findings.filter((f) => (part ? f.part === part : !f.part)).map((f) => note(f.message, f.level));
  const send = async (more, done) => {
    try {
      const { options: next } = await api('nodeform/apply', body(node, more));
      const lost = await put(node, next);
      if (done || lost) toast(`${done || 'Changed'}${lost ? `, with ${lost} wire${lost > 1 ? 's' : ''}` : ''}. Ctrl+Z brings it back`);
      render();
      return true;
    } catch (error) { toast(error.message, true); return false; }
  };

  // the program
  const f = seen.firmware;
  const run = async (path) => {
    try {
      const made = await api('nodeform/firmware', body(node, { firmware: path }));
      await put(node, made.options);
      if (made.lost.length) toast(`The new program has no variable for: ${made.lost.join(', ')}. Choose another under Signals`, true);
      else if (made.moved.length) toast(`${made.moved.length} signal${made.moved.length > 1 ? 's' : ''} moved to where the new program keeps the variable`);
    } catch (error) { toast(error.message, true); }
    render();
  };
  const box = input(options.firmware || '', run, 'text', { id: 'nf-firmware', 'aria-label': 'Firmware file', 'data-browse': 'file', 'data-base': 'project', 'data-ext': '.elf,.hex,.bin,.uf2,.axf,.out,.cof' });
  box.placeholder = demo || f.own ? 'demo firmware' : '/path/to/firmware.elf';
  const isDemo = f.own || Boolean(demo) && options.firmware === demo;
  const out = [
    ...say(''), h('h4', {}, 'Firmware'), box,
    f.exists ? h('div', { class: 'nf-chips' }, isDemo ? h('span', { class: 'nf-chip good' }, 'demo program') : null, h('span', { class: 'nf-chip' }, f.kind), f.cpu ? h('span', { class: `nf-chip ${f.wrong ? 'bad' : ''}` }, f.cpu) : null,
      h('span', { class: 'nf-chip' }, kilo(f.size)), f.variables ? h('span', { class: 'nf-chip', title: 'Global variables that can be signals' }, `${f.variables} variables`) : null,
      h('span', { class: 'nf-chip', title: 'When the file was last built' }, new Date(f.changed * 1000).toLocaleString([], { dateStyle: 'medium', timeStyle: 'short' }))) : f.path ? null : note('No program chosen yet: the board runs nothing until it has one.', 'warning'),
    ...say('firmware'),
    !isDemo && (demo || f.own) ? h('div', { class: 'btn-row' }, h('button', { title: 'Run the board\'s demo firmware again', onclick: () => run(demo) }, 'Demo')) : null,
    about ? note(about) : null,
  ];

  // its signals
  const wiresOf = (signal) => state.graph.wires.filter((w) => w.source.node === node.id && w.source.port === signal || w.target.node === node.id && w.target.port === signal).length;
  const change = async (row, more) => {
    if (more.place && row.place && row.label.includes(`(${row.place})`)) more = { label: row.label.replace(`(${row.place})`, `(${more.place})`), ...more };
    if (!await send({ rows: rows.map((r) => (r === row ? { ...r, ...more } : r)) })) render();      // refused: what counts stands there again
  };
  const details = (row) => [
    line('Label', input(row.label, (v) => change(row, { label: v }), 'text', { placeholder: row.name }), 'What the pin is called on the schematic'),
    ...(row.what ? signalFields(seen, row, (more) => change(row, more), false) : row.of ? [note(`What ${row.of} measures: wire a part, a slider or a constant to it, and the firmware reads that from the chip.`)] : [note('The form has no fields for this kind of signal: change it in the text (YAML) below.')]),
    h('div', { class: 'nf-foot' }, h('small', { title: 'Its name in the project: wires, instruments and rules use it' }, h('code', {}, row.signal), ` · ${wiresOf(row.signal)} wire${wiresOf(row.signal) === 1 ? '' : 's'}`),
      row.of ? null : h('button', { class: 'danger', onclick: () => send({ rows: rows.filter((r) => r !== row) }, `${row.label || row.name} removed`) }, 'Remove'))];
  const filed = (seen.file?.rows || []).map((r) => ({ ...r, fixed: true })), all = [...rows, ...filed];
  out.push(h('h4', {}, `Signals (${all.length})`));
  if (!all.length && !seen.file) out.push(note('Nothing of this firmware is on the schematic yet. A signal is a pin, an analog input or a variable of it.'));
  if (seen.file) {
    out.push(note(seen.file.exists ? h('span', {}, `${rows.length ? `${filed.length} of them are` : 'They are'} in the file `, h('code', { title: seen.file.path }, seen.file.path.split(/[\\/]/).pop()), '. ',
      h('button', { class: 'link', title: 'Copies them into this part, to be changed here. The file stays as it is', onclick: async () => {
        try { await put(node, (await api('nodeform/detach', body(node))).options); toast('The signals are the part\'s own now. The file is unchanged'); render(); } catch (error) { toast(error.message, true); }
      } }, 'Change them here')) : `No such file: ${seen.file.path}`, seen.file.exists ? '' : 'error'));
  }
  const add = adder(node, seen, (row) => send({ rows: [...rows, row] }, `${row.name} added`));
  const list = signalList(node, seen, all, { details, wiresOf });
  if (seen.chip?.ports.length) out.push(pinMap(node, seen, all, list.jump, add.start));
  out.push(list.holder, add.holder);
  if (seen.symbols.length) out.push(h('datalist', { id: 'nf-symbols' }, seen.symbols.map((s) => h('option', { value: s.name }, `0x${s.address.toString(16)} · ${s.size} B`))));
  if (seen.chip) out.push(h('datalist', { id: 'nf-adc' }, seen.chip.adc.map((a) => h('option', { value: `${a} 0` }))));

  out.push(...communication(node, seen, consoles, send));

  // what else the board carries, and how it is emulated
  for (const [key, title, fields] of EXTRAS.filter(([k]) => k !== 'spi')) {
    const list = options[key];
    if (Array.isArray(list) && list.length) out.push(h('h4', {}, title), ...list.map((item, k) => h('div', { class: 'nf-card' }, fold(node, `${key}:${k}`, h('b', {}, item.label || item.name || item.device || title), () => settings(node, item, fields), { wide: false }))));
  }
  if (options.fpga) out.push(h('h4', {}, 'FPGA'), ...settings(node, options.fpga, [['design', 'Design', 'file', 'The design that runs beside the processor', '.json']]));
  out.push(fold(node, 'emulation', 'Emulation', () => [
    options.emulation ? note('This part comes from the emulation assigner: "Edit the emulation" changes it for every project, here only this one part.') : null,
    seen.chip ? line('Chip', h('span', {}, seen.chip.name)) : null,
    ...settings(node, options, EMULATION.filter(([key]) => (key !== 'port' && key !== 'host') || !options.launch)),
    ...table(node, 'variables', 'Values for the script', 'quantum: how finely Renode divides time, in seconds. Smaller follows fast pins more exactly and runs slower.'),
  ], { hint: 'The Renode script, its time limits and values' }));
  return out.filter(Boolean);
}

const MANY = 12;                                  // from here on: a search, filters, and groups that start closed
const views = new Map();                          // what is searched and shown, by part
const viewOf = (node) => { if (!views.has(node.id)) views.set(node.id, { q: '', show: 'all', by: 'port' }); return views.get(node.id); };
const natural = new Intl.Collator('en', { numeric: true, sensitivity: 'base' }).compare;
const arrow = (into) => h('span', { class: `nf-dir ${into ? 'in' : 'out'}`, title: into ? 'Into the chip' : 'Out of the chip' }, into ? '→' : '←');

/** The signals, a line each, in groups; many of them with a search and filters. */
function signalList(node, seen, all, { details, wiresOf }) {
  const holder = h('div', { class: 'nf-list' }), groups = h('div', {}), many = all.length > MANY, view = viewOf(node);
  if (!many) Object.assign(view, { q: '', show: 'all' });
  const portOf = new Map((seen.chip?.ports || []).flatMap((p) => p.pins.map((_, k) => [`${p.block} ${p.first + k}`, p.title])));
  const kinds = new Map(seen.whats.map((w) => [w.id, w]));
  const wired = new Map(all.map((row) => [row, wiresOf(row.signal)]));
  const problems = (row) => seen.findings.filter((f) => f.part === row.signal);
  const groupOf = (row) => {
    if (view.by === 'kind' && !row.of) return (kinds.get(row.what)?.title || 'other').replace(/ \(.*/, '').replace(/^./, (c) => c.toUpperCase());
    if (row.of) return `Values of ${row.of}`;
    if (row.pins?.length) return `Port ${portOf.get(row.pins[0].join(' ')) || row.pins[0][0]}`;
    return row.what === 'analog_in' ? 'Analog inputs' : row.what ? 'Variables and registers' : 'Other';
  };
  const FILTERS = [['all', 'All', () => true, 'Every signal'], ['in', '→ In', (r) => r.direction === 'input', 'Into the chip'], ['out', '← Out', (r) => r.direction !== 'input', 'Out of the chip'],
    ['loose', 'No wire', (r) => !wired.get(r), 'Signals nothing is wired to'], ['bad', 'Problems', (r) => problems(r).length, 'Signals with a message']];
  const rowOf = (row) => {
    const bad = problems(row), count = wired.get(row), name = row.label || row.name, own = name.replace(` (${row.place})`, '');
    const head = [arrow(row.direction === 'input'), h('code', { title: row.place }, row.place), h('span', { class: 'nf-name', title: `${name} · ${row.signal}` }, own),
      row.fixed ? h('small', { title: 'From the signals file' }, 'file') : null,
      bad.length ? h('span', { class: 'nf-warn', title: bad.map((b) => b.message).join('\n') }, '⚠') : null,
      h('span', { class: `nf-wired ${count ? 'on' : ''}`, title: count ? `${count} wire${count > 1 ? 's' : ''}` : 'No wire' })];
    const key = `s:${row.signal}:${row.direction}`;
    const line = row.fixed ? h('div', { class: 'nf-signal nf-fixed' }, h('div', { class: 'nf-sum' }, head)) : h('div', { class: 'nf-signal' }, fold(node, key, h('span', { class: 'nf-sum' }, head), () => [...bad.map((x) => note(x.message, x.level)), ...details(row)], { wide: false }));
    line.dataset.key = key;
    const box = line.querySelector('details');
    box?.addEventListener('toggle', () => { if (box.open) for (const other of groups.querySelectorAll('.nf-signal > details[open]')) if (other !== box) other.open = false; });   // one at a time
    return line;
  };
  const chips = h('div', { class: 'nf-filter', role: 'group', 'aria-label': 'Which signals' });
  const draw = () => {
    const words = view.q.toLowerCase().split(/\s+/).filter(Boolean);
    const found = all.filter((row) => { const text = `${row.label} ${row.name} ${row.signal} ${row.place} ${row.unit} ${kinds.get(row.what)?.title || ''}`.toLowerCase(); return words.every((w) => text.includes(w)); });
    const only = FILTERS.find(([id]) => id === view.show)[2], rows = found.filter(only);
    chips.replaceChildren(...FILTERS.filter(([id, , test]) => id !== 'bad' || view.show === 'bad' || all.some(test)).map(([id, title, test, hint]) => h('button', { class: view.show === id ? 'on' : '', 'aria-pressed': String(view.show === id), title: hint,
      onclick: () => { view.show = id; draw(); } }, title, h('small', {}, ` ${found.filter(test).length}`))));
    const by = new Map();
    for (const row of rows) { const g = groupOf(row); if (!by.has(g)) by.set(g, []); by.get(g).push(row); }
    const names = [...by.keys()].sort((a, b) => (b.startsWith('Port ') - a.startsWith('Port ')) || natural(a, b));
    for (const list of by.values()) list.sort((a, b) => natural(a.place, b.place));
    if (!rows.length && all.length) return groups.replaceChildren(note('No signal like that.'), h('button', { onclick: () => { Object.assign(view, { q: '', show: 'all' }); if (search) search.value = ''; draw(); } }, 'Show all'));
    if (!many) return groups.replaceChildren(...names.flatMap((g) => by.get(g).map(rowOf)));
    const narrowed = Boolean(words.length || view.show !== 'all');
    groups.replaceChildren(...names.map((g) => {
      const list = by.get(g), into = list.filter((r) => r.direction === 'input').length, bad = list.filter((r) => problems(r).length).length;
      const title = h('span', { class: 'nf-group' }, h('b', {}, g), h('small', {}, `${into ? `→ ${into}` : ''}${into && into < list.length ? '  ' : ''}${into < list.length ? `← ${list.length - into}` : ''}`), bad ? h('span', { class: 'nf-warn', title: `${bad} with a message` }, '⚠') : null);
      return fold(node, `${narrowed ? 'found' : 'g'}:${view.by}:${g}`, title, () => h('div', { class: 'nf-rows' }, list.map(rowOf)), { wide: false, start: narrowed && rows.length <= 40 });
    }));
  };
  let search = null;
  if (many) {
    search = h('input', { type: 'search', id: 'nf-search', value: view.q, placeholder: 'Search: PA5, fan, encoder…', 'aria-label': 'Search the signals', oninput: () => { view.q = search.value; draw(); } });
    const by = choice(view.by, [['port', 'by port'], ['kind', 'by kind']], (v) => { view.by = v; draw(); }, { 'aria-label': 'Group the signals', title: 'How they are grouped' });
    holder.append(h('div', { class: 'nf-tools' }, h('div', { class: 'nf-find' }, search, by), chips));
  }
  holder.append(groups);
  draw();
  const jump = (row) => {
    Object.assign(view, { q: '', show: 'all' });
    if (search) search.value = '';
    for (const key of [...open.keys()]) if (key.startsWith(`${node.id}|s:`)) open.delete(key);                  // the one that stood open closes
    open.set(`${node.id}|g:${view.by}:${groupOf(row)}`, true);
    if (!row.fixed) open.set(`${node.id}|s:${row.signal}:${row.direction}`, true);
    draw();
    const line = [...groups.querySelectorAll('.nf-signal')].find((x) => x.dataset.key === `s:${row.signal}:${row.direction}`);
    line?.scrollIntoView({ block: 'center' });
    line?.classList.add('nf-flash');
  };
  return { holder, jump };
}

/** The chip's ports as a grid: which pins are signals, which way, and which are not used. */
function pinMap(node, seen, all, jump, start) {
  const at = new Map();
  for (const row of all) for (const pin of row.pins || []) { const key = pin.join(' '); if (!at.has(key)) at.set(key, []); at.get(key).push(row); }
  const used = (p) => p.pins.filter((_, k) => at.has(`${p.block} ${p.first + k}`)).length;
  const ports = seen.chip.ports, total = ports.reduce((n, p) => n + used(p), 0);
  const strip = (p) => h('div', { class: 'nf-port' }, h('b', { title: `${p.block}: ${used(p)} of ${p.pins.length} pins are signals` }, p.title), h('div', { class: 'nf-pins' }, p.pins.map((name, k) => {
    const rows = at.get(`${p.block} ${p.first + k}`) || [], into = rows.some((r) => r.direction === 'input'), out = rows.some((r) => r.direction !== 'input');
    const bad = rows.some((r) => seen.findings.some((f) => f.part === r.signal)), says = rows.length ? `${name}: ${rows.map((r) => r.label || r.name).join(', ')}` : `${name}: not a signal. Click to add it`;
    return h('button', { class: `nf-pin ${into ? 'in' : ''} ${out ? 'out' : ''} ${bad ? 'bad' : ''}`, title: says, 'aria-label': says, tabindex: rows.length ? undefined : -1, onclick: () => (rows.length ? jump(rows[0]) : start(name)) }, String(p.first % 32 + k));
  })));
  return fold(node, 'map', 'Pin map', () => {
    const busy = ports.filter(used), idle = ports.filter((p) => !used(p));
    return h('div', { class: 'nf-map' }, busy.map(strip), idle.length ? fold(node, 'map:idle', `${busy.length ? 'Ports without a signal' : 'Ports'}: ${idle.map((p) => p.title).join(', ')}`, () => idle.map(strip), { wide: false }) : null,
      h('div', { class: 'nf-key' }, h('i', { class: 'nf-pin in' }), ' in ', h('i', { class: 'nf-pin out' }), ' out ', h('i', { class: 'nf-pin' }), ' not a signal (click to add)'));
  }, { wide: false, start: all.length > MANY, count: `${total} pin${total === 1 ? '' : 's'} used`, hint: 'The ports of the chip. Which pins its package brings out is not known here' });
}

/** Every way the board talks, in one list: serial ports, CAN, devices on I2C and SPI; below it what can be added. */
function communication(node, seen, consoles, send) {
  const options = node.spec.options, chip = seen.chip || { uart: [], can: [], spi: [], i2c: [] };
  const attached = (options.attached || []).filter((a) => a.kind === 'chip'), cans = [options.can, ...(options.can_more || [])].filter((c) => c && typeof c === 'object' && Object.keys(c).length);
  const kindOf = (bus) => (chip.i2c.includes(bus) ? 'I2C' : 'SPI');
  const ends = (test) => state.graph.wires.filter((w) => (w.source.node === node.id && test(w.source.port)) || (w.target.node === node.id && test(w.target.port)))
    .map((w) => state.graph.nodes.find((n) => n.id === (w.source.node === node.id ? w.target.node : w.source.node))?.label).filter(Boolean);
  const attach = async (more, done, leaves = []) => {        // leaves: topics it goes off; a bus nobody else is on goes too
    const nodes = state.graph.nodes, mine = new Set(leaves);
    const kept = (n) => n.kind !== 'bus' || !mine.has(n.topic) || state.graph.wires.some((w) => (w.source.node === n.id && w.target.node !== node.id) || (w.target.node === n.id && w.source.node !== node.id));
    try {
      const made = await api('nodeform/attach', body(node, more));
      for (const [name, signal] of Object.entries(made.signals)) state.graph.signals[name] ??= signal;     // a sensor starts at a sensible value, not at 0
      state.graph.nodes = nodes.filter(kept);
      const lost = await put(node, made.options);
      toast(`${done}${lost > 0 ? `, with ${lost} wire${lost > 1 ? 's' : ''}` : ''}. Ctrl+Z takes it back`);
      render();
      return true;
    } catch (error) { state.graph.nodes = nodes; toast(error.message.replace(/^\w+Error: /, ''), true); return false; }
  };
  const row = (kind, key, name, place, to, content, idle = 'Nothing is connected to it') => h('div', { class: 'nf-signal' }, fold(node, `c:${key}`, h('span', { class: 'nf-sum' }, h('span', { class: `nf-proto ${kind.toLowerCase()}` }, kind), h('span', { class: 'nf-name', title: name }, name), h('code', { title: place }, place),
    h('span', { class: `nf-wired ${to.length ? 'on' : ''}`, title: to.length ? `Connected to ${[...new Set(to)].join(', ')}` : idle })), () => [to.length ? line('Connected to', h('span', {}, [...new Set(to)].join(', '))) : null, ...content()], { wide: false }));
  const remove = (label, work) => h('button', { class: 'danger', onclick: work }, label);

  const rows = consoles.map((c) => row('UART', `u:${c.name}`, c.name, c.peripheral, ends((p) => p === `uart:${c.name}`), () => {
    const set = (v) => send({ consoles: consoles.map((x) => (x === c ? { ...x, peripheral: v } : x)) });
    return [line('Port', chip.uart.length ? choice(c.peripheral, chip.uart.map((u) => [u, u]), set) : input(c.peripheral, set, 'text', { placeholder: 'usart2' }), 'The serial port of the chip. What the firmware prints there comes out on this pin: wire a Serial monitor to it'),
      h('div', { class: 'nf-foot' }, h('small', {}, h('code', {}, options.uarts[c.key].signal || `uart.${c.name}`)), remove('Remove', () => send({ consoles: consoles.filter((x) => x !== c) }, `${c.name} removed`)))];
  }));
  const topicOf = (bus, withIt, empty) => (key, label, hint) => line(label, input([].concat(bus[key] || []).join(', '), async (v) => {
    const topics = v.split(',').map((x) => x.trim()).filter(Boolean), next = { ...bus };
    if (!topics.length) delete next[key]; else next[key] = topics.length === 1 || key === 'publish' ? topics[0] : topics;
    try { await put(node, withIt(next)); } catch (error) { toast(error.message, true); }
    render();
  }, 'text', { placeholder: empty }), hint);
  const lines = options.serial || [], onLine = (s) => [s.publish, ...[].concat(s.subscribe || [])].filter((t, at, all) => t && all.indexOf(t) === at);
  lines.forEach((s, k) => {
    const withIt = (next) => ({ ...options, serial: lines.map((x, at) => (at === k ? next : x)) }), topic = topicOf(s, withIt, 'no line'), baud = s.baud || 115200;
    const others = state.graph.nodes.filter((n) => n.id !== node.id).flatMap((n) => (n.spec?.options?.serial || []).filter((o) => onLine(o).some((t) => onLine(s).includes(t))).map((o) => ({ label: n.label || n.id, baud: o.baud || 115200 })));
    const wrong = others.filter((o) => o.baud !== baud);
    rows.push(row('UART', `l:${s.port}`, onLine(s).map((t) => `line ${t}`).join(', ') || 'no line', s.port, others.map((o) => o.label), () => [
      wrong.length ? note(`${wrong.map((o) => `${o.label} is set to ${o.baud} bit/s`).join(', ')}, this one to ${baud}. On real wires they would not understand each other.`, 'warning') : null,
      others.length ? null : note('No other board is on this line yet. Select the other board, and link one of its ports: the same line name joins them.'),
      topic('publish', 'Sends on', 'The line its TX goes to. Every board that listens to it gets the bytes on its RX: TX and RX are crossed for you'), topic('subscribe', 'Listens to', 'The lines its RX hears, with commas'),
      line('Speed', input(baud, async (v) => { try { await put(node, withIt({ ...s, baud: Math.round(Number(v)) || 115200 })); } catch (error) { toast(error.message, true); } render(); }, 'number', { min: 50, step: 1 }), 'Bits per second, as the firmware sets it: how fast the bytes come in. It cannot be read from the firmware'),
      h('div', { class: 'nf-foot' }, h('small', {}, `as ${s.name || node.id}`), remove('Remove', () => attach({ remove: { serial: k } }, `${s.port} taken off its line`, onLine(s))))], 'No other board is on this line'));
  });
  cans.forEach((can, k) => {
    const controller = seen.buses?.cans[k]?.controller || can.bus || '';
    const topic = topicOf(can, (next) => (k ? { ...options, can_more: options.can_more.map((c, at) => (at === k - 1 ? next : c)) } : { ...options, can: next }), 'no bus');
    rows.push(row('CAN', `can:${controller || k}`, [can.publish, ...[].concat(can.subscribe || [])].filter((t, at, all) => t && all.indexOf(t) === at).map((t) => `bus ${t}`).join(', ') || 'no bus', controller, ends((p) => p.startsWith(`can${k ? k + 1 : ''}:`)), () => [
      topic('publish', 'Sends on', 'The bus of the project its frames go to. Every part on the same bus hears them'), topic('subscribe', 'Listens to', 'The buses it hears, with commas'),
      h('div', { class: 'nf-foot' }, h('small', {}, `as ${can.name || can.bus}`), remove('Remove', () => attach({ remove: { can: k } }, `${controller || 'CAN'} taken off its bus`, [can.publish, ...[].concat(can.subscribe || [])])))]));
  });
  for (const d of attached) {
    const kind = kindOf(d.bus), to = ends((p) => (node.ports.find((x) => x.name === p)?.name || '').startsWith(`${node.id}.${d.name}_`)), set = (more) => attach({ change: d.name, to: more }, `${d.name} changed`).then((ok) => ok || render());
    rows.push(row(kind, `d:${d.name}`, `${d.name} · ${d.chip}`, `${d.bus} ${d.address || d.cs || ''}`.trim(), to, () => [
      line('On', choice(d.bus, chip[kind.toLowerCase()].map((b) => [b, b]), (v) => set({ bus: v })), 'The bus of the chip it hangs on'),
      kind === 'I2C' ? line('Address', input(d.address, (v) => set({ address: v }), 'text', { placeholder: 'its usual one' }), 'Its I2C address (7 bits)') : line('Chip select', input(d.cs, (v) => set({ cs: v }), 'text', { placeholder: 'PA4' }), 'The pin that selects it, active low'),
      note(`Its values are inputs of the part (${node.ports.filter((p) => p.name.startsWith(`${node.id}.${d.name}_`)).map((p) => p.display || p.name).join(', ') || 'none'}): wire something to them, or they stay as they start.`),
      h('div', { class: 'nf-foot' }, h('small', {}, d.chip), remove('Remove', () => attach({ remove: d.name }, `${d.name} removed`)))], 'Its values stay as they start: nothing is wired to them'));
  }
  (options.spi || []).forEach((d, k) => rows.push(row('SPI', `spi:${k}`, d.label || d.device || 'device', String(d.peripheral || '').replace('sysbus.', ''), ends((p) => p.startsWith(`spi:${String(d.peripheral || 'spi').split('.').pop()}.`)),
    () => settings(node, d, EXTRAS.find(([key]) => key === 'spi')[2]))));

  // what can be added: a serial port and a CAN controller at a click, a device on I2C or SPI with the few things it needs
  const usedPorts = new Set(consoles.map((c) => c.peripheral)), usedCans = new Set((seen.buses?.cans || []).map((c) => c.controller));
  const addPort = (free) => {
    const names = new Set(consoles.map((c) => c.name));
    let name = 'console', k = 2;
    while (names.has(name)) name = `console${k++}`;
    send({ consoles: [...consoles, { key: null, name, peripheral: free }] }, `${name} on ${free} added`);
  };
  const adding = h('div', {});
  const drawDevice = async (focus) => {
    const d = deviceDrafts.get(node.id);
    if (!d) return adding.replaceChildren();
    try { devices ??= (await api('nodeform/devices', {})).devices; } catch (error) { toast(error.message, true); return; }
    const kind = kindOf(d.bus).toLowerCase(), fit = devices.filter((x) => x.buses.includes(kind)), known = fit.find((x) => x.chip.toLowerCase() === d.chip.trim().toLowerCase());
    adding.replaceChildren(h('div', { class: 'nf-card nf-new' }, h('b', {}, `Device on ${d.bus}`),
      line('Chip', input(d.chip, (v) => { d.chip = v.trim(); drawDevice(); }, 'text', { list: 'nf-devices', placeholder: 'BME280, LSM6DSL…', spellcheck: 'false' }), `${fit.length} chips with a model`),
      h('datalist', { id: 'nf-devices' }, fit.map((x) => h('option', { value: x.chip }, x.values.join(', ')))),
      d.chip ? (known ? note(known.values.length ? `Measures ${known.values.join(', ')}.` : 'It has no values to set.') : note(`There is no model of "${d.chip}" for ${kind.toUpperCase()}. Choose one from the list.`, 'warning')) : note(`${fit.length} chips to choose from: type a part number, or what it measures.`),
      line('Name', input(d.name, (v) => { d.name = v.trim(); }, 'text', { placeholder: known ? known.chip.toLowerCase() : 'sensor', spellcheck: 'false' }), 'Letters, digits and _'),
      kind === 'i2c' ? line('Address', input(d.address, (v) => { d.address = v.trim(); }, 'text', { placeholder: known?.address || '0x48' }), 'Empty: its usual one') : line('Chip select', input(d.cs, (v) => { d.cs = v.trim(); }, 'text', { placeholder: 'PA4' }), 'The pin that selects it, active low. Needed when several share the bus'),
      h('div', { class: 'btn-row' }, h('button', { class: 'primary', id: 'nf-device-ok', disabled: !known, onclick: async () => { if (await attach({ add: { kind: 'chip', ...d, chip: known.chip } }, `${known.chip} on ${d.bus} added`)) { deviceDrafts.delete(node.id); render(); } } }, 'Add it'),
        h('button', { onclick: () => { deviceDrafts.delete(node.id); drawDevice(); } }, 'Cancel'))));
    if (focus) { adding.scrollIntoView({ block: 'center' }); adding.querySelector('input').focus(); }
  };
  drawDevice();
  const start = (bus) => { deviceDrafts.set(node.id, { bus, chip: '', name: '', address: '', cs: '' }); drawDevice(true); };
  const choices = [['UART', chip.uart.filter((u) => !usedPorts.has(u)), addPort, (n) => `Show what the firmware prints on ${n}`, 'all in use'],
    ['LINK', chip.uart.filter((u) => !lines.some((s) => s.port === u)), (n) => attach({ add: { kind: 'serial', port: n } }, `${n} is on a serial line of the project`), (n) => `Connect ${n} to another board: put a port of each on the same line`, 'all in use'],
    ['CAN', chip.can.filter((c) => !usedCans.has(c)), (c) => attach({ add: { kind: 'can', controller: c } }, `${c} is on a bus of the project`), (n) => `Put ${n} on a CAN bus of the project`, 'all in use'],
    ['I2C', chip.i2c, start, (n) => `Put a sensor or another chip on ${n}`, ''], ['SPI', chip.spi, start, (n) => `Put a sensor or another chip on ${n}`, '']];
  const board = seen.buses?.board || [];
  return [h('h4', {}, `Communication (${rows.length})`), h('div', { class: 'nf-list' }, rows), rows.length ? null : note('Nothing yet. Add what the board talks to:'),
    board.length ? fold(node, 'board', 'On the board already', () => [note('From the board\'s own script; the firmware reaches them, and they stay as they are.'), ...board.map((d) => h('div', { class: 'nf-signal nf-fixed' }, h('div', { class: 'nf-sum' }, h('span', { class: `nf-proto ${kindOf(d.bus).toLowerCase()}` }, kindOf(d.bus)), h('span', { class: 'nf-name' }, d.name), h('code', {}, `${d.bus}${d.address != null && kindOf(d.bus) === 'I2C' ? ` 0x${d.address.toString(16).toUpperCase()}` : ''}`))))], { wide: false, count: board.length }) : null,
    seen.chip ? h('div', { class: 'nf-add', role: 'group', 'aria-label': 'Add communication' }, choices.map(([kind, names, work, hint, none]) => h('div', { class: 'nf-chips' }, h('span', { class: `nf-proto ${kind.toLowerCase()}` }, kind),
      names.length ? names.map((n) => h('button', { class: 'nf-chip', title: hint(n), onclick: () => work(n) }, `＋ ${n}`)) : h('small', {}, chip[kind === 'LINK' ? 'uart' : kind.toLowerCase()].length ? none : `${seen.chip.name} has no ${kind === 'LINK' ? 'UART' : kind}${kind === 'UART' || kind === 'LINK' ? '' : ' controller'} in the emulation`)))) : note('What the chip has is not known: its Renode script names no platform. Choose the script under Emulation.', 'warning'),
    adding].filter(Boolean);
}

/** What a signal is and where on the chip: the fields for its kind. */
function signalFields(seen, row, set, fresh) {
  const kind = seen.whats.find((w) => w.id === row.what) || {}, where = kind.where;
  const number = (key, label, hint, placeholder = '') => line(label, input(row[key] ?? '', (v) => set({ [key]: v }), 'number', { step: 'any', placeholder }), hint);
  const place = { pin: ['Pin', 'PA5'], pins: ['Pins', row.what === 'hall_in' ? 'PB6, PB7, PB8' : 'PA0, PA1'], analog: ['Input', 'adc1 5'], address: ['Variable', 'its name, or 0x2000…'] }[where];
  return [
    line('What', choice(row.what, seen.whats.filter((w) => fresh || w.direction === row.direction).map((w) => [w.id, w.title]), (v) => set({ what: v, ...(fresh ? { place: '' } : {}) })),
      fresh ? '' : 'Its direction stays: its wires depend on it'),
    line(place[0], input(row.place, (v) => set({ place: v.trim() }), 'text', { placeholder: place[1], list: where === 'address' ? 'nf-symbols' : where === 'analog' ? 'nf-adc' : undefined, spellcheck: 'false' }),
      { pin: 'By its name on the chip: PA5, P0.13, GPIO4', pins: 'By their names on the chip, with commas', analog: 'The converter and its channel, or the pin', address: 'A global variable of the firmware (tm+16: a field of it), or the address of a register' }[where]),
    where === 'address' ? line('Number', choice(row.format || 'uint32', seen.formats.map((x) => [x, x]), (v) => set({ format: v })), 'How the variable is stored') : null,
    ['digital_out', 'digital_in', 'pwm_duty'].includes(row.what) ? line('Active low', h('input', { type: 'checkbox', checked: Boolean(row.invert), onchange: (e) => set({ invert: e.target.checked || undefined }) }), 'On when the pin is low, as with most buttons') : null,
    where === 'address' || where === 'analog' ? number('scale', 'Scale', where === 'analog' ? 'The signal times this is the voltage on the pin' : 'The value times this is the signal', '1') : null,
    where === 'address' || where === 'analog' ? number('offset', 'Offset', 'Added after the scale', '0') : null,
    row.what === 'digital_in' ? number('threshold', 'High from', 'The signal is a 1 from this value on', '0.5') : null,
    row.what === 'pulse_width' ? number('timeout', 'No pulse after [s]', 'Without a pulse for this long the width is 0') : null,
    row.what === 'encoder_in' ? number('index_every', 'Index every', 'Counts from one index pulse to the next; needs a third pin') : null,
    row.what === 'variable_out' ? number('interval', 'Read every [s]', 'Empty: at every step. Reading less often runs faster') : null,
    line('Unit', input(row.unit, (v) => set({ unit: v }), 'text', { placeholder: kind.unit || 'none' })),
  ].filter(Boolean);
}

function adder(node, seen, add) {
  const holder = h('div', {});
  const draw = () => {
    const d = drafts.get(node.id);
    if (!d) {
      holder.replaceChildren(h('div', { class: 'btn-row' }, h('button', { id: 'nf-add', title: 'A pin, an analog input or a variable of the firmware', onclick: () => {
        drafts.set(node.id, { key: null, name: '', what: 'digital_out', place: '', unit: '' }); draw(); holder.querySelector('input').focus();
      } }, '＋ Signal')));
      return;
    }
    holder.replaceChildren(h('div', { class: 'nf-card nf-new' }, h('b', {}, 'New signal'),
      line('Name', input(d.name, (v) => { d.name = v.trim(); }, 'text', { placeholder: 'fan', spellcheck: 'false' }), 'Letters, digits and _; it stays, because wires use it'),
      ...signalFields(seen, d, (more) => { Object.assign(d, more); if ('what' in more) draw(); }, true),
      h('div', { class: 'btn-row' }, h('button', { class: 'primary', id: 'nf-add-ok', onclick: async () => { if (await add({ ...d, direction: undefined })) { drafts.delete(node.id); render(); } } }, 'Add it'),
        h('button', { onclick: () => { drafts.delete(node.id); draw(); } }, 'Cancel'))));
  };
  draw();
  const start = (pin) => {
    drafts.set(node.id, { key: null, name: pin.toLowerCase().replace(/\W+/g, '_'), what: 'digital_out', place: pin, unit: '' });
    draw();
    holder.scrollIntoView({ block: 'center' });
    holder.querySelector('input').select();
  };
  return { holder, start };
}

// -- settings by table: [option, label, kind, hint, more] -----------------------------------------------------------

const BINDINGS = ['bindings', 'Signals file', 'file', 'Which quantities of the model are signals of the project', '.yaml,.yml'];
const STEP = ['max_step', 'Finest step [s]', 'number', 'The model is worked out at least this often. Smaller is more exact and slower. Empty: chosen for you'];
const EMULATION = [
  ['launch', 'Start Renode', 'check', 'On: the Lab starts and stops Renode itself. Off: it connects to one that runs already', false],
  ['host', 'Renode runs on', 'text', 'The computer it runs on', '127.0.0.1'], ['port', 'Port', 'text', 'Its External Control port. Empty: a free one', 'a free one'],
  ['script', 'Script', 'file', 'The Renode script that makes the board', '.resc'], ['machine', 'Machine', 'text', 'What the script calls the board (mach create)'],
  ['bindings', 'Signals file', 'file', 'Signals kept in a file of their own', '.yaml,.yml'], ['log', 'Log file', 'text', 'Where Renode writes its messages'],
  ['startup_timeout', 'Start within [s]', 'number', 'Longer than this and the run is given up', '120'], ['timeout', 'Answer within [s]', 'number', '', '10']];
const EXTRAS = [
  ['displays', 'Displays', [['label', 'Label', 'text', ''], ['period', 'Picture every [s]', 'number', 'How often the screen is read. Less often runs faster', '0.1']]],
  ['speakers', 'Speakers', [['label', 'Label', 'text', ''], ['source', 'Driven by', 'text', 'The output of the chip the speaker hangs on'], ['high_pass', 'High-pass [Hz]', 'number', 'Takes the constant part off, as the coupling capacitor does'], ['wav', 'Record to', 'text', 'A .wav file of what it plays']]],
  ['microphones', 'Microphones', [['label', 'Label', 'text', ''], ['path', 'Sound file', 'file', 'What the microphone hears', '.wav']]],
  ['spi', 'Devices on SPI', [['peripheral', 'Connected to', 'text', 'The slot in the Renode script'], ['device', 'Device', 'text', 'The model of the chip']]]];
/** The other kinds of parts, by what works them out. `model` is the instance's own file. */
export const FORMS = {
  python: { title: 'Calculation', fields: [STEP], folded: true },
  'ngspice-shared': { title: 'Circuit', model: ['Netlist', '.cir,.net,.sp,.spice', 'The SPICE netlist of the circuit'], fields: [BINDINGS, STEP,
    ['save', 'Keep', 'choice', 'Everything is slower, but every node can be looked at afterwards', [['bound', 'the signals only'], ['all', 'every node']]]], tables: [['spice_options', 'SPICE options', 'As in a .options line: reltol, method…']] },
  fmu: { title: 'FMU', model: ['File', '.fmu', 'The exported model'], fields: [STEP], tables: [['parameters', 'Parameters', 'Values of the FMU\'s own parameters'], ['inputs', 'Inputs: variable → signal', ''], ['outputs', 'Outputs: variable → signal', '']] },
  replay: { title: 'Recording', model: ['File', '.csv', 'A table with a column of times and one for each quantity'], fields: [['time_column', 'Time column', 'text', 'The name of the column with the seconds', 'time'],
    ['interpolation', 'Between two rows', 'choice', '', [['previous', 'hold the last value'], ['linear', 'draw a straight line']]]], tables: [['columns', 'Columns: name in the file → signal', '']] },
  webots: { title: 'Webots world', model: ['World', '.wbt', 'The world file'], fields: [BINDINGS, ['headless', 'Without a window', 'check', 'Faster; off to watch it in Webots', true], ['launch', 'Start Webots', 'check', '', true], ['port', 'Port', 'number', '', '8765']] },
  mujoco: { title: 'MuJoCo model', model: ['Model', '.xml,.mjcf', 'The MJCF model'], fields: [['timestep', 'Time step [s]', 'number', 'Empty: the one in the model']], tables: [['initial', 'Joints at the start', '']] },
};

function settings(node, target, fields) {
  const set = async (key, value) => {
    const before = target[key];
    if (value === '' || value === null || value === undefined) delete target[key]; else target[key] = value;
    try { await refreshPorts(node); } catch (error) { if (before === undefined) delete target[key]; else target[key] = before; toast(error.message, true); }
    render();
  };
  return fields.map(([key, label, kind, hint, more]) => {
    const value = target[key];
    if (kind === 'check') return line(label, h('input', { type: 'checkbox', checked: Boolean(value ?? more), onchange: (e) => set(key, e.target.checked) }), hint);
    if (kind === 'choice') return line(label, choice(value ?? more[0][0], more, (v) => set(key, v)), hint);
    if (kind === 'file') return h('div', { class: 'nf-file' }, h('span', { title: hint }, label), input(value, (v) => set(key, v.trim()), 'text', { 'aria-label': label, title: value || hint, 'data-browse': 'file', 'data-base': 'project', 'data-ext': more }));
    return line(label, input(value, (v) => set(key, kind === 'number' ? v : v.trim()), kind, { placeholder: more || '', ...(kind === 'number' ? { step: 'any', min: 0 } : {}) }), hint);
  });
}

/** An option that is a table of names and values. */
function table(node, key, title, hint) {
  const options = node.spec.options, entries = Object.entries(options[key] || {});
  const read = (text) => (text.trim() !== '' && Number.isFinite(Number(text)) && typeof Object.values(options[key] || {})[0] !== 'string' ? Number(text) : text);
  const set = async (work) => {
    const before = options[key], next = { ...before };
    work(next);
    if (Object.keys(next).length) options[key] = next; else delete options[key];
    try { await refreshPorts(node); } catch (error) { if (before) options[key] = before; else delete options[key]; toast(error.message, true); }
    render();
  };
  const name = h('input', { placeholder: 'name', 'aria-label': `${title}: new name` }), value = h('input', { placeholder: 'value', 'aria-label': `${title}: new value` });
  return [h('div', { class: 'nf-sub', title: hint }, title),
    ...entries.map(([k, v]) => (v !== null && typeof v === 'object' ? h('div', { class: 'nf-row' }, h('b', {}, k), h('small', {}, 'see the text (YAML)'))
      : h('div', { class: 'nf-row' }, h('b', { title: k }, k), input(v, (x) => set((o) => { o[k] = read(x); }), 'text', { 'aria-label': k }), h('button', { title: `Remove ${k}`, 'aria-label': `Remove ${k}`, onclick: () => set((o) => { delete o[k]; }) }, '✕')))),
    h('div', { class: 'nf-row' }, name, value, h('button', { title: 'Add this value', 'aria-label': 'Add this value', onclick: () => {
      const k = name.value.trim();
      if (!k || k in (options[key] || {})) return toast(k ? `${k} is there already` : 'It needs a name', true);
      set((o) => { o[k] = read(value.value); });
    } }, '＋')), hint ? note(hint) : null].filter(Boolean);
}

/** The form of a part that is not firmware, or null for one without settings of its own. */
export function modelForm(node) {
  const form = FORMS[node.spec.options.backend];
  if (!form) return null;
  const content = () => [
    form.model ? h('div', { class: 'nf-file' }, h('span', { title: form.model[2] }, form.model[0]), input(node.spec.model || '', async (v) => {
      const before = node.spec.model;
      node.spec.model = v.trim() || undefined;
      try { await refreshPorts(node); } catch (error) { node.spec.model = before; toast(error.message, true); }
      render();
    }, 'text', { 'aria-label': form.model[0], title: node.spec.model || form.model[2], 'data-browse': 'file', 'data-base': 'project', 'data-ext': form.model[1] })) : null,
    ...settings(node, node.spec.options, form.fields), ...(form.tables || []).flatMap((t) => table(node, ...t))].filter(Boolean);
  return h('div', { class: 'nf' }, ...(form.folded ? [fold(node, 'model', form.title, content)] : [h('h4', {}, form.title), ...content()]));
}
