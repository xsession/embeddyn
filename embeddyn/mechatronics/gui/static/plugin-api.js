// For the pages of plugins (embeddyn/plugins.py): the look of the Lab, its open project and run, and the plugin's own routes.
//
//   <link rel="stylesheet" href="/style.css">
//   <script type="module">
//     import { plugin, project, on } from '/plugin-api.js';
//     const answer = await plugin('summary');                 // GET  /api/plugin/<id>/summary
//     await plugin('save', { limit: 3 });                     // POST, with a body
//   </script>
//
// The page is a frame in the Lab. Opened by itself it still works, without a project.
const lab = (() => { try { return window.parent !== window ? window.parent.embeddynLab ?? null : null; } catch { return null; } })();
export const id = location.pathname.split('/')[2];

/** Ask a route of this plugin: GET with `query`, or POST when a body is given. */
export async function plugin(name, body, query = {}) {
  const more = new URLSearchParams(query).toString();
  const response = await fetch(`/api/plugin/${id}/${name}${more ? `?${more}` : ''}`, body === undefined ? {} : { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
  const answer = await response.json().catch(() => ({ error: response.statusText }));
  if (!response.ok) throw new Error(answer.detail || answer.error || response.statusText);
  return answer;
}

/** The project that is open in the Lab (its nodes, wires and signals; to read), or null. */
export const project = () => lab?.state?.graph ?? null;
/** The run of the Lab: {session, status, names, units, …}, or null. */
export const run = () => lab?.state?.session ?? null;

/** Something happened in the Lab: 'run-started', 'run-ended', 'graph-changed', 'graph-loaded', 'selection', … */
export function on(name, call) {
  const heard = (event) => call(event.detail);
  lab?.bus?.addEventListener(name, heard);
  window.addEventListener('pagehide', () => lab?.bus?.removeEventListener(name, heard));
}

// the theme of the Lab, now and when it changes
const top = (() => { try { return window.parent.document.documentElement; } catch { return null; } })();
const follow = () => { document.documentElement.dataset.theme = top?.dataset.theme || 'dark'; };
follow();
if (top && top !== document.documentElement) {
  const watch = new MutationObserver(follow);
  watch.observe(top, { attributes: true, attributeFilter: ['data-theme'] });
  window.addEventListener('pagehide', () => watch.disconnect());
}
