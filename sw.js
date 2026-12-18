// ishtryemta service worker — price-alert push notifications + PWA install.
self.addEventListener("fetch", () => {
  /* No caching by design: prices must always come live from the network.
     This handler only satisfies Chrome's installability criteria. */
});
self.addEventListener("push", (event) => {
  let data = {};
  try { data = event.data ? event.data.json() : {}; } catch (e) { data = {}; }
  const title = data.title || "اشتري إمتى";
  const body = data.body || "في تحديث سعر على منتج بتتابعه";
  const url = data.url || "https://ishtryemta.com/";
  event.waitUntil(
    self.registration.showNotification(title, {
      body: body,
      icon: new URL("icon-192.png", self.registration.scope).href,
      badge: new URL("icon-192.png", self.registration.scope).href,
      tag: "ishtryemta-" + (data.productId || "price"),
      data: { url: url },
    })
  );
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const url = (event.notification.data && event.notification.data.url) || "https://ishtryemta.com/";
  event.waitUntil(
    clients.matchAll({ type: "window", includeUncontrolled: true }).then((list) => {
      for (const client of list) {
        if (client.url === url && "focus" in client) return client.focus();
      }
      if (clients.openWindow) return clients.openWindow(url);
    })
  );
});
