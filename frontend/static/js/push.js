/* ============================================================
   Web Push client — Here I Stand / CASTLE
   ============================================================
   Public API:
     Push.isSupported()        → boolean (browser supports SW + PushManager)
     Push.isIOSWithoutPWA()    → boolean (iOS Safari, not added to home)
     Push.permission()         → "default" | "granted" | "denied"
     Push.getSubscription()    → PushSubscription | null
     Push.registerSW()         → registers /sw.js (idempotent)
     Push.subscribe()          → request permission + subscribe + send to backend
     Push.unsubscribe()        → unsubscribe + tell backend
     Push.sendTest()           → POST /api/push/test
   ============================================================ */

const Push = (() => {
  let swRegistration = null;
  let vapidPublicKey = null;

  // Self-contained fetch — works in both HIS and CASTLE without depending on
  // their respective API clients. Sends the SSO cookie (credentials:'include')
  // plus a Bearer token from web storage as a fallback for browsers that don't
  // persist the cookie.
  function _authToken() {
    return localStorage.getItem("his_token")
        || sessionStorage.getItem("castle_token")
        || localStorage.getItem("castle_token")
        || "";
  }

  async function _fetch(path, { method = "GET", body = null } = {}) {
    const headers = {};
    if (body !== null) headers["Content-Type"] = "application/json";
    const tok = _authToken();
    if (tok) headers["Authorization"] = `Bearer ${tok}`;
    const res = await fetch(path, {
      method,
      headers,
      credentials: "include",
      body: body !== null ? JSON.stringify(body) : undefined,
    });
    if (res.status === 204) return null;
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      throw new Error(data.detail || `HTTP ${res.status}`);
    }
    return data;
  }

  function isSupported() {
    return "serviceWorker" in navigator
      && "PushManager"   in window
      && "Notification"  in window;
  }

  function isIOS() {
    return /iPad|iPhone|iPod/.test(navigator.userAgent);
  }

  function isStandalone() {
    return window.matchMedia("(display-mode: standalone)").matches
      || window.navigator.standalone === true;
  }

  function isIOSWithoutPWA() {
    return isIOS() && !isStandalone();
  }

  function permission() {
    return ("Notification" in window) ? Notification.permission : "denied";
  }

  function urlBase64ToUint8Array(base64String) {
    const padding = "=".repeat((4 - base64String.length % 4) % 4);
    const base64  = (base64String + padding).replace(/-/g, "+").replace(/_/g, "/");
    const raw     = atob(base64);
    const out     = new Uint8Array(raw.length);
    for (let i = 0; i < raw.length; i++) out[i] = raw.charCodeAt(i);
    return out;
  }

  async function registerSW() {
    if (!isSupported()) return null;
    if (swRegistration) return swRegistration;
    swRegistration = await navigator.serviceWorker.register("/sw.js", { scope: "/" });
    // Once registered, sync any existing local subscription with the backend.
    // The backend may have purged it after a 410 from the push service while
    // the browser still considers it active. This is idempotent — backend
    // updates the row if endpoint already exists, otherwise creates it.
    _syncSubscriptionWithBackend().catch(() => { /* best-effort */ });
    return swRegistration;
  }

  async function _syncSubscriptionWithBackend() {
    if (!swRegistration) return;
    const sub = await swRegistration.pushManager.getSubscription();
    if (!sub) return;
    if (!_authToken() && !document.cookie) return; // not logged in
    try {
      await _fetch("/api/push/subscribe", { method: "POST", body: subscriptionToBody(sub) });
    } catch (e) {
      // Silent — page hasn't authenticated yet, or other transient issue.
    }
  }

  async function getSubscription() {
    if (!isSupported()) return null;
    const reg = await registerSW();
    if (!reg) return null;
    return await reg.pushManager.getSubscription();
  }

  async function fetchVapidPublicKey() {
    if (vapidPublicKey) return vapidPublicKey;
    const data = await _fetch("/api/push/vapid-public-key");
    vapidPublicKey = data.public_key;
    return vapidPublicKey;
  }

  function subscriptionToBody(sub) {
    const json = sub.toJSON();
    return {
      endpoint: json.endpoint,
      keys: { p256dh: json.keys.p256dh, auth: json.keys.auth },
    };
  }

  async function subscribe() {
    if (!isSupported()) throw new Error("Push not supported in this browser");
    if (isIOSWithoutPWA()) {
      throw new Error("On iPhone, first add this app to your Home Screen, then try again.");
    }

    const perm = permission() === "granted"
      ? "granted"
      : await Notification.requestPermission();
    if (perm !== "granted") throw new Error("Notification permission denied");

    const reg = await registerSW();
    let sub = await reg.pushManager.getSubscription();
    if (!sub) {
      const pubKey = await fetchVapidPublicKey();
      sub = await reg.pushManager.subscribe({
        userVisibleOnly: true,
        applicationServerKey: urlBase64ToUint8Array(pubKey),
      });
    }

    await _fetch("/api/push/subscribe", { method: "POST", body: subscriptionToBody(sub) });
    return sub;
  }

  async function unsubscribe() {
    const sub = await getSubscription();
    if (!sub) return false;
    try {
      await _fetch("/api/push/subscribe", {
        method: "DELETE",
        body: { endpoint: sub.endpoint },
      });
    } catch (e) { /* still try to unsubscribe locally */ }
    await sub.unsubscribe();
    return true;
  }

  async function sendTest() {
    return await _fetch("/api/push/test", { method: "POST" });
  }

  return {
    isSupported, isIOSWithoutPWA, permission,
    registerSW, getSubscription, subscribe, unsubscribe, sendTest,
  };
})();

window.Push = Push;
