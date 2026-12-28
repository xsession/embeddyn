// embeddyn Lab: the Computer workspace. System Monitor (externals/system_monitor) runs beside the Lab (gui/computer.py), which
// hands its dashboard on under its own address, /computer/. It shows here in a frame.
import { api, labTheme, toast } from './store.js';
import { autoStart, following, setupNote, setupText, startable, userStopped } from './setup.js';

const $ = (id) => document.getElementById(id);
const esc = (v) => String(v ?? '').replace(/[&<>'"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', "'": '&#39;', '"': '&quot;' })[c]);
let status = null;
let busy = false;
let side = false;                     // the setup panel shown while it runs

/** The dashboard keeps its theme in the browser's storage, which it shares with the Lab: both have the one address. */
function sameTheme() {
  try { localStorage.setItem('sm.theme', JSON.stringify(labTheme())); } catch { /* private window */ }
  const page = $('pc-frame').contentDocument?.documentElement;
  if (page && $('pc-frame').dataset.src) page.dataset.theme = labTheme();
}

function render() {
  const s = status;
  if (!s) return;
  const blocked = !startable(s);
  $('pc-state').textContent = setupText(s) || (busy ? 'starting…' : s.running ? (s.mine ? 'running' : 'joined') : blocked ? 'setup needed' : 'stopped');
  $('pc-state').className = `pill ${s.running ? 'ok' : blocked ? 'err' : ''}`;
  $('pc-state').title = s.running && !s.mine ? 'It ran before the Lab joined it, and goes on when the Lab stops' : '';
  $('pc-version').textContent = s.version ? `v${s.version}` : '';
  $('pc-start').disabled = busy || s.running || blocked;
  $('pc-stop').disabled = busy || !s.mine;
  $('pc-reload').disabled = $('pc-window').disabled = !s.running;
  const frame = $('pc-frame'), address = s.running ? s.address : '';
  if ((frame.dataset.src || '') !== address) {
    frame.dataset.src = address;
    sameTheme();
    frame.src = address ? s.url : 'about:blank';
  }
  $('pc-empty').classList.toggle('hidden', s.running);
  $('pc-body').classList.toggle('wide', s.running && !side);
  $('pc-setup').innerHTML = `
    <table class="kv">
      <tr><td>Program</td><td><code>${esc(s.path || 'not found')}</code></td></tr>
      ${s.running ? `<tr><td>Address</td><td><code>${esc(s.address)}</code></td></tr>` : ''}
    </table>
    ${s.running && !s.mine ? '<p class="note">It was running already, so the Lab shows that one and leaves it running.</p>' : ''}
    ${s.outdated && !s.setup ? '<p class="note">The Lab builds it at the next start, which takes a few minutes.</p>' : ''}
    ${setupNote(s, { toolchain: 'Rust (rustup.rs)' })}`;
  $('pc-log').textContent = (s.log || []).join('\n');
}

async function refresh(full = false) {
  try { status = await api(`computer${full === true ? '?refresh=1' : ''}`); } catch (error) { toast(`System Monitor: ${error.message}`, true); }
  render();
}

async function run(action) {
  busy = true;
  userStopped('computer', action === 'stop');
  render();
  const followed = action === 'start' ? following('computer', (now) => { if (busy) { status = now; render(); } }) : () => {};
  try { status = await api(`computer/${action}`, {}); } catch (error) { toast(error.message, true); await refresh(true); }
  followed();
  busy = false;
  render();
}

$('pc-start').onclick = () => run('start');
$('pc-stop').onclick = () => run('stop');
$('pc-check').onclick = () => refresh(true);
$('pc-side').onclick = () => { side = !side; render(); };
$('pc-reload').onclick = () => $('pc-frame').contentWindow.location.reload();
$('pc-window').onclick = () => status?.url && window.open(status.url, '_blank', 'noopener');
$('pc-frame').addEventListener('load', sameTheme);
new MutationObserver(sameTheme).observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] });
document.addEventListener('workspace', (e) => { if (e.detail === 'computer') refresh(); });
autoStart('computer', { status: () => status, busy: () => busy, start: () => run('start'), refresh });
// the Lab opened on this workspace, before this listened: open it again, so that the monitor starts as at a click
if ($('ws-computer').classList.contains('active')) document.dispatchEvent(new CustomEvent('workspace', { detail: 'computer' }));
