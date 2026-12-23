// Draws an RF design as a schematic. Nobody places anything: the nodes go from port 1 to the right, parts to ground hang below their node.
const NS = 'http://www.w3.org/2000/svg';
const el = (tag, attrs = {}, ...kids) => { const e = document.createElementNS(NS, tag); for (const [k, v] of Object.entries(attrs)) if (v != null) e.setAttribute(k, v); e.append(...kids); return e; };
const GND = new Set(['0', 'gnd', 'GND']);
const STEP = 66, SERIES = 92, ROW = 128, LANE = 34;
const path = (d, cls = 'wire') => el('path', { d, class: cls });

/** The pins a part carries the signal between; the others are drawn to its box. */
function way(part) {
  const n = part.nodes, live = n.filter((x) => !GND.has(x));
  if (part.type === 'NPN' || part.type === 'FET') { const [out, inp, low] = n; if (!GND.has(out) && !GND.has(inp)) return { from: inp, to: out, more: GND.has(low) ? [] : [low] }; }
  if (part.type === 'CLIN' || part.type === 'MCLIN') return { from: n[0], to: n[3], more: [n[1], n[2]].filter((x) => !GND.has(x)) };
  if (live.length < 2 || live[0] === live[1]) return { shunt: live[0] };
  return { from: live[0], to: live[1], more: live.slice(2) };
}
const label = (p) => {
  const v = { R: p.r, L: p.l, C: p.c, VDC: p.v && `${p.v} V`, ATT: p.db && `${p.db} dB`, AMP: p.gain && `${p.gain} dB`, SNP: p.file, TLIN: `${p.z} Ω ${p.deg}°`, TLOC: `${p.z} Ω ${p.deg}°`, TLSC: `${p.z} Ω ${p.deg}°`, CLIN: `${p.ze}/${p.zo} Ω`, MCLIN: `${p.w}, ${p.s}`, XFMR: `${p.n} : 1`, VIA: p.d }[p.type];
  return String(v ?? (p.l ? `${p.w}, ${p.l}` : p.type));
};

/** A symbol 46 long, along x from 0, centred on y = 0. */
function symbol(type, turn = 0) {
  const g = el('g', { class: 'sym' }), add = (d, cls) => g.append(path(d, cls || 'part'));
  if (type === 'R') add('M0 0H8L11 -7L17 7L23 -7L29 7L35 -7L38 0H46');
  else if (type === 'L') add('M0 0H7a4 4 0 0 1 8 0a4 4 0 0 1 8 0a4 4 0 0 1 8 0a4 4 0 0 1 8 0H46');
  else if (type === 'C') add('M0 0H20M20 -9V9M26 -9V9M26 0H46');
  else if (type === 'D') add('M0 0H15M15 -8V8L30 0ZM30 -8V8M30 0H46');
  else if (type === 'AMP') add('M0 0H9M9 -13V13L36 0ZM36 0H46');
  else if (['TLIN', 'TLOC', 'TLSC', 'MLIN', 'MLOC', 'MLSC', 'SLIN', 'CPWG', 'COAX'].includes(type)) { add('M0 0H6M40 0H46'); g.append(el('rect', { x: 6, y: -5, width: 34, height: 10, class: `part line${type.startsWith('M') ? ' copper' : ''}` })); }
  else if (type === 'CLIN' || type === 'MCLIN') { add('M0 0H6M40 0H46'); g.append(el('rect', { x: 6, y: -5, width: 34, height: 7, class: `part line${type === 'MCLIN' ? ' copper' : ''}` }), el('rect', { x: 6, y: 5, width: 34, height: 7, class: `part line${type === 'MCLIN' ? ' copper' : ''}` })); }
  else { add('M0 0H6M40 0H46'); g.append(el('rect', { x: 6, y: -13, width: 34, height: 26, rx: 2, class: 'part' }), el('text', { x: 23, y: 3.5, class: 'kind', transform: turn ? `rotate(${-turn} 23 0)` : null }, { NPN: 'BJT', FET: 'FET', ATT: 'ATT', SNP: 'S', XFMR: 'n:1', VDC: 'V', VIA: 'via' }[type] || type)); }
  return g;
}

export function draw(host, doc, { selected, hot = {}, onselect, onmenu, onopen }) {
  const parts = doc.parts || [], ports = doc.ports || [];
  const nodes = [...new Set(parts.flatMap((p) => p.nodes || []).filter((n) => n && !GND.has(n)))];
  for (const p of ports) if (p.node && !nodes.includes(p.node)) nodes.push(p.node);
  const ways = new Map(parts.map((p) => [p, way(p)]));
  const next = new Map(nodes.map((n) => [n, new Set()]));
  for (const w of ways.values()) if (w.from) for (const [a, b] of [[w.from, w.to], ...w.more.map((m) => [w.from, m])]) { next.get(a)?.add(b); next.get(b)?.add(a); }
  // a transistor's third pin with one part to ground is drawn right under the transistor
  const hung = (n) => parts.filter((p) => ways.get(p).shunt === n);
  const under = new Map();
  for (const [p, w] of ways) if ((p.type === 'NPN' || p.type === 'FET') && w.more?.length === 1) { const m = w.more[0]; if (m !== w.from && m !== w.to && hung(m).length === 1 && next.get(m).size === 1 && !ports.some((q) => q.node === m)) { under.set(p, m); w.more = []; next.get(w.from).delete(m); } }
  const low = new Set(under.values());
  for (const n of low) nodes.splice(nodes.indexOf(n), 1);
  // columns by distance from port 1, port 2 last; rows: the main line first, then whatever leaves it
  const col = new Map(), row = new Map(), used = new Set();
  const claim = (n, c, r) => { while (used.has(`${c},${r}`)) r++; col.set(n, c); row.set(n, r); used.add(`${c},${r}`); };
  const walk = (root, r) => { claim(root, 0, r); const queue = [root]; while (queue.length) { const n = queue.shift(); for (const m of next.get(n)) if (!col.has(m)) { claim(m, col.get(n) + 1, row.get(n)); queue.push(m); } } };
  const main = [];
  if (ports[0]?.node && ports[1]?.node && next.has(ports[0].node)) {                    // the shortest way from port 1 to port 2 is the top line
    const back = new Map([[ports[0].node, null]]), queue = [ports[0].node];
    while (queue.length) { const n = queue.shift(); for (const m of next.get(n)) if (!back.has(m)) { back.set(m, n); queue.push(m); } }
    if (back.has(ports[1].node)) for (let n = ports[1].node; n != null; n = back.get(n)) main.unshift(n);
  }
  main.forEach((n, i) => claim(n, i, 0));
  { const queue = [...main]; while (queue.length) { const n = queue.shift(); for (const m of next.get(n)) if (!col.has(m)) { claim(m, col.get(n) + (col.get(n) === 0 || main.includes(n) ? 0 : 1), row.get(n) + 1); queue.push(m); } } }
  for (const n of [...ports.map((p) => p.node), ...nodes]) if (n && !col.has(n)) walk(n, Math.max(-1, ...row.values()) + 1);
  const hang = new Map(nodes.map((n) => [n, []]));
  for (const [p, w] of ways) if (w.shunt && !low.has(w.shunt)) hang.get(w.shunt).push(p);
  const between = new Map();
  for (const [p, w] of ways) if (w.from) { const k = [w.from, w.to].sort().join('\0'); if (!between.has(k)) between.set(k, []); between.get(k).push(p); }
  const cols = Math.max(0, ...col.values()) + 1, rows = Math.max(0, ...row.values()) + 1;
  const width = Array.from({ length: cols }, (_, c) => Math.max(0, ...nodes.filter((n) => col.get(n) === c).map((n) => Math.max(0, hang.get(n).length - 1) * STEP)));
  const x0 = [58];
  for (let c = 1; c < cols; c++) x0[c] = x0[c - 1] + width[c - 1] + SERIES + 26;
  const up = Array.from({ length: rows }, (_, r) => Math.max(1, ...[...between.values()].filter((l) => { const w = ways.get(l[0]); return Math.min(row.get(w.from), row.get(w.to)) === r; }).map((l) => l.length)));
  const y0 = []; let y = 24; for (let r = 0; r < rows; r++) { y += 22 + (up[r] - 1) * LANE; y0[r] = y; y += ROW - 22; }
  const at = (n) => ({ x: x0[col.get(n)], y: y0[row.get(n)], end: x0[col.get(n)] + Math.max(0, hang.get(n).length - 1) * STEP });
  const W = x0[cols - 1] + width[cols - 1] + 90, H = y + 6;
  const svg = el('svg', { viewBox: `0 0 ${W} ${H}`, width: W, height: H, role: 'group' });
  const wires = el('g'), things = el('g'), names = el('g');
  svg.append(wires, things, names);
  const put = (p, transform, tx, ty, anchor = 'middle') => {
    const g = el('g', { class: `rf-part${p === selected ? ' sel' : ''}${p.off ? ' off' : ''}${hot[p.id] ? ' bad' : ''}`, tabindex: 0, role: 'button', 'aria-label': `${p.id} ${p.type} ${label(p)}` });
    const turn = Number(/rotate\((-?\d+)/.exec(transform)?.[1] || 0), s = symbol(p.type, turn); s.setAttribute('transform', transform);
    if (turn === 90 && anchor === 'start' && ['VDC', 'VIA', 'SNP', 'AMP'].includes(p.type)) tx += 5;
    const box = el('rect', { x: 0, y: -15, width: 46, height: 30, class: 'hit', transform });
    g.append(box, s, el('text', { x: tx, y: ty, 'text-anchor': anchor, class: 'ref' }, p.id), el('text', { x: tx, y: ty + 11, 'text-anchor': anchor, class: 'val' }, label(p).slice(0, 18)));
    g.addEventListener('click', () => onselect(p)); g.addEventListener('dblclick', () => onopen?.(p));
    g.addEventListener('keydown', (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); onselect(p); } });
    g.addEventListener('contextmenu', (e) => { e.preventDefault(); onselect(p); onmenu(e, p); });
    things.append(g);
  };
  for (const n of nodes) {
    const a = at(n);
    if (a.end > a.x) wires.append(path(`M${a.x} ${a.y}H${a.end}`));
    hang.get(n).forEach((p, i) => {
      const x = a.x + i * STEP;
      wires.append(el('circle', { cx: x, cy: a.y, r: 2.4, class: 'dot' }));
      const supply = p.type === 'VDC', open = p.type === 'TLOC' || p.type === 'MLOC';
      put(p, `translate(${x} ${a.y + 6}) rotate(90)`, x + 13, a.y + 25, 'start');
      wires.append(path(`M${x} ${a.y}v6`));
      if (!open && !(p.nodes.length === 1 && p.type === 'SNP')) wires.append(path(`M${x} ${a.y + 52}v6M${x - 8} ${a.y + 58}h16M${x - 5} ${a.y + 61}h10M${x - 2} ${a.y + 64}h4`, supply ? 'wire supply' : 'wire'));
    });
    names.append(el('text', { x: a.x - 3, y: a.y - 5, 'text-anchor': 'end', class: 'node' }, n));
  }
  for (const list of between.values()) list.forEach((p, i) => {
    const w = ways.get(p), a = at(w.from), b = at(w.to), flip = col.get(w.from) > col.get(w.to) || (col.get(w.from) === col.get(w.to) && row.get(w.from) > row.get(w.to));
    const [l, r] = flip ? [b, a] : [a, b];
    if (l.x === r.x) {                                                                   // one above the other
      const x = l.x - 18 - i * 30, mid = (l.y + r.y) / 2 + 12;
      wires.append(path(`M${l.x} ${l.y}H${x}V${mid - 23}M${x} ${mid + 23}V${r.y}H${r.x}`));
      put(p, flip ? `translate(${x} ${mid + 23}) rotate(-90)` : `translate(${x} ${mid - 23}) rotate(90)`, ...(hang.get(l.y < r.y ? (flip ? w.to : w.from) : (flip ? w.from : w.to)).length || i ? [x - 12, mid - 2, 'end'] : [x + 12, mid - 2, 'start']));
    } else {
      const lane = Math.min(l.y, r.y) - i * LANE, wide = r.x - l.end, x = r.x - Math.min(wide, SERIES + 26) / 2 - 23;
      wires.append(path(`M${l.end} ${l.y}${lane !== l.y ? `h8V${lane}` : ''}H${x}M${x + 46} ${lane}H${lane !== r.y ? `${r.x - 8}V${r.y}` : ''}${lane !== r.y ? `H${r.x}` : r.x}`));
      const device = p.type === 'NPN' || p.type === 'FET';
      put(p, flip ? `translate(${x + 46} ${lane}) rotate(180)` : `translate(${x} ${lane})`, device ? x + 32 : x + 23, device ? lane + 24 : lane - 29, device ? 'start' : 'middle');
      if (device) {
        const m = under.get(p), foot = lane + (m ? 86 : 24), cx = x + 23;
        if (m || GND.has(p.nodes[2])) wires.append(path(`M${cx} ${lane + 13}V${m ? lane + 36 : foot}M${m ? `${cx} ${lane + 80}V${foot}M` : ''}${cx - 8} ${foot}h16M${cx - 5} ${foot + 3}h10M${cx - 2} ${foot + 6}h4`));
        if (m) { put(hung(m)[0], `translate(${cx} ${lane + 35}) rotate(90)`, cx + 13, lane + 58, 'start'); names.append(el('text', { x: cx - 4, y: lane + 32, 'text-anchor': 'end', class: 'node' }, m)); }
      }
      for (const m of w.more) { const q = at(m); if ((p.type === 'CLIN' || p.type === 'MCLIN') && hang.get(m).length === 0 && next.get(m).size <= 1 && !ports.some((t) => t.node === m)) continue; wires.append(path(`M${x + 34} ${lane + 12}V${lane + 40}H${q.x - 12}V${q.y}H${q.x}`, 'wire more')); }
      return;
    }
    for (const m of w.more) { const q = at(m); wires.append(path(`M${l.x - 18} ${(l.y + r.y) / 2}H${q.x - 12}V${q.y}H${q.x}`, 'wire more')); }
  });
  ports.forEach((p, i) => {
    if (!nodes.includes(p.node)) return;
    const a = at(p.node), right = i > 0 && !(ways.size === 0) && [...ways.values()].every((w) => !w.from || col.get(w.from) <= col.get(p.node) && col.get(w.to) <= col.get(p.node));
    const x = right ? a.end + 26 : a.x - 30, to = right ? a.end : a.x;
    wires.append(path(`M${x} ${a.y}H${to}`));
    names.append(el('path', { d: right ? `M${x + 24} ${a.y - 8}h-18l-6 8l6 8h18z` : `M${x - 24} ${a.y - 8}h18l6 8l-6 8h-18z`, class: 'port' }), el('text', { x: right ? x + 15 : x - 15, y: a.y + 3.5, 'text-anchor': 'middle', class: 'port-n' }, String(i + 1)));
  });
  host.replaceChildren(svg);
  return { nodes };
}
