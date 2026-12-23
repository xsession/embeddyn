// embeddyn Lab: the Mechanical workspace. SolidCraft (externals/solidcraft: parametric 3-D CAD with a Multiphysics
// workspace) is a native program with its own window; the Lab (gui/mechanical.py) keeps the designs, opens one in
// that window, reads bodies, mass and studies through the headless CLI and exports for the other engines.
import { api, toast } from './store.js';
import { askSure, askText, pickPath } from './browse.js';

const $ = (id) => document.getElementById(id);
const esc = (v) => String(v ?? '').replace(/[&<>'"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', "'": '&#39;', '"': '&quot;' })[c]);
const EXPORTS = [
  ['step', 'STEP', 'Exact geometry for other CAD and for meshing'],
  ['glb', 'GLB', 'A mesh with colours for 3-D views'],
  ['stl', 'STL', 'A mesh for printing and simple solvers'],
  ['urdf', 'URDF', 'Links and joints for robot simulators (Webots, ROS)'],
  ['mjcf', 'MJCF', 'Bodies and joints for MuJoCo: a plant of the Lab'],
  ['sdf', 'SDF', 'Links and joints for Gazebo'],
  ['snapshot', 'Analysis snapshot', 'A welded mesh per body with named faces, materials and parameters: what an FEM, EM or RF solver meshes from'],
];
let status = null;
let selected = localStorage.getItem('embeddynLabMechDesign') || '';
let detail = null;          // the inspected design
let busy = false;

const number = (v, digits = 1) => (Number.isFinite(v) ? (Number(v) + 0).toLocaleString('en-GB', { maximumFractionDigits: digits }) : '—');   // + 0: no "-0"
const size = (bytes) => (bytes > 1048576 ? `${(bytes / 1048576).toFixed(1)} MB` : `${Math.max(1, Math.round(bytes / 1024))} kB`);

function render() {
  const s = status;
  if (!s) return;
  const usable = s.available && !s.missing.includes('cli');
  const pill = $('mech-state');
  pill.textContent = s.setup ? (s.setup.waiting ? 'waiting for another set-up…' : `setting up: ${s.setup.step}…`) : !s.available ? 'not found' : s.missing.length ? 'not built yet' : s.running ? 'window open' : 'ready';
  pill.className = `pill ${s.running ? 'ok' : !usable ? 'err' : ''}`;
  $('mech-version').textContent = s.version ? `v${s.version}` : '';
  $('mech-window').textContent = s.running ? `· ${s.design || 'empty design'}` : '';
  $('mech-new').disabled = busy || !usable;
  $('mech-add').disabled = busy || !usable;
  // without the program the button builds it first (the Lab does that itself), unless that is switched off or there is no source
  $('mech-open').disabled = busy || s.running || !s.display || Boolean(s.setup) || (!s.app && (s.auto_setup === false || !s.path));
  $('mech-open').title = !s.display ? 'This computer shows no desktop to the Lab, so the SolidCraft window cannot open here'
    : 'Open the selected design in the SolidCraft window: model there, and run flow and heat studies in its Multiphysics workspace';
  $('mech-close').disabled = busy || !s.running;
  $('mech-list').innerHTML = s.designs.length
    ? s.designs.map((d) => `<button data-name="${esc(d.name)}" class="${d.name === selected ? 'active' : ''}">${esc(d.name)}<span class="small">${size(d.bytes)}</span></button>`).join('')
    : '<p class="note" style="padding:0 8px">No designs yet. Make one, or add a .sc or STEP file.</p>';
  $('mech-setup').innerHTML = `
    <table class="kv">
      <tr><td>Source</td><td><code>${esc(s.path || 'not found')}</code></td></tr>
      <tr><td>Window</td><td>${s.app ? 'built' : '<span class="danger-text">not built</span>'}</td></tr>
      <tr><td>CLI</td><td>${s.cli ? 'built' : '<span class="danger-text">not built</span>'}</td></tr>
      <tr><td>Flow solver</td><td>${s.solver ? 'built' : '<span class="danger-text">not built</span>'}</td></tr>
      <tr><td>Designs</td><td><code>${esc(s.data)}</code></td></tr>
      ${s.running ? `<tr><td>Control port</td><td><code>${esc(s.port)}</code></td></tr>` : ''}
    </table>
    ${s.setup ? `<p class="note">The Lab is building it: <b>${esc(s.setup.step)}</b>. Its output is under <b>Process output</b>; a first build takes several minutes.</p>`
      : !s.available || s.missing.length ? (s.auto_setup === false
        ? `<p class="note">Setting up by itself is switched off (Settings › Running). By hand, in its folder: <code>${esc(s.build)}</code>, then <b>Check again</b>.</p>`
        : `<p class="note">Not built yet. The Lab fetches and builds it by itself when it starts, and again when you press <b>Open in SolidCraft</b>; it needs Rust (<code>cargo</code>) on this computer.</p>`) : ''}
    ${s.available && !s.solver ? `<p class="note">Multiphysics studies need the companion solver:
      <code>${esc(s.build_solver)}</code>.</p>` : ''}`;
  $('mech-log').textContent = (s.log || []).join('\n');
  const shown = detail && detail.name === selected;
  $('mech-empty').classList.toggle('hidden', Boolean(selected && s.designs.some((d) => d.name === selected)));
  $('mech-detail').classList.toggle('hidden', !shown);
  if (shown) renderDetail();
}

function renderDetail() {
  const d = detail;
  $('mech-name').textContent = d.name;
  const total = d.total || {};
  $('mech-measures').innerHTML = `
    <table class="kv">
      <tr><td>Bodies</td><td>${d.bodies.length}</td></tr>
      <tr><td>Features</td><td>${d.features}</td></tr>
      <tr><td>Volume</td><td>${number(total.volume_mm3 / 1000, 2)} cm³</td></tr>
      <tr><td>Surface</td><td>${number(total.area_mm2 / 100, 1)} cm²</td></tr>
      <tr><td>Mass</td><td>${number(total.mass_g, 1)} g</td></tr>
      <tr><td>Parameters</td><td>${d.parameters.length}</td></tr>
    </table>
    ${d.bodies.length ? `<table class="kv">${d.bodies.slice(0, 12).map((b) => `<tr><td>${esc(b.name)}</td>
      <td>${number(b.mass_g, 1)} g · ${esc(b.material || '')}</td></tr>`).join('')}
      ${d.bodies.length > 12 ? `<tr><td colspan="2" class="small">and ${d.bodies.length - 12} more</td></tr>` : ''}</table>` : ''}`;
  $('mech-studies').innerHTML = d.studies.length
    ? `<table class="kv">${d.studies.map((study) => {
      const runs = study.runs || [];
      const done = runs.filter((r) => r.completed).length;
      const stale = runs.some((r) => r.stale);
      return `<tr><td>${esc(study.name)}</td><td>${esc(study.solver || study.profile || '')} · ${runs.length
        ? `${done} of ${runs.length} run${runs.length > 1 ? 's' : ''} complete${stale ? ', results out of date' : ''}` : 'not run yet'}</td></tr>`;
    }).join('')}</table>`
    : '<p class="note">None saved in this design. Open it in SolidCraft and use its <b>Multiphysics</b> workspace: the wizard sets up a flow and heat study, Run solves it, and the results are kept in the design. Antenna and emission studies are also made and run from <b>RF / EMC, 3-D field</b>.</p>';
  $('mech-exports').innerHTML = EXPORTS.filter(([id]) => status.formats.includes(id))
    .map(([id, label, title]) => `<button data-format="${id}" title="${esc(title)}" ${busy || !d.bodies.length ? 'disabled' : ''}>${label}</button>`).join('');
}

async function refresh() {
  try {
    status = await api('mechanical');
  } catch (error) {
    toast(`Mechanical: ${error.message}`, true);
    return;
  }
  if (selected && !status.designs.some((d) => d.name === selected)) selected = '';
  render();
  if (selected && (!detail || detail.name !== selected)) await select(selected);
}

async function select(name) {
  selected = name;
  detail = null;
  localStorage.setItem('embeddynLabMechDesign', name);
  $('mech-exported').textContent = '';
  render();
  $('mech-picture').src = `/api/mechanical/preview?name=${encodeURIComponent(name)}&t=${Date.now()}`;
  try {
    const result = await api('mechanical/inspect', { name });
    if (selected === name) detail = result;
  } catch (error) {
    toast(error.message, true);
  }
  render();
}

async function act(path, body, done) {
  busy = true;
  render();
  try {
    const result = await api(`mechanical/${path}`, body);
    if (result.designs) status = result;
    if (done) done(result);
  } catch (error) {
    toast(error.message, true);
  }
  busy = false;
  render();
}

function init() {
  $('mech-check').onclick = () => { detail = null; refresh(); };
  $('mech-list').onclick = (event) => {
    const button = event.target.closest('button[data-name]');
    if (button) select(button.dataset.name);
  };
  $('mech-new').onclick = async () => {
    const name = await askText({ title: 'New design', label: 'Name of the new design', ok: 'Create' });
    if (name) act('new', { name: name.trim() }, (r) => { toast(`${r.created} created`); select(r.created); });
  };
  $('mech-add').onclick = async () => {
    const path = await pickPath({ mode: 'file', ext: '.sc,.step,.stp', title: 'A design (.sc) or STEP file' });
    if (path) act('add', { path: path.trim() }, (r) => { toast(`${r.created} added`); select(r.created); });
  };
  $('mech-open').onclick = () => act('open', { name: selected || null }, (r) => toast(r.running ? 'SolidCraft is open in its own window' : 'The SolidCraft window was closed'));
  $('mech-close').onclick = async () => {
    if (await askSure('Close the SolidCraft window? Changes not saved there are lost.')) act('close', {}, () => { detail = null; refresh(); });
  };
  $('mech-exports').onclick = (event) => {
    const button = event.target.closest('button[data-format]');
    if (!button || !selected) return;
    $('mech-exported').textContent = 'Exporting…';
    act('export', { name: selected, format: button.dataset.format }, (r) => {
      $('mech-exported').innerHTML = `Written: <code>${esc(r.file)}</code> (${size(r.bytes)})`
        + (r.warnings.length ? `<br>${r.warnings.length} warning${r.warnings.length > 1 ? 's' : ''}: ${esc(r.warnings[0])}` : '');
    });
  };
  document.addEventListener('workspace', (e) => { if (e.detail === 'mechanical') { const asked = localStorage.getItem('embeddynLabMechDesign'); if (asked && asked !== selected) { selected = asked; detail = null; } refresh(); } });
  if ($('ws-mechanical').classList.contains('active')) refresh();
  // while the Lab builds SolidCraft, the step and the output are shown as they go
  setInterval(() => { if ($('ws-mechanical').classList.contains('active') && status?.setup && !busy && !document.hidden) refresh(); }, 2000);
}

init();
