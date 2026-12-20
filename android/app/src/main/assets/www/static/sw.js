// Adeet AI Service Worker — PWA & Firebase Cloud Messaging (FCM Spark Free Tier)
importScripts('https://www.gstatic.com/firebasejs/10.7.1/firebase-app-compat.js');
importScripts('https://www.gstatic.com/firebasejs/10.7.1/firebase-messaging-compat.js');

const firebaseConfig = {
  apiKey: "AIzaSyCWOGC5tjWAU0Qr1LYIcve4Q04xqMWKjvk",
  authDomain: "adeet-ai.firebaseapp.com",
  projectId: "adeet-ai",
  storageBucket: "adeet-ai.firebasestorage.app",
  messagingSenderId: "399229600548",
  appId: "1:399229600548:web:27a365ce6a37e66236e9b1",
  measurementId: "G-YSWM6P20S5"
};

try {
  if (typeof firebase !== 'undefined') {
    firebase.initializeApp(firebaseConfig);
    const messaging = firebase.messaging();

    messaging.onBackgroundMessage(function(payload) {
      const notificationTitle = payload.notification?.title || 'Adeet AI Notification';
      const notificationOptions = {
        body: payload.notification?.body || 'New alert from Adeet AI',
        icon: '/static/favicon.ico',
        badge: '/static/favicon.ico',
        data: payload.data || {}
      };
      self.registration.showNotification(notificationTitle, notificationOptions);
    });
  }
} catch (e) {
  // Offline or network fallback
}

self.addEventListener('install', e => {
  self.skipWaiting();
});

self.addEventListener('activate', e => {
  e.waitUntil(clients.claim());
});

self.addEventListener('fetch', e => {
  e.respondWith(fetch(e.request).catch(() => caches.match(e.request)));
});

self.addEventListener('notificationclick', function(event) {
  event.notification.close();
  event.waitUntil(
    clients.matchAll({ type: 'window' }).then(function(clientList) {
      for (var i = 0; i < clientList.length; i++) {
        var client = clientList[i];
        if (client.url.includes('/app') && 'focus' in client) {
          return client.focus();
        }
      }
      if (clients.openWindow) {
        return clients.openWindow('/app');
      }
    })
  );
});
