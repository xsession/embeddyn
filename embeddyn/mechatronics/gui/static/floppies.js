// embeddyn Lab: the Floppy workspace (gui/floppies.py, mechatronics/floppy/). Floppies with real tracks: files go on and off, the magnetised
// spots can be looked at, magnets and dirt do harm, and programs, virtual machines and the file browser use the drive.
import { askSure, pickPath } from './browse.js';
import { api, on, toast } from './store.js';

const $ = (id) => document.getElementById(id);
const make = (node, attrs, children) => {
  for (const [k, v] of Object.entries(attrs)) if (k.startsWith('on')) node[k] = v; else if (v !== undefined && v !== null && v !== false) node.setAttribute(k, v === true ? '' : v);
  node.append(...children.flat(Infinity).filter((c) => c !== null && c !== undefined && c !== false));
  return node;
};
const h = (tag, attrs = {}, ...children) => make(document.createElement(tag), attrs, children);
const s = (tag, attrs = {}, ...children) => make(document.createElementNS('http://www.w3.org/2000/svg', tag), attrs, children);
const fill = (box, ...what) => box.replaceChildren(...what.flat(Infinity).filter((c) => c !== null && c !== undefined && c !== false && c !== ''));
const ask = (body) => api('floppy', { name, ...body }).catch((error) => { throw new Error(error.message.replace(/^\w+Error: /, '')); });
const trying = (work) => async (...a) => { try { return await work(...a); } catch (error) { toast(error.message[0].toUpperCase() + error.message.slice(1), true); return undefined; } };
const active = () => $('ws-floppy').classList.contains('active');
const num = (v, places = 1) => (v === null || v === undefined || !Number.isFinite(v) ? '—' : v.toLocaleString('en', { maximumFractionDigits: places, minimumFractionDigits: places }));
const amount = (b) => (b < 10240 ? `${num(b, 0)} bytes` : `${num(b / 1024, 0)} KB`);
const colour = (what) => getComputedStyle($('ws-floppy')).getPropertyValue(what).trim();
const answer = (...what) => fill($('fd-answer'), ...what);
const stats = (pairs) => h('div', { class: 'hl-stats' }, pairs.filter(Boolean).map(([what, value]) => h('div', {}, h('b', {}, value), h('span', {}, what))));

let known = null, list = [], name = '', disk = null, work = null, rows = null, tab = 'files', drive = { on: false }, side = 0, seen = null, chosen = null, tool = 'magnet', pull = null, timer = 0, polls = 0, track = 0;
const TABS = [['files', 'Files'], ['test', 'Test'], ['signal', 'Signal'], ['damage', 'Damage'], ['bytes', 'Bytes'], ['connect', 'Connect']];
const inside = () => known.media.find((m) => m.key === disk.medium);
const going = () => Boolean(work && !work.done);
const inDrive = () => drive.on && drive.name === name;

// -- the floppies ---------------------------------------------------------------------------------------------------------------------------------
function take(next) {
  if (next.disks) list = next.disks; if (next.drive) drive = next.drive; if (next.settings) known.settings = next.settings;
  if (next.disk) { disk = next.disk; work = disk.work; if (work?.done && work.rows.length) rows = work.rows; const n = list.findIndex((d) => d.name === disk.name); if (n < 0) list.push(disk); else list[n] = { ...list[n], ...disk }; }
}
const doing = (body) => trying(async () => { take(await ask(body)); near = null; draw(); await show(tab); ahead(); });
async function open(to) { name = to; view = { x: 0, y: 0, k: 1 }; near = null; chosen = null; seen = null; rows = null; take(await ask({ do: 'open' })); draw(); follow(); await show(tab); }
function tree() {
  $('fd-tree').replaceChildren(h('header', {}, h('h3', {}, `Floppies (${list.length})`)), ...list.map((d) => h('button', { class: 'hl-row dc-row', 'aria-current': d.name === name && 'true', title: d.problem || d.kind, onclick: trying(() => open(d.name)) },
    h('i', { class: 'fd-icon', 'aria-hidden': 'true' }), h('span', {}, d.name), h('small', {}, d.problem ? '⚠' : drive.on && drive.name === d.name ? 'in the drive' : d.protect ? '🔒' : ''))));
}
const free = (text) => { let n = 1; while (list.some((d) => d.name === `${text} ${n}`)) n++; return `${text} ${n}`; };
async function create() {
  const pick = await new Promise((resolve) => {
    const kind = h('select', { 'aria-label': 'Kind of floppy' }, known.media.map((m) => h('option', { value: m.key }, m.name))), title = h('input', { 'aria-label': 'Name', value: free('Floppy') }), ready = h('input', { type: 'checkbox', checked: true }), end = (v) => { box.remove(); resolve(v); };
    const fine = () => end({ medium: kind.value, name: title.value.trim(), formatted: ready.checked });
    const box = h('div', { class: 'picker', onmousedown: (e) => { if (e.target === box) end(null); }, onkeydown: (e) => { if (e.key === 'Escape') end(null); else if (e.key === 'Enter' && e.target === title) fine(); } }, h('div', { class: 'picker-box ask-box', role: 'dialog', 'aria-label': 'New floppy' }, h('div', { class: 'picker-head' }, h('span', {}, 'New floppy'), h('button', { title: 'Cancel (Esc)', onclick: () => end(null) }, '✕')),
      h('label', {}, 'Kind', kind), h('label', {}, 'Name', title), h('label', { class: 'hl-tick' }, ready, 'formatted, ready for files'), h('div', { class: 'picker-foot' }, h('button', { onclick: () => end(null) }, 'Cancel'), h('button', { class: 'primary', onclick: fine }, 'Create'))));
    document.body.append(box); kind.focus();
  });
  if (!pick) return; if (!pick.name) throw new Error('Give the floppy a name');
  take(await api('floppy', { do: 'new', ...pick })); await open(pick.name);
}
async function bring() {
  const path = await pickPath({ mode: 'file', ext: '.img,.ima,.flp,.vfd,.dsk', title: 'Image of a floppy' }); if (!path) return;
  let title = path.split(/[\\/]/).pop().replace(/\.\w+$/, ''); if (list.some((d) => d.name === title)) title = free(title);
  const next = await api('floppy', { do: 'import', path, name: title }); take(next); await open(next.disk.name);
}

// -- the picture --------------------------------------------------------------------------------------------------------------------------------------
let scale = 1, mid = [0, 0], view = { x: 0, y: 0, k: 1 }, near = null, wants = 0, asking = false;       // view: mm in the middle, and how many times the whole disk
const size = () => (inside().inches > 4 ? { out: 65.1, hub: 14.3, hole: 14.3 } : { out: 42.8, hub: 12.4, hole: 2 });
const DEEP = 0.16;                                     // pixels a micrometre, from which on the magnetised spots are drawn
const deep = () => disk && scale / 1000 >= DEEP;
const radius = (c, on_ = side) => inside().first - c * inside().pitch - on_ * inside().inward;
function shade(n, bad) { return bad.has(n) ? colour('--h-broken') : { 1: colour('--h-waits'), 2: colour('--h-works') }[disk.use[n]] || 'rgba(255,255,255,.16)'; }
function picture() {
  const canvas = $('fd-canvas'), wide = canvas.clientWidth, tall = canvas.clientHeight, dpr = devicePixelRatio || 1; if (!wide || !tall || !disk) return;
  if (canvas.width !== Math.round(wide * dpr) || canvas.height !== Math.round(tall * dpr)) { canvas.width = Math.round(wide * dpr); canvas.height = Math.round(tall * dpr); }
  const c = canvas.getContext('2d'), z = size(), whole = Math.min(wide, tall) / (z.out * 2 + 6), tau = 2 * Math.PI; view.k = Math.max(1, view.k); if (view.k === 1) view.x = view.y = 0;
  scale = whole * view.k; mid = [wide / 2 - view.x * scale, tall / 2 - view.y * scale]; $('fd-size').textContent = `${num(view.k, view.k < 10 ? 1 : 0)}×`; $('fd-side').value = String(side);
  c.setTransform(dpr, 0, 0, dpr, 0, 0); c.clearRect(0, 0, wide, tall); c.save(); c.translate(...mid); c.scale(scale, scale);
  c.beginPath(); c.arc(0, 0, z.out, 0, tau); c.arc(0, 0, z.hole, 0, tau, true); c.fillStyle = '#3b332c'; c.fill('evenodd');
  const m = inside(), bad = new Set([...disk.lost, ...(rows || []).flatMap((r) => r.bad.map((n) => (r.c * 2 + r.h) * m.sectors + n - 1))]), broad = Math.max(m.head, Math.min(m.pitch * 0.86, 0.9 / scale));
  if (!deep()) { for (const t of disk.sectors) if (t.h === side) for (const [r, , a, b] of t.sectors) { c.beginPath(); c.arc(0, 0, radius(t.c), a * tau, b * tau); c.strokeStyle = shade((t.c * 2 + t.h) * m.sectors + r - 1, bad); c.lineWidth = broad; c.stroke(); } } else spots(c);
  if (z.hub > z.hole) { c.beginPath(); c.arc(0, 0, z.hub, 0, tau); c.fillStyle = '#b9bec5'; c.fill(); c.beginPath(); c.rect(-2, -2, 4, 4); c.rect(5.2, -1.4, 3.6, 4.4); c.fillStyle = '#23272c'; c.fill(); }
  else { c.beginPath(); c.arc(17.5, 7, 3, 0, tau); c.fillStyle = colour('--bg') || '#111'; c.fill(); }
  for (const d of [...disk.defects, ...(pull ? [pull] : [])]) {
    if (d.kind === 'scratch') { c.beginPath(); c.moveTo(d.x, d.y); c.lineTo(d.x2, d.y2); c.lineCap = 'round'; c.lineWidth = Math.max(d.width, 1.5 / scale); c.strokeStyle = 'rgba(230,225,215,.55)'; c.stroke(); }
    else if (d.kind === 'dirt') { c.beginPath(); c.arc(d.x, d.y, Math.max(d.size / 2, 1.5 / scale), 0, tau); c.fillStyle = 'rgba(150,125,90,.75)'; c.fill(); }
    else { c.lineWidth = 1.5 / scale; c.strokeStyle = colour('--h-broken'); for (const p of [0.33, 0.66, 1]) { c.beginPath(); c.arc(d.x, d.y, (d.size / 2) * p, 0, tau); c.stroke(); } }
  }
  if (tab === 'signal' && !deep()) { c.beginPath(); c.arc(0, 0, radius(track), 0, tau); c.strokeStyle = colour('--h-served'); c.lineWidth = 2 / scale; c.stroke(); }
  if (inDrive() && !deep()) { const x = radius(drive.track) * scale, w = 6; c.save(); c.scale(1 / scale, 1 / scale); c.fillStyle = drive.motor ? colour('--h-served') : colour('--h-closed'); c.fillRect(x - w, -w, 2 * w, 2 * w); c.fillStyle = '#8d959e'; c.fillRect(x + w, -3, wide, 6); c.restore(); }
  c.restore(); if (view.k > 2) ruler(c, tall);
  const box = $('fd-legend'); box.hidden = false;
  if (deep()) { const t = near?.of === name && near.tracks[0]; box.textContent = t ? `${near.what}. The two colours are the two directions of the magnetisation; each change between them is a pulse for the head` : 'Works out what lies here…'; }
  else fill(box, disk.use ? [key('--h-waits', 'table of files'), key('--h-works', 'files'), bad.size > 0 && key('--h-broken', 'not readable'), h('span', {}, h('i', { style: 'background:rgba(160,160,160,.5)' }), 'free')] : disk.why);
}
const key = (hue, text) => h('span', {}, h('i', { style: `background:var(${hue})` }), text);
function ruler(c, tall) {
  const u = scale / 1000, bar = [1, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 2000, 5000].find((v) => v * u > 60) || 10000, y = tall - 14;
  c.fillStyle = 'rgba(0,0,0,.6)'; c.fillRect(8, y - 20, bar * u + 16, 28); c.strokeStyle = '#fff'; c.lineWidth = 2; c.beginPath(); c.moveTo(16, y); c.lineTo(16 + bar * u, y); c.stroke(); c.fillStyle = '#fff'; c.font = '11px sans-serif'; c.textAlign = 'left'; c.textBaseline = 'alphabetic'; c.fillText(bar < 1000 ? `${bar} µm` : `${bar / 1000} mm`, 16, y - 6);
}
function spots(c) {                                     // every magnetised spot where it lies; corners are worked out here, since the drawing's own numbers are too coarse
  if (!near || near.of !== name || near.side !== side) return;
  const m = inside(), half = m.head / 2; c.save(); c.setTransform(devicePixelRatio || 1, 0, 0, devicePixelRatio || 1, 0, 0);
  const at = (r, w) => [mid[0] + r * Math.cos(w) * scale, mid[1] + r * Math.sin(w) * scale], hues = ['#5a7fb8', '#c08a4e'], canvas = $('fd-canvas');
  for (const t of near.tracks) {
    const turn = (2 * Math.PI) / t.cells, shift = (cell) => { let off = 0; const k = ((cell % t.cells) + t.cells) % t.cells; for (const [a, b, o] of t.pieces) if (k >= a && k < b) off = o; return off / 1000; };
    const sheets = [new Path2D(), new Path2D()]; let cell = t.from, way = t.odd, last = t.from;
    const lay = (a, b) => { const o = t.radius - shift((a + b) / 2), p = sheets[way]; p.moveTo(...at(o - half, a * turn)); p.lineTo(...at(o + half, a * turn)); p.lineTo(...at(o + half, b * turn)); p.lineTo(...at(o - half, b * turn)); p.closePath(); };
    for (const step of t.steps) { cell += step; if (cell > last) lay(last, cell); way ^= 1; last = cell; } if (t.to > last) lay(last, t.to);
    sheets.forEach((p, n) => { c.fillStyle = hues[n]; c.fill(p); });
    const u = scale / 1000, byte = t.radius * turn * 16 * scale; c.textAlign = 'center'; c.textBaseline = 'middle';
    if (byte > 16) for (const [a, v] of t.bytes) { const [x, y] = at(t.radius, (a + 8) * turn); if (x < -20 || y < -20 || x > canvas.clientWidth + 20 || y > canvas.clientHeight + 20) continue; c.fillStyle = 'rgba(0,0,0,.62)'; c.fillRect(x - 9, y - 8, 18, 16); c.fillStyle = '#fff'; c.font = '11px monospace'; c.fillText(v.toString(16).padStart(2, '0'), x, y); const r1 = at(t.radius - half, a * turn), r2 = at(t.radius + half, a * turn); c.strokeStyle = 'rgba(255,255,255,.7)'; c.lineWidth = 1; c.beginPath(); c.moveTo(...r1); c.lineTo(...r2); c.stroke(); }
    else if (half * 2 * scale > 12) for (const [a, b, text] of t.parts) { const w = Math.max(a, t.from), e = Math.min(b, t.to); if ((e - w) * turn * t.radius * scale < text.length * 6.5) continue; const [x, y] = at(t.radius, ((w + e) / 2) * turn); c.font = '11px sans-serif'; const room = c.measureText(text).width + 8; c.fillStyle = 'rgba(0,0,0,.62)'; c.fillRect(x - room / 2, y - 8, room, 16); c.fillStyle = '#fff'; c.fillText(text, x, y); }
    for (const [a, b] of t.parts) for (const q of [a, b]) if (q > t.from && q < t.to && u > 0.3) { c.strokeStyle = '#fff'; c.lineWidth = 1.5; c.beginPath(); c.moveTo(...at(t.radius - half, q * turn)); c.lineTo(...at(t.radius + half, q * turn)); c.stroke(); }
  }
  c.restore();
}
async function closer() {
  if (!deep() || !active()) return; wants++; if (asking) return; asking = true;
  try {
    for (let done = 0; done !== wants && deep();) {
      done = wants; const of = name, box = $('fd-canvas'), at = side, next = await ask({ do: 'look', side, x: view.x, y: view.y, wide: Math.min(29, (box.clientWidth / scale) * 1.2), tall: Math.min(29, (box.clientHeight / scale) * 1.2) });
      if (of !== name || at !== side) { done = -1; continue; }
      const r = Math.hypot(view.x, view.y), t = next.tracks[0], cell = t && (((Math.atan2(view.y, view.x) / (2 * Math.PI)) * t.cells + t.cells) % t.cells), part = t && t.parts.find(([a, b]) => { const k = cell > t.to ? cell - t.cells : cell < t.from ? cell + t.cells : cell; return k >= a && k < b; });
      near = { ...next, of, side: at, what: !t ? 'No track lies here' : Math.abs(t.radius - r) > inside().head / 2 ? 'The gap between two tracks' : part ? part[2] : `Track ${t.c}, side ${at}: the gap between two sectors` }; picture();
    }
  } finally { asking = false; }
}
let soon = 0; const ahead = () => { picture(); clearTimeout(soon); soon = setTimeout(trying(closer), 70); };
const whole = () => Math.min($('fd-canvas').clientWidth, $('fd-canvas').clientHeight) / (size().out * 2 + 6);
function hold() { const r = Math.hypot(view.x, view.y), most = size().out; if (r > most) { view.x *= most / r; view.y *= most / r; } }
function zoom(by, x = view.x, y = view.y) { const was = scale; view.k = Math.min(20000 / whole(), Math.max(1, view.k * by)); const now = whole() * view.k; view.x = x - ((x - view.x) * was) / now; view.y = y - ((y - view.y) * was) / now; hold(); ahead(); }
function toSpots(x = null, y = null) { if (x === null) { const r = Math.hypot(view.x, view.y), c = Math.max(0, Math.min(inside().tracks - 1, Math.round((radius(0) - r) / inside().pitch))), w = r > 1 ? Math.atan2(view.y, view.x) : 0.05; x = radius(r > 1 ? c : 0) * Math.cos(w); y = radius(r > 1 ? c : 0) * Math.sin(w); } view.x = x; view.y = y; view.k = 1500 / whole(); ahead(); }
const place = (e) => { const b = $('fd-canvas').getBoundingClientRect(); return [(e.clientX - b.left - mid[0]) / scale, (e.clientY - b.top - mid[1]) / scale]; };
async function pick(x, y) {
  const m = inside(), c = Math.round((radius(0) - Math.hypot(x, y)) / m.pitch); if (c < 0 || c >= m.tracks || disk.blank) return; track = c;
  if (tab === 'signal') { await signal(); return; }
  const cells = near?.tracks.find((t) => t.c === c)?.cells || m.cells, next = await ask({ do: 'bytes', track: c, side, cell: (((Math.atan2(y, x) / (2 * Math.PI)) + 1) % 1) * cells }); chosen = next; await show('bytes'); picture();
}
function pictureTools() {
  const canvas = $('fd-canvas'), fit = (v) => Math.round(Math.max(-66, Math.min(66, v)) * 100) / 100; let from = null, moved = false;
  canvas.onpointerdown = (e) => {
    if (!disk || e.button > 1) return; const [x, y] = place(e); canvas.focus({ preventScroll: true }); canvas.setPointerCapture(e.pointerId);
    if (tab === 'damage' && !going() && !e.button) { if (Math.hypot(x, y) > size().out) return; pull = tool === 'scratch' ? { kind: tool, x: fit(x), y: fit(y), x2: fit(x), y2: fit(y), width: Number($('fd-wide')?.value) || 0.1 } : { kind: tool, x: fit(x), y: fit(y), size: Number($('fd-wide')?.value) || 1 }; picture(); return; }
    e.preventDefault(); from = [e.clientX, e.clientY, view.x, view.y]; moved = false;
  };
  canvas.onpointermove = (e) => {
    if (pull) { const [x, y] = place(e); if (pull.kind === 'scratch') { pull.x2 = fit(x); pull.y2 = fit(y); } else { pull.x = fit(x); pull.y = fit(y); } picture(); }
    else if (from && (moved ||= Math.hypot(e.clientX - from[0], e.clientY - from[1]) > 3)) { view.x = from[2] - (e.clientX - from[0]) / scale; view.y = from[3] - (e.clientY - from[1]) / scale; hold(); ahead(); }
  };
  canvas.onpointercancel = () => { pull = null; from = null; picture(); };
  canvas.onpointerup = trying(async (e) => {
    if (from) { const still = !moved; from = null; if (still && !e.button) await pick(...place(e)); return; }
    if (!pull) return; const made = pull; pull = null;
    if (made.kind !== 'scratch' || Math.hypot(made.x2 - made.x, made.y2 - made.y) > 0.3) await doing({ do: 'defects', defects: [...disk.defects, made] })(); picture();
  });
  canvas.onwheel = (e) => { if (!disk) return; e.preventDefault(); zoom(Math.exp(-Math.max(-240, Math.min(240, e.deltaY * (e.deltaMode ? 30 : 1))) * 0.0025), ...place(e)); };
  canvas.onkeydown = (e) => { const step = 40 / scale, go = { ArrowLeft: [-step, 0], ArrowRight: [step, 0], ArrowUp: [0, -step], ArrowDown: [0, step] }[e.key]; if (go) { view.x += go[0]; view.y += go[1]; hold(); ahead(); } else if (e.key === '+' || e.key === '=') zoom(1.5); else if (e.key === '-') zoom(1 / 1.5); else if (e.key === '0') { view.k = 1; ahead(); } else return; e.preventDefault(); };
  $('fd-in').onclick = () => zoom(2); $('fd-out').onclick = () => zoom(0.5); $('fd-whole').onclick = () => { view.k = 1; ahead(); }; $('fd-spots').onclick = () => toSpots(); $('fd-side').onchange = () => { side = Number($('fd-side').value); near = null; ahead(); if (tab === 'signal') trying(signal)(); };
  $('fd-sys').onclick = joinSystem; $('fd-erase').onclick = trying(() => clearIt('erase')); $('fd-reset').onclick = trying(() => clearIt('reset'));
  $('fd-off').onclick = trying(() => leave('disconnect'));
  $('fd-tray').onclick = trying(() => (drive.on && drive.name ? leave('eject') : insert()));
  new ResizeObserver(() => { if (disk) ahead(); }).observe(canvas);
}

// -- Files -------------------------------------------------------------------------------------------------------------------------------------------
function filesTab() {
  const add = doingFiles(async () => { const got = await pickPath({ mode: 'any', multiple: true, title: 'Files and folders for the floppy' }); return got && { do: 'add', paths: [got].flat() }; }), locked = disk.protect && 'The floppy is write-protected';
  answer(disk.free === null ? h('p', { class: 'hl-note' }, `${disk.why}.`) : stats([['files', disk.files.filter((f) => !f.folder).length], ['free', amount(disk.free)], disk.lost.length > 0 && ['sectors not readable', disk.lost.length]]),
    h('div', { class: 'btn-row' }, h('button', { class: 'primary', disabled: disk.free === null || Boolean(locked), title: locked || 'Copy files and folders to the floppy', onclick: add }, 'Add files…'), h('button', { disabled: disk.blank, onclick: trying(async () => { const path = await pickPath({ mode: 'save', title: 'Save the floppy as an image', name: `${name}.img` }); if (!path) return; const next = await ask({ do: 'save', path }); toast(next.lost ? `Saved, but ${next.lost} sectors could not be read` : 'Saved'); }) }, 'Save as an image…'),
      disk.folder && h('button', { onclick: trying(() => ask({ do: 'browse' })) }, 'Open in the file browser')), disk.folder && h('p', { class: 'hl-note' }, `On the desktop of this computer: ${disk.folder}`),
    disk.files.length > 0 && h('table', { class: 'hl-table hl-result' }, h('thead', {}, h('tr', {}, ['Name', 'Changed', 'Size', ''].map((t) => h('th', {}, t)))), h('tbody', {}, disk.files.map((f) => h('tr', {}, h('td', {}, f.name, f.bad && h('span', { class: 'hl-warn' }, ' damaged')), h('td', { class: 'fd-fix' }, f.when), h('td', { class: 'fd-fix' }, f.folder ? '' : amount(f.size)),
      h('td', {}, h('div', { class: 'btn-row' }, f.sector !== null && h('button', { title: 'Show where it lies on the disk', onclick: trying(async () => { chosen = await ask({ do: 'bytes', sector: f.sector }); side = chosen.side; await show('bytes'); toSpots(chosen.x, chosen.y); }) }, 'Show'), !f.folder && h('button', { onclick: trying(async () => { const path = await pickPath({ mode: 'save', title: 'Copy the file to', name: f.name.split('/').pop() }); if (!path) return; const next = await ask({ do: 'save', file: f.name, path }); toast(next.lost ? `Copied, but ${next.lost} sectors could not be read` : 'Copied'); }) }, 'Copy…'),
        h('button', { disabled: Boolean(locked), onclick: trying(async () => { if (await askSure(`Delete ${f.name} from the floppy?`, { ok: 'Delete' })) await doing({ do: 'delete', file: f.name })(); }) }, 'Delete'))))))));
}
const doingFiles = (get) => trying(async () => { const body = await get(); if (body) await doing(body)(); });

// -- Test --------------------------------------------------------------------------------------------------------------------------------------------------
function testTab() {
  const m = inside(), now = work && !work.done ? work : null, cell = (r, n) => (r.bad.includes(n) ? 'bad' : n <= m.sectors - r.weak ? 'good' : 'weak'), all = rows || [];
  const bad = all.reduce((n, r) => n + r.bad.length, 0), weak = all.reduce((n, r) => n + r.weak, 0);
  answer(h('div', { class: 'btn-row' }, now ? h('button', { class: 'danger', onclick: trying(() => ask({ do: 'stop' })) }, 'Stop') : h('button', { class: 'primary', disabled: disk.blank, onclick: trying(async () => { rows = []; take(await ask({ do: 'scan' })); rows = []; testTab(); follow(); }) }, 'Read the whole floppy'), now && h('span', { class: 'hl-note' }, `${num(100 * now.part, 0)} %`)),
    now && h('div', { class: 'dc-progress' }, h('i', { style: `width:${100 * now.part}%` })), !all.length && !now && h('p', { class: 'hl-note' }, 'The drive reads every track as a head does, with the speed and the place of the head that are set on the right.'),
    all.length > 0 && [stats([['tracks', `${all.length} of ${m.tracks * 2}`], ['not readable', `${bad} sectors`], ['needed another turn', weak]]), ...[0, 1].map((q) => h('figure', { class: 'dc-chart' }, h('figcaption', {}, `Side ${q}`, h('small', {}, ` track 0 to ${m.tracks - 1} from left to right, sector 1 to ${m.sectors} downward`)),
      s('svg', { viewBox: `0 0 ${m.tracks * 6} ${m.sectors * 5}`, role: 'img', class: 'fd-map', 'aria-label': `Side ${q}: ${all.filter((r) => r.h === q).reduce((n, r) => n + r.bad.length, 0)} sectors cannot be read` }, all.filter((r) => r.h === q).map((r) => Array.from({ length: m.sectors }, (_, n) => { const what = cell(r, n + 1); return s('rect', { x: r.c * 6 + 0.4, y: n * 5 + 0.4, width: 5.2, height: 4.2, class: `fd-${what}` }, s('title', {}, `Track ${r.c}, side ${q}, sector ${n + 1}: ${{ good: 'read', weak: 'read on another turn', bad: 'not readable' }[what]}`)); }))))),
      h('div', { class: 'fd-keys' }, key('--h-works', 'read'), key('--h-blocked', 'read on another turn'), key('--h-broken', 'not readable'))]);
}

// -- Signal --------------------------------------------------------------------------------------------------------------------------------------------------
async function signal() { const of = name; try { seen = await ask({ do: 'signal', track, side, at: seen?.at || 0 }); } catch (error) { seen = { problem: error.message, track }; } if (of === name && tab === 'signal') { signalTab(); picture(); } }
function signalTab() {
  const m = inside(), box = h('input', { type: 'number', min: 0, max: m.tracks - 1, value: track, 'aria-label': 'Track' }); box.onchange = () => { track = Math.max(0, Math.min(m.tracks - 1, Number(box.value) || 0)); trying(signal)(); };
  const go = (by) => () => { track = Math.max(0, Math.min(m.tracks - 1, track + by)); trying(signal)(); }, head = h('div', { class: 'btn-row' }, h('button', { title: 'The track farther out', onclick: go(-1) }, '◂'), h('label', { class: 'hl-tick' }, 'Track ', box), h('button', { title: 'The track farther in', onclick: go(1) }, '▸'), h('span', { class: 'hl-note' }, `side ${side}. A click on the disk picks a track`));
  if (!seen) { answer(head); return; } if (seen.problem) { answer(head, h('p', { class: 'hl-warn' }, `${seen.problem[0].toUpperCase()}${seen.problem.slice(1)}.`)); return; }
  const W = 440, H = 130, y = (v) => H / 2 - v * 52, top = Math.max(...seen.histogram), n = seen.histogram.length, last = n * seen.step, x = (us) => (us / last) * W;
  answer(head, stats([['height of the pulses', `${num(100 * seen.level, 0)} %`], ['spread of the pulses', `${num(seen.shift_ns, 0)} ns`], ['room to the wrong cell', `${num(Math.max(0, seen.margin), 0)} %`], seen.faint > 0 && ['pulses too weak to see', num(seen.faint, 0)]]),
    h('figure', { class: 'dc-chart' }, h('figcaption', {}, 'What the head sees', h('small', {}, ` ${num(seen.wave_us, 0)} µs of the track; the dots are pulses that the drive finds`)), s('svg', { viewBox: `0 0 ${W} ${H}`, role: 'img', 'aria-label': 'Voltage of the head over time' }, s('line', { x1: 0, x2: W, y1: H / 2, y2: H / 2, class: 'dc-grid' }), s('polyline', { class: 'dc-line', points: seen.wave.map((v, k) => `${((k / (seen.wave.length - 1)) * W).toFixed(1)},${y(v).toFixed(1)}`).join(' ') }), seen.pulses.map((p) => { const v = seen.wave[Math.min(seen.wave.length - 1, Math.round((p / 60) * (seen.wave.length - 1)))]; return s('circle', { cx: (p / 60) * W, cy: y(v), r: 3, class: 'fd-dot' }); }))),
    h('figure', { class: 'dc-chart' }, h('figcaption', {}, 'Times from pulse to pulse', h('small', {}, ` three heaps at ${[2, 3, 4].map((k) => num(k * seen.cell_us, seen.cell_us < 1 ? 1 : 0)).join(', ')} µs; where they touch, data are lost`)), s('svg', { viewBox: `0 0 ${W} ${H}`, role: 'img', 'aria-label': 'How often each time between two pulses comes' }, [2.5, 3.5].map((k) => s('line', { x1: x(k * seen.cell_us), x2: x(k * seen.cell_us), y1: 4, y2: H - 18, class: 'dc-limit' })), seen.histogram.map((v, k) => v > 0 && s('rect', { x: (k / n) * W, width: W / n - 0.5, y: H - 18 - (v / top) * (H - 26), height: (v / top) * (H - 26), class: 'dc-mark' })), [2, 3, 4].map((k) => s('text', { x: x(k * seen.cell_us), y: H - 5, 'text-anchor': 'middle' }, `${num(k * seen.cell_us, seen.cell_us < 1 ? 1 : 0)} µs`)))));
}

// -- Damage ---------------------------------------------------------------------------------------------------------------------------------------------------
const TOOLS = { magnet: ['Magnet', 'reach', 12, 60], dirt: ['Dirt', 'size', 1.5, 20], scratch: ['Scratch', 'width', 0.1, 5] };
function damageTab() {
  const [, what, usual, most] = TOOLS[tool];
  answer(h('p', { class: 'hl-note' }, 'Choose what happens to the floppy, then click on the disk, or draw a scratch. A magnet harms what is written now: writing again repairs it. Dirt and scratches stay.'),
    h('div', { class: 'btn-row dc-marks', role: 'radiogroup', 'aria-label': 'What happens' }, Object.entries(TOOLS).map(([k, [t]]) => h('button', { role: 'radio', 'aria-checked': String(k === tool), 'aria-pressed': String(k === tool), onclick: () => { tool = k; damageTab(); } }, t)), h('label', { class: 'hl-tick' }, `${what} `, h('input', { id: 'fd-wide', type: 'number', min: 0.05, max: most, step: 0.05, value: usual }), ' mm')),
    disk.lost.length > 0 && h('p', { class: 'hl-warn' }, `${disk.lost.length} sectors cannot be read now.`),
    disk.defects.length > 0 && [h('ul', { class: 'dc-list' }, disk.defects.map((d, n) => h('li', {}, h('span', {}, `${known.defects[d.kind]}, ${num(d.size ?? d.width, 2)} mm`), h('button', { title: 'Take it away', onclick: doing({ do: 'defects', defects: disk.defects.filter((_, k) => k !== n) }) }, '✕')))), h('div', { class: 'btn-row' }, h('button', { onclick: doing({ do: 'defects', defects: [] }) }, 'Undo all damage'))]);
}

// -- Bytes --------------------------------------------------------------------------------------------------------------------------------------------------
function bytesTab() {
  const m = inside(), total = m.tracks * 2 * m.sectors, read = trying(async (n) => { chosen = await ask({ do: 'bytes', sector: Math.max(0, Math.min(total - 1, n)) }); bytesTab(); }), box = h('input', { type: 'number', min: 0, max: total - 1, value: chosen?.sector ?? 0, 'aria-label': 'Sector' }); box.onchange = () => read(Number(box.value));
  const head = h('div', { class: 'btn-row' }, h('button', { title: 'The sector before', onclick: () => read((chosen?.sector ?? 1) - 1) }, '◂'), h('label', { class: 'hl-tick' }, 'Sector ', box), h('button', { title: 'The next sector', onclick: () => read((chosen?.sector ?? -1) + 1) }, '▸'), chosen?.written && h('button', { title: 'Show it on the disk', onclick: () => { side = chosen.side; near = null; toSpots(chosen.x, chosen.y); } }, 'Show on the disk'));
  if (!chosen) { answer(head, h('p', { class: 'hl-note' }, 'Click on a track of the disk, or type the number of a sector.')); return; }
  answer(head, h('p', {}, h('b', {}, chosen.text || 'Data'), h('span', { class: 'hl-note' }, ` track ${chosen.track}, side ${chosen.side}, sector ${chosen.number}`)), chosen.good ? h('pre', { class: 'dc-hex', tabindex: 0 }, chosen.lines.map((l) => l.join('  ')).join('\n')) : h('p', { class: 'hl-warn' }, chosen.written ? 'The drive cannot read this sector: its check sum is wrong, or its address is not found.' : 'This sector was never formatted.'));
}

// -- Connect ------------------------------------------------------------------------------------------------------------------------------------------------
let way = '', line = localStorage.getItem('embeddynFloppyProgram') || '';
const EXAMPLES = [['Check its files', 'fsck.fat -v -n /dev/fd0'], ['Read it all', 'dd if=/dev/fd0 of=/dev/null bs=512'], ['What it is', 'file -s /dev/fd0'], ['Make a new file system', 'mkfs.fat -v -I /dev/fd0']];
async function insert() { wait('It goes in…'); try { take(await ask({ do: 'insert' })); } finally { wait(); draw(); } await seeDrive(); }
const EJECT = 'The floppy comes out. The drive stays connected, empty', LEAVE = 'The whole drive goes: off the desktop, and away from programs and virtual machines';
function wait(says) {      // at once, while the drive works
  for (const b of [$('fd-erase'), $('fd-reset'), $('fd-tray'), $('fd-off'), $('fd-sys')]) b.disabled = Boolean(says); if (says) $('fd-said').textContent = says;
}
/** 'erase': its files go. 'reset': its damage too. Also while it is in the drive. */
async function clearIt(what, force = false) {
  const word = what === 'erase' ? 'Erase' : 'Reset';
  if (!force && !(await askSure(`${word} “${name}”?\n${what === 'erase' ? 'All its files are deleted and it is formatted anew. Damage stays.' : 'All its files are deleted, and its damage goes too: it is like a new, formatted floppy.'} This cannot be undone.`, { ok: word }))) return;
  let next; wait(what === 'erase' ? 'Erasing…' : 'Resetting…'); try { next = await ask({ do: what, force }); take(next); } finally { wait(); draw(); }
  if (next.held) { if (await askSure(`${next.held}\n${word} anyway?`, { ok: word })) await clearIt(what, true); return; }
  near = null; rows = null; seen = null; chosen = null; draw(); await show(tab); ahead(); follow(); toast(`“${name}” is empty`);
}
async function leave(what, force = false) {      // 'eject': the floppy comes out. 'disconnect': the whole drive goes
  const word = what === 'eject' ? 'Eject' : 'Disconnect'; let next; wait(`${word}ing…`);
  try { next = await ask({ do: what, force }); take(next); } finally { wait(); draw(); }
  if (next.held) { if (await askSure(`${next.held}\n${word} anyway?`, { ok: word })) await leave(what, true); return; }
  if (tab === 'connect') connectTab();
  if (disk) take(await ask({ do: 'open' })); draw(); await show(tab); ahead(); follow();
}
async function seeDrive() { draw(); await show(tab); picture(); follow(); }
const copy = (text) => h('div', { class: 'dc-command' }, h('pre', { tabindex: 0 }, text), h('button', { title: 'Copy the command', onclick: trying(async () => { await navigator.clipboard.writeText(text); toast('Copied'); }) }, 'Copy'));
const joinSystem = trying(async () => { const go = async (force) => { const next = await ask({ do: 'system', force }); drive = next.drive; if (next.held) { if (await askSure(`${next.held}\nConnect anyway?`, { ok: 'Connect' })) await go(true); } }; await go(false); draw(); await show('connect'); follow(); });
function systemBlock() {      // a drive that every program sees
  const s = drive.system, name_ = s?.device, busy = s?.waits;
  return [h('h4', {}, 'This system'), name_ ? h('p', {}, 'Every program sees the drive at ', h('b', {}, name_), '. It is in ', h('code', {}, 'ls /dev'), ' until you disconnect it.') : busy ? h('p', {}, 'Type the administrator\'s password in the window that opened…') : s && !s.failed ? h('p', {}, 'The system finds the drive…')
    : [h('p', {}, 'Plug the drive into this computer as a USB drive. Then it gets a name of its own, /dev/sd… as USB floppy drives have, and every program sees it. The system asks for the administrator\'s password.'), s?.failed && h('p', { class: 'hl-warn' }, s.note), drive.no_system ? h('p', { class: 'hl-note' }, drive.no_system) : h('div', { class: 'btn-row' }, h('button', { class: 'primary', onclick: joinSystem }, 'Connect to this system'))]];
}
function connectTab() {
  const box_ = document.activeElement?.id === 'fd-line' ? [$('fd-line').selectionStart, $('fd-line').selectionEnd] : null;
  if (!drive.on) { answer(h('p', {}, 'Put the floppy into the drive. Then it appears on the desktop of this computer, and programs and virtual machines can use the drive.'), h('div', { class: 'btn-row' }, h('button', { class: 'primary', onclick: trying(insert) }, 'Put it into the drive')), drive.why && h('p', { class: 'hl-note' }, `Not on the desktop: ${drive.why}`)); return; }
  const w = drive.ways.find((q) => q.id === way) || drive.ways[0], p = drive.program; way = w.id; line ||= EXAMPLES[0][1];
  const box = h('input', { id: 'fd-line', value: line, spellcheck: 'false', 'aria-label': 'Program with its arguments' }), go = trying(async () => { line = box.value; localStorage.setItem('embeddynFloppyProgram', line); take(await ask({ do: 'start', line })); connectTab(); follow(); }); box.oninput = () => { line = box.value; }; box.onkeydown = (e) => { if (e.key === 'Enter') go(); };
  answer(h('div', { class: 'btn-row' }, h('b', {}, drive.name ? `“${drive.name}” is in the drive` : 'The drive is connected and empty'), drive.name && h('button', { title: EJECT, onclick: trying(() => leave('eject')) }, 'Eject'), name !== drive.name && h('button', { onclick: trying(insert) }, drive.name ? `Put “${name}” in instead` : `Put “${name}” in`), h('button', { title: LEAVE, onclick: trying(() => leave('disconnect')) }, 'Disconnect')),
    stats([['read', `${num(drive.read_kb, 0)} KB`], ['written', `${num(drive.written_kb, 0)} KB`], ['track', drive.track], ['motor', drive.motor ? 'on' : 'off'], drive.retries > 0 && ['turns read again', drive.retries]]),
    drive.desk && h('p', { class: 'hl-note' }, drive.desk.folder ? `On the desktop of this computer: ${drive.desk.folder}. ` : '', drive.desk.note || (!drive.desk.folder && (drive.name ? 'It comes to the desktop…' : 'Nothing is on the desktop'))),
    systemBlock(), h('h4', {}, 'Without a password'), h('div', { class: 'btn-row dc-marks', role: 'radiogroup', 'aria-label': 'What to connect' }, drive.ways.map((q) => h('button', { role: 'radio', 'aria-checked': String(q === w), 'aria-pressed': String(q === w), onclick: () => { way = q.id; connectTab(); } }, q.name))), h('p', {}, w.text), w.problem && h('p', { class: 'hl-warn' }, w.problem),
    way === 'program' && !w.problem ? [h('div', { class: 'dc-command' }, box, p?.running ? h('button', { class: 'danger', onclick: trying(async () => { take(await ask({ do: 'end' })); connectTab(); }) }, 'Stop') : h('button', { class: 'primary', onclick: go }, 'Start')), h('div', { class: 'btn-row' }, h('span', { class: 'hl-note' }, 'For example'), EXAMPLES.map(([t, c]) => h('button', { title: c, onclick: () => { line = c; connectTab(); $('fd-line').focus(); } }, t))),
      p && [h('p', { class: p.running || !p.code ? 'hl-note' : 'hl-warn' }, p.running ? 'It runs…' : p.code ? `It ended with the code ${p.code}` : 'It ended well'), h('pre', { class: 'dc-hex dc-out', tabindex: 0 }, p.text || ' ')], h('details', {}, h('summary', {}, 'Start it from a terminal instead'), w.commands.map((t) => copy(t.replace(/(with-floppy\S*) .*/, (_, a) => `${a} ${line}`))))] : w.commands.map(copy),
    drive.log.length > 0 && h('details', { open: true }, h('summary', {}, 'What the drive met'), h('ol', { class: 'dc-log' }, drive.log.slice(-20).map((l) => h('li', {}, l)))));
  if (box_ && $('fd-line')) { $('fd-line').focus({ preventScroll: true }); $('fd-line').setSelectionRange(...box_); }
}

// -- the form -------------------------------------------------------------------------------------------------------------------------------------------------
function form() {
  const m = inside(), set = known.settings, field = (text, attrs, unit) => h('label', { class: 'hl-field' }, h('span', {}, text), h('input', { type: 'number', ...attrs }), h('small', {}, unit)), label = h('input', { maxlength: 11, 'aria-label': 'Label', placeholder: 'none' }), locked = disk.protect || going();
  const change = (what) => trying(async (e) => { const v = e.target.type === 'checkbox' ? e.target.checked : Number(e.target.value); take(await ask({ do: 'settings', [what]: v })); rows = null; draw(); await show(tab); if (tab === 'signal') await signal(); });
  const format = (quick) => trying(async () => { if (disk.files.length && !(await askSure(`Format “${name}”? Its files are lost.`, { ok: 'Format' }))) return; await doing({ do: 'format', quick, label: label.value })(); rows = null; toast('Formatted'); });
  fill($('fd-form'), h('h2', {}, name), h('p', { class: 'hl-note' }, `${m.name}: 2 sides, ${m.tracks} tracks, ${m.sectors} sectors, ${m.rpm} turns a minute`),
    h('label', { class: 'hl-tick' }, h('input', { type: 'checkbox', checked: disk.protect, onchange: (e) => doing({ do: 'protect', on: e.target.checked })() }), 'write-protected'),
    h('h3', {}, 'Format'), h('label', { class: 'hl-field' }, h('span', {}, 'Label'), label), h('div', { class: 'btn-row' }, h('button', { disabled: locked, title: 'Every track is written anew', onclick: format(false) }, 'Format'), h('button', { disabled: locked || disk.free === null, title: 'Only the table of files is emptied', onclick: format(true) }, 'Only empty it')),
    h('h3', {}, 'The drive'), field('Speed error', { min: -15, max: 15, step: 0.5, value: set.speed, onchange: change('speed') }, '%'), field('Head beside track', { min: -300, max: 300, step: 5, value: set.align, onchange: change('align') }, 'µm'), h('label', { class: 'hl-tick' }, h('input', { type: 'checkbox', checked: set.paced, onchange: change('paced') }), 'as slow as a real one'),
    (set.speed || set.align) ? h('p', { class: 'hl-note' }, 'This drive is out of adjustment. What it writes now, a good drive may not be able to read.') : null,
    h('div', { class: 'btn-row' }, h('button', { class: 'danger', disabled: inDrive() || going(), title: inDrive() ? 'Take it out of the drive first' : 'Delete this floppy', onclick: trying(async () => { if (!(await askSure(`Throw “${name}” away? This cannot be undone.`, { ok: 'Throw away' }))) return; take(await ask({ do: 'remove' })); disk = null; name = ''; if (list.length) await open(list[0].name); else draw(); }) }, 'Throw away')));
}
const DRAW = { files: filesTab, test: testTab, signal: signalTab, damage: damageTab, bytes: bytesTab, connect: connectTab };
async function show(which) {
  tab = which; $('fd-canvas').dataset.tab = tab; $('fd-tabs').replaceChildren(...TABS.map(([k, t]) => h('button', { role: 'tab', 'aria-selected': String(k === tab), class: k === tab && 'active', onclick: trying(async () => { await show(k); picture(); }) }, t)));
  if (tab === 'signal' && (!seen || seen.c !== track || seen.h !== side)) { answer(h('p', { class: 'hl-note' }, 'Reads the track…')); await signal(); return; }
  if (disk) DRAW[tab]();
}
function draw() {
  $('fd-empty').hidden = list.length > 0; $('fd-body').hidden = !list.length; $('fd-tray').hidden = $('fd-erase').hidden = $('fd-reset').hidden = !disk; $('fd-erase').disabled = going() || Boolean(disk?.protect); $('fd-reset').disabled = going(); $('fd-off').hidden = !drive.on; $('fd-sys').hidden = !drive.on || Boolean(drive.no_system) || Boolean(drive.system && !drive.system.failed); $('fd-tray').title = drive.name ? EJECT : ''; $('fd-tray').textContent = drive.on && drive.name ? 'Eject' : 'Put it into the drive'; $('fd-said').textContent = drive.on && drive.name ? `“${drive.name}” is in the drive` : drive.on ? 'The drive is connected and empty' : '';
  tree(); if (disk) { form(); picture(); }
}
function follow() { clearTimeout(timer); if (active() && (going() || drive.on)) timer = setTimeout(trying(look), going() ? 300 : drive.program?.running ? 500 : 1000); }
async function look() {
  if (!active()) return; const of = name;
  if (going()) { const next = await ask({ do: 'frame', since: rows?.length || 0 }); if (of !== name) return; rows = [...(rows || []), ...next.work.rows]; work = next.work; if (work.problem) toast(work.problem, true); if (tab === 'test') testTab(); if (work.done) form(); picture(); }
  if (drive.on && (!going() || ++polls % 4 === 0)) {
    const before = drive, next = await ask({ do: 'drive' }); drive = next.drive; if (!drive.on || drive.name !== before.name) { list = (await ask({ do: 'list' })).disks; draw(); }
    if (inDrive() && (drive.written_kb !== before.written_kb || drive.desk?.folder !== before.desk?.folder)) { take(await ask({ do: 'open' })); near = null; if (['files', 'damage'].includes(tab)) await show(tab); ahead(); }
    if (tab === 'connect' && JSON.stringify(drive) !== JSON.stringify(before)) connectTab(); if (!deep()) picture();
  }
  follow();
}
async function enter() {
  const next = await api('floppy', { do: 'list' }); if (!known) pictureTools(); known = next; list = next.disks; drive = next.drive; if (disk && !list.some((d) => d.name === name)) { disk = null; name = ''; }
  const first = list.find((d) => d.name === drive.name && !d.problem) || list.find((d) => !d.problem); if (!disk && first) await open(first.name); else if (disk) { take(await ask({ do: 'open' })); draw(); await show(tab); ahead(); } else draw(); follow();
}
$('fd-new').onclick = $('fd-new2').onclick = trying(create); $('fd-bring').onclick = trying(bring);
new MutationObserver(() => { if (active()) trying(enter)(); }).observe($('ws-floppy'), { attributes: true, attributeFilter: ['class'] });
on('theme', () => { if (disk) draw(); });
if (active()) trying(enter)();
