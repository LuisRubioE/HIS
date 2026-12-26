// Service Worker — Here I Stand
// Handles Web Push notifications and click-to-open behavior.

self.addEventListener("install", (event) => {
  self.skipWaiting();
});

self.addEventListener("activate", (event) => {
  event.waitUntil(self.clients.claim());
});

self.addEventListener("push", (event) => {
  let payload = { title: "Here I Stand", body: "", url: "/" };
  if (event.data) {
    try {
      payload = { ...payload, ...event.data.json() };
    } catch (e) {
      payload.body = event.data.text();
    }
  }
  const options = {
    body:  payload.body,
    icon:  "/static/ihisf-logo.png",
    badge: "/static/ihisf-logo.png",
    data:  { url: payload.url || "/" },
    tag:   payload.tag || undefined,          // one per game: the newest replaces the one before
    silent: !!payload.silent,                 // what the others did; what is mine to do rings again
    renotify: !!(payload.tag && payload.renotify),
  };
  event.waitUntil(self.registration.showNotification(payload.title, options));
});

// Fired by the browser when the push service rotates the subscription
// endpoint (e.g. after long inactivity or a Chrome update). We resubscribe
// silently using the same VAPID public key (re-fetched from the backend)
// and POST the new subscription so the server can route to it.
self.addEventListener("pushsubscriptionchange", (event) => {
  event.waitUntil((async () => {
    try {
      const resp = await fetch("/api/push/vapid-public-key");
      if (!resp.ok) return;
      const { public_key } = await resp.json();
      if (!public_key) return;

      const padding = "=".repeat((4 - public_key.length % 4) % 4);
      const base64  = (public_key + padding).replace(/-/g, "+").replace(/_/g, "/");
      const raw     = atob(base64);
      const keyArr  = new Uint8Array(raw.length);
      for (let i = 0; i < raw.length; i++) keyArr[i] = raw.charCodeAt(i);

      const newSub = await self.registration.pushManager.subscribe({
        userVisibleOnly: true,
        applicationServerKey: keyArr,
      });
      const body = newSub.toJSON();
      // Note: SW has no auth cookies/header by default. The /subscribe
      // endpoint requires auth, so this will fail silently if the user
      // isn't logged in on any open tab. The page-load _syncSubscriptionWithBackend
      // is the fallback that picks this up next time they open the app.
      await fetch("/api/push/subscribe", {
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          endpoint: body.endpoint,
          keys: { p256dh: body.keys.p256dh, auth: body.keys.auth },
        }),
      }).catch(() => {});
    } catch (e) { /* ignore */ }
  })());
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const rawUrl = (event.notification.data && event.notification.data.url) || "/";
  // Only ever navigate/open URLs on our own origin. A push payload is
  // server-originated, but validating here prevents a notification from
  // opening an arbitrary external site.
  let targetUrl = "/";
  try {
    const resolved = new URL(rawUrl, self.location.origin);
    if (resolved.origin === self.location.origin) {
      targetUrl = resolved.pathname + resolved.search + resolved.hash;
    }
  } catch (e) { /* fall back to "/" */ }
  event.waitUntil(
    self.clients.matchAll({ type: "window", includeUncontrolled: true }).then((clients) => {
      // Try to focus an existing tab on the same origin
      for (const client of clients) {
        try {
          const url = new URL(client.url);
          if (url.origin === self.location.origin && "focus" in client) {
            client.navigate(targetUrl);
            return client.focus();
          }
        } catch (e) { /* ignore */ }
      }
      // Otherwise open a new window
      if (self.clients.openWindow) return self.clients.openWindow(targetUrl);
    })
  );
});
