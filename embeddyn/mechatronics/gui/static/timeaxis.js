// A horizontal time axis that can be zoomed: where the ticks go, what they are called, and the window that is seen.
// No page in here: the Analyzer's lanes draw with it, and tests/mechatronics/test_timeaxis.py runs it alone.

/** The step of a tick, a round 1, 2 or 5 of its decade: the smallest that keeps ticks at least `room` pixels apart. */
export function tickStep(span, width, room = 90) {
  const least = (span * room) / Math.max(1, width), decade = 10 ** Math.floor(Math.log10(least));
  return [1, 2, 5, 10].map((k) => k * decade).find((s) => s >= least * (1 - 1e-9));
}
/** Ticks of the window [t0, t1]: every multiple of the step in it. */
export function ticks(t0, t1, step) {
  const out = [], first = Math.ceil(t0 / step - 1e-6), last = Math.floor(t1 / step + 1e-6);
  for (let k = first; k <= last && out.length < 500; k++) out.push(k * step);
  return out;
}
/** A time with just the digits that tell ticks `step` apart; s, ms or µs, as the whole window has it. */
export function stamp(t, step, unit = unitOf(t, step)) {
  const [name, factor] = UNITS.find(([n]) => n === unit), digits = Math.max(0, Math.min(9, -Math.floor(Math.log10(step * factor) + 1e-9)));
  const text = (t * factor).toFixed(digits);
  return `${/^-0\.?0*$/.test(text) ? text.slice(1) : text} ${name}`;
}
const UNITS = [['s', 1], ['ms', 1e3], ['µs', 1e6]];
/** The unit a window reads best in: by its far end. */
export const unitOf = (t1, step) => (Math.abs(t1) >= 1 || step >= 0.1 ? 's' : Math.abs(t1) >= 1e-3 ? 'ms' : 'µs');
/** A length of time in words: 12.5 µs, 3.2 ms, 1.45 s. */
export function lasting(dt) {
  const a = Math.abs(dt), [name, factor] = a >= 1 || a === 0 ? UNITS[0] : a >= 1e-3 ? UNITS[1] : UNITS[2];
  return `${Number((dt * factor).toPrecision(4))} ${name}`;
}

export const CLOSEST = 1e-6;                    // no closer than a window of a microsecond
/** The window kept in `whole` and not narrower than CLOSEST; null when it is all of it. */
export function bounded([t0, t1], [w0, w1]) {
  const span = Math.max(CLOSEST, Math.min(t1 - t0, w1 - w0));
  if (span >= (w1 - w0) * (1 - 1e-9)) return null;
  const from = Math.max(w0, Math.min(w1 - span, t0));
  return [from, from + span];
}
/** `factor` times as much time in the window, with the time `at` staying where it is. */
export const zoomed = ([t0, t1], factor, at) => {
  const span = Math.max(CLOSEST, (t1 - t0) * factor), share = (at - t0) / (t1 - t0);
  return [at - share * span, at + (1 - share) * span];
};
