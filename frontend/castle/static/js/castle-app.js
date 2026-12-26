import { CastleAPI, onMutation, onStale, reportClientEvent, beginDraw } from './castle-api.js?v=139';
import { renderTmMap, tmBusy, tmNasridOptional, tmSpot, tmSpotHost, tmSpotPlaces, tmSpotLow, resFace as tmResFace, tmGoTo, tmScrollTo, tmShowBoard, liveImpulse as tmLiveImpulse } from './tm-map.js?v=182';
import { renderIeMap, ieBusy } from './ie-map.js?v=35';
import { renderIeImpulse } from './ie-impulse.js?v=18';
import { renderCosBoard, cosBusy } from './cos-map.js?v=14';
import { renderCosRelations, cosRelBusy } from './cos-relations.js?v=5';
import { renderCosYear, cosYearBusy } from './cos-year.js?v=11';
import { renderCosBattle, cosBattleBusy } from './cos-battle.js?v=12';
import { renderCosVp, cosVpBusy } from './cos-vp.js?v=4';
import { renderCosMove, cosMoveBusy } from './cos-move.js?v=5';
import { renderCosControl, cosControlBusy } from './cos-control.js?v=9';
import { renderCosUpkeep, cosUpkeepBusy } from './cos-upkeep.js?v=6';
import { toast } from './toast.js?v=1';
import { applyTmShell, renderTmPills, tmShellTab, shellOn, shellNarrow, shellSheet, shellMine, shellPicked, shellHand, shellHandClear, shellHandTail, shellShow, shellFullScreen, nowHost } from './tm-shell.js?v=9';
window.castleTableMode = () => shellFullScreen();      // the map's ⤢ (pip-board.js): the whole table, TM
import { renderTmDice } from './tm-dice.js?v=7';
import { renderIeWaiting, ieVp, ieShowDisplay, ieTagCard, installIeCardHover, ieCardPic } from './ie-shell.js?v=7';
import { IE_JOURNAL, foldIeCpLines, ieUnitName, iePlaceName } from './ie-journal.js?v=15';
import { setReplay } from './tm-replay.js?v=2';
import { impulseSummary as tmImpulseSummary, renderTmJournal, readLevel as tmJournalLevel, levelOf as tmLogLevel, foldCpLines as tmFoldCpLines } from './tm-journal.js?v=9';
// alert() no longer stops the page: a toast says the same (toast.js)
const alert = (m) => toast(m, 'notice');

// Script errors nobody would otherwise see (backend castle/client_events.py).
// (currentGameId is declared below: read it guarded, an early error must not throw here.)
const _curGameId = () => { try { return currentGameId; } catch { return null; } };
window.addEventListener('error', (e) => {
  if (!e || !e.message) return;
  reportClientEvent('js_error', e.message, _curGameId(),
    { source: e.filename, line: e.lineno, col: e.colno, stack: e.error && e.error.stack ? String(e.error.stack).slice(0, 1500) : null });
});
window.addEventListener('unhandledrejection', (e) => {
  const r = e && e.reason;
  const msg = (r && (r.message || String(r))) || 'unhandled rejection';
  if (r && r.status) return;      // a refused request: already reported by the API client
  reportClientEvent('js_error', `Unhandled: ${msg}`, _curGameId(),
    { stack: r && r.stack ? String(r.stack).slice(0, 1500) : null });
});

// A newer CASTLE is on the server: this tab's code is out of date, and the
// server refuses its writes until it reloads (castle-api.js, onStale).
onStale(() => {
  if (document.getElementById('castle-stale-banner')) return;
  const b = document.createElement('div');
  b.id = 'castle-stale-banner';
  b.setAttribute('role', 'alert');
  b.style.cssText = 'position:fixed;left:0;right:0;top:0;z-index:10000;display:flex;gap:.75rem;align-items:center;justify-content:center;flex-wrap:wrap;padding:.6rem 1rem;background:#7a1f1f;color:#fff;font-weight:600;box-shadow:0 2px 8px rgba(0,0,0,.35)';
  b.innerHTML = '<span>A new version of CASTLE is available. Reload to keep playing: until then nothing you do here is saved.</span>';
  const btn = document.createElement('button');
  btn.className = 'btn-primary btn-sm';
  btn.style.cssText = 'background:#fff;color:#7a1f1f;border:none';
  btn.textContent = 'Reload now';
  btn.addEventListener('click', () => location.reload());
  b.appendChild(btn);
  document.body.appendChild(b);
});

// ── State ─────────────────────────────────────────────────────────────────────
let currentUser   = null;
let currentGameId = null;
let currentGame   = null;
let activeFaction = null;   // used when a user plays multiple factions
let isObserver    = false;  // true when viewing a game the user is not a player in
let _backScreen   = 'games'; // which list to go back to from game detail

// ── Auto-refresh after every action ────────────────────────────────────────────
// A mutation hook (registered on the API client) schedules a full game refresh
// after ANY state-changing (non-GET) request, so the view can't fall out of
// sync with the server — the main reason players repeated an action thinking
// "nothing happened". Debounced so a burst of calls collapses into one refresh.
let _gameRefreshTimer = null;
let _gameRefreshing   = false;
// The VP and hand sizes are the server's (worked out after every write): a
// board save's answer carries the game with them, so the players' table and
// the VP panel follow at once, without the full reload a /variables save
// must not trigger (see below).
let _lastDeckState = null;
function _applySavedPlayers(data) {
  if (!data || !Array.isArray(data.players) || !currentGame || data.id !== currentGame.id) return;
  let changed = false;
  data.players.forEach(sp => {
    const p = currentGame.players.find(x => x.id === sp.id);
    if (p && (p.current_vp !== sp.current_vp || p.cards_next_turn !== sp.cards_next_turn)) {
      p.current_vp = sp.current_vp; p.cards_next_turn = sp.cards_next_turn; changed = true;
    }
  });
  if (!changed) return;
  try { renderPlayers(currentGame); } catch (_) { /* the next full refresh redraws it */ }
  if (!isObserver && _lastDeckState) { try { renderInfoPanel(currentGame, _lastDeckState); } catch (_) { /* idem */ } }
}
function _scheduleGameRefresh(path, method, data) {
  if (!currentGameId) return;
  if (typeof path === 'string' && /\/variables(\?|$)/.test(path)) { _applySavedPlayers(data); return; }
  // Dice rolls and chat messages only append to the log (their own handlers
  // refresh it) — a full reload would needlessly wipe the inline dice result.
  // Variable saves are skipped too: PIP boards persist silent state (markers,
  // VP store, hand sizes) via /variables DURING rendering, and those renders
  // fire more saves — reloading on them creates an endless refresh loop. Genuine
  // /variables edits already re-render locally, so they don't need a full reload.
  if (typeof path === 'string' && (/\/dice$/.test(path) || /\/message$/.test(path) || /\/variables(\?|$)/.test(path))) return;
  const gs = qs('#screen-game');
  if (!gs || gs.hidden) return;            // only while viewing a game
  clearTimeout(_gameRefreshTimer);
  const wroteAt = Date.now();
  _gameRefreshTimer = setTimeout(async () => {
    // the page already began reading the game again after this write (most handlers
    // reload by themselves): a second reload of the same thing only made each decision
    // twice as slow (22 Dec 2026: about 38 requests a move instead of 19)
    if (_loadStartedAt >= wroteAt) return;
    if (_gameRefreshing) { _scheduleGameRefresh(); return; }   // retry after the in-flight one
    _gameRefreshing = true;
    try { await loadGameDetail(currentGameId); }
    catch (_) { /* transient; the next action refreshes again */ }
    finally { _gameRefreshing = false; }
  }, 400);
}
onMutation(_scheduleGameRefresh);

// ── Duplicate-action guard ─────────────────────────────────────────────────────
// Some actions are easy to fire twice by accident (draw, dice, give/discard
// random) — especially if a slow refresh made the first click look like a no-op.
// If the same action key ran very recently, warn before repeating it.
const _recentActions = {};
const _DUP_WINDOW_MS = 120000;   // 120 seconds
async function runRiskyAction(key, apiCall, { label = '' } = {}) {
  const now = Date.now();
  const last = _recentActions[key];
  if (last && (now - last) < _DUP_WINDOW_MS) {
    const secs = Math.max(1, Math.round((now - last) / 1000));
    const ok = confirm(
      `⚠️ WARNING: this same action${label ? ` (${label})` : ''} was already performed ${secs} second${secs === 1 ? '' : 's'} ago.\n\n` +
      'Are you sure you want to repeat it?'
    );
    if (!ok) return { skipped: true };
  }
  // Mark synchronously (before the await) so a rapid second click sees it.
  _recentActions[key] = now;
  try {
    return { result: await apiCall() };
  } catch (err) {
    // A failed attempt shouldn't nag the next legitimate retry.
    if (_recentActions[key] === now) delete _recentActions[key];
    throw err;
  }
}

// ── Bootstrap ─────────────────────────────────────────────────────────────────
function _pendingGameIdFromUrl() {
  // Push notifications send the user to /castle/games/{id}. We also accept
  // ?game=NN and #game=NN for flexibility. Returns a numeric id or null.
  const m = location.pathname.match(/^\/castle\/games\/(\d+)(?:\/|$)/);
  if (m) return parseInt(m[1], 10);
  const qp = new URLSearchParams(location.search).get('game');
  if (qp && /^\d+$/.test(qp)) return parseInt(qp, 10);
  const hp = (location.hash || '').match(/game=(\d+)/);
  if (hp) return parseInt(hp[1], 10);
  return null;
}

async function _openInitialScreen() {
  // Open whatever the address names: /castle/games/{id} (also what push
  // notifications link to), /castle/all, /castle/manifest, /castle/new,
  // /castle/admin — or My Games.
  await _routeFromLocation({ replace: true });
}

// ── Routing ───────────────────────────────────────────────────────────────────
// Every screen has its own address, so a table can be bookmarked, shared or
// opened in a new tab, and back / forward move between screens.
const SCREEN_PATHS = {
  'games':     '/castle/',
  'all-games': '/castle/all',
  'manifest':  '/castle/manifest',
  'new-game':  '/castle/new',
  'admin':     '/castle/admin',
};
const SCREEN_TITLES = {
  'games': 'My Games', 'all-games': 'All Games', 'manifest': 'Card Manifest',
  'new-game': 'New Game', 'admin': 'Admin',
};
// How many in-app entries sit behind the current one (survives a reload).
let _routeDepth = history.state?.castle ? (history.state.depth || 0) : 0;

function _screenPath(screen) {
  if (screen === 'game') return currentGameId != null ? `/castle/games/${currentGameId}` : '/castle/';
  return SCREEN_PATHS[screen] || '/castle/';
}

function _syncUrl(path, { replace = false } = {}) {
  if (location.pathname + location.search === path) return false;
  if (replace) {
    history.replaceState({ castle: true, depth: _routeDepth }, '', path);
  } else {
    _routeDepth += 1;
    history.pushState({ castle: true, depth: _routeDepth }, '', path);
  }
  return true;
}

function _setTitle(label) {
  document.title = label ? `${label} · CASTLE` : 'CASTLE · hereistand.app';
}

// Open the game the address names. A different table starts clean (seat and
// observer status are worked out again by loadGameDetail).
function _enterGame(id, backScreen) {
  if (String(currentGameId) !== String(id) || !currentGame) {
    activeFaction = null;
    isObserver    = false;
  }
  currentGameId = id;
  if (backScreen) _backScreen = backScreen;
}

async function _routeFromLocation(opts = {}) {
  const gameId = _pendingGameIdFromUrl();
  if (gameId != null) {
    _enterGame(gameId);
    // ?game=NN / #game=NN are legacy spellings: settle on the canonical path.
    return navigateTo('game', { ...opts, replace: true });
  }
  const path = location.pathname.replace(/\/+$/, '') || '/castle';
  let screen = Object.keys(SCREEN_PATHS).find(k => SCREEN_PATHS[k].replace(/\/+$/, '') === path) || 'games';
  if (screen === 'admin' && currentUser?.role !== 'admin') screen = 'games';
  const known = Object.values(SCREEN_PATHS).some(p => p.replace(/\/+$/, '') === path);
  return navigateTo(screen, { ...opts, replace: opts.replace || !known });
}

window.addEventListener('popstate', (e) => {
  if (!currentUser) return;
  _routeDepth = e.state?.depth || 0;
  _routeFromLocation({ fromPop: true });
});

// Nav entries are real links: a plain click routes in place, a modified or
// middle click opens a new tab as the browser would.
function _isPlainClick(e) {
  return !(e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey);
}
function _onNavClick(screen) {
  return (e) => {
    if (!_isPlainClick(e)) return;
    e.preventDefault();
    qs('#castle-nav')?.classList.remove('open');
    qs('#castle-burger')?.setAttribute('aria-expanded', 'false');
    navigateTo(screen);
  };
}

async function _boot() {
  try {
    currentUser = await CastleAPI.me();
    showApp();
    await _openInitialScreen();
  } catch {
    showScreen('auth');
  }
}
if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', _boot);
} else {
  _boot();
}

// ── Auth ──────────────────────────────────────────────────────────────────────
qs('#login-form').addEventListener('submit', async (e) => {
  e.preventDefault();
  clearErr('login-error');
  try {
    await CastleAPI.login(qs('#login-email').value.trim(), qs('#login-password').value);
    currentUser = await CastleAPI.me();
    showApp();
    await _openInitialScreen();
  } catch (err) { showErr('login-error', err.message); }
});

qs('#logout-btn').addEventListener('click', async () => {
  await CastleAPI.logout();
  currentUser = null;
  if (window.I18N) I18N.account(null);
  qs('#login-email').value = '';
  qs('#login-password').value = '';
  qs('#app-shell').hidden = true;
  qs('#screen-auth').hidden = false;
});

// ── Navigation ────────────────────────────────────────────────────────────────
qs('#nav-games').addEventListener('click',     _onNavClick('games'));
qs('#nav-all-games').addEventListener('click', _onNavClick('all-games'));
qs('#nav-manifest').addEventListener('click',  _onNavClick('manifest'));
qs('#nav-new-game').addEventListener('click',  _onNavClick('new-game'));
qs('#nav-admin').addEventListener('click',     _onNavClick('admin'));
qs('#castle-brand')?.addEventListener('click', _onNavClick('games'));
qs('#castle-burger')?.addEventListener('click', () => {
  const open = qs('#castle-nav').classList.toggle('open');
  qs('#castle-burger').setAttribute('aria-expanded', open ? 'true' : 'false');
});
// Back: step back through history when we came from inside CASTLE, otherwise
// (a shared link opened cold) go to the list this table belongs to.
qs('#back-to-games').addEventListener('click', () => {
  if (_routeDepth > 0) history.back();
  else navigateTo(_backScreen);
});
qs('#refresh-game-btn').addEventListener('click', async () => {
  const btn = qs('#refresh-game-btn');
  btn.disabled = true;
  btn.textContent = '↻ …';
  _pipDropLocalEdits();
  try { await loadGameDetail(currentGameId); } finally {
    btn.disabled = false;
    btn.textContent = '↻ Refresh';
  }
});

const ALL_SCREENS = ['games', 'all-games', 'manifest', 'game', 'new-game', 'admin'];

async function navigateTo(screen, opts = {}) {
  const wasHidden = qs(`#screen-${screen}`)?.hidden !== false;
  // A table lights up the list it was opened from.
  const navScreen = screen === 'game' ? _backScreen : screen;
  ['games', 'all-games', 'manifest', 'new-game', 'admin'].forEach(s =>
    qs(`#nav-${s}`)?.classList.toggle('active', s === navScreen)
  );
  ALL_SCREENS.forEach(s => { qs(`#screen-${s}`).hidden = (s !== screen); });
  document.body.dataset.screen = screen;
  const moved = opts.fromPop ? false : _syncUrl(_screenPath(screen), opts);
  if (moved || wasHidden || opts.fromPop) window.scrollTo(0, 0);
  _setTitle(screen === 'game' ? (currentGame && String(currentGame.id) === String(currentGameId) ? currentGame.name : 'Table') : SCREEN_TITLES[screen]);
  if (screen === 'games')     await loadGamesList();
  if (screen === 'all-games') await loadAllGamesList();
  if (screen === 'manifest')  await loadCardManifest();
  if (screen === 'game')      await loadGameDetail(currentGameId);
  if (screen === 'new-game')  initNewGameForm();
  if (screen === 'admin')     { loadProblemsList(); await loadDeletedGamesList(); }
}

// ── Games list ────────────────────────────────────────────────────────────────
const GAME_TYPE_NAMES = {
  vq:  'Virgin Queen',
  tm:  'Tanto Monta',
  ie:  'Imperial Elegy',
  pip: 'Primus Inter Pares',
  cos: 'Castles of Sand',
};
const _gtypeLabel = code => GAME_TYPE_NAMES[code] || (code || '?').toUpperCase();
const _gtypeBadge = code =>
  `<span class="gtype-badge gtype-badge-${esc(code)}">${esc((code || '?').toUpperCase())}</span>`;

// Most-recent-first ordering by last logged action (created_at as fallback
// for tables where nothing has happened yet).
const _lastActivityTs = g => new Date(g.last_activity_at || g.created_at || 0).getTime();
const _byLastActivity = (a, b) => _lastActivityTs(b) - _lastActivityTs(a);

function _gamesGroupTitle(html) {
  const t = el('div', 'games-group-title');
  t.innerHTML = html;
  return t;
}

// Cache-first: render the previous result instantly on revisit, then refresh
// in the background so switching to this tab feels immediate.
let _myGamesCache = null;

async function loadGamesList() {
  const list = qs('#games-list');
  if (_myGamesCache) _renderMyGames(_myGamesCache);
  else list.innerHTML = '<p class="text-muted">Loading…</p>';
  try {
    _myGamesCache = await CastleAPI.listGames();
    _renderMyGames(_myGamesCache);
  } catch (err) {
    if (!_myGamesCache) list.innerHTML = `<p style="color:var(--accent)">${esc(err.message)}</p>`;
  }
}

function _renderMyGames(games) {
  const list = qs('#games-list');
  if (!games.length) {
    list.innerHTML = '<p class="text-muted">No games yet. Create one!</p>';
    return;
  }

  const mine = _waitOrder(games.filter(g => g.my_wait));
  _navWaiting(mine.length);
  const waiting = new Set(mine.map(g => g.id));

  // One section per game type; games inside each section sorted by most
  // recent move, and the sections themselves ordered by their liveliest
  // table so whatever moved last is always at the top of the page.
  const groups = new Map();
  for (const g of games) {
    if (waiting.has(g.id)) continue;               // in its own section, first
    const key = g.game_type_code || '?';
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(g);
  }
  const ordered = [...groups.entries()]
    .map(([code, gs]) => [code, gs.sort(_byLastActivity)])
    .sort((a, b) => _byLastActivity(a[1][0], b[1][0]));

  list.innerHTML = '';
  if (mine.length) {
    const t = _gamesGroupTitle(`<span>⏳ Waiting for you</span><span class="games-group-count text-muted">· ${mine.length}</span>`);
    t.classList.add('is-mine');
    list.appendChild(t);
    for (const g of mine) list.appendChild(_buildMyGameRow(g, true));
    new Set(mine.map(g => g.game_type_code)).forEach(c => window.I18N?.game?.(c));      // what is asked is said in that game's words
  }
  for (const [code, gs] of ordered) {
    list.appendChild(_gamesGroupTitle(
      `${_gtypeBadge(code)} <span>${esc(_gtypeLabel(code))}</span>` +
      `<span class="games-group-count text-muted">· ${gs.length} table${gs.length === 1 ? '' : 's'}</span>`
    ));
    for (const g of gs) list.appendChild(_buildMyGameRow(g));
  }
}

// ── Whose move (backend castle/waits.py; 25 Dec 2026) ─────────────────────────
// The lists of games say what each table asks of me (my_wait) and whom it waits for
// (waiting_for, as its top bar tells everybody). TM and IE; the others have neither.
const _waitOrder = (gs) => gs.slice().sort((a, b) => {
  const x = (a.my_wait || a).since, y = (b.my_wait || b).since;
  return (x ? new Date(x).getTime() : 0) - (y ? new Date(y).getTime() : 0);      // the longest wait first
});
const _WAIT_WHO = { uk: 'UK', austria: 'Austria-Hungary', moderator: 'the moderator' };
const _waitName = (f) => _WAIT_WHO[f] || String(f || '').replace(/_/g, ' ').replace(/^\w/, c => c.toUpperCase());
function _waitLine(g) {
  if (g.my_wait) {
    const w = g.my_wait;
    return `<div class="game-wait is-mine"><strong>⏳ Your move</strong><span>${esc(w.phase || '')}</span>${
      w.since ? `<span class="game-wait-ago" title="Since when the table waits for you">${timeAgo(w.since)}</span>` : ''}<span class="game-wait-what">${esc(w.what || '')}</span></div>`;
  }
  const who = g.waiting_for || [];
  return who.length ? `<div class="game-wait"><span>Waiting for</span>${who.map(f => `<strong>${esc(_waitName(f))}</strong>`).join('<span>·</span>')}</div>` : '';
}
// how many tables wait for me, on the menu's My Games
function _navWaiting(n) {
  const link = qs('#nav-games');
  if (!link) return;
  let b = qs('.nav-count', link);
  if (!n) { b?.remove(); return; }
  if (!b) { b = el('span', 'nav-count'); link.appendChild(b); }
  b.textContent = n; b.title = 'Tables that wait for you';
}
let _waitAsk = { at: 0, list: [], busy: null };
function _tablesWaiting(fresh) {
  if (!fresh && Date.now() - _waitAsk.at < 30000) return Promise.resolve(_waitAsk.list);
  if (!_waitAsk.busy) {
    _waitAsk.busy = CastleAPI.gamesWaiting()
      .then(l => { _waitAsk.list = Array.isArray(l) ? l : []; _waitAsk.at = Date.now(); _navWaiting(_waitAsk.list.length); return _waitAsk.list; })
      .catch(() => _waitAsk.list).finally(() => { _waitAsk.busy = null; });
  }
  return _waitAsk.busy;
}
let _waitMine = { game: null, mine: false };
// In a game, once it is no longer my move: the next table that waits for me, at the end of the
// top bar (TM's and IE's). Called when either bar has been drawn.
async function _nextTableHint(game) {
  const bar = qs('#tm-waiting-bar');
  if (!bar || !game || !currentUser) return;
  bar.querySelector('.tm-next-table')?.remove();
  const mine = !bar.hidden && bar.classList.contains('tm-waiting-mine');
  const ended = _waitMine.game === game.id && _waitMine.mine && !mine;      // my move has just gone on: ask again
  _waitMine = { game: game.id, mine };
  const list = await _tablesWaiting(ended);
  if (mine || bar.hidden || String(game.id) !== String(currentGameId)) return;
  const others = list.filter(x => String(x.id) !== String(game.id));
  if (!others.length || bar.classList.contains('tm-waiting-mine')) return;
  bar.querySelector('.tm-next-table')?.remove();
  const n = others[0], s = el('span', 'tm-next-table');
  window.I18N?.protect?.([n.name]);
  s.innerHTML = `<span>Another table waits for you:</span> <a href="/castle/games/${encodeURIComponent(n.id)}">${esc(n.name)} →</a>`;
  s.querySelector('a').title = [n.phase, n.what].filter(Boolean).join(': ');
  s.querySelector('a').addEventListener('click', (e) => {
    if (!_isPlainClick(e)) return;
    e.preventDefault();
    currentGameId = n.id; activeFaction = null; isObserver = false; _backScreen = 'games';
    navigateTo('game');
  });
  bar.appendChild(s);
}

function _buildMyGameRow(g, showType) {
  const myPlayers   = g.players.filter(p => p.user_id === currentUser.id);
  const nonModCount = g.players.filter(p => p.faction !== 'moderator').length;
  let factionBadge  = '';
  if (myPlayers.length > 1) {
    factionBadge = `<span class="badge" style="background:var(--accent2);color:#fff;font-size:.7rem">MULTIPLE FACTIONS</span>`;
  } else if (myPlayers[0]?.faction === 'moderator') {
    factionBadge = `<span class="badge" style="background:var(--text-muted);color:#fff;font-size:.7rem">MOD</span>`;
  } else if (myPlayers[0]?.faction) {
    factionBadge = `<span class="badge badge-home faction-${esc(myPlayers[0].faction)}">${esc(myPlayers[0].faction)}</span>`;
  }
  const row = el('div', `game-row gtype-${g.game_type_code}`);
  row.innerHTML = `
    ${showType ? _gtypeBadge(g.game_type_code) : ''}
    <span class="badge badge-${g.status}">${g.status}</span>
    <span class="game-name">${esc(g.name)}</span>
    <span class="game-meta">Turn ${g.current_turn}</span>
    ${factionBadge}
    <span class="game-meta">${nonModCount} players</span>
    <span class="game-meta text-muted" style="margin-left:auto;font-size:.7rem">${timeAgo(g.last_activity_at)}</span>
    ${_waitLine(g)}`;
  row.addEventListener('click', () => {
    currentGameId = g.id;
    activeFaction = null;
    isObserver    = false;
    _backScreen   = 'games';
    navigateTo('game');
  });
  _linkRow(row, g.id);
  return row;
}

// The table name is a real link to /castle/games/{id}: middle-click, "open in
// new tab" and "copy link" work, while a plain click is left to the row.
function _linkRow(row, id) {
  const name = row.querySelector('.game-name');
  if (!name) return;
  const a = document.createElement('a');
  a.className = 'game-row-link';
  a.href = `/castle/games/${id}`;
  a.innerHTML = name.innerHTML;
  a.addEventListener('click', (e) => { if (_isPlainClick(e)) e.preventDefault(); else e.stopPropagation(); });
  name.replaceChildren(a);
}

// ── All Games list ─────────────────────────────────────────────────────────────
let _allGamesCache = [];
let _allGamesLoaded = false;
async function loadAllGamesList() {
  const list = qs('#all-games-list');
  // Wire filter controls once.
  const typeEl = qs('#filter-game-type');
  if (typeEl && !typeEl.dataset.wired) {
    typeEl.addEventListener('change', _renderFilteredAllGames);
    typeEl.dataset.wired = '1';
  }
  const nameEl = qs('#filter-player-name');
  if (nameEl && !nameEl.dataset.wired) {
    nameEl.addEventListener('input', _renderFilteredAllGames);
    nameEl.dataset.wired = '1';
  }

  // Cache-first: paint the previous result instantly, then refresh in the
  // background so revisiting the tab feels immediate.
  if (_allGamesLoaded) _renderFilteredAllGames();
  else list.innerHTML = '<p class="text-muted">Loading…</p>';
  try {
    _allGamesCache = await CastleAPI.listAllGames();
    _allGamesLoaded = true;
    _renderFilteredAllGames();
  } catch (err) {
    if (!_allGamesLoaded) list.innerHTML = `<p style="color:var(--accent)">${esc(err.message)}</p>`;
  }
}

function _renderFilteredAllGames() {
  const list = qs('#all-games-list');
  const typeFilter   = qs('#filter-game-type')?.value || '';
  const playerFilter = (qs('#filter-player-name')?.value || '').trim().toLowerCase();

  let games = _allGamesCache;
  if (typeFilter)   games = games.filter(g => g.game_type_code === typeFilter);
  if (playerFilter) games = games.filter(g =>
    g.players.some(p => (p.user_display_name || '').toLowerCase().includes(playerFilter))
  );

  if (!games.length) { list.innerHTML = '<p class="text-muted">No games match the current filters.</p>'; return; }

  // Split the tables I can only observe from the ones where I sit (player or
  // moderator — those also live in My Games, so they go last here); both
  // sections sorted by most recent move.
  const isMine = g => g.players.some(p => p.user_id === currentUser.id);
  const mine   = games.filter(isMine).sort(_byLastActivity);
  const others = games.filter(g => !isMine(g)).sort(_byLastActivity);

  list.innerHTML = '';
  if (others.length) {
    list.appendChild(_gamesGroupTitle(
      `<span>👁️ Other tables — open as observer</span>` +
      `<span class="games-group-count text-muted">· ${others.length}</span>`
    ));
    for (const g of others) list.appendChild(_buildAllGameRow(g, false));
  }
  if (mine.length) {
    list.appendChild(_gamesGroupTitle(
      `<span>🎮 Your tables — you play or moderate (also in My Games)</span>` +
      `<span class="games-group-count text-muted">· ${mine.length}</span>`
    ));
    for (const g of mine) list.appendChild(_buildAllGameRow(g, true));
  }
}

function _buildAllGameRow(g, mineSection) {
  const myPlayers   = g.players.filter(p => p.user_id === currentUser.id);
  const nonModCount = g.players.filter(p => p.faction !== 'moderator').length;
  const sorted      = _sortByFactionOrder(g.players.filter(p => p.faction !== 'moderator'), g);
  const mod         = g.players.find(p => p.faction === 'moderator');

  // In the "your tables" section, show which seat(s) are yours.
  let youBadge = '';
  if (mineSection && myPlayers.length) {
    const seats = myPlayers
      .map(p => (p.faction === 'moderator' ? 'MOD' : (p.faction || '?').toUpperCase()))
      .join(' + ');
    youBadge = `<span class="badge badge-you">YOU · ${esc(seats)}</span>`;
  }

  // One seat per line: faction, player and VP line up in three columns.
  const playerRows = sorted.map(p => `
    <span class="roster-faction faction-${esc(p.faction || '')}">${esc((p.faction || '?').toUpperCase())}</span>
    <span class="roster-name">${esc(p.user_display_name || '—')}</span>
    <span class="roster-vp">${p.current_vp} VP</span>`).join('');

  const modLine = mod
    ? `<span class="roster-faction roster-mod">MOD</span>
       <span class="roster-name roster-mod">${esc(mod.user_display_name || '—')}</span><span></span>`
    : '';

  const row = el('div', `game-row gtype-${g.game_type_code}`);
  row.style.flexDirection = 'column';
  row.style.alignItems    = 'flex-start';
  row.style.gap           = '.4rem';
  row.innerHTML = `
    <div style="display:flex;align-items:center;gap:.75rem;width:100%;flex-wrap:wrap">
      ${_gtypeBadge(g.game_type_code)}
      <span class="badge badge-${g.status}">${g.status}</span>
      <span class="game-name">${esc(g.name)}</span>
      ${youBadge}
      <span class="game-meta">Turn ${g.current_turn}</span>
      <span class="game-meta">${nonModCount} players</span>
      <span class="game-meta text-muted" style="margin-left:auto;font-size:.7rem">${timeAgo(g.last_activity_at)}</span>
    </div>
    <div class="game-roster">${playerRows}${modLine}</div>`;
  row.addEventListener('click', (e) => {
    if (e.target.closest('a.game-row-link') && !_isPlainClick(e)) return;
    currentGameId = g.id;
    activeFaction = null;
    isObserver    = !myPlayers.length;
    _backScreen   = 'all-games';
    navigateTo('game');
  });
  _linkRow(row, g.id);
  return row;
}

// ── Card Manifest ──────────────────────────────────────────────────────────────
let _manifestCache = [];

const _MANIFEST_DECK_LABELS = {
  main:      'Main deck',
  treasures: 'Treasures',
  naval:     'Naval',
  caravan:   'Caravan',
  ng:        'National Goals',
  gw:        'Great War',
  // Castles of Sand
  response:  'Response',
  levant:    'Levant Nobles',
  eastern:   'Eastern Nobles',
  southern:  'Southern Nobles',
  western:   'Western Nobles',
  title:     'Titles',
  faction:   'Faction (Royal, Office)',
};

// Card type as shown/filtered: explicit type, else derived from legacy flags.
function _manifestType(c) {
  return c.card_type || (c.is_home_card ? 'home' : 'event');
}

async function loadCardManifest() {
  if (window.I18N) I18N.game(qs('#manifest-game-type')?.value);
  // Wire controls once.
  const typeEl = qs('#manifest-game-type');
  if (typeEl && !typeEl.dataset.wired) {
    typeEl.addEventListener('change', loadCardManifest);
    typeEl.dataset.wired = '1';
  }
  for (const sel of ['#manifest-deck-filter', '#manifest-type-filter', '#manifest-turn-filter', '#manifest-sort']) {
    const elx = qs(sel);
    if (elx && !elx.dataset.wired) {
      elx.addEventListener('change', _renderFilteredManifest);
      elx.dataset.wired = '1';
    }
  }
  const searchEl = qs('#manifest-search');
  if (searchEl && !searchEl.dataset.wired) {
    searchEl.addEventListener('input', _renderFilteredManifest);
    searchEl.dataset.wired = '1';
  }

  const list = qs('#manifest-list');
  const gameType = typeEl?.value || 'vq';
  list.innerHTML = '<p class="text-muted">Loading…</p>';
  try {
    _manifestCache = await CastleAPI.listCards(gameType);
    _populateManifestFilters();
    _renderFilteredManifest();
  } catch (err) {
    list.innerHTML = `<p style="color:var(--accent)">${esc(err.message)}</p>`;
  }
}

// Build the deck / card-type filter options from whatever the loaded game
// actually contains (decks and types vary per game).
function _populateManifestFilters() {
  const decks = [...new Set(_manifestCache.map(c => c.deck_type || 'main'))].sort();
  const types = [...new Set(_manifestCache.map(_manifestType))].sort();
  _fillManifestSelect(qs('#manifest-deck-filter'), 'All decks', decks,
    d => _MANIFEST_DECK_LABELS[d] || d);
  _fillManifestSelect(qs('#manifest-type-filter'), 'All card types', types, t => t);

  // Entry-turn options: every distinct turn present (numeric), plus a bucket
  // for cards whose entry is gated by a condition (e.g. VQ Catholic League).
  const turns = [...new Set(_manifestCache.map(c => c.available_from_turn ?? 1))]
    .sort((a, b) => a - b)
    .map(String);
  const hasConditional = _manifestCache.some(c => c.available_condition);
  const turnValues = hasConditional ? [...turns, 'conditional'] : turns;
  _fillManifestSelect(qs('#manifest-turn-filter'), 'All entry turns', turnValues,
    v => v === 'conditional' ? 'With entry condition' : `Turn ${v}`);
}

function _fillManifestSelect(sel, allLabel, values, labelFn) {
  if (!sel) return;
  const prev = sel.value;
  sel.innerHTML = `<option value="">${allLabel}</option>` +
    values.map(v => `<option value="${esc(v)}">${esc(labelFn(v))}</option>`).join('');
  sel.value = values.includes(prev) ? prev : '';
}

function _sortManifest(cards, sort) {
  const byCode = (a, b) =>
    (a.card_natural_id || '').localeCompare(b.card_natural_id || '', undefined, { numeric: true });
  const arr = cards.slice();
  switch (sort) {
    case 'name':     arr.sort((a, b) => (a.name || '').localeCompare(b.name || '') || byCode(a, b)); break;
    case 'ops_asc':  arr.sort((a, b) => (a.ops_value - b.ops_value) || byCode(a, b)); break;
    case 'ops_desc': arr.sort((a, b) => (b.ops_value - a.ops_value) || byCode(a, b)); break;
    case 'turn':     arr.sort((a, b) => (a.available_from_turn - b.available_from_turn) || byCode(a, b)); break;
    case 'deck':     arr.sort((a, b) => (a.deck_type || '').localeCompare(b.deck_type || '') || byCode(a, b)); break;
    case 'type':     arr.sort((a, b) => _manifestType(a).localeCompare(_manifestType(b)) || byCode(a, b)); break;
    default:         arr.sort(byCode);
  }
  return arr;
}

function _renderFilteredManifest() {
  const list = qs('#manifest-list');
  const q          = (qs('#manifest-search')?.value || '').trim().toLowerCase();
  const deckFilter = qs('#manifest-deck-filter')?.value || '';
  const typeFilter = qs('#manifest-type-filter')?.value || '';
  const turnFilter = qs('#manifest-turn-filter')?.value || '';
  const sort       = qs('#manifest-sort')?.value || 'code';

  let cards = _manifestCache;
  if (deckFilter) cards = cards.filter(c => (c.deck_type || 'main') === deckFilter);
  if (typeFilter) cards = cards.filter(c => _manifestType(c) === typeFilter);
  if (turnFilter === 'conditional') cards = cards.filter(c => c.available_condition);
  else if (turnFilter) cards = cards.filter(c => (c.available_from_turn ?? 1) === Number(turnFilter));
  if (q) cards = cards.filter(c =>
    `${c.name || ''} ${c.card_natural_id || ''} ${c.description || ''}`.toLowerCase().includes(q));
  cards = _sortManifest(cards, sort);

  const filtered = deckFilter || typeFilter || turnFilter || q;
  const countEl = qs('#manifest-count');
  if (countEl) {
    countEl.textContent = _manifestCache.length
      ? `${cards.length} card${cards.length === 1 ? '' : 's'}${filtered ? ` of ${_manifestCache.length}` : ''}`
      : '';
  }

  if (!_manifestCache.length) {
    list.innerHTML = '<p class="text-muted text-sm">No cards have been loaded for this game yet.</p>';
    return;
  }
  if (!cards.length) {
    list.innerHTML = '<p class="text-muted text-sm">No matches found.</p>';
    return;
  }

  const _mgame = { game_type_code: qs('#manifest-game-type')?.value || '' };
  list.innerHTML = '';
  for (const c of cards) {
    const ctype = _manifestType(c);
    const tags = [];
    if (c.is_home_card && c.home_card_faction)
      tags.push(`<span class="text-muted text-xs">HC: ${esc(c.home_card_faction)}</span>`);
    const _aligned = c.aligned_faction ? _pipNormFaction(c.aligned_faction) : _pipCardAligned(_mgame, c);
    if (_aligned)
      tags.push(`<span class="text-muted text-xs">aligned: ${esc(_aligned)}</span>`);
    const hasDetail = !!c.description;
    const turnLabel = c.available_condition
      ? `Turn ${c.available_from_turn} (${esc(c.available_condition)})`
      : `Turn ${c.available_from_turn}`;

    const div = el('div', 'pile-card');
    div.innerHTML = `
      <div class="pile-card-name" style="${hasDetail ? 'cursor:pointer' : ''}">
        <span class="text-muted text-xs" style="font-family:monospace">${esc(c.card_natural_id)}</span>
        ${esc(c.name)}${_autoBadge(c)}
        <span class="badge badge-${esc(ctype)}">${esc(ctype)}</span>
        <span class="text-muted text-xs">${esc(_MANIFEST_DECK_LABELS[c.deck_type] || c.deck_type)}</span>
        <span class="text-muted text-xs">${c.ops_value} CP${c.ops_value_headline != null ? ` / ${c.ops_value_headline} HL` : ''}</span>
        <span class="text-muted text-xs">⏱ ${turnLabel}</span>
        ${tags.join(' ')}
        ${hasDetail ? ' <span class="text-muted text-xs pile-card-toggle">▸</span>' : ''}
      </div>
      ${hasDetail ? `<div class="pile-card-detail" style="display:none">
        <div class="pile-card-desc text-xs">${esc(c.description)}</div>
      </div>` : ''}`;

    if (hasDetail) {
      const nameEl   = div.querySelector('.pile-card-name');
      const detailEl = div.querySelector('.pile-card-detail');
      const toggleEl = div.querySelector('.pile-card-toggle');
      nameEl.addEventListener('click', () => {
        const open = detailEl.style.display !== 'none';
        detailEl.style.display = open ? 'none' : 'block';
        if (toggleEl) toggleEl.textContent = open ? '▸' : '▾';
      });
    }
    list.appendChild(div);
  }
}

// ── Game detail ───────────────────────────────────────────────────────────────
// Clear all per-game PIP board state (data caches + their dirty flags) so
// nothing carries across a game switch. Does NOT touch the shared board
// definition, the wired-listener flags, or the map controller.
function _pipResetSessionState() {
  _pipMarkers = null;        _pipMarkersDirty = false;
  _pipTrade = null;          _pipTradeDirty = false;
  _pipReforms = null;        _pipReformsDirty = false;
  _pipVp = null;             _pipVpDirty = false;
  _pipMinors = null;         _pipMinorsDirty = false;
  _pipReligion = null;       _pipReligionDirty = false;
  _pipDiplo = null;          _pipDiploDirty = false;
  _pipNorman = null;         _pipNormanDirty = false;
  _pipAbbeys = null;         _pipAbbeysDirty = false;
  _pipStems = null;          _pipStemsDirty = false;
  _pipCourtIntriguesActive = false;
  _pipSelectedCity = null;   _pipMoving = null;
  _pipRenderedGameId = null;
  _pipSyncResetForNewGame();
}
// A user-initiated Refresh is an AUTHORITATIVE resync. Each PIP panel keeps a
// local copy plus a "dirty" flag and, while that flag is up, refuses to adopt
// the server's state so an unsaved edit isn't clobbered. The saves are
// fire-and-forget, so one save that never lands pins the client to its own
// stale copy for the rest of the session: the journal and the hand keep
// updating (they hold no local copy), the map, the bishops, the diplomacy and
// the rest of the tabs do not. Pressing Refresh drops the flags so every panel
// takes the server's copy again — the map and the tabs refresh like the log.
function _pipDropLocalEdits() {
  // A panel whose save is still on its way keeps its flag: its own response
  // settles it, and adopting the pre-save server copy now would only flicker.
  Object.keys(_PIP_PANELS).forEach(name => {
    if (!_pipInflight[name]) _PIP_PANELS[name].setDirty(false);
  });
}

// ── PIP board sync: three-way-merge saves, one at a time ───────────────────
// Every PIP panel keeps a local copy of its game_variables key(s). A save sends
// the panel's current value AND its `base` — the server value that copy was
// derived from — and the server applies only base → mine onto whatever is
// stored now (backend castle/merge3.py). A tab left open for half an hour can
// therefore never erase what the rest of the table did meanwhile.
//
// Saves run one at a time, in order, and read the panel's value when the
// request actually LEAVES — so a burst of clicks collapses into one request,
// and a failed request leaves the base where it was (the next save re-sends
// the whole delta).
//
// Invariant — base and local copy always share their starting point:
//   • a panel ADOPTS the server state  → base := that server state
//   • a save LEAVES                    → base := exactly what was sent
// A response never moves the base. If the server merged in other players'
// changes, a quiet reload adopts them (resetting the base) once you're idle.
const _PIP_PANELS = {
  markers:  { keys: ['pip_markers'],   local: () => _pipMarkers,  vars: x => ({ pip_markers: x }),   setDirty: v => { _pipMarkersDirty = v; } },
  trade:    { keys: ['pip_trade'],     local: () => _pipTrade,    vars: x => ({ pip_trade: x }),     setDirty: v => { _pipTradeDirty = v; } },
  reforms:  { keys: ['pip_reforms'],   local: () => _pipReforms,  vars: x => ({ pip_reforms: x }),   setDirty: v => { _pipReformsDirty = v; } },
  vp:       { keys: ['pip_vp_store', 'pip_excom', 'pip_card_markers'], local: () => _pipVp,
              vars: x => ({ pip_vp_store: x.store, pip_excom: x.excom, pip_card_markers: x.cards }),
              setDirty: v => { _pipVpDirty = v; } },
  minors:   { keys: ['pip_minors'],    local: () => _pipMinors,   vars: x => ({ pip_minors: x }),    setDirty: v => { _pipMinorsDirty = v; } },
  religion: { keys: ['pip_religion'],  local: () => _pipReligion, vars: x => ({ pip_religion: x }),  setDirty: v => { _pipReligionDirty = v; } },
  diplo:    { keys: ['pip_diplomacy'], local: () => _pipDiplo,    vars: x => ({ pip_diplomacy: x }), setDirty: v => { _pipDiploDirty = v; } },
  norman:   { keys: ['pip_norman'],    local: () => _pipNorman,   vars: x => ({ pip_norman: x }),    setDirty: v => { _pipNormanDirty = v; } },
  abbeys:   { keys: ['pip_abbeys'],    local: () => _pipAbbeys,   vars: x => ({ pip_abbeys: x }),    setDirty: v => { _pipAbbeysDirty = v; } },
  stems:    { keys: ['pip_stems'],     local: () => _pipStems,    vars: x => ({ pip_stems: x }),     setDirty: v => { _pipStemsDirty = v; } },
};
const _pipBaseOf = {};        // panel → { key: value } its local copy derives from
const _pipInflight = {};      // panel → saves queued or in flight
const _pipQueued = new Set(); // panel saves queued but not yet sent
const _pipRetries = {};       // panel → consecutive failed attempts
let _pipSaveChain = Promise.resolve();
let _pipSavesPending = 0;     // any PIP save queued or in flight
const _pipJ = (x) => JSON.parse(JSON.stringify(x === undefined ? null : x));
// Order-independent JSON, so a server round-trip that reorders object keys
// doesn't look like a change.
function _pipCanon(x) {
  if (Array.isArray(x)) return '[' + x.map(_pipCanon).join(',') + ']';
  if (x && typeof x === 'object') return '{' + Object.keys(x).sort().map(k => JSON.stringify(k) + ':' + _pipCanon(x[k])).join(',') + '}';
  return JSON.stringify(x === undefined ? null : x);
}
const _pipSame = (a, b) => _pipCanon(a) === _pipCanon(b);

// Called at every point where a panel takes the server's state as its own.
function _pipAdoptBase(name, game) {
  const gv = (game && game.game_variables) || {};
  const b = {};
  _PIP_PANELS[name].keys.forEach(k => { b[k] = _pipJ(gv[k]); });
  _pipBaseOf[name] = b;
}
function _pipSyncResetForNewGame() {
  // Saves already queued for the game we're leaving still go out: freeze
  // their payload now, before the panels' local copies are cleared.
  for (const d of _pipQueued) {
    if (d.frozen) continue;
    const P = _PIP_PANELS[d.name], local = P.local();
    if (local != null) d.frozen = { mine: _pipJ(P.vars(local)), base: _pipBaseOf[d.name] ? _pipJ(_pipBaseOf[d.name]) : null };
  }
  Object.keys(_PIP_PANELS).forEach(n => { delete _pipBaseOf[n]; _pipInflight[n] = 0; _pipRetries[n] = 0; });
}
function _pipEnqueue(task) {
  _pipSavesPending++;
  const run = _pipSaveChain.then(task);
  _pipSaveChain = run.catch(() => {}).then(() => { _pipSavesPending--; });
  return run;
}
// After the server answered a save: keep the in-memory game in step with what
// is stored, and if other players' changes were merged in, adopt them soon.
function _pipAfterSave(gid, mine, res) {
  // First change wins: if another player had already changed the same thing,
  // the server kept theirs and rejected ours — tell the player who just acted,
  // now, while they can still redo it on the real board.
  const conflicts = (res && res.merge_conflicts) || [];
  if (conflicts.length && currentGame && String(currentGame.id) === String(gid)) _pipConflictNotice(conflicts);
  const gv = res && res.game_variables;
  if (!gv || !currentGame || String(currentGame.id) !== String(gid)) return;
  currentGame.game_variables = currentGame.game_variables || {};
  Object.keys(mine).forEach(k => { currentGame.game_variables[k] = gv[k]; });
  if (Object.keys(mine).some(k => !_pipSame(gv[k], mine[k]))) _quietReloadWhenIdle(400);
}
// Save one panel. The promise settles once its state has reached the server
// (rejects if the request failed — the panel then stays dirty and retries).
function _pipPersist(name) {
  if (typeof CastleAPI === 'undefined' || !_pipGameId) return Promise.resolve();
  const P = _PIP_PANELS[name];
  P.setDirty(true);
  _pipInflight[name] = (_pipInflight[name] || 0) + 1;
  const desc = { name, gid: _pipGameId, frozen: null };
  _pipQueued.add(desc);
  return _pipEnqueue(async () => {
    _pipQueued.delete(desc);
    const live = !desc.frozen && desc.gid === _pipGameId;
    try {
      let mine, base;
      if (desc.frozen) ({ mine, base } = desc.frozen);
      else if (live) {
        const local = P.local();
        if (local == null) return;
        // No base: this panel never took the server's state, so its copy is not
        // the game's. Saving it would overwrite the game blind. Never.
        if (!_pipBaseOf[name]) { console.warn(`PIP ${name}: not loaded, save skipped`); return; }
        mine = _pipJ(P.vars(local));
        base = _pipJ(_pipBaseOf[name]);
      } else return;
      if (base && _pipSame(mine, base)) return;     // nothing new since the last send
      const payload = { game_variables: mine };
      if (base) payload.base = base;
      // The base moves the moment the request LEAVES: later edits are deltas on
      // top of `mine`. If the panel adopts the server state while we wait, that
      // adoption resets the base and must win — so never touch it afterwards.
      const prevBase = _pipBaseOf[name];
      if (live) _pipBaseOf[name] = mine;
      let res;
      try {
        res = await CastleAPI.updateVariables(desc.gid, payload, activeFaction || null);
      } catch (e) {
        // Failed: put the base back (unless an adoption replaced it), so the
        // next attempt re-sends the whole delta.
        if (live && _pipBaseOf[name] === mine) _pipBaseOf[name] = prevBase;
        throw e;
      }
      if (live) _pipRetries[name] = 0;
      _pipAfterSave(desc.gid, mine, res);
    } catch (e) {
      if (live && desc.gid === _pipGameId) _pipScheduleRetry(name);
      throw e;
    } finally {
      if (desc.gid === _pipGameId) {
        _pipInflight[name] = Math.max(0, (_pipInflight[name] || 1) - 1);
        // Settle the dirty flag once nothing newer is queued and the local
        // copy is exactly what the server has from us.
        const local = P.local();
        if (!_pipInflight[name] && local != null && _pipBaseOf[name]
            && _pipSame(_pipJ(P.vars(local)), _pipBaseOf[name])) P.setDirty(false);
      }
    }
  });
}
function _pipScheduleRetry(name) {
  const n = (_pipRetries[name] = (_pipRetries[name] || 0) + 1);
  if (n > 3) return;   // give up quietly; the next edit or a Refresh resyncs
  setTimeout(() => { if (!_pipInflight[name]) _pipPersist(name).catch(() => {}); }, 2000 * n);
}
// Non-blocking notice for rejected changes. Mounted on <body> (outside the
// game screen) with its own class, so it neither blocks the auto-refresh (it's
// not a dialog) nor gets hidden by the observer read-only rules.
function _pipConflictNotice(conflicts) {
  let box = document.getElementById('castle-conflict-notice');
  if (!box) {
    box = el('div', 'conflict-toast');
    box.id = 'castle-conflict-notice';
    document.body.appendChild(box);
  }
  // The server speaks in board ids ("control of siena", "hre R units");
  // show the names players know.
  const pretty = (c) => String(c).replace(/\b[a-z][a-z_]*\b/g, w =>
    _pipCityById(w) ? _pipCityName(w) : (_PIP_ALL_POWERS.includes(w) ? _pipPowerLabel(w) : w));
  const items = conflicts.slice(0, 8).map(c => `<li>${esc(pretty(c))}</li>`).join('')
    + (conflicts.length > 8 ? `<li>… and ${conflicts.length - 8} more</li>` : '');
  box.innerHTML = `<button class="conflict-toast-x" title="Dismiss">✕</button>
    <strong>⚠️ Not applied — another player changed the same thing first:</strong>
    <ul>${items}</ul>
    <div class="conflict-toast-foot">Your board is being refreshed to show the current state. Redo the move if it still makes sense.</div>`;
  box.querySelector('.conflict-toast-x').addEventListener('click', () => box.remove());
  clearTimeout(box._timer);
  box._timer = setTimeout(() => box.remove(), 25000);
}
// Saves that derive straight from currentGame (flags, dungeons, the seated
// Pope, entered leaders, ruler modifiers). The caller passes the value it
// started from as `base` — captured BEFORE it touched currentGame.
function _pipPersistDirect(vars, base) {
  if (typeof CastleAPI === 'undefined' || !_pipGameId) return Promise.resolve();
  const gid = _pipGameId, mine = _pipJ(vars), b = {};
  Object.keys(mine).forEach(k => { b[k] = _pipJ(base ? base[k] : null); });
  return _pipEnqueue(async () => {
    const res = await CastleAPI.updateVariables(gid, { game_variables: mine, base: b }, activeFaction || null);
    _pipAfterSave(gid, mine, res);
  });
}

// ── Auto-refresh: see other players' moves without pressing Refresh ─────────
// GET /games/{id} carries a sync_token (a fingerprint of the board, players and
// journal). Every 30 s — and when the tab comes back into view — we ask for the
// current token and reload quietly only if it changed. Never while you're
// typing, choosing in a list, have a dialog open, are mid-move on the map, or
// have a save on its way: the reload waits until you're idle.
let _syncToken = null;
const _SYNC_POLL_MS = 30000;
function _userBusy() {
  const a = document.activeElement;
  if (a && (a.tagName === 'TEXTAREA' || a.tagName === 'SELECT'
      || (a.tagName === 'INPUT' && !['button', 'submit', 'checkbox', 'radio'].includes(a.type)))) return true;
  const dialogOpen = [...document.querySelectorAll('.overlay, .modal-overlay')]
    .some(o => o.isConnected && getComputedStyle(o).display !== 'none');
  if (dialogOpen) return true;
  if (_pipMoving) return true;
  if (_pipSavesPending > 0) return true;
  if (tmBusy()) return true;
  if (ieBusy()) return true;
  if (cosBusy()) return true;
  if (cosRelBusy()) return true;
  if (cosYearBusy()) return true;
  if (cosBattleBusy()) return true;
  if (cosVpBusy()) return true;
  if (cosMoveBusy()) return true;
  if (cosControlBusy()) return true;
  if (cosUpkeepBusy()) return true;
  return false;
}
// What the Tanto Monta map needs from the app.
// ── TM: decided ahead of one's turn (castle/tm_plans.py; the owner, 26 Dec 2026) ──
const _TM_PLAN_WHY = 'Only you see it. CASTLE does it when your turn comes; if it is no longer possible by then, it asks you.';
const _tmPlanOpen = new Map();      // the forms unfolded by hand, in this visit
// what is decided, with its Cancel; or why it was dropped
function _tmPlanNote(plan, text, what) {
  if (!plan) return '';
  if (plan.dropped != null) return `<div class="tm-plan-note is-dropped">⚠️ What you had decided ahead was not done: ${esc(plan.dropped)}. <strong>Decide again.</strong> <button type="button" class="btn-ghost btn-sm" data-plan-cancel="${what}">OK</button></div>`;
  return `<div class="tm-plan-note">🕒 <strong>Decided, only you see it:</strong> ${text} <button type="button" class="btn-ghost btn-sm" data-plan-cancel="${what}">Cancel</button></div>`;
}
// the form itself: in sight until something is decided, then folded under "Change it"
function _tmPlanFold(live, html, key, title = 'Change it') {
  if (!live) return html;
  return `<details class="tm-plan-fold" data-plan-fold="${esc(key)}"${_tmPlanOpen.get(key) ? ' open' : ''}><summary class="text-sm">${title}</summary>${html}</details>`;
}
function _tmPlanWire(box, game, onError) {
  box.querySelectorAll('[data-plan-fold] > summary').forEach(x => x.addEventListener('click', () => { _tmPlanOpen.set(x.parentNode.dataset.planFold, !x.parentNode.open); }));
  box.querySelectorAll('[data-plan-cancel]').forEach(b => b.addEventListener('click', async () => {
    b.disabled = true;
    try { await CastleAPI.tmCancelPlan(game.id, b.dataset.planCancel, activeFaction); await loadGameDetail(game.id); }
    catch (e) { b.disabled = false; onError(e); }
  }));
}

// 18.6: each player picks where the winter regular of each power goes (or none,
// if already placed by hand: the moderator only); the moderator may answer for anyone.
// ahead: before his turn of the Winter, a player leaves it decided (castle/tm_plans.py).
async function _tmRenderReplacements(box, game, ahead = false) {
  let r;
  try { r = await CastleAPI.tmReplacements(game.id, activeFaction && activeFaction !== 'moderator' ? activeFaction : null); } catch (e) { box.innerHTML = ''; return; }
  const P = (f) => f.charAt(0).toUpperCase() + f.slice(1);
  const isMod = (game.players || []).some(p => p.user_id === currentUser?.id && p.faction === 'moderator');
  if (r.done) {
    box.innerHTML = `<div class="tm-surrender done">🪖 Winter replacements (18.6) placed on the map for every player.</div>`;
    return;
  }
  const mine = isMod && !ahead ? r.pending : r.pending.filter(f => f === activeFaction);
  const form = (f) => {
    const powers = r.options[f] || {};
    const rows = Object.entries(powers).map(([pw, o]) => `<div class="tm-repl-row">
        <span>${esc(r.power_names[pw] || pw)}</span>
        <select data-f="${f}" data-pw="${pw}" class="tm-repl-space">
          ${o.spaces.map(s => `<option value="${s}">${esc(r.names[s] || s)}</option>`).join('')}
          ${isMod || (game.game_variables?.tm_rules || {}).enforce === false ? '<option value="none">None (already placed by hand)</option>' : ''}
        </select>
        ${o.kinds.length > 1 ? `<select data-f="${f}" data-pw="${pw}" class="tm-repl-kind">${o.kinds.map(k => `<option value="${k}">${k}</option>`).join('')}</select>` : `<span class="text-muted text-xs">${o.kinds[0]}</span>`}
      </div>`).join('');
    return `<div class="tm-repl-form" data-f="${f}" style="margin-top:.35rem">${isMod ? `<strong>${P(f)}</strong>` : ''}${rows || ' <span class="text-muted text-xs">no power can take a replacement</span>'}
      <button class="btn-primary btn-sm tm-repl-go" data-f="${f}" style="margin-top:.25rem">${ahead ? 'Leave it decided' : `Confirm ${P(f)}'s replacements`}</button></div>`;
  };
  const plan = r.my_plan || null, live = plan && plan.dropped == null ? plan : null;
  const planned = live ? Object.entries(live.picks || {}).filter(([, x]) => x && x.space).map(([pw, x]) => `${esc(r.power_names[pw] || pw)}: ${esc(x.kind || '')} in ${esc(r.names[x.space] || x.space)}`).join(' · ') : '';
  // the choice first, the rule under it (25 Dec 2026)
  if (ahead && !mine.length) { box.innerHTML = ''; return; }
  if (ahead) {
    box.innerHTML = `<div class="tm-repl-in">${_tmPlanNote(plan, planned, 'winter')}${_tmPlanFold(live, mine.map(form).join(''), `${game.id}:winter`)}
      <div class="tm-repl-rule">${_TM_PLAN_WHY}<div>In the Winter each power adds one regular to a home key it controls (not in unrest); the Nasrids may take a cavalry (18.6).</div></div>
      <p class="error-msg tm-repl-err"></p></div>`;
    _tmPlanWire(box, game, (e) => { box.querySelector('.tm-repl-err').textContent = e.message; });
  } else box.innerHTML = `<div class="tm-repl-in">${mine.length && plan && !live ? _tmPlanNote(plan, '', 'winter') : ''}${mine.map(form).join('')}
    <div class="tm-repl-rule"><strong>🪖 Winter replacements (18.6):</strong> each power adds one regular to a home key it controls (not in unrest); the Nasrids may take a cavalry; a power with no home key, a militia. Everyone answers now; the units are placed when all have, and the turn waits for it.</div>
    <div class="tm-repl-rule">Answered: ${r.answered.length ? esc(r.answered.map(P).join(', ')) : 'nobody yet'} · waiting for: ${esc(r.pending.map(P).join(', ')) || '—'}</div>
    <p class="error-msg tm-repl-err"></p></div>`;
  if (!ahead) _tmPlanWire(box, game, (e) => { box.querySelector('.tm-repl-err').textContent = e.message; });
  box.querySelectorAll('.tm-repl-go').forEach(b => b.addEventListener('click', async () => {
    const f = b.dataset.f, picks = {};
    box.querySelectorAll(`.tm-repl-space[data-f="${f}"]`).forEach(s => {
      const k = box.querySelector(`.tm-repl-kind[data-f="${f}"][data-pw="${s.dataset.pw}"]`);
      picks[s.dataset.pw] = { space: s.value, kind: k ? k.value : (r.options[f][s.dataset.pw].kinds[0]) };
    });
    b.disabled = true;
    try {
      if (ahead) await CastleAPI.tmPlan(game.id, { what: 'winter', picks }, f);
      else await CastleAPI.tmReplacementsSubmit(game.id, f, picks);
      await loadGameDetail(currentGameId);
    }
    catch (e) { box.querySelector('.tm-repl-err').textContent = e.message; b.disabled = false; }
  }));
}

// TM 18.8: the resource rolls of this winter. CASTLE reads the modifiers and
// the plunder from the map, rolls, and moves the resources; the owner places
// the results himself when he has a fortress in the zone.
const _TM_RES_OUT = { arrives: 'arrives', eliminated: 'eliminated', remains: 'remains', plundered: 'plundered', choice: "Muslim player's choice" };
function _tmResPend(d) { const o = Object.assign({}, d); o.lost = 0; delete o.removed; return Object.assign(o, { _pend: d.lost }); }
function _tmResSummary(d, names) {
  const N = (c) => esc(names[c] || c);
  if (d.by_hand) return 'done by hand';
  if (d.spaces) {
    const nm = (k) => esc((d.names || {})[k] || names[k] || k);
    return Object.entries(d.spaces).map(([k, x]) => `${nm(k)}: ${x.dice.length ? x.dice.join(' ') : 'no units'}${x.lost ? `, <strong>${x.lost} lost</strong>${x.what ? ` (${esc(x.what)})` : x.removed ? ' (removed)' : ''}` : ''}${x.ill.length ? `; <strong>${esc(x.ill.join(', '))} falls ill</strong>, back on Turn ${d.back}` : ''}`).join('; ');
  }
  if (d._pend != null) return `${(d.dice || []).length} dice (${(d.dice || []).join(' ')})`;
  if (d.lost != null) return `${(d.dice || []).length} dice (${(d.dice || []).join(' ')}): ${d.lost ? `${d.lost} militia disbanded${Object.keys(d.removed || {}).length ? ` (${Object.entries(d.removed).map(([k, n]) => `${N(k)} ${n}`).join(', ')})` : ''}` : 'no militia disbanded'}`;
  if (d.discarded != null) return `${d.discarded} resource${d.discarded === 1 ? '' : 's'} discarded${d.kept ? `, ${d.kept} kept` : ''}`;
  const P = (f) => f ? f.charAt(0).toUpperCase() + f.slice(1) : '';
  const route = (pth) => (pth || []).map(N).join(' → ');
  const mods = (d.mods || []).map(([l, n]) => `${esc(l)} +${n}`).join(', ');
  if (d.plan) return Object.entries(d.plan).map(([c, pth]) => pth ? `${N(c)} arrives (${route(pth)})` : `${N(c)} blocked`).join('; ')
    + (d.chosen ? ' <span class="text-muted">(Muslim player\'s choice)</span>' : '');
  if (d.rolls) return d.rolls.map(r => `${r.dice.join('+')}${mods ? ` (${mods})` : ''} = ${r.total}: ${r.got ? `${r.got} naval resource${r.got > 1 ? 's' : ''}` : 'nothing'}`).join('; ')
    + (d.drew < d.won ? ` (only ${d.drew} left in the pool)` : '') + (d.note ? ` <span class="text-muted">(${esc(d.note)})</span>` : '');
  const head = d.dice ? `${d.dice.join('+')}${mods ? ` (${mods})` : ''} = ${d.total}${d.subject ? `, subject to plunder by ${P(d.plunderer)}` : ''}${d.blocked ? `, rolled by ${P(d.interceptor)} on the Caravan Blocked column` : ''}` : '';
  const ap = Object.entries(d.applied || {}).map(([c, o]) => `${N(c)} ${o === 'plundered' && d.interceptor ? `plundered by ${P(d.interceptor)}` : (_TM_RES_OUT[o] || o)}`);
  if (d.plundered_from) ap.unshift(`${N(d.plundered_from)} plundered by ${P(d.plunderer)}`);
  return `${head}${ap.length ? ': ' + ap.join(', ') : ''}`;
}
// Each player sees and answers only their own rolls (the owner of the zone,
// the interceptor of a blocked caravan, the Muslim player's choices); the
// moderator sees them all, by player.
// The rows of the Winter steps that CASTLE rolls or that a player confirms
// (discard, Plague, militia, units home, Naos, resources, reveal). Built once
// per render from /tm/resources; wire() hooks every button in the container.
// 18.7 Naos and naval units return: the player's choices, carried out by CASTLE
// (castle/games/tm/winter_fleet.py) with the Navigation Checks.
function _tmFleetForm(f, i) {
  const out = [];
  const sel = (attr, opts) => `<select ${attr} style="width:auto;padding:.1rem .3rem">${opts.map(([v, l]) => `<option value="${esc(v)}">${esc(l)}</option>`).join('')}</select>`;
  const free = 'no check: Experienced Pilot';
  (f.naos || []).forEach(n => {
    const opts = (n.settlements || []).map(t => [`settlement:${t.id}`, `to ${t.name} (no check)`]);
    if (n.ashore) opts.push(['keep', 'stays in the settlement']);
    opts.push(['built', `to the Built Naos box (${f.pilot ? free : 'Navigation +2'}${n.loot ? '; its resources to the Warehouse, the Nao to the Turn Track' : ''})`]);
    if (!n.ashore) opts.push(['stay', n.no_check ? 'stay at sea (no check: Overseas Voyages this turn)' : f.pilot ? `stay at sea (${free})` : 'stay at sea (Navigation; +1 if two or more of yours stay in the zone)']);
    out.push(`<div><img src="/castle/static/img/tm/${esc(n.id)}.webp" alt="" style="height:1.5rem;vertical-align:middle"> <strong>${esc(n.name)}</strong> in ${esc(n.zone_name)}${n.damaged ? ' (damaged)' : ''}${n.loot ? ' with loot' : ''}: ${sel(`data-fln="${i}" data-id="${esc(n.id)}"`, opts)}</div>`);
  });
  (f.escorts || []).forEach(e => {
    const opts = [['stay', 'stays in the Ocean Zone']].concat((e.home || []).map(h => [`home:${h.id}`, f.pilot ? `to ${h.name} (${free})` : `tries ${h.name} (Navigation +3: damaged stays, sunk is lost)`]));
    out.push(`<div>🛡 ${esc(e.name)} escorting in ${esc(e.zone_name)}: ${sel(`data-fle="${i}" data-ref="${esc(e.ref)}"`, opts)}</div>`);
  });
  (f.fleets || []).forEach(s => {
    const names = s.option_names || {};
    if (!s.options.length) { out.push(`<div>⚓ ${s.n} ${esc(s.power_name)} squadron${s.n > 1 ? 's' : ''} in ${esc(s.space_name)}: <span class="tm-warn">no port of its power to go to: eliminated</span></div>`); return; }
    if (s.options.length === 1) { out.push(`<div>⚓ ${s.n} ${esc(s.power_name)} in ${esc(s.space_name)} → ${esc(names[s.options[0]])}</div>`); return; }
    out.push(`<div>⚓ ${s.n} ${esc(s.power_name)} in ${esc(s.space_name)}, equally near: ${s.options.map((p, k) =>
      `<label class="text-xs">${esc(names[p])} <input type="number" min="0" max="${s.n}" value="${k === 0 ? s.n : 0}" data-flf="${i}" data-ref="${esc(s.ref)}" data-p="${esc(p)}" style="width:3rem"></label>`).join(' ')}</div>`);
  });
  (f.leaders || []).forEach(l => {
    if (l.alone || l.options.length < 2) { out.push(`<div>👤 ${esc(l.name)} ${l.alone ? 'goes to a home port of his power' : 'goes with his squadrons'}</div>`); return; }
    out.push(`<div>👤 ${esc(l.name)} goes with the squadrons to ${sel(`data-fll="${i}" data-id="${esc(l.id)}"`, l.options.map(p => [p, (l.option_names || {})[p] || p]))}</div>`);
  });
  if (!out.length) out.push('<div class="text-muted">Nothing at sea: your squadrons are already in ports of your power.</div>');
  return `<div class="text-xs" style="display:flex;flex-direction:column;gap:.25rem">${out.join('')}${(f.staying || []).length ? `<div class="text-muted">Already in a port of their power: ${f.staying.map(s => `${s.n} ${esc(s.power_name)} in ${esc(s.space_name)}`).join(', ')}.</div>` : ''}</div>`;
}
function _tmFleetPlan(box, i, f) {
  const plan = { naos: {}, escorts: {}, fleets: {}, leaders: {} };
  box.querySelectorAll(`[data-fln="${i}"]`).forEach(x => { plan.naos[x.dataset.id] = x.value; });
  box.querySelectorAll(`[data-fle="${i}"]`).forEach(x => { plan.escorts[x.dataset.ref] = x.value; });
  box.querySelectorAll(`[data-flf="${i}"]`).forEach(x => { (plan.fleets[x.dataset.ref] ||= {})[x.dataset.p] = +x.value || 0; });
  box.querySelectorAll(`[data-fll="${i}"]`).forEach(x => { plan.leaders[x.dataset.id] = x.value; });
  return plan;
}
// 18.5 Land units return: where each stack goes, carried out by CASTLE
// (castle/games/tm/winter_home.py), with attrition ("The owning player chooses which units are lost").
function _tmHomeForm(h, i) {
  const out = [], still = [];       // still: the stacks that may stay and stay, unless the player says otherwise
  const num = (attrs, v, max) => `<input type="number" min="0" max="${max}" value="${v}" ${attrs} style="width:3rem">`;
  (h.stacks || []).forEach(s => {
    const names = s.dest_names || {};
    const warn = (x) => s.safe && s.safe[x] === false ? ' ⚠ attrition' : '';
    const head = `🛡 <strong>${s.n} ${esc(s.power_name)}</strong> in ${esc(s.space_name)}: ${s.status === 'may'
      ? (s.stay >= 1000 ? 'may stay' : s.stay_horse ? `may stay (at most ${s.stay} land units, one of them cavalry), the rest to a home key`
        : `may stay (at most ${s.stay} land units), the rest to a home key`)
      : `must leave${s.stay ? ` (${s.stay === 1 ? 'one unit' : s.stay >= 1000 ? 'any' : s.stay} may stay)` : ''}`}`;
    const rows = Object.entries(s.classes || {}).map(([c, n]) => {
      const def = (s.default || {})[c] || {};
      const homeDef = Object.entries(def).find(([x]) => (s.home || []).includes(x) && !(s.nearest || []).includes(x));
      const parts = [];
      if (s.stay) parts.push(`<label>stay ${num(`data-whu="${i}" data-ref="${esc(s.ref)}" data-c="${esc(c)}" data-d="stay"`, def.stay || 0, n)}</label>`);
      (s.nearest || []).forEach(x => {
        parts.push(`<label>${esc(names[x] || x)}${(s.needs_leader || {})[x] ? ' (with the leader)' : ''}${warn(x)} ${num(`data-whu="${i}" data-ref="${esc(s.ref)}" data-c="${esc(c)}" data-d="${esc(x)}"`, def[x] || 0, n)}</label>`);
      });
      if ((s.home || []).length) {
        parts.push(`<label>home key <select data-whk="${i}" data-ref="${esc(s.ref)}" data-c="${esc(c)}" style="width:auto;padding:.1rem .3rem">${s.home.map(x => `<option value="${esc(x)}" ${homeDef && homeDef[0] === x ? 'selected' : ''}>${esc(names[x] || x)}${warn(x)}</option>`).join('')}</select> ${num(`data-whh="${i}" data-ref="${esc(s.ref)}" data-c="${esc(c)}"`, homeDef ? homeDef[1] : 0, n)}</label>`);
      } else if (def.eliminated) {
        parts.push(`<span class="tm-warn">${def.eliminated} with nowhere to go: eliminated</span>`);
        parts.push(`<input type="hidden" data-whu="${i}" data-ref="${esc(s.ref)}" data-c="${esc(c)}" data-d="eliminated" value="${def.eliminated}">`);
      }
      return `<div style="margin-left:1rem">${n} ${esc((s.class_names || {})[c] || c)}: ${parts.join(' ')}</div>`;
    });
    rows.push(`<div data-whx="${i}" data-ref="${esc(s.ref)}" style="margin-left:1rem"></div>`);
    const stays = s.status === 'may' && Object.entries(s.classes || {}).every(([c, n]) => ((s.default || {})[c] || {}).stay === n);
    (stays ? still : out).push(`<div>${head}${rows.join('')}</div>`);
  });
  const nStill = still.length;
  (h.leaders || []).forEach(l => {
    const opts = [['', 'as CASTLE sees fit'], ['stay', 'stays'], ...(l.home || []).map(x => [x, `home to ${(l.home_names || {})[x] || x}`])];
    const near = [...new Set((h.stacks || []).filter(s => s.space === l.space).flatMap(s => s.nearest || []))];
    near.forEach(x => opts.push([x, `with the units to ${((h.stacks || []).find(s => (s.dest_names || {})[x]) || {}).dest_names?.[x] || x}`]));
    out.push(`<div>👤 ${esc(l.name)}: <select data-whl="${i}" data-id="${esc(l.id)}" style="width:auto;padding:.1rem .3rem">${opts.map(([v, t]) => `<option value="${esc(v)}">${esc(t)}</option>`).join('')}</select></div>`);
  });
  if (!out.length && !nStill) out.push('<div class="text-muted">Nothing to move: your land units are in home keys.</div>');
  if (nStill) out.push(`<details class="tmw-still-list"><summary>${nStill === 1 ? '1 stack stays where it is: open to send units home' : `${nStill} stacks stay where they are: open to send units home`}</summary>${still.join('')}</details>`);
  return `<div class="text-xs" style="display:flex;flex-direction:column;gap:.25rem">${out.join('')}</div>`;
}
// Attrition: a stack of several kinds that loses half of its units on the way asks which, the cheapest
// first unless the player says otherwise; drawn again as the units are shared out.
function _tmHomeLosses(box, i, h) {
  const units = _tmHomePlan(box, i).units;
  box.querySelectorAll(`[data-whx="${i}"]`).forEach(x => {
    const s = (h.stacks || []).find(y => y.ref === x.dataset.ref), going = {};
    Object.entries(units[s.ref] || {}).forEach(([c, row]) => Object.entries(row).forEach(([d, n]) => {
      if (d !== 'stay' && d !== 'eliminated' && (s.safe || {})[d] === false) (going[d] ||= {})[c] = n;
    }));
    const ask = Object.entries(going).map(([d, cls]) => [d, cls, Object.values(cls).reduce((t, n) => t + n, 0)])
      .filter(([, cls, n]) => Object.keys(cls).length > 1 && n > 1);
    const key = JSON.stringify(ask);
    if (x.dataset.k === key) return;
    x.dataset.k = key;
    x.innerHTML = ask.map(([d, cls, n]) => {
      const need = Math.ceil(n / 2);
      let left = need;
      return `<div><strong>Attrition on the way to ${esc((s.dest_names || {})[d] || d)}: choose the ${need} of the ${n} units lost</strong> ${(s.cheapest || Object.keys(cls)).filter(c => cls[c]).map(c => {
        const k = Math.min(left, cls[c]);
        left -= k;
        return `<label>${esc((s.class_names || {})[c] || c)} <input type="number" min="0" max="${cls[c]}" value="${k}" data-whz="${i}" data-ref="${esc(s.ref)}" data-c="${esc(c)}" data-d="${esc(d)}" style="width:3rem"></label>`;
      }).join(' ')}</div>`;
    }).join('');
  });
}
function _tmHomePlan(box, i) {
  const plan = { units: {}, leaders: {}, lose: {} };
  box.querySelectorAll(`[data-whz="${i}"]`).forEach(x => { if (+x.value > 0) (plan.lose[`${x.dataset.ref}>${x.dataset.d}`] ||= {})[x.dataset.c] = +x.value; });
  const put = (ref, c, d, n) => { if (!n) return; const row = ((plan.units[ref] ||= {})[c] ||= {}); row[d] = (row[d] || 0) + n; };
  box.querySelectorAll(`[data-whu="${i}"]`).forEach(x => put(x.dataset.ref, x.dataset.c, x.dataset.d, +x.value || 0));
  box.querySelectorAll(`[data-whh="${i}"]`).forEach(x => {
    const k = box.querySelector(`[data-whk="${i}"][data-ref="${x.dataset.ref}"][data-c="${x.dataset.c}"]`);
    put(x.dataset.ref, x.dataset.c, k ? k.value : '', +x.value || 0);
  });
  box.querySelectorAll(`[data-whl="${i}"]`).forEach(x => { if (x.value) plan.leaders[x.dataset.id] = x.value; });
  return plan;
}
function _tmResKit(r, game) {
  const P = (f) => f ? f.charAt(0).toUpperCase() + f.slice(1) : '';
  const N = (c) => esc(r.names[c] || c);
  const route = (pth) => (pth || []).map(N).join(' → ');
  const isMod = (game.players || []).some(p => p.user_id === currentUser?.id && p.faction === 'moderator');
  const me = isObserver ? null : activeFaction;
  const MANUAL = {
    home: ['Your land units go to a controlled home key or the nearest fortified space of their power (at most four there); one may stay in a controlled strategic space, units in the Canaries may stay. A stack whose path crosses or ends on a space not friendly or in unrest loses half its units (you choose which; without a choice, the cheapest first). Leaders go with their units or home. CASTLE moves them.', 'Carry out 18.5'],
    fleet: ['Each Nao goes to your closest settlement, to the Built Naos box or stays at sea; escorts stay or try a home port; naval squadrons go to the nearest port of their power. CASTLE moves them and rolls the checks.', 'Carry out 18.7'],
    algiers: ['TM-033 Algiers Regency: the Muslim player now has up to 6 CP for naval moves and piracy (even in a sea already used). Play them on the map (the panel above it counts them), then confirm: the other players wait.', 'Done: 6 CP played'],
  };
  const rowBody = (it, i, locked, brief) => {
    const mods = (it.mods || []).map(([l, n]) => `${esc(l)} +${n}`).join(', ');
    if (it.done) return `<span class="text-xs">✔ ${it.done.confirmed && MANUAL[it.kind] ? 'done' : _tmResSummary(it.done, r.names)}</span>`;
    const act = !locked && !isObserver && it.actor && (isMod || it.actor === me);
    // CASTLE rolls and the players choose: only the moderator (or a game that does not enforce the rules) marks a step by hand
    const dice = it.auto_wait && ['plague', 'disband'].includes(it.kind);
    const loose = ((game.game_variables || {}).tm_rules || {}).enforce === false;
    const hand = !locked && !isObserver && (isMod ? act || dice : act && loose) && !MANUAL[it.kind] ? `<button class="btn-ghost btn-sm" data-hand="${i}" title="Already rolled at the table, or it does not apply">Done by hand</button>` : '';
    const wrap = (what, ctl) => `<span class="text-xs">${what}</span>${act ? `<div style="margin-top:.25rem;display:flex;gap:.4rem;flex-wrap:wrap;align-items:center">${ctl} ${hand}</div>`
      : locked ? '<div class="text-muted text-xs">Not yet: finish the steps above first.</div>' : `<div class="text-muted text-xs">${it.actor ? `Waiting for ${P(it.actor)}.` : dice ? 'CASTLE rolls these dice by itself, as soon as the required events of the Winter are answered (18.1).' : 'CASTLE rolls it once every player has placed Naos and squadrons.'} ${hand}</div>`}`;
    if (it.kind === 'fleet' && it.fleet) return wrap(_tmFleetForm(it.fleet, i), `<button class="btn-primary btn-sm" data-roll="${i}">Carry out 18.7</button>`);
    if (it.kind === 'home' && it.home) return wrap(_tmHomeForm(it.home, i), `<button class="btn-primary btn-sm" data-roll="${i}">Carry out 18.5</button>`);
    if (MANUAL[it.kind]) return wrap(brief ? '' : MANUAL[it.kind][0], `<button class="btn-primary btn-sm" data-roll="${i}">${MANUAL[it.kind][1]}</button>`);
    if (it.kind === 'plague' && it.pending) {
      return wrap(`${_tmResSummary(it.pending, r.names)}.<div style="margin-top:.2rem">${Object.entries(it.pending.manual || {}).map(([sid, lost]) => {
        const e = (it.exposure || {})[sid] || {}, cls = Object.entries(e.classes || {}), need = Math.min(lost, e.units || 0);
        return `<div><strong>${N(sid)}: choose the ${need} lost</strong> ${cls.map(([c, n]) => `<label class="text-xs" style="display:inline-flex;align-items:center;gap:.3rem;margin:.15rem .6rem .15rem 0">${esc((e.class_names || {})[c] || c)} <input type="number" min="0" max="${n}" value="${cls.length === 1 ? need : 0}" data-pll="${i}" data-s="${sid}" data-c="${esc(c)}" style="width:3.2rem;padding:.1rem .3rem"> <span class="text-muted">of ${n}</span></label>`).join('')}</div>`;
      }).join('')}</div>`,
        `<button class="btn-primary btn-sm" data-plok="${i}">Remove them</button>`);
    }
    if (it.kind === 'plague') {
      return wrap(`Your units in spaces with Plague: ${Object.entries(it.exposure).map(([k, e]) => `${N(k)} (${e.units} unit${e.units === 1 ? '' : 's'}${e.leaders.length ? `, ${e.leaders.length} leader${e.leaders.length > 1 ? 's' : ''}` : ''})`).join('; ')}. One die per unit, each 1 kills one; one die per leader, a 1 sends him to quarantine for two turns.`,
        '');
    }
    if (it.kind === 'disband' && it.pending) {
      const pd = it.pending;
      return wrap(`${_tmResSummary(_tmResPend(pd), r.names)}: <strong>${pd.lost} militia disband</strong>. Choose which (from where they could):
        <div style="margin-top:.2rem">${(it.choices || []).map(({ key, space, power_name, n }) => `<label class="text-xs" style="display:inline-flex;align-items:center;gap:.3rem;margin:.15rem .6rem .15rem 0">${N(space)}${key === space ? '' : ` · ${esc(power_name)}`} <input type="number" min="0" max="${n}" value="0" data-mil="${i}" data-s="${esc(key)}" style="width:3.2rem;padding:.1rem .3rem"> <span class="text-muted">of ${n}</span></label>`).join('')}</div>`,
        `<button class="btn-primary btn-sm" data-milgo="${i}">Disband them</button>`);
    }
    if (it.kind === 'disband') {
      return wrap(`${it.count} militia could disband (not in the Canaries, not in a home key, nor in the formation of a leader of yours): ${Object.entries(it.eligible).map(([sid, n]) => `${N(sid)} ${n}`).join(', ')}.`,
        '');
    }
    if (it.pending) {
      const pd = it.pending, left = pd.left || [];
      const choose = it.kind === 'caravan'
        ? left.map(o => `<button class="btn-primary btn-sm" data-pick="${i}" data-o="${o}">${o === 'eliminated' ? 'Eliminate it' : 'It remains in its box'}</button>`).join(' ')
        : `${pd.colonies.map((c, j) => `<label class="text-xs" style="display:inline-flex;align-items:center;gap:.3rem;margin:.15rem .6rem .15rem 0">${N(c)} <select data-asg="${i}" data-c="${c}" style="width:auto;min-width:0;padding:.15rem .4rem">${[...new Set(left)].map(o => `<option value="${o}" ${o === left[j] ? 'selected' : ''}>${_TM_RES_OUT[o]}</option>`).join('')}</select></label>`).join('')} <button class="btn-primary btn-sm" data-asgo="${i}">Confirm</button>`;
      return wrap(`${_tmResSummary(pd, r.names)}. ${it.kind === 'caravan' ? 'On 9 or more the Muslim player chooses:' : `You have a fortress in the zone: place the results (${left.map(o => _TM_RES_OUT[o]).join(', ')}).`}`, choose);
    }
    if (it.kind === 'discard') {
      const own = !(it.cards[0] || {}).hidden;
      if (!own) return wrap(`${it.cards.length} resource${it.cards.length === 1 ? '' : 's'} to discard.`, '');
      return wrap(`Resources still in your hand that you could not spend in the Action Phase. Tick one only if it reached you during this Winter (a Nao's loot, a ransom).
        <div style="margin-top:.2rem">${it.cards.map(c => `<label class="text-xs" style="display:block"><input type="checkbox" data-keep="${i}" value="${c.id}"> keep ${esc(c.name)} <span class="text-muted">(${c.cp} CP)</span></label>`).join('')}</div>`,
        `<button class="btn-primary btn-sm" data-disc="${i}">Discard ${it.cards.length === 1 ? 'it' : 'them'}</button>`);
    }
    if (it.kind === 'naval') {
      return wrap(`${it.colonies.length} resource${it.colonies.length === 1 ? '' : 's'} (${it.colonies.map(N).join(', ') || '—'})${mods ? ` · ${mods}` : ''}`
        + (it.subject ? ` · <strong>subject to plunder by ${P(it.plunderer)}</strong>` : it.exempt ? ` · not subject to plunder: ${esc(it.exempt)}` : '')
        + (it.fortress ? ' · fortress in the zone: you place the results' : ''),
        `<button class="btn-primary btn-sm" data-roll="${i}">Roll 2D6</button>`);
    }
    if (it.kind === 'caravan_send') {
      const opts = it.options || [];
      const desc = (pl) => Object.entries(pl).map(([c, pth]) => pth ? `<strong>${N(c)}</strong> arrives (${route(pth)})`
        : `<strong>${N(c)}</strong> blocked${it.key_held && !it.key_held[c] ? ' (not under Muslim control)' : ''}: ${P(it.interceptors[c])} rolls`).join('; ');
      const what = opts.length > 1
        ? `Not every caravan can reach its port: two of them need the same space. Choose which arrive:<div style="margin-top:.2rem">${opts.map((pl, k) => `<label class="text-xs" style="display:block;margin:.15rem 0"><input type="radio" name="tm-cv-opt" value="${k}" ${k === 0 ? 'checked' : ''}> ${desc(pl)}</label>`).join('')}</div>`
        : `Paths of Muslim-controlled spaces, none sharing a space: ${desc(opts[0] || {})}`;
      return wrap(what, `<button class="btn-primary btn-sm" data-send="${i}">Send the caravans</button>`);
    }
    if (it.kind === 'caravan') {
      return wrap(`The caravan of ${N(it.caravan)} is blocked${it.key_held ? '' : ' (not under Muslim control)'}: roll on the Caravan Blocked column (2-4 eliminated, 5-6 remains, 7-8 plundered to you, 9+ the Muslim player chooses).`,
        `<button class="btn-primary btn-sm" data-roll="${i}">Roll 2D6</button>`);
    }
    let what = mods || 'no modifier from the map', ctl = '';
    if (it.key === 'trade:france_ns') {
      what = `+1 per trade improvement (max 4)${it.etaples ? '' : ', but only after the Treaty of Étaples (not marked on the VP card)'}`;
      // bought with 2 CP in France's impulse; only the moderator corrects the count by hand
      ctl = isMod ? `<label class="text-xs" title="A correction by hand (moderator)">Improvements <input type="number" min="0" max="4" value="${it.improvements || 0}" data-impr="${i}" style="width:3.2rem"></label> `
        : `<span class="text-xs">Improvements: <strong>${it.improvements || 0}</strong> of 4</span> `;
    }
    if (it.key === 'trade:mesta') {
      const paths = Object.entries(it.mesta_paths || {});
      what = `Mesta marker in <strong>${N(it.mesta_from)}</strong>. ` + (it.mesta_blocked ? 'The Mesta space itself is not Spanish, or has unrest, plague or enemy units: no LoC.'
        : paths.length ? `LoC to ${paths.length} Cantabrian port${paths.length > 1 ? 's' : ''} (+${paths.length}): ${paths.map(([pt, x]) => `${N(pt)} <span class="text-muted">(${route(x)})</span>`).join('; ')}`
        : 'No LoC to a Spanish Cantabrian port (spaces Spanish, without enemy units, unrest or plague, not through another Cantabrian port): no modifier.');
      ctl = `<label class="text-xs"><input type="checkbox" data-brit="${i}" ${it.brittany ? 'checked' : ''}> War in Brittany active (roll twice)</label> `;
    }
    return wrap(what, ctl + `<button class="btn-primary btn-sm" data-roll="${i}">Roll</button>`);
  };
  const SOLO = ['discard', 'plague', 'disband', 'home', 'fleet', 'algiers'];
  const row = (it, i, locked, who) => {
    const head = [who ? P(it.actor || it.player) : '', SOLO.includes(it.kind) ? '' : esc(it.label)].filter(Boolean).join(' · ');
    return `<div class="tm-res-row">${head ? `<strong>${head}</strong><br>` : ''}${rowBody(it, i, locked, who)}</div>`;
  };
  const pilot = r.pilot;
  const pilotBox = pilot && !isObserver && (isMod || pilot.by === me)
    ? `<div class="text-xs" style="margin-top:.35rem">🧭 Experienced Pilot (played by ${P(pilot.by)}) on behalf of <select id="tm-pilot-for" style="width:auto;padding:.1rem .3rem">${['muslim', 'portugal', 'spain', 'france'].map(p => `<option value="${p}" ${p === pilot.for ? 'selected' : ''}>${P(p)}</option>`).join('')}</select>: not subject to plunder this winter.</div>`
    : pilot ? `<div class="text-xs text-muted" style="margin-top:.35rem">🧭 Experienced Pilot played this turn on behalf of ${P(pilot.for)}.</div>` : '';
  const wire = (box) => {
    const err = (e) => { const x = box.querySelector('.tm-res-err'); if (x) x.textContent = e.message; else alert(e.message); };
    const go = async (fn) => { try { await fn(); await loadGameDetail(currentGameId); } catch (e) { err(e); } };
    box.querySelectorAll('[data-roll]').forEach(b => b.addEventListener('click', () => {
      const i = +b.dataset.roll, it = r.items[i], opts = {};
      const q = (sel) => box.querySelector(sel);
      if (q(`[data-impr="${i}"]`)) opts.improvements = +q(`[data-impr="${i}"]`).value || 0;
      if (q(`[data-brit="${i}"]`)) opts.brittany = q(`[data-brit="${i}"]`).checked;
      if (it.kind === 'fleet' && it.fleet) opts.plan = _tmFleetPlan(box, i, it.fleet);
      if (it.kind === 'home' && it.home) opts.plan = _tmHomePlan(box, i);
      b.disabled = true;
      go(() => CastleAPI.tmResourcesRoll(game.id, it.key, opts)).finally(() => { b.disabled = false; });
    }));
    r.items.forEach((it, i) => {
      if (it.kind !== 'home' || !it.home) return;
      _tmHomeLosses(box, i, it.home);
      box.querySelectorAll(`[data-whu="${i}"],[data-whh="${i}"],[data-whk="${i}"]`).forEach(x => x.addEventListener('input', () => _tmHomeLosses(box, i, it.home)));
    });
    box.querySelectorAll('[data-plok]').forEach(b => b.addEventListener('click', () => {
      const i = +b.dataset.plok, assign = {};
      box.querySelectorAll(`[data-pll="${i}"]`).forEach(x => { if (+x.value > 0) (assign[x.dataset.s] ||= {})[x.dataset.c] = +x.value; });
      go(() => CastleAPI.tmResourcesAssign(game.id, r.items[i].key, assign));
    }));
    box.querySelectorAll('[data-milgo]').forEach(b => b.addEventListener('click', () => {
      const i = +b.dataset.milgo, assign = {};
      box.querySelectorAll(`[data-mil="${i}"]`).forEach(x => { if (+x.value > 0) assign[x.dataset.s] = +x.value; });
      go(() => CastleAPI.tmResourcesAssign(game.id, r.items[i].key, assign));
    }));
    box.querySelectorAll('[data-disc]').forEach(b => b.addEventListener('click', () => {
      const i = +b.dataset.disc;
      const keep = [...box.querySelectorAll(`[data-keep="${i}"]:checked`)].map(x => +x.value);
      b.disabled = true;
      go(() => CastleAPI.tmResourcesRoll(game.id, r.items[i].key, { keep })).finally(() => { b.disabled = false; });
    }));
    box.querySelectorAll('[data-send]').forEach(b => b.addEventListener('click', () => {
      const sel = box.querySelector('input[name="tm-cv-opt"]:checked');
      b.disabled = true;
      go(() => CastleAPI.tmResourcesRoll(game.id, r.items[+b.dataset.send].key, { choice: sel ? +sel.value : 0 })).finally(() => { b.disabled = false; });
    }));
    box.querySelectorAll('[data-pick]').forEach(b => b.addEventListener('click', () => {
      const it = r.items[+b.dataset.pick];
      go(() => CastleAPI.tmResourcesAssign(game.id, it.key, { [it.caravan]: b.dataset.o }));
    }));
    box.querySelectorAll('[data-asgo]').forEach(b => b.addEventListener('click', () => {
      const i = +b.dataset.asgo, assign = {};
      box.querySelectorAll(`[data-asg="${i}"]`).forEach(s => { assign[s.dataset.c] = s.value; });
      go(() => CastleAPI.tmResourcesAssign(game.id, r.items[i].key, assign));
    }));
    box.querySelectorAll('[data-hand]').forEach(b => b.addEventListener('click', () => {
      const it = r.items[+b.dataset.hand];
      if (!confirm(`Mark "${it.label}" as done by hand? CASTLE will not roll it nor move anything.`)) return;
      go(() => CastleAPI.tmResourcesByHand(game.id, it.key));
    }));
    box.querySelector('#tm-pilot-for')?.addEventListener('change', (e) => go(() => CastleAPI.tmPilot(game.id, e.target.value)));
  };
  return { row, wire, pilotBox, P, isMod, me, MANUAL };
}

// TM Winter as a sequence of numbered steps in the order of rule 18, then the
// Marriage and Victory phases: each step says whether CASTLE does it (and
// when) or the players do, its state for every player, and where each player
// is now. The buttons of a step live inside it; a player's later steps stay
// locked until their earlier ones are done.
const _tmwOpen = new Map();      // the lines of the Winter panel opened or folded by hand, in this visit
async function _tmRenderWinter(box, game) {
  const turn = game.current_turn ?? 1, last = turn >= (game.max_turns || 7), gv = game.game_variables || {};
  let r = { items: [], names: {} }, rep = null;
  try {
    [r, rep] = await Promise.all([CastleAPI.tmResources(game.id), last ? Promise.resolve(null) : CastleAPI.tmReplacements(game.id)]);
  } catch (e) { box.innerHTML = `<p class="error-msg">Could not load the winter: ${esc(e.message)}</p>`; return; }
  const kit = _tmResKit(r, game);
  const { P, isMod, me } = kit;
  const players = ['muslim', 'portugal', 'spain', 'france'].filter(f => (game.players || []).some(p => p.faction === f));
  const forcedPending = gv.forced_events_applied_turn !== turn && _tmHasPendingForcedEvents(turn);
  const nasLive = tmNasridOptional(game.id);
  const nasAsked = nasLive ?? ((gv.tm_power_status || {}).nasrid || []).includes('optional');
  const nasDone = !!(gv.tm_nasrid_choice && gv.tm_nasrid_choice.turn === turn);
  const indexed = r.items.map((it, i) => [it, i]);
  const rel = (kinds, p) => indexed.filter(([it]) => kinds.includes(it.kind) && (it.player === p || it.actor === p));
  const itemState = (kinds) => (p) => {
    const xs = rel(kinds, p);
    if (!xs.length) return 'na';
    if (xs.some(([it]) => !it.done && it.actor === p)) return 'todo';
    if (xs.some(([it]) => !it.done && it.auto_wait && ['plague', 'disband'].includes(it.kind))) return 'held';      // dice that CASTLE will roll (18.5)
    return xs.some(([it]) => !it.done) ? 'wait' : 'done';
  };
  const S = [];
  const you = (o) => S.push(Object.assign({ type: 'you' }, o));
  const auto = (o) => S.push(Object.assign({ type: 'auto', when: 'at End Turn' }, o));
  // A step CASTLE runs by itself, where a player only acts if a choice is left to him
  const mixed = (o) => S.push(Object.assign({ type: 'you', autoStep: true }, o));
  const START = 'when the last player passed';
  // a required event that asks somebody holds the whole Winter at this step: no dice before its answer
  const evOpen = gv.tm_event || (gv.tm_event_queue || [])[0] || null, evBy = evOpen && (evOpen.asks || evOpen.player);
  mixed({ id: 'forced', rule: '18.1', title: 'Mandatory events due this turn', when: START, kinds: r.algiers ? ['algiers'] : [],
    who: r.algiers ? 'Then the Muslim player plays the 6 CP of the Algiers Regency' : '',
    ...(evOpen ? { state: (p) => p === evBy ? 'todo' : 'held' } : {}),
    body: evOpen ? () => `<span class="text-xs">“${esc(evOpen.name || evOpen.nid)}” waits for an answer${players.includes(evBy) ? ` from ${P(evBy)}` : ''}, in its own panel. The Plague and militia dice (18.5) come after it, rolled by CASTLE.</span>` : r.algiers ? null : () => '<span class="text-xs">Played and removed by CASTLE, with the new rulers and Popes. Their map effects that name a choice (units to place, a port) are in the journal.</span>' });
  auto({ id: 'orders', rule: '18.2', title: 'Military Orders; Nasrid home spaces', when: START, desc: 'Military Orders roll against the corsairs. At End Turn, the Nasrid home spaces held by Spain lose their home status.' });
  mixed({ id: 'discard', rule: '18.3', title: 'Discard unused resources', when: START, kinds: ['discard'], who: 'CASTLE discards every resource still in a hand' });
  auto({ id: 'loans', rule: '18.4', title: 'Loaned markers removed from naval units' });
  mixed({ id: 'plague', rule: '18.5', title: 'Plague', when: START, kinds: ['plague'], who: 'CASTLE rolls; a player chooses the losses only if they could be of more than one kind' });
  mixed({ id: 'disband', rule: '18.5', title: 'Disbanding militia', when: START, kinds: ['disband'], who: 'CASTLE rolls and removes; a player chooses only if they could come from several spaces' });
  you({ id: 'home', rule: '18.5', title: 'Land units back home', kinds: ['home'], who: 'Every player, on the map' });
  if (!last) you({ id: 'repl', rule: '18.6', title: 'New regular for each power', who: 'Every player chooses; CASTLE places them when all have answered',
    state: (p) => !rep ? 'na' : rep.done ? 'done' : (rep.pending || []).includes(p) ? 'todo' : (rep.answered || []).includes(p) ? 'wait' : 'na',
    body: () => '<div class="tm-repl"></div>' });
  auto({ id: 'morisco', rule: '18.6', title: 'Morisco Uprising effects', when: 'when every land unit is home and the new units are placed' });
  you({ id: 'fleet', rule: '18.7', title: 'Naos and naval squadrons', kinds: ['fleet'], who: 'Every player, on the map' });
  mixed({ id: 'res', rule: '18.8', title: 'Resources and trade', when: `when every player has finished step ${S.length}`, kinds: ['naval', 'caravan_send', 'caravan', 'trade'],
    who: 'CASTLE rolls everything; a player chooses only with a fortress in the zone, two caravans needing the same port, or 9+ on a blocked caravan',
    extra: () => kit.pilotBox + (isMod && !r.auto_res && players.includes('france')
      ? `<div class="text-xs" style="margin-top:.3rem">France, North Sea trade improvements (counted after the Treaty of Étaples; a correction by hand, moderator only): <input type="number" min="0" max="4" value="${r.ns_improvements || 0}" id="tm-ns-impr" style="width:3.2rem"> <button class="btn-ghost btn-sm" id="tm-ns-save">Save</button></div>`
      : me === 'france' && players.includes('france') ? `<div class="text-xs" style="margin-top:.3rem">France, North Sea trade improvements: <strong>${r.ns_improvements || 0}</strong> of 4 (bought with 2 CP in your impulse, in the action menu).</div>` : '') });
  auto({ id: 'reveal', rule: '18.8', title: 'Reveal what arrived', when: 'as each resource arrives', desc: 'VP onto the player card, a card draw as a +1 Card marker, units to a controlled home space (key, fortified, strategic, unfortified); CP stay in the hand for next turn.' });
  auto({ id: 'alliances', rule: '18.9, 18.10', title: 'End of alliances; diplomacy reset', desc: 'Alliances between major powers end; piracy and Admin markers come off; the minor powers resolved this turn are reset.' });
  if (turn >= 3) S.push({ id: 'weddings', type: 'info', rule: '19', title: 'Royal weddings (Marriage phase)', who: 'The players concerned, Weddings tab', body: () => '<span class="text-xs">Resolve the weddings in the Weddings tab. As the phase ends CASTLE rolls the weddings left, checks whether France is isolated and rolls the deaths of the children and suitors.</span>' });
  if (nasAsked) you({ id: 'nasrid', rule: '22.1', title: 'Nasrid surrender: Spain decides', who: 'Spain',
    state: (p) => p !== 'spain' ? 'na' : nasDone ? 'done' : 'todo',
    body: () => `<span class="text-xs">Spain holds Granada and one other Nasrid key: compel the surrender now (with a Morisco Uprising at once), or let them hold out.${nasDone ? ` Spain's answer: <strong>${gv.tm_nasrid_choice.compel ? 'compel the surrender' : 'let them hold out'}</strong>.` : ''}</span>
      ${(isMod || me === 'spain') ? `<div style="margin-top:.25rem;display:flex;gap:.4rem;flex-wrap:wrap"><button class="btn-primary btn-sm" data-nas="1" ${nasDone && gv.tm_nasrid_choice.compel ? 'disabled' : ''}>Yes, compel the surrender</button><button class="btn-secondary btn-sm" data-nas="0" ${nasDone && !gv.tm_nasrid_choice.compel ? 'disabled' : ''}>No, let them hold out</button></div>` : ''}` });
  auto({ id: 'victory', rule: '22', title: 'Victory Determination', desc: 'Surrenders of Catalonia, the Beltranejos and the Nasrids; VP for Barcelona, Lord of Italy, Roussillon, Reconquest and Nasrid Resistance; the VP record and the victory check; TM-025 Boabdil.' });
  // state of every player-step for each player
  S.forEach(s => { if (s.type === 'you') s.st = Object.fromEntries(players.map(p => [p, s.state ? s.state(p) : itemState(s.kinds)(p)])); });
  const youSteps = S.filter(s => s.type === 'you');
  // 18.1 first: while the Algiers Regency's CP are played, everybody waits at that step
  const algiers = youSteps.find(s => s.id === 'forced' && s.st.muslim === 'todo');
  const nowOf = (p) => algiers || youSteps.find(s => s.st[p] === 'todo' || s.st[p] === 'held');
  const ready = !forcedPending && youSteps.every(s => players.every(p => !['todo', 'wait', 'held'].includes(s.st[p])));
  S.push({ id: 'end', type: 'end', title: 'End Turn', who: 'Any player or the moderator' });
  auto({ id: 'next', when: 'when the next turn starts', rule: '8', title: 'Card Draw of the next turn', desc: 'The Aragonese and French extra-card rolls and the deal, fortress markers back to two, the Mesta marker, new leaders, the spent resources mixed back into their pools, settlements and caravans refilled (Tlemcen from Turn 4), and a CP resource for each leader still in a dungeon (8.4).' });
  S.forEach((s, k) => { s.n = k + 1; });
  // ── What the panel shows (25 Dec 2026): the step under way open, what is asked of the reader
  // first; the steps done, one line each with what came of them; the steps to come, dimmed.
  // Every player goes through the steps at their own pace: "under way" is the reader's own step,
  // or, with nothing left for them, the first one that waits for somebody (the moderator: every
  // step where a player is now).
  const playing = !isMod && !!me && players.includes(me);
  const myNow = playing ? nowOf(me) : null;
  const over = (s) => s.type === 'you' && players.every(p => s.st[p] === 'done' || s.st[p] === 'na');
  const step = (id) => S.find(s => s.id === id);
  const isOver = (s) => {
    if (s.type === 'you') return over(s) && !(s.id === 'forced' && forcedPending);
    if (s.id === 'orders') return !evOpen;                                     // when the last player passed, the required events answered
    if (s.id === 'morisco') return over(step('home')) && (!step('repl') || over(step('repl')));
    if (s.id === 'reveal') return over(step('res'));
    return false;                                                              // at End Turn, or after it
  };
  const endStep = step('end');
  const first = youSteps.find(s => !isOver(s));
  const nowSteps = isMod && !ready ? S.filter(s => players.some(p => nowOf(p) === s)) : [];
  if (!nowSteps.length) nowSteps.push(ready ? endStep : myNow || first || endStep);
  // the weddings have no state of their own: they are to be seen to when their moment comes
  const wed = step('weddings');
  if (wed && (nowSteps[0].n > wed.n) && !nowSteps.includes(wed)) nowSteps.unshift(wed);
  const cur = nowSteps.find(s => s !== wed) || endStep;
  // Where a step goes: a player's own steps behind them are done, though others are still at them
  const place = (s) => nowSteps.includes(s) ? 'now' : isOver(s) || (playing && s.type === 'you' && s.n < cur.n && s.st[me] !== 'todo' && s.st[me] !== 'wait') ? 'done' : 'next';
  const list = (ps) => ps.map(P).join(', ');
  const awaited = (s) => (s.st ? players.filter(p => s.st[p] === 'todo') : []);
  const rowsFor = (s, locked) => {
    let xs = indexed.filter(([it]) => (s.kinds || []).includes(it.kind));
    if (!isMod) xs = xs.filter(([it]) => it.player === me || it.actor === me);
    // what the reader has to do goes first
    const asked = ([it]) => (!it.done && it.actor && (isMod || it.actor === me) ? 0 : 1);
    xs = xs.map((x, k) => [x, k]).sort((x, y) => asked(x[0]) - asked(y[0]) || x[1] - y[1]).map(x => x[0]);
    return xs.map(([it, i]) => kit.row(it, i, locked && !isMod, isMod)).join('');
  };
  const bodyOf = (s, locked) => (s.body ? s.body() : rowsFor(s, locked)) + (s.extra ? s.extra() : '');
  // what came of a step, for its line
  const resultOf = (it) => {
    const d = it.done || {}, m = d.home || d.fleet;
    if (m) {
      const n = (m.moves || m.fleets || []).length + (m.naos || []).length + (m.escorts || []).length, gone = (m.eliminated || []).length;
      return [n && (n === 1 ? '1 group moved' : `${n} groups moved`), gone && `${gone} eliminated`].filter(Boolean).join(', ') || 'nothing to move';
    }
    return d.confirmed && kit.MANUAL[it.kind] ? 'done' : _tmResSummary(d, r.names);
  };
  const result = (s) => {
    if (s.type === 'auto') return 'done by CASTLE';
    const xs = indexed.filter(([it]) => (s.kinds || []).includes(it.kind) && it.done && (isMod || it.player === me));
    if (xs.length) return xs.map(([it]) => `${isMod ? `${P(it.player)}: ` : ''}${resultOf(it)}`).join(' · ');
    if (playing && s.st && s.st[me] === 'na' && players.some(p => s.st[p] !== 'na')) return 'nothing for you';
    return s.autoStep ? 'done by CASTLE' : 'done';
  };
  const num = (s) => `<div class="tmw-n">${s.n}</div>`;
  // a step opened or folded by hand stays so while the panel is drawn again
  const lineOf = (s, cls, mark, right, body) => {
    const k = `${game.id}:${turn}:${s.id}:${cls}`;
    const head = `<div class="tmw-mark" aria-hidden="true">${mark}</div>${num(s)}<div class="tmw-t">${esc(s.title)}</div>${right ? `<div class="tmw-r">${right}</div>` : ''}`;
    if (!body) return `<div class="tmw-line ${cls}">${head}</div>`;
    const open = _tmwOpen.has(k) ? _tmwOpen.get(k) : /id="tm-pilot-for"|data-ahead/.test(body);      // a choice still to be made stays in sight
    return `<details class="tmw-line ${cls}" data-tmw="${esc(k)}"${open ? ' open' : ''}><summary>${head}</summary><div class="tmw-b">${body}</div></details>`;
  };
  const doneLine = (s) => {
    const still = awaited(s);
    return lineOf(s, 'is-done', '✓', `${result(s)}${still.length ? ` <span class="tmw-still" title="${esc(list(still))}: still at this step">⏳ ${list(still)}</span>` : ''}`,
      s.type === 'auto' ? (s.desc ? `<div class="text-xs">${esc(s.desc)}</div>` : '') : bodyOf(s, false));
  };
  const nextLine = (s) => {
    const mine = playing && s.st ? s.st[me] : null;
    const right = s.type === 'auto' || s.autoStep ? '⚙️ CASTLE' : s.type === 'end' ? '' : mine === 'na' ? 'nothing for you' : mine === 'todo' ? 'your turn later' : '';
    const body = s.type === 'auto' ? `<div class="text-xs">${esc(s.desc || '')} <span class="text-muted">(${esc(s.when)})</span></div>`
      : s.type === 'end' || s.type === 'info' ? '' : isMod ? bodyOf(s, false) || (s.who ? `<div class="text-xs">${esc(s.who)}</div>` : '')
        : `${s.who ? `<div class="text-xs">${esc(s.who)}.</div>` : ''}${s.id === 'repl' && mine === 'todo' ? '<div class="tm-repl" data-ahead="1"></div>' : ''}${s.extra && !r.auto_res ? s.extra() : ''}`;
    return lineOf(s, 'is-next', '', right, body);
  };
  const nowCard = (s) => {
    const rule = s.rule ? `<div class="tmw-rule">${esc(s.rule)}</div>` : '';
    const head = `<div class="tmw-now-h">${num(s)}<div class="tmw-t">${esc(s.title)}</div>${rule}</div>`;
    if (s.type === 'info') return `<section class="tmw-now is-info">${head}<div class="tmw-b">${s.body()}</div></section>`;
    if (s.type === 'end') {
      return `<section class="tmw-now is-mine">${head}
        <div class="tmw-ask"><strong>Every player has done their part.</strong></div>
        <div class="tmw-b"><div class="text-sm">End Turn runs the automatic steps (⚙️) and starts the next turn. Any player or the moderator may press it.</div>
        ${isObserver ? '' : '<button class="btn-primary btn-sm tmw-end" id="tm-winter-end">End Turn →</button>'}
        <details class="tmw-after"><summary>After End Turn, read the journal</summary><ul>
          <li>A new leader, or one back from the Plague, went to the key of its power with most units: move it to another controlled home key if you prefer.</li>
          <li>After a Nasrid surrender, the Muslim player confirms the evacuation on the Power Boards tab.</li></ul></details></div></section>`;
    }
    const todo = awaited(s), others = todo.filter(p => p !== me);
    const asked = playing && s.st[me] === 'todo';
    const ask = asked ? `<strong>${s.autoStep ? 'Your choice now' : 'Your turn'}</strong>${others.length ? `<div class="tmw-with">Also here: ${list(others)}</div>` : ''}`
      : isMod ? (todo.length ? `Waiting for <strong>${list(todo)}</strong>` : 'CASTLE does it as soon as the steps above are done')
      : playing && s.st[me] === 'held' ? `<strong>Nothing to do for now.</strong> ${others.length ? `Waiting for ${list(others)}.` : 'CASTLE goes on by itself.'}`
      : `<strong>${playing && s.st[me] === 'done' ? 'You have done this step.' : playing && s.st[me] === 'wait' ? 'Your part is done.' : 'Nothing for you in this step.'}</strong> ${others.length ? `Waiting for ${list(others)}.` : 'CASTLE does it as soon as the steps above are done.'}`;
    const note = isMod && (s.kinds || []).length === 1 && kit.MANUAL[s.kinds[0]] ? `<div class="text-xs">${kit.MANUAL[s.kinds[0]][0]}</div>` : '';
    const body = bodyOf(s, false);
    return `<section class="tmw-now${asked || (isMod && todo.length) ? ' is-mine' : ''}">${head}<div class="tmw-ask">${ask}</div>${note || body ? `<div class="tmw-b">${note}${body}</div>` : ''}</section>`;
  };
  // where each player is, in one row
  const where = players.map(p => {
    const s = nowOf(p);
    return `<div class="tmw-who${s ? '' : ' is-done'}${p === me ? ' is-me' : ''}" title="${P(p)}: ${s ? `step ${s.n}, ${esc(s.title)}` : 'done'}"><span>${P(p)}</span> <span>${s ? `step ${s.n}` : '✓'}</span></div>`;
  }).join('');
  const done = S.filter(s => place(s) === 'done'), next = S.filter(s => place(s) === 'next');
  // the steps of End Turn are CASTLE's own: one line for all of them, that opens
  const atEnd = next.filter(s => s.type === 'auto' && ['loans', 'alliances', 'victory', 'next'].includes(s.id));
  const toCome = next.filter(s => !atEnd.includes(s));
  const endKey = `${game.id}:${turn}:at-end`;
  box.innerHTML = `<div class="section-title" style="border-color:var(--accent)">❄️ Winter, Turn ${turn}${last ? ' (last turn)' : ''}${playing ? ` · ${P(me)}` : ''}</div>
    <div class="tmw-where" aria-label="Where each player is">${where}</div>
    <p class="error-msg tm-res-err"></p>
    ${done.length ? `<div class="tmw-list">${done.map(doneLine).join('')}</div>` : ''}
    ${nowSteps.map(nowCard).join('')}
    ${toCome.length || atEnd.length ? `<div class="tmw-h">Still to come</div><div class="tmw-list">${toCome.map(nextLine).join('')}
      ${atEnd.length ? `<details class="tmw-line is-next" data-tmw="${endKey}"${_tmwOpen.get(endKey) ? ' open' : ''}><summary><div class="tmw-mark" aria-hidden="true">⚙️</div><div class="tmw-t">What CASTLE does at End Turn</div><div class="tmw-r">${atEnd.length} steps</div></summary>
        <div class="tmw-b"><ol>${atEnd.map(s => `<li value="${s.n}"><strong>${esc(s.title)}</strong>${s.desc ? `<div>${esc(s.desc)}</div>` : ''}</li>`).join('')}</ol></div></details>` : ''}</div>
      <div class="tmw-foot">⚙️ CASTLE does it by itself: do <u>not</u> do it by hand.</div>` : ''}`;
  box.querySelectorAll('details[data-tmw] > summary').forEach(x => x.addEventListener('click', () => { _tmwOpen.set(x.parentNode.dataset.tmw, !x.parentNode.open); }));
  kit.wire(box);
  const replBox = box.querySelector('.tm-repl');
  if (replBox) _tmRenderReplacements(replBox, game, !!replBox.dataset.ahead);
  box.querySelector('#tm-ns-save')?.addEventListener('click', async () => {
    try { await CastleAPI.tmNsImprovements(game.id, +box.querySelector('#tm-ns-impr').value || 0); await loadGameDetail(currentGameId); }
    catch (e) { box.querySelector('.tm-res-err').textContent = e.message; }
  });
  box.querySelectorAll('[data-nas]').forEach(b => b.addEventListener('click', async () => {
    try { await CastleAPI.tmNasridChoice(currentGameId, b.dataset.nas === '1'); await loadGameDetail(currentGameId); }
    catch (e) { box.querySelector('.tm-res-err').textContent = e.message; }
  }));
  box.querySelector('#tm-winter-end')?.addEventListener('click', async () => {
    if (!confirm('End the turn for everyone?')) return;
    try { await CastleAPI.advanceTurn(currentGameId, activeFaction); await loadGameDetail(currentGameId); }
    catch (e) { box.querySelector('.tm-res-err').textContent = e.message; }
  });
}

function _tmCtx(game) {
  return {
    api: CastleAPI,
    faction: () => activeFaction || null,
    readOnly: () => !!isObserver || !!CastleAPI.readOnly,
    // The moderator's seat only: a site admin has no moderator powers in a
    // game (he may be playing it). Acting for a power, the moderator sees what
    // that player sees (the moderator, 17 Dec 2026); his tools come back on his own seat.
    canEnable: () => !isObserver && activeFaction === 'moderator'
      && (game.players || []).some(p => p.user_id === currentUser?.id && p.faction === 'moderator'),
    log: (t) => CastleAPI.postMessage(currentGameId, t, activeFaction || null)
      .then(() => CastleAPI.getLog(currentGameId)).then(renderLog).catch(() => {}),
    notify: (t) => console.warn(t),
    reload: () => loadGameDetail(currentGameId),
    popes: () => TM_POPES,
    ruler: (f) => _effectiveRuler(currentGame || game, f),
    senlis: () => openSenlisModal(currentGame || game),
    spainExtend: () => openSpainExtendModal(currentGame || game),
    witchcraftConfig: async () => {
      const g = currentGame || game;
      let c;
      try { c = await CastleAPI.tmResponseConfig(g.id, activeFaction); } catch (e) { alert(e.message); return; }
      if (!c.holds) { alert('Witchcraft is not in your hand: its setting is offered while you hold it.'); return; }
      const names = {};
      (c.options || []).forEach(o => { names[o.id] = o.name; });
      _tmOpenResponseConfig(g, c, (nid) => nid === 'CP' ? 'any card played for its CP' : (names[nid] ? `${nid} ${names[nid]}` : nid));
    },
    lootContainer: (f, title) => promptLootContainer(currentGame || game, f, { title }),
    barcelona: () => openBarcelonaModal(currentGame || game, 'a'),
    barcelonaOpen: () => _tmBarcelonaOpen(currentGame || game),
    endImpulse: () => _tmEndImpulse(currentGame || game),
    toHand: () => _toHand(),
    onVp: (totals) => { _tmVp = totals; _tmPills(currentGame || game); },
    onTab: (name) => tmShellTab(name),
    confirmIrreversible: (what) => _confirmIrreversible(currentGame || game, what),
    spring: () => _tmSpringView,
  };
}
// A choice among a few buttons, in a small dialog: resolves with the value of the
// button pressed, or null (Cancel, Escape, a click outside).
function _choiceDialog({ title, html, options, cancel = true, ask = null }) {
  return new Promise((resolve) => {
    const back = document.createElement('div');
    back.className = 'castle-choice-back';
    back.style.cssText = 'position:fixed;inset:0;background:rgba(0,0,0,.35);z-index:1000;display:flex;align-items:center;justify-content:center';
    const box = document.createElement('div');
    box.className = 'panel';
    box.setAttribute('role', 'dialog');
    box.style.cssText = 'max-width:30rem;width:calc(100% - 2rem);padding:1rem;background:var(--bg, #fff)';
    box.innerHTML = `<div class="section-title" style="margin-bottom:.5rem">${esc(title)}</div>
      <div class="text-sm" style="margin-bottom:.8rem">${html || ''}</div>
      <div class="flex gap-sm" style="flex-wrap:wrap;justify-content:flex-end">
        ${options.map((o, k) => `<button class="${o.primary ? 'btn-primary' : 'btn-secondary'} btn-sm" data-k="${k}" ${o.title ? `title="${esc(o.title)}"` : ''}>${esc(o.label)}</button>`).join('')}
        ${cancel ? '<button class="btn-ghost btn-sm" data-k="-1">Cancel</button>' : ''}
      </div>`;
    if (ask) back.dataset.ask = ask;
    back.appendChild(box);
    const done = (v) => { document.removeEventListener('keydown', onKey); back.remove(); resolve(v); };
    const onKey = (e) => { if (e.key === 'Escape') done(null); };
    document.addEventListener('keydown', onKey);
    back.addEventListener('click', (e) => { if (e.target === back) done(null); });
    box.querySelectorAll('button[data-k]').forEach(b => b.addEventListener('click', () => {
      const k = +b.dataset.k; done(k < 0 ? null : options[k].value);
    }));
    document.body.appendChild(back);
    (ask && box.querySelector('.btn-primary') || box.querySelector('button'))?.focus();
  });
}

// The masthead's powers (tm-shell.js): VP from the map (tm-map.js computes them), who acts
// from the top bar.
let _tmVp = null, _tmWho = [];
function _tmPills(game) {
  if (!game || !['tm', 'ie'].includes(game.game_type_code)) return;
  // IE (22 Dec 2026): the same masthead; its VP from the VP track, who acts from the sequence
  const ie = game.game_type_code === 'ie';
  renderTmPills(game, { who: _tmWho, vp: ie ? ieVp(game) : _tmVp, me: activeFaction,
    onVp: (f) => (ie ? ieShowDisplay(f) : tmShowBoard('vp', f)) });
  renderTmDice(game, CastleAPI);          // the last roll, as dice (22 Dec 2026)
}

// Before spending CP on what cannot be undone (a move, a Nao drawn at random): one more
// click, against the misclicks (the owner, 21 Dec 2026). The focus rests on Cancel, so
// Enter does not confirm by accident. "Don't ask again" holds for this game, in this browser.
async function _confirmIrreversible(game, what) {
  const key = `castle-noask-${game && game.id}`;
  try { if (localStorage.getItem(key)) return true; } catch (_) { /* private mode: ask */ }
  return new Promise((resolve) => {
    const back = document.createElement('div');
    back.className = 'castle-choice-back';
    back.style.cssText = 'position:fixed;inset:0;background:rgba(0,0,0,.35);z-index:1000;display:flex;align-items:center;justify-content:center';
    back.innerHTML = `<div class="panel castle-irrev" role="dialog" aria-modal="true" style="max-width:28rem;width:calc(100% - 2rem);padding:1rem;background:var(--bg, #fff)">
      <div class="section-title" style="margin-bottom:.4rem">This cannot be undone</div>
      <div class="text-sm" style="margin-bottom:.4rem"><strong>${esc(what)}</strong></div>
      <div class="text-xs text-muted" style="margin-bottom:.7rem">It spends CP of your impulse, and only the moderator can put it back.</div>
      <label class="text-xs" style="display:flex;gap:.35rem;align-items:center;margin-bottom:.7rem"><input type="checkbox" data-noask> Don't ask me again in this game</label>
      <div class="flex gap-sm" style="justify-content:flex-end">
        <button class="btn-ghost btn-sm" data-no>Cancel</button>
        <button class="btn-primary btn-sm" data-yes>Confirm</button>
      </div></div>`;
    const done = (v) => {
      if (v && back.querySelector('[data-noask]').checked) { try { localStorage.setItem(key, '1'); } catch (_) { /* private mode */ } }
      document.removeEventListener('keydown', onKey); back.remove(); resolve(v);
    };
    const onKey = (e) => { if (e.key === 'Escape') done(false); };
    document.addEventListener('keydown', onKey);
    back.addEventListener('click', (e) => { if (e.target === back) done(false); });
    back.querySelector('[data-no]').addEventListener('click', () => done(false));
    back.querySelector('[data-yes]').addEventListener('click', () => done(true));
    document.body.appendChild(back);
    back.querySelector('[data-no]').focus();
  });
}

const _TM_WHO = { muslim: 'the Muslim player', portugal: 'Portugal', spain: 'Spain', france: 'France', moderator: 'the moderator' };

// While the others finish the Action Phase, a player who has passed may already say where his new
// units of the Winter go (18.6): beside the map, where what is asked now is
const _tmPassed = (game) => !!(game.players || []).find(p => p.faction === activeFaction)?.passed_current_turn;
function _tmWinterAhead(game, w) {
  const id = 'tm-winter-ahead', old = document.getElementById(id);
  const on = !isObserver && w.winter_ahead && w.phase === 'Action Phase' && _tmPassed(game) && nowHost();
  if (!on) { old?.remove(); return; }
  const box = old || document.createElement('div');
  box.id = id; box.className = 'panel';
  if (!old) {
    box.innerHTML = '<div class="section-title" style="border-color:var(--accent)">❄️ While you wait: your new units of the Winter (18.6)</div><div class="tm-repl" data-ahead="1"></div>';
    nowHost().appendChild(box);
  }
  _tmRenderReplacements(box.querySelector('.tm-repl'), game, true);
}

// TM, the top of the page: whom the table waits for, and for what (the table's request, 14 Dec 2026).
// Nobody can pass before the Action Phase (the server refuses it): the button says so instead of offering it
let _tmPhase = { game: null, phase: null };
function _tmPassButton() {
  const btn = qs('#pass-btn');
  if (!btn || !currentGame || currentGame.game_type_code !== 'tm') return;
  const early = _tmPhase.game === currentGame.id && ['Diplomacy', 'Headlines', 'Spring'].includes(_tmPhase.phase);
  if (early) { btn.disabled = true; btn.title = 'Passing begins with the Action Phase (11.0)'; btn.dataset.early = '1'; }
  else if (btn.dataset.early) { btn.disabled = false; btn.title = ''; delete btn.dataset.early; }
}
async function _tmRenderWaiting(game) {
  const bar = qs('#tm-waiting-bar');
  if (!bar) return;
  if (game && (game.game_variables || {}).castle_end_pending) {      // ended, it waits for its moderator (_renderEndPending): nobody's move
    bar.hidden = true; _tmWho = []; _tmPills(game); _yourTurnCueOff(); return;
  }
  if (game && game.game_type_code === 'ie') return _ieRenderWaiting(game, bar);
  if (!game || game.game_type_code !== 'tm' || game.status !== 'active') { bar.hidden = true; _yourTurnCueOff(); return; }
  let w = null;
  try { w = await CastleAPI.tmWaiting(game.id, activeFaction); } catch (_) { w = null; }
  if (game.id !== currentGameId) return;
  _tmPhase = { game: game.id, phase: w && w.phase };
  _tmPassButton();
  if (!w || !w.phase) { bar.hidden = true; _yourTurnCueOff(); return; }
  const who = w.who || [];
  if (String(who) !== String(_tmWho)) { _tmWho = who.slice(); _tmPills(game); }
  const mine = who.includes(activeFaction) || (who.includes('moderator') && _tmCtx(game).canEnable());
  const names = who.map(f => _TM_WHO[f] || f);
  const list = names.length > 1 ? `${names.slice(0, -1).join(', ')} and ${names.slice(-1)}` : (names[0] || '');
  bar.hidden = false;
  bar.classList.toggle('tm-waiting-mine', mine);
  // a pass decided ahead (only its player sees it): made when their impulse comes, cancellable until then
  const plan = w.my_pass_plan ? `<span class="tm-pass-plan"> · 🕒 Planned, only you see it: you pass ${w.my_pass_plan === 'good' ? 'for the rest of the phase from your next impulse' : 'your next impulse'}
    <button type="button" class="btn-ghost btn-sm" data-cancel-plan>Cancel</button></span>` : '';
  // and what else was decided ahead (castle/tm_plans.py)
  const said = { war: (p) => p.none ? 'no declaration of war' : 'your declarations of war', naval: (p) => p.none ? 'no naval escort' : 'your naval escort',
    troops: (p) => p.none ? 'no deployment this Spring' : 'your Spring deployment', winter: () => 'your new units of the Winter' };
  const plans = Object.entries(w.my_plans || {}).filter(([k, p]) => said[k] && p.dropped == null).map(([k, p]) =>
    `<span class="tm-pass-plan"> · 🕒 Decided ahead, only you see it: <span>${said[k](p)}</span> <button type="button" class="btn-ghost btn-sm" data-plan-cancel="${k}">Cancel</button></span>`).join('');
  bar.innerHTML = `<strong>${esc(w.phase)}</strong> · ${mine ? '<strong>⏳ Your move:</strong> ' : (list ? `⏳ Waiting for <strong>${esc(list)}</strong>: ` : '⏳ Waiting for ')}${esc(w.what || '')}${plan}${plans}`;
  _tmPlanWire(bar, game, (e) => showErr('hand-error', e.message));
  // not his turn, and what will be asked of him may be settled already: its panel is one press away
  const early = mine || isObserver ? [] : [...(w.may_plan || []), ...(w.winter_ahead && !((w.my_plans || {}).winter) && _tmPassed(game) ? ['winter'] : [])];
  if (early.length) {
    const offer = { war: 'Declare no war (or war) now', naval: 'Decide your Spring now', troops: 'Decide your Spring now', winter: 'Place your new units now' }[early[0]];
    bar.insertAdjacentHTML('beforeend', ` <button type="button" class="btn-secondary btn-sm" data-plan-go title="${esc(_TM_PLAN_WHY)}">🕒 ${offer}</button>`);
    bar.querySelector('[data-plan-go]').addEventListener('click', () => {
      const x = document.getElementById({ war: 'tm-dipl-section', winter: 'tm-winter-ahead' }[early[0]] || 'tm-spring-section');
      if (!x) return;
      shellShow(x); tmScrollTo(x); x.classList.add('tm-flash'); setTimeout(() => x.classList.remove('tm-flash'), 2200);
    });
  }
  _tmWinterAhead(game, w);
  _yourTurnCue(game, mine);
  shellMine(mine);
  // the panel that asks is beside the map (tm-shell.js #tm-now), or its sheet on a phone
  const panel = { Event: 'tm-event', Battle: 'tm-engage' }[w.phase];
  // the other phases' panels, below the map or in the page's foot (no pop-up: they stay in sight)
  const askKey = `castle-tm-ask-${game.id}-${game.current_turn || 0}-${activeFaction}-${w.phase}-${w.what || ''}`;
  // the pop-up of a question answered meanwhile (in another page, or by the moderator) goes away
  document.querySelectorAll('.castle-choice-back[data-ask]').forEach(x => { if (!mine || x.dataset.ask !== askKey) x.querySelector('[data-k="0"]')?.click(); });
  const below = !panel && ({ Winter: ['tm-winter-panel'], Headlines: ['tm-esp-section', 'headlines-section'],
    Diplomacy: ['diplomacy-section', 'tm-dipl-section'], Spring: ['tm-spring-section'], Retreat: ['tm-sieges-box'] }[w.phase] || []);
  if (mine && below && below.length) {
    _tmAskFirst(askKey, () => { const x = below.map(id => document.getElementById(id)).find(e => e && !e.hidden && e.childElementCount); if (x) shellShow(x); });
    bar.insertAdjacentHTML('beforeend', ' <button type="button" class="btn-primary btn-sm tm-only-narrow" data-goto>Show me</button>');
    bar.querySelector('[data-goto]').addEventListener('click', () => {
      const x = below.map(id => document.getElementById(id)).find(e => e && !e.hidden && e.offsetParent && e.childElementCount);
      if (!x) return;
      tmScrollTo(x); x.classList.add('tm-flash'); setTimeout(() => x.classList.remove('tm-flash'), 2200);
    });
  }
  if (mine && panel) {
    bar.insertAdjacentHTML('beforeend', ' <button type="button" class="btn-primary btn-sm tm-only-narrow" data-goto>Show me</button>');
    bar.querySelector('[data-goto]').addEventListener('click', () => tmGoTo(panel));
    // the question comes to the front once (the table, 14 Dec 2026: the form above the map went unseen;
    // beside the map since 25 Dec, no pop-up covers it: its panel is flashed, or opened on a phone)
    _tmAskFirst(askKey, () => tmGoTo(panel));
  }
  // my impulse: what is left of it, and its buttons, always in sight (the owner, 21 Dec 2026)
  if (w.phase === 'Action Phase' && who.includes(activeFaction)) await _tmImpulseStrip(game, bar);
  if (game.id !== currentGameId) return;
  if (w.gate && _tmCtx(game).canEnable() && !['muslim', 'portugal', 'spain', 'france'].includes(activeFaction)) {
    bar.insertAdjacentHTML('beforeend', ` <button type="button" class="btn-ghost btn-sm" data-gate-close title="The moderator ends the moment for everyone">${/last action/.test(w.what || '') ? 'Let it go on' : 'Let it begin'}</button>`);
    bar.querySelector('[data-gate-close]').addEventListener('click', async () => {
      try { await CastleAPI.tmImpulseGate(game.id, { action: 'close' }); } catch (err) { showErr('hand-error', err.message); }
      await loadGameDetail(game.id);
    });
  }
  bar.querySelector('[data-cancel-plan]')?.addEventListener('click', async () => {
    try { await CastleAPI.tmCancelPassPlan(game.id, activeFaction); } catch (err) { showErr('hand-error', err.message); }
    await loadGameDetail(game.id);
  });
  _nextTableHint(game);
}

// To the hand: at the foot of the page on a wide screen, its own sheet on a phone; unfolded and flashed.
function _toHand() {
  if (!shellOn()) { qs('#hand-section')?.scrollIntoView({ behavior: 'smooth', block: 'start' }); return; }
  if (shellNarrow()) { shellSheet('hand'); return; }
  if (document.body.classList.contains('tm-hand-folded')) qs('.tm-hand-fold')?.click();
  const d = qs('#hand-section .tm-dock') || qs('#hand-section');
  if (!d) return;
  d.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
  d.classList.add('tm-flash'); setTimeout(() => d.classList.remove('tm-flash'), 2200);
}
// Once for each thing asked (a reload does not ask again): bring its panel to the front.
function _tmAskFirst(key, show) {
  let seen = false;
  try { seen = !!sessionStorage.getItem(key); sessionStorage.setItem(key, '1'); } catch (_) { /* private mode */ }
  if (!seen && !shellPicked()) requestAnimationFrame(show);
}

// IE, the same top bar from its sequence of play (ie-shell.js); without the sequence it stays
// hidden and the masthead shows nobody acting.
async function _ieRenderWaiting(game, bar) {
  const who = await renderIeWaiting(bar, game, {
    api: CastleAPI, faction: activeFaction, isModerator: () => _tmCtx(game).canEnable(),
    current: () => game.id === currentGameId, cue: (mine) => _yourTurnCue(game, mine), cueOff: _yourTurnCueOff,
    choice: _choiceDialog, toast, reload: () => loadGameDetail(game.id),
  });
  if (game.id === currentGameId) shellMine(!!who && who.includes(activeFaction));
  if (game.id !== currentGameId || !who) return;       // null: a newer render took over
  if (String(who) !== String(_tmWho)) { _tmWho = who.slice(); _tmPills(game); }
  _nextTableHint(game);
}

// IE: the printed card on hover (img/ie-cards; its text when there is no picture), as TM's
installIeCardHover(CastleAPI, () => currentGame?.game_type_code === 'ie');

// TM, my impulse in the top bar: the CP still to spend, the way to the actions, the card
// that may still be taken back (games/tm/undo.py card_takeback) and the end of the impulse.
// Before a card is played: the way to the hand.
async function _tmImpulseStrip(game, bar) {
  let m = null;
  try { m = await CastleAPI.tmActions(game.id, activeFaction); } catch (_) { return; }
  if (game.id !== currentGameId || !m) return;
  const b = m.budget || { total: 0, left: 0 };      // no budget yet: no card played in this impulse
  const strip = document.createElement('span');
  strip.className = 'tm-imp-strip';
  // an impulse open with no CP (an event that gives none): it is there to be ended, not a card to play
  const st = (game.game_variables || {}).tm_impulse || {};
  const last = st.turn === (game.current_turn || 1) ? (st.log || []).filter(tmLiveImpulse).slice(-1)[0] : null;
  const open = !!(last && last.player === activeFaction && !last.done && ['ops', 'event', 'anticipation', 'granted'].includes(last.kind));
  if (!b.total && !open) {
    strip.innerHTML = ' <button type="button" class="btn-primary btn-sm" data-hand>Play a card ↓</button>';
    strip.querySelector('[data-hand]').addEventListener('click', _toHand);
  } else {
    // the panel beside the map has the CP and the buttons; on a phone, where it may be shut, the end stays here
    strip.innerHTML = ' <button type="button" class="btn-ghost btn-sm tm-only-narrow" data-end>End impulse</button>';
    strip.querySelector('[data-end]').addEventListener('click', () => _tmEndImpulse(game));
  }
  bar.querySelectorAll('.tm-imp-strip').forEach(x => x.remove());        // two renders at once: one strip
  bar.appendChild(strip);
}

// Your move: the tab's title and icon say so, and a notification when the tab is hidden
// (the owner, 21 Dec 2026: no sound for now). Nothing changes when it is not your move.
const _cue = { title: null, mine: false, icon: null };
function _faviconLink() {
  let l = document.querySelector('link[rel~="icon"]');
  if (!l) { l = document.createElement('link'); l.rel = 'icon'; document.head.appendChild(l); }
  if (_cue.icon === null) _cue.icon = l.href || '';
  return l;
}
function _dotIcon() {
  const c = document.createElement('canvas'); c.width = c.height = 32;
  const x = c.getContext('2d');
  x.fillStyle = '#7a1f1f'; x.fillRect(4, 10, 24, 18); x.fillRect(4, 4, 6, 8); x.fillRect(13, 4, 6, 8); x.fillRect(22, 4, 6, 8);
  x.fillStyle = '#2e9d4a'; x.beginPath(); x.arc(24, 24, 7, 0, Math.PI * 2); x.fill();
  x.strokeStyle = '#fff'; x.lineWidth = 2; x.stroke();
  return c.toDataURL('image/png');
}
function _yourTurnCue(game, mine) {
  const name = (game && game.name) || 'CASTLE';
  if (_cue.title === null) _cue.title = document.title;
  const link = _faviconLink();
  if (mine) {
    document.title = `● Your move · ${name}`;
    link.href = _dotIcon();
    if (!_cue.mine && document.hidden && 'Notification' in window && Notification.permission === 'granted') {
      try { new Notification('CASTLE: your move', { body: name, tag: `castle-${game.id}` }); } catch (_) { /* some phones only notify from a service worker */ }
    }
  } else if (_cue.mine) {
    document.title = _cue.title;
    link.href = _cue.icon || '';
  }
  _cue.mine = mine;
  _notifyOffer(mine);
}
function _yourTurnCueOff() {
  if (!_cue.mine) return;
  _cue.mine = false;
  if (_cue.title !== null) document.title = _cue.title;
  _faviconLink().href = _cue.icon || '';
}
// "Notify me": asked once, from a click, as the browsers require
function _notifyOffer(mine) {
  const bar = qs('#tm-waiting-bar');
  if (!bar || !('Notification' in window) || Notification.permission !== 'default') return;
  try { if (localStorage.getItem('castle-notify-asked')) return; } catch (_) { return; }
  if (mine) return;      // offered while you wait, not while you play
  bar.insertAdjacentHTML('beforeend', ' <button type="button" class="btn-ghost btn-sm" data-notify title="A notification when it is your move and this tab is in the background">🔔 Notify me</button>');
  bar.querySelector('[data-notify]').addEventListener('click', async (ev) => {
    try { localStorage.setItem('castle-notify-asked', '1'); } catch (_) { /* private mode */ }
    ev.currentTarget.remove();
    try { await Notification.requestPermission(); } catch (_) { /* refused */ }
  });
}

// The game has ended and waits for its moderator (docs/CASTLE_DESHACER_DISENO.md, 6;
// castle/game_end.py): everyone sees why; the players cannot change the game (the
// chat stays open); the moderator confirms the end (final: the dice seed and what the
// end reveals are revealed) or undoes the decision that ended it from the journal.
const _END_WHY = {
  tm_victory: 'a victory in the Victory Determination Phase (22.4)',
  tm_automatic_victory: 'an Automatic Military Victory (22.2)',
  great_war_ended: 'the end of the Great War',
  max_turns_reached: 'the end of the last turn',
  great_war_won: 'the end of the Great War',
};
function _renderEndPending(game) {
  const bar = document.getElementById('end-pending-bar');
  if (!bar) return;
  const p = (game?.game_variables || {}).castle_end_pending;
  if (!p || game.status !== 'active') { bar.hidden = true; bar.innerHTML = ''; return; }
  const mod = _amGameModerator();
  bar.hidden = false;
  bar.innerHTML = `<div><strong>🏁 The game has ended</strong>, by ${esc(_END_WHY[p.why] || p.why || 'its rules')}${p.turn ? ` (Turn ${esc(String(p.turn))})` : ''}.
    ${mod ? 'Check it, then confirm the end: it is final, and the dice seed and what the end reveals are made public. If it came from a mistake, undo the decision that ended it from the journal (↶ Undo to here) instead.'
          : 'It waits for the moderator to confirm it. Until then the game cannot be changed; the chat stays open.'}</div>
    ${mod ? '<button class="btn-primary btn-sm" id="end-confirm-btn">Confirm the end</button>' : ''}`;
  bar.querySelector('#end-confirm-btn')?.addEventListener('click', async (ev) => {
    if (!confirm('Confirm the end of the game? This is final: nothing can be undone afterwards, and the dice seed and everything the end reveals become public.')) return;
    ev.target.disabled = true;
    try { await CastleAPI.confirmEnd(game.id); await loadGameDetail(currentGameId); }
    catch (e) { alert(e.message); ev.target.disabled = false; }
  });
}

// The moderator's clocks (castle/waits.py; the owner, 21 Dec 2026): how long the table
// has waited for each player in all, the last wait that ended, and whom it waits for
// now. Only the game's moderator sees them. The running ones tick every second.
function _fmtDur(s) {
  s = Math.max(0, Math.round(s));
  const d = Math.floor(s / 86400), h = Math.floor(s % 86400 / 3600), m = Math.floor(s % 3600 / 60), x = s % 60;
  return d ? `${d}d ${h}h ${m}m` : h ? `${h}h ${String(m).padStart(2, '0')}m` : m ? `${m}m ${String(x).padStart(2, '0')}s` : `${x}s`;
}
let _clockTick = null;
async function _renderClocks(game) {
  const box = document.getElementById('mod-clocks');
  if (!box) return;
  // TM, and IE with the sequence of play (before it nobody is waited for: games/ie/sequence_db.waiting)
  const clocked = game && (game.game_type_code === 'tm' || (game.game_type_code === 'ie' && (game.game_variables || {}).ie_seq));
  if (!clocked || game.status !== 'active' || !_amGameModerator()) { box.hidden = true; box.innerHTML = ''; return; }
  let c;
  try { c = await CastleAPI.moderatorClocks(game.id); } catch (_) { box.hidden = true; return; }
  if (game.id !== currentGameId) return;
  const who = f => ({ moderator: 'Moderator', muslim: 'Muslim' })[f] || (game.game_type_code === 'tm' ? _TM_WHO[f] : (f || '?').toUpperCase()) || f;   // plain text: it is escaped below
  // B-8 (IE): this turn's negotiation time, next to the clocks; the designer's group caps the
  // Diplomacy at 10 minutes (11.2 note): shown only, nothing is cut
  const ng = c.negotiation;
  const negLine = ng ? `<div class="text-sm ie-neg-time" style="margin-top:.35rem">🗣 Turn ${esc(String(ng.turn))}'s ${ng.kind === 'negotiation' ? 'negotiation (until the players are Ready)' : 'Diplomacy Phase (no Ready gate)'}:
      <strong>${ng.running ? `<span data-clock-since="${esc(ng.since)}">${_fmtDur(ng.seconds)}</span>` : _fmtDur(ng.seconds)}</strong>${ng.running ? ' and running' : ''}
      <span class="text-muted text-xs">(the designer suggests ${_fmtDur(ng.suggested)}, 11.2; nothing is cut)</span></div>` : '';
  const skew = Date.now() - Date.parse(c.now);          // the server's clock against this one
  const cur = c.current || [];
  const open = box.open;
  box.hidden = false;
  box.innerHTML = `<summary>⏱ <strong>Clocks</strong> <span class="text-muted text-sm">(only you see them)</span>
      ${cur.length ? ` · waiting for ${cur.map(x => `${esc(who(x.faction))} <span data-clock-since="${esc(x.since)}">${_fmtDur(x.seconds)}</span>`).join(', ')}` : ''}</summary>
    <table class="mod-clocks-table">
      <thead><tr><th>Player</th><th>Waited for, in all</th><th>Times</th><th>Longest</th></tr></thead>
      <tbody>${(c.totals || []).map(t => `<tr><td>${esc(who(t.faction))}</td><td>${_fmtDur(t.total)}</td><td>${t.count}</td><td>${_fmtDur(t.longest)}</td></tr>`).join('') || '<tr><td colspan="4" class="text-muted">Nothing yet.</td></tr>'}</tbody>
    </table>
    <div class="text-sm" style="margin-top:.35rem">${c.last ? `Last: <strong>${esc(who(c.last.faction))}</strong> took ${_fmtDur(c.last.seconds)}${c.last.phase ? ` (${esc(c.last.phase)})` : ''}.` : 'No wait has ended yet.'}</div>
    ${negLine}
    <div class="text-xs text-muted">A player's clock runs while the table waits for them (an impulse, an answer, a Headline card, the negotiation until they are Ready). Several clocks run at once when the table waits for several players.</div>`;
  box.open = open;
  box.dataset.skew = String(skew);
  if (!_clockTick) {
    _clockTick = setInterval(() => {
      const b = document.getElementById('mod-clocks');
      if (!b || b.hidden) return;
      const k = +(b.dataset.skew || 0);
      b.querySelectorAll('[data-clock-since]').forEach(n => { n.textContent = _fmtDur((Date.now() - k - Date.parse(n.dataset.clockSince)) / 1000); });
    }, 1000);
  }
}

// TM: the game is won. Its winner gets the news once, with confetti (the table, 14 Dec 2026).
const _TM_VICTORY = { standard: 'Standard Victory', domination: 'Domination Victory', time_limit: 'Time Limit Victory', automatic: 'Automatic Military Victory' };
function _tmCelebrate(game) {
  const v = (game && game.game_type_code === 'tm' && (game.game_variables || {}).tm_victory) || null;
  if ((game.game_variables || {}).castle_end_pending) return;     // not before its moderator confirms the end
  if (!v || !currentUser) return;
  const mine = (game.players || []).filter(p => p.user_id === currentUser.id).map(p => p.faction);
  const won = (v.winners || []).filter(f => mine.includes(f));
  if (!won.length) return;
  const key = `castle-won-${game.id}-${v.turn}-${won.join(',')}`;
  try { if (localStorage.getItem(key)) return; localStorage.setItem(key, '1'); } catch (_) { /* private mode: show it */ }
  const back = document.createElement('div');
  back.className = 'castle-win-back';
  const shared = (v.winners || []).length > 1;
  back.innerHTML = `<div class="castle-win-box" role="dialog" aria-modal="true">
      <div class="castle-win-crown">🏆</div>
      <div class="castle-win-title">CONGRATULATIONS!</div>
      <div class="castle-win-sub">${shared ? 'YOU SHARE THE VICTORY' : 'YOU ARE THE WINNER'}</div>
      <div class="castle-win-how">${esc(_TM_VICTORY[v.type] || v.type || '')}, Turn ${esc(String(v.turn || '?'))} · ${esc(won.map(f => _TM_WHO[f] || f).join(', '))}</div>
      <button type="button" class="btn-primary">Thank you!</button></div>`;
  document.body.appendChild(back);
  const stop = _confetti();
  const close = () => { stop(); back.remove(); };
  back.querySelector('button').addEventListener('click', close);
  back.addEventListener('click', (e) => { if (e.target === back) close(); });
  back.querySelector('button').focus();
}
function _confetti() {
  if (window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches) return () => {};
  const cv = document.createElement('canvas');
  cv.className = 'castle-confetti';
  document.body.appendChild(cv);
  const ctx = cv.getContext('2d'), dpr = window.devicePixelRatio || 1;
  const size = () => { cv.width = innerWidth * dpr; cv.height = innerHeight * dpr; };
  size(); addEventListener('resize', size);
  // a little generator of its own: the confetti decide nothing, and no game randomness lives in the page
  let seed = (Date.now() % 2147483646) + 1;
  const rnd = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
  const colors = ['#c9a24a', '#b5544a', '#2e7d32', '#1565c0', '#8e24aa', '#f9a825', '#ffffff'];
  const bits = [];
  const burst = (n) => { for (let i = 0; i < n; i++) bits.push({
    x: rnd() * cv.width, y: -20 * dpr - rnd() * cv.height * 0.5,
    vx: (rnd() - 0.5) * 3 * dpr, vy: (2 + rnd() * 3) * dpr,
    w: (6 + rnd() * 6) * dpr, h: (8 + rnd() * 10) * dpr,
    r: rnd() * Math.PI, vr: (rnd() - 0.5) * 0.3, c: colors[i % colors.length], ph: rnd() * 6 }); };
  burst(220);
  const t0 = performance.now();
  let raf = 0, more = 2;
  const tick = (t) => {
    ctx.clearRect(0, 0, cv.width, cv.height);
    if (more && t - t0 > (3 - more) * 1600) { burst(140); more--; }
    bits.forEach(b => {
      b.ph += 0.05; b.x += b.vx + Math.sin(b.ph) * dpr; b.y += b.vy; b.r += b.vr;
      ctx.save(); ctx.translate(b.x, b.y); ctx.rotate(b.r); ctx.fillStyle = b.c;
      ctx.fillRect(-b.w / 2, -b.h / 2 * Math.abs(Math.cos(b.ph)), b.w, b.h * Math.abs(Math.cos(b.ph)) + 1); ctx.restore();
    });
    for (let i = bits.length - 1; i >= 0; i--) if (bits[i].y > cv.height + 40 * dpr) bits.splice(i, 1);
    if (bits.length || more) raf = requestAnimationFrame(tick); else stop();
  };
  raf = requestAnimationFrame(tick);
  let done = false;
  function stop() { if (done) return; done = true; cancelAnimationFrame(raf); removeEventListener('resize', size); cv.remove(); }
  return stop;
}

// TM: the player ends his impulse (11.0). With a resource in hand it asks first whether
// to extend the impulse with it; unspent CP are lost (11.1), it says so.
async function _tmEndImpulse(game) {
  const g0 = game || currentGame || {};
  const gv = g0.game_variables || {};
  const st = gv.tm_impulse || {};
  const last = (st.log || []).filter(tmLiveImpulse).slice(-1)[0] || {};
  const total = (last.cp || 0) + (last.extensions || []).reduce((t, x) => t + (x.cp || 0), 0);
  const left = Math.max(0, total - (last.spent || []).reduce((t, x) => t + (x.cp || 0), 0));
  let res = [];
  try {
    res = (await CastleAPI.getHand(currentGameId, activeFaction))
      .filter(c => c.state === 'in_hand' && ['naval', 'caravan'].includes(c.deck_type));
  } catch (_) { res = []; }
  const granted = last.kind === 'granted';                  // the CP another player's event gave: never extended
  if (granted || last.no_extend || (last.grants || {}).no_resource || last.special_ext || (last.extensions || []).length) res = [];      // 11.0: one extension an impulse
  // 11.0: Spain may also extend by a leader to the Canaries (16.3) or the extra Mesta
  // roll (20.9); France by signing the Treaty of Barcelona or of Senlis (21.7)
  const other = [];
  if (activeFaction === 'spain' && !granted && !last.no_extend && !(last.extensions || []).length) {
    try {
      const o = await CastleAPI.tmSpainExtendOptions(currentGameId, 'spain');
      if (o.ok && (o.canary || []).length) other.push({ label: 'Extend: move a leader to the Canaries (free)', value: 'special', why: 'move a Castilian leader to a Canary port at no cost (16.3)' });
      if (o.ok && (o.mesta || {}).ok) other.push({ label: 'Extend: the extra Mesta roll', value: 'special', why: 'take the extra Mesta roll, with your militias in Brittany (20.9)' });
    } catch (_) { /* nothing offered */ }
  }
  if (activeFaction === 'france' && !granted && !last.no_extend) {
    if (_tmSenlisOpen(g0)) other.push({ label: 'Extend: sign the Treaty of Senlis', value: 'senlis', why: 'sign the Treaty of Senlis (21.7)' });
    if (_tmBarcelonaOpen(g0)) other.push({ label: 'Extend: sign the Treaty of Barcelona', value: 'barcelona', why: 'sign the Treaty of Barcelona (21.7)' });
  }
  const lost = left ? `<p>${left} CP of this impulse are still unspent: they are lost when it ends (11.1).</p>` : '';
  if (res.length || other.length) {
    const lines = [];
    if (res.length) lines.push(`You hold ${res.length} resource${res.length > 1 ? 's' : ''} (${res.map(c => esc((c.card || {}).name || 'resource')).join(', ')}).
        You may extend this impulse by playing one (11.0); an action repeated with its CP may cost 1 CP more.`);
    if (other.length) lines.push(`${res.length ? 'Or, instead, you may extend it' : 'You may extend it'} to ${other.map(o => o.why).join(', or ')}.`);
    const sp = other.filter(o => o.value === 'special');     // Spain: one button opens both ways
    const opts = [...(sp.length === 1 ? sp : sp.length ? [{ label: 'Extend without a resource (Canaries, Mesta)', value: 'special' }] : []),
                  ...other.filter(o => o.value !== 'special')];
    const v = await _choiceDialog({
      title: 'End your impulse?',
      html: `${lines.map(l => `<p>${l}</p>`).join('')}${lost}`,
      options: [...(res.length ? [{ label: 'Extend: play a resource', value: 'extend' }] : []),
                ...opts.map(o => ({ label: o.label, value: o.value })),
                { label: 'No, end my impulse', value: 'end', primary: true }],
    });
    if (v === 'extend') { _toHand(); return; }
    if (v === 'special') { openSpainExtendModal(g0); return; }
    if (v === 'senlis') { openSenlisModal(g0); return; }
    if (v === 'barcelona') { openBarcelonaModal(g0, 'a'); return; }
    if (v !== 'end') return;
  } else if (left && !confirm(`End your impulse? ${left} CP are still unspent: they are lost (11.1).`)) {
    return;
  }
  try {
    await CastleAPI.tmImpulseDone(currentGameId, activeFaction);
    await loadGameDetail(currentGameId);
  } catch (err) { alert('Not ended: ' + err.message); }
}

let _quietReloadTimer = null;
function _quietReloadWhenIdle(delay, token = null) {
  clearTimeout(_quietReloadTimer);
  _quietReloadTimer = setTimeout(async () => {
    if (!currentGameId || qs('#screen-game')?.hidden) return;
    // the page has drawn that very state meanwhile (its own write's reload): nothing to do
    if (token && token === _syncToken) return;
    if (_userBusy() || _gameRefreshing) { _quietReloadWhenIdle(3000, token); return; }
    const typed = _typedSnapshot();
    try { await loadGameDetail(currentGameId, { quiet: true }); } catch (_) { /* next tick retries */ }
    _typedRestore(typed);
    setTimeout(() => _typedRestore(typed), 800);     // parts drawn after the reload
  }, delay);
}
// Text typed but not sent (a journal message, a dice comment, a note) survives a quiet
// reload: the reload waits while the field has the focus, but not once it has lost it
// (the owner, 21 Dec 2026, with the live channel the reloads come oftener). Only fields
// with an id, and only into the same field drawn empty again.
function _typedSnapshot() {
  const out = [];
  document.querySelectorAll('#screen-game textarea[id], #screen-game input[id]').forEach(f => {
    if (f.tagName === 'INPUT' && !['text', 'search', ''].includes(f.type)) return;
    if (f.value && f.value !== f.defaultValue) out.push([f.id, f.value]);
  });
  return out;
}
// TM: what is chosen in a form (lists, boxes, numbers) and not sent yet, kept across redraws
// (audit, 26 Dec 2026: any action or message of another player put every form back to its first
// options). Only the panels that ask something, never the controls that save at once; a choice
// comes back only while it is still offered, and is forgotten once its form is sent.
const _TM_FORMS = ['#tm-engage', '#tm-plague', '#tm-passage-ask', '#tm-winter-panel', '#tm-winter-ahead', '#tm-dipl-section', '#tm-esp-section', '#tm-spring-section', '#diplomacy-section'];
const _TM_FORM_SKIP = '#tm-pilot-for, [data-draft], .tm-step[data-ri] *';      // save at once, or keep their own draft
const _TM_FORM_QUIET = '#diplo-target';                                        // its change handler empties the terms already agreed
const _formDraft = new Map();       // key -> { root, v, text, sent }, in the order they were chosen
let _formPutting = false;
function _formRoot(x) { return _TM_FORMS.find(s => x.closest(s)) || null; }
function _formControls(root) {
  const box = document.querySelector(root), out = new Map();
  if (!box || !currentGame) return out;
  const scope = [currentGame.id, currentGame.current_turn, activeFaction, root, box.querySelector('[data-q]')?.dataset.q || ''].join('·');
  box.querySelectorAll('select, input[type="checkbox"], input[type="radio"], input[type="number"], details.diplo-terms').forEach(x => {
    if (x.matches(_TM_FORM_SKIP)) return;
    const data = Object.entries(x.dataset).filter(([k]) => k !== 'n').map(([k, v]) => `${k}=${v}`).sort().join(',');      // data-n: the order of the ticks
    const base = [scope, x.id || x.name || x.className, data, ['checkbox', 'radio'].includes(x.type) ? x.value : ''].join('·');
    let k = base; for (let i = 2; out.has(k); i++) k = `${base}#${i}`;
    out.set(k, x);
  });
  return out;
}
const _formText = (x) => x.tagName === 'SELECT' ? (x.selectedOptions[0]?.textContent || '') : '';
const _formValue = (x) => x.tagName === 'DETAILS' ? x.open : ['checkbox', 'radio'].includes(x.type) ? x.checked : x.value;
function _formNote(e) {
  const x = e.target;
  if (_formPutting || !currentGame || currentGame.game_type_code !== 'tm' || !x.closest) return;
  const root = _formRoot(x); if (!root) return;
  const controls = _formControls(root), key = [...controls].find(([, y]) => y === x)?.[0];
  if (!key) return;
  _formDraft.forEach(d => { if (d.root === root) d.sent = false; });
  if (x.type === 'radio') controls.forEach((y, k) => { if (y.type === 'radio' && y.name === x.name) _formDraft.delete(k); });
  _formDraft.delete(key);
  _formDraft.set(key, { root, v: _formValue(x), text: _formText(x), runs: 0, at: 0 });
}
function _formForget(box) { const root = _formRoot(box); if (root) _formControls(root).forEach((x, k) => { if (box.contains(x)) _formDraft.delete(k); }); }      // the part of a form that was used up
function _formPut() {
  if (!_formDraft.size || _formPutting) return;
  _formPutting = true;
  try {
    for (const root of new Set([..._formDraft.values()].map(d => d.root))) {
      let controls = _formControls(root);
      for (const [key, d] of [..._formDraft]) {
        const x = d.root === root ? controls.get(key) : null;
        if (!x || x === document.activeElement || _formValue(x) === d.v) continue;
        if (x.tagName === 'DETAILS') { x.open = d.v; continue; }
        if (x.disabled) continue;
        if (x.tagName === 'SELECT') {
          const o = [...x.options].find(y => y.value === d.v && y.textContent === d.text && !y.disabled);
          if (!o) continue;
          x.value = d.v;
        } else if (x.type === 'number') {
          if ((x.max !== '' && +d.v > +x.max) || (x.min !== '' && d.v !== '' && +d.v < +x.min)) continue;
          x.value = d.v;
        } else x.checked = d.v;
        if (Date.now() - d.at > 1000) d.runs = 0;
        d.at = Date.now();
        if (++d.runs > 20) { _formDraft.delete(key); continue; }      // a form that would never take it does not go round for ever
        if (x.matches(_TM_FORM_QUIET)) continue;
        x.dispatchEvent(new Event('input', { bubbles: true }));
        x.dispatchEvent(new Event('change', { bubbles: true }));
        controls = _formControls(root);      // the choice may have drawn the ones that hang from it
      }
    }
  } finally { _formPutting = false; }
}
{
  const screen = document.getElementById('screen-game');
  if (screen) {
    screen.addEventListener('input', _formNote, true);
    screen.addEventListener('change', _formNote, true);
    screen.addEventListener('toggle', (e) => { if (e.target.matches?.('details.diplo-terms') && e.target.isConnected && (e.target.open || _formDraft.size)) _formNote(e); }, true);
    // sent: its own reload (never a quiet one) forgets it, see loadGameDetail
    screen.addEventListener('click', (e) => {
      const root = e.target.closest?.('button') && _formRoot(e.target);
      if (root) _formDraft.forEach(d => { if (d.root === root) d.sent = true; });
    }, true);
    new MutationObserver(_formPut).observe(screen, { childList: true, subtree: true });
  }
}
function _typedRestore(typed) {
  for (const [id, v] of typed) {
    const f = document.getElementById(id);
    if (f && !f.value && f !== document.activeElement) f.value = v;
  }
}
let _lastSyncPollAt = 0;
// `fromLive`: the live channel said the game changed, so check even in a
// hidden tab (the your-turn cue must work while the player looks elsewhere).
async function _syncPoll(fromLive = false) {
  const gid = currentGameId;
  if (!gid || qs('#screen-game')?.hidden || !_syncToken) return;
  if (document.hidden && !fromLive) return;
  // With the live channel up, the poll is only a safety net: every two minutes.
  if (!fromLive && _live && _live.up && Date.now() - _lastSyncPollAt < _LIVE_NET_POLL_MS) return;
  _lastSyncPollAt = Date.now();
  let tok;
  try { tok = (await CastleAPI.getSyncToken(gid)).token; } catch (_) { return; }
  if (gid !== currentGameId || !tok || tok === _syncToken) return;
  // a write of this page on its way: its own answer brings that state; look again after it
  _quietReloadWhenIdle(document.body.classList.contains('castle-busy') ? 1500 : 0, tok);
}
setInterval(_syncPoll, _SYNC_POLL_MS);
document.addEventListener('visibilitychange', () => { if (!document.hidden) _syncPoll(); });

// ── The live channel (backend castle/live.py) ─────────────────────────────────
// The server says "this game changed" the moment a write commits; the page
// then does what the poll did (compare the sync token, reload quietly). Watched
// like the owner's Twilight Struggle site: the server pings every 15 s, and a
// silence longer than 35 s is a dead channel, opened again; so is a network
// that comes back or a tab shown again after such a silence. The EventSource
// URL carries a two-minute ticket, so a reconnection asks for a fresh one.
const _LIVE_STALE_MS = 35000;
const _LIVE_NET_POLL_MS = 120000;
let _live = null;   // { gid, es, up, pings, heardAt, opened, retry }
let _liveKickTimer = null;
function _liveStatus(up) {
  if (_live) _live.up = up;
  const dot = qs('#live-dot');
  if (!dot) return;
  dot.hidden = false;
  dot.classList.toggle('is-up', !!up);
  dot.title = up ? 'Live: changes appear as they happen'
                 : 'Reconnecting… changes appear within 30 seconds meanwhile';
}
function _liveClose() {
  if (!_live) return;
  clearTimeout(_live.retry);
  try { _live.es?.close(); } catch (_) {}
  _live = null;
  const dot = qs('#live-dot');
  if (dot) dot.hidden = true;
}
function _liveKick() {
  // One request can commit several times: one reload for the burst.
  clearTimeout(_liveKickTimer);
  _liveKickTimer = setTimeout(() => _syncPoll(true), 150);
}
async function _liveOpen(gid, wasOpen = false) {
  _liveClose();
  if (!gid || typeof EventSource === 'undefined') return;
  const me = { gid, es: null, up: false, pings: false, heardAt: Date.now(), opened: wasOpen, retry: null };
  _live = me;
  const again = (ms) => { clearTimeout(me.retry); me.retry = setTimeout(() => { if (_live === me) _liveOpen(gid, true); }, ms); };
  let t;
  try { t = await CastleAPI.liveTicket(gid); } catch (_) { _liveStatus(false); again(15000); return; }
  if (_live !== me) return;
  if (!t || !t.enabled || !t.ticket) { _liveClose(); return; }   // switched off on the server: the poll alone
  const es = new EventSource(`/api/castle/games/${gid}/live?ticket=${encodeURIComponent(t.ticket)}`);
  me.es = es;
  es.onopen = () => {
    if (_live !== me) return;
    me.heardAt = Date.now();
    _liveStatus(true);
    if (me.opened) _syncPoll(true);   // back after a drop: catch up on what was missed
    me.opened = true;
  };
  es.onmessage = () => { if (_live !== me) return; me.heardAt = Date.now(); _liveKick(); };
  es.addEventListener('ping', () => {
    if (_live !== me) return;
    me.pings = true; me.heardAt = Date.now(); _liveStatus(true);
  });
  // The browser retries by itself with the same URL; once the ticket has
  // expired that fails and the source closes: open it again with a new one.
  es.onerror = () => { if (_live !== me) return; _liveStatus(false); if (es.readyState === 2) again(5000); };
}
// Which game should have a channel, checked often and on the page's own news,
// so no navigation path can forget to open or close it.
function _liveWatch() {
  const want = (currentGameId && !qs('#screen-game')?.hidden) ? currentGameId : null;
  if (!want) { _liveClose(); return; }
  if (!_live || String(_live.gid) !== String(want)) { _liveOpen(want); return; }
  if (_live.pings && Date.now() - _live.heardAt > _LIVE_STALE_MS) { _live.heardAt = Date.now(); _liveStatus(false); _liveOpen(want, true); }
}
setInterval(_liveWatch, 5000);
window.addEventListener('online', () => { if (_live) _liveOpen(_live.gid, true); else _liveWatch(); });
window.addEventListener('offline', () => _liveStatus(false));
document.addEventListener('visibilitychange', () => { if (!document.hidden) _liveWatch(); });
let _loadStartedAt = 0;   // when the page last began reading the game (_scheduleGameRefresh)
let _loadGen = 0;         // the newest drawing: an older one whose reads come back later draws nothing
async function loadGameDetail(gameId, opts = {}) {
  _loadStartedAt = Date.now();
  const _gen = ++_loadGen;
  beginDraw(gameId);        // the drawing's reads in one trip (castle-api.js, backend castle/bundle.py)
  // Switching to a DIFFERENT game: drop every PIP board cache + its "dirty"
  // flag. These live at module scope and, except _pipMarkers (which always
  // reloads), are only refreshed from the server when NOT dirty — so an unsaved
  // edit in one game could otherwise bleed into (and be saved onto) another.
  const switching = currentGame && String(currentGame.id) !== String(gameId);
  if (switching) { _pipResetSessionState(); _syncToken = null; }
  // PIP card alignments for the lists and log lines that carry only a name;
  // when they arrive, redraw the log so its cards get their chips.
  if (!_pipAlignMap) {
    const lp = _pipLoadAlignMap();
    if (lp) lp.then(() => {
      if (currentGame && currentGame.game_type_code === 'pip' && currentGameId)
        CastleAPI.getLog(currentGameId).then(renderLog).catch(() => {});
    });
  }
  // A quiet reload (auto-refresh) keeps the current page on screen until the
  // fresh one replaces it — no "Loading…" flash, and the scroll position stays.
  const quiet = !!opts.quiet && !switching;
  const _scrollY = quiet ? window.scrollY : null;
  if (!quiet) {
    _formDraft.forEach((d, k) => { if (d.sent || switching) _formDraft.delete(k); });
    qs('#game-detail-title').textContent = 'Loading…';
    qs('#game-detail-meta').textContent = '';
    qs('#game-players-section').innerHTML = '';
    qs('#hand-section').innerHTML = '<p class="text-muted text-sm">Loading…</p>';
    qs('#log-section').innerHTML  = '<p class="text-muted text-sm">Loading…</p>';
    qs('#info-section').innerHTML = '<p class="text-muted text-sm">Loading…</p>';
  }
  qs('#active-events-bar').innerHTML = '';
  qs('#active-events-bar').hidden = true;
  // Headlines + diplomacy panels are not always re-rendered (TM-only /
  // active-phase-only), so clear them on every navigation to avoid leaking
  // the previous game's content into the next one (e.g. TM Headlines
  // showing up when the user opens a VQ game next).
  const _hl = qs('#headlines-section');
  if (_hl) { _hl.innerHTML = ''; _hl.hidden = true; }
  const _dipl = qs('#diplomacy-section');
  if (_dipl) { _dipl.innerHTML = ''; _dipl.hidden = true; }

  try {
    const fetches = [
      CastleAPI.getGame(gameId),
      CastleAPI.getLog(gameId),
      CastleAPI.getDeckState(gameId).catch(() => []),
      CastleAPI.getActiveEvents(gameId).catch(() => []),
    ];
    if (!isObserver && activeFaction) fetches.push(CastleAPI.getHand(gameId, activeFaction, { includeCommitted: true }).catch(() => []));

    let [game, log, deckState, activeEvents, hand = []] = await Promise.all(fetches);
    if (_gen !== _loadGen && String(gameId) === String(currentGameId)) return;   // a newer drawing of this game is on its way

    currentGame = game;
    // Fingerprint of exactly this snapshot (same server transaction) — the
    // auto-refresh compares against it.
    _syncToken = game.sync_token || null;
    if (!_live || String(_live.gid) !== String(gameId)) _liveOpen(gameId);
    // Court Intrigues on the table → the Byzantine emperor's ruler note shows it.
    // Derived from the server's active events (in_play), so it clears the moment
    // the card is discarded/removed.
    _pipCourtIntriguesActive = (activeEvents || []).some(e => e.card && e.card.card_natural_id === 'PIP-103');

    // Auto-detect observer: user is not a player in this game. Rows with no
    // faction (e.g. a legacy creator-organiser row) are NOT real seats — they
    // must not drive faction selection, otherwise activeFaction stays null and
    // loadGameDetail reloads itself forever (permanent "Loading…").
    const mySeats = game.players.filter(p => p.user_id === currentUser.id && p.faction);
    // activeFaction is a module-level global that survives between games. If it
    // carries a value that is NOT one of my seats in THIS game (e.g. leftover
    // 'moderator' from a game I moderate, opened right before a game I only
    // play), drop it — otherwise I'd keep the moderator's powers (View deck,
    // reshuffle, mod card-moves) in a game where I'm just a player.
    // The moderator may act for any player's faction (castle/acting.py on the
    // server, which marks the journal "the moderator, for X"); everyone else
    // only for their own seats. A site admin is no exception.
    const _actable = _actableSeats(game, mySeats);
    if (activeFaction && !_actable.some(p => p.faction === activeFaction)) {
      activeFaction = null;
    }
    if (!isObserver && mySeats.length === 0) isObserver = true;
    // Hard-block every board write/log post while observing, and flag the game
    // screen so the CSS hides the editing controls (an observer must not be able
    // to touch — or even appear able to touch — a game they aren't part of).
    CastleAPI.readOnly = isObserver;
    qs('#screen-game')?.classList.toggle('observer-ro', isObserver);

    if (!isObserver) {
      // Check if user plays multiple factions — if so, ask which one
      // The hand wasn't fetched yet (activeFaction was null): fetch just the
      // hand now, not the whole game a second time (that doubled every first
      // load: the game, the journal, the decks, the events, the catalogue).
      if (mySeats.length > 1 && !activeFaction) {
        activeFaction = await promptFactionChoice(mySeats, game);
        if (activeFaction) hand = await CastleAPI.getHand(gameId, activeFaction, { includeCommitted: true }).catch(() => []);
      }
      if (mySeats.length === 1 && !activeFaction) {
        activeFaction = mySeats[0].faction;
        hand = await CastleAPI.getHand(gameId, activeFaction, { includeCommitted: true }).catch(() => []);
      }
    }

    qs('#game-detail-title').textContent = game.name;
    _renderActAs(game, isObserver ? [] : _actable, mySeats);
    if (!qs('#screen-game').hidden) _setTitle(game.name);
    // Tag the game screen with its type so per-game CSS overrides apply
    // (e.g. PIP repaints the shared 'hre' faction code red — see castle.css).
    const _screenGame = qs('#screen-game');
    if (_screenGame) {
      _screenGame.className = _screenGame.className.replace(/\bgtype-\S+/g, '').trim();
      _screenGame.classList.add(`gtype-${game.game_type_code}`);
    }
    if (window.I18N) {               // the page's language (static/js/i18n.js): this game's dictionary; names are not translated
      I18N.protect([game.name, ...game.players.map(p => p.user_name)]);
      await I18N.game(game.game_type_code);          // (nothing to wait for in English, nor the second time)
      if (_gen !== _loadGen && String(gameId) === String(currentGameId)) return;
    }
    applyTmShell(game);             // TM: the page as one table (tm-shell.js)
    // Await the map load first: power colours and key/fortress counts read
    // from _pipBoardDef, so the boards below would render grey / with 0 keys
    // until the JSON arrives if we didn't wait. Cached across games, so only
    // the first PIP game open actually waits on the fetch.
    await renderPipBoard(game);
    // The TM map loads on its own: the hand, the journal and the panels must
    // not wait for the board data and its counters to come down the wire.
    renderTmMap(game, _tmCtx(game)).catch(e => { console.warn('TM map:', e); reportClientEvent('load_failed', `TM map: ${e && e.message || e}`, game.id); });
    _tmRenderWaiting(game);
    _renderEndPending(game);
    _renderClocks(game);
    _tmCelebrate(game);
    renderIeMap(game, _tmCtx(game)).catch(e => { console.warn('IE map:', e); reportClientEvent('load_failed', `IE map: ${e && e.message || e}`, game.id); });
    renderPipTurn1(game);
    _pipLeaderRotation(game);
    _pipSyncRulerTokens(game);
    _pipSyncPopeToken(game);
    renderPipConclave(game);
    renderPipRomanos(game);
    renderPipChivalry(game);
    renderPipDungeons(game);
    renderPipFlags(game);
    renderPipTrade(game);
    renderPipStems(game);
    renderPipReforms(game);
    renderPipAbbeys(game);
    renderPipNorman(game);
    renderPipMinors(game);
    renderPipReligion(game);
    renderPipDiplomacy(game);
    renderPipVp(game);
    renderCos(game, hand);
    renderCosYear(game, _tmCtx(game), hand).catch(e => { console.warn('CoS year:', e); reportClientEvent('load_failed', `CoS year: ${e && e.message || e}`, game.id); });
    renderCosBoard(game, _tmCtx(game)).catch(e => { console.warn('CoS board:', e); reportClientEvent('load_failed', `CoS board: ${e && e.message || e}`, game.id); });
    renderCosVp(game, _tmCtx(game)).catch(e => { console.warn('CoS VP:', e); reportClientEvent('load_failed', `CoS VP: ${e && e.message || e}`, game.id); });
    renderCosMove(game, _tmCtx(game)).catch(e => { console.warn('CoS move:', e); reportClientEvent('load_failed', `CoS move: ${e && e.message || e}`, game.id); });
    renderCosControl(game, _tmCtx(game)).catch(e => { console.warn('CoS control:', e); reportClientEvent('load_failed', `CoS control: ${e && e.message || e}`, game.id); });
    renderCosUpkeep(game, _tmCtx(game)).catch(e => { console.warn('CoS upkeep:', e); reportClientEvent('load_failed', `CoS upkeep: ${e && e.message || e}`, game.id); });
    renderCosBattle(game, _tmCtx(game)).catch(e => { console.warn('CoS battle:', e); reportClientEvent('load_failed', `CoS battle: ${e && e.message || e}`, game.id); });
    renderCosRelations(game, _tmCtx(game)).catch(e => { console.warn('CoS relations:', e); reportClientEvent('load_failed', `CoS relations: ${e && e.message || e}`, game.id); });
    const _gw = game.game_variables || {};
    const _turnLabel = (game.game_type_code === 'ie' && _gw.great_war)
      ? `⚔️ Great War — Turn ${_gw.war_turn ?? 0}/5`
      : game.game_type_code === 'cos' ? `Year ${_cosYear(game)} · Turn ${(_gw.cos || {}).turn_in_year || 1}/6 · beta`
      : `Turn ${game.current_turn}`;
    qs('#game-detail-meta').textContent =
      `${game.game_type_code.toUpperCase()} · ${_turnLabel} · ${game.status}${isObserver ? ' · 👁 observing' : ''}`;
    renderDeleteButton(game);
    renderPlayers(game);
    _tmPills(game);

    if (isObserver) {
      renderObserverHand();
      renderObserverLog(log);
      renderObserverInfo(game, deckState);
    } else {
      renderHand(hand, game);
      renderShownToMeUnderHand(game);
      renderShownByMeUnderHand(game);
      renderLog(log);
      _lastDeckState = deckState;
      renderInfoPanel(game, deckState);
    }

    if (activeEvents.length) {
      qs('#active-events-bar').hidden = false;
      renderActiveEvents(activeEvents);
    }

    // Diplomacy phase panel (independent of activeEvents)
    renderDiplomacyPanel(game).catch(() => {});

    // Headlines phase panel (TM-only)
    if (game.game_type_code === 'tm') {
      renderTmDiplomacySegments(game).catch(() => {});
      renderTmEspionage(game).catch(() => {});
      renderTmSpring(game).catch(() => {});
      renderHeadlinesPanel(game).catch(() => {});
    }
    // Edict phase panel (PIP-only). Call it ALWAYS — it self-hides and clears its
    // section for non-PIP games, so a PIP edict panel can't leak into a VQ/TM/IE
    // game opened next (the section isn't cleared on navigation otherwise).
    renderPipEdicts(game).catch(() => {});

    // On page reload: if Nostradamus event is in progress for this faction, show the preview panel
    const nostraEv = game.game_variables?.nostradamus_event;
    if (!isObserver && nostraEv && nostraEv.faction === activeFaction) {
      const preview = await CastleAPI.nostradamusGetPreview(currentGameId, activeFaction).catch(() => []);
      if (preview.length) showNostraPreviewPanel(preview, activeFaction);
    }

    // Grand Vizier intercept: if the engine paused a non-mandatory event
    // (VQ-049 or VQ-063), show a modal to the Ottoman to decide whether to
    // cancel it, and a waiting banner to everyone else.
    const gvPending = game.game_variables?.pending_grand_vizier;
    if (gvPending) {
      renderGrandVizierBanner(gvPending);
      if (!isObserver && activeFaction === 'ottoman' && !document.querySelector('#gv-modal')) {
        openGrandVizierModal(gvPending, hand);
      }
    }

    // Witchcraft (TM-062) intercept: non-triggering players decide whether
    // to cancel the event. Triggering player and already-responded players
    // see a waiting banner; the rest get a Use/Confirm modal.
    // Individual responses are not exposed by the API (would leak who holds
    // TM-062), so 'already declined' is tracked client-side in localStorage
    // keyed by the pending card instance. If that state is lost the backend
    // treats a repeat decline as a no-op.
    const wcPending = game.game_variables?.pending_witchcraft;
    // TM response cards: the holder's private settings, the anonymous pause,
    // and the blocking prompt for the one player who is asked.
    if (game.game_type_code === 'tm') _tmRenderResponseCards(game, wcPending).catch(() => {});
    if (wcPending && wcPending.mode !== 'config') {
      renderWitchcraftBanner(wcPending);
      const wcKey = `wc:${currentGameId}:${currentUser?.id ?? ''}:${wcPending.card_instance_id ?? wcPending.card_natural_id ?? ''}`;
      const isTriggering = activeFaction === wcPending.player_faction;
      const alreadySaidNo = localStorage.getItem(wcKey) === '1';
      const isPlayingFaction = !isObserver
        && activeFaction
        && activeFaction !== 'moderator'
        && !isTriggering
        && !alreadySaidNo;
      if (isPlayingFaction && !document.querySelector('#wc-modal')) {
        openWitchcraftModal(wcPending, hand, wcKey);
      }
    }

    // TM conditional succession (e.g. TM-025 Boabdil played as event): the
    // affected faction owes a yes/no on whether the card's conditions are
    // met before the ruler change fires.
    const csPending = game.game_variables?.pending_conditional_succession;
    if (csPending) {
      renderConditionalSuccessionBanner(csPending);
      const isAffected = activeFaction === csPending.faction;
      const isMod = activeFaction === 'moderator';
      if (!isObserver && (isAffected || isMod) && !document.querySelector('#cs-modal')) {
        openConditionalSuccessionModal(csPending);
      }
    }

  } catch (err) {
    // A quiet reload that fails keeps the page as it was; only a visible load
    // reports the error in the header.
    if (!quiet) {
      qs('#game-detail-title').textContent = 'Error';
      qs('#game-detail-meta').textContent = err.message;
    }
  }
  if (_scrollY != null) window.scrollTo(0, _scrollY);
}

// Game-typed faction order. Moderator always sorts first regardless of game.
const _FACTION_ORDER_BY_GAME = {
  vq: ['moderator','ottoman','spain','england','france','hre','protestant'],
  tm: ['moderator','muslim','portugal','spain','france'],
  ie: ['moderator','germany','uk','france','austria','russia','ottoman'],
  pip: ['moderator','seljuk','byzantium','hre','normandy','papacy'],
  cos: ['moderator','jerusalem','antioch','artoquids','fatimids','byzantium','seljuk'],
};
const _FACTION_ORDER = _FACTION_ORDER_BY_GAME.vq;  // legacy default
function _factionOrderFor(game) {
  return _FACTION_ORDER_BY_GAME[game?.game_type_code] || _FACTION_ORDER;
}
// The order players read the powers in: Castles of Sand reorders them each New
// Year (bids and picks), so its lists follow this year's turn order, starting
// from the scenario's (1110: Jerusalem, Antioch, Artoquids, Fatimids,
// Byzantium, Seljuks). Other games keep their fixed impulse order. Not for
// anything that must stay put while the order changes (the effective moderator).
function _turnOrderFor(game) {
  const fixed = _factionOrderFor(game);
  const cosOrder = game?.game_type_code === 'cos' ? game?.game_variables?.cos?.order : null;
  if (!Array.isArray(cosOrder) || !cosOrder.length) return fixed;
  return ['moderator', ...cosOrder, ...fixed.filter(f => f !== 'moderator' && !cosOrder.includes(f))];
}
const _LOOT_FACTIONS_BY_GAME = {
  vq: ['ottoman', 'england', 'france', 'hre', 'protestant'],  // VQ: no Spain loot
  tm: ['muslim', 'portugal', 'spain', 'france'],
};
function _lootFactionsFor(game) {
  return _LOOT_FACTIONS_BY_GAME[game?.game_type_code] || [];
}

// Per-faction loot containers (must mirror backend LOOT_CONTAINERS_PER_FACTION).
const _LOOT_CONTAINERS_BY_GAME = {
  vq: { ottoman: 1, spain: 0, england: 3, france: 3, hre: 1, protestant: 2 },
  tm: { muslim: 3, portugal: 2, spain: 2, france: 2 },
};
function _maxLootContainers(game, faction) {
  if (!faction) return 0;
  const table = _LOOT_CONTAINERS_BY_GAME[game?.game_type_code] || {};
  return table[faction] || 0;
}

// VQ Sea Captains (must mirror backend VQ_SEA_CAPTAINS_BY_FACTION). Each
// entry carries the captain's entry turn — only captains whose turn has
// arrived are selectable; the rest are hidden from the dropdown and don't
// seed defaults until they become available.
const _VQ_CAPTAINS_BY_FACTION = {
  ottoman:    [{ name: 'Murat Reis', turn: 1 }],
  england:    [
    { name: 'Hawkins', turn: 1 }, { name: 'Drake', turn: 3 },
    { name: 'Frobisher', turn: 4 }, { name: 'Raleigh', turn: 5 },
    { name: 'Cavendish', turn: 5 },
  ],
  france:     [
    { name: 'le Testu', turn: 1 }, { name: 'Villegaignon', turn: 1 },
    { name: 'de Sores', turn: 1 }, { name: 'le Clerc', turn: 1 },
  ],
  hre:        [{ name: 'Henszlein', turn: 1 }],
  protestant: [
    { name: 'Laudonniere', turn: 1 }, { name: 'de Sores', turn: 1 },
    { name: 'le Clerc', turn: 1 }, { name: 'van Noort', turn: 5 },
  ],
};
function _vqCaptainCatalog(faction) {
  return _VQ_CAPTAINS_BY_FACTION[faction] || [];
}
function _vqAvailableCaptains(faction, currentTurn) {
  return _vqCaptainCatalog(faction)
    .filter(c => c.turn <= currentTurn)
    .map(c => c.name);
}
// Resolve the captain name list for a (game, faction) pair. Each entry is
// the captain string or null when no captain has entered play for that
// slot yet. Empty list for non-VQ games or factions with no loot.
function _lootContainerNames(game, faction) {
  if (!faction || game?.game_type_code !== 'vq') return [];
  const n = _maxLootContainers(game, faction);
  if (n <= 0) return [];
  const player = (game.players || []).find(p => p.faction === faction);
  const stored = player?.extra_state?.loot_container_names;
  if (Array.isArray(stored) && stored.length === n) {
    return stored.map(s => (typeof s === 'string' && s.trim()) ? s : null);
  }
  const turn = game.current_turn || 1;
  const avail = _vqAvailableCaptains(faction, turn);
  return Array.from({ length: n }, (_, i) => avail[i] || null);
}
function _lootContainerLabel(game, faction, container) {
  if (container == null) return '';
  const names = _lootContainerNames(game, faction);
  if (names.length && container >= 1 && container <= names.length) {
    return names[container - 1] || `#${container}`;
  }
  return `#${container}`;
}

// Log-formatter helper: returns a small annotation (captain name in VQ,
// "(#N)" in TM) only when the faction has more than one container and a
// container index is present in the log entry. For single-container
// factions or missing data, returns ''.
function _lootCtnTag(faction, container) {
  if (container == null) return '';
  const n = _maxLootContainers(currentGame, faction);
  if (n <= 1) return '';
  const label = _lootContainerLabel(currentGame, faction, container);
  return ` <span class="text-muted text-xs">(${esc(label)})</span>`;
}

// Human label for the kind of card sitting in a loot box, driven by
// its deck_type. VQ loot is always treasures; TM naos hold naval
// resources; nothing else uses loot today. Falls back to the neutral
// "card" for historical log entries that predate the deck_type field.
function _lootItemLabel(deckType) {
  if (deckType === 'treasures') return 'treasure';
  if (deckType === 'naval')     return 'naval resource';
  if (deckType === 'caravan')   return 'caravan resource';
  return 'card';
}

// Prompts when faction has >1 container, returns 1 when there's exactly one.
// Returns null if the user cancelled.
async function promptLootContainer(game, faction, { title = 'Send to loot' } = {}) {
  const n = _maxLootContainers(game, faction);
  if (n <= 0) return null;
  if (n === 1) return 1;
  return await openLootContainerPicker(game, faction, n, title);
}
function openLootContainerPicker(game, faction, n, title) {
  const names = _lootContainerNames(game, faction);
  return new Promise(resolve => {
    const overlay = el('div', 'modal-overlay');
    overlay.style.cssText = 'position:fixed;inset:0;background:rgba(0,0,0,.6);z-index:9999;display:flex;align-items:center;justify-content:center';
    const box = el('div', 'card');
    box.style.cssText = 'min-width:280px;max-width:90vw;padding:1rem';
    const buttons = Array.from({ length: n }, (_, i) => {
      const label = names[i] || `#${i + 1}`;
      return `<button class="btn-primary loot-ctn-pick" data-c="${i + 1}" style="margin:.25rem">${esc(label)}</button>`;
    }).join('');
    box.innerHTML = `<div class="section-title" style="margin-bottom:.4rem">${esc(title)}</div>
      <p class="text-muted text-sm" style="margin-bottom:.6rem">Which <strong>${esc(faction.toUpperCase())}</strong> loot box?</p>
      <div style="display:flex;flex-wrap:wrap">${buttons}</div>
      <div style="margin-top:.75rem;text-align:right">
        <button class="btn-secondary btn-sm loot-ctn-cancel">Cancel</button>
      </div>`;
    overlay.appendChild(box);
    document.body.appendChild(overlay);
    const close = (v) => { overlay.remove(); resolve(v); };
    box.querySelectorAll('.loot-ctn-pick').forEach(b => b.addEventListener('click', () => close(+b.dataset.c)));
    box.querySelector('.loot-ctn-cancel').addEventListener('click', () => close(null));
    overlay.addEventListener('click', (e) => { if (e.target === overlay) close(null); });
  });
}
async function pickLootTargetModal(game, sourceFaction, { title = 'Move loot to…' } = {}) {
  // Two-step picker: (1) which faction's naos, (2) which nao.
  // Excludes the source faction and any faction with 0 containers.
  const allTargets = _lootFactionsFor(game)
    .filter(f => f !== sourceFaction)
    .filter(f => _maxLootContainers(game, f) > 0);
  if (allTargets.length === 0) return null;
  const faction = await new Promise(resolve => {
    const overlay = el('div', 'modal-overlay');
    overlay.style.cssText = 'position:fixed;inset:0;background:rgba(0,0,0,.6);z-index:9999;display:flex;align-items:center;justify-content:center';
    const box = el('div', `card gtype-${game?.game_type_code || ''}`);
    box.style.cssText = 'min-width:280px;max-width:90vw;padding:1rem';
    const btns = allTargets.map(f => {
      const n = _maxLootContainers(game, f);
      return `<button class="btn-primary loot-fac-pick" data-f="${esc(f)}" style="margin:.25rem">
        <span class="faction-${esc(f)}">${esc(f.toUpperCase())}</span>
        <span class="text-xs text-muted"> (${n} nao${n === 1 ? '' : 's'})</span>
      </button>`;
    }).join('');
    box.innerHTML = `<div class="section-title" style="margin-bottom:.4rem">${esc(title)}</div>
      <p class="text-muted text-sm" style="margin-bottom:.6rem">Which faction's naos?</p>
      <div style="display:flex;flex-wrap:wrap">${btns}</div>
      <div style="margin-top:.75rem;text-align:right">
        <button class="btn-secondary btn-sm loot-fac-cancel">Cancel</button>
      </div>`;
    overlay.appendChild(box);
    document.body.appendChild(overlay);
    const close = (v) => { overlay.remove(); resolve(v); };
    box.querySelectorAll('.loot-fac-pick').forEach(b => b.addEventListener('click', () => close(b.dataset.f)));
    box.querySelector('.loot-fac-cancel').addEventListener('click', () => close(null));
    overlay.addEventListener('click', (e) => { if (e.target === overlay) close(null); });
  });
  if (!faction) return null;
  const container = await promptLootContainer(game, faction, { title: `Send to which ${faction.toUpperCase()} nao?` });
  if (container == null) return null;
  return { faction, container };
}

function _sortByFactionOrder(players, game) {
  const order = game ? _turnOrderFor(game) : _FACTION_ORDER;
  return [...players].sort((a, b) => {
    const ai = order.indexOf(a.faction ?? '');
    const bi = order.indexOf(b.faction ?? '');
    return (ai === -1 ? 99 : ai) - (bi === -1 ? 99 : bi);
  });
}

// The seats this user may act for: his own; and, holding the moderator's
// seat, every confirmed player's faction as well.
function _actableSeats(game, mySeats) {
  if (!mySeats.some(p => p.faction === 'moderator')) return mySeats;
  const others = (game.players || []).filter(p => p.faction && p.faction !== 'moderator'
    && p.status === 'confirmed' && !mySeats.some(m => m.faction === p.faction));
  return [...mySeats, ...others];
}

// "Acting as": a selector beside the game's title when there is a choice
// (the moderator, or a user with several seats), and a warning while the
// moderator acts for a player.
function _renderActAs(game, actable, mySeats) {
  const title = qs('#game-detail-title');
  if (!title) return;
  let box = qs('#act-as-box');
  if (!box) {
    box = el('div', 'act-as-box');
    box.id = 'act-as-box';
    box.style.cssText = 'display:flex;align-items:center;gap:.5rem;flex-wrap:wrap;margin:.25rem 0 .5rem';
    title.insertAdjacentElement('afterend', box);
  }
  if (actable.length < 2) { box.hidden = true; box.innerHTML = ''; return; }
  box.hidden = false;
  const label = f => f === 'moderator' ? 'Moderator' : f.charAt(0).toUpperCase() + f.slice(1).replace(/_/g, ' ');
  const sorted = _sortByFactionOrder(actable, game);
  const forOther = activeFaction && !mySeats.some(p => p.faction === activeFaction);
  box.innerHTML = `<label class="text-sm" for="act-as">Acting as</label>
    <select id="act-as" style="width:auto;max-width:280px;padding:.2rem .5rem">${sorted.map(p => `<option value="${esc(p.faction)}" ${p.faction === activeFaction ? 'selected' : ''}>${esc(label(p.faction))}${mySeats.some(m => m.faction === p.faction) ? '' : ' (for the player)'}</option>`).join('')}</select>
    ${forOther ? `<span class="text-xs" style="background:#fff3cd;color:#7a5a00;border:1px solid #e0c26b;border-radius:4px;padding:.1rem .4rem" title="Everything you do now is done for that player, and the journal marks it">⚖ You act for ${esc(label(activeFaction))}: the journal marks it “the moderator, for ${esc(label(activeFaction))}”</span>` : ''}`;
  qs('#act-as', box).addEventListener('change', async (e) => {
    activeFaction = e.target.value;
    await loadGameDetail(game.id);
  });
}

function promptFactionChoice(players, game) {
  // _sortByFactionOrder uses the game's impulse order: moderator first,
  // then the per-game-type order (muslim → portugal → spain → france for TM).
  const sorted = _sortByFactionOrder(players, game);
  return new Promise(resolve => {
    const overlay = el('div', 'overlay');
    // carry the game-type class so faction colours repaint correctly (e.g. PIP's HRE = red).
    const box = el('div', `overlay-box gtype-${game?.game_type_code || ''}`);
    box.style.maxWidth = '360px';
    box.innerHTML = `
      <div class="overlay-header"><h3>Which faction are you playing now?</h3></div>
      <div class="give-card-options">
        ${sorted.map(p => `
          <button class="btn-secondary" data-f="${esc(p.faction)}">
            <span class="faction-${esc(p.faction)}">${esc(p.faction.toUpperCase())}</span>
          </button>`).join('')}
      </div>`;
    overlay.appendChild(box);
    document.body.appendChild(overlay);
    box.querySelectorAll('button[data-f]').forEach(btn => {
      btn.addEventListener('click', () => {
        overlay.remove();
        resolve(btn.dataset.f);
      });
    });
  });
}

// ── Observer renders (read-only, no interaction) ─────────────────────────────
function renderObserverHand() {
  const sec = qs('#hand-section');
  sec.innerHTML = '';
  const div = el('div', 'card');
  div.innerHTML = `<p class="text-muted text-sm" style="padding:.5rem 0">
    👁 You are observing this game. Hand contents are private.
  </p>`;
  sec.appendChild(div);
  // IE with the sequence of play: its panel, to read (the phase, the impulse, the war under way)
  const g = currentGame || {}, slot = document.getElementById('ie-impulse');
  if (g.game_type_code === 'ie' && (g.game_variables || {}).ie_seq && slot) {
    const box = el('div');
    slot.replaceChildren(box); slot.hidden = false;
    renderIeImpulse(box, { api: CastleAPI, toast, gameId: g.id, faction: null, isModerator: false, isObserver: true,
      reload: () => loadGameDetail(g.id) });
  }
}

// ── The moderator's undo (docs/CASTLE_DESHACER_DISENO.md) ──────────────────────
// The journal is never rewritten: an undo adds a line, moderator_undo, naming the
// range of journal lines its decisions wrote. Those are shown struck through, unless
// that undo was itself undone later (a redo): the newest undo is read first, and an
// undo line inside a range already struck no longer counts.
function _undoneSeqs(entries) {
  const undos = (entries || []).filter(e => e.action_type === 'moderator_undo' && e.action_data?.log_from != null)
    .sort((a, b) => b.sequence_number - a.sequence_number);
  const ranges = [];
  const inRange = n => ranges.some(([a, b]) => n >= a && n <= b);
  for (const u of undos) {
    if (inRange(u.sequence_number)) continue;
    ranges.push([u.action_data.log_from, u.action_data.log_to ?? u.action_data.log_from]);
  }
  const out = new Set();
  for (const e of entries || []) {
    if (e.action_type !== 'message' && inRange(e.sequence_number)) out.add(e.sequence_number);
  }
  return out;
}

let _undoInfo = null;   // { gameId, decisions, byLog: Map(journal seq -> decision) } for the moderator

function _amGameModerator() {
  return (currentGame?.players || []).some(p => p.user_id === currentUser?.id && p.faction === 'moderator');
}

async function _loadUndoInfo(entries) {
  if (!_amGameModerator() || currentGame?.status !== 'active') { _undoInfo = null; return; }
  const gid = currentGameId;
  try {
    const r = await CastleAPI.undoList(gid);
    if (gid !== currentGameId) return;
    const byLog = new Map();
    for (const d of r.decisions || []) {
      if (!d.undoable || d.log_from == null) continue;
      for (let n = d.log_from; n <= (d.log_to ?? d.log_from); n++) byLog.set(n, d);
    }
    _undoInfo = { gameId: gid, decisions: r.decisions || [], byLog, entries };
    document.querySelectorAll('.log-entry[data-seq]').forEach(div => _attachUndoButton(div, +div.dataset.seq));
  } catch (e) { _undoInfo = null; }
}

// On the newest line of each decision the moderator may undo back to.
function _attachUndoButton(div, seq) {
  if (!_undoInfo || _undoInfo.gameId !== currentGameId || currentGame?.status !== 'active'
      || div.classList.contains('log-undone') || div.querySelector('.log-undo-btn')) return;
  const d = _undoInfo.byLog.get(seq);
  if (!d || (d.log_to ?? d.log_from) !== seq) return;
  const b = el('button', 'btn-ghost btn-sm log-undo-btn');
  b.textContent = '↶ Undo to here';
  b.title = 'Moderator: undo this decision and every one after it';
  b.addEventListener('click', ev => { ev.stopPropagation(); _openUndoDialog(d); });
  (div.querySelector('.log-meta') || div).appendChild(b);
}

// The list and the journal are read again when the dialog opens, and the newest
// decision it shows goes with the request: the server refuses if the game moved on
// meanwhile (a page read can record a decision too, e.g. a phase that starts lazily).
async function _openUndoDialog(d) {
  const gid = currentGameId;
  let info;
  try {
    const [r, entries] = await Promise.all([CastleAPI.undoList(gid), CastleAPI.getLog(gid)]);
    info = { decisions: r.decisions || [], entries };
  } catch (err) { alert(err.message); return; }
  if (gid !== currentGameId) return;
  if (!info.decisions.some(x => x.seq === d.seq && x.undoable)) { alert('That decision can no longer be undone.'); return; }
  const expectLast = info.decisions.length ? info.decisions[0].seq : null;
  const undone = info.decisions.filter(x => x.seq >= d.seq);
  const ranges = undone.filter(x => x.log_from != null).map(x => [x.log_from, x.log_to ?? x.log_from]);
  const silent = undone.length - ranges.length;
  const lines = (info.entries || []).filter(e => ranges.some(([a, b]) => e.sequence_number >= a && e.sequence_number <= b))
    .sort((a, b) => b.sequence_number - a.sequence_number);
  const overlay = el('div', 'overlay');
  const box = el('div', 'overlay-box');
  box.style.cssText = 'max-width:640px;max-height:90vh;display:flex;flex-direction:column';
  const n = undone.length;
  box.innerHTML = `
    <div class="overlay-header">
      <h3>Undo ${n} decision${n === 1 ? '' : 's'}</h3>
      <button class="btn-ghost btn-sm" id="undo-close">✕</button>
    </div>
    <p class="text-sm">The game goes back to the moment <strong>before</strong> the chosen decision: it and every decision after it are undone${undone.some(x => x.verb === 'games.moderator_undo') ? ', an earlier undo among them' : ''}.${silent ? ` ${silent} of them left no journal line (map edits and the like).` : ''}</p>
    <ul class="text-sm undo-warnings">
      <li><strong>Dice already rolled stay used.</strong> If a battle or a draw is repeated, it rolls new dice.</li>
      <li>What players have already seen (a card drawn, a hand shown) cannot be unseen.</li>
      <li>Each player's own settings (response windows, planned passes) are kept.</li>
      <li>The journal lines are kept, struck through. The undo itself can be undone from its own line.</li>
    </ul>
    <div class="section-title" style="margin-top:.5rem">Journal lines undone (${lines.length})</div>
    <div class="undo-lines" style="overflow-y:auto;flex:1;min-height:3rem;max-height:40vh"></div>
    <p class="error-msg" id="undo-error"></p>
    <div class="flex gap-sm" style="justify-content:flex-end;margin-top:.5rem">
      <button class="btn-ghost btn-sm" id="undo-cancel">Cancel</button>
      <button class="btn-primary btn-sm" id="undo-go">Undo ${n} decision${n === 1 ? '' : 's'}</button>
    </div>`;
  const list = qs('.undo-lines', box);
  for (const e of lines) {
    const row = el('div', 'log-entry');
    row.innerHTML = `<div class="log-meta"><span class="log-seq">T${e.turn_number}·#${e.sequence_number}</span></div>
      <div class="log-content">${actionEmoji(e.action_type)} ${e.action_type === 'message' ? esc(e.action_data?.text || '') : formatLogEntry(e)}</div>`;
    list.appendChild(row);
  }
  if (!lines.length) list.innerHTML = '<p class="text-muted text-sm">No journal lines.</p>';
  overlay.appendChild(box);
  document.body.appendChild(overlay);
  const close = () => overlay.remove();
  qs('#undo-close', box).addEventListener('click', close);
  qs('#undo-cancel', box).addEventListener('click', close);
  overlay.addEventListener('click', e => { if (e.target === overlay) close(); });
  qs('#undo-go', box).addEventListener('click', async () => {
    const go = qs('#undo-go', box);
    go.disabled = true;
    try {
      await CastleAPI.undoTo(gid, d.seq, expectLast);
      close();
      _undoInfo = null;
      await loadGameDetail(currentGameId);
    } catch (err) {
      qs('#undo-error', box).textContent = err.message;
      go.disabled = false;
    }
  });
}

// Raw board-state saves (TM map, PIP board) carry their own journal lines;
// older servers still logged them as variable blobs, so leave those out.
function _logWorthy(e) {
  if (e.action_type !== 'variables_updated') return true;
  const d = e.action_data || {};
  const keys = Object.keys(d.game_variables || {});
  const board = k => (k.startsWith('tm_') && k !== 'tm_board') || k.startsWith('pip_');
  return !(keys.length && keys.every(board) && !d.vp && !d.hand_sizes);
}
function renderObserverLog(entries) {
  const sec = qs('#log-section');
  sec.innerHTML = '';
  const logDiv = el('div', 'card');
  const one = ['tm', 'ie'].includes(currentGame?.game_type_code);
  if (one) logDiv.classList.replace('card', 'panel');
  if (one) logDiv.classList.add('tmj-panel');
  logDiv.innerHTML = `${one ? '<div class="tmj-top"><div class="section-title">Journal</div><div class="tmj-top-levels"></div></div>'
    : '<div class="section-title">Game Log</div>'}<div id="log-entries-obs"></div>`;
  sec.appendChild(logDiv);
  const container = qs('#log-entries-obs', logDiv);
  if (!entries.length) { container.innerHTML = '<p class="text-muted text-sm">No actions yet.</p>'; return; }

  const allDesc = [...entries].reverse().filter(_logWorthy);
  const struck = _undoneSeqs(entries);
  _seenWindow(entries);
  if (one) { _tmJournal(logDiv, entries, allDesc, buildEl); return; }
  _newBadge(logDiv, allDesc);
  function buildEl(e) {
    const div = el('div', 'log-entry');
    const ts = new Date(e.created_at).toLocaleString([], { month:'short', day:'numeric', hour:'2-digit', minute:'2-digit' });
    let content = '';
    if (e.action_type === 'message') {
      const faction = e.action_data.faction ? factionTag(e.action_data.faction) : `[${esc(e.user_name)}]`;
      const msgText = e.action_data.text || '';
      content = `${faction}${msgText ? `<div class="log-note">${esc(msgText)}</div>` : ''}`;
    } else if (e.action_type === 'dice_roll') {
      const roller = e.action_data.faction ? factionTag(e.action_data.faction) : `[${esc(e.user_name)}]`;
      const dice = `${e.action_data.count}d${e.action_data.sides}`;
      const results = e.action_data.results?.join(', ');
      const comment = e.action_data.comment ? `<div class="log-note">${esc(e.action_data.comment)}</div>` : '';
      content = `${roller} rolled ${dice}: ${results}.${comment}`;
    } else {
      content = formatLogEntry(e);
    }
    // TM: the CP of an action folded into its line (tm-journal.js foldCpLines)
    if (e._cp) content = e._cp.joins ? `${factionTag(e._cp.faction)}, part of the Naval Move under way (no further CP): ${content}`
      : `${factionTag(e._cp.faction)} spends ${e._cp.free ? 'no CP, a free' : `${e._cp.cp ?? '?'} CP,`} ${esc(e._cp.label || e._cp.action || 'an action')}: ${content}`;
    content = `${actionEmoji(e.action_type)} ${content}`;
    div.innerHTML = `
      <div class="log-meta"><span class="log-seq">T${e.turn_number}·#${e.sequence_number}</span><span class="log-time">${ts}</span></div>
      <div class="log-content">${content}</div>`;
    if (_isNewLine(e.sequence_number) && !_isMine(e)) { div.classList.add('log-new'); div.title = 'New since your last visit'; }
    if (struck.has(e.sequence_number)) { div.classList.add('log-undone'); div.title = 'Undone by the moderator'; }
    return div;
  }

  const preview = allDesc.slice(0, 5);
  for (const e of preview) container.appendChild(buildEl(e));
  if (allDesc.length > 5) {
    const btn = el('button', 'btn-ghost btn-sm log-expand-btn');
    btn.style.cssText = 'margin-top:.5rem;width:100%';
    btn.textContent = `Show full log (${allDesc.length} entries)`;
    btn.addEventListener('click', () => openFullLogModal(allDesc, buildEl));
    logDiv.appendChild(btn);
  }
}

function renderObserverInfo(game, deckState) {
  const sec = qs('#info-section');
  sec.innerHTML = '';

  // VP (read-only)
  const _factionOrderNoMod = _turnOrderFor(game).filter(f => f !== 'moderator');
  const sorted = [...game.players].sort((a, b) => {
    if (a.faction === 'moderator') return 1;
    if (b.faction === 'moderator') return -1;
    const ai = _factionOrderNoMod.indexOf(a.faction ?? '');
    const bi = _factionOrderNoMod.indexOf(b.faction ?? '');
    return (ai === -1 ? 90 : ai) - (bi === -1 ? 90 : bi);
  });
  const vpDiv = el('div', 'panel mb');
  vpDiv.innerHTML = `<div class="section-title">Victory Points</div>
    <table><thead><tr><th>Faction</th><th>Player</th><th>VP</th></tr></thead><tbody></tbody></table>`;
  sec.appendChild(vpDiv);
  const tbody = vpDiv.querySelector('tbody');
  for (const p of sorted) {
    if (p.faction === 'moderator') continue;
    const tr = document.createElement('tr');
    tr.innerHTML = `<td style="white-space:nowrap"><span class="faction-${esc(p.faction || '')}">${esc((p.faction || '—').toUpperCase())}</span></td>
      <td class="text-muted text-xs">${esc(p.user_display_name || '')}</td>
      <td><strong>${p.current_vp}</strong></td>`;
    tbody.appendChild(tr);
  }

  // Deck state (counts only)
  if (deckState.length) {
    const deckDiv = el('div', 'panel mb');
    deckDiv.innerHTML = '<div class="section-title">Deck State</div>';
    for (const d of deckState) {
      const row = el('div', 'text-sm');
      row.style.cssText = 'display:flex;justify-content:space-between;padding:.3rem 0;border-bottom:1px solid var(--border)';
      row.innerHTML = `<span style="text-transform:uppercase;font-size:.72rem;color:var(--text-muted)">${esc(d.deck_type)}</span>
        <span>${d.in_deck} deck · ${d.in_hand} hand · ${d.discarded} disc${d.hc_discarded ? ` · ${d.hc_discarded} HC disc` : ''} · ${d.removed} rem${d.in_play ? ` · ${d.in_play} active` : ''}${d.on_board ? ` · ${d.on_board} board` : ''}</span>`;
      deckDiv.appendChild(row);
    }
    sec.appendChild(deckDiv);
  }

  // An admin, or the creator, opening a table without a seat still manages it:
  // change a player, change or add the moderator. Everyone else only looks.
  if (currentUser.role === 'admin' || game.created_by_id === currentUser.id) {
    renderPlayerMgmt(game, sec);
  }
}

// ── Delete game button ────────────────────────────────────────────────────────
function renderDeleteButton(game) {
  let btn = qs('#delete-game-btn');
  if (!btn) {
    btn = el('button', 'btn-ghost btn-sm');
    btn.id = 'delete-game-btn';
    btn.style.cssText = 'color:var(--accent);border-color:var(--accent);margin-left:.5rem';
    btn.textContent = 'Delete game';
    qs('#back-to-games').insertAdjacentElement('afterend', btn);
  }
  let renameBtn = qs('#rename-game-btn');
  if (!renameBtn) {
    renameBtn = el('button', 'btn-ghost btn-sm');
    renameBtn.id = 'rename-game-btn';
    renameBtn.style.marginLeft = '.5rem';
    renameBtn.textContent = 'Rename';
    btn.insertAdjacentElement('afterend', renameBtn);
  }
  const isMod  = game.players.some(p => p.user_id === currentUser.id && p.faction === 'moderator');
  // Admin and creator may manage the table even without a seat (they open it
  // as observers); .admin-ctl keeps these buttons visible in read-only mode.
  // The server authorises delete/rename for admin, creator and moderator.
  const canMod = currentUser.role === 'admin'
    || game.created_by_id === currentUser.id
    || (!isObserver && isMod);
  btn.classList.add('admin-ctl');
  renameBtn.classList.add('admin-ctl');
  btn.hidden = !canMod;
  renameBtn.hidden = !canMod;
  btn.onclick = async () => {
    if (!confirm(`Delete "${game.name}"? This cannot be undone.`)) return;
    try {
      await CastleAPI.deleteGame(currentGameId);
      navigateTo('games');
    } catch (err) { alert(err.message); }
  };
  renameBtn.onclick = async () => {
    const newName = prompt('New table name:', game.name);
    if (!newName || newName.trim() === game.name) return;
    try {
      const updated = await CastleAPI.renameGame(currentGameId, newName.trim());
      qs('#game-detail-title').textContent = updated.name;
      game.name = updated.name;
    } catch (err) { alert(err.message); }
  };
}

// ── Players section ───────────────────────────────────────────────────────────
function renderPlayers(game) {
  const sec = qs('#game-players-section');
  sec.innerHTML = '';
  const showRulers = !!_rulerTablesFor(game);
  const rulers = showRulers ? _rulersForGame(game) : null;
  // Imperial Elegy has no rulers — show each power's admin limit instead.
  const showAdmin = game.game_type_code === 'ie';
  const div = el('div', 'card');
  div.innerHTML = `
    <div class="section-title">Players</div>
    <table>
      <thead><tr>
        <th>Faction</th><th>Player</th>
        ${showRulers ? '<th title="Current ruler — extra cards / admin rating">Ruler</th>' : ''}
        ${showAdmin ? '<th title="Admin limit — cards you may hold when passing">Admin</th>' : ''}
        ${showAdmin ? '<th title="Industrialization CP spent this turn (added to the end-phase roll; back to 0 each turn). ⟳ auto: the auto industrialization chit (failed the last roll: industrializes in the next end phase with a card of any CP, 12.13)">Ind. CP</th>' : ''}
        ${showAdmin ? '<th title="Chained CP waiting to be spent this turn (cards chained)">Chain</th>' : ''}
        <th title="Home Cards + Regular cards + Treasures in hand">Hand</th><th>Passed</th>
      </tr></thead>
      <tbody id="players-tbody"></tbody>
    </table>`;
  sec.appendChild(div);
  const tbody = qs('#players-tbody');
  const FACTION_ORDER_NO_MOD = _turnOrderFor(game).filter(f => f !== 'moderator');
  const sortedPlayers = [...game.players].sort((a, b) => {
    if (a.faction === 'moderator') return 1;
    if (b.faction === 'moderator') return -1;
    const ai = FACTION_ORDER_NO_MOD.indexOf(a.faction ?? '');
    const bi = FACTION_ORDER_NO_MOD.indexOf(b.faction ?? '');
    return (ai === -1 ? 90 : ai) - (bi === -1 ? 90 : bi);
  });
  for (const p of sortedPlayers) {
    const tr = document.createElement('tr');
    const isMe = p.faction === activeFaction;
    const handStr = p.faction === 'moderator' ? '—'
      : `<span title="HC">${p.hand_hc ?? 0}HC</span> + <span title="Regular">${p.hand_regular ?? 0}</span>`
        + ((p.hand_treasures ?? 0) > 0 ? ` + <span title="Treasures" style="color:var(--leaf-ink)">${p.hand_treasures}T</span>` : '')
        + ((p.hand_naval ?? 0) > 0 ? ` + <span title="Naval resources" style="color:#2a6f9e">${p.hand_naval}N</span>` : '')
        + ((p.hand_caravan ?? 0) > 0 ? ` + <span title="Caravan resources" style="color:#deb887">${p.hand_caravan}C</span>` : '');
    const rulerCell = showRulers
      ? `<td class="text-sm">${_renderRulerCell(rulers, p.faction, game)}</td>`
      : '';
    const adminCell = showAdmin
      ? `<td class="text-sm">${p.faction === 'moderator' ? '—' : _ieAdminLimit(p.faction)}</td>`
      : '';
    const indCell = showAdmin
      ? `<td class="text-sm">${p.faction === 'moderator' ? '—' : ((p.extra_state || {}).industrialization ?? 0)}${(p.extra_state || {}).auto_industrialization ? ' <span class="badge" title="Auto industrialization chit: it failed its last Industrialization roll, so in the next end phase it industrializes with a card of any CP played into industrialization (12.13, 20.6)">⟳ auto</span>' : ''}</td>`
      : '';
    const _chainCp = (p.extra_state || {}).chain_cp ?? 0;
    const _chainN = (p.extra_state || {}).chain_count ?? 0;
    const chainCell = showAdmin
      ? `<td class="text-sm">${p.faction === 'moderator' ? '—' : (_chainCp ? `${_chainCp} CP (${_chainN})` : '—')}</td>`
      : '';
    // Castles of Sand: the position in this year's turn order before the power
    const _pos = game.game_type_code === 'cos' && p.faction !== 'moderator'
      ? FACTION_ORDER_NO_MOD.indexOf(p.faction) + 1 : 0;
    tr.innerHTML = `
      <td style="white-space:nowrap">${_pos > 0 ? `<span class="text-muted" title="Position in this year's turn order">${_pos}.</span> ` : ''}<span class="faction-${esc(p.faction || '')}">${esc((p.faction || '—').toUpperCase())}</span></td>
      <td>${esc(p.user_display_name || p.user_id)}${isMe ? ' <em style="color:var(--text-muted);font-size:.75rem">(you)</em>' : ''}</td>
      ${rulerCell}${adminCell}${indCell}${chainCell}
      <td class="text-sm">${handStr}</td>
      <td>${p.passed_current_turn ? '<span class="badge badge-passed">✓</span>' : '—'}</td>`;
    tbody.appendChild(tr);
  }
  if (showRulers) {
    tbody.querySelectorAll('.rip-btn').forEach(btn => {
      btn.addEventListener('click', async () => {
        const faction = btn.dataset.faction;
        const key = rulers[faction];
        const r = _rulerLookup(key);
        const name = r?.name || faction;
        let successor = null, renounce = false;
        if (currentGame?.game_type_code === 'pip') {
          // Benedict X may renounce (stays available) instead of dying.
          if (key === 'benedict_x') {
            const rr = await _pipAskRipOrRenounce(name);
            if (!rr) return;  // cancelled
            renounce = rr === 'renounce';
          }
          const auto = _pipAutoSuccessor(key, faction, currentGame.current_turn);
          if (auto) {
            if (!confirm(`${name} has died. ${_rulerLookup(auto)?.name || auto} automatically succeeds.\n\nContinue?`)) return;
            successor = auto;
          } else if (faction === 'papacy') {
            // The next Pope is elected by Conclave — never hand-picked by whoever
            // pressed RIP. If a Conclave is already open, just jump to it.
            const con = currentGame?.game_variables?.pip_conclave;
            if (con && con.active) {
              alert('A Papal Conclave is already in progress — resolve it in the Conclave panel.');
              await loadGameDetail(currentGameId);
              return;
            }
            if (!confirm(`${name} has died. Open the Papal Conclave to elect the next Pope?`)) return;
            btn.disabled = true;
            try {
              await CastleAPI.pipOpenPopeConclave(currentGameId, renounce);
              await loadGameDetail(currentGameId);
            } catch (err) { alert(err.message); btn.disabled = false; }
            return;   // handled via the Conclave — skip the direct-succession path
          } else {
            successor = await _pipOpenSuccessorPicker(faction, key, name, currentGame.current_turn);
            if (!successor) return;  // cancelled
          }
        } else {
          if (!confirm(`Are you sure ${name} has died?\n\nThis cannot be undone (only the moderator can revert an accidental press).`)) return;
        }
        btn.disabled = true;
        try {
          await CastleAPI.killRuler(currentGameId, faction, successor, renounce);
          await loadGameDetail(currentGameId);
        } catch (err) { alert(err.message); btn.disabled = false; }
      });
    });
    tbody.querySelectorAll('.revive-btn').forEach(btn => {
      btn.addEventListener('click', async () => {
        const faction = btn.dataset.faction;
        if (!confirm(`Undo the death of ${faction.toUpperCase()}'s ruler? Any cards removed by the death will be restored to their previous state.`)) return;
        btn.disabled = true;
        try {
          await CastleAPI.reviveRuler(currentGameId, faction);
          await loadGameDetail(currentGameId);
        } catch (err) { alert(err.message); btn.disabled = false; }
      });
    });
  }
}

// ── VQ rulers ─────────────────────────────────────────────────────────────────
const VQ_RULERS = {
  elizabeth_i:      { name: 'Elizabeth I',       bonus_cards: 1, admin: 2 },
  chwm:             { name: 'C/H/W/M',           bonus_cards: 0, admin: 2 },
  charles_ix:       { name: 'Charles IX',        bonus_cards: 0, admin: 1 },
  suleiman_i:       { name: 'Suleiman I',        bonus_cards: 0, admin: 2, extra: 'keep 2 HC' },
  philip_ii:        { name: 'Philip II',         bonus_cards: 1, admin: 2 },
  maximilian_ii:    { name: 'Maximilian II',     bonus_cards: 0, admin: 1 },
  selim_ii:         { name: 'Selim II',          bonus_cards: 1, admin: 2 },
  henry_iii:        { name: 'Henry III (Anjou)', bonus_cards: 1, admin: 1 },
  murad_iii:        { name: 'Murad III',         bonus_cards: 0, admin: 1 },
  rudolf_ii:        { name: 'Rudolf II',         bonus_cards: 1, admin: 1 },
  default_spain:    { name: 'Default Ruler',    bonus_cards: 0, admin: 1 },
  default_england:  { name: 'Default Ruler',    bonus_cards: 0, admin: 1 },
  default_france_1: { name: 'Default Ruler 1',  bonus_cards: 0, admin: 0 },
  default_france_2: { name: 'Default Ruler 2',  bonus_cards: 0, admin: 1 },
  default_hre:      { name: 'Default Ruler',    bonus_cards: 0, admin: 1 },
};
// Rulers that can die. Used to gate the RIP button.
const VQ_DEATH_SUCCESSION = new Set([
  'philip_ii', 'elizabeth_i', 'charles_ix', 'henry_iii', 'rudolf_ii',
]);
const VQ_INITIAL_RULERS = {
  england:    'elizabeth_i',
  protestant: 'chwm',
  france:     'charles_ix',
  ottoman:    'suleiman_i',
  spain:      'philip_ii',
  hre:        'maximilian_ii',
};
const TM_RULERS = {
  muley_hacen:       { name: 'Muley Hacen',         bonus_cards: 4, admin: 2 },
  afonso_v:          { name: 'Afonso V',            bonus_cards: 5, admin: 1 },
  catholic_monarchs: { name: 'Catholic Monarchs',   bonus_cards: 4, admin: 2, extra: 'roll extra in Aragon' },
  louis_xi:          { name: 'Louis XI',            bonus_cards: 3, admin: 0, extra: 'roll extra in France' },
  sultans_of_fez:    { name: 'Sultans of Fez',      bonus_cards: 5, admin: 1 },
  charles_viii:      { name: 'Charles VIII',        bonus_cards: 2, admin: 2, extra: 'roll extra in France' },
  joao_ii:           { name: 'João II',             bonus_cards: 5, admin: 2 },
  boabdil:           { name: 'Boabdil',             bonus_cards: 4, admin: 0 },
  el_zagal:          { name: 'El Zagal',            bonus_cards: 5, admin: 2 },
  manuel_i:          { name: 'Manuel I',            bonus_cards: 4, admin: 2 },
  cardinal_cisneros: { name: 'Cardinal Cisneros',   bonus_cards: 3, admin: 1, extra: 'roll extra in Aragon' },
  ferdinand_ii:      { name: 'Ferdinand II',        bonus_cards: 2, admin: 0, extra: 'roll extra in Aragon; show 3 cards to France for choosing 1' },
  louis_xii:         { name: 'Louis XII',           bonus_cards: 2, admin: 1, extra: 'roll extra in France' },
};
const TM_INITIAL_RULERS = {
  muslim:   'muley_hacen',
  portugal: 'afonso_v',
  spain:    'catholic_monarchs',
  france:   'louis_xi',
};
// PIP rulers. `bonus_cards` = extra cards the ruler grants each turn; `admin` is
// the admin rating (null = not applicable, e.g. rulers that get replaced at the
// start of turn 1). Substitution rules will be wired in later.
// PIP rulers. bonus_cards = card bonus (CB), admin rating (null = n/a). br/cr =
// battle/command ratings (shown where the source gives them). `avail` is the
// turn window a candidate may enter ('start', or [min,max]); `succ` is the
// linear successor, or 'conclave'/'clash' for a player-chosen entry. Used by
// the succession picker on a ruler's death.
const PIP_RULERS = {
  // ── Papacy (after Leo IX, every Pope is elected by Conclave) ──
  leo_ix:        { name: 'Leo IX',              bonus_cards: 0, admin: null, power: 'papacy', avail: 'start', succ: 'nicholas_ii' },
  nicholas_ii:   { name: 'Nicholas II',         bonus_cards: 0, admin: 0, power: 'papacy', avail: [1, 1], extra: '+2 in Papal Conclave; may name a Duke of Apulia' },
  benedict_x:    { name: 'Benedict X',          bonus_cards: 0, admin: 0, power: 'papacy', avail: [1, 2], extra: 'If still Pope in Winter: Papacy −1 VP' },
  stephan_x:     { name: 'Stephan X',           bonus_cards: 1, admin: 1, power: 'papacy', avail: [1, 3], extra: '+2 Monastic Reform, +1 Clerical Celibacy' },
  honorius_ii:   { name: 'Honorius II',         bonus_cards: 0, admin: 0, power: 'papacy', avail: [1, 3], extra: 'HRE +1 VP; Papacy cannot shift stem loyalty' },
  alexander_ii:  { name: 'Alexander II',        bonus_cards: 1, admin: 1, power: 'papacy', avail: [1, 3], extra: '+2 loyalty Saxony; Normandy +3 dice in England' },
  gregory_vii:   { name: 'Gregory VII',         bonus_cards: 3, admin: 1, power: 'papacy', avail: [1, 4], extra: 'Starts the German Civil War' },
  matthew_i:     { name: 'Matthew I',           bonus_cards: 1, admin: 1, power: 'papacy', avail: [3, 5], extra: 'End Monastic Reform, activate Le Bec' },
  victor_iii:    { name: 'Victor III',          bonus_cards: 1, admin: 1, power: 'papacy', avail: [4, 5] },
  clement_iii:   { name: 'Clement III',         bonus_cards: 2, admin: 0, power: 'papacy', avail: [4, 6], extra: 'Give 1 random Papal card to the HRE' },
  urban_ii:      { name: 'Urban II',            bonus_cards: 2, admin: 2, power: 'papacy', avail: [5, 6], extra: 'Advance the Crusade up to 10 spaces' },
  theophilus_i:  { name: 'Theophilus I',        bonus_cards: 2, admin: 1, power: 'papacy', avail: [5, 6], extra: 'Only if no Schism; prohibits the Schism' },
  john_xx:       { name: 'John XX',             bonus_cards: 1, admin: 1, power: 'papacy', avail: [5, 6], extra: 'Advance any reform 3 steps (the Papacy chooses any archbishops this yields)' },
  gregory_viii:  { name: 'Gregory VIII',        bonus_cards: 1, admin: 1, power: 'papacy', avail: [5, 6], extra: 'Add up to 5 goods to a Trade Route' },
  sylvester_iv:  { name: 'Sylvester IV',        bonus_cards: 1, admin: 1, power: 'papacy', avail: [6, 6] },
  paschal_ii:    { name: 'Paschal II',          bonus_cards: 1, admin: 2, power: 'papacy', avail: [6, 6] },
  // ── HRE ──
  empress_agnes: { name: 'Empress Agnes',       bonus_cards: 0, admin: 0, power: 'hre', avail: 'start', succ: 'henry_iv', extra: 'Regency' },
  henry_iv:      { name: 'Henry IV',            bonus_cards: 0, admin: 2, br: 1, cr: 10, power: 'hre', avail: [2, 6] },
  // ── Normandy ──
  william_ii:    { name: 'William II',          bonus_cards: 3, admin: 1, br: 2, cr: 12, power: 'normandy', avail: 'start', succ: 'robert_ii' },
  robert_ii:     { name: 'Robert II',           bonus_cards: 2, admin: 1, br: 1, cr: 8, power: 'normandy', avail: [2, 6] },
  // ── Byzantium (ERE): Theodora → Clash of Emperors → linear ──
  theodora:      { name: 'Theodora Porphyrogenita', bonus_cards: 0, admin: null, power: 'byzantium', avail: 'start', succ: 'clash' },
  michael_vi:    { name: 'Michael VI Bringas',  bonus_cards: 0, admin: 0, br: 0, cr: 6, power: 'byzantium', avail: [1, 1], succ: 'romanos_iv', extra: 'Court Intrigues' },
  isaac_i:       { name: 'Isaac I Komnenos',    bonus_cards: 1, admin: 1, br: 0, cr: 8, power: 'byzantium', avail: [1, 1], succ: 'romanos_iv', extra: 'Court Intrigues' },
  constantine_x: { name: 'Constantine X Doukas', bonus_cards: 0, admin: 0, br: 0, cr: 6, power: 'byzantium', avail: [1, 1], succ: 'romanos_iv', extra: '+1 CP to build units' },
  romanos_iv:    { name: 'Romanos IV Diogenes', bonus_cards: 0, admin: 1, br: 1, cr: 8, power: 'byzantium', avail: [1, 6], succ: 'michael_vii', extra: 'Unrest in 3 keys' },
  michael_vii:   { name: 'Michael VII Doukas',  bonus_cards: 0, admin: 0, br: 0, cr: 6, power: 'byzantium', avail: [2, 6], succ: 'alexios_i' },
  alexios_i:     { name: 'Alexios I Komnenos',  bonus_cards: 2, admin: 2, br: 1, cr: 8, power: 'byzantium', avail: [3, 6] },
  // ── Seljuks ──
  tughril:       { name: 'Tughril',             bonus_cards: 4, admin: 1, br: 2, cr: 10, power: 'seljuk', avail: 'start', succ: 'alp_arslan' },
  alp_arslan:    { name: 'Alp Arslan',          bonus_cards: 3, admin: 2, br: 2, cr: 12, power: 'seljuk', avail: [1, 6], succ: 'malik_shah' },
  malik_shah:    { name: 'Malik Shah',          bonus_cards: 2, admin: 1, br: 1, cr: 8, power: 'seljuk', avail: [3, 6], succ: 'kilij_arslan_i' },
  kilij_arslan_i:{ name: 'Kilij Arslan I',      bonus_cards: 1, admin: 0, br: 0, cr: 6, power: 'seljuk', avail: [5, 6] },
  // Temporary Regency (0/0), used when a ruler dies with no successor available.
  regency:       { name: 'Regency',             bonus_cards: 0, admin: 0, power: null },
};
// Successors of `power` that are available to take over given the turn the new
// ruler would enter (deaths in Winter enter next turn). Excludes the dead ruler.
function _pipRetiredRulers() {
  return new Set(((currentGame && currentGame.game_variables && currentGame.game_variables.pip_retired_rulers) || []));
}
function _pipAvailableSuccessors(power, deadKey, currentTurn) {
  // A successor can enter the same turn (a mid-turn event, e.g. the Clash) or
  // the next turn (Winter mortality), so accept windows overlapping [t, t+1].
  // Rulers that have already RIP'd are retired and never offered again.
  const t = Number(currentTurn) || 0;
  const retired = _pipRetiredRulers();
  return Object.entries(PIP_RULERS).filter(([key, r]) =>
    r.power === power && key !== deadKey && !retired.has(key) && Array.isArray(r.avail) &&
    r.avail[0] <= t + 1 && r.avail[1] >= t
  ).map(([key, r]) => ({ key, ...r }));
}
// Benedict X leaves the throne: choose RIP (gone for good) or Renounce (stays
// available for a future Conclave). Resolves to 'rip' | 'renounce' | null.
function _pipAskRipOrRenounce(name) {
  return new Promise(resolve => {
    const overlay = el('div', 'modal-overlay');
    overlay.style.cssText = 'position:fixed;inset:0;background:rgba(0,0,0,.6);z-index:9999;display:flex;align-items:center;justify-content:center';
    const box = el('div', 'card'); box.style.cssText = 'min-width:290px;max-width:92vw;padding:1rem';
    box.innerHTML = `<div class="section-title" style="margin-bottom:.4rem">${esc(name)} leaves the throne</div>
      <p class="text-muted text-sm" style="margin:.2rem 0 .5rem">A renounced Pope stays available for a future Conclave; a dead Pope is gone for good.</p>
      <button class="btn-primary pip-rr" data-v="rip" style="display:block;width:100%;text-align:left;margin:.2rem 0">☠ RIP — dies, removed for good</button>
      <button class="btn-secondary pip-rr" data-v="renounce" style="display:block;width:100%;text-align:left;margin:.2rem 0">🕊 Renounce — steps down, stays available</button>
      <div style="margin-top:.5rem;text-align:right"><button class="btn-ghost btn-sm pip-rr-cancel">Cancel</button></div>`;
    overlay.appendChild(box); document.body.appendChild(overlay);
    const close = v => { overlay.remove(); resolve(v); };
    box.querySelectorAll('.pip-rr').forEach(b => b.addEventListener('click', () => close(b.dataset.v)));
    box.querySelector('.pip-rr-cancel').addEventListener('click', () => close(null));
    overlay.addEventListener('click', e => { if (e.target === overlay) close(null); });
  });
}
// If the dead ruler has a fixed linear successor (`succ` → a concrete ruler,
// not 'conclave'/'clash') and that successor is currently available, return its
// key so the death resolves automatically without a picker (e.g. Leo IX always
// hands the tiara straight to Nicholas II). Otherwise null → show the picker.
function _pipAutoSuccessor(deadKey, power, currentTurn) {
  const dead = PIP_RULERS[deadKey];
  if (!dead || !dead.succ || dead.succ === 'conclave' || dead.succ === 'clash') return null;
  if (!PIP_RULERS[dead.succ]) return null;
  const avail = _pipAvailableSuccessors(power, deadKey, currentTurn);
  return avail.some(r => r.key === dead.succ) ? dead.succ : null;
}
// Modal: pick the successor when a PIP ruler dies. Resolves to a ruler key
// ('regency' when none is available), or null if cancelled.
function _pipOpenSuccessorPicker(power, deadKey, deadName, currentTurn) {
  const avail = _pipAvailableSuccessors(power, deadKey, currentTurn);
  const rate = r => `<span class="text-muted text-xs">+${r.bonus_cards}🂠 / ${r.admin == null ? '—' : r.admin} adm${r.br != null ? ` · ${r.br}/${r.cr}` : ''}</span>`;
  return new Promise(resolve => {
    const overlay = el('div', 'modal-overlay');
    overlay.style.cssText = 'position:fixed;inset:0;background:rgba(0,0,0,.6);z-index:9999;display:flex;align-items:center;justify-content:center';
    const box = el('div', 'card');
    box.style.cssText = 'min-width:300px;max-width:92vw;padding:1rem';
    const btns = avail.map(r =>
      `<button class="btn-primary pip-succ" data-k="${esc(r.key)}" style="display:block;width:100%;text-align:left;margin:.25rem 0">${esc(r.name)} ${rate(r)}${r.extra ? `<div class="text-muted text-xs" style="font-style:italic">${esc(r.extra)}</div>` : ''}</button>`).join('');
    box.innerHTML = `<div class="section-title" style="margin-bottom:.4rem">${esc(deadName)} has died — choose the successor</div>
      ${avail.length
        ? `<div>${btns}</div>`
        : `<p class="text-muted text-sm" style="margin:.2rem 0 .5rem">No successor is available — a Regency (0/0) takes over until one enters.</p>
           <button class="btn-secondary pip-succ" data-k="regency" style="display:block;width:100%;text-align:left;margin:.25rem 0">Regency ${rate(PIP_RULERS.regency)}</button>`}
      <div style="margin-top:.6rem;text-align:right"><button class="btn-ghost btn-sm pip-succ-cancel">Cancel</button></div>`;
    overlay.appendChild(box);
    document.body.appendChild(overlay);
    const close = v => { overlay.remove(); resolve(v); };
    box.querySelectorAll('.pip-succ').forEach(b => b.addEventListener('click', () => close(b.dataset.k)));
    box.querySelector('.pip-succ-cancel').addEventListener('click', () => close(null));
    overlay.addEventListener('click', e => { if (e.target === overlay) close(null); });
  });
}
const PIP_INITIAL_RULERS = {
  hre:       'empress_agnes',
  byzantium: 'theodora',
  normandy:  'william_ii',
  seljuk:    'tughril',
  papacy:    'leo_ix',
};
const _RULER_TABLES_BY_GAME = {
  vq:  { rulers: VQ_RULERS,  initial: VQ_INITIAL_RULERS },
  tm:  { rulers: TM_RULERS,  initial: TM_INITIAL_RULERS },
  pip: { rulers: PIP_RULERS, initial: PIP_INITIAL_RULERS },
};
function _rulerTablesFor(game) { return _RULER_TABLES_BY_GAME[game?.game_type_code] || null; }
function _rulerLookup(key) {
  return VQ_RULERS[key] || TM_RULERS[key] || PIP_RULERS[key] || null;
}

// ── TM Popes ──────────────────────────────────────────────────────────────────
// Affinity entries: {value, faction, neutral?}. `value` is "Automatic" for
// Paul II's hard-coded France affinity, otherwise a small integer.
const TM_POPES = {
  paul_ii:       { name: 'Paul II',       source: 'ORIGINAL',
                   affinities: [{ value: 'Automatic', faction: 'france' }] },
  sixtus_iv:     { name: 'Sixtus IV',     source: 'TM-015',
                   affinities: [{ value: 3, faction: 'muslim', neutral: true }, { value: 1, faction: 'portugal' }] },
  innocent_viii: { name: 'Innocent VIII', source: 'TM-027',
                   affinities: [{ value: 3, faction: 'spain' }, { value: 1, faction: 'portugal' }] },
  alexander_vi:  { name: 'Alexander VI',  source: 'TM-032',
                   affinities: [{ value: 1, faction: 'spain' }, { value: 1, faction: 'muslim', neutral: true }] },
  julius_ii:     { name: 'Julius II',     source: 'TM-039',
                   affinities: [{ value: 3, faction: 'france' }, { value: 2, faction: 'muslim', neutral: true }, { value: 1, faction: 'portugal' }] },
  leo_x:         { name: 'Leo X',         source: 'TM-041',
                   affinities: [{ value: 2, faction: 'portugal' }, { value: 1, faction: 'muslim', neutral: true }, { value: 1, faction: 'spain' }] },
};
function _effectiveRuler(game, faction) {
  const tables = _rulerTablesFor(game);
  if (!tables) return null;
  const stored = game.game_variables?.rulers || {};
  const key = stored[faction] || tables.initial[faction];
  if (!key) return null;
  const base = _rulerLookup(key);
  if (!base) return null;
  let bonus_cards = base.bonus_cards;
  let admin = base.admin;
  let extra = base.extra;
  const modifiers = [];

  // The Byzantine emperors carry a "Court Intrigues" note only while that card
  // is actually on the table — drop it once Court Intrigues is discarded.
  if (game.game_type_code === 'pip' && extra === 'Court Intrigues' && !_pipCourtIntriguesActive) {
    extra = null;
  }

  if (game.game_type_code === 'tm' && key === 'boabdil') {
    if (game.game_variables?.tm_gibraltar_nasrid) {   // while the Nasrids hold Gibraltar (server, from the map)
      admin = 1;
      modifiers.push('Gibraltar held by Nasrids: admin → 1');
    }
  }

  const mods = game.game_variables?.ruler_modifiers?.[faction] || {};
  if (mods.headline_admin_loss) {
    const loss = Number(mods.headline_admin_loss) || 0;
    if (loss > 0) {
      modifiers.push(`Headline this turn: admin −${loss}`);
      admin = Math.max(0, admin - loss);
    }
  }
  if (mods.ruler_falls_ill) {
    if (!mods.card_marker) bonus_cards = bonus_cards - 1;      // the −1 Card is a marker on the player card (8.3)
    admin = 0;
    modifiers.push('TM-090 Ruler Falls Ill this turn');
  }
  // PIP-037 Ruler Falls Ill: admin → 0 this turn. The −1 is applied separately
  // as a card marker (not a bonus_cards change), so only zero the admin here.
  if (mods.pip_admin_zero && admin != null) {
    admin = 0;
    modifiers.push('PIP-037 Ruler Falls Ill this turn: admin → 0');
  }

  return { key, name: base.name, bonus_cards, admin, extra, modifiers };
}
// Papal powers split into the committed superpower (used when the Pope/Rome is
// committed to extend an impulse) and the passive ability (always on). Per the
// player aid, every papal special is a committed effect EXCEPT these passives.
const _PIP_POPE_PASSIVE = {
  alexander_ii: 'Normandy +3 dice in England',
  theophilus_i: 'prohibits the Schism and latinizing southern Italy',
  john_xx: 'prohibits the Schism and latinizing southern Italy',
};
function _pipPopePowers(key) {
  const r = (typeof _rulerLookup === 'function' ? _rulerLookup(key) : null) || {};
  const passive = _PIP_POPE_PASSIVE[key] || '';
  let committed = r.extra || '';
  if (key === 'alexander_ii') committed = '+2 loyalty Saxony';   // the +3-dice half is passive
  else if (key === 'theophilus_i') committed = '';               // extra is availability + a passive
  return { committed, passive };
}
function _rulersForGame(game) {
  // Future-friendly: if game_variables.rulers ever gets populated by an event,
  // pick from there first and fall back to the initial assignment.
  const tables = _rulerTablesFor(game);
  if (!tables) return null;
  const stored = game.game_variables?.rulers || {};
  const out = {};
  for (const f of Object.keys(tables.initial)) {
    out[f] = stored[f] || tables.initial[f];
  }
  return out;
}
function _renderRulerCell(rulers, faction, game) {
  if (!faction || faction === 'moderator') return '<span class="text-muted">—</span>';
  const eff = _effectiveRuler(game, faction);
  if (!eff) return '<span class="text-muted">—</span>';
  const cards = eff.bonus_cards >= 0 ? `+${eff.bonus_cards}` : String(eff.bonus_cards);
  // VQ: fixed death table. PIP: any current ruler can die (player picks the
  // successor). TM death table will land later.
  const isVq = game?.game_type_code === 'vq';
  const isPip = game?.game_type_code === 'pip';
  // PIP Papacy: the ruler cell shows only the Pope's PASSIVE ability; the
  // committed superpower lives on the Rome/Pope Pentarchy row instead.
  const extraText = (isPip && faction === 'papacy') ? _pipPopePowers(eff.key).passive : eff.extra;
  const extra = extraText ? `<div class="text-muted text-xs" style="font-style:italic">${esc(extraText)}</div>` : '';
  const canDie = !isObserver && ((isVq && VQ_DEATH_SUCCESSION.has(eff.key)) || isPip);
  const historyEntry = game?.game_variables?.rulers_history?.[faction];
  const canRevive = !isObserver && historyEntry &&
    activeFaction === 'moderator';
  const ripBtn = canDie
    ? `<button class="btn-ghost btn-sm rip-btn" data-faction="${esc(faction)}" title="Mark ruler as dead" style="padding:0 .35rem;margin-left:.25rem">RIP</button>`
    : '';
  const undoBtn = canRevive
    ? `<button class="btn-ghost btn-sm revive-btn" data-faction="${esc(faction)}" title="Undo last death (moderator)" style="padding:0 .35rem;margin-left:.25rem">↶ Undo death</button>`
    : '';
  const modsHtml = (eff.modifiers || []).map(m =>
    `<div class="text-xs" style="color:var(--warning);font-style:italic">${esc(m)}</div>`
  ).join('');
  const adminTxt = (eff.admin === null || eff.admin === undefined) ? '—' : eff.admin;
  return `<div>${esc(eff.name)}${ripBtn}${undoBtn}</div>
    <div class="text-muted text-xs"><span title="Extra cards">${esc(cards)}</span> / <span title="Admin">${esc(String(adminTxt))}</span></div>
    ${extra}${modsHtml}`;
}

// ── Hand ──────────────────────────────────────────────────────────────────────
// A card's value as the hand shows it. Castles of Sand: a Main Event gives its
// CP; a Response, Royal, Office or Title costs them (printed negative).
function _cardValueLabel(c, game) {
  if (game && game.game_type_code === 'cos') {
    if (!c.ops_value) return '';
    return c.ops_value < 0 ? `costs ${-c.ops_value} CP` : `${c.ops_value} CP`;
  }
  return `${c.ops_value} ops${c.ops_value_headline != null ? ` / ${c.ops_value_headline} hl` : ''}`;
}

function renderHand(cards, game) {
  const sec = qs('#hand-section');
  sec.innerHTML = '';
  shellHandClear();
  document.getElementById('tm-winter-panel')?.remove();

  // Deck options per game type
  const isVQ = game.game_type_code === 'vq';
  const isIE = game.game_type_code === 'ie';
  const isPIP = game.game_type_code === 'pip';
  const atWar = isIE && !!(game.game_variables || {}).great_war;
  let deckOptions;
  if (isIE) {
    deckOptions = atWar
      ? `<option value="gw">Great War</option>`
      : `<option value="main">Main</option>`;
  } else if (isPIP) {
    deckOptions = `<option value="main">Main</option>`;   // PIP has a single deck
  } else if (game.game_type_code === 'cos') {
    deckOptions = [['main', 'Main Event'], ['response', 'Response'], ['levant', 'Levant Noble'], ['eastern', 'Eastern Noble'],
      ['southern', 'Southern Noble'], ['western', 'Western Noble'], ['title', 'Title'], ['faction', 'Faction']]
      .map(([v, l]) => `<option value="${v}">${l}</option>`).join('');
  } else if (isVQ) {
    deckOptions = `<option value="main">Main</option><option value="treasures">Treasures</option>`;
  } else {
    deckOptions = `<option value="main">Main</option><option value="naval">Naval</option><option value="caravan">Caravan</option>`;
  }

  // National Goals are managed in their own panel — keep them out of the main hand.
  if (isIE) cards = (cards || []).filter(c => c.deck_type !== 'ng');

  // Committed cards (edict / Macedonian discard / headline / election) come back
  // from the hand fetch so PIP can show what you've already played, read-only.
  // Only PIP surfaces them; every other game type keeps the pre-existing
  // behaviour of hiding committed cards from the hand.
  if (!isPIP) cards = (cards || []).filter(c => !(c.state && _PIP_COMMITTED_LABEL[c.state]));

  // Push resource cards to the bottom of the hand so a newly-drawn play
  // card doesn't disappear amongst the naval/caravan/treasure cards that
  // build up over the game. Requested by a TM player: "if all resource
  // are at the end of list of cards, it's much easier to spot the new
  // ones". Relative order within each group is preserved.
  const _isResourceInHand = i =>
    i.deck_type === 'treasures' || i.deck_type === 'naval' || i.deck_type === 'caravan';
  cards = [
    ...(cards || []).filter(i => !_isResourceInHand(i)),
    ...(cards || []).filter(i =>  _isResourceInHand(i)),
  ];

  const isModerator = activeFaction === 'moderator';

  // Find if the active player has already passed
  const myPlayer = game.players.find(p => p.faction === activeFaction);
  const alreadyPassed = myPlayer?.passed_current_turn ?? false;
  const allPassed = game.players
    .filter(p => p.status === 'confirmed' && p.faction !== 'moderator')
    .every(p => p.passed_current_turn);

  // Determine if forced events block End Turn (TM only).
  const _gv = game.game_variables || {};
  const _turn = game.current_turn || 1;
  const _forcedPending = game.game_type_code === 'tm'
    && _gv.forced_events_applied_turn !== _turn
    && _tmHasPendingForcedEvents(_turn);

  // IE National Goals winter gating: on turns 1/3/5, once everyone has passed,
  // each player must draw/choose their National Goal before End Turn unlocks.
  const _confirmedPlayers = game.players.filter(p => p.status === 'confirmed' && p.faction !== 'moderator');
  const _ngDone = (p) => ((p.extra_state || {}).ng_selected_turns || []).includes(_turn);
  const _ieNgTurn = isIE && !atWar && [1, 3, 5].includes(_turn);
  const _ieMyNgDone = !_ieNgTurn || !myPlayer || _ngDone(myPlayer);
  const _ieAllNgDone = !_ieNgTurn || _confirmedPlayers.every(_ngDone);
  const _ieNgMustDraw = _ieNgTurn && allPassed && myPlayer && !_ieMyNgDone && !isModerator;

  // CoS: CASTLE's turn is the year; it is ended only once the sixth interim is over.
  const isCoS = game.game_type_code === 'cos';
  // TM: the server deals and draws every card, and the turn ends from the Winter panel;
  // a player has no manual Draw nor End Turn here (the moderator keeps End Turn)
  const _isTMHand = game.game_type_code === 'tm';
  const _cosYearOpen = isCoS && (_gv.cos || {}).stage !== 'year_end';
  let endTurnEnabled = allPassed && !_forcedPending && !_cosYearOpen;
  if (_ieNgTurn) endTurnEnabled = endTurnEnabled && _ieAllNgDone;

  // The End Turn button turns into a National Goals button while NG are pending.
  let actionBtnHtml;
  if (_ieNgMustDraw) {
    actionBtnHtml = `<button class="btn-primary btn-sm" id="ie-ng-winter-btn" style="background:#6b3fa0;color:#fff">🎯 Draw National Goals</button>`;
  } else {
    const _disabledReason = _forcedPending ? 'Apply Forced Events first'
      : (!allPassed ? 'Waiting for all players to pass'
      : (_ieNgTurn && !_ieAllNgDone ? 'Waiting for players to choose their National Goals' : ''));
    actionBtnHtml = `<button class="${endTurnEnabled ? 'btn-primary' : 'btn-ghost'} btn-sm" id="advance-turn-btn"
        style="${endTurnEnabled ? 'background:var(--accent);color:#fff' : ''}"
        ${endTurnEnabled ? '' : `disabled title="${_disabledReason}"`}>End Turn →</button>`;
  }

  // IE with the sequence of play: no pass before the Action Phase, and the bright button only in one's own impulse
  const _iePass = { cls: 'btn-primary', why: '' };
  if (isIE && _gv.ie_seq && !atWar) {
    const sq = _gv.ie_seq, imp = sq.impulse || {};
    if (['prep', 'diplomacy'].includes(sq.phase)) _iePass.why = 'The impulses begin once the Diplomacy Phase is over (12.0)';
    if (sq.phase !== 'action' || imp.active !== activeFaction || imp.open) _iePass.cls = 'btn-ghost';
  }

  const header = el('div', 'section-title');
  header.style.cssText = 'display:flex;align-items:center;justify-content:space-between;margin-bottom:.6rem';
  header.innerHTML = `<span>My Hand</span>
    <div class="flex gap-sm" style="flex-wrap:wrap;justify-content:flex-end">
      ${!isModerator ? `
      ${_isTMHand ? '' : `<span style="display:inline-flex;align-items:center;gap:.25rem;border:1px solid var(--border);border-radius:var(--radius);padding:.15rem .35rem">
        <select id="draw-deck-select" style="width:auto;font-size:.75rem;border:none;padding:.1rem .2rem">${deckOptions}</select>
        <button class="btn-secondary btn-sm" id="draw-card-btn" style="padding:.2rem .5rem">Draw</button>
      </span>`}
      ${alreadyPassed
        ? `<button class="btn-ghost btn-sm" id="unpass-btn" style="color:var(--text-muted)">↩ Resume</button>
           <span class="text-muted text-sm" style="align-self:center">Passed ✓</span>`
        : _cosYearOpen
          ? `<button class="btn-ghost btn-sm" id="pass-btn" disabled title="CASTLE's turn ends when the year is over, after the sixth interim">End the year</button>`
          : `<button class="${_isTMHand ? 'btn-secondary' : _iePass.cls} btn-sm" id="pass-btn"${_iePass.why ? ` disabled title="${esc(_iePass.why)}"` : ''}>${isCoS ? 'End the year' : 'Pass'}</button>`}
      ${_isTMHand ? '' : actionBtnHtml}
      ` : `<em class="text-muted text-xs" style="align-self:center">Moderator view</em>${_ieNgMustDraw ? '' : actionBtnHtml}`}
    </div>`;
  sec.appendChild(header);
  if (_isTMHand) _tmPassButton();

  // Moderator: faction hand viewer
  if (isModerator) {
    const modPicker = el('div', 'panel mb');
    modPicker.style.marginBottom = '1rem';
    const factions = _sortByFactionOrder(game.players.filter(p => p.faction && p.faction !== 'moderator'), game).map(p => p.faction);
    modPicker.innerHTML = `<div class="section-title" style="margin-bottom:.5rem">View player hand</div>
      <div class="flex gap-sm flex-wrap">
        ${factions.map(f => `<button class="btn-ghost btn-sm view-hand-btn" data-f="${esc(f)}">
          <span class="faction-${esc(f)}">${esc(f.toUpperCase())}</span>
        </button>`).join('')}
      </div>
      <div id="mod-hand-view" style="margin-top:.75rem"></div>`;
    sec.appendChild(modPicker);
    const otherFactions = factions; // already filtered non-mod
    modPicker.querySelectorAll('.view-hand-btn').forEach(btn => {
      btn.addEventListener('click', async () => {
        const faction = btn.dataset.f;
        try {
          const fhand = await CastleAPI.getHand(currentGameId, faction, { includeCommitted: true });
          const container = qs('#mod-hand-view', modPicker);
          container.innerHTML = `<div class="text-sm text-muted" style="margin-bottom:.4rem">${esc(faction.toUpperCase())} hand — ${fhand.length} card(s)</div>`;
          for (const inst of fhand) {
            const c = inst.card;
            const row = el('div', 'pile-card');
            const targets = otherFactions.filter(f => f !== faction);
            const lootTargets = _lootFactionsFor(game).filter(f => f !== faction);
            const isHC = c.is_home_card || c.card_type === 'home';
            const isResource = c.card_type === 'treasure' || c.card_type === 'naval'
              || c.card_type === 'caravan' || inst.deck_type === 'treasures'
              || inst.deck_type === 'naval' || inst.deck_type === 'caravan';
            // For resources the holder also can receive into their own loot
            // (e.g. an England treasure that moves to the England loot box).
            const selfHasLoot = _lootFactionsFor(game).includes(faction);
            const allLootTargets = isResource && selfHasLoot
              ? [faction, ...lootTargets] : lootTargets;
            row.innerHTML = `
              <div class="pile-card-name" style="cursor:pointer" title="Click to expand">${esc(c.name)}${_pipAlignFor(c)} <span class="badge badge-${c.card_type || 'event'}">${c.card_type || '?'}</span> <span class="text-muted text-xs">${c.ops_value} ops</span> <span class="text-muted text-xs" style="font-family:monospace">${esc(c.card_natural_id || '')}</span> <span class="text-muted text-xs pile-card-toggle">▸</span></div>
              <div class="pile-card-detail" style="display:none">
                ${c.description ? `<div class="pile-card-desc text-xs">${esc(c.description)}</div>` : ''}
                <div class="flex gap-sm flex-wrap" style="margin-top:.4rem">
                  ${isHC
                    ? `<button class="btn-ghost btn-sm mod-mv-btn" data-state="hc_discarded" data-id="${inst.id}">→ HC Discard</button>
                       <button class="btn-ghost btn-sm mod-mv-btn" data-state="removed" data-id="${inst.id}">→ Remove</button>`
                    : `<button class="btn-ghost btn-sm mod-mv-btn" data-state="in_deck" data-id="${inst.id}">→ Deck</button>
                       <button class="btn-ghost btn-sm mod-mv-btn" data-state="in_deck" data-pos="top" data-id="${inst.id}" title="Back on top of the deck: the next card drawn (a mistaken draw undone)">→ Deck (top)</button>
                       <button class="btn-ghost btn-sm mod-mv-btn" data-state="discarded" data-id="${inst.id}">→ Discard</button>
                       <button class="btn-ghost btn-sm mod-mv-btn" data-state="removed" data-id="${inst.id}">→ Remove</button>
                       ${targets.map(f => `<button class="btn-ghost btn-sm mod-mv-btn" data-state="in_hand" data-faction="${esc(f)}" data-id="${inst.id}">→ ${esc(f.toUpperCase())} hand</button>`).join('')}
                       ${isResource ? allLootTargets.map(f => `<button class="btn-ghost btn-sm mod-mv-btn" data-state="stored_loot" data-faction="${esc(f)}" data-id="${inst.id}">→ ${esc(f.toUpperCase())} loot</button>`).join('') : ''}`
                  }
                </div>
                <p class="error-msg mod-card-err" style="margin:.2rem 0 0"></p>
              </div>`;
            container.appendChild(row);
            const nameEl = row.querySelector('.pile-card-name');
            const detailEl = row.querySelector('.pile-card-detail');
            const toggleEl = row.querySelector('.pile-card-toggle');
            nameEl.addEventListener('click', () => {
              const open = detailEl.style.display !== 'none';
              detailEl.style.display = open ? 'none' : 'block';
              if (toggleEl) toggleEl.textContent = open ? '▸' : '▾';
            });
          }
          if (!fhand.length) container.innerHTML += '<p class="text-muted text-sm">Hand is empty.</p>';

          container.querySelectorAll('.mod-mv-btn').forEach(mvBtn => {
            mvBtn.addEventListener('click', async () => {
              const errEl = mvBtn.closest('.pile-card').querySelector('.mod-card-err');
              try {
                const targetState   = mvBtn.dataset.state;
                const targetFaction = mvBtn.dataset.faction || null;
                let lootCtn = null;
                if (targetState === 'stored_loot' && targetFaction) {
                  lootCtn = await promptLootContainer(game, targetFaction, {
                    title: `Move to ${targetFaction.toUpperCase()} loot`,
                  });
                  if (lootCtn == null) return;
                }
                await CastleAPI.moveCard(currentGameId, +mvBtn.dataset.id, targetState, targetFaction, lootCtn, mvBtn.dataset.pos || null);
                // Reload hand view
                btn.click();
              } catch (err) { errEl.textContent = err.message; }
            });
          });
        } catch (err) { alert(err.message); }
      });
    });
  }

  const errDiv = el('p', 'error-msg'); errDiv.id = 'hand-error'; sec.appendChild(errDiv);

  if (isIE) renderIEPanels(sec, game, isModerator, atWar);

  // ── Winter Instructions + Forced Events panel ────────────────────────────
  if (allPassed && !isObserver) {
    const winterDiv = el('div', 'panel mb');
    if (game.game_type_code === 'tm') winterDiv.id = 'tm-winter-panel';
    winterDiv.style.cssText = 'border-color:var(--accent);margin-top:1rem';
    const gtype = game.game_type_code;
    const turn = game.current_turn ?? 1;
    const gv = game.game_variables || {};

    if (gtype === 'tm') {
      // TM: the whole winter as numbered steps (who does what, and when)
      winterDiv.innerHTML = '<div class="section-title" style="border-color:var(--accent)">❄️ Winter</div><p class="text-muted text-sm">Loading…</p>';
      _tmRenderWinter(winterDiv, game);
    } else {
      // Other games: their winter instructions
      const instructions = _winterInstructions(gtype, turn);
      winterDiv.innerHTML = `
        <div class="section-title" style="border-color:var(--accent)">${gtype === 'ie' ? (gv.great_war ? `The Great War — Turn ${turn}` : `End Phase — Turn ${turn}`) : `❄️ Winter Instructions — Turn ${turn}`}</div>
        <ol class="text-sm" style="margin-left:1.2rem;line-height:1.7">${instructions.map(s => `<li>${s}</li>`).join('')}</ol>`;
    }
    (game.game_type_code === 'tm' && nowHost() || sec).appendChild(winterDiv);      // TM: beside the map, with what is asked now

  }

  if (!cards.length && !isModerator) {
    const empty = el('p', 'text-muted text-sm');
    empty.style.marginTop = '.5rem';
    empty.textContent = 'Hand is empty.';
    sec.appendChild(empty);
  } else if (!isModerator && ['tm', 'ie'].includes(game.game_type_code)) {
    sec.appendChild(_tmHandDock(cards, game));     // TM and IE: the hand as a row of cards
  } else if (!isModerator) {
    for (const inst of cards) sec.appendChild(buildHandCard(inst, game));
  }

  // National Goals live in their own box, below the hand.
  if (isIE) renderIEObjectives(sec, game, isModerator, atWar);
  if (isIE) sec.querySelectorAll(':scope > [data-ie-tail]').forEach(n => sec.appendChild(n));
  shellHand(sec);            // TM and IE: the cards stay in sight at the foot of the page; the rest goes under them

  qs('#ie-ng-winter-btn')?.addEventListener('click', () => _ieNGWinterAction());

  qs('#draw-card-btn')?.addEventListener('click', async () => {
    clearErr('hand-error');
    const deckType = qs('#draw-deck-select').value;
    if (!confirm(`Draw a card from the ${deckType} deck?`)) return;
    try {
      const r = await runRiskyAction(`draw:${deckType}:${activeFaction}`,
        () => CastleAPI.drawCard(currentGameId, deckType, activeFaction),
        { label: `draw ${deckType}` });
      if (r.skipped) return;
      await refreshHand();
    } catch (err) { showErr('hand-error', err.message); }
  });

  qs('#pass-btn')?.addEventListener('click', async () => {
    clearErr('hand-error');
    const _cosEnd = (currentGame || {}).game_type_code === 'cos';
    let once = false;
    if ((currentGame || {}).game_type_code === 'tm') {
      // 11.0: a pass is for one impulse; holding cards, the player may play again when
      // his impulse comes round. He may also pass for the rest of the Action Phase.
      const v = await _choiceDialog({
        title: 'Pass',
        html: `<p>A pass is for this impulse (11.0): holding cards, you may still play one when your impulse comes round again.
          The Action Phase ends when all four players have passed one after the other.</p>
          <p>Or pass for the rest of the Action Phase: CASTLE then skips you (you can still take it back with ↩ Resume).</p>
          <p>Not your impulse yet? CASTLE keeps your decision, tells nobody, and passes for you when your impulse comes.
          Until then you can cancel it (top of the page).</p>`,
        options: [{ label: 'Pass this impulse only', value: 'once', primary: true },
                  { label: 'Pass for the rest of the phase (auto-pass)', value: 'good' }],
      });
      if (!v) return;
      once = v === 'once';
    } else if (!confirm(_cosEnd ? 'End the year? When all six have ended it, the turn advances to the New Year.' : 'Pass your turn?')) return;
    try {
      await CastleAPI.endTurn(currentGameId, activeFaction, { once });   // not his impulse: planned, shown in the top bar
      // Small delay to let the backend commit before reloading.
      await new Promise(r => setTimeout(r, 300));
      await loadGameDetail(currentGameId);
    } catch (err) { showErr('hand-error', err.message); }
  });

  qs('#unpass-btn')?.addEventListener('click', async () => {
    clearErr('hand-error');
    try {
      await CastleAPI.unpass(currentGameId, activeFaction);
      await loadGameDetail(currentGameId);
    } catch (err) { showErr('hand-error', err.message); }
  });

  qs('#advance-turn-btn')?.addEventListener('click', async () => {
    clearErr('hand-error');
    if (!confirm('End the turn for everyone? All players have passed.')) return;
    try {
      const res = await CastleAPI.advanceTurn(currentGameId, activeFaction);
      await loadGameDetail(currentGameId);
    } catch (err) { showErr('hand-error', err.message); }
  });
}

// ── Imperial Elegy panels: Great War & National Goals ──────────────────────────
function renderIEPanels(sec, game, isModerator, atWar) {
  const gv = game.game_variables || {};

  if (atWar) {
    const banner = el('div', 'panel mb');
    banner.style.cssText = 'border-color:#b00020;background:rgba(176,0,32,.08);margin-top:1rem';
    banner.innerHTML = `<div class="section-title" style="border-color:#b00020">⚔️ The Great War — Turn ${gv.war_turn ?? 0} / 5</div>
      <p class="text-sm text-muted" style="margin:0">Main deck closed · draw from the Great War deck · no diplomacy · no automatic deals.</p>`;
    sec.appendChild(banner);
  }

  // IE-1: the sequence of play and the impulse menu (ie-impulse.js); nothing for
  // the players of a game that plays without it
  const seqBox = el('div');
  // the page as one table (tm-shell.js): the impulse's panel in the side column, as TM's
  const slot = document.getElementById('ie-impulse');
  if (slot) { slot.replaceChildren(seqBox); slot.hidden = false; } else sec.appendChild(seqBox);
  renderIeImpulse(seqBox, {
    api: CastleAPI, toast, gameId: currentGameId, faction: activeFaction,
    isModerator, isObserver, reload: () => loadGameDetail(currentGameId), chooseGoal: _ieChooseGoal,
  });

  if (isModerator || isObserver) return;
  const myPlayer = game.players.find(p => p.faction === activeFaction);
  if (!myPlayer) return;

  if (!atWar) {
    const warBox = el('div', 'panel mb');
    warBox.style.cssText = 'border-color:#b00020;margin-top:1rem';
    warBox.innerHTML = `<div class="section-title" style="border-color:#b00020">⚔️ Great War</div>
      <p class="text-sm text-muted" style="margin:.2rem 0 .6rem">Any player may trigger the Great War. This is <strong>irreversible</strong>.</p>
      <button class="btn-secondary btn-sm" id="ie-detonate-btn" style="background:#b00020;color:#fff;border-color:#b00020">⚔️ Detonate the Great War</button>
      <p class="error-msg" id="ie-war-error"></p>`;
    // under the hand and the objectives (the hand's cards right under its title, as TM's)
    sec.appendChild(warBox);
    warBox.dataset.ieTail = '1';
    qs('#ie-detonate-btn', warBox)?.addEventListener('click', () => _ieDetonateFlow());
  }
}

// Objectives box, rendered below the hand. Moderators see every faction's
// objectives; players see only their own.
function renderIEObjectives(sec, game, isModerator, atWar) {
  const box = el('div', 'panel mb');
  box.style.marginTop = '1rem';
  box.innerHTML = `<div class="section-title">🎯 National Goals (Objectives)</div>
    <div id="ie-ng-body"><p class="text-muted text-sm">Loading…</p></div>
    <p class="error-msg" id="ie-ng-error"></p>`;
  sec.appendChild(box);
  if (isModerator) { _renderNGModView(game); return; }
  const myPlayer = game.players.find(p => p.faction === activeFaction);
  if (myPlayer) _renderNGBody(game, myPlayer);
  else qs('#ie-ng-body').innerHTML = '<p class="text-muted text-sm">No objectives.</p>';
}

async function _renderNGModView(game) {
  const body = qs('#ie-ng-body'); if (!body) return;
  const factions = _sortByFactionOrder(game.players.filter(p => p.faction && p.faction !== 'moderator'), game).map(p => p.faction);
  let html = '';
  for (const f of factions) {
    let ng = [];
    try { ng = await CastleAPI.ieNgHand(currentGameId, f); } catch (e) { /* ignore */ }
    const kept = ng.filter(c => c.state === 'in_hand');
    html += `<div style="margin-bottom:.5rem"><span class="faction-${esc(f)}">${esc(f.toUpperCase())}</span> <span class="text-muted text-xs">— ${kept.length} objective(s)</span>`;
    html += kept.map(c => `<div class="pile-card">
        <div style="display:flex;justify-content:space-between;gap:.5rem">
          <span>${esc(_ngLabel(c))}${_ngVpBadge(c.card)}</span>
          <span class="text-muted text-xs">${c.secret ? 'face-down' : 'revealed'}</span>
        </div>
        ${_ngDescHtml(c)}
      </div>`).join('');
    html += '</div>';
  }
  body.innerHTML = html || '<p class="text-muted text-sm">No objectives yet.</p>';
}

const _ngLabel = c => `${c.card.name}${c.card.card_natural_id ? ` (${c.card.card_natural_id})` : ''}`;
// A National Goal's VP are kept in the card's ops_value (a National Goal is
// never played for CP). Shown beside its name wherever it is listed.
const _ngVp = card => (card && card.ops_value > 0) ? card.ops_value : null;
const _ngVpBadge = card => _ngVp(card) ? ` <span class="badge" style="background:#6b3fa0;color:#fff" title="Victory points for this National Goal">${_ngVp(card)} VP</span>` : '';
// A National Goal's rules text. Shown wherever the card itself is listed —
// the name alone doesn't say what the objective actually asks for.
const _ngDescHtml = c => (c.card && c.card.description)
  ? `<div class="pile-card-desc text-xs">${esc(c.card.description)}</div>` : '';

async function _renderNGBody(game, myPlayer) {
  const body = qs('#ie-ng-body'); if (!body) return;
  const turn = game.current_turn || 1;
  const gv = game.game_variables || {};
  const extra = myPlayer.extra_state || {};
  const atWar = !!gv.great_war;

  let ng;
  try { ng = await CastleAPI.ieNgHand(currentGameId, activeFaction); }
  catch (e) { body.innerHTML = `<p class="error-msg">${esc(e.message)}</p>`; return; }

  const pending = ng.filter(c => c.state === 'ng_selecting');
  if (pending.length) {
    body.innerHTML = `<p class="text-sm">You have National Goals drawn and waiting.</p>
      <button class="btn-primary btn-sm" id="ie-ng-resume">Choose your National Goal</button>`;
    qs('#ie-ng-resume', body)?.addEventListener('click', () =>
      // which draw is waiting (IE-022): New Administration's if the turn's choice is made or not due;
      // otherwise the turn's. The server knows (its journal) and says so if a card must go back.
      openNGSelectModal(pending, { newAdmin: !!extra.pending_new_admin
        && ((extra.ng_selected_turns || []).includes(turn) || ![1, 3, 5].includes(turn)) }));
    return;
  }

  const kept = ng.filter(c => c.state === 'in_hand');
  const newAdmin = !!extra.pending_new_admin;

  let html = '';
  if (kept.length) {
    html += '<div class="text-sm text-muted" style="margin-bottom:.4rem">Your objectives — secret until you reveal them, or until the Great War / the end of Turn 7:</div>';
    html += kept.map(c => `<div class="pile-card">
        <div style="display:flex;align-items:center;justify-content:space-between;gap:.5rem">
          <span>${esc(_ngLabel(c))}${_ngVpBadge(c.card)}</span>
          <span style="display:inline-flex;align-items:center;gap:.4rem;flex-shrink:0">
            <span class="text-muted text-xs">${c.secret ? 'face-down' : 'revealed'}</span>
            ${c.secret ? `<button class="btn-ghost btn-sm ng-reveal-btn" data-id="${c.id}" title="Announce to the whole table that you hold this National Goal. The card stays in your hand.">Reveal</button>` : ''}
          </span>
        </div>
        ${_ngDescHtml(c)}
      </div>`).join('');
  } else {
    html += '<p class="text-muted text-sm">No objectives in hand yet.</p>';
  }
  if (newAdmin && !atWar) {
    html += `<button class="btn-secondary btn-sm" id="ie-ng-draw-na" style="margin-top:.5rem">New Administration — redraw a National Goal</button>`;
  }
  body.innerHTML = html;

  qs('#ie-ng-draw-na', body)?.addEventListener('click', () => _ieNGDraw(true));

  // Reveal: the card STAYS in hand as a National Goal — revealing only tells
  // the table (via the journal) that this power holds it. Irreversible.
  body.querySelectorAll('.ng-reveal-btn').forEach(btn => btn.addEventListener('click', async () => {
    const card = kept.find(c => String(c.id) === btn.dataset.id);
    if (!confirm(`Reveal "${card ? card.card.name : 'this National Goal'}" to the whole table?\n\nIt stays in your hand and still counts as your National Goal — everyone will simply know you hold it. This cannot be undone.`)) return;
    btn.disabled = true;
    try {
      await CastleAPI.ieNgReveal(currentGameId, +btn.dataset.id, activeFaction);
      await loadGameDetail(currentGameId);
    } catch (e) { showErr('ie-ng-error', e.message); btn.disabled = false; }
  }));
}

// The sequence panel's "Choose your National Goal": the three drawn already and left (the dialog
// closed), or the draw.
async function _ieChooseGoal() {
  let drawn = [];
  try { drawn = (await CastleAPI.ieNgHand(currentGameId, activeFaction)).filter(c => c.state === 'ng_selecting'); }
  catch (e) { toast(e.message, 'error'); return; }
  if (drawn.length) openNGSelectModal(drawn); else _ieNGWinterAction();
}

// Header "Draw National Goals" button (winter phase, turns 1/3/5).
function _ieNGWinterAction() {
  const turn = (currentGame && currentGame.current_turn) || 1;
  if (turn === 1 && activeFaction === 'germany') {
    openGermanyUnificationChoice();
  } else {
    _ieNGDraw(false);
  }
}

function openGermanyUnificationChoice() {
  const overlay = el('div', 'overlay');
  const box = el('div', 'overlay-box'); box.style.maxWidth = '470px';
  box.innerHTML = `
    <div class="overlay-header"><h3>Germany — Turn 1 National Goal</h3></div>
    <p class="text-sm" style="margin:.4rem 0">Choose how to take your Turn 1 National Goal:</p>
    <div class="flex" style="flex-direction:column;gap:.4rem">
      <button class="btn-primary btn-sm" id="g-unif">Take the Unification (IE-208) — revealed to all</button>
      <button class="btn-secondary btn-sm" id="g-random">Draw 3 at random and keep 1 in secret</button>
    </div>
    <p class="error-msg" id="g-unif-err"></p>
    <div class="flex" style="justify-content:flex-end;margin-top:.6rem"><button class="btn-ghost btn-sm" id="g-cancel">Cancel</button></div>`;
  overlay.appendChild(box); document.body.appendChild(overlay);
  const close = () => overlay.remove();
  qs('#g-cancel', box).addEventListener('click', close);
  qs('#g-unif', box).addEventListener('click', async () => {
    try { await CastleAPI.ieNgTakeUnification(currentGameId, activeFaction); close(); await loadGameDetail(currentGameId); }
    catch (e) { qs('#g-unif-err', box).textContent = e.message; }
  });
  qs('#g-random', box).addEventListener('click', () => { close(); _ieNGDraw(false); });
}

async function _ieNGDraw(newAdmin) {
  try {
    const cards = await CastleAPI.ieNgDraw(currentGameId, newAdmin, activeFaction);
    openNGSelectModal(cards, { newAdmin });
  } catch (e) { showErr('ie-ng-error', e.message); }
}

async function openNGSelectModal(cards, opts = {}) {
  const newAdmin = !!opts.newAdmin;
  let handCards = [];
  if (newAdmin) {
    try { handCards = (await CastleAPI.ieNgHand(currentGameId, activeFaction)).filter(c => c.state === 'in_hand'); }
    catch (e) { /* non-fatal */ }
  }
  // the card: "Then if you have 4 NG cards return one to the deck" (IE-022)
  const mustReturn = newAdmin && handCards.length + 1 >= 4;
  const overlay = el('div', 'overlay');
  const box = el('div', 'overlay-box'); box.style.maxWidth = '520px';
  box.innerHTML = `
    <div class="overlay-header"><h3>🎯 Choose your National Goal</h3></div>
    <p class="text-sm" style="margin:.3rem 0">Pick <strong>1</strong> to keep (secret). The other 2 go back to your deck.</p>
    <div id="ng-pick">${cards.map(c => `
      <label class="pile-card" style="display:flex;gap:.5rem;align-items:flex-start;cursor:pointer">
        <input type="radio" name="ngkeep" value="${c.id}" style="margin-top:.2rem">
        <span><strong>${esc(c.card.name)}</strong>${_ngVpBadge(c.card)} <span class="text-muted text-xs">${esc(c.card.card_natural_id || '')}</span>
        ${c.card.description ? `<br><span class="text-xs text-muted">${esc(c.card.description)}</span>` : ''}</span>
      </label>`).join('')}</div>
    ${newAdmin && mustReturn ? `<hr style="margin:.6rem 0;border:none;border-top:1px solid var(--border)">
      <p class="text-sm" style="margin:.3rem 0"><strong>New Administration:</strong> with this one you would hold 4 National Goals, so return <strong>1</strong> from your hand to the deck.</p>
      <div id="ng-return">${handCards.map(c => `
        <label class="pile-card" style="display:flex;gap:.5rem;align-items:center;cursor:pointer">
          <input type="radio" name="ngret" value="${c.id}"> <span>${esc(c.card.name)} <span class="text-muted text-xs">${esc(c.card.card_natural_id || '')}</span></span>
        </label>`).join('')}</div>` : ''}
    ${newAdmin && !mustReturn ? `<p class="text-xs text-muted" style="margin:.4rem 0 0">New Administration: you hold ${handCards.length} National Goal${handCards.length === 1 ? '' : 's'}, so nothing goes back from your hand (only with 4).</p>` : ''}
    <p class="error-msg" id="ng-modal-err"></p>
    <div class="flex gap-sm" style="justify-content:flex-end;margin-top:.6rem">
      <button class="btn-ghost btn-sm" id="ng-cancel">Cancel</button>
      <button class="btn-primary btn-sm" id="ng-confirm">Keep selected</button>
    </div>`;
  overlay.appendChild(box); document.body.appendChild(overlay);
  const close = () => overlay.remove();
  qs('#ng-cancel', box).addEventListener('click', close);
  qs('#ng-confirm', box).addEventListener('click', async () => {
    const keep = box.querySelector('input[name="ngkeep"]:checked');
    if (!keep) { qs('#ng-modal-err', box).textContent = 'Select a card to keep.'; return; }
    let ret = null;
    if (newAdmin && mustReturn) {
      const r = box.querySelector('input[name="ngret"]:checked');
      if (!r) { qs('#ng-modal-err', box).textContent = 'Select a card to return from your hand.'; return; }
      ret = +r.value;
    }
    try {
      await CastleAPI.ieNgSelect(currentGameId, +keep.value, ret, activeFaction);
      close();
      await loadGameDetail(currentGameId);
    } catch (e) {
      // the redraw of New Administration with 4 in hand: ask which one goes back
      if (!mustReturn && /return one from your hand/.test(e.message || '')) { close(); openNGSelectModal(cards, { newAdmin: true }); return; }
      qs('#ng-modal-err', box).textContent = e.message;
    }
  });
}

async function _ieDetonateFlow() {
  if (!confirm('⚔️ Detonate the GREAT WAR?\n\nThis is IRREVERSIBLE and permanently changes the game.')) return;
  if (!confirm('Are you absolutely sure?\n\nThe main deck will be CLOSED and the Great War deck will open.')) return;
  if (!confirm('FINAL WARNING — there is NO going back.\nDiplomacy ends and automatic card deals stop.\n\nStart the Great War now?')) return;
  const typed = prompt('Type WAR (in capitals) to confirm starting the Great War:');
  if ((typed || '').trim().toUpperCase() !== 'WAR') { alert('Cancelled — confirmation text did not match.'); return; }
  try {
    await CastleAPI.ieDetonateWar(currentGameId, activeFaction);
    await loadGameDetail(currentGameId);
  } catch (e) { showErr('ie-war-error', e.message); }
}

// ── Shown-by-me block: what this player showed, and to whom ─────────────────
// The journal only says that a hand or card was shown; who saw it is here, for
// the player who showed it (and, for every show, in the moderator's panel).
function _shownLine(s) {
  const when = s.at ? new Date(/(Z|[+-]\d\d:\d\d)$/.test(s.at) ? s.at : s.at + 'Z').toLocaleString([], { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }) : '';
  const what = s.show_type === 'hand' ? `full hand (${s.cards.length})` : (s.cards.length === 1 ? 'a card' : `${s.cards.length} cards`);
  return `<div class="pile-card">
    <div class="pile-card-name">T${s.turn}${when ? ` · ${esc(when)}` : ''} — ${s.from_faction ? `<span class="faction-${esc(s.from_faction)}">${esc(s.from_faction.toUpperCase())}</span> ` : ''}${esc(what)} → ${s.to_faction ? `<span class="faction-${esc(s.to_faction)}">${esc(s.to_faction.toUpperCase())}</span>` : '?'}</div>
    <div class="pile-card-desc text-xs text-muted">${s.cards.map(c => esc(c.name) + (c.card_natural_id ? ` (${esc(c.card_natural_id)})` : '')).join(' · ')}</div>
  </div>`;
}
async function renderShownByMeUnderHand(game) {
  const handSec = qs('#hand-section');
  if (!handSec) return;
  document.getElementById('shown-by-me-block')?.remove();
  if (isObserver || !activeFaction || activeFaction === 'moderator') return;
  let shown = [];
  try { shown = await CastleAPI.getShownCards(currentGameId, activeFaction); } catch { return; }
  if (!Array.isArray(shown) || !shown.length) return;
  document.getElementById('shown-by-me-block')?.remove();   // a later render may have got here first
  const block = el('details', 'panel mb');
  block.id = 'shown-by-me-block';
  block.style.marginTop = '.75rem';
  block.innerHTML = `<summary class="section-title" style="cursor:pointer">You showed (${shown.length}): who saw what</summary>${shown.map(_shownLine).join('')}`;
  (shellHandTail() || handSec).appendChild(block);
}
async function openShownCardsModal() {
  let shown = [];
  try { shown = await CastleAPI.getShownCards(currentGameId); } catch (e) { alert(e.message); return; }
  const overlay = el('div', 'overlay');
  const box = el('div', 'overlay-box'); box.style.maxWidth = '640px'; box.style.maxHeight = '85vh'; box.style.overflowY = 'auto';
  box.innerHTML = `<div class="overlay-header"><h3>Shown hands and cards (${shown.length})</h3><button class="btn-ghost btn-sm" id="shown-close">✕</button></div>
    ${shown.length ? shown.map(_shownLine).join('') : '<p class="text-muted text-sm">Nothing has been shown in this game.</p>'}`;
  overlay.appendChild(box); document.body.appendChild(overlay);
  const close = () => overlay.remove();
  qs('#shown-close', box).addEventListener('click', close);
  overlay.addEventListener('click', e => { if (e.target === overlay) close(); });
}

// ── Shown-to-me block (under the player's own hand) ──────────────────────────
async function renderShownToMeUnderHand(game) {
  const handSec = qs('#hand-section');
  if (!handSec) return;
  // Remove any previous render in case we're refreshing.
  document.getElementById('shown-to-me-block')?.remove();
  if (isObserver || !activeFaction) return;
  let shown = [];
  try {
    shown = await CastleAPI.getShownToMe(currentGameId, activeFaction);
  } catch { return; }
  if (!Array.isArray(shown) || !shown.length) return;
  const block = el('div', 'panel mb');
  block.id = 'shown-to-me-block';
  block.style.marginTop = '.75rem';
  let html = `<div class="section-title">Shown to you this turn (${shown.length})</div>`;
  for (const s of shown) {
    const c = s.card || {};
    const fromFac = (s.from_faction || '?').toUpperCase();
    const cpStr = (c.ops_value != null) ? ` <span class="text-muted text-xs">${c.ops_value}ops</span>` : '';
    // A card shown to you keeps its PIP alignment chip — the same information
    // its owner sees in their own hand.
    const alignStr = _pipAlignTag(_pipCardAligned(game, c));
    html += `<div class="pile-card">
      <div class="pile-card-name">
        <span class="faction-${esc(s.from_faction || '')}">${esc(fromFac)}</span>
        → ${esc(c.name || '?')}
        <span class="badge badge-${esc(c.card_type || 'event')}">${esc(c.card_type || 'event')}</span>${cpStr}${alignStr}
        ${c.card_natural_id ? `<span class="text-muted text-xs" style="font-family:monospace;margin-left:.25rem">${esc(c.card_natural_id)}</span>` : ''}
      </div>
      ${c.description ? `<div class="pile-card-desc text-xs">${esc(c.description)}</div>` : ''}
    </div>`;
  }
  block.innerHTML = html;
  (shellHandTail() || handSec).appendChild(block);
}

// ── PIP board / map ─────────────────────────────────────────────────────────
let _pipBoardDef = null;       // cached board definition (shared across games)
let _pipBoardWired = false;    // control bar wired once
let _pipCtrl = null;           // controller returned by PipBoard.render
let _pipMarkers = [];          // current control/status markers for the game
let _pipMarkersVisible = true; // markers layer toggle state
let _pipRenderedGameId = null; // game whose board is currently drawn
let _pipRenderedTurn = null;   // turn the board was last synced at (detects a turn advance)
let _pipSelectedCity = null;   // city chosen in the control bar / by click
let _pipGameId = null;         // active game id (for marker persistence)
let _pipMarkersDirty = false;  // local marker edits not yet confirmed by the server
// Units currently picked up to move: [{idx, count}]. count = how many to move
// from a troop/ship stack (a partial count splits the stack); null → the whole
// unit (leaders, or a full-stack move).
let _pipMoving = null;
// Move category: land units (troops + land leaders) group together; naval units
// (ships + naval leaders) group together. Other markers aren't group-movable.
function _pipMoveCat(m) {
  if (m.kind === 'troops') return 'land';
  if (m.kind === 'ship' || m.kind === 'naval_leader') return 'naval';
  if (m.kind === 'leader') return (m.naval != null && m.mil == null) ? 'naval' : 'land';
  if (m.kind === 'antipope') return 'land';   // the antipope moves like a land leader
  return null;
}

// ── PIP force pool (fixed per-power caps; land = R+M+C combined, ships apart) ──
const PIP_FORCE_POOL = {
  land: {
    byzantium: 46, hre: 46, seljuk: 44, normandy: 34, papacy: 23,
    grey: 28, england: 18, france: 16, hungary: 16, fatimids: 18,
    kievan_rus: 14, venice: 12, poland: 12,
  },
  ships: {
    normandy: 7, byzantium: 6, hre: 5, seljuk: 4, papacy: 2,
    venice: 4, fatimids: 3, kievan_rus: 2,
    hungary: 0, poland: 0, england: 0, france: 0, grey: 0,
  },
  // Plunder markers a power may have on the map at once: Seljuk 4, the other
  // plunder-capable majors 2 (the Papacy never plunders).
  plunder: { seljuk: 4, byzantium: 2, hre: 2, normandy: 2 },
};
const _pipLandCap  = (p) => (p in PIP_FORCE_POOL.land)  ? PIP_FORCE_POOL.land[p]  : Infinity;
const _pipShipCap  = (p) => (p in PIP_FORCE_POOL.ships) ? PIP_FORCE_POOL.ships[p] : 0;
// Ships are counted in squadrons (SQ): 1 ship = 2 SQ, so counts stay even and a
// ship-pool of N means 2N SQ on the map.
const _pipShipCapSQ = (p) => _pipShipCap(p) * 2;
const _pipLandOnMap = (p) => (_pipMarkers || []).filter(m => m.kind === 'troops' && m.power === p).reduce((s, m) => s + (m.count || 0), 0);
const _pipShipsOnMap = (p) => (_pipMarkers || []).filter(m => m.kind === 'ship' && m.power === p).reduce((s, m) => s + (m.count || 0), 0);
// Build room left, in the unit's own denomination (troops: units; ships: SQ).
// Moving units never consumes pool — only building/incrementing does.
const _pipLandRoom  = (p) => _pipLandCap(p) - _pipLandOnMap(p);
const _pipShipRoom  = (p) => _pipShipCapSQ(p) - _pipShipsOnMap(p);
const _pipPlunderCap   = (p) => (p in PIP_FORCE_POOL.plunder) ? PIP_FORCE_POOL.plunder[p] : 0;
const _pipPlunderOnMap = (p) => (_pipMarkers || []).filter(m => m.kind === 'plunder' && m.power === p).length;
const _pipPlunderRoom  = (p) => _pipPlunderCap(p) - _pipPlunderOnMap(p);

// ── PIP counter mix: the physical counters behind each troop stack ─────────
// A stack stays one number (its strength) in pip_markers; the table works out,
// over all of a power's stacks at once, which counters make them, using as
// few as possible, and refuses a build or a split the counters can't make.
// The counters, like the game's: every major power's counters are two-sided,
// regulars on one face and mercenaries on the other at the same value (the
// Seljuks: regulars and cavalry on the 4s, 2s and 1s, their 6s regulars only),
// so regulars and mercenaries draw on one stock, as they share one force
// limit. Powers without mercenaries (minors, independents, England, France)
// have counters with 1 on one face and 2 or 4 on the other. Each mix adds up
// to the power's land force limit and makes the opening deployment (fifteen
// Byzantine and eleven Imperial garrisons of 1) with room to spare.
const PIP_MAJOR_MIX = {   // 6s, 4s, 2s, 1s
  // Byzantium and the Empire share the force limit (46) and the many garrisons of 1
  byzantium: [2, 2, 5, 16], hre: [2, 2, 5, 16], normandy: [2, 2, 4, 6], papacy: [1, 2, 3, 3],
};
function _pipCounterKinds(power) {
  if (power === 'seljuk') return [
    { id: '6', values: [6], n: 2, types: ['R', 'C'] }, { id: '4', values: [4], n: 4, types: ['R', 'C'] },
    { id: '2', values: [2], n: 4, types: ['R', 'C'] }, { id: '1', values: [1], n: 8, types: ['R', 'C'] }];
  if (PIP_MAJOR_MIX[power]) {
    const [a, b, c, d] = PIP_MAJOR_MIX[power];
    return [[6, a], [4, b], [2, c], [1, d]].map(([v, n]) => ({ id: String(v), values: [v], n, types: ['R', 'M'] }));
  }
  const L = _pipLandCap(power);
  if (!isFinite(L)) return null;
  const n4 = Math.floor(L / 6), n2 = Math.ceil((L - 4 * n4) / 2);
  return [{ id: '4|1', values: [4, 1], n: n4, types: ['R'] }, { id: '2|1', values: [2, 1], n: n2, types: ['R'] }];
}
// Counters for a power's stacks ([{t, type}]) from its kinds, fewest counters
// in all: [[{k, v}…] per stack] or null when the counters can't make them.
function _pipFitCounters(stacks, kinds) {
  const order = stacks.map((x, i) => i).sort((a, b) => stacks[b].t - stacks[a].t);
  const memo = new Map();
  function choices(st, av) {
    const slots = [];
    kinds.forEach((k, ki) => { if (k.types.includes(st.type)) k.values.forEach(v => slots.push([ki, v])); });
    const out = [], use = kinds.map(() => 0), cur = [];
    (function rec(i, rem) {
      if (i === slots.length) { if (rem === 0) out.push(cur.slice()); return; }
      const [ki, v] = slots[i];
      for (let c = Math.min(av[ki] - use[ki], Math.floor(rem / v)); c >= 0; c--) {
        use[ki] += c; for (let x = 0; x < c; x++) cur.push([ki, v]);
        rec(i + 1, rem - c * v);
        cur.length -= c; use[ki] -= c;
      }
    })(0, st.t);
    return out;
  }
  function go(j, av) {
    if (j === order.length) return { cost: 0, picks: [] };
    const key = j + '|' + av.join(',');
    if (memo.has(key)) return memo.get(key);
    let best = null;
    for (const o of choices(stacks[order[j]], av)) {
      const av2 = av.slice(); o.forEach(([ki]) => av2[ki]--);
      const sub = go(j + 1, av2);
      if (sub && (!best || o.length + sub.cost < best.cost)) best = { cost: o.length + sub.cost, picks: [o, ...sub.picks] };
    }
    memo.set(key, best);
    return best;
  }
  const res = go(0, kinds.map(k => k.n));
  if (!res) return null;
  const out = new Array(stacks.length);
  order.forEach((i, j) => { out[i] = res.picks[j].map(([ki, v]) => ({ k: kinds[ki].id, v })).sort((a, b) => b.v - a.v); });
  return out;
}
// Counters for every troop stack in `list`: Map(marker → [{k, v}] | null).
const _pipDenomCache = new Map();
function _pipCounterFit(list) {
  const groups = {};
  (list || []).forEach(m => { if (m && m.kind === 'troops' && (m.count || 0) > 0) (groups[m.power] = groups[m.power] || []).push(m); });
  const out = new Map();
  Object.entries(groups).forEach(([power, ms]) => {
    const kinds = _pipCounterKinds(power);
    const stacks = ms.map(m => ({ t: m.count, type: m.ttype }));
    const key = power + ':' + stacks.map(x => x.type + x.t).join(',');
    let fit = _pipDenomCache.get(key);
    if (fit === undefined) {
      fit = kinds ? _pipFitCounters(stacks, kinds) : null;
      // More stacks than the counters can make (e.g. a game set up before the
      // mix): still draw counters, each stack on its own with no stock limit,
      // and flag them as beyond the mix.
      if (!fit) fit = stacks.map(st => { const f = _pipFitCounters([st], (kinds || [{ id: '6', values: [6], types: [st.type] }, { id: '4', values: [4], types: [st.type] }, { id: '2', values: [2], types: [st.type] }, { id: '1', values: [1], types: [st.type] }]).map(k => ({ ...k, n: 99 }))); return f ? Object.assign(f[0], { over: true }) : Object.assign([{ k: '?', v: st.t }], { over: true }); });
      if (_pipDenomCache.size > 400) _pipDenomCache.clear();
      _pipDenomCache.set(key, fit);
    }
    ms.forEach((m, i) => out.set(m, fit[i]));
  });
  return out;
}
// Stacks whose counters go beyond the power's counter mix.
function _pipOverMix(list) {
  const over = new Set();
  _pipCounterFit(list).forEach((c, m) => { if (c && c.over) over.add(m); });
  return over;
}
// The values only: Map(marker → [6, 2, 1] | null).
function _pipDenoms(list) {
  const out = new Map();
  _pipCounterFit(list).forEach((c, m) => out.set(m, c.map(x => x.v)));
  return out;
}
// The marker list as the board draws it: troop stacks carry their counters.
function _pipAnnotate(list) {
  const d = _pipDenoms(list);
  return (list || []).map(m => _pipShow((d.has(m) && d.get(m)) ? { ...m, denoms: d.get(m) } : m));
}
// What a counter shows beyond its own fields (display copies only, never saved):
// Byzantine squadrons carry the Greek Fire once PIP-046 has happened, loaned or not.
function _pipShow(m) {
  return (m && m.kind === 'ship' && m.power === 'byzantium' && _pipFlags().greek_fire) ? { ...m, greekFire: true } : m;
}
// Powers whose stacks the counters can no longer make.
function _pipUnfit(list) {
  const bad = new Set();
  _pipOverMix(list).forEach(m => bad.add(`${_pipPowerLabel(m.power)} land units`));
  return [...bad];
}
const _PIP_TTYPE_LABEL = { R: 'regulars', M: 'mercenaries', C: 'cavalry' };
// Counters of a power not in use on the map (for the pool hint).
function _pipCountersLeft(power) {
  const kinds = _pipCounterKinds(power); if (!kinds) return null;
  if (_pipUnfit(_pipMarkers).includes(`${_pipPowerLabel(power)} land units`)) return 'none: the stacks on the map already need more counters than the mix has';
  const used = {};
  _pipCounterFit(_pipMarkers).forEach((c, m) => { if (m.power === power && !c.over) c.forEach(x => { used[x.k] = (used[x.k] || 0) + 1; }); });
  return kinds.map(k => `${k.id}×${Math.max(0, k.n - (used[k.id] || 0))}`).join(' ');
}

// ── Off-board boxes (under the map, as on the TM map) ─────────────────────
// The Crusade, and one box per Foreign War card (PIP Card Manifest): units
// committed to a war sit on its card. The old numbered boxes are listed only
// while something is still in them.
const _PIP_OFFBOARD = [
  { id: 'crusade',       name: 'Crusade',                   power: 'papacy' },
  { id: 'fw_karakhanid', name: 'Karakhanid War',            power: 'seljuk' },
  { id: 'fw_pechenegs',  name: 'War against the Pechenegs', power: 'byzantium' },
  { id: 'fw_georgia',    name: 'War of Georgia',            power: 'seljuk' },
  { id: 'fw_nizari',     name: 'Nizari Revolts',            power: 'seljuk' },
];
const _PIP_OLD_BOXES = [{ id: 'foreign_war_1', name: 'Foreign War I (old box)' }, { id: 'foreign_war_2', name: 'Foreign War II (old box)' }];
const _pipOffboardById = (id) => _PIP_OFFBOARD.find(b => b.id === id) || _PIP_OLD_BOXES.find(b => b.id === id);

// Merge troop/ship stacks of the same kind at the same place into one flexible
// count; drop empties. Leaders, status and control markers pass through.
function _pipConsolidateMarkers(list) {
  const out = [], seen = {};
  for (const m of (list || [])) {
    if (m && m.kind === 'troops') {
      const k = `t|${m.city}|${m.power}|${m.ttype}`;
      if (k in seen) { out[seen[k]].count = (out[seen[k]].count || 0) + (m.count || 0); continue; }
      seen[k] = out.length; out.push({ ...m });
    } else if (m && m.kind === 'ship') {
      const k = `s|${m.city}|${m.power}|${m.unit || 'SQ'}|${m.loanedTo || ''}`;
      if (k in seen) { out[seen[k]].count = (out[seen[k]].count || 0) + (m.count || 0); continue; }
      seen[k] = out.length; out.push({ ...m });
    } else {
      out.push(m);
    }
  }
  return out.filter(m => !((m.kind === 'troops' || m.kind === 'ship') && (m.count || 0) <= 0));
}
// Major powers a squadron of `ownerPower` may be loaned to. Any owner (majors
// or minors) may loan, but only to a MAJOR, never to itself, and Seljuk and
// Papacy may never loan to each other.
function _pipLoanTargets(ownerPower) {
  let majors = _PIP_MAJORS.filter(p => p !== ownerPower);
  if (ownerPower === 'seljuk') majors = majors.filter(p => p !== 'papacy');
  if (ownerPower === 'papacy') majors = majors.filter(p => p !== 'seljuk');
  return majors;
}
function _pipOpenLoanPicker(ownerPower) {
  const targets = _pipLoanTargets(ownerPower);
  const sw = p => `<span class="pip-swatch" style="background:${esc(_pipBoardDef.powers[p] || '#888')}"></span>`;
  return new Promise(resolve => {
    const overlay = el('div', 'modal-overlay');
    overlay.style.cssText = 'position:fixed;inset:0;background:rgba(0,0,0,.6);z-index:9999;display:flex;align-items:center;justify-content:center';
    const box = el('div', 'card');
    box.style.cssText = 'min-width:260px;max-width:92vw;padding:1rem';
    box.innerHTML = `<div class="section-title" style="margin-bottom:.5rem">Loan this squadron to…</div>
      <div>${targets.map(p => `<button class="btn-primary pip-loan" data-p="${esc(p)}" style="display:block;width:100%;text-align:left;margin:.25rem 0">${sw(p)} ${esc(_pipPowerLabel(p))}</button>`).join('')}</div>
      <div style="margin-top:.5rem;text-align:right"><button class="btn-ghost btn-sm pip-loan-cancel">Cancel</button></div>`;
    overlay.appendChild(box);
    document.body.appendChild(overlay);
    const close = v => { overlay.remove(); resolve(v); };
    box.querySelectorAll('.pip-loan').forEach(b => b.addEventListener('click', () => close(b.dataset.p)));
    box.querySelector('.pip-loan-cancel').addEventListener('click', () => close(null));
    overlay.addEventListener('click', e => { if (e.target === overlay) close(null); });
  });
}
const _PIP_ALL_POWERS = ['seljuk', 'byzantium', 'hre', 'normandy', 'papacy', 'grey', 'france', 'england', 'fatimids', 'hungary', 'poland', 'kievan_rus', 'venice'];

// CM markers exist only for the five major powers (square on keys, hex on
// spaces). Independent (grey) and the minor powers never carry a CM on a key:
// their control is shown by absence. Minor powers can only be picked for a city
// that already has that colour.
const _PIP_MAJORS = ['seljuk', 'byzantium', 'hre', 'normandy', 'papacy'];
const _PIP_MINORS = ['fatimids', 'hungary', 'poland', 'kievan_rus', 'venice'];
// Display-only label for a PIP power. HRE is an acronym, not a word: naive
// capitalisation printed "Hre" across the VP log, the control picker, etc.
const _pipPowerLabel = (p) => p === 'grey' ? 'Independent' : p === 'kievan_rus' ? 'Kievan' : p === 'hre' ? 'HRE' : (p ? p.charAt(0).toUpperCase() + p.slice(1) : p);
// PIP card CSVs use "ere" (Eastern Roman Empire) for Byzantium; the game's
// faction code is "byzantium". Normalise so aligned_faction / home_card_faction
// on the cards resolve to the right power.
const _PIP_FACTION_ALIASES = { ere: 'byzantium' };
const _pipNormFaction = (f) => _PIP_FACTION_ALIASES[f] || f;
// Whether Court Intrigues (PIP-103) is currently on the table — derived from the
// server's active-events list on each load (never persisted in the browser).
let _pipCourtIntriguesActive = false;
// The major a PIP card is aligned to, or null. The CSV has no dedicated
// column — home_card_faction is reused as the alignment field for NON-home
// cards (a home card's home_card_faction is its owner). Only the five majors
// count; minor-power codes never make a card aligned.
function _pipCardAligned(game, c) {
  if (!game || game.game_type_code !== 'pip' || !c) return null;
  const isHome = c.card_type === 'home' || c.is_home_card;
  if (isHome) return null;
  const norm = _pipNormFaction(c.aligned_faction || c.home_card_faction);
  return _PIP_MAJORS.includes(norm) ? norm : null;
}

// Status markers with a fixed colour and no power to choose.
const _PIP_STATUS_KINDS = ['unrest', 'madrasa', 'cathedral', 'plague', 'fortification', 'hospital'];
// The antipope carries its own dedicated colour (no controlling power). Kept in
// sync with ANTIPOPE_COLOR in pip-board.js.
const _PIP_ANTIPOPE_COLOR = '#9b1c31';
// The only leaders that may change side, and only between the HRE and the
// Papacy, during the German Civil War (they defect from the Emperor to the
// Pope, or back). Matched by leader name.
// The three German-Civil-War leaders may change side, and only between the HRE
// and the Papacy. Matched loosely because the same leader shows up under a few
// name forms on the map (e.g. the seed's "Rudolf R" / "Matilda" vs the roster's
// "Rudolf" / "Matilda of Canossa") — this mirrors the regexes the leader
// rotation table already uses to find them.
const _PIP_GCW_DEFECTOR_RE = /rudolf|matilda|otto/i;
const _pipIsGcwDefector = (m) => !!m && m.kind === 'leader'
  && (m.power === 'hre' || m.power === 'papacy')
  && _PIP_GCW_DEFECTOR_RE.test(m.name || '');
// Which powers may raise each unit type when adding a marker. Empty = no power.
function _pipPowersForKind(kind) {
  if (kind === 'C') return ['seljuk'];                                   // cavalry: Seljuks only
  if (kind === 'M') return _PIP_MAJORS.filter(p => p !== 'seljuk');       // mercenaries: majors except Seljuk (not independents/England/France/minors)
  if (kind === 'ship') return _PIP_ALL_POWERS.filter(p => _pipShipCap(p) > 0);   // ships: only powers with a ship pool (no independents / France / England / landlocked minors)
  if (kind === 'plunder') return ['seljuk', 'byzantium', 'hre', 'normandy'];  // plunder: majors except Papacy
  if (_PIP_STATUS_KINDS.includes(kind)) return [];                       // unrest/madrasa/cathedral/plague: no power
  return _PIP_ALL_POWERS.slice();                                        // regulars & leaders: anyone
}

// Military leaders. `from` is the earliest turn a leader can enter (1 = start /
// event / crusade); `tag` flags conditional entry. Ratings: br=battle, cr=command,
// naval for naval leaders. The current ruler is offered too (added at build time).
const PIP_LEADERS = [
  { name: 'Nikephoros',           power: 'byzantium', from: 1, br: 1, cr: 8 },
  { name: 'Gregory P.',           power: 'byzantium', from: 1, br: 0, cr: 6 },
  { name: 'Manuel Boutoumites',   power: 'byzantium', from: 5, br: 0, cr: 6 },
  { name: 'Michael Maurex',       power: 'byzantium', from: 1, naval: 2 },
  { name: 'Matilda of Canossa',   power: 'hre',       from: 1, br: 1, cr: 6 },
  { name: 'Rudolf',               power: 'hre',       from: 1, br: 1, cr: 6 },
  { name: 'Otto of Nordheim',     power: 'hre',       from: 1, br: 1, cr: 6 },
  { name: 'Vratislaus II',        power: 'hre',       from: 2, br: 0, cr: 6 },
  { name: 'Theodoric II',         power: 'hre',       from: 3, br: 0, cr: 6 },
  { name: 'Robert of Flanders',   power: 'hre',       from: 1, br: 0, cr: 6, tag: 'Crusade' },
  { name: 'Robert Guiscard',      power: 'normandy',  from: 1, br: 1, cr: 10, naval: 2 },
  { name: 'Roger of Sicily',      power: 'normandy',  from: 2, br: 0, cr: 6 },
  { name: 'Bohemond of Taranto',  power: 'normandy',  from: 5, br: 1, cr: 8 },
  { name: 'Tancred of Hauteville',power: 'normandy',  from: 1, br: 1, cr: 8, tag: 'Crusade' },
  { name: 'Hermann',              power: 'papacy',    from: 1, br: 0, cr: 6, tag: 'anti-king' },
  { name: 'Chaghri',              power: 'seljuk',    from: 1, br: 0, cr: 6 },
  { name: 'Suleiman',             power: 'seljuk',    from: 2, br: 1, cr: 8 },
  { name: 'Berkyaruq',            power: 'seljuk',    from: 6, br: 0, cr: 6 },
  { name: 'Ghazi Gumushtigin',    power: 'seljuk',    from: 6, br: 0, cr: 6 },
  { name: 'Chaka Bey',            power: 'seljuk',    from: 1, naval: 1, tag: 'Event' },
  { name: 'Boleslaw II',          power: 'poland',    from: 1, br: 1, cr: 8, tag: 'Event' },
  { name: 'Philip I',             power: 'france',    from: 1, br: 0, cr: 10 },
  { name: 'Harold II',            power: 'england',   from: 1, br: 0, cr: 10 },
  { name: 'Harald Hardrada',      power: 'grey',      from: 1, br: 1, cr: 8, tag: 'Event' },
  { name: 'Baldwin',              power: 'france',    from: 1, br: 0, cr: 6, tag: 'Crusade' },
  { name: 'Eustace',              power: 'france',    from: 1, br: 1, cr: 8, tag: 'Crusade' },
  { name: 'Godfrey',              power: 'france',    from: 1, br: 1, cr: 8, tag: 'Crusade' },
  { name: 'Raymond',              power: 'france',    from: 1, br: 0, cr: 6, tag: 'Crusade' },
];
// Leaders selectable for a power in the current turn (current ruler first).
function _pipLeaderOptions(power, turn, game) {
  const t = Math.max(Number(turn) || 1, 1);
  const out = [];
  // Only offer leaders NOT already on the map (so you can re-add one deleted by
  // mistake, or an event-activated leader). Ruler tokens are also kind 'leader'.
  const onMap = new Set((_pipMarkers || []).filter(m => m.kind === 'leader').map(m => (m.name || '').toLowerCase()));
  // The current ruler can take the field — EXCEPT the Papacy, whose ruler IS the
  // Pope, already represented by the Pope token (never a separate field leader).
  if (power !== 'papacy') {
    const rulers = game ? _rulersForGame(game) : null;
    const rk = rulers && rulers[power];
    if (rk && PIP_RULERS[rk] && !onMap.has((PIP_RULERS[rk].name || '').toLowerCase())) {
      const r = PIP_RULERS[rk];
      out.push({ name: r.name, label: `${r.name} (ruler)`, br: r.br, cr: r.cr, naval: null });
    }
  }
  PIP_LEADERS.filter(L => L.power === power && (L.from || 1) <= t && !onMap.has((L.name || '').toLowerCase())).forEach(L =>
    out.push({ name: L.name, label: L.tag ? `${L.name} · ${L.tag}` : L.name, br: L.br, cr: L.cr, naval: L.naval }));
  return out;
}
function _pipPowerOptions(city) {
  const opts = [..._PIP_MAJORS, 'grey'];
  ((city && city.colors) || []).forEach(c => { if (_PIP_MINORS.includes(c) && !opts.includes(c)) opts.push(c); });
  return opts;
}
function _pipCurrentControl(cityId) {
  const m = _pipMarkers.find(x => x.city === cityId && x.kind === 'control');
  if (m) return m.power;
  const city = _pipCityById(cityId);
  // no CM -> controlled by the base map colour (first colour)
  return (city && city.colors && city.colors[0]) || 'grey';
}

// ── PIP Trade board ────────────────────────────────────────────────────────
// Same good → same icon; the background carries the power's colour.
const PIP_GOODS = {
  silk:       { name: 'Silk',       icon: '🧵' },
  spices:     { name: 'Spices',     icon: '🌶️' },
  horses:     { name: 'Horses',     icon: '🐎' },
  weapons:    { name: 'Weapons',    icon: '⚔️' },
  fabrics:    { name: 'Fabrics',    icon: '🧶' },
  glass:      { name: 'Glass',      icon: '🫗' },
  olive_oil:  { name: 'Olive Oil',  icon: '🫒' },
  wine:       { name: 'Wine',       icon: '🍷' },
  ceramics:   { name: 'Ceramics',   icon: '🏺' },
  silver:     { name: 'Silver',     icon: '🥈' },
  iron:       { name: 'Iron',       icon: '🔩' },
  wood:       { name: 'Wood',       icon: '🪵' },
  furs:       { name: 'Furs',       icon: '🦫' },
  wool:       { name: 'Wool',       icon: '🐑' },
  dried_fish: { name: 'Dried Fish', icon: '🐟' },
  perfumes:   { name: 'Perfumes',   icon: '🌸' },
  cotton:     { name: 'Cotton',     icon: '☁️' },
  gold:       { name: 'Gold',       icon: '🪙' },
  ebony:      { name: 'Ebony',      icon: '⬛' },
  salt:       { name: 'Salt',       icon: '🧂' },
  amber:      { name: 'Amber',      icon: '🔶' },
  honey:      { name: 'Honey',      icon: '🍯' },
  wax:        { name: 'Wax',        icon: '🕯️' },
  porcelain:  { name: 'Porcelain',  icon: '🫖' },
};
// [good, turn received]; turn as a number, or 'event' / 'Cluny' when conditional.
const PIP_TRADE_SCHEDULE = {
  seljuk:     [['silk', 1], ['spices', 1], ['horses', 2], ['weapons', 3], ['fabrics', 4]],
  byzantium:  [['fabrics', 1], ['glass', 2], ['olive_oil', 3], ['wine', 4], ['ceramics', 4]],
  hre:        [['silver', 1], ['iron', 1], ['horses', 2], ['wood', 3], ['furs', 4]],
  normandy:   [['wool', 1], ['horses', 2], ['dried_fish', 3], ['furs', 4]],
  papacy:     [['olive_oil', 2], ['wine', 'Cluny']],
  fatimids:   [['spices', 1], ['perfumes', 2], ['cotton', 3], ['gold', 3], ['ebony', 4]],
  hungary:    [['gold', 1], ['silver', 2], ['horses', 3], ['furs', 4], ['salt', 'event']],
  poland:     [['amber', 1], ['furs', 2], ['honey', 3]],
  kievan_rus: [['furs', 1], ['wax', 2], ['honey', 2], ['amber', 4]],
  venice:     [['glass', 1], ['salt', 'event']],
};
const PIP_SILK_ROAD = ['silk', 'porcelain', 'gold'];  // printed good in box 0 of routes 1-3
const _PIP_TRADE_POWERS = ['seljuk', 'byzantium', 'hre', 'normandy', 'papacy', 'fatimids', 'hungary', 'poland', 'kievan_rus', 'venice'];
const _PIP_TRADE_MAJORS = ['seljuk', 'byzantium', 'hre', 'normandy', 'papacy'];
// Silk Road bonuses — each costs 1 forgone VP and is permanent. `unlocksGood`
// turns Porcelain into a good anyone may trade.
const PIP_SILK_BONUSES = [
  { key: 'paper',            name: 'Paper',            effect: '+1 card every turn.' },
  { key: 'arabic_numerals',  name: 'Arabic Numerals',  effect: '+1 die on future trades.' },
  { key: 'chinese_astronomy', name: 'Chinese Astronomy', effect: '+1 to interception and avoid-battle rolls.' },
  { key: 'medicine',         name: 'Medicine',         effect: 'Reduce 1 enemy hit when winning or tying a field battle.' },
  { key: 'porcelain',        name: 'Porcelain',        effect: 'A new good — anyone may trade Porcelain from now on.', unlocksGood: true },
  { key: 'mosaic',           name: 'Mosaic',           effect: '1 Conclave die in future (even for a non-Catholic).' },
];
let _pipTrade = null;
let _pipTradeDirty = false;
let _pipTradeWired = false;
const _pipGoodIcon = (k) => PIP_GOODS[k] ? PIP_GOODS[k].icon : '?';
const _pipGoodName = (k) => PIP_GOODS[k] ? PIP_GOODS[k].name : k;
const _pipPowerColor = (p) => (_pipBoardDef && _pipBoardDef.powers && _pipBoardDef.powers[p]) || '#888';
function _pipInk(hex) {
  const c = (hex || '#888').replace('#', '');
  const r = parseInt(c.slice(0, 2), 16), g = parseInt(c.slice(2, 4), 16), b = parseInt(c.slice(4, 6), 16);
  return (0.299 * r + 0.587 * g + 0.114 * b) > 140 ? '#161616' : '#ffffff';
}
function _pipTradeFromServer(game) {
  const t = (game.game_variables && game.game_variables.pip_trade) || {};
  let routes = (Array.isArray(t.routes) && t.routes.length === 8) ? t.routes : Array.from({ length: 8 }, () => []);
  routes = routes.map(r => (Array.isArray(r) ? r.filter(Boolean) : []));   // left-pack; migrate old 6-cell arrays
  const activated = (t.activated && typeof t.activated === 'object') ? t.activated : {};
  const silk = (t.silk && typeof t.silk === 'object') ? t.silk : {};       // bonus key -> power
  const aw = (t.awards && typeof t.awards === 'object') ? t.awards : {};
  const awards = { two: typeof aw.two === 'number' ? aw.two : 4, one: typeof aw.one === 'number' ? aw.one : 9 };
  const deleted = (t.deleted && typeof t.deleted === 'object') ? t.deleted : {};   // "power:good" → true (permanently removed)
  return { routes, activated, silk, awards, deleted };
}
const _pipGoodDeleted = (power, good) => !!(_pipTrade && _pipTrade.deleted && _pipTrade.deleted[`${power}:${good}`]);
// ── trade helpers / rules ─────────────────────────────────────────────────
const _pipTradeCap = (r) => (r < 3 ? 5 : 6);                    // Silk Road box 0 is the printed good
const _pipRoutePlaced = (r) => _pipTrade.routes[r] || [];
const _pipRoutePowersSet = (r) => new Set(_pipRoutePlaced(r).map(x => x.power));
const _pipRoutePlacedGoods = (r) => new Set(_pipRoutePlaced(r).map(x => x.good));
const _pipRouteAllGoods = (r) => { const s = _pipRoutePlacedGoods(r); if (r < 3) s.add(PIP_SILK_ROAD[r]); return s; };
const _pipPowerEverHas = (power, good) => (PIP_TRADE_SCHEDULE[power] || []).some(([g]) => g === good);
function _pipGoodRouteOf(power, good) { for (let r = 0; r < 8; r++) if (_pipRoutePlaced(r).some(c => c.power === power && c.good === good)) return r; return -1; }
// Which (power → goods) can legally be added to route r right now.
function _pipValidGoodsForRoute(r) {
  const out = {};
  _PIP_TRADE_POWERS.forEach(p => {
    const goods = _pipPowerNowGoods(p, currentGame).filter(g => _pipTradeCanPlace(r, p, g).ok);
    if (goods.length) out[p] = goods;
  });
  return out;
}
function _pipRouteHasValidAdd(r) { return Object.keys(_pipValidGoodsForRoute(r)).length > 0; }
const _pipActivated = (power, good) => !!(_pipTrade.activated && _pipTrade.activated[`${power}:${good}`]);
function _pipIsGoodNow(power, good, when, game) {
  return (typeof when === 'number') ? when <= (game.current_turn || 0) : _pipActivated(power, good);
}
const _pipPorcelainOwner = () => (_pipTrade && _pipTrade.silk && _pipTrade.silk.porcelain) || null;
const _pipPorcelainUnlocked = () => !!_pipPorcelainOwner();
function _pipPowerNowGoods(power, game) {
  const seen = new Set(), out = [];
  (PIP_TRADE_SCHEDULE[power] || []).forEach(([g, when]) => { if (_pipIsGoodNow(power, g, when, game) && !_pipGoodDeleted(power, g) && !seen.has(g)) { seen.add(g); out.push(g); } });
  // Porcelain bonus: the power that claimed it gains Porcelain as a new good.
  if (_pipPorcelainOwner() === power && !_pipGoodDeleted(power, 'porcelain') && !seen.has('porcelain')) out.push('porcelain');
  return out;
}
// Player-Aid trade rules: one marker of a good per power; a route holds ≤6 goods
// from ≤2 powers (1 for the Silk Road); no duplicate good in a route; no partner
// may carry a good another participant holds-or-will-hold; and no power may sit
// in two routes that share a good.
function _pipTradeCanPlace(r, B, X) {
  for (let rr = 0; rr < 8; rr++) for (const c of _pipRoutePlaced(rr)) if (c.power === B && c.good === X)
    return { ok: false, reason: `${_pipPowerLabel(B)} already has ${_pipGoodName(X)} in ${_pipRouteName(rr)}` };
  if (_pipRoutePlaced(r).length >= _pipTradeCap(r)) return { ok: false, reason: `${_pipRouteName(r)} is full` };
  if (_pipRouteAllGoods(r).has(X)) return { ok: false, reason: `${_pipGoodName(X)} is already in ${_pipRouteName(r)}` };
  // Silk Road (routes 0-2) extra rules:
  if (r < 3) {
    // Silk is never traded on the Silk Road — the whole road already carries it
    // (route 0 has it printed), not even on the Porcelain or Gold route.
    if (X === 'silk') return { ok: false, reason: `Silk can't be traded on the Silk Road — ${_pipRouteName(r)} already carries silk` };
    // The power that trades this route's PRINTED good can't add to it: it already
    // has that good here (e.g. the Seljuk owns the printed Silk in route 1, so it
    // can never place on it).
    const printed = PIP_SILK_ROAD[r];
    const printedOwner = (printed === 'porcelain') ? (_pipPorcelainOwner() === B) : _pipPowerEverHas(B, printed);
    if (printedOwner) return { ok: false, reason: `${_pipPowerLabel(B)} already trades ${_pipGoodName(printed)}, printed in ${_pipRouteName(r)}` };
  }
  const after = new Set(_pipRoutePowersSet(r)); after.add(B);
  if (after.size > (r < 3 ? 1 : 2)) return { ok: false, reason: r < 3 ? 'A Silk Road route takes goods from only one power' : 'A route takes goods from at most two powers' };
  for (const c of _pipRoutePlaced(r)) {
    if (c.power === B) continue;
    if (_pipPowerEverHas(B, c.good)) return { ok: false, reason: `${_pipPowerLabel(B)} also trades ${_pipGoodName(c.good)} (placed here by ${_pipPowerLabel(c.power)})` };
    if (_pipPowerEverHas(c.power, X)) return { ok: false, reason: `${_pipPowerLabel(c.power)} also trades ${_pipGoodName(X)}` };
  }
  const goodsAfter = new Set(_pipRoutePlacedGoods(r)); goodsAfter.add(X);
  for (const P of after) for (const g of goodsAfter) for (let r2 = 0; r2 < 8; r2++) {
    if (r2 === r) continue;
    if (_pipRoutePowersSet(r2).has(P) && _pipRoutePlacedGoods(r2).has(g))
      return { ok: false, reason: `${_pipPowerLabel(P)} would be in two routes trading ${_pipGoodName(g)}` };
  }
  return { ok: true };
}
function _pipTradePlace(r, power, good) {
  const v = _pipTradeCanPlace(r, power, good);
  if (!v.ok) { alert(v.reason); return false; }
  _pipTrade.routes[r].push({ power, good });
  // Re-render the whole board (routes + supply) so the good is immediately
  // marked "on Route N" in the goods-by-power panel, not just after a refresh.
  _pipSaveTrade(); renderPipTrade(currentGame);
  _pipLogTrade(`➕ ${_pipGoodName(good)} (${_pipPowerLabel(power)}) → ${_pipRouteName(r)}`);
  return true;
}
function _pipRemoveFromRoute(r, idx) {
  const c = _pipRoutePlaced(r)[idx]; if (!c) return;
  _pipTrade.routes[r].splice(idx, 1);   // keeps the rest left-packed
  _pipSaveTrade(); renderPipTrade(currentGame);
  _pipLogTrade(`➖ ${_pipGoodName(c.good)} (${_pipPowerLabel(c.power)}) removed from ${_pipRouteName(r)}`);
}
function _pipSaveTrade() { _pipPersist('trade').catch(() => {}); }   // three-way-merge save (see _PIP_PANELS)
function _pipLogTrade(text) {
  if (typeof CastleAPI === 'undefined' || !currentGameId) return;
  CastleAPI.postMessage(currentGameId, `🧭 ${text}`, activeFaction || null)
    .then(() => CastleAPI.getLog(currentGameId)).then(renderLog).catch(() => {});
}
function renderPipTrade(game) {
  const section = qs('#pip-trade-section');
  if (!section) return;
  if (!game || game.game_type_code !== 'pip') { section.hidden = true; return; }
  section.hidden = false;
  _pipGameId = game.id;
  if (!_pipTradeWired) {
    _pipTradeWired = true;
    qs('#pip-trade-toggle')?.addEventListener('click', () => {
      const body = qs('#pip-trade-body'), btn = qs('#pip-trade-toggle');
      const hidden = body.style.display === 'none';
      body.style.display = hidden ? '' : 'none';
      btn.textContent = hidden ? 'Hide' : 'Show';
    });
  }
  const server = _pipTradeFromServer(game);
  if (_pipTrade === null || !_pipTradeDirty) { _pipTrade = JSON.parse(JSON.stringify(server)); _pipAdoptBase('trade', game); }
  else if (JSON.stringify(server) === JSON.stringify(_pipTrade)) _pipTradeDirty = false;
  _pipRenderTradeRoutes();
  _pipRenderTradeSupply(game);
  _pipRenderTradeExtras();
}
function _pipRouteName(r) { return r < 3 ? 'Silk Road' : `Route ${r + 1}`; }
function _pipRenderTradeRoutes() {
  const wrap = qs('#pip-trade-routes'); if (!wrap) return;
  let html = '';
  for (let r = 0; r < 8; r++) {
    const isSilk = r < 3, placed = _pipRoutePlaced(r);
    html += `<div class="pip-route"><div class="pip-route-label">${esc(_pipRouteName(r))}${isSilk ? ` <span class="text-muted text-xs">${esc(_pipGoodName(PIP_SILK_ROAD[r]))}</span>` : ''}</div><div class="pip-route-boxes">`;
    const boxes = [];
    if (isSilk) boxes.push(`<div class="pip-trade-box printed" title="Printed: ${esc(_pipGoodName(PIP_SILK_ROAD[r]))}"><span class="pip-good-ico">${_pipGoodIcon(PIP_SILK_ROAD[r])}</span></div>`);
    placed.forEach((c, idx) => {
      const col = _pipPowerColor(c.power);
      boxes.push(`<div class="pip-trade-box filled" style="background:${esc(col)};color:${_pipInk(col)}" data-r="${r}" data-i="${idx}" title="${esc(_pipGoodName(c.good))} · ${esc(_pipPowerLabel(c.power))} — click to remove"><span class="pip-good-ico">${_pipGoodIcon(c.good)}</span></div>`);
    });
    const canAdd = placed.length < _pipTradeCap(r) && _pipRouteHasValidAdd(r);
    while (boxes.length < 6) boxes.push(canAdd
      ? `<div class="pip-trade-box empty" data-r="${r}" title="Add a good">＋</div>`
      : `<div class="pip-trade-box empty locked" title="No good can be added here right now">·</div>`);
    html += boxes.join('') + '</div></div>';
  }
  wrap.innerHTML = html;
  wrap.querySelectorAll('.pip-trade-box.filled').forEach(b => b.addEventListener('click', () => _pipRemoveFromRoute(+b.dataset.r, +b.dataset.i)));
  wrap.querySelectorAll('.pip-trade-box.empty:not(.locked)').forEach(b => b.addEventListener('click', async () => {
    const r = +b.dataset.r;
    const pick = await _pipTradePickGood(r);
    if (pick) _pipTradePlace(r, pick.power, pick.good);
  }));
}
function _pipRenderTradeSupply(game) {
  const wrap = qs('#pip-trade-supply'); if (!wrap) return;
  let html = '<div class="pip-supply-title">Goods by power <span class="text-muted text-xs">— click a good you have now to route it · have now · <span style="opacity:.6">upcoming</span> · goods already on a route are marked</span></div>';
  _PIP_TRADE_POWERS.forEach(p => {
    const col = _pipPowerColor(p), ink = _pipInk(col);
    // The Porcelain Silk Road bonus adds Porcelain as a new good for its owner.
    const entries = (PIP_TRADE_SCHEDULE[p] || []).slice();
    if (_pipPorcelainOwner() === p) entries.push(['porcelain', 'bonus']);
    const chips = entries.map(([good, when]) => {
      const isBonus = when === 'bonus';
      const deleted = _pipGoodDeleted(p, good);
      const now = isBonus ? true : _pipIsGoodNow(p, good, when, game);
      const placedAt = _pipGoodRouteOf(p, good);   // route index this good sits on, or -1
      const onRoute = placedAt >= 0;
      const clickable = now && !onRoute && !deleted;
      const numeric = typeof when === 'number';
      const badge = deleted ? 'removed' : (onRoute ? `on ${_pipRouteName(placedAt)}` : (isBonus ? 'Silk Road bonus' : (numeric ? (now ? '' : `T${when}`) : String(when))));
      const actBtn = (!numeric && !isBonus && !deleted) ? `<button class="pip-good-act" data-p="${esc(p)}" data-g="${esc(good)}" title="${now ? 'Deactivate' : 'Activate'} ${esc(String(when))}">${now ? '✓' : '▶'}</button>` : '';
      // Permanently delete a good (e.g. destroyed by an event) — or restore it.
      const delBtn = `<button class="pip-good-del" data-p="${esc(p)}" data-g="${esc(good)}" title="${deleted ? 'Restore this good' : 'Permanently delete this good'}" aria-label="${deleted ? 'Restore' : 'Delete'} ${esc(_pipGoodName(good))}">${deleted ? '↩' : '<svg viewBox="0 0 10 10" width="8" height="8" aria-hidden="true"><path d="M2 2 L8 8 M8 2 L2 8" stroke="currentColor" stroke-width="1.9" stroke-linecap="round"/></svg>'}</button>`;
      const cls = deleted ? ' deleted' : (onRoute ? ' onroute' : (clickable ? ' clickable' : ' future'));
      const chipStyle = `background:${esc(col)};color:${ink}${deleted ? ';opacity:.45;text-decoration:line-through' : ''}`;
      return `<span class="pip-good-chip${cls}" data-p="${esc(p)}" data-g="${esc(good)}" style="${chipStyle}" title="${esc(_pipGoodName(good))}${badge ? ' · ' + esc(badge) : ''}${clickable ? ' — click to add to a route' : (onRoute ? ' — already placed (click the box on the route to remove)' : '')}"><span class="pip-good-ico">${_pipGoodIcon(good)}</span> ${esc(_pipGoodName(good))}${badge ? ` <span class="pip-good-badge">${esc(badge)}</span>` : ''}${actBtn}${delBtn}</span>`;
    }).join('');
    html += `<div class="pip-supply-row"><span class="pip-supply-power"><span class="pip-swatch" style="background:${esc(col)}"></span>${esc(_pipPowerLabel(p))}</span><div class="pip-supply-goods">${chips}</div></div>`;
  });
  wrap.innerHTML = html;
  wrap.querySelectorAll('.pip-good-chip.clickable').forEach(ch => ch.addEventListener('click', async (e) => {
    if (e.target.closest('.pip-good-act')) return;
    const r = await _pipOpenRoutePicker(ch.dataset.p, ch.dataset.g);
    if (r != null) _pipTradePlace(r, ch.dataset.p, ch.dataset.g);
  }));
  wrap.querySelectorAll('.pip-good-act').forEach(b => b.addEventListener('click', (e) => {
    e.stopPropagation();
    const p = b.dataset.p, g = b.dataset.g, key = `${p}:${g}`;
    _pipTrade.activated = _pipTrade.activated || {};
    const on = !_pipTrade.activated[key];
    if (on) _pipTrade.activated[key] = true; else delete _pipTrade.activated[key];
    _pipSaveTrade(); _pipRenderTradeSupply(game);
    _pipLogTrade(`${on ? '▶ activated' : '⏸ deactivated'} ${_pipGoodName(g)} for ${_pipPowerLabel(p)}`);
  }));
  wrap.querySelectorAll('.pip-good-del').forEach(b => b.addEventListener('click', (e) => {
    e.stopPropagation();
    const p = b.dataset.p, g = b.dataset.g;
    if (_pipGoodDeleted(p, g)) { _pipRestoreGood(p, g); return; }
    if (confirm(`Permanently delete ${_pipGoodName(g)} from ${_pipPowerLabel(p)}? (it leaves the game and any route it's on)`)) _pipDeleteGood(p, g);
  }));
}
function _pipDeleteGood(power, good) {
  _pipTrade.deleted = _pipTrade.deleted || {};
  _pipTrade.deleted[`${power}:${good}`] = true;
  // Also pull it off any route it currently sits on.
  for (let r = 0; r < 8; r++) {
    const arr = _pipTrade.routes[r] || [];
    const idx = arr.findIndex(c => c.power === power && c.good === good);
    if (idx >= 0) arr.splice(idx, 1);
  }
  _pipSaveTrade(); renderPipTrade(currentGame);
  _pipLogTrade(`🗑 ${_pipGoodName(good)} (${_pipPowerLabel(power)}) permanently removed from the game`);
}
function _pipRestoreGood(power, good) {
  if (_pipTrade.deleted) delete _pipTrade.deleted[`${power}:${good}`];
  _pipSaveTrade(); renderPipTrade(currentGame);
  _pipLogTrade(`↩ ${_pipGoodName(good)} (${_pipPowerLabel(power)}) restored to the game`);
}
// Silk Road bonuses (claim per power) + trade VP awards (capped 4×2 VP, 9×1 VP).
function _pipRenderTradeExtras() {
  const wrap = qs('#pip-trade-extras'); if (!wrap) return;
  const swatch = p => `<span class="pip-swatch" style="background:${esc(_pipPowerColor(p))}"></span>`;
  const bonuses = PIP_SILK_BONUSES.map(b => {
    const owner = _pipTrade.silk[b.key];
    return `<div class="pip-silk${owner ? ' taken' : ''}">
      <div class="pip-silk-head"><strong>${esc(b.name)}</strong>${owner ? ` ${swatch(owner)}<span class="text-xs">${esc(_pipPowerLabel(owner))}</span>` : ''}</div>
      <div class="pip-silk-eff text-xs text-muted">${esc(b.effect)}</div>
      <button class="pip-silk-btn" data-k="${esc(b.key)}">${owner ? 'release' : 'claim'}</button>
    </div>`;
  }).join('');
  const aw = _pipTrade.awards;
  wrap.innerHTML = `<div class="pip-supply-title" style="margin-top:.6rem">Silk Road bonuses <span class="text-muted text-xs">— take one in place of a VP award when you win a trade award · permanent</span></div>
    <div class="pip-silk-grid">${bonuses}</div>
    <div class="pip-supply-title" style="margin-top:.6rem">Trade awards <span class="text-muted text-xs">— caps for the game</span></div>
    <div class="pip-award-row">
      <span>2 VP awards left: <strong>${aw.two}</strong>/4</span>
      <button class="pip-award-btn" data-vp="2" ${aw.two <= 0 ? 'disabled' : ''}>Grant 2 VP</button>
      <span style="margin-left:1rem">1 VP awards left: <strong>${aw.one}</strong>/9</span>
      <button class="pip-award-btn" data-vp="1" ${aw.one <= 0 ? 'disabled' : ''}>Grant 1 VP</button>
    </div>`;
  wrap.querySelectorAll('.pip-silk-btn').forEach(b => b.addEventListener('click', () => _pipSilkClaim(b.dataset.k)));
  wrap.querySelectorAll('.pip-award-btn').forEach(b => b.addEventListener('click', () => { if (!b.disabled) _pipGrantAward(+b.dataset.vp); }));
}
function _pipSilkClaim(key) {
  const b = PIP_SILK_BONUSES.find(x => x.key === key);
  if (_pipTrade.silk[key]) {   // release
    const was = _pipTrade.silk[key]; delete _pipTrade.silk[key];
    _pipSaveTrade(); renderPipTrade(currentGame);
    _pipLogTrade(`Silk Road bonus ${b.name} released (was ${_pipPowerLabel(was)})`);
    return;
  }
  _pipPickMajor(`Who claims the ${b.name} bonus?`, p => {
    _pipTrade.silk[key] = p; _pipSaveTrade(); renderPipTrade(currentGame);
    _pipLogTrade(`${_pipPowerLabel(p)} claims the Silk Road bonus ${b.name}${b.unlocksGood ? ' — Porcelain is now tradeable by all' : ''}`);
  });
}
function _pipGrantAward(vp) {
  const key = vp === 2 ? 'two' : 'one';
  if (_pipTrade.awards[key] <= 0) return;
  _pipPickMajor(`Grant a ${vp} VP trade award to…`, p => {
    _pipTrade.awards[key] -= 1; _pipSaveTrade(); renderPipTrade(currentGame);
    if (typeof _pipVpAddItem === 'function' && _pipVp) _pipVpAddItem(p, 'Trade route award', vp);
    _pipLogTrade(`${_pipPowerLabel(p)} gains a ${vp} VP trade award`);
  });
}
function _pipPickMajor(title, cb) {
  const overlay = el('div', 'modal-overlay');
  overlay.style.cssText = 'position:fixed;inset:0;background:rgba(0,0,0,.6);z-index:9999;display:flex;align-items:center;justify-content:center';
  const box = el('div', 'card'); box.style.cssText = 'min-width:280px;max-width:92vw;padding:1rem';
  const sw = p => `<span class="pip-swatch" style="background:${esc(_pipPowerColor(p))}"></span>`;
  box.innerHTML = `<div class="section-title" style="margin-bottom:.5rem">${esc(title)}</div>
    <div>${_PIP_TRADE_MAJORS.map(p => `<button class="btn-primary pip-pm" data-p="${esc(p)}" style="display:block;width:100%;text-align:left;margin:.2rem 0">${sw(p)} ${esc(_pipPowerLabel(p))}</button>`).join('')}</div>
    <div style="margin-top:.5rem;text-align:right"><button class="btn-ghost btn-sm pip-pm-cancel">Cancel</button></div>`;
  overlay.appendChild(box); document.body.appendChild(overlay);
  const close = () => overlay.remove();
  box.querySelectorAll('.pip-pm').forEach(b => b.addEventListener('click', () => { close(); cb(b.dataset.p); }));
  box.querySelector('.pip-pm-cancel').addEventListener('click', close);
  overlay.addEventListener('click', e => { if (e.target === overlay) close(); });
}
// Modal: choose (power, good) that can LEGALLY be added to route r. Powers /
// goods that would be rejected aren't shown; a single valid power skips straight
// to its goods.
function _pipTradePickGood(r) {
  const valid = _pipValidGoodsForRoute(r);        // power -> [good]
  const powers = Object.keys(valid);
  return new Promise(resolve => {
    if (!powers.length) { resolve(null); return; }
    const overlay = el('div', 'modal-overlay');
    overlay.style.cssText = 'position:fixed;inset:0;background:rgba(0,0,0,.6);z-index:9999;display:flex;align-items:center;justify-content:center';
    const box = el('div', 'card');
    box.style.cssText = 'min-width:300px;max-width:92vw;max-height:85vh;overflow:auto;padding:1rem';
    const sw = p => `<span class="pip-swatch" style="background:${esc(_pipPowerColor(p))}"></span>`;
    const goodBtns = (p) => valid[p].map(g => `<button class="btn-primary pip-tp-good" data-p="${esc(p)}" data-g="${esc(g)}" style="margin:.15rem"><span class="pip-good-ico">${_pipGoodIcon(g)}</span> ${esc(_pipGoodName(g))}</button>`).join('');
    const single = powers.length === 1;
    box.innerHTML = `<div class="section-title" style="margin-bottom:.4rem">Add a good → ${esc(_pipRouteName(r))}</div>
      ${single
        ? `<p class="text-muted text-xs" style="margin-bottom:.4rem">${sw(powers[0])} ${esc(_pipPowerLabel(powers[0]))} — pick a good:</p><div id="pip-tp-goods">${goodBtns(powers[0])}</div>`
        : `<p class="text-muted text-xs" style="margin-bottom:.4rem">Pick the power, then one of its goods that can go here.</p>
           <div style="display:flex;flex-wrap:wrap">${powers.map(p => `<button class="btn-secondary pip-tp-power" data-p="${esc(p)}" style="margin:.15rem">${sw(p)} ${esc(_pipPowerLabel(p))}</button>`).join('')}</div>
           <div id="pip-tp-goods" style="margin-top:.5rem"></div>`}
      <div style="margin-top:.6rem;text-align:right"><button class="btn-ghost btn-sm pip-tp-cancel">Cancel</button></div>`;
    overlay.appendChild(box);
    document.body.appendChild(overlay);
    const close = v => { overlay.remove(); resolve(v); };
    const wireGoods = () => box.querySelectorAll('.pip-tp-good').forEach(gb => gb.addEventListener('click', () => close({ power: gb.dataset.p, good: gb.dataset.g })));
    wireGoods();
    box.querySelectorAll('.pip-tp-power').forEach(b => b.addEventListener('click', () => {
      qs('#pip-tp-goods', box).innerHTML = goodBtns(b.dataset.p);
      wireGoods();
    }));
    box.querySelector('.pip-tp-cancel').addEventListener('click', () => close(null));
    overlay.addEventListener('click', e => { if (e.target === overlay) close(null); });
  });
}
// Modal: choose which route to add (power, good) to. Invalid routes are disabled
// with the reason shown on hover.
function _pipOpenRoutePicker(power, good) {
  return new Promise(resolve => {
    const overlay = el('div', 'modal-overlay');
    overlay.style.cssText = 'position:fixed;inset:0;background:rgba(0,0,0,.6);z-index:9999;display:flex;align-items:center;justify-content:center';
    const box = el('div', 'card');
    box.style.cssText = 'min-width:300px;max-width:92vw;max-height:85vh;overflow:auto;padding:1rem';
    let btns = '';
    for (let r = 0; r < 8; r++) {
      const v = _pipTradeCanPlace(r, power, good);
      btns += `<button class="btn-primary pip-rp" data-r="${r}" ${v.ok ? '' : 'disabled'} title="${esc(v.ok ? 'Add here' : v.reason)}" style="display:block;width:100%;text-align:left;margin:.2rem 0${v.ok ? '' : ';opacity:.45'}">${esc(_pipRouteName(r))}${r < 3 ? ` <span class="text-muted text-xs">${esc(_pipGoodName(PIP_SILK_ROAD[r]))}</span>` : ''}${v.ok ? '' : ` <span class="text-muted text-xs">— ${esc(v.reason)}</span>`}</button>`;
    }
    box.innerHTML = `<div class="section-title" style="margin-bottom:.5rem">Add ${_pipGoodIcon(good)} ${esc(_pipGoodName(good))} (${esc(_pipPowerLabel(power))}) to…</div>
      <div>${btns}</div>
      <div style="margin-top:.5rem;text-align:right"><button class="btn-ghost btn-sm pip-rp-cancel">Cancel</button></div>`;
    overlay.appendChild(box);
    document.body.appendChild(overlay);
    const close = v => { overlay.remove(); resolve(v); };
    box.querySelectorAll('.pip-rp').forEach(b => b.addEventListener('click', () => { if (!b.disabled) close(+b.dataset.r); }));
    box.querySelector('.pip-rp-cancel').addEventListener('click', () => close(null));
    overlay.addEventListener('click', e => { if (e.target === overlay) close(null); });
  });
}

// ── PIP Papal reforms (Gregorian Reform) ────────────────────────────────────
// Six lines; each completes after 4 steps (5 boxes, 0→4) at 1 CP per step.
const PIP_REFORMS = [
  { key: 'simony',         name: 'Fighting Simony',  prize: 'Convert 2 archbishops (HRE may add unrest in one)' },
  { key: 'celibacy',       name: 'Clerical Celibacy', prize: '1 VP · convert 1 archbishop' },
  { key: 'authority',      name: 'Papal Authority',  prize: 'Convert 5 archbishops' },
  { key: 'monastic',       name: 'Monastic Reform',  prize: 'May activate Benedictine Abbeys (3 CP each)' },
  { key: 'centralization', name: 'Centralization',   prize: '1 VP · convert 2 archbishops' },
  { key: 'conclaves',      name: 'Papal Conclaves',  prize: '1 VP · the new Conclave procedure' },
];
let _pipReforms = null, _pipReformsDirty = false, _pipReformsWired = false;
function _pipReformsFromServer(game) {
  const s = (game.game_variables && game.game_variables.pip_reforms) || {};
  const out = {}; PIP_REFORMS.forEach(r => { const v = s[r.key]; out[r.key] = (typeof v === 'number') ? Math.max(0, Math.min(4, v)) : 0; });
  return out;
}
function _pipSaveReforms() { _pipPersist('reforms').catch(() => {}); }   // three-way-merge save (see _PIP_PANELS)
function _pipLogReforms(text) {
  if (typeof CastleAPI === 'undefined' || !currentGameId) return;
  CastleAPI.postMessage(currentGameId, `📜 ${text}`, activeFaction || null).then(() => CastleAPI.getLog(currentGameId)).then(renderLog).catch(() => {});
}
function renderPipReforms(game) {
  const section = qs('#pip-reforms-section'); if (!section) return;
  if (!game || game.game_type_code !== 'pip') { section.hidden = true; return; }
  section.hidden = false; _pipGameId = game.id;
  if (!_pipReformsWired) {
    _pipReformsWired = true;
    qs('#pip-reforms-toggle')?.addEventListener('click', () => {
      const body = qs('#pip-reforms-body'), btn = qs('#pip-reforms-toggle');
      const h = body.style.display === 'none'; body.style.display = h ? '' : 'none'; btn.textContent = h ? 'Hide' : 'Show';
    });
  }
  const server = _pipReformsFromServer(game);
  if (_pipReforms === null || !_pipReformsDirty) { _pipReforms = JSON.parse(JSON.stringify(server)); _pipAdoptBase('reforms', game); }
  else if (JSON.stringify(server) === JSON.stringify(_pipReforms)) _pipReformsDirty = false;
  _pipRenderReforms();
}
function _pipReformMove(key, dir) {
  const from = _pipReforms[key], to = from + dir;
  if (to < 0 || to > 4) return;
  _pipReforms[key] = to; _pipSaveReforms(); _pipRenderReforms();
  // The abbeys board unlocks the moment the Monastic Reform line completes, so
  // re-render it here — otherwise its Activate buttons stay locked until a refresh.
  if (key === 'monastic' && typeof _pipRenderAbbeys === 'function') _pipRenderAbbeys(_pipMonasticDone(currentGame));
  const r = PIP_REFORMS.find(x => x.key === key);
  _pipLogReforms(to === 4 ? `${r.name} completed — ${r.prize}` : `${r.name}: step ${to}/4`);
}
function _pipRenderReforms() {
  const wrap = qs('#pip-reforms-body-inner'); if (!wrap) return;
  wrap.innerHTML = PIP_REFORMS.map(r => {
    const pos = _pipReforms[r.key], done = pos >= 4;
    const boxes = [0, 1, 2, 3, 4].map(i =>
      `<div class="pip-reform-box${i === pos ? ' active' : ''}${i === 4 ? ' prize' : ''}" title="${i === 4 ? 'Complete (4 CP)' : (i === 0 ? 'Start' : i + ' CP')}">${i === pos ? '●' : (i === 4 ? '🏆' : i)}</div>`).join('');
    return `<div class="pip-reform-row${done ? ' done' : ''}">
      <div class="pip-reform-name"><strong>${esc(r.name)}</strong></div>
      <button class="pip-reform-btn" data-k="${esc(r.key)}" data-d="-1" ${pos <= 0 ? 'disabled' : ''} title="Retreat">−</button>
      <div class="pip-reform-track">${boxes}</div>
      <button class="pip-reform-btn" data-k="${esc(r.key)}" data-d="1" ${pos >= 4 ? 'disabled' : ''} title="Advance (1 CP)">＋</button>
      <div class="pip-reform-prize${done ? ' won' : ''}"><span class="text-muted text-xs">Prize:</span> ${esc(r.prize)}</div>
    </div>`;
  }).join('');
  wrap.querySelectorAll('.pip-reform-btn[data-k]').forEach(b => b.addEventListener('click', () => { if (!b.disabled) _pipReformMove(b.dataset.k, +b.dataset.d); }));
}

// ── PIP VP center ───────────────────────────────────────────────────────────
const _PIP_VP_MAJ = ['seljuk', 'byzantium', 'hre', 'normandy', 'papacy'];
// Ways to gain VP (Player Aid, pp.15-16). `powers` limits who may claim it.
const PIP_VP_TYPES = [
  { label: 'Trade route award (1 VP)', vp: 1,  powers: _PIP_VP_MAJ },
  { label: 'Trade route award (2 VP)', vp: 2,  powers: _PIP_VP_MAJ },
  { label: 'Pentarchy: 3 sees',        vp: 1,  powers: _PIP_VP_MAJ },
  { label: 'Pentarchy: 4 sees',        vp: 2,  powers: _PIP_VP_MAJ },
  { label: 'Plunder hit',              vp: 1,  powers: ['seljuk', 'byzantium', 'hre', 'normandy'] },
  { label: 'Killing a leader',         vp: 1,  powers: _PIP_VP_MAJ },
  { label: 'Master of the Ionian',     vp: 1,  powers: _PIP_VP_MAJ },
  { label: 'Master of Anatolia',       vp: 1,  powers: ['seljuk', 'byzantium', 'normandy'] },
  { label: 'Chivalry Tournament',      vp: 1,  powers: _PIP_VP_MAJ },
  { label: 'The Court Astrologer',     vp: 1,  powers: _PIP_VP_MAJ },
  { label: 'Defeating a minor at war', vp: 1,  powers: _PIP_VP_MAJ },
  { label: 'Hungarian Home Card',      vp: 1,  powers: _PIP_VP_MAJ },
  { label: 'Venetian Home Card',       vp: 1,  powers: _PIP_VP_MAJ },
  { label: 'Domesday Book',            vp: 3,  powers: ['normandy'] },
  { label: 'Bayeux Tapestry',          vp: 1,  powers: ['normandy'] },
  { label: 'The Pretender Michael',    vp: 1,  powers: ['normandy'] },
  { label: 'Reform: Clerical Celibacy', vp: 1, powers: ['papacy'] },
  { label: 'Reform: Centralization',   vp: 1,  powers: ['papacy'] },
  { label: 'Reform: Papal Conclaves',  vp: 1,  powers: ['papacy'] },
  { label: 'Abbey: Le Bec',            vp: 1,  powers: ['papacy'] },
  { label: 'Abbey: Westminster',       vp: 1,  powers: ['papacy'] },
  { label: 'Abbey: Canterbury tribute', vp: 1, powers: ['papacy'] },
  { label: 'Abbey: Amalfion tribute',  vp: 1,  powers: ['papacy'] },
  { label: 'Holy Prayer',              vp: 1,  powers: ['papacy'] },
  { label: 'Camino de Santiago',       vp: 1,  powers: ['papacy'] },
  { label: 'Crusade',                  vp: 1,  powers: ['papacy'] },
  { label: 'Council of Constantinople', vp: 2, powers: ['papacy'] },
  { label: 'Council of Constantinople', vp: 1, powers: ['byzantium'] },
  { label: 'Benedict X in charge (−1)', vp: -1, powers: ['papacy'] },
  { label: 'All stems HRE-loyal',      vp: 1,  powers: ['hre'] },
  { label: 'Honorius II committed',    vp: 1,  powers: ['hre'] },
  { label: 'Coronation of Henry',      vp: 3,  powers: ['hre'] },
  { label: 'Consolidation of Power',   vp: 1,  powers: ['hre'] },
  { label: 'Anna Komnene',             vp: 1,  powers: ['byzantium'] },
  { label: 'Michael Psellos',          vp: 1,  powers: ['byzantium'] },
  { label: 'Taking Rome (Home Card)',  vp: 1,  powers: ['byzantium'] },
  { label: 'Anatolian Collapse',       vp: 3,  powers: ['seljuk'] },
  { label: 'Caliph (control Jerusalem)', vp: 1, powers: ['seljuk'] },
  { label: 'German Civil War winner',  vp: 3,  powers: ['hre', 'papacy'] },
  { label: 'Foreign War winner',       vp: 1,  powers: ['seljuk', 'byzantium'] },
  // The Seljuk ruler is Muslim and can never be excommunicated.
  { label: 'Ruler excommunicated (−1)', vp: -1, powers: ['byzantium', 'hre', 'normandy', 'papacy'] },
];
let _pipVp = null, _pipVpDirty = false, _pipVpWired = false;
function _pipVpFromServer(game) {
  const gv = game.game_variables || {};
  const store = (gv.pip_vp_store && typeof gv.pip_vp_store === 'object') ? gv.pip_vp_store : {};
  const cm = (gv.pip_card_markers && typeof gv.pip_card_markers === 'object') ? gv.pip_card_markers : {};
  const out = { store: {}, excom: Math.max(0, Math.min(12, gv.pip_excom || 0)), cards: {} };
  _PIP_VP_MAJ.forEach(p => {
    out.store[p] = Array.isArray(store[p]) ? store[p].map(x => ({ label: String(x.label || ''), vp: Number(x.vp) || 0 })) : [];
    out.cards[p] = _pipParseCardMarkers(cm[p]);
  });
  return out;
}
// Card markers are a LIST of individual markers, each with a sign (+1/−1) and an
// optional free-text note — so a +1 and a −1 held at once are visible separately
// (net 0, but each can be removed on its own). Migrates the old numeric format.
function _pipParseCardMarkers(v) {
  if (Array.isArray(v)) {
    return v.map(m => ({ sign: (Number(m.sign) < 0 ? -1 : 1), note: String(m.note || '') }));
  }
  const n = Number(v) || 0, sign = n < 0 ? -1 : 1;
  return Array.from({ length: Math.abs(n) }, () => ({ sign, note: '' }));
}
function _pipCardMarkerNet(power) {
  return (_pipVp.cards[power] || []).reduce((s, m) => s + (m.sign < 0 ? -1 : 1), 0);
}
const _pipFmtNet = (n) => `${n >= 0 ? '+' : '−'}${Math.abs(n)}`;
function _pipSaveVp() { _pipPersist('vp').catch(() => {}); }   // three-way-merge save (see _PIP_PANELS)
function _pipKeysCards(power) {
  const info = _pipVpFor(power, (_pipKeyCounts()[power] || 0));
  if (!info) return 0;
  if (info.autowin) { const t = _PIP_VP_TABLE[power]; return t[t.length - 1][0]; }
  return info.cards;
}
function _pipRulerBonus(power) {
  const eff = (typeof _effectiveRuler === 'function') ? _effectiveRuler(currentGame, power) : null;
  return (eff && typeof eff.bonus_cards === 'number') ? eff.bonus_cards : 0;
}
function _pipHandSize(power) {
  return Math.max(0, _pipKeysCards(power) + _pipRulerBonus(power) + _pipCardMarkerNet(power));
}
// PIP's hand sizes are the server's (deck_engine._pip_hand_size, worked out at
// the deal; a browser's are ignored): nothing to send.
function _pipPushHand() { /* nothing to send */ }
function _pipCardMarkerAdd(power, sign) {
  (_pipVp.cards[power] = _pipVp.cards[power] || []).push({ sign: sign < 0 ? -1 : 1, note: '' });
  _pipSaveVp(); _pipRenderVp(); _pipPushHand();
  _pipLogVp(`${_pipPowerLabel(power)} added a ${sign < 0 ? '−1' : '+1'} card marker (net ${_pipFmtNet(_pipCardMarkerNet(power))})`);
}
// PIP-037 Ruler Falls Ill (−1 card marker + admin 0 this turn) is applied by the
// server when the card is played as an event (deck_engine._pip_apply_ruler_falls_ill).
function _pipCardMarkerRemove(power, idx) {
  const arr = _pipVp.cards[power] || [], m = arr[idx]; if (!m) return;
  arr.splice(idx, 1);
  _pipSaveVp(); _pipRenderVp(); _pipPushHand();
  _pipLogVp(`${_pipPowerLabel(power)} removed a ${m.sign < 0 ? '−1' : '+1'} card marker${m.note ? ` (${m.note})` : ''} (net ${_pipFmtNet(_pipCardMarkerNet(power))})`);
}
function _pipCardMarkerNote(power, idx, note) {
  const arr = _pipVp.cards[power] || []; if (!arr[idx]) return;
  arr[idx].note = note;
  _pipSaveVp();   // persist only — no re-render, so the text field keeps focus
}
// Norman VP: +1 per fortress Normandy controls (max 9). A fortress is either
// printed on the board, or a circular space turned into one by a built
// fortification (e.g. Caen). A fortification on a KEY doesn't make it a
// fortress — the key already scores as a key.
function _pipFortressCount() {
  if (!_pipBoardDef) return 0;
  const fortified = new Set((_pipMarkers || []).filter(m => m && m.kind === 'fortification').map(m => m.city));
  let n = 0;
  (_pipBoardDef.cities || []).forEach(c => {
    const isFortress = c.shape === 'fortress' || ((c.shape || 'space') === 'space' && fortified.has(c.id));
    if (isFortress && _pipCurrentControl(c.id) === 'normandy') n++;
  });
  return Math.min(9, n);
}
// Cathedrals: 1 VP each to whoever controls its space, counted from the map
// (the 'Cathedral controlled' entries added by hand before are no longer counted).
const _PIP_CATHEDRAL_MANUAL = 'Cathedral controlled';
function _pipCathedralSpaces(power) {
  if (!_pipBoardDef) return [];
  const ids = new Set((_pipBoardDef.cities || []).map(c => c.id));
  return [...new Set((_pipMarkers || []).filter(m => m && m.kind === 'cathedral' && ids.has(m.city)).map(m => m.city))]
    .filter(c => _pipCurrentControl(c) === power);
}
function _pipCathedralVp(power) { return _pipCathedralSpaces(power).length; }
function _pipKeysVp(power) {
  const info = _pipVpFor(power, (_pipKeyCounts()[power] || 0));
  if (!info) return 0;
  if (info.autowin) { const t = _PIP_VP_TABLE[power]; return t[t.length - 1][1]; }
  return info.vp;
}
function _pipStoreSum(power) { return (_pipVp.store[power] || []).reduce((s, x) => s + (x.label === _PIP_CATHEDRAL_MANUAL ? 0 : (Number(x.vp) || 0)), 0); }
function _pipTotalVp(power) {
  return _pipKeysVp(power) + (power === 'normandy' ? _pipFortressCount() : 0) + (power === 'papacy' ? _pipVp.excom : 0) + _pipCathedralVp(power) + _pipStoreSum(power);
}
const _pipMapLoaded = () => Array.isArray(_pipMarkers) && !!_pipBoardDef && _pipRenderedGameId === currentGame?.id;
// The VP are the server's (backend castle/pip_vp.py works them out after every
// change, as _pipTotalVp does, and journals 'VP from the map'): the browser
// only shows them. Kept as a no-op so its callers stay as they are.
function _pipPushVp() { return []; }
function renderPipVp(game) {
  const section = qs('#pip-vp-section'); if (!section) return;
  if (!game || game.game_type_code !== 'pip') { section.hidden = true; return; }
  section.hidden = false; _pipGameId = game.id;
  if (!_pipVpWired) {
    _pipVpWired = true;
    qs('#pip-vp-toggle')?.addEventListener('click', () => { const b = qs('#pip-vp-body'), bt = qs('#pip-vp-toggle'); const h = b.style.display === 'none'; b.style.display = h ? '' : 'none'; bt.textContent = h ? 'Hide' : 'Show'; });
  }
  const server = _pipVpFromServer(game);
  if (_pipVp === null || !_pipVpDirty) { _pipVp = JSON.parse(JSON.stringify(server)); _pipAdoptBase('vp', game); }
  else if (JSON.stringify(server) === JSON.stringify(_pipVp)) _pipVpDirty = false;
  _pipRenderVp();
  _pipPushVp();
  _pipPushHand();
}
function _pipExcomAdj(d) {
  const before = _pipVp.excom;
  _pipVp.excom = Math.max(0, Math.min(12, _pipVp.excom + d));
  if (_pipVp.excom === before) return;   // clamped at 0/12 — no change to log
  _pipSaveVp(); _pipRenderVp(); _pipPushVp();
  _pipLogVp(`Papacy excommunications ${d > 0 ? 'rise' : 'fall'} ${before} → ${_pipVp.excom} (of 12)`);
}
function _pipVpAddItem(power, label, vp) {
  (_pipVp.store[power] = _pipVp.store[power] || []).push({ label, vp });
  _pipSaveVp(); _pipRenderVp(); _pipPushVp();
  _pipLogVp(`${_pipPowerLabel(power)} ${_pipFmtNet(vp)} VP — ${label}`);
}
function _pipVpRemoveItem(power, idx) {
  const it = (_pipVp.store[power] || [])[idx]; if (!it) return;
  _pipVp.store[power].splice(idx, 1);
  _pipSaveVp(); _pipRenderVp(); _pipPushVp();
  _pipLogVp(`${_pipPowerLabel(power)} VP entry removed (${_pipFmtNet(it.vp)} VP) — ${it.label}`);
}
function _pipLogVp(t) { if (typeof CastleAPI === 'undefined' || !currentGameId) return; CastleAPI.postMessage(currentGameId, `⭐ ${t}`, activeFaction || null).then(() => CastleAPI.getLog(currentGameId)).then(renderLog).catch(() => {}); }
// PIP-104 Chivalry Tournament: each power may discard 1 card + roll a die; die +
// card CP = total; highest total wins 1 VP (ties → all tied powers win). For each
// power you PICK the card it discards from that power's own hand (its real CP is
// used and the card is actually discarded); the die rolls when you pick.
// Open a picker on a faction's hand → resolves {instId, cp, name} | {no discard} | undefined(cancel).
function _pipPickDiscardCard(faction) {
  return CastleAPI.getHand(currentGameId, faction).then(hand => new Promise(resolve => {
    const cards = (hand || []).filter(i => i.card);
    const ov = el('div', 'modal-overlay');
    ov.style.cssText = 'position:fixed;inset:0;background:rgba(0,0,0,.6);z-index:10001;display:flex;align-items:center;justify-content:center';
    const bx = el('div', 'card'); bx.style.cssText = 'min-width:300px;max-width:92vw;max-height:80vh;overflow:auto;padding:1rem';
    bx.innerHTML = `<div class="section-title" style="margin-bottom:.4rem">${esc(_pipPowerLabel(faction))} — pick the card to discard</div>`
      + (cards.length ? cards.map(i => `<button class="btn-secondary pip-ctp" data-id="${i.id}" data-cp="${i.card.ops_value}" data-name="${esc(i.card.name)}" style="display:block;width:100%;text-align:left;margin:.2rem 0">${esc(i.card.name)}${_pipAlignFor(i.card)} <span class="text-muted text-xs">(${i.card.ops_value} CP · ${esc(i.card.card_natural_id || '')})</span></button>`).join('') : '<p class="text-muted text-sm">Hand is empty.</p>')
      + `<div style="margin-top:.5rem;text-align:right"><button class="btn-ghost btn-sm pip-ctp-none">Take part, no discard</button> <button class="btn-ghost btn-sm pip-ctp-cancel">Cancel</button></div>`;
    ov.appendChild(bx); document.body.appendChild(ov);
    const done = v => { ov.remove(); resolve(v); };
    bx.querySelectorAll('.pip-ctp').forEach(b => b.addEventListener('click', () => done({ instId: +b.dataset.id, cp: +b.dataset.cp, name: b.dataset.name })));
    bx.querySelector('.pip-ctp-none').addEventListener('click', () => done({ instId: null, cp: 0, name: '(no discard)' }));
    bx.querySelector('.pip-ctp-cancel').addEventListener('click', () => done(undefined));
    ov.addEventListener('click', e => { if (e.target === ov) done(undefined); });
  })).catch(e => { alert(`Can't read ${_pipPowerLabel(faction)}'s hand (${e.message}). Only the moderator or that player can pick its discard.`); return undefined; });
}
// Start the Chivalry Tournament phase (called when PIP-104 is played as event).
function _pipStartChivalry() {
  if (typeof CastleAPI === 'undefined' || !currentGameId) return;
  CastleAPI.pipChivalryStart(currentGameId)
    .then(() => loadGameDetail(currentGameId))
    .catch(e => alert(e.message || 'Could not start the Chivalry Tournament'));
}
// The phase panel: each faction OWNER commits its own choice (a card from its own
// hand, or decline). It resolves on the backend once every present major has
// decided — the moderator never takes part.
function renderPipChivalry(game) {
  const section = qs('#pip-chivalry-section'); if (!section) return;
  const con = game && game.game_variables && game.game_variables.pip_chivalry;
  if (!game || game.game_type_code !== 'pip' || !con || !con.active) { section.hidden = true; section.innerHTML = ''; return; }
  section.hidden = false;
  const present = _PIP_VP_MAJ.filter(f => (game.players || []).some(p => p.faction === f && p.status === 'confirmed'));
  const subs = con.submissions || {};
  const chips = present.map(f => `<span class="pip-edict-chip ${subs[f] ? 'done' : 'wait'}">${subs[f] ? '✓' : '⏳'} ${_facLabel(f)}</span>`).join('');
  const remaining = present.filter(f => !subs[f]).length;
  const mine = present.includes(activeFaction);
  let action;
  if (mine) {
    const done = !!subs[activeFaction];
    action = `<div class="pip-turn1-actions" style="margin-top:.4rem">
      <button class="btn-primary btn-sm" id="pip-chiv-card">${done ? 'Change your discard' : 'Discard a card & roll'}</button>
      <button class="btn-secondary btn-sm" id="pip-chiv-decline">Don't participate</button>
      ${done ? '<span class="text-muted text-xs" style="margin-left:.4rem">committed ✓ — you can still change until all are in</span>' : ''}
    </div>`;
  } else {
    action = `<div class="text-muted text-sm" style="margin-top:.4rem">Waiting for the major powers to choose…</div>`;
  }
  section.innerHTML = `<div class="pip-board-head"><strong>🏆 Chivalry Tournament</strong><span class="text-muted text-xs">— each major may discard 1 card &amp; roll; die + CP; highest wins 1 VP (ties all win) · owners only, not the moderator</span></div>
    <div class="pip-turn1-body"><div class="pip-edict-status">${chips}</div>
    <div class="text-muted text-xs" style="margin:.35rem 0">${remaining} still to decide (secret until all are in).</div>${action}</div>`;
  qs('#pip-chiv-card', section)?.addEventListener('click', async () => {
    const res = await _pipPickDiscardCard(activeFaction);
    if (res === undefined) return;
    try { await CastleAPI.pipChivalrySubmit(game.id, activeFaction, res.instId ? 'card' : 'decline', res.instId || null); await loadGameDetail(game.id); }
    catch (e) { alert(e.message); }
  });
  qs('#pip-chiv-decline', section)?.addEventListener('click', async () => {
    try { await CastleAPI.pipChivalrySubmit(game.id, activeFaction, 'decline', null); await loadGameDetail(game.id); }
    catch (e) { alert(e.message); }
  });
}
function _pipRenderVp() {
  const wrap = qs('#pip-vp-body-inner'); if (!wrap) return;
  const sw = p => `<span class="pip-swatch" style="background:${esc(_pipPowerColor(p))}"></span>`;
  wrap.innerHTML = '<div class="pip-vp-grid">' + _PIP_VP_MAJ.map(p => {
    const keys = _pipKeysVp(p), total = _pipTotalVp(p);
    let lines = `<div class="pip-vp-line"><span>Keys VP</span><span>${keys}</span></div>`;
    if (p === 'byzantium') lines += `<div class="pip-vp-line pip-gf ${_pipFlags().greek_fire ? 'on' : ''}"><span title="PIP-046: Byzantine squadrons also hit on a 4, even when loaned; not other powers' units loaned to Byzantium">🔥 Greek Fire <button class="pip-gf-btn" title="${_pipFlags().greek_fire ? 'Take the marker off the card' : 'Put the marker on the card (PIP-046)'}">${_pipFlags().greek_fire ? '✕' : '＋'}</button></span><span>${_pipFlags().greek_fire ? 'squadrons hit on 4+' : 'not yet'}</span></div>`;
    if (p === 'normandy') lines += `<div class="pip-vp-line"><span>Fortresses <span class="text-muted text-xs">(from map)</span></span><span>${_pipFortressCount()} / 9</span></div>`;
    if (p === 'papacy') lines += `<div class="pip-vp-line"><span>Excommunications <button class="pip-vp-ex" data-d="-1">−</button> <button class="pip-vp-ex" data-d="1">＋</button></span><span>${_pipVp.excom} / 12</span></div><div class="pip-vp-line text-muted text-xs" style="justify-content:flex-start"><span>The Schism (excommunicating the Patriarch of Constantinople) does not count here — no VP.</span></div>`;
    { const cs = _pipCathedralSpaces(p); if (cs.length) lines += `<div class="pip-vp-line"><span title="${esc(cs.map(c => (_pipCityById(c) || {}).name || c).join(', '))}">⛪ Cathedrals <span class="text-muted text-xs">(from map)</span></span><span>${cs.length}</span></div>`; }
    (_pipVp.store[p] || []).forEach((it, i) => {
      if (it.label === _PIP_CATHEDRAL_MANUAL) { lines += `<div class="pip-vp-line item text-muted"><span><s>${esc(it.label)}</s> <span class="text-xs">now counted from the map, not added</span> <button class="pip-vp-del" data-p="${esc(p)}" data-i="${i}" title="Remove">✕</button></span><span>0</span></div>`; return; }
      lines += `<div class="pip-vp-line item"><span>${esc(it.label)} <button class="pip-vp-del" data-p="${esc(p)}" data-i="${i}" title="Remove">✕</button></span><span><input class="pip-vp-amt" data-p="${esc(p)}" data-i="${i}" type="number" value="${it.vp}" /></span></div>`;
    });
    const cmArr = _pipVp.cards[p] || [], net = _pipCardMarkerNet(p), kc = _pipKeysCards(p), rb = _pipRulerBonus(p), hand = _pipHandSize(p);
    const plusN = cmArr.filter(m => m.sign > 0).length, minusN = cmArr.filter(m => m.sign < 0).length;
    const cmRows = cmArr.map((m, i) =>
      `<div class="pip-cm-row ${m.sign < 0 ? 'minus' : 'plus'}"><span class="pip-cm-sign">${m.sign < 0 ? '−1' : '+1'}</span><input class="pip-cm-note" data-p="${esc(p)}" data-i="${i}" type="text" placeholder="reason (optional)…" value="${esc(m.note || '')}" /><button class="pip-cm-del" data-p="${esc(p)}" data-i="${i}" title="Remove this marker">✕</button></div>`).join('');
    return `<div class="pip-vp-card">
      <div class="pip-vp-head">${sw(p)}<strong>${esc(_pipPowerLabel(p))}</strong><span class="pip-vp-total">${total} VP</span></div>
      <div class="pip-vp-lines">${lines}</div>
      <button class="pip-vp-add" data-p="${esc(p)}">＋ Add VP</button>
      <div class="pip-vp-cardsrow">
        <span>Card markers <span class="text-muted text-xs">(net ${_pipFmtNet(net)} · ${plusN}×+1, ${minusN}×−1)</span></span>
        <span><button class="pip-vp-cm" data-p="${esc(p)}" data-d="1">＋1</button> <button class="pip-vp-cm" data-p="${esc(p)}" data-d="-1">−1</button></span>
      </div>
      <div class="pip-cm-list">${cmRows || '<span class="text-muted text-xs">no card markers</span>'}</div>
      <div class="pip-vp-hand text-xs text-muted">Cards next turn: ${kc} keys ${rb >= 0 ? '+' : ''}${rb} ruler ${_pipFmtNet(net)} markers = <strong>${hand}</strong></div>
    </div>`;
  }).join('') + '</div>';
  wrap.querySelectorAll('.pip-vp-ex').forEach(b => b.addEventListener('click', () => _pipExcomAdj(+b.dataset.d)));
  wrap.querySelectorAll('.pip-gf-btn').forEach(b => b.addEventListener('click', () => _pipSetGreekFire(!_pipFlags().greek_fire)));
  wrap.querySelectorAll('.pip-vp-cm').forEach(b => b.addEventListener('click', () => _pipCardMarkerAdd(b.dataset.p, +b.dataset.d)));
  wrap.querySelectorAll('.pip-cm-del').forEach(b => b.addEventListener('click', () => _pipCardMarkerRemove(b.dataset.p, +b.dataset.i)));
  wrap.querySelectorAll('.pip-cm-note').forEach(inp => inp.addEventListener('change', () => _pipCardMarkerNote(inp.dataset.p, +inp.dataset.i, inp.value)));
  wrap.querySelectorAll('.pip-vp-del').forEach(b => b.addEventListener('click', () => _pipVpRemoveItem(b.dataset.p, +b.dataset.i)));
  wrap.querySelectorAll('.pip-vp-add').forEach(b => b.addEventListener('click', () => _pipOpenVpPicker(b.dataset.p)));
  wrap.querySelectorAll('.pip-vp-amt').forEach(inp => inp.addEventListener('change', () => {
    const p = inp.dataset.p, i = +inp.dataset.i, v = parseInt(inp.value) || 0;
    if (_pipVp.store[p] && _pipVp.store[p][i]) { _pipVp.store[p][i].vp = v; _pipSaveVp(); _pipRenderVp(); _pipPushVp(); }
  }));
}
function _pipOpenVpPicker(power) {
  const types = PIP_VP_TYPES.filter(t => t.powers.includes(power));
  const overlay = el('div', 'modal-overlay');
  overlay.style.cssText = 'position:fixed;inset:0;background:rgba(0,0,0,.6);z-index:9999;display:flex;align-items:center;justify-content:center';
  const box = el('div', 'card'); box.style.cssText = 'min-width:300px;max-width:92vw;max-height:85vh;overflow:auto;padding:1rem';
  box.innerHTML = `<div class="section-title" style="margin-bottom:.5rem">Add VP → ${esc(_pipPowerLabel(power))}</div>
    <div>${types.map((t, i) => `<button class="btn-primary pip-vpp" data-i="${i}" style="display:block;width:100%;text-align:left;margin:.2rem 0">${esc(t.label)} <span class="text-muted text-xs">(${_pipFmtNet(t.vp)} VP)</span></button>`).join('')}</div>
    <div style="margin-top:.5rem;text-align:right"><button class="btn-ghost btn-sm pip-vpp-cancel">Cancel</button></div>`;
  overlay.appendChild(box); document.body.appendChild(overlay);
  const close = () => overlay.remove();
  box.querySelectorAll('.pip-vpp').forEach(b => b.addEventListener('click', () => { const t = types[+b.dataset.i]; close(); _pipVpAddItem(power, t.label, t.vp); }));
  box.querySelector('.pip-vpp-cancel').addEventListener('click', close);
  overlay.addEventListener('click', e => { if (e.target === overlay) close(); });
}

// ── PIP Minor powers (diplomacy) ────────────────────────────────────────────
// NOTE: init influence positions and the ACT/DE split are a BEST GUESS from the
// board image — confirm/adjust per minor. Tie-break order = act[] then deact[].
const PIP_MINOR_MAJ = ['seljuk', 'byzantium', 'hre', 'normandy', 'papacy'];
const PIP_MINORS = [
  { key: 'fatimids',   name: 'Fatimids',    color: '#f25fb5', act: ['seljuk', 'normandy', 'byzantium'], deact: ['hre', 'papacy'],       init: { seljuk: 0, byzantium: 0, hre: 1, normandy: 0, papacy: 2 } },
  { key: 'hungary',    name: 'Hungary',     color: '#9ad36a', act: ['hre', 'papacy', 'byzantium'],      deact: ['seljuk', 'normandy'],  init: { seljuk: 2, byzantium: 0, hre: 0, normandy: 0, papacy: 1 } },
  { key: 'poland',     name: 'Poland',      color: '#e9e9e9', act: ['hre', 'papacy', 'normandy'],       deact: ['byzantium', 'seljuk'], init: { seljuk: 1, byzantium: 0, hre: 2, normandy: 0, papacy: 0 }, note: '+1 to the power that controls Hungary' },
  { key: 'venice',     name: 'Venice',      color: '#f5871f', act: ['hre', 'papacy', 'byzantium'],      deact: ['normandy', 'seljuk'],  init: { seljuk: 0, byzantium: 1, hre: 0, normandy: 2, papacy: 0 } },
  { key: 'kievan_rus', name: 'Kievan Rus',  color: '#2ec4d6', act: ['byzantium', 'normandy', 'seljuk'], deact: ['hre', 'papacy'],       init: { seljuk: 0, byzantium: 3, hre: 1, normandy: 2, papacy: 0 } },
];
let _pipMinors = null, _pipMinorsDirty = false, _pipMinorsWired = false;
function _pipMinorsFromServer(game) {
  const s = (game.game_variables && game.game_variables.pip_minors) || {};
  const out = {};
  PIP_MINORS.forEach(m => {
    const src = s[m.key] || {};
    const infl = {}; PIP_MINOR_MAJ.forEach(p => infl[p] = (src.infl && typeof src.infl[p] === 'number') ? src.infl[p] : m.init[p]);
    const control = (typeof src.control === 'string' && PIP_MINOR_MAJ.includes(src.control)) ? src.control : null;
    out[m.key] = { infl, resolved: !!src.resolved, control, init: m.init };
  });
  return out;
}
function _pipSaveMinors() { _pipPersist('minors').catch(() => {}); }   // three-way-merge save (see _PIP_PANELS)
function _pipLogMinors(t) { if (typeof CastleAPI === 'undefined' || !currentGameId) return; CastleAPI.postMessage(currentGameId, `🤝 ${t}`, activeFaction || null).then(() => CastleAPI.getLog(currentGameId)).then(renderLog).catch(() => {}); }
function renderPipMinors(game) {
  const section = qs('#pip-minors-section'); if (!section) return;
  if (!game || game.game_type_code !== 'pip') { section.hidden = true; return; }
  section.hidden = false; _pipGameId = game.id;
  if (!_pipMinorsWired) {
    _pipMinorsWired = true;
    qs('#pip-minors-toggle')?.addEventListener('click', () => { const b = qs('#pip-minors-body'), bt = qs('#pip-minors-toggle'); const h = b.style.display === 'none'; b.style.display = h ? '' : 'none'; bt.textContent = h ? 'Hide' : 'Show'; });
  }
  const server = _pipMinorsFromServer(game);
  if (_pipMinors === null || !_pipMinorsDirty) { _pipMinors = JSON.parse(JSON.stringify(server)); _pipAdoptBase('minors', game); }
  else if (JSON.stringify(server) === JSON.stringify(_pipMinors)) _pipMinorsDirty = false;
  _pipRenderMinors();
}
function _pipMinorInfl(minorKey, p, d) {
  const st = _pipMinors[minorKey]; if (st.resolved) return;
  const before = st.infl[p];
  st.infl[p] = Math.max(0, Math.min(6, st.infl[p] + d));
  if (st.infl[p] === before) return;   // clamped at 0/6 — no change to log
  _pipSaveMinors(); _pipRenderMinors();
  const m = PIP_MINORS.find(x => x.key === minorKey);
  // Spell out both ends: "+1 → 3" read as a jump from 1 to 3.
  _pipLogMinors(`${_pipPowerLabel(p)} influence on ${m ? m.name : minorKey} ${d > 0 ? 'rises' : 'falls'} ${before} → ${st.infl[p]}`);
}
function _pipMinorSetControl(minorKey, val) {
  const st = _pipMinors[minorKey], m = PIP_MINORS.find(x => x.key === minorKey);
  const ctrl = (val && PIP_MINOR_MAJ.includes(val)) ? val : null;
  if (ctrl === st.control) return;
  st.control = ctrl;
  _pipMinorsDirty = true;
  _pipRenderMinors();
  _pipLogMinors(`${m.name} control set to ${ctrl ? _pipPowerLabel(ctrl) : 'NONE'} (manual).`);
  if (typeof _pipReligionOnControlChange === 'function') _pipReligionOnControlChange(minorKey, ctrl, true);
  _pipDealHomeCard(minorKey);
}
// Persist minor state, then sync the minor's home (natal) card to whoever
// controls it now — deals/transfers to the controller, or pulls it out of hand
// if control dropped to NONE. If the card was already played this turn it stays
// in the discard until the end-turn re-deal (backend rule).
function _pipDealHomeCard(minorKey) {
  if (typeof CastleAPI === 'undefined' || !_pipGameId) return;
  // Guard the local state until the save is confirmed, and persist pip_minors
  // (control + resolved) AND pip_religion in ONE PATCH so neither clobbers the
  // other. Then deal the natal card to the new controller.
  const saves = [_pipPersist('minors')];
  if (_pipReligion) saves.push(_pipPersist('religion'));
  const gid = _pipGameId;
  Promise.all(saves)
    .then(() => CastleAPI.pipDealMinorHome(gid, minorKey, activeFaction || null))
    .then(() => { if (currentGameId) return CastleAPI.getLog(currentGameId).then(renderLog); })
    .catch((e) => { alert('Could not save the minor-power result — please retry.\n' + (e && e.message ? e.message : '')); });
}
// The server resolves it (backend castle/games/pip/minors.py): the dice, the
// winner, the minor's control and religion, and its home card; the page shows
// the result and reloads.
// TM moves into the enemy and field battles (backend castle/games/tm/engagement.py, battle.py)
function _tmEngageLine(t, d) {
  const P = (p) => ({ muslim: 'Muslim', portugal: 'Portugal', spain: 'Spain', france: 'France' }[p] || p || '?');
  const roll = (x) => `${(x.dice || []).join('+')} + leader ${x.br || 0}${x.cav ? ` ${x.cav > 0 ? '+1' : '−1'} cavalry` : ''} = ${x.total}: ${x.success ? 'succeeds' : 'fails (needs 9)'}`;
  const side = (f) => f ? `${f.reg || 0}R ${f.mil || 0}M ${f.cav || 0}C${f.art ? ` ${f.art}A` : ''}, leader ${f.br || 0}` : '';
  switch (t) {
    case 'tm_engage_start': return `${P(d.mover)} moves ${d.what}: ${d.from} → ${d.to}${d.cost === 2 ? ' (over a pass, 2 CP)' : ''}${(d.notes || []).length ? ` · ${d.notes.join('; ')}` : ''}${(d.warnings || []).length ? ` · ⚠ outside the rules: ${d.warnings.join('; ')}` : ''}`;
    case 'tm_engage_card': return `${P(d.player)} plays ${d.card}${d.effect ? `: ${d.effect}` : ''}`;
    case 'tm_engage_intercept': return d.tried ? `${P(d.player)} intercepts from ${d.space} with ${d.what}: ${roll(d)}` : `${P(d.player)} does not intercept from ${d.space}`;
    case 'tm_engage_enter': return `The formation enters ${d.to}${(d.captured || []).length ? `; captured, alone there: ${d.captured.join(', ')}` : ''}`;
    case 'tm_engage_avoid': return d.tried ? `${P(d.player)} tries to avoid battle with ${d.what} to ${d.to}: ${roll(d)}` : `${P(d.player)} does not avoid battle`;
    case 'tm_engage_pursuit': return `Cavalry Pursuit in ${d.place}: ${(d.dice || []).join(' ')} → ${d.hits} hit${d.hits === 1 ? '' : 's'}`;
    case 'tm_engage_losses': return `${d.player ? `${P(d.player)} loses` : 'The independents lose'} ${d.lost} in ${d.place}${d.auto ? ' (the only possible choice)' : ''}${d.extra ? ` ${esc(d.extra)}` : ''}`;
    case 'tm_engage_withdraw': return `${P(d.player)} ${d.withdraw ? 'withdraws into the fortification' : 'stays outside to fight'}`;
    case 'tm_engage_withdrawn': return `${d.inside} inside ${d.place}, ${d.outside} outside: not enough for a siege`;
    case 'tm_engage_end': return `End of the move: ${d.result}${d.place ? ` (${d.place}${d.inside != null ? `: ${d.inside} inside, ${d.outside} outside` : ''})` : ''}${d.to ? ` → ${d.to}` : ''}${d.lost ? `: ${d.lost}` : ''}${d.artillery_eliminated ? `; ${d.artillery_eliminated} siege artillery eliminated, more than the infantry (5.3)` : ''}`;
    case 'tm_battle_start': return `${d.relief ? 'Relief force: field battle' : 'Field battle'} in ${d.place}: attacker ${side(d.attacker)} · defender ${side(d.defender)}${d.strategic ? ' (strategic space: +1 die to the defender)' : ''}`;
    case 'tm_battle_charge': return `${P(d.player)} ${d.charge ? 'charges with its cavalry' : 'does not charge'}`;
    case 'tm_battle_surprise': return `Surprise Attack: the ${d.side === 'att' ? 'attacker' : 'defender'} rolls first: ${(d.dice || []).join(' ')} → ${d.hits} hit${d.hits === 1 ? '' : 's'}`;
    case 'tm_battle_roll': {
      const c = [...((d.cards || {}).att || []), ...((d.cards || {}).def || [])];
      return `Attacker ${(d.attacker.dice || []).join(' ') || '—'} → ${d.attacker.hits} · Defender ${(d.defender.dice || []).join(' ') || '—'} → ${d.defender.hits}${c.length ? ` · cards: ${c.join(', ')}` : ''}`;
    }
    case 'tm_battle_result': return `${d.winner === 'att' ? 'The attacker' : 'The defender'} wins (${d.attacker_hits} hits to ${d.defender_hits}${d.attacker_hits === d.defender_hits ? ': a tie goes to the defender' : ''})${d.kept ? `. Both sides were eliminated: the ${d.kept === 'att' ? 'attacker' : 'defender'} keeps one unit (14 step 8)` : ''}`;
    case 'tm_battle_capture': return `${P(d.captor)} captures ${(d.leaders || []).join(', ')}`;
    case 'tm_battle_retreat': return `${P(d.player)} retreats${d.to ? ` to ${d.to}` : ''}${d.inside ? `; into the fortification: ${d.inside}` : ''}${d.eliminated ? '; no legal space: eliminated' : ''}${(d.captured || []).length ? `; captured: ${d.captured.join(', ')}` : ''}${d.artillery_eliminated ? `; ${d.artillery_eliminated} siege artillery eliminated, more than the infantry (5.3)` : ''}`;
    case 'tm_battle_cancel': return `${P(d.player)} cancels ${d.cancelled}`;
    case 'tm_battle_leadership': return d.leader ? `Leadership: ${d.leader} adds ${d.added} hits and leaves the game` : `Leadership: ${P(d.player)} rerolls the misses: ${(d.reroll || []).join(' ')} → +${d.added}`;
    case 'tm_battle_heavy_cavalry': return `Heavy Cavalry: the opponent removes ${d.units} unit${d.units === 1 ? '' : 's'} before the battle`;
    case 'tm_battle_break': return `The siege is broken: ${d.inside} inside, only ${d.outside} outside`;
    case 'tm_battle_relief': return `Relief force (15.2): from inside, joining the battle: ${d.joined}; held back: ${d.held}`;
    case 'tm_naval_outbreak': return `War at sea: ${d.attacker} and ${d.defender}, now at war, fight in ${d.place} at once (9.4)`;
    case 'tm_naval_start': return `${P(d.mover)} moves ${d.what} at sea: ${d.from} → ${d.to}${d.same_move ? ' · same Naval Move' : ''}${(d.warnings || []).length ? ` · ⚠ outside the rules: ${d.warnings.join('; ')}` : ''}`;
    case 'tm_naval_enter': return `The ships enter ${d.to}`;
    case 'tm_naval_intercept': return d.tried ? `${P(d.player)} intercepts at sea from ${d.space} with ${d.what}: ${(d.dice || []).join('+')} + naval leader ${d.br || 0} = ${d.total}: ${d.success ? 'succeeds' : 'fails (needs 9)'}` : `${P(d.player)} does not intercept from ${d.space}`;
    case 'tm_naval_avoid': return d.tried ? `${P(d.player)} tries to avoid naval battle to ${d.to}: ${(d.dice || []).join('+')} + naval leader ${d.br || 0} = ${d.total}: ${d.success ? 'succeeds' : 'fails (needs 9)'}` : `${P(d.player)} does not avoid naval battle`;
    case 'tm_naval_avoid_end': return `${P(d.player)} stays to fight`;
    case 'tm_naval_card': return `${P(d.player)} plays ${d.card}${d.effect ? `: ${d.effect}` : ''}`;
    case 'tm_naval_combat': return `Naval combat in ${d.place}${d.port ? ' (a port: the defender rolls one more die, and the attacker retreats whatever happens)' : ''}: ${P(d.attacker)} against ${d.defender}`;
    case 'tm_naval_roll': {
      const c = [...((d.cards || {}).att || []), ...((d.cards || {}).def || [])];
      return `Attacker ${(d.attacker.dice || []).join(' ') || '—'} → ${d.attacker.hits} · Defender ${(d.defender.dice || []).join(' ') || '—'} → ${d.defender.hits}${c.length ? ` · cards: ${c.join(', ')}` : ''}`;
    }
    case 'tm_naval_result': return `${d.winner === 'att' ? 'The attacker' : 'The defender'} wins the naval combat (${d.attacker_hits} hits to ${d.defender_hits}${d.attacker_hits === d.defender_hits ? ': a tie goes to the defender' : ''})${(d.notes || []).length ? ` · ${d.notes.join('; ')}` : ''}`;
    case 'tm_naval_losses': return `${P(d.player)} loses ${d.lost} to the Turn Track${(d.leaders || []).length ? `; with them, ${d.leaders.join(', ')}` : ''}`;
    case 'tm_piracy_start': return `${P(d.player)}${d.power_name ? ` (${d.power_name})` : ''} initiates piracy in ${d.zone} against ${d.target_name || P(d.target)}${d.event ? ' (by event: no marker)' : ''}${(d.warnings || []).length ? ` · ⚠ outside the rules: ${d.warnings.join('; ')}` : ''}`;
    case 'tm_piracy_defence': return `${d.target_name || P(d.target)} rolls ${(d.dice || []).length} dice against the pirates (${['in_zone', 'ships', 'fortresses', 'order'].filter(k => (d.from || {})[k]).map(k => `${({ in_zone: 'ships in the zone', ships: 'squadrons next to it', fortresses: 'fortresses', order: 'Military Order' })[k]} ${d.from[k]}`).join(', ') || 'nothing'}): ${(d.dice || []).join(' ') || '—'} → ${d.hits} hit${d.hits === 1 ? '' : 's'}${d.lost ? `; lost: ${d.lost}` : ''}${(d.leaders || []).length ? `; ${d.leaders.join(', ')} to the Turn Track` : ''}`;
    case 'tm_piracy_roll': return `${P(d.player)} rolls ${(d.dice || []).length} piracy dice (${d.base}${d.rating ? ` + leaders' Piracy ${d.rating}` : ''}): ${(d.dice || []).join(' ')} → ${d.hits} hit${d.hits === 1 ? '' : 's'}`;
    case 'tm_piracy_awards': return `Piracy: ${d.target_name || P(d.target)} gives ${(d.awards || []).join('; ') || 'nothing'}`;
    case 'tm_ocean_piracy_start': return `${P(d.player)}'s ${d.nao} initiates piracy in ${d.zone} against ${P(d.target)}${d.event ? ' (by event: no marker)' : ''}${(d.warnings || []).length ? ` · ⚠ outside the rules: ${d.warnings.join('; ')}` : ''}`;
    case 'tm_ocean_piracy_defence': return `${P(d.target)} rolls ${(d.dice || []).length} dice against the Nao (fortresses ${(d.from || {}).fortresses || 0}, squadrons ${(d.from || {}).squadrons || 0}, 2 as defender): ${(d.dice || []).join(' ')} → ${d.hits} hit${d.hits === 1 ? '' : 's'}: the Nao is ${({ removed: 'removed from the game', damaged: 'damaged', unharmed: 'unharmed' })[d.nao] || d.nao}`;
    case 'tm_ocean_piracy_roll': return `${P(d.player)}'s Nao rolls ${(d.dice || []).length} piracy dice (Piracy ${d.rating}${d.damaged ? ', damaged' : ''}): ${(d.dice || []).join(' ')} → ${d.hits} hit${d.hits === 1 ? '' : 's'}`;
    case 'tm_ocean_piracy_resource': return `A resource from ${(d.colony || '').replace(/_/g, ' ')} goes under ${P(d.target_faction)}'s Nao (hidden)`;
    case 'tm_ocean_piracy_awards': return `Nao piracy: ${P(d.target)} gives ${(d.awards || []).join('; ') || 'nothing'}`;
    case 'tm_ocean_piracy_keep': return `${P(d.player)}'s Nao is over its capacity: ${d.discarded} resource${d.discarded === 1 ? '' : 's'} discarded`;
    case 'tm_ocean_piracy_home': return `${P(d.player)}'s Nao returns home${d.resources ? ` with ${d.resources} resource${d.resources === 1 ? '' : 's'} for the Warehouse` : ''}; to the Turn Track`;
    case 'tm_ferdinand_flipped': return d.side === 'two_colour' ? `Ferdinand's counter on its two-colour side: Aragon and Castile (5.1, 20.5)` : `Ferdinand's counter flipped to its red side, the Crown of Aragon only (20.5)`;
    case 'tm_naval_retreat': return d.eliminated ? `${P(d.player)}: no place to retreat, ${d.what} to the Turn Track` : `${P(d.player)} retreats ${d.what} to ${d.to}`;
  }
  return t;
}

function _pipMinorDetail(r) {
  // Each roll piece by piece: die + influence (+1 for controlling Hungary) + manual adjustment = total.
  // (It used to read "die+X=total" with X already holding the adjustments, which were then listed
  // again at the end: it looked as if they counted twice. The totals were right.)
  const L = p => _pipPowerLabel(p);
  const adjOf = p => (r.adj || {})[p] || 0, hu = p => (r.hungary_bonus === p ? 1 : 0);
  const infl = p => r.eff[p] - adjOf(p) - hu(p);
  const parts = p => `${infl(p)} infl${hu(p) ? ' +1 Hungary' : ''}${adjOf(p) ? ` ${adjOf(p) > 0 ? '+' : '−'}${Math.abs(adjOf(p))} adj` : ''}`;
  let detail = r.outright ? `${L(r.resolver)} has the highest influence (${parts(r.resolver)} = ${r.eff[r.resolver]}) — auto-resolves`
    : r.rollers.map((p, i) => `${L(p)} ${r.dice[i]} + ${parts(p)} = ${r.totals[p]}`).join(' · ') + (r.tie ? ` (tie → ${L(r.winner)})` : '');
  if (r.hungary_bonus) detail += ` (+1 to ${L(r.hungary_bonus)} for controlling Hungary)`;
  return detail;
}
function _pipMinorResolvedLine(r) {
  const L = p => _pipPowerLabel(p);
  return `${r.name} resolved${r.resolver ? ` by ${L(r.resolver)}` : ' (nobody — war/forced)'}: ${_pipMinorDetail(r)}. `
    + `${L(r.winner)} ${r.activates ? 'ACTIVATES' : 'DEACTIVATES'}. Control → ${r.control ? L(r.control) : 'NONE'}.`
    + (r.religion ? ` ${r.name} is now ${PIP_RELIGION_META[r.religion].label} (adopts ${L(r.control)}'s religion).` : '');
}
async function _pipMinorDoResolve(minorKey, resolver, adj) {
  // In the save queue: an influence change still on its way reaches the server
  // first, so the server resolves on what the player sees.
  const gid = _pipGameId;
  const r = await _pipEnqueue(() => CastleAPI.pipResolveMinor(gid, { minor: minorKey, resolver: resolver || null, adj: adj || {} }, activeFaction || null));
  // take the server's minors and religion, unless a newer edit is waiting to be saved
  if (!_pipInflight.minors) _pipMinorsDirty = false;
  if (!_pipInflight.religion) _pipReligionDirty = false;
  if (currentGameId) loadGameDetail(currentGameId);
  alert(`${r.name}: ${_pipPowerLabel(r.winner)} ${r.activates ? 'ACTIVATES' : 'DEACTIVATES'}.\nControl → ${r.control ? _pipPowerLabel(r.control) : 'NONE'}.\n\n${_pipMinorDetail(r)}`);
}
function _pipOpenMinorResolve(minorKey) {
  const m = PIP_MINORS.find(x => x.key === minorKey);
  const overlay = el('div', 'modal-overlay');
  overlay.style.cssText = 'position:fixed;inset:0;background:rgba(0,0,0,.6);z-index:9999;display:flex;align-items:center;justify-content:center';
  const box = el('div', 'card'); box.style.cssText = 'min-width:300px;max-width:92vw;padding:1rem';
  const sw = p => `<span class="pip-swatch" style="background:${_pipPowerColor(p)}"></span>`;
  box.innerHTML = `<div class="section-title" style="margin-bottom:.5rem">Resolve ${esc(m.name)} — who resolves?</div>
    <button class="btn-primary pip-mr" data-p="" style="display:block;width:100%;text-align:left;margin:.2rem 0 .5rem">Nobody <span style="opacity:.85">(declaration of war: all five roll)</span> <span class="text-xs" style="opacity:.75">— default</span></button>
    <div class="text-muted text-xs" style="margin:.1rem 0 .3rem">…or by an event: the power executing it (an aligned event is executed by the power it is aligned to). Only that power and those with equal or higher influence roll:</div>
    ${PIP_MINOR_MAJ.map(p => `<button class="btn-secondary pip-mr" data-p="${esc(p)}" style="display:block;width:100%;text-align:left;margin:.2rem 0">${sw(p)} ${esc(_pipPowerLabel(p))} <span class="text-muted text-xs">(infl ${_pipMinors[minorKey].infl[p]})</span></button>`).join('')}
    <div style="margin-top:.5rem;text-align:right"><button class="btn-ghost btn-sm pip-mr-cancel">Cancel</button></div>`;
  overlay.appendChild(box); document.body.appendChild(overlay);
  const close = () => overlay.remove();
  box.querySelectorAll('.pip-mr').forEach(b => b.addEventListener('click', () => { close(); _pipOpenMinorAdjust(minorKey, b.dataset.p || null); }));
  box.querySelector('.pip-mr-cancel').addEventListener('click', close);
  overlay.addEventListener('click', e => { if (e.target === overlay) close(); });
}
// Manual pre-roll adjustment: some effects modify a power's influence/roll before
// the minor-power roll. Show a +/- per power, then roll with those deltas.
// The adjustment dialogs: show, as the player types, what each roll becomes
// (d6 + influence ± modifier), so the box reads as a modifier, not a new value.
function _madjSums(box) {
  const upd = (inp) => {
    const v = parseInt(inp.value, 10) || 0, infl = Number(inp.dataset.infl) || 0;
    const out = box.querySelector(`.pip-madj-sum[data-p="${inp.dataset.p}"]`);
    if (out) out.textContent = `= d6 + ${infl}${v ? ` ${v > 0 ? '+' : '−'} ${Math.abs(v)} = d6 + ${infl + v}` : ''}`;
  };
  box.querySelectorAll('.pip-madj').forEach(inp => { upd(inp); inp.addEventListener('input', () => upd(inp)); });
}
function _pipOpenMinorAdjust(minorKey, resolver) {
  const m = PIP_MINORS.find(x => x.key === minorKey);
  const overlay = el('div', 'modal-overlay');
  overlay.style.cssText = 'position:fixed;inset:0;background:rgba(0,0,0,.6);z-index:9999;display:flex;align-items:center;justify-content:center';
  const box = el('div', 'card'); box.style.cssText = 'min-width:300px;max-width:92vw;padding:1rem';
  const sw = p => `<span class="pip-swatch" style="background:${_pipPowerColor(p)}"></span>`;
  box.innerHTML = `<div class="section-title" style="margin-bottom:.4rem">Adjust before rolling — ${esc(m.name)}</div>
    <div class="text-muted text-xs" style="margin-bottom:.5rem">Resolver: <strong>${resolver ? esc(_pipPowerLabel(resolver)) : 'Nobody (war / forced)'}</strong>. Some cards or effects change a roll: type the <strong>modifier</strong> to <strong>add</strong> to the power's influence (e.g. +2, −1), <strong>not</strong> the new value. Leave 0 for no change.</div>
    <div class="text-muted text-xs" style="display:flex;gap:.4rem;margin:.1rem 0"><span style="flex:1"></span><span style="width:4.2rem;text-align:center">modifier ±</span><span style="width:9.5rem">the roll</span></div>
    ${PIP_MINOR_MAJ.map(p => `<div style="display:flex;align-items:center;gap:.4rem;margin:.25rem 0">${sw(p)}<span style="flex:1">${esc(_pipPowerLabel(p))} <span class="text-muted text-xs">(influence ${_pipMinors[minorKey].infl[p]})</span></span><input type="number" class="pip-madj" data-p="${esc(p)}" data-infl="${_pipMinors[minorKey].infl[p]}" value="0" step="1" style="width:4.2rem" /><span class="text-xs pip-madj-sum" data-p="${esc(p)}" style="width:9.5rem">= d6 + ${_pipMinors[minorKey].infl[p]}</span></div>`).join('')}
    <div style="margin-top:.6rem;text-align:right"><button class="btn-ghost btn-sm pip-madj-cancel">Cancel</button> <button class="btn-primary btn-sm pip-madj-roll">Roll →</button></div>`;
  overlay.appendChild(box); document.body.appendChild(overlay);
  _madjSums(box);
  const close = () => overlay.remove();
  box.querySelector('.pip-madj-cancel').addEventListener('click', close);
  overlay.addEventListener('click', e => { if (e.target === overlay) close(); });
  box.querySelector('.pip-madj-roll').addEventListener('click', () => {
    const adj = {}; box.querySelectorAll('.pip-madj').forEach(i => { const v = parseInt(i.value, 10) || 0; if (v) adj[i.dataset.p] = v; });
    close();
    _pipMinorDoResolve(minorKey, resolver, adj).catch(e => alert('Not resolved: ' + (e && e.message ? e.message : e)));
  });
}
// Tie-break priority per minor. Built from the same act → deact order the
// resolver uses (_pipMinorDoResolve: `[...m.act, ...m.deact]`), so the note can
// never drift from what actually decides a tie.
function _pipMinorTieNote() {
  const lbl = arr => arr.map(p => esc(_pipPowerLabel(p))).join(', ');
  const rows = PIP_MINORS.map(m =>
    `<div><strong>${esc(m.name)}</strong>: ${lbl(m.act)} → ${lbl(m.deact)}</div>`).join('');
  return `<div class="pip-minor-tienote text-xs text-muted" style="margin-top:.6rem;line-height:1.5">
    <div style="font-weight:700;margin-bottom:.15rem">Tie priority (highest first):</div>${rows}</div>`;
}
function _pipRenderMinors() {
  const wrap = qs('#pip-minors-body-inner'); if (!wrap) return;
  wrap.innerHTML = '<div class="pip-minors-grid">' + PIP_MINORS.map(m => {
    const st = _pipMinors[m.key], ink = _pipInk(m.color);
    const rows = PIP_MINOR_MAJ.map(p => {
      const canAct = m.act.includes(p), inf = st.infl[p];
      // Once resolved, the influence values are cleared until the next turn
      // resets them — showing the pre-resolution numbers would be misleading.
      if (st.resolved) {
        return `<div class="pip-minor-maj resolved">
          <span class="pip-swatch" style="background:${_pipPowerColor(p)}"></span>
          <span class="pip-minor-tag ${canAct ? 'act' : 'deact'}">${canAct ? 'ACT' : 'DE'}</span>
          <span class="pip-minor-val cleared">—</span>
        </div>`;
      }
      return `<div class="pip-minor-maj">
        <span class="pip-swatch" style="background:${_pipPowerColor(p)}"></span>
        <span class="pip-minor-tag ${canAct ? 'act' : 'deact'}" title="${canAct ? 'Can activate' : 'Can only deactivate'}">${canAct ? 'ACT' : 'DE'}</span>
        <button class="pip-minor-inf" data-m="${m.key}" data-p="${p}" data-d="-1" ${inf <= 0 ? 'disabled' : ''}>−</button>
        <span class="pip-minor-val">${inf}</span>
        <button class="pip-minor-inf" data-m="${m.key}" data-p="${p}" data-d="1" ${inf >= 6 ? 'disabled' : ''}>＋</button>
      </div>`;
    }).join('');
    const ctrlOpts = '<option value="">NONE</option>' + PIP_MINOR_MAJ.map(p => `<option value="${p}" ${st.control === p ? 'selected' : ''}>${esc(_pipPowerLabel(p))}</option>`).join('');
    const ctrlSw = st.control ? `<span class="pip-swatch" style="background:${_pipPowerColor(st.control)}"></span>` : '<span class="pip-swatch pip-swatch-none"></span>';
    return `<div class="pip-minor-col">
      <div class="pip-minor-head" style="background:${m.color};color:${ink}"><strong>${esc(m.name)}</strong></div>
      ${m.note ? `<div class="pip-minor-note text-xs text-muted">${esc(m.note)}</div>` : ''}
      ${st.resolved ? '<div class="pip-minor-resolved">Resolved this turn</div>' : ''}
      <div class="pip-minor-control">
        <span class="pip-minor-control-lbl">Control</span>
        ${ctrlSw}
        <select class="pip-minor-control-sel" data-m="${m.key}">${ctrlOpts}</select>
      </div>
      <div class="pip-minor-majs">${rows}</div>
      <button class="pip-minor-resolve" data-m="${m.key}" ${st.resolved ? 'disabled' : ''}>Resolve</button>
    </div>`;
  }).join('') + '</div>' + _pipMinorTieNote();
  wrap.querySelectorAll('.pip-minor-inf').forEach(b => b.addEventListener('click', () => { if (!b.disabled) _pipMinorInfl(b.dataset.m, b.dataset.p, +b.dataset.d); }));
  wrap.querySelectorAll('.pip-minor-resolve').forEach(b => b.addEventListener('click', () => { if (!b.disabled) _pipOpenMinorResolve(b.dataset.m); }));
  wrap.querySelectorAll('.pip-minor-control-sel').forEach(s => s.addEventListener('change', () => _pipMinorSetControl(s.dataset.m, s.value)));
}

// ── PIP Religions ───────────────────────────────────────────────────────────
// Three religions: Catholic / Orthodox / Muslim. Everything derives from the
// Schism toggle + who controls each minor; only the Schism is a manual button.
//  • Majors: Seljuk = Muslim always; Byzantium = Catholic → Orthodox once the
//    Schism happens; HRE / Normandy / Papacy = Catholic.
//  • Minors: Fatimids = Muslim always. Others start Catholic and adopt their
//    controller's religion the moment a major takes control; when they go
//    uncontrolled (NONE) they KEEP their last religion (sticky). The Schism
//    also flips every minor currently controlled by Byzantium to Orthodox.
const PIP_RELIGION_META = {
  catholic: { label: 'Catholic', color: '#c9a227', ink: '#111', icon: '✝' },
  orthodox: { label: 'Orthodox', color: '#6c4bb6', ink: '#fff', icon: '☦' },
  muslim:   { label: 'Muslim',   color: '#2e8b57', ink: '#fff', icon: '☪' },
};
let _pipReligion = null, _pipReligionDirty = false, _pipReligionWired = false;
function _pipReligionFromServer(game) {
  const s = (game.game_variables && game.game_variables.pip_religion) || {};
  const minors = {};
  PIP_MINORS.forEach(m => {
    if (m.key === 'fatimids') { minors[m.key] = 'muslim'; return; }
    const r = s.minors && s.minors[m.key];
    minors[m.key] = (r === 'orthodox' || r === 'muslim' || r === 'catholic') ? r : 'catholic';
  });
  return { schism: !!s.schism, minors };
}
function _pipSaveReligion() { _pipPersist('religion').catch(() => {}); }   // three-way-merge save (see _PIP_PANELS)
function _pipLogReligion(t) { if (typeof CastleAPI === 'undefined' || !currentGameId) return; CastleAPI.postMessage(currentGameId, `☩ ${t}`, activeFaction || null).then(() => CastleAPI.getLog(currentGameId)).then(renderLog).catch(() => {}); }
function _pipMajorReligion(power) {
  if (power === 'seljuk') return 'muslim';
  if (power === 'byzantium') return (_pipReligion && _pipReligion.schism) ? 'orthodox' : 'catholic';
  return 'catholic';   // hre, normandy, papacy
}
function _pipMinorReligion(key) {
  if (key === 'fatimids') return 'muslim';
  return (_pipReligion && _pipReligion.minors && _pipReligion.minors[key]) || 'catholic';
}
// A minor adopts its new controller's religion; deactivation keeps the old one.
function _pipReligionOnControlChange(minorKey, newControl, deferSave) {
  if (!_pipReligion || minorKey === 'fatimids') return;   // Fatimids always Muslim
  if (!newControl) return;                                 // NONE → sticky, no change
  const rel = _pipMajorReligion(newControl);
  if (_pipReligion.minors[minorKey] !== rel) {
    _pipReligion.minors[minorKey] = rel;
    // deferSave: the caller persists pip_religion together with pip_minors in a
    // single PATCH (two separate PATCHes race and clobber each other's key).
    if (deferSave) _pipReligionDirty = true; else _pipSaveReligion();
    const m = PIP_MINORS.find(x => x.key === minorKey);
    _pipLogReligion(`${m.name} is now ${PIP_RELIGION_META[rel].label} (adopts ${_pipPowerLabel(newControl)}'s religion).`);
  }
  _pipRenderReligion();
}
// What makes the Schism impossible for the rest of the game (Player Aid,
// Excommunication: "When the Schism becomes impossible").
function _pipSchismBlockers() {
  const gv = (currentGame && currentGame.game_variables) || {};
  const out = [];
  if ((_pipAbbeys || gv.pip_abbeys || {}).amalfion) out.push('the Abbey of Amalfi (Amalfion) is active');
  const popes = new Set([...(gv.pip_past_popes || []), (gv.rulers || {}).papacy].filter(Boolean));
  if (popes.has('theophilus_i')) out.push('Theophilus I has been elected Pope');
  if (popes.has('john_xx')) out.push('John XX has been elected Pope');
  if (((gv.pip_vp_store || {}).papacy || []).some(x => /council of constantinople/i.test((x && x.label) || '')))
    out.push('the Council of Constantinople has been held');
  return out;
}
function _pipToggleSchism() {
  if (!_pipReligion) return;
  const on = !_pipReligion.schism;
  if (on) {
    const why = _pipSchismBlockers();
    if (why.length && !confirm(`The Schism should be impossible now: ${why.join('; ')}.\n\nTrigger it anyway (only to correct a mistake)?`)) return;
  }
  _pipReligion.schism = on;
  if (on) {
    // Byzantium turns Orthodox; every minor it currently controls follows.
    PIP_MINORS.forEach(m => {
      if (m.key === 'fatimids') return;
      const ctrl = _pipMinors && _pipMinors[m.key] && _pipMinors[m.key].control;
      if (ctrl === 'byzantium') _pipReligion.minors[m.key] = 'orthodox';
    });
  }
  _pipSaveReligion(); _pipRenderReligion();
  _pipLogReligion(on
    ? 'The Schism begins — Byzantium turns Orthodox; its controlled minors follow.'
    : 'Schism reverted — Byzantium returns to Catholic (minor religions kept as-is).');
}
function renderPipReligion(game) {
  const section = qs('#pip-religion-section'); if (!section) return;
  if (!game || game.game_type_code !== 'pip') { section.hidden = true; return; }
  section.hidden = false; _pipGameId = game.id;
  if (!_pipReligionWired) {
    _pipReligionWired = true;
    qs('#pip-religion-toggle')?.addEventListener('click', () => { const b = qs('#pip-religion-body'), bt = qs('#pip-religion-toggle'); const h = b.style.display === 'none'; b.style.display = h ? '' : 'none'; bt.textContent = h ? 'Hide' : 'Show'; });
  }
  const server = _pipReligionFromServer(game);
  if (_pipReligion === null || !_pipReligionDirty) { _pipReligion = JSON.parse(JSON.stringify(server)); _pipAdoptBase('religion', game); }
  else if (JSON.stringify(server) === JSON.stringify(_pipReligion)) _pipReligionDirty = false;
  _pipRenderReligion();
}
function _pipRelBadge(rel) {
  const r = PIP_RELIGION_META[rel] || PIP_RELIGION_META.catholic;
  return `<span class="pip-rel-badge" style="background:${r.color};color:${r.ink}">${r.icon} ${esc(r.label)}</span>`;
}
function _pipRenderReligion() {
  const wrap = qs('#pip-religion-body-inner'); if (!wrap) return;
  const sw = p => `<span class="pip-swatch" style="background:${esc(_pipPowerColor(p))}"></span>`;
  const majRows = PIP_MINOR_MAJ.map(p => {
    const rel = _pipMajorReligion(p);
    const fixed = p === 'seljuk' ? ' <span class="text-muted text-xs">(always)</span>' : (p === 'byzantium' ? ' <span class="text-muted text-xs">(Schism → Orthodox)</span>' : '');
    return `<div class="pip-rel-row">${sw(p)}<span class="pip-rel-name">${esc(_pipPowerLabel(p))}${fixed}</span>${_pipRelBadge(rel)}</div>`;
  }).join('');
  const minRows = PIP_MINORS.map(m => {
    const rel = _pipMinorReligion(m.key);
    const ctrl = _pipMinors && _pipMinors[m.key] && _pipMinors[m.key].control;
    const ctrlLbl = m.key === 'fatimids' ? '<span class="text-muted text-xs">(always Muslim)</span>'
      : (ctrl ? `<span class="text-muted text-xs">by ${esc(_pipPowerLabel(ctrl))}</span>` : '<span class="text-muted text-xs">uncontrolled</span>');
    return `<div class="pip-rel-row"><span class="pip-swatch" style="background:${esc(m.color)}"></span><span class="pip-rel-name">${esc(m.name)} ${ctrlLbl}</span>${_pipRelBadge(rel)}</div>`;
  }).join('');
  const schism = _pipReligion && _pipReligion.schism;
  wrap.innerHTML = `
    <div class="pip-rel-schism">
      <button class="pip-rel-schism-btn${schism ? ' on' : ''}" id="pip-rel-schism-btn">${schism ? '☦ Schism in effect — click to revert' : '☩ Trigger the Schism'}</button>
    </div>
    <div class="pip-rel-cols">
      <div class="pip-rel-col"><div class="pip-rel-grouphead">Major powers</div>${majRows}</div>
      <div class="pip-rel-col"><div class="pip-rel-grouphead">Minor powers</div>${minRows}</div>
    </div>`;
  wrap.querySelector('#pip-rel-schism-btn')?.addEventListener('click', _pipToggleSchism);
}

// ── PIP Diplomacy (wars & alliances) ────────────────────────────────────────
// Pairwise board among the majors + the Crusade (pseudo-power) + a column per
// minor. Each cell has a FIXED base — a CP cost to declare war, or N/A — that
// never changes, plus a toggleable relationship overlay: none · At War · Allied.
// Click a cell to set At War / Alliance; click an At War / Allied cell to clear
// it (back to the cost). Alliances between two majors clear at end of turn
// (handled server-side); minor alliances persist.
const PIP_DIPLO_ROWS = ['seljuk', 'byzantium', 'hre', 'normandy', 'papacy', 'crusade'];
const PIP_DIPLO_ORDER = ['seljuk', 'byzantium', 'hre', 'normandy', 'papacy', 'crusade'];
const PIP_DIPLO_MAJ_COLS = ['byzantium', 'hre', 'normandy', 'papacy', 'crusade'];
const PIP_DIPLO_MINOR_COLS = ['fatimids', 'hungary', 'poland', 'venice', 'kievan_rus'];
const PIP_DIPLO_MAJORS = ['seljuk', 'byzantium', 'hre', 'normandy', 'papacy'];
const PIP_DIPLO_RELS = ['none', 'war', 'allied'];
const PIP_DIPLO_LABELS = {
  seljuk: 'Seljuk', byzantium: 'Byzantium', hre: 'HRE', normandy: 'Normandy', papacy: 'Papacy',
  crusade: 'Crusade', fatimids: 'Fatimids', hungary: 'Hungary', poland: 'Poland', venice: 'Venice', kievan_rus: 'Kievan R.',
};
const PIP_DIPLO_COLORS = {
  crusade: '#8e5aa8',
  fatimids: '#f25fb5', hungary: '#9ad36a', poland: '#e9e9e9', venice: '#f5871f', kievan_rus: '#2ec4d6',
};
const _pipDiploColor = (k) => PIP_DIPLO_COLORS[k] || _pipPowerColor(k);
const _pipDiploLabel = (k) => PIP_DIPLO_LABELS[k] || _pipPowerLabel(k);
// FIXED CP cost to declare war per pair (or 'na' where war can't be declared).
// Never edited by players — only the relationship overlay below changes.
const PIP_DIPLO_COST = {
  'seljuk:byzantium': '2', 'seljuk:hre': '2', 'seljuk:normandy': '2', 'seljuk:papacy': '2', 'seljuk:crusade': 'na',
  'seljuk:fatimids': '3', 'seljuk:hungary': 'na', 'seljuk:poland': 'na', 'seljuk:venice': '3', 'seljuk:kievan_rus': 'na',
  'byzantium:hre': '4', 'byzantium:normandy': '2', 'byzantium:papacy': '3', 'byzantium:crusade': 'na',
  'byzantium:fatimids': '1', 'byzantium:hungary': '1', 'byzantium:poland': 'na', 'byzantium:venice': '3', 'byzantium:kievan_rus': '3',
  'hre:normandy': '2', 'hre:papacy': '2', 'hre:crusade': 'na',
  'hre:fatimids': 'na', 'hre:hungary': '1', 'hre:poland': '1', 'hre:venice': 'na', 'hre:kievan_rus': 'na',
  'normandy:papacy': '4', 'normandy:crusade': 'na',
  'normandy:fatimids': '1', 'normandy:hungary': 'na', 'normandy:poland': 'na', 'normandy:venice': '3', 'normandy:kievan_rus': 'na',
  'papacy:crusade': 'na',
  'papacy:fatimids': '1', 'papacy:hungary': 'na', 'papacy:poland': 'na', 'papacy:venice': '3', 'papacy:kievan_rus': 'na',
  'crusade:fatimids': 'na', 'crusade:hungary': 'na', 'crusade:poland': 'na', 'crusade:venice': 'na', 'crusade:kievan_rus': 'na',
};
// Initial relationship overlays at game start (all others default 'none').
const PIP_DIPLO_REL_INIT = {
  'seljuk:crusade': 'war', 'papacy:crusade': 'allied',
  'seljuk:fatimids': 'war',      // Fatimids ↔ Seljuks at war
  'byzantium:normandy': 'war',   // Normandy ↔ Byzantium at war
  'hre:normandy': 'war',         // Normandy ↔ HRE at war
  'normandy:papacy': 'war',      // Normandy ↔ Papacy at war
  'byzantium:papacy': 'allied',  // Papacy ↔ Byzantium allied
  'hre:papacy': 'allied',        // Papacy ↔ HRE allied
  'byzantium:hre': 'allied',     // Byzantium ↔ HRE allied
};
// Which (row, major-col) pairs exist — upper triangle only (col strictly after row).
function _pipDiploMajCellExists(row, col) {
  return PIP_DIPLO_ORDER.indexOf(col) > PIP_DIPLO_ORDER.indexOf(row);
}
function _pipDiploCells() {
  const keys = [];
  PIP_DIPLO_ROWS.forEach(r => {
    PIP_DIPLO_MAJ_COLS.forEach(c => { if (_pipDiploMajCellExists(r, c)) keys.push(`${r}:${c}`); });
    PIP_DIPLO_MINOR_COLS.forEach(c => keys.push(`${r}:${c}`));
  });
  return keys;
}
let _pipDiplo = null, _pipDiploDirty = false, _pipDiploWired = false;
function _pipDiploFromServer(game) {
  const s = (game.game_variables && game.game_variables.pip_diplomacy) || {};
  const out = {};
  _pipDiploCells().forEach(k => {
    const v = s[k];
    out[k] = PIP_DIPLO_RELS.includes(v) ? v : (PIP_DIPLO_REL_INIT[k] || 'none');
  });
  return out;
}
function _pipSaveDiplo() { _pipPersist('diplo').catch(() => {}); }   // three-way-merge save (see _PIP_PANELS)
function _pipLogDiplo(t) { if (typeof CastleAPI === 'undefined' || !currentGameId) return; CastleAPI.postMessage(currentGameId, `⚔ ${t}`, activeFaction || null).then(() => CastleAPI.getLog(currentGameId)).then(renderLog).catch(() => {}); }
// Cell face: the overlay wins; otherwise the fixed cost (or N/A).
function _pipDiploCellText(key) {
  const rel = (_pipDiplo && _pipDiplo[key]) || 'none';
  if (rel === 'war') return 'At War';
  if (rel === 'allied') return 'Allied';
  return (PIP_DIPLO_COST[key] || 'na') === 'na' ? 'N/A' : PIP_DIPLO_COST[key];
}
function _pipDiploCellCls(key) {
  const rel = (_pipDiplo && _pipDiplo[key]) || 'none';
  if (rel === 'war') return 'war';
  if (rel === 'allied') return 'allied';
  return (PIP_DIPLO_COST[key] || 'na') === 'na' ? 'na' : 'num';
}
function _pipDiploSetRel(key, rel) {
  if (!_pipDiplo) return;
  _pipDiplo[key] = rel;
  _pipSaveDiplo(); _pipRenderDiplo();
  const [r, c] = key.split(':');
  const desc = rel === 'war' ? '⚔ At War' : rel === 'allied' ? '🤝 Alliance' : 'relationship cleared';
  _pipLogDiplo(`${_pipDiploLabel(r)} ↔ ${_pipDiploLabel(c)}: ${desc}`);
}
// Click: an At War / Allied cell clears; otherwise ask War or Alliance.
function _pipDiploCellClick(key) {
  const rel = (_pipDiplo && _pipDiplo[key]) || 'none';
  if (rel !== 'none') { _pipDiploSetRel(key, 'none'); return; }
  const [r, c] = key.split(':'), cost = PIP_DIPLO_COST[key] || 'na';
  const overlay = el('div', 'modal-overlay');
  overlay.style.cssText = 'position:fixed;inset:0;background:rgba(0,0,0,.6);z-index:9999;display:flex;align-items:center;justify-content:center';
  const box = el('div', 'card'); box.style.cssText = 'min-width:240px;max-width:92vw;padding:1rem';
  box.innerHTML = `<div class="section-title" style="margin-bottom:.5rem">${esc(_pipDiploLabel(r))} ↔ ${esc(_pipDiploLabel(c))}</div>
    ${cost !== 'na' ? `<div class="text-muted text-xs" style="margin-bottom:.5rem">Declaring war costs <strong>${esc(cost)} CP</strong>.</div>` : ''}
    <button class="btn-primary pip-dip-rel" data-rel="war" style="display:block;width:100%;margin:.2rem 0">⚔ At War</button>
    <button class="btn-secondary pip-dip-rel" data-rel="allied" style="display:block;width:100%;margin:.2rem 0">🤝 Alliance</button>
    <div style="margin-top:.5rem;text-align:right"><button class="btn-ghost btn-sm pip-dip-cancel">Cancel</button></div>`;
  overlay.appendChild(box); document.body.appendChild(overlay);
  const close = () => overlay.remove();
  box.querySelectorAll('.pip-dip-rel').forEach(b => b.addEventListener('click', () => { close(); _pipDiploSetRel(key, b.dataset.rel); }));
  box.querySelector('.pip-dip-cancel').addEventListener('click', close);
  overlay.addEventListener('click', e => { if (e.target === overlay) close(); });
}
function renderPipDiplomacy(game) {
  const section = qs('#pip-diplomacy-section'); if (!section) return;
  if (!game || game.game_type_code !== 'pip') { section.hidden = true; return; }
  section.hidden = false; _pipGameId = game.id;
  if (!_pipDiploWired) {
    _pipDiploWired = true;
    qs('#pip-diplomacy-toggle')?.addEventListener('click', () => { const b = qs('#pip-diplomacy-body'), bt = qs('#pip-diplomacy-toggle'); const h = b.style.display === 'none'; b.style.display = h ? '' : 'none'; bt.textContent = h ? 'Hide' : 'Show'; });
  }
  const server = _pipDiploFromServer(game);
  if (_pipDiplo === null || !_pipDiploDirty) { _pipDiplo = JSON.parse(JSON.stringify(server)); _pipAdoptBase('diplo', game); }
  else if (JSON.stringify(server) === JSON.stringify(_pipDiplo)) _pipDiploDirty = false;
  _pipRenderDiplo();
}
function _pipRenderDiplo() {
  const wrap = qs('#pip-diplomacy-body-inner'); if (!wrap) return;
  const cols = [...PIP_DIPLO_MAJ_COLS, ...PIP_DIPLO_MINOR_COLS];
  const head = '<tr><th class="pip-dip-corner"></th>' + cols.map(c => {
    const isMinor = PIP_DIPLO_MINOR_COLS.includes(c);
    return `<th class="pip-dip-colh${isMinor ? ' minor' : ''}"><span class="pip-dip-colh-in" style="border-color:${esc(_pipDiploColor(c))}"><span class="pip-swatch" style="background:${esc(_pipDiploColor(c))}"></span>${esc(_pipDiploLabel(c))}</span></th>`;
  }).join('') + '</tr>';
  const body = PIP_DIPLO_ROWS.map(r => {
    const cells = cols.map(c => {
      const isMinor = PIP_DIPLO_MINOR_COLS.includes(c);
      if (!isMinor && !_pipDiploMajCellExists(r, c)) return '<td class="pip-dip-blank"></td>';
      const key = `${r}:${c}`;
      const cost = PIP_DIPLO_COST[key] || 'na';
      const hint = cost === 'na' ? 'war can\'t be declared here' : `war costs ${cost} CP to declare`;
      return `<td><button class="pip-dip-cell ${_pipDiploCellCls(key)}" data-k="${esc(key)}" title="${esc(_pipDiploLabel(r))} ↔ ${esc(_pipDiploLabel(c))} — ${esc(hint)} · click to set War/Alliance, click again to clear">${esc(_pipDiploCellText(key))}</button></td>`;
    }).join('');
    return `<tr><th class="pip-dip-rowh" style="background:${esc(_pipDiploColor(r))};color:${_pipInk(_pipDiploColor(r))}">${esc(_pipDiploLabel(r))}</th>${cells}</tr>`;
  }).join('');
  wrap.innerHTML = `<div class="pip-dip-scroll"><table class="pip-dip-table"><thead>${head}</thead><tbody>${body}</tbody></table></div>`;
  wrap.querySelectorAll('.pip-dip-cell').forEach(b => b.addEventListener('click', () => _pipDiploCellClick(b.dataset.k)));
}

// ── PIP Norman Conquest track ───────────────────────────────────────────────
const PIP_NORMAN_STEPS = [
  { n: 1, name: 'Consolidation',            effect: "Philip I + ≥5 regulars to Rouen. If Rouen is still besieged by France at turn's end: Normandy −1 card, France +2 regulars." },
  { n: 2, name: 'Invasion of England',      effect: 'Declare war on Harold. Harald Hardrada + 5 independent regulars land in York; resolve the battles. Normandy gains 5 CP (which may be used, among other things, for a naval transport to Hastings — but this is not required).' },
  { n: 3, name: 'Submission of the Earls',  effect: 'Roll phase begins (Normandy controls every England space and William is in England).' },
  { n: 4, name: 'Coronation',               effect: 'First time reached or passed: Normandy draws 1 card.' },
  { n: 5, name: 'Harrying of the North',    effect: 'No effect — closer to Domesday Book.' },
  { n: 6, name: 'Building the Castles',     effect: 'No effect — closer to Domesday Book.' },
  { n: 7, name: 'The Great Survey',         effect: 'No effect — closer to Domesday Book.' },
  { n: 8, name: 'Domesday Book',            effect: '3 permanent VP; London becomes a 2nd capital; all England spaces count as Norman home.' },
];
let _pipNorman = null, _pipNormanDirty = false, _pipNormanWired = false;
function _pipNormanFromServer(game) { const v = ((game.game_variables || {}).pip_norman || {}).step; return { step: (typeof v === 'number') ? Math.max(0, Math.min(8, v)) : 0 }; }
function _pipSaveNorman() { _pipPersist('norman').catch(() => {}); }   // three-way-merge save (see _PIP_PANELS)
function _pipLogNorman(t) { if (typeof CastleAPI === 'undefined' || !currentGameId) return; CastleAPI.postMessage(currentGameId, `🏰 ${t}`, activeFaction || null).then(() => CastleAPI.getLog(currentGameId)).then(renderLog).catch(() => {}); }
function renderPipNorman(game) {
  const section = qs('#pip-norman-section'); if (!section) return;
  if (!game || game.game_type_code !== 'pip') { section.hidden = true; return; }
  section.hidden = false; _pipGameId = game.id;
  if (!_pipNormanWired) {
    _pipNormanWired = true;
    qs('#pip-norman-toggle')?.addEventListener('click', () => { const b = qs('#pip-norman-body'), bt = qs('#pip-norman-toggle'); const h = b.style.display === 'none'; b.style.display = h ? '' : 'none'; bt.textContent = h ? 'Hide' : 'Show'; });
  }
  const server = _pipNormanFromServer(game);
  if (_pipNorman === null || !_pipNormanDirty) { _pipNorman = JSON.parse(JSON.stringify(server)); _pipAdoptBase('norman', game); }
  else if (JSON.stringify(server) === JSON.stringify(_pipNorman)) _pipNormanDirty = false;
  _pipRenderNorman();
}
function _pipNormanMove(dir) {
  const to = Math.max(0, Math.min(8, _pipNorman.step + dir));
  if (to === _pipNorman.step) return;
  _pipNorman.step = to; _pipSaveNorman(); _pipRenderNorman();
  _pipLogNorman(to === 0 ? 'Conquest reset' : `Conquest → ${to}. ${PIP_NORMAN_STEPS[to - 1].name}`);
}
function _pipRenderNorman() {
  const wrap = qs('#pip-norman-body-inner'); if (!wrap) return;
  const step = _pipNorman.step;
  const cur = step === 0 ? 'Not started' : `${step}. ${PIP_NORMAN_STEPS[step - 1].name}`;
  let html = `<div class="pip-norman-head-row">
    <button class="pip-norman-btn" data-d="-1" ${step <= 0 ? 'disabled' : ''}>− Retreat</button>
    <div class="pip-norman-cur">Current: <strong>${esc(cur)}</strong></div>
    <button class="pip-norman-btn" data-d="1" ${step >= 8 ? 'disabled' : ''}>Advance ＋</button></div>`;
  html += '<div class="pip-norman-steps">' + PIP_NORMAN_STEPS.map(s => {
    const state = s.n < step ? 'past' : (s.n === step ? 'cur' : 'future');
    return `<div class="pip-norman-step ${state}">
      <div class="pip-norman-n">${s.n === step ? '●' : (s.n < step ? '✓' : s.n)}</div>
      <div class="pip-norman-txt"><strong>${esc(s.name)}</strong><div class="text-xs pip-norman-eff">${esc(s.effect)}</div></div>
    </div>`;
  }).join('') + '</div>';
  wrap.innerHTML = html;
  wrap.querySelectorAll('.pip-norman-btn[data-d]').forEach(b => b.addEventListener('click', () => { if (!b.disabled) _pipNormanMove(+b.dataset.d); }));
}

// ── PIP Benedictine Abbeys ──────────────────────────────────────────────────
// Unlocked only once the Monastic Reform line is complete; each then costs 3 CP.
const PIP_ABBEYS = [
  { key: 'cluny',       name: 'Cluny',       region: 'France',    effect: 'Papacy receives Wine to trade and thereafter decides who may move into France.' },
  { key: 'le_bec',      name: 'Le Bec',      region: 'Normandy',  effect: 'Papacy gains 1 VP; Philip and Harold can be excommunicated.' },
  { key: 'westminster', name: 'Westminster', region: 'England',   effect: 'Papacy gains 1 VP; Normandy +2 on its England table roll (needs London held by Normandy).' },
  { key: 'canterbury',  name: 'Canterbury',  region: 'England',   effect: 'Papacy may force a Norman tribute of 1 card or 1 VP (needs Canterbury held by Normandy).' },
  { key: 'hirsau',      name: 'Hirsau',      region: 'Germany',   effect: 'Papacy gains home-space effects in Germany during the civil war.' },
  { key: 'vallombrosa', name: 'Vallombrosa', region: 'Italy',     effect: 'Kingdom of Italy counts as Papal home during the civil war.' },
  { key: 'amalfion',    name: 'Amalfion',    region: 'Byzantium', effect: 'Only without a Schism; if Byzantium is Catholic, Papacy may force a Byzantine tribute of 1 card or 1 VP. Once active, the Schism becomes impossible.' },
];
let _pipAbbeys = null, _pipAbbeysDirty = false, _pipAbbeysWired = false;
function _pipAbbeysFromServer(game) { const s = (game.game_variables && game.game_variables.pip_abbeys) || {}; const o = {}; PIP_ABBEYS.forEach(a => o[a.key] = !!s[a.key]); return o; }
function _pipSaveAbbeys() { _pipPersist('abbeys').catch(() => {}); }   // three-way-merge save (see _PIP_PANELS)
function _pipLogAbbeys(t) { if (typeof CastleAPI === 'undefined' || !currentGameId) return; CastleAPI.postMessage(currentGameId, `⛪ ${t}`, activeFaction || null).then(() => CastleAPI.getLog(currentGameId)).then(renderLog).catch(() => {}); }
function _pipMonasticDone(game) {
  // Prefer the live, locally-edited reforms state — the server copy on `game`
  // lags a just-made reform move until the next reload, which would otherwise
  // keep the abbeys locked right after completing the Monastic Reform line.
  if (_pipReforms && typeof _pipReforms.monastic === 'number') return _pipReforms.monastic >= 4;
  return (((game && game.game_variables || {}).pip_reforms || {}).monastic || 0) >= 4;
}
function renderPipAbbeys(game) {
  const section = qs('#pip-abbeys-section'); if (!section) return;
  if (!game || game.game_type_code !== 'pip') { section.hidden = true; return; }
  section.hidden = false; _pipGameId = game.id;
  if (!_pipAbbeysWired) {
    _pipAbbeysWired = true;
    qs('#pip-abbeys-toggle')?.addEventListener('click', () => { const b = qs('#pip-abbeys-body'), bt = qs('#pip-abbeys-toggle'); const h = b.style.display === 'none'; b.style.display = h ? '' : 'none'; bt.textContent = h ? 'Hide' : 'Show'; });
  }
  const server = _pipAbbeysFromServer(game);
  if (_pipAbbeys === null || !_pipAbbeysDirty) { _pipAbbeys = JSON.parse(JSON.stringify(server)); _pipAdoptBase('abbeys', game); }
  else if (JSON.stringify(server) === JSON.stringify(_pipAbbeys)) _pipAbbeysDirty = false;
  _pipRenderAbbeys(_pipMonasticDone(game));
}
function _pipToggleAbbey(key) {
  _pipAbbeys[key] = !_pipAbbeys[key]; _pipSaveAbbeys(); _pipRenderAbbeys(_pipMonasticDone(currentGame));
  _pipLogAbbeys(`${PIP_ABBEYS.find(a => a.key === key).name} ${_pipAbbeys[key] ? 'activated (3 CP)' : 'deactivated'}`);
}
function _pipRenderAbbeys(available) {
  const wrap = qs('#pip-abbeys-body-inner'); if (!wrap) return;
  let html = available ? '' : `<div class="text-muted text-sm" style="margin-bottom:.5rem">🔒 Locked until the <strong>Monastic Reform</strong> line is complete.</div>`;
  html += '<div class="pip-abbeys-grid">' + PIP_ABBEYS.map(a => {
    const on = _pipAbbeys[a.key];
    return `<div class="pip-abbey${on ? ' on' : ''}">
      <div class="pip-abbey-head"><strong>${esc(a.name)}</strong> <span class="pip-abbey-region">${esc(a.region)}</span></div>
      <div class="pip-abbey-eff text-xs">${esc(a.effect)}</div>
      <button class="pip-abbey-btn" data-k="${esc(a.key)}" ${available ? '' : 'disabled'}>${on ? '✓ Active — deactivate' : 'Activate (3 CP)'}</button>
    </div>`;
  }).join('') + '</div>';
  wrap.innerHTML = html;
  wrap.querySelectorAll('.pip-abbey-btn[data-k]').forEach(b => b.addEventListener('click', () => { if (!b.disabled) _pipToggleAbbey(b.dataset.k); }));
}

// ── PIP Stem loyalty & archbishops ──────────────────────────────────────────
const PIP_STEM_COLS = [
  { key: 'imperial',   label: 'Imperial',          bg: '#d0524e', ink: '#fff' },
  { key: 's_imperial', label: 'Slightly Imperial', bg: '#eaa8a3', ink: '#161616' },
  { key: 'neutral',    label: 'Neutral',           bg: '#d7d7d7', ink: '#161616' },
  { key: 's_papal',    label: 'Slightly Papal',    bg: '#b79fd0', ink: '#161616' },
  { key: 'papal',      label: 'Papal',             bg: '#7b4d96', ink: '#fff' },
];
const PIP_STEMS = [
  { key: 'lotharingia', name: 'Lotharingia', seat: 'Aachen',     init: 0, arch: ['cologne', 'trier'] },
  { key: 'franconia',   name: 'Franconia',   seat: 'Mainz',      init: 2, arch: ['mainz'] },
  { key: 'bavaria',     name: 'Bavaria',     seat: 'Regensburg', init: 0, arch: ['salzburg'] },
  { key: 'saxony',      name: 'Saxony',      seat: 'Magdeburg',  init: 4, arch: ['magdeburg', 'hamburg'] },
  { key: 'swabia',      name: 'Swabia',      seat: 'Strasbourg', init: 4, arch: [] },
];
const PIP_FIXED_TERR = [
  { key: 'bohemia',  name: 'Kingdom of Bohemia',  seat: 'Prague', pos: 0, arch: [] },
  { key: 'burgundy', name: 'Kingdom of Burgundy', seat: 'Lyon',   pos: 0, arch: ['besancon'] },
  { key: 'italy',    name: 'Kingdom of Italy',    seat: 'Milan',  pos: 4, arch: ['milan', 'aquileia'] },
];
const PIP_ARCH = { cologne: 'Cologne', trier: 'Trier', mainz: 'Mainz', salzburg: 'Salzburg', magdeburg: 'Magdeburg', hamburg: 'Hamburg', besancon: 'Besançon', milan: 'Milan', aquileia: 'Aquileia', ravenna: 'Ravenna' };
const PIP_ARCH_STEM = new Set(['cologne', 'trier', 'mainz', 'salzburg', 'magdeburg', 'hamburg']);
// Pentarchy patriarchs tied to control of their see (Rome is always the Pope).
// A patriarch is active only for a Christian major; Seljuk / independent /
// Fatimid control leaves it inactive (grey, no commit).
const _PIP_CHRISTIAN = ['byzantium', 'hre', 'normandy', 'papacy'];
const PIP_PATRIARCHS = [
  { key: 'constantinople', name: 'Constantinople', city: 'constantinople', commit: 'If the Schism has not happened: excommunicate the Papacy, starting the Schism and turning Orthodox. Passive: double Byzantine dice defending Constantinople.' },
  { key: 'antioch',        name: 'Antioch',        city: 'antioch',        commit: 'Draw 1 card, then discard 1.' },
  { key: 'alexandria',     name: 'Alexandria',     city: 'alexandria',     commit: 'Look at the top 10 cards of the deck and reorder them.' },
  { key: 'jerusalem',      name: 'Jerusalem',      city: 'jerusalem',      commit: 'Discard 1 of your choice, then retrieve 1 from the discard pile.' },
];
let _pipStems = null, _pipStemsDirty = false, _pipStemsWired = false;

function _stemCost(from, to) {
  if (from === 0 && to === 1) return 3;      // out of full Imperial
  if (from === 1 && to === 0) return 1;      // into full Imperial
  if (from === 4 && to === 3) return 3;      // out of full Papal
  if (from === 3 && to === 4) return 1;      // into full Papal
  return 2;
}
function _pipStemsFromServer(game) {
  const s = (game.game_variables && game.game_variables.pip_stems) || {};
  const pos = {}; PIP_STEMS.forEach(st => { pos[st.key] = (s.pos && typeof s.pos[st.key] === 'number') ? s.pos[st.key] : st.init; });
  const arch = {};
  [].concat(...PIP_STEMS.map(x => x.arch), ...PIP_FIXED_TERR.map(x => x.arch), ['ravenna']).forEach(a => {
    const src = (s.arch && s.arch[a]) || {}; arch[a] = { papal: !!src.papal, committed: !!src.committed };
  });
  const patr = {};
  PIP_PATRIARCHS.forEach(p => { patr[p.key] = { committed: !!((s.patr && s.patr[p.key]) || {}).committed }; });
  const rome = { committed: !!((s.rome || {}).committed) };
  const caliph = { active: !!((s.caliph || {}).active), committed: !!((s.caliph || {}).committed) };
  return { pos, arch, patr, rome, caliph };
}
function _pipPatrCtrl(city) {
  const c = _pipCurrentControl(city);
  return _PIP_CHRISTIAN.includes(c) ? c : null;   // controlling major, or null (inactive)
}
function _pipPatrToggle(key) {
  const p = PIP_PATRIARCHS.find(x => x.key === key);
  if (!p || !_pipPatrCtrl(p.city)) return;
  _pipStems.patr[key].committed = !_pipStems.patr[key].committed;
  _pipSaveStems(); _pipRenderStems();
  _pipLogStems(`Patriarch of ${p.name} ${_pipStems.patr[key].committed ? 'committed' : 'uncommitted'}`);
}
function _pipRomeToggle() {
  _pipStems.rome.committed = !_pipStems.rome.committed;
  _pipSaveStems(); _pipRenderStems();
  _pipLogStems(`The Pope (Rome) ${_pipStems.rome.committed ? 'committed' : 'uncommitted'}`);
}
function _pipCaliphActivate() {
  _pipStems.caliph.active = !_pipStems.caliph.active;
  if (!_pipStems.caliph.active) _pipStems.caliph.committed = false;
  _pipSaveStems(); _pipRenderStems();
  _pipLogStems(`The Caliph ${_pipStems.caliph.active ? 'activated' : 'deactivated'}`);
}
function _pipCaliphToggle() {
  if (!_pipStems.caliph.active) return;
  _pipStems.caliph.committed = !_pipStems.caliph.committed;
  _pipSaveStems(); _pipRenderStems();
  _pipLogStems(`The Caliph ${_pipStems.caliph.committed ? 'committed' : 'uncommitted'}`);
}
function _pipPatrRowHtml(key, name, power, active, committed, effect, sub) {
  const col = active && power ? _pipPowerColor(power) : '#8a8a8a';
  const ctrl = active ? _pipPowerLabel(power) : (sub || 'inactive');
  const btn = active
    ? `<button class="pip-patr-btn" data-k="${esc(key)}">${committed ? '⚑ committed' : 'commit'}</button>`
    : '<span class="text-muted text-xs">(inactive)</span>';
  return `<div class="pip-patr-row${committed && active ? ' committed' : ''}">
    <span class="pip-patr-dot" style="background:${col}"></span>
    <div class="pip-patr-name"><strong>${esc(name)}</strong> <span class="text-muted text-xs">${esc(ctrl)}</span></div>
    ${btn}
    <div class="pip-patr-eff text-xs text-muted">${esc(effect)}</div></div>`;
}
function _pipSaveStems() { _pipPersist('stems').catch(() => {}); }   // three-way-merge save (see _PIP_PANELS)
function _pipLogStems(text) {
  if (typeof CastleAPI === 'undefined' || !currentGameId) return;
  CastleAPI.postMessage(currentGameId, `⛪ ${text}`, activeFaction || null).then(() => CastleAPI.getLog(currentGameId)).then(renderLog).catch(() => {});
}
function renderPipStems(game) {
  const section = qs('#pip-stems-section'); if (!section) return;
  if (!game || game.game_type_code !== 'pip') { section.hidden = true; return; }
  section.hidden = false; _pipGameId = game.id;
  if (!_pipStemsWired) {
    _pipStemsWired = true;
    qs('#pip-stems-toggle')?.addEventListener('click', () => {
      const body = qs('#pip-stems-body'), btn = qs('#pip-stems-toggle');
      const h = body.style.display === 'none'; body.style.display = h ? '' : 'none'; btn.textContent = h ? 'Hide' : 'Show';
    });
  }
  const server = _pipStemsFromServer(game);
  if (_pipStems === null || !_pipStemsDirty) { _pipStems = JSON.parse(JSON.stringify(server)); _pipAdoptBase('stems', game); }
  else if (JSON.stringify(server) === JSON.stringify(_pipStems)) _pipStemsDirty = false;
  _pipRenderStems();
}
function _pipStemMove(key, dir) {   // -1 toward Imperial, +1 toward Papal
  const from = _pipStems.pos[key], to = from + dir;
  if (to < 0 || to > 4) return;
  const cost = _stemCost(from, to);
  _pipStems.pos[key] = to; _pipSaveStems(); _pipRenderStems();
  _pipLogStems(`${PIP_STEMS.find(s => s.key === key).name} → ${PIP_STEM_COLS[to].label} (cost ${cost})`);
}
function _pipArchToggleCommit(a) {
  _pipStems.arch[a].committed = !_pipStems.arch[a].committed;
  _pipSaveStems(); _pipRenderStems();
  _pipLogStems(`${PIP_ARCH[a]} ${_pipStems.arch[a].committed ? 'committed' : 'uncommitted'}`);
}
function _pipArchConvert(a) {
  _pipStems.arch[a].papal = !_pipStems.arch[a].papal;
  _pipSaveStems(); _pipRenderStems();
  _pipLogStems(`${PIP_ARCH[a]} archbishop → ${_pipStems.arch[a].papal ? 'Papal' : 'Imperial'}`);
}
// Crown a red (Imperial) archbishop as the Antipope: it leaves the archbishop
// panel and takes the field as an HRE Antipope leader on the map, in its own
// see. Only one antipope may exist at a time.
function _pipArchToAntipope(a) {
  if (isObserver) return;
  if ((_pipMarkers || []).some(m => m.kind === 'antipope')) { alert('There is already an antipope on the map.'); return; }
  const st = _pipStems.arch[a];
  if (!st || st.papal) return;   // only an Imperial (red) archbishop can become Antipope
  _pipMarkers.push({ kind: 'antipope', city: a, name: 'Antipope', power: 'hre', fromArch: a });
  _pipCommitMarkers();   // saves the marker, refreshes the map + re-renders the archbishop panel
  _pipLogStems(`${PIP_ARCH[a]} archbishop crowned Antipope — placed on the map at ${_pipCityName(a)}`);
}
// Undo: the Antipope stands down and returns to being that archbishop (removed
// from the map, back in the archbishop panel).
function _pipAntipopeToArch(a) {
  if (isObserver) return;
  const idx = (_pipMarkers || []).findIndex(m => m.kind === 'antipope' && m.fromArch === a);
  if (idx < 0) return;
  _pipMarkers.splice(idx, 1);
  _pipCommitMarkers();
  _pipLogStems(`Antipope stood down — ${PIP_ARCH[a]} returns to the archbishops`);
}
function _pipArchChip(a) {
  const st = _pipStems.arch[a] || { papal: false, committed: false };
  // This archbishop is currently serving as the Antipope on the map.
  const isAntipope = (_pipMarkers || []).some(m => m.kind === 'antipope' && m.fromArch === a);
  if (isAntipope) {
    const ro = isObserver ? '' : `<button class="pip-arch-restore" data-a="${esc(a)}" title="Stand down the Antipope — remove from the map and return ${esc(PIP_ARCH[a])} to the archbishops">↩</button>`;
    return `<span class="pip-arch pip-arch-is-antipope" style="background:${_pipPowerColor('hre')}" title="${esc(PIP_ARCH[a])} has been crowned Antipope — on the map at ${esc(_pipCityName(a))}">☨ Antipope <span class="text-xs" style="opacity:.85">(${esc(PIP_ARCH[a])})</span>${ro}</span>`;
  }
  const bg = st.papal ? '#7b4d96' : '#c0392b';
  const eff = PIP_ARCH_STEM.has(a) ? 'Commit → +1 influence' : 'Commit → spend 2 CP';
  // A red (Imperial) archbishop can be crowned Antipope — only one at a time.
  const anyAntipope = (_pipMarkers || []).some(m => m.kind === 'antipope');
  const anti = (!isObserver && !st.papal && !anyAntipope)
    ? `<button class="pip-arch-antipope-btn" data-a="${esc(a)}" title="Crown ${esc(PIP_ARCH[a])} as the Antipope — places an Antipope on the map at ${esc(_pipCityName(a))}">☨</button>`
    : '';
  const btns = isObserver ? '' : `<button class="pip-arch-commit" data-a="${esc(a)}" title="Commit / uncommit">⚑</button><button class="pip-arch-conv" data-a="${esc(a)}" title="Convert loyalty (Imperial ↔ Papal)">⇄</button>${anti}`;
  return `<span class="pip-arch${st.committed ? ' committed' : ''}" style="background:${bg}" title="${esc(PIP_ARCH[a])} — ${st.papal ? 'Papal' : 'Imperial'}${st.committed ? ' · committed' : ''} · ${eff}">${esc(PIP_ARCH[a])}${btns}</span>`;
}
function _pipTrackHtml(pos) {
  return PIP_STEM_COLS.map((c, i) => `<div class="pip-stem-cell${i === pos ? ' active' : ''}" style="background:${c.bg};color:${c.ink}" title="${esc(c.label)}">${i === pos ? '●' : ''}</div>`).join('');
}
function _pipRenderStems() {
  const wrap = qs('#pip-stems-body-inner'); if (!wrap) return;
  let html = `<div class="pip-stem-row head"><div class="pip-stem-lbl"></div><div class="pip-stem-btn-sp"></div><div class="pip-stem-track">${PIP_STEM_COLS.map(c => `<div class="pip-stem-colh">${esc(c.label)}</div>`).join('')}</div><div class="pip-stem-btn-sp"></div><div class="pip-stem-arch"></div></div>`;
  PIP_STEMS.forEach(st => {
    const pos = _pipStems.pos[st.key];
    html += `<div class="pip-stem-row">
      <div class="pip-stem-lbl"><strong>${esc(st.name)}</strong> <span class="text-muted text-xs">${esc(st.seat)}</span></div>
      <button class="pip-stem-btn" data-k="${esc(st.key)}" data-d="-1" ${pos <= 0 ? 'disabled' : ''} title="Toward Imperial">◀${pos > 0 ? ' ' + _stemCost(pos, pos - 1) : ''}</button>
      <div class="pip-stem-track">${_pipTrackHtml(pos)}</div>
      <button class="pip-stem-btn" data-k="${esc(st.key)}" data-d="1" ${pos >= 4 ? 'disabled' : ''} title="Toward Papal">${pos < 4 ? _stemCost(pos, pos + 1) + ' ' : ''}▶</button>
      <div class="pip-stem-arch">${st.arch.map(_pipArchChip).join('')}</div>
    </div>`;
  });
  html += `<div class="text-muted text-xs" style="margin:.4rem 0 .2rem">Fixed loyalty (cannot change)</div>`;
  PIP_FIXED_TERR.forEach(t => {
    html += `<div class="pip-stem-row locked">
      <div class="pip-stem-lbl"><strong>${esc(t.name)}</strong> <span class="text-muted text-xs">${esc(t.seat)}</span></div>
      <div class="pip-stem-btn-sp"></div>
      <div class="pip-stem-track">${_pipTrackHtml(t.pos)}</div>
      <div class="pip-stem-btn-sp"></div>
      <div class="pip-stem-arch">${t.arch.map(_pipArchChip).join('')}</div>
    </div>`;
  });
  html += `<div class="pip-stem-row"><div class="pip-stem-lbl"><strong>Papal States</strong> <span class="text-muted text-xs">Ravenna</span></div><div class="pip-stem-btn-sp"></div><div class="pip-stem-track" style="visibility:hidden"></div><div class="pip-stem-btn-sp"></div><div class="pip-stem-arch">${_pipArchChip('ravenna')}</div></div>`;
  html += `<div class="text-muted text-xs" style="margin:.35rem 0 .1rem">Archbishop commit: stem sees → +1 influence · Burgundy / Italy / Ravenna → spend 2 CP.</div>`;
  // ── Patriarchs (Pentarchy) ──
  html += `<div class="text-muted text-xs" style="margin:.6rem 0 .2rem;font-weight:700;color:var(--ink-soft)">Patriarchs (Pentarchy) — commit to extend an impulse</div>`;
  const _popeKey = (typeof _rulersForGame === 'function' && currentGame ? (_rulersForGame(currentGame) || {}).papacy : null);
  const _pp = _popeKey ? _pipPopePowers(_popeKey) : { committed: '', passive: '' };
  const _popeNm = (_rulerLookup(_popeKey) || {}).name || 'the Pope';
  const _romeDesc = 'On the map (the Pope moves and fights). Always the Papacy.'
    + (_pp.committed ? ` — When committed (${_popeNm}): ${_pp.committed}` : ` — ${_popeNm} has no committed superpower.`);
  html += _pipPatrRowHtml('rome', 'Rome — the Pope', 'papacy', true, _pipStems.rome.committed, _romeDesc, null);
  PIP_PATRIARCHS.forEach(p => {
    const power = _pipPatrCtrl(p.city), active = !!power;
    html += _pipPatrRowHtml(p.key, p.name, power || 'byzantium', active, _pipStems.patr[p.key].committed, p.commit, `held by ${_pipPowerLabel(_pipCurrentControl(p.city))}`);
  });
  const cal = _pipStems.caliph, calCol = cal.active ? _pipPowerColor('seljuk') : '#8a8a8a';
  html += `<div class="pip-patr-row${cal.committed && cal.active ? ' committed' : ''}">
    <span class="pip-patr-dot" style="background:${calCol}"></span>
    <div class="pip-patr-name"><strong>Caliph</strong> <span class="text-muted text-xs">Mesopotamia${cal.active ? '' : ' · inactive'}</span></div>
    <button class="pip-caliph-act">${cal.active ? 'active ✓ — deactivate' : 'activate (event)'}</button>
    ${cal.active ? `<button class="pip-patr-btn pip-caliph-cmt">${cal.committed ? '⚑ committed' : 'commit'}</button>` : ''}
    <div class="pip-patr-eff text-xs text-muted">Muslim religious leader; activated by event.</div></div>`;
  wrap.innerHTML = html;
  wrap.querySelectorAll('.pip-stem-btn[data-k]').forEach(b => b.addEventListener('click', () => { if (!b.disabled) _pipStemMove(b.dataset.k, +b.dataset.d); }));
  wrap.querySelectorAll('.pip-arch-commit').forEach(b => b.addEventListener('click', () => _pipArchToggleCommit(b.dataset.a)));
  wrap.querySelectorAll('.pip-arch-conv').forEach(b => b.addEventListener('click', () => _pipArchConvert(b.dataset.a)));
  wrap.querySelectorAll('.pip-arch-antipope-btn').forEach(b => b.addEventListener('click', () => _pipArchToAntipope(b.dataset.a)));
  wrap.querySelectorAll('.pip-arch-restore').forEach(b => b.addEventListener('click', () => _pipAntipopeToArch(b.dataset.a)));
  wrap.querySelectorAll('.pip-patr-btn[data-k]').forEach(b => b.addEventListener('click', () => { b.dataset.k === 'rome' ? _pipRomeToggle() : _pipPatrToggle(b.dataset.k); }));
  wrap.querySelector('.pip-caliph-act')?.addEventListener('click', _pipCaliphActivate);
  wrap.querySelector('.pip-caliph-cmt')?.addEventListener('click', _pipCaliphToggle);
}

// The scattered PIP boards are grouped into one tabbed panel (#pip-tabs). JS
// MOVES the existing section nodes into per-tab panels — moving preserves each
// node's state, so the map keeps its pan/zoom when you tab away and back.
const _PIP_TABS = [
  { id: 'map',     label: '🗺 Map',                            sections: ['pip-board-section'] },
  { id: 'minors',  label: 'Minor Powers & Religion',          sections: ['pip-minors-section', 'pip-religion-section'] },
  { id: 'diplo',   label: 'Diplomacy',                        sections: ['pip-diplomacy-section'] },
  { id: 'stems',   label: 'Loyalty · Archbishops · Patriarchs', sections: ['pip-stems-section'] },
  { id: 'reforms', label: 'Reforms & Abbeys',                 sections: ['pip-reforms-section', 'pip-abbeys-section'] },
  { id: 'trade',   label: 'Trade',                            sections: ['pip-trade-section'] },
  { id: 'norman',  label: 'Norman Conquests',                 sections: ['pip-norman-section'] },
  { id: 'aid',     label: "Player's Aid",                     sections: ['pip-aid-section'] },
];
// Player's Aid: the PDF's pages as images (phones can't show an inline PDF),
// built by scripts/pip/pip_aid_pages.py. Index chips jump to a page.
const _PIP_AID_PAGES = 19, _PIP_AID_VER = 14;
const _PIP_AID_TOC = [
  [1, 'Powers · Cards · Sequence'], [2, 'Action Summary'], [3, 'Turn 1 Opening · Combat'],
  [4, 'Religious Leaders'], [5, 'Diplomacy · Winter · Plague'], [6, 'Civil War'],
  [7, 'Crusade · Excommunication'], [8, 'Reform · Conclave'], [9, 'Schism · Stems · Cathedrals'],
  [10, 'Normandy · Special Spaces'], [11, 'Minors · Trade'], [12, 'Trade Goods · Plunder'],
  [13, 'Anatolian Collapse'], [14, 'Victory'], [15, 'Reference Tables'],
];
function _pipRenderAid() {
  const section = qs('#pip-aid-section'); if (!section) return;
  section.hidden = false;
  const pages = qs('#pip-aid-pages');
  if (pages.childElementCount) return;
  for (let i = 1; i <= _PIP_AID_PAGES; i++) {
    const n = String(i).padStart(2, '0');
    const img = el('img', 'pip-aid-page');
    img.id = `pip-aid-p${i}`; img.loading = 'lazy'; img.decoding = 'async';
    img.width = 1191; img.height = 1684; img.alt = `Player's Aid, page ${i}`;
    img.src = `/castle/static/img/pip-aid/p${n}.webp?v=${_PIP_AID_VER}`;
    // Tap a page to open it alone, where a phone can pinch-zoom it.
    const a = el('a'); a.href = img.src; a.target = '_blank'; a.rel = 'noopener'; a.title = 'Open this page';
    a.appendChild(img); pages.appendChild(a);
  }
  const toc = qs('#pip-aid-toc');
  toc.innerHTML = _PIP_AID_TOC.map(([p, t]) => `<button class="tm-aid-btn" data-p="${p}">${esc(t)}</button>`).join('');
  toc.querySelectorAll('[data-p]').forEach(b => b.addEventListener('click', () => {
    qs(`#pip-aid-p${b.dataset.p}`)?.scrollIntoView({ behavior: 'smooth', block: 'start' });
  }));
}
let _pipActiveTab = 'map';
function _pipBuildTabs() {
  const host = qs('#pip-tabs');
  if (!host || host._built) return;
  host._built = true;
  const bar = el('div', 'pip-tabbar');
  const panels = el('div', 'pip-tabpanels');
  _PIP_TABS.forEach(t => {
    const btn = el('button', 'pip-tab'); btn.dataset.tab = t.id; btn.textContent = t.label;
    btn.addEventListener('click', () => _pipShowTab(t.id));
    bar.appendChild(btn);
    const panel = el('div', 'pip-tabpanel'); panel.dataset.tab = t.id;
    t.sections.forEach(sid => { const s = document.getElementById(sid); if (s) panel.appendChild(s); });
    panels.appendChild(panel);
  });
  host.appendChild(bar); host.appendChild(panels);
}
function _pipShowTab(name) {
  const host = qs('#pip-tabs'); if (!host) return;
  _pipActiveTab = name;
  host.querySelectorAll('.pip-tabpanel').forEach(p => { p.style.display = (p.dataset.tab === name) ? '' : 'none'; });
  host.querySelectorAll('.pip-tab').forEach(b => b.classList.toggle('active', b.dataset.tab === name));
}
// ── Castles of Sand (beta) ────────────────────────────────────────────────────
// A CASTLE turn is one year (1110 is Turn 1); each year is the New Year phase
// and six player turns, each followed by its interim and seasonal event.
const COS_START_YEAR = 1110;
const COS_SEASONS = ['Recruit', 'Popularity and Strife', 'Trade', 'Administration', 'Harvest', 'Year End'];
const COS_STAGES = { new_year: 'New Year', bid: 'New Year', order: 'New Year', main: 'New Year', player: 'Player Phase', interim: 'Interim', year_end: 'Year over' };
const _cosYear = game => COS_START_YEAR + Math.max(1, game.current_turn || 1) - 1;
const _cosLabel = id => (COS_FACTIONS.find(f => f.id === id) || {}).short
  || (COS_FACTIONS.find(f => f.id === id) || {}).label || id;

function renderCos(game, hand = []) {
  const section = qs('#cos-section');
  if (!section) return;
  const cos = game && game.game_type_code === 'cos' ? (game.game_variables || {}).cos : null;
  section.hidden = !cos;
  if (!cos) { section.innerHTML = ''; return; }
  const t = Math.min(6, Math.max(1, cos.turn_in_year || 1));
  const order = (cos.order || []).map((p, i) =>
    `<li class="${p === cos.dominant ? 'cos-dominant' : ''}"><span class="faction-${esc(p)}">${i + 1}. ${esc(_cosLabel(p))}</span></li>`).join('');
  const seasons = COS_SEASONS.map((s, i) =>
    `<li class="${i + 1 === t ? 'cos-now' : ''}">${i + 1}. ${esc(s)}</li>`).join('');
  section.innerHTML = `
    <div class="pip-board-head"><strong>🏰 Castles of Sand — Year ${_cosYear(game)}</strong>
      <span class="text-muted text-xs">— beta: the board is moved by hand, no rules are enforced yet · scenario ${esc(cos.scenario || '1110')}</span></div>
    <div class="cos-calendar">
      <div><div class="section-title">Turn order</div><ol class="cos-order">${order}</ol></div>
      <div><div class="section-title">${esc(COS_STAGES[cos.stage] || 'Turn')} · turn ${t} of 6</div><ol class="cos-seasons">${seasons}</ol></div>
    </div>${_cosOfferHtml(game, cos, hand)}`;
  section.querySelectorAll('[data-cos-keep]').forEach(b => b.addEventListener('click', async () => {
    b.disabled = true;
    try { await CastleAPI.cosKeepOffer(game.id, Number(b.dataset.cosKeep), activeFaction); await loadGameDetail(game.id); }
    catch (e) { b.disabled = false; alert(e.message); }
  }));
}

// Castles of Sand: the cards whose rarity line says Mandatory, marked as in VQ, a
// reminder only (Daniel Hartsig, 18 Dec 2026): "Rarity: Rare, Mandatory".
function _cosMandatoryBadge(game, c) {
  if (!game || game.game_type_code !== 'cos' || !c) return '';
  return /Rarity:[^\n]*\bMandatory\b/.test(c.description || '')
    ? ' <span class="badge badge-mandatory" title="Mandatory event (the rarity line of the card)">mandatory</span>' : '';
}

// The 1110 set-up gives each set two cards: keep one, the other goes back face
// down to its deck (Scenario Guide 2019, 8.3). Only the holder sees the choice.
function _cosOfferHtml(game, cos, hand) {
  const ids = ((cos.offers || {})[activeFaction]) || [];
  if (!ids.length) {
    const waiting = Object.keys(cos.offers || {});
    return waiting.length ? `<p class="text-muted text-xs" style="margin-top:.5rem">Opening choice still to make: ${waiting.map(w => esc(_cosLabel(w))).join(', ')}.${cos.deal_pending ? ' The event decks are built and the hands dealt once every power has chosen.' : ''}</p>` : '';
  }
  const cards = ids.map(id => (hand || []).find(i => i.id === id)).filter(Boolean);
  return `<div class="cos-offer"><div class="section-title">Your opening choice</div>
    <p class="text-muted text-xs">Keep one of these two cards; the other goes back face down to its deck. Your choice is secret: the others only learn that you have chosen.${cos.deal_pending ? ' The event decks are built and the hands dealt once every power has chosen.' : ''}</p>
    ${cards.map(i => `<div class="cos-offer-card"><strong>${esc(i.card.name)}</strong>${_cosMandatoryBadge(game, i.card)} <span class="text-muted text-xs">${esc(_cardValueLabel(i.card, game))} · ${esc(i.deck_type === 'response' ? 'Response' : 'Main Event')}</span>
      <p class="hand-card-desc visible">${esc(i.card.description || '')}</p>
      <button class="btn-primary btn-sm" data-cos-keep="${i.id}">Keep this one</button></div>`).join('')}</div>`;
}

async function renderPipBoard(game) {
  const section = qs('#pip-board-section');
  if (!section) return;
  const _tabsHost = qs('#pip-tabs');
  if (!game || game.game_type_code !== 'pip' || typeof PipBoard === 'undefined') {
    section.hidden = true;
    if (_tabsHost) _tabsHost.hidden = true;
    // Drop any PIP marker state from a previously-viewed PIP game so the PIP
    // sync helpers can never run against a non-PIP game in the same session.
    _pipMarkers = null;
    return;
  }
  section.hidden = false;
  if (_tabsHost) { _pipBuildTabs(); _tabsHost.hidden = false; _pipShowTab(_pipActiveTab); _pipRenderAid(); }
  const canvas = qs('#pip-board-canvas');
  _pipGameId = game.id;

  try {
    if (!_pipBoardDef) {
      const res = await fetch('/castle/static/data/pip-board.json', { cache: 'no-cache' });
      if (!res.ok) throw new Error(`board ${res.status}`);
      _pipBoardDef = await res.json();
    }
  } catch (err) {
    // Without the board there is no local copy of the map: everything worked
    // out from it (leaders, keys, VP) must wait, or it would be saved as an
    // empty map (13 November 2026: a PIP map lost this way).
    // (The empty list stays local: a panel saves only from a base it took
    // from the server, and VP/hand sizes wait for _pipMapLoaded().)
    _pipMarkers = []; _pipRenderedGameId = null; _pipCtrl = null;
    reportClientEvent('load_failed', `PIP map: ${err.message}`, game.id);
    canvas.innerHTML = `<p class="text-muted text-sm">Map unavailable (${esc(err.message)}). Reload the page: nothing on the map changes until it loads.</p>`;
    return;
  }

  _pipWireControls();

  // Marker state lives server-side in game_variables.pip_markers so every
  // player sees the same map. Rebuild the SVG only on game change (preserves
  // pan/zoom); otherwise just sync the marker layer if another player edited it.
  const _clone = (x) => JSON.parse(JSON.stringify(x || []));
  const serverMarkers = (game.game_variables && game.game_variables.pip_markers) || null;
  // Always consolidate: existing games / the initial board may hold multiple
  // same-type stacks per place, and the server copy stays un-consolidated until
  // a change persists it.
  // A turn advance is an authoritative sync point: the backend applies Winter
  // cleanup (e.g. removing all plunder markers) to the shared state, so local
  // pending edits must NOT win over it — adopt the server copy on a turn change.
  const _turnChanged = _pipRenderedTurn != null && _pipRenderedTurn !== game.current_turn;
  if (_pipRenderedGameId !== game.id || !_pipCtrl) {
    const raw = serverMarkers ? _clone(serverMarkers) : _clone(_pipBoardDef.initialMarkers);
    _pipMarkers = _pipConsolidateMarkers(raw);
    _pipAdoptBase('markers', game);
    _pipMarkersDirty = false;
    _pipCtrl = PipBoard.render(canvas, _pipBoardDef, {
      markers: _pipAnnotate(_pipMarkers),
      showMarkers: _pipMarkersVisible,
      onCityClick: _pipOnCityClick,
    });
    const _drawRaw = _pipCtrl.setMarkers;
    _pipCtrl.setMarkers = (list) => { _drawRaw(_pipAnnotate(list)); _pipRenderBoxes(); };
    _pipRenderedGameId = game.id;
    // Persist the collapse so the server copy is clean too (only when it changed).
    if (serverMarkers && JSON.stringify(_pipMarkers) !== JSON.stringify(serverMarkers)) _pipSaveMarkers();
  } else if (serverMarkers) {
    const srv = _pipConsolidateMarkers(_clone(serverMarkers));   // compare/sync against the CONSOLIDATED server state
    const same = JSON.stringify(srv) === JSON.stringify(_pipMarkers);
    if (same) _pipMarkersDirty = false;            // our save landed
    else if (!_pipMarkersDirty || _turnChanged) {  // another player changed it, or the turn advanced (Winter cleanup wins)
      _pipMarkers = srv;
      _pipAdoptBase('markers', game);
      _pipMoving = null;   // marker indices of a half-made move no longer apply
      _pipMarkersDirty = false;
      _pipCtrl.setMarkers(_pipMarkers);
    }
  }
  _pipRenderedTurn = game.current_turn;
  _pipRenderKeysPanel();
  _pipRenderBoxes();
}

// Persist the marker state to the shared game (silent: no action-log entry).
function _pipSaveMarkers() { _pipPersist('markers').catch(() => {}); }   // three-way-merge save (see _PIP_PANELS)
const _pipCityById = (id) => (_pipBoardDef?.cities || []).find(c => c.id === id);
const _pipSeaById = (id) => (_pipBoardDef?.seas || []).find(s => s.id === id);
const _pipLocById = (id) => _pipCityById(id) || _pipSeaById(id) || _pipOffboardById(id);
// Ships and naval leaders may sit at sea; land units and non-naval leaders can't.
const _pipCanBeAtSea = (m) => m.kind === 'ship' || m.kind === 'naval_leader'
  || (m.kind === 'leader' && m.naval != null);
// Holding boxes: the Turn Track on the map, and the off-board boxes (Crusade,
// Foreign Wars): no controller, units are only parked there.
const _PIP_HOLDING_BOXES = ['turn_track', ..._PIP_OFFBOARD.map(b => b.id), ..._PIP_OLD_BOXES.map(b => b.id)];
const _pipIsHoldingBox = (id) => _PIP_HOLDING_BOXES.includes(id);

// Apply the control-marker rules. Returns a human-readable status string.
function _pipAssignControl(cityId, power) {
  const city = _pipCityById(cityId);
  if (!city) return '';
  if (city.shape === 'region') return `${city.name}: fixed control (no change)`;  // Mesopotamia/France
  const prev = _pipCurrentControl(cityId);   // effective controller before
  _pipMarkers = _pipMarkers.filter(m => !(m.city === cityId && m.kind === 'control'));
  const isKey = city.shape === 'key';
  const cols = city.colors || [];
  const plabel = _pipPowerLabel(power);
  let msg;
  if (_PIP_MAJORS.includes(power)) {
    if (isKey) {
      _pipMarkers.push({ city: cityId, kind: 'control', power, shape: 'square' });
      msg = `${city.name}: ${plabel} key (square CM)`;
    } else if (cols.length === 1 && cols[0] === power) {
      msg = `${city.name}: ${plabel} (base colour, no CM)`;
    } else {
      _pipMarkers.push({ city: cityId, kind: 'control', power, shape: 'hexagon' });
      msg = `${city.name}: ${plabel} control (hex CM)`;
    }
  } else if (power === 'grey') {
    // independent: no CM only when the base is already plain grey; otherwise a
    // grey CM is needed (major-base like Damascus, or any bicolour city).
    if (cols.length === 1 && cols[0] === 'grey') {
      msg = `${city.name}: Independent (base colour, no CM)`;
    } else {
      _pipMarkers.push({ city: cityId, kind: 'control', power: 'grey', shape: isKey ? 'square' : 'hexagon' });
      msg = `${city.name}: Independent (grey CM)`;
    }
  } else {
    // minor power: control shown by base colour, never a CM
    msg = `${city.name}: ${plabel} (base colour, no CM)`;
  }
  _pipSaveMarkers();
  _pipCtrl?.setMarkers(_pipMarkers);
  _pipRenderKeysPanel();
  const now = _pipCurrentControl(cityId);     // effective controller after
  if (now !== prev) _pipLogControlChange(city, prev, now);
  return msg;
}

// Record a control change in the shared Journal (attributed to the acting power).
function _pipLogControlChange(city, prev, now) {
  if (typeof CastleAPI === 'undefined' || !currentGameId) return;
  const text = `🚩 ${city.name}: ${_pipPowerLabel(prev)} → ${_pipPowerLabel(now)} control`;
  CastleAPI.postMessage(currentGameId, text, activeFaction || null)
    .then(() => CastleAPI.getLog(currentGameId))
    .then(renderLog)
    .catch(() => { /* ignore — marker state already updated locally */ });
}

// Record a marker change (add / move / remove a unit) in the shared Journal.
function _pipLogMarker(text) {
  if (typeof CastleAPI === 'undefined' || !currentGameId) return;
  CastleAPI.postMessage(currentGameId, text, activeFaction || null)
    .then(() => CastleAPI.getLog(currentGameId))
    .then(renderLog)
    .catch(() => { /* ignore — marker state already saved */ });
}
const _pipCityName = (id) => _pipLocById(id)?.name || id;

// A picked unit is found again by reference, falling back to its identity, so a
// board refresh between picking and dropping never moves the wrong stack.
function _pipResolvePick(p) {
  let i = p.ref ? _pipMarkers.indexOf(p.ref) : -1;
  if (i < 0 && p.key) i = _pipMarkers.findIndex(m => _pipUnitKey(m) === p.key);
  if (i < 0 && Number.isInteger(p.idx) && _pipMarkers[p.idx] && (!p.key || _pipUnitKey(_pipMarkers[p.idx]) === p.key)) i = p.idx;
  return i;
}
const _pipUnitKey = (m) => [m.city, m.kind, m.power, m.ttype || '', m.name || '', m.loanedTo || ''].join('|');
function _pipPick(idx, count) {
  const m = _pipMarkers[idx];
  return { idx, count, ref: m, key: m ? _pipUnitKey(m) : null };
}
const _pipIsCountUnit = (m) => !!m && (m.kind === 'troops' || m.kind === 'ship');

// Drop the picked-up units on a place. A count below the full stack splits it:
// the rest stays behind. One journal line says what moved and what stayed.
function _pipExecuteMove(cityId) {
  const isSea = !!_pipSeaById(cityId);
  let picks = (_pipMoving || []).map(p => {
    const i = _pipResolvePick(p);
    return i >= 0 ? { mk: _pipMarkers[i], count: p.count } : null;
  }).filter(Boolean);
  if (!picks.length) { _pipMoving = null; _pipRenderCityPanel(_pipSelectedCity); return; }
  if (isSea) {
    const eligible = picks.filter(p => _pipCanBeAtSea(p.mk));
    if (!eligible.length) { _pipMoving = null; _pipRenderCityPanel(_pipSelectedCity); alert('Only ships and naval leaders can move to a sea zone.'); return; }
    if (eligible.length < picks.length) alert('Only the naval units were moved to the sea — land units can\'t sit at sea.');
    picks = eligible;
  }
  const fromCity = picks[0].mk.city;
  if (cityId === fromCity) { _pipMoving = null; _pipRenderCityPanel(cityId); return; }
  const before = JSON.parse(JSON.stringify(_pipMarkers));
  // Describe what moves (and what stays) before the split changes the counts.
  const moved = [], stay = [];
  picks.forEach(({ mk, count: qty }) => {
    const n = (_pipIsCountUnit(mk) && qty != null) ? qty : mk.count;
    moved.push(_pipUnitLabel(_pipIsCountUnit(mk) ? { ...mk, count: n } : mk));
    if (_pipIsCountUnit(mk) && n < (mk.count || 0)) stay.push(_pipUnitLabel({ ...mk, count: (mk.count || 0) - n }));
  });
  picks.forEach(({ mk, count: qty }) => {
    const full = mk.count || 0;
    if (_pipIsCountUnit(mk) && qty != null && qty < full) {
      mk.count = full - qty;                                    // remainder stays
      _pipMarkers.push({ ...mk, city: cityId, count: qty });    // split-off stack moves
    } else {
      mk.city = cityId;                                         // whole unit
    }
  });
  const bad = _pipNewlyUnfit(before, _pipConsolidateMarkers(_pipMarkers));
  if (bad.length) {   // as at the table: no small counters left to split with
    _pipMarkers = before; _pipMoving = null; _pipRenderCityPanel(fromCity);
    alert(`No counters left to make that split (${bad.join(', ')}). Move a different amount.`);
    return;
  }
  _pipCommitMarkers();   // consolidates at the destination
  _pipLogMarker(`⤳ ${_pipCityName(fromCity)} → ${_pipCityName(cityId)}: ${moved.join(', ')}`
    + (stay.length ? ` (${stay.join(', ')} stay in ${_pipCityName(fromCity)})` : ''));
  _pipMoving = null;
  _pipSelectedCity = cityId;
  _pipRenderCityPanel(cityId);
}

// Where a set of units can go from here: the places joined to it by a road or
// a pass; for naval units the seas of its ports (or, at sea, the ports on that
// sea and the seas beside it); and the off-map boxes. Anything else can still
// be reached by clicking the map.
function _pipMoveDestinations(fromId, naval) {
  const def = _pipBoardDef || {};
  const out = new Map();
  const add = (id, group) => { if (id && id !== fromId && _pipLocById(id) && !out.has(id)) out.set(id, group); };
  const fromSea = _pipSeaById(fromId);
  if (fromSea) {
    (def.cities || []).forEach(c => { if ((c.ports || []).some(p => p.sea === fromId)) add(c.id, 'port'); });
    (def.seaDivisions || []).forEach(d => {
      const bt = d.between || [];
      if (bt.includes(fromId)) bt.forEach(s => add(s, 'sea'));
    });
  } else {
    (def.edges || []).forEach(e => {
      if (e.from === fromId) add(e.to, e.type === 'pass' ? 'pass' : 'road');
      else if (e.to === fromId) add(e.from, e.type === 'pass' ? 'pass' : 'road');
    });
    if (naval) {
      const c = _pipCityById(fromId);
      ((c && c.ports) || []).forEach(p => add(p.sea, 'sea'));
    }
    if (!naval) _PIP_OFFBOARD.forEach(b => add(b.id, 'box'));
  }
  return [...out.entries()].map(([id, group]) => ({ id, group, name: _pipCityName(id) }))
    .sort((a, b) => (a.group === 'box') - (b.group === 'box') || a.name.localeCompare(b.name));
}

function _pipOnCityClick(cityId, focus) {
  // move mode: units were picked up — drop them on the clicked place.
  if (_pipMoving && _pipMoving.length) { _pipExecuteMove(cityId); return; }
  _pipSelectedCity = cityId;
  const inp = qs('#pip-city-search');
  if (inp && _pipCityById(cityId)) inp.value = _pipCityById(cityId).name;
  qs('#pip-city-results')?.classList.add('hidden');
  if (focus) _pipCtrl?.focusCity(cityId);   // centre the map (only when zoomed in)
  _pipRenderCityPanel(cityId);
  _pipRenderBoxes();
}

// The off-board boxes under the map, with what sits in each.
function _pipRenderBoxes() {
  const host = qs('#pip-boxes');
  if (!host || !_pipBoardDef || typeof PipBoard === 'undefined' || !PipBoard.chip) return;
  const P = _pipBoardDef.powers;
  const counters = _pipDenoms(_pipMarkers);
  const boxes = [..._PIP_OFFBOARD, ..._PIP_OLD_BOXES.filter(b => _pipMarkers.some(m => m.city === b.id))];
  host.innerHTML = boxes.map(b => {
    const chips = _pipMarkers.filter(m => m.city === b.id).flatMap(m => (m.kind === 'troops' && counters.get(m))
      ? counters.get(m).map(v => ({ ...m, count: v, denom: true })) : [m]).map(m => PipBoard.chip(_pipShow(m), P, 28)).join('');
    return `<button class="tm-vbox ${_pipSelectedCity === b.id ? 'active' : ''}" data-box="${esc(b.id)}">
      <span class="tm-vbox-name">${b.power ? `<span class="tm-swatch" style="background:${esc(P[b.power] || '#888')}"></span> ` : ''}${esc(b.name)}</span>
      <span class="tm-vbox-ctrs">${chips || '<span class="text-muted text-xs">empty</span>'}</span></button>`;
  }).join('');
  host.querySelectorAll('[data-box]').forEach(x => x.addEventListener('click', () => _pipOnCityClick(x.dataset.box)));
}

function _pipCommitMarkers() {
  _pipMarkers = _pipConsolidateMarkers(_pipMarkers);   // one flexible stack per (place, power, type)
  _pipSaveMarkers();
  _pipCtrl?.setMarkers(_pipMarkers);
  _pipRenderKeysPanel();
  // keys feed VP and hand sizes — recompute and re-render the VP centre. A key
  // changing hands shifts VP automatically, so journal the resulting change.
  if (typeof _pipVp !== 'undefined' && _pipVp) {
    _pipRenderVp();
    const vpDeltas = _pipPushVp();
    if (vpDeltas.length) _pipLogVp(`VP (keys/fortresses): ${vpDeltas.join(', ')}`);
    _pipPushHand();
  }
  // patriarch control is read from the map — refresh the stem/patriarch board
  if (typeof _pipStems !== 'undefined' && _pipStems) _pipRenderStems();
}
const _PIP_STATUS_LABEL = { unrest: 'Unrest', plunder: 'Plunder', madrasa: 'Madrasa', cathedral: 'Cathedral', plague: 'Plague', fortification: 'Fortification', hospital: 'Hospital of Saint John' };
// A leader can be excommunicated only if its power is Catholic (Muslim Seljuk /
// Fatimids and Orthodox Byzantium-after-the-Schism can't be). England, France
// and the independents are Latin Christian → treated as Catholic.
function _pipPowerReligion(power) {
  if (_PIP_MAJORS.includes(power)) return _pipMajorReligion(power);
  if (_PIP_MINORS.includes(power)) return _pipMinorReligion(power);
  return 'catholic';
}
function _pipLeaderExcommunicable(m) {
  return m && m.kind === 'leader' && _pipPowerReligion(m.power) === 'catholic';
}
// Effective command rating: an excommunicated leader has its command halved
// (round down).
const _pipLeaderCommand = (m) => (m.excom && m.lead != null) ? Math.floor(m.lead / 2) : m.lead;
// PIP-090 Song of Roland: its marker rides with William's stack (a flag on his
// leader counter, so it goes wherever he goes and leaves the map with him).
const _pipIsWilliam = (m) => m && m.kind === 'leader' && m.power === 'normandy' && /^william\b/i.test(m.name || '');
const _pipWilliamMarker = () => (_pipMarkers || []).find(_pipIsWilliam) || null;
// PIP-066 The Hospital of Saint John: its marker sits with the Crusade, in the
// Crusade box, until the Crusade ends (taken off by hand then).
const _pipHospital = () => (_pipMarkers || []).find(m => m.kind === 'hospital') || null;
const _pipCrusadeOn = () => (_pipMarkers || []).some(m => m.city === 'crusade' && (m.kind === 'troops' || m.kind === 'leader'))
  || (_pipMarkers || []).some(m => m.power === 'crusade' && (m.kind === 'troops' || m.kind === 'leader'));
function _pipPlaceHospital() {
  if (_pipHospital()) return;
  const m = { city: 'crusade', kind: 'hospital' };
  _pipMarkers.push(m); _pipCommitMarkers();
  if (_pipSelectedCity === 'crusade') _pipRenderCityPanel('crusade');
  _pipLogMarker('✚ Crusade: Hospital of Saint John marker placed: the first hit the Crusade suffers in each battle or assault it wins removes no unit (it still counts for the victor)');
}
// PIP-046 Greek Fire: a marker on the Byzantine power card, for the rest of the game.
function _pipSetGreekFire(on) {
  if (!!_pipFlags().greek_fire === !!on) return;
  _pipSetFlag('greek_fire', !!on, on ? 'Greek Fire: Byzantine squadrons also hit on a 4 for the rest of the game (even when loaned; not units loaned to Byzantium)' : 'Greek Fire marker removed from the Byzantine card');
  _pipCtrl?.setMarkers(_pipMarkers);
  if (typeof _pipRenderVp === 'function') _pipRenderVp();
  if (_pipSelectedCity) _pipRenderCityPanel(_pipSelectedCity);
}
function _pipSetRoland(on) {
  const m = _pipWilliamMarker();
  if (!m || !!m.roland === !!on) return;
  if (on) m.roland = true; else delete m.roland;
  _pipCommitMarkers();
  if (m.city) _pipRenderCityPanel(m.city);
  _pipLogMarker(on
    ? `🎺 ${_pipCityName(m.city)}: Song of Roland marker placed with ${m.name}: Normandy rolls 4 extra dice in his next battle or assault`
    : `🎺 ${_pipCityName(m.city)}: Song of Roland marker removed from ${m.name}`);
}
function _pipUnitLabel(m) {
  if (m.kind === 'antipope') return 'Antipope';
  if (m.kind === 'troops') return `${m.count}${m.ttype} ${_pipPowerLabel(m.power)}`;
  if (m.kind === 'ship') return `${m.count}${m.unit || 'SQ'} ship ${_pipPowerLabel(m.power)}${m.loanedTo ? ` → ${_pipPowerLabel(m.loanedTo)}` : ''}`;
  if (_PIP_STATUS_LABEL[m.kind]) return _PIP_STATUS_LABEL[m.kind] + (m.power ? ` ${_pipPowerLabel(m.power)}` : '');
  const s = [];
  if (m.mil != null && m.lead != null) s.push(`${m.mil}/${_pipLeaderCommand(m)}`);
  if (m.naval != null) s.push(`${m.naval}Nav`);
  return `${m.name}${s.length ? ' ' + s.join('·') : ''}${m.excom ? ' ✝excom' : ''}${m.roland ? ' 🎺Roland' : ''}`;
}
// Build (+1, obeys the force pool) or disband (−1, removes the stack at 0) a
// flexible troop/ship stack. Moving never uses the pool — only this does.
function _pipUnitAdjust(idx, delta) {
  const m = _pipMarkers[idx];
  if (!m || (m.kind !== 'troops' && m.kind !== 'ship')) return;
  const city = m.city, isShip = m.kind === 'ship';
  const step = isShip ? 2 : 1;   // a ship is built/disbanded whole (2 SQ)
  if (delta > 0) {
    const room = isShip ? _pipShipRoom(m.power) : _pipLandRoom(m.power);
    if (room < step) { alert(`${_pipPowerLabel(m.power)} is at its ${isShip ? `ship force limit (${_pipShipCap(m.power)} ships = ${_pipShipCapSQ(m.power)} SQ)` : `land force limit (${_pipLandCap(m.power)})`}.`); return; }
  }
  if (m.kind === 'troops' && (m.count || 0) + delta > 0) {
    const next = _pipMarkers.map(x => x === m ? { ...x, count: (x.count || 0) + delta } : x);
    if (delta > 0) { if (_pipBuildRefused(next, m.power)) return; }
    else {
      const bad = _pipNewlyUnfit(_pipMarkers, next);
      if (bad.length) { alert(`No counters left to take one off: ${bad.join(', ')}.`); return; }
    }
  }
  // A ship lost waits on the Turn Track (back to the pool next turn).
  if (isShip && delta < 0 && city !== 'turn_track') {
    const lost = { ...m, city: 'turn_track', count: step }; delete lost.loanedTo;
    m.count = Math.max(0, (m.count || 0) - step);
    if (m.count === 0) _pipMarkers.splice(idx, 1);
    _pipMarkers.push(lost);
    _pipCommitMarkers(); _pipRenderCityPanel(city);
    _pipLogMarker(`⚓ ${_pipCityName(city)}: 1 ${_pipPowerLabel(m.power)} ship (2 SQ) eliminated → Turn Track`);
    return;
  }
  m.count = Math.max(0, (m.count || 0) + delta * step);
  const now = m.count;
  if (m.count === 0) _pipMarkers.splice(idx, 1);
  _pipCommitMarkers(); _pipRenderCityPanel(city);
  _pipLogMarker(`${delta > 0 ? '➕ built' : '➖ disbanded'} ${isShip ? '1 ship (2 SQ)' : `1 ${m.ttype}`} ${_pipPowerLabel(m.power)} at ${_pipCityName(city)} (now ${now}${isShip ? ' SQ' : ''})`);
}
function _pipRenderCityPanel(cityId) {
  const panel = qs('#pip-city-panel');
  if (!panel) return;
  const city = _pipLocById(cityId);
  if (!city) { panel.classList.add('hidden'); return; }
  const P = _pipBoardDef.powers;
  const isSea = !!_pipSeaById(cityId);
  const isBox = _pipIsHoldingBox(cityId);
  const chip = (m, h = 30) => PipBoard.chip(_pipShow(m), P, h);
  const sw = (p) => `<span class="tm-swatch" style="background:${esc(P[p] || '#888')}"></span>`;
  const counters = _pipDenoms(_pipMarkers), overMix = _pipOverMix(_pipMarkers);
  const idxd = _pipMarkers.map((m, i) => ({ m, i })).filter(o => o.m.city === cityId);
  const picks = (_pipMoving || []).map(p => ({ p, i: _pipResolvePick(p) })).filter(x => x.i >= 0 && _pipMarkers[x.i].city === cityId);
  const cat = picks.length ? _pipMoveCat(_pipMarkers[picks[0].i]) : null;
  const pickOf = (i) => picks.find(x => x.i === i);

  let h = `<div class="tm-panel-head"><strong>${esc(city.name)}</strong>
    <span class="text-muted text-xs">${isSea ? 'sea zone' : isBox ? 'off-board box' : `${esc(city.shape || 'space')} · ${(city.colors || ['grey']).map(c => esc(_pipPowerLabel(c))).join(' / ')} home`}</span>
    <button class="btn-ghost btn-sm" data-act="close" style="margin-left:auto">✕</button></div>`;

  // control: who holds it, and a picker that places the right marker
  if (!isSea && !isBox) {
    const cm = idxd.find(o => o.m.kind === 'control');
    const who = _pipCurrentControl(cityId);
    h += `<div class="tm-row"><span class="tm-lbl">Controlled by</span>${cm ? chip(cm.m, 28) : sw(who)} <strong>${esc(_pipPowerLabel(who))}</strong>
      <span class="text-muted text-xs">${cm ? (cm.m.shape === 'square' ? 'square marker' : 'hex marker') : 'home colour, no marker'}</span>`;
    h += city.shape === 'region'
      ? `<span class="text-muted text-xs" style="margin-left:auto">fixed control</span>`
      : `<select id="pip-ctl-power" style="margin-left:auto" title="Change who controls ${esc(city.name)}">${_pipPowerOptions(city).map(p =>
          `<option value="${esc(p)}"${p === who ? ' selected' : ''}>${esc(_pipPowerLabel(p))}${(city.colors || [])[0] === p ? ' (home)' : ''}</option>`).join('')}</select>`;
    h += `</div>`;
  }

  // what is here: stacks, leaders, status markers
  idxd.filter(o => o.m.kind !== 'control').forEach(o => {
    const m = o.m, mcat = _pipMoveCat(m), isCount = _pipIsCountUnit(m);
    const pk = pickOf(o.i);
    const off = cat && mcat !== cat;
    const vals = m.kind === 'troops' ? counters.get(m) : null;
    const chips = vals ? vals.map(v => chip({ ...m, count: v, denom: true }, 36)).join('') : chip(m, m.kind === 'ship' ? 30 : 36);
    const label = m.kind === 'troops' ? `${_pipPowerLabel(m.power)} ${_PIP_TTYPE_LABEL[m.ttype] || m.ttype}`
      : m.kind === 'ship' ? `${_pipPowerLabel(m.power)} ships${m.loanedTo ? ` → ${_pipPowerLabel(m.loanedTo)}` : ''}`
      : (m.kind === 'leader' || m.kind === 'naval_leader' || m.kind === 'antipope') ? _pipUnitLabel(m)
      : (_PIP_STATUS_LABEL[m.kind] || m.kind) + (m.power ? ` · ${_pipPowerLabel(m.power)}` : '');
    h += `<div class="tm-row ${pk ? 'picked' : ''}">`;
    if (mcat) h += `<input type="checkbox" class="tm-pick pip-pick" data-idx="${o.i}" ${pk ? 'checked' : ''} ${off ? 'disabled' : ''} title="Add to the move">`;
    h += `<span class="tm-lbl">${m.kind === 'leader' && m.excom ? `<span style="color:#c0392b" title="Excommunicated: command halved">${esc(label)}</span>` : esc(label)}</span><span class="tm-ctrs">${chips}</span>`;
    if (isCount) h += ` <strong>${m.count}</strong>${m.kind === 'ship' ? ' <span class="text-muted text-xs">SQ</span>' : ''}${vals && vals.length > 1 ? ` <span class="text-muted text-xs">(${vals.join('+')})</span>` : ''}${overMix.has(m) ? ` <span class="tm-warn text-xs" title="${esc(_pipPowerLabel(m.power))} has more stacks on the map than its counters can make (${esc(_pipCountersLeft(m.power) || '')} free). Builds are refused until stacks are disbanded or merged; moves and splits may not make it worse.">⚠ beyond ${esc(_pipPowerLabel(m.power))}'s counters</span>` : ''}`;
    if (pk && isCount) {
      const step = m.kind === 'ship' ? 2 : 1, n = pk.p.count ?? m.count;
      h += `<span class="tm-acts"><span class="text-muted text-xs">move</span>
        <button class="btn-ghost btn-sm pip-q" data-idx="${o.i}" data-d="-1" aria-label="Move fewer">−</button>
        <input type="number" class="tm-qn pip-qn" data-idx="${o.i}" min="${step}" step="${step}" max="${m.count}" value="${n}">
        <button class="btn-ghost btn-sm pip-q" data-idx="${o.i}" data-d="1" aria-label="Move more">＋</button>
        <span class="text-muted text-xs">of ${m.count}</span></span>`;
      if (m.kind === 'troops') {
        const pv = _pipSplitPreview(m, n);
        h += `<span class="tm-split text-xs ${pv ? 'text-muted' : 'tm-warn'}">${pv
          ? (pv[0].length ? `${pv[0].join('+')} stay · ` : '') + `${pv[1].join('+')} go`
          : `no counters for that split; can move ${_pipSplitAmounts(m).join(', ') || 'none'}`}</span>`;
      }
    } else if (!pk) {
      const b = [];
      if (mcat) b.push(`<button class="btn-secondary btn-sm pip-act" data-act="move" data-idx="${o.i}" title="${isCount ? 'Move some or all of this stack' : 'Move'}">⤳ Move</button>`);
      if (isCount) b.push(`<button class="btn-ghost btn-sm pip-act" data-act="minus" data-idx="${o.i}" title="${m.kind === 'ship' && cityId !== 'turn_track' ? 'One ship eliminated: to the Turn Track' : 'Disband one'}">−1</button>`,
        `<button class="btn-ghost btn-sm pip-act" data-act="plus" data-idx="${o.i}" title="Build one (from the force pool)">＋1</button>`);
      if (m.kind === 'ship') b.push(`<button class="btn-ghost btn-sm pip-act" data-act="loan" data-idx="${o.i}" title="${m.loanedTo ? 'Return the loan' : 'Loan to a major power'}">${m.loanedTo ? '↩' : '🤝'}</button>`);
      if (m.kind === 'leader') b.push(`<button class="btn-ghost btn-sm pip-act" data-act="capture" data-idx="${o.i}" title="Capture this leader (send to a dungeon)">🔒</button>`);
      if (_pipLeaderExcommunicable(m)) b.push(`<button class="btn-ghost btn-sm pip-act" data-act="excom" data-idx="${o.i}" title="${m.excom ? 'Lift the excommunication' : 'Excommunicate (command ÷2)'}">${m.excom ? 'Lift excom.' : 'Excommunicate'}</button>`);
      if (_pipIsWilliam(m)) b.push(`<button class="btn-ghost btn-sm pip-act" data-act="roland" data-idx="${o.i}" title="${m.roland ? 'Remove the Song of Roland marker (after his first battle or assault)' : 'Place the Song of Roland marker with William (PIP-090): +4 dice for Normandy in his next battle or assault'}">${m.roland ? '🎺 Remove Roland' : '🎺 Song of Roland'}</button>`);
      if (_pipIsGcwDefector(m)) b.push(`<button class="btn-ghost btn-sm pip-act" data-act="side" data-idx="${o.i}" title="${m.power === 'hre' ? 'Defect to the Papacy' : 'Return to the HRE'}">↔</button>`);
      const toTrack = mcat === 'naval' && cityId !== 'turn_track';
      b.push(`<button class="btn-ghost btn-sm pip-act" data-act="del" data-idx="${o.i}" title="${toTrack ? 'Eliminated: to the Turn Track' : cityId === 'turn_track' ? 'Back to the pool' : 'Remove'}">✕</button>`);
      h += `<span class="tm-acts">${b.join('')}</span>`;
    }
    h += `</div>`;
  });

  // the move bar: what goes, and where
  if (picks.length) {
    const naval = picks.every(x => _pipMoveCat(_pipMarkers[x.i]) === 'naval');
    const what = picks.map(({ p, i }) => {
      const m = _pipMarkers[i];
      if (!_pipIsCountUnit(m)) return esc(_pipUnitLabel(m));
      const n = p.count ?? m.count, rest = (m.count || 0) - n;
      return `<strong>${esc(_pipUnitLabel({ ...m, count: n }))}</strong>${rest > 0 ? ` <span class="text-muted">(${rest} stay)</span>` : ''}`;
    }).join(' + ');
    const dests = _pipMoveDestinations(cityId, naval);
    const glabel = { road: 'by road', pass: 'by pass', sea: 'sea', port: 'port', box: 'off-board box' };
    const groups = ['road', 'pass', 'port', 'sea', 'box'].map(g => {
      const list = dests.filter(d => d.group === g);
      return list.length ? `<optgroup label="${glabel[g]}">${list.map(d => `<option value="${esc(d.id)}">${esc(d.name)}</option>`).join('')}</optgroup>` : '';
    }).join('');
    h += `<div class="tm-move-bar" id="pip-move-bar"><div class="tm-move-what">⤳ Moving ${what}</div>
      <div class="tm-move-to"><label for="pip-move-dest">to</label>
        <select id="pip-move-dest"><option value="">choose a destination…</option>${groups}</select>
        <button class="btn-primary btn-sm" id="pip-move-go" disabled>Move</button>
        <span class="text-muted text-xs">or click it on the map</span>
        <a href="#" id="pip-move-cancel" class="text-xs">cancel</a></div></div>`;
  }

  // add: units (and ships) by power, leaders by power, markers
  if (!isSea && !picks.length) {
    h += `<details class="tm-add" id="pip-add"${_pipAddOpen ? ' open' : ''}><summary>Add…</summary>
      <div class="tm-row"><span class="tm-lbl">Units</span><select id="pip-au-power"></select><select id="pip-au-kind"></select>
        <input type="number" id="pip-au-count" min="1" max="50" value="1" style="width:4.2rem">
        <button class="btn-secondary btn-sm" id="pip-au-add">Add</button></div>
      <div class="tm-row"><span class="tm-lbl">Leader</span><select id="pip-al-power"></select><select id="pip-al-leader" style="min-width:150px"></select>
        <button class="btn-secondary btn-sm" id="pip-al-add">Add</button></div>
      <div class="tm-row"><span class="tm-lbl">Marker</span><select id="pip-am-kind">${['fortification', 'unrest', 'madrasa', 'cathedral', 'plague', 'plunder', ...(cityId === 'crusade' ? ['hospital'] : [])].map(k =>
        `<option value="${k}">${esc(_PIP_STATUS_LABEL[k])}</option>`).join('')}</select><select id="pip-am-power"></select>
        <button class="btn-secondary btn-sm" id="pip-am-add">Add</button></div>
      <div id="pip-au-pool" class="text-muted text-xs"></div></details>`;
  } else if (isSea && !idxd.length && !picks.length) {
    h += `<p class="text-muted text-xs" style="margin:.3rem 0 0">No naval units here. Move a ship or naval leader onto this sea from a coastal port.</p>`;
  }
  const carried = (_pipMoving || []).filter(p => { const i = _pipResolvePick(p); return i >= 0 && _pipMarkers[i].city !== cityId; });
  if (carried.length && !picks.length) h += `<p class="text-muted text-xs" style="margin:.3rem 0 0">Moving ${carried.length} unit(s): click a city or an off-board box to drop them. <a href="#" id="pip-move-cancel">cancel</a></p>`;
  h += `<div id="pip-msg" class="tm-msg"></div>`;
  panel.innerHTML = h;
  panel.classList.remove('hidden');

  // ── wiring ──
  panel.querySelector('[data-act="close"]').addEventListener('click', () => { _pipMoving = null; _pipSelectedCity = null; panel.classList.add('hidden'); _pipRenderBoxes(); });
  qs('#pip-ctl-power', panel)?.addEventListener('change', (e) => { _pipAssignControl(cityId, e.target.value); _pipRenderCityPanel(cityId); });
  panel.querySelectorAll('.pip-pick').forEach(b => b.addEventListener('change', () => {
    const idx = +b.dataset.idx, m = _pipMarkers[idx];
    const rest = (_pipMoving || []).filter(p => _pipResolvePick(p) !== idx);
    _pipMoving = b.checked ? [...rest, _pipPick(idx, _pipIsCountUnit(m) ? m.count : null)] : rest;
    if (!_pipMoving.length) _pipMoving = null;
    _pipRenderCityPanel(cityId);
  }));
  const setQty = (idx, v) => {
    const m = _pipMarkers[idx], p = (_pipMoving || []).find(x => _pipResolvePick(x) === idx);
    if (!m || !p) return;
    const step = m.kind === 'ship' ? 2 : 1;
    v = Math.round((parseInt(v, 10) || step) / step) * step;
    p.count = Math.max(step, Math.min(m.count || step, v));
    _pipRenderCityPanel(cityId);
    panel.querySelector(`.pip-qn[data-idx="${idx}"]`)?.focus();
  };
  panel.querySelectorAll('.pip-q').forEach(b => b.addEventListener('click', () => {
    const idx = +b.dataset.idx, m = _pipMarkers[idx], p = (_pipMoving || []).find(x => _pipResolvePick(x) === idx);
    if (m && p) setQty(idx, (p.count ?? m.count) + (+b.dataset.d) * (m.kind === 'ship' ? 2 : 1));
  }));
  panel.querySelectorAll('.pip-qn').forEach(inp => inp.addEventListener('change', () => setQty(+inp.dataset.idx, inp.value)));
  const destEl = qs('#pip-move-dest', panel), goEl = qs('#pip-move-go', panel);
  destEl?.addEventListener('change', () => { if (goEl) goEl.disabled = !destEl.value; });
  goEl?.addEventListener('click', () => { if (destEl && destEl.value) _pipExecuteMove(destEl.value); });
  panel.querySelectorAll('#pip-move-cancel').forEach(a => a.addEventListener('click', (e) => { e.preventDefault(); _pipMoving = null; _pipRenderCityPanel(cityId); }));
  panel.querySelectorAll('.pip-act').forEach(b => b.addEventListener('click', async () => {
    const idx = +b.dataset.idx, m = _pipMarkers[idx], act = b.dataset.act;
    if (!m) return;
    if (act === 'move') { _pipMoving = [_pipPick(idx, _pipIsCountUnit(m) ? (m.count || 0) : null)]; _pipRenderCityPanel(cityId); qs('#pip-move-dest', panel)?.focus(); }
    else if (act === 'minus' || act === 'plus') _pipUnitAdjust(idx, act === 'plus' ? 1 : -1);
    else if (act === 'del') {
      if (_pipMoveCat(m) === 'naval' && cityId !== 'turn_track') {   // ships and naval leaders lost: to the Turn Track
        m.city = 'turn_track'; delete m.loanedTo;
        _pipCommitMarkers(); _pipRenderCityPanel(cityId);
        _pipLogMarker(`⚓ ${_pipCityName(cityId)}: ${_pipUnitLabel(m)} eliminated → Turn Track`);
      } else {
        _pipMarkers.splice(idx, 1); _pipCommitMarkers(); _pipRenderCityPanel(cityId);
        _pipLogMarker(`➖ ${_pipCityName(cityId)}: ${cityId === 'turn_track' ? 'back to the pool:' : 'removed'} ${_pipUnitLabel(m)}`);
      }
    } else if (act === 'loan') {
      if (m.loanedTo) {
        const prev = m.loanedTo; delete m.loanedTo;
        _pipCommitMarkers(); _pipRenderCityPanel(cityId);
        _pipLogMarker(`↩ ${_pipCityName(cityId)}: ${_pipUnitLabel(m)} loan returned (was ${_pipPowerLabel(prev)})`);
      } else {
        const to = await _pipOpenLoanPicker(m.power);
        if (!to) return;
        m.loanedTo = to;
        _pipCommitMarkers(); _pipRenderCityPanel(cityId);
        _pipLogMarker(`🤝 ${_pipCityName(cityId)}: ${_pipUnitLabel(m)} loaned to ${_pipPowerLabel(to)}`);
      }
    } else if (act === 'capture') _pipCaptureLeader(idx, cityId);
    else if (act === 'excom') {
      m.excom = !m.excom;
      _pipCommitMarkers(); _pipRenderCityPanel(cityId);
      _pipLogMarker(m.excom
        ? `✝ ${_pipCityName(cityId)}: ${m.name} (${_pipPowerLabel(m.power)}) excommunicated: command ${m.lead} → ${_pipLeaderCommand(m)}`
        : `↩ ${_pipCityName(cityId)}: ${m.name} (${_pipPowerLabel(m.power)}) excommunication lifted, command restored to ${m.lead}`);
    } else if (act === 'roland') {
      _pipSetRoland(!m.roland);
    } else if (act === 'side') {
      const from = m.power, to = m.power === 'hre' ? 'papacy' : 'hre';
      m.power = to;
      if (to === 'papacy' && m.excom) delete m.excom;   // defecting to the Pope lifts it
      _pipCommitMarkers(); _pipRenderCityPanel(cityId);
      _pipLogMarker(`↔ ${_pipCityName(cityId)}: ${m.name} changed side, ${_pipPowerLabel(from)} → ${_pipPowerLabel(to)}`);
    }
  }));
  const addBox = qs('#pip-add', panel);
  if (addBox) {
    addBox.addEventListener('toggle', () => { _pipAddOpen = addBox.open; });
    _pipWireAddForm(panel, cityId);
  }
}

// The Add… form of the place panel.
let _pipAddOpen = false;
function _pipWireAddForm(panel, cityId) {
  const P = _pipBoardDef.powers;
  const curTurn = currentGame ? currentGame.current_turn : 1;
  const ctrl = _pipCityById(cityId) ? _pipCurrentControl(cityId) : (_pipOffboardById(cityId)?.power || null);
  const opt = (v, t, sel) => `<option value="${esc(v)}"${sel ? ' selected' : ''}>${esc(t)}</option>`;
  const pickDefault = (list) => list.includes(ctrl) ? ctrl : list[0];
  // units: the power first, then what that power raises
  const uPow = qs('#pip-au-power', panel), uKind = qs('#pip-au-kind', panel), uN = qs('#pip-au-count', panel), pool = qs('#pip-au-pool', panel);
  const unitPowers = _pipPowersForKind('R');
  uPow.innerHTML = unitPowers.map(p => opt(p, _pipPowerLabel(p), p === pickDefault(unitPowers))).join('');
  const kindsOf = (p) => [['R', 'Regulars'], ['M', 'Mercenaries'], ['C', 'Cavalry'], ['ship', 'Ships (SQ)']].filter(([k]) => _pipPowersForKind(k).includes(p));
  const hint = () => {
    const p = uPow.value, k = uKind.value;
    if (k === 'ship') pool.textContent = `${_pipPowerLabel(p)} ships: ${_pipShipsOnMap(p)}/${_pipShipCapSQ(p)} SQ (${_pipShipCap(p)} ships)`;
    else pool.textContent = `${_pipPowerLabel(p)} land: ${_pipLandOnMap(p)}/${_pipLandCap(p)}` + (_pipCounterKinds(p) ? ` · counters left (value×count; 4|1 = 4 on one face, 1 on the other): ${_pipCountersLeft(p)}` : '');
  };
  const fillKinds = () => {
    uKind.innerHTML = kindsOf(uPow.value).map(([k, t]) => opt(k, t)).join('');
    syncN(); hint();
  };
  const syncN = () => {
    if (uKind.value === 'ship') { uN.step = 2; uN.min = 2; if (+uN.value % 2 || +uN.value < 2) uN.value = 2; }
    else { uN.step = 1; uN.min = 1; }
  };
  uPow.addEventListener('change', fillKinds);
  uKind.addEventListener('change', () => { syncN(); hint(); });
  fillKinds();
  qs('#pip-au-add', panel).addEventListener('click', () => {
    const power = uPow.value, k = uKind.value;
    let m;
    if (k === 'ship') {
      let n = Math.max(2, parseInt(uN.value, 10) || 2);
      if (n % 2) n++;   // ships come in even SQ (2 per ship)
      const room = _pipShipRoom(power);
      if (n > room) { alert(`${_pipPowerLabel(power)} can build only ${Math.max(0, room)} more SQ: the pool is ${_pipShipCap(power)} ships (${_pipShipCapSQ(power)} SQ).`); return; }
      m = { city: cityId, kind: 'ship', power, count: n, unit: 'SQ' };
    } else {
      const n = Math.max(1, parseInt(uN.value, 10) || 1), room = _pipLandRoom(power);
      if (n > room) { alert(`${_pipPowerLabel(power)} can build only ${Math.max(0, room)} more land unit(s): the force limit is ${_pipLandCap(power)}.`); return; }
      m = { city: cityId, kind: 'troops', power, ttype: k, count: n };
      if (_pipBuildRefused(_pipConsolidateMarkers([..._pipMarkers, m]), power)) return;
    }
    _pipMarkers.push(m); _pipCommitMarkers(); _pipRenderCityPanel(cityId);
    _pipLogMarker(`➕ ${_pipCityName(cityId)}: added ${_pipUnitLabel(m)}`);
  });
  // leaders: the power, then one of its leaders not yet on the map
  const lPow = qs('#pip-al-power', panel), lSel = qs('#pip-al-leader', panel);
  const lPowers = _pipPowersForKind('leader').filter(p => _pipLeaderOptions(p, curTurn, currentGame).length > 0);
  lPow.innerHTML = lPowers.length ? lPowers.map(p => opt(p, _pipPowerLabel(p), p === pickDefault(lPowers))).join('') : opt('', '(none available)');
  const fillL = () => {
    const opts = lPow.value ? _pipLeaderOptions(lPow.value, curTurn, currentGame) : [];
    lSel.innerHTML = opts.length
      ? opts.map((L, i) => `<option value="${i}" data-name="${esc(L.name)}" data-br="${L.br ?? ''}" data-cr="${L.cr ?? ''}" data-naval="${L.naval ?? ''}">${esc(L.label || L.name)}</option>`).join('')
      : `<option value="">(no leaders available)</option>`;
  };
  lPow.addEventListener('change', fillL); fillL();
  qs('#pip-al-add', panel).addEventListener('click', () => {
    const o = lSel.selectedOptions[0];
    if (!o || !o.dataset.name) return;
    const m = { city: cityId, kind: 'leader', power: lPow.value, name: o.dataset.name };
    if (o.dataset.br !== '') m.mil = +o.dataset.br;
    if (o.dataset.cr !== '') m.lead = +o.dataset.cr;
    if (o.dataset.naval !== '') m.naval = +o.dataset.naval;
    _pipMarkers.push(m); _pipCommitMarkers(); _pipRenderCityPanel(cityId);
    _pipLogMarker(`➕ ${_pipCityName(cityId)}: added ${_pipUnitLabel(m)}`);
  });
  // markers: plunder belongs to the raider; the others to nobody
  const mKind = qs('#pip-am-kind', panel), mPow = qs('#pip-am-power', panel);
  const syncM = () => {
    const ps = mKind.value === 'plunder' ? _pipPowersForKind('plunder') : [];
    mPow.innerHTML = ps.map(p => opt(p, _pipPowerLabel(p))).join('');
    mPow.style.display = ps.length ? '' : 'none';
  };
  mKind.addEventListener('change', syncM); syncM();
  qs('#pip-am-add', panel).addEventListener('click', () => {
    const k = mKind.value;
    let m;
    if (k === 'plunder') {
      const power = mPow.value;
      if (_pipPlunderRoom(power) < 1) { alert(`${_pipPowerLabel(power)} is at its plunder limit (${_pipPlunderCap(power)} marker${_pipPlunderCap(power) === 1 ? '' : 's'}).`); return; }
      m = { city: cityId, kind: 'plunder', power };
    } else m = { city: cityId, kind: k };
    _pipMarkers.push(m); _pipCommitMarkers(); _pipRenderCityPanel(cityId);
    _pipLogMarker(`➕ ${_pipCityName(cityId)}: added ${_pipUnitLabel(m)}`);
  });
}
// How a troop stack would be re-made to send n away: [stay values, go values], or null.
function _pipSplitPreview(m, n) {
  const stay = { ...m, count: m.count - n }, away = { ...m, city: '__away__', count: n };
  const list = _pipMarkers.filter(x => x !== m).concat(stay.count > 0 ? [stay, away] : [away]);
  const d = _pipDenoms(list);
  const a = d.get(away), b = stay.count > 0 ? d.get(stay) : [];
  return a && b ? [b, a] : null;
}
function _pipSplitAmounts(m) {
  return [...Array(m.count || 0).keys()].map(i => i + 1).filter(k => _pipSplitPreview(m, k));
}
// A build may never leave a power needing counters it does not have, even
// when it was already beyond them (moves and splits only may not make it worse).
// The moderator may still override, after a warning.
function _pipBuildRefused(after, power) {
  const g = `${_pipPowerLabel(power)} land units`;
  if (!_pipUnfit(after).includes(g)) return false;
  if (activeFaction === 'moderator') return !confirm(`${g}: the counter mix cannot make that. Build it anyway as moderator?`);
  alert(`No counters left to build that: ${g} would need more counters than the mix has (counters left: ${_pipCountersLeft(power)}). Disband or merge stacks first, or build a different amount.`);
  return true;
}
// Groups the counter mix can make before but not after a change.
function _pipNewlyUnfit(before, after) {
  const was = new Set(_pipUnfit(before));
  return _pipUnfit(after).filter(g => !was.has(g));
}

// Autowin key threshold and cards/VP table (indexed by key count) per power.
const _PIP_AUTOWIN = { seljuk: 12, byzantium: 11, hre: 17, normandy: 10, papacy: 8 };
const _PIP_VP_TABLE = {
  seljuk:    [[1,0],[2,1],[2,3],[3,5],[3,7],[3,9],[4,11],[4,13],[4,15],[5,17],[5,19],[5,21]],
  byzantium: [[1,0],[1,2],[2,4],[3,6],[3,8],[4,10],[4,12],[5,14],[5,16],[5,18],[6,20]],
  hre:       [[1,0],[1,0],[1,0],[2,1],[2,2],[3,3],[3,4],[4,5],[4,6],[5,7],[5,8],[6,9],[6,10],[7,11],[7,12],[8,13],[8,14]],
  normandy:  [[1,0],[2,2],[2,4],[3,6],[3,8],[4,10],[4,12],[5,14],[5,16],[6,18]],
  papacy:    [[1,0],[1,2],[2,3],[2,4],[3,5],[3,6],[4,7],[4,8]],
};
function _pipVpFor(power, k) {
  const lim = _PIP_AUTOWIN[power];
  if (k < 0) return null;
  // At OR beyond the autowin key count → autowin (holding even more keys than
  // the threshold must not fall through to a missing table row and crash).
  if (k >= lim) return { autowin: true };
  const row = _PIP_VP_TABLE[power][k];
  return row ? { cards: row[0], vp: row[1] } : { autowin: true };
}
function _pipKeyCounts() {
  const counts = Object.fromEntries(_PIP_MAJORS.map(p => [p, 0]));
  // A key in unrest or plague counts for neither VP nor hand size.
  const unrest = new Set(_pipMarkers.filter(m => m.kind === 'unrest' || m.kind === 'plague').map(m => m.city));
  _pipMarkers.forEach(m => {
    if (m.kind !== 'control' || unrest.has(m.city)) return;
    const c = _pipCityById(m.city);
    if (c && c.shape === 'key' && counts[m.power] !== undefined) counts[m.power]++;
  });
  return counts;
}
// Keys tally: keys/autowin + current cards/VP; click a power for the ±1 view.
function _pipRenderKeysPanel() {
  const panel = qs('#pip-keys-panel');
  if (!panel) return;
  const counts = _pipKeyCounts();
  const sw = (p) => `<span class="pip-swatch" style="background:${esc(_pipBoardDef.powers[p] || '#888')}"></span>`;
  panel.innerHTML = `<span class="pip-keys-title">Keys / autowin · cards·VP</span>` + _PIP_MAJORS.map(p => {
    const k = counts[p], lim = _PIP_AUTOWIN[p], info = _pipVpFor(p, k);
    const vp = info.autowin ? '<span class="pip-aw">AUTOWIN</span>' : `${info.cards}🂠 ${info.vp}★`;
    return `<button class="pip-keys-item" data-power="${esc(p)}" title="Show what ±1 key would mean">${sw(p)}<span>${esc(_pipPowerLabel(p))} <strong>${k}/${lim}</strong></span><span class="pip-keys-vp">${vp}</span></button>`;
  }).join('');
  panel.querySelectorAll('.pip-keys-item').forEach(b =>
    b.addEventListener('click', () => _pipShowVpDetail(b.dataset.power, counts[b.dataset.power])));
}
// Modal: cards/VP for the power if it loses 1 key / now / wins 1 key.
function _pipShowVpDetail(power, k) {
  const lim = _PIP_AUTOWIN[power];
  const tbl = _PIP_VP_TABLE[power];
  const maxVp = tbl[tbl.length - 1][1] || 1;
  const col = _pipBoardDef.powers[power] || '#888';
  const colHtml = (kk, tag, isCur) => {
    const info = _pipVpFor(power, kk);
    let body;
    if (!info) body = `<div class="pip-vp-na">—</div>`;
    else if (info.autowin) body = `<div class="pip-vp-bar-wrap"></div><div class="pip-vp-aw">AUTOWIN</div>`;
    else {
      const h = Math.round((info.vp / maxVp) * 64) + 3;
      body = `<div class="pip-vp-bar-wrap"><div class="pip-vp-bar" style="height:${h}px;background:${esc(col)}"></div></div>
        <div class="pip-vp-nums"><strong>${info.vp}</strong> VP · ${info.cards} cards</div>`;
    }
    return `<div class="pip-vp-col${isCur ? ' cur' : ''}"><div class="pip-vp-tag">${tag}</div><div class="pip-vp-k">${kk < 0 ? '—' : kk + ' keys'}</div>${body}</div>`;
  };
  const overlay = el('div', 'overlay');
  const box = el('div', 'overlay-box gtype-pip');
  box.style.maxWidth = '380px';
  box.innerHTML = `<div class="overlay-header">
      <h3><span class="pip-swatch" style="background:${esc(col)};width:14px;height:14px"></span> ${esc(_pipPowerLabel(power))} — ${k}/${lim} keys</h3>
      <button class="btn-ghost btn-sm" id="pip-vp-close">✕</button></div>
    <div class="pip-vp-grid">${colHtml(k - 1, 'Lose 1', false)}${colHtml(k, 'Now', true)}${colHtml(k + 1, 'Win 1', false)}</div>`;
  overlay.appendChild(box); document.body.appendChild(overlay);
  const close = () => overlay.remove();
  qs('#pip-vp-close', box).addEventListener('click', close);
  overlay.addEventListener('click', e => { if (e.target === overlay) close(); });
}

function _pipWireControls() {
  if (_pipBoardWired) return;
  _pipBoardWired = true;
  const canvas = qs('#pip-board-canvas');
  qs('#pip-board-toggle')?.addEventListener('click', () => {
    const hidden = canvas.style.display === 'none';
    canvas.style.display = hidden ? '' : 'none';
    qs('#pip-board-toggle').textContent = hidden ? 'Hide' : 'Show';
  });
  qs('#pip-markers-toggle')?.addEventListener('click', () => {
    _pipMarkersVisible = !_pipMarkersVisible;
    _pipCtrl?.showMarkers(_pipMarkersVisible);
    qs('#pip-markers-toggle').textContent = _pipMarkersVisible ? 'Markers: On' : 'Markers: Off';
  });
  const sel = qs('#pip-power-select');
  if (sel) {
    sel.innerHTML = [..._PIP_MAJORS, 'grey'].map(p =>
      `<option value="${esc(p)}">${esc(_pipPowerLabel(p))}</option>`).join('');
  }
  qs('#pip-set-control')?.addEventListener('click', () => {
    const msgEl = qs('#pip-control-msg');
    if (!_pipSelectedCity) { if (msgEl) msgEl.textContent = 'Pick a city first'; return; }
    const msg = _pipAssignControl(_pipSelectedCity, qs('#pip-power-select').value);
    if (msgEl) msgEl.textContent = msg;
    _pipRenderCityPanel(_pipSelectedCity);
  });
  _pipWireCitySearch();
}

function _pipWireCitySearch() {
  const input = qs('#pip-city-search');
  const results = qs('#pip-city-results');
  if (!input || !results) return;
  const render = (q) => {
    const ql = q.trim().toLowerCase();
    if (!ql) { results.classList.add('hidden'); return; }
    const matches = (_pipBoardDef.cities || []).filter(c => c.name.toLowerCase().includes(ql)).slice(0, 8);
    if (!matches.length) { results.classList.add('hidden'); return; }
    results.innerHTML = matches.map(c => `<div class="user-search-item" data-id="${esc(c.id)}">${esc(c.name)}</div>`).join('');
    results.classList.remove('hidden');
    results.querySelectorAll('.user-search-item').forEach(it =>
      it.addEventListener('click', () => _pipOnCityClick(it.dataset.id, true)));
  };
  input.addEventListener('input', () => render(input.value));
  input.addEventListener('focus', () => render(input.value));
  document.addEventListener('click', (e) => {
    if (!input.contains(e.target) && !results.contains(e.target)) results.classList.add('hidden');
  });
}

// ── PIP special cards: playable-if conditions, disposition & on-table rules ──
function _pipRulersState() { return (currentGame && currentGame.game_variables && currentGame.game_variables.rulers) || {}; }
function _pipRetiredSet() { return new Set(((currentGame && currentGame.game_variables && currentGame.game_variables.pip_retired_rulers) || [])); }
function _pipLeaderExists(re) {
  if (Array.isArray(_pipMarkers) && _pipMarkers.some(m => m.kind === 'leader' && re.test(m.name || ''))) return true;
  const d = (typeof _pipDungeons === 'function') ? _pipDungeons() : {};
  return Object.values(d).some(arr => (arr || []).some(c => re.test(c.name || '')));
}
function _pipWilliamAlive() { return (_pipRulersState().normandy || 'william_ii') === 'william_ii'; }
function _pipUrbanIsPope() { return _pipRulersState().papacy === 'urban_ii'; }
function _pipUrbanDead() { return _pipRetiredSet().has('urban_ii'); }
function _pipGuiscardAlive() { return _pipLeaderExists(/guiscard/i); }
function _pipNikephorosAlive() { return _pipLeaderExists(/nikephoros/i); }
function _pipMatildaAlive() { return _pipLeaderExists(/matilda/i); }
function _pipMatildaOnMap() { return Array.isArray(_pipMarkers) && _pipMarkers.some(m => m.kind === 'leader' && /matilda/i.test(m.name || '')); }
function _pipDomesdayComplete() { return (((currentGame.game_variables || {}).pip_norman || {}).step || 0) >= 8; }
function _pipSeljukFatimidWar() {
  if (_pipDiplo && _pipDiplo['seljuk:fatimids']) return _pipDiplo['seljuk:fatimids'] === 'war';
  const s = (currentGame && currentGame.game_variables && currentGame.game_variables.pip_diplomacy) || {};
  const v = s['seljuk:fatimids'];
  return (PIP_DIPLO_RELS.includes(v) ? v : (PIP_DIPLO_REL_INIT['seljuk:fatimids'] || 'none')) === 'war';
}
function _pipSimonyStep() { return ((currentGame.game_variables || {}).pip_reforms || {}).simony || 0; }
function _pipSimonyComplete() { return _pipSimonyStep() >= 4; }
// PIP-144 "Simony" event: HRE draws 2 cards, then the Papacy advances the Fight
// against Simony reform by 1. Only the HRE player can pull into the HRE hand, so
// if someone else played the card we log an instruction for them to draw.
async function _pipSimonyEvent() {
  if (activeFaction === 'hre') {
    try {
      await CastleAPI.drawCard(currentGameId, 'main', 'hre');
      await CastleAPI.drawCard(currentGameId, 'main', 'hre');
      _pipLogMarker('🃏 Simony: HRE drew 2 cards');
    } catch (_) { _pipLogMarker('🃏 Simony: HRE must draw 2 cards (from the hand panel)'); }
  } else {
    _pipLogMarker('🃏 Simony: HRE must draw 2 cards (from the hand panel)');
  }
  if (typeof _pipReformMove === 'function' && !_pipSimonyComplete()) _pipReformMove('simony', +1);
}
function _pipNormandyCanterbury() { return _pipCurrentControl('canterbury') === 'normandy'; }
const _PIP_ITALY_CITIES = ['rome', 'ravenna', 'bari', 'taranto', 'brindisi', 'salerno', 'naples', 'reggio', 'melfi', 'amalfi', 'benevento', 'capua', 'milan', 'aquileia', 'venice', 'genoa', 'pisa', 'florence', 'ancona', 'spoleto', 'canossa', 'civitate'];
function _pipByzInItaly() { return _PIP_ITALY_CITIES.some(c => _pipCurrentControl(c) === 'byzantium'); }
const _pipEvt = (pt, ok) => (pt === 'event' && ok);   // did the event fire?
// cond(): can the event fire (for greying "Play as Event"). dispo(game, playType)
// → 'discarded' | 'removed' | 'in_play' | null (null = don't override). target:
// 'other' (not self) | 'any' (incl. self) | null. auto: fully automated.
const PIP_SPECIAL_CARDS = {
  // One-shot event (played as Event & CP) that always leaves play afterwards.
  'PIP-081': { dispo: () => 'removed' },
  // Chivalry Tournament: opens the tournament resolver (rolls + CP → 1 VP to the
  // highest, ties all win), then the card is discarded.
  'PIP-104': { dispo: () => 'discarded', auto: true, effect: () => _pipStartChivalry() },
  // Badr Al-Jamali: playable only while Fatimids & Seljuks are at war; ends that
  // war and is removed from the deck when the event happens.
  'PIP-116': { cond: () => _pipSeljukFatimidWar(), dispo: (g, pt) => _pipEvt(pt, _pipSeljukFatimidWar()) ? 'removed' : 'discarded',
    effect: () => { if (_pipSeljukFatimidWar()) _pipDiploSetRel('seljuk:fatimids', 'none'); } },
  'PIP-048': { cond: () => _pipHaraldAlive(), dispo: () => _pipHaraldAlive() ? 'discarded' : 'removed' },
  'PIP-069': { cond: () => _pipGcwActive() && _pipMatildaOnMap(), dispo: (g, pt) => (_pipEvt(pt, _pipGcwActive() && _pipMatildaOnMap()) || _pipGcwEnded() || !_pipMatildaAlive()) ? 'removed' : 'discarded' },
  'PIP-071': { cond: () => _pipNikephorosAlive(), dispo: (g, pt) => (_pipEvt(pt, _pipNikephorosAlive()) || !_pipNikephorosAlive()) ? 'removed' : 'discarded' },
  'PIP-077': { cond: () => _pipGuiscardAlive(), dispo: () => _pipGuiscardAlive() ? null : 'removed', semi: true },
  // Song of Roland: the marker goes with William's stack (a flag on his counter).
  'PIP-090': { cond: () => !!_pipWilliamMarker(), effect: () => _pipSetRoland(true) },
  // The Hospital of Saint John: only while there is a Crusade; its marker goes in the Crusade box.
  'PIP-066': { cond: () => _pipCrusadeOn(), effect: () => _pipPlaceHospital() },
  // Greek Fire: the marker goes on the Byzantine card for the rest of the game.
  'PIP-046': { effect: () => _pipSetGreekFire(true) },
  'PIP-082': { cond: () => _pipWilliamAlive() && _pipNormandyCanterbury(), dispo: () => 'discarded', auto: true, effect: () => _pipSetFlag('lanfranc', true, 'Lanfranc appointed — +1 England-table roll & +1 Conclave die for Normandy (via Canterbury)') },
  'PIP-086': { cond: () => _pipGcwActive() && _pipMatildaOnMap(), dispo: (g, pt) => (_pipEvt(pt, _pipGcwActive() && _pipMatildaOnMap()) || _pipGcwEnded() || !_pipMatildaAlive()) ? 'removed' : 'discarded', semi: true },
  'PIP-109': { cond: () => !_pipDomesdayComplete() && _pipWilliamAlive(), dispo: (g, pt) => (_pipEvt(pt, !_pipDomesdayComplete()) || _pipDomesdayComplete() || !_pipWilliamAlive()) ? 'removed' : 'discarded', semi: true },
  'PIP-110': { cond: () => _pipUrbanIsPope(), dispo: (g, pt) => (_pipEvt(pt, _pipUrbanIsPope()) || _pipUrbanDead()) ? 'removed' : 'discarded', semi: true },
  'PIP-117': { cond: () => true, dispo: () => _pipByzInItaly() ? 'discarded' : 'removed', semi: true },
  'PIP-118': { cond: () => !_pipAnatolianCollapse(), dispo: () => _pipAnatolianCollapse() ? 'removed' : 'discarded' },
  'PIP-140': { cond: () => _pipMatildaAlive(), dispo: (g, pt) => (_pipEvt(pt, _pipMatildaAlive()) || !_pipMatildaAlive()) ? 'removed' : 'discarded', auto: true, effect: () => { if (_pipMatildaAlive() && confirm('Papacy: fortify Canossa for free?')) _pipAddFortification('canossa'); } },
  'PIP-144': { cond: () => !_pipSimonyComplete(), dispo: (g, pt) => (_pipSimonyComplete() || _pipEvt(pt, _pipSimonyStep() + 1 >= 4)) ? 'removed' : 'discarded', auto: true, effect: () => _pipSimonyEvent() },
  'PIP-148': { cond: () => !_pipSimonyComplete(), dispo: () => 'in_play', auto: true, effect: () => _pipSetFlag('simoniac', true, 'Simoniac Conclave active — powers may discard cards for extra dice in the next Conclave') },
  // On-table reminder cards (target captured for display; resolve pile fixed backend-side)
  'PIP-037': { dispo: () => 'in_play', target: 'other' },
  'PIP-103': { dispo: () => 'in_play', target: 'any' },
  'PIP-113': { dispo: () => 'in_play', target: 'any' },
  'PIP-102': { dispo: () => 'in_play', target: 'other' },
  'PIP-150': { dispo: () => 'in_play' }, 'PIP-151': { dispo: () => 'in_play', target: 'other' }, 'PIP-152': { dispo: () => 'in_play', target: 'other' },
  'PIP-124': { dispo: () => 'in_play' }, 'PIP-123': { dispo: () => 'in_play' }, 'PIP-058': { dispo: () => 'in_play' }, 'PIP-059': { dispo: () => 'in_play' },
  'PIP-076': { dispo: () => 'in_play' }, 'PIP-083': { dispo: () => 'in_play' }, 'PIP-087': { dispo: () => 'in_play' }, 'PIP-089': { dispo: () => 'in_play' }, 'PIP-092': { dispo: () => 'in_play' },
};
function _pipSpecialRule(code) { return PIP_SPECIAL_CARDS[code] || null; }
function _pipAddFortification(cityId) {
  if (!Array.isArray(_pipMarkers)) return;
  if (_pipMarkers.some(m => m.city === cityId && m.kind === 'fortification')) return;
  _pipMarkers.push({ city: cityId, kind: 'fortification' });
  _pipCommitMarkers();   // a new fortress can shift VP — recompute like any map change
  _pipLogMarker(`★ Fortification added at ${(_pipCityById(cityId) || {}).name || cityId}`);
}
async function _pipPlaySpecialCard(inst, playType, errEl, notes, game) {
  const rule = _pipSpecialRule(inst.card.card_natural_id);
  let target = null;
  if (playType === 'event' && rule && rule.target) {
    const pool = game.players
      .filter(p => p.faction && p.faction !== 'moderator' && (rule.target === 'any' || p.faction !== activeFaction))
      .map(p => p.faction);
    target = await pickFactionModal(`Target for ${inst.card.name}`, pool, game);
    if (!target) return;
  }
  let dispo = (rule && rule.dispo) ? rule.dispo(game, playType) : null;
  // Playing a special card for OPS uses only its operations value — the event
  // never happens, so an on-table reminder ('in_play') disposition is wrong.
  // Fall back to the normal ops disposition (discard) and skip event effects.
  if (playType === 'ops' && dispo === 'in_play') dispo = null;
  const eventEffects = playType === 'event';
  try {
    await CastleAPI.playCard(currentGameId, inst.id, playType, notes, activeFaction, dispo, target);
    if (eventEffects && rule && rule.effect) { try { rule.effect(game, target); } catch (e) { /* effect is best-effort */ } }
    await loadGameDetail(currentGameId);
  } catch (err) { if (errEl) errEl.textContent = err.message; }
}

// ── TM: the hand as a row of cards (the owner's mock-up, 21 Dec 2026) ─────────
// The printed cards side by side under the map, grouped (home cards, cards to
// play, response and combat cards, resources). A card that cannot be played now
// is greyed. A click opens it above the row: the card large, its text and the
// buttons buildHandCard gives it (the same element as before, so every play keeps
// its own flow). One card open at a time; it stays open over a refresh of the
// hand while it is still there. Closed by its ✕, Escape, a click on the same card
// or a click elsewhere on the table (not in a dialog the card opened).
let _tmDockSel = null;
const _TM_DOCK_GROUPS = ['home', 'play', 'resp', 'res'];
function _tmDockGroup(c) {
  const t = c.card_type || (c.is_home_card ? 'home' : c.mandatory_event ? 'mandatory' : 'event');
  if (t === 'home') return 'home';
  if (t === 'response' || t === 'combat') return 'resp';
  if (t === 'treasure' || t === 'naval' || t === 'caravan') return 'res';
  return 'play';
}
function _tmDockKind(c) {
  const t = c.card_type || (c.is_home_card ? 'home' : c.mandatory_event ? 'mandatory' : 'event');
  const name = { home: 'Home', mandatory: 'Mandatory', event: 'Event', response: 'Response', combat: 'Combat',
    treasure: 'Treasure', naval: 'Naval', caravan: 'Caravan', cp: 'CP' }[t] || t;
  return (c.ops_value || c.ops_value === 0) && !['response', 'combat'].includes(t) ? `${name} · ${c.ops_value}` : name;
}
function _tmDockOpen(id) {
  const dock = document.querySelector('.tm-dock');
  _tmDockSel = id;
  if (!dock) return;
  dock.querySelectorAll('.tm-dock-card').forEach(t => {
    const on = t.dataset.instId === id;
    t.classList.toggle('is-sel', on); t.setAttribute('aria-expanded', on ? 'true' : 'false');
  });
  let shown = null;
  dock.querySelectorAll('.tm-dock-full').forEach(f => { f.hidden = f.dataset.instId !== id; if (!f.hidden) shown = f; });
  if (!shown) { _tmDockSel = null; return; }
  // over the card's place in the row, inside the dock; above it, or below when the
  // row is near the top of the window
  const t = dock.querySelector(`.tm-dock-card[data-inst-id="${id}"]`);
  const dr = dock.getBoundingClientRect(), tr = t.getBoundingClientRect();
  const w = shown.offsetWidth;
  shown.style.left = Math.max(0, Math.min(tr.left - dr.left - 8, dock.clientWidth - w)) + 'px';
  const below = dr.top < shown.offsetHeight + 70;
  shown.classList.toggle('is-below', below);
  const pr = shown.getBoundingClientRect();
  if (pr.bottom > window.innerHeight || pr.top < 0) shown.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
}
let _ieHomePair = false;      // IE: both Home Cards in hand, one to choose (11.2)
function _tmHandDock(cards, game) {
  _ieHomePair = cards.filter(i => (i.card || {}).is_home_card || (i.card || {}).card_type === 'home').length >= 2;
  const dock = el('div', 'tm-dock');
  const row = el('div', 'tm-dock-row');
  row.setAttribute('aria-label', 'Your hand');
  dock.appendChild(row);
  const ids = new Set();
  for (const g of _TM_DOCK_GROUPS) {
    const these = cards.filter(i => _tmDockGroup(i.card || {}) === g);
    if (!these.length) continue;
    const grp = el('div', 'tm-dock-group');
    row.appendChild(grp);
    for (const inst of these) {
      const c = inst.card, nid = c.card_natural_id || '', id = String(inst.id);
      ids.add(id);
      const tp = activeFaction !== 'moderator' ? (inst.tm_play || inst.ie_play) : null;
      const keep = _ieHomePair && (c.is_home_card || c.card_type === 'home') && (game.game_variables || {}).ie_seq;
      const idle = !!(tp && tp.ops && tp.event) && !keep;       // nothing it can do now
      const t = el('button', `tm-dock-card k-${g}${idle ? ' is-idle' : ''}`);
      t.type = 'button'; t.dataset.instId = id; t.setAttribute('aria-expanded', 'false');
      if (/^IE-\d+$/.test(nid)) t.dataset.iecard = nid;          // IE: the card's text on hover when it has no picture (ie-shell.js)
      t.title = idle ? `${c.name}: not playable now` : c.name;
      // the printed card: TM's (img/tm-cards), IE's (img/ie-cards, ie-shell.js ieCardPic). The hand
      // is the viewer's own: the server sends no other player's cards.
      const pic = /^TM-\d+$/.test(nid) && +nid.slice(3) <= TM_CARD_PICS ? `/castle/static/img/tm-cards/${nid}.webp` : ieCardPic(nid);
      t.innerHTML = `<span class="tm-dock-face">${pic ? `<img src="${pic}" alt="" loading="lazy">` : ''}<span class="tm-dock-face-txt">${pic ? '' : _resPic(c)}${esc(c.name)}</span></span>
        <span class="tm-dock-name">${esc(c.name)}</span><span class="tm-dock-kind">${esc(_tmDockKind(c))}</span>`;
      const im = t.querySelector('.tm-dock-face > img');
      if (im) { t.classList.add('has-pic'); im.addEventListener('error', () => { im.remove(); t.classList.remove('has-pic'); }); }
      t.addEventListener('click', (e) => { e.stopPropagation(); _tmDockOpen(_tmDockSel === id ? null : id); });
      grp.appendChild(t);
      // the card open: the same element the hand always had, with the card large
      const full = buildHandCard(inst, game);
      full.classList.add('tm-dock-full'); full.hidden = true; full.dataset.instId = id;
      full.setAttribute('role', 'dialog'); full.setAttribute('aria-label', c.name);
      full.querySelector('.hand-card-desc')?.classList.add('visible');
      const x = el('button', 'btn-ghost btn-sm tm-dock-x'); x.type = 'button'; x.textContent = '✕'; x.title = 'Close';
      x.addEventListener('click', (e) => { e.stopPropagation(); _tmDockOpen(null); });
      full.prepend(x);
      if (pic) {
        const big = document.createElement('img');
        big.className = 'tm-dock-big'; big.src = pic; big.alt = c.name; big.loading = 'lazy';
        big.addEventListener('error', () => big.remove());
        full.prepend(big);
      }
      dock.appendChild(full);
    }
  }
  if (_tmDockSel && ids.has(_tmDockSel)) requestAnimationFrame(() => _tmDockOpen(_tmDockSel));
  else _tmDockSel = null;
  return dock;
}
document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && _tmDockSel) _tmDockOpen(null); });
document.addEventListener('click', (e) => {
  if (!_tmDockSel || !(e.target instanceof Element)) return;
  if (e.target.closest('.tm-dock-full, .tm-dock-card')) return;
  // only a click on the table itself: a dialog the card opened lives outside it
  if (e.target.closest('#tm-shell, .game-layout')) _tmDockOpen(null);
});

const _PIP_COMMITTED_LABEL = { edict_committed: 'edict', macedonian_committed: 'Macedonian discard', headlines_committed: 'headline', election_committed: 'election', chivalry_committed: 'Chivalry Tournament' };
// TM mandatory FOREIGN WARS: played as active event AND CP, they stay on the
// table until a player discards them (never removed).
// KEEP IN SYNC with deck_engine.TM_MANDATORY_FOREIGN_WARS.
const TM_MANDATORY_FOREIGN_WARS = new Set(['TM-024']);
function buildHandCard(inst, game) {
  const c = inst.card;
  const cardType = c.card_type || (c.is_home_card ? 'home' : c.mandatory_event ? 'mandatory' : 'event');
  // A card already committed to a secret submission (edict / Macedonian discard
  // / headline / election): show it read-only so you can see what you played,
  // with no action buttons.
  if (inst.state && _PIP_COMMITTED_LABEL[inst.state]) {
    const div = el('div', 'hand-card'); div.dataset.instId = inst.id; div.style.opacity = '.7';
    div.innerHTML = `<div class="hand-card-header"${_hlCard(c.card_natural_id)}>
        <strong class="hand-card-title">${esc(c.name)}</strong>${_pipAlignFor(c)}
        <span class="badge badge-${esc(cardType)}">${esc(cardType)}</span>
        <span class="badge" style="background:var(--accent2,#7b5ea7);color:#fff;font-size:.6rem">committed · ${_PIP_COMMITTED_LABEL[inst.state]}</span>
        <span class="hand-card-ops">${c.ops_value} ops</span>
        <span class="text-muted text-xs">${esc(c.card_natural_id)}</span>
      </div>${c.description ? `<p class="hand-card-desc" style="display:none"${_hlCard(c.card_natural_id)}>${esc(c.description)}</p>` : ''}`;
    const h = div.querySelector('.hand-card-header'), d = div.querySelector('.hand-card-desc');
    if (d) { h.style.cursor = 'pointer'; h.addEventListener('click', () => { d.style.display = d.style.display === 'none' ? '' : 'none'; }); }
    return div;
  }
  // The backend calls a card mandatory when card_type is 'mandatory' OR the
  // mandatory_event flag is set (deck_engine._is_mandatory). Mirror that, so a
  // flagged event card doesn't offer an Ops button the server then refuses.
  const isMandatory = cardType === 'mandatory' || !!c.mandatory_event;
  const isHome = cardType === 'home';
  const isCp = cardType === 'cp';
  const isResource = cardType === 'treasure' || cardType === 'naval' || cardType === 'caravan';
  // Mandatory foreign wars stay on the table after being played as event & CP.
  // KEEP IN SYNC with deck_engine.TM_MANDATORY_FOREIGN_WARS — the CSV types
  // them as plain mandatories, so the on-table behaviour is pinned in code.
  const isMandatoryForeignWar = TM_MANDATORY_FOREIGN_WARS.has(c.card_natural_id);
  const isSometimes = c.after_event_action === 'sometimes'
    || c.after_event_action === 'active_discard'
    || isMandatoryForeignWar;

  const isNostradamus    = c.card_natural_id === 'VQ-063';
  const isPolishElection = c.card_natural_id === 'VQ-086';
  const isPhilippines    = c.card_natural_id === 'VQ-049';
  const isTm090          = c.card_natural_id === 'TM-090';

  // PIP aligned cards: playing ANOTHER faction's aligned card forces event AND
  // CP (no choice), like a mandatory. Your own aligned card is a normal choice.
  const alignedFaction = _pipCardAligned(game, c);
  const isForcedDual = alignedFaction && alignedFaction !== activeFaction;

  let playLabel = 'Play as Event';
  if (cardType === 'response') playLabel = 'Play as Response';
  if (cardType === 'combat')   playLabel = 'Play as Combat';
  if (isSometimes)             playLabel = 'Play as Active Event';
  // Mandatory and forced-dual (another power's aligned card) always mean Event
  // AND CP together — this must win over the Active-Event label above, so an
  // active-event card played by another power shows only "Play as Event & CP".
  // A mandatory card that ALSO stays on the table (a mandatory foreign war)
  // keeps the "Active" wording: it is both event & CP AND an active event.
  if (isMandatory || isForcedDual) {
    playLabel = (isMandatory && isSometimes) ? 'Play as Active Event & CP' : 'Play as Event & CP';
  }
  if (isResource)              playLabel = null; // resources: ops only
  if (isCp)                    playLabel = null; // CP cards can never be played as event
  if ((isNostradamus || isPolishElection || isPhilippines || isTm090) && playLabel) playLabel += ' (AUTOMATIC)';

  // PIP special cards: reflect the playable-if condition in the event button.
  const pipSpecial = game.game_type_code === 'pip' ? _pipSpecialRule(c.card_natural_id) : null;
  const pipEventOk = !pipSpecial || !pipSpecial.cond || pipSpecial.cond(game);
  let pipEventDisabled = false;
  if (pipSpecial && playLabel) {
    if (pipSpecial.auto) playLabel += ' (auto)';
    if (pipSpecial.cond && !pipEventOk) {
      if (isForcedDual) playLabel = 'Play as Event (inactive) & CP';   // event won't fire; CP still applies
      else pipEventDisabled = true;                                    // your own card: nothing to gain — play as CP
    }
  }

  let resourceBtnLabel = null;
  if (cardType === 'treasure') resourceBtnLabel = 'Use Treasure';
  else if (cardType === 'naval') resourceBtnLabel = 'Use naval resource';
  else if (cardType === 'caravan') resourceBtnLabel = 'Use Caravan';

  // TM, a player's own hand (the rules enforced): the server says what he may do now
  // (the owner's request of 21 Dec 2026). In his impulse a card for CP or as an event,
  // the event greyed out with its reason when it cannot happen; out of it only a
  // response card, in a moment open for it. No Give, Show or Discard: what obliges
  // them (an event, a deal) asks in its own panel. The moderator keeps every button.
  const tmp = (game.game_type_code === 'tm' && activeFaction !== 'moderator' && inst.tm_play) ? inst.tm_play : null;
  // IE, the same where the order of play is enforced (sequence_db.hand_options): only the
  // buttons of the play. Give, Show and Discard stay: IE has no other place for them yet
  // (a card given in a deal, a mandatory event discarded). When nothing can be played, why.
  const iep = (game.game_type_code === 'ie' && activeFaction !== 'moderator' && inst.ie_play) ? inst.ie_play : null;
  const now = tmp || iep;
  const tmOpsOk = !now || !now.ops;
  let tmEventBtn = 'show';
  if (now && now.event) tmEventBtn = now.ops ? 'hide' : 'disabled';
  const ieNot = iep && iep.ops && iep.event ? iep.event : '';
  const tmEventWhy = now?.event || '';
  const tmWhen = tmp && tmp.event && tmp.ops && (cardType === 'response' || cardType === 'combat') ? tmp.event : '';
  // IE: a response or combat card keeps its event at any moment (the server does not know its own,
  // which is on the card): offered, but not as the button to press; a combat card's is a battle under way
  const _igv = game.game_variables || {};
  const ieAside = iep && !iep.event && (cardType === 'response' ? true : cardType === 'combat' && !_igv.ie_battle && !_igv.ie_naval);
  // IE, both Home Cards in hand (11.2): this one kept, the other discarded face down
  const ieKeep = game.game_type_code === 'ie' && isHome && _igv.ie_seq && activeFaction !== 'moderator' && _ieHomePair;
  const showOps = !isMandatory && !isForcedDual && !isResource && tmOpsOk;
  const showEvent = !!playLabel && tmEventBtn !== 'hide';
  const showRes = !!resourceBtnLabel && tmOpsOk;
  const anyBtn = !tmp || showOps || showEvent || showRes;

  const div = el('div', 'hand-card');
  div.dataset.instId = inst.id;

  div.innerHTML = `
    <div class="hand-card-header"${_hlCard(c.card_natural_id)}>
      <strong class="hand-card-title">${esc(c.name)}</strong>${_autoBadge(c)}
      <span class="badge badge-${cardType}">${cardType}</span>${_cosMandatoryBadge(game, c)}
      ${alignedFaction ? `<span class="faction-${esc(alignedFaction)} text-xs" style="font-weight:700" title="Aligned to ${esc(alignedFaction)}${isForcedDual ? ' — must be played as Event & CP' : ''}">⚑ ${esc(alignedFaction.toUpperCase())}</span>` : ''}
      <span class="hand-card-ops">${_cardValueLabel(c, game)}</span>
      <span class="text-muted text-xs">${esc(c.card_natural_id)}</span>
    </div>
    ${c.description ? `<p class="hand-card-desc"${_hlCard(c.card_natural_id)}>${esc(c.description)}</p>` : ''}
    ${tmWhen ? `<p class="text-muted text-xs hand-card-when">When: ${esc(tmWhen)}</p>` : ''}
    ${tmp && tmp.ops && tmp.event && !tmWhen ? `<p class="tm-card-not">Not now: ${esc(tmp.ops)}</p>` : ''}
    ${ieNot ? `<p class="text-muted text-xs hand-card-when">${esc(ieNot)}</p>` : ''}
    ${ieAside ? '<p class="text-muted text-xs hand-card-when">Its event is played at the moment its text names, not in an impulse of its own.</p>' : ''}
    <div class="hand-card-actions"${anyBtn ? '' : ' hidden'}>
      <textarea class="play-notes" placeholder="Notes for log (optional)…" rows="1" style="font-size:.75rem;margin-bottom:.3rem;width:100%;resize:vertical"></textarea>
      ${ieKeep ? `<button class="btn-primary btn-sm ie-keep-btn" title="The other Home Card is discarded face down (11.2)">Keep this Home Card</button>` : ''}
      ${showOps ? `<button class="btn-secondary btn-sm ops-btn" data-id="${inst.id}">Play as Ops</button>` : ''}
      ${showEvent ? `<button class="${ieAside ? 'btn-ghost' : 'btn-primary'} btn-sm event-btn" data-id="${inst.id}"${pipEventDisabled ? ' disabled title="The event can\'t fire now — play it as Ops (CP)"' : tmEventBtn === 'disabled' ? ` disabled title="${esc(tmEventWhy)}"` : ''}>${esc(playLabel)}</button>` : ''}
      ${showRes ? `<button class="btn-primary btn-sm ops-btn" data-id="${inst.id}">${esc(resourceBtnLabel)}</button>` : ''}
      ${tmEventBtn === 'disabled' && showEvent ? `<span class="text-muted text-xs hand-card-why">${esc(tmEventWhy)}</span>` : ''}
      ${!isHome && !(game.game_type_code === 'tm' && activeFaction !== 'moderator') ? `<button class="btn-ghost btn-sm give-btn" data-id="${inst.id}" title="Give card">Give</button>` : ''}
      ${tmp ? '' : `<button class="btn-ghost btn-sm show-btn" data-id="${inst.id}" title="Show privately to a player">Show</button>`}
      ${tmp || c.card_natural_id === 'VQ-006' ? '' : `<button class="btn-ghost btn-sm discard-btn" data-id="${inst.id}" title="Discard without playing">Discard</button>`}
      ${isHome && (game.game_type_code === 'vq' || game.game_type_code === 'ie') ? `<button class="btn-ghost btn-sm secret-discard-btn" data-id="${inst.id}" title="Secretly discard this HC">Secret discard</button>` : ''}
    </div>
    <p class="error-msg card-error"></p>`;

  // Toggle description on click
  const header = div.querySelector('.hand-card-header');
  const desc   = div.querySelector('.hand-card-desc');
  if (desc) header.addEventListener('click', () => desc.classList.toggle('visible'));

  div.querySelector('.ie-keep-btn')?.addEventListener('click', async (e) => {
    e.stopPropagation();
    const btn = e.currentTarget;
    btn.disabled = true;
    try {
      await CastleAPI.ieAction(currentGameId, 'home_card', { instance_id: inst.id }, activeFaction);
      await loadGameDetail(currentGameId);
    } catch (err) { btn.disabled = false; div.querySelector('.card-error').textContent = err.message; }
  });
  // Ops button
  div.querySelector('.ops-btn')?.addEventListener('click', async (e) => {
    e.stopPropagation();
    const notes = div.querySelector('.play-notes')?.value || '';
    const errEl = div.querySelector('.card-error');
    if (pipSpecial && !isResource) return _pipPlaySpecialCard(inst, 'ops', errEl, notes, game);
    await doPlayCard(inst.id, 'ops', errEl, notes);
  });

  // Event / active event button
  const eventBtn = div.querySelector('.event-btn');
  if (eventBtn) {
    if (isNostradamus) {
      eventBtn.addEventListener('click', async (e) => {
        e.stopPropagation();
        const errEl = div.querySelector('.card-error');
        errEl.textContent = '';
        try {
          const previewCards = await CastleAPI.nostradamusStart(currentGameId, inst.id, activeFaction);
          await Promise.all([refreshHand(), CastleAPI.getLog(currentGameId).then(renderLog)]);
          if (previewCards.length) {
            openNostraPreviewModal(previewCards, activeFaction);
          } else {
            // Grand Vizier intercept paused the event — reload to surface the banner.
            await loadGameDetail(currentGameId);
          }
        } catch (err) { errEl.textContent = err.message; }
      });
    } else if (isPolishElection) {
      eventBtn.addEventListener('click', async (e) => {
        e.stopPropagation();
        const errEl = div.querySelector('.card-error');
        errEl.textContent = '';
        try {
          await CastleAPI.polishElectionStart(currentGameId, inst.id, activeFaction);
          await loadGameDetail(currentGameId);
        } catch (err) { errEl.textContent = err.message; }
      });
    } else if (isTm090) {
      eventBtn.addEventListener('click', async (e) => {
        e.stopPropagation();
        const errEl = div.querySelector('.card-error');
        errEl.textContent = '';
        const others = game.players
          .filter(p => p.faction && p.faction !== 'moderator' && p.faction !== activeFaction)
          .map(p => p.faction);
        const target = await pickFactionModal('Target ruler for TM-090', others, game);
        if (!target) return;
        if (!confirm(`Play TM-090 against ${target.toUpperCase()}? Their admin becomes 0 for the rest of this turn and they draw 1 card less at the next Card Draw.`)) return;
        const notes = div.querySelector('.play-notes')?.value || '';
        try {
          await CastleAPI.tm090RulerFallsIll(currentGameId, inst.id, target, activeFaction, notes);
          await loadGameDetail(currentGameId);
        } catch (err) { errEl.textContent = err.message; }
      });
    } else if (pipSpecial) {
      eventBtn.addEventListener('click', async (e) => {
        e.stopPropagation();
        const notes = div.querySelector('.play-notes')?.value || '';
        await _pipPlaySpecialCard(inst, 'event', div.querySelector('.card-error'), notes, game);
      });
    } else {
      eventBtn.addEventListener('click', async (e) => {
        e.stopPropagation();
        const notesEl = div.querySelector('.play-notes');
        const notes = notesEl?.value || '';
        let target = null;
        if (game.game_type_code === 'tm' && (c.card_natural_id === 'TM-075' || (c.name || '').trim().toLowerCase() === 'experienced pilot')) {
          const pool = ['muslim', 'portugal', 'spain', 'france'].filter(f => (game.players || []).some(p => p.faction === f));
          target = await pickFactionModal('Experienced Pilot: on behalf of which player?', pool, game);
          if (!target) return;
        }
        await doPlayCard(inst.id, 'event', div.querySelector('.card-error'), notes, target);
      });
    }
  }

  // Give button
  div.querySelector('.give-btn')?.addEventListener('click', async (e) => {
    e.stopPropagation();
    const notes = div.querySelector('.play-notes')?.value || '';
    await openGiveModal(inst, game, notes);
  });

  // Show card privately to another player
  div.querySelector('.show-btn')?.addEventListener('click', async (e) => {
    e.stopPropagation();
    const factions = game.players
      .filter(p => p.faction && p.faction !== 'moderator' && p.faction !== activeFaction)
      .map(p => p.faction);
    const target = await pickFactionModal('Show card to…', factions, game);
    if (!target) return;
    const notes = div.querySelector('.play-notes')?.value || '';
    try {
      await CastleAPI.showCard(currentGameId, inst.id, target, activeFaction, notes);
      div.querySelector('.card-error').textContent = `Shown to ${target} ✓`;
      const log = await CastleAPI.getLog(currentGameId);
      renderLog(log);
    } catch (err) { div.querySelector('.card-error').textContent = err.message; }
  });

  // Discard from hand
  div.querySelector('.discard-btn')?.addEventListener('click', async (e) => {
    e.stopPropagation();
    if (!confirm(`Discard "${c.name}" without playing it?`)) return;
    try {
      const discardNotes = div.querySelector('.play-notes')?.value || '';
      await CastleAPI.discardFromHand(currentGameId, inst.id, discardNotes);
      await refreshHand();
      const log = await CastleAPI.getLog(currentGameId);
      renderLog(log);
    } catch (err) { showErr(div.querySelector('.card-error'), err.message); }
  });

  // Secret discard HC
  div.querySelector('.secret-discard-btn')?.addEventListener('click', async (e) => {
    e.stopPropagation();
    if (!confirm(`Secretly discard "${c.name}"? Only you and the moderator will know.`)) return;
    try {
      await CastleAPI.secretDiscardHC(currentGameId, inst.id);
      await refreshHand();
      const log = await CastleAPI.getLog(currentGameId);
      renderLog(log);
    } catch (err) { div.querySelector('.card-error').textContent = err.message; }
  });

  return div;
}

async function doPlayCard(instanceId, playType, errEl, notes = '', target = null) {
  if (errEl) errEl.textContent = '';
  try {
    await CastleAPI.playCard(currentGameId, instanceId, playType, notes, activeFaction, null, target);
    const [log, activeEvents] = await Promise.all([
      CastleAPI.getLog(currentGameId),
      CastleAPI.getActiveEvents(currentGameId).catch(() => []),
    ]);
    await refreshHand();
    renderLog(log);
    if (activeEvents.length) {
      qs('#active-events-bar').hidden = false;
      renderActiveEvents(activeEvents);
    } else {
      qs('#active-events-bar').hidden = true;
      qs('#active-events-bar').innerHTML = '';
    }
    renderDiplomacyPanel(currentGame).catch(() => {});
    if (currentGame?.game_type_code === 'tm') {
      renderHeadlinesPanel(currentGame).catch(() => {});
    }
  } catch (err) {
    if (errEl) errEl.textContent = err.message;
    else showErr('hand-error', err.message);
  }
}

async function refreshHand() {
  const [hand, deckState, game] = await Promise.all([
    CastleAPI.getHand(currentGameId, activeFaction).catch(() => []),
    CastleAPI.getDeckState(currentGameId).catch(() => []),
    CastleAPI.getGame(currentGameId).catch(() => currentGame),
  ]);
  currentGame = game;
  renderPlayers(game);
  renderHand(hand, game);
  renderShownToMeUnderHand(game);
  renderShownByMeUnderHand(game);
  renderDeckState(deckState);

  // Auto-pass if hand is now empty (and not already passed). Not in TM: the server passes him when
  // the impulse of his last card ends (11.0); passing here threw that card's CP away
  if (activeFaction && activeFaction !== 'moderator' && game.game_type_code !== 'tm') {
    const myPlayer = game.players.find(p => p.faction === activeFaction);
    if (myPlayer && !myPlayer.passed_current_turn && hand.length === 0) {
      try {
        await CastleAPI.endTurn(currentGameId, activeFaction);
        // Refresh once more to reflect auto-pass
        const [hand2, ds2, game2] = await Promise.all([
          CastleAPI.getHand(currentGameId, activeFaction).catch(() => []),
          CastleAPI.getDeckState(currentGameId).catch(() => []),
          CastleAPI.getGame(currentGameId).catch(() => game),
        ]);
        currentGame = game2;
        renderPlayers(game2);
        renderHand(hand2, game2);
        renderDeckState(ds2);
      } catch (_) { /* ignore — might already be passed */ }
    }
  }
}

// ── Give card modal ───────────────────────────────────────────────────────────
async function openGiveModal(inst, game, notes = '') {
  const c = inst.card;
  const isHome = (c.card_type === 'home' || c.is_home_card);
  const overlay = el('div', 'overlay');
  const box = el('div', 'overlay-box');
  box.style.maxWidth = '400px';

  const factions = game.players
    .filter(p => p.faction && p.faction !== 'moderator' && p.faction !== activeFaction)
    .map(p => p.faction);

  box.innerHTML = `
    <div class="overlay-header">
      <h3>Give "${esc(c.name)}"${_pipAlignFor(c)}</h3>
      <button class="btn-ghost btn-sm" id="close-give">✕</button>
    </div>
    <p class="text-muted text-sm" style="margin-bottom:.75rem">Give this specific card to:</p>
    <div class="give-card-options">
      ${factions.map(f => `<button class="btn-secondary give-to-btn" data-f="${esc(f)}" data-inst="${inst.id}">
        <span class="faction-${esc(f)}">${esc(f.toUpperCase())}</span>
      </button>`).join('')}
    </div>
    <p class="error-msg" id="give-error" style="margin-top:.5rem"></p>`;

  overlay.appendChild(box);
  document.body.appendChild(overlay);
  qs('#close-give', box).addEventListener('click', () => overlay.remove());
  overlay.addEventListener('click', (e) => { if (e.target === overlay) overlay.remove(); });

  box.querySelectorAll('.give-to-btn').forEach(btn => {
    btn.addEventListener('click', async () => {
      try {
        await CastleAPI.giveCard(currentGameId, btn.dataset.f, inst.id, false, activeFaction, null, notes);
        overlay.remove();
        await refreshHand();
        const log = await CastleAPI.getLog(currentGameId);
        renderLog(log);
      } catch (err) { qs('#give-error', box).textContent = err.message; }
    });
  });
}

// ── Active events ─────────────────────────────────────────────────────────────
// TM: the war cards are drawn under the map with their troops (tm-map.js renderBoxes), so the
// list leaves them out for everyone, the moderator too (the moderator, 17 Dec 2026). Any other
// card on the table stays listed.
const _TM_ON_MAP = new Set(['TM-016', 'TM-017', 'TM-024', 'TM-129']);
// Castles of Sand: the card's timer (games/cos/timers.py), ticking in every interim;
// the card's text gives the start ("with a 6 turn timer"). Daniel Hartsig, 18 Dec 2026.
function _cosTimerHtml(inst) {
  const t = (currentGame?.game_variables?.cos_timers || {})[String(inst.id)];
  const m = /(\d+)\s*-?\s*turn timer/i.exec(inst.card?.description || '');
  const printed = m ? Number(m[1]) : null;
  const ctl = !isObserver;
  if (!t) {
    if (!ctl) return '';
    return `<div class="cos-timer text-xs">${printed ? `<button class="btn-ghost btn-sm" data-cos-timer="${inst.id}" data-left="${printed}">⏳ Start its ${printed} turn timer</button>`
      : `<button class="btn-ghost btn-sm" data-cos-timer="${inst.id}" data-left="1" title="A timer ticks down at the end of every interim">⏳ Add a timer</button>`}</div>`;
  }
  const out = !t.left;
  return `<div class="cos-timer text-xs${out ? ' cos-timer-out' : ''}">⏳ ${out ? '<strong>Timer run out</strong>: resolve what it does when it expires, then discard it' : `<strong>${t.left}</strong> turn${t.left === 1 ? '' : 's'} left (ticks at the end of every interim)`}
    ${ctl ? `<button class="btn-ghost btn-sm" data-cos-timer="${inst.id}" data-left="${Math.max(0, t.left - 1)}" title="One less">−1</button><button class="btn-ghost btn-sm" data-cos-timer="${inst.id}" data-left="${t.left + 1}" title="One more">+1</button><button class="btn-ghost btn-sm" data-cos-timer="${inst.id}" data-left="" title="Take the timer off">✕</button>` : ''}</div>`;
}

function renderActiveEvents(events) {
  const bar = qs('#active-events-bar');
  if (currentGame?.game_type_code === 'tm') {
    events = (events || []).filter(i => !_TM_ON_MAP.has(i.card?.card_natural_id));
  }
  if (!events || !events.length) { bar.hidden = true; bar.innerHTML = ''; return; }
  bar.hidden = false;
  bar.innerHTML = '<div class="section-title" style="margin-bottom:.5rem">Active Events</div>';
  // The Polish Royal Election resolves itself once every eligible power has
  // submitted, so forcing it to the discard/removed pile is a moderator-only
  // escape hatch — players must never see (nor press) those buttons. Same
  // "can moderate this table" test used elsewhere, so a table with no
  // moderator seat still has someone able to unstick the election.
  const canModerate = !isObserver && activeFaction === 'moderator';
  const tmMod = canModerate && currentGame?.game_type_code === 'tm';
  for (const inst of events) {
    const c = inst.card;
    const isPolish = c.card_natural_id === 'VQ-086';
    const div = el('div', 'active-event');

    if (isPolish) {
      const election = currentGame?.game_variables?.polish_election;
      const eligible = election?.eligible_factions ?? [];
      const submitted = election?.submissions ?? {};
      const myFactionEligible = activeFaction && eligible.includes(activeFaction);
      const alreadySubmitted  = submitted[activeFaction] !== undefined && submitted[activeFaction] !== null;

      const statusRows = eligible.map(f => {
        const done = submitted[f] != null;
        return `<span style="margin-right:.75rem">${done ? '✓' : '⏳'} <strong>${f.toUpperCase()}</strong></span>`;
      }).join('');

      div.innerHTML = `
        <div class="active-event-name">${esc(c.name)}${_pipAlignFor(c)} <span class="text-muted text-xs">${esc(c.card_natural_id)}</span>
          <span class="badge" style="background:var(--accent);color:#fff;font-size:.65rem;margin-left:.4rem">ELECTION IN PROGRESS</span>
        </div>
        <div style="margin:.4rem 0">${statusRows}</div>
        ${!isObserver && myFactionEligible && !alreadySubmitted ? `<div class="active-event-actions">
          <button class="btn-primary btn-sm polish-submit-card-btn">Submit a Card/Treasure</button>
          <button class="btn-ghost btn-sm polish-submit-pass-btn">Pass (no card)</button>
        </div>` : ''}
        ${alreadySubmitted ? `<p class="text-muted text-xs" style="margin-top:.3rem">✓ ${activeFaction?.toUpperCase()} has submitted their choice.</p>` : ''}
        ${canModerate ? `<div class="active-event-actions" style="margin-top:.5rem;border-top:1px solid var(--border);padding-top:.5rem">
          <button class="btn-secondary btn-sm resolve-discard" data-id="${inst.id}" style="opacity:.6">→ Discard (mod override)</button>
          <button class="btn-ghost btn-sm resolve-remove" data-id="${inst.id}" style="opacity:.6">→ Remove (mod override)</button>
        </div>` : ''}`;
    } else {
      // Prefer the backend's explicit valid_resolve_actions when present
      // (e.g. TM-016/TM-017 two-phase cards force a single button per
      // resolution). Fall back to the legacy active_discard heuristic.
      const allowed = inst.valid_resolve_actions
        || (c.after_event_action === 'active_discard' ? ['discard'] : ['discard', 'remove']);
      const showDiscard = allowed.includes('discard');
      const showRemove  = allowed.includes('remove');
      const meta = (currentGame && currentGame.game_variables && currentGame.game_variables.pip_table_meta) || {};
      const tmeta = meta[String(inst.id)] || null;
      // On-table Court Intrigues (PIP-103) always targets Byzantium — fall back
      // to that for games where it entered play before the target was recorded.
      const tgt = (tmeta && tmeta.target) || (c.card_natural_id === 'PIP-103' ? 'byzantium' : null);
      const targetBadge = tgt
        ? `<span class="badge" style="background:var(--accent2,#7b5ea7);color:#fff;font-size:.62rem;margin-left:.4rem">▶ ${esc(tgt.toUpperCase())}</span>` : '';
      // CoS 1110: the Holy Lance with Antioch's Marshal, the True Cross with Jerusalem's
      // Faction Head (Scenarios guide v20261201; castle/games/cos/decks.py ASSIGNED)
      const cosHeld = currentGame?.game_type_code === 'cos' ? currentGame?.game_variables?.cos?.assigned?.[String(inst.id)] : null;
      const heldBadge = cosHeld
        ? `<span class="badge" style="background:var(--accent);color:#fff;font-size:.62rem;margin-left:.4rem">assigned to ${cosHeld === 'Head' ? "Jerusalem's Faction Head" : "Antioch's Marshal"}</span>` : '';
      const cosTimer = currentGame?.game_type_code === 'cos' ? _cosTimerHtml(inst) : '';
      div.innerHTML = `
        <div class="active-event-name">${esc(c.name)}${_pipAlignFor(c)} <span class="text-muted text-xs">${esc(c.card_natural_id)}</span>${targetBadge}${heldBadge}</div>${cosTimer}
        ${c.description ? `<div class="active-event-desc">${esc(c.description)}</div>` : ''}
        ${!isObserver && (currentGame?.game_type_code !== 'tm' || canModerate) ? `<div class="active-event-actions">
          ${showDiscard ? `<button class="btn-secondary btn-sm resolve-discard" data-id="${inst.id}"${tmMod ? ' title="Moderator correction: CASTLE moves it to its pile when its event is over"' : ''}>→ Discard${tmMod ? ' (moderator)' : ''}</button>` : ''}
          ${showRemove ? `<button class="btn-ghost btn-sm resolve-remove" data-id="${inst.id}"${tmMod ? ' title="Moderator correction"' : ''}>→ Remove${tmMod ? ' (moderator)' : ''}</button>` : ''}
        </div>` : ''}
        ${currentGame?.game_type_code === 'tm' && !canModerate ? '<div class="text-xs text-muted" style="margin-top:.2rem">On the table until its event is over; CASTLE then moves it to its pile.</div>' : ''}`;
    }
    bar.appendChild(div);
  }

  bar.querySelectorAll('[data-cos-timer]').forEach(btn => btn.addEventListener('click', async () => {
    const v = btn.dataset.left === '' ? null : Number(btn.dataset.left);
    btn.disabled = true;
    try { await CastleAPI.cosTimer(currentGameId, Number(btn.dataset.cosTimer), v, activeFaction); await loadGameDetail(currentGameId); }
    catch (err) { btn.disabled = false; alert(err.message); }
  }));
  bar.querySelectorAll('.resolve-discard').forEach(btn =>
    btn.addEventListener('click', async () => {
      await CastleAPI.resolveActiveEvent(currentGameId, +btn.dataset.id, 'discard');
      await reloadActiveEvents();
    })
  );
  bar.querySelectorAll('.resolve-remove').forEach(btn =>
    btn.addEventListener('click', async () => {
      await CastleAPI.resolveActiveEvent(currentGameId, +btn.dataset.id, 'remove');
      await reloadActiveEvents();
    })
  );

  // Polish Election: submit card
  bar.querySelectorAll('.polish-submit-card-btn').forEach(btn =>
    btn.addEventListener('click', () => openPolishSubmitModal(activeFaction))
  );
  // Polish Election: pass
  bar.querySelectorAll('.polish-submit-pass-btn').forEach(btn =>
    btn.addEventListener('click', async () => {
      if (!confirm(`Pass the Polish Election for ${activeFaction?.toUpperCase()}? You won't roll a die.`)) return;
      try {
        await CastleAPI.polishElectionSubmit(currentGameId, null, activeFaction);
        await loadGameDetail(currentGameId);
      } catch (err) { alert(err.message); }
    })
  );
}

async function reloadActiveEvents() {
  const events = await CastleAPI.getActiveEvents(currentGameId).catch(() => []);
  const bar = qs('#active-events-bar');
  if (events.length) {
    bar.hidden = false;
    renderActiveEvents(events);
  } else {
    bar.hidden = true;
    bar.innerHTML = '';
  }
  const log = await CastleAPI.getLog(currentGameId);
  renderLog(log);
}

// ── Nostradamus preview (VQ-063) ──────────────────────────────────────────────

function openNostraPreviewModal(previewCards, faction) {
  const n = previewCards.length;
  const overlay = el('div', 'overlay');
  const box = el('div', 'overlay-box');
  box.style.maxWidth = '580px';
  box.innerHTML = `
    <div class="overlay-header">
      <h3>Nostradamus' Prophecies</h3>
      <p class="text-muted text-sm">You drew <strong>${n}</strong> card${n !== 1 ? 's' : ''} — keep 1. The rest will be shuffled back into the deck without being revealed.</p>
    </div>
    <div id="nostra-list" style="display:flex;flex-direction:column;gap:.6rem;margin:.75rem 0;max-height:55vh;overflow-y:auto"></div>
    <p class="error-msg" id="nostra-err"></p>`;

  const listEl = qs('#nostra-list', box);
  for (const inst of previewCards) {
    const c = inst.card;
    const ctype = c.card_type || (c.is_home_card ? 'home' : c.mandatory_event ? 'mandatory' : 'event');
    const row = el('div', 'pile-card');
    row.style.cssText = 'display:flex;align-items:flex-start;gap:.75rem;flex-wrap:wrap';
    row.innerHTML = `
      <div style="flex:1">
        <div class="pile-card-name">${esc(c.name)}${_pipAlignFor(c)} <span class="badge badge-${esc(ctype)}">${esc(ctype)}</span> <span class="text-muted text-xs">${c.ops_value} ops</span> <span class="text-muted text-xs" style="font-family:monospace">${esc(c.card_natural_id)}</span></div>
        ${c.description ? `<div class="pile-card-desc text-xs">${esc(c.description)}</div>` : ''}
      </div>
      <button class="btn-primary btn-sm nostra-keep-btn" data-id="${inst.id}" style="flex-shrink:0">Keep this one →</button>`;
    listEl.appendChild(row);
  }

  const errEl = qs('#nostra-err', box);
  box.querySelectorAll('.nostra-keep-btn').forEach(btn => {
    btn.addEventListener('click', async () => {
      box.querySelectorAll('.nostra-keep-btn').forEach(b => { b.disabled = true; });
      errEl.textContent = '';
      try {
        await CastleAPI.nostradamusPick(currentGameId, +btn.dataset.id, faction);
        overlay.remove();
        await loadGameDetail(currentGameId);
      } catch (err) {
        box.querySelectorAll('.nostra-keep-btn').forEach(b => { b.disabled = false; });
        errEl.textContent = err.message;
      }
    });
  });

  overlay.appendChild(box);
  document.body.appendChild(overlay);
}

function showNostraPreviewPanel(previewCards, faction) {
  // Show as a persistent panel in the hand section (for page-reload recovery)
  const handSec = qs('#hand-section');
  if (!handSec) return;
  const existing = qs('#nostra-recovery-panel');
  if (existing) existing.remove();

  const panel = el('div', 'card panel mb');
  panel.id = 'nostra-recovery-panel';
  panel.style.cssText = 'border:2px solid var(--accent);margin-bottom:1rem';
  panel.innerHTML = `
    <div class="section-title" style="color:var(--accent)">⚡ Nostradamus' Prophecies — Select 1 card to keep</div>
    <p class="text-muted text-xs" style="margin-bottom:.5rem">The rest will be shuffled back into the deck.</p>
    <div id="nostra-recovery-list" style="display:flex;flex-direction:column;gap:.5rem"></div>
    <p class="error-msg" id="nostra-recovery-err"></p>`;

  const listEl = qs('#nostra-recovery-list', panel);
  for (const inst of previewCards) {
    const c = inst.card;
    const ctype = c.card_type || (c.is_home_card ? 'home' : c.mandatory_event ? 'mandatory' : 'event');
    const row = el('div', 'pile-card');
    row.style.cssText = 'display:flex;align-items:flex-start;gap:.75rem;flex-wrap:wrap';
    row.innerHTML = `
      <div style="flex:1">
        <div class="pile-card-name">${esc(c.name)}${_pipAlignFor(c)} <span class="badge badge-${esc(ctype)}">${esc(ctype)}</span> <span class="text-muted text-xs">${c.ops_value} ops</span></div>
        ${c.description ? `<div class="pile-card-desc text-xs">${esc(c.description)}</div>` : ''}
      </div>
      <button class="btn-primary btn-sm nostra-keep-btn" data-id="${inst.id}" style="flex-shrink:0">Keep →</button>`;
    listEl.appendChild(row);
  }

  const errEl = qs('#nostra-recovery-err', panel);
  panel.querySelectorAll('.nostra-keep-btn').forEach(btn => {
    btn.addEventListener('click', async () => {
      panel.querySelectorAll('.nostra-keep-btn').forEach(b => { b.disabled = true; });
      errEl.textContent = '';
      try {
        await CastleAPI.nostradamusPick(currentGameId, +btn.dataset.id, faction);
        panel.remove();
        await loadGameDetail(currentGameId);
      } catch (err) {
        panel.querySelectorAll('.nostra-keep-btn').forEach(b => { b.disabled = false; });
        errEl.textContent = err.message;
      }
    });
  });

  handSec.insertAdjacentElement('afterbegin', panel);
}

// ── Polish Royal Election submit modal (VQ-086) ───────────────────────────────

async function openPolishSubmitModal(faction) {
  let hand = [];
  try { hand = await CastleAPI.getHand(currentGameId, faction); } catch (_) {}
  // Home cards always allowed; mandatory non-home cards excluded
  const eligible = hand.filter(inst => {
    const c = inst.card;
    if (c.is_home_card || c.card_type === 'home') return true;
    return c.card_type !== 'mandatory' && !c.mandatory_event;
  });
  console.debug('[Polish Election] hand:', hand.map(i => ({id:i.id, name:i.card.name, card_type:i.card.card_type, is_home_card:i.card.is_home_card, mandatory_event:i.card.mandatory_event, state:i.state})));
  console.debug('[Polish Election] eligible after filter:', eligible.map(i => i.card.name));

  const overlay = el('div', 'overlay');
  const box = el('div', 'overlay-box');
  box.style.maxWidth = '540px';
  box.innerHTML = `
    <div class="overlay-header">
      <h3>Polish Royal Election — ${faction?.toUpperCase()}</h3>
      <p class="text-muted text-sm">Select a card or treasure from your hand to commit to the election. Its CP value will be added to your die roll. Or pass if you don't want to participate.</p>
    </div>
    <div id="polish-hand-list" style="display:flex;flex-direction:column;gap:.5rem;margin:.75rem 0;max-height:50vh;overflow-y:auto"></div>
    <div style="margin-top:.75rem;border-top:1px solid var(--border);padding-top:.75rem">
      <button class="btn-ghost btn-sm" id="polish-pass-btn">Pass — don't participate</button>
    </div>
    <p class="error-msg" id="polish-err"></p>`;

  const listEl = qs('#polish-hand-list', box);
  if (!eligible.length) {
    listEl.innerHTML = '<p class="text-muted text-sm">No eligible cards in hand.</p>';
  }
  for (const inst of eligible) {
    const c = inst.card;
    const row = el('div', 'pile-card');
    row.style.cssText = 'display:flex;align-items:flex-start;gap:.75rem;flex-wrap:wrap;cursor:pointer';
    row.innerHTML = `
      <div style="flex:1">
        <div class="pile-card-name">${esc(c.name)}${_pipAlignFor(c)} <span class="text-muted text-xs">${c.ops_value} ops</span> <span class="badge badge-${c.card_type || 'event'}">${c.card_type || 'event'}</span></div>
        ${c.description ? `<div class="pile-card-desc text-xs">${esc(c.description)}</div>` : ''}
      </div>
      <button class="btn-primary btn-sm polish-pick-btn" data-id="${inst.id}" style="flex-shrink:0">Commit this card</button>`;
    listEl.appendChild(row);
  }

  const errEl = qs('#polish-err', box);

  const submit = async (cardInstanceId) => {
    box.querySelectorAll('.polish-pick-btn, #polish-pass-btn').forEach(b => { b.disabled = true; });
    errEl.textContent = '';
    try {
      const res = await CastleAPI.polishElectionSubmit(currentGameId, cardInstanceId, faction);
      overlay.remove();
      await loadGameDetail(currentGameId);
      if (res.status === 'resolved') {
        // Election resolved — game detail reload will show the log
      }
    } catch (err) {
      box.querySelectorAll('.polish-pick-btn, #polish-pass-btn').forEach(b => { b.disabled = false; });
      errEl.textContent = err.message;
    }
  };

  box.querySelectorAll('.polish-pick-btn').forEach(btn =>
    btn.addEventListener('click', () => submit(+btn.dataset.id))
  );
  qs('#polish-pass-btn', box).addEventListener('click', () => {
    if (confirm(`Pass the Polish Election for ${faction?.toUpperCase()}? You won't roll a die.`)) submit(null);
  });

  overlay.appendChild(box);
  document.body.appendChild(overlay);
}

// ── Info panel (right column) ─────────────────────────────────────────────────
function renderInfoPanel(game, deckState) {
  const sec = qs('#info-section');
  sec.innerHTML = '';

  const _infoFactionOrder = _turnOrderFor(game).filter(f => f !== 'moderator');
  const sortedInfoPlayers = [...game.players].sort((a, b) => {
    if (a.faction === 'moderator') return 1;
    if (b.faction === 'moderator') return -1;
    const ai = _infoFactionOrder.indexOf(a.faction ?? '');
    const bi = _infoFactionOrder.indexOf(b.faction ?? '');
    return (ai === -1 ? 90 : ai) - (bi === -1 ? 90 : bi);
  });

  // VP display / editor — PIP tracks VP and cards-to-deal in the dedicated VP
  // centre below the map, so these right-column panels are redundant there and
  // are skipped entirely for PIP games.
  if (game.game_type_code !== 'pip') {
  const vpDiv = el('div', 'panel mb');
  if (game.game_type_code === 'tm') vpDiv.hidden = true;   // TM: VP on the Power Boards (the moderator, 17 Dec 2026)
  const canEditVP = game.game_type_code !== 'pip' && game.game_type_code !== 'tm' && (   // TM: VP from the map (tm_vp)
    game.players.some(p => p.user_id === currentUser.id));

  if (canEditVP) {
    // Editable VP editor (existing code)
    vpDiv.innerHTML = `<div class="section-title">Victory Points</div>
      <table>
        <thead><tr><th>Faction</th><th>Player</th><th>VP</th></tr></thead>
        <tbody id="vp-tbody"></tbody>
      </table>
      <button class="btn-secondary btn-sm mt-sm" id="save-vp-btn" style="margin-top:.6rem">Save VP</button>`;
    sec.appendChild(vpDiv);
    const vpTbody = qs('#vp-tbody', vpDiv);
    for (const p of sortedInfoPlayers) {
      if (p.faction === 'moderator') continue;
      const tr = document.createElement('tr');
      tr.innerHTML = `
        <td style="white-space:nowrap"><span class="faction-${esc(p.faction || '')}">${esc((p.faction || '—').toUpperCase())}</span></td>
        <td class="text-muted">${esc(p.user_display_name || '')}</td>
        <td><input class="editable-num vp-input" data-faction="${esc(p.faction)}" type="number" value="${p.current_vp}" min="-99" max="999" /></td>`;
      vpTbody.appendChild(tr);
    }
    qs('#save-vp-btn', vpDiv).addEventListener('click', async () => {
      const vp = {};
      vpDiv.querySelectorAll('.vp-input').forEach(inp => { vp[inp.dataset.faction] = parseInt(inp.value) || 0; });
      try {
        await CastleAPI.updateVariables(currentGameId, { vp, vp_absolute: true }, activeFaction);
        const [game2, log] = await Promise.all([CastleAPI.getGame(currentGameId), CastleAPI.getLog(currentGameId)]);
        currentGame = game2;
        renderInfoPanel(currentGame, deckState);
        renderLog(log);
      } catch (err) { alert(err.message); }
    });
  } else {
    // Read-only VP display
    vpDiv.innerHTML = `<div class="section-title">Victory Points</div>
      <table>
        <thead><tr><th>Faction</th><th>VP</th></tr></thead>
        <tbody></tbody>
      </table>`;
    sec.appendChild(vpDiv);
    const vtbody = vpDiv.querySelector('tbody');
    for (const p of sortedInfoPlayers) {
      if (p.faction === 'moderator') continue;
      const tr = document.createElement('tr');
      tr.innerHTML = `
        <td style="white-space:nowrap"><span class="faction-${esc(p.faction || '')}">${esc((p.faction || '—').toUpperCase())}</span></td>
        <td><strong class="vp-ro" data-faction="${esc(p.faction)}">${p.current_vp}</strong></td>`;
      vtbody.appendChild(tr);
    }
  }

  // Cards to Deal — PIP computes this automatically (keys + ruler + card markers).
  // TM: not shown, CASTLE deals by itself (castle/hand_sizes.py; the moderator's request of 17 Dec 2026)
  if (game.game_type_code !== 'tm') {
  const handAuto = game.game_type_code === 'pip';
  const handDiv = el('div', 'panel mb');
  handDiv.innerHTML = `<div class="section-title">Cards to Deal <span class="text-muted text-xs">(regular main cards per turn, excl. HC)${handAuto ? ' · auto for PIP — see the VP centre' : ''}</span></div>
    <table>
      <thead><tr><th>Faction</th><th title="New cards to deal next turn">New</th><th title="Held + new = total regular cards">→ Total</th></tr></thead>
      <tbody id="hs-tbody"></tbody>
    </table>
    ${handAuto ? '' : '<button class="btn-secondary btn-sm" id="save-hs-btn" style="margin-top:.6rem">Save</button>'}`;
  sec.appendChild(handDiv);

  const hsTbody = qs('#hs-tbody', handDiv);
  for (const p of sortedInfoPlayers) {
    if (p.faction === 'moderator') continue;
    const held = p.hand_regular ?? 0;
    const newCards = p.cards_next_turn ?? 0;
    const total = held + newCards;
    const tr = document.createElement('tr');
    tr.innerHTML = `
      <td style="white-space:nowrap"><span class="faction-${esc(p.faction || '')}">${esc((p.faction || '—').toUpperCase())}</span></td>
      <td>${handAuto ? `<strong>${newCards}</strong>` : `<input class="editable-num hs-input" data-faction="${esc(p.faction)}" type="number" value="${newCards}" min="0" max="20" style="width:3.5rem" />`}</td>
      <td class="text-muted text-xs" style="white-space:nowrap">${held}h + <strong>${newCards}</strong> new = ${total}</td>`;
    hsTbody.appendChild(tr);
  }
  if (!handAuto) qs('#save-hs-btn', handDiv).addEventListener('click', async () => {
    const hand_sizes = {};
    handDiv.querySelectorAll('.hs-input').forEach(inp => {
      hand_sizes[inp.dataset.faction] = parseInt(inp.value) || 0;
    });
    try {
      await CastleAPI.updateVariables(currentGameId, { hand_sizes }, activeFaction);
      const [game2, log] = await Promise.all([CastleAPI.getGame(currentGameId), CastleAPI.getLog(currentGameId)]);
      currentGame = game2;
      renderInfoPanel(currentGame, deckState);
      renderLog(log);
    } catch (err) { alert(err.message); }
  });
  } // end Cards to Deal (not TM)
  } // end non-PIP VP + Cards-to-Deal panels (PIP uses the VP centre instead)

  // VQ-specific variables
  if (game.game_type_code === 'vq') {
    const ligaDiv = el('div', 'panel mb');
    const ligaVal = game.game_variables?.catholic_league || false;
    const psVal   = game.game_variables?.protestant_spaces ?? 18;
    const canEditLiga = !isObserver && (
      game.players.some(p => p.user_id === currentUser.id)
    );
    const phiConquered = !!game.game_variables?.philippines_conquered;
    const canEditPhi   = !isObserver && activeFaction === 'moderator';
    ligaDiv.innerHTML = `<div class="section-title">VQ Variables</div>
      <div style="display:flex;align-items:center;gap:1rem;flex-wrap:wrap;margin-bottom:.5rem">
        <span class="text-sm">Protestant Spaces</span>
        <div class="flex items-center gap-sm">
          ${!isObserver ? `<button class="btn-ghost btn-sm" id="ps-minus" style="width:1.8rem;padding:0">−</button>` : ''}
          <strong id="ps-val" style="min-width:2rem;text-align:center;font-size:1.1rem">${psVal}</strong>
          ${!isObserver ? `<button class="btn-ghost btn-sm" id="ps-plus"  style="width:1.8rem;padding:0">+</button>` : ''}
        </div>
      </div>
      ${canEditLiga ? `<div class="toggle-wrap">
        <label class="toggle">
          <input type="checkbox" id="liga-toggle" ${ligaVal ? 'checked' : ''}>
          <span class="toggle-slider"></span>
        </label>
        <span class="text-sm">Catholic League formed</span>
      </div>` : ligaVal ? `<p class="text-sm text-muted">Catholic League: <strong>active</strong></p>` : ''}
      <div class="toggle-wrap" style="margin-top:.5rem">
        <label class="toggle">
          <input type="checkbox" id="phi-toggle" ${phiConquered ? 'checked' : ''} ${canEditPhi ? '' : 'disabled'}>
          <span class="toggle-slider"></span>
        </label>
        <span class="text-sm">Philippines conquered</span>
      </div>`;
    sec.appendChild(ligaDiv);

    if (!isObserver) {
      let _ps = psVal;
      const psEl = qs('#ps-val', ligaDiv);
      const save = async (val) => {
        try {
          await CastleAPI.updateVariables(currentGameId, { game_variables: { protestant_spaces: val } }, activeFaction);
          psEl.textContent = val;
          const log = await CastleAPI.getLog(currentGameId);
          renderLog(log);
        } catch (err) { alert(err.message); psEl.textContent = _ps; }
      };
      qs('#ps-minus', ligaDiv)?.addEventListener('click', async () => { _ps = Math.max(0, _ps - 1); psEl.textContent = _ps; await save(_ps); });
      qs('#ps-plus',  ligaDiv)?.addEventListener('click', async () => { _ps = _ps + 1;               psEl.textContent = _ps; await save(_ps); });
    }

    if (canEditLiga) {
      qs('#liga-toggle', ligaDiv)?.addEventListener('change', async (e) => {
        try {
          await CastleAPI.updateVariables(currentGameId, { game_variables: { catholic_league: e.target.checked } }, activeFaction);
          const log = await CastleAPI.getLog(currentGameId);
          renderLog(log);
        } catch (err) { alert(err.message); e.target.checked = !e.target.checked; }
      });
    }
    if (canEditPhi) {
      qs('#phi-toggle', ligaDiv)?.addEventListener('change', async (e) => {
        try {
          await CastleAPI.updateVariables(currentGameId, { game_variables: { philippines_conquered: e.target.checked } }, activeFaction);
          const log = await CastleAPI.getLog(currentGameId);
          renderLog(log);
        } catch (err) { alert(err.message); e.target.checked = !e.target.checked; }
      });
    }
  }

  // (TM: no TM Variables panel. The Pope is drawn on the map, the Papacy's ally is set from
  // its window on the map, and the Peace of Alcaçovas is signed with its card or a Diplomacy
  // deal; the moderator, 15 and 17 Dec 2026.)

  // IE: the events whose effect lasts (castle/games/ie/effects.py)
  if (game.game_type_code === 'ie') {
    const ieDiv = el('div', 'panel mb');
    ieDiv.id = 'ie-effects-panel';
    ieDiv.innerHTML = '<div class="section-title">IE Lasting Events</div><p class="text-xs text-muted">Loading…</p>';
    sec.appendChild(ieDiv);
    _renderIeEffects(ieDiv, game, !isObserver);
  }

  // (TM: no Settlements & Caravans panel. The map shows the settlements, the caravans
  // and their resources, and a settlement's window holds the moderator's
  // corrections; the moderator, 17 Dec 2026.)

  // Deck state
  if (deckState.length) {
    const deckDiv = el('div', 'panel mb');
    deckDiv.innerHTML = '<div class="section-title">Deck State</div>';
    for (const d of deckState) {
      const row = el('div', 'text-sm');
      row.style.cssText = 'display:flex;justify-content:space-between;padding:.3rem 0;border-bottom:1px solid var(--border)';
      row.innerHTML = `<span style="text-transform:uppercase;font-size:.72rem;color:var(--text-muted)">${esc(d.deck_type)}</span>
        <span>${d.in_deck} deck · ${d.in_hand} hand · ${d.discarded} disc${d.hc_discarded ? ` · ${d.hc_discarded} HC disc` : ''} · ${d.removed} rem${d.in_play ? ` · ${d.in_play} active` : ''}${d.on_board ? ` · ${d.on_board} board` : ''}</span>`;
      deckDiv.appendChild(row);
    }

    // Pile view buttons
    // Deck view / move / reshuffle are moderator-only powers. A player who also
    // created the game or is a site admin must NOT get them while playing.
    const isMod4 = activeFaction === 'moderator';
    const pileRow = el('div', 'flex gap-sm mt-sm flex-wrap');
    const hasTreasures = deckState.some(d => d.deck_type === 'treasures');
    const isVQGame = game.game_type_code === 'vq';
    const hasHCDiscard = isVQGame || game.game_type_code === 'ie';
    pileRow.innerHTML = `
      <button class="btn-ghost btn-sm" id="view-discard-btn">Discard pile</button>
      ${hasTreasures ? `<button class="btn-ghost btn-sm" id="view-treasure-discard-btn">Treasure discard</button>` : ''}
      ${hasHCDiscard ? `<button class="btn-ghost btn-sm" id="view-hc-discard-btn">HC discard</button>` : ''}
      <button class="btn-ghost btn-sm" id="view-removed-btn">Removed</button>
      ${activeFaction === 'moderator' ? `<button class="btn-ghost btn-sm" id="view-deck-btn">View deck</button>` : ''}
      ${activeFaction === 'moderator' && hasTreasures ? `<button class="btn-ghost btn-sm" id="view-treasure-deck-btn">View treasures deck</button>` : ''}`;
    deckDiv.appendChild(pileRow);
    sec.appendChild(deckDiv);

    const _modFactions = game.players.filter(p => p.faction && p.faction !== 'moderator').map(p => p.faction);
    // Moderator faction only — site admin playing a faction uses player actions, not mod actions
    const _isModerating = activeFaction === 'moderator';
    const _modActions = _isModerating ? [
      { label: '→ Deck',   state: 'in_deck' },
      { label: '→ Deck (top)', state: 'in_deck', pos: 'top' },
      { label: '→ Remove', state: 'removed' },
      ..._modFactions.map(f => ({ label: `→ ${f.toUpperCase()}`, state: 'in_hand', faction: f })),
      // a card that left the table by mistake goes back to the Active Events (17 Dec 2026)
      ...(game.game_type_code === 'tm' ? [{ label: '→ Back on the table', state: 'in_play' }] : []),
    ] : [];

    const _playerRetrieve = (!isObserver && activeFaction && !_isModerating && game.game_type_code !== 'tm')
      ? [
          { label: '→ My hand', type: 'retrieve' },
          { label: '→ Deck',    type: 'return-deck' },
        ]
      : [];
    qs('#view-discard-btn', pileRow).addEventListener('click', async () => {
      const [cards, log] = await Promise.all([
        CastleAPI.getDiscard(currentGameId, 'main', activeFaction),
        CastleAPI.getLog(currentGameId),
      ]);
      const eventPlayedIds = new Set(
        log.filter(e => e.action_type === 'play_event' && e.turn_number === currentGame.current_turn && e.card_instance_id)
           .map(e => e.card_instance_id)
      );
      openPileModal('Discard Pile', cards, _modActions, _playerRetrieve, eventPlayedIds);
    });
    qs('#view-treasure-discard-btn', pileRow)?.addEventListener('click', async () => {
      const [cards, log] = await Promise.all([
        CastleAPI.getDiscard(currentGameId, 'treasures', activeFaction),
        CastleAPI.getLog(currentGameId),
      ]);
      const eventPlayedIds = new Set(
        log.filter(e => e.action_type === 'play_event' && e.turn_number === currentGame.current_turn && e.card_instance_id)
           .map(e => e.card_instance_id)
      );
      openPileModal('Treasure Discard', cards, _modActions, _playerRetrieve, eventPlayedIds);
    });
    qs('#view-hc-discard-btn', pileRow)?.addEventListener('click', async () => {
      const cards = await CastleAPI.getHCDiscard(currentGameId, activeFaction);
      // Mod: full move controls. Players: retrieve own HCs only (no deck return for HCs).
      const hcModActions = _isModerating ? [
        { label: '→ Deck',   state: 'in_deck' },
        { label: '→ Remove', state: 'removed' },
        ..._modFactions.map(f => ({ label: `→ ${f.toUpperCase()} hand`, state: 'in_hand', faction: f })),
      ] : [];
      const _hcPlayerRetrieve = (!isObserver && activeFaction && !_isModerating && game.game_type_code !== 'tm')
        ? [{ label: '→ My hand', type: 'retrieve' }]
        : [];
      openPileModal('HC Discard', cards, hcModActions, _hcPlayerRetrieve);
    });
    qs('#view-removed-btn', pileRow).addEventListener('click', async () => {
      const cards = await CastleAPI.getRemoved(currentGameId);
      openPileModal('Removed Cards', cards, _modActions, _playerRetrieve);
    });
    qs('#view-deck-btn', pileRow)?.addEventListener('click', async () => {
      const deckType = qs('#draw-deck-select')?.value || 'main';
      const cards = await CastleAPI.getDeckCards(currentGameId, deckType);
      const deckModActions = isMod4 ? [
        { label: '→ Discard', state: 'discarded' },
        { label: '→ Remove', state: 'removed' },
        ..._modFactions.map(f => ({ label: `→ ${f.toUpperCase()}`, state: 'in_hand', faction: f })),
      ] : [];
      openPileModal(`Deck — ${deckType} (${cards.length} cards)`, cards, deckModActions);
    });
    qs('#view-treasure-deck-btn', pileRow)?.addEventListener('click', async () => {
      const cards = await CastleAPI.getDeckCards(currentGameId, 'treasures');
      const deckModActions = isMod4 ? [
        { label: '→ Discard', state: 'discarded' },
        { label: '→ Remove', state: 'removed' },
        ..._modFactions.map(f => ({ label: `→ ${f.toUpperCase()}`, state: 'in_hand', faction: f })),
      ] : [];
      openPileModal(`Treasures Deck (${cards.length} cards)`, cards, deckModActions);
    });

    if (isMod4 && hasTreasures) {
      const reshuffleRow = el('div', 'flex gap-sm mt-sm flex-wrap');
      reshuffleRow.innerHTML = `
        <button class="btn-ghost btn-sm" id="reshuffle-main-btn">Reshuffle main deck</button>
        <button class="btn-ghost btn-sm" id="reshuffle-treasures-btn">Reshuffle treasures deck</button>`;
      deckDiv.appendChild(reshuffleRow);
      qs('#reshuffle-main-btn', reshuffleRow).addEventListener('click', async () => {
        if (!confirm('Reshuffle the main deck?')) return;
        try { await CastleAPI.reshuffleDeck(currentGameId, 'main'); qs('#reshuffle-main-btn', reshuffleRow).textContent = 'Reshuffled ✓'; }
        catch (err) { alert(err.message); }
      });
      qs('#reshuffle-treasures-btn', reshuffleRow).addEventListener('click', async () => {
        if (!confirm('Reshuffle the treasures deck?')) return;
        try { await CastleAPI.reshuffleDeck(currentGameId, 'treasures'); qs('#reshuffle-treasures-btn', reshuffleRow).textContent = 'Reshuffled ✓'; }
        catch (err) { alert(err.message); }
      });
    }

    // Games created on 12-13 November 2026 got an incomplete set-up (no
    // starting hands, VP or National Goals). The moderator can check and
    // complete it: first a report of what is missing, then, if confirmed, the fix.
    // The moderator only: a site admin has no moderator powers in a game.
    const _canRepair = isMod4;
    // Who saw each shown hand or card: the moderator only (a player sees
    // their own shows, under their hand).
    const _seesAllShows = isMod4;
    if (_seesAllShows) {
      const showRow = el('div', 'flex gap-sm mt-sm flex-wrap');
      showRow.innerHTML = `<button class="btn-ghost btn-sm" id="shown-cards-btn" title="Every hand or card shown privately in this game: who showed it, to whom, and which cards.">Shown cards</button>
        <button class="btn-ghost btn-sm" id="game-problems-btn" title="What went wrong in this game where nobody would see it: script errors, failed saves, out-of-date tabs, refused map saves.">Problems</button>`;
      deckDiv.appendChild(showRow);
      qs('#shown-cards-btn', showRow).addEventListener('click', openShownCardsModal);
      qs('#game-problems-btn', showRow).addEventListener('click', openGameProblemsModal);
    }
    // A full copy of the game's state, kept on the server: replays can start
    // from it (useful after a gap in the recorded history).
    if (_canRepair) {
      const snapRow = el('div', 'flex gap-sm mt-sm flex-wrap');
      snapRow.innerHTML = `<button class="btn-ghost btn-sm" id="take-snapshot-btn" title="Keep a full copy of the game's state as it is now, on the server. Nobody sees it; it lets the game be replayed from this point.">Take snapshot</button>`;
      deckDiv.appendChild(snapRow);
      qs('#take-snapshot-btn', snapRow).addEventListener('click', async () => {
        try {
          const r = await CastleAPI.takeSnapshot(currentGameId);
          qs('#take-snapshot-btn', snapRow).textContent = `Snapshot taken ✓ (after action ${r.command_seq})`;
        } catch (err) { alert(err.message); }
      });
    }
    // What the game waits on (a Plague loss, a broken siege's retreat,
    // Witchcraft...): when it is stuck, the moderator clears it. The server
    // keeps a snapshot first and the journal says what was cleared and why.
    if (_canRepair) {
      const pendRow = el('div', 'flex gap-sm mt-sm flex-wrap');
      pendRow.innerHTML = `<button class="btn-ghost btn-sm" id="mod-pending-btn" title="What the game is waiting on; clear it when it is stuck (a snapshot is kept first)">Waiting on…</button>`;
      deckDiv.appendChild(pendRow);
      qs('#mod-pending-btn', pendRow).addEventListener('click', async () => {
        try {
          const r = await CastleAPI.modPending(currentGameId);
          if (!r.pending.length) { alert('The game is waiting on nothing the moderator can clear.\n(A battle or siege sequence: "Close" in its panel. A card event: "Do it by hand".)'); return; }
          for (const p of r.pending) {
            if (!confirm(`${p.label}${p.items > 1 ? ` (${p.items})` : ''}.\n\nClear it? Nothing else is undone: the map, the cards and the dice stay as they are. A snapshot is kept first.`)) continue;
            const why = prompt('Why (for the journal)?', '') ?? '';
            await CastleAPI.modClearPending(currentGameId, p.key, why);
          }
          await loadGameDetail(currentGameId);
        } catch (err) { alert(err.message); }
      });
    }
    if (_canRepair && (game.current_turn || 1) === 1) {
      const repairRow = el('div', 'flex gap-sm mt-sm flex-wrap');
      repairRow.innerHTML = `<button class="btn-ghost btn-sm" id="repair-setup-btn" title="Check that this game got its whole set-up (starting hands, VP, National Goals...) and complete what is missing">Check the game set-up</button>`;
      deckDiv.appendChild(repairRow);
      qs('#repair-setup-btn', repairRow).addEventListener('click', async () => {
        try {
          const plan = await CastleAPI.repairSetup(currentGameId, false);
          const lines = [...plan.actions.map(a => '• ' + a), ...plan.notes.map(n => 'ℹ ' + n)].join('\n');
          if (!plan.actions.length) { alert(lines || 'The set-up is complete: nothing to repair.'); return; }
          if (!confirm('This game\'s set-up is incomplete. Complete it now?\n\n' + lines)) return;
          await CastleAPI.repairSetup(currentGameId, true);
          await loadGameDetail(currentGameId);
        } catch (err) { alert(err.message); }
      });
    }
  }

  // Actions: random discard + show hand
  if (activeFaction && activeFaction !== 'moderator') {
    const actDiv = el('div', 'panel mb');
    const isTM = game.game_type_code === 'tm';
    const isIEgame = game.game_type_code === 'ie';
    const isPIPgame = game.game_type_code === 'pip';
    const _iePlayer = game.players.find(p => p.faction === activeFaction);
    // Resource-deck actions differ by game: VQ has treasures; TM has naval + caravan;
    // IE has neither.
    const _resourceBtns = isTM
      ? `<button class="btn-ghost btn-sm" id="rand-discard-resource" title="Discard a random naval or caravan resource from your hand">Discard random resource</button>
         <button class="btn-ghost btn-sm" id="give-random-resource-btn" title="Give a random naval or caravan resource to another faction — mixed pool">Give random resource to…</button>`
      : isIEgame
        ? ''
        : `<button class="btn-ghost btn-sm" id="rand-discard-treasure">Discard random treasure</button>
           <button class="btn-ghost btn-sm" id="give-random-treasure-btn">Give random treasure to…</button>`;
    actDiv.innerHTML = `<div class="section-title">Actions</div>
      <div class="flex flex-wrap gap-sm">
        ${isTM ? '' : `<button class="btn-ghost btn-sm" id="rand-discard-main">Discard random card</button>`}
        ${isIEgame ? `<button class="btn-ghost btn-sm" id="rand-discard-nonmand" title="Discard a random card, keeping mandatory cards (and HCs)">Discard random (keep mandatory)</button>` : ''}
        ${isTM ? '' : `<button class="btn-ghost btn-sm" id="give-random-main-btn">Give random card to…</button>`}
        ${isTM ? '' : _resourceBtns}
        <button class="btn-ghost btn-sm" id="show-hand-btn">Show hand to…</button>
        ${isPIPgame ? `<button class="btn-ghost btn-sm" id="show-hand-public-btn" title="Reveal your whole hand to every power at once. The journal records every card revealed (code, name and CP).">Show hand publicly</button>` : ''}
        <!-- TM: no Draw a CP resource nor Draw naval to loot by hand: the server draws them (8.4, 18.8, events, ocean piracy) -->
      </div>
      ${isIEgame ? `<div class="flex items-center gap-sm" style="margin-top:.5rem">
        <span class="text-sm" title="CP you have spent on Industrialization this turn. In the end phase they are added to your Industrialization die roll; they go back to 0 at the end of the turn. This is not your Industrialization level.">Industrialization CP this turn: <strong id="ind-current">${(_iePlayer?.extra_state || {}).industrialization ?? 0}</strong></span>
        <input id="ind-delta" type="number" value="1" min="1" style="width:3.2rem;font-size:.78rem" title="CP of the card you played for Industrialization" />
        <button class="btn-ghost btn-sm" id="ind-add-btn" style="white-space:nowrap" title="Add these CP to this turn's Industrialization CP">+ Add</button>
        <button class="btn-ghost btn-sm" id="ind-remove-btn" style="white-space:nowrap" title="Take these CP off this turn's Industrialization CP (to correct a mistake)">− Remove</button>
      </div>
      <div class="flex items-center gap-sm" style="margin-top:.3rem">
        <label class="text-sm" title="12.13, 20.6: if your Industrialization roll fails, flip your chit to its auto side. In the next end phase you industrialize automatically if you play a card of any CP value into industrialization; then discard the chit (untick this).">
          <input type="checkbox" id="ind-auto" ${(_iePlayer?.extra_state || {}).auto_industrialization ? 'checked' : ''}> Auto industrialization chit (my last roll failed)</label>
        ${(_iePlayer?.extra_state || {}).auto_industrialization
          ? `<span class="text-xs text-muted">${((_iePlayer?.extra_state || {}).industrialization ?? 0) > 0 ? 'You industrialize automatically in this end phase, without a roll.' : 'Play a card of any CP into industrialization this turn and you industrialize automatically.'}</span>` : ''}
      </div>
      <div class="flex items-center gap-sm" style="margin-top:.3rem">
        ${(game.game_variables || {}).ie_industrialized_turn === (game.current_turn || 1)
          ? '<span class="text-sm text-muted">Industrialization (20.6) resolved this turn: see the journal.</span>'
          : '<button class="btn-ghost btn-sm" id="ind-step-btn" title="End Phase, step 6 (20.6): CASTLE rolls for every power that put CP into industrialization (die + CP, +1 for dominating Power Projection; 5+, 6+ for Russia and the Ottoman; the auto chit succeeds without a roll), raises the industry markers and places or removes the auto chits. Once per turn; if nobody presses it, it runs when the turn advances.">Run Industrialization (20.6) for everyone</button>'}
      </div>
      ${_ieEndPhaseRow(game, _iePlayer)}
      ${_ieAllianceRow(game, _iePlayer)}` : ''}
      ${isIEgame ? `<div class="flex items-center gap-sm" style="margin-top:.4rem">
        <span class="text-sm">Chain: <strong id="chain-current">${(_iePlayer?.extra_state || {}).chain_cp ?? 0} CP (${(_iePlayer?.extra_state || {}).chain_count ?? 0}/${2})</strong></span>
        <input id="chain-cp" type="number" value="1" min="1" style="width:3.2rem;font-size:.78rem" title="CP of the card you are chaining" />
        <button class="btn-ghost btn-sm" id="chain-add-btn" title="Chain a card (play it now, spend its CP later with a final card) — max 2">Chain a card</button>
        <button class="btn-ghost btn-sm" id="chain-clear-btn" title="Spend / clear your chain (use it together with the card you are playing)">Use / clear chain</button>
      </div>` : ''}
      <p class="error-msg" id="action-panel-error"></p>`;
    sec.appendChild(actDiv);

    qs('#chain-add-btn', actDiv)?.addEventListener('click', async () => {
      const cp = parseInt(qs('#chain-cp', actDiv).value, 10);
      if (!Number.isFinite(cp) || cp <= 0) { qs('#action-panel-error', actDiv).textContent = 'Enter the CP of the card to chain.'; return; }
      try {
        await CastleAPI.ieChainAdd(currentGameId, cp, activeFaction);
        await loadGameDetail(currentGameId);
      } catch (err) { qs('#action-panel-error', actDiv).textContent = err.message; }
    });
    qs('#chain-clear-btn', actDiv)?.addEventListener('click', async () => {
      try {
        await CastleAPI.ieChainClear(currentGameId, activeFaction);
        await loadGameDetail(currentGameId);
      } catch (err) { qs('#action-panel-error', actDiv).textContent = err.message; }
    });

    const _indChange = async (sign) => {
      const cp = Math.abs(parseInt(qs('#ind-delta', actDiv).value, 10));
      if (!Number.isFinite(cp) || cp === 0) { qs('#action-panel-error', actDiv).textContent = 'Enter the CP.'; return; }
      try {
        await CastleAPI.ieIndustrialization(currentGameId, sign * cp, activeFaction);
        await loadGameDetail(currentGameId);
      } catch (err) { qs('#action-panel-error', actDiv).textContent = err.message; }
    };
    qs('#ind-add-btn', actDiv)?.addEventListener('click', () => _indChange(1));
    qs('#ind-step-btn', actDiv)?.addEventListener('click', async (ev) => {
      if (!confirm('End Phase, step 6: run the Industrialization rolls for every power now? It is done once per turn.')) return;
      const btn = ev.currentTarget;      // null after an await
      btn.disabled = true;
      try { await CastleAPI.ieIndustrialize(currentGameId); await loadGameDetail(currentGameId); }
      catch (err) { qs('#action-panel-error', actDiv).textContent = err.message; btn.disabled = false; }
    });
    qs('#mil-choice', actDiv)?.addEventListener('change', async (ev) => {
      const v = ev.target.value;
      const [kind, space] = v ? v.split(':') : [null, null];
      try { await CastleAPI.ieMilitarism(currentGameId, kind, space || null, activeFaction); await loadGameDetail(currentGameId); }
      catch (err) { qs('#action-panel-error', actDiv).textContent = err.message; }
    });
    qs('#end-steps-btn', actDiv)?.addEventListener('click', async (ev) => {
      if (!confirm('End Phase: degrade the forts (20.2, keeping those maintained by Militarism), set every manpower marker (20.5), progress the truces (20.7) and the WoIs (20.8) and lower World Tension (20.10) now, for everyone? It is done once per turn: choose your Militarism first.')) return;
      const btn = ev.currentTarget;      // null after an await
      btn.disabled = true;
      try { await CastleAPI.ieEndPhaseSteps(currentGameId); await loadGameDetail(currentGameId); }
      catch (err) { qs('#action-panel-error', actDiv).textContent = err.message; btn.disabled = false; }
    });
    qs('#ally-btn', actDiv)?.addEventListener('click', async (ev) => {
      const reason = qs('#ally-reason', actDiv).value;
      const label = qs('#ally-reason', actDiv).selectedOptions[0].textContent;
      if (!confirm(`Alliance Resolution (8.6) for ${label} now? CASTLE rolls for every power, from the most MPIT influence down, moves the alliance markers and resets the MPIT. A power whose result is tied waits for its player.`)) return;
      const btn = ev.currentTarget;      // null after an await
      btn.disabled = true;
      try { await CastleAPI.ieAllianceResolution(currentGameId, reason); await loadGameDetail(currentGameId); }
      catch (err) { qs('#action-panel-error', actDiv).textContent = err.message; btn.disabled = false; }
    });
    actDiv.querySelectorAll('[data-ally-kind]').forEach(b => b.addEventListener('click', async () => {
      try { await CastleAPI.ieAllianceChoice(currentGameId, b.dataset.allyKind, activeFaction); await loadGameDetail(currentGameId); }
      catch (err) { qs('#action-panel-error', actDiv).textContent = err.message; }
    }));
    qs('#ind-auto', actDiv)?.addEventListener('change', async (ev) => {
      try {
        await CastleAPI.ieAutoIndustrialization(currentGameId, ev.target.checked, activeFaction);
        await loadGameDetail(currentGameId);
      } catch (err) { ev.target.checked = !ev.target.checked; qs('#action-panel-error', actDiv).textContent = err.message; }
    });
    qs('#ind-remove-btn', actDiv)?.addEventListener('click', () => _indChange(-1));

    qs('#rand-discard-main', actDiv)?.addEventListener('click', async () => {
      if (!confirm('Discard a random card (non-HC) from your main hand?')) return;
      try {
        const r = await runRiskyAction(`rand-discard:main:${activeFaction}`,
          () => CastleAPI.randomDiscard(currentGameId, 'main', activeFaction),
          { label: 'discard random card' });
        if (r.skipped) return;
        await refreshHand();
        const log = await CastleAPI.getLog(currentGameId);
        renderLog(log);
      } catch (err) { qs('#action-panel-error', actDiv).textContent = err.message; }
    });
    qs('#rand-discard-nonmand', actDiv)?.addEventListener('click', async () => {
      if (!confirm('Discard a random card, keeping any mandatory cards and HCs?')) return;
      try {
        const r = await runRiskyAction(`rand-discard:main-nonmand:${activeFaction}`,
          () => CastleAPI.randomDiscard(currentGameId, 'main', activeFaction, true),
          { label: 'discard random (keep mandatory)' });
        if (r.skipped) return;
        await refreshHand();
        const log = await CastleAPI.getLog(currentGameId);
        renderLog(log);
      } catch (err) { qs('#action-panel-error', actDiv).textContent = err.message; }
    });
    qs('#rand-discard-treasure', actDiv)?.addEventListener('click', async () => {
      if (!confirm('Discard a random treasure from your hand?')) return;
      try {
        const r = await runRiskyAction(`rand-discard:treasures:${activeFaction}`,
          () => CastleAPI.randomDiscard(currentGameId, 'treasures', activeFaction),
          { label: 'discard random treasure' });
        if (r.skipped) return;
        await refreshHand();
        const log = await CastleAPI.getLog(currentGameId);
        renderLog(log);
      } catch (err) { qs('#action-panel-error', actDiv).textContent = err.message; }
    });
    qs('#rand-discard-resource', actDiv)?.addEventListener('click', async () => {
      if (!confirm('Discard a random resource (naval or caravan) from your hand?')) return;
      try {
        const r = await runRiskyAction(`rand-discard:resources:${activeFaction}`,
          () => CastleAPI.randomDiscard(currentGameId, 'resources', activeFaction),
          { label: 'discard random resource' });
        if (r.skipped) return;
        await refreshHand();
        const log = await CastleAPI.getLog(currentGameId);
        renderLog(log);
      } catch (err) { qs('#action-panel-error', actDiv).textContent = err.message; }
    });
    qs('#draw-cp-resource-btn', actDiv)?.addEventListener('click', async () => {
      if (!confirm('Draw naval resources until one with CP > 0? (0-CP cards will be revealed and returned to deck)')) return;
      try {
        const rr = await runRiskyAction(`draw-cp-resource:${activeFaction}`,
          () => CastleAPI.tmDrawCpResource(currentGameId, activeFaction),
          { label: 'draw a CP resource' });
        if (rr.skipped) return;
        const res = rr.result;
        await refreshHand();
        const log = await CastleAPI.getLog(currentGameId);
        renderLog(log);
        if (res.ok) alert(`Drew: ${res.card_name}${res.skipped?.length ? `\nSkipped ${res.skipped.length} card(s) with 0 CP` : ''}`);
        else alert('No CP resource found in the naval deck.');
      } catch (err) { qs('#action-panel-error', actDiv).textContent = err.message; }
    });
    qs('#draw-naval-to-loot-btn', actDiv)?.addEventListener('click', async () => {
      // If the faction has more than one nao, ask which one to stash into.
      // Otherwise skip straight to a plain confirm.
      const nContainers = _maxLootContainers(game, activeFaction);
      let container = null;
      if (nContainers > 1) {
        container = await promptLootContainer(game, activeFaction, { title: 'Draw naval to which nao?' });
        if (container == null) return; // user cancelled
      } else {
        if (!confirm('Draw a random naval resource and stash it in your loot? The card identity stays hidden from other players.')) return;
      }
      try {
        const rr = await runRiskyAction(`draw-naval-to-loot:${activeFaction}:${container ?? ''}`,
          () => CastleAPI.tmDrawNavalToLoot(currentGameId, activeFaction, container),
          { label: 'draw naval to loot' });
        if (rr.skipped) return;
        const res = rr.result;
        const log = await CastleAPI.getLog(currentGameId);
        renderLog(log);
        if (res.ok) alert(`Drew (into your nao): ${res.card_name}`);
        else alert('No naval resources left in the deck.');
      } catch (err) { qs('#action-panel-error', actDiv).textContent = err.message; }
    });
    const _giveRandomFactions = game.players
      .filter(p => p.faction && p.faction !== activeFaction && p.faction !== 'moderator')
      .map(p => p.faction);
    qs('#give-random-main-btn', actDiv)?.addEventListener('click', async () => {
      const target = await pickFactionModal('Give random card to…', _giveRandomFactions, game);
      if (!target) return;
      try {
        const r = await runRiskyAction(`give-random:main:${target}:${activeFaction}`,
          () => CastleAPI.giveCard(currentGameId, target, null, true, activeFaction, null),
          { label: `give random card to ${target}` });
        if (r.skipped) return;
        await refreshHand();
        const log = await CastleAPI.getLog(currentGameId);
        renderLog(log);
      } catch (err) { qs('#action-panel-error', actDiv).textContent = err.message; }
    });
    qs('#give-random-treasure-btn', actDiv)?.addEventListener('click', async () => {
      const target = await pickFactionModal('Give random treasure to…', _giveRandomFactions, game);
      if (!target) return;
      try {
        const r = await runRiskyAction(`give-random:treasures:${target}:${activeFaction}`,
          () => CastleAPI.giveCard(currentGameId, target, null, true, activeFaction, 'treasures'),
          { label: `give random treasure to ${target}` });
        if (r.skipped) return;
        await refreshHand();
        const log = await CastleAPI.getLog(currentGameId);
        renderLog(log);
      } catch (err) { qs('#action-panel-error', actDiv).textContent = err.message; }
    });
    qs('#give-random-resource-btn', actDiv)?.addEventListener('click', async () => {
      const target = await pickFactionModal('Give random resource to…', _giveRandomFactions, game);
      if (!target) return;
      try {
        const r = await runRiskyAction(`give-random:resources:${target}:${activeFaction}`,
          () => CastleAPI.giveCard(currentGameId, target, null, true, activeFaction, 'resources'),
          { label: `give random resource to ${target}` });
        if (r.skipped) return;
        await refreshHand();
        const log = await CastleAPI.getLog(currentGameId);
        renderLog(log);
      } catch (err) { qs('#action-panel-error', actDiv).textContent = err.message; }
    });
    qs('#show-hand-btn', actDiv).addEventListener('click', async () => {
      const factions = game.players
        .filter(p => p.faction && p.faction !== activeFaction)
        .map(p => p.faction);
      const target = await pickFactionModal('Show hand to…', factions, game);
      if (!target) return;
      try {
        await CastleAPI.showHand(currentGameId, target, activeFaction);
        qs('#action-panel-error', actDiv).textContent = `Hand shown to ${target} ✓`;
      } catch (err) { qs('#action-panel-error', actDiv).textContent = err.message; }
    });
    qs('#show-hand-public-btn', actDiv)?.addEventListener('click', async () => {
      if (!confirm('Reveal your WHOLE hand to every power at once?\n\nEveryone sees it as a reveal and the journal lists every card (code, name and CP). This cannot be undone.')) return;
      try {
        const r = await CastleAPI.showHandPublic(currentGameId, activeFaction);
        qs('#action-panel-error', actDiv).textContent = `Hand revealed publicly — ${r.count} card(s) ✓`;
        const log = await CastleAPI.getLog(currentGameId);
        renderLog(log);
      } catch (err) { qs('#action-panel-error', actDiv).textContent = err.message; }
    });
  }

  // Spain board treasures (VQ only)
  // Count visible to all; card list visible to Spain + moderator only; max 5
  const isSpain    = activeFaction === 'spain';
  const isMod3     = activeFaction === 'moderator';
  const spainInGame = game.players.some(p => p.faction === 'spain');
  if (game.game_type_code === 'vq' && spainInGame && !isObserver) {
    const spainBoardCount = deckState.find(d => d.deck_type === 'treasures')?.on_board ?? 0;
    const canSeeSpainCards = isSpain || isMod3;
    const boardDiv = el('div', 'panel mb');
    const protectedIds = new Set(game.game_variables?.spain_protected_treasure_ids ?? []);
    boardDiv.innerHTML = `<div class="section-title">Spain Board Treasures</div>
      <p class="text-muted text-sm" style="margin-bottom:.5rem">Treasures on board: <strong>${spainBoardCount}</strong></p>
      ${canSeeSpainCards ? `<div id="board-treasure-list"><p class="text-muted text-sm">Loading…</p></div>` : ''}
      ${isSpain ? (() => {
        const otherFactions = game.players
          .filter(p => p.faction && !['spain','moderator'].includes(p.faction) && p.status === 'confirmed')
          .map(p => p.faction);
        const distBtns = otherFactions.length
          ? otherFactions.map(f => `<button class="btn-ghost btn-sm spain-dist-btn" data-faction="${esc(f)}">→ ${esc(f.toUpperCase())} loot</button>`).join('')
          : '';
        return `<div class="flex gap-sm flex-wrap" style="margin-top:.5rem">
          <button class="btn-ghost btn-sm" id="spain-take-random-btn">→ random to hand</button>
          ${distBtns}
        </div>`;
      })() : ''}
      ${(isSpain || isMod3) ? `<button class="btn-ghost btn-sm" id="add-board-treasure-btn" style="margin-top:.5rem">Fill (+ 1 from deck)</button>` : ''}
      <p class="error-msg" id="board-error"></p>`;
    sec.appendChild(boardDiv);

    const reloadSpainBoard = async () => {
      const [game2, ds, log] = await Promise.all([
        CastleAPI.getGame(currentGameId).catch(() => currentGame),
        CastleAPI.getDeckState(currentGameId).catch(() => deckState),
        CastleAPI.getLog(currentGameId).catch(() => null),
      ]);
      currentGame = game2;
      renderInfoPanel(currentGame, ds);
      if (log) renderLog(log);
    };

    if (canSeeSpainCards) {
      (async () => {
        try {
          const treasures = await CastleAPI.getBoardTreasures(currentGameId);
          const listEl = qs('#board-treasure-list', boardDiv);
          listEl.innerHTML = '';
          if (!treasures.length) {
            listEl.innerHTML = '<p class="text-muted text-sm">No board treasures.</p>';
          } else {
            for (const inst of treasures) {
              const c = inst.card;
              const isProtected = protectedIds.has(inst.id);
              const row = el('div', 'pile-card');
              row.style.cssText = 'display:flex;justify-content:space-between;align-items:center;gap:.5rem;flex-wrap:wrap';
              row.innerHTML = `<div style="flex:1">
                <div class="pile-card-name">
                  ${isProtected ? `<span title="Protected" style="color:var(--accent)">🛡</span> ` : ''}
                  ${esc(c.name)}${_autoBadge(c)} <span class="text-muted text-xs">${c.ops_value}ops</span>
                  <span class="text-muted text-xs" style="font-family:monospace">${esc(c.card_natural_id)}</span>
                </div>
                ${c.description ? `<div class="pile-card-desc text-xs">${esc(c.description)}</div>` : ''}
              </div>
              <div class="flex gap-sm" style="flex-shrink:0">
                ${isSpain ? `<button class="btn-secondary btn-sm take-board-btn" data-id="${inst.id}">Take to hand</button>` : ''}
                ${isSpain && !isProtected ? `<button class="btn-ghost btn-sm protect-btn" data-id="${inst.id}" title="Protect from distribute">🛡</button>` : ''}
                ${isSpain && isProtected  ? `<button class="btn-ghost btn-sm unprotect-btn" data-id="${inst.id}" title="Remove protection">✕🛡</button>` : ''}
                ${isMod3 ? `<button class="btn-ghost btn-sm spain-discard-btn" data-id="${inst.id}">Discard</button>` : ''}
              </div>`;
              listEl.appendChild(row);
            }
            if (isSpain) {
              listEl.querySelectorAll('.take-board-btn').forEach(btn => {
                btn.addEventListener('click', async () => {
                  try {
                    await CastleAPI.takeTreasureToHand(currentGameId, +btn.dataset.id, activeFaction);
                    await refreshHand();
                    await reloadSpainBoard();
                  } catch (err) { qs('#board-error', boardDiv).textContent = err.message; }
                });
              });
              listEl.querySelectorAll('.protect-btn').forEach(btn => {
                btn.addEventListener('click', async () => {
                  try { await CastleAPI.protectSpainTreasure(currentGameId, +btn.dataset.id); await reloadSpainBoard(); }
                  catch (err) { qs('#board-error', boardDiv).textContent = err.message; }
                });
              });
              listEl.querySelectorAll('.unprotect-btn').forEach(btn => {
                btn.addEventListener('click', async () => {
                  try { await CastleAPI.unprotectSpainTreasure(currentGameId, +btn.dataset.id); await reloadSpainBoard(); }
                  catch (err) { qs('#board-error', boardDiv).textContent = err.message; }
                });
              });
            }
            if (isMod3) {
              listEl.querySelectorAll('.spain-discard-btn').forEach(btn => {
                btn.addEventListener('click', async () => {
                  if (!confirm('Discard this treasure from Spain board?')) return;
                  try { await CastleAPI.moveCard(currentGameId, +btn.dataset.id, 'discarded'); await reloadSpainBoard(); }
                  catch (err) { qs('#board-error', boardDiv).textContent = err.message; }
                });
              });
            }
          }
        } catch (err) { qs('#board-treasure-list', boardDiv).innerHTML = `<p class="text-muted text-sm">${esc(err.message)}</p>`; }
      })();
    }

    boardDiv.querySelectorAll('.spain-dist-btn').forEach(btn => {
      btn.addEventListener('click', async () => {
        const faction = btn.dataset.faction;
        const container = await promptLootContainer(game, faction, {
          title: `Distribute to ${faction.toUpperCase()}`,
        });
        if (container == null) return;
        try { await CastleAPI.distributeSpainBoard(currentGameId, faction, container); await reloadSpainBoard(); }
        catch (err) { qs('#board-error', boardDiv).textContent = err.message; }
      });
    });

    qs('#spain-take-random-btn', boardDiv)?.addEventListener('click', async () => {
      if (!confirm('Move 1 random unprotected treasure from the board to your hand?')) return;
      try {
        await CastleAPI.takeRandomFromSpainBoard(currentGameId);
        await refreshHand();
        await reloadSpainBoard();
      } catch (err) { qs('#board-error', boardDiv).textContent = err.message; }
    });

    qs('#add-board-treasure-btn', boardDiv)?.addEventListener('click', async () => {
      try { await CastleAPI.addTreasureToBoard(currentGameId); await reloadSpainBoard(); }
      catch (err) { qs('#board-error', boardDiv).textContent = err.message; }
    });
  }

  // Portuguese board treasures (VQ only)
  if (game.game_type_code === 'vq' && !isObserver) {
    const ptCount = deckState.find(d => d.deck_type === 'treasures')?.on_board_pt ?? 0;
    // Steal-to-hand: Spain, England, France. Steal-to-loot: Ottoman, France, HRE, Protestant
    const canStealToHand = ['spain', 'england', 'france'].includes(activeFaction);
    const canStealToLoot = ['ottoman', 'england', 'france', 'hre', 'protestant'].includes(activeFaction);
    const ptDiv = el('div', 'panel mb');
    ptDiv.innerHTML = `<div class="section-title">Portuguese Board Treasures</div>
      <p class="text-muted text-sm" style="margin-bottom:.5rem">Treasures on board: <strong>${ptCount}</strong></p>
      ${isMod3 ? `<div id="pt-card-list"><p class="text-muted text-sm">Loading…</p></div>` : ''}
      <div class="flex gap-sm flex-wrap" style="margin-top:.5rem">
        ${canStealToHand ? `<button class="btn-ghost btn-sm" id="pt-steal-hand-btn">Steal → hand</button>` : ''}
        ${canStealToLoot ? `<button class="btn-ghost btn-sm" id="pt-steal-loot-btn">Steal → loot</button>` : ''}
        <button class="btn-ghost btn-sm" id="pt-discard-btn">Discard ALL Portuguese treasures</button>
        ${isMod3 ? `<button class="btn-ghost btn-sm" id="pt-fill-btn">Refill Portuguese treasures</button>` : ''}
      </div>
      <p class="error-msg" id="pt-error"></p>`;
    sec.appendChild(ptDiv);

    const ptErr = qs('#pt-error', ptDiv);
    const reloadPt = async () => {
      const [game2, ds, log] = await Promise.all([
        CastleAPI.getGame(currentGameId).catch(() => currentGame),
        CastleAPI.getDeckState(currentGameId).catch(() => deckState),
        CastleAPI.getLog(currentGameId).catch(() => null),
      ]);
      currentGame = game2;
      renderInfoPanel(currentGame, ds);
      if (log) renderLog(log);
    };

    if (isMod3) {
      (async () => {
        try {
          const cards = await CastleAPI.getPortugueseBoardTreasures(currentGameId);
          const listEl = qs('#pt-card-list', ptDiv);
          listEl.innerHTML = '';
          if (!cards.length) { listEl.innerHTML = '<p class="text-muted text-sm">Empty.</p>'; }
          else {
            for (const inst of cards) {
              const c = inst.card;
              const row = el('div', 'pile-card');
              row.innerHTML = `<div class="pile-card-name">${esc(c.name)}${_pipAlignFor(c)} <span class="text-muted text-xs">${c.ops_value}ops</span> <span class="text-muted text-xs" style="font-family:monospace">${esc(c.card_natural_id)}</span></div>
                ${c.description ? `<div class="pile-card-desc text-xs">${esc(c.description)}</div>` : ''}`;
              listEl.appendChild(row);
            }
          }
        } catch (err) { qs('#pt-card-list', ptDiv).innerHTML = `<p class="text-muted text-sm">${esc(err.message)}</p>`; }
      })();
    }

    qs('#pt-steal-hand-btn', ptDiv)?.addEventListener('click', async () => {
      if (!confirm('Steal 1 random treasure from Portuguese board to your hand?')) return;
      try { await CastleAPI.stealFromPortugueseBoardToHand(currentGameId, activeFaction); await reloadPt(); }
      catch (err) { ptErr.textContent = err.message; }
    });
    qs('#pt-steal-loot-btn', ptDiv)?.addEventListener('click', async () => {
      const container = await promptLootContainer(game, activeFaction, { title: 'Steal to loot' });
      if (container == null) return;
      try { await CastleAPI.stealFromPortugueseBoardToLoot(currentGameId, activeFaction, container); await reloadPt(); }
      catch (err) { ptErr.textContent = err.message; }
    });
    qs('#pt-discard-btn', ptDiv)?.addEventListener('click', async () => {
      if (!confirm('Discard ALL treasures from the Portuguese board?')) return;
      try { await CastleAPI.discardFromPortugueseBoard(currentGameId, activeFaction); await reloadPt(); }
      catch (err) { ptErr.textContent = err.message; }
    });
    qs('#pt-fill-btn', ptDiv)?.addEventListener('click', async () => {
      if (!confirm('Refill Portuguese board up to 3 treasures from the deck?')) return;
      try { await CastleAPI.fillPortugueseBoard(currentGameId, activeFaction); await reloadPt(); }
      catch (err) { ptErr.textContent = err.message; }
    });
  }

  // Stored loot boxes (VQ: Ottoman, England, France, HRE, Protestant; TM: all 4)
  const _LOOT_FACTIONS = _lootFactionsFor(game);
  const myLootFaction = _LOOT_FACTIONS.includes(activeFaction) ? activeFaction : null;
  if (_LOOT_FACTIONS.length > 0 && !isObserver) {
    const reloadLoot = async () => {
      const [game2, ds, log] = await Promise.all([
        CastleAPI.getGame(currentGameId).catch(() => currentGame),
        CastleAPI.getDeckState(currentGameId).catch(() => deckState),
        CastleAPI.getLog(currentGameId).catch(() => null),
      ]);
      currentGame = game2;
      renderInfoPanel(currentGame, ds);
      if (log) renderLog(log);
    };

    // TM: a Nao's loot is drawn on the Nao on the map and travels with it (the
    // moderator, 17 Dec 2026); the moderator's list below goes too (18 Dec 2026)
    const tmLoot = game.game_type_code === 'tm';
    // Loot counts summary — visible to all players
    const lootSummaryDiv = el('div', 'panel mb');
    lootSummaryDiv.hidden = tmLoot;
    lootSummaryDiv.innerHTML = `<div class="section-title">Stored Loot</div>
      <div id="loot-counts-summary" class="text-muted text-sm">Loading…</div>`;
    sec.appendChild(lootSummaryDiv);
    (async () => {
      try {
        const counts = await CastleAPI.getStoredLootCounts(currentGameId);
        const summaryEl = qs('#loot-counts-summary', lootSummaryDiv);
        const parts = _LOOT_FACTIONS
          .filter(f => game.players.some(p => p.faction === f))
          .map(f => `<span style="text-transform:uppercase;font-size:.72rem;font-weight:600">${f}</span>: ${counts[f] ?? 0}`);
        summaryEl.innerHTML = parts.join(' &nbsp;·&nbsp; ') || 'No factions with loot';
      } catch (_) {}
    })();

    // Own loot panel — only for loot factions
    if (myLootFaction && !tmLoot) {
      const myLootDiv = el('div', 'panel mb');
      const totalCtns = _maxLootContainers(game, myLootFaction);
      const captainsUI = (game.game_type_code === 'vq' && totalCtns >= 1)
        ? `<button id="my-loot-rename-btn" class="btn-ghost btn-sm" style="float:right">Rename captains…</button>`
        : '';
      myLootDiv.innerHTML = `<div class="section-title">${captainsUI}My Stored Loot</div>
        <div id="my-loot-rename" hidden></div>
        <div id="my-loot-list"><p class="text-muted text-sm">Loading…</p></div>
        <p class="error-msg" id="my-loot-error"></p>`;
      sec.appendChild(myLootDiv);
      const lootErr = qs('#my-loot-error', myLootDiv);

      // Captain renamer (VQ only) — opens an inline form to pick captain names
      const renameBtn = qs('#my-loot-rename-btn', myLootDiv);
      const renamePanel = qs('#my-loot-rename', myLootDiv);
      if (renameBtn) {
        const turn = currentGame?.current_turn || 1;
        const available = _vqAvailableCaptains(myLootFaction, turn);
        const catalog = _vqCaptainCatalog(myLootFaction);
        const futureCaptains = catalog.filter(c => c.turn > turn);
        renameBtn.addEventListener('click', () => {
          if (!renamePanel.hidden) { renamePanel.hidden = true; return; }
          const current = _lootContainerNames(currentGame, myLootFaction);
          const rows = Array.from({ length: totalCtns }, (_, i) => {
            const cur = current[i];
            const opts = ['<option value="">— (Loot #' + (i + 1) + ')</option>']
              .concat(available.map(c => `<option value="${esc(c)}" ${cur === c ? 'selected' : ''}>${esc(c)}</option>`))
              .join('');
            return `<div style="display:flex;align-items:center;gap:.4rem;margin:.2rem 0">
              <span class="text-xs text-muted" style="min-width:1.5rem">#${i + 1}</span>
              <select class="my-loot-cap" data-i="${i}" style="flex:1;font-size:.85rem;padding:.25rem">${opts}</select>
            </div>`;
          }).join('');
          const futureHint = futureCaptains.length
            ? `<p class="text-muted text-xs" style="margin:.4rem 0 0">Future captains (unlock by turn): ${
                futureCaptains.map(c => `${esc(c.name)} (T${c.turn})`).join(', ')
              }</p>`
            : '';
          renamePanel.innerHTML = `<div style="margin:.4rem 0 .6rem;padding:.4rem;border:1px solid var(--border);border-radius:6px">
            ${rows}
            ${futureHint}
            <div style="display:flex;justify-content:flex-end;gap:.4rem;margin-top:.4rem">
              <button id="my-loot-rename-cancel" class="btn-secondary btn-sm">Cancel</button>
              <button id="my-loot-rename-save"   class="btn-primary btn-sm">Save</button>
            </div>
            <p class="error-msg" id="my-loot-rename-err" style="margin:.3rem 0 0"></p>
          </div>`;
          renamePanel.hidden = false;
          qs('#my-loot-rename-cancel', renamePanel).addEventListener('click', () => { renamePanel.hidden = true; });
          qs('#my-loot-rename-save', renamePanel).addEventListener('click', async () => {
            const sels = renamePanel.querySelectorAll('select.my-loot-cap');
            const names = Array.from(sels).map(s => s.value || null);
            const nonEmpty = names.filter(s => s);
            if (new Set(nonEmpty).size !== nonEmpty.length) {
              qs('#my-loot-rename-err', renamePanel).textContent = 'Each captain can only command one loot box.';
              return;
            }
            try {
              await CastleAPI.setLootCaptains(currentGameId, names, activeFaction);
              renamePanel.hidden = true;
              await reloadLoot();
            } catch (e) {
              qs('#my-loot-rename-err', renamePanel).textContent = e.message;
            }
          });
        });
      }

      (async () => {
        try {
          const cards = await CastleAPI.getStoredLoot(currentGameId, activeFaction);
          const listEl = qs('#my-loot-list', myLootDiv);
          listEl.innerHTML = '';
          if (totalCtns <= 0) { listEl.innerHTML = '<p class="text-muted text-sm">Empty.</p>'; return; }
          const captainNames = _lootContainerNames(currentGame, myLootFaction);
          // Group by container (treat NULL as 1 for legacy rows).
          const buckets = Array.from({ length: totalCtns }, () => []);
          for (const inst of cards) {
            const idx = Math.max(1, Math.min(totalCtns, inst.loot_container || 1)) - 1;
            buckets[idx].push(inst);
          }
          for (let i = 0; i < totalCtns; i++) {
            const block = el('div');
            block.style.cssText = 'margin-bottom:.5rem;padding:.4rem .5rem;border:1px solid var(--border);border-radius:6px';
            const hdr = el('div', 'text-xs text-muted');
            hdr.style.cssText = 'font-weight:700;margin-bottom:.3rem';
            const slotLabel = captainNames[i] || `Loot #${i + 1}`;
            hdr.textContent = totalCtns > 1 ? `${slotLabel} (${buckets[i].length})` : `Loot (${buckets[i].length})`;
            block.appendChild(hdr);
            if (!buckets[i].length) {
              const empty = el('p', 'text-muted text-xs');
              empty.textContent = 'Empty.';
              block.appendChild(empty);
            } else {
              for (const inst of buckets[i]) {
                const c = inst.card;
                const row = el('div', 'pile-card');
                row.style.cssText = 'display:flex;justify-content:space-between;align-items:center;gap:.5rem;flex-wrap:wrap';
                row.innerHTML = `<div style="flex:1">
                  <div class="pile-card-name">${esc(c.name)}${_pipAlignFor(c)} <span class="text-muted text-xs">${c.ops_value}ops</span> <span class="text-muted text-xs" style="font-family:monospace">${esc(c.card_natural_id)}</span></div>
                  ${c.description ? `<div class="pile-card-desc text-xs">${esc(c.description)}</div>` : ''}
                </div>
                <div class="flex gap-sm" style="flex-shrink:0" ${currentGame?.game_type_code === 'tm' && !(currentGame.players || []).some(p => p.user_id === currentUser?.id && p.faction === 'moderator') ? 'hidden title="In Tanto Monta CASTLE moves the loot by the rules (18.8)"' : ''}>
                  <button class="btn-secondary btn-sm loot-hand-btn" data-id="${inst.id}">→ Hand</button>
                  <button class="btn-ghost btn-sm loot-move-btn" data-id="${inst.id}" title="Send this loot card to another faction's nao (e.g. after their card lets them steal one of yours)">→ Other loot…</button>
                  <button class="btn-ghost btn-sm loot-discard-btn" data-id="${inst.id}">Discard</button>
                </div>`;
                block.appendChild(row);
              }
            }
            listEl.appendChild(block);
          }
          listEl.querySelectorAll('.loot-hand-btn').forEach(btn => {
            btn.addEventListener('click', async () => {
              try { await CastleAPI.takeLootToHand(currentGameId, +btn.dataset.id, activeFaction); await reloadLoot(); }
              catch (err) { lootErr.textContent = err.message; }
            });
          });
          listEl.querySelectorAll('.loot-move-btn').forEach(btn => {
            btn.addEventListener('click', async () => {
              const target = await pickLootTargetModal(currentGame, activeFaction, {
                title: 'Move this loot to which nao?',
              });
              if (!target) return;
              try {
                await CastleAPI.moveLootToFaction(
                  currentGameId, +btn.dataset.id,
                  target.faction, target.container, activeFaction,
                );
                await reloadLoot();
              } catch (err) { lootErr.textContent = err.message; }
            });
          });
          listEl.querySelectorAll('.loot-discard-btn').forEach(btn => {
            btn.addEventListener('click', async () => {
              if (!confirm('Discard this card from your loot?')) return;
              try { await CastleAPI.discardFromLoot(currentGameId, +btn.dataset.id, activeFaction); await reloadLoot(); }
              catch (err) { lootErr.textContent = err.message; }
            });
          });
        } catch (err) { qs('#my-loot-list', myLootDiv).innerHTML = `<p class="text-muted text-sm">${esc(err.message)}</p>`; }
      })();
    }

    // Moderator: loot per faction (not in TM: the loot rides on the Naos, on the map;
    // the moderator, 18 Dec 2026)
    if (isMod3 && !tmLoot) {
      const modLootDiv = el('div', 'panel mb');
      modLootDiv.innerHTML = `<div class="section-title">All Stored Loot (Mod)</div>
        <div id="mod-loot-list"><p class="text-muted text-sm">Loading…</p></div>`;
      sec.appendChild(modLootDiv);
      (async () => {
        try {
          const cards = await CastleAPI.getStoredLoot(currentGameId);
          const listEl = qs('#mod-loot-list', modLootDiv);
          listEl.innerHTML = '';
          if (!cards.length) { listEl.innerHTML = '<p class="text-muted text-sm">Empty.</p>'; return; }
          // Group by faction → container
          const byFaction = {};
          for (const inst of cards) {
            const p = game.players.find(pl => pl.id === inst.held_by_player_id);
            const f = p?.faction ?? 'unknown';
            if (!byFaction[f]) byFaction[f] = [];
            byFaction[f].push(inst);
          }
          for (const [faction, fCards] of Object.entries(byFaction)) {
            const hdr = el('div', 'text-xs text-muted');
            hdr.style.cssText = 'text-transform:uppercase;font-weight:700;margin:.5rem 0 .2rem';
            hdr.textContent = faction;
            listEl.appendChild(hdr);
            const totalCtns = _maxLootContainers(game, faction) || 1;
            const captainNames = _lootContainerNames(game, faction);
            const buckets = Array.from({ length: totalCtns }, () => []);
            for (const inst of fCards) {
              const idx = Math.max(1, Math.min(totalCtns, inst.loot_container || 1)) - 1;
              buckets[idx].push(inst);
            }
            for (let i = 0; i < totalCtns; i++) {
              if (totalCtns > 1) {
                const subHdr = el('div', 'text-xs text-muted');
                subHdr.style.cssText = 'margin:.25rem 0 .15rem .25rem;font-weight:600';
                const slotLabel = captainNames[i] || `#${i + 1}`;
                subHdr.textContent = `${slotLabel} (${buckets[i].length})`;
                listEl.appendChild(subHdr);
              }
              if (!buckets[i].length) {
                if (totalCtns > 1) {
                  const empty = el('p', 'text-muted text-xs');
                  empty.style.cssText = 'margin:0 0 .25rem .5rem';
                  empty.textContent = 'Empty.';
                  listEl.appendChild(empty);
                }
                continue;
              }
              for (const inst of buckets[i]) {
                const c = inst.card;
                const row = el('div', 'pile-card');
                row.style.cssText = 'display:flex;justify-content:space-between;align-items:center;gap:.5rem;flex-wrap:wrap';
                row.innerHTML = `<div style="flex:1">
                  <div class="pile-card-name">${esc(c.name)}${_pipAlignFor(c)} <span class="text-muted text-xs">${c.ops_value}ops</span> <span class="text-muted text-xs" style="font-family:monospace">${esc(c.card_natural_id)}</span></div>
                  ${c.description ? `<div class="pile-card-desc text-xs">${esc(c.description)}</div>` : ''}
                </div>
                <button class="btn-ghost btn-sm mod-loot-discard-btn" data-id="${inst.id}" style="flex-shrink:0">Discard</button>`;
                listEl.appendChild(row);
              }
            }
          }
          listEl.querySelectorAll('.mod-loot-discard-btn').forEach(btn => {
            btn.addEventListener('click', async () => {
              if (!confirm('Discard this loot card?')) return;
              try { await CastleAPI.discardFromLoot(currentGameId, +btn.dataset.id); reloadLoot(); }
              catch (err) { alert(err.message); }
            });
          });
        } catch (err) { qs('#mod-loot-list', modLootDiv).innerHTML = `<p class="text-muted text-sm">${esc(err.message)}</p>`; }
      })();
    }
  }

  // VQ HRE religious preference (HRE player can set/reveal; moderator can view)
  const isHRE = activeFaction === 'hre';
  const isModerator2 = activeFaction === 'moderator';
  const hreInGame = game.players.some(p => p.faction === 'hre');
  if (game.game_type_code === 'vq' && hreInGame && (isHRE || isModerator2)) {
    const pref = game.game_variables?.hre_preference;
    const revealed = game.game_variables?.hre_preference_revealed;
    const hreDiv = el('div', 'panel mb');
    hreDiv.innerHTML = `<div class="section-title">HRE Religious Preference</div>`;
    if (!pref && isHRE) {
      hreDiv.innerHTML += `
        <div class="flex gap-sm" style="flex-wrap:wrap">
          <button class="btn-secondary btn-sm hre-pref-btn" data-p="catholic">Catholic</button>
          <button class="btn-secondary btn-sm hre-pref-btn" data-p="neutral">Neutral</button>
          <button class="btn-secondary btn-sm hre-pref-btn" data-p="protestant">Protestant</button>
        </div>
        <p class="text-muted text-xs" style="margin-top:.4rem">Required before end of turn 1.</p>
        <p class="error-msg" id="hre-error"></p>`;
      hreDiv.querySelectorAll('.hre-pref-btn').forEach(btn => {
        btn.addEventListener('click', async () => {
          const choice = btn.dataset.p;
          if (!confirm(
            `Fix HRE religious preference as ${choice.toUpperCase()}?\n\n`
            + `This choice CANNOT be changed for the rest of the game.`
          )) return;
          try {
            await CastleAPI.setHREPreference(currentGameId, choice);
            currentGame = await CastleAPI.getGame(currentGameId);
            renderInfoPanel(currentGame, deckState);
          } catch (err) { qs('#hre-error', hreDiv).textContent = err.message; }
        });
      });
    } else if (!pref && isModerator2) {
      hreDiv.innerHTML += `<p class="text-muted text-sm">Not set yet.</p>`;
    } else {
      hreDiv.innerHTML += `<p class="text-sm">Preference: <strong>${esc(pref)}</strong>${revealed ? ' (revealed)' : ' (secret)'}</p>`;
      if (!revealed) {
        const revBtn = el('button', 'btn-secondary btn-sm');
        revBtn.style.marginTop = '.5rem';
        revBtn.textContent = 'Reveal publicly';
        revBtn.addEventListener('click', async () => {
          if (!confirm(`Reveal your religious preference (${pref}) to all players?`)) return;
          try {
            await CastleAPI.revealHREPreference(currentGameId);
            currentGame = await CastleAPI.getGame(currentGameId);
            renderInfoPanel(currentGame, deckState);
          } catch (err) { alert(err.message); }
        });
        hreDiv.appendChild(revBtn);
      }
    }
    sec.appendChild(hreDiv);
  }

  // Shown to me this turn — moved out of the info panel; rendered under the
  // hand instead. See renderShownToMeUnderHand below.

  renderPlayerMgmt(game, sec);
}

// The player who may appoint a moderator for an orphaned table: no moderator,
// and the creator holds no seat (a faction-less organiser row isn't a seat).
// Then the first seated player in impulse order may. Returns a user id or null.
// KEEP IN SYNC with _orphan_steward_user_id in routers/games.py.
function _orphanStewardUserId(game) {
  if (!game || game.players.some(p => p.faction === 'moderator')) return null;
  const seated = game.players.filter(p => p.faction && p.faction !== 'moderator');
  if (!seated.length || seated.some(p => p.user_id === game.created_by_id)) return null;
  for (const f of _factionOrderFor(game)) {
    const p = seated.find(x => x.faction === f);
    if (p) return p.user_id;
  }
  return [...seated].sort((a, b) => (a.seat_order ?? 1e9) - (b.seat_order ?? 1e9))[0].user_id;
}

// Change Player / Add moderator. Rendered for seated players, and also for an
// admin or the creator who opens the table without a seat (they arrive as
// observers, but keep the table-management controls — hence .admin-ctl).
function renderPlayerMgmt(game, sec) {
  const isAdmin = currentUser.role === 'admin';
  const isCreator = game.created_by_id === currentUser.id;
  // the server lets only the creator, an admin or the moderator change a seat (games.py):
  // a plain player sees no Change Player buttons, only the + Add moderator a steward may use
  const isModSeat = game.players.some(p => p.user_id === currentUser.id && p.faction === 'moderator');
  const canChange = isAdmin || isCreator || isModSeat;
  const _hasMod = game.players.some(p => p.faction === 'moderator');
  const _steward = !isObserver && _orphanStewardUserId(game) === currentUser.id;
  if (!canChange && !(!_hasMod && _steward)) return;
  const playerDiv = el('div', 'panel');
  playerDiv.innerHTML = `<div class="section-title">Change Player</div>
    <div id="player-mgmt" class="flex flex-wrap gap-sm"></div>`;
  sec.appendChild(playerDiv);
  const mgmt = qs('#player-mgmt', playerDiv);
  for (const p of (canChange ? game.players : [])) {
    const btn = el('button', 'btn-ghost btn-sm admin-ctl');
    btn.innerHTML = `<span class="faction-${esc(p.faction || '')}">${esc((p.faction || '?').toUpperCase())}</span>`;
    btn.addEventListener('click', () => openReplaceModal(p, game));
    mgmt.appendChild(btn);
  }
  const hasMod = game.players.some(p => p.faction === 'moderator');
  const isSteward = !isObserver && _orphanStewardUserId(game) === currentUser.id;
  const canAddMod = !hasMod && (isCreator || isAdmin || isSteward);
  if (canAddMod) {
    const addBtn = el('button', 'btn-secondary btn-sm admin-ctl');
    addBtn.textContent = '+ Add moderator';
    // A steward (first player in impulse order on an orphaned table) can't
    // pick a player of this game; creator/admin keep the solo exception.
    const stewardOnly = isSteward && !isCreator && !isAdmin;
    addBtn.addEventListener('click', () => openAddModeratorModal(game, { excludePlayers: stewardOnly }));
    mgmt.appendChild(addBtn);
    if (stewardOnly) {
      const note = el('p', 'text-muted text-xs');
      note.style.cssText = 'width:100%;margin:.3rem 0 0';
      note.textContent = 'This table has no moderator and its creator is not playing, so as the first player in impulse order you may appoint one — someone outside this game.';
      mgmt.appendChild(note);
    }
  }
}

// ── Faction pick modal (reusable) ─────────────────────────────────────────────
function pickFactionModal(title, factions, game) {
  return new Promise(resolve => {
    const overlay = el('div', 'overlay');
    const box = el('div', 'overlay-box');
    box.style.maxWidth = '320px';
    box.innerHTML = `
      <div class="overlay-header">
        <h3>${esc(title)}</h3>
        <button class="btn-ghost btn-sm" id="close-faction-pick">✕</button>
      </div>
      <div class="give-card-options">
        ${factions.map(f => {
          const name = game.players.find(p => p.faction === f)?.user_display_name || f;
          return `<button class="btn-secondary" data-f="${esc(f)}">
            <span class="faction-${esc(f)}">${esc(f.toUpperCase())}</span>
            <span class="text-muted text-xs"> — ${esc(name)}</span>
          </button>`;
        }).join('')}
      </div>`;
    overlay.appendChild(box);
    document.body.appendChild(overlay);
    box.querySelector('#close-faction-pick').addEventListener('click', () => { overlay.remove(); resolve(null); });
    overlay.addEventListener('click', e => { if (e.target === overlay) { overlay.remove(); resolve(null); } });
    box.querySelectorAll('button[data-f]').forEach(btn => {
      btn.addEventListener('click', () => { overlay.remove(); resolve(btn.dataset.f); });
    });
  });
}

// ── Pile modal ────────────────────────────────────────────────────────────────
// adminActions: array of {label, state, faction?} — shown as buttons for moderators
// adminActions: [{label, state, faction?}] — calls moveCard (mod/admin only)
// playerActions: [{label, type:'retrieve'}]  — calls retrieveFromDiscard (any player)
function openPileModal(title, cards, adminActions = [], playerActions = [], highlightIds = null) {
  const overlay = el('div', 'overlay');
  const box = el('div', 'overlay-box');
  box.style.maxHeight = '85vh';
  box.style.overflowY = 'auto';
  box.innerHTML = `
    <div class="overlay-header">
      <h3>${esc(title)} (${cards.length})</h3>
      <button class="btn-ghost btn-sm" id="close-pile">✕</button>
    </div>
    ${cards.length ? `<input type="search" id="pile-search" placeholder="Search cards…" style="width:100%;font-size:.85rem;margin-bottom:.5rem" />` : '<p class="text-muted text-sm">Empty.</p>'}
    <div id="pile-card-list"></div>`;
  const listEl = box.querySelector('#pile-card-list');
  for (const inst of cards) {
    const c = inst.card;
    const div = el('div', 'pile-card');
    div.dataset.searchText = `${c.name || ''} ${c.card_natural_id || ''} ${c.description || ''}`.toLowerCase();
    // A Home Card may only be taken to hand by its OWNER — hide the retrieve
    // action on another faction's HC (home_card_faction is the owner; 'ere'
    // normalises to byzantium). Non-HC cards keep every player action.
    const _isHC = c.is_home_card || c.card_type === 'home';
    const _hcOwner = _isHC ? _pipNormFaction(c.home_card_faction) : null;
    const cardPlayerActions = (_isHC && _hcOwner && _hcOwner !== activeFaction)
      ? playerActions.filter(a => a.type !== 'retrieve')
      : playerActions;
    const hasActions = adminActions.length || cardPlayerActions.length;
    const hasDetail = !!c.description || hasActions;
    const eventTag = highlightIds && highlightIds.has(inst.id)
      ? ' <span title="Played as event this turn" style="font-size:.85em">⚡</span>'
      : '';
    div.innerHTML = `
      <div class="pile-card-name" style="${hasDetail ? 'cursor:pointer' : ''}">${esc(c.name)}${_pipAlignFor(c)} <span class="badge badge-${esc(c.card_type || (c.is_home_card ? 'home' : 'event'))}">${esc(c.card_type || (c.is_home_card ? 'home' : 'event'))}</span>${eventTag} <span class="text-muted text-xs">${esc(c.card_natural_id)}</span> <span class="text-muted text-xs">${c.ops_value}ops</span>${hasDetail ? ' <span class="text-muted text-xs pile-card-toggle">▸</span>' : ''}</div>
      ${hasDetail ? `<div class="pile-card-detail" style="display:none">
        ${c.description ? `<div class="pile-card-desc">${esc(c.description)}</div>` : ''}
        ${hasActions ? `<div class="flex gap-sm flex-wrap" style="margin-top:.35rem">
          ${adminActions.map(a => `<button class="btn-ghost btn-sm pile-admin-btn" data-state="${esc(a.state)}" ${a.faction ? `data-faction="${esc(a.faction)}"` : ''} ${a.pos ? `data-pos="${esc(a.pos)}"` : ''} data-id="${inst.id}">${esc(a.label)}</button>`).join('')}
          ${cardPlayerActions.map(a => `<button class="btn-ghost btn-sm pile-player-btn" data-type="${esc(a.type)}" data-id="${inst.id}">${esc(a.label)}</button>`).join('')}
        </div><p class="error-msg pile-card-err" style="margin:.2rem 0 0"></p>` : ''}
      </div>` : ''}`;
    if (hasDetail) {
      const nameEl = div.querySelector('.pile-card-name');
      const detailEl = div.querySelector('.pile-card-detail');
      const toggleEl = div.querySelector('.pile-card-toggle');
      nameEl.addEventListener('click', () => {
        const open = detailEl.style.display !== 'none';
        detailEl.style.display = open ? 'none' : 'block';
        if (toggleEl) toggleEl.textContent = open ? '▸' : '▾';
      });
    }
    listEl.appendChild(div);
  }
  overlay.appendChild(box);
  document.body.appendChild(overlay);
  box.querySelector('#close-pile').addEventListener('click', () => overlay.remove());
  overlay.addEventListener('click', (e) => { if (e.target === overlay) overlay.remove(); });

  const searchEl = box.querySelector('#pile-search');
  if (searchEl) {
    const emptyMsg = el('p', 'text-muted text-sm');
    emptyMsg.textContent = 'No matches found.';
    emptyMsg.style.cssText = 'padding:.5rem 0;display:none';
    listEl.appendChild(emptyMsg);
    searchEl.addEventListener('input', () => {
      const q = searchEl.value.trim().toLowerCase();
      let visible = 0;
      listEl.querySelectorAll('.pile-card').forEach(card => {
        const match = !q || card.dataset.searchText.includes(q);
        card.style.display = match ? '' : 'none';
        if (match) visible++;
      });
      emptyMsg.style.display = (q && visible === 0) ? '' : 'none';
    });
  }

  if (adminActions.length) {
    box.querySelectorAll('.pile-admin-btn').forEach(btn => {
      btn.addEventListener('click', async () => {
        const errEl = btn.closest('.pile-card').querySelector('.pile-card-err');
        try {
          const targetState   = btn.dataset.state;
          const targetFaction = btn.dataset.faction || null;
          let lootCtn = null;
          if (targetState === 'stored_loot' && targetFaction) {
            lootCtn = await promptLootContainer(currentGame, targetFaction, {
              title: `Move to ${targetFaction.toUpperCase()} loot`,
            });
            if (lootCtn == null) return;
          }
          await CastleAPI.moveCard(currentGameId, +btn.dataset.id, targetState, targetFaction, lootCtn, btn.dataset.pos || null);
          btn.closest('.pile-card').style.opacity = '0.4';
          btn.closest('.pile-card').querySelectorAll('button').forEach(b => b.disabled = true);
          if (errEl) errEl.textContent = 'Moved ✓';
        } catch (err) { if (errEl) errEl.textContent = err.message; }
      });
    });
  }

  if (playerActions.length) {
    box.querySelectorAll('.pile-player-btn').forEach(btn => {
      btn.addEventListener('click', async () => {
        const errEl = btn.closest('.pile-card').querySelector('.pile-card-err');
        try {
          if (btn.dataset.type === 'retrieve') {
            await CastleAPI.retrieveFromDiscard(currentGameId, +btn.dataset.id, activeFaction);
          } else if (btn.dataset.type === 'return-deck') {
            await CastleAPI.returnCardToDeck(currentGameId, +btn.dataset.id, activeFaction);
          }
          btn.closest('.pile-card').style.opacity = '0.4';
          btn.closest('.pile-card').querySelectorAll('button').forEach(b => b.disabled = true);
          if (errEl) errEl.textContent = 'Taken ✓';
        } catch (err) { if (errEl) errEl.textContent = err.message; }
      });
    });
  }
}

// ── Replace player modal ──────────────────────────────────────────────────────
function openReplaceModal(player, game) {
  const overlay = el('div', 'overlay');
  const box = el('div', 'overlay-box');
  box.style.maxWidth = '380px';
  box.innerHTML = `
    <div class="overlay-header">
      <h3>Change ${esc((player.faction || '').toUpperCase())} player</h3>
      <button class="btn-ghost btn-sm" id="close-replace">✕</button>
    </div>
    <p class="text-muted text-sm">Current: ${esc(player.user_display_name || player.user_id)}</p>
    <div class="form-group mt">
      <label>Search new player</label>
      <div class="user-search-wrap">
        <input type="text" id="replace-search" placeholder="Type a name…" autocomplete="off" />
        <div class="user-search-result hidden" id="replace-results"></div>
      </div>
    </div>
    <p class="error-msg" id="replace-error"></p>`;
  overlay.appendChild(box);
  document.body.appendChild(overlay);

  let selectedUserId = null;

  qs('#close-replace', box).addEventListener('click', () => overlay.remove());
  overlay.addEventListener('click', (e) => { if (e.target === overlay) overlay.remove(); });

  const searchInput = qs('#replace-search', box);
  const results = qs('#replace-results', box);
  let searchTimer;
  searchInput.addEventListener('input', () => {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(async () => {
      const q = searchInput.value.trim();
      if (!q) { results.classList.add('hidden'); return; }
      const users = await CastleAPI.searchUsers(q);
      results.innerHTML = users.map(u =>
        `<div class="user-search-item" data-id="${u.id}" data-name="${esc(u.display_name)}">${esc(u.display_name)}</div>`
      ).join('') || '<div class="user-search-item text-muted">No results</div>';
      results.classList.remove('hidden');
      results.querySelectorAll('[data-id]').forEach(item => {
        item.addEventListener('click', async () => {
          selectedUserId = +item.dataset.id;
          searchInput.value = item.dataset.name;
          results.classList.add('hidden');
          try {
            await CastleAPI.replacePlayer(currentGameId, player.faction, selectedUserId);
            overlay.remove();
            await loadGameDetail(currentGameId);
          } catch (err) { qs('#replace-error', box).textContent = err.message; }
        });
      });
    }, 250);
  });
}

// ── Grand Vizier intercept (VQ-001) ──────────────────────────────────────────
const _GV_CARD_LABELS = {
  'VQ-049': 'VQ-049 Conquest of the Philippines',
  'VQ-063': "VQ-063 Nostradamus' Prophecies",
};

function renderGrandVizierBanner(pending) {
  document.getElementById('gv-banner')?.remove();
  const banner = el('div', 'panel mb');
  banner.id = 'gv-banner';
  banner.style.cssText = 'border:1px solid var(--warning);background:rgba(240,165,0,.07)';
  const cardLabel = _GV_CARD_LABELS[pending.card_natural_id] || pending.card_natural_id;
  const triggering = (pending.player_faction || '').toUpperCase();
  banner.innerHTML = `
    <div class="section-title" style="color:var(--warning);border-bottom:none;margin-bottom:.25rem">⏳ Grand Vizier intercept</div>
    <p class="text-sm">${esc(triggering)} played <strong>${esc(cardLabel)}</strong>. Waiting for [OTTOMAN] to decide whether to cancel it with VQ-001 Grand Vizier.</p>`;
  const info = qs('#info-section');
  info?.prepend(banner);
}

async function openGrandVizierModal(pending, hand) {
  document.getElementById('gv-modal')?.remove();
  // Always re-fetch the Ottoman's hand at modal-open time. The `hand` passed
  // in is whatever loadGameDetail captured, which can be stale (or for the
  // wrong faction) on multi-faction users when the first load fires before
  // activeFaction is settled. The intercept only opens for activeFaction
  // === 'ottoman', so this fetch is always for the Ottoman.
  let freshHand = hand || [];
  try {
    freshHand = await CastleAPI.getHand(currentGameId, 'ottoman');
  } catch { /* keep the fallback */ }
  const vq001 = (freshHand || []).find(inst => inst.card?.card_natural_id === 'VQ-001');
  const cardLabel = _GV_CARD_LABELS[pending.card_natural_id] || pending.card_natural_id;
  const triggering = (pending.player_faction || '').toUpperCase();

  const overlay = el('div', 'overlay');
  overlay.id = 'gv-modal';
  const box = el('div', 'overlay-box');
  box.style.maxWidth = '480px';

  const description = `${esc(triggering)} just played <strong>${esc(cardLabel)}</strong>.`;
  const body = vq001
    ? `<p class="text-sm">${description} Do you want to use <strong>VQ-001 Grand Vizier</strong> to cancel its effect?</p>
       <p class="text-muted text-xs">If you do, both cards are discarded and the event does not resolve.</p>`
    : `<p class="text-sm">${description} You no longer have VQ-001 Grand Vizier available. Confirm to let the event resolve.</p>`;

  const buttons = vq001
    ? `<button class="btn-primary btn-sm" id="gv-use">Use Grand Vizier — cancel event</button>
       <button class="btn-secondary btn-sm" id="gv-decline">Let it resolve</button>`
    : `<button class="btn-primary btn-sm" id="gv-decline">OK — let it resolve</button>`;

  box.innerHTML = `
    <div class="overlay-header">
      <h3>Grand Vizier response</h3>
    </div>
    ${body}
    <div class="flex gap-sm flex-wrap" style="margin-top:.75rem">${buttons}</div>
    <p class="error-msg" id="gv-error" style="margin-top:.5rem"></p>`;
  overlay.appendChild(box);
  document.body.appendChild(overlay);

  const errEl = qs('#gv-error', box);
  async function respond(useVizier) {
    box.querySelectorAll('button').forEach(b => b.disabled = true);
    try {
      await CastleAPI.grandVizierResponse(currentGameId, useVizier);
      overlay.remove();
      await loadGameDetail(currentGameId);
    } catch (err) {
      errEl.textContent = err.message;
      box.querySelectorAll('button').forEach(b => b.disabled = false);
    }
  }
  qs('#gv-use', box)?.addEventListener('click', () => respond(true));
  qs('#gv-decline', box)?.addEventListener('click', () => respond(false));
}

// ── Witchcraft (TM-062) intercept ────────────────────────────────────────────

function renderWitchcraftBanner(pending) {
  document.getElementById('wc-banner')?.remove();
  const banner = el('div', 'panel mb');
  banner.id = 'wc-banner';
  banner.style.cssText = 'border:1px solid var(--warning);background:rgba(240,165,0,.07)';
  const triggering = (pending.player_faction || '').toUpperCase();
  const card = esc(pending.card_natural_id || '');
  banner.innerHTML = `
    <div class="section-title" style="color:var(--warning);border-bottom:none;margin-bottom:.25rem">🪄 Witchcraft response</div>
    <p class="text-sm">${esc(triggering)} played <strong>${card}</strong>. Waiting for the other players to decide whether to cancel it with TM-062 Witchcraft.</p>
    <p class="text-xs text-muted">Individual responses are hidden to avoid leaking who holds Witchcraft.</p>`;
  qs('#info-section')?.prepend(banner);
}

async function openWitchcraftModal(pending, hand, wcKey) {
  document.getElementById('wc-modal')?.remove();
  // Same as the Grand Vizier modal — re-fetch the responder's hand so the
  // Use/Confirm variant doesn't get decided from a stale snapshot.
  let freshHand = hand || [];
  try {
    freshHand = await CastleAPI.getHand(currentGameId, activeFaction);
  } catch { /* keep the fallback */ }
  const tm062 = (freshHand || []).find(inst => inst.card?.card_natural_id === 'TM-062');
  const triggering = (pending.player_faction || '').toUpperCase();
  const card = esc(pending.card_natural_id || '');

  const overlay = el('div', 'overlay');
  overlay.id = 'wc-modal';
  const box = el('div', 'overlay-box');
  box.style.maxWidth = '500px';

  const intro = `${esc(triggering)} just played <strong>${card}</strong>.`;
  const body = tm062
    ? `<p class="text-sm">${intro} Do you want to use <strong>TM-062 Witchcraft</strong> to cancel its effect?</p>
       <p class="text-muted text-xs">If you do, both cards are discarded and the event does not resolve.</p>`
    : `<p class="text-sm">${intro} You no longer have TM-062 Witchcraft. Confirm to let the event resolve.</p>`;

  const buttons = tm062
    ? `<button class="btn-primary btn-sm" id="wc-use">Use Witchcraft — cancel event</button>
       <button class="btn-secondary btn-sm" id="wc-decline">Let it resolve</button>`
    : `<button class="btn-primary btn-sm" id="wc-decline">OK — let it resolve</button>`;

  box.innerHTML = `
    <div class="overlay-header"><h3>Witchcraft response</h3></div>
    ${body}
    <div class="flex gap-sm flex-wrap" style="margin-top:.75rem">${buttons}</div>
    <p class="error-msg" id="wc-error" style="margin-top:.5rem"></p>`;
  overlay.appendChild(box);
  document.body.appendChild(overlay);

  const errEl = qs('#wc-error', box);
  async function respond(use) {
    box.querySelectorAll('button').forEach(b => b.disabled = true);
    try {
      await CastleAPI.witchcraftResponse(currentGameId, use, activeFaction);
      // Remember that this browser has responded so we don't re-open the
      // modal for this pending on subsequent reloads.
      if (wcKey) try { localStorage.setItem(wcKey, '1'); } catch {}
      overlay.remove();
      await loadGameDetail(currentGameId);
    } catch (err) {
      errEl.textContent = err.message;
      box.querySelectorAll('button').forEach(b => b.disabled = false);
    }
  }
  qs('#wc-use', box)?.addEventListener('click', () => respond(true));
  qs('#wc-decline', box)?.addEventListener('click', () => respond(false));
}

// ── TM response cards (for now only TM-062 Witchcraft) ──────────────────────
// Each holder sets the card in private: never pause (default), or pause for
// some automated events, played by any player or by one in particular. The
// game pauses only for a holder who asked; everyone sees the same anonymous
// "paused for a possible response card", and only the holder is prompted.
const _tmFacName = (f) => f ? f.charAt(0).toUpperCase() + f.slice(1).replace('_', ' ') : '?';
async function _tmRenderResponseCards(game, pending) {
  document.getElementById('tm-resp-banner')?.remove();
  document.getElementById('wc-banner')?.remove();
  const info = qs('#info-section');
  const names = { 'TM-090': 'Ruler Falls Ill' };
  if (pending && pending.card_name) names[pending.card_natural_id] = pending.card_name;
  const cardName = (nid) => nid === 'CP' ? 'any card played for its CP' : (names[nid] ? `${nid} ${names[nid]}` : nid);
  if (pending && pending.mode === 'config') {
    const b = el('div', 'panel mb');
    b.id = 'wc-banner';
    b.style.cssText = 'border:1px solid var(--warning);background:rgba(240,165,0,.07)';
    b.innerHTML = `<div class="section-title" style="color:var(--warning);border-bottom:none;margin-bottom:.25rem">⏸ Paused for a possible response card</div>
      <p class="text-sm">${esc(_tmFacName(pending.player_faction))} played <strong>${esc(cardName(pending.card_natural_id))}</strong>. The game waits until it is decided whether a response card is played against it.</p>`;
    info?.prepend(b);
  }
  if (isObserver || !activeFaction || activeFaction === 'moderator') return;
  let cfg;
  try { cfg = await CastleAPI.tmResponseConfig(game.id, activeFaction); } catch { return; }
  if (pending && pending.mode === 'config' && cfg.pending_mine && !document.querySelector('#wc-modal')) {
    _tmOpenResponsePrompt(pending, cardName);
  }
  if (!cfg.holds) return;
  (cfg.options || []).forEach(o => { names[o.id] = o.name; });
  const box = el('div', 'panel mb');
  box.id = 'tm-resp-banner';
  const summary = cfg.mode === 'pause'
    ? Object.entries(cfg.targets).map(([nid, who]) => `${esc(cardName(nid))} (${who === 'any' ? 'any player' : 'only ' + esc(_tmFacName(who))})`).join(', ')
    : '';
  if (!cfg.configured) {
    box.style.cssText = 'border:2px solid var(--warning);background:rgba(240,165,0,.10)';
    box.innerHTML = `<div class="section-title" style="color:var(--warning);border-bottom:none;margin-bottom:.25rem">⚠️ Attention: you have a response card to set up</div>
      <p class="text-sm"><strong>${esc(cfg.card.name)}</strong> is in your hand. Until you set it up, the game will <u>not</u> pause for it.</p>
      <button class="btn-primary btn-sm" id="tm-resp-open">Set up ${esc(cfg.card.name)}</button>`;
  } else {
    box.innerHTML = `<div class="text-sm">🪄 <strong>${esc(cfg.card.name)}</strong> (only you see this): ${cfg.mode === 'pause' ? `pause for ${summary}` : 'I will not use it (no pause)'}
      <button class="btn-ghost btn-sm" id="tm-resp-open">Change</button></div>`;
  }
  info?.prepend(box);
  qs('#tm-resp-open', box)?.addEventListener('click', () => _tmOpenResponseConfig(game, cfg, cardName));
}

function _tmOpenResponseConfig(game, cfg, cardName) {
  document.getElementById('tm-resp-modal')?.remove();
  const ov = el('div', 'overlay'); ov.id = 'tm-resp-modal';
  const box = el('div', 'overlay-box'); box.style.maxWidth = '540px';
  const opts = cfg.options || [];
  const whoSel = (nid) => `<select class="tm-resp-who" data-nid="${esc(nid)}"><option value="any">played by any player</option>${cfg.opponents.map(f =>
    `<option value="${esc(f)}" ${cfg.targets[nid] === f ? 'selected' : ''}>played only by ${esc(_tmFacName(f))}</option>`).join('')}</select>`;
  box.innerHTML = `<div class="overlay-header"><h3>🪄 ${esc(cfg.card.name)}: response card</h3></div>
    <p class="text-xs text-muted">Only you see this. You can change it at any time. The game never pauses when you play one of these cards yourself.</p>
    <label class="tm-resp-opt"><input type="radio" name="tm-resp-mode" value="none" ${cfg.mode !== 'pause' ? 'checked' : ''}> <strong>A)</strong> I will not use it</label>
    <label class="tm-resp-opt"><input type="radio" name="tm-resp-mode" value="pause" ${cfg.mode === 'pause' ? 'checked' : ''}> <strong>B)</strong> Pause so I can use it against these cards:</label>
    <div class="tm-resp-list">${opts.length ? opts.map(o => `<div class="tm-resp-row"><label><input type="checkbox" class="tm-resp-card" value="${esc(o.id)}" ${cfg.targets[o.id] ? 'checked' : ''}> ${o.id === 'CP' ? '<strong>Any card played for its CP</strong>' : `${esc(o.id)} ${esc(o.name)}`}</label> ${whoSel(o.id)}</div>`).join('')
      : '<p class="text-sm text-muted">No automated event it can answer is in play now.</p>'}</div>
    <div class="flex gap-sm flex-wrap" style="margin-top:.75rem"><button class="btn-primary btn-sm" id="tm-resp-save">Save</button><button class="btn-ghost btn-sm" id="tm-resp-cancel">Cancel</button></div>
    <p class="error-msg" id="tm-resp-err"></p>`;
  ov.appendChild(box); document.body.appendChild(ov);
  const sync = () => {
    const pause = qs('input[name=tm-resp-mode]:checked', box)?.value === 'pause';
    qs('.tm-resp-list', box)?.classList.toggle('dim', !pause);
  };
  box.querySelectorAll('input[name=tm-resp-mode]').forEach(r => r.addEventListener('change', sync));
  box.querySelectorAll('.tm-resp-card').forEach(c => c.addEventListener('change', () => {
    if (c.checked) { const r = qs('input[name=tm-resp-mode][value=pause]', box); r.checked = true; sync(); }
  }));
  sync();
  qs('#tm-resp-cancel', box).addEventListener('click', () => ov.remove());
  qs('#tm-resp-save', box).addEventListener('click', async () => {
    const mode = qs('input[name=tm-resp-mode]:checked', box).value;
    const targets = {};
    if (mode === 'pause') box.querySelectorAll('.tm-resp-card:checked').forEach(c => {
      targets[c.value] = qs(`.tm-resp-who[data-nid="${c.value}"]`, box).value;
    });
    try {
      await CastleAPI.tmSetResponseConfig(game.id, mode, targets, activeFaction);
      ov.remove();
      _tmRenderResponseCards(game, game.game_variables?.pending_witchcraft).catch(() => {});
    } catch (e) { qs('#tm-resp-err', box).textContent = e.message; }
  });
}

function _tmOpenResponsePrompt(pending, cardName) {
  // Blocking: no way to close it but to decide.
  const ov = el('div', 'overlay'); ov.id = 'wc-modal';
  const box = el('div', 'overlay-box'); box.style.maxWidth = '500px';
  box.innerHTML = `<div class="overlay-header"><h3>🪄 Your response card</h3></div>
    <p class="text-sm">${esc(_tmFacName(pending.player_faction))} just played <strong>${esc(cardName(pending.card_natural_id))}</strong>. You set <strong>Witchcraft</strong> to pause for it. The game waits for your decision.</p>
    <p class="text-muted text-xs">If you play it, both cards are discarded and the event does not resolve.</p>
    <div class="flex gap-sm flex-wrap" style="margin-top:.75rem"><button class="btn-primary btn-sm" id="wc-use">Play Witchcraft: cancel it</button><button class="btn-secondary btn-sm" id="wc-decline">Let it resolve</button></div>
    <p class="error-msg" id="wc-error"></p>`;
  ov.appendChild(box); document.body.appendChild(ov);
  const respond = async (use) => {
    box.querySelectorAll('button').forEach(b => b.disabled = true);
    try { await CastleAPI.witchcraftResponse(currentGameId, use, activeFaction); ov.remove(); await loadGameDetail(currentGameId); }
    catch (e) { qs('#wc-error', box).textContent = e.message; box.querySelectorAll('button').forEach(b => b.disabled = false); }
  };
  qs('#wc-use', box).addEventListener('click', () => respond(true));
  qs('#wc-decline', box).addEventListener('click', () => respond(false));
}

// ── TM Diplomacy Phase after the negotiations: Ransom and War (9.3, 9.4) ────
async function renderTmDiplomacySegments(game) {
  const sec = qs('#tm-dipl-section');
  if (!sec) return;
  if (game.game_type_code !== 'tm' || (game.current_turn || 1) < 2 || game.status !== 'active') { sec.hidden = true; sec.innerHTML = ''; return; }
  let v;
  try { v = await CastleAPI.tmDiplomacy(game.id, activeFaction && activeFaction !== 'moderator' ? activeFaction : null); } catch { sec.hidden = true; return; }
  if (!v || !v.stage || v.stage === 'done') { sec.hidden = true; sec.innerHTML = ''; return; }
  const N = v.names || {}, nm = (p) => N[p] || _tmFacName(p);
  const me = activeFaction, isMod = me === 'moderator';
  const chip = (txt, st) => `<span class="tm-chip ${st}">${txt}</span>`;
  const anyOpen = v.captives.some(c => c.status === 'open');
  const warForm = (o, ahead) => {
    const legal = o.options.filter(o => o.cost != null), no = o.options.filter(o => o.cost == null);
    return `<div class="text-sm"><strong>Your declarations of war</strong></div>
        ${legal.length ? legal.map((o) => `<label class="tm-resp-row"><input type="checkbox" class="tmd-dow" data-by="${o.by}" data-t="${o.target}" data-c="${o.cost}"> ${esc(nm(o.by))} → <strong>${esc(nm(o.target))}</strong>${o.minor ? ' <span class="text-xs text-muted">(minor)</span>' : ''} · ${o.cost} CP</label>`).join('') : '<p class="text-sm text-muted">None possible.</p>'}
        ${legal.filter(o => o.minor).length > 1 ? '<p class="text-xs text-muted">Minor powers are resolved in the order you tick them (9.4).</p>' : ''}
        ${no.length ? `<details class="text-xs" style="margin:.25rem 0"><summary>Not possible (${no.length})</summary>${no.map(o => `<div>${esc(nm(o.by))} → ${esc(nm(o.target))}: ${esc(o.why_not)}</div>`).join('')}</details>` : ''}
        <div class="text-sm" style="margin-top:.35rem"><strong>Pay with</strong> <span class="text-xs text-muted">(cost <span class="tmd-cost">0</span> CP · chosen <span class="tmd-paid">0</span> CP)</span></div>
        ${(o.pay_cards || []).map(c => `<label class="tm-resp-row"><input type="checkbox" class="tmd-pay" value="${c.id}" data-cp="${c.cp}" data-wp="${c.war_prep ? 1 : 0}"> ${esc(c.name)} · ${c.cp} CP${c.resource ? ' <span class="text-xs text-muted">(resource)</span>' : ''}${c.war_prep ? ' <span class="text-xs">(pays every war)</span>' : ''}</label>`).join('') || '<p class="text-xs text-muted">No card can pay.</p>'}
        <div style="display:flex;gap:.35rem;margin-top:.4rem"><button class="btn-primary btn-sm tmd-declare">${ahead ? 'Leave these wars decided' : 'Declare'}</button><button class="btn-secondary btn-sm tmd-nodow">${legal.length ? 'No declarations' : 'Continue: no declarations'}</button></div>`;
  };
  // before his turn: no war, or his wars, decided ahead (castle/tm_plans.py)
  const plans = v.my_plans || {}, ahead = v.ahead || null;
  const warPlan = plans.war && plans.war.dropped == null ? plans.war : null;
  const aheadBox = () => {
    if (!ahead) return '';
    const txt = !warPlan ? '' : warPlan.none ? 'no declaration of war this turn.' : `${(warPlan.decls || []).map(d => `${esc(nm(d.by))} → ${esc(nm(d.target))}`).join(', ')} (${warPlan.total} CP).`;
    const quick = `<button class="${warPlan ? 'btn-secondary' : 'btn-primary'} btn-sm tmd-nodow-ahead">I declare no war this turn</button>`;
    return `<div class="tms-wpbox tm-plan-box"><div class="text-sm"><strong>🕒 Decide it now, before your turn</strong></div>
      <div class="text-xs text-muted" style="margin:.15rem 0 .35rem">${_TM_PLAN_WHY}<div>${ahead.none_only ? 'Your wars themselves are chosen once the negotiations are over.' : 'A new war of yours that begins meanwhile, or a different price, and it asks you too.'}</div></div>
      ${_tmPlanNote(plans.war, txt, 'war')}${warPlan && warPlan.none ? '' : quick}
      ${ahead.none_only ? '' : `<details class="tm-plan-fold" data-plan-fold="${game.id}:war"${_tmPlanOpen.get(`${game.id}:war`) ? ' open' : ''}><summary class="text-sm">${warPlan ? 'Change it' : 'Or declare war…'}</summary>${warForm(ahead, true)}</details>`}</div>`;
  };
  let h = v.stage === 'negotiation' ? `<div class="section-title" style="border-color:var(--accent)">⚔️ After the negotiations: declarations of war (9.4)</div>` : `<div class="section-title" style="border-color:var(--accent)">⚖️ Diplomacy Phase, Turn ${v.turn}: Ransom and War</div>
    <div class="tm-steps-chips" style="display:flex;gap:.3rem;flex-wrap:wrap;margin:.2rem 0 .5rem">${chip('1 · Negotiations ✓', 'done')}${chip('2 · Ransom (9.3)', v.stage === 'ransom' ? 'now' : 'done')}${chip('3 · Declarations of war (9.4)', v.stage === 'war' ? 'now' : 'later')}${chip('Then: Headlines', 'later')}</div>`;
  if (v.stage === 'ransom') {
    h += `<div class="text-xs text-muted" style="margin-bottom:.35rem">Everyone at once. The owner of a captured leader may ransom him with one resource (the captor takes it at random) or one card he picks (not a Home card); the leader goes to a home key his power controls. Then the captor of a leader still captive may roll one die + his Battle Rating: on 5+ he draws a resource or puts Unrest in up to three home spaces of the leader's power.</div>`;
    if (!v.captives.length) h += '<p class="text-sm text-muted">No leader is captive.</p>';
    v.captives.forEach(c => {
      const who = `<div style="display:inline"><strong>${esc(c.name)}</strong> <span class="text-xs text-muted">(${esc(nm(c.power))}, battle ${c.battle})</span> in ${esc(nm(c.captor))}'s dungeon</div>`;     // (a text of its own for the translation)
      let body = '';
      const r = c.roll;
      const rollTxt = r === 'skip' ? 'no roll' : r ? `rolled ${r.die} + ${r.battle} = ${r.total}${r.ok ? ' ✔' : ' (no benefit)'}${r.choice ? ` → ${r.choice === 'resource' ? 'a resource' : 'Unrest'}` : ''}` : '';
      if (c.status === 'ransomed') body = '✔ ransomed';
      else if (c.status === 'released') body = '✔ released';
      else if (c.status === 'open' && c.owner === me) {
        body = `<div class="tm-row"><label class="text-xs">Back to <select class="tmd-key" data-l="${esc(c.id)}">${(c.keys || []).map(k => `<option value="${esc(k.id)}">${esc(k.name)}</option>`).join('')}</select></label></div>
          <div style="display:flex;gap:.35rem;flex-wrap:wrap;margin-top:.25rem">
            <button class="btn-primary btn-sm tmd-pay-res" data-l="${esc(c.id)}" ${v.has_resource ? '' : 'disabled title="You have no resource"'}>Pay a resource (at random)</button>
            <select class="tmd-card" data-l="${esc(c.id)}">${(v.ransom_cards || []).map(x => `<option value="${x.id}">${esc(x.name)}</option>`).join('')}</select>
            <button class="btn-primary btn-sm tmd-pay-card" data-l="${esc(c.id)}" ${(v.ransom_cards || []).length ? '' : 'disabled'}>Pay this card</button>
            <button class="btn-secondary btn-sm tmd-keep" data-l="${esc(c.id)}">Leave him captive</button></div>`;
      } else if (c.status === 'open') body = `<span class="text-muted">waiting for ${esc(nm(c.owner))}</span>`;
      else if (c.status === 'kept') {
        if (c.no_roll && r == null) body = 'no benefit roll (agreed in the negotiations, 9.1)';
        else if (c.captor === me && !anyOpen && r == null) body = `<button class="btn-primary btn-sm tmd-roll" data-l="${esc(c.id)}">Roll d6 + ${c.battle}</button> <button class="btn-ghost btn-sm tmd-skip" data-l="${esc(c.id)}">No roll</button>`;
        else if (c.captor === me && r && r.ok && !r.choice) body = `${esc(rollTxt)}: <button class="btn-primary btn-sm tmd-res" data-l="${esc(c.id)}" ${c.pool ? '' : 'disabled title="The naval pool is empty"'}>Draw a resource</button>
            <span class="text-xs">or Unrest in up to 3:</span> ${(c.unrest_options || []).map(o => `<label class="text-xs"><input type="checkbox" class="tmd-un" data-l="${esc(c.id)}" value="${esc(o.id)}"> ${esc(o.name)}</label>`).join(' ')} <button class="btn-secondary btn-sm tmd-unrest" data-l="${esc(c.id)}">Place Unrest</button>`;
        else body = rollTxt ? esc(rollTxt) : (anyOpen ? 'stays captive (the captor rolls once every ransom is answered)' : `<span class="text-muted">waiting for ${esc(nm(c.captor))}'s roll</span>`);
        if (c.captor === me && r == null) body += ` <button class="btn-ghost btn-sm tmd-release" data-l="${esc(c.id)}" title="Agreed in the negotiations: he goes home for free">Release him</button>`;
      }
      h += `<div class="tm-step" style="padding:.35rem .5rem;margin:.25rem 0"><div class="text-sm">${who}${c.owner ? ` · owner ${esc(nm(c.owner))}` : ''}</div><div class="text-sm" style="margin-top:.2rem">${body}</div></div>`;
    });
  } else if (v.stage === 'war') {
    const w = v.war || {};
    h += `<div class="text-xs text-muted" style="margin-bottom:.35rem">One player after another, in impulse order. Each pays with cards or CP resources (never Home cards or Mandatory Events; War Preparations pays them all). A war on a minor resolves it at once: the other Activate powers roll and the winner intervenes or leaves it isolated; the declarer's influence on it is gone for good.</div>
      <div style="display:flex;gap:.3rem;flex-wrap:wrap;margin-bottom:.4rem">${(w.order || []).map(p => chip(esc(nm(p)), (w.done || []).includes(p) ? 'done' : p === w.current ? 'now' : 'later')).join('')}</div>`;
    if (w.step === 'declare' && w.current === me && w.options) {
      h += _tmPlanNote(plans.war, '', 'war') + warForm(w, false);
    } else if (w.step === 'muslim_join') {
      h += me === 'muslim' ? `<p class="text-sm">${esc(nm(w.cur.declarer_power))} declared war on one of your powers. Bring ${esc(nm(w.cur.other))} into the war too, for free (9.4)?</p>
        <button class="btn-primary btn-sm tmd-join" data-y="1">Yes</button> <button class="btn-secondary btn-sm tmd-join" data-y="0">No</button>` : '<p class="text-sm text-muted">Waiting for the Muslim player: does his other power join the war?</p>';
    } else if (w.step === 'intervene') {
      const c = w.cur, rolls = (c.rolls || []).map(r => `${esc(nm(r.faction))} ${r.die}+${r.infl}=${r.total}`).join(' · ');
      h += `<p class="text-sm">War on <strong>${esc(nm(c.minor))}</strong>: ${rolls}. <strong>${esc(nm(c.winner))}</strong> wins.</p>`
        + (c.winner === me ? `<p class="text-sm">Intervene (${esc(nm(c.minor))} becomes your ally and you are at war with ${esc(nm(c.declarer_power))}${c.also ? ` and ${esc(nm(c.also))}` : ''}), or leave it isolated?</p>
          <button class="btn-primary btn-sm tmd-int" data-y="1">Intervene</button> <button class="btn-secondary btn-sm tmd-int" data-y="0">Leave it isolated</button>` : `<p class="text-sm text-muted">Waiting for ${esc(nm(c.winner))}'s choice.</p>`);
    } else h += `<p class="text-sm text-muted">Waiting for ${esc(nm(w.current))} to declare.</p>`;
  }
  h += aheadBox();
  if (v.stage !== 'negotiation' && me === 'france' && (_tmSenlisOpen(game) || _tmBarcelonaOpen(game))) h += `<div style="margin-top:.5rem;display:flex;gap:.35rem;flex-wrap:wrap">${_tmSenlisOpen(game) ? '<button class="btn-secondary btn-sm tmd-senlis" title="21.7: France may announce it in the Diplomacy Phase">✒ Sign the Treaty of Senlis…</button>' : ''}${_tmBarcelonaOpen(game) ? '<button class="btn-secondary btn-sm tmd-barcelona" title="21.7 (a): France may announce it in the Diplomacy Phase">✒ Sign the Treaty of Barcelona…</button>' : ''}</div>`;
  if (isMod && v.stage !== 'negotiation') h += `<div style="margin-top:.5rem"><button class="btn-ghost btn-sm tmd-skipall" title="Close both segments: the players did them by hand">Moderator: close by hand</button></div>`;
  h += '<p class="error-msg tmd-err"></p>';
  sec.hidden = false;
  sec.innerHTML = `<div class="panel">${h}</div>`;
  const err = (e) => { const x = qs('.tmd-err', sec); if (x) x.textContent = e.message || String(e); };
  const act = async (what, body) => {
    sec.querySelectorAll('button').forEach(b => b.disabled = true);
    try { await CastleAPI.tmDiplomacyAct(game.id, what, body, me); await loadGameDetail(game.id); }
    catch (e) { err(e); sec.querySelectorAll('button').forEach(b => b.disabled = false); }
  };
  const planIt = async (body) => {
    sec.querySelectorAll('button').forEach(b => b.disabled = true);
    try { await CastleAPI.tmPlan(game.id, { what: 'war', ...body }, me); _tmPlanOpen.delete(`${game.id}:war`); await loadGameDetail(game.id); }
    catch (e) { err(e); sec.querySelectorAll('button').forEach(b => b.disabled = false); }
  };
  _tmPlanWire(sec, game, err);
  qs('.tmd-nodow-ahead', sec)?.addEventListener('click', () => planIt({ none: true }));
  const row = (b) => b.closest('.tm-step');
  sec.querySelectorAll('.tmd-pay-res').forEach(b => b.addEventListener('click', () => act('ransom', { leader: b.dataset.l, action: 'pay', pay: 'resource', key: qs('.tmd-key', row(b))?.value })));
  sec.querySelectorAll('.tmd-pay-card').forEach(b => b.addEventListener('click', () => act('ransom', { leader: b.dataset.l, action: 'pay', pay: 'card', card_id: +qs('.tmd-card', row(b)).value, key: qs('.tmd-key', row(b))?.value })));
  sec.querySelectorAll('.tmd-keep').forEach(b => b.addEventListener('click', () => act('ransom', { leader: b.dataset.l, action: 'keep' })));
  sec.querySelectorAll('.tmd-release').forEach(b => b.addEventListener('click', () => { if (confirm('Release him for free (as agreed in the negotiations)?')) act('ransom', { leader: b.dataset.l, action: 'release' }); }));
  sec.querySelectorAll('.tmd-roll').forEach(b => b.addEventListener('click', () => act('benefit', { leader: b.dataset.l, action: 'roll' })));
  sec.querySelectorAll('.tmd-skip').forEach(b => b.addEventListener('click', () => act('benefit', { leader: b.dataset.l, action: 'skip' })));
  sec.querySelectorAll('.tmd-res').forEach(b => b.addEventListener('click', () => act('benefit', { leader: b.dataset.l, action: 'resource' })));
  sec.querySelectorAll('.tmd-unrest').forEach(b => b.addEventListener('click', () => act('benefit', { leader: b.dataset.l, action: 'unrest', spaces: [...row(b).querySelectorAll('.tmd-un:checked')].map(x => x.value) })));
  const recalc = () => {
    const per = {};
    sec.querySelectorAll('.tmd-dow:checked').forEach(x => { per[x.dataset.t] = Math.max(per[x.dataset.t] || 0, +x.dataset.c); });
    const cost = Object.values(per).reduce((a, b) => a + b, 0);
    const pays = [...sec.querySelectorAll('.tmd-pay:checked')];
    const wp = pays.some(x => x.dataset.wp === '1');
    const paid = pays.reduce((a, x) => a + +x.dataset.cp, 0);
    const c = qs('.tmd-cost', sec), p = qs('.tmd-paid', sec);
    if (c) c.textContent = cost;
    if (p) p.textContent = wp ? 'all (War Preparations)' : paid;
  };
  sec.querySelectorAll('.tmd-dow, .tmd-pay').forEach(x => x.addEventListener('change', recalc));
  let ticks = 0;                          // 9.4 step 4: the declarer chooses the order: the one he ticks them in
  sec.querySelectorAll('.tmd-dow').forEach(x => x.addEventListener('change', () => { x.dataset.n = ++ticks; }));
  qs('.tmd-declare', sec)?.addEventListener('click', async () => {
    const decls = [...sec.querySelectorAll('.tmd-dow:checked')].sort((a, b) => (+a.dataset.n || 0) - (+b.dataset.n || 0)).map(x => ({ by: x.dataset.by, target: x.dataset.t }));
    if (!decls.length) return err({ message: 'Tick at least one declaration, or press "No declarations".' });
    recalc();
    const pays = [...sec.querySelectorAll('.tmd-pay:checked')];
    const cost = +(qs('.tmd-cost', sec)?.textContent || 0), paid = pays.reduce((a, x) => a + +x.dataset.cp, 0);
    const wp = pays.some(x => x.dataset.wp === '1');
    const over = wp ? 0 : paid - cost;
    if (!wp && paid < cost) return err({ message: `It costs ${cost} CP; the cards chosen give ${paid}.` });
    const v = await _choiceDialog({
      title: ahead ? 'Declare war when your turn comes?' : 'Declare war?',
      html: `<p>${decls.map(d => `<strong>${esc(nm(d.by))}</strong> → <strong>${esc(nm(d.target))}</strong>`).join('<br>')}</p>
        <p>${wp ? 'War Preparations pays for all of it.' : `Cost ${cost} CP, paid with ${paid} CP.`}</p>
        ${over > 0 ? `<p><strong>${over} CP of the cards chosen are lost.</strong></p>` : ''}<p>${ahead ? 'Until then you may cancel it or change it.' : 'It cannot be undone.'}</p>`,
      options: [{ label: ahead ? 'Leave it decided' : 'Declare war', value: 'yes', primary: true }],
    });
    if (v !== 'yes') return;
    const body = { decls, pay_ids: pays.map(x => +x.value) };
    if (ahead) planIt(body); else act('declare', body);
  });
  qs('.tmd-nodow', sec)?.addEventListener('click', () => (ahead ? planIt({ none: true }) : act('declare', { decls: [] })));
  sec.querySelectorAll('.tmd-join').forEach(b => b.addEventListener('click', () => act('muslim-join', { yes: b.dataset.y === '1' })));
  sec.querySelectorAll('.tmd-int').forEach(b => b.addEventListener('click', () => act('intervene', { yes: b.dataset.y === '1' })));
  qs('.tmd-senlis', sec)?.addEventListener('click', () => openSenlisModal(game));
  qs('.tmd-barcelona', sec)?.addEventListener('click', () => openBarcelonaModal(game, 'a'));
  qs('.tmd-skipall', sec)?.addEventListener('click', async () => {
    if (!confirm('Close the Ransom and War Segments for this turn (done by hand)?')) return;
    try { await CastleAPI.tmDiplomacyAct(game.id, 'skip', {}, null); await loadGameDetail(game.id); } catch (e) { err(e); }
  });
}

// ── TM-074 Espionage, played in the Headline Phase before the reveal ─────────
// (the moderator's ruling of 17 Dec 2026: no "ready" step, no question in the Diplomacy Phase)
async function renderTmEspionage(game) {
  const sec = qs('#tm-esp-section');
  if (!sec) return;
  if (game.game_type_code !== 'tm' || game.status !== 'active') { sec.hidden = true; sec.innerHTML = ''; return; }
  const me = activeFaction && activeFaction !== 'moderator' ? activeFaction : null;
  let v;
  try { v = await CastleAPI.tmEspionage(game.id, me); } catch { sec.hidden = true; return; }
  const P = (f) => _tmFacName(f);
  const pub = v.public;
  let h = '';
  if (v.can_play) {
    h += `<div class="tms-wpbox text-sm"><strong>🕵️ Espionage</strong> <span class="text-xs text-muted">(only you see this)</span>: you may play it now, before the Headlines are revealed. You see an opponent's hand, keep one card (not a Home card) and give him Espionage, which he may then play only for CP in his first impulse or as the support card of his headline. Your Headline and his, if already chosen, go back to your hands and you both choose again.
      <div class="tm-resp-row" style="margin-top:.3rem">Against <select class="tme-target">${v.can_play.opponents.map(f => `<option value="${esc(f)}">${esc(P(f))}</option>`).join('')}</select>
      <button class="btn-primary btn-sm tme-play">Play Espionage</button></div></div>`;
  }
  if (pub && pub.stage === 'pick') {
    h += `<div class="section-title" style="border-color:var(--accent)">🕵️ Espionage</div>
      <p class="text-sm"><strong>${esc(P(pub.by))}</strong> plays Espionage on <strong>${esc(P(pub.target))}</strong>: ${esc(P(pub.by))} looks at ${esc(P(pub.target))}'s hand and keeps one card; ${esc(P(pub.target))} receives Espionage. Both choose their Headline afterwards.</p>`;
    if (v.hand) h += `<div class="text-sm" style="margin-top:.3rem"><strong>${esc(P(pub.target))}'s hand: pick the card you keep</strong></div>`
      + v.hand.map(c => `<div class="tm-resp-row text-sm"><button class="btn-secondary btn-sm tme-pick" data-id="${c.id}" ${c.home ? 'disabled title="Home cards cannot be taken"' : ''}>Take</button> ${esc(c.name)} <span class="text-xs text-muted">(${esc(c.nid)} · ${c.cp} CP${c.home ? ' · Home card' : ''})</span></div>`).join('')
      + (v.hand.every(c => c.home) ? `<p class="text-sm">Nothing in that hand can be taken. <button class="btn-primary btn-sm tme-pick" data-id="">Close: no exchange</button></p>` : '');
  } else if (pub && pub.stage === 'done' && v.open) {
    h += `<div class="tms-wpbox text-sm">🕵️ <strong>${esc(P(pub.by))}</strong> played Espionage on <strong>${esc(P(pub.target))}</strong>. Anyone may still change his Headline and Support until everyone has submitted.</div>`;
  }
  if (v.forced) h += `<div class="tms-wpbox text-sm">🕵️ <strong>The Espionage you received</strong>: play it for CP in your first impulse, or as the support card of your headline. It can never be played as an event.</div>`;
  if (!h) { sec.hidden = true; sec.innerHTML = ''; return; }
  sec.hidden = false;
  sec.innerHTML = `<div class="panel">${h}<p class="error-msg tme-err"></p></div>`;
  const err = (e) => { const x = qs('.tme-err', sec); if (x) x.textContent = e.message || String(e); };
  qs('.tme-play', sec)?.addEventListener('click', async (ev) => {
    const b = ev.currentTarget;
    const target = qs('.tme-target', sec).value;
    if (b.disabled || !confirm(`Play Espionage on ${P(target)}? Everyone will see it.`)) return;
    b.disabled = true;
    try { await CastleAPI.tmEspionageAct(game.id, 'play', { target }, me); await loadGameDetail(game.id); }
    catch (e) { b.disabled = false; err(e); }
  });
  sec.querySelectorAll('.tme-pick').forEach(b => b.addEventListener('click', async () => {
    if (b.dataset.id && !confirm('Keep this card and give Espionage away?')) return;
    try { await CastleAPI.tmEspionageAct(game.id, 'pick', { card_id: b.dataset.id ? +b.dataset.id : null }, me); await loadGameDetail(game.id); }
    catch (e) { err(e); }
  }));
}

// ── TM Spring Phase: Naval Escort and Troop Deployment (10) ─────────────────
// What the map's radial menu needs to deploy from the map (tm-map.js openSpringRadial): the
// server's view of the Spring and hooks that fill and confirm this same form, so a player
// may deploy from the map or from here, as he likes (the moderator, 18 Dec 2026).
let _tmSpringView = null;
// What the player has set in each deployment, kept across redraws: the page reloads
// whenever someone else acts, and a leader unticked used to come back ticked (a player
// on 18 Dec 2026 could not leave the Lion of the Seas behind)
const _tmSpringDraft = {};
async function renderTmSpring(game) {
  const sec = qs('#tm-spring-section');
  if (!sec) return;
  if (game.game_type_code !== 'tm' || game.status !== 'active') { sec.hidden = true; sec.innerHTML = ''; _tmSpringView = null; return; }
  let v;
  try { v = await CastleAPI.tmSpring(game.id, activeFaction && activeFaction !== 'moderator' ? activeFaction : null); } catch { sec.hidden = true; _tmSpringView = null; return; }
  if (!v || !v.stage || v.stage === 'done') { sec.hidden = true; sec.innerHTML = ''; _tmSpringView = null; return; }
  const me = activeFaction, isMod = me === 'moderator';
  const chip = (txt, st) => `<span class="tm-chip ${st}">${txt}</span>`;
  const pl = (p) => _tmFacName(p);
  // before his turn: the same forms, decided ahead (castle/tm_plans.py); from the Headline Phase on
  const ahead = v.ahead || {}, plans = v.my_plans || {}, early = v.stage === 'headlines';
  const alive = (k) => (plans[k] && plans[k].dropped == null ? plans[k] : null);
  const nav = v.naval || ahead.naval, tro = v.troops || ahead.troops;      // never both his turn and ahead: each is one or the other
  const navForm = (o, late) => `<div class="tm-row text-sm">Squadron from <select class="tms-from">${o.out.map(x => `<option value="${esc(x.id)}" data-k="out">${esc(x.name)}</option>`).join('')}${o.back.map(x => `<option value="${esc(x.id)}" data-k="back">${esc(x.name)}</option>`).join('')}</select>
      to <select class="tms-to"></select></div>
      <div style="display:flex;gap:.35rem;margin-top:.35rem"><button class="btn-primary btn-sm tms-nav">${late ? 'Leave it decided' : 'Move it'}</button><button class="btn-secondary btn-sm tms-nonav">No escort</button></div>`;
  const troForm = (rows, late) => rows.map((row, ri) => `<div class="tm-step" style="padding:.4rem .5rem;margin:.3rem 0" data-ri="${ri}"><div class="text-sm"><strong>${esc(row.name)}</strong>${row.war_prep ? ' <span class="tm-chip now">War Preparations</span>' : ''}</div>
        ${row.keys.length ? `<div class="tm-row text-sm">From <select class="tms-key">${row.keys.map((k, ki) => `<option value="${ki}">${esc(k.name)}</option>`).join('')}</select></div>
        <div class="tms-items"></div>
        <div class="tm-row text-sm">To <select class="tms-dest"></select> <span class="text-xs text-muted">(* crosses a Sea Zone)</span></div>` : '<p class="text-sm text-muted">No troops left to deploy.</p>'}
        ${row.keys.length ? `<label class="text-sm" style="display:block;margin-top:.25rem"><input type="checkbox" class="tms-skip"> No deployment for ${esc(row.name)}</label>` : ''}</div>`).join('')
    + `${rows.length > 1 ? `<p class="text-xs text-muted">Your deployments are simultaneous: set them all, then confirm. Troops that arrive with one cannot leave again with the other; those already at a key can.</p>` : ''}
      <button class="btn-primary btn-sm tms-confirm">${late ? 'Leave it decided' : rows.length > 1 ? 'Confirm my deployments' : 'Confirm'}</button>`;
  const placeName = (id) => { for (const r of tro || []) for (const k of r.keys) { if (k.id === id) return k.name; const d = k.dests.find(x => x.id === id); if (d) return d.name; } return id; };
  const navText = (p) => p.none ? 'no naval escort.' : (() => { const all = [...nav.out, ...nav.back, ...nav.oceans, ...nav.ports], n = (id) => esc((all.find(x => x.id === id) || {}).name || id); return `a squadron from ${n(p.frm)} to ${n(p.to)}.`; })();
  const troText = (p) => p.none ? 'no deployment.' : (p.plans || []).filter(x => !x.skip).map(x => {
    const row = tro.find(r => r.power === x.power), cl = row?.keys.find(k => k.id === x.origin)?.classes || [];
    const n = Object.entries(x.units || {}).map(([c, k]) => `${k} ${esc((cl.find(y => y.cls === c) || {}).label || c)}`).join(', ');
    return `${esc(row ? row.name : x.power)}: ${esc(placeName(x.origin))} → ${esc(placeName(x.dest))}${n ? ` (${n})` : ''}`; }).join(' · ');
  const aheadBox = () => {
    if (!ahead.naval && !ahead.troops) return '';
    const part = (k, title, text, quick, form) => `<div style="margin-top:.45rem"><div class="text-sm"><strong>${title}</strong></div>${_tmPlanNote(plans[k], alive(k) ? text(alive(k)) : '', k)}
      ${alive(k) && alive(k).none ? '' : quick}<details class="tm-plan-fold" data-plan-fold="${game.id}:${k}"${_tmPlanOpen.get(`${game.id}:${k}`) ? ' open' : ''}><summary class="text-sm">${alive(k) ? 'Change it' : k === 'naval' ? 'Or move a squadron…' : 'Or deploy…'}</summary>${form()}</details></div>`;
    return `<div class="tms-wpbox tm-plan-box"><div class="text-sm"><strong>🕒 Decide it now, before your turn</strong></div>
      <div class="text-xs text-muted" style="margin:.15rem 0 .1rem">${_TM_PLAN_WHY}</div>
      ${ahead.naval ? part('naval', 'Naval Escort', navText, `<button class="${alive('naval') ? 'btn-secondary' : 'btn-primary'} btn-sm tms-ahead-none" data-k="naval">I send no escort</button>`, () => navForm(ahead.naval, true)) : ''}
      ${ahead.troops ? part('troops', 'Troop Deployment', troText, `<button class="${alive('troops') ? 'btn-secondary' : 'btn-primary'} btn-sm tms-ahead-none" data-k="troops">No deployment this Spring</button>`, () => troForm(ahead.troops, true)) : ''}</div>`;
  };
  let h = early ? '<div class="section-title" style="border-color:var(--accent)">🌱 After the Headlines: your Spring Phase (10)</div>' : `<div class="section-title" style="border-color:var(--accent)">🌱 Spring Phase, Turn ${v.turn}: Naval Escort and Troop Deployment</div>
    <div style="display:flex;gap:.3rem;flex-wrap:wrap;margin:.2rem 0 .4rem">${chip('Headlines ✓', 'done')}${chip('Naval Escort', v.stage === 'naval' ? 'now' : 'done')}${chip('Troop Deployment', v.stage === 'troops' ? 'now' : 'later')}${chip('Then: Action Phase', 'later')}</div>
    <div class="text-xs text-muted" style="margin-bottom:.35rem">One player after another, in impulse order. ${v.stage === 'naval'
      ? 'Naval Escort: a power with an explored Ocean Zone may send one squadron from a home port to it, or bring one back to a home port, with no Navigation Check.'
      : 'Troop Deployment: each major power with a home key may move one formation from a home key to a friendly-controlled space, free: friendly spaces all the way, no unrest, plague or pass, at most one Sea Zone crossed port to port with five units at most, siege artillery included. CASTLE lists only the places it can reach. A leader who commands two powers may take units of both. War Preparations, if you hold it, is played here first.'}</div>
    <div style="display:flex;gap:.3rem;flex-wrap:wrap;margin-bottom:.4rem">${(v.order || []).map(p => chip(esc(pl(p)), p === v.current ? 'now' : 'later')).join('')}</div>`;
  if (!early && (alive('naval') == null && plans.naval && v.naval)) h += _tmPlanNote(plans.naval, '', 'naval');
  if (!early && (alive('troops') == null && plans.troops && v.troops)) h += _tmPlanNote(plans.troops, '', 'troops');
  if (early) { /* only what may be decided ahead */ } else if (v.current !== me || (!v.naval && !v.troops && !v.plague)) {
    h += `<p class="text-sm text-muted">Waiting for ${esc(pl(v.current))}. The Action Phase starts when everyone has deployed.</p>`;
  } else if (v.naval) {
    h += navForm(v.naval, false);
  } else if (v.plague) {
    v.plague.forEach(r => {
      h += `<div class="tm-step tms-pl" style="padding:.4rem .5rem;margin:.3rem 0" data-power="${esc(r.power)}"><div class="text-sm">☠️ <strong>${esc(r.name)}</strong>: the Plague in ${esc(r.place)} takes ${r.hits} of the units that leave (13.1). Choose which:</div>
        ${r.units.map(u => `<div class="tm-resp-row"><select class="tms-pln" data-cls="${esc(u.cls)}">${Array.from({ length: Math.min(u.n, r.hits) + 1 }, (_, n) => `<option value="${n}">${n}</option>`).join('')}</select> of ${u.n} ${esc(u.label)}</div>`).join('')}</div>`;
    });
    h += '<button class="btn-primary btn-sm tms-plgo">Lose these and move on</button>';
  } else if (v.troops) {
    if (v.war_prep) h += `<div class="tms-wpbox"><div class="text-sm"><strong>War Preparations</strong> is in your hand. Play it first: 1 regular on a key you control, then one deployment may cross passes, take more than 5 units by sea and cross a Sea Zone with other powers' fleets; then you draw 1 card.</div>
      <div class="text-xs" style="margin-top:.25rem">${v.war_prep.keys.length ? `Regular in <select class="tms-wpkey">${v.war_prep.keys.map(k => `<option value="${esc(k.id)}">${esc(k.name)} (${esc(k.power)})</option>`).join('')}</select>` : 'No key of yours is free of Unrest and Plague: no regular'}
      · for the deployment of <select class="tms-wppow">${v.war_prep.powers.map(p => `<option value="${esc(p.id)}">${esc(p.name)}</option>`).join('')}</select>
      <button class="btn-secondary btn-sm tms-wpplay">Play War Preparations</button></div></div>`;
    h += troForm(v.troops, false);
  }
  h += aheadBox();
  if (me === 'france' && v.current === 'france' && _tmBarcelonaOpen(game)) h += `<div style="margin-top:.5rem"><button class="btn-secondary btn-sm tms-barcelona" title="21.7 (c): give Spain two cards, or a random resource and a card">✒ Sign the Treaty of Barcelona (cards to Spain)…</button></div>`;
  if (isMod && !early) h += `<div style="margin-top:.5rem"><button class="btn-ghost btn-sm tms-skipall">Moderator: close by hand</button></div>`;
  h += '<p class="error-msg tms-err"></p>';
  sec.hidden = false;
  sec.innerHTML = `<div class="panel">${h}</div>`;
  const err = (e) => { const x = qs('.tms-err', sec); if (x) x.textContent = e.message || String(e); };
  const act = async (what, body) => {
    sec.querySelectorAll('button').forEach(b => b.disabled = true);
    try { await CastleAPI.tmSpringAct(game.id, what, body, me); await loadGameDetail(game.id); }
    catch (e) { err(e); sec.querySelectorAll('button').forEach(b => b.disabled = false); }
  };
  const planIt = async (what, body) => {
    sec.querySelectorAll('button').forEach(b => b.disabled = true);
    try { await CastleAPI.tmPlan(game.id, { what, ...body }, me); _tmPlanOpen.delete(`${game.id}:${what}`); await loadGameDetail(game.id); }
    catch (e) { err(e); sec.querySelectorAll('button').forEach(b => b.disabled = false); }
  };
  _tmPlanWire(sec, game, err);
  sec.querySelectorAll('.tms-ahead-none').forEach(b => b.addEventListener('click', () => planIt(b.dataset.k, { none: true })));
  if (nav) {
    const from = qs('.tms-from', sec), to = qs('.tms-to', sec);
    const fill = () => {
      const k = from.selectedOptions[0]?.dataset.k;
      to.innerHTML = (k === 'back' ? nav.ports : nav.oceans).map(x => `<option value="${esc(x.id)}">${esc(x.name)}</option>`).join('');
    };
    from?.addEventListener('change', fill); if (from) fill();
    qs('.tms-nav', sec)?.addEventListener('click', () => (v.naval ? act('naval', { frm: from.value, to: to.value }) : planIt('naval', { frm: from.value, to: to.value })));
    qs('.tms-nonav', sec)?.addEventListener('click', () => (v.naval ? act('naval', {}) : planIt('naval', { none: true })));
  }
  qs('.tms-wpplay', sec)?.addEventListener('click', () => act('deploy', { war_prep: true, power: qs('.tms-wppow', sec).value, wp_key: qs('.tms-wpkey', sec)?.value }));
  qs('.tms-plgo', sec)?.addEventListener('click', () => act('deploy', { losses: Object.fromEntries([...sec.querySelectorAll('.tms-pl')].map(b =>
    [b.dataset.power, [...b.querySelectorAll('.tms-pln')].map(x => ({ cls: x.dataset.cls, n: +x.value })).filter(x => x.n)])) }));
  const collect = [];
  if (tro) sec.querySelectorAll('.tm-step[data-ri]').forEach(box => {
    const row = tro[+box.dataset.ri];
    if (!row.keys.length) { collect.push(() => ({ power: row.power, skip: true })); return; }
    const keySel = qs('.tms-key', box), itemsBox = qs('.tms-items', box), destSel = qs('.tms-dest', box);
    const key = () => row.keys[+keySel.value];
    const refreshDest = () => {
      const k = key();
      const n = [...itemsBox.querySelectorAll('.tms-n')].reduce((a, x) => a + (+x.value || 0), 0);
      const land = new Set(k.land_only);
      // 9.4, 20.1: the powers picked that may not enter every space (Beltranejos, Catalonia, Moriscos, Gibraltar)
      const only = Object.entries(k.dests_of || {}).filter(([pw]) => [...itemsBox.querySelectorAll('.tms-n')].some(x => +x.value > 0 && x.dataset.cls.startsWith(pw + '|'))).map(([, ds]) => new Set(ds));
      const list = k.dests.filter(d => (row.war_prep || n <= 5 || land.has(d.id)) && only.every(o => o.has(d.id)));
      const keep = destSel.value;
      destSel.innerHTML = list.map(d => `<option value="${esc(d.id)}">${esc(d.name)}${d.sea && !(land.has(d.id)) ? ' *' : ''}</option>`).join('')
        || '<option value="">(nowhere to go)</option>';
      if (list.some(d => d.id === keep)) destSel.value = keep;
    };
    const fillItems = () => {
      const k = key();
      itemsBox.innerHTML = k.classes.map(c => `<div class="tm-resp-row"><select class="tms-n" data-cls="${esc(c.cls)}">${[0, ...c.options].map(n =>
          `<option value="${n}" ${n === (c.needs_multi ? 0 : c.avail) ? 'selected' : ''}>${n}</option>`).join('')}</select> of ${c.avail} ${esc(c.label)}${c.avail < c.total ? ` <span class="text-xs text-muted">(${c.total - c.avail} arrived this Spring: they stay)</span>` : ''}${c.needs_multi ? ' <span class="text-xs text-muted">(only with a leader who commands both powers)</span>' : ''}${c.options.length < c.avail ? ` <span class="text-xs text-muted">(other amounts need counters the pool lacks)</span>` : ''}</div>`).join('')
        + k.leaders.map(l => `<label class="tm-resp-row"><input type="checkbox" class="tms-ld" value="${esc(l.id)}" checked> ${esc(l.label)}</label>`).join('')
        + (k.plague ? '<div class="text-xs text-muted">☠️ Plague here: each unit that leaves rolls a die and is lost on 1–3; each leader goes to the Turn Track on 1–2 (13.1).</div>' : '');
      itemsBox.querySelectorAll('.tms-n, .tms-ld').forEach(c => c.addEventListener('change', refreshDest));
      refreshDest();
    };
    keySel.addEventListener('change', fillItems); fillItems();
    const skip = qs('.tms-skip', box);
    skip.addEventListener('change', () => { box.querySelectorAll('.tms-key, .tms-n, .tms-ld, .tms-dest').forEach(x => { x.disabled = skip.checked; }); });
    // the draft: saved on every change, put back after a redraw
    const dk = `${game.id}:${v.turn}:${row.power}`;
    const save = () => {
      _tmSpringDraft[dk] = { key: key().id, skip: skip.checked, dest: destSel.value,
        n: Object.fromEntries([...itemsBox.querySelectorAll('.tms-n')].map(x => [x.dataset.cls, x.value])),
        ld: Object.fromEntries([...itemsBox.querySelectorAll('.tms-ld')].map(x => [x.value, x.checked])) };
    };
    const dr = _tmSpringDraft[dk];
    // nothing moves unless its player says so (it began with every unit and the first place chosen)
    if (!dr) { skip.checked = true; skip.dispatchEvent(new Event('change')); }
    if (dr) {
      const ki = row.keys.findIndex(k => k.id === dr.key);
      if (ki >= 0 && String(ki) !== keySel.value) { keySel.value = String(ki); fillItems(); }
      if (ki >= 0) {
        itemsBox.querySelectorAll('.tms-n').forEach(x => { if (dr.n[x.dataset.cls] != null && [...x.options].some(o => o.value === dr.n[x.dataset.cls])) x.value = dr.n[x.dataset.cls]; });
        itemsBox.querySelectorAll('.tms-ld').forEach(x => { if (dr.ld[x.value] != null) x.checked = dr.ld[x.value]; });
        refreshDest();
        if ([...destSel.options].some(o => o.value === dr.dest)) destSel.value = dr.dest;
      }
      if (dr.skip && !skip.checked) { skip.checked = true; skip.dispatchEvent(new Event('change')); }
    }
    box.addEventListener('change', save);
    collect.push(() => {
      if (skip.checked) return { power: row.power, skip: true };
      const units = {};
      itemsBox.querySelectorAll('.tms-n').forEach(x => { if (+x.value > 0) units[x.dataset.cls] = +x.value; });
      return { power: row.power, origin: key().id, units,
        leaders: [...itemsBox.querySelectorAll('.tms-ld:checked')].map(x => x.value), dest: destSel.value };
    });
  });
  qs('.tms-confirm', sec)?.addEventListener('click', () => (v.troops ? act('deploy', { plans: collect.map(f => f()) }) : planIt('troops', { plans: collect.map(f => f()) })));
  const boxOf = (power) => [...sec.querySelectorAll('.tm-step[data-ri]')].find(b => v.troops[+b.dataset.ri]?.power === power);
  _tmSpringView = (v.current === me && (v.naval || v.troops)) ? {
    v, me,
    // the deployment of one power from a key to a place, set in the form above (all its units and leaders)
    setTroop: (power, keyId, destId) => {
      const box = boxOf(power), row = box && v.troops[+box.dataset.ri];
      if (!row) return 'No such deployment';
      const ki = row.keys.findIndex(k => k.id === keyId);
      if (ki < 0) return 'Not one of its home keys';
      const skip = qs('.tms-skip', box);
      if (skip && skip.checked) { skip.checked = false; skip.dispatchEvent(new Event('change')); }
      const ks = qs('.tms-key', box); ks.value = String(ki); ks.dispatchEvent(new Event('change'));
      const ds = qs('.tms-dest', box);
      if (![...ds.options].some(o => o.value === destId)) return 'It cannot go there with these units (by sea, five units at most): adjust them above';
      ds.value = destId; ds.dispatchEvent(new Event('change', { bubbles: true }));
      box.classList.add('tms-flash'); setTimeout(() => box.classList.remove('tms-flash'), 1200);
      return null;
    },
    // what the form above would do for a power now, in words
    plan: (power) => {
      const box = boxOf(power), row = box && v.troops[+box.dataset.ri];
      if (!row) return '';
      if (!row.keys.length || qs('.tms-skip', box)?.checked) return `${row.name}: no deployment`;
      const k = row.keys[+qs('.tms-key', box).value], d = qs('.tms-dest', box).selectedOptions[0];
      return `${row.name}: ${k.name} → ${d ? d.text.replace(/ \*$/, '') : '(nowhere)'}`;
    },
    skip: (power) => { const box = boxOf(power), x = box && qs('.tms-skip', box); if (x && !x.checked) { x.checked = true; x.dispatchEvent(new Event('change', { bubbles: true })); } },
    confirm: () => qs('.tms-confirm', sec)?.click(),
    naval: (frm, to) => act('naval', frm ? { frm, to } : {}),
    show: () => sec.scrollIntoView({ behavior: 'smooth', block: 'start' }),
  } : null;
  qs('.tms-barcelona', sec)?.addEventListener('click', () => openBarcelonaModal(game, 'c'));
  qs('.tms-skipall', sec)?.addEventListener('click', async () => {
    if (!confirm('Close the Spring deployments for this turn (done by hand)?')) return;
    try { await CastleAPI.tmSpringAct(game.id, 'skip', {}, null); await loadGameDetail(game.id); } catch (e) { err(e); }
  });
}

// ── TM conditional succession (e.g. TM-025 Boabdil) ─────────────────────────

function renderConditionalSuccessionBanner(pending) {
  document.getElementById('cs-banner')?.remove();
  const banner = el('div', 'panel mb');
  banner.id = 'cs-banner';
  banner.style.cssText = 'border:1px solid var(--warning);background:rgba(240,165,0,.07)';
  const card = esc(pending.card_natural_id || '?');
  const fac  = (pending.faction || '').toUpperCase();
  banner.innerHTML = `
    <div class="section-title" style="color:var(--warning);border-bottom:none;margin-bottom:.25rem">👑 Conditional succession</div>
    <p class="text-sm"><strong>${card}</strong> was played — waiting for ${esc(fac)} to confirm whether the card's conditions are met before the ruler changes.</p>`;
  qs('#info-section')?.prepend(banner);
}

async function openConditionalSuccessionModal(pending) {
  document.getElementById('cs-modal')?.remove();
  const card = esc(pending.card_natural_id || '?');
  const fac  = (pending.faction || '').toUpperCase();
  const overlay = el('div', 'overlay');
  overlay.id = 'cs-modal';
  const box = el('div', 'overlay-box');
  box.style.maxWidth = '500px';
  box.innerHTML = `
    <div class="overlay-header"><h3>👑 Conditional succession — ${esc(fac)}</h3></div>
    <p class="text-sm"><strong>${card}</strong> was played as event. Are its stated conditions currently met on the board?</p>
    <p class="text-muted text-xs">If Yes, the new ruler takes over immediately. If No, the ruler doesn't change (the card resolved as event but the succession requires the board condition).</p>
    <div class="flex gap-sm flex-wrap" style="margin-top:.75rem">
      <button class="btn-primary btn-sm" id="cs-yes">Yes — apply succession</button>
      <button class="btn-secondary btn-sm" id="cs-no">No — condition not met</button>
    </div>
    <p class="error-msg" id="cs-error" style="margin-top:.5rem"></p>`;
  overlay.appendChild(box);
  document.body.appendChild(overlay);
  const errEl = qs('#cs-error', box);
  async function respond(decision) {
    box.querySelectorAll('button').forEach(b => b.disabled = true);
    try {
      await CastleAPI.tmConditionalSuccession(currentGameId, decision, activeFaction);
      overlay.remove();
      await loadGameDetail(currentGameId);
    } catch (err) {
      errEl.textContent = err.message;
      box.querySelectorAll('button').forEach(b => b.disabled = false);
    }
  }
  qs('#cs-yes', box)?.addEventListener('click', () => respond('yes'));
  qs('#cs-no', box)?.addEventListener('click',  () => respond('no'));
}

// ── Add moderator modal ──────────────────────────────────────────────────────
function openAddModeratorModal(game, opts = {}) {
  // On the steward path the game's own players are not eligible.
  const excluded = new Set(opts.excludePlayers
    ? game.players.filter(p => p.faction && p.faction !== 'moderator').map(p => p.user_id) : []);
  const overlay = el('div', 'overlay');
  const box = el('div', 'overlay-box');
  box.style.maxWidth = '380px';
  box.innerHTML = `
    <div class="overlay-header">
      <h3>Add moderator</h3>
      <button class="btn-ghost btn-sm" id="close-add-mod">✕</button>
    </div>
    <p class="text-muted text-sm">Pick the user who will moderate this game. They will be added to the table as the moderator.</p>
    <div class="form-group mt">
      <label>Search user</label>
      <div class="user-search-wrap">
        <input type="text" id="add-mod-search" placeholder="Type a name…" autocomplete="off" />
        <div class="user-search-result hidden" id="add-mod-results"></div>
      </div>
    </div>
    <p class="error-msg" id="add-mod-error"></p>`;
  overlay.appendChild(box);
  document.body.appendChild(overlay);

  qs('#close-add-mod', box).addEventListener('click', () => overlay.remove());
  overlay.addEventListener('click', (e) => { if (e.target === overlay) overlay.remove(); });

  const searchInput = qs('#add-mod-search', box);
  const results = qs('#add-mod-results', box);
  let searchTimer;
  searchInput.addEventListener('input', () => {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(async () => {
      const q = searchInput.value.trim();
      if (!q) { results.classList.add('hidden'); return; }
      const users = (await CastleAPI.searchUsers(q)).filter(u => !excluded.has(u.id));
      results.innerHTML = users.map(u =>
        `<div class="user-search-item" data-id="${u.id}" data-name="${esc(u.display_name)}">${esc(u.display_name)}</div>`
      ).join('') || '<div class="user-search-item text-muted">No results</div>';
      results.classList.remove('hidden');
      results.querySelectorAll('[data-id]').forEach(item => {
        item.addEventListener('click', async () => {
          const userId = +item.dataset.id;
          const name = item.dataset.name;
          if (!confirm(`Add "${name}" as the moderator of this game? This cannot be undone from the UI.`)) return;
          try {
            await CastleAPI.addModerator(currentGameId, userId);
            overlay.remove();
            await loadGameDetail(currentGameId);
          } catch (err) { qs('#add-mod-error', box).textContent = err.message; }
        });
      });
    }, 250);
  });
}

// ── Journal / log ─────────────────────────────────────────────────────────────
// What happened since your last visit, in another colour (the owner, 21 Dec 2026): the
// journal lines after the last one this browser showed you, kept for the whole visit.
// A visit begins when the game opens or the tab comes back into sight; the lines that
// arrive while you watch are not marked. Kept per game, in this browser only.
const _seen = { gid: null, from: 0, to: 0, reset: false };
document.addEventListener('visibilitychange', () => { if (!document.hidden) _seen.reset = true; });
function _seenWindow(entries) {
  const key = `castle-seen-${currentGameId}`;
  const max = entries.reduce((m, e) => Math.max(m, e.sequence_number || 0), 0);
  if (document.hidden) return _seen;
  if (_seen.gid !== currentGameId || _seen.reset) {
    let stored = null;
    try { stored = localStorage.getItem(key); } catch (_) { /* private mode */ }
    const from = stored === null ? max : +stored;
    // a new visit with nothing new keeps the marks of the one before (a quick look away)
    if (!(_seen.gid === currentGameId && from >= max)) Object.assign(_seen, { from, to: max });
    _seen.gid = currentGameId; _seen.reset = false;
  }
  try { localStorage.setItem(key, String(max)); } catch (_) { /* private mode */ }
  return _seen;
}
function _isNewLine(seq) { return seq > _seen.from && seq <= _seen.to; }
function _newCount(lines) { return lines.filter(e => _isNewLine(e.sequence_number) && !_isMine(e)).length; }
function _isMine(e) { return !!(currentUser && e.user_id === currentUser.id); }
function _newBadge(logDiv, lines) {
  const n = _newCount(lines);
  const t = qs('.section-title', logDiv);
  if (!n || !t) return;
  t.insertAdjacentHTML('beforeend', ` <span class="log-new-badge" title="Lines marked in colour: what happened since you last looked">${n} new since your last visit</span>`);
}

function renderLog(entries) {
  const sec = qs('#log-section');
  // What is typed here and not sent yet stays (with the cursor): the journal is drawn again by many actions
  const drafts = sec.dataset.game !== String(currentGameId) ? [] : ['msg-input', 'dice-comment'].map(id => {
    const f = sec.querySelector(`#${id}`);
    return f && { id, value: f.value, on: f === document.activeElement, at: [f.selectionStart, f.selectionEnd] };
  }).filter(d => d && (d.value || d.on));
  sec.dataset.game = String(currentGameId);
  sec.innerHTML = '';

  // Message + dice section at top. In TM the server rolls every die of the rules
  // (verifiable, in the journal): the free dice roller stays only for the
  // moderator, as the way out by hand (12 Dec 2026)
  const _diceOff = currentGame?.game_type_code === 'tm'
    && !(currentGame.players || []).some(p => p.user_id === currentUser?.id && p.faction === 'moderator');
  // TM and IE (25 Dec 2026): the message, the dice and the journal in one panel; the message a line that
  // grows with what is written, and the dice folded where the server rolls the game's own (TM)
  const one = ['tm', 'ie'].includes(currentGame?.game_type_code);
  const _dice = `<div class="dice-form">
      <select id="dice-sides">
        ${[2,3,4,5,6,7,8].map(n => `<option value="${n}"${n===6?' selected':''}>${n}-sided</option>`).join('')}
      </select>
      <input type="number" id="dice-count" value="1" min="1" max="20" style="width:4rem" />
      <button class="btn-secondary btn-sm" id="dice-roll-btn">Roll!</button>
      <textarea id="dice-comment" placeholder="Comment…" rows="${one ? 1 : 2}" style="${one ? '' : 'flex-basis:100%;font-size:.9rem;padding:.5rem .7rem;resize:vertical;min-height:3rem'}"></textarea>
    </div>
    <div id="dice-result" class="dice-result"></div>`;
  const toolsDiv = el('div', 'panel');
  toolsDiv.classList.add(one ? 'tmj-panel' : 'mb');
  toolsDiv.innerHTML = one ? `
    <div class="tmj-top"><div class="section-title">Journal</div><div class="tmj-top-levels"></div></div>
    <div class="tmj-chat">
      <textarea id="msg-input" placeholder="Write a message…" aria-label="Write a message…" title="Enter sends it; Shift+Enter starts a new line" rows="1"></textarea>
      <button class="btn-primary btn-sm" id="msg-send-btn" title="Send message">Send</button>
    </div>
    <details class="tmj-dice"${_diceOff ? ' hidden' : ''}${_tmjDiceOpen ?? currentGame.game_type_code === 'ie' ? ' open' : ''}><summary>🎲 Dice Roller</summary>${_dice}</details>
    <div id="log-entries"></div>` : `
    <div class="section-title">Journal</div>
    <div class="form-group">
      <textarea id="msg-input" placeholder="Write a message…" rows="2" style="font-size:.82rem"></textarea>
    </div>
    <div class="flex gap-sm" style="margin-bottom:.75rem">
      <button class="btn-primary btn-sm" id="msg-send-btn">Send message</button>
    </div>
    <div${_diceOff ? ' hidden' : ''}><div class="section-title" style="margin-top:.5rem">Dice Roller</div>
    ${_dice}</div>`;
  sec.appendChild(toolsDiv);
  if (one) _tmjChat(toolsDiv);
  for (const d of drafts) {
    const f = qs(`#${d.id}`, toolsDiv);
    f.value = d.value;
    if (d.on) { f.focus({ preventScroll: true }); f.setSelectionRange(...d.at); }
    if (one) f.dispatchEvent(new Event('input'));       // as high as what it holds
  }
  // sent: out of the box at once (the journal may be drawn again meanwhile); back in it if it was not sent
  const put = (id, v) => { const f = document.getElementById(id); if (f && !f.value) f.value = v; };

  qs('#msg-send-btn', toolsDiv).addEventListener('click', async () => {
    const msg = qs('#msg-input', toolsDiv).value.trim();
    if (!msg) return;
    qs('#msg-input', toolsDiv).value = '';
    if (one) qs('#msg-input', toolsDiv).dispatchEvent(new Event('input'));
    try { await CastleAPI.postMessage(currentGameId, msg, activeFaction); }
    catch (err) { put('msg-input', msg); alert(err.message); return; }
    try { renderLog(await CastleAPI.getLog(currentGameId)); } catch (err) { alert(err.message); }
  });

  qs('#dice-roll-btn', toolsDiv).addEventListener('click', async () => {
    const sides   = parseInt(qs('#dice-sides', toolsDiv).value);
    const count   = parseInt(qs('#dice-count', toolsDiv).value) || 1;
    const comment = qs('#dice-comment', toolsDiv).value.trim();
    qs('#dice-comment', toolsDiv).value = '';
    let rolled = false;
    try {
      // Include the comment in the dup key: rolling several times with
      // different messages (e.g. "Pintor 1" then "Pintor 2") is normal and must
      // NOT warn — only an identical roll AND identical message does.
      const rr = await runRiskyAction(`dice:${count}d${sides}:${comment}:${activeFaction || ''}`,
        () => CastleAPI.rollDice(currentGameId, sides, count, comment, activeFaction || null),
        { label: `${count}d${sides}${comment ? ` — ${comment}` : ''}` });
      if (rr.skipped) { put('dice-comment', comment); return; }
      rolled = true;
      const result = rr.result;
      qs('#dice-result', toolsDiv).innerHTML =
        `<strong>${result.results.join(', ')}</strong> = <strong>${result.total}</strong>
         <span class="text-muted">(${count}d${sides}${comment ? ' — ' + esc(comment) : ''})</span>`;
      const log = await CastleAPI.getLog(currentGameId);
      renderLog(log);
      // the dice tray in the masthead shows this roll at once (IE, 22 Dec 2026)
      if (currentGame?.game_type_code === 'ie') renderTmDice(currentGame, CastleAPI, { force: true });
    } catch (err) { if (!rolled) put('dice-comment', comment); alert(err.message); }
  });

  // Log entries — show 5 most recent, expand for full log
  const logDiv = one ? toolsDiv : el('div', 'card');
  if (!one) {
    logDiv.innerHTML = `<div class="section-title">Recent Actions</div><div id="log-entries"></div>`;
    sec.appendChild(logDiv);
  }

  const container = qs('#log-entries', logDiv);
  const struck = _undoneSeqs(entries);
  const allDesc = [...entries].reverse().filter(_logWorthy); // most recent first
  _seenWindow(entries);
  if (one) {      // IE as TM (22 Dec 2026)
    _tmJournal(logDiv, entries, allDesc, buildLogEntryEl);
    _loadUndoInfo(entries);
    return;
  }
  _newBadge(logDiv, allDesc);
  if (!allDesc.length) {
    container.innerHTML = '<p class="text-muted text-sm">No actions yet.</p>';
    return;
  }

  function buildLogEntryEl(e) {
    const div = el('div', 'log-entry');
    const ts  = new Date(e.created_at).toLocaleString([], { month:'short', day:'numeric', hour:'2-digit', minute:'2-digit' });
    let content = '';
    if (e.action_type === 'message') {
      const faction = e.action_data.faction ? factionTag(e.action_data.faction) : `[${esc(e.user_name)}]`;
      const msgText = e.action_data.text || '';
      content = `${faction}${msgText ? `<div class="log-note">${esc(msgText)}</div>` : ''}`;
    } else if (e.action_type === 'dice_roll') {
      const roller = e.action_data.faction ? factionTag(e.action_data.faction) : `[${esc(e.user_name)}]`;
      const dice = `${e.action_data.count}d${e.action_data.sides}`;
      const results = e.action_data.results?.join(', ');
      const comment = e.action_data.comment ? `<div class="log-note">${esc(e.action_data.comment)}</div>` : '';
      content = `${roller} rolled ${dice}: ${results}.${comment}`;
    } else {
      content = formatLogEntry(e);
    }
    // TM: the CP of an action folded into its line (tm-journal.js foldCpLines)
    if (e._cp) content = e._cp.joins ? `${factionTag(e._cp.faction)}, part of the Naval Move under way (no further CP): ${content}`
      : `${factionTag(e._cp.faction)} spends ${e._cp.free ? 'no CP, a free' : `${e._cp.cp ?? '?'} CP,`} ${esc(e._cp.label || e._cp.action || 'an action')}: ${content}`;
    content = `${actionEmoji(e.action_type)} ${content}`;
    div.innerHTML = `
      <div class="log-meta"><span class="log-seq">T${e.turn_number}·#${e.sequence_number}</span><span class="log-time">${ts}</span></div>
      <div class="log-content">${content}</div>`;
    div.dataset.seq = e.sequence_number;
    if (_isNewLine(e.sequence_number) && !_isMine(e)) { div.classList.add('log-new'); div.title = 'New since your last visit'; }
    if (struck.has(e.sequence_number)) { div.classList.add('log-undone'); div.title = 'Undone by the moderator'; }
    _attachUndoButton(div, e.sequence_number);
    return div;
  }

  const preview = allDesc.slice(0, 5);
  for (const e of preview) container.appendChild(buildLogEntryEl(e));
  _loadUndoInfo(entries);

  if (allDesc.length > 5) {
    const expandBtn = el('button', 'btn-ghost btn-sm log-expand-btn');
    expandBtn.style.cssText = 'margin-top:.5rem;width:100%';
    expandBtn.textContent = `Show full log (${allDesc.length} entries)`;
    expandBtn.addEventListener('click', () => openFullLogModal(allDesc, buildLogEntryEl));
    logDiv.appendChild(expandBtn);
  }
}

// The message line of TM and IE: one line high, more as it is written; Enter sends it with a
// keyboard (on a phone Enter is a new line and the button sends), but not while an input
// method is choosing a character (Chinese).
let _tmjDiceOpen = null;      // the dice, opened or folded by hand in this visit
function _tmjChat(panel) {
  const box = qs('#msg-input', panel);
  const grow = () => { box.style.height = ''; if (box.value) box.style.height = `${Math.min(box.scrollHeight + 2, 160)}px`; };
  box.addEventListener('input', grow);
  box.addEventListener('keydown', (e) => {
    if (e.key !== 'Enter' || e.shiftKey || e.isComposing || window.matchMedia('(pointer:coarse)').matches) return;
    e.preventDefault();
    qs('#msg-send-btn', panel).click();
  });
  const dice = qs('.tmj-dice', panel);
  qs('summary', dice).addEventListener('click', () => { _tmjDiceOpen = !dice.open; });
}

// TM: the journal by detail level (Key, Normal, All) and by impulse, the impulse now
// open and the earlier ones folded (tm-journal.js; docs/CASTLE_FASE2_DISENO.md 52).
// The lines, the marks of what is new and the card images are the journal's own.
// IE has the same journal (ie-journal.js: its levels and its phases and impulses).
// what the others did, told on the map one impulse at a time (tm-replay.js)
// a resource in the hand: its own printed counter, by its face (tm-map.js resFace), else its back
function _resPic(c) {
  if (!['naval', 'caravan', 'treasure'].includes(c.card_type) || !/^TM-/.test(c.card_natural_id || '')) return '';
  const f = tmResFace(c);
  return `<img class="tm-dock-res" src="/castle/static/img/${f ? `tm-res/${f}.png?v=2` : `tm/marker_resource_${c.card_type === 'caravan' ? 'caravan' : 'naval'}.webp`}" alt="">`;
}
function _tmReplay(entries, isNew, struck) {
  const host = tmSpotHost();
  if (!host || !entries.length) return;
  setReplay({
    gameId: currentGameId, entries, isNew, isStruck: seq => struck.has(seq), lineHtml: formatLogEntry, host,
    summary: g => tmImpulseSummary(g, _tmTagCardsInLog), me: isObserver || activeFaction === 'moderator' ? null : activeFaction,
    label: { muslim: 'Muslim', portugal: 'Portugal', spain: 'Spain', france: 'France' }, low: tmSpotLow, color: { muslim: '#2e7d32', portugal: '#8e1f4f', spain: '#c9a227', france: '#1565c0' }, places: tmSpotPlaces(), show: tmSpot,
  });
}
function _tmJournal(logDiv, entries, allDesc, buildEl) {
  const gid = currentGameId;
  const struck = _undoneSeqs(entries);
  const ie = currentGame?.game_type_code === 'ie';
  const levelOf = ie ? IE_JOURNAL.levelOf : tmLogLevel;
  const oldestFirst = (ie ? foldIeCpLines : tmFoldCpLines)([...allDesc].reverse());     // one line per action (22 Dec 2026)
  const isNew = e => _isNewLine(e.sequence_number) && !_isMine(e);
  const draw = () => {
    if (gid !== currentGameId || !logDiv.isConnected) return;
    const level = tmJournalLevel(gid);
    const title = qs('.section-title', logDiv);
    title.textContent = 'Journal';
    const told = renderTmJournal(qs('#log-entries, #log-entries-obs', logDiv), oldestFirst, {
      gameId: gid, buildLine: buildEl, isNew, isStruck: seq => struck.has(seq),
      tagCard: (e, html) => (ie ? ieTagCard(e, html) : _tmTagCardsInLog(e, html)), onLevel: draw, ...(ie ? { scheme: IE_JOURNAL } : {}),
      levelsInto: qs('.tmj-top-levels', logDiv), me: isObserver || activeFaction === 'moderator' ? null : activeFaction, lineHtml: formatLogEntry,
    });
    // "Since your last visit" says it already when it is there
    if (!told) _newBadge(logDiv, allDesc.filter(e => levelOf(e.action_type) <= level));
  };
  if (!ie) _tmReplay(oldestFirst, isNew, struck);
  draw();
  if (allDesc.length) {
    const expandBtn = el('button', 'btn-ghost btn-sm log-expand-btn');
    expandBtn.style.cssText = 'margin-top:.5rem;width:100%';
    expandBtn.textContent = `Search the whole journal (${allDesc.length} entries)`;
    expandBtn.addEventListener('click', () => openFullLogModal(allDesc, buildEl));
    logDiv.appendChild(expandBtn);
  }
}

function openFullLogModal(allDesc, buildLogEntryEl) {
  const factions = [...new Set(allDesc.map(e => e.action_data?.faction).filter(Boolean))];
  // List factions in the game's impulse/turn order.
  const _facOrder = _turnOrderFor(currentGame);
  factions.sort((a, b) => {
    const ai = _facOrder.indexOf(a), bi = _facOrder.indexOf(b);
    return (ai < 0 ? 99 : ai) - (bi < 0 ? 99 : bi);
  });
  const turns = [...new Set(allDesc.map(e => e.turn_number).filter(n => n != null))].sort((a,b) => a - b);
  const ACTION_GROUPS = {
    'Cards': ['draw_card','play_ops','play_event','tm_hc_auto_discarded','auto_heal_orphan_card','discard_from_hand','give_card','random_discard','secret_discard_hc','retrieve_from_discard','card_returned_to_deck','resolve_active_event','home_card_dealt','pip_norman_pregame_card','cards_dealt','turn_cards_recap','initial_resource_dealt','initial_resource_unavailable','initial_naval_dealt','initial_naval_unavailable','tm_card_starts_active','tm_starts_active_missing','forced_card_played','tm_algiers_interrupt','boabdil_skipped','conditional_succession_pending','conditional_succession_declined','board_to_hand','take_to_hand','treasure_dealt','board_treasures_dealt','pt_board_dealt','pt_board_steal','pt_board_steal_loot','pt_board_discard','pt_board_discard_all','pt_board_fill','pt_board_refill','pt_board_end_turn_clear','pt_board_end_turn_refill','spain_protect_treasure','spain_unprotect_treasure','spain_board_distribute','spain_board_to_hand_random','spain_board_end_turn_to_hand','spain_board_end_turn_refill','treasure_added_to_board','loot_to_hand','loot_discard','loot_moved_to_faction','selim_ii_dealt','nostradamus_draw','nostradamus_pick','polish_election_started','polish_election_submission','polish_election_reveal_choice','polish_election_result','polish_election_resolved'],
    'Turn': ['turn_started','player_passed','player_unpass','tm_impulse_done','tm_impulse_extended','tm_action_phase_over','tm_passage_asked','tm_passage_answered','tm_impulse_gate','game_started','game_completed','admin_move_card','deck_reshuffled','ruler_succession'],
    'Headlines': ['headlines_phase_started','headlines_submission','headlines_revealed','headlines_rank1_bonus','headlines_rank2_dice','headlines_rank_played','headlines_rank4_prompt','headlines_minor_power_picked','headlines_phase_completed','headlines_phase_skipped','headlines_admin_tradeoff','headlines_advance_stale'],
    'Settlements': ['colony_owner_changed','colony_refill','colony_take_to_hand','colony_discard','colony_send_to_loot','caravan_send_to_hand','ocean_random_to_hand','ocean_random_discard','ocean_random_to_loot'],
    'Dice': ['dice_roll'],
    'Messages': ['message'],
    'Other': [],
  };
  // Imperial Elegy has no Headlines or Settlements; add its own groups.
  if (currentGame?.game_type_code === 'ie') {
    delete ACTION_GROUPS['Headlines'];
    delete ACTION_GROUPS['Settlements'];
    ACTION_GROUPS['National Goals'] = ['ng_decks_seeded', 'ng_drawn', 'ng_selected', 'ng_revealed', 'ng_unification_taken', 'ie_new_admin_unlocked', 'ie_card_removed'];
    ACTION_GROUPS['Sequence of play'] = ['ie_seq_phase', 'ie_seq_impulse', 'ie_seq_impulse_end', 'ie_seq_cp_spent', 'ie_recruit', 'ie_fleet', 'ie_fort', 'ie_ef', 'ie_seq_warning', 'ie_seq_action_over', 'ie_seq_mandatory_discarded', 'ie_seq_event_resolved', 'ie_seq_home_card', 'ie_seq_war_over', 'ie_seq_impulsive_ruler', 'ie_seq_switch', 'ie_influence', 'ie_move', 'ie_pacify', 'ie_passage', 'ie_war_move', 'ie_war_battle', 'ie_war_pass', 'ie_war_impulse', 'ie_war_jno', 'ie_war_end', 'ie_war_declare', 'ie_war_choice', 'ie_war_step', 'ie_war_over', 'ie_war_warning', 'ie_gw_crisis', 'ie_gw_step', 'ie_gw_choice', 'ie_gw_action', 'ie_gw_trench', 'ie_gw_surrender', 'ie_gw_over', 'ie_gw_warning'];
    ACTION_GROUPS['Great War'] = ['great_war_detonated', 'war_turn_started', 'great_war_discard', 'dual_monarchy_dealt'];
  }
  const overlay = el('div', 'overlay');
  const box = el('div', 'overlay-box');
  box.style.cssText = 'max-width:680px;max-height:90vh;display:flex;flex-direction:column';
  box.innerHTML = `
    <div class="overlay-header">
      <h3>Full Log (${allDesc.length})</h3>
      <button class="btn-ghost btn-sm" id="close-log-modal">✕</button>
    </div>
    <div class="flex gap-sm flex-wrap" style="padding:.5rem 0;border-bottom:1px solid var(--border);margin-bottom:.5rem">
      <input type="search" id="log-filter-search" placeholder="Search…" style="flex:1;min-width:140px;font-size:.82rem" />
      <select id="log-filter-turn" style="font-size:.78rem">
        <option value="">All turns</option>
        ${turns.map(t => `<option value="${t}">Turn ${t}</option>`).join('')}
      </select>
      <select id="log-filter-faction" style="font-size:.78rem">
        <option value="">All factions</option>
        ${factions.map(f => `<option value="${f}">${f.toUpperCase()}</option>`).join('')}
      </select>
      <select id="log-filter-type" style="font-size:.78rem">
        <option value="">All actions</option>
        ${Object.keys(ACTION_GROUPS).map(g => `<option value="${g}">${g}</option>`).join('')}
      </select>
    </div>
    <div id="log-modal-entries" style="overflow-y:auto;flex:1"></div>`;
  overlay.appendChild(box);
  document.body.appendChild(overlay);
  box.querySelector('#close-log-modal').addEventListener('click', () => overlay.remove());
  overlay.addEventListener('click', e => { if (e.target === overlay) overlay.remove(); });

  const entriesEl = qs('#log-modal-entries', box);
  function applyFilters() {
    const turnVal  = qs('#log-filter-turn', box).value;
    const facVal   = qs('#log-filter-faction', box).value;
    const typeVal  = qs('#log-filter-type', box).value;
    const searchVal = qs('#log-filter-search', box).value.trim().toLowerCase();
    const filtered = allDesc.filter(e => {
      if (turnVal && String(e.turn_number) !== turnVal) return false;
      if (facVal && e.action_data?.faction !== facVal) return false;
      if (typeVal && typeVal !== 'Other') {
        const group = ACTION_GROUPS[typeVal] || [];
        if (!group.includes(e.action_type)) return false;
      }
      return true;
    });
    entriesEl.innerHTML = '';
    let shown = 0;
    for (const e of filtered) {
      const node = buildLogEntryEl(e);
      if (searchVal && !node.textContent.toLowerCase().includes(searchVal)) continue;
      entriesEl.appendChild(node);
      shown++;
    }
    if (!shown) entriesEl.innerHTML = '<p class="text-muted text-sm" style="padding:.5rem">No entries match filters.</p>';
  }
  ['#log-filter-turn','#log-filter-faction','#log-filter-type'].forEach(sel => {
    qs(sel, box).addEventListener('change', applyFilters);
  });
  qs('#log-filter-search', box).addEventListener('input', applyFilters);
  applyFilters();
}

const ACTION_EMOJI = {
  dice_roll: '🎲',
  message: '💬',
  play_ops: '🎴',
  play_event: '🎴',
  give_card: '🤝',
  show_cards: '👁️',
  show_hand_public: '🃏',
  discard_from_hand: '🗑️',
  random_discard: '🗑️',
  secret_discard_hc: '🗑️',
  player_passed: '⏭️',
  tm_impulse_done: '✔',
  tm_action_phase_over: '⏹',
  player_unpass: '↩️',
  draw_card: '📥',
  card_returned_to_deck: '📤',
  retrieve_from_discard: '♻️',
  resolve_active_event: '⚖️',
  home_card_dealt: '🃏',
  cards_dealt: '🃏',
  card_entered_deck: '🃏',
  pip_norman_pregame_card: '🃏',
  initial_resource_dealt: '⚓',
  initial_resource_unavailable: '⚓',
  initial_naval_dealt: '⚓',
  initial_naval_unavailable: '⚓',
  tm_card_starts_active: '🚩',
  tm_starts_active_missing: '⚠️',
  forced_card_played: '⚡',
  tm_algiers_interrupt: '⛔',
  boabdil_skipped: '🚫',
  conditional_succession_pending: '👑',
  conditional_succession_declined: '👑',
  headlines_phase_started: '📰',
  headlines_submission: '📰',
  headlines_revealed: '📰',
  edict_phase_started: '⚖️',
  edict_submission: '⚖️',
  edict_revealed: '⚖️',
  edict_cancel: '🚫',
  edict_cancelled_skipped: '🚫',
  edict_discarded: '🗑️',
  edict_phase_completed: '⚖️',
  pip_civitate_resolved: '⚔️',
  pip_t1_announce: '🕊️',
  pip_t1_respond: '🕊️',
  pip_t1_diplo_done: '🕊️',
  pip_macedonian_started: '👑',
  pip_macedonian_commit: '🃏',
  pip_macedonian_rolled: '🎲',
  pip_macedonian_tie: '🎲',
  pip_macedonian_tiebreak: '👑',
  pip_macedonian_winner: '👑',
  pip_court_intrigues: '🎭',
  pip_macedonian_gift: '🎁',
  pip_winter_plunder_cleared: '💰',
  pip_ruler_falls_ill_cleared: '⚕️',
  pip_ruler_falls_ill_recycled: '🔀',
  pip_active_cards_removed: '🗑️',
  pip_turn1_opening_done: '🎬',
  pip_ruler_died_natural: '☠️',
  pip_mortality_roll: '🎲',
  pip_winter_hands_dealt: '🃏',
  pip_romanos_opened: '⚔️',
  pip_romanos_unrest: '🔥',
  pip_romanos_completed: '⚔️',
  pip_romanos_skipped: '⚔️',
  pip_romanos_cancelled: '↩️',
  pip_conclave_opened: '⛪',
  pip_conclave_roll: '🎲',
  pip_civitate_setup: '⚔️',
  pip_chivalry_started: '🏆',
  pip_chivalry_submit: '🃏',
  pip_chivalry_resolved: '🏆',
  pip_new_pope: '⛪',
  headlines_rank1_bonus: '🎉',
  headlines_rank2_dice: '🎲',
  headlines_rank_played: '📰',
  headlines_rank4_prompt: '📰',
  headlines_minor_power_picked: '🏰',
  headlines_phase_completed: '📰',
  headlines_phase_skipped: '📰',
  headlines_admin_tradeoff: '⚖️',
  tm090_ruler_falls_ill: '🤒',
  pope_succession: '✝️',
  witchcraft_pending: '🪄',
  witchcraft_used: '🪄',
  witchcraft_decline: '🪄',
  witchcraft_declined_all: '🪄',
  tm_response_played: '🪄',
  tm_holy_war_trade: '☪',
  tm_response_pause: '⏸',
  tm_response_none: '🪄',
  toggle_activated: '🔔',
  toggle_deactivated: '🔕',
  toggle_auto_activated: '🔔',
  toggle_card_removed: '🔔',
  toggle_compensation_draw: '🔔',
  tm_hc_auto_discarded: '🃏',
  auto_heal_orphan_card: '🩹',
  draw_cp_resource: '⚓',
  draw_naval_to_loot: '⚓',
  draw_cp_resource_skip: '⚓',
  draw_cp_resource_failed: '⚓',
  colony_owner_changed: '🏝',
  colony_refill: '🏝',
  colony_take_to_hand: '🏝',
  colony_discard: '🏝',
  colony_send_to_loot: '🏝',
  caravan_send_to_hand: '🐫',
  ocean_random_to_hand: '🌊',
  ocean_random_discard: '🌊',
  ocean_random_to_loot: '🌊',
  selim_ii_dealt: '🃏',
  treasure_dealt: '💎',
  board_treasures_dealt: '💎',
  pt_board_dealt: '💎',
  pt_board_steal: '💎',
  pt_board_discard: '💎',
  pt_board_discard_all: '💎',
  pt_board_fill: '💎',
  pt_board_refill: '💎',
  pt_board_steal_loot: '💎',
  pt_board_end_turn_clear: '💎',
  pt_board_end_turn_refill: '💎',
  spain_protect_treasure: '💎',
  spain_unprotect_treasure: '💎',
  spain_board_distribute: '💎',
  spain_board_to_hand_random: '💎',
  spain_board_end_turn_to_hand: '💎',
  spain_board_end_turn_refill: '💎',
  loot_to_hand: '💎',
  loot_discard: '💎',
  loot_moved_to_faction: '💎',
  board_to_hand: '💎',
  treasure_added_to_board: '💎',
  hre_preference_set: '⛪',
  hre_preference_revealed: '⛪',
  nostradamus_pick: '🔮',
  polish_election_started: '👑',
  polish_election_submission: '👑',
  polish_election_reveal_choice: '👑',
  polish_election_result: '👑',
  polish_election_resolved: '👑',
  turn_vp_recap: '🏅',
  turn_cards_recap: '🃏',
  turn_started: '🎬',
  game_started: '🎬',
  game_created: '🎬',
  game_completed: '🏁',
  variables_updated: '⚙️',
  tm_vp_from_map: '⚙️',
  pip_vp_from_map: '⚙️',
  hand_sizes_from_map: '⚙️',
  ie_tracks_from_map: '⚙️',
  tm_minor_resolved: '🤝',
  pip_minor_resolved: '🤝',
  ie_prep_discard: '⚖',
  tm_move: '⤳',
  tm_siege_start: '🏰',
  tm_assault_start: '🏰',
  tm_assault_roll: '🏰',
  tm_assault_result: '🏰',
  tm_assault_siege_master: '🏰',
  tm_assault_alhambra: '🏰',
  tm_assault_sack: '🏰',
  tm_siege_end: '🏰',
  tm_siege_retreat: '🏰',
  tm_sieges_winter: '🏰',
  tm_engage_start: '⚔',
  tm_engage_card: '⚔',
  tm_engage_intercept: '⚔',
  tm_engage_enter: '⚔',
  tm_engage_avoid: '⚔',
  tm_engage_pursuit: '⚔',
  tm_engage_losses: '⚔',
  tm_engage_withdraw: '⚔',
  tm_engage_withdrawn: '⚔',
  tm_engage_end: '⚔',
  tm_battle_start: '⚔',
  tm_battle_charge: '⚔',
  tm_battle_surprise: '⚔',
  tm_battle_roll: '⚔',
  tm_battle_result: '⚔',
  tm_battle_capture: '⚔',
  tm_battle_retreat: '⚔',
  tm_battle_cancel: '⚔',
  tm_battle_leadership: '⚔',
  tm_battle_heavy_cavalry: '⚔',
  tm_battle_break: '⚔',
  tm_battle_relief: '⚔',
  tm_naval_outbreak: '⚓', tm_naval_start: '⚓', tm_naval_enter: '⚓', tm_naval_intercept: '⚓', tm_naval_avoid: '⚓', tm_naval_avoid_end: '⚓',
  tm_ocean_piracy_start: '☠', tm_ocean_piracy_defence: '☠', tm_ocean_piracy_roll: '☠', tm_ocean_piracy_resource: '☠',
  tm_ocean_piracy_awards: '☠', tm_ocean_piracy_keep: '☠', tm_ocean_piracy_home: '☠',
  tm_piracy_start: '☠', tm_piracy_defence: '☠', tm_piracy_roll: '☠', tm_piracy_awards: '☠',
  tm_naval_card: '⚓', tm_naval_combat: '⚓', tm_naval_roll: '⚓', tm_naval_result: '⚓', tm_naval_losses: '⚓', tm_naval_retreat: '⚓',
  tm_wedding: '💍',
  tm_cartography: '⭐',
  admin_move_card: '⚙️',
  deck_reshuffled: '⚙️',
  player_replaced: '⚙️',
  game_renamed: '⚙️',
  game_restored: '⚙️',
  moderator_added: '⚙️',
  ruler_succession: '👑',
  grand_vizier_pending: '⏳',
  grand_vizier_used: '🛡',
  grand_vizier_declined: '🛡',
};
const actionEmoji = t => ACTION_EMOJI[t] || '•';
const factionTag = name => !name ? '' : (name === 'moderator' ? '[MOD]' : `[${name.toUpperCase()}]`);

const _badLogLines = new Set();
function formatLogEntry(e) {
  let text;
  try {
    text = _formatLogEntryText(e);
  } catch (err) {                       // one line that cannot be written must not stop the page's drawing
    if (!_badLogLines.has(e.id)) {
      _badLogLines.add(e.id);
      reportClientEvent('js_error', `Journal line ${e.action_type}: ${err && err.message || err}`, _curGameId());
    }
    text = `${factionTag((e.action_data || {}).faction)} ${esc(String(e.action_type || '').replace(/_/g, ' '))}`;
  }
  const html = _tmTagCardsInLog(e, _pipTagCardsInLog(e, text));
  return currentGame?.game_type_code === 'ie' ? ieTagCard(e, html) : html;      // the card's text on hover
}
const _toggleName = (t) => String(t || '').replace(/_/g, ' ').replace(/\b(ii|iii|iv)\b/g, x => x.toUpperCase()).replace(/\b[a-z]/g, c => c.toUpperCase());
function _formatLogEntryText(e) {
  const d = e.action_data || {};
  const f  = factionTag;
  const note = s => s ? `<div class="log-note">${esc(s)}</div>` : '';
  switch (e.action_type) {
    case 'game_started':     return `Game started — ${d.player_count} players, ${d.initial_deck_size} cards in deck`;
    case 'game_created':     return 'Game created';
    case 'game_completed':   return d.reason === 'tm_victory' ? `🏆 Game over after Turn ${d.turns_played}` : `Game completed after ${d.turns_played} turn${d.turns_played === 1 ? '' : 's'}`;
    case 'tm_victory': {
      const lab = { standard: 'Standard Victory (48 VP)', domination: 'Domination Victory (7 VP ahead)', time_limit: 'Time Limit Victory (end of Turn 7)', automatic: 'Automatic Military Victory (22.2)' }[d.type] || d.type;
      const w = (d.winners || []).map(x => x.charAt(0).toUpperCase() + x.slice(1));
      const st = Object.entries(d.standings || {}).sort((a, b) => b[1] - a[1]).map(([f, v]) => `${f.charAt(0).toUpperCase() + f.slice(1)} ${v}`).join(' · ');
      return `🏆 ${esc(lab)}, Turn ${d.turn}: ${w.length > 1 ? `${esc(w.join(' and '))} tie and no earlier turn breaks it; the moderator decides` : `<strong>${esc(w[0] || '?')}</strong> wins`} (${esc(st)})`;
    }
    // Phase 0: the game's dice seed (docs/CASTLE_FASE0_DISENO.md)
    // The seal is the SHA-256 of the seed: it reveals nothing about the rolls,
    // it only proves at the end that the seed was not changed during the game.
    case 'rng_committed': return `🎲 ${d.epoch ? 'The game was reopened: its new dice are sealed' : "This game's dice are sealed"} (seal <code>${esc(String(d.commitment || '').slice(0, 8))}…</code>). The seed will be revealed when the game ends, so anyone can check every roll.`;
    case 'rng_revealed':  return `🎲 The dice seed is revealed (seal <code>${esc(String(d.commitment || '').slice(0, 8))}…</code>): every roll of this game can now be checked against the seal published at the start. <a href="/castle/verify.html?game=${Number(e.game_id)}" target="_blank" rel="noopener">Check the dice</a>`;
    case 'tm_victory_reverted': return `↩️ The moderator reverts the ${esc(d.type || '')} victory of Turn ${d.turn}: the game goes on`;
    case 'tm_forts_topped': return `🏰 Card Draw Phase, Turn ${d.turn}: fortress markers back to two (${Object.entries(d.added || {}).map(([p, n]) => `${esc(p.charAt(0).toUpperCase() + p.slice(1))} +${n}`).join(', ')})`;
    case 'tm_mesta_placed': return `🐑 Card Draw Phase, Turn ${d.turn}: Mesta roll ${d.die}, the Mesta marker goes to ${esc(d.space || '?')} (8.2)`;
    case 'tm_personages': {
      const ls = (d.leaders || []).map(l => l.change === 'removed' ? `${esc(l.leader)} leaves` : `${esc(l.leader)} ${esc(l.change)}${l.space ? ` in ${esc(l.space)}` : ' (no home space under its control: it waits on the Turn Track and tries again next turn)'}`);
      if (d.berbers) ls.push('the Tlemcen Berbers enter (a regular in Tlemcen, militia in Oran and Bejaía)');
      return `👑 Card Draw Phase, Turn ${d.turn} (8.1): ${ls.join('; ')}.${(d.leaders || []).some(l => l.space && (l.change === 'enters' || /^back from/.test(l.change))) ? ' A leader placed now may be moved to any other key its power controls (8.1).' : ''}`;
    }
    case 'tm_loans_ended': return `⚓ Winter (18.4): ${d.squadrons} lent squadron${d.squadrons === 1 ? '' : 's'} their owners' again; they go to their owners' ports in 18.7`;
    case 'tm_winter_upkeep': {
      const P = (s) => esc((s || '?').charAt(0).toUpperCase() + (s || '?').slice(1));
      const out = [];
      if (d.orders) out.push(`Military Orders (18.2) in ${esc(d.orders.spaces.join(', '))}: ${d.orders.dice.join(', ')}, ${d.orders.hits} hit${d.orders.hits === 1 ? '' : 's'}; Muslim corsairs ${d.orders.before} → ${d.orders.after}`);
      (d.plague || []).forEach(p => {
        const r = p.rolls.map(x => `${P(x.who)} ${x.units} unit${x.units === 1 ? '' : 's'}: ${x.dice.join(', ')}${x.lost ? ` → <strong>loses ${x.lost}</strong> (owner's choice)` : ''}`).join('; ');
        out.push(`Plague in ${esc(p.space)} (18.5): ${r || 'no units'}${p.ill.length ? `; <strong>${esc(p.ill.join(', '))} falls ill</strong>: to the Turn Track, back in Turn ${d.back_turn}` : ''}; the Plague marker comes off`);
      });
      (d.morisco || []).forEach(m => out.push(m.what === 'besiegers'
        ? `the ${m.n} Morisco unit${m.n === 1 ? '' : 's'} besieging ${esc(m.space)} ${m.to ? `go to ${esc(m.to)}` : 'have nowhere to go and stay'} (20.1)`
        : m.what === 'regular'
        ? `Moriscos in ${esc(m.space)} (20.1): Nasrid home again; ${m.militia ? `${m.militia} Morisco militia placed there` : 'no Morisco militia left in the force pool'}`
        : m.die >= 4 ? `Morisco Uprising in ${esc(m.space)}: ${m.die}, the marker comes off and it is a Nasrid home space again; ${m.militia ? '1 Morisco militia placed there' : 'no Morisco militia left in the force pool'}` : `Morisco Uprising in ${esc(m.space)}: ${m.die}, it holds`));
      if (d.caravan) out.push(d.caravan_drawn ? `Moriscos on the map after the Nasrid surrender: the Muslim player draws a caravan resource, ${esc(d.caravan_drawn)}` : 'Moriscos on the map after the Nasrid surrender: <strong>the Muslim player draws a caravan resource</strong>');
      const r = d.removed || {};
      const rm = [r.loans && `${r.loans} Loaned`, r.piracy && `${r.piracy} piracy`, r.admin && `${r.admin} Admin −1/−2`].filter(Boolean);
      if (rm.length) out.push(`markers removed: ${rm.join(', ')}`);
      if (d.loans_back) out.push(`${d.loans_back} lent squadron${d.loans_back === 1 ? '' : 's'} their owners' again (18.4)`);
      if (d.plague_removed) out.push('Plague markers removed');
      if (d.papal) out.push(esc(d.papal));
      return `❄️ Winter Phase, Turn ${d.turn}: ${out.join(' · ')}`;
    }
    case 'tm_replacement_chosen': return `🪖 ${esc((d.faction || '?').charAt(0).toUpperCase() + (d.faction || '?').slice(1))} has chosen its winter replacements (18.6)`;
    case 'tm_resource_roll': case 'tm_resource_assigned': {
      const nm = {}; const t = (c) => (c || '').replace(/_/g, ' ').replace(/\b\w/g, x => x.toUpperCase());
      Object.keys(d.applied || {}).concat(d.plundered_from ? [d.plundered_from] : [], d.path || [], Object.keys(d.plan || {}),
        ...Object.values(d.plan || {}).map(x => x || [])).forEach(c => { nm[c] = t(c); });
      const who = (d.player || '').toUpperCase();
      return `🚢 ${esc(who)}, ${esc(d.label || '')} (18.8): ${_tmResSummary(d, nm)}${d.choose ? (d.kind === 'caravan' || (d.key || '').startsWith('caravan:') ? '; the Muslim player chooses' : '; the owner places the results (fortress)') : ''}`;
    }
    case 'tm_pilot': return `🧭 Experienced Pilot: ${f(d.by)} played it on behalf of ${f(d.for)}, who does not suffer Plunder this winter (18.8)`;
    case 'tm_militia_disband': {
      const rm = Object.entries(d.removed || {}).map(([k, n]) => `${esc((d.names || {})[k] || k)} ${n}`).join(', ');
      return `🎲 ${f(d.faction)} rolled ${(d.dice || []).length} dice for disbanding militia (18.5): ${(d.dice || []).join(' ')}; ${d.lost ? (d.choose ? `${d.lost} to disband, the player chooses which` : `${d.lost} disbanded${rm ? ` (${rm})` : ''}`) : 'none disbanded'}`;
    }
    case 'tm_plague_roll': {
      const sum = _tmResSummary(d, d.names || {});
      return `☠️ ${f(d.faction)} rolled for the Plague (18.5): ${sum}`;
    }
    case 'tm_plague_removed': return `☠️ ${f(d.faction)} removed the units lost to the Plague (${Object.entries(d.manual || {}).map(([k, n]) => `${esc(k)} ${n}`).join(', ')})`;
    case 'tm_winter_started': return `❄️ Winter of Turn ${d.turn}: every player has passed; CASTLE applies the forced events, discards the unused resources and rolls the Plague and the militia`;
    case 'tm_resources_auto': return `🚢 Every player has placed Naos and squadrons: CASTLE rolls the resource return and the trade (18.8)`;
    case 'tm_resource_revealed': return `🚢 ${f(d.faction)} reveals ${esc(d.card || '')}: ${esc(d.effect || '')}${d.space ? ` in ${esc(d.space)}` : ''}`;
    case 'tm_ns_improvements': return `🚢 France's North Sea trade improvements: ${d.n}`;
    case 'tm_resources_discarded': return `🚢 ${f(d.faction)} discarded ${d.discarded} unused resource${d.discarded === 1 ? '' : 's'} (18.3)${d.kept ? `, kept ${d.kept} received this winter` : ''}`;
    case 'tm_resource_by_hand': return `🚢 ${esc((d.player || '').toUpperCase())}, ${esc(d.label || '')}: marked as rolled by hand`;
    case 'tm_res_move': {
      const cn = esc((d.colony || '?').replace(/_/g, ' ')).replace(/\b\w/g, c => c.toUpperCase());
      if (d.outcome === 'remains') return `<span class="text-muted">🚢 The resource of <strong>${cn}</strong> remains there</span>`;
      if (d.outcome === 'eliminated') return `🚢 The resource of <strong>${cn}</strong> is eliminated (back to the pool next turn)`;
      if (d.outcome === 'plundered') return `🚢 The resource of <strong>${cn}</strong> is plundered: to ${f(d.to)}'s Warehouse`;
      return `🚢 The resource of <strong>${cn}</strong> arrives at ${f(d.to)}'s Warehouse`;
    }
    case 'tm_replacements_placed': return `🪖 Winter replacements placed (18.6): ${(d.placed || []).map(x => `${esc(x.power)} ${esc(x.kind)} in ${esc(x.space)}`).join(', ') || 'none'}${(d.short || []).length ? `; no counter left in the pool for ${esc(d.short.join(', '))}` : ''}`;
    case 'tm_combat': {
      const A = esc(d.attacker?.label || 'Attacker'), D = esc(d.defender?.label || 'Defender'), at = d.space ? ` in ${esc(d.space)}` : '';
      const cards = [d.attacker?.note && `${A}: ${esc(d.attacker.note)}`, d.defender?.note && `${D}: ${esc(d.defender.note)}`].filter(Boolean).join('; ');
      if (d.kind === 'intercept' || d.kind === 'avoid')
        return `⚔ ${d.kind === 'intercept' ? 'Interception' : 'Avoid battle'}${at} by ${A}: ${(d.dice || []).join('+')} + leader ${d.attacker?.br || 0}${d.cav_mod ? ` ${d.cav_mod > 0 ? '+' : '−'}1 cavalry` : ''}${d.mod ? ` ${d.mod > 0 ? '+' : ''}${d.mod}` : ''} = <strong>${d.total}</strong>: ${d.success ? '<strong>succeeds</strong>' : 'fails'}${cards ? ` (${cards})` : ''}`;
      const row = (n, dice, h) => `${n} ${dice.length} dice [${dice.join(' ')}] ${h} hit${h === 1 ? '' : 's'}`;
      return `⚔ ${d.kind === 'field' ? 'Field battle' : 'Assault'}${at}: ${row(A, d.a_dice || [], d.a_hits)} · ${row(D, d.d_dice || [], d.d_hits)} → ${d.kind === 'field' ? `<strong>${d.winner === 'attacker' ? A : D} wins</strong>` : d.success ? `<strong>the assault succeeds</strong>` : '<strong>the assault fails</strong>'}${cards ? ` (${cards})` : ''}`;
    }
    case 'tm_lord_of_italy': return `⭐ Victory Phase, Turn ${d.turn}: France holds ${d.held} of the 8 Italian spaces (${esc((d.spaces || []).join(', '))}): Lord of Italy, France +${d.vp} VP (22.3)`;
    case 'tm_gibraltar_before_zahara': return '🏰 The Muslim player takes Gibraltar before Muley Hacén Seizes Zahara (20.1): +2 VP (Gibraltar marker) and a permanent +1 Card marker; from now on Muslim Naos get +1 on the Terra Incognita table in zones 1, 2, 3, A and B, and the Muslim player gets a fifth settlement marker.';
    case 'tm_war_before_zahara': return '⚔ Spain and the Nasrid Kingdom are at war on the Diplomatic Status Display before Muley Hacén Seizes Zahara was played: the card leaves the game';
    case 'tm_alcacovas_broken': return '⚔ Portugal and Spain are at war again on the Diplomatic Status Display: the Peace of Alcaçovas is broken; the Treaty of Tordesillas leaves the game, and they may again found settlements and enter the Canaries freely';
    case 'tm_beltranejos_support': return `⭐ The Portuguese and French armies meet in ${esc(d.space)} at the end of a French impulse: support for the Beltranejos, Portugal +2 VP and France +2 VP (20.4)`;
    case 'tm_barcelona_vp': return `⭐ Victory Phase, Turn ${d.turn}: the Principality of Catalonia holds Barcelona; France +1 VP (22.3)`;
    case 'turn_started':     return `── Turn ${d.turn} started ──`;
    case 'turn_vp_recap': {
      const rows = (d.standings || []).map(s =>
        `<span style="display:inline-block;margin-right:.7rem;white-space:nowrap">` +
        `<span class="faction-${esc(s.faction || '')}" style="font-weight:700">${esc((s.faction || '?').toUpperCase())}</span> ` +
        `<span style="color:var(--accent2);font-weight:600">${s.vp} VP</span></span>`
      ).join('');
      return `<strong>VP recap — end of Turn ${d.turn}</strong>` +
        (rows ? `<div style="margin-top:.25rem">${rows}</div>` : '');
    }
    case 'turn_cards_recap': {
      const rows = (d.standings || []).map(s =>
        `<span style="display:inline-block;margin-right:.7rem;white-space:nowrap">` +
        `<span class="faction-${esc(s.faction || '')}" style="font-weight:700">${esc((s.faction || '?').toUpperCase())}</span> ` +
        `<span style="color:var(--accent3);font-weight:600">${s.cards} card${s.cards === 1 ? '' : 's'}</span></span>`
      ).join('');
      return `<strong>Cards dealt — Turn ${d.turn}</strong> <span class="text-muted text-xs">(excl. home cards)</span>` +
        (rows ? `<div style="margin-top:.25rem">${rows}</div>` : '');
    }
    case 'home_card_dealt':  return `${f(d.faction)} received HC: ${esc(d.card_name)}${d.transferred ? ' <span class="text-muted text-xs">(transferred)</span>' : ''}`;
    case 'pip_norman_pregame_card': return `${f(d.faction)} starts with: ${esc(d.card_name)} <span class="text-muted text-xs">(${esc(d.card_natural_id)})</span>`;
    case 'initial_resource_dealt':       return `${f(d.faction)} received starting ${esc(d.deck_type || '?')} resource: ${esc(d.card_name)}`;
    case 'initial_resource_unavailable': return `<span class="text-muted">${f(d.faction)} could not be dealt a starting ${esc(d.deck_type || '?')} resource (none available)</span>`;
    // Legacy events (kept for old games created before the resource rename)
    case 'initial_naval_dealt':       return `${f(d.faction)} received starting naval resource: ${esc(d.card_name)}`;
    case 'initial_naval_unavailable': return `<span class="text-muted">${f(d.faction)} could not be dealt a starting naval resource (none available)</span>`;
    case 'tm_card_starts_active':     return `<strong>${esc(d.card_natural_id || '')}</strong> ${esc(d.card_name || '')} starts the game ACTIVE`;
    case 'tm_starts_active_missing':  return `<span class="text-muted">${esc(d.card_natural_id || '')} flagged to start active but missing from the deck</span>`;
    case 'forced_card_played': {
      const fromFac  = d.from_faction ? ` (from ${f(d.from_faction)}'s hand)` : ({ in_deck: ' <span class="text-muted text-xs">(from the deck)</span>',
        discarded: ' <span class="text-muted text-xs">(from the discard pile)</span>' }[d.from_state] || '');
      const flair    = d.algiers_interrupt ? ' — Muslim must play 6 CP' : '';
      return `Forced: <strong>${esc(d.card_natural_id || '')}</strong> ${esc(d.card_name || '?')} → removed${fromFac}${flair}`;
    }
    case 'tm_algiers_interrupt':      return `End Turn halted — <strong>Muslim must play 6 CP</strong> before the turn can advance`;
    case 'boabdil_skipped':           return `${f(d.faction || '')} declined to trigger <strong>TM-025 Boabdil</strong> this winter`;
    case 'tm_boabdil_check': {
      const nm = (k) => (k || '?').split('_').map(w => w[0].toUpperCase() + w.slice(1)).join(' ');
      const h = d.held || {}, yn = (b) => b ? '✓' : '✗';
      const when = d.via === 'winter' ? `winter check, Turn ${d.turn}` : 'played as an event';
      return `🤴 TM-025 Boabdil (${when}): conditions ${d.met ? '<strong>met</strong>' : 'not met'}. Muslim ruler ${esc(nm(d.ruler))} ${d.ruler === 'el_zagal' ? '✓' : '(must be El Zagal)'}; Spain holds Loja ${yn(h.loja)}, Málaga ${yn(h.malaga)}, Granada ${yn(h.granada)} (Loja and Málaga, or Granada). ${d.met ? 'Boabdil becomes the Muslim ruler.' : d.via === 'winter' ? 'Checked again next winter.' : 'No change of ruler.'}`;
    }
    case 'conditional_succession_pending':
      return `👑 <strong>${esc(d.card_natural_id || '?')}</strong> played — awaiting ${f(d.faction)}'s answer on whether the succession condition is met`;
    case 'conditional_succession_declined':
      return `${f(d.faction)} confirmed <strong>${esc(d.card_natural_id || '?')}</strong>'s condition is NOT met — ruler unchanged`;
    case 'headlines_phase_started':   return `<strong>Headlines phase started</strong> — turn ${d.turn ?? '?'}`;
    case 'headlines_submission':      return `${f(d.faction)} ${d.updated ? 'updated' : 'submitted'} their Headline + Support <span class="text-muted text-xs">(secret)</span>`;
    case 'headlines_revealed': {
      const rows = (d.order || []).map(r =>
        `<div style="margin-left:1rem">#${r.rank ?? '?'} ${f(r.faction)} · Headline: <strong${_hlCard(r.headline_card_natural_id)}>${esc(r.headline_card_name || '?')}</strong> · Support: <span${_hlCard(r.support_card_natural_id)}>${esc(r.support_card_name || '?')}</span> <span class="text-muted text-xs">(${r.support_cp ?? '?'} CP)</span></div>`
      ).join('');
      return `<strong>Headlines revealed</strong>${rows}`;
    }
    case 'headlines_rank1_bonus':     return `${f(d.faction)} ${esc(d.message || '')}`;
    case 'headlines_rank2_dice':      return `Rank #2 ${f(d.faction)} rolled <strong>${d.result ?? '?'}</strong> — ${esc(d.message || '')}`;
    case 'headlines_rank_played':     return `Rank #${d.rank ?? '?'} ${f(d.faction)} played <strong>${esc(d.card_name || '?')}</strong>`;
    case 'headlines_rank4_prompt':    return `Rank #4 ${f(d.faction)} ${esc(d.message || '')}`;
    case 'headlines_minor_power_picked': return `${f(d.faction)} placed 1 influence on <strong>${esc((d.minor_power || '').toUpperCase())}</strong>`;
    case 'headlines_phase_completed': return `<strong>Headlines phase completed</strong> — turn ${d.turn ?? '?'}`;
    case 'headlines_phase_skipped': return `<strong>Headlines skipped by the moderator</strong> (turn ${d.turn ?? '?'}): the cards chosen went back to their hands`;
    case 'edict_phase_started':       return `<strong>Edict phase started</strong> — turn ${d.turn ?? '?'}`;
    case 'edict_submission':          return `${f(d.faction)} ${d.updated ? 'changed' : 'committed'} their edict <span class="text-muted text-xs">(secret)</span>`;
    case 'edict_revealed': {
      const rows = (d.order || []).map(r =>
        `<div style="margin-left:1rem">${(r.order ?? 0) + 1}. ${f(r.faction)} · <strong>${esc(r.card_name || '?')}</strong> <span class="text-muted text-xs">(${r.is_cancel ? 'cancel' : (r.cp ?? '?') + ' CP'})</span></div>`
      ).join('');
      return `<strong>Edicts revealed</strong>${rows}`;
    }
    case 'edict_cancel':              return `${f(d.faction)} played <strong>${esc(d.card_name || 'a cancel card')}</strong> — ${d.restore ? 'undid a cancellation on' : 'cancelled'} ${f(d.target_faction)}'s edict`;
    case 'edict_cancelled_skipped':   return `${f(d.faction)}'s edict <strong>${esc(d.card_name || '')}</strong> was cancelled — discarded with no effect`;
    case 'edict_discarded':           return `${f(d.faction)} discarded their edict <strong>${esc(d.card_name || '')}</strong> (not playable)`;
    case 'edict_phase_completed':     return `<strong>Edict phase completed</strong> — turn ${d.turn ?? '?'}`;
    case 'pip_civitate_resolved': {
      const lbl = d.outcome === 'A' ? 'Pope captured' : d.outcome === 'B' ? 'Pope killed' : 'Pope safe';
      const extra = [d.pope_killed ? 'Normandy +1 VP, Pope → Nicholas II' : '', d.schism ? 'Schism begins' : ''].filter(Boolean).join(' · ');
      return `<strong>Battle of Civitate</strong> — ${lbl}${extra ? ` <span class="text-muted text-xs">(${esc(extra)})</span>` : ''}. Hands + Home Cards dealt.`;
    }
    case 'pip_t1_announce':          return `${f(d.announcer)} announces to ${f(d.recipient)}: “${esc(d.text || '')}”`;
    case 'pip_t1_respond':           return `${f(d.recipient)} ${d.accepted ? 'accepted' : 'rejected'}: “${esc(d.text || '')}”`;
    case 'pip_t1_diplo_done':        return `<strong>Limited diplomacy #${d.round ?? '?'} complete</strong>`;
    case 'pip_macedonian_started':   return `<strong>Macedonian Dynasty</strong> — the Clash of Emperors begins`;
    case 'pip_macedonian_commit':    return `${f(d.faction)} secretly discards a card for the Clash`;
    case 'pip_macedonian_rolled': {
      const disc = d.discards || {};
      const rows = Object.keys(d.totals || {}).map(k => {
        const dc = disc[k];
        const card = dc ? ` <span class="text-muted text-xs">(discarded ${esc(dc.card_name)}${dc.card_natural_id ? ` · ${esc(dc.card_natural_id)}` : ''})</span>` : '';
        return `<div style="margin-left:1rem">${f(k)}: 🎲${d.rolls[k]} + 2×${d.cps[k]} = <strong>${d.totals[k]}</strong>${card}</div>`;
      }).join('');
      return `<strong>Clash of Emperors — dice & discards</strong>${rows}`;
    }
    case 'pip_macedonian_tie':       return `Tie between ${(d.tie || []).map(f).join(', ')} — Byzantium chooses the winner`;
    case 'pip_macedonian_tiebreak':  return `Byzantium breaks the tie for ${f(d.winner)}`;
    case 'pip_macedonian_winner': {
      const eff = (d.effects && d.effects.length)
        ? ` — ${d.effects.map(esc).join('; ')}`
        : `. Byzantium's alliances dissolve.`;
      return `<strong>${f(d.winner)} wins the Clash</strong> — crowned ${esc(d.emperor || '')}${eff}`;
    }
    case 'pip_court_intrigues':      return d.winner === 'seljuk' ? `Court Intrigues goes to the Seljuks` : `Court Intrigues is played against Byzantium`;
    case 'pip_macedonian_gift':      return `Byzantium secretly gives a card to ${f(d.winner)}`;
    case 'pip_turn1_opening_done':   return `<strong>Turn 1 opening complete</strong> — on to the Edict phase`;
    case 'pip_ruler_died_natural':   return `☠️ ${f(d.faction)}'s ruler <strong>${esc(_pipPopeName ? _pipPopeName(d.ruler) : d.ruler)}</strong> dies of natural causes${d.successor === 'conclave' ? ' — a new Pope must be chosen (see below)' : ` → ${esc(_pipPopeName ? _pipPopeName(d.successor) : d.successor)}`}`;
    case 'pip_conclave_opened':      return d.mode === 'simple'
      ? `<strong>Direct Papal Election</strong> — Pope rolls <strong>${d.pope_die}</strong> vs HRE <strong>${d.hre_die}</strong> → ${f(d.chooser)} picks the new Pope (Papacy wins ties)`
      : `<strong>Papal Conclave</strong> — the reformed election procedure begins`;
    case 'pip_winter_hands_dealt': {
      const _after = Array.isArray(d.after) ? d.after : [d.after || 'pope_election'];
      const _why = _after.map(a => a === 'romanos' ? "Romanos IV's unrest" : 'the papal election').join(' and ');
      return `Winter hands dealt (after ${_why}, with updated hand sizes)`;
    }
    case 'pip_romanos_opened':    return `⚔ <strong>Romanos IV Diogenes</strong> takes the Byzantine throne — ${(d.pickers || []).map(f).join(', ')} each put unrest in one Byzantine key`;
    case 'pip_romanos_unrest':    return `${f(d.faction)} put unrest in <strong>${esc(_pipCityName(d.city))}</strong> (Romanos IV)`;
    case 'pip_romanos_completed': return `Romanos IV's unrest placed: ${Object.entries(d.picks || {}).map(([k, v]) => `${f(k)} → ${esc(_pipCityName(v))}`).join(', ')}`;
    case 'pip_romanos_skipped':   return `Romanos IV takes the throne — no unrest to place (${d.reason === 'no_eligible_keys' ? 'Byzantium controls no key free of unrest' : 'no Seljuk, HRE or Norman player seated'})`;
    case 'pip_romanos_cancelled': return `[MOD] Romanos IV's accession undone — his pending unrest choice is cancelled`;
    case 'pip_mortality_roll': {
      if (d.auto) return `${f(d.faction)}'s ruler <strong>${esc(_pipPopeName ? _pipPopeName(d.ruler) : d.ruler)}</strong> — Winter mortality: automatic death`;
      return `${f(d.faction)}'s ruler <strong>${esc(_pipPopeName ? _pipPopeName(d.ruler) : d.ruler)}</strong> — Winter mortality: 🎲 <strong>${d.die}</strong> vs ≤${d.threshold} → ${d.died ? 'dies' : 'survives'}`;
    }
    case 'pip_conclave_assigned':    return `${f(d.power)} has assigned its Conclave votes (secret until all have)`;
    case 'pip_conclave_reveal': {
      const t = d.tally || {};
      const lines = Object.entries(d.assign || {}).map(([k, a]) => `<div style="margin-left:1rem">${f(k)}: ${Object.entries(a).map(([c, n]) => `${esc(_pipPopeName ? _pipPopeName(c) : c)} ${n}`).join(' · ')}</div>`).join('');
      return `<strong>Conclave round ${d.round} — votes revealed</strong>: ${Object.entries(t).map(([c, n]) => `${esc(_pipPopeName ? _pipPopeName(c) : c)} <strong>${n}</strong>`).join(' · ') || 'none'}${d.winner ? ` → ⚪ <strong>${esc(_pipPopeName ? _pipPopeName(d.winner) : d.winner)}</strong> elected` : ' → ⚫ no majority, roll again'}${lines}`;
    }
    case 'pip_conclave_roll': {
      const rolls = d.rolls || {}, picks = d.picks || {};
      // One line per power that actually rolled: its dice faces (5–6 = a vote),
      // which candidate it backed, and how many votes it produced.
      const lines = Object.entries(d.votes || {})
        .filter(([k]) => (rolls[k] || []).length > 0)
        .map(([k, v]) => {
          const faces = (rolls[k] || []).map(x => x >= 5 ? `<strong>${x}</strong>` : `${x}`).join(' ');
          const backed = picks[k] ? ` → ${esc(_pipPopeName ? _pipPopeName(picks[k]) : picks[k])}` : '';
          return `<div style="margin-left:1rem">${f(k)} 🎲 ${faces} = <strong>${v}</strong> vote${v === 1 ? '' : 's'}${backed}</div>`;
        }).join('');
      return `<strong>Conclave round ${d.round}</strong> — votes rolled${d.winner ? ` → <strong>${esc(_pipPopeName ? _pipPopeName(d.winner) : d.winner)}</strong> elected` : ''}${lines}`;
    }
    case 'pip_conclave_declare':     return `${f(d.power)} secretly locks in its Simoniac discards`;
    case 'pip_conclave_reroll':      return `[MOD] Conclave round reset — the dice will be rolled again`;
    case 'pip_civitate_setup':       return `<strong>Battle of Civitate</strong> — Robert Guiscard and 2 mercenaries take the field at Civitate`;
    case 'pip_chivalry_started':     return `<strong>🏆 Chivalry Tournament</strong> — each major may discard 1 card & roll`;
    case 'pip_chivalry_submit':      return `${f(d.faction)} ${d.declined ? 'sits out the tournament' : 'commits a card to the tournament'} <span class="text-muted text-xs">(secret)</span>`;
    case 'pip_chivalry_resolved': {
      const res = d.results || {};
      const rows = Object.keys(res).map(k => `<div style="margin-left:1rem">${f(k)} 🎲${res[k].die} + ${res[k].cp} CP = <strong>${res[k].total}</strong>${res[k].card_name ? ` <span class="text-muted text-xs">(${esc(res[k].card_name)})</span>` : ''}</div>`).join('');
      const w = (d.winners || []).map(f).join(', ');
      return `<strong>🏆 Chivalry Tournament — result</strong>${rows}${w ? `<div style="margin-top:.15rem">→ <strong>${w}</strong> win 1 VP${(d.winners || []).length > 1 ? ' (tie)' : ''}</div>` : ' — no one took part'}`;
    }
    case 'pip_new_pope':             return `<strong>New Pope: ${esc(_pipPopeName ? _pipPopeName(d.pope) : d.pope)}</strong>${d.reason ? ` <span class="text-muted text-xs">(${esc(d.reason)})</span>` : ''}`;
    case 'pip_winter_plunder_cleared': return `Winter: removed ${d.removed || 0} plunder marker(s)`;
    case 'pip_ruler_falls_ill_recycled': return `Turn change: Ruler Falls Ill (PIP-037) returned to the deck & reshuffled — it can be drawn again`;
    case 'pip_ruler_falls_ill_cleared': return `Turn change: Ruler Falls Ill −1 card marker removed, admin restored`;
    case 'pip_court_intrigues_pass': return `🎭 <strong>Court Intrigues</strong>: ${f(d.faction)} has no card worth 2 CP or more and must pass above its admin limit (${d.admin}) — ${d.excess} × −1 card marker for next turn; the event carries over`;
    case 'pip_active_cards_removed':   return `Turn change: on-table event card(s) removed — ${(d.cards || []).join(', ')}`;
    case 'headlines_admin_tradeoff': {
      if (d.accepted) return `${f(d.faction)} took the headline tradeoff: −${d.admin_loss} admin this turn for +${d.vp_gain} VP`;
      return `${f(d.faction)} declined the headline admin tradeoff`;
    }
    case 'tm090_ruler_falls_ill': return `TM-090 effect on ${f(d.target_faction)}: admin → 0 this turn, and a −1 Card marker until the next Card Draw`;
    case 'witchcraft_pending':
      return `${f(d.faction)} played ${esc(d.card_natural_id || '')} — awaiting TM-062 Witchcraft response`;
    case 'witchcraft_used':
      return `${f(d.faction)} used TM-062 Witchcraft to cancel ${esc(d.cancelled_card || '')} (played by ${f(d.cancelled_faction)}). If it was the card of an impulse, that player gets just 2 CP of actions and cannot extend it.`;
    case 'witchcraft_decline':
      return `${f(d.faction)} declined to use Witchcraft against ${esc(d.cancelled_card || '')}`;
    case 'tm_t1_ready': return `🎴 ${f(d.faction)} is ready for the Headlines`;
    case 'tm_espionage_played': return `🕵️ ${f(d.faction)} plays <strong>Espionage</strong> on ${f(d.target)} before the Headlines are revealed${(d.returned || []).length ? ` (${(d.returned || []).map(x => f(x)).join(' and ')}: Headline back to hand)` : ''}; anyone may still change his Headline`;
    case 'tm_espionage_taken': return d.nothing ? `🕵️ ${f(d.faction)} finds nothing to take in ${f(d.target)}'s hand (only Home cards): no exchange, Espionage is discarded` : `🕵️ ${f(d.faction)} keeps a card from ${f(d.target)}'s hand; ${f(d.target)} receives Espionage (only for CP in the first impulse or to support the headline)`;
    case 'tm_spring_started': return `🌱 Spring Phase, Turn ${d.turn}: Naval Escort, then Troop Deployment, one player after another`;
    case 'tm_spring_troops': return d.naval_skipped ? `🌱 Naval Escort Segment skipped: ${esc(d.naval_skipped)}. Troop Deployment Segment` : `🌱 Troop Deployment Segment`;
    case 'tm_spring_done': return `🌱 Spring deployments over${d.by_hand ? ' (closed by the moderator)' : ''}: the Action Phase starts`;
    case 'tm_naval_escort': return d.skip ? `${f(d.faction)}: no Naval Escort` : `⚓ ${f(d.faction)} Naval Escort: a squadron from ${esc(d.from)} to ${esc(d.to)}`;
    case 'tm_war_preparations': return `⚔️ ${f(d.faction)} plays <strong>War Preparations</strong> for ${esc(d.power)}'s Spring deployment${d.regular ? `: +1 regular in ${esc(d.regular)}` : d.no_key ? ' (no key free of Unrest and Plague for the regular)' : ' (no regular left in the pool)'}; ${d.drew === false ? 'no card left to draw' : 'draws 1 card'}`;
    case 'tm_spring_deploy': return d.skip ? `${f(d.faction)}: no Spring deployment for ${esc(d.power)}` : d.by_hand ? `${f(d.faction)}: ${esc(d.power)} deployed by hand (a card allows it)`
      : `🌱 ${f(d.faction)} deploys ${esc(d.power)}: ${(d.detail || []).length ? esc(d.detail.join(', ')) : `${d.units} unit${d.units === 1 ? '' : 's'}`}${(d.leaders || []).length ? ' with ' + esc(d.leaders.join(', ')) : ''} from ${esc(d.from)} to ${esc(d.to)}${d.by_sea ? ' (by sea)' : ''}`;
    case 'ie_cards_drawn': return `🎴 End of Diplomacy, card draw (11.1): ${(d.draws || []).map(x => `${f(x.from)} → ${f(x.to)}: ${x.drawn} card${x.drawn === 1 ? '' : 's'} drawn at random${x.drawn < x.n ? ` (of ${x.n} announced: the hand ran out)` : ''}`).join('; ')}`;
    case 'tm_deal_carried_out': return `⚖️ Deal carried out (9.1): ${(d.terms || []).map(esc).join('; ')}${(d.notes || []).length ? ` · ${(d.notes || []).map(esc).join('; ')}` : ''}`;
    case 'tm_dipl_started': return `⚖️ Diplomacy Phase, Turn ${d.turn}: the negotiations are over; now the Ransom Segment${d.captives ? ` (${d.captives} leader${d.captives === 1 ? '' : 's'} captive)` : ''}, then the declarations of war`;
    case 'tm_dipl_war_started': return `⚔️ War Segment (9.4): declarations of war, in impulse order`;
    case 'tm_dipl_done': return `⚖️ Ransom and War Segments over${d.by_hand ? ' (closed by the moderator)' : ''}: the Headline Phase opens`;
    case 'tm_ransom_paid': return `💰 ${f(d.faction)} ransoms <strong>${esc(d.leader)}</strong> from ${f(d.captor)} with ${d.type === 'card' ? `the card ${esc(d.card || '')}` : 'a resource (taken at random)'}; he goes to ${esc(d.space || '?')}`;
    case 'tm_ransom_declined': return `${f(d.faction)} leaves <strong>${esc(d.leader)}</strong> captive`;
    case 'tm_leader_released': return `🕊 ${f(d.faction)} releases <strong>${esc(d.leader)}</strong> (agreed); he goes to ${esc(d.space || '?')}`;
    case 'tm_captive_roll': return `🎲 ${f(d.faction)}, captive ${esc(d.leader)}: ${d.die} + ${d.battle} = ${d.total} → ${d.ok ? 'extra benefit' : 'nothing'}${d.last ? ' (Victory Phase of the last turn, 9.3)' : ''}`;
    case 'tm_captive_benefit': return `${f(d.faction)} takes ${d.choice === 'resource' ? 'a resource from the pool' : `Unrest in ${esc((d.spaces || []).join(', '))}`} for captive ${esc(d.leader)}`;
    case 'tm_vp_allah': return `⭐ The Muslim takes Rome for the first time (Turn ${d.turn}): Allah is Great, +5 VP for the rest of the game (22.3)`;
    case 'tm_vp_atlantic': return `⭐ Portugal holds every port from Tangier to Agadir (Turn ${d.turn}): Atlantic Coast Supremacy, +3 VP until a peace with the Muslim (22.3)`;
    case 'tm_vp_atlantic_lost': return `⭐ Portugal and the Muslim are at peace again: Atlantic Coast Supremacy lost, −3 VP (22.3)`;
    case 'tm_rome_conquered': return `🏛 ${f(d.by)} takes <strong>Rome</strong> while at war with the Papacy (21.7): the Papacy becomes its ally after the Succession steps${Object.keys(d.papal_vp || {}).length ? `; ${Object.entries(d.papal_vp).map(([q, n]) => `${f(q)} +${n} VP for giving back Rome or Ravenna`).join(', ')}` : ''}${(d.displaced || []).length ? `; displaced: ${esc(d.displaced.map(x => typeof x === 'string' ? x : (x.text || x.space || '')).join(', '))}` : ''}`;
    case 'tm_rome_muslim': return `☪ The Muslim takes <strong>Rome</strong> (21.7, 20.2): every Christian power is at war, for good, with both Muslim powers; every minor power's diplomatic status is checked, in random order${d.exile ? `; ${f(d.exile)} is the Papacy's ally in exile` : ''}`;
    case 'tm_alcacovas_signed': {
      const parts = ['the war between Portugal and Spain is over (peace binding this turn and the next; the War at Sea goes on as long)'];
      if ((d.displaced || []).length) parts.push(`Portugal and the Beltranejos part ways, units displaced: ${esc(d.displaced.join('; '))}`);
      if ((d.canaries || []).length) parts.push(`Portugal leaves the Canaries (${esc(d.canaries.join(', '))} to Castile)`);
      const r = d.returned || {};
      if ((r.spain || []).length) parts.push(`Spain returns ${esc(r.spain.join(', '))}`);
      if ((r.portugal || []).length) parts.push(`Portugal returns ${esc(r.portugal.join(', '))}`);
      if (d.bonus) parts.push(`${f(d.bonus.to)} gains ${d.bonus.vp} Alcaçovas bonus VP`);
      if (d.vp) parts.push(`Portugal ${d.vp} VP`);
      parts.push(d.wedding === true ? 'Isabella of Asturias and Afonso of Portugal married at once (1 VP to Spain)' : `no wedding (${esc(String(d.wedding || ''))})`);
      return `🕊 The <strong>Peace of Alcaçovas</strong> is signed (20.4): ${parts.join('; ')}. Spain now gives Portugal a card as war reparations.`;
    }
    case 'tm_war_at_sea_over': return '🕊 The obligation of the Peace of Alcaçovas has expired: the war at sea between Portugal and Spain is over';
    case 'tm_rome_retaken': return `🏛 Rome is back in Christian hands (${f(d.by)}); the wars with the Muslim powers stay (21.7)`;
    case 'tm_barcelona': return d.mode === 'c'
      ? `✒ France signs the <strong>Treaty of Barcelona</strong> in its Spring Deployment (21.7 c), giving Spain${d.given ? `: ${esc(d.given.join(', '))}` : ` ${d.given_n || 2} cards`}. The war state is unchanged.`
      : `✒ France signs the <strong>Treaty of Barcelona</strong> (21.7 a)${(d.roussillon || []).length ? `: ${esc(d.roussillon.join(' and '))} to Aragon` : ''}${d.returned ? `; given back: ${Object.entries(d.returned).map(([q, v]) => `${esc(_tmFacName(q))} ${esc(v.join(', '))}`).join('; ')}` : ''}${d.vp ? `; ${esc(_tmFacName(d.vp_to))} +${d.vp} VP` : ''}${d.peace ? '; Spain and France at peace' : ''}`;
    case 'tm_senlis': return `✒ France signs the <strong>Treaty of Senlis</strong> (21.7)${d.paid ? `, paying ${d.paid.how === 'resource' ? 'a random resource' : 'a card'}: ${esc(d.paid.card_name || '')}` : ''}. No Maximilian event this turn; he no longer intervenes over Metz${(d.removed || []).length ? `; Maximilian and his army (${d.units || 0}) leave ${esc(d.removed.join(', '))}` : ''}`;
    case 'tm_papacy_war': return `⚔️ ${f(d.faction)} declares war on <strong>the Papacy</strong> (21.7), paying a random card: ${esc(d.card_name || '')} (no Diplomatic Status check)`;
    case 'tm_dow': return `⚔️ ${f(d.faction)} declares war: ${(d.wars || []).map(x => `${esc(x.by)} → <strong>${esc(x.target)}</strong>`).join(', ')} (${d.cost} CP; paid with ${esc((d.paid || []).join(', ') || 'nothing')}${d.war_preparations ? `, War Preparations${d.drew ? ', and a card drawn' : ''}` : ''})`;
    case 'tm_dow_none': return `${f(d.faction)} declares no war${d.auto ? ' (none possible)' : ''}`;
    case 'tm_dow_muslim_join': return `${f('muslim')} ${d.join ? 'brings' : 'does not bring'} ${esc(d.power)} into the war against ${esc(d.against)}`;
    case 'tm_minor_dow_resolved': return `🤝 War on ${esc(d.minor)}: ${(d.rolls || []).map(r => `${f(r.faction)} ${r.die}+${r.infl}=${r.total}`).join(' · ') || 'nobody rolls'}${d.winner ? ` → ${f(d.winner)} wins` : ''}`;
    case 'tm_minor_intervention': return d.barred ? `${f(d.faction)} wins, but cannot intervene: during the Ottoman-Venetian War Venice cannot ally with the Muslim (20.9); Venice stays isolated against ${esc(d.against)}` : `${f(d.faction)} ${d.intervene ? `intervenes: ${esc(d.minor)} becomes its ally, at war with ${esc(d.against)}${d.na_only ? ' (only North Africa, until Muley Hacén Seizes Zahara: 9.4)' : ''}${(d.spaces || []).length ? ` (${esc(d.spaces.join(', '))} pass to it)` : ''}${(d.displaced || []).length ? `; displaced (12.5): ${esc(d.displaced.join('; '))}` : ''}` : `leaves ${esc(d.minor)} isolated against ${esc(d.against)}`}`;
    case 'tm_response_pause':
      return `⏸ ${f(d.faction)} played ${esc(d.card_natural_id || '')}${d.card_name ? ' ' + esc(d.card_name) : ''}: paused for a possible response card`;
    case 'tm_response_none':
      return `No response card was played: ${esc(d.cancelled_card || '')} resolves`;
    case 'tm_borgia_papacy':
      return `Cesare Borgia (21.7, Alexander VI): the Muslim controls the Papacy. ${d.removed ? `${d.removed} Papal regulars removed; ` : ''}Borgia and seven Papal regulars in ${esc(d.place || '')}${(d.displaced || []).length ? ` (displaced there: ${d.displaced.map(esc).join(', ')})` : ''}; the Papacy at war with every power; the Papal Bull to the Muslim${d.bull ? ` (${f(d.bull)} draws a card instead)` : ''}`;
    case 'tm_borgia_papacy_end':
      return `The Muslim's Papacy ends (${esc(d.why || '')}): ${d.vp ? `+${d.vp} VP for the Muslim (${(d.vp_spaces || []).map(esc).join(', ')})` : 'no Papal key, strategic or fortified space outside Rome, Ravenna and Ancona'}${(d.displaced || []).length ? ` · displaced: ${d.displaced.map(esc).join(', ')}` : ''}${(d.returned || []).length ? ` · back to their home powers: ${d.returned.map(esc).join(', ')}` : ''}${(d.restored || []).length ? ` · restored: ${d.restored.map(esc).join(', ')}` : ''}`;
    case 'tm_winter_home': {
      const mv_ = (d.moves || []).map(r => `${r.n} ${esc(r.power)} from ${esc(r.from)} to ${esc(r.to)}`);
      const at = (d.attrition || []).map(r => `attrition ${esc(r.from)} → ${esc(r.to)}: ${r.lost} of ${r.n} lost (${Object.entries(r.units || {}).map(([u, n]) => `${n} ${esc(u)}`).join(', ')})`);
      const el = (d.eliminated || []).map(r => `${r.n} ${esc(r.power)} in ${esc(r.from)} eliminated (no controlled home key)`);
      const bs = (d.besiegers || []).map(r => `${r.n} besieging Morisco in ${esc(r.space)} ${r.to ? `to ${esc(r.to)}` : 'stay, with nowhere to go'} (20.1)`);
      const ld = (d.leaders || []).map(r => `${esc(r.name)} to ${esc(r.to)}`);
      return `🏰 ${f(d.faction)}, land units return (18.5): ${[...mv_, ...at, ...el, ...bs, ...ld].join(' · ') || 'nothing to move'}`;
    }
    case 'tm_winter_fleet': {
      const nav = (r) => r.dice ? ` 🎲 ${r.dice.join('+')}${r.mods ? ` +${r.mods}` : ''} → ${esc(r.result)}` : '';
      const naos = (d.naos || []).map(r => `${esc(r.name)} (${esc(r.zone)}): ${r.to ? `to ${esc(r.to)}` : r.choice === 'built' ? 'to the Built Naos box' : r.result && !r.dice ? esc(r.result) : 'stays'}${nav(r)}${r.resources ? `, ${r.resources} resource(s) to the Warehouse` : ''}${r.lost_loot ? ', its loot lost' : ''}${r.removed ? ', removed from the game (16.7)' : ''}`);
      const esc_ = (d.escorts || []).map(r => `${esc(r.name)} (${esc(r.zone)}): ${r.choice === 'stay' ? 'stays' : r.to ? `home to ${esc(r.to)}` : 'tries home'}${nav(r)}`);
      const fl = (d.fleets || []).map(r => `${r.n} ${esc(r.power)} from ${esc(r.from)}: ${r.eliminated ? 'no port, eliminated' : Object.entries(r.to || {}).map(([p, n]) => `${n} to ${esc(p)}`).join(', ')}`);
      const ld = (d.leaders || []).map(r => `${esc(r.name)} to ${esc(r.to || 'nowhere')}`);
      return `⚓ ${f(d.faction)}, Naos and naval units return (18.7): ${[...naos, ...esc_, ...fl, ...ld].join(' · ') || 'nothing to move'}`;
    }
    case 'tm_holy_war_trade':
      return `Holy War in ${esc(d.place || '')}: the Muslim eliminated ${esc(d.own || '')} and, in exchange, ${esc(d.theirs || '')}`;
    case 'tm_response_played':
      return `${f(d.faction)} played ${esc(d.card_name || d.card_natural_id || '')} as a response against ${esc(d.against || '')}`;
    case 'witchcraft_declined_all':
      return `Everyone declined Witchcraft — ${esc(d.cancelled_card || '')} resolves`;
    case 'pope_succession': {
      const newName = TM_POPES[d.new_pope]?.name || d.new_pope;
      const oldName = d.old_pope ? (TM_POPES[d.old_pope]?.name || d.old_pope) : null;
      const src = d.source_card ? ` (via ${esc(d.source_card)})` : '';
      return oldName
        ? `New Pope: ${esc(oldName)} → <strong>${esc(newName)}</strong>${src}`
        : `New Pope: <strong>${esc(newName)}</strong>${src}`;
    }
    case 'toggle_activated': {
      const tname = esc((d.toggle||'').replace(/_/g,' '));
      const cname = d.card_name ? ` ${esc(d.card_natural_id || '')} ${esc(d.card_name)}` : '';
      const comp  = d.compensated_faction ? ` ${f(d.compensated_faction)} drew a replacement card.` : '';
      const from  = d.from_state === 'in_hand' && d.compensated_faction
        ? ` It was in ${f(d.compensated_faction)}'s hand.`
        : '';
      return `${f(d.faction || '')} manually activated <strong>'${tname}'</strong>.${cname ? ` Card${cname} has been removed from the game.` : ''}${from}${comp}`;
    }
    case 'toggle_deactivated':       return `${f(d.faction || '')} deactivated <strong>'${esc((d.toggle||'').replace(/_/g,' '))}'</strong>`;
    case 'toggle_auto_activated':    return `<strong>'${esc(_toggleName(d.toggle))}'</strong> activated automatically — ${esc(d.card_natural_id||'')} ${esc(d.card_name||'?')} was played as event`;
    case 'toggle_card_removed':      return `${esc(d.card_natural_id||'')} ${esc(d.card_name||'?')} removed from the game${d.from_faction ? ` (was in ${f(d.from_faction)}'s hand)` : ''}`;
    case 'toggle_compensation_draw': return `[AUTO] ${f(d.faction)} drew a replacement card`;
    case 'draw_cp_resource':         return `${d.reason ? `⚙️ Card Draw (8.4): ${esc(d.reason)}: ` : ''}${f(d.faction)} drew a CP resource to the Warehouse${(d.skipped||[]).length ? ` (${d.skipped.length} non-CP back to the pool)` : ''}`;
    case 'draw_naval_to_loot':       return `${f(d.faction)} drew a random naval resource into their loot`;
    case 'draw_cp_resource_skip':    return `<span class="text-muted">${f(d.faction)} revealed 0-CP naval: ${esc(d.card_name || '?')} (back to the pool)</span>`;
    case 'draw_cp_resource_failed':  return `<span class="text-muted">${d.reason ? `${esc(d.reason)}: ` : ''}${f(d.faction)} tried to draw a CP resource but there is none left in the pool</span>`;
    case 'tm_kemal_back':
      return d.back ? '⚓ Kemal Reis goes back to the North Africans at the next Card Draw Phase (North African Aid)'
        : '⚓ Kemal Reis stays a Nasrid naval leader (North African Aid)';
    case 'tm_settlement_founded':
      return `🏗 ${f(d.faction)} founds a settlement at <strong>${esc(d.colony_name || d.colony || '?')}</strong> (${esc(d.zone_name || '')}): `
        + `the Nao ${esc(d.nao_name || '')} goes to the Turn Track${d.loot_lost ? '; its cargo is lost' : ''}${d.vp ? `; ${f(d.vp_to)} +${d.vp} VP (Overseas Voyage)` : ''}`
        + `${(d.warnings || []).length ? ` <span class="text-muted">⚠ ${d.warnings.map(esc).join('; ')}</span>` : ''}`;
    case 'colony_owner_changed': {
      const cn = esc((d.colony||'?').replace(/_/g,' ')).replace(/\b\w/g, c => c.toUpperCase());
      return `${f(d.actor_faction || d.new_owner)} changed <strong>${cn}</strong> owner: ${f(d.old_owner)} → ${f(d.new_owner)}${d.fortress_removed ? ' (its fortress is removed)' : ''}`;
    }
    case 'colony_refill': {
      const cn = esc((d.colony||'?').replace(/_/g,' ')).replace(/\b\w/g, c => c.toUpperCase());
      const owner = d.owner_faction || d.faction;
      return d.auto
        ? `[AUTO] refilled <strong>${cn}</strong> for ${f(owner)}`
        : `${f(d.faction)} refilled a resource in <strong>${cn}</strong>`;
    }
    case 'colony_take_to_hand': {
      const cn = esc((d.colony||'?').replace(/_/g,' ')).replace(/\b\w/g, c => c.toUpperCase());
      return `${f(d.faction)} took resource from <strong>${cn}</strong> to hand`;
    }
    case 'colony_resource_returned': {
      const cn = esc((d.colony||'?').replace(/_/g,' ')).replace(/\b\w/g, c => c.toUpperCase());
      return `Settlement at <strong>${cn}</strong> removed: its resource goes back on top of the deck`;
    }
    case 'colony_discard': {
      const cn = esc((d.colony||'?').replace(/_/g,' ')).replace(/\b\w/g, c => c.toUpperCase());
      return `${f(d.faction)} discarded resource from <strong>${cn}</strong>`;
    }
    case 'colony_send_to_loot': {
      const cn = esc((d.colony||'?').replace(/_/g,' ')).replace(/\b\w/g, c => c.toUpperCase());
      return `${f(d.faction)} sent resource from <strong>${cn}</strong> to ${f(d.target_faction)}'s loot${_lootCtnTag(d.target_faction, d.container)}`;
    }
    case 'caravan_send_to_hand': {
      const cn = esc((d.colony||'?').replace(/_/g,' ')).replace(/\b\w/g, c => c.toUpperCase());
      return `${f(d.faction)} sent caravan from <strong>${cn}</strong> to ${f(d.target_faction)}'s hand`;
    }
    case 'ocean_random_to_hand': {
      const cn = esc((d.colony||'?').replace(/_/g,' ')).replace(/\b\w/g, c => c.toUpperCase());
      return `${f(d.faction)} took random resource from ${esc(d.ocean||'?')} (<strong>${cn}</strong>)`;
    }
    case 'ocean_random_discard': {
      const cn = esc((d.colony||'?').replace(/_/g,' ')).replace(/\b\w/g, c => c.toUpperCase());
      return `${f(d.faction)} discarded random resource from ${esc(d.ocean||'?')} (<strong>${cn}</strong>)`;
    }
    case 'ocean_random_to_loot': {
      const cn = esc((d.colony||'?').replace(/_/g,' ')).replace(/\b\w/g, c => c.toUpperCase());
      return `${f(d.faction)} sent random from ${esc(d.ocean||'?')} (<strong>${cn}</strong>) to ${f(d.target_faction)}'s loot${_lootCtnTag(d.target_faction, d.container)}`;
    }
    case 'cards_dealt':      return `Cards dealt: ${Object.entries(d.drawn || {}).map(([fac, n]) => `${fac.toUpperCase()} ×${n}`).join(', ')}`;
    case 'card_entered_deck':return `Card entered deck: ${d.card_name} (${d.deck_type})`;
    case 'draw_card': {
      const _dt = d.deck_type;
      const _item = _dt === 'treasures' ? 'treasure'
        : _dt === 'naval'    ? 'naval resource'
        : _dt === 'caravan'  ? 'caravan resource'
        : 'card';
      return `${f(d.faction)} drew a ${esc(_item)}`;
    }
    case 'play_ops':         return `${f(d.faction)} played as ops: ${esc(d.card_name)} (${d.ops_used ?? '?'} ops)${note(d.notes)}`;
    case 'play_event': {
      const isMand  = d.card_type === 'mandatory';
      const label   = d.forced_dual
        ? `played aligned (${(d.aligned_faction || '?').toUpperCase()}) event & CP`
        : isMand ? 'played MANDATORY event & ops' : 'played event';
      const opsTag  = d.ops_used != null ? ` <span class="text-muted text-xs">(${d.ops_used} ops)</span>` : '';
      // TM and IE: the name shows the card on hover, so its text waits folded (25 Dec 2026)
      const text    = d.card_description ? `<div class="log-card-desc">${esc(d.card_description)}</div>` : '';
      const desc    = text && ['tm', 'ie'].includes(currentGame?.game_type_code)
        ? `<details class="log-card-more"><summary>Card text</summary>${text}</details>` : text;
      const notes   = note(d.notes);
      return `${f(d.faction)} ${label}: ${esc(d.card_name)}${opsTag}${desc}${notes}`;
    }
    case 'discard_from_hand':return `${f(d.faction)} discarded: ${esc(d.card_name)}${note(d.notes)}`;
    case 'tm_hc_auto_discarded':
      return `[AUTO] discarded ${f(d.faction)}'s 3rd HC (<strong>${esc(d.card_name || '?')}</strong>) — 2 HC/turn limit`;
    case 'auto_heal_orphan_card':
      return `[AUTO] returned <strong>${esc(d.card_name || '?')}</strong> to ${f(d.faction)}'s hand (orphaned from a completed Headlines/Election phase)`;
    case 'headlines_advance_stale':
      return `⚠️ Headlines advance ignored — ${f(d.faction)} was rank #${d.player_rank ?? '?'} but current rank is already #${d.current_rank ?? '?'}`;
    case 'give_card': {
      const giveItem = d.deck_type === 'treasures' || d.is_treasure ? 'treasure'
        : d.deck_type === 'naval' ? 'naval resource'
        : d.deck_type === 'caravan' ? 'caravan resource'
        : 'card';
      const action = d.random
        ? `${f(d.from_faction)} gave a random ${giveItem} to ${f(d.to_faction)}`
        : `${f(d.from_faction)} gave a specific ${giveItem} to ${f(d.to_faction)}`;
      return `${action}${note(d.notes)}`;
    }
    case 'random_discard':   return `${f(d.faction)} randomly discarded${d.exclude_mandatory ? ' (kept mandatory)' : ''}: ${esc(d.card_name)}`;
    case 'retrieve_from_discard': {
      const isHC = d.from_pile === 'hc_discarded';
      const pile = isHC ? 'HC discard pile' : `${d.deck_type} discard pile`;
      return isHC
        ? `${f(d.faction)} retrieved a home card from the ${pile}`
        : `${f(d.faction)} retrieved ${esc(d.card_name)} from the ${pile}`;
    }
    case 'card_returned_to_deck': return `${f(d.faction)} returned a ${d.deck_type === 'treasures' ? 'treasure' : 'card'} to the deck`;
    case 'secret_discard_hc':return `${f(d.faction)} secretly discarded an HC`;
    case 'show_hand_public': {
      const _list = (d.cards || [])
        .map(c => `${esc(c.card_natural_id || '?')} ${esc(c.card_name || '?')} (${c.ops_value ?? '?'} CP)`)
        .join(', ');
      return `${f(d.from_faction)} revealed their whole hand to the table — ${d.count} card(s): ${_list || '—'}${note(d.notes)}`;
    }
    case 'show_cards': {
      const item = d.item_type === 'treasure' ? 'treasure(s)' : d.item_type === 'mixed' ? 'card(s)/treasure(s)' : 'card(s)';
      const how  = d.show_type === 'hand' ? ' (full hand)' : '';
      return `${f(d.from_faction)} privately showed ${d.count} ${item}${how}${note(d.notes)}`;
    }
    case 'player_passed':    return d.auto
      ? `[AUTO] passed ${f(d.faction)}'s turn (empty hand)`
      : (d.once ? `${f(d.faction)} passes this impulse (11.0)` : `${f(d.faction)} passed their turn`) + (d.planned ? ' (decided ahead)' : '');
    case 'tm_impulse_gate': return d.after_action
      ? `⏸ A moment for response cards after ${f(d.next)}'s last action`
      : `⏳ A moment for response cards before ${f(d.next)}'s impulse begins`;
    case 'tm_passage_asked': return `⚓ ${f(d.asker)} asks ${(d.holders || []).map(f).join(' or ')} for passage through ${esc(d.name || d.passage || '')}`;
    case 'tm_passage_answered': return `⚓ ${f(d.by)} ${d.yes ? '<strong>grants</strong>' : 'refuses'} ${f(d.asker)} passage through ${esc(d.name || d.passage || '')}${d.yes ? ' (for this turn)' : ''}`;
    case 'tm_impulse_extended': return d.kind === 'mesta'
      ? `🐑 ${f(d.faction)} extends its impulse with the extra Mesta roll (20.9; ${d.militia} militia in Brittany): ${(d.trade || {}).dice ? `${(d.trade.dice || []).join('+')}${(d.trade.mods || []).length ? ` +${d.trade.mods.reduce((t, x) => t + x[1], 0)}` : ''} = ${d.trade.total}, ` : ''}${(d.trade || {}).won ? `${d.trade.won} resource${d.trade.won > 1 ? 's' : ''}` : 'no resource'}`
      : `🏝 ${f(d.faction)} extends its impulse by moving ${esc(d.leader_name || d.leader)} from ${esc(d.from_name || d.from || '')} to ${esc(d.to_name || d.to)}, at no cost (16.3)`;
    case 'tm_impulse_done':  if (d.granted) return `${f(d.faction)} ends the CP the event gave${d.cp_left ? ` (${d.cp_left} CP unspent, lost)` : ''} · <strong>${f(d.next)} goes on with its impulse</strong>`;
      return `${f(d.faction)} ends its impulse${d.cp_left ? ` (${d.cp_left} CP unspent, lost)` : ''} · ${d.next ? `<strong>${f(d.next)} is up next</strong>` : 'everybody has passed'}`;
    case 'tm_action_phase_over': return `Every player has passed in a row: the Action Phase is over (11.0)`;
    case 'player_unpass':    return `${f(d.faction)} resumed their turn`;
    case 'resolve_active_event': return `Active event resolved: ${esc(d.card_name)} → ${d.final_state}${note(d.notes)}`;
    case 'player_replaced':  return `[MOD] replaced ${f(d.faction)} player: ${esc(d.old_user_name)} → ${esc(d.new_user_name)}`;
    case 'game_renamed':     return `[MOD] renamed the table: "${esc(d.old_name || '')}" → "${esc(d.new_name || '')}"`;
    case 'game_restored':    return `[ADMIN] restored this game from the trash`;
    case 'moderator_added':  return `[MOD] added ${esc(d.new_user_name)} as the moderator`;
    case 'ruler_succession': {
      const newName = _rulerLookup(d.new_ruler)?.name || d.new_ruler;
      const oldName = d.old_ruler ? (_rulerLookup(d.old_ruler)?.name || d.old_ruler) : null;
      const src = d.source_card ? ` (via ${esc(d.source_card)})` : '';
      return oldName
        ? `${f(d.faction)} ruler: ${esc(oldName)} → ${esc(newName)}${src}`
        : `${f(d.faction)} ruler: ${esc(newName)}${src}`;
    }
    case 'grand_vizier_pending':
      return `${f(d.faction)} played ${esc(d.card_natural_id || '')} — awaiting [OTTOMAN]'s Grand Vizier response`;
    case 'grand_vizier_used':
      return `[OTTOMAN] used VQ-001 Grand Vizier to cancel ${esc(d.cancelled_card || '')} (played by ${f(d.cancelled_faction)})`;
    case 'grand_vizier_declined':
      return `[OTTOMAN] declined to use Grand Vizier — ${esc(d.cancelled_card || '')} resolves`;
    case 'hand_sizes_from_map': {
      const old = d.old_hand_sizes || {};
      return 'Cards next turn, from the board: ' + Object.entries(d.hand_sizes || {})
        .map(([fc, n]) => `${fc.toUpperCase()} ${old[fc] != null ? old[fc] + ' → ' : ''}${n}`).join(' · ');
    }
    case 'tm_minor_resolved': {
      const lbl = (p) => ({ muslim: 'Muslim', portugal: 'Portugal', spain: 'Spain', france: 'France' }[p] || p);
      const pn = (k) => (k || '').replace(/_/g, ' ').replace(/\b\w/g, c => c.toUpperCase());
      const why = d.mode === 'event' ? `event played by ${lbl(d.resolver)}` : d.mode === 'pope' ? `new Pope ${TM_POPES[d.pope]?.name || d.pope}`
        : d.mode === 'curia' ? 'Roman Curia' : 'all compete';
      const adj = d.adj || {};
      const detail = d.outright ? `${lbl(d.resolver)} has the highest influence (${(d.infl || {})[d.resolver]}): wins outright`
        : (d.comps || []).map((p, i) => `${lbl(p)} ${d.dice[i]}+${d.infl[p]}${adj[p] ? (adj[p] > 0 ? '+' : '') + adj[p] : ''}=${d.totals[p]}`).join(' · ')
          + (d.tie ? ` (tie → ${lbl(d.winner)})` : '');
      if (d.muslim_ally) return `${pn(d.minor)} resolved (${why}): ${detail}. ${lbl(d.winner)} wins, but being allied with a Muslim power keeps the Papacy inactive (21.7). Ally → NONE.`;
      if (d.barred) return `${pn(d.minor)} resolved (${why}): ${detail}. ${lbl(d.winner)} wins: Venice leaves its ally, but during the Ottoman-Venetian War it cannot ally with the Muslim (20.9), so it stays inactive. Ally → ${d.ally ? pn(d.ally) : 'NONE'}.`
        + ((d.moved || []).length ? ` Spaces passing: ${d.moved.join(', ')}.` : '');
      return `${pn(d.minor)} resolved (${why}): ${detail}. ${lbl(d.winner)} ${d.activates ? 'ACTIVATES' : 'DEACTIVATES'}. `
        + `Ally → ${d.ally ? pn(d.ally) : 'NONE'}.` + ((d.moved || []).length ? ` Spaces passing: ${d.moved.join(', ')}.` : '')
        + ((d.displaced || []).length ? ` Displaced (12.5): ${d.displaced.map(esc).join('; ')}.` : '')
        + ((d.returned || []).length ? ` Its units go home (21.4): ${d.returned.map(esc).join('; ')}.` : '')
        + ((d.wars_ended || []).length ? ` Its war with ${d.wars_ended.map(esc).join(' and ')} is over (21.2).` : '');
    }
    case 'tm_engage_start': case 'tm_engage_card': case 'tm_engage_intercept': case 'tm_engage_enter': case 'tm_engage_avoid':
    case 'tm_engage_pursuit': case 'tm_engage_losses': case 'tm_engage_withdraw': case 'tm_engage_withdrawn': case 'tm_engage_end':
    case 'tm_battle_start': case 'tm_battle_charge': case 'tm_battle_surprise': case 'tm_battle_roll': case 'tm_battle_result':
    case 'tm_battle_capture': case 'tm_battle_retreat': case 'tm_battle_cancel': case 'tm_battle_leadership':
    case 'tm_battle_heavy_cavalry': case 'tm_battle_break': case 'tm_battle_relief':
    case 'tm_naval_outbreak': case 'tm_naval_start': case 'tm_naval_enter': case 'tm_naval_intercept': case 'tm_naval_avoid': case 'tm_naval_avoid_end':
    case 'tm_naval_card': case 'tm_naval_combat': case 'tm_naval_roll': case 'tm_naval_result': case 'tm_naval_losses': case 'tm_naval_retreat':
    case 'tm_piracy_start': case 'tm_piracy_defence': case 'tm_piracy_roll': case 'tm_piracy_awards': case 'tm_ferdinand_flipped':
    case 'tm_ocean_piracy_start': case 'tm_ocean_piracy_defence': case 'tm_ocean_piracy_roll': case 'tm_ocean_piracy_resource':
    case 'tm_ocean_piracy_awards': case 'tm_ocean_piracy_keep': case 'tm_ocean_piracy_home':
      return _tmEngageLine(e.action_type, d);
    case 'tm_move':
      return (d.text || '').replace(/^⤳ /, '') + ((d.notes || []).length ? ` (${d.notes.join('; ')})` : '')
        + (d.siege ? ' · under siege from now (an empty fortification)' : '')
        + (d.warning ? ` · ⚠ ${d.warning}` : '')
        + ((d.warnings || []).length ? ` · ⚠ outside the rules: ${d.warnings.join('; ')}` : '');
    case 'tm_nao_voyage': {
      const P = ({ muslim: 'Muslim', portugal: 'Portugal', spain: 'Spain', france: 'France' })[d.player] || d.player;
      const z = (x) => String(x || '').replace('ocean_', 'Ocean Zone ').replace('built_naos', 'the Built Naos box').replace('turn_track', 'the Turn Track');
      const nav = (d.navigation || []).map(n => `Navigation ${esc(n.nao)} ${n.dice.join('+')}: ${n.result === 'ok' ? 'no effect' : n.result}`);
      const t = d.terra ? `Terra Incognita ${esc(d.terra.nao)} ${d.terra.dice.join('+')}${d.terra.mods ? ` +${d.terra.mods}` : ''}: ${({ explored: 'explored', cartography: 'explored, 1 Cartography VP', damaged: 'damaged, back where it started', sunk: 'sunk', stay: 'no effect (Experienced Pilot), it does not advance' })[d.terra.result] || d.terra.result}` : null;
      return `🧭 ${P}'s Naos sail from ${esc(z(d.from))} to ${esc(z(d.to))}: ${[...nav, t].filter(Boolean).join(' · ') || 'an explored zone, no roll'}${(d.moved || []).length ? '' : ' · none arrives'}${d.loot_lost ? '; its cargo is lost' : ''}${(d.warnings || []).length ? ` · ⚠ ${d.warnings.map(esc).join('; ')}` : ''}`;
    }
    case 'tm_plague_leave':
      return `⚕ Leaving ${esc(d.place)} with the Plague (13.1): ${(d.unit_dice || []).join(' ')}${(d.unit_dice || []).length ? ` → ${d.hits} unit${d.hits === 1 ? '' : 's'} lost` : ''}${Object.keys(d.leader_dice || {}).length ? `; leaders ${Object.entries(d.leader_dice).map(([k, v]) => `${esc(k)} ${v}`).join(', ')}${(d.leaders_out || []).length ? ` → ${d.leaders_out.map(esc).join(', ')} to the Turn Track` : ''}` : ''}`;
    case 'tm_plague_losses':
      return `⚕ Lost to the Plague in ${esc(d.place)}: ${d.lost ? esc(d.lost) : 'no unit'}${(d.leaders || []).length ? `; ${d.leaders.map(esc).join(', ')} to the Turn Track` : ''}${d.auto ? '' : ' (chosen by its player)'}`;
    case 'tm_cp_spent':
      return `⏱ ${f(d.faction)} spends ${d.cp} CP: ${esc(d.label || d.action)}${d.note ? ` (${esc(d.note)})` : ''}${d.auto ? '' : ' · noted by the player'}`;
    case 'tm_event_cp':
      return `⏱ ${f(d.faction)}: the event gave ${d.cp} CP`;
    case 'cos_setup_1110': {
      const n = (d.out_of_play || []).length;
      const ip = Object.entries(d.in_play || {}).map(([w, c]) => `${esc(c)} (${w === 'tripoli' ? 'Tripoli' : f(w)})`).join(', ');
      const off = Object.entries(d.offers || {}).filter(([, cs]) => cs.length > 1).map(([w, cs]) => `${f(w)}: ${cs.map(esc).join(' or ')}`).join('; ');
      const uq = Object.entries(d.uniques_dealt || {}).length;
      return `🏰 The 1110 decks: ${n} cards of 1095 out of play; in play ${ip || 'none'}; ${(d.rare_discarded || {}).main || 0} rare Main Events and ${(d.rare_discarded || {}).response || 0} rare Responses to the discard pile; ${uq ? `a unique card dealt to each of ${uq} players, the rest in the top 30` : `${(d.top30 || {}).main || 0} unique cards of 1095 and 1110 shuffled into the top 30 of the Main Event deck`}; ${d.deal_pending ? 'the hands are dealt once every power has made its opening choice' : 'each player drew to 3 Main Events and 3 Responses'}.${off ? ` To choose (keep one, the other goes back face down into the top 30): ${off}.` : ''}${(d.missing || []).length ? ` Not among the current cards: ${(d.missing || []).map(esc).join(', ')}.` : ''} <span class="auto-badge auto-full" title="Done by CASTLE">⚙ auto</span>`;
    }
    case 'cos_new_year': {
      const dr = Object.entries(d.drawn || {}).map(([w, x]) => `${f(w)} ${x.main || 0}+${x.response || 0}`).join(', ');
      return `🏰 New Year: the draw to 3 Main Events and 3 Responses${dr ? ` (${dr})` : ''}${d.uniques_dealt ? `; the decade's unique cards, one each, the rest in the top 30` : ''} <span class="auto-badge auto-full" title="Done by CASTLE">⚙ auto</span>`;
    }
    case 'cos_board': {
      const ls = (d.lines || []).map(esc).join('; ');
      return `🗺 ${d.faction ? `${f(d.faction)}: ` : ''}${ls}${d.more ? ` and ${d.more} more` : ''}`;
    }
    case 'cos_board_1110':
      return `🗺 The 1110 markers on the map: the year and turn, Baghdad's policy (Central), religious fervor (Latin War!, Sunni 2nd box, Shia centre) and the Italian Quarters (${d.placed || 0} pieces).${(d.missing_places || []).length ? ` Not on the 2026 map: ${(d.missing_places || []).map(esc).join(', ')}.` : ''} The rest of the set-up is listed under the map. <span class="auto-badge auto-full" title="Done by CASTLE">⚙ auto</span>`;
    case 'cos_relations': {
      const ls = (d.lines || []).map(esc).join('; ');
      return `🤝 ${d.faction ? `${f(d.faction)}: ` : ''}${ls || 'no change'}${d.more ? ` and ${d.more} more` : ''}`;
    }
    case 'cos_relations_resolved': {
      const ls = (d.lines || []).map(esc).join('; ');
      return `🤝 Relations resolved, turn ${d.turn ?? '?'}: ${(d.rolls || []).length} checks rolled (2d6). ${ls || 'Nothing changed.'} <span class="auto-badge auto-full" title="Done by CASTLE">⚙ auto</span>`;
    }
    case 'cos_relations_year_end': {      // once a year, until 24 Dec 2026
      const ls = (d.lines || []).map(esc).join('; ');
      return `🤝 The year's end, relations: ${(d.rolls || []).length} checks rolled (2d6). ${ls || 'Nothing changed.'} <span class="auto-badge auto-full" title="Done by CASTLE">⚙ auto</span>`;
    }
    case 'cos_bid':
      return `🤫 ${f(d.faction)} has bid for the turn order`;
    case 'cos_bids_revealed':
      if (d.pass_time || !d.queue) return `📣 ${(d.lines || []).map(esc).join('. ')} <span class="auto-badge auto-full" title="Done by CASTLE">⚙ auto</span>`;
      return `📣 The bids are revealed: ${(d.queue || []).map(w => `${f(w)} ${(d.bids || {})[w] ?? 0}`).join(', ')}. They choose in that order.${(d.lines || []).slice(1).map(l => ` ${esc(l)}.`).join('')} <span class="auto-badge auto-full" title="Done by CASTLE">⚙ auto</span>`;
    case 'cos_ruling':
    case 'cos_option':
      return `⚖ ${(d.lines || []).map(esc).join('. ')}`;
    case 'cos_peace_end':
      return `⏩ ${(d.lines || []).map(esc).join('. ')}`;
    case 'cos_order_pick':
      return `🔀 ${(d.lines || []).map(esc).join('. ')}`;
    case 'cos_main_chosen':
      return `🂠 ${f(d.faction)} puts a Main Event face down (+${d.cp ?? 0} CP${d.rule ? `; ${esc(d.rule)} of ${d.printed}` : ''})`;
    case 'cos_vp':
      return `🏅 ${f(d.power)} ${esc(d.label || d.field)}: ${esc(d.before ?? '?')} → ${esc(d.after)} (${d.total} VP)`;
    case 'cos_victory':
      return `🏆 ${d.power ? `${f(d.power)} wins` : 'Victory to settle'}: ${esc(d.how || '')}`;
    case 'cos_main_revealed':
      if (d.proxy) return d.card ? `🃏 ${f(d.faction)}, a proxy: ${d.by ? `${f(d.by)} flips` : 'the top card is'} <strong>${esc(d.card.name)}</strong> (${d.card.cp ?? 0} CP)${d.card.description ? `: ${esc(d.card.description)}` : ''}${d.unique ? ' · unique: out of play' : ''}`
        : `🃏 ${f(d.faction)}, a proxy: the Main Event deck is empty`;
      return d.card ? `🃏 ${f(d.faction)} reveals <strong>${esc(d.card.name)}</strong> (${d.card.cp ?? 0} CP)${d.card.description ? `: ${esc(d.card.description)}` : ''}${d.unique ? ' · unique: out of play' : ''}`
        : `🃏 ${f(d.faction)} has no face-down Main Event to reveal`;
    case 'cos_council':
      return `🏛 ${f(d.faction)} calls a ${esc(d.council)} council (${d.cost ?? 0} CP); ${f(d.next)} is the active player`;
    case 'cos_council_refresh':
      return `🏛 ${f(d.faction)} refreshes the ${esc(d.council)} council token (${d.cost ?? 15} CP)`;
    case 'cos_neutralize':
      return `🚫 ${(d.lines || []).map(esc).join('. ')}`;
    case 'cos_setup_item':
    case 'cos_interim_step':
      return `☑ ${d.faction ? `${f(d.faction)}: ` : ''}${(d.lines || []).map(esc).join('. ')}`;
    case 'cos_offboard':
      return `💰 ${(d.lines || []).map(esc).join('. ')} <span class="auto-badge auto-full" title="Rolled by CASTLE">⚙ auto</span>`;
    case 'cos_pass':
      return `⏭ ${(d.lines || []).map(esc).join('. ')}`;
    case 'cos_interim_end':
      return `⏩ End of the interim of turn ${d.turn ?? '?'}. ${(d.lines || []).map(esc).join('. ')}`;
    case 'cos_cp':
      return `🪙 ${f(d.faction)} CP: ${d.before ?? '?'} → ${d.after}${d.why ? ` (${esc(d.why)})` : ''}`;
    case 'cos_dice':
      return `🎲 ${d.faction ? `${f(d.faction)}: ` : ''}${d.n} ${esc(d.label || d.kind)} ${d.n === 1 ? 'die' : 'dice'}${d.why ? ` (${esc(d.why)})` : ''}: ${esc(d.text || '')} <span class="auto-badge auto-full" title="Rolled by CASTLE">⚙ auto</span>`;
    case 'cos_control':
      return `🏴 ${d.faction ? `${f(d.faction)}: ` : ''}${(d.lines || []).map(esc).join('. ')}`;
    case 'cos_trade':
      return `💰 ${(d.lines || []).map(esc).join('. ')} <span class="auto-badge auto-full" title="Counted by CASTLE from the map">⚙ auto</span>`;
    case 'cos_attrition':
      return `🏜 ${d.faction ? `${f(d.faction)}: ` : ''}${(d.lines || []).map(esc).join('. ')} <span class="auto-badge auto-full" title="Rolled by CASTLE">⚙ auto</span>`;
    case 'cos_wages':
      return `💸 ${(d.lines || []).map(esc).join('. ')} <span class="auto-badge auto-full" title="Worked out by CASTLE from the counts the power gave">⚙ auto</span>`;
    case 'cos_foreign_trade':
      return `⚓ ${(d.lines || []).map(esc).join('. ')} <span class="auto-badge auto-full" title="Worked out by CASTLE from the counts the power gave">⚙ auto</span>`;
    case 'cos_construction':
      return `🏗 Construction: ${(d.lines || []).map(esc).join(' · ')} <span class="auto-badge auto-full" title="Done by CASTLE on the map's tiles">⚙ auto</span>`;
    case 'cos_harvest':
      return `🌾 ${(d.lines || []).map(esc).join('. ')} <span class="auto-badge auto-full" title="Counted by CASTLE from the map">⚙ auto</span>`;
    case 'cos_move_roll':
      return `🐎 ${(d.lines || []).map(esc).join('. ')} <span class="auto-badge auto-full" title="Rolled by CASTLE and kept hidden">⚙ auto</span>`;
    case 'cos_move_step':
    case 'cos_move_end':
    case 'cos_move_split':
    case 'cos_move_merge':
      return `🐎 ${(d.lines || []).map(esc).join('. ')}`;
    case 'cos_battle_open':
      return `⚔ Battle at ${esc(d.where)}: ${(d.attackers || []).map(f).join(', ')} attack ${(d.defenders || []).map(f).join(', ')}${d.fortified ? ' (inside fortifications)' : ''}${Object.keys(d.managers || {}).length ? ` (${Object.entries(d.managers).map(([w, m]) => `${f(w)} managed by ${f(m)}`).join('; ')})` : ''}`;
    case 'cos_nobles':
      return `👑 ${d.faction ? `${f(d.faction)}: ` : ''}${(d.lines || []).map(esc).join('; ')}${d.more ? ` (and ${d.more} more)` : ''}`;
    case 'cos_timer':
      return `⏳ ${d.faction ? `${f(d.faction)}: ` : ''}${(d.lines || []).map(esc).join('; ')}`;
    case 'cos_battle_boxes':
      return `⚔ ${f(d.faction)} at ${esc(d.where || '')}: ${d.reserve || 0} in reserve, ${d.routed || 0} routed, ${d.pursuing || 0} pursuing${d.note ? ` (${esc(d.note)})` : ''}`;
    case 'cos_battle_pairs':
      return `⚔ ${f(d.faction)} pairs off at ${esc(d.where || '')}: ${(d.pairs || []).map(p => `${(p.attackers || []).map(f).join(' + ')} against ${(p.defenders || []).map(f).join(' + ')}`).join('; ')}`;
    case 'cos_tactic_in':
      return `🤫 ${f(d.faction)} has chosen a tactic (engagement ${d.engagement ?? '?'})`;
    case 'cos_tactics_revealed': {
      const ps = Object.entries(d.picks || {}).map(([w, p]) => `${f(w)} ${esc(({ F: 'Feint', S: 'Skirmish', VS: 'Vanguard Strike', FD: 'Full Deployment', FR: 'Fighting Retreat' })[p.tactic] || p.tactic)} (${p.units})${p.noble ? ` with ${esc(p.noble)}` : ''}`).join('; ');
      return `⚔ ${esc(d.where || '')}, engagement ${d.engagement}: ${ps}${(d.warnings || []).length ? `. ⚠ ${(d.warnings || []).map(esc).join('; ')}` : ''} <span class="auto-badge auto-full" title="Revealed together by CASTLE">⚙ auto</span>`;
    }
    case 'cos_engagement_rolled':
      return `🎲 ${(d.lines || []).map(esc).join(' ')} <span class="auto-badge auto-full" title="Rolled by CASTLE">⚙ auto</span>`;
    case 'cos_battle_next':
      return `⚔ ${esc(d.where || '')}: engagement ${d.engagement}`;
    case 'cos_battle_end':
      return `🏳 The battle at ${esc(d.where || '')} is over${d.result ? `: ${esc(d.result)}` : ''}`;
    case 'cos_treasury':
      return `💰 ${f(d.power)} treasury: ${d.before ?? '?'} → ${d.after}`;
    case 'cos_offer_kept':
      // secret (Daniel Hartsig, 18 Dec 2026): never the names, not even in an older entry
      return `🏰 ${f(d.faction)} has made its opening choice: one card kept, the other back face down to its deck`;
    case 'cos_deal_1110': {
      const dr = Object.entries(d.drawn || {}).map(([w, x]) => `${f(w)} ${x.main || 0}+${x.response || 0}`).join(', ');
      return `🏰 Every power has chosen: ${(d.top30 || {}).main || 0} unique cards of 1095 and 1110 (the returned ones with them) shuffled into the top 30 of the Main Event deck${(d.top30 || {}).response ? `, ${d.top30.response} into the Response deck's` : ''}; each player draws to 3 Main Events and 3 Responses${dr ? ` (${dr})` : ''} <span class="auto-badge auto-full" title="Done by CASTLE">⚙ auto</span>`;
    }
    case 'tm_action':
      return `📋 ${f(d.faction)}: ${esc(d.label || d.action)} (${d.cp ? `${d.cp} CP` : 'free'}), ${esc(d.where || '')}${d.nao ? ` (Nao ${esc(d.nao)}, drawn at random)` : ''}${d.note ? `: ${esc(d.note)}` : ''}${(d.naval_retreats || []).map(r => `; ${esc(r.what || 'ships')} of ${f(r.power)} ${r.eliminated ? 'eliminated (no free Sea Zone)' : r.choose ? `must retreat; their owner chooses: ${esc(r.choose.join(', '))}` : `retreat to ${esc(r.to)}`} (12.2)`).join('')} <span class="auto-badge auto-full" title="Done by CASTLE from the action menu">⚙ auto</span>`;
    case 'tm_negotiation_ready':
    case 'ie_negotiation_ready':
      return `🗣 ${factionTag(d.faction)} ${d.ready ? 'is Ready: done negotiating' : 'is not Ready after all'}`;
    case 'tm_negotiation_over':
      return `🗣 The negotiation is over${d.by_moderator ? ' (the moderator ended it)' : ''}: the announcements of deals begin, in impulse order`;
    case 'ie_negotiation_over':
      return `🗣 The negotiation is over${d.by_moderator ? ' (the moderator ended it)' : ''}: the announcements of card draws begin, in turn order (11.1)`;
    case 'ie_negotiation_gate':
      return `🗣 The moderator switched ${d.on ? 'on' : 'off'} the Ready gate before the Diplomacy's announcements`;
    case 'game_end_pending':
      return `🏁 The game has ended (${esc(_END_WHY[d.why] || d.why || '')}): it waits for the moderator to confirm the end`;
    case 'game_end_confirmed':
      return '🏁 The moderator confirmed the end of the game';
    case 'moderator_undo':
      return `↶ The moderator undid ${d.decisions} decision${d.decisions === 1 ? '' : 's'}${d.log_from != null ? ` (journal #${d.log_from}${d.log_to !== d.log_from ? `–#${d.log_to}` : ''}, struck through)` : ''}: the game is back as it was before them. Dice already rolled stay used.`;
    case 'tm_action_undone':
      return `↶ ${f(d.faction)} undoes: ${esc(d.label || '')}${d.where ? `, ${esc(d.where)}` : ''} (${d.cp ? `${d.cp} CP given back` : 'free'})`;
    case 'tm_card_taken_back':
      return `↩ ${f(d.faction)} takes ${esc(d.card_name || 'the card')} back into the hand, unused: the impulse begins again`;
    case 'tm_impulse_warning':
      return `⏱ Out of impulse order: ${esc(d.warning || '')}`;
    case 'tm_siege_start': return `Siege of ${d.place} by ${({ muslim: 'Muslim', portugal: 'Portugal', spain: 'Spain', france: 'France' })[d.besieger] || d.besieger}${d.inside ? ` (${d.inside} inside)` : ' (empty)'}${d.detected ? ' — begun by its player: the stack was already there, so it may be assaulted at once' : ''}`;
    case 'tm_event': {
      const who = f(d.player);
      const vp = d.vp ? ` · +${d.vp} VP` : '';
      // a Foreign War: its enemy placed, or (20.9) its power's units sent onto the card
      const fwLine = (war, kind) => d.deployed
        ? `⚔ ${war}: ${who} sends ${d.units ?? (d.deployed || []).length} unit${d.units === 1 ? '' : 's'} onto the card${(d.deployed || []).length ? ` (${d.deployed.map(esc).join(', ')})` : ''}${d.leader ? `, with ${esc(d.leader)}` : ''}`
        : `⚔ ${war}: ${d.independents ?? '?'} ${kind} units on the card`;
      const nob = (d.nobles || []).map(n => `${esc(n.house)} ${n.from < 0 ? 'start' : n.from}→${n.to < 0 ? 'start' : n.to}${n.vp ? ' (+1 VP)' : ''}`).join(', ');
      const T = {
        'TM-014': () => `⚓ Portugal, Master of the Atlantic: ${d.n} port${d.n === 1 ? '' : 's'}${(d.ports || []).length ? ` (${d.ports.map(esc).join(', ')})` : ''}${d.die != null ? ` · die ${d.die}` : ''}${d.vp ? ` → ${d.vp} VP` : d.card ? ' → a card for Portugal' : ' → no VP'}`,
        'TM-016': () => fwLine('War against Burgundy', 'independent'),
        'TM-017': () => fwLine('War in Brittany', 'independent'),
        'TM-024': () => fwLine('Tribal Insurrection', 'tribal'),
        'TM-070': () => d.all_loyal ? `👑 Consolidation of Power: every house already loyal → 2 VP for France` : `👑 Consolidation of Power (${who}): ${nob}`,
        'TM-077': () => `👑 French Court Intrigue (${who}): ${nob}`,
        'TM-085': () => `🔥 Peasant Revolts (${who}): unrest in ${(d.unrest || []).map(esc).join(', ')}`,
        'TM-102': () => `🔥 Catalan Remences (${who}): unrest in ${(d.unrest || []).map(esc).join(', ') || 'no space'}${vp}`,
        'TM-086': () => d.leader ? `🍷 Poisoned Wine (${who}): ${esc(d.leader)} leaves ${esc(d.from)} for the Turn Track` : `🍷 Poisoned Wine: no leader on the map`,
        'TM-088': () => `🎓 Rise of Universities (${who}): ${d.developed ? 'the box is developed' : d.choice === 'dev' ? 'a development marker' : 'the VP'}${vp}`,
        'TM-091': () => `🧭 School of Sagres (${who})${vp ? `: Henry the Navigator${vp}` : ''}`,
        'TM-105': () => `🧭 Maritime Technology for ${f(d.for)}`,
        'TM-117': () => `☠ The Plague (${who}): Plague in ${(d.plague || []).map(esc).join(', ')}`,
      }[d.nid];
      if (T) return T();
      // batch 2 and on: what the event changed, from its fields
      const P = (q) => q ? factionTag(q) : 'the Winter';
      const parts = [];
      if (d.skipped) return `🕊 ${esc(d.minor)}: no status check (${esc(d.skipped)})`;
      if ((d.infl || []).length) parts.push('influence ' + d.infl.map(c => `${esc(c.minor)} ${factionTag(c.player)} ${c.from}→${c.to}`).join(', '));
      if ((d.deactivated || []).length) parts.push('deactivated ' + d.deactivated.map(x => esc(x.minor) + ((x.moved || []).length ? ` (${x.moved.map(esc).join(', ')} back to it)` : '')
        + ((x.displaced || []).length ? `; displaced: ${x.displaced.map(esc).join('; ')}` : '')
        + ((x.returned || []).length ? `; its units go home: ${x.returned.map(esc).join('; ')}` : '')).join(', '));
      if (Array.isArray(d.returned) && d.returned.length) parts.push(`Christian control off ${d.returned.map(esc).join(', ')}`);
      if ((d.displaced || []).length) parts.push(`displaced: ${d.displaced.map(esc).join(', ')}`);
      if (d.eliminated) parts.push(`eliminated: ${esc(d.eliminated)}`);
      if (d.ferdinand) parts.push(`Ferdinand to ${esc(d.ferdinand)}`);
      if ((d.roussillon || []).length) parts.push(`Roussillon to Aragon: ${d.roussillon.map(esc).join(', ')}`);
      if (!Array.isArray(d.returned)) Object.entries(d.returned || {}).forEach(([q, xs]) => parts.push(`${f(q)} gives back ${xs.map(esc).join(', ')}`));
      if (d.vp_to) parts.push(`${f(d.vp_to)} +${d.vp} Barcelona VP`);
      if (d.peace) parts.push('Spain and France at peace');
      if (d.excommunicated) parts.push(`${f(d.excommunicated)} ${d.discarded ? 'discards a card at random' : 'has no card to discard'}`);
      if (d.war) parts.push(`a Crusade: war on ${esc(d.war)}`);
      Object.entries(d.papal_vp || {}).forEach(([q, n]) => parts.push(`${f(q)} +${n} VP for returning Rome or Ravenna (21.7)`));
      if ((d.wars_ended || []).length) parts.push(`the new Pope ends the war with ${d.wars_ended.map(f).join(', ')}`);
      if ((d.restored || []).length) parts.push(`restored: ${d.restored.map(esc).join(', ')}`);
      if ((d.reset || []).length) parts.push(`influence back to the starting boxes in ${d.reset.map(esc).join(', ')}`);
      if (d.winner) parts.push(`${factionTag(d.winner)} won the Papacy's check${d.card ? ' and draws a card' : ''}`);
      if (d.trade) parts.push(`${factionTag(d.trade.roller)} rolls on the ${d.trade.table === 'mesta' ? 'Mesta' : 'Mediterranean Trade'} table: ${d.trade.dice.join('+')}${(d.trade.mods || []).length ? ' +' + d.trade.mods.reduce((a, m) => a + m[1], 0) : ''} = ${d.trade.total} → ${d.trade.won ? `${d.trade.won} naval resource${d.trade.won > 1 ? 's' : ''}` : 'nothing'}`);
      if (d.dice && d.dice.length) parts.push(`dice ${d.dice.join(' ')}`);
      if (d.die != null) parts.push(`die ${d.die}`);
      if (d.drawn != null) parts.push(`${factionTag(d.drew || d.gave_to || d.player)} draws ${d.drawn} card${d.drawn === 1 ? '' : 's'}`);
      if (d.resources != null) parts.push(`${d.resources} naval resource${d.resources === 1 ? '' : 's'}`);
      if (d.minus_card) parts.push('a −1 Card marker for next turn');
      (d.stolen || []).forEach(x => parts.push(x.ok ? `a random card from ${factionTag(x.from)}'s hand to ${factionTag(x.to)}` : `${factionTag(x.from)} had no card to take`));
      if (d.captured) parts.push(`${esc(d.captured.leader)} captured in ${esc(d.captured.from)}`);
      if (d.placed) parts.push(`Boabdil placed in ${esc(d.placed)}`);
      if ((d.control || []).length) parts.push(`control of ${d.control.map(esc).join(', ')}`);
      if ((d.unrest || []).length) parts.push(`unrest in ${d.unrest.map(esc).join(', ')}`);
      if ((d.units || []).length) parts.push(d.units.map(esc).join(', '));
      if (nob) parts.push(`loyalty ${nob}`);
      if (d.war) parts.push(esc(d.war));
      if (d.vp_to) parts.push(`${factionTag(d.vp_to)} +${d.vp || 1} VP`);
      if (d.vp && !d.vp_to) parts.push(`+${d.vp} VP`);
      if (d.kemal) parts.push(esc(d.kemal));
      if (d.note) parts.push(esc(d.note));
      return `🕊 ${esc(d.name || d.nid)} (${P(d.player)}): ${parts.join(' · ') || 'nothing to change'}`;
    }
    case 'tm_event_ask': return `🃏 ${esc(d.name)}: ${f(d.player)} chooses (${esc(d.title)})`;
    case 'tm_event_queued': return `🃏 ${esc(d.name)} (${f(d.player)}) waits for the event before it`;
    case 'tm_event_by_hand': return `🃏 ${esc(d.name)}: done by hand on the map`;
    case 'tm_naval_leader_alone': return `⚓ ${esc(d.leader)}, alone in ${esc(d.place)} when enemy land units entered, goes to the Turn Track (13.1)`;
    case 'tm_leader_replaced': return `👑 ${esc(d.new)} replaces ${esc(d.old)}${d.place ? ` in ${esc(d.place)}` : d.waits ? ' (no home space under its control: it waits on the Turn Track and tries again next turn)' : d.why === 'captured' ? ' (the old one was captured: place the new one by hand)' : ' (not on the map: place the new one by hand)'}`;
    case 'tm_maximilian_relief_start':
      return `🦅 Maximilian relieves ${esc(d.place)} (20.7): 8 independent regulars join the ${d.inside} inside against the French besiegers (${d.attacker?.total ?? '?'} units against ${d.defender?.total ?? '?'}); ${f(d.player)} answers for him`;
    case 'tm_maximilian_relief':
      return d.result === 'won' ? `🦅 Maximilian breaks the siege of ${esc(d.place)}: the French retreat, ${d.garrison} independent units stay as its garrison; Maximilian leaves the map`
        : d.result === 'tie' ? `🦅 Equal hits at ${esc(d.place)}: ${d.garrison} independent units go inside, ${d.removed} removed; the siege goes on; Maximilian leaves the map`
        : `🦅 Maximilian's relief of ${esc(d.place)} is beaten: ${d.garrison ? `${d.garrison} go back inside` : 'nobody is left inside'}${d.removed ? `, ${d.removed} eliminated` : ''}; Maximilian leaves the map`;
    case 'tm_maximilian_leaders_off':
      return `🦅 ${esc((d.leaders || []).join(', '))}, left with no units against independents, to the Turn Track`;
    case 'tm_maximilian_reconquer_start':
      return `🦅 Maximilian and 8 independent regulars attack French-held ${esc(d.place)} (20.7 step 2; ${d.french} French there): a round now, and at the start of every impulse of the event's player until one side has no unit there; ${f(d.player)} answers for him`;
    case 'tm_maximilian_round':
      return `🦅 Maximilian's round at ${esc(d.place)}: ${d.kind === 'assault' ? 'an assault' : 'a field battle'} (${d.attacker} against ${d.defender})`;
    case 'tm_maximilian_refuge':
      return `🦅 France ${d.refuge ? `takes refuge inside ${esc(d.place)}: Maximilian besieges it and assaults at once` : `fights Maximilian in the field at ${esc(d.place)}`}`;
    case 'tm_maximilian_siege':
      if (!d.inside) return `🦅 No French unit is left in ${esc(d.place)}: Maximilian assaults it at the next impulse of the event's player (15.1: a fortified space is taken only by an assault)`;
      return `🦅 The French retreat inside ${esc(d.place)} (${d.inside}); Maximilian besieges it with ${d.outside} and assaults again at the next impulse of the event's player`;
    case 'tm_maximilian_reconquer_end':
      return d.result === 'taken' ? `🦅 ${esc(d.place)} falls to Maximilian: ${d.garrison} independent units stay as its garrison; Maximilian leaves the map`
        : d.result === 'beaten' ? `🦅 Maximilian is beaten at ${esc(d.place)}: his whole formation leaves the map`
        : `🦅 Maximilian has too few units left to besiege ${esc(d.place)}: his formation leaves the map`;
    case 'tm_ov_war_start':
      return `⚓ The Ottoman-Venetian War begins (20.9): a Venetian and a Spanish squadron with the Great Captain against three Ottoman squadrons with Kemal Reis; ${f(d.venice_by)} fights the Venetian one${d.venice_deactivated ? ' (Venice, the Muslim\'s ally, is deactivated)' : ''}${(d.displaced || []).length ? `; displaced: ${d.displaced.map(esc).join('; ')}` : ''}${(d.returned || []).length ? `; its units go home: ${d.returned.map(esc).join('; ')}` : ''}`;
    case 'tm_ov_war_round': {
      const c = d.christian || {}, m = d.muslim || {};
      return `⚓ Ottoman-Venetian War, ${f(d.player)} fights${d.first ? ' (the free first round)' : ''}: Christians ${(c.dice || []).join(' ')} → ${c.hits} hit${c.hits === 1 ? '' : 's'}${c.great_captain ? ` (Great Captain ${c.great_captain} ${c.great_captain === 1 ? 'die' : 'dice'})` : ''} · Muslims ${(m.dice || []).join(' ')} → ${m.hits}; ${d.ottoman_sunk} Ottoman sunk, ${d.christian_sunk} Christian sunk${(d.christian_lost || []).length ? ` (${d.christian_lost.map(esc).join(', ')})` : ''}${d.kept ? `; both fleets eliminated: the ${d.kept === 'christian' ? 'Christians' : 'Muslims'} keep one unit (16.2)` : ''}`;
    }
    case 'tm_ov_war_losses':
      return `⚓ Ottoman-Venetian War: the ${(d.lost || []).map(esc).join(', ')} squadron is sunk`;
    case 'tm_ov_war_end': {
      const home = Object.entries(d.home || {}).map(([k, v]) => `${esc(k)} to ${v ? esc(v) : '(nowhere: removed)'}`).join(', ');
      const vp = Object.entries(d.vp || {}).map(([p, n]) => `${f(p)} +${n} VP`).join(', ');
      return d.winner ? `⚓ The Ottoman-Venetian War is won by the ${d.winner === 'christian' ? 'Christians' : 'Muslims'}: ${home}${d.as ? ` (as ${esc(d.as)})` : ''}, each with a regular; ${vp}; Kemal Reis ${d.kemal ? `to ${esc(d.kemal)}` : 'leaves the game'}; the Great Captain to ${esc(d.great_captain || '?')}; the card leaves the game`
        : `⚓ The Ottoman-Venetian War ends with no fleet left on either side; the card leaves the game`;
    }
    case 'tm_tui_key_lost':
      return `Tui is no longer the Beltranejos': its square marker goes and it is a simple space again (20.4)`;
    case 'tm_maximilian_to_war':
      return `🦅 Maximilian joins the ${esc(d.war)} (20.7 step 4)`;
    case 'tm_foreign_war_start':
      return `⚔ ${f(d.player)} fights the ${esc(d.war)} (20.9): ${d.attacker?.total ?? '?'} units against ${d.defender?.total ?? '?'}`;
    case 'tm_foreign_war_end':
      return d.won
        ? `🏆 ${esc(d.war)} won by ${f(d.player)}${d.vp ? ': 1 War Winner VP' : ''}${d.home ? `; ${esc(d.what || 'the units')} back to ${esc(d.home)}` : ''}${d.stay ? `; ${esc(d.stay)}` : ''}${d.others ? `; still on the card: ${esc(d.others)} (the moderator moves them)` : ''}${d.card ? `; the card goes to the ${d.card === 'removed' ? 'removed cards (out of the game)' : 'discard pile'}` : ''}`
        : `⚔ ${esc(d.war)} goes on: ${d.independents} independent unit${d.independents === 1 ? '' : 's'} left; another Fight Foreign War action is needed`;
    case 'tm_dismount':
      return `🐎 ${d.n} ${({ castile: 'Castilian', aragon: 'Aragonese', portugal: 'Portuguese', beltranejos: 'Beltranejo', france: 'French', nasrid: 'Nasrid' })[d.power] || d.power} cavalry dismounted in ${d.place}: now regulars, for good (5.3)${d.why === 'assault' ? ', before the assault' : ''}`;
    case 'tm_siege_end': {
      const P = ({ muslim: 'Muslim', portugal: 'Portugal', spain: 'Spain', france: 'France' })[d.besieger] || d.besieger;
      if (d.result === 'taken') return `The siege of ${d.space} ends: the space is ${P}'s`;
      if (d.result === 'lifted' && !d.leaders) return `The siege of ${d.space} is lifted: ${P} has no units left there`;
      const why = d.result === 'peace' ? `The siege of ${d.space} ends with the peace (20.4)`
        : d.leaders ? `The siege of ${d.space} is lifted: ${P} has only leaders left there`
        : `The siege of ${d.space} is broken (${d.inside} inside, ${d.outside} outside)`;
      if (d.displaced) return `${why}: with no legal retreat, ${P}'s stack is displaced: ${d.displaced.map(esc).join('; ')} (12.5)`;
      return `${why}: ${P} `
        + (d.choose ? 'must choose where to retreat' : d.eliminated ? `has no legal space: eliminated${(d.captured || []).length ? ', leaders captured' : ''}` : `retreats to ${d.to}${d.artillery_eliminated ? `; ${d.artillery_eliminated} siege artillery eliminated, more than the infantry (5.3)` : ''}`) + ' (15.3)';
    }
    case 'tm_assault_start': return `${d.card ? `${({ muslim: 'Muslim', portugal: 'Portugal', spain: 'Spain', france: 'France' })[d.by] || d.by} plays ${d.card}: immediate assault. ` : ''}${({ muslim: 'Muslim', portugal: 'Portugal', spain: 'Spain', france: 'France' })[d.player] || d.player} assaults ${d.place} with ${d.what} (${d.defenders} defender${d.defenders === 1 ? '' : 's'})`
      + ((d.waived || []).length ? ` · waived by the card: ${d.waived.join('; ')}` : '')
      + ((d.warnings || []).length ? ` · ⚠ outside the rules: ${d.warnings.join('; ')}` : '');
    case 'tm_assault_roll': {
      const c = [...((d.cards || {}).att || []), ...((d.cards || {}).def || [])];
      return `Assault on ${d.place}: attacker ${(d.attacker.dice || []).join(' ') || '—'} → ${d.attacker.hits} · defender ${(d.defender.dice || []).join(' ') || '—'} → ${d.defender.hits}${c.length ? ` · cards: ${c.join(', ')}` : ''}`;
    }
    case 'tm_assault_result': return d.success
      ? `${d.no_control ? `${d.place}: the defenders are eliminated, but nobody takes control (${d.no_control})` : `${d.place} is taken: ${d.control} gains control`}${(d.captured || []).length ? `; captured: ${d.captured.join(', ')}` : ''}${(d.removed || []).length ? `; removed: ${d.removed.join(', ')}` : ''}${(d.turn_track || []).length ? `; to the Turn Track: ${d.turn_track.join(', ')}` : ''}`
      : `The assault on ${d.place} fails${d.displaced && Object.keys(d.displaced).length ? `; leaders displaced: ${Object.entries(d.displaced).map(([l, p]) => `${l} → ${p}`).join(', ')}` : ''}`;
    case 'tm_assault_alhambra': return `The Alhambra of Granada: the attacker rerolls with three fewer dice: ${(d.dice || []).join(' ') || 'no dice'} → ${d.hits} hit${d.hits === 1 ? '' : 's'} (was ${d.before})`;
    case 'tm_assault_siege_master': return `Master of Siege Artillery: ${(d.dice || []).join(' ')} → +${d.added} hits (3-6)`;
    case 'tm_battle_independents_hold':
      return `🛡 The independents hold ${esc(d.place || '')}: in an unfortified space they never retreat; not eliminated, the attacker retreats (21.8)`;
    case 'tm_assault_sack': {
      const auto = 'resource_given' in d;
      const got = (ok) => auto ? (ok ? ' (drawn)' : ' (none left)') : '';
      return `Sack: a naval resource from the pool${got(d.resource_given)}; deck roll ${(d.deck || []).join('')}${d.deck_card ? `: a card from the deck${got(d.deck_card_given)}` : ': no card'}`
        + (d.hand ? `; ${d.from_player}'s hand roll ${d.hand.join('')}${d.hand_card ? `: a card at random from it${'hand_card_given' in d ? (d.hand_card_given ? ' (taken)' : ' (none to take)') : ''}` : ': no card'}` : '')
        + (auto ? '' : ' (the draws by hand)');
    }
    case 'tm_siege_retreat': return `The besiegers of ${d.space} retreat to ${d.to} (15.3)`;
    case 'tm_port_retreat': return `${d.what || 'Naval units'} leave ${d.port}: ${d.eliminated ? 'eliminated, no free Sea Zone' : `to ${d.to}`} (12.2)`;
    case 'tm_sieges_winter': return `Winter: the units go home, the sieges end (${(d.ended || []).join(', ')})`;
    case 'ie_prep_discard':
      return d.kind === 'india' ? `Prep Phase: the UK discards a random card (${d.card_name}) and flips India to stable (10.4)`
        : `Prep Phase: ${d.power_name} discards a random card (${d.card_name}) for +1 stability, ${d.from} → ${d.to} (10.4)`;
    case 'pip_minor_resolved':
      return _pipMinorResolvedLine(d);
    case 'tm_wedding': {
      if (d.action === 'wedding') return `${d.bride_name} and ${d.suitor_name}: ${d.dice[0]}+${d.dice[1]} +${d.mod} dowry = ${d.total}: `
        + (d.married ? `married; 1 VP to Spain, dynastic alliance with ${d.house_name}` : 'marriage postponed (the dowry stays)');
      if (d.action === 'alcacovas') return 'Peace of Alcaçovas: Isabella of Asturias and Afonso of Portugal married at once; 1 VP to Spain';
      if (d.action === 'death') return `Death table, Turn ${d.turn}: ` + (d.rolls || []).map(r => `${r.name}${r.die == null ? '' : ` ${r.die}`} ${r.dies ? '✝ dies' : 'lives'}`).join(', ')
        + ((d.dowry_lost || []).length ? ` (dowry lost: ${d.dowry_lost.map(b => b.replace(/^\w/, c => c.toUpperCase())).join(', ')})` : '');
      if (d.action === 'isolated') return `France isolated: all three dynastic alliances in place; 1 VP to Spain (Turn ${d.turn})`;
      return 'Royal weddings';
    }
    case 'tm_cartography_roll': {
      const lbl = { muslim: 'Muslim', portugal: 'Portugal', spain: 'Spain', france: 'France' }[d.player] || d.player;
      const out = d.result === 'cartography' ? 'the Cartography VP' : d.result === 'sunk' ? 'the Nao is sunk (to the Turn Track)' + (d.loot_lost ? '; its cargo is lost' : '') : 'no effect';
      return `🎲 ${lbl}'s Cartography roll in ${esc(d.zone_name || '')} (16.6): ${(d.dice || []).join('+')} + ${d.crew} crew${d.mods ? ` + ${d.mods}` : ''} = ${d.total}: ${out}`;
    }
    case 'tm_cartography': {
      const lbl = { muslim: 'Muslim', portugal: 'Portugal', spain: 'Spain', france: 'France' }[d.player] || d.player;
      return `${lbl} +1 VP: Cartography (${d.zone_name})`;
    }
    case 'ie_tracks_from_map':
      return 'From the map: ' + (d.changes || []).join(' · ');
    case 'ie_vp_scored': case 'ie_vp_applied':      // IE-8 (castle/games/ie/victory_db.py)
      return `👑 ${esc(d.text || '')}`;
    case 'tm_vp_from_map':
    case 'pip_vp_from_map': {
      const oldVp = d.old_vp || {};
      return 'VP from the map: ' + Object.entries(d.vp || {})
        .map(([fc, v]) => `${fc.toUpperCase()} ${oldVp[fc] != null ? oldVp[fc] + ' → ' : ''}${v}`).join(' · ');
    }
    case 'variables_updated': {
      const parts = [];
      if (d.game_variables) {
        const old = d.old_game_variables || {};
        for (const [k, v] of Object.entries(d.game_variables)) {
          if (k === 'ruler_modifiers') continue;   // internal per-turn state; has its own messages
          if (k === 'catholic_league') parts.push(`Catholic League: ${v ? 'activated' : 'deactivated'}`);
          else if (k === 'philippines_conquered') parts.push(`Philippines: ${v ? 'conquered' : 'not conquered'}`);
          else if (k === 'protestant_spaces') {
            const prev = old[k] != null ? `${old[k]} → ` : '';
            parts.push(`Protestant spaces: ${prev}${v}`);
          } else if (k === 'hre_preference') parts.push(`HRE preference: ${v}`);
          else {
            const prev = old[k] != null ? `${old[k]} → ` : '';
            parts.push(`${k.replace(/_/g,' ')}: ${prev}${v}`);
          }
        }
      }
      if (d.vp) {
        const oldVp = d.old_vp || {};
        for (const [fc, vp] of Object.entries(d.vp))
          parts.push(`${fc.toUpperCase()} VP: ${oldVp[fc] != null ? oldVp[fc] + ' → ' : ''}${vp}`);
      }
      if (d.hand_sizes) {
        const old = d.old_hand_sizes || {};
        for (const [fc, sz] of Object.entries(d.hand_sizes))
          parts.push(`${fc.toUpperCase()} hand size: ${old[fc] != null ? old[fc] + ' → ' : ''}${sz}`);
      }
      const actor = d.faction ? f(d.faction) : '[MOD]';
      return `${actor} ${parts.length ? parts.join(' · ') : 'variables updated'}`;
    }
    case 'ie_turn_marker':         return `⏳ ${Object.entries(d.moved || {}).map(([t, v]) => `${t === 'gw_turn' ? 'Great War turn' : 'Turn'} marker → ${esc(String(v.to || '').split('.').pop())}`).join(', ')}`;
    case 'turn_track_cleared':     return `⏳ New turn: ${d.removed} piece${d.removed === 1 ? '' : 's'} on the Turn Track went back to the pool`;
    case 'tm_card_draw_rolls': {
      const rr = (d.rolls || []).map(r => `${esc(r.name)} ${r.die} (${esc(r.need)}) ${r.ok ? '✓' : '✗'}`).join(', ');
      return `🎴 Card Draw, Turn ${d.turn}: ${f(d.faction)} ${rr ? `rolls ${rr}` : 'has nothing to roll'} → <strong>${d.cards}</strong> extra card${d.cards === 1 ? '' : 's'}`;
    }
    case 'tm_nasrid_home_lost': return `🏳 Winter (18.2): ${(d.spaces || []).join(', ')} no longer Nasrid home space${(d.spaces || []).length === 1 ? '' : 's'}; the special Spanish marker turned to its normal side`;
    case 'tm_major_alliances_ended': return `🤝 End of turn (18.9): ${d.removed} alliance${d.removed === 1 ? '' : 's'} between major powers over`;
    case 'tm_catalan_surrender':     return `🏳 Victory Phase, Turn ${d.turn}: ${esc(d.holder === 'aragon' || d.holder === 'castile' || d.holder === 'spain' ? 'Spain' : (d.holder || '?'))} holds Barcelona, so the Principality of Catalonia surrenders (22.1). ${d.units} Catalan unit${d.units === 1 ? '' : 's'} removed from the game (Anjou included)${(d.handed || []).length ? `; ${d.handed.map(([s, p]) => `${esc(s)} → ${esc(p)}`).join(', ')}` : ''}. France +${d.vp} VP (Barcelona: ${d.pairs} spaces in pairs, ${d.threes} in threes). Council of the Principality leaves the game.`;
    case 'tm_beltranejos_surrender': return `🏳 ${d.why === 'tordesillas' ? 'Treaty of Tordesillas' : `Victory Phase, Turn ${d.turn}: the Beltranejos hold no key or strategic home space`}, so the Beltranejos faction surrenders for good (22.1). ${d.units || 0} unit counter${d.units === 1 ? '' : 's'}${(d.leaders || []).length ? ` and ${esc(d.leaders.join(', '))}` : ''} removed${(d.handed || []).length ? `; ${d.handed.map(([s, p]) => `${esc(s)} → ${esc(p)}`).join(', ')}` : ''}. Joanna la Beltraneja (TM-004) leaves the game.`;
    case 'tm_nasrid_surrender': return `🏳 Victory Phase, Turn ${d.turn}: ${d.case === 'declared' ? 'Spain declares' : 'the Nasrids hold none of their home keys:'} the Nasrid Kingdom surrenders (22.1). Spain +1 VP (Reconquest)${d.alhambra_vp ? `; Muslim +${d.alhambra_vp} VP (Alhambra, ${d.alhambra_spaces} Castilian or Aragonese home spaces)` : ''}${(d.to_spain || []).length ? `; to Spain: ${esc(d.to_spain.join(', '))}` : ''}${(d.to_north_africa || []).length ? `; to North Africa: ${esc(d.to_north_africa.join(', '))}` : ''}${(d.leaders || []).length ? `; ${esc(d.leaders.join(', '))} removed` : ''}${d.genoa ? '; Genoa deactivated' : ''}. The Sultans of Fez rule; the Nasrid cards leave the game.${d.case === 'declared' ? '' : ' The Muslim player now moves up to four Nasrid land units to a North African home key (Power Boards tab).'}`;
    case 'tm_nasrid_evacuation_done': return `🏳 Nasrid surrender: ${d.kept} Nasrid land unit${d.kept === 1 ? '' : 's'} kept in North Africa, ${d.removed} removed from the game${d.boabdil ? `; Boabdil goes to ${esc(d.key)}` : ''}.`;
    case 'tm_power_status': {
      const nm = { castile: 'Castile', aragon: 'Aragon', portugal: 'Portugal', north_africa: 'North Africa', beltranejos: 'The Beltranejos', catalonia: 'Catalonia', nasrid: 'The Nasrid Kingdom' }[d.power] || d.power;
      if (d.code === 'no_home_keys') return d.on ? `⚠ ${nm} has lost all its home keys: it counts as surrendered (22.1) and may build no units until it regains one` : `✅ ${nm} holds a home key again: it may build units again`;
      if (d.code === 'temporary') return d.on ? '⚠ The Beltranejos hold none of their home keys: temporary surrender (22.1); Portugal may not play cards as CP for Beltranejo units' : '✅ A Beltranejo home key is retaken: the Beltranejos are active again';
      if (d.power === 'beltranejos') return d.on ? '⚠ The Beltranejos hold no key or strategic home space: they surrender for good in the Victory Phase unless they retake one' : '✅ The Beltranejos hold a key or strategic home space again: no permanent surrender this turn';
      if (d.power === 'catalonia') return d.on ? '⚠ Barcelona is no longer Catalan: the Principality surrenders in the Victory Phase unless it retakes it (22.1)' : '✅ Catalonia holds Barcelona again: no surrender this turn';
      if (d.power === 'nasrid' && d.code === 'optional') return d.on ? '🏳 Spain holds Granada and one other Nasrid key: at the end of the turn Spain chooses whether the Nasrid Kingdom surrenders (22.1)' : 'Spain no longer holds Granada and one other Nasrid key: no Nasrid surrender to choose this turn';
      if (d.power === 'nasrid') return d.on ? '⚠ The Nasrids hold none of their home keys: the Nasrid Kingdom surrenders in the Victory Phase (22.1)' : '✅ The Nasrids hold a home key again: no surrender this turn';
      return `${nm}: ${d.code}`;
    }
    case 'tm_nasrid_surrender_choice': return d.compel ? `🏳 Spain chooses to compel the surrender of the Nasrid Kingdom in the Victory Phase of Turn ${d.turn}` : `🏳 Spain chooses not to compel the Nasrid surrender this turn (Turn ${d.turn})`;
    case 'tm_nasrid_surrender_declared': return d.value ? '🏳 Spain declares the surrender of the Nasrid Kingdom (applies in this Victory Phase)' : '🏳 Spain withdraws its declaration of the Nasrid surrender';
    case 'tm_nasrid_resistance':   return `⭐ Victory Phase, Turn ${d.turn}: the Nasrids still resist; Spain takes a −1 VP marker (Nasrid Resistance)`;
    case 'tm_card_markers_cleared': return `🎴 Cards dealt: ${d.removed} temporary card marker${d.removed === 1 ? '' : 's'} taken off the player cards`;
    case 'tm_djerba':              return `☠ The Djerba corsair is back in Tunis, for ${esc({ north_africa: 'North Africa', nasrid: 'the Nasrids' }[d.power] || _TM_WHO[d.power] || d.power)} (21.8)`;
    case 'tm_minors_reset':        return `🤝 Winter: influence on ${(d.minors || []).map(m => m.charAt(0).toUpperCase() + m.slice(1)).join(', ')} back to the starting boxes (resolved this turn)`;
    case 'hre_preference_set':     return '[HRE] set their religious preference (secret)';
    case 'hre_preference_revealed':return `[HRE] revealed religious preference: ${d.preference}`;
    case 'board_treasures_dealt':  return `${f(d.faction)} received ${d.count} board treasure(s) (not revealed)`;
    case 'pt_board_dealt':   return `Portuguese board received ${d.count} treasure(s) (not revealed)`;
    case 'pt_board_steal':      return `${f(d.faction)} stole a treasure from the Portuguese board`;
    case 'pt_board_discard':    return `${f(d.faction)} discarded a random treasure from the Portuguese board${d.card_name ? ': ' + esc(d.card_name) : ''}`;
    case 'pt_board_discard_all': {
      const names = (d.card_names || []).map(n => esc(n)).join(', ');
      return `${f(d.faction)} discarded ALL treasures from the Portuguese board (${d.count})${names ? ': ' + names : ''}`;
    }
    case 'pt_board_fill':       return `${f(d.faction)} filled Portuguese board with 1 treasure from the deck`;
    case 'pt_board_refill':     return `[MOD] refilled the Portuguese board (+${d.count} treasure${d.count === 1 ? '' : 's'}, target ${d.target ?? 3})`;
    case 'pt_board_end_turn_clear': {
      const names = (d.card_names || []).map(n => esc(n)).join(', ');
      return `End of turn: Portuguese board discarded (${d.count})${names ? ': ' + names : ''}`;
    }
    case 'pt_board_end_turn_refill': return `End of turn: Portuguese board refilled (+${d.count}, target ${d.target ?? 3})`;
    case 'spain_board_end_turn_to_hand': return `End of turn: ${f('spain')} board treasures moved to hand (${d.count})`;
    case 'spain_board_end_turn_refill': return `End of turn: ${f('spain')} board refilled (+${d.count}, target ${d.target ?? 4}${d.philippines_conquered ? ' — Philippines conquered' : ''})`;
    case 'pt_board_steal_loot': return `${f(d.faction)} stole a treasure from Portuguese board to their loot${_lootCtnTag(d.faction, d.container)}`;
    case 'spain_protect_treasure':   return '[SPAIN] protected a treasure from distribute';
    case 'spain_unprotect_treasure': return '[SPAIN] removed treasure protection';
    case 'loot_to_hand':   return `${f(d.faction)} took a ${_lootItemLabel(d.deck_type)} from loot${_lootCtnTag(d.faction, d.container)} to hand`;
    case 'loot_discard':   return `${f(d.faction)} discarded a ${_lootItemLabel(d.deck_type)} from their loot${_lootCtnTag(d.faction, d.container)}`;
    case 'loot_moved_to_faction': return `${f(d.from_faction)} sent a ${_lootItemLabel(d.deck_type)}${_lootCtnTag(d.from_faction, d.from_container)} → ${f(d.to_faction)}${_lootCtnTag(d.to_faction, d.to_container)}`;
    case 'spain_board_distribute': return `[SPAIN] sent a treasure to ${f(d.to_faction)} loot${_lootCtnTag(d.to_faction, d.container)}`;
    case 'spain_board_to_hand_random': return `[SPAIN] took 1 random unprotected treasure from the board to hand`;
    case 'board_to_hand':          return `${f(d.faction)} took a treasure from board to hand`;
    case 'treasure_added_to_board':return `${f(d.actor_faction || 'moderator')} added a treasure to [SPAIN]'s board`;
    case 'treasure_dealt':         return `${f(d.faction)} received treasure: ${d.card}`;
    case 'admin_move_card':
      return `[MOD] moved a card: ${d.from_state}${d.from_faction ? ` (${d.from_faction.toUpperCase()})` : ''} → ${d.to_state}${d.deck_position ? ` (${d.deck_position} of the deck)` : ''}${d.to_faction ? ` (${d.to_faction.toUpperCase()})` : ''}${_lootCtnTag(d.to_faction, d.container)}`;
    case 'mod_cleared_pending':
      return `[MOD] cleared what the game waited on: ${esc(d.label || d.key)}${d.items > 1 ? ` (${d.items})` : ''}${d.reason ? ` (${esc(d.reason)})` : ''}`;
    case 'deck_reshuffled': {
      if (d.reason === 'nostradamus') return `Deck reshuffled (Nostradamus — unchosen cards returned)`;
      return `[MOD] ${d.deck_type && d.deck_type !== 'all' ? d.deck_type + ' ' : ''}deck reshuffled`;
    }
    case 'selim_ii_dealt':
      return `[OTTOMAN] received ${esc(d.card_name || 'Selim II')} automatically at the start of Turn 2`;
    case 'dual_monarchy_dealt':
      return `[AUSTRIA] received ${esc(d.card_name || 'The Dual Monarchy')} automatically at the start of Turn 2`;
    case 'great_war_detonated':
      return `⚔️ THE GREAT WAR HAS BEGUN (triggered on turn ${d.by_turn}) — main deck closed, Great War deck (${d.gw_deck_size} cards) opened${d.ng_revealed ? `, ${d.ng_revealed} National Goal(s) revealed` : ''}${d.cards_discarded ? `, ${d.cards_discarded} normal card(s) discarded` : ''}`;
    case 'great_war_discard': {
      const _names = (d.cards || []).map(c => `${esc(c.card_name)}${c.is_home ? ' [HC]' : ''}`).join(', ');
      return `[AUTO] discarded ${d.count} normal card(s) from ${f(d.faction)}: ${_names || '—'}`;
    }
    case 'war_turn_started':
      return `── ⚔️ Great War — Turn ${d.war_turn}/5 started ──`;
    case 'ng_decks_seeded':
      return `National Goals decks dealt (${d.cards} cards across all factions)`;
    case 'ng_drawn':
      return `${f(d.faction)} drew 3 National Goals${d.new_admin ? ' (New Administration)' : ''} — choosing 1 in secret`;
    case 'ng_selected':
      return `${f(d.faction)} kept 1 National Goal${d.new_admin ? (d.returned === false ? ' (New Administration; nothing back from the hand)' : ' and returned cards to the deck (New Administration)') : ''} (secret)`;
    case 'ng_revealed':
      return d.reason === 'great_war'
        ? `[AUTO] revealed ${f(d.faction)}'s National Goal (Great War): ${esc(d.card_name || '')}${d.card_natural_id ? ` (${d.card_natural_id})` : ''}${d.vp ? `, ${d.vp} VP` : ''}`
        : `${f(d.faction)} revealed National Goal: ${esc(d.card_name || '')}${d.card_natural_id ? ` (${d.card_natural_id})` : ''}${d.vp ? `, ${d.vp} VP` : ''}`;
    case 'ng_unification_taken':
      return `[GERMANY] took the Unification as the Turn 1 National Goal — revealed: ${esc(d.card_name || 'Unification')}${d.card_natural_id ? ` (${d.card_natural_id})` : ''}${d.vp ? `, ${d.vp} VP` : ''}`;
    // IE-1: the sequence of play (castle/games/ie/sequence_db.py, actions.py)
    case 'ie_seq_phase':
      if (d.note) return `Sequence of play: ${esc(d.note)}`;
      return `── Sequence of play: Turn ${d.turn}, ${esc({ prep: 'Prep', diplomacy: 'Diplomacy', action: 'Action', end: 'End' }[d.phase] || d.phase)} Phase${d.phase === 'action' && d.first ? ` — ${f(d.first)} has the first impulse` : ''} ──`;
    case 'ie_seq_impulse':
      return `${f(d.faction)} impulse ${d.n ?? ''}: ${esc(d.card || '')} for ${d.use === 'cp' ? `${d.cp} CP` : esc(d.use || 'event')}`;
    case 'ie_seq_impulse_end':
      return `${f(d.faction)} ended the impulse${d.lost ? ` (${d.lost} CP not spent, lost)` : ''}${d.next ? ` — next: ${f(d.next)}` : ''}`;
    case 'ie_seq_cp_spent':
      return `${f(d.faction)} spent ${d.cp} CP: ${esc(d.label || d.kind)}${d.note ? ` (${esc(d.note)})` : ''}${d.left != null ? ` · ${d.left} CP left` : ''}`;
    case 'ie_recruit': case 'ie_fleet': case 'ie_fort': case 'ie_ef':
      return `${f(d.faction)} ${esc(d.text || d.kind)} · ${d.cp} CP${d.left != null ? ` · ${d.left} CP left` : ''}`;
    case 'ie_seq_warning':
      return `⚠ ${d.faction ? f(d.faction) + ': ' : ''}${esc(d.warning)}`;
    case 'ie_influence':        // IE-2b (castle/games/ie/influence.py): one line per action
      return `🕊 ${f(d.faction)} ${esc(d.text || d.kind)} · ${d.cp} CP${d.left != null ? ` · ${d.left} CP left` : ''}`;
    case 'ie_move':             // IE-4 (castle/games/ie/move.py): one line per stack moved
      return `${d.mode === 'naval_move' ? '⚓' : '🚶'} ${f(d.faction)} ${esc(d.text || '')} · ${d.cp ? `${d.cp} CP` : 'no more CP'}${d.left != null ? ` · ${d.left} CP left` : ''}`;
    case 'ie_war_move': case 'ie_war_battle': case 'ie_war_pass': case 'ie_war_impulse': case 'ie_war_jno': case 'ie_war_end':
      // IE-5b (castle/games/ie/war_moves.py): the war's maneuver, one line per war action
      return `${{ ie_war_move: d.mode === 'war_naval' ? '⚓' : d.mode === 'war_rail' ? '🚂' : '🚶', ie_war_battle: '⚔', ie_war_end: '🕊' }[e.action_type] || '⚔'} ${f(d.faction)} ${esc(d.text || '')}${d.cp ? ` · ${d.cp} war CP` : ''}${d.budget != null ? ` · war budget ${d.budget}` : ''}`;
    case 'ie_pacify':
      return `🎲 ${f(d.faction)}: ${esc(d.text || '')} · ${d.cp} CP${d.left != null ? ` · ${d.left} CP left` : ''}`;
    case 'ie_passage': {        // IE-4 (castle/games/ie/passage.py): 3.4.1 to 3.4.3
      const what = { ask: `asked for passage through ${esc(d.name || d.passage)}`, withdraw: `withdrew the request for passage through ${esc(d.name || d.passage)}`,
        answer: `${d.yes ? 'granted' : 'refused'} ${f(d.asker)} passage through ${esc(d.name || d.passage)}`,
        deny: `denied ${f(d.to)} passage through ${esc(d.name || d.passage)}`, lift: `lifted the denial of passage through ${esc(d.name || d.passage)} to ${f(d.to)}` }[d.act];
      return `⛴ ${f(d.faction)} ${what || esc(d.act || '')}`;
    }
    case 'ie_seq_action_over':
      return `── Every power has passed in a row: the Action Phase ends ──`;
    case 'ie_seq_mandatory_discarded':
      return `${f(d.faction)} discarded ${esc(d.card_name || '')}${d.card_natural_id ? ` (${d.card_natural_id})` : ''}, a mandatory card: its event still happens (9.1.4)`;
    case 'ie_seq_event_resolved':
      return `${f(d.faction)} resolved the event of ${esc(d.card || '')}`;
    case 'ie_seq_home_card':
      return `${f(d.faction)} chose its Home Card for the turn (secret)`;
    case 'ie_seq_war_over':
      return `${f(d.faction)}'s war is over${d.next ? ` — next impulse: ${f(d.next)}` : ''}`;
    case 'ie_seq_impulsive_ruler':
      return `${f(d.faction)} draws a card (Impulsive Ruler); World Tension goes up by 1, by hand`;
    case 'ie_card_removed':
      if (d.by_hand) return `${esc(d.why || '')}: ${esc(d.card_name || '')} (${esc(d.card_natural_id || '')}) leaves the game now, by hand`;
      return `${esc(d.card_name || '')} (${esc(d.card_natural_id || '')}) leaves the game${d.why ? `: ${esc(d.why)}` : ''}`;
    case 'ie_seq_switch':
      return d.on === false ? 'The moderator switched the sequence of play off'
        : `The moderator ${d.on ? 'switched the sequence of play on' : 'changed the sequence rules'}: order ${esc(d.rules?.order)}, CP ${esc(d.rules?.cp)}, held card ${esc(d.rules?.saved_card)}`;
    case 'ie_new_admin_unlocked':
      return `${f(d.faction)} played ${esc(d.card_name || 'New Administration')} — may redraw a National Goal`;
    case 'ie_industrialization':
      return `${f(d.faction)} ${d.delta >= 0 ? 'added' : 'removed'} ${Math.abs(d.delta)} CP ${d.delta >= 0 ? 'to' : 'from'} this turn's Industrialization CP (now ${d.total})`;
    case 'ie_industrialization_roll': {
      const ind = d.industry ? ` · industry ${d.industry.from ?? '?'} → ${d.industry.to}${d.industry.to === d.industry.top && d.industry.from === d.industry.top ? ' (already at the top)' : ''}` : '';
      if (d.card) return `${f(d.faction)} industrializes automatically (${esc(d.card)}, ${d.cp} CP played)${ind}`;
      if (d.auto) return `${f(d.faction)} industrializes automatically (auto chit, ${d.cp} CP played)${ind}; the chit is discarded`;
      return `${f(d.faction)} Industrialization: die ${d.die} + ${d.cp} CP${d.bonus ? ' + 1 (Power Projection)' : ''} = ${d.total} (needs ${d.target}): `
        + (d.success ? `success${ind}` : 'failure; it takes the auto industrialization chit') + (d.reason === 'turn_advance' ? ' [run at the turn advance]' : '');
    }
    case 'ie_industrialization_step':
      return `End Phase, Industrialization (20.6): ${d.powers} power${d.powers === 1 ? '' : 's'} rolled${(d.dominating || []).length ? `; dominating Power Projection: ${d.dominating.map(x => f(x)).join(', ')}` : ''}`;
    case 'ie_militarism': {
      const sp = String(d.space || '').replace(/_/g, ' ').replace(/\b\w/g, c => c.toUpperCase());
      if (!d.kind) return `${f(d.faction)} took back their Militarism choice (20.1)`;
      return `${f(d.faction)} Militarism (20.1): ${d.kind === 'fort' ? `maintain the fort in ${esc(sp)}` : 'gain an army step (placed by hand)'}`;
    }
    case 'ie_end_phase_steps': {
      const sp = (s) => esc(String(s || '?').replace(/_/g, ' ').replace(/\b\w/g, c => c.toUpperCase()));
      const parts = [];
      const forts = d.forts || [];
      if (forts.length) parts.push('Forts (20.2): ' + forts.map(x => x.maintained ? `${sp(x.space)} maintained at ${x.from}` : x.to ? `${sp(x.space)} ${x.from} → ${x.to}` : `${sp(x.space)} removed`).join(', '));
      const mp = (d.manpower || []).filter(x => x.from !== x.to);
      parts.push('Manpower (20.5): ' + (mp.length ? mp.map(x => `${f(x.power)}${/col|arab/.test(x.type) ? (x.type.includes('arab') ? ' Arab' : ' colonial') : ''} ${x.from ?? '?'} → ${x.to} (${esc(x.why)}${x.capped ? ', top of the track' : ''})`).join('; ') : 'no change'));
      for (const o of d.seq ? [] : d.over || []) parts.push(`⚠ ${f(o.power)} has ${o.armies} standing ${/col/.test(o.type) ? 'Indian ' : /arab/.test(o.type) ? 'Arab ' : ''}armies on the map for ${o.limit} manpower: remove ${o.armies - o.limit} of your choice`);
      const tr = d.truces || [];
      if (tr.length) parts.push('Truces (20.7): ' + tr.map(x => `${f(x.power)} ${x.to === 'returned' ? 'returned' : 'now 1 turn'}`).join(', '));
      const w = d.wois || {};
      if ((w.flipped || []).length) parts.push(`WoIs to +1 (20.8): ${w.flipped.map(sp).join(', ')}`);
      for (const x of d.seq ? [] : w.independent || []) parts.push(`⚠ ${sp(x.space)} gains independence (20.8)${x.marked === 'imp' ? ', independent minor power marker placed' : x.marked === 'own' ? ', back to its own colours' : x.marked === null ? ': place the new minor\'s control marker' : ''}: displace the units there (5.7)${x.loser ? `; ${f(x.loser)} loses 1 stability` : ''}, by hand`);
      if (d.tension) parts.push(`World Tension (20.10): ${d.tension.from} → ${d.tension.to}`);
      return `End Phase steps${d.reason === 'turn_advance' ? ' [run at the turn advance]' : ''}: ` + parts.join(' · ');
    }
    // IE-6 (games/ie/end_steps.py, end_db.py): one line per step, its text written by the server
    case 'ie_end_build': case 'ie_end_port': case 'ie_end_excess': case 'ie_end_independence': case 'ie_end_india':
    case 'ie_end_stability': case 'ie_end_choice': case 'ie_end_metternich': case 'ie_prep_zouaves':
      return esc(d.text || '');
    // IE-5a/5c (games/ie/war.py, war_db.py): the war's lines, their text written by the server
    case 'ie_war_declare': case 'ie_war_choice': case 'ie_war_step': case 'ie_war_over': case 'ie_war_warning':
      return esc(d.text || '');
    // IE-7 (games/ie/gw_db.py): the crisis and the Great War's lines, their text written by the server
    case 'ie_gw_crisis': case 'ie_gw_step': case 'ie_gw_choice': case 'ie_gw_action': case 'ie_gw_trench':
    case 'ie_gw_surrender': case 'ie_gw_over': case 'ie_gw_warning':
      return esc(d.text || '');
    case 'ie_land_battle_start':
      return `⚔ ${f(d.attacker)} attacks ${esc(_ieSp(d.dfn))} from ${esc(_ieSp(d.att))} (land battle, 15.2.6); defender: ${esc(_ieSp(d.defender))}`;
    case 'ie_land_battle_declared':
      return `⚔ ${d.side === 'att' ? 'Attack' : 'Defence'} declared: support ${d.support_fp} FP${(d.support || []).length ? ` (${d.support.map(x => `${esc(_ieSp(x.space))} ${x.fp}${x.half ? ', halved' : ''}`).join('; ')})` : ''}${d.elite ? ', elite +1' : ''}${d.extra ? `, other ${d.extra > 0 ? '+' : ''}${d.extra}` : ''}${d.notes ? ` (${esc(d.notes)})` : ''}`;
    case 'ie_land_battle_cancelled':
      return `⚔ The land battle ${esc(_ieSp(d.att))} → ${esc(_ieSp(d.dfn))} was called off before the dice`;
    case 'ie_combat_tech':
      return `Combat (18.5): ${Object.entries(d).map(([k, v]) => `${k === 'ie_machine_guns' ? 'Machine Guns' : 'Hydraulic Recoil'} ${v ? 'in effect' : 'off'}`).join(', ')}`;
    case 'ie_land_battle': {
      const r = d.result || {};
      const side = (k) => (d.modifiers?.[k] || []).map(([l, n]) => `${l} ${n > 0 ? '+' : ''}${n}`).join(', ');
      const dec = d.decl || {};
      const extra = (k) => `${dec[k]?.support_fp ? `, support +${dec[k].support_fp}` : ''}${dec[k]?.elite ? ', elite +1' : ''}${dec[k]?.extra ? `, other ${dec[k].extra > 0 ? '+' : ''}${dec[k].extra}` : ''}`;
      const die = (raw, eff) => raw === eff ? `${raw}` : `${raw}→${eff} (Machine Guns)`;
      return `⚔ Land battle ${esc(_ieSp(d.att))} → ${esc(_ieSp(d.dfn))}: attacker ${d.totals?.att} (${esc(side('att'))}${extra('att')}), defender ${d.totals?.def} (${esc(side('def'))}${extra('def')}); `
        + `BDRM ${d.bdrm > 0 ? '+' + d.bdrm + ' attacker' : d.bdrm < 0 ? '+' + (-d.bdrm) + ' defender' : '0'}; dice ${f(d.attacker)} ${die(d.att_die, d.att_roll)}, ${esc(_ieSp(d.defender))} ${die(d.def_die, d.def_roll)}; differential ${d.diff > 0 ? '+' : ''}${d.diff}: `
        + `${r.victor === 'att' ? 'the attacker wins' : 'the defender wins'}${r.decisive ? ' DECISIVELY (18.8)' : ''}; losses ${r.att} attacker / ${r.def} defender`
        + `${r.both_plus_one ? ' (Hydraulic Recoil: +1 each)' : ''}${r.victor_may_add ? '; the victor may inflict +1 loss on both sides (Hydraulic Recoil)' : ''}`
        + `${r.victor === 'att' ? '; the defender retreats and the attacker advances (18.7)' : ''}`;
    }
    case 'ie_naval_start':
      return `⚓ ${f(d.attacker)} fights a naval battle in ${esc(_ieSp(d.space))} (from ${esc(_ieSp(d.came_from))}) against ${(d.against || []).map(x => f(x)).join(', ')}`;
    case 'ie_naval_intercept':
      return d.declined ? `⚓ ${f(d.player)} does not intercept` : `⚓ ${f(d.player)} intercepts from ${esc(_ieSp(d.port))} (19.1): die ${d.die}${(d.drm || []).map(([l, n]) => ` ${n > 0 ? '+' : ''}${n} (${esc(l)})`).join('')}: ${d.success ? `success, ${d.units} ship${d.units === 1 ? '' : 's'} join the battle` : 'failure'}`;
    case 'ie_naval_avoid':
      return d.declined ? `⚓ ${f(d.player)} stays and fights` : `⚓ ${f(d.player)} tries to avoid battle to ${esc(_ieSp(d.to))} (19.2): die ${d.die}${(d.drm || []).map(([l, n]) => ` ${n > 0 ? '+' : ''}${n} (${esc(l)})`).join('')}: ${d.success ? 'success' : 'failure (−1 in the battle)'}`;
    case 'ie_naval_mines':
      return `⚓ Mines in ${esc(_ieSp(d.space))} (19.4): ${(d.dice || []).join(' ')} → ${d.hits} hit${d.hits === 1 ? '' : 's'} on the attacker`;
    case 'ie_naval_declared':
      return `⚓ ${d.side === 'att' ? 'Attack' : 'Defence'} declared${d.extra ? `: other ${d.extra > 0 ? '+' : ''}${d.extra}` : ''}${d.notes ? ` (${esc(d.notes)})` : ''}`;
    case 'ie_naval_battle': {
      const r = d.result || {};
      const side = (k) => (d.modifiers?.[k] || []).map(([l, n]) => `${l} ${n > 0 ? '+' : ''}${n}`).join(', ');
      return `⚓ Naval battle in ${esc(_ieSp(d.space))}: attacker ${d.totals?.att} (${esc(side('att'))}), defender ${d.totals?.def} (${esc(side('def'))}); dice ${d.att_die} and ${d.def_die}; differential ${d.diff > 0 ? '+' : ''}${d.diff}: ${r.victor === 'att' ? 'the attacker wins' : 'the defender wins'}${r.decisive ? ' DECISIVELY (the loser\'s losses doubled)' : ''}; losses ${r.att} / ${r.def}${r.victor_may_add ? '; the victor may add +1 to both (Hydraulic Recoil)' : ''}`;
    }
    case 'ie_naval_losses': {
      const parts = [];
      if ((d.reduced || []).length) parts.push(`reduced ${d.reduced.map(_ieUnit).join(', ')}`);
      if ((d.eliminated || []).length) parts.push(`eliminated ${d.eliminated.map(_ieUnit).join(', ')}`);
      if ((d.also || []).length) parts.push(`lost with their ships ${d.also.map(_ieUnit).join(', ')} (19.61)`);
      return `⚓ ${d.side === 'att' ? 'Attacker' : 'Defender'} losses${d.mines ? ' to the mines' : ''} (${d.taken} of ${d.n}${d.auto ? ', by the server' : ''}): ${parts.join('; ') || 'none'}`;
    }
    case 'ie_naval_retreat':
      return `⚓ ${d.side === 'att' ? 'The attacker' : 'The defender'} retreats from ${esc(_ieSp(d.space))} (19.7): ${d.units ? (d.to ? `to ${esc(_ieSp(d.to))}` : 'nowhere to go: eliminated') : 'nobody left'}${d.fort ? '; the fort there falls (19.9)' : ''}${d.victors_back ? `; the victors go back to ${esc(_ieSp(d.victors_back))} (19.9)` : ''}`;
    case 'ie_naval_done':
      return `⚓ The naval battle in ${esc(_ieSp(d.space))} is over${d.why ? `: ${esc(d.why)}` : d.victor ? `: ${d.victor === 'att' ? 'the attacker' : 'the defender'} won${d.decisive ? ' decisively (in European waters the victor may go on moving, 19.8)' : ''}` : ''}`;
    case 'ie_naval_cancelled':
      return `⚓ The naval battle in ${esc(_ieSp(d.space))} was called off`;
    case 'ie_battle_recoil':
      return d.add ? '⚔ Hydraulic Recoil: the victor inflicts +1 loss on both sides' : '⚔ Hydraulic Recoil: the victor adds no loss';
    case 'ie_battle_losses': {
      const parts = [];
      if ((d.reduced || []).length) parts.push(`reduced ${d.reduced.map(_ieUnit).join(', ')}`);
      if ((d.eliminated || []).length) parts.push(`eliminated ${d.eliminated.map(_ieUnit).join(', ')}`);
      if ((d.also || []).length) parts.push(`with them ${d.also.map(_ieUnit).join(', ')} (18.6.2, 18.6.3)`);
      return `⚔ ${d.side === 'att' ? 'Attacker' : 'Defender'} losses (${d.taken} of ${d.n}${d.short ? `, ${d.short} more than its units could take` : ''}${d.auto ? ', by the server' : ''}): ${parts.join('; ') || 'none'}`;
    }
    case 'ie_battle_retreat': {
      const to = Object.entries(d.moved || {}).map(([sp, ks]) => `${ks.map(_ieUnit).join(', ')} to ${esc(_ieSp(sp))}`);
      return `⚔ Retreat from ${esc(_ieSp(d.dfn))} (18.7): ${to.join('; ') || 'nobody retreats'}${d.eliminated ? `; ${d.eliminated} unit${d.eliminated === 1 ? '' : 's'} eliminated (no legal space, or rebels)` : ''}${d.fort ? '; the fort there is lost' : ''}`;
    }
    case 'ie_battle_advance':
      return `⚔ Advance into ${esc(_ieSp(d.dfn))} (18.7.1): ${d.none_left ? 'nothing of the main attack force is left to advance' : (d.advanced || []).map(_ieUnit).join(', ')}${d.decisive ? ' · decisive: they may take another land battle action or move one more space, once this impulse (18.8)' : ''}`;
    case 'ie_land_battle_done':
      return `⚔ The land battle ${esc(_ieSp(d.att))} → ${esc(_ieSp(d.dfn))} is over: ${d.victor === 'att' ? 'the attacker' : 'the defender'} won${d.decisive ? ' decisively' : ''}${(d.ec_lost || []).length ? `; ${d.ec_lost.map(x => _ieUnit(`${x.space}|${x.type}|0`)).join(', ')} lost: its bonus was used against an army with Machine Guns or Hydraulic Recoil in effect (18.6.2)` : ''}`;
    case 'ie_alliance_resolution_start':
      return `Alliance Resolution (8.6) for ${esc(_IE_ALLY_REASON[d.reason] || d.reason)}${d.auto ? ' [at the turn advance: ties by a die]' : ''}: in this order, ${(d.order || []).map(x => `${f(x.power)} (${_ieInf(x.influence)})`).join(', ')}`;
    case 'ie_alliance_tie':
      return `${f(d.power)} Alliance Resolution: ${_ieRolls(d.rolls)}: a tie, its player chooses between ${(d.ask || []).map(k => _IE_ALLY[k]).join(' and ')}`;
    case 'ie_alliance_resolved': {
      const box = (b) => _IE_BOX[String(b || '').replace('alliance.', '')] || b;
      const how = d.no_roll ? 'no roll, no shift possible' : d.auto ? (d.kind ? `only ${_IE_ALLY[d.kind]} influence, no roll` : 'no influence')
        : `${_ieRolls(d.rolls)}: ${_IE_ALLY[d.kind]}${d.chosen ? (d.by_die ? ' (tie, settled by a die)' : ' (tie, chosen by its player)') : ''}${d.double ? ', 10 or more ahead: two shifts' : ''}`;
      const move = d.from === d.to ? `stays in ${box(d.to)}` : `${box(d.from)} → ${box(d.to)}`;
      const why = (d.why || []).filter(w => w !== 'already neutral');
      return `${f(d.power)} Alliance Resolution: ${how}; ${move}${why.length ? ` (${esc(why.join('; '))})` : ''}; MPIT reset`;
    }
    case 'ie_alliance_resolution_done':
      return `Alliance Resolution (8.6) done for ${esc(_IE_ALLY_REASON[d.reason] || d.reason)}${d.crisis ? ' · ⚠ World Tension is at 5: make a crisis roll (23.0)' : ''}`;
    case 'ie_auto_industrialization':
      return d.on ? `${f(d.faction)} flipped their Industrialization chit to its auto side: next end phase they industrialize with a card of any CP (12.13)`
                  : `${f(d.faction)} discarded their auto industrialization chit`;
    case 'ie_industrialization_reset':
      return `[AUTO] ${f(d.faction)}'s Industrialization CP back to 0 at the end of the turn (was ${d.previous_total})`;
    case 'ie_chain_added':
      return `${f(d.faction)} chained a card (${d.cp} CP) — chain now ${d.chain_cp} CP (${d.chain_count}/2)`;
    case 'ie_chain_cleared':
      return d.reason === 'end_of_turn'
        ? `${f(d.faction)} lost ${d.freed_cp} unused chained CP (${d.cards} card${d.cards === 1 ? '' : 's'}) at end of turn`
        : `${f(d.faction)} spent their chain (${d.freed_cp} CP, ${d.cards} card${d.cards === 1 ? '' : 's'})`;
    case 'nostradamus_draw':
      return `${f(d.faction)} drew ${d.count} card${d.count !== 1 ? 's' : ''} for Nostradamus' Prophecies (not revealed)`;
    case 'nostradamus_pick':
      return `${f(d.faction)} kept 1 card; the rest were shuffled back into the deck (not revealed)`;
    case 'polish_election_started':
      return `Polish Royal Election initiated — eligible: ${(d.eligible_factions || []).map(x => x.toUpperCase()).join(', ')}`;
    case 'polish_election_submission':
      return `${f(d.faction)} has submitted their choice for the Polish Royal Election`;
    case 'polish_election_reveal_choice':
      if (d.pass) return `${f(d.faction)}: passes — no card committed`;
      return `${f(d.faction)}: commits "${d.card_name}" (${d.ops_value} ops)`;
    case 'polish_election_result':
      if (d.ivan_wins) return `Polish Election result: no power reached 6 — Ivan the Terrible becomes King of Poland`;
      return `Polish Election result: ${f(d.winner)} wins 2 VP — King of Poland (scores: ${Object.entries(d.scores || {}).map(([k,v]) => `${k.toUpperCase()} ${v}`).join(', ')})`;
    case 'polish_election_resolved': {
      // Legacy fallback for entries logged before the split format
      const lines = [];
      for (const ch of (d.choices || [])) {
        if (ch.pass) lines.push(`${f(ch.faction)}: PASS`);
        else lines.push(`${f(ch.faction)}: ${esc(ch.card_name)} (${ch.ops_value} ops) + rolled ${ch.roll} = ${ch.total}`);
      }
      if (d.ivan_wins) lines.push('→ Ivan the Terrible becomes King of Poland');
      else lines.push(`→ ${f(d.winner)} wins 2 VP`);
      return lines.join(' | ');
    }
    case 'diplomacy_phase_started':
      return `🤝 Diplomacy phase started — turn ${d.turn}`;
    case 'diplomacy_phase_completed':
      return `🤝 Diplomacy phase completed — turn ${d.turn}`;
    case 'diplomacy_round_ended':
      return `🤝 ${f(d.faction)} ended their diplomatic round`;
    case 'diplomacy_proposal_sent':
      return `🤝 ${f(d.from_faction)} → ${f(d.to_faction)}: ${esc(d.text || '')}`;
    case 'diplomacy_self_announce':
      return `📢 ${f(d.from_faction)} announces: ${esc(d.text || '')}`;
    case 'diplomacy_proposal_accepted':
      return `✅ ${f(d.to_faction)} accepted ${f(d.from_faction)}'s proposal: ${esc(d.text || '')}`;
    case 'diplomacy_proposal_declined':
      return `❌ ${f(d.to_faction)} declined ${f(d.from_faction)}'s proposal: ${esc(d.text || '')}`;
    case 'diplomacy_proposal_added_by_mod':
      return `🤝 [MOD] added agreement ${f(d.from_faction)} ↔ ${f(d.to_faction)}: ${esc(d.text || '')}`;
    case 'diplomacy_proposal_edited_by_mod':
      return `🤝 [MOD] edited diplomacy text: "${esc((d.old_text || '').slice(0, 60))}" → "${esc((d.new_text || '').slice(0, 60))}"`;

    default: return typeof d.text === 'string' && d.text ? esc(d.text) : e.action_type.replace(/_/g, ' ');
  }
}

// ── IE lasting events ───────────────────────────────────────────────────────
// Playing the card as an event turns its switch on by itself; a player may also
// turn one on or off here (the journal records who). "CASTLE applies it": the
// server uses it in battles, Industrialization or manpower; the rest are reminders.
const _IE_POWERS = { germany: 'Germany', uk: 'UK', france: 'France', austria: 'Austria-Hungary',
  russia: 'Russia', ottoman: 'Ottoman' };
const _IE_SPAN = { game: 'rest of the game', turn: 'this turn', two_turns: 'this turn and the next' };

async function _renderIeEffects(box, game, canEdit) {
  let effects;
  try { effects = (await CastleAPI.ieEffects(game.id)).effects || []; }
  catch (err) { box.innerHTML = `<div class="section-title">IE Lasting Events</div><p class="error-msg">${esc(err.message)}</p>`; return; }
  const row = (e) => {
    const who = e.who ? `<select class="hs-input ie-eff-who" data-key="${esc(e.key)}" style="width:auto;font-size:.75rem" ${canEdit && !e.on ? '' : 'disabled'}>
        ${Object.entries(_IE_POWERS).map(([k, n]) => `<option value="${k}"${(e.by || activeFaction) === k ? ' selected' : ''}>${n}</option>`).join('')}
      </select>` : '';
    return `<div class="toggle-wrap" style="margin-top:.4rem" title="${esc(e.text)}">
      <label class="toggle">
        <input type="checkbox" class="ie-eff-input" data-key="${esc(e.key)}" ${e.on ? 'checked' : ''} ${canEdit ? '' : 'disabled'}>
        <span class="toggle-slider"></span>
      </label>
      <span class="text-sm">${esc(e.name)} <span class="text-xs text-muted">(${esc(e.card)}, ${_IE_SPAN[e.span] || e.span}${e.on && e.by ? `, ${esc(_IE_POWERS[e.by] || e.by)}` : ''})</span>
        ${e.applied ? '<span class="text-xs" style="color:var(--success,#3a7)"> CASTLE applies it</span>' : '<span class="text-xs text-muted"> reminder</span>'}</span>
      ${who}
      ${e.on ? `<div class="text-xs text-muted" style="margin-left:2.6rem">${esc(e.text)}</div>` : ''}
    </div>`;
  };
  const on = effects.filter(e => e.on), off = effects.filter(e => !e.on);
  box.innerHTML = `<div class="section-title">IE Lasting Events</div>
    <p class="text-xs text-muted">Playing the card as an event turns it on by itself. Hover for the card's effect.</p>
    ${on.length ? on.map(row).join('') : '<p class="text-xs text-muted">None in force.</p>'}
    <details style="margin-top:.5rem"><summary class="text-xs">Not in force (${off.length})</summary>${off.map(row).join('')}</details>`;
  box.querySelectorAll('.ie-eff-input').forEach(input => input.addEventListener('change', async () => {
    const key = input.dataset.key, val = input.checked;
    const e = effects.find(x => x.key === key);
    if (!val && !confirm(`Turn ${e.name} off? Do it only to correct a mistake: the card's event is what turns it on.`)) {
      input.checked = true; return;
    }
    const power = e.who ? (box.querySelector(`.ie-eff-who[data-key="${key}"]`)?.value || null) : null;
    try {
      await CastleAPI.ieSetEffect(game.id, key, val, power);
      const [g2, log] = await Promise.all([CastleAPI.getGame(currentGameId), CastleAPI.getLog(currentGameId)]);
      currentGame = g2;
      renderInfoPanel(currentGame, []);
      renderLog(log);
    } catch (err) { alert(err.message); input.checked = !val; }
  }));
}

// ── Winter Instructions ──────────────────────────────────────────────────────
const _TM_FORCED_BY_TURN = {
  1: ['TM-015 Sixtus IV, Pope'],
  2: ['TM-022 Muley Hacen Seizes Zahara', 'TM-018 Charles VIII, King of France', 'TM-020 John II, King of Portugal'],
  3: ['TM-027 Innocent VIII, Pope', 'TM-026 El Zagal takes power', 'TM-030 Treaty of Etaples 1492'],
  4: ['TM-032 Alexander VI, Pope', 'TM-035 Manuel I, King of Portugal', 'TM-034 Ferdinand I of Naples dies', 'TM-028 Overseas Travel'],
  5: ['TM-038 Isabella dies', 'TM-025 Boabdil (conditional)', 'TM-040 Louis XII, King of France', 'TM-033 Regency of Algiers'],
  6: ['TM-039 Julius II, Pope', 'TM-025 Boabdil (conditional)', 'TM-037 Cardinal Cisneros regent'],
  7: ['TM-025 Boabdil (conditional)'],
};

function _tmHasPendingForcedEvents(turn) {
  return !!(_TM_FORCED_BY_TURN[turn] && _TM_FORCED_BY_TURN[turn].length > 0);
}
function _tmPendingForcedList(turn) {
  return _TM_FORCED_BY_TURN[turn] || [];
}

function _winterInstructions(gameType, turn) {
  if (gameType === 'vq') return _winterInstructionsVQ(turn);
  if (gameType === 'tm') return _winterInstructionsTM(turn);
  if (gameType === 'ie') return _winterInstructionsIE(turn);
  if (gameType === 'pip') return _winterInstructionsPIP(turn);
  return ['No winter instructions for this game type.'];
}

function _winterInstructionsPIP(turn) {
  if (turn === 0) return [
    'Turn 0 — Norman pre-game. No winter steps this turn.',
    'Press End Turn: play advances to Turn 1 and the opening hands are dealt.',
  ];
  return [
    'Remove loaned naval squadron markers.',
    'Remove plunder markers. (AUTO)',
    'Remove the Renegade Leader if in play.',
    'Roll to disband mercenaries.',
    'Return naval units to the nearest controlled port.',
    'Return leaders and units to fortified spaces (attrition if there is no clear path).',
    'Add 1 regular to each friendly controlled capital.',
    'Remove major-power alliance markers. (AUTO)',
    'Flip all religious leaders to uncommitted. (AUTO)',
    'Roll for Plague.',
    'Execute Trade Routes.',
    'Roll for Madrasas and Cathedrals.',
    'Apply Stem VP and Pentarchy VP if earned.',
    'Check for victory.',
    'Roll ruler mortality, resolve succession, advance the turn (a Conclave may follow a Pope’s death). (AUTO)',
    'Calculate and deal the next hands. (AUTO)',
  ];
}

function _winterInstructionsIE(turn) {
  const gv = (currentGame && currentGame.game_variables) || {};
  if (gv.great_war) {
    return [
      'Great War turn — no diplomacy and no automatic card deals.',
      'Draw cards manually from the Great War deck as needed.',
      'When everyone has passed, End Turn to advance the war (max 5 turns).',
    ];
  }
  const ngStep = [1, 3, 5].includes(turn)
    ? (turn === 1
        ? 'Press the National Goals button: each player draws 3 NGs and keeps 1 (Germany may instead take the Unification, IE-208, and reveal it).'
        : 'Press the National Goals button: each player draws 3 NGs and keeps 1.')
    : null;
  // the sequence of play runs the End Phase by itself: what is left to the players
  if (gv.ie_seq && (gv.ie_auto || []).includes('end')) {
    return [
      'Each power chooses its Militarism (20.1) in the Sequence of play panel; with the last one CASTLE runs the End Phase (the journal says what it did).',
      ...(ngStep ? [turn === 1 ? 'Each power chooses its National Goal: three drawn, one kept (Germany may instead take the Unification, IE-208, and reveal it).'
        : 'Each power chooses its National Goal: three drawn, one kept.'] : []),
      'Then the turn ends: End Turn.',
    ];
  }
  const out = [
    'Militarism: gain 1 army step or prevent a fort from degrading.',
    'Degrade forts.',
    'Minor power build step.',
    'All naval units go to port.',
    'Set manpower.',
    'Industrialize.',
    'Progress Truces.',
    'Progress Wars of Independence.',
    'Alliance resolution step.',
    'Decrease the War Tension Track by 1.',
  ];
  if (ngStep) out.push(ngStep);
  out.push('Press End Turn.');
  return out;
}

function _winterInstructionsVQ(turn) {
  const steps = [];
  steps.push('Spread Morisco unrest (if applicable).');
  steps.push('Discard unused treasures in hands (if anyone still has treasures in hand, discard them).');
  steps.push('Winter movements (returning home, as usual, in Journal and update in Vassal). Remember to remove loaned markers and add +1R in Capital (or for the HRE there are other options).');
  steps.push('Portugal: If Portugal is allied with any player, that player will have to use "Steal → Hand" to get 1 treasure (only 1).');
  steps.push('Discard all the remaining Portuguese treasures, using "Discard random". This can be done by any player.');
  if (turn >= 3) {
    steps.push('<strong style="color:var(--accent)">Check for the Catholic League formation AND UPDATE THE TOGGLE IF THE LEAGUE IS ACTIVATED (VERY IMPORTANT!!)</strong>');
  }
  steps.push('Roll for marriages (add VQ VP) and Patrons.');
  steps.push('Award VP for Paris and Central Europe.');
  steps.push('Check for victories.');
  steps.push('If no victories yet, recalculate how many cards each power will receive and update if needed (you can update this during the turn). <em>Important: this number is only cards (no treasures), and not including HC or Held Cards. Only cards for Keys + Leaders + other extras that apply.</em>');
  steps.push('<strong style="color:var(--accent)">Click "End Turn" in CASTLE</strong> (and also in Vassal).');
  steps.push('Each Power with a Colony should roll. Those colonies can give Treasures (those should be drawn manually to hand).');
  steps.push('Start Negotiating.');
  return steps;
}

// TM: since most of the Winter, Victory and Card Draw upkeep runs on the
// server, the panel says plainly what the players still do and what they must
// NOT do by hand any more.
function _winterInstructionsTM(turn) {
  return { tm: true, turn };
}

// ── Headlines phase (TM only) ────────────────────────────────────────────────
const _HEADLINE_ALLOWED_TYPES = new Set(['home', 'mandatory', 'event']);
const _SUPPORT_ALLOWED_TYPES  = new Set(['home', 'event', 'response', 'combat', 'cp']);

function _cardTypeOf(c) {
  return c.card_type || (c.is_home_card ? 'home' : c.mandatory_event ? 'mandatory' : 'event');
}

// ── PIP Turn 1 opening (Battle of Civitate …) ───────────────────────────────
// Automatic scripted moves (Civitate opening, leader rotation) — NOT a player
// action, so never tag them with the viewer's faction (would read as e.g. a
// "Byzantium" move just because a Byzantine player opened the game).
function _pipLogTurn1(t) {
  if (typeof CastleAPI === 'undefined' || !currentGameId) return;
  CastleAPI.postMessage(currentGameId, `⚙️ (auto) ⚔️ ${t}`, null)
    .then(() => CastleAPI.getLog(currentGameId)).then(renderLog).catch(() => {});
}
// (The Battle-of-Civitate opening move is no longer done here: the Norman army
// starts at Civitate in the board data and the backend logs it once at setup.)
// Non-ruler military leaders that enter or leave play on a fixed schedule
// (player aid, Leaders tables). `enter`/`city` = timed entry; `death` = the
// Winter turn after which the leader is removed (rotation). Event / Crusade /
// conditional leaders are placed manually and are not listed here. `re` matches
// the marker name on the map (which uses short forms like "Rob. Guiscard").
const PIP_LEADER_ROTATION = [
  { name: 'Chaghri',            power: 'seljuk',    re: /chaghri/i,          death: 1 },
  { name: 'Suleiman',           power: 'seljuk',    re: /suleiman/i,         enter: 2, city: 'tarsus',         mil: 1, lead: 8, death: 5 },
  { name: 'Berkyaruq',          power: 'seljuk',    re: /berkyaruq/i,        enter: 6, city: 'mesopotamia',    mil: 0, lead: 6 },
  { name: 'Ghazi Gumushtigin',  power: 'seljuk',    re: /ghazi|gumusht/i,    enter: 6, city: 'caesarea',       mil: 0, lead: 6 },
  { name: 'Gregory P',          power: 'byzantium', re: /gregory/i,          death: 4 },
  { name: 'Manuel Boutoumites', power: 'byzantium', re: /boutoumites|manuel/i, enter: 5, city: 'constantinople', mil: 0, lead: 6 },
  { name: 'Otto of Nordheim',   power: 'hre',       re: /otto/i,             death: 4 },
  { name: 'Rudolf R.',          power: 'hre',       re: /rudolf/i,           death: 5 },
  { name: 'Vratislaus II',      power: 'hre',       re: /vratislaus/i,       enter: 2, city: 'olomouc',        mil: 0, lead: 6, death: 5 },
  { name: 'Theodoric II',       power: 'hre',       re: /theodoric/i,        enter: 3, city: 'metz',           mil: 0, lead: 6 },
  { name: 'Robert Guiscard',    power: 'normandy',  re: /guiscard/i,         death: 4 },
  { name: 'Roger of Sicily',    power: 'normandy',  re: /roger/i,            enter: 2, city: 'melfi',          mil: 0, lead: 6 },
  { name: 'Bohemond of Taranto', power: 'normandy', re: /bohemond/i,         enter: 5, city: 'taranto',        mil: 1, lead: 8 },
];
// Reconcile the timed leaders against the current turn — add entries once, and
// remove leaders past their death Winter. Idempotent; safe to run every render.
function _pipLeaderRotation(game) {
  if (!game || game.game_type_code !== 'pip' || !Array.isArray(_pipMarkers)) return;
  const T = game.current_turn || 1;
  const entered = new Set(((game.game_variables || {}).pip_leaders_entered) || []);
  let markersChanged = false, enteredChanged = false;
  const onMap = (power, re) => _pipMarkers.some(m => m.kind === 'leader' && m.power === power && re.test(m.name || ''));
  // Deaths first (rotation): remove after the leader's death Winter.
  PIP_LEADER_ROTATION.forEach(L => {
    if (!L.death || T <= L.death) return;
    const before = _pipMarkers.length;
    _pipMarkers = _pipMarkers.filter(m => !(m.kind === 'leader' && m.power === L.power && L.re.test(m.name || '')));
    if (_pipMarkers.length !== before) { markersChanged = true; _pipLogTurn1(`${L.name} leaves play (Turn ${L.death} Winter).`); }
  });
  // Timed entries: add once, on/after the entry turn (unless its window closed).
  PIP_LEADER_ROTATION.forEach(L => {
    if (!L.enter || T < L.enter || entered.has(L.name)) return;
    entered.add(L.name); enteredChanged = true;
    if (L.death && T > L.death) return;         // window already closed
    if (onMap(L.power, L.re)) return;           // already present (e.g. placed at start)
    _pipMarkers.push(Object.assign({ city: L.city, kind: 'leader', power: L.power, name: L.name, mil: L.mil, lead: L.lead }, L.naval ? { naval: L.naval } : {}));
    markersChanged = true; _pipLogTurn1(`${L.name} enters play at ${_pipCityById(L.city)?.name || L.city} (Turn ${L.enter}).`);
  });
  if (markersChanged) { _pipSaveMarkers(); if (_pipCtrl) _pipCtrl.setMarkers(_pipMarkers); }
  if (enteredChanged) {
    const gv = game.game_variables || {};
    const base = { pip_leaders_entered: gv.pip_leaders_entered || null };
    gv.pip_leaders_entered = [...entered];   // keep the in-memory game in step
    _pipPersistDirect({ pip_leaders_entered: [...entered] }, base).catch(() => {});
  }
}
// ── PIP events & flags (manual switches read by the special cards) ──────────
function _pipFlags() { return (currentGame && currentGame.game_variables && currentGame.game_variables.pip_flags) || {}; }
function _pipGcwStatus() { return _pipFlags().gcw || 'never'; }        // never | active | ended
function _pipGcwActive() { return _pipGcwStatus() === 'active'; }
function _pipGcwEnded() { return _pipGcwStatus() === 'ended'; }
function _pipHaraldAlive() { const f = _pipFlags(); return f.harald_alive !== false; }   // default alive
function _pipAnatolianCollapse() { return !!_pipFlags().anatolian_collapse; }
function _pipSetFlag(key, value, note) {
  const before = _pipFlags();   // base: captured BEFORE we touch currentGame
  const f = Object.assign({}, before);
  f[key] = value;
  if (currentGame && currentGame.game_variables) currentGame.game_variables.pip_flags = f;
  _pipPersistDirect({ pip_flags: f }, { pip_flags: before }).catch(() => {});
  if (note) _pipLogMarker(`🚩 ${note}`);
  renderPipFlags(currentGame);
}
let _pipFlagsWired = false;
function renderPipFlags(game) {
  const section = qs('#pip-flags-section'); if (!section) return;
  if (!game || game.game_type_code !== 'pip') { section.hidden = true; return; }
  section.hidden = false; _pipGameId = game.id;
  if (!_pipFlagsWired) {
    _pipFlagsWired = true;
    qs('#pip-flags-toggle')?.addEventListener('click', () => { const b = qs('#pip-flags-body'), bt = qs('#pip-flags-toggle'); const h = b.style.display === 'none'; b.style.display = h ? '' : 'none'; bt.textContent = h ? 'Hide' : 'Show'; });
  }
  const wrap = qs('#pip-flags-body-inner'); if (!wrap) return;
  const canEdit = !isObserver;
  const dis = canEdit ? '' : 'disabled';
  const gcwActive = _pipGcwActive();
  const gcwEnded  = _pipGcwEnded();
  const row = (id, checked, label, hint) => `
    <div class="toggle-wrap" style="margin:.35rem 0">
      <label class="toggle">
        <input type="checkbox" id="${id}" ${checked ? 'checked' : ''} ${dis}>
        <span class="toggle-slider"></span>
      </label>
      <span class="text-sm">${label}${hint ? ` <span class="text-muted text-xs">${hint}</span>` : ''}</span>
    </div>`;
  wrap.innerHTML =
      row('pip-flag-gcw',    gcwActive,               '⚔️ German Civil War active', gcwEnded ? '(occurred earlier, now ended)' : '')
    + row('pip-flag-harald', _pipHaraldAlive(),       '🛶 Harald Hardrada alive')
    + row('pip-flag-anat',   _pipAnatolianCollapse(), '🏔 Anatolian Collapse happened');
  if (!canEdit) return;
  qs('#pip-flag-gcw', wrap)?.addEventListener('change', (e) => {
    // 2-state toggle over a tri-state flag: ON → active; OFF → ended (so the
    // "occurred at some point" history is preserved for cards that read it).
    if (e.target.checked) _pipSetFlag('gcw', 'active', 'German Civil War started');
    else                  _pipSetFlag('gcw', 'ended', 'German Civil War ended');
  });
  qs('#pip-flag-harald', wrap)?.addEventListener('change', (e) => {
    _pipSetFlag('harald_alive', e.target.checked, e.target.checked ? 'Harald Hardrada is alive' : 'Harald Hardrada is dead');
  });
  qs('#pip-flag-anat', wrap)?.addEventListener('change', (e) => {
    _pipSetFlag('anatolian_collapse', e.target.checked, e.target.checked ? 'The Anatolian Collapse has happened' : 'Anatolian Collapse undone');
  });
}

// ── PIP captured leaders (dungeons) + ruler-token sync ──────────────────────
const _PIP_DUNGEON_POWERS = ['seljuk', 'byzantium', 'hre', 'normandy', 'papacy'];
function _pipDungeons() { return (currentGame && currentGame.game_variables && currentGame.game_variables.pip_dungeons) || {}; }
function _pipDungeonsClone() {
  const src = _pipDungeons(), out = {};
  _PIP_DUNGEON_POWERS.forEach(p => out[p] = (src[p] || []).map(x => ({ ...x })));
  return out;
}
function _pipSaveDungeons(d) {
  const before = (currentGame && currentGame.game_variables && currentGame.game_variables.pip_dungeons) || null;
  if (currentGame && currentGame.game_variables) currentGame.game_variables.pip_dungeons = d;
  _pipPersistDirect({ pip_dungeons: d }, { pip_dungeons: before }).catch(() => {});
}
// Small modal: pick one of the five majors.
function _pipPickCaptor(title, cb) {
  const overlay = el('div', 'modal-overlay');
  overlay.style.cssText = 'position:fixed;inset:0;background:rgba(0,0,0,.6);z-index:9999;display:flex;align-items:center;justify-content:center';
  const box = el('div', 'card'); box.style.cssText = 'min-width:260px;max-width:92vw;padding:1rem';
  const sw = p => `<span class="pip-swatch" style="background:${_pipPowerColor(p)}"></span>`;
  box.innerHTML = `<div class="section-title" style="margin-bottom:.5rem">${esc(title)}</div>
    ${_PIP_DUNGEON_POWERS.map(p => `<button class="btn-primary pip-cap-p" data-p="${esc(p)}" style="display:block;width:100%;text-align:left;margin:.2rem 0">${sw(p)} ${esc(_pipPowerLabel(p))}</button>`).join('')}
    <div style="margin-top:.5rem;text-align:right"><button class="btn-ghost btn-sm pip-cap-x">Cancel</button></div>`;
  overlay.appendChild(box); document.body.appendChild(overlay);
  const close = v => { overlay.remove(); cb(v); };
  box.querySelectorAll('.pip-cap-p').forEach(b => b.addEventListener('click', () => close(b.dataset.p)));
  box.querySelector('.pip-cap-x').addEventListener('click', () => close(null));
  overlay.addEventListener('click', e => { if (e.target === overlay) close(null); });
}
// Small modal: pick a city (for releasing a leader).
function _pipPickCity(title, cb) {
  const cities = ((_pipBoardDef && _pipBoardDef.cities) || []).slice().sort((a, b) => a.name.localeCompare(b.name));
  const overlay = el('div', 'modal-overlay');
  overlay.style.cssText = 'position:fixed;inset:0;background:rgba(0,0,0,.6);z-index:9999;display:flex;align-items:center;justify-content:center';
  const box = el('div', 'card'); box.style.cssText = 'min-width:300px;max-width:92vw;padding:1rem';
  box.innerHTML = `<div class="section-title" style="margin-bottom:.5rem">${esc(title)}</div>
    <select id="pip-rel-city" style="width:100%">${cities.map(c => `<option value="${esc(c.id)}">${esc(c.name)}</option>`).join('')}</select>
    <div style="margin-top:.6rem;display:flex;gap:.4rem;justify-content:flex-end"><button class="btn-ghost btn-sm pip-rel-x">Cancel</button><button class="btn-primary btn-sm pip-rel-ok">Release here</button></div>`;
  overlay.appendChild(box); document.body.appendChild(overlay);
  const close = v => { overlay.remove(); cb(v); };
  box.querySelector('.pip-rel-ok').addEventListener('click', () => close(qs('#pip-rel-city', box).value));
  box.querySelector('.pip-rel-x').addEventListener('click', () => close(null));
  overlay.addEventListener('click', e => { if (e.target === overlay) close(null); });
}
function _pipCaptureLeader(idx, cityId) {
  const mk = _pipMarkers[idx];
  if (!mk || mk.kind !== 'leader') return;
  _pipPickCaptor(`Which power captures ${esc(mk.name || 'this leader')}?`, captor => {
    if (!captor) return;
    const d = _pipDungeonsClone();
    (d[captor] = d[captor] || []).push(Object.assign({ name: mk.name, power: mk.power, mil: mk.mil, lead: mk.lead }, mk.naval != null ? { naval: mk.naval } : {}));
    _pipMarkers.splice(idx, 1);
    _pipCommitMarkers(); _pipSaveDungeons(d);
    _pipLogMarker(`🔒 ${_pipPowerLabel(captor)} captured ${mk.name} (${_pipPowerLabel(mk.power)}) at ${_pipCityName(cityId)}`);
    _pipRenderCityPanel(cityId); renderPipDungeons(currentGame);
  });
}
function _pipReleaseLeader(captor, idx) {
  const d = _pipDungeonsClone(), arr = d[captor] || [], cap = arr[idx];
  if (!cap) return;
  _pipPickCity(`Return ${esc(cap.name || 'the leader')} to which city?`, cityId => {
    if (!cityId) return;
    arr.splice(idx, 1); d[captor] = arr;
    _pipMarkers.push(Object.assign({ city: cityId, kind: 'leader', power: cap.power, name: cap.name, mil: cap.mil, lead: cap.lead }, cap.naval != null ? { naval: cap.naval } : {}));
    _pipCommitMarkers(); _pipSaveDungeons(d);
    _pipLogMarker(`🔓 ${_pipPowerLabel(captor)} released ${cap.name} → ${_pipCityName(cityId)}`);
    if (_pipCtrl) _pipCtrl.setMarkers(_pipMarkers);
    renderPipDungeons(currentGame);
  });
}
let _pipDungeonsWired = false;
function renderPipDungeons(game) {
  const section = qs('#pip-dungeons-section'); if (!section) return;
  if (!game || game.game_type_code !== 'pip') { section.hidden = true; return; }
  section.hidden = false; _pipGameId = game.id;
  if (!_pipDungeonsWired) {
    _pipDungeonsWired = true;
    qs('#pip-dungeons-toggle')?.addEventListener('click', () => { const b = qs('#pip-dungeons-body'), bt = qs('#pip-dungeons-toggle'); const h = b.style.display === 'none'; b.style.display = h ? '' : 'none'; bt.textContent = h ? 'Hide' : 'Show'; });
  }
  const wrap = qs('#pip-dungeons-body-inner'); if (!wrap) return;
  const d = _pipDungeons();
  const withCaptives = _PIP_DUNGEON_POWERS.filter(p => (d[p] || []).length);
  if (!withCaptives.length) { wrap.innerHTML = '<div class="text-muted text-sm">No captured leaders. Use the 🔒 button on a leader in a city to capture it.</div>'; return; }
  wrap.innerHTML = withCaptives.map(p => {
    const caps = d[p] || [];
    return `<div class="pip-dungeon-col"><div class="pip-dungeon-head"><span class="pip-swatch" style="background:${_pipPowerColor(p)}"></span><strong>${esc(_pipPowerLabel(p))}</strong>'s dungeon</div>`
      + caps.map((c, i) => `<div class="pip-dungeon-row"><span class="pip-swatch" style="background:${_pipPowerColor(c.power)}"></span><span class="pip-dungeon-name">${esc(c.name)} <span class="text-muted text-xs">(${esc(_pipPowerLabel(c.power))}${c.mil != null ? ` · ${c.mil}/${c.lead}` : ''})</span></span><button class="btn-secondary btn-sm pip-dungeon-free" data-p="${esc(p)}" data-i="${i}">Release</button></div>`).join('')
      + '</div>';
  }).join('');
  wrap.querySelectorAll('.pip-dungeon-free').forEach(b => b.addEventListener('click', () => _pipReleaseLeader(b.dataset.p, +b.dataset.i)));
}
// Keep the map ruler token in step with the succession (Seljuk & Normandy are the
// rulers that sit on the map with a name that changes). Renamed in place.
// On-map (field) ruler chains per power — regents (Empress Theodora, Empress
// Agnes, a Regency) are off-map and deliberately omitted. The token is renamed
// down the chain on succession, created when a field ruler takes over with no
// token (e.g. crowned mid-game), and removed while a regent governs.
const PIP_RULER_MAP_CHAINS = {
  seljuk: ['tughril', 'alp_arslan', 'malik_shah', 'kilij_arslan_i'],
  normandy: ['william_ii', 'robert_ii'],
  byzantium: ['michael_vi', 'isaac_i', 'constantine_x', 'romanos_iv', 'michael_vii', 'alexios_i'],
  hre: ['henry_iv'],
};
// Each power's home city — where its ruler token (re)enters when a field ruler
// takes the throne while none is on the map (crowning, or after a regency).
const PIP_RULER_TOKEN_CREATE = {
  seljuk: 'mesopotamia', byzantium: 'constantinople', hre: 'aachen', normandy: 'rouen',
};
function _pipSyncRulerTokens(game) {
  if (!game || game.game_type_code !== 'pip' || !Array.isArray(_pipMarkers) || typeof PIP_RULERS === 'undefined') return;
  const rulers = (game.game_variables || {}).rulers || {};
  let changed = false;
  Object.entries(PIP_RULER_MAP_CHAINS).forEach(([power, chain]) => {
    const curKey = rulers[power] || (typeof PIP_INITIAL_RULERS !== 'undefined' ? PIP_INITIAL_RULERS[power] : null);
    if (!curKey) return;
    const r = PIP_RULERS[curKey] || {};
    const curName = r.name || curKey;
    // The ruler token = a leader whose name matches any ruler in this chain.
    const tokIdx = _pipMarkers.findIndex(m => m.kind === 'leader' && m.power === power
      && chain.some(k => (((PIP_RULERS[k] && PIP_RULERS[k].name) || k).toLowerCase() === (m.name || '').toLowerCase())));
    const tok = tokIdx >= 0 ? _pipMarkers[tokIdx] : null;
    // A "field ruler" leads on the map (has a battle rating). Regents — Empress
    // Theodora, Empress Agnes, a Regency — have no br and never take the field.
    const isFieldRuler = r.br != null;

    if (!isFieldRuler) {
      // Regent governs: remove the ruler token from the field (it reappears when
      // a real ruler enters). At game start Byzantium/HRE have no token → no-op.
      if (tok) {
        _pipMarkers.splice(tokIdx, 1);
        changed = true;
        _pipLogMarker(`🏛 ${_pipPowerLabel(power)} is under a Regency — the ruler leaves the field`);
      }
      return;
    }
    if (tok) {
      // Keep the existing token named/rated as the current ruler.
      if ((tok.name || '').toLowerCase() === curName.toLowerCase()) return;
      tok.name = curName;
      if (r.br != null) tok.mil = r.br;
      if (r.cr != null) tok.lead = r.cr;
      changed = true;
      _pipLogMarker(`👑 ${_pipPowerLabel(power)}'s ruler token on the map updated to ${curName}`);
      return;
    }
    // Field ruler with no token → (re)enter at the home city. Skip if the ruler
    // is currently captured (sitting in a dungeon) so it isn't respawned.
    const createCity = PIP_RULER_TOKEN_CREATE[power];
    if (!createCity) return;
    const captured = Object.values(_pipDungeons()).some(arr =>
      (arr || []).some(c => (c.name || '').toLowerCase() === curName.toLowerCase()));
    if (captured) return;
    _pipMarkers.push({ city: createCity, kind: 'leader', power, name: curName,
      mil: r.br != null ? r.br : 0, lead: r.cr != null ? r.cr : 0 });
    changed = true;
    _pipLogMarker(`👑 ${curName} takes the field for ${_pipPowerLabel(power)} at ${_pipCityName(createCity)}`);
  });
  if (changed) { _pipSaveMarkers(); if (_pipCtrl) _pipCtrl.setMarkers(_pipMarkers); }
}
// The Pope is a single generic "Pope" leader token (Popes have no battle rating,
// so they're outside PIP_RULER_MAP_CHAINS). It starts at Civitate for the Turn-1
// battle; thereafter the Pope's seat is Rome. We track which Pope the token
// currently represents (pip_pope_seated) so that, when a NEW Pope is elected,
// we can clear the dead predecessor from any dungeon and seat the new Pope at
// Rome — instead of leaving a stale token (e.g. lingering at Civitate).
function _pipSavePopeSeated(key) {
  const before = (currentGame && currentGame.game_variables) ? (currentGame.game_variables.pip_pope_seated ?? null) : null;
  if (currentGame && currentGame.game_variables) currentGame.game_variables.pip_pope_seated = key;
  _pipPersistDirect({ pip_pope_seated: key }, { pip_pope_seated: before }).catch(() => {});
}
function _pipSyncPopeToken(game) {
  if (!game || game.game_type_code !== 'pip' || !Array.isArray(_pipMarkers)) return;
  const gv = game.game_variables || {};
  const curPope = (gv.rulers || {}).papacy || (typeof PIP_INITIAL_RULERS !== 'undefined' ? PIP_INITIAL_RULERS.papacy : null);
  if (!curPope) return;
  const seated = gv.pip_pope_seated;
  if (seated == null) { _pipSavePopeSeated(curPope); return; }  // first sight — remember, don't move
  if (seated === curPope) return;                                // same Pope reigns — nothing to do

  // A NEW Pope now reigns — the predecessor has left the throne.
  const openingActive = !!(gv.pip_turn1 && gv.pip_turn1.step && gv.pip_turn1.step !== 'done');
  let markersChanged = false, dungeonChanged = false;

  // 1) A captured Pope who has since been replaced died in captivity — remove
  //    the dead predecessor from every dungeon.
  const d = _pipDungeonsClone();
  Object.keys(d).forEach(cap => {
    const before = d[cap].length;
    d[cap] = d[cap].filter(c => !(c.power === 'papacy' && /^pope$/i.test(c.name || '')));
    if (d[cap].length !== before) dungeonChanged = true;
  });

  // 2) Seat the new Pope at Rome (his seat) — except during the Turn-1 Battle of
  //    Civitate, where the Pope belongs at Civitate.
  if (!openingActive) {
    _pipMarkers = _pipMarkers.filter(m => !(m.kind === 'leader' && m.power === 'papacy' && /^pope$/i.test(m.name || '')));
    _pipMarkers.push({ city: 'rome', kind: 'leader', power: 'papacy', name: 'Pope' });
    markersChanged = true;
    _pipLogMarker(`⛪ ${_pipPopeName(curPope)} is seated as Pope at ${_pipCityName('rome')}`);
  }

  if (dungeonChanged) { _pipSaveDungeons(d); renderPipDungeons(game); }
  if (markersChanged) { _pipSaveMarkers(); if (_pipCtrl) _pipCtrl.setMarkers(_pipMarkers); }
  _pipSavePopeSeated(curPope);
}
function renderPipTurn1(game) {
  const section = qs('#pip-turn1-section');
  if (!section) return;
  const st = (game && game.game_variables && game.game_variables.pip_turn1) || null;
  if (!game || game.game_type_code !== 'pip' || !st || !st.step || st.step === 'done') {
    section.hidden = true; section.innerHTML = ''; return;
  }
  section.hidden = false;
  if (st.step === 'civitate') {
    section.innerHTML = `
      <div class="pip-board-head"><strong>⚔️ Turn 1 — Battle of Civitate</strong><span class="text-muted text-xs">— the scripted opening, before cards are dealt</span></div>
      <div class="pip-turn1-body">
        <p class="text-sm" style="margin-bottom:.5rem">Normandy holds <strong>Leadership</strong> and <strong>Favorable Terrain</strong> — the only cards in play so far. Play them from hand if desired, hold conversations and roll dice as needed (all manual), then record how the battle ended. <em>All hands and Home Cards are dealt the moment you choose.</em></p>
        <div class="pip-turn1-opts">
          <button class="btn-secondary pip-civ" data-o="A"><strong>A) Pope captured</strong> <span class="text-muted text-xs">— Schism starts (Byzantium → Orthodox)</span></button>
          <button class="btn-secondary pip-civ" data-o="B"><strong>B) Pope killed</strong> <span class="text-muted text-xs">— Normandy +1 VP, Pope → Nicholas II, Schism starts</span></button>
          <button class="btn-secondary pip-civ" data-o="C"><strong>C) Pope safe</strong> <span class="text-muted text-xs">— no Schism</span></button>
        </div>
      </div>`;
    section.querySelectorAll('.pip-civ').forEach(b => b.addEventListener('click', async () => {
      const o = b.dataset.o, labels = { A: 'Pope captured', B: 'Pope killed', C: 'Pope safe' };
      if (!confirm(`Record the Battle of Civitate as: ${labels[o]}?\n\nThis deals every hand + the Home Cards and cannot be undone here.`)) return;
      section.querySelectorAll('.pip-civ').forEach(x => x.disabled = true);
      try { await CastleAPI.pipResolveCivitate(game.id, o); await loadGameDetail(game.id); }
      catch (e) { alert(e.message); section.querySelectorAll('.pip-civ').forEach(x => x.disabled = false); }
    }));
    return;
  }
  if (st.step === 'ltd_diplo_1' || st.step === 'ltd_diplo_2') {
    // Turn-1 limited diplomacy renders inside the Diplomacy card
    // (renderDiplomacyPanel), not in this separate opening section.
    section.hidden = true; section.innerHTML = '';
    return;
  }

  if (st.step === 'macedonian') {
    section.innerHTML = _pipT1MacPanel(game, st);
    const mac = st.macedonian || {};
    section.querySelectorAll('.pip-mac-commit').forEach(b => b.addEventListener('click', () => _pipOpenMacCommit(game, b.dataset.f)));
    section.querySelectorAll('.pip-mac-tie').forEach(b => b.addEventListener('click', async () => {
      try { await CastleAPI.pipT1MacTiebreak(game.id, b.dataset.f); await loadGameDetail(game.id); }
      catch (e) { alert(e.message); }
    }));
    if (mac.phase === 'gift' && activeFaction === 'byzantium') {
      CastleAPI.pipT1GiftOptions(game.id).then(opts => {
        const box = qs('#pip-mac-gift', section); if (!box) return;
        const only = opts.length === 1;
        box.innerHTML = `<div class="text-sm" style="margin:.3rem 0">Give one of your highest-CP cards to ${_facLabel(mac.winner)}${only ? ' <span class="text-muted text-xs">(only one — click it; a menu still shows so nothing is leaked)</span>' : ''}:</div>`
          + opts.map(o => `<button class="btn-primary btn-sm pip-mac-give" data-i="${o.instance_id}">${esc(o.name)} <span class="text-muted text-xs">(${o.cp} CP)</span></button>`).join(' ');
        box.querySelectorAll('.pip-mac-give').forEach(b => b.addEventListener('click', async () => {
          try { await CastleAPI.pipT1MacGift(game.id, +b.dataset.i); await loadGameDetail(game.id); }
          catch (e) { alert(e.message); }
        }));
      }).catch(() => {});
    }
    return;
  }

  section.innerHTML = `<div class="pip-board-head"><strong>⚔️ Turn 1 opening</strong></div><div class="pip-turn1-body text-muted text-sm">Step: ${esc(st.step)}.</div>`;
}
const PIP_CLASH_NAMES = { normandy: 'Michael VI', hre: 'Isaac I', seljuk: 'Constantine X' };
// Wire the Turn-1 limited-diplomacy controls within `root` (announce, close,
// accept/reject). Shared so the panel can live inside the Diplomacy card.
function _pipWireT1Diplo(game, st, root) {
  const d = (st.step === 'ltd_diplo_1' ? st.diplo1 : st.diplo2) || {};
  qs('#pip-t1-add', root)?.addEventListener('click', async () => {
    const t = (qs('#pip-t1-text', root)?.value || '').trim(); if (!t) return;
    try { await CastleAPI.pipT1Announce(game.id, d.announcer, t); await loadGameDetail(game.id); }
    catch (e) { alert(e.message); }
  });
  qs('#pip-t1-close', root)?.addEventListener('click', async () => {
    if (!confirm('Finish announcing? The other party then answers each announcement.')) return;
    try { await CastleAPI.pipT1CloseDiplo(game.id, d.announcer); await loadGameDetail(game.id); }
    catch (e) { alert(e.message); }
  });
  root.querySelectorAll('.pip-t1-acc, .pip-t1-dec').forEach(b => b.addEventListener('click', async () => {
    const accept = b.classList.contains('pip-t1-acc');
    try { await CastleAPI.pipT1Respond(game.id, d.recipient, +b.dataset.i, accept); await loadGameDetail(game.id); }
    catch (e) { alert(e.message); }
  }));
}
// Read-only recap of the limited-diplomacy rounds that are NOT currently the
// live interactive one (so the agreements from both rounds stay visible — Turn 1
// has no other diplomacy record). `currentStep` is the live ltd_diplo step, if
// any, whose round is excluded because it renders interactively.
// Turn-1 limited-diplomacy AGREEMENTS go in the right-side summary box (the info
// panel), like general diplomacy — and ONLY the accepted ones (a rejected or
// unanswered offer is not an agreement, so it never shows here). The live round
// still renders its interactive panel on the left.
function _pipT1DiploSummaryInInfoPanel(st) {
  const info = qs('#info-section'); if (!info) return;
  const old = info.querySelector('.diplo-summary'); if (old) old.remove();
  const items = [];
  for (const key of ['diplo1', 'diplo2']) {
    const d = st && st[key];
    if (!d) continue;
    (d.items || []).filter(x => x.status === 'accepted').forEach(x => items.push({ d, x }));
  }
  if (!items.length) return;   // nothing agreed yet → no box
  const card = el('div', 'card diplo-summary');
  card.style.marginTop = '1rem';
  card.innerHTML = `<div class="section-title">🕊️ Turn 1 — Limited Diplomacy agreements</div>`
    + items.map(({ d, x }) => `<div class="diplo-line">✓ ${_facLabel(d.announcer)} → ${_facLabel(d.recipient)}: <span class="diplo-line-text">${esc(x.text)}</span></div>`).join('');
  info.appendChild(card);
}
function _pipT1DiploPanel(game, st) {
  const d = (st.step === 'ltd_diplo_1' ? st.diplo1 : st.diplo2) || {};
  // Key off the single ACTIVE faction (like the general diplomacy panel), not
  // every faction the user controls — otherwise a solo tester holding several
  // powers would see both sides' controls at once.
  const iAmAnnouncer = activeFaction === d.announcer;
  const iAmRecipient = activeFaction === d.recipient;
  const items = d.items || [], pending = items.filter(x => x.status === 'pending');
  const round = st.step === 'ltd_diplo_1' ? '1st' : '2nd';

  // Announcement lines — same look as the general diplomacy proposal lines.
  const lineOf = (x) => {
    const icon = x.status === 'accepted' ? '<span style="color:#27ae60" title="accepted">✓</span>'
               : x.status === 'rejected' ? '<span style="color:#e74c3c" title="rejected">✗</span>'
               : '<span style="color:#e67e22" title="pending">⏳</span>';
    // The recipient may only answer AFTER the announcer has pressed DONE
    // (d.closed) — never while announcements are still being added.
    const actions = (iAmRecipient && d.closed && x.status === 'pending')
      ? `<span class="diplo-line-actions"><button class="btn-primary btn-xs pip-t1-acc" data-i="${x.id}">Accept</button> <button class="btn-secondary btn-xs pip-t1-dec" data-i="${x.id}">Decline</button></span>`
      : '';
    return `<div class="diplo-line">${icon} ${_facLabel(d.announcer)} → ${_facLabel(d.recipient)}: <span class="diplo-line-text">${esc(x.text)}</span>${actions}</div>`;
  };
  const lines = items.length ? items.map(lineOf).join('') : '<div class="diplo-line text-muted">No announcements yet.</div>';

  // Action area — mirror the general diplomacy compose row + big DONE button.
  let actionArea = '';
  if (iAmAnnouncer && !d.closed) {
    actionArea = `
      <div class="diplo-compose">
        <div class="diplo-compose-row">
          <input id="pip-t1-text" type="text" maxlength="500" placeholder="Announce an agreement to ${esc((d.recipient || '').toUpperCase())}…" style="flex:1;min-width:120px"/>
          <button class="btn-primary btn-sm" id="pip-t1-add">Send</button>
        </div>
        <div class="diplo-compose-row diplo-end-round-row" style="margin-top:.6rem">
          <button class="btn-primary diplo-end-round-btn" id="pip-t1-close" title="Click when you have no more agreements to announce — the other party then answers each one">🏁 DONE announcing — hand over to answer ▶</button>
          <span class="diplo-end-round-hint">⚠️ ${_facLabel(d.recipient)} only answers once you press this.</span>
        </div>
      </div>`;
  } else if (!d.closed) {
    actionArea = `<div class="diplo-banner text-muted">Waiting for ${_facLabel(d.announcer)} to announce…</div>`;
  } else if (pending.length) {
    actionArea = iAmRecipient
      ? `<div class="diplo-banner">Accept or decline each announcement above (${pending.length} left).</div>`
      : `<div class="diplo-banner text-muted">Announcements closed — waiting for ${_facLabel(d.recipient)} to answer ${pending.length}.</div>`;
  } else {
    actionArea = `<div class="diplo-banner text-muted">All announcements answered.</div>`;
  }

  return `
    <div class="diplo-title">🕊️ <strong>Limited Diplomacy — Turn 1</strong> · ${round} round · ${_facLabel(d.announcer)} → ${_facLabel(d.recipient)}</div>
    <div class="diplo-lines">${lines}</div>
    ${actionArea}`;
}
function _pipT1MacPanel(game, st) {
  const mac = st.macedonian || {}, phase = mac.phase;
  const disc = ['seljuk', 'hre', 'normandy'].filter(f => (game.players || []).some(p => p.faction === f && p.status === 'confirmed'));
  const committed = mac.committed || {};
  const chips = disc.map(f => `<span class="pip-edict-chip ${committed[f] ? 'done' : 'wait'}">${committed[f] ? '✓' : '⏳'} ${_facLabel(f)}</span>`).join('');
  let rollsHtml = '';
  if (mac.totals && Object.keys(mac.totals).length) {
    const dsc = mac.discards || {};
    rollsHtml = '<div class="pip-t1-rolls text-sm">' + disc.map(f => {
      const d = dsc[f];
      const card = d ? ` <span class="text-muted text-xs">— discarded ${esc(d.card_name)} (${d.cp} CP)</span>` : '';
      return `<div>${_facLabel(f)}: 🎲${mac.rolls[f]} + 2×${mac.cps[f]} = <strong>${mac.totals[f]}</strong>${card}</div>`;
    }).join('') + '</div>';
  }
  let action = '';
  if (phase === 'discard') {
    // Only the ACTIVE faction may commit its own secret discard — never pick
    // for the other powers (matches how a real player only sees their own hand).
    // While the discard step is open (not everyone has committed yet), you may
    // still change your own pick — the backend releases the previous one.
    const mine = disc.includes(activeFaction);
    action = mine && !committed[activeFaction]
      ? `<button class="btn-primary btn-sm pip-mac-commit" data-f="${esc(activeFaction)}">Discard ${_facLabel(activeFaction)}'s card</button>`
      : mine && committed[activeFaction]
      ? `<button class="btn-secondary btn-sm pip-mac-commit" data-f="${esc(activeFaction)}">Change ${_facLabel(activeFaction)}'s discard</button>`
      : '<div class="text-muted text-sm">Each discards 1 non-Home card in secret…</div>';
  } else if (phase === 'tiebreak') {
    const dsc = mac.discards || {};
    // Byzantium receives the WINNER's discarded card, so show it on each choice.
    action = activeFaction === 'byzantium'
      ? `<div class="text-sm" style="margin-bottom:.2rem">Tie — Byzantium chooses the winner <span class="text-muted text-xs">(you receive that power's discarded card)</span>:</div>` + (mac.tie || []).map(f => { const d = dsc[f]; return `<button class="btn-primary btn-sm pip-mac-tie" data-f="${esc(f)}">${_facLabel(f)} <span class="text-muted text-xs">(${PIP_CLASH_NAMES[f]})${d ? ` · receive ${esc(d.card_name)}` : ''}</span></button>`; }).join(' ')
      : '<div class="text-muted text-sm">Tie — waiting for Byzantium to choose the winner…</div>';
  } else if (phase === 'gift') {
    action = `<div class="text-sm" style="margin-bottom:.2rem"><strong>${_facLabel(mac.winner)}</strong> wins — crowned <strong>${esc(PIP_CLASH_NAMES[mac.winner])}</strong>.</div><div id="pip-mac-gift" class="text-muted text-sm">${activeFaction === 'byzantium' ? 'Loading gift options…' : `Waiting for Byzantium to gift its highest-CP card to ${_facLabel(mac.winner)}…`}</div>`;
  }
  return `<div class="pip-board-head"><strong>👑 Turn 1 — Macedonian Dynasty (Clash of Emperors)</strong><span class="text-muted text-xs">— Seljuk / HRE / Normandy discard 1; highest die + 2×CP wins</span></div>
    <div class="pip-turn1-body"><div class="pip-edict-status">${chips}</div>${rollsHtml}<div class="pip-turn1-actions" style="margin-top:.4rem">${action}</div></div>`;
}
async function _pipOpenMacCommit(game, faction) {
  let hand;
  try { hand = await CastleAPI.getHand(game.id, faction, { includeCommitted: true }); }
  catch (e) { alert('Could not load hand: ' + e.message); return; }
  const cards = (hand || []).filter(i => i.deck_type === 'main' && (i.state === 'in_hand' || i.state === 'macedonian_committed') && !(i.card && (i.card.is_home_card || i.card.card_type === 'home')));
  if (!cards.length) { alert('You have no non-Home main-deck card to discard.'); return; }
  const overlay = el('div', 'modal-overlay');
  overlay.style.cssText = 'position:fixed;inset:0;background:rgba(0,0,0,.6);z-index:9999;display:flex;align-items:center;justify-content:center';
  const box = el('div', 'card'); box.style.cssText = 'min-width:320px;max-width:92vw;padding:1rem';
  const opts = cards.map(i => `<option value="${i.id}">${esc(i.card.name)} — ${esc(i.card.card_natural_id || '')} (${i.card.ops_value ?? '?'} CP)${esc(_pipAlignTxt(i.card))}</option>`).join('');
  box.innerHTML = `<div class="section-title" style="margin-bottom:.5rem">Clash of Emperors — ${_facLabel(faction)} discards</div>
    <p class="text-muted text-xs" style="margin-bottom:.5rem">Secret &amp; simultaneous. Total = die + 2× the card's CP; highest wins. Not a Home Card.</p>
    <select id="pip-mac-card" style="width:100%">${opts}</select>
    <div style="margin-top:.6rem;display:flex;gap:.4rem;justify-content:flex-end">
      <button class="btn-ghost btn-sm" id="pip-mac-cancel">Cancel</button>
      <button class="btn-primary btn-sm" id="pip-mac-do">Discard (commit)</button>
    </div>`;
  overlay.appendChild(box); document.body.appendChild(overlay);
  const close = () => overlay.remove();
  qs('#pip-mac-cancel', box).addEventListener('click', close);
  qs('#pip-mac-do', box).addEventListener('click', async () => {
    const cid = parseInt(qs('#pip-mac-card', box).value);
    try { await CastleAPI.pipT1MacCommit(game.id, faction, cid); close(); await loadGameDetail(game.id); }
    catch (e) { alert(e.message); }
  });
  overlay.addEventListener('click', e => { if (e.target === overlay) close(); });
}

// ── PIP Papal Conclave (frontend) ───────────────────────────────────────────
const _PIP_CONCLAVE_POWERS = ['seljuk', 'byzantium', 'hre', 'normandy', 'papacy'];
function _pipPopeName(k) { return (typeof _rulerLookup === 'function' && _rulerLookup(k)?.name) || k; }
// Reformed-Conclave dice, computed from live game state (the map + boards live
// here, not on the server). Simoniac discards aren't tracked yet, so the inputs
// stay editable for that one manual case.
function _pipConclaveDice(game) {
  const gv = game.game_variables || {};
  const dice = { seljuk: 0, byzantium: 0, hre: 0, normandy: 0, papacy: 0 };
  // Only Catholic powers earn Conclave dice from control (Rome, patriarchs,
  // archbishops, etc.). A non-Catholic power (Orthodox Byzantium after the
  // Schism, Muslim Seljuk) gets NONE of these — its only sources are the Mosaic
  // and Simoniac discards. Catholicity is live (respects the Schism state).
  const isCath = (p) => (typeof _pipMajorReligion === 'function' ? _pipMajorReligion(p) : 'catholic') === 'catholic';
  const add = (p, n) => { if (p && dice[p] !== undefined && isCath(p)) dice[p] += n; };
  // Papacy: 1 die per completed reform (min 1).
  const done = Object.values(gv.pip_reforms || {}).filter(v => (+v || 0) >= 4).length;
  dice.papacy = Math.max(1, done);
  // Papacy / HRE: +1 die per 2 aligned archbishops (round up).
  const arch = ((typeof _pipStemsFromServer === 'function') ? _pipStemsFromServer(game) : (gv.pip_stems || {})).arch || {};
  let pap = 0, hre = 0;
  Object.values(arch).forEach(a => { if (a && a.papal) pap++; else hre++; });
  dice.papacy += Math.ceil(pap / 2);
  dice.hre += Math.ceil(hre / 2);
  // +3 per Patriarch (Constantinople/Antioch/Alexandria/Jerusalem) held by a Catholic power.
  (typeof PIP_PATRIARCHS !== 'undefined' ? PIP_PATRIARCHS : []).forEach(p => add(_pipPatrCtrl(p.city), 3));
  // Rome +3; Salerno +1; Bari +1 (Catholic controller only).
  add(_pipCurrentControl('rome'), 3);
  add(_pipCurrentControl('salerno'), 1);
  add(_pipCurrentControl('bari'), 1);
  // Canterbury + Lanfranc → Normandy +1 (Lanfranc flag not yet wired).
  if (_pipCurrentControl('canterbury') === 'normandy' && gv.pip_lanfranc) add('normandy', 1);
  // Mosaic holder +1 — the ONE source a non-Catholic power may have, so ungated.
  const mos = (gv.pip_trade && gv.pip_trade.silk && gv.pip_trade.silk.mosaic);
  if (mos && dice[mos] !== undefined) dice[mos] += 1;
  return dice;
}
// Byzantine keys a Romanos picker may still choose: keys Byzantium controls
// that carry no unrest. Mirrors deck_engine._pip_romanos_eligible_keys (the
// server re-checks every pick).
function _pipRomanosEligibleKeys(game) {
  const markers = (game.game_variables && game.game_variables.pip_markers) || [];
  const keys = new Set(((_pipBoardDef && _pipBoardDef.cities) || []).filter(c => c.shape === 'key').map(c => c.id));
  const unrest = new Set(markers.filter(m => m && m.kind === 'unrest').map(m => m.city));
  return [...new Set(markers.filter(m => m && m.kind === 'control' && m.power === 'byzantium'
    && keys.has(m.city) && !unrest.has(m.city)).map(m => m.city))]
    .sort((a, b) => _pipCityName(a).localeCompare(_pipCityName(b)));
}
// Romanos IV Diogenes takes the Byzantine throne: the Seljuk, the HRE and the
// Normans each put unrest in one Byzantine key. Open choice — a key taken by
// one power disappears from the others' dropdowns. In Winter the card deal
// waits for this (unrest drops a key from the Byzantine card count).
function renderPipRomanos(game) {
  const section = qs('#pip-romanos-section');
  if (!section) return;
  const rom = (game && game.game_variables && game.game_variables.pip_romanos) || null;
  if (!game || game.game_type_code !== 'pip' || !rom || !rom.active) {
    section.hidden = true; section.innerHTML = ''; return;
  }
  section.hidden = false;
  const picks = rom.picks || {};
  const eligible = _pipRomanosEligibleKeys(game);
  const mine = new Set(game.players.filter(p => p.user_id === currentUser.id && p.status === 'confirmed').map(p => p.faction));
  // the moderator acting for a picker (Acting as) chooses for it as well
  const iModerate = mine.has('moderator');
  const rows = (rom.pickers || []).map(f => {
    const sw = `<span class="pip-swatch" style="background:${_pipPowerColor(f)}"></span>`;
    if (picks[f]) return `<div class="pip-edict-line done">${sw}<strong>${_facLabel(f)}</strong> — unrest in <strong>${esc(_pipCityName(picks[f]))}</strong> ✓</div>`;
    // The power's player chooses; or the moderator, acting for it.
    if ((mine.has(f) || iModerate) && activeFaction === f) {
      const opts = eligible.map(c => `<option value="${esc(c)}">${esc(_pipCityName(c))}</option>`).join('');
      return `<div class="pip-edict-line current">${sw}<strong>${_facLabel(f)}</strong> —
        <select class="pip-romanos-sel" data-f="${esc(f)}" style="width:auto"><option value="">— choose a Byzantine key —</option>${opts}</select>
        <button class="btn-primary btn-sm pip-romanos-go" data-f="${esc(f)}">Place unrest</button></div>`;
    }
    return `<div class="pip-edict-line wait">${sw}<strong>${_facLabel(f)}</strong> — ⏳ choosing…</div>`;
  }).join('');
  const waiting = (game.game_variables || {}).pip_deal_pending
    ? '<div class="text-muted text-xs" style="margin-top:.35rem">The Winter cards are dealt once every power has chosen.</div>' : '';
  section.innerHTML = `<div class="pip-board-head"><strong>⚔ Romanos IV Diogenes</strong><span class="text-muted text-xs">— his accession puts unrest in 3 Byzantine keys · open choice: a key already taken can't be chosen again</span></div>
    <div class="pip-turn1-body">${rows}${waiting}</div>`;
  section.querySelectorAll('.pip-romanos-go').forEach(b => b.addEventListener('click', async () => {
    const f = b.dataset.f;
    const city = section.querySelector(`.pip-romanos-sel[data-f="${f}"]`)?.value;
    if (!city) { alert('Choose a key first.'); return; }
    if (!confirm(`${_facLabel(f).replace(/<[^>]+>/g, '')}: put unrest in ${_pipCityName(city)}?`)) return;
    b.disabled = true;
    try { await CastleAPI.pipRomanosPick(game.id, f, city); await loadGameDetail(game.id); }
    catch (e) { alert(e.message); b.disabled = false; }
  }));
}
function renderPipConclave(game) {
  const section = qs('#pip-conclave-section');
  if (!section) return;
  const con = (game && game.game_variables && game.game_variables.pip_conclave) || null;
  if (!game || game.game_type_code !== 'pip' || !con || !con.active) {
    section.hidden = true; section.innerHTML = ''; return;
  }
  section.hidden = false;
  const cands = con.candidates || [];
  // Show each candidate Pope's stats so the chooser can pick informedly.
  const _popeStat = (k) => {
    const r = (typeof _rulerLookup === 'function' && _rulerLookup(k)) || {};
    const cards = r.bonus_cards != null ? `+${r.bonus_cards}🂠` : '';
    const adm = r.admin != null ? ` · adm ${r.admin}` : '';
    const extra = r.extra ? `<div class="text-muted text-xs" style="font-style:italic">${esc(r.extra)}</div>` : '';
    return { line: `<span class="text-muted text-xs">${cards}${adm}</span>`, extra };
  };
  const candList = cands.map(k => { const s = _popeStat(k); return `<span class="pip-conc-cand">${esc(_pipPopeName(k))} ${s.line}</span>`; }).join(' · ');
  const isSimple = con.mode === 'simple';
  const head = `<div class="pip-board-head"><strong>${isSimple ? '🗳 Direct Papal Election' : '⛪ Papal Conclave'}</strong><span class="text-muted text-xs">— ${esc(_pipPopeName(con.dead_pope))} has died · electing the Pope for Turn ${con.new_turn}</span></div>`;

  if (con.mode === 'simple') {
    // Only the ACTIVE faction may make the choice — never act for the others.
    const iChoose = activeFaction === con.chooser;
    let body = `<p class="text-sm">Papacy rolled <strong>${con.pope_die}</strong>, HRE rolled <strong>${con.hre_die}</strong> → <strong>${_facLabel(con.chooser)}</strong> chooses (Papacy wins ties). <em>Not a Conclave — the reformed procedure needs the Papal Conclaves reform completed.</em></p>`;
    if (iChoose) {
      body += `<div>${cands.map(k => { const s = _popeStat(k); return `<button class="btn-primary btn-sm pip-conc-pick" data-k="${esc(k)}" style="display:block;width:100%;text-align:left;margin:.2rem 0">${esc(_pipPopeName(k))} ${s.line}${s.extra}</button>`; }).join('')}</div>`;
    } else {
      body += `<div class="text-muted text-sm">Candidates: ${candList} — waiting for ${_facLabel(con.chooser)} to choose.</div>`;
    }
    section.innerHTML = head + `<div class="pip-turn1-body">${body}</div>`;
    section.querySelectorAll('.pip-conc-pick').forEach(b => b.addEventListener('click', async () => {
      try { await CastleAPI.pipConclaveChoose(game.id, b.dataset.k); await loadGameDetail(game.id); }
      catch (e) { alert(e.message); }
    }));
    return;
  }

  // Reformed Conclave (PIP aid, Papal Conclave): roll every power's dice (each
  // 5–6 is a vote), then each power assigns its votes freely among the
  // candidates, in secret; all are revealed together and a candidate needs more
  // than half of the votes cast. No majority: roll the same dice again.
  const sub = con.sub || 'setup';
  const votes = con.votes || {}, assign = con.assign || {}, declared = con.declared || {};
  const simoniac = !!con.simoniac;
  const rolledOnce = !!con.round;
  // Dice: auto-computed until the first roll, then the ones that were rolled.
  const baseDice = rolledOnce ? (con.dice || {}) : _pipConclaveDice(game);
  const diceRows = _PIP_CONCLAVE_POWERS.map(p => {
    const extra = simoniac && rolledOnce ? ((con.discards || {})[p] || 0) : 0;   // Simoniac discards, public after the roll
    const dn = (baseDice[p] ?? 0) + extra;
    let state = '';
    if (sub === 'assign') {
      const v = votes[p] || 0;
      state = v ? ` → <strong>${v}</strong> vote${v === 1 ? '' : 's'} · ${assign[p] ? 'assigned ✓' : '<span class="text-muted">assigning…</span>'}` : ' → no votes';
    } else if (simoniac && sub === 'setup') {
      state = declared[p] ? ' · <span class="text-muted text-xs">discard set ✓</span>' : ' · <span class="text-muted text-xs">discard pending</span>';
    }
    return `<div class="pip-conc-drow"><span class="pip-swatch" style="background:${_pipPowerColor(p)}"></span><span class="pip-conc-pname">${_facLabel(p)}</span><span class="text-xs">${dn} dice${state}</span></div>`;
  }).join('');
  const candRef = `<div style="margin:.35rem 0"><div class="text-xs text-muted" style="margin-bottom:.15rem">Candidates:</div>${cands.map(k => { const s = _popeStat(k); return `<div class="text-xs" style="margin-left:.6rem">• <strong>${esc(_pipPopeName(k))}</strong> ${s.line}${s.extra}</div>`; }).join('')}</div>`;
  let body = `<p class="text-muted text-xs">Dice from reforms, archbishops, Patriarchs, Rome, Salerno, Bari, Canterbury and Mosaic (Catholic powers only; non-Catholics only Mosaic / Simoniac). Roll: each 5–6 is a vote. Then each power assigns its votes in secret, split as it wishes; all are revealed together and a candidate needs more than half of the votes cast.${simoniac ? ' <strong>Simoniac Conclave:</strong> each power first locks in how many cards it discards for +1 die each.' : ''}</p>
    ${candRef}
    <div class="pip-conc-dice-grid">${diceRows}</div>`;
  if (sub === 'setup' || sub === 'reroll') {
    if (sub === 'reroll' && con.tally) {
      const t = con.tally, total = Object.values(t).reduce((a, b) => a + (+b || 0), 0);
      body += `<div class="text-sm" style="margin:.4rem 0"><strong>Round ${con.round}</strong> — ⚫ no majority${total ? ` (${cands.map(k => `${esc(_pipPopeName(k))} ${t[k] || 0}`).join(' · ')}; needed more than ${Math.floor(total / 2)})` : ' (nobody rolled a vote)'}. Roll again.</div>`;
    }
    if (simoniac && sub === 'setup' && _PIP_CONCLAVE_POWERS.includes(activeFaction) && !declared[activeFaction]) {
      body += `<div class="pip-conc-assign"><span class="pip-conc-pname">${_facLabel(activeFaction)}</span>
        <label class="pip-conc-vote">discard <input class="pip-conc-disc" type="number" min="0" value="0" /></label>
        <button class="btn-secondary btn-sm pip-conc-decl" data-p="${activeFaction}">Lock discard (secret)</button></div>`;
    }
    const waiting = simoniac && sub === 'setup' ? _PIP_CONCLAVE_POWERS.filter(p => !declared[p]) : [];
    body += `<div class="pip-turn1-actions"><button class="btn-primary btn-sm" id="pip-conc-roll"${waiting.length ? ' disabled' : ''}>${sub === 'reroll' ? 'Roll again' : 'Roll the Conclave'}</button>${waiting.length ? `<span class="text-muted text-xs" style="margin-left:.4rem">waiting for ${waiting.length} discard(s)</span>` : ''}</div>`;
  } else if (sub === 'assign') {
    const mine = activeFaction;
    const v = votes[mine] || 0;
    if (_PIP_CONCLAVE_POWERS.includes(mine) && v > 0 && !assign[mine]) {
      body += `<div class="pip-conc-assign"><div class="text-sm" style="margin:.3rem 0">${_facLabel(mine)}: assign your <strong>${v}</strong> vote${v === 1 ? '' : 's'} (secret until everyone has assigned)</div>
        ${cands.map(k => `<label class="pip-conc-vote" style="display:inline-flex;margin:.15rem .5rem .15rem 0">${esc(_pipPopeName(k))} <input class="pip-conc-alloc" data-k="${esc(k)}" type="number" min="0" max="${v}" value="0" style="width:3.5rem;margin-left:.3rem" /></label>`).join('')}
        <div class="pip-turn1-actions"><button class="btn-primary btn-sm" id="pip-conc-assign" data-p="${mine}">Assign votes</button></div></div>`;
    } else if (assign[mine]) {
      body += `<div class="text-muted text-sm">Your votes: ${Object.entries(assign[mine]).map(([k, n]) => `${esc(_pipPopeName(k))} ${n}`).join(' · ')} — waiting for the others.</div>`;
    }
  }
  section.innerHTML = head + `<div class="pip-turn1-body">${body}</div>`;
  section.querySelectorAll('.pip-conc-decl').forEach(b => b.addEventListener('click', async () => {
    const inp = section.querySelector('.pip-conc-disc');
    try { await CastleAPI.pipConclaveDeclare(game.id, b.dataset.p, +inp.value || 0); await loadGameDetail(game.id); } catch (e) { alert(e.message); }
  }));
  qs('#pip-conc-roll', section)?.addEventListener('click', async () => {
    try {
      // First roll: store the auto-computed dice (the panel sees the whole board).
      if (!rolledOnce) { const d = {}; _PIP_CONCLAVE_POWERS.forEach(p => d[p] = baseDice[p] || 0); await CastleAPI.pipConclaveSetDice(game.id, d); }
      await CastleAPI.pipConclaveRoll(game.id); await loadGameDetail(game.id);
    } catch (e) { alert(e.message); }
  });
  qs('#pip-conc-assign', section)?.addEventListener('click', async (e) => {
    const alloc = {};
    section.querySelectorAll('.pip-conc-alloc').forEach(i => { const n = +i.value || 0; if (n) alloc[i.dataset.k] = n; });
    try { await CastleAPI.pipConclaveAssign(game.id, e.target.dataset.p, alloc); await loadGameDetail(game.id); } catch (err) { alert(err.message); }
  });
}

// ── PIP Edict phase (frontend) ──────────────────────────────────────────────
const _PIP_EDICT_CANCEL_NAMES = { 'PIP-010': 'Holy Prayer', 'PIP-024': 'Witchcraft' };
function _pipMyPlayerIds() {
  return new Set(((currentGame && currentGame.players) || []).filter(p => p.user_id === (currentUser && currentUser.id)).map(p => p.id));
}
function _pipMyNonModFactions() {
  return ((currentGame && currentGame.players) || [])
    .filter(p => p.user_id === (currentUser && currentUser.id) && p.faction && p.faction !== 'moderator')
    .map(p => p.faction);
}
function _pipEdictShell(inner) {
  return `<div class="pip-board-head"><strong>⚖ Edict phase</strong><span class="text-muted text-xs">— one secret card each · cancels first, then highest CP (ties solved in reverse impulse order)</span></div>
    <div class="pip-edict-body">${inner}</div>`;
}
// Alignment chip (⚑ PAPACY, …) for a PIP card. Shown wherever a card is
// displayed outside the owner's own hand — the Edict display and a hand
// revealed to another player — so the alignment is never lost on the way.
function _pipAlignTag(alignedFaction) {
  if (!alignedFaction) return '';
  return ` <span class="faction-${esc(alignedFaction)} text-xs" style="font-weight:700" title="Aligned to ${esc(alignedFaction)}">⚑ ${esc(alignedFaction.toUpperCase())}</span>`;
}
// Alignment of any card, whatever the list it comes from: the card's own
// fields first, then the PIP card table (loaded once) by code or by name, for
// lists and log lines that only carry a code or a name.
let _pipAlignMap = null, _pipAlignLoading = null;
function _pipLoadAlignMap() {
  if (_pipAlignMap || _pipAlignLoading || typeof CastleAPI === 'undefined') return _pipAlignLoading;
  _pipAlignLoading = CastleAPI.listCards('pip').then(cards => {
    const byNid = {}, byName = {};
    (cards || []).forEach(c => {
      const a = _pipCardAligned({ game_type_code: 'pip' }, c);
      if (!a) return;
      if (c.card_natural_id) byNid[c.card_natural_id] = a;
      if (c.name) byName[c.name] = a;
    });
    _pipAlignMap = { byNid, byName };
  }).catch(() => { _pipAlignLoading = null; });
  return _pipAlignLoading;
}
function _pipAlignOf(c) {
  if (!c || !currentGame || currentGame.game_type_code !== 'pip') return null;
  const own = _pipCardAligned(currentGame, c);
  if (own || c.is_home_card || c.card_type === 'home') return own;
  if (!_pipAlignMap) return null;
  return _pipAlignMap.byNid[c.card_natural_id] || _pipAlignMap.byName[c.name || c.card_name] || null;
}
const _pipAlignFor = (c) => _pipAlignTag(_pipAlignOf(c)) + _autoBadge(c);
// TM: the mark on a card whose event the server resolves only in part (games/tm/events.py
// REGISTRY, sent as card.automation): ⚙ partial. Every TM card is resolved in full since
// December 2026, so "⚙ auto" is no longer shown (the moderator's request of 17 Dec 2026).
function _autoBadge(c) {
  const a = c && c.automation;
  if (!a || a.level === 'auto') return '';
  const tip = `Automated by CASTLE: ${a.does}${a.manual ? `\nBy hand: ${a.manual}` : ''}`;
  return ` <span class="auto-badge auto-${a.level === 'auto' ? 'full' : 'partial'}" title="${esc(tip)}">⚙ ${a.level === 'auto' ? 'auto' : 'partial'}</span>`;
}
// Plain-text form for <option> lists, which can't hold markup.
const _pipAlignTxt = (c) => { const a = _pipAlignOf(c); return a ? ` · ⚑ ${a.toUpperCase()}` : ''; };
// Log lines name a card by its name; put the chip right after it.
function _pipTagCardsInLog(e, html) {
  if (!html || !currentGame || currentGame.game_type_code !== 'pip' || !_pipAlignMap) return html;
  const d = e.action_data || {};
  const names = [d.card_name, ...(Array.isArray(d.card_names) ? d.card_names : [])].filter(Boolean);
  names.forEach((nm, i) => {
    const a = (i === 0 && d.card_natural_id && _pipAlignMap.byNid[d.card_natural_id]) || _pipAlignMap.byName[nm];
    if (!a) return;
    const enc = esc(nm), at = html.indexOf(enc);
    if (at < 0 || html.slice(at + enc.length, at + enc.length + 80).includes('⚑')) return;
    const tagEnd = html.indexOf('</strong>', at);
    const cut = (tagEnd >= 0 && tagEnd === at + enc.length) ? tagEnd + 9 : at + enc.length;
    html = html.slice(0, cut) + _pipAlignTag(a) + html.slice(cut);
  });
  return html;
}
// ── TM: the printed card on hover (the table, 15 Dec 2026, option B) ──
// The name or number of a TM card in the hand, the piles, the active events,
// the journal and the response windows shows its picture (img/tm-cards) while
// the pointer is over it. The page looks the same; only the hover is new.
const TM_CARD_RE = /\bTM-(\d{3})\b/;
const TM_CARD_PICS = 131;        // img/tm-cards holds TM-001 … TM-131
const _tmPic = (n) => +n >= 1 && +n <= TM_CARD_PICS;
let _tmCardCat = null;          // { byName: { name: 'TM-NNN' } }, loaded once per page
function _tmCardCatalog() {
  if (_tmCardCat || !currentGame || currentGame.game_type_code !== 'tm') return _tmCardCat;
  _tmCardCat = { byName: {} };
  CastleAPI.listCards('tm').then(cs => (cs || []).forEach(c => {
    if (c && c.name && TM_CARD_RE.test(c.card_natural_id || '')) _tmCardCat.byName[c.name] = c.card_natural_id;
  })).catch(() => { _tmCardCat = null; });
  return _tmCardCat;
}
// Wraps `find` (already escaped) in the text of `html`, never inside a tag,
// an <option>, a <select> or a <textarea>; `all` wraps every one, else the first.
function _tmWrapInText(html, find, nid, all) {
  if (!find) return html;
  const parts = html.split(/(<[^>]*>)/);
  let skip = 0, done = false;
  for (let i = 0; i < parts.length && !done; i++) {
    const p = parts[i];
    if (i % 2) {
      if (/^<(option|select|textarea)\b/i.test(p)) skip++;
      else if (/^<\/(option|select|textarea)\s*>/i.test(p)) skip = Math.max(0, skip - 1);
      continue;
    }
    if (skip || !p.includes(find)) continue;
    const wrap = `<span class="tm-cref" data-tmcard="${nid}">${find}</span>`;
    parts[i] = all ? p.split(find).join(wrap) : p.replace(find, wrap);
    if (!all) done = true;
  }
  return parts.join('');
}
function _tmTagCardsInLog(e, html) {
  if (!html || !currentGame || currentGame.game_type_code !== 'tm') return html;
  const d = e.action_data || {}, cat = _tmCardCatalog();
  const codes = new Set((html.replace(/<[^>]*>/g, ' ').match(/\bTM-\d{3}\b/g) || []));
  codes.forEach(c => { if (_tmPic(c.slice(3))) html = _tmWrapInText(html, c, c, true); });
  const names = [[d.card_name, d.card_natural_id || d.nid], ...(Array.isArray(d.card_names) ? d.card_names.map(n => [n, null]) : [])];
  names.forEach(([nm, nid]) => {
    if (!nm || typeof nm !== 'string') return;
    nid = (nid && TM_CARD_RE.test(nid)) ? nid : (cat && cat.byName[nm]);
    if (nid && _tmPic(nid.slice(3))) html = _tmWrapInText(html, esc(nm), nid, false);
  });
  return html;
}
(function _tmCardHover() {
  let tip = null, cur = null;
  const ROWS = '.hand-card-header, .pile-card-name, .active-event-name, .tm-resp-row, .cos-offer-card';
  const idOf = (t) => {
    if (!(t instanceof Element) || !currentGame || currentGame.game_type_code !== 'tm') return null;
    if (t.closest('.tm-dock-full, .tm-dock-card')) return null;   // the hand's row shows the card itself
    const a = t.closest('[data-tmcard]');
    if (a) return _tmPic(a.dataset.tmcard.slice(3)) ? a.dataset.tmcard : null;
    const row = t.closest(ROWS);
    const own = row || (/^(STRONG|B|SPAN|LABEL)$/.test(t.tagName) && (t.textContent || '').length < 90 ? t : null);
    const m = own && (own.textContent || '').match(TM_CARD_RE);
    return m && _tmPic(m[1]) ? `TM-${m[1]}` : null;
  };
  const place = (ev) => {
    const W = tip.offsetWidth || 260, H = tip.offsetHeight || 364, vw = window.innerWidth, vh = window.innerHeight;
    let x = ev.clientX + 18, y = ev.clientY - H / 2;
    if (x + W > vw - 8) x = ev.clientX - W - 18;
    tip.style.left = Math.max(8, x) + 'px';
    tip.style.top = Math.max(8, Math.min(y, vh - H - 8)) + 'px';
  };
  let el = null;            // the element hovered, to tell a scroll that moves it from one elsewhere
  const hide = () => { if (tip) tip.hidden = true; cur = null; };
  const show = (ev) => {
    const nid = idOf(ev.target);
    el = nid ? ev.target : null;
    if (!nid) { if (cur) hide(); return; }
    if (!tip) {
      tip = document.createElement('div'); tip.className = 'tm-card-tip'; tip.hidden = true;
      tip.innerHTML = '<img alt="">'; document.body.appendChild(tip);
      tip.firstChild.addEventListener('error', () => { tip.hidden = true; });
      tip.firstChild.addEventListener('load', () => { if (cur) tip.hidden = false; });
    }
    if (cur !== nid) { cur = nid; tip.firstChild.alt = nid; tip.firstChild.src = `/castle/static/img/tm-cards/${nid}.webp`; }
    if (tip.firstChild.complete && tip.firstChild.naturalWidth) tip.hidden = false;
    place(ev);
  };
  document.addEventListener('mouseover', show);
  // the moderator's report of 17 Dec 2026: a scroll anywhere (the journal refreshing) hid the
  // card for good while the mouse stayed on it. Now a move brings it back, and only a scroll of
  // what holds the hovered card (the page, the hand) hides it.
  document.addEventListener('mousemove', (ev) => {
    if (cur && tip && !tip.hidden) place(ev);
    else if (ev.target !== el || !cur) show(ev);
  }, { passive: true });
  window.addEventListener('scroll', (ev) => {
    const t = ev.target;
    if (!el || t === document || t === window || (t instanceof Node && t.contains(el))) hide();
  }, { passive: true, capture: true });
  document.addEventListener('mouseleave', hide);
})();
function _pipEdictCardTag(s) {
  if (!s.card_name) return '<span class="text-muted">— hidden —</span>';
  const cp = s.is_cancel ? 'cancel' : `${s.cp != null ? s.cp : (s.card_ops_value ?? '?')} CP`;
  const al = _pipNormFaction(s.aligned_faction) || _pipAlignOf({ card_natural_id: s.card_natural_id, name: s.card_name });
  return `${esc(s.card_name)} <span class="text-muted text-xs">(${esc(s.card_natural_id || '')} · ${cp})</span>${_pipAlignTag(al)}`;
}
async function renderPipEdicts(game) {
  const section = qs('#pip-edicts-section');
  if (!section) return;
  if (!game || game.game_type_code !== 'pip' || !['setup', 'active'].includes(game.status)) {
    section.hidden = true; section.innerHTML = ''; return;
  }
  // The edict phase can't open (nor show its "Start now" button) until the
  // scripted Turn-1 opening — Civitate, both limited diplomacies and the
  // Macedonian Dynasty — has finished.
  const _t1 = game.game_variables && game.game_variables.pip_turn1;
  if (_t1 && _t1.step && _t1.step !== 'done') {
    section.hidden = true; section.innerHTML = ''; return;
  }
  let phase;
  try { phase = await CastleAPI.getEdicts(game.id); }
  catch (e) { section.hidden = true; section.innerHTML = ''; return; }
  section.hidden = false;
  const meFac = activeFaction || null;

  if (!phase || phase.status === 'skipped') {
    section.innerHTML = _pipEdictShell(
      `<div class="pip-edict-row"><span class="text-muted text-sm">Opens after the diplomacy phase.</span>
       <button class="btn-secondary btn-sm" id="pip-edict-start">Start now</button></div>`);
    qs('#pip-edict-start', section)?.addEventListener('click', async () => {
      try { await CastleAPI.edictStart(game.id, meFac); await loadGameDetail(game.id); }
      catch (e) { alert(e.message); }
    });
    return;
  }

  if (phase.status === 'pending') {
    const rows = phase.submissions.map(s =>
      `<span class="pip-edict-chip ${s.has_submitted ? 'done' : 'wait'}">${s.has_submitted ? '✓' : '⏳'} ${_facLabel(s.faction)}</span>`).join('');
    const remaining = phase.submissions.filter(s => !s.has_submitted).length;
    // Only the ACTIVE faction may submit/change ITS OWN edict — never pick the
    // edict for the other powers (the submission is secret until all are in).
    const mineToDo = [activeFaction].filter(f => {
      const s = phase.submissions.find(x => x.faction === f);
      return s && !s.has_submitted;
    });
    const canChange = [activeFaction].filter(f => {
      const s = phase.submissions.find(x => x.faction === f);
      return s && s.has_submitted;
    });
    let action = '';
    if (mineToDo.length) action = mineToDo.map(f => `<button class="btn-primary btn-sm pip-edict-submit" data-f="${esc(f)}">Submit ${_facLabel(f)}'s edict</button>`).join(' ');
    else if (canChange.length) action = canChange.map(f => `<button class="btn-secondary btn-sm pip-edict-submit" data-f="${esc(f)}">Change ${_facLabel(f)}'s edict</button>`).join(' ');
    // Turn 1 has no Ransom / Declarations of War phase, so the reminder is just
    // the Spring Deployment; from Turn 2 on, list all three pre-edict steps.
    const _preEdict = (game.current_turn || 1) === 1
      ? `don't forget to execute the <strong>Spring Deployment</strong>`
      : `don't forget to execute <strong>Ransom</strong>, <strong>Declarations of War</strong> and the <strong>Spring Deployment</strong>`;
    section.innerHTML = _pipEdictShell(
      `<div class="pip-edict-warn" style="background:rgba(201,150,90,.15);border:1px solid var(--accent,#c96);border-radius:6px;padding:.4rem .55rem;margin-bottom:.5rem;font-size:.82rem">⚠️ <strong>Before choosing your Edict</strong>, ${_preEdict} — it can change what you want to play.</div>
       <div class="pip-edict-status">${rows}</div>
       <div class="text-muted text-xs" style="margin:.35rem 0">${remaining} still to commit (secret until all are in).</div>
       <div class="pip-edict-actions">${action}</div>`);
    section.querySelectorAll('.pip-edict-submit').forEach(b =>
      b.addEventListener('click', () => _pipOpenEdictSubmit(game, phase, b.dataset.f)));
    return;
  }

  if (phase.status === 'revealed') {
    const ordered = [...phase.submissions].filter(s => s.order_index != null).sort((a, b) => a.order_index - b.order_index);
    const rows = ordered.map(s => {
      const isCur = s.order_index === phase.current_index;
      const st = s.played ? (s.cancelled ? 'cancelled' : 'done') : (s.cancelled ? 'cancelled' : (isCur ? 'current' : 'wait'));
      const badge = s.cancelled ? '<span class="pip-edict-b cancelled">cancelled</span>'
        : s.is_cancel ? '<span class="pip-edict-b cancel">cancel</span>'
        : (s.played ? '<span class="pip-edict-b done">resolved</span>' : '');
      // Click a line to reveal the edict's card text — impossible to recall
      // otherwise (same behaviour as TM's headline lines).
      const hasDesc = !!s.card_description;
      const desc = hasDesc ? `<div class="pip-edict-desc" style="display:none;margin:.25rem 0 .15rem 1.4rem;font-size:.8rem;color:var(--text-muted)">${esc(s.card_description)}</div>` : '';
      return `<div class="pip-edict-line ${st}"${hasDesc ? ' style="cursor:pointer"' : ''}>${isCur ? '▶ ' : ''}<span class="pip-swatch" style="background:${_pipPowerColor(s.faction)}"></span><strong>${_facLabel(s.faction)}</strong> — ${_pipEdictCardTag(s)} ${badge}${hasDesc ? ' <span class="text-muted text-xs pip-edict-caret">▸</span>' : ''}${desc}</div>`;
    }).join('');
    let action = '';
    // Only the ACTIVE faction may resolve its own edict — never act for another.
    if (phase.current_faction && phase.current_faction === activeFaction) {
      action = phase.current_kind === 'cancel'
        ? _pipEdictCancelUI(phase)
        : `<div class="pip-edict-actions">
             <input type="text" id="pip-edict-notes" placeholder="notes (optional)…" style="margin-bottom:.35rem" />
             <button class="btn-primary btn-sm" id="pip-edict-play">Play as event</button>
             <button class="btn-secondary btn-sm" id="pip-edict-discard">Discard (not playable)</button>
           </div>`;
    } else if (phase.current_faction) {
      action = `<div class="text-muted text-sm">Waiting for ${_facLabel(phase.current_faction)} to resolve their edict…</div>`;
    }
    section.innerHTML = _pipEdictShell(`<div class="pip-edict-order">${rows}</div>${action}`);
    section.querySelectorAll('.pip-edict-line').forEach(line => {
      const desc = line.querySelector('.pip-edict-desc');
      if (!desc) return;
      line.addEventListener('click', () => {
        const open = desc.style.display !== 'none';
        desc.style.display = open ? 'none' : 'block';
        const caret = line.querySelector('.pip-edict-caret');
        if (caret) caret.textContent = open ? '▸' : '▾';
      });
    });
    qs('#pip-edict-play', section)?.addEventListener('click', async (e) => {
      // A special card resolved as an edict-event still needs its target and
      // on-table disposition (e.g. PIP-152 asks against whom). Look up the rule
      // and prompt just like a normal hand play before committing.
      const curSub = phase.submissions.find(s => s.order_index === phase.current_index);
      const rule = curSub ? _pipSpecialRule(curSub.card_natural_id) : null;
      let target = null;
      if (rule && rule.target) {
        const pool = game.players
          .filter(p => p.faction && p.faction !== 'moderator' && (rule.target === 'any' || p.faction !== activeFaction))
          .map(p => p.faction);
        target = await pickFactionModal(`Target for ${curSub.card_name || 'this edict'}`, pool, game);
        if (!target) return;
      }
      const dispo = (rule && rule.dispo) ? rule.dispo(game, 'event') : null;
      e.target.disabled = true;
      try {
        await CastleAPI.edictPlayCurrent(game.id, qs('#pip-edict-notes', section)?.value || '', dispo, target);
        if (rule && rule.effect) { try { rule.effect(game, target); } catch (_) { /* best-effort */ } }
        await loadGameDetail(game.id);
      }
      catch (err) { alert(err.message); e.target.disabled = false; }
    });
    qs('#pip-edict-discard', section)?.addEventListener('click', async (e) => {
      if (!confirm('Discard this edict without playing it?')) return;
      e.target.disabled = true;
      try { await CastleAPI.edictDiscardCurrent(game.id, qs('#pip-edict-notes', section)?.value || ''); await loadGameDetail(game.id); }
      catch (err) { alert(err.message); e.target.disabled = false; }
    });
    section.querySelectorAll('.pip-edict-canceltgt').forEach(b => b.addEventListener('click', async () => {
      b.disabled = true;
      try { await CastleAPI.edictCancel(game.id, +b.dataset.t || null, b.dataset.restore === '1'); await loadGameDetail(game.id); }
      catch (err) { alert(err.message); b.disabled = false; }
    }));
    return;
  }

  if (phase.status === 'completed') {
    section.innerHTML = _pipEdictShell(`<div class="text-muted text-sm">✓ Edict phase resolved for this turn.</div>`);
    return;
  }
}
function _pipEdictCancelUI(phase) {
  const cur = phase.submissions.find(s => s.order_index === phase.current_index);
  // A cancel card may target ANY later still-unresolved edict, including the
  // other cancel card (Holy Prayer ↔ Witchcraft cancel each other).
  const targets = phase.submissions.filter(s => s.order_index != null && s.order_index > phase.current_index && !s.cancelled && !s.played);
  const isWitch = cur && cur.card_natural_id === 'PIP-024';
  const hpTargetId = (phase.extra_state || {}).holy_prayer_target;
  const hpTarget = hpTargetId ? phase.submissions.find(s => s.id === hpTargetId) : null;
  let btns = targets.map(t => `<button class="btn-primary btn-sm pip-edict-canceltgt" data-t="${t.id}">Cancel ${_facLabel(t.faction)}'s ${esc(t.card_name || 'edict')}</button>`).join(' ');
  if (isWitch && hpTarget && hpTarget.cancelled) {
    btns += ` <button class="btn-secondary btn-sm pip-edict-canceltgt" data-restore="1">Undo Holy Prayer's cancellation of ${_facLabel(hpTarget.faction)}</button>`;
  }
  return `<div class="pip-edict-actions"><div class="text-sm" style="margin-bottom:.3rem">Your ${esc(_PIP_EDICT_CANCEL_NAMES[cur?.card_natural_id] || 'cancel card')} must cancel an edict:</div>${btns || '<span class="text-muted text-sm">No edict left to cancel.</span>'}</div>`;
}
async function _pipOpenEdictSubmit(game, phase, faction) {
  let hand;
  try { hand = await CastleAPI.getHand(game.id, faction, { includeCommitted: true }); }
  catch (e) { alert('Could not load hand: ' + e.message); return; }
  const cards = (hand || []).filter(i => i.deck_type === 'main' && (i.state === 'in_hand' || i.state === 'edict_committed'));
  if (!cards.length) { alert('You have no main-deck cards to play as an edict.'); return; }
  const overlay = el('div', 'modal-overlay');
  overlay.style.cssText = 'position:fixed;inset:0;background:rgba(0,0,0,.6);z-index:9999;display:flex;align-items:center;justify-content:center';
  const box = el('div', 'card'); box.style.cssText = 'min-width:320px;max-width:92vw;padding:1rem';
  const opts = cards.map(i => {
    const c = i.card;
    return `<option value="${i.id}">${esc(c.name)} — ${esc(c.card_natural_id || '')} (${c.ops_value ?? '?'} CP)${esc(_pipAlignTxt(c))}</option>`;
  }).join('');
  box.innerHTML = `<div class="section-title" style="margin-bottom:.5rem">Edict for ${_facLabel(faction)}</div>
    <p class="text-muted text-xs" style="margin-bottom:.5rem">Any card may be played as an edict. It stays secret until everyone has committed. A card that isn't playable is simply discarded when resolved.</p>
    <select id="pip-edict-card" style="width:100%">${opts}</select>
    <div style="margin-top:.6rem;display:flex;gap:.4rem;justify-content:flex-end">
      <button class="btn-ghost btn-sm" id="pip-edict-cancelbtn">Cancel</button>
      <button class="btn-primary btn-sm" id="pip-edict-commit">Commit</button>
    </div>`;
  overlay.appendChild(box); document.body.appendChild(overlay);
  const close = () => overlay.remove();
  qs('#pip-edict-cancelbtn', box).addEventListener('click', close);
  qs('#pip-edict-commit', box).addEventListener('click', async () => {
    const cid = parseInt(qs('#pip-edict-card', box).value);
    try { await CastleAPI.edictSubmit(game.id, cid, faction); close(); await loadGameDetail(game.id); }
    catch (e) { alert(e.message); }
  });
  overlay.addEventListener('click', e => { if (e.target === overlay) close(); });
}

async function renderHeadlinesPanel(game) {
  let section = qs('#headlines-section');
  if (!section) {
    // Defensive: if index.html is cached without the div, inject it so the
    // panel still renders. Slot it right above the hand section.
    section = el('div');
    section.id = 'headlines-section';
    section.hidden = true;
    section.style.marginBottom = '1rem';
    const hand = qs('#hand-section');
    if (hand && hand.parentNode) {
      hand.parentNode.insertBefore(section, hand);
    } else {
      return;
    }
  }
  if (!game) return;
  if (!['setup', 'active'].includes(game.status)) {
    section.hidden = true; section.innerHTML = ''; return;
  }
  let phase;
  try { phase = await CastleAPI.tmGetHeadlines(game.id); }
  catch (err) {
    console.error('[Headlines] fetch failed:', err);
    section.hidden = true; section.innerHTML = ''; return;
  }
  if (!phase || phase.status === 'skipped') {
    section.hidden = true; section.innerHTML = ''; return;
  }

  section.hidden = false;
  const meFac = activeFaction || null;
  const isMod = meFac === 'moderator';

  if (phase.status === 'pending') {
    section.innerHTML = _renderHeadlinesPending(phase, meFac, isMod);
    const submitBtn = qs('#headlines-submit-btn', section);
    if (submitBtn) submitBtn.addEventListener('click', () => openHeadlinesSubmitModal(game, phase));
    qs('#headlines-skip-btn', section)?.addEventListener('click', async (ev) => {
      if (!confirm('Skip this turn\'s Headline Phase? The cards chosen go back to their hands and the Spring Phase follows.')) return;
      const btn = ev.currentTarget;      // null after an await
      btn.disabled = true;
      try { await CastleAPI.tmSkipHeadlines(game.id); await loadGameDetail(currentGameId); }
      catch (err) { alert(err.message); btn.disabled = false; }
    });
    return;
  }
  if (phase.status === 'revealed') {
    section.innerHTML = _renderHeadlinesRevealed(phase, meFac, isMod);
    qs('#headlines-play-btn', section)?.addEventListener('click', () => doPlayHeadline(section));
    qs('#headlines-pick-minor-btn', section)?.addEventListener('click', () => openMinorPowerModal(game));
    qs('#headlines-end-impulse-btn', section)?.addEventListener('click', async (ev) => {
      const btn = ev.currentTarget;      // null after an await
      const last = (((game.game_variables || {}).tm_impulse || {}).log || []).filter(tmLiveImpulse).slice(-1)[0] || {};
      const left = last.kind === 'headline' ? Math.max(0, (last.cp || 0) - (last.spent || []).reduce((t, x) => t + (x.cp || 0), 0)) : 0;
      if (left) {
        const v = await _choiceDialog({ title: 'End the headline impulse?',
          html: `<p>${left} CP of this impulse are still unspent: they are lost when it ends (11.1).</p>`,
          options: [{ label: 'End it', value: 'yes', primary: true }] });
        if (v !== 'yes') return;
      }
      btn.disabled = true;
      try { await CastleAPI.tmEndHeadlineImpulse(currentGameId); await loadGameDetail(currentGameId); }
      catch (e) { btn.disabled = false; const x = qs('#headlines-end-error', section); if (x) x.textContent = e.message; }
    });
    section.querySelectorAll('[data-headlines-tradeoff]').forEach(btn => {
      btn.addEventListener('click', async () => {
        const accept = btn.dataset.headlinesTradeoff === 'accept';
        const label = accept
          ? `Accept the tradeoff? You will lose ${btn.dataset.cost} admin this turn and gain 1 VP.`
          : 'Decline the admin/VP tradeoff?';
        if (!confirm(label)) return;
        section.querySelectorAll('[data-headlines-tradeoff]').forEach(b => b.disabled = true);
        try {
          await CastleAPI.tmHeadlinesAdminTradeoff(currentGameId, accept);
          await loadGameDetail(currentGameId);
        } catch (err) {
          alert(err.message);
          section.querySelectorAll('[data-headlines-tradeoff]').forEach(b => b.disabled = false);
        }
      });
    });
    // Click a headline name to expand its description (scoped to this row).
    section.querySelectorAll('.headline-card-name').forEach(nameEl => {
      const rowEl = nameEl.closest('div');
      const detailEl = rowEl ? rowEl.querySelector('.headline-card-detail') : null;
      if (!detailEl) return;
      nameEl.addEventListener('click', () => {
        const open = detailEl.style.display !== 'none';
        detailEl.style.display = open ? 'none' : 'block';
        const toggleEl = nameEl.querySelector('.headline-card-toggle');
        if (toggleEl) toggleEl.textContent = open ? '▸' : '▾';
      });
    });
    return;
  }
  if (phase.status === 'completed') {
    section.innerHTML = _renderHeadlinesCompleted(phase);
    return;
  }
}

function _renderHeadlinesPending(phase, meFac, isMod) {
  const mySub = phase.submissions.find(s => s.faction === meFac);
  const remaining = phase.submissions.filter(s => !s.has_submitted).length;
  const statusRows = phase.submissions.map(s => {
    const ok = s.has_submitted ? '✓' : '⏳';
    return `<span style="margin-right:.75rem">${ok} ${_facLabel(s.faction)}</span>`;
  }).join('');
  let action = '';
  if (meFac && meFac !== 'moderator' && mySub) {
    if (!mySub.has_submitted) {
      action = `<button class="btn-primary btn-sm" id="headlines-submit-btn">Submit your Headline + Support</button>`;
    } else {
      action = `<div style="margin-top:.3rem;display:flex;align-items:center;gap:.5rem;flex-wrap:wrap">
        <span class="text-muted text-xs">✓ Submitted. Waiting for ${remaining} other player(s).</span>
        <button class="btn-ghost btn-sm" id="headlines-submit-btn" title="Replace your headline + support; available until everyone has submitted">Change my picks</button>
      </div>`;
    }
  }
  if (isMod && !CastleAPI.readOnly) {
    action += `<div style="margin-top:.3rem"><button class="btn-ghost btn-sm" id="headlines-skip-btn" title="Moderator correction: until the Headlines are over no card but Espionage is played">Skip the Headlines (moderator)</button></div>`;
  }
  return `
    <div class="active-event" style="border-color:var(--line-strong);border-left-color:var(--steel);background:var(--steel-wash)">
      <div class="active-event-name">📰 Headlines — Turn ${phase.turn_number}
        <span class="badge" style="background:#24507a;color:#fff;font-size:.65rem;margin-left:.4rem">SUBMISSION PHASE</span>
      </div>
      <div style="margin:.4rem 0">${statusRows}</div>
      ${action}
    </div>`;
}

// A Headline or Support card's name that shows the card's picture on hover (TM only: _tmCardHover)
const _hlCard = (nid) => (nid && /^TM-\d{3}$/.test(nid)) ? ` data-tmcard="${esc(nid)}"` : '';

function _renderHeadlinesRevealed(phase, meFac, isMod) {
  const ordered = [...phase.submissions].sort((a, b) => (a.rank || 99) - (b.rank || 99));
  const meIsCurrent = phase.current_rank_faction && phase.current_rank_faction === meFac;
  const d6 = phase.extra_state?.rank2_d6;
  const rank2outcome = phase.extra_state?.rank2_outcome;
  const minorChoice = phase.extra_state?.minor_power_choice;
  const rows = ordered.map(s => {
    const played = s.headline_played ? ' ✓' : (s.rank === phase.current_rank ? ' ▶' : '');
    // the card's picture on hover (data-tmcard: _tmCardHover), the moderator's request of 17 Dec 2026
    const supportStr = `<span class="text-muted text-xs">Support:</span> <span${_hlCard(s.support_card_natural_id)}>${esc(s.support_card_name || '?')}</span> <span class="text-muted text-xs">(${s.support_cp ?? '?'} CP)</span>`;
    const headlineSuffix = s.rank === 4 && s.headline_played
      ? ` <span class="text-muted text-xs">— discarded (rank 4 loses event)</span>` : '';
    const hasDetail = !!s.headline_card_description;
    const headlineStr = `<span class="text-muted text-xs">Headline:</span> <span class="headline-card-name"${_hlCard(s.headline_card_natural_id)} style="${hasDetail ? 'cursor:pointer;text-decoration:underline dotted' : ''}" title="${hasDetail ? 'Click to expand' : ''}">${esc(s.headline_card_name || '?')}${hasDetail ? ' <span class="text-muted text-xs headline-card-toggle">▸</span>' : ''}</span>${headlineSuffix}`;
    const detail = hasDetail
      ? `<div class="headline-card-detail" style="display:none;margin-top:.25rem;padding:.35rem .5rem;background:var(--bg-hover);border-radius:var(--radius);border:1px solid var(--border)">
           <div class="text-xs">
             <span class="badge badge-${esc(s.headline_card_type || 'event')}">${esc(s.headline_card_type || '?')}</span>
             <span class="text-muted" style="margin-left:.4rem">${s.headline_card_ops_value ?? '?'} ops</span>
             <span class="text-muted" style="margin-left:.4rem;font-family:monospace">${esc(s.headline_card_natural_id || '')}</span>
           </div>
           <div class="text-xs" style="margin-top:.25rem;line-height:1.5">${esc(s.headline_card_description)}</div>
         </div>`
      : '';
    let extra = s.rank === 2 && d6 != null
      ? `<div class="text-xs" style="margin-top:.15rem">🎲 d6 = <strong>${d6}</strong> · ${esc(({ vp: '5 or more: 1 VP', admin_tradeoff: 'may give Admin points to reach the 5', no_vp: 'no VP (not enough Admin to reach the 5; it never goes below 0)' })[rank2outcome] || rank2outcome || '')}</div>`
      : '';
    if (s.rank === 2 && rank2outcome === 'admin_tradeoff') {
      const decision = phase.extra_state?.rank2_admin_tradeoff;
      const isMeRank2 = s.faction === meFac;
      const cost = d6 >= 1 && d6 < 5 ? 5 - d6 : 0;      // 10: one Admin point a pip, to reach the 5
      const eff = _effectiveRuler(currentGame, s.faction);
      const eligible = cost > 0 && eff && eff.admin >= cost;
      if (decision === 'accepted') {
        const c = phase.extra_state?.rank2_admin_tradeoff_cost || cost;
        extra += `<div class="text-xs" style="margin-top:.15rem;color:var(--success)">Accepted: −${c} admin (this turn), +1 VP.</div>`;
      } else if (decision === 'declined') {
        extra += `<div class="text-xs" style="margin-top:.15rem;color:var(--text-muted)">Tradeoff declined.</div>`;
      } else if (isMeRank2 && eligible) {
        extra += `<div style="margin-top:.25rem;display:flex;gap:.4rem;flex-wrap:wrap">
          <button class="btn-primary btn-sm" data-headlines-tradeoff="accept" data-cost="${cost}">Accept −${cost} admin → +1 VP</button>
          <button class="btn-ghost btn-sm" data-headlines-tradeoff="decline">Decline</button>
        </div>`;
      } else if (isMeRank2) {
        extra += `<div class="text-xs" style="margin-top:.15rem;color:var(--text-muted)">Your current admin (${eff?.admin ?? '?'}) is too low for this tradeoff.</div>`;
      }
    }
    return `<div style="border-top:1px solid var(--border);padding:.3rem 0">
      <strong>#${s.rank}</strong> ${_facLabel(s.faction)}${played}<br>
      ${headlineStr}<br>
      ${supportStr}
      ${detail}
      ${extra}
    </div>`;
  }).join('');

  let action = '';
  const waiting = phase.extra_state?.waiting;
  const lastImp = (((currentGame?.game_variables || {}).tm_impulse || {}).log || []).filter(tmLiveImpulse).slice(-1)[0] || {};
  const rank2 = ordered.find(s => s.rank === 2);        // 10: the Admin points are given before the event is executed
  const rank2Cost = d6 >= 1 && d6 < 5 ? 5 - d6 : 0;
  const deciding = phase.current_rank === 2 && rank2outcome === 'admin_tradeoff' && !phase.extra_state?.rank2_admin_tradeoff
    && rank2Cost > 0 && (_effectiveRuler(currentGame, rank2?.faction)?.admin ?? -1) >= rank2Cost;
  if (waiting && lastImp.kind === 'granted') {
    action = lastImp.player === meFac
      ? `<p class="text-xs" style="margin-top:.5rem">This headline gives you CP: spend them with the <strong>Actions</strong> menu on the map, then end the impulse there.</p>`
      : `<p class="text-muted text-xs" style="margin-top:.5rem">${_facLabel(lastImp.player)} is spending the CP this headline gives…</p>`;
  } else if (waiting) {
    // 10: the executed headline is an impulse: its CP spent with the action menu on the map
    action = (waiting === meFac || isMod)
      ? `<div style="margin-top:.5rem" class="text-xs">Your headline is resolved as an impulse (10): spend its CP with the <strong>Actions</strong> menu on the map, then end it.
          <div style="margin-top:.3rem"><button class="btn-primary btn-sm" id="headlines-end-impulse-btn">End the headline impulse</button></div>
          <p class="error-msg" id="headlines-end-error"></p></div>`
      : `<p class="text-muted text-xs" style="margin-top:.5rem">${_facLabel(waiting)} is spending the CP of their headline…</p>`;
  } else if (phase.current_rank >= 1 && phase.current_rank <= 3) {
    if (meIsCurrent && deciding) {
      action = '<p class="text-xs" style="margin-top:.5rem">Decide first whether to give Admin points for the VP: only then is your event executed (10).</p>';
    } else if (meIsCurrent) {
      action = `<div style="margin-top:.5rem">
        <textarea id="headlines-play-notes" placeholder="How are you playing it? (notes for the log)…" rows="2" style="width:100%;font-size:.78rem;margin-bottom:.3rem"></textarea>
        <button class="btn-primary btn-sm" id="headlines-play-btn">Play your Headline (rank #${phase.current_rank})</button>
        <p class="error-msg" id="headlines-play-error"></p>
      </div>`;
    } else if (phase.current_rank_faction) {
      action = `<p class="text-muted text-xs" style="margin-top:.5rem">Waiting for ${_facLabel(phase.current_rank_faction)} to play their rank #${phase.current_rank} headline…</p>`;
    }
  } else if (phase.current_rank === 4) {
    if (meIsCurrent) {
      action = `<div style="margin-top:.5rem">
        <button class="btn-primary btn-sm" id="headlines-pick-minor-btn">Move an influence marker…</button>
        <p class="error-msg" id="headlines-pick-error"></p>
      </div>`;
    } else if (phase.current_rank_faction) {
      action = `<p class="text-muted text-xs" style="margin-top:.5rem">Waiting for ${_facLabel(phase.current_rank_faction)} to pick their minor power…</p>`;
    }
  }

  const mv4 = phase.extra_state?.minor_power_move;
  const minorLine = minorChoice
    ? `<p class="text-xs" style="margin-top:.3rem">Rank 4: ${minorChoice === 'none' ? 'no influence marker moved'
        : mv4 ? `${esc(_facLabel(mv4.player))}'s marker on <strong>${esc(mv4.minor.toUpperCase())}</strong> ${mv4.from} → ${mv4.to}`
        : `<strong>${esc(minorChoice.toUpperCase())}</strong>`}</p>`
    : '';

  return `
    <div class="active-event" style="border-color:var(--line-strong);border-left-color:var(--steel);background:var(--steel-wash)">
      <div class="active-event-name">📰 Headlines — Turn ${phase.turn_number}
        <span class="badge" style="background:#24507a;color:#fff;font-size:.65rem;margin-left:.4rem">RESOLVING</span>
      </div>
      ${rows}
      ${minorLine}
      ${action}
    </div>`;
}

function _renderHeadlinesCompleted(phase) {
  const ordered = [...phase.submissions].sort((a, b) => (a.rank || 99) - (b.rank || 99));
  const lines = ordered.map(s =>
    `<div>#${s.rank} ${_facLabel(s.faction)} · <span${_hlCard(s.headline_card_natural_id)}>${esc(s.headline_card_name || '?')}</span> (CP ${s.support_cp ?? '?'})</div>`
  ).join('');
  const minorChoice = phase.extra_state?.minor_power_choice;
  return `
    <details class="active-event" style="border-color:var(--border)">
      <summary class="text-muted text-xs">📰 Headlines — Turn ${phase.turn_number} (completed)</summary>
      <div style="margin-top:.4rem">${lines}${minorChoice ? `<div class="text-xs" style="margin-top:.25rem">Rank 4 picked <strong>${esc(minorChoice.toUpperCase())}</strong></div>` : ''}</div>
    </details>`;
}

async function openHeadlinesSubmitModal(game, phase) {
  let hand;
  try { hand = await CastleAPI.getHand(game.id, activeFaction, { includeCommitted: true }); }
  catch (e) { alert('Could not load hand: ' + e.message); return; }
  // Include cards already locked in a previous submission (state =
  // headlines_committed) so the player can keep them or swap one out.
  const mySub = phase?.submissions?.find(s => s.faction === activeFaction);
  const isReplacing = !!(mySub && mySub.has_submitted);
  const mainCards = (hand || []).filter(i =>
    i.deck_type === 'main' && (i.state === 'in_hand' || i.state === 'headlines_committed')
  );
  const headlineOptions = mainCards.filter(i => _HEADLINE_ALLOWED_TYPES.has(_cardTypeOf(i.card)));
  const supportOptions  = mainCards.filter(i => _SUPPORT_ALLOWED_TYPES.has(_cardTypeOf(i.card)));

  if (headlineOptions.length === 0 || supportOptions.length === 0) {
    alert('You do not have eligible cards for both slots. Check your hand.');
    return;
  }

  const overlay = el('div', 'overlay');
  const box = el('div', 'overlay-box');
  box.style.maxWidth = '500px';
  const optHTML = (list, preselected) => list.map(i => {
    const c = i.card;
    const cp = c.ops_value_headline != null ? `${c.ops_value} / ${c.ops_value_headline}hl` : `${c.ops_value} CP`;
    const sel = (preselected && i.id === preselected) ? ' selected' : '';
    return `<option value="${i.id}"${sel}>${esc(c.name)} — ${esc(_cardTypeOf(c))} (${cp})${esc(_pipAlignTxt(c))}</option>`;
  }).join('');
  const preHeadline = isReplacing ? mySub.headline_card_instance_id : null;
  const preSupport  = isReplacing ? mySub.support_card_instance_id  : null;
  box.innerHTML = `
    <div class="overlay-header"><h3>📰 ${isReplacing ? 'Change your Headlines' : 'Submit your Headlines'}</h3></div>
    <p class="text-sm" style="margin:.4rem 0 .75rem">
      Pick one card as <strong>Headline</strong> and a different one as <strong>Support</strong>.
      ${isReplacing
        ? 'You can keep changing until every player has submitted.'
        : 'You can change your picks later, as long as not everyone has submitted yet.'}
    </p>
    <div class="form-group">
      <label>Headline (home / mandatory / event)</label>
      <select id="hl-headline">${optHTML(headlineOptions, preHeadline)}</select>
    </div>
    <div class="form-group">
      <label>Support (home / event / response / combat / cp)</label>
      <select id="hl-support">${optHTML(supportOptions, preSupport)}</select>
    </div>
    <div class="flex gap" style="justify-content:flex-end">
      <button class="btn-secondary" id="hl-cancel">Cancel</button>
      <button class="btn-primary"   id="hl-submit">${isReplacing ? 'Update' : 'Submit'}</button>
    </div>
    <p class="error-msg" id="hl-error" style="margin-top:.4rem"></p>`;
  overlay.appendChild(box);
  document.body.appendChild(overlay);
  const close = () => overlay.remove();
  qs('#hl-cancel', box).addEventListener('click', close);
  qs('#hl-submit', box).addEventListener('click', async () => {
    const hid = parseInt(qs('#hl-headline', box).value);
    const sid = parseInt(qs('#hl-support',  box).value);
    if (hid === sid) {
      qs('#hl-error', box).textContent = 'Headline and Support must be different cards.';
      return;
    }
    try {
      await CastleAPI.tmSubmitHeadlines(game.id, hid, sid, activeFaction);
      close();
      await loadGameDetail(game.id);
    } catch (e) { qs('#hl-error', box).textContent = e.message; }
  });
  overlay.addEventListener('click', (e) => { if (e.target === overlay) close(); });
}

async function doPlayHeadline(section) {
  const btn     = qs('#headlines-play-btn', section);
  const notesEl = qs('#headlines-play-notes', section);
  const errEl   = qs('#headlines-play-error', section);
  errEl.textContent = '';
  if (btn?.disabled) return;
  if (btn) { btn.disabled = true; btn.textContent = 'Playing…'; }
  try {
    await CastleAPI.tmPlayCurrentHeadline(currentGameId, notesEl?.value || '');
    await loadGameDetail(currentGameId);
  } catch (e) {
    errEl.textContent = e.message;
    if (btn) { btn.disabled = false; btn.textContent = `Play your Headline`; }
  }
}

// 21.7 Treaty of Senlis: France signs it alone (Diplomacy Phase, or extending its
// impulse); after the Maximilian event it costs a random resource or a chosen card.
// 11.0, 16.3, 20.9: Spain extends its impulse without a resource: a Castilian leader
// to a Canary port at no cost, or the extra Mesta roll (Brittany). Either ends it.
async function openSpainExtendModal(game) {
  let o;
  try { o = await CastleAPI.tmSpainExtendOptions(game.id, 'spain'); }
  catch (e) { alert(e.message); return; }
  const overlay = el('div', 'overlay');
  const box = el('div', 'overlay-box');
  box.style.maxWidth = '520px';
  const can = o.canary || [];
  const canHtml = !o.ok ? '' : can.length
    ? `<div class="flex gap" style="flex-wrap:wrap;align-items:center;margin:.3rem 0">
        <select id="spx-leader">${can.map((x, i) => `<option value="${i}">${esc(x.leader_name)} (in ${esc(x.from_name)})</option>`).join('')}</select>
        to <select id="spx-to"></select>
        <button class="btn-primary btn-sm" id="spx-canary">Move the leader and end my impulse</button></div>`
    : '<p class="text-muted text-sm">No Castilian leader can go now: one must stand in a Castilian home space that Spain controls, and Spain must control a Canary port (Lanzarote, Fuerteventura, El Hierro).</p>';
  const m = o.mesta || {};
  const mestaHtml = !o.ok ? '' : m.ok
    ? `<button class="btn-primary btn-sm" id="spx-mesta">Roll on the Mesta Table and end my impulse</button>`
    : `<p class="text-muted text-sm">${esc(m.why || 'Not now')}</p>`;
  box.innerHTML = `
    <div class="overlay-header"><h3>Extend the impulse without a resource</h3></div>
    ${o.ok ? `<p class="text-sm" style="margin:.4rem 0">Instead of playing a resource (11.0), Spain may do <strong>one</strong> of these. Either ends the impulse; unspent CP are lost.</p>
    <h4 style="margin:.6rem 0 .2rem">🏝 A leader to the Canaries (16.3)</h4>
    <p class="text-xs text-muted">One Castilian leader, alone, at no CP cost, from a Castilian home space to a Canary port Castile controls.</p>
    ${canHtml}
    <h4 style="margin:.8rem 0 .2rem">🐑 Extra Mesta roll (20.9)</h4>
    <p class="text-xs text-muted">With at least two Castilian militias supporting the War in Brittany; once a turn; the modifiers that apply now.</p>
    ${mestaHtml}` : `<p class="text-sm">${esc(o.why || 'Not now')}</p>`}
    <div class="flex gap" style="justify-content:flex-end;margin-top:.8rem"><button class="btn-ghost" id="spx-cancel">Close</button></div>
    <p class="error-msg" id="spx-error" style="margin-top:.4rem"></p>`;
  overlay.appendChild(box);
  document.body.appendChild(overlay);
  const close = () => overlay.remove();
  qs('#spx-cancel', box).addEventListener('click', close);
  overlay.addEventListener('click', (e) => { if (e.target === overlay) close(); });
  const fillTo = () => {
    const x = can[+(qs('#spx-leader', box) || {}).value || 0];
    const sel = qs('#spx-to', box);
    if (x && sel) sel.innerHTML = x.to.map(t => `<option value="${esc(t)}">${esc((x.to_names || {})[t] || t)}</option>`).join('');
  };
  qs('#spx-leader', box)?.addEventListener('change', fillTo);
  fillTo();
  const go = async (ev, body) => {
    const btn = ev.currentTarget;      // null after an await
    btn.disabled = true;
    try { await CastleAPI.tmSpainExtend(game.id, body, 'spain'); close(); await loadGameDetail(game.id); }
    catch (e) { btn.disabled = false; qs('#spx-error', box).textContent = e.message; }
  };
  qs('#spx-canary', box)?.addEventListener('click', (ev) => {
    const x = can[+qs('#spx-leader', box).value];
    go(ev, { kind: 'canary_leader', leader: x.leader, to: qs('#spx-to', box).value });
  });
  qs('#spx-mesta', box)?.addEventListener('click', (ev) => go(ev, { kind: 'mesta' }));
}
async function openSenlisModal(game) {
  const gv = game.game_variables || {};
  const cost = !!gv.maximilian_played || (gv.tm_markers || []).some(m => m.kind === 'piece' && m.type === 'maximilian_played');
  let cards = [];
  if (cost) {
    try { cards = (await CastleAPI.getHand(game.id, 'france')).filter(i => i.card && i.deck_type === 'main' && !i.card.is_home_card); }
    catch (_) { cards = []; }
  }
  const overlay = el('div', 'overlay');
  const box = el('div', 'overlay-box');
  box.style.maxWidth = '480px';
  box.innerHTML = `
    <div class="overlay-header"><h3>Treaty of Senlis (1493)</h3></div>
    <p class="text-sm" style="margin:.4rem 0 .6rem">France signs it alone (21.7). On this turn the Emperor Maximilian event cannot be
      executed; from now on Maximilian no longer intervenes over Metz; if he is besieging Milan or Metz he leaves the map with his army.</p>
    ${cost ? `<p class="text-sm"><strong>Maximilian was played:</strong> pay a random resource or a card you choose.</p>
      <div class="flex gap" style="flex-wrap:wrap;align-items:center;margin:.3rem 0">
        <label class="text-sm"><input type="radio" name="sen-pay" value="resource" checked> A random resource</label>
        <label class="text-sm"><input type="radio" name="sen-pay" value="card" ${cards.length ? '' : 'disabled'}> This card:</label>
        <select id="sen-card" ${cards.length ? '' : 'disabled'}>${cards.map(i => `<option value="${i.id}">${esc(i.card.name)}</option>`).join('')}</select></div>` : ''}
    <div class="flex gap" style="justify-content:flex-end;margin-top:.6rem">
      <button class="btn-ghost" id="sen-cancel">Cancel</button>
      <button class="btn-primary" id="sen-go">Sign the treaty</button>
    </div>
    <p class="error-msg" id="sen-error" style="margin-top:.4rem"></p>`;
  overlay.appendChild(box);
  document.body.appendChild(overlay);
  const close = () => overlay.remove();
  qs('#sen-cancel', box).addEventListener('click', close);
  overlay.addEventListener('click', (e) => { if (e.target === overlay) close(); });
  qs('#sen-go', box).addEventListener('click', async (ev) => {
    const how = cost ? (box.querySelector('input[name="sen-pay"]:checked') || {}).value : null;
    const body = how === 'card' ? { pay: 'card', card_id: +qs('#sen-card', box).value } : how ? { pay: how } : {};
    const btn = ev.currentTarget;      // null after an await
    btn.disabled = true;
    try { await CastleAPI.tmSenlis(game.id, body, 'france'); close(); await loadGameDetail(game.id); }
    catch (e) { btn.disabled = false; qs('#sen-error', box).textContent = e.message; }
  });
}
// 21.7 Treaty of Barcelona signed by France without the card: (a) in the
// Diplomacy Phase or extending its impulse; (c) in its Spring Deployment.
function _tmBarcelonaOpen(game) {
  const gv = game.game_variables || {};
  return !gv.treaty_barcelona && !gv.naples_dissolved && (game.current_turn || 1) >= 2;
}
async function openBarcelonaModal(game, mode) {
  let cards = [];
  if (mode === 'c') {
    try { cards = (await CastleAPI.getHand(game.id, 'france')).filter(i => i.card && i.deck_type === 'main' && !i.card.is_home_card); }
    catch (_) { cards = []; }
  }
  const opts = cards.map(i => `<option value="${i.id}">${esc(i.card.name)}</option>`).join('');
  const overlay = el('div', 'overlay');
  const box = el('div', 'overlay-box');
  box.style.maxWidth = '500px';
  box.innerHTML = `
    <div class="overlay-header"><h3>Treaty of Barcelona (1493)</h3></div>
    ${mode === 'a' ? `<p class="text-sm" style="margin:.4rem 0 .6rem">France cedes the Roussillon spaces it controls to Aragon (non-Spanish units there are displaced);
      each side gives back the other's home spaces it holds, and whoever gives back more fortified, strategic and key spaces gains the difference in VP;
      Spain and France are at peace. The Treaty of Barcelona card leaves the game.</p>`
    : `<p class="text-sm" style="margin:.4rem 0 .6rem">During your Spring Deployment you give Spain two cards you choose, or a random resource and one card you choose.
      The war state stays as it is; the treaty counts as signed and its card leaves the game.</p>
      <div class="text-sm"><label><input type="radio" name="bc-how" value="two" checked> Two cards:</label>
        <select id="bc-c1">${opts}</select> <select id="bc-c2">${opts}</select></div>
      <div class="text-sm" style="margin-top:.3rem"><label><input type="radio" name="bc-how" value="res"> A random resource and this card:</label>
        <select id="bc-c3">${opts}</select></div>`}
    <div class="flex gap" style="justify-content:flex-end;margin-top:.6rem">
      <button class="btn-ghost" id="bc-cancel">Cancel</button>
      <button class="btn-primary" id="bc-go">Sign the treaty</button>
    </div>
    <p class="error-msg" id="bc-error" style="margin-top:.4rem"></p>`;
  overlay.appendChild(box);
  document.body.appendChild(overlay);
  if (mode === 'c' && cards.length > 1) qs('#bc-c2', box).selectedIndex = 1;
  const close = () => overlay.remove();
  qs('#bc-cancel', box).addEventListener('click', close);
  overlay.addEventListener('click', (e) => { if (e.target === overlay) close(); });
  qs('#bc-go', box).addEventListener('click', async (ev) => {
    let body = { mode };
    if (mode === 'c') {
      const how = (box.querySelector('input[name="bc-how"]:checked') || {}).value;
      body = how === 'res' ? { mode, resource: true, cards: [+qs('#bc-c3', box).value] }
        : { mode, cards: [+qs('#bc-c1', box).value, +qs('#bc-c2', box).value] };
    }
    const btn = ev.currentTarget;      // null after an await
    btn.disabled = true;
    try { await CastleAPI.tmBarcelona(game.id, body, 'france'); close(); await loadGameDetail(game.id); }
    catch (e) { btn.disabled = false; qs('#bc-error', box).textContent = e.message; }
  });
}
function _tmSenlisOpen(game) {
  const gv = game.game_variables || {};
  const signed = !!((((gv.tm_vp || {}).flags || {}).france || {}).senlis);
  const war = (gv.tm_markers || []).some(m => m.kind === 'unit' && (m.space === 'war_burgundy' || m.space === 'war_brittany')
    && /^independent\./.test(m.ctype || ''));                 // 20.9: over once no independent unit is left
  return !signed && !war && (game.current_turn || 1) >= 3;
}

function openMinorPowerModal(game) {
  // 10, FOURTH PLACE: "you may move any player's influence marker on a Minor Power up or down one space"
  const overlay = el('div', 'overlay');
  const box = el('div', 'overlay-box');
  box.style.maxWidth = '460px';
  const gv = game.game_variables || {}, mins = gv.tm_minors || {};
  // only the markers still on the table (minors.marker_problem): not a minor resolved this turn (21.4), one
  // whose player declared war on it (9.4), Naples once dissolved (21.7), nor the Muslim's on Genoa after 22.1
  const playersOn = (m) => mins[m]?.resolved || (m === 'naples' && gv.naples_dissolved) ? []
    : ['muslim', 'portugal', 'spain', 'france'].filter(p => !(mins[m]?.banned || []).includes(p) && !(m === 'genoa' && p === 'muslim' && gv.nasrids_surrender));
  const opts = ['papacy', 'navarre', 'genoa', 'venice', 'florence', 'naples'].filter(m => playersOn(m).length);
  const lvl = (m, p) => { const v = mins[m]?.infl?.[p]; return Number.isInteger(v) ? v : null; };
  box.innerHTML = `
    <div class="overlay-header"><h3>Move an influence marker</h3></div>
    <p class="text-sm" style="margin:.4rem 0 .8rem">Your event is not executed. You may move <strong>any player's</strong>
      influence marker on a Minor Power one space up or down (10). CASTLE moves it on the Diplomatic Influence Table.</p>
    <div class="flex gap" style="flex-wrap:wrap;align-items:center">
      <label class="text-sm">Minor <select id="mp-minor">${opts.map(o => `<option value="${o}">${o[0].toUpperCase() + o.slice(1)}</option>`).join('')}</select></label>
      <label class="text-sm">Marker of <select id="mp-player"></select></label>
      <span class="text-xs text-muted" id="mp-now"></span>
    </div>
    <div class="flex gap" style="justify-content:flex-end;margin-top:.6rem;flex-wrap:wrap">
      <button class="btn-ghost" id="mp-skip">Move nothing</button>
      <button class="btn-secondary" data-d="-1">One down</button>
      <button class="btn-primary" data-d="1">One up</button>
      <button class="btn-ghost" id="mp-cancel">Cancel</button>
    </div>
    <p class="error-msg" id="mp-error" style="margin-top:.4rem"></p>`;
  overlay.appendChild(box);
  document.body.appendChild(overlay);
  const close = () => overlay.remove();
  const now = () => { const v = lvl(qs('#mp-minor', box).value, qs('#mp-player', box).value);
    qs('#mp-now', box).textContent = v == null ? '(at its starting level)' : `now at ${v}`; };
  const fill = () => { const sel = qs('#mp-player', box), was = sel.value;
    sel.innerHTML = playersOn(qs('#mp-minor', box).value).map(p => `<option value="${p}"${p === was ? ' selected' : ''}>${_facLabel(p)}</option>`).join('');
    now(); };
  if (!opts.length) box.querySelectorAll('[data-d]').forEach(b => { b.disabled = true; });
  qs('#mp-minor', box).addEventListener('change', fill); qs('#mp-player', box).addEventListener('change', now); fill();
  qs('#mp-cancel', box).addEventListener('click', close);
  const send = async (body) => {
    try { await CastleAPI.tmPickMinorPower(game.id, body); close(); await loadGameDetail(game.id); }
    catch (e) { qs('#mp-error', box).textContent = e.message; }
  };
  qs('#mp-skip', box).addEventListener('click', () => send({ skip: true }));
  box.querySelectorAll('[data-d]').forEach(b => b.addEventListener('click', () =>
    send({ minor_power: qs('#mp-minor', box).value, player: qs('#mp-player', box).value, delta: +b.dataset.d })));
  overlay.addEventListener('click', (e) => { if (e.target === overlay) close(); });
}

// ── New game form ─────────────────────────────────────────────────────────────
const VQ_FACTIONS = [
  { id: 'ottoman',    label: 'Ottoman' },
  { id: 'spain',      label: 'Spain' },
  { id: 'england',    label: 'England' },
  { id: 'france',     label: 'France' },
  { id: 'hre',        label: 'Holy Roman Empire', short: 'HRE' },
  { id: 'protestant', label: 'Protestant' },
  { id: 'moderator',  label: 'Moderator' },
];

const TM_FACTIONS = [
  { id: 'muslim',    label: 'Muslim' },
  { id: 'portugal',  label: 'Portugal' },
  { id: 'spain',     label: 'Spain' },
  { id: 'france',    label: 'France' },
  { id: 'moderator', label: 'Moderator' },
];

const IE_FACTIONS = [
  { id: 'germany',   label: 'Germany' },
  { id: 'uk',        label: 'United Kingdom', short: 'UK' },
  { id: 'france',    label: 'France' },
  { id: 'austria',   label: 'Austria-Hungary', short: 'AH' },
  { id: 'russia',    label: 'Russia' },
  { id: 'ottoman',   label: 'Ottoman' },
  { id: 'moderator', label: 'Moderator' },
];

// PIP — Primus Inter Pares (1053-1099, alpha). HRE reuses the 'hre' code but is
// repainted red in PIP via a .gtype-pip scoped CSS override (see castle.css).
const PIP_FACTIONS = [
  { id: 'seljuk',    label: 'Seljuks' },
  { id: 'byzantium', label: 'Byzantium' },
  { id: 'hre',       label: 'Holy Roman Empire', short: 'HRE' },
  { id: 'normandy',  label: 'Normandy' },
  { id: 'papacy',    label: 'Papacy' },
  { id: 'moderator', label: 'Moderator' },
];

// CoS — Castles of Sand (1110 scenario, beta): the six powers with a board, in
// the scenario's opening turn order (backend games/cos/setup.py). Byzantium and
// the Seljuks reuse PIP's codes, repainted under .gtype-cos (castle.css).
const COS_FACTIONS = [
  { id: 'jerusalem', label: 'Jerusalem' },
  { id: 'antioch',   label: 'Antioch' },
  { id: 'artoquids', label: 'Artoquids' },
  { id: 'fatimids',  label: 'Fatimids' },
  { id: 'byzantium', label: 'Byzantium' },
  { id: 'seljuk',    label: 'Seljuks of Rum', short: 'Seljuks' },
  { id: 'moderator', label: 'Moderator' },
];

// Per-game starting hand sizes (UI prefill only; the backend is authoritative).
const FACTION_DEFAULTS_BY_GAME = {
  vq: { ottoman: 4, spain: 6, england: 4, france: 4, hre: 4, protestant: 4, moderator: 0 },
  tm: { muslim: 4, portugal: 5, spain: 6, france: 4, moderator: 0 },
  ie: { germany: 3, uk: 3, france: 3, austria: 3, russia: 3, ottoman: 4, moderator: 0 },
  // PIP alpha placeholders (TODO: real values pending from designer).
  pip: { seljuk: 4, byzantium: 4, hre: 4, normandy: 4, papacy: 4, moderator: 0 },
  // CoS: the New Year draw, 3 Main Event + 3 Response cards
  cos: { jerusalem: 6, antioch: 6, artoquids: 6, fatimids: 6, byzantium: 6, seljuk: 6, moderator: 0 },
};

function _factionsFor(gameType) {
  if (gameType === 'tm') return TM_FACTIONS;
  if (gameType === 'ie') return IE_FACTIONS;
  if (gameType === 'pip') return PIP_FACTIONS;
  if (gameType === 'cos') return COS_FACTIONS;
  return VQ_FACTIONS;
}

function _handDefaultFor(gameType, factionId) {
  return (FACTION_DEFAULTS_BY_GAME[gameType] || FACTION_DEFAULTS_BY_GAME.vq)[factionId] || 0;
}

function initNewGameForm() {
  const form = qs('#new-game-form');
  const nameEl = qs('#game-name');
  nameEl.value = '';
  const typeEl = qs('#game-type');
  const slotsEl = qs('#faction-slots');

  const renderSlots = () => {
    const gameType = typeEl.value;
    const factions = _factionsFor(gameType);
    // game-type class so faction colours repaint correctly (e.g. PIP's HRE = red).
    slotsEl.className = `faction-slots gtype-${gameType}`;
    slotsEl.innerHTML = '';
    for (const f of factions) {
      const prefill = f.id !== 'moderator' && currentUser ? currentUser.display_name : '';
      const prefillId = f.id !== 'moderator' && currentUser ? currentUser.id : '';
      const row = el('div', 'faction-slot');
      const shortLabel = f.short || f.label.split(' ')[0];
      row.innerHTML = `
        <span class="faction-label faction-${f.id}">${esc(shortLabel)}</span>
        <div class="user-search-wrap" style="position:relative">
          <input type="text" class="faction-name-input" data-faction="${f.id}" placeholder="${esc(f.label)}${f.id === 'moderator' ? ' (optional)' : ''}…" autocomplete="off" value="${esc(prefill)}" />
          <div class="user-search-result hidden faction-results" data-faction="${f.id}"></div>
        </div>
        <input type="hidden" class="faction-user-id" data-faction="${f.id}" value="${esc(String(prefillId))}" />`;
      slotsEl.appendChild(row);
    }
    _wireFactionSlotSearch(slotsEl);
  };

  typeEl.removeEventListener('change', renderSlots);
  typeEl.addEventListener('change', renderSlots);
  renderSlots();
}

function _wireFactionSlotSearch(slotsEl) {

  // Search autocomplete for each faction slot
  slotsEl.querySelectorAll('.faction-name-input').forEach(input => {
    const faction = input.dataset.faction;
    const resultEl = slotsEl.querySelector(`.faction-results[data-faction="${faction}"]`);
    const hiddenEl = slotsEl.querySelector(`.faction-user-id[data-faction="${faction}"]`);
    let timer;
    input.addEventListener('input', () => {
      hiddenEl.value = '';
      clearTimeout(timer);
      timer = setTimeout(async () => {
        const q = input.value.trim();
        if (!q) { resultEl.classList.add('hidden'); return; }
        let users = [], searchErr = '';
        try { users = await CastleAPI.searchUsers(q); } catch (e) { searchErr = e.message; }
        resultEl.innerHTML = searchErr
          ? `<div class="user-search-item text-muted">${esc(searchErr)}</div>`
          : users.map(u =>
              `<div class="user-search-item" data-id="${u.id}" data-name="${esc(u.display_name)}">${esc(u.display_name)}</div>`
            ).join('') || '<div class="user-search-item text-muted">No results</div>';
        resultEl.classList.remove('hidden');
        resultEl.querySelectorAll('[data-id]').forEach(item => {
          item.addEventListener('click', () => {
            input.value = item.dataset.name;
            hiddenEl.value = item.dataset.id;
            resultEl.classList.add('hidden');
          });
        });
      }, 250);
    });
    // Close on outside click
    document.addEventListener('click', (e) => {
      if (!input.contains(e.target) && !resultEl.contains(e.target)) {
        resultEl.classList.add('hidden');
      }
    }, { once: false });
  });
}

qs('#new-game-form').addEventListener('submit', async (e) => {
  e.preventDefault();
  clearErr('new-game-error');

  // Guard against double-clicks on the Create button — the request is not
  // instant (network + backend deck seeding), and users were spamming the
  // button and ending up with 2–3 identical games.
  const submitBtn = qs('#new-game-form button[type="submit"]');
  if (submitBtn?.dataset.busy === '1') return;
  if (submitBtn) {
    submitBtn.dataset.busy = '1';
    submitBtn.disabled = true;
    submitBtn.dataset.originalText = submitBtn.textContent;
    submitBtn.textContent = 'Creating…';
  }

  const gameType = qs('#game-type').value;
  const factionList = _factionsFor(gameType);
  const players = [];
  for (const f of factionList) {
    const userId = parseInt(qs(`.faction-user-id[data-faction="${f.id}"]`).value);
    if (!userId) {
      if (f.id !== 'moderator') {
        showErr('new-game-error', `Select a player for ${f.label}`);
        _resetCreateBtn(submitBtn);
        return;
      }
      continue; // moderator is optional
    }
    players.push({
      faction: f.id,
      user_id: userId,
      cards_next_turn: _handDefaultFor(gameType, f.id),
    });
  }

  if (players.length < 2) {
    showErr('new-game-error', 'At least 2 players required');
    _resetCreateBtn(submitBtn);
    return;
  }

  try {
    const game = await CastleAPI.createGame({
      game_type_code: qs('#game-type').value,
      name: qs('#game-name').value.trim(),
      max_turns: 7,
      players,
    });
    currentGameId = game.id;
    activeFaction = null;
    qs('#new-game-form').reset();
    // Leave the button disabled — we're navigating away and the form is
    // reset. If navigation fails for some reason the reset above still
    // ran, so this branch never risks a re-submit of the same players.
    navigateTo('game');
  } catch (err) {
    showErr('new-game-error', err.message);
    _resetCreateBtn(submitBtn);
  }
});

function _resetCreateBtn(btn) {
  if (!btn) return;
  btn.dataset.busy = '';
  btn.disabled = false;
  if (btn.dataset.originalText) btn.textContent = btn.dataset.originalText;
}

qs('#cancel-new-game').addEventListener('click', () => navigateTo('games'));

// ── Admin ─────────────────────────────────────────────────────────────────────
// ── Problems (castle/client_events.py): the admin's list, and a game's ───────
const _PROBLEM_KIND = { js_error: 'Script error', write_failed: 'Failed save', load_failed: 'Failed load',
  stale_client: 'Out-of-date tab', map_guard: 'Map save refused', rule_warning: 'Outside the rules', slow_decision: 'Slow decision' };
function _problemsTable(rows, withGame) {
  if (!rows.length) return '<p class="text-muted text-sm">Nothing went wrong. 🎉</p>';
  const fmt = (d) => d ? new Date(d).toLocaleString([], { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' }) : '—';
  return `<table><thead><tr><th>Last</th><th>What</th>${withGame ? '<th>Game</th>' : ''}<th>Who</th><th>×</th><th>Message</th></tr></thead><tbody>
    ${rows.map(r => `<tr>
      <td style="white-space:nowrap">${esc(fmt(r.last_at))}</td>
      <td style="white-space:nowrap">${esc(_PROBLEM_KIND[r.kind] || r.kind)}</td>
      ${withGame ? `<td>${r.game_id ? `<a href="/castle/games/${r.game_id}">${esc(r.game_name || ('#' + r.game_id))}</a> <span class="text-muted text-xs">${esc((r.game_type || '').toUpperCase())}</span>` : '—'}</td>` : ''}
      <td>${esc(r.user || '—')}${r.factions && r.factions.length ? ` <span class="text-muted text-xs">${esc(r.factions.join(', ').toUpperCase())}</span>` : ''}${r.client_version ? ` <span class="text-muted text-xs">v${esc(r.client_version)}</span>` : ''}</td>
      <td>${r.count}</td>
      <td><span title="${esc(JSON.stringify(r.detail || {}))}">${esc(r.message)}</span></td>
    </tr>`).join('')}</tbody></table>`;
}
async function loadProblemsList() {
  const list = qs('#problems-list'); if (!list) return;
  const sel = qs('#problems-kind'), btn = qs('#problems-reload');
  if (sel && !sel._wired) { sel._wired = true; sel.addEventListener('change', loadProblemsList); btn?.addEventListener('click', loadProblemsList); }
  list.innerHTML = '<p class="text-muted text-sm">Loading…</p>';
  try { list.innerHTML = _problemsTable(await CastleAPI.listClientEvents(null, sel?.value || null), true); }
  catch (e) { list.innerHTML = `<p class="error-msg">${esc(e.message)}</p>`; }
}
async function openGameProblemsModal() {
  let rows = [];
  try { rows = await CastleAPI.listClientEvents(currentGameId); } catch (e) { alert(e.message); return; }
  const overlay = el('div', 'overlay');
  const box = el('div', 'overlay-box'); box.style.maxWidth = '900px'; box.style.maxHeight = '85vh'; box.style.overflowY = 'auto';
  box.innerHTML = `<div class="overlay-header"><h3>Problems in this game (${rows.length})</h3><button class="btn-ghost btn-sm" id="problems-close">✕</button></div>${_problemsTable(rows, false)}`;
  overlay.appendChild(box); document.body.appendChild(overlay);
  const close = () => overlay.remove();
  qs('#problems-close', box).addEventListener('click', close);
  overlay.addEventListener('click', e => { if (e.target === overlay) close(); });
}

async function loadDeletedGamesList() {
  const list = qs('#deleted-games-list');
  list.innerHTML = '<p class="text-muted text-sm">Loading…</p>';
  try {
    const games = await CastleAPI.listDeletedGames(30);
    if (!games.length) {
      list.innerHTML = '<p class="text-muted text-sm">No games deleted in the last 30 days.</p>';
      return;
    }
    const fmt = (d) => d ? new Date(d).toLocaleString([], { month:'short', day:'numeric', year:'numeric', hour:'2-digit', minute:'2-digit' }) : '—';
    list.innerHTML = `
      <table>
        <thead><tr>
          <th>Game</th><th>Players (VP)</th><th>Turn</th><th>Last activity</th><th>Deleted</th><th></th>
        </tr></thead>
        <tbody></tbody>
      </table>`;
    const tbody = qs('tbody', list);
    for (const g of games) {
      const playersStr = g.players
        .filter(p => p.faction !== 'moderator')
        .map(p => `${(p.faction || '—').toUpperCase()} ${p.current_vp ?? 0}vp · ${esc(p.user_display_name || '')}`)
        .join(' · ');
      const tr = document.createElement('tr');
      tr.innerHTML = `
        <td><strong>${esc(g.name)}</strong> <span class="text-muted text-xs">[${esc(g.game_type_code?.toUpperCase() || '')}]</span></td>
        <td class="text-muted text-sm">${playersStr || '—'}</td>
        <td>T${g.current_turn}</td>
        <td class="text-muted text-sm">${fmt(g.last_activity_at)}</td>
        <td class="text-muted text-sm">${fmt(g.deleted_at)}</td>
        <td><button class="btn-secondary btn-sm" data-id="${g.id}">Restore</button></td>`;
      tbody.appendChild(tr);
    }
    tbody.querySelectorAll('button[data-id]').forEach(btn => {
      btn.addEventListener('click', async () => {
        if (!confirm('Restore this game?')) return;
        btn.disabled = true;
        try {
          await CastleAPI.restoreDeletedGame(+btn.dataset.id);
          await loadDeletedGamesList();
        } catch (err) { alert(err.message); btn.disabled = false; }
      });
    });
  } catch (err) {
    list.innerHTML = `<p class="error-msg">${esc(err.message)}</p>`;
  }
}

qs('#import-cards-form').addEventListener('submit', async (e) => {
  e.preventDefault();
  clearErr('import-error');
  qs('#import-result').textContent = '';
  const file = qs('#import-file').files[0];
  if (!file) { showErr('import-error', 'Select a CSV file first'); return; }
  try {
    const res = await CastleAPI.importCards(qs('#import-game-type').value, file);
    qs('#import-result').innerHTML =
      `✓ Added: <strong>${res.added}</strong> · Updated: <strong>${res.updated}</strong>` +
      (res.errors.length ? `<br><span style="color:var(--accent)">Errors:<br>${res.errors.map(esc).join('<br>')}</span>` : '');
    qs('#import-file').value = '';
  } catch (err) { showErr('import-error', err.message); }
});

qs('#del-card-btn')?.addEventListener('click', async () => {
  clearErr('del-card-error');
  qs('#del-card-result').textContent = '';
  const gt = qs('#del-card-game-type').value;
  const id = qs('#del-card-id').value.trim();
  if (!id) { showErr('del-card-error', 'Enter a card code'); return; }
  if (!confirm(`Delete card ${id} (${gt.toUpperCase()})? This cannot be undone.`)) return;
  const done = (res) => {
    qs('#del-card-result').innerHTML = `✓ Deleted <strong>${esc(res.deleted)}</strong>${res.name ? ' — ' + esc(res.name) : ''}`
      + (res.removed_from_games ? ` (and its ${res.removed_from_games} copy(ies) in games)` : '');
    qs('#del-card-id').value = '';
  };
  qs('#del-card-force')?.remove();
  try {
    done(await CastleAPI.deleteCard(gt, id));
  } catch (err) {
    showErr('del-card-error', err.message);
    if (err.status !== 409) return;
    // Still in some games: a button (not a dialog, which a browser may be
    // set to suppress) deletes it anyway, taking its copies out of them.
    const force = el('button', 'btn-secondary'); force.id = 'del-card-force';
    force.textContent = `Delete ${id} anyway (take it out of those games)`;
    force.style.cssText = 'margin-top:.5rem;background:var(--accent,#9b2c1f);color:#fff;border-color:transparent';
    qs('#del-card-error').after(force);
    force.addEventListener('click', async () => {
      force.disabled = true;
      try { done(await CastleAPI.deleteCard(gt, id, true)); clearErr('del-card-error'); force.remove(); }
      catch (e2) { showErr('del-card-error', e2.message); force.disabled = false; }
    });
  }
});

// PIP-leak cleanup (admin): dry run reports counts + a sample, then Apply.
async function _pipLeakRun(apply) {
  const out = qs('#pip-leak-result'); if (!out) return;
  out.textContent = apply ? 'Cleaning…' : 'Scanning…';
  try {
    const r = await CastleAPI.pipLeakCleanup(apply);
    const sample = (r.sample || []).map(s => `<li>#${s.game_id} (${esc(s.game)}): ${esc(s.text)}</li>`).join('');
    out.innerHTML = `${r.applied ? '✓ <strong>Cleaned</strong>' : 'Preview (nothing deleted yet)'} — `
      + `${r.games_touched} game(s), <strong>${r.messages_matched}</strong> junk message(s), `
      + `<strong>${r.junk_vars_removed}</strong> junk var(s).`
      + (sample ? `<ul style="margin:.4rem 0 0 1.1rem">${sample}</ul>` : '');
    qs('#pip-leak-apply').hidden = !(!apply && (r.messages_matched || r.junk_vars_removed));
  } catch (err) { out.textContent = err.message; }
}
qs('#pip-leak-dry')?.addEventListener('click', () => _pipLeakRun(false));
qs('#pip-leak-apply')?.addEventListener('click', () => {
  if (confirm('Delete the previewed junk messages/vars from non-PIP games? This cannot be undone.')) _pipLeakRun(true);
});

// ── App helpers ───────────────────────────────────────────────────────────────
function showApp() {
  qs('#screen-auth').hidden = true;
  qs('#app-shell').hidden   = false;
  qs('#user-display').textContent = currentUser.display_name;
  const _av = qs('#user-avatar');
  if (_av) _av.textContent = (currentUser.display_name || '?').split(/\s+/).map(w => w[0]).slice(0, 2).join('').toUpperCase();
  if (currentUser.role === 'admin') qs('#nav-admin').hidden = false;
  // the colour scheme lives on the account, shared with the hub
  if (window.HISTheme) HISTheme.sync(currentUser.theme_pref);
  if (window.I18N) I18N.account(currentUser.id, currentUser.lang_pref, CastleAPI.setLang);    // and the language (i18n.js)
  const pick = qs('#castle-theme');
  if (pick && window.HISTheme) {
    pick.value = HISTheme.get();
    pick.closest('.theme-pick')?.setAttribute('data-pref', pick.value);
    if (!pick.dataset.wired) {
      pick.dataset.wired = '1';
      pick.addEventListener('change', async () => {
        HISTheme.set(pick.value);
        pick.closest('.theme-pick')?.setAttribute('data-pref', pick.value);
        try { await CastleAPI.setTheme(pick.value); currentUser.theme_pref = pick.value; }
        catch (err) { console.warn('theme not saved to account:', err.message); }
      });
    }
  }
}
function showScreen(id) {
  qs('#screen-auth').hidden = (id !== 'auth');
  qs('#app-shell').hidden   = (id === 'auth');
}

// ── Utilities ─────────────────────────────────────────────────────────────────
function showErr(id, msg) {
  const el = typeof id === 'string' ? qs(`#${id}`) : id;
  if (el) el.textContent = msg;
}
function clearErr(id) {
  const el = qs(`#${id}`);
  if (el) el.textContent = '';
}
function timeAgo(isoStr) {
  if (!isoStr) return '—';
  const secs = Math.floor((Date.now() - new Date(isoStr)) / 1000);
  if (secs < 60)   return `${secs}s ago`;
  const mins = Math.floor(secs / 60);
  if (mins < 60)   return `${mins}min ago`;
  const hrs = Math.floor(mins / 60);
  if (hrs < 24)    return `${hrs}h ago`;
  const days = Math.floor(hrs / 24);
  return `${days}d ago`;
}
function qs(sel, ctx = document) { return ctx.querySelector(sel); }
function el(tag, cls) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  // Overlays are appended to <body>, outside #screen-game, so per-game-type
  // faction-colour overrides (e.g. PIP repaints the shared HRE code red) don't
  // cascade in. Tag every overlay with the current game type so they do.
  if (cls && /\boverlay\b/.test(cls) && currentGame && currentGame.game_type_code) {
    e.classList.add(`gtype-${currentGame.game_type_code}`);
  }
  return e;
}
function esc(str) {
  return String(str ?? '')
    .replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');
}
function renderDeckState(states) {
  // update deck state in info panel if visible
  const sec = qs('#info-section');
  if (!sec || !currentGame) return;
  renderInfoPanel(currentGame, states);
}


// ─────────────────────────────────────────────────────────────────────────────
// Diplomacy phase
// ─────────────────────────────────────────────────────────────────────────────

const _DIPLO_ORDER_BY_GAME = {
  vq: ['ottoman', 'spain', 'england', 'france', 'hre', 'protestant'],
  tm: ['muslim', 'portugal', 'spain', 'france'],
  ie: ['germany', 'uk', 'france', 'austria', 'russia', 'ottoman'],
  pip: ['seljuk', 'byzantium', 'hre', 'normandy', 'papacy'],
};

// IE admin limit: the UK may pass holding 2 cards; everyone else 1.
function _ieAdminLimit(faction) { return faction === 'uk' ? 2 : 1; }
function _diploOrderFor(game) {
  return (game && _DIPLO_ORDER_BY_GAME[game.game_type_code])
    || _DIPLO_ORDER_BY_GAME.vq;
}
// Legacy default used by code paths that don't yet pass game.
const _DIPLO_ORDER = _DIPLO_ORDER_BY_GAME.vq;

function _facLabel(f) {
  return `<span class="faction-${esc(f)}" style="font-weight:700">${esc((f || '?').toUpperCase())}</span>`;
}

async function renderDiplomacyPanel(game) {
  const section = qs('#diplomacy-section');
  if (!section || !game) { return; }

  if (!['setup', 'active'].includes(game.status)) {
    section.hidden = true;
    section.innerHTML = '';
    return;
  }

  // PIP Turn 1 has ONLY the scripted limited diplomacy — never the general
  // proposer flow, not even after the opening finishes. While a limited round is
  // live we render its interactive panel; the completed round(s) show above it
  // (and after the opening, on their own) as a read-only recap so the agreements
  // stay visible. Turn 2+ falls through to the normal general diplomacy below.
  if (game.game_type_code === 'pip' && game.current_turn === 1) {
    const _t1 = (game.game_variables && game.game_variables.pip_turn1) || null;
    const step = _t1 && _t1.step;
    // Accepted agreements → right-side summary box (like general diplomacy).
    if (_t1) _pipT1DiploSummaryInInfoPanel(_t1);
    // The left panel only hosts the LIVE round's interactive announce/answer UI.
    if (step === 'ltd_diplo_1' || step === 'ltd_diplo_2') {
      section.hidden = false;
      section.innerHTML = `<div class="card diplo-card">${_pipT1DiploPanel(game, _t1)}</div>`;
      _pipWireT1Diplo(game, _t1, section);
    } else {
      section.hidden = true; section.innerHTML = '';
    }
    return;
  }

  let phase;
  try {
    phase = await CastleAPI.getDiplomacy(game.id);
  } catch (e) {
    section.hidden = true;
    section.innerHTML = '';
    return;
  }
  if (!phase) { section.hidden = true; section.innerHTML = ''; return; }

  // Some games skip diplomacy on certain turns (e.g. TM Turn 1).
  if (phase.status === 'skipped') {
    section.hidden = true;
    section.innerHTML = '';
    return;
  }

  const meFac = activeFaction || null;
  // Only the game's actual moderator gets moderator diplomacy controls — an
  // admin merely observing must not be able to add/edit proposals.
  const isMod = meFac === 'moderator';
  const currentFac = phase.current_proposer_faction;
  const isMyTurn = !!currentFac && currentFac === meFac;
  const phaseActive = phase.status === 'active';

  // ── If phase has finished: show only accepted, very compact, in info-section
  if (!phaseActive) {
    section.hidden = true;
    section.innerHTML = '';
    _renderDiplomacySummaryInInfoPanel(game, phase, isMod);
    return;
  }

  // ── Active phase: compact lines in #diplomacy-section ────────────────────
  section.hidden = false;

  const lines = phase.proposals.map(p => _diplomacyLine(p, meFac, currentFac, phaseActive, isMod)).join('');
  const noneYet = phase.proposals.length === 0
    ? '<div class="diplo-line text-muted">No proposals yet.</div>'
    : '';

  // ── Action area ──────────────────────────────────────────────────────────
  let actionArea = '';
  if (isMyTurn) {
    const pendingForMe = phase.proposals.filter(p => p.status === 'pending' && p.to_faction === currentFac);
    if (pendingForMe.length > 0) {
      actionArea = `<div class="diplo-banner">Respond to your <strong>${pendingForMe.length}</strong> pending proposal(s) before you can propose or end the round.</div>`;
    } else {
      const diploOrder = _diploOrderFor(game);
      const myIdx = diploOrder.indexOf(currentFac);
      // TM allows announcing a "deal with yourself" (auto-accepted), so the
      // current proposer is included as an extra target and the last
      // faction in order keeps the compose / Done buttons.
      const isTM = game.game_type_code === 'tm';
      const futureTargets = diploOrder.slice(myIdx + 1);
      const targets = isTM ? [currentFac, ...futureTargets] : futureTargets;
      if (targets.length > 0) {
        const opts = targets.map(f =>
          `<option value="${esc(f)}">${esc(f.toUpperCase())}${isTM && f === currentFac ? ' (announce with self)' : ''}</option>`
        ).join('');
        actionArea = `
          <div class="diplo-compose">
            <div class="diplo-compose-row">
              <select id="diplo-target" title="Target faction">${opts}</select>
              <input id="diplo-text" type="text" maxlength="500" placeholder="${game.game_type_code === 'ie' ? 'Note (optional)…' : 'Write your proposal…'}" style="flex:1;min-width:120px"/>
              <button class="btn-primary btn-sm" data-diplo-action="send">Send</button>
            </div>
            ${game.game_type_code === 'ie' ? `<div class="diplo-compose-row diplo-ie-cards" style="margin-top:.4rem;flex-wrap:wrap;gap:.4rem;align-items:center">
              <span class="text-sm">🎴 I give <input id="diplo-ie-give" type="number" min="0" max="20" value="0" style="width:3.5rem"> card(s)</span>
              <span class="text-sm">· I receive <input id="diplo-ie-take" type="number" min="0" max="20" value="0" style="width:3.5rem"> card(s)</span>
              <span class="text-muted text-xs" style="flex-basis:100%">11.1: once the other player confirms, the draw is binding; CASTLE makes every confirmed draw at random when the Diplomacy phase ends, in the order announced. Home cards and National Goals never. The text above is an optional note.</span>
            </div>` : ''}
            ${isTM ? `<details class="diplo-terms" style="margin-top:.4rem"><summary class="text-sm">Binding agreements (9.1): CASTLE carries them out when the deal is confirmed</summary>
              <div id="diplo-terms-box" class="text-sm" style="margin-top:.3rem"></div></details>` : ''}
            <div class="diplo-compose-row diplo-end-round-row" style="margin-top:.6rem">
              <button
                class="btn-primary diplo-end-round-btn"
                data-diplo-action="end-round"
                title="Click when you have no more proposals to send — this passes the turn to the next faction"
              >🏁 I'm DONE — pass the turn to the next faction ▶</button>
              <span class="diplo-end-round-hint">⚠️ Don't forget! The phase only advances when you press this.</span>
            </div>
          </div>`;
      } else {
        // Last faction in order (Protestant in VQ): cannot propose, cannot
        // end round. The phase auto-completes when they respond to all
        // pending; if none, the phase ended automatically when the previous
        // faction finished. (TM never hits this branch — see above.)
        actionArea = `
          <div class="diplo-banner text-muted">You are last in impulse order — respond to your pending proposals and the diplomacy phase will end automatically.</div>`;
      }
    }
  } else if (currentFac) {
    actionArea = `<div class="diplo-banner text-muted">Waiting for ${_facLabel(currentFac)} to finish their round…</div>`;
  }

  // ── TM, and IE with the sequence of play (games/ie/negotiation.py, design section 11):
  //    the negotiation first; the announcements wait for every player but one to say
  //    Ready (games/tm/negotiation.py; the owner, 21 Dec 2026) ──────────
  let negBlock = '', negOpen = false;
  if (game.game_type_code === 'tm' || (game.game_type_code === 'ie' && (game.game_variables || {}).ie_seq)) {
    let n = null;
    try { n = await CastleAPI.tmNegotiation(game.id); } catch (_) { n = null; }
    if (n && n.available === false) n = null;
    if (n && n.enabled && !n.over) {
      const mine = (n.order || []).includes(meFac) ? meFac : null;
      const iAmReady = mine && n.ready.includes(mine);
      const chips = (n.order || []).map(f => `<span class="neg-chip ${n.ready.includes(f) ? 'neg-ready' : ''}">${n.ready.includes(f) ? '✓' : '…'} ${_facLabel(f)}</span>`).join(' ');
      negBlock = `<div class="diplo-banner neg-box">
          <div><strong>🗣 Negotiation.</strong> Negotiate freely (chat, call). Each player says <strong>Ready</strong> when done. ${game.game_type_code === 'ie' ? 'The announcements of card draws, in turn order (11.1), begin' : 'The announcements of deals, in impulse order, begin'} once every player but one is Ready (<span data-neg-count>${n.ready.length} of ${n.needed}</span>).</div>
          <div style="margin-top:.35rem">${chips}</div>
          <div style="margin-top:.45rem;display:flex;gap:.4rem;flex-wrap:wrap">
            ${mine ? `<button class="${iAmReady ? 'btn-ghost' : 'btn-primary'} btn-sm" data-neg-ready="${iAmReady ? '0' : '1'}">${iAmReady ? 'Not ready after all' : '✋ Ready: I have finished negotiating'}</button>` : ''}
            ${isMod ? '<button class="btn-ghost btn-sm" data-neg-end>[MOD] End the negotiation now</button>' : ''}
          </div></div>`;
      actionArea = '';               // nobody announces yet
      negOpen = true;
    }
    if (n && isMod) {
      negBlock += `<div class="text-xs text-muted" style="margin-top:.3rem">[MOD] Ready before the announcements: <strong>${n.enabled ? 'on' : 'off'}</strong>
        <button class="btn-ghost btn-xs" data-neg-gate="${n.enabled ? '0' : '1'}">${n.enabled ? 'Switch off' : 'Switch on'}</button></div>`;
    }
  }

  // ── Moderator: add agreement ────────────────────────────────────────────
  let modAdd = '';
  if (isMod) {
    const opts = _diploOrderFor(game).map(f => `<option value="${esc(f)}">${esc(f.toUpperCase())}</option>`).join('');
    modAdd = `
      <details class="diplo-mod-add">
        <summary class="btn-ghost btn-sm">[MOD] Add agreement</summary>
        <div class="diplo-compose" style="margin-top:.4rem">
          <div class="diplo-compose-row">
            <label class="text-sm">From:</label><select id="diplo-mod-from">${opts}</select>
            <label class="text-sm">To:</label><select id="diplo-mod-to">${opts}</select>
            <input id="diplo-mod-text" type="text" maxlength="500" placeholder="Agreed text…" style="flex:1;min-width:200px"/>
            <button class="btn-primary btn-sm" data-diplo-action="mod-add">Add as accepted</button>
          </div>
        </div>
      </details>`;
  }

  section.innerHTML = `
    <div class="card diplo-card">
      <div class="diplo-title">🤝 <strong>Diplomacy — Turn ${phase.turn_number}</strong> · ${negOpen ? 'Negotiation: the announcements begin when the players are Ready' : `Current proposer: ${_facLabel(currentFac)}`}</div>
      <div class="diplo-lines">${lines}${noneYet}</div>
      ${negBlock}
      ${actionArea}
      ${modAdd}
    </div>
  `;
  const negGo = async (fn) => { try { await fn(); } catch (err) { alert(err.message); } await loadGameDetail(game.id); };
  section.querySelector('[data-neg-ready]')?.addEventListener('click', e =>
    negGo(() => CastleAPI.tmNegotiationReady(game.id, meFac, e.currentTarget.dataset.negReady === '1')));
  section.querySelector('[data-neg-end]')?.addEventListener('click', () => {
    if (confirm('End the negotiation now? The announcements begin, in impulse order.')) negGo(() => CastleAPI.tmNegotiationModerate(game.id, { end: true }));
  });
  section.querySelector('[data-neg-gate]')?.addEventListener('click', e =>
    negGo(() => CastleAPI.tmNegotiationModerate(game.id, { on: e.currentTarget.dataset.negGate === '1' })));

  section.querySelectorAll('[data-diplo-action]').forEach(btn => {
    btn.addEventListener('click', (ev) => _handleDiplomacyAction(ev.currentTarget, game));
  });
  const termsBox = section.querySelector('#diplo-terms-box');
  if (termsBox) {
    const load = () => _tmTermsBuilder(game, termsBox, currentFac, qs('#diplo-target')?.value);
    section.querySelector('.diplo-terms').addEventListener('toggle', e => { if (e.target.open) load(); });
    qs('#diplo-target')?.addEventListener('change', () => { _diploTerms = []; if (section.querySelector('.diplo-terms').open) load(); });
  }
}

// TM 9.1/9.2: the binding terms of a deal, built from what the server offers
// (games/tm/deals.py) and checked again there when sent and when confirmed.
let _diploTerms = [];
async function _tmTermsBuilder(game, box, me, to) {
  if (!to || !me) return;
  let o;
  try { o = await CastleAPI.tmDealOptions(game.id, to); } catch (e) { box.innerHTML = `<span class="text-muted">${esc(e.message || 'Not available')}</span>`; return; }
  const nm = p => (o.names || {})[p] || p;
  // 20.4: the first peace between Portugal and Spain is the Peace of Alcaçovas, with all its effects
  const alc = (a, b) => o.alcacovas && [a, b].sort().join() === 'portugal,spain';
  const pairOpts = list => list.map(([a, b]) => `<option value="${esc(a)}|${esc(b)}">${esc(nm(a))} and ${esc(nm(b))}${alc(a, b) ? ': the Peace of Alcaçovas (20.4)' : ''}</option>`).join('');
  const homeOf = t => (((o.captives.find(c => c.id === t.id) || {}).spaces || []).find(x => x.id === t.space) || {}).name;
  const descr = t => t.kind === 'leader' && homeOf(t) ? `${(o.captives.find(c => c.id === t.id) || {}).name || t.id} returned to ${homeOf(t)}` : t.kind === 'peace' ? (alc(t.a, t.b) ? 'the Peace of Alcaçovas between Portugal and Spain (20.4)' : `peace: ${nm(t.a)} and ${nm(t.b)}`) : t.kind === 'alliance' ? `alliance: ${nm(t.a)} and ${nm(t.b)}`
    : t.kind === 'leader' ? `${(o.captives.find(c => c.id === t.id) || {}).name || t.id} returned home`
    : t.kind === 'no_roll' ? `no benefit roll for ${(o.captives.find(c => c.id === t.id) || {}).name || t.id}`
    : t.kind === 'influence' ? `${t.n} influence on ${nm(t.minor)}: ${nm(t.from)} to ${nm(t.to)}`
    : t.kind === 'loan' ? `${t.n} squadron${t.n === 1 ? '' : 's'} of ${nm(t.from)} in ${t.name || t.space} lent to ${nm(t.to)}`
    : t.kind === 'space' ? `${t.name || t.id} yielded: ${nm(t.from)} to ${nm(t.to)}`
    : t.kind === 'militia' ? `${Object.values(t.take).reduce((a, b) => a + b, 0)} militia: ${nm(t.from)} (${t.names[0]}) to ${nm(t.to)} (${t.names[1]})`
    : t.kind === 'ship' ? `${(o.ships.find(x => x.ref === t.ref) || {}).label || t.ref} returned`
    : `${t.n} ${t.n === 1 ? t.kind.replace(/s$/, '') : t.kind} at random: ${nm(t.from)} to ${nm(t.to)}`;
  const dirOpts = `<option value="me">from me to ${esc(nm(to))}</option><option value="them">from ${esc(nm(to))} to me</option>`;
  const draw = () => {
    box.innerHTML = `
      <div>${_diploTerms.length ? _diploTerms.map((t, i) => `<div>• ${esc(descr(t))} <button class="btn-ghost btn-xs" data-rm="${i}">✕</button></div>`).join('') : '<span class="text-muted">No binding agreement: only the text above.</span>'}</div>
      <div class="diplo-compose-row" style="margin-top:.3rem;flex-wrap:wrap;gap:.3rem">
        <select class="dt-kind">
          ${(o.peace || []).length ? '<option value="peace">End a war</option>' : ''}
          ${(o.alliance || []).length ? '<option value="alliance">Alliance for this turn (9.2; a war ended first)</option>' : ''}
          ${(o.captives || []).length ? '<option value="leader">Return a captured leader</option><option value="no_roll">No benefit roll for a captive</option>' : ''}
          ${to !== me ? `<option value="cards">Cards at random (1 or 2)</option><option value="resources">Resources at random (1 or 2)</option>
          <option value="influence">Cede influence on a minor</option>` : ''}
          ${(o.fleets || []).length ? '<option value="loan">Lend naval squadrons (9.2; allies, or your own powers)</option>' : ''}
          ${(o.spaces || []).length ? '<option value="space">Yield control of a space (9.1 a to f)</option>' : ''}
          ${Object.values(o.militia || {}).some(l => l.length) ? '<option value="militia">Give militia (up to 3)</option>' : ''}
          ${(o.ships || []).length ? '<option value="ship">Return a captured Nao or squadron</option>' : ''}</select>
        <span class="dt-fields"></span>
        <button class="btn-secondary btn-xs dt-add">Add</button></div>`;
    const kind = box.querySelector('.dt-kind'), fields = box.querySelector('.dt-fields');
    const showFields = () => {
      const k = kind.value;
      fields.innerHTML = k === 'peace' ? `<select class="dt-pair">${pairOpts(o.peace)}</select>`
        : k === 'alliance' ? `<select class="dt-pair">${pairOpts(o.alliance)}</select>`
        : (k === 'leader' || k === 'no_roll') ? `<select class="dt-leader">${o.captives.map(c => `<option value="${esc(c.id)}">${esc(c.name)} (held by ${esc(nm(c.captor))})</option>`).join('')}</select>${k === 'leader' ? ' to <select class="dt-home"></select>' : ''}`
        : k === 'influence' ? `<select class="dt-dir">${dirOpts}</select> <select class="dt-minor">${o.minors.map(m => `<option value="${esc(m)}">${esc(nm(m))}</option>`).join('')}</select> <select class="dt-n"><option>1</option><option>2</option></select>`
        : k === 'loan' ? `<select class="dt-fleet">${o.fleets.map((x, i) => `<option value="${i}">${esc(nm(x.power))}: ${x.n} in ${esc(x.name)}</option>`).join('')}</select> to <select class="dt-recv"></select> <select class="dt-n"></select>`
        : k === 'space' ? `<select class="dt-space">${o.spaces.map((x, i) => `<option value="${i}">${esc(x.name)}: ${esc(nm(x.from))} to ${esc(nm(x.to))}</option>`).join('')}</select>`
        : k === 'militia' ? `<select class="dt-giver">${Object.keys(o.militia).filter(p => o.militia[p].length).map(p => `<option value="${esc(p)}">${esc(nm(p))}</option>`).join('')}</select> from <select class="dt-take"></select> <select class="dt-n"><option>1</option><option>2</option><option>3</option></select> to <select class="dt-recv"></select> in <select class="dt-place"></select>`
        : k === 'ship' ? `<select class="dt-ship">${o.ships.map(x => `<option value="${esc(x.ref)}">${esc(x.label)} (held by ${esc(nm(x.captor))})</option>`).join('')}</select>`
        : `<select class="dt-dir">${dirOpts}</select> <select class="dt-n"><option>1</option><option>2</option></select>`;
      const sideOf = p => Object.keys(o.sides || {}).find(pl => (o.sides[pl] || []).includes(p));
      const others = p => { const pl = sideOf(p), pls = Object.keys(o.sides || {}); const oth = pls.find(x => x !== pl) || pl; return (o.sides[oth] || []).filter(x => x !== p); };
      const opt = (list, lab) => list.map(x => `<option value="${esc(x.value)}">${esc(lab(x))}</option>`).join('');
      if (k === 'loan') {
        const sync = () => { const f = o.fleets[+fields.querySelector('.dt-fleet').value] || { to: [], n: 0 };
          fields.querySelector('.dt-recv').innerHTML = opt(f.to.map(p => ({ value: p })), x => nm(x.value));
          fields.querySelector('.dt-n').innerHTML = Array.from({ length: f.n }, (_, i) => `<option>${i + 1}</option>`).join(''); };
        fields.querySelector('.dt-fleet').addEventListener('change', sync); sync();
      }
      if (k === 'leader') {                       // 9.1: a home key if possible; which one is agreed here
        const sync = () => { fields.querySelector('.dt-home').innerHTML = opt((((o.captives.find(c => c.id === fields.querySelector('.dt-leader').value) || {}).spaces) || [])
          .map(x => ({ value: x.id, name: x.name })), x => x.name) || '<option value="">(no space for him: the Turn Track)</option>'; };
        fields.querySelector('.dt-leader').addEventListener('change', sync); sync();
      }
      if (k === 'militia') {
        const sync = () => { const g = fields.querySelector('.dt-giver').value;
          fields.querySelector('.dt-take').innerHTML = opt((o.militia[g] || []).map(x => ({ value: x.space, n: x.n, name: x.name })), x => `${x.name} (${x.n})`);
          const recv = fields.querySelector('.dt-recv');
          recv.innerHTML = opt(others(g).filter(p => (o.militia_homes || {})[p]).map(p => ({ value: p })), x => nm(x.value));
          const place = () => { fields.querySelector('.dt-place').innerHTML = opt(((o.militia_homes || {})[recv.value] || []).map(x => ({ value: x.space, name: x.name })), x => x.name); };
          recv.onchange = place; place(); };
        fields.querySelector('.dt-giver')?.addEventListener('change', sync); if (fields.querySelector('.dt-giver')) sync();
      }
    };
    kind.addEventListener('change', showFields);
    showFields();
    box.querySelectorAll('[data-rm]').forEach(b => b.addEventListener('click', () => { _diploTerms.splice(+b.dataset.rm, 1); draw(); }));
    box.querySelector('.dt-add').addEventListener('click', () => {
      const k = kind.value, v = c => (fields.querySelector(c) || {}).value;
      const back = v('.dt-dir') === 'them', from = back ? to : me, dest = back ? me : to;
      let t;
      if (k === 'peace' || k === 'alliance') { const [a, b] = (v('.dt-pair') || '').split('|'); t = { kind: k, a, b }; }
      else if (k === 'leader' || k === 'no_roll') t = Object.assign({ kind: k, id: v('.dt-leader') }, v('.dt-home') ? { space: v('.dt-home') } : {});
      else if (k === 'influence') t = { kind: k, from, to: dest, minor: v('.dt-minor'), n: +v('.dt-n') };
      else if (k === 'loan') { const f = o.fleets[+v('.dt-fleet')]; if (!f || !v('.dt-recv')) return; t = { kind: k, from: f.power, to: v('.dt-recv'), space: f.space, name: f.name, n: +v('.dt-n') }; }
      else if (k === 'space') { const x = o.spaces[+v('.dt-space')]; if (!x) return; t = { kind: k, id: x.id, from: x.from, to: x.to, name: x.name }; }
      else if (k === 'militia') {
        const g = v('.dt-giver'), r = v('.dt-recv'), a = v('.dt-take'), b = v('.dt-place'), n = +v('.dt-n');
        if (!g || !r || !a || !b) return;
        const sel = c => fields.querySelector(c), lab = c => sel(c).options[sel(c).selectedIndex].text.replace(/ \(\d+\)$/, '');
        t = { kind: k, from: g, to: r, take: { [a]: n }, place: { [b]: n }, names: [lab('.dt-take'), lab('.dt-place')] };
      }
      else if (k === 'ship') t = { kind: k, ref: v('.dt-ship') };
      else t = { kind: k, from, to: dest, n: +v('.dt-n') };
      _diploTerms.push(t);
      _formForget(box);
      draw();
    });
  };
  draw();
}

function _diplomacyLine(p, meFac, currentFac, phaseActive, isMod) {
  const statusIcon = (
    p.status === 'accepted' ? '<span style="color:#27ae60" title="accepted">✓</span>' :
    p.status === 'declined' ? '<span style="color:#e74c3c" title="declined">✗</span>' :
                              '<span style="color:#e67e22" title="pending">⏳</span>'
  );
  const flags = [
    p.mod_added  ? '<span class="text-muted text-xs">[mod]</span>'  : '',
    p.mod_edited ? '<span class="text-muted text-xs">[edited]</span>' : '',
  ].filter(Boolean).join(' ');

  // Accept/Decline: only when (target is your active faction) AND (it's your round).
  const showAcceptDecline = phaseActive
    && p.status === 'pending'
    && p.to_faction === meFac
    && currentFac === meFac;
  const inlineActions = [];
  if (showAcceptDecline) {
    inlineActions.push(`<button class="btn-primary btn-xs" data-diplo-action="accept" data-id="${p.id}">Accept</button>`);
    inlineActions.push(`<button class="btn-secondary btn-xs" data-diplo-action="decline" data-id="${p.id}">Decline</button>`);
  }
  if (isMod) {
    inlineActions.push(`<button class="btn-ghost btn-xs" data-diplo-action="mod-edit" data-id="${p.id}">Edit</button>`);
  }
  const actions = inlineActions.length
    ? `<span class="diplo-line-actions">${inlineActions.join(' ')}</span>`
    : '';

  const isSelfAnnounce = p.from_faction === p.to_faction;
  const arrow = isSelfAnnounce ? '📢' : '→';
  const target = isSelfAnnounce
    ? `<span class="text-muted text-xs">announces</span>`
    : _facLabel(p.to_faction);
  return `
    <div class="diplo-line">
      ${statusIcon}
      ${_facLabel(p.from_faction)} ${arrow} ${target}:
      <span class="diplo-line-text">${esc(p.text)}</span>
      ${flags}${actions}
    </div>
  `;
}

function _renderDiplomacySummaryInInfoPanel(game, phase, isMod) {
  const info = qs('#info-section');
  if (!info) return;
  // Remove any prior summary card to avoid duplicates on re-render
  const old = info.querySelector('.diplo-summary');
  if (old) old.remove();

  const accepted = (phase.proposals || []).filter(p => p.status === 'accepted');

  const lines = accepted.length === 0
    ? '<div class="text-muted text-sm">No agreements this turn.</div>'
    : accepted.map(p => {
        const flags = [
          p.mod_added  ? '<span class="text-muted text-xs">[mod]</span>'  : '',
          p.mod_edited ? '<span class="text-muted text-xs">[edited]</span>' : '',
        ].filter(Boolean).join(' ');
        const editBtn = isMod
          ? ` <button class="btn-ghost btn-xs" data-diplo-action="mod-edit" data-id="${p.id}">Edit</button>`
          : '';
        const header = p.from_faction === p.to_faction
          ? `${_facLabel(p.from_faction)} 📢 <span class="text-muted text-xs">announces</span>`
          : `${_facLabel(p.from_faction)} &amp; ${_facLabel(p.to_faction)}`;
        return `<div class="diplo-summary-line">${header}: ${esc(p.text)} ${flags}${editBtn}</div>`;
      }).join('');

  // Mod-add affordance even after the phase ended (per spec)
  let modAdd = '';
  if (isMod) {
    const opts = _diploOrderFor(game).map(f => `<option value="${esc(f)}">${esc(f.toUpperCase())}</option>`).join('');
    modAdd = `
      <details class="diplo-mod-add" style="margin-top:.4rem">
        <summary class="btn-ghost btn-xs">[MOD] Add agreement</summary>
        <div class="diplo-compose" style="margin-top:.4rem">
          <div class="diplo-compose-row">
            <label class="text-xs">From:</label><select id="diplo-mod-from">${opts}</select>
            <label class="text-xs">To:</label><select id="diplo-mod-to">${opts}</select>
          </div>
          <input id="diplo-mod-text" type="text" maxlength="500" placeholder="Agreed text…" style="width:100%;margin-top:.3rem"/>
          <button class="btn-primary btn-xs" data-diplo-action="mod-add" style="margin-top:.3rem">Add as accepted</button>
        </div>
      </details>`;
  }

  const card = document.createElement('div');
  card.className = 'panel mb diplo-summary';
  card.innerHTML = `
    <div class="section-title">🤝 Diplomacy — Turn ${phase.turn_number}</div>
    <div class="diplo-summary-list">${lines}</div>
    ${modAdd}
  `;
  info.appendChild(card);

  card.querySelectorAll('[data-diplo-action]').forEach(btn => {
    btn.addEventListener('click', (ev) => _handleDiplomacyAction(ev.currentTarget, game));
  });
}

async function _handleDiplomacyAction(btn, game) {
  const action = btn.dataset.diploAction;
  const id     = btn.dataset.id ? parseInt(btn.dataset.id, 10) : null;
  btn.disabled = true;
  try {
    if (action === 'accept' || action === 'decline') {
      await CastleAPI.diplomacyRespond(game.id, id, action === 'accept', activeFaction);
    } else if (action === 'send') {
      const to = qs('#diplo-target').value;
      const text = qs('#diplo-text').value.trim();
      const phase = await CastleAPI.getDiplomacy(game.id);
      const fromF = phase.current_proposer_faction;
      let terms = game.game_type_code === 'tm' ? _diploTerms.map(({ name, names, ...t }) => t) : [];
      if (game.game_type_code === 'ie') {     // 11.1: card draws given and/or received
        const give = parseInt(qs('#diplo-ie-give')?.value, 10) || 0, take = parseInt(qs('#diplo-ie-take')?.value, 10) || 0;
        terms = [give > 0 && { kind: 'cards', from: fromF, to, n: give }, take > 0 && { kind: 'cards', from: to, to: fromF, n: take }].filter(Boolean);
      }
      if (!text && !terms.length) { alert(game.game_type_code === 'ie' ? 'Set the cards to give or receive (or write a note)' : 'Write the proposal text first'); btn.disabled = false; return; }
      await CastleAPI.diplomacyPropose(game.id, { from_faction: fromF, to_faction: to, text, ...(terms.length ? { terms } : {}) }, activeFaction);
      _diploTerms = [];
    } else if (action === 'end-round') {
      if (!confirm('End your diplomatic round? You won\'t be able to send more proposals this turn.')) {
        btn.disabled = false; return;
      }
      await CastleAPI.diplomacyEndRound(game.id, activeFaction);
    } else if (action === 'mod-edit') {
      const newText = prompt('Edit proposal text:');
      if (newText == null || !newText.trim()) { btn.disabled = false; return; }
      await CastleAPI.diplomacyModEdit(game.id, id, newText.trim());
    } else if (action === 'mod-add') {
      const fromF = qs('#diplo-mod-from').value;
      const toF   = qs('#diplo-mod-to').value;
      const text  = qs('#diplo-mod-text').value.trim();
      if (fromF === toF) { alert('From and To must differ'); btn.disabled = false; return; }
      if (!text) { alert('Write the agreement text'); btn.disabled = false; return; }
      await CastleAPI.diplomacyModAdd(game.id, { from_faction: fromF, to_faction: toF, text });
    }
    // Refresh game (which re-renders the diplomacy panel + log)
    await loadGameDetail(game.id);
  } catch (e) {
    alert(e.message || 'Action failed');
    btn.disabled = false;
  }
}

// IE End Phase (20.1 Militarism; 20.2, 20.5, 20.7, 20.8, 20.10 run by the server).
// The forts listed are those of levels 1 and 2 on the map; the server checks they are the player's.
function _ieAllPassed(game) {
  const ps = (game.players || []).filter(p => p.status === 'confirmed' && p.faction !== 'moderator');
  return ps.length > 0 && ps.every(p => p.passed_current_turn);
}
function _ieEndPhaseRow(game, me) {
  const gv = game.game_variables || {};
  if (gv.great_war || !gv.ie_board || !me || me.faction === 'moderator') return '';
  const turn = game.current_turn || 1;
  if (gv.ie_end_steps_turn === turn) {
    return '<div class="flex items-center gap-sm" style="margin-top:.3rem"><span class="text-sm text-muted">End Phase steps (20.2, 20.5, 20.7, 20.8, 20.10) done this turn: see the journal.</span></div>';
  }
  const mine = (me.extra_state || {}).militarism;
  const cur = mine && mine.turn === turn ? (mine.kind === 'fort' ? `fort:${mine.space}` : mine.kind) : '';
  const allPassed = _ieAllPassed(game);
  // with the sequence of play, its panel asks for the Militarism (ie-impulse.js); here, only the steps by hand
  // of a game whose End Phase does not run by itself
  if (gv.ie_seq) {
    return (gv.ie_auto || []).includes('end') ? '' : `<div style="margin-top:.4rem">
      <div class="text-xs text-muted">The Militarism (20.1) is chosen in the Sequence of play panel, once every power has passed.</div>
      ${_ieEndStepsBtn(allPassed)}</div>`;
  }
  const nice = (s) => String(s || '').replace(/_/g, ' ').replace(/\b\w/g, c => c.toUpperCase());
  const forts = (gv.ie_markers || []).filter(m => m && m.type === 'fort' && (m.face || 0) < 2 && !String(m.space || '').startsWith('pd.'));
  const opts = ['<option value="">— not chosen —</option>',
    `<option value="army" ${cur === 'army' ? 'selected' : ''}>Gain an army step (place it by hand)</option>`,
    ...forts.map(m => `<option value="fort:${esc(m.space)}" ${cur === `fort:${m.space}` ? 'selected' : ''}>Maintain the fort in ${esc(nice(m.space))} (level ${(m.face || 0) + 1})</option>`)];
  return `<div style="margin-top:.4rem">
      <label class="text-sm" style="display:block" title="20.1 Militarism: in the end phase gain one army step (reserve or standing, like a 1 CP recruitment; you place it by hand) or keep one of your forts from degrading. Level 3 forts always degrade.">Militarism (20.1):
        <select id="mil-choice" style="font-size:.78rem;display:block;width:100%;margin-top:.2rem" ${allPassed ? '' : 'disabled'}>${opts.join('')}</select></label>
      ${!allPassed ? '<div class="text-xs text-muted" style="margin-top:.2rem">You choose it once every power has passed (an attack before then could spoil the choice). The turn cannot end until every power has chosen; until then the Influence Track (MPIT) may still change before the Alliance Resolution (20.9).</div>'
        : cur ? '' : '<div class="text-xs" style="color:#8a5a00;margin-top:.2rem">⚠ Every power has passed: choose your Militarism now. The turn cannot end until every power has chosen.</div>'}
      ${_ieEndStepsBtn(allPassed)}
    </div>`;
}
function _ieEndStepsBtn(allPassed) {
  return `<button class="btn-ghost btn-sm" id="end-steps-btn" style="margin-top:.3rem" ${allPassed ? '' : 'disabled'} title="CASTLE degrades the forts (20.2) except those maintained, sets every manpower marker from the keys with the tables of the player displays (20.5; armies over the limit are listed, you remove them), returns 1 turn truces and flips 2 turn ones (20.7), flips WoIs from 0 to +1 and announces the independences, done by hand (20.8), and lowers World Tension (20.10). Once per turn, after every power has passed and chosen its Militarism; if nobody presses it, it runs when the turn advances.">Run End Phase steps (20.2, 20.5, 20.7, 20.8, 20.10)</button>`;
}

const _IE_ALLY = { te: 'Triple Entente', ta: 'Triple Alliance', neutral: 'Neutrality' };
const _IE_BOX = { ta_committed: 'TA committed', ta_aligned: 'TA aligned', neutral: 'Neutral', te_aligned: 'TE aligned', te_committed: 'TE committed' };
const _IE_ALLY_REASON = { end_phase: 'the End Phase (20.9)', shifting_alliances: 'Shifting Alliances', alliance_system: 'Alliance System' };
function _ieInf(inf) { return ['te', 'ta', 'neutral'].map(k => `${k === 'neutral' ? 'N' : k.toUpperCase()} ${(inf || {})[k] || 0}`).join(', '); }
function _ieRolls(r) { return Object.entries(r || {}).map(([k, v]) => `${_IE_ALLY[k]} ${v.die} + ${v.total - v.die} = ${v.total}`).join(', '); }

// IE Alliance Resolution (8.6): the End Phase's (20.9) or an event's; a tied power's player chooses here.
function _ieAllianceRow(game, me) {
  const gv = game.game_variables || {};
  if (gv.great_war || !gv.ie_board || !me || me.faction === 'moderator') return '';
  const st = gv.ie_alliance_res;
  // 33.3: the resolution waits for the Third Republic's free CP (answered in the sequence panel)
  if (st && st.hold) return `<div class="text-sm" style="margin-top:.4rem">Alliance Resolution: waiting for ${esc(st.hold.power === 'france' ? 'France' : st.hold.power)} to spend its free CP on the MPIT (33.3) in the sequence panel.</div>`;
  if (st && st.pending) {
    const p = st.pending;
    const mine = p.power === me.faction;
    return `<div style="margin-top:.4rem"><div class="text-sm">Alliance Resolution: <strong>${esc(p.power.charAt(0).toUpperCase() + p.power.slice(1))}</strong> tied (${esc(_ieRolls(p.rolls))}). ${mine ? 'Choose where you shift:' : 'Waiting for its player to choose.'}</div>
      ${mine ? `<div class="flex flex-wrap gap-sm" style="margin-top:.2rem">${(p.ask || []).map(k => `<button class="btn-ghost btn-sm" data-ally-kind="${esc(k)}">${esc(_IE_ALLY[k])}</button>`).join('')}</div>` : ''}</div>`;
  }
  const turn = game.current_turn || 1;
  const done = gv.ie_alliance_end_turn === turn || !_ieAllPassed(game);   // the End Phase's comes after every pass
  return `<div style="margin-top:.4rem">
      <label class="text-sm" style="display:block" title="8.6: every power (and a unified Italy) resolves its alliance from its MPIT influence: one kind of influence, it shifts that way; two or three, a die each plus the influence, towards the highest (10 or more ahead: two shifts; a tie: its player chooses). Never into an alliance with three players. Then its MPIT is reset. In the End Phase (20.9) once a turn, if nobody does it the turn advance does (ties by a die); also for the Shifting Alliances and Alliance System events.">Alliance Resolution (8.6):
        <select id="ally-reason" style="font-size:.78rem;display:block;width:100%;margin-top:.2rem">
          ${done ? '' : '<option value="end_phase">End Phase (20.9)</option>'}
          <option value="shifting_alliances">Event: Shifting Alliances</option>
          <option value="alliance_system">Event: Alliance System</option>
        </select></label>
      ${gv.ie_alliance_end_turn === turn ? '<div class="text-xs text-muted">The End Phase resolution (20.9) is done this turn.</div>'
        : done ? '<div class="text-xs text-muted">The End Phase resolution (20.9) comes once every power has passed.</div>' : ''}
      <button class="btn-ghost btn-sm" id="ally-btn" style="margin-top:.3rem">Resolve alliances</button>
    </div>`;
}

const _ieSp = iePlaceName;

function _ieUnit(key) {
  const [sp, t] = String(key || '').split('|');
  return esc(`${ieUnitName(t)} (${_ieSp(sp)})`);
}
