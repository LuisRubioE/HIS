// The Tanto Monta game page, laid out as one table (the owner's mock-up, 21 Dec 2026):
// a compact masthead with the powers in impulse order (VP, cards, who acts now),
// the board area on the left (the map, or another board chosen above it, with a
// way back to the map), the hand always in sight at its foot, and a side column with
// what is asked now (#tm-now: events, battles, the phases, the impulse) and the journal. TM and IE games (below); the other games keep their page.
//
// The sections are the page's own (index.html): this moves them into the layout
// and puts each back where it came from when another game is opened.
//
// Imperial Elegy has the same page (22 Dec 2026, the owner: "following all the premises of
// what we have now in TM"): its boards' tabs (#ie-tabs, ie-map.js) take the place of TM's,
// and the impulse panel of its sequence of play (ie-impulse.js) goes in #ie-impulse.

const GAMES = {
  tm: {
    tabs: 'tm-tabs', impulse: 'tm-impulse',
    order: ['muslim', 'portugal', 'spain', 'france'],
    label: { muslim: 'Muslim', portugal: 'Portugal', spain: 'Spain', france: 'France' },
    color: { muslim: '#2e7d32', portugal: '#8e1f4f', spain: '#c9a227', france: '#1565c0' },
    vpTitle: 'Power Board and VP',
  },
  ie: {
    tabs: 'ie-tabs', impulse: 'ie-impulse',
    order: ['germany', 'uk', 'france', 'austria', 'russia', 'ottoman'],          // 4.3 (sequence.ORDER)
    label: { germany: 'Germany', uk: 'UK', france: 'France', austria: 'Austria', russia: 'Russia', ottoman: 'Ottoman' },
    // the counters' colours (ie-board.json), Germany and Russia lightened for the dark masthead
    color: { germany: '#8d8d8d', uk: '#c8352f', france: '#2f80c8', austria: '#e3b11f', russia: '#e9e4d8', ottoman: '#2a9a4c' },
    vpTitle: 'Player Display: VP, stability, manpower and industry',
  },
};
import { fullChanged, fullMine, fullPanel, fullPrefs, fullOn } from './table-full.js?v=1';
import { handSizer } from './card-text.js?v=1';
const cfgOf = (game) => (game && GAMES[game.game_type_code]) || null;

const moved = [];          // [element, parent, nextSibling]
let shell = null, shellCode = null, tabsObs = null;

function move(el, into) {
  if (!el || el.parentNode === into) return;
  moved.push([el, el.parentNode, el.nextSibling]);
  into.appendChild(el);
}

function restore() {
  for (let i = moved.length - 1; i >= 0; i--) {
    const [el, parent, next] = moved[i];
    if (parent) parent.insertBefore(el, next && next.parentNode === parent ? next : null);
  }
  moved.length = 0;
}

function esc(s) {
  return String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);
}

// ── What the page shows in the narrow layout (phones and small tablets): the map, and over
// it one sheet at a time, opened from the bar at the foot: what is asked now, the hand, the
// journal, the table (the owner, 25 Dec 2026: the redesign). On a wide screen there are no sheets.
const NARROW = '(max-width: 1100px)';
export const shellNarrow = () => typeof matchMedia === 'function' && matchMedia(NARROW).matches;
// On a wide screen the side column shows one of its three parts at a time, by its tabs: what is
// asked now, the journal, the table (players, tools). My move opens the first; else the journal.
const SHEETS = [['now', '⏳', 'Now'], ['journal', '📖', 'Journal'], ['table', '⚙', 'Table']];
export function shellPart(name) {
  document.body.dataset.tmPart = name;
  document.querySelectorAll('.tm-side-tabs [data-part]').forEach(b => {
    const on = b.dataset.part === name;
    b.classList.toggle('is-on', on); b.setAttribute('aria-selected', on ? 'true' : 'false');
  });
  const side = shell?.querySelector('.tm-shell-side');
  if (side && side.scrollTop) side.scrollTop = 0;
}
const partOf = (el) => (el.closest('#tm-now') ? 'now' : el.closest('.tm-side-journal') ? 'journal' : el.closest('.tm-side-table') ? 'table' : null);
export function shellOn() { return !!(shell && shell.isConnected); }
export function shellSheet(name) {
  if (name) document.body.dataset.tmSheet = name; else delete document.body.dataset.tmSheet;
  document.querySelectorAll('#tm-phone-nav [data-sheet]').forEach(b => {
    const on = (b.dataset.sheet || '') === (name || '');
    b.classList.toggle('is-on', on); b.setAttribute('aria-pressed', on ? 'true' : 'false');
  });
}
// Bring a panel of the side column into view and flash it. False when it is not in the column.
export function shellShow(el) {
  if (!shell || !el) return false;
  const side = shell.querySelector('.tm-shell-side');
  if (!side || !side.contains(el)) return false;
  if (partOf(el)) shellPart(partOf(el));
  fullPanel(true);
  if (shellNarrow()) {
    shellSheet(partOf(el));
    el.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
  } else side.scrollTo({ top: Math.max(0, el.getBoundingClientRect().top - side.getBoundingClientRect().top + side.scrollTop - 8 - (side.querySelector('.tm-side-head')?.offsetHeight || 0)), behavior: 'smooth' });
  el.classList.add('tm-flash'); setTimeout(() => el.classList.remove('tm-flash'), 2200);
  return true;
}
// Where the panels that ask something go: the one place of the page for "what do I do now"
export const nowHost = () => (shellOn() ? document.getElementById('tm-now') : null);
// My move or not: the frame of that place, and the mark on the phone's bar
let _wasMine = null, _picked = 0;       // when the reader last chose a tab: for a moment, nothing takes it from under them
// nor while a line is half written there (audit 3, PAGEA-1: the page now goes on with the cursor in a box)
const _writing = () => { const a = document.activeElement; return !!a?.value && a.matches('textarea, input[type="text"]') && !!shell?.contains(a); };
export const shellPicked = () => Date.now() - _picked < 4000 || _writing();
export function shellMine(mine, cards) {
  // it becomes my move: what is asked. It is no longer mine: the tab stays, what I did is there
  if (_wasMine !== !!mine) { if (shellOn() && (mine || _wasMine === null) && !shellPicked() && !(_wasMine === null && _picked)) shellPart(mine ? 'now' : 'journal'); _wasMine = !!mine; }
  if (document.body.classList.contains('tm-my-move') !== !!mine) { document.body.classList.toggle('tm-my-move', !!mine); fullMine(!!mine); }
  const n = document.querySelector('#tm-phone-nav [data-n="hand"]');
  document.querySelector('.tm-side-tabs [data-part="now"]')?.classList.toggle('has-mine', !!mine);
  if (n && cards != null) n.textContent = cards ? String(cards) : '';
}
// The hand stays in sight at the foot of the page: its row of cards, folded or not. What else the
// hand's section draws (cards shown, objectives…) goes under it, in the page's flow.
export function shellHand(sec) {
  if (!shellOn() || !sec) return;
  const tail = shell.querySelector('.tm-hand-tail');
  const dock = sec.querySelector(':scope > .tm-dock');
  const box = shell.querySelector('.tm-shell-hand');
  box.classList.toggle('is-dock', !!dock);
  if (!dock) return;
  [...sec.children].forEach((n, i) => {
    if (n === dock || n.id === 'hand-error' || n.classList.contains('section-title')) return;
    if (i === 0) return;
    tail.appendChild(n);
  });
  const head = sec.querySelector(':scope > .section-title');
  if (head && !head.querySelector('.tm-hand-fold')) {
    const b = document.createElement('button');
    b.type = 'button'; b.className = 'btn-ghost btn-sm tm-hand-fold'; b.title = 'Fold or unfold your hand';
    const paint = () => { const f = document.body.classList.contains('tm-hand-folded'); b.textContent = f ? '▴' : '▾'; b.setAttribute('aria-expanded', f ? 'false' : 'true'); };
    b.addEventListener('click', () => {
      const f = document.body.classList.toggle('tm-hand-folded');
      try { localStorage.setItem(FOLD_KEY, f ? '1' : '0'); } catch (_) { /* private mode */ }
      paint();
    });
    paint();
    head.prepend(b);
    b.before(handSizer(sec));
  }
  shellMine(document.body.classList.contains('tm-my-move'), dock.querySelectorAll('.tm-dock-card').length);
}
const FOLD_KEY = 'castle-hand-folded';

// The map and the hand as wide as each player wants (a player who does not see well, 28 Dec 2026): the edge
// between them and the side column is dragged. Kept in this browser as a share of the table's width, so it
// holds in another window; none kept, the map takes the height of the window, as always (castle.css).
const WIDE_KEY = 'castle-map-width', W_MIN = .4, W_MAX = .85;
let _wide = 0;
try { _wide = +localStorage.getItem(WIDE_KEY) || 0; } catch (_) { /* private mode */ }
function setWide(v, keep = true) {
  _wide = v ? Math.min(W_MAX, Math.max(W_MIN, v)) : 0;
  const d = document.documentElement;
  d.classList.toggle('map-wide', !!_wide);
  if (_wide) d.style.setProperty('--map-share', _wide); else d.style.removeProperty('--map-share');
  if (keep) try { if (_wide) localStorage.setItem(WIDE_KEY, String(Math.round(_wide * 1000) / 1000)); else localStorage.removeItem(WIDE_KEY); } catch (_) { /* private mode */ }
}
function wideEdge(main) {
  const edge = document.createElement('div');
  edge.className = 'map-edge'; edge.tabIndex = 0;
  edge.setAttribute('role', 'separator'); edge.setAttribute('aria-orientation', 'vertical');
  edge.title = 'Drag to make the map and your hand wider or narrower; double click for the usual size';
  edge.setAttribute('aria-label', 'Width of the map and of your hand');
  const share = () => main.getBoundingClientRect().width / shell.getBoundingClientRect().width;
  edge.addEventListener('pointerdown', (e) => {
    if (e.button) return;
    const x = e.clientX, w = main.getBoundingClientRect().width, all = shell.getBoundingClientRect().width;
    edge.setPointerCapture(e.pointerId); e.preventDefault(); edge.focus({ preventScroll: true });
    let moved = false;
    const move = (m) => { if (!moved && Math.abs(m.clientX - x) < 3) return; moved = true; setWide((w + m.clientX - x) / all, false); };
    const end = () => { edge.removeEventListener('pointermove', move); if (moved) setWide(share()); };      // what is seen, not what was asked beyond the limits
    edge.addEventListener('pointermove', move);
    edge.addEventListener('pointerup', end, { once: true }); edge.addEventListener('pointercancel', end, { once: true });
  });
  edge.addEventListener('dblclick', () => setWide(0));
  edge.addEventListener('keydown', (e) => {
    const by = { ArrowLeft: -.03, ArrowRight: .03 }[e.key];
    if (by) setWide(share() + by); else if (e.key === 'Home') setWide(0); else return;
    e.preventDefault();
  });
  main.appendChild(edge);
  setWide(_wide, false);
}
export function shellHandClear() { shell?.querySelector('.tm-hand-tail')?.replaceChildren(); }
export const shellHandTail = () => (shellOn() ? shell.querySelector('.tm-shell-hand.is-dock ~ .tm-hand-tail') : null);

// The whole screen for the table: the site's header, the game's head and the footer go away and
// the map, the panel, the hand and the journal stay (only the map had it, and what the game
// asked was then out of sight). Esc, or the button again, brings the page back.
// table-full.js lays it out: the map fills the window and the rest floats over it.
export function shellFullScreen(on, { window: only = false } = {}) {
  const cls = document.body.classList, was = cls.contains('tm-table-mode');
  const want = on == null ? !was : !!on;
  if (want === was) return;
  cls.toggle('tm-table-mode', want);
  fullChanged(want);
  if (only) { requestAnimationFrame(() => window.dispatchEvent(new Event('resize'))); return; }      // no click: the browser gives no screen
  const d = document, el = d.documentElement;
  try {
    if (want) { const p = (el.requestFullscreen || el.webkitRequestFullscreen)?.call(el); p?.catch?.(() => {}); }
    else if (d.fullscreenElement || d.webkitFullscreenElement) (d.exitFullscreen || d.webkitExitFullscreen).call(d);
  } catch (_) { /* no Fullscreen API (iPhone): the page alone fills the window */ }
  requestAnimationFrame(() => window.dispatchEvent(new Event('resize')));
}
document.addEventListener('fullscreenchange', () => {
  if (!document.fullscreenElement && document.body.classList.contains('tm-table-mode')) shellFullScreen(false);
});

let obs = [];
const sizeVar = (el, name, when = () => true) => {
  if (!el || typeof ResizeObserver === 'undefined') return;
  const o = new ResizeObserver(() => document.documentElement.style.setProperty(name,
    `${el.hidden || !when() ? 0 : Math.ceil(el.getBoundingClientRect().height)}px`));
  o.observe(el); obs.push(o);
};

// Lay the page out for a TM or IE game, or put it back for any other game.
export function applyTmShell(game) {
  const screen = document.getElementById('screen-game');
  if (!screen) return;
  const cfg = cfgOf(game), code = cfg ? game.game_type_code : null;
  document.body.classList.toggle('tm-shell-on', !!cfg);
  screen.classList.toggle('tm-shell', !!cfg);
  screen.classList.toggle('ie-shell', code === 'ie');
  if (shell && shellCode !== code) {           // another game, or one of another kind
    restore(); shell.remove(); shell = null; shellCode = null;
    if (tabsObs) { tabsObs.disconnect(); tabsObs = null; }
    obs.forEach(o => o.disconnect()); obs = [];
    document.getElementById('tm-pills')?.remove();
    document.getElementById('tm-phone-nav')?.remove();
    document.body.classList.remove('tm-my-move', 'tm-hand-folded', 'tm-site-open');
    document.getElementById('tm-site-menu')?.remove();
    delete document.body.dataset.tmPart; _wasMine = null; _picked = 0;
    shellSheet(null); shellFullScreen(false);
  }
  if (!cfg) {
    document.getElementById('tm-pills')?.remove();
    return;
  }
  if (shell && shell.isConnected) return;
  const tabs = document.getElementById(cfg.tabs);
  const layout = screen.querySelector('.game-layout');
  if (!tabs || !layout) return;
  shell = document.createElement('div');
  shellCode = code;
  shell.id = 'tm-shell';
  shell.className = 'tm-shell-grid';
  shell.innerHTML = `<div class="tm-shell-main"></div>
    <aside class="tm-shell-side" aria-label="Your impulse and the journal">
      <div class="tm-side-head"><div class="tm-side-tabs" role="tablist">${SHEETS.map(([k, i, l]) =>
        `<button type="button" role="tab" data-part="${k}" aria-selected="false"><span aria-hidden="true">${i}</span> <span>${l}</span></button>`).join('')}</div></div>
      <section id="tm-now" class="tm-now" aria-label="What to do now"></section>
      <section class="tm-side-journal" aria-label="Journal"></section>
      <section class="tm-side-table" aria-label="Table"><div id="tm-tools-body"></div></section>
    </aside>`;
  tabs.parentNode.insertBefore(shell, tabs);
  const main = shell.querySelector('.tm-shell-main'), side = shell.querySelector('.tm-shell-side');
  const now = shell.querySelector('#tm-now'), jour = shell.querySelector('.tm-side-journal');
  const [left, center, right] = layout.children;
  move(tabs, main);
  // whom the table waits for heads the column (on a phone, the page)
  const sideHead = shell.querySelector('.tm-side-head'), waitBar = document.getElementById('tm-waiting-bar');
  if (waitBar) { move(waitBar, sideHead); sideHead.prepend(waitBar); }
  shell.querySelector('.tm-side-tabs').addEventListener('click', (e) => { const b = e.target.closest('[data-part]'); if (b) { _picked = Date.now(); shellPart(b.dataset.part); } });
  shellPart(document.body.dataset.tmPart || 'journal');
  // the panels of the phases that ask something: beside the map, not under it
  ['diplomacy-section', 'tm-dipl-section', 'tm-esp-section', 'headlines-section', 'tm-spring-section']
    .forEach(id => move(document.getElementById(id), now));
  const hand = document.createElement('div');
  hand.className = 'tm-shell-hand';
  main.appendChild(hand);
  move(left, hand);
  const tail = document.createElement('div');
  tail.className = 'tm-hand-tail';
  main.appendChild(tail);
  wideEdge(main);
  // the actions of the impulse: tm-map.js draws them into #tm-impulse wherever it is
  // (IE: castle-app.js renderIEPanels puts ie-impulse.js's panel into #ie-impulse)
  const imp = document.getElementById(cfg.impulse);
  if (imp) move(imp, now);
  else {                               // created here: it goes away with the layout
    const n = document.createElement('div'); n.id = cfg.impulse; n.className = 'tm-tool text-sm'; n.hidden = true;
    now.appendChild(n);
  }
  move(center, jour);
  move(document.getElementById('mod-clocks'), shell.querySelector('.tm-side-table'));
  move(document.getElementById('my-table'), shell.querySelector('.tm-side-table'));
  // the players' table and the game's facts, folded at the foot of the side column
  const more = document.createElement('details');
  more.className = 'tm-shell-more';
  more.innerHTML = `<summary>${code === 'ie' ? 'Players, the deck and the discard pile' : 'Players, rulers, the deck and the discard pile'}</summary>`;
  shell.querySelector('.tm-side-table').appendChild(more);
  move(document.getElementById('game-players-section'), more);
  move(right, more);
  // one head on a wide screen: the site's own is behind this button (castle.css hides it)
  const gh = screen.querySelector('.game-head');
  if (gh && !document.getElementById('tm-site-menu')) {
    const b = document.createElement('button');
    b.type = 'button'; b.id = 'tm-site-menu'; b.className = 'btn-ghost btn-sm'; b.textContent = '☰'; b.title = 'The site’s menu: your games, language, account';
    b.setAttribute('aria-expanded', 'false');
    b.addEventListener('click', () => { const on = document.body.classList.toggle('tm-site-open'); b.setAttribute('aria-expanded', on ? 'true' : 'false');
      const bg = document.getElementById('castle-burger');      // a narrow window: its links open with it
      if (on && bg && bg.offsetParent && bg.getAttribute('aria-expanded') !== 'true') bg.click(); });
    gh.appendChild(b);
  }
  // the narrow layout's bar at the foot
  const nav = document.createElement('nav');
  nav.id = 'tm-phone-nav'; nav.className = 'tm-phone-nav'; nav.setAttribute('aria-label', 'Parts of the table');
  nav.innerHTML = [['', '🗺', 'Map'], ['now', '⏳', 'Now'], ['hand', '🂠', 'Hand'], ['journal', '📖', 'Journal'], ['table', '⚙', 'Table']].map(([k, i, l]) =>
    `<button type="button" data-sheet="${k}"><span class="tm-nav-i" aria-hidden="true">${i}</span><span>${l}</span><span class="tm-nav-n" data-n="${k}"></span></button>`).join('');
  nav.addEventListener('click', (e) => {
    const b = e.target.closest('[data-sheet]'); if (!b) return;
    const k = b.dataset.sheet;
    if (!k) { document.querySelector(`#${cfg.tabs} .pip-tab[data-tab="map"]`)?.click(); shellSheet(null); return; }
    shellSheet(document.body.dataset.tmSheet === k ? null : k);
  });
  document.body.appendChild(nav);
  shellSheet(null);
  try { document.body.classList.toggle('tm-hand-folded', localStorage.getItem(FOLD_KEY) === '1'); } catch (_) { /* private mode */ }
  // the map takes the height that the bar, the boards' row and the hand leave it (castle.css)
  sizeVar(hand, '--tm-hand-h', () => hand.classList.contains('is-dock'));
  if (typeof ResizeObserver !== 'undefined') {
    const top = () => document.documentElement.style.setProperty('--tm-top', `${Math.round(shell.getBoundingClientRect().top + window.scrollY)}px`);
    const o = new ResizeObserver(top); o.observe(document.body); if (gh) o.observe(gh); obs.push(o); top();
  }
  // IE: ie-map.js shows its tabs itself; the "Back to map" button follows the tab shown
  if (code === 'ie' && typeof MutationObserver !== 'undefined') {
    const sync = () => {
      if (shellCode !== 'ie') return;
      const on = tabs.querySelector(':scope > .pip-tabbar .pip-tab.active');
      if (on) tmShellTab(on.dataset.tab);
    };
    // the row of tabs only (not the boards under it): it is built once, by ie-map.js
    const watch = () => {
      const bar = tabs.querySelector(':scope > .pip-tabbar');
      if (!bar || bar._shellObs) return;
      bar._shellObs = new MutationObserver(sync);
      bar._shellObs.observe(bar, { subtree: true, attributes: true, attributeFilter: ['class'] });
      sync();
    };
    tabsObs = new MutationObserver(watch);
    tabsObs.observe(tabs, { childList: true });
    watch();
    sync();
  }
  if (fullPrefs().always) shellFullScreen(true, { window: true });      // the player opens the games so (table-full.js)
  // the map draws itself to its box: tell it the box changed
  requestAnimationFrame(() => window.dispatchEvent(new Event('resize')));
}

// TM's tools, out of the map's way: what is not of every impulse (when CASTLE stops for your
// response cards, passage, the force pool, the moderator's switches): tm-map.js draws them here.
export const toolsHost = () => (shellOn() && shellCode === 'tm' ? shell.querySelector('#tm-tools-body') : null);

// The board row above the big area: "← Back to map" while another board is shown.
export function tmShellTab(name) {
  const bar = document.querySelector(`#${(GAMES[shellCode] || GAMES.tm).tabs} .pip-tabbar`);
  if (!bar) return;
  let back = bar.querySelector('.tm-back-map');
  if (!back) {
    back = document.createElement('button');
    back.type = 'button';
    back.className = 'btn-secondary btn-sm tm-back-map';
    back.textContent = '← Back to map';
    back.title = 'Back to the map (Esc)';
    back.addEventListener('click', () => bar.querySelector('.pip-tab[data-tab="map"]')?.click());
    bar.appendChild(back);
  }
  back.hidden = name === 'map';
}
document.addEventListener('keydown', (e) => {
  if (e.key !== 'Escape' || !document.body.classList.contains('tm-shell-on')) return;
  const t = e.target;
  if (t && (t.tagName === 'INPUT' || t.tagName === 'TEXTAREA' || t.tagName === 'SELECT' || t.isContentEditable)) return;
  if (document.querySelector('.castle-choice-back, .overlay:not([hidden]), .modal-overlay:not([hidden])')) return;
  if (document.body.classList.contains('tm-site-open')) { document.getElementById('tm-site-menu')?.click(); return; }
  if (document.body.dataset.tmSheet) { shellSheet(null); return; }
  const back = document.querySelector('#tm-shell .tm-back-map');
  if (back && !back.hidden) { back.click(); return; }
  if (document.body.classList.contains('tm-table-mode')) shellFullScreen(false);
});

// Who has the page in view now, and who said they are away (my-table.js): a dot by the player's name.
let _presence = { gid: null, here: [], away: {} };
export function shellPresence(p) { _presence = p; paintPresence(); }
function paintPresence() {
  document.querySelectorAll('#tm-pills .tm-pill[data-uid]').forEach(x => {
    const uid = +x.dataset.uid, on = String(_presence.gid) === x.dataset.gid;
    const here = on && _presence.here.includes(uid), away = on && !here ? _presence.away[uid] : null;
    x.classList.toggle('is-here', here);
    const u = x.querySelector('.tm-pill-user');
    if (!u) return;
    let a = x.querySelector('.tm-pill-away');
    if (!away) { a?.remove(); u.title = here ? 'At the table now' : ''; return; }
    if (!a) { a = document.createElement('span'); a.className = 'tm-pill-away'; u.after(a); }
    const day = new Date(`${away}T12:00:00`).toLocaleDateString(undefined, { day: 'numeric', month: 'short' });
    a.textContent = `away until ${day}`;
  });
}

// The powers in impulse order in the masthead: VP (a click opens that power's board
// and VP), cards in hand, and who acts now. IE: `extra` adds a short note per power
// (its stability), and `who` is empty in a game without the sequence of play.
export function renderTmPills(game, { who = [], vp = null, me = null, onVp = null, extra = null } = {}) {
  const head = document.querySelector('#screen-game .game-head');
  const cfg = cfgOf(game);
  if (!head || !cfg) return;
  const { order: ORDER, label: LABEL, color: COLOR } = cfg;
  let box = document.getElementById('tm-pills');
  if (!box) {
    box = document.createElement('div');
    box.id = 'tm-pills';
    box.className = 'tm-pills';
    head.insertBefore(box, document.getElementById('live-dot'));
  }
  const players = Object.fromEntries((game.players || []).map(p => [p.faction, p]));
  box.innerHTML = `<span class="tm-pills-label">Impulse order</span>` + ORDER.map(f => {
    const p = players[f] || {};
    const cards = (p.hand_hc ?? 0) + (p.hand_regular ?? 0);
    // the resources held (the owner, 22 Dec 2026): naval, caravan and treasure cards
    const res = { naval: p.hand_naval ?? 0, caravan: p.hand_caravan ?? 0, treasure: p.hand_treasures ?? 0 };
    const nres = res.naval + res.caravan + res.treasure;
    const resTitle = Object.entries(res).filter(([, n]) => n).map(([k, n]) => `${n} ${k}`).join(', ');
    const now = who.includes(f), mine = f === me, passed = !!p.passed_current_turn;
    const v = vp && vp[f] != null ? vp[f] : null;
    // the player's name, visible (it was only in a tooltip, and under the wrong field)
    const user = p.user_display_name || p.user_name || '';
    return `<span class="tm-pill${now ? ' is-now' : ''}${mine ? ' is-me' : ''}${passed ? ' is-passed' : ''}" style="--pc:${COLOR[f]}"${p.user_id ? ` data-uid="${p.user_id}" data-gid="${game.id}"` : ''}
        title="${esc(LABEL[f])}${user ? ` · ${esc(user)}` : ''}${now ? ' · acting now' : ''}${passed ? ' · passed' : ''}">
      <span class="tm-pill-dot"></span><span class="tm-pill-who"><span class="tm-pill-name">${esc(LABEL[f])}</span>${user ? `<span class="tm-pill-user">${esc(user)}</span>` : ''}</span>
      ${v != null ? `<button type="button" class="tm-pill-vp" data-vp="${f}" title="${esc(LABEL[f])}: ${esc(cfg.vpTitle)}">${v}</button>` : ''}
      <span class="tm-pill-cards" title="Cards in hand">${cards} 🂠</span>${nres ? `<span class="tm-pill-res" title="Resources in hand: ${esc(resTitle)}">${cfg === GAMES.tm ? Object.entries(res).filter(([, n]) => n).map(([k, n]) => `${n}<img src="/castle/static/img/tm/marker_resource_${k === 'caravan' ? 'caravan' : 'naval'}.webp" alt="${k}">`).join(' ') : `${nres} 💰`}</span>` : ''}${
      extra && extra[f] ? `<span class="tm-pill-extra" title="${esc(extra[f].title || '')}">${esc(extra[f].text)}</span>` : ''}</span>`;
  }).join('');
  box.querySelectorAll('[data-vp]').forEach(b => b.addEventListener('click', () => onVp && onVp(b.dataset.vp)));
  paintPresence();
}
