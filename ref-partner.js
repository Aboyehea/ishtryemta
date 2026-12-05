/* «نظام الشراكة» — ref links (2026-12-05). HOMEPAGE ONLY, pure add-on: it
   reads ?ref=<slug> from the URL, remembers it for 30 days, shows a small
   chip, and tags Noon outbound affiliate links with utm_content=ref-<slug>
   so sales from that partner are attributable. It never touches the catalog,
   the grid, the search box, the link-search box, or any existing behavior.
   Loaded with <script defer> AFTER the inline script.

   Rules (firm):
   - Slug = lowercase latin letters/digits/dash only, 1-30 chars. Anything
     else is rejected silently — no DOM injection, no storage, no tagging.
   - Only Noon tracked links (href contains utm_medium=AFF5ba6fa48ec76) are
     tagged, on click (delegated — the grid is rendered dynamically). Jumia
     jmia.io links and every other link are NEVER modified.
   - The slug is inserted via textContent only, never innerHTML.
   - gtag event fires only if window.gtag exists, inside try/catch. */
(function () {
  "use strict";

  var KEY = "ishtryemta_ref";
  var TTL_MS = 30 * 24 * 60 * 60 * 1000; /* 30 days */
  var SLUG_RE = /^[a-z0-9-]{1,30}$/;
  var NOON_MARK = "utm_medium=AFF5ba6fa48ec76";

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

  function fireVisit(ref) {
    try {
      if (window.gtag) window.gtag("event", "ref_visit", { ref: ref });
    } catch (e) {
      /* analytics absent/blocked — ignore */
    }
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
  fireVisit(ref);

  /* 2. Tag Noon tracked outbound links on click (delegated). */
  document.addEventListener("click", function (ev) {
    var t = ev.target;
    var a = t && t.closest ? t.closest("a") : null;
    if (!a || !a.href) return;
    if (a.href.indexOf(NOON_MARK) === -1) return;
    try {
      var u = new URL(a.href);
      u.searchParams.set("utm_content", "ref-" + ref);
      a.href = u.toString();
    } catch (e) {
      /* malformed href — leave the link untouched */
    }
  }, false);
})();
