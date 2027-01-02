/**
 * CASTLE API client — v7
 * Uses HIS SSO cookie (his_session) first, falls back to Bearer token.
 */

const API_BASE = '/api/castle';
const TOKEN_KEY = 'castle_token';

// Auth is sent both ways: the HttpOnly SSO cookie (credentials:'include') AND a
// Bearer token from web storage, so users whose browser doesn't persist the
// cookie (in-app browsers, some PWAs) stay logged in. The backend accepts either.
const _logFetch = {};   // gameId → { cur, next } (see CastleAPI.getLog)

function _getToken() {
  return sessionStorage.getItem(TOKEN_KEY) || localStorage.getItem(TOKEN_KEY) || '';
}
function _saveToken(t) { localStorage.setItem(TOKEN_KEY, t); }
function _clearToken() {
  sessionStorage.removeItem(TOKEN_KEY);
  localStorage.removeItem(TOKEN_KEY);
}

// Optional hook fired after ANY successful state-changing (non-GET) request,
// so the app can refresh the game view automatically. Registered via
// onMutation(); kept out of the request body so every endpoint benefits
// without each call site remembering to refresh.
let _mutationHook = null;
function onMutation(fn) { _mutationHook = fn; }
// Sent like a write, but the game is the same after it: no reload, no "busy", nothing read before is
// old. (The live channel's ticket counted as a move: every visit drew the whole game twice, until 26 Dec 2026.)
const _ASIDE = /\/(live-ticket|presence|my-table|remind)(\?|$)/;
function _fireMutation(method, path, data) {
  if (method === 'GET' || !_mutationHook || _ASIDE.test(path || '')) return;
  try { _mutationHook(path, method, data); } catch (_) { /* never break the action */ }
}

// One id per write request: a request the browser sends again by itself (the connection cut
// before the answer) is not done twice, it gets the first one's answer (castle/once.py).
function _requestId() {
  if (globalThis.crypto && typeof crypto.randomUUID === 'function') return crypto.randomUUID();
  return `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 12)}`;
}

// The version this page was loaded with: the ?v= of castle-app.js. A tab left
// open keeps its code for days; the server sends the current version with every
// answer, refuses writes from an older page (409 stale_client), and the page
// offers to reload (backend castle/client_version.py).
const CLIENT_VERSION = (() => {
  try {
    const s = document.querySelector('script[src*="castle-app.js"]');
    return s ? (new URL(s.src, location.href).searchParams.get('v') || '') : '';
  } catch { return ''; }
})();
const _staleListeners = [];
let _staleVersion = null;
function onStale(cb) { _staleListeners.push(cb); if (_staleVersion) cb(_staleVersion); }
function _checkVersion(res, data) {
  const sv = res.headers.get('X-Castle-Version');
  const stale = (sv && CLIENT_VERSION && sv !== CLIENT_VERSION) || (res.status === 409 && data && data.code === 'stale_client');
  if (!stale || _staleVersion) return;
  _staleVersion = sv || 'new';
  _staleListeners.forEach(cb => { try { cb(_staleVersion); } catch { /* a listener must not break the request */ } });
}

// What went wrong where nobody would see it (backend castle/client_events.py):
// script errors, failed saves (many are swallowed by the page) and failed
// loads. The same report goes once per 5 minutes; reporting never throws.
const _reported = new Map();
function reportClientEvent(kind, message, gameId = null, detail = null) {
  try {
    const key = `${kind}|${message}`, now = Date.now();
    if (now - (_reported.get(key) || 0) < 300000) return;
    _reported.set(key, now);
    const headers = { 'Content-Type': 'application/json' };
    const token = _getToken();
    if (token) headers['Authorization'] = `Bearer ${token}`;
    if (CLIENT_VERSION) headers['X-Castle-Client'] = CLIENT_VERSION;
    fetch(`${API_BASE}/client-events`, { method: 'POST', headers, credentials: 'include', keepalive: true,
      body: JSON.stringify({ kind, message: String(message || '').slice(0, 500), game_id: gameId != null ? Number(gameId) || null : null,
        detail: Object.assign({ page: location.pathname }, detail || {}) }) }).catch(() => {});
  } catch { /* never */ }
}
const _gameOf = (path) => { const m = /\/games\/(\d+)/.exec(path || ''); return m ? +m[1] : null; };
const _route = (path) => String(path || '').split('?')[0].replace(/\/\d+/g, '/N');

function _fq(faction) { return faction && faction !== 'moderator' ? `?faction=${encodeURIComponent(faction)}` : ''; }

// ── Busy while a decision is on its way (the owner, 22 Dec 2026: "from the click on Undo
// until it is done the button stays there and I am tempted to click it again"). A write to
// a game marks the button clicked just before (is-busy: grey, a spinner) and the page
// (body.castle-busy: no more clicks on the game, a bar at the top) until its answer AND the
// reload that follows it are in, so the old buttons cannot be clicked in between. Never
// more than 15 s; the board's own saves (PATCH /variables), the chat and the dice do not count.
let _busyN = 0, _busyBtn = null, _busySettle = null, _busySafety = null, _lastClick = { el: null, at: 0 };
if (typeof document !== 'undefined') {
  document.addEventListener('click', (e) => {
    const b = e.target && e.target.closest && e.target.closest('button, [role="menuitem"], .tm-radial-seg');
    _lastClick = { el: b || null, at: Date.now() };
  }, true);
}
function _busyPaint() {
  if (typeof document === 'undefined') return;
  const on = _busyN > 0 || !!_busySettle;
  document.body.classList.toggle('castle-busy', on);
  if (!on && _busyBtn) { _busyBtn.classList.remove('is-busy'); _busyBtn.removeAttribute('aria-busy'); _busyBtn = null; }
  if (!on) _timingEnd();
}
function _busyStart(method, path) {
  if (method === 'GET' || _ASIDE.test(path) || !/^\/games\/\d+\//.test(path) || /\/(variables|message|dice)(\?|$)/.test(path)) return false;
  if (!_busyN && !_busySettle) _timingStart(method, path);
  _busyN += 1;
  if (_busySettle) { clearTimeout(_busySettle); _busySettle = null; }
  const c = _lastClick;
  if (!_busyBtn && c.el && Date.now() - c.at < 800 && c.el.isConnected) {
    _busyBtn = c.el; _busyBtn.classList.add('is-busy'); _busyBtn.setAttribute('aria-busy', 'true');
  }
  clearTimeout(_busySafety);
  _busySafety = setTimeout(() => { if (_timing) _timing.safety = true; _busyN = 0; _busySettle = null; _busyPaint(); }, 15000);
  _busyPaint();
  return true;
}
function _busyEnd(ok) {
  _busyN = Math.max(0, _busyN - 1);
  // a write that went through: stay busy until the game is read again (the page's reload)
  // (no reload of the game after it: free again after a second and a half anyway)
  if (ok && !_busyN) _busySettle = setTimeout(() => { _busySettle = null; _busyPaint(); }, 1500);
  _busyPaint();
}
function _busyReloaded(method, path) {
  if (method !== 'GET' || !_busySettle || !/^\/games\/\d+(\?|$)/.test(path)) return;
  // the reload's game is in: a moment for the page to draw it, then clickable again
  clearTimeout(_busySettle);
  _busySettle = setTimeout(() => { _busySettle = null; _busyPaint(); }, 150);
}

// ── How long a decision takes (the owner, 22 Dec 2026): from the click to the page ready
// again, with the write's round trip, the server's own time (Server-Timing) and how many
// reads went to the network. The last 30 stay in this tab (castleTimings() in the console);
// one over two seconds is reported (client event slow_decision, at most one a minute),
// so the admin sees the real times of the real players.
let _timing = null, _slowReportedAt = 0;
const _TIMINGS_KEY = 'castle-timings';
function _timingStart(method, path) {
  _timing = { at: new Date().toISOString(), t0: performance.now(), route: `${method} ${_route(path)}`, gid: _gameOf(path),
              write_ms: null, server_ms: null, bundle_ms: null, gets: 0, hits: 0, bundled: false };
}
function _timingEnd() {
  const t = _timing;
  if (!t) return;
  _timing = null;
  const row = { at: t.at, route: t.route, total_ms: Math.round(performance.now() - t.t0), write_ms: t.write_ms,
                server_ms: t.server_ms, bundle_ms: t.bundle_ms, gets: t.gets, hits: t.hits, bundled: t.bundled,
                ...(t.safety ? { safety: true } : {}) };
  try {
    const all = JSON.parse(sessionStorage.getItem(_TIMINGS_KEY) || '[]');
    all.push(row);
    sessionStorage.setItem(_TIMINGS_KEY, JSON.stringify(all.slice(-30)));
  } catch { /* private mode */ }
  if (row.total_ms > 2000 && Date.now() - _slowReportedAt > 60000) {
    _slowReportedAt = Date.now();
    reportClientEvent('slow_decision', `${row.route}: slow`, t.gid, row);
  }
}
function _serverTiming(res) {
  const out = {};
  for (const part of String(res.headers.get('Server-Timing') || '').split(',')) {
    const m = /^\s*([\w-]+)\s*;\s*dur=([\d.]+)/.exec(part);
    if (m) out[m[1]] = Math.round(+m[2]);
  }
  return out;
}
if (typeof window !== 'undefined') {
  window.castleTimings = () => {
    let all = [];
    try { all = JSON.parse(sessionStorage.getItem(_TIMINGS_KEY) || '[]'); } catch { /* private mode */ }
    if (console.table) console.table(all);
    return all;
  };
}

// ── One trip instead of twenty (backend castle/bundle.py) ─────────────────────────────────
// Drawing a game makes some twenty reads. The page notes which ones (_recipe, learnt from
// the last drawing of that game) and asks the server for all of them in one answer: with
// the write itself (X-Castle-Bundle; the answer carries them, and the reload that follows
// reads them here without going out), or, when the reload is not this page's own write
// (another player moved, the first visit), in one GET /bundle made as the drawing begins.
// The answers are kept a few seconds, only for that drawing; any write forgets them.
const _RECORD_MS = 2500, _CACHE_MS = 4000;
const _recipe = new Map();      // game id → [paths]
let _rec = null;                // { gid, until, paths } the drawing being noted
let _cache = null;              // { gid, until, map, forNext } answers in hand
let _pending = null;            // { gid, paths, promise } a bundle on its way
const _gidOfPath = (path) => { const m = /^\/games\/(\d+)(\/|\?|$)/.exec(path || ''); return m ? +m[1] : null; };
const _noBundle = (path) => /\/(bundle|live|live-ticket|sync-token)(\?|$)/.test(path);
const _copy = d => (d && typeof d === 'object' && typeof structuredClone === 'function') ? structuredClone(d) : d;
function _note(path) {
  if (!_rec || performance.now() > _rec.until || _gidOfPath(path) !== _rec.gid || _noBundle(path)) return;
  if (_rec.paths.size < 40) _rec.paths.add(path);
}
function _fromCache(path) {
  const c = _cache;
  if (!c || performance.now() > c.until || c.forNext || !c.map.has(path)) return undefined;
  return c.map.get(path);
}
function _seed(gid, got, forNext) {
  const map = new Map(Object.entries(got || {}));
  _cache = map.size ? { gid, map, forNext, until: performance.now() + (forNext ? 3000 : _CACHE_MS) } : null;
}
// The page begins to draw game `gid` (castle-app.js loadGameDetail).
function beginDraw(gid) {
  gid = +gid;
  const now = performance.now();
  const rec = { gid, until: now + _RECORD_MS, paths: new Set() };
  _rec = rec;
  setTimeout(() => { if (rec.paths.size >= 3) _recipe.set(gid, [...rec.paths]); }, _RECORD_MS + 100);
  if (_cache && _cache.gid === gid && _cache.forNext && now < _cache.until) {   // the write's answer brought them
    _cache.forNext = false; _cache.until = now + _CACHE_MS;
    return;
  }
  _cache = null;
  const paths = _recipe.get(gid);
  if (!paths || !paths.length) return;
  const q = paths.map(p => `p=${encodeURIComponent(p)}`).join('&');
  const me = { gid, paths: new Set(paths), promise: null };
  me.promise = _request0('GET', `/games/${gid}/bundle?${q}`)
    .then(d => { if (_pending === me) _seed(gid, d && d.__castle_bundle, false); })
    .catch(() => {})
    .finally(() => { if (_pending === me) _pending = null; });
  _pending = me;
}

// The same read asked twice at once (the top bar and the map's impulse panel both read
// the action menu after each decision) goes to the server once; each caller gets its copy.
const _inflight = new Map();
async function _request(method, path, body = null) {
  if (method === 'GET' && body === null) {
    const copy = _copy;
    _note(path);
    let hit = _fromCache(path);
    if (hit === undefined && _pending && _pending.gid === _gidOfPath(path) && _pending.paths.has(path)) {
      await _pending.promise;
      hit = _fromCache(path);
    }
    if (hit !== undefined) {
      if (_timing) _timing.hits += 1;
      _busyReloaded('GET', path);
      return copy(hit);
    }
    let p = _inflight.get(path);
    if (p) return p.then(copy);
    p = _request1(method, path, body);
    _inflight.set(path, p);
    const done = () => { if (_inflight.get(path) === p) _inflight.delete(path); };
    p.then(done, done);
    return p.then(copy);
  }
  // a decision that binds: one more click first (confirm-step.js)
  if (_gate && !_ASIDE.test(path) && !(await _gate(method, path, body))) throw Object.assign(new Error('Nothing was sent.'), { cancelled: true });
  return _request1(method, path, body);
}
let _gate = null;
function setGate(fn) { _gate = fn; }
// A game's request that got no answer of CASTLE's (no network, or the gateway's own error), or that found the
// session over: the page is told (castle-app.js _trouble), and may answer what the player is to be told. A
// write that got no answer may have been done (audit 4, PAGEC-1): its error is marked unknown.
let _troubleHook = null;
function onTrouble(fn) { _troubleHook = fn; }
function _trouble(e, method, path, status) {
  const gid = _gidOfPath(path), session = status === 401;
  if (gid == null || !_troubleHook || (!session && (_ASIDE.test(path) || _noBundle(path)))) return e;
  try {
    const said = _troubleHook(session ? 'session' : method === 'GET' ? 'read' : 'write', gid, path, status);
    if (said) { e = Object.assign(new Error(said), { status, unknown: true }); }
  } catch { /* the error itself goes on */ }
  return e;
}

async function _request1(method, path, body = null) {
  const busy = _busyStart(method, path);
  let ok = false;
  try { const r = await _request0(method, path, body); ok = true; _busyReloaded(method, path); return r; }
  catch (e) { ok = !!e.unknown; throw e; }             // it may have been done: busy until the game is read again
  finally { if (busy) _busyEnd(ok); }
}

// What was read of a game, or is still being read, is older than a write: a later read must not
// share it (the journal kept the line before the move, 23 Dec 2026: the e2e smoke, 1 run in 5).
function _forgetReads(gid) {
  _cache = null; _pending = null;
  for (const k of [..._inflight.keys()]) if (_gidOfPath(k) === gid) _inflight.delete(k);
}
// The writes of a game that this page has seen done: a drawing whose reads set out before one of them reads
// again (castle-app.js loadGameDetail; audit 3: the VP went back to those before the save).
const _writes = new Map();
const writesOf = (gid) => _writes.get(+gid) || 0;
async function _request0(method, path, body = null) {
  const headers = { 'Content-Type': 'application/json' };
  const token = _getToken();
  if (token) headers['Authorization'] = `Bearer ${token}`;
  if (CLIENT_VERSION) headers['X-Castle-Client'] = CLIENT_VERSION;
  if (method !== 'GET') headers['X-Castle-Request-Id'] = _requestId();
  const gid = _gidOfPath(path), before = writesOf(gid);
  if (method !== 'GET' && gid != null) {
    if (!_ASIDE.test(path)) _forgetReads(gid);         // a write: what was read before is old now
    const recipe = _recipe.get(gid);
    if (recipe && recipe.length && !_ASIDE.test(path) && !/\/(variables|message|dice)(\?|$)/.test(path))
      headers['X-Castle-Bundle'] = recipe.map(encodeURIComponent).join(',');
  }
  const opts = { method, headers, credentials: 'include' };
  if (path === '/me/lang') opts.keepalive = true;      // the page reloads in the new language meanwhile (i18n.js)
  if (body !== null) opts.body = JSON.stringify(body);
  let res;
  const t0 = performance.now();
  const timing = _timing;
  if (timing && method === 'GET') timing.gets += 1;
  try { res = await fetch(`${API_BASE}${path}`, opts); }
  catch (e) {
    if (method !== 'GET') reportClientEvent('write_failed', `${method} ${_route(path)}: network error`, _gameOf(path), { error: String(e && e.message || e) });
    if (method !== 'GET' && gid != null && !_ASIDE.test(path)) { _forgetReads(gid); _writes.set(gid, writesOf(gid) + 1); }      // done or not: what was read is old
    throw _trouble(e, method, path);
  }
  // again now that it is done: the live channel may have drawn the page while the write was on its
  // way, with reads from before it (the dice tray never showed the roll just made, 24 Dec 2026)
  if (method !== 'GET' && gid != null && !_ASIDE.test(path)) { _forgetReads(gid); _writes.set(gid, writesOf(gid) + 1); }
  if (timing && method !== 'GET' && timing.write_ms == null) {
    const st = _serverTiming(res);
    timing.write_ms = Math.round(performance.now() - t0);
    timing.server_ms = st.app ?? null;
    timing.bundle_ms = st.bundle ?? null;
  }
  if (res.status === 204) { _checkVersion(res, null); _fireMutation(method, path); return null; }
  let data = await res.json().catch(() => ({}));
  if (res.ok && res.headers.get('X-Castle-Bundled') === '1' && data && typeof data === 'object' && '__castle_result' in data) {
    // the reads after this write, for the reload; not if another write was answered meanwhile: they may be
    // from before it, and the page went back to them (28 Dec 2026)
    if (writesOf(gid) === before + 1) _seed(gid, data.__castle_bundle, true);
    if (timing) timing.bundled = true;
    data = data.__castle_result;
  }
  _checkVersion(res, data);
  // A refused write (the server records out-of-date tabs itself; a logged-out
  // user is not a problem of the game).
  if (!res.ok && method !== 'GET' && data.code !== 'stale_client' && res.status !== 401)
    reportClientEvent('write_failed', `${method} ${_route(path)}: ${res.status} ${String(data.detail || '').slice(0, 200)}`, _gameOf(path), { status: res.status });
  if (data.code === 'already_done') _fireMutation(method, path, data);     // done before, its answer lost (castle/once.py): read the game again
  if (!res.ok) {
    const e = Object.assign(new Error(data.detail || 'Request failed'), { status: res.status, code: data.code });
    throw res.status === 401 || (res.status >= 500 && !data.detail) ? _trouble(e, method, path, res.status) : e;
  }
  _fireMutation(method, path, data);
  return data;
}

const CastleAPI = {
  // Set true while viewing a game as an observer (not a player or moderator).
  // Observers must never write: the board-state PATCH and the chat/log POST are
  // hard-blocked here, so no misfired click from a read-only viewer can reach
  // the server and corrupt a game they aren't part of.
  // 'over': a finished game, whose players and moderator may still write in the chat.
  readOnly: false,
  async me() { return _request('GET', '/me'); },
  async setTheme(theme_pref) { return _request('PUT', '/me/theme', { theme_pref }); },
  async setLang(lang_pref)   { return _request('PUT', '/me/lang', { lang_pref }); },
  async login(email, password) {
    const res = await fetch('/api/auth/login', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      credentials: 'include', body: JSON.stringify({ email, password }),
    });
    if (!res.ok) { const e = await res.json().catch(() => ({})); throw new Error(e.detail || 'Login failed'); }
    const data = await res.json();
    _saveToken(data.access_token);
    return data;
  },
  async logout() {
    _clearToken();
    await fetch('/api/auth/logout', { method: 'POST', credentials: 'include' }).catch(() => {});
  },

  async searchUsers(q = '')          { return _request('GET', `/users?q=${encodeURIComponent(q)}`); },

  async listGames()                  { return _request('GET', '/games'); },
  async gamesWaiting()               { return _request('GET', '/games/waiting'); },   // the tables that wait for me
  async listAllGames()               { return _request('GET', '/games/all'); },
  async getGame(id)                  { return _request('GET', `/games/${id}`); },
  async gameReplay(id)               { return _request('GET', `/games/${id}/replay`); },      // a finished game, play by play (game-film.js)
  // Cheap fingerprint of the game for auto-refresh (same as getGame().sync_token).
  async getSyncToken(id)             { return _request('GET', `/games/${id}/sync-token`); },
  async liveTicket(id)               { return _request('POST', `/games/${id}/live-ticket`); },
  async myTable(id)                  { return _request('GET', `/games/${id}/my-table`); },          // my notifications and notes (my-table.js)
  async setMyTable(id, body)         { return _request('PUT', `/games/${id}/my-table`, body); },
  async presence(id)                 { return _request('GET', `/games/${id}/presence`); },
  async setPresence(id, page, visible) { return _request('POST', `/games/${id}/presence`, { page, visible }); },
  async remindPlayer(id, faction)    { return _request('POST', `/games/${id}/remind`, { faction }); },
  async createGame(payload)          { return _request('POST', '/games', payload); },
  // Many panels refresh the journal after their own save, often several at once.
  // Coalesce: at most one request in flight per game plus one queued behind it;
  // a caller arriving mid-flight gets the queued one, which starts after the
  // current one ends, so it still sees that caller's own earlier write.
  getLog(gameId) {
    const s = _logFetch[gameId] || (_logFetch[gameId] = {});
    if (!s.cur) {
      s.cur = _request('GET', `/games/${gameId}/log`).finally(() => { s.cur = null; });
      return s.cur;
    }
    if (!s.next) {
      s.next = s.cur.catch(() => {}).then(() => { s.next = null; return CastleAPI.getLog(gameId); });
    }
    return s.next;
  },
  async logAction(gameId, payload)   { return _request('POST', `/games/${gameId}/actions`, payload); },

  async replacePlayer(gameId, faction, newUserId) {
    return _request('PATCH', `/games/${gameId}/players/${encodeURIComponent(faction)}`, { new_user_id: newUserId });
  },
  // The moderator's undo (docs/CASTLE_DESHACER_DISENO.md): the latest decisions, and undo back to one
  async confirmEnd(gameId)            { return _request('POST', `/games/${gameId}/moderator/confirm-end`, {}); },
  async undoList(gameId, limit = 300) { return _request('GET', `/games/${gameId}/moderator/undo?limit=${limit}`); },
  async undoTo(gameId, toSeq, expectLast) { return _request('POST', `/games/${gameId}/moderator/undo`, { to_seq: toSeq, expect_last: expectLast }); },
  async addModerator(gameId, newUserId) {
    return _request('POST', `/games/${gameId}/moderator`, { new_user_id: newUserId });
  },
  async killRuler(gameId, faction, successor = null, renounce = false) {
    const body = {};
    if (successor) body.successor = successor;
    if (renounce) body.renounce = true;
    return _request('POST', `/games/${gameId}/rulers/${encodeURIComponent(faction)}/rip`,
      Object.keys(body).length ? body : null);
  },
  async reviveRuler(gameId, faction) {
    return _request('POST', `/games/${gameId}/rulers/${encodeURIComponent(faction)}/revive`);
  },
  async grandVizierResponse(gameId, useVizier) {
    return _request('POST', `/games/${gameId}/events/grand-vizier-response`, { use_vizier: useVizier });
  },
  async updateVariables(gameId, payload, faction = null) {
    if (this.readOnly) return {};   // observers never persist board state
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('PATCH', `/games/${gameId}/variables${q}`, payload);
  },
  async pipDealMinorHome(gameId, minorKey, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/pip/deal-minor-home${q}`, { minor_key: minorKey });
  },
  async pipDealHome(gameId) {
    return _request('POST', `/games/${gameId}/pip/deal-home`, {});
  },
  async pipResolveCivitate(gameId, outcome) {
    return _request('POST', `/games/${gameId}/pip/turn1/civitate`, { outcome });
  },
  // Romanos IV's accession: `faction` chooses the Byzantine key for its unrest.
  async pipRomanosPick(gameId, faction, city) {
    return _request('POST', `/games/${gameId}/pip/romanos/pick`, { faction, city });
  },
  async pipT1Announce(gameId, faction, text) {
    return _request('POST', `/games/${gameId}/pip/turn1/announce`, { faction, text });
  },
  async pipT1Respond(gameId, faction, itemId, accept) {
    return _request('POST', `/games/${gameId}/pip/turn1/respond`, { faction, item_id: itemId, accept });
  },
  async pipT1CloseDiplo(gameId, faction) {
    return _request('POST', `/games/${gameId}/pip/turn1/close-diplo`, { faction });
  },
  async pipT1MacCommit(gameId, faction, cardInstanceId) {
    return _request('POST', `/games/${gameId}/pip/turn1/macedonian/commit`, { faction, card_instance_id: cardInstanceId });
  },
  async pipT1MacTiebreak(gameId, winner) {
    return _request('POST', `/games/${gameId}/pip/turn1/macedonian/tiebreak`, { winner });
  },
  async pipT1GiftOptions(gameId) {
    return _request('GET', `/games/${gameId}/pip/turn1/gift-options`);
  },
  async pipT1MacGift(gameId, cardInstanceId) {
    return _request('POST', `/games/${gameId}/pip/turn1/macedonian/gift`, { card_instance_id: cardInstanceId });
  },
  async pipConclaveChoose(gameId, popeKey) {
    return _request('POST', `/games/${gameId}/pip/conclave/choose`, { pope_key: popeKey });
  },
  async pipConclaveSetDice(gameId, dice) {
    return _request('POST', `/games/${gameId}/pip/conclave/set-dice`, { dice });
  },
  async pipConclaveRoll(gameId) {
    return _request('POST', `/games/${gameId}/pip/conclave/roll`);
  },
  async pipConclaveAssign(gameId, power, allocation) {
    return _request('POST', `/games/${gameId}/pip/conclave/assign`, { power, allocation });
  },
  async pipConclaveDeclare(gameId, power, count) {
    return _request('POST', `/games/${gameId}/pip/conclave/declare`, { power, count });
  },
  async pipConclaveReroll(gameId) {
    return _request('POST', `/games/${gameId}/pip/conclave/reroll`);
  },
  async pipOpenPopeConclave(gameId, renounce = false) {
    return _request('POST', `/games/${gameId}/pip/pope-conclave`, renounce ? { renounce: true } : null);
  },
  async pipChivalryStart(gameId) {
    return _request('POST', `/games/${gameId}/pip/chivalry/start`);
  },
  async pipChivalrySubmit(gameId, faction, choice, cardInstanceId = null) {
    return _request('POST', `/games/${gameId}/pip/chivalry/submit`, { faction, choice, card_instance_id: cardInstanceId });
  },
  async rollDice(gameId, sides, count, comment = '', faction = null) {
    return _request('POST', `/games/${gameId}/dice`, { sides, count, comment, faction });
  },
  // ── PIP Edict phase ──
  async getEdicts(gameId) { return _request('GET', `/games/${gameId}/pip/edicts`); },
  async edictStart(gameId, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/pip/edicts/start${q}`);
  },
  async edictSubmit(gameId, cardInstanceId, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/pip/edicts/submit${q}`, { card_instance_id: cardInstanceId });
  },
  async edictCancel(gameId, targetSubmissionId = null, restore = false) {
    return _request('POST', `/games/${gameId}/pip/edicts/cancel`, { target_submission_id: targetSubmissionId, restore });
  },
  async edictPlayCurrent(gameId, notes = '', pipDisposition = null, pipTarget = null) {
    return _request('POST', `/games/${gameId}/pip/edicts/play-current`,
      { notes, pip_disposition: pipDisposition, pip_target: pipTarget });
  },
  async edictDiscardCurrent(gameId, notes = '') {
    return _request('POST', `/games/${gameId}/pip/edicts/discard-current`, { notes });
  },
  async postMessage(gameId, message, faction = null, chat = false) {
    if (this.readOnly && !(chat && this.readOnly === 'over')) return {};   // observers never post to the log
    return _request('POST', `/games/${gameId}/message`, { message, faction });
  },
  async pipLeakCleanup(apply = false) {
    return _request('POST', `/admin/pip-leak-cleanup?apply=${apply ? 'true' : 'false'}`);
  },

  async getDiscard(gameId, deckType = null, faction = null) {
    const params = new URLSearchParams();
    if (deckType) params.set('deck_type', deckType);
    if (faction)  params.set('faction', faction);
    const q = params.toString() ? '?' + params.toString() : '';
    return _request('GET', `/games/${gameId}/discard${q}`);
  },
  async getRemoved(gameId)      { return _request('GET', `/games/${gameId}/removed`); },
  async getHCDiscard(gameId, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('GET', `/games/${gameId}/hc-discard${q}`);
  },
  async getDeckCards(gameId, deckType = 'main') {
    return _request('GET', `/games/${gameId}/deck-cards?deck_type=${encodeURIComponent(deckType)}`);
  },
  async getActiveEvents(gameId) { return _request('GET', `/games/${gameId}/active-events`); },
  async resolveActiveEvent(gameId, instanceId, action, notes = '') {
    return _request('POST', `/games/${gameId}/active-events/${instanceId}/resolve`, { action, notes });
  },

  async startGame(gameId)       { return _request('POST', `/games/${gameId}/start`); },
  async getHand(gameId, faction = null, { includeCommitted = false } = {}) {
    const params = new URLSearchParams();
    if (faction) params.set('faction', faction);
    if (includeCommitted) params.set('include_committed', 'true');
    const q = params.toString() ? `?${params.toString()}` : '';
    return _request('GET', `/games/${gameId}/hand${q}`);
  },
  async getDeckState(gameId)    { return _request('GET', `/games/${gameId}/deck-state`); },
  async drawCard(gameId, deckType = 'main', faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/draw${q}`, { deck_type: deckType });
  },
  async playCard(gameId, instanceId, playType, notes = '', faction = null, pipDisposition = null, pipTarget = null, tmAs = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    const body = { play_type: playType, notes };
    if (tmAs) body.tm_as = tmAs;
    if (pipDisposition) body.pip_disposition = pipDisposition;
    if (pipTarget) body.pip_target = pipTarget;
    return _request('POST', `/games/${gameId}/cards/${instanceId}/play${q}`, body);
  },
  async endTurn(gameId, faction = null, { once = false } = {}) {
    const ps = new URLSearchParams();
    if (faction) ps.set('faction', faction);
    if (once) ps.set('once', 'true');
    const q = ps.toString() ? `?${ps}` : '';
    return _request('POST', `/games/${gameId}/end-turn${q}`);
  },
  async tmImpulseDone(gameId, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/tm/impulse/done${q}`, {});
  },
  async tmImpulseGiveUp(gameId, cp, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/tm/impulse/give-up${q}`, { cp });
  },
  async tmWaiting(gameId, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('GET', `/games/${gameId}/tm/waiting${q}`);
  },
  async tmImpulseGate(gameId, body, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/tm/impulse-gate${q}`, body);
  },
  async tmPassage(gameId, body, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/tm/passage${q}`, body);
  },
  async tmPlan(gameId, body, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/tm/plan${q}`, body);
  },
  async tmCancelPlan(gameId, what, faction = null) {
    const q = `?what=${encodeURIComponent(what)}${faction ? `&faction=${encodeURIComponent(faction)}` : ''}`;
    return _request('DELETE', `/games/${gameId}/tm/plan${q}`);
  },
  async tmCancelPassPlan(gameId, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('DELETE', `/games/${gameId}/tm/pass-plan${q}`);
  },
  async unpass(gameId, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/unpass${q}`);
  },
  async advanceTurn(gameId, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/advance-turn${q}`);
  },

  // ── Imperial Elegy: Great War & National Goals ──────────────────────────────
  async ieDetonateWar(gameId, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/ie/detonate-war${q}`);
  },
  async ieNgHand(gameId, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('GET', `/games/${gameId}/ie/ng/hand${q}`);
  },
  async ieNgDraw(gameId, newAdmin = false, faction = null) {
    const params = new URLSearchParams();
    if (newAdmin) params.set('new_admin', 'true');
    if (faction)  params.set('faction', faction);
    const q = params.toString() ? '?' + params.toString() : '';
    return _request('POST', `/games/${gameId}/ie/ng/draw${q}`);
  },
  async ieNgSelect(gameId, keepInstanceId, returnFromHandInstanceId = null, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/ie/ng/select${q}`, {
      keep_instance_id: keepInstanceId,
      return_from_hand_instance_id: returnFromHandInstanceId,
    });
  },
  async ieNgReveal(gameId, instanceId, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/ie/ng/reveal${q}`, { instance_id: instanceId });
  },
  async ieNgTakeUnification(gameId, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/ie/ng/take-unification${q}`);
  },
  async ieIndustrialize(gameId) {
    return _request('POST', `/games/${gameId}/ie/industrialize`);
  },
  async ieAllianceResolution(gameId, reason) {
    return _request('POST', `/games/${gameId}/ie/alliance-resolution`, { reason });
  },
  async ieAllianceChoice(gameId, kind, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/ie/alliance-choice${q}`, { kind });
  },
  async ieLandBattle(gameId, att, dfn, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/ie/land-battle${q}`, { att, dfn });
  },
  async ieLandBattleView(gameId) {
    return _request('GET', `/games/${gameId}/ie/land-battle`);
  },
  async ieLandBattleDeclare(gameId, decl, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/ie/land-battle/declare${q}`, decl);
  },
  async ieLandBattleAnswer(gameId, body, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/ie/land-battle/answer${q}`, body);
  },
  async ieNavalBattle(gameId, body, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/ie/naval-battle${q}`, body);
  },
  async ieNavalView(gameId) {
    return _request('GET', `/games/${gameId}/ie/naval-battle`);
  },
  async ieNavalAnswer(gameId, body, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/ie/naval-battle/answer${q}`, body);
  },
  async ieNavalCancel(gameId, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/ie/naval-battle/cancel${q}`);
  },
  async ieLandBattleCancel(gameId, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/ie/land-battle/cancel${q}`);
  },
  async ieEffects(gameId) {
    return _request('GET', `/games/${gameId}/ie/effects`);
  },
  async ieSetEffect(gameId, key, on, power = null) {
    return _request('POST', `/games/${gameId}/ie/effects`, { key, on, power });
  },
  async ieCombatTech(gameId, tech) {
    return _request('POST', `/games/${gameId}/ie/combat-tech`, tech);
  },
  async ieEndPhaseSteps(gameId) {
    return _request('POST', `/games/${gameId}/ie/end-phase-steps`);
  },
  // IE-1: the sequence of play (castle/routers/ie_sequence.py)
  async ieSeq(gameId) {
    return _request('GET', `/games/${gameId}/ie/seq`);
  },
  async ieImpulseMenu(gameId, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('GET', `/games/${gameId}/ie/impulse/menu${q}`);
  },
  async ieAction(gameId, kind, args = {}, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/ie/action${q}`, { kind, args });
  },
  // IE-5a/5c: the war panel (castle/routers/ie_war.py, ie-war.js)
  async ieWarPanel(gameId, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('GET', `/games/${gameId}/ie/war/panel${q}`);
  },
  async ieWarDeclareTargets(gameId, defender, aim, beneficiary = null, faction = null) {
    const q = new URLSearchParams({ defender, aim });
    if (beneficiary) q.set('beneficiary', beneficiary);
    if (faction) q.set('faction', faction);
    return _request('GET', `/games/${gameId}/ie/war/declare-targets?${q}`);
  },
  async iePlaceMenu(gameId, place, faction = null) {      // IE-2b: the actions of one place (ie-influence.js)
    const q = `?place=${encodeURIComponent(place)}${faction ? `&faction=${encodeURIComponent(faction)}` : ''}`;
    return _request('GET', `/games/${gameId}/ie/place/menu${q}`);
  },
  // IE-2a: what the acting power may build at one place of the map (P1: the server's verdict)
  async iePlaceOptions(gameId, place, faction = null) {
    const q = `?place=${encodeURIComponent(place)}${faction ? `&faction=${encodeURIComponent(faction)}` : ''}`;
    return _request('GET', `/games/${gameId}/ie/place-options${q}`);
  },
  // The map's place panel in one request: moves, builds and influence of a place (ie-place.js)
  async iePlaceActions(gameId, place, faction = null) {
    const q = `?place=${encodeURIComponent(place)}${faction ? `&faction=${encodeURIComponent(faction)}` : ''}`;
    return _request('GET', `/games/${gameId}/ie/place/actions${q}`);
  },
  // IE-8: the VP breakdown and the moderator's "set the track" (castle/routers/ie_vp.py)
  async ieVpView(gameId) {
    return _request('GET', `/games/${gameId}/ie/vp`);
  },
  async ieVpApply(gameId) {
    return _request('POST', `/games/${gameId}/ie/vp/apply`);
  },
  // IE-4: a place's units and pacification, where picked units may go, the passages (ie-move.js)
  async ieMovePlace(gameId, place, faction = null) {
    const q = `?place=${encodeURIComponent(place)}${faction ? `&faction=${encodeURIComponent(faction)}` : ''}`;
    return _request('GET', `/games/${gameId}/ie/move/place${q}`);
  },
  async ieMoveTargets(gameId, { kind, from, picks, to = null }, faction = null) {
    const q = `?kind=${encodeURIComponent(kind)}&from=${encodeURIComponent(from)}&picks=${encodeURIComponent(JSON.stringify(picks))}`
      + `${to ? `&to=${encodeURIComponent(to)}` : ''}${faction ? `&faction=${encodeURIComponent(faction)}` : ''}`;
    return _request('GET', `/games/${gameId}/ie/move/targets${q}`);
  },
  // IE-7: the crisis and the Great War panel (ie-gw.js; castle/routers/ie_gw.py)
  async ieGwPanel(gameId, faction = null) {
    return _request('GET', `/games/${gameId}/ie/gw/panel${faction ? `?faction=${encodeURIComponent(faction)}` : ''}`);
  },
  // IE-5b: the war's maneuver on the map (ie-war-moves.js; castle/routers/ie_war_moves.py)
  async ieWar(gameId, faction = null) {
    return _request('GET', `/games/${gameId}/ie/war${faction ? `?faction=${encodeURIComponent(faction)}` : ''}`);
  },
  async ieWarPlace(gameId, place, faction = null) {
    const q = `?place=${encodeURIComponent(place)}${faction ? `&faction=${encodeURIComponent(faction)}` : ''}`;
    return _request('GET', `/games/${gameId}/ie/war/place${q}`);
  },
  async ieWarTargets(gameId, { kind, from, picks, to = null, by = null }, faction = null) {
    const q = `?kind=${encodeURIComponent(kind)}&from=${encodeURIComponent(from)}&picks=${encodeURIComponent(JSON.stringify(picks))}`
      + `${to ? `&to=${encodeURIComponent(to)}` : ''}${by ? `&for=${encodeURIComponent(by)}` : ''}${faction ? `&faction=${encodeURIComponent(faction)}` : ''}`;
    return _request('GET', `/games/${gameId}/ie/war/targets${q}`);
  },
  async iePassage(gameId) {
    return _request('GET', `/games/${gameId}/ie/passage`);
  },
  async iePassageAct(gameId, body, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/ie/passage${q}`, body);
  },
  async ieSeqSwitch(gameId, on = null, rules = null) {
    return _request('POST', `/games/${gameId}/ie/seq/switch`, { on, rules });
  },
  async ieMilitarism(gameId, kind, space = null, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/ie/militarism${q}`, { kind, space });
  },
  async ieAutoIndustrialization(gameId, on, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/ie/auto-industrialization${q}`, { on });
  },
  async ieIndustrialization(gameId, delta, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/ie/industrialization${q}`, { delta });
  },
  async ieChainAdd(gameId, cp, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/ie/chain/add${q}`, { cp });
  },
  async ieChainClear(gameId, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/ie/chain/clear${q}`);
  },
  async tmToggle(gameId, toggleName, value, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/tm/toggle/${toggleName}${q}`, { value });
  },
  async tmResolveMinor(gameId, body, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/tm/minors/resolve${q}`, body);
  },
  async iePrepDiscard(gameId, kind, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/ie/prep-discard${q}`, { kind });
  },
  async pipResolveMinor(gameId, body, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/pip/minors/resolve${q}`, body);
  },
  async tmEngagement(gameId, body, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/tm/engagement${q}`, body);
  },
  async tmHolyWar(gameId, trade = null) {
    return trade ? _request('POST', `/games/${gameId}/tm/holy-war`, trade) : _request('GET', `/games/${gameId}/tm/holy-war`);
  },
  async tmEngagementMine(gameId, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('GET', `/games/${gameId}/tm/engagement/mine${q}`);
  },
  async tmWindowConfig(gameId, faction) {
    return _request('GET', `/games/${gameId}/tm/window-config?faction=${encodeURIComponent(faction)}`);
  },
  async tmWindowConfigSet(gameId, faction, settings, conditions, combat = null) {
    const body = { settings, conditions };
    if (combat) body.combat = combat;
    return _request('POST', `/games/${gameId}/tm/window-config?faction=${encodeURIComponent(faction)}`, body);
  },
  async tmLastRoll(gameId) {
    return _request('GET', `/games/${gameId}/tm/last-roll`);
  },
  // the dice tray of the other games (IE): the same answer, each game's own rolls
  async lastRoll(gameId) {
    return _request('GET', `/games/${gameId}/last-roll`);
  },
  async tmBattleOrders(gameId, faction) {
    return _request('GET', `/games/${gameId}/tm/battle-orders?faction=${encodeURIComponent(faction)}`);
  },
  async tmBattleOrdersSet(gameId, faction, orders) {
    return _request('POST', `/games/${gameId}/tm/battle-orders?faction=${encodeURIComponent(faction)}`, { orders });
  },
  async tmAssault(gameId, body, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/tm/assault${q}`, body);
  },
  async tmPiracy(gameId, body, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/tm/piracy${q}`, body);
  },
  async tmFoundSettlement(gameId, body, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/tm/found-settlement${q}`, body);
  },
  async tmFoundOptions(gameId, colony, faction = null) {
    const q = new URLSearchParams({ colony });
    if (faction) q.set('faction', faction);
    return _request('GET', `/games/${gameId}/tm/found-settlement?${q}`);
  },
  async tmKemalBack(gameId, back, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/tm/kemal-back${q}`, { back });
  },
  async tmNaoPiracy(gameId, body, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/tm/nao-piracy${q}`, body);
  },
  async tmPlague(gameId, body, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/tm/plague${q}`, body);
  },
  async tmCp(gameId, body, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/tm/cp${q}`, body);
  },
  async tmEventCp(gameId, body, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/tm/event-cp${q}`, body);
  },
  async tmDismount(gameId, body, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/tm/dismount${q}`, body);
  },
  // Castles of Sand, 1110 set-up: keep one of the set's two cards
  async cosKeepOffer(gameId, keep, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/cos/keep-offer${q}`, { keep });
  },
  // Castles of Sand boards: place, move, flip, take off pieces (operations applied by the server)
  async cosBoard(gameId, ops, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/cos/board${q}`, { ops });
  },
  async cosTreasury(gameId, power, value, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/cos/treasury${q}`, { power, value });
  },
  // Castles of Sand, the year: bids, order picks, face-down Main Events, act/pass, interims
  async cosYear(gameId, body, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/cos/year${q}`, body);
  },
  async cosYearMine(gameId, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('GET', `/games/${gameId}/cos/year/mine${q}`);
  },
  // Castles of Sand: the game's dice (rolled by the server) and battles with secret tactics
  async cosDice(gameId, body, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/cos/dice${q}`, body);
  },
  async cosBattle(gameId, body, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/cos/battle${q}`, body);
  },
  // Castles of Sand: the Noble boards (games/cos/nobles.py)
  async cosNobles(gameId, ops, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/cos/nobles${q}`, { ops });
  },
  // Castles of Sand: a card's timer in Ongoing Events (left null: take it off)
  async cosTimer(gameId, instanceId, left, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/cos/timer${q}`, { instance_id: instanceId, left });
  },
  async cosBattleMine(gameId, faction = null, power = null) {
    const ps = new URLSearchParams();
    if (faction) ps.set('faction', faction);
    if (power) ps.set('power', power);
    const q = ps.toString() ? `?${ps}` : '';
    return _request('GET', `/games/${gameId}/cos/battle/mine${q}`);
  },
  // Castles of Sand: the hidden speed roll of a moving stack
  async cosMove(gameId, body, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/cos/move${q}`, body);
  },
  async cosMoveMine(gameId, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('GET', `/games/${gameId}/cos/move/mine${q}`);
  },
  // Castles of Sand: control read from the map, Local Trade, Harvest
  async cosControl(gameId) {
    return _request('GET', `/games/${gameId}/cos/control`);
  },
  async cosControlDo(gameId, body, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/cos/control${q}`, body);
  },
  // Castles of Sand: attrition rolled, wages and Foreign Trade charged or credited
  async cosUpkeep(gameId, body, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/cos/upkeep${q}`, body);
  },
  // Castles of Sand: VP on each power's tracks, scored by the server
  async cosVp(gameId) {
    return _request('GET', `/games/${gameId}/cos/vp`);
  },
  async cosVpSet(gameId, body, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/cos/vp${q}`, body);
  },
  async cosRelations(gameId, ops, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/cos/relations${q}`, { ops });
  },
  async cosRelationsResolve(gameId, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/cos/relations/resolve${q}`);
  },
  async cosRelationsBoard(gameId) {
    return _request('GET', `/games/${gameId}/cos/relations/board`);
  },
  async cosRelationsEffects(gameId, a, b) {
    return _request('GET', `/games/${gameId}/cos/relations/effects?a=${encodeURIComponent(a)}&b=${encodeURIComponent(b)}`);
  },
  async tmActions(gameId, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('GET', `/games/${gameId}/tm/actions${q}`);
  },
  async tmAction(gameId, body, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/tm/actions${q}`, body);
  },
  async tmActionUndo(gameId, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/tm/actions/undo${q}`, {});
  },
  async tmBarcelona(gameId, body, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/tm/barcelona${q}`, body || {});
  },
  async tmSenlis(gameId, body, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/tm/senlis${q}`, body || {});
  },
  async tmSpainExtendOptions(gameId, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('GET', `/games/${gameId}/tm/spain-extend${q}`);
  },
  async tmSpainExtend(gameId, body, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/tm/spain-extend${q}`, body || {});
  },
  async tmPapacyWar(gameId, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/tm/papacy-war${q}`, {});
  },
  async tmEvent(gameId, body) {
    return _request('POST', `/games/${gameId}/tm/event`, body);
  },
  async tmForeignWar(gameId, body, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/tm/foreign-war${q}`, body);
  },
  async tmForeignWarDeploy(gameId, box) {
    return _request('POST', `/games/${gameId}/tm/foreign-war/deploy`, { box });
  },
  async tmSiegeBegin(gameId, body, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/tm/siege-begin${q}`, body);
  },
  async tmPortRetreat(gameId, body, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/tm/port-retreat${q}`, body);
  },
  async tmSiegeRetreat(gameId, body, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/tm/siege-retreat${q}`, body);
  },
  async tmMoveTargets(gameId, from, picks, faction = null) {
    const q = new URLSearchParams({ from, picks: JSON.stringify(picks || []) });
    if (faction) q.set('faction', faction);
    return _request('GET', `/games/${gameId}/tm/move-targets?${q}`);
  },
  // The odds of a fight (backend games/tm/odds.py): of the one being resolved, of an assault or a foreign war not yet begun
  async tmOdds(gameId, assault = null, faction = null) {
    const q = new URLSearchParams();
    if (assault) {
      q.set('space', assault.space); q.set('picks', JSON.stringify(assault.picks || []));
      if (Object.keys(assault.dismount || {}).length) q.set('dismount', JSON.stringify(assault.dismount));
      if (assault.card) q.set('card', assault.card);
      if (faction) q.set('faction', faction);
    }
    return _request('GET', `/games/${gameId}/tm/odds${assault ? `?${q}` : ''}`);
  },
  // of the fight a move not yet made would start, with every way it can end up
  async tmMoveOdds(gameId, from, to, picks, faction = null) {
    const q = new URLSearchParams({ from, to, picks: JSON.stringify(picks || []) });
    if (faction) q.set('faction', faction);
    return _request('GET', `/games/${gameId}/tm/odds?${q}`);
  },
  async tmMove(gameId, body, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/tm/move${q}`, body);
  },
  async tmWeddings(gameId, body, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/tm/weddings${q}`, body);
  },
  async tmCartography(gameId, body, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/tm/cartography${q}`, body);
  },
  async tmCombat(gameId, body) {
    return _request('POST', `/games/${gameId}/tm/combat`, body);
  },
  async tmReplacements(gameId, faction = null) {
    return _request('GET', `/games/${gameId}/tm/replacements${faction ? `?faction=${encodeURIComponent(faction)}` : ''}`);
  },
  async tmReplacementsSubmit(gameId, faction, picks) {
    return _request('POST', `/games/${gameId}/tm/replacements`, { faction, picks });
  },
  async tmResources(gameId) {
    return _request('GET', `/games/${gameId}/tm/resources`);
  },
  async tmResourcesRoll(gameId, key, opts) {
    return _request('POST', `/games/${gameId}/tm/resources/roll`, { key, opts: opts || {} });
  },
  async tmResourcesAssign(gameId, key, assign) {
    return _request('POST', `/games/${gameId}/tm/resources/assign`, { key, assign });
  },
  async tmNsImprovements(gameId, n) {
    return _request('POST', `/games/${gameId}/tm/ns-improvements`, { n });
  },
  async tmPilot(gameId, forPlayer) {
    return _request('POST', `/games/${gameId}/tm/pilot`, { for_player: forPlayer });
  },
  async tmResourcesByHand(gameId, key) {
    return _request('POST', `/games/${gameId}/tm/resources/by-hand`, { key });
  },
  async tmVictoryRevert(gameId) {
    return _request('POST', `/games/${gameId}/tm/victory/revert`, {});
  },
  async tmNasridChoice(gameId, value) {
    return _request('POST', `/games/${gameId}/tm/nasrid-surrender-choice`, { value });
  },
  async tmNasridEvacuation(gameId, key) {
    return _request('POST', `/games/${gameId}/tm/nasrid-evacuation`, { key });
  },
  async tmApplyForcedEvents(gameId, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/tm/apply-forced-events${q}`);
  },
  async tmBoabdilDecide(gameId, decision, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/tm/boabdil${q}`, { decision });
  },
  async tmGetHeadlines(gameId) {
    return _request('GET', `/games/${gameId}/tm/headlines`);
  },
  async tmSubmitHeadlines(gameId, headlineId, supportId, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/tm/headlines/submit${q}`, {
      headline_card_instance_id: headlineId,
      support_card_instance_id: supportId,
    });
  },
  async tmPlayCurrentHeadline(gameId, notes = '') {
    return _request('POST', `/games/${gameId}/tm/headlines/play-current`, { notes });
  },
  async tmEndHeadlineImpulse(gameId) {
    return _request('POST', `/games/${gameId}/tm/headlines/end-impulse`, {});
  },
  async tmPickMinorPower(gameId, body) {
    // body: { minor_power, player, delta: 1 | -1 } or { skip: true }
    return _request('POST', `/games/${gameId}/tm/headlines/pick-minor-power`, body);
  },
  async tmSkipHeadlines(gameId) {
    return _request('POST', `/games/${gameId}/tm/headlines/skip`, {});
  },
  async tmHeadlinesAdminTradeoff(gameId, accept) {
    return _request('POST', `/games/${gameId}/tm/headlines/admin-tradeoff`, { accept });
  },
  async tm090RulerFallsIll(gameId, instanceId, targetFaction, faction = null, notes = '') {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/events/tm-090${q}`, {
      instance_id: instanceId, target_faction: targetFaction, notes,
    });
  },
  async tmEspionage(gameId, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('GET', `/games/${gameId}/tm/espionage${q}`);
  },
  async tmEspionageAct(gameId, what, body, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/tm/espionage/${what}${q}`, body || {});
  },
  async tmSpring(gameId, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('GET', `/games/${gameId}/tm/spring${q}`);
  },
  async tmSpringAct(gameId, what, body, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/tm/spring/${what}${q}`, body || {});
  },
  async tmDiplomacy(gameId, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('GET', `/games/${gameId}/tm/diplomacy${q}`);
  },
  async tmDiplomacyAct(gameId, what, body, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/tm/diplomacy/${what}${q}`, body || {});
  },
  async tmResponseConfig(gameId, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('GET', `/games/${gameId}/tm/response-config${q}`);
  },
  async tmSetResponseConfig(gameId, mode, targets, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/tm/response-config${q}`, { mode, targets });
  },
  async witchcraftResponse(gameId, use, faction) {
    return _request('POST', `/games/${gameId}/events/witchcraft-response`, { use, faction });
  },
  async tmConditionalSuccession(gameId, decision, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/tm/conditional-succession${q}`, { decision });
  },
  // ── Colonies / Caravans (TM) ────────────────────────────────────────────────
  async tmDrawCpResource(gameId, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/tm/draw-cp-resource${q}`);
  },
  async tmDrawNavalToLoot(gameId, faction = null, container = null) {
    const params = new URLSearchParams();
    if (faction) params.set('faction', faction);
    if (container != null) params.set('container', String(container));
    const q = params.toString() ? `?${params.toString()}` : '';
    return _request('POST', `/games/${gameId}/tm/draw-naval-to-loot${q}`);
  },
  async tmGetColonies(gameId, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('GET', `/games/${gameId}/tm/colonies${q}`);
  },
  // The resources as this user may see them: his own face up, the rest face down
  async tmColonyFaces(gameId) { return _request('GET', `/games/${gameId}/tm/colonies/faces`); },
  async tmSetColonyOwner(gameId, colony, owner, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/tm/colonies/${colony}/owner${q}`, { owner });
  },
  async tmRefillColony(gameId, colony, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/tm/colonies/${colony}/refill${q}`);
  },
  async tmColonyTakeToHand(gameId, colony, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/tm/colonies/${colony}/take-to-hand${q}`);
  },
  async tmColonyDiscard(gameId, colony, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/tm/colonies/${colony}/discard${q}`);
  },
  async tmColonySendToLoot(gameId, colony, targetFaction, container = null, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/tm/colonies/${colony}/send-to-loot${q}`,
      { target_faction: targetFaction, container });
  },
  async tmColonySendToHand(gameId, colony, targetFaction, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/tm/colonies/${colony}/send-to-hand${q}`,
      { target_faction: targetFaction });
  },
  async tmOceanRandomToHand(gameId, ocean, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/tm/colonies/ocean/${ocean}/random-to-hand${q}`);
  },
  async tmOceanRandomDiscard(gameId, ocean, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/tm/colonies/ocean/${ocean}/random-discard${q}`);
  },
  async tmOceanRandomToLoot(gameId, ocean, targetFaction, faction = null, container = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/tm/colonies/ocean/${ocean}/random-to-loot${q}`,
      { target_faction: targetFaction, container });
  },
  async giveCard(gameId, toFaction, cardInstanceId = null, isRandom = false, fromFaction = null, deckType = null, notes = '') {
    const body = { to_faction: toFaction, random: isRandom, card_instance_id: cardInstanceId };
    if (fromFaction) body.from_faction = fromFaction;
    if (deckType)    body.deck_type    = deckType;
    if (notes)       body.notes        = notes;
    return _request('POST', `/games/${gameId}/cards/give`, body);
  },
  async discardFromHand(gameId, instanceId, notes = '') {
    const q = notes ? '?notes=' + encodeURIComponent(notes) : '';
    return _request('POST', `/games/${gameId}/cards/${instanceId}/discard-hand${q}`);
  },
  async retrieveFromDiscard(gameId, instanceId, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/cards/${instanceId}/retrieve${q}`);
  },
  async returnCardToDeck(gameId, instanceId, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/cards/${instanceId}/return-to-deck${q}`);
  },
  async secretDiscardHC(gameId, instanceId) {
    return _request('POST', `/games/${gameId}/cards/${instanceId}/secret-discard`);
  },
  async randomDiscard(gameId, deckType = 'main', faction = null, excludeMandatory = false) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/cards/random-discard${q}`, { deck_type: deckType, exclude_mandatory: excludeMandatory });
  },
  async showCard(gameId, instanceId, toFaction, faction = null, notes = '') {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/cards/${instanceId}/show${q}`, { to_faction: toFaction, notes });
  },
  async showHand(gameId, toFaction, faction = null, notes = '') {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/show-hand${q}`, { to_faction: toFaction, notes });
  },
  // PIP: reveal the whole hand to the whole table in one action.
  async showHandPublic(gameId, faction = null, notes = '') {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/show-hand-public${q}`, { notes });
  },
  async getShownToMe(gameId, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('GET', `/games/${gameId}/shown-to-me${q}`);
  },
  // Who saw what: a player's own shows (faction given), or every show for the
  // moderator / an administrator not playing in the game (no faction).
  async listClientEvents(gameId = null, kind = null) {
    const q = new URLSearchParams();
    if (gameId != null) q.set('game_id', gameId);
    if (kind) q.set('kind', kind);
    return _request('GET', `/admin/client-events${q.toString() ? '?' + q : ''}`);
  },
  async getShownCards(gameId, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('GET', `/games/${gameId}/shown-cards${q}`);
  },
  async deleteGame(gameId)   { return _request('DELETE', `/games/${gameId}`); },
  async renameGame(gameId, name) { return _request('PATCH', `/games/${gameId}/rename`, { name }); },

  async listDeletedGames(days = 30) { return _request('GET', `/admin/deleted-games?days=${days}`); },
  async restoreDeletedGame(gameId)  { return _request('POST', `/admin/deleted-games/${gameId}/restore`); },
  async setHREPreference(gameId, preference) {
    return _request('POST', `/games/${gameId}/hre-preference`, { preference });
  },
  async revealHREPreference(gameId) {
    return _request('POST', `/games/${gameId}/hre-preference/reveal`);
  },

  async getPortugueseBoardTreasures(gameId) {
    return _request('GET', `/games/${gameId}/board-treasures/pt`);
  },
  async stealFromPortugueseBoardToHand(gameId, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/board-portuguese/steal${q}`);
  },
  async stealFromPortugueseBoardToLoot(gameId, faction = null, container = null) {
    const params = new URLSearchParams();
    if (faction) params.set('faction', faction);
    if (container != null) params.set('container', String(container));
    const q = params.toString() ? `?${params.toString()}` : '';
    return _request('POST', `/games/${gameId}/board-portuguese/steal-to-loot${q}`);
  },
  async discardFromPortugueseBoard(gameId, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/board-portuguese/discard${q}`);
  },
  async fillPortugueseBoard(gameId, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/board-portuguese/fill${q}`);
  },

  async getStoredLootCounts(gameId)       { return _request('GET', `/games/${gameId}/stored-loot-counts`); },
  async takeLootToHand(gameId, instanceId, faction = null)  {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/stored-loot/${instanceId}/take-to-hand${q}`);
  },
  async discardFromLoot(gameId, instanceId, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/stored-loot/${instanceId}/discard${q}`);
  },
  async moveLootToFaction(gameId, instanceId, toFaction, toContainer, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/stored-loot/${instanceId}/move-to-faction${q}`,
      { to_faction: toFaction, to_container: toContainer });
  },
  async getStoredLoot(gameId, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('GET', `/games/${gameId}/stored-loot${q}`);
  },
  async getVqLootCaptains(gameId) {
    return _request('GET', `/games/${gameId}/vq/loot-captains`);
  },
  async setLootCaptains(gameId, names, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('PUT', `/games/${gameId}/vq/loot-captains${q}`, { names });
  },
  async protectSpainTreasure(gameId, instanceId) {
    return _request('POST', `/games/${gameId}/spain-board/protect`, { instance_id: instanceId });
  },
  async unprotectSpainTreasure(gameId, instanceId) {
    return _request('POST', `/games/${gameId}/spain-board/unprotect`, { instance_id: instanceId });
  },
  async distributeSpainBoard(gameId, targetFaction, container = null) {
    return _request('POST', `/games/${gameId}/spain-board/distribute`,
      { target_faction: targetFaction, container });
  },
  async takeRandomFromSpainBoard(gameId) {
    return _request('POST', `/games/${gameId}/spain-board/take-random`);
  },

  async getBoardTreasures(gameId, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('GET', `/games/${gameId}/board-treasures${q}`);
  },
  async takeTreasureToHand(gameId, instanceId, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/cards/${instanceId}/take-to-hand${q}`);
  },
  async addTreasureToBoard(gameId) {
    return _request('POST', `/games/${gameId}/board/add-treasure`);
  },

  // deckPosition: 'top' (drawn next: a mistaken draw undone) | 'bottom' | null
  async moveCard(gameId, instanceId, targetState, targetFaction = null, container = null, deckPosition = null) {
    return _request('POST', `/games/${gameId}/admin/move-card`, {
      instance_id: instanceId, target_state: targetState, target_faction: targetFaction, container,
      ...(deckPosition ? { deck_position: deckPosition } : {}),
    });
  },
  async modPending(gameId) {
    return _request('GET', `/games/${gameId}/mod/pending`);
  },
  async modClearPending(gameId, key, reason = '') {
    return _request('POST', `/games/${gameId}/mod/clear-pending`, { key, reason });
  },
  async takeSnapshot(gameId) {
    return _request('POST', `/games/${gameId}/admin/snapshot`);
  },
  async repairSetup(gameId, apply = false) {
    return _request('POST', `/games/${gameId}/admin/repair-setup?apply=${apply ? 'true' : 'false'}`);
  },
  async reshuffleDeck(gameId, deckType = null) {
    const q = deckType ? `?deck_type=${encodeURIComponent(deckType)}` : '';
    return _request('POST', `/games/${gameId}/admin/reshuffle${q}`);
  },

  // ── VQ-063 Nostradamus' Prophecies ──────────────────────────────────────────
  async nostradamusStart(gameId, instanceId, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/events/nostradamus/start${q}`, { instance_id: instanceId });
  },
  async nostradamusGetPreview(gameId, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('GET', `/games/${gameId}/events/nostradamus/preview${q}`);
  },
  async nostradamusPick(gameId, cardInstanceId, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/events/nostradamus/pick${q}`, { card_instance_id: cardInstanceId });
  },

  // ── VQ-086 Polish Royal Election ─────────────────────────────────────────────
  async polishElectionStart(gameId, instanceId, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/events/polish-election/start${q}`, { instance_id: instanceId });
  },
  async polishElectionSubmit(gameId, cardInstanceId, faction = null) {
    const q = faction ? `?faction=${encodeURIComponent(faction)}` : '';
    return _request('POST', `/games/${gameId}/events/polish-election/submit${q}`, { card_instance_id: cardInstanceId ?? null });
  },
  async getPolishElectionStatus(gameId) {
    return _request('GET', `/games/${gameId}/events/polish-election/status`);
  },

  async listCards(gameType) { return _request('GET', `/cards?game_type=${gameType}`); },
  async importCards(gameTypeCode, file) {
    const form = new FormData();
    form.append('game_type_code', gameTypeCode);
    form.append('file', file);
    const token = _getToken();
    const res = await fetch(`${API_BASE}/admin/cards/import`, {
      method: 'POST',
      credentials: 'include',
      headers: token ? { Authorization: `Bearer ${token}` } : {},
      body: form,
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw Object.assign(new Error(data.detail || 'Import failed'), { status: res.status });
    return data;
  },
  async getHomeCards(gameId) {
    return _request('GET', `/games/${gameId}/home-cards`);
  },
  async deleteCard(gameType, naturalId, force = false) {
    return _request('DELETE', `/admin/cards/${encodeURIComponent(gameType)}/${encodeURIComponent(naturalId)}${force ? '?force=true' : ''}`);
  },

  // ── Diplomacy ──────────────────────────────────────────────────────────────
  async getDiplomacy(gameId)                  { return _request('GET',  `/games/${gameId}/diplomacy`); },
  // `faction`: the moderator acting for that player (castle/acting.py); null otherwise
  async diplomacyPropose(gameId, payload, faction = null) {
    return _request('POST', `/games/${gameId}/diplomacy/propose${_fq(faction)}`, payload);
  },
  async diplomacyRespond(gameId, proposalId, accept, faction = null) {
    return _request('POST', `/games/${gameId}/diplomacy/proposals/${proposalId}/respond${_fq(faction)}`, { accept });
  },
  // TM: the Negotiation Segment, Ready when done (games/tm/negotiation.py)
  async tmNegotiation(gameId)              { return _request('GET', `/games/${gameId}/diplomacy/negotiation`); },
  async tmNegotiationReady(gameId, faction, ready = true) {
    return _request('POST', `/games/${gameId}/diplomacy/ready${_fq(faction)}`, { faction, ready });
  },
  async tmNegotiationModerate(gameId, body) { return _request('POST', `/games/${gameId}/diplomacy/negotiation`, body); },
  async moderatorClocks(gameId)            { return _request('GET', `/games/${gameId}/moderator/clocks`); },
  async diplomacyEndRound(gameId, faction = null) {
    return _request('POST', `/games/${gameId}/diplomacy/end-round${_fq(faction)}`);
  },
  // frm: the moderator adds a deal between any two players; else, from who announces now
  async tmDealOptions(gameId, to, frm = null) { return _request('GET',  `/games/${gameId}/diplomacy/tm-deal-options?to=${encodeURIComponent(to)}${frm ? `&frm=${encodeURIComponent(frm)}` : ''}`); },
  async diplomacyModEdit(gameId, proposalId, text) {
    return _request('PATCH', `/games/${gameId}/diplomacy/proposals/${proposalId}`, { text });
  },
  async diplomacyModAdd(gameId, payload)      { return _request('POST', `/games/${gameId}/diplomacy/mod-add`, payload); },
};

export { CastleAPI, _saveToken, _clearToken, onMutation, onStale, CLIENT_VERSION, reportClientEvent, beginDraw, writesOf, setGate, onTrouble };
