// embeddyn Lab: the AI assistant (embeddyn/agents/assistant.py): a panel at the right with the conversation, and its card in Settings:
// which model answers. The assistant edits the open project; its edits of one question are one step for Undo.
import { amend, api, emit, markDirty, on, secondary, state, toast } from './store.js';
import { pickPath } from './browse.js';

function h(tag, attrs = {}, ...children) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v === undefined || v === null || v === false) continue;
    if (k.startsWith('on')) e.addEventListener(k.slice(2), v);
    else if (k === 'class') e.className = v;
    else if (k in e && k !== 'list') e[k] = v;
    else e.setAttribute(k, v);
  }
  e.append(...children.filter((c) => c !== null && c !== undefined && c !== false));
  return e;
}
const $ = (id) => document.getElementById(id);
const ai = (body) => api('ai', body);
const gigabytes = (n) => (n >= 1e9 ? `${(n / 1e9).toFixed(1)} GB` : `${Math.round(n / 1e6)} MB`);

// -- the conversation ------------------------------------------------------------------------------------------------
const READY = [
  ['Explain this project', 'Explain this project: what it simulates, what its parts do, and how they are connected. Change nothing.'],
  ['Check the wiring', 'Check the project and its wiring. If something is wrong or missing, tell me what and why, and repair what is clearly wrong.'],
  ['Why did the run fail?', 'Look at the last run. If it failed, find the reason and repair it. If it did not fail, tell me what looks wrong in it, if anything.'],
  ['What do the results say?', 'Read the last run and tell me what it shows, with the numbers that matter. If there is none, run the project first.'],
];
let settings = null, version = 0, graphVersion = 0, timer = null, working = false;
let base = null, taken = false, refused = false;       // the project as the assistant knows it; whether this question changed it already
const shown = new Map();                               // entry id -> its element

const panel = h('aside', { id: 'ai-panel', hidden: true, 'aria-label': 'AI assistant' });
const list = h('div', { class: 'ai-list', role: 'log', 'aria-live': 'off' });
const box = h('textarea', { rows: 3, placeholder: 'Ask, or say what to build…   (Enter sends, Shift+Enter: new line)', 'aria-label': 'Question to the assistant',
  onkeydown: (e) => { e.stopPropagation(); if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); ask(box.value); } } });
const send = h('button', { class: 'primary', onclick: () => (working ? halt() : ask(box.value)) }, 'Send');
const model = h('button', { class: 'ai-model', title: 'Which model answers: Settings › AI assistant', onclick: openSettings }, '');
const conflict = h('div', { class: 'ai-conflict', hidden: true });
panel.append(
  h('div', { class: 'ai-head' }, h('b', {}, 'Assistant'), model, h('span', { class: 'spacer' }),
    h('button', { title: 'Begin a new conversation', onclick: clear }, 'New'), h('button', { title: 'Close', 'aria-label': 'Close the assistant', onclick: () => open(false) }, '✕')),
  list, conflict, h('div', { class: 'ai-ask' }, box, send));

function open(yes = panel.hidden) {
  panel.hidden = !yes;
  panel.style.setProperty('--ai-top', `${$('toolbar').getBoundingClientRect().bottom}px`);
  $('btn-ai').classList.toggle('active', yes);
  document.body.classList.toggle('ai-open', yes);
  window.dispatchEvent(new Event('resize'));
  if (yes) { box.focus(); loadModel(); poll(); }
}

async function loadModel() {
  try { settings = await ai({ do: 'settings' }); } catch (error) { toast(error.message, true); return; }
  const name = { network: settings.net_model || 'local server', ollama: settings.ollama_model || 'Ollama', claude: settings.claude_model,
    llamacpp: (settings.llama_model || 'own llama.cpp').split('/').pop().replace(/\.gguf$/i, '') }[settings.provider];
  model.textContent = name || 'no model chosen';
  if (!shown.size) welcome();
}

function welcome() {
  const off = settings?.provider === 'off';
  list.replaceChildren(h('div', { class: 'ai-welcome' },
    off ? h('p', {}, 'Choose first which model answers: one on this computer (LM Studio, Ollama, or llama.cpp run by the Lab), or Claude.')
      : h('p', {}, 'It can explain the open project, find and wire parts, run it and read the results. Undo takes back what it changed.'),
    off ? h('button', { class: 'primary', onclick: openSettings }, 'Choose a model') : h('div', { class: 'ai-ready' }, ...READY.map(([name, text]) => h('button', { onclick: () => ask(text) }, name)))));
}

async function ask(text) {
  if (working || !text.trim()) return;
  try {
    await ai({ do: 'ask', text, graph: state.graph });
  } catch (error) { toast(error.message, true); return; }
  box.value = '';
  base = JSON.stringify(state.graph); taken = false; refused = false; waiting = null; conflict.hidden = true;
  setWorking(true);
  poll();
}
const halt = () => ai({ do: 'stop' }).catch((error) => toast(error.message, true));
async function clear() {
  try { take(await ai({ do: 'clear' })); } catch (error) { toast(error.message, true); }
}

function setWorking(yes) {
  working = yes;
  send.textContent = yes ? 'Stop' : 'Send';
  send.classList.toggle('primary', !yes);
}

async function poll() {
  clearTimeout(timer);
  timer = null;
  let next = 0;
  try {
    const news = await ai({ do: 'poll', since: version, graph_since: graphVersion });
    take(news);
    next = news.working ? 350 : 0;
  } catch { next = working ? 2000 : 0; }
  if (next && !timer) timer = setTimeout(poll, next);
}

function take(news) {
  const down = list.scrollHeight - list.scrollTop - list.clientHeight < 60;
  if (news.fresh) { list.replaceChildren(); shown.clear(); conflict.hidden = true; }
  if (news.graph && base === null && news.working) base = '';      // the page was loaded again in the middle: ask before the project is replaced
  if (news.graph && base !== null) { waiting = null; offer(news.graph); }
  graphVersion = news.graph_version;
  for (const entry of news.entries) draw(entry);
  version = news.version;
  setWorking(news.working);
  if (!shown.size && settings) welcome();
  if (down) list.scrollTop = list.scrollHeight;
}

const typing = () => { const a = document.activeElement; return Boolean(a && !panel.contains(a) && a.matches('input:not([type=checkbox], [type=range]), textarea, select, [contenteditable=true]')); };
let waiting = null;                                    // an edit that came while the user typed: a field that is drawn again loses what is in it
setInterval(() => { if (waiting && !typing()) { const graph = waiting; waiting = null; offer(graph); } }, 250);      // no focus event: the field is often gone before it could tell

/** The assistant changed the project: show it, unless the user changed it too since the question. */
function offer(graph) {
  if (refused) return;
  if (typing()) {                                     // the button takes the focus out of the field, and that shows the edit
    waiting = graph;
    conflict.hidden = false;
    conflict.replaceChildren(h('span', {}, 'The assistant changed the project: you see it when you leave the field you are in.'), h('button', {}, 'Show it'));
    return;
  }
  conflict.hidden = true;
  if (JSON.stringify(state.graph) === base) return use(graph);
  conflict.hidden = false;
  conflict.replaceChildren(h('span', {}, 'You changed the project while the assistant worked on it.'),
    h('button', { onclick: () => { conflict.hidden = true; taken = false; use(graph); } }, 'Take its version'),
    h('button', { onclick: () => { conflict.hidden = true; refused = true; } }, 'Keep mine'));
}
function use(graph) {
  const change = () => {
    state.graph = graph;
    if (state.selection?.type === 'node' && !graph.nodes.some((n) => n.id === state.selection.id)) state.selection = null;
    markDirty();
  };
  if (taken) amend(change); else change();
  taken = true;
  base = JSON.stringify(state.graph);
  emit('selection');
}

const TOOL_WORDS = { skill: 'reads the skill', docs_search: 'searches the documentation', docs_read: 'reads the documentation', project_show: 'looks at the project', project_set: 'changes the project’s settings',
  project_check: 'checks the project', project_undo: 'takes a change back', part_search: 'searches parts', part_info: 'reads about the part', part_add: 'adds', part_set: 'changes', part_remove: 'removes',
  connect: 'connects', disconnect: 'disconnects', run: 'runs the project', read_run: 'reads the run', run_list: 'looks through the runs', run_compare: 'compares two runs' };
function toolLine(entry) {
  let given = {};
  try { given = JSON.parse(entry.arguments); } catch { /* shown as it came */ }
  const what = given.source && given.target ? `${given.source} → ${given.target}` : given.name || given.part || given.id || given.query || given.target || given.page || '';
  return `${TOOL_WORDS[entry.name] || entry.name} ${typeof what === 'string' ? what : ''}`.trim();
}

/** Text of a model as elements: paragraphs, lists, tables, code. Nothing of it is ever read as HTML. */
function prose(text) {
  const out = h('div', { class: 'ai-prose' });
  const inline = (line) => line.split(/(`[^`]+`|\*\*[^*]+\*\*)/).filter(Boolean).map((p) => (p.length > 2 && p[0] === '`' ? h('code', {}, p.slice(1, -1))
    : p.length > 4 && p.startsWith('**') && p.endsWith('**') ? h('b', {}, p.slice(2, -2)) : p));
  const cells = (line) => line.trim().replace(/^\||\|$/g, '').split('|').map((c) => c.trim());
  const lines = text.split('\n');
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    if (/^\s*```/.test(line)) {
      const code = [];
      while (++i < lines.length && !/^\s*```/.test(lines[i])) code.push(lines[i]);
      out.append(h('pre', {}, code.join('\n')));
    } else if (/^\s*\|/.test(line) && /^\s*\|[\s:|-]+$/.test(lines[i + 1] || '')) {
      const table = h('table', {}, h('tr', {}, ...cells(line).map((c) => h('th', {}, ...inline(c)))));
      for (i += 2; i < lines.length && /^\s*\|/.test(lines[i]); i++) table.append(h('tr', {}, ...cells(lines[i]).map((c) => h('td', {}, ...inline(c)))));
      i--;
      out.append(h('div', { class: 'ai-table' }, table));
    } else if (/^\s*([-*•]|\d+[.)])\s+/.test(line)) {
      const tag = /^\s*\d/.test(line) ? 'ol' : 'ul';
      let block = out.lastElementChild;
      if (block?.tagName.toLowerCase() !== tag) out.append(block = h(tag, tag === 'ol' ? { start: parseInt(line, 10) || 1 } : {}));
      block.append(h('li', {}, ...inline(line.replace(/^\s*([-*•]|\d+[.)])\s+/, ''))));
    } else if (/^#{1,6}\s/.test(line)) out.append(h('h4', {}, ...inline(line.replace(/^#+\s/, ''))));
    else if (line.trim()) out.append(h('p', {}, ...inline(line)));
  }
  return out;
}

function draw(entry) {
  let element;
  if (entry.kind === 'user') element = h('div', { class: 'ai-user' }, entry.text);
  else if (entry.kind === 'assistant') {
    const was = shown.get(entry.id)?.querySelector('details')?.open;
    const busy = entry.state === 'writing';
    element = h('div', { class: 'ai-answer' },
      entry.thinking ? h('details', { open: Boolean(was) }, h('summary', {}, busy && !entry.text ? 'thinking…' : `thought${entry.seconds ? ` for ${entry.seconds} s` : ''}`), h('div', { class: 'ai-thought' }, entry.thinking)) : busy && !entry.text ? h('span', { class: 'ai-wait' }, 'reading…') : null,
      entry.text ? prose(entry.text) : null);
  } else if (entry.kind === 'tool') {
    const was = shown.get(entry.id)?.open;
    let result = entry.result || '';
    try { result = JSON.stringify(JSON.parse(result), null, 1); } catch { /* cut off: as it is */ }
    element = h('details', { class: `ai-tool ${entry.state}`, open: Boolean(was) }, h('summary', {}, h('i', { 'aria-hidden': 'true' }, { running: '…', done: '✓', failed: '✕' }[entry.state]), ` ${toolLine(entry)}`),
      h('pre', {}, `${entry.name} ${entry.arguments}\n\n${result}`));
  } else if (entry.kind === 'run') {
    element = h('div', { class: 'ai-note' }, `run ${entry.session}`);
    if (!shown.has(entry.id) && working) emit('follow-run', entry.session);
  } else element = h('div', { class: entry.kind === 'problem' ? 'ai-problem' : 'ai-note' }, entry.text);
  const old = shown.get(entry.id);
  if (old) old.replaceWith(element); else { if (!shown.size) list.replaceChildren(); list.append(element); }
  shown.set(entry.id, element);
}

// -- the settings card -----------------------------------------------------------------------------------------------
const PROVIDERS = [
  ['network', 'LM Studio or another server', 'Any server that speaks like OpenAI’s: LM Studio, llama.cpp, vLLM. On this computer or in the network.'],
  ['llamacpp', 'Run by the Lab', 'llama.cpp, started and stopped by the Lab with a model file of yours. Nothing leaves this computer.'],
  ['ollama', 'Ollama', 'A model of an Ollama server.'],
  ['claude', 'Claude', 'Anthropic’s models. Your questions and the open project are sent to Anthropic. Needs an API key.'],
  ['off', 'Off', 'No assistant.'],
];
let looked = false;
let edits = {}, found = {}, engine = null, builds = null, engineTimer = null, answer = null;
const value = (key) => (key in edits ? edits[key] : settings[key]);
const set = (key, v) => { edits[key] = v; const b = $('ai-save'); if (b) b.disabled = false; };

function openSettings() {
  document.querySelector('#activity [data-ws=settings]')?.click();
  if (!document.querySelector('#activity [data-ws=settings]')) $('btn-settings').click();
  setTimeout(() => $('aiSettings').scrollIntoView({ block: 'start' }), 50);
}

const text = (key, more = {}) => h('input', { 'data-ai': key, spellcheck: 'false', class: 'grow', value: value(key) ?? '', oninput: (e) => set(key, e.target.value), ...more });
const number = (key, more = {}) => h('input', { 'data-ai': key, type: 'number', class: 'ls-num', value: value(key) ?? '', oninput: (e) => set(key, e.target.value === '' ? null : Number(e.target.value)), ...more });
const row = (name, field, note) => h('div', { class: 'ls-row' }, h('label', {}, name), h('div', { class: 'ls-field' }, ...[field].flat()), note ? h('small', { class: 'ls-note' }, note) : null);
const secret = (key, name, note) => row(name, [h('input', { type: 'password', autocomplete: 'off', 'data-ai': key, class: 'grow', placeholder: settings[`${key}_saved`] ? 'saved; type a new one to replace it' : 'none',
  value: edits[key] || '', oninput: (e) => set(key, e.target.value) }), settings[`${key}_saved`] ? h('button', { onclick: () => { edits[key] = null; save(); } }, 'Remove') : null], note);

function modelRow(key, provider) {
  const options = found[provider] || [];
  const now = value(key) || '';
  return row('Model', [h('select', { 'data-ai': key, class: 'grow', onchange: (e) => set(key, e.target.value) },
    h('option', { value: '', selected: !now }, 'the one that is loaded'), ...(now && !options.some((m) => m.id === now) ? [h('option', { value: now, selected: true }, now)] : []),
    ...options.map((m) => h('option', { value: m.id, selected: m.id === now }, `${m.id}${m.loaded ? ` · loaded${m.context ? `, context ${m.context}` : ''}` : ''}`))),
    h('button', { onclick: () => findModels(provider) }, 'Look for models')], found[`${provider}-problem`] || (provider === 'network' ? 'Load it with a context of 32768 or more, and choose one that can use tools, such as Qwen3.8 27B.' : 'Choose one that can use tools, such as a Qwen.'));
}
async function findModels(provider) {
  found[`${provider}-problem`] = '';
  try {
    found[provider] = (await ai({ do: 'models', values: { provider, net_url: value('net_url'), ollama_url: value('ollama_url') } })).models;
    if (!found[provider].length) found[`${provider}-problem`] = 'The server answers, but it has no model.';
  } catch (error) {
    found[`${provider}-problem`] = error.message;
    const near = provider === 'network' && !looked ? (looked = true, await ai({ do: 'nearby' }).catch(() => null)) : null;      // one at another port of this computer
    if (near?.servers.length) { set('net_url', near.servers[0]); return findModels(provider); }
  }
  render();
}

function own() {
  if (!engine) return [h('p', { class: 'note' }, 'Looking…')];
  const load = engine.download, busy = load?.state === 'running', run = engine.server;
  const get = async (body) => { try { engine = await ai(body); follow(); render(); } catch (error) { toast(error.message, true); } };
  return [
    h('section', { class: 'ls-group' }, h('h3', {}, '1. llama.cpp'),
      row('Program', [text('llama_binary', { placeholder: engine.binary || 'none yet: get a build below, or choose your own llama-server' }),
        h('button', { onclick: async () => { const p = await pickPath({ mode: 'file', title: 'llama-server', start: '/' }); if (p) { set('llama_binary', p); render(); } } }, 'Browse…')],
      engine.engines.length ? `Downloaded: ${engine.engines.map((e) => `${e.build} ${e.variant}`).join(', ')}` : 'Empty: a downloaded build, or the llama-server on the PATH.'),
      row('Get a build', builds ? [h('select', { id: 'ai-build', class: 'grow' }, ...builds.assets.map((a) => h('option', { value: a.name }, `${a.variant} · ${gigabytes(a.size)} · ${a.about}`))),
        h('button', { disabled: busy || !builds.assets.length, onclick: () => get({ do: 'llama-get-engine', name: $('ai-build').value }) }, 'Download')]
        : h('button', { onclick: async () => { try { builds = await ai({ do: 'llama-builds' }); render(); } catch (error) { toast(error.message, true); } } }, 'Show the builds on GitHub'),
      builds ? `llama.cpp ${builds.build} from github.com/ggml-org/llama.cpp` : null)),
    h('section', { class: 'ls-group' }, h('h3', {}, '2. Model'),
      row('Folder', [text('models_dir', { placeholder: engine.models_dir, onchange: lookEngine }), h('button', { onclick: async () => { const p = await pickPath({ mode: 'dir', title: 'Folder of the models', start: value('models_dir') || engine.models_dir }); if (p) { set('models_dir', p); await lookEngine(); } } }, 'Browse…')],
        'The folder of LM Studio’s models works too.'),
      row('Model file', h('select', { 'data-ai': 'llama_model', class: 'grow', onchange: (e) => set('llama_model', e.target.value) }, h('option', { value: '' }, engine.models.length ? 'choose…' : 'no .gguf file in the folder'),
        ...engine.models.map((m) => h('option', { value: m.name, selected: m.name === value('llama_model') }, `${m.name} · ${gigabytes(m.size)}`)))),
      row('Get a model', [h('input', { id: 'ai-model-url', class: 'grow', spellcheck: 'false', placeholder: 'https address of a .gguf file' }),
        h('button', { disabled: busy, onclick: () => get({ do: 'llama-get-model', url: $('ai-model-url').value.trim() }) }, 'Download')], 'Saved settings decide the folder.'),
      row('Suggested', engine.presets.map((p) => h('button', { disabled: busy || engine.models.some((m) => m.name.endsWith(p.file)), title: `${p.file} from huggingface.co: ${p.about}`,
        onclick: () => { $('ai-model-url').value = p.url; } }, `${p.name} · ${gigabytes(p.size)}`)), 'Puts its address into the field above.'),
      load ? h('div', { class: `ai-load ${load.state}` }, h('span', {}, `${load.label}: ${{ running: `${gigabytes(load.got)}${load.size ? ` of ${gigabytes(load.size)}` : ''}`, done: 'done', failed: load.problem, cancelled: 'cancelled; it goes on where it stopped' }[load.state]}`),
        busy ? h('progress', { max: load.size || 1, value: load.size ? load.got : 0 }) : null, busy ? h('button', { onclick: () => get({ do: 'llama-cancel' }) }, 'Cancel') : null) : null),
    h('section', { class: 'ls-group' }, h('h3', {}, '3. Server'),
      row('State', [h('span', { class: `pill ${run.state === 'ready' ? 'running' : 'idle'}` }, { ready: 'running', loading: 'loading', stopped: 'stopped' }[run.state]), run.model,
        run.state === 'stopped' ? h('button', { onclick: startServer }, 'Start') : h('button', { onclick: () => get({ do: 'llama-stop' }) }, 'Stop')], run.problem || null),
      row('Port', number('llama_port')),
      row('Layers on the graphics card', number('llama_gpu_layers', { placeholder: 'all that fit' })),
      row('More arguments', text('llama_args', { placeholder: 'e.g. --flash-attn on' })),
      row('Start by itself', h('input', { type: 'checkbox', checked: Boolean(value('llama_autostart')), onchange: (e) => set('llama_autostart', e.target.checked) }), 'With the first question. It ends with the Lab.'),
      engine.log.length ? h('details', { class: 'ai-log' }, h('summary', {}, 'Log'), h('pre', {}, engine.log.join('\n'))) : null)];
}
async function startServer() {
  if (Object.keys(edits).length && !await save()) return;
  const going = ai({ do: 'llama-start' });
  setTimeout(follow, 400);
  try { engine = await going; render(); } catch (error) { toast(error.message, true); lookEngine(); }
}
async function lookEngine() {
  try { engine = await ai({ do: 'llama', values: { models_dir: value('models_dir') } }); render(); } catch (error) { toast(error.message, true); }
}
/** Follow a download or a model that loads, while the card can be seen; what is being typed is left alone. */
function follow() {
  clearTimeout(engineTimer);
  engineTimer = setTimeout(async () => {
    try { engine = await ai({ do: 'llama', values: { models_dir: value('models_dir') } }); } catch { return; }
    if (!$('aiSettings').contains(document.activeElement) || !/INPUT|SELECT|TEXTAREA/.test(document.activeElement.tagName)) render();
    if (engine.download?.state === 'running' || engine.server.state === 'loading') follow();
  }, 1000);
}

function fields(provider) {
  if (provider === 'network') return [h('section', { class: 'ls-group' }, h('h3', {}, 'Server'), row('Address', text('net_url'), 'LM Studio: its Developer page shows the address, usually http://127.0.0.1:1234'), modelRow('net_model', 'network'),
    secret('net_key', 'Key', 'Only if the server asks for one.'))];
  if (provider === 'ollama') return [h('section', { class: 'ls-group' }, h('h3', {}, 'Server'), row('Address', text('ollama_url')), modelRow('ollama_model', 'ollama'))];
  if (provider === 'claude') return [h('section', { class: 'ls-group' }, h('h3', {}, 'Claude'), row('Model', h('select', { class: 'grow', 'data-ai': 'claude_model', onchange: (e) => set('claude_model', e.target.value) }, ...settings.claude_models.map((m) => h('option', { selected: m === value('claude_model') }, m)))),
    secret('claude_key', 'API key', settings.claude_key_in_environment ? 'ANTHROPIC_API_KEY is set; a key saved here wins.' : 'From console.anthropic.com. Kept in a file that only you can read.'))];
  return provider === 'llamacpp' ? own() : [];
}

function render() {
  const card = $('aiSettings');
  if (!card || !settings) return;
  const provider = value('provider');
  const local = provider !== 'claude' && provider !== 'off';
  card.replaceChildren(...[
    h('div', { class: 'ls-head' }, h('h2', {}, 'AI assistant'), h('button', { id: 'ai-test', disabled: provider === 'off', onclick: async () => { if (await save()) test(); } }, 'Save & test'),
      h('button', { id: 'ai-save', class: 'primary', disabled: !Object.keys(edits).length, onclick: save }, 'Save')),
    h('p', { class: 'note' }, 'Which model answers in the Assistant panel. Kept in ', h('code', {}, settings.file), '.'),
    h('div', { class: 'ai-cards', role: 'radiogroup', 'aria-label': 'Which model' }, ...PROVIDERS.map(([id, name, about]) => h('button', { class: `ai-card${id === provider ? ' active' : ''}`, role: 'radio', 'aria-checked': String(id === provider),
      onclick: () => { set('provider', id); answer = null; render(); if (id === 'llamacpp' && !engine) lookEngine(); if ((id === 'network' || id === 'ollama') && !found[id]) findModels(id); } }, h('b', {}, name), h('span', {}, about)))),
    answer ? h('p', { class: answer.ok ? 'ai-ok' : 'ai-problem' }, answer.text) : null,
    h('div', { class: 'ls-groups' }, ...fields(provider),
      provider === 'off' ? null : h('section', { class: 'ls-group' }, h('h3', {}, 'Answers'),
        local ? row('Context', number('context', { min: 4096, step: 4096 }), provider === 'network' ? 'Tokens; used if the server does not say its own.' : 'Tokens. 32768 is good; more needs more memory of the graphics card.') : null,
        local ? row('Temperature', number('temperature', { min: 0, max: 2, step: 0.1 }), 'Lower: it keeps closer to the facts.') : null,
        row('Steps', number('max_steps', { min: 1, max: 200 }), 'The most calls of the model for one question.'),
        row('Your instructions', h('textarea', { rows: 3, class: 'grow', 'data-ai': 'instructions', placeholder: 'e.g. Answer in Hungarian. Speeds in rpm.', value: value('instructions') || '', oninput: (e) => set('instructions', e.target.value) })))),
  ].filter(Boolean));
}

async function save() {
  try {
    settings = await ai({ do: 'save', values: { ...edits } });
    edits = {};
    render();
    loadModel();
    if (settings.provider === 'llamacpp') await lookEngine();       // another folder has other models
    return true;
  } catch (error) { toast(error.message, true); return false; }
}
async function test() {
  answer = { ok: true, text: 'Asking the model… (a model that must be loaded first takes a minute)' };
  render();
  try {
    const got = await ai({ do: 'test' });
    answer = { ok: got.ok, text: got.ok ? `It works: the model answered and used a tool, in ${got.seconds} s.` : `The model answers in ${got.seconds} s, but ${got.notes.join('; ')}.` };
  } catch (error) { answer = { ok: false, text: error.message }; }
  render();
  if (value('provider') === 'llamacpp') lookEngine();
}

if (!secondary) {
  document.body.append(panel);
  $('btn-ai').addEventListener('click', () => open());
  document.addEventListener('keydown', (e) => { if (e.altKey && !e.ctrlKey && !e.metaKey && e.key.toLowerCase() === 'a') { e.preventDefault(); open(); } });
  on('ask-assistant', (question) => { open(true); if (question) ask(question); });
  loadModel().then(() => { render(); if (settings?.provider === 'llamacpp') lookEngine(); });
} else $('btn-ai')?.remove();
