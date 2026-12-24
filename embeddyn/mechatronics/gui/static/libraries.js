// embeddyn Lab: private libraries (mechatronics/libraries.py). A company's boards, parts and designs live in a folder of
// their own outside embeddyn, as a rule a private git repository; here one is made, added, checked and updated.
import { api, state as lab, toast } from './store.js';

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

// what: {do, library, path, ...}; the part list and the designs in the Open menu follow
async function change(what) {
  const done = await api('libraries', what);
  Object.assign(lab, { parts: done.parts, libraries: done.libraries, designs: done.designs });
  document.dispatchEvent(new CustomEvent('parts-changed'));
  document.dispatchEvent(new CustomEvent('libraries-changed'));
  if (done.said) toast(done.said);
  return done;
}

/** An id that none of the saved ones has: name, name_2, name_3… */
export function unusedId(base, rows) { const taken = new Set((rows || []).map((r) => r.id)); let id = base, n = 2; while (taken.has(id)) id = `${base}_${n++}`; return id; }

// where a new board or part is kept; nothing to choose without a library
export function libraryChoice(libraries, chosen, pick, field) {
  const usable = (libraries || []).filter((l) => !l.problem);
  if (!usable.length) return null;
  return field('Keep it in', h('select', { class: 'library-choice', onchange: (e) => pick(e.target.value) }, h('option', { value: '', selected: !chosen }, 'my own folder (this computer)'),
    ...usable.map((l) => h('option', { value: l.id, selected: l.id === chosen }, l.name))), 'A private library is a folder outside embeddyn that you share with your company');
}

export function librariesCard(info, again) {
  const found = h('div', { class: 'be-checked' });
  const go = async (what, then = again) => { try { await then(await change(what)); } catch (error) { toast(error.message, true); } };
  const path = h('input', { id: 'lib-path', 'data-browse': 'dir', placeholder: '/home/me/acme-boards, or git@server:acme/boards.git' });
  const name = h('input', { id: 'lib-name', placeholder: 'name of a new one, e.g. Acme boards' });
  const remote = (text) => /^(\w+:\/\/|[\w.-]+@[\w.-]+:)/.test(text);
  const add = () => { const text = path.value.trim(); if (text) go(remote(text) ? { do: 'clone', url: text } : { do: 'add', path: text }); };
  const make = () => { const text = path.value.trim(); if (remote(text)) return toast('Enter a folder: the new library is made there', true); if (text) go({ do: 'new', path: text, name: name.value.trim() }); };
  const shown = (done) => {
    const errors = done.findings.filter((f) => f.level === 'error').length;
    found.replaceChildren(h('b', {}, done.findings.length ? `${errors} errors, ${done.findings.length - errors} warnings` : 'Everything loads, and nothing depends on this computer.'),
      ...done.findings.map((f) => h('div', { class: `be-finding ${f.level}` }, `${f.item}: ${f.message}`)));
  };
  return h('section', { class: 'be-card be-wide', id: 'be-libraries' }, h('h3', {}, 'Private libraries'),
    h('p', {}, 'Boards, parts and designs of your company, in a folder or git repository of their own. embeddyn only remembers where it is: nothing of it is copied into embeddyn.'),
    ...(info.libraries || []).map((l) => h('div', { class: 'be-row' }, h('b', {}, l.name),
      h('small', { title: l.path }, l.problem || `${l.boards} boards, ${l.parts} parts, ${l.designs} designs · ${l.path}`),
      l.problem ? null : h('button', { title: l.default ? 'Save new boards and parts in my own folder again' : 'Save new boards and parts here', onclick: () => go({ do: 'use', library: l.default ? '' : l.id }) }, l.default ? '★ default' : '☆ make default'),
      l.problem ? null : h('button', { title: 'Does every board load, and would it on another computer?', onclick: () => go({ do: 'check', library: l.id }, shown) }, 'Check'),
      l.problem ? null : h('button', { title: 'git pull', onclick: () => go({ do: 'update', library: l.id }) }, 'Update'),
      h('button', { title: 'embeddyn stops using it; its files stay', onclick: () => go({ do: 'forget', library: l.problem ? l.path : l.id }) }, 'Remove'))),
    found, h('div', { class: 'be-row' }, path, h('button', { id: 'lib-add', onclick: add }, 'Add'), name, h('button', { id: 'lib-new', onclick: make }, 'Make a new one')));
}

// the libraries' projects, above the examples in the Open menu
export function designRows(open) {
  return (lab.designs || []).map((d) => h('div', { class: 'menu-item', title: d.path, onclick: () => open(d.path) }, h('b', {}, d.file), h('small', {}, d.library)));
}

// the folder a project is saved in when it belongs to a library
export function designFolder() {
  if (lab.settings?.projects_dir) return lab.settings.projects_dir;      // Settings → Projects
  const library = (lab.libraries || []).find((l) => l.default && !l.problem);
  return library ? `${library.path}/designs` : '';
}
