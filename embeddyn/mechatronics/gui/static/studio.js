// embeddyn Lab: the Studio workspaces (Monitor, RF / EMC, Firmware RE, Emulation, Catalog, Logs, Settings) and the
// workspace shell (activity bar, status bar). The workspace code comes from the Local Studio (embeddyn.local); its API
// is served by the Lab under /api/studio (see gui/studio.py).
import { detachedWs, formatValue, labTheme, setTheme, state as lab, toast } from './store.js';
import * as monitor from './monitor.js';
import * as watch from './watch.js';
import { sc as scan } from './scan.js';
import * as catalogue from './catalogviews.js';
import { viewSwitch } from './partviews.js';
import { cameraFor, orbit, paint, patternFor, primBodies } from './render3d.js';

const state = {
  health: null,
  components: [],
  assets: [],
  sessions: [],
  firmwareReport: null,
  reportTab: 'summary',
  logs: [],
  rfCapabilities: null,
  rfTouchstone: null,
  rfNoise: null,
  rfPatch: null,
  rfPatchDirty: false,
  rfS11Dirty: false,
  rfNoiseDirty: false,
  loaded: false,
};

const colors = ['#3fa7d6', '#e3a12f', '#4caf6a', '#e5484d', '#a78bfa', '#2dd4bf', '#f97316', '#94a3b8'];
const $ = (selector) => document.querySelector(selector);
const $$ = (selector) => [...document.querySelectorAll(selector)];

async function api(path, options = {}) {
  const headers = new Headers(options.headers || {});
  if (options.body && !(options.body instanceof FormData) && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json');
  }
  const response = await fetch(path.replace(/^\/api\//, '/api/studio/'), { ...options, headers });
  if (!response.ok) {
    let detail = `${response.status} ${response.statusText}`;
    try { const body = await response.json(); detail = body.detail || body.error || detail; } catch (_) {}
    throw new Error(detail);
  }
  const type = response.headers.get('content-type') || '';
  return type.includes('application/json') ? response.json() : response.text();
}

// The Lab project's parts, for the RF view's noise-source heuristics.
function studioGraphNodes() {
  return (lab.graph?.nodes || []).map((node) => ({
    label: node.label || node.id, kind: node.kind || '', bus: node.part || '', componentId: node.part || '',
  }));
}

function escapeHtml(value) {
  return String(value ?? '').replace(/[&<>'"]/g, character => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', "'": '&#39;', '"': '&quot;'
  })[character]);
}

function formatTime(timestamp) {
  return timestamp === null || timestamp === undefined ? '—' : new Date(Number(timestamp) * 1000).toLocaleString();
}


function formatBytes(value) {
  if (value < 1024) return `${value} B`;
  if (value < 1024 ** 2) return `${(value / 1024).toFixed(1)} KiB`;
  return `${(value / 1024 ** 2).toFixed(1)} MiB`;
}

async function loadAssets() {
  state.assets = await api('/api/assets?limit=1000');
  const options = '<option value="">None</option>' + state.assets.map(asset => `<option value="${asset.id}">${escapeHtml(asset.name)} (${formatBytes(asset.size)})</option>`).join('');
  ['#firmwareAsset', '#compareAsset', '#logFirmware', '#sessionFirmware', '#sessionPlatform', '#sessionScript', '#rfTouchstoneAsset', '#rfWaveformAsset'].forEach(selector => { const list = $(selector), kept = list.value; list.innerHTML = options; if ([...list.options].some((o) => o.value === kept)) list.value = kept; });      // what was chosen stays chosen
  const svd = $('#firmwareSvd'), kept = svd.value;
  svd.innerHTML = '<option value="">None</option>' + state.assets.filter(asset => /\.svd$/i.test(asset.name)).map(asset => `<option value="${asset.id}">${escapeHtml(asset.name)}</option>`).join('');
  if ([...svd.options].some(option => option.value === kept)) svd.value = kept;
}

function installMonitorEvents() {
  $('#injectPoint').addEventListener('click', injectPoint);
  monitor.install({ api, active: () => $('#ws-monitor').classList.contains('active'), drawOther: drawPlot });
  watch.install({ api, active: () => $('#ws-monitor').classList.contains('active'), assets: () => state.assets,
    attached: async (id) => { await loadSessions(); $('#monitorSession').value = id; monitor.reload(); } });
}

/** The Monitor opens on a session that runs, when none is chosen. */
function openMonitor() {
  const list = $('#monitorSession');
  if (!list.value) list.value = state.sessions.find(session => session.status === 'running')?.id || '';
  monitor.reload();
}

async function injectPoint() {
  const sessionId = $('#monitorSession').value;
  if (!sessionId) return toast('Select a session first', true);
  try {
    await api(`/api/sessions/${sessionId}/telemetry`, {
      method: 'POST',
      body: JSON.stringify({ points: [{ channel: $('#injectChannel').value, value: Number($('#injectValue').value), kind: $('#injectKind').value }] }),
    });
  } catch (error) { toast(error.message, true); }
}

function canvasContext() {
  const canvas = $('#plotCanvas');
  const rect = canvas.getBoundingClientRect();
  const ratio = window.devicePixelRatio || 1;
  canvas.width = Math.max(1, Math.floor(rect.width * ratio));
  canvas.height = Math.max(1, Math.floor(rect.height * ratio));
  const context = canvas.getContext('2d');
  context.setTransform(ratio, 0, 0, ratio, 0, 0);
  return { canvas, context, width: rect.width, height: rect.height };
}

// Bar plot, histogram and spectrum; what runs over the time is drawn by monitor.js.
let colorOf = (name, index) => colors[index % colors.length];
function drawPlot(plot, color) {
  colorOf = color;
  const { context: ctx, width, height } = canvasContext();
  ctx.fillStyle = '#0c0e11'; ctx.fillRect(0, 0, width, height);
  drawGrid(ctx, width, height);
  if (plot.mode === 'bar') drawBars(ctx, width, height, plot.labels || [], plot.values || []);
  else if (plot.mode === 'histogram') drawHistograms(ctx, width, height, plot.series || []);
  else if (plot.mode === 'spectrum') drawSpectrum(ctx, width, height, plot.series || []);
}

function drawGrid(ctx, width, height) {
  ctx.strokeStyle = 'rgba(90,120,150,.18)'; ctx.lineWidth = 1;
  for (let x = 45; x < width - 10; x += Math.max(40, (width - 55) / 10)) { ctx.beginPath(); ctx.moveTo(x, 10); ctx.lineTo(x, height - 30); ctx.stroke(); }
  for (let y = 10; y < height - 30; y += Math.max(30, (height - 40) / 8)) { ctx.beginPath(); ctx.moveTo(45, y); ctx.lineTo(width - 10, y); ctx.stroke(); }
}

function drawLineSeries(ctx, width, height, series) {
  const numeric = series.flatMap(item => item.y.map((value, index) => ({ x: Number(item.x[index]), y: Number(value) })).filter(point => Number.isFinite(point.x) && Number.isFinite(point.y)));
  if (!numeric.length) return;
  let minX = Infinity, maxX = -Infinity, minY = Infinity, maxY = -Infinity;      // a loop: a long record is too many arguments for Math.min
  for (const { x, y } of numeric) { minX = Math.min(minX, x); maxX = Math.max(maxX, x); minY = Math.min(minY, y); maxY = Math.max(maxY, y); }
  if (minY === maxY) { minY -= 1; maxY += 1; }
  if (minX === maxX) { minX -= 1; maxX += 1; }
  series.forEach((item, colorIndex) => {
    ctx.strokeStyle = colorOf(item.channel, colorIndex); ctx.lineWidth = 1.7; ctx.beginPath();
    let started = false;
    const dots = [];
    item.y.forEach((raw, index) => {
      const xValue = Number(item.x[index]), yValue = Number(raw);
      if (!Number.isFinite(xValue) || !Number.isFinite(yValue)) return;
      const x = 45 + ((xValue - minX) / Math.max(maxX - minX, 1e-9)) * (width - 60);
      const y = 10 + (1 - (yValue - minY) / (maxY - minY)) * (height - 45);
      if (!started) { ctx.moveTo(x, y); started = true; } else ctx.lineTo(x, y);
      if (item.y.length <= 60) dots.push([x, y]);
    });
    ctx.stroke();
    ctx.fillStyle = ctx.strokeStyle;                       // few points: show each (a line needs two)
    for (const [x, y] of dots) { ctx.beginPath(); ctx.arc(x, y, 2.6, 0, 2 * Math.PI); ctx.fill(); }
  });
  drawAxisLabels(ctx, width, height, minX, maxX, minY, maxY);
}

function drawBars(ctx, width, height, labels, values) {
  const numeric = values.map(Number); const max = Math.max(...numeric.map(value => Math.abs(value)), 1);
  const barWidth = (width - 65) / Math.max(labels.length, 1);
  numeric.forEach((value, index) => {
    const x = 50 + index * barWidth + 4; const h = Math.abs(value) / max * (height - 70); const y = height - 35 - h;
    ctx.fillStyle = colorOf(labels[index], index); ctx.fillRect(x, y, Math.max(3, barWidth - 8), h);
    ctx.fillStyle = '#90a2b7'; ctx.font = '11px sans-serif'; ctx.fillText(labels[index].slice(0, 14), x, height - 15);
  });
}

function drawHistograms(ctx, width, height, series) {
  if (!series.length) return;
  const maxCount = Math.max(1, ...series.flatMap(item => item.counts));
  let low = Math.min(...series.map(item => item.edges[0])), high = Math.max(...series.map(item => item.edges.at(-1)));     // one axis for all
  if (low === high) { low -= 1; high += 1; }
  const place = (value) => 45 + (value - low) / (high - low) * (width - 60);
  series.forEach((item, colorIndex) => {
    ctx.fillStyle = `${colorOf(item.channel, colorIndex)}88`;
    item.counts.forEach((value, index) => {
      const h = value / maxCount * (height - 55), x = place(item.edges[index]);
      ctx.fillRect(x, height - 35 - h, Math.max(1, place(item.edges[index + 1]) - x - 1), h);
    });
  });
  ctx.fillStyle = '#90a2b7'; ctx.font = '10px sans-serif'; ctx.textAlign = 'center';
  for (let i = 0; i <= 8; i++) { const value = low + (high - low) * i / 8; ctx.fillText(String(+value.toPrecision(4)), Math.min(width - 24, place(value)), height - 14); }
  ctx.textAlign = 'left'; ctx.fillText(`${maxCount} points`, 48, 18);
}

function drawSpectrum(ctx, width, height, series) {
  const lineSeries = series.map(item => ({ channel: item.channel, x: item.frequency, y: item.magnitude }));
  drawLineSeries(ctx, width, height, lineSeries);
}

function drawAxisLabels(ctx, width, height, minX, maxX, minY, maxY) {
  ctx.fillStyle = '#90a2b7'; ctx.font = '10px sans-serif';
  ctx.fillText(maxY.toPrecision(4), 4, 16); ctx.fillText(minY.toPrecision(4), 4, height - 32);
  ctx.fillText(formatValue(minX, 'Hz'), 45, height - 12);
  ctx.textAlign = 'right'; ctx.fillText(formatValue(maxX, 'Hz'), width - 10, height - 12); ctx.textAlign = 'left';
}

async function loadRFCapabilities() {
  try {
    state.rfCapabilities = await api('/api/rf/capabilities');
    const labels = {
      builtin: 'Built-in', openems: 'openEMS', scikit_rf: 'scikit-rf', nec2c: 'NEC2'
    };
    $('#rfCapabilities').innerHTML = Object.entries(state.rfCapabilities).map(([name, item]) =>
      `<span class="pill ${item.available ? 'ok' : ''}" title="${escapeHtml(item.purpose || '')}">${escapeHtml(labels[name] || name)}: ${item.available ? 'ready' : 'optional'}</span>`
    ).join('');
    renderRFConstruction();
    renderRFDashboard();
  } catch (error) {
    $('#rfCapabilities').innerHTML = `<span class="pill warning">RF capability check failed</span>`;
  }
}

/** The theme button of the top bar. The choice is kept in the browser (theme.js applies it before the page is drawn),
 *  the framed tools follow it (setTheme), and so do the Lab's other windows. */
function installThemeButton() {
  const button = $('#btn-theme');
  const show = () => { button.title = labTheme() === 'light' ? 'Dark theme' : 'Light theme'; button.setAttribute('aria-pressed', String(labTheme() === 'light')); };
  const apply = (theme) => { setTheme(theme); show(); window.dispatchEvent(new Event('resize')); };   // plots are drawn again in the new colours
  button.addEventListener('click', () => {
    const theme = labTheme() === 'light' ? 'dark' : 'light';
    try { localStorage.setItem('embeddynLabTheme', theme); } catch { /* a private window: for this visit only */ }
    apply(theme);
  });
  window.addEventListener('storage', (e) => { if (e.key === 'embeddynLabTheme' && (e.newValue === 'light' || e.newValue === 'dark') && e.newValue !== labTheme()) apply(e.newValue); });
  show();
}

function installRFEvents() {
  const part = (name) => {
    $('#rf').dataset.part = name;
    for (const b of document.querySelectorAll('#rfParts button')) { b.classList.toggle('active', b.dataset.part === name); b.setAttribute('aria-selected', String(b.dataset.part === name)); }
    try { localStorage.setItem('embeddynRfPart', name); } catch { /* private window */ }
    window.dispatchEvent(new Event('resize'));       // a plot that was hidden had no size to be drawn at
  };
  $('#rfParts').addEventListener('click', (e) => { const b = e.target.closest('button'); if (b) part(b.dataset.part); });
  { const last = localStorage.getItem('embeddynRfPart'); part(['match', 'noise', 'patch'].includes(last) ? last : 'match'); }
  $('#rfStoreAsset').addEventListener('click', storeRFAsset);
  $('#rfAnalyzeTouchstone').addEventListener('click', analyzeRFTouchstone);
  $('#rfPatchSeed').addEventListener('click', generateRFPatchSeed);
  $('#rfPatchOpenEMS').addEventListener('click', downloadRFPatchModel);
  $('#rfApplyTuning').addEventListener('click', applyRFPatchTuning);
  $('#rfAnalyzeWaveform').addEventListener('click', analyzeRFAssetNoise);
  $('#rfAnalyzeSession').addEventListener('click', analyzeRFSessionNoise);
  ['#rfPatchEr','#rfPatchH','#rfPatchLoss','#rfPatchWidth','#rfPatchLength','#rfPatchFeed','#rfTargetMHz'].forEach(selector => {
    $(selector)?.addEventListener('input', () => {
      if (state.rfPatch) state.rfPatchDirty = true;
      if (selector === '#rfTargetMHz' && state.rfTouchstone) state.rfS11Dirty = true;
      renderRFConstruction(); renderRFDashboard();
      if (state.rfTouchstone && selector === '#rfTargetMHz') { drawRFS11Chart(state.rfTouchstone); drawRFSmithChart(state.rfTouchstone); }
    });
  });
  ['#rfReturnLoss','#rfZ0'].forEach(selector => $(selector)?.addEventListener('input', () => {
    if (state.rfTouchstone) state.rfS11Dirty = true;
    renderRFDashboard();
    if (state.rfTouchstone) drawRFS11Chart(state.rfTouchstone);
  }));
  $('#rfAnalyzeSpectrum').addEventListener('click', analyzeRFSpectrum);
  $('#rfLimitLine').addEventListener('change', chooseRFLimit);
  loadRFLimits();
  ['#rfLimitMask','#rfCorrection','#rfLevelUnit','#rfImpedance','#rfValueUnit','#rfSampleRate'].forEach(selector => $(selector)?.addEventListener('input', () => {
    if (state.rfNoise) state.rfNoiseDirty = true;
    if (state.rfNoise) drawRFNoiseSpectrum(state.rfNoise);
    renderRFDashboard();
  }));
}


function rfPatchPayload(includeGeometry = true) {
  const targetMHz = Number($('#rfTargetMHz').value);
  const epsilonR = Number($('#rfPatchEr').value);
  const thicknessMm = Number($('#rfPatchH').value);
  const lossTangent = Number($('#rfPatchLoss').value);
  if (!Number.isFinite(targetMHz) || targetMHz <= 0) throw new Error('Target frequency must be positive');
  if (!Number.isFinite(epsilonR) || epsilonR <= 1) throw new Error('Patch εr must be greater than 1');
  if (!Number.isFinite(thicknessMm) || thicknessMm <= 0) throw new Error('Substrate thickness must be positive');
  const payload = {
    target_frequency_hz: targetMHz * 1e6,
    dielectric_constant: epsilonR,
    substrate_thickness_m: thicknessMm * 1e-3,
    loss_tangent: Number.isFinite(lossTangent) && lossTangent >= 0 ? lossTangent : 0.002,
    reference_impedance_ohms: Number($('#rfZ0').value) || 50,
  };
  if (includeGeometry) {
    const width = Number($('#rfPatchWidth').value);
    const length = Number($('#rfPatchLength').value);
    const feed = Number($('#rfPatchFeed').value);
    if (Number.isFinite(width) && width > 0) payload.width_m = width * 1e-3;
    if (Number.isFinite(length) && length > 0) payload.length_m = length * 1e-3;
    if ($('#rfPatchFeed').value.trim() && Number.isFinite(feed)) payload.feed_offset_m = feed * 1e-3;
  }
  return payload;
}

async function generateRFPatchSeed() {
  try {
    state.rfPatch = await api('/api/rf/patch/seed', { method: 'POST', body: JSON.stringify(rfPatchPayload(false)) });
    state.rfPatchDirty = false;
    $('#rfPatchWidth').value = (Number(state.rfPatch.patch_width_m) * 1e3).toFixed(3);
    $('#rfPatchLength').value = (Number(state.rfPatch.patch_length_m) * 1e3).toFixed(3);
    $('#rfPatchFeed').value = (Number(state.rfPatch.feed_offset_m) * 1e3).toFixed(3);
    renderRFPatchGeometry(state.rfPatch);
    renderRFConstruction();
    renderRFDashboard();
  } catch (error) { toast(error.message, true); }
}

async function downloadRFPatchModel() {
  try {
    const result = await api('/api/rf/patch/openems-script', { method: 'POST', body: JSON.stringify(rfPatchPayload(true)) });
    state.rfPatch = result.geometry;
    state.rfPatchDirty = false;
    renderRFPatchGeometry(result.geometry);
    renderRFConstruction();
    renderRFDashboard();
    const link = document.createElement('a');
    const url = URL.createObjectURL(new Blob([result.script], { type: 'text/x-python;charset=utf-8' }));
    link.href = url;
    link.download = result.filename || 'embeddyn_openems_patch.py';
    link.click();
    URL.revokeObjectURL(url);
    toast('openEMS patch model generated');
  } catch (error) { toast(error.message, true); }
}

function applyRFPatchTuning() {
  const tuning = state.rfTouchstone?.tuning;
  if (!tuning || !Number.isFinite(Number(tuning.geometry_scale))) return toast('Analyze S11 at a target frequency first', true);
  let lengthMm = Number($('#rfPatchLength').value);
  if (!Number.isFinite(lengthMm) || lengthMm <= 0) {
    lengthMm = Number(state.rfPatch?.patch_length_m) * 1e3;
  }
  if (!Number.isFinite(lengthMm) || lengthMm <= 0) return toast('Calculate a patch seed first', true);
  const updated = lengthMm * Number(tuning.geometry_scale);
  $('#rfPatchLength').value = updated.toFixed(3);
  const direction = Number(tuning.geometry_change_percent) >= 0 ? 'lengthened' : 'shortened';
  state.rfPatchDirty = true;
  renderRFConstruction();
  renderRFDashboard();
  toast(`Patch resonant length ${direction} to ${updated.toFixed(3)} mm; re-run openEMS`);
}

function renderRFPatchGeometry(geometry) {
  $('#rfPatchGeometry').classList.remove('empty-state');
  const warnings = geometry.warnings || [];
  $('#rfPatchGeometry').innerHTML = `<table>
    <tr><th>Patch W × L</th><td>${(Number(geometry.patch_width_m)*1e3).toFixed(3)} × ${(Number(geometry.patch_length_m)*1e3).toFixed(3)} mm</td></tr>
    <tr><th>Feed offset</th><td>${(Number(geometry.feed_offset_m)*1e3).toFixed(3)} mm along resonant length</td></tr>
    <tr><th>Effective εr</th><td>${Number(geometry.effective_dielectric_constant).toFixed(4)}</td></tr>
    <tr><th>Substrate / ground seed</th><td>${(Number(geometry.substrate_width_m)*1e3).toFixed(2)} × ${(Number(geometry.substrate_length_m)*1e3).toFixed(2)} mm</td></tr>
    <tr><th>Full-wave sweep</th><td>${formatFrequency(geometry.sweep_low_hz)} – ${formatFrequency(geometry.sweep_high_hz)} · ${geometry.sweep_points} points</td></tr>
  </table><ul>${warnings.map(item => `<li>${escapeHtml(item)}</li>`).join('')}</ul>`;
  renderRFConstruction();
  renderRFDashboard();
}

async function storeRFAsset() {
  const file = $('#rfUpload').files[0];
  if (!file) return toast('Choose an RF/Touchstone/waveform file', true);
  const form = new FormData();
  form.append('file', file);
  try {
    const asset = await api('/api/assets', { method: 'POST', body: form });
    await loadAssets();
    if (/\.s\d+p$/i.test(file.name)) $('#rfTouchstoneAsset').value = String(asset.id);
    else $('#rfWaveformAsset').value = String(asset.id);
    toast('RF asset stored locally');
  } catch (error) { toast(error.message, true); }
}

function parseRFLimitMask() {
  const raw = $('#rfLimitMask').value.trim();
  if (!raw) return [];
  const value = JSON.parse(raw);
  if (!Array.isArray(value)) throw new Error('Limit mask must be a JSON list');
  return value;
}

async function loadRFLimits() {
  try { state.rfLimits = await api('/api/rf/limits'); } catch (_) { state.rfLimits = []; }
  $('#rfLimitLine').insertAdjacentHTML('beforeend', state.rfLimits.map((line) => `<option value="${escapeHtml(line.id)}">${escapeHtml(line.title)}</option>`).join(''));
}

/** A published line fills the mask field, so what is compared is always what is shown there. */
function chooseRFLimit() {
  const line = (state.rfLimits || []).find((item) => item.id === $('#rfLimitLine').value);
  $('#rfLimitMask').value = line ? JSON.stringify(line.points) : '';
  $('#rfLimitNote').textContent = line ? `${line.source}, ${line.detector}, ${line.setup}, read ${line.read_on}. ${line.unit === 'dBuV/m' ? 'For a measured field, not for a waveform.' : 'Compares only with a signal taken at that LISN.'}` : '';
  $('#rfLimitMask').dispatchEvent(new Event('input'));
}

async function analyzeRFSpectrum() {
  const assetId = Number($('#rfWaveformAsset').value);
  if (!assetId) return toast('Select the CSV file of the analyzer as Waveform asset', true);
  try {
    state.rfNoise = await api('/api/rf/spectrum', { method: 'POST', body: JSON.stringify({ asset_id: assetId, level_unit: $('#rfLevelUnit').value,
      correction_db: Number($('#rfCorrection').value) || 0, impedance_ohms: Number($('#rfImpedance').value) || 50, limit_mask: parseRFLimitMask() }) });
    state.rfNoiseDirty = false;
    renderRFNoise(state.rfNoise);
  } catch (error) { toast(error.message, true); }
}

async function analyzeRFTouchstone() {
  const assetId = Number($('#rfTouchstoneAsset').value);
  if (!assetId) return toast('Select a Touchstone asset', true);
  const targetMHz = Number($('#rfTargetMHz').value);
  const payload = {
    asset_id: assetId,
    target_frequency_hz: Number.isFinite(targetMHz) && targetMHz > 0 ? targetMHz * 1e6 : null,
    return_loss_threshold_db: Number($('#rfReturnLoss').value) || 10,
    reference_impedance_ohms: Number($('#rfZ0').value) || 50,
  };
  try {
    state.rfTouchstone = await api('/api/rf/touchstone/analyze', { method: 'POST', body: JSON.stringify(payload) });
    state.rfS11Dirty = false;
    renderRFTouchstone(state.rfTouchstone);
  } catch (error) { toast(error.message, true); }
}

async function analyzeRFAssetNoise() {
  const assetId = Number($('#rfWaveformAsset').value);
  if (!assetId) return toast('Select a waveform CSV asset', true);
  try {
    const sampleRate = Number($('#rfSampleRate').value);
    const payload = {
      asset_id: assetId,
      sample_rate_hz: Number.isFinite(sampleRate) && sampleRate > 0 ? sampleRate : null,
      value_unit: $('#rfValueUnit').value.trim() || 'V',
      impedance_ohms: Number($('#rfImpedance').value) || 50,
      limit_mask: parseRFLimitMask(),
    };
    state.rfNoise = await api('/api/rf/noise/asset', { method: 'POST', body: JSON.stringify(payload) });
    state.rfNoiseDirty = false;
    renderRFNoise(state.rfNoise);
  } catch (error) { toast(error.message, true); }
}

async function analyzeRFSessionNoise() {
  const sessionId = $('#rfSession').value;
  const channel = $('#rfChannel').value.trim();
  if (!sessionId || !channel) return toast('Select a session and enter one telemetry channel', true);
  try {
    const payload = {
      session_id: sessionId,
      channel,
      value_unit: $('#rfValueUnit').value.trim() || 'V',
      impedance_ohms: Number($('#rfImpedance').value) || 50,
      limit_mask: parseRFLimitMask(),
    };
    state.rfNoise = await api('/api/rf/noise/session', { method: 'POST', body: JSON.stringify(payload) });
    state.rfNoiseDirty = false;
    renderRFNoise(state.rfNoise);
  } catch (error) { toast(error.message, true); }
}

function formatFrequency(value) {
  const hz = Number(value);
  if (!Number.isFinite(hz)) return '—';
  if (Math.abs(hz) >= 1e9) return `${(hz / 1e9).toFixed(4)} GHz`;
  if (Math.abs(hz) >= 1e6) return `${(hz / 1e6).toFixed(4)} MHz`;
  if (Math.abs(hz) >= 1e3) return `${(hz / 1e3).toFixed(3)} kHz`;
  return `${hz.toFixed(2)} Hz`;
}

function formatEngineering(value, unit = '') {
  const number = Number(value);
  if (!Number.isFinite(number)) return '—';
  const prefixes = [[1e9,'G'],[1e6,'M'],[1e3,'k'],[1,''],[1e-3,'m'],[1e-6,'µ'],[1e-9,'n'],[1e-12,'p']];
  const scale = prefixes.find(([limit]) => Math.abs(number) >= limit) || prefixes[prefixes.length - 1];
  return `${(number / scale[0]).toPrecision(4)} ${scale[1]}${unit}`;
}

function rfStatusClass(level) {
  return ['good', 'warning', 'danger'].includes(level) ? level : 'neutral';
}

function rfSetBadge(selector, label, level = 'neutral') {
  const element = $(selector);
  if (!element) return;
  element.textContent = label;
  element.className = `rf-status-badge ${rfStatusClass(level)}`;
}

function rfMatchAssessment(report = state.rfTouchstone) {
  if (state.rfS11Dirty && report) return { level: 'warning', label: 'S11 inputs changed', detail: 'Re-run S11 analysis to refresh target/matching metrics.' };
  const target = report?.target;
  if (!target || !Number.isFinite(Number(target.s11_db))) {
    return { level: 'neutral', label: 'Waiting for S11', detail: 'Import or simulate a Touchstone result.' };
  }
  const s11 = Number(target.s11_db);
  const vswr = Number(target.vswr);
  const goal = Math.abs(Number($('#rfReturnLoss')?.value) || 10);
  if (s11 <= -(goal + 5)) return { level: 'good', label: 'Excellent match', detail: `${s11.toFixed(1)} dB · VSWR ${Number.isFinite(vswr) ? vswr.toFixed(2) : '—'}` };
  if (s11 <= -goal) return { level: 'good', label: 'Target met', detail: `${s11.toFixed(1)} dB · VSWR ${Number.isFinite(vswr) ? vswr.toFixed(2) : '—'}` };
  if (s11 <= -(goal * 0.6)) return { level: 'warning', label: 'Marginal match', detail: `${s11.toFixed(1)} dB · improve feed/matching` };
  return { level: 'danger', label: 'Poor match', detail: `${s11.toFixed(1)} dB · significant reflected power` };
}

function rfResonanceAssessment(report = state.rfTouchstone) {
  if (state.rfS11Dirty && report) return { level: 'warning', label: 'Target changed', detail: 'Re-run S11 analysis before using resonance correction.' };
  const best = report?.best_match;
  const targetHz = Number($('#rfTargetMHz')?.value) * 1e6;
  if (!best || !Number.isFinite(Number(best.frequency_hz)) || !Number.isFinite(targetHz) || targetHz <= 0) {
    return { level: 'neutral', label: 'Not evaluated', detail: 'Target and measured resonance will be compared.' };
  }
  const delta = (Number(best.frequency_hz) - targetHz) / targetHz * 100;
  const abs = Math.abs(delta);
  const direction = delta > 0 ? 'high' : delta < 0 ? 'low' : 'on target';
  if (abs <= 0.5) return { level: 'good', label: 'Resonance on target', detail: `${delta >= 0 ? '+' : ''}${delta.toFixed(2)}% · ${formatFrequency(best.frequency_hz)}` };
  if (abs <= 3) return { level: 'warning', label: `Resonance ${direction}`, detail: `${delta >= 0 ? '+' : ''}${delta.toFixed(2)}% · tune resonant length` };
  return { level: 'danger', label: `Resonance ${direction}`, detail: `${delta >= 0 ? '+' : ''}${delta.toFixed(2)}% · geometry correction needed` };
}

function rfNoiseAssessment(report = state.rfNoise) {
  if (state.rfNoiseDirty && report) return { level: 'warning', label: 'Noise inputs changed', detail: 'Re-run FFT to recalculate peaks and mask margin.' };
  if (!report) return { level: 'neutral', label: 'Waiting for FFT', detail: 'Add a waveform and optional engineering mask.' };
  const checked = report.limit_exceedances || [];
  const exceeded = checked.filter(item => item.exceeds);
  if (exceeded.length) {
    const worst = Math.min(...exceeded.map(item => Number(item.margin_db)).filter(Number.isFinite));
    return { level: 'danger', label: `${exceeded.length} mask exceedance${exceeded.length === 1 ? '' : 's'}`, detail: Number.isFinite(worst) ? `Worst margin ${worst.toFixed(1)} dB` : 'Engineering mask exceeded' };
  }
  if (checked.length) {
    const margin = Math.min(...checked.map(item => Number(item.margin_db)).filter(Number.isFinite));
    // a bench look and the test house differ by several dB: less than 10 dB is no reason to relax
    const tight = margin < 10;
    return { level: tight ? 'warning' : 'good', label: margin < 3 ? 'Almost no EMI headroom' : tight ? 'Low EMI headroom' : 'Mask clear',
      detail: Number.isFinite(margin) ? `Minimum peak margin +${margin.toFixed(1)} dB${tight ? '; aim for 10 dB before a formal test' : ''}` : 'No peak exceeds the mask' };
  }
  return { level: 'neutral', label: 'Spectrum mapped', detail: `${(report.peaks || []).length} dominant peaks · add a mask for margin` };
}

function renderRFDashboard() {
  const match = rfMatchAssessment();
  const resonance = rfResonanceAssessment();
  const noise = rfNoiseAssessment();
  const openemsReady = Boolean(state.rfCapabilities?.openems?.available);
  const construction = state.rfPatch
    ? (state.rfPatchDirty
      ? { level: 'warning', label: 'Geometry edited', detail: 'Recalculate/export the model before treating it as the current full-wave seed.' }
      : { level: openemsReady ? 'good' : 'warning', label: openemsReady ? 'Full-wave ready' : 'Geometry ready', detail: openemsReady ? 'openEMS solver is available for the next iteration.' : 'Install/sync openEMS for full-wave verification.' })
    : { level: 'neutral', label: 'Seed model', detail: 'Use actual stack-up values before fabrication.' };
  const cards = [
    ['◎', 'Target match', match],
    ['↔', 'Resonance placement', resonance],
    ['⌁', 'EMI headroom', noise],
    ['◇', 'Construction confidence', construction],
  ];
  $('#rfOverviewStats').innerHTML = cards.map(([icon, title, assessment]) => `
    <article class="rf-kpi-card ${rfStatusClass(assessment.level)}" title="${escapeHtml(assessment.detail)}"><span class="rf-kpi-icon">${icon}</span><div><small>${escapeHtml(title)}</small><strong>${escapeHtml(assessment.label)}</strong><p>${escapeHtml(assessment.detail)}</p></div></article>`).join('');

  rfSetBadge('#rfMatchBadge', match.label, match.level);
  rfSetBadge('#rfNoiseBadge', noise.label, noise.level);
  const levels = [match.level, resonance.level, noise.level, construction.level];
  const overall = levels.includes('danger') ? 'danger' : levels.includes('warning') ? 'warning' : (state.rfPatch && state.rfTouchstone && state.rfNoise ? 'good' : 'neutral');
  rfSetBadge('#rfOverallBadge', overall === 'good' ? 'coherent' : overall === 'danger' ? 'action needed' : overall === 'warning' ? 'review' : 'waiting', overall);

  const geometryText = state.rfPatch
    ? `Patch seed is ${(Number(state.rfPatch.patch_width_m) * 1e3).toFixed(2)} × ${(Number(state.rfPatch.patch_length_m) * 1e3).toFixed(2)} mm. ${openemsReady ? 'Full-wave solver is ready.' : 'Full-wave solver is still optional/missing.'}`
    : 'Enter the real dielectric constant and thickness, then calculate a patch seed.';
  const matchText = state.rfTouchstone
    ? `${match.detail}. ${resonance.detail}.`
    : 'Import S1P/S2P from openEMS or a VNA to place resonance and inspect impedance.';
  const noiseText = state.rfNoise
    ? state.rfNoise.kind === 'spectrum' ? `${noise.detail}. Measured from ${formatFrequency(state.rfNoise.start_hz)} to ${formatFrequency(state.rfNoise.stop_hz)}.`
      : `${noise.detail}. Fundamental ${formatFrequency(state.rfNoise.fundamental_hz)}; Nyquist ${formatFrequency(state.rfNoise.nyquist_hz)}.`
    : 'FFT a fast switching node, supply-current proxy or simulation telemetry channel.';
  const sourceInfo = rfSystemRiskSummary();
  $('#rfVisualGuidance').innerHTML = [
    ['1', state.rfPatch ? 'good' : 'neutral', state.rfPatch ? 'Physical seed defined' : 'Define the physical seed', geometryText],
    ['2', match.level, match.label, matchText],
    ['3', noise.level, noise.label, noiseText],
    ['4', sourceInfo.level, sourceInfo.title, sourceInfo.detail],
  ].map(([number, level, title, detail]) => `<div class="rf-guidance-item ${rfStatusClass(level)}"><span>${number}</span><div><strong>${escapeHtml(title)}</strong><p>${escapeHtml(detail)}</p></div></div>`).join('');
}

function rfSystemRisk(node) {
  const haystack = `${node.label || ''} ${node.kind || ''} ${node.bus || ''} ${node.componentId || ''}`.toLowerCase();
  const high = ['pwm', 'clock', 'oscillator', 'buck', 'boost', 'switch', 'smps', 'motor', 'dc-dc', 'ddr', 'ethernet', 'usb', 'spi', 'can'];
  const medium = ['uart', 'i2c', 'display', 'led', 'gpio', 'radio', 'ble', 'wifi', 'rf'];
  if (high.some(term => haystack.includes(term))) return { score: 3, level: 'high', label: 'high edge-rate risk' };
  if (medium.some(term => haystack.includes(term))) return { score: 2, level: 'medium', label: 'moderate coupling risk' };
  return { score: 1, level: 'low', label: 'lower heuristic risk' };
}

function rfSystemRiskSummary() {
  const ranked = studioGraphNodes().map(node => ({ node, risk: rfSystemRisk(node) })).sort((a,b) => b.risk.score - a.risk.score);
  if (!ranked.length) return { level: 'neutral', title: 'Map system noise sources', detail: 'Load or build a project graph to highlight clocks, PWM, switch-mode power and fast digital buses.' };
  const high = ranked.filter(item => item.risk.score === 3);
  if (high.length) return { level: 'warning', title: 'Review high edge-rate sources', detail: `${high.length} node${high.length === 1 ? '' : 's'} may deserve spectral checks: ${high.slice(0,3).map(item => item.node.label).join(', ')}.` };
  return { level: 'good', title: 'No obvious high-risk source', detail: `${ranked.length} project nodes scanned heuristically; still verify real switching waveforms and return paths.` };
}

function renderRFSystemSources() {
  const container = $('#rfSystemSources');
  if (!container) return;
  const ranked = studioGraphNodes().map(node => ({ node, risk: rfSystemRisk(node) })).sort((a,b) => b.risk.score - a.risk.score).slice(0, 7);
  if (!ranked.length) {
    container.innerHTML = '<div class="empty-state">Open or build a project in the Design workspace to correlate likely clocks, PWM, power switching and fast buses with the RF view.</div>';
    return;
  }
  container.innerHTML = ranked.map(({node, risk}) => `<div class="rf-source-item ${risk.level}"><i></i><div><strong>${escapeHtml(node.label || node.componentId || 'component')}</strong><small>${escapeHtml(`${node.kind || 'component'} · ${node.bus || 'no bus'}`)}</small></div><em>${escapeHtml(risk.label)}</em></div>`).join('');
}

function renderRFConstruction() {
  const svg = $('#rfConstructionSvg');
  if (!svg) return;
  const patch = state.rfPatch || {};
  const widthMm = Number($('#rfPatchWidth')?.value) || Number(patch.patch_width_m) * 1e3;
  const lengthMm = Number($('#rfPatchLength')?.value) || Number(patch.patch_length_m) * 1e3;
  const feedMm = Number($('#rfPatchFeed')?.value);
  const er = Number($('#rfPatchEr')?.value);
  const hMm = Number($('#rfPatchH')?.value);
  const loss = Number($('#rfPatchLoss')?.value);
  const targetMHz = Number($('#rfTargetMHz')?.value);
  const substrateW = Number(patch.substrate_width_m) * 1e3;
  const substrateL = Number(patch.substrate_length_m) * 1e3;
  const hasGeometry = Number.isFinite(widthMm) && widthMm > 0 && Number.isFinite(lengthMm) && lengthMm > 0;

  if (!hasGeometry) {
    svg.innerHTML = `<rect x="38" y="42" width="470" height="270" rx="18" fill="#123529" stroke="#2c765f" stroke-width="2"/><rect x="155" y="105" width="236" height="145" rx="3" fill="none" stroke="#e6a352" stroke-width="2" stroke-dasharray="8 7"/><text x="273" y="172" text-anchor="middle" fill="#a9bed1" font-size="16" font-weight="700">PATCH GEOMETRY</text><text x="273" y="198" text-anchor="middle" fill="#718ba2" font-size="12">Calculate seed to scale construction</text><path d="M509 177 H650" stroke="#45657f" stroke-width="2" stroke-dasharray="6 6"/><text x="578" y="162" text-anchor="middle" fill="#718ba2" font-size="11">FEED / MATCH</text><circle cx="650" cy="177" r="9" fill="#0d1720" stroke="#66e0ff" stroke-width="2"/>`;
  } else {
    const boardRatio = Number.isFinite(substrateL) && Number.isFinite(substrateW) && substrateW > 0 ? substrateL / substrateW : lengthMm / widthMm;
    let boardW = 430, boardH = Math.max(170, Math.min(260, boardW / Math.max(boardRatio, .65)));
    if (boardH > 250) { boardH = 250; boardW = Math.max(280, boardH * boardRatio); }
    const bx = 42, by = 42;
    const physicalBoardL = Number.isFinite(substrateL) && substrateL > lengthMm ? substrateL : lengthMm * 1.45;
    const physicalBoardW = Number.isFinite(substrateW) && substrateW > widthMm ? substrateW : widthMm * 1.45;
    const patchWpx = boardW * Math.min(.82, lengthMm / physicalBoardL);
    const patchHpx = boardH * Math.min(.82, widthMm / physicalBoardW);
    const px = bx + (boardW - patchWpx)/2, py = by + (boardH - patchHpx)/2;
    const feedPosition = Number.isFinite(feedMm) ? Math.max(-lengthMm/2, Math.min(lengthMm/2, feedMm)) : -0.18 * lengthMm;
    const fx = px + patchWpx/2 + (feedPosition / lengthMm) * patchWpx;
    const fy = py + patchHpx/2;
    const sideY = 332;
    svg.innerHTML = `
      <defs><marker id="rfArrow" viewBox="0 0 10 10" refX="5" refY="5" markerWidth="5" markerHeight="5" orient="auto-start-reverse"><path d="M0 0 L10 5 L0 10 z" fill="#6f8ca4"/></marker></defs>
      <text x="42" y="24" fill="#718ba2" font-size="10" font-weight="700" letter-spacing="1.4">TOP VIEW · PHYSICAL SCALE PROPORTION</text>
      <rect x="${bx}" y="${by}" width="${boardW.toFixed(1)}" height="${boardH.toFixed(1)}" rx="15" fill="#123f32" stroke="#2d8068" stroke-width="2"/>
      <rect x="${(bx+14).toFixed(1)}" y="${(by+14).toFixed(1)}" width="${(boardW-28).toFixed(1)}" height="${(boardH-28).toFixed(1)}" rx="8" fill="none" stroke="#5c8294" stroke-width="1" stroke-dasharray="6 5" opacity=".75"/>
      <rect x="${px.toFixed(1)}" y="${py.toFixed(1)}" width="${patchWpx.toFixed(1)}" height="${patchHpx.toFixed(1)}" rx="2" fill="#c98335" stroke="#ffc06c" stroke-width="2"/>
      <line x1="${fx.toFixed(1)}" y1="${(by+boardH).toFixed(1)}" x2="${fx.toFixed(1)}" y2="${fy.toFixed(1)}" stroke="#ffd07a" stroke-width="5"/>
      <circle cx="${fx.toFixed(1)}" cy="${fy.toFixed(1)}" r="6" fill="#071019" stroke="#66e0ff" stroke-width="2"/>
      <line x1="${px.toFixed(1)}" y1="${(py-17).toFixed(1)}" x2="${(px+patchWpx).toFixed(1)}" y2="${(py-17).toFixed(1)}" stroke="#7896ae" marker-start="url(#rfArrow)" marker-end="url(#rfArrow)"/>
      <text x="${(px+patchWpx/2).toFixed(1)}" y="${(py-23).toFixed(1)}" text-anchor="middle" fill="#aabed0" font-size="11">L ${lengthMm.toFixed(2)} mm</text>
      <line x1="${(px-17).toFixed(1)}" y1="${py.toFixed(1)}" x2="${(px-17).toFixed(1)}" y2="${(py+patchHpx).toFixed(1)}" stroke="#7896ae" marker-start="url(#rfArrow)" marker-end="url(#rfArrow)"/>
      <text x="${(px-25).toFixed(1)}" y="${(py+patchHpx/2).toFixed(1)}" text-anchor="middle" fill="#aabed0" font-size="11" transform="rotate(-90 ${(px-25).toFixed(1)} ${(py+patchHpx/2).toFixed(1)})">W ${widthMm.toFixed(2)} mm</text>
      <path d="M${(fx+7).toFixed(1)} ${(fy-4).toFixed(1)} L${(fx+67).toFixed(1)} ${(fy-33).toFixed(1)}" stroke="#66e0ff" stroke-width="1"/>
      <text x="${(fx+72).toFixed(1)}" y="${(fy-36).toFixed(1)}" fill="#dff3ff" stroke="#071019" stroke-width="3" paint-order="stroke" font-size="10">feed ${Number.isFinite(feedMm) ? feedMm.toFixed(2) : 'auto'} mm</text>
      <g transform="translate(505 54)">
        <text x="0" y="0" fill="#718ba2" font-size="10" font-weight="700" letter-spacing="1.2">STACK-UP</text>
        <rect x="0" y="28" width="175" height="7" rx="2" fill="#e6a352"/><text x="185" y="35" fill="#aabed0" font-size="10">patch copper</text>
        <rect x="0" y="35" width="175" height="54" rx="2" fill="#1d6b55"/><text x="185" y="64" fill="#aabed0" font-size="10">εr ${Number.isFinite(er) ? er.toFixed(2) : '—'}</text>
        <rect x="0" y="89" width="175" height="8" rx="2" fill="#71849a"/><text x="185" y="97" fill="#aabed0" font-size="10">ground plane</text>
        <line x1="-12" y1="35" x2="-12" y2="89" stroke="#7896ae" marker-start="url(#rfArrow)" marker-end="url(#rfArrow)"/><text x="-22" y="66" text-anchor="middle" fill="#aabed0" font-size="10" transform="rotate(-90 -22 66)">h ${Number.isFinite(hMm) ? hMm.toFixed(2) : '—'} mm</text>
        <text x="0" y="126" fill="#718ba2" font-size="10">tanδ ${Number.isFinite(loss) ? loss.toFixed(4) : '—'}</text>
        <text x="0" y="145" fill="#66e0ff" font-size="12" font-weight="700">${Number.isFinite(targetMHz) ? targetMHz.toFixed(2) : '—'} MHz target</text>
      </g>
      <text x="42" y="${sideY}" fill="#718ba2" font-size="10" font-weight="700" letter-spacing="1.2">CURRENT / COUPLING INTUITION</text>
      <path d="M70 ${sideY+29} C140 ${sideY-8}, 220 ${sideY+64}, 302 ${sideY+29} S445 ${sideY-7}, 500 ${sideY+29}" fill="none" stroke="#66e0ff" stroke-width="2" opacity=".8"/>
      <text x="70" y="${sideY+52}" fill="#91a8bb" font-size="10">feed</text><text x="260" y="${sideY+52}" fill="#91a8bb" font-size="10">dominant resonant path</text><text x="462" y="${sideY+52}" fill="#91a8bb" font-size="10">fringing field</text>
    `;
  }

  const facts = [
    ['Target', Number.isFinite(targetMHz) && targetMHz > 0 ? `${targetMHz.toFixed(2)} MHz` : '—'],
    ['Patch', hasGeometry ? `${lengthMm.toFixed(2)} × ${widthMm.toFixed(2)} mm` : 'not calculated'],
    ['Dielectric', Number.isFinite(er) ? `εr ${er.toFixed(3)}` : '—'],
    ['Thickness', Number.isFinite(hMm) ? `${hMm.toFixed(3)} mm` : '—'],
    ['Feed offset', Number.isFinite(feedMm) ? `${feedMm.toFixed(3)} mm` : 'auto'],
    ['Sweep', patch.sweep_low_hz ? `${formatFrequency(patch.sweep_low_hz)} → ${formatFrequency(patch.sweep_high_hz)}` : 'not generated'],
  ];
  $('#rfConstructionFacts').innerHTML = facts.map(([label,value]) => `<div class="rf-fact"><small>${escapeHtml(label)}</small><strong>${escapeHtml(value)}</strong></div>`).join('');
  const badge = $('#rfConstructionBadge');
  badge.textContent = state.rfPatch ? (state.rfPatchDirty ? 'edited · regenerate' : (state.rfCapabilities?.openems?.available ? 'full-wave ready' : 'geometry ready')) : 'analytical seed';
  badge.className = `pill ${state.rfPatch ? (state.rfPatchDirty ? 'warning' : (state.rfCapabilities?.openems?.available ? 'ok' : 'warning')) : ''}`;
  renderRFSystemSources();
}

function renderRFTouchstone(report) {
  const best = report.best_match || {};
  const target = report.target || {};
  const tuning = report.tuning || {};
  const bandwidth = report.bandwidth;
  const resonanceDelta = Number(best.frequency_hz) && Number($('#rfTargetMHz').value) ? (Number(best.frequency_hz) / (Number($('#rfTargetMHz').value)*1e6) - 1) * 100 : null;
  $('#rfAntennaStats').innerHTML = [
    ['Best S11', Number(best.s11_db).toFixed(2) + ' dB', 'deepest resonance in sweep'],
    ['Resonance', formatFrequency(best.frequency_hz), Number.isFinite(resonanceDelta) ? `${resonanceDelta >= 0 ? '+' : ''}${resonanceDelta.toFixed(2)}% from target` : 'best-match point'],
    ['Target S11', target.s11_db === undefined ? '—' : Number(target.s11_db).toFixed(2) + ' dB', 'value nearest target frequency'],
    ['Target VSWR', target.vswr === null || target.vswr === undefined ? '—' : Number(target.vswr).toFixed(3), '1.0 is ideal'],
    ['Accepted power', target.accepted_power_percent === undefined ? '—' : Number(target.accepted_power_percent).toFixed(2) + '%', 'from |Γ|², not radiation efficiency'],
    ['−RL bandwidth', bandwidth ? formatFrequency(bandwidth.width_hz) : 'not reached', bandwidth ? `${formatFrequency(bandwidth.low_hz)} → ${formatFrequency(bandwidth.high_hz)}` : 'return-loss threshold not met'],
  ].map(([label,value,note]) => `<div class="stat"><span>${escapeHtml(label)}</span><strong>${escapeHtml(value)}</strong><small>${escapeHtml(note)}</small></div>`).join('');
  const z = target.impedance_ohms;
  const match = tuning.series_reactance_cancellation || {};
  const component = match.type === 'series_inductor' ? formatEngineering(match.inductance_h, 'H') :
    match.type === 'series_capacitor' ? formatEngineering(match.capacitance_f, 'F') : 'none';
  $('#rfTuningReport').classList.remove('empty-state');
  $('#rfTuningReport').innerHTML = `<table>
    <tr class="key-row"><th>Target impedance</th><td>${z ? `${Number(z.real).toFixed(2)} ${Number(z.imag) >= 0 ? '+' : '−'} j${Math.abs(Number(z.imag)).toFixed(2)} Ω` : '—'}</td></tr>
    <tr><th>Resonant path change</th><td>${tuning.geometry_change_percent === undefined ? '—' : `${Number(tuning.geometry_change_percent).toFixed(2)}% · ${escapeHtml(tuning.geometry_direction)}`}</td></tr>
    <tr><th>First-order series compensation</th><td>${escapeHtml(match.type || '—')} · ${escapeHtml(component)}</td></tr>
    <tr><th>¼ wavelength at target</th><td>${tuning.quarter_wavelength_m ? formatEngineering(tuning.quarter_wavelength_m, 'm') : '—'}</td></tr>
  </table><p class="warning-text">${escapeHtml(tuning.warning || '')}</p>`;
  drawRFS11Chart(report);
  drawRFSmithChart(report);
  renderRFDashboard();
  renderRFConstruction();
}

function renderRFPeakLadder(report) {
  const container = $('#rfPeakLadder');
  if (!container) return;
  const field = report.unit === 'dBuV/m', level = (item) => Number(field ? item.dbuvm : item.dbuv_rms);
  const peaks = (report.peaks || []).slice(0, 10);
  if (!peaks.length) { container.className = 'rf-peak-ladder empty-state'; container.textContent = 'No dominant spectral peaks were detected.'; return; }
  container.className = 'rf-peak-ladder';
  const max = Math.max(...peaks.map(level).filter(Number.isFinite));
  const min = Math.min(...peaks.map(level).filter(Number.isFinite));
  const exceededFreqs = new Set((report.limit_exceedances || []).filter(item => item.exceeds).map(item => Number(item.frequency_hz).toPrecision(12)));
  container.innerHTML = peaks.map(item => {
    const dbuv = level(item);
    const strength = Number.isFinite(dbuv) ? Math.max(1, Math.min(5, 1 + 4 * (dbuv - min) / Math.max(max - min, 1e-6))) : 1;
    const exceeded = exceededFreqs.has(Number(item.frequency_hz).toPrecision(12));
    return `<div class="rf-peak-chip ${exceeded ? 'exceeds' : ''}" style="--peak-height:${strength.toFixed(1)}px"><strong>${item.harmonic ? `H${item.harmonic} · ` : ''}${escapeHtml(formatFrequency(item.frequency_hz))}</strong><small>${dbuv.toFixed(1)} ${field ? 'dBµV/m' : `dBµV · ${Number(item.dbm).toFixed(1)} dBm`}${exceeded ? ' · OVER MASK' : ''}</small></div>`;
  }).join('');
}

function renderRFNoise(report) {
  const measured = report.kind === 'spectrum', field = report.unit === 'dBuV/m';
  $('#rfNoiseStats').innerHTML = (measured ? [
    ['Range', `${formatFrequency(report.start_hz)} – ${formatFrequency(report.stop_hz)}`, `${report.points} points measured`],
    ['Levels in', report.unit, 'of the file'],
    ['Smallest margin', report.worst ? `${Number(report.worst.margin_db).toFixed(1)} dB` : '—', report.worst ? `at ${formatFrequency(report.worst.frequency_hz)}` : 'choose a limit line'],
    ['Over the limit', report.worst ? report.points_over : '—', `${report.points_checked} points compared`],
  ] : [
    ['Sample rate', formatFrequency(report.sample_rate_hz), 'waveform sampling'],
    ['Nyquist', formatFrequency(report.nyquist_hz), 'upper inferable frequency'],
    ['FFT bins', report.samples_fft, `${report.samples_input} input samples`],
    ['Bin width', formatFrequency(report.bin_width_hz), 'frequency resolution'],
    ['Fundamental', formatFrequency(report.fundamental_hz), 'lowest meaningful peak'],
    ['Timing jitter', Number(report.sample_interval_jitter_percent || 0).toFixed(3) + '%', Number(report.sample_interval_jitter_percent || 0) > 1 ? 'resampling recommended' : 'sampling grid quality'],
  ]).map(([label,value,note]) => `<div class="stat"><span>${escapeHtml(label)}</span><strong>${escapeHtml(value)}</strong><small>${escapeHtml(note)}</small></div>`).join('');
  const peaks = report.peaks || [];
  const exceeded = (report.limit_exceedances || []).filter(item => item.exceeds);
  $('#rfNoiseReport').classList.remove('empty-state');
  $('#rfNoiseReport').innerHTML = `<h3>Spectral peaks</h3>${tableFromObjects(peaks.slice(0, 30).map(item => ({
      frequency: formatFrequency(item.frequency_hz), dBuV: Number(field ? item.dbuvm : item.dbuv_rms).toFixed(2), 'dBuV/m': Number(item.dbuvm).toFixed(2), dBm: Number(item.dbm).toFixed(2), harmonic: item.harmonic || '—'
    })), field ? ['frequency','dBuV/m'] : measured ? ['frequency','dBuV','dBm'] : ['frequency','dBuV','dBm','harmonic'])}
    ${exceeded.length ? `<h3 class="danger-text">Over the limit line</h3>${tableFromObjects(exceeded, ['frequency_hz','level','limit','margin_db','unit'])}` : ''}
    <h3>Interpretation limits</h3><ul>${(report.warnings || []).map(item => `<li>${escapeHtml(item)}</li>`).join('')}</ul>
    <p class="warning-text">${escapeHtml(report.compliance?.reason || '')}</p>`;
  renderRFPeakLadder(report);
  drawRFNoiseSpectrum(report);
  renderRFDashboard();
}

function rfPrepareCanvas(selector) {
  const canvas = $(selector);
  if (!canvas) return null;
  const rect = canvas.getBoundingClientRect();
  const ratio = window.devicePixelRatio || 1;
  canvas.width = Math.max(1, Math.floor(rect.width * ratio));
  canvas.height = Math.max(1, Math.floor(rect.height * ratio));
  const ctx = canvas.getContext('2d');
  ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
  ctx.clearRect(0, 0, rect.width, rect.height);
  return { canvas, ctx, width: rect.width, height: rect.height };
}

function rfNoData(canvasInfo, message) {
  const {ctx} = canvasInfo;
  ctx.fillStyle = '#90a2b7'; ctx.font = '13px sans-serif'; ctx.fillText(message, 18, 28);
}

function rfDrawAxes(ctx, width, height, box, xLabels, yLabels) {
  const {left,right,top,bottom} = box;
  ctx.strokeStyle = 'rgba(90,120,150,.18)'; ctx.lineWidth = 1;
  for (let i=0;i<xLabels.length;i++) {
    const x = left + i * (width-left-right) / Math.max(xLabels.length-1,1);
    ctx.beginPath(); ctx.moveTo(x,top); ctx.lineTo(x,height-bottom); ctx.stroke();
  }
  for (let i=0;i<yLabels.length;i++) {
    const y = top + i * (height-top-bottom) / Math.max(yLabels.length-1,1);
    ctx.beginPath(); ctx.moveTo(left,y); ctx.lineTo(width-right,y); ctx.stroke();
  }
  ctx.fillStyle='#7f97ad'; ctx.font='10px sans-serif';
  xLabels.forEach((label,i) => {
    const x = left + i * (width-left-right) / Math.max(xLabels.length-1,1);
    const measured = ctx.measureText(label).width;
    ctx.fillText(label, Math.min(width-right-measured, Math.max(left, x-measured/2)), height-10);
  });
  yLabels.forEach((label,i) => {
    const y = top + i * (height-top-bottom) / Math.max(yLabels.length-1,1);
    ctx.fillText(label, 7, y+3);
  });
}

function rfNearestByFrequency(points, frequency) {
  if (!points.length) return null;
  let low = 0, high = points.length - 1;
  while (low < high) {
    const mid = Math.floor((low + high) / 2);
    if (Number(points[mid].frequency_hz) < frequency) low = mid + 1; else high = mid;
  }
  const a = points[Math.max(0, low-1)], b = points[low];
  return !a || Math.abs(Number(b.frequency_hz)-frequency) < Math.abs(Number(a.frequency_hz)-frequency) ? b : a;
}

function rfInstallFrequencyCursor(canvas, {left,right,top,bottom,minX,maxX,logX,points,formatter}) {
  canvas.onpointermove = event => {
    const rect = canvas.getBoundingClientRect();
    const x = Math.max(left, Math.min(rect.width-right, event.clientX-rect.left));
    const ratio = (x-left) / Math.max(rect.width-left-right, 1);
    const frequency = logX ? 10 ** (Math.log10(minX) + ratio * (Math.log10(maxX)-Math.log10(minX))) : minX + ratio * (maxX-minX);
    const point = rfNearestByFrequency(points, frequency);
    if (point) $('#rfCursorReadout').textContent = formatter(point);
  };
  canvas.onpointerleave = () => { $('#rfCursorReadout').textContent = 'Move over an RF plot to inspect the nearest point.'; };
}

function drawRFS11Chart(report) {
  const info = rfPrepareCanvas('#rfS11Canvas'); if (!info) return;
  const {canvas,ctx,width,height} = info;
  const points = (report.trace || []).filter(row => Number.isFinite(Number(row.frequency_hz)) && Number.isFinite(Number(row.s11_db)));
  if (points.length < 2) return rfNoData(info, 'No S11 trace data');
  const box={left:58,right:16,top:14,bottom:34};
  const minX=Number(points[0].frequency_hz), maxX=Number(points[points.length-1].frequency_hz);
  const rawMin=Math.min(...points.map(p=>Number(p.s11_db)));
  const threshold=-Math.abs(Number($('#rfReturnLoss').value)||10);
  const minY=Math.min(-20, Math.floor((rawMin-3)/5)*5), maxY=0;
  const xPx=f=>box.left+(f-minX)/Math.max(maxX-minX,1e-15)*(width-box.left-box.right);
  const yPx=v=>box.top+(maxY-v)/(maxY-minY)*(height-box.top-box.bottom);
  const thresholdY=yPx(threshold), marginalY=yPx(threshold/2);
  ctx.fillStyle='rgba(85,214,169,.055)'; ctx.fillRect(box.left,thresholdY,width-box.left-box.right,height-box.bottom-thresholdY);
  ctx.fillStyle='rgba(255,202,105,.045)'; ctx.fillRect(box.left,marginalY,width-box.left-box.right,thresholdY-marginalY);
  const xLabels=Array.from({length:5},(_,i)=>formatFrequency(minX+i*(maxX-minX)/4));
  const yLabels=Array.from({length:5},(_,i)=>(maxY-i*(maxY-minY)/4).toFixed(0)+' dB');
  rfDrawAxes(ctx,width,height,box,xLabels,yLabels);
  ctx.strokeStyle='#55d6be'; ctx.lineWidth=1.8; ctx.beginPath();
  points.forEach((point,index)=>{const x=xPx(Number(point.frequency_hz)),y=yPx(Number(point.s11_db)); if(index===0)ctx.moveTo(x,y); else ctx.lineTo(x,y);}); ctx.stroke();
  ctx.setLineDash([5,4]); ctx.strokeStyle='rgba(85,214,169,.7)'; ctx.beginPath();ctx.moveTo(box.left,thresholdY);ctx.lineTo(width-box.right,thresholdY);ctx.stroke();ctx.setLineDash([]);
  const targetHz=Number($('#rfTargetMHz').value)*1e6;
  if(Number.isFinite(targetHz)&&targetHz>=minX&&targetHz<=maxX){const tx=xPx(targetHz);ctx.strokeStyle='rgba(102,224,255,.65)';ctx.setLineDash([3,4]);ctx.beginPath();ctx.moveTo(tx,box.top);ctx.lineTo(tx,height-box.bottom);ctx.stroke();ctx.setLineDash([]);ctx.fillStyle='#66e0ff';ctx.font='10px sans-serif';ctx.fillText('TARGET',Math.min(tx+5,width-58),box.top+11);}
  const markers=[['best_match','#ffca69','BEST'],['target','#66e0ff','TARGET']];
  markers.forEach(([key,color,label])=>{const p=report[key];if(!p||!Number.isFinite(Number(p.frequency_hz)))return;const x=xPx(Number(p.frequency_hz)),y=yPx(Number(p.s11_db));ctx.fillStyle=color;ctx.beginPath();ctx.arc(x,y,4.2,0,Math.PI*2);ctx.fill();ctx.fillStyle=color;ctx.font='9px sans-serif';ctx.fillText(label,x+6,Math.max(box.top+9,y-5));});
  rfInstallFrequencyCursor(canvas,{...box,minX,maxX,logX:false,points,formatter:p=>`${formatFrequency(p.frequency_hz)} · S11 ${Number(p.s11_db).toFixed(2)} dB · VSWR ${p.vswr==null?'∞':Number(p.vswr).toFixed(2)} · Z ${Number(p.impedance_ohms?.real).toFixed(1)} ${Number(p.impedance_ohms?.imag)>=0?'+':'−'} j${Math.abs(Number(p.impedance_ohms?.imag)).toFixed(1)} Ω`});
}

function drawRFSmithChart(report) {
  const info=rfPrepareCanvas('#rfSmithCanvas'); if(!info)return;
  const {canvas,ctx,width,height}=info;
  const points=(report.trace||[]).filter(row=>Number.isFinite(Number(row.gamma?.real))&&Number.isFinite(Number(row.gamma?.imag)));
  if(points.length<2)return rfNoData(info,'No reflection-coefficient data');
  const radius=Math.max(30,Math.min(width-32,height-28)/2), cx=width/2, cy=height/2+2;
  ctx.save();ctx.beginPath();ctx.arc(cx,cy,radius,0,Math.PI*2);ctx.clip();
  ctx.fillStyle='#081119';ctx.fillRect(cx-radius,cy-radius,2*radius,2*radius);
  ctx.strokeStyle='rgba(102,132,158,.23)';ctx.lineWidth=1;
  [0,.2,.5,1,2,5].forEach(r=>{const c=r/(1+r),rad=1/(1+r);ctx.beginPath();ctx.arc(cx+c*radius,cy,rad*radius,0,Math.PI*2);ctx.stroke();});
  [.2,.5,1,2,5].forEach(x=>{[1,-1].forEach(sign=>{const v=x*sign;ctx.beginPath();ctx.arc(cx+radius,cy-(1/v)*radius,Math.abs(1/v)*radius,0,Math.PI*2);ctx.stroke();});});
  ctx.strokeStyle='rgba(115,145,170,.34)';ctx.beginPath();ctx.moveTo(cx-radius,cy);ctx.lineTo(cx+radius,cy);ctx.stroke();
  ctx.strokeStyle='#66e0ff';ctx.lineWidth=1.7;ctx.beginPath();points.forEach((p,i)=>{const x=cx+Number(p.gamma.real)*radius,y=cy-Number(p.gamma.imag)*radius;if(i===0)ctx.moveTo(x,y);else ctx.lineTo(x,y);});ctx.stroke();
  ctx.restore();ctx.strokeStyle='#5e7990';ctx.lineWidth=1.2;ctx.beginPath();ctx.arc(cx,cy,radius,0,Math.PI*2);ctx.stroke();
  ctx.fillStyle='#7f97ad';ctx.font='9px sans-serif';ctx.fillText('0 Ω',cx-radius+5,cy-5);ctx.fillText('50 Ω',cx+4,cy-5);ctx.fillText('∞',cx+radius-10,cy-5);
  const markers=[['best_match','#ffca69'],['target','#55d6be']];markers.forEach(([key,color])=>{const p=report[key];if(!p?.gamma)return;const x=cx+Number(p.gamma.real)*radius,y=cy-Number(p.gamma.imag)*radius;ctx.fillStyle=color;ctx.beginPath();ctx.arc(x,y,4.5,0,Math.PI*2);ctx.fill();});
  canvas.onpointermove=event=>{const rect=canvas.getBoundingClientRect();const mx=event.clientX-rect.left,my=event.clientY-rect.top;let best=null,bestD=Infinity;points.forEach(p=>{const x=cx+Number(p.gamma.real)*radius,y=cy-Number(p.gamma.imag)*radius,d=(x-mx)**2+(y-my)**2;if(d<bestD){bestD=d;best=p;}});if(best)$('#rfCursorReadout').textContent=`${formatFrequency(best.frequency_hz)} · Γ ${Number(best.gamma.magnitude).toFixed(3)} ∠ ${Number(best.gamma.phase_deg).toFixed(1)}° · Z ${Number(best.impedance_ohms.real).toFixed(1)} ${Number(best.impedance_ohms.imag)>=0?'+':'−'} j${Math.abs(Number(best.impedance_ohms.imag)).toFixed(1)} Ω`;};
  canvas.onpointerleave=()=>{$('#rfCursorReadout').textContent='Move over an RF plot to inspect the nearest point.';};
}

function rfLimitMaskAsDbuv(field=false) {
  try {
    const impedance=Number($('#rfImpedance').value)||50;
    return parseRFLimitMask().map(item=>{const unit=String(item.unit||'dBuV').toLowerCase();let value=Number(item.limit);if(unit==='dbv')value+=120;else if(unit==='dbm')value+=90+10*Math.log10(impedance);return {frequency_hz:Number(item.frequency_hz),limit_dbuv:value,field:unit==='dbuv/m'};}).filter(item=>item.field===field&&Number.isFinite(item.frequency_hz)&&item.frequency_hz>0&&Number.isFinite(item.limit_dbuv)).sort((a,b)=>a.frequency_hz-b.frequency_hz);
  } catch (_) { return []; }
}

function drawRFNoiseSpectrum(report) {
  const info=rfPrepareCanvas('#rfNoiseCanvas');if(!info)return;
  const {canvas,ctx,width,height}=info;
  const field=report.unit==='dBuV/m',level=p=>Number(field?p.dbuvm:p.dbuv_rms),unit=field?'dBµV/m':'dBµV';
  const points=(report.trace||[]).filter(row=>Number(row.frequency_hz)>0&&Number.isFinite(level(row)));
  if(points.length<2)return rfNoData(info,'No RF spectrum data');
  const box={left:58,right:16,top:14,bottom:34};
  const minX=Math.max(Number(points[0].frequency_hz),1e-30),maxX=Number(points[points.length-1].frequency_hz);
  const mask=rfLimitMaskAsDbuv(field);
  const values=points.map(level).concat(mask.map(p=>p.limit_dbuv));
  let minY=Math.floor((Math.min(...values)-6)/10)*10,maxY=Math.ceil((Math.max(...values)+6)/10)*10;if(minY===maxY){minY-=10;maxY+=10;}
  const lx0=Math.log10(minX),lx1=Math.log10(maxX),xPx=f=>box.left+(Math.log10(Math.max(f,1e-30))-lx0)/Math.max(lx1-lx0,1e-15)*(width-box.left-box.right),yPx=v=>box.top+(maxY-v)/(maxY-minY)*(height-box.top-box.bottom);
  const xLabels=Array.from({length:5},(_,i)=>formatFrequency(10**(lx0+i*(lx1-lx0)/4)));const yLabels=Array.from({length:5},(_,i)=>`${(maxY-i*(maxY-minY)/4).toFixed(0)} ${unit}`);rfDrawAxes(ctx,width,height,box,xLabels,yLabels);
  ctx.strokeStyle='#66e0ff';ctx.lineWidth=1.25;ctx.beginPath();points.forEach((p,i)=>{const x=xPx(Number(p.frequency_hz)),y=yPx(level(p));if(i===0)ctx.moveTo(x,y);else ctx.lineTo(x,y);});ctx.stroke();
  if(mask.length>=2){ctx.save();ctx.beginPath();ctx.rect(box.left,box.top,width-box.left-box.right,height-box.top-box.bottom);ctx.clip();ctx.strokeStyle='#ff7184';ctx.lineWidth=1.6;ctx.setLineDash([6,4]);ctx.beginPath();mask.forEach((p,i)=>{const x=xPx(p.frequency_hz),y=yPx(p.limit_dbuv);if(i===0)ctx.moveTo(x,y);else ctx.lineTo(x,y);});ctx.stroke();ctx.setLineDash([]);ctx.restore();}
  const peaks=(report.peaks||[]).slice(0,12);const exceeded=new Set((report.limit_exceedances||[]).filter(item=>item.exceeds).map(item=>Number(item.frequency_hz).toPrecision(12)));peaks.forEach((p,i)=>{const x=xPx(Number(p.frequency_hz)),y=yPx(level(p));ctx.fillStyle=exceeded.has(Number(p.frequency_hz).toPrecision(12))?'#ff7184':(i<3?'#ffca69':'#66e0ff');ctx.beginPath();ctx.arc(x,y,i<3?3.8:2.6,0,Math.PI*2);ctx.fill();});
  rfInstallFrequencyCursor(canvas,{...box,minX,maxX,logX:true,points,formatter:p=>field?`${formatFrequency(p.frequency_hz)} · ${level(p).toFixed(2)} dBµV/m`:`${formatFrequency(p.frequency_hz)} · ${Number(p.dbuv_rms).toFixed(2)} dBµV · ${Number(p.dbm).toFixed(2)} dBm · ${formatEngineering(p.amplitude_rms, report.value_unit||'V')} RMS`});
}

function drawRFTrace(selector, rows, xKey, yKey, yLabel, logX) {
  // Backwards-compatible generic trace renderer used by older integrations.
  const info=rfPrepareCanvas(selector);if(!info)return;const {ctx,width,height}=info;
  const points=rows.map(row=>({x:Number(row[xKey]),y:Number(row[yKey])})).filter(point=>Number.isFinite(point.x)&&Number.isFinite(point.y)&&(!logX||point.x>0));
  if(points.length<2)return rfNoData(info,'No RF trace data');
  const box={left:58,right:12,top:12,bottom:36},tx=v=>logX?Math.log10(v):v,xs=points.map(p=>tx(p.x)),minX=Math.min(...xs),maxX=Math.max(...xs);let minY=Math.min(...points.map(p=>p.y)),maxY=Math.max(...points.map(p=>p.y));if(minY===maxY){minY-=1;maxY+=1;}const pad=Math.max((maxY-minY)*.08,.5);minY-=pad;maxY+=pad;rfDrawAxes(ctx,width,height,box,[formatFrequency(points[0].x),formatFrequency(points[points.length-1].x)],[`${maxY.toFixed(1)} ${yLabel}`,minY.toFixed(1)]);ctx.strokeStyle=colors[0];ctx.lineWidth=1.7;ctx.beginPath();points.forEach((p,i)=>{const x=box.left+(tx(p.x)-minX)/Math.max(maxX-minX,1e-15)*(width-box.left-box.right),y=box.top+(1-(p.y-minY)/(maxY-minY))*(height-box.top-box.bottom);if(i===0)ctx.moveTo(x,y);else ctx.lineTo(x,y);});ctx.stroke();
}

function installFirmwareEvents() {
  $('#uploadFirmware').addEventListener('click', uploadFirmware);
  $('#analyzeFirmware').addEventListener('click', analyzeFirmware);
  $('#compareFirmware').addEventListener('click', compareFirmware);
  $('#firmwareSvd').addEventListener('change', () => { state.firmwareChipChosen = ''; loadChipReport(); });
  $('#firmwareMarking').addEventListener('change', loadChipReport);
  $('#firmwareMarking').addEventListener('focus', () => {
    const read = [...new Set((scan.result?.parts || []).filter(part => part.marking).map(part => part.marking.replace(/\n/g, ' / ')))];
    $('#scannedMarkings').innerHTML = read.map(text => `<option value="${escapeHtml(text)}">`).join('');
  });
  $('#firmwareReport').addEventListener('click', (event) => {
    const button = event.target.closest('button');
    if (button?.dataset.base) { $('#firmwareBase').value = button.dataset.base; analyzeFirmware(); }
    else if (button?.dataset.chip) { state.firmwareChipChosen = button.dataset.chip; $('#firmwareSvd').value = ''; loadChipReport(); }
    else if (button?.dataset.at) showInstruction(Number(button.dataset.at));
  });
  $$('.report-tabs button').forEach(button => button.addEventListener('click', () => {
    state.reportTab = button.dataset.report;
    $$('.report-tabs button').forEach(item => item.classList.toggle('active', item === button));
    renderFirmwareReport();
    if (['chip', 'disassembly'].includes(state.reportTab) && !state.firmwareChip) loadChipReport();
  }));
}

/** Peripherals, chips and register names of the analyzed file; asked for when a tab that shows them is opened. */
async function loadChipReport() {
  if (!state.firmwareRequest) return;
  const request = { ...state.firmwareRequest, svd_id: Number($('#firmwareSvd').value) || null, chip: state.firmwareChipChosen || null, marking: $('#firmwareMarking').value.trim() };
  const asked = state.firmwareChipAsked = JSON.stringify(request);
  state.firmwareChip = { waiting: true };
  if (['chip', 'disassembly'].includes(state.reportTab)) renderFirmwareReport();
  let answer;
  try { answer = await api('/api/firmware/chip', { method: 'POST', body: asked }); } catch (error) { answer = { error: error.message }; }
  if (state.firmwareChipAsked !== asked) return;                    // another file or map was chosen meanwhile
  state.firmwareChip = answer;
  if (['chip', 'disassembly'].includes(state.reportTab)) renderFirmwareReport();
}

function showInstruction(address) {
  $('.report-tabs button[data-report="disassembly"]').click();
  const row = $(`#firmwareReport tr[data-address="${address}"]`);
  if (!row) return toast(`${hex(address)} is not in the part of the listing that is shown`, true);
  row.scrollIntoView({ block: 'center' });
  row.classList.add('marked');
}

const places = (register) => register.places.slice(0, 24).map((place) => `<button class="fw-place" data-at="${place.at}" title="${place.kind}${place.value === null ? '' : ` of ${hex(place.value)}`} in the function at ${hex(place.function)}; opens the disassembly">${place.kind === 'write' ? 'W' : 'R'} ${place.at.toString(16)}</button>`).join('') + (register.places.length > 24 ? ` and ${register.places.length - 24} more` : '');

function chipHtml(report) {
  if (!report || report.waiting) return '<div class="empty-state">Reading the register accesses…</div>';
  if (report.error) return `<div class="empty-state">${escapeHtml(report.error)}</div>`;
  const names = report.map ? `Names from <b>${escapeHtml(report.map.name)}</b> (${report.map.source === 'SVD' ? 'SVD file: every register' : 'Renode platform: peripherals only; choose an SVD file for the registers'}).`
    : 'No names yet: confirm a chip below, or choose the SVD file of the chip at the left.';
  const chips = report.chips.map((group) => `<tr><td>${group.chips.slice(0, 12).map((chip) => `<button data-chip="${escapeHtml(chip.path)}" class="${chip.path === report.map?.path ? 'primary' : ''}" title="Take its peripheral names">${escapeHtml(chip.name)}</button>`).join(' ')}${group.chips.length > 12 ? ` and ${group.chips.length - 12} more` : ''}</td>
    <td>${group.evidence.map(escapeHtml).join('<br>')}${group.missing.length ? `<br><span class="muted">not in its map: ${group.missing.slice(0, 6).map(hex).join(', ')}</span>` : ''}</td></tr>`).join('');
  const rows = report.peripherals.map((one) => `<tr class="fw-peripheral"><td><b>${escapeHtml(one.name || 'unnamed')}</b> <span class="muted">${escapeHtml(one.kind)}</span></td><td><code>${hex(one.base)}</code></td><td>${one.read}</td><td>${one.write}</td><td>${one.functions.length} function${one.functions.length === 1 ? '' : 's'}${one.passed ? `, address passed on ${one.passed}×` : ''}</td></tr>
    ${one.registers.map((register) => `<tr><td class="fw-register" title="${escapeHtml(register.description)}">${escapeHtml(register.name)}</td><td><code>${hex(register.address)}</code></td><td>${register.read || ''}</td><td>${register.write || ''}</td><td>${places(register)}</td></tr>`).join('')}`).join('');
  const list = chips ? `<p class="muted">Compared with ${report.chips_known} Cortex-M chips that Renode describes. Chips of a family share their addresses, and a chip outside the list cannot be found: check against the marking.</p><table class="fw-chips"><thead><tr><th>chip</th><th>what speaks for it</th></tr></thead><tbody>${chips}</tbody></table>`
    : `<p class="muted">${report.chips_known ? 'No chip in the list fits what the code uses.' : 'Renode is not installed, so there is no list of chips to compare with.'}</p>`;
  const used = `<h3>Peripherals used</h3>${rows ? `<p class="muted">${report.accesses} accesses at fixed addresses in ${report.functions} functions. Accesses through a pointer that comes from memory or from a caller are not listed.</p>
    <table><thead><tr><th>peripheral, register</th><th>address</th><th>reads</th><th>writes</th><th>where</th></tr></thead><tbody>${rows}</tbody></table>` : '<p class="muted">The code that was found touches no peripheral at a fixed address.</p>'}`;
  // with a map chosen the names matter; before that, the chips do
  return `<p>${names}</p>${report.map ? `<details><summary>Chips it may be for</summary>${list}</details>${used}` : `<h3>Chips it may be for</h3>${list}${used}`}`;
}

function baseHtml(raw) {
  if (!raw?.base_candidates?.length) return '';
  const rows = raw.base_candidates.map((one) => { const used = one.base === raw.base_address && raw.base_from !== 'unknown'; return `<tr><td><code>${hex(one.base)}</code></td><td>${one.evidence.map(escapeHtml).join('<br>')}</td><td>${one.sure ? 'strong' : 'weak'}</td><td>${used && raw.base_from === 'given' ? 'in use' : `<button data-base="${hex(one.base)}">${used ? 'Confirm' : 'Load here'}</button>`}</td></tr>`; }).join('');
  return `<h3>Load address candidates</h3><table><thead><tr><th>address</th><th>what speaks for it</th><th>evidence</th><th></th></tr></thead><tbody>${rows}</tbody></table>`;
}

async function uploadFirmware() {
  const file = $('#firmwareUpload').files[0];
  if (!file) return toast('Choose a firmware file', true);
  const form = new FormData(); form.append('file', file);
  try {
    $('#firmwareProgress').textContent = 'Storing locally…';
    const asset = await api('/api/assets', { method: 'POST', body: form });
    await loadAssets();
    if (/\.svd$/i.test(asset.name)) {
      $('#firmwareSvd').value = asset.id; state.firmwareChipChosen = ''; $('#firmwareProgress').textContent = `${asset.name} names the registers`;
      return void loadChipReport();
    }
    $('#firmwareAsset').value = asset.id; $('#sessionFirmware').value = asset.id;
    $('#firmwareProgress').textContent = `Stored as ${asset.sha256.slice(0, 12)}…`;
    toast('Firmware stored locally');
  } catch (error) { toast(error.message, true); }
}

async function analyzeFirmware() {
  const assetId = Number($('#firmwareAsset').value);
  if (!assetId) return toast('Select a firmware asset', true);
  try {
    $('#firmwareProgress').textContent = 'Analyzing…';
    const response = await api('/api/firmware/analyze', { method: 'POST', body: JSON.stringify({ asset_id: assetId, architecture: $('#firmwareArch').value || null, base_address: $('#firmwareBase').value.trim() || null }) });
    state.firmwareReport = response.report; state.reportTab = 'summary';
    if (state.firmwareRequest?.asset_id !== assetId) state.firmwareChipChosen = '';
    const raw = response.report.raw;
    state.firmwareRequest = { asset_id: assetId, architecture: $('#firmwareArch').value || null, base_address: raw && raw.base_from !== 'unknown' ? hex(raw.base_address) : null };
    state.firmwareChip = null; state.firmwareChipAsked = '';
    $$('.report-tabs button').forEach(button => button.classList.toggle('active', button.dataset.report === 'summary'));
    renderFirmwareReport(); $('#firmwareProgress').textContent = `Analysis ${response.id}`;
  } catch (error) { $('#firmwareProgress').textContent = ''; toast(error.message, true); }
}

async function compareFirmware() {
  const [a, b] = [Number($('#firmwareAsset').value), Number($('#compareAsset').value)];
  if (!a || !b) return toast('Select the firmware asset and the one to compare it with', true);
  try {
    $('#firmwareProgress').textContent = 'Comparing…';
    state.firmwareCompare = await api('/api/firmware/compare', { method: 'POST', body: JSON.stringify({ asset_a: a, asset_b: b, base_a: $('#firmwareBase').value.trim() || null, base_b: $('#compareBase').value.trim() || null }) });
    state.reportTab = 'compare';
    $$('.report-tabs button').forEach(button => button.classList.toggle('active', button.dataset.report === 'compare'));
    renderFirmwareReport(); $('#firmwareProgress').textContent = '';
  } catch (error) { $('#firmwareProgress').textContent = ''; toast(error.message, true); }
}

const DIFF_KINDS = { changed: 'changed', only_a: 'only in A', only_b: 'only in B' };

// The verdict first, then a bar per memory area with the differences where they are, then both lists.
function compareHtml(report) {
  if (!report) return '<div class="empty-state">Choose two stored files on the left and press Compare by address.</div>';
  const spans = [];
  for (const [start, size] of [...report.a.blocks, ...report.b.blocks].sort((x, y) => x[0] - y[0])) {
    const last = spans.at(-1);
    if (last && start <= last[1] + 4096) last[1] = Math.max(last[1], start + size); else spans.push([start, start + size]);
  }
  const bars = spans.map(([start, end]) => `<div class="mm-region"><div><code>${hex(start)} – ${hex(end)}</code> <span class="muted">${formatBytes(end - start)}</span></div>
    <div class="cmp-bar">${report.ranges.filter((r) => r.address >= start && r.address < end).map((r) => `<i class="cmp-${r.kind}" style="left:${(r.address - start) / (end - start) * 100}%;width:${r.size / (end - start) * 100}%" title="${hex(r.address)}: ${DIFF_KINDS[r.kind]}, ${r.size} bytes ${escapeHtml(r.where)}"></i>`).join('')}</div></div>`).join('');
  const files = ['a', 'b'].map((key) => `<tr><td><b>${key.toUpperCase()}</b></td><td>${escapeHtml(report[key].name)}</td><td>${escapeHtml(report[key].format)}${report[key].base === null ? '' : ` at ${hex(report[key].base)}`}</td><td>${formatBytes(report[key].content)} not erased</td></tr>`).join('');
  const good = ['same', 'a_in_b', 'b_in_a'].includes(report.verdict);
  const bytes = (text, size) => `<code>${text.replace(/../g, '$& ').trim()}${size > 16 ? ' …' : ''}</code>`;
  const functions = report.functions?.length ? `<h3>Functions (${report.functions.length})</h3><table><thead><tr><th>change</th><th>name</th><th>in A</th><th>in B</th></tr></thead><tbody>${report.functions.slice(0, 1000).map((f) => `<tr><td>${f.change}</td><td>${escapeHtml(f.name)}</td>${['a', 'b'].map((key) => `<td>${f[`address_${key}`] === null ? '' : `<code>${hex(f[`address_${key}`])}</code> ${f[`size_${key}`]} B`}</td>`).join('')}</tr>`).join('')}</tbody></table>` : '';
  return `<p class="cmp-verdict ${good ? 'good' : 'bad'}">${escapeHtml(report.text)}</p>${report.notes.map((note) => `<p class="muted">${escapeHtml(note)}</p>`).join('')}
    <table>${files}</table>
    <div class="mm-legend">${Object.entries(DIFF_KINDS).map(([kind, label]) => `<span><i class="cmp-${kind}"></i>${label} · ${report.bytes[kind]} bytes</span>`).join('')}<span>the same · ${report.bytes.same} bytes</span></div>
    ${bars}
    ${report.ranges.length ? `<h3>Differences (${report.range_count})</h3><table><thead><tr><th>address</th><th>size</th><th></th><th>where</th><th>A</th><th>B</th></tr></thead><tbody>${report.ranges.map((r) => `<tr><td><code>${hex(r.address)}</code></td><td>${r.size}</td><td>${DIFF_KINDS[r.kind]}</td><td>${escapeHtml(r.where)}</td><td>${bytes(r.a, r.size)}</td><td>${bytes(r.b, r.size)}</td></tr>`).join('')}</tbody></table>` : ''}
    ${functions}`;
}

const hex = (value) => (value === null || value === undefined ? '' : '0x' + Number(value).toString(16).padStart(8, '0'));

// The facts a reader looks for first, per container: where the code starts, what it runs on, what memory it fills.
function firmwareFacts(report) {
  const rows = [];
  const coff = report.coff;
  if (coff) {
    rows.push(['Machine', coff.machine], ['Entry', coff.entry === null ? 'none' : hex(coff.entry)], ['Container', `COFF${coff.version}, TI's format before ELF`],
      ['Disassembled as', coff.disassembled_as || 'nothing: no disassembler here knows this processor'],
      ['Sections', `${coff.sections.filter((s) => s.size).length} with data`], ['Symbols', `${coff.symbols.length}`]);
    if (coff.word_bytes > 1) rows.push(['Addresses', `count ${coff.word_bytes * 8}-bit words; sizes are in bytes`]);
    coff.errors.forEach((error) => rows.push(['Error', error]));
  }
  const elf = report.elf, ihex = report.intel_hex, uf2 = report.uf2, raw = report.raw;
  if (elf?.available) {
    rows.push(['Machine', elf.machine], ['Entry', hex(elf.entry) + (elf.entry & 1 ? '  (Thumb: code at ' + hex(elf.entry - 1) + ')' : '')],
      ['Disassembled as', elf.disassembled_as || ''], ['Class, byte order', `ELF${elf.class}, ${elf.little_endian ? 'little' : 'big'} endian`],
      ['Sections', `${elf.sections.filter((s) => s.size).length} with data`], ['Symbols', `${elf.symbols.length} (${elf.symbols.filter((s) => s.type === 'STT_FUNC').length} functions)`]);
    elf.segments.filter((g) => g.type === 'PT_LOAD').forEach((g) => rows.push(['Load segment',
      `${hex(g.physical_address)} → ${hex(g.virtual_address)}, ${formatBytes(g.file_size)} in the file, ${formatBytes(g.memory_size)} in memory`]));
  } else if (elf) rows.push(['ELF', elf.reason || 'not decoded']);
  if (ihex) {
    rows.push(['Records', `${ihex.records}, ${formatBytes(ihex.data_bytes)} of data`]);
    ihex.ranges.forEach(([start, end]) => rows.push(['Range', `${hex(start)} – ${hex(end)} (end exclusive, ${formatBytes(end - start)})`]));
    ihex.errors.forEach((error) => rows.push(['Error', error]));
  }
  if (uf2) rows.push(['Blocks', `${uf2.block_count} of ${uf2.declared_block_count} (${uf2.invalid_blocks} invalid)`],
    ['Addresses', `${hex(uf2.address_min)} – ${hex(uf2.address_max)}`], ['Families', uf2.families.map(hex).join(', ')]);
  const tables = report.image?.vector_tables || [];
  tables.forEach((table, index) => rows.push([index ? 'Another vector table' : 'Vector table', `${hex(table.address)}: stack ${hex(table.stack)}, reset ${hex(table.reset)}`]));
  if (raw) rows.push(['Load address', hex(raw.base_address) + { vectors: '  (the vectors point into the file there)', evidence: '  (its pointers fit there: see the candidates)', given: '', unknown: '  (not known: give one at the left)' }[raw.base_from]]);
  const followed = report.image?.functions?.length || 0;
  if (followed) rows.push(['Code', `${followed} functions, ${report.image.executable_sections[0]?.instructions ?? 0} instructions found by following ${tables.length ? 'the vectors and pointers' : 'its pointers to functions'}`]);
  const vectors = tables.length || followed ? null : raw?.vector_table;
  if (vectors?.type === 'arm') rows.push(['Initial stack pointer', hex(vectors.initial_stack_pointer)],
    ['Reset vector', hex(vectors.reset_vector) + (vectors.thumb ? '  (Thumb)' : '')], ['Vector table', vectors.plausible ? 'plausible' : 'not plausible: wrong architecture or not a vector table']);
  else if (vectors?.type === 'avr') rows.push(['Reset instruction', vectors.reset_instruction]);
  else if (raw && !tables.length && !followed) rows.push(['Raw image', report.architecture_hint ? `no vector table found for ${report.architecture_hint}` : 'set an Architecture (cortex_m4, avr …) and analyze again to read its vector table and code']);
  return rows;
}

const MAP_KINDS = { 'code/data': 'code or data', text: 'text', sparse: 'mostly empty', packed: 'compressed or encrypted', zero: 'zeros', erased: 'erased (FF)' };

/** One bar per block of the image, its pieces coloured by what they hold, and the vector tables in it. */
function memoryMapHtml(image) {
  if (!image?.map?.regions?.length) return `<div class="empty-state">${escapeHtml(image?.error || 'This file holds no memory contents.')}</div>`;
  const cls = (kind) => 'mm-' + kind.replace(/\W+/g, '-');
  const legend = Object.entries(MAP_KINDS).filter(([kind]) => image.map.totals[kind])
    .map(([kind, label]) => `<span><i class="${cls(kind)}"></i>${label} · ${formatBytes(image.map.totals[kind])}</span>`).join('');
  const regions = image.map.regions.map((region) => `<div class="mm-region"><div><code>${hex(region.address)} – ${hex(region.address + region.size)}</code> <span class="muted">${formatBytes(region.size)}</span></div>
    <div class="mm-bar">${region.runs.map((run) => `<i class="${cls(run.kind)}" style="flex-grow:${run.size}" title="${hex(run.address)} – ${hex(run.address + run.size)}: ${MAP_KINDS[run.kind]}, ${formatBytes(run.size)}"></i>`).join('')}</div></div>`).join('');
  const tables = (image.vector_tables || []).map((table) => `<h3>Vector table at ${hex(table.address)}</h3>
    <p class="muted">Initial stack pointer ${hex(table.stack)}</p>${tableFromObjects(table.vectors.filter((v) => v.handler).map((v) => ({ vector: v.name, address: v.handler - 1 })), ['vector', 'address'])}`).join('');
  return `<div class="mm-legend">${legend}</div>${regions}<p class="muted">Judged in pieces of ${formatBytes(image.map.cell)}.</p>${tables}`;
}

function renderFirmwareReport() {
  const report = state.firmwareReport; const output = $('#firmwareReport');
  if (state.reportTab === 'compare') {
    output.classList.remove('empty-state');
    output.innerHTML = compareHtml(state.firmwareCompare);
    return;
  }
  if (!report) { output.innerHTML = '<div class="empty-state">Upload and analyze a firmware image.</div>'; return; }
  output.classList.remove('empty-state');
  const tab = state.reportTab;
  if (tab === 'summary') {
    const facts = firmwareFacts(report);
    output.innerHTML = `<div class="stats-grid">
      ${[['Format', report.format], ['Size', formatBytes(report.size)], ['Entropy', Number(report.entropy).toFixed(4)], ['SHA-256', report.sha256.slice(0, 16)+'…']].map(([label,value])=>`<div class="stat"><span>${label}</span><strong>${escapeHtml(value)}</strong></div>`).join('')}
    </div>${facts.length ? `<h3>Facts</h3><table class="kv">${facts.map(([key, value]) => `<tr><td>${escapeHtml(key)}</td><td><code>${escapeHtml(value)}</code></td></tr>`).join('')}</table>` : ''}
    ${baseHtml(report.raw)}
    <h3>Findings</h3>${report.findings.length ? `<table>${report.findings.map(item=>`<tr><td>${escapeHtml(item.severity)}</td><td>${escapeHtml(item.message)}</td><td>${hex(item.offset)}</td></tr>`).join('')}</table>` : '<p class="muted">No heuristic findings.</p>'}
    <details><summary>Container metadata (JSON)</summary><pre>${escapeHtml(JSON.stringify(report.elf || report.coff || report.uf2 || report.intel_hex || report.raw, null, 2).slice(0, 40000))}</pre></details>`;
  } else if (tab === 'chip') output.innerHTML = chipHtml(state.firmwareChip);
  else if (tab === 'map') output.innerHTML = memoryMapHtml(report.image);
  else if (tab === 'sections') output.innerHTML = tableFromObjects((report.elf || report.coff)?.sections || [], ['name','type','address','offset','size','entropy']);
  else if (tab === 'symbols') {             // named symbols by address; the linker's $t/$d/$a markers and section entries left out
    const symbols = ((report.elf || report.coff)?.symbols || []).filter((sym) => sym.name && !/^\$[atdx](\.|$)/.test(sym.name) && sym.type !== 'STT_SECTION')
      .sort((a, b) => a.address - b.address || a.name.localeCompare(b.name));
    const found = (report.image?.functions || []).map((address) => ({ name: `sub_${address.toString(16)}`, address, type: 'found by following the code' }));
    output.innerHTML = symbols.length ? tableFromObjects(symbols, ['name','address','size','bind','type']) : tableFromObjects(found, ['name','address','type']);
  }
  else if (tab === 'strings') output.innerHTML = tableFromObjects(report.strings || [], ['offset','encoding','value']);
  else if (tab === 'disassembly') {
    const sections = (report.elf || report.coff)?.executable_sections || [];
    const rows = sections.length ? sections.flatMap(section => (section.disassembly || []).map(item => ({ section: section.name, ...item })))
      : (report.image?.executable_sections || []).flatMap(section => section.disassembly.map(item => ({ section: section.name, ...item })));
    const notes = state.firmwareChip?.notes || {};
    const named = rows.map((row) => ({ ...row, registers: notes[row.address] || '' }));
    output.innerHTML = tableFromObjects(named, ['section', 'address', 'bytes', 'mnemonic', 'operands', ...(Object.keys(notes).length ? ['registers'] : [])]);
    output.querySelectorAll('tbody tr').forEach((row, index) => { row.dataset.address = named[index].address; });
  } else if (tab === 'hexdump') output.innerHTML = `<pre>${escapeHtml(report.hexdump_preview)}</pre>`;
}

function tableFromObjects(rows, columns) {
  if (!rows.length) return '<div class="empty-state">No data available. Install optional analysis dependencies when applicable.</div>';
  return `<table><thead><tr>${columns.map(column=>`<th>${escapeHtml(column)}</th>`).join('')}</tr></thead><tbody>${rows.slice(0,5000).map(row=>`<tr>${columns.map(column=>`<td>${escapeHtml(typeof row[column] === 'number' && (column.includes('address') || column === 'offset') ? '0x'+row[column].toString(16) : column === 'entropy' ? Number(row[column]).toFixed(3) : row[column])}</td>`).join('')}</tr>`).join('')}</tbody></table>`;
}

function installEmulationEvents() {
  $('#startSession').addEventListener('click', startSession);
  installConsole();
  $('#sessionUpload').addEventListener('change', (event) => addSessionFiles(event.target));
}

async function loadSessions() {
  state.sessions = await api('/api/sessions?limit=500');
  const sessionOptions = '<option value="">Select…</option>' + state.sessions.map(session => `<option value="${escapeHtml(session.id)}">${escapeHtml(session.status)} · ${escapeHtml(session.target)} · ${escapeHtml(formatTime(session.started_at))}</option>`).join('');
  for (const id of ['#monitorSession', '#rfSession']) { const list = $(id), kept = list.value; list.innerHTML = sessionOptions; if ([...list.options].some(o => o.value === kept)) list.value = kept; }
  if (!$('#monitorSession').value && $('#ws-monitor').classList.contains('active')) openMonitor();
  $('#logSession').innerHTML = '<option value="">All</option>' + sessionOptions.replace('<option value="">Select…</option>', '');
  $('#sessionRows').innerHTML = state.sessions.map(session => `
    <tr><td><span class="pill ${session.status === 'running' ? 'ok' : ''}">${escapeHtml(session.status)}</span></td><td>${escapeHtml(session.target)}</td><td>${formatTime(session.started_at)}</td><td><code>${escapeHtml((session.command || []).join(' '))}</code></td><td><button data-console="${escapeHtml(session.id)}">Console</button> ${session.status === 'running' || session.status === 'starting' ? `<button data-stop="${escapeHtml(session.id)}" class="danger">Stop</button>` : ''}</td></tr>`).join('');
  $$('[data-console]').forEach(button => button.addEventListener('click', () => openConsole(button.dataset.console)));
  $$('[data-stop]').forEach(button => button.addEventListener('click', () => stopSession(button.dataset.stop)));
}

/** Stores the picked files and chooses each in the list it belongs to, by its name. */
async function addSessionFiles(input) {
  try {
    for (const file of [...input.files]) {
      const form = new FormData(); form.append('file', file);
      const asset = await api('/api/assets', { method: 'POST', body: form });
      await loadAssets();
      $(/\.repl$/i.test(file.name) ? '#sessionPlatform' : /\.(resc|cfg|tcl)$/i.test(file.name) ? '#sessionScript' : '#sessionFirmware').value = asset.id;
    }
    toast('Stored locally');
  } catch (error) { toast(error.message, true); }
  input.value = '';
}

async function startSession() {
  const payload = {
    target: $('#sessionTarget').value,
    firmware_asset_id: Number($('#sessionFirmware').value) || null,
    platform_asset_id: Number($('#sessionPlatform').value) || null,
    script_asset_id: Number($('#sessionScript').value) || null,
    extra_args: shellSplit($('#sessionArgs').value),
    gdb_port: Number($('#sessionGdb').value) || null,
  };
  const address = $('#sessionAddress').value.trim();
  if (address && !/^(0x[0-9a-f]+|\d+)$/i.test(address)) return toast('The load address is a number such as 0x08000000', true);
  if (address) payload.load_address = Number(address);
  try {
    const session = await api('/api/sessions', { method: 'POST', body: JSON.stringify(payload) });
    await loadSessions(); $('#monitorSession').value = session.id; openConsole(session.id); toast(`Session ${session.id.slice(0, 8)} started`);
  } catch (error) { toast(error.message, true); }
}

/** The output of one session and a line to type into it. */
function openConsole(sessionId) {
  const session = state.sessions.find((item) => item.id === sessionId);
  if (!session) return;
  const renode = session.target === 'renode', running = session.status === 'running';
  state.console = { id: sessionId, last: 0 };
  $('#sessionConsole').hidden = false;
  $('#consoleName').textContent = `${session.target} ${sessionId.slice(0, 8)}${running ? '' : `, ${session.status}`}`;
  $('#consoleOutput').textContent = '';
  $$('[data-monitor]').forEach((button) => { button.hidden = !renode; button.disabled = !running; });
  $('#consoleInput').disabled = !running || session.target === 'openocd';
  clearInterval(state.consoleTimer);
  state.consoleTimer = setInterval(readConsole, 500);
  readConsole();
}

function closeConsole() {
  clearInterval(state.consoleTimer);
  state.console = null;
  $('#sessionConsole').hidden = true;
}

async function readConsole() {
  const own = state.console;
  if (!own || own.busy || document.hidden || !$('#consoleOutput').offsetParent) return;
  own.busy = true;
  try {
    const rows = await api(`/api/logs?session_id=${encodeURIComponent(own.id)}&limit=2000&after_id=${own.last}`);
    if (state.console !== own || !rows.length) return;
    own.last = rows[0].id;
    const output = $('#consoleOutput'), atEnd = output.scrollTop + output.clientHeight >= output.scrollHeight - 8;
    output.insertAdjacentHTML('beforeend', rows.reverse().map((row) => `<span class="${escapeHtml(row.level)}">${escapeHtml(row.message)}\n</span>`).join(''));
    while (output.childElementCount > 5000) output.firstElementChild.remove();
    if (atEnd) output.scrollTop = output.scrollHeight;
    if (rows.some((row) => row.source === 'emulation' && /exited|stopped/i.test(row.message))) await loadSessions();
  } catch (error) { clearInterval(state.consoleTimer); toast(error.message, true); }
  finally { own.busy = false; }
}

async function typeIntoSession(line) {
  if (!state.console || !line.trim()) return;
  try { await api(`/api/sessions/${state.console.id}/input`, { method: 'POST', body: JSON.stringify({ line }) }); setTimeout(readConsole, 120); }
  catch (error) { toast(error.message, true); }
}

function installConsole() {
  const typed = []; let at = 0;
  $$('[data-monitor]').forEach((button) => button.addEventListener('click', () => typeIntoSession(button.dataset.monitor)));
  $('#consoleClose').addEventListener('click', closeConsole);
  $('#consoleInput').addEventListener('keydown', (event) => {
    if (event.key === 'Enter') { const line = event.target.value; if (line.trim()) typed.push(line); at = typed.length; event.target.value = ''; typeIntoSession(line); }
    else if (event.key === 'ArrowUp' || event.key === 'ArrowDown') {
      event.preventDefault();
      at = Math.max(0, Math.min(typed.length, at + (event.key === 'ArrowUp' ? -1 : 1)));
      event.target.value = typed[at] || '';
    }
  });
}

async function stopSession(sessionId) {
  try { await api(`/api/sessions/${sessionId}/stop`, { method: 'POST' }); await loadSessions(); toast('Session stopped'); }
  catch (error) { toast(error.message, true); }
}

function shellSplit(value) {
  const result = []; let current = ''; let quote = null;
  for (let index=0; index<value.length; index++) {
    const character = value[index];
    if (quote) { if (character === quote) quote = null; else current += character; }
    else if (character === '"' || character === "'") quote = character;
    else if (/\s/.test(character)) { if (current) { result.push(current); current=''; } }
    else current += character;
  }
  if (current) result.push(current); return result;
}

function installLogEvents() {
  $('#refreshLogs').addEventListener('click', refreshLogs);
  $('#exportLogs').addEventListener('click', exportLogs);
  $('#liveLogs').addEventListener('click', () => setLiveLogs(!state.liveLogs));
  $('#firstError').addEventListener('click', showFirstError);
  $('#explainCrash').addEventListener('click', () => explainCrash());
  $('#pasteCrash').addEventListener('click', pasteCrash);
  $('#logFirmware').addEventListener('change', locateLogs);
}

function logParams() {
  const params = new URLSearchParams();
  if ($('#logSession').value) params.set('session_id', $('#logSession').value);
  if ($('#logLevel').value) params.set('level', $('#logLevel').value);
  if ($('#logSource').value) params.set('source', $('#logSource').value);
  if ($('#logSearch').value) params.set('search', $('#logSearch').value);
  return params;
}

async function refreshLogs() {
  const params = logParams();
  params.set('limit', '20000');
  try { state.logs = await api(`/api/logs?${params}`); renderLogs(); locateLogs(); }
  catch (error) { toast(error.message, true); }
}

const LOG_LIMIT = 20000;

/** New lines go on top; a reader who scrolled down keeps the lines they are looking at. */
async function tailLogs() {
  if (!state.liveLogs || state.tailing || document.body.dataset.workspace !== 'logs' || document.hidden) return;
  state.tailing = true;
  try {
    const params = logParams();
    params.set('after_id', String(state.logs.reduce((top, log) => Math.max(top, log.id), 0)));
    params.set('limit', '5000');
    const fresh = await api(`/api/logs?${params}`);
    if (fresh.length) {
      const output = $('#logOutput'), before = output.scrollHeight, at = output.scrollTop;
      state.logs = [...fresh, ...state.logs].slice(0, LOG_LIMIT);
      if (output.querySelector('.log-line')) output.insertAdjacentHTML('afterbegin', fresh.map(logLine).join('')); else renderLogs();
      while (output.children.length > LOG_LIMIT) output.lastElementChild.remove();
      if (at > 4) output.scrollTop = at + output.scrollHeight - before;
      locateLogs();
    }
  } catch (error) { setLiveLogs(false); toast(`Live: ${error.message}`, true); }
  finally { state.tailing = false; }
}

function setLiveLogs(on) {
  state.liveLogs = on;
  $('#liveLogs').classList.toggle('active', on);
  $('#liveLogs').setAttribute('aria-pressed', String(on));
  clearInterval(state.liveTimer);
  if (on) { refreshLogs(); state.liveTimer = setInterval(tailLogs, 1000); }
}

const CODE_ADDRESS = /\b0x[0-9a-fA-F]{5,8}\b/g;

function logLine(log) {
  const message = escapeHtml(log.message).replace(CODE_ADDRESS, (text) => {
    const place = state.places?.[Number(text)];
    return place ? `${text}<em class="log-place">${escapeHtml(place)}</em>` : text;
  });
  return `<div class="log-line ${escapeHtml(log.level)}" data-id="${log.id}"><span>${formatTime(log.timestamp)}</span><span>${escapeHtml(log.level)}</span><span>${escapeHtml(log.source)}</span><span>${message}</span></div>`;
}

function renderLogs() {
  $('#logOutput').innerHTML = state.logs.map(logLine).join('') || '<div class="empty-state">No matching log records.</div>';
}

/** Function and source line for the addresses on screen, from the chosen firmware. */
async function locateLogs() {
  const firmware = Number($('#logFirmware').value) || null;
  if (state.placesOf !== firmware) { state.places = {}; state.asked = new Set(); state.placesOf = firmware; if (!firmware) return renderLogs(); }
  if (!firmware) return;
  const wanted = [...new Set(state.logs.flatMap((log) => log.message.match(CODE_ADDRESS) || []).map(Number))].filter((a) => !state.asked.has(a)).slice(0, 5000);
  if (!wanted.length) return;
  wanted.forEach((a) => state.asked.add(a));
  try {
    const answer = await api('/api/logs/locate', { method: 'POST', body: JSON.stringify({ firmware_asset_id: firmware, addresses: wanted }) });
    if (state.placesOf !== firmware) return;
    if (!answer.symbols) return toast('This firmware file has no symbols: choose the .elf of the build', true);
    Object.assign(state.places, answer.places);
    if (Object.keys(answer.places).length) { const at = $('#logOutput').scrollTop; renderLogs(); $('#logOutput').scrollTop = at; }
  } catch (error) { toast(error.message, true); }
}

function showFirstError() {
  const first = state.logs.findLast((log) => log.level === 'ERROR');           // the list has the newest on top
  if (!first) return toast('No error in this list');
  const line = $(`#logOutput [data-id="${first.id}"]`);
  $$('#logOutput .log-line.found').forEach((other) => other.classList.remove('found'));
  line?.classList.add('found');
  line?.scrollIntoView({ block: 'center' });
}

async function explainCrash(text = '') {
  const session = $('#logSession').value;
  if (!text && !session) return toast('Choose a session, or paste a report', true);
  try {
    const report = await api('/api/logs/explain', { method: 'POST',
      body: JSON.stringify({ text, session_id: session || null, firmware_asset_id: Number($('#logFirmware').value) || null }) });
    renderCrash(report);
  } catch (error) { toast(error.message, true); }
}

function renderCrash(report) {
  const box = $('#crashReport');
  box.hidden = false;
  const close = '<button class="link crash-close" title="Close">×</button>';
  if (!report.found) {
    box.innerHTML = `${close}<h2>No crash report found</h2><p class="muted">${report.searched === undefined ? 'The text names no fault registers and no program counter.' : `Looked at ${report.searched} lines of this session for a fault, a panic or a failed assertion.`}</p>`;
  } else {
    const places = report.places.map((p) => `<tr><td>${escapeHtml(p.title)}</td><td><code>${hex(p.address)}</code></td><td>${p.text ? `<b>${escapeHtml(p.text)}</b>` : '<span class="muted">choose the ELF file as Firmware to see the source line</span>'}${p.file ? `<br><span class="muted">${escapeHtml(p.file)}</span>` : ''}${p.doubt ? `<br><span class="danger-text">${escapeHtml(p.doubt)}</span>` : ''}</td></tr>`).join('');
    box.innerHTML = `${close}<h2>${report.causes.length ? 'Why it crashed' : 'Crash report'}${report.thread ? ` <span class="muted">thread ${escapeHtml(report.thread)}</span>` : ''}</h2>
      ${report.reason ? `<p>${escapeHtml(report.reason)}</p>` : ''}
      ${report.causes.map((c) => `<p><b>${escapeHtml(c.text)}</b> <code>${escapeHtml(c.name)}</code><br><span class="muted">${escapeHtml(c.advice)}</span></p>`).join('')
        || '<p class="muted">The report has no fault status (CFSR), so the kind of fault is not known.</p>'}
      ${report.notes.map((note) => `<p>${escapeHtml(note)}</p>`).join('')}
      ${places ? `<table class="kv">${places}</table>` : ''}
      <details><summary>The report it was read from</summary><pre>${escapeHtml(report.text)}</pre></details>`;
  }
  box.querySelector('.crash-close').addEventListener('click', () => { box.hidden = true; });
}

function pasteCrash() {
  const box = $('#crashReport');
  box.hidden = false;
  box.innerHTML = `<button class="link crash-close" title="Close">×</button><h2>Explain a crash report</h2>
    <p class="muted">Paste what the firmware printed, or the report of the Debug probe's Crash page. It stays on this computer.</p>
    <textarea rows="8" spellcheck="false" placeholder="CFSR=0x00008200 HFSR=0x40000000 BFAR=0x40013000&#10;PC=0x080007e4 LR=0x080003e5"></textarea><button class="primary">Explain</button>`;
  box.querySelector('.crash-close').addEventListener('click', () => { box.hidden = true; });
  box.querySelector('.primary').addEventListener('click', () => { const text = box.querySelector('textarea').value; if (text.trim()) explainCrash(text); });
  box.querySelector('textarea').focus();
}

function exportLogs() {
  const rows = [['timestamp','level','source','session_id','message'], ...state.logs.map(log => [log.timestamp, log.level, log.source, log.session_id || '', log.message])];
  const csv = rows.map(row => row.map(value => `"${String(value).replaceAll('"','""')}"`).join(',')).join('\n');
  const link = document.createElement('a'); link.href = URL.createObjectURL(new Blob([csv], {type:'text/csv'})); link.download = 'embeddyn-logs.csv'; link.click(); URL.revokeObjectURL(link.href);
}

async function downloadBundledAsset(name) {
  try {
    const response = await fetch(`/api/studio/bundled-assets/${encodeURIComponent(name)}`);
    if (!response.ok) throw new Error(await response.text());
    const link = document.createElement('a');
    link.href = URL.createObjectURL(await response.blob());
    link.download = name;
    link.click();
    URL.revokeObjectURL(link.href);
  } catch (error) { toast(error.message, true); }
}

// -- workspace shell ------------------------------------------------------------------------------------------------
const WORKSPACES = ['design', 'monitor', 'rf', 'firmware', 'emulation', 'catalog', 'builder', 'pins', 'logs', 'settings', 'hdl', 'fpgadebug', 'harness', 'probe', 'loader', 'mechanical', 'states', 'uidesign', 'leds', 'control', 'bench', 'sdr', 'performance', 'power', 'realparts', 'hall', 'drone', 'disc', 'floppy', 'fan', 'cryo', 'computer', 'laser', 'slicer', 'gears', 'watch'];
WORKSPACES.push(...$$('#activity [data-ws^="plugin-"]').map((button) => button.dataset.ws));      // of the plugins (gui/server.py puts them into the page)

let fixed = null;                    // in a workspace's own window: the workspace it shows
export function showWorkspace(name) {
  if (!WORKSPACES.includes(name)) name = 'design';
  if (fixed && name !== fixed) {       // another workspace is asked for: it opens in the Lab window this one belongs to
    try { window.opener?.embeddynLab?.windows?.show(name); } catch { /* the Lab window is gone */ }
    return;
  }
  $$('#activity [data-ws]').forEach((button) => button.classList.toggle('active', button.dataset.ws === name));
  $$('.workspace').forEach((panel) => panel.classList.toggle('active', panel.id === `ws-${name}`));
  document.body.dataset.workspace = name;
  if (!detachedWs) localStorage.setItem('embeddynLabWorkspace', name);
  const title = ($(`#activity [data-ws="${name}"]`)?.title || '').replace(/ \(Alt\+\d\)$/, '');
  $('#ws-title').textContent = title.split(':')[0];
  $('#sb-ws').textContent = title;
  if (!['design', 'builder', 'pins'].includes(name)) ensureStudio();
  if (name === 'monitor') openMonitor();
  if (name === 'rf') { loadRFCapabilities(); renderRFConstruction(); renderRFDashboard(); }
  if (name === 'logs') refreshLogs();
  if (name === 'emulation') loadSessions().catch((error) => toast(error.message, true));
  if (name === 'catalog' && !state.components.length) loadComponents().catch((error) => toast(error.message, true));
  window.dispatchEvent(new Event('resize'));       // canvases of the shown workspace take their size
  document.dispatchEvent(new CustomEvent('workspace', { detail: name }));
}

async function ensureStudio() {
  if (state.loaded) return;
  state.loaded = true;
  try {
    await refreshStudioData();
  } catch (error) {
    state.loaded = false;
    toast(`Studio: ${error.message}`, true);
  }
}

async function refreshStudioData() {
  state.health = await api('/api/health');
  renderHealth();
  await Promise.all([loadAssets(), loadSessions(), loadRFCapabilities()]);
  renderRFConstruction();
  renderRFDashboard();
}

function renderHealth() {
  const health = state.health;
  $('#sb-catalog').textContent = `catalog ${health.catalog?.total ?? 0}`;
  $('#sb-data').textContent = health.data_dir || '';
  $('#sb-data').title = `Studio data folder (SQLite and content-addressed assets): ${health.data_dir}`;
  $('#healthDetails').innerHTML = `
    <table class="kv">
      <tr><td>Data folder</td><td><code>${escapeHtml(health.data_dir)}</code></td></tr>
      <tr><td>Workspace</td><td><code>${escapeHtml(health.workspace)}</code></td></tr>
      <tr><td>Catalog</td><td>${Number(health.catalog?.total ?? 0)} components</td></tr>
      <tr><td>Mode</td><td>loopback only (same-origin requests)</td></tr>
    </table>`;
  renderToolchain(health.toolchain || {});
}

function renderToolchain(toolchain) {
  const entries = Object.entries(toolchain);
  $('#toolchainCards').innerHTML = entries.map(([name, path]) => `
    <div class="stat ${path ? 'ok' : 'missing'}"><span>${escapeHtml(name)}</span><strong>${path ? 'ready' : 'missing'}</strong><small>${escapeHtml(path || 'not found on PATH / environment')}</small></div>`).join('');
  $('#sb-tools').innerHTML = entries.map(([name, path]) => `<span class="sb-led ${path ? 'on' : ''}" title="${escapeHtml(name)}: ${escapeHtml(path || 'missing')}">${escapeHtml(name)}</span>`).join('');
}

// -- component catalog ----------------------------------------------------------------------------------------------
async function loadComponents() {
  const params = new URLSearchParams({
    query: $('#componentSearch').value.trim(), kind: $('#componentKind').value, bus: $('#componentBus').value,
    tier: $('#componentTier').value, limit: '1000',
  });
  state.components = await api(`/api/components?${params}`);
  await catalogue.ready();
  renderComponents();
}

let chosen = null;                                                   // the id of the component at the side
function renderComponents() {
  const table = document.documentElement.dataset.partsView === 'list';
  $('#componentTable').hidden = !table;
  $('#componentCards').hidden = table;
  $('#catalogCount').textContent = state.components.length < 1000 ? `${state.components.length} found` : 'the first 1000: search or filter for the others';
  if (!table) {
    $('#componentRows').replaceChildren();
    $('#componentCards').replaceChildren(state.components.length ? catalogue.cards(state.components, { choose: selectComponent, open: (index) => buildFromComponent(state.components[index]) }) : Object.assign(document.createElement('p'), { className: 'empty-state', textContent: 'No matching components.' }));
    markComponent();
    return;
  }
  $('#componentCards').replaceChildren();
  $('#componentRows').innerHTML = state.components.map((component, index) => `
    <tr data-index="${index}"><td class="cat-pic"></td><td>${escapeHtml(component.kind)}</td><td><b>${escapeHtml(component.model)}</b></td>
      <td>${escapeHtml(component.vendor)}</td><td>${escapeHtml(component.bus)}</td><td>${escapeHtml(component.tier)}</td>
      <td><code>${escapeHtml(component.class_name || '')}</code></td></tr>`).join('')
    || '<tr><td colspan="7" class="empty-cell">No matching components.</td></tr>';
  $$('#componentRows tr[data-index]').forEach((row) => {
    row.addEventListener('click', () => selectComponent(Number(row.dataset.index)));
    row.addEventListener('dblclick', () => buildFromComponent(state.components[Number(row.dataset.index)]));
  });
  catalogue.fill($$('#componentRows tr[data-index]'), state.components);
  markComponent();
}
function markComponent() {
  const at = state.components.findIndex((c) => c.id === chosen);
  $$('#componentRows tr').forEach((row) => row.classList.toggle('sel', at >= 0 && Number(row.dataset.index) === at));
  $$('#componentCards .pv-item').forEach((card) => card.setAttribute('aria-pressed', String(at >= 0 && Number(card.dataset.index) === at)));
}

function selectComponent(index) {
  const component = state.components[index];
  if (!component) return;
  chosen = component.id;
  markComponent();
  const meta = component.metadata || {};
  const shaped = Array.isArray(meta.shape);
  $('#componentDetail').innerHTML = `
    <h3>${escapeHtml(component.vendor)} ${escapeHtml(component.model)}</h3>
    ${shaped ? `<canvas id="componentShape" title="Drag to turn, wheel to zoom"></canvas>` : '<div id="componentPicture" class="pv-host"></div>'}
    <h4>How it connects</h4><div id="componentBlock" class="ps-pins"></div>
    ${shaped ? `<div class="btn-row"><button class="primary" id="catalogScene" title="Add it to the open project as a body of the Design workspace's 3-D view">Add to the 3-D view</button>
        <button id="catalogProto" title="Download its Webots PROTO (${escapeHtml(meta.webots?.device || 'Solid')})">Webots PROTO</button>
        ${meta.lab_board ? '<button id="catalogBoard" title="Add the board to the open project: it boots firmware in Renode">Add the dev board</button>' : ''}</div>` : ''}
    <table class="kv">${[['ID', component.id], ['Kind', component.kind], ['Bus', component.bus], ['Tier', component.tier],
      ['Renode class', component.class_name], ['Rank', component.rank],
      ...Object.entries(meta).filter(([k]) => k !== 'shape').slice(0, 16).map(([k, v]) => [k, typeof v === 'object' ? JSON.stringify(v) : v])]
      .map(([k, v]) => `<tr><td>${escapeHtml(k)}</td><td>${escapeHtml(v ?? '—')}</td></tr>`).join('')}</table>
    <div class="btn-row">${programmerButtons(component).map(([tool, label]) => `<button class="primary" data-programmer="${tool}">${label}</button>`).join('')}
      <button class="${programmerButtons(component).length ? '' : 'primary'}" id="catalogBuild">Build a part from it…</button></div>`;
  $('#catalogBuild').onclick = () => buildFromComponent(component);
  if (shaped) showShape(component);
  catalogue.show(component, { block: $('#componentBlock'), picture: $('#componentPicture'), drawn: shaped });
  $$('#componentDetail [data-programmer]').forEach((button) => {
    button.onclick = () => openInProgrammer(component, button.dataset.programmer);
  });
}

// An Arduino catalog part (embeddyn/mechatronics/arduino_parts.py): its shape turns in the detail panel, and it goes
// into the open project as a 3-D body, as a dev board, or out to Webots as a PROTO.
function showShape(component) {
  const meta = component.metadata, canvas = $('#componentShape');
  const camera = cameraFor(meta.size_mm || [40, 20, 20]);
  const low = Math.min(0, ...meta.shape.map((p) => p.p[1] - p.s[1] / 2));
  const slugOf = meta.slug || component.id.split(':').pop();
  const bodies = primBodies(meta.shape, [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, -low * 0.001, 0, 1],
    meta.panel ? { panel: meta.panel, texture: patternFor(slugOf, meta.panel) } : {});
  const draw = () => paint(canvas, camera, bodies, { sky: ['#3b4250', '#20242a'], floor: { size: 0.4, tile: 0.01, y: 0 } });
  orbit(canvas, camera, draw, { min: 0.01, max: 1 });
  requestAnimationFrame(draw);
  const slug = meta.slug || component.id.split(':').pop();
  $('#catalogProto').onclick = () => { window.location.href = `/api/arduino/proto?id=${encodeURIComponent(slug)}`; };
  const add = async (partId, change) => {
    if (!lab.graph) return toast('Open or create a project first', true);
    try {
      const { addPart } = await import('./ops.js');
      const nodes = lab.graph.nodes || [];
      const y = nodes.length ? Math.max(...nodes.map((n) => n.y + 60 + 10 * n.ports.length)) + 40 : 60;
      const node = await addPart(partId, (nodes.length ? Math.min(...nodes.map((n) => n.x)) : 60) + 80, y + 20);
      change?.(node);
      showWorkspace('design');
      document.dispatchEvent(new CustomEvent('catalog:added', { detail: node.id }));
    } catch (error) { toast(error.message, true); }
  };
  $('#catalogScene').onclick = () => add('scene_part', (node) => {
    node.settings.component = slug;
    const taken = lab.graph.nodes.filter((n) => n.kind === 'scene' && n !== node);
    node.settings.x = Math.round((taken.length ? Math.max(...taken.map((n) => Number(n.settings.x || 0))) + 0.12 : 0) * 100) / 100;
  });
  if ($('#catalogBoard')) $('#catalogBoard').onclick = () => add(`devboard_${meta.lab_board}`);
}

// A programming target (tools/programmer_catalog.py) opens in the GUI of the tool that knows it.
function programmerButtons(component) {
  const tools = component.metadata?.tools || [];
  const buttons = [];
  if (tools.includes('OpenOCD') && component.metadata.openocd_config?.startsWith('target/')) buttons.push(['probe', 'Open in OpenOCD Studio']);
  if (tools.includes('openFPGALoader') && component.kind === 'fpga') buttons.push(['loader', 'Open in FPGA loader']);
  if (tools.includes('openFPGALoader') && component.kind === 'memory') buttons.push(['loader', 'Show in FPGA loader']);
  return buttons;
}

function openInProgrammer(component, tool) {
  const meta = component.metadata || {};
  const choice = tool === 'probe' ? { target: meta.openocd_config.replace(/^target\//, '') }
    : component.kind === 'fpga' ? { part: component.model.toLowerCase() } : { tab: 'catalogs' };
  showWorkspace(tool);
  document.dispatchEvent(new CustomEvent('programmer:open', { detail: { tool, choice } }));
}

function buildFromComponent(component) {
  if (!component) return;
  document.dispatchEvent(new CustomEvent('builder:catalog', { detail: component }));
}

async function importComponentLibrary() {
  const file = $('#componentImport').files[0];
  if (!file) return toast('Choose a component library (.json or .csv)', true);
  const form = new FormData();
  form.append('file', file);
  try {
    const result = await api('/api/components/import', { method: 'POST', body: form });
    toast(`${result.imported} components imported`);
    state.health.catalog = result.catalog;
    renderHealth();
    await loadComponents();
  } catch (error) { toast(error.message, true); }
}

function installCatalogEvents() {
  let timer;
  ['#componentSearch', '#componentKind', '#componentBus', '#componentTier'].forEach((selector) => $(selector)
    .addEventListener('input', () => { clearTimeout(timer); timer = setTimeout(() => loadComponents().catch((e) => toast(e.message, true)), 180); }));
  $('#catalogCount').after(viewSwitch());
  new MutationObserver(() => { if (state.components.length) renderComponents(); }).observe(document.documentElement, { attributes: true, attributeFilter: ['data-parts-view'] });
  $('#componentImportBtn').addEventListener('click', importComponentLibrary);
}

function installSettingsEvents() {
  $('#downloadComponentModels').addEventListener('click', () => downloadBundledAsset('renode-external-components-overlay.zip'));
  $('#downloadCatalog').addEventListener('click', () => downloadBundledAsset('components.csv'));
}

function mirrorRunState() {
  const pill = $('#sim-status'), time = $('#sim-time');
  const update = () => { $('#sb-sim').textContent = `${pill.textContent} · ${time.textContent}`; $('#sb-sim').className = `sb-item run-${pill.className.replace('pill', '').trim()}`; };
  new MutationObserver(update).observe(pill, { childList: true, characterData: true, subtree: true, attributes: true });
  new MutationObserver(update).observe(time, { childList: true, characterData: true, subtree: true });
  update();
}

function bootstrap() {
  mirrorRunState();
  $$('#activity [data-ws]').forEach((button) => button.addEventListener('click', () => showWorkspace(button.dataset.ws)));
  document.addEventListener('keydown', (event) => {
    if (!event.altKey || event.ctrlKey || event.metaKey) return;
    const index = event.key === '0' ? 9 : Number(event.key) - 1;     // Alt+1 … Alt+9, Alt+0
    if (/^[0-9]$/.test(event.key) && index >= 0 && index < WORKSPACES.length) { event.preventDefault(); showWorkspace(WORKSPACES[index]); }
  });
  installThemeButton();
  $('#btn-settings').addEventListener('click', () => showWorkspace('settings'));
  installMonitorEvents();
  installRFEvents();
  installFirmwareEvents();
  installEmulationEvents();
  installLogEvents();
  installCatalogEvents();
  installSettingsEvents();
  renderRFConstruction();
  renderRFDashboard();
  window.addEventListener('resize', () => {
    const ws = document.body.dataset.workspace;
    if (ws === 'rf') {
      if (state.rfTouchstone) renderRFTouchstone(state.rfTouchstone);
      if (state.rfNoise) renderRFNoise(state.rfNoise);
      renderRFConstruction();
    }
  });
  showWorkspace(detachedWs || new URLSearchParams(location.search).get('detach') || new URLSearchParams(location.search).get('ws') || localStorage.getItem('embeddynLabWorkspace') || 'design');
  if (detachedWs && WORKSPACES.includes(detachedWs)) fixed = detachedWs;
  setTimeout(ensureStudio, 400);                    // the status bar's tool and catalog state
}

bootstrap();
