// Property inspector: project, part, wire.
import { deleteNode, deleteWire, refreshPorts, regraph, renameBus } from './ops.js';
import { FAULT_PRESETS } from './analyzer.js';
import { inspectorPanel } from './breadboard.js';
import { editComponent } from './components.js';
import { api, data, emit, findNode, formatValue, markDirty, nodeColor, on, signalUnit, state, toast } from './store.js';
import { groupInfo, revealNode, toggleGroup } from './schematic.js';

const body = document.getElementById('inspector-body');

function h(tag, attrs = {}, ...children) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === 'class') e.className = v;
    else if (k.startsWith('on')) e.addEventListener(k.slice(2), v);
    else if (v !== undefined && v !== null && v !== false) e.setAttribute(k, v === true ? '' : v);
  }
  for (const c of children.flat()) if (c !== null && c !== undefined) e.append(c instanceof Node ? c : document.createTextNode(String(c)));
  return e;
}

const field = (label, input) => h('div', { class: 'field' }, h('span', { title: label }, label), input);

function input(value, onchange, type = 'text', extra = {}) {
  const el = h('input', { type, value: value ?? '', ...extra });
  el.addEventListener('change', () => onchange(type === 'number' ? (el.value === '' ? null : Number(el.value)) : el.value));
  return el;
}

function signalSelect(value, onchange) {
  const names = Object.keys(state.graph.signals).sort();
  const s = h('select', {}, h('option', { value: '' }, '— none —'),
    names.map((n) => h('option', { value: n, selected: n === value }, n)));
  s.addEventListener('change', () => onchange(s.value || null));
  return s;
}

export function render() {
  body.innerHTML = '';
  const graph = state.graph;
  if (!graph) return;
  if (inspectorPanel(body)) return;           // breadboard view: its own parts and wires
  const sel = state.selection;
  if (sel?.type === 'node') {
    const node = findNode(sel.id);
    if (node) return node.kind === 'instance' ? instancePanel(node) : node.kind === 'terminal' ? terminalPanel(node)
      : node.kind === 'bus' ? busPanel(node) : node.kind === 'component' ? componentPanel(node) : gadgetPanel(node);
  }
  if (sel?.type === 'wire') {
    const wire = graph.wires.find((w) => w.id === sel.id);
    if (wire) return wirePanel(wire);
  }
  if (sel?.type === 'group') {
    const info = groupInfo(sel.id);
    if (info) return groupPanel(info);
  }
  projectPanel();
}

function projectPanel() {
  const g = state.graph;
  body.append(
    h('h3', {}, 'Project'),
    field('name', input(g.name, (v) => { g.name = v; markDirty(); })),
    field('macro step [s]', input(g.step_seconds, (v) => { g.step_seconds = v; markDirty(); }, 'number', { step: 'any' })),
    field('duration [s]', input(g.duration_seconds, (v) => { g.duration_seconds = v; markDirty(); }, 'number', { step: 'any' })),
    h('div', { class: 'field' }, h('span', {}, 'description'),
      (() => { const t = h('textarea', { rows: 4 }); t.value = g.description || ''; t.onchange = () => { g.description = t.value; state.dirty = true; }; return t; })()),
    h('div', { class: 'note' }, g.path ? `File: ${g.path}` : `Unsaved. Relative paths resolve against ${g.root}`),
  );
  if (g.system) body.append(...systemTree(g.system));
  body.append(h('h4', {}, `Signals (${Object.keys(g.signals).length})`));
  const table = h('table', { class: 'kv' }, h('tr', {}, h('td', {}, 'name'), h('td', {}, 'unit'), h('td', {}, 'initial'), h('td', {}, 'now')));
  for (const [name, spec] of Object.entries(g.signals).sort()) {
    table.append(h('tr', {},
      h('td', { title: `${name} (${spec.domain || 'environment'})` }, name),
      h('td', {}, input(spec.unit || '', (v) => { spec.unit = v; state.dirty = true; }, 'text', { style: 'width:46px' })),
      h('td', {}, input(spec.initial ?? 0, (v) => { spec.initial = v ?? 0; state.dirty = true; }, 'number', { step: 'any', style: 'width:64px' })),
      h('td', {}, formatValue(data.value(name), spec.unit || ''))));
  }
  body.append(table, h('div', { class: 'note', style: 'margin-top:8px' },
    'Select a part or a wire to edit it. Sections such as metrics, verification and scheduler are kept as they are in the file.'));
}

// A group of parts on the schematic (clusters.js): what is in it, and open / close.
function groupPanel(info) {
  const { group } = info;
  const pick = (name) => { revealNode(name); state.selection = { type: 'node', id: name }; emit('selection'); emit('graph-changed-soft'); };
  body.append(
    h('h3', {}, `Group ${group.label}`),
    h('div', { class: 'note' }, `${group.members.length} parts${group.block ? ', built from block ' + group.block : ''}; `,
      `${info.inner} wires inside, ${info.ports.length} signals in or out.`),
    h('div', { class: 'btn-row' },
      h('button', { onclick: () => toggleGroup(group.id, !info.collapsed) }, info.collapsed ? 'Open the group' : 'Close the group')),
    h('h4', {}, 'Parts'),
    h('div', { class: 'note' }, info.lines.join(' · ')),
    h('ul', { class: 'sys-parts' }, group.members.map((name) => h('li', {},
      h('a', { href: '#', onclick: (e) => { e.preventDefault(); pick(name); }, title: 'Select this part' }, name)))),
  );
  if (info.ports.length) {
    body.append(h('h4', {}, 'Signals in and out'));
    const table = h('table', { class: 'kv' });
    for (const port of info.ports) table.append(h('tr', {}, h('td', {}, port.direction === 'out' ? 'out' : 'in'),
      h('td', {}, port.display), h('td', {}, `${port.count} wire${port.count === 1 ? '' : 's'}`)));
    body.append(table);
  }
}

// A system file (system.py): the tree of blocks it is built from. A click on an instance selects its part.
function systemTree(system) {
  const pick = (name) => {
    if (!findNode(name)) return toast(`${name} is not on the canvas`, true);
    revealNode(name);
    state.selection = { type: 'node', id: name }; emit('selection'); emit('graph-changed-soft');
  };
  const element = (node, depth) => {
    const head = h('summary', { title: node.file ? `${node.block || 'block'} · ${node.file}` : '' },
      h('b', {}, node.name), node.block ? h('span', { class: 'sys-block' }, ` ${node.block}`) : null,
      h('span', { class: 'sys-count' }, ` ${node.total} part${node.total === 1 ? '' : 's'}`));
    const parts = node.instances.map((name) => h('li', {},
      h('a', { href: '#', onclick: (e) => { e.preventDefault(); pick(name); }, title: 'Select this part' }, name)));
    return h('details', { class: 'sys-element', open: depth < 1 || undefined }, head,
      parts.length ? h('ul', { class: 'sys-parts' }, parts) : null,
      node.children.map((child) => element(child, depth + 1)));
  };
  return [
    h('h4', {}, `System (${system.instances} parts, ${system.signals} signals)`),
    h('div', { class: 'note' }, 'Built from blocks. Change the block files and open the project again; Save is refused here ',
      'because it would flatten the system, while Save as writes a flat copy.'),
    h('div', { class: 'sys-tree' }, element(system.tree, 0)),
  ];
}

function partOfModel(model) {
  return state.parts.find((p) => p.kind === 'instance' && p.template?.model === model);
}

function instancePanel(node) {
  const spec = node.spec;
  spec.options = spec.options || {};
  const options = spec.options;
  body.append(
    h('h3', {}, h('span', { class: 'tag', style: `background:${nodeColor(node)}` }, node.domain), ' ', node.id),
    field('label', input(node.label, (v) => { node.label = v || node.id; markDirty(); })),
    field('domain', (() => {
      const s = h('select', {}, ['firmware', 'electrical', 'mechanical', 'thermal', 'environment'].map((d) => h('option', { selected: d === spec.domain }, d)));
      s.onchange = () => { spec.domain = s.value; node.domain = s.value; markDirty(); render(); };
      return s;
    })()),
    field('backend', (() => {
      const s = h('select', {}, ['python', 'renode', 'ngspice-shared', 'ngspice', 'ltspice', 'webots', 'fmu', 'replay', 'mock', 'auto']
        .map((b) => h('option', { selected: b === (options.backend || 'auto') }, b)));
      s.onchange = async () => { options.backend = s.value; await refreshPorts(node); render(); };
      return s;
    })()),
    field('model', input(spec.model || '', async (v) => { spec.model = v || undefined; await refreshPorts(node).catch((e) => toast(e.message, true)); render(); })),
  );
  if (options.backend === 'python') {
    const part = partOfModel(spec.model);
    if (part?.parameters && Object.keys(part.parameters).length) {
      body.append(h('h4', {}, 'Plant parameters'));
      const params = options.parameters = options.parameters || {};
      const table = h('table', { class: 'kv' });
      for (const [name, def] of Object.entries(part.parameters)) {
        const current = params[name];
        const el = h('input', { value: current === undefined ? '' : (Array.isArray(current) ? current.join(', ') : current), placeholder: Array.isArray(def) ? def.join(', ') : String(def) });
        el.onchange = () => {
          const raw = el.value.trim();
          if (raw === '') delete params[name];
          else if (Array.isArray(def)) params[name] = raw.split(',').map(Number);
          else if (typeof def === 'number') params[name] = raw.startsWith('@') ? raw : Number(raw);
          else params[name] = raw;
          state.dirty = true;
        };
        table.append(h('tr', {}, h('td', {}, name), h('td', {}, el)));
      }
      body.append(table, h('div', { class: 'note' }, 'Empty = plant default. "@name" uses a project parameter.'));
    }
  }
  if (options.backend === 'renode') {
    // the firmware slot: a path (absolute or relative to the project), or the board's demo again
    const part = state.partsById[node.part];
    const demo = part?.template?.options?.firmware || '';
    const box = input(options.firmware || '', (v) => { options.firmware = v; markDirty(); }, 'text',
      { 'data-browse': 'file', 'data-base': 'project', 'data-ext': '.elf,.hex,.bin,.uf2,.axf,.out,.cof' });
    box.placeholder = demo ? 'demo firmware' : '/path/to/firmware.elf';
    const row = h('div', { class: 'btn-row' });
    if (demo) row.append(h('button', { title: 'Run the board\'s demo firmware again', onclick: () => { options.firmware = demo; markDirty(); render(); } }, 'Demo'));
    body.append(h('h4', {}, 'Firmware'), box, row);
    if (part?.category === 'Dev boards') body.append(h('div', { class: 'note' }, part.description));
  }
  body.append(h('h4', {}, 'Options (YAML)'));
  const area = h('textarea', { rows: 9 });
  api('yaml/dump', { value: options }).then((r) => (area.value = r.text));
  body.append(area, h('div', { class: 'btn-row' }, h('button', { onclick: async () => {
    try {
      const { value } = await api('yaml/parse', { text: area.value });
      spec.options = value;
      await refreshPorts(node);
      toast('Options applied');
      render();
    } catch (error) { toast(error.message, true); }
  } }, 'Apply options')));
  body.append(h('h4', {}, `Pins (${node.ports.length})`));
  const table = h('table', { class: 'kv' });
  for (const port of node.ports) {
    table.append(h('tr', {}, h('td', {}, (port.direction === 'in' ? '→ ' : '← ') + port.name),
      h('td', { title: port.label || '' }, port.signal ? `${port.signal}${port.unit ? ' [' + port.unit + ']' : ''}` : h('i', {}, port.direction === 'in' ? 'unconnected (default)' : 'not mapped'))));
  }
  body.append(table, h('div', { class: 'btn-row' }, h('button', { class: 'danger', onclick: () => { deleteNode(node.id); emit('selection'); } }, 'Delete part')));
}

function terminalPanel(node) {
  const port = node.ports[0];
  body.append(h('h3', {}, 'Net label'), h('div', { class: 'note' },
    `Signal ${port.signal} is ${port.direction === 'out' ? 'read by a coupling' : 'driven by a coupling'} but no part exposes it as a pin.`));
}

function busPanel(node) {
  const topic = node.topic || node.label;
  const boards = (end) => state.graph.wires.filter((w) => w.kind === 'bus' && w[end].node === node.id)
    .map((w) => { const other = end === 'target' ? w.source : w.target; return `${other.node}.${other.port.replace(/^event:/, '')}`; });
  const metadata = state.graph.extra.metadata = state.graph.extra.metadata || {};
  const analyzer = metadata.analyzer = metadata.analyzer || {};
  const decoded = (analyzer.topics || []).includes(topic);
  const extra = state.graph.extra;
  const medium = (extra.media || {})[topic];
  body.append(
    h('h3', {}, h('span', { class: 'tag', style: `background:${nodeColor(node)}` }, 'bus'), ' ', topic),
    field('topic', input(topic, (v) => renameBus(topic, v).catch((error) => toast(error.message, true)), 'text',
      { title: 'Renaming moves every board on the bus, its medium and the analyzer topic to the new name' })),
    field('protocol', (() => {
      const names = { can: 'CAN', ble: 'BLE', wifi: 'Wi-Fi', nfc: 'NFC', rfid: 'RFID', lora: 'LoRa', i2c: 'I2C', spi: 'SPI', uart: 'UART', rs485: 'RS-485', eth: 'Ethernet' };
      const set = (extra.media || {})[topic]?.protocol || '';
      const s = h('select', { title: 'Which bus this is, when the topic name does not say (cable checks and faults follow it)' },
        h('option', { value: '' }, `from the topic${node.protocol && !set ? ' (' + node.protocol + ')' : ''}`),
        Object.entries(names).map(([k, v]) => h('option', { value: k, selected: k === set }, v)));
      s.onchange = () => {
        extra.media = extra.media || {};
        const spec = { ...(extra.media[topic] || {}) };
        if (s.value) spec.protocol = s.value; else delete spec.protocol;
        if (Object.keys(spec).length) extra.media[topic] = spec; else delete extra.media[topic];
        regraph().catch((error) => toast(error.message, true));
      };
      return s;
    })()),
    field('publishers', h('code', {}, boards('target').join(', ') || 'none')),
    field('subscribers', h('code', {}, boards('source').join(', ') || 'none')),
    field('medium', h('code', { title: medium ? JSON.stringify(medium, null, 1) : '' }, medium
      ? Object.keys(medium).filter((k) => !['seed', 'protocol', 'kind'].includes(k)).join(', ') || 'ideal (no impairments)' : 'ideal (no impairments)')),
    h('div', { class: 'note' }, 'Wire a board\'s ⇄ event output to "from boards" and "to boards" to its ⇄ event inputs. '
      + 'Cables, radio links and the full set of impairments: Analyzer → ⚡ Medium (topic ' + topic + ').'),
    mediumEditor(topic),
    h('div', { class: 'btn-row' },
      h('button', { disabled: decoded, title: 'Add this topic to metadata.analyzer.topics', onclick: () => {
        analyzer.topics = [...(analyzer.topics || []), topic]; markDirty(); render(); toast(`The analyzer decodes ${topic} on the next run`);
      } }, decoded ? 'Decoded in the analyzer' : 'Decode in the analyzer'),
      h('button', { class: 'danger', onclick: () => { deleteNode(node.id); emit('selection'); } }, 'Delete bus')));
}

// Quick impairments of a bus (the project's media: section): bit error rate, loss and wired-bus faults.
function mediumEditor(topic) {
  const extra = state.graph.extra;
  const get = () => (extra.media || {})[topic] || {};
  const put = (spec) => {
    const clean = Object.fromEntries(Object.entries(spec).filter(([, v]) => v !== undefined && v !== null && v !== ''));
    extra.media = extra.media || {};
    if (Object.keys(clean).filter((k) => k !== 'seed').length) extra.media[topic] = { seed: 1, ...clean };
    else delete extra.media[topic];
    if (!Object.keys(extra.media).length) delete extra.media;
    regraph().catch((error) => toast(error.message, true));        // the bus node's ⚡ follows
  };
  const spec = get();
  const faults = h('textarea', { rows: 3, class: 'json', spellcheck: 'false', placeholder: '{"baud_error_pct": 5}' },
    spec.faults ? JSON.stringify(spec.faults) : '');
  faults.addEventListener('change', () => {
    const text = faults.value.trim();
    try { put({ ...get(), faults: text ? JSON.parse(text) : undefined }); faults.classList.remove('bad'); }
    catch { faults.classList.add('bad'); toast('faults: a JSON object', true); }
  });
  const presets = h('select', {}, h('option', { value: '' }, 'add a fault preset…'),
    Object.keys(FAULT_PRESETS).map((name) => h('option', { value: name }, name)));
  presets.addEventListener('change', () => {
    const preset = FAULT_PRESETS[presets.value];
    if (preset) put({ ...get(), kind: get().kind || 'wired', faults: { ...(get().faults || {}), ...preset } });
  });
  return h('div', {},
    h('h4', {}, 'Impairments'),
    field('bit error rate', input(spec.bit_error_rate ?? '', (v) => put({ ...get(), bit_error_rate: v ?? undefined }), 'number', { step: 'any', min: 0 })),
    field('loss (0..1)', input(spec.loss ?? '', (v) => put({ ...get(), loss: v ?? undefined }), 'number', { step: 'any', min: 0, max: 1 })),
    field('faults', presets), faults,
    h('div', { class: 'btn-row' }, h('button', { disabled: !Object.keys(spec).some((k) => !['seed', 'protocol'].includes(k)), onclick: () => put({ protocol: get().protocol }) }, 'Clean medium')));
}

function componentPanel(node) {
  body.append(h('h3', {}, node.label), h('div', { class: 'note' }, 'Custom schematic component'));
  for (const port of node.ports) {
    body.append(field(port.name, h('span', {}, `${port.direction === 'in' ? 'Input' : 'Output'}${port.unit ? ' · ' + port.unit : ''}`)));
  }
  body.append(h('div', { class: 'btn-row' },
    h('button', { onclick: () => editComponent(node) }, 'Edit component…'),
    h('button', { class: 'danger', onclick: () => deleteNode(node.id) }, 'Delete')));
}

function gadgetPanel(node) {
  const part = state.partsById[node.part];
  node.settings = node.settings || {};
  body.append(
    h('h3', {}, h('span', { class: 'tag', style: `background:${nodeColor(node)}` }, node.kind), ' ', node.id),
    h('div', { class: 'note' }, part?.description || ''),
    field('label', input(node.label, (v) => { node.label = v || node.id; markDirty(); })),
    h('h4', {}, node.kind === 'source' ? 'Output' : 'Channels'),
  );
  for (const port of node.ports) {
    if (node.kind === 'source') {
      body.append(field(port.name, h('code', {}, port.signal)));
      continue;
    }
    body.append(field(port.name, signalSelect(port.signal, (signal) => {
      state.graph.wires = state.graph.wires.filter((w) => w.kind === 'schematic' || !(w.target.node === node.id && w.target.port === port.name));
      port.signal = signal;
      if (signal) {
        const producer = state.graph.nodes.find((n) => n.id !== node.id && n.ports.some((p) => p.direction === 'out' && p.signal === signal));
        if (producer) {
          const p = producer.ports.find((q) => q.direction === 'out' && q.signal === signal);
          state.graph.wires.push({ id: 'p' + Date.now().toString(36), kind: 'probe', signal, source: { node: producer.id, port: p.name }, target: { node: node.id, port: port.name } });
        }
      }
      markDirty();
    })));
  }
  body.append(h('h4', {}, 'Settings'));
  for (const [key, value] of Object.entries(node.settings || {})) {
    if (value !== null && typeof value === 'object') continue;
    let el;
    if (key === 'timebase' || key === 'mode' || key === 'layout' || key === 'window') continue;   // set on the instrument card
    if (typeof value === 'boolean') {
      el = h('input', { type: 'checkbox', checked: value });
      el.onchange = () => { node.settings[key] = el.checked; markDirty(); };
    } else if (typeof value === 'number') {
      el = input(value, (v) => { node.settings[key] = v ?? 0; markDirty(); }, 'number', { step: 'any' });
    } else if (key === 'color') {
      el = input(value, (v) => { node.settings[key] = v; markDirty(); }, 'color');
    } else if (key === 'unit' && node.kind === 'scene') {
      el = h('select', {}, ['auto', 'rad', 'deg'].map((u) => h('option', { selected: u === value }, u)));
      el.onchange = () => { node.settings[key] = el.value; state.dirty = true; };
    } else {
      el = input(value, (v) => {
        node.settings[key] = v;
        if (key === 'unit' && node.kind === 'source' && state.graph.signals[node.ports[0].signal]) state.graph.signals[node.ports[0].signal].unit = v;
        markDirty();
      }, 'text', /(^|_)(path|file|folder|dir)$/.test(key) ? { 'data-browse': /folder|dir/.test(key) ? 'dir' : 'file', 'data-base': 'project' } : {});
    }
    body.append(field(key, el));
  }
  if (node.kind === 'scene') body.append(h('div', { class: 'note' }, 'x, z: position on the floor [m]; yaw [deg]. Angles in deg or rad follow the signal unit unless "unit" is set.'));
  body.append(h('div', { class: 'btn-row' }, h('button', { class: 'danger', onclick: () => { deleteNode(node.id); emit('selection'); } }, 'Delete')));
}

function wirePanel(wire) {
  body.append(h('h3', {}, `Wire · ${wire.kind}`));
  body.append(field('from', h('code', {}, `${wire.source.node}.${wire.source.port}`)), field('to', h('code', {}, `${wire.target.node}.${wire.target.port}`)));
  if (wire.kind === 'schematic') {
    body.append(h('div', { class: 'note' }, 'Schematic connection saved with the drawing.'));
  } else {
    body.append(field('signal', h('code', {}, wire.signal + (signalUnit(wire.signal) ? ` [${signalUnit(wire.signal)}]` : ''))));
  }
  if (wire.kind === 'coupling') {
    body.append(field('target signal', h('code', {}, wire.target_signal)));
    const spec = wire.spec = wire.spec || {};
    if (!spec.transform && ('gain' in spec || 'offset' in spec)) {      // shorthand -> explicit transform
      spec.transform = { type: 'affine', gain: spec.gain ?? 1, offset: spec.offset ?? 0 };
      delete spec.gain; delete spec.offset;
    }
    const t = spec.transform = spec.transform || {};
    body.append(h('h4', {}, 'Transform (target = f(source))'),
      field('type', (() => {
        const s = h('select', {}, ['affine', 'identity', 'clamp', 'deadband', 'quantize'].map((x) => h('option', { selected: x === (t.type || 'affine') }, x)));
        s.onchange = () => { t.type = s.value; markDirty(); };
        return s;
      })()),
      // A number, or a project parameter: @name, -@name, 1/@name (e.g. gain @motor.kt).
      ...['gain', 'offset', 'min', 'max', 'deadband'].map((k) => field(k, input(t[k], (v) => {
        const text = String(v ?? '').trim();
        if (text === '') delete t[k];
        else if (Number.isFinite(Number(text))) t[k] = Number(text);
        else if (/^-?\s*(1\s*\/\s*)?@[A-Za-z_][\w.\-]*$/.test(text)) t[k] = text;
        else { toast(`${k}: a number or @parameter`, true); return; }
        markDirty();
      }, 'text', { placeholder: k === 'gain' ? '1 or @param' : k === 'offset' ? '0 or @param' : '' }))),
      field('delay steps', input(spec.delay_steps ?? 0, (v) => { spec.delay_steps = v || 0; markDirty(); }, 'number', { min: 0, step: 1 })));
  } else if (wire.kind === 'bus') {
    body.append(h('div', { class: 'note' }, `Event connection on bus ${wire.signal}: frames (CAN, UART, I2C, Ethernet…) as events, `
      + 'not a sampled signal. Deleting the wire takes the pin off the bus.'));
  } else if (wire.kind === 'net') {
    body.append(h('div', { class: 'note' }, 'The input reads this signal directly. To scale it, map the input to its own signal in the options and add a coupling.'));
  } else if (wire.kind === 'probe') {
    body.append(h('div', { class: 'note' }, 'Probe: the instrument or body observes the signal; the simulation is unchanged.'));
  }
  body.append(h('div', { class: 'btn-row' }, h('button', { class: 'danger', onclick: () => { deleteWire(wire.id); emit('selection'); } }, 'Delete wire')));
}

on('selection', render);
on('graph-loaded', render);
