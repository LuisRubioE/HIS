/* ============================================================
   API client – Here I Stand
   ============================================================ */

const API_BASE = "";

// Auth is sent BOTH ways for maximum compatibility: the HttpOnly `his_session`
// cookie (via credentials:'include') AND a Bearer token from localStorage. Some
// environments (in-app browsers, some PWAs) don't persist the cookie, so the
// Bearer header keeps those users logged in. The backend accepts either.
function getToken()       { return localStorage.getItem("his_token"); }
function setToken(t)      { localStorage.setItem("his_token", t); }
function clearToken()     { localStorage.removeItem("his_token"); }

async function apiFetch(path, options = {}) {
  const token  = getToken();
  const method = (options.method || "GET").toUpperCase();
  const headers = { ...(options.headers || {}) };
  // Only set Content-Type for requests that carry a body (POST/PUT/PATCH).
  // Sending it on GET triggers a CORS preflight that can hang without auth.
  if (method !== "GET" && method !== "HEAD" && method !== "DELETE") {
    headers["Content-Type"] = "application/json";
  }
  if (token) headers["Authorization"] = `Bearer ${token}`;

  const controller = new AbortController();
  // Default 20s covers most calls; report/edit result and ratings recalculation
  // legitimately need longer on large histories — pass options.timeoutMs to override.
  const tid = setTimeout(() => controller.abort(), options.timeoutMs || 20000);

  try {
    const res = await fetch(`${API_BASE}${path}`, {
      ...options,
      method,
      headers,
      credentials: "include",   // also send the session cookie when available
      body: options.body ? JSON.stringify(options.body) : undefined,
      signal: controller.signal,
    });
    clearTimeout(tid);
    if (res.status === 204) return null;
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      const msg = data.detail || `Error ${res.status}`;
      throw new Error(Array.isArray(msg) ? msg.map(e => e.msg).join(", ") : msg);
    }
    return data;
  } catch (err) {
    clearTimeout(tid);
    if (err.name === "AbortError") throw new Error("Request timed out — please try again");
    throw err;
  }
}

const API = {
  auth: {
    login:          (body) => apiFetch("/api/auth/login",          { method: "POST", body }),
    me:             ()     => apiFetch("/api/auth/me"),
    forgotPassword: (body) => apiFetch("/api/auth/forgot-password",{ method: "POST", body }),
    resetPassword:  (body) => apiFetch("/api/auth/reset-password", { method: "POST", body }),
    changePassword: (body) => apiFetch("/api/auth/me/password",    { method: "PUT",  body }),
    logout:         ()     => apiFetch("/api/auth/logout",         { method: "POST" }),
    logoutAll:      ()     => apiFetch("/api/auth/logout-all",     { method: "POST" }),
  },
  users: {
    list:            ()               => apiFetch("/api/users/"),
    listAll:         ()               => apiFetch("/api/users/?include_inactive=true"),
    community:       ()               => apiFetch("/api/users/community"),
    map:             ()               => apiFetch("/api/users/map"),
    ranking:         (game="his")     => apiFetch(`/api/users/ranking?game=${game}`),
    get:             (id)             => apiFetch(`/api/users/${id}`),
    profile:         (id, game="his") => apiFetch(`/api/users/${id}/profile?game=${game}`),
    create:          (body)           => apiFetch("/api/users/",    { method: "POST", body }),
    update:          (id, body)       => apiFetch(`/api/users/${id}`, { method: "PUT",  body }),
    delete:          (id)             => apiFetch(`/api/users/${id}`, { method: "DELETE" }),
    updateMyProfile: (body)           => apiFetch("/api/users/me/profile", { method: "PATCH", body }),
    setLang:         (lang_pref)      => apiFetch("/api/users/me/profile", { method: "PATCH", body: { lang_pref }, keepalive: true }),   // the page reloads meanwhile
  },
  games: {
    list:         (skip=0, limit=100, game=null, userId=null, tournamentId=null, status=null, moderatorId=null) => apiFetch(`/api/games/?skip=${skip}&limit=${limit}${game ? "&game="+game : ""}${userId ? "&user_id="+userId : ""}${tournamentId ? "&tournament_id="+tournamentId : ""}${status ? "&status="+status : ""}${moderatorId ? "&moderator_id="+moderatorId : ""}`),
    get:          (id)               => apiFetch(`/api/games/${id}`),
    create:       (body)             => apiFetch("/api/games/",             { method: "POST", body }),
    reportResult: (id, body)         => apiFetch(`/api/games/${id}/result`, { method: "POST", body, timeoutMs: 90000 }),
    editResult:   (id, body)         => apiFetch(`/api/games/${id}/result`, { method: "PUT",  body, timeoutMs: 90000 }),
    recalculate:  ()                  => apiFetch("/api/games/recalculate-ratings", { method: "POST", timeoutMs: 120000 }),
    reopen:     (id)        => apiFetch(`/api/games/${id}/reopen`, { method: "POST" }),
    patch:      (id, body)  => apiFetch(`/api/games/${id}`,        { method: "PATCH", body }),
    delete:     (id)        => apiFetch(`/api/games/${id}`,        { method: "DELETE" }),
    addSubstitution:    (id, body)    => apiFetch(`/api/games/${id}/substitutions`,         { method: "POST",   body }),
    removeSubstitution: (id, subId)   => apiFetch(`/api/games/${id}/substitutions/${subId}`, { method: "DELETE" }),
    patchSubstitution:  (id, subId, body) => apiFetch(`/api/games/${id}/substitutions/${subId}`, { method: "PATCH", body }),
  },
  tournaments: {
    list:   ()     => apiFetch("/api/tournaments/"),
    get:    (id)   => apiFetch(`/api/tournaments/${id}`),
    create: (body) => apiFetch("/api/tournaments/",       { method: "POST",  body }),
    patch:  (id, body) => apiFetch(`/api/tournaments/${id}`, { method: "PATCH", body }),
    delete: (id)   => apiFetch(`/api/tournaments/${id}`,  { method: "DELETE" }),
    start:  (id)   => apiFetch(`/api/tournaments/${id}/start`,  { method: "PATCH" }),
    close:  (id, body) => apiFetch(`/api/tournaments/${id}/close`,  { method: "POST", body }),
    reopen: (id)   => apiFetch(`/api/tournaments/${id}/reopen`, { method: "POST" }),
    addPlayer:    (id, userId) => apiFetch(`/api/tournaments/${id}/players${userId ? "?user_id="+userId : ""}`, { method: "POST" }),
    removePlayer: (id, userId) => apiFetch(`/api/tournaments/${id}/players/${userId}`, { method: "DELETE" }),
    undisqualify:  (id, userId)       => apiFetch(`/api/tournaments/${id}/players/${userId}/undisqualify`, { method: "POST" }),
    patchPlayer:   (id, userId, body) => apiFetch(`/api/tournaments/${id}/players/${userId}`,             { method: "PATCH", body }),
    createPlanned: (id, body)         => apiFetch(`/api/tournaments/${id}/planned`,                       { method: "POST", body }),
    updatePlanned: (id, pid, body)    => apiFetch(`/api/tournaments/${id}/planned/${pid}`,                { method: "PUT", body }),
    deletePlanned: (id, pid)          => apiFetch(`/api/tournaments/${id}/planned/${pid}`,                { method: "DELETE" }),
    startPlanned:  (id, pid)          => apiFetch(`/api/tournaments/${id}/planned/${pid}/start`,          { method: "POST" }),
  },
  series: {
    list: () => apiFetch("/api/tournament-series/"),
    create: (body) => apiFetch("/api/tournament-series/", { method: "POST", body }),
  },
  karma: {
    pending: ()         => apiFetch("/api/karma/pending"),
    submit:  (id, body) => apiFetch(`/api/karma/${id}`, { method: "POST", body }),
  },
  lobby: {
    list:    ()              => apiFetch("/api/lobby/"),
    get:     (id)            => apiFetch(`/api/lobby/${id}`),
    create:  (body)          => apiFetch("/api/lobby/",                 { method: "POST",   body }),
    join:    (id, body)      => apiFetch(`/api/lobby/${id}/join`,       { method: "POST",   body }),
    respond: (id, body)      => apiFetch(`/api/lobby/${id}/respond`,    { method: "POST",   body }),
    leave:   (id)            => apiFetch(`/api/lobby/${id}/leave`,      { method: "DELETE" }),
    kickSeat:(id, userId)   => apiFetch(`/api/lobby/${id}/seats/${userId}`, { method: "DELETE" }),
    cancel:  (id)            => apiFetch(`/api/lobby/${id}/cancel`,     { method: "POST" }),
    invite:  (id, body)      => apiFetch(`/api/lobby/${id}/invite`,     { method: "POST",   body }),
    edit:    (id, body)      => apiFetch(`/api/lobby/${id}`,            { method: "PATCH",  body }),
  },
  notifications: {
    count:   ()   => apiFetch("/api/notifications/count"),
    list:    ()   => apiFetch("/api/notifications/"),
    read:    (id) => apiFetch(`/api/notifications/${id}/read`, { method: "PUT" }),
    readAll: ()   => apiFetch("/api/notifications/read-all",   { method: "PUT" }),
  },
  stats: {
    get: (gameType, skilled = false, minRating = 5000) =>
      apiFetch(`/api/stats/${gameType}${skilled ? `?skilled=true&min_rating=${minRating}` : ""}`),
  },
  cities: {
    list:    () => apiFetch("/api/cities/"),
    nearest: (lat, lon) => apiFetch(
      "/api/cities/nearest" + (lat != null && lon != null ? `?lat=${lat}&lon=${lon}` : "")
    ),
    nearMe: (lat, lon) => apiFetch(
      "/api/cities/near-me" + (lat != null && lon != null ? `?lat=${lat}&lon=${lon}` : "")
    ),
  },
  registrations: {
    submit:  (body)          => apiFetch("/api/registrations/",                          { method: "POST", body }),
    list:    (status="pending") => apiFetch(`/api/admin/registrations/?status_filter=${status}`),
    review:  (id, body)     => apiFetch(`/api/admin/registrations/${id}/review`,        { method: "POST", body }),
  },
  adminLog: {
    // params: { type, user, actor, from, to, limit, offset } → { total, entries, has_more }
    list:   (params = {}) => apiFetch("/api/admin/log/?" + new URLSearchParams(
              Object.entries(params).filter(([, v]) => v !== undefined && v !== null && v !== ""))),
  },
  adminDashboard: {
    overview: () => apiFetch("/api/admin/dashboard/overview"),
    users:    () => apiFetch("/api/admin/dashboard/users"),
    user:     (id) => apiFetch(`/api/admin/dashboard/users/${id}`),
  },
  activity: {
    recent: (limit = 3) => apiFetch(`/api/activity/recent?limit=${limit}`),
  },
  birthdays: {
    upcoming: (limit = 5) => apiFetch(`/api/users/birthdays?limit=${limit}`),
    today:    ()          => apiFetch(`/api/users/birthdays/today`),
  },
  adminImport: {
    upload: async (endpoint, file, extraFields = {}) => {
      const form  = new FormData();
      form.append("file", file);
      for (const [k, v] of Object.entries(extraFields)) form.append(k, v);
      const res = await fetch(endpoint, {
        method: "POST",
        credentials: "include",
        headers: getToken() ? { Authorization: `Bearer ${getToken()}` } : {},
        body: form,
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        const msg = data.detail || `Error ${res.status}`;
        throw new Error(typeof msg === "string" ? msg : JSON.stringify(msg));
      }
      return data;
    },
    importSeries:      (file) => API.adminImport.upload("/api/admin/import/series",   file),
    importSeasons:     (file) => API.adminImport.upload("/api/admin/import/seasons",  file),
    importTournaments: (file) => API.adminImport.upload("/api/admin/import/seasons",  file),  // alias
    importPlayers:     (file) => API.adminImport.upload("/api/admin/import/players",  file),
    importGames: (file, gameType) =>
      API.adminImport.upload(`/api/admin/import/games?game_type=${gameType}`, file),
    reset: () => {
      return fetch("/api/admin/import/reset", {
        method: "POST",
        credentials: "include",
        headers: getToken() ? { Authorization: `Bearer ${getToken()}` } : {},
      }).then(async res => {
        const data = await res.json().catch(() => ({}));
        if (!res.ok) {
          const msg = data.detail || `Error ${res.status}`;
          throw new Error(typeof msg === "string" ? msg : JSON.stringify(msg));
        }
        return data;
      });
    },
    backup:  () => fetch("/api/admin/import/backup", { credentials: "include", headers: getToken() ? { Authorization: `Bearer ${getToken()}` } : {} })
      .then(async res => {
        if (!res.ok) {
          const data = await res.json().catch(() => ({}));
          throw new Error(typeof data.detail === "string" ? data.detail : "Backup failed");
        }
        return res;
      }),
    restore: (file) => API.adminImport.upload("/api/admin/import/restore", file),
    restoreStatus: (jobId) => apiFetch(`/api/admin/import/restore/status/${jobId}`),
  },
  emailTest: {
    smtp: (body) => apiFetch("/api/admin/email-test/smtp", { method: "POST", body }),
  },
  achievements: {
    list:    (game = "his") => apiFetch(`/api/achievements/?game=${game}`),
    get:     (id)           => apiFetch(`/api/achievements/${id}`),
    byUser:  (userId)       => apiFetch(`/api/achievements/by-user/${userId}`),
    create:  (body)         => apiFetch("/api/achievements/",        { method: "POST",  body }),
    update:  (id, body)     => apiFetch(`/api/achievements/${id}`,   { method: "PATCH", body }),
    delete:  (id)           => apiFetch(`/api/achievements/${id}`,   { method: "DELETE" }),
    grant:   (id, body)     => apiFetch(`/api/achievements/${id}/awards`, { method: "POST", body }),
    revoke:  (awardId)      => apiFetch(`/api/achievements/awards/${awardId}`, { method: "DELETE" }),
    imageUrl: (id)          => `/api/achievements/${id}/image`,
    uploadImage: async (id, file) => {
      const form = new FormData();
      form.append("file", file);
      const res = await fetch(`/api/achievements/${id}/image`, {
        method: "POST",
        credentials: "include",
        headers: getToken() ? { Authorization: `Bearer ${getToken()}` } : {},
        body: form,
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        const msg = data.detail || `Error ${res.status}`;
        throw new Error(typeof msg === "string" ? msg : JSON.stringify(msg));
      }
      return data;
    },
  },
};
