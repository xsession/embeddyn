// The scan viewer: a CT with a PET and a SPECT over it, in three cuts through one place. The numbers come from the DICOM files of the study
// (imaging/study.py, /api/solid), all in one frame: x to the head, y to the right hand, z up; mm.
import { emit, state } from './store.js';
import { choose, element, newest, sheet, words } from './senses.js';

const WINDOWS = { soft: [40, 400], lung: [-500, 1500], bone: [500, 2000] };                          // HU: middle, width
const ramp = (stops) => { const out = new Uint8Array(768); for (let i = 0; i < 256; i++) { const at = (i / 255) * (stops.length - 1), k = Math.min(Math.floor(at), stops.length - 2); for (let c = 0; c < 3; c++) out[3 * i + c] = stops[k][c] + (at - k) * (stops[k + 1][c] - stops[k][c]); } return out; };
const LOOK = { PT: ramp([[0, 0, 0], [90, 8, 40], [200, 40, 10], [250, 150, 10], [255, 235, 110], [255, 255, 255]]), NM: ramp([[0, 0, 0], [10, 30, 110], [10, 110, 190], [40, 200, 200], [170, 250, 220], [255, 255, 255]]) };
const NAME = { CT: 'CT', PT: 'PET', NM: 'SPECT' };
// across, down: the axis and its direction on the screen; through: the axis that the wheel moves. The patient's right hand is at the left.
const CUTS = [{ title: 'across, from the feet', across: [1, -1], down: [2, -1], through: 0, ends: ['R', 'L'] }, { title: 'front', across: [1, -1], down: [0, -1], through: 2, ends: ['R', 'L'] },
  { title: 'side', across: [2, -1], down: [0, -1], through: 1, ends: ['front', 'back'] }];

/** {series: {CT, PT, NM}, at, points, note} from the bytes of study.volumes(). */
export function opened(buffer) {
  const size = new DataView(buffer).getUint32(0, true), head = JSON.parse(new TextDecoder().decode(new Uint8Array(buffer, 4, size))), series = {};
  let at = 4 + size;
  for (const s of head.series) { const count = s.shape[0] * s.shape[1] * s.shape[2]; series[s.kind] = { ...s, numbers: new Int16Array(buffer, at, count) }; at += 2 * count; }
  return { ...head, series };
}

/** The value of a series at a place, between its eight neighbours; null outside. */
export function valueAt(s, x, y, z) {
  const [nx, ny, nz] = s.shape, a = (x - s.first[0]) / s.step[0], b = (y - s.first[1]) / s.step[1], c = (z - s.first[2]) / s.step[2];
  if (!(a > -0.5 && b > -0.5 && c > -0.5 && a < nx - 0.5 && b < ny - 0.5 && c < nz - 0.5)) return null;
  const clip = (v, n) => Math.max(0, Math.min(v, n - 1.000001)), u = clip(a, nx), v = clip(b, ny), w = clip(c, nz), i = Math.floor(u), j = Math.floor(v), k = Math.floor(w), p = u - i, q = v - j, r = w - k, d = s.numbers;
  const line = (o) => d[o] * (1 - r) + d[o + 1] * r, row = (o) => line(o) * (1 - q) + line(o + nz) * q, first = (i * ny + j) * nz + k;
  return (row(first) * (1 - p) + row(first + ny * nz) * p) * s.slope + s.intercept;
}

export function scanCard(node, header) {
  const s = node.settings, range = element('input', { type: 'range', min: 0, max: 100, step: 5, value: s.strength ?? 70, title: 'How strong the colours are over the CT', oninput: () => { s.strength = Number(range.value); state.dirty = true; } });
  range.setAttribute('aria-label', range.title); range.style.width = '70px';
  const over = choose(node, 'over', [['PT', 'PET'], ['NM', 'SPECT'], ['both', 'PET + SPECT'], ['', 'CT alone']], 'What is laid over the CT'), grey = choose(node, 'window', [['soft', 'soft tissue'], ['lung', 'lung'], ['bone', 'bone']], 'Which CT numbers are shown from black to white');
  const files = element('button', { textContent: 'DICOM', title: 'Download the three images as DICOM files (.zip), for any viewer' });
  const { root, canvas, foot, fit, at: mouse } = sheet(node, header, [over, grey, range, files]);
  canvas.setAttribute('role', 'img'); canvas.tabIndex = 0; canvas.style.cursor = 'crosshair';
  let study = null, wanted = '', panes = [], at = [0, 0, 0], drawn = '', tiles = [], failed = false;
  const signal = () => node.ports[0]?.signal, address = (more) => `/api/solid?${new URLSearchParams({ session: state.session.session, signal: signal(), ...more })}`;
  files.onclick = () => { if (!study) return emit('error', new Error('There are no images yet: press Run, and wait for the scan')); element('a', { href: address({ view: 'dicom' }), download: 'study.zip' }).click(); };
  const under = (x, y) => panes.find((p) => x >= p.x && x < p.x + p.w && y >= p.y && y < p.y + p.h);
  const reach = (axis) => { const all = ['CT', study.series.PT ? 'PT' : 'NM'].map((k) => study.series[k]).filter(Boolean), ends = all.map((q) => [q.first[axis], q.first[axis] + q.step[axis] * (q.shape[axis] - 1)]); return [Math.min(...ends.map((e) => e[0])), Math.max(...ends.map((e) => e[1]))]; };
  const move = (axis, to) => { const [low, high] = reach(axis); at[axis] = Math.max(low, Math.min(high, to)); card.draw(); };
  const place = (p, x, y) => { const u = (x - p.x) / p.k, v = (y - p.y) / p.k, a = p.cut.across[0], d = p.cut.down[0]; return [[a, p.cut.across[1] < 0 ? p.a[1] - u : p.a[0] + u], [d, p.cut.down[1] < 0 ? p.d[1] - v : p.d[0] + v]]; };
  const aim = (e) => { const r = canvas.getBoundingClientRect(), x = e.clientX - r.left, y = e.clientY - r.top, p = study && under(x, y); if (p) for (const [axis, to] of place(p, x, y)) move(axis, to); };
  canvas.addEventListener('pointerdown', (e) => { if (e.button === 0) { canvas.setPointerCapture(e.pointerId); aim(e); } });
  canvas.addEventListener('pointermove', (e) => { if (e.buttons & 1) aim(e); });
  canvas.addEventListener('wheel', (e) => { const r = canvas.getBoundingClientRect(), p = study && under(e.clientX - r.left, e.clientY - r.top); if (!p) return; e.preventDefault(); move(p.cut.through, at[p.cut.through] - Math.sign(e.deltaY) * 2); }, { passive: false });
  canvas.addEventListener('keydown', (e) => { const step = { ArrowUp: [0, 2], ArrowDown: [0, -2], ArrowLeft: [1, 2], ArrowRight: [1, -2], PageUp: [2, 2], PageDown: [2, -2] }[e.key]; if (step && study) { e.preventDefault(); move(step[0], at[step[0]] + step[1]); } });

  function paint(cut, a, d) {                                                                          // a pixel is 1.5 mm
    const fine = 1.5, w = Math.max(1, Math.round((a[1] - a[0]) / fine)), h = Math.max(1, Math.round((d[1] - d[0]) / fine)), tile = element('canvas', { width: w, height: h }), g = tile.getContext('2d'), image = g.createImageData(w, h);
    const ct = study.series.CT, [middle, width] = WINDOWS[s.window || 'soft'], share = (s.strength ?? 70) / 100, chosen = s.over ?? 'PT', glow = (chosen === 'both' ? ['PT', 'NM'] : [chosen]).map((k) => [study.series[k], LOOK[k]]).filter((q) => q[0]), p = [...at];
    for (let v = 0, o = 0; v < h; v++) for (let u = 0; u < w; u++, o += 4) {
      p[cut.across[0]] = a[1] - (u + 0.5) * fine; p[cut.down[0]] = d[1] - (v + 0.5) * fine;
      const hu = valueAt(ct, p[0], p[1], p[2]), base = hu === null ? 14 : 255 * Math.max(0, Math.min(1, (hu - middle) / width + 0.5));
      let r = base, n = base, b = base;
      for (const [one, look] of glow) {
        const value = valueAt(one, p[0], p[1], p[2]); if (value === null) continue;
        const warm = Math.max(0, Math.min(1, value / one.top)), m = share * Math.sqrt(warm), c = 3 * Math.round(255 * warm);
        r += (look[c] - r) * m; n += (look[c + 1] - n) * m; b += (look[c + 2] - b) * m;
      }
      image.data[o] = r; image.data[o + 1] = n; image.data[o + 2] = b; image.data[o + 3] = 255;
    }
    g.putImageData(image, 0, 0);
    return tile;
  }

  const card = { root, draw: () => {
    const { g, w, h } = fit(), last = signal() && newest(signal()), session = state.session?.session;
    g.fillStyle = '#000'; g.fillRect(0, 0, w, h);
    if (!signal()) { foot.textContent = 'Wire the study of an image computer to A'; return; }
    if (!last || !session) { foot.textContent = 'no images yet: they come after the scan'; if (!last) { study = null; wanted = ''; } return; }
    const key = `${session}:${last.payload.frame}`;
    if (key !== wanted) {
      wanted = key; failed = false;
      fetch(address({ f: last.payload.frame })).then((r) => (r.ok ? r.arrayBuffer() : Promise.reject(new Error(String(r.status))))).then((b) => { if (key !== wanted) return; study = opened(b); at = [...study.at]; drawn = ''; card.draw(); }).catch(() => { if (key === wanted) { study = null; failed = true; card.draw(); } });
    }
    if (!study) { foot.textContent = failed ? 'the images could not be read' : 'the images are coming'; return; }
    const ends = [0, 1, 2].map(reach), gap = 8, size = CUTS.map((c) => [ends[c.across[0]], ends[c.down[0]]]), wide = size.map(([a]) => a[1] - a[0]), high = size.map(([, d]) => d[1] - d[0]), top = 20, bottom = 20;
    // side by side, or the cut across above the two others: what makes them larger
    const row = Math.min((w - 4 * gap) / (wide[0] + wide[1] + wide[2]), (h - top - bottom) / Math.max(...high)), two = Math.min((w - 3 * gap) / Math.max(wide[0], wide[1] + wide[2]), (h - 2 * top - bottom) / (high[0] + Math.max(high[1], high[2])));
    const k = Math.max(row, two, 0.05), stacked = two > row, x1 = stacked ? (w - k * (wide[1] + wide[2]) - gap) / 2 : (w - k * (wide[0] + wide[1] + wide[2]) - 2 * gap) / 2 + k * wide[0] + gap, y1 = stacked ? 2 * top + k * high[0] : top;
    panes = CUTS.map((cut, i) => ({ cut, a: size[i][0], d: size[i][1], k, w: wide[i] * k, h: high[i] * k, x: i === 0 ? (stacked ? (w - k * wide[0]) / 2 : x1 - gap - k * wide[0]) : i === 1 ? x1 : x1 + k * wide[1] + gap, y: i === 0 ? top : y1 }));
    const now = JSON.stringify([wanted, at, s.window, s.over, s.strength]);
    if (now !== drawn) { drawn = now; tiles = panes.map((p) => paint(p.cut, p.a, p.d)); }
    panes.forEach((p, i) => {
      g.imageSmoothingEnabled = true; g.drawImage(tiles[i], p.x, p.y, p.w, p.h);
      const x = p.x + (p.a[1] - at[p.cut.across[0]]) * k, y = p.y + (p.d[1] - at[p.cut.down[0]]) * k;
      g.strokeStyle = '#7fd4ff90'; g.lineWidth = 1; g.beginPath(); g.moveTo(p.x, y); g.lineTo(x - 7, y); g.moveTo(x + 7, y); g.lineTo(p.x + p.w, y); g.moveTo(x, p.y); g.lineTo(x, y - 7); g.moveTo(x, y + 7); g.lineTo(x, p.y + p.h); g.stroke();
      const where = `${'xyz'[p.cut.through]} ${at[p.cut.through].toFixed(0)}`, full = `${p.cut.title} (${where})`; g.font = '12px system-ui';
      if (g.measureText(full).width < p.w) words(g, full, p.x + 2, p.y - 6); else if (p.w > 36) words(g, where, p.x + 2, p.y - 6);      // a small card: the place alone
      if (p.w > 90) { words(g, p.cut.ends[0], p.x + 3, p.y + p.h / 2); words(g, p.cut.ends[1], p.x + p.w - 3, p.y + p.h / 2, 'right'); }
    });
    g.font = '11px system-ui'; g.textAlign = 'center'; g.fillStyle = '#ffaa3c'; g.fillText(study.note, w / 2, h - 6);
    const p = mouse.x !== null && under(mouse.x, mouse.y), here = [...at]; if (p) for (const [axis, to] of place(p, mouse.x, mouse.y)) here[axis] = to;
    const told = ['CT', 'PT', 'NM'].filter((q) => study.series[q]).map((q) => { const one = study.series[q], value = valueAt(one, ...here); return `${NAME[q]} ${value === null ? 'not scanned' : q === 'CT' ? `${Math.round(value)} HU` : `${Math.max(0, value).toFixed(1)} ${one.unit}`}`; });
    foot.textContent = `${p ? 'mouse' : 'cross'} at ${here.map((v) => v.toFixed(0)).join(', ')} mm: ${told.join(', ')}`;
    canvas.setAttribute('aria-label', `Three cuts through a body, ${foot.textContent}`);
  } };
  return card;
}
