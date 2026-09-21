/* Achievements grid patch:
   1) Inject the description text under each card's name (.ach-card-desc).
   2) Add a live search box above the grid that filters cards by code,
      name or description (case-insensitive substring match).
   Loaded after app.js. Idempotent — safe to run on every mutation. */
(function () {
  let byId = null;
  let currentQuery = "";

  async function loadDescriptions() {
    if (byId) return byId;
    byId = {};
    try {
      const list =
        typeof API !== "undefined" && API.achievements && API.achievements.list
          ? await API.achievements.list("his")
          : await fetch("/api/achievements/?game=his").then(function (r) {
              return r.json();
            });
      for (const a of list) byId[a.id] = a.description || "";
    } catch (e) {
      /* leave byId empty; nothing to inject */
    }
    return byId;
  }

  function idFromCard(card) {
    const oc = card.getAttribute && card.getAttribute("onclick");
    if (!oc) return null;
    const m = oc.match(/showAchievementDetail\((\d+)\)/);
    return m ? parseInt(m[1], 10) : null;
  }

  async function injectDescriptions() {
    const cards = document.querySelectorAll(".ach-card");
    if (!cards.length) return;
    const map = await loadDescriptions();
    cards.forEach(function (card) {
      if (card.querySelector(".ach-card-desc")) return;
      const id = idFromCard(card);
      if (id == null) return;
      const desc = map[id];
      if (!desc) return;
      const nameEl = card.querySelector(".ach-card-name");
      if (!nameEl) return;
      const div = document.createElement("div");
      div.className = "ach-card-desc";
      div.textContent = desc;
      nameEl.parentNode.insertBefore(div, nameEl.nextSibling);
    });
  }

  function filterCards() {
    const q = currentQuery.trim().toLowerCase();
    document.querySelectorAll(".ach-card").forEach(function (card) {
      if (!q) { card.style.display = ""; return; }
      const name = ((card.querySelector(".ach-card-name") || {}).textContent || "").toLowerCase();
      const code = ((card.querySelector(".ach-card-code") || {}).textContent || "").toLowerCase();
      const desc = ((card.querySelector(".ach-card-desc") || {}).textContent || "").toLowerCase();
      const match = name.indexOf(q) >= 0 || code.indexOf(q) >= 0 || desc.indexOf(q) >= 0;
      card.style.display = match ? "" : "none";
    });
  }

  function ensureSearch() {
    const grid = document.querySelector(".ach-grid");
    if (!grid) return;
    const parent = grid.parentNode;
    if (!parent || parent.querySelector(".ach-search")) return;
    const wrap = document.createElement("div");
    wrap.className = "ach-search-wrap";
    wrap.style.margin = "0 0 1rem 0";
    const input = document.createElement("input");
    input.type = "search";
    input.className = "ach-search";
    input.placeholder = "Search achievements by name, description or code…";
    input.autocomplete = "off";
    input.value = currentQuery;
    input.addEventListener("input", function (e) {
      currentQuery = e.target.value;
      filterCards();
    });
    wrap.appendChild(input);
    parent.insertBefore(wrap, grid);
  }

  async function refresh() {
    ensureSearch();
    await injectDescriptions();
    filterCards();
  }

  // The description map is fetched once and reused. app.js calls this after an
  // achievement is created or edited so the next render re-fetches it, instead
  // of replaying the text the card had before the edit.
  window.achDescCacheReset = function () { byId = null; };

  const obs = new MutationObserver(function () {
    refresh();
  });

  document.addEventListener("DOMContentLoaded", function () {
    obs.observe(document.body, { childList: true, subtree: true });
    refresh();
  });
})();
