/* «ابحث بالرابط» — add-on (2026-12-05). HOMEPAGE ONLY, pure add-on: it reads
   the globals the inline homepage JS already defines (PRODUCTS, CATS,
   WORKER_URL, NOON_UTM, noonCode, catalogMatchFor, cmpRowsHtml, normAr, esc,
   fmt, lowestFresh) and reuses the existing card classes (.card, .grid,
   .price-row, .buy-btn, .verdict-badge, .tag-info, .badge-lowest, .save-line).
   It never touches the catalog, the grid, the search box, or any existing
   behavior. Loaded with <script defer> AFTER the inline script, so all
   globals above already exist when this runs.

   Flow: paste a product link (Noon/Jumia/Amazon) -> Worker /resolve-link
   identifies it (store, name, price, image) -> match against the catalog
   (exact Noon code / Jumia tail / pasted URL, then fuzzy name match) ->
   matched: full catalog card (comparison + verdict + buy button); unmatched:
   the pasted product itself + live Noon alternatives.

   Affiliate rules (firm): Noon buy link = pasted/matched URL + NOON_UTM
   (query stripped first). Jumia buy link = the matched catalog row's jmia.io
   affiliate_url ONLY — never a plain Jumia URL. Amazon: display-only, never
   a buy link. */
(function () {
  "use strict";
  var box = document.getElementById("linksearch-box");
  if (!box) return;
  var input = document.getElementById("linksearch-input");
  var btn = document.getElementById("linksearch-btn");
  var out = document.getElementById("linksearch-result");
  var seq = 0;

  var ERR_NOT_PRODUCT = "الرابط مش منتج — الزق رابط منتج من نون أو جوميا أو أمازون";
  var ERR_FETCH = "مقدرناش نقرا الرابط — جرّب تنسخ اسم المنتج في البحث العادي";

  function noonBuyUrl(url) {
    var clean = String(url || "").split("?")[0].split("#")[0];
    return clean + "?" + NOON_UTM;
  }
  function jumiaTail(url) {
    var m = String(url || "").match(/\/([^\/\?#]+)\.html(?:[\?#]|$)/);
    if (!m) return null;
    var mm = m[1].match(/(mpg\d+|\d{6,})$/);
    return mm ? mm[1] : null;
  }
  function cleanUrl(url) {
    return String(url || "").split("?")[0].split("#")[0];
  }

  /* (a) exact: Noon code -> catalogMatchFor; Jumia tail in a catalog Jumia
     row URL; pasted URL equals a catalog row URL. (b) fuzzy: token-overlap
     score on the normalized pasted name vs the catalog product tokens. */
  function matchCatalog(d) {
    if (d.code) {
      var byCode = catalogMatchFor(d.url);
      if (byCode) return byCode;
    }
    var tail = d.tail || jumiaTail(d.url);
    if (tail) {
      var byTail = PRODUCTS.find(function (p) {
        return p.prices.some(function (r) { return r.url && r.url.indexOf(tail) !== -1; });
      });
      if (byTail) return byTail;
    }
    var past = cleanUrl(d.url);
    if (past) {
      var byUrl = PRODUCTS.find(function (p) {
        return p.prices.some(function (r) { return r.url && cleanUrl(r.url) === past; });
      });
      if (byUrl) return byUrl;
    }
    var nameTokens = normAr(d.name || "").split(/[\s\-–—\/().,،:؛]+/).filter(function (t) { return t.length > 1; });
    if (nameTokens.length < 2) return null;
    var best = null, bestScore = 0;
    PRODUCTS.forEach(function (p) {
      var hay = p._tokens || normAr([p.name, p.spec, p.brand || ""].join(" ")).split(/[\s\-–—\/().,،:؛]+/).filter(Boolean);
      var hit = 0;
      nameTokens.forEach(function (t) {
        if (hay.some(function (h) { return h.indexOf(t) === 0 || t.indexOf(h) === 0; })) hit++;
      });
      var score = hit / nameTokens.length;
      if (score > bestScore) { bestScore = score; best = p; }
    });
    return (bestScore >= 0.6 && best) ? best : null;
  }

  /* Full catalog card — same markup/classes as the grid cards in render(). */
  function catalogCardHtml(p) {
    var low = lowestFresh(p);
    var catLabel = (CATS.find(function (c) { return c.id === p.cat; }) || { label: "" }).label;
    var imgHtml = p.image ? '<a href="products/' + esc(p.id) + '.html"><img class="card-img" src="' + esc(p.image) + '" alt="" loading="lazy" /></a>' : "";
    var freshRows = p.prices.filter(function (x) { return !x.stale && x.inStock !== false; });
    var trackedRows = freshRows.filter(function (x) { return !x.infoOnly; }).sort(function (a, b) { return a.price - b.price; });
    var infoRows = freshRows.filter(function (x) { return x.infoOnly; }).sort(function (a, b) { return a.price - b.price; });
    var lowRow = trackedRows.length ? trackedRows[0] : null;
    var lowTxt = isFinite(low) ? fmt(low) : "—";
    var buyBtn = (lowRow && lowRow.buy) ? '<a class="buy-btn big" href="' + esc(lowRow.buy) + '" target="_blank" rel="noopener nofollow sponsored">اشتري</a>' : "";
    var badge = p.verdict === "buy"
      ? '<span class="verdict-badge buy">✓ اشتري دلوقتي</span>'
      : '<span class="verdict-badge wait">استنى</span>';
    var cmpRows = trackedRows.map(function (r, i) {
      var storeHtml = r.buy
        ? '<a href="' + esc(r.buy) + '" target="_blank" rel="noopener nofollow sponsored">' + esc(r.store) + '</a>'
        : esc(r.store);
      var lowBadge = i === 0 ? '<span class="badge-lowest">أقل سعر</span>' : "";
      return '<div class="price-row"><span class="store">' + storeHtml + lowBadge + '</span><span class="val">' + fmt(r.price) + ' <small>جنيه</small></span></div>';
    }).join("") + infoRows.map(function (r) {
      return '<div class="price-row"><span class="store">' + esc(r.store) + ' <span class="tag-info">للعلم فقط</span></span><span class="val">' + fmt(r.price) + ' <small>جنيه</small></span></div>';
    }).join("");
    var saveLine = trackedRows.length > 1
      ? '<div class="save-line">وفّر ' + fmt(trackedRows[trackedRows.length - 1].price - trackedRows[0].price) + ' جنيه عن أغلى سعر (' + esc(trackedRows[trackedRows.length - 1].store) + ')</div>'
      : "";
    return '<article class="card">' + imgHtml +
      '<div class="card-top"><span class="cat">' + esc(catLabel) + '</span></div>' +
      '<h2><a class="card-name" href="products/' + esc(p.id) + '.html">' + esc(p.name) + '</a></h2>' +
      '<div class="price-line"><b>' + lowTxt + ' <small>جنيه</small></b><span class="store">' + (lowRow ? esc(lowRow.store) : "") + '</span></div>' +
      '<div class="prices">' + cmpRows + '</div>' + saveLine +
      '<div class="card-actions">' + buyBtn + badge + '</div></article>';
  }

  /* The pasted product itself (no catalog match): its own price + image.
     Noon -> affiliate-tagged buy button. Jumia/Amazon -> price display-only
     ("للعلم فقط"), never a buy link. */
  function pastedCardHtml(d) {
    var storeLabel = d.store === "noon" ? "نون" : d.store === "jumia" ? "جوميا" : "أمازون";
    var img = d.image ? '<img class="card-img" src="' + esc(d.image) + '" alt="" loading="lazy" />' : "";
    var priceLine = d.price
      ? '<div class="price-line"><b>' + fmt(d.price) + ' <small>جنيه</small></b><span class="store">' + storeLabel + '</span></div>'
      : '<div class="price-line"><b>—</b><span class="store">السعر مش ظاهر من الرابط</span></div>';
    var actions = "";
    if (d.store === "noon" && d.price) {
      actions = '<div class="card-actions"><a class="buy-btn big" href="' + esc(noonBuyUrl(d.url)) + '" target="_blank" rel="noopener nofollow sponsored">اشتري</a></div>';
    } else if (d.price) {
      actions = '<div class="prices"><div class="price-row"><span class="store">' + storeLabel + ' <span class="tag-info">للعلم فقط</span></span><span class="val">' + fmt(d.price) + ' <small>جنيه</small></span></div></div>';
    }
    return '<article class="card">' + img +
      '<div class="card-top"><span class="cat">' + storeLabel + ' • من الرابط</span></div>' +
      '<h2>' + esc(d.name) + '</h2>' + priceLine + actions + '</article>';
  }

  /* One buyable live-Noon card (same markup as the live-search cards). */
  function altCardHtml(x) {
    var img = x.image ? '<img class="card-img" src="' + esc(x.image) + '" alt="" loading="lazy" />' : "";
    var match = catalogMatchFor(x.buyUrl);
    var cmp = match ? cmpRowsHtml(match) : "";
    var cmpBlock = cmp ? '<div class="prices">' + cmp + '</div>' : "";
    return '<article class="card">' + img +
      '<div class="card-top"><span class="cat">نون • مباشر</span></div>' +
      '<h2>' + esc(x.name) + '</h2>' +
      '<div class="price-line"><b>' + fmt(x.price) + ' <small>جنيه</small></b><span class="store">نون</span></div>' +
      cmpBlock +
      '<div class="card-actions"><a class="buy-btn big" href="' + esc(x.buyUrl) + '" target="_blank" rel="noopener nofollow sponsored">اشتري</a></div></article>';
  }

  /* Live Noon alternatives for the pasted name (same code excluded — the
     pasted product itself is already shown above). */
  function loadNoonAlternatives(d, gridEl, titleEl) {
    var q = String(d.name || "").split(/\s+/).slice(0, 6).join(" ");
    if (!q) return;
    var ctrl = new AbortController();
    var timer = setTimeout(function () { ctrl.abort(); }, 5000);
    fetch(WORKER_URL + "/search?q=" + encodeURIComponent(q), { signal: ctrl.signal })
      .then(function (r) { if (!r.ok) throw new Error("worker " + r.status); return r.json(); })
      .then(function (data) {
        var res = (data.results || []).filter(function (x) {
          return x.store === "noon" && x.buyUrl && noonCode(x.buyUrl) !== d.code;
        });
        res.sort(function (a, b) { return a.price - b.price; });
        res = res.slice(0, 3);
        if (!res.length) return;
        titleEl.textContent = d.price ? "بدائل على نون — ممكن تكون أرخص" : "لقيناه على نون";
        titleEl.hidden = false;
        res.forEach(function (x) {
          var wrap = document.createElement("div");
          wrap.innerHTML = altCardHtml(x);
          gridEl.appendChild(wrap.firstChild || wrap);
        });
      })
      .catch(function () { /* live alternatives are a bonus — silence on failure */ })
      .finally(function () { clearTimeout(timer); });
  }

  function showError(msg) {
    out.innerHTML = '<div class="linksearch-err">' + esc(msg) + '</div>';
  }

  function renderResolved(d) {
    var match = matchCatalog(d);
    if (match) {
      var storeLabel = d.store === "noon" ? "نون" : d.store === "jumia" ? "جوميا" : "أمازون";
      var note = '<p class="linksearch-note">المنتج اللي في الرابط: ' + esc(d.name) +
        (d.price ? ' — ' + fmt(d.price) + ' جنيه على ' + storeLabel : '') +
        ' — ودي مقارنته الكاملة عندنا:</p>';
      out.innerHTML = note + '<div class="grid">' + catalogCardHtml(match) + '</div>';
      out.scrollIntoView({ behavior: "smooth", block: "nearest" });
      return;
    }
    /* The Worker already found the buyable Noon alternative (e.g. a Jumia
       paste whose page we cannot read): show it directly, no extra search. */
    if (d.noonMatch) {
      out.innerHTML = '<div class="grid">' + pastedCardHtml(d) + '</div>' +
        '<h2 class="live-title">بديل على نون — اشتري من هنا</h2>' +
        '<div class="grid">' + altCardHtml(d.noonMatch) + '</div>';
      out.scrollIntoView({ behavior: "smooth", block: "nearest" });
      return;
    }
    out.innerHTML = '<div class="grid" id="linksearch-pasted-grid">' + pastedCardHtml(d) + '</div>' +
      '<h2 class="live-title" id="linksearch-alt-title" hidden></h2>' +
      '<div class="grid" id="linksearch-alt-grid"></div>';
    loadNoonAlternatives(d,
      document.getElementById("linksearch-alt-grid"),
      document.getElementById("linksearch-alt-title"));
    out.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }

  function resolve() {
    var raw = input.value.trim();
    if (!raw) { showError("الزق رابط المنتج الأول"); return; }
    var mySeq = ++seq;
    btn.disabled = true;
    btn.textContent = "… جاري تحليل الرابط";
    out.innerHTML = '<div class="linksearch-note">… بنحلّل الرابط وندور على أرخص سعر</div>';
    var ctrl = new AbortController();
    var timer = setTimeout(function () { ctrl.abort(); }, 9000);
    fetch(WORKER_URL + "/resolve-link?url=" + encodeURIComponent(raw), { signal: ctrl.signal })
      .then(function (r) { if (!r.ok) throw new Error("worker " + r.status); return r.json(); })
      .then(function (data) {
        if (mySeq !== seq) return;
        if (!data || !data.ok) {
          var err = data && data.error;
          showError(err === "fetch_failed" ? ERR_FETCH : ERR_NOT_PRODUCT);
          return;
        }
        renderResolved(data);
      })
      .catch(function () {
        if (mySeq !== seq) return;
        showError(ERR_FETCH);
      })
      .finally(function () {
        clearTimeout(timer);
        btn.disabled = false;
        btn.textContent = "اعرف أرخص سعر";
      });
  }

  btn.addEventListener("click", resolve);
  input.addEventListener("keydown", function (e) { if (e.key === "Enter") { e.preventDefault(); resolve(); } });
})();
