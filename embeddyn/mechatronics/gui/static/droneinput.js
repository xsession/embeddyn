// embeddyn Lab: what flies the drone (drone.js): a radio transmitter on USB, a gamepad, or the keyboard.
//
// A radio shows up as a joystick with its channels as axes; a gamepad has the browser's standard layout. Which axis is which stick,
// and which way round, can be taught by moving it. The keyboard has no sticks: keys push them softly, and the throttle holds the height.
const KEY = 'embeddynDroneControls', clamp = (v, a, b) => Math.min(b, Math.max(a, v));
export const STICKS = [['roll', 'Roll', 'to the right'], ['pitch', 'Pitch', 'forward, away from you'], ['yaw', 'Yaw', 'to the right'], ['throttle', 'Throttle', 'all the way up']];
export const SWITCHES = [['arm', 'Arm'], ['mode', 'Flight mode'], ['reset', 'Back to the start'], ['view', 'Camera']];
const PAD = { sticks: { roll: { axis: 2, way: 1 }, pitch: { axis: 3, way: -1 }, yaw: { axis: 0, way: 1 }, throttle: { axis: 1, way: -1 } }, switches: { arm: { button: 0 }, reset: { button: 1 }, mode: { button: 2 }, view: { button: 3 } }, middle: true };
const RADIO = { sticks: { roll: { axis: 0, way: 1 }, pitch: { axis: 1, way: 1 }, throttle: { axis: 2, way: 1 }, yaw: { axis: 3, way: 1 } }, switches: { arm: { axis: 4, way: 1 }, mode: { axis: 5, way: 1 } }, middle: false };

let saved = {};
try { saved = JSON.parse(localStorage.getItem(KEY)) || {}; } catch { /* as new */ }
const keep = () => localStorage.setItem(KEY, JSON.stringify(saved));
export const pads = () => [...(navigator.getGamepads?.() || [])].filter((p) => p && p.connected && p.axes.length >= 4);
export const pad = () => pads().find((p) => p.id === saved.use) || pads()[0] || null;
export function layout(p) { return (saved.pads ||= {})[p.id] ||= structuredClone(p.mapping === 'standard' ? PAD : RADIO); }
export function change(p, work) { work(layout(p)); keep(); }
export function use(id) { saved.use = id; keep(); }
export function forget(p) { delete saved.pads?.[p.id]; keep(); }
/** An axis within the travel that was measured, -1 to 1. */
function axis(p, lay, { axis: n, way }) { const [low, high] = lay.range?.[n] || [-1, 1], v = p.axes[n] ?? 0; return clamp(way * (((v - low) / (high - low || 1)) * 2 - 1), -1, 1); }

/** What a pad's sticks and switches say now, without the memory of a flight: for the picture of the sticks. */
export function look(p, hover = 0.3) {
  const lay = layout(p), s = Object.fromEntries(STICKS.map(([k]) => [k, lay.sticks[k] ? axis(p, lay, lay.sticks[k]) : 0])), t = s.throttle;
  s.throttle = lay.middle ? (t < 0 ? (t + 1) * hover : hover + t * (1 - hover)) : (t + 1) / 2;                           // a stick with a spring rests where the drone hovers
  const on = Object.fromEntries(SWITCHES.map(([k]) => { const w = lay.switches[k]; return [k, !w ? null : w.button !== undefined ? Boolean(p.buttons[w.button]?.pressed) : axis(p, lay, w)]; }));
  return { s, on, lay };
}

/** Wait until something is moved far: {axis, way} or {button}. Call the answer's stop() to give up. */
export function learn(p, buttons, done) {
  const from = [...p.axes], pressed = p.buttons.map((b) => b.pressed); let on = true;
  const step = () => {
    if (!on) return; const now = pads().find((q) => q.id === p.id); if (!now) return requestAnimationFrame(step);
    if (buttons) { const n = now.buttons.findIndex((b, k) => b.pressed && !pressed[k]); if (n >= 0) { on = false; return done({ button: n }); } }
    let best = -1; now.axes.forEach((v, k) => { if (Math.abs(v - from[k]) > (best < 0 ? 0.55 : Math.abs(now.axes[best] - from[best]))) best = k; });
    if (best >= 0) { on = false; return done({ axis: best, way: Math.sign(now.axes[best] - from[best]) }); }
    return requestAnimationFrame(step);
  };
  step(); return { stop: () => { on = false; } };
}

export const KEYS = { KeyW: 'up', KeyS: 'down', KeyA: 'left', KeyD: 'right', ArrowUp: 'fore', ArrowDown: 'back', ArrowLeft: 'rollL', ArrowRight: 'rollR' };
export class Hands {
  constructor() { this.down = new Set(); this.tapped = new Set(); this.reset(); }
  reset(mode = this.mode || 'angle') { this.armed = false; this.mode = mode; this.stick = [0, 0, 0]; this.lifted = false; this.height = null; this.trim = 0; this.was = {}; this.wait = true; }
  key(code, on) { if (!KEYS[code]) return false; if (on) { this.down.add(KEYS[code]); this.tapped.add(KEYS[code]); } else this.down.delete(KEYS[code]); return true; }
  release() { this.down.clear(); this.tapped.clear(); }
  cycle() { this.mode = { angle: 'horizon', horizon: 'acro', acro: 'angle' }[this.mode]; }

  /** {sticks, arm, mode, from, reset, view}: for the next ``dt`` seconds, with the state of the flight that is seen. */
  read(dt, frame, hover) {
    const p = pad(), out = { reset: false, view: false };
    if (p) {
      const { s, on } = look(p, hover), pressed = (k) => { const now = typeof on[k] === 'number' ? on[k] > 0.3 : Boolean(on[k]), hit = now && !this.was[k]; this.was[k] = now; return hit; };
      if (typeof on.arm === 'number') { const now = on.arm > 0.3; if (!now) this.wait = false; this.armed = now && !this.wait; } else if (pressed('arm')) this.armed = !this.armed;       // a switch that is on at the start has to go off first
      if (typeof on.mode === 'number') this.mode = on.mode < -0.4 ? 'acro' : on.mode < 0.4 ? 'horizon' : 'angle'; else if (pressed('mode')) this.cycle();
      out.reset = pressed('reset'); out.view = pressed('view');
      if (!this.down.size && !this.keys) return { ...out, sticks: [s.roll, s.pitch, s.yaw, this.pull(s.throttle, p, frame)], arm: this.armed, mode: this.mode, from: 'pad' };
    }
    const tapped = this.tapped; this.tapped = new Set(); const has = (k) => this.down.has(k) || tapped.has(k),                  // a tap between two pictures counts too
      want = [(has('rollR') ? 1 : 0) - (has('rollL') ? 1 : 0), (has('fore') ? 1 : 0) - (has('back') ? 1 : 0), (has('right') ? 1 : 0) - (has('left') ? 1 : 0)].map((v, k) => v * (k === 2 ? 0.55 : this.mode === 'angle' ? 0.6 : 0.65));
    this.stick = this.stick.map((v, k) => v + clamp(want[k] - v, -dt * 5, dt * 5));
    if (has('up') && this.armed && frame?.armed) this.lifted = true;                                             // not before the motors run: with the throttle up it would not arm
    if (frame && this.lifted && has('down') && frame.x[1] < 0.35) this.lifted = false;                                    // down on the ground: it rests
    let throttle = 0;
    if (this.lifted && frame) {
      const moves = has('up') || has('down'); if (moves) this.height = null; else if (this.height === null && Math.abs(frame.v[1]) < 0.6) this.height = frame.x[1];
      const climb = has('up') ? 3 : has('down') ? -2 : this.height === null ? 0 : clamp((this.height - frame.x[1]) * 1.6, -2, 2), [, x, , z] = frame.q, upright = 1 - 2 * (x * x + z * z), share = hover / Math.max(0.55, Math.sqrt(Math.max(0, upright)));
      const miss = climb - frame.v[1]; if (Math.abs(miss) < 2.5 && frame.x[1] > 0.1) this.trim = clamp(this.trim + miss * hover * 0.5 * dt, -0.5 * hover, 0.5 * hover);                       // what the hover throttle is off by: the battery, the tilt
      throttle = clamp(upright < 0.1 ? hover * 0.5 : share + this.trim + miss * hover * 0.35, 0, 1);
    }
    return { ...out, sticks: [...this.stick, throttle], arm: this.armed, mode: this.mode, from: 'keys' };
  }

  /** A stick with a spring never rests at zero: it counts as zero until the drone is armed and the stick was moved up. */
  pull(value, p, frame) {
    if (!layout(p).middle) return value;
    if (!this.armed) { this.lifted = false; return 0; }
    if (!this.lifted && frame?.armed && axis(p, layout(p), layout(p).sticks.throttle) > 0.12) this.lifted = true;
    if (this.lifted && value < 0.02 && frame && frame.x[1] < 0.35) this.lifted = false;
    return this.lifted ? value : 0;
  }
}
/** The travel of every axis over the next seconds, as {axis: [low, high]}. */
export function measure(p, seconds, tell, done) {
  const range = p.axes.map((v) => [v, v]), end = performance.now() + seconds * 1000;
  const step = () => {
    const now = pads().find((q) => q.id === p.id), left = (end - performance.now()) / 1000;
    now?.axes.forEach((v, k) => { range[k] = [Math.min(range[k][0], v), Math.max(range[k][1], v)]; });
    if (left > 0) { tell(left); requestAnimationFrame(step); } else done(Object.fromEntries(range.map((r, k) => [k, r]).filter(([, [a, b]]) => b - a > 0.8)));
  };
  step();
}
