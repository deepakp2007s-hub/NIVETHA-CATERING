import { initializeApp, getApps } from "firebase/app";
import {
  getMessaging,
  getToken,
  isSupported as isMessagingSupported,
  onMessage,
} from "firebase/messaging";

const firebaseConfig = {
  apiKey: import.meta.env.VITE_FIREBASE_API_KEY || "",
  authDomain:
    import.meta.env.VITE_FIREBASE_AUTH_DOMAIN ||
    "nivetha-catering.firebaseapp.com",
  projectId:
    import.meta.env.VITE_FIREBASE_PROJECT_ID || "nivetha-catering",
  storageBucket:
    import.meta.env.VITE_FIREBASE_STORAGE_BUCKET ||
    "nivetha-catering.firebasestorage.app",
  messagingSenderId:
    import.meta.env.VITE_FIREBASE_MESSAGING_SENDER_ID || "587544029763",
  appId:
    import.meta.env.VITE_FIREBASE_APP_ID ||
    "1:587544029763:web:c563187feed892419242f6",
  measurementId:
    import.meta.env.VITE_FIREBASE_MEASUREMENT_ID || "G-0S9LQZZNTG",
};

const DEFAULT_API_V1_BASE =
  "https://nivetha-fastapi-backend-dm9u.onrender.com/api/v1";

const RAW_API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL ||
  import.meta.env.VITE_API_URL ||
  DEFAULT_API_V1_BASE;

const normalizeApiV1Base = (url) => {
  const clean = String(url || "").replace(/\/+$/, "");
  if (!clean) {
    return DEFAULT_API_V1_BASE;
  }
  return clean.endsWith("/api/v1") ? clean : `${clean}/api/v1`;
};

const getStoredAuthToken = () => {
  if (typeof window === "undefined") return null;
  const keys = [
    "ownerToken",
    "token",
    "access_token",
    "authToken",
    "nivetha_token",
  ];
  for (const key of keys) {
    const val =
      window.localStorage.getItem(key) || window.sessionStorage.getItem(key);
    if (val && val.trim()) {
      return val.replace(/^Bearer\s+/i, "").trim();
    }
  }
  return null;
};

let firebaseApp = null;
let messagingInstance = null;
let lastRegisteredKey = null;
let registrationInFlight = null;

function getFirebaseApp() {
  if (firebaseApp) return firebaseApp;
  if (!firebaseConfig.apiKey) {
    console.warn("fcm_web_warning missing VITE_FIREBASE_API_KEY");
    return null;
  }
  firebaseApp =
    getApps().length > 0 ? getApps()[0] : initializeApp(firebaseConfig);
  return firebaseApp;
}

async function getMessagingIfSupported() {
  if (typeof window === "undefined") return null;
  if (messagingInstance) return messagingInstance;

  const app = getFirebaseApp();
  if (!app) return null;

  try {
    const supported = await isMessagingSupported();
    if (!supported) {
      console.warn("fcm_web_unsupported browser does not support FCM");
      return null;
    }
    messagingInstance = getMessaging(app);
    return messagingInstance;
  } catch (err) {
    console.warn("fcm_web_init_failed", err);
    return null;
  }
}

export function resolveVapidKey(explicitKey) {
  const key =
    (explicitKey && String(explicitKey).trim()) ||
    (import.meta.env.VITE_FIREBASE_VAPID_KEY &&
      String(import.meta.env.VITE_FIREBASE_VAPID_KEY).trim()) ||
    "";
  return key || null;
}

export async function requestOwnerNotificationToken(vapidKey) {
  if (
    typeof window === "undefined" ||
    !("Notification" in window) ||
    !("serviceWorker" in navigator)
  ) {
    return null;
  }

  const resolvedVapidKey = resolveVapidKey(vapidKey);
  if (!resolvedVapidKey) {
    console.warn(
      "fcm_vapid_missing configure VITE_FIREBASE_VAPID_KEY from Firebase Console"
    );
    return null;
  }

  const messaging = await getMessagingIfSupported();
  if (!messaging) return null;

  const permission =
    Notification.permission === "granted"
      ? "granted"
      : await Notification.requestPermission();

  if (permission !== "granted") {
    console.warn("fcm_permission_not_granted status=%s", permission);
    return null;
  }

  const swRegistration = await navigator.serviceWorker.register(
    "/firebase-messaging-sw.js"
  );
  const readyRegistration = await navigator.serviceWorker.ready;

  const token = await getToken(messaging, {
    vapidKey: resolvedVapidKey,
    serviceWorkerRegistration: readyRegistration || swRegistration,
  });

  if (token) {
    console.info("fcm_token_generated length=%d", token.length);
  }
  return token || null;
}

export async function registerOwnerFcmTokenWithBackend(
  authToken,
  { vapidKey, apiBaseUrl = RAW_API_BASE_URL, force = false } = {}
) {
  if (registrationInFlight && !force) {
    return registrationInFlight;
  }

  const task = (async () => {
    try {
      const resolvedAuthToken =
        (authToken && authToken.replace(/^Bearer\s+/i, "").trim()) ||
        getStoredAuthToken();

      if (!resolvedAuthToken) {
        console.warn("fcm_register_skipped reason=missing_auth_token");
        return null;
      }

      const fcmToken = await requestOwnerNotificationToken(vapidKey);
      if (!fcmToken) return null;

      const base = normalizeApiV1Base(apiBaseUrl);
      const tokenSuffix = resolvedAuthToken.slice(-12);
      const dedupeKey = `${base}::${tokenSuffix}::${fcmToken}`;

      if (!force && lastRegisteredKey === dedupeKey) {
        console.info("fcm_token_deduplicated skipping duplicate registration");
        return fcmToken;
      }

      const response = await fetch(`${base}/notifications/register-token`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${resolvedAuthToken}`,
        },
        body: JSON.stringify({
          fcm_token: fcmToken,
          platform: "web",
        }),
      });

      if (!response.ok) {
        const errText = await response.text();
        console.warn(
          "fcm_register_failed status=%d body=%s",
          response.status,
          errText
        );
        return null;
      }

      lastRegisteredKey = dedupeKey;
      console.info("fcm_token_registered_success");
      return fcmToken;
    } catch (err) {
      console.warn("fcm_register_error", err);
      return null;
    } finally {
      registrationInFlight = null;
    }
  })();

  registrationInFlight = task;
  return task;
}

export function listenForegroundNotifications(onNotify) {
  let active = true;
  let unsubscribe = null;

  getMessagingIfSupported().then((messaging) => {
    if (!messaging) return;
    const unsub = onMessage(messaging, (payload) => {
      if (!active) return;
      try {
        onNotify?.(payload);
      } catch (err) {
        console.warn("fcm_foreground_handler_error", err);
      }
    });

    if (!active) {
      if (typeof unsub === "function") unsub();
    } else {
      unsubscribe = unsub;
    }
  });

  return () => {
    active = false;
    if (typeof unsubscribe === "function") {
      unsubscribe();
    }
  };
}

export async function initOwnerNotifications({
  authToken,
  vapidKey,
  apiBaseUrl = RAW_API_BASE_URL,
  onNotify,
} = {}) {
  const token = await registerOwnerFcmTokenWithBackend(authToken, {
    vapidKey,
    apiBaseUrl,
  });
  const unsubscribe = listenForegroundNotifications(onNotify);
  return { token, unsubscribe };
}