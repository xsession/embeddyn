// embeddyn Lab: a form that is made anew while one is working in it. It waits until the browser has done what it is doing (a Tab
// first gets to the next field, a click to its button), and the field one is in stays in hand, with what was marked in it.
let pressed = false;                                               // the mouse button is down: what it presses must still be there when it comes up
window.addEventListener('mousedown', () => { pressed = true; }, true);
for (const over of ['mouseup', 'dragend', 'blur']) window.addEventListener(over, () => { pressed = false; }, true);
const FIELDS = 'input, select, textarea, button';
/** Right after what the browser is doing now; a timer can come a second late, when the next field is being written in already. */
const next = new MessageChannel(), soon = [];
next.port1.onmessage = () => soon.shift()?.();
const after = (work) => { soon.push(work); next.port2.postMessage(0); };

/** What a field is, to know it again when others came or went after it (a "Browse…" is put beside a file's field later). */
const sort = (field) => field && [field.tagName, field.type, field.closest('label')?.textContent.trim().slice(0, 40)].join('|');

const turns = new WeakMap();
/** Fills `box()` with `fill()`, once for all the calls until then, if `still()` says that it is still wanted. */
export function refill(owner, { box, still, fill }) {
  const turn = (turns.get(owner) || 0) + 1;
  turns.set(owner, turn);
  const work = () => {
    if (turns.get(owner) !== turn || !still()) return;
    if (pressed) return window.addEventListener('mouseup', () => after(work), { once: true });      // the click comes after the mouseup
    const host = box(), was = host.contains(document.activeElement) ? document.activeElement : null, key = was?.dataset.k, top = host.scrollTop;
    const before = [...host.querySelectorAll(FIELDS)], nth = before.indexOf(was), like = was && sort(was), marked = was?.matches('input:not([type]), input[type=text]') ? [was.selectionStart, was.selectionEnd, was.value.length] : null;
    fill();
    host.scrollTop = top;
    const fields = [...host.querySelectorAll(FIELDS)], now = !was ? null : key ? host.querySelector(`[data-k="${CSS.escape(key)}"]`) : fields.length === before.length || sort(fields[nth]) === like ? fields[nth] : null;
    now?.focus({ preventScroll: true });
    if (now?.matches('input[type=number]')) now.select();          // it does not tell what is marked; a Tab marks all of it
    else if (marked && now?.setSelectionRange) { if (marked[0] === 0 && marked[1] === marked[2]) now.select(); else now.setSelectionRange(marked[0], marked[1]); }   // what is typed next takes its place
  };
  after(work);
}
