/* «نظام الشراكة» — ref links (2026-12-05, extended 2026-12-19).
   Loaded on EVERY page type (homepage, product, category) with <script defer>.
   It reads ?ref=<slug>, remembers it for 30 days, shows a small chip when the
   page has one, tags outbound buy links so the store sees the partner, and
   sends a GA4 event so the partner's numbers survive the 30-day cookie and a
   different device.

   It never touches the catalog, the grid, the search box or any existing
   behavior.

   Rules (firm):
   - Slug = lowercase latin letters/digits/dash only, 1-30 chars. Anything
     else is rejected silently: no DOM injection, no storage, no tagging.
   - Tracked outbound families only, on click (delegated, because the grid
     renders after load): Jumia (jmia.io/jumia.com.eg), Admitad fashion
     (qwpeg.com/rzekl.com/codeaven.com), Amazon.eg tagged links.
     Noon is reference-only since 2026-12-22: never tagged, never counted
     as a buy click. Every other link is NEVER modified.
   - محكمة الأسعار (2026-12-24): every buy click also beacons the page,
     product id, store, tracked destination and campaign to the partners
     worker, which stamps it with the exact Africa/Cairo time so a later
     JForce/Admitad sale can be matched to this click. No IP, no customer
     data — slug, time, product, destination only.
   - Every tagged click also fires the GA4 event ref_outbound with the ref,
     the store, the product id and the page path, whether or not the store
     keeps our parameter.
   - The slug is inserted via textContent only, never innerHTML.
   - gtag fires only if window.gtag exists, inside try/catch. */
(function () {
  "use strict";

  var KEY = "ishtryemta_ref";
  var VID_KEY = "ishtryemta_vid";
  var API = "https://ishtryemta-partners.ishtryemta.workers.dev";
  var TTL_MS = 30 * 24 * 60 * 60 * 1000; /* 30 days */
  var SLUG_RE = /^[a-z0-9-]{1,30}$/;
  var STORE_HOSTS = {
    "jmia.io": "jumia", "www.jumia.com.eg": "jumia", "jumia.com.eg": "jumia",
    "eg.jumia.is": "jumia",
    "qwpeg.com": "noracora", "rzekl.com": "justfashionnow",
    "codeaven.com": "stylewe",
    "www.amazon.eg": "amazon", "amazon.eg": "amazon"
  };

  function validSlug(s) {
    return typeof s === "string" && SLUG_RE.test(s);
  }

  function readStored() {
    try {
      var raw = window.localStorage.getItem(KEY);
      if (!raw) return null;
      var obj = JSON.parse(raw);
      if (!obj || !validSlug(obj.ref)) return null;
      if (typeof obj.ts !== "number" || Date.now() - obj.ts > TTL_MS) return null;
      return obj.ref;
    } catch (e) {
      return null;
    }
  }

  function storeRef(ref) {
    try {
      window.localStorage.setItem(KEY, JSON.stringify({ ref: ref, ts: Date.now() }));
    } catch (e) {
      /* storage unavailable (private mode etc.) — chip + tagging still work
         for this visit; nothing else breaks. */
    }
  }

  function showChip(ref) {
    var chip = document.getElementById("ref-chip");
    var name = document.getElementById("ref-name");
    if (!chip || !name) return;
    name.textContent = ref; /* textContent only — never innerHTML with input */
    chip.hidden = false;
  }

  /* A random, anonymous browser id. It exists only so a partner's dashboard can
     say "how many people" instead of "how many page opens". No name, no email,
     nothing that identifies anyone, and it never leaves this browser except to
     be counted. */
  function visitorId() {
    try {
      var v = window.localStorage.getItem(VID_KEY);
      if (v && /^[A-Za-z0-9_-]{8,40}$/.test(v)) return v;
      var bytes = new Uint8Array(12);
      if (window.crypto && window.crypto.getRandomValues) {
        window.crypto.getRandomValues(bytes);
      } else {
        for (var i = 0; i < bytes.length; i++) bytes[i] = Math.floor(Math.random() * 256);
      }
      var s = "";
      for (var j = 0; j < bytes.length; j++) s += ("0" + bytes[j].toString(16)).slice(-2);
      window.localStorage.setItem(VID_KEY, s);
      return s;
    } catch (e) {
      return "";
    }
  }

  /* Count the visit / the store click for the partner's own dashboard.
     Fire-and-forget: a blocked beacon must never affect the page. */
  function hit(type, extra) {
    try {
      var u = API + "/p/hit?ref=" + encodeURIComponent(ref) + "&t=" + type +
        "&v=" + encodeURIComponent(visitorId()) +
        "&pg=" + encodeURIComponent(window.location.pathname);
      try {
        var camp = new URLSearchParams(window.location.search).get("utm_campaign");
        if (camp) u += "&camp=" + encodeURIComponent(camp.slice(0, 80));
      } catch (e) {}
      if (extra) {
        if (extra.product) u += "&pid=" + encodeURIComponent(String(extra.product).slice(0, 200));
        if (extra.store) u += "&store=" + encodeURIComponent(extra.store);
        if (extra.dest) u += "&dest=" + encodeURIComponent(String(extra.dest).slice(0, 600));
      }
      if (navigator.sendBeacon) {
        navigator.sendBeacon(u);
      } else {
        var img = new Image();
        img.src = u;
      }
    } catch (e) {
      /* counting is best-effort; the page never depends on it */
    }
  }

  function fire(name, params) {
    try {
      if (window.gtag) window.gtag("event", name, params);
    } catch (e) {
      /* analytics absent/blocked — ignore */
    }
  }

  /* Which store does this link belong to? null = not ours to touch. */
  function storeOf(a) {
    var href = a && a.href;
    if (!href) return null;
    try {
      var u = new URL(href);
      if (STORE_HOSTS[u.hostname]) return STORE_HOSTS[u.hostname];
    } catch (e) {
      /* malformed href — not ours */
    }
    return null;
  }

  /* 1. Fresh ?ref= wins over a stored one. */
  var ref = null;
  try {
    var q = new URLSearchParams(window.location.search).get("ref");
    if (validSlug(q)) ref = q;
  } catch (e) {
    /* URLSearchParams unavailable — fall through to stored ref */
  }
  if (ref) {
    storeRef(ref);
  } else {
    ref = readStored();
  }

  if (!ref) return; /* no partner active — site behaves exactly as before */

  showChip(ref);
  fire("ref_visit", { ref: ref, page: window.location.pathname });
  hit("v");

  /* 2. Tag our outbound buy links on click (delegated), and report the click. */
  document.addEventListener("click", function (ev) {
    var t = ev.target;
    var a = t && t.closest ? t.closest("a") : null;
    if (!a) return;
    var store = storeOf(a);
    if (!store) return;
    try {
      var u = new URL(a.href);
      u.searchParams.set("utm_content", "ref-" + ref);
      a.href = u.toString();
    } catch (e) {
      /* malformed href — leave the link untouched */
    }
    var product = (a.closest("[data-pid]") && a.closest("[data-pid]").getAttribute("data-pid")) || "";
    if (!product) {
      var pm = window.location.pathname.match(/\/products\/([^/.]+)\.html/);
      if (pm) product = pm[1];
    }
    hit("c", { product: product, store: store, dest: a.href });
    fire("ref_outbound", {
      ref: ref,
      store: store,
      page: window.location.pathname,
      product: product
    });
  }, false);
})();

/* ---- first-party source counter (2026-12-19) -------------------------
   One hit per page view, sent to the site's own worker. It records only the
   referral host, the utm tags on the landing URL and the landing path.
   No IP, no user agent, no cookie, no id: nothing here follows a person. */
(function () {
  "use strict";
  try {
    var API = "https://ishtryemta-live.ishtryemta.workers.dev/v1/hit";
    var ref = "";
    try {
      if (document.referrer) {
        var h = new URL(document.referrer).hostname.replace(/^www\./, "").toLowerCase();
        if (h && h !== location.hostname.replace(/^www\./, "")) ref = h;
      }
    } catch (e) {}
    var q = new URLSearchParams(location.search);
    var payload = JSON.stringify({
      r: ref,
      s: (q.get("utm_source") || "").slice(0, 40),
      m: (q.get("utm_medium") || "").slice(0, 40),
      c: (q.get("utm_campaign") || "").slice(0, 60),
      ct: (q.get("utm_content") || "").slice(0, 40),
      p: location.pathname
    });
    /* text/plain on purpose: a Blob typed application/json is not a
       CORS-safelisted request, so sendBeacon would need a preflight it cannot
       perform and the hit would silently never arrive. Measured 2026-12-19:
       with application/json nothing reached the worker, with text/plain the
       same payload landed. The worker parses the body as JSON either way. */
    if (navigator.sendBeacon) {
      navigator.sendBeacon(API, new Blob([payload], { type: "text/plain;charset=UTF-8" }));
    } else {
      fetch(API, { method: "POST", body: payload, headers: { "Content-Type": "application/json" }, keepalive: true });
    }
  } catch (e) {}
})();
