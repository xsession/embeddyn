// The list of embeddyn's modules with ticks, sets and sizes. Shown by the Lab (modules.js) and, before embeddyn is
// installed, by the installer (installer.py at the top of the checkout), so it uses nothing of the Lab.
const h = (tag, attrs = {}, ...children) => {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) if (k.startsWith('on')) node[k] = v; else if (v !== undefined && v !== null && v !== false) node.setAttribute(k, v === true ? '' : v);
  node.append(...children.flat(Infinity).filter((c) => c !== null && c !== undefined && c !== false));
  return node;
};
export const megabytes = (mb) => (mb >= 1000 ? `${(mb / 1000).toFixed(1)} GB` : `${mb} MB`);

/** { node, chosen(), wanted(): the rows whose parts still have to be fetched }. `status` is modules.status() of embeddyn/modules.py. */
export function moduleList(status, onchange = () => {}, fresh = !status.asked) {
  const rows = status.modules, byId = new Map(rows.map((row) => [row.id, row]));
  const can = (row) => row.fixed || !row.problem;
  // the first time the recommended ones are ticked, later those in use
  const start = !fresh ? rows.filter((row) => row.chosen).map((row) => row.id) : status.presets.find((set) => set.id === 'recommended').modules;
  const picked = new Set(start.filter((id) => can(byId.get(id))));
  const addNeeds = () => { for (const id of picked) for (const need of byId.get(id).needs) picked.add(need); };   // a Set grows while it is walked
  const boxes = new Map();

  const row = (item) => {
    const box = h('input', { type: 'checkbox', disabled: item.fixed || !can(item), onchange: () => { if (box.checked) picked.add(item.id); else picked.delete(item.id); refresh(); } });
    boxes.set(item.id, box);
    const state = item.problem || (item.ready ? 'ready' : `needs ${item.missing.join(', ') || 'a tool of your own'}${item.mb ? `, about ${megabytes(item.mb)}` : ''}`);
    return h('label', { class: `ml-row${can(item) ? '' : ' ml-cannot'}`, 'data-module': item.id }, box,
      h('span', { class: 'ml-text' }, h('b', {}, item.title), h('span', {}, item.about), item.note ? h('small', {}, item.note) : null),
      h('small', { class: `ml-state${item.ready ? ' ml-ready' : ''}` }, state));
  };
  const sets = status.presets.map((set) => h('button', { type: 'button', 'data-set': set.id, onclick: () => { picked.clear(); set.modules.filter((id) => can(byId.get(id))).forEach((id) => picked.add(id)); refresh(); } }, set.title));
  const total = h('p', { class: 'ml-total', role: 'status' });
  const node = h('div', { class: 'ml' }, h('div', { class: 'ml-sets' }, h('span', {}, 'I want:'), sets),
    h('div', { class: 'ml-groups' }, status.groups.map((group) => h('section', {}, h('h3', {}, group), rows.filter((item) => item.group === group).map(row)))), total);

  const chosen = () => rows.filter((item) => picked.has(item.id)).map((item) => item.id);
  const wanted = () => rows.filter((item) => picked.has(item.id) && !item.ready);
  function refresh() {
    addNeeds();
    for (const [id, box] of boxes) box.checked = picked.has(id);
    for (const button of sets) {
      const members = status.presets.find((set) => set.id === button.dataset.set).modules.filter((id) => can(byId.get(id)));
      button.setAttribute('aria-pressed', String(members.length === picked.size && members.every((id) => picked.has(id))));
    }
    const mb = wanted().reduce((sum, item) => sum + item.mb, 0), free = status.free_mb;
    // what is fetched is packed; unpacked it takes about three times as much
    const tight = free !== null && free !== undefined && mb * 3 > free;
    total.classList.toggle('ml-tight', tight);
    total.textContent = `${picked.size} of ${rows.length} modules${mb ? `, about ${megabytes(mb)} to download` : ''}${free !== null && free !== undefined ? `. ${megabytes(free)} free in ${status.folder}` : ''}${tight ? '. That may be too little room' : ''}.`;
    onchange();
  }
  refresh();
  return { node, chosen, wanted };
}
