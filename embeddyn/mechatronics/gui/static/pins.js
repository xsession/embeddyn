// embeddyn Lab: the Pins workspace. The pin configurator (externals/pin_configurator: pin assignment, devicetree and
// prj.conf generation, clocks, peripherals, CANopen, FPGA bring-up) runs as a child process of the Lab (gui/pins.py)
// and shows here in a frame; the side panel says which of its board packages fit the project's dev boards.
import { api, state as lab, themed, toast } from './store.js';

const $ = (id) => document.getElementById(id);
const esc = (v) => String(v ?? '').replace(/[&<>'"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', "'": '&#39;', '"': '&quot;' })[c]);
let status = null;
let busy = false;

function render() {
  const s = status;
  const pill = $('pins-state');
  if (!s) return;
  const state = !s.available ? 'not found' : s.missing.length ? 'setup needed' : s.running ? 'running' : 'stopped';
  pill.textContent = state;
  pill.className = `pill ${s.running ? 'ok' : (!s.available || s.missing.length) ? 'err' : ''}`;
  $('pins-version').textContent = s.version ? `v${s.version}` : '';
  $('pins-start').disabled = busy || s.running || !s.available || s.missing.length > 0;
  $('pins-stop').disabled = busy || !s.running;
  $('pins-reload').disabled = !s.running;
  $('pins-open').disabled = !s.running;
  const frame = $('pins-frame');
  if (s.running && frame.dataset.src !== s.url) {
    frame.dataset.src = s.url;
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
    ${!s.available ? `<p class="note">Fetch it: <code>git submodule update --init externals/pin_configurator</code>, or set
      <code>PIN_CONFIGURATOR_HOME</code>.</p>` : ''}
    ${s.missing.length ? `<p class="note">Install its modules into the Lab's Python: <code>${esc(s.install)}</code>
      (or point <code>PIN_CONFIGURATOR_PYTHON</code> at a Python that has them), then <b>Check again</b>.</p>` : ''}`;
  $('pins-log').textContent = (s.log || []).join('\n');
}

async function refresh(full = false) {
  try {
    status = await api(`pins${full ? '?refresh=1' : ''}`);
  } catch (error) {
    toast(`Pins: ${error.message}`, true);
  }
  render();
  suggest();
}

async function start() {
  busy = true;
  render();
  $('pins-state').textContent = 'starting…';
  try {
    status = await api('pins/start', {});
    toast('Pin configurator started');
  } catch (error) {
    toast(error.message, true);
    await refresh(true);
  }
  busy = false;
  render();
  suggest();
}

async function stop() {
  busy = true;
  render();
  try { status = await api('pins/stop', {}); } catch (error) { toast(error.message, true); }
  busy = false;
  render();
  suggest();
}

// the board packages that fit the dev boards of the open project
async function suggest() {
  const parts = [...new Set((lab.graph?.nodes || []).map((n) => n.part).filter((p) => String(p || '').startsWith('devboard_')))];
  const host = $('pins-match');
  if (!parts.length) {
    host.innerHTML = '<div class="bd-empty">No dev board in the open project. Add one in Design to see the board packages that fit it.</div>';
    return;
  }
  try {
    const result = await api('pins/match', { parts });
    const running = status?.running;
    host.innerHTML = Object.entries(result.matches).map(([mcu, packages]) => `<div class="pins-mcu"><b>${esc(mcu)}</b>
      ${!running ? '<span class="small">start the configurator to list its board packages</span>' : packages.length ? packages.map((p, i) => `<code class="${i ? '' : 'best'}" title="Select this board in the configurator">${esc(p)}</code>`).join(' ')
        : '<span class="small">no board package yet: the configurator can generate one from the datasheet</span>'}</div>`).join('');
    host.querySelectorAll('code').forEach((code) => code.onclick = () => {
      navigator.clipboard?.writeText(code.textContent);
      toast(`${code.textContent}: copied, select it in the configurator's board list`);
    });
  } catch (error) {
    host.innerHTML = `<div class="bd-empty">${esc(error.message)}</div>`;
  }
}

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
  $('pins-reload').onclick = () => { const f = $('pins-frame'); if (f.dataset.src) f.src = f.dataset.src; };
  $('pins-open').onclick = () => status?.url && window.open(themed(status.url), '_blank', 'noopener');
  $('emu-run').onclick = emuSetup;
  $('emu-open').onclick = emuOpenLab;
  for (const type of ['mousedown', 'focus']) $('emu-board').addEventListener(type, emuFill);   // parts may load after Pins opened
  document.addEventListener('workspace', (e) => { if (e.detail === 'pins') { emuFill(); refresh(); } });
  if ($('ws-pins').classList.contains('active')) { emuFill(); refresh(); }     // restored as the last workspace before this loaded
}

init();
