// embeddyn Lab: a workspace tool that sets itself up and starts by itself.
//
// The Lab fetches, installs and builds a tool that is not ready (gui/provision.py) and starts it; the user is not
// asked to run a command. A panel uses three things from here:
//   setupText(status)              "setting up: build it (2/2)" while that goes on, else ''
//   setupNote(status, what)        the sentence for the Setup box, in place of "run this, then Check again"
//   following(name, onStatus)      while a start runs (it may take minutes): the status every 1.5 s, so the step and
//                                  the output are seen to move; returns the function that ends it
//   autoStart(workspace, ready, start)   opening the workspace starts its tool, unless the user stopped it here
import { api } from './store.js';

export function setupText(status) {
  const setup = status?.setup;
  if (!setup) return '';
  const count = setup.of > 1 ? ` (${setup.number}/${setup.of})` : '';
  return setup.waiting ? 'waiting for another set-up…' : `setting up: ${setup.step}${count}…`;
}

const esc = (v) => String(v ?? '').replace(/[&<>'"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', "'": '&#39;', '"': '&quot;' })[c]);

/** What stands in the Setup box of a tool that is not ready. `needs` names a toolchain the Lab cannot install. */
export function setupNote(status, { toolchain = 'Node 20 or newer', manual = '' } = {}) {
  const missing = status.missing || [];
  if (status.setup) return `<p class="note">The Lab is setting it up: <b>${esc(status.setup.step)}</b>. Its output is under <b>Process output</b>.</p>`;
  if (status.available && !missing.length) return '';
  const lacksToolchain = missing.some((m) => /^(node|python|cargo)/.test(m));
  if (lacksToolchain) return `<p class="note"><span class="danger-text">${esc(toolchain)} is not installed on this computer</span>, and the Lab does not install that. Install it, then press <b>Check again</b>: the rest the Lab does itself.</p>`;
  if (status.auto_setup === false) return `<p class="note">Setting up by itself is switched off (Settings › Running). ${manual ? `By hand: <code>${esc(manual)}</code>, then <b>Check again</b>.` : ''}</p>`;
  return `<p class="note">Not ready yet${missing.length ? ` (${esc(missing.join(', '))})` : ''}. Press <b>Start</b>: the Lab fetches, installs and builds what is missing, then starts it. The first time takes a few minutes.</p>`;
}

export function following(name, onStatus, every = 1500) {
  let over = false;
  const timer = setInterval(async () => {
    try { const status = await api(name); if (!over) onStatus(status); } catch { /* the start itself reports */ }
  }, every);
  return () => { over = true; clearInterval(timer); };
}

const stopped = new Set();                 // tools the user stopped in this page: those stay stopped
export const userStopped = (workspace, value = true) => { if (value) stopped.add(workspace); else stopped.delete(workspace); };

/** Opening a workspace starts its tool. `ready()` says whether a start makes sense now (known status, not running,
 *  not busy); a tool the user stopped by hand is left alone until Start is pressed. */
export function autoStart(workspace, ready, start) {
  const tried = { at: 0 };
  document.addEventListener('workspace', (event) => {
    if (event.detail !== workspace) return;
    setTimeout(() => {                       // after the panel's own refresh has the status
      if (stopped.has(workspace) || !ready() || Date.now() - tried.at < 60000) return;
      tried.at = Date.now();
      start();
    }, 700);
  });
}
