#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Programmatic long-tail pages for ishtryemta (2026-12-21).

Three page families, every one generated from products.json and
price_history.json - no hand-written prices, no invented numbers:

  price/<slug>.html     «أسعار <موديل> في مصر» - one page per model family
                        that exists in more than one variant, so the family
                        question («أي نسخة أرخص؟») has an answer.
  compare/<a>-vs-<b>.html  «<أ> ولا <ب>؟» - the two things a shopper actually
                        weighs, side by side, from the same data.
  cheapest/<cat>.html   «أرخص <تصنيف> في مصر» - a live ranking per category.
  brand/<brand>.html    «أسعار <ماركة> في مصر» - every model of one brand.
  drops.html            «أسعار نزلت النهارده» - refreshed on every build.

build.py calls plan() once before it renders pages (so the category and
product pages can link into the new tree) and render() once before the
sitemap is written (so the new URLs get listed). Everything here is
deterministic: the same data always produces the same bytes, so a rebuild
never rewrites a page Google already read.
"""
import html
import json
import os
import re

import build as B

HERE = os.path.dirname(os.path.abspath(__file__))

# Arabic -> Latin, only for URLs. Product names are Arabic; a slug has to be
# stable and readable, so each letter maps once and anything unmapped is
# dropped by slug(). Never used for display text.
AR2LAT = {
    "ا": "a", "أ": "a", "إ": "a", "آ": "a", "ب": "b", "ت": "t", "ث": "th",
    "ج": "g", "ح": "h", "خ": "kh", "د": "d", "ذ": "z", "ر": "r", "ز": "z",
    "س": "s", "ش": "sh", "ص": "s", "ض": "d", "ط": "t", "ظ": "z", "ع": "a",
    "غ": "gh", "ف": "f", "ق": "k", "ك": "k", "ل": "l", "م": "m", "ن": "n",
    "ه": "h", "و": "w", "ي": "y", "ى": "a", "ة": "a", "ء": "", "ئ": "e",
    "ؤ": "o", "لا": "la", "٠": "0", "١": "1", "٢": "2", "٣": "3", "٤": "4",
    "٥": "5", "٦": "6", "٧": "7", "٨": "8", "٩": "9",
}


def _tr(text):
    out = []
    for ch in text:
        out.append(AR2LAT.get(ch, ch))
    return "".join(out)


def slug(text):
    s = _tr(text).lower()
    s = re.sub(r"[^a-z0-9]+", "-", s)
    return s.strip("-") or "x"


def e(text):
    return html.escape(str(text), quote=True)


def when_ar(dt):
    if dt is None:
        return ""
    return f"{dt.day} {B.AR_MONTHS[f'{dt.month:02d}']} {dt.year}"


def iso_date(dt):
    return dt.date().isoformat() if dt else None


def money(v):
    return B.fmt_price(v) if v is not None else ""


def cat_seo(cid, cat_label):
    return B.CATEGORY_SEO.get(cid, cat_label.get(cid, cid))


def variant_label(p):
    """What separates this variant from its siblings: the words after the
    brand+model head, e.g. «(4G) — 8 جيجا رام + 256 جيجا — أسود»."""
    name = (p.get("name") or "").strip()
    head = B.short_name(p)
    rest = name.replace(head, "", 1).strip(" —-–")
    return rest or name


def family_series(items, history):
    """The model's own price line: for every date any variant was recorded on,
    the cheapest variant price that day. A family chart is the family's
    cheapest price, never one variant standing in for the model."""
    per_date = {}
    for q in items:
        for row in history.get(q["id"]) or []:
            d = row.get("date")
            v = row.get("lowest")
            if not isinstance(d, str) or not isinstance(v, (int, float)) or v <= 0:
                continue
            if d not in per_date or v < per_date[d]:
                per_date[d] = v
    return sorted(per_date.items())


def store_rows(items):
    """Cheapest price per store across the family, with the variant that has
    it. Only rows a visitor can see a price on (B.shown_rows)."""
    best = {}
    for q in items:
        for r in B.shown_rows(q):
            cur = best.get(r["store"])
            if cur is None or r["price"] < cur[0]:
                best[r["store"]] = (r["price"], q, r)
    return sorted(best.items(), key=lambda kv: kv[1][0])


def cheapest_store(items):
    rows = store_rows(items)
    if not rows:
        return None, None
    store, (price, q, _r) = rows[0]
    return B.STORE_LABELS.get(store, store), B.norm_price(price)


def latest_check(items):
    return max((c for c in (B.product_latest_check(q) for q in items) if c), default=None)


def plan(products, history, cat_label, updated):
    """Work out every page before a single one is rendered."""
    groups = {}
    for p in products:
        groups.setdefault(B.model_key(p), []).append(p)

    # ---- model families: only a model that exists in 2+ variants gets a page,
    # because that is the page that answers something the single product page
    # cannot: which variant is the cheaper buy.
    # One stable URL per model, built from the model's own product id (Latin
    # already) so a rebuild never moves a URL Google has read. The cheapest
    # variant can change; the id we name the family after does not.
    key_slug = {}
    used = set()
    for key in sorted(groups):
        sl = _base_slug(groups[key])
        base, n = sl, 2
        while sl in used:
            sl = f"{base}-{n}"
            n += 1
        used.add(sl)
        key_slug[key] = sl

    variants = {k: len(g) for k, g in groups.items()}

    families = []
    for key, g in groups.items():
        priced = [q for q in g if B.shown_lowest(q) is not None]
        if len(priced) < 2:
            continue
        g = sorted(priced, key=lambda q: (B.shown_lowest(q), q["id"]))
        brand = B.product_brand(g[0]["name"], g[0]["id"]) or ""
        sl = key_slug[key]
        lows = [B.shown_lowest(q) for q in g]
        families.append({
            "slug": sl,
            "key": key,
            "short": B.short_name(g[0]),
            "cat": g[0]["category"],
            "brand": brand,
            "items": g,
            "low": min(lows),
            "high": max(lows),
            "stores": [s for s, _v in store_rows(g)],
            "checked": latest_check(g),
            "series": family_series(g, history),
        })
    families.sort(key=lambda f: (f["cat"], f["low"]))
    fam_by_key = {f["key"]: f for f in families}
    fam_by_cat = {}
    for f in families:
        fam_by_cat.setdefault(f["cat"], []).append(f)

    # ---- brands: a brand page needs enough models to be a page, not a stub.
    brands = {}
    for key, g in groups.items():
        priced = [q for q in g if B.shown_lowest(q) is not None]
        if not priced:
            continue
        if is_accessory(priced[0]):
            continue
        brand = B.brand_of(priced[0]["name"])
        if not brand:
            continue
        brands.setdefault(brand, []).append({
            "key": key,
            "short": B.short_name(priced[0]),
            "cat": priced[0]["category"],
            "low": min(B.shown_lowest(q) for q in priced),
            "items": priced,
            "family": fam_by_key.get(key),
        })
    brands = {b: sorted(v, key=lambda m: m["low"]) for b, v in brands.items() if len(v) >= 5}
    brand_slugs = {}
    for b in brands:
        brand_slugs[b] = slug(b)

    # ---- cheapest pages: one per category with a real ranking in it.
    cats = []
    for cid, plist in fam_by_cat.items():
        priced = [q for q in groups_all(groups, cid)
                  if B.shown_lowest(q) is not None and not is_accessory(q)]
        # One row per model, not per variant: «أرخص موبايل» repeated three times
        # for three colours of the same phone is not a ranking.
        seen = set()
        models = []
        for q in sorted(priced, key=lambda q: (B.shown_lowest(q), q["id"])):
            k = B.model_key(q)
            if k in seen:
                continue
            seen.add(k)
            models.append(q)
        if len(models) < 8:
            continue
        cats.append({"cat": cid, "models": models})
    cats.sort(key=lambda c: -len(c["models"]))

    # ---- comparisons: each model picks the one rival a shopper would weigh,
    # a same-family model first (A17 vs A26), otherwise the nearest price in
    # the same category when both have already moved in price.
    pairs = {}
    for key, g in groups.items():
        priced = [q for q in g
                  if B.shown_lowest(q) is not None and not is_accessory(q)]
        if not priced:
            continue
        me = min(priced, key=lambda q: B.shown_lowest(q))
        my_low = B.shown_lowest(me)
        my_cat = me["category"]
        best = None
        best_rank = None
        for okey, og in groups.items():
            if okey == key:
                continue
            opriced = [q for q in og
                       if B.shown_lowest(q) is not None and not is_accessory(q)]
            if not opriced:
                continue
            other = min(opriced, key=lambda q: B.shown_lowest(q))
            if other["category"] != my_cat:
                continue
            other_low = B.shown_lowest(other)
            same_family = bool(_family_tokens(me) & _family_tokens(other))
            near = abs(other_low - my_low) <= 0.12 * min(other_low, my_low)
            if not (same_family or near):
                continue
            rank = (0 if same_family else 1, abs(other_low - my_low))
            if best_rank is None or rank < best_rank:
                best_rank = rank
                best = (key, okey, me, other)
        if not best:
            continue
        k1, k2, p1, p2 = best
        if k1 > k2:
            k1, k2, p1, p2 = k2, k1, p2, p1
        pairs[(k1, k2)] = (k1, k2, p1, p2)
    compares = []
    used_slugs = set()
    for (a, b), (ka, kb, pa, pb) in pairs.items():
        low_a, low_b = B.shown_lowest(pa), B.shown_lowest(pb)
        if low_a is None or low_b is None:
            continue
        # Two items a shopper cannot tell apart are not a comparison: the
        # catalogue holds several «فستان كاجوال» entries, and «X ولا X» is a
        # page nobody searches and Google reads as a duplicate title.
        if brief(B.short_name(pa), 30) == brief(B.short_name(pb), 30):
            continue
        sa = _short(key_slug.get(a) or _base_slug([pa]), 40)
        sb = _short(key_slug.get(b) or _base_slug([pb]), 40)
        if sa == sb:
            continue
        slug_pair = f"{sa}-vs-{sb}"
        n = 2
        while slug_pair in used_slugs:
            slug_pair = f"{sa}-vs-{sb}-{n}"
            n += 1
        used_slugs.add(slug_pair)
        compares.append({
            "slug": slug_pair,
            "a": pa, "b": pb, "key_a": a, "key_b": b,
            "cat": pa["category"],
            "low_a": low_a, "low_b": low_b,
            "fam_a": fam_by_key.get(a), "fam_b": fam_by_key.get(b),
        })
    compares.sort(key=lambda c: (c["cat"], c["slug"]))

    # ---- drops: everything whose current tracked low is below the first price
    # we ever recorded for it.
    drops = []
    for p in products:
        low = B.shown_lowest(p)
        if low is None:
            continue
        h = sorted((r for r in (history.get(p["id"]) or [])
                    if isinstance(r.get("date"), str)
                    and isinstance(r.get("lowest"), (int, float))), key=lambda r: r["date"])
        if len(h) < 2:
            continue
        base = h[0]["lowest"]
        if base <= 0 or low >= base:
            continue
        drops.append({"p": p, "base": base, "now": low,
                      "pct": round((base - low) / base * 100, 1),
                      "since": h[0]["date"]})
    # ---- «عروض <متجر> على <فئة>»: the phrase people type when they are
    # already shopping in one store. Only a store that actually carries enough
    # of a category gets a page; the numbers are that store's own prices.
    offers = []
    for sid in ("noon", "jumia", "aliexpress"):
        for cid in {q["category"] for q in products}:
            items = []
            for q in products:
                if q["category"] != cid or is_accessory(q):
                    continue
                rows = [r for r in B.shown_rows(q) if r["store"] == sid]
                if not rows:
                    continue
                r = min(rows, key=lambda x: x["price"])
                items.append((q, r))
            if len(items) < 8:
                continue
            items.sort(key=lambda t: t[1]["price"])
            offers.append({"store": sid, "cat": cid, "items": items,
                           "low": B.norm_price(items[0][1]["price"])})
    offers.sort(key=lambda o: (o["store"], -len(o["items"])))

    gift_by_pid = {}
    for g in GIFT_PAGES:
        for it in _gift_items(g, {"_products": products, "_history": history}):
            gift_by_pid.setdefault(it["p"]["id"], []).append(g)
    offer_by_key = {(o["store"], o["cat"]): o for o in offers}

    drops.sort(key=lambda d: -d["pct"])
    # One row per model: three colours of the same phone dropping together is
    # one line on a page called «أسعار نزلت», not three. The row keeps the
    # biggest drop among the variants and says how many it covers.
    best = {}
    for d in drops:
        k = B.model_key(d["p"])
        if k not in best:
            best[k] = d
    drops = list(best.values())

    return {"_history": history, "_products": products, "variants": variants,
            "gift_by_pid": gift_by_pid, "offer_by_key": offer_by_key,
            "offers": offers, "families": families, "fam_by_key": fam_by_key, "fam_by_cat": fam_by_cat,
            "brands": brands, "brand_slugs": brand_slugs,
            "cats": cats, "compares": compares, "drops": drops,
            "cat_label": cat_label, "updated": updated}


def _short(sl, n):
    if len(sl) <= n:
        return sl
    cut = sl[:n].rsplit("-", 1)[0]
    return cut or sl[:n]


def _base_slug(group):
    """A model's URL name: the brand in Latin plus the model's own product id,
    cut at a word boundary. Product ids are already Latin slugs and never
    change, so the URL is stable across rebuilds."""
    ids = sorted(q.get("id") or "" for q in group)
    core = ids[0] if ids else ""
    brand = B.brand_of(group[0].get("name") or "") or ""
    brand_slug = slug(brand) if brand else ""
    if brand_slug and brand_slug not in core:
        base = f"{brand_slug}-{core}"
    else:
        base = core
    base = slug(base)
    return _short(base, 56) if base else "model"


def groups_all(groups, cid):
    out = []
    for key, g in groups.items():
        if g and g[0]["category"] == cid:
            out.extend(g)
    return out


def _family_tokens(p):
    out = set()
    for w in B.model_key(p).split():
        stem = re.sub(r"\d+", "", w)
        if len(stem) >= 3:
            out.add(stem)
    return out


TABLE_CSS = """<style>
.tbl{width:100%;max-width:100%;border-collapse:collapse;margin:10px 0 22px;font-size:.95rem}
.tbl td,.tbl th{overflow-wrap:break-word}
.tbl .txt{font-weight:500;font-size:.9rem;line-height:1.6}
/* the comparison table is always three columns: label, A, B */
.tbl.cmp{table-layout:fixed}
.tbl.cmp th:first-child,.tbl.cmp td:first-child{width:26%}
.tbl.cmp th,.tbl.cmp td{padding:9px 6px}
.tbl th,.tbl td{text-align:start;padding:9px 8px;border-bottom:1px solid var(--line);vertical-align:middle}
.tbl th{font-family:"Cairo",sans-serif;font-size:.86rem;color:var(--muted);font-weight:800}
.tbl tr:last-child td{border-bottom:0}
.tbl a{color:var(--ink);text-decoration:none;font-weight:700}
.tbl a:hover{color:var(--gold-strong)}
.tbl .num{white-space:nowrap;font-weight:800}
.tbl.rank th:first-child,.tbl.rank td:first-child{width:2.4em;text-align:center}
.tbl .prod{min-width:0;overflow-wrap:anywhere}
@media(max-width:600px){
  .tbl{font-size:.9rem}
  .tbl th,.tbl td{padding:8px 5px}
  .tbl .hide-s{display:none}
}
.tbl .sub{display:block;color:var(--muted);font-size:.82rem;font-weight:500}
.bars{display:grid;gap:6px;margin:6px 0 22px;max-width:560px}
.bar{display:grid;grid-template-columns:88px 1fr 92px;gap:8px;align-items:center;font-size:.86rem}
.bar .d{color:var(--muted)}
.bar .t{background:var(--surface-2);border-radius:6px;height:16px;overflow:hidden}
.bar .t i{display:block;height:100%;background:var(--gold);border-radius:6px}
.bar .v{font-weight:800;white-space:nowrap;text-align:end}
.lead{max-width:760px}
.pill{display:inline-block;background:var(--surface-2);border-radius:999px;padding:3px 10px;font-size:.8rem;font-weight:700;color:var(--muted);margin:0 0 6px 6px}
.hubgrid{display:grid;grid-template-columns:repeat(auto-fill,minmax(220px,1fr));gap:10px;margin:12px 0 26px}
.hubgrid a{display:block;background:var(--surface);border:1px solid var(--line);border-radius:12px;padding:12px 14px;text-decoration:none;color:var(--ink);font-weight:700}
.hubgrid a:hover{border-color:var(--gold)}
.hubgrid span{display:block;color:var(--muted);font-size:.84rem;font-weight:500}
.also{margin:8px 0 26px;padding:0;list-style:none;display:flex;flex-wrap:wrap;gap:8px}
.also a{background:var(--surface);border:1px solid var(--line);border-radius:999px;padding:6px 12px;text-decoration:none;color:var(--ink);font-weight:700;font-size:.9rem}
.also a:hover{border-color:var(--gold)}
</style>"""

TOPBAR = ('<header class="topbar"><div class="wrap topbar-in">'
          '<a class="brand" href="/index.html"><span class="brand-mark">٪</span>'
          '<span class="brand-name">اشتري إمتى<small>دليلك لأسعار مصر — قارن قبل ما تدفع</small></span></a>'
          '<a class="app-btn" href="/Ishtryemta_App_v11.apk" download>نزّل التطبيق</a>'
          '</div></header>')


def footer_html():
    return ('<footer><div class="wrap">'
            '<p><b>اشتري إمتى</b> — دليل أسعار مستقل. روابط تسوق: قد نربح عمولة بدون زيادة عليك.</p>'
            + B.AMAZON_NOTE +
            '<p><a href="/cheapest.html">أرخص الأسعار</a> · <a href="/offers/index.html">عروض المتاجر</a> · <a href="/drops.html">أسعار نزلت</a> · '
            '<a href="/brand/index.html">أسعار الماركات</a> · <a href="/compare/index.html">المقارنات</a></p>'
            '<p><a href="/about.html">من نحن</a> · <a href="/contact.html">اتصل بنا</a> · '
            '<a href="/privacy.html">سياسة الخصوصية</a> · <a href="/terms.html">الشروط والأحكام</a></p>'
            '</div></footer>')


def shell(title, desc, canonical, jsonld_list, body, ctx):
    ld = "".join('<script type="application/ld+json">\n%s\n</script>\n'
                 % json.dumps(x, ensure_ascii=False, indent=2) for x in jsonld_list)
    return f"""<!doctype html>
<html lang="ar" dir="rtl">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover" />
<meta name="color-scheme" content="light dark" />
<link rel="icon" href="/favicon.ico" sizes="16x16 32x32 48x48" />
<meta name="theme-color" content="#0a2540" />
<link rel="apple-touch-icon" sizes="180x180" href="/apple-touch-icon.png" />
<meta name="description" content="{e(desc)}" />
<meta name="robots" content="index, follow, max-image-preview:large" />
<link rel="canonical" href="{e(canonical)}" />
<meta property="og:type" content="website" />
<meta property="og:locale" content="ar_EG" />
<meta property="og:site_name" content="اشتري إمتى" />
<meta property="og:title" content="{e(title)}" />
<meta property="og:description" content="{e(desc)}" />
<meta property="og:url" content="{e(canonical)}" />
<meta name="twitter:card" content="summary" />
<title>{e(title)}</title>
<link rel="preconnect" href="https://fonts.googleapis.com" />
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
<link href="https://fonts.googleapis.com/css2?family=Cairo:wght@700;800;900&family=IBM+Plex+Sans+Arabic:wght@400;500;600;700&display=swap" rel="stylesheet" />
{ld}{ctx['ga4']}{ctx['adsense']}{B.CSS}{TABLE_CSS}
</head>
<body>
{TOPBAR}
<main class="wrap prod-page">
{body}
</main>
{footer_html()}
</body>
</html>
"""


def crumb(parts):
    bits = ['<a href="/index.html">الرئيسية</a>']
    for label, href in parts[:-1]:
        bits.append(f'<a href="{e(href)}">{e(label)}</a>')
    if parts:
        bits.append(e(parts[-1][0]))
    return '<p class="crumb">' + " / ".join(bits) + "</p>"


def low_and_store(p):
    """(store label, price) of the cheapest row the page can show."""
    rows = B.shown_rows(p)
    if not rows:
        return None, None
    r = min(rows, key=lambda x: x["price"])
    return B.STORE_LABELS.get(r["store"], r["store"]), B.norm_price(r["price"])


def brief(text, n=44):
    """A name cut at a word boundary for an H1 or a link. The full name stays
    in the page; only the headline is shortened, never a price or a fact. The
    model code («JR-PBF17», «A17») is kept even when it sits past the cut,
    because that is the part that tells two products apart."""
    text = (text or "").strip()
    if len(text) <= n:
        return text
    end = n
    m = re.search(r"[A-Za-z][A-Za-z0-9.\-]*\d[A-Za-z0-9.\-]*", text)
    if m and m.start() < n + 14:
        end = max(end, m.end())
    cut = text[:end].rsplit(" ", 1)[0].rstrip(" —-،")
    if not cut:
        cut = text[:end]
    return cut + "…"


# What a shopper looking for a phone or a laptop does not mean by «أرخص
# موبايل»: cases, cables and chargers sit in the same category in the data and
# would otherwise open every ranking. They stay in the catalogue and on their
# own pages; they are only kept out of the «cheapest device» rankings.
ACCESSORY_WORDS = ("غطاء", "كفر", "جراب", "كابل", "شاحن", "حماية", "ستاند",
                   "محول", "لاصق", "حافظة", "حامل", "منظم", "ملصق", "سلك",
                   "وصلة", "مشبك", "قاعدة تثبيت")


def is_accessory(p):
    name = p.get("name") or ""
    return any(w in name for w in ACCESSORY_WORDS)


def brand_ar(p):
    """The brand as the shopper reads it: the Arabic word the name actually
    carries, falling back to the Latin brand the site already knows."""
    name = p.get("name") or ""
    for kw, _lat in B.BRANDS:
        if kw in name:
            return kw
    return B.brand_of(name) or ""


def badges(p):
    if p.get("verdict") == "buy":
        return '<span class="verdict-badge buy">✓ اشتري</span>'
    if p.get("verdict") == "wait":
        return '<span class="verdict-badge wait">استنى</span>'
    return ""


def variant_href(pl, p):
    """A variant links to its own product page; the family page is the model
    page, so the variant row must not point back at itself."""
    return f"/products/{p['id']}.html"


def family_page(f, pl, ctx):
    short = f["short"]
    n = len(f["items"])
    low, high = f["low"], f["high"]
    store, _ = cheapest_store(f["items"])
    when = when_ar(f["checked"])
    cheapest_variant = f["items"][0]
    vlabel = variant_label(cheapest_variant)
    diff = int(round(high - low))
    title = f"سعر {short} في مصر — من {money(low)} جنيه"
    if len(title) + len(B.BRAND_SUFFIX) > 62:
        title = f"سعر {short} في مصر من {money(low)} جنيه"
    if len(title) + len(B.BRAND_SUFFIX) > 62:
        title = f"سعر {short} في مصر"
    desc = (f"{short}: {n} نسخ، أرخصها {money(low)} جنيه"
            + (f" على {store}" if store else "")
            + (f"، وآخر فحص {when}" if when else "")
            + ". قارن النسخ والمتاجر قبل ما تدفع.")
    if len(desc) > 160:
        desc = desc[:157].rsplit(" ", 1)[0] + "…"

    catname = cat_seo(f["cat"], pl["cat_label"])
    body = [crumb([(catname, f"/category/{f['cat']}.html"), (short, "")]),
            f'<h1>سعر {e(short)} في مصر</h1>']

    intro = [f"سعر {e(short)} في مصر النهارده يبدأ من <b>{money(low)} جنيه</b>"
             + (f" على {e(store)}" if store else "")
             + (f"، وآخر فحص للأسعار يوم {when}" if when else "") + "."]
    intro.append(f"الموديل موجود عندنا بـ{e(str(n))} نسخ، من {money(low)} جنيه لـ{money(high)} جنيه.")
    intro.append(f"أرخص نسخة دلوقتي هي <b>{e(vlabel)}</b> بـ{money(low)} جنيه"
                 + (f" على {e(store)}" if store else "") + ".")
    if diff > 0:
        intro.append(f"الفرق بين أرخص نسخة وأغلى نسخة {money(diff)} جنيه.")
    if len(f["stores"]) >= 2:
        labels = " و".join(e(B.STORE_LABELS.get(s, s)) for s in f["stores"])
        intro.append(f"الموديل ده عندنا على {len(f['stores'])} متاجر: {labels}.")
    else:
        intro.append("متجر واحد بس من اللي بنتابعهم عنده سعر للموديل ده دلوقتي.")
    series = f["series"]
    if len(series) >= 2 and series[0][1] > series[-1][1]:
        pct = round((series[0][1] - series[-1][1]) / series[0][1] * 100, 1)
        first_day = B.ar_date(series[0][0])
        intro.append(f"سعر الموديل نزل {pct:g}% عن أول سعر سجّلناه ({money(series[0][1])} جنيه يوم {first_day}).")
    if cheapest_variant.get("verdict") in ("buy", "wait"):
        verdict_txt = "اشتري دلوقتي" if cheapest_variant["verdict"] == "buy" else "استنى"
        reason = (cheapest_variant.get("verdict_reason") or "").rstrip(".")
        if reason and verdict_txt in reason:
            # the stored reason already ends with the verdict itself
            intro.append(f"حكمنا على أرخص نسخة: {e(reason)}.")
        elif reason:
            intro.append(f"حكمنا على أرخص نسخة: {verdict_txt} — {e(reason)}.")
        else:
            intro.append(f"حكمنا على أرخص نسخة: {verdict_txt}.")
    intro.append("السعر النهائي هو سعر المتجر وقت الشراء.")
    body.append('<p class="lead">' + " ".join(intro) + "</p>")

    # The two other ways Egyptians ask this, answered in their own words.
    answers = [f'<h2>{e(short)} بكام؟</h2><p class="lead">أقل سعر متتبَّع للموديل '
               f'{money(low)} جنيه' + (f" على {e(store)}" if store else "")
               + (f"، آخر فحص يوم {when}" if when else "") + ".</p>"]
    cheap_label = vlabel if n > 1 else short
    answers.append(f'<h2>أرخص سعر {e(short)} في مصر</h2><p class="lead">أرخص نسخة عندنا '
                   f'<b>{e(cheap_label)}</b> بـ{money(low)} جنيه'
                   + (f" على {e(store)}" if store else "")
                   + (f"، والأغلى {money(high)} جنيه" if high > low else "") + ".</p>")
    body.extend(answers)

    # variants
    rows = []
    for q in f["items"]:
        qstore, qlow = low_and_store(q)
        rows.append(
            f'<tr><td><a href="{variant_href(pl, q)}">{e(brief(variant_label(q), 60))}</a>'
            f'<span class="sub">{e(q["name"])}</span></td>'
            f'<td class="num">{money(qlow)} جنيه</td>'
            f'<td>{e(qstore or "—")}</td>'
            f'<td>{badges(q)}</td></tr>')
    body.append('<h2>النسخ وأسعارها</h2><table class="tbl"><thead><tr>'
                '<th>النسخة</th><th>أرخص سعر</th><th>المتجر</th><th>الحكم</th>'
                '</tr></thead><tbody>' + "".join(rows) + "</tbody></table>")

    # stores
    srows = []
    for store_id, (price, q, _r) in store_rows(f["items"]):
        srows.append(f'<tr><td>{e(B.STORE_LABELS.get(store_id, store_id))}</td>'
                     f'<td class="num">{money(price)} جنيه</td>'
                     f'<td><a href="{variant_href(pl, q)}">{e(variant_label(q))}</a></td></tr>')
    if len(srows) >= 2:
        body.append('<h2>أرخص سعر لكل متجر</h2><table class="tbl"><thead><tr>'
                    '<th>المتجر</th><th>أرخص سعر للموديل</th><th>النسخة</th>'
                    '</tr></thead><tbody>' + "".join(srows) + "</tbody></table>")

    # price line
    if len(series) >= 3:
        vals = [v for _d, v in series]
        lo, hi = min(vals), max(vals)
        bars = []
        for d, v in series[-10:]:
            pct = 8 + (92 * (v - lo) / (hi - lo) if hi > lo else 0)
            bars.append(f'<div class="bar"><span class="d">{B.ar_date(d)}</span>'
                        f'<span class="t"><i style="width:{pct:.0f}%"></i></span>'
                        f'<span class="v">{money(v)} جنيه</span></div>')
        body.append('<h2>سعر الموديل على مدار الأيام</h2>'
                    f'<p class="lead">أقل سعر مسجّل للموديل {money(lo)} جنيه، وأعلى سعر {money(hi)} جنيه، '
                    f'على {len(series)} يوم فحص.</p><div class="bars">' + "".join(bars) + "</div>")

    # comparisons + same-brand models
    comps = [c for c in pl["compares"] if c["key_a"] == f["key"] or c["key_b"] == f["key"]]
    if comps:
        items = []
        for c in comps[:8]:
            other = c["b"] if c["key_a"] == f["key"] else c["a"]
            items.append(f'<li><a href="/compare/{c["slug"]}.html">{e(B.short_name(other))} ولا {e(short)}؟</a></li>')
        body.append('<h2>قارن الموديل ده بغيره</h2><ul class="also">' + "".join(items) + "</ul>")

    siblings = [x for x in pl["fam_by_cat"].get(f["cat"], []) if x["key"] != f["key"]][:12]
    if siblings:
        body.append('<h2>موديلات تانية في نفس القسم</h2><ul class="also">' + "".join(
            f'<li><a href="/price/{x["slug"]}.html">{e(x["short"])} — من {money(x["low"])} جنيه</a></li>'
            for x in siblings) + "</ul>")

    links = [f'<a href="/category/{f["cat"]}.html">كل {e(catname)}</a>']
    if f["brand"] and f["brand"] in pl["brands"]:
        links.append(f'<a href="/brand/{pl["brand_slugs"][f["brand"]]}.html">أسعار {e(f["brand"])} في مصر</a>')
    if any(c["cat"] == f["cat"] for c in pl["cats"]):
        links.append(f'<a href="/cheapest/{f["cat"]}.html">أرخص {e(catname)} في مصر</a>')
    body.append('<ul class="also">' + "".join(f"<li>{x}</li>" for x in links) + "</ul>")

    ld_product = {"@context": "https://schema.org", "@type": "Product",
                  "name": B.ld_name(f["short"]),
                  "sku": B.sku_of(f["slug"]),
                  "url": B.SITE + f"price/{f['slug']}.html",
                  "offers": {"@type": "AggregateOffer", "priceCurrency": "EGP",
                             "lowPrice": int(round(low)), "highPrice": int(round(high)),
                             "offerCount": n,
                             "availability": "https://schema.org/InStock"}}
    if f["brand"]:
        ld_product["brand"] = {"@type": "Brand", "name": f["brand"]}
    img = next((q.get("image") for q in f["items"] if q.get("image")), None)
    if img:
        ld_product["image"] = img
    ld_crumb = {"@context": "https://schema.org", "@type": "BreadcrumbList",
                "itemListElement": [
                    {"@type": "ListItem", "position": 1, "name": "الرئيسية", "item": B.SITE},
                    {"@type": "ListItem", "position": 2, "name": catname,
                     "item": B.SITE + f"category/{f['cat']}.html"},
                    {"@type": "ListItem", "position": 3, "name": f["short"],
                     "item": B.SITE + f"price/{f['slug']}.html"}]}
    page = shell(title, desc, B.SITE + f"price/{f['slug']}.html",
                 [ld_product, ld_crumb], "\n".join(body), ctx)
    lm = iso_date(f["checked"]) or pl["updated"]
    return page, (B.SITE + f"price/{f['slug']}.html", lm, "daily", "0.8")


def brand_page(brand, models, pl, ctx):
    brand_txt = brand_ar(models[0]["items"][0]) or brand
    brand_pair = brand_txt if brand == brand_txt else f"{brand_txt} ({brand})"
    n = len(models)
    low = models[0]["low"]
    high = models[-1]["low"]
    cats = []
    for m in models:
        if m["cat"] not in cats:
            cats.append(m["cat"])
    label = pl["cat_label"]
    # The Latin spelling wins the title when the brand has one (people type
    # «lc waikiki»), the Arabic one carries the H1.
    title = f"أسعار {brand} في مصر — {n} موديل"
    if len(title) + len(B.BRAND_SUFFIX) > 62:
        title = f"أسعار {brand} في مصر"
    desc = (f"{brand_txt} في مصر: {n} موديل بسعر متتبَّع، أرخصهم {money(low)} جنيه. "
            "قارن الأسعار والمتاجر قبل ما تدفع.")
    if len(desc) > 160:
        desc = desc[:157].rsplit(" ", 1)[0] + "…"
    slug_b = pl["brand_slugs"][brand]
    url = B.SITE + f"brand/{slug_b}.html"
    cheapest = models[0]
    store, _ = low_and_store(cheapest["items"][0])
    # Both spellings in the headline when the brand is written in Latin too:
    # «أسعار LC Waikiki» and «أسعار إل سي وايكيكي» are the same search.
    body = [crumb([("أسعار الماركات", "/brand/index.html"), (brand_txt, "")]),
            f"<h1>أسعار {e(brand_pair)} في مصر</h1>"]
    intro = [f"عندنا {n} موديل من {e(brand_txt)} بأسعار متتبَّعة في {len(cats)} أقسام."]
    intro.append(f"أرخصهم <b>{e(cheapest['short'])}</b> بـ{money(low)} جنيه"
                 + (f" على {e(store)}" if store else "") + ".")
    if high > low:
        intro.append(f"وأغلى موديل عندنا من {e(brand_txt)} بيبدأ من {money(high)} جنيه.")
    intro.append("كل سعر هنا من آخر فحص للمتاجر، والسعر النهائي هو سعر المتجر وقت الشراء.")
    body.append('<p class="lead">' + " ".join(intro) + "</p>")

    rows = []
    for m in models:
        href = (f"/price/{m['family']['slug']}.html" if m["family"]
                else f"/products/{m['items'][0]['id']}.html")
        mstore, _ = low_and_store(m["items"][0])
        rows.append(f'<tr><td><a href="{href}">{e(m["short"])}</a>'
                    f'<span class="sub">{e(label.get(m["cat"], m["cat"]))}</span></td>'
                    f'<td class="num">{money(m["low"])} جنيه</td>'
                    f'<td>{e(mstore or "—")}</td></tr>')
    body.append('<h2>موديلات ' + e(brand_txt) + ' وأسعارها</h2>'
                '<table class="tbl"><thead><tr><th>الموديل</th><th>أرخص سعر</th>'
                '<th>المتجر</th></tr></thead><tbody>' + "".join(rows) + "</tbody></table>")

    others = [b for b in sorted(pl["brands"]) if b != brand][:14]
    body.append('<h2>ماركات تانية</h2><ul class="also">' + "".join(
        f'<li><a href="/brand/{pl["brand_slugs"][b]}.html">{e(b)}</a></li>' for b in others) + "</ul>")
    cat_links = [f'<li><a href="/cheapest/{c}.html">أرخص {e(cat_seo(c, label))} في مصر</a></li>'
                 for c in cats[:6] if any(x["cat"] == c for x in pl["cats"])]
    if cat_links:
        body.append('<h2>أرخص الأسعار في الأقسام دي</h2><ul class="also">' + "".join(cat_links) + "</ul>")

    ld = {"@context": "https://schema.org", "@type": "ItemList",
          "name": f"أسعار {brand} في مصر",
          "itemListElement": [
              {"@type": "ListItem", "position": i,
               "name": m["short"],
               "url": B.SITE + (f"price/{m['family']['slug']}.html" if m["family"]
                                else f"products/{m['items'][0]['id']}.html")}
              for i, m in enumerate(models, 1)]}
    ld_crumb = {"@context": "https://schema.org", "@type": "BreadcrumbList",
                "itemListElement": [
                    {"@type": "ListItem", "position": 1, "name": "الرئيسية", "item": B.SITE},
                    {"@type": "ListItem", "position": 2, "name": "أسعار الماركات",
                     "item": B.SITE + "brand/index.html"},
                    {"@type": "ListItem", "position": 3, "name": brand, "item": url}]}
    page = shell(title, desc, url, [ld, ld_crumb], "\n".join(body), ctx)
    return page, (url, pl["updated"], "weekly", "0.7")


def cheapest_page(c, pl, ctx):
    cid = c["cat"]
    label = pl["cat_label"]
    catname = cat_seo(cid, label)
    models = c["models"]
    low = B.shown_lowest(models[0])
    store, _ = low_and_store(models[0])
    title = f"أرخص {catname} في مصر — من {money(low)} جنيه"
    if len(title) + len(B.BRAND_SUFFIX) > 62:
        title = f"أرخص {catname} في مصر من {money(low)}"
    if len(title) + len(B.BRAND_SUFFIX) > 62:
        title = f"أرخص {catname} في مصر"
    desc = (f"أرخص {catname} في مصر دلوقتي {B.short_name(models[0])} بـ{money(low)} جنيه"
            + (f" على {store}" if store else "")
            + f"، وبعده {len(models) - 1} موديل مرتبين بالسعر. آخر فحص للأسعار {B.ar_date(pl['updated'])}.")
    if len(desc) > 160:
        desc = desc[:157].rsplit(" ", 1)[0] + "…"
    url = B.SITE + f"cheapest/{cid}.html"
    body = [crumb([(f"أسعار {catname}", f"/category/{cid}.html"), (f"أرخص {catname}", "")]),
            f"<h1>أرخص {e(catname)} في مصر</h1>"]
    intro = [f"أرخص {e(catname)} عندنا دلوقتي <b>{e(brief(B.short_name(models[0])))}</b> "
             f"بـ{money(low)} جنيه" + (f" على {e(store)}" if store else "") + "."]
    if len(models) > 1:
        second = models[1]
        sl = B.shown_lowest(second)
        intro.append(f"وبعده {e(brief(B.short_name(second)))} بـ{money(sl)} جنيه.")
    intro.append(f"الترتيب ده من {len(models)} موديل بنتابع سعرهم، وكل سعر من آخر فحص للمتاجر.")
    body.append('<p class="lead">' + " ".join(intro) + "</p>")

    rows = []
    for i, q in enumerate(models[:40], 1):
        qstore, qlow = low_and_store(q)
        drop = B.drop_pct_for(q["id"], qlow, pl["_history"])
        drop_html = f' <span class="badge-lowest">نزل {drop:g}%</span>' if drop else ""
        fam = pl["fam_by_key"].get(B.model_key(q))
        href = f"/price/{fam['slug']}.html" if fam else f"/products/{q['id']}.html"
        nvar = pl["variants"].get(B.model_key(q), 1)
        sub = (f'<span class="sub">{nvar} نسخ، الأرخص فيهم هنا</span>' if nvar > 1 else "")
        rows.append(f'<tr><td>{i}</td><td class="prod"><a href="{href}">{e(brief(B.short_name(q)))}</a>{sub}</td>'
                    f'<td class="num">{money(qlow)} جنيه{drop_html}</td>'
                    f'<td>{e(qstore or "—")}</td><td class="hide-s">{badges(q)}</td></tr>')
    body.append('<h2>ترتيب ' + e(catname) + ' من الأرخص</h2>'
                '<table class="tbl rank"><thead><tr><th>#</th><th>المنتج</th><th>أرخص سعر</th>'
                '<th>المتجر</th><th class="hide-s">الحكم</th></tr></thead><tbody>'
                + "".join(rows) + "</tbody></table>")

    others = [x for x in pl["cats"] if x["cat"] != cid][:14]
    if others:
        body.append('<h2>أرخص حاجة في أقسام تانية</h2><ul class="also">' + "".join(
            f'<li><a href="/cheapest/{x["cat"]}.html">أرخص {e(cat_seo(x["cat"], label))} في مصر</a></li>'
            for x in others) + "</ul>")

    ld = {"@context": "https://schema.org", "@type": "ItemList",
          "name": f"أرخص {catname} في مصر",
          "itemListElement": [
              {"@type": "ListItem", "position": i, "name": B.short_name(q),
               "url": B.SITE + (f"price/{pl['fam_by_key'][B.model_key(q)]['slug']}.html"
                                if B.model_key(q) in pl["fam_by_key"]
                                else f"products/{q['id']}.html")}
              for i, q in enumerate(models[:40], 1)]}
    ld_crumb = {"@context": "https://schema.org", "@type": "BreadcrumbList",
                "itemListElement": [
                    {"@type": "ListItem", "position": 1, "name": "الرئيسية", "item": B.SITE},
                    {"@type": "ListItem", "position": 2, "name": f"أسعار {catname}",
                     "item": B.SITE + f"category/{cid}.html"},
                    {"@type": "ListItem", "position": 3, "name": f"أرخص {catname}", "item": url}]}
    page = shell(title, desc, url, [ld, ld_crumb], "\n".join(body), ctx)
    return page, (url, pl["updated"], "daily", "0.8")


def _hist_stats(q, history):
    h = sorted((r for r in (history.get(q["id"]) or [])
                if isinstance(r.get("date"), str)
                and isinstance(r.get("lowest"), (int, float))), key=lambda r: r["date"])
    if not h:
        return None
    return {"first": h[0], "min": min(r["lowest"] for r in h),
            "max": max(r["lowest"] for r in h), "days": len(h)}


def _tail(p):
    """The part of a name after its last dash: the colour, size or capacity
    that tells two otherwise identical listings apart."""
    name = p.get("name") or ""
    return name.split("—")[-1].strip() if "—" in name else ""


def compare_page(c, pl, ctx):
    a, b = c["a"], c["b"]
    fa, fb = c["fam_a"], c["fam_b"]
    na = fa["short"] if fa else B.short_name(a)
    nb = fb["short"] if fb else B.short_name(b)
    na_s, nb_s = brief(na, 30), brief(nb, 30)
    low_a, low_b = c["low_a"], c["low_b"]
    sa, _ = low_and_store(a)
    sb, _ = low_and_store(b)
    diff = abs(low_a - low_b)
    cheaper, cname = (na, nb) if low_a < low_b else (nb, na)
    catname = cat_seo(c["cat"], pl["cat_label"])
    # A title ladder, then a uniqueness check: two different pairs can shorten
    # to the same sentence, and a title Google reads as a duplicate is one page.
    seen_titles = pl.setdefault("_titles", set())
    price_form = f"{brief(na, 16)} ولا {brief(nb, 16)}؟ {money(low_a)} ضد {money(low_b)}"
    title = None
    for cand in (f"{na_s} ولا {nb_s}؟ — الفرق {money(diff)} جنيه",
                 f"{na_s} ولا {nb_s}؟",
                 f"{brief(na, 22)} ولا {brief(nb, 22)}؟",
                 f"{brief(na, 14)} {brief(_tail(a), 9)} ولا {brief(nb, 14)} {brief(_tail(b), 9)}؟",
                 price_form):
        if len(cand) + len(B.BRAND_SUFFIX) <= 70 and cand not in seen_titles:
            title = cand
            break
    if title is None:
        # Last resort: two pairs whose names and prices read the same. The id
        # tail makes the title unique; it only ever shows on these few.
        title = (f"{brief(na, 12)} ولا {brief(nb, 12)}؟ "
                 f"{money(low_a)} ضد {money(low_b)} · {a['id'][-5:]}")
        if title in seen_titles:  # still tied: the counter settles it
            title = f"{title} ({len(seen_titles)})" 
    seen_titles.add(title)
    desc = (f"مقارنة بين {na} و{nb}: الأول من {money(low_a)} جنيه والتاني من {money(low_b)} جنيه، "
            f"فرق {money(diff)} جنيه. الأسعار من آخر فحص للمتاجر.")
    if len(desc) > 160:
        desc = desc[:157].rsplit(" ", 1)[0] + "…"
    url = B.SITE + f"compare/{c['slug']}.html"
    history = pl.get("_history") or {}

    body = [crumb([(catname, f"/category/{c['cat']}.html"), ("مقارنة", "")]),
            f"<h1>{e(na_s)} ولا {e(nb_s)}؟</h1>"]
    intro = [f"الاتنين من {e(catname)}."]
    intro.append(f"{e(na)} بيبدأ من {money(low_a)} جنيه" + (f" على {e(sa)}" if sa else "")
                 + f"، و{e(nb)} من {money(low_b)} جنيه" + (f" على {e(sb)}" if sb else "") + ".")
    if diff == 0:
        intro.append("أقل سعر للاتنين واحد دلوقتي.")
    else:
        intro.append(f"الفرق بينهم {money(diff)} جنيه لصالح <b>{e(brief(cname, 30))}</b>.")
    body.append('<p class="lead">' + " ".join(intro) + "</p>")

    def cell(fam, q):
        h = _hist_stats(q, history)
        out = []
        if fam:
            out.append(f'<a href="/price/{fam["slug"]}.html">{e(fam["short"])}</a>')
            out.append(f'<span class="sub">أرخص نسخة من {len(fam["items"])} نسخ</span>')
        else:
            out.append(f'<a href="/products/{q["id"]}.html">{e(B.short_name(q))}</a>')
            out.append(f'<span class="sub">{e(q["name"])}</span>')
        return "".join(out)

    def row(label, va, vb):
        return (f'<tr><th>{e(label)}</th><td class="num">{va}</td>'
                f'<td class="num">{vb}</td></tr>')

    def row_txt(label, va, vb):
        """A row whose cells are sentences, not numbers. It must never carry
        .num: that class is nowrap, and one long spec would stretch the table
        past the screen."""
        return (f'<tr><th>{e(label)}</th><td class="txt">{va}</td>'
                f'<td class="txt">{vb}</td></tr>')

    ha, hb = _hist_stats(a, history), _hist_stats(b, history)
    rows = []
    rows.append(row("أرخص سعر دلوقتي", f"{money(low_a)} جنيه", f"{money(low_b)} جنيه"))
    rows.append(row("أرخص متجر", e(sa or "—"), e(sb or "—")))
    nsa = len({r["store"] for r in B.shown_rows(a)})
    nsb = len({r["store"] for r in B.shown_rows(b)})
    rows.append(row("عدد المتاجر اللي بنتابعها", f"{nsa}", f"{nsb}"))
    rows.append(row("أقل سعر مسجّل", f"{money(ha['min'])} جنيه" if ha else "—",
                    f"{money(hb['min'])} جنيه" if hb else "—"))
    rows.append(row("أعلى سعر مسجّل", f"{money(ha['max'])} جنيه" if ha else "—",
                    f"{money(hb['max'])} جنيه" if hb else "—"))

    def change(h, now):
        if not h or h["first"]["lowest"] <= 0:
            return "—"
        pct = round((now - h["first"]["lowest"]) / h["first"]["lowest"] * 100, 1)
        if pct == 0:
            return "مستقر"
        return f"{'نزل' if pct < 0 else 'طلع'} {abs(pct):g}%"

    rows.append(row("التغيير من أول سعر سجّلناه", change(ha, low_a), change(hb, low_b)))
    rows.append(row("الحكم", badges(a) or "—", badges(b) or "—"))
    spec_a = (a.get("spec") or "").strip()
    spec_b = (b.get("spec") or "").strip()
    if spec_a or spec_b:
        rows.append(row_txt("المواصفات", e(spec_a or "—"), e(spec_b or "—")))
    body.append('<h2>الفرق بينهم بالتفصيل</h2><table class="tbl cmp"><thead><tr>'
                f'<th></th><th>{cell(fa, a)}</th><th>{cell(fb, b)}</th>'
                '</tr></thead><tbody>' + "".join(rows) + "</tbody></table>")

    concl = []
    if diff:
        concl.append(f"لو الفلوس هي الفاصل، <b>{e(brief(cname, 30))}</b> أرخص بـ{money(diff)} جنيه.")
    va, vb = a.get("verdict"), b.get("verdict")
    if va in ("buy", "wait") and vb in ("buy", "wait") and va != vb:
        good = na if va == "buy" else nb
        concl.append(f"وحكمنا في الصفحتين مختلف: <b>{e(good)}</b> هو اللي يستاهل تدفع فيه دلوقتي.")
    elif va == vb and va in ("buy", "wait"):
        concl.append("الاتنين بنفس الحكم عندنا — " + ("اشتري دلوقتي." if va == "buy" else "استنى على الاتنين."))
    if ha and hb:
        da = low_a - ha["first"]["lowest"]
        db = low_b - hb["first"]["lowest"]
        if da < 0 or db < 0:
            fell = na if da < db else nb
            concl.append(f"وسعر <b>{e(fell)}</b> نزل أكتر من التاني من أول ما بدأنا نسجّله.")
    concl.append("الأرقام دي من آخر فحص لأسعار المتاجر، والسعر النهائي هو سعر المتجر وقت الشراء.")
    body.append('<h2>الخلاصة</h2><p class="lead">' + " ".join(concl) + "</p>")

    links = [f'<li><a href="/products/{a["id"]}.html">سعر {e(B.short_name(a))} بالتفصيل</a></li>',
             f'<li><a href="/products/{b["id"]}.html">سعر {e(B.short_name(b))} بالتفصيل</a></li>']
    if fa:
        links.append(f'<li><a href="/price/{fa["slug"]}.html">كل نسخ {e(na)} وأسعارها</a></li>')
    if fb:
        links.append(f'<li><a href="/price/{fb["slug"]}.html">كل نسخ {e(nb)} وأسعارها</a></li>')
    body.append('<ul class="also">' + "".join(links) + "</ul>")

    more = [x for x in pl["compares"]
            if x["cat"] == c["cat"] and x["slug"] != c["slug"]][:8]
    if more:
        body.append('<h2>مقارنات تانية في نفس القسم</h2><ul class="also">' + "".join(
            f'<li><a href="/compare/{x["slug"]}.html">{e(x["fam_a"]["short"] if x["fam_a"] else B.short_name(x["a"]))} ولا {e(x["fam_b"]["short"] if x["fam_b"] else B.short_name(x["b"]))}</a></li>'
            for x in more) + "</ul>")

    ld_items = []
    for pos, (q, nm, lo, fam) in enumerate([(a, na, low_a, fa), (b, nb, low_b, fb)], 1):
        # The compare page shows one current price per side (its cheapest),
        # so the AggregateOffer carries that single shown price as both
        # low and high (Search Console flagged the missing "highPrice"
        # 2026-12-27; no unshown store price is claimed here).
        item = {"@type": "Product", "name": B.ld_name(nm),
                "url": B.SITE + (f"price/{fam['slug']}.html" if fam else f"products/{q['id']}.html"),
                "sku": B.sku_of(fam["slug"] if fam else q["id"]),
                "offers": {"@type": "AggregateOffer", "priceCurrency": "EGP",
                           "lowPrice": int(round(lo)),
                           "highPrice": int(round(lo)), "offerCount": 1,
                           "availability": "https://schema.org/InStock"}}
        brand = B.product_brand(q.get("name") or nm, q.get("id") or "")
        if brand:
            item["brand"] = {"@type": "Brand", "name": brand}
        ld_items.append({"@type": "ListItem", "position": pos, "item": item})
    ld = {"@context": "https://schema.org", "@type": "ItemList",
          "name": f"{na} ولا {nb}؟", "itemListElement": ld_items}
    ld_crumb = {"@context": "https://schema.org", "@type": "BreadcrumbList",
                "itemListElement": [
                    {"@type": "ListItem", "position": 1, "name": "الرئيسية", "item": B.SITE},
                    {"@type": "ListItem", "position": 2, "name": "المقارنات",
                     "item": B.SITE + "compare/index.html"},
                    {"@type": "ListItem", "position": 3, "name": f"{na} ولا {nb}؟", "item": url}]}
    page = shell(title, desc, url, [ld, ld_crumb], "\n".join(body), ctx)
    return page, (url, pl["updated"], "weekly", "0.6")


def drops_page(pl, ctx):
    drops = pl["drops"]
    url = B.SITE + "drops.html"
    if drops:
        title = f"أسعار نزلت النهارده — {len(drops)} منتج"
        top = drops[0]
        desc = (f"{len(drops)} منتج سعره نزل عن أول سعر سجّلناه، وأكبر نزول "
                f"{B.short_name(top['p'])} {top['pct']:g}%. الأسعار من آخر فحص للمتاجر.")
    else:
        title = "أسعار نزلت النهارده"
        desc = "المنتجات اللي سعرها نزل عن أول سعر سجّلناه على اشتري إمتى."
    if len(desc) > 160:
        desc = desc[:157].rsplit(" ", 1)[0] + "…"
    body = [crumb([("أسعار نزلت", "")]), "<h1>أسعار نزلت النهارده</h1>"]
    if drops:
        top = drops[0]
        intro = [f"<b>{len(drops)}</b> منتج سعره نزل عن أول سعر سجّلناه في الموقع."]
        intro.append(f"أكبر نزول: <b>{e(B.short_name(top['p']))}</b> من {money(top['base'])} "
                     f"لـ{money(top['now'])} جنيه، يعني {top['pct']:g}%.")
        intro.append(f"آخر تحديث للأسعار {B.ar_date(pl['updated'])}.")
        body.append('<p class="lead">' + " ".join(intro) + "</p>")
        rows = []
        for d in drops[:60]:
            p = d["p"]
            fam = pl["fam_by_key"].get(B.model_key(p))
            href = f"/price/{fam['slug']}.html" if fam else f"/products/{p['id']}.html"
            nvar = pl["variants"].get(B.model_key(p), 1)
            sub = (f'<span class="sub">{nvar} نسخ، ده أكبر نزول فيهم</span>' if nvar > 1 else "")
            rows.append(f'<tr><td class="prod"><a href="{href}">{e(brief(B.short_name(p)))}</a>{sub}</td>'
                        f'<td class="num">{money(d["base"])} جنيه</td>'
                        f'<td class="num">{money(d["now"])} جنيه</td>'
                        f'<td class="num"><span class="badge-lowest">−{d["pct"]:g}%</span></td></tr>')
        body.append('<table class="tbl"><thead><tr><th class="prod">المنتج</th><th>أول سعر سجّلناه</th>'
                    '<th>السعر دلوقتي</th><th>النزول</th></tr></thead><tbody>'
                    + "".join(rows) + "</tbody></table>")
        body.append('<ul class="also"><li><a href="/cheapest.html">أرخص الأسعار في كل قسم</a></li>'
                    '<li><a href="/compare/index.html">مقارنات بين المنتجات</a></li></ul>')
    else:
        body.append('<p class="lead">مفيش نزول مسجّل لحد دلوقتي. الصفحة دي بتتحدث مع كل فحص للأسعار، '
                    'وأول ما سعر ينزل عن أول سعر سجّلناه هيظهر هنا.</p>')
        body.append('<ul class="also"><li><a href="/cheapest.html">أرخص الأسعار في كل قسم</a></li></ul>')
    ld = {"@context": "https://schema.org", "@type": "ItemList",
          "name": "أسعار نزلت",
          "itemListElement": [
              {"@type": "ListItem", "position": i, "name": B.short_name(d["p"]),
               "url": B.SITE + f"products/{d['p']['id']}.html"}
              for i, d in enumerate(drops[:60], 1)]}
    page = shell(title, desc, url, [ld], "\n".join(body), ctx)
    return page, (url, pl["updated"], "daily", "0.8")


def offers_page(o, pl, ctx):
    sid, cid = o["store"], o["cat"]
    store_ar = B.STORE_LABELS.get(sid, sid)
    catname = cat_seo(cid, pl["cat_label"])
    n = len(o["items"])
    low = o["low"]
    checked = max((B.product_latest_check(q) for q, _r in o["items"]), default=None)
    when = when_ar(checked)
    url = B.SITE + f"offers/{sid}-{cid}.html"
    title = f"عروض {store_ar} على {catname} في مصر — من {money(low)} جنيه"
    if len(title) + len(B.BRAND_SUFFIX) > 62:
        title = f"عروض {store_ar} على {catname} في مصر"
    desc = (f"{n} منتج من {catname} بسعر متتبَّع على {store_ar}، أرخصهم "
            f"{B.short_name(o['items'][0][0])} بـ{money(low)} جنيه"
            + (f". آخر فحص {when}" if when else "") + ".")
    if len(desc) > 160:
        desc = desc[:157].rsplit(" ", 1)[0] + "…"
    body = [crumb([(catname, f"/category/{cid}.html"), (f"عروض {store_ar}", "")]),
            f"<h1>عروض {e(store_ar)} على {e(catname)} في مصر</h1>"]
    intro = [f"عندنا {n} منتج من {e(catname)} بسعر متتبَّع على {e(store_ar)}."]
    intro.append(f"أرخصهم <b>{e(brief(B.short_name(o['items'][0][0])))}</b> بـ{money(low)} جنيه.")
    if n > 40:
        intro.append("الجدول تحت بيعرض أول 40 منهم من الأرخص.")
    if when:
        intro.append(f"آخر فحص للأسعار يوم {when}، والسعر النهائي هو سعر {e(store_ar)} وقت الشراء.")
    body.append('<p class="lead">' + " ".join(intro) + "</p>")

    rows = []
    seen_names = set()
    for q, r in o["items"]:
        name_key = brief(B.short_name(q), 60)
        if name_key in seen_names:
            continue
        seen_names.add(name_key)
        if len(rows) >= 40:
            break
        qlow = B.shown_lowest(q)
        price = B.norm_price(r["price"])
        badge = ('<span class="badge-lowest">أرخص سعر</span>'
                 if qlow is not None and price <= qlow else "")
        drop = B.drop_pct_for(q["id"], price, pl["_history"])
        fam = pl["fam_by_key"].get(B.model_key(q))
        href = f"/price/{fam['slug']}.html" if fam else f"/products/{q['id']}.html"
        nvar = pl["variants"].get(B.model_key(q), 1)
        sub = (f'<span class="sub">{nvar} نسخ، الأرخص فيهم هنا</span>' if nvar > 1 else "")
        rows.append(f'<tr><td class="prod"><a href="{href}">{e(brief(B.short_name(q)))}</a>{sub}</td>'
                    f'<td class="num">{money(price)} جنيه {badge}</td>'
                    f'<td class="num">{"−" + format(drop, "g") + "%" if drop else "—"}</td></tr>')
    body.append(f'<h2>أسعار {e(store_ar)} في {e(catname)}</h2>'
                '<table class="tbl"><thead><tr><th class="prod">المنتج</th>'
                f'<th>السعر على {e(store_ar)}</th><th>نزل عن أول سعر</th>'
                '</tr></thead><tbody>' + "".join(rows) + "</tbody></table>")

    others = [x for x in pl["offers"] if x["cat"] == cid and x["store"] != sid]
    if others:
        body.append('<h2>نفس الفئة في متاجر تانية</h2><ul class="also">' + "".join(
            f'<li><a href="/offers/{x["store"]}-{x["cat"]}.html">عروض '
            f'{e(B.STORE_LABELS.get(x["store"], x["store"]))} على {e(catname)}</a></li>'
            for x in others) + "</ul>")
    tail_links = [f'<li><a href="/category/{cid}.html">كل {e(catname)}</a></li>']
    if any(c["cat"] == cid for c in pl["cats"]):
        tail_links.insert(0, f'<li><a href="/cheapest/{cid}.html">أرخص {e(catname)} في مصر</a></li>')
    tail_links.append('<li><a href="/offers/index.html">عروض كل المتاجر</a></li>')
    body.append('<ul class="also">' + "".join(tail_links) + "</ul>")

    ld = {"@context": "https://schema.org", "@type": "ItemList",
          "name": f"عروض {store_ar} على {catname}",
          "itemListElement": [
              {"@type": "ListItem", "position": i, "name": B.short_name(q),
               "url": B.SITE + (f"price/{pl['fam_by_key'][B.model_key(q)]['slug']}.html"
                                if B.model_key(q) in pl["fam_by_key"]
                                else f"products/{q['id']}.html")}
              for i, (q, _r) in enumerate(o["items"][:40], 1)]}
    ld_crumb = {"@context": "https://schema.org", "@type": "BreadcrumbList",
                "itemListElement": [
                    {"@type": "ListItem", "position": 1, "name": "الرئيسية", "item": B.SITE},
                    {"@type": "ListItem", "position": 2, "name": "عروض المتاجر",
                     "item": B.SITE + "offers/index.html"},
                    {"@type": "ListItem", "position": 3,
                     "name": f"عروض {store_ar} على {catname}", "item": url}]}
    page = shell(title, desc, url, [ld, ld_crumb], "\n".join(body), ctx)
    lm = iso_date(checked) or pl["updated"]
    return page, (url, lm, "daily", "0.7")


def offers_index(pl, ctx):
    url = B.SITE + "offers/index.html"
    title = "عروض المتاجر في مصر — نون وجوميا وعلي إكسبريس"
    desc = "كل عروض المتاجر اللي بنتابعها، فئة فئة: أرخص سعر على نون، جوميا وعلي إكسبريس من آخر فحص."
    body = [crumb([("عروض المتاجر", "")]), "<h1>عروض المتاجر في مصر</h1>"]
    body.append('<p class="lead">اختار المتجر والفئة: كل صفحة فيها أسعار المتجر ده على المنتجات '
                'اللي بنتابعها فيه، من الأرخص للأغلى.</p>')
    by_store = {}
    for o in pl["offers"]:
        by_store.setdefault(o["store"], []).append(o)
    for sid in ("noon", "jumia", "aliexpress"):
        rows = by_store.get(sid)
        if not rows:
            continue
        store_ar = B.STORE_LABELS.get(sid, sid)
        body.append(f'<h2>عروض {e(store_ar)}</h2><ul class="also">' + "".join(
            f'<li><a href="/offers/{o["store"]}-{o["cat"]}.html">'
            f'{e(cat_seo(o["cat"], pl["cat_label"]))} — من {money(o["low"])} جنيه</a></li>'
            for o in rows) + "</ul>")
    ld = {"@context": "https://schema.org", "@type": "CollectionPage",
          "name": "عروض المتاجر", "url": url}
    page = shell(title, desc, url, [ld], "\n".join(body), ctx)
    return page, (url, pl["updated"], "daily", "0.7")


# ---- Gift guides (2026-12-21): «هدايا كريسماس», «هدايا راس السنة», «هدية
# للبنت», «هدية للولد», «هدايا تحت ١٠٠٠ جنيه» are all live Egyptian queries in
# a ten-day window. Every list here is built from stock the site already
# tracks, and each card says why it is on the list (its price fell, or more
# than one store carries it) instead of an opinion the data cannot support.
GIFT_CATS = ("watches", "perfumes", "audio", "beauty", "bags", "shoes",
             "fashion-women", "fashion-men", "gaming", "home", "sports")
HER_CATS = ("fashion-women", "beauty", "bags", "perfumes", "watches", "home")
HIM_CATS = ("fashion-men", "shoes", "gaming", "audio", "watches", "perfumes", "sports")

GIFT_PAGES = [
    {"slug": "index", "cats": GIFT_CATS, "lo": 100, "hi": 10 ** 9,
     "h1": "هدايا كريسماس وراس السنة في مصر",
     "title": "هدايا كريسماس وراس السنة في مصر — بأرخص سعر",
     "desc": "هدايا كريسماس وراس السنة من اللي بنتابع أسعارهم: ساعات، عطور، سماعات "
             "وهدايا للبنت والولد، بأسعار متفحصة وأرخص متجر لكل واحدة."},
    {"slug": "under-500", "cats": GIFT_CATS, "lo": 50, "hi": 500,
     "h1": "هدايا تحت 500 جنيه",
     "title": "هدايا تحت 500 جنيه في مصر — من أرخص سعر",
     "desc": "هدايا كريسماس وراس السنة بأقل من 500 جنيه، من المنتجات اللي بنتابع "
             "سعرها فعلاً، وأرخص متجر بيبيع كل واحدة."},
    {"slug": "under-1000", "cats": GIFT_CATS, "lo": 300, "hi": 1000,
     "h1": "هدايا تحت 1000 جنيه",
     "title": "هدايا تحت 1000 جنيه في مصر — بأرخص سعر",
     "desc": "هدايا تحت 1000 جنيه: ساعات، عطور، سماعات وأكتر، بأرخص سعر متتبَّع "
             "وأرخص متجر لكل هدية."},
    {"slug": "under-2000", "cats": GIFT_CATS, "lo": 800, "hi": 2000,
     "h1": "هدايا تحت 2000 جنيه",
     "title": "هدايا تحت 2000 جنيه في مصر — بأرخص سعر",
     "desc": "هدايا كريسماس وراس السنة تحت 2000 جنيه، بأسعار متفحصة من نون وجوميا "
             "وعلي إكسبريس."},
    {"slug": "for-her", "cats": HER_CATS, "lo": 100, "hi": 10 ** 9,
     "h1": "هدية للبنت",
     "title": "هدية للبنت في مصر — من 100 جنيه",
     "desc": "أفكار هدايا للبنت من أقسام العطور والتجميل والشنط والساعات، بأرخص "
             "سعر متتبَّع وأرخص متجر."},
    {"slug": "for-him", "cats": HIM_CATS, "lo": 100, "hi": 10 ** 9,
     "h1": "هدية للولد",
     "title": "هدية للولد في مصر — من 100 جنيه",
     "desc": "أفكار هدايا للولد من أقسام الساعات والعطور والسماعات والأحذية "
             "والألعاب، بأرخص سعر متتبَّع."},
]


def _gift_items(spec, pl):
    out = []
    for q in pl["_products"]:
        if q["category"] not in spec["cats"]:
            continue
        low = B.shown_lowest(q)
        if low is None or not (spec["lo"] <= low <= spec["hi"]):
            continue
        rows = B.shown_rows(q)
        stores = {r["store"] for r in rows}
        drop = B.drop_pct_for(q["id"], low, pl["_history"])
        out.append({"p": q, "low": low, "store": B.STORE_LABELS.get(
            min(rows, key=lambda r: r["price"])["store"], ""), "drop": drop,
            "stores": len(stores)})
    # the deal first: something that fell in price, then something two stores
    # compete on, then the cheaper item.
    out.sort(key=lambda it: (0 if it["drop"] else 1, -it["stores"], it["low"]))
    return out


def gift_page(spec, pl, ctx):
    items = _gift_items(spec, pl)[:30]
    url = B.SITE + ("gifts/index.html" if spec["slug"] == "index" else f"gifts/{spec['slug']}.html")
    if items:
        low = items[0]["low"]
        title = spec["title"]
        desc = spec["desc"]
    else:
        title, desc = spec["h1"], spec["h1"]
    body = [crumb([("هدايا", "/gifts/index.html"), (spec["h1"], "")]),
            f'<h1>{e(spec["h1"])}</h1>']
    if not items:
        body.append('<p class="lead">لسه مفيش منتجات في النطاق ده من اللي بنتابع سعرهم. '
                    'الصفحة بتتحدث مع كل فحص للأسعار.</p>')
    else:
        intro = [f"{len(items)} هدية من اللي بنتابع سعرهم فعلاً، مرتبة: الأول اللي سعره نزل، "
                 "وبعده اللي أكتر من متجر بيبيعه، وبعدهم الأرخص."]
        intro.append("كل سعر هنا من آخر فحص للمتاجر، والسعر النهائي هو سعر المتجر وقت الشراء.")
        body.append('<p class="lead">' + " ".join(intro) + "</p>")
        rows = []
        for it in items:
            q = it["p"]
            fam = pl["fam_by_key"].get(B.model_key(q))
            href = f"/price/{fam['slug']}.html" if fam else f"/products/{q['id']}.html"
            why = []
            if it["drop"]:
                why.append(f"سعرها نزل {it['drop']:g}%")
            if it["stores"] >= 2:
                why.append(f"{it['stores']} متاجر بتقدمها")
            rows.append(f'<tr><td class="prod"><a href="{href}">{e(brief(B.short_name(q), 58))}</a>'
                        f'<span class="sub">{e(" • ".join(why) or "سعر متتبَّع")}</span></td>'
                        f'<td class="num">{money(it["low"])} جنيه</td>'
                        f'<td>{e(it["store"] or "—")}</td></tr>')
        body.append('<table class="tbl"><thead><tr><th class="prod">الهدية</th>'
                    '<th>أرخص سعر</th><th>المتجر</th></tr></thead><tbody>'
                    + "".join(rows) + "</tbody></table>")
        others = [g for g in GIFT_PAGES if g["slug"] != spec["slug"]]
        body.append('<h2>قوايم تانية</h2><ul class="also">' + "".join(
            f'<li><a href="/gifts/{g["slug"] if g["slug"] != "index" else "index"}.html">{e(g["h1"])}</a></li>'
            for g in others) + "</ul>")
        body.append('<ul class="also"><li><a href="/cheapest.html">أرخص الأسعار في كل قسم</a></li>'
                    '<li><a href="/offers/index.html">عروض المتاجر</a></li></ul>')
    ld = {"@context": "https://schema.org", "@type": "ItemList", "name": spec["h1"],
          "itemListElement": [
              {"@type": "ListItem", "position": i, "name": B.short_name(it["p"]),
               "url": B.SITE + (f"price/{pl['fam_by_key'][B.model_key(it['p'])]['slug']}.html"
                                if B.model_key(it["p"]) in pl["fam_by_key"]
                                else f"products/{it['p']['id']}.html")}
              for i, it in enumerate(items, 1)]}
    page = shell(title, desc, url, [ld], "\n".join(body), ctx)
    return page, (url, pl["updated"], "daily", "0.8")



# ---- Customs explainer (2026-12-21, owner-approved). The rule comes from the
# customs authority's own page; the price comes from our data; no duty rate is
# printed anywhere, because the rate the press quotes is not in the tariff.
CUSTOMS_SRC = "https://www.customs.gov.eg/Home/NewsDetail/161"
CUSTOMS_SRC_AR = "مصلحة الجمارك المصرية — بيان ٢٠ يناير ٢٠٢٦"


def _iphone_price(products):
    """The local price we actually track for the iPhone 17 Pro Max, or None."""
    best = None
    for q in products:
        name = q.get("name") or ""
        # a 60-pound case carries the same words in its name; the phone's price
        # has to come from the phones category, and not from an accessory.
        if q.get("category") != "phones" or is_accessory(q):
            continue
        if "17" not in name or not ("برو ماكس" in name or "pro max" in name.lower()):
            continue
        if "آيفون" not in name and "ايفون" not in name:
            continue
        low = B.shown_lowest(q)
        if low is None:
            continue
        if best is None or low < best[0]:
            rows = B.shown_rows(q)
            store = B.STORE_LABELS.get(min(rows, key=lambda r: r["price"])["store"], "")
            best = (low, store, q)
    return best


def customs_page(pl, ctx):
    url = B.SITE + "iphone-customs.html"
    ip = _iphone_price(pl["_products"])
    title = "ضريبة آيفون 17 برو ماكس — جمارك الموبايلات من الخارج 2026"
    if len(title) + len(B.BRAND_SUFFIX) > 70:
        title = "جمارك آيفون 17 برو ماكس القادم من الخارج 2026"
    desc = ("اللي اتغير في جمارك الموبايلات القادمة مع الراكب من ٢١ يناير ٢٠٢٦، "
            "ومين لسه معفي، وإزاي تدفع من تطبيق تليفوني — بمصدر رسمي.")
    if len(desc) > 160:
        desc = desc[:157].rsplit(" ", 1)[0] + "…"
    body = [crumb([("جمارك الموبايلات", "")]),
            "<h1>ضريبة آيفون 17 برو ماكس — جمارك الموبايلات القادمة من الخارج</h1>"]

    lead = ["لو جاي من بره مصر ومعاك آيفون 17 برو ماكس أو أي موبايل جديد، القاعدة اتغيرت في يناير ٢٠٢٦."]
    if ip:
        low, store, q = ip
        when = when_ar(B.product_latest_check(q))
        lead.append(f"وسعره جوه مصر دلوقتي بيبدأ من <b>{money(low)} جنيه</b>"
                    + (f" على {e(store)}" if store else "")
                    + (f"، وآخر فحص للأسعار يوم {when}" if when else "") + ".")
    body.append('<p class="lead">' + " ".join(lead) + "</p>")

    body.append('<h2>اللي اتغير في ٢١ يناير ٢٠٢٦</h2>'
                '<p class="lead">مصلحة الجمارك المصرية والجهاز القومي لتنظيم الاتصالات أعلنوا انتهاء '
                'فترة الإعفاء الاستثنائي لجهاز هاتف محمول واحد بييجي مع الراكب، وده من الساعة ١٢ الظهر '
                'يوم الأربعاء ٢١ يناير ٢٠٢٦. يعني الإعفاء التلقائي لموبايل المسافر خلص.</p>'
                f'<p class="lead">المصدر الرسمي: <a href="{CUSTOMS_SRC}" rel="nofollow noopener" '
                f'target="_blank">{CUSTOMS_SRC_AR}</a>.</p>')

    body.append('<h2>مين لسه معفي</h2>'
                '<p class="lead">حسب نفس البيان، أجهزة الهاتف الخاصة بالمصريين المقيمين في الخارج '
                'والسائحين لسه معفية لمدة ٩٠ يوم. الإعفاء ده بيتعلق بإقامتك، مش بنوع الجهاز.</p>')

    body.append('<h2>إزاي تدفع</h2>'
                '<p class="lead">الضرائب والرسوم على الأجهزة الواردة من الخارج بتتسدد من خلال تطبيق '
                '«تليفوني» التابع للجهاز القومي لتنظيم الاتصالات، وده اللي بيذكر في بيان المصلحة.</p>')

    body.append('<h2>الضريبة كام بالظبط؟</h2>'
                '<p class="lead">الرقم بيتحدد على قيمة الجهاز وقت التطبيق، ومفيش نسبة ثابتة نقدر نأكدها '
                'من مصدر رسمي منشور، فمش بنكتب رقم من عندنا. التأكيد النهائي من تطبيق تليفوني أو من '
                'مصلحة الجمارك نفسها.</p>')

    if ip:
        low, store, q = ip
        fam = pl["fam_by_key"].get(B.model_key(q))
        href = f"/price/{fam['slug']}.html" if fam else f"/products/{q['id']}.html"
        body.append('<h2>سعر آيفون 17 برو ماكس جوه مصر</h2>'
                    f'<p class="lead">أرخص سعر متتبَّع عندنا <b>{money(low)} جنيه</b>'
                    + (f" على {e(store)}" if store else "")
                    + f'. <a href="{href}">شوف كل النسخ والمتاجر</a>.</p>')

    body.append('<ul class="also">'
                '<li><a href="/cheapest/phones.html">أرخص الموبايلات في مصر</a></li>'
                '<li><a href="/offers/index.html">عروض المتاجر</a></li></ul>')

    ld = {"@context": "https://schema.org", "@type": "Article",
          "headline": "ضريبة آيفون 17 برو ماكس — جمارك الموبايلات القادمة من الخارج",
          "datePublished": "2026-12-21", "dateModified": "2026-12-21",
          "inLanguage": "ar",
          "mainEntityOfPage": url,
          "publisher": {"@type": "Organization", "name": "اشتري إمتى",
                        "alternateName": "اشتري امتى", "url": B.SITE},
          "citation": {"@type": "CreativeWork", "name": CUSTOMS_SRC_AR, "url": CUSTOMS_SRC}}
    ld_crumb = {"@context": "https://schema.org", "@type": "BreadcrumbList",
                "itemListElement": [
                    {"@type": "ListItem", "position": 1, "name": "الرئيسية", "item": B.SITE},
                    {"@type": "ListItem", "position": 2, "name": "جمارك الموبايلات", "item": url}]}
    page = shell(title, desc, url, [ld, ld_crumb], "\n".join(body), ctx)
    return page, (url, pl["updated"], "monthly", "0.7")


def cheapest_index(pl, ctx):
    url = B.SITE + "cheapest.html"
    label = pl["cat_label"]
    title = "أرخص الأسعار في مصر — كل قسم وأرخص حاجة فيه"
    desc = ("أرخص سعر في كل قسم على اشتري إمتى: موبايلات، أجهزة مطبخ، شاشات، لابتوبات وأكتر، "
            "مرتبة بالسعر من آخر فحص للمتاجر.")
    body = [crumb([("أرخص الأسعار", "")]), "<h1>أرخص الأسعار في مصر</h1>"]
    cards = []
    for c in pl["cats"]:
        m = c["models"][0]
        low = B.shown_lowest(m)
        store, _ = low_and_store(m)
        catname = cat_seo(c["cat"], label)
        cards.append(f'<a href="/cheapest/{c["cat"]}.html">{e(catname)}'
                     f'<span>أرخصهم {e(B.short_name(m))} — {money(low)} جنيه'
                     + (f" على {e(store)}" if store else "") + "</span></a>")
    body.append('<p class="lead">دول كل الأقسام اللي بنتابع أسعارها، وأرخص حاجة في كل قسم دلوقتي. '
                'اضغط على القسم تشوف الترتيب كامل من الأرخص للأغلى.</p>')
    body.append('<div class="hubgrid">' + "".join(cards) + "</div>")
    if pl["drops"]:
        body.append('<h2>أكبر نزول في السعر</h2><ul class="also">' + "".join(
            f'<li><a href="/drops.html">{e(B.short_name(d["p"]))} — نزل {d["pct"]:g}%</a></li>'
            for d in pl["drops"][:8]) + "</ul>")
    ld = {"@context": "https://schema.org", "@type": "ItemList",
          "name": "أرخص الأسعار في مصر",
          "itemListElement": [
              {"@type": "ListItem", "position": i, "name": cat_seo(c["cat"], label),
               "url": B.SITE + f"cheapest/{c['cat']}.html"}
              for i, c in enumerate(pl["cats"], 1)]}
    page = shell(title, desc, url, [ld], "\n".join(body), ctx)
    return page, (url, pl["updated"], "daily", "0.8")


def brand_index(pl, ctx):
    url = B.SITE + "brand/index.html"
    title = "أسعار الماركات في مصر — سامسونج، شاومي، لينوفو وأكتر"
    desc = ("كل ماركة بنتابع أسعارها في مصر وموديلاتها وأرخص سعر لكل واحد فيها، "
            "من آخر فحص للمتاجر.")
    body = [crumb([("أسعار الماركات", "")]), "<h1>أسعار الماركات في مصر</h1>"]
    cards = []
    for b in sorted(pl["brands"], key=lambda x: -len(pl["brands"][x])):
        models = pl["brands"][b]
        cards.append(f'<a href="/brand/{pl["brand_slugs"][b]}.html">{e(brand_ar(models[0]["items"][0]) or b)}'
                     f'<span>{len(models)} موديل، أرخصهم من {money(models[0]["low"])} جنيه</span></a>')
    body.append('<p class="lead">اختار الماركة تشوف كل موديلاتها اللي بنتابع سعرها وأرخص مكان بيبيعها.</p>')
    body.append('<div class="hubgrid">' + "".join(cards) + "</div>")
    ld = {"@context": "https://schema.org", "@type": "ItemList", "name": "أسعار الماركات",
          "itemListElement": [
              {"@type": "ListItem", "position": i, "name": b,
               "url": B.SITE + f"brand/{pl['brand_slugs'][b]}.html"}
              for i, b in enumerate(sorted(pl["brands"]), 1)]}
    page = shell(title, desc, url, [ld], "\n".join(body), ctx)
    return page, (url, pl["updated"], "weekly", "0.6")


def compare_index(pl, ctx):
    url = B.SITE + "compare/index.html"
    title = "مقارنات بين المنتجات — مين أرخص ومين يستاهل"
    desc = ("مقارنات سعر بين موديلات نفس الفئة: الفرق في السعر، أرخص متجر، وتاريخ السعر، "
            "من آخر فحص للمتاجر.")
    body = [crumb([("المقارنات", "")]), "<h1>مقارنات بين المنتجات</h1>"]
    body.append('<p class="lead">كل مقارنة بتجاوب سؤال واحد: بين اتنين في نفس الفئة، مين أرخص دلوقتي '
                'ومين سعره نزل أكتر. الأرقام من نفس بيانات الصفحات.</p>')
    by_cat = {}
    for c in pl["compares"]:
        by_cat.setdefault(c["cat"], []).append(c)
    for cid, pairs in sorted(by_cat.items(), key=lambda kv: -len(kv[1])):
        catname = cat_seo(cid, pl["cat_label"])
        items = []
        for c in pairs[:40]:
            na = c["fam_a"]["short"] if c["fam_a"] else B.short_name(c["a"])
            nb = c["fam_b"]["short"] if c["fam_b"] else B.short_name(c["b"])
            items.append(f'<li><a href="/compare/{c["slug"]}.html">{e(na)} ولا {e(nb)}؟</a></li>')
        body.append(f'<h2>{e(catname)}</h2><ul class="also">' + "".join(items) + "</ul>")
    ld = {"@context": "https://schema.org", "@type": "CollectionPage",
          "name": "مقارنات بين المنتجات", "url": url}
    page = shell(title, desc, url, [ld], "\n".join(body), ctx)
    return page, (url, pl["updated"], "weekly", "0.6")


def _write(path, content):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(content)


def _clean(dirpath, keep):
    if not os.path.isdir(dirpath):
        return
    for fn in os.listdir(dirpath):
        if fn.endswith(".html") and fn[:-5] not in keep:
            os.remove(os.path.join(dirpath, fn))


def render(pl, ctx):
    """Write every planned page and return its sitemap rows."""
    rows = []
    price_dir = os.path.join(HERE, "price")
    keep = set()
    for f in pl["families"]:
        page, row = family_page(f, pl, ctx)
        _write(os.path.join(price_dir, f["slug"] + ".html"), page)
        keep.add(f["slug"])
        rows.append(row)
    _clean(price_dir, keep)

    brand_dir = os.path.join(HERE, "brand")
    keep = set()
    for b, models in pl["brands"].items():
        page, row = brand_page(b, models, pl, ctx)
        _write(os.path.join(brand_dir, pl["brand_slugs"][b] + ".html"), page)
        keep.add(pl["brand_slugs"][b])
        rows.append(row)
    if pl["brands"]:
        page, row = brand_index(pl, ctx)
        _write(os.path.join(brand_dir, "index.html"), page)
        keep.add("index")
        rows.append(row)
    _clean(brand_dir, keep)

    cheap_dir = os.path.join(HERE, "cheapest")
    keep = set()
    for c in pl["cats"]:
        page, row = cheapest_page(c, pl, ctx)
        _write(os.path.join(cheap_dir, c["cat"] + ".html"), page)
        keep.add(c["cat"])
        rows.append(row)
    if pl["cats"]:
        page, row = cheapest_index(pl, ctx)
        _write(os.path.join(HERE, "cheapest.html"), page)
        rows.append(row)
    _clean(cheap_dir, keep)

    cmp_dir = os.path.join(HERE, "compare")
    keep = set()
    for c in pl["compares"]:
        page, row = compare_page(c, pl, ctx)
        _write(os.path.join(cmp_dir, c["slug"] + ".html"), page)
        keep.add(c["slug"])
        rows.append(row)
    if pl["compares"]:
        page, row = compare_index(pl, ctx)
        _write(os.path.join(cmp_dir, "index.html"), page)
        keep.add("index")
        rows.append(row)
    _clean(cmp_dir, keep)

    off_dir = os.path.join(HERE, "offers")
    keep = set()
    for o in pl["offers"]:
        page, row = offers_page(o, pl, ctx)
        _write(os.path.join(off_dir, f"{o['store']}-{o['cat']}.html"), page)
        keep.add(f"{o['store']}-{o['cat']}")
        rows.append(row)
    if pl["offers"]:
        page, row = offers_index(pl, ctx)
        _write(os.path.join(off_dir, "index.html"), page)
        keep.add("index")
        rows.append(row)
    _clean(off_dir, keep)

    gift_dir = os.path.join(HERE, "gifts")
    keep = set()
    for g in GIFT_PAGES:
        page, row = gift_page(g, pl, ctx)
        _write(os.path.join(gift_dir, g["slug"] + ".html"), page)
        keep.add(g["slug"])
        rows.append(row)
    _clean(gift_dir, keep)

    page, row = customs_page(pl, ctx)
    _write(os.path.join(HERE, "iphone-customs.html"), page)
    rows.append(row)

    page, row = drops_page(pl, ctx)
    _write(os.path.join(HERE, "drops.html"), page)
    rows.append(row)
    return rows


def hub_html(pl, cid):
    """The block a category page carries: its own cheapest ranking and its
    model pages. This is the crawl path from a page Google already knows into
    the new tree."""
    label = pl["cat_label"]
    catname = cat_seo(cid, label)
    fams = pl["fam_by_cat"].get(cid, [])
    bits = ['<section class="seo-hub">'
            '<style>.seo-hub .also{margin:8px 0 26px;padding:0;list-style:none;'
            'display:flex;flex-wrap:wrap;gap:8px}'
            '.seo-hub .also li a{display:inline-block;background:var(--surface);'
            'border:1px solid var(--line);border-radius:999px;padding:6px 12px;'
            'text-decoration:none;color:var(--ink);font-weight:700;font-size:.9rem}'
            '.seo-hub .also li a:hover{border-color:var(--gold)}</style>'
            '<h2>أسعار موديلات ' + e(catname) + ' واحدة واحدة</h2>']
    has_cheap = any(c["cat"] == cid for c in pl["cats"])
    top = ('<p>' + (f'<a href="/cheapest/{cid}.html"><b>أرخص {e(catname)} في مصر</b></a>'
                    if has_cheap else f'<b>أسعار {e(catname)} في مصر</b>'))
    brands_here = sorted({f["brand"] for f in fams if f["brand"] in pl["brands"]})
    if brands_here:
        links = " ".join(
            f'<a href="/brand/{pl["brand_slugs"][b]}.html">أسعار {e(b)}</a>'
            for b in brands_here[:8])
        top += " · " + links
    gift_links = [g for g in GIFT_PAGES if cid in g["cats"]]
    if gift_links:
        top += " · " + " ".join(
            f'<a href="/gifts/{g["slug"]}.html">{e(g["h1"])}</a>' for g in gift_links[:4])
    store_links = [o for o in pl["offers"] if o["cat"] == cid]
    if store_links:
        top += " · " + " ".join(
            f'<a href="/offers/{o["store"]}-{o["cat"]}.html">عروض '
            f'{e(B.STORE_LABELS.get(o["store"], o["store"]))}</a>' for o in store_links)
    bits.append(top + "</p>")
    if fams:
        bits.append('<ul class="also">' + "".join(
            f'<li><a href="/price/{f["slug"]}.html">{e(f["short"])} — من {money(f["low"])} جنيه</a></li>'
            for f in fams[:30]) + "</ul>")
    bits.append("</section>")
    return "".join(bits)


def model_link_html(pl, p):
    """The line a product page carries into the model page, its comparison, and
    the gift list or store page the product actually appears on - each anchor
    is the phrase people search, not the internal page name."""
    fam = pl["fam_by_key"].get(B.model_key(p))
    bits = []
    if fam:
        bits.append(f'<a href="/price/{fam["slug"]}.html">شوف كل نسخ {e(fam["short"])} وأسعارها</a>')
        comp = next((c for c in pl["compares"]
                     if c["key_a"] == fam["key"] or c["key_b"] == fam["key"]), None)
        if comp:
            other = comp["b"] if comp["key_a"] == fam["key"] else comp["a"]
            bits.append(f'<a href="/compare/{comp["slug"]}.html">قارن {e(fam["short"])} بـ'
                        f'{e(B.short_name(other))}</a>')
    for g in (pl.get("gift_by_pid") or {}).get(p["id"], [])[:1]:
        bits.append(f'<a href="/gifts/{g["slug"]}.html">{e(g["h1"])}</a>')
    o = (pl.get("offer_by_key") or {}).get((_best_store(p), p["category"]))
    if o:
        bits.append(f'<a href="/offers/{o["store"]}-{o["cat"]}.html">عروض '
                    f'{e(B.STORE_LABELS.get(o["store"], o["store"]))} على '
                    f'{e(cat_seo(o["cat"], pl["cat_label"]))}</a>')
    if not bits:
        return ""
    return '<p class="also">' + " · ".join(bits) + "</p>"


def _best_store(p):
    rows = B.shown_rows(p)
    if not rows:
        return ""
    return min(rows, key=lambda r: r["price"])["store"]
