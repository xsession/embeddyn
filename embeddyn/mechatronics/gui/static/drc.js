// embeddyn Lab: the design rule check (embeddyn/mechatronics/drc): the DRC page of the dock with what was found, the rule
// editor and the placement of boards and bodies in their enclosure. Settings live in the project (metadata.drc and
// metadata.physical), so they are saved, undone and shared with it.
import * as scope from './systree.js';
import { api, emit, markDirty, on, showModal, state, toast, windowView } from './store.js';
import { askFields, askSure, askText } from './browse.js';
import { open as openMenu } from './contextmenu.js';

const $ = (id) => document.getElementById(id);
const h = (tag, attrs = {}, ...children) => {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k.startsWith('on')) node.addEventListener(k.slice(2), v);
    else if (v === true) node.setAttribute(k, '');
    else if (v !== undefined && v !== null && v !== false) node.setAttribute(k, v);
  }
  node.append(...children.flat().filter((c) => c !== null && c !== undefined && c !== false));
  return node;
};
const svg = (tag, attrs = {}, ...children) => {
  const node = document.createElementNS('http://www.w3.org/2000/svg', tag);
  for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
  node.append(...children);
  return node;
};
/** Draw a dialog afresh under somebody who tabs through it: the field they are in stays theirs, with what they typed. */
function redraw(body, ...children) {
  const fields = () => [...body.querySelectorAll('input, select')], was = fields(), at = was.indexOf(document.activeElement), old = was[at];
  const typed = old?.tagName === 'INPUT' && old.type !== 'checkbox' && old.value !== old.defaultValue ? old.value : null;
  body.replaceChildren(...children);
  const now = fields();
  if (!old || now.length !== was.length || now[at].tagName !== old.tagName) return;     // fields came or went: another place
  now[at].focus();
  if (typed !== null) now[at].value = typed;
}
const LEVELS = ['error', 'warning', 'info'];
const shown = { error: true, warning: true, info: true, waived: false }, look = { text: '', nodes: null };
let result = null, busy = 0, timer = 0, stale = false, problem = '';
const autoOn = () => localStorage.getItem('lab.drc.auto') !== 'off';

/** The project's own settings; `change` gets them to edit, and the change is one step of undo. */
function edit(key, change) {
  const metadata = ((state.graph.extra ??= {}).metadata ??= {});
  const next = structuredClone(metadata[key] || {});
  change(next);
  for (const [k, v] of Object.entries(next)) if (v === undefined || v === null || (typeof v === 'object' && !Object.keys(v).length)) delete next[k];
  if (Object.keys(next).length) metadata[key] = next; else delete metadata[key];
  markDirty();
}

// -- running ----------------------------------------------------------------------------------------------------------
export async function check(quiet = false) {
  if (!state.graph) return null;
  clearTimeout(timer);
  const mine = ++busy;
  try {
    const answer = await api('drc', { graph: state.graph });
    if (mine !== busy) return null;                    // the project went on meanwhile: a newer check is under way
    take(answer);
    if (!quiet) toast(answer.counts.error ? `${answer.counts.error} design rule error${answer.counts.error > 1 ? 's' : ''}` : `No design rule errors${answer.counts.warning ? `, ${answer.counts.warning} warnings` : ''}`, !!answer.counts.error);
    return answer;
  } catch (error) {
    if (mine !== busy) return null;
    result = null; problem = error.message;             // never leave an old result looking like a new one
    state.drc = null;
    emit('drc-marks');
    render();
    if (!quiet) toast(error.message, true);
    return null;
  }
}

function take(answer) {
  result = answer; stale = false; problem = '';
  const nodes = {}, wires = {};
  for (const f of answer.findings) {
    if (f.waived !== undefined || f.severity === 'info') continue;
    const both = f.rule.startsWith('assembly.') ? [f.part, f.other].filter((id) => state.graph.nodes.some((n) => n.id === id)) : [];
    for (const id of new Set([f.node, ...both].filter(Boolean))) {
      const n = (nodes[id] ??= { count: 0, severity: f.severity, texts: [] });
      n.count++; n.texts.push(f.text);
      if (f.severity === 'error') n.severity = 'error';
    }
    if (f.wire && wires[f.wire] !== 'error') wires[f.wire] = f.severity;
  }
  state.drc = { nodes, wires };
  emit('drc-marks');                                    // the drawing only: an inspector field somebody types in stays
  render();
}

/** Before a run, when the settings ask for it. True: go on. */
export async function gate() {
  const answer = await api('drc', { graph: state.graph, gate: true });
  if (answer.before_run === 'off') return true;
  busy++;
  take(answer);
  if (!answer.counts.error) return true;
  emit('show-dock', 'drc');
  const what = `${answer.counts.error} design rule error${answer.counts.error > 1 ? 's' : ''}`;
  if (answer.before_run === 'block') { toast(`Not started: ${what}`, true); return false; }
  return askSure(`${what} in this project.\n${answer.findings[0].text}\nRun it anyway?`, { ok: 'Run anyway' });
}

// -- the page ---------------------------------------------------------------------------------------------------------
async function show(f) {
  if (f.wire && state.graph.wires.some((w) => w.id === f.wire)) state.selection = { type: 'wire', id: f.wire };
  else if (f.node && state.graph.nodes.some((n) => n.id === f.node)) state.selection = { type: 'node', id: f.node };
  else return toast('This one is about the whole project');
  const { showNode } = await import('./schematic.js');
  if (!['view-schematic', 'view-split'].some((c) => $('views').classList.contains(c))) document.querySelector('#view-tabs [data-view="schematic"]').click();
  if (f.node) showNode(f.node);
  emit('selection');
  emit('graph-changed-soft');
}

async function waive(f) {
  const reason = (await askText({ title: 'Waive this finding', label: `${f.text}. Why is it all right?`, ok: 'Waive' }))?.trim();
  if (reason === undefined || reason === null) return;
  if (!reason) return toast('A waiver needs a reason', true);
  edit('drc', (d) => { (d.waivers ??= {})[f.key] = reason; });
}
const unwaive = (key) => edit('drc', (d) => { if (d.waivers) delete d.waivers[key]; });

const isOwn = (f) => f.group === 'Own rules';
function setSeverity(f, level) {
  if (isOwn(f)) {
    if (!state.graph.extra?.metadata?.drc?.custom?.some((c) => c.id === f.rule)) return toast('This rule comes from a shared file or your defaults: change it there, or write one with the same id here', true);
    edit('drc', (d) => { d.custom.find((c) => c.id === f.rule).severity = level; });
  } else edit('drc', (d) => { ((d.rules ??= {})[f.rule] ??= {}).severity = level; });
}

function menu(e, f) {
  e.preventDefault();
  openMenu(e.clientX, e.clientY, [f.title,
    { label: 'Show in the schematic', off: !f.node && !f.wire, work: () => show(f) },
    f.waived === undefined ? { label: 'Waive…', off: f.failed, work: () => waive(f) } : { label: 'Take the waiver back', work: () => unwaive(f.key) },
    { label: 'Edit the rule…', work: () => editRules(f.rule) }, null, 'This rule in this project',
    ...[...LEVELS, 'off'].map((level) => ({ label: level === 'off' ? 'Switch it off' : `Report as ${level}`, off: level === f.severity, work: () => setSeverity(f, level) })), null,
    { label: 'Copy the text', work: () => navigator.clipboard.writeText(`${f.rule}: ${f.text}`).catch(() => toast('The clipboard is not available', true)) }]);
}

function render() {
  const page = $('dock-drc');
  if (!page) return;
  const badge = $('drc-badge'), bad = result ? result.counts.error || result.counts.warning : 0;
  badge.textContent = problem ? '!' : String(bad);
  badge.classList.toggle('hidden', !bad && !problem);
  badge.classList.toggle('warn', !problem && !result?.counts.error);
  const kind = (f) => f.waived !== undefined ? 'waived' : f.severity, words = look.text.toLowerCase(), own = scope.parts(), mine = (f) => !own || [f.node, f.part, f.other].some((id) => own.has(id));
  const rows = (result?.findings || []).filter((f) => shown[kind(f)] && mine(f) && (!look.nodes || [f.node, f.part, f.other].some((id) => look.nodes.includes(id))) && (!words || `${f.text} ${f.rule} ${f.title}`.toLowerCase().includes(words)));
  const typing = document.activeElement?.id === 'drc-find' ? document.activeElement.selectionStart : null, top = page.scrollTop;
  const list = rows.map((f) => h('tr', { class: kind(f), ondblclick: () => show(f), oncontextmenu: (e) => menu(e, f) },
    h('td', {}, h('span', { class: `drc-level ${kind(f)}` }, kind(f))),
    h('td', { title: f.rule }, f.title), h('td', { class: 'drc-text' }, f.text, f.waived !== undefined ? h('span', { class: 'small' }, ` · waived: ${f.waived}`) : ''),
    h('td', { class: 'drc-do' }, h('button', { disabled: !f.node && !f.wire, onclick: () => show(f), title: 'Select it in the schematic' }, 'Show'),
      f.waived !== undefined ? h('button', { onclick: () => unwaive(f.key), title: 'Count it again' }, 'Unwaive') : h('button', { disabled: f.failed, onclick: () => waive(f), title: 'Accept this one, with a reason' }, 'Waive…'),
      h('button', { onclick: (e) => menu(e, f), title: 'More', 'aria-label': 'More' }, '⋯'))));
  const say = problem ? h('p', { class: 'note danger-text' }, problem, ' ', h('button', { onclick: () => editRules() }, 'Rules…'))
    : !result ? h('div', { class: 'empty' }, 'Checks the wiring, the boards and what collides. Press ', h('b', {}, 'Check'), '.')
      : !rows.length ? h('div', { class: 'empty' }, result.findings.length ? 'Nothing here with this filter.' : 'Nothing found.') : h('table', { class: 'drc-table' }, h('tbody', {}, list));
  page.replaceChildren(h('div', { class: 'drc-bar' },
    h('button', { class: 'primary', onclick: () => check(), title: 'Check now (F8)' }, 'Check'),
    h('label', { class: 'small', title: 'Check again after every change' }, h('input', { type: 'checkbox', checked: autoOn(), onchange: (e) => { localStorage.setItem('lab.drc.auto', e.target.checked ? 'on' : 'off'); if (e.target.checked) check(true); } }), ' after every change'),
    ...['error', 'warning', 'info', 'waived'].map((k) => h('button', { class: `drc-chip ${k}${shown[k] ? ' on' : ''}`, 'aria-pressed': String(shown[k]), onclick: () => { shown[k] = !shown[k]; render(); } }, `${result?.counts[k] ?? 0} ${k}`)),
    h('input', { id: 'drc-find', type: 'search', placeholder: 'Find…', value: look.text, oninput: (e) => { look.text = e.target.value; render(); } }),
    look.nodes ? h('button', { onclick: () => { look.nodes = null; render(); }, title: 'Show all again' }, `${look.nodes.join(', ')} ✕`) : '',
    own ? h('button', { onclick: () => scope.choose(''), title: 'Only what concerns this subsystem. Click: the whole machine' }, `${scope.chosen().split('/').pop()}: ${(result?.findings || []).filter(mine).length} of ${(result?.findings || []).length} ✕`) : '',
    stale ? h('span', { class: 'small drc-stale' }, 'the project changed since') : '',
    h('span', { class: 'spacer' }),
    h('button', { onclick: () => editRules(), title: 'Severities, limits and rules of your own' }, 'Rules…'),
    h('button', { onclick: () => editPlacement(), title: 'Where the boards sit in the enclosure' }, 'Placement…')), say,
  result && (result.notes.length || result.unused.length) ? h('details', { class: 'drc-notes', open: true }, h('summary', {}, `Not checked, and notes (${result.notes.length + result.unused.length})`),
    h('ul', {}, result.notes.map((n) => h('li', {}, n)), result.unused.map((key) => h('li', {}, `Waiver without a finding: ${key} `, h('button', { onclick: () => unwaive(key) }, 'Remove'))))) : '');
  if (typing !== null) { $('drc-find').focus(); $('drc-find').setSelectionRange(typing, typing); }
  page.scrollTop = top;
}

// -- the rule editor --------------------------------------------------------------------------------------------------
let tab = 'built-in';
async function editRules(focus = '') {
  const body = h('div', { class: 'drc-rules' }, h('p', { class: 'note' }, 'Reading the rules…'));
  showModal('Design rules', body);
  let info;
  const load = async () => {
    try { info = await api('drc_settings', { graph: state.graph }); paint(); }
    catch (error) {                                      // settings nobody can read: say what, and offer the way out
      body.replaceChildren(h('p', { class: 'note danger-text' }, error.message), h('p', { class: 'note' }, 'Correct it in the project file, or start over with the built-in rules.'),
        h('button', { onclick: async () => { if (await askSure('Remove this project’s own rules and waivers?', { ok: 'Remove' })) { edit('drc', (d) => { for (const k of Object.keys(d)) delete d[k]; }); load(); } } }, 'Remove the project’s settings'));
    }
  };
  const apply = async (change) => { const top = body.parentElement.scrollTop; edit('drc', change); await load(); body.parentElement.scrollTop = top; };
  const severities = (value, set) => h('select', { class: `drc-sev ${value}`, 'aria-label': 'Severity', onchange: (e) => set(e.target.value) }, info.severities.map((s) => h('option', { value: s, selected: s === value }, s)));
  const field = (param, value, set) => {
    if (typeof param.default === 'boolean') return h('label', { class: 'drc-param', title: param.hint }, h('input', { type: 'checkbox', checked: value === true, onchange: (e) => set(e.target.checked) }), ` ${param.title}`);
    const number = typeof param.default === 'number' || param.default === null;
    return h('label', { class: `drc-param${number ? '' : ' wide'}`, title: param.hint }, h('span', {}, param.title),
      h('input', { type: number ? 'number' : 'text', step: 'any', min: typeof param.default === 'number' ? 0 : undefined, value: value ?? '', 'data-param': param.name, onchange: (e) => set(number ? (e.target.value === '' ? null : Number(e.target.value)) : e.target.value) }));
  };
  const set = (id, name, value) => apply((d) => {
    const mine = ((d.rules ??= {})[id] ??= {});
    if (value === null || value === info.below.rules[id][name]) delete mine[name]; else mine[name] = value;      // only what differs is the project's
    if (!Object.keys(mine).length) delete d.rules[id];
  });
  const builtIn = () => {
    const groups = [...new Set(info.rules.map((r) => r.group))];
    return groups.map((group) => [h('h4', {}, group), h('table', { class: 'links-table drc-edit' }, info.rules.filter((r) => r.group === group).map((r) => {
      const now = info.settings.rules[r.id], own = info.project.rules?.[r.id];
      return h('tr', { id: `rule-${r.id}`, class: now.severity === 'off' ? 'off' : '' }, h('td', {}, severities(now.severity, (v) => set(r.id, 'severity', v))),
        h('td', {}, h('b', {}, r.title), ' ', h('code', {}, r.id), h('div', { class: 'small' }, r.text), h('div', { class: 'drc-params' }, r.params.map((p) => field(p, now[p.name], (v) => set(r.id, p.name, v))))),
        h('td', {}, own ? h('button', { onclick: () => apply((d) => { delete d.rules[r.id]; }), title: 'Take this project’s changes back' }, '↺ Reset') : h('span', { class: 'small' }, now.from === 'built-in' ? '' : now.from)));
    }))]);
  };
  const own = () => {
    const rows = info.settings.custom, change = (rule, name, value) => apply((d) => { const item = (d.custom ??= []).find((c) => c.id === rule.id); if (value === null || value === '') delete item[name]; else item[name] = value; });
    return [h('p', { class: 'note' }, 'Patterns take * and ?, several with commas. A pin is node.port; a signal name fits too. A part is its name, or board/part.'),
      ...rows.map((rule) => {
        const type = info.types.find((t) => t.id === rule.type), here = rule.origin === 'the project';
        const value = (name) => rule[name] ?? type.params.find((p) => p.name === name).default;
        return h('fieldset', { class: 'drc-own', id: `rule-${rule.id}`, disabled: !here }, h('legend', {}, h('b', {}, type.title), ' ', h('code', {}, rule.id), here ? '' : h('span', { class: 'small' }, ` · from ${rule.origin}: change it there`)),
          h('div', { class: 'drc-params' }, severities(rule.severity, (v) => change(rule, 'severity', v)),
            h('label', { class: 'drc-param wide' }, h('span', {}, 'What it means'), h('input', { value: rule.title, 'data-param': 'title', onchange: (e) => change(rule, 'title', e.target.value) })),
            type.params.map((p) => field(p, value(p.name), (v) => change(rule, p.name, v))),
            h('button', { onclick: async () => { if (await askSure(`Delete the rule ${rule.id}?`)) apply((d) => { d.custom = d.custom.filter((c) => c.id !== rule.id); }); }, title: 'Delete this rule' }, 'Delete')));
      }),
      h('div', { class: 'drc-params' }, h('b', {}, 'New rule: '), ...info.types.map((type) => h('button', { onclick: () => add(type) }, `＋ ${type.title}`)))];
  };
  const add = async (type) => {
    const need = type.params.filter((p) => type.needs.includes(p.name));
    const extra = ['range', 'count'].includes(type.id) ? type.params.filter((p) => ['minimum', 'maximum'].includes(p.name)) : type.id === 'forbid' || type.id === 'require' ? type.params.filter((p) => p.name === 'to') : [];
    const fields = [...need, ...extra], known = new Set([...info.rules, ...info.settings.custom].map((r) => r.id));
    const answer = await askFields({ title: type.title, ok: 'Add', fields: [{ label: 'What it means, shown with every finding', value: '' }, ...fields.map((p) => ({ label: `${p.title}${p.hint ? ` (${p.hint})` : ''}`, value: p.default ?? '' }))] });
    if (!answer) return;
    const [title, ...values] = answer.map((v) => v.trim());
    const base = (title.toLowerCase().normalize('NFKD').replace(/[^a-z0-9]+/g, '-').replace(/^[^a-z]+|-+$/g, '') || type.id).slice(0, 40);
    let id = base;
    for (let n = 2; known.has(id); n++) id = `${base}-${n}`;
    const rule = { id, type: type.id, title: title || type.title, severity: 'error' };
    fields.forEach((p, k) => { if (values[k] !== '') rule[p.name] = p.default === null || typeof p.default === 'number' ? Number(values[k]) : values[k]; });
    const trial = structuredClone(state.graph);          // the server says what is wrong with it before it is in the project
    ((((trial.extra ??= {}).metadata ??= {}).drc ??= {}).custom ??= []).push(rule);
    try { await api('drc_settings', { graph: trial }); } catch (error) { return toast(error.message, true); }
    await apply((d) => { (d.custom ??= []).push(rule); });
  };
  const waivers = () => {
    const rows = Object.entries(info.settings.waivers);
    return rows.length ? h('table', { class: 'links-table' }, rows.map(([key, reason]) => h('tr', {}, h('td', {}, h('code', {}, key)), h('td', {}, reason),
      h('td', {}, info.project.waivers?.[key] !== undefined ? h('button', { onclick: () => apply((d) => { delete d.waivers[key]; }) }, 'Remove') : h('span', { class: 'small' }, 'shared file')))))
      : h('p', { class: 'note' }, 'Nothing is waived. Waive a finding in the list: it stays visible with its reason and no longer counts.');
  };
  const general = () => h('div', { class: 'drc-general' },
    h('label', {}, 'Before a run ', h('select', { onchange: (e) => apply((d) => { d.before_run = e.target.value === info.below.before_run ? undefined : e.target.value; }) },
      ...[['off', 'do not check'], ['warn', 'check, and ask when there are errors'], ['block', 'check, and do not start with errors']].map(([v, text]) => h('option', { value: v, selected: v === info.settings.before_run }, text)))),
    h('label', {}, 'Shared rules file ', h('input', { value: refused?.path ?? info.project.extends ?? '', placeholder: '../company-rules.yaml', 'data-browse': 'file', 'data-ext': '.yaml,.yml', onchange: (e) => shared(e.target.value.trim()) })),
    refused ? h('p', { class: 'drc-refused' }, `Not used: ${refused.why}`) : '',
    h('p', { class: 'small' }, 'Relative to the project file. The order is: built-in rules, your defaults, the shared file, this project; later ones win.'),
    h('div', {}, h('button', { onclick: async () => {
      if (!await askSure(`Use these rules for every project from now on?\nThey are kept in ${info.defaults_file}. Waivers stay in this project.`, { ok: 'Save as my defaults' })) return;
      try { const saved = await api('drc_defaults', { graph: state.graph }); toast(`Saved: ${saved.path}`); await load(); check(true); } catch (error) { toast(error.message, true); }
    } }, 'Save these rules as my defaults…')));
  let refused = null;                                     // a shared file that could not be used, and why
  const shared = async (path) => {
    const trial = structuredClone(state.graph);
    (((trial.extra ??= {}).metadata ??= {}).drc ??= {}).extends = path || undefined;
    try { await api('drc_settings', { graph: trial }); } catch (error) { refused = { path, why: error.message.replace(/^\w+Error: /, '') }; return paint(); }
    refused = null;
    await apply((d) => { d.extends = path || undefined; });
  };
  const paint = () => {
    const pages = { 'built-in': ['Built-in rules', builtIn], own: [`My rules (${info.settings.custom.length})`, own], waivers: [`Waivers (${Object.keys(info.settings.waivers).length})`, waivers], general: ['General', general] };
    redraw(body, h('nav', { class: 'tabs drc-tabs' }, ...Object.entries(pages).map(([id, [title]]) => h('button', { class: id === tab ? 'active' : '', 'data-tab': id, onclick: () => { tab = id; paint(); } }, title))), ...[pages[tab][1]()].flat(3));
  };
  if (focus) tab = focus.includes('.') ? 'built-in' : 'own';
  await load();
  if (focus) { const row = document.getElementById(`rule-${focus}`); row?.scrollIntoView({ block: 'center' }); row?.classList.add('found'); }
}

// -- where things sit -------------------------------------------------------------------------------------------------
async function editPlacement() {
  const body = h('div', { class: 'drc-place' }, h('p', { class: 'note' }, 'Measuring the boards…'));
  showModal('Placement in the enclosure', body);
  let info, chosen = '', hits = new Map();
  const load = async () => {
    try {
      info = await api('drc_placement', { graph: state.graph });
      const found = (await api('drc', { graph: state.graph })).findings.filter((f) => f.rule.startsWith('assembly.') && f.rule !== 'assembly.unplaced');
      hits = new Map();
      for (const f of found) for (const name of [f.part, f.other]) if (name && hits.get(name) !== 'error') hits.set(name, f.waived !== undefined ? hits.get(name) : f.severity);
      paint(found);
    } catch (error) {
      body.replaceChildren(h('p', { class: 'note danger-text' }, error.message), h('button', { onclick: async () => { if (await askSure('Remove the placement of this project?', { ok: 'Remove' })) { edit('physical', (p) => { for (const k of Object.keys(p)) delete p[k]; }); load(); } } }, 'Remove the placement'));
    }
  };
  const apply = async (change) => { edit('physical', change); await load(); };
  const round = (v) => Math.round(v * 2) / 2;
  const drawing = (title, key, up) => {                     // key: which outline; up: the axis that goes up in this view (1 or 2)
    const inner = info.enclosure ? info.enclosure.size.map((v) => v - 2 * info.enclosure.wall) : null, wall = info.enclosure?.wall || 0;
    const xs = inner ? [-wall, inner[0] + wall] : [], ys = inner ? [-wall, inner[up] + wall] : [];
    for (const v of info.views) { const at = info.bodies[v.name].at; for (const [x, y] of v[key].flat()) { xs.push(x + at[0]); ys.push(y + at[up]); } }
    if (!xs.length) return '';
    const x0 = Math.min(...xs) - 4, x1 = Math.max(...xs) + 4, y0 = Math.min(...ys) - 4, y1 = Math.max(...ys) + 4;
    const picture = svg('svg', { viewBox: `${x0} ${-y1} ${x1 - x0} ${y1 - y0}`, class: 'drc-view', role: 'img', 'aria-label': title });
    if (inner) picture.append(svg('rect', { x: -wall, y: -inner[up] - wall, width: inner[0] + 2 * wall, height: inner[up] + 2 * wall, class: 'case' }), svg('rect', { x: 0, y: -inner[up], width: inner[0], height: inner[up], class: 'room' }));
    for (const v of info.views) {
      const at = info.bodies[v.name].at, size = Math.max(2.5, (x1 - x0) / 45);
      const g = svg('g', { class: `thing ${hits.get(v.name) || ''}${chosen === v.name ? ' sel' : ''}`, transform: `translate(${at[0]},${-at[up]})`, 'data-thing': v.name }, svg('g', { class: 'shape' }, ...v[key].map((outline) => svg('polygon', { points: outline.map(([x, y]) => `${x},${-y}`).join(' ') }))));
      const name = svg('text', { 'font-size': size, 'text-anchor': 'middle', y: size / 3 - (up === 2 ? v.size[2] / 2 : 0) }); name.textContent = v.name; g.append(name);
      g.addEventListener('pointerdown', (e) => {
        if (e.button) return;
        e.preventDefault(); g.setPointerCapture(e.pointerId); chosen = v.name;
        const scale = picture.getScreenCTM().a, from = [e.clientX, e.clientY], start = [...at];
        let now = start;
        const move = (m) => { now = [...start]; now[0] = round(start[0] + (m.clientX - from[0]) / scale); now[up] = round(start[up] - (m.clientY - from[1]) / scale); g.setAttribute('transform', `translate(${now[0]},${-now[up]})`); };
        const done = () => { g.removeEventListener('pointermove', move); g.removeEventListener('pointerup', done); g.removeEventListener('pointercancel', done); if (now.some((n, k) => n !== start[k])) apply((p) => { p.bodies[v.name].at = now; }); else load(); };
        g.addEventListener('pointermove', move); g.addEventListener('pointerup', done); g.addEventListener('pointercancel', done);
      });
      picture.append(g);
    }
    return h('figure', {}, h('figcaption', { class: 'small' }, title), picture);
  };
  const number = (value, set, label) => h('input', { type: 'number', step: 'any', value, 'aria-label': label, title: label, onchange: (e) => { if (e.target.value === '' || !Number.isFinite(Number(e.target.value))) return paintAgain(); set(Number(e.target.value)); } });
  const paintAgain = () => load();
  const triple = (name, field, values, titles) => h('td', {}, values.map((v, k) => number(v, (n) => apply((p) => { const b = p.bodies[name], next = [...(b[field] || [0, 0, 0])]; next[k] = n; b[field] = next; }), `${name}: ${titles[k]}`)));
  const paint = (found) => {
    const c = info.enclosure;
    redraw(body,
      h('div', { class: 'drc-params' }, h('b', {}, 'Enclosure, outside (mm)'), ...(c ? [...c.size.map((v, k) => number(v, (n) => apply((p) => { p.enclosure.size[k] = n; }), ['width', 'depth', 'height'][k])), h('span', {}, 'wall'), number(c.wall, (n) => apply((p) => { p.enclosure.wall = n; }), 'wall thickness'),
        h('button', { onclick: () => apply((p) => { delete p.enclosure; }) }, 'Remove')] : [h('button', { onclick: () => {
        const high = [0, 1, 2].map((k) => Math.max(40, ...info.views.map((v) => info.bodies[v.name].at[k] + (k === 2 ? Math.max(...v.front.flat().map((q) => q[1])) : Math.max(...v.top.flat().map((q) => q[k])))) ));
        apply((p) => { p.enclosure = { size: high.map((v) => Math.ceil(v + 9)), wall: 2 }; });
      } }, '＋ Add an enclosure')]), h('span', { class: 'spacer' }),
      info.free.some((f) => f.picture) ? h('button', { class: 'primary', onclick: async () => { const { added } = await api('drc_placement', { graph: state.graph, arrange: true }); apply((p) => { p.bodies = { ...(p.bodies || {}), ...added }; }); }, title: info.free.map((f) => f.title).join(', ') }, `Place ${info.free.filter((f) => f.picture).length} board${info.free.length > 1 ? 's' : ''}`) : '',
      ...['box', 'cylinder'].map((shape) => h('button', { onclick: () => addBody(shape), title: 'A battery, a motor, a power supply, a keep-out' }, `＋ ${shape === 'box' ? 'Box' : 'Cylinder'}…`))),
      info.views.length || c ? h('div', { class: 'drc-views' }, drawing('From above: drag to move', 'top', 1), drawing('From the front: drag to lift', 'front', 2)) : h('p', { class: 'note' }, 'Nothing has a place yet. Place the project’s boards, or add a box for a battery or a power supply; then everything that touches turns red.'),
      Object.keys(info.bodies).length ? h('table', { class: 'links-table drc-bodies' }, h('tr', {}, ...['', 'at x, y, z (mm)', 'turned about x, y, z (°)', 'size (mm)', ''].map((t) => h('th', {}, t))),
        Object.entries(info.bodies).map(([name, b]) => h('tr', { class: `${hits.get(name) || ''}${chosen === name ? ' sel' : ''}` }, h('td', {}, h('b', {}, name)), triple(name, 'at', b.at, ['x', 'y', 'z']), triple(name, 'turn', b.turn, ['about x', 'about y', 'about z']),
          b.shape ? triple(name, 'size', b.size, ['width', 'depth', 'height']) : h('td', { class: 'small' }, info.views.find((v) => v.name === name)?.size.join(' × ') || 'not drawn'),
          h('td', {}, h('button', { onclick: () => apply((p) => { delete p.bodies[name]; }), title: 'Take it out of the assembly' }, 'Remove'))))) : '',
      found.length ? h('ul', { class: 'drc-found' }, found.map((f) => h('li', { class: f.waived !== undefined ? 'waived' : f.severity }, f.text, f.waived !== undefined ? ` (waived: ${f.waived})` : ''))) : info.views.length > 1 || (info.views.length && c) ? h('p', { class: 'note drc-good' }, 'Nothing collides.') : '',
      ...info.notes.map((n) => h('p', { class: 'small' }, n)));
  };
  const addBody = async (shape) => {
    const answer = await askFields({ title: shape === 'box' ? 'Add a box' : 'Add a cylinder', ok: 'Add', fields: [{ label: 'Name', value: shape === 'box' ? 'battery' : 'motor' }, { label: shape === 'box' ? 'Width × depth × height (mm)' : 'Width × depth × height (mm); a round one has width = depth', value: shape === 'box' ? '60 × 40 × 12' : '24 × 24 × 30' }] });
    if (!answer) return;
    const name = answer[0].trim(), size = answer[1].split(/[^\d.]+/).filter(Boolean).map(Number);
    if (!name || info.bodies[name] || state.graph.nodes.some((n) => n.id === name)) return toast(name ? `${name} is taken: choose another name` : 'It needs a name', true);
    if (size.length !== 3 || size.some((v) => !(v > 0))) return toast('The size is three numbers above 0', true);
    chosen = name;
    apply((p) => { (p.bodies ??= {})[name] = { shape, size, at: [size[0] / 2 + 5, size[1] / 2 + 5, 0] }; });
  };
  await load();
}

// -- wiring up --------------------------------------------------------------------------------------------------------
if (!windowView) {
  on('graph-loaded', () => { result = null; problem = ''; stale = false; look.nodes = null; busy++; state.drc = null; render(); if (autoOn()) timer = setTimeout(() => check(true), 300); });
  on('graph-changed', () => {
    clearTimeout(timer);
    if (autoOn()) timer = setTimeout(() => check(true), 500);
    else if (result && !stale) { stale = true; render(); }
  });
  on('drc-show', (nodes) => { look.nodes = nodes; emit('show-dock', 'drc'); render(); });
}
render();
