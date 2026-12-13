// The documents of a board: what was fetched opens from this computer, the rest at its maker's site.
import { api, toast } from './store.js';

const KIND = { board: 'Manual', schematic: 'Schematic', chip: 'Microcontroller', part: 'Part', reference: 'Reference manual', page: 'Web page' };
const safe = (url) => (/^https?:\/\//.test(url || '') ? url : null);

/** Rows for a list of documents {kind, title, file, href, pages, problem}. */
export function documentRows(documents) {
  return documents.map((d) => {
    const row = document.createElement('div'), link = document.createElement('a'), note = document.createElement('small');
    row.className = `board-doc${d.file ? '' : ' away'}`;
    const href = d.file ? `/api/board-document?file=${encodeURIComponent(d.file)}` : safe(d.href || d.url);
    if (href) { link.href = href; link.target = '_blank'; link.rel = 'noopener noreferrer'; }
    link.textContent = d.title;
    link.title = d.file || d.problem || d.href || '';
    note.textContent = [KIND[d.kind] || d.kind, d.file ? (d.pages ? `${d.pages} pages` : 'here') : d.problem ? 'only in a browser' : 'at its maker'].join(' · ');
    row.append(link, note);
    return row;
  });
}

/** Fetch the documents of a dev board and show them in a small window over its card. */
export async function showDocuments(board, card, button) {
  const old = card.querySelector('.board-docs');
  if (old) { old.remove(); return; }
  button.disabled = true;
  const panel = document.createElement('div');
  panel.className = 'board-docs';
  panel.textContent = 'Fetching the manual and the datasheets…';
  card.append(panel);
  try {
    const found = await api('board/datasheets', { board });
    const where = document.createElement('small');
    where.textContent = found.documents.length ? `Kept in ${found.folder}` : 'No address of a document is known for this board.';
    panel.replaceChildren(...documentRows(found.documents), where);
  } catch (error) { panel.remove(); toast(error.message, true); }
  button.disabled = false;
}
