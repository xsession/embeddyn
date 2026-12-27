// "Optimize the job": the program of a milling machine is fitted to the material (gcodeopt.py), and both are tried with heat, coolant and chips.
import { refreshPorts } from './ops.js';
import { api, emit, markDirty, state, toast } from './store.js';

function h(tag, attrs = {}, ...children) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) if (v === null || v === undefined || v === false) continue; else if (k.startsWith('on')) e.addEventListener(k.slice(2), v); else if (k === 'class') e.className = v; else if (k in e) e[k] = v; else e.setAttribute(k, v);
  e.append(...children.flat(Infinity).filter((c) => c !== null && c !== undefined && c !== false));
  return e;
}
const field = (label, input, hint) => h('label', { class: 'be-field', title: hint || null }, h('span', {}, label), input);
const LIMITS = [['rough', 'Tool may bend, rough (mm)'], ['finish', 'Tool may bend, finish (mm)'], ['power', 'Share of the spindle'], ['edge', 'Edge: share of the melting point'], ['flute', 'Share of the flutes with chips'], ['thin', 'Thinnest chip: share of the advised one']];
const WHY = { chip: 'thickest chip', tooth: 'feed of a tooth', power: 'power of the spindle', bend: 'bending of the tool', edge: 'heat at the edge', flute: 'chips in the flutes', machine: 'speed of the machine' };
const COOLANTS = { none: 'none', air: 'air jet', mist: 'oil mist', suction: 'suction hose', emulsion: 'emulsion', oil: 'cutting oil' };
const time = (s) => (s >= 90 ? `${Math.floor(s / 60)} min ${Math.round(s % 60)} s` : `${s.toFixed(1)} s`);
const UNIT = { chip: 'mm', tooth: 'mm', power: 'W', bend: 'mm', edge: '°C' }, neat = (text) => text.replaceAll('degC', '°C').replace(/(m)3\b/g, '$1³');
const n = (v, d = 0) => Number(v).toFixed(d);

/** Is this a machine with a block that is milled from all sides? Its pins say so. */
export const mills = (node) => node.kind === 'instance' && node.ports.some((p) => p.name.endsWith('_gouge') && node.ports.some((q) => q.name === p.name.replace(/_gouge$/, '_tool')));
export const jobButton = (node) => (mills(node) ? h('button', { title: 'Fit the feeds and speeds of its program to the material, and try both with heat, coolant and chips', onclick: () => open(node) }, 'Optimize the job…') : '');

async function open(node) {
  document.getElementById('gcode-window')?.remove();
  const controllers = state.graph.nodes.filter((q) => q.spec?.options?.backend === 'renode'), wired = state.graph.nodes.flatMap((q) => q.ports.filter((p) => p.direction === 'in' && p.signal && q === node && /_(tool|clamping)$/.test(p.name)).map((p) => p.signal.split('.')[0]));
  let controller = controllers.find((q) => wired.includes(q.id)) || controllers[0], id = '', seen = null, closed = false;
  const box = h('div', { class: 'gc-body' }), dialog = h('dialog', { id: 'gcode-window', class: 'gc-window', 'aria-label': 'Optimize the job' }, h('div', { class: 'modal-head' }, h('b', {}, `Optimize the job of ${node.label || node.id}`), h('button', { title: 'Close', onclick: () => dialog.close() }, '✕')), box);
  dialog.addEventListener('close', () => { closed = true; if (id) api('milling', { do: 'stop', id }).catch(() => undefined); dialog.remove(); });
  document.body.append(dialog); dialog.showModal();
  const ask = (what, more = {}) => api('milling', { do: what, root: state.graph.root, machine: { model: node.spec.model, options: node.spec.options }, controller: controller ? { options: controller.spec.options } : null, ...more });
  const own = {};                                                   // what the person chose
  async function begin() {
    try { seen = await ask('look'); } catch (error) { box.replaceChildren(h('p', { class: 'note' }, error.message)); return; }
    const now = { material: seen.material || 'pom', coolant: seen.coolant || 'none', power: seen.power || 500, job: seen.job, limits: {}, ...own };
    const form = h('div', { class: 'gc-form' },
      controllers.length > 1 ? field('Controller', h('select', { onchange: (e) => { controller = controllers.find((q) => q.id === e.target.value); delete own.job; begin(); } }, controllers.map((q) => h('option', { value: q.id, selected: q === controller }, q.label || q.id)))) : null,
      field('Program', h('input', { value: now.job, placeholder: 'path of a .gcode file', 'data-browse': 'file', 'data-base': 'project', 'data-ext': '.gcode,.nc,.ngc,.tap,.cnc', onchange: (e) => { own.job = now.job = e.target.value.trim(); } })),
      field('Material', h('select', { 'data-of': 'material', onchange: (e) => { own.material = now.material = e.target.value; } }, seen.materials.map((m) => h('option', { value: m.name, selected: m.name === now.material }, m.title)))),
      field('Coolant', h('select', { 'data-of': 'coolant', onchange: (e) => { own.coolant = now.coolant = e.target.value; } }, seen.coolants.map((c) => h('option', { value: c, selected: c === now.coolant }, COOLANTS[c] || c)))),
      field('Spindle (W)', h('input', { type: 'number', min: 1, value: now.power, onchange: (e) => { own.power = now.power = Number(e.target.value); } })),
      h('details', {}, h('summary', {}, 'Limits'), LIMITS.map(([k, label]) => field(label, h('input', { type: 'number', step: 0.01, min: 0.001, value: now.limits[k] ?? seen.limits[k], onchange: (e) => { now.limits[k] = Number(e.target.value); own.limits = now.limits; } })))),
      h('p', { class: 'note' }, 'The way of the tool stays as it is; only feed, speed and coolant change. Then both programs are cut out with the ramps of the machine, heat, coolant and chips, which takes some minutes.'),
      h('div', { class: 'btn-row' }, h('button', { class: 'primary', onclick: () => run(now) }, 'Optimize')));
    box.replaceChildren(form);
  }
  async function run(now) {
    const says = h('span', {}, 'reading the program'), bar = h('progress', { max: 1, value: 0 }), stop = h('button', { onclick: () => api('milling', { do: 'stop', id }) }, 'Stop');
    try { ({ id } = await ask('start', now)); } catch (error) { toast(error.message, true); return; }
    box.replaceChildren(h('div', { class: 'gc-form' }, h('p', {}, 'Trying: ', says), bar, h('div', { class: 'btn-row' }, stop)));
    while (!closed) {
      await new Promise((r) => setTimeout(r, 700));
      let job;
      try { job = await api('milling', { do: 'status', id }); } catch (error) { toast(error.message, true); id = ''; begin(); return; }
      if (closed) return;
      says.textContent = job.what; bar.value = job.share;
      if (job.state === 'working') continue;
      if (job.state === 'done') show(job, now); else { if (job.error) toast(job.error, true); id = ''; begin(); }
      return;
    }
  }
  function show(job, now) {
    const { before, after, wrong, spin, tools, reasons, lines } = job.result, m = [before.most, after.most];
    const row = (name, a, b, better) => h('tr', { class: better === undefined || a === b ? '' : (b < a) === better ? 'good' : 'bad' }, h('th', {}, name), h('td', {}, a), h('td', {}, b));
    const both = (name, key, unit, digits = 0) => h('tr', {}, h('th', {}, name), ...m.map((q) => h('td', {}, `${n(q[key], digits)} ${unit}`)));
    const clog = (list) => (list.length ? h('ul', { class: 'gc-clogs' }, list.map((c) => h('li', { class: c.risk >= 1 ? 'bad' : c.risk >= 0.6 ? 'near' : '' }, h('b', {}, `${c.where}: `), `${neat(c.says)}. `, h('i', {}, c.do)))) : h('p', { class: 'note' }, 'Nothing'));
    const table = h('table', { class: 'gc-table' }, h('thead', {}, h('tr', {}, h('th', {}), h('th', {}, 'As it was'), h('th', {}, 'New'))), h('tbody', {},
      row('Time', time(before.seconds), time(after.seconds)), both('Most power', 'load', 'W'), both('Most force', 'force', 'N'), both('Tool bends', 'bend', 'mm', 3), both('Hottest edge', 'edge', '°C'), both('Hottest place of the part', 'hottest', '°C'), both('Part on average', 'warm', '°C', 1),
      both('Part grows', 'grown', 'µm', 1), both('Wear of a tool', 'wear', '%', 1), both('Flutes full of chips', 'flute', '%'), both('Loose chips on the part', 'piled', 'mm³'), both('Chips cut twice', 'recut', 'mm³'),
      row('Too much left', `${n(before.left, 1)} mm³`, `${n(after.left, 1)} mm³`), row('Cut away wrongly', `${n(before.gouge, 1)} mm³`, `${n(after.gouge, 1)} mm³`)));
    const keep = async (use) => {
      try {
        const { path } = await api('milling', { do: 'keep', id: job.id, project: state.graph.path || '' });
        if (use) {
          controller.spec.options.variables = { ...controller.spec.options.variables, job: path };
          const number = seen.materials.find((q) => q.name === job.result.material)?.number;
          if (seen.material && 'material' in (node.spec.options.parameters || {})) node.spec.options.parameters.material = number;
          await refreshPorts(node); markDirty(); emit('selection');
        }
        toast(use ? `${controller.label || controller.id} sends ${path.split('/').pop()} in the next run` : `Saved: ${path}`);
        if (use) dialog.close();
      } catch (error) { toast(error.message, true); }
    };
    id = '';
    box.replaceChildren(h('div', { class: 'gc-result' }, table,
      h('p', {}, `Spindle: ${tools.map((t, k) => `${t} ${n(spin[k])} rpm`).join(', ')}. ${lines[1]} lines instead of ${lines[0]}. The feed is held by ${Object.entries(reasons).filter(([, s]) => s > 1).slice(0, 3).map(([k, s]) => `${WHY[k] || k} (${time(s)})`).join(', ')}.`),
      wrong.length ? h('div', {}, h('h4', {}, 'Too much even with the thinnest chip'), h('ul', { class: 'gc-clogs' }, wrong.slice(0, 8).map((w) => h('li', { class: 'bad' }, h('b', {}, `${w.name || 'line'} (line ${w.line}): `), `${WHY[w.what] || w.what} ${n(w.value, w.value < 10 ? 3 : 0)} instead of ${n(w.limit, w.limit < 10 ? 3 : 0)} ${UNIT[w.what] || ''}. `, h('i', {}, w.what === 'power' ? 'Cut it in thinner layers, or take a stronger spindle.' : 'Cut it in thinner layers, or with a thicker or shorter tool.'))))) : null,
      h('h4', {}, 'What can clog, with the new program'), clog(after.clogs), h('details', {}, h('summary', {}, 'and as it was'), clog(before.clogs)),
      h('div', { class: 'btn-row' }, controller ? h('button', { class: 'primary', title: 'Save it and let the controller send it', onclick: () => keep(true) }, 'Use the new program') : null, h('button', { onclick: () => keep(false) }, 'Only save it'), h('button', { onclick: begin }, 'Try again'))));
    void now;
  }
  begin();
}
