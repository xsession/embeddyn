// Spell checking as one types, in all the languages one writes in: a word is right when one of them knows it.
// Without a choice: the system's languages and English. macOS finds the language itself.
// Chromium brings the dictionaries: it loads each once from Google's server for them, and keeps it in the app's data folder.
const FIRST = ['en-US'];

// Chromium's list has some dictionaries twice: the plain name stands for the one after it.
const SAME = { en: 'en-US', pt: 'pt-BR', sh: 'sr', 'de-DE': 'de', 'es-ES': 'es', 'fr-FR': 'fr', 'it-IT': 'it' };

/** The languages to choose from, each once. */
const offered = available => available.filter(code => !available.includes(SAME[code]));

/** The languages of `wanted` as they are offered: "hu-HU" and "hu_HU" are "hu", "en" is "en-US". */
function known(wanted, available) {
  const codes = offered(available), named = text => codes.find(code => code.toLowerCase() === text.toLowerCase());
  const find = code => {
    const text = String(code).replace('_', '-'), base = text.split('-')[0].toLowerCase();
    return named(text) ?? named(SAME[base] ?? base) ?? codes.find(other => other.toLowerCase().startsWith(`${base}-`));
  };
  return [...new Set((Array.isArray(wanted) ? wanted : []).map(find).filter(Boolean))];
}

/** The menu of a text field: suggestions, one's own words, and the usual editing. */
function textMenu(params, contents, chooseLanguages) {
  const items = [];
  if (params.misspelledWord) {
    for (const word of params.dictionarySuggestions.slice(0, 8)) items.push({ label: word, click: () => contents.replaceMisspelling(word) });
    if (!params.dictionarySuggestions.length) items.push({ label: 'No suggestions', enabled: false });
    items.push({ type: 'separator' }, { label: `Add “${params.misspelledWord}” to my words`, click: () => contents.session.addWordToSpellCheckerDictionary(params.misspelledWord) }, { type: 'separator' });
  }
  const { canCut, canCopy, canPaste, canSelectAll } = params.editFlags;
  items.push({ role: 'cut', enabled: canCut }, { role: 'copy', enabled: canCopy }, { role: 'paste', enabled: canPaste }, { type: 'separator' }, { role: 'selectAll', enabled: canSelectAll });
  if (chooseLanguages) items.push({ type: 'separator' }, { label: 'Spelling languages…', click: chooseLanguages });
  return items;
}

/** `trusted(event)`: whether the page that asks is the Lab. */
function install({ app, ipcMain, session, trusted, platform = process.platform }) {
  const automatic = platform === 'darwin', dictionaries = {};
  if (!automatic) {
    session.on('spellcheck-dictionary-download-begin', (_event, code) => { dictionaries[code] = 'loading'; });
    session.on('spellcheck-dictionary-download-failure', (_event, code) => { dictionaries[code] = 'failed'; });
    session.on('spellcheck-dictionary-initialized', (_event, code) => { dictionaries[code] = 'ready'; });
  }
  ipcMain.handle('embeddyn:spelling', async (event, asked) => {
    if (!trusted(event)) throw new Error('not for this page');
    const available = session.availableSpellCheckerLanguages, { languages, forget } = asked ?? {};
    if (typeof forget === 'string') session.removeWordFromSpellCheckerDictionary(forget);
    if (!automatic && Array.isArray(languages)) {
      const chosen = known(languages, available), active = chosen.length ? chosen : known([...app.getPreferredSystemLanguages(), ...FIRST], available);
      const again = active.some(code => dictionaries[code] === 'failed');
      if (again || active.join() !== session.getSpellCheckerLanguages().join()) {
        for (const code of active) if (dictionaries[code] === 'failed') delete dictionaries[code];
        if (again) session.setSpellCheckerLanguages([]);
        session.setSpellCheckerLanguages(active);
      }
    }
    return {
      automatic, available: offered(available), active: automatic ? [] : session.getSpellCheckerLanguages(),
      dictionaries: { ...dictionaries }, words: await session.listWordsInSpellCheckerDictionary(),
    };
  });
}

module.exports = { known, offered, textMenu, install };
