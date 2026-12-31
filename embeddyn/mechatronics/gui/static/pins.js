// embeddyn Lab: the Pins workspace. The pin configurator (externals/pin_configurator: pin assignment, devicetree and
// prj.conf generation, clocks, peripherals, CANopen, FPGA bring-up) runs as a child process of the Lab (gui/pins.py)
// and shows here in a frame; the side panel compares the pins the schematic uses with the plan of each chip.
import { refreshPorts } from './ops.js';
import { api, markDirty, on, state as lab, themed, toast } from './store.js';
import { autoStart, following as followSetup, setupNote, setupText, startable, userStopped } from './setup.js';
import { boardChanged, openBoardEditor, place, refreshPlaced } from './boardbuilder.js';
import { showWorkspace } from './studio.js';
import { openDisplay } from './uidesign.js';

const $ = (id) => document.getElementById(id);
const esc = (v) => String(v ?? '').replace(/[&<>'"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', "'": '&#39;', '"': '&quot;' })[c]);
let status = null;
let busy = false;

function render() {
  const s = status;
  const pill = $('pins-state');
  if (!s) return;
  const blocked = !startable(s);
  pill.textContent = setupText(s) || (busy ? 'starting…' : s.running ? 'running' : blocked ? 'setup needed' : !s.available || s.missing.length ? 'not set up yet' : 'stopped');
  pill.className = `pill ${s.running ? 'ok' : blocked ? 'err' : ''}`;
  $('pins-version').textContent = s.version ? `v${s.version}` : '';
  $('pins-start').disabled = busy || s.running || blocked;
  $('pins-stop').disabled = busy || !s.running;
  $('pins-reload').disabled = !s.running;
  $('pins-open').disabled = !s.running;
  const frame = $('pins-frame');
  if (s.running && frame.dataset.src !== s.url) {
    frame.dataset.src = s.url;
    frame.dataset.ready = '';
    frame.src = themed(s.url);
  }
  if (!s.running && frame.dataset.src) {
    frame.dataset.src = '';
    frame.src = 'about:blank';
  }
  $('pins-empty').classList.toggle('hidden', s.running);
  $('pins-setup').innerHTML = `
    <table class="kv">
      <tr><td>Source</td><td><code>${esc(s.path || 'not found')}</code></td></tr>
      <tr><td>Python</td><td><code>${esc(s.python)}</code></td></tr>
      <tr><td>Modules</td><td>${s.missing.length ? `<span class="danger-text">missing ${esc(s.missing.join(', '))}</span>` : 'complete'}</td></tr>
      ${s.running ? `<tr><td>Address</td><td><code>${esc(s.url)}</code></td></tr>` : ''}
    </table>
    ${setupNote(s, { toolchain: 'Python', manual: s.install })}`;
  $('pins-log').textContent = (s.log || []).join('\n');
}

async function refresh(full = false) {
  try {
    status = await api(`pins${full ? '?refresh=1' : ''}`);
  } catch (error) {
    toast(`Pins: ${error.message}`, true);
  }
  render();
  compare();
}

async function start() {
  busy = true;
  userStopped('pins', false);
  render();
  // a start may first install its Python packages: the step and the output are shown as they go
  const followed = followSetup('pins', (now) => { if (busy) { status = now; render(); } });
  try {
    status = await api('pins/start', {});
    toast('Pin configurator started');
  } catch (error) {
    toast(error.message, true);
    await refresh(true);
  }
  followed();
  busy = false;
  render();
  compare();
}

async function stop() {
  busy = true;
  userStopped('pins');
  render();
  try { status = await api('pins/stop', {}); } catch (error) { toast(error.message, true); }
  busy = false;
  render();
  compare();
}

// --- the schematic's pins and the pin plans (gui/pinlink.py) ----------------------------------------------------
let linked = { running: false, nodes: [] };
let waiting = null;         // a plan to open once the configurator's page is there

/** What a row's state is called, and why. */
export const STATES = {
  ok: ['agrees', 'The plan has this signal on the pin the schematic uses'],
  open: ['not planned', 'The plan does not have this signal yet'],
  choose: ['pick a pin', 'Several pins can carry this function: pick the one your board uses'],
  moved: ['moved', 'The plan has this signal on another pin than the schematic'],
  function: ['other function', 'The right pin, but the plan selects another function on it'],
  taken: ['pin in use', 'The plan uses this pin for something else'],
  missing: ['no such pin', 'This package has no such pin or function: is it the right package?'],
  unlisted: ['no data', 'The configurator lists nothing of this peripheral for this package, so it cannot say'],
};

export async function linkedNodes() {
  if (!lab.graph) return { running: false, nodes: [] };
  linked = await api('pins/link', { graph: lab.graph });
  return linked;
}

/** The pins of one chip: the Pins workspace with its card in view, its plan open when it has one. */
export async function showNode(node, pin = '') {
  showWorkspace('pins');
  await compare();
  const item = linked.nodes.find((n) => n.node === node);
  const card = document.querySelector(`#pins-match [data-node="${CSS.escape(node)}"]`);
  if (!item || !card) return toast(`${node} has no pins in the open project`, true);
  card.scrollIntoView({ block: 'nearest' });
  card.classList.add('focus');
  setTimeout(() => card.classList.remove('focus'), 1600);
  if (item.planned) await openPlan({ project: item.plan, pin });
}

/** The pin configurator's project of a firmware part: the plan that belongs to it, the one in its source folder, or a new one with
 * the pins that the schematic uses. `path`: this plan. */
export async function openFirmwarePins(node, path = '') {
  showWorkspace('pins');
  if (path) return openPlan({ project: path });
  if (!status?.running) await start();
  if (!status?.running) return;
  await compare();
  const item = linked.nodes.find((n) => n.node === node);
  if (item?.planned) return openPlan({ project: item.plan });
  try {
    const { plans } = await api('firmware/source', { graph: lab.graph, node });
    const placed = lab.graph.nodes.find((n) => n.id === node), machine = String(placed?.spec?.options?.machine || '');
    const best = plans.find((p) => machine && p.program.includes(machine)) || plans[0];
    if (best) return await openPlan({ project: best.path });
  } catch (error) { return toast(error.message, true); }
  if (item && lab.partsById[`devboard_${item.board}`]?.board_file) return openBoard(item.board, item.mcu);
  if (item) await writePlan(item);
}

/** The pin plan of one of the user's boards, in the configurator's board builder. */
export async function openBoard(board, mcu) {
  showWorkspace('pins');
  if (!status?.running) await start();
  if (!status?.running) return;
  try {
    const made = await api('pins/of_board', { board, mcu });
    if (made.made) toast(`${board} has a pin plan now: they stay the same from here on`);
    await openPlan({ project: made.plan, tab: 'board-editor' });
  } catch (error) { toast(error.message, true); }
}

// The board builder's board in the Lab. A plan and its board stay the same from then on: each save on one side is
// brought to the other (gui/boardlink.py).
let link = null, linking = Promise.resolve();
function showLink() {
  $('pins-board').innerHTML = !link ? '<div class="bd-empty">Draw a board in Board, then press <b>Generate embeddyn board</b> there: it comes onto the schematic as a board of the Lab, and both stay the same.</div>' : `
    <div class="pins-node">
      <div class="pins-node-head"><b>${esc(link.name)}</b> <span class="small">in step with <code title="${esc(link.plan)}">${esc(link.plan.split(/[\\/]/).pop())}</code></span></div>
      ${link.notes.length ? `<ul class="small pins-notes">${link.notes.map((n) => `<li>${esc(n)}</li>`).join('')}</ul>` : '<div class="small">Both have the same parts on the same pins.</div>'}
      <div class="pins-node-buttons"><button data-act="place" ${lab.graph ? '' : 'disabled title="Open or create a project first"'}>Place on the schematic</button>
        <button data-act="edit">Edit the board</button></div>
    </div>`;
}
async function applied(done) {
  if (done.parts) { lab.parts = done.parts; document.dispatchEvent(new CustomEvent('parts-changed')); }
  link = done;
  showLink();
  if (!done.parts) return [];
  await boardChanged(done.board);
  return refreshPlaced([done.board], done.part);
}
async function toLab({ project, document: drawing, part, place: onSheet }) {
  try {
    const done = await api('pins/board', { path: project || '', document: drawing, part: part || '' });
    const updated = await applied(done);
    if (!project) await openPlan({ project: done.plan, tab: 'board-editor' });          // it has a file now: in step from here
    // it goes to the schematic, unless it is there already (then it was brought up to date there) or only the library is meant
    if (onSheet !== 'library' && !done.screen && lab.graph && !lab.graph.nodes.some((n) => n.spec?.options?.board === done.board)) { showWorkspace('design'); return await place(done.part); }
    if (done.screen) return await openDisplay(done.screen.folder, { board: done.board });
    toast(`${done.name} is ${done.made ? 'a board of the Lab now, under Dev boards' : 'up to date in the Lab'}${updated.length ? `; ${updated.join(', ')} on the schematic updated` : ''}`);
  } catch (error) { toast(error.message, true); }
}
async function planSaved(path) {
  try {
    const done = await api('pins/sync', { path });
    if (done.linked) await applied(done); else if (link && link.plan !== path) { link = null; showLink(); }
  } catch (error) { toast(`The Lab's board could not follow: ${error.message}`, true); }
  await compare();
  if ($('pins-keep').checked) await follow();
}

// A chip of the schematic that is no board: its bindings and its plan keep each other up to date when that is ticked.
const KEEP = 'embeddyn-pins-keep';
let following = false;
async function follow() {
  if (following || !lab.graph) return;
  following = true;
  try {
    for (const item of linked.nodes.filter((n) => n.planned && n.rows?.length)) {
      const moved = item.rows.filter((r) => r.movable), open_ = item.rows.some((r) => r.state === 'open');
      for (const row of moved) await takeOver(item, row, true);
      if (open_) await writePlan(item, {}, true);
    }
  } finally { following = false; }
}

async function openPlan(what) {
  if (!status?.running) await start();
  if (!status?.running) return;
  const frame = $('pins-frame');
  if (frame.dataset.ready === status.url) frame.contentWindow.postMessage({ type: 'embeddyn:open-plan', ...what }, new URL(status.url).origin);
  else waiting = what;
}

function keepPlan(node, saved) {
  const meta = ((lab.graph.extra ||= {}).metadata ||= {}), all = (meta.pins ||= {});
  if (JSON.stringify(all[node]) === JSON.stringify(saved)) return;
  all[node] = saved;
  markDirty();
}

async function writePlan(item, more = {}, quiet = false) {
  try {
    const made = await api('pins/plan', { graph: lab.graph, node: item.node, package: item.package, ...more });
    keepPlan(item.node, made.saved);
    if (made.added.length || !quiet) toast(made.added.length ? `${made.added.join(', ')} added to the plan` : 'The plan already has what can be added');
    if (!quiet) await openPlan({ project: made.path });
  } catch (error) { toast(error.message, true); }
  await compare();
}

async function takeOver(item, row, quiet = false) {
  try {
    const now = await api('pins/moved', { graph: lab.graph, node: item.node, signal: row.signal });
    const node = lab.graph.nodes.find((n) => n.id === item.node);
    const entry = node.spec.options.inline_bindings.find((b) => b.signal === row.signal);
    const end = entry.endpoint || entry.target || entry.source || entry;
    end.object = now.object;
    end.pin = now.pin;
    markDirty();
    await refreshPorts(node);
    toast(`${quiet ? `${item.label}: ` : ''}${row.name} is on ${row.plan} in the schematic too. The firmware must use that pin as well.`);
  } catch (error) { toast(error.message, true); }
  await compare();
}

async function compare() {
  if (!lab.graph) { $('pins-match').innerHTML = '<div class="bd-empty">Open a project to see its chips.</div>'; return; }
  try { await linkedNodes(); } catch (error) { $('pins-match').innerHTML = `<div class="bd-empty">${esc(error.message)}</div>`; return; }
  const host = $('pins-match'), chips = linked.nodes.filter((n) => n.signals);
  if (!chips.length) {
    host.innerHTML = '<div class="bd-empty">No chip with pin signals in the open project. Add a dev board in Design, or a firmware instance with GPIO bindings.</div>';
    return;
  }
  host.innerHTML = chips.map((n) => {
    const count = (s) => n.rows.filter((r) => r.state === s).length;
    const options = [...new Set([n.package, ...n.packages].filter(Boolean))];
    return `<div class="pins-node" data-node="${esc(n.node)}">
      <div class="pins-node-head"><b>${esc(n.label)}</b> <span class="small">${esc(n.mcu)}</span></div>
      ${!linked.running ? `<div class="small">${n.signals} pin signals. Start the configurator to compare them with its data.</div>` : `
      <label class="small">Package ${options.length ? `<select data-act="package">${options.map((p) => `<option${p === n.package ? ' selected' : ''}>${esc(p)}</option>`).join('')}</select>`
        : '<span>none for this chip: make one from its data sheet (Package manager)</span>'}</label>
      ${n.problem ? `<div class="small danger-text">${esc(n.problem)}</div>` : ''}
      ${n.rows.length ? `<table class="pins-rows"><thead><tr><th>Signal</th><th>Schematic</th><th>Plan</th><th></th></tr></thead><tbody>${n.rows.map((r, i) => `
        <tr data-row="${i}" class="st-${r.state}" title="${esc(r.signal)}: ${esc(STATES[r.state][1])}${r.other ? ` (${esc(r.other)})` : ''}${r.wanted && r.state === 'function' ? ` (${esc(r.function)} instead of ${esc(r.wanted)})` : ''}">
          <td>${esc(r.name)}</td><td>${r.schematic.length === 1 ? esc(r.schematic[0]) : r.schematic.length ? `${r.schematic.length} fit` : '–'}</td>
          <td>${esc(r.plan || '–')}</td><td>${r.state === 'choose' ? `<select data-act="pick"><option value="">pick a pin</option>${r.choices.map((c) => `<option>${esc(c)}</option>`).join('')}</select>`
            : r.movable ? '<button class="link" data-act="take" title="Bind the signal to the plan\'s pin on the schematic">use in schematic</button>' : esc(STATES[r.state][0])}</td></tr>`).join('')}</tbody></table>
        <div class="pins-node-buttons">
          ${n.planned ? '<button data-act="open" title="Open this chip\'s plan in the configurator">Open the plan</button>' : ''}
          ${!n.planned || count('open') ? `<button data-act="write" class="${n.planned ? '' : 'primary'}" title="${esc(n.plan)}">${n.planned ? `Add ${count('open')} to the plan` : 'Make a pin plan'}</button>` : ''}
          <button data-act="node" title="Show it on the schematic">Schematic</button></div>` : ''}`}
    </div>`;
  }).join('');
}

function onChips(event) {
  const box = event.target.closest('.pins-node'), item = linked.nodes.find((n) => n.node === box?.dataset.node);
  if (!item) return;
  const act = event.target.dataset.act, row = item.rows[event.target.closest('[data-row]')?.dataset.row];
  if (event.type === 'change') {
    if (act === 'pick' && event.target.value) writePlan(item, { picks: { [row.name]: event.target.value } });
    if (act === 'package') {
      if (item.planned) { toast('The plan is for the other package: remove or rename its file first', true); compare(); return; }
      keepPlan(item.node, { package: event.target.value, plan: '' });
      compare();
    }
    return;
  }
  if (act === 'open') openPlan({ project: item.plan });
  else if (act === 'write') writePlan(item);
  else if (act === 'take') takeOver(item, row);
  else if (act === 'node') document.dispatchEvent(new CustomEvent('harness:open', { detail: { app: 'embeddyn', ws: 'design', node: item.node } }));
  else if (!act && row?.number && item.planned) openPlan({ project: item.plan, pin: row.number });
}

// the configurator says when it is there, and when it has opened or saved a plan
window.addEventListener('message', (event) => {
  const frame = $('pins-frame');
  if (!/^pinconfig:/.test(event.data?.type || '') || event.source !== frame.contentWindow || !status?.url || event.origin !== new URL(status.url).origin) return;
  if (event.data.type === 'pinconfig:ready') {
    frame.dataset.ready = status.url;
    if (waiting) { const what = waiting; waiting = null; openPlan(what); }
  }
  const { project } = event.data;
  if (['pinconfig:saved', 'pinconfig:opened'].includes(event.data.type)) linking = linking.then(() => planSaved(project));
  if (event.data.type === 'pinconfig:to-lab') linking = linking.then(() => toLab(event.data));
});

// --- emulation setup of a firmware project (embeddyn/mechatronics/emusetup.py) ---------------------------------
const EMU_KEY = 'embeddyn-emu-setup';

function emuFill() {
  const select = $('emu-board');
  if (!select.options.length) {
    const boards = (lab.parts || []).filter((p) => p.category === 'Dev boards');
    select.innerHTML = boards.map((p) => `<option value="${esc(p.id.replace(/^devboard_/, ''))}">${esc(p.name)}</option>`).join('');
    const saved = JSON.parse(localStorage.getItem(EMU_KEY) || '{}');
    for (const key of ['board', 'project', 'elf', 'pinout']) if (saved[key]) $(`emu-${key}`).value = saved[key];
    $('emu-open').disabled = !saved.project;
  }
}

async function emuSetup() {
  const body = { board: $('emu-board').value, project: $('emu-project').value.trim(), elf: $('emu-elf').value.trim(),
    pinout: $('emu-pinout').value.trim(), force: $('emu-force').checked };
  if (!body.project || !body.elf) return toast('Give the project folder and the firmware ELF', true);
  localStorage.setItem(EMU_KEY, JSON.stringify(body));
  try {
    const r = await api('emusetup', body);
    $('emu-report').textContent = [...r.written.map((f) => `wrote ${f}`), ...r.kept.map((f) => `kept  ${f}`),
      ...r.notes.map((n) => `note: ${n}`), '', 'Debug: open the folder in VS Code, F5.', 'Lab: Open lab.yaml.'].join('\n');
    $('emu-open').disabled = false;
    toast(`Emulation set up in ${r.project}`);
  } catch (error) { toast(error.message, true); $('emu-report').textContent = error.message; }
}

function emuOpenLab() {
  const project = $('emu-project').value.trim().replace(/\/+$/, '');
  const input = document.getElementById('open-path');
  input.value = `${project}/lab.yaml`;
  document.getElementById('btn-open-path').click();
  document.querySelector('#activity [data-ws="design"]')?.click();
}

function init() {
  $('pins-start').onclick = start;
  $('pins-stop').onclick = stop;
  $('pins-check').onclick = () => refresh(true);
  $('pins-reload').onclick = () => { const f = $('pins-frame'); if (f.dataset.src) { f.dataset.ready = ''; f.src = themed(f.dataset.src); } };
  $('pins-open').onclick = () => status?.url && window.open(themed(status.url), '_blank', 'noopener');
  $('pins-compare').onclick = compare;
  for (const type of ['click', 'change']) $('pins-match').addEventListener(type, onChips);
  $('pins-board').addEventListener('click', async (event) => {
    const act = event.target.dataset.act;
    if (act === 'edit') await openBoardEditor(link.board);
    if (act === 'place') { showWorkspace('design'); await place(link.part); }
  });
  $('pins-keep').checked = localStorage.getItem(KEEP) === '1';
  $('pins-keep').onchange = (event) => { localStorage.setItem(KEEP, event.target.checked ? '1' : '0'); if (event.target.checked) compare().then(follow); };
  let soon = 0;
  on('graph-changed', () => {
    if (!$('pins-keep').checked || !status?.running || following) return;
    clearTimeout(soon);
    soon = setTimeout(() => { linking = linking.then(compare).then(follow); }, 1200);
  });
  showLink();
  on('graph-loaded', () => { showLink(); if ($('ws-pins').classList.contains('active')) compare(); });
  $('emu-run').onclick = emuSetup;
  $('emu-open').onclick = emuOpenLab;
  for (const type of ['mousedown', 'focus']) $('emu-board').addEventListener(type, emuFill);   // parts may load after Pins opened
  document.addEventListener('workspace', (e) => { if (e.detail === 'pins') { emuFill(); refresh(); } });
  autoStart('pins', { status: () => status, busy: () => busy, start: () => start(), refresh });
  if ($('ws-pins').classList.contains('active')) { emuFill(); refresh(); }     // restored as the last workspace before this loaded
}

init();
