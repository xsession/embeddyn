// The Lab's theme, set before the page is drawn so that a light Lab never flashes dark. Loaded in <head>, not as a
// module. The choice is kept in this browser; without one the Lab is dark. studio.js has the button.
(() => {
  let kept = null;
  try { kept = localStorage.getItem('embeddynLabTheme'); } catch { /* a private window keeps nothing */ }
  document.documentElement.dataset.theme = kept === 'light' ? 'light' : 'dark';
})();
