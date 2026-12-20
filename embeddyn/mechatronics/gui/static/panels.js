// Every sidebar of the Lab can be resized (drag its inner edge), folded to a thin strip (the ‹ › button on that edge,
// or a double-click on it; a click on the strip opens it again) and scrolls; the bottom dock folds to its tab row.
// Sizes and folds are kept per panel in localStorage. Panels built later by a workspace script are found too.
//
// A grip lives in the panel's parent (absolutely placed on the panel's edge), so it neither scrolls with the panel
// nor takes a cell in a grid. A flex row gets the panel's width; a grid row gets its columns rebuilt: each managed
// panel its width, every other column minmax(0, 1fr).

const PANELS = [
  { sel: '#library', side: 'left', title: 'Parts', min: 160 },
  { sel: '#inspector', side: 'right', title: 'Inspector', min: 200 },
  { sel: '.bd-side', side: 'left', title: 'Parts', min: 160 },
  { sel: '.bd-right', side: 'right', title: 'Symbol and test', min: 220 },
  { sel: '.pins-side', side: 'left', title: 'Project', min: 160 },
  { sel: '.catalog-detail', side: 'right', title: 'Details', min: 200 },
  { sel: '.be-edit > .be-side:first-child', side: 'left', title: 'Board', min: 180 },
  { sel: '.be-edit > .be-side:last-child', side: 'right', title: 'Details', min: 180 },
];
const FOLDED = 24;
const KEY = 'lab.panels';

const store = (() => { try { return JSON.parse(localStorage.getItem(KEY) || '{}'); } catch { return {}; } })();
const save = () => { try { localStorage.setItem(KEY, JSON.stringify(store)); } catch { /* private mode */ } };
const managed = new Map();          // panel element -> {spec, key, grip}

function keyOf(panel, spec) {
  const ws = panel.closest('.workspace')?.id || 'lab';
  return panel.id ? `#${panel.id}` : `${ws} ${spec.sel}`;
}

function inFlow(el) {
  const style = getComputedStyle(el);
  return style.display !== 'none' && style.position !== 'absolute' && style.position !== 'fixed' && !el.classList.contains('pnl-grip');
}

/** Apply the stored width/fold of the panels in ``parent``'s row. */
function layout(parent) {
  let changed = false;
  const style = getComputedStyle(parent);
  const grid = style.display === 'grid' || style.display === 'inline-grid';
  if (grid) {
    const cols = [...parent.children].filter(inFlow).map((child) => {
      const m = managed.get(child);
      if (!m) return 'minmax(0, 1fr)';
      const state = store[m.key] || {};
      return state.folded ? `${FOLDED}px` : state.width ? `${state.width}px` : `${child.dataset.pnlNatural || child.offsetWidth || 260}px`;
    });
    const next = cols.length ? cols.join(' ') : '';
    if ([...parent.children].some((c) => managed.has(c) && store[managed.get(c).key])) {
      if (parent.style.gridTemplateColumns !== next) { parent.style.gridTemplateColumns = next; changed = true; }
    }
  } else {
    for (const child of parent.children) {
      const m = managed.get(child);
      if (!m) continue;
      const state = store[m.key] || {};
      const width = state.folded ? `${FOLDED}px` : state.width ? `${state.width}px` : '';
      if (child.style.width !== width) { child.style.width = width; child.style.flex = width ? 'none' : ''; changed = true; }
    }
  }
  for (const child of parent.children) {
    const m = managed.get(child);
    if (m && child.classList.contains('pnl-folded') !== Boolean(store[m.key]?.folded)) {
      child.classList.toggle('pnl-folded', Boolean(store[m.key]?.folded));
      changed = true;
    }
  }
  if (changed) window.dispatchEvent(new Event('resize'));   // canvases (schematic, 3-D, plots) follow the new size
}

function place(panel) {
  const m = managed.get(panel);
  if (!m) return;
  const visible = panel.offsetWidth > 0 && panel.offsetHeight > 0;
  m.grip.style.display = visible ? '' : 'none';
  if (!visible) return;
  const x = m.spec.side === 'left' ? panel.offsetLeft + panel.offsetWidth - 4 : panel.offsetLeft - 4;
  Object.assign(m.grip.style, { left: `${x}px`, top: `${panel.offsetTop}px`, height: `${panel.offsetHeight}px` });
  m.button.textContent = (m.spec.side === 'left') !== Boolean(store[m.key]?.folded) ? '‹' : '›';
}

function placeAll() { for (const panel of managed.keys()) place(panel); }

function setFolded(panel, folded) {
  const m = managed.get(panel);
  store[m.key] = { ...(store[m.key] || {}), folded };
  save();
  layout(panel.parentElement);
  requestAnimationFrame(placeAll);
}

function adopt(panel, spec) {
  if (managed.has(panel) || !panel.parentElement) return;
  const parent = panel.parentElement;
  if (getComputedStyle(parent).position === 'static') parent.style.position = 'relative';
  panel.classList.add('pnl');
  panel.dataset.pnlTitle = spec.title;
  if (panel.offsetWidth) panel.dataset.pnlNatural = String(panel.offsetWidth);
  const grip = document.createElement('div');
  grip.className = `pnl-grip ${spec.side}`;
  grip.title = 'Drag to resize · double-click to fold';
  const button = document.createElement('button');
  button.className = 'pnl-fold';
  button.title = 'Fold or open this panel';
  grip.appendChild(button);
  parent.appendChild(grip);
  const m = { spec, key: keyOf(panel, spec), grip, button };
  managed.set(panel, m);

  button.addEventListener('mousedown', (e) => e.stopPropagation());
  button.addEventListener('click', (e) => { e.stopPropagation(); setFolded(panel, !store[m.key]?.folded); });
  grip.addEventListener('dblclick', () => setFolded(panel, !store[m.key]?.folded));
  panel.addEventListener('click', (e) => {              // a folded strip opens on a click
    if (panel.classList.contains('pnl-folded')) { e.stopPropagation(); setFolded(panel, false); }
  }, true);
  grip.addEventListener('mousedown', (e) => {
    if (e.button !== 0) return;
    e.preventDefault();
    const x0 = e.clientX;
    const w0 = store[m.key]?.folded ? FOLDED : panel.offsetWidth;
    const max = Math.max(spec.min + 40, parent.clientWidth - 260);
    document.body.classList.add('pnl-dragging');
    const move = (ev) => {
      const dx = (ev.clientX - x0) * (spec.side === 'left' ? 1 : -1);
      const width = Math.round(w0 + dx);
      // drag it below its minimum: it folds; drag it out again: it opens
      store[m.key] = width < spec.min * 0.6 ? { ...(store[m.key] || {}), folded: true }
        : { width: Math.max(spec.min, Math.min(max, width)), folded: false };
      layout(parent);
      place(panel);
    };
    const up = () => {
      document.body.classList.remove('pnl-dragging');
      window.removeEventListener('mousemove', move);
      window.removeEventListener('mouseup', up);
      save();
      placeAll();
    };
    window.addEventListener('mousemove', move);
    window.addEventListener('mouseup', up);
  });
  new ResizeObserver(() => { if (!panel.dataset.pnlNatural && panel.offsetWidth) panel.dataset.pnlNatural = String(panel.offsetWidth); place(panel); })
    .observe(panel);
  if (store[m.key]) layout(parent);
  place(panel);
}

function scan() {
  for (const spec of PANELS) for (const panel of document.querySelectorAll(spec.sel)) adopt(panel, spec);
  // a grid whose children changed (a side panel shown or hidden: the HDL designer's wide mode) gets its columns again
  const parents = new Set([...managed.keys()].map((p) => p.parentElement).filter(Boolean));
  for (const parent of parents) layout(parent);
  placeAll();
}

/* -- the bottom dock: fold to its tab row ------------------------------------------------------------------------ */
function dockFold() {
  const dock = document.getElementById('dock');
  const bar = dock?.querySelector('.dock-bar');
  const lab = document.getElementById('layout');
  if (!bar || !lab || document.body.dataset.labWindow) return;
  const button = document.createElement('button');
  button.className = 'pnl-dock-fold';
  button.title = 'Fold or open the bottom panel';
  bar.appendChild(button);
  let open = `${dock.offsetHeight || 300}px`;
  const apply = () => {
    const folded = Boolean(store['#dock']?.folded);
    dock.classList.toggle('pnl-dock-folded', folded);
    button.textContent = folded ? '▴' : '▾';
    if (folded) {
      if (!dock.classList.contains('was-folded')) open = dock.style.height || `${dock.offsetHeight}px`;
      const h = `${bar.offsetHeight + 2}px`;
      dock.style.height = h; lab.style.bottom = h;
    } else if (dock.classList.contains('was-folded')) {
      dock.style.height = open; lab.style.bottom = open;
    }
    dock.classList.toggle('was-folded', folded);
    window.dispatchEvent(new Event('resize'));
  };
  button.addEventListener('click', () => { store['#dock'] = { folded: !store['#dock']?.folded }; save(); apply(); });
  bar.addEventListener('dblclick', (e) => { if (e.target === bar) button.click(); });
  // opening a dock page (a tab click) opens a folded dock
  bar.addEventListener('click', (e) => { if (store['#dock']?.folded && e.target.closest('[data-dock]')) button.click(); });
  if (store['#dock']?.folded) apply();
}

let queued = false;
const rescan = () => { if (!queued) { queued = true; requestAnimationFrame(() => { queued = false; scan(); }); } };

function start() {
  scan();
  dockFold();
  const SELECTOR = PANELS.map((p) => p.sel).join(', ');
  const parents = () => new Set([...managed.keys()].map((p) => p.parentElement));
  new MutationObserver((records) => {
    // new panels (a workspace script built them), or a row whose columns change (HDL wide mode, a workspace shown)
    if (records.some((r) => r.type === 'childList'
      ? [...r.addedNodes].some((n) => n.nodeType === 1 && (n.matches?.(SELECTOR) || n.querySelector?.(SELECTOR)))
      : r.target.classList?.contains('workspace') || parents().has(r.target))) rescan();
  }).observe(document.body, { childList: true, subtree: true, attributes: true, attributeFilter: ['class'] });
  window.addEventListener('resize', () => requestAnimationFrame(placeAll));
}

if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start); else start();
