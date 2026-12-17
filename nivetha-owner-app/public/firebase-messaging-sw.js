/* eslint-disable no-undef */
importScripts("https://www.gstatic.com/firebasejs/10.14.1/firebase-app-compat.js");
importScripts("https://www.gstatic.com/firebasejs/10.14.1/firebase-messaging-compat.js");

firebase.initializeApp({
  apiKey: "AIzaSyDiauPNHTdfPo23sOcwHyolvX3aKvH41AA",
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

  const title = notification.title || data.title || "Nivetha Catering";
  const body =
    notification.body || data.body || "New catering booking update";
  const bookingId = data.booking_id || data.bookingId || "";

  const options = {
    body,
    icon: "/vite.svg",
    badge: "/vite.svg",
    tag: bookingId ? `booking-${bookingId}` : "nivetha-owner-alert",
    renotify: true,
    data: {
      ...data,
      booking_id: bookingId,
    },
  };

  return self.registration.showNotification(title, options);
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();

  const data = event.notification?.data || {};
  const bookingId = data.booking_id || data.bookingId || "";
  const relativePath = bookingId
    ? `/bookings/${encodeURIComponent(bookingId)}`
    : "/bookings";
  const targetUrl = new URL(relativePath, self.location.origin).href;

  event.waitUntil(
    self.clients
      .matchAll({ type: "window", includeUncontrolled: true })
      .then(async (clientList) => {
        for (const client of clientList) {
          if ("focus" in client) {
            await client.focus();
            if ("navigate" in client && client.url !== targetUrl) {
              try {
                await client.navigate(targetUrl);
              } catch (_) {
                // Ignore navigation errors on already focused client
              }
            }
            return client;
          }
        }
        if (self.clients.openWindow) {
          return self.clients.openWindow(targetUrl);
        }
        return undefined;
      })
  );
});