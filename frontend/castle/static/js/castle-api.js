/**
 * CASTLE API client.
 *
 * Tries to use the HIS SSO cookie first (set by hereistand.app login).
 * Falls back to a Bearer token stored in sessionStorage/localStorage.
 */

const API_BASE = '/api/castle';
const TOKEN_KEY = 'castle_token';

function _getToken() {
  return sessionStorage.getItem(TOKEN_KEY) || localStorage.getItem(TOKEN_KEY) || '';
}

function _saveToken(token) {
  localStorage.setItem(TOKEN_KEY, token);
}

function _clearToken() {
  sessionStorage.removeItem(TOKEN_KEY);
  localStorage.removeItem(TOKEN_KEY);
}

async function _request(method, path, body = null) {
  const headers = { 'Content-Type': 'application/json' };
  const token = _getToken();
  if (token) headers['Authorization'] = `Bearer ${token}`;

  const opts = { method, headers, credentials: 'include' /* sends cookies */ };
  if (body !== null) opts.body = JSON.stringify(body);

  const res = await fetch(`${API_BASE}${path}`, opts);
  if (res.status === 204) return null;

  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw Object.assign(new Error(data.detail || 'Request failed'), { status: res.status });
  return data;
}

const CastleAPI = {
  // Auth
  async me()                    { return _request('GET', '/me'); },
  async login(email, password) {
    const res = await fetch('/api/auth/login', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      credentials: 'include',
      body: JSON.stringify({ email, password }),
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      throw new Error(err.detail || 'Login failed');
    }
    const data = await res.json();
    _saveToken(data.access_token);
    return data;
  },
  async logout() {
    _clearToken();
    // Expire the HttpOnly SSO cookie server-side (JS cannot touch it directly)
    await fetch('/api/auth/logout', { method: 'POST', credentials: 'include' }).catch(() => {});
  },

  // Games
  async listGames()             { return _request('GET', '/games'); },
  async getGame(id)             { return _request('GET', `/games/${id}`); },
  async createGame(payload)     { return _request('POST', '/games', payload); },
  async getLog(gameId)          { return _request('GET', `/games/${gameId}/log`); },
  async logAction(gameId, payload) {
    return _request('POST', `/games/${gameId}/actions`, payload);
  },

  // Gameplay
  async startGame(gameId)       { return _request('POST', `/games/${gameId}/start`); },
  async getHand(gameId)         { return _request('GET', `/games/${gameId}/hand`); },
  async getDeckState(gameId)    { return _request('GET', `/games/${gameId}/deck-state`); },
  async drawCard(gameId, deckType = 'main') {
    return _request('POST', `/games/${gameId}/draw`, { deck_type: deckType });
  },
  async playCard(gameId, instanceId, playType, notes = '') {
    return _request('POST', `/games/${gameId}/cards/${instanceId}/play`, {
      play_type: playType, notes,
    });
  },
  async endTurn(gameId)         { return _request('POST', `/games/${gameId}/end-turn`); },

  // Cards catalogue
  async listCards(gameType)     { return _request('GET', `/cards?game_type=${gameType}`); },
  async importCards(gameTypeCode, file) {
    const form = new FormData();
    form.append('game_type_code', gameTypeCode);
    form.append('file', file);
    const headers = {};
    const token = _getToken();
    if (token) headers['Authorization'] = `Bearer ${token}`;
    const res = await fetch(`${API_BASE}/admin/cards/import`, {
      method: 'POST', headers, credentials: 'include', body: form,
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw Object.assign(new Error(data.detail || 'Import failed'), { status: res.status });
    return data;
  },
};

export { CastleAPI, _saveToken, _clearToken };
