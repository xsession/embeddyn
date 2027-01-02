// embeddyn Lab: what the Laser workspace (laser.js) is built of: small page helpers, fields, and its larger dialogs.
import { askSure, askText } from './browse.js';
import { outline, shift } from './lasergeo.js';
import { api, toast } from './store.js';

export const $ = (id) => document.getElementById(id);
export function h(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) if (k.startsWith('on')) node[k] = v; else if (v !== undefined && v !== null && v !== false) node.setAttribute(k, v === true ? '' : v);
  node.append(...children.flat(Infinity).filter((c) => c !== null && c !== undefined && c !== false)); return node;
}
const plainError = (text) => new Error(String(text).replace(/^\w+Error: /, ''));
export const ask = (body) => api('laser', body).catch((e) => { throw plainError(e.message); });
/** What is not JSON on one of its sides: a file goes as it is (the answer is JSON), a question as JSON (the answer is bytes). */
export async function askRaw(path, body, file = false) {
  let r; try { r = await fetch(`/api/laser/${path}`, { method: 'POST', headers: { 'Content-Type': file ? 'application/octet-stream' : 'application/json' }, body: file ? body : JSON.stringify(body) }); }
  catch { document.dispatchEvent(new CustomEvent('lab-gone')); throw new Error('The Lab does not answer: its program was closed or has stopped'); }
  if (!r.ok) throw plainError((await r.json().catch(() => ({}))).error || r.statusText); return file ? r.json() : r.arrayBuffer();
}
export const trying = (work) => async (...a) => { try { return await work(...a); } catch (error) { toast(error.message, true); return undefined; } };
export const n3 = (v) => (Number.isFinite(Number(v)) ? String(+Number(v).toFixed(3)) : '—');
export const lasts = (t) => (t = t < 59.5 ? t : t < 3599.5 ? Math.round(t) : Math.round(t / 60) * 60, !Number.isFinite(t) ? '—' : t < 60 ? `${t < 10 ? t.toFixed(1) : Math.round(t)} s` : t < 3600 ? `${Math.floor(t / 60)} min ${Math.round(t % 60)} s` : `${Math.floor(t / 3600)} h ${Math.round(t % 3600 / 60)} min`);
export function save(data, name, type) { const link = h('a', { href: URL.createObjectURL(new Blob([data], { type })), download: name }); link.click(); setTimeout(() => URL.revokeObjectURL(link.href), 10000); }

// -- fields ---------------------------------------------------------------------------------------------------------------------------------
export function field(label, hint, { value = '', unit = '', f = '', whole = false, low = 0, high = null, put }) {
  const box = h('input', { type: 'text', inputmode: 'decimal', value: value === '' ? '' : n3(value), 'data-f': f, autocomplete: 'off' });
  box.onchange = () => {
    const text = box.value.trim().replace(',', '.'); let v = text === '' ? undefined : sum(text);
    if (Number.isNaN(v) || v !== undefined && (v < low || high !== null && v > high)) { toast(`${label}: ${Number.isNaN(v) ? 'a number, please' : `from ${low}${high !== null ? ` to ${high}` : ' up'}`}`, true); box.value = value === '' ? '' : n3(value); return; }
    if (v !== undefined && whole) v = Math.round(v); put(v); };
  box.onkeydown = (e) => { if (e.key === 'Enter') box.blur(); };
  return h('label', { class: 'hl-field', title: hint }, h('span', {}, label), box, h('i', {}, unit));
}
/** A number, or a small sum such as 120/3+2. */
function sum(text) { if (!/^[-+*/().\d\s]+$/.test(text)) return NaN; let i = 0; const t = text.replace(/\s/g, ''); const one = () => { if (t[i] === '-') { i++; return -one(); } if (t[i] === '+') { i++; return one(); } if (t[i] === '(') { i++; const v = all(); if (t[i++] !== ')') return NaN; return v; } const m = /^\d*\.?\d+|^\d+\.?/.exec(t.slice(i)); if (!m) return NaN; i += m[0].length; return Number(m[0]); }, part = () => { let v = one(); while (t[i] === '*' || t[i] === '/') v = t[i++] === '*' ? v * one() : v / one(); return v; }, all = () => { let v = part(); while (t[i] === '+' || t[i] === '-') v = t[i++] === '+' ? v + part() : v - part(); return v; }; const v = all(); return i === t.length && Number.isFinite(v) ? v : NaN; }
export function choice(label, hint, value, list, put, f = '') { const box = h('select', { 'data-f': f, onchange: () => put(box.value) }, list.map(([v, t]) => h('option', { value: v, selected: String(v) === String(value) }, t))); return h('label', { class: 'hl-field', title: hint }, h('span', {}, label), box, h('i')); }
export function tick(label, hint, on, put, f = '') { const box = h('input', { type: 'checkbox', checked: !!on, 'data-f': f, onchange: () => put(box.checked) }); return h('label', { class: 'hl-tick', title: hint }, box, label); }

let fonts = null, asked = null;
export function fontsOf(then) { if (!asked) asked = ask({ do: 'fonts' }).then((r) => { fonts = r.fonts; }).catch((e) => { asked = null; toast(e.message, true); }); if (!fonts && then) asked.then(() => fonts && then()); return fonts || ['Single line']; }

/** Drawings for undoing. Shapes are never changed but replaced, so a copy of the list is enough; pictures stay where they are. */
const keys = new Map();
export const pool = {
  pack: (doc) => ({ ...doc, shapes: doc.shapes.map((s) => (s.picture ? { ...s, picture: { ...s.picture, how: { ...s.picture.how } } } : s)), layers: structuredClone(doc.layers), machine: structuredClone(doc.machine), sheet: { ...doc.sheet } }),
  unpack: (kept) => kept, plain: (doc) => doc,
  key: (data) => { if (!keys.has(data)) keys.set(data, `p${keys.size}`); return keys.get(data); },
};

// -- windows --------------------------------------------------------------------------------------------------------------------------------
/** A window over the page. `build(close)` gives its content; resolves with what close() got, null on Cancel and Esc. */
export function windowOf(title, build, wide = false) {
  return new Promise((resolve) => {
    const before = document.activeElement, close = (value = null) => { if (!over.isConnected) return; over.remove(); document.removeEventListener('keydown', key, true); before?.focus?.(); resolve(value); };
    const key = (e) => { if (e.key === 'Escape' && [...document.querySelectorAll('.picker')].pop() === over) { e.preventDefault(); e.stopPropagation(); close(); } };
    const over = h('div', { class: 'picker', onmousedown: (e) => { if (e.target === over) close(); } }, h('div', { class: `picker-box ls-window${wide ? ' wide' : ''}`, role: 'dialog', 'aria-label': title }, h('div', { class: 'picker-head' }, h('span', {}, title), h('button', { type: 'button', title: 'Close (Esc)', onclick: () => close() }, '✕')), build(close)));
    document.body.append(over); document.addEventListener('keydown', key, true); over.querySelector('input, select, button.primary')?.focus();
  });
}
const COLOURS = { cut: '#e02b2b', score: '#1f5fe0', engrave: '#1a1a1a' };
let lastKind = 'box'; const lastAnswers = {};
/** The ready things, with a live picture of their parts. */
export function extraWindow(known, fontList) {
  return windowOf('Ready things', (close) => {
    const list = h('nav', { class: 'ls-kinds', 'aria-label': 'Ready things' }), form = h('div', { class: 'ls-asks' }), canvas = h('canvas', { class: 'ls-parts', 'aria-label': 'Its parts' }), said = h('p', { class: 'hl-note', role: 'status' }), put = h('button', { type: 'button', class: 'primary', disabled: true, onclick: () => close(made) }, 'Put into the drawing'); let made = null, turn = 0, wait = 0;
    const groups = [...new Set(Object.values(known.extras).map((k) => k.group))];
    const work = async () => { const mine = ++turn; try { const r = await ask({ do: 'extra', kind: lastKind, answers: lastAnswers[lastKind] }); if (mine !== turn) return; made = r; put.disabled = false; const b = show(r.parts); said.className = 'hl-note'; said.textContent = `${r.parts.length} part${r.parts.length > 1 ? 's' : ''}, together ${n3(b[0])} × ${n3(b[1])} mm. Red is cut, blue scored, black engraved.`; } catch (e) { if (mine !== turn) return; made = null; put.disabled = true; said.className = 'hl-warn'; said.textContent = e.message; } };
    const later = () => { clearTimeout(wait); wait = setTimeout(work, 200); };
    const show = (parts) => {
      let a = Infinity, b = Infinity, c = -Infinity, d = -Infinity; for (const p of parts) for (const paths of Object.values(p)) for (const q of paths) for (const n of q.nodes) { a = Math.min(a, n[0]); c = Math.max(c, n[0]); b = Math.min(b, n[1]); d = Math.max(d, n[1]); }
      const dpr = devicePixelRatio || 1, w = canvas.clientWidth, t = canvas.clientHeight, k = Math.min((w - 24) / (c - a || 1), (t - 24) / (d - b || 1)), ctx = canvas.getContext('2d'); canvas.width = w * dpr; canvas.height = t * dpr; ctx.setTransform(k * dpr, 0, 0, -k * dpr, (w / 2 - (a + c) / 2 * k) * dpr, (t / 2 + (b + d) / 2 * k) * dpr); ctx.lineWidth = 1.2 / k;
      for (const p of parts) for (const [kind, paths] of Object.entries(p)) { const path = outline({ m: shift(0, 0), paths }); ctx.strokeStyle = ctx.fillStyle = COLOURS[kind]; if (kind === 'engrave') ctx.fill(path, 'evenodd'); else ctx.stroke(path); } return [c - a, d - b]; };
    const fields = () => { const kind = known.extras[lastKind], held = (lastAnswers[lastKind] ||= {}), set = (k) => (v) => { if (v === undefined) delete held[k]; else held[k] = v; later(); };
      form.replaceChildren(h('h2', {}, kind.title), h('p', { class: 'hl-note' }, kind.about), ...kind.asks.map((q) => { const v = held[q.name] ?? q.value;
        if (q.name === 'font') return choice(q.label, '', v, (fontList.includes(v) ? fontList : [v, ...fontList]).map((f) => [f, f]), set(q.name)); if (q.choices) return choice(q.label, '', v, q.choices.map((c) => [c, c]), set(q.name)); if (typeof q.value === 'boolean') return tick(q.label, '', v, set(q.name));
        if (typeof q.value === 'string') { const box = h('input', { value: v, oninput: () => set(q.name)(box.value) }); return h('label', { class: 'hl-field' }, h('span', {}, q.label), box, h('i')); } return field(q.label, '', { value: v, unit: q.unit, low: q.low ?? -1e9, high: q.high ?? null, whole: !q.unit && Number.isInteger(q.value) && q.high >= 2, put: set(q.name) }); })); };
    const names = () => list.replaceChildren(...groups.flatMap((g) => [h('h3', {}, g), ...Object.entries(known.extras).filter(([, k]) => k.group === g).map(([id, k]) => h('button', { type: 'button', class: 'hl-row', 'aria-current': id === lastKind ? 'true' : null, onclick: () => { lastKind = id; names(); fields(); work(); } }, h('span', {}, k.title)))]));
    names(); fields(); setTimeout(work); return h('div', { class: 'ls-extra' }, list, form, h('div', { class: 'ls-show' }, canvas, said, h('div', { class: 'picker-foot' }, h('button', { type: 'button', onclick: () => close() }, 'Cancel'), put)));
  }, true);
}
/** Settings that were found for materials. Gives the steps to use. */
export function libraryWindow(known, layer) {
  return windowOf('Materials', (close) => {
    const body = h('div', { class: 'ls-pad' }); let words = '';
    const says = (q) => q.steps.map((t) => `${{ line: 'line', fill: 'fill', offset: 'offset fill', picture: 'picture' }[t.mode]} ${n3(t.speed)} mm/s, ${n3(t.power)} %${t.passes > 1 ? `, ${t.passes} ×` : ''}`).join('; ');
    const draw = () => { const rows = known.library.filter((q) => `${q.material} ${q.name} ${q.thickness}`.toLowerCase().includes(words.toLowerCase()));
      body.replaceChildren(h('p', { class: 'hl-note' }, 'What works depends on your laser, its lens and the material. So this list begins empty: burn a test card, then keep here what looked best.'),
        known.library.length > 6 ? h('input', { type: 'search', placeholder: 'Look for a material', value: words, oninput: (e) => { words = e.target.value; draw(); body.querySelector('input').focus(); } }) : '',
        rows.length ? h('table', { class: 'hl-table hl-result' }, h('tbody', {}, rows.map((q) => h('tr', {}, h('td', {}, h('b', {}, q.material), q.thickness ? ` ${n3(q.thickness)} mm` : ''), h('td', {}, q.name), h('td', {}, says(q)), h('td', { class: 'num' }, h('button', { type: 'button', class: 'primary', onclick: () => close(q.steps) }, `Use for “${layer.name}”`), ' ', h('button', { type: 'button', 'aria-label': `Delete ${q.material} ${q.name}`, onclick: trying(async () => { if (!await askSure(`Delete ${q.material} ${q.name} from the list?`, { ok: 'Delete' })) return; known.library = (await ask({ do: 'library', gone: q.id })).library; draw(); }) }, '✕')))))) : '',
        h('div', { class: 'btn-row' }, h('button', { type: 'button', onclick: trying(async () => { const text = await askText({ title: `Keep the settings of “${layer.name}”`, label: 'Material, its thickness in mm, and for what (as in: Plywood birch, 3, cut)', value: '', ok: 'Keep' }); if (!text) return; const [material, thick, ...name] = text.split(',').map((t) => t.trim()); known.library = (await ask({ do: 'library', entry: { material, thickness: Number(thick) || 0, name: name.join(', ') || (Number(thick) >= 0 ? layer.name : thick), steps: layer.steps } })).library; draw(); }) }, `Keep the settings of “${layer.name}”…`))); };
    draw(); return body;
  }, true);
}
/** A card of test fields, or the one that finds the cut width. */
export function cardWindow(known, step, machine) {
  return windowOf('Test card', (close) => {
    const box = h('div', { class: 'ls-pad ls-asks' }), a = { mode: step.mode === 'line' ? 'line' : 'fill', across: 'speed', columns: 8, x0: 50, x1: 400, up: 'power', rows: 8, y0: 10, y1: 80, size: 8, gap: 2 }; let kind = 'card';
    const usual = { speed: () => (a.mode === 'line' ? [5, 40] : [50, 400]), power: () => [10, 80], interval: () => [0.05, 0.25], passes: () => [1, 5] }, number = (key, label, unit = '', more = {}) => field(label, '', { value: a[key], unit, low: 0.001, ...more, put: (v) => { if (v !== undefined) a[key] = v; } }), names = Object.entries(known.asks).map(([k, [t]]) => [k, t]), unit = (k) => known.asks[k][1]; let marks = { speed: 60, power: 20 };
    const range = (k, lo, hi) => { [a[lo], a[hi]] = usual[k](); }; range('speed', 'x0', 'x1');
    const draw = () => box.replaceChildren(choice('Find', '', kind, [['card', 'the best settings'], ['kerf', 'the cut width']], (v) => { kind = v; draw(); }),
      ...(kind === 'card' ? [choice('Fields are', '', a.mode, [['fill', 'filled'], ['line', 'cut or scored along their edge']], (v) => { a.mode = v; range(a.across, 'x0', 'x1'); range(a.up, 'y0', 'y1'); draw(); }), h('h4', {}, 'From left to right'), choice('Changes', '', a.across, names, (v) => { if (v === a.up) { a.up = a.across; range(a.up, 'y0', 'y1'); } a.across = v; range(v, 'x0', 'x1'); draw(); }), number('columns', 'Columns', '', { whole: true, low: 1, high: 20 }), number('x0', 'From', unit(a.across)), number('x1', 'To', unit(a.across)),
        h('h4', {}, 'From front to rear'), choice('Changes', '', a.up, names, (v) => { if (v === a.across) { a.across = a.up; range(a.across, 'x0', 'x1'); } a.up = v; range(v, 'y0', 'y1'); draw(); }), number('rows', 'Rows', '', { whole: true, low: 1, high: 20 }), number('y0', 'From', unit(a.up)), number('y1', 'To', unit(a.up)), h('h4', {}, 'Its form'), number('size', 'Size of a field', 'mm', { low: 1, high: 100 }), number('gap', 'Gap', 'mm', { low: 0.5, high: 50 }),
        h('h4', {}, 'The figures are written with'), field('Speed', '', { value: marks.speed, unit: 'mm/s', low: 0.1, put: (v) => { marks.speed = v; } }), field('Power', '', { value: marks.power, unit: '%', high: 100, put: (v) => { marks.power = v; } }), h('p', { class: 'hl-note' }, 'All else is as in the layer that is chosen now.')]
        : [h('p', { class: 'hl-note' }, `Ten squares of 10 mm in a frame, cut with the settings of the chosen layer (${n3(step.speed)} mm/s, ${n3(step.power)} %). Push them together to one side and measure the free room. Divided by 11, that is the cut width.`)]),
      h('div', { class: 'picker-foot' }, h('button', { type: 'button', onclick: () => close() }, 'Cancel'), h('button', { type: 'button', class: 'primary', onclick: trying(async () => { const own = { ...step }; delete own.mode; close((await ask({ do: 'card', kind, answers: kind === 'kerf' ? { step: own, machine } : { ...a, step: own, label: marks, machine } })).design); }) }, 'Make the card')));
    draw(); return box;
  });
}
