// embeddyn Lab: the Mechanical workspace. SolidCraft (externals/solidcraft: parametric 3-D CAD with a Multiphysics
// workspace) runs whole in this tab, compiled for the browser (gui/solidcraft_web.py); its Open and Save work on the
// Lab's designs folder (gui/mechanical.py), through window.solidcraftHost below. The side panel reads bodies, mass and
// studies through the headless CLI, runs studies with the native solver and exports for the other engines. The
// program's own window is there too.
import { api, toast } from './store.js';
import { asModule } from './setup.js';
import { askFields, askSure, askText, pickPath } from './browse.js';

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
let wide = localStorage.getItem('embeddynLabMechWide') === '1';
let shownIn = { name: '', unsaved: false, anyUnsaved: false };   // what SolidCraft shows in the tab
let loading = false;        // its program is being fetched and started
let failed = '';            // why it did not start
let draws = null;           // whether this browser can draw 3-D at all (null: not looked yet)
const versions = new Map();  // design -> the version of its file that the tab knows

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
    : "Open the selected design in SolidCraft's own window";
  document.querySelector('.mech-body').classList.toggle('wide', wide);
  $('mech-side').classList.toggle('active', !wide);
  $('mech-close').disabled = busy || !s.running;
  $('mech-list').innerHTML = s.designs.length
    ? s.designs.map((d) => `<button data-name="${esc(d.name)}" class="${d.name === selected ? 'active' : ''}">${esc(d.name)}${shownIn.unsaved && shownIn.name === d.name ? ' <b title="Changes not saved yet: press Ctrl+S in SolidCraft">●</b>' : ''}<span class="small">${size(d.bytes)}</span></button>`).join('')
    : '<p class="note" style="padding:0 8px">No designs yet. Make one, or add a .sc or STEP file.</p>';
  $('mech-setup').innerHTML = `
    <table class="kv">
      <tr><td>Source</td><td><code>${esc(s.path || 'not found')}</code></td></tr>
      <tr><td>In the tab</td><td>${s.web ? 'built' : '<span class="danger-text">not built</span>'}</td></tr>
      <tr><td>Own window</td><td>${s.app ? 'built' : '<span class="danger-text">not built</span>'}</td></tr>
      <tr><td>CLI</td><td>${s.cli ? 'built' : '<span class="danger-text">not built</span>'}</td></tr>
      <tr><td>Flow solver</td><td>${s.solver ? 'built' : '<span class="danger-text">not built</span>'}</td></tr>
      <tr><td>Designs</td><td><code>${esc(s.data)}</code></td></tr>
      ${s.running ? `<tr><td>Control port</td><td><code>${esc(s.port)}</code></td></tr>` : ''}
    </table>
    ${s.setup ? `<p class="note">The Lab is building it: <b>${esc(s.setup.step)}</b>. Its output is under <b>Process output</b>; a first build takes several minutes.</p>`
      : !s.available || s.missing.length ? (asModule() || (s.auto_setup === false
        ? `<p class="note">Setting up by itself is switched off (Settings › Running). By hand, in its folder: <code>${esc(s.build)}</code>, then <b>Check again</b>.</p>`
        : `<p class="note">Not built yet. The Lab fetches and builds it by itself when it starts, and again when you press <b>Own window</b>; it needs Rust (<code>cargo</code>) on this computer.</p>`)) : ''}
    ${s.available && !s.solver ? `<p class="note">Multiphysics studies need the companion solver:
      <code>${esc(s.build_solver)}</code>.</p>` : ''}`;
  $('mech-log').textContent = (s.log || []).join('\n');
  const shown = detail && detail.name === selected;
  const live = s.web && ready();
  $('mech-frame').classList.toggle('hidden', !(s.web && $('mech-frame').src.includes('/cad/')) || Boolean(failed));
  $('mech-empty').classList.toggle('hidden', live && !failed);
  $('mech-why').textContent = failed || (loading ? 'SolidCraft is starting…' : s.web ? '' : s.setup
    ? `The Lab is preparing SolidCraft for this tab (${s.setup.step}). The first time this takes many minutes; its own window can be used meanwhile.`
    : s.web_error ? `SolidCraft could not be prepared for this tab: ${s.web_error}` : 'SolidCraft is not prepared for this tab yet.');
  $('mech-web').classList.toggle('hidden', Boolean(s.web || s.setup || !s.path || s.auto_setup === false));
  $('mech-else').classList.toggle('hidden', !failed);
  $('mech-browser').classList.toggle('hidden', !s.display);
  $('mech-native').disabled = $('mech-open').disabled;
  const picture = Boolean((!s.web || failed) && selected && usable);
  $('mech-picture').classList.toggle('hidden', !picture);
  if (picture && $('mech-picture').dataset.name !== selected) {
    $('mech-picture').dataset.name = selected;
    $('mech-picture').src = `/api/mechanical/preview?name=${encodeURIComponent(selected)}&t=${Date.now()}`;
  }
  $('mech-detail').classList.toggle('hidden', !shown);
  if (shown) renderDetail();
}

function renderDetail() {
  const d = detail;
  $('mech-name').textContent = d.name;
  const job = status.job || {};
  const running = job.state === 'running';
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
      const stale = runs.length > 0 && Boolean(runs.at(-1).stale);        // the newest one counts
      return `<tr><td>${esc(study.name)}</td><td>${esc(study.solver || study.profile || '')} · ${runs.length
        ? `${done} of ${runs.length} run${runs.length > 1 ? 's' : ''} complete${stale ? ', results out of date' : ''}` : 'not run yet'}
        ${running && job.design === d.name && job.study === study.id ? `<br>running, ${Math.round(job.seconds || 0)} s <button data-stop>Stop</button>`
    : status.solver ? `<button data-run="${esc(study.id)}" ${running ? 'disabled' : ''} title="Solve this study on this computer; the results are kept in the design">Run</button>` : ''}</td></tr>`;
    }).join('')}</table>`
    : '<p class="note">None saved in this design. Its <b>Multiphysics</b> workspace sets up a flow and heat study; save the design, then <b>Run</b> here solves it and keeps the results in the design. Antenna and emission studies are also made and run from <b>RF / EMC, 3-D field</b>.</p>';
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
  await startTab();
  render();
  const now = selected && status.designs.find((d) => d.name === selected);
  if (now && (!detail || detail.name !== selected)) await select(selected);
  else if (now && versions.has(selected) && versions.get(selected) !== now.version) {      // a study or another program wrote it
    openInTab(selected);
    await look(selected);
  }
}

// -- SolidCraft in the tab -------------------------------------------------------------------------------------------
const program = () => { try { return $('mech-frame').contentWindow?.solidcraft; } catch { return null; } };
const ready = () => Boolean(program()?.openHosted) && !loading;

/** Whether this browser gives a page WebGPU or WebGL 2. */
async function canDraw() {
  try { if (await navigator.gpu?.requestAdapter()) return true; } catch { /* no WebGPU */ }
  const gl = document.createElement('canvas').getContext('webgl2');
  gl?.getExtension('WEBGL_lose_context')?.loseContext();
  return Boolean(gl);
}

/** What SolidCraft wrote on its page when it could not start. */
const refused = () => { try { return /failed to start/.test($('mech-frame').contentDocument?.getElementById('solidcraft_loading')?.textContent || ''); } catch { return false; } };

/** Start the program, once, when the workspace is first looked at. */
async function startTab() {
  const frame = $('mech-frame');
  if (!status.web || loading || failed || frame.src.includes('/cad/')) return;
  loading = true;
  if (draws === null) draws = await canDraw();
  if (!draws) {                                            // said before some hundred megabytes are loaded for nothing
    loading = false;
    failed = 'This browser cannot draw 3-D (it has no WebGL 2), so SolidCraft cannot run in this tab here. That is so in the browser panes of some editors and apps, and where graphics acceleration is switched off. It runs in a normal web browser, and in its own window.';
    return;
  }
  frame.onload = () => { if (frame.src.includes('/cad/')) { frame.contentWindow.solidcraftHost = host; } };
  frame.src = '/cad/?host=/api/mechanical/file';
  const since = Date.now();
  const wait = setInterval(() => {
    if (program()?.openHosted) {
      clearInterval(wait);
      loading = false;
      if (selected) openInTab(selected);
      render();
    } else if (refused() || Date.now() - since > 120000) {
      clearInterval(wait);
      loading = false;
      failed = 'SolidCraft could not start in this browser: it needs WebGL 2 or WebGPU, with graphics acceleration switched on. It runs in another web browser, and in its own window.';
      render();
    }
  }, 200);
}

async function openInTab(name) {
  if (!ready()) return;                                    // opened when it has started
  const design = status.designs.find((d) => d.name === name);
  if (design) versions.set(name, design.version);
  try {
    await program().openHosted(name);
    if (selected === name && $('ws-mechanical').classList.contains('active')) $('mech-frame').focus();
  } catch (error) {
    toast(`${name}: ${error.message}`, true);
  }
}

/** What SolidCraft asks of the page that hosts it (externals/solidcraft/apps/solidcraft-web/src/host.rs). */
const host = {
  async pickOpen() {
    status = await api('mechanical');
    render();
    if (!status.designs.length) { toast('No designs yet: make one with New design, or Add file'); return null; }
    const answer = await askFields({ title: 'Open a design', fields: [{ label: 'Design', options: status.designs.map((d) => d.name), value: selected || status.designs[0].name }], ok: 'Open' });
    $('mech-frame').focus();
    return answer ? answer[0] : null;
  },
  async pickSave(proposed) {
    let value = String(proposed || 'Design').replace(/\.(sc|solidcraft)$/i, '');
    for (;;) {
      const answer = await askText({ title: 'Save the design', label: 'Name in the designs folder', value, ok: 'Save' });
      $('mech-frame').focus();
      if (!answer?.trim()) return null;
      value = answer.trim();
      const name = /\.sc$/i.test(value) ? value : `${value}.sc`;
      if (!/^[\p{L}\p{N}_ .+\-()[\]]+$/u.test(name) || name.startsWith('.')) toast('A name has letters, digits, spaces and _ . + - ( ) [ ]', true);
      else if (status.designs.some((d) => d.name.toLowerCase() === name.toLowerCase())) toast(`There is already a design named ${name}: choose another name`, true);
      else return name;
    }
  },
  async saved(name) {
    status = await api('mechanical').catch(() => status);
    versions.set(name, status.designs.find((d) => d.name === name)?.version);
    selected = name;
    detail = null;
    localStorage.setItem('embeddynLabMechDesign', name);
    render();
    look(name);
  },
};

/** The list follows what is shown in the tab, also when another design is picked in SolidCraft itself. */
function follow() {
  if (!ready()) return;
  const now = program().hosted();
  const moved = now.name && now.name !== shownIn.name;
  if (!moved && now.name === shownIn.name && now.unsaved === shownIn.unsaved) return;
  shownIn = now;
  if (moved && now.name !== selected && status.designs.some((d) => d.name === now.name)) select(now.name, false);
  else render();
}

async function select(name, show = true) {
  selected = name;
  detail = null;
  localStorage.setItem('embeddynLabMechDesign', name);
  $('mech-exported').textContent = '';
  render();
  $('mech-picture').dataset.name = '';
  if (show) openInTab(name);
  await look(name);
}

async function look(name) {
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
  $('mech-check').onclick = () => { detail = null; if (failed) { failed = ''; draws = null; $('mech-frame').src = 'about:blank'; } refresh(); };
  $('mech-side').onclick = () => { wide = !wide; localStorage.setItem('embeddynLabMechWide', wide ? '1' : '0'); render(); };
  $('mech-web').onclick = () => act('web', {});
  $('mech-native').onclick = () => $('mech-open').click();
  $('mech-browser').onclick = () => act('browser', {}, () => toast('Opened in your web browser'));
  $('mech-studies').onclick = async (event) => {
    const button = event.target.closest('button');
    if (!button) return;
    if (shownIn.unsaved && shownIn.name === selected && !('stop' in button.dataset)) { toast('Save the design first (Ctrl+S in SolidCraft): the study is solved from its file', true); return; }
    try {
      status.job = await api('stop' in button.dataset ? 'rffield/cancel' : 'rffield/run', { design: selected, study: button.dataset.run });
    } catch (error) { toast(error.message, true); }
    render();
  };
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
  setInterval(async () => {
    if (!$('ws-mechanical').classList.contains('active') || document.hidden || busy || !status) return;
    if (status.setup || status.job?.state === 'running') {
      const before = status.job;
      await refresh();
      if (before?.state === 'running' && status.job?.state !== 'running') toast(status.job.state === 'done' ? `The study of ${before.design} is solved` : `The study of ${before.design} ${status.job.state}${status.job.error ? `: ${status.job.error}` : ''}`, status.job.state === 'failed');
    }
  }, 2000);
  setInterval(() => { if ($('ws-mechanical').classList.contains('active') && !document.hidden) follow(); }, 400);
}

init();
