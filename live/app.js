/* Live search over the three Admitad fashion feeds.
 *
 * The catalogue on the site is hand-picked, one page per product. This page
 * searches the stores' whole published catalogue instead: the feeds are turned
 * into a small index by build_live_index.py (meta.json + tok.json + one file
 * per shelf). A query first works out which shelf files can hold a match from
 * tok.json, then downloads only those, so a phone never pulls the catalogue.
 *
 * Three things this file must never do: show a card without a price, show a
 * card whose image does not load, or present a converted price as the store's
 * own Egyptian price. Rows without an image or a price never entered the index;
 * the rest say plainly that the figure is converted.
 */
(function () {
  'use strict';

  var BASE = '/live/idx/';
  var state = { meta: null, alias: null, toks: null, compare: [], compareCats: [], catView: null, shards: {}, version: '1', seq: 0, lastQuery: '' };

  /* ---------- text ---------- */
  /* Same folding the catalogue search uses: أ إ آ ٱ → ا، ة → ه، ى → ي، Arabic
     digits → Latin, diacritics and tatweel dropped. */
  function normAr(s) {
    return String(s || '').toLowerCase()
      .replace(/[أإآٱ]/g, 'ا').replace(/ة/g, 'ه').replace(/ى/g, 'ي')
      .replace(/[٠-٩]/g, function (d) { return '٠١٢٣٤٥٦٧٨٩'.indexOf(d); })
      .replace(/[\u064B-\u0655\u0640]/g, '')
      .replace(/\s+/g, ' ').trim();
  }
  function esc(s) {
    return String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
  }
  function fmtEgp(n) {
    var v = Math.round(n);
    return v.toLocaleString('en-US');
  }

  /* ---------- fetch ---------- */
  function jget(url) {
    return fetch(url, { credentials: 'same-origin' }).then(function (r) {
      if (!r.ok) throw new Error(url + ' ' + r.status);
      return r.json();
    });
  }

  /* ---------- bit masks over shards ---------- */
  function b64ToBytes(s) {
    s = String(s).replace(/-/g, '+').replace(/_/g, '/');
    while (s.length % 4) s += '=';
    var bin = atob(s), out = new Uint8Array(bin.length);
    for (var i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
    return out;
  }
  function orMask(a, b) {
    if (!a) return b;
    if (!b) return a;
    var out = new Uint8Array(Math.max(a.length, b.length));
    for (var i = 0; i < out.length; i++) out[i] = (a[i] || 0) | (b[i] || 0);
    return out;
  }
  function andMask(a, b) {
    var out = new Uint8Array(Math.min(a.length, b.length));
    for (var i = 0; i < out.length; i++) out[i] = a[i] & b[i];
    return out;
  }
  /* The masks are written big-endian (first byte = highest bits), so shard 0
     is the low bit of the LAST byte. Reading them the other way round picked
     shards that do not exist. */
  function maskBits(m) {
    var out = [];
    for (var i = 0; i < m.length; i++) {
      var byte = m[m.length - 1 - i];
      if (!byte) continue;
      for (var b = 0; b < 8; b++) if (byte & (1 << b)) out.push(i * 8 + b);
    }
    return out;
  }
  function maskFor(key) {
    var raw = state.toks[key];
    return raw ? b64ToBytes(raw) : null;
  }
  function maskForPrefix(word) {
    var out = null, keys = Object.keys(state.toks);
    for (var i = 0; i < keys.length; i++) {
      var k = keys[i];
      if (k.indexOf(':') >= 0) continue;
      if (k.indexOf(word) === 0) out = orMask(out, b64ToBytes(state.toks[k]));
    }
    return out;
  }

  /* ---------- alias map ---------- */
  function buildAlias(raw) {
    var ar = {}, colours = {}, phrases = [];
    (raw.groups || []).forEach(function (g) {
      (g.ar || []).forEach(function (form) {
        var f = normAr(form);
        if (!f) return;
        // One Arabic word can belong to two groups - «سواريه» is a dress and
        // an occasion - and the shopper means both.
        if (!ar[f]) ar[f] = [];
        if (ar[f].indexOf(g) < 0) ar[f].push(g);
        if (f.indexOf(' ') > 0) phrases.push(f);
      });
    });
    Object.keys(raw.colours || {}).forEach(function (c) {
      colours[normAr(c)] = raw.colours[c];
    });
    phrases.sort(function (a, b) { return b.length - a.length; });
    return { groups: raw.groups || [], ar: ar, colours: colours, phrases: phrases };
  }

  /* A query becomes a list of concepts; a product has to satisfy every one.
     "فستان أسود طويل" is dress AND black AND long - not dress OR black. */
  function conceptsOf(query) {
    var q = normAr(query);
    var out = [];
    var a = state.alias;
    // Multi-word Arabic terms first ("كم طويل", "مقاس كبير", "اوف شولدر").
    a.phrases.forEach(function (ph) {
      if (q.indexOf(ph) < 0) return;
      (a.ar[ph] || []).forEach(function (g) { out.push({ group: g, label: ph }); });
      q = q.split(ph).join(' ');
    });
    q.split(/[^a-z0-9\u0600-\u06FF]+/).filter(Boolean).forEach(function (w) {
      var gs = a.ar[w];
      if (gs && gs.length) { gs.forEach(function (g) { out.push({ group: g, label: w }); }); return; }
      var c = a.colours[w];
      if (c) { out.push({ colour: c.map(function (x) { return x.toLowerCase(); }), label: w }); return; }
      if (/^[a-z0-9]+$/.test(w)) { out.push({ token: w, label: w }); return; }
      // An Arabic word with no mapping: keep it as a literal token so it can
      // still match a name that happens to carry it, instead of being ignored.
      out.push({ token: w, label: w });
    });
    return out;
  }

  function conceptMask(c) {
    if (c.group) {
      var m = null;
      (c.group.en || []).forEach(function (en) {
        en = String(en).toLowerCase();
        m = orMask(m, maskFor(en));
        if (!m) m = maskForPrefix(en);
      });
      if (c.group.cat) m = orMask(m, maskFor('g:' + c.group.cat));
      return m;
    }
    if (c.colour) {
      var cm = null;
      c.colour.forEach(function (en) { cm = orMask(cm, maskFor('c:' + en)); });
      return cm;
    }
    if (c.token) {
      var t = maskFor(c.token);
      return t || maskForPrefix(c.token);
    }
    return null;
  }

  /* ---------- product matching ---------- */
  function productView(p, storeLabel, catLabel, storeBase) {
    var name = p[1];
    var toks = name.toLowerCase().replace(/t[-\s]?shirts?\b/g, 'tshirt').match(/[a-z0-9]+/g) || [];
    var img = p[3];
    if (img.indexOf('http') !== 0) img = state.meta.img_prefix + img;
    return {
      id: p[0], name: name, usd: p[2] / 100, img: img,
      // The feed carries the campaign's own link with the product URL inside
      // its ulp parameter; rebuilding it from the base is the same link, not
      // a made-up one, and it keeps the index small.
      url: storeBase + encodeURIComponent(p[4]),
      store: storeLabel, cat: catLabel, colours: (p[6] || '').toLowerCase().split('|').filter(Boolean),
      // Same item, other stores: each keeps its own price and its own link.
      offers: (p[7] || []).map(function (o) {
        return { store: state.meta.stores[o[0]].label, usd: o[1] / 100, url: state.meta.stores[o[0]].base + encodeURIComponent(o[2]) };
      }),
      toks: toks
    };
  }
  function nameHit(p, word) {
    var exact = 0, prefix = 0;
    for (var i = 0; i < p.toks.length; i++) {
      var t = p.toks[i];
      if (t === word) { exact = 1; break; }
      if (word.length > 2 && t.indexOf(word) === 0) prefix = 1;
    }
    return exact ? 4 : (prefix ? 2 : 0);
  }
  /* How well one product answers one concept. 0 means it does not. The shelf
     and the name add up, so a real dress (shelf + name) beats a "belt for
     sweater dress" (name only) and beats a misfiled row in the dresses shelf. */
  function conceptHit(p, c, catId) {
    var hit = 0;
    if (c.group) {
      // The shelf and the name add up: a real t-shirt (shelf + name) beats a
      // shapewear row the feed filed under t-shirts, and a "belt for sweater
      // dress" (name only) stays below a real dress.
      if (c.group.cat && c.group.cat === catId) hit = 6;
      // The name counts once, not once per synonym: "Sundress ... Maxi Dress"
      // is not twice the dress that "Knit Dress" is.
      var ens = c.group.en || [], nameBest = 0;
      for (var j = 0; j < ens.length; j++) {
        var h = nameHit(p, String(ens[j]).toLowerCase());
        if (h > nameBest) nameBest = h;
      }
      return hit + nameBest;
    }
    if (c.colour) {
      // A colour is a preference, not a filter: most feed rows say "As
      // Picture" instead of naming the colour, so requiring it empties the
      // page. Colour matches are pushed to the top instead.
      for (var k = 0; k < c.colour.length; k++) {
        var en = c.colour[k];
        if (p.colours.some(function (col) { return col.indexOf(en) >= 0; })) return 5;
        if (nameHit(p, en)) hit = 2;
      }
      return hit;
    }
    if (c.token) return nameHit(p, c.token);
    return 0;
  }

  /* The first thing the shopper named has to match; the rest sharpen the
     order instead of emptying the page. "تيشيرت رجالي" still shows t-shirts
     (the feeds carry women's fashion), with any men's cut first. */
  function primaryIndex(concepts) {
    for (var i = 0; i < concepts.length; i++) if (concepts[i].group && concepts[i].group.cat) return i;
    return 0;
  }

  function scoreProduct(p, concepts, catId, primary) {
    var score = 0;
    for (var i = 0; i < concepts.length; i++) {
      var hit = conceptHit(p, concepts[i], catId);
      if (!hit) {
        if (i === primary) return 0;
        continue;
      }
      score += hit;
    }
    return score;
  }

  /* ---------- shard loading ---------- */
  function loadShard(file) {
    if (state.shards[file]) return Promise.resolve(state.shards[file]);
    return jget(BASE + 'c/' + file + '.json?v=' + state.version).then(function (rows) {
      state.shards[file] = rows;
      return rows;
    });
  }

  /* ---------- rendering ---------- */
  function cardHtml(p, fx) {
    var egp = p.usd * fx;
    /* Noon is reference-only (see trackedBuyUrl): never a link or button. */
    var link = isNoonOffer(p.store, p.url) ? '' : esc(p.url);
    var more = '';
    if (p.offers && p.offers.length > 1) {
      more = '<ul class="offers small">' + p.offers.map(function (o, i) {
        return '<li' + (i === 0 ? ' class="best"' : '') + '><span class="ostore">' + esc(o.store) + '</span>' +
          '<b>' + fmtEgp(o.usd * fx) + ' جنيه</b>' + (i === 0 ? '<em>أرخص</em>' : '') + '</li>';
      }).join('') + '</ul>';
    }
    var imgTag = '<img src="' + esc(p.img) + '" alt="' + esc(p.name) + '" width="450" height="600" loading="lazy" decoding="async">';
    return '<article class="card">' +
      (link
        ? '<a class="card-img" href="' + link + '" target="_blank" rel="sponsored nofollow noopener">' + imgTag + '</a>'
        : '<span class="card-img">' + imgTag + '</span>') +
      '<div class="card-body">' +
      '<h3>' + esc(p.name) + '</h3>' +
      '<div class="store-line"><span class="store-chip">' + esc(p.store) + '</span>' +
      (p.cat ? '<span class="cat-chip">' + esc(p.cat) + '</span>' : '') + '</div>' +
      '<div class="price-line"><b>' + fmtEgp(egp) + '</b><span>جنيه</span></div>' +
      more +
      '<div class="conv">محوّل من ' + p.usd.toFixed(2) + '$ · الدولار = ' + fx.toFixed(2) + ' جنيه</div>' +
      (link ? '<a class="buy" href="' + link + '" target="_blank" rel="sponsored nofollow noopener">اشتري من ' + esc(p.store) + '</a>' : '') +
      '</div></article>';
  }

  function render(list, fx, note) {
    var box = document.getElementById('results');
    var empty = document.getElementById('empty');
    var status = document.getElementById('status');
    if (!list.length) {
      var cmpOnly = compareMatches(state.lastQuery);
      if (cmpOnly.length) {
        empty.hidden = true;
        shipNote([]);
        status.innerHTML = '<b>' + cmpOnly.length + '</b> مقارنة بين محلات';
        box.innerHTML = '<div class="ghead">نفس المنتج في أكتر من محل — الأرخص الأول</div>' + cmpOnly.map(compareCard).join('');
        nudgeImages();
        return;
      }
      box.innerHTML = '';
      status.textContent = '';
      empty.hidden = false;
      shipNote([]);
      empty.innerHTML = '<div class="empty"><p><b>مفيش نتائج للبحث ده.</b></p>' +
        '<p>جرّب كلمة أوسع (فستان، هودي، بنطلون) أو اختار قسم من فوق.</p>' +
        '<div class="sugg">' + ['فستان', 'هودي', 'بنطلون جينز', 'كوتشي', 'شنطة', 'بلوزة']
          .map(function (s) { return '<button type="button" data-q="' + s + '">' + s + '</button>'; }).join('') +
        '</div></div>';
      return;
    }
    empty.hidden = true;
    shipNote(list);
    var cmp = compareMatches(state.lastQuery);
    var head = cmp.length
      ? '<div class="ghead">نفس المنتج في أكتر من محل — الأرخص الأول</div>' + cmp.map(compareCard).join('')
      : '';
    var feedCount = list.length;
    status.innerHTML = (cmp.length ? '<b>' + cmp.length + '</b> مقارنة بين محلات' + (feedCount ? ' و' : '') : '') +
      (feedCount ? '<b>' + feedCount + '</b> نتيجة' + (note ? ' — ' + esc(note) : '') : '');
    box.innerHTML = head + list.map(function (p) { return cardHtml(p, fx); }).join('');
    nudgeImages();
    // A card whose image fails to load is removed rather than shown broken.
    Array.prototype.forEach.call(box.querySelectorAll('img'), function (img) {
      img.addEventListener('error', function () {
        var card = img.closest('.card');
        if (card) card.remove();
      });
    });
  }

  /* The shipping and conversion facts belong to the stores we measured them
     in: the three dollar-priced fashion feeds. A phone from Jumia or Noon must
     never sit under a banner saying "about $30 shipping, 25-35 days", so the
     banner appears only when the results actually come from those stores. */
  function shipNote(list) {
    var el = document.getElementById('shipNote');
    if (!el) return;
    var measured = {};
    (state.meta.stores || []).forEach(function (s) { measured[s.label] = 1; });
    el.hidden = !list.some(function (p) { return measured[p.store]; });
  }

  function setUrl(q) {
    try {
      var u = new URL(location.href);
      if (q) u.searchParams.set('q', q); else u.searchParams.delete('q');
      history.replaceState(null, '', u.toString());
    } catch (e) { /* history is a nicety, never a failure */ }
  }

  /* ---------- the search ---------- */
  /* Which shelves could hold the answer. Hard concepts (a garment type, a
     word) narrow the shelves; a colour only reorders what comes back, because
     the feeds mostly say "As Picture" instead of naming the colour, and
     requiring it would empty the page. A word that the index does not carry at
     all is dropped instead of killing the search - that is what made
     "تيشيرت رجالي" return nothing. */
  function planSearch(concepts) {
    var hard = [], soft = [], cats = [];
    concepts.forEach(function (c) {
      var m = conceptMask(c);
      if (c.group && c.group.cat) cats.push(c.group.cat);
      if (c.colour) { if (m) soft.push({ c: c, m: m }); return; }
      if (!m) return;                    // the index has never seen this word
      hard.push({ c: c, m: m });
    });
    if (!hard.length && soft.length) { hard = soft; soft = []; }
    return { hard: hard, soft: soft, cats: cats };
  }

  /* ---------- the catalogue's own comparisons ----------
     A feed row can only group with an identical name in another feed. The
     catalogue already holds the same product at Jumia, Noon and others with a
     tracked link each, so a phone query gets a real comparison row: one
     product, every store's price, cheapest first.

     Identity is strict on purpose. Every word the shopper typed has to appear
     in the product's name, a number has to appear as its own token (so "9"
     never matches "19"), and a product that IS an accessory is skipped unless
     the shopper asked for one - searching a phone must not answer with a
     phone case. If identity is not certain, nothing is grouped. */
  var ACCESSORY_WORDS = ['كفر','جراب','غطاء','حمايه','حمايه','سكرين','فيلم','كابل','محول','ادابتر',
    'حامل','ستاند','لاصق','حافظه','قلم','شاحن','case','cover','protector','tempered','glass',
    'film','cable','charger','holder','stand','strap','pouch','skin','bumper','adapter'];
  /* The catalogue names are Arabic and the shopper may type either. */
  var BRAND_MAP = {
    xiaomi: ['شاومي','شياومي'], redmi: ['ريدمي'], poco: ['بوكو'], samsung: ['سامسونج'],
    galaxy: ['جالاكسي'], note: ['نوت'], iphone: ['ايفون'], apple: ['ابل'], realme: ['ريلمي'],
    oppo: ['اوبو'], infinix: ['انفينكس'], honor: ['هونر'], nokia: ['نوكيا'], huawei: ['هواوي'],
    tecno: ['تكنو'], itel: ['ايتل'], toshiba: ['توشيبا'], fresh: ['فريش'], haier: ['هاير'],
    lg: ['ال جي'], lenovo: ['لينوفو'], hp: ['اتش بي'], dell: ['ديل'], asus: ['اسوس'],
    acer: ['ايسر'], toshiba2: ['توشيبا'], airpods: ['ايربودز'], anker: ['انكر'],
    jbl: ['جيه بي ال'], playstation: ['بلايستيشن'], ps5: ['بلايستيشن'], canon: ['كانون']
  };
  function compareTokens(s) {
    return normAr(s).split(/[^a-z0-9\u0600-\u06FF]+/).filter(Boolean);
  }
  function isAccessory(name) {
    var n = normAr(name);
    return ACCESSORY_WORDS.some(function (w) { return n.indexOf(normAr(w)) >= 0; });
  }
  function matchCompare(item, words, wantsAccessory) {
    if (!item || !item.offers || item.offers.length < 2) return false;
    if (!wantsAccessory && isAccessory(item.name)) return false;
    var name = normAr(item.name);
    var toks = compareTokens(item.name);
    for (var i = 0; i < words.length; i++) {
      var w = words[i];
      if (!w) continue;
      if (/^[0-9]+$/.test(w)) {
        if (toks.indexOf(w) < 0) return false;
        continue;
      }
      if (name.indexOf(w) >= 0) continue;
      var alt = BRAND_MAP[w];
      if (alt && alt.some(function (x) { return name.indexOf(normAr(x)) >= 0; })) continue;
      // The other way round: an Arabic word for a brand the name spells in Latin.
      var latin = Object.keys(BRAND_MAP).filter(function (k) {
        return BRAND_MAP[k].some(function (x) { return normAr(x) === w; });
      })[0];
      if (latin && name.indexOf(latin) >= 0) continue;
      return false;
    }
    return true;
  }
  function compareMatches(query) {
    var words = normAr(query).split(/[^a-z0-9\u0600-\u06FF]+/).filter(function (w) { return w.length > 0; });
    if (!words.length) return [];
    var wantsAccessory = words.some(function (w) { return ACCESSORY_WORDS.indexOf(w) >= 0; });
    var out = [];
    for (var i = 0; i < state.compare.length; i++) {
      var it = state.compare[i];
      if (matchCompare(it, words, wantsAccessory)) out.push(it);
    }
    out.sort(function (a, b) { return a.offers[0][1] - b.offers[0][1]; });
    return out.slice(0, 12);
  }
  /* A catalogue image can be a 1.2 MB 800px JPEG. The card shows it at
     120px, so ask the CDN for 240px: the same picture for a twentieth of the
     bytes, which is what matters on an Egyptian mobile connection. */
  function smallImage(url) {
    if (!url) return '';
    if (url.indexOf('f.nooncdn.com') >= 0) return url.replace(/([?&])width=\d+/, '$1width=240');
    if (url.indexOf('?') < 0) return url + '?width=240';
    return url;
  }

  /* Chrome sometimes leaves a lazily-loaded image unloaded when the cards were
     inserted after the page had already been scrolled - the box stays empty.
     A visible image that has not started after a moment is told to load. */
  function nudgeImages() {
    setTimeout(function () {
      Array.prototype.forEach.call(document.querySelectorAll('#results img'), function (img) {
        if (img.complete && img.naturalWidth > 0) return;
        var r = img.getBoundingClientRect();
        if (r.bottom < -200 || r.top > (window.innerHeight + 400)) return;
        var src = img.getAttribute('src');
        img.removeAttribute('loading');
        img.src = src;
      });
    }, 900);
  }

  /* OWNER RULE 2026-12-21: a store that pays us nothing on Egyptian orders
     must never take a click. Noon's affiliate programme covers the UAE and
     Saudi Arabia only, so a noon price here is reference text only - no buy
     button, no image link, no clickable store name - even when noon is the
     cheapest row and the data still carries its buyUrl. The buy action goes
     to the first TRACKED offer instead (Jumia jmia.io / JForce, Amazon with
     our tag, the Admitad campaign domains); with no tracked offer the card
     shows prices only and nothing on it is a store link. */
  function isNoonOffer(store, url) {
    return store === 'نون' || /noon\.com/i.test(String(url || ''));
  }
  function trackedBuyUrl(store, url) {
    var u = String(url || '');
    if (!u || isNoonOffer(store, u)) return '';
    if (/^https?:\/\/jmia\.io\//i.test(u)) return u;
    if (/^https?:\/\/jforce\.jumia\.com\.eg\/s\//i.test(u)) return u;
    if (/amazon\./i.test(u) && /[?&]tag=ishtryemta-21\b/.test(u)) return u;
    if (/^https?:\/\/(qwpeg\.com|codeaven\.com|rzekl\.com)\//i.test(u)) return u;
    return '';
  }

  function compareCard(it) {
    var buy = null;
    for (var i = 0; i < it.offers.length; i++) {
      var tracked = trackedBuyUrl(it.offers[i][0], it.offers[i][2]);
      if (tracked) { buy = [it.offers[i][0], tracked]; break; }
    }
    var rows = it.offers.map(function (o, i) {
      return '<li' + (i === 0 ? ' class="best"' : '') + '><span class="ostore">' + esc(o[0]) + '</span>' +
        '<b>' + fmtEgp(o[1]) + ' جنيه</b>' + (i === 0 ? '<em>أرخص سعر</em>' : '') + '</li>';
    }).join('');
    var img = it.img ? '<img src="' + esc(smallImage(it.img)) + '" alt="' + esc(it.name) + '" width="200" height="200" loading="lazy" decoding="async">' : '';
    var imgHtml = buy
      ? '<a class="gimg" href="' + esc(buy[1]) + '" target="_blank" rel="sponsored nofollow noopener">' + img + '</a>'
      : '<span class="gimg">' + img + '</span>';
    var buyHtml = buy
      ? '<a class="buy" href="' + esc(buy[1]) + '" target="_blank" rel="sponsored nofollow noopener">اشتري من ' + esc(buy[0]) + '</a>'
      : '';
    return '<article class="card gcard">' +
      '<div class="gwrap">' +
      imgHtml +
      '<div class="gbody">' +
      '<span class="gflag">مقارنة بين ' + it.offers.length + ' محلات</span>' +
      '<h3>' + esc(it.name) + '</h3>' +
      '<ul class="offers">' + rows + '</ul>' +
      buyHtml +
      '</div></div></article>';
  }

  /* Which shelf files to download. The shopper's first garment word decides,
     because that is the thing they asked for; the other words only reorder
     what comes back. Intersecting every word instead picked shelves that
     held the rarest word and nothing the shopper wanted - "تيشيرت رجالي"
     landed on three rows. */
  function pickShards(plan, limit) {
    var lead = null;
    for (var i = 0; i < plan.hard.length; i++) {
      if (plan.hard[i].c.group && plan.hard[i].c.group.cat) { lead = plan.hard[i]; break; }
    }
    if (!lead) lead = plan.hard[0];
    var bits = lead && lead.m ? maskBits(lead.m) : [];
    if (!bits.length && plan.hard.length > 1) {
      // The lead word is unknown to the index: fall back to the rarest word
      // that does have shelves.
      var best = null, bestN = 1e9;
      plan.hard.forEach(function (h) {
        var n = maskBits(h.m).length;
        if (n && n < bestN) { best = h.m; bestN = n; }
      });
      bits = best ? maskBits(best) : [];
    }
    var shards = state.meta.shards;
    var leadCat = lead && lead.c.group && lead.c.group.cat;
    bits.sort(function (x, y) {
      var cx = shards[x].cid === leadCat ? 1 : 0;
      var cy = shards[y].cid === leadCat ? 1 : 0;
      if (cx !== cy) return cy - cx;
      return shards[y].n - shards[x].n;
    });
    return bits.slice(0, limit || 4);
  }

  function search(query) {
    state.catView = null;
    var mySeq = ++state.seq;
    var fx = state.meta.fx;
    var status = document.getElementById('status');
    var empty = document.getElementById('empty');
    state.lastQuery = query;
    setUrl(query);

    if (!query || query.trim().length < 2) {
      document.getElementById('results').innerHTML = '';
      empty.hidden = true;
      shipNote([]);
      status.textContent = 'اكتب كلمة واحدة على الأقل، أو اختار قسم من فوق.';
      return;
    }
    status.textContent = 'بندوّر…';
    empty.hidden = true;

    var concepts = conceptsOf(query);
    if (!concepts.length) { render([], fx); return; }

    ensureToks().then(function () {
      if (mySeq !== state.seq) return;
      var plan = planSearch(concepts);
      var all = pickShards(plan, 4);
      if (!all.length) { render([], fx); return; }
      var scoring = plan.hard.map(function (h) { return h.c; })
        .concat(plan.soft.map(function (x) { return x.c; }));
      var primary = primaryIndex(scoring);

      // Load the best shelves first; if nothing in them matches, try the next
      // ones rather than telling the shopper there is nothing.
      function round(from) {
        var batch = all.slice(from, from + 4);
        if (!batch.length) return Promise.resolve(null);
        var files = batch.map(function (i) { return state.meta.shards[i]; }).filter(Boolean);
        return Promise.all(files.map(function (s) {
          return loadShard(s.file).then(function (rows) { return { s: s, rows: rows }; });
        })).then(function (groups) {
          if (mySeq !== state.seq) return null;
          var store = state.meta.stores;
          var rows = [];
          groups.forEach(function (g) {
            g.rows.forEach(function (raw) {
              rows.push({ p: productView(raw, store[raw[5]].label, g.s.label, store[raw[5]].base), cid: g.s.cid });
            });
          });
          // A word the index carries but no product here uses ("رجالي" for a
          // shelf of women's t-shirts) must not empty the page: drop the
          // concepts that answer nothing here and score on what is left.
          var live = scoring.filter(function (c) {
            if (c.colour) return true;
            for (var i = 0; i < rows.length; i++) if (conceptHit(rows[i].p, c, rows[i].cid)) return true;
            return false;
          });
          var primaryLive = Math.min(primary, live.length - 1);
          if (primaryLive < 0) primaryLive = 0;
          var found = [], colourSeen = false;
          rows.forEach(function (x) {
            var sc = scoreProduct(x.p, live, x.cid, primaryLive);
            if (!sc) return;
            x.p.score = sc;
            found.push(x.p);
            if (!colourSeen) {
              live.forEach(function (c) { if (c.colour && conceptHit(x.p, c, x.cid) === 5) colourSeen = true; });
            }
          });
          if (!found.length && from + 4 < all.length) return round(from + 4);
          found.sort(function (a, b) {
            if (b.score !== a.score) return b.score - a.score;
            return a.usd - b.usd;
          });
          var dropped = scoring.length - live.length;
          return { list: found, files: files, colourAsked: scoring.some(function (c) { return !!c.colour; }), colourSeen: colourSeen, dropped: dropped };
        });
      }

      return round(0).then(function (res) {
        if (mySeq !== state.seq) return;
        if (!res) { render([], fx); return; }
        var bits = [];
        bits.push(res.files.length > 1 ? 'من ' + res.files.length + ' أقسام' : res.files[0].label);
        if (res.colourAsked && !res.colourSeen) bits.push('مفيش لون متأكد مطابق — دي أقرب النتائج');
        if (res.dropped) bits.push('اتجاهل كلمة مفيش لها نتائج');
        var total = res.list.length;
        if (total > 120) bits.push('بنعرض أول 120 من ' + total);
        render(res.list.slice(0, 120), fx, bits.join(' — '));
      });
    }).catch(function (err) {
      if (mySeq !== state.seq) return;
      status.textContent = '';
      empty.hidden = false;
      empty.innerHTML = '<div class="empty"><p><b>مش قادر أجيب النتائج دلوقتي.</b></p>' +
        '<p>اتأكد من النت وجرّب تاني.</p></div>';
      if (window.console) console.error(err);
    });
  }

  function ensureToks() {
    if (state.toks) return Promise.resolve(state.toks);
    return jget(BASE + 'tok.json?v=' + state.version).then(function (t) { state.toks = t; return t; });
  }

  /* ---------- page boot ---------- */
  /* Quick chips come from what the page can actually answer: the catalogue's
     own categories (only those that really hold comparison rows) first, then
     the fashion shelves. A chip that leads nowhere would be worse than none. */
  function chipsHtml() {
    var out = [];
    (state.compareCats || []).slice(0, 12).forEach(function (c) {
      out.push('<button type="button" data-cat="' + esc(c.id) + '">' + esc(c.label) + '</button>');
    });
    var shelves = (state.meta.cats || []).filter(function (c) { return c.n >= 60; }).slice(0, 10);
    shelves.forEach(function (c) {
      out.push('<button type="button" data-q="' + esc(c.label) + '">' + esc(c.label) + '</button>');
    });
    return out.join('');
  }

  /* A catalogue chip is a category, not a search: it lists every comparison
     row in that category, cheapest first. */
  function showCategory(id, label) {
    var items = (state.compare || []).filter(function (it) { return it.cat === id; });
    items.sort(function (a, b) { return a.offers[0][1] - b.offers[0][1]; });
    state.catView = { id: id, label: label };
    state.lastQuery = '';
    setUrl('');
    document.getElementById('q').value = '';
    var box = document.getElementById('results');
    var empty = document.getElementById('empty');
    var status = document.getElementById('status');
    shipNote([]);
    if (!items.length) {
      box.innerHTML = '';
      status.textContent = '';
      empty.hidden = false;
      empty.innerHTML = '<div class="empty"><p><b>مفيش مقارنة في القسم ده دلوقتي.</b></p></div>';
      return;
    }
    empty.hidden = true;
    status.innerHTML = '<b>' + items.length + '</b> مقارنة بين محلات في ' + esc(label) + ' — الأرخص الأول';
    box.innerHTML = items.map(compareCard).join('');
    nudgeImages();
  }

  function boot() {
    Promise.all([
      jget(BASE + 'meta.json'),
      jget('/live/alias.json'),
      jget(BASE + 'compare.json').catch(function () { return { items: [] }; })
    ]).then(function (res) {
      state.meta = res[0];
      state.alias = buildAlias(res[1]);
      state.compare = (res[2] && res[2].items) || [];
      state.compareCats = (res[2] && res[2].cats) || [];
      state.version = String(state.meta.built || '1').replace(/[^0-9]/g, '').slice(0, 12) || '1';

      document.getElementById('fx').textContent = state.meta.fx.toFixed(2);
      var built = document.getElementById('built');
      if (built && state.meta.built) {
        try {
          built.textContent = new Date(state.meta.built).toLocaleDateString('ar-EG', { day: 'numeric', month: 'long' });
        } catch (e) { built.textContent = state.meta.built; }
      }
      var chips = document.getElementById('chips');
      chips.innerHTML = chipsHtml();
      chips.addEventListener('click', function (e) {
        var cb = e.target.closest('button[data-cat]');
        if (cb) { showCategory(cb.getAttribute('data-cat'), cb.textContent); return; }
        var b = e.target.closest('button[data-q]');
        if (!b) return;
        var input = document.getElementById('q');
        input.value = b.getAttribute('data-q');
        search(input.value);
      });

      var form = document.getElementById('searchForm');
      var input = document.getElementById('q');
      form.addEventListener('submit', function (e) { e.preventDefault(); search(input.value); });

      var timer = null;
      input.addEventListener('input', function () {
        clearTimeout(timer);
        timer = setTimeout(function () { search(input.value); }, 180);
      });
      document.getElementById('empty').addEventListener('click', function (e) {
        var b = e.target.closest('button[data-q]');
        if (!b) return;
        input.value = b.getAttribute('data-q');
        search(input.value);
      });

      var q = '';
      try { q = new URL(location.href).searchParams.get('q') || ''; } catch (e) { q = ''; }
      if (q) { input.value = q; search(q); }

      // The token map is tiny and every search needs it: fetch it while the
      // shopper is still typing the first word.
      setTimeout(ensureToks, 300);
    }).catch(function (err) {
      document.getElementById('status').textContent = 'مش قادر أحمّل بيانات البحث دلوقتي. جرّب تحديث الصفحة.';
      if (window.console) console.error(err);
    });
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot);
  else boot();
})();
