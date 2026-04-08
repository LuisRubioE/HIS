/* ============================================================
   API client – Here I Stand
   ============================================================ */

const API_BASE = "";  // Same origin (served by FastAPI)

function getToken() {
  return localStorage.getItem("his_token");
}

function setToken(token) {
  localStorage.setItem("his_token", token);
}

function clearToken() {
  localStorage.removeItem("his_token");
}

async function apiFetch(path, options = {}) {
  const token = getToken();
  const headers = { "Content-Type": "application/json", ...(options.headers || {}) };
  if (token) headers["Authorization"] = `Bearer ${token}`;

  const res = await fetch(`${API_BASE}${path}`, {
    ...options,
    headers,
    body: options.body ? JSON.stringify(options.body) : undefined,
  });

  if (res.status === 204) return null;

  const data = await res.json().catch(() => ({}));

  if (!res.ok) {
    const msg = data.detail || `Error ${res.status}`;
    throw new Error(Array.isArray(msg) ? msg.map(e => e.msg).join(", ") : msg);
  }
  return data;
}

const API = {
  auth: {
    register: (body) => apiFetch("/api/auth/register", { method: "POST", body }),
    login: (body) => apiFetch("/api/auth/login", { method: "POST", body }),
    me: () => apiFetch("/api/auth/me"),
  },
  users: {
    list: () => apiFetch("/api/users/"),
    ranking: () => apiFetch("/api/users/ranking"),
    get: (id) => apiFetch(`/api/users/${id}`),
    changeRole: (id, role) => apiFetch(`/api/users/${id}/role?role=${role}`, { method: "PATCH" }),
    deactivate: (id) => apiFetch(`/api/users/${id}/deactivate`, { method: "PATCH" }),
  },
  games: {
    list: (skip = 0, limit = 20) => apiFetch(`/api/games/?skip=${skip}&limit=${limit}`),
    get: (id) => apiFetch(`/api/games/${id}`),
    create: (body) => apiFetch("/api/games/", { method: "POST", body }),
    reportResult: (id, body) => apiFetch(`/api/games/${id}/result`, { method: "POST", body }),
  },
  tournaments: {
    list: () => apiFetch("/api/tournaments/"),
    get: (id) => apiFetch(`/api/tournaments/${id}`),
    create: (body) => apiFetch("/api/tournaments/", { method: "POST", body }),
    start: (id) => apiFetch(`/api/tournaments/${id}/start`, { method: "PATCH" }),
    end: (id) => apiFetch(`/api/tournaments/${id}/end`, { method: "PATCH" }),
  },
};
