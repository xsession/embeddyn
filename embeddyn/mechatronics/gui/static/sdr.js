// embeddyn Lab: the SDR workspace. The HackRF One page of the test bench (externals/pyontrust, /sdr/) in a frame: live
// spectrum and waterfall, sweeps, IQ recordings, FM / AM reception. It is served by the bench process the Bench workspace
// starts (gui/testbench.py), so there is one process and one radio for both; FlowLab's SDR blocks are in it too.
import { api, themed, toast } from './store.js';

const $ = (id) => document.getElementById(id);
let status = null, acting = false, shown = 'sdr';
const PAGES = { sdr: 'sdr/', flowlab: 'flowlab/' };
const page = () => themed(`${status.url.replace(/\/?$/, '/')}${PAGES[shown]}`);

function render() {
  const s = status;
  if (!s) return;
  const busy = acting || s.starting, blocked = !s.available || s.missing.length > 0;
  $('sdr-state').textContent = busy ? 'starting…' : !s.available ? 'bench not found' : s.missing.length ? 'setup needed' : s.running ? 'running' : 'stopped';
  $('sdr-state').className = `pill ${s.running ? 'ok' : blocked ? 'err' : ''}`;
  $('sdr-start').disabled = busy || s.running || blocked;
  $('sdr-reload').disabled = $('sdr-open').disabled = !s.running;
  for (const button of document.querySelectorAll('#sdr-pages button')) {
    button.disabled = !s.running;
    button.setAttribute('aria-pressed', String(button.dataset.page === shown));
  }
  const frame = $('sdr-frame'), wanted = s.running ? `${s.url}|${shown}` : '';
  if (wanted && frame.dataset.src !== wanted) { frame.dataset.src = wanted; frame.src = page(); }
  if (!wanted && frame.dataset.src) { frame.dataset.src = ''; frame.src = 'about:blank'; }
  $('sdr-empty').classList.toggle('hidden', s.running);
  $('sdr-why').textContent = !s.available ? 'The test bench (externals/pyontrust) was not found: see Setup in the Bench workspace.'
    : s.missing.length ? `Python modules are missing (${s.missing.join(', ')}): see Setup in the Bench workspace.`
      : busy ? 'The bench is starting…' : 'Press ▶ Start: the bench runs next to the Lab and serves this page.';
}

async function refresh() {
  try { status = await api('bench'); } catch (error) { toast(`SDR: ${error.message}`, true); }
  render();
}

$('sdr-start').onclick = async () => {
  acting = true;
  render();
  try { await api('bench/start', {}); } catch (error) { toast(error.message, true); }
  acting = false;
  await refresh();
};
$('sdr-reload').onclick = () => { const frame = $('sdr-frame'); frame.src = 'about:blank'; setTimeout(() => { frame.src = page(); }, 50); };
$('sdr-open').onclick = () => window.open(page(), '_blank', 'noopener');
for (const button of document.querySelectorAll('#sdr-pages button')) button.onclick = () => { shown = button.dataset.page; render(); };
document.addEventListener('workspace', (e) => { if (e.detail === 'sdr') refresh(); });
setInterval(() => { if ($('ws-sdr').classList.contains('active') && !acting && !document.hidden && (status?.starting || !status?.running)) refresh(); }, 1500);
if ($('ws-sdr').classList.contains('active')) refresh();
