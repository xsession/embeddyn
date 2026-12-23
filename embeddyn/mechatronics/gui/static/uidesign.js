// embeddyn Lab: the UI workspace. The Universal UI Designer (externals/astro_ui_designer) runs as a child process
// of the Lab (gui/uidesign.py) and shows here in a frame, opened with the token the Lab made for this launch.
import { api, state as lab, themed, toast } from './store.js';
import { autoStart, following, setupNote, setupText, userStopped } from './setup.js';
import { showWorkspace } from './studio.js';
import { pickPath } from './browse.js';

const $ = (id) => document.getElementById(id);
const esc = (v) => String(v ?? '').replace(/[&<>'"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', "'": '&#39;', '"': '&quot;' })[c]);
let status = null;
let busy = false;
let side = false;           // the setup panel shown while the designer runs
let screen = null;         // the screen of a display open in the designer (lvglscreens.py): {folder, setup, picture, ...}
let screenBusy = '';

/** The designer trades its launch address for a cookie, and a browser sends that in a frame only when the names agree:
 *  `localhost` and `127.0.0.1` are two sites. So the frame uses the name the Lab was opened with. */
function sameSite(s) {
  if (s?.url && ['localhost', '127.0.0.1'].includes(location.hostname)) s.url = s.url.replace(/^http:\/\/(?:127\.0\.0\.1|localhost)(?=[:/])/, `http://${location.hostname}`);
  return s;
}

function render() {
  const s = status;
  if (!s) return;
  const blocked = (s.missing || []).some((m) => /^(node|python)/.test(m)) || (s.auto_setup === false && (!s.available || s.missing.length > 0));
  const pill = $('ui-state');
  pill.textContent = setupText(s) || (busy ? 'starting…' : s.running ? 'running' : blocked ? 'setup needed' : !s.available || s.missing.length ? 'not set up yet' : 'stopped');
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
    frame.src = themed(screenUrl(s.url));                              // the launch address: the designer trades its token for a cookie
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
  document.querySelector('.ui-body').classList.toggle('wide', show && !side && !screen);
  document.querySelector('.ui-body').classList.toggle('screen', Boolean(screen));
  renderScreen();
  $('ui-setup').innerHTML = `
    <table class="kv">
      <tr><td>Source</td><td><code>${esc(s.path || 'not found')}</code></td></tr>
      <tr><td>Node</td><td>${s.node ? `<code>${esc(s.node)}</code>` : '<span class="danger-text">not found</span>'}</td></tr>
      <tr><td>Folder</td><td><code>${esc(s.workspace || s.data)}</code></td></tr>
      ${s.running ? `<tr><td>Address</td><td><code>${esc(s.address)}</code></td></tr>` : ''}
    </table>
    ${setupNote(s, { toolchain: 'Node 22 or newer' })}`;
  $('ui-log').textContent = (s.log || []).join('\n');
}

async function refresh(full = false) {
  try {
    status = sameSite(await api(`uidesign${full ? '?refresh=1' : ''}`));
  } catch (error) {
    toast(`UI designer: ${error.message}`, true);
  }
  render();
}

async function run(action, body, done) {
  busy = true;
  if (action === 'stop') userStopped('uidesign');
  if (action === 'start') userStopped('uidesign', false);
  render();
  // a start may first set the tool up, for minutes: the step and the output are shown as they go
  const followed = action === 'start' ? following('uidesign', (now) => { if (busy) { status = now; render(); } }) : () => {};
  try {
    status = sameSite(await api(`uidesign/${action}`, body || {}));
    if (done) done();
  } catch (error) {
    toast(error.message, true);
    await refresh(true);
  }
  followed();
  busy = false;
  render();
}

// -- the screen of a display ------------------------------------------------------------------------------------------
// The board editor's "Design the screen" makes a screen folder (lvglscreens.py) and opens it here: the designer shows
// the panel at its real size (?display), and this column shows what LVGL draws of it and what the emulated board shows.
const screenUrl = (url) => (screen && url ? `${url}${url.includes('?') ? '&' : '?'}display=1` : url);

export async function openDisplay(folder, { fromEditor = false, board = '' } = {}) {
  showWorkspace('uidesign');
  try {
    screen = { ...(await api('lvgl/screen', { folder })), fromEditor, fromPins: board, problem: '', notes: [] };
    status = sameSite(await api('uidesign'));
  } catch (error) { toast(error.message, true); return; }
  const frame = $('ui-frame');
  if (status?.running && status.frameable) {
    frame.dataset.src = status.address;
    frame.src = themed(screenUrl(status.url));
  }
  render();
}

function closeScreen() {
  screen = null;
  if (status?.running) $('ui-frame').src = themed(status.url);
  render();
}

async function screenAction(action, label) {
  if (!screen || screenBusy) return;
  screenBusy = label;
  screen.problem = '';
  renderScreen();
  try {
    const result = await api(`lvgl/${action}`, { folder: screen.folder });
    if (action === 'render') screen.picture = result.picture;
    if (action === 'run') {
      screen.firmware = result.firmware;
      screen.notes = result.notes || [];
      screen.size = result.size;
      if (result.on_board) screen.on_board = result.on_board;
      if (!result.ok) screen.problem = `On the board: ${result.problem}`;
      screen.messages = result.messages || [];
    }
  } catch (error) { screen.problem = error.message; }
  screenBusy = '';
  renderScreen();
}

function renderScreen() {
  const box = $('ui-screen');
  if (!box) return;
  box.classList.toggle('hidden', !screen);
  if (!screen) { box.replaceChildren(); return; }
  const set = screen.setup || {}, missing = screen.lvgl?.missing || [];
  const shot = (src, caption, empty) => `<figure>${src ? `<img src="${src}" alt="${esc(caption)}" width="${set.width}" height="${set.height}">`
    : `<div class="empty-shot">${esc(empty)}</div>`}<figcaption>${esc(caption)}</figcaption></figure>`;
  const size = screen.size?.text ? ` · ${Math.round((screen.size.text + screen.size.data) / 1024)} KB flash, ${Math.round((screen.size.data + screen.size.bss) / 1024)} KB RAM` : '';
  box.innerHTML = `
    <div class="bd-group">Screen</div>
    <h4>${esc(set.title || 'Display')}</h4>
    <div class="small">${esc(set.width)} × ${esc(set.height)} pixels${set.mono ? ', monochrome' : ''} · ${esc(set.controller || '')}
      ${set.touch ? ` · touch ${esc(set.touch.kind)}` : ''}<br>${esc(set.board || screen.board || '')} · ${esc(set.mcu || '')} · part ${esc(screen.part || set.part || '')}</div>
    <div class="shots">${shot(screen.picture, 'LVGL draws', 'Save in the designer, or press Draw')}
      ${shot(screen.on_board, 'On the emulated board', 'Build & run to see it')}</div>
    <div class="buttons">
      <button data-act="render" ${screenBusy || missing.length ? 'disabled' : ''} title="Compile ui.c with LVGL on this computer and draw it (the designer's Save does this too)">${screenBusy === 'draw' ? 'Drawing…' : 'Draw with LVGL'}</button>
      <button data-act="run" class="primary" ${screenBusy || missing.length || (set.firmware || []).length ? 'disabled' : ''} title="Build the firmware for the board's chip (LVGL, panel and touch drivers, ui.c), run the board in Renode and take the display's picture">${screenBusy === 'run' ? 'Building and running…' : 'Build & run on the board'}</button>
      ${screen.fromEditor ? `<button data-act="back" title="Back to the board editor; with a firmware built, it becomes the board's firmware">${screen.firmware ? 'Use on the board' : 'Back to the board'}</button>` : ''}
      ${screen.fromPins ? `<button data-act="use" ${screen.firmware ? '' : 'disabled'} title="The firmware with this screen becomes the firmware of the board ${esc(screen.fromPins)}">Use on the board</button>
      <button data-act="pins" title="Back to the board builder">Back to the board</button>` : ''}
      <button data-act="close" title="Close the screen: the designer opens its folder as a plain workspace">Close</button>
    </div>
    ${missing.length ? `<div class="problem">To draw and build it the Lab needs ${esc(missing.join(', '))}.</div>` : ''}
    ${(set.firmware || []).length ? `<div class="problem">No firmware for this board yet: ${esc(set.firmware.join('; '))}</div>` : ''}
    ${screen.problem ? `<div class="problem">${esc(screen.problem)}</div>` : ''}
    ${screen.firmware ? `<div class="small">Firmware: <code>${esc(screen.firmware)}</code>${esc(size)}</div>` : ''}
    ${(screen.notes || []).length ? `<div class="small">${screen.notes.map(esc).join('<br>')}</div>` : ''}
    ${(screen.messages || []).length ? `<details><summary class="small">${screen.messages.length} messages from Renode</summary><pre>${esc(screen.messages.join('\n'))}</pre></details>` : ''}
    <div class="small">Folder <code>${esc(screen.folder)}</code>: the design (screen.astro-ui.json), ui.c / ui.h written at every save,
      and room for your own .c files (ui_ready() runs once the screen is built).</div>`;
  box.querySelector('[data-act="render"]').onclick = () => screenAction('render', 'draw');
  box.querySelector('[data-act="run"]').onclick = () => screenAction('run', 'run');
  box.querySelector('[data-act="close"]').onclick = closeScreen;
  const toPins = box.querySelector('[data-act="pins"]');
  if (toPins) {
    toPins.onclick = () => showWorkspace('pins');
    box.querySelector('[data-act="use"]').onclick = async () => {
      try {
        const done = await api('pins/firmware', { board: screen.fromPins, display: screen.part || screen.setup.part, firmware: screen.firmware });
        lab.parts = done.parts;
        document.dispatchEvent(new CustomEvent('parts-changed'));
        const { boardChanged, refreshPlaced } = await import('./boardbuilder.js');
        await boardChanged(done.board);
        const updated = await refreshPlaced([done.board], done.part);
        toast(`${done.firmware} is the firmware of ${done.board} now${updated.length ? `; ${updated.join(', ')} on the schematic runs it` : ''}`);
      } catch (error) { toast(error.message, true); }
    };
  }
  const back = box.querySelector('[data-act="back"]');
  if (back) back.onclick = () => document.dispatchEvent(new CustomEvent('screen-done', { detail: { part: screen.part, firmware: screen.firmware || '' } }));
}

// the designer saved the screen (display-target.js): draw it again
window.addEventListener('message', (e) => {
  if (!screen || e.source !== $('ui-frame')?.contentWindow || e.data?.type !== 'embeddyn:display-saved') return;
  screenAction('render', 'draw');
});

function init() {
  $('ui-start').onclick = () => run('start', {}, () => toast('UI designer started'));
  $('ui-stop').onclick = () => run('stop');
  $('ui-check').onclick = () => refresh(true);
  $('ui-side').onclick = () => { side = !side; render(); };
  $('ui-reload').onclick = () => { if (status?.running) $('ui-frame').src = themed(screenUrl(status.url)); };
  $('ui-window').onclick = () => status?.url && window.open(themed(screenUrl(status.url)), '_blank', 'noopener');
  $('ui-folder').onclick = async () => {
    const folder = await pickPath({ mode: 'dir', start: status?.workspace || '', title: 'Folder to open in the designer' });
    if (folder) { screen = null; run('open', { folder: folder.trim() }, () => { $('ui-frame').src = themed(status.url); toast('Folder opened'); }); }
  };
  document.addEventListener('workspace', (e) => { if (e.detail === 'uidesign') refresh(); });
  autoStart('uidesign', () => status && !status.running && !busy && !(status.missing || []).some((m) => /^(node|python)/.test(m)), () => run('start'));
  if ($('ws-uidesign').classList.contains('active')) refresh();
}

init();
