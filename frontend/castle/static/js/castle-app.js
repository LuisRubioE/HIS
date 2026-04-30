import { CastleAPI } from './castle-api.js?v=4';

// ── State ─────────────────────────────────────────────────────────────────────
let currentUser = null;
let currentGameId = null;

// ── Bootstrap ─────────────────────────────────────────────────────────────────
document.addEventListener('DOMContentLoaded', async () => {
  try {
    currentUser = await CastleAPI.me();
    showApp();
    navigateTo('games');
  } catch (e) {
    qs('#screen-auth').hidden = false;
  }
});

// ── Auth ──────────────────────────────────────────────────────────────────────
qs('#login-form').addEventListener('submit', async (e) => {
  e.preventDefault();
  clearError('login-error');
  try {
    await CastleAPI.login(qs('#login-email').value.trim(), qs('#login-password').value);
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

// ── Navigation ────────────────────────────────────────────────────────────────
qs('#nav-games').addEventListener('click',    () => navigateTo('games'));
qs('#nav-new-game').addEventListener('click', () => navigateTo('new-game'));
qs('#nav-admin').addEventListener('click',    () => navigateTo('admin'));
qs('#back-to-games').addEventListener('click', () => navigateTo('games'));

const ALL_SCREENS = ['games', 'game', 'new-game', 'admin'];

async function navigateTo(screen) {
  ['games', 'new-game', 'admin'].forEach(s =>
    qs(`#nav-${s}`)?.classList.toggle('active', s === screen)
  );
  ALL_SCREENS.forEach(s => { qs(`#screen-${s}`).hidden = (s !== screen); });

  if (screen === 'games')    await loadGamesList();
  if (screen === 'game')     await loadGameDetail(currentGameId);
}

// ── Games list ────────────────────────────────────────────────────────────────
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
      const row = el('div', 'game-row');
      row.innerHTML = `
        <span class="badge badge-${g.status}">${g.status}</span>
        <span class="game-name">${esc(g.name)}</span>
        <span class="game-meta">${esc(g.game_type_code.toUpperCase())} · Turn ${g.current_turn}</span>
        <span class="game-meta">${g.players.length} players</span>`;
      row.addEventListener('click', () => { currentGameId = g.id; navigateTo('game'); });
      list.appendChild(row);
    }
  } catch (err) {
    list.innerHTML = `<p style="color:var(--accent)">${esc(err.message)}</p>`;
  }
}

// ── Game detail ───────────────────────────────────────────────────────────────
async function loadGameDetail(gameId) {
  qs('#game-detail-title').textContent = 'Loading…';
  qs('#game-setup-actions').hidden = true;
  qs('#game-active-controls').hidden = true;
  qs('#deck-state-section').hidden = true;
  qs('#hand-section').hidden = true;

  try {
    const game = await CastleAPI.getGame(gameId);
    qs('#game-detail-title').textContent = game.name;
    qs('#game-detail-meta').textContent =
      `${game.game_type_code.toUpperCase()} · Turn ${game.current_turn} · ${game.status}`;

    // Players table
    const tbody = qs('#players-tbody');
    tbody.innerHTML = '';
    const myPlayer = game.players.find(p => p.user_id === currentUser.id);
    for (const p of game.players) {
      const tr = document.createElement('tr');
      tr.innerHTML = `
        <td>${esc(p.faction || '—')}</td>
        <td>${p.user_id}${p.user_id === currentUser.id ? ' <em>(you)</em>' : ''}</td>
        <td><span class="badge badge-${p.status}">${p.status}</span></td>
        <td>${p.current_vp}</td>
        <td>${p.cards_next_turn}</td>
        <td>${p.passed_current_turn ? '✓' : '—'}</td>`;
      tbody.appendChild(tr);
    }

    // Status-specific controls
    if (game.status === 'setup') {
      const isCreator = game.created_by_id === currentUser.id;
      const isAdmin   = currentUser.role === 'admin';
      if (isCreator || isAdmin) qs('#game-setup-actions').hidden = false;
    }

    if (game.status === 'active') {
      qs('#game-active-controls').hidden = false;
      qs('#game-active-controls').style.display = 'flex';
      qs('#deck-state-section').hidden = false;
      qs('#hand-section').hidden = false;
      await Promise.all([loadHand(gameId), loadDeckState(gameId)]);
    }

    const log = await CastleAPI.getLog(gameId);
    renderLog(log);
  } catch (err) {
    qs('#game-detail-title').textContent = 'Error';
    qs('#game-detail-meta').textContent = err.message;
  }
}

// ── Hand ──────────────────────────────────────────────────────────────────────
async function loadHand(gameId) {
  try {
    const hand = await CastleAPI.getHand(gameId);
    renderHand(hand);
  } catch (err) {
    qs('#hand-list').innerHTML = `<p style="color:var(--accent)">${esc(err.message)}</p>`;
  }
}

function renderHand(cards) {
  const list = qs('#hand-list');
  list.innerHTML = '';
  if (!cards.length) {
    list.innerHTML = '<p style="color:var(--text-muted);font-size:.85rem">Hand is empty.</p>';
    return;
  }
  for (const inst of cards) {
    const c = inst.card;
    const isHome      = c.is_home_card;
    const isMandatory = c.mandatory_event;
    const tag = isHome ? '🏠 home' : isMandatory ? '⚠ mandatory' : '';

    const div = el('div', 'card hand-card');
    div.innerHTML = `
      <div style="display:flex;align-items:center;gap:.75rem;flex-wrap:wrap">
        <strong>${esc(c.name)}</strong>
        ${tag ? `<span class="badge badge-setup" style="font-size:.65rem">${tag}</span>` : ''}
        <span style="color:var(--text-muted);font-size:.8rem">${esc(c.deck_type)} · ops ${c.ops_value}${c.ops_value_headline != null ? ` / hl ${c.ops_value_headline}` : ''}</span>
        <span style="color:var(--accent);font-size:.7rem">${esc(c.card_natural_id)}</span>
      </div>
      ${c.description ? `<p style="font-size:.8rem;color:var(--text-muted);margin:.4rem 0 .6rem">${esc(c.description)}</p>` : ''}
      <div class="hand-card-actions" style="display:flex;gap:.5rem;margin-top:.5rem">
        <button class="btn-primary btn-sm play-event-btn" data-id="${inst.id}">Play as event</button>
        <button class="btn-secondary btn-sm play-ops-btn" data-id="${inst.id}" ${isMandatory ? 'disabled title="Must be played as event"' : ''}>Play as ops</button>
      </div>`;
    list.appendChild(div);
  }

  list.querySelectorAll('.play-event-btn').forEach(btn =>
    btn.addEventListener('click', () => doPlayCard(currentGameId, +btn.dataset.id, 'event'))
  );
  list.querySelectorAll('.play-ops-btn').forEach(btn =>
    btn.addEventListener('click', () => doPlayCard(currentGameId, +btn.dataset.id, 'ops'))
  );
}

async function doPlayCard(gameId, instanceId, playType) {
  clearError('game-action-error');
  try {
    await CastleAPI.playCard(gameId, instanceId, playType);
    await Promise.all([loadHand(gameId), loadDeckState(gameId)]);
    const log = await CastleAPI.getLog(gameId);
    renderLog(log);
  } catch (err) {
    showError('game-action-error', err.message);
  }
}

// ── Deck state ────────────────────────────────────────────────────────────────
async function loadDeckState(gameId) {
  try {
    const states = await CastleAPI.getDeckState(gameId);
    const grid = qs('#deck-state-grid');
    grid.innerHTML = '';
    for (const d of states) {
      const div = el('div', 'card');
      div.style.cssText = 'padding:.75rem 1rem;min-width:140px';
      div.innerHTML = `
        <div style="font-weight:700;margin-bottom:.4rem;text-transform:uppercase;font-size:.75rem;color:var(--text-muted)">${esc(d.deck_type)}</div>
        <div style="font-size:.82rem;line-height:1.7">
          📦 In deck: <strong>${d.in_deck}</strong><br>
          🤚 In hand: <strong>${d.in_hand}</strong><br>
          🗑 Discarded: <strong>${d.discarded}</strong><br>
          ❌ Removed: <strong>${d.removed}</strong>
        </div>`;
      grid.appendChild(div);
    }
  } catch { /* deck state is informational, silent fail ok */ }
}

// ── Game controls ─────────────────────────────────────────────────────────────
qs('#start-game-btn').addEventListener('click', async () => {
  clearError('start-game-error');
  try {
    await CastleAPI.startGame(currentGameId);
    await loadGameDetail(currentGameId);
  } catch (err) {
    showError('start-game-error', err.message);
  }
});

qs('#draw-card-btn').addEventListener('click', async () => {
  clearError('game-action-error');
  const deckType = qs('#draw-deck-select').value;
  try {
    await CastleAPI.drawCard(currentGameId, deckType);
    await Promise.all([loadHand(currentGameId), loadDeckState(currentGameId)]);
    const log = await CastleAPI.getLog(currentGameId);
    renderLog(log);
  } catch (err) {
    showError('game-action-error', err.message);
  }
});

qs('#end-turn-btn').addEventListener('click', async () => {
  clearError('game-action-error');
  try {
    const res = await CastleAPI.endTurn(currentGameId);
    if (res.game_status === 'completed') {
      await loadGameDetail(currentGameId);
    } else {
      await loadGameDetail(currentGameId);
    }
  } catch (err) {
    showError('game-action-error', err.message);
  }
});

// ── Action log ────────────────────────────────────────────────────────────────
function renderLog(entries) {
  const list = qs('#log-list');
  list.innerHTML = '';
  if (!entries.length) {
    list.innerHTML = '<p style="color:var(--text-muted);font-size:.85rem">No actions yet.</p>';
    return;
  }
  for (const e of [...entries].reverse()) {
    const div = el('div', 'log-entry');
    const ts  = new Date(e.created_at).toLocaleString([], { month:'short', day:'numeric', hour:'2-digit', minute:'2-digit' });
    const dataStr = Object.keys(e.action_data).length ? ' · ' + JSON.stringify(e.action_data) : '';
    div.innerHTML = `
      <span class="log-seq">#${e.sequence_number}</span>
      <span class="log-user">${esc(e.user_name)}</span>
      <span class="log-type">${esc(e.action_type)}</span>
      <span style="color:var(--text-muted);font-size:.78rem">${esc(dataStr)}</span>
      <span class="log-time">${ts}</span>`;
    list.appendChild(div);
  }
}

qs('#log-action-form').addEventListener('submit', async (e) => {
  e.preventDefault();
  clearError('action-error');
  const typeInput = qs('#action-type-input');
  const dataInput = qs('#action-data-input');
  let actionData = {};
  try { if (dataInput.value.trim()) actionData = JSON.parse(dataInput.value.trim()); }
  catch { showError('action-error', 'action_data must be valid JSON'); return; }
  try {
    await CastleAPI.logAction(currentGameId, { action_type: typeInput.value.trim(), action_data: actionData });
    typeInput.value = '';
    dataInput.value = '';
    renderLog(await CastleAPI.getLog(currentGameId));
  } catch (err) { showError('action-error', err.message); }
});

// ── New game form ─────────────────────────────────────────────────────────────
qs('#new-game-form').addEventListener('submit', async (e) => {
  e.preventDefault();
  clearError('new-game-error');
  const playerIds = qs('#player-ids').value.trim()
    ? qs('#player-ids').value.split(',').map(s => parseInt(s.trim())).filter(Boolean)
    : [];
  try {
    const game = await CastleAPI.createGame({
      game_type_code: qs('#game-type').value,
      name:           qs('#game-name').value.trim(),
      max_turns:      parseInt(qs('#max-turns').value) || null,
      player_ids:     playerIds,
    });
    currentGameId = game.id;
    qs('#new-game-form').reset();
    navigateTo('game');
  } catch (err) { showError('new-game-error', err.message); }
});

qs('#cancel-new-game').addEventListener('click', () => navigateTo('games'));

// ── Admin: CSV import ─────────────────────────────────────────────────────────
qs('#import-cards-form').addEventListener('submit', async (e) => {
  e.preventDefault();
  clearError('import-error');
  qs('#import-result').textContent = '';
  const file = qs('#import-file').files[0];
  if (!file) { showError('import-error', 'Select a CSV file first'); return; }
  try {
    const res = await CastleAPI.importCards(qs('#import-game-type').value, file);
    qs('#import-result').innerHTML =
      `✓ Added: <strong>${res.added}</strong> · Updated: <strong>${res.updated}</strong>` +
      (res.errors.length ? `<br><span style="color:var(--accent)">Errors:<br>${res.errors.map(esc).join('<br>')}</span>` : '');
    qs('#import-file').value = '';
  } catch (err) { showError('import-error', err.message); }
});

// ── App shell helpers ─────────────────────────────────────────────────────────
function showApp() {
  qs('#screen-auth').hidden = true;
  qs('#app-shell').hidden   = false;
  qs('#user-display').textContent = currentUser.display_name;
  if (currentUser.role === 'admin') qs('#nav-admin').hidden = false;
}

// ── Utilities ─────────────────────────────────────────────────────────────────
function showError(id, msg) { qs(`#${id}`).textContent = msg; }
function clearError(id)     { qs(`#${id}`).textContent = ''; }
function qs(sel)             { return document.querySelector(sel); }
function el(tag, cls)        { const e = document.createElement(tag); if (cls) e.className = cls; return e; }
function esc(str) {
  return String(str ?? '')
    .replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');
}
