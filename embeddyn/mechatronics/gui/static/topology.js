// The topology of a radio network. A: the shared air (peripherals/RadioAir.cs, a line of JSON twice a second): where every board is and what
// came through between any two. B: the console of a node that reports what it knows of the mesh (projects/mixed-mesh/firmware/mesh.h),
// from an emulated board or a real one on a serial port. A board is dragged to another place, and its radio switched off, while it runs.
import { choose, element, newest, sheet, words } from './senses.js';
import { api, data, emit, state } from './store.js';

const KINDS = [['Wi-Fi', '#3fa7d6', []], ['Bluetooth', '#e3a12f', [7, 4]], ['802.15.4', '#4caf6a', [2, 4]], ['LoRa', '#c678dd', []]];
const BACK = '#0f1418', LOST = '#e5714d', SPAN = 8;                     // seconds that the delivery is taken over
const going = () => state.session && !['done', 'stopped', 'error'].includes(state.session.status);

const lines = new WeakMap();
/** The air of one event: {t, nodes: [{name, x, y, z, on}], links: Map 'from>to>kind' -> {heard, sent, dbm, age}} */
function airOf(event) {
  if (!event) return null;
  if (lines.has(event)) return lines.get(event);
  let made = null;
  try {
    const o = JSON.parse(event.payload);
    made = { t: o.air, exponent: o.exponent, nodes: o.nodes.map(([name, x, y, z, on]) => ({ name: String(name), x, y, z, on: !!on })), links: new Map(o.links.map(([a, b, kind, heard, sent, dbm, age]) => [`${a}>${b}>${kind}`, { a, b, kind, heard, sent, dbm, age }])) };
  } catch { /* half a line at the start of a run */ }
  lines.set(event, made);
  return made;
}

/** What a node says of the mesh: {id, kind, passed, nodes: [{id, kind, value, hops, via, came, all, silent, hears: [[id, dBm]]}]} */
export function readReport(texts) {
  let made = null, last = null;
  for (const text of texts) {
    const top = /^mesh: node (\d+) \(([^)]+)\), (\d+) packets passed on/.exec(text);
    if (top) { last = made && made.nodes.length ? made : last; made = { id: +top[1], kind: top[2], passed: +top[3], nodes: [] }; continue; }
    const m = made && /^\s+node (\d+) (\S+) (-?[\d.]+) C, (\d+) hops?(?: over (\d+))?, (\d+) of (\d+) came(?:, SILENT for (\d+) s)?, hears(.*)$/.exec(text);
    if (m) made.nodes.push({ id: +m[1], kind: m[2], value: +m[3], hops: +m[4], via: m[5] ? +m[5] : null, came: +m[6], all: +m[7], silent: m[8] ? +m[8] : 0, hears: [...m[9].matchAll(/(\d+) \((-?\d+) dBm\)/g)].map((x) => [+x[1], +x[2]]) });
  }
  return made && (made.nodes.length || !last) ? made : last;
}

/** The newest and the one SPAN seconds before, so that the figures are of now and not of the whole run. */
function airNow(signal) {
  const now = data.now(); let first = null, last = null;
  for (let i = data.events.length - 1; i >= 0; i--) {
    const e = data.events[i]; if (e.topic !== signal || e.time_seconds > now + 1e-9) continue;
    const air = airOf(e); if (!air) continue;
    if (!last) last = air; else { first = air; if (last.t - air.t >= SPAN) break; }
  }
  return { last, first };
}

function reportNow(signal) {
  const now = data.now(), texts = [];
  for (let i = data.events.length - 1; i >= 0 && texts.length < 60; i--) { const e = data.events[i]; if (e.topic === signal && e.time_seconds <= now + 1e-9) texts.unshift(String(e.payload).replace(/[\r\n]+$/, '')); }
  return readReport(texts);
}

const idOf = (name) => { const m = /(\d+)$/.exec(name); return m ? +m[1] : null; };
const share = (link) => (link.sent ? link.heard / link.sent : null);

export function topologyCard(node, header) {
  const view = choose(node, 'view', [['air', 'what the air carries'], ['mesh', 'what the node knows']], 'The real links of the emulation, or the mesh as the node on B reports it'),
    label = choose(node, 'label', [['dbm', 'strength'], ['share', 'delivery'], ['', 'no figures']], 'Written on each link'),
    power = element('button', { textContent: 'Radio off', title: 'Switch the radios of the chosen board off or on', disabled: true });
  const { root, canvas, foot, fit, at } = sheet(node, header, [view, label, power], 420);
  canvas.setAttribute('role', 'img'); canvas.style.touchAction = 'none';
  let chosen = null, held = null, moved = new Map(), spots = [], frame = null, sentAt = 0, air = null;

  const tell = async (text) => { try { await api('uart', { session: state.session.session, signal: node.ports[0].signal, text: `${text}\n` }); } catch (error) { emit('error', error); } };
  const hit = (e) => { const r = canvas.getBoundingClientRect(), x = e.clientX - r.left, y = e.clientY - r.top; return spots.find((s) => Math.hypot(s.x - x, s.y - y) < 20); };
  const place = (name, p) => tell(`place ${name} ${p.x.toFixed(2)} ${p.y.toFixed(2)}`);
  canvas.addEventListener('pointerdown', (e) => {
    const s = hit(e); chosen = s?.key ?? null;
    if (s?.name && frame && going()) { held = s.name; canvas.setPointerCapture(e.pointerId); }
    draw();
  });
  canvas.addEventListener('pointermove', (e) => {
    if (!held || !frame) { canvas.style.cursor = hit(e) ? (going() ? 'grab' : 'pointer') : ''; return; }
    const r = canvas.getBoundingClientRect(), p = { x: frame.x + (e.clientX - r.left - frame.w / 2) / frame.k, y: frame.y - (e.clientY - r.top - frame.h / 2) / frame.k };
    canvas.style.cursor = 'grabbing'; moved.set(held, { ...p, until: Infinity });
    if (performance.now() - sentAt > 150) { sentAt = performance.now(); place(held, p); }
    draw();
  });
  const drop = () => { if (!held) return; const p = moved.get(held); if (p) { place(held, p); p.until = performance.now() + 1500; } held = null; draw(); };
  canvas.addEventListener('pointerup', drop); canvas.addEventListener('pointercancel', drop);
  power.onclick = () => { const n = air?.nodes.find((x) => x.name === chosen); if (n && going()) tell(`${n.on ? 'off' : 'on'} ${n.name}`); };

  const line = (g, a, b, color, dash, width, alpha, bend = 0) => {
    const mx = (a.x + b.x) / 2 - (b.y - a.y) * bend, my = (a.y + b.y) / 2 + (b.x - a.x) * bend;
    g.globalAlpha = alpha; g.strokeStyle = color; g.lineWidth = width; g.setLineDash(dash); g.beginPath(); g.moveTo(a.x, a.y); g.quadraticCurveTo(mx, my, b.x, b.y); g.stroke(); g.setLineDash([]); g.globalAlpha = 1;
    const on = (t) => ({ x: (1 - t) ** 2 * a.x + 2 * t * (1 - t) * mx + t * t * b.x, y: (1 - t) ** 2 * a.y + 2 * t * (1 - t) * my + t * t * b.y });
    return { ...on(0.5), on };
  };
  /** The figures of the links, each at a place of its line where nothing is written yet. */
  const write = (g, figures) => {
    const taken = spots.flatMap((s) => [{ x: s.x, y: s.y, w: 34, h: 34 }, { x: s.x, y: s.y + 29, w: 80, h: 16 }]);
    for (const [text, way] of figures) {
      const w = g.measureText(text).width + 6, free = (p) => taken.every((o) => Math.abs(o.x - p.x) > (o.w + w) / 2 || Math.abs(o.y - p.y) > (o.h + 15) / 2);
      const p = [0.5, 0.42, 0.58, 0.34, 0.66, 0.26, 0.74, 0.18, 0.82].map(way.on).find(free) || way;
      taken.push({ x: p.x, y: p.y, w, h: 15 }); words(g, text, p.x, p.y, 'center');
    }
  };
  const board = (g, s, title, below, on, picked) => {
    g.beginPath(); g.arc(s.x, s.y, 13, 0, 7); g.fillStyle = on ? '#e8edf2' : '#3a4149'; g.fill(); g.lineWidth = picked ? 3 : 1.5; g.strokeStyle = picked ? '#fff' : '#7d8894'; g.stroke();
    if (picked) { g.beginPath(); g.arc(s.x, s.y, 18, 0, 7); g.lineWidth = 1.5; g.stroke(); }
    if (!on) { g.strokeStyle = LOST; g.lineWidth = 2.5; g.beginPath(); g.moveTo(s.x - 6, s.y - 6); g.lineTo(s.x + 6, s.y + 6); g.moveTo(s.x + 6, s.y - 6); g.lineTo(s.x - 6, s.y + 6); g.stroke(); }
    words(g, title, s.x, s.y + 29, 'center'); if (below) words(g, below, s.x, s.y + 44, 'center');
  };
  const key = (g, w, kinds) => { let x = 10; for (const i of kinds) { const [name, color, dash] = KINDS[i]; line(g, { x, y: 13 }, { x: x + 26, y: 13 }, color, dash, 3, 1); words(g, name, x + 32, 13); x += 46 + g.measureText(name).width; } };

  function drawAir(g, w, h) {
    const { last, first } = airNow(node.ports[0].signal); air = last;
    if (!last) { spots = []; words(g, going() ? 'waiting for the air…' : 'press Run', w / 2, h / 2, 'center'); foot.textContent = ''; return; }
    for (const [name, p] of moved) if (p.until < performance.now()) moved.delete(name);
    const nodes = last.nodes.map((n) => ({ ...n, ...(moved.has(n.name) ? { x: moved.get(n.name).x, y: moved.get(n.name).y } : {}) }));
    if (!held || !frame || frame.w !== w || frame.h !== h) {                 // while one is dragged the map stands still
      const xs = nodes.map((n) => n.x), ys = nodes.map((n) => n.y), wide = Math.max(4, Math.max(...xs) - Math.min(...xs)), high = Math.max(4, Math.max(...ys) - Math.min(...ys));
      frame = { w, h, x: (Math.max(...xs) + Math.min(...xs)) / 2, y: (Math.max(...ys) + Math.min(...ys)) / 2, k: Math.max(0.01, Math.min((w - 130) / wide, (h - 130) / high)) };
    }
    const at2 = (n) => ({ x: w / 2 + (n.x - frame.x) * frame.k, y: h / 2 - (n.y - frame.y) * frame.k });
    spots = nodes.map((n) => ({ ...at2(n), key: n.name, name: n.name }));
    const step = [0.5, 1, 2, 5, 10, 20, 50, 100, 200, 500, 1000].find((s) => s * frame.k > 50) || 2000;
    g.strokeStyle = '#1f272e'; g.lineWidth = 1; g.beginPath();
    for (let x = Math.ceil((frame.x - w / 2 / frame.k) / step) * step; (x - frame.x) * frame.k < w / 2; x += step) { const px = w / 2 + (x - frame.x) * frame.k; g.moveTo(px, 0); g.lineTo(px, h); }
    for (let y = Math.ceil((frame.y - h / 2 / frame.k) / step) * step; (y - frame.y) * frame.k < h / 2; y += step) { const py = h / 2 - (y - frame.y) * frame.k; g.moveTo(0, py); g.lineTo(w, py); }
    g.stroke();
    const recent = (l) => { const old = first?.links.get(`${l.a}>${l.b}>${l.kind}`), heard = l.heard - (old?.heard || 0), sent = l.sent - (old?.sent || 0); return { ...l, heard, sent }; };
    const pairs = new Map(), kinds = new Set(), figures = [];
    for (const l of last.links.values()) { const k = `${Math.min(l.a, l.b)}>${Math.max(l.a, l.b)}>${l.kind}`; if (!pairs.has(k)) pairs.set(k, []); pairs.get(k).push(recent(l)); kinds.add(l.kind); }
    let best = null;
    for (const [k, both] of pairs) {
      const [a, b, kind] = k.split('>').map(Number), sent = both.reduce((n, l) => n + l.sent, 0), heard = both.reduce((n, l) => n + l.heard, 0), good = sent ? heard / sent : 0;
      const twin = KINDS.some((_, o) => o !== kind && pairs.has(`${a}>${b}>${o}`)), mine = !chosen || [nodes[a].name, nodes[b].name].includes(chosen);
      if (!heard && !mine) continue;
      const mid = line(g, spots[a], spots[b], heard ? KINDS[kind][1] : '#59636d', heard ? KINDS[kind][2] : [2, 6], heard ? 1.5 + 2.5 * good : 1, mine ? 0.35 + 0.65 * good : 0.15, twin ? (kind ? 0.1 : -0.1) : 0);
      const live = both.filter((l) => l.heard), dbm = live.length ? Math.round(live.reduce((n, l) => n + l.dbm, 0) / live.length) : null, row = { a, b, kind, both, good, heard, dbm };
      if (mine && heard && node.settings.label !== '') figures.push([node.settings.label === 'share' ? `${Math.round(100 * good)} %` : `${dbm} dBm`, mid]);
      const near = at.x === null ? Infinity : Math.hypot(mid.x - at.x, mid.y - at.y); if (near < 26 && (!best || near < best.near)) best = { near, row };
    }
    write(g, figures);
    nodes.forEach((n, i) => board(g, spots[i], n.name, '', n.on, n.name === chosen));
    key(g, w, [...kinds].sort());
    const bar = step * frame.k; g.strokeStyle = '#aab4bd'; g.lineWidth = 2; g.beginPath(); g.moveTo(w - 12 - bar, h - 12); g.lineTo(w - 12, h - 12); g.stroke(); words(g, `${step} m`, w - 12 - bar / 2, h - 22, 'center');
    const n = nodes.find((x) => x.name === chosen); power.disabled = !n || !going(); power.textContent = n && !n.on ? 'Radio on' : 'Radio off';
    const far = (a, b) => Math.hypot(nodes[a].x - nodes[b].x, nodes[a].y - nodes[b].y, nodes[a].z - nodes[b].z), dist = (d) => `${d.toFixed(d < 10 ? 1 : 0)} m`;
    if (best) {
      const { row } = best;
      foot.textContent = `${KINDS[row.kind][0]}, ${dist(far(row.a, row.b))}: ${row.both.map((l) => `${nodes[l.a].name} to ${nodes[l.b].name} ${l.sent ? `${l.heard} of ${l.sent}${l.heard ? ` at ${l.dbm} dBm` : ''}` : 'nothing sent'}`).join('; ')} (last ${SPAN} s)`;
    } else if (n) {
      const i = nodes.indexOf(n), hears = [...last.links.values()].filter((l) => l.b === i).map(recent).filter((l) => l.heard).sort((x, y) => y.dbm - x.dbm);
      foot.textContent = `${n.name} at ${n.x.toFixed(1)}, ${n.y.toFixed(1)} m${n.on ? '' : ', radio off'}; hears ${hears.map((l) => `${nodes[l.a].name} ${l.dbm} dBm ${Math.round(100 * share(l))} %`).join(', ') || 'nobody'}`;
    } else foot.textContent = `${nodes.length} boards, ${[...pairs.values()].filter((both) => both.some((l) => l.heard)).length} links in the last ${SPAN} s. Drag a board to move it; click one for its links.`;
  }

  function drawMesh(g, w, h) {
    power.disabled = true;
    const signal = node.ports[1]?.signal, m = signal && reportNow(signal);
    if (!m) { spots = []; words(g, signal ? (going() ? 'waiting for a report…' : 'press Run') : 'wire the console of a mesh node to B', w / 2, h / 2, 'center'); foot.textContent = ''; return; }
    const known = node.ports[0]?.signal ? airNow(node.ports[0].signal).last?.nodes || [] : [];
    const all = [{ id: m.id, kind: m.kind, self: true, hops: 0, hears: [] }, ...m.nodes].sort((a, b) => a.id - b.id), own = m.nodes.filter((n) => n.hops === 1 && !n.silent);
    const where = new Map(all.map((n) => [n.id, known.find((k) => idOf(k.name) === n.id)]));
    if ([...where.values()].every(Boolean)) {                              // the places are known: the same map
      const xs = [...where.values()].map((n) => n.x), ys = [...where.values()].map((n) => n.y), k = Math.min((w - 130) / Math.max(4, Math.max(...xs) - Math.min(...xs)), (h - 150) / Math.max(4, Math.max(...ys) - Math.min(...ys))), mx = (Math.max(...xs) + Math.min(...xs)) / 2, my = (Math.max(...ys) + Math.min(...ys)) / 2;
      spots = all.map((n) => ({ key: n.id, x: w / 2 + (where.get(n.id).x - mx) * k, y: h / 2 - 8 - (where.get(n.id).y - my) * k }));
    } else spots = all.map((n, i) => ({ key: n.id, x: w / 2 + Math.sin((i / all.length) * 2 * Math.PI) * (w / 2 - 80), y: h / 2 - 8 - Math.cos((i / all.length) * 2 * Math.PI) * (h / 2 - 60) }));
    const spot = (id) => spots[all.findIndex((n) => n.id === id)], links = new Map(), figures = [];
    for (const n of m.nodes) if (!n.silent) for (const [from, dbm] of n.hears) if (spot(from)) { const k = [Math.min(n.id, from), Math.max(n.id, from)].join('>'); links.set(k, [...(links.get(k) || []), dbm]); }
    for (const [k, dbms] of links) { const [a, b] = k.split('>').map(Number), mid = line(g, spot(a), spot(b), '#8fa3b5', dbms.length > 1 || a === m.id || b === m.id ? [] : [5, 5], 2, chosen === null || chosen === a || chosen === b ? 0.8 : 0.2); if (node.settings.label) figures.push([`${Math.round(dbms.reduce((x, y) => x + y, 0) / dbms.length)} dBm`, mid]); }
    for (const n of m.nodes) if (!n.silent) { const via = n.hops > 1 ? n.via : n.id; if (spot(via)) { line(g, spot(m.id), spot(via), COLOR_WAY, [], 4, 0.9); if (via !== n.id) line(g, spot(via), spot(n.id), COLOR_WAY, [3, 5], 2.5, 0.7); } }
    write(g, figures);
    all.forEach((n, i) => board(g, spots[i], `${n.id} ${n.kind}`, n.self ? 'reports this' : n.silent ? `silent for ${n.silent} s` : `${n.value.toFixed(1)} °C, ${n.hops} hop${n.hops > 1 ? 's' : ''}`, !n.silent, chosen === n.id));
    line(g, { x: 10, y: 13 }, { x: 36, y: 13 }, COLOR_WAY, [], 4, 1); words(g, 'way of the newest packet', 42, 13);
    const n = m.nodes.find((x) => x.id === chosen);
    foot.textContent = n ? `Node ${n.id} (${n.kind}): ${n.came} of ${n.all} packets came (${n.all ? Math.round((100 * n.came) / n.all) : 0} %), ${n.hops} hop${n.hops > 1 ? `s, last over ${n.via}` : ''}; it hears ${n.hears.map(([id, dbm]) => `${id} at ${dbm} dBm`).join(', ') || 'nobody'}`
      : `As node ${m.id} (${m.kind}) reports it: ${m.nodes.filter((x) => !x.silent).length} others alive, ${own.length} of them heard directly, ${m.passed} packets passed on`;
  }

  function draw() {
    const { g, w, h } = fit(); g.fillStyle = BACK; g.fillRect(0, 0, w, h); g.textBaseline = 'middle';
    const mesh = node.settings.view === 'mesh';
    if (!mesh && !node.ports[0]?.signal) { spots = []; words(g, 'wire the air (uart:air) to A', w / 2, h / 2, 'center'); foot.textContent = 'and, for “what the node knows”, the console of a mesh node to B'; return; }
    (mesh ? drawMesh : drawAir)(g, w, h);
    canvas.setAttribute('aria-label', foot.textContent);
  }
  view.addEventListener('change', () => { chosen = null; draw(); }); label.addEventListener('change', draw);
  return { root, draw };
}
const COLOR_WAY = '#8e7bea';
