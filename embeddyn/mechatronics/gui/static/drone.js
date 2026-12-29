// embeddyn Lab: the Drone workspace (gui/drone.py, mechatronics/drones/). A flying school, free flight, races and freestyle through the
// camera of a drone; its tracks are drawn and its drones are put together here. The flight itself is computed in the program behind
// the page: every picture hands in the sticks and the time that went by, and gets back where the drone is.
import { askSure, askText } from './browse.js';
import { DroneView, body, droneBodies, turnOf } from './drone3d.js';
import { Hands, KEYS, STICKS, SWITCHES, change, forget, layout, learn, look, measure, pad, pads, use } from './droneinput.js';
import { chain, RY, S, T } from './render3d.js';
import { api, on, toast } from './store.js';

const $ = (id) => document.getElementById(id);
const make = (node, attrs, children) => {
  for (const [k, v] of Object.entries(attrs)) if (k.startsWith('on')) node[k] = v; else if (v !== undefined && v !== null && v !== false) node.setAttribute(k, v === true ? '' : v);
  node.append(...children.flat(Infinity).filter((c) => c !== null && c !== undefined && c !== false));
  return node;
};
const h = (tag, attrs = {}, ...children) => make(document.createElement(tag), attrs, children);
const s = (tag, attrs = {}, ...children) => make(document.createElementNS('http://www.w3.org/2000/svg', tag), attrs, children);
const ask = (what) => api('drone', what).catch((error) => { throw new Error(/^(unknown|not found|no such)/i.test(error.message) && !known ? 'The Lab that is running is older than this page. Close it and start it again, then the drones are here' : error.message.replace(/^\w+Error: /, '')); });
const trying = (work) => async (...a) => { try { return await work(...a); } catch (error) { toast(error.message, true); return undefined; } };
const active = () => $('ws-drone').classList.contains('active');
const num = (v, places = 1) => (v === null || v === undefined || !Number.isFinite(v) ? '—' : v.toLocaleString('en', { maximumFractionDigits: places, minimumFractionDigits: places }));
const clock = (t) => `${t < 0 ? '-' : ''}${Math.floor(Math.abs(t) / 60)}:${(Math.abs(t) % 60).toFixed(2).padStart(5, '0')}`;
const clamp = (v, a, b) => Math.min(b, Math.max(a, v)), D = Math.PI / 180;

const TABS = [['lesson', 'School'], ['race', 'Race'], ['freestyle', 'Freestyle'], ['free', 'Free flight'], ['tracks', 'Track builder'], ['drones', 'Workshop'], ['controls', 'Controller'], ['links', 'Links']];
const FLIES = ['lesson', 'race', 'freestyle', 'free'], VIEWS = ['fpv', 'chase', 'ground'], MODES = [['angle', 'Angle: it levels itself'], ['horizon', 'Horizon: levels, but rolls over'], ['acro', 'Acro: nothing levels it']];
let prefs = { tab: 'lesson', view: 'fpv', mode: 'angle', drone: 'trainer', lesson: 'hover', track: { race: 'oval', freestyle: 'field', free: 'field' }, rival: '', endless: false, unbreakable: false, auto: 0, laps: '', sound: true, betaflight: '' };
try { prefs = { ...prefs, ...JSON.parse(localStorage.getItem('embeddynDrone') || '{}') }; } catch { /* as new */ }
const keep = () => localStorage.setItem('embeddynDrone', JSON.stringify(prefs));

let looked = false, known = null, view = null, flight = null, running = false, hands = new Hands(), notes = [], turn = 0;
let orbit = { yaw: 35, pitch: 24, far: 1 }, chase = null;
const trackOf = (id) => known.tracks.find((t) => t.id === id && !t.problem), droneOf = (id) => known.drones.find((d) => d.id === id && !d.problem);
const flies = () => FLIES.includes(prefs.tab);

// -- a flight -------------------------------------------------------------------------------------------------------------------------------
async function begin(more = {}) {
  const mine = ++turn, kind = more.kind || prefs.tab, options = { endless: prefs.endless, unbreakable: prefs.unbreakable, rival: kind === 'race' ? prefs.rival : '', auto: Number(prefs.auto) || 0, ...(prefs.betaflight !== '' ? { betaflight: Number(prefs.betaflight) } : {}) };
  if (kind === 'lesson') Object.assign(options, { auto: 0, unbreakable: false, rival: '' });
  if (kind === 'race' && options.rival) said('The rival flies its race first…');
  let made;
  try { made = await ask({ do: 'start', kind, drone: prefs.drone, track: more.track || prefs.track[kind], lesson: prefs.lesson, laps: kind === 'race' && prefs.laps ? Number(prefs.laps) : undefined, options, instead_of: flight?.id }); } finally { said(''); }
  if (mine !== turn) { ask({ do: 'stop', id: made.id }).catch(() => {}); return; }
  pause();                                                       // another flight waits for its pilot
  flight = { ...made, seen: performance.now(), sent: performance.now(), bodies: droneBodies(made.drone), rival: made.ghost && droneBodies(made.drone, true), trail: [] };
  if (kind === 'lesson') prefs.mode = known.lessons.find((l) => l.id === prefs.lesson).mode;
  hands.reset(prefs.mode); notes = []; chase = null; view.show(made.track); if (options.rival && !made.ghost) toast(options.rival === 'best' ? 'You have no time on this track yet' : 'The autopilot does not get round this track', true);
  bar(); overlay();
}
async function end() { turn++; const old = flight; flight = null; pause(); if (old) await ask({ do: 'stop', id: old.id }).catch(() => {}); }
function said(text) { $('dr-said').textContent = text; }
function resume() { if (!flight) return; running = true; looked = false; flight.sent = performance.now(); hands.wait = true; $('dr-gl').focus(); hum.start(); overlay(); }
function pause() { if (!running) return; running = false; hands.release(); hum.stop(); overlay(); }
async function again() { if (flight) { flight.reset = true; hands.reset(hands.mode); notes = []; chase = null; flight.done = null; if (running) overlay(); else resume(); } }

async function ahead() {                                       // one step of the flight, as long as the last one took
  const f = flight, now = performance.now(), dt = Math.min(0.12, (now - f.sent) / 1000), did = hands.read(dt, f.frame, (f.hover || 40) / 100);
  if (did.reset) return void again();
  if (did.view) nextView();
  if (hands.mode !== prefs.mode) { prefs.mode = hands.mode; keep(); bar(); }
  f.sent = now; f.busy = true; f.stick = did.sticks; f.from = did.from;
  const body = { do: 'frame', id: f.id, dt, sticks: did.sticks, mode: did.mode, arm: did.arm, ...(f.reset ? { reset: true } : {}) }; f.reset = false;
  try {
    const frame = await ask(body); if (f !== flight) return;
    f.frame = frame; f.seen = now; f.busy = false; for (const e of frame.events) heard(e);
    if (frame.crash && !f.fell) overlay(); f.fell = frame.crash;
    if (frame.result && !f.done) { f.done = { ...frame.result, record: frame.record }; overlay(); refresh(); }
  } catch (error) { if (f === flight) { pause(); flight = null; toast(error.message, true); overlay(); } }
}
function heard(e) {
  if (e.what === 'bump') return hum.click(Math.min(1, (e.strength || 1) / 6));
  if (e.what === 'gate') { hum.beep(880, 0.06); return undefined; }
  if (e.what === 'crash') { hum.click(1); return undefined; }
  if (['lap', 'finish', 'step', 'trick'].includes(e.what)) hum.beep(1320, 0.12);
  if (e.what !== 'step' && e.text) notes.push({ text: e.text, until: performance.now() + (e.what === 'wait' ? 1500 : 2600), bad: ['wrong', 'wait'].includes(e.what) });
  notes = notes.slice(-4); return undefined;
}
const refresh = trying(async () => { known = await ask({ do: 'list' }); if (flies()) { list(); panel(); } });
function nextView() { prefs.view = VIEWS[(VIEWS.indexOf(prefs.view) + 1) % VIEWS.length]; chase = null; keep(); bar(); }

/** Four motors by ear. */
const hum = {
  start() {
    if (!prefs.sound || this.on) return;
    try {
      const a = (this.a ||= new AudioContext()); a.resume(); this.gain = a.createGain(); this.gain.gain.value = 0; const soft = a.createBiquadFilter(); soft.type = 'lowpass'; soft.frequency.value = 2400; this.gain.connect(soft).connect(a.destination);
      this.on = [0, 1, 2, 3].map(() => { const o = a.createOscillator(); o.type = 'sawtooth'; o.frequency.value = 60; o.connect(this.gain); o.start(); return o; });
    } catch { this.on = null; }
  },
  set(rpm, far = 0) { if (!this.on) return; const t = this.a.currentTime, blades = 3; let most = 0; this.on.forEach((o, k) => { most = Math.max(most, rpm[k]); o.frequency.setTargetAtTime(Math.min(4000, 30 + (rpm[k] / 60) * blades * 0.5), t, 0.02); }); this.gain.gain.setTargetAtTime(most < 200 ? 0 : (0.008 + 0.022 * Math.min(1, most / 30000)) / (1 + far / 12), t, 0.03); },
  stop() { this.on?.forEach((o) => o.stop()); this.on = null; },
  beep(f, len) { if (!this.on) return; const o = this.a.createOscillator(), g = this.a.createGain(), t = this.a.currentTime; o.frequency.value = f; g.gain.setValueAtTime(0.05, t); g.gain.exponentialRampToValueAtTime(0.0005, t + len); o.connect(g).connect(this.a.destination); o.start(); o.stop(t + len); },
  click(v) { if (this.on) this.beep(90 + 60 * v, 0.05 + 0.15 * v); },
};

// -- what is seen ---------------------------------------------------------------------------------------------------------------------------
const plus = (a, b, k = 1) => a.map((v, i) => v + b[i] * k), dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2], unit = (a) => { const l = Math.hypot(...a) || 1; return a.map((v) => v / l); };
const cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
function aim(eye, at, fov) { const fwd = unit(plus(at, eye, -1)), right = unit(cross(fwd, [0, 1, 0])); return { eye, fwd, up: cross(right, fwd), fov }; }
function turned([w, x, y, z], [p, q, r], t) { const a = p * t / 2, b = q * t / 2, c = r * t / 2, o = [w - x * a - y * b - z * c, x + w * a + y * c - z * b, y + w * b + z * a - x * c, z + w * c + x * b - y * a], l = Math.hypot(...o); return o.map((v) => v / l); }

function cameraFor(x, q, dt) {
  const m = turnOf(q), nose = m.slice(0, 3), top = m.slice(4, 7), d = flight.drone, size = d.arm + d.radius, room = flight.track.size;
  if (prefs.view === 'fpv') { const t = (d.camera_tilt || 0) * D; return { eye: plus(plus(x, nose, d.arm * 0.4), top, size * 0.15), fwd: plus(nose.map((v) => v * Math.cos(t)), top, Math.sin(t)), up: plus(top.map((v) => v * Math.cos(t)), nose, -Math.sin(t)), fov: 88 }; }
  if (prefs.view === 'ground') {
    const st = flight.track.start, back = room && room[0] < 20 ? 1 : 4, a = st.yaw * D, eye = [st.at[0] - Math.cos(a) * back, back === 1 ? 1.2 : 1.75, st.at[1] + Math.sin(a) * back]; const far = Math.hypot(...plus(x, eye, -1));
    return aim(eye, plus(x, [0, size * 0.5, 0]), clamp(2 * Math.atan((size * 11) / far) / D, 9, 62));
  }
  const flat = [flight.frame.v[0], 0, flight.frame.v[2]], speed = Math.hypot(...flat), level = unit([nose[0], 0, nose[2]]), way = speed > 3 ? unit(plus(level, unit(flat), Math.min(1.5, speed / 6))) : level;
  chase = chase ? unit(plus(chase, plus(way, chase, -1), 1 - Math.exp(-dt * 5))) : way;
  let eye = plus(plus(x, chase, -size * 9), [0, 1, 0], size * 3.2); if (room) eye = [clamp(eye[0], -room[0] / 2 + 0.1, room[0] / 2 - 0.1), clamp(eye[1], 0.1, room[1] - 0.1), clamp(eye[2], -room[2] / 2 + 0.1, room[2] / 2 - 0.1)];
  return aim(eye, plus(x, [0, size * 0.8, 0]), 62);
}
function placed(bodies, x, q) { const m = chain(T(...x), turnOf(q)); return bodies.map((b) => ({ ...b, m: chain(m, b.m) })); }

let last = performance.now();
function picture() {
  requestAnimationFrame(picture);
  if (!active() || document.hidden || !view) return;
  const now = performance.now(), dt = Math.min(0.1, (now - last) / 1000); last = now;
  if (prefs.tab === 'controls') return void live();
  if (prefs.tab === 'drones' || (prefs.tab === 'tracks' && solid)) return void still();
  if (!flies() || !flight) return;
  if (running && !flight.busy) ahead();
  const f = flight?.frame; if (!f) return;
  const late = running ? Math.min(0.06, Math.max(0, (now - flight.seen) / 1000)) : 0, x = plus(f.x, f.v, late), q = turned(f.q, f.w, late);
  if (x[1] < 0 && f.x[1] >= 0) x[1] = f.x[1];
  const camera = cameraFor(x, q, dt), moving = view.gateBodies(f.next, flight.kind === 'race' || flight.track.gates.length > 0);
  if (prefs.view !== 'fpv') moving.push(...placed(flight.bodies, x, q));
  if (flight.ghost && f.t >= 0) { const way = flight.ghost.trace, k = f.t / 0.05, i = Math.floor(k); if (i + 1 < way.length) { const a = way[i], b = way[i + 1], u = k - i, near = Math.sign(a.slice(3).reduce((n, v, j) => n + v * b[j + 3], 0)) || 1, mid = a.map((v, j) => v * (1 - u) + (j > 2 ? near : 1) * b[j] * u); moving.push(...placed(flight.rival, mid.slice(0, 3), unit4(mid.slice(3)))); } }
  const step = f.step; if (step?.at && !f.over) moving.push(...marker(step, f));
  view.draw(camera, moving); hud(f, q, now); hum.set(f.rpm, prefs.view === 'ground' ? Math.hypot(...plus(x, camera.eye, -1)) : 0);
}
const unit4 = (q) => { const l = Math.hypot(...q) || 1; return q.map((v) => v / l); };
function marker(step, f) {
  const low = step.low ?? 0, high = Math.min(step.high ?? 0.05, 12), inside = Math.hypot(f.x[0] - step.at[0], f.x[2] - step.at[1]) <= step.reach && f.x[1] >= low && f.x[1] <= (step.high ?? 1), color = inside ? [0.25, 0.95, 0.5] : [0.2, 0.7, 1], out = [];
  for (const y of high - low > 0.2 ? [low, high] : [0.03]) for (let k = 0; k < 36; k++) out.push(body('box', chain(T(step.at[0], y, step.at[1]), RY(k * 10 * D), T(step.reach, 0, 0), S(0.05, 0.05, step.reach * 0.13)), color, { glow: 0.8 }));
  if (high - low > 0.2) for (let k = 0; k < 8; k++) out.push(body('box', chain(T(step.at[0], (low + high) / 2, step.at[1]), RY(k * 45 * D), T(step.reach, 0, 0), S(0.025, high - low, 0.025)), color, { glow: 0.6, alpha: 0.5 }));
  return out;
}

/** The picture laid over the camera's, as a pilot has it in the goggles. */
function hud(f, q, now) {
  const c = $('dr-hud'), dpr = window.devicePixelRatio || 1, w = c.clientWidth, hh = c.clientHeight; if (c.width !== Math.round(w * dpr) || c.height !== Math.round(hh * dpr)) { c.width = Math.round(w * dpr); c.height = Math.round(hh * dpr); }
  const g = c.getContext('2d'); g.setTransform(dpr, 0, 0, dpr, 0, 0); g.clearRect(0, 0, w, hh);
  const big = clamp(Math.min(w / 46, hh / 26), 11, 19), text = (t, x, y, { size = 1, align = 'left', color = '#fff' } = {}) => { g.font = `600 ${big * size}px ui-monospace, "DejaVu Sans Mono", monospace`; g.textAlign = align; g.lineWidth = big * size * 0.22; g.lineJoin = 'round'; g.strokeStyle = 'rgba(0,0,0,.7)'; g.strokeText(t, x, y); g.fillStyle = color; g.fillText(t, x, y); };
  const pad_ = big * 1.1, line = big * 1.35, low = f.cell < 3.5, speed = Math.hypot(...f.v) * 3.6;
  if (prefs.view === 'fpv') {                                    // the horizon
    const m = turnOf(q), roll = Math.atan2(m[9], m[5]), up = Math.asin(clamp(m[1], -1, 1)) + (flight.drone.camera_tilt || 0) * D, y = (Math.tan(clamp(up, -1.2, 1.2)) * hh) / 2 / Math.tan(44 * D);
    g.save(); g.translate(w / 2, hh / 2); g.strokeStyle = 'rgba(255,255,255,.85)'; g.lineWidth = 1.5; g.beginPath(); g.moveTo(-9, 0); g.lineTo(-3, 0); g.moveTo(3, 0); g.lineTo(9, 0); g.moveTo(0, -4); g.lineTo(0, 4); g.stroke();
    g.rotate(roll); if (Math.abs(y) < hh * 0.36) { g.strokeStyle = 'rgba(255,255,255,.5)'; g.beginPath(); for (const k of [-1, 1]) { g.moveTo(k * w * 0.06, y); g.lineTo(k * w * 0.16, y); } g.stroke(); } g.restore();
  }
  const st = f.step, next = st?.at ? { at: [st.at[0], st.do === 'land' ? 0.2 : (st.low + Math.min(st.high, st.low + 4)) / 2, st.at[1]] } : st && st.do !== 'gates' ? null : flight.track.openings[f.next], there = st?.at && Math.hypot(f.x[0] - st.at[0], f.x[2] - st.at[1]) < st.reach; if (next && !there && !f.over && !f.crash) {                                                // where the next gate is
    const p = view.project(next.at), seen = p && p.x > 30 && p.x < w - 30 && p.y > 30 && p.y < hh - 30, far = Math.hypot(...plus(next.at, f.x, -1));
    if (seen) { if (far > 6) text(`${Math.round(far)} m`, p.x, p.y - 14 - 260 / far, { align: 'center', size: 0.8, color: '#7dffa9' }); }
    else if (far > 3) { const v = view.view, d = plus(next.at, f.x, -1), dx = v[0] * d[0] + v[4] * d[1] + v[8] * d[2], dy = -(v[1] * d[0] + v[5] * d[1] + v[9] * d[2]), a = Math.atan2(dy, dx), r = Math.min(w, hh) * 0.32; g.save(); g.translate(w / 2 + Math.cos(a) * r, hh / 2 + Math.sin(a) * r); g.rotate(a); g.beginPath(); g.moveTo(16, 0); g.lineTo(-8, -10); g.lineTo(-3, 0); g.lineTo(-8, 10); g.closePath(); g.fillStyle = '#33f27a'; g.strokeStyle = 'rgba(0,0,0,.7)'; g.lineWidth = 3; g.stroke(); g.fill(); g.restore(); }
  }
  text(clock(Math.max(0, f.t)), pad_, pad_ + big * 0.6); if (f.lap_time !== undefined) { text(`LAP ${Math.min(f.lap + 1, f.laps)}/${f.laps}`, pad_, pad_ + big * 0.6 + line); text(`${num(f.lap_time, 2)} s`, pad_, pad_ + big * 0.6 + 2 * line); f.times.slice(-3).forEach((t, k) => text(`L${f.times.length - Math.min(3, f.times.length) + k + 1} ${num(t, 2)}`, pad_, pad_ + big * 0.6 + (3 + k) * line, { size: 0.8, color: '#cfd6de' })); }
  if (f.score !== undefined) { text(`${f.score}`, w - pad_, pad_ + big, { align: 'right', size: 1.5 }); text(`${num(f.remains, 0)} s left`, w - pad_, pad_ + big * 0.6 + 1.6 * line, { align: 'right' }); if (f.combo) text(`${Math.round(f.combo)} × ${f.factor}`, w - pad_, pad_ + big * 0.6 + 2.7 * line, { align: 'right', color: '#ffd34d' }); }
  else text(!f.armed ? 'DISARMED' : flight.kind !== 'lesson' && Number(prefs.auto) ? 'AUTOPILOT' : prefs.mode.toUpperCase(), w - pad_, pad_ + big * 0.6, { align: 'right', color: f.armed ? '#fff' : '#ffd34d' });
  text(`${num(f.volts)} V  ${num(f.cell, 2)}`, pad_, hh - pad_ - line, { color: low ? '#ff6b5e' : '#fff' }); text(`${num(f.amps, 0)} A  ${f.used} mAh`, pad_, hh - pad_);
  text(`${num(speed, 0)} km/h`, w - pad_, hh - pad_ - line, { align: 'right' }); text(`${num(f.x[1])} m`, w - pad_, hh - pad_, { align: 'right' });
  if (low && f.armed && now % 1000 < 600) text(f.left < 0.12 ? 'LAND NOW' : 'LOW BATTERY', w / 2, hh * 0.72, { align: 'center', color: '#ff6b5e' });
  if (f.t < 0) text(running ? String(Math.ceil(-f.t)) : '', w / 2, hh * 0.36, { align: 'center', size: 3.6 }); else if (flight.kind === 'race' && f.t < 0.8) text('GO', w / 2, hh * 0.36, { align: 'center', size: 3.6, color: '#33f27a' });
  if (f.step && !f.over) { text(`${f.step.n + 1}/${f.step.of}  ${f.step.say}`, w / 2, hh * 0.13, { align: 'center', size: clamp((w * 0.94) / (big * 0.62 * (f.step.say.length + 6)), 0.55, 1) }); if (f.step.share) { g.fillStyle = 'rgba(0,0,0,.5)'; g.fillRect(w * 0.35, hh * 0.155, w * 0.3, 6); g.fillStyle = '#33f27a'; g.fillRect(w * 0.35, hh * 0.155, w * 0.3 * f.step.share, 6); } }
  if (flight.ghost && f.t >= 0) text(`${flight.ghost.name} ${num(flight.ghost.time, 2)} s`, w / 2, pad_ + big * 0.6, { align: 'center', size: 0.75, color: '#a9d4ff' });
  if (prefs.betaflight !== '') text(f.linked ? 'BETAFLIGHT' : 'NO BETAFLIGHT', w / 2, pad_ + big * 2, { align: 'center', size: 0.75, color: f.linked ? '#7dffa9' : '#ff6b5e' });
  notes = notes.filter((n) => n.until > now); notes.forEach((n, k) => text(n.text, w / 2, hh * 0.24 + k * line, { align: 'center', color: n.bad ? '#ffd34d' : '#7dffa9' }));
  const box = big * 2.1, [r, p, y, t] = f.sticks; for (const [k, a, b] of [[-1, y, t * 2 - 1], [1, r, p]]) { const x0 = w / 2 + k * box * 0.75, y0 = hh - pad_ - box / 2; g.strokeStyle = 'rgba(255,255,255,.55)'; g.lineWidth = 1; g.strokeRect(x0 - box / 2, y0 - box / 2, box, box); g.beginPath(); g.arc(x0 + (a * box) / 2, y0 - (b * box) / 2, 3.5, 0, 7); g.fillStyle = '#fff'; g.fill(); }
}

/** What stands in the middle of the view while nobody flies. */
function overlay() {
  const box = $('dr-over'), f = flight?.frame, done = flight?.done;
  if (!flies() || !flight) { box.hidden = true; return; }
  const keys = pad() ? `Flown with: ${pad().id.replace(/\s*\(.*/, '')}. Arm with its switch or button` : 'Space arms · W S up and down · A D turn · arrows tilt · R again · M mode · V camera · Esc pause';
  if (running && !done && !f?.crash) { box.hidden = true; return; }
  let title, lines = [], go;
  if (done) {
    title = flight.kind === 'lesson' ? `${'★'.repeat(done.stars)}${'☆'.repeat(3 - done.stars)}  Lesson passed` : flight.kind === 'race' ? `${num(done.time, 2)} s` : `${done.score} points`;
    if (flight.kind === 'race') lines.push(`Best lap ${num(done.best, 2)} s${flight.ghost ? `, ${num(Math.abs(done.time - flight.ghost.time), 2)} s ${done.time < flight.ghost.time ? 'ahead of' : 'behind'} ${flight.ghost.name}` : ''}`);
    if (flight.kind === 'freestyle') lines.push(Object.entries(done.tricks).filter(([, n]) => n).map(([k, n]) => `${n} × ${k}`).join(', ') || 'No tricks this time');
    if (flight.kind === 'lesson') lines.push(`${num(done.time, 0)} s${done.crashes ? `, ${done.crashes} crash${done.crashes > 1 ? 'es' : ''}` : ''}`);
    lines.push(!flight.counts ? 'Not kept: flown by the autopilot or with an unbreakable drone' : done.record ? 'Your best so far' : '');
    const all = known.lessons, n = all.findIndex((l) => l.id === prefs.lesson), next = flight.kind === 'lesson' && all[n + 1];
    go = [h('button', { class: 'primary', 'data-dr': 'again', onclick: again }, 'Again'), next && h('button', { 'data-dr': 'next', onclick: trying(async () => { prefs.lesson = next.id; keep(); draw(); await begin(); resume(); }) }, `Next: ${next.name}`)];
  } else if (f?.crash) { title = 'Crashed'; lines = [f.crash]; go = [h('button', { class: 'primary', 'data-dr': 'again', onclick: again }, 'Again (R)')]; } else { title = f?.t > 0 ? 'Paused' : flight.kind === 'lesson' ? known.lessons.find((l) => l.id === prefs.lesson)?.name : flight.track.name; lines = [flight.kind === 'lesson' && !(f?.t > 0) ? known.lessons.find((l) => l.id === prefs.lesson)?.text : '', keys]; go = [h('button', { class: 'primary', 'data-dr': 'fly', onclick: resume }, f?.t > 0 ? 'Go on' : 'Fly')]; }
  box.replaceChildren(h('h2', {}, title), ...lines.filter(Boolean).map((l) => h('p', {}, l)), h('div', { class: 'btn-row' }, go)); box.hidden = false;
}

/** A drone or a track that stands still and is turned with the mouse. */
let solid = false, shown = null;
function still() {
  if (!shown) return;
  const { at, far } = shown, a = orbit.yaw * D, b = orbit.pitch * D, r = far * orbit.far, eye = [at[0] + r * Math.cos(a) * Math.cos(b), at[1] + r * Math.sin(b), at[2] + r * Math.sin(a) * Math.cos(b)];
  if (prefs.tab === 'drones') eye[1] = Math.max(0.02, eye[1]);
  view.draw(aim(eye, at, 40), [...view.gateBodies(-1, false), ...(shown.bodies || [])]);
}

// -- lists and panels -----------------------------------------------------------------------------------------------------------------------------
const row = (id, name, small, here, click, title) => h('button', { class: 'hl-row', 'aria-current': here && 'true', 'data-dr-row': id, title, onclick: click }, h('span', {}, name), h('small', {}, small));
const stat = (value, what, title) => h('div', { title }, h('b', {}, value), h('span', {}, what));
function field(label, input, unit = '', title = '') { return h('label', { class: 'hl-field', title }, h('span', {}, label), input, h('i', {}, unit)); }
function pick(options, value, change_, what) { const e = h('select', { 'data-dr': what }, options.map(([v, t]) => h('option', { value: v, selected: String(v) === String(value) }, t))); e.onchange = () => change_(e.value); return e; }
function tick(label, value, change_, what, title) { const e = h('input', { type: 'checkbox', checked: value, 'data-dr': what }); e.onchange = () => change_(e.checked); return h('label', { class: 'dr-tick', title }, e, label); }
function number(value, change_, what, more = {}) { const e = h('input', { type: 'number', step: 'any', value, 'data-dr': what, ...more }); e.onchange = () => { if (e.value === '') e.value = value; else change_(Number(e.value)); }; return e; }

function bar() {
  $('dr-tabs').replaceChildren(...TABS.map(([id, name]) => h('button', { role: 'tab', 'aria-selected': String(id === prefs.tab), 'data-dr-tab': id, onclick: trying(() => go(id)) }, name)));
  $('dr-drone').replaceChildren(...known.drones.filter((d) => !d.problem).map((d) => h('option', { value: d.id, selected: d.id === prefs.drone }, d.name)));
  $('dr-mode').value = prefs.mode; $('dr-view').value = prefs.view; $('dr-sound').setAttribute('aria-pressed', String(prefs.sound));
  for (const id of ['dr-drone', 'dr-mode', 'dr-view', 'dr-again', 'dr-sound']) $(id).hidden = !flies();
}
function list() {
  const box = $('dr-list'), rows = [], head = (t, ...more) => rows.push(h('header', {}, h('h3', {}, t), more));
  if (prefs.tab === 'lesson') { head('Flying school'); for (const [k, l] of known.lessons.entries()) rows.push(row(l.id, `${k + 1}. ${l.name}`, l.stars ? '★'.repeat(l.stars) : '', l.id === prefs.lesson, trying(async () => { prefs.lesson = l.id; keep(); draw(); await begin(); }), l.text)); }
  else if (['race', 'freestyle', 'free'].includes(prefs.tab)) {
    head('Tracks'); for (const t of known.tracks) if (t.problem) rows.push(row(t.id, t.name, 'damaged', false, () => toast(t.problem, true), t.problem)); else if (prefs.tab !== 'race' || t.gates.length) rows.push(row(t.id, t.name, prefs.tab === 'race' && t.best ? `${num(t.best.time, 2)} s` : prefs.tab === 'freestyle' && t.score ? `${t.score}` : '', t.id === prefs.track[prefs.tab], trying(async () => { prefs.track[prefs.tab] = t.id; prefs.laps = ''; keep(); draw(); await begin(); }), t.text));
  } else if (prefs.tab === 'tracks') {
    head('Tracks', h('button', { id: 'dr-track-new', title: 'An empty track', onclick: trying(async () => { if (await leave()) await edit({ name: 'My track', place: 'meadow', gates: [], things: [] }, true); }) }, 'New'));
    for (const t of known.tracks) rows.push(row(t.id, t.name, t.problem ? 'damaged' : t.own ? 'yours' : '', t.id === from, trying(async () => { if (t.problem) throw new Error(t.problem); if (await leave()) await edit(t, false); }), t.text));
  } else if (prefs.tab === 'drones') { head('Drones'); for (const d of known.drones) rows.push(row(d.id, d.name, d.problem ? 'damaged' : d.own ? 'yours' : '', d.id === build?.id, trying(async () => { if (d.problem) throw new Error(d.problem); if (!changed || await askSure('Leave this drone without saving it?', { ok: 'Leave it' })) await bench(d); }), d.text)); }
  else if (prefs.tab === 'controls') { head('What flies'); const all = pads(); rows.push(row('keys', 'Keyboard', all.length ? '' : 'in use', !pad(), () => toast('The keyboard always works too: click the view, then Space arms'), '')); for (const p of all) rows.push(row(p.id, p.id.replace(/\s*\((Vendor|STANDARD).*/i, ''), p.id === pad().id ? 'in use' : '', p.id === pad().id, () => { use(p.id); draw(); }, p.id)); }
  box.replaceChildren(...rows);
}
function panel() {
  const p = $('dr-form'), scroll = p.scrollTop;
  p.replaceChildren(...({ lesson: lessonPanel, race: flyPanel, freestyle: flyPanel, free: flyPanel, tracks: trackPanel, drones: dronePanel, controls: controlPanel, links: linkPanel }[prefs.tab]() || []).flat(Infinity).filter(Boolean)); p.scrollTop = scroll;
}
function again_(what) { return (v) => { prefs[what] = v; keep(); trying(begin)(); }; }
function lessonPanel() {
  const l = known.lessons.find((q) => q.id === prefs.lesson);
  return [h('h2', {}, l.name), h('p', {}, l.text), h('div', { class: 'hl-stats' }, stat(l.stars ? '★'.repeat(l.stars) : '—', 'stars'), stat(`${l.par} s`, 'for three stars'), stat(l.mode, 'flight mode')), h('p', { class: 'hl-note' }, 'A crash costs a star. The steps begin again after it.'), keyHelp()];
}
function keyHelp() {
  const p = pad();
  return [h('h4', {}, p ? 'Controller' : 'Keys'), p ? h('p', {}, p.id.replace(/\s*\(.*/, ''), '. ', h('button', { 'data-dr': 'to-controls', onclick: trying(() => go('controls')) }, 'Set it up')) : h('table', { class: 'hl-table' }, [['Space', 'arm or disarm'], ['W S', 'climb and sink'], ['A D', 'turn the nose'], ['↑ ↓ ← →', 'tilt forward, back, to the sides'], ['R', 'back to the start'], ['M', 'flight mode'], ['V', 'camera'], ['Esc', 'pause']].map(([k, t]) => h('tr', {}, h('td', {}, h('kbd', {}, k)), h('td', {}, t)))),
    !p && h('p', { class: 'hl-note' }, 'With keys the throttle holds the height by itself. For real practice plug in a gamepad or a radio transmitter (USB joystick mode) and move a stick.')];
}
function flyPanel() {
  const t = trackOf(prefs.track[prefs.tab]) || known.tracks[0], race = prefs.tab === 'race';
  return [h('h2', {}, t.name), h('p', {}, t.text), h('div', { class: 'hl-stats' }, race && stat(t.best ? `${num(t.best.time, 2)} s` : '—', 'your best time'), race && t.best && stat(`${num(t.best.best, 2)} s`, 'best lap then'), prefs.tab === 'freestyle' && stat(t.score || '—', 'your best score'), t.gates.length > 0 && stat(t.gates.length, 'gates'), t.wind > 0 && stat(`${num(t.wind)} m/s`, 'wind')),
    prefs.tab === 'freestyle' && h('p', { class: 'hl-note' }, 'Two minutes. Rolls, flips, spins, power loops, split-S and near misses count; tricks one after another multiply, a crash loses what was not yet banked.'),
    h('h4', {}, 'This flight'),
    race && field('Laps', number(prefs.laps || t.laps, again_('laps'), 'laps', { min: 1, max: 50, step: 1 })),
    race && field('Rival', pick([['', 'none'], ['best', 'your best'], ['easy', 'autopilot, easy'], ['medium', 'autopilot, medium'], ['hard', 'autopilot, hard']], prefs.rival, again_('rival'), 'rival'), '', 'Flies along as a ghost'),
    t.gates.length > 0 && field('Pilot', pick([[0, 'you'], [0.35, 'autopilot, slow'], [0.5, 'autopilot'], [0.65, 'autopilot, fast']], prefs.auto, again_('auto'), 'auto')),
    tick('Battery never empties', prefs.endless, again_('endless'), 'endless'), tick('Unbreakable (does not count)', prefs.unbreakable, again_('unbreakable'), 'unbreakable'), h('button', { 'data-dr': 'edit-track', onclick: trying(async () => { await go('tracks'); await edit(t, false); }) }, 'Open in the track builder'), keyHelp()];
}

// -- the track builder ------------------------------------------------------------------------------------------------------------------------------
let doc = null, scene = null, from = '', chosen = null, dirty = false, past = [], way = null, map = { x: 0, y: 0, k: 9 };
const NEW = { gate: { kind: 'gate' }, double: { kind: 'double' }, dive: { kind: 'dive' }, flag: { kind: 'flag' }, box: { kind: 'box' }, pole: { kind: 'pole' }, tree: { kind: 'tree' } }, KIND = { gate: 'Gate', double: 'Double gate', dive: 'Dive gate', flag: 'Flag', box: 'Box', pole: 'Pole', tree: 'Tree' };
const leave = async () => !dirty || await askSure('Leave this track without saving it?', { ok: 'Leave it' });
async function edit(t, fresh) { doc = structuredClone(t); from = fresh ? '' : t.id; chosen = null; dirty = false; past = []; way = null; await look_(); fit(); list(); panel(); }
/** Take the track as the server understands it. */
async function look_() { const made = (await ask({ do: 'look', track: doc })).track; const { bars, openings, ...rest } = made; doc = { ...rest, own: doc.own }; scene = { bars, openings }; view.show(made); const all = [...made.gates, ...made.things.filter((t) => t.kind !== 'tree')].map((g) => g.at), far = Math.max(8, ...all.map((p) => Math.hypot(...p))); shown = { at: [0, 0, 0], far: made.size ? Math.max(...made.size) * 1.1 : far * 2.4 }; plan(); }
const alter = trying(async (work) => { const old = structuredClone(doc); try { work(doc); await look_(); } catch (error) { doc = old; plan(); panel(); throw error; } past.push(old); past = past.slice(-60); dirty = true; way = null; plan(); panel(); });
const undo = trying(async () => { if (!past.length) return; doc = past.pop(); chosen = null; way = null; dirty = true; await look_(); panel(); });
function put(kind) { const all = NEW[kind] && ['box', 'pole', 'tree'].includes(kind) ? 'things' : 'gates'; const last_ = doc.gates.at(-1), small = doc.place === 'room' ? 0.2 : 1, a = (last_?.yaw || 0) * D, at = all === 'gates' && last_ ? [last_.at[0] + Math.cos(a) * 10 * small, last_.at[1] - Math.sin(a) * 10 * small] : [(map.w / 2 - map.x) / map.k, (map.h / 2 - map.y) / map.k]; alter((d) => { d[all].push({ ...NEW[kind], at: at.map((v) => Math.round(v * 10) / 10), yaw: last_ && all === 'gates' ? last_.yaw : 0 }); chosen = { of: all, n: d[all].length - 1 }; }); }
const the = () => (!chosen ? null : chosen.of === 'start' ? doc.start : doc[chosen.of][chosen.n]);
function fit() {
  const e = $('dr-map'); map.w = e.clientWidth || 600; map.h = e.clientHeight || 400; const p = [doc.start.at, ...doc.gates.map((g) => g.at), ...doc.things.map((t) => t.at), ...(doc.size ? [[doc.size[0] / 2, doc.size[2] / 2], [-doc.size[0] / 2, -doc.size[2] / 2]] : [])], xs = p.map((q) => q[0]), ys = p.map((q) => q[1]), a = Math.min(...xs), b = Math.max(...xs), c = Math.min(...ys), d = Math.max(...ys);
  map.k = clamp(Math.min(map.w / (b - a + 6), map.h / (d - c + 6)), 1.5, 90); map.x = map.w / 2 - ((a + b) / 2) * map.k; map.y = map.h / 2 - ((c + d) / 2) * map.k; plan();
}
function plan() {
  const e = $('dr-map'); if (!doc || prefs.tab !== 'tracks' || solid) return; map.w = e.clientWidth; map.h = e.clientHeight; if (!map.w) return;
  const { k } = map, X = (v) => map.x + v * k, Y = (v) => map.y + v * k, out = [], grid = [1, 2, 5, 10, 20, 50].find((g) => g * k > 24) || 100, is = (of, n) => chosen?.of === of && (of === 'start' || chosen.n === n);
  for (let v = Math.ceil(-map.x / k / grid) * grid; X(v) < map.w; v += grid) out.push(s('line', { x1: X(v), x2: X(v), y1: 0, y2: map.h, class: 'dr-grid' })); for (let v = Math.ceil(-map.y / k / grid) * grid; Y(v) < map.h; v += grid) out.push(s('line', { y1: Y(v), y2: Y(v), x1: 0, x2: map.w, class: 'dr-grid' }));
  if (doc.size) out.push(s('rect', { x: X(-doc.size[0] / 2), y: Y(-doc.size[2] / 2), width: doc.size[0] * k, height: doc.size[2] * k, class: 'dr-wall' }));
  if (doc.gates.length > 1) out.push(s('polygon', { points: scene.openings.map((o) => `${X(o.at[0])},${Y(o.at[2])}`).join(' '), class: 'dr-line' }));
  if (way) out.push(s('polyline', { points: way.map((p) => `${X(p[0])},${Y(p[2])}`).join(' '), class: 'dr-way' }));
  doc.things.forEach((t, n) => { const [l, , w] = t.size, round = t.kind !== 'box'; out.push(s('g', { class: `dr-thing dr-${t.kind} ${is('things', n) ? 'chosen' : ''}`, 'data-of': 'things', 'data-n': n, transform: `translate(${X(t.at[0])} ${Y(t.at[1])}) rotate(${-t.yaw})` }, round ? s('circle', { r: Math.max(4, (l * k) / 2) }) : s('rect', { x: -Math.max(3, (l * k) / 2), y: -Math.max(3, (w * k) / 2), width: Math.max(6, l * k), height: Math.max(6, w * k) }))); });
  doc.gates.forEach((g, n) => {
    const half = g.kind === 'flag' ? 5 : Math.max(6, (g.width * k) / 2), tall = g.kind === 'dive' ? Math.max(6, (g.height * k) / 2) : 0;
    out.push(s('g', { class: `dr-gate ${is('gates', n) ? 'chosen' : ''}`, 'data-of': 'gates', 'data-n': n, transform: `translate(${X(g.at[0])} ${Y(g.at[1])}) rotate(${-g.yaw})` }, s('rect', { class: 'dr-hit', x: -12, y: g.kind === 'flag' && g.side === 'left' ? -34 : -half - 6, width: 30, height: g.kind === 'flag' ? 45 : 2 * half + 12 }), g.kind === 'dive' ? s('rect', { x: -tall, y: -half, width: 2 * tall, height: 2 * half }) : g.kind === 'flag' ? [s('circle', { r: 5 }), s('path', { d: `M0 0V${g.side === 'left' ? -26 : 26}` })] : s('path', { d: `M0 ${-half}V${half}` }), s('path', { class: 'dr-arrow', d: 'M4 0H20M14 -5L20 0L14 5' })), s('text', { x: X(g.at[0]) - 9 * Math.cos(g.yaw * D) - 4, y: Y(g.at[1]) + 9 * Math.sin(g.yaw * D) + 4, class: 'dr-no' }, n + 1));
  });
  out.push(s('g', { class: `dr-start ${is('start') ? 'chosen' : ''}`, 'data-of': 'start', 'data-n': 0, transform: `translate(${X(doc.start.at[0])} ${Y(doc.start.at[1])}) rotate(${-doc.start.yaw})` }, s('circle', { r: 9 }), s('path', { d: 'M-4 -5L6 0L-4 5Z' })));
  const c = the(); if (c) { const a = (c.yaw || 0) * D; out.push(s('g', { class: 'dr-turn', transform: `translate(${X(c.at[0]) + Math.cos(a) * 44} ${Y(c.at[1]) - Math.sin(a) * 44})` }, s('circle', { r: 7 }), s('title', {}, 'Turn it'))); }
  out.push(s('text', { x: 10, y: map.h - 10, class: 'dr-scale' }, `one square: ${grid} m`)); e.replaceChildren(...out);
}
{
  const e = $('dr-map'); let drag = null; const at = (ev) => { const r = e.getBoundingClientRect(); return [ev.clientX - r.left, ev.clientY - r.top]; };
  e.onpointerdown = (ev) => {
    if (!doc) return; const [x, y] = at(ev), hit = ev.target.closest('[data-of]'); e.focus(); e.setPointerCapture(ev.pointerId);
    if (ev.target.closest('.dr-turn')) drag = { turn: true, old: structuredClone(doc) }; else if (hit) { chosen = { of: hit.dataset.of, n: Number(hit.dataset.n) }; drag = { old: structuredClone(doc), x, y, at: [...the().at] }; plan(); panel(); } else { drag = { pan: true, x, y, mx: map.x, my: map.y }; }
  };
  e.onpointermove = (ev) => {
    if (!drag) return; const [x, y] = at(ev), snap = (v) => (ev.altKey ? Math.round(v * 100) / 100 : doc.place === 'room' ? Math.round(v * 10) / 10 : Math.round(v * 2) / 2);
    if (drag.pan) { map.x = drag.mx + x - drag.x; map.y = drag.my + y - drag.y; } else if (drag.turn) { const c = the(), a = Math.atan2(-(y - map.y - c.at[1] * map.k), x - map.x - c.at[0] * map.k) / D; c.yaw = ev.altKey ? Math.round(a) : Math.round(a / 15) * 15; drag.moved = true; } else if (drag.moved || Math.hypot(x - drag.x, y - drag.y) > 3) { drag.moved = true; the().at = [snap(drag.at[0] + (x - drag.x) / map.k), snap(drag.at[1] + (y - drag.y) / map.k)]; }
    plan();
  };
  e.onpointerup = (ev) => { const d = drag; drag = null; if (!d) return; if (d.pan) { if (Math.hypot(at(ev)[0] - d.x, at(ev)[1] - d.y) < 3) { chosen = null; plan(); panel(); } } else if (d.moved) { const now = doc; doc = d.old; alter(() => { doc = now; }); } };
  e.onpointercancel = () => { if (drag?.old) doc = drag.old; drag = null; plan(); };
  e.addEventListener('wheel', (ev) => { ev.preventDefault(); const [x, y] = at(ev), k = clamp(map.k * Math.exp(-ev.deltaY * 0.0015), 1, 200); map.x = x - ((x - map.x) * k) / map.k; map.y = y - ((y - map.y) * k) / map.k; map.k = k; plan(); }, { passive: false });
  e.onkeydown = (ev) => {
    if (!doc) return; const c = the(), step = doc.place === 'room' ? 0.1 : 0.5, moves = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[ev.key];
    if ((ev.ctrlKey || ev.metaKey) && ev.key.toLowerCase() === 'z') undo(); else if (!c || ev.ctrlKey || ev.metaKey || ev.altKey) return; else if (moves) alter(() => { const t = the(); t.at = t.at.map((v, k) => Math.round((v + moves[k] * step) * 100) / 100); }); else if (ev.key === 'Delete' || ev.key === 'Backspace') drop(); else if (ev.key.toLowerCase() === 'q') alter(() => { the().yaw += 15; }); else if (ev.key.toLowerCase() === 'e') alter(() => { the().yaw -= 15; }); else return;
    ev.preventDefault(); ev.stopPropagation();
  };
}
function drop() { if (chosen && chosen.of !== 'start') alter((d) => { d[chosen.of].splice(chosen.n, 1); chosen = null; }); }
function trackPanel() {
  if (!doc) return [];
  const c = the(), set = (key, of) => (v) => alter(() => { (of ? of() : doc)[key] = v; }), num_ = (label, key, unit, more, title) => field(label, number(c[key], set(key, the), `t-${key}`, more), unit, title), size = (k) => (v) => alter(() => { the().size[k] = v; }), name = h('input', { class: 'hl-name', value: doc.name, 'aria-label': 'Name of the track' }); name.onchange = () => set('name')(name.value);
  const one = c && [h('h4', {}, chosen.of === 'start' ? 'Start' : `${KIND[c.kind]}${chosen.of === 'gates' ? ` ${chosen.n + 1} of ${doc.gates.length}` : ''}`), field('Direction', number(c.yaw, set('yaw', the), 't-yaw', { step: 15 }), '°', 'Counted to the left; Q and E on the map turn it'),
    chosen.of === 'gates' && [field('Kind', pick(['gate', 'double', 'dive', 'flag'].map((v) => [v, KIND[v]]), c.kind, (v) => alter(() => { doc.gates[chosen.n] = { kind: v, at: c.at, yaw: c.yaw }; }), 't-kind')), c.width !== undefined && num_('Width', 'width', 'm', { min: 0.2, step: 0.1 }), num_('Height', 'height', 'm', { min: 0.2, step: 0.1 }), c.raise !== undefined && num_('Lower edge', 'raise', 'm', { min: 0, step: 0.5 }, 'Its height over the ground'), c.kind === 'double' && field('Fly through', pick([[0, 'below'], [1, 'above']], c.level, (v) => set('level', the)(Number(v)), 't-level')), c.kind === 'flag' && field('Pass it on its', pick([['left', 'left'], ['right', 'right']], c.side, set('side', the), 't-side')), c.kind === 'dive' && field('Fly through', pick([['', 'downwards'], ['1', 'upwards']], c.up ? '1' : '', (v) => set('up', the)(Boolean(v)), 't-up')),
      h('div', { class: 'btn-row' }, h('button', { 'data-dr': 'earlier', disabled: chosen.n === 0, title: 'Fly it one earlier', onclick: () => alter((d) => { const n = chosen.n; [d.gates[n - 1], d.gates[n]] = [d.gates[n], d.gates[n - 1]]; chosen.n = n - 1; }) }, 'Earlier'), h('button', { 'data-dr': 'later', disabled: chosen.n >= doc.gates.length - 1, title: 'Fly it one later', onclick: () => alter((d) => { const n = chosen.n; [d.gates[n + 1], d.gates[n]] = [d.gates[n], d.gates[n + 1]]; chosen.n = n + 1; }) }, 'Later'), h('button', { 'data-dr': 'drop', onclick: drop }, 'Remove'))],
    chosen.of === 'things' && [['Length', 0], ['Height', 1], ['Width', 2]].filter(([, k]) => c.kind === 'box' || k < 2).map(([t, k]) => field(k === 0 && c.kind !== 'box' ? 'Thickness' : t, number(c.size[k], size(k), `t-size${k}`, { min: 0.02, step: 0.1 }), 'm')), chosen.of === 'things' && [num_('Over the ground', 'raise', 'm', { min: 0, step: 0.5 }), c.kind !== 'tree' && field('Colour', (() => { const e = h('input', { type: 'color', value: c.colour || '#98a0ab', 'data-dr': 't-colour' }); e.onchange = () => set('colour', the)(e.value); return e; })()), h('div', { class: 'btn-row' }, h('button', { 'data-dr': 'drop', onclick: drop }, 'Remove'))]];
  return [name, h('div', { class: 'btn-row' }, h('button', { id: 'dr-track-save', class: 'primary', onclick: trying(saveTrack) }, dirty ? 'Save' : 'Save a copy'), h('button', { id: 'dr-track-try', title: 'Fly it now, saved or not', onclick: trying(tryTrack) }, 'Fly it'), h('button', { id: 'dr-track-prove', disabled: !doc.gates.length, title: 'The autopilot flies it: is every gate reachable in this order?', onclick: trying(prove) }, 'Check'), doc.own && h('button', { id: 'dr-track-drop', onclick: trying(async () => { if (await askSure(`Delete the track “${doc.name}”?\nIts records stay.`, { ok: 'Delete' })) { known = { ...known, ...await ask({ do: 'remove', track: from }) }; await edit(known.tracks[0], false); } }) }, 'Delete')),
    way && h('p', { class: 'hl-note', id: 'dr-proof' }, way.said), h('h4', {}, 'Put on the track'), h('div', { class: 'btn-row dr-put' }, Object.keys(NEW).map((k) => h('button', { 'data-put': k, onclick: () => put(k) }, KIND[k]))), one || h('p', { class: 'hl-note' }, 'Click a gate or a thing on the map to change it; drag it to move it (Alt: without the grid), and its round handle to turn it. Gates are flown in the order of their numbers.'),
    h('h4', {}, 'The place'), field('Place', pick([['meadow', 'meadow'], ['night', 'night, lit gates'], ['hall', 'sports hall'], ['room', 'room (small drones)']], doc.place, (v) => alter((d) => { d.place = v; delete d.size; }), 't-place')), doc.size && [['Length', 0], ['Height', 1], ['Width', 2]].map(([t, k]) => field(t, number(doc.size[k], (v) => alter((d) => { d.size[k] = v; }), `t-room${k}`, { step: 0.5 }), 'm')), field('Laps', number(doc.laps, set('laps'), 't-laps', { min: 1, step: 1 })), !doc.size && [field('Wind', number(doc.wind, set('wind'), 't-wind', { min: 0, step: 0.5 }), 'm/s'), field('from', number(doc.wind_from, set('wind_from'), 't-from', { step: 15 }), '°'), field('Gusts', number(doc.gusts, set('gusts'), 't-gusts', { min: 0, step: 0.5 }), 'm/s')]];
}
async function saveTrack() {
  let name = doc.name; const taken = known.tracks.find((t) => t.name === name || t.id === name);
  if (taken && !(doc.own && taken.id === from && dirty)) { name = await askText({ title: 'Save the track', label: 'Name', value: taken.own || !taken ? `${name} 2` : `My ${name[0].toLowerCase()}${name.slice(1)}`, ok: 'Save' }); if (!name) return; }
  const known_ = known.tracks.find((t) => t.own && t.id === name && t.id !== from); if (known_ && !await askSure(`Replace the track “${name}”?`, { ok: 'Replace' })) return;
  const made = await ask({ do: 'save', track: { ...doc, name } }); known = { ...known, tracks: made.tracks }; await edit(known.tracks.find((t) => t.id === made.saved.id), false); toast(`Saved: ${name}`);
}
async function tryTrack() { const t = structuredClone(doc), kind = t.gates.length ? 'race' : 'free'; if (!dirty && from) prefs.track[kind] = from; prefs.tab = kind; draw(); await begin(dirty || !from ? { track: t } : {}); resume(); }
async function prove() { said('The autopilot flies the track…'); try { const r = await ask({ do: 'prove', track: doc, drone: doc.place === 'room' ? 'whoop' : prefs.drone }); way = r.way; way.said = r.problem ? `The autopilot did not get round. ${r.problem}.` : `It can be flown: the autopilot needs ${num(r.best, 2)} s for its best lap.`; plan(); panel(); } finally { said(''); } }

// -- the workshop -----------------------------------------------------------------------------------------------------------------------------------
let build = null, about = null, curve = null, changed = false;
async function bench(d) { build = structuredClone(d); changed = false; await weigh(); list(); }
const weigh = trying(async () => {
  const made = await ask({ do: 'build', drone: build }), flat = { place: 'room', size: [6, 3, 6], gates: [], things: [], start: { at: [40, 40], yaw: 0 }, bars: [], openings: [] }; build = { ...made.drone, own: build.own, id: build.id }; about = made.about; curve = made.curve;
  const f = known.parts.frame[build.frame], p = known.parts.prop[build.prop], one = { ...build, arm: f.arm / 1000, radius: p.diameter / 2000, body: f.body, ducts: f.ducts };
  view.show(flat); const size = one.arm + one.radius; shown = { at: [0, size * 0.3, 0], far: size * 4.6, bodies: placed(droneBodies(one), [0, size * 0.12, 0], [1, 0, 0, 0]) }; panel();
});
const rebuild = (work) => { const old = structuredClone(build); work(build); changed = true; ask({ do: 'build', drone: build }).then(weigh, (error) => { build = old; panel(); toast(error.message, true); }); };
function dronePanel() {
  if (!build || !about) return [];
  const parts = known.parts, sort = (what) => Object.entries(parts[what]).map(([k, v]) => [k, v.name || k]), name = h('input', { class: 'hl-name', value: build.name, 'aria-label': 'Name of the drone' }); name.onchange = () => rebuild((b) => { b.name = name.value; });
  const three = (of, key, label, title, more) => h('tr', { title }, h('td', {}, label), [0, 1, 2].map((k) => h('td', {}, number(build[of][key][k], (v) => rebuild((b) => { b[of][key][k] = v; }), `${of}-${key}-${k}`, more)))), head = h('tr', {}, h('th', {}), ['Roll', 'Pitch', 'Yaw'].map((t) => h('th', {}, t)));
  const bf = build.rates.kind === 'betaflight', says = bf ? { centre: 'RC rate', most: 'Super rate', expo: 'Expo' } : { centre: 'Centre (°/s)', most: 'Full stick (°/s)', expo: 'Expo' };
  return [name, h('div', { class: 'btn-row' }, h('button', { id: 'dr-build-save', class: 'primary', onclick: trying(saveBuild) }, 'Save'), h('button', { id: 'dr-build-fly', onclick: trying(async () => { if (changed) await saveBuild(); if (changed) return; prefs.drone = build.id; keep(); await go('free'); }) }, 'Fly it'), build.own && h('button', { id: 'dr-build-drop', onclick: trying(async () => { if (await askSure(`Delete the drone “${build.name}”?`, { ok: 'Delete' })) { known = { ...known, ...await ask({ do: 'remove', drone: build.id }) }; if (!droneOf(prefs.drone)) prefs.drone = 'trainer'; keep(); await bench(known.drones[0]); } }) }, 'Delete')),
    about.warning && h('p', { class: 'hl-warn' }, about.warning), h('div', { class: 'hl-stats' }, stat(`${num(about.mass, 0)} g`, 'take-off weight'), stat(`${num(about.ratio)} : 1`, 'thrust to weight'), stat(`${num(about.top_speed, 0)} km/h`, 'top speed'), stat(about.minutes ? `${num(about.minutes)} min` : '—', 'hovering'), stat(about.hover ? `${num(about.hover, 0)} %` : '—', 'throttle to hover'), stat(`${num(about.amps, 0)} A`, 'at full throttle')),
    h('h4', {}, 'Parts'), [['Frame', 'frame'], ['Motors', 'motor'], ['Propellers', 'prop'], ['Battery', 'battery']].map(([t, k]) => field(t, pick(sort(k), build[k], (v) => rebuild((b) => { b[k] = v; }), `b-${k}`), '', parts[k][build[k]].text || '')), field('Camera tilt', number(build.camera_tilt, (v) => rebuild((b) => { b.camera_tilt = v; }), 'b-tilt', { step: 5 }), '°', 'More for fast flight, where the drone leans forward'), field('Load', number(build.payload, (v) => rebuild((b) => { b.payload = v; }), 'b-load', { min: 0, step: 10 }), 'g'), field('Colour', (() => { const e = h('input', { type: 'color', value: build.colour, 'data-dr': 'b-colour' }); e.onchange = () => rebuild((b) => { b.colour = e.value; }); return e; })()),
    h('h4', {}, 'Rates: how fast it turns for a stick'), rates(), field('Kind', pick([['actual', 'Actual rates'], ['betaflight', 'Betaflight rates']], build.rates.kind, (v) => rebuild((b) => { Object.assign(b.rates, v === 'actual' ? { centre: [70, 70, 70], most: [670, 670, 670], expo: [0.5, 0.5, 0.5] } : { centre: [1, 1, 1], most: [0.7, 0.7, 0.7], expo: [0, 0, 0] }, { kind: v }); }), 'b-rates')), h('table', { class: 'hl-table dr-three' }, head, Object.entries(says).map(([k, t]) => three('rates', k, t, '', { step: k === 'expo' || bf ? 0.05 : 10 }))),
    h('details', {}, h('summary', {}, 'Tune (Betaflight numbers)'), h('table', { class: 'hl-table dr-three' }, head.cloneNode(true), [['p', 'P'], ['i', 'I'], ['d', 'D'], ['f', 'Feedforward']].map(([k, t]) => three('tune', k, t, '', { step: 1, min: 0 }))), tick('Airmode', build.tune.airmode, (v) => rebuild((b) => { b.tune.airmode = v; }), 'b-air', 'Full control with the throttle down'), field('Motor idle', number(build.tune.idle, (v) => rebuild((b) => { b.tune.idle = v; }), 'b-idle', { step: 0.5 }), '%'), field('Angle limit', number(build.tune.angle_limit, (v) => rebuild((b) => { b.tune.angle_limit = v; }), 'b-limit', { step: 5 }), '°'))];
}
function rates() { const most = Math.max(...curve.flat()), W = 340, H = 110, top = Math.ceil(most / 200) * 200, colors = ['var(--h-works)', 'var(--h-served)', 'var(--h-waits)']; return h('div', {}, s('svg', { viewBox: `0 0 ${W} ${H + 14}`, class: 'dr-rates', role: 'img', 'aria-label': `Turn rate over the stick, up to ${Math.round(most)} degrees a second` }, [0, 0.5, 1].map((v) => [s('line', { x1: 34, x2: W, y1: H - v * (H - 8), y2: H - v * (H - 8), class: 'dr-grid' }), s('text', { x: 30, y: H - v * (H - 8) + 4, 'text-anchor': 'end' }, v * top)]), curve.map((c, k) => s('polyline', { points: c.map((v, i) => `${34 + (i / 40) * (W - 34)},${H - (v / top) * (H - 8)}`).join(' '), style: `stroke:${colors[k]}`, 'stroke-dasharray': [undefined, '7 4', '2 4'][k] })), s('text', { x: W, y: H + 12, 'text-anchor': 'end' }, 'full stick')), h('div', { class: 'hl-legend' }, ['Roll', 'Pitch', 'Yaw'].map((t, k) => h('span', {}, h('i', { style: `background:${colors[k]}` }), t)))); }
async function saveBuild() {
  let name = build.name; const taken = known.drones.find((d) => d.name === name || d.id === name);
  if (taken && !(build.own && taken.id === build.id)) { name = await askText({ title: 'Save the drone', label: 'Name', value: `My ${name}`, ok: 'Save' }); if (!name) return; }
  const other = known.drones.find((d) => d.own && d.id === name && d.id !== build.id); if (other && !await askSure(`Replace the drone “${name}”?`, { ok: 'Replace' })) return;
  const made = await ask({ do: 'save', drone: { ...build, name } }); known = { ...known, drones: made.drones }; prefs.drone = made.saved.id; keep(); await bench(known.drones.find((d) => d.id === made.saved.id)); toast(`Saved: ${name}`);
}

// -- the controller -----------------------------------------------------------------------------------------------------------------------------------
let learning = null;
const teach = (kind, key, tell) => { const p = pad(); learning?.stop(); said(tell); learning = learn(p, kind === 'switches', (got) => { learning = null; said(''); change(p, (lay) => { lay[kind][key] = got; if (kind === 'sticks') lay.sticks[key] = got; }); draw(); }); };
function controlPanel() {
  const p = pad(); if (!p) return [h('h2', {}, 'Keyboard'), keyHelp(), h('h4', {}, 'Radio transmitter or gamepad'), h('p', {}, 'Plug it in with USB and move a stick: the browser shows a controller only after that. On a radio with EdgeTX or OpenTX choose “USB Joystick (HID)” when it asks.')];
  const lay = layout(p), name = (w) => (!w ? 'not set' : w.button !== undefined ? `button ${w.button + 1}` : `axis ${w.axis + 1}${w.way < 0 ? ', reversed' : ''}`);
  return [h('h2', {}, p.id.replace(/\s*\(.*/, '')), h('h4', {}, 'Sticks'), STICKS.map(([k, t, where]) => h('div', { class: 'hl-field' }, h('span', {}, t), h('span', { class: 'hl-note' }, name(lay.sticks[k])), h('button', { 'data-teach': k, onclick: () => teach('sticks', k, `${t}: push the stick ${where}`) }, 'Set'))),
    h('h4', {}, 'Switches and buttons'), SWITCHES.map(([k, t]) => h('div', { class: 'hl-field' }, h('span', {}, t), h('span', { class: 'hl-note' }, name(lay.switches[k])), h('button', { 'data-teach': k, onclick: () => teach('switches', k, `${t}: flip the switch on, or press the button`) }, 'Set'))),
    tick('The throttle stick springs back to the middle', lay.middle, (v) => { change(p, (l) => { l.middle = v; }); }, 'middle', 'As on a gamepad. The middle is then the throttle that hovers'),
    h('div', { class: 'btn-row' }, h('button', { 'data-dr': 'measure', title: 'For a radio whose sticks do not reach the ends', onclick: () => { measure(p, 8, (left) => said(`Move every stick and switch to all its ends: ${Math.ceil(left)} s`), (range) => { said(''); change(p, (l) => { l.range = range; }); toast(`Measured ${Object.keys(range).length} axes`); }); } }, 'Measure the travel'), h('button', { 'data-dr': 'forget', onclick: () => { forget(p); draw(); } }, 'As it was at first'))];
}
function live() {
  const box = $('dr-page'), p = pad(), key = p ? `pad${p.index}` : 'keys'; if (box.dataset.shows !== key) { box.dataset.shows = key; if (p || box.dataset.had) { list(); panel(); } box.dataset.had = '1'; box.replaceChildren(p ? h('div', { class: 'dr-live' }, h('canvas', { id: 'dr-sticks', 'aria-label': 'The sticks as they are now' }), h('div', { id: 'dr-axes' })) : h('div', { class: 'hl-empty' }, h('h2', {}, 'No controller found'), h('p', {}, 'Plug in a radio transmitter or a gamepad and move a stick. Until then the keyboard flies.'))); }
  if (!p) return; const c = $('dr-sticks'), dpr = window.devicePixelRatio || 1, w = c.clientWidth, hh = c.clientHeight; if (!w) return; c.width = w * dpr; c.height = hh * dpr; const g = c.getContext('2d'), css = getComputedStyle(c), { s: st, on: sw } = look(p, 0.4); g.scale(dpr, dpr);
  const r = Math.min(w / 4.6, hh / 2.5); for (const [cx, a, b, low, side] of [[w * 0.27, st.yaw, st.throttle * 2 - 1, 'Yaw', 'Throttle'], [w * 0.73, st.roll, st.pitch, 'Roll', 'Pitch']]) { g.strokeStyle = css.getPropertyValue('--line'); g.lineWidth = 1; g.strokeRect(cx - r, hh / 2 - r, 2 * r, 2 * r); g.beginPath(); g.moveTo(cx - r, hh / 2); g.lineTo(cx + r, hh / 2); g.moveTo(cx, hh / 2 - r); g.lineTo(cx, hh / 2 + r); g.stroke(); g.beginPath(); g.arc(cx + a * r, hh / 2 - b * r, 9, 0, 7); g.fillStyle = css.getPropertyValue('--accent'); g.fill(); g.fillStyle = css.color; g.font = '12px sans-serif'; g.textAlign = 'center'; g.fillText(low, cx, hh / 2 + r + 16); g.fillText(side, cx, hh / 2 - r - 8); }
  $('dr-axes').replaceChildren(...p.axes.map((v, k) => h('div', { class: 'hl-bar' }, h('span', {}, `Axis ${k + 1}`), h('div', {}, h('i', { style: `width:${clamp((v + 1) * 50, 0, 100)}%` })), h('span', {}, v.toFixed(2)))), h('p', { class: 'hl-note' }, SWITCHES.map(([k, t]) => `${t}: ${sw[k] === null ? 'not set' : (typeof sw[k] === 'number' ? sw[k] > 0.3 : sw[k]) ? 'on' : 'off'}`).join(' · ')));
}

// -- links ---------------------------------------------------------------------------------------------------------------------------------------------
function linkPanel() {
  const t = known.telemetry, set = (more) => trying(async () => { try { known.telemetry = (await ask({ do: 'telemetry', telemetry: { ...known.telemetry, ...more } })).telemetry; } finally { panel(); } })(), to = h('input', { value: t.EndPoint, 'data-dr': 'endpoint', 'data-nobrowse': true }); to.onchange = () => set({ EndPoint: to.value.trim() });
  return [h('h2', {}, 'Telemetry'), h('p', {}, 'Every picture of a flight is sent as a UDP packet laid out like Liftoff’s, so programs made for Liftoff’s telemetry can read it.'), tick('Send telemetry', t.on, (on_) => set({ on: on_ }), 'telemetry'), field('To', to, '', 'This computer or one in the same network'), h('h4', {}, 'In the packet, in this order'), known.fields.map((f) => tick(f, t.StreamFormat.includes(f), (yes) => set({ StreamFormat: yes ? known.fields.filter((q) => q === f || t.StreamFormat.includes(q)) : t.StreamFormat.filter((q) => q !== f) }), `tm-${f}`)),
    h('h2', {}, 'Betaflight'), h('p', {}, 'The flight controller can be Betaflight’s own firmware, built for this computer (', h('code', {}, 'make TARGET=SITL'), '). Start it, set it up in the Betaflight app at ', h('code', {}, 'tcp://127.0.0.1:5761'), ', then choose it here.'), field('Flown by', pick([['', 'the Lab’s controller'], ['0', 'Betaflight on this computer'], ['1', 'Betaflight, instance 1'], ['2', 'Betaflight, instance 2']], prefs.betaflight, (v) => { prefs.betaflight = v; keep(); }, 'betaflight'))];
}
const linkPage = () => { const lines = (t) => h('pre', {}, t); return [h('h2', {}, 'Fly it from your own program'), h('p', {}, 'The same drones and tracks without the page, for controllers and for learning (Gymnasium’s way of calling, no package needed):'), lines('from embeddyn.mechatronics.drones.env import DroneEnv\n\nenv = DroneEnv("oval", "racer")\nseen, info = env.reset(seed=1)\nwhile True:\n    seen, reward, ended, cut, info = env.step([0, 0.05, 0, -0.5])   # roll, pitch, yaw, throttle: each -1 to 1\n    if ended or cut:\n        break'), h('h2', {}, 'Fly it with firmware in an emulated chip'), h('p', {}, 'The example project ', h('code', {}, 'examples/mechatronics/drone/drone.yaml'), ' has a flight controller’s firmware in an emulated STM32F405: gyro over SPI, radio over CRSF, four motor outputs, and this drone round it. Open it in the Design workspace and press Run.'), h('h2', {}, 'Your files'), h('p', {}, 'Tracks, drones, records and the telemetry’s settings: ', h('code', {}, known.folder))]; };

// -- the page ---------------------------------------------------------------------------------------------------------------------------------------------
function draw() {
  bar(); list(); panel(); const map_ = prefs.tab === 'tracks' && !solid, page = ['controls', 'links'].includes(prefs.tab);
  $('dr-stage').hidden = map_ || page; $('dr-map').toggleAttribute('hidden', !map_); $('dr-page').hidden = !page; $('dr-hud').hidden = !flies(); $('dr-solid').hidden = prefs.tab !== 'tracks'; $('dr-solid').setAttribute('aria-pressed', String(solid)); $('dr-undo').hidden = prefs.tab !== 'tracks';
  $('dr-list').hidden = prefs.tab === 'links'; $('dr-body').classList.toggle('dr-wide', prefs.tab === 'links'); delete $('dr-page').dataset.shows; if (prefs.tab === 'links') $('dr-page').replaceChildren(...linkPage()); if (map_) plan(); overlay();
}
async function go(tab) {
  learning?.stop(); learning = null; said(''); prefs.tab = tab; keep(); if (!FLIES.includes(tab)) await end();
  draw();
  if (flies()) await begin(); else if (tab === 'tracks') { if (!doc) await edit(trackOf(prefs.track.race) || known.tracks[0], false); else { await look_(); panel(); } } else if (tab === 'drones') { if (!build) await bench(droneOf(prefs.drone) || known.drones[0]); else await weigh(); }
}
let entered = false;
async function enter() {
  if (entered) { if (prefs.tab === 'tracks') plan(); return; }
  entered = true;
  try {
    known = await ask({ do: 'list' }); if (!droneOf(prefs.drone)) prefs.drone = 'trainer'; for (const k of ['race', 'freestyle', 'free']) if (!trackOf(prefs.track[k])) prefs.track[k] = k === 'race' ? 'oval' : 'field'; if (!known.lessons.some((l) => l.id === prefs.lesson)) prefs.lesson = 'hover'; if (!TABS.some(([k]) => k === prefs.tab)) prefs.tab = 'lesson';
    view ||= new DroneView($('dr-gl')); if (view.flat) $('dr-gl').title = 'Drawn without the graphics card (this window has no WebGL 2): simpler, and without shadows';
    $('dr-body').hidden = false; $('dr-empty').hidden = true; await go(prefs.tab);
  } catch (error) { entered = false; if (!known || !view) { $('dr-body').hidden = true; $('dr-empty').hidden = false; $('dr-why').textContent = error.message; } else toast(error.message, true); }
}

const gl = $('dr-gl');
gl.addEventListener('keydown', (e) => {
  if (!flies() || !flight || e.ctrlKey || e.metaKey || e.altKey) return;
  if (e.code === 'Escape') pause(); else if (!running) { if (e.code !== 'Space' && e.code !== 'Enter' || e.repeat) return; if (flight.frame.crash || flight.done) again(); else resume(); }
  else if (e.code === 'Space') { if (!e.repeat) { hands.armed = !hands.armed; if (!hands.armed) hands.lifted = false; } } else if (e.code === 'KeyR') { if (!e.repeat) again(); } else if (e.code === 'KeyM') { if (!e.repeat) { hands.cycle(); prefs.mode = hands.mode; keep(); bar(); } } else if (e.code === 'KeyV') { if (!e.repeat) nextView(); } else if (KEYS[e.code]) hands.key(e.code, true); else return;
  e.preventDefault(); e.stopPropagation();
});
gl.addEventListener('keyup', (e) => { if (hands.key(e.code, false)) { e.preventDefault(); e.stopPropagation(); } });
gl.addEventListener('blur', () => { hands.release(); if (!pad() && !(Number(prefs.auto) && prefs.tab !== 'lesson')) setTimeout(() => { if (running && document.activeElement !== gl && !$('dr-over').contains(document.activeElement)) { pause(); looked = true; } }, 0); });
const back = () => { if (looked && !running) resume(); else gl.focus(); };                                   // from the toolbar to the flight
document.addEventListener('visibilitychange', () => { if (document.hidden) pause(); });
{ let drag = null; gl.onpointerdown = (e) => { gl.focus(); if (flies()) { if (!running && flight && !flight.frame.crash && !flight.done) resume(); return; } drag = [e.clientX, e.clientY, orbit.yaw, orbit.pitch]; gl.setPointerCapture(e.pointerId); }; gl.onpointermove = (e) => { if (drag) { orbit.yaw = drag[2] + (e.clientX - drag[0]) * 0.4; orbit.pitch = clamp(drag[3] + (e.clientY - drag[1]) * 0.4, 2, 88); } }; gl.onpointerup = gl.onpointercancel = () => { drag = null; }; gl.addEventListener('wheel', (e) => { if (!flies()) { e.preventDefault(); orbit.far = clamp(orbit.far * Math.exp(e.deltaY * 0.001), 0.3, 3); } }, { passive: false }); }
$('dr-drone').onchange = () => { prefs.drone = $('dr-drone').value; keep(); trying(begin)(); };
$('dr-mode').replaceChildren(...MODES.map(([v, t]) => h('option', { value: v }, t))); $('dr-mode').onchange = () => { prefs.mode = hands.mode = $('dr-mode').value; keep(); back(); };
$('dr-view').onchange = () => { prefs.view = $('dr-view').value; chase = null; keep(); back(); };
$('dr-again').onclick = () => { if (flight) again(); else trying(begin)(); };
$('dr-sound').onclick = () => { prefs.sound = !prefs.sound; keep(); if (!prefs.sound) hum.stop(); else if (running) hum.start(); bar(); };
$('dr-solid').onclick = () => { solid = !solid; draw(); }; $('dr-undo').onclick = undo;
$('dr-retry').onclick = trying(enter);
for (const what of ['gamepadconnected', 'gamepaddisconnected']) window.addEventListener(what, () => { if (known && active()) { list(); panel(); overlay(); } });
new ResizeObserver(() => { if (known && active()) plan(); }).observe($('dr-map').parentElement);
new MutationObserver(() => { if (active()) trying(enter)(); else pause(); }).observe($('ws-drone'), { attributes: true, attributeFilter: ['class'] });
on('theme', () => { if (known && active()) plan(); });
if (active()) trying(enter)();
picture();
