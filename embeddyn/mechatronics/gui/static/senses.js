// The instruments for what a machine senses: Camera, ToF camera, Lidar and Microphone. The pictures come as those of a display do
// (events with a frame number, /api/display), the scans whole in their events (senses.py), the sound over /api/audio (sound.js).
import { api, data, emit, state } from './store.js';
import { listenTo, players } from './sound.js';

const ENDED = ['done', 'stopped', 'error'], going = () => state.session && !ENDED.includes(state.session.status);
export const element = (tag, props = {}, ...children) => { const e = Object.assign(document.createElement(tag), props); e.append(...children); return e; };
const query = (more) => new URLSearchParams(more).toString();

/** The newest event of a signal up to the time that is shown (replay goes back). */
export function newest(signal) {
  const now = data.now();
  for (let i = data.events.length - 1; i >= 0; i--) { const e = data.events[i]; if (e.topic === signal && e.time_seconds <= now + 1e-9) return e; }
  return null;
}

/** Record, photo and stream: for every card that shows pictures. {buttons, note(), tick()} */
export function capture(node) {
  const s = node.settings, signal = () => node.ports[0]?.signal, note = element('span', { className: 'note sense-note' });
  let on = false, busy = false, seen = null;
  const record = element('button', { className: 'sense-rec', title: 'Record the pictures to a video file, in simulated time' }), photo = element('button', { textContent: 'Photo', title: 'Save this picture as a PNG file' }),
    live = element('button', { textContent: 'Stream', title: 'The address of the live pictures, for a browser, VLC, ffmpeg or OpenCV' });
  const told = (made) => { if (made) note.replaceChildren(`${made.pictures} pictures, ${made.seconds} s: `, element('a', { href: `/api/recording?${query({ name: made.name })}`, download: made.name, textContent: made.name, title: made.file })); };
  record.onclick = async () => {
    if (busy) return;
    if (!signal()) return emit('error', new Error('Wire a camera or a display to this instrument first'));
    if (!going()) { s.record = !s.record; state.dirty = true; note.textContent = s.record ? 'records from the start of the next run' : ''; return show(); }
    busy = true;
    try { const done = await api('record', { session: state.session.session, signal: signal(), on: !on }); on = !on; if (!on) { s.record = false; told(done.made); } else note.textContent = 'recording'; } catch (error) { emit('error', error); }
    busy = false; show();
  };
  photo.onclick = () => { if (!state.session || !newest(signal())) return emit('error', new Error('There is no picture yet: press Run')); element('a', { href: `/api/display?${query({ session: state.session.session, signal: signal() })}`, download: `${signal()}.png` }).click(); };
  live.onclick = () => {
    if (!signal()) return emit('error', new Error('Wire a camera or a display to this instrument first'));
    const address = `${location.origin}/api/camera.mjpg?${query({ signal: signal() })}`;
    note.replaceChildren(element('a', { href: address, target: '_blank', rel: 'noopener', textContent: address, title: 'Motion JPEG. It goes on from one run to the next' }));
    navigator.clipboard?.writeText(address).catch(() => {});
  };
  function show() { const lit = going() ? on : !!s.record; record.textContent = lit ? '■ Stop' : '● Record'; record.classList.toggle('on', lit); record.setAttribute('aria-pressed', String(lit)); }
  show();
  return { buttons: [record, photo, live], note, tick() {
    const id = state.session?.session ?? null, was = on;
    if (id !== seen) { seen = id; on = going() && !!s.record; if (on) note.textContent = 'recording'; }
    if (!going() && on) { on = false; s.record = false; api('record', { session: id, signal: signal(), on: false }).then((done) => told(done.made)).catch(() => {}); }
    if (was !== on || (going() ? on : !!s.record) !== record.classList.contains('on')) show();
  } };
}

export function sheet(node, header, tools, tall = 420) {
  const canvas = element('canvas'), body = element('div', { className: 'card-body sense-body' }, canvas), foot = element('div', { className: 'note sense-foot' });
  const root = element('div', { className: 'card wide' }, header(node, ...tools), body, foot);
  root.style.height = `${tall}px`;
  const fit = () => { const k = devicePixelRatio || 1, w = body.clientWidth, h = body.clientHeight; if (canvas.width !== Math.round(w * k) || canvas.height !== Math.round(h * k)) { canvas.width = Math.round(w * k); canvas.height = Math.round(h * k); } const g = canvas.getContext('2d'); g.setTransform(k, 0, 0, k, 0, 0); g.clearRect(0, 0, w, h); return { g, w, h }; };
  const at = { x: null, y: null };
  canvas.onpointermove = (e) => { const r = canvas.getBoundingClientRect(); at.x = e.clientX - r.left; at.y = e.clientY - r.top; };
  canvas.onpointerleave = () => { at.x = at.y = null; };
  return { root, canvas, foot, fit, at };
}
export const words = (g, text, x, y, align = 'left') => { g.font = '12px system-ui'; g.textAlign = align; g.lineWidth = 3; g.strokeStyle = '#000b'; g.strokeText(text, x, y); g.fillStyle = '#fff'; g.fillText(text, x, y); };
export const choose = (node, key, options, title) => { const e = element('select', { title, onchange: () => { node.settings[key] = e.value; state.dirty = true; } }, ...options.map(([value, label]) => element('option', { value, textContent: label, selected: String(node.settings[key] ?? options[0][0]) === value }))); e.setAttribute('aria-label', title); return e; };
const metres = (mm) => (mm >= 1000 ? `${(mm / 1000).toFixed(2)} m` : `${Math.round(mm)} mm`);

/** The picture of a camera; with `depth` that of a time-of-flight camera, whose numbers show under the mouse. */
export function cameraCard(node, header, depth = false) {
  const take = capture(node), grid = choose(node, 'grid', [['', 'plain'], ['cross', 'cross'], ['thirds', 'thirds']], 'Lines over the picture');
  const { root, canvas, foot, fit, at } = sheet(node, header, depth ? take.buttons : [grid, ...take.buttons]), said = element('span');
  foot.append(said, take.note);
  canvas.setAttribute('role', 'img');
  let shown = '', image = null, mm = null, wanted = '', times = [];
  const card = { root, draw: () => {
    take.tick();
    const { g, w, h } = fit(), signal = node.ports[0]?.signal, last = signal && newest(signal), session = state.session?.session;
    g.fillStyle = '#000'; g.fillRect(0, 0, w, h);
    if (!signal) { said.textContent = depth ? 'Wire a ToF camera (uart:…) of a mechanism to A' : 'Wire a camera (uart:…) of a mechanism, or a display, to A'; return; }
    if (!last || !session) { said.textContent = 'no picture yet'; return; }
    const p = last.payload || {}, key = `${session}:${p.frame}`;
    if (key !== wanted) {
      wanted = key; const next = new Image(), q = query({ session, signal, f: p.frame });
      next.onload = () => { image = next; shown = key; card.draw(); };                // also when the run has ended meanwhile: nothing else would draw it
      next.src = `/api/display?${q}`;
      if (p.kind === 'depth') fetch(`/api/depth?${q}`).then((r) => (r.ok ? r.arrayBuffer() : null)).then((b) => { mm = b && new Uint16Array(b); }).catch(() => { mm = null; });
      times = [...times.filter((t) => t < last.time_seconds), last.time_seconds].slice(-11);
    }
    const rate = times.length > 1 ? (times.length - 1) / (times.at(-1) - times[0]) : 0;
    said.textContent = `picture ${p.frame}, ${p.width} × ${p.height}${rate ? `, ${rate.toFixed(1)} a second` : ''}, t ${last.time_seconds.toFixed(2)} s`;
    canvas.setAttribute('aria-label', said.textContent);
    if (!image) return;
    const k = Math.min(w / image.width, h / image.height), iw = image.width * k, ih = image.height * k, x = (w - iw) / 2, y = (h - ih) / 2;
    g.imageSmoothingEnabled = false; g.drawImage(image, x, y, iw, ih);
    g.strokeStyle = '#ffffff90'; g.lineWidth = 1; g.beginPath();
    const line = (a, b, c, d) => { g.moveTo(x + a * iw, y + b * ih); g.lineTo(x + c * iw, y + d * ih); };
    if (!depth && node.settings.grid === 'cross') { line(0.5, 0, 0.5, 1); line(0, 0.5, 1, 0.5); }
    if (!depth && node.settings.grid === 'thirds') for (const t of [1 / 3, 2 / 3]) { line(t, 0, t, 1); line(0, t, 1, t); }
    g.stroke();
    if (!depth || p.kind !== 'depth') { if (depth) words(g, 'This camera sees colours, not depth', x + 8, y + 18); return; }
    const reach = p.range || 4000, colors = ['#d90d1a', '#ff990d', '#f2f233', '#33cc73', '#1a73e6', '#261a73'], bar = g.createLinearGradient(x + 10, 0, x + 170, 0);
    colors.forEach((c, i) => bar.addColorStop(i / 5, c)); g.fillStyle = bar; g.fillRect(x + 10, y + ih - 26, 160, 8); words(g, '0', x + 10, y + ih - 6); words(g, metres(reach), x + 170, y + ih - 6, 'right');
    words(g, `nearest ${metres(p.near)}`, x + 10, y + 18);
    if (!mm || mm.length !== image.width * image.height || shown !== key) return;
    const inside = at.x !== null && at.x >= x && at.x < x + iw && at.y >= y && at.y < y + ih, u = inside ? Math.floor((at.x - x) / k) : image.width >> 1, v = inside ? Math.floor((at.y - y) / k) : image.height >> 1, there = mm[v * image.width + u];
    g.strokeStyle = '#fff'; g.lineWidth = 1.5; g.strokeRect(x + u * k, y + v * k, Math.max(k, 3), Math.max(k, 3)); words(g, there ? metres(there) : 'out of reach', Math.min(x + iw - 80, x + u * k + 8), Math.max(y + 32, y + v * k - 6));
  } };
  return card;
}

/** A lidar's scan from above, ahead at the top; the mouse tells a point's distance and angle. */
export function lidarCard(node, header) {
  const reach = choose(node, 'reach', [['', 'whole reach'], ['1000', '1 m'], ['2000', '2 m'], ['4000', '4 m'], ['8000', '8 m'], ['16000', '16 m']], 'How far the picture goes'), trail = choose(node, 'trail', [['1', 'one scan'], ['5', '5 scans'], ['20', '20 scans']], 'Earlier scans stay, paler');
  const { root, canvas, foot, fit, at } = sheet(node, header, [reach, trail]);
  canvas.setAttribute('role', 'img');
  return { root, draw: () => {
    const { g, w, h } = fit(), signal = node.ports[0]?.signal, now = data.now(), keep = Number(node.settings.trail || 1), scans = [];
    g.fillStyle = '#0b0e11'; g.fillRect(0, 0, w, h);
    for (let i = data.events.length - 1; signal && i >= 0 && scans.length < keep; i--) { const e = data.events[i]; if (e.topic === signal && e.time_seconds <= now + 1e-9 && Array.isArray(e.payload?.mm)) scans.push(e); }
    const far = Number(node.settings.reach) || scans[0]?.payload.range || 12000, cx = w / 2, cy = h / 2, k = (Math.min(w, h) / 2 - 14) / far;
    const step = [100, 200, 500, 1000, 2000, 5000, 10000, 20000, 50000].find((s) => far / s <= 6) || 100000;
    g.strokeStyle = '#2b3640'; g.lineWidth = 1;
    for (let r = step; r <= far + 1; r += step) { g.beginPath(); g.arc(cx, cy, r * k, 0, 7); g.stroke(); g.fillStyle = '#7f8c98'; g.font = '11px system-ui'; g.textAlign = 'left'; g.fillText(metres(r), cx + 4, cy - r * k + 12); }
    g.beginPath(); for (let a = 0; a < 360; a += 30) { const t = (a * Math.PI) / 180; g.moveTo(cx, cy); g.lineTo(cx + Math.cos(t) * far * k, cy + Math.sin(t) * far * k); } g.stroke();
    g.fillStyle = '#f0a020'; g.beginPath(); g.moveTo(cx, cy - 9); g.lineTo(cx + 6, cy + 6); g.lineTo(cx - 6, cy + 6); g.fill();
    if (!signal) { foot.textContent = 'Wire a lidar (uart:…) of a mechanism to A'; return; }
    if (!scans.length) { foot.textContent = 'no scan yet'; return; }
    let best = null, near = null, count = 0;
    scans.reverse().forEach((scan, age) => {
      const { mm, span } = scan.payload, n = mm.length, newestScan = age === scans.length - 1; g.fillStyle = newestScan ? '#46e08a' : `rgba(70,224,138,${0.08 + (0.4 * age) / scans.length})`;
      mm.forEach((d, i) => {
        if (!d || d > far) return;
        const a = ((i * span) / (span >= 360 ? n : Math.max(1, n - 1)) - span / 2) * (Math.PI / 180), px = cx - Math.sin(a) * d * k, py = cy - Math.cos(a) * d * k;      // to the left is positive
        g.fillRect(px - 1.25, py - 1.25, 2.5, 2.5);
        if (!newestScan) return;
        count += 1; if (!near || d < near.d) near = { d, a, px, py };
        if (at.x !== null) { const e = Math.hypot(px - at.x, py - at.y); if (e < 14 && (!best || e < best.e)) best = { e, d, a, px, py }; }
      });
    });
    const side = (a) => { const t = Math.round((a * 180) / Math.PI); return t ? `${Math.abs(t)}° ${t > 0 ? 'left' : 'right'}` : 'ahead'; };
    for (const [q, color] of [[near, '#ff5a4d'], [best, '#fff']]) if (q) { g.strokeStyle = color; g.lineWidth = 1.5; g.beginPath(); g.arc(q.px, q.py, 6, 0, 7); g.stroke(); }
    if (best) words(g, `${metres(best.d)}, ${side(best.a)}`, Math.min(w - 110, best.px + 9), Math.max(14, best.py - 8));
    const last = scans.at(-1); foot.textContent = `scan ${last.payload.frame}, ${count} of ${last.payload.mm.length} rays${near ? `, nearest ${metres(near.d)}, ${side(near.a)}` : ''}, t ${last.time_seconds.toFixed(2)} s`; canvas.setAttribute('aria-label', foot.textContent);
  } };
}

/** Amplitudes of 1024 samples, dB below full scale, 512 lines (a Hann window). */
export function spectrum(wave) {
  const n = 1024, re = new Float32Array(n), im = new Float32Array(n);
  for (let i = 0, j = 0; i < n; i++) { re[j] = (wave[i] || 0) * (0.5 - 0.5 * Math.cos((2 * Math.PI * i) / n)); let m = n >> 1; while (m >= 1 && j & m) { j ^= m; m >>= 1; } j |= m; }
  for (let size = 2; size <= n; size *= 2) for (let i = 0, turn = (-2 * Math.PI) / size; i < n; i += size) for (let q = 0; q < size / 2; q++) {
    const c = Math.cos(turn * q), s = Math.sin(turn * q), a = i + q, b = a + size / 2, x = re[b] * c - im[b] * s, y = re[b] * s + im[b] * c;
    re[b] = re[a] - x; im[b] = im[a] - y; re[a] += x; im[a] += y;
  }
  return Float32Array.from({ length: n / 2 }, (_, i) => 20 * Math.log10(Math.max(1e-7, (4 * Math.hypot(re[i], im[i])) / n)));
}

/** What a microphone hears: its wave, its spectrum now and before, how loud, and to listen to. */
export function microphoneScopeCard(node, header) {
  const s = node.settings, hear = element('button', { title: 'Hear it in the loudspeakers' }), save = element('button', { textContent: 'Save WAV', title: 'Everything it has heard in this run' });
  const { root, canvas, foot, fit, at } = sheet(node, header, [hear, save], 360), fall = element('canvas', { width: 512, height: 160 }), ink = fall.getContext('2d');
  canvas.setAttribute('role', 'img');
  let count = -1, lines = null;
  const show = () => { hear.textContent = s.muted === false ? 'Mute' : 'Listen'; hear.setAttribute('aria-pressed', String(s.muted === false)); };
  hear.onclick = () => { s.muted = s.muted === false; state.dirty = true; show(); };
  save.onclick = () => { if (!state.session || !node.ports[0]?.signal) return emit('error', new Error('Run the simulation first: there is no sound yet')); element('a', { href: `/api/audio.wav?${query({ session: state.session.session, signal: node.ports[0].signal })}`, download: `${node.ports[0].signal}.wav` }).click(); };
  show();
  return { root, draw: () => {
    listenTo();
    const { g, w, h } = fit(), signal = node.ports[0]?.signal, player = signal && players.get(signal), top = h * 0.28, middle = h * 0.36;
    g.fillStyle = '#0b0e11'; g.fillRect(0, 0, w, h);
    if (!signal) { foot.textContent = 'Wire a microphone (uart:…) of a mechanism, or any signal, to A'; return; }
    if (!player || player.next < 0 || player.error) { foot.textContent = player?.error || 'no sound yet'; return; }
    const rate = player.sampled || 16000;
    if (player.next !== count) {
      count = player.next; lines = spectrum(player.wave);
      ink.drawImage(fall, 0, 1);
      for (let i = 0; i < 512; i++) { const t = Math.max(0, Math.min(1, (lines[i] + 90) / 80)); ink.fillStyle = `hsl(${260 - 220 * t} 90% ${6 + 58 * t}%)`; ink.fillRect(i, 0, 1, 1); }
    }
    g.strokeStyle = '#3fd0ff'; g.lineWidth = 1.2; g.beginPath();
    const loud = Math.max(0.02, player.wave.reduce((m, v) => Math.max(m, Math.abs(v)), 0));
    for (let x = 0; x < w; x++) g.lineTo(x, top / 2 - (player.wave[Math.floor((x / w) * player.wave.length)] / loud) * (top / 2 - 4)); g.stroke();
    if (lines) { g.strokeStyle = '#f0a020'; g.beginPath(); lines.forEach((v, i) => g.lineTo((i / 512) * w, top + middle - 4 - Math.max(0, Math.min(1, (v + 100) / 100)) * (middle - 10))); g.stroke(); }
    g.imageSmoothingEnabled = false; g.drawImage(fall, 0, top + middle, w, h - top - middle);
    for (let f = 1000; f < rate / 2; f += 1000) { const x = (f / (rate / 2)) * w; g.fillStyle = '#ffffff22'; g.fillRect(x, top, 1, h - top); if (f % 2000 === 0) words(g, `${f / 1000} kHz`, x + 3, top + 12); }
    let peak = 1; lines?.forEach((v, i) => { if (i && v > lines[peak]) peak = i; });
    const under = at.x === null ? '' : `, under the mouse ${Math.round((at.x / w) * (rate / 2))} Hz`;
    foot.textContent = `${lines ? `strongest near ${Math.round((peak * rate) / 1024)} Hz, ` : ''}peak ${(20 * Math.log10(loud <= 0.02 ? Math.max(1e-5, player.peak) : loud)).toFixed(0)} dB of full scale${under}`; canvas.setAttribute('aria-label', foot.textContent);
  } };
}
