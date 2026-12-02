
/* eslint-disable no-undef */

importScripts(
  "https://www.gstatic.com/firebasejs/10.14.1/firebase-app-compat.js"
);
importScripts(
  "https://www.gstatic.com/firebasejs/10.14.1/firebase-messaging-compat.js"
);

firebase.initializeApp({
  apiKey: "",
  authDomain: "nivetha-catering.firebaseapp.com",
  projectId: "nivetha-catering",
  storageBucket: "nivetha-catering.firebasestorage.app",
  messagingSenderId: "587544029763",
  appId: "1:587544029763:web:c563187feed892419242f6",
  measurementId: "G-0S9LQZZNTG",
});

const messaging = firebase.messaging();

messaging.onBackgroundMessage((payload) => {
  const data = payload?.data || {};
  const notification = payload?.notification || {};

  const title =
    notification.title ||
    data.title ||
    "Nivetha Catering";

  const body =
    notification.body ||
    data.body ||
    "New catering booking update";

  const bookingId =
    data.booking_id || data.bookingId || "";

  const targetPath =
    data.url ||
    (bookingId
      ? `/bookings/${encodeURIComponent(bookingId)}`
      : data.screen === "notifications"
      ? "/notifications"
      : "/bookings");

  return self.registration.showNotification(title, {
    body,
    tag: bookingId
      ? `booking-${bookingId}`
      : "nivetha-owner-alert",
    renotify: true,
    data: {
      ...data,
      booking_id: bookingId,
      target_path: targetPath,
    },
  });
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();

  const data = event.notification?.data || {};

  const targetPath =
    data.target_path ||
    (data.booking_id
      ? `/bookings/${encodeURIComponent(data.booking_id)}`
      : "/bookings");

  const targetUrl = new URL(
    targetPath.startsWith("/") ? targetPath : "/bookings",
    self.location.origin
  ).href;

  event.waitUntil(
    self.clients
      .matchAll({
        type: "window",
        includeUncontrolled: true,
      })
      .then(async (clientList) => {
        for (const client of clientList) {
          if (client.url.startsWith(self.location.origin)) {
            await client.focus();

            if (client.url !== targetUrl && client.navigate) {
              await client.navigate(targetUrl);
            }

            return;
          }
        }

        if (self.clients.openWindow) {
          return self.clients.openWindow(targetUrl);
        }
      })
  );
});
