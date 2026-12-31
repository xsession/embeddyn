// Canvas plots of the RF design page: curves over frequency or power, the Smith chart, and a tooltip that follows the pointer.
const css = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
export const COLORS = ['#e3a12f', '#3fa7d6', '#4caf6a', '#d65cc0', '#8e7bea', '#e5714d', '#5bc8c0', '#a8a13a'];
const PREFIX = [[1e12, 'T'], [1e9, 'G'], [1e6, 'M'], [1e3, 'k'], [1, ''], [1e-3, 'm'], [1e-6, 'µ'], [1e-9, 'n'], [1e-12, 'p'], [1e-15, 'f']];
export function eng(v, unit = '', digits = 4) {
  if (v == null || !Number.isFinite(v)) return '–';
  if (v === 0) return `0 ${unit}`.trim();
  const [scale, prefix] = PREFIX.find(([s]) => Math.abs(v) >= s * 0.99995) || PREFIX.at(-1);
  return `${Number((v / scale).toPrecision(digits))} ${prefix}${unit}`.trim();
}
export const num = (v, digits = 2) => (v == null || !Number.isFinite(v) ? '–' : v.toFixed(digits));

function surface(canvas) {
  const r = canvas.getBoundingClientRect(), d = window.devicePixelRatio || 1;
  if (r.width < 40 || r.height < 40) return null;
  canvas.width = Math.round(r.width * d); canvas.height = Math.round(r.height * d);
  const g = canvas.getContext('2d');
  g.scale(d, d);
  g.font = `10px ${css('--mono')}`;
  return { g, w: r.width, h: r.height };
}
export function ticks(lo, hi, count) {
  const raw = (hi - lo) / Math.max(count, 1), p = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * p).find((s) => s >= raw) || p;
  const out = [];
  for (let v = Math.ceil(lo / step - 1e-9) * step; v <= hi + step * 1e-9; v += step) out.push(Math.abs(v) < step * 1e-9 ? 0 : v);
  return out;
}
export function tip(text, e) {
  const t = document.getElementById('rfd-tip');
  if (t.parentElement !== document.body) document.body.append(t);           // it is used outside its workspace, too
  t.classList.toggle('hidden', !text);
  if (!text) return;
  t.textContent = text;
  t.style.left = `${Math.min(e.clientX + 14, innerWidth - t.offsetWidth - 6)}px`;
  t.style.top = `${Math.min(e.clientY + 14, innerHeight - t.offsetHeight - 6)}px`;
}

/** series: {x, y, color, name, right, dash, faint}; limits: {from, to, value, op, right}; right: a second axis. */
export function plot(canvas, { series, limits = [], xunit = 'Hz', ylabel = 'dB', y2label = '', log = false, ylo, yhi, marker, onpick, xname, ytext }) {
  const s = surface(canvas);
  if (!s) return;
  const { g, w, h } = s, right = series.some((c) => c.right);
  const a = { x: 46, y: 8, w: w - 56 - (right ? 38 : 0), h: h - 34 };
  const xs = series.flatMap((c) => c.x).filter(Number.isFinite);
  g.fillStyle = css('--muted');
  if (!xs.length) { g.fillText('No curve yet', 12, 20); return; }
  const X = [xs.reduce((p, q) => Math.min(p, q)), xs.reduce((p, q) => Math.max(p, q))];
  if (X[0] === X[1]) { X[0] -= 1; X[1] += 1; }
  const range = (side) => {
    const v = [...series.filter((c) => !!c.right === side).flatMap((c) => c.y), ...limits.filter((l) => !!l.right === side).map((l) => l.value)].filter((q) => q != null && Number.isFinite(q));
    if (!v.length) return [0, 1];
    let lo = v.reduce((p, q) => Math.min(p, q)), hi = v.reduce((p, q) => Math.max(p, q));
    if (!side) { lo = ylo != null ? Math.max(lo, ylo) : lo; hi = yhi != null ? Math.min(hi, yhi) : hi; }
    const pad = Math.max((hi - lo) * 0.06, 1e-9 + Math.abs(hi) * 1e-6, hi === lo ? 1 : 0);
    return [lo - pad, hi + pad];
  };
  const Y = range(false), Y2 = range(true);
  const px = (v) => a.x + (log ? Math.log(v / X[0]) / Math.log(X[1] / X[0]) : (v - X[0]) / (X[1] - X[0])) * a.w;
  const py = (v, side) => { const r = side ? Y2 : Y; return a.y + (1 - (v - r[0]) / (r[1] - r[0])) * a.h; };
  g.lineWidth = 1; g.strokeStyle = css('--line');
  g.textBaseline = 'middle'; g.textAlign = 'right';
  for (const v of ticks(...Y, Math.floor(a.h / 34))) { const y = Math.round(py(v)) + .5; g.beginPath(); g.moveTo(a.x, y); g.lineTo(a.x + a.w, y); g.stroke(); g.fillText(ytext ? ytext(v) : Number(v.toPrecision(6)), a.x - 4, y); }
  if (right) { g.textAlign = 'left'; for (const v of ticks(...Y2, Math.floor(a.h / 34))) g.fillText(Number(v.toPrecision(5)), a.x + a.w + 4, py(v, true)); }
  g.textAlign = 'center'; g.textBaseline = 'top';
  const xt = log ? Array.from({ length: 16 }, (_, i) => 10 ** i).flatMap((d) => [d, 2 * d, 5 * d]).filter((v) => v >= X[0] && v <= X[1]) : ticks(...X, Math.floor(a.w / 78));
  for (const v of xt) { const x = Math.round(px(v)) + .5; g.beginPath(); g.moveTo(x, a.y); g.lineTo(x, a.y + a.h); g.stroke(); g.fillText(eng(v, xunit === 'Hz' ? '' : '', 3), x, a.y + a.h + 3); }
  g.textAlign = 'right'; g.fillText(xname || xunit, a.x + a.w, a.y + a.h + 14);
  g.textAlign = 'left'; g.fillText(ylabel, a.x + 4, a.y + 2);
  if (right) { g.textAlign = 'right'; g.fillText(y2label, a.x + a.w - 4, a.y + 2); }
  g.save(); g.beginPath(); g.rect(a.x, a.y, a.w, a.h); g.clip();
  for (const l of limits) {                                                       // the forbidden side of a goal is shaded
    const x0 = px(Math.max(l.from, X[0])), x1 = px(Math.min(l.to, X[1])), y = py(l.value, l.right);
    if (x1 < x0) continue;
    g.fillStyle = l.met === false ? 'rgba(229,72,77,.22)' : 'rgba(76,175,106,.13)';
    if (l.op === '<') g.fillRect(x0, a.y, Math.max(x1 - x0, 2), y - a.y); else if (l.op === '>') g.fillRect(x0, y, Math.max(x1 - x0, 2), a.y + a.h - y);
    g.strokeStyle = l.met === false ? css('--err') : css('--ok'); g.lineWidth = 1.5;
    g.beginPath(); g.moveTo(x0, y); g.lineTo(Math.max(x1, x0 + 2), y); g.stroke();
  }
  if (marker != null && marker >= X[0] && marker <= X[1]) { g.strokeStyle = css('--accent2'); g.lineWidth = 1; g.setLineDash([4, 3]); g.beginPath(); g.moveTo(px(marker), a.y); g.lineTo(px(marker), a.y + a.h); g.stroke(); g.setLineDash([]); }
  for (const c of series) {
    g.strokeStyle = c.color; g.globalAlpha = c.faint ? .28 : 1; g.lineWidth = c.faint ? 1 : 1.8; g.setLineDash(c.dash ? [5, 4] : []);
    g.beginPath();
    let pen = false;
    c.x.forEach((v, i) => { const q = c.y[i]; if (q == null || !Number.isFinite(q)) { pen = false; return; } const x = px(v), y = Math.max(-1e4, Math.min(1e4, py(q, c.right))); if (pen) g.lineTo(x, y); else g.moveTo(x, y); pen = true; });
    g.stroke();
  }
  g.restore(); g.globalAlpha = 1; g.setLineDash([]);
  const at = (e) => { const r = canvas.getBoundingClientRect(), t = (e.clientX - r.left - a.x) / a.w; return t < 0 || t > 1 ? null : log ? X[0] * (X[1] / X[0]) ** t : X[0] + t * (X[1] - X[0]); };
  canvas.onpointermove = (e) => {
    const v = at(e);
    if (v == null) return tip('');
    const lines = series.filter((c) => c.name && !c.faint).map((c) => { let k = 0; for (let i = 1; i < c.x.length; i++) if (Math.abs(c.x[i] - v) < Math.abs(c.x[k] - v)) k = i; return `${c.name.padEnd(9)} ${ytext ? ytext(c.y[k]) : num(c.y[k], 3)}`; });
    tip([xunit === 'Hz' ? eng(v, 'Hz', 5) : `${num(v)} ${xunit}`, ...lines].join('\n'), e);
  };
  canvas.onpointerleave = () => tip('');
  canvas.onclick = (e) => { const v = at(e); if (v != null) onpick?.(v); };
  canvas.style.cursor = onpick ? 'crosshair' : 'default';
}

/** curves: {re, im, color, name, f}; circles: {c, r, color, name, inside?}; points: {g, color, name}; contours: {lines, color, name}. */
export function smith(canvas, { curves = [], circles = [], points = [], contours = [], z0 = 50, shade = [], onpick }) {
  const s = surface(canvas);
  if (!s) return;
  const { g, w, h } = s, R = Math.max(20, Math.min(w, h) / 2 - 14), cx = w / 2, cy = h / 2;
  const X = (re) => cx + re * R, Yp = (im) => cy - im * R;
  g.save(); g.beginPath(); g.arc(cx, cy, R, 0, 7); g.clip();
  for (const c of shade) {                                                          // where the terminations make the circuit oscillate
    g.fillStyle = 'rgba(229,72,77,.16)'; g.beginPath();
    if (c.stable_inside) g.rect(0, 0, w, h);
    g.arc(X(c.c[0]), Yp(c.c[1]), c.r * R, 0, 7, true); g.fill('evenodd');
  }
  g.strokeStyle = css('--line'); g.lineWidth = 1;
  for (const r of [.2, .5, 1, 2, 5]) { g.beginPath(); g.arc(X(r / (1 + r)), cy, R / (1 + r), 0, 7); g.stroke(); }
  for (const x of [.2, .5, 1, 2, 5]) for (const t of [1, -1]) { g.beginPath(); g.arc(X(1), Yp(t / x), R / x, 0, 7); g.stroke(); }
  g.beginPath(); g.moveTo(cx - R, cy); g.lineTo(cx + R, cy); g.stroke();
  g.fillStyle = css('--muted'); g.textBaseline = 'bottom'; g.textAlign = 'center';
  for (const r of [.2, .5, 1, 2, 5]) g.fillText(Number((r * z0).toPrecision(3)), X((r - 1) / (r + 1)), cy - 1);
  for (const c of contours) { g.strokeStyle = c.color; g.lineWidth = c.wide ? 2 : 1.2; g.beginPath(); for (const [p, q] of c.lines) { g.moveTo(X(p[0]), Yp(p[1])); g.lineTo(X(q[0]), Yp(q[1])); } g.stroke(); }
  for (const c of circles) { g.strokeStyle = c.color; g.lineWidth = 1.3; g.setLineDash(c.dash ? [5, 4] : []); g.beginPath(); g.arc(X(c.c[0]), Yp(c.c[1]), c.r * R, 0, 7); g.stroke(); g.setLineDash([]); if (c.name) { g.fillStyle = c.color; g.fillText(c.name, X(c.c[0]), Yp(c.c[1] + c.r) - 1); } }
  for (const c of curves) { g.strokeStyle = c.color; g.lineWidth = 1.8; g.setLineDash(c.dash ? [5, 4] : []); g.beginPath(); c.re.forEach((v, i) => (i ? g.lineTo(X(v), Yp(c.im[i])) : g.moveTo(X(v), Yp(c.im[i])))); g.stroke(); g.setLineDash([]); }
  g.restore();
  g.strokeStyle = css('--muted'); g.lineWidth = 1.2; g.beginPath(); g.arc(cx, cy, R, 0, 7); g.stroke();
  for (const p of points) { g.fillStyle = p.color; g.beginPath(); g.arc(X(p.g[0]), Yp(p.g[1]), 4, 0, 7); g.fill(); g.textAlign = X(p.g[0]) > cx ? 'right' : 'left'; g.fillText(p.name || '', X(p.g[0]) + (X(p.g[0]) > cx ? -7 : 7), Yp(p.g[1]) + 4); }
  const gamma = (e) => { const r = canvas.getBoundingClientRect(); return [(e.clientX - r.left - cx) / R, (cy - (e.clientY - r.top)) / R]; };
  canvas.onpointermove = (e) => {
    const [u, v] = gamma(e);
    if (u * u + v * v > 1) return tip('');
    const d = (1 - u) ** 2 + v * v, zr = z0 * (1 - u * u - v * v) / d, zi = z0 * 2 * v / d;
    let best = null, gap = .0025;
    for (const c of curves) c.re.forEach((q, i) => { const t = (q - u) ** 2 + (c.im[i] - v) ** 2; if (t < gap) { gap = t; best = `${c.name} at ${eng(c.f[i], 'Hz', 5)}`; } });
    tip([best, `Z ${num(zr, 1)} ${zi < 0 ? '−' : '+'} j${num(Math.abs(zi), 1)} Ω`, `Γ ${num(Math.hypot(u, v), 3)} ∠ ${num(Math.atan2(v, u) * 180 / Math.PI, 1)}°`].filter(Boolean).join('\n'), e);
  };
  canvas.onpointerleave = () => tip('');
  canvas.onclick = (e) => { const p = gamma(e); if (Math.hypot(...p) < 1) onpick?.(p); };
}
