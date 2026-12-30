// embeddyn Lab: the Bench workspace. The test bench (externals/pyontrust) runs as a child process of the Lab
// (gui/testbench.py) and shows here in a frame. A measurement of the real board, from the bench or any CSV, goes into the
// run history under the names of the project's signals, where it is compared with the emulated runs (runs.js).
import { api, emit, showModal, state as lab, themed, toast, on } from './store.js';
import { showWorkspace } from './studio.js';
import { autoStart, following, setupNote, setupText, startable, userStopped } from './setup.js';

const $ = (id) => document.getElementById(id);
const h = (tag, attrs = {}, ...children) => {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) if (k.startsWith('on')) node[k] = v; else if (v !== undefined && v !== null && v !== false) node.setAttribute(k, v);
  node.append(...children.flat().filter((c) => c !== null && c !== undefined && c !== false));
  return node;
};
let status = null, acting = false, busy = false, brought = false, compared = false, project = '';
// What the bench holds, by what one wants to do. The last entry is the optional Python module the tool needs.
const TOOLS = [
  ['Measure and test', [
    ['HIL Dashboard', 'runs a test profile; its limits give PASS or FAIL'],
    ['Lab Bench', 'supplies, loads and meters, set by hand', 'serial'],
    ['Oscilloscope', 'oscilloscope, spectrum and generator (Analog Discovery)'],
    ['CAN Bus', 'capture, send, decode and replay', 'can'],
    ['Thermal', 'a thermal camera: temperatures of the parts'],
    ['Microscopy · 3D Scan · Spectroscopy', 'cameras as instruments', 'cv2'],
    ['Diagnostic', 'what is plugged in, and whether it answers']]],
  ['Look at results', [
    ['CSV Plotter', 'recorded signals: explore, compare, export', 'pandas'],
    ['Test results', 'everything a test run left behind']]],
  ['Prepare', [
    ['FlowLab', 'a test built from connected blocks'],
    ['Configuration', 'profiles, benches and sets of limits'],
    ['Device registers', 'registers and messages of the board']]],
];
// The dashboard, not the bench's Home: in the Lab a measurement is what one comes for. Neither touches the hardware.
const page = () => `${themed(status.url)}#hil`;

function render() {
  const s = status;
  if (!s) return;
  busy = acting || s.starting;
  // only a missing Python blocks a start: what else is missing the Lab fetches and installs when it starts
  const blocked = !startable(s);
  $('tb-place-box').hidden = !(s.places || []).length;
  if (document.activeElement !== $('tb-place')) $('tb-place').replaceChildren(h('option', { value: '' }, 'this computer'), ...(s.places || []).map((p) => h('option', { value: p, selected: p === s.place ? '' : null }, p)));
  $('tb-place').disabled = busy;
  const installing = busy && (s.log || []).some((line) => line.startsWith('[deps] installing')) && !(s.log || []).some((line) => /^\[deps\] (installed|could not)/.test(line));
  $('tb-state').textContent = setupText(s) || (installing ? 'installing packages…' : busy ? 'starting…' : s.running ? 'running' : blocked ? 'setup needed' : !s.available || s.missing.length ? 'not set up yet' : 'stopped');
  $('tb-state').className = `pill ${s.running ? 'ok' : blocked ? 'err' : ''}`;
  $('tb-version').textContent = s.version ? `v${s.version}` : '';
  $('tb-start').disabled = busy || s.running || blocked;
  $('tb-stop').disabled = busy || !s.running;
  $('tb-reload').disabled = $('tb-open').disabled = !s.running;
  const frame = $('tb-frame');
  if (s.running && frame.dataset.src !== s.url) { frame.dataset.src = s.url; frame.src = page(); }
  if (!s.running && frame.dataset.src) { frame.dataset.src = ''; frame.src = 'about:blank'; }
  $('tb-empty').classList.toggle('hidden', s.running);
  const lacking = Object.keys(s.optional || {});
  $('tb-setup-state').textContent = !s.available ? '· not found' : s.missing.length ? '· something is missing'
    : lacking.length ? `· ${lacking.length} optional module${lacking.length > 1 ? 's' : ''} not installed` : '· complete';
  $('tb-setup-state').classList.toggle('danger-text', blocked);
  if (blocked) $('tb-setup-box').open = true;
  $('tb-tools').replaceChildren(...TOOLS.map(([group, tools]) => h('div', {}, h('h3', {}, group),
    tools.map(([name, use, needs]) => h('p', {}, h('b', {}, name), ` ${use}`,
      needs && lacking.includes(needs) && h('span', { class: 'pill warning', title: `Install the Python module ${needs} to use it: see Setup` }, `needs ${needs}`))))));
  const row = (name, ...value) => h('tr', {}, h('td', {}, name), h('td', {}, ...value));
  $('tb-setup').replaceChildren(h('table', { class: 'kv' },
    row('Source', h('code', {}, s.path || 'not found')), row('Python', h('code', {}, s.python)), row('Results', h('code', {}, s.data)),
    row('Modules', s.missing.length ? h('span', { class: 'danger-text' }, `missing ${s.missing.join(', ')}`) : 'complete'),
    ...Object.entries(s.optional || {}).map(([name, use]) => row('Optional', h('code', {}, name), ` is not installed: ${use}`))),
  ...(() => { const box = document.createElement('div'); box.innerHTML = setupNote(s, { toolchain: 'Python', manual: s.install }); return [...box.children]; })(),
  ...(Object.keys(s.optional || {}).length ? [h('p', { class: 'note' }, 'The bench installs these itself when it starts; a start after that has them.')] : []));
  $('tb-log').textContent = (s.log || []).join('\n');
  const list = s.measurements || [];
  $('tb-measured').replaceChildren(list.length ? h('table', { class: 'tb-list' }, list.map((m) => h('tr', { title: m.error || m.id },
    h('td', {}, h('b', {}, m.name), h('div', { class: 'small' }, new Date(m.time * 1000).toLocaleString([], { dateStyle: 'short', timeStyle: 'short' }),
      m.seconds ? ` · ${+m.seconds.toPrecision(3)} s` : '', m.simulated ? ' · simulated' : ''),
    (m.verdict || m.error) && h('span', { class: `pill ${m.verdict === 'PASS' && !m.error ? 'ok' : 'err'}` }, m.error ? 'error' : m.verdict)),
    h('td', {}, h('button', { title: 'Put it into the run history of the open project', onclick: () => bring({ id: m.id }) }, 'To Runs…')))))
    : h('p', { class: 'note', style: 'padding: 0 8px' }, 'None yet. Run a profile on the HIL Dashboard.'));
  // Another project has a path of its own: what was brought and compared belongs to the one before.
  const open = lab.graph?.path || lab.graph?.name || '';
  if (open !== project) { project = open; brought = compared = false; }
  // The path: every step with what to do, the one that is next marked.
  const steps = [
    ['Set up', blocked ? 'Something is missing: open Setup below' : 'pyontrust and its Python modules are there', !blocked],
    ['Start the bench', 'Press ▶ Start above: it runs next to the Lab', s.running || list.length > 0],
    ['Measure', 'HIL Dashboard: name a profile, press Start run. Or load a CSV from an oscilloscope', list.length > 0 || brought],
    ['Bring it into Runs', 'Press To Runs… and give each column the name of the project\'s signal', brought],
    ['Compare', compared ? 'Done: the measured run is beside an emulated one in Design › Runs' : 'Design › Runs: pick the measured and an emulated run to overlay them', compared]];
  const next = steps.findIndex((step) => !step[2]);
  $('tb-path').replaceChildren(...steps.map(([name, how, done], i) => h('li', { class: done ? 'done' : i === next ? 'next' : '', 'aria-current': i === next ? 'step' : null },
    h('b', {}, name), (i === next || (i === 4 && (brought || compared))) && h('span', {}, how))));
}

async function refresh(full = false) {
  try { status = await api(`bench${full ? '?refresh=1' : ''}`); } catch (error) { toast(`Bench: ${error.message}`, true); }
  render();
}

async function act(action) {
  acting = true;
  userStopped('bench', action === 'stop');
  render();
  // a start may first install packages, for minutes: the step and the output are shown as they go
  const followed = action === 'start' ? following('bench', (now) => { if (acting) { status = now; render(); } }) : () => {};
  try { await api(`bench/${action}`, {}); } catch (error) { toast(error.message, true); }
  followed();
  acting = false;
  await refresh();
}

/** Name the columns of a measurement as the project does, and put it into the run history. */
async function bring(source) {
  if (!lab.graph) return toast('Open the project of this board first: the measurement is compared with its runs', true);
  try {
    const found = await api('bench/measured', source), names = Object.keys(lab.graph.signals || {}).sort();
    const rows = found.names.map((column) => {
      const as = h('input', { list: 'tb-names', value: column, 'aria-label': `Signal for ${column}` });
      const factor = h('input', { value: '1', inputmode: 'decimal', 'aria-label': `Factor for ${column}` });
      const unit = h('input', { value: found.units[column] || '', 'aria-label': `Unit of ${column}` });
      return { column, as, factor, unit, row: h('tr', {}, h('td', {}, h('code', {}, column)), h('td', {}, as), h('td', {}, factor), h('td', {}, unit)) };
    });
    const start = h('input', { value: String(+found.from.toPrecision(9)), inputmode: 'decimal', style: 'width: 110px' });
    const problem = h('p', { class: 'note danger-text' });
    const number = (field, what) => { const v = Number(field.value.trim().replace(',', '.')); if (!field.value.trim() || !Number.isFinite(v)) throw new Error(`${what}: "${field.value}" is not a number`); return v; };
    const put = h('button', { class: 'primary' }, 'Put into Runs');
    put.onclick = async () => {
      problem.textContent = '';
      put.disabled = true;
      try {
        const signals = Object.fromEntries(rows.map((r) => [r.column, { as: r.as.value.trim(), factor: number(r.factor, r.column), unit: r.unit.value.trim() }]));
        const kept = await api('bench/measured', { ...source, graph: lab.graph, signals, start: number(start, 'Start') });
        brought = true;
        render();
        $('modal-close').click();
        showWorkspace('design');
        document.querySelector('[data-dock="runs"]').click();
        emit('run-kept', kept.run);
        toast(`${found.title} is in Runs`);
      } catch (error) { problem.textContent = error.message; }
      put.disabled = false;
    };
    showModal(`${found.title}: ${found.rows} samples, ${+found.from.toPrecision(4)} to ${+found.to.toPrecision(4)} s`, h('div', {},
      found.error && h('p', { class: 'note danger-text' }, `This test ended with an error: ${found.error}`), found.note && h('p', { class: 'note' }, found.note),
      h('p', { class: 'note' }, 'Give each column the name of the project\'s signal it is to be compared with. An empty name leaves it out. The value is multiplied by the factor, so 1000 makes mA of A.'),
      h('table', { class: 'tb-signals' }, h('tr', {}, ['Measured', 'Signal of the project', 'Factor', 'Unit'].map((t) => h('th', {}, t))), rows.map((r) => r.row)),
      h('datalist', { id: 'tb-names' }, names.map((n) => h('option', { value: n }))),
      h('p', {}, h('label', {}, 'The run starts at ', start, ' s of the measurement')), problem, put));
  } catch (error) { toast(error.message, true); }
}

$('tb-start').onclick = () => act('start');
$('tb-stop').onclick = () => act('stop');
$('tb-place').onchange = async () => {
  const to = $('tb-place').value;
  $('tb-place').blur();
  try { await api('bench/place', { place: to }); } catch (error) { toast(error.message, true); }
  await refresh(true);
};
$('tb-check').onclick = () => refresh(true);
$('tb-reload').onclick = () => { const frame = $('tb-frame'); frame.src = 'about:blank'; setTimeout(() => { frame.src = page(); }, 50); };
$('tb-open').onclick = () => window.open(page(), '_blank', 'noopener');
$('tb-file').onclick = () => $('tb-csv').click();
$('tb-csv').onchange = async (e) => {
  const file = e.target.files[0];
  e.target.value = '';
  if (file) await bring({ name: file.name, csv: await file.text() });
};
on('runs-compared', (what) => { if (what?.measured && !compared) { compared = brought = true; render(); } });
document.addEventListener('workspace', (e) => { if (e.detail === 'bench') refresh(); });
autoStart('bench', { status: () => status, busy: () => acting, start: () => act('start'), refresh });
let ticks = 0;
setInterval(() => { if ($('ws-bench').classList.contains('active') && (!acting || status?.setup) && !document.hidden && (status?.starting || status?.setup || (status?.running && ++ticks % 4 === 0))) refresh(); }, 1200);
if ($('ws-bench').classList.contains('active')) refresh();
