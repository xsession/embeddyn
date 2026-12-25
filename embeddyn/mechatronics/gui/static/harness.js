// embeddyn Lab: the Harness workspace. RouteCore (externals/route_core: a wiring-harness editor) runs as a child
// process of the Lab (gui/harness.py) and shows here in a frame. "Harness from the schematic" turns the open Lab
// project into a RouteCore project.
//
// RouteCore also keeps the parts store and the BOM (its /api/parts and /api/bom, through the Lab's /api/harness/...):
// the side panel's Cables tab picks the cables between boards (metadata.harness.cables) and the real plug, crimp contact, wire and length for each board connector
// (saved in the project: metadata.harness.connectors), and its BOM tab shows the project's parts with the harness's.
// Links: a BOM row or a RouteCore component links back to the Lab (openLabLink), and the Lab links into RouteCore
// (selectInHarness) - both ways without copies of the data.
import { askSure } from './browse.js';
import { api, emit, markDirty, on, state, themed, toast } from './store.js';
import { autoStart, following, setupNote, setupText, startable, userStopped } from './setup.js';
import { showWorkspace } from './studio.js';

const $ = (id) => document.getElementById(id);
const esc = (v) => String(v ?? '').replace(/[&<>'"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', "'": '&#39;', '"': '&quot;' })[c]);
let status = null;
let busy = false;
let side = false;           // the side panel shown while RouteCore runs
let tab = 'setup';          // setup | connectors | joints | bom
let joints = null;          // the cables of the machines, and what was changed on them on the bench (cablehand.py)
const alike = new Set();    // the cables whose change is for all of their row
let plan = null;            // the open project's board connectors (harness.py plan)
let bom = null;             // the open project's BOM (harness.py bom)
let bomQuery = '';
let focus = '';             // a connector a link asked for: "node/J1"
let pendingSelect = '';     // a RouteCore entity to select once the frame has loaded: "component:P1"

function render() {
  const s = status;
  if (!s) return;
  const blocked = !startable(s);
  const pill = $('harness-state');
  pill.textContent = setupText(s) || (busy ? 'starting…' : s.running ? 'running' : blocked ? 'setup needed' : !s.available || s.missing.length ? 'not set up yet' : 'stopped');
  pill.className = `pill ${s.running ? 'ok' : blocked ? 'err' : ''}`;
  $('harness-version').textContent = s.version ? `v${s.version}` : '';
  $('harness-project').textContent = s.running && s.project ? `· ${s.project}` : '';
  $('harness-start').disabled = busy || s.running || blocked;
  $('harness-stop').disabled = busy || !s.running;
  $('harness-reload').disabled = !s.running;
  $('harness-open').disabled = !s.running;
  $('harness-export').disabled = busy || blocked;
  const frame = $('harness-frame');
  if (s.running && frame.dataset.src !== s.url) {
    frame.dataset.src = s.url;
    frame.src = themed(withSelect(s.url));
  }
  if (!s.running && frame.dataset.src) {
    frame.dataset.src = '';
    frame.src = 'about:blank';
  }
  $('harness-empty').classList.toggle('hidden', s.running);
  document.querySelector('.harness-body').classList.toggle('wide', s.running && !side);
  document.querySelector('.harness-body').classList.toggle('wider', tab !== 'setup');
  $('harness-side').classList.toggle('active', side || !s.running);
  for (const button of document.querySelectorAll('#harness-tabs [data-tab]')) button.classList.toggle('active', button.dataset.tab === tab);
  $('harness-setup-pane').classList.toggle('hidden', tab !== 'setup');
  $('harness-connectors').classList.toggle('hidden', tab !== 'connectors');
  $('harness-bom').classList.toggle('hidden', tab !== 'bom');
  $('harness-joints').classList.toggle('hidden', tab !== 'joints');
  $('harness-setup').innerHTML = `
    <table class="kv">
      <tr><td>Source</td><td><code>${esc(s.path || 'not found')}</code></td></tr>
      <tr><td>Node</td><td>${s.node ? `<code>${esc(s.node)}</code>` : '<span class="danger-text">not found</span>'}</td></tr>
      <tr><td>Build</td><td>${s.missing.length ? `<span class="danger-text">missing ${esc(s.missing.join(', '))}</span>` : 'complete'}</td></tr>
      <tr><td>Data</td><td><code>${esc(s.data)}</code></td></tr>
      ${s.running ? `<tr><td>Address</td><td><code>${esc(s.url)}</code></td></tr>` : ''}
    </table>
    ${setupNote(s, { toolchain: 'Node 22.5 or newer', manual: s.build })}`;
  $('harness-log').textContent = (s.log || []).join('\n');
  if (tab === 'connectors') renderConnectors();
  if (tab === 'bom') renderBom();
  if (tab === 'joints') renderJoints();
}

const withSelect = (url) => (pendingSelect ? `${url}${url.includes('?') ? '&' : '?'}select=${encodeURIComponent(pendingSelect)}` : url);

async function refresh(full = false) {
  try {
    status = await api(`harness${full ? '?refresh=1' : ''}`);
  } catch (error) {
    toast(`Harness: ${error.message}`, true);
  }
  render();
}

async function run(action, done) {
  busy = true;
  if (action === 'stop') userStopped('harness');
  if (action === 'start') userStopped('harness', false);
  render();
  // a start may first set the tool up, for minutes: the step and the output are shown as they go
  const followed = action === 'start' ? following('harness', (now) => { if (busy) { status = now; render(); } }) : () => {};
  try {
    status = await api(`harness/${action}`, {});
    if (done) toast(done);
  } catch (error) {
    toast(error.message, true);
    await refresh(true);
  }
  followed();
  busy = false;
  render();
}

// the open Lab project becomes a RouteCore project and opens in the frame
async function fromSchematic() {
  if (!state.graph) return;
  busy = true;
  render();
  $('harness-state').textContent = 'importing…';
  try {
    let result = await api('harness/export', { graph: state.graph });
    if (result.exists) {
      if (!await askSure(`${result.message}\n\nReplace it? The harness work in that project (routes, lengths, parts) is lost. Boards stay where they are on the 3D bench; a machine's cables come back as the machine has them, so first take your changes into it (the Machine tab).`)) result = null;
      else result = await api('harness/export', { graph: state.graph, replace: true });
    }
    if (result) {
      status = result;
      const frame = $('harness-frame');
      frame.dataset.src = '';                        // show the new project even when the address is the same
      toast(`Harness project: ${result.components} components, ${result.wires} wires`
        + (result.cables ? `, ${result.cables} cable${result.cables === 1 ? '' : 's'} between boards` : '')
        + (result.plugs ? `, ${result.plugs} plug${result.plugs === 1 ? '' : 's'} on board connectors` : '')
        + (result.warnings.length ? ` (${result.warnings.length} skipped, see the Lab console)` : ''));
      for (const line of result.warnings) console.warn(`harness: ${line}`);
      bom = null;
      plan = null;                                   // the cables have lengths now
      if (tab === 'bom') loadBom();
      if (tab === 'connectors') loadPlan();
      joints = null;
      if (tab === 'joints') pendingSelect = 'bench';
    }
  } catch (error) {
    toast(error.message, true);
    await refresh(true);
  }
  busy = false;
  render();
}

// -- Connectors: the plug, contact, wire and length for each board connector --------------------------------------

const picks = () => {
  const meta = ((state.graph.extra ||= {}).metadata ||= {});
  return ((meta.harness ||= {}).connectors ||= {});
};

const cablePicks = () => {
  picks();
  return (state.graph.extra.metadata.harness.cables ||= {});
};

async function loadPlan() {
  if (!state.graph) return;
  $('harness-connectors-body').innerHTML = '<p class="note">Reading the board connectors and RouteCore\'s catalogue…</p>';
  try {
    plan = await api('harness/plan', { graph: state.graph });
    status = await api('harness');
  } catch (error) {
    plan = null;
    $('harness-connectors-body').innerHTML = `<p class="note danger-text">${esc(error.message)}</p>`;
    return;
  }
  render();
}

function partLabel(p) {
  return p ? `${p.mpn}${p.manufacturer ? ` (${p.manufacturer})` : ''}` : '';
}

function renderConnectors() {
  const root = $('harness-connectors-body');
  if (!state.graph) { root.innerHTML = '<p class="note">Open a project first.</p>'; return; }
  if (!plan) { if (!root.textContent.trim()) loadPlan(); return; }
  const cables = cablesHtml();
  if (!plan.connectors.length) {
    root.innerHTML = `${cables}<p class="note">No board in this project lists connectors. Add them to your board's <code>board.yaml</code>
      (<code>connectors: - {id: J1, label: CAN, mpn: B4B-PH-K-S, manufacturer: JST, pins: {1: 3V3, 2: CANH, 3: CANL, 4: GND}}</code>,
      with a header of the catalogue as <code>mpn</code>); then the harness gets a real plug for each.</p>`;
    return;
  }
  root.innerHTML = cables + plan.connectors.map((c) => {
    const pick = c.pick || {};
    const mate = c.mates.find((m) => m.mpn === pick.mate) || c.mates[0];
    const option = (list, chosen, blank) => `${blank ? `<option value="">${esc(blank)}</option>` : ''}${list.map((p) =>
      `<option value="${esc(p.mpn)}"${p.mpn === chosen ? ' selected' : ''}>${esc(partLabel(p))} – ${esc(p.description || p.name || '')}</option>`).join('')}`;
    const header = c.header;
    return `<div class="harness-conn${focus === c.key ? ' focus' : ''}" data-key="${esc(c.key)}">
      <div class="harness-conn-head"><b>${esc(c.node)} · ${esc(c.id)}</b> <span class="small">${esc(c.label)}</span>
        <span class="spacer"></span>
        <button class="link" data-act="plug" title="Show its plug in the harness (RouteCore)">harness ⇢</button>
        <button class="link" data-act="node" title="Show the board on the schematic">schematic ⇢</button>
        <button class="link" data-act="board" title="Open the board in the board editor">board ⇢</button></div>
      <table class="kv">
        <tr><td>On the board</td><td>${header ? `<code title="${esc(header.description)}">${esc(partLabel(header))}</code>
          ${header.datasheet ? `<a href="${esc(header.datasheet)}" target="_blank" rel="noopener noreferrer">datasheet</a>` : ''}
          <span class="small">${esc(header.specs?.family || '')}${header.specs?.pitchMm ? `, ${header.specs.pitchMm} mm` : ''}, ${esc(String(header.specs?.pins || ''))} pins${c.fitted ? '. An equivalent: the board may carry another maker\'s part' : ''}</span>`
          : `<code>${esc(c.mpn || '—')}</code> <span class="danger-text">not in the catalogue</span>`}</td></tr>
        <tr><td>Plug</td><td><select data-field="mate">${option(c.mates, mate?.mpn, c.mates.length ? '' : 'nothing mates in the catalogue')}</select></td></tr>
        <tr><td>Contact</td><td><select data-field="contact">${option(c.contacts, pick.contact || c.contacts[0]?.mpn, c.contacts.length ? '' : 'none (screw or no crimp)')}</select></td></tr>
        <tr><td>Wire</td><td><select data-field="wire">${option(c.wires, pick.wire, 'not chosen')}</select></td></tr>
        <tr><td>Length</td><td><input data-field="length_mm" type="number" min="0" step="10" value="${esc(pick.length_mm ?? '')}" placeholder="mm, per wire"> mm</td></tr>
      </table>
      <table class="harness-loads"><thead><tr><th>Pin</th><th>Signal</th><th title="The highest lasting current in this wire">Current (A)</th><th>Voltage (V)</th><th title="The fuse or current limit that protects this wire">Fuse (A)</th></tr></thead>
      <tbody>${c.pins.map((p) => `<tr><td>${esc(p.pin)}</td><td>${esc(p.signal)}${p.port ? '' : ' <span class="small">(net)</span>'}</td>${['current_a', 'voltage_v', 'fuse_a'].map((name) => {
        const mine = pick.loads?.[p.pin]?.[name], other = mine === undefined ? p[name] : undefined;
        const from = { board: 'from the board file', name: "from the supply's name" }[p.load_from?.[name]];
        return `<td><input data-load="${name}" data-pin="${esc(p.pin)}" type="number" min="0" step="any" value="${esc(mine ?? '')}" placeholder="${other ? esc(String(other)) : 'no data'}"${other && from ? ` title="${esc(from)}"` : ''}></td>`;
      }).join('')}</tr>`).join('')}</tbody></table></div>`;
  }).join('') + `<p class="note">Choices are saved in the project (save it). <b>Harness from the schematic</b> puts the plugs
    with these parts into the harness; the BOM tab adds them up. RouteCore's rules check wire size, voltage drop, contacts and fuses
    from the currents: a wire without one is listed as not checked.</p>`;
  if (focus) root.querySelector('.harness-conn.focus')?.scrollIntoView({ block: 'nearest' });
}

/** The cables between boards that share a CAN bus or a serial line (boardcables.py): type and length of each. */
function cablesHtml() {
  if (!plan.cables?.length) return '';
  const where = (end) => `${esc(end.node)} <span class="small">${esc(end.connector ? `${end.connector}, ${end.port}` : end.port)}</span>`;
  const what = { can: 'CAN', serial: 'serial', rs485: 'RS-485' };
  const said = new Set();                                    // a note is about the whole bus: once is enough
  return `<div class="bd-group">Cables between boards</div>${plan.cables.map((c) => {
    const type = plan.types[c.type];
    const short = type && type.cores < c.conductors.length;
    const notes = c.notes.filter((n) => !said.has(c.topic + n) && said.add(c.topic + n));
    return `<div class="harness-conn" data-cable="${esc(c.key)}">
      <div class="harness-conn-head"><b>${esc(c.tag)}</b> <span class="small">${what[c.kind]} · ${esc(c.topic)}</span><span class="spacer"></span>
        <button class="link" data-act="cable" title="Show it in the harness (RouteCore)">harness ⇢</button></div>
      <table class="kv">
        <tr><td>Between</td><td>${where(c.ends[0])} ↔ ${where(c.ends[1])}</td></tr>
        <tr><td>Wires</td><td>${c.conductors.map((w) => esc(w.from === w.to ? w.from : `${w.from} → ${w.to}`).replace('RX → TX', 'RX ← TX')).join(', ')}</td></tr>
        <tr><td>Cable</td><td><select data-field="type" aria-label="Cable type of ${esc(c.tag)}"><option value="none"${type ? '' : ' selected'}>separate wires</option>${c.types.map((id) =>
          `<option value="${esc(id)}"${id === c.type ? ' selected' : ''}>${esc(plan.types[id].name)}</option>`).join('')}</select>
          ${c.missing ? `<span class="danger-text">${esc(c.missing)} is no longer in RouteCore's library</span>` : ''}
          ${short ? `<span class="small">It has ${type.cores} core${type.cores === 1 ? '' : 's'} for ${c.conductors.length} wires: ${esc(c.conductors.slice(type.cores).map((w) => w.from).join(', '))} runs beside it.</span>` : ''}</td></tr>
        <tr><td>Length</td><td><input data-field="length_mm" type="number" min="0" step="10" value="${esc(c.pick.length_mm ?? '')}" placeholder="${c.harness ? esc(String(c.harness.length_mm)) : 'mm'}" aria-label="Length of ${esc(c.tag)} in mm"> mm
          ${c.harness && c.harness.length_mm !== c.pick.length_mm ? `<div class="small">${c.harness.estimated ? `About ${esc(c.harness.length_mm)} mm, from the boards on RouteCore's 3D bench. Move them there to their real places.`
            : `${esc(c.harness.length_mm)} mm in the harness. <button class="link" data-act="keep-length" title="Save this length in the Lab project">Keep it in the project</button>`}</div>` : ''}</td></tr>
      </table>${notes.map((n) => `<p class="small">${esc(n)}</p>`).join('')}</div>`;
  }).join('')}<div class="bd-group">Connectors</div>`;
}

function onCableInput(cable, field, value) {
  const all = cablePicks(), pick = { ...(all[cable.key] || {}) };
  if (field === 'length_mm') { if (Number(value) > 0) pick.length_mm = Number(value); else delete pick.length_mm; } else pick.type = value;
  all[cable.key] = pick;
  cable.pick = pick;
  if (field === 'type') { cable.type = value; cable.missing = ''; }
  markDirty();
  if (field === 'type') loadPlan();                          // a flat cable joins other pins than separate wires
}

function onConnectorsInput(event) {
  const cable = plan?.cables?.find((c) => c.key === event.target.closest('[data-cable]')?.dataset.cable);
  if (cable) { if (event.target.dataset.field) onCableInput(cable, event.target.dataset.field, event.target.value); return; }
  const box = event.target.closest('.harness-conn');
  const { field, load, pin } = event.target.dataset;
  if (!box || !(field || load)) return;
  const key = box.dataset.key;
  const all = picks();
  const pick = { ...(all[key] || {}) };
  const value = event.target.value;
  if (load) {
    const loads = { ...(pick.loads || {}) }, mine = { ...(loads[pin] || {}) };
    if (Number(value) > 0) mine[load] = Number(value); else delete mine[load];
    if (Object.keys(mine).length) loads[pin] = mine; else delete loads[pin];
    pick.loads = Object.keys(loads).length ? loads : undefined;
  } else if (field === 'length_mm') pick.length_mm = value === '' ? undefined : Number(value);
  else pick[field] = value || undefined;
  if (field === 'mate') delete pick.contact;           // another plug takes its own contacts
  all[key] = Object.fromEntries(Object.entries(pick).filter(([, v]) => v !== undefined && v !== ''));
  for (const c of plan?.connectors || []) if (c.key === key) c.pick = all[key];
  markDirty();
  if (field === 'mate') { plan = null; loadPlan(); }
}

function onConnectorsClick(event) {
  const act = event.target.closest('[data-act]')?.dataset.act;
  if (act === 'keep-length') {
    const cable = plan?.cables?.find((c) => c.key === event.target.closest('[data-cable]').dataset.cable);
    if (cable?.harness) { onCableInput(cable, 'length_mm', cable.harness.length_mm); renderConnectors(); }
    return;
  }
  if (act === 'cable') {
    const cable = plan?.cables?.find((c) => c.key === event.target.closest('[data-cable]').dataset.cable);
    if (cable) selectInHarness(`wire:${cable.tag}_1`);
    return;
  }
  const key = event.target.closest('.harness-conn')?.dataset.key;
  const c = plan?.connectors.find((x) => x.key === key);
  if (!act || !c) return;
  if (act === 'plug') selectInHarness(`component:P_${c.node}_${c.id}`.replace(/[^\w.:+\-[\]]+/g, '_'));
  if (act === 'node') openLabLink({ app: 'embeddyn', ws: 'design', node: c.node });
  if (act === 'board') openLabLink({ app: 'embeddyn', board: c.board });
}

// -- Machine: the cables over the joints, changed by hand on RouteCore's bench ---------------------------------------

let looking = false;
/** Asks what is different on the bench. While the tab is open this goes on by itself, and answers at once when nothing changed. */
async function lookAtJoints() {
  if (looking || busy || !state.graph) return;
  looking = true;
  try {
    const found = await api('harness/joints', { graph: state.graph, known: joints?.open ? joints.stamp : '' });
    if (!found.same) { joints = found; renderJoints(); }
  } catch (error) {
    joints = { error: error.message, machines: [], cables: [] };
    renderJoints();
  }
  looking = false;
}
const lasts = (h) => (h === null || h === undefined ? '' : h >= 1e6 ? 'lasts' : h >= 48 ? `about ${Number((h / 24).toPrecision(2)).toLocaleString('en')} days of work` : `about ${Number(h.toPrecision(2))} h of work`);
const VERDICT = { good: ['lasts', 'ok'], rule: ['bent more than usual', 'warn'], tight: ['bent too much', 'bad'], short: ['too short', 'bad'], still: ['no joint', ''] };
const verdict = (j) => { const [text, level] = VERDICT[j.state]; return `<b class="joint-${level}">${text}</b>${j.state === 'short' || j.state === 'still' ? '' : ` <span class="small">${esc(lasts(j.hours))}</span>`}`; };

function renderJoints() {
  const root = $('harness-joints-body');
  if (!state.graph) { root.innerHTML = '<p class="note">Open a project first.</p>'; return; }
  if (!joints) { root.innerHTML = '<p class="note">Looking…</p>'; lookAtJoints(); return; }
  if (joints.error) { root.innerHTML = `<p class="note danger-text">${esc(joints.error)}</p>`; return; }
  if (!joints.machines.length) { root.innerHTML = '<p class="note">No machine with cables over its joints is on the schematic. Add one: a Mechanism, or the system <b>Servo cat with cables</b>.</p>'; return; }
  if (!joints.open) {
    root.innerHTML = `<p class="note">Press <b>Harness from the schematic</b>: ${esc(joints.machines.join(', '))} then stands on RouteCore's 3-D bench in its links, with every cable on it.</p>
      <div class="button-row"><button data-act="export" class="primary">Put the machine on the bench</button></div>`;
    return;
  }
  const changed = joints.cables.filter((c) => c.changes.length), ready = changed.filter((c) => c.then), rest = joints.cables.filter((c) => !c.changes.length);
  const list = (c) => `<div class="harness-conn${c.changes.length ? ' focus' : ''}" data-joint="${esc(c.key)}">
    <div class="harness-conn-head"><b>${esc(c.name)}</b> <span class="small">${esc(c.feeds ? `feeds ${c.feeds}` : c.end)}</span><span class="spacer"></span><button class="link" data-act="show" title="Show it on RouteCore's 3-D bench">bench ⇢</button></div>
    ${c.changes.length ? `<div class="small">By hand: ${esc(c.changes.join(', '))}</div>` : ''}${c.notes.map((n) => `<div class="small">${esc(n)}</div>`).join('')}
    ${c.error ? `<div class="danger-text">${esc(c.error)}</div>` : ''}
    <div>${c.changes.length ? 'Now: ' : ''}${c.length} mm, ${c.clips} clip${c.clips === 1 ? '' : 's'}, ${verdict(c.now)}</div>
    ${!c.changes.length && c.now.said ? `<div class="small">${esc(c.now.said)}</div>` : ''}
    ${c.then ? `<div>Then: ${c.then.length} mm, ${verdict(c.then)}</div>${c.then.said ? `<div class="small">${esc(c.then.said)}</div>` : ''}${c.then.good && ['short', 'tight'].includes(c.then.state) ? `<div class="small">${c.then.good} mm in all would last there.</div>` : ''}
      ${c.others ? `<label><input type="checkbox" data-alike${alike.has(c.key) ? ' checked' : ''}> move the ${c.others} other${c.others === 1 ? '' : 's'} like it by as much, mirrored</label>` : ''}
      <div class="button-row"><button data-act="take" title="Write it into the machine: its cable, its life and its 3-D picture">Take into the machine</button></div>` : ''}</div>`;
  root.innerHTML = `${changed.length ? `<p class="note">${changed.length} cable${changed.length === 1 ? ' was' : 's were'} changed by hand on the bench.</p>${ready.length > 1 ? '<div class="button-row"><button data-act="take-all" class="primary">Take all into the machine</button></div>' : ''}`
    : '<p class="note">On the <button class="link" data-act="bench">3-D bench</button>: drag a clip, or an end, over the parts; double-click a cable to hold it at one more place; Del takes a clip away; type another length on the right. What it means for the cable shows here.</p>'}${changed.map(list).join('')}
    ${rest.length ? `<details${changed.length ? '' : ' open'}><summary class="bd-group">As in the machine (${rest.length})</summary>${rest.map(list).join('')}</details>` : ''}`;
}

async function takeJoints(keys) {
  if (busy) return;
  busy = true;
  render();
  try {
    const done = await api('harness/joints/take', { graph: state.graph, cables: keys, alike: keys.filter((k) => alike.has(k)) });
    if (done.parts) { state.parts = done.parts; document.dispatchEvent(new CustomEvent('parts-changed')); }
    if (done.taken.length) {
      for (const node of done.graph.nodes) if (node.settings?.model) { const mine = state.graph.nodes.find((n) => n.id === node.id); if (mine) mine.settings.model = node.settings.model; }
      markDirty();
      emit('graph-changed');
      toast(`${done.taken.length} cable${done.taken.length === 1 ? '' : 's'} taken into the machine${done.notes.length ? `. ${done.notes.join('. ')}` : ''}`);
      pendingSelect = `bench:${joints.cables.find((c) => c.key === keys[0])?.bench || ''}`;
      $('harness-frame').dataset.src = '';              // the bench as the machine has it now
      keys.forEach((k) => alike.delete(k));
    } else toast('Nothing is different from the machine');
    joints = null;
  } catch (error) { toast(error.message, true); }
  busy = false;
  render();
}

function onJointsClick(event) {
  const act = event.target.closest('[data-act]')?.dataset.act, key = event.target.closest('[data-joint]')?.dataset.joint, cable = joints?.cables?.find((c) => c.key === key);
  if (event.target.dataset.alike !== undefined && key) { if (event.target.checked) alike.add(key); else alike.delete(key); return; }
  if (act === 'export') fromSchematic();
  if (act === 'bench') selectInHarness('bench');
  if (act === 'show' && cable) selectInHarness(`bench:${cable.bench}`);
  if (act === 'take' && cable) takeJoints([key]);
  if (act === 'take-all') takeJoints(joints.cables.filter((c) => c.then).map((c) => c.key));
}

// -- BOM: the project's parts and the harness's, from RouteCore's store --------------------------------------------

async function loadBom() {
  if (!state.graph) return;
  $('harness-bom-body').innerHTML = '<p class="note">Sending the project\'s parts to RouteCore and reading the BOM…</p>';
  try {
    bom = await api('harness/bom', { graph: state.graph });
    status = await api('harness');
  } catch (error) {
    bom = null;
    $('harness-bom-body').innerHTML = `<p class="note danger-text">${esc(error.message)}</p>`;
    return;
  }
  render();
}

function renderBom() {
  const root = $('harness-bom-body');
  if (!state.graph) { root.innerHTML = '<p class="note">Open a project first.</p>'; return; }
  if (!bom) { if (!root.textContent.trim()) loadBom(); return; }
  const words = bomQuery.toLowerCase().split(/\s+/).filter(Boolean);
  const rows = bom.rows.filter((r) => !words.length || words.every((w) => [r.refs.join(' '), r.part?.mpn, r.part?.name, r.part?.manufacturer,
    r.part?.description, r.part?.package, r.part?.kind, r.origins.join(' ')].join(' ').toLowerCase().includes(w)));
  const links = (r) => r.links.slice(0, 6).map((l, i) => `<button class="link" data-row="${r.item}" data-link="${i}" title="${esc(linkTitle(l))}">${esc(l.label)}</button>`).join(' ');
  root.innerHTML = `
    <div class="small">${esc(bom.assembly)} · ${bom.rows.length} parts, ${bom.lines.length} lines
      ${bom.harness ? '· with the harness' : `· <span title="Make the harness from the schematic, or open this project's harness in RouteCore">no harness lines yet</span>`}</div>
    <table class="harness-bom-table"><thead><tr><th>#</th><th>Qty</th><th>Part</th><th>Description</th><th>Refs</th><th>Links</th></tr></thead><tbody>
    ${rows.map((r) => `<tr class="kind-${esc(r.part?.kind)}"><td>${r.item}</td><td>${esc(r.quantity)} ${r.unit === 'each' ? '' : esc(r.unit)}</td>
      <td><b>${esc(r.part?.mpn || '—')}</b><br><span class="small">${esc(r.part?.manufacturer || '')} ${esc(r.part?.kind || '')}</span>
        ${r.part?.datasheet ? `<br><a href="${esc(r.part.datasheet)}" target="_blank" rel="noopener noreferrer" class="small">datasheet</a>` : ''}</td>
      <td>${esc(r.part?.description || r.part?.name || '')}${r.part?.package ? `<br><span class="small">${esc(r.part.package)}</span>` : ''}</td>
      <td class="small">${esc(r.refs.join(', '))}</td><td>${links(r)}</td></tr>`).join('')}
    </tbody></table>`;
}

function linkTitle(link) {
  if (link.app === 'routecore') return `RouteCore: select ${link.select?.kind || ''} ${link.select?.id || ''}`;
  return Object.entries(link).filter(([k]) => !['label', 'app'].includes(k)).map(([k, v]) => `${k}: ${v}`).join(', ');
}

function onBomClick(event) {
  const button = event.target.closest('[data-link]');
  if (!button || !bom) return;
  const row = bom.rows.find((r) => String(r.item) === button.dataset.row);
  const link = row?.links[Number(button.dataset.link)];
  if (link) openLabLink(link);
}

function exportCsv() {
  if (!bom) return toast('Read the BOM first', true);
  window.location.href = `/api/harness/bom.csv?assembly=${encodeURIComponent(bom.assembly)}`;
}

// -- links in both directions ---------------------------------------------------------------------------------------

/** Select an entity of the open RouteCore project ("component:P1", "wire:W3") and show the Harness workspace. */
export function selectInHarness(what) {
  showWorkspace('harness');
  const frame = $('harness-frame');
  if (status?.running && frame.dataset.src) {
    frame.contentWindow?.postMessage({ type: 'embeddyn:select', select: what }, '*');
  } else {
    pendingSelect = what;                            // the frame loads with ?select= once RouteCore runs
    if (status && !status.running) run('start');
  }
}

/** Open a link of a BOM row, a RouteCore component or a harness pick where it belongs in the Lab. */
export async function openLabLink(link) {
  if (!link) return;
  if (link.app === 'routecore') {
    selectInHarness(`${link.select?.kind || 'component'}:${link.select?.id || ''}`);
    return;
  }
  if (link.project && link.ws !== 'hdl' && state.graph?.path && link.project !== state.graph.path) {
    toast(`That link is in another project: ${link.project}`, true);
    return;
  }
  if (link.board && !link.ws) {
    const { openBoardEditor } = await import('./boardbuilder.js');
    return openBoardEditor(link.board);
  }
  if (link.display && !link.ws) {
    document.dispatchEvent(new CustomEvent('display-editor', { detail: { id: link.display } }));
    return;
  }
  if (link.ws === 'harness') {
    focus = link.node && link.connector ? `${link.node}/${link.connector}` : '';
    tab = 'connectors';
    side = true;
    showWorkspace('harness');
    if (focus) selectInHarness(`component:P_${link.node}_${link.connector}`.replace(/[^\w.:+\-[\]]+/g, '_'));
    render();
    return;
  }
  if (link.ws === 'design' && link.node) {
    showWorkspace('design');
    if (state.graph?.nodes?.some((n) => n.id === link.node)) {
      const { revealNode } = await import('./schematic.js');
      revealNode(link.node);
      state.selection = { type: 'node', id: link.node };
      emit('selection');
      emit('graph-changed-soft');
    } else toast(`${link.node} is not in the open project`, true);
    return;
  }
  if (link.ws === 'pins' && link.node) {
    const { showNode } = await import('./pins.js');
    return showNode(link.node, link.pin);
  }
  if (link.ws === 'loader' && (link.file || link.part || link.board)) {        // chosen there, not programmed
    showWorkspace('loader');
    const { file, part, board } = link;
    document.dispatchEvent(new CustomEvent('programmer:open', { detail: { tool: 'loader', choice: { tab: 'program', ...(file && { file }), ...(part && { part }), ...(board && { board }) } } }));
    return;
  }
  if (link.ws === 'hdl' && link.project) {
    showWorkspace('hdl');
    document.dispatchEvent(new CustomEvent('hdl:open', { detail: link }));
    return;
  }
  if (link.ws) {
    showWorkspace(link.ws);
    if (link.ws === 'pins' && link.mcu) toast(`Pins: choose ${link.mcu} in the pin configurator`);
  }
}

// RouteCore posts its components' links here (they come from the Lab: metadata.links)
window.addEventListener('message', (event) => {
  const data = event.data;
  if (!['routecore:link', 'routecore:boards', 'routecore:board'].includes(data?.type) || !status?.url) return;
  if (event.origin !== new URL(status.url).origin || event.source !== $('harness-frame').contentWindow) return;
  if (data.type === 'routecore:link') openLabLink(data.link);
  else handBoards(data, event);
});

/** RouteCore's 3D bench asks for the Lab's boards, or for the 3-D model of one. */
async function handBoards(data, event) {
  const answer = (more, move = []) => event.source.postMessage({ type: 'embeddyn:answer', ask: data.ask, ...more }, event.origin, move);
  try {
    if (data.type === 'routecore:boards') { answer(await api('board-models')); return; }
    const response = await fetch(`/api/board-glb?board=${encodeURIComponent(data.id)}`);
    if (!response.ok) throw new Error((await response.json().catch(() => null))?.error || `the board has no 3-D model (${response.status})`);
    const glb = await response.arrayBuffer(), row = (await api('board-models')).boards.find((b) => b.id === data.id);
    answer({ name: row?.name || data.id, glb }, [glb]);
  } catch (error) { answer({ error: error.message }); }
}

function init() {
  $('harness-start').onclick = () => run('start', 'RouteCore started');
  $('harness-stop').onclick = () => run('stop');
  $('harness-check').onclick = () => refresh(true);
  $('harness-side').onclick = () => { side = !side; render(); };
  $('harness-reload').onclick = () => { if (status?.running) $('harness-frame').src = themed(status.url); };
  $('harness-open').onclick = () => status?.url && window.open(themed(status.url), '_blank', 'noopener');
  $('harness-export').onclick = fromSchematic;
  for (const button of document.querySelectorAll('#harness-tabs [data-tab]')) {
    button.onclick = () => { tab = button.dataset.tab; side = true; render(); };
  }
  $('harness-connectors-reload').onclick = () => { plan = null; loadPlan(); };
  $('harness-connectors-body').addEventListener('change', onConnectorsInput);
  $('harness-connectors-body').addEventListener('click', onConnectorsClick);
  $('harness-joints-body').addEventListener('click', onJointsClick);
  setInterval(() => { if (tab === 'joints' && joints && !joints.error && side && status?.running && $('ws-harness').classList.contains('active') && !document.hidden) lookAtJoints(); }, 1500);
  $('harness-bom-reload').onclick = () => { bom = null; loadBom(); };
  $('harness-bom-csv').onclick = exportCsv;
  $('harness-bom-search').oninput = (e) => { bomQuery = e.target.value; renderBom(); };
  $('harness-bom-body').addEventListener('click', onBomClick);
  $('harness-frame').addEventListener('load', () => { pendingSelect = ''; });
  document.addEventListener('workspace', (e) => {
    if (e.detail !== 'harness') return;
    refresh();
    joints = null;
    if (plan) { plan = null; if (tab === 'connectors') loadPlan(); else $('harness-connectors-body').textContent = ''; }      // the schematic may have changed
  });
  autoStart('harness', { status: () => status, busy: () => busy, start: () => run('start'), refresh });
  on('graph-loaded', () => { plan = null; bom = null; joints = null; alike.clear(); focus = ''; if (tab !== 'setup') { $('harness-connectors-body').textContent = ''; $('harness-bom-body').textContent = ''; } render(); });
  document.addEventListener('harness:open', (e) => openLabLink(e.detail));
  if ($('ws-harness').classList.contains('active')) refresh();
  // a Lab link opened from outside (RouteCore in a window of its own, a CSV): /?link={...}#open=<project>
  const outside = new URLSearchParams(location.search).get('link');
  if (outside) {
    let done = false;
    on('graph-loaded', () => {
      if (done) return;
      done = true;
      try { openLabLink({ app: 'embeddyn', ...JSON.parse(outside) }); } catch (error) { toast(`link: ${error.message}`, true); }
    });
  }
}

init();
