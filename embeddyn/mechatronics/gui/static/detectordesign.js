// embeddyn Lab: the X-ray detector designer of Add component. Modules of Detection Technology side by side; the server works the design out
// (imaging/detectors.py) and this shows where they stand, what they need, what would not work, and a picture of the object.
import { api, toast } from './store.js';

const h = (tag, attrs = {}, ...children) => {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) if (v === undefined || v === null || v === false) continue; else if (k.startsWith('on')) e.addEventListener(k.slice(2), v); else if (k === 'class') e.className = v; else if (k in e) e[k] = v; else e.setAttribute(k, v);
  e.append(...children.flat(Infinity).filter((c) => c !== null && c !== undefined && c !== false));
  return e;
};
const svg = (tag, attrs = {}, ...children) => { const e = document.createElementNS('http://www.w3.org/2000/svg', tag); for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v); e.append(...children); return e; };
const field = (label, input, hint) => h('label', { class: 'be-field', title: hint }, h('span', {}, label), input);
const ORIGINS = { page: ['maker', 'Stated on the maker\'s page'], follows: ['follows', 'Follows from the other numbers'], chosen: ['chosen', 'The maker\'s page does not state it: embeddyn chose a usual value'], given: ['yours', 'You filled it in'], design: ['set', 'Set in this design'] };
let known = null;
const modules = () => (known ??= api('detector/modules', {}).catch((error) => { known = null; throw error; }));

class Designer {
  constructor(doc, info, ed) {
    Object.assign(this, { doc, info, ed, order: 0, timer: 0, angle: 0 });
    this.plan = h('div', { class: 'xd-plan' });
    this.image = h('img', { class: 'xd-image', alt: 'What the detector sees' });
    this.note = h('small', { class: 'pf-state' });
    this.facts = h('table', { class: 'xd-facts' });
    this.checks = h('ul', { class: 'xd-checks', 'aria-live': 'polite' });
    this.turn = h('input', { type: 'range', min: 0, max: 360, step: 5, value: 0, 'aria-label': 'Turned by', oninput: (e) => { this.angle = Number(e.target.value); this.look(); } });
    this.turning = h('label', {}, 'Turn ', this.turn);
    this.box = h('div', { class: 'xd-view' }, h('section', { class: 'rfd-plot' }, h('header', {}, h('b', {}, 'Where the modules stand')), this.plan), h('section', { class: 'rfd-plot' }, h('header', {}, h('b', {}, 'What it sees'), this.turning, this.note), this.image),
      h('section', { class: 'rfd-plot' }, h('header', {}, h('b', {}, 'Would it work?')), this.checks), h('section', { class: 'rfd-plot' }, h('header', {}, h('b', {}, 'Numbers')), this.facts));
  }
  /** A name and a text that nobody changed follow the module. */
  rename(next) {
    if (this.info.modules.some((x) => this.doc.description === `${x.group}. ${x.text}`)) this.doc.description = `${next.group}. ${next.text}`;
    if (/^Detector of (\d+ x )?/.test(this.doc.name) && this.info.modules.some((x) => this.doc.name.endsWith(x.name))) this.ed.named(`Detector of ${next.start.across > 1 ? `${next.start.across} x ` : ''}${next.name}`);
  }
  get d() { return this.doc.detector; }
  get module() { return this.info.modules.find((m) => m.id === this.d.module); }
  changed() { this.ed.changed(); this.look(); }
  look() { clearTimeout(this.timer); this.timer = setTimeout(() => this.ask(), 250); }
  async ask() {
    const mine = ++this.order;
    this.note.textContent = 'calculating…';
    let r;
    try { r = await api('detector/look', { detector: this.d, angle: this.angle }); } catch (error) { r = { wrong: error.message }; }
    if (mine !== this.order) return;
    this.note.textContent = '';
    this.show(r);
  }
  show(r) {
    this.turning.hidden = r.kind === 'line';
    if (r.wrong) { this.checks.replaceChildren(h('li', { class: 'wrong' }, r.wrong)); this.plan.replaceChildren(); this.facts.replaceChildren(); this.image.hidden = true; return; }
    const bad = r.checks.filter((c) => c.level === 'wrong').length;
    this.checks.replaceChildren(...(bad ? [] : [h('li', { class: 'good' }, 'Nothing speaks against it.')]), ...r.checks.map((c) => h('li', { class: c.level }, c.text)));
    this.facts.replaceChildren(h('tbody', {}, r.facts.map((f) => h('tr', {}, h('th', { scope: 'row' }, f.name), h('td', {}, f.value), h('td', {}, h('small', { class: `xd-from ${f.origin}`, title: ORIGINS[f.origin][1] }, ORIGINS[f.origin][0]))))));
    this.image.hidden = !r.picture;
    if (r.picture) { this.image.src = r.picture; this.image.classList.toggle('strip', r.kind === 'tile'); }
    this.draw(r);
  }
  /** From the side of the table or belt: focal spot, fan, object, modules, all to scale. */
  draw(r) {
    const xs = r.modules.flatMap((m) => [m[0], m[2]]), low = Math.max(...r.modules.flatMap((m) => [m[1], m[3]])), wide = Math.max(r.object / 2, ...xs.map(Math.abs)) * 1.08, top = -low * 0.06, high = low * 1.1;
    const line = low / 260, first = r.modules[0], last = r.modules[r.modules.length - 1];
    const drawing = svg('svg', { viewBox: `${-wide} ${top} ${2 * wide} ${high}`, role: 'img', 'aria-label': `${r.modules.length} modules, ${r.fan.toFixed(1)} degrees of fan` },
      svg('path', { class: 'fan', d: `M0 0L${first[0]} ${first[1]}L${last[2]} ${last[3]}Z` }),
      r.kind === 'tile' ? svg('circle', { class: 'field', cx: 0, cy: r.design.object, r: r.field / 2, 'stroke-width': line }) : svg('path', { class: 'field', d: `M${-r.field / 2} ${r.design.object}H${r.field / 2}`, 'stroke-width': line }),
      r.kind === 'tile' ? svg('circle', { class: 'object', cx: 0, cy: r.design.object, r: r.object / 2, 'stroke-width': line })
        : svg('rect', { class: 'object', x: r.outline[0], y: r.design.object - r.outline[2], width: r.outline[1] - r.outline[0], height: r.outline[2] - r.outline[3], 'stroke-width': line }), svg('circle', { class: 'spot', cx: 0, cy: 0, r: low / 90 }),
      ...r.modules.map((m, n) => svg('path', { class: n % 2 ? 'module odd' : 'module', d: `M${m[0]} ${m[1]}L${m[2]} ${m[3]}`, 'stroke-width': low / 60 }, svg('title', {}, `Module ${n + 1}`))));
    this.plan.replaceChildren(drawing, h('p', { class: 'ps-soft' }, h('i', { class: 'xd-key spot' }), 'focal spot ', h('i', { class: 'xd-key object' }), 'object ', h('i', { class: 'xd-key field' }), 'seen whole ', h('i', { class: 'xd-key module' }), 'modules'));
  }
  form() {
    const { d, info } = this, m = this.module, number = (o, key, more = {}) => h('input', { type: 'number', step: 'any', min: 0, value: o[key] ?? '', oninput: (e) => { o[key] = e.target.value === '' ? '' : Number(e.target.value); this.changed(); }, ...more });
    const groups = [...new Set(info.modules.map((x) => x.group))];
    const module = h('select', { 'aria-label': 'Module', onchange: (e) => { const next = info.modules.find((x) => x.id === e.target.value); for (const k of Object.keys(d)) delete d[k]; Object.assign(d, structuredClone(next.start)); this.rename(next); this.ed.form(); this.changed(); } },
      groups.map((g) => h('optgroup', { label: g }, info.modules.filter((x) => x.group === g).map((x) => h('option', { value: x.id, selected: x.id === d.module }, x.name + (x.lacks ? ' (needs its data sheet)' : ''))))));
    const choice = (key, values, unit) => h('select', { onchange: (e) => { d[key] = Number(e.target.value); if (key === 'pitch' && m.range) { const [low, high] = this.reach(); d.length = Math.max(low, Math.min(high, d.length)); this.ed.form(); } this.changed(); } }, values.map((v) => h('option', { value: v, selected: Number(d[key]) === v }, `${v} ${unit}`)));
    const out = [field('Module', module), h('p', { class: 'ps-soft' }, `${m.text} `, h('a', { href: m.url, target: '_blank', rel: 'noopener' }, 'The maker\'s page'), ` (read ${info.read})`)];
    if (m.lacks) {
      d.given ??= {};
      out.push(h('h3', { 'data-seg': 'what', 'data-seg-own': '1' }, 'From its data sheet'), h('p', { class: 'ps-soft' }, 'The page does not state these. Fill them in, or choose a module without this note.'), ...m.lacks.map((k) => field(info.lacks[k], number(d.given, k))));
    }
    if (m.pitches && !(m.lacks || []).includes('pitch_across')) out.push(field('Pixels', choice('pitch', m.pitches, 'mm')));
    if (m.lengths && !(m.lacks || []).includes('length')) out.push(field('Length', choice('length', m.lengths, 'mm')));
    else if (m.range) { const [low, high] = this.reach(); out.push(field(`Length (mm, ${low} to ${high})`, number(d, 'length', { min: low, max: high }))); }
    out.push(h('h3', { 'data-seg': 'looks', 'data-seg-own': '1' }, 'How they stand'), m.kind === 'panel' ? null : field('Modules side by side', number(d, 'across', { step: 1, min: 1, max: 120 })), m.kind === 'tile' ? field('Modules along the table', number(d, 'along', { step: 1, min: 1, max: 16 }), 'More of them see more of the table at once') : null,
      field('Focal spot to detector (mm)', number(d, 'distance')), field('Focal spot to object (mm)', number(d, 'object'), 'To its middle; the nearer, the larger it is on the detector'),
      h('h3', { 'data-seg': 'behaves', 'data-seg-own': '1' }, 'How it is used'), field('Object', h('select', { onchange: (e) => { d.body = e.target.value; this.changed(); } }, info.objects.map((o) => h('option', { value: o.id, selected: o.id === d.body }, o.name)))),
      field('Voltage (kV)', number(d, 'kv')), field('Current (mA)', number(d, 'ma')), m.kind === 'line' ? field('Belt (m/s)', number(d, 'belt')) : field('One reading (µs)', number(d, 'time')), field('Focal spot (mm)', number(d, 'spot')), field('Filter (mm aluminium)', number(d, 'filter')));
    return out;
  }
  reach() { const r = this.module.range; return Array.isArray(r) ? r : r[String(this.d.pitch)]; }
}

export const detectorKind = {
  title: 'X-ray detector', good: 'Nothing missing. It can go on the schematic.',
  intro: 'Choose what it should be made of: tiles for a CT, a line camera for a belt, or a flat panel. The number of modules and the distances can be changed. More modules are in the list of the form; those need numbers from their data sheets.',
  close: (ed) => { clearTimeout(ed.designer?.timer); ed.designer = null; },
  form: (ed) => (ed.designer ? ed.designer.form() : [h('p', { class: 'ps-soft' }, 'Reading the modules…')]),
  picture: (ed) => {
    const { doc } = ed, host = ed.put('picture');
    modules().then((info) => {
      if (ed.doc !== doc) return;
      const design = ed.designer = new Designer(doc, info, ed);
      host.replaceChildren(design.box); ed.form(); design.look();
    }).catch((error) => toast(error.message, true));
  },
};
