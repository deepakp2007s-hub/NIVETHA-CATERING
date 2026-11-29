import { initializeApp, getApps } from "firebase/app";
import { getMessaging, getToken, onMessage } from "firebase/messaging";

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
  "https://nivetha-fastapi-backend-dm9u.onrender.com/api/v1";

const normalizeApiV1Base = (url) => {
  const clean = String(url || "").replace(/\/+$/, "");
  return clean.endsWith("/api/v1") ? clean : `${clean}/api/v1`;
};

const app = getApps().length > 0 ? getApps()[0] : initializeApp(firebaseConfig);
const messaging = getMessaging(app);

export async function requestOwnerNotificationToken(vapidKey) {
  if (typeof window === "undefined" || !("Notification" in window)) return null;

  const permission = await Notification.requestPermission();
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

  console.log("OWNER_WEB_FCM_TOKEN:", token);
  return token;
}

export async function registerOwnerFcmTokenWithBackend(
  authToken,
  { vapidKey, apiBaseUrl = RAW_API_BASE_URL } = {}
) {
  const resolvedAuthToken =
    authToken ||
    (typeof window !== "undefined" ? localStorage.getItem("ownerToken") : null);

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
  return onMessage(messaging, (payload) => {
    onNotify?.(payload);
  });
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