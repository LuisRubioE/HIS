/* Achievements: inject the description text into each card in the grid.
   Loaded after app.js. Watches for cards being rendered and adds a
   .ach-card-desc element (styled from style.css) under the name.
   Idempotent — safe to run on every mutation. */
(function () {
  let byId = null;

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

  async function injectAll() {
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

  const obs = new MutationObserver(function () {
    injectAll();
  });

  document.addEventListener("DOMContentLoaded", function () {
    obs.observe(document.body, { childList: true, subtree: true });
    injectAll();
  });
})();
