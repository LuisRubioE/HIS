/* ============================================================
   Here I Stand – Main SPA controller
   ============================================================ */

const FACTIONS = ["ottoman", "hapsburg", "england", "france", "papacy", "protestant"];
const FACTION_NAMES = {
  ottoman: "Imperio Otomano",
  hapsburg: "Habsburgo",
  england: "Inglaterra",
  france: "Francia",
  papacy: "Papado",
  protestant: "Protestantes",
};

// ---- App state ----
let currentUser = null;
let allUsers = [];

// ---- Utility ----
function el(id) { return document.getElementById(id); }

function showAlert(containerId, msg, type = "error") {
  const c = el(containerId);
  if (!c) return;
  c.innerHTML = `<div class="alert alert-${type}">${escHtml(msg)}</div>`;
}

function clearAlert(containerId) {
  const c = el(containerId);
  if (c) c.innerHTML = "";
}

function escHtml(str) {
  return String(str)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function factionBadge(faction) {
  const name = FACTION_NAMES[faction] || faction;
  return `<span class="faction-${faction}"><span class="faction-dot dot-${faction}"></span>${escHtml(name)}</span>`;
}

function roleBadge(role) {
  return role === "admin"
    ? `<span class="badge badge-admin">Admin</span>`
    : `<span class="badge badge-player">Jugador</span>`;
}

function statusBadge(status) {
  const map = {
    in_progress: ["badge-in-progress", "En curso"],
    completed: ["badge-completed", "Completada"],
    pending: ["badge-in-progress", "Pendiente"],
    cancelled: ["badge-completed", "Cancelada"],
    upcoming: ["badge-player", "Próximamente"],
  };
  const [cls, label] = map[status] || ["badge-completed", status];
  return `<span class="badge ${cls}">${label}</span>`;
}

function eloChange(before, after) {
  if (before == null || after == null) return "";
  const delta = Math.round(after - before);
  const cls = delta >= 0 ? "up" : "down";
  const sign = delta >= 0 ? "+" : "";
  return `<span class="elo-delta ${cls}">${sign}${delta}</span>`;
}

function timeAgo(isoString) {
  if (!isoString) return "—";
  const diff = (Date.now() - new Date(isoString + (isoString.endsWith("Z") ? "" : "Z")).getTime()) / 1000;
  if (diff < 60) return "hace un momento";
  if (diff < 3600) return `hace ${Math.floor(diff / 60)} min`;
  if (diff < 86400) return `hace ${Math.floor(diff / 3600)} h`;
  return `hace ${Math.floor(diff / 86400)} días`;
}

// ---- Routing ----
function showPage(pageId) {
  document.querySelectorAll(".page").forEach(p => p.classList.remove("active"));
  const page = el(pageId);
  if (page) page.classList.add("active");

  document.querySelectorAll(".nav-links a").forEach(a => {
    a.classList.toggle("active-link", a.dataset.page === pageId);
  });
}

function navigate(pageId) {
  showPage(pageId);
  if (pageId === "page-dashboard") loadDashboard();
  if (pageId === "page-ranking") loadRanking();
  if (pageId === "page-games") loadGames();
  if (pageId === "page-new-game") loadNewGame();
  if (pageId === "page-tournaments") loadTournaments();
  if (pageId === "page-admin") loadAdmin();
}

// ---- Auth ----
async function checkAuth() {
  const token = getToken();
  if (!token) { showAuthPage(); return; }
  try {
    currentUser = await API.auth.me();
    showAppPage();
    navigate("page-dashboard");
  } catch {
    clearToken();
    showAuthPage();
  }
}

function showAuthPage() {
  el("app-shell").style.display = "none";
  el("auth-shell").style.display = "flex";
  showAuthTab("login");
}

function showAppPage() {
  el("auth-shell").style.display = "none";
  el("app-shell").style.display = "flex";
  updateNav();
}

function updateNav() {
  el("nav-username").textContent = currentUser.username;
  el("nav-admin-link").style.display = currentUser.role === "admin" ? "" : "none";
}

function showAuthTab(tab) {
  el("auth-login").style.display = tab === "login" ? "" : "none";
  el("auth-register").style.display = tab === "register" ? "" : "none";
  el("tab-login").classList.toggle("active", tab === "login");
  el("tab-register").classList.toggle("active", tab === "register");
}

// ---- Login form ----
async function handleLogin(e) {
  e.preventDefault();
  clearAlert("login-alert");
  const btn = el("login-btn");
  btn.disabled = true;
  btn.textContent = "Entrando...";
  try {
    const data = await API.auth.login({
      username: el("login-username").value.trim(),
      password: el("login-password").value,
    });
    setToken(data.access_token);
    currentUser = await API.auth.me();
    showAppPage();
    navigate("page-dashboard");
  } catch (err) {
    showAlert("login-alert", err.message);
  } finally {
    btn.disabled = false;
    btn.textContent = "Entrar";
  }
}

// ---- Register form ----
async function handleRegister(e) {
  e.preventDefault();
  clearAlert("register-alert");
  const btn = el("register-btn");
  btn.disabled = true;
  btn.textContent = "Registrando...";
  try {
    await API.auth.register({
      username: el("register-username").value.trim(),
      email: el("register-email").value.trim(),
      password: el("register-password").value,
    });
    showAlert("register-alert", "Cuenta creada. Ahora puedes iniciar sesión.", "success");
    setTimeout(() => showAuthTab("login"), 1500);
  } catch (err) {
    showAlert("register-alert", err.message);
  } finally {
    btn.disabled = false;
    btn.textContent = "Crear cuenta";
  }
}

function handleLogout() {
  clearToken();
  currentUser = null;
  showAuthPage();
}

// ---- Dashboard ----
async function loadDashboard() {
  const stats = el("dash-stats");
  const recent = el("dash-recent");
  stats.innerHTML = `<div class="loader"><div class="spinner"></div> Cargando...</div>`;
  recent.innerHTML = "";

  try {
    const [games, ranking] = await Promise.all([
      API.games.list(0, 5),
      API.users.ranking(),
    ]);

    // Personal stats
    const myRank = ranking.findIndex(u => u.id === currentUser.id) + 1;
    const myStats = ranking.find(u => u.id === currentUser.id);
    const totalGames = games.length;

    stats.innerHTML = `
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
          <div class="stat-label">Partidas</div>
        </div>
        <div class="stat-card">
          <div class="stat-value">${currentUser.games_won}</div>
          <div class="stat-label">Victorias</div>
        </div>
      </div>
    `;

    // Recent games
    if (games.length === 0) {
      recent.innerHTML = `<div class="loader">Aún no hay partidas registradas.</div>`;
      return;
    }
    recent.innerHTML = `
      <h3 style="margin-bottom:0.8rem">Últimas partidas</h3>
      <div class="table-wrap">
        <table>
          <thead><tr>
            <th>Fecha</th><th>Estado</th><th>Ganador</th><th>Jugadores</th>
          </tr></thead>
          <tbody>
            ${games.map(g => `
              <tr style="cursor:pointer" onclick="showGameDetail(${g.id})">
                <td>${timeAgo(g.created_at)}</td>
                <td>${statusBadge(g.status)}</td>
                <td>${g.winning_faction ? factionBadge(g.winning_faction) : "—"}</td>
                <td>${g.players.map(p => escHtml(p.username)).join(", ")}</td>
              </tr>`).join("")}
          </tbody>
        </table>
      </div>
    `;
  } catch (err) {
    stats.innerHTML = `<div class="alert alert-error">${escHtml(err.message)}</div>`;
  }
}

// ---- Ranking ----
async function loadRanking() {
  const cont = el("ranking-content");
  cont.innerHTML = `<div class="loader"><div class="spinner"></div> Cargando...</div>`;
  try {
    const ranking = await API.users.ranking();
    if (ranking.length === 0) {
      cont.innerHTML = `<div class="loader">Aún no hay jugadores con partidas.</div>`;
      return;
    }
    cont.innerHTML = `
      <div class="table-wrap">
        <table>
          <thead><tr>
            <th>#</th><th>Jugador</th><th>ELO</th><th>Partidas</th><th>Victorias</th><th>% Victoria</th>
          </tr></thead>
          <tbody>
            ${ranking.map((u, i) => {
              const winRate = u.games_played > 0 ? Math.round(u.games_won / u.games_played * 100) : 0;
              const isMe = u.id === currentUser.id;
              return `<tr ${isMe ? 'style="background:rgba(200,168,75,0.08)"' : ""}>
                <td><strong>${i + 1}</strong></td>
                <td><strong>${escHtml(u.username)}</strong>${isMe ? ' <small>(tú)</small>' : ""}</td>
                <td><span class="elo-badge">${Math.round(u.elo_rating)}</span></td>
                <td>${u.games_played}</td>
                <td>${u.games_won}</td>
                <td>${winRate}%</td>
              </tr>`;
            }).join("")}
          </tbody>
        </table>
      </div>
    `;
  } catch (err) {
    cont.innerHTML = `<div class="alert alert-error">${escHtml(err.message)}</div>`;
  }
}

// ---- Games list ----
async function loadGames() {
  const cont = el("games-content");
  cont.innerHTML = `<div class="loader"><div class="spinner"></div> Cargando...</div>`;
  try {
    const games = await API.games.list(0, 50);
    if (games.length === 0) {
      cont.innerHTML = `<div class="loader">Aún no hay partidas registradas.</div>`;
      return;
    }
    cont.innerHTML = `
      <div class="table-wrap">
        <table>
          <thead><tr>
            <th>ID</th><th>Fecha</th><th>Estado</th><th>Ganador</th><th>Jugadores</th><th></th>
          </tr></thead>
          <tbody>
            ${games.map(g => `
              <tr>
                <td>#${g.id}</td>
                <td>${timeAgo(g.created_at)}</td>
                <td>${statusBadge(g.status)}</td>
                <td>${g.winning_faction ? factionBadge(g.winning_faction) : "—"}</td>
                <td>${g.players.map(p => escHtml(p.username)).join(", ")}</td>
                <td>
                  ${g.status === "in_progress" ? `<button class="btn btn-primary" onclick="openReportResult(${g.id})">Reportar</button>` : `<button class="btn btn-ghost" onclick="showGameDetail(${g.id})">Ver</button>`}
                </td>
              </tr>`).join("")}
          </tbody>
        </table>
      </div>
    `;
  } catch (err) {
    cont.innerHTML = `<div class="alert alert-error">${escHtml(err.message)}</div>`;
  }
}

// ---- New game form ----
async function loadNewGame() {
  const cont = el("new-game-content");
  cont.innerHTML = `<div class="loader"><div class="spinner"></div> Cargando jugadores...</div>`;
  try {
    allUsers = await API.users.list();
    renderNewGameForm();
  } catch (err) {
    cont.innerHTML = `<div class="alert alert-error">${escHtml(err.message)}</div>`;
  }
}

function renderNewGameForm() {
  const userOptions = allUsers
    .map(u => `<option value="${u.id}">${escHtml(u.username)} (ELO: ${Math.round(u.elo_rating)})</option>`)
    .join("");

  const playerSlots = FACTIONS.map((faction, i) => `
    <div class="player-slot">
      <div class="player-slot-title">${factionBadge(faction)}</div>
      <select id="slot-user-${i}" required>
        <option value="">— Seleccionar jugador —</option>
        ${userOptions}
      </select>
    </div>
  `).join("");

  el("new-game-content").innerHTML = `
    <div id="new-game-alert"></div>
    <p style="margin-bottom:1rem;color:var(--text-muted)">
      Asigna un jugador a cada facción para registrar la partida.
    </p>
    <div class="players-grid">${playerSlots}</div>
    <div class="form-group" style="margin-top:1rem">
      <label>Notas (opcional)</label>
      <textarea id="game-notes" rows="2" placeholder="Observaciones sobre la partida..."></textarea>
    </div>
    <button class="btn btn-primary" onclick="submitNewGame()">Registrar partida</button>
  `;
}

async function submitNewGame() {
  clearAlert("new-game-alert");
  const players = FACTIONS.map((faction, i) => ({
    user_id: parseInt(el(`slot-user-${i}`).value),
    faction,
  }));

  const missing = players.filter(p => isNaN(p.user_id));
  if (missing.length > 0) {
    showAlert("new-game-alert", "Debes asignar un jugador a cada facción.");
    return;
  }

  const userIds = players.map(p => p.user_id);
  if (new Set(userIds).size !== 6) {
    showAlert("new-game-alert", "No puedes repetir jugadores. Cada jugador solo puede controlar una facción.");
    return;
  }

  try {
    const game = await API.games.create({
      players,
      notes: el("game-notes").value || null,
    });
    showAlert("new-game-alert", `Partida #${game.id} registrada correctamente.`, "success");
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
  } catch (err) {
    alert("Error al cargar la partida: " + err.message);
  }
}

function renderReportModal() {
  const g = reportingGame;
  el("report-modal-title").textContent = `Reportar resultado – Partida #${g.id}`;

  const factionOpts = g.players
    .map(p => `<option value="${escHtml(p.faction)}">${FACTION_NAMES[p.faction]} (${escHtml(p.username)})</option>`)
    .join("");

  const vpRows = g.players.map(p => `
    <tr>
      <td>${factionBadge(p.faction)} ${escHtml(p.username)}</td>
      <td><input type="number" id="vp-${p.user_id}" min="0" max="99" placeholder="VP" style="width:80px"></td>
    </tr>
  `).join("");

  el("report-modal-body").innerHTML = `
    <div id="report-alert"></div>
    <div class="form-group">
      <label>Facción ganadora</label>
      <select id="report-winner">${factionOpts}</select>
    </div>
    <div class="form-group">
      <label>Puntos de Victoria (opcional)</label>
      <table style="margin-bottom:0.5rem"><tbody>${vpRows}</tbody></table>
    </div>
    <div class="form-group">
      <label>Notas (opcional)</label>
      <textarea id="report-notes" rows="2"></textarea>
    </div>
  `;
}

async function submitReport() {
  clearAlert("report-alert");
  const winning_faction = el("report-winner").value;
  const player_vp = reportingGame.players.map(p => ({
    user_id: p.user_id,
    victory_points: parseInt(el(`vp-${p.user_id}`).value) || null,
  }));

  try {
    await API.games.reportResult(reportingGameId, {
      winning_faction,
      player_vp,
      notes: el("report-notes").value || null,
    });
    closeReportModal();
    navigate("page-games");
  } catch (err) {
    showAlert("report-alert", err.message);
  }
}

function closeReportModal() {
  el("report-modal-overlay").style.display = "none";
  reportingGameId = null;
  reportingGame = null;
}

// ---- Game detail modal ----
async function showGameDetail(gameId) {
  try {
    const g = await API.games.get(gameId);
    el("detail-modal-title").textContent = `Partida #${g.id}`;
    el("detail-modal-body").innerHTML = `
      <p>${statusBadge(g.status)} ${g.winning_faction ? "Ganador: " + factionBadge(g.winning_faction) : ""}</p>
      <p style="margin:0.5rem 0;color:var(--text-muted)">${timeAgo(g.created_at)}</p>
      ${g.notes ? `<p style="font-style:italic;margin-bottom:0.8rem">${escHtml(g.notes)}</p>` : ""}
      <div class="table-wrap">
        <table>
          <thead><tr><th>Jugador</th><th>Facción</th><th>VP</th><th>ELO antes</th><th>ELO después</th></tr></thead>
          <tbody>
            ${g.players.map(p => `
              <tr>
                <td>${escHtml(p.username)}</td>
                <td>${factionBadge(p.faction)}</td>
                <td>${p.victory_points != null ? p.victory_points : "—"}</td>
                <td>${p.elo_before != null ? Math.round(p.elo_before) : "—"}</td>
                <td>${p.elo_after != null ? Math.round(p.elo_after) + eloChange(p.elo_before, p.elo_after) : "—"}</td>
              </tr>`).join("")}
          </tbody>
        </table>
      </div>
    `;
    el("detail-modal-overlay").style.display = "flex";
  } catch (err) {
    alert("Error: " + err.message);
  }
}

function closeDetailModal() {
  el("detail-modal-overlay").style.display = "none";
}

// ---- Tournaments ----
async function loadTournaments() {
  const cont = el("tournaments-content");
  cont.innerHTML = `<div class="loader"><div class="spinner"></div> Cargando...</div>`;
  try {
    const list = await API.tournaments.list();

    const adminSection = currentUser.role === "admin" ? `
      <div class="card" style="margin-bottom:1.5rem">
        <h3>Crear torneo</h3>
        <div id="tournament-create-alert"></div>
        <div class="form-group"><label>Nombre</label><input id="t-name" placeholder="Nombre del torneo"></div>
        <div class="form-group"><label>Descripción</label><textarea id="t-desc" rows="2"></textarea></div>
        <button class="btn btn-primary" onclick="createTournament()">Crear</button>
      </div>` : "";

    if (list.length === 0) {
      cont.innerHTML = adminSection + `<div class="loader">No hay torneos todavía.</div>`;
      return;
    }

    const rows = list.map(t => `
      <tr>
        <td>${escHtml(t.name)}</td>
        <td>${statusBadge(t.status)}</td>
        <td>${t.description ? escHtml(t.description) : "—"}</td>
        <td>${timeAgo(t.created_at)}</td>
        <td>
          ${currentUser.role === "admin" && t.status === "upcoming"
            ? `<button class="btn btn-primary" onclick="startTournament(${t.id})">Iniciar</button>` : ""}
          ${currentUser.role === "admin" && t.status === "in_progress"
            ? `<button class="btn btn-danger" onclick="endTournament(${t.id})">Finalizar</button>` : ""}
        </td>
      </tr>`).join("");

    cont.innerHTML = adminSection + `
      <div class="table-wrap">
        <table>
          <thead><tr><th>Nombre</th><th>Estado</th><th>Descripción</th><th>Creado</th><th></th></tr></thead>
          <tbody>${rows}</tbody>
        </table>
      </div>`;
  } catch (err) {
    cont.innerHTML = `<div class="alert alert-error">${escHtml(err.message)}</div>`;
  }
}

async function createTournament() {
  clearAlert("tournament-create-alert");
  const name = el("t-name").value.trim();
  if (!name) { showAlert("tournament-create-alert", "El nombre es obligatorio."); return; }
  try {
    await API.tournaments.create({ name, description: el("t-desc").value || null });
    showAlert("tournament-create-alert", "Torneo creado.", "success");
    setTimeout(() => loadTournaments(), 1000);
  } catch (err) {
    showAlert("tournament-create-alert", err.message);
  }
}

async function startTournament(id) {
  try { await API.tournaments.start(id); loadTournaments(); } catch (err) { alert(err.message); }
}
async function endTournament(id) {
  if (!confirm("¿Finalizar este torneo?")) return;
  try { await API.tournaments.end(id); loadTournaments(); } catch (err) { alert(err.message); }
}

// ---- Admin panel ----
async function loadAdmin() {
  if (currentUser.role !== "admin") { navigate("page-dashboard"); return; }
  const cont = el("admin-content");
  cont.innerHTML = `<div class="loader"><div class="spinner"></div> Cargando...</div>`;
  try {
    const users = await API.users.list();
    cont.innerHTML = `
      <div class="table-wrap">
        <table>
          <thead><tr><th>Usuario</th><th>Email</th><th>Rol</th><th>ELO</th><th>Partidas</th><th>Acciones</th></tr></thead>
          <tbody>
            ${users.map(u => `
              <tr>
                <td>${escHtml(u.username)}</td>
                <td>${escHtml(u.email)}</td>
                <td>${roleBadge(u.role)}</td>
                <td>${Math.round(u.elo_rating)}</td>
                <td>${u.games_played}</td>
                <td>
                  ${u.id !== currentUser.id ? `
                    <button class="btn btn-ghost" onclick="toggleAdmin(${u.id}, '${u.role}')">
                      ${u.role === "admin" ? "→ Jugador" : "→ Admin"}
                    </button>` : "<small>(tú)</small>"}
                </td>
              </tr>`).join("")}
          </tbody>
        </table>
      </div>
    `;
  } catch (err) {
    cont.innerHTML = `<div class="alert alert-error">${escHtml(err.message)}</div>`;
  }
}

async function toggleAdmin(userId, currentRole) {
  const newRole = currentRole === "admin" ? "player" : "admin";
  try {
    await API.users.changeRole(userId, newRole);
    loadAdmin();
  } catch (err) {
    alert(err.message);
  }
}

// ---- Bootstrap ----
document.addEventListener("DOMContentLoaded", () => {
  // Auth form events
  el("login-form").addEventListener("submit", handleLogin);
  el("register-form").addEventListener("submit", handleRegister);

  checkAuth();
});
