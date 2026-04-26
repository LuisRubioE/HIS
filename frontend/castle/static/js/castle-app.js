import { CastleAPI } from './castle-api.js?v=3';

// ── State ─────────────────────────────────────────────────────────────────
let currentUser = null;
let currentGameId = null;

// ── Bootstrap ─────────────────────────────────────────────────────────────
document.addEventListener('DOMContentLoaded', async () => {
  await boot();
});

async function boot() {
  try {
    currentUser = await CastleAPI.me();
    showApp();
    navigateTo('games');
  } catch (e) {
    if (e.status === 401) {
      showScreen('auth');
    } else {
      showScreen('auth');
      console.error('Boot error', e);
    }
  }
}

// ── Auth ───────────────────────────────────────────────────────────────────
qs('#login-form').addEventListener('submit', async (e) => {
  e.preventDefault();
  clearError('login-error');
  const email    = qs('#login-email').value.trim();
  const password = qs('#login-password').value;
  try {
    await CastleAPI.login(email, password);
    currentUser = await CastleAPI.me();
    showApp();
    navigateTo('games');
  } catch (err) {
    showError('login-error', err.message);
  }
});

qs('#logout-btn').addEventListener('click', async () => {
  await CastleAPI.logout();
  currentUser = null;
  qs('#login-email').value = '';
  qs('#login-password').value = '';
  qs('#app-shell').hidden = true;
  qs('#screen-auth').hidden = false;
});

// ── Navigation ─────────────────────────────────────────────────────────────
qs('#nav-games').addEventListener('click',    () => navigateTo('games'));
qs('#nav-new-game').addEventListener('click', () => navigateTo('new-game'));

async function navigateTo(screen) {
  qs('#nav-games').classList.toggle('active', screen === 'games');
  qs('#nav-new-game').classList.toggle('active', screen === 'new-game');

  if (screen === 'games') {
    showScreen('games');
    await loadGamesList();
  } else if (screen === 'new-game') {
    showScreen('new-game');
  } else if (screen === 'game') {
    showScreen('game');
    await loadGameDetail(currentGameId);
  }
}

// ── Games list ─────────────────────────────────────────────────────────────
async function loadGamesList() {
  const list = qs('#games-list');
  list.innerHTML = '<p style="color:var(--text-muted)">Loading…</p>';
  try {
    const games = await CastleAPI.listGames();
    if (!games.length) {
      list.innerHTML = '<p style="color:var(--text-muted)">No games yet. Create one!</p>';
      return;
    }
    list.innerHTML = '';
    for (const g of games) {
      const row = document.createElement('div');
      row.className = 'game-row';
      row.innerHTML = `
        <div>
          <span class="badge badge-${g.status}">${g.status}</span>
        </div>
        <div class="game-name">${esc(g.name)}</div>
        <div class="game-meta">${esc(g.game_type_code.toUpperCase())} · Turn ${g.current_turn}</div>
        <div class="game-meta">${g.players.length} players</div>
      `;
      row.addEventListener('click', () => {
        currentGameId = g.id;
        navigateTo('game');
      });
      list.appendChild(row);
    }
  } catch (err) {
    list.innerHTML = `<p style="color:var(--accent)">${esc(err.message)}</p>`;
  }
}

// ── Game detail ────────────────────────────────────────────────────────────
async function loadGameDetail(gameId) {
  const title = qs('#game-detail-title');
  title.textContent = 'Loading…';

  try {
    const [game, log] = await Promise.all([
      CastleAPI.getGame(gameId),
      CastleAPI.getLog(gameId),
    ]);

    title.textContent = game.name;
    qs('#game-detail-meta').textContent =
      `${game.game_type_code.toUpperCase()} · Turn ${game.current_turn} · ${game.status}`;

    // Players table
    const tbody = qs('#players-tbody');
    tbody.innerHTML = '';
    for (const p of game.players) {
      const tr = document.createElement('tr');
      tr.innerHTML = `
        <td>${esc(p.faction || '—')}</td>
        <td>${esc(String(p.user_id))}</td>
        <td><span class="badge badge-${p.status}">${p.status}</span></td>
        <td>${p.current_vp}</td>
        <td>${p.cards_next_turn}</td>
      `;
      tbody.appendChild(tr);
    }

    // Action log
    renderLog(log);

  } catch (err) {
    title.textContent = 'Error';
    qs('#game-detail-meta').textContent = err.message;
  }
}

function renderLog(entries) {
  const list = qs('#log-list');
  list.innerHTML = '';
  if (!entries.length) {
    list.innerHTML = '<p style="color:var(--text-muted);font-size:0.85rem">No actions yet.</p>';
    return;
  }
  for (const e of entries) {
    const div = document.createElement('div');
    div.className = 'log-entry';
    const ts = new Date(e.created_at).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
    const dataStr = Object.keys(e.action_data).length
      ? ' · ' + JSON.stringify(e.action_data)
      : '';
    div.innerHTML = `
      <span class="log-seq">#${e.sequence_number}</span>
      <span class="log-user">${esc(e.user_name)}</span>
      <span class="log-type">${esc(e.action_type)}</span>
      <span style="color:var(--text-muted);font-size:0.8rem">${esc(dataStr)}</span>
      <span class="log-time">${ts}</span>
    `;
    list.appendChild(div);
  }
}

// Log action form
qs('#log-action-form').addEventListener('submit', async (e) => {
  e.preventDefault();
  const typeInput = qs('#action-type-input');
  const dataInput = qs('#action-data-input');
  const actionType = typeInput.value.trim();
  if (!actionType) return;

  let actionData = {};
  try {
    if (dataInput.value.trim()) actionData = JSON.parse(dataInput.value.trim());
  } catch {
    showError('action-error', 'action_data must be valid JSON');
    return;
  }

  clearError('action-error');
  try {
    await CastleAPI.logAction(currentGameId, { action_type: actionType, action_data: actionData });
    typeInput.value = '';
    dataInput.value = '';
    const log = await CastleAPI.getLog(currentGameId);
    renderLog(log);
  } catch (err) {
    showError('action-error', err.message);
  }
});

qs('#back-to-games').addEventListener('click', () => navigateTo('games'));

// ── New game form ──────────────────────────────────────────────────────────
qs('#new-game-form').addEventListener('submit', async (e) => {
  e.preventDefault();
  clearError('new-game-error');
  const name     = qs('#game-name').value.trim();
  const gameType = qs('#game-type').value;
  const maxTurns = parseInt(qs('#max-turns').value) || null;

  // player IDs: comma-separated
  const rawIds = qs('#player-ids').value.trim();
  const playerIds = rawIds
    ? rawIds.split(',').map(s => parseInt(s.trim())).filter(Boolean)
    : [];

  try {
    const game = await CastleAPI.createGame({ game_type_code: gameType, name, max_turns: maxTurns, player_ids: playerIds });
    currentGameId = game.id;
    qs('#new-game-form').reset();
    navigateTo('game');
  } catch (err) {
    showError('new-game-error', err.message);
  }
});

qs('#cancel-new-game').addEventListener('click', () => navigateTo('games'));

// ── Helpers ────────────────────────────────────────────────────────────────
function showApp() {
  qs('#screen-auth').hidden = true;
  qs('#app-shell').hidden = false;
  qs('#user-display').textContent = currentUser.display_name;
}

function showScreen(name) {
  for (const s of ['games', 'game', 'new-game']) {
    qs(`#screen-${s}`).hidden = (s !== name);
  }
}

function showError(id, msg) { qs(`#${id}`).textContent = msg; }
function clearError(id)     { qs(`#${id}`).textContent = ''; }
function qs(sel)             { return document.querySelector(sel); }
function esc(str)            {
  return String(str)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}
