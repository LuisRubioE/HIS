// The cards as text in large letters, in place of their pictures (the owner, 28 Dec 2026: a player who
// does not see well cannot read the printed ones). Each player's choice, in this browser and for all
// games: "pic" (the printed card; the default) | "large" | "huge". The letters are the style sheet's
// (:root[data-cards]); a game whose cards have no picture only takes the size.
const KEY = 'castle-cards';
export const CARD_MODES = ['pic', 'large', 'huge'];
let _mode = null;
export function cardsMode() {
  if (!_mode) { let v = null; try { v = localStorage.getItem(KEY); } catch (_) { /* private mode */ } _mode = CARD_MODES.includes(v) ? v : 'pic'; }
  return _mode;
}
export const cardsAsText = () => cardsMode() !== 'pic';
function apply() { if (cardsAsText()) document.documentElement.dataset.cards = cardsMode(); else delete document.documentElement.dataset.cards; }
export function setCardsMode(v) {
  _mode = CARD_MODES.includes(v) ? v : 'pic';
  try { localStorage.setItem(KEY, _mode); } catch (_) { /* private mode: for this visit */ }
  apply();
  document.dispatchEvent(new CustomEvent('castle-cards'));        // the page draws its cards again
}
apply();

const esc = (s) => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
/** The printed card is in another language than the page (Spanish pictures: TM's, in es/; no Chinese ones): its text goes with it. */
export const foreignPic = (pic) => !!pic && !!window.I18N && window.I18N.lang !== 'en' && !pic.includes(`/${window.I18N.lang}/`);
/** A card in words, for the box that follows the mouse; pic: beside its picture. */
export function cardTextHtml(c, pic = '') {
  const kind = c.card_type || (c.is_home_card ? 'home' : c.mandatory_event ? 'mandatory' : 'event');
  const cp = c.ops_value != null && !['response', 'combat'].includes(kind) ? ` · ${esc(c.ops_value)} CP` : '';
  return `${pic ? `<img src="${esc(pic)}" alt="">` : ''}<div class="card-words"><strong>${esc(c.name)}</strong><div class="card-words-kind"><span>${esc(kind)}</span>${cp}</div>${c.description ? `<div class="card-words-text">${esc(c.description)}</div>` : ''}</div>`;
}
/** A text's paragraphs, close together: its blank lines take too much room in large letters. Only once it is in
 *  the player's language (the dictionaries know the text whole); `was`, the text as the server sent it. */
export function setParagraphs(box, was) {
  if (!box || box.querySelector('p') || (window.I18N && window.I18N.lang !== 'en' && box.textContent === was)) return;
  const ps = box.textContent.split(/\n+/).map(s => s.trim()).filter(Boolean);
  box.innerHTML = ps.map(s => `<p translate="no"${s.length < 6 ? ' class="is-or"' : ''}>${esc(s)}</p>`).join('');
}
/** Nothing of a long text is left out of the window: its letters give way, never below the usual size. */
export function fitWords(box, was) {
  const w = box.querySelector('.card-words'); if (!w) return;
  setParagraphs(w.querySelector('.card-words-text'), was);
  w.style.fontSize = '';
  for (let px = parseFloat(getComputedStyle(w).fontSize); box.offsetHeight > window.innerHeight - 16 && px > 15; px -= 1) w.style.fontSize = `${px}px`;
}

/** The buttons of the card open in the hand: from the picture to the words and back, and the size. */
export function cardModeButtons() {
  const m = cardsMode(), box = document.createElement('div');
  box.className = 'card-mode';
  const b = (to, text, title) => `<button type="button" class="btn-ghost btn-sm" data-to="${to}" title="${title}" aria-label="${title}">${text}</button>`;
  box.innerHTML = m === 'pic' ? b('large', 'Aa', 'Read the cards as text, in large letters')
    : `${m === 'huge' ? b('large', 'A−', 'Smaller letters') : b('huge', 'A+', 'Larger letters')}${b('pic', '🖼', 'See the printed cards')}`;
  box.addEventListener('click', (e) => { const x = e.target.closest('[data-to]'); if (!x) return; e.stopPropagation(); setCardsMode(x.dataset.to); });
  return box;
}

// The size of the hand's cards (a player who does not see well, 28 Dec 2026): 1 is the usual; each player's, in
// this browser and for all games. The style sheet multiplies by --hk the row, the open card and the one under the mouse.
const SIZE_KEY = 'castle-hand-size', MIN = .8, MAX = 2.6;
let _size = null;
const fits = (v) => Math.min(MAX, Math.max(MIN, Math.round((+v || 1) * 20) / 20));
export function handSize() {
  if (_size == null) { try { _size = fits(localStorage.getItem(SIZE_KEY)); } catch (_) { _size = 1; } }
  return _size;
}
function paintSize() { if (handSize() === 1) document.documentElement.style.removeProperty('--hk'); else document.documentElement.style.setProperty('--hk', handSize()); }
export function setHandSize(v, keep = true) {
  _size = fits(v); paintSize();
  if (keep) try { localStorage.setItem(SIZE_KEY, _size); } catch (_) { /* private mode: for this visit */ }
  document.querySelectorAll('.hand-size button').forEach(b => { b.disabled = b.dataset.by < 0 ? _size <= MIN : _size >= MAX; });
}
paintSize();
/** The hand's − and +, and (with a mouse) its upper edge, which can be dragged. */
export function handSizer(sec) {
  const box = document.createElement('div');      // the title's own spans are hidden there
  box.className = 'hand-size';
  box.innerHTML = '<button type="button" class="btn-ghost btn-sm" data-by="-0.2" title="Smaller cards" aria-label="Smaller cards">−</button><button type="button" class="btn-ghost btn-sm" data-by="0.2" title="Larger cards" aria-label="Larger cards">+</button>';
  box.addEventListener('click', (e) => { const b = e.target.closest('[data-by]'); if (b) setHandSize(handSize() + +b.dataset.by); });
  const edge = document.createElement('div');
  edge.className = 'hand-edge'; edge.title = 'Drag to make the cards larger or smaller';
  edge.addEventListener('pointerdown', (e) => {
    const y = e.clientY, k = handSize(), h = (sec.querySelector('.tm-dock-face')?.offsetHeight || 103) / k;
    edge.setPointerCapture(e.pointerId); e.preventDefault();
    const move = (m) => setHandSize(k + (y - m.clientY) / h, false);
    const end = () => { edge.removeEventListener('pointermove', move); setHandSize(handSize()); };
    edge.addEventListener('pointermove', move);
    edge.addEventListener('pointerup', end, { once: true }); edge.addEventListener('pointercancel', end, { once: true });
  });
  sec.appendChild(edge);
  queueMicrotask(() => setHandSize(handSize(), false));
  return box;
}
