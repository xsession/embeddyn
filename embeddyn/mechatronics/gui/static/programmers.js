// embeddyn Lab: the Debug probe and FPGA loader workspaces. OpenOCD Studio (externals/openocd/gui) and the
// openFPGALoader Control Center (externals/openFPGALoader/gui) each run as a child process of the Lab
// (gui/programmers.py) and show here in a frame. The component catalog opens them with a part chosen:
// document.dispatchEvent(new CustomEvent('programmer:open', { detail: { tool: 'probe', choice: { target: 'stm32f4x.cfg' } } })).
import { api, themed, toast } from './store.js';
import { autoStart, following, setupNote, setupText, userStopped } from './setup.js';

const $ = (id) => document.getElementById(id);
const esc = (v) => String(v ?? '').replace(/[&<>'"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', "'": '&#39;', '"': '&quot;' })[c]);
const NAMES = { probe: 'openocd', loader: 'openFPGALoader' };

function workspace(key) {
  let status = null;
  let busy = false;
  let side = false;           // the setup panel shown while the tool runs
  let shown = '';             // the address in the frame (a link with a choice differs from the plain one)

  function show(url) {
    const frame = $(`${key}-frame`);
    if (url && shown !== url) {
      shown = url;
      frame.src = themed(url);
    }
    if (!url && shown) {
      shown = '';
      frame.src = 'about:blank';
    }
  }

  function render() {
    const s = status;
    if (!s) return;
    // only a missing toolchain blocks a start: what else is missing the Lab fetches and builds when it starts
    const blocked = (s.missing || []).some((m) => m.startsWith('node')) || (s.auto_setup === false && (!s.available || s.missing.length > 0));
    const pill = $(`${key}-state`);
    pill.textContent = setupText(s) || (busy ? 'starting…' : s.running ? 'running' : blocked ? 'setup needed' : !s.available || s.missing.length ? 'not set up yet' : 'stopped');
    pill.className = `pill ${s.running ? 'ok' : blocked ? 'err' : ''}`;
    $(`${key}-version`).textContent = s.version ? `v${s.version}` : '';
    $(`${key}-tool`).textContent = s.tool.version ? `· ${s.tool.version}` : `· ${NAMES[key]} not found`;
    $(`${key}-tool`).classList.toggle('danger-text', !s.tool.version);
    $(`${key}-start`).disabled = busy || s.running || blocked;
    $(`${key}-stop`).disabled = busy || !s.running;
    $(`${key}-reload`).disabled = !s.running;
    $(`${key}-open`).disabled = !s.running;
    if (!s.running) show('');
    else if (!shown) show(s.url);
    $(`${key}-empty`).classList.toggle('hidden', s.running);
    document.querySelector(`.${key}-body`).classList.toggle('wide', s.running && !side);
    $(`${key}-setup`).innerHTML = `
      <table class="kv">
        <tr><td>Source</td><td><code>${esc(s.path || 'not found')}</code></td></tr>
        <tr><td>Node</td><td>${s.node ? `<code>${esc(s.node)}</code>` : '<span class="danger-text">not found</span>'}</td></tr>
        <tr><td>Build</td><td>${s.missing.length ? `<span class="danger-text">missing ${esc(s.missing.join(', '))}</span>` : 'complete'}</td></tr>
        <tr><td>Tool</td><td>${s.tool.path ? `<code>${esc(s.tool.path)}</code>` : `<span class="danger-text">${esc(NAMES[key])} not found</span>`}</td></tr>
        ${s.running ? `<tr><td>Address</td><td><code>${esc(s.url)}</code></td></tr>` : ''}
      </table>
      ${setupNote(s, { manual: s.build })}
      ${!s.tool.path ? `<p class="note">The GUI starts without ${esc(NAMES[key])}, but it cannot reach hardware until
        the tool is on the path${key === 'probe' ? ' or <code>OPENOCD_BIN</code> names it' : ', in the OSS CAD Suite (<code>OSS_CAD_SUITE_ROOT</code>) or named by <code>OPENFPGALOADER_EXECUTABLE</code>'}.</p>` : ''}`;
    $(`${key}-log`).textContent = (s.log || []).join('\n');
  }

  async function refresh(full = false) {
    try {
      status = await api(`${key}${full ? '?refresh=1' : ''}`);
    } catch (error) {
      toast(`${key}: ${error.message}`, true);
    }
    render();
  }

  async function run(action, body = {}) {
    busy = true;
    if (action === 'stop') userStopped(key);
    if (action === 'start') userStopped(key, false);
    render();
    // a start may first build the tool, for minutes: the step and the output are shown as they go
    const done = action === 'start' ? following(key, (now) => { if (busy) { status = now; render(); } }) : () => {};
    try {
      status = await api(`${key}/${action}`, body);
      if (status.link) show(status.link);
    } catch (error) {
      toast(error.message, true);
      await refresh(true);
    }
    done();
    busy = false;
    render();
  }

  $(`${key}-start`).onclick = () => run('start');
  $(`${key}-stop`).onclick = () => run('stop');
  $(`${key}-check`).onclick = () => refresh(true);
  $(`${key}-side`).onclick = () => { side = !side; render(); };
  $(`${key}-reload`).onclick = () => { if (shown) $(`${key}-frame`).src = themed(shown); };
  $(`${key}-open`).onclick = () => shown && window.open(themed(shown), '_blank', 'noopener');
  document.addEventListener('workspace', (e) => { if (e.detail === key) refresh(); });
  if ($(`ws-${key}`).classList.contains('active')) refresh();
  autoStart(key, () => status && !status.running && !busy && !(status.missing || []).some((m) => m.startsWith('node')), () => run('start'));
  return { open: (choice) => run('start', { choice }) };
}

const tools = { probe: workspace('probe'), loader: workspace('loader') };
document.addEventListener('programmer:open', (e) => tools[e.detail?.tool]?.open(e.detail.choice || {}));
