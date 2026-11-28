/* Firebase Web Push integration syncing real browser FCM tokens via /bff/notifications/register-device */

const STORAGE_TOKEN_KEY = "hosteday_web_fcm_token";
const STORAGE_DEVICE_ID_KEY = "hosteday_web_device_id";

function getOrCreateWebDeviceId() {
  let id = localStorage.getItem(STORAGE_DEVICE_ID_KEY);
  if (!id) {
    id = `web-${crypto.randomUUID ? crypto.randomUUID().slice(0, 12) : Date.now()}`;
    localStorage.setItem(STORAGE_DEVICE_ID_KEY, id);
  }
  return id;
}

export class WebPushManager {
  constructor({ onForegroundNotification }) {
    this.onForegroundNotification = onForegroundNotification;
    this.publicConfig = null;
    this.messaging = null;
    this.token = localStorage.getItem(STORAGE_TOKEN_KEY) || "";
  }

  configure(publicConfig) {
    this.publicConfig = publicConfig;
  }

  get isSupported() {
    return (
      typeof window !== "undefined" &&
      "Notification" in window &&
      "serviceWorker" in navigator &&
      Boolean(this.publicConfig?.hasFirebaseConfig)
    );
  }

  async enable() {
    if (!this.isSupported) {
      return { ok: false, reason: "unsupported" };
    }

    const permission = await Notification.requestPermission();
    if (permission !== "granted") {
      return { ok: false, reason: "denied" };
    }

    const registration = await navigator.serviceWorker.register("/firebase-messaging-sw.js", {
      scope: "/",
    });

    const [{ initializeApp, getApps }, { getMessaging, getToken, onMessage }] = await Promise.all([
      import("https://www.gstatic.com/firebasejs/10.14.1/firebase-app.js"),
      import("https://www.gstatic.com/firebasejs/10.14.1/firebase-messaging.js"),
    ]);

    const app = getApps().length ? getApps()[0] : initializeApp(this.publicConfig.firebase);
    this.messaging = getMessaging(app);

    const tokenOpts = { serviceWorkerRegistration: registration };
    if (this.publicConfig.vapidKey) {
      tokenOpts.vapidKey = this.publicConfig.vapidKey;
    }

    const fcmToken = await getToken(this.messaging, tokenOpts);
    if (!fcmToken) {
      return { ok: false, reason: "no_token" };
    }

    this.token = fcmToken;
    localStorage.setItem(STORAGE_TOKEN_KEY, fcmToken);

    await fetch("/bff/notifications/register-device", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        token: fcmToken,
        device_id: getOrCreateWebDeviceId(),
        device_name: navigator.userAgent.slice(0, 60),
        device_type: "web",
      }),
    });

    onMessage(this.messaging, (payload) => {
      const notif = payload.notification || payload.data || {};
      this.onForegroundNotification({
        title: notif.title || "HosteDay",
        body: notif.body || notif.message || "",
        data: payload.data || {},
      });
    });

    return { ok: true, token: fcmToken };
  }

  async disable() {
    if (!this.token) return;
    try {
      await fetch("/bff/notifications/unregister-device", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          token: this.token,
          device_id: getOrCreateWebDeviceId(),
        }),
      });
    } catch (_err) {
      // ignore network error on unlink
    }
    this.token = "";
    localStorage.removeItem(STORAGE_TOKEN_KEY);
  }
}
