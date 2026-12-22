// The Tanto Monta game page, laid out as one table (the owner's mock-up, 21 Dec 2026):
// a compact masthead with the powers in impulse order (VP, cards, who acts now),
// the board area on the left (the map, or another board chosen above it, with a
// way back to the map), the hand under it, and a side column with the actions of
// the impulse and the journal. TM and IE games (below); the other games keep their page.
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
    document.getElementById('tm-pills')?.remove();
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
    <aside class="tm-shell-side" aria-label="Your impulse and the journal"></aside>`;
  tabs.parentNode.insertBefore(shell, tabs);
  const main = shell.querySelector('.tm-shell-main'), side = shell.querySelector('.tm-shell-side');
  // the side column scrolls on its own (the owner, 22 Dec 2026: "it needs a scroll"): a
  // visible bar, and a "more below" fade with a button while there is more under it
  const more0 = document.createElement('button');
  more0.type = 'button';
  more0.className = 'tm-side-more';
  more0.textContent = 'More below ↓';
  more0.addEventListener('click', () => side.scrollBy({ top: side.clientHeight * 0.8, behavior: 'smooth' }));
  const mark = () => {
    const left = side.scrollHeight - side.clientHeight - side.scrollTop;
    side.classList.toggle('has-more', left > 8);
  };
  side.addEventListener('scroll', mark, { passive: true });
  window.addEventListener('resize', mark);
  if (typeof ResizeObserver !== 'undefined') new ResizeObserver(mark).observe(side);
  if (typeof MutationObserver !== 'undefined') new MutationObserver(() => requestAnimationFrame(mark)).observe(side, { childList: true, subtree: true, attributes: true, attributeFilter: ['open'] });
  const [left, center, right] = layout.children;
  move(tabs, main);
  const hand = document.createElement('div');
  hand.className = 'tm-shell-hand';
  main.appendChild(hand);
  move(left, hand);
  // the actions of the impulse: tm-map.js draws them into #tm-impulse wherever it is
  // (IE: castle-app.js renderIEPanels puts ie-impulse.js's panel into #ie-impulse)
  const imp = document.getElementById(cfg.impulse);
  if (imp) move(imp, side);
  else {                               // created here: it goes away with the layout
    const n = document.createElement('div'); n.id = cfg.impulse; n.className = 'tm-tool text-sm'; n.hidden = true;
    side.appendChild(n);
  }
  move(center, side);
  // the players' table and the game's facts, folded at the foot of the side column
  const more = document.createElement('details');
  more.className = 'tm-shell-more';
  more.innerHTML = `<summary>${code === 'ie' ? 'Players and the deck' : 'Players, rulers and the deck'}</summary>`;
  side.appendChild(more);
  move(document.getElementById('game-players-section'), more);
  move(right, more);
  side.appendChild(more0);              // last: it sticks to the column's foot
  requestAnimationFrame(mark);
  // the boards' row and the side column stick under the top bar, whatever its height
  const bar = document.getElementById('tm-waiting-bar');
  if (bar && !bar._tmObs && typeof ResizeObserver !== 'undefined') {
    bar._tmObs = new ResizeObserver(() => {
      document.documentElement.style.setProperty('--tm-bar-h', `${bar.hidden ? 0 : Math.ceil(bar.getBoundingClientRect().height)}px`);
    });
    bar._tmObs.observe(bar);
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
  // the map draws itself to its box: tell it the box changed
  requestAnimationFrame(() => window.dispatchEvent(new Event('resize')));
}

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
  const back = document.querySelector('#tm-shell .tm-back-map');
  if (back && !back.hidden) back.click();
});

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
    return `<span class="tm-pill${now ? ' is-now' : ''}${mine ? ' is-me' : ''}${passed ? ' is-passed' : ''}" style="--pc:${COLOR[f]}"
        title="${esc(LABEL[f])}${user ? ` · ${esc(user)}` : ''}${now ? ' · acting now' : ''}${passed ? ' · passed' : ''}">
      <span class="tm-pill-dot"></span><span class="tm-pill-who"><span class="tm-pill-name">${esc(LABEL[f])}</span>${user ? `<span class="tm-pill-user">${esc(user)}</span>` : ''}</span>
      ${v != null ? `<button type="button" class="tm-pill-vp" data-vp="${f}" title="${esc(LABEL[f])}: ${esc(cfg.vpTitle)}">${v}</button>` : ''}
      <span class="tm-pill-cards" title="Cards in hand">${cards} 🂠</span>${nres ? `<span class="tm-pill-res" title="Resources in hand: ${esc(resTitle)}">${nres} 💰</span>` : ''}${
      extra && extra[f] ? `<span class="tm-pill-extra" title="${esc(extra[f].title || '')}">${esc(extra[f].text)}</span>` : ''}</span>`;
  }).join('');
  box.querySelectorAll('[data-vp]').forEach(b => b.addEventListener('click', () => onVp && onVp(b.dataset.vp)));
}
