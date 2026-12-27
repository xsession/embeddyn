// A 3-D body of one's own: shapes, parameters, constraints and joints, and what they add up to. No page and no renderer in
// here: the editor (bodybuilder.js) and the 3-D view (scene3d.js) both ask it, and tests/mechatronics/test_bodymodel.py
// runs it alone. gui/bodymodel.py checks the same on the server and derives the pins.
//
//   { params: [{ name, value, unit?, min?, max? }],
//     solids: [{ id, shape, size: [x, y, z], at: [x, y, z], turn: [x, y, z], color, finish?, fixed?, rides?, wall?, top?, sides?, file?, piece?, unit? }],
//     rules:  [{ axis: 'x'|'y'|'z', a, af, b, bf, gap }],          the af of a is gap after the bf of b (b '': the origin)
//     joints: [{ id, type: 'turn'|'slide', axis, of, at: [x, y, z], rides?, min?, max?, reverse?, drive }] }
//
// Millimetres and degrees; y is up. Every measure is a number or a formula over parameters, the sizes of shapes (base.x)
// and, in a joint's drive, other joints. A place that is a number is where the shape was put: constraints may push it. One
// that is a formula holds. A joint's drive is 'pin' (a signal moves it) or a formula (a gear, the second jaw of a gripper).

export const SHAPES = { box: 'Box', cylinder: 'Cylinder', tube: 'Tube', cone: 'Cone', ball: 'Ball', wedge: 'Wedge', prism: 'Prism', file: 'Model file' };          // and gear and rack, which mechanisms have (couplings.py)
export const ROUND = new Set(['cylinder', 'tube', 'cone', 'prism', 'gear']);        // x is the diameter, y the height
export const AXES = ['x', 'y', 'z'];
/** What the three places on a shape are called along each axis. */
export const FACES = { x: { low: 'left side', mid: 'middle', high: 'right side' }, y: { low: 'bottom', mid: 'middle', high: 'top' }, z: { low: 'back', mid: 'middle', high: 'front' } };
const RAD = Math.PI / 180, clean = (v) => { const r = Math.round(v * 1e4) / 1e4; return r === 0 ? 0 : r; };

// -- formulas ------------------------------------------------------------------------------------------------------------
const FUNCTIONS = { min: Math.min, max: Math.max, abs: Math.abs, sqrt: Math.sqrt, round: Math.round, floor: Math.floor, ceil: Math.ceil,
  sin: (a) => Math.sin(a * RAD), cos: (a) => Math.cos(a * RAD), tan: (a) => Math.tan(a * RAD), asin: (v) => Math.asin(v) / RAD, acos: (v) => Math.acos(v) / RAD, atan: (v) => Math.atan(v) / RAD, atan2: (y, x) => Math.atan2(y, x) / RAD };
/** The value of a number or formula; `get(name)` gives what a name stands for. Angles are in degrees. */
export function evaluate(text, get = () => { throw new Error('no names here'); }) {
  if (typeof text === 'number') return text;
  const src = String(text ?? '').trim(), tokens = src.match(/\d+\.?\d*(?:[eE][+-]?\d+)?|\.\d+|[A-Za-z_]\w*(?:\.\w+)?|\S/g) || [];
  let k = 0;
  const take = (t) => (tokens[k] === t ? (k++, true) : false);
  const need = (t) => { if (!take(t)) throw new Error(`"${src}": ${t} is missing`); };
  const sum = () => { let v = product(); for (;;) { if (take('+')) v += product(); else if (take('-')) v -= product(); else return v; } };
  const product = () => { let v = sign(); for (;;) { if (take('*')) v *= sign(); else if (take('/')) { const d = sign(); if (d === 0) throw new Error(`"${src}" divides by zero`); v /= d; } else return v; } };
  const sign = () => (take('-') ? -sign() : take('+') ? sign() : power());
  const power = () => { const v = one(); return take('^') ? v ** sign() : v; };
  const one = () => {
    const t = tokens[k++];
    if (t === undefined) throw new Error(src ? `"${src}" ends too early` : 'a value is missing');
    if (t === '(') { const v = sum(); need(')'); return v; }
    if (/^[\d.]/.test(t) && Number.isFinite(Number(t))) return Number(t);
    if (!/^[A-Za-z_]/.test(t)) throw new Error(`"${src}": ${t} does not belong there`);
    if (tokens[k] === '(') {
      if (!Object.hasOwn(FUNCTIONS, t)) throw new Error(`"${src}": there is no function ${t}`);
      k++;
      const args = [sum()];
      while (take(',')) args.push(sum());
      need(')');
      return FUNCTIONS[t](...args);
    }
    return t === 'pi' ? Math.PI : get(t);
  };
  const v = sum();
  if (k < tokens.length) throw new Error(`"${src}": ${tokens[k]} does not belong there`);
  if (!Number.isFinite(v)) throw new Error(`"${src}" has no value`);
  return v;
}
/** Is it just a number, not a formula? */
export const plain = (v) => typeof v === 'number' || (String(v ?? '').trim() !== '' && Number.isFinite(Number(v)));
const empty = (v) => v === undefined || v === null || String(v).trim() === '';

// -- small matrices (rows) -------------------------------------------------------------------------------------------------
const times = (a, b) => a.map((r) => [0, 1, 2].map((c) => r[0] * b[0][c] + r[1] * b[1][c] + r[2] * b[2][c]));
const on = (m, v) => m.map((r) => r[0] * v[0] + r[1] * v[1] + r[2] * v[2]);
const turnAbout = (axis, deg) => {
  const c = Math.cos(deg * RAD), s = Math.sin(deg * RAD);
  return axis === 'x' ? [[1, 0, 0], [0, c, -s], [0, s, c]] : axis === 'y' ? [[c, 0, s], [0, 1, 0], [-s, 0, c]] : [[c, -s, 0], [s, c, 0], [0, 0, 1]];
};
export const rotation = ([x, y, z]) => times(times(turnAbout('x', x), turnAbout('y', y)), turnAbout('z', z));

/** How far a shape reaches along a direction (in its own frame) from its centre. */
function reach(s, d) {
  const [x, y, z] = s.dims.map((v) => v / 2), flat = Math.hypot(d[0] * x, d[2] * z);
  if (s.shape === 'cylinder' || s.shape === 'tube' || s.shape === 'gear') return Math.abs(d[1]) * y + flat;
  if (s.shape === 'ball') return Math.hypot(d[0] * x, d[1] * y, d[2] * z);
  if (s.shape === 'cone') return Math.max(flat - d[1] * y, flat * s.top / Math.max(1e-9, s.dims[0]) + d[1] * y);
  if (s.shape === 'wedge' || s.shape === 'prism') return Math.max(...corners(s).map((p) => p[0] * d[0] + p[1] * d[1] + p[2] * d[2]));
  return Math.abs(d[0]) * x + Math.abs(d[1]) * y + Math.abs(d[2]) * z;
}
/** The corners of a wedge (its slope falls to the right) or a prism, in millimetres round its centre. */
export function corners(s) {
  const [x, y, z] = s.dims.map((v) => v / 2);
  if (s.shape === 'wedge') return [[-x, -y, -z], [x, -y, -z], [-x, y, -z], [-x, -y, z], [x, -y, z], [-x, y, z]];
  return Array.from({ length: s.sides }, (_, i) => { const a = (2 * Math.PI * i) / s.sides; return [[x * Math.cos(a), -y, z * Math.sin(a)], [x * Math.cos(a), y, z * Math.sin(a)]]; }).flat();
}

// -- the body as it stands ---------------------------------------------------------------------------------------------------
/** What the model adds up to: { params: {name: value}, solids: [{id, shape, dims, at, rot, low, high, free, color…}], rules: [state],
 *  joints: [{id, type, axis, at, min, max, rides, reverse, drive}], findings: [{level, text, of}] }.
 *  `held`: a shape that is being moved: the others follow it, not the other way round. */
export function solve(model, held = '') {
  const findings = [], params = {}, open = new Set();
  const tell = (text, of, level = 'error') => { findings.push({ level, text, of }); };
  const list = { params: model.params || [], solids: model.solids || [], rules: model.rules || [], joints: model.joints || [] };
  const named = new Map(list.params.map((p) => [p.name, p])), shapes = new Map(list.solids.map((s) => [s.id, s]));
  const get = (name) => {
    if (Object.hasOwn(params, name)) return params[name];
    const [first, part] = name.split('.'), key = `?${name}`;
    if (open.has(key)) throw new Error(`${name} depends on itself`);
    open.add(key);
    try {
      if (part !== undefined) {
        const s = shapes.get(first), at = AXES.indexOf(part);
        if (!s) throw new Error(`there is no shape ${first}`);
        if (at < 0) throw new Error(`${name}: a shape has the sizes x, y and z`);
        return evaluate(size(s, at), get);
      }
      if (!named.has(name)) throw new Error(`there is no parameter ${name}`);
      return (params[name] = evaluate(named.get(name).value, get));
    } finally { open.delete(key); }
  };
  const size = (s, k) => (k === 2 && ROUND.has(s.shape) || s.shape === 'ball' && k > 0) && empty(s.size?.[k]) ? s.size?.[0] : s.size?.[k];
  const value = (text, of, what, fallback = 0) => { try { return evaluate(text, get); } catch (error) { tell(`${what}: ${error.message}`, of); return fallback; } };

  for (const p of list.params) {
    const v = value(p.value, `param:${p.name}`, p.name);
    params[p.name] = v;
    if (!empty(p.min) && v < Number(p.min) - 1e-9) tell(`${p.name} is ${clean(v)}, below its least of ${p.min}`, `param:${p.name}`);
    if (!empty(p.max) && v > Number(p.max) + 1e-9) tell(`${p.name} is ${clean(v)}, above its most of ${p.max}`, `param:${p.name}`);
  }
  const solids = list.solids.map((s) => {
    const of = `solid:${s.id}`, dims = [0, 1, 2].map((k) => value(size(s, k), of, `${s.id}, ${k === 0 && ROUND.has(s.shape) ? 'diameter' : `size ${AXES[k]}`}`, 10));
    dims.forEach((v, k) => { if (v <= 0) { tell(`${s.id}: its size along ${AXES[k]} is ${clean(v)}; it must be above 0`, of); dims[k] = 0.1; } });
    const out = { id: s.id, shape: s.shape, dims, color: s.color || '#8a93a0', finish: s.finish || '', rides: s.rides || '', file: s.file || '', piece: s.piece || '', unit: s.unit || '', looks: s.looks || '' };
    if (s.shape === 'gear' || s.shape === 'rack') Object.assign(out, { teeth: s.teeth, module: s.module, inside: Boolean(s.inside), phase: s.phase || 0 });
    if (s.shape === 'tube') { out.wall = value(s.wall ?? 2, of, `${s.id}, wall`, 1); if (out.wall <= 0 || out.wall >= dims[0] / 2) { tell(`${s.id}: a wall of ${clean(out.wall)} does not fit a diameter of ${clean(dims[0])}`, of); out.wall = dims[0] / 4; } }
    if (s.shape === 'cone') { out.top = value(empty(s.top) ? 0 : s.top, of, `${s.id}, top diameter`); if (out.top < 0) { tell(`${s.id}: its top diameter is below 0`, of); out.top = 0; } }
    if (s.shape === 'prism') out.sides = Math.max(3, Math.min(24, Math.round(value(s.sides ?? 6, of, `${s.id}, sides`, 6))));
    out.rot = rotation([0, 1, 2].map((k) => value(s.turn?.[k] || 0, of, `${s.id}, turned about ${AXES[k]}`)));
    const back = [0, 1, 2].map((r) => out.rot.map((row) => row[r]));              // its transpose
    out.low = AXES.map((_, k) => -reach(out, on(back, [0, 1, 2].map((j) => (j === k ? -1 : 0)))));
    out.high = AXES.map((_, k) => reach(out, on(back, [0, 1, 2].map((j) => (j === k ? 1 : 0)))));
    return out;
  });
  const index = new Map(solids.map((s, i) => [s.id, i])), n = solids.length, states = list.rules.map(() => ({ state: 'ok' }));

  AXES.forEach((axis, k) => {                                 // the three directions do not touch each other
    const start = list.solids.map((s) => (plain(s.at?.[k]) ? Number(s.at[k]) : 0));
    // Shapes tied to each other are a group, each at a fixed distance from the group's first; n is the ground.
    const up = [...start.keys(), n], away = Array(n + 1).fill(0);
    const root = (i) => { let r = i, d = 0; while (up[r] !== r) { d += away[r]; r = up[r]; } for (let q = i, e = d; up[q] !== q;) { const next = up[q], step = away[q]; up[q] = r; away[q] = e; e -= step; q = next; } return [r, d]; };
    /** Place a minus place b = c: 'ok', 'follows' (the others say so already) or 'against' (they say otherwise). */
    const add = (a, b, c) => {
      const [ra, da] = root(a), [rb, db] = root(b);
      if (ra === rb) return Math.abs(da - db - c) > 1e-4 * Math.max(1, Math.abs(c)) ? 'against' : 'follows';
      up[ra] = rb; away[ra] = c + db - da;
      return 'ok';
    };
    list.solids.forEach((s, i) => {
      const formula = !plain(s.at?.[k] ?? 0);
      if (!formula && !s.fixed) return;
      const where = formula ? value(s.at[k], `solid:${s.id}`, `${s.id}, place ${axis}`) : start[i];
      start[i] = where;
      add(i, n, where);
    });
    list.rules.forEach((rule, r) => {
      if (rule.axis !== axis) return;
      const of = `rule:${r}`, a = index.get(rule.a), b = rule.b ? index.get(rule.b) : -1;
      if (a === undefined || b === undefined) { states[r].state = 'against'; tell(`A constraint names ${a === undefined ? rule.a || 'nothing' : rule.b}, which is not there`, of); return; }
      if (a === b) { states[r].state = 'against'; tell(`A constraint holds ${rule.a} to itself: give it another size instead`, of); return; }
      const face = (i, f) => (i < 0 || f === 'mid' ? 0 : f === 'low' ? solids[i].low[k] : solids[i].high[k]);
      const gap = value(empty(rule.gap) ? 0 : rule.gap, of, `${said(rule)}, distance`);
      states[r].gap = gap;
      states[r].state = add(a, b < 0 ? n : b, gap - face(a, rule.af) + face(b, rule.bf));
      if (states[r].state === 'against') tell(`"${said(rule)}" cannot be, with what was said before it: change its distance or take one of them away`, of);
    });
    const ground = root(n)[0], free = solids.map((_, i) => root(i)[0] !== ground);
    // What the constraints leave open: a shape stays where it was put if it can. The one that is moved comes first, then those
    // that others are held to: "arm at horn" moves the arm, not the horn.
    const depth = solids.map(() => 0);
    for (let pass = 0; pass < Math.min(n, 60); pass++) {
      let again = false;
      list.rules.forEach((rule, r) => { const a = index.get(rule.a), b = index.get(rule.b); if (rule.axis === axis && states[r].state !== 'against' && a !== undefined && b !== undefined && depth[a] < depth[b] + 1 && depth[b] < n) { depth[a] = depth[b] + 1; again = true; } });
      if (!again) break;
    }
    const order = solids.map((_, i) => i).sort((p, q) => (solids[q].id === held) - (solids[p].id === held) || depth[p] - depth[q] || p - q);
    for (const i of order) add(i, n, start[i]);               // the first of a group takes the group with it; the others are tied already
    const base = root(n)[1];
    solids.forEach((s, i) => {
      s.at = s.at || []; s.free = s.free || [];
      s.at[k] = clean(root(i)[1] - base);
      s.free[k] = free[i];
    });
  });

  const joints = list.joints.map((j) => {
    const of = `joint:${j.id}`, at = [0, 1, 2].map((k) => value(j.at?.[k] || 0, of, `${j.id}, place ${AXES[k]}`)), base = j.of ? solids[index.get(j.of)] : null;
    if (j.of && !base) tell(`${j.id}: it is placed on ${j.of}, which is not there`, of);
    const limit = (v, what) => (empty(v) ? null : value(v, of, `${j.id}, ${what}`, null));
    const out = { id: j.id, type: j.type, axis: j.axis, at: at.map((v, k) => v + (base ? base.at[k] : 0)), min: limit(j.min, 'least'), max: limit(j.max, 'most'), rides: j.rides || '', reverse: Boolean(j.reverse), drive: empty(j.drive) ? 'pin' : j.drive };
    if (out.min !== null && out.max !== null && out.max <= out.min) tell(`${j.id}: its most must be above its least`, of);
    return out;
  });
  const byId = new Map(joints.map((j) => [j.id, j]));
  for (const j of joints) {
    const seen = new Set([j.id]);
    for (let up = j.rides; up; up = byId.get(up)?.rides) {
      if (!byId.has(up)) { tell(`${j.id}: it is carried by ${up}, which is not there`, `joint:${j.id}`); j.rides = ''; break; }
      if (seen.has(up)) { tell(`${j.id} carries itself, over ${up}`, `joint:${j.id}`); j.rides = ''; break; }
      seen.add(up);
    }
  }
  for (const s of solids) if (s.rides && !byId.has(s.rides)) { tell(`${s.id}: it moves with ${s.rides}, which is not there`, `solid:${s.id}`); s.rides = ''; }
  const solved = { params, solids, rules: states, joints, findings, get, cables: model.cables || [], bends: model.bends || [], works: model.works || [], lines: model.lines || [], tooth_forces: model.tooth_forces || [], loads: model.loads || [] };
  try { motion(solved, {}); } catch (error) { tell(error.message, error.of); }
  solids.forEach((s) => { if (!s.at.every(Number.isFinite)) s.at = [0, 0, 0]; });
  return solved;
}

/** A constraint as a sentence. */
export function said(rule) {
  const f = FACES[rule.axis], gap = empty(rule.gap) || Number(rule.gap) === 0 ? '' : `, ${rule.gap}${plain(rule.gap) ? ' mm' : ''} further`;
  return `${f[rule.af || 'mid']} of ${rule.a} at ${rule.b ? `the ${f[rule.bf || 'mid']} of ${rule.b}` : 'the origin'}${gap}`;
}

/** Where every joint stands for the values given to its pins: {joint: degrees or millimetres}, limits kept, formulas followed. */
export function motion(solved, values) {
  const out = {}, busy = new Set(), byId = new Map(solved.joints.map((j) => [j.id, j]));
  const one = (id) => {
    if (id in out) return out[id];
    const j = byId.get(id);
    if (busy.has(id)) throw Object.assign(new Error(`${id} drives itself`), { of: `joint:${id}` });
    busy.add(id);
    let v;
    try { v = j.drive === 'pin' ? Number(values[id]) || 0 : evaluate(j.drive, (name) => (byId.has(name) ? one(name) : solved.get(name))); } catch (error) { throw Object.assign(new Error(error.message.startsWith(id) ? error.message : `${id}, driven by: ${error.message}`), { of: `joint:${id}` }); } finally { busy.delete(id); }
    if (j.min !== null) v = Math.max(j.min, v);
    if (j.max !== null) v = Math.min(j.max, v);
    return (out[id] = v);
  };
  for (const j of solved.joints) one(j.id);
  return out;
}

/** The place of every joint's load for its values: joint -> {rot, move}: a point p of a shape that rides it is at rot p + move. */
export function frames(solved, values = {}) {
  let at;
  try { at = motion(solved, values); } catch { at = Object.fromEntries(solved.joints.map((j) => [j.id, 0])); }
  const out = { '': { rot: rotation([0, 0, 0]), move: [0, 0, 0] } }, byId = new Map(solved.joints.map((j) => [j.id, j]));
  const one = (id) => {
    if (out[id]) return out[id];
    const j = byId.get(id), up = one(j.rides), v = at[id] * (j.reverse ? -1 : 1), k = AXES.indexOf(j.axis);
    const rot = j.type === 'turn' ? turnAbout(j.axis, v) : rotation([0, 0, 0]), move = j.type === 'turn' ? on(rot, j.at).map((c, i) => j.at[i] - c) : [0, 1, 2].map((i) => (i === k ? v : 0));
    return (out[id] = { rot: times(up.rot, rot), move: on(up.rot, move).map((c, i) => c + up.move[i]) });
  };
  for (const j of solved.joints) one(j.id);
  return out;
}
/** A shape in the world for these frames: {rot, at} in millimetres. */
export const placed = (s, frame) => ({ rot: times(frame.rot, s.rot), at: on(frame.rot, s.at).map((c, i) => c + frame.move[i]) });
export const moved = (frame, p) => on(frame.rot, p).map((c, i) => c + frame.move[i]);
export const direction = (frame, d) => on(frame.rot, d);

/** The box around the whole body: {low, high} in millimetres; at rest, or as its joints stand in `at` (see frames). */
export function extent(solved, at = null) {
  const low = [Infinity, Infinity, Infinity], high = [-Infinity, -Infinity, -Infinity];
  if (at) for (const s of solved.solids) for (let c = 0; c < 8; c++) {
    const p = moved(at[s.rides] || at[''], [0, 1, 2].map((k) => s.at[k] + ((c >> k) & 1 ? s.high : s.low)[k]));
    for (let k = 0; k < 3; k++) { low[k] = Math.min(low[k], p[k]); high[k] = Math.max(high[k], p[k]); }
  } else for (const s of solved.solids) for (let k = 0; k < 3; k++) { low[k] = Math.min(low[k], s.at[k] + s.low[k]); high[k] = Math.max(high[k], s.at[k] + s.high[k]); }
  return solved.solids.length ? { low, high } : { low: [-50, 0, -50], high: [50, 100, 50] };
}

/** The pins of the body: one for each joint a signal moves. */
export const pins = (model) => (model.joints || []).filter((j) => empty(j.drive) || j.drive === 'pin').map((j) => ({ name: j.id, direction: 'in', unit: j.type === 'turn' ? 'rad' : 'm' }));

/** Put the places the constraints led to into the model, so that the shapes stay there when a constraint goes. */
export function settle(model, held = '') {
  const solved = solve(model, held);
  model.solids.forEach((s, i) => { s.at = [0, 1, 2].map((k) => (plain(s.at?.[k] ?? 0) ? solved.solids[i].at[k] : s.at[k])); });
  return solved;
}

/** Give something another name, also in every formula and reference. kind: 'param' | 'solid' | 'joint'. */
export function rename(model, kind, from, to) {
  if (!/^[A-Za-z_]\w*$/.test(to)) throw new Error('A name begins with a letter and has letters, digits and _ only');
  if (to in FUNCTIONS || to === 'pi') throw new Error(`${to} is the name of a function`);
  const other = [...(model.params || []).map((p) => p.name), ...(model.solids || []).map((s) => s.id), ...(model.joints || []).map((j) => j.id)];
  if (from !== to && other.includes(to)) throw new Error(`There is something called ${to} already`);
  const pattern = kind === 'solid' ? new RegExp(`(?<![\\w.])${from}(?=\\.)`, 'g') : new RegExp(`(?<![\\w.])${from}(?![\\w.(])`, 'g');
  const formulas = (o, keys) => { for (const key of keys) { const v = o[key]; if (typeof v === 'string' && v !== 'pin') o[key] = v.replace(pattern, to); else if (Array.isArray(v)) o[key] = v.map((x) => (typeof x === 'string' ? x.replace(pattern, to) : x)); } };
  for (const p of model.params || []) { formulas(p, ['value']); if (kind === 'param' && p.name === from) p.name = to; }
  for (const s of model.solids || []) { formulas(s, ['size', 'at', 'turn', 'wall', 'top', 'sides']); if (kind === 'solid' && s.id === from) s.id = to; if (kind === 'joint' && s.rides === from) s.rides = to; }
  for (const r of model.rules || []) { formulas(r, ['gap']); if (kind === 'solid') for (const end of ['a', 'b']) if (r[end] === from) r[end] = to; }
  for (const j of model.joints || []) { formulas(j, ['at', 'min', 'max', 'drive']); if (kind === 'solid' && j.of === from) j.of = to; if (kind === 'joint') { if (j.id === from) j.id = to; if (j.rides === from) j.rides = to; } }
}

/** Where else a name is used: words for a question before it is taken away. */
export function uses(model, kind, name) {
  const found = [], copy = structuredClone(model), other = `${name}_x9`;
  rename(copy, kind, name, other);
  const differs = (a, b) => JSON.stringify(a) !== JSON.stringify(b);
  (model.params || []).forEach((p, i) => { if (p.name !== name && differs(p, copy.params[i])) found.push(p.name); });
  (model.solids || []).forEach((s, i) => { if (s.id !== name && differs(s, copy.solids[i])) found.push(s.id); });
  (model.rules || []).forEach((r, i) => { if (differs(r, copy.rules[i])) found.push('a constraint'); });
  (model.joints || []).forEach((j, i) => { if (j.id !== name && differs(j, copy.joints[i])) found.push(j.id); });
  return [...new Set(found)];
}

/** Two shapes held to each other the usual ways: name -> [words, rules for (a, b)]. */
export const HOLDS = {
  onto: ['stands in the middle of', (a, b) => [...HOLDS.on[1](a, b), ...HOLDS.over[1](a, b)]],
  on: ['stands on', (a, b) => [{ axis: 'y', a, af: 'low', b, bf: b ? 'high' : 'mid', gap: 0 }]],
  under: ['hangs under', (a, b) => [{ axis: 'y', a, af: 'high', b, bf: b ? 'low' : 'mid', gap: 0 }]],
  over: ['is centred over', (a, b) => ['x', 'z'].map((axis) => ({ axis, a, af: 'mid', b, bf: 'mid', gap: 0 }))],
  middle: ['has the same middle as', (a, b) => AXES.map((axis) => ({ axis, a, af: 'mid', b, bf: 'mid', gap: 0 }))],
  right: ['is right of', (a, b) => [{ axis: 'x', a, af: 'low', b, bf: b ? 'high' : 'mid', gap: 0 }]],
  left: ['is left of', (a, b) => [{ axis: 'x', a, af: 'high', b, bf: b ? 'low' : 'mid', gap: 0 }]],
  front: ['is in front of', (a, b) => [{ axis: 'z', a, af: 'low', b, bf: b ? 'high' : 'mid', gap: 0 }]],
  behind: ['is behind', (a, b) => [{ axis: 'z', a, af: 'high', b, bf: b ? 'low' : 'mid', gap: 0 }]],
};

// -- two faces brought together ------------------------------------------------------------------------------------------------
/** The face of a shape that a line meets first, on the box round it: {k: which of its own directions, side: -1 | 1, near} or null.
 *  `rot`, `at`: how the shape stands; the line begins at `from` (mm) and goes along `along`. */
export function faceHit(s, { rot, at }, from, along) {
  const back = (v) => [0, 1, 2].map((c) => rot[0][c] * v[0] + rot[1][c] * v[1] + rot[2][c] * v[2]), o = back(from.map((v, i) => v - at[i])), d = back(along);
  let near = 0, far = Infinity, k = -1;
  for (let i = 0; i < 3; i++) {
    const half = s.dims[i] / 2;
    if (Math.abs(d[i]) < 1e-9) { if (Math.abs(o[i]) > half) return null; continue; }
    const p = (-half - o[i]) / d[i], q = (half - o[i]) / d[i];
    if (Math.min(p, q) > near) { near = Math.min(p, q); k = i; }
    far = Math.min(far, Math.max(p, q));
  }
  return near <= far ? { k, side: k >= 0 && d[k] > 0 ? -1 : 1, near } : null;
}
/** Where a face looks while the body is at rest: {axis, face: 'low' | 'high'}; it throws when that is askew. */
function looks(solved, { id, k, side }) {
  const s = solved.solids.find((q) => q.id === id), way = s.rot.map((row) => row[k] * side), axis = way.findIndex((v) => Math.abs(v) > 0.9999);
  if (axis < 0) throw new Error(`${id} is turned, so this face looks askew: only faces that look along x, y or z can be snapped`);
  return { axis: AXES[axis], face: way[axis] > 0 ? 'high' : 'low' };
}
/** The constraints that bring the face `a` of one shape ({id, k, side}) to the face `b` of another
 *  Faces that look at each other then touch, faces that look the same way are level. `centred`: where they touch, their middles
 *  come together too, as far as other constraints leave that open. */
export function snap(model, solved, a, b, centred = false) {
  const p = looks(solved, a), q = looks(solved, b), names = { x: 'left or right', y: 'up or down', z: 'to the front or back' };
  if (p.axis !== q.axis) throw new Error(`This face of ${a.id} looks ${names[p.axis]}, that of ${b.id} ${names[q.axis]}: click two that are parallel`);
  const wanted = [{ axis: p.axis, a: a.id, af: p.face, b: b.id, bf: q.face, gap: 0 }, ...(centred && p.face !== q.face ? AXES.filter((x) => x !== p.axis).map((axis) => ({ axis, a: a.id, af: 'mid', b: b.id, bf: 'mid', gap: 0 })) : [])];
  const old = model.rules || [], states = solve({ ...model, rules: [...old, ...wanted] }, b.id).rules.slice(old.length);
  if (states[0].state === 'against') throw new Error(`"${said(wanted[0])}" cannot be: other constraints, or a fixed place, hold them along ${p.axis} already`);
  const rules = wanted.filter((_, i) => states[i].state === 'ok');
  if (!rules.length) throw new Error(`${a.id} and ${b.id} are held like that already`);
  return rules;
}

// -- bodies to begin with -----------------------------------------------------------------------------------------------------
const box = (id, size, at, color, more = {}) => ({ id, shape: 'box', size, at, turn: [0, 0, 0], color, ...more });
const cyl = (id, d, h, at, color, more = {}) => ({ id, shape: 'cylinder', size: [d, h, ''], at, turn: [0, 0, 0], color, ...more });
const turn = (id, axis, of, at, more = {}) => ({ id, type: 'turn', axis, of, at, rides: '', min: '', max: '', reverse: false, drive: 'pin', ...more });
const slide = (id, axis, more = {}) => ({ id, type: 'slide', axis, of: '', at: [0, 0, 0], rides: '', min: '', max: '', reverse: false, drive: 'pin', ...more });
const mm = (name, value, min, max) => ({ name, value, unit: 'mm', min, max });

export const TEMPLATES = {
  empty: ['▢ One box', 'Start small and add shapes, constraints and joints.', () => ({ params: [], rules: [{ axis: 'y', a: 'body', af: 'low', b: '', bf: 'mid', gap: 0 }], joints: [], solids: [box('body', [60, 40, 40], [0, 20, 0], '#2f6fdf')] })],
  arm: ['⊥ Two-link robot arm', 'Shoulder and elbow, each on a pin of its own. The lengths are parameters.', () => ({
    params: [mm('upper', 140, 60, 300), mm('fore', 110, 40, 250), mm('thick', 18, 8, 40)],
    solids: [cyl('foot', 90, 16, [0, 8, 0], '#3d434c', { fixed: true }), box('column', [30, 120, 30], [0, 76, 0], '#59616b'), box('upper_arm', ['upper', 'thick', 'thick'], [70, 136, 0], '#2f6fdf', { rides: 'shoulder' }),
      box('fore_arm', ['fore', 'thick*0.8', 'thick*0.8'], [195, 136, 0], '#e0a020', { rides: 'elbow' }), { id: 'tip', shape: 'ball', size: ['thick', '', ''], at: [250, 136, 0], turn: [0, 0, 0], color: '#e8edf3', rides: 'elbow' }],
    rules: [...HOLDS.on[1]('column', 'foot'), ...HOLDS.over[1]('column', 'foot'), { axis: 'y', a: 'upper_arm', af: 'mid', b: 'column', bf: 'high', gap: 0 }, { axis: 'x', a: 'upper_arm', af: 'low', b: 'column', bf: 'mid', gap: 0 }, { axis: 'z', a: 'upper_arm', af: 'mid', b: 'column', bf: 'mid', gap: 0 },
      { axis: 'x', a: 'fore_arm', af: 'low', b: 'upper_arm', bf: 'high', gap: 0 }, { axis: 'y', a: 'fore_arm', af: 'mid', b: 'upper_arm', bf: 'mid', gap: 0 }, { axis: 'z', a: 'fore_arm', af: 'mid', b: 'upper_arm', bf: 'mid', gap: 0 },
      { axis: 'x', a: 'tip', af: 'mid', b: 'fore_arm', bf: 'high', gap: 0 }, { axis: 'y', a: 'tip', af: 'mid', b: 'fore_arm', bf: 'mid', gap: 0 }, { axis: 'z', a: 'tip', af: 'mid', b: 'fore_arm', bf: 'mid', gap: 0 }],
    joints: [turn('shoulder', 'z', 'upper_arm', ['-upper/2', 0, 0], { min: -30, max: 120 }), turn('elbow', 'z', 'fore_arm', ['-fore/2', 0, 0], { min: -140, max: 140, rides: 'shoulder' })] })],
  gripper: ['⋔ Gripper', 'One pin opens it: the second jaw follows the first by a formula.', () => ({
    params: [mm('stroke', 30, 5, 80), mm('jaw', 50, 20, 120)],
    solids: [box('palm', [90, 24, 40], [0, 12, 0], '#3d434c', { fixed: true }), box('left_jaw', [10, 'jaw', 30], [-5, 49, 0], '#c04040', { rides: 'left' }), box('right_jaw', [10, 'jaw', 30], [5, 49, 0], '#c04040', { rides: 'open' })],
    rules: [...HOLDS.on[1]('left_jaw', 'palm'), ...HOLDS.on[1]('right_jaw', 'palm'), { axis: 'x', a: 'right_jaw', af: 'low', b: 'palm', bf: 'mid', gap: 0 }, { axis: 'x', a: 'left_jaw', af: 'high', b: 'palm', bf: 'mid', gap: 0 }, { axis: 'z', a: 'left_jaw', af: 'mid', b: 'palm', bf: 'mid', gap: 0 }, { axis: 'z', a: 'right_jaw', af: 'mid', b: 'palm', bf: 'mid', gap: 0 }],
    joints: [slide('open', 'x', { min: 0, max: 'stroke' }), slide('left', 'x', { drive: '-open' })] })],
  lid: ['⌓ Box with a lid', 'The lid turns on its back edge.', () => ({
    params: [mm('width', 120, 40, 400), mm('depth', 80, 30, 300), mm('height', 50, 20, 200)],
    solids: [box('case', ['width', 'height', 'depth'], [0, 25, 0], '#59616b', { fixed: false }), box('lid', ['width', 4, 'depth'], [0, 52, 0], '#2f6fdf', { rides: 'hinge' }), box('knob', [16, 6, 6], [0, 57, 33], '#e8edf3', { rides: 'hinge' })],
    rules: [{ axis: 'y', a: 'case', af: 'low', b: '', bf: 'mid', gap: 0 }, ...HOLDS.over[1]('case', ''), ...HOLDS.on[1]('lid', 'case'), ...HOLDS.over[1]('lid', 'case'), ...HOLDS.on[1]('knob', 'lid'), { axis: 'x', a: 'knob', af: 'mid', b: 'lid', bf: 'mid', gap: 0 }, { axis: 'z', a: 'knob', af: 'high', b: 'lid', bf: 'high', gap: -4 }],
    joints: [turn('hinge', 'x', 'lid', [0, 0, '-depth/2'], { min: 0, max: 110, reverse: true })] })],
  pantilt: ['⟲ Pan and tilt', 'A camera head: tilt is carried by pan.', () => ({
    params: [mm('reach', 60, 30, 150)],
    solids: [cyl('base', 70, 14, [0, 7, 0], '#3d434c', { fixed: true }), cyl('table', 56, 8, [0, 18, 0], '#8a93a0', { rides: 'pan', finish: 'metal' }), box('mast', [12, 'reach', 24], [0, 52, -32], '#59616b', { rides: 'pan' }), box('camera', [50, 34, 40], [0, 72, 0], '#2b2f36', { rides: 'tilt' }), cyl('lens', 24, 14, [0, 72, 27], '#101418', { turn: [90, 0, 0], rides: 'tilt', finish: 'gloss' })],
    rules: [...HOLDS.on[1]('table', 'base'), ...HOLDS.over[1]('table', 'base'), ...HOLDS.on[1]('mast', 'table'), { axis: 'x', a: 'mast', af: 'mid', b: 'table', bf: 'mid', gap: 0 }, { axis: 'z', a: 'mast', af: 'high', b: 'camera', bf: 'low', gap: 0 }, { axis: 'y', a: 'camera', af: 'mid', b: 'mast', bf: 'high', gap: -10 }, ...HOLDS.over[1]('camera', 'table'), ...HOLDS.front[1]('lens', 'camera'), { axis: 'x', a: 'lens', af: 'mid', b: 'camera', bf: 'mid', gap: 0 }, { axis: 'y', a: 'lens', af: 'mid', b: 'camera', bf: 'mid', gap: 0 }],
    joints: [turn('pan', 'y', 'base', [0, 0, 0], { min: -170, max: 170 }), turn('tilt', 'x', 'camera', [0, 0, 0], { min: -60, max: 60, rides: 'pan' })] })],
};

/** A ready body as a model that can be edited; null when it is more than shapes that move (a lamp, a bar, a live display). */
export function fromReady(icon, s = {}, part = null) {
  const m = (v, d) => clean(Number(v ?? d) * 1000), color = s.color || '#2f6fdf';
  if (icon === 'servo') return { params: [mm('length', m(s.length, 0.12), 20, 600)], rules: [{ axis: 'y', a: 'arm', af: 'low', b: 'horn', bf: 'high', gap: 0 }, { axis: 'x', a: 'arm', af: 'low', b: 'horn', bf: 'mid', gap: -10 }, ...HOLDS.on[1]('horn', 'case')], joints: [turn('angle', 'y', 'horn', [0, 0, 0])],
    solids: [box('case', [40, 38, 20], [0, 19, 0], '#1d2733', { fixed: true }), box('ears', [55, 3, 20], [0, 30, 0], '#1d2733', { fixed: true }), cyl('horn', 12, 6, [10, 41, 0], '#dddddd', { rides: 'angle' }), box('arm', ['length', 5, 12], [m(s.length, 0.12) / 2, 46.5, 0], color, { rides: 'angle' })] };
  if (icon === 'motor') { const r = m(s.radius, 0.05); return { params: [mm('radius', r, 10, 300)], rules: [{ axis: 'y', a: 'mark', af: 'mid', b: 'wheel', bf: 'mid', gap: 'radius*0.6' }, { axis: 'x', a: 'mark', af: 'low', b: 'wheel', bf: 'high', gap: 0 }], joints: [turn('angle', 'x', 'wheel', [0, 0, 0])],
    solids: [box('foot', [90, 10, 70], [0, 5, 0], '#444b55', { fixed: true }), cyl('can', 50, 80, [0, 'radius+10', 0], color, { turn: [0, 0, 90] }), cyl('shaft', 10, 40, [50, 'radius+10', 0], '#cccccc', { turn: [0, 0, 90], rides: 'angle', finish: 'metal' }), cyl('wheel', '2*radius', 12, [80, 'radius+10', 0], '#7d8794', { turn: [0, 0, 90], rides: 'angle' }), box('mark', [3, 'radius*0.5', 10], [88, r * 1.6 + 10, 0], '#ff5c5c', { rides: 'angle' })] }; }
  if (icon === 'pendulum') { const l = m(s.length, 0.25); return { params: [mm('length', l, 30, 1500)], rules: [{ axis: 'y', a: 'rod', af: 'high', b: 'post', bf: 'high', gap: 0 }, { axis: 'y', a: 'bob', af: 'mid', b: 'rod', bf: 'low', gap: 0 }], joints: [turn('angle', 'z', 'rod', [0, 'length/2', 0])],
    solids: [box('foot', [120, 10, 80], [0, 5, 0], '#3d434c', { fixed: true }), box('post', [15, 'length+80', 15], [0, '(length+80)/2', -30], '#59616b', { fixed: true }), box('rod', [8, 'length', 8], [0, l / 2 + 80, 0], '#bbbbbb', { rides: 'angle' }), cyl('bob', 45, 20, [0, 80, 0], color, { turn: [90, 0, 0], rides: 'angle' })] }; }
  if (icon === 'cart') { const wheel = (id, z) => ['', '_spoke'].map((p) => (p ? box(id + p, [10, 'wheel*1.8', 3], [0, 'wheel', z * 1.19], '#bbbbbb', { rides: `${id}_turn` }) : cyl(id, '2*wheel', 20, [0, 'wheel', z], '#222222', { turn: [90, 0, 0], rides: `${id}_turn`, finish: 'rubber' })));
    return { params: [mm('wheel', m(s.wheel_radius, 0.04), 10, 200)], rules: [], solids: [box('body', [160, 40, 100], [0, 'wheel+20', 0], color, { rides: 'heading' }), ...wheel('left_wheel', -60), ...wheel('right_wheel', 60)],
      joints: [slide('position', 'x'), turn('heading', 'y', '', [0, 0, 0], { rides: 'position' }), ...['left_wheel', 'right_wheel'].map((id) => turn(`${id}_turn`, 'z', id, [0, 0, 0], { rides: 'heading', drive: '-position/wheel*180/pi' }))] }; }
  if (icon === 'linear') { const stroke = m(s.stroke, 0.3); return { params: [mm('stroke', stroke, 50, 2000)], rules: [...HOLDS.on[1]('carriage', 'rail'), { axis: 'x', a: 'carriage', af: 'mid', b: 'rail', bf: 'mid', gap: '-stroke/2' }], joints: [slide('position', 'x', { min: 0, max: 'stroke' })],
    solids: [box('rail', ['stroke+60', 20, 40], [0, 10, 0], '#59616b', { fixed: true }), box('carriage', [50, 30, 60], [-stroke / 2, 35, 0], color, { rides: 'position' })] }; }
  if (icon === 'part' && part?.shape && !part.panel && !part.chain) {
    const k = Number(s.scale || 1), prims = part.shape.filter((p) => !p.hide), low = Math.min(0, ...prims.map((p) => p.p[1] - p.s[1] / 2)), joints = [], at = (p) => [p[0], p[1] - low, p[2]].map((v) => clean(v * k));
    const solids = prims.map((p, i) => {
      const s2 = { id: `piece_${i + 1}`, shape: p.t === 'cyl' ? 'cylinder' : 'box', size: p.s.map((v) => clean(v * k)), at: at(p.p), turn: (p.r || [0, 0, 0]).map(clean), color: p.c };
      if (p.m) {
        const axis = p.a === 'slide' ? 'x' : p.a || 'y', where = p.a === 'slide' ? [0, 0, 0] : axis === 'y' ? at([(p.o || [p.p[0], p.p[2]])[0], low, (p.o || [p.p[0], p.p[2]])[1]]) : axis === 'x' ? at([0, p.p[1], p.p[2]]) : at([p.p[0], p.p[1], 0]);
        let j = joints.find((q) => q.axis === axis && q.at.every((v, c) => Math.abs(v - where[c]) < 1e-6));
        if (!j) { j = { ...(p.a === 'slide' ? slide : turn)(joints.length ? `value_${joints.length + 1}` : 'value', axis, '', where), type: p.a === 'slide' ? 'slide' : 'turn', of: '', at: where, reverse: axis === 'y' }; if (joints.length) j.drive = j.type === joints[0].type ? 'value' : 0; joints.push(j); }
        s2.rides = j.id;
      }
      return s2;
    });
    return { params: [], rules: [], solids, joints };
  }
  return null;
}
