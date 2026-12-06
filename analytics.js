/**
 * analytics.js — «ذكاء الطلب والأفلييت» — اشتري إمتى
 *
 * مسجّل أحداث خفيف في المتصفح. fire-and-forget: إن فشل الإرسال لا يتأثر
 * البحث ولا الضغطات ولا الحكم ولا المشاركة إطلاقًا.
 *
 * ماذا يراقب (DOM فقط — لا يغيّر أي كود موجود):
 *   - search      : استقرار نص البحث 800ms → نص البحث + المنتجات الظاهرة
 *                   (مع لقطة حالة كل متجر — نون/جوميا — داخل كل كرت، R2)
 *   - click       : ضغطة زر شراء / رابط متجر / زر رجوع للمتجر
 *   - view        : فتح صفحة منتج (products/<id>.html)
 *   - link_search : ظهور نتيجة «ابحث بالرابط»
 *
 * ماذا لا يفعل أبدًا:
 *   - لا كوكيز، لا localStorage، لا معرّفات، لا IP، لا User-Agent.
 *   - لا يمنع أي حدث ولا يعدّل أي رابط ولا يوقف أي انتشار.
 *   - لا يرسل نص بحث يبدو رقم هاتف أو بريدًا أو رابطًا أو رقمًا قوميًا
 *     (تنقية أشد في R2 — والعامل يعيد الفحص دفاعًا ثانيًا).
 *
 * منع التكرار (R2): نفس البحث + نفس قائمة الظهور داخل 60 ثانية يُرسل
 * مرة واحدة فقط؛ بعد 60 ثانية يُحتسب التكرار بحثًا حقيقيًا.
 *
 * الإرسال: navigator.sendBeacon أولًا، وfetch(keepalive) بديلًا.
 * نوع المحتوى text/plain عمدًا — طلب CORS بسيط بلا preflight،
 * والعامل يقرأ الجسم كـ JSON بغض النظر عن نوع المحتوى.
 *
 * التحميل: <script src="analytics.js" defer></script>
 *   - الرئيسية: بعد share.js في index.html (يولّدها build.py).
 *   - صفحات المنتجات: <script src="../analytics.js" defer></script>.
 * يعمل defer بعد تحليل الصفحة، أي بعد تنفيذ السكربت المضمّن — كل
 * العناصر والدوال العامة (PRODUCTS, catalogMatchFor...) متاحة.
 */
(function () {
  "use strict";

  /* ---------- الإعداد ---------- */
  var WORKER_URL = "https://ishtryemta-live.ishtryemta.workers.dev";
  var ENDPOINT = WORKER_URL + "/event";
  var DEBOUNCE_MS = 800;      // استقرار البحث قبل التسجيل
  var MAX_SHOWN = 20;         // حد المنتجات الظاهرة في حدث search واحد
  var MAX_LIVE_SHOWN = 12;    // حد نتائج البحث المباشر في حدث واحد
  var MAX_Q_LEN = 60;         // حد طول نص البحث
  var MAX_EVENTS_PER_LOAD = 200; // حد أمان ضد حلقة خطأ
  var SLUG_RE = /^[a-z0-9][a-z0-9\-]{0,80}$/;
  var STORES = { jumia: 1, noon: 1, amazon: 1 };

  var eventsSent = 0;
  var lastSearchSig = "";
  var lastSearchAt = 0;
  var DEDUP_MS = 60000; // نافذة منع التكرار (R2): نفس البحث + نفس الظهور
                        // داخل 60 ثانية يُرسل مرة واحدة فقط؛ بعدها
                        // يُحتسب التكرار بحثًا حقيقيًا.

  /* ---------- أدوات صغيرة ---------- */
  function $(sel, root) { try { return (root || document).querySelector(sel); } catch (e) { return null; } }
  function $all(sel, root) { try { return Array.prototype.slice.call((root || document).querySelectorAll(sel)); } catch (e) { return []; } }

  function slugFromHref(href) {
    var m = String(href || "").match(/products\/([a-z0-9][a-z0-9\-]*)\.html/);
    return m ? m[1] : null;
  }

  function storeFromUrl(u) {
    u = String(u || "");
    if (u.indexOf("jmia.io/") !== -1 || u.indexOf("jumia.com") !== -1) return "jumia";
    if (u.indexOf("noon.com") !== -1) return "noon";
    if (u.indexOf("amazon.eg") !== -1 || u.indexOf("amazon.com") !== -1) return "amazon";
    return null;
  }

  function isTrackedHref(href) {
    href = String(href || "");
    return href.indexOf("jmia.io/") !== -1 ||
      href.indexOf("utm_medium=AFF5ba6fa48ec76") !== -1 ||
      href.indexOf("tag=ishtryemta-20") !== -1;
  }

  /* نص بحث نظيف؛ "" تعني: لا ترسل (فارغ أو يبدو بيانات شخصية).
     R2 — قواعد أشد (والعامل يعيد الفحص دفاعًا ثانيًا):
     - توحيد الأرقام العربية المشرقية/الفارسية إلى غربية أولًا.
     - بريد (@) / رابط (http أو www.) / رقم هاتف.
     - سلسلة أرقام ≥7 متتالية، أو مجموع أرقام ≥11 (هاتف/رقم قومي بفواصل).
     - رموز فقط بلا حروف ولا أرقام.
     بحث مثل «ريدمي نوت 14 برو 256» آمن: أرقامه قليلة ومتفرقة. */
  function normalizeDigits(s) {
    return String(s || "").replace(/[٠-٩]/g, function (d) { return "٠١٢٣٤٥٦٧٨٩".indexOf(d); })
      .replace(/[۰-۹]/g, function (d) { return "۰۱۲۳۴۵۶۷۸۹".indexOf(d); });
  }
  function cleanQuery(q) {
    q = normalizeDigits(String(q || "").trim().replace(/\s+/g, " "));
    if (!q) return "";
    if (q.length > MAX_Q_LEN) q = q.slice(0, MAX_Q_LEN);
    if (/@/.test(q)) return "";                                   // بريد
    if (/https?:\/\/|www\./i.test(q)) return "";                   // رابط
    if (/^\+?[\d\s\-().]{8,}$/.test(q)) return "";                 // رقم هاتف
    if (/\d{7,}/.test(q)) return "";                               // سلسلة أرقام طويلة
    if (q.replace(/\D/g, "").length >= 11) return "";              // هاتف/قومي بفواصل
    if (!/[A-Za-z\u0600-\u06FF0-9]/.test(q)) return "";            // رموز فقط
    return q;
  }

  /* مطابقة كتالوج لرابط مباشر (دالة عامة من link-search.js إن وُجدت). */
  function catalogSlugForLive(buyUrl) {
    try {
      if (typeof catalogMatchFor === "function") {
        var p = catalogMatchFor(buyUrl);
        return p && p.id ? p.id : null;
      }
    } catch (e) {}
    return null;
  }

  /* ---------- الإرسال (fire-and-forget) ---------- */
  function send(evt) {
    if (eventsSent >= MAX_EVENTS_PER_LOAD) return;
    eventsSent++;
    try {
      var body = JSON.stringify(evt);
      if (navigator.sendBeacon) {
        navigator.sendBeacon(ENDPOINT, new Blob([body], { type: "text/plain" }));
      } else if (window.fetch) {
        fetch(ENDPOINT, {
          method: "POST",
          headers: { "Content-Type": "text/plain" },
          body: body,
          keepalive: true
        }).catch(function () {});
      }
    } catch (e) {
      /* صامت عمدًا — الإحصائيات لا تكسر المتجر أبدًا. */
    }
  }

  /* ---------- 1) البحث ---------- */
  /* لقطة حالة كل متجر داخل الكرت (R2 — منتج × متجر): لكل صف سعر
     (.price-row) نعرف المتجر من نص الصف أو رابط الشراء، والحالة من
     وجود رابط <a> داخل .store (متتبَّع = 1) مقابل وسم «للعلم فقط»
     (بلا رابط = 0). أمازون مستبعد عمدًا (غير موثّق). ما يُعرض على
     الشاشة هو ما يُحتسب — لا نعتمد على مصفوفة PRODUCTS (قد تختلف
     عما عرضه render فعلًا). رابط متتبَّع يغلب إن تكرر الصف. */
  function collectCardStores(card) {
    var stores = {};
    $all(".price-row", card).forEach(function (row) {
      var storeEl = $(".store", row);
      if (!storeEl) return;
      var link = $("a", storeEl);
      var store = link ? storeFromUrl(link.getAttribute("href")) : null;
      if (!store) {
        var t = storeEl.textContent || "";
        if (t.indexOf("جوميا") !== -1) store = "jumia";
        else if (t.indexOf("نون") !== -1) store = "noon";
      }
      if (store !== "jumia" && store !== "noon") return;
      var v = link ? 1 : 0;
      if (stores[store] == null || v === 1) stores[store] = v;
    });
    return stores;
  }

  function collectShown() {
    var grid = $("#grid");
    var shown = [];
    if (grid) {
      $all("article.card", grid).slice(0, MAX_SHOWN).forEach(function (card) {
        var nameA = $("a.card-name", card);
        var id = nameA ? slugFromHref(nameA.getAttribute("href")) : null;
        if (!id || !SLUG_RE.test(id)) return;
        var buyBtn = $(".buy-btn.big", card);
        var verdict = $(".verdict-badge.buy", card) ? "buy" : "wait";
        shown.push({ id: id, tracked: !!buyBtn, verdict: verdict, stores: collectCardStores(card) });
      });
    }
    return shown;
  }

  function collectLiveShown() {
    var liveGrid = $("#liveGrid");
    var out = [];
    if (!liveGrid) return out;
    $all("article.card", liveGrid).slice(0, MAX_LIVE_SHOWN).forEach(function (card) {
      var buyBtn = $("a.buy-btn", card);
      var cat = $(".cat", card);
      var catText = cat ? cat.textContent : "";
      var store = buyBtn ? storeFromUrl(buyBtn.getAttribute("href")) : null;
      if (!store) {
        if (catText.indexOf("جوميا") !== -1) store = "jumia";
        else if (catText.indexOf("نون") !== -1) store = "noon";
        else if (catText.indexOf("أمازون") !== -1) store = "amazon";
      }
      if (!store || !STORES[store]) return;
      var id = buyBtn ? catalogSlugForLive(buyBtn.getAttribute("href")) : null;
      out.push({ store: store, tracked: !!buyBtn, id: id });
    });
    return out;
  }

  function logSearchNow() {
    var input = $("#searchInput");
    if (!input) return;
    var q = cleanQuery(input.value);
    if (!q) return;
    var shown = collectShown();
    var liveShown = collectLiveShown();
    var sig = q + "|" + shown.map(function (s) { return s.id; }).join(",") +
      "|" + liveShown.map(function (s) { return s.store + ":" + (s.id || "-"); }).join(",");
    // R2: منع التكرار داخل 60 ثانية فقط — بعدها يُحتسب التكرار
    // بحثًا حقيقيًا (الجولة الأولى كانت تحذفه للأبد).
    var now = Date.now();
    if (sig === lastSearchSig && now - lastSearchAt < DEDUP_MS) return;
    lastSearchSig = sig;
    lastSearchAt = now;
    send({ type: "search", q: q, shown: shown, liveShown: liveShown });
  }

  var searchTimer = null;
  function armSearchLog() {
    if (searchTimer) clearTimeout(searchTimer);
    searchTimer = setTimeout(logSearchNow, DEBOUNCE_MS);
  }

  /* ---------- 2) الضغطات ---------- */
  function onDocumentClick(ev) {
    var a = null;
    try {
      var t = ev.target;
      a = t && t.closest ? t.closest("a") : null;
    } catch (e) { return; }
    if (!a) return;
    var href = a.getAttribute("href") || "";
    if (!href || href.charAt(0) === "#") return;

    var kind = null;
    if (a.classList && a.classList.contains("buy-btn")) kind = "buy";
    else if (a.closest && (a.closest(".price-row") || a.closest("#liveGrid") || a.closest(".card"))) kind = "store";
    else if (a.classList && a.classList.contains("chip")) kind = "fallback";
    if (!kind) return;

    var store = storeFromUrl(href);
    if (!store) return;

    /* معرّف المنتج: كرت الكتالوج ← رابط الاسم؛ صفحة منتج ← المسار؛
       كرت مباشر ← مطابقة الكتالوج للرابط. */
    var id = null;
    var card = a.closest ? a.closest("article.card") : null;
    if (card) {
      var nameA = $("a.card-name", card);
      if (nameA) id = slugFromHref(nameA.getAttribute("href"));
    }
    if (!id) {
      var m = String(location.pathname || "").match(/products\/([a-z0-9][a-z0-9\-]*)\.html/);
      if (m) id = m[1];
    }
    if (!id && kind !== "fallback") id = catalogSlugForLive(href);
    if (id && !SLUG_RE.test(id)) id = null;

    var live = !!(a.closest && (a.closest("#liveGrid") || a.closest("#linksearch-result")));
    send({
      type: "click",
      store: store,
      kind: kind,
      id: id,
      tracked: kind === "buy" ? true : isTrackedHref(href),
      live: live
    });
  }

  /* ---------- 3) فتح صفحة منتج ---------- */
  function logProductView() {
    var m = String(location.pathname || "").match(/products\/([a-z0-9][a-z0-9\-]*)\.html/);
    if (!m) return;
    send({ type: "view", id: m[1] });
  }

  /* ---------- 4) «ابحث بالرابط» ---------- */
  var linkSearchPending = false;
  var linkSearchTimer = null;
  function watchLinkSearch() {
    var btn = $("#linksearch-btn");
    var box = $("#linksearch-result");
    if (!btn || !box) return;
    btn.addEventListener("click", function () {
      linkSearchPending = true;
      /* R2: مؤقّت لمرة واحدة لكل ضغطة (الجولة الأولى كانت setInterval
         يعيد الضبط كل 30 ثانية إلى الأبد). */
      if (linkSearchTimer) clearTimeout(linkSearchTimer);
      linkSearchTimer = setTimeout(function () { linkSearchPending = false; }, 30000);
    });
    var obs = new MutationObserver(function () {
      if (!linkSearchPending) return;
      var card = $(".card", box);
      if (!card) return;
      linkSearchPending = false;
      var cat = $(".cat", card);
      var catText = cat ? cat.textContent : "";
      var store = null;
      if (catText.indexOf("جوميا") !== -1) store = "jumia";
      else if (catText.indexOf("نون") !== -1) store = "noon";
      else if (catText.indexOf("أمازون") !== -1) store = "amazon";
      if (!store) return;
      var nameA = $("a.card-name", card);
      var matched = nameA ? slugFromHref(nameA.getAttribute("href")) : null;
      if (matched && !SLUG_RE.test(matched)) matched = null;
      send({ type: "link_search", store: store, matched: matched });
    });
    obs.observe(box, { childList: true, subtree: true });
  }

  /* ---------- الربط ---------- */
  function init() {
    var input = $("#searchInput");
    if (input) {
      input.addEventListener("input", armSearchLog);
      var btn = $("#searchBtn");
      if (btn) btn.addEventListener("click", function () {
        if (searchTimer) clearTimeout(searchTimer);
        logSearchNow();
      });
    }
    document.addEventListener("click", onDocumentClick, false);
    logProductView();
    watchLinkSearch();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
