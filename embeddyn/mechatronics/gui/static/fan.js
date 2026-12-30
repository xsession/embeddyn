// embeddyn Lab: the Fan workspace (gui/fan.py, mechatronics/fans/). The blades and the chamber of a blower are shaped here, simulated with
// their noise, and held against the first fan at equal cooling; a search adds fans of its own.
import { askFields, askSure } from './browse.js';
import { api, on, toast } from './store.js';
import { forget } from './gl3d.js';
import { asModule } from './setup.js';
import { cameraOn } from './partviews.js';
import { I, orbit, paint } from './render3d.js';

const $ = (id) => document.getElementById(id);
const make = (node, attrs, children) => {
  for (const [k, v] of Object.entries(attrs)) if (k.startsWith('on')) node[k] = v; else if (v !== undefined && v !== null && v !== false) node.setAttribute(k, v === true ? '' : v);
  node.append(...children.flat(Infinity).filter((c) => c !== null && c !== undefined && c !== false));
  return node;
};
const h = (tag, attrs = {}, ...children) => make(document.createElement(tag), attrs, children);
const s = (tag, attrs = {}, ...children) => make(document.createElementNS('http://www.w3.org/2000/svg', tag), attrs, children);
const ask = (body) => api('fan', { name, ...body }).catch((error) => { throw new Error(error.message.replace(/^\w+Error: /, '')); });
const trying = (work) => async (...a) => { try { return await work(...a); } catch (error) { toast(error.message, true); return undefined; } };
const active = () => $('ws-fan').classList.contains('active');
const num = (v, places = 1) => (v === null || v === undefined || !Number.isFinite(v) ? '—' : v.toLocaleString('en', { maximumFractionDigits: places, minimumFractionDigits: places }));
const signed = (v, places = 1) => (v === null || v === undefined ? '—' : `${v > 0 ? '+' : v < 0 ? '−' : ''}${num(Math.abs(v), places)}`);
const lasts = (t) => (t > 5400 ? `${num(t / 3600)} h` : t > 90 ? `${Math.round(t / 60)} min` : `${Math.round(t)} s`);
const colour = (what) => getComputedStyle($('ws-fan')).getPropertyValue(what).trim();

let known = null, name = '', study = null, progress = null, found = null, pick = '', tab = 'answer', look = null, first = null, solid = null, camera = null, busy = false, asked = 0;
let view = { x: 0, y: 0, k: 0 };
const TABS = [['answer', 'Quieter?'], ['spectrum', 'Spectrum'], ['effects', 'What each change does'], ['search', 'Search'], ['runs', 'Runs']];
const fanOf = (id) => study?.fans.find((f) => f.id === id);
const base = () => study.fans[0];

// -- the study ------------------------------------------------------------------------------------------------------------------------------
function take(next) { study = next.study; progress = next.progress; if (!fanOf(pick)) pick = base().id; }
async function open(to) { name = to; found = null; first = null; look = null; pick = ''; take(await ask({ do: 'open' })); view.k = 0; draw(); await Promise.all([shape(), results()]); }
async function results() { const of = name, answer = await ask({ do: 'results' }); if (of === name) { found = answer; tree(); answerTab(); } }

async function shape() {
  const turn = ++asked, run = study.run, mine = await ask({ do: 'look', design: fanOf(pick).design, run, outline: true });
  if (!first) first = pick === base().id ? mine : await ask({ do: 'look', design: base().design, run, outline: true });
  if (turn !== asked) return;
  look = mine; clear(); if ($('fn-solid').getAttribute('aria-pressed') === 'true') await body3d(); picture(); form();
}
async function change(field, value) {
  const next = await ask({ do: 'change', fan: pick, changes: { [field]: value } }), copy = next.fan !== pick;
  take(next); pick = next.fan; if (pick === base().id) first = null; if (copy) toast(`That fan has a run and stays as it is. The change is a new fan: ${fanOf(pick).name}`);
  draw(); await shape();
}
async function choose(id) { if (id === pick) return; pick = id; draw(); await shape(); }

// -- the list of fans ---------------------------------------------------------------------------------------------------------------------------
function stateOf(id) {
  const all = (progress?.runs || []).filter((r) => r.fan === id);
  for (const k of ['running', 'failed', 'waits', 'done']) if (all.some((r) => r.state === k)) return k;
  return '';
}
const SAYS = { running: 'is simulated now', failed: 'the simulation failed', waits: 'waits for its simulation', done: 'simulated', '': 'not simulated' };
function tree() {
  const of = found?.compare.fans || {}, rows = [base(), ...study.fans.slice(1).sort((a, b) => (of[a.id]?.cost ?? 99) - (of[b.id]?.cost ?? 99))];
  $('fn-tree').replaceChildren(h('header', {}, h('h3', {}, `Fans (${study.fans.length})`)), ...rows.map((f) => {
    const st = stateOf(f.id), one = of[f.id];
    return h('button', { class: 'hl-row fn-row', 'aria-current': f.id === pick && 'true', title: `${f.name}: ${SAYS[st]}\n${f.basis}`, 'data-fan': f.id, onclick: trying(() => choose(f.id)) },
      h('i', { class: `fn-state ${st}`, role: 'img', 'aria-label': SAYS[st] }), h('span', {}, f.name), h('small', {}, f.id === base().id ? (one ? `${num(one.dba)} dB` : 'original') : one?.louder !== undefined ? `${signed(one.louder)} dB` : ''));
  }));
}

// -- the measures -----------------------------------------------------------------------------------------------------------------------------------
function field(id, k, design) {
  const label = h('span', {}, k.label), title = [k.hint, k.basis && `Rests on: ${k.basis}.`, `Original: ${base().design[id]} ${k.unit}`].filter(Boolean).join('\n');
  let box;
  if (id === 'wall_texture') { box = h('select', { 'data-f': id }, [['dents', 'dents'], ['grooves', 'grooves']].map(([v, t]) => h('option', { value: v, selected: v === design[id] }, t))); box.onchange = () => trying(change)(id, box.value); }
  else {
    box = h('input', { type: 'number', step: k.step || 'any', min: 0, value: design[id], 'data-f': id });
    box.onchange = async () => { if (box.value === '' || await trying(async () => { await change(id, Number(box.value)); return true; })() !== true) box.value = design[id]; };
  }
  return h('label', { class: `hl-field ${design[id] !== base().design[id] ? 'fn-changed' : ''}`, title }, label, box, h('i', {}, k.unit));
}
function form() {
  const f = fanOf(pick), at = document.activeElement?.dataset?.f, scroll = $('fn-form').scrollTop, groups = Object.entries(known.groups).map(([g, title]) => [title, Object.entries(known.fields).filter(([, k]) => k.group === g)]);
  const title = h('input', { class: 'hl-name', value: f.name, 'aria-label': 'Name of the fan' }); title.onchange = trying(async () => { take(await ask({ do: 'rename', fan: pick, title: title.value })); draw(); });
  const waits = study.queue.some((q) => q.fan === pick && q.kind === 'noise'), one = found?.compare.fans[pick];
  const checks = look && [
    ['Outside', look.outer_mm.map((v) => num(v)).join(' × ') + ' mm', first && look.outer_mm.some((v, n) => v > first.outer_mm[n] + 0.05) && 'It is larger than the original.'],
    ['Imbalance', `${num(look.imbalance_g_mm, 2)} g·mm`, look.imbalance_g_mm > 0.02 * look.mass_g && 'The wheel would shake: use two waves or more.'],
    ['Stress in a blade', `${num(look.blade_stress_mpa, 1)} MPa`, look.blade_stress_mpa > 15 && 'High for a filled plastic.'],
    ['Blade tone', `${num(look.blade_passing_hz, 0)} Hz`],
    ...look.details.filter((d) => d.cells < 3).map((d) => [d.what[0].toUpperCase() + d.what.slice(1), `${num(d.cells)} cells`, d.cells < known.least_cells - 1e-6 && `The flow hardly sees ${num(d.mm, 2)} mm with cells of ${study.run.cell_mm} mm. The result would not count for it.`]),
  ];
  $('fn-form').replaceChildren(h('header', {}, title, f.id !== base().id && !f.fixed && h('button', { title: 'Take this fan out', 'aria-label': 'Remove the fan', onclick: trying(async () => { take(await ask({ do: 'remove', fan: pick })); draw(); await shape(); }) }, '✕')),
    h('p', { class: 'hl-note' }, f.basis, f.fixed && ' It has a run, so a change makes a new fan.'),
    h('div', { class: 'btn-row' }, !one && !waits && h('button', { class: 'primary', id: 'fn-queue', title: `Its flow and noise at ${num(study.run.rpm, 0)} rpm`, onclick: trying(async () => { take(await ask({ do: 'queue', fans: [pick] })); draw(); }) }, 'Queue for simulation'),
      waits && !one && stateOf(pick) === 'waits' && h('button', { onclick: trying(async () => { take(await ask({ do: 'unqueue', fans: [pick] })); draw(); }) }, 'Take off the queue'),
      h('button', { title: 'As an STL file for a printer, and a design for SolidCraft', onclick: trying(async () => { const files = await ask({ do: 'export', fan: pick }); toast(`Written: ${files.stl} and ${files.script}`); }) }, 'Export'),
      one && h('button', { title: 'Put this fan into a cooling system (laptop.json) of a project', onclick: trying(async () => { const to = await askFields({ title: 'Use the fan in a cooling system', fields: [{ label: 'The laptop.json of the project, with its whole path', value: localStorage.getItem('embeddynFanLaptop') || '' }], ok: 'Use' }); if (!to?.[0]) return; const done = await ask({ do: 'laptop', fan: pick, file: to[0].trim() }); localStorage.setItem('embeddynFanLaptop', done.file); toast(`Both fans in ${done.file} are now ${fanOf(pick).name}`); }) }, 'Use in a laptop')),
    checks && h('ul', { class: 'fn-checks' }, checks.map(([what, value, bad]) => h('li', { class: bad ? 'bad' : '', title: bad || '' }, h('span', {}, bad ? `⚠ ${what}` : what), h('b', {}, value)))),
    ...groups.flatMap(([title_, list]) => [h('h4', {}, title_), ...list.map(([id, k]) => field(id, k, f.design))]));
  $('fn-form').scrollTop = scroll; if (at) $('fn-form').querySelector(`[data-f="${at}"]`)?.focus();
}

// -- the picture ----------------------------------------------------------------------------------------------------------------------------------------
function path(c, layer) {
  const line = (points, begin) => points.forEach(([x, y], n) => (n || !begin ? c.lineTo(x, y) : c.moveTo(x, y)));
  line(layer.left, true);
  if (layer.closed) { c.closePath(); line(layer.right, true); c.closePath(); } else { line([...layer.right].reverse(), false); c.closePath(); }
}
function picture() {
  const canvas = $('fn-canvas'), wide = canvas.clientWidth, tall = canvas.clientHeight, dpr = devicePixelRatio || 1; if (!wide || !tall || !look) return;
  if (solid) { canvas.width = wide * dpr; canvas.height = tall * dpr; paint(canvas, camera, solid, { sky: [colour('--panel2'), colour('--bg')] }); return; }
  canvas.width = wide * dpr; canvas.height = tall * dpr;
  const c = canvas.getContext('2d'), [w, l, high] = look.outer_mm, all = look.layers.flatMap((p) => [...p.left, ...p.right]), mid = [0, 1].map((a) => { let lo = Infinity, hi = -Infinity; for (const p of all) { lo = Math.min(lo, p[a]); hi = Math.max(hi, p[a]); } return (lo + hi) / 2; });
  if (!view.k) view = { k: Math.min(wide / (w * 1.1), (tall - 10) / (l * 1.08)), x: mid[0], y: mid[1] };
  const z = Number($('fn-z').value) * high, cut = (from) => from.layers.filter((p) => z >= p.z[0] && z < p.z[1]);
  $('fn-zed').textContent = `${num(z, 2)} mm`;
  c.setTransform(dpr * view.k, 0, 0, -dpr * view.k, dpr * (wide / 2 - view.x * view.k), dpr * (tall / 2 + view.y * view.k));
  for (const part of ['housing', 'impeller', 'plate']) { c.fillStyle = colour(part === 'impeller' ? '--h-works' : part === 'plate' ? '--h-served' : '--muted'); for (const p of cut(look)) if (p.part === part) { c.beginPath(); path(c, p); c.fill('evenodd'); } }
  if ($('fn-ghost').checked && first && first !== look) { c.beginPath(); for (const p of cut(first)) path(c, p); c.strokeStyle = colour('--h-served'); c.lineWidth = 1.2 / view.k; c.stroke(); }
}
function clear() { solid?.forEach((b) => forget(b.mesh)); solid = null; }
async function body3d() {
  const turn = asked, { bodies } = await ask({ do: 'look', design: fanOf(pick).design, mesh: true }), all = bodies.flatMap((b) => b.vertices), mid = [0, 1].map((a) => { let lo = Infinity, hi = -Infinity; for (const p of all) { lo = Math.min(lo, p[a]); hi = Math.max(hi, p[a]); } return (lo + hi) / 2; });
  if (turn !== asked) return;
  clear();
  solid = bodies.filter((b) => b.name !== 'Upper cover').map((b) => {
    const data = new Float32Array(b.triangles.length * 27), index = Uint32Array.from({ length: b.triangles.length * 3 }, (_, n) => n), low = [Infinity, Infinity, Infinity], high = [-Infinity, -Infinity, -Infinity];
    b.triangles.forEach((t, n) => {                       // z is up in the fan, y in the picture
      const p = t.map((k) => { const v = b.vertices[k]; return [(v[0] - mid[0]) / 1000, v[2] / 1000, (mid[1] - v[1]) / 1000]; }), u = p[1].map((v, q) => v - p[0][q]), w = p[2].map((v, q) => v - p[0][q]);
      const turned = [u[1] * w[2] - u[2] * w[1], u[2] * w[0] - u[0] * w[2], u[0] * w[1] - u[1] * w[0]], long = Math.hypot(...turned) || 1;
      p.forEach((v, q) => { data.set([...v, 0, 0, 0, ...turned.map((x) => x / long)], 27 * n + 9 * q); for (let a = 0; a < 3; a++) { low[a] = Math.min(low[a], v[a]); high[a] = Math.max(high[a], v[a]); } });
    });
    return { mesh: { raw: true, data, index, box: [low, high], v: [], f: [] }, m: I(), color: b.part === 'impeller' ? [64, 122, 188] : [150, 156, 164], mat: 'matte' };
  });
  camera ||= framed();
}
/** The whole fan fills the picture, seen from above. */
function framed() {
  const canvas = $('fn-canvas'), ends = [0, 1].map((k) => [0, 1, 2].map((a) => 1000 * Math[k ? 'max' : 'min'](...solid.map((b) => b.mesh.box[k][a]))));
  return cameraOn({ low: ends[0], high: ends[1] }, canvas.clientWidth / canvas.clientHeight || 1.6, 0.9);
}
async function mode(to3d) {
  $('fn-flat').setAttribute('aria-pressed', !to3d); $('fn-solid').setAttribute('aria-pressed', to3d); for (const id of ['fn-cut', 'fn-ghost-label']) $(id).hidden = to3d;
  if (to3d) await body3d(); else clear();
  picture();
}

// -- the answers -------------------------------------------------------------------------------------------------------------------------------------------------
const tip = (e, text) => { const t = $('fn-tip'), r = $('ws-fan').getBoundingClientRect(); t.textContent = text; t.hidden = !text; if (text) { t.style.left = `${Math.min(e.clientX - r.left + 14, r.width - 330)}px`; t.style.top = `${e.clientY - r.top + 14}px`; } };
const untip = () => { $('fn-tip').hidden = true; };
const none = (text) => h('p', { class: 'hl-note' }, text);

function answers() {
  const all = found?.compare.fans || {}, of = study.fans.filter((f) => all[f.id]);
  if (!all[base().id]) return [none(`No answer yet: the others are held against ${base().name}, which has no finished run. Queue it and the fans to compare, and press Simulate.`)];
  const spread = found.compare.spread * Math.SQRT2, rows = of.filter((f) => f.id !== base().id).sort((a, b) => all[a.id].louder - all[b.id].louder), zero = all[base().id], out = [];
  const best = rows.find((f) => all[f.id].cost < -2 * spread);
  out.push(h('div', { class: 'hl-stats' }, h('div', {}, h('b', {}, `${num(zero.dba)} dB(A)`), h('span', {}, `${base().name}, ${num(study.run.rpm, 0)} rpm`)), h('div', {}, h('b', {}, `${num(zero.flow, 2)} m³/h`), h('span', {}, 'its flow')),
    h('div', {}, h('b', {}, best ? `${signed(all[best.id].louder)} dB` : '—'), h('span', {}, best ? `at equal flow: ${best.name}` : rows.length ? 'nothing is clearly quieter yet' : 'no other fan is simulated yet')), h('div', {}, h('b', {}, `± ${num(spread)} dB`), h('span', {}, 'a difference by chance'))));
  if (rows.length) {
    const wide = Math.max(420, $('fn-answer').clientWidth - 24), left = Math.min(230, wide * 0.36), right = 56, high = 24, lo = Math.min(-1, ...rows.map((f) => all[f.id].louder - spread)), hi = Math.max(1, ...rows.map((f) => all[f.id].louder + spread)), x = (v) => left + (v - lo) / (hi - lo) * (wide - left - right), tall = rows.length * high + 34, ticks = [];
    const step = [0.5, 1, 2, 5, 10].find((d) => (hi - lo) / d < 9) || 20; for (let v = Math.ceil(lo / step) * step; v <= hi; v += step) ticks.push(v);
    out.push(h('div', {}, h('h3', {}, 'Louder or quieter than the original at equal flow, dB(A)'), s('svg', { class: 'fn-chart', viewBox: `0 0 ${wide} ${tall}`, role: 'img', 'aria-label': 'Differences of the noise at equal flow. The table below has the numbers' },
      ticks.map((v) => [s('line', { class: Math.abs(v) < 1e-9 ? 'zero' : 'grid', x1: x(v), x2: x(v), y1: 0, y2: tall - 20 }), s('text', { x: x(v), y: tall - 6, 'text-anchor': 'middle' }, signed(v, step < 1 ? 1 : 0))]),
      rows.map((f, n) => { const v = all[f.id].louder, y = n * high + high / 2; return s('g', {}, s('text', { class: f.id === pick ? 'chosen' : 'name', x: 0, y: y + 4 }, f.name.length > 36 ? `${f.name.slice(0, 35)}…` : f.name), s('line', { x1: x(v - spread), x2: x(v + spread), y1: y, y2: y, stroke: 'var(--h-works)', 'stroke-width': 2, 'stroke-opacity': 0.5 }),
        s('circle', { cx: x(v), cy: y, r: 5, fill: 'var(--h-works)', stroke: 'var(--bg)', 'stroke-width': 2 }), s('text', { class: 'name', x: wide, y: y + 4, 'text-anchor': 'end' }, signed(v)),
        s('rect', { class: 'hit', x: 0, y: y - high / 2, width: wide, height: high, onclick: trying(() => choose(f.id)), onpointermove: (e) => tip(e, `${f.name}: ${signed(v, 2)} ± ${num(spread, 2)} dB at equal flow, at ${num(study.run.rpm * all[f.id].speed, 0)} rpm`), onpointerleave: untip })); }))));
  }
  const tone = (one) => { const t = one.tones.find(([m]) => m === 'user')?.[1]; return t?.length ? 10 * Math.log10(t.reduce((a, [, l]) => a + 10 ** (l / 10), 0)) : null; };
  out.push(h('table', { class: 'hl-table hl-result' }, h('thead', {}, h('tr', {}, [['fan'], ['equal flow, dB', 'Its noise against the original when both give the same flow, so the same cooling'], ['same speed, dB(A)', `At ${num(study.run.rpm, 0)} rpm`], ['blade tones, dB', 'The blade-passing tone and its harmonics together, at the user'], ['flow', 'At the same speed, against the original'], ['shaft power', 'At equal flow, against the original'], ['speed for it', 'Where it gives the original’s flow']].map(([t, why]) => h('th', { class: t === 'fan' ? '' : 'num', title: why }, t)))),
    h('tbody', {}, [base(), ...rows].map((f) => { const one = all[f.id]; return h('tr', {}, h('td', {}, f.name), [f.id === base().id ? '—' : signed(one.louder, 2), num(one.dba, 2), num(tone(one)), `${num(100 * one.flow_share)} %`, `${num(100 * one.more_power)} %`, `${num(study.run.rpm * one.speed, 0)} rpm`].map((t) => h('td', { class: 'num' }, t))); }))));
  out.push(none('Simulated, not measured. The motor, its bearing and what the case hums along with are not in it. Speeds are converted with the fan laws, noise with 50 dB for ten times the speed.'));
  return out;
}

function spectrum() {
  const of = (id) => found?.rows.find((r) => r.name === found.compare.fans[id]?.run), mine = of(pick), zero = of(base().id), shown = [[base(), zero, '--h-works'], pick !== base().id && [fanOf(pick), mine, '--h-served']].filter((r) => r && r[1]?.spectrum.length);
  if (!shown.length) return [none('No spectrum yet: neither this fan nor the original has a finished run.')];
  // so many narrow lines are drawn as the energy in each of 160 steps
  const wide = Math.max(420, $('fn-answer').clientWidth - 24), tall = 250, left = 40, lo = 100, hi = Math.max(...shown.map(([, r]) => r.spectrum.at(-1)[0])), x = (f) => left + Math.log(f / lo) / Math.log(hi / lo) * (wide - left - 8);
  const curves = shown.map(([f, r, col]) => { const bins = new Map(); for (const [hz, db] of r.spectrum) if (hz >= lo) { const k = Math.floor(Math.log(hz / lo) / Math.log(hi / lo) * 160); const b = bins.get(k) || [0, 0, 0]; bins.set(k, [b[0] + 10 ** (db / 10), b[1] + hz, b[2] + 1]); } return [f, col, [...bins.values()].map(([e, hz, n]) => [hz / n, 10 * Math.log10(e)])]; });
  const top = Math.ceil(Math.max(...curves.flatMap(([, , p]) => p.map((q) => q[1]))) / 10) * 10, low = top - 60, y = (db) => 6 + (top - Math.max(low, db)) / (top - low) * (tall - 30), bpf = zero?.row.blade_passing_hz || mine.row.blade_passing_hz;
  return [h('div', { class: 'hl-legend' }, curves.map(([f, col]) => h('span', {}, h('i', { style: `background:var(${col})` }), f.name))),
    s('svg', { class: 'fn-chart', viewBox: `0 0 ${wide} ${tall}`, role: 'img', 'aria-label': 'Spectrum of the noise at the user', onpointerleave: untip, onpointermove: (e) => { const r = e.currentTarget.getBoundingClientRect(), f = lo * (hi / lo) ** (((e.clientX - r.left) / r.width * wide - left) / (wide - left - 8)); if (f < lo || f > hi) { untip(); return; } tip(e, `${num(f, 0)} Hz: ${curves.map(([g, , p]) => `${g.name} ${num(p.reduce((a, q) => (Math.abs(q[0] - f) < Math.abs(a[0] - f) ? q : a))[1])} dB`).join(', ')}`); } },
      [0, 20, 40, 60].map((d) => [s('line', { class: 'grid', x1: left, x2: wide - 8, y1: y(top - d), y2: y(top - d) }), s('text', { x: left - 6, y: y(top - d) + 4, 'text-anchor': 'end' }, String(top - d))]), [100, 200, 500, 1000, 2000, 5000, 10000].filter((f) => f <= hi).map((f) => s('text', { x: x(f), y: tall - 8, 'text-anchor': 'middle' }, f >= 1000 ? `${f / 1000}k` : String(f))),
      bpf <= hi && [s('line', { class: 'zero', x1: x(bpf), x2: x(bpf), y1: 4, y2: tall - 24, 'stroke-dasharray': '2 3' }), s('text', { x: x(bpf) - 4, y: 14, 'text-anchor': 'end' }, 'blade tone')],
      curves.map(([, col, p]) => s('polyline', { points: p.map(([f, db]) => `${x(f).toFixed(1)},${y(db).toFixed(1)}`).join(' '), fill: 'none', stroke: `var(${col})`, 'stroke-width': 2, 'stroke-linejoin': 'round' }))),
    none(`Hz along, dB up (not weighted, energy in each of 160 steps), at the user's place. The cells carry sound up to ${num(shown[0][1].row.valid_up_to_hz, 0)} Hz.`)];
}

function effects() {
  if (!found?.effects.length) return [none('After three finished runs the Lab fits what each change does to the noise at equal flow. “Add single changes” gives a good start.')];
  const all = found.effects, hi = Math.max(1, ...all.flatMap((e) => e.db.map((v, n) => Math.min(4, v + (e.tried ? e.sigma[n] : 0))))), lo = Math.min(-1, ...all.flatMap((e) => e.db.map((v, n) => Math.max(-6, v - (e.tried ? e.sigma[n] : 0))))), W = 200, H = 90, y = (v) => 6 + (hi - Math.max(lo, Math.min(hi, v))) / (hi - lo) * (H - 12);
  return [none('Each alone, from all runs so far: dB against the original at equal flow, with the range it lies in two times out of three. All on one scale. One that was never tried is a guess and shows as such.'), h('div', { class: 'fn-small' }, [...all].sort((a, b) => Math.min(...a.db) - Math.min(...b.db)).map((e) => {
    const a = e.x[0], b = e.x.at(-1), x = (v) => 4 + (v - a) / (b - a || 1) * (W - 8), best = e.db.indexOf(Math.min(...e.db));
    return h('div', { title: known.fields[e.field]?.hint || 'Above 0 dents, below 0 grooves' }, h('h4', {}, e.label), h('small', {}, e.tried && e.db[best] > -0.05 ? 'no gain seen so far' : e.tried ? `lowest ${signed(e.db[best])} ± ${num(e.sigma[best])} dB at ${num(e.x[best], 2)} ${e.unit}` : 'not tried yet'), s('svg', { class: 'fn-chart', viewBox: `0 0 ${W} ${H + 14}`, role: 'img', 'aria-label': `${e.label}: noise over its range` },
      s('line', { class: 'zero', x1: 4, x2: W - 4, y1: y(0), y2: y(0) }), s('polygon', { points: [...e.x.map((v, n) => [x(v), y(e.db[n] + e.sigma[n])]), ...e.x.map((v, n) => [x(v), y(e.db[n] - e.sigma[n])]).reverse()].map((p) => p.map((q) => q.toFixed(1)).join(',')).join(' '), fill: 'var(--h-works)', 'fill-opacity': 0.18 }),
      e.tried > 0 && s('polyline', { points: e.x.map((v, n) => `${x(v).toFixed(1)},${y(e.db[n]).toFixed(1)}`).join(' '), fill: 'none', stroke: 'var(--h-works)', 'stroke-width': 2 }), s('text', { x: 4, y: H + 11 }, `${num(a, 2)}`), s('text', { x: W - 4, y: H + 11, 'text-anchor': 'end' }, `${num(b, 2)} ${e.unit}`)));
  }))];
}

const GAPS = 'wall_cut';
function searching() {
  const plan = study.search, made = study.fans.filter((f) => f.by === 'search').length, send = trying(async (body) => { take(await ask({ do: 'settings', search: body })); draw(); results(); });
  const box = (key, label, hint, scale = 1, more = {}) => { const b = h('input', { type: 'number', value: +(plan[key] * scale).toFixed(3), 'data-s': key, ...more }); b.onchange = () => send({ [key]: Number(b.value) / scale }); return h('label', { class: 'hl-field', title: hint }, h('span', {}, label), b, h('i', {}, scale === 100 ? '%' : '')); };
  const turn = h('input', { type: 'checkbox', checked: plan.on, id: 'fn-search-on' }); turn.onchange = () => send({ on: turn.checked });
  const goal = h('select', {}, [['user', 'at the user'], ['mean', 'mean of all sides']].map(([v, t]) => h('option', { value: v, selected: v === plan.goal }, t))); goal.onchange = () => send({ goal: goal.value });
  const every = study.usual || {}, fields = [...new Set([...Object.keys(plan.vary), ...Object.keys(every)])];
  const ranges = fields.map((f) => { const k = f === GAPS ? { label: 'Dents (+) or grooves (−)', unit: 'mm', hint: 'Depth of the texture in the scroll’s wall' } : known.fields[f], now = plan.vary[f] || every[f]; const use = h('input', { type: 'checkbox', checked: !!plan.vary[f], 'aria-label': `Change ${k.label}` });
    const [a, b] = now.map((v, n) => h('input', { type: 'number', step: 'any', value: v, disabled: !plan.vary[f], 'aria-label': `${k.label}, ${n ? 'highest' : 'lowest'}` })), set = () => { const vary = { ...plan.vary }; if (use.checked) vary[f] = [Number(a.value), Number(b.value)]; else delete vary[f]; send({ vary }); };
    for (const i of [use, a, b]) i.onchange = set; return [use, h('span', { title: k.hint }, k.label), a, b, h('i', { class: 'hl-note' }, k.unit)]; });
  return [h('p', { class: 'hl-note' }, 'The search tries each change by itself first, then combinations that should be quieter or are not known yet, and learns from every run. Its fans are no larger than the original, stay in balance and have details that the flow can see.'),
    h('label', { class: 'hl-tick' }, turn, `Search for a quieter fan (${made} of ${plan.runs} made)`), h('div', { class: 'hl-two' }, h('div', { style: 'display:grid;gap:6px;align-content:start' }, box('runs', 'Fans to try', 'The search stops after so many', 1, { min: 1, max: 200 }), h('label', { class: 'hl-field' }, h('span', {}, 'Quiet'), goal, h('i')), box('least_flow', 'Least flow', 'At equal speed, against the original. Less counts as 0.5 dB louder for each percent', 100), box('most_power', 'Most power', 'On the shaft at equal flow, against the original. More counts as 0.1 dB louder for each percent', 100),
      !!pace() && none(`A fan takes about ${lasts(pace())}, so ${plan.runs - made} more take ${lasts(pace() * Math.max(0, plan.runs - made))}.`)), h('div', { class: 'fn-range' }, h('span'), h('small', { class: 'hl-note' }, 'may change'), h('small', { class: 'hl-note' }, 'from'), h('small', { class: 'hl-note' }, 'to'), h('span'), ranges))];
}
/** Seconds that a noise run takes here, from the one that is on or the last that was. */
function pace() { const now = progress?.runs.find((r) => r.state === 'running' && r.noise && r.share > 0.02); if (now) localStorage.setItem('embeddynFanPace', String(now.left_s / (1 - now.share))); return Number(localStorage.getItem('embeddynFanPace')) || 0; }

function runs() {
  const all = progress.runs, card = h('select', { 'aria-label': 'Graphics card' }, [['', 'the fastest'], ...known.cards.map((c) => [c, c])].map(([v, t]) => h('option', { value: v, selected: v === study.card }, t))); card.onchange = trying(async () => { take(await ask({ do: 'settings', card: card.value })); draw(); });
  const fixed = all.some((r) => r.state !== 'waits'), box = (key, label, unit, hint) => { const b = h('input', { type: 'number', step: 'any', value: study.run[key], disabled: fixed, 'data-r': key }); b.onchange = trying(async () => { try { take(await ask({ do: 'settings', run: { [key]: Number(b.value) } })); first = null; draw(); await shape(); } catch (error) { b.value = study.run[key]; throw error; } }); return h('label', { class: 'hl-field', title: fixed ? 'There are runs already, and runs that differ in this cannot be compared: begin a new study' : hint }, h('span', {}, label), b, h('i', {}, unit)); };
  return [h('div', { class: 'hl-two' }, h('div', { style: 'display:grid;gap:6px;align-content:start' }, h('label', { class: 'hl-field' }, h('span', {}, 'Graphics card'), card, h('i')), box('rpm', 'Speed', 'rpm', 'Of all runs'), box('fin_loss', 'Loss in the fins', 'heads', 'Pressure lost in the fins, in dynamic pressures of the outlet’s speed')),
    h('div', { style: 'display:grid;gap:6px;align-content:start' }, box('cell_mm', 'Cells', 'mm', 'Half the size takes 16 times as long. Details need two cells'), box('settle_turns', 'Turns to settle', '', 'Before anything is measured'), box('measure_turns', 'Turns measured', '', 'More turns make the noise surer'))),
    all.length ? h('table', { class: 'hl-table hl-result' }, h('thead', {}, h('tr', {}, ['fan', 'for', 'speed', 'state', ''].map((t) => h('th', {}, t)))), h('tbody', {}, all.map((r) => h('tr', {}, h('td', {}, fanOf(r.fan)?.name || r.fan), h('td', {}, r.noise ? 'noise and flow' : 'flow'), h('td', {}, `${num(r.rpm, 0)} rpm`), h('td', { class: r.state === 'failed' ? 'hl-warn' : '', title: r.error || '' }, r.state === 'failed' ? `failed: ${r.error}` : r.state),
      h('td', {}, r.state === 'running' && r.share !== undefined && h('div', { class: 'fn-meter', role: 'progressbar', 'aria-valuenow': Math.round(100 * r.share), title: `${Math.round(100 * r.share)} %, ${lasts(r.left_s)} left` }, h('i', { style: `width:${100 * r.share}%` }))))))) : none('Nothing is queued. Choose a fan and press “Queue for simulation”.'),
    all.some((r) => r.state === 'failed') && h('button', { onclick: trying(async () => { take(await ask({ do: 'retry' })); draw(); }) }, 'Try the failed ones again')];
}
function answerTab() {
  $('fn-tabs').replaceChildren(...TABS.map(([id, t]) => h('button', { role: 'tab', 'aria-selected': String(id === tab), onclick: () => { tab = id; answerTab(); } }, t)));
  if ($('fn-answer').contains(document.activeElement) && document.activeElement.matches('input[type=number]')) return;      // not under the fingers
  $('fn-answer').replaceChildren(...{ answer: answers, spectrum, effects, search: searching, runs }[tab]().flat().filter(Boolean));
}

// -- the whole --------------------------------------------------------------------------------------------------------------------------------------------------------------
function bar() {
  const now = progress?.runs.find((r) => r.state === 'running'), waits = progress?.runs.filter((r) => r.state === 'waits').length || 0, on_ = !!progress?.working;
  $('fn-pick').replaceChildren(h('option', { value: '' }, known?.studies.length ? 'Choose a study' : 'No study yet'), ...(known?.studies || []).map((n) => h('option', { value: n, selected: n === name }, n)));
  $('fn-start').hidden = on_; $('fn-stop').hidden = !on_; $('fn-stop').disabled = !!progress?.stopping;
  for (const id of ['fn-singles', 'fn-start', 'fn-report']) $(id).disabled = !study || !known?.ready;
  $('fn-new').disabled = !known?.ready;
  $('fn-said').classList.toggle('hl-warn', !on_ && !!progress?.error);
  $('fn-said').textContent = !progress ? '' : progress.stopping ? 'stopping…' : now ? `${fanOf(now.fan)?.name || now.fan}: ${now.share === undefined ? 'begins' : `${Math.round(100 * now.share)} %, ${lasts(now.left_s)} left`}${waits ? `, ${waits} more wait` : ''}${progress.card ? ` (${progress.card})` : ''}` : on_ ? progress.what : progress.error ? `It ended: ${progress.error}` : waits ? `${waits} wait: press Simulate` : '';
}
function draw() {
  bar(); const none_ = !study; $('fn-empty').hidden = !none_; $('fn-body').hidden = none_;
  const building = known?.build.state === 'working'; $('fn-build').hidden = !known || known.ready || !!asModule(); $('fn-module').innerHTML = known && !known.ready ? asModule('open this tab again') : ''; $('fn-build').disabled = building; $('fn-new2').hidden = !known?.ready;
  $('fn-log').hidden = !(building || known?.build.state === 'failed'); $('fn-log').textContent = known?.build.state === 'failed' ? known.build.error : (known?.build.log || []).join('\n');
  if (none_) return;
  tree(); if (look) form(); answerTab(); picture();
}
async function list() { known = await ask({ do: 'list' }); }
async function begin() {
  const answer = await askFields({ title: 'A new fan study', fields: [{ label: `Its name (a folder in ${known.folder})`, value: 'Quieter blower' }, { label: 'Begin from', options: Object.entries(known.starts), value: 'legion' }], ok: 'Begin' });
  if (!answer?.[0]) return;
  await ask({ do: 'create', name: answer[0].trim(), start: answer[1] }); await list(); await open(answer[0].trim());
}
/** While something goes on: how far it is, and the results when a run is done. */
async function follow() {
  if (busy || !active()) return; busy = true;
  try {
    if (known?.build.state === 'working') { await list(); draw(); }
    if (study && name) {
      const of = name, was = progress, next = await ask({ do: 'status' }), done = (p) => p.runs.filter((r) => r.state === 'done').length;
      if (of === name) { if (next.fans !== study.fans.length || done(next.progress) !== done(was)) { take(await ask({ do: 'open' })); draw(); await results(); } else { progress = next.progress; bar(); if (JSON.stringify(was) !== JSON.stringify(progress)) { tree(); if (tab === 'runs') answerTab(); } } }
    }
  } catch { /* the Lab is restarting: the next look will tell */ } finally { busy = false; }
}
async function enter() {
  if (!known?.ready) { await list(); draw(); const last = localStorage.getItem('embeddynFanStudy'); if (last && known.ready && known.studies.includes(last)) await open(last); } else { if (study) { answerTab(); picture(); } follow(); }
}

$('fn-pick').onchange = trying(async () => { const to = $('fn-pick').value; if (to) { localStorage.setItem('embeddynFanStudy', to); await open(to); } else bar(); });
for (const id of ['fn-new', 'fn-new2']) $(id).onclick = trying(async () => { await begin(); if (name) localStorage.setItem('embeddynFanStudy', name); });
$('fn-build').onclick = trying(async () => { await ask({ do: 'build' }); await list(); draw(); });
$('fn-singles').onclick = trying(async () => { take(await ask({ do: 'singles' })); draw(); toast('Each change is a fan of its own now. Queue those you want to simulate'); });
$('fn-start').onclick = trying(async () => { take(await ask({ do: 'start' })); draw(); });
$('fn-stop').onclick = trying(async () => { const now = progress.runs.find((r) => r.state === 'running'); if (now?.share > 0.05 && !await askSure(`The run of ${fanOf(now.fan)?.name} is ${Math.round(100 * now.share)} % done and would begin anew.\nStop it?`, { ok: 'Stop' })) return; take(await ask({ do: 'stop' })); draw(); });
$('fn-report').onclick = trying(async () => { const { text } = await ask({ do: 'report' }), url = URL.createObjectURL(new Blob([text], { type: 'text/html' })); h('a', { href: url, download: `${name.replace(/[^\w.-]+/g, '-')}-report.html` }).click(); setTimeout(() => URL.revokeObjectURL(url), 10000); });
$('fn-flat').onclick = trying(() => mode(false)); $('fn-solid').onclick = trying(() => mode(true)); $('fn-z').oninput = picture; $('fn-ghost').onchange = picture; $('fn-fit').onclick = () => { view.k = 0; if (camera && solid) camera = framed(); picture(); };
{
  const canvas = $('fn-canvas'); let from = null, asks = 0; const eye = {}; const again = () => { if (!solid) return; cancelAnimationFrame(asks); asks = requestAnimationFrame(picture); };
  for (const k of ['yaw', 'pitch', 'dist', 'target']) Object.defineProperty(eye, k, { enumerable: true, get: () => (camera ? camera[k] : k === 'target' ? [0, 0, 0] : 0), set: (v) => { if (camera && solid) camera[k] = v; } });
  orbit(canvas, eye, again, { min: 0.02, max: 1 });
  canvas.addEventListener('pointerdown', (e) => { if (!solid && look) { from = [e.clientX, e.clientY, view.x, view.y]; canvas.setPointerCapture(e.pointerId); } });
  canvas.addEventListener('pointermove', (e) => { if (from) { view.x = from[2] - (e.clientX - from[0]) / view.k; view.y = from[3] + (e.clientY - from[1]) / view.k; picture(); } });
  for (const k of ['pointerup', 'pointercancel']) canvas.addEventListener(k, () => { from = null; });
  canvas.addEventListener('wheel', (e) => { if (solid || !look) return; e.preventDefault(); const r = canvas.getBoundingClientRect(), dx = e.clientX - r.left - r.width / 2, dy = r.height / 2 - (e.clientY - r.top), k = Math.min(400, Math.max(1, view.k * Math.exp(-e.deltaY * 0.0015))); view.x += dx / view.k - dx / k; view.y += dy / view.k - dy / k; view.k = k; picture(); }, { passive: false });
}
new ResizeObserver(() => { if (active() && study) { view.k = 0; picture(); answerTab(); } }).observe($('fn-canvas'));
new MutationObserver(() => { if (active()) trying(enter)(); }).observe($('ws-fan'), { attributes: true, attributeFilter: ['class'] });
on('theme', () => { if (study) draw(); });
setInterval(follow, 3000);
if (active()) trying(enter)();
