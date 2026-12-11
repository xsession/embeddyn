// embeddyn Lab: the Harness workspace. RouteCore (externals/route_core: a wiring-harness editor) runs as a child
// process of the Lab (gui/harness.py) and shows here in a frame. "Harness from the schematic" turns the open Lab
// project into a RouteCore project.
import { api, state, toast } from './store.js';

const $ = (id) => document.getElementById(id);
const esc = (v) => String(v ?? '').replace(/[&<>'"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', "'": '&#39;', '"': '&quot;' })[c]);
let status = null;
let busy = false;
let side = false;           // the setup panel shown while RouteCore runs

function render() {
  const s = status;
  if (!s) return;
  const blocked = !s.available || s.missing.length > 0;
  const pill = $('harness-state');
  pill.textContent = !s.available ? 'not found' : s.missing.length ? 'setup needed' : s.running ? 'running' : 'stopped';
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
    frame.src = s.url;
  }
  if (!s.running && frame.dataset.src) {
    frame.dataset.src = '';
    frame.src = 'about:blank';
  }
  $('harness-empty').classList.toggle('hidden', s.running);
  document.querySelector('.harness-body').classList.toggle('wide', s.running && !side);
  $('harness-setup').innerHTML = `
    <table class="kv">
      <tr><td>Source</td><td><code>${esc(s.path || 'not found')}</code></td></tr>
      <tr><td>Node</td><td>${s.node ? `<code>${esc(s.node)}</code>` : '<span class="danger-text">not found</span>'}</td></tr>
      <tr><td>Build</td><td>${s.missing.length ? `<span class="danger-text">missing ${esc(s.missing.join(', '))}</span>` : 'complete'}</td></tr>
      <tr><td>Data</td><td><code>${esc(s.data)}</code></td></tr>
      ${s.running ? `<tr><td>Address</td><td><code>${esc(s.url)}</code></td></tr>` : ''}
    </table>
    ${!s.available ? `<p class="note">Fetch it: <code>git submodule update --init externals/route_core</code>, or set
      <code>ROUTECORE_STUDIO_HOME</code>.</p>` : ''}
    ${s.available && s.missing.length ? `<p class="note">RouteCore needs Node 22.5 or newer and its compiled files. To
      rebuild them, in its folder: <code>${esc(s.build)}</code>, then <b>Check again</b>.</p>` : ''}`;
  $('harness-log').textContent = (s.log || []).join('\n');
}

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
  render();
  if (action === 'start') $('harness-state').textContent = 'starting…';
  try {
    status = await api(`harness/${action}`, {});
    if (done) toast(done);
  } catch (error) {
    toast(error.message, true);
    await refresh(true);
  }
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
      if (!confirm(`${result.message}\n\nReplace it? The harness work in that project (routes, lengths, parts) is lost.`)) result = null;
      else result = await api('harness/export', { graph: state.graph, replace: true });
    }
    if (result) {
      status = result;
      const frame = $('harness-frame');
      frame.dataset.src = '';                        // show the new project even when the address is the same
      toast(`Harness project: ${result.components} components, ${result.wires} wires`
        + (result.warnings.length ? ` (${result.warnings.length} skipped, see the Lab console)` : ''));
      for (const line of result.warnings) console.warn(`harness: ${line}`);
    }
  } catch (error) {
    toast(error.message, true);
    await refresh(true);
  }
  busy = false;
  render();
}

function init() {
  $('harness-start').onclick = () => run('start', 'RouteCore started');
  $('harness-stop').onclick = () => run('stop');
  $('harness-check').onclick = () => refresh(true);
  $('harness-side').onclick = () => { side = !side; render(); };
  $('harness-reload').onclick = () => { if (status?.running) $('harness-frame').src = status.url; };
  $('harness-open').onclick = () => status?.url && window.open(status.url, '_blank', 'noopener');
  $('harness-export').onclick = fromSchematic;
  document.addEventListener('workspace', (e) => { if (e.detail === 'harness') refresh(); });
  if ($('ws-harness').classList.contains('active')) refresh();
}

init();
