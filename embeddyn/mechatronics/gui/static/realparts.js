// embeddyn Lab: the Hardware workspace (gui/hardware.py, hil/). What is plugged into this computer, the real parts of the project with
// what they give and take, and arming them: until then the hardware is only read and gets its safe values.
import { api, emit, findNode, formatValue, markDirty, on, state, toast } from './store.js';
import { addPart, dropSignal, refreshPorts } from './ops.js';
import { fitPins } from './inspector.js';
import { extras, initPlaces, place, showWays } from './stations.js';

const $ = (id) => document.getElementById(id);
const h = (tag, attrs = {}, ...children) => {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) if (k.startsWith('on')) node[k] = v; else if (v !== undefined && v !== null && v !== false) node.setAttribute(k, v === true ? '' : v);
  node.append(...children.flat(Infinity).filter((c) => c !== null && c !== undefined && c !== false));
  return node;
};
const KINDS = { board: ['real_board', 'Real board'], chip: ['real_chip', 'Real microcontroller'], serial: ['real_serial', 'Real serial port'], can: ['real_can', 'Real CAN adapter'] };
const MODELS = { RealBoard: 'board', RealChip: 'chip', RealSerial: 'serial', RealCan: 'can' };
const STATES = { disarmed: 'safe', armed: 'armed: the run drives it', tripped: 'stopped', shutdown: 'ended', closed: 'not connected' };

let devices = null, live = { parts: {}, status: '' }, heard = new Map(), listening = '', tables = new Map(), polling = false, shape = '', away = '';

const active = () => $('ws-realparts').classList.contains('active') && !document.hidden;
const kindOf = (node) => (/\.hil\.(real|probe):/.test(node.spec?.model || '') ? MODELS[node.spec.model.split(':')[1]] || '' : '');
const mine = () => (state.graph?.nodes || []).filter((n) => n.kind === 'instance' && kindOf(n));
const given = (node) => ((node.spec.options ||= {}).parameters ||= {});
const running = () => ['starting', 'running', 'paused'].includes(live.status) && live.run === state.session?.session;
const ask = (body) => api('hardware', body).catch((error) => { throw new Error(error.message.replace(/^\w+Error: /, '')); });
const trying = (work) => async () => { try { await work(); } catch (error) { toast(error.message, true); } };

// -- the project --------------------------------------------------------------------------------------------------------------
async function change(node, values) {
  const before = { ...given(node) };
  Object.assign(given(node), values);
  for (const [k, v] of Object.entries(given(node))) if (v === '' || v === null) delete given(node)[k];
  try { const left = await fitPins(node); await refreshPorts(node); left.forEach(dropSignal); } catch (error) { node.spec.options.parameters = before; throw error; }
  tables.delete(node.id);
  markDirty();
  await draw();
}
async function put(kind, values) {
  const n = state.graph.nodes, right = n.length ? Math.max(...n.map((p) => p.x)) + 260 : 120;
  const node = await addPart(KINDS[kind][0], right, 120), g = state.graph;
  if (g.duration_seconds <= 2) { g.duration_seconds = 3600; g.step_seconds = Math.max(g.step_seconds, 0.005); }                // a new project ends after 2 s: nobody arms anything in that time
  await change(node, values);
  $('hw-parts').querySelector(`[data-part="${CSS.escape(node.id)}"]`)?.scrollIntoView({ block: 'nearest' });
}
const clean = (text) => text.replace(/\W+/g, '_').replace(/^(\d)/, '_$1');

// -- what is plugged in ----------------------------------------------------------------------------------------------------------
async function look() {
  devices = null; away = ''; drawDevices();
  try { const where = place(), found = (await ask({ do: 'devices', place: where })).devices; if (where !== place()) return; devices = found; } catch (error) { devices = []; away = error.message; }
  drawDevices();
}
async function listen(address, baud) {
  listening = address; drawDevices();
  try { heard.set(address, await ask({ do: 'listen', address, baud })); } catch (error) { heard.set(address, { hint: error.message, lines: [], numbers: {} }); }
  listening = ''; drawDevices();
  return heard.get(address);
}
function drawDevices() {
  const box = $('hw-devices');
  if (!devices) { box.replaceChildren(h('p', {}, 'Looking…')); return; }
  const open = !!state.graph;
  box.replaceChildren(...devices.map((d) => {
    const said = heard.get(d.address), names = Object.keys(said?.numbers || {});
    const act = (label, title, work) => h('button', { type: 'button', title, disabled: !open || !!listening, onclick: trying(work) }, label);
    return h('div', { class: 'hw-device' }, h('b', {}, d.name), h('span', {}, d.port || d.address), d.note && h('small', {}, d.note),
      h('div', { class: 'btn-row' },
        d.kind === 'serial' && [act(listening === d.address ? 'Listening…' : 'Listen', 'What it says by itself, for 1.5 s. Nothing is sent, but opening the port restarts many Arduino boards', () => listen(d.address)),
          act('Use as a board', 'Puts it into the project: its numbers become pins', () => put('board', { address: d.address, gives: names.map(clean).join(', ') })),
          act('Use as a serial line', 'Puts it into the project as a UART line: its bytes go to the emulated firmware and back', () => put('serial', { address: d.address }))],
        d.kind === 'probe' && act('Use the chip', 'Puts the microcontroller behind this probe into the project: variables of its firmware become pins', () => put('chip', { probe: d.station ? d.address : d.serial })),
        d.kind === 'can' && act('Use as a CAN bus', 'Puts it into the project: real nodes and emulated ones on one bus', () => put('can', { channel: d.address })),
        d.station && extras(d)),
      said && h('pre', { class: 'hw-heard' }, [said.hint, names.length ? `Numbers: ${names.join(', ')}` : '', ...said.lines.slice(-6)].filter(Boolean).join('\n')));
  }), devices.length ? '' : away ? h('p', { class: 'hw-why' }, away) : h('p', {}, place() ? `Nothing was found at ${place()}. Plug something in there and press Look again.` : 'No serial port, CAN adapter or ST-LINK. Plug one in and press Look again.'),
  h('p', { class: 'note' }, 'A board in the network: add a Real board below and write tcp://address:port.'));
}

// -- the parts ---------------------------------------------------------------------------------------------------------------------
const setting = (node, key, label, hint, attrs = {}) => {
  const box = h('input', { value: given(node)[key] ?? '', title: hint, 'data-k': `${node.id}|${key}`, ...attrs });
  box.onchange = trying(() => change(node, { [key]: attrs.type === 'number' ? (box.value === '' ? '' : Number(box.value)) : box.value.trim() }));
  return h('label', { title: hint }, label, box);
};
const choice = (node, key, label, hint, list) => {
  const box = h('select', { title: hint }, list.map(([v, t]) => h('option', { value: v, selected: String(given(node)[key] ?? list[0][0]) === v }, t)));
  box.onchange = trying(() => change(node, { [key]: box.value === list[0][0] ? '' : box.value }));
  return h('label', { title: hint }, label, box);
};

async function save(node, table) {
  const text = await ask({ do: 'text', rows: table });
  await change(node, text);
}
function grid(node, side, table, columns, caption, empty) {
  const list = table[side];
  const cell = (row, [key, , hint, attrs = {}]) => {
    const missing = side === 'takes' && key !== 'slew' && attrs.type === 'number' && (row[key] === null || row[key] === undefined);
    const box = h('input', { value: row[key] ?? '', 'aria-label': `${row.name} ${key}`, title: hint, class: missing ? 'missing' : null, 'data-k': `${node.id}|${side}|${list.indexOf(row)}|${key}`, ...attrs });
    box.onchange = async () => {
      const before = row[key];
      row[key] = attrs.type === 'number' ? (box.value === '' ? null : Number(box.value)) : box.value.trim();
      if (side === 'takes' && (row.low === null) !== (row.high === null)) return;                          // the other end follows
      if (side === 'takes' && row.low !== null && row.safe === null) row.safe = Math.min(Math.max(0, row.low), row.high);
      try { await save(node, table); } catch (error) { row[key] = before; box.value = before ?? ''; toast(error.message, true); }
    };
    return h('td', {}, box);
  };
  const add = h('button', { type: 'button', onclick: trying(async () => {
    let n = 1; const taken = new Set([...table.gives, ...table.takes].map((r) => r.name));
    while (taken.has(`value${n}`)) n += 1;
    list.push(side === 'gives' ? { name: `value${n}`, unit: '', where: '' } : { name: `value${n}`, unit: '', where: '', low: null, high: null, safe: null, slew: null });
    try { await save(node, table); } catch (error) { list.pop(); throw error; }
    const names = [...$('hw-parts').querySelectorAll(`[data-part="${CSS.escape(node.id)}"] [data-side="${side}"] tr td:first-child input`)];
    names.at(-1)?.focus(); names.at(-1)?.select();
  }) }, side === 'gives' ? '＋ It gives' : '＋ It takes');
  return h('div', {}, h('table', { class: 'hw-table', 'data-side': side }, h('caption', {}, caption),
    list.length ? h('thead', {}, h('tr', {}, columns.map(([, name, hint]) => h('th', { title: hint }, name)), h('th', { class: 'num' }, side === 'gives' ? 'now' : 'asked'), side === 'takes' && h('th', { class: 'num' }, 'sent'), h('th', {}))) : null,
    h('tbody', {}, list.length ? list.map((row) => h('tr', {}, columns.map((c) => cell(row, c)), h('td', { class: 'num', 'data-now': `${node.id}|${side}|${row.name}` }, '—'), side === 'takes' && h('td', { class: 'num', 'data-now': `${node.id}|sent|${row.name}` }, '—'),
      h('td', {}, h('button', { type: 'button', title: `Take ${row.name} out`, 'aria-label': `Take ${row.name} out`, onclick: trying(async () => { const k = list.indexOf(row); list.splice(k, 1); try { await save(node, table); } catch (error) { list.splice(k, 0, row); throw error; } }) }, '✕')))) : h('tr', {}, h('td', {}, h('span', { class: 'note' }, empty))))), add);
}

const NAME = ['name', 'name', 'As the board calls it'], UNIT = ['unit', 'unit', 'Such as V, rpm, degC', { size: 5 }];
const RANGE = [['low', 'from', 'It is never less than this', { type: 'number', step: 'any' }], ['high', 'to', 'It is never more than this', { type: 'number', step: 'any' }],
  ['safe', 'safe', 'Sent before you arm it, and when the run ends, halts or is late', { type: 'number', step: 'any' }], ['slew', 'change per s', 'At most so much in a second. Empty: at once', { type: 'number', step: 'any', placeholder: 'any' }]];
const PLACE = { board: ['where', 'pin', 'Only for the Arduino firmware: A0 * 0.0049, D7, pwm 9, servo 10', { placeholder: 'A0, D7, pwm 9…' }], chip: ['where', 'variable', 'A variable of the ELF file, or a place such as 0x20000010:f32. Empty: the name itself', { placeholder: 'the name' }] };

async function tableOf(node) {
  const text = given(node), key = JSON.stringify([text.gives || '', text.takes || '']), kept = tables.get(node.id);
  if (kept?.key === key) return kept.table;
  const table = await ask({ do: 'rows', gives: text.gives || '', takes: text.takes || '' });
  tables.set(node.id, { key, table });
  return table;
}

async function card(node) {
  const kind = kindOf(node), p = given(node), numbers = kind === 'board' || kind === 'chip', table = numbers ? await tableOf(node) : null;
  const bauds = h('datalist', { id: 'hw-bauds' }, ['9600', '57600', '115200', '230400', '460800', '921600', '1000000'].map((v) => h('option', { value: v })));
  const wired = (p2) => node.ports.some((q) => q.kind === 'event' && q.signal && q.name === `event:${p2}`);
  return h('section', { class: 'hw-part', 'data-part': node.id, 'aria-label': node.label || node.id },
    h('header', {}, h('h3', {}, node.label || node.id), h('span', { class: 'note' }, KINDS[kind][1]), h('span', { class: 'hw-state', 'data-state': node.id }, 'no run'), h('span', { class: 'spacer' }),
      h('button', { type: 'button', class: 'primary', 'data-arm': node.id, disabled: true, title: 'From now on, and only for this run, the hardware does what the run tells it. Things may move', onclick: trying(async () => { live = await ask({ do: 'arm', part: node.id }); refresh(); }) }, 'Arm'),
      h('button', { type: 'button', class: 'danger', 'data-safe': node.id, disabled: true, title: 'The safe values now, and nothing else until you arm it again', onclick: trying(async () => { live = await ask({ do: 'disarm', part: node.id }); refresh(); }) }, 'Make safe'),
      node.spec.options.simulated && h('button', { type: 'button', title: 'The simulated part that was here before, with its settings', onclick: trying(async () => replace((await ask({ do: 'back', graph: state.graph, node: node.id })).graph, `${node.id} is simulated again`)) }, 'Simulate it again'),
      h('button', { type: 'button', title: 'Show it on the schematic', onclick: () => { state.selection = { type: 'node', id: node.id }; emit('selection'); document.querySelector('#activity [data-ws="design"]').click(); } }, 'On the schematic')),
    h('div', { class: 'hw-inside' },
      h('p', { class: 'hw-why', 'data-why': node.id, hidden: true }),
      h('div', { class: 'hw-set' },
        kind === 'can' ? [setting(node, 'interface', 'Adapter', 'How python-can calls it: socketcan, slcan, pcan, kvaser, vector, virtual…', { placeholder: 'socketcan' }), setting(node, 'channel', 'Channel', 'Such as can0, or station://computer/can0', { placeholder: 'can0' }), setting(node, 'bitrate', 'Bitrate', 'As the other nodes have it', { type: 'number', placeholder: '500000' })]
          : kind === 'chip' ? [setting(node, 'chip', 'Chip', 'Its part number, as in STM32L476RG', { placeholder: 'STM32L476RG' }), setting(node, 'elf', 'Firmware (ELF)', 'The file of the program that runs on it: its variables get their names from there', { class: 'wide', placeholder: 'build/firmware.elf' }), setting(node, 'probe', 'Probe', 'Serial number of the ST-LINK, when there is more than one, or station://computer/serial number'),
            setting(node, 'tcl_port', 'or OpenOCD on port', 'The Tcl port of an OpenOCD that runs already, usually 6666', { type: 'number', placeholder: 'start one' })]
            : [setting(node, 'address', 'Where', 'A serial port, usb: and the serial number of the device, tcp://address:port, or station://computer/device', { class: 'wide', list: 'hw-ports', placeholder: '/dev/ttyACM0 or tcp://192.168.1.20:3333' }), setting(node, 'baud', 'Speed (baud)', 'As the board has it', { type: 'number', list: 'hw-bauds', placeholder: '115200' }), bauds],
        numbers && choice(node, 'when_lost', 'When it falls silent', 'It always gets the safe values then, if it still hears', [['stop', 'end the run'], ['hold', 'go on with the last values']]),
        choice(node, 'arm', 'Arm it', 'Armed at once, the hardware moves as soon as you press Run', [['by hand', 'by hand, in each run'], ['at once', 'when the run begins']])),
      table?.wrong.length ? h('p', { class: 'hw-why' }, table.wrong.join('. ')) : null,
      numbers && [grid(node, 'gives', table, [NAME, UNIT, PLACE[kind]], 'It gives', kind === 'board' ? 'Nothing yet. Press Listen, or add the numbers that it prints.' : 'Nothing yet. Add variables of its firmware.'),
        grid(node, 'takes', table, [NAME, UNIT, ...RANGE, PLACE[kind]], 'It takes', 'Nothing: it is only read.')],
      !numbers && h('p', {}, wired('rx') || wired('tx') ? `Its bus: ${[...new Set(node.ports.filter((q) => q.kind === 'event' && q.signal).map((q) => q.signal))].join(', ')}. What is on it goes to the hardware once you arm it.` : 'It is on no bus yet: wire its pins on the schematic.'),
      kind === 'board' && h('div', { class: 'btn-row' }, h('button', { type: 'button', disabled: !p.address, title: 'What it says by itself, for 1.5 s. Nothing is sent', onclick: trying(async () => {
        const said = await listen(p.address, p.baud), have = new Set([...table.gives, ...table.takes].map((r) => r.name)), more = Object.keys(said.numbers).filter((n) => !have.has(clean(n)));
        if (!more.length) { toast(said.lines.length ? 'It says nothing that is not here already' : said.hint, !said.lines.length); return; }
        table.gives.push(...more.map((n) => ({ name: clean(n), unit: '', where: '' })));
        await save(node, table); toast(`It gives ${more.join(', ')}`);
      }) }, 'Listen, and add its numbers'), h('button', { type: 'button', title: 'A sketch for the other end of the cable, written from the names and pins above', onclick: trying(async () => firmware(node, (await ask({ do: 'sketch', gives: p.gives || '', takes: p.takes || '', baud: p.baud, title: node.label || node.id })).text)) }, 'Firmware for an Arduino…')),
      h('div', { class: 'hw-log', 'data-log': node.id })));
}

function firmware(node, text) {
  const area = h('textarea', { readonly: true, spellcheck: 'false', 'aria-label': 'The sketch' });
  area.value = text;
  const box = h('dialog', { id: 'hw-dialog' }, h('h2', {}, 'Firmware for the board'), h('p', {}, 'It prints what the board gives, does what it is told, and goes to the safe values itself when it hears nothing for half a second. Flash it with the Arduino IDE.'), area,
    h('div', { class: 'btn-row' }, h('button', { class: 'primary', onclick: () => {
      const url = URL.createObjectURL(new Blob([text], { type: 'text/plain' }));
      h('a', { href: url, download: `${clean(node.label || node.id)}.ino` }).click(); setTimeout(() => URL.revokeObjectURL(url), 10000);
    } }, 'Save as a file'), h('button', { onclick: async () => { area.select(); try { await navigator.clipboard.writeText(text); toast('Copied'); } catch { toast('Press Ctrl+C: the text is selected'); } } }, 'Copy'), h('button', { onclick: () => box.close() }, 'Close')));
  box.onclose = () => box.remove();
  document.body.append(box); box.showModal(); area.setSelectionRange(0, 0); area.scrollTop = 0;
}

function replace(graph, message) {
  Object.assign(state.graph, graph);
  tables.clear(); markDirty(); emit('selection'); toast(message); draw();
}
function simulated() {
  const list = state.graph.nodes.filter((n) => n.kind === 'instance' && !kindOf(n) && n.ports.some((q) => q.signal && q.kind !== 'event'));
  if (!list.length) return null;
  const pick = h('select', { 'aria-label': 'Simulated part' }, list.map((n) => h('option', { value: n.id }, n.label || n.id)));
  return h('section', { class: 'hw-part' }, h('header', {}, h('h3', {}, 'A real one instead of a simulated one')),
    h('div', { class: 'hw-inside' }, h('p', {}, 'The board, sensor or motor of the project gives way to the real one: the same signals, the same wires. You can change back at any time.'),
      h('div', { class: 'hw-set' }, pick, h('button', { type: 'button', onclick: trying(async () => {
        const { graph, notes } = await ask({ do: 'swap', graph: state.graph, node: pick.value });
        replace(graph, `${pick.value} is the real one now. ${notes.join('. ')}`);
      }) }, 'Use the real one'))));
}

async function draw() {
  if (!active()) return;
  drawDevices();
  const box = $('hw-parts');
  if (!state.graph) { box.replaceChildren(h('p', {}, 'Open a project first.')); return; }
  const parts = mine();
  const cards = await Promise.all(parts.map((n) => card(n).catch((error) => h('p', { class: 'hw-why' }, `${n.id}: ${error.message}`))));
  const ports = h('datalist', { id: 'hw-ports' }, (devices || []).filter((d) => d.kind === 'serial').map((d) => h('option', { value: d.address }, d.name)));
  const at = box.scrollTop, was = document.activeElement, key = box.contains(was) && was.dataset.k, typed = key && was.value !== was.defaultValue ? was.value : null;
  box.replaceChildren(ports, ...[parts.length ? null : h('div', {}, h('h3', {}, 'No real hardware in this project yet'), h('p', {}, 'Choose something that is plugged in, at the left, or add a board by its address.'))].filter(Boolean), ...cards,
    h('div', { class: 'btn-row' }, Object.entries(KINDS).map(([kind, [, name]]) => h('button', { type: 'button', onclick: trying(() => put(kind, {})) }, `＋ ${name}`))), ...[simulated()].filter(Boolean));
  const next = key && box.querySelector(`[data-k="${CSS.escape(key)}"]`);         // Tab went on to the next field while this one was saved
  if (next) { next.focus(); if (typed !== null) next.value = typed; else next.select(); }
  box.scrollTop = at; shape = keyOf(); refresh();
}
const keyOf = () => JSON.stringify([state.graph?.path, state.graph?.name, (state.graph?.nodes || []).map((n) => [n.id, n.label, kindOf(n) && n.spec.options, kindOf(n) && n.ports.map((q) => q.signal)])]);

// -- the run -------------------------------------------------------------------------------------------------------------------------
function refresh() {
  const on_ = running(), box = $('hw-parts');
  const driving = on_ && Object.values(live.parts).some((p) => p.state === 'armed');
  $('hw-start').disabled = on_ || !state.graph;
  $('hw-safe').disabled = !on_ || !Object.keys(live.parts).length;
  $('hw-run').textContent = !on_ ? (live.status === 'error' && live.run === state.session?.session ? `The run ended: ${live.ended || 'an error'}` : live.run && live.run === state.session?.session && live.status ? 'The run has ended' : 'No run') : driving ? 'The run drives real hardware' : live.status === 'paused' ? 'Paused' : 'Running. The hardware is only read';
  for (const node of mine()) {
    const part = on_ ? live.parts[node.id] : null, id = CSS.escape(node.id), one = (name) => box.querySelector(`[data-${name}="${id}"]`);
    if (!one('state')) continue;
    one('state').textContent = part ? STATES[part.state] || part.state : on_ ? 'connecting…' : 'no run'; one('state').className = `hw-state ${part?.state || ''}`;
    one('arm').disabled = !part || part.state === 'armed' || live.status !== 'running'; one('safe').disabled = !part;
    one('why').hidden = !part?.why; one('why').textContent = part?.why ? `Stopped: ${part.why}. Arm it again when it is safe to.` : '';
    const facts = part && [part.rate < 0.98 && live.status === 'running' ? `the run manages ${Math.round(part.rate * 100)} % of real time` : '', part.round_trip_ms ? `there and back ${part.round_trip_ms} ms` : '',
      part.counts ? Object.entries(part.counts).map(([k, v]) => `${k} ${v}`).join(', ') : ''].filter(Boolean).join(' · ');
    const log = one('log'), text = part ? [facts, ...part.log.slice(-6).map(([t, what]) => `${t.toFixed(1)} s  ${what}`), ...(part.lines || []).slice(-3).map((l) => `> ${l}`)].filter(Boolean).join('\n') : '';
    if (log.textContent !== text) { log.textContent = text; log.style.whiteSpace = 'pre-wrap'; }
  }
  for (const cell of box.querySelectorAll('[data-now]')) {
    const [id, side, name] = cell.dataset.now.split('|'), part = on_ ? live.parts[id] : null;
    const value = side === 'gives' ? part?.gives[name] : part?.takes[name]?.[side === 'sent' ? 'sent' : 'asked'];
    cell.textContent = value === undefined || value === null ? '—' : formatValue(value);
  }
}
async function poll() {
  if (!active() || polling) return;
  polling = true;
  try {
    if (keyOf() !== shape && !$('hw-parts').contains(document.activeElement)) await draw();
    if (state.session?.session) live = await ask({ do: 'state' });
  } catch { live = { parts: {}, status: '' }; } finally { polling = false; }
  refresh();
}

function init() {
  initPlaces(look);
  $('hw-start').onclick = () => emit('run-request');
  $('hw-look').onclick = look;
  $('hw-safe').onclick = trying(async () => { live = await ask({ do: 'disarm' }); refresh(); });
  document.addEventListener('workspace', (e) => { if (e.detail === 'realparts') { if (!devices) look(); draw(); showWays(); } });
  on('graph-loaded', () => { tables.clear(); draw(); });
  setInterval(poll, 250);
  if (active()) { look(); draw(); }
}
init();
