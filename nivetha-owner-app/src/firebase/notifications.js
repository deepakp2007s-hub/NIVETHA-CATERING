
import { initializeApp, getApps } from "firebase/app";

import {
  getMessaging,
  getToken,
  isSupported,
  onMessage,
} from "firebase/messaging";

// Firebase configuration
const firebaseConfig = {
  apiKey: "AIzaSyDiauPNHTdfPo23sOcwHyolvX3aKvH41AA",
  authDomain: "nivetha-catering.firebaseapp.com",
  projectId: "nivetha-catering",
  storageBucket: "nivetha-catering.firebasestorage.app",
  messagingSenderId: "587544029763",
  appId: "1:587544029763:web:c563187feed892419242f6",
  measurementId: "G-0S9LQZZNTG",
};

// Backend API
const DEFAULT_API_V1_BASE =
  "https://nivetha-fastapi-backend-dm9u.onrender.com/api/v1";

const RAW_API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL ||
  import.meta.env.VITE_API_URL ||
  DEFAULT_API_V1_BASE;

const normalizeApiV1Base = (url) => {
  const clean = String(url || "").trim().replace(/\/+$/, "");

  if (!clean) return DEFAULT_API_V1_BASE;

  return clean.endsWith("/api/v1")
    ? clean
    : `${clean}/api/v1`;
};

// Firebase initialization
const app =
  getApps().length > 0
    ? getApps()[0]
    : initializeApp(firebaseConfig);

let messagingInstance = null;
let lastRegisteredKey = null;

// Get stored owner authentication token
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
    const value =
      window.localStorage.getItem(key) ||
      window.sessionStorage.getItem(key);

    if (value && value.trim()) {
      return value.replace(/^Bearer\s+/i, "").trim();
    }
  }

  return null;
};

// Firebase Messaging support check
async function getMessagingIfSupported() {
  if (typeof window === "undefined") return null;

  if (messagingInstance) {
    return messagingInstance;
  }

  try {
    const supported = await isSupported();

    if (!supported) {
      console.warn(
        "Firebase Messaging is not supported in this browser."
      );
      return null;
    }

    messagingInstance = getMessaging(app);

    return messagingInstance;
  } catch (error) {
    console.error(
      "Firebase Messaging initialization failed:",
      error
    );

    return null;
  }
}

// Register service worker and generate FCM token
export async function requestOwnerNotificationToken(vapidKey) {
  try {
    if (
      typeof window === "undefined" ||
      !("Notification" in window) ||
      !("serviceWorker" in navigator)
    ) {
      console.warn("Browser notifications are not supported.");
      return null;
    }

    const messaging = await getMessagingIfSupported();

    if (!messaging) return null;

    let permission = Notification.permission;

    if (permission !== "granted") {
      permission = await Notification.requestPermission();
    }

    if (permission !== "granted") {
      console.warn(
        "Owner notification permission was not granted."
      );
      return null;
    }

    const serviceWorkerRegistration =
      await navigator.serviceWorker.register(
        "/firebase-messaging-sw.js",
        { scope: "/" }
      );

    const resolvedVapidKey =
      (typeof vapidKey === "string" && vapidKey.trim()) ||
      import.meta.env.VITE_FIREBASE_VAPID_KEY;

    if (!resolvedVapidKey) {
      console.error(
        "Firebase VAPID key missing. Configure VITE_FIREBASE_VAPID_KEY."
      );
      return null;
    }

    const fcmToken = await getToken(messaging, {
      vapidKey: resolvedVapidKey,
      serviceWorkerRegistration,
    });

    if (!fcmToken) {
      console.warn("Firebase did not return an FCM token.");
      return null;
    }

    console.log("Owner FCM token generated successfully.");

    return fcmToken;
  } catch (error) {
    console.error(
      "Owner notification token generation failed:",
      error
    );

    return null;
  }
}

// Register FCM token with FastAPI backend
export async function registerOwnerFcmTokenWithBackend(
  authToken,
  {
    vapidKey,
    apiBaseUrl = RAW_API_BASE_URL,
    force = false,
  } = {}
) {
  try {
    const resolvedAuthToken =
      (authToken &&
        authToken.replace(/^Bearer\s+/i, "").trim()) ||
      getStoredAuthToken();

    if (!resolvedAuthToken) {
      console.warn(
        "Owner login token missing. FCM registration skipped."
      );
      return null;
    }

    const fcmToken =
      await requestOwnerNotificationToken(vapidKey);

    if (!fcmToken) return null;

    const base = normalizeApiV1Base(apiBaseUrl);

    const dedupeKey =
      `${base}::${resolvedAuthToken.slice(-12)}::${fcmToken}`;

    if (!force && lastRegisteredKey === dedupeKey) {
      return fcmToken;
    }

    const response = await fetch(
      `${base}/notifications/register-token`,
      {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${resolvedAuthToken}`,
        },
        body: JSON.stringify({
          fcm_token: fcmToken,
          platform: "web",
        }),
      }
    );

    if (!response.ok) {
      const errorText = await response.text();

      console.error(
        `Owner FCM registration failed (${response.status}):`,
        errorText
      );

      return null;
    }

    lastRegisteredKey = dedupeKey;

    console.log(
      "Owner FCM token registered with backend successfully."
    );

    return fcmToken;
  } catch (error) {
    console.error(
      "Owner FCM backend registration error:",
      error
    );

    return null;
  }
}

// Listen for notifications while Owner App is open
export function listenForegroundNotifications(onNotify) {
  let active = true;
  let unsubscribe = null;

  getMessagingIfSupported()
    .then((messaging) => {
      if (!messaging || !active) return;

      const stopListening = onMessage(
        messaging,
        (payload) => {
          if (!active) return;

          console.log(
            "Owner foreground notification received:",
            payload
          );

          try {
            if (typeof onNotify === "function") {
              onNotify(payload);
            }
          } catch (error) {
            console.error(
              "Foreground notification handler error:",
              error
            );
          }
        }
      );

      if (!active) {
        stopListening();
      } else {
        unsubscribe = stopListening;
      }
    })
    .catch((error) => {
      console.error(
        "Foreground notification listener failed:",
        error
      );
    });

  return () => {
    active = false;

    if (typeof unsubscribe === "function") {
      unsubscribe();
    }
  };
}

// Initialize Owner notifications
export async function initOwnerNotifications({
  authToken,
  vapidKey,
  apiBaseUrl = RAW_API_BASE_URL,
  onNotify,
} = {}) {
  const token =
    await registerOwnerFcmTokenWithBackend(authToken, {
      vapidKey,
      apiBaseUrl,
    });

  const unsubscribe =
    listenForegroundNotifications(onNotify);

  return {
    token,
    unsubscribe,
  };
}
