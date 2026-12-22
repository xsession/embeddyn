// Placing boxes by what feeds what, and square wires that go round them. Pure functions: the schematic of the Lab, its
// board editor and its circuit schematic use them.

/** Columns of ids from sources to sinks. edges: [[from, to]]; within a column the order keeps wires from crossing. */
export function layers(ids, edges) {
  const known = new Set(ids), out = new Map(ids.map((id) => [id, []])), into = new Map(ids.map((id) => [id, []]));
  const seen = new Set();
  for (const [a, b] of edges) {
    if (a === b || !known.has(a) || !known.has(b) || seen.has(`${a}\u0000${b}`)) continue;
    seen.add(`${a}\u0000${b}`);
    out.get(a).push(b); into.get(b).push(a);
  }
  // a wire that closes a loop does not push its target further right
  const mark = new Map(), back = new Set();
  for (const start of [...ids].sort((p, q) => into.get(p).length - into.get(q).length)) {
    if (mark.has(start)) continue;
    const stack = [[start, 0]];
    mark.set(start, 1);
    while (stack.length) {
      const top = stack[stack.length - 1], next = out.get(top[0])[top[1]++];
      if (next === undefined) { mark.set(top[0], 2); stack.pop(); } else if (mark.get(next) === 1) back.add(`${top[0]}\u0000${next}`);
      else if (!mark.has(next)) { mark.set(next, 1); stack.push([next, 0]); }
    }
  }
  const waits = new Map(ids.map((id) => [id, into.get(id).filter((a) => !back.has(`${a}\u0000${id}`)).length]));
  const depth = new Map(ids.map((id) => [id, 0])), queue = ids.filter((id) => !waits.get(id));
  for (let k = 0; k < queue.length; k++) {
    for (const b of out.get(queue[k])) {
      if (back.has(`${queue[k]}\u0000${b}`)) continue;
      depth.set(b, Math.max(depth.get(b), depth.get(queue[k]) + 1));
      waits.set(b, waits.get(b) - 1);
      if (!waits.get(b)) queue.push(b);
    }
  }
  // a source stands next to its first reader, not at the far left
  for (const id of ids) if (!into.get(id).length && out.get(id).length) depth.set(id, Math.max(0, Math.min(...out.get(id).map((b) => depth.get(b))) - 1));
  const columns = [];
  for (const id of ids) (columns[depth.get(id)] ||= []).push(id);
  const list = columns.filter(Boolean), at = new Map();
  const number = () => list.forEach((column) => column.forEach((id, k) => at.set(id, k / Math.max(1, column.length - 1 || 1))));
  number();
  for (let sweep = 0; sweep < 6; sweep++) {
    for (const column of sweep % 2 ? [...list].reverse() : list) {
      const pull = (id) => { const near = sweep % 2 ? out.get(id) : into.get(id); return near.length ? near.reduce((sum, n) => sum + at.get(n), 0) / near.length : at.get(id); };
      const want = new Map(column.map((id) => [id, pull(id)]));
      column.sort((p, q) => want.get(p) - want.get(q));
      column.forEach((id, k) => at.set(id, k / Math.max(1, column.length - 1 || 1)));
    }
  }
  return list;
}

/** A place for every box: {id: [x, y]}. size(id) -> {width, height}. Tall columns are folded, so 100 alike parts make a block. */
export function placeBoxes(ids, edges, size, { x0 = 40, y0 = 40, gapX = 130, gapY = 24, snap = 10 } = {}) {
  const columns = layers(ids, edges), places = {}, round = (v) => Math.round(v / snap) * snap;
  const area = ids.reduce((sum, id) => { const s = size(id); return sum + (s.width + gapX) * (s.height + gapY); }, 0);
  const tallest = Math.max(700, Math.sqrt(area) * 0.9, ...ids.map((id) => size(id).height));
  const folded = [];
  for (const column of columns) {
    let part = [], height = 0;
    for (const id of column) {
      const s = size(id);
      if (part.length && height + s.height > tallest) { folded.push(part); part = []; height = 0; }
      part.push(id);
      height += s.height + gapY;
    }
    if (part.length) folded.push(part);
  }
  const heights = folded.map((part) => part.reduce((sum, id) => sum + size(id).height + gapY, -gapY)), widths = folded.map((part) => Math.max(...part.map((id) => size(id).width)));
  // a long chain goes on in the next row, like text
  const widest = Math.max(1600, Math.sqrt(area) * 1.7), rows = [[]];
  let used = 0;
  folded.forEach((_, k) => {
    if (used && used + widths[k] > widest) { rows.push([]); used = 0; }
    rows[rows.length - 1].push(k);
    used += widths[k] + gapX;
  });
  let top = y0;
  for (const row of rows) {
    const most = Math.max(0, ...row.map((k) => heights[k]));
    let x = x0;
    for (const k of row) {
      let y = top + (most - heights[k]) / 2;                 // short columns in the middle: straighter wires
      for (const id of folded[k]) { places[id] = [round(x), round(y)]; y += size(id).height + gapY; }
      x += widths[k] + gapX;
    }
    top += most + gapY + 60;
  }
  return places;
}

/** Does the path [[x, y]…] run through one of the boxes {x0, y0, x1, y1}, or nearer to it than `clear`? */
export function hitsBox(points, boxes, clear = 0) {
  for (let k = 1; k < points.length; k++) {
    const [ax, ay] = points[k - 1], [bx, by] = points[k];
    const x0 = Math.min(ax, bx), x1 = Math.max(ax, bx), y0 = Math.min(ay, by), y1 = Math.max(ay, by);
    for (const b of boxes) if (x1 > b.x0 - clear && x0 < b.x1 + clear && y1 > b.y0 - clear && y0 < b.y1 + clear) return true;
  }
  return false;
}

class Heap {
  constructor() { this.a = []; }
  get size() { return this.a.length; }
  push(item) {
    const a = this.a;
    let k = a.push(item) - 1;
    while (k) { const up = (k - 1) >> 1; if (a[up][0] <= a[k][0]) break; [a[up], a[k]] = [a[k], a[up]]; k = up; }
  }
  pop() {
    const a = this.a, top = a[0], last = a.pop();
    if (a.length) {
      a[0] = last;
      for (let k = 0; ;) { const l = 2 * k + 1, r = l + 1; let m = k; if (l < a.length && a[l][0] < a[m][0]) m = l; if (r < a.length && a[r][0] < a[m][0]) m = r; if (m === k) break; [a[m], a[k]] = [a[k], a[m]]; k = m; }
    }
    return top;
  }
}

/** Runs of wires already drawn, so the next ones do not lie on top of another net's. */
export class Tracks {
  constructor() { this.h = new Map(); this.v = new Map(); }
  add(points, net) {
    for (let k = 1; k < points.length; k++) {
      const [ax, ay] = points[k - 1], [bx, by] = points[k];
      if (ax === bx && ay === by) continue;
      const [map, key, from, to] = ay === by ? [this.h, Math.round(ay), Math.min(ax, bx), Math.max(ax, bx)] : [this.v, Math.round(ax), Math.min(ay, by), Math.max(ay, by)];
      if (!map.has(key)) map.set(key, []);
      map.get(key).push([from, to, net]);
    }
  }
  taken(horizontal, at, from, to, net) {
    const map = horizontal ? this.h : this.v, key = Math.round(at);
    for (let k = key - 3; k <= key + 3; k++) for (const [a, b, other] of map.get(k) || []) if (other !== net && a < to && b > from) return true;
    return false;
  }
  crossings(horizontal, at, from, to, net) {
    let n = 0;
    for (const [key, runs] of horizontal ? this.v : this.h) if (key > from && key < to) for (const [a, b, other] of runs) if (other !== net && a < at && b > at) n++;
    return n;
  }
}

/** The shortest square way from S to T round the boxes, with few bends; null when there is none.
 *  leave / arrive: the direction [dx, dy] at the two ends (null: any). Lengths in the units of the drawing. */
export function routeAround(S, T, boxes, { net = '', tracks = null, margin = 12, lane = 8, leave = [1, 0], arrive = [1, 0], stub = 14, bend = 30, crossing = 12, clear = 0 } = {}) {
  const from = leave ? { x: S.x + leave[0] * stub, y: S.y + leave[1] * stub } : S, to = arrive ? { x: T.x - arrive[0] * stub, y: T.y - arrive[1] * stub } : T;
  // the lines a wire may run on: beside every box in reach (three lanes), and through the ends
  const reach = 260 * (margin / 12), near = boxes.filter((b) => b.x1 > Math.min(from.x, to.x) - reach && b.x0 < Math.max(from.x, to.x) + reach && b.y1 > Math.min(from.y, to.y) - reach && b.y0 < Math.max(from.y, to.y) + reach);
  const xs = new Set([from.x, to.x, (from.x + to.x) / 2]), ys = new Set([from.y, to.y, (from.y + to.y) / 2]);
  for (const b of near) for (let k = 0; k < 3; k++) { const d = margin + k * lane; xs.add(b.x0 - d); xs.add(b.x1 + d); ys.add(b.y0 - d); ys.add(b.y1 + d); }
  const X = [...xs].sort((p, q) => p - q), Y = [...ys].sort((p, q) => p - q), nx = X.length;
  const start = Y.indexOf(from.y) * nx + X.indexOf(from.x), goal = Y.indexOf(to.y) * nx + X.indexOf(to.x);
  const DIRS = [[1, 0], [0, 1], [-1, 0], [0, -1]];
  const dirOf = (d) => (d ? DIRS.findIndex(([x, y]) => x === d[0] && y === d[1]) : -1);
  const first = dirOf(leave), last = dirOf(arrive);
  const best = new Map(), came = new Map(), heap = new Heap(), blocked = new Map();
  const guess = (k) => Math.abs(X[k % nx] - to.x) + Math.abs(Y[Math.floor(k / nx)] - to.y);
  for (const d of first < 0 ? [0, 1, 2, 3] : [first]) { best.set(start * 4 + d, 0); heap.push([guess(start), start * 4 + d]); }
  while (heap.size) {
    const [, state] = heap.pop();
    if (state < 0) continue;
    const at = state >> 2, dir = state & 3, cost = best.get(state);
    if (at === goal && (last < 0 || dir === last)) {
      const points = [];
      for (let s = state; s !== undefined; s = came.get(s)) points.push([X[(s >> 2) % nx], Y[Math.floor((s >> 2) / nx)]]);
      points.reverse();
      return tidy([[S.x, S.y], ...points, [T.x, T.y]]);
    }
    const i = at % nx, j = Math.floor(at / nx);
    for (let d = 0; d < 4; d++) {
      if (d === (dir + 2) % 4) continue;
      const a = i + DIRS[d][0], b = j + DIRS[d][1];
      if (d !== dir) {                                     // turn on the spot
        const next = at * 4 + d, price = cost + bend;
        if (price < (best.get(next) ?? Infinity)) { best.set(next, price); came.set(next, state); heap.push([price + guess(at), next]); }
        continue;
      }
      if (a < 0 || b < 0 || a >= nx || b >= Y.length) continue;
      const key = at * 4 + d;
      if (!blocked.has(key)) blocked.set(key, hitsBox([[X[i], Y[j]], [X[a], Y[b]]], near, clear));
      if (blocked.get(key)) continue;
      const horizontal = d % 2 === 0, low = horizontal ? Math.min(X[i], X[a]) : Math.min(Y[j], Y[b]), high = horizontal ? Math.max(X[i], X[a]) : Math.max(Y[j], Y[b]);
      let price = cost + high - low;
      if (tracks) price += (tracks.taken(horizontal, horizontal ? Y[j] : X[i], low, high, net) ? 400 : 0) + crossing * tracks.crossings(horizontal, horizontal ? Y[j] : X[i], low, high, net);
      const next = (b * nx + a) * 4 + d;
      if (price < (best.get(next) ?? Infinity)) { best.set(next, price); came.set(next, state); heap.push([price + guess(b * nx + a), next]); }
    }
  }
  return null;
}

/** Without repeated points and without points on a straight run. */
export function tidy(points) {
  const out = [];
  for (const p of points) {
    const n = out.length;
    if (n && out[n - 1][0] === p[0] && out[n - 1][1] === p[1]) continue;
    if (n > 1 && ((out[n - 1][0] === p[0] && out[n - 2][0] === p[0]) || (out[n - 1][1] === p[1] && out[n - 2][1] === p[1]))) out[n - 1] = p;
    else out.push(p);
  }
  return out;
}
