// embeddyn Lab: which modules this computer has. The window lists them with ticks (modulelist.js); "Install" keeps the
// choice and fetches what it takes in the background (embeddyn/modules.py). Workspaces of modules that were not chosen
// are not in the Lab. A finished program asks once, when it is first opened.
import { moduleList } from './modulelist.js';
import { setAbsent } from './workspaces.js';

const h = (tag, attrs = {}, ...children) => {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) if (k.startsWith('on')) node[k] = v; else if (v !== undefined && v !== false) node.setAttribute(k, v === true ? '' : v);
  node.append(...children.flat(Infinity).filter(Boolean));
  return node;
};
const LATER = 'embeddynLabModulesLater';
let open = null;

async function call(body) {
  const answer = await fetch('/api/modules', body ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) } : {});
  const read = await answer.json();
  if (!answer.ok) throw new Error(read.error || `The Lab answered ${answer.status}`);
  return read;
}

function close() {
  open?.remove();
  open = null;
}

export async function openModules(first = false) {
  close();
  const body = h('div', { class: 'wl-body' }, h('p', { class: 'note' }, 'Looking at what is here…')), foot = h('div', { class: 'overlay-foot md-foot' });
  const leave = () => { if (first) localStorage.setItem(LATER, '1'); close(); };
  open = h('div', { class: 'overlay', role: 'dialog', 'aria-modal': 'true', 'aria-label': 'Modules', onclick: (event) => { if (event.target === open) leave(); },
    onkeydown: (event) => { if (event.key === 'Escape') { event.stopPropagation(); leave(); } } },
  h('div', { class: 'overlay-box wl-box' }, h('div', { class: 'overlay-head' }, h('b', {}, first ? 'What do you want to do with embeddyn?' : 'Modules'),
    h('button', { type: 'button', class: 'md-close', title: 'Close (Esc)', 'aria-label': 'Close', onclick: leave }, '✕')), body, foot));
  document.body.append(open);
  open.querySelector('.md-close').focus();
  const here = open;
  let status;
  try { status = await call(); } catch (error) { body.replaceChildren(h('p', { class: 'note' }, error.message)); return; }
  if (here !== open) return;
  if (status.work.running) { follow(body, foot); return; }
  const go = h('button', { type: 'button', class: 'primary', onclick: async () => {
    go.disabled = true;
    try { setAbsent((await call({ modules: list.chosen(), remove: remove.checked })).absent); follow(body, foot); } catch (error) { said.textContent = error.message; go.disabled = false; }
  } });
  const remove = h('input', { type: 'checkbox' }), said = h('span', { class: 'md-said', role: 'alert' });
  let list = null;
  const button = () => { if (list) go.textContent = list.wanted().length ? 'Install' : 'Use these'; };
  list = moduleList(status, button, first);
  button();
  body.replaceChildren(list.node);
  foot.replaceChildren(...[h('label', { title: 'Your projects and the Python packages stay' }, remove, 'Remove the downloaded tools of the others'), said,
    first && h('button', { type: 'button', onclick: leave }, 'Later'), go].filter(Boolean));
}

async function follow(body, foot) {
  const log = h('pre', { class: 'ml-log', tabindex: '0', 'aria-label': 'What the installation says' }), wrong = h('ul', { class: 'ml-wrong', hidden: true });
  body.replaceChildren(log, wrong);
  const done = h('button', { type: 'button', class: 'primary', onclick: close }, 'Go on working');
  const state = h('span', { class: 'md-said', role: 'status' }, 'Installing. It goes on when you close this window.');
  foot.replaceChildren(state, done);
  done.focus();
  while (log.isConnected) {
    let now;
    try { now = await call(); } catch (error) { state.textContent = error.message; return; }
    const text = now.work.lines.join('\n');
    if (log.textContent !== text) { log.textContent = text; log.scrollTop = log.scrollHeight; }
    if (!now.work.running) {
      if (!text) log.textContent = 'Nothing had to be fetched.';
      setAbsent(now.absent);
      wrong.hidden = !now.work.wrong.length;
      wrong.replaceChildren(...now.work.wrong.map((line) => h('li', {}, line)));
      state.textContent = now.work.wrong.length ? 'Not everything could be installed.' : 'The modules are ready.';
      done.textContent = 'Close';
      if (now.work.wrong.length) foot.insertBefore(h('button', { type: 'button', onclick: () => openModules() }, 'Back to the list'), done);
      return;
    }
    await new Promise((wake) => setTimeout(wake, 800));
  }
}

document.addEventListener('open-modules', () => openModules());
if (!document.body.dataset.labDetached) {
  call().then((status) => { setAbsent(status.absent); if (status.ask && !localStorage.getItem(LATER)) openModules(true); }).catch(() => {});
}
