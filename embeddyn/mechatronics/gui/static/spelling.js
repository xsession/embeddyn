// embeddyn Lab: the languages one writes in (Settings › Writing). The desktop app's spell checker (packaging/electron/spelling.cjs)
// takes all of them at once; a browser checks by its own settings, which a page cannot change.
import { toast } from './store.js';

const desktop = () => window.embeddynDesktop?.spelling;
const codesOf = (text) => String(text || '').split(',').map((c) => c.trim()).filter(Boolean);
const h = (tag, attrs = {}, ...children) => {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) if (k.startsWith('on')) e[k] = v; else if (k in e && k !== 'list') e[k] = v; else if (v !== undefined && v !== null) e.setAttribute(k, v);
  e.append(...children.flat().filter((c) => c !== null && c !== undefined && c !== false));
  return e;
};
/** "Hungarian (magyar)". */
export function languageName(code) {
  const name = (inside) => { try { return new Intl.DisplayNames([inside, 'en'], { type: 'language' }).of(code) || code; } catch { return code; } };
  const english = name('en'), own = name(code);
  return own && own.toLowerCase() !== english.toLowerCase() ? `${english} (${own})` : english;
}

let used = null;
/** The checker goes by these from now on. */
export function useSpelling(text) {
  if (!desktop() || text === used) return;
  used = text;
  desktop()({ languages: codesOf(text) }).catch((error) => toast(`spelling: ${error.message}`, true));
}
window.embeddynDesktop?.onSpellingLanguages?.(async () => {
  document.querySelector('#activity [data-ws="settings"], [data-ws="settings"]')?.click();
  for (let i = 0; i < 30 && !document.getElementById('ls-spelling')?.offsetParent; i++) await new Promise((r) => setTimeout(r, 100));
  const box = document.getElementById('ls-spelling');
  box?.scrollIntoView({ block: 'center' });
  box?.querySelector('input[type=search]')?.focus();
});

export function spellingRow(field, keep) {
  const box = h('div', { id: 'ls-spelling', className: 'ls-row ls-spelling' });
  const head = (...rest) => [h('b', {}, field.title), ...rest];
  if (!desktop()) {
    box.append(...head(h('small', { className: 'ls-note' }, 'This is for the desktop app. In a browser the browser checks the spelling: choose the languages in its own settings.')));
    return box;
  }
  let chosen = codesOf(field.value), state = null, find = '', timer = 0;
  const ask = async (what = {}) => { state = await desktop()(what); draw(); clearTimeout(timer); if (box.isConnected && Object.values(state.dictionaries).includes('loading')) timer = setTimeout(() => ask().catch(() => undefined), 700); };
  const choose = async (next) => {
    const before = chosen;
    chosen = next; draw();
    try { await keep(next); await ask({ languages: next }); } catch (error) { chosen = before; draw(); toast(error.message, true); }
  };
  const STATE = { loading: 'its dictionary is loading…', failed: 'its dictionary could not be loaded: is there a network?' };
  const tick = (code) => h('label', { className: 'ls-language', title: code }, h('input', { type: 'checkbox', checked: chosen.includes(code), onchange: (e) => choose(e.target.checked ? [...chosen, code] : chosen.filter((c) => c !== code)) }), languageName(code));
  const list = h('div', { className: 'ls-languages', role: 'group', 'aria-label': field.title });
  const fill = () => list.replaceChildren(...state.available.filter((c) => !find || `${c} ${languageName(c)}`.toLowerCase().includes(find)).sort((a, b) => chosen.includes(b) - chosen.includes(a) || languageName(a).localeCompare(languageName(b))).map(tick));
  const search = h('input', { type: 'search', placeholder: 'Find a language', 'aria-label': 'Find a language', spellcheck: false, oninput: (e) => { find = e.target.value.trim().toLowerCase(); fill(); } });
  const now = h('div', { className: 'ls-note', role: 'status' }), words = h('div', { className: 'ls-words' });
  function draw() {
    if (!state) return;
    if (state.automatic) { box.replaceChildren(...head(h('small', { className: 'ls-note' }, 'macOS finds the language of a text by itself. Its languages are in the system settings, under Keyboard.')), words); drawWords(); return; }
    fill();
    const trouble = state.active.filter((c) => STATE[state.dictionaries[c]]).map((c) => h('p', { className: state.dictionaries[c] === 'failed' ? 'ls-bad' : '' }, `${languageName(c)}: ${STATE[state.dictionaries[c]]} `, state.dictionaries[c] === 'failed' ? h('button', { type: 'button', onclick: () => ask({ languages: chosen }) }, 'Try again') : null));
    now.replaceChildren(h('p', {}, chosen.length ? `Checked in ${state.active.map(languageName).join(', ')}.` : `None chosen: your system's languages and English, so ${state.active.map(languageName).join(', ')}.`), ...trouble);
    drawWords();
  }
  function drawWords() {
    words.replaceChildren(...(state.words.length ? [h('small', {}, 'My words: '), ...[...state.words].sort((a, b) => a.localeCompare(b)).map((w) => h('span', {}, w, h('button', { type: 'button', title: `Forget ${w}`, 'aria-label': `Forget ${w}`, onclick: () => ask({ forget: w }) }, '✕')))] : []));
  }
  box.append(...head(h('small', { className: 'ls-note' }, 'A word that none of them knows is underlined as you type. Right-click it for suggestions, or to add it to your words. A dictionary is loaded once from Google\'s server when you choose its language; what you write stays here.')), now, search, list, words);
  ask().catch((error) => { now.textContent = error.message; });
  return box;
}
