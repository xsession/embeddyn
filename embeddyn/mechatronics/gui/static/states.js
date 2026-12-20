// embeddyn Lab: the States workspace. The editor of CHSM (externals/chsm), served by the Lab itself under /chsm/
// (gui/server.py, statechart/live.py), in a frame of the same origin.
import { placeNode, uniqueNodeId } from './ops.js';
import { api, labTheme, state, toast } from './store.js';
import { showWorkspace } from './studio.js';

const $ = (id) => document.getElementById(id), frame = $('states-frame');
const editor = () => frame.contentWindow?.editor;

async function open(path = '') {
  if (frame.dataset.open && !path) return;
  const answer = await fetch('/chsm/');
  const there = answer.ok;
  $('st-empty').classList.toggle('hidden', there);
  frame.classList.toggle('hidden', !there);
  for (const id of ['st-part', 'st-live', 'st-window']) $(id).disabled = !there;
  if (!there) { $('st-empty').firstElementChild.textContent = (await answer.json()).error; return; }
  frame.dataset.open = '1';
  frame.src = `/chsm/?theme=${labTheme()}${path ? `&open=${encodeURIComponent(path)}` : ''}`;
}

/** Shows a drawing in the workspace. */
export async function openStates(path) {
  showWorkspace('states');
  await open(path);
}

/** The drawing as it is, saved; what goes wrong is told by the editor. */
async function saved() {
  const e = editor();
  if (!e) return '';
  if (e.dirty || !e.path) await e.guard(() => e.save());
  if (!e.path || e.dirty) toast('Save the drawing first', true);
  return e.dirty ? '' : e.path;
}

async function addToSchematic() {
  const path = await saved();
  if (!path) return;
  if (!state.graph) { toast('Open or begin a project first', true); return; }
  try {
    const id = uniqueNodeId(editor().name.toLowerCase().replace(/\W/g, '_').replace(/^(?=[^a-z])/, 'm'));
    const made = await api('states/part', { path, id, root: state.graph.root, signals: state.graph.signals });
    showWorkspace('design');
    const below = Math.max(0, ...state.graph.nodes.map((n) => n.y + 40 + 18 * (n.ports?.length || 0)));
    await placeNode(made, 200, below + 40, editor().name);
  } catch (error) { toast(error.message, true); }
}

async function follow() {
  const e = editor();
  if (!e) return;
  await e.guard(() => e.panels.follow('run', { topic: '' }));
}

function init() {
  $('st-part').onclick = addToSchematic;
  $('st-live').onclick = follow;
  $('st-window').onclick = () => window.open(`/chsm/?theme=${labTheme()}${editor()?.path ? `&open=${encodeURIComponent(editor().path)}` : ''}`, '_blank', 'noopener');
  document.addEventListener('workspace', (e) => { if (e.detail === 'states') open().catch((error) => toast(error.message, true)); });
  if ($('ws-states').classList.contains('active')) open();
}

init();
