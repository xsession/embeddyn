// embeddyn Lab: the views of the Performance workspace beside its map (performance.js): the call tree as a flame graph, the
// timeline of main program, tasks, interrupts and sleep, how regularly things come, the functions around a function, and
// who uses which variable. The numbers are embeddyn/local/coderuntime.py's.

const ROW = 18, LANE = 22, LEFT = 150, AXIS = 22;
const [PARENT, KIND, FUNCTION, NAME, SELF, TOTAL, ENTERED, LONGEST] = [0, 1, 2, 3, 4, 5, 6, 7];

/** A time given in ns, with the unit that fits. */
export function time(ns) {
  const n = Math.abs(ns);
  if (n < 1e3) return `${Math.round(ns)} ns`;
  if (n < 999950) return `${(ns / 1e3).toFixed(n < 1e4 ? 2 : 1)} µs`;
  if (n < 1e9) return `${(ns / 1e6).toFixed(n < 1e7 ? 3 : 2)} ms`;
  return `${(ns / 1e9).toFixed(3)} s`;
}

const moment = (ns) => `at ${(ns / 1e6).toFixed(3)} ms`;

/** What the views need of the page: its helpers and the numbers that it holds. */
export function views(page) {
  const { h, $, size, fitted, heatColour, css, inkOn, count, percent, paint, tip, select } = page;
  const canvas = $('pf-canvas'), box = $('pf-page');
  let tree = null, line = null, timing = null, memory = null, top = -1, bars = [], range = null, follow = true, mark = null, drag = null, kind = '';

  const forget = () => { tree = line = timing = memory = null; top = -1; bars = []; range = null; follow = true; mark = null; };
  const unit = () => (page.heat()?.unit === 'samples' ? 'samples' : 'instructions');

  // -- flame graph -----------------------------------------------------------------------------------------------------------
  function drawFlame() {
    const [g, w, hh] = size(canvas);
    bars = [];
    if (!tree) return;
    const nodes = tree.nodes, kids = new Map();
    nodes.forEach((n, i) => { if (!kids.has(n[PARENT])) kids.set(n[PARENT], []); kids.get(n[PARENT]).push(i); });
    for (const list of kids.values()) list.sort((a, b) => nodes[b][TOTAL] - nodes[a][TOTAL]);
    const most = nodes.reduce((m, n) => Math.max(m, n[SELF]), 0), chosen = page.chosen();
    g.textBaseline = 'middle'; g.font = '11px ui-monospace, Menlo, Consolas, monospace';
    const put = (i, x, y, width) => {
      const n = nodes[i];
      if (width < 0.4 || y > hh) return;
      const own = n[KIND] !== 0, fill = own ? null : heatColour(n[SELF] ? Math.log1p(n[SELF]) / Math.log1p(most) : 0);
      g.globalAlpha = page.matches({ name: n[NAME], file: '' }) || own ? 1 : 0.25;
      g.fillStyle = fill ? css(fill) : paint('--panel2');
      g.fillRect(x, y, Math.max(0.6, width - 1), ROW - 1);
      if (width > 24) { g.fillStyle = fill ? inkOn(fill) : paint('--text'); g.fillText(fitted(g, n[NAME], width - 8), x + 4, y + ROW / 2); }
      if (n[FUNCTION] >= 0 && n[FUNCTION] === chosen) { g.strokeStyle = paint('--accent'); g.lineWidth = 2; g.strokeRect(x + 1, y + 1, Math.max(1, width - 3), ROW - 3); }
      g.globalAlpha = 1;
      bars.push({ i, x, y, w: width, h: ROW });
      let at = x;
      for (const kid of kids.get(i) || []) { const part = n[TOTAL] ? (nodes[kid][TOTAL] / n[TOTAL]) * width : 0; put(kid, at, y + ROW, part); at += part; }
    };
    if (top >= nodes.length) top = -1;
    const above = [];
    for (let i = top; i >= 0 && nodes[i][PARENT] >= 0; i = nodes[i][PARENT]) above.unshift(nodes[i][PARENT]);
    let y = 0;
    for (const i of above) {                                       // the way down to the part that is shown
      g.fillStyle = paint('--panel2'); g.fillRect(0, y, w, ROW - 1); g.fillStyle = paint('--muted'); g.fillText(nodes[i][NAME], 4, y + ROW / 2);
      bars.push({ i, x: 0, y, w, h: ROW }); y += ROW;
    }
    if (top >= 0) put(top, 0, y, w);
    else {
      const roots = kids.get(-1) || [], all = roots.reduce((sum, i) => sum + nodes[i][TOTAL], 0);
      let at = 0;
      for (const i of roots) { const part = all ? (nodes[i][TOTAL] / all) * w : 0; put(i, at, y, part); at += part; }
    }
  }
  function flameTip(e, bar) {
    const n = tree.nodes[bar.i], all = tree.nodes.reduce((sum, x) => sum + x[SELF], 0) || 1;
    tip(e, n[NAME], `${count(n[TOTAL])} ${unit()} with what it calls (${percent(n[TOTAL] / all)})`, n[KIND] ? '' : `${count(n[SELF])} of its own`, n[ENTERED] ? `called ${n[ENTERED] === 1 ? 'once' : `${count(n[ENTERED])} times`} here` : '',
      n[LONGEST] ? `longest: ${time(n[LONGEST])}` : '', bar.i === top ? 'Click to see all' : 'Click to see it alone');
  }

  // -- timeline --------------------------------------------------------------------------------------------------------------
  /** The tracks: a row for each task or the main program, each interrupt, and sleep. */
  function tracks() {
    if (line.tracks) return line.tracks;
    const seen = new Map();
    for (const [, node] of line.changes) seen.set(node, (seen.get(node) || 0) + 1);
    const list = [...seen.keys()].map((node) => ({ node, name: node < 0 ? 'asleep' : line.nodes[node][NAME], order: node < 0 ? 2 : line.nodes[node][KIND] === 1 ? 0 : 1, times: seen.get(node) }));
    list.sort((a, b) => a.order - b.order || a.node - b.node);
    return (line.tracks = list);
  }
  const lowest = () => (line.changes.length ? Math.min(line.changes[0][0], line.moments[0]?.[0] ?? Infinity) : line.start_ns);
  const after = (rows, t) => { let a = 0, b = rows.length; while (a < b) { const m = (a + b) >> 1; if (rows[m][0] <= t) a = m + 1; else b = m; } return a; };

  function drawTime() {
    const [g, w, hh] = size(canvas);
    bars = [];
    if (!line) return;
    const list = tracks(), t0 = lowest(), t1 = line.now_ns, wide = w - LEFT - 6;
    if (!list.length || wide < 20) return;
    if (!range || follow) { const span = range ? Math.min(range[1] - range[0], t1 - t0) : t1 - t0; range = [Math.max(t0, t1 - span), t1]; }
    const [from, to] = range, x = (t) => LEFT + ((t - from) / (to - from || 1)) * wide;
    g.font = '11px Inter, system-ui, sans-serif'; g.textBaseline = 'middle';
    // the clock
    const step = [1, 2, 5].flatMap((m) => Array.from({ length: 11 }, (_, e) => m * 10 ** (e + 1))).sort((a, b) => a - b).find((s) => ((to - from) / s) * 90 < wide) || 1e11;
    for (let t = Math.ceil(from / step) * step; t <= to; t += step) {
      g.strokeStyle = paint('--line'); g.lineWidth = 1; g.beginPath(); g.moveTo(Math.round(x(t)) + 0.5, AXIS - 5); g.lineTo(Math.round(x(t)) + 0.5, hh); g.stroke();
      g.fillStyle = paint('--muted'); g.textAlign = 'center'; if (x(t) > LEFT + 24 && x(t) < w - 30) g.fillText(step >= 1e6 ? `${+(t / 1e6).toFixed(2)} ms` : `${+(t / 1e3).toFixed(3)} µs`, x(t), 8);
    }
    g.textAlign = 'left';
    const colour = (node) => (node < 0 ? paint('--cold-line') : line.nodes[node][KIND] === 1 ? paint('--accent2') : paint('--heat-3'));
    const run = (rows, each) => { for (let i = Math.max(0, after(rows, from) - 1); i < rows.length && rows[i][0] < to; i++) each(rows[i][1], Math.max(from, rows[i][0]), Math.min(to, rows[i + 1]?.[0] ?? t1), i); };
    const rowOf = new Map(list.map((t, i) => [t.node, i]));
    list.forEach((t, i) => {
      const y = AXIS + i * LANE;
      if (i % 2 === 0) { g.fillStyle = paint('--panel'); g.fillRect(0, y, w, LANE); }
      g.fillStyle = paint('--text-soft'); g.fillText(fitted(g, t.name, LEFT - 14), 6, y + LANE / 2);
    });
    const last = new Float64Array(list.length).fill(-1);             // many short ones share a pixel: one rectangle is enough
    run(line.changes, (node, a, b, i) => {
      const at = rowOf.get(node), left = x(a), right = Math.max(left + 1, x(b));
      if (right <= last[at]) return;
      last[at] = Math.floor(right);
      g.fillStyle = colour(node); g.fillRect(left, AXIS + at * LANE + 4, right - left, LANE - 8);
      bars.push({ change: i, x: left, y: AXIS + at * LANE, w: right - left, h: LANE });
    });
    // the calls below: what is on the stack
    const base = AXIS + list.length * LANE + 24, first = line.moments[0]?.[0] ?? Infinity;
    g.fillStyle = paint('--muted');
    g.fillText(line.moments_lost && from < first ? `Functions: kept for the latest ${time(t1 - first)}. Zoom in there to see them` : page.heat()?.unit === 'samples' ? 'Functions, where the samples hit' : 'Functions, the called below the caller', 6, base - 12);
    const deep = [], open = [];                                       // depth → where the last rectangle ended; the calls that go on
    const chosen = page.chosen();
    const close = (d, t) => {
      const o = open[d]; if (!o) return; open[d] = null;
      const left = x(o.t), right = x(t), y = base + d * ROW;
      if (y > hh || right - left < 0.5 && right <= (deep[d] ?? -1)) return;
      deep[d] = Math.floor(right + 0.5);
      const n = line.nodes[o.node], fill = n[FUNCTION] === chosen && chosen !== null ? null : colour(line.nodes[rootOf(o.node)][KIND] === 2 ? o.node : rootOf(o.node));
      g.globalAlpha = 0.45 + 0.4 * (d % 2); g.fillStyle = fill || paint('--accent'); g.fillRect(left, y, Math.max(0.7, right - left - (right - left > 3 ? 1 : 0)), ROW - 1); g.globalAlpha = 1;
      if (right - left > 30) { g.fillStyle = paint('--text'); g.fillText(fitted(g, n[NAME], right - left - 6), left + 3, y + ROW / 2); }
      bars.push({ node: o.node, a: o.t, b: t, x: left, y, w: right - left, h: ROW });
    };
    run(line.moments, (node, a) => {
      const path = [];
      for (let n = node; n >= 0 && line.nodes[n][KIND] === 0; n = line.nodes[n][PARENT]) path.unshift(n);
      for (let d = 0; d < Math.max(open.length, path.length); d++) {
        if (open[d] && open[d].node === path[d]) continue;
        for (let k = d; k < open.length; k++) close(k, a);
        for (let k = d; k < path.length; k++) open[k] = { node: path[k], t: a };
        break;
      }
    });
    for (let d = 0; d < open.length; d++) close(d, to);
    if (mark !== null && mark >= from && mark <= to) { g.strokeStyle = paint('--accent'); g.lineWidth = 1.5; g.beginPath(); g.moveTo(x(mark), AXIS - 6); g.lineTo(x(mark), hh); g.stroke(); }
  }
  const rootOf = (n) => { while (line.nodes[n][PARENT] >= 0) n = line.nodes[n][PARENT]; return n; };
  const timeAt = (px) => range[0] + ((px - LEFT) / (canvas.clientWidth - LEFT - 6)) * (range[1] - range[0]);
  function zoomTo(from, to) {
    const t0 = lowest(), t1 = line.now_ns, span = Math.min(t1 - t0, Math.max(200, to - from));
    from = Math.max(t0, Math.min(from, t1 - span));
    range = [from, from + span]; follow = from + span >= t1 - 1; draw();
  }
  function timeTip(e, bar, px) {
    const at = timeAt(px), marked = mark === null ? '' : `${time(at - mark)} after the mark`;
    if (!bar) return px > LEFT ? tip(e, moment(at), marked, mark === null ? 'Click sets a mark to measure from' : '') : tip(e);
    if (bar.node !== undefined) return tip(e, line.nodes[bar.node][NAME], time(bar.b - bar.a), moment(bar.a), marked);
    const [from, node] = line.changes[bar.change], to = line.changes[bar.change + 1]?.[0] ?? line.now_ns;
    tip(e, node < 0 ? 'asleep' : line.nodes[node][NAME], time(to - from), moment(from), marked);
  }

  // -- timing ----------------------------------------------------------------------------------------------------------------
  const NAMES = { loop: 'main loop', interrupt: 'interrupt', function: 'function' };
  function drawTiming() {
    const rows = timing.rows, samples = timing.unit === 'samples', find = (r) => page.matches({ name: r.name, file: r.in });
    const cell = (value, title) => h('td', { title }, value);
    const kept = box.scrollTop;
    box.replaceChildren(
      h('h3', {}, 'How regularly it comes'),
      h('p', { class: 'note' }, samples ? (timing.way === 'SWO' ? 'Measured on the chip, by its own clock.' : 'The chip was only sampled: it tells no times. They need the SWO pin.')
        : page.heat()?.cycles?.exact ? 'Times of the emulated clock, by the cycles that the emulated core counts.' : 'Times of the emulated clock: every instruction takes the same time there. Sleep and the period of timers are exact, the length of code is as good as that assumption.'),
      rows.length ? h('table', { class: 'mon-table pf-list' }, h('thead', {}, h('tr', {}, ['What', '', 'Times', 'Shortest period', 'Mean period', 'Longest period', 'Varies by', 'Longest run'].map((x) => h('th', {}, x)))),
        h('tbody', {}, rows.filter(find).slice(0, 200).map((r) => h('tr', { tabindex: 0, 'data-index': r.function >= 0 ? r.function : null, class: r.function === page.chosen() ? 'on' : null },
          cell([h('b', {}, r.name), r.line ? ` line ${r.line}` : '', r.in ? h('small', {}, ` in ${r.in}`) : ''], r.name), cell(NAMES[r.kind]), cell(count(r.count)), cell(time(r.least)), cell(time(r.mean)), cell(time(r.most)),
          cell(r.mean ? percent((r.most - r.least) / r.mean) : ''), cell(r.longest ? time(r.longest) : '–', 'from the entry to the return, with the interrupts in between'))))) : h('p', {}, samples ? 'No interrupt has come.' : 'Nothing has come twice yet.'),
      h('h3', {}, 'Deepest stack so far'),
      timing.deepest.length && !samples ? h('table', { class: 'mon-table pf-list' }, h('tbody', {}, timing.deepest.map((d) => h('tr', {}, cell([h('b', {}, d.name), d.interrupt ? h('small', {}, ' interrupt') : '']), cell(d.bytes || d.complete ? `${d.bytes}${d.complete ? '' : '+'} bytes` : 'not known'),
        cell(d.chain.join(' → '), d.complete ? null : 'The firmware does not say how much stack some of these functions take'))))) : h('p', {}, samples ? 'Samples do not tell who called whom.' : 'Nothing has run.'),
      samples ? '' : h('p', { class: 'note' }, 'Of the calls that really happened, by the frame sizes in the debug information. An interrupt adds its own on top, and what the core saves: 32 to 104 bytes on a Cortex-M.'));
    box.scrollTop = kept;
  }

  // -- call graph ------------------------------------------------------------------------------------------------------------
  const BOX = [152, 30, 50, 10];                                    // width, height, gap across, gap down
  function drawCalls() {
    const heat = page.heat(), by = page.functions();
    const centre = page.chosen() ?? [...by.values()].filter((f) => heat.edges.some((e) => e[0] === f.index || e[1] === f.index)).sort((a, b) => b.instructions - a.instructions)[0]?.index;
    if (centre === undefined || !heat.edges.length) return void box.replaceChildren(h('p', {}, heat.unit === 'samples' ? 'Samples of a real chip do not tell who called whom. The emulation does.' : 'No function has called another one yet.'));
    const ring = (from, side) => heat.edges.filter((e) => e[side] === from).sort((a, b) => b[2] - a[2]);
    const columns = [[], [], [{ index: centre }], [], []], links = [], heads = ['', 'entered from', 'this function', 'enters', ''];
    const grow = (from, to, side, most) => {
      for (const node of columns[from]) for (const e of ring(node.index, side).slice(0, most)) {
        const other = e[1 - side];
        if (other === centre) continue;
        let there = columns[to].find((x) => x.index === other);
        if (!there) { if (columns[to].length >= 14) continue; there = { index: other }; columns[to].push(there); }
        links.push(side ? { a: there, b: node, n: e[2] } : { a: node, b: there, n: e[2] });
      }
    };
    grow(2, 1, 1, 12); grow(1, 0, 1, 4); grow(2, 3, 0, 12); grow(3, 4, 0, 4);
    for (const at of [4, 3, 1, 0]) if (!columns[at].length) { columns.splice(at, 1); heads.splice(at, 1); }
    const [bw, bh, gx, gy] = BOX, tall = Math.max(...columns.map((c) => c.length)) * (bh + gy) + 34, wide = columns.length * (bw + gx) - gx + 8;
    columns.forEach((c, i) => c.forEach((n, k) => { n.x = 4 + i * (bw + gx); n.y = 28 + (tall - 34 - c.length * (bh + gy)) / 2 + k * (bh + gy); }));
    const NS = 'http://www.w3.org/2000/svg', s = (tag, attrs, ...kids) => { const n = document.createElementNS(NS, tag); for (const [k, v] of Object.entries(attrs)) if (v !== null && v !== undefined) n.setAttribute(k, v); n.append(...kids); return n; };
    const most = Math.max(...links.map((l) => l.n), 1), hottest = Math.max(...[...by.values()].map((f) => f.instructions), 1);
    const svg = s('svg', { viewBox: `0 0 ${wide} ${tall}`, width: wide, height: tall, role: 'img', 'aria-label': `Callers and callees of ${by.get(centre).name}` });
    heads.forEach((t, i) => svg.append(s('text', { x: 4 + i * (bw + gx) + bw / 2, y: 14, class: 'pf-gsub', 'text-anchor': 'middle' }, t)));
    for (const l of links) {
      const x0 = l.a.x + bw, y0 = l.a.y + bh / 2, x1 = l.b.x, y1 = l.b.y + bh / 2, mid = (x0 + x1) / 2, words = s('title', {}, `${by.get(l.a.index).name} → ${by.get(l.b.index).name}: ${l.n.toLocaleString('en')} times`);
      svg.append(s('path', { d: `M${x0} ${y0}C${mid} ${y0} ${mid} ${y1} ${x1} ${y1}`, class: 'pf-link', 'stroke-width': 1 + 5 * (Math.log1p(l.n) / Math.log1p(most)) }, words));
      if (l.a.index === centre || l.b.index === centre) svg.append(s('text', { x: l.b.index === centre ? x0 + 6 : x1 - 6, y: (l.b.index === centre ? y0 : y1) - 4, class: 'pf-gsub', 'text-anchor': l.b.index === centre ? 'start' : 'end' }, `× ${count(l.n)}`));
    }
    const pen = document.createElement('canvas').getContext('2d'); pen.font = '11px ui-monospace, Menlo, Consolas, monospace';
    for (const c of columns) for (const n of c) {
      const f = by.get(n.index), fill = heatColour(f.instructions ? Math.log1p(f.instructions) / Math.log1p(hottest) : 0), ink = inkOn(fill);
      const go = () => select(n.index), node = s('g', { transform: `translate(${n.x} ${n.y})`, class: `pf-gnode${n.index === centre ? ' on' : ''}`, tabindex: 0, role: 'button', 'aria-label': f.name },
        s('title', {}, `${f.name}\n${f.file}\n${f.instructions.toLocaleString('en')} instructions`), s('rect', { width: bw, height: bh, fill: css(fill) }),
        s('text', { x: 6, y: 13, fill: ink }, fitted(pen, f.name, bw - 12)), s('text', { x: 6, y: 25, fill: ink, class: 'pf-gsmall' }, `${f.file.split('/').at(-1)} · ${count(f.instructions)}`));
      node.onclick = go; node.onkeydown = (e) => { if (e.key === 'Enter') go(); };
      svg.append(node);
    }
    box.replaceChildren(svg);
  }

  // -- memory ----------------------------------------------------------------------------------------------------------------
  const KINDS = { variable: 'variables', register: 'peripheral registers', other: 'stack, heap and other memory', constant: 'constants' };
  function drawMemory(live) {
    const heat = page.heat(), kept = box.scrollTop, again = () => (live ? page.act('memory') : page.run('memory'));
    if (heat.unit === 'samples') return void box.replaceChildren(h('p', {}, 'A real chip does not tell every access to its memory. The emulation does.'));
    if (memory.state === 'off') return void box.replaceChildren(h('p', {}, 'Which function reads and writes which variable and which register. Counting it makes the emulation slower, so it begins when you ask for it.'),
      h('button', { class: 'primary', onclick: again }, live ? 'Count accesses to memory' : 'Run the project and count them'));
    const shown = kind || (memory.rows.some((r) => r.kind === 'variable') ? 'variable' : memory.rows[0]?.kind) || 'variable', by = page.functions();
    const rows = memory.rows.filter((r) => r.kind === shown && (page.matches({ name: r.name, file: '' }) || r.by.some((b) => page.matches(by.get(b[0]) || { name: '', file: '' }))));
    const most = Math.max(...rows.flatMap((r) => r.words.map((x) => x[1] + x[2])), 1);
    box.replaceChildren(
      h('div', { class: 'pf-kinds' }, Object.entries(KINDS).map(([k, name]) => h('button', { 'aria-pressed': String(k === shown), onclick: () => { kind = k; drawMemory(live); } }, `${name} (${memory.rows.filter((r) => r.kind === k).length})`))),
      memory.state === 'taken' || memory.state === 'lost' ? h('p', { class: 'note' }, 'A model of a flash memory in this chip needs Renode\'s only place to watch memory: the accesses are not, or no longer, counted.') : '',
      h('table', { class: 'mon-table pf-list pf-memory' }, h('thead', {}, h('tr', {}, ['Name', 'Address', 'Bytes', 'Read', 'Written', 'Word by word', 'Used by'].map((x) => h('th', {}, x)))),
        h('tbody', {}, rows.slice(0, 200).map((r) => h('tr', {}, h('td', { title: r.name }, h('b', {}, r.name)), h('td', {}, `0x${r.address.toString(16).padStart(8, '0')}`), h('td', {}, String(r.size)), h('td', {}, count(r.reads)), h('td', {}, count(r.writes)),
          h('td', {}, strip(r, most)), h('td', {}, h('div', { class: 'pf-links' }, r.by.slice(0, 6).map(([f, reads, writes]) => (f < 0 ? h('span', {}, '?') : h('button', { onclick: () => select(f), title: `reads ${reads.toLocaleString('en')}, writes ${writes.toLocaleString('en')}` },
            `${by.get(f)?.name} ${reads && writes ? 'rw' : writes ? 'w' : 'r'}`))), r.by.length > 6 ? h('span', {}, `and ${r.by.length - 6} more`) : '')))))),
      rows.length ? '' : h('p', {}, 'None has been used.'));
    box.scrollTop = kept;
  }
  function strip(row, most) {
    const words = Math.max(1, Math.ceil(row.size / 4)), cells = Math.min(words, 48), each = words / cells, sums = new Array(cells).fill(0);
    for (const [offset, r, w] of row.words) { const at = Math.min(cells - 1, Math.floor(offset / 4 / each)); sums[at] = Math.max(sums[at], r + w); }
    return h('span', { class: 'pf-strip', title: words > cells ? `each box is ${Math.round(each * 4)} bytes` : 'each box is 4 bytes' }, sums.map((n) => h('i', { style: `background:${n ? css(heatColour(Math.log1p(n) / Math.log1p(most))) : 'var(--cold)'}` })));
  }

  // -- together --------------------------------------------------------------------------------------------------------------
  let shown = 'map', isLive = false;
  const ASKS = { flame: 'tree', time: 'timeline', timing: 'timing', memory: 'memory' };
  async function load(live) {
    isLive = live;
    const view = shown, what = ASKS[view];
    if (what) {
      const now = await page.ask(what);
      if (!now || view !== shown) return;
      if (now.waiting) return void (view === 'time' && box.replaceChildren());
      if (view === 'flame') tree = now; else if (view === 'time') line = now; else if (view === 'timing') timing = now; else memory = now;
    }
    draw();
  }
  function draw() {
    const onCanvas = shown === 'flame' || shown === 'time';
    canvas.hidden = !onCanvas || !page.heat(); box.hidden = shown === 'map' || onCanvas || !page.heat();
    if (!page.heat()) return;
    if (shown === 'flame') drawFlame();
    else if (shown === 'time') drawTime();
    else if (shown === 'timing') { if (timing) drawTiming(); else box.replaceChildren(); }
    else if (shown === 'calls') drawCalls();
    else if (shown === 'memory') { if (memory) drawMemory(isLive); else box.replaceChildren(); }
  }
  const hit = (e) => { const r = canvas.getBoundingClientRect(), x = e.clientX - r.left, y = e.clientY - r.top; for (let i = bars.length - 1; i >= 0; i--) { const b = bars[i]; if (x >= b.x && x < b.x + Math.max(2, b.w) && y >= b.y && y < b.y + b.h) return b; } return null; };
  canvas.onpointerdown = (e) => { if (shown === 'time' && line && range) { drag = { x: e.clientX, from: range, moved: false }; canvas.setPointerCapture(e.pointerId); } };
  canvas.onpointermove = (e) => {
    if (drag) {
      const by = e.clientX - drag.x;
      if (Math.abs(by) > 3) drag.moved = true;
      if (drag.moved) { const shift = (by / (canvas.clientWidth - LEFT - 6)) * (drag.from[1] - drag.from[0]); tip(e); return zoomTo(drag.from[0] - shift, drag.from[1] - shift); }
    }
    const bar = hit(e);
    canvas.style.cursor = shown === 'flame' && bar ? 'pointer' : '';
    if (shown === 'flame') { if (bar && tree) flameTip(e, bar); else tip(e); } else if (line && range) timeTip(e, bar, e.clientX - canvas.getBoundingClientRect().left);
  };
  canvas.onpointerup = (e) => {
    const was = drag; drag = null;
    if (shown === 'time' && line && range && was && !was.moved) {
      const px = e.clientX - canvas.getBoundingClientRect().left, bar = hit(e);
      if (px > LEFT) mark = timeAt(px);
      const node = bar?.node ?? (bar ? line.changes[bar.change][1] : -1);
      if (node >= 0 && line.nodes[node][FUNCTION] >= 0) select(line.nodes[node][FUNCTION]); else draw();
    }
  };
  canvas.onpointerleave = (e) => tip(e);
  canvas.onclick = (e) => {
    if (shown !== 'flame' || !tree) return;
    const bar = hit(e);
    if (!bar) return;
    top = bar.i === top ? -1 : bar.i;
    tip(e);
    if (tree.nodes[bar.i][FUNCTION] >= 0 && top >= 0) select(tree.nodes[bar.i][FUNCTION]); else draw();
  };
  canvas.addEventListener('wheel', (e) => {
    if (shown !== 'time' || !line || !range) return;
    e.preventDefault();
    if (e.shiftKey || Math.abs(e.deltaX) > Math.abs(e.deltaY)) { const by = ((e.deltaX || e.deltaY) / canvas.clientWidth) * (range[1] - range[0]); return zoomTo(range[0] + by, range[1] + by); }
    const at = Math.max(range[0], timeAt(e.clientX - canvas.getBoundingClientRect().left)), f = Math.exp(Math.max(-1, Math.min(1, e.deltaY / 200)));
    zoomTo(at - (at - range[0]) * f, at + (range[1] - at) * f);
  }, { passive: false });
  canvas.onkeydown = (e) => {
    if (shown !== 'time' || !range) return;
    const span = range[1] - range[0], mid = (range[0] + range[1]) / 2;
    const to = { ArrowLeft: [range[0] - span / 5, range[1] - span / 5], ArrowRight: [range[0] + span / 5, range[1] + span / 5], '+': [mid - span / 4, mid + span / 4], '-': [mid - span, mid + span], 0: [lowest(), line.now_ns] }[e.key];
    if (to) { e.preventDefault(); zoomTo(...to); }
  };
  const row = (e) => { const tr = e.target.closest('tr[data-index]'); if (tr) select(Number(tr.dataset.index)); };
  box.onclick = row;
  box.onkeydown = (e) => { if (e.key === 'Enter') row(e); };
  return { load, draw, forget, show: (view) => { shown = view; tip({}); draw(); }, all: () => { if (shown === 'time' && line) { mark = null; zoomTo(lowest(), line.now_ns); } else { top = -1; draw(); } }, get view() { return shown; } };
}
