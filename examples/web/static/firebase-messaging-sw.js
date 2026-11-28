/* Firebase Messaging Service Worker for HosteDay Auctions Web App */

self.addEventListener("install", () => {
  self.skipWaiting();
});

self.addEventListener("activate", (event) => {
  event.waitUntil(self.clients.claim());
});

self.addEventListener("push", (event) => {
  let payload = {};
  if (event.data) {
    try {
      payload = event.data.json();
    } catch (_err) {
      payload = { notification: { title: "HosteDay", body: event.data.text() } };
    }
  }

  const notif = payload.notification || payload.data || payload;
  const title = notif.title || "HosteDay Auctions";
  const body = notif.body || notif.message || "";

  event.waitUntil(
    self.registration.showNotification(title, {
      body,
      icon: "/static/assets/logo.png",
      badge: "/static/assets/logo.png",
      data: payload.data || payload,
    })
  );
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  event.waitUntil(
    self.clients.matchAll({ type: "window", includeUncontrolled: true }).then((clients) => {
      for (const client of clients) {
        if ("focus" in client) {
          return client.focus();
        }
      }
      if (self.clients.openWindow) {
        return self.clients.openWindow("/");
      }
      return undefined;
    })
  );
});
