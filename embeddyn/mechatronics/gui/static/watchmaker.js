// embeddyn Lab: the Watch workspace (gui/watch.py, mechatronics/watch/). A mechanical watch is designed, seen running, and measured like on a timing machine.
// The server works out teeth, bodies, amplitude and rate; this page moves the parts. Lengths are mm, z goes from the dial up to the bridges, angles go to the left seen from above.
import { askSure, askText } from './browse.js';
import { $, choice, field, h, n3, save as saveFile, trying, windowOf } from './laserkit.js';
import { View } from './slicerview.js';
import { api, labTheme, toast } from './store.js';
import { showWorkspace } from './studio.js';

const active = () => $('ws-watch').classList.contains('active'), plainError = (t) => new Error(String(t).replace(/^\w+Error: /, '')), TAU = 2 * Math.PI, RAD = Math.PI / 180;
const ask = (body) => api('watch', body).catch((e) => { throw plainError(e.message); });
async function raw(path, body) { let r; try { r = await fetch(`/api/watch/${path}`, body ? { method: 'POST', body: body instanceof Blob ? body : JSON.stringify(body), headers: { 'Content-Type': body instanceof Blob ? 'application/octet-stream' : 'application/json' } } : {}); } catch { document.dispatchEvent(new CustomEvent('lab-gone')); throw new Error('The Lab does not answer: its program was closed or has stopped'); } if (!r.ok) throw plainError((await r.json().catch(() => ({}))).error || r.statusText); return r; }
const METAL = { brass: [0.83, 0.66, 0.3], steel: [0.7, 0.73, 0.77], nickel: [0.66, 0.65, 0.62], ruby: [0.85, 0.1, 0.3], blue: [0.16, 0.3, 0.8], glucydur: [0.86, 0.6, 0.3], gold: [0.93, 0.75, 0.3], titanium: [0.56, 0.57, 0.6], dial: [0.92, 0.91, 0.87], dark: [0.1, 0.11, 0.13], spring: [0.45, 0.52, 0.72] };
const LIFT = { dial: -16, motion: -8, plate: 0, train: 7, escapement: 9, balance: 15, bridges: 24, small: 30 }, SPEEDS = [[0.005, '1/200'], [0.02, '1/50'], [0.1, '1/10'], [1, '1 ×'], [60, '60 ×'], [3600, '1 h/s']];
const over = $('wt-over'), pen = over.getContext('2d');
let known = null, doc = null, good = null, name = '', dirty = false, past = [], ahead = [], view = null, scene = null, wrong = null, turn = 0, wait = 0, drag = null, fitted = false, sel = null, opened = new Set(['state']);
let time = 0, cycles = 0, error = 0, clock = 0, running = false, last = 0, heard = null, hover = null;
let show = { mode: '3d', speed: 1, explode: 0, hidden: [], covers: false, ...JSON.parse(localStorage.getItem('embeddynWatch') || '{}') };

// -- the watch and its changes ------------------------------------------------------------------------------------------------------------------
const copy = () => JSON.stringify(doc), store = () => localStorage.setItem('embeddynWatch', JSON.stringify(show)), valueOf = (f) => doc.settings[f.name] ?? f.first;
function keep() { past.push(copy()); if (past.length > 120) past.shift(); ahead = []; }
function edit(work) { keep(); work(); changed(); }
function changed() { dirty = true; bar(); left(); refresh(); }
function back(from, to) { if (!from.length) return; to.push(copy()); doc = JSON.parse(from.pop()); changed(); }
function open(next, called, asDirty = false) { doc = { schema: known.new.schema, name: called, settings: {}, ...next }; name = called; dirty = asDirty; past = []; ahead = []; sel = null; good = null; scene = null; wrong = null; fitted = false; begin(); bar(); left(); side(); refresh(); }
function begin() { time = 0; cycles = 0; error = 0; const d = new Date(); clock = d.getHours() * 3600 + d.getMinutes() * 60 + d.getSeconds(); last = 0; }
/** Asks the server for bodies and numbers; an answer that is overtaken by a later change is dropped. */
function refresh(soon = 120) {
  const mine = ++turn; clearTimeout(wait); wait = setTimeout(trying(async () => {
    const sent = copy(); $('wt-said').textContent = 'Working it out…'; let r; try { r = await ask({ do: 'scene', design: doc }); } finally { if (mine === turn) $('wt-said').textContent = ''; } if (mine !== turn) return;
    if (r.wrong) { wrong = r; said(); left(); side(); return; }
    const want = [...new Set(r.parts.map((p) => p.mesh))]; await Promise.all(want.filter((m) => !view.meshes.has(m)).map(async (m) => view.keep(m, new Float32Array(await (await raw(`mesh?name=${m}`)).arrayBuffer()))));
    if (mine !== turn) return; if (view.meshes.size > 260) for (const [k, m] of view.meshes) if (!want.includes(k) && k !== 'hairspring') { view.gl?.deleteBuffer(m.buffer); view.meshes.delete(k); }
    const hour = r.course.hours ? (1 - (doc.settings.wound ?? 100) / 100) * r.course.whole : 0; r.hour = hour; scene = r; time = 0; error = 0; wrong = null; good = sent; said(); left(); side(); if (!fitted) { fitted = true; look(show.look || 'corner'); } paint();
  }), soon);
}
function said() { $('wt-wrong').hidden = !wrong; $('wt-export').disabled = !!wrong || !scene; if (!wrong) return; const f = known.fields.find((q) => q.name === wrong.field);
  $('wt-wrong').replaceChildren(h('span', {}, f ? h('b', {}, `${known.groups[f.group]}, ${f.title}: `) : '', `${wrong.wrong}. `, good ? 'The picture shows the last watch that works.' : ''), f ? h('button', { onclick: () => goTo(f.name) }, 'Show the setting') : '', /Arrange/.test(wrong.wrong) ? h('button', { onclick: arrange }, 'Arrange') : '', good ? h('button', { class: 'primary', onclick: () => { keep(); doc = JSON.parse(good); changed(); } }, 'Back to the last that works') : ''); }
function goTo(field_) { const f = known.fields.find((q) => q.name === field_); if (!f) return; opened.add(f.group); left(); const box = $('wt-left').querySelector(`[data-set="${f.name}"]`); box?.scrollIntoView({ block: 'center' }); box?.querySelector('input, select')?.focus(); }
const settle = (what, more = {}) => trying(async () => { $('wt-said').textContent = 'Working it out…'; try { const r = await ask({ do: what, design: doc, ...more }); edit(() => { Object.assign(doc.settings, r.settings); }); } finally { $('wt-said').textContent = ''; } })();
const arrange = () => { fitted = false; return settle('arrange'); };

// -- left: the settings --------------------------------------------------------------------------------------------------------------------------
function setting(f) {
  const v = valueOf(f), put = (q) => edit(() => { if (q === undefined || q === '') delete doc.settings[f.name]; else doc.settings[f.name] = q; });
  const row = f.type === 'choice' ? choice(f.title, f.hint, v, f.options, put) : field(f.title, f.hint, { value: v, unit: f.unit, low: f.low, high: f.high, whole: f.whole, put }); if (f.type === 'choice') row.lastChild.remove(); row.dataset.set = f.name; if (wrong?.field === f.name) row.classList.add('bad'); return row;
}
const BUTTONS = { train: () => h('button', { type: 'button', onclick: finding }, 'Find a train…'), balance: () => h('button', { type: 'button', title: 'Changes the height of the rim and the thickness of the hairspring, so that the balance swings 300° lying flat and fully wound', onclick: () => settle('fit') }, 'Fit to the power'), hairspring: () => h('button', { type: 'button', title: 'Moves the regulator until the mean of the six positions is right', onclick: () => settle('regulate') }, 'Regulate'), layout: () => h('button', { type: 'button', title: 'Finds directions with which nothing touches and the watch is small', onclick: arrange }, 'Arrange'), state: () => h('button', { type: 'button', title: 'Fully wound, dial up, 22 °C, clean and even', onclick: () => edit(() => { for (const k of known.state) delete doc.settings[k]; }) }, 'As new') };
function left() {
  const box = $('wt-left'), at = box.scrollTop;
  box.replaceChildren(...Object.entries(known.groups).map(([g, title]) => { const d = h('details', { open: opened.has(g) }, h('summary', {}, title), h('div', {}, ...known.fields.filter((f) => f.group === g).map(setting), BUTTONS[g] ? h('div', { class: 'btn-row' }, BUTTONS[g]()) : '')); d.ontoggle = () => { if (d.open) opened.add(g); else opened.delete(g); }; return d; })); box.scrollTop = at;
}

// -- right: notes and tables ------------------------------------------------------------------------------------------------------------------------
const tell = (v, unit) => { if (v === null || v === undefined) return '—'; const t = [v].flat().map((q) => (typeof q === 'number' ? (Math.abs(q) < 0.0005 ? '0' : Math.abs(q) >= 1000 ? Math.round(q).toLocaleString('en').replaceAll(',', '\u202f') : String(+q.toPrecision(4))) : q)).join(' / '); return unit === '' ? t : `${t} ${unit}`; }, sign = (v, n = 1) => (v === null || v === undefined ? '—' : `${v > 0.05 ? '+' : ''}${Math.abs(v) < 0.05 ? (0).toFixed(n) : v.toFixed(n)}`);
const partOf = (id) => scene?.parts.find((p) => p.name === id);
function side() {
  const box = $('wt-side'), at = box.scrollTop; if (!scene) { box.replaceChildren(h('p', { class: 'hl-note' }, wrong ? 'There are no numbers until this watch works.' : 'One moment…')); return; }
  const p = partOf(sel), text = () => scene.facts.flatMap((g) => [g.title, ...g.rows.map(([a, v, u]) => `${a}\t${tell(v, u)}`), '']).join('\n');
  box.replaceChildren(...(p ? [h('header', {}, h('b', { class: 'hl-name' }, p.title), h('button', { type: 'button', title: 'No part is chosen any more', onclick: () => { sel = null; side(); paint(); } }, 'Close')), h('p', { class: 'hl-note' }, `${known.layers[p.layer]}${p.places.length > 1 ? ` · ${p.places.length} pieces` : ''}${p.bought ? ' · a part to buy' : ''}`)] : []),
    scene.notes.length ? h('ul', { class: 'gr-notes' }, scene.notes.map((n) => h('li', { class: n.level }, h('button', { type: 'button', title: 'Shows the setting', onclick: () => goTo(n.field) }, `${n.text[0].toUpperCase()}${n.text.slice(1)}`)))) : '',
    h('header', {}, h('b', { class: 'hl-name' }, 'The watch in numbers'), h('button', { type: 'button', title: 'These tables as text', onclick: trying(async () => { await navigator.clipboard.writeText(text()); toast('Copied'); }) }, 'Copy')),
    ...scene.facts.flatMap((g) => [h('h4', {}, g.title), h('table', {}, h('tbody', {}, g.rows.map(([a, v, u]) => h('tr', {}, h('td', {}, a), h('td', {}, tell(v, u))))))])); box.scrollTop = at;
}

// -- how the watch goes -------------------------------------------------------------------------------------------------------------------------------
/** Amplitude and rate after so many hours from now on: the course of the mainspring, scaled to the state that is set. */
function going() {
  const b = scene.beat; if (!b.amplitude) return null; const rows = scene.course.rows, at = scene.hour + time / 3600; if (!rows.length || at > scene.course.hours) return null;
  const mix = (hour, k) => { let i = rows.findIndex((r) => r.hour >= hour); if (i <= 0) return rows[i === 0 ? 0 : rows.length - 1][k]; const a = rows[i - 1], c = rows[i], t = (hour - a.hour) / (c.hour - a.hour); return a[k] + (c[k] - a[k]) * t; };
  return { amplitude: b.amplitude * mix(at, 'du') / mix(scene.hour, 'du'), rate: b.rate + mix(at, 'rate_du') - mix(scene.hour, 'rate_du') };
}
/** Where everything stands: the balance swings like a cosine, the lever follows its pin, the escape wheel follows the lever by the table that the server found from the shapes. */
function moment(now) {
  const b = scene.beat, share = cycles - Math.floor(cycles), first = share < 0.5, a = now ? now.amplitude : 0, theta = a * Math.cos(TAU * share), half = b.lift / 2, t = theta - b.off;
  const phi = Math.abs(t) < half ? -Math.atan2(b.pin * Math.sin(t), b.to_balance - b.pin * Math.cos(t)) : t > 0 ? -b.swing : b.swing, row = b.table[first ? 0 : 1], n = row.lever.length, i = Math.max(0, Math.min(n - 1.0001, (first ? phi + b.swing : b.swing - phi) / (2 * b.swing) * (n - 1))), k = Math.floor(i), on = row.wheel[k] + (row.wheel[k + 1] - row.wheel[k]) * (i - k);
  return { balance: theta - b.off, lever: phi, wheel: b.start + Math.floor(cycles) * (b.table[0].wheel.at(-1) + b.table[1].wheel.at(-1)) + (first ? 0 : b.table[0].wheel.at(-1)) + on };
}
let waiting = 0; function paint() {
  if (waiting) return; waiting = requestAnimationFrame((t) => {
    waiting = 0; if (!active() || !view || !scene) return; const now = going();
    if (running) { const dt = Math.min(1, (t - (last || t)) / 1000) * show.speed; last = t; time += dt; if (now) { cycles += dt * scene.beat.hz * (1 + now.rate / 86400); error += dt * now.rate / 86400; } }
    if (show.mode === '3d') render(now); else if (!running || !drawn || t - drawn > 250) { drawn = t; if (show.mode === 'timing') timingView(); else powerView(); } count(now); if (running) paint();
  });
}
let drawn = 0;
function count(now) { const s = clock + time + error, two = (v) => String(Math.floor(v)).padStart(2, '0'), d = ((s % 86400) + 86400) % 86400; $('wt-count').textContent = now ? `shows ${two(d / 3600)}:${two(d / 60 % 60)}:${two(d % 60)} · ${time < 60 ? `${time.toFixed(time < 1 ? 3 : 1)} s` : time < 3600 ? `${(time / 60).toFixed(1)} min` : `${(time / 3600).toFixed(1)} h`} run · ${(now.amplitude / RAD).toFixed(0)}° · ${sign(now.rate)} s/day${Math.abs(error) > 0.05 ? ` · off by ${sign(error)} s` : ''}` : time > 0 && scene.beat.amplitude ? `Run down after ${(scene.course.hours - scene.hour).toFixed(1)} h, off by ${sign(error)} s. Set the time to begin again` : 'The watch stands still'; }

// -- the picture ----------------------------------------------------------------------------------------------------------------------------------------
const turnZ = (a) => { const c = Math.cos(a), s = Math.sin(a); return [c, -s, 0, s, c, 0, 0, 0, 1]; };
function sizeCanvas() { const dpr = devicePixelRatio || 1, w = over.clientWidth, t = over.clientHeight; if (over.width !== Math.round(w * dpr) || over.height !== Math.round(t * dpr)) { over.width = Math.round(w * dpr); over.height = Math.round(t * dpr); } pen.setTransform(dpr, 0, 0, dpr, 0, 0); pen.clearRect(0, 0, w, t); pen.font = `12px ${getComputedStyle(over).fontFamily}`; return [w, t]; }
/** The hairspring for this angle of the balance: its outer end is held, its inner end turns with the balance, its length stays. */
function hairspring(theta) {
  const s = scene.spring, all = 2 * s.length / (s.in + s.out) - theta, n = Math.max(40, Math.round(all * 3.6)), bulge = 1.5 * (s.length / all - (s.in + s.out) / 2), t = s.thick * 0.9, line = [];
  for (let i = 0; i <= n; i++) { const q = i / n, r = s.in + (s.out - s.in) * q + bulge * 4 * q * (1 - q), a = s.hold - all * (1 - q); line.push([Math.cos(a), Math.sin(a), r]); }
  const v = new Float32Array(n * 72); let k = 0; const put = (p, r, z) => { v[k++] = p[0] * r; v[k++] = p[1] * r; v[k++] = z; }, quad = (p, r1, z1, q, r2, z2, r3, z3, r4, z4) => { put(p, r1, z1); put(q, r2, z2); put(q, r3, z3); put(p, r1, z1); put(q, r3, z3); put(p, r4, z4); };
  for (let i = 0; i < n; i++) { const p = line[i], q = line[i + 1], a = p[2] - t / 2, b = p[2] + t / 2, c = q[2] - t / 2, d = q[2] + t / 2, { low, high } = s; quad(p, b, low, q, d, low, d, high, b, high); quad(p, a, high, q, c, high, c, low, a, low); quad(p, a, high, q, 0, 0, 0, 0, 0, 0); k -= 18; put(p, a, high); put(p, b, high); put(q, d, high); put(p, a, high); put(q, d, high); put(q, c, high); put(p, a, low); put(q, d, low); put(p, b, low); put(p, a, low); put(q, c, low); put(q, d, low); }
  const held = view.meshes.get('hairspring'); if (!held || held.data.length !== v.length) { if (held) { view.gl?.deleteBuffer(held.buffer); view.meshes.delete('hairspring'); } const m = view.keep('hairspring', v); m.low = [-s.out * 1.2, -s.out * 1.2, s.low]; m.high = [s.out * 1.2, s.out * 1.2, s.high]; return; }
  held.data = v; if (view.gl) { view.gl.bindBuffer(view.gl.ARRAY_BUFFER, held.buffer); view.gl.bufferData(view.gl.ARRAY_BUFFER, v, view.gl.DYNAMIC_DRAW); }
}
const closeUp = () => show.look === 'escapement';
function visible(p) { if (show.hidden.includes(p.layer)) return false; if (p.clear && !show.covers) return false; return !(closeUp() && (['bridges', 'dial', 'motion'].includes(p.layer) || p.name.startsWith('screw') || p.name === 'small-screw')); }
const lifted = (p, z) => (closeUp() ? 0 : show.explode / 100 * (p.layer === 'small' && p.name.startsWith('jewel') ? (z > 1 ? (p.name === 'jewel-pallets' ? 20 : LIFT.bridges) : 0) : p.name === 'lever-bridge' || p.name === 'small-screw' ? 20 : LIFT[p.layer]));
function bodies(now) {
  const m = moment(now), rows = [], below = view.camera.pitch < 0 ? 1 - 1.7 * Math.sin(view.camera.pitch) : 1;            // the light comes from above: the dial's side gets its own
  for (const p of scene.parts) { if (!visible(p)) continue; let a = p.turns === 'lever' ? m.lever : p.turns === 'balance' ? m.balance : p.turns ? p.turns[1] * m.wheel : 0; if (p.hand) a = p.turns[1] * (m.wheel - scene.beat.start) + clock / p.hand * TAU; const c = METAL[p.metal] || METAL.steel, clear = closeUp() && ['balance', 'fourth-wheel', 'third-wheel', 'center-wheel', 'collet'].includes(p.name);
    for (const [x, y, z, at] of p.places) if (!(closeUp() && p.name.startsWith('jewel') && z > 0)) rows.push({ mesh: p.mesh, m: turnZ(at + a), at: [x, y, z + lifted(p, z)], part: p.name, color: (p.name === sel ? [0.3, 0.62, 1] : c).map((v) => v * below), alpha: clear ? 0.16 : p.clear ? 0.4 : 1 }); }
  if (!show.hidden.includes('balance')) { hairspring(m.balance); rows.push({ mesh: 'hairspring', m: turnZ(0), at: [...scene.spring.at, closeUp() ? 0 : show.explode / 100 * LIFT.balance], part: 'hairspring', color: METAL.spring, alpha: closeUp() ? 0.14 : 1 }); }
  return rows;
}
function render(now) { const light = labTheme() === 'light'; const [w, t] = sizeCanvas(); if (!w || !t) return; view.draw({ bodies: bodies(now), light, sky: light ? [0.87, 0.89, 0.92] : [0.09, 0.1, 0.12] }); }
function look(how) {
  show.look = how; store(); views(); if (!scene || !view) return; const spread = closeUp() ? 0 : show.explode / 100 * 46, size = Math.hypot(scene.radius * 2, spread), narrow = Math.max(1, (over.clientHeight || 1) / (over.clientWidth || 1)), a = scene.gamma + Math.PI / 2;
  view.camera = how === 'escapement' ? { yaw: a - Math.PI / 2, pitch: 1.5, dist: 13 * narrow, target: [scene.at.pallets[0] * 0.75 + scene.at.escape[0] * 0.25, scene.at.pallets[1] * 0.75 + scene.at.escape[1] * 0.25, 0.4] }
    : { yaw: how === 'dial' ? scene.noon + Math.PI / 2 : how === 'back' ? scene.noon - Math.PI / 2 : how === 'side' ? 0 : -0.5, pitch: how === 'dial' ? -1.55 : how === 'back' ? 1.55 : how === 'side' ? 0 : 0.75, dist: size * 1.62 * narrow, target: [0, 0, closeUp() ? 0 : spread * 0.1] }; paint();
}

// -- charts ------------------------------------------------------------------------------------------------------------------------------------------------
const INKS = () => (labTheme() === 'light' ? { back: '#fcfcfb', text: '#24292f', soft: '#5b636d', grid: 'rgba(0,0,0,.09)', one: '#2a78d6', two: '#eb6834' } : { back: '#15181c', text: '#e6e9ec', soft: '#a3abb5', grid: 'rgba(255,255,255,.1)', one: '#3987e5', two: '#d95926' });
function ticks(a, b, n) { const raw_ = (b - a) / n || 1, e = 10 ** Math.floor(Math.log10(raw_)), s = [1, 2, 5, 10].find((k) => k * e >= raw_) * e, rows = []; for (let v = Math.ceil(a / s - 1e-9) * s; v <= b + s * 1e-9; v += s) rows.push(+v.toPrecision(10)); return rows; }
/** One chart: {title, unit, x: title of the lower axis, lines: [{name, color, rows: [[x, y]], dots}], zero, now: an x to mark}. */
function chart(c, { title, unit, x: under, lines, zero = false, now = null, low = null, high = null }) {
  const ink = INKS(), dpr = devicePixelRatio || 1, w = c.clientWidth, t = c.clientHeight; if (!w || !t) return; c.width = Math.round(w * dpr); c.height = Math.round(t * dpr); const q = c.getContext('2d'); q.scale(dpr, dpr); q.font = `12px ${getComputedStyle(c).fontFamily}`; q.fillStyle = ink.back; q.fillRect(0, 0, w, t);
  const all = lines.flatMap((l) => l.rows).filter((r) => r[1] !== null && Number.isFinite(r[1])); q.fillStyle = ink.text; q.font = `600 ${q.font}`; q.fillText(title, 12, 19); q.font = q.font.replace('600 ', ''); if (!all.length) { q.fillStyle = ink.soft; q.fillText('Nothing to show: the watch stands still', 12, 42); return; }
  let y0 = Math.min(...all.map((r) => r[1]), ...(zero ? [0] : [])), y1 = Math.max(...all.map((r) => r[1]), ...(zero ? [0] : [])); if (low !== null) { y0 = Math.min(y0, low); y1 = Math.max(y1, high); } const pad = (y1 - y0) * 0.08 || 1; y0 -= y0 === 0 ? 0 : pad; y1 += pad; const x0 = Math.min(...all.map((r) => r[0])), x1 = Math.max(...all.map((r) => r[0])), L = 48, R = 14, T = lines.length > 1 ? 44 : 30, B = 34, X = (v) => L + (v - x0) / (x1 - x0 || 1) * (w - L - R), Y = (v) => t - B - (v - y0) / (y1 - y0) * (t - T - B);
  q.lineWidth = 1; for (const v of ticks(y0, y1, 4)) { q.strokeStyle = ink.grid; q.beginPath(); q.moveTo(L, Y(v)); q.lineTo(w - R, Y(v)); q.stroke(); q.fillStyle = ink.soft; q.textAlign = 'right'; q.fillText(n3(v), L - 7, Y(v) + 4); } q.textAlign = 'center'; for (const v of ticks(x0, x1, w > 500 ? 8 : 5)) q.fillText(n3(v), X(v), t - B + 16); q.textAlign = 'right'; q.fillText(under, w - R, t - 4); q.textAlign = 'left'; q.fillStyle = ink.soft; q.fillText(unit, 12 + 8 + (() => { q.font = `600 ${q.font}`; const k = q.measureText(title).width; q.font = q.font.replace('600 ', ''); return k; })(), 19);
  if (lines.length > 1) { let at = L; for (const l of lines) { q.fillStyle = l.color; q.fillRect(at, 31, 14, 3); q.fillStyle = ink.text; q.fillText(l.name, at + 19, 36); at += 34 + q.measureText(l.name).width; } }
  if (now !== null && now >= x0 && now <= x1) { q.strokeStyle = ink.soft; q.setLineDash([3, 3]); q.beginPath(); q.moveTo(X(now), T); q.lineTo(X(now), t - B); q.stroke(); q.setLineDash([]); }
  for (const l of lines) { if (l.dots) { q.fillStyle = l.color; for (const [x, y] of l.rows) { q.beginPath(); q.arc(X(x), Y(y), 1.8, 0, TAU); q.fill(); } continue; } q.strokeStyle = l.color; q.lineWidth = 2; q.lineJoin = 'round'; q.beginPath(); let on = false; for (const [x, y] of l.rows) { if (y === null) { on = false; continue; } if (on) q.lineTo(X(x), Y(y)); else q.moveTo(X(x), Y(y)); on = true; } q.stroke(); }
  c.onpointermove = (e) => { hover = { c, x: e.offsetX }; paint(); }; c.onpointerleave = () => { hover = null; paint(); };
  if (hover?.c === c && hover.x >= L && hover.x <= w - R) { const at = x0 + (hover.x - L) / (w - L - R) * (x1 - x0), near = lines.map((l) => { const r = l.rows.filter((v) => v[1] !== null).reduce((a, b) => (Math.abs(b[0] - at) < Math.abs(a[0] - at) ? b : a), [Infinity, 0]); return [l, r]; }).filter(([, r]) => Number.isFinite(r[0])); if (!near.length) return; const px = X(near[0][1][0]); q.strokeStyle = ink.soft; q.lineWidth = 1; q.beginPath(); q.moveTo(px, T); q.lineTo(px, t - B); q.stroke(); const text = [`${n3(+near[0][1][0].toFixed(1))} ${under}`, ...near.map(([l, r]) => `${lines.length > 1 ? `${l.name}: ` : ''}${n3(+r[1].toFixed(2))} ${unit}`)], wide = Math.max(...text.map((s) => q.measureText(s).width)) + 16, bx = px + wide + 14 > w ? px - wide - 8 : px + 8; for (const [l, r] of near) { q.fillStyle = ink.back; q.beginPath(); q.arc(X(r[0]), Y(r[1]), 6, 0, TAU); q.fill(); q.fillStyle = l.color; q.beginPath(); q.arc(X(r[0]), Y(r[1]), 4, 0, TAU); q.fill(); } q.fillStyle = labTheme() === 'light' ? 'rgba(255,255,255,.95)' : 'rgba(34,39,46,.96)'; q.fillRect(bx, T + 2, wide, text.length * 17 + 8); q.strokeStyle = ink.grid; q.strokeRect(bx, T + 2, wide, text.length * 17 + 8); q.fillStyle = ink.text; text.forEach((s, i) => q.fillText(s, bx + 8, T + 18 + i * 17)); }
}
const canvas = (id, label) => h('canvas', { id, class: 'wt-chart', role: 'img', 'aria-label': label }), big = (label, value, unit) => h('div', { class: 'wt-big' }, h('span', {}, label), h('b', {}, value), h('i', {}, unit));
function table(head, rows) { return h('table', { class: 'wt-table' }, h('thead', {}, h('tr', {}, head.map((t) => h('th', {}, t)))), h('tbody', {}, rows.map((r) => h('tr', {}, r.map((v) => h('td', {}, v)))))); }
function timingView() {
  const box = $('wt-pages'); if (box.dataset.for !== `timing${turn}${heard ? heard.stamp : ''}`) {
    box.dataset.for = `timing${turn}${heard ? heard.stamp : ''}`; const r = heard, b = scene.beat, lift = h('input', { id: 'wt-lift', type: 'number', value: +(r?.lift ?? 52).toFixed(1), min: 20, max: 80, step: 0.1, title: 'Look it up for your movement; 52° is common' }), beats = h('select', { id: 'wt-beats' }, h('option', { value: '' }, 'finds it'), known.heard.map((n) => h('option', { value: n }, String(n)))), rates = scene.positions.filter((p) => p.rate !== null).map((p) => p.rate);
    box.replaceChildren(h('section', {}, h('h3', {}, 'This watch on the timing machine'), h('div', { class: 'wt-row' }, big('Rate', sign(b.rate), 's/day'), big('Amplitude', b.amplitude ? (b.amplitude / RAD).toFixed(0) : '—', '°'), big('Beat error', scene.facts[0].rows[2][1] === null ? '—' : scene.facts[0].rows[2][1].toFixed(1), 'ms'), big('Beat', String(Math.round(b.hz * 7200)), '/h')), canvas('wt-strip', 'How much each beat comes too early or too late'), h('p', { class: 'hl-note' }, 'The line rises when the watch gains. Two lines apart: it ticks unevenly.')),
      h('section', {}, h('h3', {}, 'In six positions'), table(['', 'Rate, s/day', 'Amplitude, °'], [...scene.positions.map((p) => [p.title, sign(p.rate), p.amplitude ? p.amplitude.toFixed(0) : 'stops']), ...(rates.length ? [['Mean', sign(rates.reduce((a, c) => a + c, 0) / rates.length), ''], ['Largest difference', (Math.max(...rates) - Math.min(...rates)).toFixed(1), '']] : [])])),
      h('section', {}, h('h3', {}, 'Listen to a real watch'), h('p', { class: 'hl-note' }, 'Lay your watch on the microphone of a phone in a quiet room, record half a minute, and open the recording here as a WAV file. It stays on this computer.'), h('div', { class: 'wt-ask' }, h('label', {}, 'Lift angle', lift, '°'), h('label', {}, 'Beats an hour', beats), h('button', { type: 'button', class: 'primary', onclick: () => $('wt-wav').click() }, 'Open a recording…'), h('button', { type: 'button', title: 'The simulated ticking of the watch on the screen', onclick: trying(async () => listen(new File([await (await raw('write', { design: doc, ending: 'wav' })).arrayBuffer()], 'this watch.wav'), scene.heard)) }, 'Try it with this watch')),
        r ? h('div', {}, h('h4', {}, r.file), h('div', { class: 'wt-row' }, big('Rate', sign(r.rate), 's/day'), big('Amplitude', r.amplitude ? r.amplitude.toFixed(0) : '—', '°'), big('Beat error', r.error.toFixed(1), 'ms'), big('Beat', String(r.beats), '/h')), canvas('wt-heard', 'The beats of the recording'), h('p', { class: 'hl-note' }, `${r.count} beats in ${r.seconds.toFixed(0)} s, ${r.missed} not clear. The beats alone tell the rate within ${Math.max(0.1, r.sure).toFixed(1)} s/day; the clock of the recorder adds its own error, often 1 to 4 s/day.${r.amplitude ? '' : ' The first sound of the beats is too soft to tell the amplitude.'}`)) : ''));
  }
  const ink = INKS(), rows = (list) => [{ name: 'Tick', color: ink.one, dots: true, rows: list.filter((_, i) => i % 2 === 0).map(([t, v]) => [t, -v]) }, { name: 'Tock', color: ink.two, dots: true, rows: list.filter((_, i) => i % 2).map(([t, v]) => [t, -v]) }];
  chart($('wt-strip'), { title: 'Ahead of time', unit: 'ms', x: 's', lines: scene.strip.length ? rows(scene.strip) : [], low: -2, high: 2 }); if (heard && $('wt-heard')) chart($('wt-heard'), { title: 'Ahead of time', unit: 'ms', x: 's', lines: rows(heard.rows), low: -2, high: 2 });
}
const listen = async (file, lift) => { $('wt-said').textContent = 'Listening…'; try { const beats = $('wt-beats')?.value || '', r = await (await raw(`listen?lift=${encodeURIComponent(lift)}&beats=${beats}`, file)).json(); heard = { ...r, file: file.name, stamp: Date.now() }; paint(); } finally { $('wt-said').textContent = ''; } };
function powerView() {
  const box = $('wt-pages'), c = scene.course, ink = INKS(); if (box.dataset.for !== `power${turn}`) {
    box.dataset.for = `power${turn}`; const d = scene.day;
    box.replaceChildren(h('section', {}, h('h3', {}, 'From fully wound until it stops'), h('div', { class: 'wt-row' }, big('Power reserve', c.hours.toFixed(0), 'h'), big('After a day', c.rows.length ? (c.rows.reduce((a, r) => (Math.abs(r.hour - 24) < Math.abs(a.hour - 24) ? r : a)).du || 0).toFixed(0) : '—', '°'), big('A day on the wrist', d.gain === null ? 'stops' : sign(d.gain), d.gain === null ? '' : 's')), canvas('wt-amp', 'Amplitude against hours'), canvas('wt-rate', 'Rate against hours'), canvas('wt-pull', 'Torque against hours')),
      h('section', {}, h('h3', {}, 'A day on the wrist'), h('p', { class: 'hl-note' }, 'Wound in the morning, 16 hours on the wrist in changing positions at 32 °C, 8 hours dial up at 20 °C.'), canvas('wt-day', 'What the watch gains in a day')), h('section', {}, h('h3', {}, 'Warm and cold'), canvas('wt-warm', 'Rate against temperature')));
  }
  const two = (a, b) => [{ name: 'Dial up', color: ink.one, rows: c.rows.map((r) => [r.hour, r[a]]) }, { name: 'Crown down', color: ink.two, rows: c.rows.map((r) => [r.hour, r[b]]) }], now = scene.hour + time / 3600;
  chart($('wt-amp'), { title: 'Amplitude', unit: '°', x: 'h', lines: two('du', 'cd'), now }); chart($('wt-rate'), { title: 'Rate', unit: 's/day', x: 'h', lines: two('rate_du', 'rate_cd'), zero: true, now }); chart($('wt-pull'), { title: 'Torque of the barrel', unit: 'N·mm', x: 'h', lines: [{ name: 'Torque', color: ink.one, rows: c.rows.map((r) => [r.hour, r.torque]) }], zero: true, now });
  chart($('wt-day'), { title: 'Gained since morning', unit: 's', x: 'h', lines: [{ name: 'Gained', color: ink.one, rows: [[0, 0], ...scene.day.rows.map((r) => [r.hour, r.gain])] }], zero: true }); chart($('wt-warm'), { title: 'Rate', unit: 's/day', x: '°C', lines: [{ name: 'Rate', color: ink.one, rows: scene.warm }], zero: true });
}

// -- the bars ---------------------------------------------------------------------------------------------------------------------------------------------
function views() {
  const mode = (m, t) => h('button', { type: 'button', 'aria-pressed': String(show.mode === m), onclick: () => { show.mode = m; store(); views(); paint(); } }, t), three = show.mode === '3d', from = (k, t, hint) => h('button', { type: 'button', title: hint, 'aria-pressed': String(show.look === k), onclick: () => look(k) }, t);
  $('wt-views').replaceChildren(mode('3d', '3D'), mode('timing', 'Timing'), mode('power', 'Power'), ...(three ? [h('hr'), from('corner', 'Corner', 'From a corner'), from('dial', 'Dial', 'From the side of the dial, 12 up'), from('back', 'Back', 'From the side of the bridges'), from('side', 'Side', 'From the side'), from('escapement', 'Escapement', 'Close to the lever, without the bridges. Run it slowly'), h('hr'), ...(closeUp() ? [] : Object.entries(known.layers).map(([k, t]) => h('button', { type: 'button', title: `Shows or hides: ${t}`, 'aria-pressed': String(!show.hidden.includes(k)), onclick: () => { show.hidden = show.hidden.includes(k) ? show.hidden.filter((q) => q !== k) : [...show.hidden, k]; store(); views(); paint(); } }, t))), h('button', { type: 'button', title: 'The cover hides the mainspring', 'aria-pressed': String(show.covers), onclick: () => { show.covers = !show.covers; store(); views(); paint(); } }, 'Barrel cover'), ...(closeUp() ? [] : [h('label', { class: 'wt-apart', title: 'Pulls the layers apart' }, 'Apart', h('input', { type: 'range', min: 0, max: 100, value: show.explode, oninput: (e) => { show.explode = Number(e.target.value); paint(); }, onchange: () => { store(); look(show.look || 'corner'); } }))])] : []));
  $('wt-picture').hidden = !three; $('wt-pages').hidden = three;
}
function bar() { const box = $('wt-pick'); box.replaceChildren(h('option', { value: '' }, name ? '' : 'Not saved yet'), h('optgroup', { label: 'Examples' }, known.examples.map((n) => h('option', { value: `example:${n}` }, n))), h('optgroup', { label: 'Your watches' }, known.watches.map((n) => h('option', { value: `own:${n}` }, n)))); box.value = known.watches.includes(name) ? `own:${name}` : ''; $('wt-dirty').textContent = dirty ? 'changed' : ''; $('wt-undo').disabled = !past.length; $('wt-redo').disabled = !ahead.length; play(); }
function play() { const b = $('wt-run'); b.textContent = running ? 'Pause' : 'Run'; b.setAttribute('aria-pressed', String(running)); $('wt-speed').replaceChildren(...SPEEDS.map(([v, t]) => h('button', { type: 'button', 'aria-pressed': String(show.speed === v), onclick: () => { show.speed = v; store(); play(); } }, t))); }
function run() { running = !running; last = 0; play(); paint(); }
async function leave() { return !dirty || askSure(`Discard the changes of “${name || 'this watch'}”?`); }
async function save(asNew) {
  let called = name; if (!called || asNew) { called = (await askText({ title: 'Save the watch', label: 'Name', value: name || doc.name || '', ok: 'Save' }))?.trim(); if (!called) return; }
  let r = await ask({ do: 'save', design: doc, name: called, over: called === name }); if (r.exists) { if (!await askSure(`Replace “${called}”?\nThere is a watch with this name already.`)) return; r = await ask({ do: 'save', design: doc, name: called, over: true }); } known.watches = r.watches; name = called; doc.name = called; dirty = false; bar(); toast(`Saved: ${r.saved}`);
}
function exporting() {
  return windowOf('Export', (close) => {
    const box = h('div', { class: 'ls-pad' }), about = { stl: 'For printers. Each part lies flat; equal parts come once with their number in the name. Springs are not in it: they are bought.', step: 'For CAD: solids at their real places. Curves are made of short flat faces.', dxf: 'For etching, wire cutting and lasers: each part from above by its widest section, beside each other.', svg: 'For drawing programs, in millimetres.', csv: 'All parts with material and size, for a spreadsheet. Springs are listed with their sizes.', wav: 'Half a minute of its ticking, as a microphone would hear it.' };
    let which = sel && partOf(sel) ? 'one' : 'all', ending = 'stl', scale = 1; const layerOf = (k) => scene.parts.filter((p) => p.layer === k).map((p) => p.name), who = () => (which === 'all' ? null : which === 'one' ? [sel] : layerOf(which)), called = () => name || doc.name || 'watch';
    const draw = () => { const solid = !['csv', 'wav'].includes(ending); box.replaceChildren(choice('File', '', ending, Object.entries(known.writes), (v) => { ending = v; draw(); }), ...(solid ? [choice('Parts', '', which, [['all', 'The whole watch'], ...(sel && partOf(sel) ? [['one', `Only: ${partOf(sel).title}`]] : []), ...Object.entries(known.layers)], (v) => { which = v; })] : []), ...(ending === 'wav' ? [] : [field('Scale', 'A model ten times as large can be printed and runs as a demonstration', { value: scale, unit: '×', low: 0.01, high: 1000, put: (v) => { scale = v || 1; } })]), h('p', { class: 'hl-note' }, about[ending]),
      h('div', { class: 'btn-row' }, h('button', { type: 'button', class: 'primary', onclick: trying(async () => { const r = await raw('write', { design: { ...doc, name: called() }, ending, only: solid ? who() : null, scale }), file = /filename="(.*)"/.exec(r.headers.get('Content-Disposition') || '')?.[1] || `watch.${ending}`; saveFile(await r.arrayBuffer(), file, 'application/octet-stream'); close(); toast(`${file} is ready`); }) }, 'Save the file'),
        ending === 'dxf' ? h('button', { type: 'button', title: 'Puts the outlines into the Laser drawing', onclick: trying(async () => { const r = await raw('write', { design: { ...doc, name: called() }, ending: 'dxf', only: who(), scale }), file = new File([await r.arrayBuffer()], `${called()}.dxf`); close(); showWorkspace('laser'); document.dispatchEvent(new CustomEvent('laser:add', { detail: [file] })); }) }, 'Cut it: to the Laser') : '')); }; draw(); return box;
  });
}
const wish = { beats: 28800, reserve: 40, leaves: 7 };
function finding() {
  return windowOf('Find a train', (close) => {
    const form = h('div', { class: 'gr-ask' }), list = h('div', { class: 'gr-plans', 'aria-live': 'polite' }); let mine = 0, later = 0;
    const work = () => { const now = ++mine; clearTimeout(later); list.replaceChildren(h('p', { class: 'hl-note' }, 'Looking…')); later = setTimeout(async () => { try { const r = await ask({ do: 'plans', design: doc, ask: wish }); if (now === mine) list.replaceChildren(...r.plans.map((p) => h('button', { type: 'button', onclick: () => { close(); edit(() => { doc.settings = p.settings; }); arrange(); } }, h('b', {}, p.title), h('span', {}, `${Math.round(p.beats)} beats an hour · runs ${p.hours.toFixed(0)} h · escape wheel of ${p.escape} · mainspring ${n3(p.spring)} mm thick`)))); } catch (e) { if (now === mine) list.replaceChildren(h('p', { class: 'hl-warn' }, e.message)); } }, 250); };
    const put = (k) => (v) => { wish[k] = Number(v) || 0; work(); };
    form.replaceChildren(choice('Beats an hour', '', wish.beats, known.beats.map((b) => [b, `${b} (${n3(b / 7200)} Hz)`]), put('beats')), field('Power reserve, at least', '', { value: wish.reserve, unit: 'h', high: 1000, put: put('reserve') }), choice('Leaves of a pinion, at least', 'More leaves run more evenly and are harder to make', wish.leaves, [6, 7, 8, 9, 10].map((n) => [n, String(n)]), put('leaves')), h('p', { class: 'hl-note' }, 'Teeth are named from the barrel on: barrel / centre pinion · centre wheel / third pinion · third wheel / fourth pinion · fourth wheel / escape pinion · escape wheel. The balance is fitted to the power, and the parts are arranged anew.'));
    work(); return h('div', { class: 'ls-pad' }, h('div', { class: 'gr-find' }, form, list));
  }, true);
}

// -- the mouse and the keys ------------------------------------------------------------------------------------------------------------------------------------
const spot = (e) => { const r = over.getBoundingClientRect(); return [e.clientX - r.left, e.clientY - r.top]; }, add3 = (a, b) => a.map((v, k) => v + b[k]);
over.onpointerdown = (e) => { if (!scene) return; over.focus(); over.setPointerCapture(e.pointerId); const [x, y] = spot(e); drag = { x, y, pan: e.button > 0 || e.shiftKey, main: e.button === 0, moved: false, cam: { ...view.camera, target: [...view.camera.target] } }; };
over.onpointermove = (e) => { const d = drag; if (!d) return; const [x, y] = spot(e), dx = x - d.x, dy = y - d.y; if (!d.moved && Math.hypot(dx, dy) < 4) return; d.moved = true;
  if (d.pan) { view.camera.target = d.cam.target; const l = view.lens(); view.camera.target = d.cam.target.map((v, k) => v - l.right[k] * dx * l.scale + l.up[k] * dy * l.scale); } else { view.camera.yaw = d.cam.yaw - dx * 0.008; view.camera.pitch = Math.max(-1.55, Math.min(1.55, d.cam.pitch + dy * 0.006)); } paint(); };
over.onpointerup = () => { const d = drag; drag = null; if (!d || d.moved || !d.main || !scene) return; const id = view.pick(d.x, d.y, bodies(going()).filter((b) => b.alpha === 1))?.body.part; sel = id && partOf(id) && id !== sel ? id : null; side(); $('wt-side').scrollTop = 0; paint(); };
over.onpointercancel = () => { drag = null; }; over.oncontextmenu = (e) => e.preventDefault(); over.ondblclick = () => look(show.look || 'corner');
over.addEventListener('wheel', (e) => { e.preventDefault(); if (!view || !scene) return; const [x, y] = spot(e), f = Math.exp(Math.max(-80, Math.min(80, e.deltaY * (e.deltaMode ? 20 : 1))) * 0.0018), c = view.camera, was = c.dist, next = Math.max(2, Math.min(2000, was * f)), l = view.lens(), k = 1 - next / was; c.target = add3(c.target, l.right.map((v, n) => (v * (x - l.w / 2) - l.up[n] * (y - l.h / 2)) * l.scale * k)); c.dist = next; paint(); }, { passive: false });
document.addEventListener('keydown', (e) => {
  if (!active() || !doc || e.target.matches('input:not([type=range]), textarea, select') || document.querySelector('.picker, dialog[open], #modal:not(.hidden)')) return; const k = e.key.toLowerCase(), ctrl = e.ctrlKey || e.metaKey, act = ctrl ? { z: () => (e.shiftKey ? back(ahead, past) : back(past, ahead)), y: () => back(ahead, past), s: () => save(e.shiftKey) }[k] : e.altKey ? null : { f: () => look(show.look || 'corner'), ' ': e.target.matches('button, summary') ? null : run }[k];
  if (act) { e.preventDefault(); e.stopImmediatePropagation(); trying(act)(); }
}, true);

$('wt-pick').onchange = trying(async () => { const [kind, ...rest] = $('wt-pick').value.split(':'), to = rest.join(':'); if (!to || !await leave()) { bar(); return; } $('wt-said').textContent = 'Working it out…'; try { const r = await ask({ do: kind === 'own' ? 'open' : 'example', name: to }); open(r.design, kind === 'own' ? to : ''); } finally { $('wt-said').textContent = ''; } });
$('wt-new').onclick = trying(async () => { if (await leave()) open(structuredClone(known.new), ''); }); $('wt-save').onclick = trying(() => save(false)); $('wt-saveas').onclick = trying(() => save(true));
$('wt-open').onclick = () => $('wt-file').click(); $('wt-file').onchange = trying(async (e) => { const file = e.target.files[0]; e.target.value = ''; if (!file || !await leave()) return; let d; try { d = JSON.parse(await file.text()); } catch { d = null; } if (d?.schema !== known.new.schema || typeof d.settings !== 'object') throw new Error(`${file.name} is no watch`); open(d, '', true); });
$('wt-wav').onchange = trying(async (e) => { const file = e.target.files[0]; e.target.value = ''; if (file) await listen(file, $('wt-lift').value || 52); });
$('wt-undo').onclick = () => back(past, ahead); $('wt-redo').onclick = () => back(ahead, past); $('wt-find').onclick = finding; $('wt-export').onclick = exporting; $('wt-run').onclick = run; $('wt-zero').onclick = () => { begin(); paint(); };
new ResizeObserver(paint).observe(over); new ResizeObserver(paint).observe($('wt-pages')); new MutationObserver(() => { if (active()) trying(enter)(); }).observe($('ws-watch'), { attributes: true, attributeFilter: ['class'] }); new MutationObserver(paint).observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] });
let entering = null;
function enter() { if (known) { last = 0; paint(); return undefined; } entering ||= (async () => { $('wt-said').textContent = 'Working it out…'; try { known = await ask({ do: 'list' }); $('wt-said').textContent = ''; } catch (e) { $('wt-said').textContent = /not found/i.test(e.message) ? 'The Lab that runs is older than this page: start it again.' : e.message; throw e; } finally { entering = null; } view ||= new View($('wt-canvas')); views(); open(structuredClone(known.new), ''); })(); return entering; }
if (active()) trying(enter)();
