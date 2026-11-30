import { initializeApp, getApps } from "firebase/app";
import {
  getMessaging,
  getToken,
  isSupported as isMessagingSupported,
  onMessage,
} from "firebase/messaging";

const firebaseConfig = {
  apiKey: "AIzaSyDiauPNHTdfPo23sOcwHyolvX3aKvH41AA",
  authDomain: "nivetha-catering.firebaseapp.com",
  projectId: "nivetha-catering",
  storageBucket: "nivetha-catering.firebasestorage.app",
  messagingSenderId: "587544029763",
  appId: "1:587544029763:web:c563187feed892419242f6",
  measurementId: "G-0S9LQZZNTG",
};

const RAW_API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL ||
  import.meta.env.VITE_API_URL ||
  "https://nivetha-fastapi-backend-dm9u.onrender.com/api/v1";

const normalizeApiV1Base = (url) => {
  const clean = String(url || "").replace(/\/+$/, "");
  if (!clean) {
    return "https://nivetha-fastapi-backend-dm9u.onrender.com/api/v1";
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

const app = getApps().length > 0 ? getApps()[0] : initializeApp(firebaseConfig);

let messagingInstance = null;

async function getMessagingIfSupported() {
  if (typeof window === "undefined") return null;
  if (messagingInstance) return messagingInstance;

  try {
    const supported = await isMessagingSupported();
    if (!supported) {
      console.warn("Firebase Messaging is not supported in this browser.");
      return null;
    }
    messagingInstance = getMessaging(app);
    return messagingInstance;
  } catch (err) {
    console.warn("Unable to initialize Firebase Messaging:", err);
    return null;
  }
}

export async function requestOwnerNotificationToken(vapidKey) {
  if (
    typeof window === "undefined" ||
    !("Notification" in window) ||
    !("serviceWorker" in navigator)
  ) {
    return null;
  }

  const messaging = await getMessagingIfSupported();
  if (!messaging) return null;

  const permission =
    Notification.permission === "granted"
      ? "granted"
      : await Notification.requestPermission();

  if (permission !== "granted") {
    console.warn("Notification permission not granted:", permission);
    return null;
  }

  await navigator.serviceWorker.register("/firebase-messaging-sw.js");
  const readyRegistration = await navigator.serviceWorker.ready;

  const resolvedVapidKey =
    (vapidKey && vapidKey.trim()) ||
    import.meta.env.VITE_FIREBASE_VAPID_KEY ||
    undefined;

  const token = await getToken(messaging, {
    ...(resolvedVapidKey ? { vapidKey: resolvedVapidKey } : {}),
    serviceWorkerRegistration: readyRegistration,
  });

  if (token) {
    console.log("OWNER_WEB_FCM_TOKEN:", token);
  }
  return token || null;
}

export async function registerOwnerFcmTokenWithBackend(
  authToken,
  { vapidKey, apiBaseUrl = RAW_API_BASE_URL } = {}
) {
  const resolvedAuthToken =
    (authToken && authToken.replace(/^Bearer\s+/i, "").trim()) ||
    getStoredAuthToken();

  if (!resolvedAuthToken) return null;

  const fcmToken = await requestOwnerNotificationToken(vapidKey);
  if (!fcmToken) return null;

  const base = normalizeApiV1Base(apiBaseUrl);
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
    throw new Error(
      `Failed to register owner FCM token (${response.status}): ${errText}`
    );
  }

  return fcmToken;
}

export function listenForegroundNotifications(onNotify) {
  let active = true;
  let unsubscribe = null;

  getMessagingIfSupported().then((messaging) => {
    if (!active || !messaging) return;
    unsubscribe = onMessage(messaging, (payload) => {
      onNotify?.(payload);
    });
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