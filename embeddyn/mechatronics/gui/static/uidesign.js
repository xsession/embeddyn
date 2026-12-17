// embeddyn Lab: the UI workspace. The Universal UI Designer (externals/astro_ui_designer) runs as a child process
// of the Lab (gui/uidesign.py) and shows here in a frame, opened with the token the Lab made for this launch.
import { api, toast } from './store.js';
import { pickPath } from './browse.js';

const $ = (id) => document.getElementById(id);
const esc = (v) => String(v ?? '').replace(/[&<>'"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', "'": '&#39;', '"': '&quot;' })[c]);
let status = null;
let busy = false;
let side = false;           // the setup panel shown while the designer runs

function render() {
  const s = status;
  if (!s) return;
  const blocked = !s.available || s.missing.length > 0;
  const pill = $('ui-state');
  pill.textContent = !s.available ? 'not found' : s.missing.length ? 'setup needed' : s.running ? 'running' : 'stopped';
  pill.className = `pill ${s.running ? 'ok' : blocked ? 'err' : ''}`;
  $('ui-version').textContent = s.version ? `v${s.version}` : '';
  $('ui-workspace').textContent = s.running && s.workspace ? `· ${s.workspace}` : '';
  $('ui-start').disabled = busy || s.running || blocked;
  $('ui-stop').disabled = busy || !s.running;
  $('ui-reload').disabled = !s.running || !s.frameable;
  $('ui-window').disabled = !s.running;
  $('ui-folder').disabled = busy || !s.running;
  const frame = $('ui-frame');
  const show = s.running && s.frameable;
  if (show && frame.dataset.src !== s.address) {
    frame.dataset.src = s.address;
    frame.src = s.url;                              // the launch address: the designer trades its token for a cookie
  }
  if (!show && frame.dataset.src) {
    frame.dataset.src = '';
    frame.src = 'about:blank';
  }
  $('ui-empty').classList.toggle('hidden', show);
  if (s.running && !s.frameable) {
    $('ui-empty').firstElementChild.innerHTML = 'The designer is running, but this version does not let the Lab show it in a frame. '
      + 'Press <b>⧉ Window</b> to use it in a browser window of its own, or update <code>externals/astro_ui_designer</code>.';
  }
  document.querySelector('.ui-body').classList.toggle('wide', show && !side);
  $('ui-setup').innerHTML = `
    <table class="kv">
      <tr><td>Source</td><td><code>${esc(s.path || 'not found')}</code></td></tr>
      <tr><td>Node</td><td>${s.node ? `<code>${esc(s.node)}</code>` : '<span class="danger-text">not found</span>'}</td></tr>
      <tr><td>Folder</td><td><code>${esc(s.workspace || s.data)}</code></td></tr>
      ${s.running ? `<tr><td>Address</td><td><code>${esc(s.address)}</code></td></tr>` : ''}
    </table>
    ${!s.available ? `<p class="note">Fetch it: <code>git submodule update --init externals/astro_ui_designer</code>, or set
      <code>ASTRO_UI_DESIGNER_HOME</code>.</p>` : ''}
    ${s.available && s.missing.length ? `<p class="note">The designer needs ${esc(s.missing.join(', '))}.</p>` : ''}`;
  $('ui-log').textContent = (s.log || []).join('\n');
}

async function refresh(full = false) {
  try {
    status = await api(`uidesign${full ? '?refresh=1' : ''}`);
  } catch (error) {
    toast(`UI designer: ${error.message}`, true);
  }
  render();
}

async function run(action, body, done) {
  busy = true;
  render();
  if (action === 'start') $('ui-state').textContent = 'starting…';
  try {
    status = await api(`uidesign/${action}`, body || {});
    if (done) done();
  } catch (error) {
    toast(error.message, true);
    await refresh(true);
  }
  busy = false;
  render();
}

function init() {
  $('ui-start').onclick = () => run('start', {}, () => toast('UI designer started'));
  $('ui-stop').onclick = () => run('stop');
  $('ui-check').onclick = () => refresh(true);
  $('ui-side').onclick = () => { side = !side; render(); };
  $('ui-reload').onclick = () => { if (status?.running) $('ui-frame').src = status.url; };
  $('ui-window').onclick = () => status?.url && window.open(status.url, '_blank', 'noopener');
  $('ui-folder').onclick = async () => {
    const folder = await pickPath({ mode: 'dir', start: status?.workspace || '', title: 'Folder to open in the designer' });
    if (folder) run('open', { folder: folder.trim() }, () => { $('ui-frame').src = status.url; toast('Folder opened'); });
  };
  document.addEventListener('workspace', (e) => { if (e.detail === 'uidesign') refresh(); });
  if ($('ws-uidesign').classList.contains('active')) refresh();
}

init();
