// The menu of the right mouse button. The button also moves the sheet: the menu comes only when it did not.
let box = null;
export const close = () => { box?.remove(); box = null; };

/** `items`: {label, keys, danger, off, work}, a string (a heading) or null (a line). */
export function open(x, y, items, back = null) {
  close();
  box = document.createElement('div');
  box.className = 'context-menu';
  box.setAttribute('role', 'menu');
  for (const item of items.filter((i) => i !== undefined && i !== false)) {
    if (item === null) { if (box.lastChild && box.lastChild.tagName !== 'HR') box.append(document.createElement('hr')); continue; }
    if (typeof item === 'string') { const head = document.createElement('div'); head.className = 'head'; head.textContent = item; box.append(head); continue; }
    const button = document.createElement('button');
    button.setAttribute('role', 'menuitem');
    button.textContent = item.label;
    button.disabled = !!item.off;
    if (item.title) button.title = item.title;
    button.classList.toggle('danger', !!item.danger);
    if (item.keys) { const keys = document.createElement('kbd'); keys.textContent = item.keys; button.append(keys); }
    button.addEventListener('click', () => { close(); back?.focus(); item.work(); });
    box.append(button);
  }
  document.body.append(box);
  const { width, height } = box.getBoundingClientRect();
  box.style.left = `${Math.max(4, Math.min(x, innerWidth - width - 4))}px`;
  box.style.top = `${Math.max(4, Math.min(y, innerHeight - height - 4))}px`;
  box.addEventListener('contextmenu', (e) => e.preventDefault());
  box.addEventListener('keydown', (e) => {
    const all = [...box.querySelectorAll('button:not(:disabled)')], at = all.indexOf(document.activeElement);
    const go = { ArrowDown: at + 1, ArrowUp: at < 0 ? all.length - 1 : at - 1, Home: 0, End: all.length - 1 }[e.key];
    if (go !== undefined) { e.preventDefault(); all[(go + all.length) % all.length]?.focus(); }
    else if (e.key === 'Escape' || e.key === 'Tab') { e.preventDefault(); close(); back?.focus(); }
    e.stopPropagation();
  });
  box.tabIndex = -1;
  box.focus({ preventScroll: true });
}
window.addEventListener('mousedown', (e) => { if (box && !box.contains(e.target)) close(); }, true);
window.addEventListener('blur', close);
window.addEventListener('wheel', (e) => { if (box && !box.contains(e.target)) close(); }, { capture: true, passive: true });

/** Calls `show(event)` for a right click on `target` that did not drag, and for the menu key. */
export function onRightClick(target, show) {
  target.addEventListener('contextmenu', (e) => e.preventDefault());
  target.addEventListener('mousedown', (e) => {
    if (e.button !== 2) return;
    const up = (ev) => {
      if (ev.button !== 2) return;
      window.removeEventListener('mouseup', up);
      if (Math.hypot(ev.clientX - e.clientX, ev.clientY - e.clientY) < 5) show(e);
    };
    window.addEventListener('mouseup', up);
  }, true);
  target.addEventListener('keydown', (e) => { if (e.key === 'ContextMenu' || (e.key === 'F10' && e.shiftKey)) { e.preventDefault(); show(null); } });
}
