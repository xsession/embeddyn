// embeddyn Lab: the HDL workspace. OpenHDL Designer (externals/openhdl-designer: IP-XACT style components and designs,
// registers, HDL generation, pin planner, simulation with waves, FPGA build flow) runs as a child process of the Lab
// (gui/hdl.py) and shows here in a frame.
import { api, labTheme, themed, toast } from './store.js';
import { autoStart, following, setupNote, setupText, userStopped } from './setup.js';

const $ = (id) => document.getElementById(id);
const esc = (v) => String(v ?? '').replace(/[&<>'"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', "'": '&#39;', '"': '&quot;' })[c]);
let status = null;
let busy = false;
let listed = false;
let side = false;           // the setup panel shown while the designer runs
let chosen = '';            // the saved project the frame opens (the Project list)

const address = (s) => `${s.url}?theme=${labTheme()}&workspace=${encodeURIComponent($('hdl-view').value)}`
  + (chosen ? `&project=${encodeURIComponent(chosen)}` : '');

function render() {
  const s = status;
  if (!s) return;
  const blocked = (s.missing || []).some((m) => /^(node|python)/.test(m)) || (s.auto_setup === false && (!s.available || s.missing.length > 0));
  const pill = $('hdl-state');
  pill.textContent = setupText(s) || (busy ? 'starting…' : s.running ? 'running' : blocked ? 'setup needed' : !s.available || s.missing.length ? 'not set up yet' : 'stopped');
  pill.className = `pill ${s.running ? 'ok' : blocked ? 'err' : ''}`;
  $('hdl-version').textContent = s.version ? `v${s.version}` : '';
  $('hdl-start').disabled = busy || s.running || blocked;
  $('hdl-stop').disabled = busy || !s.running;
  $('hdl-reload').disabled = !s.running;
  $('hdl-open').disabled = !s.running;
  $('hdl-project').disabled = !s.running;
  $('hdl-emulate').disabled = busy || !s.running || !$('hdl-project').value;
  if (s.running && !listed) projects();
  if (!s.running) listed = false;
  const frame = $('hdl-frame');
  if (s.running && frame.dataset.src !== s.url) {
    frame.dataset.src = s.url;
    frame.src = address(s);
  }
  if (!s.running && frame.dataset.src) {
    frame.dataset.src = '';
    frame.src = 'about:blank';
  }
  $('hdl-empty').classList.toggle('hidden', s.running);
  document.querySelector('.hdl-body').classList.toggle('wide', s.running && !side);   // running: the frame takes the width
  $('hdl-setup').innerHTML = `
    <table class="kv">
      <tr><td>Source</td><td><code>${esc(s.path || 'not found')}</code></td></tr>
      <tr><td>Node</td><td>${s.node ? `<code>${esc(s.node)}</code>` : '<span class="danger-text">not found</span>'}</td></tr>
      <tr><td>Build</td><td>${s.missing.length ? `<span class="danger-text">missing ${esc(s.missing.join(', '))}</span>` : 'complete'}</td></tr>
      <tr><td>Projects</td><td><code>${esc(s.data)}</code></td></tr>
      <tr><td>Tools</td><td><code>${esc(s.suite || 'from the path')}</code></td></tr>
      ${s.running ? `<tr><td>Address</td><td><code>${esc(s.url)}</code></td></tr>` : ''}
    </table>
    ${setupNote(s, { manual: s.build })}
    ${!s.suite ? `<p class="note">Simulation and the FPGA flow need OSS CAD Suite (<code>OSS_CAD_SUITE_ROOT</code>).</p>` : ''}`;
  $('hdl-log').textContent = (s.log || []).join('\n');
}

// the projects saved in the designer, for "Use in the Lab"
async function projects() {
  listed = true;
  const select = $('hdl-project');
  const before = select.value;
  try {
    const found = (await api('hdl/projects', {})).projects;
    select.innerHTML = found.map((p) => `<option value="${esc(p.path)}">${esc(p.path.replace(/\/?project\.ohdl\.json$/, '') || p.name || p.path)}</option>`).join('');
    select.innerHTML = '<option value="">(as last left)</option>' + select.innerHTML;
    select.value = found.some((p) => p.path === before) ? before : '';
  } catch (error) {
    select.innerHTML = '';
  }
  $('hdl-emulate').disabled = busy || !status?.running || !select.value;
}

async function emulate() {
  busy = true;
  render();
  try {
    const r = await api('hdl/emulation', { project: $('hdl-project').value });
    toast(`${r.name} (${r.top}, ${r.model} model) is the FPGA of new FPGA boards: drop "${r.boards[0]}" from Dev boards`);
  } catch (error) {
    toast(error.message, true);
  }
  busy = false;
  render();
}

async function refresh(full = false) {
  try {
    status = await api(`hdl${full ? '?refresh=1' : ''}`);
  } catch (error) {
    toast(`HDL: ${error.message}`, true);
  }
  render();
}

async function run(action, done) {
  busy = true;
  if (action === 'stop') userStopped('hdl');
  if (action === 'start') userStopped('hdl', false);
  render();
  // a start may first set the tool up, for minutes: the step and the output are shown as they go
  const followed = action === 'start' ? following('hdl', (now) => { if (busy) { status = now; render(); } }) : () => {};
  try {
    status = await api(`hdl/${action}`, {});
    if (done) toast(done);
  } catch (error) {
    toast(error.message, true);
    await refresh(true);
  }
  followed();
  busy = false;
  render();
}

function init() {
  $('hdl-start').onclick = () => run('start', 'OpenHDL Designer started');
  $('hdl-stop').onclick = () => run('stop');
  $('hdl-check').onclick = () => refresh(true);
  $('hdl-side').onclick = () => { side = !side; render(); };
  $('hdl-reload').onclick = () => { if (status?.running) $('hdl-frame').src = address(status); };
  $('hdl-view').onchange = () => { if (status?.running) $('hdl-frame').src = address(status); };
  $('hdl-project').onfocus = projects;
  $('hdl-project').onchange = () => {              // the designer shows the chosen project
    chosen = $('hdl-project').value;
    if (status?.running) $('hdl-frame').src = address(status);
    render();
  };
  $('hdl-emulate').onclick = emulate;
  $('hdl-open').onclick = () => status?.url && window.open(themed(status.url), '_blank', 'noopener');
  document.addEventListener('workspace', (e) => { if (e.detail === 'hdl') refresh(); });
  autoStart('hdl', () => status && !status.running && !busy && !(status.missing || []).some((m) => m.startsWith('node')), () => run('start'));
  document.addEventListener('hdl:open', async (e) => {          // a link to one of the designer's projects
    chosen = e.detail.project;
    if (!status) await refresh();
    if (status?.running) $('hdl-frame').src = address(status);
    else if (status) await run('start');
    await projects();
    $('hdl-project').value = chosen;
    render();
  });
  if ($('ws-hdl').classList.contains('active')) refresh();
}

init();
