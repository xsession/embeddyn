// embeddyn Lab: the links between the Lab and the tools it frames, in both directions and in one form.
//
// A framed tool posts {type: 'embeddyn:link', link: {ws: 'loader', file: '/…/design.bit', part: 'xc7a35t…'}} to the Lab,
// and the Lab opens it (harness.js openLabLink knows every kind). A message counts only when it comes from the window
// AND the address of a tool the Lab itself put into that frame. A link opens and selects; it never starts a programming,
// never writes a file and never changes the project.
//
// The Connections window (status bar) shows every tool and what the open project links to in each.
import { openLabLink } from './harness.js';
import { linkedNodes, STATES, showNode } from './pins.js';
import { api, on, showModal, state, toast } from './store.js';
import { showWorkspace } from './studio.js';

const $ = (id) => document.getElementById(id);
export const FRAMES = { pins: 'pins-frame', hdl: 'hdl-frame', harness: 'harness-frame', uidesign: 'ui-frame', probe: 'probe-frame', loader: 'loader-frame', bench: 'tb-frame', sdr: 'sdr-frame' };
const FIELDS = ['app', 'ws', 'node', 'connector', 'pin', 'file', 'part', 'board', 'project', 'mcu', 'label'];

/** The tool a message comes from, or '' when it is not one the Lab shows. */
export function senderOf(event) {
  for (const [tool, id] of Object.entries(FRAMES)) {
    const frame = $(id);
    if (!frame?.contentWindow || event.source !== frame.contentWindow || !/^http/.test(frame.src)) continue;
    return event.origin === new URL(frame.src).origin ? tool : '';
  }
  return '';
}

/** A link reduced to the fields the Lab knows, each a short text. */
export function cleanLink(link) {
  if (!link || typeof link !== 'object') return null;
  const kept = Object.fromEntries(FIELDS.filter((k) => ['string', 'number'].includes(typeof link[k]) && String(link[k]).length < 4096).map((k) => [k, String(link[k])]));
  return kept.ws || kept.board ? kept : null;
}

window.addEventListener('message', (event) => {
  if (event.data?.type !== 'embeddyn:link' || !senderOf(event)) return;
  const link = cleanLink(event.data.link);
  if (link) openLabLink(link).catch((error) => toast(error.message, true));
});

// -- Connections --------------------------------------------------------------------------------------------------
const h = (tag, attrs = {}, ...children) => {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) if (k.startsWith('on')) node[k] = v; else if (v !== undefined && v !== false) node.setAttribute(k, v);
  node.append(...children.filter((c) => c !== null && c !== undefined && c !== false));
  return node;
};
const go = (work) => { $('modal-close').click(); work(); };

/** What the open project has in each tool: [tool, the thing, how it stands, good | warning | '', open()]. */
async function projectLinks(tools) {
  if (!state.graph) return [];
  const rows = [], nodes = state.graph.nodes || [], byId = Object.fromEntries(tools.map((t) => [t.id, t]));
  const pins = await linkedNodes().catch(() => ({ nodes: [] }));
  for (const n of pins.nodes.filter((x) => x.signals)) {
    const good = n.rows.filter((r) => r.state === 'ok').length, bad = n.rows.filter((r) => ['moved', 'taken', 'function', 'missing'].includes(r.state));
    const text = !pins.running ? `${n.signals} pin signals${n.planned ? ', has a plan' : ''}; start the pin configurator to compare` : n.problem ? n.problem
      : !n.rows.length ? `no chip package for ${n.mcu || 'this chip'}` : `${good} of ${n.rows.length} signals agree with the plan${bad.length ? `; ${bad.map((r) => `${r.name} ${STATES[r.state][0]}`).join(', ')}` : ''}`;
    rows.push(['pins', `${n.label}${n.mcu ? ` (${n.mcu})` : ''}`, text, bad.length || n.problem ? 'warning' : good && good === n.rows.length ? 'ok' : '', () => showNode(n.node)]);
  }
  for (const n of nodes) {
    const design = n.spec?.options?.fpga?.design, data = byId.hdl?.status?.data;
    if (design) {
      const inside = data && design.startsWith(`${data}/`) && design.includes('/emulation/');
      const project = inside ? `${design.slice(data.length + 1).split('/emulation/')[0]}/project.ohdl.json` : '';
      rows.push(['hdl', `${n.label || n.id}: FPGA design`, project || `${design.split('/').pop()} (not a project of the designer)`, project ? 'ok' : '',
        project ? () => openLabLink({ ws: 'hdl', project }) : null]);
    }
    const chart = Object.values(n.spec?.options?.parameters || {}).find((v) => /\.(chsm|drawio|html)$/.test(String(v)));
    if (chart) rows.push(['states', n.label || n.id, String(chart).split('/').pop(), 'ok', async () => (await import('./states.js')).openStates(/^([/]|[A-Z]:)/.test(chart) ? chart : `${state.graph.root}/${chart}`)]);
  }
  const chosen = Object.keys(state.graph.extra?.metadata?.harness?.connectors || {}).length;
  if (chosen) rows.push(['harness', 'Board connectors', `${chosen} with a plug, contact or wire chosen`, 'ok', () => openLabLink({ ws: 'harness' })]);
  return rows;
}

export async function showConnections() {
  const body = h('div', { class: 'links-box' }, h('p', { class: 'note' }, 'Asking the tools…'));
  showModal('Connections', body);
  let tools;
  const paint = async () => {
    tools = (await api('v1/tools')).tools;
    const links = await projectLinks(tools);
    const title = (id) => tools.find((t) => t.id === id)?.title || { states: 'State machine editor' }[id] || id;
    const act = (tool, action, button) => async () => {
      button.disabled = true;
      button.textContent = '…';
      try { await api(`${tool.id}/${action}`, {}); } catch (error) { toast(`${tool.title}: ${error.message}`, true); }
      await paint();
    };
    body.replaceChildren(
      h('h4', {}, 'This project'),
      links.length ? h('table', { class: 'links-table' }, ...links.map(([tool, what, text, grade, open]) => h('tr', {},
        h('td', {}, h('b', {}, what)), h('td', { class: grade === 'warning' ? 'danger-text' : '' }, text), h('td', { class: 'small' }, title(tool)),
        h('td', {}, open ? h('button', { onclick: () => go(open), title: `Open it in ${title(tool)}` }, 'Open') : ''))))
        : h('p', { class: 'note' }, state.graph ? 'Nothing in this project is linked to a tool yet. A board with firmware brings its pins, an FPGA its HDL project, a board with connectors its harness.' : 'Open a project first.'),
      h('h4', {}, 'Tools'),
      h('table', { class: 'links-table' }, ...tools.map((tool) => {
        const s = tool.status || {}, ready = s.available && !(s.missing || []).length;
        const button = h('button', { disabled: !s.running && !ready }, s.running ? 'Stop' : 'Start');
        button.onclick = act(tool, s.running ? 'stop' : 'start', button);
        return h('tr', {}, h('td', {}, h('b', {}, tool.title), ' ', h('span', { class: 'small' }, s.version ? `v${s.version}` : '')),
          h('td', {}, h('span', { class: `pill ${s.running ? 'ok' : ready ? '' : 'err'}` }, s.running ? 'running' : ready ? 'stopped' : s.available ? 'setup needed' : 'not found'),
            ' ', h('span', { class: 'small' }, s.error || (s.missing || []).join(', '))),
          h('td', { class: 'small' }, tool.facets.join(', ')), h('td', {}, button, ' ', h('button', { onclick: () => go(() => showWorkspace(tool.workspace)) }, 'Open')));
      })));
  };
  try { await paint(); } catch (error) { body.replaceChildren(h('p', { class: 'note danger-text' }, error.message)); }
}

$('sb-links').onclick = showConnections;
on('graph-loaded', () => { $('sb-links').title = 'Connections: the tools and what this project links to in each'; });
