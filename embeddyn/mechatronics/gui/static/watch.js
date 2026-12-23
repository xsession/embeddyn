// embeddyn Lab: the Monitor's variable watch (gui/variablewatch.py). Firmware variables are found by name, read while the
// firmware runs in Renode or in a chip behind OpenOCD, and written. Their values arrive as channels of the plot.
import { toast } from './store.js';

const $ = (id) => document.getElementById(id);
const h = (tag, attrs = {}, ...children) => {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) if (k.startsWith('on')) node.addEventListener(k.slice(2), v); else if (v !== undefined && v !== null && v !== false) node.setAttribute(k, v === true ? '' : v);
  node.append(...children.flat(Infinity).filter((c) => c !== null && c !== undefined && c !== false));
  return node;
};
const KEPT = 'embeddyn.watch';
let api, active, assets, attached, session = null, status = null, turn = 0, busy = false, searching = 0, found = [], at = -1, rowsKey = '', shownFirmware = '';

const url = (what) => `/api/sessions/${encodeURIComponent(session)}/${what}`;
const post = (what, body) => api(url(what), { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
const names = () => (status?.variables || []).map((v) => v.name);
const kept = () => { try { return JSON.parse(localStorage.getItem(KEPT)) || {}; } catch { return {}; } };
const usable = () => status?.session_status === 'running' && ['renode', 'openocd'].includes(status.target);
const show = (v) => (v.value === null ? '—' : typeof v.value === 'number' ? String(+v.value.toPrecision(v.kind === 'float' && v.size < 8 ? 7 : 15)) : String(v.value));

// -- state -------------------------------------------------------------------------------------------------------------------
async function tick() {
  if (busy || !active() || document.hidden) return;
  const chosen = $('monitorSession').value;
  if (chosen !== session) { session = chosen; status = null; turn++; close(); $('watchFind').value = ''; $('watchFirmware').value = ''; $('watchMachine').value = ''; draw(); }
  if (!session) return;
  busy = true;
  const my = turn;
  try { const now = await api(url('watch')); if (my === turn) { status = now; draw(); } } catch (error) { if (my === turn) say(error.message, true); } finally { busy = false; }
}

/** The whole list again: another variable, another rate, another file. */
async function choose(list, more = {}) {
  const my = ++turn, rate = Number($('watchRate').value) || 20;
  if (list.length) say('Connecting to the memory…');
  try {
    const now = await post('watch', { variables: list, rate, machine: $('watchMachine').value, firmware_asset_id: Number($('watchFirmware').value) || null, ...more });
    if (my !== turn) return false;
    status = now;
    if (names().length) localStorage.setItem(KEPT, JSON.stringify({ variables: names(), rate }));
    if (now.missing?.length) toast(`This firmware has no ${now.missing.join(', ')}`, true);
    draw();
    return true;
  } catch (error) { if (my === turn) { toast(error.message, true); draw(); say(error.message, true); quiet = Date.now() + 5000; } return false; }
}
let quiet = 0;                                                                             // an error of a click stays for a while
function say(text, bad = false) { if (Date.now() < quiet && !bad) return; const box = $('watchState'); if (box.textContent !== text) box.textContent = text; box.classList.toggle('bad', bad); }

function sentence() {
  if (!session) return ['Choose a session above. Its firmware runs in Renode, or in a chip behind OpenOCD.'];
  if (!status) return [''];
  if (!['renode', 'openocd'].includes(status.target)) return ['This session is a program of this computer: variables are read through Renode or OpenOCD.'];
  if (status.session_status !== 'running') return ['This session has ended: its memory is gone. The recorded points are still here.'];
  if (status.error) return [`Reading stopped: ${status.error}. Add a variable or change the rate to try again.`, true];
  if (!status.firmware_asset_id && !$('watchFirmware').value) return ['Choose the ELF file of the running program under "Names from". A file is added in the Emulation workspace, "Add files".'];
  const other = status.same_program === false, wrong = 'The program in memory is not this ELF file: the values are probably wrong. Choose the right file under "Names from".';
  if (!status.variables.length) return other ? [wrong, true] : ['Type a part of a name. The firmware goes on while its variables are read.'];
  const parts = [];
  if (!status.running) parts.push('The firmware stands still: no new points.');
  else if (status.real) {
    parts.push(`${status.real.toFixed(status.real < 10 ? 2 : 0)} readings per second${status.real < 0.9 * status.rate ? ` of the ${status.rate} asked for: the connection is not faster` : ''}, longest gap ${(status.gap * 1000).toFixed(status.gap < 0.01 ? 1 : 0)} ms.`);
    if (status.speed !== null) parts.push(`The simulation runs at ${status.speed.toFixed(2)} × real time.`);
  }
  if (other) parts.unshift(wrong);
  return [parts.join(' '), other];
}

function draw() {
  const list = $('watchFirmware'), files = assets().filter((a) => /\.(elf|out|axf|o)$/i.test(a.name)), key = files.map((a) => a.id).join() + status?.firmware_asset_id;
  if (key !== shownFirmware) {
    shownFirmware = key;
    const value = list.value;
    list.replaceChildren(h('option', { value: '' }, status?.firmware_asset_id ? 'the firmware of the session' : 'choose an ELF file…'), ...files.map((a) => h('option', { value: a.id }, `${a.name} (${a.id})`)));
    list.value = files.some((a) => String(a.id) === value) ? value : '';
  }
  const machines = status?.machines || [], pick = $('watchMachine');
  $('watchMachineBox').hidden = machines.length < 2;
  if ([...pick.options].map((o) => o.value).join() !== machines.join()) pick.replaceChildren(...machines.map((m) => h('option', { value: m }, m)));
  if (status?.machine && document.activeElement !== pick) pick.value = status.machine;
  for (const id of ['watchFind', 'watchRate']) $(id).disabled = !usable();
  list.disabled = !usable() && $('watchAttachForm').classList.contains('hidden');
  if (names().length && document.activeElement !== $('watchRate')) $('watchRate').value = status.rate;
  const last = kept().variables || [];
  $('watchLast').hidden = !usable() || !!names().length || !last.length;
  $('watchLast').textContent = `The last ${last.length === 1 ? 'one' : last.length}: ${last.slice(0, 3).join(', ')}${last.length > 3 ? '…' : ''}`;
  rows();
  say(...sentence());
}

function rows() {
  const list = status?.variables || [], key = JSON.stringify([session, list.map((v) => [v.name, v.address])]);
  if (key !== rowsKey) {
    rowsKey = key;
    $('watchRows').replaceChildren(list.length ? h('table', { class: 'mon-table' }, h('tr', {}, ['Variable', 'Value', 'Write', 'Type', 'Address', ''].map((t) => h('th', {}, t))), list.map(row)) : '');
  }
  const cells = $('watchRows').querySelectorAll('td.value');
  list.forEach((v, i) => { const text = v.text ? `${v.text} (${show(v)})` : show(v); if (cells[i] && cells[i].textContent !== text) cells[i].textContent = text; });
}
function row(v) {
  const choices = v.kind === 'bool' ? ['true', 'false'] : v.names, id = `watch-${v.name}`;
  const input = h('input', { 'aria-label': `New value of ${v.name}`, list: choices.length ? id : null, placeholder: 'new value, Enter', spellcheck: 'false', onkeydown: (e) => { if (e.key === 'Enter') write(v, input); else if (e.key === 'Escape') input.value = ''; } });
  return h('tr', {}, h('td', {}, v.name), h('td', { class: 'value' }, ''),
    h('td', {}, v.writable ? [input, choices.length ? h('datalist', { id }, choices.map((c) => h('option', { value: c }))) : null, ' ', h('button', { onclick: () => write(v, input) }, 'Write')] : h('span', { class: 'same' }, 'constant')),
    h('td', {}, v.type), h('td', {}, `0x${v.address.toString(16).padStart(8, '0')}`),
    h('td', {}, h('button', { title: `Stop watching ${v.name}. Its points stay`, 'aria-label': `Stop watching ${v.name}`, onclick: () => choose(names().filter((n) => n !== v.name)) }, '✕')));
}
async function write(v, input) {
  const value = input.value.trim();
  if (!value) return input.focus();
  try {
    const now = await post('watch/write', { variable: v.name, value });
    toast(`${v.name} is ${now.text || (now.value ?? '—')}`);
    input.select();
  } catch (error) { toast(error.message, true); }
}

// -- finding a name ----------------------------------------------------------------------------------------------------------
function close() { $('watchFound').hidden = true; $('watchFind').setAttribute('aria-expanded', 'false'); at = -1; }
async function search() {
  const my = ++searching, asked = session, query = $('watchFind').value;
  try {
    const now = await api(`${url('variables')}?${new URLSearchParams({ query, firmware: $('watchFirmware').value })}`);
    if (my !== searching || asked !== session || document.activeElement !== $('watchFind')) return;
    found = now.variables; at = found.length && query ? 0 : -1;
    list(now.more ? 'There are more: type more of the name' : found.length ? '' : now.count ? `None of the ${now.count} variables has this name` : 'This firmware names no variables', now.debug);
  } catch (error) { if (my === searching) { found = []; list(error.message); } }
}
function list(note, debug = true) {
  $('watchFound').replaceChildren(...found.map((v, i) => h('div', { role: 'option', class: i === at ? 'on' : null, 'aria-selected': String(i === at), onmousedown: (e) => { e.preventDefault(); take(v); } }, h('span', {}, v.leaf ? v.name : `${v.name}${v.kind === 'struct' ? '.…' : '[…]'}`), h('span', {}, v.type))),
    ...[note, debug ? '' : 'No debug information in this file: names and sizes only (build with -g)'].filter(Boolean).map((t) => h('div', { class: 'note' }, t)));
  $('watchFound').hidden = false; $('watchFind').setAttribute('aria-expanded', 'true');
}
function mark(step) {
  if (!found.length) return;
  at = (at + step + found.length) % found.length;
  [...$('watchFound').children].forEach((c, i) => { c.classList.toggle('on', i === at); if (i < found.length) c.setAttribute('aria-selected', String(i === at)); });
  $('watchFound').children[at].scrollIntoView({ block: 'nearest' });
}
async function take(v) {
  if (!v.leaf) { $('watchFind').value = v.name + (v.kind === 'struct' ? '.' : '['); return search(); }        // go inside
  $('watchFind').value = ''; close();
  if (!names().includes(v.name)) await choose([...names(), v.name]);
}

function form(open) { $('watchAttachForm').classList.toggle('hidden', !open); draw(); if (open) $('watchPort').focus(); }
async function attach() {
  try {
    const made = await api('/api/sessions/attach', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ port: Number($('watchPort').value), firmware_asset_id: Number($('watchFirmware').value) || null }) });
    form(false); await attached(made.id); tick();
  } catch (error) { toast(error.message, true); }
}

export function install(host) {
  ({ api, active, assets, attached } = host);
  const input = $('watchFind');
  let wait = 0;
  input.oninput = () => { clearTimeout(wait); wait = setTimeout(search, 120); };
  input.onfocus = search;
  input.onblur = close;
  input.onkeydown = (e) => {
    const open = !$('watchFound').hidden;
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); if (open) mark(e.key === 'ArrowDown' ? 1 : -1); else search(); }
    else if (e.key === 'Escape') close();
    else if (e.key === 'Enter') { e.preventDefault(); clearTimeout(wait); const v = open ? found[at] : null; if (v && (v.name.toLowerCase().includes(input.value.trim().toLowerCase()))) take(v); else search(); }
  };
  $('watchRate').onchange = () => names().length && choose(names());
  $('watchFirmware').onchange = () => (names().length ? choose(names(), { skip_missing: true }) : draw());
  $('watchMachine').onchange = () => names().length && choose(names());
  $('watchLast').onclick = () => { const { variables, rate } = kept(); $('watchRate').value = rate || 20; choose(variables, { skip_missing: true }); };
  $('watchAttach').onclick = () => form($('watchAttachForm').classList.contains('hidden'));
  $('watchAttachGo').onclick = attach;
  $('watchPort').onkeydown = (e) => { if (e.key === 'Enter') attach(); else if (e.key === 'Escape') form(false); };
  setInterval(tick, 500);
  draw();
}
