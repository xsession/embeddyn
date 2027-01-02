// embeddyn Lab: application shell (toolbar, library, run control, streaming, timeline).
import { pullApart } from './clusters.js';
import { api, data, emit, GLYPHS, KIND_COLORS, DOMAIN_COLORS, detachedWs, emitLocal, log, markDirty, on, secondary, showModal, state, toast, windowView } from './store.js';
import { nodeSize, fit, render as renderSchematic, setShowValues, showNode, updateValues } from './schematic.js';
import { rebuild as rebuildInstruments, redrawAll, reveal } from './instruments.js';
import { render as renderInspector, updateNow } from './inspector.js';
import { draw as drawScene } from './scene3d.js';
import { onFrame as analyzerFrame, runStarted as analyzerRunStarted, setVisible as setAnalyzer } from './analyzer.js';
import { fit as fitBreadboard, projectSaved, setActive as setBreadboard, updateLive as updateBreadboard, bb } from './breadboard.js';
import { fit as fitScan, setActive as setScan } from './scan.js';
import { designFolder, designRows } from './libraries.js';
import { askSure, askText, pickPath } from './browse.js';
import { installSelects } from './selects.js';
import { open as openRuns } from './runs.js';
import { open as openMetrics } from './metrics.js';
import { check as designCheck, gate as designGate } from './drc.js';

installSelects();

const $ = (id) => document.getElementById(id);
let stream = null;
let frameDirty = true;
let replayTimer = null;
const WINDOW_LABELS = { schematic: 'Schematic', scene: '3-D model', analysis: 'Analysis' };
const popouts = new Map();
const DOCK_PAGES = ['instruments', 'console', 'drc', 'metrics', 'runs', 'analyzer'];

function openWindow(view) {
  const existing = popouts.get(view);
  if (existing && !existing.closed) {
    existing.focus();
    return;
  }
  const url = new URL(location.pathname, location.origin);
  url.searchParams.set('window', view);
  if (view === 'analysis') url.searchParams.set('dock', document.querySelector('#dock-tabs .active').dataset.dock);
  const popup = window.open(url.href, '_blank', `popup,width=${view === 'scene' ? 900 : 1200},height=760`);
  if (!popup) return toast('Allow pop-ups for Lab to open separate windows.', true);
  popouts.set(view, popup);
}

function bindWindowMenu() {
  const picker = $('window-picker'), button = $('btn-windows');
  const setOpen = (open) => {
    picker.classList.toggle('open', open);
    button.setAttribute('aria-expanded', String(open));
  };
  button.onclick = () => setOpen(!picker.classList.contains('open'));
  for (const choice of picker.querySelectorAll('[data-window]')) choice.onclick = () => {
    setOpen(false);
    openWindow(choice.dataset.window);
  };
  document.addEventListener('mousedown', (e) => { if (!picker.contains(e.target)) setOpen(false); });
  picker.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') { setOpen(false); button.focus(); }
  });
  window.addEventListener('pagehide', () => {
    for (const popup of popouts.values()) if (!popup.closed) popup.close();
    popouts.clear();
  });
}

// -- library ------------------------------------------------------------------------
const CATEGORY_ORDER = ['Dev boards', 'My parts', 'Real hardware', 'Displays', 'Controllers', 'Electrical', 'Mechanical', 'Motors', 'Actuators', 'Drivers', 'Power supplies', 'Thermal', 'Buses', 'Wired boards', 'Radio boards', 'Radar and antennas',
  'Sources', 'Instruments', '3-D bodies'];

function renderLibrary() {
  const query = $('part-search').value.trim().toLowerCase();
  const list = $('part-list');
  list.innerHTML = '';
  const groups = {};
  for (const part of state.parts) {
    if (query && !`${part.name} ${part.description} ${part.category}`.toLowerCase().includes(query)) continue;
    (groups[part.category] = groups[part.category] || []).push(part);
  }
  for (const category of [...CATEGORY_ORDER, ...Object.keys(groups).filter((c) => !CATEGORY_ORDER.includes(c))]) {
    if (!groups[category]) continue;
    const cat = document.createElement('div');
    cat.className = 'cat';
    cat.innerHTML = `<div class="cat-title">${category}</div>`;
    for (const part of groups[category]) {
      const item = document.createElement('div');
      item.className = 'part';
      item.draggable = true;
      item.title = part.description;
      const color = part.kind === 'instance' ? DOMAIN_COLORS[part.domain] : KIND_COLORS[part.kind];
      item.innerHTML = `<div class="glyph" style="background:${color}">${GLYPHS[part.icon] || '▢'}</div>
        <div class="name">${part.name}<small>${part.kind === 'instance' ? (part.template.options.backend) : part.kind}</small></div>`;
      const change = document.createElement('button');
      change.className = 'part-change'; change.type = 'button'; change.textContent = '✎'; change.title = `${part.name}: look at it, or change it into one of your own`;
      change.onclick = (e) => { e.stopPropagation(); document.dispatchEvent(new CustomEvent('part-show', { detail: part.id })); };
      item.append(change);
      item.addEventListener('dragstart', (e) => { e.dataTransfer.setData('text/x-embeddyn-part', part.id); e.dataTransfer.effectAllowed = 'copy'; });
      item.addEventListener('dblclick', async () => {
        const { placePart } = await import('./place.js');
        const nodes = state.graph?.nodes || [];
        const y = nodes.length ? Math.max(...nodes.map((n) => n.y + 60 + 20 * n.ports.length / 2)) + 40 : 60;
        const x = nodes.length ? Math.min(...nodes.map((n) => n.x)) : 60;
        try { await placePart(part.id, x + 80, y + 20); emit('selection'); requestAnimationFrame(fit); } catch (error) { toast(error.message, true); }
      });
      cat.appendChild(item);
    }
    list.appendChild(cat);
  }
}

// -- documents -----------------------------------------------------------------------
function setGraph(graph) {
  emit('stop-replay');
  pullApart(graph.nodes, nodeSize);            // a file without places, or with parts on top of each other
  state.graph = graph;
  state.selection = null;
  state.dirty = false;
  data.reset();
  setTimeline();
  // sound only makes sense at the pace it is heard
  if (graph.nodes.some((n) => n.part === 'speaker' || n.part === 'microphone')) $('opt-realtime').checked = true;
  if (graph.nodes.some((n) => n.part?.startsWith('devboard_') && !state.partsById[n.part])) {      // the project brings boards of its own
    api('state').then((info) => { state.parts = info.parts; document.dispatchEvent(new CustomEvent('parts-changed')); emit('graph-changed'); }).catch((error) => log(error.message, 'err'));
  }
  emit('graph-changed');
  emit('graph-loaded');
  log(`opened ${graph.path || graph.name}: ${graph.nodes.length} parts, ${graph.wires.length} wires`, 'ok');
}

function renderProjectTitle() {
  const graph = state.graph;
  if (!graph) return;
  $('project-name').textContent = graph.path ? `${graph.name} — ${graph.path}` : `${graph.name} (unsaved)`;
  $('project-name').title = graph.path || graph.root;
  document.title = `${graph.name} · embeddyn Lab${windowView ? ' · ' + WINDOW_LABELS[windowView] : ''}`;
}

async function openPath(path) {
  try {
    if (state.dirty && !await askSure('Discard unsaved changes?')) return;
    setGraph(await api('open', { path }));
    $('open-menu').parentElement.classList.remove('open');
    localStorage.setItem('embeddyn-lab-last', path);
    sessionStorage.removeItem('embeddyn-lab-empty');
  } catch (error) { toast(error.message, true); log(error.message, 'err'); }
}

// --- Wokwi projects (gui/wokwi.py): diagram.json + wokwi.toml in, and back out -----------------------------------
function wokwiReport(report, verb) {
  for (const line of report.mapped || []) log(`wokwi ${verb}: ${line}`, 'ok');
  for (const line of report.kept || []) log(`wokwi ${verb}: kept ${line}`);
  for (const line of report.warnings || []) log(`wokwi ${verb}: ${line}`, 'warn');
  const counts = `${(report.mapped || []).length} mapped, ${(report.kept || []).length} kept, ${(report.warnings || []).length} warnings`;
  toast(`Wokwi ${verb}: ${counts} (details in the Console)`, (report.warnings || []).length > 0);
}

async function importWokwi(body) {
  try {
    if (state.dirty && !await askSure('Discard unsaved changes?')) return;
    const result = await api('wokwi/import', body);
    setGraph(result.graph);
    state.dirty = true;                     // a new project: Save writes it as .yaml next to the Wokwi files
    $('open-menu').parentElement.classList.remove('open');
    wokwiReport(result.report, 'import');
  } catch (error) { toast(error.message, true); log(error.message, 'err'); }
}

async function uploadWokwi(files) {
  const list = [...files];
  const diagram = list.find((f) => f.name.endsWith('.json'));
  if (!diagram) return toast('Choose a diagram.json', true);
  const toml = list.find((f) => f.name.endsWith('.toml'));
  let parsed;
  try { parsed = JSON.parse(await diagram.text()); } catch (error) { return toast(`${diagram.name}: ${error.message}`, true); }
  await importWokwi({ diagram: parsed, toml: toml ? await toml.text() : '', root: state.graph?.root,
    name: diagram.name === 'diagram.json' ? 'wokwi-project' : diagram.name.replace(/\.json$/, '') });
}

async function exportWokwi(download) {
  const g = state.graph;
  let folder = null;
  if (!download) {
    folder = await pickPath({ mode: 'dir', start: g.root, title: 'Folder for diagram.json and wokwi.toml' });
    if (!folder) return;
  }
  try {
    const result = await api('wokwi/export', { graph: g, folder });
    $('open-menu').parentElement.classList.remove('open');
    if (download) {
      const blob = new Blob([JSON.stringify(result.diagram, null, 2) + '\n'], { type: 'application/json' });
      const link = Object.assign(document.createElement('a'), { href: URL.createObjectURL(blob), download: 'diagram.json' });
      link.click();
      setTimeout(() => URL.revokeObjectURL(link.href), 1000);
    } else {
      log(`wokwi export: wrote ${result.written.join(', ')}`, 'ok');
    }
    wokwiReport(result.report, 'export');
  } catch (error) { toast(error.message, true); log(error.message, 'err'); }
}

async function save(as = false) {
  const g = state.graph;
  let path = g.path;
  if (as || !path) {
    const suggested = path || `${designFolder() || g.root}/${g.name || 'project'}.yaml`;
    path = await pickPath({ mode: 'save', start: suggested.replace(/[\\/][^\\/]*$/, ''), name: suggested.split(/[\\/]/).pop(), ext: '.yaml,.yml', title: 'Save project as' });
    if (!path) return;
  }
  try {
    let result;
    try { result = await api('save', { graph: g, path }); } catch (error) {
      if (!/changed on disk/.test(error.message)) throw error;      // another Lab or an editor wrote the file meanwhile
      const what = error.message.replace(/^.*changed on disk: /, '');
      if (!await askSure(`${what}. Saving now replaces what was written there.`, { ok: 'Save over it' })) return;
      result = await api('save', { graph: g, path, overwrite: true });
    }
    const selection = state.selection;
    state.graph = result.graph;
    state.selection = selection;
    state.dirty = false;
    emit('graph-changed');
    projectSaved();
    state.designs = result.designs;
    document.dispatchEvent(new CustomEvent('libraries-changed'));
    toast(`Saved ${result.path}`);
    log(`saved ${result.path}`, 'ok');
  } catch (error) { toast(error.message, true); log(error.message, 'err'); }
}

/** Close the project: end its run, offer to save, and leave an empty sheet, also for the next start. */
async function closeProject() {
  const g = state.graph;
  if (state.dirty) {
    const answer = await askSure(`Save the changes to ${g.name} before it closes?`, { ok: 'Save', other: 'Do not save' });
    if (!answer) return;
    if (answer === true) { await save(false); if (state.dirty) return; }      // not saved after all: it stays open
  }
  if (['starting', 'running', 'paused'].includes(state.session?.status)) await control('stop');
  try {
    if (g.path) localStorage.setItem('embeddyn-lab-closed', g.path);          // where Open looks first
    localStorage.removeItem('embeddyn-lab-last');
    sessionStorage.setItem('embeddyn-lab-empty', '1');                        // a reload does not bring it back
    if (location.hash) history.replaceState(null, '', location.pathname + location.search);
    setGraph(await api('new', { name: 'untitled', root: state.settings?.projects_dir }));
    if (g.path || g.nodes.length) toast(`${g.name} is closed`);
  } catch (error) { toast(error.message, true); log(error.message, 'err'); }
}

async function showYaml() {
  try {
    const { yaml } = await api('yaml', { graph: state.graph });
    const pre = document.createElement('pre');
    pre.textContent = yaml;
    showModal(state.graph.path || 'project.yaml (unsaved)', pre);
  } catch (error) { toast(error.message, true); }
}

async function validate(quiet = false) {
  const result = await api('validate', { graph: state.graph });
  for (const w of result.warnings) log(w, 'warn');
  for (const e of result.errors) log(e, 'err');
  if (!quiet || !result.ok) {
    toast(result.ok ? `Project OK${result.warnings.length ? ` (${result.warnings.length} warnings)` : ''}` : `${result.errors.length} error(s): ${result.errors[0]}`, !result.ok);
  }
  if (!result.ok) showDock('console');
  return result.ok;
}

// -- running ---------------------------------------------------------------------------
function setStatus(info) {
  state.session = info;
  emit('status-changed');
}

function renderStatus() {
  const info = state.session;
  const pill = $('sim-status');
  pill.textContent = info?.status || 'idle';
  pill.className = 'pill ' + (info?.status || 'idle');
  const live = info && ['starting', 'running', 'paused'].includes(info.status);
  $('btn-run').disabled = !!live;
  $('btn-pause').disabled = !live || info.status === 'starting';
  $('btn-pause').textContent = info?.status === 'paused' ? '▶' : '❚❚';
  $('btn-stop').disabled = !live;
  const csv = $('btn-csv');
  csv.classList.toggle('disabled', !info?.rows);
  if (info) csv.href = `/api/csv?session=${info.session}`;
}

let loggedLines = 0;
/** ``options.measure``: count what the firmware executes, for the Performance workspace; ``'memory'``: its accesses to memory too. */
async function run(options) {
  if (!state.graph) return;
  emit('stop-replay');
  try {
    if (!(await validate(true)) || !(await designGate())) return;
    const body = { graph: state.graph, mock: $('opt-mock').checked, realtime: $('opt-realtime').checked, speed: Number($('opt-speed').value) || 1,
      debug: options?.debug || '', debug_model: options?.debug_model || '',      // the part whose FPGA is debugged, and as what (fpgadebug.js)
      measure: options?.measure || localStorage.getItem('embeddynLabMeasureRuns') === '1' };
    const info = await api('run', body);
    data.reset(info.names || [], info.units || {});
    loggedLines = 0;
    setStatus(info);
    emit('run-started');
    emit('frame');
    log(`run ${info.session} started${body.mock ? ' (mock hardware)' : ''}`);
    openStream(info.session);
  } catch (error) { toast(error.message, true); log(error.message, 'err'); }
}

/** Show a run that the Lab's assistant started (ai.js) like one that was started here. */
on('follow-run', async (session) => {
  if (secondary) return;
  emit('stop-replay');
  try {
    const info = await api(`session?session=${session}`);
    data.reset(info.names || [], info.units || {});
    loggedLines = 0;
    setStatus(info);
    emit('run-started');
    log(`run ${session} started by the assistant`);
    openStream(session);
  } catch (error) { log(error.message, 'warn'); }
});

function openStream(session) {
  if (stream) stream.close();
  stream = new EventSource(`/api/stream?session=${session}&from=0`);
  stream.addEventListener('status', (e) => {
    const info = JSON.parse(e.data);
    if (info.names?.length && data.names.length !== info.names.length) data.reset(info.names, info.units);
    const lines = info.log || [];
    for (let i = loggedLines; i < lines.length; i++) log(lines[i], /Error|Traceback/.test(lines[i]) ? 'err' : '');
    loggedLines = lines.length;
    setStatus(info);
    if (info.status === 'error') { toast(info.error, true); showDock('console'); }
  });
  stream.addEventListener('events', (e) => {
    data.events.push(...JSON.parse(e.data).events);
    emit('frame');
  });
  stream.addEventListener('rows', (e) => {
    const payload = JSON.parse(e.data);
    if (payload.from !== data.length) return;            // out of order: ignore (reconnect replays)
    data.append(payload.rows);
    emit('frame');
  });
  stream.addEventListener('end', () => {
    stream.close(); stream = null;
    setTimeline();
    emit('frame');
    api(`session?session=${session}`).then((info) => {
      setStatus(info);
      log(`run ${info.status}: ${data.length} rows, ${info.wall_seconds} s wall time`, info.status === 'error' ? 'err' : 'ok');
      emit('run-ended', session);
    }).catch(() => {});
  });
  stream.onerror = () => { if (stream && stream.readyState === EventSource.CLOSED) stream = null; };
}

async function control(action, extra = {}) {
  if (!state.session) return;
  try { setStatus(await api('control', { session: state.session.session, action, ...extra })); } catch (error) { toast(error.message, true); }
}

// -- timeline / replay --------------------------------------------------------------------
function setTimeline() {
  const slider = $('time-cursor');
  slider.max = Math.max(0, data.length - 1);
  slider.value = Math.max(0, data.cursor);
}

function stopReplay() {
  if (replayTimer === null) return;
  cancelAnimationFrame(replayTimer);
  replayTimer = null;
  data.replaying = false;
  emit('frame');
}

function replay() {
  if (data.replaying) return emit('stop-replay');
  if (!data.length) return toast('Nothing recorded yet: run first', true);
  data.follow = false;
  data.replaying = true;
  const speed = Number($('opt-speed').value) || 1;
  const t0 = performance.now(), start = data.cursor >= data.length - 1 ? 0 : data.now();
  const tick = () => {
    const t = start + ((performance.now() - t0) / 1000) * speed;
    data.cursor = Math.min(data.length - 1, data.indexAt(t));
    emit('frame');
    if (data.cursor >= data.length - 1) return stopReplay();
    replayTimer = requestAnimationFrame(tick);
  };
  replayTimer = requestAnimationFrame(tick);
  emit('frame');
}

// -- frame loop -------------------------------------------------------------------------------
function frame() {
  if (frameDirty) {
    frameDirty = false;
    $('sim-time').textContent = `t = ${data.now().toFixed(3)} s`;
    const slider = $('time-cursor');
    slider.max = Math.max(0, data.length - 1);
    if (document.activeElement !== slider) slider.value = Math.max(0, data.cursor);
    $('opt-follow').checked = data.follow;
    $('btn-replay').textContent = data.replaying ? '■ stop replay' : '⟲ replay';
    if (!windowView || windowView === 'schematic') updateValues();
    updateNow();
    if (bb.active) updateBreadboard();
    if (!windowView || windowView === 'analysis') {
      analyzerFrame();
      redrawAll();
    }
  }
  drawScene();
  requestAnimationFrame(frame);
}

function showDock(name) {
  document.querySelectorAll('#dock-tabs button').forEach((b) => b.classList.toggle('active', b.dataset.dock === name));
  for (const page of DOCK_PAGES) $('dock-' + page).classList.toggle('hidden', page !== name);
  setAnalyzer(name === 'analyzer');
  if (name === 'runs') openRuns();
  if (name === 'metrics') openMetrics();
  if (name === 'instruments') emit('frame');            // their screens had no size while they were hidden
  if (name === 'console') $('console-badge').classList.add('hidden'), ($('console-badge').textContent = '0');
}

// -- wiring up ----------------------------------------------------------------------------------
function bind() {
  $('part-search').addEventListener('input', renderLibrary);
  $('btn-new').onclick = async () => {
    if (state.dirty && !await askSure('Discard unsaved changes?')) return;
    const name = (await askText({ title: 'New project', label: 'Project name', value: 'my-system', ok: 'Create' }))?.trim();
    if (!name) return;
    try {
      setGraph(await api('new', { name, root: state.settings?.projects_dir || state.graph?.root }));
      log(`new project ${name} (Save writes it as a .yaml file)`, 'ok');
    } catch (error) { toast(error.message, true); log(error.message, 'err'); }
  };
  $('btn-open').onclick = () => $('open-menu').parentElement.classList.toggle('open');
  document.addEventListener('mousedown', (e) => { if (!e.target.closest('.dropdown')) $('open-menu').parentElement.classList.remove('open'); });
  $('btn-open-path').onclick = () => openPath($('open-path').value.trim());
  $('btn-open-file').onclick = async () => {
    $('open-menu').parentElement.classList.remove('open');
    const last = localStorage.getItem('embeddyn-lab-last') || state.graph?.path || localStorage.getItem('embeddyn-lab-closed') || '';
    const path = await pickPath({ mode: 'file', ext: '.yaml,.yml', start: last.replace(/[\\/][^\\/]*$/, '') || designFolder() || state.graph?.root || '',
      title: 'Open a project file (.yaml)' });
    if (path) openPath(path);
  };
  $('open-path').addEventListener('keydown', (e) => { if (e.key === 'Enter') openPath($('open-path').value.trim()); });
  $('btn-wokwi-import').onclick = () => importWokwi({ path: $('wokwi-path').value.trim() });
  $('wokwi-path').addEventListener('keydown', (e) => { if (e.key === 'Enter') importWokwi({ path: $('wokwi-path').value.trim() }); });
  $('btn-wokwi-upload').onclick = () => $('wokwi-files').click();
  $('wokwi-files').onchange = (e) => { uploadWokwi(e.target.files); e.target.value = ''; };
  $('btn-wokwi-export').onclick = () => exportWokwi(false);
  $('btn-wokwi-download').onclick = () => exportWokwi(true);
  $('btn-save').onclick = () => save(false);
  $('btn-saveas').onclick = () => save(true);
  $('btn-close').onclick = closeProject;
  $('btn-yaml').onclick = showYaml;
  $('btn-validate').onclick = () => { showDock('drc'); designCheck(); };
  on('show-dock', showDock);
  $('btn-run').onclick = run;
  if (!secondary) on('run-request', (options) => { if (!$('btn-run').disabled) run(options); });
  $('btn-pause').onclick = () => control(state.session?.status === 'paused' ? 'resume' : 'pause');
  $('btn-stop').onclick = () => control('stop');
  $('opt-speed').onchange = () => control('speed', { value: Number($('opt-speed').value) || 1, realtime: $('opt-realtime').checked });
  $('opt-realtime').onchange = () => control('speed', { value: Number($('opt-speed').value) || 1, realtime: $('opt-realtime').checked });
  $('opt-values').onchange = (e) => setShowValues(e.target.checked);
  $('opt-follow').onchange = (e) => {
    emit('stop-replay');
    data.follow = e.target.checked;
    if (data.follow) data.cursor = data.length - 1;
    emit('frame');
  };
  $('time-cursor').addEventListener('input', (e) => {
    emit('stop-replay');
    data.follow = false;
    data.cursor = Number(e.target.value);
    emit('frame');
  });
  $('btn-replay').onclick = replay;
  $('btn-fit').onclick = () => ($('views').classList.contains('view-split') ? fit() : bb.active ? fitBreadboard() : $('views').className === 'view-scan' ? fitScan() : fit());
  $('modal-close').onclick = () => $('modal').classList.add('hidden');
  $('modal').addEventListener('mousedown', (e) => { if (e.target.id === 'modal') $('modal').classList.add('hidden'); });
  // One 3-D view: the bench (the breadboard's 3-D, built from the schematic) or, for a project with scene parts, its mechanism.
  let mechanism = true;
  const hasMechanism = () => (state.graph?.nodes || []).some((n) => n.kind === 'scene');
  // the 3-D tab, or Split when it is the one showing (its right half is the same 3-D view)
  const view3d = () => document.querySelector('#view-tabs [data-view="split"].active') || document.querySelector('#view-tabs [data-view="scene"]');
  $('bb-mech').onclick = () => { mechanism = true; view3d().click(); };
  $('scene-bench').onclick = () => { mechanism = false; view3d().click(); };
  on('graph-loaded', () => { mechanism = true; const tab = view3d(); if (tab.classList.contains('active')) tab.click(); });
  document.querySelectorAll('#view-tabs button[data-view]').forEach((b) => (b.onclick = () => {
    document.querySelectorAll('#view-tabs button[data-view]').forEach((x) => x.classList.toggle('active', x === b));
    const view = b.dataset.view, bench3d = ['scene', 'split'].includes(view) && !(mechanism && hasMechanism());
    $('views').className = view === 'split' ? 'view-split' + (bench3d ? ' split-bench' : '') : 'view-' + (bench3d || view === 'circuit' ? 'breadboard' : view);
    setBreadboard(view === 'breadboard' || view === 'circuit' || bench3d, bench3d, view === 'circuit');
    setScan(view === 'scan');
    if (!['scene', 'breadboard', 'circuit', 'scan'].includes(b.dataset.view)) requestAnimationFrame(fit);
  }));
  document.querySelectorAll('#dock-tabs button').forEach((b) => (b.onclick = () => showDock(b.dataset.dock)));
  document.addEventListener('keydown', (e) => {
    if ((!windowView || windowView === 'schematic') && (e.ctrlKey || e.metaKey) && e.key === 's') {
      e.preventDefault(); if (state.graph) save(false);
    }
    if (!secondary && e.key === 'F8') { e.preventDefault(); $('btn-validate').click(); }
    if (!secondary && e.key === 'F5') { e.preventDefault(); if (!$('btn-run').disabled) run(); }
    if (e.key === 'Escape') $('modal').classList.add('hidden');
  });
  if (!secondary) {
    bindWindowMenu();
    on('collect-windows', () => {                     // "Collect all windows here" (windows.js)
      for (const popup of popouts.values()) if (!popup.closed) popup.close();
      popouts.clear();
    });
    window.addEventListener('hashchange', () => {
      const path = new URLSearchParams(location.hash.slice(1)).get('open');
      if (path && path !== state.graph?.path) openPath(path);
    });
    window.addEventListener('message', (event) => {      // editor integrations (the VS Code extension) post this
      const data = event.data;
      if (data?.type === 'embeddyn-open-project' && typeof data.path === 'string') openPath(data.path);
    });
    window.addEventListener('beforeunload', (e) => { if (state.dirty) { e.preventDefault(); e.returnValue = ''; } });
    on('open-project', async (path) => {        // e.g. a board imported from a scanned schematic
      await openPath(path);
      if (state.graph?.path === path) document.querySelector('#view-tabs button[data-view="schematic"]').click();
    });
    bindDockResize();
  }
  on('graph-changed', () => { frameDirty = true; renderProjectTitle(); renderInspector(); });
  on('graph-loaded', () => requestAnimationFrame(fit));
  on('graph-changed-soft', () => { renderSchematic(); renderInspector(); });
  on('selection', () => { renderInspector(); });
  on('node-open', (id) => {
    if (!windowView || windowView === 'analysis') { showDock('instruments'); reveal(id); }
  });
  on('status-changed', renderStatus);
  on('run-started', analyzerRunStarted);
  on('stop-replay', stopReplay);
  on('frame', () => { frameDirty = true; });
  on('control', () => { frameDirty = true; });
  on('error', (error) => { toast(error.message || String(error), true); log(error.message || String(error), 'err'); });
  window.addEventListener('resize', () => { frameDirty = true; });
  window.addEventListener('pagehide', stopReplay);
}

function bindDockResize() {
  const dock = $('dock'), layout = $('layout');
  const grip = document.createElement('div'); grip.className = 'resize'; dock.appendChild(grip);
  grip.addEventListener('mousedown', (e) => {
    const y0 = e.clientY, h0 = dock.offsetHeight;
    const move = (m) => { const hgt = Math.max(120, Math.min(window.innerHeight - 200, h0 - (m.clientY - y0))); dock.style.height = hgt + 'px'; layout.style.bottom = hgt + 'px'; frameDirty = true; };
    const up = () => { window.removeEventListener('mousemove', move); window.removeEventListener('mouseup', up); };
    window.addEventListener('mousemove', move); window.addEventListener('mouseup', up);
  });
}

async function init() {
  bind();
  if (windowView) {
    document.body.dataset.labWindow = windowView;
    $('window-title').textContent = ` · ${WINDOW_LABELS[windowView]}`;
    renderProjectTitle();
    renderStatus();
    if (windowView === 'scene') $('views').className = 'view-scene';
    if (windowView === 'schematic') {
      renderLibrary();
      renderSchematic();
      renderInspector();
      requestAnimationFrame(fit);
    }
    if (windowView === 'analysis') {
      const dock = new URLSearchParams(location.search).get('dock');
      showDock(DOCK_PAGES.includes(dock) ? dock : 'instruments');
    }
    return;
  }
  const info = await api('state');
  state.parts = info.parts;
  state.partsById = Object.fromEntries(info.parts.map((p) => [p.id, p]));
  renderLibrary();
  setTimeout(() => document.dispatchEvent(new CustomEvent('parts-changed')));      // Add component may be open already, waiting for them
  // A catalog entry, or a part of one of the builders, was put on the schematic: show it there.
  document.addEventListener('catalog:added', (e) => {
    document.querySelector('#activity [data-ws="design"]')?.click();
    document.querySelector('#view-tabs [data-view="schematic"]')?.click();
    setTimeout(() => showNode(e.detail), 60);
  });
  document.addEventListener('parts-changed', () => {        // the component builder saved or deleted a part
    state.partsById = Object.fromEntries(state.parts.map((p) => [p.id, p]));
    renderLibrary();
  });
  Object.assign(state, { designs: info.designs, libraries: info.libraries });
  const designs = $('design-list'), showDesigns = () => { const rows = designRows(openPath); designs.replaceChildren(...rows); designs.previousElementSibling.hidden = !rows.length; };
  showDesigns();
  document.addEventListener('libraries-changed', showDesigns);
  for (const ex of info.examples) {
    const list = $(ex.group ? 'project-list' : 'example-list');
    const item = document.createElement('div');
    item.className = 'menu-item';
    item.innerHTML = `<b>${ex.file}</b><small>${ex.description || ex.name}</small>`;
    item.onclick = () => openPath(ex.path);
    list.appendChild(item);
  }
  if (!info.renode) log('RENODE_BIN is not set: Renode parts need it (or tick "mock hardware").', 'warn');
  if (detachedWs) {                 // a workspace in its own window works on the project its Lab window has open
    if (state.graph) { renderProjectTitle(); emitLocal('graph-changed'); emitLocal('graph-loaded'); }
    return;
  }
  // At a slow start the user may have a project by now: what the Lab opens by itself must not replace it.
  const begin = (graph) => { if (!state.graph) setGraph(graph); };
  const kept = sessionStorage.getItem('embeddynLabKeptProject');      // the Lab started again under this page (windows.js)
  if (kept) {
    sessionStorage.removeItem('embeddynLabKeptProject');
    try { const { graph, dirty } = JSON.parse(kept); if (!state.graph) { setGraph(graph); if (dirty) markDirty(); } return; } catch (error) { log(`the kept project could not be read: ${error.message}`, 'warn'); }
  }
  const hash = new URLSearchParams(location.hash.slice(1));
  const startup = hash.get('open') || !sessionStorage.getItem('embeddyn-lab-empty') && info.startup || localStorage.getItem('embeddyn-lab-last');
  if (startup) {
    try { begin(await api('open', { path: startup })); return; } catch (error) { log(`could not open ${startup}: ${error.message}`, 'warn'); }
  }
  begin(await api('new', { name: 'untitled' }));
}

init().catch((error) => { toast(error.message, true); log(error.stack || error.message, 'err'); });
requestAnimationFrame(frame);
rebuildInstruments();
