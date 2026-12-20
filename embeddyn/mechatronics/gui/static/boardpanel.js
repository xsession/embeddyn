// The board card: the real board, drawn from its measured layout (mechatronics/board_panels.py, or a board.yaml) with its
// displays, LEDs, buttons, knobs and motors live. Pressing a button moves the board's own push-button part, so both stay
// in step. The board editor (boardbuilder.js) draws with the same shapes.
import { api, data, emit, signalValue, state } from './store.js';
import { showDocuments } from './boarddocs.js';
import { audioContext, speakerNode } from './sound.js';

const NS = 'http://www.w3.org/2000/svg';
const ENDED = ['done', 'stopped', 'error'];
const HOLD = 0.08;            // seconds of simulated time a press lasts at least: firmware debounces
let menuOf = null;            // the board shown large
const spaceOf = new Set();    // the boards shown in three dimensions

function el(tag, attrs = {}, ...children) {
  const e = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs)) if (v !== undefined && v !== null) e.setAttribute(k, v);
  e.append(...children);
  return e;
}

const turned = (s) => (s.turn ? `rotate(${s.turn} ${s.x} ${s.y})` : null);

function text(s) {
  const t = el('text', { x: s.x, y: s.y, 'font-size': s.size, 'text-anchor': s.anchor || 'middle', fill: s.fill,
    'font-weight': s.weight, transform: turned(s) });
  t.textContent = s.text;
  return t;
}

const STATIC = {
  text,
  module(s) {                  // a display module's own board (boardkit/displays.py): x, y its middle, pins from there
    const g = el('g', { transform: turned(s) }, title(s)), pitch = s.pitch || 2.54, row = new Set((s.pins || []).map((p) => p[1])).size === 1;
    g.append(el('rect', { x: s.x - s.w / 2, y: s.y - s.h / 2, width: s.w, height: s.h, rx: 0.8, fill: s.color || '#1d3f8f', stroke: '#00000080', 'stroke-width': 0.25 }));
    const size = Math.min(1.1, pitch * 0.42);
    for (const [dx, dy, name] of s.pins || []) {
      const x = s.x + dx, y = s.y + dy, above = dy > 0;
      g.append(el('circle', { cx: x, cy: y, r: pitch * 0.3, fill: s.style === 'socket' ? '#050506' : '#1c130a', stroke: '#d3a543', 'stroke-width': pitch * 0.13 }));
      const label = el('text', row ? { x, y: y + (above ? -pitch * 0.55 : pitch * 0.55), 'font-size': size, fill: '#f2f2ee', 'text-anchor': above ? 'start' : 'end', 'dominant-baseline': 'middle',
        transform: `rotate(-90 ${x} ${y + (above ? -pitch * 0.55 : pitch * 0.55)})` } : { x: x + (dx > 0 ? -pitch * 0.6 : pitch * 0.6), y, 'font-size': size, fill: '#f2f2ee', 'text-anchor': dx > 0 ? 'end' : 'start', 'dominant-baseline': 'middle' });
      label.textContent = name;
      g.append(label);
    }
    return g;
  },
  rect: (s) => el('rect', { x: s.x, y: s.y, width: s.w, height: s.h, rx: s.r, fill: s.fill, stroke: s.stroke, 'stroke-width': 0.15 }),
  polygon: (s) => el('polygon', { points: s.points, fill: s.fill }),
  hole: (s) => el('circle', { cx: s.x, cy: s.y, r: s.r, fill: 'var(--bg, #15181b)', stroke: '#b8963c', 'stroke-width': 0.35 }),
  pad: (s) => el('circle', { cx: s.x, cy: s.y, r: 0.75, fill: '#1c130a', stroke: '#d3a543', 'stroke-width': 0.45 }),
  chip(s) {
    const g = el('g'), left = s.x - s.w / 2, top = s.y - s.h / 2;
    const [across, side] = s.pins, long = Math.min(1, s.w * 0.22);
    for (let k = 0; k < across; k++) {
      const x = s.x + (k - (across - 1) / 2) * s.pitch - s.pitch * 0.3;
      g.append(el('rect', { x, y: top - long, width: s.pitch * 0.6, height: s.h + 2 * long, fill: '#c9ccd0' }));
    }
    for (let k = 0; k < side; k++) {
      const y = s.y + (k - (side - 1) / 2) * s.pitch - s.pitch * 0.3;
      g.append(el('rect', { x: left - long, y, width: s.w + 2 * long, height: s.pitch * 0.6, fill: '#c9ccd0' }));
    }
    g.append(el('rect', { x: left, y: top, width: s.w, height: s.h, rx: 0.3, fill: '#1d1f22', stroke: '#34383d', 'stroke-width': 0.15 }),
      el('circle', { cx: left + s.w * 0.12, cy: top + s.w * 0.12, r: Math.min(0.5, s.w * 0.06), fill: '#0c0d0e' }));
    s.lines.forEach((line, k) => g.append(text({ x: s.x, y: s.y + (k - (s.lines.length - 1) / 2) * s.size * 1.25 + s.size * 0.35,
      text: line, size: s.size, fill: '#c9ccd0' })));
    return g;
  },
  boxheader(s) {
    const g = el('g');
    g.append(el('rect', { x: s.x, y: s.y, width: s.w, height: s.h, rx: 0.3, fill: '#17181a', stroke: '#3a3d41', 'stroke-width': 0.25 }),
      el('rect', { x: s.x + 1.3, y: s.y + 1.3, width: s.w - 2.6, height: s.h - 2.6, fill: '#090a0b' }));
    for (let k = 0; k < s.columns; k++) for (const row of [-1, 1]) {
      g.append(el('rect', { x: s.x + s.w / 2 + (k - (s.columns - 1) / 2) * 2.54 - 0.35, y: s.y + s.h / 2 + row * 1.27 - 0.35,
        width: 0.7, height: 0.7, fill: '#d3a543' }));
    }
    return g;
  },
  header(s) {                  // pins, sockets or bare holes; x, y: the first one's middle
    const g = el('g'), w = s.columns * 2.54, h = s.rows * 2.54;
    if (s.style !== 'holes') g.append(el('rect', { x: s.x - 1.27, y: s.y - 1.27, width: w, height: h, fill: '#17181a', stroke: '#3a3d41', 'stroke-width': 0.2 }));
    for (let i = 0; i < s.columns; i++) for (let k = 0; k < s.rows; k++) {
      const x = s.x + i * 2.54, y = s.y + k * 2.54;
      g.append(s.style === 'holes' ? STATIC.pad({ x, y }) : el('rect', { x: x - 0.35, y: y - 0.35, width: 0.7, height: 0.7, fill: s.style === 'socket' ? '#050506' : '#d3a543', stroke: s.style === 'socket' ? '#55585c' : null, 'stroke-width': 0.12 }));
    }
    return g;
  },
  plug: (s) => el('rect', { x: s.x - s.w / 2, y: s.y - s.h / 2, width: s.w, height: s.h, rx: 0.4, fill: '#c4c8cc', stroke: '#84878a', 'stroke-width': 0.2 }),
  key(s) {                     // a button the program does not see, such as reset
    const k = Math.min(s.w, s.h) / 6.2, g = el('g', {}, title(s));
    g.append(el('rect', { x: s.x - s.w / 2, y: s.y - s.h / 2, width: s.w, height: s.h, rx: 0.4 * k, fill: '#c4c8cc', stroke: '#84878a', 'stroke-width': 0.2 }), el('circle', { cx: s.x, cy: s.y, r: 1.75 * k, fill: '#26282c' }));
    return g;
  },
  lamp: (s) => el('g', {}, title(s), el('rect', { x: s.x - s.w / 2, y: s.y - s.h / 2, width: s.w, height: s.h, fill: '#e8e2c4', stroke: '#c9ccd0', 'stroke-width': 0.3 })),
};


const title = (s, extra = '') => { const t = el('title'); t.textContent = `${s.label || ''}${extra}`; return t; };
const frame = (s, w, h) => [s.w || w, s.h || h];
const upright = (s, t) => { if (Math.abs(s.turn || 0) > 90) t.setAttribute('transform', `rotate(180 ${s.x} ${s.y})`); return t; };
const caption = (s, value, dy) => text({ x: s.x, y: s.y + dy, text: value, size: 1.9, fill: '#e9efe9' });

// Every live part: draws itself into a group and returns it with the pieces that move.
export const LIVE = {
  led(s) {
    const [w, h] = frame(s, 2.8, 1.1), round = s.style === 'round', body = s.w ? w * 0.6 : 1.6, r = s.w ? Math.max(w, h) : 2.2;
    const dot = round ? el('circle', { cx: s.x, cy: s.y, r: w / 2, fill: '#e8e2c4', stroke: '#0005', 'stroke-width': 0.15 })
      : el('rect', { x: s.x - body / 2, y: s.y - (s.w ? h / 2 : 0.5), width: body, height: s.w ? h : 1, rx: 0.2, fill: '#e8e2c4' });
    const glow = el('circle', { cx: s.x, cy: s.y, r, fill: s.color, opacity: 0, filter: 'blur(0.6px)', class: 'board-glow' });
    const g = el('g', { transform: turned(s) }, title(s));
    if (!round) g.append(el('rect', { x: s.x - w / 2, y: s.y - h / 2, width: w, height: h, fill: '#c9ccd0' }));
    g.append(dot, glow);
    return { g, dot, glow };
  },
  rgbled(s) {
    const [w, h] = frame(s, 3.5, 2.8);
    const dot = el('circle', { cx: s.x, cy: s.y, r: Math.min(w, h) * 0.36, fill: '#e8e2c4' });
    const glow = el('circle', { cx: s.x, cy: s.y, r: Math.max(w, h), fill: '#fff', opacity: 0, filter: 'blur(0.6px)', class: 'board-glow' });
    return { g: el('g', { transform: turned(s) }, title(s), el('rect', { x: s.x - w / 2, y: s.y - h / 2, width: w, height: h, rx: 0.3, fill: '#f2f2ee' }), dot, glow), dot, glow };
  },
  display(s) {
    const centred = s.bezel, [w, h] = frame(s, 20, 12), x = centred ? s.x - w / 2 : s.x, y = centred ? s.y - h / 2 : s.y;
    const turn = (s.rotate || 0) % 360, side = turn % 180 !== 0;         // the picture turned inside its frame
    const iw = side ? h : w, ih = side ? w : h, cx = x + w / 2, cy = y + h / 2;
    const shown = el('image', { x: cx - iw / 2, y: cy - ih / 2, width: iw, height: ih, preserveAspectRatio: 'none', class: 'board-screen',
      transform: turn ? `rotate(${turn} ${cx} ${cy})` : null });
    const g = el('g', { transform: turned(s) }, title(s));
    if (centred) g.append(el('rect', { x: x - 0.8, y: y - 0.8, width: w + 1.6, height: h + 1.6, rx: 0.6, fill: '#1a1c1f', stroke: '#3a3d41', 'stroke-width': 0.2 }));
    g.append(el('rect', { x, y, width: w, height: h, fill: '#05060a' }), shown);
    return { g, shown };
  },
  button(s) {
    const k = Math.max(0.35, Math.min(s.w || 6.2, s.h || 6.2) / 6.2), r = 1.75 * k;
    const cap = el('circle', { cx: s.x, cy: s.y, r, fill: '#efe3c2', stroke: '#a89a74', 'stroke-width': 0.2 * k });
    const legs = [-1, 1].flatMap((i) => [-1, 1].map((j) => el('rect', { x: s.x + (i * 2.25 - 0.45) * k, y: s.y + (j * 3.6 - 0.6) * k, width: 0.9 * k, height: 1.2 * k, fill: '#c9ccd0' })));
    const key = s.key ? ` — key ${s.key === ' ' ? 'Space' : s.key.replace('Arrow', 'arrow ')}` : '';
    const name = el('title'); name.textContent = `${s.ref}: ${s.label}${key}`;
    const g = el('g', { class: 'board-button', 'data-button': s.signal, transform: turned(s) }, name, ...legs,
      el('rect', { x: s.x - 3.1 * k, y: s.y - 3.1 * k, width: 6.2 * k, height: 6.2 * k, rx: 0.4 * k, fill: '#d9d9d4', stroke: '#84878a', 'stroke-width': 0.2 * k }), cap);
    return { g, cap, r };
  },
  slide(s) {
    const [w, h] = frame(s, 8.6, 4), knob = el('rect', { x: s.x - w * 0.3, y: s.y - h * 0.22, width: w * 0.26, height: h * 0.44, rx: 0.2, fill: '#f3f3ee' });
    return { g: el('g', { class: 'board-toggle', transform: turned(s) }, title(s, ' — click to switch'),
      el('rect', { x: s.x - w / 2, y: s.y - h / 2, width: w, height: h, rx: 0.3, fill: '#c9ccd0', stroke: '#84878a', 'stroke-width': 0.2 }),
      el('rect', { x: s.x - w * 0.34, y: s.y - h * 0.26, width: w * 0.68, height: h * 0.52, fill: '#17181a' }), knob), knob, travel: w * 0.34 };
  },
  knob(s) {
    const r = Math.min(...frame(s, 10, 10)) / 2;
    const mark = el('rect', { x: s.x - r * 0.07, y: s.y - r * 0.82, width: r * 0.14, height: r * 0.5, fill: '#f3f3ee' });
    const value = caption(s, '', r + 2.4);
    return { g: el('g', { class: 'board-knob' }, title(s, s.push ? ' — drag or scroll to turn, click to push' : ' — drag or scroll to turn'),
      el('rect', { x: s.x - r, y: s.y - r, width: 2 * r, height: 2 * r, rx: 0.5, fill: '#2b5fa8', stroke: '#1c3f70', 'stroke-width': 0.2 }),
      el('circle', { cx: s.x, cy: s.y, r: r * 0.88, fill: '#2a2d31', stroke: '#555', 'stroke-width': 0.2 }), mark, value), mark, value };
  },
  servo(s) {
    const w = Math.min(...frame(s, 23, 23)), hub = [s.x, s.y + w * 0.12];
    const horn = el('g', {}, el('rect', { x: hub[0] - w * 0.05, y: hub[1] - w * 0.46, width: w * 0.1, height: w * 0.5, rx: w * 0.05, fill: '#f3f3ee', stroke: '#9aa', 'stroke-width': 0.15 }),
      el('circle', { cx: hub[0], cy: hub[1], r: w * 0.09, fill: '#f3f3ee', stroke: '#9aa', 'stroke-width': 0.15 }));
    const value = caption(s, '', w / 2 + 2.4);
    return { g: el('g', {}, title(s), el('rect', { x: s.x - w * 0.27, y: s.y - w * 0.14, width: w * 0.54, height: w * 0.6, rx: 0.8, fill: '#2763b8', stroke: '#173e77', 'stroke-width': 0.2 }), horn, value),
      horn, hub, value };
  },
  motor(s) {
    const r = Math.min(...frame(s, 24, 24)) / 2, blades = [0, 120, 240].map((a) => el('ellipse', { cx: s.x, cy: s.y - r * 0.42, rx: r * 0.2, ry: r * 0.4, fill: '#d9dde2', transform: `rotate(${a} ${s.x} ${s.y})` }));
    const rotor = el('g', {}, ...blades, el('circle', { cx: s.x, cy: s.y, r: r * 0.16, fill: '#8a9098' })), value = caption(s, '', r + 2.4);
    return { g: el('g', {}, title(s), el('circle', { cx: s.x, cy: s.y, r, fill: '#3a3f45', stroke: '#6b7380', 'stroke-width': 0.4 }), rotor, value), rotor, value };
  },
  stepper(s) {
    const w = Math.min(...frame(s, 28, 28)), value = caption(s, '', w / 2 + 2.4);
    const shaft = el('g', {}, el('circle', { cx: s.x, cy: s.y, r: w * 0.3, fill: '#c9ccd0' }), el('rect', { x: s.x - w * 0.02, y: s.y - w * 0.29, width: w * 0.04, height: w * 0.22, fill: '#b3261e' }));
    return { g: el('g', {}, title(s), el('rect', { x: s.x - w / 2, y: s.y - w / 2, width: w, height: w, rx: w * 0.07, fill: '#2a2d31', stroke: '#6b7380', 'stroke-width': 0.3 }), shaft, value), shaft, value };
  },
  relay(s) {
    const [w, h] = frame(s, 15.5, 19), y = s.y + h * 0.22;
    const arm = el('line', { x1: s.x - w * 0.28, y1: y, x2: s.x + w * 0.26, y2: y - h * 0.16, stroke: '#ffd60a', 'stroke-width': 0.6, 'stroke-linecap': 'round' });
    return { g: el('g', { transform: turned(s) }, title(s), el('rect', { x: s.x - w / 2, y: s.y - h / 2, width: w, height: h, rx: 0.4, fill: '#2f6fb5', stroke: '#1d4675', 'stroke-width': 0.2 }),
      text({ x: s.x, y: s.y - h * 0.16, text: (s.label || '').slice(0, 14), size: Math.min(1.8, w / 8), fill: '#e9efe9' }), arm,
      el('circle', { cx: s.x - w * 0.28, cy: y, r: 0.5, fill: '#ffd60a' }), el('circle', { cx: s.x + w * 0.28, cy: y, r: 0.5, fill: '#ffd60a' })), arm, open: y - h * 0.16, shut: y };
  },
  speaker(s) {
    const r = Math.min(...frame(s, 12, 12)) / 2, waves = [1.25, 1.55].map((k) => el('circle', { cx: s.x, cy: s.y, r: r * k, fill: 'none', stroke: '#8fd0ff', 'stroke-width': 0.3, opacity: 0 }));
    return { g: el('g', {}, title(s), ...waves, el('circle', { cx: s.x, cy: s.y, r, fill: '#17181a', stroke: '#3a3d41', 'stroke-width': 0.3 }), el('circle', { cx: s.x, cy: s.y, r: r * 0.18, fill: '#000' })), waves };
  },
  microphone(s) {
    const r = Math.min(...frame(s, 6, 6)) / 2;
    return { g: el('g', {}, title(s), el('circle', { cx: s.x, cy: s.y, r, fill: '#c9ccd0' }), el('circle', { cx: s.x, cy: s.y, r: r * 0.72, fill: '#2a2d31' })) };
  },
  sensor(s) {
    const [w, h] = frame(s, 4, 4), value = caption(s, '', h / 2 + 2.2);
    return { g: el('g', { class: 'board-knob' }, title(s, ' — drag or scroll to change'), el('g', { transform: turned(s) },
      el('rect', { x: s.x - w / 2, y: s.y - h / 2, width: w, height: h, rx: 0.3, fill: '#1d1f22', stroke: '#7fb4d8', 'stroke-width': 0.2 }),
      el('circle', { cx: s.x, cy: s.y, r: Math.min(w, h) * 0.12, fill: '#7fb4d8' })), value), value };
  },
  body(s) {
    const [w, h] = frame(s, 8, 8), look = { connector: ['#e8e4d6', '#8f8b7c'], metal: ['#c9ccd0', '#84878a'], crystal: ['#d5d8dc', '#8d9196'] }[s.style] || ['#1d1f22', '#34383d'];
    const size = Math.min(1.6, h * 0.5, (1.7 * w) / Math.max(4, (s.label || '').length));
    const g = el('g', { transform: turned(s) }, title(s, s.dead ? ' — not emulated' : ''),
      el('rect', { x: s.x - w / 2, y: s.y - h / 2, width: w, height: h, rx: 0.3, fill: look[0], stroke: s.dead ? '#e5484d' : look[1], 'stroke-width': s.dead ? 0.35 : 0.2, 'stroke-dasharray': s.dead ? '0.9 0.6' : null }));
    if (s.style !== 'connector' && s.style !== 'crystal' && size > 0.4) g.append(upright(s, text({ x: s.x, y: s.y + size * 0.35, text: s.label || '', size, fill: '#c9ccd0' })));
    return { g };
  },
};

/** The board itself with everything on it that does not move: {svg, live: [{...shape, g, ...pieces}]}. */
export function drawBoard(panel, photo = true) {
  const [w, h] = panel.board || [panel.width, panel.height];
  const svg = el('svg', { viewBox: `-1 -1 ${panel.width + 2} ${panel.height + 3}`, class: 'board-svg', role: 'img', 'aria-label': panel.name });
  const bare = panel.outline?.length > 2;
  const edge = (attrs) => (bare ? el('polygon', { points: panel.outline.map((p) => p.join(',')).join(' '), ...attrs })
    : el('rect', { x: 0, y: 0, width: w, height: h, rx: 0.6, ...attrs }));
  svg.append(edge({ fill: panel.color, stroke: '#0a2b26', 'stroke-width': 0.3 }));
  if (panel.photo && photo) {
    const id = `edge-${Math.random().toString(36).slice(2)}`;
    svg.append(el('clipPath', { id }, edge({})), el('image', { href: panel.photo, x: 0, y: 0, width: w, height: h, preserveAspectRatio: 'none', 'clip-path': `url(#${id})`, class: 'board-photo' }));
  }
  const live = [];
  for (const [index, s] of panel.shapes.entries()) {
    if (s.in_photo && panel.photo && photo) continue;     // drawn for its height only: the photo shows it
    const made = LIVE[s.type] ? LIVE[s.type](s) : { g: STATIC[s.type]?.(s) };
    if (!made.g) continue;
    svg.append(made.g);
    if (panel.labels && s.part && s.label && s.type !== 'relay' && (s.style === undefined || s.type === 'led')) {       // a drawn board has its names printed beside the parts
      const side = s.turn && s.turn % 180 ? s.w : s.h;
      svg.append(text({ x: s.x, y: s.y - side / 2 - (s.type === 'display' ? 1.7 : s.type === 'button' ? 2 : 1), text: s.label, size: 1.9, fill: '#e9efe9' }));
    }
    live.push({ ...s, ...made, index });
  }
  return { svg, live };
}

export function boardCard(node, setControl, header) {
  const panel = state.partsById[`devboard_${node.settings.board}`]?.panel;
  const root = document.createElement('div');
  root.className = 'card wide board-card';
  root.tabIndex = 0;
  const large = document.createElement('button');
  large.textContent = 'Large';
  large.title = 'Show the board large (Esc closes it)';
  const info = document.createElement('span');
  info.className = 'note';
  const body = document.createElement('div');
  body.className = 'card-body board-body';
  const sound = document.createElement('button');          // the board's own speaker, also while the board is large
  const solid = document.createElement('button');          // the same board in three dimensions
  solid.textContent = '3-D';
  solid.title = 'Show the board in three dimensions: drag to turn it, wheel to zoom, shift-drag to move';
  const papers = document.createElement('button');
  papers.textContent = 'Datasheets';
  papers.title = 'Fetch and show the manual of this board and the datasheets of its chips';
  papers.addEventListener('click', () => showDocuments(node.settings.board, root, papers));
  root.append(header(node, info, sound, papers, solid, large), body);
  if (!panel) { body.textContent = `No picture of the board "${node.settings.board}".`; return { root, draw: () => {} }; }

  const signalOf = (name) => node.ports.find((p) => p.name === name)?.signal;
  const speaker = () => (panel.speakers || []).map((name) => speakerNode(signalOf(name))).find(Boolean);
  sound.hidden = !panel.speakers?.length;
  sound.title = "Mute or unmute the board's speaker";
  sound.addEventListener('click', () => {
    const s = speaker()?.settings;
    if (s) { audioContext().resume(); s.muted = !s.muted; state.dirty = true; }
  });
  const sourceOf = (signal) => state.graph.nodes.find((n) => n.kind === 'source' && n.ports[0]?.signal === signal);
  const { svg, live } = drawBoard(panel);
  const leds = [], buttons = [], screens = [], moving = [];

  const write = (button, down) => {
    const signal = signalOf(button.signal), source = sourceOf(signal);
    if (source) setControl(source, Number(down ? source.settings.on : source.settings.off));
    else if (state.session && !ENDED.includes(state.session.status)) {
      api('force', { session: state.session.session, signal, value: down ? 1 : 0 }).catch((error) => emit('error', error));
    }
  };
  const press = (button) => {
    if (button.down) return;
    button.down = true; button.letGo = false; button.since = data.now(); button.wall = performance.now();
    write(button, true);
  };
  const settle = (button) => {
    if (!button.down || !button.letGo) return;
    const running = state.session && !ENDED.includes(state.session.status);
    if (running && data.now() - button.since < HOLD && performance.now() - button.wall < 2000) return void setTimeout(() => settle(button), 30);
    button.down = false;
    write(button, false);
  };
  const release = (button) => { if (button.down && !button.letGo) { button.letGo = true; settle(button); } };

  // a knob, a pot or a sensor: its slider part holds the value
  const turn = (shape, change) => {
    const source = sourceOf(signalOf(shape.signal));
    if (!source) return;
    const { minimum = 0, maximum = 1, step = 0 } = source.settings, now = Number(source.settings.value) || 0;
    const value = Math.min(maximum, Math.max(minimum, step ? now + step * Math.sign(change) * Math.max(1, Math.round(Math.abs(change) * 12)) : now + change * (maximum - minimum)));
    setControl(source, Number(value.toPrecision(5)));
  };
  const handle = (shape) => {
    let from = null, moved = false;
    shape.g.addEventListener('pointerdown', (e) => { e.preventDefault(); root.focus({ preventScroll: true }); shape.g.setPointerCapture(e.pointerId); from = [e.clientX, e.clientY]; moved = false; });
    shape.g.addEventListener('pointermove', (e) => {
      if (!from) return;
      const by = (e.clientX - from[0] - (e.clientY - from[1])) / 160;
      if (Math.abs(by) < (shape.step ? 0.06 : 0.01)) return;
      from = [e.clientX, e.clientY]; moved = true;
      turn(shape, by);
    });
    const end = () => {
      if (from && !moved && shape.push) { const b = { signal: shape.push }; press(b); release(b); }
      from = null;
    };
    for (const name of ['pointerup', 'pointercancel']) shape.g.addEventListener(name, end);
    shape.g.addEventListener('wheel', (e) => { e.preventDefault(); turn(shape, -Math.sign(e.deltaY) * 0.02); }, { passive: false });
  };

  const flip = (signal) => {
    const source = sourceOf(signalOf(signal));
    if (source) setControl(source, Number(Number(source.settings.value) === Number(source.settings.on) ? source.settings.off : source.settings.on));
  };
  for (const s of live) {
    if (s.type === 'led') leds.push(s);
    else if (s.type === 'display') screens.push({ ...s, key: null, order: 0, shownOrder: 0 });
    else if (s.type === 'button') {
      const button = { ...s, down: false }, g = s.g;
      g.addEventListener('pointerdown', (e) => { e.preventDefault(); root.focus({ preventScroll: true }); g.setPointerCapture(e.pointerId); press(button); });
      for (const name of ['pointerup', 'pointercancel', 'lostpointercapture']) g.addEventListener(name, () => release(button));
      buttons.push(button);
    } else if (s.toggle || s.type === 'slide') {
      const signal = s.toggle || s.signal;
      const g = s.type === 'slide' ? s.g : el('g', { class: 'board-toggle', 'data-toggle': signal });
      if (s.toggle) {
        const name = el('title'); name.textContent = s.title || s.label;
        s.g.replaceWith(g);
        g.append(name, s.g);
      }
      g.addEventListener('click', () => flip(signal));
      if (s.type === 'slide') moving.push(s);
    } else if (s.type === 'knob' || s.type === 'sensor') { handle(s); moving.push(s); }
    else if (['rgbled', 'servo', 'motor', 'stepper', 'relay', 'speaker'].includes(s.type)) moving.push(s);
  }
  for (const screen of screens) if (screen.touch) finger(screen);
  body.append(svg);

  // a touch panel on a screen: a click or a drag on the glass is a finger on it (a BoardIO touch slot, boardkit/kinds.py)
  function finger(screen) {
    const source = () => sourceOf(signalOf(screen.touch));
    let down = false, pending = null;
    const at = (e) => {
      const p = svg.createSVGPoint();
      p.x = e.clientX; p.y = e.clientY;
      const q = p.matrixTransform(screen.shown.getScreenCTM().inverse());
      const x = Number(screen.shown.getAttribute('x')), y = Number(screen.shown.getAttribute('y'));
      const u = (q.x - x) / Number(screen.shown.getAttribute('width')), v = (q.y - y) / Number(screen.shown.getAttribute('height'));
      return [Math.min(4095, Math.max(0, Math.round(u * 4095))), Math.min(4095, Math.max(0, Math.round(v * 4095)))];
    };
    const send = (value) => { const s = source(); if (s) setControl(s, value); };
    const move = (e) => {
      if (!down) return;
      pending = at(e);
      requestAnimationFrame(() => { if (pending && down) { send(pending[0] * 4096 + pending[1]); pending = null; } });
    };
    screen.g.style.cursor = 'crosshair';
    screen.g.querySelector('title')?.append(' — click or drag on the glass to touch it');
    screen.g.addEventListener('pointerdown', (e) => {
      e.preventDefault(); e.stopPropagation(); root.focus({ preventScroll: true });
      screen.g.setPointerCapture(e.pointerId);
      down = true;
      const [u, v] = at(e);
      send(u * 4096 + v);
    });
    screen.g.addEventListener('pointermove', move);
    for (const name of ['pointerup', 'pointercancel', 'lostpointercapture']) screen.g.addEventListener(name, () => { if (down) { down = false; send(-1); } });
  }

  let space = null;                                        // the 3-D view while it is shown
  const inSpace = async (on) => {
    space?.view?.dispose(); space?.canvas.remove(); space = null;
    svg.style.display = on ? 'none' : '';
    solid.textContent = on ? '2-D' : '3-D';
    if (on) spaceOf.add(node.id); else spaceOf.delete(node.id);
    if (!on) return;
    const canvas = document.createElement('canvas'), mine = { canvas, view: null };
    canvas.className = 'board-space';
    body.append(canvas);
    space = mine;
    try {
      const [{ boardView }, model] = await Promise.all([import('./board3d.js'), api(`board-3d?board=${encodeURIComponent(node.settings.board)}`)]);
      if (space !== mine) return;
      mine.view = boardView(canvas, panel, model);
    } catch (error) { emit('error', error); return; }
    let held = null;
    canvas.addEventListener('mousedown', (e) => {
      const n = mine.view.hit(e), button = buttons.find((b) => b.index === n), other = live.find((s) => s.index === n);
      root.focus({ preventScroll: true });
      if (button) { held = button; press(button); } else if (other && (other.toggle || other.type === 'slide')) flip(other.toggle || other.signal); else return;
      e.stopImmediatePropagation(); e.preventDefault();
    }, true);
    window.addEventListener('mouseup', () => { if (held) { release(held); held = null; } });
    canvas.addEventListener('wheel', (e) => {
      const s = live.find((shape) => shape.index === mine.view.hit(e));
      if (s && (s.type === 'knob' || s.type === 'sensor')) { e.stopImmediatePropagation(); e.preventDefault(); turn(s, -Math.sign(e.deltaY) * 0.02); }
    }, { capture: true, passive: false });
  };
  solid.addEventListener('click', () => inSpace(!space));
  if (spaceOf.has(node.id)) inSpace(true);

  const byKey = (e) => buttons.find((b) => b.key && b.key === e.key);
  root.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') return grow(false);
    if (e.target.matches('input, select, button') || e.ctrlKey || e.metaKey || e.altKey) return;
    const button = byKey(e);
    if (button) { e.preventDefault(); e.stopPropagation(); if (!e.repeat) press(button); }
  });
  root.addEventListener('keyup', (e) => { const button = byKey(e); if (button) { e.stopPropagation(); release(button); } });
  root.addEventListener('blur', () => buttons.forEach(release));
  const grow = (on) => {
    root.classList.toggle('board-large', on);
    large.textContent = on ? 'Close' : 'Large';
    menuOf = on ? node.id : null;
    if (on) root.focus({ preventScroll: true });
  };
  large.addEventListener('click', () => grow(!root.classList.contains('board-large')));
  if (menuOf === node.id) grow(true);           // the dock was rebuilt while it was open

  return { root, draw: () => {
    const session = state.session, running = !!session && !ENDED.includes(session.status), now = data.now();
    const now3d = {};
    sound.textContent = speaker()?.settings.muted ? '🔇' : '🔊';
    for (const led of leds) {
      const value = led.state === 'power' ? Number(running) : led.signal ? Number(signalValue(signalOf(led.signal))) || 0 : 0;
      const lit = value > 0.03;                  // a dimmed LED reports its duty; the eye sees roughly the square root
      led.glow.setAttribute('opacity', lit ? 0.75 * Math.sqrt(Math.min(1, value)) : 0);
      led.dot.setAttribute('fill', lit ? led.color : '#e8e2c4');
      now3d[led.index] = { lit: lit ? Math.sqrt(Math.min(1, value)) : 0, color: led.color };
    }
    const value = (name) => Number(signalValue(signalOf(name))) || 0;
    for (const s of moving) {
      const source = s.signal ? sourceOf(signalOf(s.signal)) : null;
      if (s.type === 'rgbled') {
        const part = (c) => (s.signals[c] ? Math.sqrt(Math.min(1, value(s.signals[c]))) : 0), [r, g, b] = ['red', 'green', 'blue'].map(part), top = Math.max(r, g, b);
        const color = top > 0.17 ? `rgb(${[r, g, b].map((x) => Math.round((255 * x) / top)).join(',')})` : '#e8e2c4';
        s.dot.setAttribute('fill', color); s.glow.setAttribute('fill', color); s.glow.setAttribute('opacity', top > 0.17 ? 0.7 * top : 0);
        now3d[s.index] = { lit: top > 0.17 ? top : 0, color };
      } else if (s.type === 'servo') {
        const angle = value(s.signal);
        s.horn.setAttribute('transform', `rotate(${angle - (s.range || 180) / 2} ${s.hub[0]} ${s.hub[1]})`); s.value.textContent = `${angle.toFixed(0)}°`;
        now3d[s.index] = { angle: angle - (s.range || 180) / 2 };
      } else if (s.type === 'motor') {
        const rpm = value(s.signal), wall = performance.now(), dt = Math.min(0.1, (wall - (s.wall || wall)) / 1000);
        s.wall = wall; s.angle = ((s.angle || 0) + Math.max(-720, Math.min(720, rpm * 6)) * dt) % 360;
        s.rotor.setAttribute('transform', `rotate(${s.angle} ${s.x} ${s.y})`); s.value.textContent = `${rpm.toFixed(0)} rpm`;
        now3d[s.index] = { angle: s.angle };
      } else if (s.type === 'stepper') {
        const angle = value(s.signal);
        s.shaft.setAttribute('transform', `rotate(${angle} ${s.x} ${s.y})`); s.value.textContent = `${angle.toFixed(1)}°`;
        now3d[s.index] = { angle };
      } else if (s.type === 'relay') { s.arm.setAttribute('y2', value(s.signal) > 0.5 ? s.shut : s.open); now3d[s.index] = { lit: Number(value(s.signal) > 0.5), color: '#ff3b30' }; }
      else if (s.type === 'speaker') {
        const loud = Math.abs(value(s.signal)) > 0.001;
        s.waves.forEach((w, k) => w.setAttribute('opacity', loud ? 0.7 - 0.3 * k : 0));
      } else if (s.type === 'slide') {
        const on = !!source && Number(source.settings.value) === Number(source.settings.on);
        s.knob.setAttribute('transform', on ? `translate(${s.travel} 0)` : '');
        now3d[s.index] = { on };
      }
      else if (source) {
        const { minimum = 0, maximum = 1 } = source.settings, v = Number(source.settings.value) || 0;
        s.value.textContent = `${Number(v.toPrecision(4))} ${({ degC: '°C' })[s.unit] ?? s.unit ?? ''}`;
        const angle = s.endless ? v * 18 : -135 + (270 * (v - minimum)) / (maximum - minimum || 1);
        s.mark?.setAttribute('transform', `rotate(${angle} ${s.x} ${s.y})`);
        now3d[s.index] = { angle };
      }
    }
    for (const button of buttons) {
      const source = sourceOf(signalOf(button.signal));
      const down = button.down || (source && Number(source.settings.value) === Number(source.settings.on));
      now3d[button.index] = { down };
      button.cap.setAttribute('r', button.r * (down ? 0.83 : 1));
      button.cap.setAttribute('fill', down ? '#c9b98c' : '#efe3c2');
    }
    for (const screen of screens) {
      now3d[screen.index] = { image: session ? screen.frame : null };
      const signal = signalOf(screen.signal);
      let last = null;
      for (let i = data.events.length - 1; i >= 0 && signal; i--) {
        const e = data.events[i];
        if (e.topic === signal && e.time_seconds <= now + 1e-9) { last = e; break; }
      }
      if (!last || !session) { screen.shown.removeAttribute('href'); screen.key = null; screen.frame = null; info.textContent = 'no frame yet'; continue; }
      const p = last.payload || {}, key = `${session.session}:${p.frame}`;
      info.textContent = `${p.width}×${p.height} · t ${last.time_seconds.toFixed(1)} s`;
      if (key === screen.key) continue;
      screen.key = key;
      const url = `/api/display?session=${encodeURIComponent(session.session)}&signal=${encodeURIComponent(signal)}&f=${p.frame}`;
      const order = ++screen.order;
      const next = new Image();                   // swap when it is there, so the screen does not blink
      next.onload = () => { if (order > screen.shownOrder) { screen.shownOrder = order; screen.shown.setAttribute('href', url); screen.frame = next; } };
      next.src = url;
    }
    space?.view?.draw(now3d);
  } };
}
