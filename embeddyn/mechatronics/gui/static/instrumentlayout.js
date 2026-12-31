// Where each instrument goes when the whole panel is to be used: columns of different width, filled from top to bottom.
// Nothing here touches the page, so that tests/mechatronics/test_instrument_layout.py can run it.

const GAP = 4;
const PATTERN = [1, 1.6, 2.4];            // how wide a column may be beside another one
const HIDDEN = 0.12;                      // what a card is worth that one has to scroll to
const sum = (list, f) => list.reduce((a, x) => a + f(x), 0);

/** Every set of `n` column widths, in rising order; the narrowest is 1, since only the ratio counts. */
function patterns(n, least = 0) {
  if (!n) return [[]];
  return PATTERN.slice(least).flatMap((p, i) => patterns(n - 1, least + i).map((rest) => [p, ...rest])).filter((p) => least || p[0] === 1 || n === 1);
}

const low = (item) => (item.pin ? item.pin.h : item.min[1]);
/** The height at which a card of this width shows all it has. */
const good = (item, w) => (item.pin ? item.pin.h : Math.max(item.min[1], item.keep ? Math.min(item.ideal[1], (w * item.ideal[1]) / item.ideal[0]) : item.ideal[1]));

/** Heights of the cards of one column. Too little room: their least heights, and the panel scrolls. */
function heights(items, w, H) {
  const room = H - GAP * (items.length - 1), least = items.map(low), need = sum(least, (x) => x);
  if (need >= room) return least;
  const want = items.map((item, i) => Math.max(0, good(item, w) - least[i])), wanted = sum(want, (x) => x), spare = room - need;
  if (wanted >= spare) return least.map((x, i) => x + (want[i] * spare) / wanted);
  const grow = sum(items, (item) => (item.pin ? 0 : item.grow)), rest = spare - wanted;
  return least.map((x, i) => x + want[i] + (grow && !items[i].pin ? (rest * items[i].grow) / grow : 0));
}

function worth(item, w, h) {
  if (item.pin) return item.weight;
  const x = Math.min(1, w / item.ideal[0]), y = Math.min(1, h / item.ideal[1]);
  if (w < item.min[0]) return -1e4;                                // not to be read: rather fewer columns
  // more than enough is still a little better, for a picture as for a console
  const more = item.grow ? 0.06 * Math.min(2, Math.log2(Math.max(1, Math.min(w / item.ideal[0], h / item.ideal[1])))) : 0;
  return item.weight * (Math.sqrt(x * y) + more);
}

function widths(columns, pattern, W) {
  const room = W - GAP * (columns.length - 1);
  const fixed = columns.map((items) => Math.min(room, Math.max(0, ...items.map((i) => (i.pin ? i.pin.w : 0)))));
  const free = room - sum(fixed, (x) => x), share = sum(pattern, (x) => x) - sum(pattern.filter((_, i) => fixed[i]), (x) => x);
  return pattern.map((p, i) => fixed[i] || Math.max(0, (free * p) / share));
}

function columnScore(items, w, H) {
  const hs = heights(items, w, H);
  let y = 0, total = 0;
  items.forEach((item, i) => {
    const seen = Math.max(0, Math.min(1, (H - y) / hs[i]));
    total += worth(item, w, hs[i]) * (HIDDEN + (1 - HIDDEN) * seen);
    y += hs[i] + GAP;
  });
  return total;
}

const score = (columns, pattern, W, H) => { const ws = widths(columns, pattern, W); return ws.some((w) => w <= 0) ? -Infinity : sum(columns.map((c, i) => columnScore(c, ws[i], H)), (x) => x); };

/** Cards of a column in the order of the project; controls before what they control. */
const inOrder = (items) => items.sort((a, b) => (a.control === b.control ? a.order - b.order : a.control ? -1 : 1));

function fill(items, pattern, W, H) {
  const columns = pattern.map(() => []);
  for (const item of [...items].sort((a, b) => b.weight * b.min[1] - a.weight * a.min[1] || a.order - b.order)) {
    let best = -Infinity, at = 0;
    columns.forEach((col, i) => {
      const old = col.slice(); col.push(item); inOrder(col);
      const s = score(columns, pattern, W, H);
      if (s > best + 1e-9) { best = s; at = i; }
      columns[i].splice(0, Infinity, ...old);
    });
    columns[at].push(item); inOrder(columns[at]);
  }
  let now = score(columns, pattern, W, H);
  for (let round = 0; round < 3; round++) {                         // and once more for each: would it be better elsewhere?
    let better = false;
    for (const item of items) {
      const from = columns.findIndex((c) => c.includes(item)), old = columns[from].slice();
      let best = now, at = from;
      columns[from].splice(old.indexOf(item), 1);
      columns.forEach((col, i) => {
        if (i === from) return;
        const kept = col.slice(); col.push(item); inOrder(col);
        const s = score(columns, pattern, W, H);
        if (s > best + 1e-6) { best = s; at = i; }
        col.splice(0, Infinity, ...kept);
      });
      if (at === from) columns[from].splice(0, Infinity, ...old); else { columns[at].push(item); inOrder(columns[at]); better = true; now = best; }
    }
    if (!better) break;
  }
  return { columns, pattern, value: now };
}

/** items: [{id, order, control, min: [w, h], ideal: [w, h], keep, grow, weight, pin: {w, h} or null}].
 *  before: the plan of the last call. It is kept while it is nearly as good, so that nothing jumps about; `hold` keeps it always.
 *  → {rects: {id: {x, y, w, h}}, height, plan} */
export function layout(items, W, H, { before = null, hold = false } = {}) {
  if (!items.length || W < 1 || H < 1) return { rects: {}, height: 0, plan: null };
  const byId = new Map(items.map((i) => [i.id, i]));
  let old = null;
  if (before && before.columns.flat().length === items.length && before.columns.flat().every((id) => byId.has(id))) {
    const columns = before.columns.map((ids) => ids.map((id) => byId.get(id)));
    old = { columns, pattern: before.pattern, value: score(columns, before.pattern, W, H) };
  }
  let best = old;
  if (!(hold && old)) {
    const most = Math.max(1, Math.min(6, items.length, Math.floor(W / 150)));
    let found = null;
    for (let n = 1; n <= most; n++) for (const pattern of patterns(n)) { const one = fill(items, pattern, W, H); if (!found || one.value > found.value + 1e-9) found = one; }
    if (!old || found.value > old.value * 1.04) {
      best = found;
      // read from left to right as in the project
      const rank = best.columns.map((c, i) => ({ i, at: c.length ? sum(c, (x) => x.order) / c.length : Infinity })).sort((a, b) => a.at - b.at).map((r) => r.i);
      best = { ...best, columns: rank.map((i) => best.columns[i]), pattern: rank.map((i) => best.pattern[i]) };
    }
  }
  const used = best.columns.map((c, i) => [c, best.pattern[i]]).filter(([c]) => c.length);
  const columns = used.map((u) => u[0]), pattern = used.map((u) => u[1]), ws = widths(columns, pattern, W), rects = {};
  let x = 0, height = 0;
  columns.forEach((col, i) => {
    const hs = heights(col, ws[i], H);
    let y = 0;
    col.forEach((item, k) => { rects[item.id] = { x, y, w: item.pin ? Math.min(item.pin.w, ws[i]) : ws[i], h: hs[k] }; y += hs[k] + GAP; });
    height = Math.max(height, y - GAP); x += ws[i] + GAP;
  });
  return { rects, height, plan: { columns: columns.map((c) => c.map((i) => i.id)), pattern } };
}

/** What all these names begin with, up to a gap between words: it need not be said on each of many small cards. */
export function shared(names) {
  if (names.length < 3) return '';
  let n = 0;
  while (names.every((name) => n < name.length && name[n] === names[0][n])) n++;
  while (n && !/[\s_:./-]/.test(names[0][n - 1])) n--;
  return n >= 6 && names.every((name) => name.length > n) ? names[0].slice(0, n) : '';
}
