// embeddyn Lab: the LEDs workspace. A controller for addressable LED chains (WS2812 / SK6812 / APA102 / SK9822):
// effects with speed and intensity, palettes, segments, three colours, master brightness and a current limit,
// presets and playlists, on the chains of the project (catalog parts on the schematic, the same ones the 3-D and
// bench views draw), on a catalog part, or on a strip, ring or matrix of any size. The preview runs here
// (ledfx.js); while a chain of the schematic is shown, the 3-D view lights the part with the same colours.
// "The run's frames" shows instead what the emulated firmware sent to the chain (the frame signal of the part, the
// pictures of /api/display, as the 3-D view does), with the current it draws. Export writes the show as an Arduino
// sketch or a C header (leds.py) for the emulated or a real board.
import * as scope from './systree.js';
import {
  CORNERS, EFFECTS, EFFECT_BY_ID, PALETTES, fitShow, hexRgb, layoutFromShape, matrixLayout, newSegment, newShow, normWiring,
  paletteTable, player, playlistAt, renderFrames, rgbHex, ringLayout, stripLayout, finishFrame, wiringOf, wiringsTo,
  tileWiring, wiringOut, wiringSettings,
} from './ledfx.js';
import { MATERIALS, checkModule, diffuse, diffusionKernel, jointPoints, mechOf, moduleScad, normMech, optics, cellParts,
  shapePitch, wallNotches } from './ledmech.js';
import { decodeFrame, loadShapes, shapes } from './render3d.js';
import { api, data, emit, markDirty, on, showModal, state, toast } from './store.js';

const $ = (id) => document.getElementById(id);
const el = (tag, props = {}, ...kids) => { const e = Object.assign(document.createElement(tag), props); e.append(...kids.filter((k) => k != null)); return e; };

const ui = {
  chain: 'custom', custom: { kind: 'strip', count: 30, wiring: normWiring({ cols: 16, rows: 16, zigzag: true }) },
  wirings: {},
  sizes: new Map(),            // chain key -> LEDs it had (segments that reached the end grow with it)
  panel: '',                   // the panel ("x,y" in the panel grid) whose wiring the Matrix panel edits; '' all of them
  mechs: {},                   // chain key -> mechanics tried on a catalog part or my own matrix (a schematic part keeps them in its settings)
  look: 'leds',                // leds | diffused | build: what the preview shows of a matrix
  kernel: null,                // {key, kernel}: the diffuser's light per cell, kept while the mechanics stay the same
  shows: new Map(),            // chain key -> show
  seg: 0,                      // the segment being edited
  mode: 'effect',              // effect | run
  saved: { presets: [], playlists: [] },
  playing: null,               // {list, start, index}
  layout: stripLayout(30), player: player(1), t0: performance.now(), frame: null, fps: 0,
  run: { key: '', colors: null, note: '' },
};

// -- chains ---------------------------------------------------------------------------------------------------------------
function chainParts() {
  const table = shapes() || {};
  return Object.entries(table).filter(([, p]) => p.chain).map(([id, p]) => ({ id, part: p }));
}
function schematicChains() {
  const table = shapes() || {};
  return scope.only(state.graph?.nodes || []).filter((n) => n.icon === 'part' && table[n.settings?.component]?.chain)
    .map((n) => ({ node: n, part: table[n.settings.component] }));
}
function chainChoices() {
  const out = schematicChains().map(({ node, part }) => {
    const w = wiringOf(node.settings, part), many = w && w.panels_x * w.panels_y > 1;
    const size = !w ? `${part.chain.leds} LEDs` : `${many ? `${w.panels_x} × ${w.panels_y} panels of ` : ''}${w.cols} × ${w.rows}, ${w.cols * w.rows * w.panels_x * w.panels_y} LEDs`;
    return { key: `node:${node.id}`, text: `${node.label || node.id} — ${node.settings.component} (${size})`, group: 'On the schematic' };
  });
  for (const { id, part } of chainParts()) out.push({ key: `part:${id}`, text: `${id} (${part.chain.leds} LEDs, ${part.chain.frames})`, group: 'Catalog parts' });
  out.push({ key: 'custom', text: 'Strip, ring or matrix of my own', group: 'Any size' });
  return out;
}
/** What is chosen: {key, node?, part?, layout, chip}. */
function current() {
  const key = ui.chain, table = shapes() || {};
  if (key.startsWith('node:')) {
    const node = state.graph?.nodes.find((n) => n.id === key.slice(5));
    const part = node && table[node.settings?.component];
    if (part?.chain) return { key, node, part, layout: wired(layoutFromShape(part), wiringOf(node.settings, part)), chip: part.chain.frames };
  }
  if (key.startsWith('part:') && table[key.slice(5)]?.chain) {
    const part = table[key.slice(5)];
    return { key, part, layout: wired(layoutFromShape(part), ui.wirings[key]), chip: part.chain.frames };
  }
  const c = ui.custom, n = Math.max(1, Math.min(1024, Math.round(c.count)));
  const layout = c.kind === 'matrix' ? matrixLayout(c.wiring.cols, c.wiring.rows, c.wiring) : c.kind === 'ring' ? ringLayout(n) : stripLayout(n);
  return { key: `custom:${c.kind}:${layout.n}`, layout, chip: 'WS2812' };
}
/** A matrix laid out by a wiring of its own, when it has one. */
const wired = (layout, wiring) => (wiring && layout.kind === 'matrix' ? matrixLayout(wiring.cols, wiring.rows, wiring) : layout);

/** The wiring of the chosen matrix and where a change of it goes (null for a strip or ring). */
function matrixOf(cur) {
  if (cur.layout.kind !== 'matrix') return null;
  const wiring = cur.layout.wiring || normWiring({ cols: cur.layout.cols, rows: cur.layout.rows });
  if (cur.node) return { wiring, where: `saved in the settings of ${cur.node.id}`, save: (w) => { Object.assign(cur.node.settings, wiringSettings(w)); markDirty(); } };
  if (cur.part) return { wiring, where: 'tried here only', save: (w) => { ui.wirings[cur.key] = w; chainChanged(); } };
  return { wiring, where: '', save: (w) => { ui.custom.wiring = w; chainChanged(); } };
}
/** The mechanics of the chosen matrix (pitch, capacitors, diffuser, grid, joints) and where a change goes. */
function mechFor(cur) {
  if (cur.layout.kind !== 'matrix') return null;
  const pitch = cur.part ? shapePitch(cur.part, 8) : 10, key = cur.part ? cur.key : 'custom';
  if (cur.node) return { mech: mechOf(cur.node.settings, pitch) || normMech({}, pitch), where: `saved in the settings of ${cur.node.id}`,
    save: (m) => { Object.assign(cur.node.settings, m); markDirty(); } };
  return { mech: normMech(ui.mechs[key] || {}, pitch), where: cur.part ? 'tried here only: put the part on the schematic to keep it' : '',
    save: (m) => { ui.mechs[key] = m; mechPanel(); if (ui.frame) paint(ui.frame.rgb); } };
}
function show() {
  const cur = current();
  if (!ui.shows.has(cur.key)) ui.shows.set(cur.key, newShow(cur.layout.n));
  return ui.shows.get(cur.key);
}
function segment() {
  const s = show();
  ui.seg = Math.max(0, Math.min(ui.seg, s.segments.length - 1));
  return s.segments[ui.seg];
}

// -- drawing ----------------------------------------------------------------------------------------------------------------
/** A matrix seen through its diffuser, or its parts: LEDs, capacitors, grid walls with notches, joint posts. */
function paintMech(ctx, L, colors, m, ox, oy, k) {
  const span = Math.max(L.cols - 1, L.rows - 1), cell = span ? k / span : k;
  const first = L.leds.find((l) => l.col === 0 && l.row === 0) || L.leds[0];
  const X = ox + first.x * k - cell / 2, Y = oy + first.y * k - cell / 2, mm = cell / m.pitch;
  const cells = L.leds.map((l) => [l.col, l.row]), rgb = colors || new Uint8Array(L.n * 3);
  const w = L.wiring || normWiring({ cols: L.cols, rows: L.rows });
  if (ui.look === 'diffused') {
    if (!m.diffuser) {
      ctx.fillStyle = '#858d97'; ctx.font = '13px sans-serif'; ctx.textAlign = 'center';
      ctx.fillText('No diffuser: switch it on under Build ▸ Diffuser', X + (L.cols * cell) / 2, Y + (L.rows * cell) / 2);
      return;
    }
    const s = L.n > 256 ? 4 : 6, key = JSON.stringify([m, s]);
    if (ui.kernel?.key !== key) ui.kernel = { key, kernel: diffusionKernel(m, s) };
    const off = ui.offscreen || (ui.offscreen = document.createElement('canvas'));
    if (off.width !== L.cols * s || off.height !== L.rows * s) { off.width = L.cols * s; off.height = L.rows * s; }
    const octx = off.getContext('2d'), img = octx.createImageData(off.width, off.height);
    diffuse(ui.kernel.kernel, L.cols, L.rows, cells, rgb, img.data);
    octx.putImageData(img, 0, 0);
    ctx.imageSmoothingEnabled = !m.grid; ctx.imageSmoothingQuality = 'high';
    ctx.drawImage(off, X, Y, L.cols * cell, L.rows * cell);
    if (m.grid) {                               // where the walls touch the sheet
      ctx.strokeStyle = 'rgba(0,0,0,0.55)'; ctx.lineWidth = Math.max(1, m.grid_wall * mm);
      ctx.beginPath();
      for (let i = 0; i <= L.cols; i++) { ctx.moveTo(X + i * cell, Y); ctx.lineTo(X + i * cell, Y + L.rows * cell); }
      for (let j = 0; j <= L.rows; j++) { ctx.moveTo(X, Y + j * cell); ctx.lineTo(X + L.cols * cell, Y + j * cell); }
      ctx.stroke();
    }
    return;
  }
  // parts: the panel, the walls with their notches, LEDs (lit), capacitors and the joint posts of every module
  ctx.fillStyle = '#16181c'; ctx.fillRect(X, Y, L.cols * cell, L.rows * cell);
  const notches = wallNotches(m);
  if (m.grid) {
    ctx.fillStyle = '#5a5f66';
    for (let i = 0; i <= L.cols; i++) ctx.fillRect(X + i * cell - (m.grid_wall * mm) / 2, Y, m.grid_wall * mm, L.rows * cell);
    for (let j = 0; j <= L.rows; j++) ctx.fillRect(X, Y + j * cell - (m.grid_wall * mm) / 2, L.cols * cell, m.grid_wall * mm);
    ctx.fillStyle = '#e3a12f';                  // notches over the capacitors
    for (let r = 0; r < L.rows; r++) for (let c = 0; c < L.cols; c++) for (const n of notches) {
      const vertical = n.wall === 'left' || n.wall === 'right', at = n.wall === 'left' || n.wall === 'top' ? 0 : m.pitch;
      if (vertical) ctx.fillRect(X + (c * m.pitch + at) * mm - (m.grid_wall * mm) / 2, Y + (r * m.pitch + n.from) * mm, m.grid_wall * mm, (n.to - n.from) * mm);
      else ctx.fillRect(X + (c * m.pitch + n.from) * mm, Y + (r * m.pitch + at) * mm - (m.grid_wall * mm) / 2, (n.to - n.from) * mm, m.grid_wall * mm);
    }
  }
  cells.forEach(([c, r], i) => {
    const { led, cap } = cellParts(m, c, r);
    const lift = [rgb[3 * i], rgb[3 * i + 1], rgb[3 * i + 2]].map((v) => Math.round(40 + 215 * Math.pow(v / 255, 0.6)));
    ctx.fillStyle = `rgb(${lift})`; ctx.fillRect(X + led.x0 * mm, Y + led.y0 * mm, (led.x1 - led.x0) * mm, (led.y1 - led.y0) * mm);
    if (cap) {
      ctx.fillStyle = cap.side === 'front' ? '#b8946a' : 'rgba(184,148,106,0.35)';
      ctx.fillRect(X + cap.x0 * mm, Y + cap.y0 * mm, Math.max(1, (cap.x1 - cap.x0) * mm), Math.max(1, (cap.y1 - cap.y0) * mm));
    }
  });
  const bad = checkModule(m, w.cols, w.rows).some((c) => c.level === 'error' && c.text.includes('posts'));
  for (let py = 0; py < (w.panels_y || 1); py++) for (let px = 0; px < (w.panels_x || 1); px++) {
    const mx = X + px * w.cols * cell, my = Y + py * w.rows * cell;
    ctx.strokeStyle = '#8a9099'; ctx.lineWidth = 1.5; ctx.strokeRect(mx, my, w.cols * cell, w.rows * cell);     // module edge
    for (const j of jointPoints(m, w.cols, w.rows)) {
      const x = mx + j.x * mm, y = my + j.y * mm;
      ctx.fillStyle = bad ? '#e06c5f' : j.kind === 'screw' ? '#9aa3ad' : j.kind === 'magnet-N' ? '#c0392b' : j.kind === 'magnet-S' ? '#2e6fb5' : '#d0c8a0';
      ctx.beginPath(); ctx.arc(x, y, Math.max(2, (m.boss / 2) * mm), 0, 2 * Math.PI); ctx.fill();
      if (m.hole > 0 && j.kind !== 'tab' && j.kind !== 'slot') { ctx.fillStyle = '#0b0d10'; ctx.beginPath(); ctx.arc(x, y, Math.max(1, (m.hole / 2) * mm), 0, 2 * Math.PI); ctx.fill(); }
      if (j.kind === 'tab' || j.kind === 'slot') {
        const out = j.kind === 'tab' ? 1 : -1, d = (m.boss / 2) * mm;
        ctx.fillStyle = j.kind === 'tab' ? '#d0c8a0' : '#0b0d10';
        if (j.edge === 'right' || j.edge === 'left') ctx.fillRect(x + (out > 0 ? 0 : -0.01), y - d * 0.6, out * d, d * 1.2);
        else ctx.fillRect(x - d * 0.6, y, d * 1.2, out * d);
      }
    }
  }
  ctx.fillStyle = '#858d97'; ctx.font = '11px sans-serif'; ctx.textAlign = 'left';
  ctx.fillText(`pitch ${m.pitch} mm · ${m.led_package} LEDs · ${m.caps === 'none' ? 'no capacitors' : `${m.caps} capacitors (${m.cap_side === 'front' ? 'LED side' : 'back'})`}${m.grid ? ` · walls ${m.grid_wall} mm, notches orange` : ''}`, X, Y + L.rows * cell + 16);
}

function paint(colors) {
  const canvas = $('led-canvas'), box = canvas.parentElement;
  const dpr = window.devicePixelRatio || 1, w = box.clientWidth, h = box.clientHeight - 28;
  if (w <= 0 || h <= 0) return;
  if (canvas.width !== Math.round(w * dpr) || canvas.height !== Math.round(h * dpr)) {
    canvas.width = Math.round(w * dpr); canvas.height = Math.round(h * dpr);
    canvas.style.width = `${w}px`; canvas.style.height = `${h}px`;
  }
  const ctx = canvas.getContext('2d');
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.fillStyle = '#0b0d10'; ctx.fillRect(0, 0, w, h);
  const L = ui.layout, n = L.n, padX = L.wiring ? 84 : 16, padY = L.wiring ? 34 : 16;
  const xs = L.leds.map((l) => l.x), ys = L.leds.map((l) => l.y);
  const spanX = Math.max(...xs) - Math.min(...xs) || 1e-6, spanY = Math.max(...ys) - Math.min(...ys) || 1e-6;
  let gap = Infinity;                       // the LED size: most of the nearest distance between neighbours
  for (let i = 1; i < n; i++) gap = Math.min(gap, Math.hypot(L.leds[i].x - L.leds[i - 1].x, L.leds[i].y - L.leds[i - 1].y) || Infinity);
  if (L.kind === 'matrix') gap = Math.min(gap, 1 / Math.max(L.cols, L.rows));
  if (!Number.isFinite(gap)) gap = 0.2;
  // Pixels per layout unit: the LEDs' centres, their dots (0.38 of the gap) and the numbers under them must fit.
  const fit = (room, span, pad) => (room - 2 * pad - 14) / (span + 0.8 * gap);
  const k = Math.max(4, Math.min(fit(w, spanX, padX), fit(h, spanY, padY)));
  const ox = w / 2 - k * ((Math.max(...xs) + Math.min(...xs)) / 2), oy = h / 2 - k * ((Math.max(...ys) + Math.min(...ys)) / 2) - 5;
  const r = Math.max(2, Math.min(40, gap * k * 0.38));
  ui.view = { ox, oy, k };
  const mf = ui.look !== 'leds' && L.kind === 'matrix' ? mechFor(current()) : null;
  if (mf) { paintMech(ctx, L, colors, mf.mech, ox, oy, k); return; }
  if (L.panels && L.panels.length > 1) {    // the panels: an outline each, its number in the chain, the selected one marked
    for (const p of L.panels) {
      const xs2 = p.cells.map((_, j) => ox + L.leds[p.first + j].x * k), ys2 = p.cells.map((_, j) => oy + L.leds[p.first + j].y * k);
      const x0 = Math.min(...xs2) - r * 1.3, y0 = Math.min(...ys2) - r * 1.3, x1 = Math.max(...xs2) + r * 1.3, y1 = Math.max(...ys2) + r * 1.3;
      ctx.strokeStyle = p.tile === ui.panel ? '#e3a12f' : '#3a4048'; ctx.lineWidth = p.tile === ui.panel ? 2 : 1;
      ctx.strokeRect(x0, y0, x1 - x0, y1 - y0);
      p.box = [x0, y0, x1, y1];
    }
  }
  const seg = show().segments[ui.seg];
  if (L.wiring && n > 1) {                  // the data line through the chain, where it comes in and where it goes out
    const at = (i) => [ox + L.leds[i].x * k, oy + L.leds[i].y * k];
    ctx.strokeStyle = 'rgba(133,141,151,0.45)'; ctx.lineWidth = Math.max(1, r * 0.12);
    const jumps = new Set((L.panels || []).slice(1).map((p) => p.first));
    ctx.beginPath(); ctx.moveTo(...at(0)); for (let i = 1; i < n; i++) (jumps.has(i) ? ctx.moveTo : ctx.lineTo).call(ctx, ...at(i)); ctx.stroke();
    ctx.save(); ctx.setLineDash([5, 4]); ctx.strokeStyle = '#e3a12f'; ctx.lineWidth = 1.5;     // out of one panel, into the next
    for (const i of jumps) { ctx.beginPath(); ctx.moveTo(...at(i - 1)); ctx.lineTo(...at(i)); ctx.stroke(); }
    ctx.restore();
    const tag = (i, text, colour) => {
      const [x, y] = at(i), [cx, cy] = [ox + 0.5 * k, oy + 0.5 * k];
      const dx = Math.sign(x - cx) || -1, dy = Math.sign(y - cy) || -1, tx = x + dx * (r + 6), ty = y + dy * (r + 6);
      ctx.strokeStyle = colour; ctx.lineWidth = 2;
      ctx.beginPath(); ctx.moveTo(x + dx * r, y + dy * r); ctx.lineTo(tx, ty); ctx.stroke();
      ctx.fillStyle = colour; ctx.font = 'bold 11px sans-serif'; ctx.textAlign = dx > 0 ? 'left' : 'right'; ctx.textBaseline = dy > 0 ? 'top' : 'bottom';
      ctx.fillText(text, tx + dx * 2, ty + dy * 2); ctx.textBaseline = 'alphabetic';
    };
    tag(0, 'DATA IN', '#4caf6a'); tag(n - 1, 'DATA OUT', '#e3a12f');
  }
  ctx.globalCompositeOperation = 'lighter';
  for (let i = 0; i < (n <= 160 ? n : 0); i++) {        // the glow around each lit LED (left out on big matrices: too slow)
    const led = L.leds[i], x = ox + led.x * k, y = oy + led.y * k;
    const c = colors ? [colors[i * 3], colors[i * 3 + 1], colors[i * 3 + 2]] : [0, 0, 0];
    const lift = c.map((v) => Math.round(255 * Math.pow(v / 255, 0.6)));     // as the eye sees a lit LED
    const glow = ctx.createRadialGradient(x, y, 0, x, y, r * 2.6);
    glow.addColorStop(0, `rgba(${lift},0.55)`); glow.addColorStop(1, 'rgba(0,0,0,0)');
    ctx.fillStyle = glow; ctx.fillRect(x - r * 2.6, y - r * 2.6, r * 5.2, r * 5.2);
  }
  ctx.globalCompositeOperation = 'source-over';
  for (let i = 0; i < n; i++) {
    const led = L.leds[i], x = ox + led.x * k, y = oy + led.y * k;
    const c = colors ? [colors[i * 3], colors[i * 3 + 1], colors[i * 3 + 2]] : [0, 0, 0];
    const lift = c.map((v) => Math.round(40 + 215 * Math.pow(v / 255, 0.6)));
    ctx.fillStyle = `rgb(${lift})`;
    ctx.beginPath(); ctx.arc(x, y, r, 0, 2 * Math.PI); ctx.fill();
    if (ui.mode === 'effect' && seg && i >= seg.start && i < seg.stop && show().segments.length > 1) {
      ctx.strokeStyle = '#e3a12f'; ctx.lineWidth = 1.2; ctx.stroke();
    }
  }
  for (const p of L.panels?.length > 1 ? L.panels : []) {      // the panel's number in the chain (* its own wiring)
    const [x0, y0, x1, y1] = p.box, size = Math.max(12, Math.min(72, (y1 - y0) / 3));
    ctx.font = `bold ${size}px sans-serif`; ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
    ctx.fillStyle = p.tile === ui.panel ? 'rgba(227,161,47,0.75)' : 'rgba(213,217,222,0.4)';
    ctx.fillText(`${p.n + 1}${p.own ? '*' : ''}`, (x0 + x1) / 2, (y0 + y1) / 2); ctx.textBaseline = 'alphabetic';
  }
  if (n <= 64 && r >= 7) {
    ctx.fillStyle = '#858d97'; ctx.font = '10px sans-serif'; ctx.textAlign = 'center';
    for (let i = 0; i < n; i++) { const led = L.leds[i]; ctx.fillText(String(i), ox + led.x * k, oy + led.y * k + r + 11); }
  }
}

function pushTo3d(colors) {
  const cur = current();
  state.ledPreview ??= {};
  for (const id of Object.keys(state.ledPreview)) if (!cur.node || id !== cur.node.id || ui.mode !== 'effect') delete state.ledPreview[id];
  if (cur.node && ui.mode === 'effect' && colors) {
    state.ledPreview[cur.node.id] = Array.from({ length: cur.layout.n }, (_, i) => [colors[i * 3], colors[i * 3 + 1], colors[i * 3 + 2]]);
  }
  emit('leds', cur.node?.id || null);
}

// -- the run ------------------------------------------------------------------------------------------------------------
function runFrame() {
  const cur = current(), session = state.session;
  const signal = cur.node?.ports.find((p) => p.name === 'frame')?.signal;
  if (!cur.node) return note('Choose a chain of the schematic to see what the firmware sends it.');
  if (!signal) return note(`Wire the frame pin of ${cur.node.id} to the chain's frame signal of the board to see the firmware's colours.`);
  if (!session) return note('Run the project: the colours appear with the firmware\'s first frame.');
  let last = null;
  for (let i = data.events.length - 1; i >= 0; i--) if (data.events[i].topic === signal) { last = data.events[i]; break; }
  if (!last) return note(`No frame on ${signal} yet.`);
  const key = `${session.session}:${signal}:${last.payload?.frame}`;
  if (key === ui.run.key) return;
  ui.run.key = key;
  const image = new Image();
  image.onload = () => {
    if (ui.run.key !== key) return;
    const frame = decodeFrame(image), n = cur.layout.n, rgb = new Float32Array(n * 3);
    for (let i = 0; i < n && i * 4 + 2 < frame.data.length; i++) for (let c = 0; c < 3; c++) rgb[i * 3 + c] = frame.data[i * 4 + c];
    ui.run.colors = finishFrame({ on: true, brightness: 255, limit_mA: 0, mA_per_channel: show().mA_per_channel, idle_mA: show().idle_mA }, rgb);
    ui.run.note = `Frame ${last.payload?.frame ?? ''} of ${signal} at ${Number(last.time_seconds || 0).toFixed(3)} s`;
  };
  image.src = `/api/display?session=${encodeURIComponent(session.session)}&signal=${encodeURIComponent(signal)}&f=${last.payload?.frame}`;
  function note(text) { ui.run.note = text; ui.run.colors = null; ui.run.key = ''; }
}

// -- the loop ---------------------------------------------------------------------------------------------------------------
let raf = 0, lastPush = 0, frames = 0, fpsAt = 0;
function tick(now) {
  raf = 0;
  if (!$('ws-leds').classList.contains('active')) return;
  raf = requestAnimationFrame(tick);
  const t = now - ui.t0;
  let out;
  if (ui.mode === 'run') { runFrame(); out = ui.run.colors; }
  else {
    if (ui.playing) advancePlaylist(t);
    out = ui.player.frame(show(), ui.layout, t);
  }
  ui.frame = out;
  paint(out?.rgb);
  frames++;
  if (now - fpsAt > 1000) { ui.fps = Math.round((frames * 1000) / (now - fpsAt)); frames = 0; fpsAt = now; }
  if (now - lastPush > 66) { lastPush = now; pushTo3d(out?.rgb); info(); }
}
function start() { if (!raf) raf = requestAnimationFrame(tick); }

function info() {
  const s = show(), f = ui.frame, cur = current();
  const w = ui.layout.wiring;
  const parts = [`${ui.layout.n} LEDs (${ui.layout.kind}${ui.layout.cols ? ` ${ui.layout.cols} × ${ui.layout.rows}` : ''}), ${cur.chip}`];
  if (w && (ui.layout.panels || []).length > 1) {
    const last = ui.layout.panels[ui.layout.panels.length - 1];
    parts.push(`${ui.layout.panels.length} panels of ${w.cols} × ${w.rows}, from the ${w.panel_in.replace('-', ' ')} panel ${w.panel_runs === 'rows' ? 'along the rows' : 'down the columns'}${w.panel_zigzag ? ', zigzag' : ''}; out of panel ${last.n + 1} at its ${last.out.replace('-', ' ')}`);
  } else if (w) parts.push(`in ${w.data_in.replace('-', ' ')}, ${w.runs === 'rows' ? 'along the rows' : 'down the columns'}, ${w.zigzag ? 'zigzag' : 'progressive'}, out ${ui.layout.out.replace('-', ' ')}`);
  if (ui.mode === 'run') parts.push(ui.run.note);
  else parts.push(`${s.on ? 'on' : 'off'}, ${ui.fps} fps`);
  if (f) parts.push(`about ${f.mA >= 1000 ? `${(f.mA / 1000).toFixed(2)} A` : `${f.mA} mA`} at 5 V${f.limited ? ` — limited to ${s.limit_mA} mA` : ''}`);
  if (ui.playing) parts.push(`playlist ${ui.playing.list.name}: ${ui.playing.list.items[ui.playing.index]?.preset}`);
  const mf = mechFor(cur);
  if (mf?.mech.diffuser) parts.push(`diffuser ${mf.mech.diffuser_gap} mm, ${MATERIALS[mf.mech.diffuser_material].label}${mf.mech.grid ? ', grid' : ''}`);
  if (cur.node && ui.mode === 'effect') parts.push(`lights ${cur.node.id} in the 3-D view`);
  $('led-info').textContent = parts.filter(Boolean).join(' · ');
  $('led-info').classList.toggle('warn', Boolean(f?.limited));
}

// -- the panel --------------------------------------------------------------------------------------------------------------
function chainSelect() {
  const sel = $('led-chain'), groups = new Map();
  sel.replaceChildren();
  for (const c of chainChoices()) {
    if (!groups.has(c.group)) { groups.set(c.group, el('optgroup', { label: c.group })); sel.append(groups.get(c.group)); }
    groups.get(c.group).append(el('option', { value: c.key, textContent: c.text }));
  }
  if (![...sel.options].some((o) => o.value === ui.chain)) ui.chain = sel.options[0]?.value || 'custom';
  sel.value = ui.chain;
  const custom = ui.chain === 'custom', c = ui.custom;
  $('led-custom').classList.toggle('hidden', !custom);
  $('led-kind').value = c.kind; $('led-count').value = c.count;
  $('led-count').classList.toggle('hidden', c.kind === 'matrix');
  matrixPanel();
}

function mechPanel() {
  const cur = current(), mf = mechFor(cur);
  $('led-mech').classList.toggle('hidden', !mf);
  if (!mf) return;
  const m = mf.mech, w = cur.layout.wiring || normWiring({ cols: cur.layout.cols, rows: cur.layout.rows });
  const put = (id, v) => { const e = $(id); if (e.type === 'checkbox') e.checked = v; else if (document.activeElement !== e) e.value = v; };
  put('led-look', ui.look); put('led-mc-pitch', m.pitch); put('led-mc-led', m.led_package); put('led-mc-caps', m.caps); put('led-mc-side', m.cap_side);
  put('led-mc-cx', m.cap_x); put('led-mc-cy', m.cap_y); put('led-mc-turn', m.cap_turn); put('led-mc-diff', m.diffuser);
  put('led-mc-gap', m.diffuser_gap); put('led-mc-sheet', m.diffuser_sheet); put('led-mc-mat', m.diffuser_material);
  put('led-mc-grid', m.grid); put('led-mc-wall', m.grid_wall); put('led-mc-clear', m.clearance);
  put('led-mc-joints', m.joints); put('led-mc-every', m.joint_every); put('led-mc-boss', m.boss); put('led-mc-hole', m.hole);
  for (const id of ['led-mc-side', 'led-mc-cx', 'led-mc-cy', 'led-mc-turn']) $(id).disabled = m.caps === 'none';
  for (const id of ['led-mc-gap', 'led-mc-sheet', 'led-mc-mat']) $(id).disabled = !m.diffuser;
  $('led-mc-wall').disabled = !m.grid;
  for (const id of ['led-mc-every', 'led-mc-boss', 'led-mc-hole']) $(id).disabled = m.joints === 'none';
  const o = optics(m);
  $('led-mc-optics').textContent = m.diffuser
    ? `${Math.round(o.through * 100)} % of the light comes through; evenness over a cell ${o.uniformity} (1: even)${m.grid ? '' : `; ${Math.round(o.crosstalk * 100)} % of an LED's light falls on its neighbours`}`
    : 'No diffuser: the LEDs are seen bare.';
  $('led-mc-checks').replaceChildren(...checkModule(m, w.cols, w.rows).map((c) => el('li', { className: c.level, textContent: c.text })));
  $('led-mc-where').textContent = mf.where;
}

function matrixPanel() {
  const m = matrixOf(current());
  $('led-matrix').classList.toggle('hidden', !m);
  mechPanel();
  if (!m) return;
  const w = m.wiring, panels = current().layout.panels || [], many = panels.length > 1;
  if (!panels.some((p) => p.tile === ui.panel)) ui.panel = '';
  const one = ui.panel ? tileWiring(w, ui.panel) : w;            // the wiring being edited: all panels or one
  $('led-mx-cols').value = w.cols; $('led-mx-rows').value = w.rows; $('led-mx-px').value = w.panels_x; $('led-mx-py').value = w.panels_y;
  const total = w.cols * w.rows * panels.length;
  $('led-mx-count').textContent = many ? `${total} (${panels.length} panels of ${w.cols} × ${w.rows})` : String(total);
  $('led-mx-order').classList.toggle('hidden', !many);
  $('led-mx-pin').value = w.panel_in; $('led-mx-pruns').value = w.panel_runs; $('led-mx-pzig').checked = w.panel_zigzag;
  $('led-mx-panel').replaceChildren(el('option', { value: '', textContent: 'all panels' }),
    ...panels.map((p) => el('option', { value: p.tile, textContent: `panel ${p.n + 1}${p.own ? '*' : ''} · col ${p.x + 1}, row ${p.y + 1}` })));
  $('led-mx-panel').value = ui.panel;
  $('led-mx-same').disabled = !ui.panel || !w.panel_wiring[ui.panel];
  $('led-mx-in').value = one.data_in; $('led-mx-runs').value = one.runs; $('led-mx-zig').checked = one.zigzag;
  $('led-mx-where').textContent = m.where;
  // Data out of the wiring being edited: of that panel, or of one panel wired like all the others.
  const out = ui.panel ? panels.find((p) => p.tile === ui.panel).out : wiringOut({ ...w, panels_x: 1, panels_y: 1, panel_wiring: {} });
  $('led-mx-out').replaceChildren(...CORNERS.map((c) => {
    const ways = wiringsTo(w, c, ui.panel || null);
    return el('option', { value: c, textContent: c.replace('-', ' ') + (ways.length ? '' : ' (not reachable)'), disabled: !ways.length });
  }));
  $('led-mx-out').value = out;
}

function chainChanged() {
  if (ui.chain === 'custom' && !ui.picked) {              // until one is picked: the first chain of the schematic
    const first = schematicChains()[0];
    if (first) ui.chain = `node:${first.node.id}`;
  }
  const cur = current();
  ui.layout = cur.layout;
  const before = ui.sizes.get(cur.key), now = cur.layout.n;
  if (before && before !== now && ui.shows.has(cur.key)) {     // a segment that reached the last LED still does
    for (const seg of ui.shows.get(cur.key).segments) if (seg.stop === before) seg.stop = now;
  }
  ui.sizes.set(cur.key, now);
  ui.shows.set(cur.key, fitShow(show(), now));
  ui.player.reset();
  ui.run.key = '';
  chainSelect();
  panel();
}

function slider(label, value, min, max, onInput, title = '') {
  const input = el('input', { type: 'range', min, max, value, title });
  const out = el('span', { className: 'led-val', textContent: String(value) });
  input.oninput = () => { out.textContent = input.value; onInput(Number(input.value)); };
  return el('label', { className: 'led-row', title }, el('span', { textContent: label }), input, out);
}

function panel() {
  const s = show(), seg = segment(), n = ui.layout.n;
  $('led-power').classList.toggle('active', s.on);
  $('led-bri').value = s.brightness;
  // Segments
  const segs = $('led-segs');
  segs.replaceChildren(...s.segments.map((g, i) => {
    const row = el('div', { className: `led-seg${i === ui.seg ? ' sel' : ''}`, title: 'Edit this segment' },
      el('input', { type: 'checkbox', checked: g.on, title: 'Segment on', onchange: (e) => { g.on = e.target.checked; } }),
      el('span', { className: 'led-seg-name', textContent: `${i + 1}: ${EFFECT_BY_ID[g.effect]?.name || g.effect}` }),
      numberBox(g.start, 0, n - 1, (v) => { g.start = Math.min(v, g.stop - 1); ui.player.reset(); }, 'First LED'),
      el('span', { textContent: '–' }),
      numberBox(g.stop - 1, 0, n - 1, (v) => { g.stop = Math.max(v + 1, g.start + 1); ui.player.reset(); }, 'Last LED'));
    row.onclick = (e) => { if (e.target.tagName === 'INPUT') return; ui.seg = i; panel(); };
    return row;
  }));
  // Effect list
  const query = $('led-find').value.trim().toLowerCase();
  $('led-effects').replaceChildren(...EFFECTS.filter((e) => !query || e.name.toLowerCase().includes(query)).map((e) =>
    el('button', { className: `led-fx${e.id === seg.effect ? ' sel' : ''}`, textContent: e.name + (e.two ? ' ◫' : ''),
      title: e.two ? 'Made for rings and matrices (uses where the LEDs are); runs along a strip too' : '',
      onclick: () => { seg.effect = e.id; ui.player.reset(); panel(); } })));
  // Palette
  const pal = $('led-pal');
  if (!pal.options.length) for (const p of PALETTES) pal.append(el('option', { value: p.id, textContent: p.name }));
  pal.value = seg.palette;
  swatch();
  // Sliders and colours
  $('led-params').replaceChildren(
    slider('Speed', seg.speed, 0, 255, (v) => { seg.speed = v; }, 'How fast the effect moves (128: its natural pace)'),
    slider('Intensity', seg.intensity, 0, 255, (v) => { seg.intensity = v; }, 'What intensity means depends on the effect: size, density, length of the trail…'),
    slider('Opacity', seg.opacity ?? 255, 0, 255, (v) => { seg.opacity = v; }, 'How much this segment covers the ones before it'));
  ['led-c1', 'led-c2', 'led-c3'].forEach((id, i) => { $(id).value = seg.colors[i]; });
  $('led-rev').checked = seg.reverse; $('led-mir').checked = seg.mirror;
  $('led-limit').value = s.limit_mA || 0; $('led-ch-ma').value = s.mA_per_channel;
  presetsPanel();
}
function numberBox(value, min, max, onChange, title) {
  const input = el('input', { type: 'number', value, min, max, className: 'led-num', title });
  input.onchange = () => { onChange(Math.max(min, Math.min(max, Math.round(Number(input.value) || 0)))); panel(); };
  return input;
}
function swatch() {
  const seg = segment(), fx = EFFECT_BY_ID[seg.effect], table = paletteTable(seg.palette === 'auto' ? fx.pal : seg.palette, seg.colors);
  const stops = [];
  for (let i = 0; i < 256; i += 16) stops.push(`${rgbHex(table[i])} ${(i / 255) * 100}%`);
  $('led-swatch').style.background = `linear-gradient(90deg, ${stops.join(', ')})`;
}

// -- presets and playlists ------------------------------------------------------------------------------------------------
const copy = (o) => JSON.parse(JSON.stringify(o));
async function persist() {
  try { ui.saved = await api('leds/save', { presets: ui.saved.presets, playlists: ui.saved.playlists }); }
  catch (error) { toast(error.message, true); }
  presetsPanel();
}
function applyPreset(name, keepPlaying = false) {
  const p = ui.saved.presets.find((x) => x.name === name);
  if (!p) return;
  if (!keepPlaying) ui.playing = null;
  ui.shows.set(current().key, fitShow(copy(p.show), ui.layout.n));
  ui.seg = 0; ui.player.reset();
  if (!ui.playing) ui.t0 = performance.now();
  panel();
}
function advancePlaylist(t) {
  const p = ui.playing, at = playlistAt(p.list, t - p.start);
  if (!at) { ui.playing = null; return; }
  if (at.index !== p.index || !p.applied) { p.index = at.index; p.applied = true; applyPreset(at.item.preset, true); }
  if (at.done) { ui.playing = null; presetsPanel(); }
}
function presetsPanel() {
  const box = $('led-presets');
  box.replaceChildren(...ui.saved.presets.map((p) => el('div', { className: 'led-item' },
    el('button', { textContent: p.name, title: 'Show this preset on the chain', onclick: () => applyPreset(p.name) }),
    el('button', { textContent: '+▶', title: 'Add to the playlist being edited', onclick: () => {
      const list = editedList();
      if (!list) return toast('Make a playlist first', true);
      list.items.push({ preset: p.name, seconds: 10 }); persist();
    } }),
    el('button', { textContent: '✕', title: 'Delete the preset (and its places in playlists)', onclick: () => {
      ui.saved.presets = ui.saved.presets.filter((x) => x !== p);
      for (const l of ui.saved.playlists) l.items = l.items.filter((it) => it.preset !== p.name);
      persist();
    } }))));
  if (!ui.saved.presets.length) box.append(el('div', { className: 'small muted', textContent: 'No presets yet: name the show above and save it.' }));
  const lists = $('led-lists');
  lists.replaceChildren(...ui.saved.playlists.map((l) => {
    const playing = ui.playing?.list.name === l.name;
    return el('div', { className: `led-list${ui.list === l.name ? ' sel' : ''}` },
      el('div', { className: 'led-item' },
        el('button', { textContent: playing ? '■' : '▶', title: playing ? 'Stop the playlist' : 'Play the playlist', onclick: () => {
          ui.playing = playing ? null : { list: l, start: performance.now() - ui.t0, index: -1 };
          presetsPanel();
        } }),
        el('button', { textContent: l.name, title: 'Edit this playlist', onclick: () => { ui.list = l.name; presetsPanel(); } }),
        el('label', { className: 'small', title: 'Start again after the last preset' },
          el('input', { type: 'checkbox', checked: l.repeat, onchange: (e) => { l.repeat = e.target.checked; persist(); } }), 'repeat'),
        el('button', { textContent: '✕', title: 'Delete the playlist', onclick: () => { ui.saved.playlists = ui.saved.playlists.filter((x) => x !== l); persist(); } })),
      ui.list === l.name ? el('div', { className: 'led-steps' }, ...l.items.map((it, i) => el('div', { className: 'led-item' },
        el('span', { className: 'small', textContent: `${i + 1}. ${it.preset}` }),
        el('input', { type: 'number', min: 1, max: 3600, value: it.seconds, className: 'led-num', title: 'Seconds',
          onchange: (e) => { it.seconds = Math.max(1, Number(e.target.value) || 10); persist(); } }),
        el('span', { className: 'small', textContent: 's' }),
        el('button', { textContent: '✕', onclick: () => { l.items.splice(i, 1); persist(); } }))),
      l.items.length ? null : el('div', { className: 'small muted', textContent: 'Add presets with +▶.' })) : null);
  }));
}
const editedList = () => ui.saved.playlists.find((l) => l.name === ui.list);

// -- export -----------------------------------------------------------------------------------------------------------------
function exportDialog() {
  const cur = current(), clocked = ['APA102', 'SK9822'].includes(cur.chip);
  const form = el('form', { className: 'led-export' });
  const field = (label, input) => el('label', { className: 'led-row' }, el('span', { textContent: label }), input);
  const lib = el('select', {}, el('option', { value: 'neopixel', textContent: clocked ? 'Arduino sketch, Adafruit DotStar' : 'Arduino sketch, Adafruit NeoPixel' }),
    el('option', { value: 'fastled', textContent: 'Arduino sketch, FastLED' }), el('option', { value: 'header', textContent: 'C header (frame table only)' }));
  const what = el('select', {}, el('option', { value: '', textContent: 'The show as it is now' }),
    ...ui.saved.playlists.map((l) => el('option', { value: l.name, textContent: `Playlist ${l.name}` })));
  const seconds = el('input', { type: 'number', value: 4, min: 0.1, step: 0.1, max: 60 });
  const fps = el('input', { type: 'number', value: 25, min: 1, max: 60 });
  const pin = el('input', { type: 'number', value: 6, min: 0, max: 255 });
  const clock = el('input', { type: 'number', value: 7, min: 0, max: 255 });
  const size = el('div', { className: 'small muted' });
  const estimate = () => { const b = Math.round(Number(seconds.value) * Number(fps.value)) * cur.layout.n * 3; size.textContent = `${Math.round(Number(seconds.value) * Number(fps.value))} frames, ${(b / 1024).toFixed(1)} KiB of flash for the table (up to 256 KiB).`; };
  for (const i of [seconds, fps]) i.oninput = estimate;
  what.onchange = () => { const l = ui.saved.playlists.find((x) => x.name === what.value); if (l) seconds.value = l.items.reduce((a, it) => a + it.seconds, 0); estimate(); };
  estimate();
  form.append(...[field('Write', lib), field('Play', what), field('Seconds', seconds), field('Frames per second', fps),
    field(clocked ? 'Data pin' : 'Data pin (DIN)', pin), clocked ? field('Clock pin', clock) : null, size,
    el('div', { className: 'small muted', textContent: `${cur.layout.n} LEDs of ${cur.chip}; brightness and the current limit are applied to the colours, so the sketch shows what the preview shows.` }),
    el('button', { type: 'submit', className: 'primary', textContent: 'Download' })].filter(Boolean));
  form.onsubmit = async (e) => {
    e.preventDefault();
    const count = Math.max(1, Math.round(Number(seconds.value) * Number(fps.value)));
    const list = ui.saved.playlists.find((x) => x.name === what.value);
    const frames = list ? playlistFrames(list, Number(fps.value), count) : renderFrames(fitShow(show(), cur.layout.n), cur.layout, Number(fps.value), count);
    try {
      const out = await api('leds/export', { frames: frames.map(hex), leds: cur.layout.n, fps: Number(fps.value), library: lib.value, chip: cur.chip,
        pin: Number(pin.value), clock_pin: Number(clock.value), name: list ? list.name : (cur.node?.id || cur.part ? `${cur.node?.id || cur.key.slice(5)}_show` : 'led_show'),
        note: list ? `Playlist ${list.name}` : `${EFFECT_BY_ID[show().segments[0].effect]?.name} and ${show().segments.length - 1} more segment(s)` });
      const a = el('a', { href: URL.createObjectURL(new Blob([out.text], { type: 'text/plain' })), download: out.file });
      document.body.append(a); a.click(); a.remove();
      document.getElementById('modal').classList.add('hidden');
      toast(`${out.file} written`);
    } catch (error) { toast(error.message, true); }
  };
  showModal('Export the show as firmware', form);
}
const hex = (bytes) => Array.from(bytes, (b) => b.toString(16).padStart(2, '0')).join('');
function playlistFrames(list, fps, count) {
  const out = [], p = player(1);
  let index = -1, base = 0;
  for (let f = 0; f < count; f++) {
    const t = (f * 1000) / fps, at = playlistAt(list, t);
    const preset = ui.saved.presets.find((x) => x.name === at?.item.preset);
    if (at && at.index !== index) { index = at.index; base = t; p.reset(); }
    out.push(preset ? p.frame(fitShow(preset.show, ui.layout.n), ui.layout, t - base).rgb : new Uint8Array(ui.layout.n * 3));
  }
  return out;
}

// -- wiring -------------------------------------------------------------------------------------------------------------------
async function open() {
  try { await loadShapes(); } catch (error) { toast(`Catalog parts: ${error.message}`, true); }
  try { ui.saved = await api('leds'); } catch (error) { toast(error.message, true); }
  chainChanged();
  start();
}

function init() {
  $('led-chain').onchange = (e) => { ui.chain = e.target.value; ui.picked = true; chainChanged(); };
  const customInput = () => {
    Object.assign(ui.custom, { kind: $('led-kind').value, count: Number($('led-count').value) || 1 });
    chainChanged();
  };
  for (const id of ['led-kind', 'led-count']) $(id).onchange = customInput;
  $('led-mx-in').replaceChildren(...CORNERS.map((c) => el('option', { value: c, textContent: c.replace('-', ' ') })));
  const rewire = (patch) => { const m = matrixOf(current()); if (m) m.save(normWiring({ ...m.wiring, ...patch })); };
  // Data in, runs, zigzag and data out: of all panels, or of the panel picked in "Of" (kept in panel_wiring).
  const rewireInside = (patch) => {
    const m = matrixOf(current());
    if (!m) return;
    if (!ui.panel) return m.save(normWiring({ ...m.wiring, ...patch }));
    const own = { ...(m.wiring.panel_wiring[ui.panel] || {}) }, base = m.wiring;
    for (const [key, value] of Object.entries(patch)) own[key] = value;
    for (const key of Object.keys(own)) if (own[key] === base[key]) delete own[key];      // what equals the others is not kept
    const panel_wiring = { ...base.panel_wiring };
    if (Object.keys(own).length) panel_wiring[ui.panel] = own; else delete panel_wiring[ui.panel];
    m.save(normWiring({ ...base, panel_wiring }));
  };
  $('led-mx-cols').onchange = (e) => rewire({ cols: e.target.value });
  $('led-mx-rows').onchange = (e) => rewire({ rows: e.target.value });
  $('led-mx-px').onchange = (e) => rewire({ panels_x: e.target.value });
  $('led-mx-py').onchange = (e) => rewire({ panels_y: e.target.value });
  $('led-mx-pin').replaceChildren(...CORNERS.map((c) => el('option', { value: c, textContent: c.replace('-', ' ') })));
  $('led-mx-pin').onchange = (e) => rewire({ panel_in: e.target.value });
  $('led-mx-pruns').onchange = (e) => rewire({ panel_runs: e.target.value });
  $('led-mx-pzig').onchange = (e) => rewire({ panel_zigzag: e.target.checked });
  $('led-mx-panel').onchange = (e) => { ui.panel = e.target.value; matrixPanel(); };
  $('led-mx-same').onclick = () => {
    const m = matrixOf(current());
    if (!m || !ui.panel) return;
    const panel_wiring = { ...m.wiring.panel_wiring };
    delete panel_wiring[ui.panel];
    m.save(normWiring({ ...m.wiring, panel_wiring }));
  };
  $('led-mx-in').onchange = (e) => rewireInside({ data_in: e.target.value });
  $('led-mx-runs').onchange = (e) => rewireInside({ runs: e.target.value });
  $('led-mx-zig').onchange = (e) => rewireInside({ zigzag: e.target.checked });
  $('led-mx-out').onchange = (e) => {
    const m = matrixOf(current()), way = m && wiringsTo(m.wiring, e.target.value, ui.panel || null)[0];
    if (way) rewireInside(way); else matrixPanel();
  };
  // Build: the mechanics of the matrix (each field one setting; the whole set is saved at the first change).
  const remech = (patch) => { const mf = mechFor(current()); if (mf) mf.save(normMech({ ...mf.mech, ...patch }, mf.mech.pitch)); };
  const fields = { 'led-mc-pitch': 'pitch', 'led-mc-led': 'led_package', 'led-mc-caps': 'caps', 'led-mc-side': 'cap_side', 'led-mc-cx': 'cap_x',
    'led-mc-cy': 'cap_y', 'led-mc-turn': 'cap_turn', 'led-mc-diff': 'diffuser', 'led-mc-gap': 'diffuser_gap', 'led-mc-sheet': 'diffuser_sheet',
    'led-mc-mat': 'diffuser_material', 'led-mc-grid': 'grid', 'led-mc-wall': 'grid_wall', 'led-mc-clear': 'clearance', 'led-mc-joints': 'joints',
    'led-mc-every': 'joint_every', 'led-mc-boss': 'boss', 'led-mc-hole': 'hole' };
  for (const [id, key] of Object.entries(fields)) {
    $(id).onchange = (e) => {
      const v = e.target.type === 'checkbox' ? e.target.checked : e.target.type === 'number' ? Number(e.target.value) : e.target.value;
      const patch = { [key]: v };
      if (key === 'caps' && v !== 'none') patch.cap_y = undefined;                 // a new size: just below the LED again
      if (key === 'joints') patch.hole = undefined;                                 // screw hole or magnet: its own default
      if (key === 'diffuser' && v && ui.look === 'leds') { ui.look = 'diffused'; $('led-look').value = 'diffused'; }
      remech(patch);
    };
  }
  $('led-look').onchange = (e) => { ui.look = e.target.value; if (ui.frame) paint(ui.frame.rgb); };
  $('led-mech-scad').onclick = () => {
    const cur = current(), mf = mechFor(cur);
    if (!mf) return;
    const w = cur.layout.wiring || normWiring({ cols: cur.layout.cols, rows: cur.layout.rows }), name = cur.node?.id || cur.part?.chain && cur.key.slice(5) || 'matrix';
    const text = moduleScad(mf.mech, w.cols, w.rows, `${name}: module of ${w.cols} x ${w.rows}${(w.panels_x || 1) * (w.panels_y || 1) > 1 ? `, ${w.panels_x} x ${w.panels_y} of them in the set` : ''}`);
    const a = el('a', { href: URL.createObjectURL(new Blob([text], { type: 'text/plain' })), download: `${name}-module.scad` });
    document.body.append(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(a.href), 5000);
    toast(`${name}-module.scad: open it in OpenSCAD to print the grid`);
  };
  $('led-canvas').onclick = (e) => {                 // a click on a panel picks it for "Wiring inside"
    const L = ui.layout, view = ui.view;
    if (!L.panels || L.panels.length < 2 || !view) return;
    const box = e.target.getBoundingClientRect(), x = e.clientX - box.left, y = e.clientY - box.top;
    let best = -1, dist = Infinity;
    L.leds.forEach((led, i) => { const d = Math.hypot(view.ox + led.x * view.k - x, view.oy + led.y * view.k - y); if (d < dist) { dist = d; best = i; } });
    const panel = L.panels.find((p) => best >= p.first && best < p.first + p.count);
    if (panel) { ui.panel = ui.panel === panel.tile ? '' : panel.tile; matrixPanel(); }
  };
  $('led-mode').onchange = (e) => { ui.mode = e.target.value; ui.run.key = ''; $('ws-leds').classList.toggle('led-run', ui.mode === 'run'); };
  $('led-power').onclick = () => { show().on = !show().on; panel(); };
  $('led-bri').oninput = (e) => { show().brightness = Number(e.target.value); };
  $('led-find').oninput = panel;
  $('led-pal').onchange = (e) => { segment().palette = e.target.value; swatch(); };
  ['led-c1', 'led-c2', 'led-c3'].forEach((id, i) => { $(id).oninput = (e) => { segment().colors[i] = e.target.value; swatch(); }; });
  $('led-quick').replaceChildren(...['#ff0000', '#ff8000', '#ffd000', '#00ff40', '#00c0ff', '#0030ff', '#8000ff', '#ff00a0', '#ffffff', '#ffb070', '#000000'].map((c) =>
    el('button', { className: 'led-dot', style: `background:${c}`, title: `${c} as colour 1 (shift: colour 2)`, onclick: (e) => {
      segment().colors[e.shiftKey ? 1 : 0] = c; panel();
    } })));
  $('led-rev').onchange = (e) => { segment().reverse = e.target.checked; ui.player.reset(); };
  $('led-mir').onchange = (e) => { segment().mirror = e.target.checked; ui.player.reset(); };
  $('led-limit').onchange = (e) => { show().limit_mA = Math.max(0, Number(e.target.value) || 0); };
  $('led-ch-ma').onchange = (e) => { show().mA_per_channel = Math.max(1, Number(e.target.value) || 20); };
  $('led-seg-add').onclick = () => {
    const s = show(), g = segment();
    if (g.stop - g.start < 2) return toast('This segment has one LED: it cannot be split', true);
    const mid = Math.floor((g.start + g.stop) / 2);
    s.segments.splice(ui.seg + 1, 0, newSegment(mid, g.stop, { effect: g.effect === 'flow' ? 'twinkle' : 'flow' }));
    g.stop = mid; ui.seg += 1; ui.player.reset(); panel();
  };
  $('led-seg-del').onclick = () => {
    const s = show();
    if (s.segments.length < 2) return toast('A show keeps at least one segment', true);
    const [gone] = s.segments.splice(ui.seg, 1), before = s.segments[ui.seg - 1], after = s.segments[ui.seg];
    if (before) before.stop = Math.max(before.stop, gone.stop); else if (after) after.start = Math.min(after.start, gone.start);
    ui.seg = Math.max(0, ui.seg - 1); ui.player.reset(); panel();
  };
  $('led-preset-save').onclick = () => {
    const name = $('led-preset-name').value.trim();
    if (!name) return toast('Name the preset first', true);
    const at = ui.saved.presets.findIndex((p) => p.name === name), entry = { name, show: copy(show()) };
    if (at >= 0) ui.saved.presets[at] = entry; else ui.saved.presets.push(entry);
    persist();
  };
  $('led-list-new').onclick = () => {
    const name = $('led-list-name').value.trim();
    if (!name) return toast('Name the playlist first', true);
    if (!ui.saved.playlists.some((l) => l.name === name)) ui.saved.playlists.push({ name, items: [], repeat: true });
    ui.list = name; persist();
  };
  $('led-export').onclick = exportDialog;
  document.addEventListener('workspace', (e) => { if (e.detail === 'leds') open(); });
  for (const name of ['graph-loaded', 'graph-changed']) on(name, () => { if ($('ws-leds').classList.contains('active')) chainChanged(); });
  window.addEventListener('resize', () => { if (ui.frame) paint(ui.frame.rgb); });
  if ($('ws-leds').classList.contains('active')) open();
}

init();
