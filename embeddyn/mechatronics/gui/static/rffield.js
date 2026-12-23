// embeddyn Lab: the 3-D field page of the RF / EMC workspace. An RF layout, a patch antenna or a noise source in any CAD design becomes an
// antenna study in SolidCraft's Multiphysics workspace; it runs in the background, and its result comes back here (rffield.py).
import { askSure } from './browse.js';
import { COLORS, eng, num, plot, smith } from './rfplot.js';
import { fieldView, stopView } from './rffield3d.js';
import { toast } from './store.js';

const LIMITS = [['fcc-b-radiated-3m', 'FCC class B'], ['fcc-a-radiated-10m', 'FCC class A']];
const f = { info: null, design: '', study: '', open: null, result: null, emission: null, heat: null, timer: 0, kit: null, busy: '', turn: 0, lost: false };
const $ = (id) => document.getElementById(id);
const metres = (v, name) => { const x = Number(v); if (!Number.isFinite(x)) throw new Error(`${name}: a number in millimetres`); return x; };
const hertz = (v) => { const m = /^\s*([\d.]+(?:e[+-]?\d+)?)\s*([kMG]?)(?:Hz)?\s*$/i.exec(v); if (!m) throw new Error(`${v}: write a frequency such as 2.4G`); return Number(m[1]) * ({ k: 1e3, m: 1e6, g: 1e9 }[m[2].toLowerCase()] || 1); };
const triple = (v, name) => { const p = String(v).trim().split(/[\s,;]+/).map((x) => metres(x, name)); if (p.length !== 3) throw new Error(`${name}: three numbers, X Y Z`); return p; };
const slug = (v) => String(v || 'design').replace(/[^\w.-]+/g, '_').replace(/^\.+/, '').slice(0, 50) || 'design';

const clock = (job) => { const g = job.progress?.goals?.[0]; return `${Math.round(job.seconds)} s${g?.value != null ? `, step ${job.progress.step}, field energy at ${num(g.value, 0)} dB` : ''}`; };
async function refresh() { f.info = await f.kit.api('rffield'); }
async function pick(design, study = '') {
  const turn = ++f.turn;                                                   // a later choice makes this one's answers stale
  f.design = design; f.open = null; f.result = null; f.emission = null; f.heat = null; f.study = '';
  if (design) { const open = await f.kit.api(`rffield/open?design=${encodeURIComponent(design)}`); if (turn !== f.turn) return; f.open = open; const s = f.open.studies.find((x) => x.id === study) || f.open.studies.at(-1); f.study = s?.id || ''; }
  draw(); await readResult(); if (turn === f.turn) draw();
}
const study = () => f.open?.studies.find((s) => s.id === f.study);
const fromDoc = () => f.kit.doc() && f.design === `${slug(f.kit.doc().id || 'rf')}_layout.sc`;
async function readResult() {
  const turn = f.turn, key = f.study; f.result = null;
  if (!study()?.runs.length) return;
  f.reading = true;
  try { const r = await f.kit.api('rffield/result', { design: f.design, study: key, doc: fromDoc() ? f.kit.doc() : null }); if (turn === f.turn && key === f.study) f.result = r; }
  finally { if (turn === f.turn && key === f.study) f.reading = false; }
}
async function make(kind, body) {
  f.busy = 'Building the CAD design…'; draw();
  try {
    let r = await f.kit.api(`rffield/${kind}`, body);
    if (r.exists) { if (!await askSure(`${r.exists} exists. Build it again? Its runs and any change made in SolidCraft are lost.`)) { f.busy = ''; return draw(); } r = await f.kit.api(`rffield/${kind}`, { ...body, replace: true }); }
    f.busy = ''; await refresh(); await pick(r.design, r.study);
    toast(`${r.design} is ready${r.notes.length ? `: ${r.notes[0]}` : ''}`);
  } finally { f.busy = ''; draw(); }
}
async function run() {
  await f.kit.api('rffield/run', { design: f.design, study: f.study }); await refresh(); draw(); watch();
}
function watch() {
  clearTimeout(f.timer);
  f.timer = setTimeout(async () => {
    try {
      const was = f.info.job; await refresh(); f.lost = false; const now = f.info.job;
      if (now.state === 'running') { const e = $('rff-time'); if (e) e.textContent = clock(now); return watch(); }
      if (was.state === 'running') { if (now.state === 'failed') toast(now.error, true); if (now.design === f.design) await pick(f.design, f.study); else draw(); }
    } catch (error) { if (!f.lost) toast(`${error.message}. Asking again…`, true); f.lost = true; watch(); }       // the Lab may only be busy or starting again
  }, f.lost ? 4000 : 700);
}

function draw() {
  const { h, form, card, rows } = f.kit, host = $('rff'); if (!host || !f.info) return;
  const m = f.info, job = m.job, running = job.state === 'running', list = m.designs;
  const missing = [!m.cli && 'its command line', !m.solver && 'its field solver'].filter(Boolean);
  const source = localStorage.getItem('embeddynRffSource') || 'layout', doc = f.kit.doc();
  const pickSource = h('select', { onchange: (e) => { localStorage.setItem('embeddynRffSource', e.target.value); draw(); } }, ...[['layout', 'The copper of the RF design'], ['patch', 'A patch antenna'], ['source', 'A noise source in a CAD design']].map(([k, t]) => h('option', { value: k, selected: k === source }, t)));
  const val = (id, d) => $(id)?.value || d;
  const makers = {
    layout: () => h('div', { class: 'rfd-form' }, h('p', { class: 'rfd-note' }, `Board, ground and every strip of “${doc?.name || doc?.id || 'the design'}” become bodies, with a port at each end. For designs made of microstrip lines, stubs and vias.`),
      h('div', { class: 'go' }, h('button', { class: 'primary', disabled: !doc || !m.cli || !!f.busy, onclick: () => make('layout', { doc, name: `${slug(doc.id || 'rf')}_layout` }).catch((e) => toast(e.message, true)) }, 'Build the CAD design'))),
    patch: () => form('field:patch', [{ name: 'name', label: 'Name', value: 'patch_antenna' }, { name: 'f0', label: 'Frequency', value: `${val('rfTargetMHz', 2442)}M` }, { name: 'er', label: 'εr', value: val('rfPatchEr', 4.4) }, { name: 'h', label: 'Board thickness', value: val('rfPatchH', 1.6), unit: 'mm' }, { name: 'tand', label: 'tan δ', value: val('rfPatchLoss', 0.02) },
      { name: 'w', label: 'Width', value: '', unit: 'mm', hint: 'by formula' }, { name: 'l', label: 'Length', value: '', unit: 'mm', hint: 'by formula' }, { name: 'feed', label: 'Feed from the middle', value: '', unit: 'mm', hint: 'by formula' }],
    [['Build the CAD design', (v) => make('patch', { name: slug(v.name), target_frequency_hz: hertz(v.f0), dielectric_constant: Number(v.er), substrate_thickness_m: metres(v.h, 'Board thickness') / 1e3, loss_tangent: Number(v.tand), ...(v.w ? { width_m: v.w / 1e3 } : {}), ...(v.l ? { length_m: v.l / 1e3 } : {}), ...(v.feed ? { feed_offset_m: v.feed / 1e3 } : {}) }), true]]),
    source: () => form('field:source', [{ name: 'name', label: 'Study', value: 'Emission' }, { name: 'from', label: 'From X Y Z', value: '0 0 0', unit: 'mm', text: 'on one conductor' }, { name: 'to', label: 'To X Y Z', value: '0 0 2', unit: 'mm', text: 'on another, straight along one axis' }, { name: 'z', label: 'Source resistance', value: '50', unit: 'Ω' }, { name: 'start', label: 'From', value: '100M' }, { name: 'stop', label: 'To', value: '1G' },
      { name: 'plastic', label: 'Not metal', value: '', hint: 'lid:3.0, board:4.4', text: 'body: εr' }],
    [['Add the study', (v) => { if (!f.design) throw new Error('Choose a design first'); return make('source', { design: f.design, name: v.name, from: triple(v.from, 'From'), to: triple(v.to, 'To'), z: Number(v.z), start: hertz(v.start), stop: hertz(v.stop), dielectric: Object.fromEntries(v.plastic.split(',').filter((x) => x.trim()).map((x) => { const [a, b] = x.split(':'); return [a.trim(), Number(b)]; })) }); }, true]]),
  };
  const s = study(), scrolled = host.scrollTop;
  host.replaceChildren(h('div', { class: 'rfd-split' }, h('div', {},
    missing.length ? h('div', { class: 'rfd-form' }, h('h3', {}, 'SolidCraft'), h('p', { class: 'rfd-note' }, `Not built yet: ${missing.join(' and ')}. In externals/solidcraft run:`), ...m.build.map((b) => h('p', { class: 'rfd-note' }, h('code', {}, b)))) : null,
    h('div', { class: 'rfd-form' }, h('h3', {}, 'Make a study from'), h('div', { class: 'go' }, pickSource)), makers[source](),
    h('div', { class: 'rfd-form' }, h('h3', {}, 'Design and study'), h('div', { class: 'go' }, h('select', { id: 'rff-design', disabled: !!f.busy, onchange: (e) => pick(e.target.value).catch((x) => toast(x.message, true)) }, h('option', { value: '' }, 'Choose a CAD design…'), ...list.map((d) => h('option', { value: d.design, selected: d.design === f.design }, d.design))),
      f.open?.studies.length ? h('select', { onchange: (e) => { f.study = e.target.value; f.emission = null; f.heat = null; readResult().then(draw, (x) => { toast(x.message, true); draw(); }); } }, ...f.open.studies.map((x) => h('option', { value: x.id, selected: x.id === f.study }, x.name))) : null),
      f.open && !f.open.studies.length ? h('p', { class: 'rfd-note' }, `${f.open.bodies.length} bodies, no antenna study yet. Add one with “A noise source in a CAD design”, or in SolidCraft: Multiphysics, Project, New Antenna Study.`) : null,
      s ? h('p', { class: 'rfd-note' }, s.runs.length ? `${s.runs.length} run${s.runs.length > 1 ? 's' : ''} kept${s.runs.at(-1).stale ? '; the study changed since' : ''}.` : 'Not run yet.') : null,
      h('div', { class: 'go' }, running ? h('button', { onclick: (e) => { e.currentTarget.disabled = true; f.kit.api('rffield/cancel', {}).catch((x) => toast(x.message, true)); } }, 'Stop') : h('button', { class: 'primary', disabled: !s || !m.solver || !!f.busy, onclick: () => run().catch((x) => toast(x.message, true)) }, 'Run the field solver'),
        h('button', { disabled: !f.design, title: 'See the bodies, the ports and the fields on the model', onclick: () => { localStorage.setItem('embeddynLabMechDesign', f.design); document.querySelector('[data-ws="mechanical"]').click(); } }, 'Show in Mechanical')),
      running ? h('p', { class: 'rfd-note', role: 'status' }, `Solving ${job.design}: `, h('span', { id: 'rff-time' }, clock(job)), '. A run ends when the field has died away: seconds for a small antenna, minutes for a filter or a closed metal box.') : f.busy ? h('p', { class: 'rfd-note', role: 'status' }, f.busy) : null,
      !running && job?.state === 'failed' && job.design === f.design && job.study === f.study ? h('p', { class: 'rfd-note bad', role: 'alert' }, `The last run failed: ${job.error}`) : null)),
  h('div', { class: 'rfd-out', id: 'rff-out' })));
  if (f.result) results(card, rows); else $('rff-out').append(h('p', { class: 'empty-state' }, f.reading ? 'Reading the result…' : 'A study’s S-parameters, gain, heat and field strength appear here after its run.'));
  host.scrollTop = scrolled;
}

function results(card, rows) {
  const { h, figure, table } = f.kit, r = f.result, out = $('rff-out'), names = Object.keys(r.db), later = [];
  const wanted = names.filter((n) => n === 's11' || n === 's21'), curves = [];
  wanted.forEach((n, i) => { curves.push({ name: `${n.toUpperCase()} field`, x: r.f, y: r.db[n].map((v) => Math.max(v, -60)), color: COLORS[i] }); if (r.circuit) curves.push({ name: `${n.toUpperCase()} circuit`, x: r.f, y: r.circuit[n].map((v) => Math.max(v, -60)), color: COLORS[i], dash: true }); });
  const key = (c) => h('span', {}, h('i', { class: 'rfd-key', style: `background:${c.color}${c.dash ? ';opacity:.45' : ''}` }), c.name);
  const a = figure('Field solver', ...curves.map(key)), b = r.s11 ? figure('S11, field solver') : null;
  later.push(() => plot(a.canvas, { series: curves })); if (b) later.push(() => smith(b.canvas, { curves: [{ re: r.s11[0], im: r.s11[1], f: r.f, name: 'S11', color: COLORS[0] }], z0: r.z0 }));
  out.append(h('div', { class: 'rfd-pair' }, a.e, b?.e || null));
  if (r.fields.length) { const design = f.design, study = f.study; out.append(fieldView(h, `${design} ${study} ${r.run}`, () => f.kit.api('rffield/field', { design, study }))); }
  const cards = r.fields.map((x) => card(eng(x.frequency_hz, 'Hz'), rows([['Gain', `${num(x.gain_dbi)} dBi`], ['Directivity', `${num(x.directivity_dbi)} dBi`], ['Efficiency', `${num(100 * x.efficiency, 1)} %`], ['Strongest towards', `θ ${num(x.peak_theta_deg, 0)}°, φ ${num(x.peak_phi_deg, 0)}°`], ['Into the port', `${eng(x.accepted_w, 'W', 3)} of ${eng(r.power, 'W', 3)}`], r.fields.length && ['Heat in the bodies', eng(Object.values(x.heat_w).reduce((p, q) => p + q, 0), 'W', 3)]])));
  const save = r.touchstone && h('button', { onclick: () => { const l = h('a', { href: URL.createObjectURL(new Blob([r.touchstone])), download: r.file }); l.click(); setTimeout(() => URL.revokeObjectURL(l.href), 1000); } }, 'Save Touchstone'), lay = r.touchstone && f.kit.doc() && h('button', { title: 'Lay this result over the curves of the open RF design', onclick: () => f.kit.compare(r.file, r.touchstone) }, 'Compare in Design');
  out.append(h('div', { class: 'rfd-cards' }, card('Result', rows([['Best match', `${num(r.best.s11_db, 1)} dB at ${eng(r.best.frequency_hz, 'Hz')}`], ['Grid', `${r.grid.cells.join(' × ')} cells`], ['Energy left', r.grid.energy_left_db.map((v) => `${num(v, 0)} dB`).join(', ')], r.resonances.length && ['Resonances', r.resonances.slice(0, 6).map((x) => `${eng(x.frequency_hz, 'Hz')} (Q ${num(x.q, 0)})`).join(', ')], ...r.lumped.map((x) => x.at[0] && [x.name, `${eng(x.at[0].voltage_v, 'V', 3)}, ${eng(x.at[0].current_a, 'A', 3)}, ${eng(x.at[0].heat_w, 'W', 3)}`])]), h('div', { class: 'go' }, save, lay)), ...cards));
  for (const n of r.notes) out.append(h('p', { class: 'rfd-note' }, n));
  if (r.emission.points.length > 1) emission(out, later);
  if (r.fields.length) heat(out);
  requestAnimationFrame(() => later.forEach((w) => w()));
}

function emission(out, later) {
  const { h, form, figure, api } = f.kit;
  const go = async (v) => {
    f.emission = await api('rffield/emission', { emission: f.result.emission, power: f.result.power, z0: f.result.z0, args: { kind: v.kind, ...(v.kind === 'clock' ? { clock: hertz(v.clock), volts: Number(v.volts), rise: Number(v.rise) * 1e-9, duty: Number(v.duty) / 100 } : { dbuv: Number(v.dbuv) }), limit: v.limit, reflection_db: v.floor ? 6 : 0 } });
    draw();
  };
  const e = f.emission, fig = e && figure(`Field strength at ${e.distance} m`, e.title ? h('span', { style: 'color:var(--err)' }, e.title) : null);
  const verdict = !e ? null : e.margin == null ? 'The limit does not reach into this band.' : `${e.pass ? 'Under the limit' : 'Over the limit'} by ${num(Math.abs(e.margin), 1)} dB at ${eng(e.worst_hz, 'Hz')}.${e.unjudged ? ` The limit line covers ${eng(e.unjudged.from_hz, 'Hz')} to ${eng(e.unjudged.to_hz, 'Hz')}; outside it the field reaches ${num(e.unjudged.level, 0)} dBµV/m at ${eng(e.unjudged.at_hz, 'Hz')}, which is not judged.` : ''}`;
  out.append(h('div', { class: 'rfd-split' }, form('field:emission', [{ head: 'Emission of a signal' }, { name: 'kind', label: 'Signal', value: 'clock', options: [['clock', 'Clock'], ['level', 'Level at all frequencies']] }, { name: 'clock', label: 'Clock', value: '25M', when: (v) => v.kind === 'clock' }, { name: 'volts', label: 'Swing', value: '3.3', unit: 'V', when: (v) => v.kind === 'clock' }, { name: 'rise', label: 'Rise time', value: '2', unit: 'ns', when: (v) => v.kind === 'clock' }, { name: 'duty', label: 'Duty', value: '50', unit: '%', when: (v) => v.kind === 'clock' },
    { name: 'dbuv', label: 'Into 50 Ω', value: '60', unit: 'dBµV', when: (v) => v.kind === 'level' }, { name: 'limit', label: 'Limit', value: 'fcc-b-radiated-3m', options: LIMITS }, { name: 'floor', label: 'Floor reflection, +6 dB', value: true, check: true }], [['Compare with the limit', go, true]]),
  h('div', { class: 'rfd-out' }, verdict ? h('p', { role: 'status', style: `margin:0;color:var(--${e.margin == null ? 'muted' : e.pass ? 'ok' : 'err'})` }, verdict) : h('p', { class: 'rfd-note' }, 'An estimate for the strongest direction, not a compliance test: cables, which often radiate most, count only when they are bodies of the design.'), fig?.e || null)));
  if (fig) later.push(() => { const seen = e.f.map((x, i) => i).filter((i) => e.limit?.[i] != null); plot(fig.canvas, { ylabel: 'dBµV/m', series: [{ name: 'field', x: e.f, y: e.level, color: COLORS[1] }, ...(seen.length ? [{ name: 'limit', x: seen.map((i) => e.f[i]), y: seen.map((i) => e.limit[i]), color: '#d6504a' }] : [])] }); });
}

function heat(out) {
  const { h, form, table } = f.kit, t = f.heat;
  const go = async (v) => {
    f.heat = await f.kit.api('rffield/heat', { design: f.design, study: f.study, power: Number(v.power), ambient: Number(v.ambient), extra: Object.fromEntries(v.extra.split(',').filter((x) => x.trim()).map((x) => { const [a, b] = x.split(':'); return [a.trim(), Number(b)]; })) }); draw();
  };
  const use = t && fromDoc() && h('button', { onclick: () => { f.kit.setTemperature(t.board); toast(`The RF design is now computed at ${num(t.board, 0)} °C`); } }, `Use ${num(t.board, 0)} °C in the RF design`);
  out.append(h('div', { class: 'rfd-split' }, form('field:heat', [{ head: 'Heat of the losses' }, { name: 'power', label: 'Power sent in', value: '1', unit: 'W' }, { name: 'ambient', label: 'Air', value: '25', unit: '°C' }, { name: 'extra', label: 'More heat', value: '', hint: 'amplifier:0.8', text: 'body: W' }], [['Estimate the temperature', go, true], ['Add an airflow study', async () => { const r = await f.kit.api('rffield/airflow', { design: f.design, study: f.study }); toast(`${r.design} has an airflow study with this heat. Finish and run it in SolidCraft.${r.notes.length ? ` ${r.notes[0]}` : ''}`); }]]),
    h('div', { class: 'rfd-out' }, t ? h('div', { class: 'ct-card' }, h('h4', {}, t.title), table(['Body', 'Heat'], t.bodies.map((b) => [b.name, eng(b.heat_w, 'W', 3)])), ...t.notes.map((n) => h('p', { class: 'rfd-note' }, n)), h('div', { class: 'go' }, use)) : h('p', { class: 'rfd-note' }, 'What the board and the metal lose becomes heat in them.'))));
}

/** Show the page. `kit` holds the helpers of the Design page and its open design. */
export async function openField(kit) {
  f.kit = kit;
  try {
    await refresh();
    const last = localStorage.getItem('embeddynRffDesign'), asked = JSON.parse(localStorage.getItem('embeddynRffOpen') || 'null');
    localStorage.removeItem('embeddynRffOpen');                              // what KiCad's plugin asked for
    if (asked && f.info.designs.some((d) => d.design === asked[0])) await pick(...asked);
    else if (!f.design && f.info.designs.some((d) => d.design === last)) await pick(last); else draw();
    if (f.info.job.state === 'running') watch();
  } catch (error) { toast(error.message, true); }
}
export function leaveField() { stopView(); if (f.design) localStorage.setItem('embeddynRffDesign', f.design); }
/** Build a study another page asked for, once this page is up. */
export async function buildStudy(kind, body) { try { for (let i = 0; i < 200 && (!f.info || !$('rff')); i++) await new Promise((r) => setTimeout(r, 50)); await make(kind, body); } catch (error) { toast(error.message, true); } }
