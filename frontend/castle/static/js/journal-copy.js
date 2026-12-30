// Copying the journal (the owner, 30 Dec 2026: "it is not easy now to copy and paste it"). One line for
// each entry, in the reader's language, without the buttons of the page; and the journal is not drawn
// again under a text being selected (holdWhileSelecting).
import { toast } from './toast.js?v=3';

// entries: as buildLine draws them. The lines are drawn out of sight so that the page's translation
// (static/js/i18n.js, which works on the document) reads them, then taken as plain text.
async function asText(entries, buildLine) {
  const box = document.createElement('div');
  box.className = 'log-copying';
  box.setAttribute('aria-hidden', 'true');
  for (const e of entries) {
    const line = buildLine(e);
    line.querySelectorAll('button').forEach(b => b.remove());
    box.appendChild(line);
  }
  document.body.appendChild(box);
  try {
    await new Promise(r => setTimeout(r, 30));
    return linesOf(box);
  } finally { box.remove(); }
}

export function linesOf(box) {
  return [...box.querySelectorAll('.log-entry')].map(div => {
    const one = s => (div.querySelector(s)?.innerText || '').replace(/[ \t\u00a0]+/g, ' ').replace(/\n\s*\n+/g, '\n').trim();
    const struck = div.classList.contains('log-undone') ? ' ✗' : '';
    return `${one('.log-seq')}${struck} ${one('.log-time')}  ${one('.log-content').replace(/^•\s*/, '')}`.trim();
  }).join('\n');
}

// Safari takes to the clipboard only what is promised inside the click: the text goes as a promise
async function toClipboard(text) {
  try {
    if (window.ClipboardItem && navigator.clipboard?.write) {
      await navigator.clipboard.write([new ClipboardItem({ 'text/plain': text.then(t => new Blob([t], { type: 'text/plain' })) })]);
      return true;
    }
  } catch { /* the next way */ }
  const t = await text;
  try { await navigator.clipboard.writeText(t); return true; } catch { /* the next way */ }
  const f = document.createElement('textarea');
  f.value = t; f.className = 'log-copying';
  document.body.appendChild(f); f.select();
  let ok = false;
  try { ok = document.execCommand('copy'); } catch { ok = false; }
  f.remove();
  return ok;
}

export async function copyLines(entries, buildLine) {
  if (!entries.length) { toast('No lines to copy'); return; }
  const n = entries.length;
  if (await toClipboard(asText(entries, buildLine))) toast(n === 1 ? 'Copied: 1 line' : `Copied: ${n} lines`);
  else toast('The browser did not let CASTLE copy: select the text and copy it');
}

// The "Copy" of the journal's bar. choices(): [{label, entries}], read when it opens (newest first).
export function copyButton(choices, buildLine) {
  const det = document.createElement('details');
  det.className = 'tmj-copy';
  det.innerHTML = '<summary class="btn-ghost btn-sm" title="Copy the journal as text, at the detail chosen">Copy</summary><div class="tmj-copy-menu"></div>';
  const menu = det.querySelector('.tmj-copy-menu');
  const away = ev => { if (!det.isConnected || !det.contains(ev.target)) det.open = false; };
  det.addEventListener('toggle', () => {
    document[det.open ? 'addEventListener' : 'removeEventListener']('click', away);
    if (!det.open) return;
    menu.innerHTML = '';
    for (const c of choices()) {
      const b = document.createElement('button');
      b.type = 'button'; b.className = 'btn-ghost btn-sm';
      b.innerHTML = '<span></span> <small></small>';
      b.querySelector('span').textContent = c.label;
      b.querySelector('small').textContent = c.entries.length;
      b.disabled = !c.entries.length;
      b.addEventListener('click', () => { det.open = false; copyLines(c.entries, buildLine); });
      menu.appendChild(b);
    }
  });
  return det;
}

// While a text of the journal is selected, a redraw waits: it would take the selection away
let held = null;
export function holdWhileSelecting(sec, redraw) {
  const s = window.getSelection?.();
  const inside = s && !s.isCollapsed && s.toString().trim() && sec.contains(s.anchorNode) && !/^(TEXTAREA|INPUT)$/.test(document.activeElement?.tagName || '');
  if (!inside) { held = null; return false; }
  held = redraw;
  return true;
}
if (typeof document !== 'undefined') document.addEventListener('selectionchange', () => {
  if (!held || !window.getSelection().isCollapsed) return;
  const f = held; held = null;
  setTimeout(f, 0);
});
