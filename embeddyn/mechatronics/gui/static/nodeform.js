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
export function fold(node, key, title, content, { wide = true, hint = '', count = '' } = {}) {
  const box = h('details', { class: `nf-fold ${wide ? '' : 'nf-inner'}`, open: Boolean(opened(node, key)) },
    h('summary', { title: hint }, title, count === '' ? '' : h('small', {}, ` ${count}`)));
  const fill = () => { if (box.open && box.children.length === 1) box.append(...[content()].flat().filter(Boolean)); };
  box.addEventListener('toggle', () => { open.set(`${node.id}|${key}`, box.open); fill(); });
  fill();
  return box;
}

const line = (label, control, hint = '') => h('label', { class: 'nf-line', title: hint }, h('span', {}, label), control);
const note = (text, level = '') => h('div', { class: `note ${level && `nf-${level}`}`, role: level === 'error' ? 'alert' : undefined }, text);
const body = (node, more = {}) => ({ spec: node.spec, root: state.graph.root, node: node.id, ...more });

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
  const where = (row) => ((row.label || '').includes(row.place) ? null : h('code', {}, row.place));     // "LD2 (PA5)" says it already
  const change = async (row, more) => {
    if (more.place && row.place && row.label.includes(`(${row.place})`)) more = { label: row.label.replace(`(${row.place})`, `(${more.place})`), ...more };
    if (!await send({ rows: rows.map((r) => (r === row ? { ...r, ...more } : r)) })) render();      // refused: what counts stands there again
  };
  const card = (row) => {
    const into = row.direction === 'input', bad = seen.findings.filter((x) => x.part === row.signal);
    const title = [h('span', { class: `nf-dir ${into ? 'in' : 'out'}`, title: into ? 'Into the chip' : 'Out of the chip' }, into ? '→' : '←'), ' ', h('b', {}, row.label || row.name), where(row)];
    return h('div', { class: `nf-card ${bad.length ? 'bad' : ''}` }, fold(node, `s:${row.signal}:${row.direction}`, title, () => [
      line('Label', input(row.label, (v) => change(row, { label: v }), 'text', { placeholder: row.name }), 'What the pin is called on the schematic'),
      ...(row.what ? signalFields(seen, row, (more) => change(row, more), false) : [note('The form has no fields for this kind of signal: change it in the text (YAML) below.')]),
      h('div', { class: 'nf-foot' }, h('small', { title: 'Its name in the project: wires, instruments and rules use it' }, h('code', {}, row.signal), ` · ${wiresOf(row.signal)} wire${wiresOf(row.signal) === 1 ? '' : 's'}`),
        h('button', { class: 'danger', onclick: () => send({ rows: rows.filter((r) => r !== row) }, `${row.label || row.name} removed`) }, 'Remove')),
    ], { wide: false }), ...bad.map((x) => note(x.message, x.level)));
  };
  out.push(h('h4', {}, `Signals (${rows.length + (seen.file?.rows.length || 0)})`));
  if (!rows.length && !seen.file) out.push(note('Nothing of this firmware is on the schematic yet. A signal is a pin, an analog input or a variable of it.'));
  out.push(...rows.map(card));
  if (seen.file) {
    out.push(note(seen.file.exists ? h('span', {}, 'From the file ', h('code', { title: seen.file.path }, seen.file.path.split(/[\\/]/).pop()), ':') : `No such file: ${seen.file.path}`, seen.file.exists ? '' : 'error'),
      ...seen.file.rows.map((row) => h('div', { class: 'nf-card nf-fixed' }, h('span', { class: `nf-dir ${row.direction === 'input' ? 'in' : 'out'}` }, row.direction === 'input' ? '→' : '←'), ' ', h('b', {}, row.label || row.name), where(row))),
      seen.file.exists ? h('div', { class: 'btn-row' }, h('button', { title: 'Copies them into this part, to be changed here. The file stays as it is', onclick: async () => {
        try { await put(node, (await api('nodeform/detach', body(node))).options); toast('The signals are the part\'s own now. The file is unchanged'); render(); } catch (error) { toast(error.message, true); }
      } }, 'Change them here')) : null);
  }
  out.push(adder(node, seen, (row) => send({ rows: [...rows, row] }, `${row.name} added`)));
  if (seen.symbols.length) out.push(h('datalist', { id: 'nf-symbols' }, seen.symbols.map((s) => h('option', { value: s.name }, `0x${s.address.toString(16)} · ${s.size} B`))));
  if (seen.chip) out.push(h('datalist', { id: 'nf-adc' }, seen.chip.adc.map((a) => h('option', { value: `${a} 0` }))));

  // its serial ports
  const ports = (seen.chip?.uart || []).map((u) => [u, u]);
  const port = (value, set) => (ports.length ? choice(value, ports, set, { 'aria-label': 'Serial port of the chip' }) : input(value, set, 'text', { placeholder: 'usart2', 'aria-label': 'Serial port of the chip' }));
  out.push(h('h4', {}, `Serial ports (${consoles.length})`), ...consoles.map((row) => h('div', { class: 'nf-row' }, h('b', { title: 'What is printed there shows in the Console' }, row.name),
    port(row.peripheral, (v) => send({ consoles: consoles.map((c) => (c === row ? { ...c, peripheral: v } : c)) })),
    h('button', { title: `Remove ${row.name}`, 'aria-label': `Remove ${row.name}`, onclick: () => send({ consoles: consoles.filter((c) => c !== row) }, `${row.name} removed`) }, '✕'))),
  h('div', { class: 'btn-row' }, h('button', { id: 'nf-add-console', title: 'What the firmware prints on another serial port', onclick: () => {
    const used = new Set(consoles.map((c) => c.peripheral)), names = new Set(consoles.map((c) => c.name));
    let name = 'console', k = 2;
    while (names.has(name)) name = `console${k++}`;
    const free = ports.map(([u]) => u).find((u) => !used.has(u));
    if (!free) return toast(ports.length ? 'Every serial port of the chip is here already' : 'The chip is not known here: add the port in the text (YAML)', true);
    send({ consoles: [...consoles, { key: null, name, peripheral: free }] }, `${name} on ${free} added`);
  } }, '＋ Serial port')));

  // what else the board carries, and how it is emulated
  for (const [key, title, fields] of EXTRAS) {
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
  return holder;
}

// -- settings by table: [option, label, kind, hint, more] -----------------------------------------------------------

const BINDINGS = ['bindings', 'Signals file', 'file', 'Which quantities of the model are signals of the project', '.yaml,.yml'];
const STEP = ['max_step', 'Finest step [s]', 'number', 'The model is worked out at least this often. Smaller is more exact and slower. Empty: chosen for you'];
const EMULATION = [
  ['launch', 'Start Renode', 'check', 'On: the Lab starts and stops Renode itself. Off: it connects to one that runs already', false],
  ['host', 'Renode runs on', 'text', 'The computer it runs on', '127.0.0.1'], ['port', 'Port', 'text', 'Its External Control port', '21234'],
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
