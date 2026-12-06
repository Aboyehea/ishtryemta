/* «مشاركة المنتج» — المرحلة 1 (2026-12-06). ملف مستقل، الرئيسية فقط.
   يُحمّل بـ <script defer> بعد السكربت المضمّن، مثل link-search.js.
   لا يمس أي منطق أسعار أو أحكام أو أفلييت أو تتبع — يقرأ فقط البيانات
   الظاهرة في الكرت (data-* attributes) ويشارك رابط صفحة المنتج الدائمة.

   السلسلة: Web Share API (إن وُجد) ← نسخ الرابط+النص (clipboard) ←
   واتساب (wa.me) إن فشل النسخ. إلغاء المستخدم للمشاركة لا يفعّل أي بديل.
   الرابط المُشارَك دائمًا: products/<id>.html — وليس رابط أفلييت أبدًا.
   حدث GA4 واحد: share_click {method, product_id} — بلا أي بيانات شخصية. */
(function () {
  "use strict";

  function productUrl(id) {
    // رابط صفحة المنتج الدائمة — نسبةً لعنوان الصفحة الحالية (الرئيسية)،
    // فيعمل على أي دومين/مسار دون تثبيت عنوان في الكود.
    try {
      return new URL("products/" + id + ".html", window.location.href).href;
    } catch (e) {
      return window.location.origin + "/ishtryemta/products/" + id + ".html";
    }
  }

  /* نص المشاركة: الاسم + أقل سعر متتبَّع + المتجر + الحكم + الرابط.
     أي جزء غير متاح أو غير صحيح يُحذف من النص — لا يُخترع أبدًا. */
  function shareText(btn) {
    var name = btn.getAttribute("data-name") || "";
    var price = btn.getAttribute("data-price") || "";
    var store = btn.getAttribute("data-store") || "";
    var verdict = btn.getAttribute("data-verdict") || "";
    var parts = [];
    if (name) parts.push(name);
    if (price && store) {
      parts.push("أقل سعر " + price + " جنيه على " + store);
    } else if (price) {
      parts.push("أقل سعر " + price + " جنيه");
    }
    if (verdict === "buy") parts.push("اشتري دلوقتي ✓");
    else if (verdict === "wait") parts.push("استنى شوية");
    return parts.join(" — ");
  }

  function fireGa4(method, productId) {
    try {
      if (window.gtag) window.gtag("event", "share_click", { method: method, product_id: productId });
    } catch (e) { /* التحليلات غائبة/محجوبة — المشاركة نفسها لا تتأثر */ }
  }

  function flashCopied(btn) {
    var oldTitle = btn.getAttribute("title") || "";
    btn.classList.add("done");
    btn.setAttribute("title", "✓ اتنسخ الرابط");
    btn.setAttribute("aria-label", "✓ اتنسخ الرابط");
    setTimeout(function () {
      btn.classList.remove("done");
      btn.setAttribute("title", oldTitle);
      btn.setAttribute("aria-label", oldTitle);
    }, 2000);
  }

  function copyFallback(text, url, btn, productId) {
    var full = text ? text + "\n" + url : url;
    function done() {
      flashCopied(btn);
      fireGa4("copy", productId);
    }
    function whatsapp() {
      // النسخ فشل أيضًا — افتح واتساب بالنص الجاهز.
      fireGa4("whatsapp", productId);
      window.open("https://wa.me/?text=" + encodeURIComponent(full), "_blank", "noopener");
    }
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(full).then(done, function () {
        // clipboard API رفض (إذن/سياق غير آمن) — جرّب الطريقة القديمة.
        legacyCopy(full, done, whatsapp);
      });
    } else {
      legacyCopy(full, done, whatsapp);
    }
  }

  function legacyCopy(text, done, whatsapp) {
    try {
      var ta = document.createElement("textarea");
      ta.value = text;
      ta.setAttribute("readonly", "");
      ta.style.position = "fixed";
      ta.style.opacity = "0";
      document.body.appendChild(ta);
      ta.select();
      var ok = document.execCommand("copy");
      document.body.removeChild(ta);
      if (ok) done();
      else whatsapp();
    } catch (e) {
      whatsapp();
    }
  }

  function onShareClick(btn) {
    var productId = btn.getAttribute("data-id") || "";
    if (!productId) return;
    var url = productUrl(productId);
    var text = shareText(btn);
    var title = btn.getAttribute("data-name") || "اشتري إمتى";
    if (navigator.share) {
      navigator.share({ title: title, text: text, url: url }).then(
        function () { fireGa4("webshare", productId); },
        function (err) {
          // المستخدم ألغى المشاركة بنفسه — لا بديل ولا إزعاج.
          if (err && err.name === "AbortError") return;
          copyFallback(text, url, btn, productId);
        }
      );
    } else {
      copyFallback(text, url, btn, productId);
    }
  }

  // تفويض واحد على المستند — الكروت تُعاد بناؤها مع كل بحث/فلتر،
  // فالاستماع على مستوى المستند يبقى صالحًا دون إعادة ربط.
  document.addEventListener("click", function (ev) {
    var t = ev.target;
    var btn = t && t.closest ? t.closest(".share-btn") : null;
    if (!btn) return;
    ev.preventDefault();
    onShareClick(btn);
  }, false);
})();
