/* اشتري إمتى — كارت تفعيل إشعارات الأسعار + بار تثبيت الموقع (PWA).
   Owner order 2026-12-18: «ابدأ نفّذ فكرة تثبيت الموقع والإشعارات».
   - Uses the EXISTING Web Push system: same VAPID public key, same service
     worker (sw.js), same Worker POST /subscribe shape as the homepage bell
     ({subscription, productIds: followed, interests: viewed}). No new system.
   - Never shows both prompts together: at most one per page view, and the
     notification card goes first; the install bar waits for a later visit.
   - Each card is shown ONCE and then never again (owner order 2026-12-19):
     AdSense's anchor ad now owns the bottom of the screen, and two things
     fighting for that strip is worse than one prompt too few. The bell in
     the header and on every card still opens the notification card on a
     direct tap (window.__ishtryemtaNotifyCard), which is the manual route.
   - Compact bottom card: it never blocks the page or the buy buttons, and
     the close button is always visible. */
(function () {
  "use strict";

  var SCRIPT_URL = (document.currentScript && document.currentScript.src) || location.href;
  var BASE = SCRIPT_URL.replace(/pwa-prompt\.js(\?.*)?$/, "");
  var WORKER_URL = "https://ishtryemta-live.ishtryemta.workers.dev";
  /* VAPID public key — public by design, same key build.py embeds. */
  var VAPID_PUBLIC_KEY = "BMnbDJLpxGorD4jcATEuzUU92Ijes1KIDuwKvs7KHdfVg2jlh4R5LPnBut7MfGmGhIU1YsS9XNXuIF3Xd2rw_QM";
  var DAY = 24 * 60 * 60 * 1000;
  var SNOOZE_DAYS = 14;
  var SHOW_DELAY_MS = 7000;

  var NOTIFY_KEY = "ishtryemta_prompt_notify_v1";
  var INSTALL_KEY = "ishtryemta_prompt_install_v1";
  var SESSION_KEY = "ishtryemta_prompt_shown_session";

  function readState(key) {
    try { return JSON.parse(localStorage.getItem(key) || "null"); } catch (e) { return null; }
  }
  function writeState(key, state, snoozeDays) {
    try {
      localStorage.setItem(key, JSON.stringify({
        state: state,
        ts: Date.now(),
        until: snoozeDays ? Date.now() + snoozeDays * DAY : 0
      }));
    } catch (e) { /* storage unavailable: prompt just behaves per-session */ }
  }
  function isDone(key) {
    var s = readState(key);
    return !!(s && s.state === "done");
  }
  function isSnoozed(key) {
    var s = readState(key);
    return !!(s && s.state === "dismissed" && s.until > Date.now());
  }
  function shownThisSession() {
    try { return sessionStorage.getItem(SESSION_KEY) === "1"; } catch (e) { return false; }
  }
  function markShownThisSession() {
    try { sessionStorage.setItem(SESSION_KEY, "1"); } catch (e) {}
  }
  function track(name) {
    try { if (window.gtag) window.gtag("event", name); } catch (e) {}
  }

  var standalone = window.matchMedia("(display-mode: standalone)").matches ||
    window.navigator.standalone === true;
  var ua = navigator.userAgent || "";
  var isIOS = /iphone|ipad|ipod/i.test(ua) ||
    (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
  var isIOSSafari = isIOS && /safari/i.test(ua) && !/crios|fxios|edgios/i.test(ua);

  /* Capture the install prompt as early as possible; we decide when (and
     whether) to surface our own bar instead of the browser mini-infobar. */
  var deferredInstall = null;
  window.addEventListener("beforeinstallprompt", function (e) {
    e.preventDefault();
    deferredInstall = e;
  });
  window.addEventListener("appinstalled", function () {
    writeState(INSTALL_KEY, "done", 0);
    hideCard();
    track("pwa_installed");
  });

  function urlBase64ToUint8Array(b64) {
    var pad = "=".repeat((4 - b64.length % 4) % 4);
    var raw = atob((b64 + pad).replace(/-/g, "+").replace(/_/g, "/"));
    var out = new Uint8Array(raw.length);
    for (var i = 0; i < raw.length; i++) out[i] = raw.charCodeAt(i);
    return out;
  }
  function readList(key) {
    try { return JSON.parse(localStorage.getItem(key) || "[]"); } catch (e) { return []; }
  }

  /* Same subscription flow as the homepage «فعّل الإشعارات» button. */
  function enableNotifications() {
    return Notification.requestPermission().then(function (perm) {
      if (perm !== "granted") return { ok: false, denied: perm === "denied" };
      return navigator.serviceWorker.register(BASE + "sw.js").then(function (reg) {
        return reg.pushManager.getSubscription().then(function (sub) {
          if (sub) return sub;
          return reg.pushManager.subscribe({
            userVisibleOnly: true,
            applicationServerKey: urlBase64ToUint8Array(VAPID_PUBLIC_KEY)
          });
        });
      }).then(function (sub) {
        return fetch(WORKER_URL + "/subscribe", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            subscription: sub.toJSON(),
            productIds: readList("ishtryemta_alerts_v1"),
            interests: readList("ishtryemta_viewed_v1")
          })
        }).then(function (res) { return { ok: res.ok }; });
      });
    });
  }

  /* The card, and any registration behind it, belongs to the site's own domain
     only: a service worker on the old github.io address would stamp that origin
     on every notification it delivers. */
  var SW_HOST_OK = /^(www\.)?ishtryemta\.com$/i.test(location.hostname);

  function notifySupported() {
    return SW_HOST_OK && "Notification" in window && "serviceWorker" in navigator &&
      "PushManager" in window;
  }

  /* Resolves true when the visitor already has a push subscription, so the
     card never nags someone who already enabled alerts (e.g. via the bell). */
  function alreadySubscribed() {
    if (!notifySupported()) return Promise.resolve(false);
    return navigator.serviceWorker.getRegistration(BASE)
      .then(function (reg) {
        if (!reg) return null;
        return reg.pushManager.getSubscription();
      })
      .then(function (sub) { return !!sub; })
      .catch(function () { return false; });
  }

  var cardEl = null;
  function hideCard() {
    if (!cardEl) return;
    var el = cardEl;
    cardEl = null;
    el.classList.remove("pwa-show");
    setTimeout(function () { el.remove(); }, 350);
  }

  function showCard(opts) {
    /* A forced card (a bell tap) replaces whatever card is on screen instead of
       being dropped because something else is already showing. */
    if (cardEl && opts.force) { var old = cardEl; cardEl = null; old.remove(); }
    if (cardEl || (shownThisSession() && !opts.force)) return;
    markShownThisSession();

    var style = document.createElement("style");
    style.textContent =
      ".pwa-card{position:fixed;inset-inline:12px;bottom:calc(12px + env(safe-area-inset-bottom));" +
      "z-index:90;max-width:520px;margin:0 auto;background:#0a2540;color:#fff;border:1px solid #1f425f;" +
      "border-radius:16px;box-shadow:0 16px 40px rgba(7,28,49,.35);padding:14px 16px;" +
      "font-family:\"IBM Plex Sans Arabic\",system-ui,sans-serif;direction:rtl;" +
      "transform:translateY(24px);opacity:0;transition:transform .35s ease,opacity .35s ease}" +
      ".pwa-card.pwa-show{transform:none;opacity:1}" +
      ".pwa-card .pwa-row{display:flex;gap:12px;align-items:flex-start}" +
      ".pwa-card .pwa-icon{flex:none;width:42px;height:42px;border-radius:12px;background:#e8a90c;" +
      "color:#0a2540;display:grid;place-items:center;font-family:Cairo,sans-serif;font-weight:900;font-size:1.3rem}" +
      ".pwa-card .pwa-icon img{width:42px;height:42px;border-radius:12px;display:block}" +
      ".pwa-card h3{margin:0 0 2px;font-family:Cairo,sans-serif;font-size:1.05rem;line-height:1.4}" +
      ".pwa-card p{margin:0;color:#c7d5e4;font-size:.92rem;line-height:1.6}" +
      ".pwa-card .pwa-actions{display:flex;gap:8px;margin-top:12px;flex-wrap:wrap}" +
      ".pwa-card button{font:inherit;cursor:pointer;border-radius:10px;padding:9px 16px;font-weight:800}" +
      ".pwa-card .pwa-primary{background:#e8a90c;border:1px solid #e8a90c;color:#0a2540}" +
      ".pwa-card .pwa-primary:disabled{opacity:.6;cursor:wait}" +
      ".pwa-card .pwa-later{background:transparent;border:1px solid #3a5a78;color:#e8eef5}" +
      ".pwa-card .pwa-close{position:absolute;top:6px;inset-inline-end:6px;background:transparent;" +
      "border:0;color:#9db2c6;font-size:1.15rem;line-height:1;padding:6px 8px}" +
      ".pwa-card .pwa-msg{margin-top:8px;color:#ffd76a;font-size:.9rem;min-height:0}" +
      "@media (prefers-reduced-motion:reduce){.pwa-card{transition:none}}";
    document.head.appendChild(style);

    cardEl = document.createElement("div");
    cardEl.className = "pwa-card";
    cardEl.setAttribute("role", "dialog");
    cardEl.setAttribute("aria-label", opts.title);
    cardEl.innerHTML =
      '<button type="button" class="pwa-close" aria-label="إغلاق">×</button>' +
      '<div class="pwa-row"><div class="pwa-icon">' + opts.icon + "</div>" +
      "<div><h3></h3><p></p></div></div>" +
      '<div class="pwa-actions">' +
      '<button type="button" class="pwa-primary"></button>' +
      (opts.laterLabel ? '<button type="button" class="pwa-later"></button>' : "") +
      "</div>" +
      '<p class="pwa-msg" aria-live="polite"></p>';
    cardEl.querySelector("h3").textContent = opts.title;
    cardEl.querySelector(".pwa-row p").textContent = opts.body;
    var primaryBtn = cardEl.querySelector(".pwa-primary");
    primaryBtn.textContent = opts.primaryLabel;
    var laterBtn = cardEl.querySelector(".pwa-later");
    if (laterBtn) laterBtn.textContent = opts.laterLabel;
    var msgEl = cardEl.querySelector(".pwa-msg");

    function dismiss(snoozeDays) {
      writeState(opts.storageKey, "dismissed", snoozeDays || SNOOZE_DAYS);
      hideCard();
      track(opts.trackPrefix + "_dismissed");
    }
    cardEl.querySelector(".pwa-close").addEventListener("click", function () { dismiss(); });
    if (laterBtn) laterBtn.addEventListener("click", function () { dismiss(); });
    primaryBtn.addEventListener("click", function () {
      opts.onPrimary({
        button: primaryBtn,
        message: function (text) { msgEl.textContent = text; },
        dismiss: dismiss,
        done: function (thanksText) {
          writeState(opts.storageKey, "done", 0);
          if (thanksText) {
            msgEl.textContent = thanksText;
            primaryBtn.disabled = true;
            if (laterBtn) laterBtn.remove();
            setTimeout(hideCard, 4000);
          } else {
            hideCard();
          }
        }
      });
    });

    document.body.appendChild(cardEl);
    /* Once ever: the fact that it was shown is the whole memory we keep, so
       the next page view never puts a card back on top of the anchor ad. */
    if (opts.onceEver) writeState(opts.storageKey, "done", 0);
    requestAnimationFrame(function () {
      requestAnimationFrame(function () {
        if (cardEl) cardEl.classList.add("pwa-show");
      });
    });
    track(opts.trackPrefix + "_shown");
  }

  var BELL_SVG = '<svg viewBox="0 0 24 24" width="22" height="22" fill="currentColor" aria-hidden="true">' +
    '<path d="M12 22c1.1 0 2-.9 2-2h-4c0 1.1.9 2 2 2zm6-6v-5c0-3.07-1.63-5.64-4.5-6.32V4c0-.83-.67-1.5-1.5-1.5s-1.5.67-1.5 1.5v.68C7.64 5.36 6 7.92 6 11v5l-2 2v1h16v-1l-2-2zm-2 1H8v-6c0-2.48 1.51-4.5 4-4.5s4 2.02 4 4.5v6z"/></svg>';

  function showNotifyCard(force) {
    /* iOS Safari only delivers web push to a site installed on the home
       screen, so on iOS the card teaches the install first instead of letting
       someone tap «allow» and get nothing (owner order 2026-12-19). */
    var iosNeedsInstall = isIOS && !standalone;
    showCard({
      force: !!force,
      onceEver: true,
      storageKey: NOTIFY_KEY,
      trackPrefix: "pwa_notify_prompt",
      icon: BELL_SVG,
      title: "فعّل تنبيهات الأسعار",
      body: iosNeedsInstall
        ? "إشعارات الأسعار على الآيفون بتشتغل بعد ما تضيف الموقع للشاشة الرئيسية. دوس «إزاي أضيفه؟» وفعّلها بعدها من الجرس."
        : "هنبعتلك إشعار أول ما سعر منتج بتتابعه ينزل — حتى لو قفلت الموقع. من غير إزعاج، تنبيهات أسعار بس.",
      primaryLabel: iosNeedsInstall ? "إزاي أضيفه؟" : "فعّل الإشعارات",
      laterLabel: "مش دلوقتي",
      onPrimary: function (ui) {
        if (iosNeedsInstall) {
          ui.message("من سفاري: زر المشاركة ← «إضافة إلى الشاشة الرئيسية». بعدها افتح الموقع من الأيقونة ودوس «فعّل الإشعارات» من الجرس.");
          setTimeout(function () { ui.dismiss(SNOOZE_DAYS); }, 12000);
          return;
        }
        ui.button.disabled = true;
        ui.button.textContent = "… مستني إذنك";
        enableNotifications().then(function (result) {
          if (result.ok) {
            track("pwa_notify_prompt_enabled");
            ui.done("تمام — الإشعارات اشتغلت. تابع أي منتج من الجرس وهننبهك لما سعره ينزل.");
          } else if (result.denied) {
            ui.message("الإشعارات مقفولة من المتصفح — تقدر تفعّلها من إعدادات المتصفح لو حابب.");
            setTimeout(function () { ui.dismiss(30); }, 4000);
          } else {
            ui.button.disabled = false;
            ui.button.textContent = "فعّل الإشعارات";
            ui.message("مقدرناش نحفظ الاشتراك على السيرفر — جرّب تاني.");
          }
        }).catch(function () {
          ui.button.disabled = false;
          ui.button.textContent = "فعّل الإشعارات";
          ui.message("حصلت مشكلة — تأكد إنك موافق على الإشعارات وجرّب تاني.");
        });
      }
    });
  }

  /* The bell on every card calls this when a follow is saved without push
     enabled, so a tap can turn into a real server-side follow. force=true
     bypasses the once-per-session cap: the visitor asked for it. */
  window.__ishtryemtaNotifyCard = function () { showNotifyCard(true); };

  function showInstallBar() {
    var iosHint = !deferredInstall && isIOSSafari;
    showCard({
      onceEver: true,
      storageKey: INSTALL_KEY,
      trackPrefix: "pwa_install_prompt",
      icon: '<img src="' + BASE + 'icon-192.png" alt="" />',
      title: "ثبّت اشتري إمتى على الشاشة الرئيسية",
      body: iosHint
        ? "اضغط زر المشاركة في سفاري واختار «إضافة إلى الشاشة الرئيسية» — هتفتح المتجر بضغطة واحدة وتوصلك تنبيهات الأسعار."
        : "افتح المتجر بضغطة واحدة من غير ما تدوّر عليه، وتابع نزول الأسعار أسرع.",
      primaryLabel: iosHint ? "فهمت" : "ثبّت التطبيق",
      laterLabel: iosHint ? null : "مش دلوقتي",
      onPrimary: function (ui) {
        if (iosHint) { ui.dismiss(SNOOZE_DAYS); return; }
        if (!deferredInstall) { ui.dismiss(SNOOZE_DAYS); return; }
        var promptEvent = deferredInstall;
        deferredInstall = null;
        promptEvent.prompt();
        promptEvent.userChoice.then(function (choice) {
          if (choice && choice.outcome === "accepted") {
            track("pwa_install_prompt_accepted");
            ui.done("تمام — التطبيق بيتثبت دلوقتي.");
          } else {
            ui.dismiss(SNOOZE_DAYS);
          }
        }).catch(function () { ui.dismiss(SNOOZE_DAYS); });
      }
    });
  }

  function decide() {
    if (shownThisSession() || cardEl) return;

    var notifyEligible = notifySupported() &&
      Notification.permission !== "denied" &&
      !isDone(NOTIFY_KEY) && !isSnoozed(NOTIFY_KEY);

    if (notifyEligible) {
      alreadySubscribed().then(function (subscribed) {
        if (subscribed) {
          writeState(NOTIFY_KEY, "done", 0);
          decideInstall();
        } else {
          showNotifyCard();
        }
      });
      return;
    }
    decideInstall();
  }

  function decideInstall() {
    if (standalone || isDone(INSTALL_KEY) || isSnoozed(INSTALL_KEY)) return;
    if (deferredInstall || isIOSSafari) showInstallBar();
    /* If beforeinstallprompt arrives after our delay (engagement heuristics
       vary), surface the bar then — still only if nothing else showed. */
    else if (!isIOS) {
      window.addEventListener("beforeinstallprompt", function () {
        if (!cardEl && !shownThisSession() && !standalone &&
            !isDone(INSTALL_KEY) && !isSnoozed(INSTALL_KEY)) {
          showInstallBar();
        }
      });
    }
  }

  function start() {
    if (document.visibilityState === "hidden") {
      document.addEventListener("visibilitychange", function onVisible() {
        if (document.visibilityState === "visible") {
          document.removeEventListener("visibilitychange", onVisible);
          setTimeout(decide, SHOW_DELAY_MS);
        }
      });
      return;
    }
    setTimeout(decide, SHOW_DELAY_MS);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", start);
  } else {
    start();
  }
})();
