// "Since your last visit", on the map (25 Dec 2026; the idea is the Twilight Struggle page's): what the
// others did, one impulse at a time, with the card played, what it did in a few lines and its places lit
// up on the map. With nothing new, the last impulses of the table, for whoever wants to see them again.
// A pill at the foot of the map opens it; ‹ and › (or the arrow keys) go through it.
import { TM_SCHEME } from './tm-journal.js?v=12';
import { stopAnim, atFoot } from './play-anim.js?v=2';

const PLAY = new Set(['play_ops', 'play_event', 'player_passed']);
const TELL = new Set(['action', 'winter', 'spring', 'headlines', 'diplomacy', 'prep', 'end']);
const MAX = 6;
const _seen = new Map();         // game → the last new line already gone through or put away
let R = null;                    // { gameId, steps, at, fresh, o }

const esc = (s) => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);
const textOf = (html) => { const d = document.createElement('div'); d.innerHTML = html; d.querySelectorAll('details, .log-card-desc').forEach(x => x.remove()); return d.textContent; };

// The places a line names: whole names, the longest first ("Castelo Branco" before "Branco")
let _re = null, _ids = null, _of = null;
export function placesIn(text, places) {
  if (_of !== places) {
    _of = places; _ids = new Map(places.map(p => [p.name, p.id]));
    const names = [..._ids.keys()].sort((a, b) => b.length - a.length).map(n => n.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'));
    _re = new RegExp(`(?<![\\p{L}])(${names.join('|')})(?![\\p{L}])`, 'gu');
  }
  return [...text.matchAll(_re)].map(m => _ids.get(m[1]));
}

/* o: { gameId, entries (oldest first), isNew(e), isStruck(seq), lineHtml(e), summary(g) → html, me,
 *      scheme (tm-journal.js TM_SCHEME, or IE's), places: [{id, name}], show(ids), host (the map's box),
 *      cardPic(nid) → src, cardAttr, play(lines, box): the same on the map, moving (play-anim.js) } */
export function setReplay(o) {
  const levelOf = o.scheme.levelOf, groups = o.scheme.group(o.entries, { isStruck: o.isStruck }).filter(g => TELL.has(g.kind === 'impulse' ? 'action' : g.phase));
  const last = _seen.get(o.gameId) || 0;
  // the results (Key) say it best; the steps of a battle or a roll only when there is nothing else
  const live = (g) => { const all = g.lines.filter(e => !o.isStruck(e.sequence_number) && levelOf(e.action_type) <= 2), key = all.filter(e => levelOf(e.action_type) === 1 && !PLAY.has(e.action_type)); return key.length ? key : all; };
  const build = (g, keep) => {
    const lines = live(g).filter(e => keep(e) && !(g.kind === 'impulse' && e === g.start) && e.action_type !== 'message');
    if (!lines.length && !(g.kind === 'impulse' && keep(g.start))) return null;
    if (g.kind !== 'impulse' && lines.length < 2) return null;
    return { g, lines, all: g.lines.filter(e => keep(e) && !o.isStruck(e.sequence_number)) };
  };
  let steps = groups.map(g => build(g, e => o.isNew(e) && e.sequence_number > last)).filter(Boolean);
  const fresh = steps.length > 0;
  if (!fresh) steps = groups.filter(g => g.kind === 'impulse' && g.start.action_type !== 'player_passed').slice(-4).map(g => build(g, () => true)).filter(Boolean);
  const open = R && R.gameId === o.gameId && R.at >= 0;
  const id = open ? R.steps[R.at]?.g.id : null;
  if (R && R.gameId !== o.gameId) R.box?.remove();
  R = { box: R && R.gameId === o.gameId ? R.box : null, gameId: o.gameId, steps, fresh, o, at: open ? steps.findIndex(s => s.g.id === id) : -1 };
  draw();
}
document.addEventListener('tm:pick', () => closeReplay());
export function closeReplay() { if (R && R.at >= 0) { R.at = -1; draw(); } }

function put() {               // gone through: the next visit starts after it
  if (R.fresh) { _seen.set(R.gameId, Math.max(0, ...R.steps.flatMap(s => [s.g.start?.sequence_number || 0, ...s.lines.map(e => e.sequence_number)]))); }
}
function go(d) {
  const n = R.at + d;
  stopAnim();
  if (n >= R.steps.length) { put(); R.at = -1; R.done = true; draw(); R.o.show(null); return; }
  if (n < 0) return;
  R.at = n; draw(); act();
}
// the step on screen, moving: the card is already in the box
function act() { const s = R.steps[R.at]; if (s) R.o.play(s.all.filter(e => e !== s.g.start), () => R?.box?.querySelector('.tm-rp-t')); }
function draw() {
  const { o, steps, at } = R;
  const narrow = matchMedia('(max-width: 700px)').matches, home = narrow && at >= 0 ? document.body : o.host;      // a phone: under the map, over the bar
  let box = R.box?.isConnected ? R.box : o.host.querySelector(':scope > .tm-replay');
  if (!steps.length) { box?.remove(); return; }
  if (!box) {
    box = document.createElement('div'); box.className = 'tm-replay'; R.box = box;
    ['mousedown', 'touchstart', 'wheel', 'click'].forEach(t => box.addEventListener(t, e => e.stopPropagation(), { passive: true }));
    box.addEventListener('keydown', e => { if (e.key === 'ArrowRight') go(1); else if (e.key === 'ArrowLeft') go(-1); else if (e.key === 'Escape') { e.stopPropagation(); shut(); } });
  }
  if (box.parentNode !== home) home.appendChild(box);
  atFoot(o.host);
  const shut = () => { stopAnim(); R.at = -1; draw(); o.show(null); };
  if (at < 0) {
    const f = R.fresh && !R.done;
    box.className = `tm-replay${f ? ' is-new' : ''}`;
    box.innerHTML = `<button type="button" class="tm-rp-pill" title="What happened, one impulse at a time, on the map">${f ? `▶ Since your last visit <b>${steps.length}</b>` : '▶ The last impulses'}</button>`;
    box.querySelector('button').addEventListener('click', () => { stopAnim(); R.at = 0; draw(); act();
      if (narrow) o.host.scrollIntoView({ block: 'start' });      // the map above, what happened under it
 box.querySelector('[data-r="1"]')?.focus({ preventScroll: true }); });
    return;
  }
  const { g, lines } = steps[at], nid = g.kind === 'impulse' && g.start.action_type !== 'player_passed' ? g.start.action_data?.card_natural_id : null;
  const told = lines.map(e => ({ e, html: o.lineHtml(e) }));
  const ids = new Set();
  told.forEach(({ e, html }) => { if (!PLAY.has(e.action_type)) placesIn(textOf(html), o.places).forEach(i => ids.add(i)); });
  const who = g.faction === o.me ? 'You' : (o.scheme.label[g.faction] || ''), pic = nid ? o.cardPic(nid) : '';
  // where the places are not: over the foot of the map, or over its head
  box.className = `tm-replay is-open${o.low([...ids]) ? ' is-top' : ''}`;
  box.innerHTML = `<div class="tm-rp-box" style="--pc:${(g.faction && o.scheme.color[g.faction]) || 'var(--leaf)'}" role="dialog" aria-label="What happened">
    <div class="tm-rp-h"><span>${R.fresh && !R.done ? 'Since your last visit' : 'The last impulses'}</span><span class="tm-rp-n">${at + 1} / ${steps.length}</span><button type="button" data-x title="Close" aria-label="Close">✕</button></div>
    <div class="tm-rp-b">${pic ? `<img src="${esc(pic)}" alt="" ${o.cardAttr}="${nid}">` : ''}
      <div class="tm-rp-t"><div class="tm-rp-w">${g.kind === 'impulse' ? `<strong>${esc(who)}</strong> ${o.summary(g)}` : `<strong>${esc(o.scheme.phaseLabel(g.phase))}</strong>`}</div>
      <ul>${told.slice(0, MAX).map(x => `<li>${x.html}</li>`).join('')}</ul>${told.length > MAX ? `<div class="tm-rp-m">and ${told.length - MAX} more in the journal</div>` : ''}</div></div>
    <div class="tm-rp-f"><button type="button" class="btn-ghost btn-sm" data-r="-1" ${at ? '' : 'disabled'}>‹ Before</button><button type="button" class="btn-primary btn-sm" data-r="1">${at + 1 < steps.length ? 'Next ›' : 'Done ✓'}</button></div></div>`;
  box.querySelectorAll('.log-card-desc, details').forEach(x => x.remove());
  box.querySelector('[data-x]').addEventListener('click', shut);
  box.querySelectorAll('[data-r]').forEach(b => b.addEventListener('click', () => { go(Number(b.dataset.r)); R.box?.querySelector('[data-r="1"]')?.focus({ preventScroll: true }); }));
  o.show([...ids]);
}
