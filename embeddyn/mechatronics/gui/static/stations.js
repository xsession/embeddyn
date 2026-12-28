// embeddyn Lab: other computers of the VPN in the Hardware workspace (gui/stations.py, mechatronics/stations/): choosing one, adding one,
// ports here for what is plugged in there, flashing there, and this computer as a station for others.
import { api, state, toast } from './store.js';

const $ = (id) => document.getElementById(id);
const h = (tag, attrs = {}, ...children) => {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) if (k.startsWith('on')) node[k] = v; else if (v !== undefined && v !== null && v !== false) node.setAttribute(k, v === true ? '' : v);
  node.append(...children.flat(Infinity).filter((c) => c !== null && c !== undefined && c !== false));
  return node;
};
const KEY = 'embeddynLabPlace';
let now = { stations: [], forwards: [], sharing: { on: false, pairing: [], users: {} } }, chosen = '', look = () => {};
try { chosen = localStorage.getItem(KEY) || ''; } catch { /* private mode: then this computer */ }

const ask = (body) => api('station', body).catch((error) => { throw new Error(error.message.replace(/^\w+Error: /, '')); });
const trying = (work) => async () => { try { await work(); } catch (error) { toast(error.message, true); } };
export const place = () => chosen;

function choose(name) {
  chosen = name;
  try { localStorage.setItem(KEY, name); } catch { /* for this page only */ }
  draw(); look();
}
async function copy(text) {
  try { await navigator.clipboard.writeText(text); toast('Copied'); } catch { toast('Select the text and press Ctrl+C'); }
}
function dialog(title, ...inside) {
  const box = h('dialog', { class: 'hw-ask', 'aria-label': title }, h('h2', {}, title), inside);
  box.onclose = () => box.remove();
  document.body.append(box); box.showModal();
  return box;
}
const command = (text) => h('div', {}, h('pre', {}, text), h('button', { type: 'button', onclick: () => copy(text) }, 'Copy'));

// -- choosing, adding, sharing -----------------------------------------------------------------------------------------------------------
function draw() {
  const pick = h('select', { 'aria-label': 'Computer', title: 'The computer whose boards and tools are shown' }, h('option', { value: '' }, 'This computer'),
    now.stations.map((s) => h('option', { value: s.name, selected: s.name === chosen }, `${s.name} (${s.ssh || s.host})`)));
  pick.onchange = () => choose(pick.value);
  $('hw-place').replaceChildren(pick, h('div', { class: 'btn-row' },
    h('button', { type: 'button', title: 'Boards and tools that are plugged into another computer of your VPN', onclick: add }, '＋ Another computer…'),
    chosen && h('button', { type: 'button', title: `Forget ${chosen}. Parts of a project that use it stop working`, onclick: trying(async () => { now = await ask({ do: 'remove', station: chosen }); choose(''); }) }, 'Forget'),
    h('button', { type: 'button', class: now.sharing.on ? 'primary' : null, title: 'Let your other computers use what is plugged into this one', onclick: share }, now.sharing.on ? 'Shared' : 'Share this one…')));
  $('hw-ways').replaceChildren(...now.forwards.map((f) => h('div', { class: 'hw-way' }, h('b', {}, `${f.title} · ${{ serial: 'serial port', gdb: 'GDB', tcl: 'OpenOCD Tcl', net: 'network', usbip: 'USB' }[f.what] || f.what}`), h('code', {}, f.address), f.error && h('small', {}, f.error),
    h('div', { class: 'btn-row' }, h('button', { type: 'button', onclick: () => copy(f.address) }, 'Copy'), h('button', { type: 'button', title: 'Close this way. The device there is free again', onclick: trying(async () => { now = await ask({ do: 'close', id: f.id }); draw(); }) }, 'Close')))));
}
export async function showWays() {
  try { now = await ask({ do: 'state' }); } catch (error) { toast(error.message, true); return; }
  if (chosen && !now.stations.some((s) => s.name === chosen)) { choose(''); return; }
  draw();
}

function add() {
  const where = h('input', { autocomplete: 'off', spellcheck: 'false', placeholder: 'user@computer, or embeddyn-station:…', list: 'hw-peers' }), name = h('input', { autocomplete: 'off', placeholder: 'lab-pi' });
  const python = h('input', { autocomplete: 'off', spellcheck: 'false', placeholder: 'python3' }), peers = h('datalist', { id: 'hw-peers' }), why = h('p', { class: 'hw-why', role: 'alert' });
  const go = h('button', { type: 'submit', class: 'primary' }, 'Connect');
  const form = h('form', {}, h('p', {}, 'If you can log in there with SSH and a key, nothing has to be installed: write user@computer. Python 3 has to be there, as on nearly every Linux.'),
    h('p', {}, 'Without SSH, run ', h('code', {}, 'embeddyn station serve'), ' there, or press ', h('b', {}, 'Share this one…'), ' in its Lab, and paste the line that it shows.'),
    h('label', {}, 'SSH or pairing line', where), peers, h('label', {}, 'Your name for it', name),
    h('details', {}, h('summary', {}, 'With SSH: another Python there'), h('label', {}, 'Name the one that has embeddyn to use the test bench of that computer too', python)),
    why, h('div', { class: 'btn-row' }, go, h('button', { type: 'button', onclick: () => box.close() }, 'Cancel')));
  form.onsubmit = async (e) => {
    e.preventDefault(); why.textContent = ''; go.disabled = true; go.textContent = 'Connecting…';
    let made = '';
    try {
      now = await ask({ do: 'add', name: name.value, where: where.value, python: python.value }); made = now.name;
      await api('hardware', { do: 'devices', place: made });                                     // whether it answers is said here, not later
      box.close(); choose(made);
    } catch (error) {
      if (made) now = await ask({ do: 'remove', station: made }).catch(() => now);
      why.textContent = error.message.replace(/^\w+Error: /, '');
    }
    go.disabled = false; go.textContent = 'Connect';
  };
  const box = dialog('Another computer', form);
  where.focus();
  ask({ do: 'peers' }).then((r) => peers.replaceChildren(...r.peers.map((p) => h('option', { value: p.address }, `${p.name} (${p.system})`)))).catch(() => {});
}

function share() {
  const inside = h('div', {});
  const turn = (on, fresh = false) => trying(async () => { now = await ask({ do: 'share', on, fresh }); show(); draw(); });
  const show = () => {
    const s = now.sharing;
    inside.replaceChildren(...(s.on ? [h('p', {}, 'Paste this line on your other computer, under Hardware › Another computer. It holds the key: whoever has it, and is in your VPN, can flash and debug what is plugged in here, and with it run programs on this computer.'),
      ...s.pairing.map(command), ...(s.firewall ? [h('p', {}, 'The firewall of Windows refuses your other computers until you allow it once, in PowerShell as administrator:'), command(s.firewall)] : []), h('p', { class: 'note' }, Object.keys(s.users).length ? `In use: ${Object.entries(s.users).map(([d, who]) => `${d} by ${who}`).join(', ')}` : 'Nobody uses anything now. It ends when this Lab ends.'),
      h('div', { class: 'btn-row' }, h('button', { type: 'button', class: 'danger', onclick: turn(false) }, 'Stop sharing'), h('button', { type: 'button', title: 'The old line stops working: everybody has to pair again', onclick: turn(true, true) }, 'New key'), h('button', { type: 'button', onclick: () => box.close() }, 'Close'))]
      : [h('p', {}, 'Your other computers can then use the boards, debug probes, CAN adapters and test bench of this one. It listens only on this computer\'s address in the VPN, and only for who has the key.'),
        h('div', { class: 'btn-row' }, h('button', { type: 'button', class: 'primary', onclick: turn(true) }, 'Share'), h('button', { type: 'button', onclick: () => box.close() }, 'Cancel'))]));
  };
  const box = dialog('Share this computer', inside);
  show();
  ask({ do: 'state' }).then((r) => { now = r; show(); }).catch(() => {});
}

// -- what more can be done with a device there ----------------------------------------------------------------------------------------------
const opened = (r) => { now = r; draw(); toast(`Ready: ${r.made.map((f) => f.address).join(', ')}`); };
function chipOf() {                                                          // of a real chip in the open project
  const one = (state.graph?.nodes || []).find((n) => /\.hil\.probe:/.test(n.spec?.model || ''));
  return one?.spec?.options?.parameters?.chip || '';
}
export function extras(d) {
  const btn = (label, title, onclick) => h('button', { type: 'button', title, onclick }, label);
  return [
    d.kind === 'serial' && btn('For other programs', 'An address on this computer for esptool, PlatformIO, a serial monitor: everything that takes an RFC 2217 port', trying(async () => opened(await ask({ do: 'forward', station: d.station, device: d.there, title: d.name })))),
    d.kind === 'net' && btn('Open a way', 'A port on this computer that leads to the instrument', trying(async () => opened(await ask({ do: 'forward', station: d.station, device: d.there, title: d.name })))),
    d.kind === 'probe' && [btn('Debug…', 'A GDB port on this computer for the chip on this probe', () => debug(d)), btn('Flash…', 'Put a firmware into the chip on this probe', () => flash(d, false))],
    d.kind === 'usb' && btn('Flash an FPGA…', 'Put a bitstream into an FPGA board, with openFPGALoader there', () => flash(d, true)),
    (d.bus || d.whole) && btn('Whole USB device…', 'As if it were plugged in here, for the programs of its maker. Needs administrator rights on both computers', trying(() => whole(d)))];
}
function debug(d) {
  const chip = h('input', { value: chipOf(), placeholder: 'STM32L476RG, or target/rp2040.cfg', spellcheck: 'false' }), why = h('p', { class: 'hw-why', role: 'alert' }), go = h('button', { type: 'submit', class: 'primary' }, 'Open');
  const form = h('form', {}, h('p', {}, `OpenOCD runs on ${d.station}, and its GDB port appears on this computer. The debugger you connect can halt the chip and write its memory: whatever it controls stops being controlled.`), h('label', {}, 'Chip', chip), why, h('div', { class: 'btn-row' }, go, h('button', { type: 'button', onclick: () => box.close() }, 'Cancel')));
  form.onsubmit = async (e) => {
    e.preventDefault(); why.textContent = ''; go.disabled = true;
    try { opened(await ask({ do: 'forward', station: d.station, device: d.there, chip: chip.value })); box.close(); } catch (error) { why.textContent = error.message; }
    go.disabled = false;
  };
  const box = dialog(`Debug at ${d.station}`, form);
}
function flash(d, fpga) {
  const file = h('input', { type: 'file', accept: fpga ? '.bit,.bin,.fs,.svf,.rbf' : '.elf,.axf,.hex,.bin' }), what = h('input', { value: fpga ? '' : chipOf(), placeholder: fpga ? 'icebreaker, arty_a7_35t…' : 'STM32L476RG, or target/rp2040.cfg', spellcheck: 'false' });
  const offset = h('input', { placeholder: '0x08000000', spellcheck: 'false' }), keep = h('input', { type: 'checkbox' }), why = h('p', { class: 'hw-why', role: 'alert' }), log = h('pre', { hidden: true }), go = h('button', { type: 'submit', class: 'primary' }, 'Flash');
  const form = h('form', {}, h('p', {}, `The board at ${d.station} gets this program and restarts at once. What it drives may move, and you may not see it.`),
    h('label', {}, 'File', file), h('label', {}, fpga ? 'Board, as openFPGALoader calls it' : 'Chip', what),
    fpga ? h('label', { style: 'display: flex; align-items: center' }, keep, 'Into its flash memory, so that it stays without power') : h('label', {}, 'Where a .bin file goes', offset),
    why, log, h('div', { class: 'btn-row' }, go, h('button', { type: 'button', onclick: () => box.close() }, 'Close')));
  form.onsubmit = async (e) => {
    e.preventDefault(); why.textContent = ''; log.hidden = true;
    const one = file.files[0];
    if (!one) { why.textContent = 'Choose the file first'; return; }
    if (one.size > 23e6) { why.textContent = 'From this page a file has at most 23 MB. For a larger one: embeddyn station flash'; return; }
    go.disabled = true; go.textContent = 'Flashing…';
    try {
      const data = await new Promise((yes, no) => { const r = new FileReader(); r.onload = () => yes(String(r.result).split(',')[1] || ''); r.onerror = () => no(new Error('the file cannot be read')); r.readAsDataURL(one); });
      const done = await ask({ do: 'flash', station: d.station, device: d.there, file: one.name, data, ...(fpga ? { board: what.value.trim(), keep: keep.checked } : { chip: what.value, offset: offset.value.trim() }) });
      log.hidden = false; log.textContent = done.log.trim(); log.scrollTop = log.scrollHeight;
      if (done.flashed) toast(`${one.name} is in the board at ${d.station}`); else why.textContent = 'It was not flashed. The reason stands below.';
    } catch (error) { why.textContent = error.message; }
    go.disabled = false; go.textContent = 'Flash';
  };
  const box = dialog(`Flash at ${d.station}`, form);
}
async function whole(d) {
  const inside = h('div', {});
  const show = (r) => inside.replaceChildren(...[
    h('p', {}, 'Every program and driver here can then use it. The computer there no longer can, until you give it back. These commands need administrator rights, so you run them yourself.'),
    r.away && h('p', { class: 'hw-why' }, 'Another computer has it now.'),
    r.there.length && [h('h3', {}, `On ${d.station}${r.windows ? ', in a terminal as administrator' : ''}`), r.there.map(command), h('p', { class: 'note' }, 'USB sharing knows no password and listens on every network of that computer: let its firewall refuse TCP port 3240 from outside. This Lab goes through the station instead.'),
      d.bus ? h('button', { type: 'button', class: 'primary', onclick: trying(async () => show(await get())) }, 'Done, go on') : h('button', { type: 'button', class: 'primary', onclick: () => { box.close(); look(); } }, 'Done, look again')],
    !r.there.length && [h('h3', {}, 'On this computer'), r.here_windows && h('p', {}, 'Windows needs a USB/IP client with a driver, such as usbip-win2 (github.com/vadimgrn/usbip-win2). Its installer restarts the USB hubs for a moment. Then:'), r.here.map(command), r.again && h('p', {}, 'Does the board restart while you flash it? Then USB sees it unplugged and plugged in again. This fetches it each time, until Ctrl+C:'), r.again && command(r.again),
      h('p', { class: 'note' }, 'To give it back: '), command(r.here_windows ? 'usbip.exe port   # its number, then: usbip.exe detach -p <number>' : 'sudo usbip port   # its number, then: sudo usbip detach -p <number>'), h('p', { class: 'note' }, `And on ${d.station}: `, h('code', {}, r.undo))],
    h('div', { class: 'btn-row' }, h('button', { type: 'button', onclick: () => box.close() }, 'Close'))].flat(Infinity).filter(Boolean));
  const get = async () => { const r = await ask({ do: 'usb', station: d.station, bus: d.bus || '' }); now = r; draw(); return r; };
  const first = await get();
  const box = dialog(`${d.name} as a USB device of this computer`, inside);
  show(first);
}

export function initPlaces(again) {
  look = again;
  draw(); showWays();
  setInterval(() => { if ($('ws-realparts').classList.contains('active') && !document.hidden && now.forwards.length) showWays(); }, 4000);
}
