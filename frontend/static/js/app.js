/* ============================================================
   Here I Stand – Main SPA controller
   ============================================================ */

const FACTIONS = ["ottoman", "hapsburg", "england", "france", "papacy", "protestant"];
const FACTION_NAMES = {
  ottoman: "Ottoman Empire",
  hapsburg: "Hapsburg",
  england: "England",
  france: "France",
  papacy: "Papacy",
  protestant: "Protestants",
};

const COUNTRIES = [
  ["AR","Argentina"],["AU","Australia"],["AT","Austria"],["BE","Belgium"],
  ["BR","Brazil"],["CA","Canada"],["CL","Chile"],["CN","China"],
  ["CO","Colombia"],["HR","Croatia"],["CZ","Czech Republic"],["DK","Denmark"],
  ["EG","Egypt"],["FI","Finland"],["FR","France"],["DE","Germany"],
  ["GR","Greece"],["HU","Hungary"],["IN","India"],["IE","Ireland"],
  ["IL","Israel"],["IT","Italy"],["JP","Japan"],["MX","Mexico"],
  ["NL","Netherlands"],["NZ","New Zealand"],["NO","Norway"],["PL","Poland"],
  ["PT","Portugal"],["RO","Romania"],["RU","Russia"],["ZA","South Africa"],
  ["KR","South Korea"],["ES","Spain"],["SE","Sweden"],["CH","Switzerland"],
  ["TR","Turkey"],["UA","Ukraine"],["GB","United Kingdom"],["US","United States"],
  ["UY","Uruguay"],["VE","Venezuela"],
];

const countryOpts = COUNTRIES.map(([code, name]) => `<option value="${code}">${name}</option>`).join("");

// ---- App state ----
let currentUser = null;
let allUsers = [];
let allTournaments = [];
let fullRanking = [];
let pendingKarmaForms = [];
let karmaVotes = {};
let currentKarmaGameId = null;
let allGames = [];
let gamesStatusFilter = "";
let gamesFactionFilter = "";
let gamesSortOrder = "newest";

// Pages that require login
const PROTECTED_PAGES = ["page-dashboard", "page-new-game", "page-admin"];

// ---- Utility ----
function el(id) { return document.getElementById(id); }

function showAlert(containerId, msg, type = "error") {
  const c = el(containerId);
  if (!c) return;
  c.innerHTML = `<div class="alert alert-${type}">${escHtml(msg)}</div>`;
}
function clearAlert(id) { const c = el(id); if (c) c.innerHTML = ""; }

function escHtml(str) {
  return String(str ?? "")
    .replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;").replace(/"/g,"&quot;");
}

function flag(code) {
  if (!code) return "";
  return code.toUpperCase().split("").map(c =>
    String.fromCodePoint(0x1F1E0 + c.charCodeAt(0) - 65)
  ).join("");
}

function flagLgImg(code) {
  if (!code) return `<span class="flag-lg-placeholder"></span>`;
  return `<span class="flag-lg">${flag(code)}</span>`;
}

function countryName(code) {
  if (!code) return "";
  const c = COUNTRIES.find(([k]) => k === code.toUpperCase());
  return c ? c[1] : code;
}

function factionBadge(faction) {
  const name = FACTION_NAMES[faction] || faction;
  return `<span class="faction-${faction}"><span class="faction-dot dot-${faction}"></span>${escHtml(name)}</span>`;
}

function roleBadge(role) {
  return role === "admin"
    ? `<span class="badge badge-admin">Admin</span>`
    : `<span class="badge badge-player">Player</span>`;
}

function statusBadge(status) {
  const map = {
    in_progress: ["badge-in-progress","In progress"],
    completed:   ["badge-completed","Completed"],
    pending:     ["badge-in-progress","Pending"],
    cancelled:   ["badge-completed","Cancelled"],
    upcoming:    ["badge-player","Upcoming"],
  };
  const [cls, label] = map[status] || ["badge-completed", status];
  return `<span class="badge ${cls}">${label}</span>`;
}

function eloChange(before, after) {
  if (before == null || after == null) return "";
  const delta = Math.round(after - before);
  const cls = delta >= 0 ? "up" : "down";
  return `<span class="elo-delta ${cls}">${delta >= 0 ? "+" : ""}${delta}</span>`;
}

function karmaDisplay(score) {
  if (score == null) return `<span style="color:var(--text-muted)">—</span>`;
  if (score <= 50) return `<span class="karma-score karma-red">${score}%</span>`;
  if (score <= 80) return `<span class="karma-score karma-yellow">${score}%</span>`;
  return `<span class="karma-score">${score}%</span>`;
}

function formatDate(isoString) {
  if (!isoString) return "—";
  const d = new Date(isoString + (isoString.endsWith("Z") ? "" : "Z"));
  const months = ["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"];
  const now = new Date();
  const day = d.getDate();
  const month = months[d.getMonth()];
  const year = d.getFullYear();
  return year !== now.getFullYear()
    ? `${month} ${day}, ${year}`
    : `${month} ${day}`;
}

function avatarInitials(user) {
  return ((user.first_name?.[0] || "") + (user.last_name?.[0] || "")).toUpperCase() || "?";
}

function countrySelectOptions(selected) {
  const opts = COUNTRIES.map(([code, name]) =>
    `<option value="${code}" ${selected === code ? "selected" : ""}>${flag(code)} ${escHtml(name)}</option>`
  ).join("");
  return `<option value="">— Country —</option>${opts}`;
}

// ---- Nav ----
function updateNav() {
  const loggedIn = !!currentUser;
  const isAdmin = currentUser?.role === "admin";
  el("nav-signin").style.display   = loggedIn ? "none" : "";
  el("nav-signout").style.display  = loggedIn ? "" : "none";
  el("nav-new-game").style.display = loggedIn ? "" : "none";
  el("nav-my-stats").style.display = loggedIn ? "" : "none";
  el("nav-admin-link").style.display = isAdmin ? "" : "none";
  if (!loggedIn) el("nav-karma").style.display = "none";
  if (el("games-new-btn")) el("games-new-btn").style.display = loggedIn ? "" : "none";
  if (loggedIn) {
    el("nav-username").textContent = currentUser.display_name || currentUser.email;
  }
}

// ---- Routing ----
function showPage(pageId) {
  document.querySelectorAll(".page").forEach(p => p.classList.remove("active"));
  const page = el(pageId);
  if (page) page.classList.add("active");
  document.querySelectorAll(".nav-links a[data-page]").forEach(a =>
    a.classList.toggle("active-link", a.dataset.page === pageId)
  );
}

function toggleMobileNav() {
  el("nav-links").classList.toggle("open");
}

function navigate(pageId) {
  // Close mobile nav on navigation
  el("nav-links")?.classList.remove("open");
  if (PROTECTED_PAGES.includes(pageId) && !currentUser) {
    openLoginModal();
    return;
  }
  showPage(pageId);
  if (pageId === "page-dashboard")   loadDashboard();
  if (pageId === "page-ranking")     loadRanking();
  if (pageId === "page-games")       loadGames();
  if (pageId === "page-new-game")    loadNewGame();
  if (pageId === "page-tournaments") loadTournaments();
  if (pageId === "page-admin")       loadAdmin();
}

// ---- Auth views (inside the login modal) ----
function showAuthView(view) {
  el("auth-login").style.display  = view === "login"  ? "" : "none";
  el("auth-forgot").style.display = view === "forgot" ? "" : "none";
  el("auth-reset").style.display  = view === "reset"  ? "" : "none";
}

// ---- Login modal ----
function openLoginModal() {
  showAuthView("login");
  el("login-modal-overlay").style.display = "flex";
}

function closeLoginModal() {
  el("login-modal-overlay").style.display = "none";
}

// ---- Boot ----
async function checkAuth() {
  // Handle password reset link
  const params = new URLSearchParams(window.location.search);
  const resetToken = params.get("reset_token");
  if (resetToken) {
    window.history.replaceState({}, "", "/");
    el("reset-form").dataset.token = resetToken;
    showAuthView("reset");
    el("login-modal-overlay").style.display = "flex";
  }

  // Try to restore session
  const token = getToken();
  if (token) {
    try {
      currentUser = await API.auth.me();
    } catch {
      clearToken();
      currentUser = null;
    }
  }

  updateNav();
  if (currentUser) checkKarmaPending();

  // Navigate to home (landing) by default for guests; dashboard if logged in
  const defaultPage = currentUser ? "page-dashboard" : "page-home";
  navigate(defaultPage);
}

// ---- Login ----
async function handleLogin(e) {
  e.preventDefault();
  clearAlert("login-alert");
  const btn = el("login-btn");
  btn.disabled = true; btn.textContent = "Signing in...";
  try {
    const data = await API.auth.login({
      email: el("login-email").value.trim(),
      password: el("login-password").value,
    });
    setToken(data.access_token);
    currentUser = await API.auth.me();
    updateNav();
    closeLoginModal();
    navigate("page-dashboard");
  } catch (err) {
    showAlert("login-alert", err.message);
  } finally {
    btn.disabled = false; btn.textContent = "Sign in";
  }
}

// ---- Forgot password ----
async function handleForgot(e) {
  e.preventDefault();
  clearAlert("forgot-alert");
  const btn = el("forgot-btn");
  btn.disabled = true; btn.textContent = "Sending...";
  try {
    const res = await API.auth.forgotPassword({ email: el("forgot-email").value.trim() });
    showAlert("forgot-alert", res.message, "success");
  } catch (err) {
    showAlert("forgot-alert", err.message);
  } finally {
    btn.disabled = false; btn.textContent = "Send reset link";
  }
}

// ---- Reset password ----
async function handleReset(e) {
  e.preventDefault();
  clearAlert("reset-alert");
  const pw  = el("reset-password").value;
  const pw2 = el("reset-password2").value;
  if (pw !== pw2) { showAlert("reset-alert", "Passwords do not match."); return; }
  const token = el("reset-form").dataset.token;
  const btn = el("reset-btn");
  btn.disabled = true; btn.textContent = "Saving...";
  try {
    const res = await API.auth.resetPassword({ token, new_password: pw });
    showAlert("reset-alert", res.message + " You can now sign in.", "success");
    setTimeout(() => showAuthView("login"), 2000);
  } catch (err) {
    showAlert("reset-alert", err.message);
  } finally {
    btn.disabled = false; btn.textContent = "Set new password";
  }
}

function handleLogout() {
  clearToken();
  currentUser = null;
  pendingKarmaForms = [];
  karmaVotes = {};
  currentKarmaGameId = null;
  el("nav-karma").style.display = "none";
  updateNav();
  navigate("page-ranking");
}

// ---- Dashboard (My stats) ----
async function loadDashboard() {
  el("dash-stats").innerHTML = `<div class="loader"><div class="spinner"></div> Loading...</div>`;
  el("dash-recent").innerHTML = "";
  try {
    const [games, ranking] = await Promise.all([API.games.list(0, 5), API.users.ranking()]);
    const myRank = ranking.findIndex(u => u.id === currentUser.id) + 1;

    const me = ranking.find(u => u.id === currentUser.id);
    el("dash-stats").innerHTML = `
      <div class="stats-grid">
        <div class="stat-card">
          <div class="stat-value elo-badge">${Math.round(currentUser.elo_rating)}</div>
          <div class="stat-label">ELO Rating</div>
        </div>
        <div class="stat-card">
          <div class="stat-value">${myRank > 0 ? "#" + myRank : "—"}</div>
          <div class="stat-label">Ranking</div>
        </div>
        <div class="stat-card">
          <div class="stat-value">${currentUser.games_played}</div>
          <div class="stat-label">Games played</div>
        </div>
        <div class="stat-card">
          <div class="stat-value">${currentUser.games_won}</div>
          <div class="stat-label">Wins</div>
        </div>
        <div class="stat-card">
          <div class="stat-value">${me?.karma_score != null ? me.karma_score + "%" : "—"}</div>
          <div class="stat-label">Karma</div>
        </div>
      </div>`;

    if (games.length === 0) {
      el("dash-recent").innerHTML = `<div class="loader">No games recorded yet.</div>`;
      return;
    }
    el("dash-recent").innerHTML = `
      <h3 style="margin-bottom:0.8rem">Recent games</h3>
      <div class="table-wrap"><table>
        <thead><tr><th>Date</th><th>Status</th><th>Winner</th><th>Players</th></tr></thead>
        <tbody>
          ${games.map(g => `
            <tr class="clickable" onclick="showGameDetail(${g.id})">
              <td>${formatDate(g.created_at)}</td>
              <td>${statusBadge(g.status)}</td>
              <td>${g.winning_faction ? factionBadge(g.winning_faction) : "—"}</td>
              <td>${g.players.map(p => escHtml(p.name)).join(", ")}</td>
            </tr>`).join("")}
        </tbody>
      </table></div>`;

    // Change password form
    const pwCard = document.createElement("div");
    pwCard.className = "card";
    pwCard.style.marginTop = "1rem";
    pwCard.innerHTML = `
      <h3>Change password</h3>
      <div id="pw-change-alert" style="margin-top:0.5rem"></div>
      <div class="form-group" style="margin-top:0.8rem"><label>Current password</label><input type="password" id="pw-current" autocomplete="current-password"></div>
      <div class="form-group"><label>New password</label><input type="password" id="pw-new" minlength="6" autocomplete="new-password"></div>
      <div class="form-group"><label>Confirm new password</label><input type="password" id="pw-confirm" autocomplete="new-password"></div>
      <button class="btn btn-primary" onclick="changePassword()">Update password</button>`;
    el("dash-recent").after(pwCard);
  } catch (err) {
    el("dash-stats").innerHTML = `<div class="alert alert-error">${escHtml(err.message)}</div>`;
  }
}

// ---- Ranking ----
async function loadRanking() {
  const cont = el("ranking-content");
  cont.innerHTML = `<div class="loader"><div class="spinner"></div> Loading...</div>`;
  try {
    const ranking = await API.users.ranking();
    fullRanking = ranking;
    if (ranking.length === 0) {
      cont.innerHTML = `<div class="loader">No players yet.</div>`; return;
    }
    cont.innerHTML = `
      <div class="ranking-filters">
        <input id="rank-search" type="text" placeholder="Search by name…" oninput="filterRanking()">
        <select id="rank-country" onchange="filterRanking()">
          <option value="">All countries</option>
          ${countryOpts}
        </select>
      </div>
      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th class="col-rank">#</th>
              <th>Player</th>
              <th>Rating</th>
              <th>Games</th>
              <th>Wins</th>
              <th>Win %</th>
              <th>Karma</th>
            </tr>
          </thead>
          <tbody id="ranking-tbody"></tbody>
        </table>
      </div>`;

    renderRankingRows(fullRanking);
  } catch (err) {
    cont.innerHTML = `<div class="alert alert-error">${escHtml(err.message)}</div>`;
  }
}

function filterRanking() {
  const search = (el("rank-search")?.value || "").toLowerCase();
  const country = (el("rank-country")?.value || "").toUpperCase();
  const filtered = fullRanking.filter(u => {
    const nameOk  = !search  || (u.display_name || "").toLowerCase().includes(search);
    const countryOk = !country || (u.country || "").toUpperCase() === country;
    return nameOk && countryOk;
  });
  renderRankingRows(filtered);
}

function renderRankingRows(players) {
  const tbody = el("ranking-tbody");
  if (!tbody) return;
  if (players.length === 0) {
    tbody.innerHTML = `<tr><td colspan="6" style="text-align:center;padding:2rem;color:var(--text-muted)">No players found.</td></tr>`;
    return;
  }
  tbody.innerHTML = players.map(u => {
    const rank    = fullRanking.indexOf(u) + 1;
    const winRate = u.games_played > 0 ? Math.round(u.games_won / u.games_played * 100) : 0;
    const isMe    = currentUser && u.id === currentUser.id;
    return `<tr class="clickable" onclick="showPlayerProfile(${u.id})"${isMe ? ' style="background:rgba(200,168,75,0.08)"' : ""}>
      <td class="col-rank"><span class="rank-num">${rank}</span></td>
      <td class="player-name-cell">
        ${flagLgImg(u.country)}
        <span><strong>${escHtml(u.display_name)}</strong>${isMe ? ' <small>(you)</small>' : ""}</span>
      </td>
      <td><span class="elo-badge">${Math.round(u.elo_rating)}</span></td>
      <td>${u.games_played}</td>
      <td>${u.games_won}</td>
      <td>${winRate}%</td>
      <td>${karmaDisplay(u.karma_score)}</td>
    </tr>`;
  }).join("");
}

// ---- Player profile modal ----
async function showPlayerProfile(userId) {
  el("profile-modal-overlay").style.display = "flex";
  el("profile-modal-body").innerHTML = `<div class="loader"><div class="spinner"></div> Loading...</div>`;
  try {
    const p = await API.users.profile(userId);
    const u = p.user;
    const winRate = u.games_played > 0 ? Math.round(u.games_won / u.games_played * 100) : 0;

    const factionWinsHtml = FACTIONS.map(f => `
      <div class="faction-win-card">
        <div>${factionBadge(f)}</div>
        <div class="wins">${p.wins_by_faction[f] || 0}</div>
        <div style="color:var(--text-muted);font-size:0.75rem">wins</div>
      </div>`).join("");

    const gamesHtml = p.recent_games.length === 0
      ? `<div class="loader">No completed games yet.</div>`
      : `<div class="table-wrap"><table>
          <thead><tr><th>Date</th><th>Faction</th><th>Result</th><th>ELO</th><th>Tournament</th></tr></thead>
          <tbody>
            ${p.recent_games.map(g => `
              <tr>
                <td>${formatDate(g.played_at)}</td>
                <td>${factionBadge(g.faction)}</td>
                <td>${g.won ? '<span class="badge badge-win">Win</span>' : '<span class="badge badge-completed">Loss</span>'}</td>
                <td>${g.elo_after != null ? Math.round(g.elo_after) + eloChange(g.elo_before, g.elo_after) : "—"}</td>
                <td>${g.tournament_name ? escHtml(g.tournament_name) : "Friendly"}</td>
              </tr>`).join("")}
          </tbody>
        </table></div>`;

    el("profile-modal-title").textContent = u.display_name;
    el("profile-modal-body").innerHTML = `
      <div class="profile-header">
        <div class="profile-avatar">${avatarInitials(u)}</div>
        <div>
          <div class="profile-name">${escHtml(u.display_name)}</div>
          <div class="profile-meta">
            ${u.country ? `<span class="flag">${flag(u.country)}</span> ${escHtml(countryName(u.country))} &nbsp;` : ""}
            ${escHtml(u.email)}
          </div>
        </div>
      </div>
      <div class="stats-grid" style="margin-bottom:1rem">
        <div class="stat-card"><div class="stat-value elo-badge">${Math.round(u.elo_rating)}</div><div class="stat-label">ELO</div></div>
        <div class="stat-card"><div class="stat-value">${u.games_played}</div><div class="stat-label">Games</div></div>
        <div class="stat-card"><div class="stat-value">${u.games_won}</div><div class="stat-label">Wins</div></div>
        <div class="stat-card"><div class="stat-value">${winRate}%</div><div class="stat-label">Win rate</div></div>
      </div>
      <h3 style="margin-bottom:0.6rem">Wins by faction</h3>
      <div class="faction-wins-grid">${factionWinsHtml}</div>
      <h3 style="margin:1rem 0 0.6rem">Recent games</h3>
      ${gamesHtml}`;
  } catch (err) {
    el("profile-modal-body").innerHTML = `<div class="alert alert-error">${escHtml(err.message)}</div>`;
  }
}
function closeProfileModal() { el("profile-modal-overlay").style.display = "none"; }

// ---- Games list ----
async function loadGames() {
  const cont = el("games-content");
  cont.innerHTML = `<div class="loader"><div class="spinner"></div> Loading...</div>`;
  try {
    allGames = await API.games.list(0, 100);
    renderGamesPage();
  } catch (err) {
    cont.innerHTML = `<div class="alert alert-error">${escHtml(err.message)}</div>`;
  }
}

function renderGamesPage() {
  const cont = el("games-content");
  let filtered = allGames.filter(g => {
    if (gamesStatusFilter && g.status !== gamesStatusFilter) return false;
    if (gamesFactionFilter && g.winning_faction !== gamesFactionFilter) return false;
    return true;
  });
  if (gamesSortOrder === "oldest") {
    filtered = [...filtered].sort((a, b) => new Date(a.created_at) - new Date(b.created_at));
  } else {
    filtered = [...filtered].sort((a, b) => new Date(b.created_at) - new Date(a.created_at));
  }
  const tableHtml = filtered.length === 0
    ? `<div class="loader">No games match the selected filters.</div>`
    : `<div class="table-wrap"><table>
        <thead><tr><th>ID</th><th>Date</th><th>Status</th><th>Winner</th><th>Tournament</th><th>Players</th><th></th></tr></thead>
        <tbody>
          ${filtered.map(g => `
            <tr>
              <td>#${g.id}</td>
              <td>${formatDate(g.created_at)}</td>
              <td>${statusBadge(g.status)}</td>
              <td>${g.winning_faction ? factionBadge(g.winning_faction) : "—"}</td>
              <td>${g.tournament_name ? escHtml(g.tournament_name) : '<span style="color:var(--text-muted)">Friendly</span>'}</td>
              <td>${g.players.map(p => escHtml(p.name)).join(", ")}</td>
              <td>
                ${currentUser && g.status === "in_progress"
                  ? `<button class="btn btn-primary" onclick="openReportResult(${g.id})">Report</button>`
                  : `<button class="btn btn-ghost" onclick="showGameDetail(${g.id})">View</button>`}
              </td>
            </tr>`).join("")}
        </tbody>
      </table></div>`;
  cont.innerHTML = `
    <div class="games-filters">
      <select onchange="gamesStatusFilter=this.value; renderGamesPage()">
        <option value="" ${!gamesStatusFilter ? "selected" : ""}>All statuses</option>
        <option value="in_progress" ${gamesStatusFilter==="in_progress" ? "selected" : ""}>In progress</option>
        <option value="completed" ${gamesStatusFilter==="completed" ? "selected" : ""}>Completed</option>
        <option value="cancelled" ${gamesStatusFilter==="cancelled" ? "selected" : ""}>Cancelled</option>
      </select>
      <select onchange="gamesFactionFilter=this.value; renderGamesPage()">
        <option value="" ${!gamesFactionFilter ? "selected" : ""}>All factions</option>
        ${FACTIONS.map(f => `<option value="${f}" ${gamesFactionFilter===f ? "selected" : ""}>${FACTION_NAMES[f]}</option>`).join("")}
      </select>
      <select onchange="gamesSortOrder=this.value; renderGamesPage()">
        <option value="newest" ${gamesSortOrder==="newest" ? "selected" : ""}>Newest first</option>
        <option value="oldest" ${gamesSortOrder==="oldest" ? "selected" : ""}>Oldest first</option>
      </select>
    </div>
    ${tableHtml}`;
}

// ---- New game ----
async function loadNewGame() {
  const cont = el("new-game-content");
  cont.innerHTML = `<div class="loader"><div class="spinner"></div> Loading players...</div>`;
  try {
    [allUsers, allTournaments] = await Promise.all([API.users.list(), API.tournaments.list()]);
    renderNewGameForm();
  } catch (err) {
    cont.innerHTML = `<div class="alert alert-error">${escHtml(err.message)}</div>`;
  }
}

function renderNewGameForm() {
  const userOptions = allUsers
    .map(u => `<option value="${u.id}">${escHtml(u.display_name)} (ELO: ${Math.round(u.elo_rating)})</option>`)
    .join("");

  const activeTournaments = allTournaments.filter(t => t.status === "in_progress");
  const tournamentOptions = activeTournaments.length === 0
    ? ""
    : activeTournaments.map(t => `<option value="${t.id}">${escHtml(t.name)}</option>`).join("");

  const playerSlots = FACTIONS.map((faction, i) => `
    <div class="player-slot">
      <div class="player-slot-title">${factionBadge(faction)}</div>
      <select id="slot-user-${i}" required>
        <option value="">— Select player —</option>
        ${userOptions}
      </select>
    </div>`).join("");

  el("new-game-content").innerHTML = `
    <div id="new-game-alert"></div>
    <div class="form-group">
      <label>Game type</label>
      <select id="game-tournament">
        <option value="">Friendly game</option>
        ${tournamentOptions}
      </select>
    </div>
    <p style="margin-bottom:1rem;color:var(--text-muted)">Assign a player to each faction.</p>
    <div class="players-grid">${playerSlots}</div>
    <div class="form-group" style="margin-top:1rem">
      <label>Notes (optional)</label>
      <textarea id="game-notes" rows="2" placeholder="Any notes about this game..."></textarea>
    </div>
    <button class="btn btn-primary" onclick="submitNewGame()">Register game</button>`;
}

async function submitNewGame() {
  clearAlert("new-game-alert");
  const players = FACTIONS.map((faction, i) => ({
    user_id: parseInt(el(`slot-user-${i}`).value),
    faction,
  }));
  if (players.some(p => isNaN(p.user_id))) {
    showAlert("new-game-alert", "You must assign a player to every faction."); return;
  }
  if (new Set(players.map(p => p.user_id)).size !== 6) {
    showAlert("new-game-alert", "Each player can only control one faction — no duplicates."); return;
  }
  const tournamentId = el("game-tournament").value ? parseInt(el("game-tournament").value) : null;
  try {
    const game = await API.games.create({
      players,
      tournament_id: tournamentId,
      notes: el("game-notes").value || null,
    });
    showAlert("new-game-alert", `Game #${game.id} registered successfully.`, "success");
    setTimeout(() => navigate("page-games"), 1200);
  } catch (err) {
    showAlert("new-game-alert", err.message);
  }
}

// ---- Report result modal ----
let reportingGameId = null;
let reportingGame = null;

async function openReportResult(gameId) {
  reportingGameId = gameId;
  try {
    reportingGame = await API.games.get(gameId);
    renderReportModal();
    el("report-modal-overlay").style.display = "flex";
  } catch (err) { alert("Error loading game: " + err.message); }
}

function renderReportModal() {
  const g = reportingGame;
  el("report-modal-title").textContent = `Report result – Game #${g.id}`;
  const posOpts = (sel) => `<option value="">—</option>` + [1,2,3,4,5,6].map(n =>
    `<option value="${n}" ${sel==n ? "selected" : ""}>${n}${["st","nd","rd","th","th","th"][n-1]}</option>`
  ).join("");
  const rows = g.players.map(p => `
    <tr>
      <td>${factionBadge(p.faction)}<br><small style="color:var(--text-muted)">${escHtml(p.name)}</small></td>
      <td><select id="pos-${p.user_id}" style="width:90px">${posOpts(null)}</select></td>
      <td><input type="number" id="vp-${p.user_id}" min="0" max="99" placeholder="VP" style="width:70px"></td>
    </tr>`).join("");
  el("report-modal-body").innerHTML = `
    <div id="report-alert"></div>
    <div class="table-wrap" style="margin-bottom:1rem">
      <table>
        <thead><tr><th>Player</th><th>Position</th><th>VP</th></tr></thead>
        <tbody>${rows}</tbody>
      </table>
    </div>
    <div class="report-meta-grid">
      <div class="form-group">
        <label>Turn ended</label>
        <select id="report-turn">
          ${[1,2,3,4,5,6,7,8,9].map(n => `<option value="${n}"${n===9?" selected":""}>${n}</option>`).join("")}
        </select>
      </div>
      <div class="form-group">
        <label>Victory type</label>
        <select id="report-victory">
          <option value="standard">Standard (≥25 VP)</option>
          <option value="military">Military</option>
          <option value="religious">Religious</option>
          <option value="domination">Domination</option>
          <option value="time_limit">Time Limit (turn 9)</option>
        </select>
      </div>
    </div>
    <div class="form-group">
      <label>Notes (optional)</label>
      <textarea id="report-notes" rows="2"></textarea>
    </div>`;
}

async function submitReport() {
  clearAlert("report-alert");
  const player_results = reportingGame.players.map(p => {
    const pos = parseInt(el(`pos-${p.user_id}`).value);
    const vpVal = el(`vp-${p.user_id}`).value.trim();
    return {
      user_id: p.user_id,
      final_position: isNaN(pos) ? 0 : pos,
      victory_points: vpVal !== "" ? parseInt(vpVal) : null,
    };
  });
  const positions = player_results.map(r => r.final_position);
  if (positions.some(p => p < 1 || p > 6)) {
    showAlert("report-alert", "Assign a position (1–6) to every player."); return;
  }
  if (new Set(positions).size !== 6) {
    showAlert("report-alert", "Each position (1–6) must be assigned to exactly one player."); return;
  }
  try {
    await API.games.reportResult(reportingGameId, {
      player_results,
      turn_ended: parseInt(el("report-turn").value),
      victory_type: el("report-victory").value,
      notes: el("report-notes").value || null,
    });
    closeReportModal();
    navigate("page-games");
    if (currentUser) checkKarmaPending();
  } catch (err) { showAlert("report-alert", err.message); }
}
function closeReportModal() {
  el("report-modal-overlay").style.display = "none";
  reportingGameId = null; reportingGame = null;
}

// ---- Game detail modal ----
async function showGameDetail(gameId) {
  el("detail-modal-overlay").style.display = "flex";
  el("detail-modal-body").innerHTML = `<div class="loader"><div class="spinner"></div> Loading...</div>`;
  try {
    const g = await API.games.get(gameId);
    el("detail-modal-title").textContent = `Game #${g.id}`;
    el("detail-modal-body").innerHTML = `
      <p>${statusBadge(g.status)} ${g.winning_faction ? "Winner: " + factionBadge(g.winning_faction) : ""}
         ${g.tournament_name ? ` &nbsp;|&nbsp; <strong>${escHtml(g.tournament_name)}</strong>` : " &nbsp;|&nbsp; Friendly"}</p>
      <p style="margin:0.5rem 0;color:var(--text-muted)">${formatDate(g.created_at)}</p>
      ${g.notes ? `<p style="font-style:italic;margin-bottom:0.8rem">${escHtml(g.notes)}</p>` : ""}
      <div class="table-wrap"><table>
        <thead><tr><th>Player</th><th>Faction</th><th>VP</th><th>ELO before</th><th>ELO after</th></tr></thead>
        <tbody>
          ${g.players.map(p => `
            <tr>
              <td>${escHtml(p.name)}</td>
              <td>${factionBadge(p.faction)}</td>
              <td>${p.victory_points != null ? p.victory_points : "—"}</td>
              <td>${p.elo_before != null ? Math.round(p.elo_before) : "—"}</td>
              <td>${p.elo_after != null ? Math.round(p.elo_after) + eloChange(p.elo_before, p.elo_after) : "—"}</td>
            </tr>`).join("")}
        </tbody>
      </table></div>`;
  } catch (err) {
    el("detail-modal-body").innerHTML = `<div class="alert alert-error">${escHtml(err.message)}</div>`;
  }
}
function closeDetailModal() { el("detail-modal-overlay").style.display = "none"; }

// ---- Tournaments ----
async function loadTournaments() {
  const cont = el("tournaments-content");
  cont.innerHTML = `<div class="loader"><div class="spinner"></div> Loading...</div>`;
  try {
    const list = await API.tournaments.list();
    const isAdmin = currentUser && currentUser.role === "admin";
    const adminSection = isAdmin ? `
      <div class="card" style="margin-bottom:1.5rem">
        <h3>Create tournament</h3>
        <div id="tournament-create-alert"></div>
        <div class="form-group"><label>Name</label><input id="t-name" placeholder="Tournament name"></div>
        <div class="form-group"><label>Description</label><textarea id="t-desc" rows="2"></textarea></div>
        <button class="btn btn-primary" onclick="createTournament()">Create</button>
      </div>` : "";
    if (list.length === 0) {
      cont.innerHTML = adminSection + `<div class="loader">No tournaments yet.</div>`; return;
    }
    cont.innerHTML = adminSection + `
      <div class="card"><div class="table-wrap"><table>
        <thead><tr><th>Name</th><th>Status</th><th>Description</th><th>Created</th><th></th></tr></thead>
        <tbody>
          ${list.map(t => `
            <tr>
              <td><strong>${escHtml(t.name)}</strong></td>
              <td>${statusBadge(t.status)}</td>
              <td>${t.description ? escHtml(t.description) : "—"}</td>
              <td>${formatDate(t.created_at)}</td>
              <td>
                ${isAdmin && t.status === "upcoming"
                  ? `<button class="btn btn-primary" onclick="startTournament(${t.id})">Start</button>` : ""}
                ${isAdmin && t.status === "in_progress"
                  ? `<button class="btn btn-danger" onclick="endTournament(${t.id})">End</button>` : ""}
              </td>
            </tr>`).join("")}
        </tbody>
      </table></div></div>`;
  } catch (err) {
    cont.innerHTML = `<div class="alert alert-error">${escHtml(err.message)}</div>`;
  }
}

async function createTournament() {
  clearAlert("tournament-create-alert");
  const name = el("t-name").value.trim();
  if (!name) { showAlert("tournament-create-alert", "Name is required."); return; }
  try {
    await API.tournaments.create({ name, description: el("t-desc").value || null });
    showAlert("tournament-create-alert", "Tournament created.", "success");
    setTimeout(() => loadTournaments(), 1000);
  } catch (err) { showAlert("tournament-create-alert", err.message); }
}
async function startTournament(id) {
  try { await API.tournaments.start(id); loadTournaments(); } catch (err) { alert(err.message); }
}
async function endTournament(id) {
  if (!confirm("End this tournament?")) return;
  try { await API.tournaments.end(id); loadTournaments(); } catch (err) { alert(err.message); }
}

// ---- Admin ----
async function loadAdmin() {
  if (!currentUser || currentUser.role !== "admin") { navigate("page-ranking"); return; }
  const cont = el("admin-content");
  cont.innerHTML = `<div class="loader"><div class="spinner"></div> Loading...</div>`;
  try {
    const users = await API.users.list();
    cont.innerHTML = `
      <div style="display:flex;justify-content:flex-end;margin-bottom:1rem">
        <button class="btn btn-primary" onclick="openUserModal(null)">+ Create user</button>
      </div>
      <div class="card"><div class="table-wrap"><table>
        <thead><tr><th>Name</th><th>Email</th><th>Country</th><th>Role</th><th>ELO</th><th>Games</th><th></th></tr></thead>
        <tbody>
          ${users.map(u => `
            <tr>
              <td>${escHtml(u.display_name)}</td>
              <td>${escHtml(u.email)}</td>
              <td>${u.country ? `${flag(u.country)} ${escHtml(countryName(u.country))}` : "—"}</td>
              <td>${roleBadge(u.role)} ${u.is_active ? "" : '<span class="badge badge-completed">Inactive</span>'}</td>
              <td>${Math.round(u.elo_rating)}</td>
              <td>${u.games_played}</td>
              <td><button class="btn btn-ghost" onclick="openUserModal(${u.id})">Edit</button></td>
            </tr>`).join("")}
        </tbody>
      </table></div></div>`;
  } catch (err) {
    cont.innerHTML = `<div class="alert alert-error">${escHtml(err.message)}</div>`;
  }
}

// ---- User modal (create / edit) ----
let editingUserId = null;

async function openUserModal(userId) {
  editingUserId = userId;
  el("user-modal-title").textContent = userId ? "Edit user" : "Create user";
  el("user-modal-overlay").style.display = "flex";

  let user = null;
  if (userId) {
    try { user = await API.users.get(userId); }
    catch (err) { alert(err.message); return; }
  }

  el("user-modal-body").innerHTML = `
    <div id="user-modal-alert"></div>
    <div style="display:grid;grid-template-columns:1fr 1fr;gap:0.8rem">
      <div class="form-group">
        <label>First name</label>
        <input id="um-fname" value="${escHtml(user?.first_name || "")}" required>
      </div>
      <div class="form-group">
        <label>Last name</label>
        <input id="um-lname" value="${escHtml(user?.last_name || "")}" required>
      </div>
    </div>
    <div class="form-group">
      <label>Email</label>
      <input id="um-email" type="email" value="${escHtml(user?.email || "")}" required>
    </div>
    <div class="form-group">
      <label>${userId ? "New password (leave blank to keep)" : "Password"}</label>
      <input id="um-password" type="password" placeholder="${userId ? "Leave blank to keep current" : "At least 6 characters"}" ${userId ? "" : "required"} minlength="6">
    </div>
    <div style="display:grid;grid-template-columns:1fr 1fr;gap:0.8rem">
      <div class="form-group">
        <label>Phone (optional)</label>
        <input id="um-phone" value="${escHtml(user?.phone || "")}">
      </div>
      <div class="form-group">
        <label>Country</label>
        <select id="um-country">${countrySelectOptions(user?.country || "")}</select>
      </div>
    </div>
    <div class="form-group">
      <label>Role</label>
      <select id="um-role">
        <option value="player" ${(!user || user.role === "player") ? "selected" : ""}>Player</option>
        <option value="admin" ${user?.role === "admin" ? "selected" : ""}>Admin</option>
      </select>
    </div>
    ${userId ? `
    <div class="form-group">
      <label style="display:flex;align-items:center;gap:0.5rem;cursor:pointer">
        <input type="checkbox" id="um-active" ${user?.is_active ? "checked" : ""}> Active account
      </label>
    </div>` : ""}
    <div style="display:flex;gap:0.8rem;margin-top:1rem">
      <button class="btn btn-primary" onclick="submitUserModal()">Save</button>
      <button class="btn btn-ghost" onclick="closeUserModal()">Cancel</button>
    </div>`;
}

async function submitUserModal() {
  clearAlert("user-modal-alert");
  const body = {
    first_name: el("um-fname").value.trim(),
    last_name:  el("um-lname").value.trim(),
    email:      el("um-email").value.trim(),
    phone:      el("um-phone").value.trim() || null,
    country:    el("um-country").value || null,
    role:       el("um-role").value,
  };
  const pw = el("um-password").value;
  if (pw) body.password = pw;
  if (editingUserId) body.is_active = el("um-active").checked;

  if (!body.first_name || !body.last_name || !body.email) {
    showAlert("user-modal-alert", "First name, last name and email are required."); return;
  }
  if (!editingUserId && !pw) {
    showAlert("user-modal-alert", "Password is required for new users."); return;
  }

  try {
    if (editingUserId) {
      await API.users.update(editingUserId, body);
    } else {
      await API.users.create(body);
    }
    closeUserModal();
    loadAdmin();
  } catch (err) { showAlert("user-modal-alert", err.message); }
}

function closeUserModal() {
  el("user-modal-overlay").style.display = "none";
  editingUserId = null;
}

// ---- Change password ----
async function changePassword() {
  clearAlert("pw-change-alert");
  const cur = el("pw-current").value;
  const nw  = el("pw-new").value;
  const cfm = el("pw-confirm").value;
  if (!cur || !nw) { showAlert("pw-change-alert", "All fields are required."); return; }
  if (nw !== cfm)  { showAlert("pw-change-alert", "New passwords do not match."); return; }
  if (nw.length < 6) { showAlert("pw-change-alert", "New password must be at least 6 characters."); return; }
  try {
    const res = await API.auth.changePassword({ current_password: cur, new_password: nw });
    showAlert("pw-change-alert", res.message, "success");
    el("pw-current").value = el("pw-new").value = el("pw-confirm").value = "";
  } catch (err) {
    showAlert("pw-change-alert", err.message);
  }
}

// ---- Karma ----
async function checkKarmaPending() {
  try {
    pendingKarmaForms = await API.karma.pending();
    const count = pendingKarmaForms.length;
    if (count > 0) {
      el("karma-count").textContent = count;
      el("nav-karma").style.display = "";
    } else {
      el("nav-karma").style.display = "none";
    }
  } catch {
    // Silently ignore — karma is non-critical
  }
}

function openKarmaModal() {
  if (pendingKarmaForms.length === 0) return;
  karmaVotes = {};
  currentKarmaGameId = pendingKarmaForms[0].game_id;
  renderKarmaForm(pendingKarmaForms[0]);
  el("karma-modal-overlay").style.display = "flex";
}

function renderKarmaForm(form) {
  el("karma-modal-title").textContent = `Karma – Game #${form.game_id}`;
  const remaining = pendingKarmaForms.length;
  el("karma-modal-body").innerHTML = `
    <p style="color:var(--text-muted);font-size:0.88rem;margin-bottom:1rem">
      Would you play again with these players? (${remaining} game${remaining !== 1 ? "s" : ""} pending)
    </p>
    ${form.players.map(p => `
      <div class="karma-row" id="karma-row-${p.id}">
        <div class="karma-avatar">${p.name.split(" ").map(w => w[0] || "").join("").slice(0,2).toUpperCase()}</div>
        <div class="karma-name">${escHtml(p.name)}</div>
        <div class="karma-btns">
          <button class="karma-btn karma-yes-btn" id="karma-yes-${p.id}" onclick="setKarmaVote(${p.id}, true)">👍 Yes</button>
          <button class="karma-btn karma-no-btn"  id="karma-no-${p.id}"  onclick="setKarmaVote(${p.id}, false)">👎 No</button>
        </div>
      </div>`).join("")}`;
}

function setKarmaVote(targetId, value) {
  karmaVotes[targetId] = value;
  const yesBtn = el(`karma-yes-${targetId}`);
  const noBtn  = el(`karma-no-${targetId}`);
  if (yesBtn) yesBtn.classList.toggle("selected", value === true);
  if (noBtn)  noBtn.classList.toggle("selected",  value === false);
}

async function submitKarmaForm() {
  const form = pendingKarmaForms.find(f => f.game_id === currentKarmaGameId);
  if (!form) { closeKarmaModal(); return; }

  // Ensure all 5 players are voted on
  const unvoted = form.players.filter(p => karmaVotes[p.id] === undefined);
  if (unvoted.length > 0) {
    showAlert("karma-modal-body", `Please vote for all players (${unvoted.length} remaining).`);
    // Highlight unvoted rows
    unvoted.forEach(p => {
      const row = el(`karma-row-${p.id}`);
      if (row) row.style.outline = "1px solid #e74c3c";
    });
    return;
  }

  const votes = form.players.map(p => ({ target_id: p.id, would_play_again: karmaVotes[p.id] }));
  try {
    await API.karma.submit(currentKarmaGameId, { votes });
    // Remove this form from pending and show next if any
    pendingKarmaForms = pendingKarmaForms.filter(f => f.game_id !== currentKarmaGameId);
    karmaVotes = {};
    if (pendingKarmaForms.length > 0) {
      currentKarmaGameId = pendingKarmaForms[0].game_id;
      renderKarmaForm(pendingKarmaForms[0]);
    } else {
      el("nav-karma").style.display = "none";
      closeKarmaModal();
    }
    el("karma-count").textContent = pendingKarmaForms.length;
  } catch (err) {
    alert("Error submitting karma: " + err.message);
  }
}

function closeKarmaModal() {
  el("karma-modal-overlay").style.display = "none";
  karmaVotes = {};
  currentKarmaGameId = null;
}

// ---- Bootstrap ----
document.addEventListener("DOMContentLoaded", () => {
  el("login-form").addEventListener("submit", handleLogin);
  el("forgot-form").addEventListener("submit", handleForgot);
  el("reset-form").addEventListener("submit", handleReset);
  checkAuth();
});
