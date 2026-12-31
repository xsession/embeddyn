// The Browse button and the file/folder picker of the Lab.
//
// The Lab reads files on the computer it runs on, so a path field wants a path there; the browser's own file dialog
// only hands over a copy. The picker lists folders through GET /api/fs (gui/filebrowse.py).
//
// Declarative: an <input data-browse="file|dir|save"> gets a Browse button beside it, also when a script creates the
// input later ("any": a file, or else the folder shown). Optional attributes:
//   data-ext="..elf,.hex"     file endings to show (folders always show; "all files" switches the filter off)
//   data-base="project"       start in, and write paths relative to, the project folder (or a CSS selector of an
//                             input holding the base folder, e.g. "#emu-project")
//   data-multiple             several files, written comma separated
// Script use: pickPath({mode, ext, start, title, name}) -> Promise<path | null>.
// askFields({title, fields: [{label, value, options?}], ok}) -> Promise<string[] | null> and askText({title, label, value}) ->
// Promise<string | null>: an in-page text dialog. The desktop app (Electron) has no window.prompt; it throws there.

const style = document.createElement('style');
style.textContent = `
.browse-wrap { display: flex; gap: 4px; align-items: center; min-width: 0; }
.browse-wrap[hidden] { display: none; }
.browse-wrap > input { flex: 1 1 auto; min-width: 0; }
.browse-btn { flex: none; padding: 0 8px; white-space: nowrap; }
.picker { position: fixed; inset: 0; z-index: 200; background: rgba(0,0,0,.45); display: flex; align-items: center; justify-content: center; }
.picker-box { width: min(720px, 94vw); height: min(560px, 88vh); display: flex; flex-direction: column; gap: 6px;
  background: var(--panel, #1a1d21); border: 1px solid var(--line, #2f343b); padding: 10px; box-shadow: 0 8px 30px rgba(0,0,0,.5); }
.picker-head { display: flex; justify-content: space-between; align-items: center; font-weight: 600; }
.picker-bar { display: flex; gap: 4px; }
.picker-bar input { flex: 1; min-width: 0; font-family: var(--mono, monospace); }
.picker-list { flex: 1; overflow: auto; border: 1px solid var(--line, #2f343b); background: var(--bg, #131518); }
.picker-row { display: flex; gap: 8px; padding: 3px 8px; cursor: default; user-select: none; }
.picker-row:hover { background: var(--panel2, #22262b); }
.picker-row.sel { background: #2e2a21; color: var(--accent, #e3a12f); }
.picker-row .nm { flex: 1; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.picker-row .sz { color: var(--muted, #858d97); font-size: 11px; }
.picker-foot { display: flex; gap: 6px; align-items: center; }
.picker-foot .grow { flex: 1; }
.picker-err { color: var(--err, #e5484d); font-size: 12px; min-height: 14px; }
.ask-box { width: min(440px, 94vw); height: auto; }
.ask-box label { display: flex; flex-direction: column; gap: 3px; font-size: 12px; }
.ask-box { max-height: 90vh; overflow: auto; } .ask-more { overflow-wrap: anywhere; font-size: 12px; color: var(--muted); } .ask-box .picker-head > span { white-space: normal; overflow-wrap: anywhere; }
.ask-box .picker-foot { justify-content: flex-end; }
`;
document.head.appendChild(style);

const el = (tag, attrs = {}, ...children) => {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (key.startsWith('on')) node.addEventListener(key.slice(2), value);
    else if (key === 'class') node.className = value;
    else if (value !== undefined && value !== null && value !== false) node.setAttribute(key, value === true ? '' : value);
  }
  node.append(...children.filter((c) => c !== null && c !== undefined));
  return node;
};

const size = (n) => n < 1024 ? `${n} B` : n < 1024 ** 2 ? `${(n / 1024).toFixed(1)} KiB` : `${(n / 1024 ** 2).toFixed(1)} MiB`;
const isAbsolute = (p) => /^([a-zA-Z]:[\\/]|[\\/]|~)/.test(p);

/** Where a window of this file belongs: in the open modal dialog, which covers everything outside it, else on the page. */
const top = () => [...document.querySelectorAll('dialog:modal')].pop() || document.body;

/** A small dialog with one text field per entry of ``fields``; resolves with their values, or null on Cancel/Esc. */
export function askFields({ title = '', fields = [], ok = 'OK' } = {}) {
  return new Promise((resolve) => {
    const inputs = fields.map((f) => {
      if (!f.options) return el('input', { type: 'text', value: f.value ?? '', placeholder: f.placeholder || '' });
      const pick = el('select', {}, ...f.options.map((o) => { const [value, text] = Array.isArray(o) ? o : [o, o]; const e = el('option', {}, text); e.value = value; return e; }));
      pick.value = f.value ?? ''; return pick;
    });
    let finished = false;
    const done = (value) => {
      if (finished) return;
      finished = true;
      overlay.remove();
      document.removeEventListener('keydown', keys, true);
      resolve(value);
    };
    const accept = () => done(inputs.map((i) => i.value));
    const keys = (e) => {
      if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); done(null); }
      else if (e.key === 'Enter' && inputs.includes(e.target)) { e.preventDefault(); e.stopPropagation(); accept(); }
    };
    const overlay = el('div', { class: 'picker', onmousedown: (e) => { if (e.target === overlay) done(null); } },
      el('div', { class: 'picker-box ask-box', role: 'dialog', 'aria-label': title || 'Input' },
        el('div', { class: 'picker-head' }, el('span', {}, title), el('button', { title: 'Cancel (Esc)', onclick: () => done(null) }, '✕')),
        ...fields.map((f, i) => el('label', {}, f.label || '', inputs[i])),
        el('div', { class: 'picker-foot' }, el('button', { onclick: () => done(null) }, 'Cancel'), el('button', { class: 'primary', onclick: accept }, ok))));
    top().append(overlay);
    document.addEventListener('keydown', keys, true);
    inputs[0]?.focus();
    inputs[0]?.select?.();
  });
}

/** One text value (a prompt() that also works in the desktop app); null on Cancel. */
export async function askText({ title = '', label = '', value = '', ok = 'OK' } = {}) {
  const answer = await askFields({ title, fields: [{ label, value }], ok });
  return answer ? answer[0] : null;
}

/**
 * Yes or no (a confirm() that also works where the browser's own dialogs are switched off, such as an editor's browser
 * pane: there confirm() answers "Cancel" without showing anything, and saving or deleting did nothing). True on yes.
 */
export function askSure(message, { ok = '', no = 'Cancel', other = '' } = {}) {
  const [question, ...more] = String(message).split('\n').filter((line) => line.trim());
  const says = [...more].reverse().find((line) => line.endsWith('?')) || question;      // the button names what it does
  const verb = ok || /^(Discard|Delete|Close|Replace|Overwrite|Write|Save over|Build|Give up)\b/.exec(says)?.[0] || 'Yes';
  return new Promise((resolve) => {
    const before = document.activeElement;
    const done = (answer) => {
      if (!overlay.isConnected) return;
      overlay.remove();
      document.removeEventListener('keydown', keys, true);
      before?.focus?.();
      resolve(answer);
    };
    const yes = el('button', { class: 'primary', 'data-sure': 'yes', onclick: () => done(true) }, verb);
    const cancel = el('button', { 'data-sure': 'no', onclick: () => done(false) }, no);
    const third = other ? el('button', { 'data-sure': 'other', onclick: () => done('other') }, other) : null;      // answers 'other'
    const all = third ? [cancel, third, yes] : [cancel, yes];
    const keys = (e) => {                                  // none of the page's shortcuts while it asks
      e.stopPropagation();
      if (e.key === 'Escape') { e.preventDefault(); done(false); }
      else if (['Tab', 'ArrowLeft', 'ArrowRight'].includes(e.key)) { e.preventDefault(); const at = all.indexOf(document.activeElement), back = e.key === 'ArrowLeft' || e.shiftKey; all[at < 0 ? all.length - 1 : (at + (back ? all.length - 1 : 1)) % all.length].focus(); }
      else if (!['Enter', ' '].includes(e.key) || !overlay.contains(document.activeElement)) e.preventDefault();
    };
    const overlay = el('div', { class: 'picker' }, el('div', { class: 'picker-box ask-box', role: 'alertdialog', 'aria-label': question },
      el('div', { class: 'picker-head' }, el('span', {}, question)),
      ...more.map((line) => el('div', { class: 'ask-more' }, line)),
      el('div', { class: 'picker-foot' }, ...all)));
    top().append(overlay);
    document.addEventListener('keydown', keys, true);
    yes.focus();
  });
}

/** The project folder of the open project ('' before one is open). */
export function projectFolder() {
  return window.embeddynLab?.state?.graph?.root || '';
}

function joinPath(base, rel, sep = '/') {
  if (!rel) return base;
  if (!base || isAbsolute(rel)) return rel;
  return base.replace(/[\\/]+$/, '') + sep + rel;
}

/** ``path`` relative to ``base`` when it lies inside it, else ``path`` unchanged. */
export function relativeTo(base, path) {
  if (!base) return path;
  const b = base.replace(/[\\/]+$/, '');
  const norm = (s) => s.replace(/\\/g, '/');
  if (norm(path) === norm(b)) return '.';
  return norm(path).startsWith(norm(b) + '/') ? path.slice(b.length + 1) : path;
}

async function list(path, kind, ext, hidden) {
  const query = new URLSearchParams({ path: path || '', kind: kind === 'dir' ? 'dir' : 'file', ext: ext || '', hidden: hidden ? '1' : '0' });
  const response = await fetch(`/api/fs?${query}`, { credentials: 'same-origin' });
  if (!response.ok) throw new Error(`the Lab cannot list folders (HTTP ${response.status})`);
  return response.json();
}

/**
 * Open the picker. mode: 'file' (an existing file), 'dir' (a folder), 'save' (a folder and a new or existing file
 * name). Resolves to the absolute path, or null when cancelled. ``multiple`` (file and any modes) resolves to an array.
 */
export function pickPath({ mode = 'file', ext = '', start = '', title = '', name = '', multiple = false } = {}) {
  return new Promise((resolve) => {
    let current = null; let selected = new Set(); let showHidden = false; let filter = Boolean(ext);
    const pathBox = el('input', { spellcheck: 'false', title: 'Type a folder and press Enter' });
    const nameBox = el('input', { spellcheck: 'false', value: name, placeholder: 'file name' });
    const rows = el('div', { class: 'picker-list', tabindex: '0' });
    const error = el('div', { class: 'picker-err' });
    const chosen = el('span', { class: 'small grow' });
    const ok = el('button', { class: 'primary' }, mode === 'dir' ? 'Choose this folder' : mode === 'save' ? 'Save here' : 'Open');
    const done = (value) => { overlay.remove(); document.removeEventListener('keydown', keys, true); resolve(value); };
    const keys = (e) => { if (e.key === 'Escape') { e.stopPropagation(); e.preventDefault(); done(null); } };
    const sep = () => current?.sep || '/';
    const full = (n) => joinPath(current.path, n, sep());

    const render = () => {
      rows.replaceChildren();
      if (current.parent) rows.append(el('div', { class: 'picker-row', ondblclick: () => go(current.parent), onclick: () => go(current.parent) }, el('span', { class: 'nm' }, '⬑ ..')));
      for (const entry of current.entries) {
        const row = el('div', { class: `picker-row${selected.has(entry.name) ? ' sel' : ''}`, title: full(entry.name) },
          el('span', { class: 'nm' }, (entry.dir ? '📁 ' : '📄 ') + entry.name), el('span', { class: 'sz' }, entry.dir ? '' : size(entry.size)));
        if (entry.dir) {
          row.addEventListener('dblclick', () => go(full(entry.name)));
          row.addEventListener('click', () => { if (mode === 'dir') { selected = new Set([entry.name]); render(); } else go(full(entry.name)); });
        } else {
          row.addEventListener('click', (e) => {
            if (multiple && (e.ctrlKey || e.metaKey)) { selected.has(entry.name) ? selected.delete(entry.name) : selected.add(entry.name); }
            else selected = new Set([entry.name]);
            if (mode === 'save') nameBox.value = entry.name;
            render();
          });
          row.addEventListener('dblclick', () => { selected = new Set([entry.name]); if (mode === 'save') nameBox.value = entry.name; accept(); });
        }
        rows.append(row);
      }
      if (current.more) rows.append(el('div', { class: 'picker-row' }, el('span', { class: 'nm small' }, `… ${current.more} more not listed`)));
      if (!current.entries.length) rows.append(el('div', { class: 'picker-row' }, el('span', { class: 'nm small' }, filter && ext ? `no ${ext} files here` : 'empty folder')));
      const names = [...selected];
      chosen.textContent = mode === 'dir' ? (names[0] ? full(names[0]) : current.path) : names.length ? names.join(', ') : '';
      ok.disabled = mode === 'file' && !names.length;
      if (mode === 'any') { ok.textContent = names.length ? 'Open this file' : 'Open this folder'; chosen.textContent = names.length ? full(names[0]) : current.path; }
    };

    const go = async (path) => {
      try {
        const answer = await list(path, mode, filter ? ext : '', showHidden);
        current = answer; pathBox.value = answer.path; error.textContent = answer.error || '';
        selected = new Set(answer.selected && answer.entries.some((e) => e.name === answer.selected) ? [answer.selected] : []);
        if (mode === 'save' && answer.selected) nameBox.value = answer.selected;
        render();
      } catch (problem) { error.textContent = problem.message; }
    };

    const accept = () => {
      if (!current) return;
      if (mode === 'dir') { const n = [...selected][0]; return done(n ? full(n) : current.path); }
      if (mode === 'any') {
        const names = [...selected];
        if (multiple) return done(names.length ? names.map(full) : [current.path]);
        return done(names.length ? full(names[0]) : current.path);
      }
      if (mode === 'save') { const n = nameBox.value.trim(); if (!n) { error.textContent = 'give a file name'; return; } return done(isAbsolute(n) ? n : full(n)); }
      const names = [...selected];
      if (!names.length) return;
      done(multiple ? names.map(full) : full(names[0]));
    };
    ok.addEventListener('click', accept);
    pathBox.addEventListener('keydown', (e) => { if (e.key === 'Enter') go(pathBox.value); });
    nameBox.addEventListener('keydown', (e) => { if (e.key === 'Enter') accept(); });

    const roots = el('select', { title: 'Drives and roots', onchange: (e) => go(e.target.value) });
    const filterBox = el('label', { class: 'small', title: `Show only ${ext} files` },
      el('input', { type: 'checkbox', checked: filter, onchange: (e) => { filter = e.target.checked; go(current?.path); } }), ` only ${ext}`);
    const hiddenBox = el('label', { class: 'small' },
      el('input', { type: 'checkbox', onchange: (e) => { showHidden = e.target.checked; go(current?.path); } }), ' hidden');
    const project = projectFolder();
    const overlay = el('div', { class: 'picker', onmousedown: (e) => { if (e.target === overlay) done(null); } },
      el('div', { class: 'picker-box', role: 'dialog', 'aria-label': title || 'Browse' },
        el('div', { class: 'picker-head' }, el('span', {}, title || (mode === 'dir' ? 'Choose a folder' : mode === 'save' ? 'Save as' : 'Choose a file')),
          el('button', { title: 'Cancel (Esc)', onclick: () => done(null) }, '✕')),
        el('div', { class: 'picker-bar' },
          el('button', { title: 'Up one folder', onclick: () => current?.parent && go(current.parent) }, '↑'),
          el('button', { title: 'Home folder', onclick: () => go(current?.home || '') }, '⌂'),
          project ? el('button', { title: `Project folder: ${project}`, onclick: () => go(project) }, 'Project') : null,
          roots, pathBox),
        rows, error,
        mode === 'save' ? el('div', { class: 'picker-bar' }, el('span', { class: 'small' }, 'File name'), nameBox) : null,
        el('div', { class: 'picker-foot' }, chosen, ext ? filterBox : null, hiddenBox, el('button', { onclick: () => done(null) }, 'Cancel'), ok)));
    top().append(overlay);
    document.addEventListener('keydown', keys, true);
    (async () => {
      await go(start && !isAbsolute(start) && project ? joinPath(project, start) : start || project || '');
      if (current) roots.replaceChildren(el('option', { value: '' }, 'Roots'), ...current.roots.map((r) => el('option', { value: r }, r)));
      rows.focus();
    })();
  });
}

function baseOf(input) {
  const base = input.dataset.base;
  if (!base) return '';
  if (base === 'project') return projectFolder();
  const other = document.querySelector(base);
  const value = other?.value?.trim() || '';
  return value && !isAbsolute(value) ? joinPath(projectFolder(), value) : value;
}

/** Give ``input`` a Browse button (once). */
export function attachBrowse(input) {
  if (input.dataset.browseReady) return;
  input.dataset.browseReady = '1';
  const mode = input.dataset.browse || 'file';
  const button = el('button', { type: 'button', class: 'browse-btn', title: mode === 'dir' ? 'Choose a folder on this computer' : 'Choose a file on this computer' }, 'Browse…');
  button.addEventListener('click', async (event) => {
    event.preventDefault(); event.stopPropagation();
    const base = baseOf(input);
    const multiple = input.hasAttribute('data-multiple');
    const first = (multiple ? input.value.split(',')[0] : input.value).trim();
    const start = first ? (isAbsolute(first) ? first : joinPath(base || projectFolder(), first)) : base;
    const label = input.closest('label')?.firstChild?.textContent?.trim();
    const picked = await pickPath({ mode, ext: input.dataset.ext || '', start, multiple, title: label ? `${label}` : '' });
    if (picked === null) return;
    const shown = (p) => base ? relativeTo(base, p) : p;
    input.value = multiple ? [].concat(picked).map(shown).join(', ') : shown(picked);
    input.dispatchEvent(new Event('input', { bubbles: true }));
    input.dispatchEvent(new Event('change', { bubbles: true }));
  });
  // keep the input and its button on one line, also inside the Lab's <label> grids
  const wrap = el('span', { class: 'browse-wrap' });
  input.replaceWith(wrap);
  wrap.append(input, button);
  // a script that hides the input (input.hidden, style.display) hides the button with it
  const mirror = () => { wrap.hidden = input.hidden || input.style.display === 'none'; button.disabled = input.disabled || input.readOnly; };
  mirror();
  new MutationObserver(mirror).observe(input, { attributes: true, attributeFilter: ['hidden', 'style', 'disabled', 'readonly'] });
}

function scan(root) {
  if (root.matches?.('input[data-browse]')) attachBrowse(root);
  root.querySelectorAll?.('input[data-browse]').forEach(attachBrowse);
}

scan(document.body);
new MutationObserver((changes) => {
  for (const change of changes) for (const node of change.addedNodes) if (node.nodeType === 1) scan(node);
}).observe(document.body, { childList: true, subtree: true });
