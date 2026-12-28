// What the Lab's page may ask of the desktop app. In a browser there is no window.embeddynDesktop.
const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('embeddynDesktop', {
  /** {languages: ['hu', 'en-US'] | [] for the system's, forget: a word of one's own} → {automatic, available, active, dictionaries, words} */
  spelling: asked => ipcRenderer.invoke('embeddyn:spelling', asked),
  /** The text menu's "Spelling languages…" was chosen. */
  onSpellingLanguages: callback => { ipcRenderer.on('embeddyn:spelling-languages', () => callback()); },
});
