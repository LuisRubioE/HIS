// One more click before a decision that binds goes to the server (the owner, 26 Dec 2026).
//
// Every write of a game passes by here (castle-api.js, setGate). A decision taken with a single click
// that cannot be undone is asked for first, next to the place of the click. What was already
// confirmed is not asked twice: one yes holds for everything that click sends. A decision filled in
// before it is sent (losses, a retreat, a deal) is asked for only by who wants to be asked for all.
//
// Each player chooses, in this browser: "all" | "once" (what cannot be undone; the default) |
// "never"; and "don't ask me again in this game". The moderator is never asked: they can undo.
const KEY = 'castle-confirm', gameKey = (id) => `castle-noask-${id}`;
export const MODES = ['all', 'once', 'never'];
const read = (k) => { try { return localStorage.getItem(k); } catch (_) { return null; } };          // private mode: the default
const write = (k, v) => { try { v == null ? localStorage.removeItem(k) : localStorage.setItem(k, v); } catch (_) { /* private mode */ } };

export function confirmMode(gameId) {
  if (gameId != null && read(gameKey(gameId))) return 'never';
  const v = read(KEY);
  return MODES.includes(v) ? v : 'once';
}
export function setConfirmMode(v, gameId) { write(KEY, MODES.includes(v) ? v : null); if (gameId != null) write(gameKey(gameId), null); }
export function noAskInGame(gameId) { write(gameKey(gameId), '1'); }

// ── what each write is: 'once', one click and no way back; 'all', filled in first or it can be taken
// back; null, not a decision (a plan one may cancel, a setting, the free board) ─────────────────────
const FILLED = new Set(['losses', 'retreat', 'keep', 'awards', 'pass', 'first', 'order', 'place', 'resume', 'close']);
const RULES = [
  [/^cards\/\d+\/play$/, (b, g) => (g === 'tm' && b.play_type !== 'event' ? 'all' : 'once')],      // TM: a card for its CP can be taken back
  [/^cards\/(give|\d+\/(show|discard-hand|secret-discard)|random-discard)$/, 'once'],
  [/^(show-hand|show-hand-public)$/, 'once'],
  [/^end-turn$/, (b, g) => (g === 'tm' ? 'all' : 'once')],      // TM: its dialog has just asked which pass, and that for the phase is taken back with Resume
  [/^events\/[a-z0-9-]+(\/(start|pick|submit))?$/, 'once'],
  [/^tm\/engagement$/, (b) => (FILLED.has(b.action) ? 'all' : 'once')],
  [/^tm\/impulse-gate$/, (b) => (b.action === 'pass' ? 'all' : 'once')],
  [/^tm\/(impulse\/(done|give-up)|move|passage|foreign-war|papacy-war|port-retreat|siege-begin|siege-retreat|cartography|weddings|event|nasrid-surrender-choice|boabdil|conditional-succession|draw-cp-resource|draw-naval-to-loot)$/, 'once'],
  [/^tm\/(minors\/resolve|headlines\/(play-current|end-impulse)|espionage\/[a-z-]+|diplomacy\/[a-z-]+|colonies\/.+\/(take-to-hand|discard|random-to-hand|random-discard|send-to-loot|send-to-hand|random-to-loot))$/, 'once'],
  [/^tm\/(actions|assault|piracy|nao-piracy|found-settlement|holy-war|barcelona|senlis|spain-extend|plague|cp|event-cp|dismount|kemal-back|replacements|ns-improvements|resources\/(roll|assign)|headlines\/(submit|pick-minor-power)|spring\/[a-z-]+)$/, 'all'],
  // IE: how often one is asked is a setting; "not now" to a response card, one click by who asks for all
  [/^ie\/action$/, (b) => (b.kind === 'resp_mode' || b.kind === 'gw_say' ? null : b.kind === 'respond' && !(b.args || {}).card ? 'all' : 'once')],
  [/^ie\/(passage|militarism|alliance-choice|prep-discard|land-battle\/(declare|answer)|naval-battle\/answer|ng\/(reveal|take-unification))$/, 'once'],
  [/^ie\/(ng\/select|land-battle|naval-battle|chain\/add|industrialization)$/, 'all'],
  [/^pip\/(turn1\/respond|turn1\/macedonian\/(commit|gift)|conclave\/(choose|roll|assign|declare|reroll)|pope-conclave|chivalry\/submit|edicts\/submit|romanos\/pick|minors\/resolve)$/, 'once'],
  [/^cos\/(keep-offer|year|move|battle|control|upkeep|relations\/resolve)$/, 'all'],
  [/^diplomacy\/proposals\/\d+\/respond$/, 'once'],
  [/^diplomacy\/(propose|ready|end-round)$/, 'all'],
  [/^(board-portuguese|spain-board|stored-loot)\/.+$/, 'all'],
];
export function bindingLevel(method, path, body, gameType) {
  const p = (/^\/games\/\d+\/([^?]+)/.exec(path) || [])[1];
  if (method !== 'POST' || !p) return null;
  const r = RULES.find(([re]) => re.test(p));
  return r ? (typeof r[1] === 'function' ? r[1](body || {}, gameType) : r[1]) : null;
}

// ── the click behind the write ──────────────────────────────────────────────────────────────────
const RECENT = 8000;                       // a write long after any click is the page's own: nobody to ask
let _click = { n: 0, at: 0, el: null, x: null, y: null, html: '', text: '' }, _yes = -1, _ctx = () => ({}), _open = null;
export function alreadyConfirmed() { _yes = _click.n; }
export function setConfirmContext(fn) { _ctx = fn; }      // () → { gameId, gameType, seat, card(id) → name }

if (typeof document !== 'undefined') {
  document.addEventListener('click', (e) => {
    const t = e.target, el = t && t.closest ? t.closest('button, [role="menuitem"], .tm-radial-seg') : null;
    const r = el && !e.clientX && !e.clientY ? el.getBoundingClientRect() : null;      // Enter on a button: no pointer
    _click = { n: _click.n + 1, at: Date.now(), el, html: el ? el.innerHTML : '', text: el ? label(el) : '', about: el ? about(el) : '', filled: !!(el && el.type === 'submit' && el.closest('form')), open: !!(el && el.dataset.open),
      x: r ? r.left + r.width / 2 : e.clientX, y: r ? r.bottom : e.clientY };
  }, true);
  // the browser's own questions count too
  const ask = window.confirm && window.confirm.bind(window);
  if (ask) window.confirm = (m) => { const v = ask(m); if (v) alreadyConfirmed(); return v; };
}
function label(el) {
  const t = (el.getAttribute('data-confirm') || el.innerText || el.getAttribute('aria-label') || el.title || '').replace(/\s+/g, ' ').trim();
  return t.length > 140 ? `${t.slice(0, 138)}…` : t;
}

// what the button is about: the title of its panel (whose battle, which phase), as the page shows it
function about(el) {
  const box = el.closest('.tm-engage, .panel, [role="dialog"], section'), t = box && box.querySelector('.tmb-title, .section-title, h3, h2');
  const s = t && !t.contains(el) ? (t.innerText || '').replace(/\s+/g, ' ').trim() : '';
  return s.length > 90 ? '' : s;
}

export async function gate(method, path, body) {
  const c = _ctx() || {}, click = _click;
  let level = bindingLevel(method, path, body, c.gameType);
  if (!level || !c.seat || c.seat === 'moderator') return true;
  const final = level === 'once', mode = confirmMode(c.gameId);
  if (click.filled || click.open) level = 'all';         // a form: chosen first, then sent; a step with a way back (data-open)
  if (mode === 'never' || (level === 'all' && mode !== 'all')) return true;
  if (_yes === click.n || !click.at || Date.now() - click.at > RECENT) return true;
  const card = /\/cards\/(\d+)\//.exec(path);
  const ok = await askHere({ about: card ? '' : click.about, what: click.text, card: card && c.card ? c.card(+card[1]) : '', final, gameId: c.gameId, x: click.x, y: click.y });
  if (ok) { alreadyConfirmed(); return true; }
  const b = click.el;                      // the button as it was before the click: many wait, disabled, for an answer
  setTimeout(() => { if (b && b.isConnected) { b.disabled = false; if (b.innerHTML !== click.html) b.innerHTML = click.html; } }, 0);
  return false;
}

const esc = (s) => String(s ?? '').replace(/[&<>"']/g, ch => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[ch]));
function askHere({ about: of, what, card, final, gameId, x, y }) {
  if (_open) _open(false);
  return new Promise((resolve) => {
    const from = document.activeElement, box = document.createElement('div');
    box.className = 'castle-ask'; box.setAttribute('role', 'alertdialog'); box.setAttribute('aria-modal', 'true'); box.setAttribute('aria-labelledby', 'castle-ask-t');
    box.innerHTML = `<div class="castle-ask-t" id="castle-ask-t">${final ? 'This cannot be undone' : 'Shall I send it?'}</div>
      ${of ? `<div class="castle-ask-a">${esc(of)}</div>` : ''}${card ? `<div class="castle-ask-w"><strong>${esc(card)}</strong></div>` : ''}${what ? `<div class="castle-ask-w">${esc(what)}</div>` : ''}
      <div class="castle-ask-b"><button type="button" class="btn-ghost" data-no>Cancel</button><button type="button" class="btn-primary" data-yes>Confirm</button></div>
      <label class="castle-ask-n"><input type="checkbox" data-noask> <span>Don't ask me again in this game</span></label>`;
    const veil = document.createElement('div'); veil.className = 'castle-ask-veil';
    const t0 = Date.now();
    const done = (v) => {
      if (_open !== done) return;
      _open = null;
      if (v && box.querySelector('[data-noask]').checked && gameId != null) noAskInGame(gameId);
      document.removeEventListener('keydown', key, true); box.remove(); veil.remove();
      if (from && from.isConnected && from.focus) from.focus({ preventScroll: true });
      resolve(v);
    };
    const key = (e) => {
      if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); done(false); }
      else if (e.key === 'Tab') {
        const f = [...box.querySelectorAll('button, input')], i = f.indexOf(document.activeElement);
        e.preventDefault(); f[(i + (e.shiftKey ? f.length - 1 : 1)) % f.length].focus();
      }
    };
    _open = done;
    document.addEventListener('keydown', key, true);
    veil.addEventListener('click', () => { if (Date.now() - t0 > 350) done(false); });
    box.querySelector('[data-no]').addEventListener('click', () => done(false));
    box.querySelector('[data-yes]').addEventListener('click', () => { if (Date.now() - t0 > 350) done(true); });      // the second half of a double click is no yes
    if (matchMedia('(max-width: 700px)').matches) document.querySelectorAll('.castle-toast:not([data-stay])').forEach(t => t.remove());      // they lie over its buttons on a phone
    document.body.append(veil, box);
    // where the click was, whole on the screen; on a phone, over the foot of the window (CSS)
    if (x != null && !matchMedia('(max-width: 700px)').matches) {
      const w = box.offsetWidth, h = box.offsetHeight, m = 10;
      box.style.left = `${Math.max(m, Math.min(x - w / 2, innerWidth - w - m))}px`;
      box.style.top = `${y + 14 + h + m <= innerHeight ? y + 14 : Math.max(m, y - h - 14)}px`;
      box.classList.add('is-here');
    }
    box.querySelector('[data-no]').focus({ preventScroll: true });
  });
}
