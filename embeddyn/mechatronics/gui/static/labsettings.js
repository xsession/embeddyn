// embeddyn Lab: the Settings workspace's Lab settings (gui/labsettings.py): saving locations, the defaults of new
// projects and runs, and the tools. Kept in lab-settings.yaml in the Lab's data folder.
import { api, state, toast } from './store.js';
import { pickPath } from './browse.js';
import { spellingRow, useSpelling } from './spelling.js';

function h(tag, attrs = {}, ...children) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v === undefined || v === null || v === false) continue;
    if (k.startsWith('on')) e.addEventListener(k.slice(2), v);
    else if (k === 'class') e.className = v;
    else if (k in e) e[k] = v;
    else e.setAttribute(k, v);
  }
  e.append(...children.filter((c) => c !== null && c !== undefined && c !== false));
  return e;
}
const $ = (id) => document.getElementById(id);

let info = null;                 // what /api/labsettings gave
const edits = {};                // key -> the value typed, '' for "the default"

// the run defaults into the toolbar (state.settings is read by New, Save as and Open too)
function useValues(values) {
  state.settings = values;
  if ($('opt-realtime')) $('opt-realtime').checked = Boolean(values.realtime);
  if ($('opt-speed')) $('opt-speed').value = values.speed ?? 1;
  if ($('opt-mock')) $('opt-mock').checked = Boolean(values.mock);
  useSpelling(values.spelling);
}

export async function loadSettings() {
  try {
    info = await api('labsettings');
    useValues(info.values);
    render();
  } catch (error) { toast(`settings: ${error.message}`, true); }
}

function shown(field) {
  if (field.key in edits) return edits[field.key];
  return field.value ?? '';
}

function input(field) {
  const locked = field.environment !== null && field.environment !== undefined;
  const set = (value) => { edits[field.key] = value; dirty(); };
  if (field.kind === 'bool') {
    const now = field.key in edits ? edits[field.key] : (field.value ?? field.default);
    return h('input', { type: 'checkbox', checked: Boolean(locked ? !/^(0|false|no|off)$/i.test(field.environment) : now), disabled: locked,
                        'data-key': field.key, onchange: (e) => set(e.target.checked) });
  }
  const attrs = { 'data-key': field.key, disabled: locked, spellcheck: 'false', value: locked ? field.environment : shown(field),
                  placeholder: field.default === '' || field.default === null ? 'not set' : String(field.default),
                  oninput: (e) => set(e.target.value.trim()) };
  if (field.kind === 'number') return h('input', { ...attrs, type: 'number', step: 'any', min: field.min ?? undefined, class: 'ls-num' });
  const box = h('input', { ...attrs, class: 'grow' });
  const browse = h('button', { disabled: locked, title: `Choose the ${field.kind === 'folder' ? 'folder' : 'file'}`, onclick: async () => {
    const start = box.value || field.default || '';
    const chosen = await pickPath({ mode: field.kind === 'folder' ? 'dir' : 'file', title: field.title,
                                    start: field.kind === 'folder' ? start : start.replace(/[\\/][^\\/]*$/, '') });
    if (chosen) { box.value = chosen; set(chosen); }
  } }, 'Browse…');
  return h('span', { class: 'ls-path' }, box, browse);
}

function row(field) {
  if (field.kind === 'languages') return spellingRow(field, async (codes) => { info = await api('labsettings/save', { values: { [field.key]: codes.join(', ') } }); useValues(info.values); });
  const locked = field.environment !== null && field.environment !== undefined;
  const changed = field.key in edits || (field.value !== null && field.value !== undefined);
  const note = locked ? `set by the environment (${field.env}): it wins over this setting`
    : field.hint || '';             // the default shows in the empty field
  return h('div', { class: 'ls-row' },
    h('label', { title: field.env ? `environment variable ${field.env}` : '' }, field.title),
    h('div', { class: 'ls-field' }, input(field),
      changed && !locked ? h('button', { class: 'ls-reset', title: 'Back to the default', onclick: () => { edits[field.key] = ''; field.value = null; render(); dirty(); } }, '↺') : null),
    note ? h('small', { class: 'ls-note' }, note) : null);
}

function dirty() {
  const save = $('ls-save');
  if (save) save.disabled = !Object.keys(edits).length;
}

async function save() {
  try {
    info = await api('labsettings/save', { values: { ...edits } });
    for (const k of Object.keys(edits)) delete edits[k];
    useValues(info.values);
    render();
    toast(info.changed.length ? `Settings saved; changed for this Lab: ${info.changed.join(', ')}` : 'Settings saved');
  } catch (error) { toast(error.message, true); }
}

function render() {
  const box = $('labSettings');
  if (!box || !info) return;
  const groups = [...new Set(info.fields.map((f) => f.group))];
  box.replaceChildren(
    h('div', { class: 'ls-head' }, h('h2', {}, 'Lab settings'),
      h('button', { id: 'ls-save', class: 'primary', disabled: !Object.keys(edits).length, onclick: save }, 'Save settings')),
    h('p', { class: 'note' }, 'Kept in ', h('code', {}, info.file), '. Empty means the default. Folders and tools apply to what starts next; a tool or service already running keeps what it had.'),
    h('div', { class: 'ls-groups' }, ...groups.map((group) => {
      const fields = info.fields.filter((f) => f.group === group);
      return h('section', { class: fields.length > 8 ? 'ls-group long' : 'ls-group' }, h('h3', {}, group), ...fields.map(row));
    })));
}

document.addEventListener('keydown', (e) => {
  if (e.key === 's' && (e.ctrlKey || e.metaKey) && document.activeElement?.closest?.('#labSettings') && Object.keys(edits).length) {
    e.preventDefault(); e.stopPropagation(); save();
  }
}, true);

loadSettings();
