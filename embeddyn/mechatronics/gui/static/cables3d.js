// The cables of a mechanism in the 3-D views (leads.py, view()): flat cables with their coloured cores, their plugs, the
// ties that hold them. Over a joint a cable has the very shape its life is worked out from (flexlife.py), for where the joint
// stands now. A cable that wears turns orange, and red; one that has cracked is drawn in two pieces.
import { motion, moved, direction } from './bodymodel.js';
import { forget, usable } from './gl3d.js';
import { apply, BOX, cross, dot, I, mul, normalize, rgb, sub, tube } from './render3d.js';

const mix = (a, b, t) => a.map((c, k) => c + (b[k] - c) * t);
const plus = (a, b, k = 1) => a.map((c, i) => c + b[i] * k);
const size = (v) => Math.hypot(...v);

/** Where the cable runs from place a to place b: [{p, across, lane}], millimetres. */
function run(solved, section, a, b, at, stand, own) {
  const [p, q] = [a, b].map((e) => moved(at[e.rides] || at[''], e.at)), [v, w] = [a, b].map((e) => direction(at[e.rides] || at[''], e.way));
  let [c, d] = [a, b].map((e) => direction(at[e.rides] || at[''], e.across));
  if (dot(c, d) < 0) d = d.map((x) => -x);
  const far = size(sub(q, p)), out = [];
  const put = (point, t) => out.push({ p: point, across: normalize(mix(c, d, t)), lane: a.lane + (b.lane - a.lane) * t });
  if (section.pin === undefined) {                                   // the same curve as laid() in leads.py
    const n = own ? 14 : 6;
    for (let k = 0; k <= n; k++) {
      const t = k / n, t2 = t * t, t3 = t2 * t;
      put([0, 1, 2].map((i) => (2 * t3 - 3 * t2 + 1) * p[i] + (t3 - 2 * t2 + t) * far * v[i] + (3 * t2 - 2 * t3) * q[i] + (t3 - t2) * far * w[i]), t);
    }
    return out;
  }
  const bend = solved.bends[section.bend], span = section.to - section.from;
  // a loop over two slides stays in the plane through its ends, and how far they are apart says how it is bent
  const away = section.loop ? plus(sub(q, p), v, -dot(sub(q, p), v)) : null, place = away ? size(away) : stand[section.pin];
  const x = Math.max(0, Math.min(bend.length - 1, ((place - section.from) / span) * (bend.length - 1)));
  const k = Math.min(Math.floor(x), bend.length - 2), one = bend[k], two = bend[k + 1], part = x - k;
  if ((!one && !two) || far >= section.length + 0.05) { for (let i = 0; i <= 8; i++) put(mix(p, q, i / 8), i / 8); return out; }      // pulled tight
  const axis = away && size(away) > 1e-6 ? normalize(cross(v, away)) : direction(at[a.rides] || at[''], section.axis), along = normalize(plus(v, axis, -dot(v, axis))), up = cross(axis, along);
  const off = dot(sub(q, p), axis), angles = (one || two).map((_, i) => ((one || two)[i] + ((two || one)[i] - (one || two)[i]) * (one && two ? part : 0)) / 1000);
  const step = section.length / angles.length, line = [[...p]];
  for (const t of angles) line.push(plus(plus(line.at(-1), along, Math.cos(t) * step), up, Math.sin(t) * step));
  const last = line.length - 1, miss = sub(plus(q, axis, -off), line[last]);                     // between two places it was worked out for: a hair
  line.forEach((point, i) => put(plus(plus(point, miss, i / last), axis, (off * i) / last), i / last));
  return out;
}

/** Many round cores in one mesh. */
class Bunch {
  constructor() { this.data = []; this.index = []; this.low = [Infinity, Infinity, Infinity]; this.high = [-Infinity, -Infinity, -Infinity]; }
  add(points, radius, sides = 6) {
    const first = this.data.length / 9;
    points.forEach(({ p, side, up }, k) => {
      for (let i = 0; i < sides; i++) {
        const t = (i / sides) * 2 * Math.PI, c = Math.cos(t), s = Math.sin(t), n = [0, 1, 2].map((j) => side[j] * c + up[j] * s);
        for (let j = 0; j < 3; j++) { const x = p[j] + n[j] * radius; this.low[j] = Math.min(this.low[j], x); this.high[j] = Math.max(this.high[j], x); this.data.push(x); }
        this.data.push(0, 0, 0, ...n);
        if (k) { const o = first + (k - 1) * sides, q = first + k * sides, j = (i + 1) % sides; this.index.push(o + i, o + j, q + j, o + i, q + j, q + i); }
      }
    });
  }
  mesh() { return { raw: true, data: new Float32Array(this.data), index: new Uint32Array(this.index), box: [this.low, this.high] }; }
}

/** A drag chain round a cable: two side plates and a bridge for every link, `wide` mm across. */
function links(points, wide, block) {
  const high = wide * 0.72, pitch = wide * 0.8, along = [0];
  for (let k = 1; k < points.length; k++) along.push(along[k - 1] + size(sub(points[k].p, points[k - 1].p)));
  const whole = along.at(-1), n = Math.max(3, Math.round(whole / pitch)), at = (s) => {
    let k = 1; while (k < points.length - 1 && along[k] < s) k++;
    return mix(points[k - 1].p, points[k].p, Math.max(0, Math.min(1, (s - along[k - 1]) / Math.max(1e-6, along[k] - along[k - 1]))));
  };
  for (let i = 0; i < n; i++) {
    const a = at((i * whole) / n), b = at(((i + 1) * whole) / n), x = normalize(sub(b, a)), across = points[0].across, z = normalize(plus(across, x, -dot(across, x))), y = cross(z, x), middle = mix(a, b, 0.5), long = size(sub(b, a));
    for (const s of [-1, 1]) block(plus(middle, z, (s * (wide - 2)) / 2), x, y, z, [long * 0.94, high, 2], '#1b1c1f', { mat: 'rubber' });
    for (const s of [-1, 1]) block(plus(middle, y, (s * (high - 1.6)) / 2), x, y, z, [long * 0.42, 1.6, wide - 3], '#232529', { mat: 'rubber' });
  }
}

const drawn = new WeakMap();                                         // owner -> {key, bodies, meshes}: made again only when something moved
/** The cables as bodies for paint(): {bodies, broken: [{name, feeds, p}]}. `owner` is any object that lives as long as the view of
 *  them; `left(name)` says how much of a cable's life is left, 0 … 1, or null when nobody knows. */
export function cableBodies(owner, solved, at, values, base = I(), left = () => null) {
  if (!solved.cables?.length) return { bodies: [], broken: [] };
  const own = usable(), lives = solved.cables.map((c) => (c.wears ? left(c.name) : null)), key = JSON.stringify([values, lives.map((l) => l === null ? l : Math.round(l * 50)), base, own]), had = drawn.get(owner);
  if (had?.solved === solved && had.key === key) return had;
  had?.meshes.forEach(forget);
  let stand;
  try { stand = motion(solved, values); } catch { stand = Object.fromEntries(solved.joints.map((j) => [j.id, 0])); }
  const bunches = new Map(), bodies = [], broken = [], world = (p) => apply(base, p.map((c) => c / 1000));
  const turned = (v) => sub(apply(base, v), apply(base, [0, 0, 0]));
  const block = (p, x, y, z, dims, color, more = {}) => bodies.push({ mesh: BOX, m: mul(base, [...x.map((c) => (c * dims[0]) / 1000), 0, ...y.map((c) => (c * dims[1]) / 1000), 0, ...z.map((c) => (c * dims[2]) / 1000), 0, ...p.map((c) => c / 1000), 1]), color: rgb(color), bevel: 0.0004, ...more });
  solved.cables.forEach((cable, number) => {
    const n = cable.colors.length, thick = cable.thick, life = lives[number], gone = life !== null && life <= 0;
    const worst = gone ? cable.sections.reduce((b, s, k) => (s.pin !== undefined && (b < 0 || spread(solved, s) > spread(solved, cable.sections[b])) ? k : b), -1) : -1;
    cable.sections.forEach((section, j) => {
      const points = run(solved, section, cable.places[j], cable.places[j + 1], at, stand, own), last = points.length - 1;
      const rails = points.map(({ p, across, lane }, k) => {
        const tangent = normalize(sub(points[Math.min(k + 1, last)].p, points[Math.max(k - 1, 0)].p)), side = normalize(plus(across, tangent, -dot(across, tangent))), up = cross(side, tangent);
        return { p: plus(p, up, lane * thick * 1.1), side, up };
      });
      if (section.chain && points.length > 2) links(points, section.chain, block);
      const tint = section.pin === undefined || life === null ? 0 : Math.round(Math.max(0, Math.min(1, (0.9 - life) / 0.9)) * 5) / 5;
      const pieces = j === worst ? [rails.slice(0, Math.ceil(last / 2)), rails.slice(Math.floor(last / 2) + 2)] : [rails];
      if (j === worst) broken.push({ name: cable.name, feeds: cable.feeds, p: world(rails[Math.round(last / 2)].p) });
      for (const piece of pieces) {
        if (piece.length < 2) continue;
        cable.colors.forEach((hex, c) => {
          const color = tint ? mix(rgb(hex), tint < 0.7 ? [255, 150, 20] : [235, 30, 30], 0.35 + 0.6 * tint).map(Math.round) : rgb(hex), name = color.join();
          const line = piece.map((r) => ({ p: world(plus(r.p, r.side, (c - (n - 1) / 2) * thick)), side: turned(r.side), up: turned(r.up) }));
          if (!own) { if (c === (n >> 1)) bodies.push({ mesh: tube(line.map((q) => q.p), (thick * Math.sqrt(n)) / 2000, 4), m: I(), color }); return; }
          if (!bunches.has(name)) bunches.set(name, { color, bunch: new Bunch() });
          bunches.get(name).bunch.add(line, (thick * 0.52) / 1000);
          if (piece.length < rails.length && own) {                  // the bare copper where it has broken
            if (!bunches.has('copper')) bunches.set('copper', { color: [200, 110, 50], bunch: new Bunch() });
            const [e, f] = piece === pieces[0] ? line.slice(-2).reverse() : line.slice(0, 2), way = normalize(sub(e.p, f.p));
            bunches.get('copper').bunch.add([e, { ...e, p: plus(e.p, way, 0.0016) }], (thick * 0.22) / 1000);
          }
        });
      }
    });
    cable.places.forEach((place, k) => {
      if (!place.plug && !place.tied) return;
      const frame = at[place.rides] || at[''], p = moved(frame, place.at), way = direction(frame, place.way), across = direction(frame, place.across), up = cross(across, way);
      if (place.tied) return block(p, across, up, way, [n * thick + 2, place.many * thick * 1.1 + 1.6, 2.6], '#17181a', { mat: 'gloss' });
      const into = k ? 1 : -1;                                       // a plug sits before the first place and behind the last
      if (place.plug === 'xt60') { block(plus(p, way, 8 * into), across, up, way, [16, 8.2, 16], '#f0c020'); return; }
      if (place.plug === 'ffc') { block(plus(p, way, 1.6 * into), across, up, way, [n * thick + 4, 2, 4.4], '#e9e4d6'); block(plus(p, way, 0.2 * into), across, up, way, [n * thick + 4.6, 2.3, 1.4], '#26282c'); return; }
      block(plus(p, way, 7 * into), across, up, way, [n * 2.54, 2.54, 14], '#1b1c1f');
      if (own) cable.colors.forEach((_, c) => block(plus(plus(plus(p, way, 5.5 * into), across, (c - (n - 1) / 2) * 2.54), up, 1.2), across, up, way, [1.3, 0.3, 3.4], '#c9ccd2', { mat: 'metal', bevel: 0.0001 }));      // the crimp shows in its window
    });
  });
  for (const { color, bunch } of bunches.values()) bodies.push({ mesh: bunch.mesh(), m: I(), color, mat: 'rubber' });
  const made = { solved, key, bodies, broken, meshes: bodies.filter((b) => b.mesh !== BOX).map((b) => b.mesh) };
  drawn.set(owner, made);
  return made;
}
/** How much a cable is bent over its joint, for the place where it breaks. */
function spread(solved, section) {
  const bend = solved.bends[section.bend], first = bend.find(Boolean), last = bend.findLast(Boolean);
  return first ? Math.max(...first.map((a, k) => Math.abs(a - last[k]))) : 0;
}
