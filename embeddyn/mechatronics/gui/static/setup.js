// embeddyn Lab: a workspace tool that sets itself up and starts by itself.
//
// The Lab fetches, installs and builds a tool that is not ready (gui/provision.py) and starts it; the user is not
// asked to run a command. A panel uses three things from here:
//   setupText(status)              "setting up: build it (2/2)" while that goes on, else ''
//   setupNote(status, what)        the sentence for the Setup box, in place of "run this, then Check again"
//   following(name, onStatus)      while a start runs (it may take minutes): the status every 1.5 s, so the step and
//                                  the output are seen to move; returns the function that ends it
//   autoStart(workspace, {status, busy, start, refresh})   opening the workspace starts its tool (see there)
//   startable(status)              whether Start can lead anywhere
import { api } from './store.js';

let installed = false;                                            // an installed program, not a checkout
fetch('/api/health').then((r) => r.json()).then((h) => { installed = Boolean(h.installed); }).catch(() => {});

export function setupText(status) {
  const setup = status?.setup;
  if (!setup) return '';
  const count = setup.of > 1 ? ` (${setup.number}/${setup.of})` : '';
  return setup.waiting ? 'waiting for another set-up…' : `setting up: ${setup.step}${count}…`;
}

const esc = (v) => String(v ?? '').replace(/[&<>'"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', "'": '&#39;', '"': '&quot;' })[c]);

/** An installed Lab builds nothing: its tools come as modules. The sentence that says so, else ''. */
export const asModule = (then = 'press <b>Check again</b>') => installed && `<p class="note">Not installed. Add it under <b>All workspaces</b> › <b>Modules…</b>, then ${then}.</p>` || '';

/** What stands in the Setup box of a tool that is not ready. `needs` names a toolchain the Lab cannot install. */
export function setupNote(status, { toolchain = 'Node 20 or newer', manual = '' } = {}) {
  const missing = status.missing || [];
  if (status.setup) return `<p class="note">The Lab is setting it up: <b>${esc(status.setup.step)}</b>. Its output is under <b>Process output</b>.</p>`;
  if (status.available && !missing.length) return '';
  if (installed) return asModule();
  const lacksToolchain = missing.some((m) => /^(node|python|cargo)/.test(m));
  if (lacksToolchain) return `<p class="note"><span class="danger-text">${esc(toolchain)} is not installed on this computer</span>, and the Lab does not install that. Install it, then press <b>Check again</b>: the rest the Lab does itself.</p>`;
  if (status.auto_setup === false) return `<p class="note">Setting up by itself is switched off (Settings › Running). ${manual ? `By hand: <code>${esc(manual)}</code>, then <b>Check again</b>.` : ''}</p>`;
  return `<p class="note">Not ready yet${missing.length ? ` (${esc(missing.join(', '))})` : ''}. Press <b>Start</b>: the Lab fetches, installs and builds what is missing, then starts it. The first time takes a few minutes. If that cannot be done on this computer, the message says what is missing${manual ? `; by hand it is <code>${esc(manual)}</code>` : ''}.</p>`;
}

export function following(name, onStatus, every = 1500) {
  let over = false;
  const timer = setInterval(async () => {
    try { const status = await api(name); if (!over) onStatus(status); } catch { /* the start itself reports */ }
  }, every);
  return () => { over = true; clearInterval(timer); };
}

// Tools the user stopped stay stopped: also after a reload and in another window of this Lab, so it is kept in the
// browser's storage (per address, so two Labs do not share it).
const KEY = 'embeddynLabStopped';
const stoppedNow = () => { try { return new Set(JSON.parse(localStorage.getItem(KEY) || '[]')); } catch { return new Set(); } };
export const userStopped = (workspace, value = true) => {
  const all = stoppedNow();
  if (value) all.add(workspace); else all.delete(workspace);
  try { localStorage.setItem(KEY, JSON.stringify([...all])); } catch { /* private mode: then for this page only */ }
};

/** Whether pressing Start can lead anywhere: not when a toolchain is missing (the Lab does not install Node or
 *  Python), and not when setting up is switched off and something is still to be set up. */
export function startable(status) {
  if (!status) return false;
  const missing = status.missing || [];
  if (missing.some((m) => /^(node|python|cargo|a pyontrust)/.test(m))) return false;
  return !(status.auto_setup === false && (status.available === false || missing.length > 0));
}

/** Opening a workspace starts its tool, unless: it runs or is being set up already, the user stopped it, starting
 *  cannot work (startable), or the Lab was told not to start tools by itself (Settings › Running, --no-services).
 *  It is tried once: a tool that cannot start says why in its panel, and is not started again with the same error at
 *  every visit; after it has run, a later visit may start it again.
 *  While a set-up runs that someone else began (the Lab's own start), the panel is refreshed so the step is seen. */
export function autoStart(workspace, { status, busy, start, refresh }) {
  let tried = false, waiting;
  document.addEventListener('workspace', (event) => {
    clearTimeout(waiting);                   // another workspace was opened, or this one again
    if (event.detail !== workspace) return;
    let left = 60;
    const look = () => {                     // after the panel's own refresh has the status
      const now = status();
      if (!now) {                            // a busy drive can take seconds to answer
        if (left--) waiting = setTimeout(look, 500);
        return;
      }
      if (now.running) { tried = false; return; }
      if (now.setup || now.starting || busy()) return;
      if (tried || now.auto_start === false || stoppedNow().has(workspace) || !startable(now)) return;
      tried = true;
      start();
    };
    waiting = setTimeout(look, 700);
  });
  setInterval(() => {
    const now = status();
    if (now?.setup && !busy() && !document.hidden && document.getElementById(`ws-${workspace === 'uidesign' ? 'ui' : workspace}`)?.classList.contains('active')) refresh();
  }, 2000);
}
