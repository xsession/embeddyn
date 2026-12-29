// embeddyn Lab: the Disc workspace (gui/discs.py, mechatronics/discs/). CDs, DVDs and Blu-rays are burnt here, looked at bit by bit, scratched
// with the mouse and read back; other programs can use the drive over iSCSI.
import { askSure, pickPath } from './browse.js';
import { api, on, toast } from './store.js';

const $ = (id) => document.getElementById(id);
const make = (node, attrs, children) => {
  for (const [k, v] of Object.entries(attrs)) if (k.startsWith('on')) node[k] = v; else if (v !== undefined && v !== null && v !== false) node.setAttribute(k, v === true ? '' : v);
  node.append(...children.flat(Infinity).filter((c) => c !== null && c !== undefined && c !== false));
  return node;
};
const h = (tag, attrs = {}, ...children) => make(document.createElement(tag), attrs, children);
const fill = (box, ...what) => box.replaceChildren(...what.flat(Infinity).filter((c) => c !== null && c !== undefined && c !== false && c !== ''));
const s = (tag, attrs = {}, ...children) => make(document.createElementNS('http://www.w3.org/2000/svg', tag), attrs, children);
const ask = (body) => api('disc', { name, ...body }).catch((error) => { throw new Error(error.message.replace(/^\w+Error: /, '')); });
const trying = (work) => async (...a) => { try { return await work(...a); } catch (error) { toast(error.message[0].toUpperCase() + error.message.slice(1), true); return undefined; } };
const active = () => $('ws-disc').classList.contains('active');
const num = (v, places = 1) => (v === null || v === undefined || !Number.isFinite(v) ? '—' : v.toLocaleString('en', { maximumFractionDigits: places, minimumFractionDigits: places }));
const amount = (b) => (b >= 1e9 ? `${num(b / 1e9, 2)} GB` : b >= 1e6 ? `${num(b / 1e6, b < 1e7 ? 1 : 0)} MB` : `${num(b / 1e3, b < 1e4 ? 1 : 0)} kB`);
const lasts = (t) => (t === null || t === undefined ? '—' : t >= 3600 ? `${Math.floor(t / 3600)}:${String(Math.floor(t / 60) % 60).padStart(2, '0')}:${String(Math.floor(t % 60)).padStart(2, '0')}` : `${Math.floor(t / 60)}:${String(Math.floor(t % 60)).padStart(2, '0')}`);
const colour = (what) => getComputedStyle($('ws-disc')).getPropertyValue(what).trim();
const mediumOf = (key) => known.media.find((m) => m.key === key);

let known = null, list = [], name = '', disc = null, work = null, tab = 'burn', drive = { on: false }, seen = null, rows = null, files = null, tool = 'scratch', pull = null, turn = 0, timer = 0, polls = 0, at = 0;
let plan = { source: 'pattern', paths: [], path: '', label: '', megabytes: '', speed: 0, host: 0, buffer: 4, stall_at: 0, stall: 0, protect: true, calibrate: true, follow: true, power: 1, close: false, pace: 60 };
const TABS = [['burn', 'Burn'], ['quality', 'Quality'], ['signal', 'Signal'], ['damage', 'Damage'], ['contents', 'Contents'], ['bytes', 'Bytes'], ['computer', 'Connect']];
const going = () => Boolean(work && !work.done);

// -- the discs -----------------------------------------------------------------------------------------------------------------------------------
function take(next) { if (next.discs) list = next.discs; if (next.disc) { disc = next.disc; work = disc.work; const n = list.findIndex((d) => d.name === disc.name); if (n < 0) list.push(disc); else list[n] = { ...list[n], ...disc }; if (work?.kind === 'scan' && work.done && work.rows.length) rows = work.rows; } }
async function open(to) { name = to; seenSign = null; view = { x: 0, y: 0, k: 1 }; layer = 0; close = null; chosen = null; seen = null; rows = null; files = null; plan.speed = 0; take(await ask({ do: 'open' })); layers(); draw(); follow(); if (tab !== 'burn') await show(tab); }
function tree() {
  $('dc-tree').replaceChildren(h('header', {}, h('h3', {}, `Discs (${list.length})`)), ...list.map((d) => h('button', { class: 'hl-row dc-row', 'aria-current': d.name === name && 'true', title: d.problem || `${d.kind}, ${amount(d.used)} of ${amount(d.bytes)}${d.ruined ? `\nRuined: ${d.ruined}` : d.closed ? '\nClosed' : ''}`, onclick: trying(() => open(d.name)) },
    h('i', { class: `dc-dot ${d.family || ''}`, 'aria-hidden': 'true' }), h('span', {}, d.name), h('small', {}, d.problem ? '⚠' : d.ruined ? 'ruined' : d.busy ? '●' : d.used ? `${Math.max(1, Math.round((100 * d.used) / d.bytes))} %` : 'empty'))));
}
async function create() {
  const kinds = known.media.map((m) => [m.key, m.name]);
  const pick = await new Promise((resolve) => {
    const kind = h('select', { 'aria-label': 'Kind of disc' }, kinds.map(([v, t]) => h('option', { value: v }, t))), title = h('input', { 'aria-label': 'Name', value: free('CD-R 700 MB') }), end = (v) => { box.remove(); resolve(v); };
    let own = false; title.oninput = () => { own = true; }; kind.onchange = () => { if (!own) title.value = free(kind.selectedOptions[0].textContent); };
    const fine = () => end({ medium: kind.value, name: title.value.trim() });
    const box = h('div', { class: 'picker', onmousedown: (e) => { if (e.target === box) end(null); }, onkeydown: (e) => { if (e.key === 'Escape') end(null); else if (e.key === 'Enter' && e.target === title) fine(); } }, h('div', { class: 'picker-box ask-box', role: 'dialog', 'aria-label': 'New disc' }, h('div', { class: 'picker-head' }, h('span', {}, 'New disc'), h('button', { title: 'Cancel (Esc)', onclick: () => end(null) }, '✕')),
      h('label', {}, 'Kind', kind), h('label', {}, 'Name', title), h('div', { class: 'picker-foot' }, h('button', { onclick: () => end(null) }, 'Cancel'), h('button', { class: 'primary', onclick: fine }, 'Create'))));
    document.body.append(box); kind.focus();
  });
  if (!pick) return;
  if (!pick.name) throw new Error('Give the disc a name');
  take(await api('disc', { do: 'new', ...pick })); await open(pick.name);
}
function free(text) { let n = 1; const base = text.replace(/ [\d.]+ [GM]B$/, ''); while (list.some((d) => d.name === `${base} ${n}`)) n++; return `${base} ${n}`; }

// -- the picture ------------------------------------------------------------------------------------------------------------------------------------
const DYE = { cd: ['#8fc7b8', '#4f8f86'], dvd: ['#b7a3d6', '#7b62ad'], bd: ['#b3a58c', '#77684f'] };
let scale = 1, mid = [0, 0], view = { x: 0, y: 0, k: 0 }, layer = 0, close = null, wants = 0, asking = false, chosen = null;      // view: mm in the middle of the picture, and how many times the whole disc
const DEEP = 2;                                       // pixels from track to track, from which on the marks themselves are drawn
const deep = () => disc && mediumOf(disc.medium).pitch * 1e-3 * scale >= DEEP;
const inside = () => mediumOf(disc.medium);
function picture() {
  const canvas = $('dc-canvas'), wide = canvas.clientWidth, tall = canvas.clientHeight, dpr = devicePixelRatio || 1; if (!wide || !tall || !disc) return;
  if (canvas.width !== Math.round(wide * dpr) || canvas.height !== Math.round(tall * dpr)) { canvas.width = Math.round(wide * dpr); canvas.height = Math.round(tall * dpr); }
  const c = canvas.getContext('2d'), whole = Math.min(wide, tall) / 126, tau = 2 * Math.PI; view.k = Math.max(1, view.k); if (view.k === 1) view.x = view.y = 0;
  const k = scale = whole * view.k; mid = [wide / 2 - view.x * k, tall / 2 - view.y * k]; $('dc-size-now').textContent = view.k < 10 ? `${num(view.k)}×` : `${num(view.k, 0)}×`; if (deep()) $('dc-legend').hidden = false;
  c.setTransform(dpr, 0, 0, dpr, 0, 0); c.clearRect(0, 0, wide, tall); c.setTransform(dpr * k, 0, 0, dpr * k, dpr * mid[0], dpr * mid[1]);
  if (deep()) { closeUp(c, wide, tall, dpr); return; }
  const ring = (a, b, fill) => { c.beginPath(); c.arc(0, 0, b, 0, tau); c.arc(0, 0, a, 0, tau, true); c.fillStyle = fill; c.fill(); }, [dye, dark] = DYE[disc.family];
  ring(7.5, 60, '#d5dae0'); ring(22, 59, dye);
  for (const r of disc.rings) { c.globalAlpha = (disc.layers > 1 ? 0.6 : 1) * tint(); ring(r.in, Math.max(r.out + 0.7 / k, r.in + 1 / k), dark); }
  c.globalAlpha = 1; c.setTransform(dpr, 0, 0, dpr, 0, 0); const small = grain(c, wide, tall); c.setTransform(dpr * k, 0, 0, dpr * k, dpr * mid[0], dpr * mid[1]);
  const shine = c.createConicGradient ? c.createConicGradient(0.7 + (going() && work.kind === 'burn' ? turn * 0.02 : 0), 0, 0) : null;
  if (shine) { for (const [p, a] of [[0, 0], [0.08, 0.38], [0.16, 0], [0.5, 0], [0.58, 0.3], [0.66, 0], [1, 0]]) shine.addColorStop(p, `rgba(255,255,255,${a})`); ring(22, 59, shine); }
  c.strokeStyle = 'rgba(0,0,0,.28)'; c.lineWidth = 1 / k; for (const r of [7.5, 17, 22, 60]) { c.beginPath(); c.arc(0, 0, r, 0, tau); c.stroke(); }
  if (work?.kind !== 'burn' || work.done) turn = 0;
  c.save(); c.rotate(turn);
  for (const d of [...disc.defects, ...(pull ? [pull] : [])]) {
    if (d.kind === 'scratch') { c.beginPath(); c.moveTo(d.x, d.y); c.lineTo(d.x2, d.y2); c.strokeStyle = 'rgba(20,22,26,.75)'; c.lineCap = 'round'; c.lineWidth = Math.max(d.width, 1.3 / k); c.stroke(); }
    else if (d.kind === 'print') { c.strokeStyle = 'rgba(40,36,30,.4)'; c.lineWidth = 0.3; for (let r = 0.8; r < d.size / 2; r += 1) { c.beginPath(); c.ellipse(d.x, d.y, r, r * 1.1, 0.4, 0, tau); c.stroke(); } }
    else { c.beginPath(); c.arc(d.x, d.y, Math.max(d.size / 2, 1.5 / k), 0, tau); c.fillStyle = 'rgba(20,22,26,.8)'; c.fill(); }
  }
  c.restore();
  const spot = (r, fill) => { c.beginPath(); c.arc(r, 0, 5 / k, 0, tau); c.fillStyle = fill; c.fill(); c.strokeStyle = '#fff'; c.lineWidth = 1.5 / k; c.stroke(); };
  if (going() && work.kind === 'burn') { c.strokeStyle = 'rgba(0,0,0,.35)'; c.lineWidth = 3 / k; c.beginPath(); c.moveTo(20, 0); c.lineTo(62, 0); c.stroke(); spot(work.radius, work.phase === 'write' && !work.waits ? colour('--h-broken') : colour('--h-closed')); }
  else if (tab === 'signal' && seen) { c.beginPath(); c.arc(0, 0, seen.radius, 0, tau); c.strokeStyle = colour('--h-broken'); c.lineWidth = 2 / k; c.stroke(); }
  if (view.k > 2) { c.setTransform(dpr, 0, 0, dpr, 0, 0); ruler(c, tall); }
  $('dc-legend').hidden = !small; if (small) $('dc-legend').textContent = 'The marks are smaller than the dots of the screen here: a drawn grain stands for them. Go closer to see the real ones';
}
const tint = () => 1 - 0.65 * Math.min(1, Math.max(0, (Math.log2(inside().pitch * 1e-3 * scale) + 3) / 4));      // the shade of written tracks: from far a full tone, near by their marks and the land between
function ruler(c, tall) {
  const u = scale / 1000, bar = [0.1, 0.2, 0.5, 1, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 2000, 5000].find((v) => v * u > 60) || 10000, y = tall - 14;
  c.fillStyle = 'rgba(0,0,0,.6)'; c.fillRect(8, y - 20, bar * u + 16, 28); c.strokeStyle = '#fff'; c.lineWidth = 2; c.beginPath(); c.moveTo(16, y); c.lineTo(16 + bar * u, y); c.stroke(); c.fillStyle = '#fff'; c.font = '11px sans-serif'; c.textAlign = 'left'; c.textBaseline = 'alphabetic'; c.fillText(bar < 1000 ? `${bar} µm` : `${bar / 1000} mm`, 16, y - 6);
}
// Marks that are too small for the screen, or not worked out yet: grain as strong as chance makes it when so many marks share a dot.
let tiles = null;
function grain(c, wide, tall) {
  const m = inside(), per = (m.pitch * m.cell * (disc.family === 'bd' ? 7 : 10)) / 1000, rings = disc.rings.filter((q) => q.layer === layer && q.out > q.in); if (!rings.length) return false;      // um² of the disc for a mark and its gap
  if (!tiles) {
    let seed = 7; const chance = () => { seed = (seed * 16807) % 2147483647; return seed / 2147483647; };
    tiles = h('canvas', { width: 512, height: 512 }); const t = tiles.getContext('2d'), q = t.createImageData(512, 512);
    for (let k = 0; k < q.data.length; k += 4) { const v = chance() + chance() + chance() - 1.5; q.data[k] = q.data[k + 1] = q.data[k + 2] = v < 0 ? 0 : 255; q.data[k + 3] = Math.min(255, Math.abs(v) * 340); } t.putImageData(q, 0, 0);
  }
  const step = Math.floor(Math.log2(scale)), part = Math.log2(scale) - step; let drawn = false; c.save(); c.beginPath();
  for (const q of rings) { c.moveTo(mid[0] + q.out * scale, mid[1]); c.arc(mid[0], mid[1], q.out * scale, 0, 7); c.moveTo(mid[0] + q.in * scale, mid[1]); c.arc(mid[0], mid[1], q.in * scale, 7, 0, true); } c.clip('evenodd');
  for (const [k, share] of [[step, 1 - part], [step - 1, part]]) {                       // it grows with the disc, and finer grain comes in
    const cell = scale / 2 ** k, um = 1000 / 2 ** k, strong = share * Math.min(0.28, 0.28 / Math.sqrt((um * um) / per)); if (strong < 0.012) continue;
    const size = 512 * cell, at = [((mid[0] % size) + size) % size - size, ((mid[1] % size) + size) % size - size]; drawn = true;
    c.save(); c.globalAlpha = strong; c.imageSmoothingEnabled = false; c.translate(...at); c.scale(cell, cell); c.fillStyle = c.createPattern(tiles, 'repeat'); c.fillRect(0, 0, (wide - at[0]) / cell, (tall - at[1]) / cell); c.restore();
  }
  c.restore(); return drawn;
}
// at this size the disc is a few tracks: each lies along the turn, its marks are where the laser made them
function closeUp(c, wide, tall, dpr) {
  const m = inside(), u = scale / 1000, [dye, dark] = DYE[disc.family]; c.setTransform(dpr, 0, 0, dpr, 0, 0); c.fillStyle = dye; c.fillRect(0, 0, wide, tall);
  c.globalAlpha = tint(); c.fillStyle = dark; for (const q of disc.rings) if (q.layer === layer) { c.beginPath(); c.arc(...mid, q.out * scale, 0, 7); c.arc(...mid, q.in * scale, 7, 0, true); c.fill('evenodd'); } c.globalAlpha = 1; grain(c, wide, tall);
  if (close && close.of === name) {
    const long = (close.wide + close.tall), px = m.pitch * u; c.save(); c.translate(wide / 2 + (close.x - view.x) * scale, tall / 2 + (close.y - view.y) * scale); c.scale(u, u);
    c.beginPath(); c.rect(-close.wide / 2, -close.tall / 2, close.wide, close.tall); c.clip(); c.rotate(close.angle);
    const ready = close.tracks.filter((t) => !t.waits); c.fillStyle = dye; for (const t of ready) c.fillRect(t.off - m.pitch * 0.51, -long, m.pitch * 1.02, 2 * long);
    c.fillStyle = 'rgba(255,255,255,.16)'; for (const t of ready) c.fillRect(t.off - m.pitch * 0.24, -long, m.pitch * 0.48, 2 * long);
    const picked = chosen && layer === chosen.layer && ready.find((t) => t.sector === chosen.sector); if (picked) { c.fillStyle = 'rgba(255,255,255,.22)'; c.fillRect(picked.off - m.pitch * 0.5, -long, m.pitch, 2 * long); }
    c.fillStyle = dark; c.beginPath();
    for (const t of ready) { const half = Math.max(m.pitch * 0.2 * Math.max(0.3, t.depth), Math.min(0.4 / u, m.pitch * 0.3)); for (const [a, b] of t.marks) if (px < 7) c.rect(t.off - half, a, 2 * half, b - a); else c.roundRect(t.off - half, a, 2 * half, b - a, Math.min(half, (b - a) / 2)); } c.fill();
    if (close.cell * u > 5) for (const t of ready) { c.fillStyle = '#fff'; c.textAlign = 'center'; c.textBaseline = 'middle'; for (const [a, b] of t.marks) { c.save(); c.translate(t.off, (a + b) / 2); c.scale(1 / u, 1 / u); c.rotate(-close.angle); c.font = '10px sans-serif'; c.fillText(`${Math.round((b - a) / close.cell)}T`, 0, 0); c.restore(); } }
    c.restore();
  }
  for (const d of disc.defects) if (d.kind === 'scratch') { c.beginPath(); c.moveTo(mid[0] + d.x * scale, mid[1] + d.y * scale); c.lineTo(mid[0] + d.x2 * scale, mid[1] + d.y2 * scale); c.strokeStyle = 'rgba(20,22,26,.35)'; c.lineWidth = d.width * scale; c.stroke(); }
    else { c.beginPath(); c.arc(mid[0] + d.x * scale, mid[1] + d.y * scale, (d.size / 2) * scale, 0, 7); c.fillStyle = 'rgba(20,22,26,.35)'; c.fill(); }
  const spot = (m.spot * u) / 2; if (spot > 2) { c.lineWidth = 2; c.strokeStyle = colour('--h-broken'); c.beginPath(); c.arc(wide - spot - 12, tall - spot - 12, spot, 0, 7); c.stroke(); } ruler(c, tall);
  const near = close?.of === name && close.tracks.length ? close.tracks.reduce((a, b) => (Math.abs(a.off) < Math.abs(b.off) ? a : b)) : null;
  $('dc-legend').textContent = near ? `${num(close.radius, 3)} mm from the axis${near.sector === null ? '' : `, sector ${num(near.sector, 0)}: ${near.what}`}. ${spot > 2 ? 'The circle is the reading light' : 'Go closer to measure single marks'}${close.more ? '. More marks are being worked out' : ''}` : 'Works out what lies here…';
}
async function closer() {                              // one question at a time; the newest view wins
  if (!deep() || !active()) return; wants++; if (asking) return; asking = true;
  try {
    for (let done = 0; done !== wants && deep();) {
      done = wants; const of = name, box = $('dc-canvas'), u = scale / 1000;
      const wide = Math.min(2000, Math.max(0.6, (box.clientWidth / u) * 1.15)), tall = Math.min(2000, Math.max(0.6, (box.clientHeight / u) * 1.15)), next = await ask({ do: 'zoom', x: view.x, y: view.y, wide, tall, layer });
      if (of !== name) { done = -1; continue; }
      close = { ...next, of, wide, tall }; picture(); if (next.more && done === wants) wants++;
    }
  } finally { asking = false; }
}
let seenSign = null;                     // the state of the disc in the drive that the page shows
let soon = 0; const ahead = () => { picture(); clearTimeout(soon); soon = setTimeout(trying(closer), 70); };
function zoom(by, x = null, y = null) {               // the place under the mouse stays where it is
  const box = $('dc-canvas'), whole = Math.min(box.clientWidth, box.clientHeight) / 126, most = 16 / (inside().cell * 1e-6) / whole, was = scale; if (x === null) { x = view.x; y = view.y; }
  view.k = Math.min(most, Math.max(1, view.k * by)); const now = whole * view.k; view.x = x - ((x - view.x) * was) / now; view.y = y - ((y - view.y) * was) / now; hold(); ahead();
}
function hold() { const r = Math.hypot(view.x, view.y); if (r > 60) { view.x *= 60 / r; view.y *= 60 / r; } }
function toMarks() {                                    // to the marks near what is looked at, or where the first file lies
  const r = Math.hypot(view.x, view.y), on_ = disc.rings.filter((q) => q.layer === layer), here = on_.some((q) => r >= q.in && r <= q.out), box = $('dc-canvas');
  if (!here || view.k < 1.5) { const a = on_[0]; view.x = a ? Math.min(a.in + 0.02, (a.in + a.out) / 2) : disc.inner + 1; view.y = 0; }
  view.k = 30 / (inside().pitch * 1e-3) / (Math.min(box.clientWidth, box.clientHeight) / 126); ahead();
}
async function pickSector(x, y) {
  if (!close || close.of !== name) return; const dx = (x - close.x) * 1000, dy = (y - close.y) * 1000, off = dx * Math.cos(close.angle) + dy * Math.sin(close.angle), t = close.tracks.reduce((a, b) => (Math.abs(a.off - off) < Math.abs(b.off - off) ? a : b));
  if (t.sector !== null) await readSector(t.sector);
}
async function readSector(sector) { const of = name, next = await ask({ do: 'bytes', sector }); if (of !== name) return; chosen = next; if (tab !== 'bytes') await show('bytes'); else bytesTab(); picture(); }
function bytesTab() {
  const at_ = h('input', { type: 'number', min: 0, max: Math.floor(disc.bytes / 2048) - 1, value: chosen?.sector ?? 0, 'aria-label': 'Sector' }), go = (n) => trying(readSector)(Math.max(0, Math.min(Math.floor(disc.bytes / 2048) - 1, n))); at_.onchange = () => go(Number(at_.value));
  const head = h('div', { class: 'btn-row' }, h('button', { title: 'The sector before', onclick: () => go((chosen?.sector ?? 1) - 1) }, '◂'), h('label', { class: 'hl-tick' }, 'Sector ', at_), h('button', { title: 'The next sector', onclick: () => go((chosen?.sector ?? -1) + 1) }, '▸'), chosen && h('button', { title: 'Show its marks on the disc', onclick: () => { layer = chosen.layer; view.x = chosen.radius; view.y = 0; view.k = 30 / (inside().pitch * 1e-3) / (Math.min($('dc-canvas').clientWidth, $('dc-canvas').clientHeight) / 126); layers(); ahead(); } }, 'Show on the disc'));
  if (!chosen) { answer(head, h('p', { class: 'hl-note' }, 'Press Marks above the disc and click on a track, or type the number of a sector.')); return; }
  answer(head, h('p', {}, h('b', {}, chosen.text), chosen.size !== undefined && `, bytes ${num(chosen.from, 0)} to ${num(Math.min(chosen.size, chosen.from + 2048) - 1, 0)} of ${num(chosen.size, 0)}`, h('span', { class: 'hl-note' }, ` ${num(chosen.radius, 2)} mm from the axis${chosen.how ? `, written at ${num(chosen.how.speed)}x` : ''}`)),
    chosen.lines.length > 0 && h('pre', { class: 'dc-hex', tabindex: 0 }, chosen.lines.map(([a, b, c]) => `${a}  ${b}  ${c}`).join('\n')));
}
const layers = () => { const box = $('dc-layer'); box.hidden = !disc || disc.layers < 2; box.value = String(layer); };
const place = (e) => { const b = $('dc-canvas').getBoundingClientRect(); return [(e.clientX - b.left - mid[0]) / scale, (e.clientY - b.top - mid[1]) / scale]; };
function pictureTools() {
  const canvas = $('dc-canvas'), fit = (v) => Math.round(Math.max(-60, Math.min(60, v)) * 100) / 100;
  let from = null, moved = false;
  canvas.onpointerdown = (e) => {
    if (!disc || e.button > 1) return;
    const [x, y] = place(e); canvas.focus({ preventScroll: true });
    if (tab === 'damage' && !going() && !e.button) { if (Math.hypot(x, y) > 60) return; canvas.setPointerCapture(e.pointerId); pull = tool === 'scratch' ? { kind: 'scratch', x: fit(x), y: fit(y), x2: fit(x), y2: fit(y), width: Number($('dc-width')?.value) || 0.15 } : { kind: tool, x: fit(x), y: fit(y), size: tool === 'print' ? 14 : Number($('dc-size')?.value) || 1 }; picture(); return; }
    e.preventDefault(); canvas.setPointerCapture(e.pointerId); from = [e.clientX, e.clientY, view.x, view.y]; moved = false;
  };
  canvas.onpointermove = (e) => {
    if (pull) { const [x, y] = place(e); if (pull.kind === 'scratch') { pull.x2 = fit(x); pull.y2 = fit(y); } else { pull.x = fit(x); pull.y = fit(y); } picture(); }
    else if (from && (moved ||= Math.hypot(e.clientX - from[0], e.clientY - from[1]) > 3)) { view.x = from[2] - (e.clientX - from[0]) / scale; view.y = from[3] - (e.clientY - from[1]) / scale; hold(); ahead(); }
  };
  canvas.onwheel = (e) => { if (!disc) return; e.preventDefault(); zoom(Math.exp(-Math.max(-240, Math.min(240, e.deltaY * (e.deltaMode ? 30 : 1))) * 0.0025), ...place(e)); };
  canvas.ondblclick = (e) => { if (disc && tab !== 'damage' && !deep()) zoom(4, ...place(e)); };
  canvas.onkeydown = (e) => { const step = 40 / scale, go = { ArrowLeft: [-step, 0], ArrowRight: [step, 0], ArrowUp: [0, -step], ArrowDown: [0, step] }[e.key]; if (go) { view.x += go[0]; view.y += go[1]; hold(); ahead(); } else if (e.key === '+' || e.key === '=') zoom(1.5); else if (e.key === '-') zoom(1 / 1.5); else if (e.key === '0') { view.k = 1; ahead(); } else return; e.preventDefault(); };
  $('dc-tray').onclick = trying(() => (drive.on && drive.name ? leave('eject') : putIn()));
  $('dc-sys').onclick = joinSystem; $('dc-erase').onclick = trying(() => clearIt('erase')); $('dc-reset').onclick = trying(() => clearIt('reset'));
  $('dc-off').onclick = trying(() => leave('unshare'));
  $('dc-in').onclick = () => zoom(2); $('dc-out').onclick = () => zoom(0.5); $('dc-whole').onclick = () => { view.k = 1; ahead(); }; $('dc-tracks').onclick = toMarks; $('dc-layer').onchange = () => { layer = Number($('dc-layer').value); close = null; ahead(); };
  canvas.onpointercancel = () => { pull = null; from = null; picture(); };
  canvas.onpointerup = trying(async (e) => { if (from) { const still = !moved; from = null; if (still && !e.button) { const [x, y] = place(e); if (deep()) await pickSector(x, y); else if (tab === 'signal' && Math.hypot(x, y) < 60) await signal(Math.hypot(x, y)); } return; } if (!pull) return; const made = pull; pull = null; try { if (made.kind !== 'scratch' || Math.hypot(made.x2 - made.x, made.y2 - made.y) > 0.3) { take(await ask({ do: 'change', defects: [...disc.defects, made] })); rows = null; seen = null; damageTab(); } } finally { picture(); } });
  let last = 0;
  const spin = (t) => { if (active() && going() && work.kind === 'burn') { turn = (turn + (Math.min(100, t - last) / 1000) * (work.rpm / 60) * 0.15) % (2 * Math.PI); picture(); } last = t; requestAnimationFrame(spin); };
  requestAnimationFrame(spin);
  new ResizeObserver(() => { if (disc) ahead(); }).observe(canvas);
}

// -- charts -----------------------------------------------------------------------------------------------------------------------------------------------
function chart({ title, unit = '', x, y, limit, xs, xl, low = 0, high, say, dots = false, places = 1 }) {
  const W = 440, H = 120, L = 44, B = 20, T = 8, fine = y.filter((v) => Number.isFinite(v));
  const top = high ?? Math.max(low + 1e-6, limit && limit < 3 * Math.max(...fine) ? limit * 1.1 : 0, ...fine.map((v) => v * 1.08)), x0 = xs ? xs[0] : x[0] ?? 0, x1 = Math.max(xs ? xs[1] : x[x.length - 1] ?? 1, x0 + 1e-6);
  const px = (v) => L + ((v - x0) / (x1 - x0)) * (W - L - 8), py = (v) => H - B - ((v - low) / (top - low)) * (H - B - T);
  const line = h('i'), tip = h('div', { class: 'hl-tip', hidden: true }), svg = s('svg', { viewBox: `0 0 ${W} ${H}`, role: 'img', 'aria-label': title },
    [0, 0.5, 1].map((p) => [s('line', { x1: L, x2: W - 8, y1: py(low + p * (top - low)), y2: py(low + p * (top - low)), class: 'dc-grid' }), s('text', { x: L - 5, y: py(low + p * (top - low)) + 3, 'text-anchor': 'end' }, num(low + p * (top - low), top - low < 4 ? 2 : top - low < 30 ? 1 : 0))]),
    [0, 0.5, 1].map((p) => s('text', { x: px(x0 + p * (x1 - x0)), y: H - 5, 'text-anchor': p === 0 ? 'start' : p === 1 ? 'end' : 'middle' }, xl(x0 + p * (x1 - x0)))),
    limit && limit <= top && [s('line', { x1: L, x2: W - 8, y1: py(limit), y2: py(limit), class: 'dc-limit' }), s('text', { x: W - 10, y: py(limit) - 3, 'text-anchor': 'end' }, `limit ${num(limit, 0)}`)],
    s('polyline', { class: 'dc-line', points: x.map((v, n) => (Number.isFinite(y[n]) ? `${px(v).toFixed(1)},${py(Math.min(top, y[n])).toFixed(1)}` : '')).join(' ') }), dots && x.map((v, n) => s('circle', { cx: px(v), cy: py(Math.min(top, y[n])), r: 2.6, class: 'dc-point' })));
  const cursor = s('line', { y1: T, y2: H - B, class: 'dc-cursor', visibility: 'hidden' }); svg.append(cursor);
  svg.onpointermove = (e) => { if (!x.length) return; const b = svg.getBoundingClientRect(), v = x0 + (((e.clientX - b.left) / b.width) * W - L) / (W - L - 8) * (x1 - x0); let n = 0; x.forEach((q, i) => { if (Math.abs(q - v) < Math.abs(x[n] - v)) n = i; });
    cursor.setAttribute('x1', px(x[n])); cursor.setAttribute('x2', px(x[n])); cursor.setAttribute('visibility', 'visible'); tip.hidden = false; tip.textContent = `${xl(x[n])}: ${num(y[n], places)}${unit && ` ${unit}`}${say ? ` ${say(n)}` : ''}`; tip.style.left = `${Math.min(70, (px(x[n]) / W) * 100)}%`; };
  svg.onpointerleave = () => { tip.hidden = true; cursor.setAttribute('visibility', 'hidden'); };
  return h('figure', { class: 'dc-chart' }, h('figcaption', {}, title, unit && h('small', {}, ` ${unit}`)), svg, tip, line);
}
const stats = (pairs) => h('div', { class: 'hl-stats' }, pairs.filter(Boolean).map(([what, value]) => h('div', {}, h('b', {}, value), h('span', {}, what))));

// -- Burn ---------------------------------------------------------------------------------------------------------------------------------------------------
const PHASE = { prepare: 'Spins up', calibrate: 'Finds the laser power', 'lead-in': 'Writes the lead-in', write: 'Writes', close: 'Writes the end', done: 'Finished', failed: 'Failed' };
function burnTab() {
  const w = work?.kind === 'burn' ? work : null;
  if (!w) { answer(h('p', { class: 'hl-note' }, disc.ruined ? `This disc is ruined: ${disc.ruined}.` : disc.closed ? 'This disc is closed: nothing can be added.' : disc.free <= 0 ? 'The disc is full.' : disc.used ? `${amount(disc.free)} are free. Choose what to write on the right.` : 'The disc is empty. Choose what to write on the right, then press Burn.'),
    disc.tracks.length > 0 && tracks()); return; }
  const t = w.trail, log = h('ol', { class: 'dc-log' }, w.log.map((l) => h('li', {}, h('time', {}, lasts(l.t)), l.text)));
  answer(h('div', { class: 'dc-progress', role: 'progressbar', 'aria-valuenow': Math.round((100 * w.at) / w.sectors) }, h('i', { style: `width:${(100 * w.at) / w.sectors}%` })),
    stats([[w.problem || w.failed || (w.waits ? 'Waits for data' : PHASE[w.phase]), `${num((100 * w.at) / w.sectors, 0)} %`], ['time of the drive', lasts(w.t)], w.left !== null && ['left', lasts(w.left)], ['speed', w.speed ? `${num(w.speed)}x, ${num(w.rate)} MB/s` : '—'], ['turns a minute', num(w.rpm, 0)], ['laser', w.mw ? `${num(w.mw)} mW` : '—'], ['buffer', `${num(100 * w.fill, 0)} %`], w.links > 0 && ['stops with a link', w.links]]),
    t.length > 1 && h('div', { class: 'hl-two' }, chart({ title: 'Writing speed', unit: 'x', x: t.map((r) => r.t), y: t.map((r) => r.speed), xl: lasts }), chart({ title: 'Motor', unit: 'turns a minute', x: t.map((r) => r.t), y: t.map((r) => r.rpm), xl: lasts, places: 0 }), chart({ title: 'Laser', unit: 'mW', x: t.map((r) => r.t), y: t.map((r) => r.mw), xl: lasts }), chart({ title: 'Buffer', unit: '%', x: t.map((r) => r.t), y: t.map((r) => 100 * r.fill), high: 100, xl: lasts, places: 0 })),
    w.opc && h('details', {}, h('summary', {}, `Laser power by test marks: ${num(w.opc.mw)} mW`), h('table', { class: 'hl-table hl-result' }, h('tr', {}, ['Power', 'Asymmetry', 'Jitter'].map((x) => h('th', { class: 'num' }, x))), w.opc.rows.map((r) => h('tr', {}, h('td', { class: 'num' }, `${num(r.mw)} mW`), h('td', { class: 'num' }, `${num(r.asymmetry)} %`), h('td', { class: 'num' }, `${num(r.jitter)} %`))))),
    log);
}
const tracks = () => h('table', { class: 'hl-table hl-result' }, h('tr', {}, h('th', {}, 'Track'), h('th', {}, 'Written'), h('th', { class: 'num' }, 'Size')), disc.tracks.map((t) => h('tr', {}, h('td', {}, t.title), h('td', {}, t.when), h('td', { class: 'num' }, amount(t.mb * 1e6)))));
async function burn() {
  const keys = ['speed', 'host', 'stall_at', 'stall', 'buffer', 'protect', 'calibrate', 'follow', 'power', 'close'], settings = Object.fromEntries(keys.map((k) => [k, plan[k]]));
  settings.speed ||= mediumOf(disc.medium).speeds.at(-1);
  take(await ask({ do: 'burn', source: plan.source, paths: plan.paths, path: plan.path, label: plan.label, megabytes: plan.megabytes || undefined, settings, pace: plan.pace })); rows = null; seen = null; files = null; tab = 'burn'; draw(); follow();
}

// -- Quality -----------------------------------------------------------------------------------------------------------------------------------------------------
function qualityTab() {
  const [what, limit] = known.limits[disc.family], button = h('button', { class: 'primary', disabled: going() || !disc.used, onclick: trying(async () => { rows = null; take(await ask({ do: 'scan', points: 30 })); draw(); follow(); }) }, rows ? 'Measure again' : 'Measure the disc');
  if (going() && work.kind === 'scan') { answer(h('p', {}, `Measures from the middle to the rim: ${num(100 * work.part, 0)} %`), h('div', { class: 'dc-progress' }, h('i', { style: `width:${100 * work.part}%` })), h('button', { onclick: trying(async () => { await ask({ do: 'stop' }); }) }, 'Stop')); return; }
  const head = h('div', { class: 'btn-row' }, button, h('span', { class: 'hl-note' }, disc.used ? 'Reads blocks from the middle to the rim, and those below scratches, and counts their errors.' : 'Nothing is written yet.'));
  if (!rows) { answer(head, work?.problem && h('p', { class: 'hl-warn' }, work.problem)); return; }
  const every = rows.flatMap((r) => (r.below ? [r, { ...r, ...r.below, under: true }] : [r])).sort((a, b) => a.sector - b.sector), lost = every.reduce((a, r) => a + r.lost, 0), x = every.map((r) => r.gb), xl = (v) => amount(v * 1e9), place_ = (n) => (every[n].under ? '(under a mark on the disc)' : ''), worst = Math.max(...every.map((r) => r.count)), jit = Math.max(...every.map((r) => r.jitter));
  const verdict = lost ? `Damaged: ${lost} of the sectors that were read are lost` : worst > limit ? 'Readable, but worse than the standard allows' : worst > limit / 2 ? 'Readable. Not much is left to the limit' : 'Good';
  answer(head, h('h3', { class: lost || worst > limit ? 'hl-warn' : '' }, verdict), stats([['worst jitter', `${num(jit)} %`], [`most ${what}`, num(worst, 0)], ['places read', every.length], ['sectors lost', lost]]),
    h('div', { class: 'hl-two' }, chart({ title: what, x, y: every.map((r) => r.count), limit, xl, say: place_, dots: true }), chart({ title: 'Jitter', unit: '%', x, y: every.map((r) => r.jitter), xl, say: place_, dots: true }), chart({ title: 'Asymmetry', unit: '%', x, y: every.map((r) => r.asymmetry), low: Math.min(-5, ...every.map((r) => r.asymmetry * 1.1)), high: Math.max(5, ...every.map((r) => r.asymmetry * 1.1)), xl, say: place_, dots: true }), chart({ title: 'Written at', unit: 'x', x, y: every.map((r) => r.speed), xl, dots: true })),
    h('details', {}, h('summary', {}, 'As a table'), h('table', { class: 'hl-table hl-result' }, h('tr', {}, ['At', 'Radius', 'Jitter', 'Asymmetry', what, 'Second code', 'Lost'].map((t) => h('th', { class: 'num' }, t))), every.map((r) => h('tr', {}, [amount(r.gb * 1e9), `${num(r.radius)} mm`, `${num(r.jitter)} %`, `${num(r.asymmetry)} %`, num(r.count, 0), num(r.second, 0), r.lost].map((v) => h('td', { class: 'num' }, v)))))));
}

// -- Signal ---------------------------------------------------------------------------------------------------------------------------------------------------------
async function signal(radius) { if (radius) at = radius; const of = name, next = await ask({ do: 'signal', radius: at || disc.inner + 1, speed: Number($('dc-read')?.value) || 1 }); if (of !== name) return; seen = next; picture(); if (tab === 'signal') signalTab(); }
function eyeOf(grid) {
  const high = grid.length, wide = grid[0].length, canvas = h('canvas', { width: wide, height: high, class: 'dc-eye', role: 'img', 'aria-label': 'Eye pattern' }), c = canvas.getContext('2d'), img = c.createImageData(wide, high), top = Math.max(...grid.flat());
  const ink = [51, 141, 237];
  grid.forEach((row, y) => row.forEach((v, x) => { const n = 4 * ((high - 1 - y) * wide + x), a = Math.pow(v / top, 0.45); img.data[n] = ink[0] + a * a * 190; img.data[n + 1] = ink[1] + a * a * 100; img.data[n + 2] = ink[2]; img.data[n + 3] = 255 * Math.min(1, a * 1.3); }));
  c.putImageData(img, 0, 0); return canvas;
}
function lengthsOf(z) {
  const W = 440, H = 130, step = (W - 20) / 130, top = Math.max(...z.lengths.flat()), px = (t) => 10 + ((t - 1.5) / 13) * (W - 20), last = z.longest + 1, from = z.shortest;
  const bars = (row, up) => row.map((v, n) => v > 0 && s('rect', { x: 10 + n * step, width: step, y: up ? 58 - (54 * Math.sqrt(v / top)) : 72, height: 54 * Math.sqrt(v / top), class: up ? 'dc-mark' : 'dc-gap' }));
  return h('figure', { class: 'dc-chart' }, h('figcaption', {}, 'Lengths of marks (above) and gaps (below)', h('small', {}, ' in channel bits; height as the square root of the number')), s('svg', { viewBox: `0 0 ${W} ${H}`, role: 'img', 'aria-label': 'How long marks and gaps are' }, bars(z.lengths[0], true), bars(z.lengths[1], false), Array.from({ length: last - from }, (_, n) => n + from).map((t) => s('text', { x: px(t), y: 69, 'text-anchor': 'middle' }, t))));
}
function signalTab() {
  const speed = h('select', { id: 'dc-read', 'aria-label': 'Reading speed' }, [1, 2, 4, 8, 16].map((v) => h('option', { value: v, selected: v === (Number($('dc-read')?.value) || 1) }, `${v}x`))); speed.onchange = trying(() => signal());
  const head = h('div', { class: 'btn-row' }, h('span', { class: 'hl-note' }, disc.used ? 'Click on the disc to look at that radius.' : 'Nothing is written yet.'), h('label', { class: 'hl-tick' }, 'Reading speed ', speed));
  if (!seen) { answer(head); return; }
  const W = 440, line = seen.trace.map((v, n) => `${(n / seen.trace.length) * W},${35 - v * 30}`).join(' ');
  answer(head, stats([[`at ${num(seen.radius)} mm`, `sector ${num(seen.sector, 0)}`], ['jitter', `${num(seen.jitter)} %`], ['asymmetry', `${num(seen.asymmetry)} %`], [seen.unit[0], num(seen.count, 0)], ['sectors lost', seen.lost], ['written with', `${num(seen.mw)} mW at ${num(seen.written.speed)}x`], ['focus off by', `${num(seen.defocus, 2)} µm`], ['tilt', `${num(seen.tilt, 2)}°`]]),
    h('div', { class: 'hl-two' }, h('figure', { class: 'dc-chart' }, h('figcaption', {}, 'Eye pattern', h('small', {}, ' six channel bits wide, after the equalizer')), eyeOf(seen.eye)), lengthsOf(seen), h('figure', { class: 'dc-chart dc-long' }, h('figcaption', {}, 'Signal', h('small', {}, ' 90 channel bits')), s('svg', { viewBox: `0 0 ${W} 70`, role: 'img', 'aria-label': 'Signal' }, s('line', { x1: 0, x2: W, y1: 35, y2: 35, class: 'dc-grid' }), s('polyline', { points: line, class: 'dc-line' })))));
}

// -- Damage -----------------------------------------------------------------------------------------------------------------------------------------------------------
const MARK = { scratch: 'Scratch', print: 'Fingerprint', spot: 'Spot' };
function damageTab() {
  const width = $('dc-width')?.value || 0.15, size = $('dc-size')?.value || 1;
  answer(h('div', { class: 'btn-row dc-marks' }, Object.entries(MARK).map(([k, t]) => h('button', { 'aria-pressed': String(tool === k), onclick: () => { tool = k; damageTab(); } }, t)), tool === 'scratch' && h('label', { class: 'hl-tick' }, 'Width ', h('input', { id: 'dc-width', type: 'number', min: 0.01, max: 3, step: 0.05, value: width }), 'mm'), tool === 'spot' && h('label', { class: 'hl-tick' }, 'Size ', h('input', { id: 'dc-size', type: 'number', min: 0.05, max: 40, step: 0.5, value: size }), 'mm'),
    disc.defects.length > 0 && h('button', { onclick: trying(async () => { take(await ask({ do: 'change', defects: [] })); rows = null; seen = null; damageTab(); picture(); }) }, 'Polish the disc')),
  h('p', { class: 'hl-note' }, tool === 'scratch' ? 'Draw a scratch on the disc with the mouse. One from the middle to the rim harms little; one along the track harms most.' : `Click on the disc to put a ${MARK[tool].toLowerCase()} there.`, ` The light is ${num(2 * disc.spot, 2)} mm wide where it enters this disc.`),
  disc.defects.length > 0 && h('ul', { class: 'dc-list' }, disc.defects.map((d, n) => h('li', {}, h('span', {}, `${MARK[d.kind]}, ${d.kind === 'scratch' ? `${num(Math.hypot(d.x2 - d.x, d.y2 - d.y))} mm long, ${num(d.width, 2)} mm wide` : `${num(d.size)} mm`}, ${num(Math.hypot(d.x, d.y), 0)} mm from the axis`), h('button', { title: 'Take it off', 'aria-label': `Remove mark ${n + 1}`, onclick: trying(async () => { take(await ask({ do: 'change', defects: disc.defects.filter((_, k) => k !== n) })); rows = null; seen = null; damageTab(); picture(); }) }, '✕')))),
  disc.defects.length > 0 && disc.used > 0 && h('div', { class: 'btn-row' }, h('button', { class: 'primary', onclick: trying(async () => { await show('quality'); take(await ask({ do: 'scan', points: 30 })); draw(); follow(); }) }, 'Measure the damage')));
}

// -- Contents ----------------------------------------------------------------------------------------------------------------------------------------------------------------
let track = -1;
async function look() { const of = name; try { const next = (await ask({ do: 'files', track })).files; if (of === name) files = next; } catch (error) { if (of === name) files = { problem: error.message }; } if (tab === 'contents' && of === name) contentsTab(); }
async function save(file) {
  const to = await pickPath({ mode: 'save', title: file ? 'Copy the file to' : 'Save the track as an image', name: file ? file.split('/').pop() : `${name}.iso` }); if (!to) return;
  toast('Reads from the disc…'); const got = await ask({ do: 'save', track, file, to });
  toast(got.lost ? `${got.lost} sectors could not be read. They are zeros in ${got.to}` : `${amount(got.bytes)} read without an error: ${got.to}`, got.lost > 0);
}
function browser() {                                    // the disc in the file browser of the computer
  if (disc.shown.why) return h('span', { class: 'hl-note' }, disc.shown.why);
  const turn_ = (what) => trying(async () => { const next = await ask({ do: what, track }); if (next.disc.name === name) take(next); list = (await ask({ do: 'list' })).discs; draw(); await show(tab); });
  return disc.shown.on ? [h('button', { onclick: turn_('hide') }, 'Take it out of the file browser'), h('span', { class: 'hl-note' }, `Its files are in ${disc.shown.folder}`)] : h('button', { title: 'The file browser of this computer lists the disc, read-only. No password is needed. The contents are shown as they were sent to the drive: scratches do not count there', onclick: turn_('show') }, 'Show in the file browser');
}
function contentsTab() {
  if (!disc.tracks.length) { answer(h('p', { class: 'hl-note' }, 'No track is finished on this disc.')); return; }
  const pick = h('select', { 'aria-label': 'Track' }, disc.tracks.map((t, n) => h('option', { value: n, selected: n === (track < 0 ? disc.tracks.length - 1 : track) }, `${n + 1}: ${t.title}, ${amount(t.mb * 1e6)}`))); pick.onchange = () => { track = Number(pick.value); files = null; contentsTab(); trying(look)(); };
  answer(h('div', { class: 'btn-row' }, pick, h('button', { onclick: trying(() => save('')) }, 'Save as an image…'), browser()),
    !files ? h('p', { class: 'hl-note' }, 'Reads the directory…') : files.problem ? h('p', { class: 'hl-warn' }, files.problem) : !files.length ? h('p', { class: 'hl-note' }, 'There is no file system on this track.')
      : h('table', { class: 'hl-table hl-result' }, h('tr', {}, h('th', {}, 'Name'), h('th', { class: 'num' }, 'Size'), h('th')), files.map((f) => h('tr', {}, h('td', {}, f.name), h('td', { class: 'num' }, f.folder ? '' : amount(f.size)), h('td', { class: 'hl-tools' }, !f.folder && h('button', { onclick: trying(() => save(f.name)) }, 'Copy…'))))));
}

// -- Computer --------------------------------------------------------------------------------------------------------------------------------------------------------------------
let net = { host: '127.0.0.1', port: 3260, password: '', paced: true, desktop: true }, way = '', line = localStorage.getItem('embeddynDiscProgram') || '';
const EXAMPLES = { state: ['What disc it is', 'wodim dev=/dev/sr9 -atip'], tracks: ['Its tracks', 'wodim dev=/dev/sr9 -toc'], files: ['Its files', 'isoinfo -J -l -i /dev/sr9'], info: ['All about it', 'dvd+rw-mediainfo /dev/sr9'], burn: ['Burn an image…', 'growisofs -dvd-compat -Z /dev/sr9=image.iso'], cdburn: ['Burn an image…', 'wodim dev=/dev/sr9 -v -tao image.iso'], blank: ['Blank it', 'wodim dev=/dev/sr9 -v blank=fast'], read: ['Read it all', 'dd if=/dev/sr9 of=/dev/null bs=2048 status=progress'] };
function examples() {                                 // programs that know the kind of disc in the drive
  const d = list.find((x) => x.name === drive.name), cd = d?.family === 'cd', used = Boolean(d?.used), again = Boolean(d && mediumOf(d.medium).rewritable);
  if (!d) return ['state', 'tracks', 'files', 'info'].map((k) => EXAMPLES[k]);      // an empty drive: any of them may ask
  return (cd ? ['state', used && 'tracks', used && 'files', used && 'read', !used && 'cdburn', used && again && 'blank'] : ['info', used && 'files', used && 'read', !used && 'burn']).filter(Boolean).map((k) => EXAMPLES[k]);
}
const copy = (text) => h('div', { class: 'dc-command' }, h('pre', { tabindex: 0 }, text), h('button', { title: 'Copy the command', onclick: trying(async () => { await navigator.clipboard.writeText(text); toast('Copied'); }) }, 'Copy'));
const EJECT = 'The disc comes out. The drive stays connected, empty', LEAVE = 'The whole drive goes: off the desktop, and away from programs, virtual machines and other computers';
async function putIn() {
  if (drive.on) { drive = (await ask({ do: 'insert' })).drive; list = (await ask({ do: 'list' })).discs; draw(); follow(); return; }
  drive = (await ask({ do: 'share', ...net })).drive; net.password = ''; list = (await ask({ do: 'list' })).discs; draw(); await show('computer'); follow(); }
function wait(says) {      // at once, while the drive works
  for (const b of [$('dc-erase'), $('dc-reset'), $('dc-tray'), $('dc-off'), $('dc-sys')]) b.disabled = Boolean(says); if (says) $('dc-said').textContent = says;
}
/** 'erase': its data goes. 'reset': its damage and wear too. Also while it is in the drive. */
async function clearIt(what, force = false) {
  const word = what === 'erase' ? 'Erase' : 'Reset';
  if (!force && !await askSure(`${word} “${name}”?\n${what === 'erase' ? 'Everything on it is deleted. Scratches and wear stay.' : 'Everything on it is deleted, and scratches and wear go too: it is like a new, empty disc.'} This cannot be undone.${!disc.rewritable && disc.used ? ' A real disc of this kind could not be written again.' : ''}`, { ok: word })) return;
  let next; wait(what === 'erase' ? 'Erasing…' : 'Resetting…'); try { next = await ask({ do: what, force }); } finally { wait(); draw_(); }
  if (next.held) { drive = next.drive; if (await askSure(`${next.held}\n${word} anyway?`, { ok: word })) await clearIt(what, true); return; }
  drive = next.drive; take(next); work = null; rows = null; seen = null; files = null; close = null; seenSign = null; draw(); if (tab !== 'burn') await show(tab); follow(); toast(`“${name}” is empty`);
}
async function leave(what, force = false) {      // 'eject': the disc comes out. 'unshare': the whole drive goes
  const word = what === 'eject' ? 'Eject' : 'Disconnect'; let next; wait(`${word}ing…`);
  try { next = await ask({ do: what, force }); drive = next.drive; } finally { wait(); draw(); }
  if (next.held) { if (await askSure(`${next.held}\n${word} anyway?`, { ok: word })) await leave(what, true); return; }
  list = (await ask({ do: 'list' })).discs; if (list.some((d) => d.name === name)) take(await ask({ do: 'open' })); draw(); follow();
}
const joinSystem = trying(async () => { const go = async (force) => { const next = await ask({ do: 'system', force }); drive = next.drive; if (next.held) { if (await askSure(`${next.held}\nConnect anyway?`, { ok: 'Connect' })) await go(true); } }; await go(false); draw(); await show('computer'); follow(); });
function systemBlock() {      // a drive that every program sees
  const s = drive.system, name_ = s?.device, busy = s?.waits;
  return [h('h4', {}, 'This system'), name_ ? h('p', {}, 'Every program sees the drive at ', h('b', {}, name_), '. It is in ', h('code', {}, 'ls /dev'), ' until you disconnect it.') : busy ? h('p', {}, 'Type the administrator\'s password in the window that opened…') : s && !s.failed ? h('p', {}, 'The system finds the drive…')
    : [h('p', {}, 'Plug the drive into this computer as a USB drive. Then it gets a name of its own, /dev/sr…, and every program sees it. The system asks for the administrator\'s password.'), s?.failed && h('p', { class: 'hl-warn' }, s.note), drive.no_system ? h('p', { class: 'hl-note' }, drive.no_system) : h('div', { class: 'btn-row' }, h('button', { class: 'primary', onclick: joinSystem }, 'Connect to this system'))]];
}
function connected() {
  const chosen_ = drive.ways.find((w) => w.id === way) || drive.ways[0], p = drive.program; way = chosen_.id;
  const parts = [h('div', { class: 'btn-row' }, h('b', {}, drive.name ? `“${drive.name}” is in the drive` : 'The drive is connected and empty'), drive.open && h('button', { class: 'primary', onclick: trying(async () => { drive = (await ask({ do: 'insert', name: drive.name })).drive; computerTab(); }) }, 'Close the tray'), drive.name && h('button', { title: EJECT, onclick: trying(() => leave('eject')) }, 'Eject'),
    name !== drive.name && h('button', { title: 'As if you changed the disc by hand', onclick: trying(async () => { drive = (await ask({ do: 'insert' })).drive; list = (await ask({ do: 'list' })).discs; draw(); }) }, drive.name ? `Put “${name}” in instead` : `Put “${name}” in`), h('button', { title: LEAVE, onclick: trying(() => leave('unshare')) }, 'Disconnect')),
  stats([['read by programs', `${num(drive.read_mb)} MB`], ['written by them', `${num(drive.written_mb)} MB`], ['state', drive.writing ? 'a track is open' : drive.open ? 'tray open' : drive.name ? 'ready' : 'empty'], ['connections', drive.computers]]),
  drive.desk && h('p', { class: 'hl-note' }, drive.desk.folder ? `On the desktop of this computer: ${drive.desk.folder}` : drive.desk.note || (drive.name ? 'It comes to the desktop…' : 'Nothing is on the desktop')),
  systemBlock(), h('h4', {}, 'Without a password'), h('div', { class: 'btn-row dc-marks', role: 'radiogroup', 'aria-label': 'What to connect' }, drive.ways.map((w) => h('button', { role: 'radio', 'aria-checked': String(w === chosen_), 'aria-pressed': String(w === chosen_), onclick: () => { way = w.id; computerTab(); } }, w.name))), h('p', {}, chosen_.text), chosen_.problem && h('p', { class: 'hl-warn' }, chosen_.problem)];
  if (way === 'program' && !chosen_.problem) {
    const fit = examples(); if (!line || (Object.values(EXAMPLES).some(([, t]) => t === line) && drive.name && !fit.some(([, t]) => t === line) && !p?.running)) line = fit[0][1];
    const only = p && !p.running && p.code && /non-DVD media/.test(p.text) && 'This program knows DVDs and Blu-rays only, and a CD is in the drive. The connection itself works.', none = p && !p.running && /isoinfo/.test(p.line) && /Unable to find PVD|CD001|not in ISO/i.test(p.text) && p.code && 'There is no file system on this disc: it holds a test pattern, or nothing.';
    const box = h('input', { id: 'dc-line', value: line, spellcheck: 'false', 'aria-label': 'Program with its arguments', placeholder: 'program /dev/sr9' }); box.oninput = () => { line = box.value; };
    const go = trying(async () => { line = box.value; localStorage.setItem('embeddynDiscProgram', line); drive = (await ask({ do: 'start', line })).drive; computerTab(); follow(); }); box.onkeydown = (e) => { if (e.key === 'Enter') go(); };
    parts.push(h('div', { class: 'dc-command' }, box, p?.running ? h('button', { class: 'danger', onclick: trying(async () => { drive = (await ask({ do: 'end' })).drive; computerTab(); }) }, 'Stop') : h('button', { class: 'primary', onclick: go }, 'Start')), h('div', { class: 'btn-row' }, h('span', { class: 'hl-note' }, 'For example'), fit.map(([text, t]) => h('button', { title: t, onclick: trying(async () => { const file = t.includes('image.iso') && await pickPath({ mode: 'file', ext: '.iso,.img,.bin,.udf', title: 'Image to burn' }); if (file === null || file === undefined) return; line = file ? t.replace('image.iso', /[^\w./-]/.test(file) ? `'${file.replace(/'/g, `'\\''`)}'` : file) : t; computerTab(); $('dc-line').focus(); }) }, text))),
      p && h('p', { class: p.running || !p.code ? 'hl-note' : 'hl-warn' }, p.running ? 'It runs…' : p.code ? `It ended with the code ${p.code}` : 'It ended well'), (only || none) && h('p', {}, only || none), p && h('pre', { class: 'dc-hex dc-out', tabindex: 0 }, p.text || ' '), h('details', {}, h('summary', {}, 'Start it from a terminal instead'), chosen_.commands.map((t) => copy(t.replace(/(with-drive\S*) .*/, (_, a) => `${a} ${line}`)))));
  } else parts.push(chosen_.commands.map(copy));
  if (drive.log.length) parts.push(h('details', {}, h('summary', {}, 'What the drive did'), h('ol', { class: 'dc-log' }, drive.log.slice(-30).map((l) => h('li', {}, l)))));
  return parts;
}
function computerTab() {
  if (drive.on) {
    const field = document.activeElement?.id === 'dc-line' ? $('dc-line') : null, at_ = field && [field.selectionStart, field.selectionEnd], old = document.querySelector('.dc-out'), bottom = !old || old.scrollTop + old.clientHeight > old.scrollHeight - 20;
    answer(connected()); const out = document.querySelector('.dc-out'); if (out) out.scrollTop = bottom ? out.scrollHeight : old.scrollTop; if (field && $('dc-line')) { $('dc-line').focus({ preventScroll: true }); $('dc-line').setSelectionRange(...at_); }
    return;
  }
  const host = h('select', { 'aria-label': 'Reachable from' }, h('option', { value: '127.0.0.1' }, 'this computer only'), (drive.addresses || []).map((a) => h('option', { value: a, selected: a === net.host }, `computers that reach ${a}`))); host.onchange = () => { net.host = host.value; computerTab(); };
  const port = h('input', { type: 'number', min: 1, max: 65535, value: net.port }), word = h('input', { type: 'password', autocomplete: 'new-password', minlength: 12, maxlength: 16, value: net.password }), paced = h('input', { type: 'checkbox', checked: net.paced }), desktop = h('input', { type: 'checkbox', checked: net.desktop }); desktop.onchange = () => { net.desktop = desktop.checked; };
  port.onchange = () => { net.port = Number(port.value); }; word.oninput = () => { net.password = word.value; }; paced.onchange = () => { net.paced = paced.checked; };
  answer(h('p', {}, 'Test a program that wants an optical drive: it sees this disc in a CD, DVD and Blu-ray writer and can read, burn and eject it. A program is started with the drive, a virtual machine or a whole system takes it over the network (iSCSI).'), h('div', { class: 'dc-share' }, h('label', { class: 'hl-field' }, h('span', {}, 'Reachable from'), host), h('label', { class: 'hl-field' }, h('span', {}, 'Port'), port), net.host !== '127.0.0.1' && h('label', { class: 'hl-field', title: '12 to 16 characters. Whoever has it can write this disc' }, h('span', {}, 'Password'), word), h('label', { class: 'hl-tick' }, paced, 'writes as fast as a real drive, not faster'), !drive.why && h('label', { class: 'hl-tick', title: 'Its files open in the file browser, read-only, and go when it is ejected. No password is needed' }, desktop, 'comes up on the desktop, as a real disc does')),
    h('div', { class: 'btn-row' }, h('button', { class: 'primary', disabled: going(), onclick: trying(putIn) }, `Put “${name}” into the drive`)));
}

// -- the form ------------------------------------------------------------------------------------------------------------------------------------------------------------------------
const OWN = [['needs', 'Laser power', '× its kind', 'What this disc wants against others of its kind. Calibration finds it', 0.01], ['drift', 'More at the rim', '×', 'How much more power it wants at the rim', 0.01], ['warp', 'Warp', 'mm', 'Up and down at the rim', 0.05], ['off_centre', 'Off centre', 'µm', '', 5], ['imbalance', 'Imbalance', 'g·mm', 'A sticker on one side, for example', 1], ['dust', 'Dust and pinholes', '× usual', '', 0.5]];
function row(key, label, unit, hint, attrs = {}) { const box = h('input', { type: 'number', value: plan[key], ...attrs }); box.onchange = () => { plan[key] = box.value === '' && attrs.placeholder ? '' : Number(box.value); }; return h('label', { class: 'hl-field', title: hint }, h('span', {}, label), box, h('i', {}, unit)); }
function tick(key, label, hint) { const box = h('input', { type: 'checkbox', checked: plan[key] }); box.onchange = () => { plan[key] = box.checked; form(); }; return h('label', { class: 'hl-tick', title: hint }, box, label); }
function form() {
  const m = mediumOf(disc.medium), busy = going() || (drive.on && drive.name === name), scroll = $('dc-form').scrollTop, speeds = h('select', { 'aria-label': 'Speed' }, m.speeds.map((v) => h('option', { value: v, selected: v === (plan.speed || m.speeds.at(-1)) }, `${v}x (${num(v * m.mbps)} MB/s)`))); speeds.onchange = () => { plan.speed = Number(speeds.value); };
  const what = h('select', { 'aria-label': 'What to write' }, [['pattern', 'A test pattern'], ['files', 'Files and folders'], ['image', 'An image (.iso)']].map(([v, t]) => h('option', { value: v, selected: v === plan.source }, t))); what.onchange = () => { plan.source = what.value; form(); };
  const pace = h('select', { id: 'dc-pace', 'aria-label': 'Pace' }, known.paces.map((v) => h('option', { value: v, selected: v === plan.pace }, v === 1 ? 'as in reality' : `${v} times faster`))); pace.onchange = trying(async () => { plan.pace = Number(pace.value); if (going() && work.kind === 'burn') await ask({ do: 'pace', pace: plan.pace }); });
  const paceRow = h('label', { class: 'hl-field', title: 'Of the simulation; it changes nothing in the result' }, h('span', {}, 'Time goes'), pace);
  const full = disc.ruined || disc.closed || disc.free <= 0;
  fill($('dc-form'), h('h2', {}, disc.name), h('p', { class: 'hl-note' }, `${disc.kind}. ${disc.ruined ? `Ruined: ${disc.ruined}` : disc.closed ? 'Closed' : disc.free > 0 ? `${amount(disc.free)} free` : 'Full'}${disc.cycles ? `. Erased ${disc.cycles === 1 ? 'once' : `${disc.cycles} times`}` : ''}`),
    going() && work.kind === 'burn' ? [paceRow, h('div', { class: 'btn-row' }, h('button', { class: 'danger', onclick: trying(async () => { if (m.rewritable || await askSure('Stop the burn?\nThe disc cannot be used after that.', { ok: 'Stop', no: 'Go on' })) { await ask({ do: 'stop' }); } }) }, 'Stop'))]
      : [h('h4', {}, 'Burn'), full ? h('p', { class: 'hl-note' }, 'Nothing more fits or may be added.') : [h('label', { class: 'hl-field' }, h('span', {}, 'Write'), what),
        plan.source === 'pattern' && row('megabytes', 'How much', 'MB', 'Empty: the disc is filled', { min: 0.1, step: 'any', placeholder: 'all of it' }),
        plan.source === 'files' && [h('div', { class: 'btn-row' }, h('button', { onclick: trying(async () => { const got = await pickPath({ mode: 'any', multiple: true, title: 'Files and folders to burn' }); if (got) { plan.paths = [...new Set([...plan.paths, ...[got].flat()])]; form(); } }) }, 'Add files…')), plan.paths.length > 0 && h('ul', { class: 'dc-list' }, plan.paths.map((p) => h('li', {}, h('span', { title: p }, p.split(/[\\/]/).pop()), h('button', { title: 'Take it off the list', 'aria-label': `Remove ${p}`, onclick: () => { plan.paths = plan.paths.filter((q) => q !== p); form(); } }, '✕'))))],
        plan.source === 'image' && h('div', { class: 'btn-row' }, h('button', { onclick: trying(async () => { const got = await pickPath({ mode: 'file', ext: '.iso,.img,.bin,.udf', title: 'Image to burn' }); if (got) { plan.path = got; form(); } }) }, 'Choose…'), h('span', { class: 'hl-note', title: plan.path }, plan.path.split(/[\\/]/).pop())),
        h('label', { class: 'hl-field' }, h('span', {}, 'Speed'), speeds), paceRow, tick('close', 'close the disc afterwards', 'Then nothing can be added'),
        h('details', { open: $('dc-more')?.open, id: 'dc-more' }, h('summary', {}, 'Drive and computer'), h('div', { class: 'dc-group' }, row('host', 'Computer sends', 'MB/s', '0: as fast as is wanted', { min: 0, step: 'any' }), row('stall_at', 'It pauses at', '%', 'Of the data', { min: 0, max: 100 }), row('stall', 'for', 's', '0: no pause', { min: 0 }), row('buffer', 'Buffer', 'MB', '', { min: 0.25, step: 'any' }), tick('protect', 'protection against an empty buffer', 'Without it, an empty buffer spoils the disc, as in the nineties'), tick('calibrate', 'calibrate the laser first', 'Test marks at the inner edge find the power'), plan.calibrate ? tick('follow', 'follow the power while it writes', 'From the light that comes back') : row('power', 'Power', '× its kind', '', { min: 0.5, max: 1.6, step: 0.01 }))),
        h('button', { class: 'primary', id: 'dc-burn', disabled: busy, onclick: trying(burn) }, 'Burn')],
      h('h4', {}, 'This disc'), OWN.map(([k, label, unit, hint, step]) => { const box = h('input', { type: 'number', step, value: disc.own[k], disabled: busy }); box.onchange = trying(async () => { try { take(await ask({ do: 'change', own: { [k]: Number(box.value) } })); rows = null; seen = null; } finally { box.value = disc.own[k]; } }); return h('label', { class: 'hl-field', title: hint }, h('span', {}, label), box, h('i', {}, unit)); }),
      (() => { const box = h('input', { type: 'checkbox', checked: disc.own.known, disabled: busy }); box.onchange = trying(async () => { take(await ask({ do: 'change', own: { known: box.checked } })); form(); }); return h('label', { class: 'hl-tick', title: 'Without its write strategy, the drive uses that of a slower speed' }, box, 'the drive knows this disc'); })(),
      h('div', { class: 'btn-row' }, 
        h('button', { disabled: busy, onclick: trying(async () => { if (!await askSure(`Delete the disc “${name}”?\nWhat is on it goes too.`)) return; take(await ask({ do: 'remove' })); disc = null; work = null; name = ''; if (list.length) await open(list[0].name); else draw(); }) }, 'Throw away'))]);
  $('dc-form').scrollTop = scroll;
}

// -- all of it ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------
function answer(...what) {                                // what the user opened stays open while a burn draws it anew
  const box = $('dc-answer'), scroll = box.scrollTop, opened = [...box.querySelectorAll('details[open] > summary')].map((x) => x.textContent);
  fill(box, what); box.querySelectorAll('details > summary').forEach((x) => { if (opened.includes(x.textContent)) x.parentNode.open = true; }); box.scrollTop = scroll;
}
const DRAW = { burn: burnTab, quality: qualityTab, signal: signalTab, damage: damageTab, contents: contentsTab, bytes: bytesTab, computer: computerTab };
async function show(to) { tab = to; tabs(); DRAW[tab](); picture(); if (tab === 'signal' && !seen && disc.used && !going()) await signal(); if (tab === 'contents' && !files && disc.tracks.length) await look(); if (tab === 'computer') { drive = (await ask({ do: 'drive' })).drive; computerTab(); follow(); } }
function tabs() { $('dc-canvas').dataset.tab = tab; $('dc-tabs').replaceChildren(...TABS.map(([k, t]) => h('button', { role: 'tab', 'aria-selected': String(k === tab), onclick: trying(() => show(k)) }, t))); }
const draw_ = () => { $('dc-off').hidden = !drive.on; $('dc-sys').hidden = !drive.on || Boolean(drive.no_system) || Boolean(drive.system && !drive.system.failed); $('dc-said').textContent = drive.on && drive.writing ? `A program writes on “${drive.name}”: ${num(drive.written_mb)} MB` : drive.on && !drive.name ? 'The drive is connected and empty' : drive.on ? `“${drive.name}” is in the drive${drive.desk?.folder ? ` and on the desktop: ${drive.desk.folder}` : ''}` : ''; };
function draw() { $('dc-empty').hidden = Boolean(disc); $('dc-body').hidden = !disc; draw_(); $('dc-tray').hidden = $('dc-erase').hidden = $('dc-reset').hidden = !disc; $('dc-erase').disabled = going() || !disc?.used; $('dc-reset').disabled = going(); $('dc-tray').title = drive.name ? EJECT : ''; $('dc-tray').textContent = drive.on && drive.name ? 'Eject' : 'Put it into the drive'; $('dc-tray').disabled = !drive.on && going(); if (!disc) return; tree(); tabs(); form(); DRAW[tab](); picture(); }
function follow() { clearTimeout(timer); if (active() && (going() || drive.on)) timer = setTimeout(tickOn, going() || tab === 'computer' ? 350 : 1500); }
let shownAt = 0;
/** A program outside the Lab wrote on the disc that is shown: it is looked at again, every two seconds while it writes. */
async function outside(before) {
  if (drive.name !== name) return;
  const sign = JSON.stringify(drive.changed); if (before.name !== name || seenSign === null) { seenSign = JSON.stringify(before.name === name ? before.changed : drive.changed); }
  if (sign === seenSign && before.writing === drive.writing) return;
  if (drive.writing && Date.now() - shownAt < 2000) return;
  const of = name; shownAt = Date.now(); const next = await ask({ do: 'open' }); if (of !== name) return;
  seenSign = sign; take(next); files = null; seen = null; rows = null; tree(); form();
  if (tab === 'computer') picture(); else await show(tab);
  if (before.writing && !drive.writing) toast(`“${name}” was written by a program`);
}
async function tickOn() {
  const of = name;
  try {
    if (going()) {
      const next = await ask({ do: 'frame', rings: ++polls % 3 === 0 }); if (of !== name) return;
      work = next.work; if (next.rings) { disc.rings = next.rings; if (deep()) ahead(); }
      if (work.done) { take(await ask({ do: 'open' })); if (of !== name) return; if (work.kind === 'scan') rows = work.rows; const bad = work.problem || work.failed; if (bad) toast(`${work.kind === 'burn' ? 'The burn failed' : 'It could not be measured'}: ${bad}`, true); else if (work.kind === 'burn') toast(`“${name}” is written`); draw(); }
      else if (tab === 'burn' || tab === 'quality') DRAW[tab]();
    }
    if (drive.on) { const was = JSON.stringify(drive); drive = (await ask({ do: 'drive' })).drive; if (JSON.stringify(drive) !== was) { if (tab === 'computer') computerTab(); draw_(); } if (drive.on && !going()) await outside(JSON.parse(was)); }
  } catch (error) { toast(error.message, true); }
  follow();
}
async function begin() {
  if (known) { const next = await api('disc', { do: 'list' }); list = next.discs; drive = next.drive; if (disc && !list.some((d) => d.name === name)) { disc = null; name = ''; } if (disc) take(await ask({ do: 'open' })); draw(); follow(); return; }
  known = await api('disc', { do: 'list' }); list = known.discs; drive = known.drive;
  pictureTools(); $('dc-new').onclick = $('dc-new2').onclick = trying(create);
  const first = list.find((d) => d.busy) || list.find((d) => !d.problem); if (first) await open(first.name); else draw();
}
new MutationObserver(() => { if (active()) trying(begin)(); }).observe($('ws-disc'), { attributes: true, attributeFilter: ['class'] });
on('theme', () => { if (disc) draw(); });
if (active()) trying(begin)();
