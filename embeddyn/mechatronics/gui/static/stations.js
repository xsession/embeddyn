// embeddyn Lab: other computers of the VPN in the Hardware workspace (gui/stations.py, mechatronics/stations/): choosing one, adding one,
// ports here for what is plugged in there, flashing there, and this computer as a station for others.
import { api, state, toast } from './store.js';
import { showWorkspace } from './studio.js';
import { openHelp } from './help.js';

const $ = (id) => document.getElementById(id);
const h = (tag, attrs = {}, ...children) => {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) if (k.startsWith('on')) node[k] = v; else if (v !== undefined && v !== null && v !== false) node.setAttribute(k, v === true ? '' : v);
  node.append(...children.flat(Infinity).filter((c) => c !== null && c !== undefined && c !== false));
  return node;
};
const KEY = 'embeddynLabPlace';
let now = { stations: [], forwards: [], plugs: [], sharing: { on: false, pairing: [], at: [], said: [], users: {}, settings: { listen: [], port: 48620, shared: [] } } }, chosen = '', look = () => {};
try { chosen = localStorage.getItem(KEY) || ''; } catch { /* private mode: then this computer */ }

const ask = (body) => api('station', body).catch((error) => { throw new Error(error.message.replace(/^\w+Error: /, '')); });
const trying = (work) => async () => { try { await work(); } catch (error) { toast(error.message, true); } };
export const place = () => chosen;

function choose(name) {
  chosen = name;
  try { localStorage.setItem(KEY, name); } catch { /* for this page only */ }
  draw(); look();
}
async function copy(text, refused = () => {}) {
  try { await navigator.clipboard.writeText(text); toast('Copied'); } catch { toast('Select the text and press Ctrl+C'); refused(); }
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
  drawMenu();
  const pick = h('select', { 'aria-label': 'Computer', title: 'The computer whose boards and tools are shown' }, h('option', { value: '' }, 'This computer'),
    now.stations.map((s) => h('option', { value: s.name, selected: s.name === chosen }, `${s.name} (${s.ssh || s.host})`)));
  pick.onchange = () => choose(pick.value);
  $('hw-place').replaceChildren(pick, h('div', { class: 'btn-row' },
    h('button', { type: 'button', title: 'Boards and tools that are plugged into another computer of your VPN', onclick: add }, '＋ Another computer…'),
    chosen && h('button', { type: 'button', title: `Forget ${chosen}. Parts of a project that use it stop working`, onclick: trying(async () => { now = await ask({ do: 'remove', station: chosen }); choose(''); }) }, 'Forget'),
    h('button', { type: 'button', class: now.sharing.on ? 'primary' : null, title: 'Let your other computers use what is plugged into this one', onclick: share }, now.sharing.on ? 'Shared' : 'Share this one…')));
  $('hw-ways').replaceChildren(...now.plugs.map((p) => h('div', { class: 'hw-way' }, h('b', {}, `${p.title} · USB of ${p.station}`), h('span', {}, PLUGGED[p.state] || p.state), p.error && h('small', {}, p.error),
    h('div', { class: 'btn-row' }, h('button', { type: 'button', title: `${p.station} can use it again`, onclick: unplug(p) }, p.state === 'over' ? 'Close' : 'Give back')))), ...now.forwards.map((f) => h('div', { class: 'hw-way' }, h('b', {}, `${f.title} · ${{ serial: 'serial port', gdb: 'GDB', tcl: 'OpenOCD Tcl', net: 'network', usbip: 'USB' }[f.what] || f.what}`), h('code', {}, f.address), f.error && h('small', {}, f.error),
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
    h('p', {}, 'Without SSH, run ', h('code', {}, 'embeddyn station serve'), ' there, or choose ', h('b', {}, 'Station › Share this computer…'), ' in its Lab, and paste the line that it shows.'),
    h('label', {}, 'SSH or pairing line', where), peers, h('label', {}, 'Your name for it', name),
    h('details', {}, h('summary', {}, 'With SSH: another Python there'), h('label', {}, 'Name the one that has embeddyn to use the test bench of that computer too', python)),
    why, h('div', { class: 'btn-row' }, go, h('button', { type: 'button', onclick: () => box.close() }, 'Cancel')));
  form.onsubmit = async (e) => {
    e.preventDefault(); why.textContent = ''; go.disabled = true; go.textContent = 'Connecting…';
    let made = '';
    try {
      now = await ask({ do: 'add', name: name.value, where: where.value, python: python.value }); made = now.name;
      await api('hardware', { do: 'devices', place: made });                                     // whether it answers is said here, not later
      box.close(); showWorkspace('realparts'); choose(made);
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

const usersOf = (s) => Object.entries(s.users || {}).map(([device, who]) => `${device} by ${who}`);
/** Shared: the line to pair with, who uses what, what happened. Not shared: where it will listen, and what it gives. */
function share() {
  const inside = h('div', {}), why = h('p', { class: 'hw-why', role: 'alert' });
  let shown = null, timer = 0;                                              // redrawn only when it starts or ends: a line somebody is selecting stays
  const turn = (on, more) => async (e) => {
    const button = e.target.closest('button');
    why.textContent = ''; button.disabled = true;
    try { now = await ask({ do: 'share', on, ...more() }); shown = null; show(); draw(); } catch (error) { why.textContent = error.message; await showWays(); show(); }
    button.disabled = false;
  };
  const live = () => {
    const users = inside.querySelector('.st-users'), log = inside.querySelector('.st-log'), text = now.sharing.said.join('\n');
    if (users) users.textContent = usersOf(now.sharing).join('\n') || 'Nobody uses anything now.';
    if (log && log.textContent !== text) { log.textContent = text; log.scrollTop = log.scrollHeight; }
  };
  const show = () => {
    const s = now.sharing, key = s.on ? s.pairing.join() : 'off';
    if (key !== shown) { shown = key; inside.replaceChildren(...(s.on ? shared(s) : settings(s.settings))); }
    live();
  };
  const shared = (s) => [h('p', {}, 'Paste this line on your other computer, under Station › Another computer. It holds the key: whoever has it, and is in your VPN, can flash and debug what is plugged in here, and with it run programs on this computer.'),
    ...s.pairing.map(command), ...(s.firewall ? [h('p', {}, 'The firewall of Windows refuses your other computers until you allow it once, in PowerShell as administrator:'), command(s.firewall)] : []),
    s.settings.shared.length ? h('p', { class: 'note' }, `Instruments: ${s.settings.shared.join(', ')}`) : '',
    h('h3', {}, 'In use'), h('pre', { class: 'st-users' }), h('h3', {}, 'What happened'), h('pre', { class: 'st-log' }), h('p', { class: 'note' }, 'Sharing ends when this Lab ends.'), why,
    h('div', { class: 'btn-row' }, h('button', { type: 'button', class: 'danger', title: 'Whoever uses something here loses it now', onclick: turn(false, () => ({})) }, 'Stop sharing'),
      h('button', { type: 'button', title: 'The old line stops working: everybody has to pair again', onclick: turn(true, () => ({ fresh: true })) }, 'New key'), h('button', { type: 'button', onclick: () => box.close() }, 'Close'))];
  const settings = (kept) => {
    const port = h('input', { type: 'number', min: 1, max: 65535, value: kept.port, 'aria-label': 'Port' }), found = h('div', {}, h('p', { class: 'note' }, 'Looking for your VPN…'));
    const other = h('input', { autocomplete: 'off', spellcheck: 'false', placeholder: 'such as 10.8.0.3', 'aria-label': 'Another address' }), scopes = h('div', {});
    const scope = (text = '') => { const [name, at] = [text.split('=')[0], text.split('=').slice(1).join('=')];
      const row = h('div', { class: 'st-scope' }, h('input', { value: name, placeholder: 'scope', 'aria-label': 'Name of the instrument', autocomplete: 'off' }), h('input', { value: at, placeholder: '192.168.5.20:5025', 'aria-label': 'Address and port of the instrument', autocomplete: 'off', spellcheck: 'false' }),
        h('button', { type: 'button', title: 'Take it out of the list', 'aria-label': 'Take it out of the list', onclick: () => row.remove() }, '✕'));
      scopes.append(row); return row; };
    kept.shared.forEach(scope);
    let vpn = [];
    ask({ do: 'addresses' }).then((r) => {
      vpn = r.addresses; other.value = kept.listen.filter((a) => !vpn.includes(a)).join(', ');
      found.replaceChildren(...(vpn.length ? vpn.map((a) => { const box1 = h('input', { type: 'checkbox', value: a }); box1.checked = !kept.listen.length || kept.listen.includes(a); return h('label', { class: 'st-check' }, box1, `${a} (your VPN)`); })
        : [h('p', { class: 'hw-why' }, 'No VPN is connected on this computer. Connect it and open this window again, or name an address of a private network.')]));
      go.disabled = false;
    }).catch((error) => { found.replaceChildren(h('p', { class: 'hw-why' }, error.message)); go.disabled = false; });
    const given = () => {
      const chosenOnes = [...found.querySelectorAll('input:checked')].map((i) => i.value), others = other.value.split(/[\s,]+/).filter(Boolean);
      if (!chosenOnes.length && !others.length) throw new Error('Choose an address to listen on');
      for (const row of scopes.children) { const [n, at] = [...row.querySelectorAll('input')].map((i) => i.value.trim()); if (n && !/:\d+$/.test(at)) throw new Error(`${n}: write its address with the port, such as 192.168.5.20:5025`); if (at && !n) throw new Error(`Give the instrument at ${at} a name`); }
      // all of the VPN and nothing else: kept as "the VPN", whose address may be another one the next time
      return { settings: { port: port.value, listen: !others.length && chosenOnes.length === vpn.length ? [] : [...chosenOnes, ...others],
        shared: [...scopes.children].map((row) => [...row.querySelectorAll('input')].map((i) => i.value.trim())).filter(([n, a]) => n || a).map(([n, a]) => `${n}=${a}`) } };
    };
    const go = h('button', { type: 'button', class: 'primary', disabled: true, onclick: turn(true, given) }, 'Share');
    return [h('p', {}, 'Your other computers can then use the boards, debug probes, CAN adapters and test bench of this one. It is the same as ', h('code', {}, 'embeddyn station serve'), '. Only who has the key gets in.'),
      h('fieldset', {}, h('legend', {}, 'Listens on'), found, h('label', {}, 'Another address of this computer', other), h('label', {}, 'Port', port)),
      h('fieldset', {}, h('legend', {}, 'Instruments in the network here'), h('p', { class: 'note' }, 'An oscilloscope or supply that only this computer reaches. Nothing else in this network can be reached through it.'), scopes,
        h('button', { type: 'button', onclick: () => scope().querySelector('input').focus() }, '＋ Instrument')), why,
      h('div', { class: 'btn-row' }, go, h('button', { type: 'button', onclick: () => box.close() }, 'Cancel'))];
  };
  const box = dialog('Share this computer', inside);
  box.addEventListener('close', () => clearInterval(timer));
  show();
  const again = () => ask({ do: 'state' }).then((r) => { now = r; show(); draw(); }).catch(() => {});
  again(); timer = setInterval(() => { if (now.sharing.on) again(); }, 2000);
}

// -- the Station menu of the toolbar ---------------------------------------------------------------------------------------------------------
const picker = $('station-picker'), menuButton = $('btn-station');
const setMenu = (open) => { picker.classList.toggle('open', open); menuButton.setAttribute('aria-expanded', String(open)); };
function drawMenu() {
  const s = now.sharing, used = usersOf(s).length, held = document.activeElement?.closest?.('#station-menu') ? [...$('station-menu').querySelectorAll('button')].indexOf(document.activeElement) : -1;
  const item = (name, hint, run) => h('button', { type: 'button', role: 'menuitem', onclick: () => { setMenu(false); run(); } }, h('b', {}, name), hint && h('small', {}, hint));
  menuButton.classList.toggle('st-on', s.on);
  $('station-menu').replaceChildren(...[
    h('div', { class: `st-state${s.on ? ' st-on' : ''}`, role: 'status' }, h('b', {}, h('i', { class: 'st-led', 'aria-hidden': 'true' }), s.on ? 'This computer is shared' : 'This computer is not shared'),
      s.on && h('small', {}, `${s.at.join(', ')} · ${used ? `${used} in use` : 'nobody uses it now'}`)),
    ...(s.on ? [...s.pairing.map((line, k) => item(`Copy the pairing line${s.pairing.length > 1 ? ` for ${s.at[k]}` : ''}`, 'For the other computer. It holds the key', () => copy(line, share))),
      item('Users, log and key…', 'Who uses what here, and what happened', share),
      item('Stop sharing', used ? 'Ends what others are doing here' : '', trying(async () => { now = await ask({ do: 'share', on: false }); draw(); toast('This computer is not shared any more'); }))]
      : [item('Share this computer…', 'Let your other computers use what is plugged in here', share)]),
    h('hr'), h('div', { class: 'menu-title' }, 'Other computers'),
    ...now.stations.map((one) => item(one.name, one.ssh || one.host, () => { showWorkspace('realparts'); choose(one.name); })),
    item('Another computer…', 'Use the boards and tools that are plugged in there', add),
    h('hr'), item('How it works', 'Sharing, pairing, and what is safe', () => openHelp('lab/stations.md'))]);
  if (held >= 0) $('station-menu').querySelectorAll('button')[held]?.focus();
}
menuButton.onclick = () => { const open = !picker.classList.contains('open'); setMenu(open); if (open) showWays(); };
document.addEventListener('mousedown', (e) => { if (!picker.contains(e.target)) setMenu(false); });
picker.addEventListener('keydown', (e) => {
  if (e.key === 'Escape') { setMenu(false); menuButton.focus(); }
  if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
    e.preventDefault();
    const items = [...$('station-menu').querySelectorAll('button')], at = items.indexOf(document.activeElement);
    (items[(at + (e.key === 'ArrowDown' ? 1 : -1) + items.length) % items.length] || items[0]).focus();
  }
});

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
    (d.bus || d.whole) && btn('Whole USB device…', 'As if it were plugged in here, for the programs of its maker. Both computers ask for the administrator once', () => whole(d))];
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
const PLUGGED = { asks: 'waits for your password', plugged: 'plugged in here', lost: 'unplugged there, is fetched again', over: 'not plugged in' };
const unplug = (p) => trying(async () => { now = await ask({ do: 'unplug', id: p.id }); draw(); look(); });
function whole(d) {
  const say = h('p', { role: 'status' }), why = h('p', { class: 'hw-why', role: 'alert' }), hand = h('div', {});
  const go = h('button', { type: 'button', class: 'primary' }, 'Plug it in here');
  const again = (text) => { say.textContent = ''; why.textContent = text; go.disabled = false; go.textContent = 'Try again'; };
  const byHand = async () => { try { hand.replaceChildren(h('details', {}, h('summary', {}, 'Do it by hand'), commands(d, await ask({ do: 'usb', station: d.station, bus: d.bus || '' })))); } catch { /* the reason stands above already */ } };
  go.onclick = async () => {
    go.disabled = true; why.textContent = ''; hand.replaceChildren();
    say.textContent = `${d.station} prepares the device. If a window there asks for permission, somebody has to agree. The first time it also installs USB sharing, which can take some minutes.`;
    try {
      const lent = await ask({ do: 'lend', station: d.station, device: d.there });
      if (lent.impossible) { d = { ...d, bus: lent.bus }; again(`${d.station} shares it now, but ${lent.impossible}.`); await byHand(); return; }
      say.textContent = 'This computer asks for your password now, because a new USB device needs the rights of the administrator.';
      const { plug } = await ask({ do: 'plug', station: d.station, device: d.there, bus: lent.bus, title: d.name });
      for (;;) {
        now = await ask({ do: 'state' });
        const p = now.plugs.find((one) => one.id === plug.id);
        if (!p) throw new Error('It was given back');
        if (p.error) throw new Error(p.error);
        if (p.state === 'plugged') break;
        await new Promise((r) => setTimeout(r, 500));
      }
      draw(); look(); box.close(); toast(`${d.name} is plugged in here now`);
    } catch (error) { again(error.message); await byHand(); }
  };
  const box = dialog(`${d.name} as a USB device of this computer`,
    h('p', {}, `Every program and driver here can then use it. ${d.station} no longer can, until you give it back or close the Lab.`), say, why,
    h('div', { class: 'btn-row' }, go, h('button', { type: 'button', onclick: () => box.close() }, 'Close')), hand);
}
function commands(d, r) {
  return [
    r.away && h('p', { class: 'hw-why' }, 'Another computer has it now.'),
    r.there.length && [h('h3', {}, `On ${d.station}, in a terminal${r.windows ? ' as administrator' : ''}`), r.there.map(command), h('p', { class: 'note' }, 'USB sharing knows no password and listens on every network of that computer: let its firewall refuse TCP port 3240 from outside. This Lab goes through the station instead.')],
    !r.there.length && [h('h3', {}, 'On this computer'), r.here_windows && h('p', {}, 'Windows needs a USB/IP client with a driver, such as usbip-win2 (github.com/vadimgrn/usbip-win2). Its installer restarts the USB hubs for a moment. Then:'), r.here.map(command),
      r.again && [h('p', {}, 'Does the board restart while you flash it? This fetches it each time, until Ctrl+C:'), command(r.again)],
      h('p', { class: 'note' }, 'To give it back: '), command(r.here_windows ? 'usbip.exe port   # its number, then: usbip.exe detach -p <number>' : 'sudo usbip port   # its number, then: sudo usbip detach -p <number>'), h('p', { class: 'note' }, `And on ${d.station}: `, h('code', {}, r.undo))]].flat(Infinity).filter(Boolean);
}

export function initPlaces(again) {
  look = again;
  draw(); showWays();
  setInterval(() => { if (!document.hidden && now.sharing.on && !document.querySelector('.hw-ask')) ask({ do: 'state' }).then((r) => { now = r; draw(); }).catch(() => {}); }, 5000);
  setInterval(() => { if ($('ws-realparts').classList.contains('active') && !document.hidden && (now.forwards.length || now.plugs.length)) showWays(); }, 4000);
}
