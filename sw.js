// ishtryemta service worker — price-alert push notifications.
self.addEventListener("push", (event) => {
  let data = {};
  try { data = event.data ? event.data.json() : {}; } catch (e) { data = {}; }
  const title = data.title || "اشتري إمتى";
  const body = data.body || "في تحديث سعر على منتج بتتابعه";
  const url = data.url || "https://aboyehea.github.io/ishtryemta/";
  event.waitUntil(
    self.registration.showNotification(title, {
      body: body,
      tag: "ishtryemta-" + (data.productId || "price"),
      data: { url: url },
    })
  );
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const url = (event.notification.data && event.notification.data.url) || "https://aboyehea.github.io/ishtryemta/";
  event.waitUntil(
    clients.matchAll({ type: "window", includeUncontrolled: true }).then((list) => {
      for (const client of list) {
        if (client.url === url && "focus" in client) return client.focus();
      }
      if (clients.openWindow) return clients.openWindow(url);
    })
  );
});
