/**
 * CASTLE — Web Push bell icon
 * Wires the #castle-push-toggle button to the global Push helper.
 * Renders after login (when #app-shell becomes visible).
 */
(function () {
  function el(id) { return document.getElementById(id); }
  const BTN_ID = "castle-push-toggle";

  async function _state() {
    if (!window.Push || !Push.isSupported()) return { kind: "unsupported" };
    if (Push.isIOSWithoutPWA())              return { kind: "ios_needs_pwa" };
    if (Push.permission() === "denied")      return { kind: "denied" };
    try {
      const sub = await Push.getSubscription();
      return { kind: sub ? "subscribed" : "unsubscribed" };
    } catch (e) {
      return { kind: "error", message: e.message };
    }
  }

  async function render() {
    const btn = el(BTN_ID);
    if (!btn) return;
    // Only show once the user is logged in (app-shell visible)
    const shell = el("app-shell");
    const loggedIn = shell && !shell.hidden;
    if (!loggedIn) { btn.hidden = true; return; }
    btn.hidden = false;

    const s = await _state();
    if (window.CastlePushUI) window.CastlePushUI.on = s.kind === "subscribed";
    switch (s.kind) {
      case "subscribed":
        btn.textContent = "🔔"; btn.title = "Browser notifications: ON (click to disable)"; break;
      case "unsubscribed":
        btn.textContent = "🔕"; btn.title = "Browser notifications: OFF (click to enable)"; break;
      case "ios_needs_pwa":
        btn.textContent = "🔕"; btn.title = "iPhone: add this site to your Home Screen, then open from there to enable notifications"; break;
      case "denied":
        btn.textContent = "🔕"; btn.title = "Notifications blocked in your browser. Re-enable them in site settings, then reload."; break;
      case "unsupported":
        btn.hidden = true; break;
      default:
        btn.textContent = "🔕"; btn.title = s.message || "Error";
    }
  }

  async function onClick() {
    const s = await _state();
    try {
      if (s.kind === "subscribed") {
        await Push.unsubscribe();
      } else if (s.kind === "unsubscribed") {
        await Push.subscribe();
      } else if (s.kind === "ios_needs_pwa") {
        alert("On iPhone: tap the Share icon in Safari and choose 'Add to Home Screen'. Open the app from your Home Screen, then try again.");
      } else if (s.kind === "denied") {
        alert("Notifications are blocked for this site in your browser settings. Re-enable them and reload the page.");
      } else if (s.kind === "unsupported") {
        alert("Push notifications are not supported in this browser.");
      }
    } catch (err) {
      alert(err.message || "Could not change notification state");
    }
    return render();
  }

  document.addEventListener("DOMContentLoaded", () => {
    const btn = el(BTN_ID);
    if (!btn) return;
    btn.addEventListener("click", onClick);
    if (window.Push && Push.isSupported()) {
      Push.registerSW().catch(() => {});
    }
    render();
    // Re-render whenever the user logs in (app-shell becomes visible).
    const shell = el("app-shell");
    if (shell) {
      new MutationObserver(render).observe(shell, { attributes: true, attributeFilter: ["hidden"] });
    }
  });

  // For castle-app.js (a refresh after login; `on`: this device gets the server's own, so the page
  // sends none) and my-table.js (the same switch, in the game).
  window.CastlePushUI = { refresh: render, state: _state, toggle: onClick, on: false };
})();
