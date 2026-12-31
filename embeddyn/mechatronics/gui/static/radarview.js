// Two instruments for a radar (radar/plant.py): the radar screen, a map around the antenna on which every line it hears glows until
// the beam comes round again, with plots and tracks; and the pattern of the antenna's beam as it is at that moment.
import { around, level } from './radar3d.js';
import { COLORS, ticks } from './rfplot.js';
import { choose, element, newest, sheet, words } from './senses.js';
import { data, state } from './store.js';

const RAD = Math.PI / 180, km = (m) => (m >= 1000 ? `${(m / 1000).toFixed(m < 10000 ? 2 : 1)} km` : `${Math.round(m)} m`), deg3 = (a) => String(Math.round(((a % 360) + 360) % 360) % 360).padStart(3, '0');
const GLOW = Array.from({ length: 256 }, (_, i) => { const t = Math.max(0, Math.min(1, (i / 4 - 10 - 2.6) / 22)), s = t ** 0.7; return t <= 0 ? '' : `rgb(${Math.round(30 + 200 * s * s)},${Math.round(40 + 215 * s)},${Math.round(50 + 90 * s * s)})`; });
const speed = (v) => `${v.toFixed(v < 20 ? 1 : 0)} m/s`;

/** What a radar hears around it, north at the top. A: its lines (with the plots), B: the tracks. */
export function radarCard(node, header) {
  const reach = choose(node, 'reach', [['', 'whole reach'], ['5000', '5 km'], ['10000', '10 km'], ['20000', '20 km'], ['40000', '40 km']], 'How far the screen goes'),
    glow = choose(node, 'glow', [['1', 'until the next look'], ['4', 'fades in 4 s'], ['1.5', 'fades in 1.5 s']], 'How long an echo glows');
  const { root, canvas, foot, fit, at } = sheet(node, header, [reach, glow], 520), layer = element('canvas'), ink = layer.getContext('2d');
  canvas.setAttribute('role', 'img');
  let seen = 0, run = null, drawn = '', shown = -1, plots = [], line = null;
  const wedge = (p, R, k) => {                                        // one line of the radar, as wide as the way to the one before
    const c = layer.width / 2, half = Math.max(0.4, Math.min(12, p.wide || 1)) * RAD * 0.52, a = (p.az - 90) * RAD, cells = p.db.length / 2, step = (p.last / cells) * k;
    ink.fillStyle = '#04100a'; ink.beginPath(); ink.moveTo(c, c); ink.arc(c, c, R, a - half, a + half); ink.fill();
    ink.lineWidth = step + 0.6;
    for (let i = 0; i < cells && (i + 0.5) * step < R; i++) { const color = GLOW[parseInt(p.db.substr(2 * i, 2), 16)]; if (color) { ink.strokeStyle = color; ink.beginPath(); ink.arc(c, c, (i + 0.5) * step, a - half, a + half); ink.stroke(); } }
  };
  return { root, draw: () => {
    const { g, w, h } = fit(), signal = node.ports[0]?.signal, now = data.now(), session = state.session?.session ?? null, last = signal && newest(signal);
    g.fillStyle = '#0b0e11'; g.fillRect(0, 0, w, h);
    if (!signal) { foot.textContent = 'Wire the lines of a radar (uart:video) to A, and the tracks of a tracker (uart:tracks) to B'; return; }
    const far = Number(node.settings.reach) || last?.payload.range || 30000, cx = w / 2, cy = h / 2, R = Math.max(20, Math.min(w, h) / 2 - 20), dpr = devicePixelRatio || 1, size = Math.max(2, Math.round(2 * R * dpr)), k = R / far;
    const key = `${session}|${size}|${far}|${node.settings.glow}`;
    if (key !== drawn || now < shown - 1e-9 || seen > data.events.length) {      // another size, or back in time: the last turns again
      drawn = key; layer.width = layer.height = size; ink.fillStyle = '#04100a'; ink.fillRect(0, 0, size, size); plots = []; line = null; run = null;
      seen = 0; while (seen < data.events.length && data.events[seen].time_seconds < now - 12) seen++;
    }
    const fade = Number(node.settings.glow || 1) === 1 ? 0 : Number(node.settings.glow);
    for (; seen < data.events.length && data.events[seen].time_seconds <= now + 1e-9; seen++) {
      const e = data.events[seen]; if (e.topic !== signal || !e.payload?.db) continue;
      if (fade && run !== null) { const lost = 1 - Math.exp(-(e.time_seconds - run) / fade); if (lost > 0.02) { ink.fillStyle = `rgba(4,16,10,${lost})`; ink.fillRect(0, 0, size, size); run = e.time_seconds; } } else if (run === null) run = e.time_seconds;
      line = e.payload; wedge(line, size / 2, k * dpr);
      for (const p of line.plots || []) plots.push(p);
    }
    shown = now; plots = plots.filter((p) => p.t > now - 6);
    g.save(); g.beginPath(); g.arc(cx, cy, R, 0, 7); g.clip(); g.drawImage(layer, cx - R, cy - R, 2 * R, 2 * R);
    g.strokeStyle = '#2f6b4a88'; g.lineWidth = 1; const step = [500, 1000, 2000, 5000, 10000, 20000, 50000].find((s) => far / s <= 6) || 100000;
    for (let r = step; r < far * 0.999; r += step) { g.beginPath(); g.arc(cx, cy, r * k, 0, 7); g.stroke(); }
    g.beginPath(); for (let a = 0; a < 360; a += 30) { g.moveTo(cx + Math.sin(a * RAD) * R * 0.04, cy - Math.cos(a * RAD) * R * 0.04); g.lineTo(cx + Math.sin(a * RAD) * R, cy - Math.cos(a * RAD) * R); } g.stroke();
    if (line) { g.strokeStyle = '#9dffc4'; g.lineWidth = 1.5; g.beginPath(); g.moveTo(cx, cy); g.lineTo(cx + Math.sin(line.az * RAD) * R, cy - Math.cos(line.az * RAD) * R); g.stroke(); }
    const spot = (az, r) => [cx + Math.sin(az * RAD) * r * k, cy - Math.cos(az * RAD) * r * k];
    for (const p of plots) { const [x, y] = spot(p.az, p.range); g.globalAlpha = Math.max(0.15, 1 - (now - p.t) / 6); g.strokeStyle = COLORS[0]; g.lineWidth = 1.5; g.strokeRect(x - 4, y - 4, 8, 8); }
    g.globalAlpha = 1;
    const list = node.ports[1]?.signal && node.settings.tracks !== '0' ? newest(node.ports[1].signal)?.payload.tracks || [] : []; let best = null;
    for (const t of list) {
      const e = t.east + t.ve * (now - t.t), n = t.north + t.vn * (now - t.t), r = Math.hypot(e, n), x = cx + e * k, y = cy - n * k, v = Math.hypot(t.ve, t.vn); if (r > far) continue;
      const long = Math.min(60, Math.max(v > 1 ? 10 : 0, v * 20 * k)); g.strokeStyle = '#fff'; g.lineWidth = 1.5; g.beginPath(); g.arc(x, y, 7, 0, 7); if (v > 1) { g.moveTo(x + (t.ve / v) * 7, y - (t.vn / v) * 7); g.lineTo(x + (t.ve / v) * (7 + long), y - (t.vn / v) * (7 + long)); } g.stroke();
      const left = x > cx + R * 0.55; words(g, `${t.id}  ${speed(v)}`, x + (left ? -11 : 11), y - 9, left ? 'right' : 'left');
      if (at.x !== null && Math.hypot(at.x - x, at.y - y) < 14) best = { t, r, v, az: Math.atan2(e, n) / RAD };
    }
    g.restore();
    g.strokeStyle = '#4f9b72'; g.lineWidth = 1.5; g.beginPath(); g.arc(cx, cy, R, 0, 7); g.stroke(); g.font = '11px system-ui'; g.fillStyle = '#8fb8a0'; g.textBaseline = 'middle'; g.textAlign = 'center';
    for (let a = 0; a < 360; a += 30) g.fillText(deg3(a), cx + Math.sin(a * RAD) * (R + 11), cy - Math.cos(a * RAD) * (R + 9));
    g.textAlign = 'left'; g.textBaseline = 'alphabetic'; for (let r = step; r < far * 0.999; r += step) g.fillText(km(r).replace(/\.0+ /, ' '), cx + 3, cy - r * k + 11);
    if (best) foot.textContent = `track ${best.t.id}: ${deg3(best.az)}°, ${km(best.r)}, ${speed(best.v)} on course ${deg3(Math.atan2(best.t.ve, best.t.vn) / RAD)}°, ${best.t.hits} plots`;
    else if (at.x !== null && Math.hypot(at.x - cx, at.y - cy) <= R) foot.textContent = `${deg3(Math.atan2(at.x - cx, cy - at.y) / RAD)}°, ${km(Math.hypot(at.x - cx, at.y - cy) / k)}`;
    else foot.textContent = line ? `beam at ${deg3(line.az)}°, ${line.el.toFixed(1)}° up · ${plots.length} plots in 6 s · ${list.length} tracks · t ${now.toFixed(1)} s` : 'no line yet';
    canvas.setAttribute('aria-label', foot.textContent);
  } };
}

/** The pattern of the beam: across in one colour, upwards in the other. */
export function beamCard(node, header) {
  const form = choose(node, 'form', [['polar', 'round'], ['lines', 'straight']], 'How the pattern is drawn'), { root, canvas, foot, fit, at } = sheet(node, header, [form], 330);
  canvas.setAttribute('role', 'img');
  let of = null, cuts = null;
  const work = (p) => {
    if (p.kind === 'antenna') {                          // all around: across at the height of its beam, and from ahead over the top to behind
      const angles = Array.from({ length: 721 }, (_, i) => (i - 360) / 2), [az, el] = p.at, high = Math.abs(el) < 60 ? el : 0;
      return [['across', angles.map((a) => around(p, a, high))], ['upwards', angles.map((a) => (Math.abs(a) <= 90 ? around(p, az, a) : around(p, az + 180, Math.sign(a) * 180 - a)))]].map(([name, db]) => ({ name, db, angles }));
    }
    const [u0, v0] = p.kind === 'array' ? [p.u0, p.v0] : [0, 0], c = Math.sqrt(Math.max(1e-6, 1 - v0 * v0)), angles = Array.from({ length: 721 }, (_, i) => (i - 360) / 4);
    return [['across', angles.map((a) => level(p, c * Math.sin(a * RAD), v0))], ['upwards', angles.map((a) => level(p, u0, Math.sin(a * RAD)))]].map(([name, db]) => ({ name, db, angles }));
  };
  const highest = (db) => { let i = db.indexOf(Math.max(...db)), a = i, b = i; while (a > 0 && db[a - 1] <= db[a]) a--; while (b < db.length - 1 && db[b + 1] <= db[b]) b++; const rest = [...db.slice(0, a), ...db.slice(b + 1)]; return rest.length ? Math.max(...rest) - db[i] : null; };
  return { root, draw: () => {
    const { g, w, h } = fit(), signal = node.ports[0]?.signal, last = signal && newest(signal), low = -45;
    g.fillStyle = '#0b0e11'; g.fillRect(0, 0, w, h);
    if (!signal) { foot.textContent = 'Wire the pattern of an antenna (uart:pattern) to A'; return; }
    if (!last) { foot.textContent = 'no beam yet'; return; }
    const p = last.payload, all = p.kind === 'antenna', end = all ? 180 : 90; if (of !== p) { of = p; cuts = work(p); }
    g.font = '11px system-ui'; g.lineWidth = 1; g.strokeStyle = '#2b3640'; g.fillStyle = '#93a1ad'; let put, back;
    if ((node.settings.form || 'polar') === 'polar') {
      const R = Math.max(20, all ? Math.min(w / 2 - 28, h / 2 - 18) : Math.min(w / 2 - 24, h - 40)), cx = w / 2, cy = all ? h / 2 : h - 16, r = (db) => R * Math.max(0, Math.min(1.05, (db - low) / -low));
      for (const db of [-40, -30, -20, -10, 0]) { g.beginPath(); g.arc(cx, cy, r(db), all ? 0 : Math.PI, 2 * Math.PI); g.stroke(); g.textAlign = 'left'; g.fillText(String(db), cx + r(db) + 2, cy + 12); }
      for (let a = -end; a <= end - (all ? 30 : 0); a += 30) { const s = Math.sin(a * RAD), c = Math.cos(a * RAD); g.beginPath(); g.moveTo(cx, cy); g.lineTo(cx + s * R, cy - c * R); g.stroke(); g.textAlign = 'center'; if (all || Math.abs(a) < 90) g.fillText(`${a}°`, cx + s * (R + 12), cy - c * (R + 9) + 3); }
      put = (a, db) => [cx + Math.sin(a * RAD) * r(db), cy - Math.cos(a * RAD) * r(db)]; back = (x, y) => Math.atan2(x - cx, cy - y) / RAD;
    } else {
      const x0 = 38, W = w - x0 - 12, H = h - 34; put = (a, db) => [x0 + (a + end) / (2 * end) * W, 10 + H * (Math.min(3, db) - 3) / (low - 3)]; back = (x) => (x - x0) / W * 2 * end - end;
      for (const db of [0, -10, -20, -30, -40]) { const y = put(0, db)[1]; g.beginPath(); g.moveTo(x0, y); g.lineTo(x0 + W, y); g.stroke(); g.textAlign = 'right'; g.fillText(String(db), x0 - 5, y + 4); }
      for (const a of ticks(-end, end, 6)) { const x = put(a, 0)[0]; g.beginPath(); g.moveTo(x, 10); g.lineTo(x, 10 + H); g.stroke(); g.textAlign = 'center'; g.fillText(`${a}°`, x, h - 8); }
    }
    cuts.forEach((c, i) => { g.strokeStyle = COLORS[i]; g.lineWidth = 1.8; g.beginPath(); let pen = false; c.db.forEach((db, k) => { if (db < -98) { pen = false; return; } const [x, y] = put(c.angles[k], Math.max(low, db)); if (pen) g.lineTo(x, y); else g.moveTo(x, y); pen = true; }); g.stroke(); g.fillStyle = COLORS[i]; g.fillRect(8, 10 + i * 16, 12, 3); g.fillStyle = '#d5dde4'; g.textAlign = 'left'; g.fillText(c.name, 25, 15 + i * 16); });
    const a = at.x === null ? null : back(at.x, at.y), side = highest(cuts[0].db);
    if (a !== null && Math.abs(a) <= end) { const i = Math.round((a + end) * 360 / end); foot.textContent = `${a.toFixed(1)}°: ${cuts.map((c) => `${c.name} ${c.db[i] < -98 ? '–' : `${c.db[i].toFixed(1)} dB`}`).join(', ')}`; }
    else foot.textContent = `${p.gain.toFixed(1)} dBi, ${all && p.width >= 90 ? 'more than 90' : p.width.toFixed(1)}° wide${p.kind === 'array' ? `, steered to ${p.az.toFixed(1)}° across and ${p.el.toFixed(1)}° up` : ''}${side === null || (all && p.width >= 90) ? '' : `, highest side lobe ${side.toFixed(1)} dB`}`;
    canvas.setAttribute('aria-label', foot.textContent);
  } };
}
