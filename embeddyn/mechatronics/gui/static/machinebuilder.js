// embeddyn Lab: the two editors of Add component for large machines (used by partforms.js):
//   mechanism  links and joints with weight, drives and contact, simulated by MuJoCo (mechanism.py). The picture is the
//              3-D body the server makes of it; it plays the test run.
//   system     parts of the library and other systems, so many of each, wired by patterns (gui/systemparts.py).
import { cableBodies } from './cables3d.js';
import { ALL_LOOKS as LOOKS } from './looks3d.js';
import { askSure } from './browse.js';
import { extent, faceHit, frames, placed, solve } from './bodymodel.js';
import { solidBodies } from './bodyshapes.js';
import { gauges, greatest, loadBodies, loadTable } from './loads3d.js';
import { cameraFor, I, orbit, paint } from './render3d.js';
import { api, DOMAIN_COLORS, KIND_COLORS, state as lab, toast } from './store.js';

const NS = 'http://www.w3.org/2000/svg';
let kit = null;                                    // the small helpers of partforms.js: h, field, heading, numberInput …
export const use = (tools) => { kit = tools; };
const s = (tag, attrs = {}, ...children) => { const e = document.createElementNS(NS, tag); for (const [k, v] of Object.entries(attrs)) if (v !== null && v !== undefined) e.setAttribute(k, v); e.append(...children); return e; };
const views = new WeakMap();
const viewOf = (ed) => { if (!views.has(ed.doc)) views.set(ed.doc, { at: 0, sel: '', time: 0, playing: false }); return views.get(ed.doc); };
const text = (o, key, ed, attrs = {}) => kit.h('input', { value: o[key] ?? '', ...attrs, oninput: (e) => { o[key] = e.target.value.trim(); ed.changed(); } });
const tick = (o, key, ed, label, about) => kit.h('label', { class: 'pf-tick', title: about }, kit.h('input', { type: 'checkbox', checked: Boolean(o[key]), onchange: (e) => { o[key] = e.target.checked; ed.changed(); } }), label);
const redo = (ed) => { ed.form(); ed.changed(); };
/** Three numbers or formulas side by side. */
function triple(o, key, ed, names, title) {
  o[key] ??= [0, 0, 0];
  return kit.h('div', { class: 'mb-three', title }, names.map((n, k) => kit.h('label', {}, kit.h('small', {}, n), kit.numberInput(o[key], k, ed, { 'aria-label': `${title}: ${n}` }))));
}

// -- mechanism ---------------------------------------------------------------------------------------------------------------
const JOINT = [['fixed', 'stays where it is'], ['hinge', 'turns: a hinge'], ['slide', 'slides'], ['six', 'six ways: each held, limited or on a spring'], ['free', 'free: it stands, falls or walks']];
const WAYS = [['x', 'along x', 'mm'], ['y', 'along y', 'mm'], ['z', 'along z', 'mm'], ['yaw', 'about y', '°'], ['pitch', 'about z', '°'], ['roll', 'about x', '°']];
const DRIVE = [['none', 'none: it moves by itself'], ['position', 'goes to a place'], ['speed', 'keeps a speed'], ['torque', 'gives a torque or force']];
const LOOK = [['box', 'Box'], ['cylinder', 'Cylinder'], ['ball', 'Ball'], ['gear', 'Gear'], ['rack', 'Rack']];
const COLORS = { box: '#8a93a0', cylinder: '#c9ced6', ball: '#3a4049' };
// What holds two links together (couplings.py): what it is called, and what it says of the first and the second.
const TIES = [['mesh', 'Gears: their teeth meet'], ['rack', 'Gear on a rack'], ['worm', 'Worm and gear'], ['belt', 'Belt or chain'], ['screw', 'Screw and nut'], ['rope', 'Rope'], ['rod', 'Rod between two points'], ['spring', 'Spring and damper'], ['gear', 'Moves with: only a ratio'], ['pin', 'Pinned together']];
const TIE_TELLS = { mesh: 'Both need a gear of the same module among their shapes. The ratio comes from the teeth, also when a third link carries an axle round: planets, differentials.', rack: 'The gear is on the first, the rack on the second, which slides.', worm: 'The first is the worm, the second has the gear.', belt: 'Pulleys on the axles of the two; without a size their gears are the sprockets.', screw: 'The first turns, the second slides along its axle.', rope: 'It pulls and never pushes. It may run over guides.', rod: 'Keeps two points as far apart as they are at the start: a tie rod, a push rod.', spring: 'Pulls or pushes back to its length.' };
/** A tie of the many kinds, without a name yet: what to fill in. */
function tieRows(ed, t, names) {
  const { h, field, select, numberInput } = kit, { doc } = ed, kind = t.kind || 'gear', line = ['rope', 'rod', 'spring'].includes(kind);
  if (kind === 'gear') return [field('Ratio', numberInput(t, 'ratio', ed), `${t.a} moves this many times as far as ${t.b}`)];
  if (kind === 'pin') return [h('p', { class: 'pf-cap' }, `Where, from the joint of ${t.a} (mm)`), triple(t, 'at', ed, ['x', 'y', 'z'], 'Place in mm')];
  const n = (key, label, unit, about, attrs = {}) => field(label, numberInput(t, key, ed, attrs), about || unit);
  return [field('Name', h('input', { value: t.name || '', onchange: (e) => { t.name = kit.free(kit.slug(e.target.value), doc.ties.filter((o) => o !== t).map((o) => o.name)); redo(ed); } }), 'Its force is a pin: name_force'), h('p', { class: 'ps-soft' }, TIE_TELLS[kind]),
    line ? [h('p', { class: 'pf-cap' }, `Its end on ${t.a} (mm)`), triple(t, 'at', ed, ['x', 'y', 'z'], 'First end'), kind === 'rope' ? guides(ed, t, names) : null, h('p', { class: 'pf-cap' }, `Its end on ${t.b} (mm)`), triple(t, 'at_b', ed, ['x', 'y', 'z'], 'Second end')] : null,
    ['rope', 'spring'].includes(kind) ? n('long', kind === 'rope' ? 'Length (mm)' : 'Length at rest (mm)', '', 'Empty: as far as it is at the start', { placeholder: 'as it stands' }) : null,
    kind === 'rope' ? h('div', { class: 'be-row' }, tick(t, 'winch', ed, 'On a winch', 'A pin says how long it is')) : null,
    kind === 'rope' ? n('drum', `Wound on ${t.a}, a drum (mm across)`, '', 'The drum winds it up, and its pull turns the drum. Its first end is where it leaves the drum', { placeholder: 'no drum' }) : null,
    kind === 'spring' ? [n('stiff', 'Stiffness (N/mm)'), n('damp', 'Damping (N·s/m)', '', '', { placeholder: '0' })] : null,
    kind === 'belt' ? [n('across_a', `Pulley of ${t.a} (mm)`, '', '', { placeholder: 'its gear' }), n('across_b', `Pulley of ${t.b} (mm)`, '', '', { placeholder: 'its gear' })] : null,
    kind === 'worm' ? n('starts', 'Starts of the worm', '', 'The gear moves on by so many teeth a turn', { placeholder: '1' }) : null, kind === 'screw' ? n('lead', 'Lead (mm a turn)', '', '', { placeholder: '5' }) : null,
    ['belt', 'worm', 'screw'].includes(kind) ? h('div', { class: 'be-row' }, tick(t, 'reverse', ed, kind === 'belt' ? 'Crossed: it turns the other way' : 'Left-handed', '')) : null,
    line ? null : [n('play', 'Play at the teeth (mm)', '', '', { placeholder: '0' }), n('drag', 'Friction (N)', '', 'At the teeth, whatever the load', { placeholder: '0' })],
    n('rated', 'Stands up to (N)', '', 'Only for the display: orange from 70 %, red above', { placeholder: 'not known' })];
}
function guides(ed, t, names) {
  const { h, select } = kit;
  return [...(t.over || []).map((g, k) => h('div', { class: 'mb-place' }, h('div', { class: 'be-row pf-rowhead' }, 'over', select(names, g.link, (v) => { g.link = v; ed.changed(); }, { 'aria-label': `Guide ${k + 1}, on which link` }), h('button', { title: 'Without this guide', 'aria-label': `Remove guide ${k + 1}`, onclick: () => { t.over.splice(k, 1); redo(ed); } }, '✕')), triple(g, 'at', ed, ['x', 'y', 'z'], 'Guide in mm'))),
    h('button', { onclick: () => { (t.over ??= []).push({ link: t.a, at: [0, 0, 0] }); redo(ed); } }, '＋ Guide')];
}
/** The six ways of a joint: which are open, how far, and what brings them back. */
function wayRows(ed, link) {
  const { h, numberInput } = kit;
  link.ways ??= { y: { spring: 10, damping: 100 } };
  return [h('p', { class: 'ps-soft' }, 'What is not ticked is held. Without a lowest and a highest it moves freely; a spring brings it back to 0.'), WAYS.map(([key, label, unit]) => { const w = link.ways[key]; return h('div', { class: 'mb-place' }, h('label', { class: 'pf-tick' }, h('input', { type: 'checkbox', checked: Boolean(w), onchange: (e) => { if (e.target.checked) link.ways[key] = {}; else delete link.ways[key]; redo(ed); } }), label),
    w ? h('div', { class: 'mb-three' }, [['low', `lowest, ${unit}`], ['high', `highest, ${unit}`]].map(([k, n]) => h('label', {}, h('small', {}, n), numberInput(w, k, ed, { placeholder: 'free', 'aria-label': `${label}: ${n}` })))) : null,
    w ? h('div', { class: 'mb-three' }, [['spring', unit === 'mm' ? 'spring, N/mm' : 'spring, N·m/°'], ['damping', unit === 'mm' ? 'damping, N·s/m' : 'damping, N·m·s/rad']].map(([k, n]) => h('label', {}, h('small', {}, n), numberInput(w, k, ed, { placeholder: '0', 'aria-label': `${label}: ${n}` })))) : null); })];
}

const linkOf = (ed) => ed.doc.links.find((l) => l.name === viewOf(ed).sel);
/** The links as a tree: [[link, depth]]. */
function treeOf(links) {
  const out = [], seen = new Set(), known = new Set(links.map((l) => l.name));
  const walk = (parent, depth) => { for (const l of links) if (!seen.has(l) && ((l.parent || '') === parent || (parent === '' && !known.has(l.parent)))) { seen.add(l); out.push([l, depth]); walk(l.name, depth + 1); } };
  walk('', 0);
  for (const l of links) if (!seen.has(l)) out.push([l, 0]);          // carried in a ring: shown all the same, the check says so
  return out;
}
/** What a cable can be held by: every link, and one of many by its number (hip_2); with what it says now. */
const holders = (links, now) => { const all = links.flatMap((l) => [l.name, ...Array.from({ length: Number(l.count) > 1 ? Math.min(Number(l.count), 64) : 0 }, (_, k) => `${l.name}_${k + 1}`)]); return now && !all.includes(now) ? [now, ...all] : all; };
function renameLink(ed, link, to) {
  const from = link.name, taken = ed.doc.links.filter((l) => l !== link).map((l) => l.name);
  to = kit.free(kit.slug(to), taken);
  link.name = to;
  for (const l of ed.doc.links) if (l.parent === from) l.parent = to;
  for (const t of ed.doc.ties || []) { for (const k of ['a', 'b']) if (t[k] === from) t[k] = to; for (const g of t.over || []) if (g.link === from) g.link = to; }
  for (const key of Object.keys(SENSES)) for (const c of ed.doc[key] || []) if (c.link === from) c.link = to;
  const renamed = (name) => (name === from ? to : link.count && String(name).startsWith(`${from}_`) && /^\d+$/.test(name.slice(from.length + 1)) ? to + name.slice(from.length) : name);
  for (const c of ed.doc.leads || []) { if (c.feeds) c.feeds = renamed(c.feeds); for (const p of c.path || []) p.link = renamed(p.link); }
  for (const pin of Object.keys(ed.doc.test.inputs)) if (pin.startsWith(`${from}_`)) kit.keepInput(ed, pin, to + pin.slice(from.length));
  viewOf(ed).sel = to;
  redo(ed);
}

const toothy = (p) => ['gear', 'rack'].includes(p.shape);
/** Two links with gears are most likely meant to turn each other. */
function newTie(doc, names) {
  const geared = doc.links.filter((l) => (l.parts || []).some((p) => p.shape === 'gear')).map((l) => l.name), pairs = geared.flatMap((a, k) => geared.slice(k + 1).map((b) => [a, b])), free = pairs.find(([a, b]) => !doc.ties.some((t) => t.kind === 'mesh' && [t.a, t.b].includes(a) && [t.a, t.b].includes(b)));
  return free ? { kind: 'mesh', name: kit.free('mesh', doc.ties.map((t) => t.name || '')), a: free[0], b: free[1] } : { kind: 'gear', a: names[1], b: names[0], ratio: 1, at: [0, 0, 0] };
}

function mechanismForm(ed) {
  const { h, field, heading, select, numberInput, howMany } = kit, { doc } = ed, ui = viewOf(ed);
  doc.links ??= []; doc.ties ??= [];
  if (!linkOf(ed)) ui.sel = doc.links[0]?.name || '';
  const link = linkOf(ed), pick = (name) => { ui.sel = name; ed.form(); ed.machinePaint?.(); };
  const add = (parent) => {
    const name = kit.free('link', doc.links.map((l) => l.name));
    doc.links.push({ name, parent, at: [0, parent ? 100 : 50, 0], turn: [0, 0, 0], joint: parent ? 'hinge' : 'fixed', axis: 'z', drive: 'none', parts: [{ shape: 'box', size: [60, 100, 60], at: [0, parent ? 50 : 0, 0], turn: [0, 0, 0], mass: 1, color: COLORS.box }] });
    pick(name); ed.changed();
  };
  const copy = () => { const made = structuredClone(link); made.name = kit.free(link.name, doc.links.map((l) => l.name)); doc.links.splice(doc.links.indexOf(link) + 1, 0, made); pick(made.name); ed.changed(); };
  const remove = async () => {
    const below = new Set([link.name]);
    for (const [l] of treeOf(doc.links)) if (below.has(l.parent)) below.add(l.name);
    if (below.size > 1 && !await askSure(`Remove ${link.name} and the ${below.size - 1} link${below.size > 2 ? 's' : ''} it carries?`)) return;
    doc.links = doc.links.filter((l) => !below.has(l.name)); doc.ties = doc.ties.filter((t) => !below.has(t.a) && !below.has(t.b) && !(t.over || []).some((g) => below.has(g.link)));
    pick(link.parent || doc.links[0]?.name || ''); ed.changed();
  };
  const row = ([l, depth]) => h('button', { type: 'button', class: `mb-link${l === link ? ' sel' : ''}`, 'data-link': l.name, style: `padding-left:${6 + depth * 13}px`, 'aria-pressed': String(l === link), onclick: () => pick(l.name) },
    h('i', { 'aria-hidden': 'true' }, { hinge: '⟲', slide: '↔', free: '✥', six: '✣' }[l.joint] || '▪'), h('span', {}, l.name + (l.count ? ` ×${l.count}` : '')), l.drive && l.drive !== 'none' && ['hinge', 'slide'].includes(l.joint) ? h('small', {}, 'driven') : null);
  const out = [heading('connects', 'Links'), h('div', { class: 'mb-tree', role: 'group', 'aria-label': 'The links, each below the one that carries it' }, treeOf(doc.links).map(row)),
    h('div', { class: 'be-row' }, h('button', { title: link ? `A link carried by ${link.name}` : 'A link', onclick: () => add(link?.name || '') }, link ? '＋ On this one' : '＋ Link'), h('button', { title: 'A link that nothing carries', onclick: () => add('') }, '＋ On the ground'),
      link ? h('button', { title: 'The same once more', onclick: copy }, 'Copy') : null, link ? h('button', { title: 'Remove it, with what it carries', onclick: remove }, '✕ Remove') : null)];
  if (link) {
    const turns = link.joint === 'hinge', moves = turns || link.joint === 'slide', unit = turns ? '°' : 'mm', drive = link.drive || 'none';
    out.push(heading('behaves', `The link ${link.name}`),
      field('Name', h('input', { value: link.name, onchange: (e) => renameLink(ed, link, e.target.value) })), howMany(link, ed),
      link.count ? tick(link, 'chain', ed, 'A chain: each carries the next', 'A tail, a spine, a cable carrier') : null,
      field('Carried by', select([['', 'the ground'], ...doc.links.filter((l) => l !== link).map((l) => l.name)], link.parent || '', (v) => { link.parent = v; redo(ed); }), 'Of as many as this one, each carries the one with its number'),
      h('p', { class: 'pf-cap' }, link.parent ? `Where its joint is, seen from ${link.parent} (mm): x forward, y up, z right` : 'Where it is (mm): x forward, y up, z right'), triple(link, 'at', ed, ['x', 'y', 'z'], 'Place in mm'),
      h('p', { class: 'pf-cap' }, 'Turned about (°)'), triple(link, 'turn', ed, ['x', 'y', 'z'], 'Turned in degrees'),
      field('Joint', select(JOINT, link.joint || 'fixed', (v) => { link.joint = v; redo(ed); })),
      moves ? [field(turns ? 'Turns about' : 'Slides along', select([['x', 'x: forward'], ['y', 'y: up'], ['z', 'z: right']], link.axis || 'z', (v) => { link.axis = v; ed.changed(); })),
        h('div', { class: 'mb-three' }, [['low', 'lowest'], ['high', 'highest'], ['start', 'at the start']].map(([k, n]) => h('label', {}, h('small', {}, `${n}, ${unit}`), numberInput(link, k, ed, { placeholder: k === 'start' ? '0' : 'free', 'aria-label': n })))),
        field('Drive', select(DRIVE, drive, (v) => { link.drive = v; if (v !== 'none') link.strength ||= 10; redo(ed); })),
        drive === 'none' ? field(turns ? 'Spring (N·m/rad)' : 'Spring (N/m)', numberInput(link, 'spring', ed, { placeholder: 'none' }), 'Pulls it back to 0') : field(turns ? 'At most (N·m)' : 'At most (N)', numberInput(link, 'strength', ed), 'What its motor and gear can give'),
        h('details', { class: 'mb-more' }, h('summary', {}, 'Friction, stiffness, readings'),
          field('Damping', numberInput(link, 'damping', ed, { placeholder: drive === 'none' ? '0.05' : '0' }), turns ? 'N·m·s/rad' : 'N·s/m'), field('Friction', numberInput(link, 'friction', ed, { placeholder: '0' }), turns ? 'N·m, dry' : 'N, dry'),
          field('Rotor', numberInput(link, 'rotor', ed, { placeholder: '0' }), turns ? 'kg·m²: the inertia of the motor, seen after the gear' : 'kg, as if it were moved along'),
          drive === 'position' ? field(turns ? 'Stiffness (N·m/°)' : 'Stiffness (N/mm)', numberInput(link, 'stiff', ed, { placeholder: 'from its strength' }), 'How hard it holds its place') : null, ['position', 'speed'].includes(drive) ? field('Drive damping', numberInput(link, 'damp', ed, { placeholder: 'from what it carries' }), turns ? 'N·m·s/rad' : 'N·s/m') : null,
          h('p', { class: 'pf-cap' }, 'What it does at work, for the life of the cables over it'),
          h('div', { class: 'mb-three' }, [['work_low', `from, ${unit}`, 'lowest'], ['work_high', `to, ${unit}`, 'highest'], ['pace', 'a minute', 'no hours']].map(([k, n, none]) => h('label', {}, h('small', {}, n), numberInput(link, k, ed, { placeholder: none, 'aria-label': { work_low: 'At work, from', work_high: 'At work, to', pace: 'Movements a minute' }[k] })))),
          h('div', { class: 'be-row' }, tick(link, 'speed', ed, 'Speed out', 'A pin for its speed'), tick(link, 'load', ed, 'Load out', 'A pin for what its drive gives'), drive === 'none' ? null : tick(link, 'meter', ed, 'Power out', 'A pin for the watts of its drive, for the Power workspace'), tick(link, 'track', ed, 'Place out', 'Pins for where it is in the room')))] : null,
      link.joint === 'six' ? wayRows(ed, link) : null,
      link.joint === 'free' ? tick(link, 'speed', ed, 'Gyroscope: its speeds as pins', 'Its speed, and its turning about its own axes') : null,
      h('div', { class: 'be-row' }, tick(link, 'touch', ed, 'Touch out', 'A pin for how hard it presses on something'), h('label', { class: 'pf-tick', title: 'What carries it gives it so much force and torque: pins, arrows in the picture, and the table' }, h('input', { type: 'checkbox', checked: Boolean(link.forces), onchange: (e) => { link.forces = e.target.checked; redo(ed); } }), 'Forces and torques at its joint')),
      link.forces ? h('div', { class: 'mb-three' }, [['rated_force', 'stands up to, N'], ['rated_torque', 'stands up to, N·m']].map(([k, n]) => h('label', {}, h('small', {}, n), numberInput(link, k, ed, { placeholder: 'not known', 'aria-label': n })))) : null,
      field('Touches', select([['floor', 'the floor'], ['all', 'the floor and other links'], ['nothing', 'nothing']], link.touches || 'floor', (v) => { link.touches = v; ed.changed(); })), field('Grip', numberInput(link, 'grip', ed, { placeholder: '1' }), 'Friction on the floor: rubber 1, ice 0.05'),
      field('Pushed from outside', select([['', 'no'], ['x', 'a pin for a force along x'], ['y', 'along y'], ['z', 'along z']], link.push || '', (v) => { link.push = v; ed.changed(); }), 'For wind, a knock, a load'),
      heading('looks', 'Its shapes'), h('p', { class: 'ps-soft' }, 'They are what it looks like, what it weighs and what touches. Without a mass a shape is only seen.'),
      (link.parts ??= []).map((p, k) => h('div', { class: 'pf-item' }, h('div', { class: 'be-row pf-rowhead' }, select(LOOK, p.shape, (v) => { p.shape = v; if (toothy(p)) { p.teeth ||= 20; p.module ||= 2; p.wide ||= 10; if (v === 'gear' && !p.turn?.some(Number)) p.turn = { x: [0, 0, 90], z: [90, 0, 0] }[link.axis || 'z'] || [0, 0, 0]; } redo(ed); }, { 'aria-label': 'Shape' }), h('input', { type: 'color', value: /^#[0-9a-f]{6}$/i.test(p.color) ? p.color : '#8a93a0', 'aria-label': 'Colour', oninput: (e) => { p.color = e.target.value; ed.changed(); } }), h('button', { title: 'Remove it', 'aria-label': 'Remove the shape', onclick: () => { link.parts.splice(k, 1); redo(ed); } }, '✕')),
        toothy(p) ? [h('div', { class: 'mb-three' }, [['teeth', 'teeth'], ['module', 'module, mm'], ['wide', 'wide, mm']].map(([k, n]) => h('label', {}, h('small', {}, n), numberInput(p, k, ed, { 'aria-label': n })))), p.shape === 'gear' ? h('div', { class: 'be-row' }, tick(p, 'inside', ed, 'A ring: teeth on the inside', ''), h('small', {}, Number(p.teeth) && Number(p.module) ? `pitch circle ${kit.short(p.teeth * p.module)} mm` : '')) : null] : triple(p, 'size', ed, p.shape === 'box' ? ['long', 'high', 'wide'] : p.shape === 'ball' ? ['across'] : ['across', 'long'], 'Size in mm'), triple(p, 'at', ed, ['x', 'y', 'z'], 'Its middle, from the joint, in mm'), field('Mass (kg)', numberInput(p, 'mass', ed)), p.shape === 'box' ? field('Drawn as', select(LOOKS.some(([v]) => v === (p.looks || '')) ? LOOKS : [...LOOKS, [p.looks, p.looks]], p.looks || '', (v) => { if (v) p.looks = v; else delete p.looks; ed.changed(); }), 'Only the picture: the physics takes the box') : null,
        p.shape === 'ball' ? null : h('details', { class: 'mb-more' }, h('summary', {}, 'Turned'), triple(p, 'turn', ed, ['x', 'y', 'z'], 'Turned in degrees')))),
      h('button', { onclick: () => { link.parts.push({ shape: 'box', size: [50, 50, 50], at: [0, 0, 0], turn: [0, 0, 0], mass: 0.5, color: COLORS.box }); redo(ed); } }, '＋ Shape'));
  }
  const names = doc.links.map((l) => l.name);
  out.push(heading('connects', 'Ties'), doc.ties.length ? null : h('p', { class: 'ps-soft' }, 'Two links that gears, a belt, a screw, a rope, a rod or a spring hold together. The force in each is shown.'),
    doc.ties.map((t, k) => h('div', { class: 'pf-item' }, h('div', { class: 'be-row pf-rowhead' }, select(TIES, t.kind || 'gear', (v) => { t.kind = v; if (!['gear', 'pin'].includes(v)) t.name ||= kit.free(v, doc.ties.map((o) => o.name || '')); if (v === 'spring') t.stiff ??= 10; redo(ed); }, { 'aria-label': 'What holds them together' }), h('button', { title: 'Remove it', 'aria-label': 'Remove the tie', onclick: () => { doc.ties.splice(k, 1); redo(ed); } }, '✕')),
      h('div', { class: 'be-row' }, select(names, t.a, (v) => { t.a = v; redo(ed); }, { 'aria-label': 'First link' }), 'and', select(names, t.b, (v) => { t.b = v; redo(ed); }, { 'aria-label': 'Second link' })), tieRows(ed, t, names))),
    names.length > 1 ? h('button', { onclick: () => { doc.ties.push(newTie(doc, names)); redo(ed); } }, '＋ Tie') : null,
    ...cableForm(ed), ...workForm(ed), ...senseForm(ed), heading('behaves', 'Around it'), h('label', { class: 'pf-tick' }, h('input', { type: 'checkbox', checked: doc.floor !== false, onchange: (e) => { doc.floor = e.target.checked; ed.changed(); } }), 'It stands on a floor'), field('Gravity (m/s²)', numberInput(doc, 'gravity', ed, { placeholder: '9.81' }), 'The Moon 1.62, in orbit 0'));
  return out;
}

/** A colour with much of the accent in it: the link that is chosen. */
const tinted = (color) => { const part = (c, k) => parseInt(c.slice(1 + 2 * k, 3 + 2 * k), 16), own = /^#[0-9a-f]{6}$/i.test(color) ? color : '#888888'; return `#${[0, 1, 2].map((k) => Math.round(0.35 * part(own, k) + 0.65 * part('#f0a020', k)).toString(16).padStart(2, '0')).join('')}`; };
const nameOf = (id) => id.replace(/__\d+$/, '');                    // of a shape: its link; knee_2 is of the row knee
const rowOf = (ed, id) => { const name = nameOf(id); return ed.doc.links.find((l) => l.name === name) || ed.doc.links.find((l) => l.count && name.replace(/_\d+$/, '') === l.name); };
/** The first shape a ray meets. */
function hit(solids, at, from, along) {
  let best = null;
  for (const solid of solids) { const f = faceHit(solid, placed(solid, at[solid.rides] || at['']), from, along); if (f && (!best || f.near < best.near)) best = { solid, near: f.near }; }
  return best;
}

// -- the cables over its joints (leads.py, flexlife.py) ----------------------------------------------------------------------------
export const PLUGS = [['', 'held by a tie'], ['dupont', 'a 2.54 mm plug'], ['xt60', 'an XT60 power plug'], ['ffc', 'a socket for a flat cable']];
export const WIRES = [['servo-26', 'Servo lead 26 AWG, 30 x 0.08'], ['servo-22', 'Servo lead 22 AWG, 60 x 0.08'], ['silicone-26', 'Silicone wire 26 AWG, 66 x 0.05'], ['silicone-16', 'Silicone wire 16 AWG, 252 x 0.08'], ['ffc-05', 'Flat flexible cable 0.5 mm pitch, copper 0.05 x 0.3'], ['hookup-26', 'Hook-up wire 26 AWG, 7 x 0.16'], ['silicone-24', 'Silicone wire 24 AWG, 40 x 0.08'], ['silicone-18', 'Silicone wire 18 AWG, 150 x 0.08'], ['sheathed-025', 'Shielded cable, cores of 0.25 mm2, 14 x 0.15'], ['sheathed-05', 'Shielded cable, cores of 0.5 mm2, 16 x 0.2'], ['sheathed-1', 'Cable, cores of 1 mm2, 32 x 0.2'], ['sheathed-15', 'Mains cable, cores of 1.5 mm2, 30 x 0.25'], ['solid-24', 'Solid wire 24 AWG, 1 x 0.51']];
function cableForm(ed) {
  const { h, field, heading, select, numberInput, howMany } = kit, { doc } = ed, names = doc.links.map((l) => l.name), leads = doc.leads || [], ui = viewOf(ed);
  const driven = doc.links.filter((l) => (l.drive || 'none') !== 'none');
  const add = () => { const to = linkOf(ed) || doc.links.at(-1), from = to.parent || names[0]; (doc.leads ??= []).push({ name: kit.free('lead', leads.map((c) => c.name)), ...(to.count ? { count: to.count } : {}), wire: 'servo-26', cores: 3, feeds: '', path: [{ link: from, at: [0, 20, 0], way: [1, 0, 0] }, { link: to.name, at: [40, 20, 0], way: [1, 0, 0] }] }); ui.lead = doc.leads.at(-1).name; redo(ed); };
  const place = (c, p, k) => h('div', { class: 'mb-place' },
    h('div', { class: 'be-row pf-rowhead' }, h('b', {}, `${k + 1}`), select(holders(doc.links, p.link), p.link, (v) => { p.link = v; ed.changed(); }, { 'aria-label': `Place ${k + 1}, on which link` }), c.path.length > 2 ? h('button', { title: 'Do not hold it here', 'aria-label': `Remove place ${k + 1}`, onclick: () => { c.path.splice(k, 1); redo(ed); } }, '✕') : null),
    h('p', { class: 'pf-cap' }, `Where, from the joint of ${p.link} (mm)`), triple(p, 'at', ed, ['x', 'y', 'z'], 'Place in mm'), h('p', { class: 'pf-cap' }, 'Which way the cable runs there'), triple(p, 'way', ed, ['x', 'y', 'z'], 'Way of the cable'), field('Here it is', select(PLUGS, p.plug || '', (v) => { if (v) p.plug = v; else delete p.plug; ed.changed(); })),
    k < c.path.length - 1 ? field('Free cable to the next (mm)', numberInput(p, 'length', ed, { placeholder: 'a good length' }), 'From this place to the next one. Empty: over a joint the shortest that lasts, else the straight way and a little more') : null,
    k < c.path.length - 1 ? field('In a drag chain (mm across)', numberInput(p, 'chain', ed, { placeholder: 'none' }), 'Along a slide: straight, a half circle, straight back. Its two ends run against each other, twice its bending radius apart') : null);
  const out = [heading('connects', 'Cables'), h('p', { class: 'ps-soft' }, 'What runs over the joints: where each cable is held, and how much is free between. The picture shows how it is bent and how long its copper lasts.')];
  for (const [n, c] of leads.entries()) {
    c.path ??= [];
    out.push(h('details', { class: 'pf-item mb-more', open: ui.lead === c.name, ontoggle: (e) => { if (e.target.open) ui.lead = c.name; else if (ui.lead === c.name) ui.lead = ''; } }, h('summary', {}, c.name + (c.count ? ` ×${c.count}` : '')),
      field('Name', h('input', { value: c.name, onchange: (e) => { c.name = kit.free(kit.slug(e.target.value), leads.filter((o) => o !== c).map((o) => o.name)); ui.lead = c.name; redo(ed); } })), howMany(c, ed),
      field('Wire', select(WIRES, c.wire || 'servo-26', (v) => { c.wire = v; ed.changed(); }), 'Thin strands last longer'), field('Cores', numberInput(c, 'cores', ed, { placeholder: '3' })),
      field('Feeds the drive of', select([['', 'none: a sensor'], ...holders(driven, c.feeds)], c.feeds || '', (v) => { c.feeds = v; ed.changed(); }), 'When its copper has cracked, this drive goes limp'),
      field('Comes from', text(c, 'start', ed, { placeholder: 'the controller' }), 'For the wiring diagram'), field('At its end', text(c, 'end', ed, { placeholder: 'MG996R servo' }), 'For the wiring diagram and the parts list'),
      field('Strands hold on (0–1)', numberInput(c, 'grip', ed, { placeholder: 'not known' }), '0: every strand slides and bends by itself. 1: like solid copper. Only a bending test tells; without it the life is given as a range'),
      tick(c, 'bend', ed, 'Bend out', 'A pin for its smallest radius'), c.path.map((p, k) => place(c, p, k)),
      h('div', { class: 'be-row' }, h('button', { title: 'Hold the cable once more, after the last place', onclick: () => { c.path.push(structuredClone(c.path.at(-1))); redo(ed); } }, '＋ Place'), h('button', { title: 'Remove the cable', onclick: () => { leads.splice(n, 1); redo(ed); } }, '✕ Remove'))));
  }
  if (names.length > 1) out.push(h('button', { onclick: add }, '＋ Cable'));
  if (leads.length) out.push(field('Ages faster by', numberInput(doc, 'wear', ed, { placeholder: '1' }), 'In a run: 100000 shows in seconds what takes weeks'));
  return out;
}

// -- a block that is milled from all sides (solidwork.py) -------------------------------------------------------------------------------
const cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
/** How the part lies when its side `up` (in its own axes) looks up: rows of a matrix, to x right, y up, z to the front. */
const lying = (up) => { const side = Math.abs(up[2]) > 0.99 ? [1, 0, 0] : cross(up, [0, 0, 1]); return [side, up, cross(side, up)].map((q) => q.map((v) => v + 0)); };
const SIDES = [['0,0,1', 'its top'], ['1,0,0', 'its right side (+x)'], ['-1,0,0', 'its left side (−x)'], ['0,1,0', 'its back (+y)'], ['0,-1,0', 'its front (−y)'], ['0,0,-1', 'its underside']];
const WANTED = { box: [['low', 'Lowest corner'], ['high', 'Highest corner']], cylinder: [['at', 'Middle of its foot'], ['along', 'Its direction']], slot: [['at', 'Middle of its foot'], ['along', 'Its direction'], ['way', 'Goes on to']], ball: [['at', 'Middle']], groove: [['at', 'Middle at its start']] };
const WANTED_NUMBERS = { box: [], cylinder: [['radius', 'Radius'], ['tall', 'Long']], slot: [['radius', 'Radius'], ['tall', 'Deep']], ball: [['radius', 'Radius']], groove: [['far', 'From the axis'], ['radius', 'Radius of the ball'], ['rise', 'Rises a turn'], ['turns', 'Turns']] };
const wantedStart = (shape) => ({ box: { low: [-20, -20, 0], high: [20, 20, 20] }, cylinder: { at: [0, 0, 0], along: [0, 0, 1], radius: 10, tall: 20 }, slot: { at: [0, 0, 10], along: [0, 0, 1], way: [10, 0, 0], radius: 3, tall: 20 }, ball: { at: [0, 0, 10], radius: 10 }, groove: { at: [0, 0, 10], far: 20, radius: 3, rise: 6, turns: 1 } })[shape];
const MILLED = [['foam', 'Polystyrene foam'], ['pom', 'POM (acetal)'], ['aluminium', 'Aluminium 6061'], ['brass', 'Brass'], ['iron', 'Grey cast iron'], ['steel', 'Steel C45'], ['stainless', 'Stainless steel 304'], ['titanium', 'Titanium Ti-6Al-4V']];
const COOLED = [['none', 'none'], ['air', 'air jet'], ['mist', 'oil mist'], ['suction', 'suction hose'], ['emulsion', 'emulsion'], ['oil', 'cutting oil']];
function solidStart(w) {
  w.stock ??= [[-20, -20, 0], [20, 20, 30]]; w.clampings ??= [{ name: 'top', at: [0, 0, 0], turn: lying([0, 0, 1]), hold: [] }];
  w.tools ??= [{ name: 'flat 6', shape: 'flat', across: 6, long: 30, holder: 24 }]; w.wanted ??= [{ op: 'add', shape: 'box', ...wantedStart('box') }];
}
function solidRows(w, ed) {
  const { h, field, select, numberInput } = kit;
  solidStart(w);
  const list = (title, rows, name, body, start) => h('details', { class: 'pf-item mb-more' }, h('summary', {}, `${title}: ${rows.length}`),
    rows.map((q, n) => h('details', { class: 'pf-item mb-more' }, h('summary', {}, `${n + 1}. ${name(q)}`), body(q), h('div', { class: 'be-row' }, h('button', { title: `Remove it`, onclick: () => { rows.splice(n, 1); redo(ed); } }, '✕ Remove')))),
    h('div', { class: 'be-row' }, h('button', { onclick: () => { rows.push(start()); redo(ed); } }, '＋ One more')));
  const named = (q) => field('Name', h('input', { value: q.name || '', onchange: (e) => { q.name = e.target.value; redo(ed); } }));
  const upOf = (turn) => SIDES.find(([k]) => k.split(',').every((v, i) => Math.abs(turn[1][i] - v) < 1e-6))?.[0] || '';
  return [h('p', { class: 'pf-cap' }, 'The part has axes of its own, z up as on its drawing (mm). The block, lowest and highest corner'), triple(w.stock, 0, ed, ['x', 'y', 'z'], 'Lowest corner in mm'), triple(w.stock, 1, ed, ['x', 'y', 'z'], 'Highest corner in mm'),
    list('Clampings', w.clampings, (c) => c.name || 'clamping', (c) => [named(c), field('Looks up', select([...SIDES, ...(upOf(c.turn) ? [] : [['', 'a slanted side']])], upOf(c.turn), (v) => { if (v) { c.turn = lying(v.split(',').map(Number)); ed.changed(); } })), h('p', { class: 'pf-cap' }, `The part’s zero, from the joint of ${w.table} (mm)`), triple(c, 'at', ed, ['x', 'y', 'z'], 'Zero in mm')],
      () => ({ name: `clamping ${w.clampings.length + 1}`, at: [0, 0, 0], turn: lying([0, 0, 1]), hold: [] })),
    list('Tools', w.tools, (q) => q.name || 'tool', (q) => [named(q), field('Its end', select([['flat', 'flat'], ['ball', 'round']], q.shape, (v) => { q.shape = v; ed.changed(); })), [['across', 'Across (mm)'], ['long', 'Stands out (mm)'], ['holder', 'Holder across (mm)'], ['teeth', 'Teeth']].map(([k, label]) => field(label, numberInput(q, k, ed)))],
      () => ({ name: `tool ${w.tools.length + 1}`, shape: 'flat', across: 4, long: 30, holder: 24 })),
    list('The wanted part', w.wanted, (q) => `${{ add: 'add', cut: 'cut out', keep: 'keep only what is in' }[q.op]} a ${q.shape}`, (q) => [field('It', select([['add', 'is added'], ['cut', 'is cut out'], ['keep', 'keeps what is in it']], q.op, (v) => { q.op = v; redo(ed); })),
      field('Shape', select([['box', 'box'], ['cylinder', 'cylinder'], ['slot', 'slot'], ['ball', 'ball'], ['groove', 'groove round z']], q.shape, (v) => { const { op } = q; for (const k of Object.keys(q)) delete q[k]; Object.assign(q, { op, shape: v, ...wantedStart(v) }); redo(ed); })),
      WANTED[q.shape].map(([k, label]) => [h('p', { class: 'pf-cap' }, label), triple(q, k, ed, ['x', 'y', 'z'], label)]), WANTED_NUMBERS[q.shape].map(([k, label]) => field(label, numberInput(q, k, ed)))], () => ({ op: 'cut', shape: 'cylinder', ...wantedStart('cylinder') })),
    field('Material', select([['', 'none: no heat, no chips'], ...MILLED, ...(w.material && !MILLED.some(([k]) => k === w.material) ? [[w.material, `by formula: ${w.material}`]] : [])], w.material || '', (v) => { if (v) { w.material = v; w.coolant ??= { kind: 'none', at: [40, 20, 30] }; } else { delete w.material; delete w.coolant; } redo(ed); }), 'Its cutting force, heat and chips; a formula gives its number from 1'),
    w.material ? [field('Coolant', select(COOLED, w.coolant?.kind || 'none', (v) => { (w.coolant ??= { at: [40, 20, 30] }).kind = v; delete w.coolant.flow; delete w.coolant.nozzle; redo(ed); })),
      (w.coolant?.kind || 'none') !== 'none' ? [h('p', { class: 'pf-cap' }, `The mouth of its nozzle, from the joint of ${w.tool} (mm); it looks at the tip`), triple(w.coolant, 'at', ed, ['x', 'y', 'z'], 'Nozzle in mm'), [['flow', 'Flow (l/min)'], ['nozzle', 'Nozzle across (mm)'], ['tank', 'Tank (l)']].map(([k, label]) => field(label, numberInput(w.coolant, k, ed, { placeholder: 'usual' })))] : null,
      [['room', 'Room (°C)', '22'], ['power', 'Spindle gives (W)', '500']].map(([k, label, usual]) => field(label, numberInput(w, k, ed, { placeholder: usual }))),
      h('p', { class: 'pf-cap' }, 'The machine’s x, y and z when the tip stands on the joint of the table: the optimizer of the G-code needs it'), triple(w, 'machine', ed, ['x', 'y', 'z'], 'Place in mm')] : null,
    [['cell', 'Cell (mm)', '0.5'], ['tolerance', 'Tolerance (mm)', '0.25'], ...(w.material ? [] : [['need', 'Energy to cut (J/mm³)', '0.05']]), ['rate', 'Pictures a second', '2']].map(([k, label, usual]) => field(label, numberInput(w, k, ed, { placeholder: usual }))),
    h('p', { class: 'ps-soft' }, 'Pins: speed, tool and clamping (from 1) in; what still has to go, what was cut away wrongly and collisions out. With a material also the pump of the coolant in; force, bending, heat, wear and chips out.')];
}

// -- a spool that is damp, full of bubbles, too thick or stuck (filament.py) -----------------------------------------------------------
const PLASTICS = [['pla', 'PLA'], ['petg', 'PETG'], ['abs', 'ABS'], ['nylon', 'Nylon 6'], ['pc', 'Polycarbonate'], ['tpu', 'TPU 95A']];
const SPOOL = [
  ['Water: how it was stored and dried', [['humidity', 'Humidity of the air (%)', '40'], ['room', 'Temperature (°C)', '23'], ['days', 'Days there', '0'], ['dry_hours', 'Then dried for (h)', '0'], ['dry_at', 'Dried at (°C)', '50']]],
  ['Bubbles from its making', [['voids', 'Air in it (%)', '0'], ['bubble', 'A bubble across (mm)', '0.6']]],
  ['Diameter', [['across', 'True diameter (mm)', 'as set'], ['rough', 'Scatters by ± (mm)', '0'], ['wave', 'Waves by ± (mm)', '0'], ['every', 'A wave is long (mm)', '1000'], ['lump', 'Thick places: thicker by (mm)', '0'], ['lumps_every', 'One in every (mm)', '300'], ['lump_long', 'So long (mm)', '8']]],
  ['Where it goes through', [['bore', 'Narrowest hole (mm)', '2.0'], ['clog', 'Nozzle closed by (%)', '0'], ['grip', 'The wheel pushes with (N)', '80'], ['drag', 'The spool pulls back with (N)', '2'], ['seed', 'Another number: other places', '1']]]];
function spoolRows(w, ed) {
  const { h, field, select, numberInput } = kit, own = w.spool?.material;
  return [field('Filament', select([['', 'as it should be'], ...PLASTICS, ...(own && !PLASTICS.some(([k]) => k === own) ? [[own, `by formula: ${own}`]] : [])], own || '', (v) => { if (v) (w.spool ??= {}).material = v; else delete w.spool; redo(ed); }), 'With a plastic chosen it can be damp, have bubbles, be too thick or get stuck'),
    w.spool ? [SPOOL.map(([title, rows]) => h('details', { class: 'pf-item mb-more', open: rows.some(([k]) => w.spool[k] !== undefined) }, h('summary', {}, title), rows.map(([k, label, usual]) => field(label, numberInput(w.spool, k, ed, { placeholder: usual }))))),
      h('p', { class: 'ps-soft' }, `Pins: ${w.name}_hot takes the temperature of the nozzle. Out come flow, force, slip, diameter, water, voids, gaps, what truly moved, the signal of a filament sensor (wheel), and stuck.`)] : null];
}

// -- what it makes (works.py): a laser that marks and cuts, a nozzle that lays beads ---------------------------------------------------
function workForm(ed) {
  const { h, field, heading, select, numberInput } = kit, { doc } = ed, names = doc.links.map((l) => l.name), ui = viewOf(ed), works = doc.works || [];
  const add = () => { const w = { name: kit.free('work', works.map((o) => o.name)), kind: 'burn', tool: (linkOf(ed) || doc.links.at(-1)).name, tip: [0, 0, 0], table: doc.links[0].name, at: [0, 0, 0], wide: 200, deep: 200, spot: 0.2 }; (doc.works ??= []).push(w); ui.work = w.name; redo(ed); };
  return [heading('connects', 'What it makes'), works.length ? null : h('p', { class: 'ps-soft' }, 'A picture of a sheet under a laser, of what a print head lays on a bed, of a block under a milling cutter, or a panel whose cells rise under a finger. The Camera instrument shows it.'),
    ...works.map((w, n) => h('details', { class: 'pf-item mb-more', open: ui.work === w.name, ontoggle: (e) => { if (e.target.open) ui.work = w.name; else if (ui.work === w.name) ui.work = ''; } }, h('summary', {}, `${{ bead: 'Printed', mill: 'Milled', solid: 'Milled from all sides', cells: 'Haptic panel' }[w.kind] || 'Lasered'}: ${w.name}`),
      field('Name', h('input', { value: w.name, onchange: (e) => { w.name = kit.free(kit.slug(e.target.value), works.map((o) => o.name).filter((o) => o !== w.name)); ui.work = w.name; redo(ed); } })),
      field('Made by', select([['burn', 'a laser'], ['bead', 'a nozzle with filament'], ['mill', 'a milling cutter, from above'], ['solid', 'a milling cutter, from all sides'], ['cells', 'pumps under a film, felt by a finger']], w.kind, (v) => { w.kind = v; if (v === 'solid') solidStart(w); redo(ed); })),
      field('Tool on', select(names, w.tool, (v) => { w.tool = v; ed.changed(); })), h('p', { class: 'pf-cap' }, `Its tip, from the joint of ${w.tool} (mm)`), triple(w, 'tip', ed, ['x', 'y', 'z'], 'Tip in mm'),
      field(w.kind === 'solid' ? 'Clamped on' : 'Lies on', select(names, w.table, (v) => { w.table = v; ed.changed(); })), w.kind === 'solid' ? solidRows(w, ed) : [h('p', { class: 'pf-cap' }, `Its left rear corner, from the joint of ${w.table} (mm)`), triple(w, 'at', ed, ['x', 'y', 'z'], 'Corner in mm'),
      [['wide', 'Wide (mm)'], ['deep', 'Deep (mm)'], ['spot', { bead: 'Nozzle (mm)', mill: 'Cutter across (mm)', cells: 'Cell across (mm)' }[w.kind] || 'Spot (mm)'], ...(w.kind === 'cells' ? [['columns', 'Cells along x'], ['rows', 'Cells along z'], ['pressure', 'Most pressure (kPa)'], ['fill', 'Pumps its volume in (s)'], ['volts', 'At (V)'], ['watts', 'Power of a cell (W)'], ['film', 'Film thick (mm)'], ['soft', 'Film’s E (MPa)']] : w.kind === 'bead' ? [['filament', 'Filament across (mm)']] : w.kind === 'mill' ? [['thick', 'Thick (mm)'], ['need', 'Energy to cut (J/mm³)']] : [['need', 'Cuts through above (J/mm)']]), ['rate', 'Pictures a second']].map(([k, label]) => field(label, numberInput(w, k, ed, { placeholder: 'usual' }))), w.kind === 'bead' ? spoolRows(w, ed) : null],
      h('div', { class: 'be-row' }, h('button', { title: 'Remove what it makes', onclick: () => { works.splice(n, 1); redo(ed); } }, '✕ Remove')))),
    names.length > 1 ? h('button', { onclick: add }, '＋ Work') : null];
}

/** The CAD of an open machine that is not on this computer: what it is, and a button that fetches it. */
function fetchModels(ed) {
  const { h } = kit;
  return (ed.checked?.lacking || []).map((m) => {
    const said = h('small', {}, m.state === 'working' ? m.said : `${m.license}, from ${new URL(m.source).host}${m.megabytes ? `, ${m.megabytes} MB` : ', already on this computer'}. Until then it is drawn as plain shapes.`);
    const follow = async (first) => {
      button.disabled = true;
      try {
        const now = await api('machine/models', { id: m.id, fetch: first });
        said.textContent = now.said;
        if (now.state === 'working') { setTimeout(() => said.isConnected && follow(false), 1500); return; }
        if (now.state === 'ready') { ed.changed(); return; }
      } catch (error) { said.textContent = error.message; }
      button.disabled = false;
    };
    const button = h('button', { class: 'primary', onclick: () => follow(true) }, m.megabytes ? 'Fetch its CAD' : 'Use its CAD');
    if (m.state === 'working') setTimeout(() => follow(false), 0);
    return h('div', { class: 'be-row mb-lacking' }, h('b', {}, m.name), said, button);
  });
}

// -- what it senses with (cameras.py, senses.py) -------------------------------------------------------------------------------------
const SENSES = {
  cameras: { title: 'Camera', name: 'eye', made: { fov: 42, width: 160, height: 120, rate: 10 }, turns: 'It looks along x. Turned (degrees)', rows: [['fov', 'Sees, top to bottom (°)', '42'], ['width', 'Picture, pixels across', '160'], ['height', 'Picture, pixels high', '120'], ['rate', 'Pictures a second', '10']], depth: [['range', 'Reach (mm)', '4000'], ['noise', 'Scatter (mm)', '0']] },
  lidars: { title: 'Lidar', name: 'lidar', made: { rays: 360, span: 360, range: 12000, rate: 10 }, turns: 'It scans the plane of x and z. Turned (degrees)', rows: [['rays', 'Rays in a scan', '360'], ['span', 'Round (°)', '360'], ['range', 'Reach (mm)', '12000'], ['rate', 'Scans a second', '10'], ['noise', 'Scatter (mm)', '0']] },
  mics: { title: 'Microphone', name: 'ear', made: { loudest: 94 }, rows: [['loudest', 'Clips above (dB)', '94'], ['servos', 'Its own gears (dB)', '0']] },
  sounds: { title: 'Sound', name: 'beeper', made: { kind: 'beep', frequency: 1000, level: 75 }, rows: [['frequency', 'Pitch (Hz)', '1000'], ['level', 'Loudness at 1 m (dB)', '75']] },
};
function senseForm(ed) {
  const { h, field, heading, select, numberInput } = kit, { doc } = ed, names = doc.links.map((l) => l.name), ui = viewOf(ed), all = Object.keys(SENSES).flatMap((key) => (doc[key] || []).map((c) => c.name));
  const out = [heading('connects', 'Senses'), h('p', { class: 'ps-soft' }, 'Cameras, lidars and microphones on its links. The Instruments of the same names show what they get; a camera also feeds the camera interface of an emulated board.')];
  for (const [key, kind] of Object.entries(SENSES)) for (const [n, c] of (doc[key] || []).entries()) {
    out.push(h('details', { class: 'pf-item mb-more', open: ui.sense === c.name, ontoggle: (e) => { if (e.target.open) ui.sense = c.name; else if (ui.sense === c.name) ui.sense = ''; } }, h('summary', {}, `${c.kind === 'depth' ? 'ToF camera' : kind.title}: ${c.name}`),
      field('Name', h('input', { value: c.name, onchange: (e) => { c.name = kit.free(kit.slug(e.target.value), all.filter((o) => o !== c.name)); ui.sense = c.name; redo(ed); } })),
      key === 'cameras' ? field('Sees', select([['color', 'colours'], ['depth', 'distances (ToF)']], c.kind || 'color', (v) => { c.kind = v; redo(ed); })) : key === 'sounds' ? field('Sounds as', select([['beep', 'beeps'], ['tone', 'a tone'], ['noise', 'noise']], c.kind || 'beep', (v) => { c.kind = v; ed.changed(); })) : null,
      field('On', select(names, c.link, (v) => { c.link = v; ed.changed(); })), h('p', { class: 'pf-cap' }, `Where, from the joint of ${c.link} (mm)`), triple(c, 'at', ed, ['x', 'y', 'z'], 'Place in mm'),
      kind.turns ? [h('p', { class: 'pf-cap' }, kind.turns), triple(c, 'turn', ed, ['x', 'y', 'z'], 'Turned in degrees')] : null,
      [...kind.rows, ...(c.kind === 'depth' ? kind.depth : [])].map(([k, label, usual]) => field(label, numberInput(c, k, ed, { placeholder: usual }))),
      key === 'cameras' ? h('div', { class: 'mb-seen' }, h('canvas', { class: 'mb-eye', 'data-eye': c.name, width: 160, height: 120, 'aria-label': `What ${c.name} sees in the test run` })) : null,
      h('div', { class: 'be-row' }, h('button', { title: `Remove the ${kind.title.toLowerCase()}`, onclick: () => { doc[key].splice(n, 1); redo(ed); } }, '✕ Remove'))));
  }
  out.push(h('div', { class: 'be-row' }, Object.entries(SENSES).map(([key, kind]) => h('button', { onclick: () => { const c = { name: kit.free(kind.name, all), link: (linkOf(ed) || doc.links[0]).name, at: [0, 0, 0], ...(kind.turns ? { turn: [0, 0, 0] } : {}), ...kind.made }; (doc[key] ??= []).push(c); ui.sense = c.name; redo(ed); } }, `＋ ${kind.title}`))));
  return out;
}
/** What the cameras saw in the test run, at the time that is shown. */
function showEyes(ed, time) {
  for (const canvas of ed.put('left')?.querySelectorAll('.mb-eye') || []) {
    const list = ed.result?.pictures?.[canvas.dataset.eye]; canvas.hidden = !list?.length;
    if (!list?.length) continue;
    let k = list.findIndex((p) => p.time > time + 1e-9) - 1; if (k < 0) k = list[0].time > time ? 0 : list.length - 1;
    if (canvas.shown === list[k]) continue;
    canvas.shown = list[k]; const image = new Image(); image.onload = () => { canvas.width = image.width; canvas.height = image.height; canvas.getContext('2d').drawImage(image, 0, 0); }; image.src = list[k].png;
  }
}

const STATE = { short: ['✕', 'too short'], tight: ['!', 'will crack'], rule: ['·', 'tight, but lasts'], good: ['✓', 'lasts'] }, WORST = ['short', 'tight', 'rule', 'good'];
const count = (n) => (n >= 1e8 ? 'over 100 million' : n >= 1e6 ? `${Number((n / 1e6).toPrecision(2))} million` : Math.round(Number(n.toPrecision(2))).toLocaleString('en'));
const lasts = (t) => (t >= 8760 ? `${Number((t / 8760).toPrecision(2))} years` : t >= 48 ? `${Math.round(t / 24)} days` : t >= 1 ? `${Number(t.toPrecision(2))} h` : `${Math.round(t * 60)} min`);
/** The crossings, those that are alike (the four legs) as one, the worst of them. */
function crossings(ed) {
  const alike = new Map();
  for (const c of ed.checked?.cables || []) { const key = `${c.row}/${c.over}/${c.section}`, had = alike.get(key); if (!had) alike.set(key, { ...c, key, many: 1 }); else { had.many += 1; if (WORST.indexOf(c.state) < WORST.indexOf(had.state) || (c.state === had.state && c.cycles[1] < had.cycles[1])) Object.assign(had, c); } }
  return [...alike.values()].sort((a, b) => WORST.indexOf(a.state) - WORST.indexOf(b.state) || a.cycles[1] - b.cycles[1]);
}
/** The cable at the lowest, the middle and the highest place of the joint, seen along its axis, from its first clamp. */
function bentPicture(c) {
  const lines = c.lines.map((l, k) => [l, k]).filter(([l]) => l), all = lines.flatMap(([l]) => l);
  if (!all.length) return kit.h('p', { class: 'ps-soft' }, 'Pulled tight wherever the joint is.');
  const [x0, x1] = [Math.min(...all.map((p) => p[0])), Math.max(...all.map((p) => p[0]))], [y0, y1] = [Math.min(...all.map((p) => -p[1])), Math.max(...all.map((p) => -p[1]))], size = Math.max(x1 - x0, y1 - y0, 20), pad = size * 0.09;
  return s('svg', { class: 'mb-bent', viewBox: `${x0 - pad} ${y0 - pad} ${x1 - x0 + 2 * pad} ${y1 - y0 + 2 * pad}`, role: 'img', 'aria-label': 'The cable with the joint at its lowest, in the middle and at its highest' },
    ...lines.map(([l, k]) => s('polyline', { class: `at${k}`, points: l.map((p) => `${p[0]},${-p[1]}`).join(' '), 'vector-effect': 'non-scaling-stroke' })), ...lines.map(([l, k]) => s('circle', { class: `at${k}`, cx: l.at(-1)[0], cy: -l.at(-1)[1], r: size / 45 })), s('circle', { class: 'held', cx: 0, cy: 0, r: size / 34 }));
}
function setLength(ed, c, to) {
  const place = ed.doc.leads.find((o) => o.name === c.row).path[c.section - 1], value = (ed.doc.values || []).find((v) => v.name === String(place.length || '').trim());
  if (value) value.value = to; else place.length = to;
  redo(ed);
}
function cablePanel(ed) {
  const { h } = kit, ui = viewOf(ed), box = ed.put('picture').querySelector('.mb-cables'), rows = crossings(ed);
  if (!box) return;
  const now = JSON.stringify([rows, ui.crossing]);
  if (box.dataset.now === now) return;
  box.dataset.now = now; box.hidden = !rows.length;
  if (!rows.length) return box.replaceChildren();
  const chosen = rows.find((c) => c.key === ui.crossing) || rows[0], sign = chosen.unit === 'deg' ? '°' : ' mm', [few, likely, most] = chosen.cycles;
  const facts = [['Free cable', `${chosen.length} mm${chosen.given ? '' : ' (chosen for you)'}`], ['The way needs', `${chosen.needs} mm`], ['Smallest radius', chosen.short ? 'pulled tight' : chosen.radius === null ? 'straight' : `${chosen.radius} mm, at ${chosen.at}${sign}`], ['Usual rule', `${chosen.rule} mm`],
    ['Movements it lasts', chosen.short ? 'none' : `${count(likely)}`], ['', chosen.short || few === most ? '' : `between ${count(few)} and ${count(most)}`], chosen.hours && !chosen.short ? ['At work', `${chosen.cycles[1] >= 1e8 ? 'over ' : ''}${lasts(chosen.hours[1])}${few < likely ? `, at worst ${lasts(chosen.hours[0])}` : ''}`] : null].filter((f) => f && f[1]);
  box.replaceChildren(h('div', { class: 'mb-crossings', role: 'group', 'aria-label': 'Where cables cross joints, the worst first' }, rows.map((c) => h('button', { type: 'button', class: `mb-cross ${c.state}${c === chosen ? ' sel' : ''}`, 'aria-pressed': String(c === chosen), title: c.said || 'It lasts', onclick: () => { ui.crossing = c.key; cablePanel(ed); } },
    h('i', { 'aria-label': STATE[c.state][1] }, STATE[c.state][0]), h('span', {}, `${c.row} over ${c.over}${c.many > 1 ? ` ×${c.many}` : ''}`), h('small', {}, c.short ? 'too short' : count(c.cycles[1]))))),
  h('div', { class: 'mb-crossing' }, bentPicture(chosen), h('dl', {}, facts.map(([a, b]) => [h('dt', {}, a), h('dd', {}, b)])), chosen.said ? h('p', { class: `mb-saying ${chosen.state}` }, chosen.said) : null,
    chosen.good !== chosen.length ? h('button', { type: 'button', onclick: () => setLength(ed, chosen, chosen.good) }, `Use ${chosen.good} mm`) : null,
    h('p', { class: 'ps-soft' }, 'Lines: the joint at its lowest, in the middle, at its highest. Estimate for the copper alone.')));
}

function mechanismPicture(ed) {
  const { h } = kit, ui = viewOf(ed), box = ed.put('picture');
  if (ed.machineDoc === ed.doc && box.querySelector('.mb-canvas')) { ed.machinePaint(); return; }
  ed.machineDoc = ed.doc;
  cancelAnimationFrame(ui.frame);
  const canvas = h('canvas', { class: 'pf-scene mb-canvas', tabIndex: 0, 'aria-label': 'The mechanism. Click a link to choose it, drag to look round, wheel to come nearer' });
  const camera = { ...cameraFor([600, 600, 600]) }, said = h('small', { class: 'mb-said', 'aria-live': 'polite' });
  const slide = h('input', { type: 'range', min: 0, max: 1, step: 0.001, value: 0, 'aria-label': 'Time in the test run', oninput: () => { stop(); ui.time = Number(slide.value); ed.machinePaint(); } });
  const play = h('button', { type: 'button', title: 'Play the test run', onclick: () => (ui.playing ? stop() : start()) }, '▶');
  const clock = h('small', { class: 'mb-clock' }), lacks = h('div', { class: 'mb-lacks' });
  const table = h('div', { class: 'loads-table', hidden: true }), forces = h('button', { type: 'button', hidden: true, 'aria-pressed': String(ui.forces !== false), title: 'Forces and torques at the joints, gears and ropes', onclick: () => { ui.forces = ui.forces === false; forces.setAttribute('aria-pressed', String(ui.forces)); ed.machinePaint(); } }, 'Forces');
  ed.machineLacks = () => lacks.replaceChildren(...fetchModels(ed));
  box.replaceChildren(h('div', { class: 'be-row pf-bar' }, play, slide, clock, h('button', { type: 'button', title: 'The whole of it in the picture', onclick: () => { ed.machineFit(); } }, 'Fit'), forces), h('div', { class: 'bb-stage' }, canvas, said, table), lacks, h('div', { class: 'mb-cables', hidden: true }));
  let view = null, waiting = 0, key = '', solved = null, begun = 0;
  const seconds = () => ed.result?.time.at(-1) || 0;
  function stop() { ui.playing = false; play.textContent = '▶'; play.title = 'Play the test run'; }
  function start() { if (!ed.result) return; ui.playing = true; play.textContent = '❚❚'; play.title = 'Stop'; if (ui.time > 0.995) ui.time = 0; begun = performance.now() - ui.time * seconds() * 1000; next(); }
  function next() {
    if (!ui.playing || !canvas.isConnected) return stop();
    const now = (performance.now() - begun) / 1000 / (seconds() || 1);
    ui.time = Math.min(1, now); slide.value = ui.time; draw();
    if (now >= 1) { ui.time = 0; begun = performance.now(); }                       // again from the start
    ui.frame = requestAnimationFrame(next);
  }
  const values = () => {
    const r = ed.result, out = {};
    if (!solved) return out;
    for (const j of solved.joints) { const list = r?.outputs[j.id]; if (list) { const x = ui.time * (list.length - 1), k = Math.floor(x), b = list[Math.min(k + 1, list.length - 1)]; out[j.id] = list[k] + (b - list[k]) * (x - k); } }
    return out;
  };
  function draw() {
    const body = ed.checked?.body;
    if (body) { const now = JSON.stringify(body); if (now !== key) { const first = !key; key = now; solved = solve(body); if (first) ed.machineFit(false); } }
    if (!solved) return;
    const at = frames(solved, values()), chosen = linkOf(ed), size = Math.max(1.2, camera.dist * 1.6), root = solved.joints.find((j) => j.id.endsWith('_x') && !j.rides), go = root ? values()[root.id] || 0 : 0;
    camera.target[0] += (go / 1000) - (ui.gone || 0); ui.gone = go / 1000;                // the camera goes along with what walks
    const shown = solidBodies(solved, at, I(), chosen ? (q) => (rowOf(ed, q.id) === chosen ? { color: tinted(q.color) } : null) : null), wrong = new Map((ed.checked?.cables || []).filter((c) => ['short', 'tight'].includes(c.state)).map((c) => [c.cable, c.state === 'short' ? 0.02 : 0.45]));
    shown.push(...cableBodies(canvas, solved, at, values(), I(), (name) => wrong.get(name) ?? null).bodies);
    const box = extent(solved), long = Math.max(...box.low.map((v, k) => box.high[k] - v)) / 1000, pin = (name) => { const list = ed.result?.outputs[name]; if (!list) return null; const x = ui.time * (list.length - 1), k = Math.floor(x), b = list[Math.min(k + 1, list.length - 1)]; return list[k] + (b - list[k]) * (x - k); };
    const lists = (keys) => keys.map((k) => ed.result?.outputs[k]), most = (keys) => greatest(lists(keys), (ed.result?.time.length || 1) - 1), loads = loadBodies(solved, at, I(), pin, most, long, ui.forces !== false), rows = gauges(solved);
    shown.push(...loads.bodies);
    table.hidden = !rows.length || !ed.result || ui.forces === false; forces.hidden = !rows.length;
    if (!table.hidden) loadTable(table, rows.map((g) => { const all = g.keys.map(pin); return { ...g, now: all.includes(null) ? null : Math.hypot(...all), most: most(g.keys) }; }));
    view = paint(canvas, camera, shown, { labels: loads.labels, floor: { size: size + 2 * Math.abs(ui.gone), tile: size > 6 ? 0.5 : size > 2 ? 0.2 : 0.05, y: 0 } });
    showEyes(ed, ui.time * seconds());
    clock.textContent = ed.result ? `${(ui.time * seconds()).toFixed(2)} s` : '';
    const a = ed.checked?.about;
    said.textContent = a ? `${kit.short(a.mass)} kg, ${a.links} links, ${a.freedoms} ways to move, ${a.drives} drives` : '';
  }
  ed.machinePaint = () => { if (!waiting) waiting = requestAnimationFrame(() => { waiting = 0; if (canvas.isConnected && ed.machineDoc === ed.doc) { draw(); cablePanel(ed); } }); };
  ed.machineFit = (now = true) => { if (!solved) return; const { low, high } = around(solved); Object.assign(camera, { dist: Math.max(0.15, 0.00125 * Math.hypot(...high.map((v, k) => v - low[k]))), target: high.map((v, k) => (v + low[k]) / 2000) }); ui.gone = 0; if (now) draw(); };
  /** The box round it as it stands at the start: a free body is drawn from the pins, so they count. */
  function around(q) { const rest = Object.fromEntries(q.joints.map((j) => [j.id, ed.result?.outputs[j.id]?.[0] || 0])), at = frames(q, rest), low = [1e9, 1e9, 1e9], high = [-1e9, -1e9, -1e9]; for (const o of q.solids) { const p = placed(o, at[o.rides] || at['']), r = Math.hypot(...o.dims) / 2; for (let k = 0; k < 3; k++) { low[k] = Math.min(low[k], p.at[k] - r); high[k] = Math.max(high[k], p.at[k] + r); } } return q.solids.length ? { low, high } : extent(q); }
  let from = null;
  canvas.addEventListener('mousedown', (e) => { from = [e.clientX, e.clientY]; });
  canvas.addEventListener('click', (e) => {
    if (!view || !solved || !from || Math.hypot(e.clientX - from[0], e.clientY - from[1]) > 4) return;
    const r = canvas.getBoundingClientRect(), ray = view.ray(e.clientX - r.left, e.clientY - r.top), got = hit(solved.solids, frames(solved, values()), ray.from.map((v) => v * 1000), ray.along), link = got && rowOf(ed, got.solid.id);
    if (link) { ui.sel = link.name; ed.form(() => ed.put('left')?.querySelector('.mb-link.sel')?.scrollIntoView({ block: 'nearest' })); ed.machinePaint(); }
  });
  orbit(canvas, camera, () => ed.machinePaint(), { min: 0.05, max: 40 });
  new ResizeObserver(() => ed.machinePaint()).observe(canvas);
  ed.machineRan = () => { slide.disabled = play.disabled = !ed.result; if (ui.fresh !== false) { ui.fresh = false; ed.machineFit(false); } if (!ui.playing) ed.machinePaint(); };
  ed.machinePaint(); ed.machineLacks();
}

export const mechanism = {
  title: 'Mechanism', runs: true, values: true, duration: 2, good: 'Nothing missing. On the schematic it comes with a 3-D body that follows it.',
  intro: 'What moves in space: links and joints with weight, drives and contact with the floor. Robots, gantries, tables, linkages. It is simulated by MuJoCo.',
  form: mechanismForm, picture: mechanismPicture, told: (ed) => { ed.machinePaint?.(); ed.machineLacks?.(); }, ran: (ed) => ed.machineRan?.(), close: (ed) => { if (ed.machineDoc) viewsStop(ed); },
};
function viewsStop(ed) { const ui = views.get(ed.machineDoc); if (ui) { ui.playing = false; cancelAnimationFrame(ui.frame); } ed.machineDoc = null; }

// -- system --------------------------------------------------------------------------------------------------------------------
const partOf = (m) => lab.partsById[m.part];
const titleOf = (m) => m.doc?.name || partOf(m)?.name || (m.part ? m.part.replace(/^made_/, '') : 'no part yet');
const kindOf = (m) => m.doc?.kind || partOf(m)?.made || partOf(m)?.kind || '';
const colorOf = (m) => { const k = kindOf(m); return k === 'system' ? 'var(--accent)' : DOMAIN_COLORS[{ mechanism: 'mechanical' }[k] || partOf(m)?.domain || k] || KIND_COLORS[k] || 'var(--panel2)'; };
/** What can be set on a member: the parameters of its part. */
function settable(m) {
  if (m.doc) return (m.doc.values || []).map((v) => v.name);
  const p = partOf(m);
  if (!p) return [];
  return [...new Set([...(Array.isArray(p.values) ? p.values.map((v) => v.name) : []), ...Object.keys(p.parameters || {}), ...(p.emulation ? p.inputs || [] : []), ...(p.kind === 'source' || p.kind === 'instrument' || p.kind === 'scene' ? Object.entries(p.settings || {}).filter(([, v]) => typeof v === 'number').map(([k]) => k) : [])])];
}
const portsOf = (ed, name) => ed.checked?.members?.[name]?.ports || ed.known?.[name] || [];

/** The wires that join two members best: a pattern for pins of the same name, else the one pin that fits. */
export function matches(from, to, a, b) {
  const found = [];
  for (const [out, into, x, y] of [[from, to, a, b], [to, from, b, a]]) {
    const outs = out.filter((p) => p.direction !== 'in' && !p.link).map((p) => p.name), ins = into.filter((p) => p.direction === 'in').map((p) => p.name);
    for (const end of ['', '_target', '_force', '_torque', '_speed_target']) {
      const same = outs.filter((n) => ins.includes(n + end));
      if (same.length > 1) found.push({ wire: { a: `${x}.*`, b: `${y}.*${end}` }, pins: same.length });
      else if (same.length === 1) found.push({ wire: { a: `${x}.${same[0]}`, b: `${y}.${same[0]}${end}` }, pins: 1 });
    }
    if (outs.length === 1 && ins.length === 1 && !found.length) found.push({ wire: { a: `${x}.${outs[0]}`, b: `${y}.${ins[0]}` }, pins: 1 });
  }
  if (!found.length) for (const what of ['can', 'serial']) {                     // two boards: a bus both have
    const x = from.find((p) => p.link === what), y = to.find((p) => p.link === what);
    if (x && y) { found.push({ wire: { a: `${a}.${x.name}`, b: `${b}.${y.name}` }, pins: 1, link: what }); break; }
  }
  return found.sort((p, q) => q.pins - p.pins);
}
/** Bring a wire's row into view and point it out. */
function showWire(ed, k) {
  const row = ed.put('left').querySelectorAll('.mb-wire')[k];
  if (!row) return;
  row.scrollIntoView({ block: 'center' }); row.classList.add('mb-shown'); setTimeout(() => row.classList.remove('mb-shown'), 1600);
}
function joinMembers(ed, a, b) {
  const { doc } = ed, has = (w) => doc.wires.some((q) => (q.a === w.a && q.b === w.b) || (q.a === w.b && q.b === w.a)), good = matches(portsOf(ed, a), portsOf(ed, b), a, b).filter((m) => !has(m.wire));
  if (good.length) { doc.wires.push(...good.map((m) => m.wire)); toast(good[0].link ? `${good[0].wire.a} and ${good[0].wire.b} are on one ${good[0].link === 'can' ? 'CAN bus' : 'serial line'}: choose other ports on the left` : `${good.reduce((n, m) => n + m.pins, 0)} pin${good.length === 1 && good[0].pins === 1 ? '' : 's'} of the same name joined`); } else {
    const outs = portsOf(ed, a).filter((p) => p.direction !== 'in' && !p.link), ins = portsOf(ed, b).filter((p) => p.direction === 'in');
    if (!outs.length || !ins.length) { if (portsOf(ed, b).some((p) => p.direction !== 'in' && !p.link) && portsOf(ed, a).some((p) => p.direction === 'in')) return joinMembers(ed, b, a); return toast(`Nothing of ${a} goes into ${b}`, true); }
    const fed = doc.wires.map((w) => new RegExp(`^${String(w.b).split(/\*|\{[^}]*\}/).map((c) => c.replace(/[.^$|()[\]\\+?{}]/g, '\\$&')).join('.+')}$`)), open = ins.find((p) => !fed.some((r) => r.test(`${b}.${p.name}`)));
    doc.wires.push({ a: `${a}.${outs[0].name}`, b: `${b}.${(open || ins[0]).name}` }); toast(open ? 'No pins of the same name: choose them on the left' : `Every input of ${b} is fed already: choose on the left which one this wire takes over`, !open); setTimeout(() => showWire(ed, doc.wires.length - 1), 60);
  }
  redo(ed);
}

function systemForm(ed) {
  const { h, field, heading, howMany } = kit, { doc } = ed;
  doc.members ??= []; doc.wires ??= []; doc.pins ??= [];
  const rename = (m, to) => {
    const from = m.name; to = kit.free(kit.slug(to), doc.members.filter((q) => q !== m).map((q) => q.name)); m.name = to;
    const change = (o, k) => { if (String(o[k] || '').startsWith(`${from}.`)) o[k] = to + o[k].slice(from.length); };
    for (const w of doc.wires) { change(w, 'a'); change(w, 'b'); } for (const p of doc.pins) change(p, 'to');
    if (doc.places?.[from]) { doc.places[to] = doc.places[from]; delete doc.places[from]; }
    redo(ed);
  };
  const parts = lab.parts.filter((p) => p.kind !== 'bus' && `made_${doc.id}` !== p.id);
  const choose = (value) => parts.find((p) => p.id === value || `${p.name} · ${p.category}` === value) || parts.find((p) => p.name.toLowerCase() === value.toLowerCase());
  const memberCard = (m) => {
    const can = settable(m), set = m.set ??= {};
    return h('div', { class: 'pf-item', 'data-row': 'members', 'data-member': m.name },
      h('div', { class: 'be-row pf-rowhead' }, h('input', { value: m.name, 'aria-label': 'Name of the member', onchange: (e) => rename(m, e.target.value) }), h('button', { title: 'Remove it, with its wires', 'aria-label': `Remove ${m.name}`, onclick: () => {
        const own = (t) => String(t || '').startsWith(`${m.name}.`);
        doc.members.splice(doc.members.indexOf(m), 1); doc.wires = doc.wires.filter((w) => !own(w.a) && !own(w.b)); doc.pins = doc.pins.filter((p) => !own(p.to)); redo(ed); ed.d.picture(ed);
      } }, '✕')),
      m.doc ? h('p', { class: 'ps-soft' }, `${m.doc.name}: saved as a part of its own with this system, and changed there.`)
        : field('Part', h('input', { value: partOf(m) ? `${partOf(m).name} · ${partOf(m).category}` : m.part || '', list: 'mb-parts', placeholder: 'type to search the library', onchange: (e) => { const p = choose(e.target.value.trim()); if (!p) return toast('There is no part of that name in the library', true); m.part = p.id; m.set = {}; if (/^member\d*$/.test(m.name)) return rename(m, p.nodeBase || p.name); redo(ed); } })),
      partOf(m)?.made ? h('button', { type: 'button', title: 'Look into it, or change it for every system that has it', onclick: () => document.dispatchEvent(new CustomEvent('part-made', { detail: { id: m.part.slice(5) } })) }, 'Open its editor') : null,
      howMany(m, ed),
      Object.keys(set).map((key) => h('div', { class: 'pf-value' }, h('span', { title: key }, key), '=', kit.numberInput(set, key, ed, { 'aria-label': `${m.name}: ${key}` }), h('button', { title: 'As in the part', 'aria-label': `Do not set ${key}`, onclick: () => { delete set[key]; redo(ed); } }, '✕'))),
      can.some((k) => !(k in set)) ? kit.select([['', '＋ Set a value…'], ...can.filter((k) => !(k in set))], '', (k) => { if (!k) return; const p = partOf(m), known = (m.doc?.values || (Array.isArray(p?.values) ? p.values : [])).find((v) => v.name === k)?.value ?? p?.parameters?.[k] ?? p?.settings?.[k] ?? p?.initial?.[k]; set[k] = typeof known === 'number' ? known : 0; redo(ed); }, { 'aria-label': `Set a value of ${m.name}` }) : null);
  };
  const pinList = doc.members.flatMap((m) => portsOf(ed, m.name).map((p) => ({ value: `${m.name}.${p.name}`, out: p.direction !== 'in', both: Boolean(p.link), unit: p.link ? (p.link === 'can' ? 'CAN bus' : 'serial line') : p.unit })));
  const wireRow = (w, k) => h('div', { class: 'mb-wire', 'data-row': 'wires' }, text(w, 'a', ed, { list: 'mb-outs', placeholder: 'from: motor.speed', 'aria-label': `Wire ${k + 1}: from` }), '→', text(w, 'b', ed, { list: 'mb-ins', placeholder: 'to: control.speed', 'aria-label': `Wire ${k + 1}: to` }),
    h('button', { title: 'Remove it', 'aria-label': `Remove wire ${k + 1}`, onclick: () => { doc.wires.splice(k, 1); redo(ed); } }, '✕'));
  return [heading('connects', 'Members'), doc.members.length ? null : h('p', { class: 'ps-soft' }, 'Parts of the library, or other systems: a leg, an axis, a power unit.'), doc.members.map(memberCard),
    h('button', { onclick: () => { doc.members.push({ name: kit.free('member', doc.members.map((m) => m.name)), part: '', count: '', set: {} }); redo(ed); } }, '＋ Member'),
    heading('connects', 'Wires'), h('p', { class: 'ps-soft' }, 'Drag from the dot of one box to another to join pins of the same name. By hand: motion.* to robot.*_target takes all of them; servo_{i} counts along with members of many. Boards: master.can to pump.can puts both on one CAN bus, left.usart1 to right.usart1 on one serial line.'), doc.wires.map(wireRow),
    h('button', { onclick: () => { doc.wires.push({ a: '', b: '' }); redo(ed); } }, '＋ Wire'),
    heading('connects', 'Pins'), h('p', { class: 'ps-soft' }, 'What this system shows when it is a member of a larger one.'),
    doc.pins.map((p, k) => h('div', { class: 'mb-wire', 'data-row': 'pins' }, text(p, 'name', ed, { placeholder: 'name', 'aria-label': `Pin ${k + 1}: name` }), '=', text(p, 'to', ed, { list: 'mb-all', placeholder: 'leg.hip_target', 'aria-label': `Pin ${k + 1}: is` }), h('button', { title: 'Remove it', 'aria-label': `Remove pin ${k + 1}`, onclick: () => { doc.pins.splice(k, 1); redo(ed); } }, '✕'))),
    h('button', { onclick: () => { doc.pins.push({ name: '', to: '' }); redo(ed); } }, '＋ Pin'),
    heading('behaves', 'Step'), field('At most (ms)', h('input', { type: 'number', min: 0, step: 'any', value: doc.step ? doc.step * 1000 : '', placeholder: 'any', onchange: (e) => { const v = Number(e.target.value); if (v > 0) doc.step = Number((v / 1000).toPrecision(9)); else delete doc.step; ed.changed(); } }), 'How often firmware in it has to see its sensors: 1 for a loop of 1 kHz'),
    h('datalist', { id: 'mb-parts' }, parts.map((p) => h('option', { value: `${p.name} · ${p.category}` }))),
    h('datalist', { id: 'mb-outs' }, pinList.filter((p) => p.out).map((p) => h('option', { value: p.value }, p.unit))), h('datalist', { id: 'mb-ins' }, pinList.filter((p) => !p.out || p.both).map((p) => h('option', { value: p.value }, p.unit))), h('datalist', { id: 'mb-all' }, pinList.map((p) => h('option', { value: p.value }, p.unit)))];
}

const BOX = [150, 50];
function systemPicture(ed) {
  const { h } = kit, { doc } = ed, box = ed.put('picture');
  doc.places ??= {};
  const wide = Math.max(480, box.clientWidth || 700), columns = Math.max(2, Math.floor(wide / 220));
  // from the sources to the readers, as far as the wires say it
  const level = {}, wires = [...(doc.wires || [])], feeds = wires.map((w) => [w.a?.split('.')[0], w.b?.split('.')[0]]);
  const forward = [], seen = {};                            // without the wires that close a loop (a measurement that goes back)
  const visit = (a) => { seen[a] = 1; for (const [from, to] of feeds) if (from === a) { if (seen[to] === 1) continue; forward.push([from, to]); if (!seen[to]) visit(to); } seen[a] = 2; };
  const fed = new Set(feeds.filter(([a, b]) => a !== b).map(([, b]) => b)), named = (doc.members || []).map((m) => m.name);
  for (const a of [...named.filter((x) => !fed.has(x)), ...named]) if (!seen[a]) visit(a);
  for (let pass = 0; pass < columns; pass++) for (const [a, b] of forward) if ((level[a] || 0) + 1 > (level[b] || 0)) level[b] = Math.min(columns - 1, (level[a] || 0) + 1);
  const free = (at) => !doc.members.some((m) => doc.places[m.name] && Math.abs(doc.places[m.name][0] - at[0]) < BOX[0] + 20 && Math.abs(doc.places[m.name][1] - at[1]) < BOX[1] + 20);
  for (const m of doc.members) if (!doc.places[m.name]) { const at = [100 + (level[m.name] || 0) * 215, 60]; while (!free(at)) at[1] += 95; doc.places[m.name] = at; }
  const H = Math.max(box.clientHeight || 420, ...doc.members.map((m) => doc.places[m.name][1] + 60)), W = Math.max(wide, ...doc.members.map((m) => doc.places[m.name][0] + 100));
  const svg = s('svg', { class: 'pf-net mb-system', viewBox: `0 0 ${W} ${H}`, preserveAspectRatio: 'xMidYMin meet', role: 'group', 'aria-label': 'The members; drag a box to move it, drag from its dot to another to join them' });
  const point = (e) => { const m = svg.getScreenCTM().inverse(), p = new DOMPoint(e.clientX, e.clientY).matrixTransform(m); return [p.x, p.y]; };
  let loose = null;
  const draw = () => {
    svg.replaceChildren(s('defs', {}, s('marker', { id: 'mb-tip', viewBox: '0 0 8 8', refX: 7, refY: 4, markerWidth: 7, markerHeight: 7, orient: 'auto' }, s('path', { d: 'M0,0L8,4L0,8Z', class: 'mb-tip' }))));
    const many = {};
    for (const [a, b] of feeds) if (a && b && doc.places[a] && doc.places[b]) (many[`${a}>${b}`] ||= [a, b, 0])[2]++;
    for (const [a, b, n] of Object.values(many)) {
      const [x1, y1] = doc.places[a], [x2, y2] = doc.places[b], back = many[`${b}>${a}`] ? (a < b ? -9 : 9) : 0;
      if (a === b) { svg.append(s('path', { d: `M${x1 - 30},${y1 - 25}c-6,-26 66,-26 60,0`, class: 'pf-line', 'marker-end': 'url(#mb-tip)' })); continue; }
      const right = x2 - x1 > 160 ? 1 : x1 - x2 > 160 ? -1 : 0, down = y2 > y1 ? 1 : -1;
      const p = right ? [x1 + right * 75, y1 + back] : [x1 + back, y1 + down * 25], q = right ? [x2 - right * 77, y2 + back] : [x2 + back, y2 - down * 27];
      const d = right ? `M${p}C${p[0] + right * 40},${p[1]} ${q[0] - right * 40},${q[1]} ${q}` : `M${p}L${q}`, hit = s('path', { d, class: 'mb-hit' }), says = s('title', {}), first = feeds.findIndex((f) => f[0] === a && f[1] === b);
      says.textContent = wires.filter((w, k) => feeds[k][0] === a && feeds[k][1] === b).map((w) => `${w.a} → ${w.b}`).join('\n') + '\nClick: show on the left, to change or remove it'; hit.append(says);
      hit.addEventListener('pointerdown', (e) => { e.stopPropagation(); showWire(ed, first); });
      svg.append(s('path', { d, class: 'pf-line', 'marker-end': 'url(#mb-tip)' }), hit);
      if (n > 1) { const t = s('text', { x: (p[0] + q[0]) / 2, y: (p[1] + q[1]) / 2 - 4, 'text-anchor': 'middle', class: 'mb-count' }); t.textContent = `${n} wires`; svg.append(t); }
    }
    for (const m of doc.members) {
      const [x, y] = doc.places[m.name], g = s('g', { transform: `translate(${x} ${y})`, class: 'pf-node', 'data-name': m.name }), name = s('text', { y: -4, 'text-anchor': 'middle', class: 'pf-name' }), about = s('text', { y: 13, 'text-anchor': 'middle', class: 'mb-about' }), full = titleOf(m);
      name.textContent = (m.name.length > 20 ? `${m.name.slice(0, 11)}…${m.name.slice(-8)}` : m.name) + (m.count ? ` ×${m.count}` : ''); about.textContent = full.length > 24 ? `${full.slice(0, 23)}…` : full;
      if (m.count) g.append(s('rect', { x: -BOX[0] / 2 + 5, y: -BOX[1] / 2 - 5, width: BOX[0], height: BOX[1], rx: 4, class: 'mb-box mb-behind' }));
      const dot = s('circle', { cx: BOX[0] / 2, cy: 0, r: 6, class: 'pf-grip' }), tip = s('title', {}); tip.textContent = 'Drag to another member to join them'; dot.append(tip);
      g.append(s('rect', { x: -BOX[0] / 2, y: -BOX[1] / 2, width: BOX[0], height: BOX[1], rx: 4, class: 'mb-box', style: `--c:${colorOf(m)}` }), s('rect', { x: -BOX[0] / 2, y: -BOX[1] / 2, width: 5, height: BOX[1], rx: 2, style: `fill:${colorOf(m)}` }), name, about, dot);
      g.addEventListener('pointerdown', (e) => { e.preventDefault(); const at = point(e); loose = e.target.closest('.pf-grip') ? { from: m.name, at } : { move: m.name, dx: x - at[0], dy: y - at[1] }; svg.setPointerCapture(e.pointerId); });
      svg.append(g);
    }
    if (loose?.from) { const [x, y] = doc.places[loose.from]; svg.append(s('line', { x1: x + BOX[0] / 2, y1: y, x2: loose.at[0], y2: loose.at[1], class: 'pf-loose' })); }
    if (!doc.members.length) { const e = s('text', { x: W / 2, y: 130, 'text-anchor': 'middle', class: 'pf-endname' }); e.textContent = 'Add a member on the left'; svg.append(e); }
  };
  svg.addEventListener('pointermove', (e) => { if (!loose) return; const at = point(e); if (loose.from) loose.at = at; else { doc.places[loose.move] = [Math.max(80, at[0] + loose.dx), Math.max(32, at[1] + loose.dy)]; loose.moved = true; } draw(); });
  svg.addEventListener('pointerup', (e) => {
    const was = loose; loose = null;
    if (was?.from) { const [x, y] = point(e), to = doc.members.find((m) => Math.abs(doc.places[m.name][0] - x) < BOX[0] / 2 && Math.abs(doc.places[m.name][1] - y) < BOX[1] / 2)?.name; if (to && to !== was.from) joinMembers(ed, was.from, to); }
    else if (was?.moved) ed.dirty = true; else if (was?.move) ed.put('left').querySelector(`[data-member="${was.move}"]`)?.scrollIntoView({ block: 'center' });
    draw();
  });
  draw();
  ed.systemKey = JSON.stringify([doc.members, doc.wires]);
  box.replaceChildren(h('div', { class: 'mb-sheet' }, svg));
}
function outline(tree, depth = 0) {
  const { h } = kit;
  return h('details', { class: 'mb-out', open: depth < 1 }, h('summary', {}, h('b', {}, tree.name || 'this system'), h('small', {}, ` ${tree.parts.length + tree.children.length}`)), tree.parts.map((p) => h('div', {}, p)), tree.children.map((c) => outline(c, depth + 1)));
}
export const system = {
  title: 'System', values: true, good: 'Nothing missing. All of it goes to the schematic at once, a group for each subsystem.',
  intro: 'A machine from parts of the library and from other systems: name it once, use it many times, wire it by patterns. A robot is a system of legs, each leg a system of joints.',
  form: systemForm, picture: systemPicture,
  told: (ed) => { if (ed.checked?.members) ed.known = Object.fromEntries(Object.entries(ed.checked.members).map(([n, m]) => [n, m.ports])); if (ed.systemKey !== JSON.stringify([ed.doc.members, ed.doc.wires])) systemPicture(ed); if (ed.checked?.members && ed.toldFor !== ed.checked.about.parts + ed.doc.id) { ed.toldFor = ed.checked.about.parts + ed.doc.id; if (!ed.put('left').contains(document.activeElement)) ed.form(); } },
  extra: (ed) => { const { h, heading } = kit, a = ed.checked?.about; return !a ? [] : [heading('what', 'What it becomes'), h('p', {}, `${a.parts} part${a.parts === 1 ? '' : 's'}, ${a.wires} connection${a.wires === 1 ? '' : 's'}${a.subsystems ? `, ${a.subsystems} subsystem${a.subsystems === 1 ? '' : 's'}` : ''}`),
    a.boards ? h('p', {}, `${a.boards} processor${a.boards === 1 ? '' : 's'} with firmware, each emulated in a Renode of its own: that is slower than real time.`) : null, a.step ? h('p', { class: 'ps-soft' }, `Its programs need a step of ${kit.short(a.step * 1000)} ms or less: the project gets it.`) : null, ...(ed.checked.notes || []).map((n) => h('p', { class: 'ps-soft' }, n)), outline(ed.checked.tree)]; },
};
