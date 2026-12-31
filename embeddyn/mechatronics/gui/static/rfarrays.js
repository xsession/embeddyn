// embeddyn Lab: the page Arrays and radar of the RF / EMC workspace. A beam-forming array, finding directions with it, a dish, and a radar
// on an antenna that turns (embeddyn/rf/design/beamdesign.py). What is designed goes to the schematic as a part (radar/catalog.py).
import { Designer, shapes, startOf } from './antennadesign.js';
import { addPart, refreshPorts } from './ops.js';
import { COLORS, eng, num, plot, tip } from './rfplot.js';
import { state, toast } from './store.js';

const $ = (id) => document.getElementById(id), store = (k, v) => { try { if (v === undefined) return localStorage.getItem(k); localStorage.setItem(k, v); } catch { /* private window */ } return null; };
const HOT = [[13, 8, 30], [84, 15, 109], [149, 27, 105], [207, 60, 77], [243, 112, 40], [251, 170, 32], [250, 238, 120]];
const hot = (t) => { const x = Math.max(0, Math.min(0.9999, t)) * (HOT.length - 1), i = Math.floor(x); return HOT[i].map((c, k) => c + (HOT[i + 1][k] - c) * (x - i)); };
const deg = (v, n = 2) => (v == null ? '–' : `${num(v, n)}°`), km = (m) => (m >= 1000 ? `${num(m / 1000, 1)} km` : `${num(m, 0)} m`);
let kit = null, now = '', outs = {}, wait = 0, turn = 0;

/** The part with what was designed, on the open project's schematic. */
async function place(part, id, values) {
  if (!state.graph) throw new Error('No project is open');
  const nodes = state.graph.nodes, node = await addPart(id, nodes.length ? Math.min(...nodes.map((n) => n.x)) + 80 : 320, nodes.length ? Math.max(...nodes.map((n) => n.y)) + 180 : 80);
  Object.assign(node.spec.options.parameters ||= {}, Object.fromEntries(Object.entries(values).filter(([, v]) => v !== null).map(([k, v]) => [k, typeof v === 'number' ? Number(v.toPrecision(7)) : v])));
  await refreshPorts(node);
  toast(`${part} ${node.id} is on the schematic of ${state.graph.name || 'the project'}, with these values`);
}
const placer = (text, id, values) => { const { h } = kit; return h('button', { title: 'A part with these values on the schematic of the open project, with its 3-D body', onclick: async (e) => { const b = e.currentTarget; b.disabled = true; try { await place(text, id, values); } catch (error) { toast(error.message, true); } finally { b.disabled = false; } } }, `Place ${text.toLowerCase()} on the schematic`); };

/** What the array sends into the half space before it, seen from there: across to the right, up to the top. A click steers. */
function paintMap(canvas, map, marks, steer) {
  const r = canvas.getBoundingClientRect(), d = devicePixelRatio || 1; if (r.width < 40) return;
  canvas.width = Math.round(r.width * d); canvas.height = Math.round(r.height * d);
  const g = canvas.getContext('2d'), n = map.n, size = Math.min(r.width - 16, r.height - 30), x0 = (r.width - size) / 2, y0 = 6, pic = Object.assign(document.createElement('canvas'), { width: n, height: n }), p = pic.getContext('2d'), img = p.createImageData(n, n);
  for (let j = 0; j < n; j++) for (let i = 0; i < n; i++) { const db = map.db[(n - 1 - j) * n + i], k = 4 * (j * n + i); if (db === null) continue; const c = hot((db + 40) / 40); img.data.set([c[0], c[1], c[2], 255], k); }
  p.putImageData(img, 0, 0); g.scale(d, d); g.imageSmoothingEnabled = true; g.save(); g.beginPath(); g.arc(x0 + size / 2, y0 + size / 2, size / 2, 0, 7); g.clip(); g.drawImage(pic, x0, y0, size, size); g.restore();
  const css = getComputedStyle(document.documentElement), at = (u, v) => [x0 + (u + 1) / 2 * size, y0 + (1 - v) / 2 * size];
  g.strokeStyle = 'rgba(255,255,255,.35)'; g.lineWidth = 1; for (const a of [30, 60, 90]) { g.beginPath(); g.arc(x0 + size / 2, y0 + size / 2, Math.sin(a * Math.PI / 180) * size / 2, 0, 7); g.stroke(); }
  g.font = '11px system-ui'; g.fillStyle = 'rgba(255,255,255,.8)'; g.textAlign = 'center'; for (const a of [30, 60]) g.fillText(`${a}°`, x0 + size / 2, y0 + size / 2 - Math.sin(a * Math.PI / 180) * size / 2 - 3);
  for (const m of marks) { const [x, y] = at(Math.sin(m.az * Math.PI / 180) * Math.cos(m.el * Math.PI / 180), Math.sin(m.el * Math.PI / 180)); g.strokeStyle = m.color; g.lineWidth = 2; g.beginPath(); if (m.cross) { g.moveTo(x - 5, y - 5); g.lineTo(x + 5, y + 5); g.moveTo(x + 5, y - 5); g.lineTo(x - 5, y + 5); } else g.arc(x, y, 7, 0, 7); g.stroke(); }
  const bar = y0 + size + 8; for (let i = 0; i < size; i++) { const c = hot(i / size); g.fillStyle = `rgb(${c.map(Math.round).join(',')})`; g.fillRect(x0 + i, bar, 1.5, 6); }
  g.fillStyle = css.getPropertyValue('--muted'); g.textAlign = 'left'; g.fillText('−40 dB', x0 - 4, bar + 16); g.textAlign = 'right'; g.fillText('0 dB', x0 + size + 4, bar + 16);
  const from = (e) => { const q = canvas.getBoundingClientRect(), u = (e.clientX - q.left - x0) / size * 2 - 1, v = 1 - (e.clientY - q.top - y0) / size * 2; return u * u + v * v < 0.995 ? { u, v, el: Math.asin(v) * 180 / Math.PI, az: Math.atan2(u, Math.sqrt(1 - u * u - v * v)) * 180 / Math.PI } : null; };
  canvas.onpointermove = (e) => { const q = from(e); if (!q) return tip(''); const i = Math.round((q.u + 1) / 2 * (n - 1)), j = Math.round((q.v + 1) / 2 * (n - 1)), db = map.db[j * n + i]; tip(`${num(q.az, 1)}° across, ${num(q.el, 1)}° up\n${db == null ? '–' : num(db, 1)} dB`, e); };
  canvas.onpointerleave = () => tip(''); canvas.style.cursor = 'crosshair'; canvas.onclick = (e) => { const q = from(e); if (q) steer(q.az, q.el); };
}
function csv(name, list) {
  const head = Object.keys(list[0]), text = [head.join(','), ...list.map((r) => head.map((k) => r[k] ?? '').join(','))].join('\n');
  const a = Object.assign(document.createElement('a'), { href: URL.createObjectURL(new Blob([`${text}\n`], { type: 'text/csv' })), download: name }); a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 2000);
}

const PAGES = () => {
  const { F, h, figure, card, rows, table, key } = kit, note = (text, bad) => h('p', { class: `rfd-note${bad ? ' bad' : ''}` }, text), cards = (...list) => h('div', { class: 'rfd-cards' }, ...list.filter(Boolean)), shaped = (v) => ['taylor', 'chebyshev'].includes(v.taper);
  return {
    antenna: { title: 'Antenna designer', text: 'An antenna from its sizes, or wire by wire: match, beam, currents, and sizes that do it better.', custom: designer },
    beams: { title: 'Beam-forming array', text: 'Many small antennas whose phases move the beam. Click the map to steer.', fields: [{ head: 'Elements' }, F('f', 'Frequency', '9.4G', 'Hz'), F('nx', 'Columns', '16'), F('ny', 'Rows', '8'), F('dx', 'Spacing across', '0.5', 'λ'), F('dy', 'Spacing up', '', 'λ', { hint: 'the same' }),
      F('layout', 'Placed as', 'grid', '', { options: [['grid', 'a grid'], ['staggered', 'staggered rows'], ['disc', 'a disc'], ['ring', 'a ring']] }), F('element', 'Element, cos^q', '1.3', '', { text: 'How directed one element is: power as the cosine of the angle to this power' }),
      { head: 'Beam' }, F('az', 'Across', '0', '°'), F('el', 'Up', '0', '°'), F('scan', 'Steered up to', '60', '°'), F('taper', 'Taper', 'taylor', '', { options: [['uniform', 'none'], ['taylor', 'Taylor'], ['chebyshev', 'Chebyshev'], ['cosine', 'cosine']] }), F('sidelobe', 'Side lobes', '25', 'dB', { when: shaped }), F('nulls', 'Deaf towards', '', '°', { hint: '-20; 35/10', text: 'Directions without reception: across or across/up' }),
      { head: 'As built' }, F('bits', 'Phase shifter', '6', 'bit', { text: '0: any phase' }), F('step', 'Attenuator step', '0', 'dB'), F('failed', 'Dead elements', '0', '%'), F('f2', 'Also at', '', 'Hz', { hint: '9.0G', text: 'The same phases at another frequency: the beam moves' }),
      { head: 'Radio' }, F('power', 'Each element', '20', 'dBm'), F('loss', 'Losses', '1', 'dB'), F('nf', 'Noise figure', '3', 'dB'), F('sky', 'Sky noise', '100', 'K')], show: (r, out, v) => {
      const cut = (k, name) => { const c = r.cuts[k], f = figure(name, h('span', {}, key(COLORS[0]), ' as built'), h('span', {}, key(COLORS[1]), ' ideal'), c.other && h('span', {}, key(COLORS[2]), ` at ${v.f2}Hz`)); return { f, c }; };
      const a = cut('az', 'Across, through the beam'), b = cut('el', 'Upwards, through the beam'), m = figure('All directions, seen from the front');
      const warn = [r.grating.length ? note(`A second beam as strong as the first at ${r.grating.map((g) => `${num(g.az, 0)}°/${num(g.el, 0)}°`).join(', ')}: elements closer than ${num(r.widest_waves, 3)} λ keep it away.`, true) : Math.max(r.dx, r.dy) > r.widest * 1.0001 && note(`Steered to ${r.scan}° a second beam appears: that needs ${num(r.widest * 1e3, 2)} mm between elements or less, here ${num(Math.max(r.dx, r.dy) * 1e3, 2)} mm.`, true)];
      m.e.classList.add('rfa-map');
      out.append(h('div', { class: 'rfa-two' }, m.e, h('div', {}, a.f.e, b.f.e)), ...warn.filter(Boolean), cards(
        card('Beam', rows([['Wide across', deg(r.cuts.az.width)], ['High', deg(r.cuts.el.width)], ['Points to', `${num(r.cuts.az.at, 2)}° / ${num(r.cuts.el.at, 2)}°`], ['Highest side lobe', `${num(r.cuts.az.sidelobe, 1)} dB across, ${num(r.cuts.el.sidelobe, 1)} dB up`], ...r.nulls.map((q) => [`Towards ${q.az}°/${q.el}°`, `${num(q.db, 1)} dB`]), v.f2 && [`At ${v.f2}Hz`, `points to ${num(r.cuts.az.moved, 2)}° / ${num(r.cuts.el.moved, 2)}°`]])),
        card('Radio', rows([['Directivity', `${num(r.directivity)} dBi`], ['Gain', `${num(r.gain)} dBi`], ['Of the taper', `${num(100 * r.taper_efficiency, 1)} %`], ['Sent in all', `${num(r.power, 1)} dBm`], ['EIRP', `${num(r.eirp, 1)} dBm`], ['G/T', `${num(r.g_over_t, 1)} dB/K`]])),
        card('Panel', rows([['Elements', `${r.working} of ${r.elements} work`], ['Spacing', `${num(r.dx * 1e3, 2)} × ${num(r.dy * 1e3, 2)} mm`], ['Size', `${num(r.size[0] * 1e3, 0)} × ${num(r.size[1] * 1e3, 0)} mm`], ['Wavelength', `${num(r.wavelength * 1e3, 2)} mm`]]), h('div', { class: 'rfa-go' }, r.part ? placer('The array', 'phased_array', r.part) : note('The part of the schematic is a grid.')))),
      h('details', { class: 'ct-card' }, h('summary', {}, `Settings of the ${r.elements} elements`), h('div', { class: 'rfa-go' }, h('button', { onclick: () => csv('array_elements.csv', r.table) }, 'Save as CSV')), table(['column', 'row', 'x mm', 'y mm', 'level dB', 'phase °', v.bits !== '0' && 'code', 'delay ps'].filter(Boolean), r.table.slice(0, 256).map((q) => [q.column, q.row, num(q.x * 1e3, 1), num(q.y * 1e3, 1), q.db === null ? 'dead' : num(q.db, 1), num(q.phase, 1), v.bits !== '0' && (q.code ?? '–'), num(q.delay, 2)].filter((c) => c !== false))), r.table.length > 256 && note('The first 256; the file has all.')));
      for (const { f, c } of [a, b]) plot(f.canvas, { xunit: '°', xname: 'degrees', ylabel: 'dB', ylo: -60, series: [{ x: c.angle, y: c.ideal, color: COLORS[1], name: 'ideal' }, c.other && { x: c.angle, y: c.other, color: COLORS[2], name: `at ${v.f2}Hz` }, { x: c.angle, y: c.db, color: COLORS[0], name: 'as built' }].filter(Boolean) });
      paintMap(m.canvas, r.map, [{ az: r.az, el: r.el, color: '#fff' }, ...r.nulls.map((q) => ({ ...q, color: '#7fd6ff', cross: true }))], (az, el) => { v.az = num(az, 1); v.el = num(el, 1); page(); });
    } },
    directions: { title: 'Finding directions', text: 'Each element has a receiver of its own; from their signals the array tells where waves come from.', fields: [F('sources', 'Waves from', '-10; -3; 30', '°'), F('snr', 'Each, per element', '10', 'dB'), F('snapshots', 'Samples', '200'), F('nx', 'Elements', '10'), F('dx', 'Spacing', '0.5', 'λ'), F('f', 'Frequency', '9.4G', 'Hz'), F('seed', 'Noise, number', '1')], show: (r, out) => {
      const names = { sum: 'sum of all', capon: 'Capon', music: 'MUSIC' }, f = figure('Where the waves come from', ...Object.keys(names).map((k, i) => h('span', {}, key(COLORS[i]), ` ${names[k]}`)));
      out.append(f.e, cards(card('Found', table(['method', 'directions', 'worst error'], Object.entries(r.methods).map(([k, m]) => [names[k], m.found.map((q) => deg(q, 1)).join(', ') || 'none', m.error === null ? 'not all found' : deg(m.error, 2)])), note(`Really from ${r.sources.map((q) => `${q}°`).join(', ')}. The beam of all elements is ${num(r.width, 1)}° wide: what is closer together only Capon and MUSIC can tell apart.`))));
      plot(f.canvas, { xunit: '°', xname: 'degrees', ylabel: 'dB', ylo: -50, series: Object.keys(names).map((k, i) => ({ x: r.az, y: r.methods[k].db, color: COLORS[i], name: names[k] })) });
    } },
    dish: { title: 'Dish antenna', text: 'A reflector and its feed: gain, beam, and what wind does to it.', fields: [F('f', 'Frequency', '9.4G', 'Hz'), F('diameter', 'Wide', '1.2', 'm'), F('tall', 'High', '0.3', 'm', { hint: 'round' }), F('focus', 'Focus / width', '0.4'), F('edge', 'Edge, lit less by', '11', 'dB'), F('blockage', 'Feed in the way', '0.06', '', { text: 'Its width as a part of the dish' }), F('roughness', 'Surface, rms', '0.3m', 'm'), F('loss', 'Losses', '0.3', 'dB'), F('nf', 'Noise figure', '1', 'dB'), F('sky', 'Sky noise', '50', 'K'), F('wind', 'Wind', '25', 'm/s')], show: (r, out) => {
      const f = figure('Across, through the beam'), names = { spillover: 'passes the edge', taper: 'edge lit less', blockage: 'feed in the way', surface: 'rough surface', loss: 'losses' };
      out.append(f.e, cards(card('Beam', rows([['Gain', `${num(r.gain)} dBi`], ['Wide', deg(r.width)], ['High', deg(r.height)], ['Highest side lobe', `${num(r.sidelobe, 1)} dB`], ['Efficiency', `${num(100 * r.efficiency, 1)} %`], ['G/T', `${num(r.g_over_t, 1)} dB/K`], ['Far field from', km(r.far)]])),
        card('Where the rest goes', table(['', 'left'], Object.entries(r.parts).map(([k, q]) => [names[k] || k, `${num(100 * q, 1)} %`]))),
        card('Building it', rows([['Focus', `${num(r.feed.focus * 1e3, 0)} mm`], ['Deep', `${num(r.feed.depth * 1e3, 0)} mm`], ['Feed must light', deg(r.feed.angle, 0)], ['Surface better than', `${num(r.rough * 1e3, 2)} mm (λ/16)`], ['Aim, for 0.5 dB', `±${num(r.pointing, 2)}°`], ['Wind pushes', `${num(r.force, 0)} N`], ['and turns with', `${num(r.torque, 1)} N·m`]]), note('Wind: estimated with a drag of 1.4 and a moment of 0.12.'), h('div', { class: 'rfa-go' }, placer('The dish', 'radar_dish', r.part)))));
      plot(f.canvas, { xunit: '°', xname: 'degrees', ylabel: 'dB', ylo: -60, series: [{ x: r.angle, y: r.db, color: COLORS[0], name: 'level' }] });
    } },
    locator: { title: 'Rotating radar', text: 'A radar whose antenna turns: how far it sees what, and how well it tells things apart.', fields: [{ head: 'Antenna' }, F('diameter', 'Dish wide', '1.2', 'm', { hint: 'or gain, beam' }), F('tall', 'Dish high', '0.3', 'm', { hint: 'round', when: (v) => v.diameter }), F('gain', 'Gain', '38', 'dBi', { when: (v) => !v.diameter }), F('beam', 'Beam', '2', '°', { when: (v) => !v.diameter }), F('rpm', 'Turns', '24', '1/min'), F('mast', 'Stands at', '15', 'm'),
      { head: 'Radar' }, F('f', 'Frequency', '9.4G', 'Hz'), F('power', 'Power', '10k', 'W'), F('pulse', 'Pulse', '0.5u', 's'), F('prf', 'Pulses', '1500', '1/s'), F('nf', 'Noise figure', '4', 'dB'), F('losses', 'Losses', '4', 'dB'),
      { head: 'Target' }, F('rcs', 'Echo area', '2', 'm²'), F('height', 'Height', '600', 'm'), F('speed', 'Speed', '200', 'm/s'), F('steady', 'Echo is steady', false, '', { check: true }), F('chance', 'Seen with a chance of', '0.8'), F('false_alarm', 'False alarms', '1e-6')], show: (r, out, v) => {
      const f = figure('Chance to see it in one turn'), g = figure('Echo of one pulse over the noise');
      out.append(h('div', { class: 'rfd-pair' }, f.e, g.e), cards(card('Reach', rows([['Sees it to', km(r.range)], ['Limited by', { signal: 'the echo', horizon: 'the horizon', 'pulse rate': 'the pulse rate' }[r.limited_by]], ['Echo', km(r.limits.signal)], ['Horizon', km(r.limits.horizon)], ['Before the next pulse', km(r.limits['pulse rate'])], ['Needs for each pulse', `${num(r.need, 1)} dB`]])),
        card('Turning', rows([['One turn', `${num(r.turn, 2)} s`], ['Pulses at a target', num(r.pulses, 1)], ['It moves in a turn', km(r.moves)], ['Beam', `${num(r.beam, 2)}°, ${num(r.gain, 1)} dBi`], ['Mean power', `${eng(r.mean_power, 'W', 3)}`]])),
        card('Telling apart', rows([['In distance', `${num(r.resolution, 0)} m`], ['Across, at the reach', km(r.across)], ['Blind closer than', `${num(r.blind, 0)} m`], ['Doppler', eng(r.doppler, 'Hz', 4)], ['Blind speeds', `each ${num(r.blind_speed, 1)} m/s`]]), h('div', { class: 'rfa-go' }, placer('The radar', 'radar', r.part), r.dish && placer('The dish', 'radar_dish', r.dish))),
        card('Sees', table(['what', 'echo', 'to'], r.table.map((q) => [q.what, `${q.rcs} m²`, km(q.range)])))));
      const x = r.x.map((q) => q / 1000); plot(f.canvas, { xunit: 'km', ylabel: '%', series: [{ x, y: r.chance, color: COLORS[0], name: 'chance' }], marker: r.range / 1000 }); plot(g.canvas, { xunit: 'km', ylabel: 'dB', series: [{ x, y: r.snr, color: COLORS[1], name: 'echo' }], limits: [{ from: 0, to: x.at(-1), value: r.need, op: '' }] });
    } },
  };
};

/** The antenna designer: what is drawn here stays in this browser until it is made a part. */
let drawing = null;
async function designer(host, pick) {
  const { h } = kit, side = h('div', { class: 'rfd-form an-form pf' }), out = h('div', { class: 'rfd-out' }, h('p', { class: 'empty-state' }, 'Reading the shapes…'));
  host.replaceChildren(h('div', { class: 'rfd-split' }, h('div', {}, h('div', { class: 'rfd-form', style: 'margin-bottom:8px' }, h('label', { class: 'rfd-row' }, h('span', {}, 'Tool'), pick)), side), out));
  try {
    const info = await shapes();
    if (!drawing) { let doc = null; try { doc = JSON.parse(store('embeddynAntenna')); } catch { /* damaged: a new one */ } drawing = new Designer(info.shapes.some((s) => s.id === doc?.shape) ? doc : await startOf('yagi', 433), info, { change: () => store('embeddynAntenna', JSON.stringify(drawing.doc)) }); }
    if (!side.isConnected) return;
    const fill = () => side.replaceChildren(h('div', { class: 'be-side' }, h('label', { class: 'be-field' }, h('span', {}, 'Shape'), h('select', { onchange: async (e) => {
      const shape = e.target.value, f = Number(drawing.doc.frequency) || 433;
      try { const doc = shape === 'free' ? (await kit.tool('antenna_wires', { doc: ['free', 'crossed'].includes(drawing.doc.shape) || !drawing.doc.sizes || ['patch', 'horn'].includes(drawing.doc.shape) ? await startOf('moxon', f) : drawing.doc })) : await startOf(shape, f); for (const k of Object.keys(drawing.doc)) delete drawing.doc[k]; Object.assign(drawing.doc, doc); drawing.before = null; drawing.bar(); fill(); drawing.changed(true); } catch (error) { toast(error.message.replace(/^\w+Error: /, ''), true); fill(); }
    } }, ...info.shapes.map((s) => h('option', { value: s.id, selected: s.id === drawing.doc.shape }, s.name)))), ...drawing.form().flat(Infinity).filter(Boolean),
      h('h3', {}, 'Use it'), h('div', { class: 'be-row' }, h('button', { title: 'Opens it in Add component, where it gets a name and goes to the library and the schematic', onclick: async () => { const { EDITORS } = await import('./partforms.js'), { showWorkspace } = await import('./studio.js'), s = info.shapes.find((q) => q.id === drawing.doc.shape); showWorkspace('design'); EDITORS.antenna.open('', { doc: { name: drawing.doc.shape === 'free' ? 'My antenna' : `${s.name} ${Number(drawing.doc.frequency)} MHz`, antenna: structuredClone(drawing.doc) } }); } }, 'Make it a part…'))));
    drawing.on.rebuild = fill; fill(); out.replaceChildren(drawing.box); drawing.solve();
  } catch (error) { out.replaceChildren(h('p', { class: 'rfd-note bad' }, error.message)); }
}

/** The chosen tool: its form at the left; the result follows what is typed. */
export function page() {
  const { h, form, tool } = kit, list = PAGES(); now = list[now] ? now : list[store('embeddynRfArray')] ? store('embeddynRfArray') : 'beams';
  const t = list[now], out = h('div', { class: 'rfd-out' }), name = now, host = $('rfa'), top = host.querySelector('.rfd-form.values')?.scrollTop || 0; let values = null;
  const pick = h('select', { 'aria-label': 'Tool', onchange: (e) => { now = e.target.value; store('embeddynRfArray', now); page(); } }, ...Object.entries(list).map(([k, q]) => h('option', { value: k, selected: k === now }, q.title)));
  if (t.custom) { turn++; t.custom(host, pick); return; }
  const show = (r) => { outs[name] = r; if (!out.isConnected) return; const at = host.scrollTop; out.replaceChildren(); t.show(r, out, values); host.scrollTop = at; };
  const work = async () => { const mine = ++turn; try { const r = await tool(name, values); if (mine === turn) show(r); } catch (error) { if (mine === turn && out.isConnected) out.replaceChildren(h('p', { class: 'rfd-note bad' }, error.message)); } };
  const built = form(`arrays:${name}`, t.fields, [['Calculate', async (v) => { values = v; await work(); }, true]]); values = kit.values(`arrays:${name}`);
  built.classList.add('values'); built.addEventListener('input', () => { clearTimeout(wait); wait = setTimeout(work, 300); }); built.addEventListener('change', () => { clearTimeout(wait); wait = setTimeout(work, 60); });
  host.replaceChildren(h('div', { class: 'rfd-split' }, h('div', {}, h('div', { class: 'rfd-form', style: 'margin-bottom:8px' }, h('label', { class: 'rfd-row' }, h('span', {}, 'Tool'), pick), h('p', { class: 'rfd-note' }, t.text)), built), out)); built.scrollTop = top;
  if (outs[name]) requestAnimationFrame(() => show(outs[name])); else out.append(h('p', { class: 'empty-state' }, 'Calculating…'));
  work();
}
export function openArrays(k) {
  const first = !kit; kit = k; page();
  if (first) { let last = 0, timer = 0; new ResizeObserver(([e]) => { const w = Math.round(e.contentRect.width); if (w && last && w !== last && now !== 'antenna') { clearTimeout(timer); timer = setTimeout(page, 150); } last = w; }).observe($('rfa'));
    let theme = document.documentElement.dataset.theme;                                       // the Lab sends a resize when its theme changes
    window.addEventListener('resize', () => { const t = document.documentElement.dataset.theme; if (t === theme) return; theme = t; if (now === 'antenna') drawing?.show(); else page(); }); }
}
