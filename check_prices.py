#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
check_prices.py — يفحص أسعار المتجر دوريًا ويحدّث products.json ثم يعيد بناء index.html.

كيف يعمل:
1. يقرأ products.json و price_history.json.
2. لكل سعر متجر له رابط (url): يحاول جلبه مباشرة بـ HTTP (urllib + User-Agent متصفح).
   - قواعد القراءة (إصلاح 2026-12-14 — الغلطة الجذرية كانت كتابة المشطوب/سعر
     JSON-LD القديم كأنه سعر البيع): price = سعر البيع الفعلي المعروض كبيرًا
     (جوميا: عنصر .-prc غير المشطوب؛ نون: الرقم الأساسي/OG)، وold_price =
     المشطوب الأكبر منه فقط (جوميا: .-old) وإلا null. JSON-LD/OG تأكيد فقط
     لو السعر المرئي مش موجود — ثبت حيًا 2026-12-14 إن JSON-LD جوميا ممكن
     يحمل سعرًا قديمًا (hp-15-fd2003ne: JSON-LD 47,147 والبيع 45,245).
   - ممنوع كتابة أي رقم من صفحة قسم/بحث/تحويل: لو الرابط النهائي مش صفحة منتج (أو الصفحة النهائية لا تعرض سعر المنتج نفسه)، تتعلّم unavailable=true ولا تدخل في الحكم أو التنبيه. السعر القديم يفضل للتدقيق فقط.
   - مطابقة هوية المنتج (إصلاح تدقيق 2026-12-17): السعر لا يُعلَّم طازجًا
     (stale=false + last_checked) إلا لو الرابط النهائي هو صفحة نفس المنتج:
     معرّف المنتج في آخر رابط جوميا (الرقم أو mpgXXXX) لازم يطابق المطلوب،
     وأي تحويل لصفحة قسم/بحث/منتج تاني = unavailable=true من غير كتابة سعر
     ولا last_checked. السعر المرئي الرئيسي فقط (جوميا: عنصر -fs24،
     والمشطوب -lthr) — JSON-LD/OG لا يُكتب منهما سعر أبدًا (تأكيد توفر فقط).
   - رقم placeholder متكرر: نفس السعر بالضبط لخمسة منتجات مختلفة أو أكتر
     في نفس التشغيلة (مثال 8,350 لثمانية منتجات 2026-12-17) يُرفض كله
     ويتعلّم stale فقط، لأنه رقم صفحة عامة مش أسعار منتجات.
   - لا كتابة فوق الأحدث: صف last_checked بتاعه بعد تاريخ النهاردة لا يُلمس.
   - old_price > 2.5x price أو placeholder مدوّر ضخم (100,000) -> null
     (أمر المالك 2026-12-14: حد 1.8x كان بيحذف مشطوبًا حقيقيًا).
   - أي تغيير >=40% أو سعر <300 لمنتج كان >1000 يترفض (anomaly) ويتعلم
     stale لحد تحقق حي تاني — ما يتكتبش.
   - غير المتوفر: in_stock=false من غير كتابة سعر. فشل القراءة: stale=true
     من غير لمس السعر ولا last_checked. النجاح: stale=false + last_checked.
   - لو الجلب نجح والسعر اتقرأ: يحدّث السعر + last_checked + in_stock، ويسجّل في price_history.json.
   - لو الجلب اتقفل (403 / timeout / صفحة كابتشا / فاضي): يسجّل blocked ويترك السعر القديم كما هو
     — لا يخمّن سعرًا أبدًا ولا يمسح سعرًا موجودًا.
3. يعيد حساب الحكم (verdict) بالقواعد الموثقة تحت.
4. يشغّل build.py لإعادة توليد index.html و sitemap.xml.
5. يكتب تقرير الفحص في check_report.json ويطبعه.

حقيقة مهمة (مُختبَرة 2026-12-04 من هذا الجهاز):
- جلب HTTP المباشر من هنا محجوب: جوميا ترجع 403 (Cloudflare)، نون تفشل في الاتصال،
  وأمازون ترجع صفحة حجب صغيرة. لذلك هذا السكربت وحده لن يحدّث معظم الأسعار —
  التحديث الكامل يحتاج تشغيلًا عبر المتصفح (browser.open يقرأ صفحات جوميا ونون من
  الزحف الحديث وفيها السعر والتوفر)، أو عبر وكيل يفحص الأسعار ويدخلها في products.json.
- هذا السكربت آمن للتشغيل الدوري: لا يفسد أي سعر أبدًا، ويسجّل بوضوح ما يحتاج فحصًا بالمتصفح.

قواعد إعادة حساب الحكم (تُطبق فقط عند تغيّر سعر فعلي أو ظهور فجوة سعرية):
1. أقل سعر حي طلع عن أقل سعر مسجّل في التاريخ بأكتر من 5% -> wait:
   "السعر طلع من X لـ Y — استنى نزول".
2. أقل سعر حي نزل عن أقل سعر مسجّل -> buy + drop=true:
   "نزل من X لـ Y — وفّرت Z جنيه".
3. سعر قديم (stale) أقل من أقل سعر حي بأكتر من 20% -> wait:
   "فرق كبير بين آخر سعر على {المتجر} (X) وسعر {متجر الأقل} الحالي (Y) — راجع {المتجر} قبل ما تشتري".
4. غير كده: الحكم والسبب يفضلان كما هما.
الاستخدام: python3 check_prices.py [--no-build]
"""
import json, math, os, re, subprocess, sys, urllib.request, urllib.error
from concurrent.futures import ThreadPoolExecutor
from datetime import date

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "products.json")
HISTORY = os.path.join(HERE, "price_history.json")
REPORT = os.path.join(HERE, "check_report.json")

UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36"}
# Jumia allows its self-identifying bot UA (robots.txt, <200 req/min) and
# 403s browser UAs from datacenter IPs — verified live 2026-12-17.
JUMIA_UA = {"User-Agent": "IshtryemtaBot/1.0"}
TIMEOUT = 10
MAX_WORKERS = 8
TODAY = date.today().isoformat()

BLOCK_MARKERS = ("captcha", "just a moment", "access denied", "attention required",
                 "verify you are human", "are you a robot", "cloudflare")

def fmt(n):
    return f"{n:,}".replace(",", ",")


def money(n):
    """A price as it appears in a sentence: 19,000 not 19,000.0."""
    try:
        f = float(n)
    except (TypeError, ValueError):
        return fmt(n)
    return fmt(int(f)) if f.is_integer() else fmt(f)


# The price a sentence claims, in every shape the reasons actually take.
# The first version knew only «أرخص سعر حالي», so a card saying
# «نزل من 455 لـ 450» kept quoting 450 after the price moved to 440: the sync
# below matched nothing, changed nothing, and reported success. Four live cards
# were carrying a stale number on 2026-12-19 when this was found, one of them
# saying the price had gone up while the page showed it lower.
REASON_PRICE_PATTERNS = (
    # «نزل من X لـ Y» / «السعر طلع من X لـ Y»: Y is the price the card claims.
    re.compile(r"لـ\s*([\d,]+(?:\.\d+)?)"),
    # «أرخص سعر حالي Y», «أرخص سعر حي متتبَّع حاليًا Y», «أقل سعر متاح على نون Y»
    re.compile(r"(?:أرخص|أقل)\s*سعر[^0-9]{0,40}?([\d,]+(?:\.\d+)?)"),
    # «السعر نفسه على جوميا ونون Y»
    re.compile(r"السعر نفسه على[^0-9]{0,30}?([\d,]+(?:\.\d+)?)"),
)


def reason_price_span(p):
    """(start, end, value) of the price the sentence claims, or None."""
    r = p.get("verdict_reason") or ""
    for pat in REASON_PRICE_PATTERNS:
        m = pat.search(r)
        if not m:
            continue
        try:
            return m.start(1), m.end(1), float(m.group(1).replace(",", ""))
        except ValueError:
            return None
    return None


def reason_price(p):
    """The cheapest price a card's sentence claims, or None."""
    span = reason_price_span(p)
    return None if span is None else span[2]


def set_reason_price(p, cur_low):
    """Keep the number inside a reason equal to the current lowest price.

    The reasons are prose with a price baked in, so a refresh that moves the
    price without tripping a rule leaves the card telling a shopper a price it
    no longer charges (2026-12-19: four cards quoted yesterday's number, one
    of them while saying the price had gone up when it had fallen). Returns
    True when the sentence changed.
    """
    r = p.get("verdict_reason") or ""
    span = reason_price_span(p)
    if span is None or not usable_price(cur_low):
        return False
    start, end, value = span
    if abs(value - float(cur_low)) < 0.005:
        # The number is right, but a sentence can still describe a move that
        # never happened («نزل من 21,850 لـ 21,850 — وفّرت 50»): a later sync
        # patched the second number onto the first. Repair it even though the
        # price needs no patching.
        if drop_sentence_contradicts(r):
            p["verdict_reason"] = neutral_sentence(p, cur_low)
            return True
        return False
    patched = r[:start] + money(cur_low) + r[end:]
    if drop_sentence_contradicts(patched):
        # Patching the number turned «نزل من 21,800 لـ 21,850» into «نزل من
        # 21,850 لـ 21,850 — وفّرت 50»: the price went back up, so there is no
        # drop to report. Say where the price is instead of inventing a move.
        p["verdict_reason"] = neutral_sentence(p, cur_low)
    else:
        p["verdict_reason"] = patched
    return True


def drop_sentence_contradicts(sentence):
    """True when a sentence claims a drop that its own numbers deny.

    Only «نزل من X لـ Y» counts. A rise sentence («طلع من X لـ Y») has X < Y by
    definition, and treating that as a contradiction would rewrite every «استنى
    نزول» card into a neutral one and lose the advice.
    """
    m = re.search(r"نزل(?:ت)?\s*من\s*([\d,]+(?:\.\d+)?)\s*لـ\s*([\d,]+(?:\.\d+)?)",
                  sentence or "")
    if not m:
        return False
    try:
        return float(m.group(1).replace(",", "")) <= float(m.group(2).replace(",", ""))
    except ValueError:
        return False


def neutral_sentence(p, cur_low):
    """What to say when a sentence's own numbers can no longer be trusted."""
    for r in p.get("retailers", []):
        if not is_tracked(r) or not usable_price(r.get("price")):
            continue
        if abs(float(r["price"]) - float(cur_low)) < 0.005:
            label = STORE_LABELS.get(r.get("store"), r.get("store"))
            return f"{label} أرخص سعر متتبّع حاليًا {money(cur_low)} جنيه"
    return f"أرخص سعر متتبّع حاليًا {money(cur_low)} جنيه"


def usable_price(value):
    """True only for a positive, finite numeric price."""
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return False
    try:
        return math.isfinite(float(value)) and value > 0
    except (OverflowError, TypeError, ValueError):
        return False


def old_price_credible(price, old_price):
    """One rule for a struck-through price, used on read and on load.

    Credible only if price < old_price <= 2.5 * price and it is not a rounded
    placeholder (>= 100,000, divisible by 10,000, and >= 1.8 * price). The 2.5x
    ceiling comes from the owner's 2026-12-14 order that the old 1.8x limit was
    deleting real struck-through values; the placeholder test catches the
    generic-page figures (100,000 for a 20,000 item) that are not prices at all.
    """
    if not usable_price(price) or not usable_price(old_price):
        return False
    placeholder = (old_price >= 100000 and old_price % 10000 == 0
                   and old_price >= 1.8 * price)
    return not (old_price <= price or old_price > 2.5 * price or placeholder)


def sanitize_old_prices(data):
    """Null any stored old_price that fails the rule; returns what it removed.

    Old rows were written by earlier runs that trusted whatever the page
    showed, so an incredible struck-through value can already sit in
    products.json. Removing it changes only that one field: price, verdict and
    verdict_reason are never touched here, so a card loses a struck-through
    number and nothing else.
    """
    removed = []
    for p in data.get("products", []):
        for r in p.get("retailers", []):
            if r.get("old_price") is None:
                continue  # already absent or null: nothing to clean, no churn
            if old_price_credible(r.get("price"), r.get("old_price")):
                continue
            removed.append({"product": p.get("id"), "store": r.get("store"),
                            "price": r.get("price"),
                            "old_price": r.get("old_price")})
            r.pop("old_price", None)
    return removed


def latest_history_low(history_rows):
    """Return the newest usable historical low, skipping malformed entries."""
    if not isinstance(history_rows, list):
        return None
    for row in reversed(history_rows):
        if isinstance(row, dict) and usable_price(row.get("lowest")):
            return row["lowest"]
    return None


def count_unusable_price_records(products):
    return sum(1 for p in products for r in p.get("retailers", [])
               if not usable_price(r.get("price")))


def count_unusable_history(history, product_ids):
    """Count malformed history records for products included in this run."""
    skipped = 0
    for product_id in product_ids:
        if product_id not in history:
            continue
        rows = history[product_id]
        if not isinstance(rows, list):
            skipped += 1
            continue
        skipped += sum(1 for row in rows
                       if not isinstance(row, dict) or not usable_price(row.get("lowest")))
    return skipped

STORE_LABELS = {"jumia": "جوميا", "amazon": "أمازون", "noon": "نون",
                "raneen": "رنين", "aliexpress": "علي إكسبريس"}

def is_product_url(url):
    """A final URL that is still a product page, not a category/search."""
    u = (url or "").split("?")[0].lower()
    if "jumia." in u:
        return u.endswith(".html")
    if "noon.com" in u:
        return "/p/" in u or u.endswith("/p")
    if "amazon." in u:
        return "/dp/" in u
    return True

def _product_token(url):
    """Identity token of a product URL: Jumia trailing numeric/mpg id,
    Noon /p/ code, Amazon ASIN. None when the URL carries no identity."""
    u = (url or "").split("?")[0].rstrip("/").lower()
    if "jumia." in u:
        m = re.search(r"-(mpg\d+|\d{6,})\.html$", u)
        return m.group(1) if m else None
    if "noon.com" in u:
        m = re.search(r"/([a-z0-9]+)/p$", u)
        return m.group(1) if m else None
    if "amazon." in u:
        m = re.search(r"/dp/([a-z0-9]{10})", u)
        return m.group(1) if m else None
    return None

def identity_matches(requested_url, final_url):
    """True only when the final URL is the SAME product's page.
    A category/search/generic redirect, or a different product, is False.
    When neither URL carries a token, fall back to the product-page shape."""
    if not is_product_url(final_url):
        return False
    want, got = _product_token(requested_url), _product_token(final_url)
    if want is None or got is None:
        # Jumia/Noon/Amazon product pages always carry a token; a final
        # page without one is a generic page, never the product.
        if any(d in (final_url or "") for d in ("jumia.", "noon.com", "amazon.")):
            return want is not None and got == want
        return True
    return want == got

def fetch_price(url):
    """Returns (status, price, old_price, in_stock).
    status: ok | blocked | error | no_price | redirect_category | unavailable_no_price
    'ok' means a priced read matched the destination product; category redirects or
    a matching page with no price are unavailable, never stale-low inputs."""
    headers = JUMIA_UA if "jumia." in (url or "") else UA
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            if resp.status != 200:
                return ("blocked", None, None, None)
            final_url = resp.geturl()
            raw = resp.read()
    except urllib.error.HTTPError:
        return ("blocked", None, None, None)
    except Exception:
        return ("blocked", None, None, None)
    if not identity_matches(url, final_url):
        return ("redirect_category", None, None, None)
    try:
        text = raw.decode("utf-8", errors="ignore")
    except Exception:
        return ("error", None, None, None)
    low = text.lower()
    if len(text) < 5000 or any(m in low for m in BLOCK_MARKERS):
        return ("blocked", None, None, None)
    price, old_price, in_stock = parse_price(text)
    if price is None:
        if in_stock is False:
            return ("ok", None, None, False)
        return ("unavailable_no_price", None, None, None)
    return ("ok", price, old_price, in_stock)

def _num(v):
    try:
        n = float(str(v).replace(",", "").replace("EGP", "").strip())
    except (ValueError, AttributeError):
        return None
    return int(n) if n == int(n) else n

def parse_price(text):
    """Extract (selling price, struck old price or None, in_stock).

    VISIBLE selling price only (audit fix 2026-12-17): Jumia main price
    span (-fs24), struck price (-lthr -fs16). The old .-prc selector only
    matched empty recommendation cards, so reads silently fell through to
    JSON-LD, which can carry a stale/struck figure (proven 2026-12-14:
    JSON-LD 47,147 vs visible 45,245) — JSON-LD/OG now NEVER supply the
    price, only availability. A category page (JSON-LD ItemList, no
    Product) yields no price at all. old_price > 2.5x price, or an
    impossible round placeholder (e.g. 100,000 against ~45k), becomes
    None (owner order 2026-12-14)."""
    price = old_price = in_stock = None
    m = re.search(r'class="[^"]*-fs24[^"]*"[^>]*>\s*(?:EGP|جنيه)?\s*([\d,]+(?:\.\d+)?)', text)
    if m:
        price = _num(m.group(1))
    m = re.search(r'class="[^"]*-lthr[^"]*-fs16[^"]*"[^>]*>\s*(?:EGP|جنيه)?\s*([\d,]+(?:\.\d+)?)', text)
    if m:
        old_price = _num(m.group(1))
    if price is None:
        # Non-Jumia visible price blocks (legacy .-prc with real text).
        m = re.search(r'class="[^"]*?-?prc[^"]*"[^>]*>([^<]+)<', text)
        if m and re.search(r"\d", m.group(1)):
            price = _num(re.sub(r"[^\d.,]", "", m.group(1)))
    # JSON-LD: availability only. ItemList = category/search page.
    saw_itemlist = saw_product = False
    for m in re.finditer(r'<script[^>]*type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
                         text, re.S | re.I):
        try:
            data = json.loads(m.group(1))
        except Exception:
            continue
        items = data if isinstance(data, list) else [data]
        for it in items:
            if not isinstance(it, dict):
                continue
            graph = it.get("@graph") if isinstance(it.get("@graph"), list) else [it]
            for node in graph:
                if not isinstance(node, dict):
                    continue
                if node.get("@type") == "ItemList":
                    saw_itemlist = True
                if node.get("@type") == "Product":
                    saw_product = True
                    offers = node.get("offers") or {}
                    if isinstance(offers, list):
                        offers = offers[0] if offers else {}
                    av = str(offers.get("availability", ""))
                    if "InStock" in av:
                        in_stock = True
                    elif "OutOfStock" in av:
                        in_stock = False
    if saw_itemlist and not saw_product:
        return None, None, None  # category page: no number may be read
    if price is not None and in_stock is None:
        in_stock = not re.search(r'out of stock|غير متوفر|نفدت الكمية', text, re.I)
    if old_price is not None and price is not None:
        if not old_price_credible(price, old_price):
            old_price = None
    return price, old_price, in_stock

def anomaly(old, new):
    """A jump that must not be written without a second live check."""
    if not isinstance(old, (int, float)) or not isinstance(new, (int, float)) or old <= 0:
        return False
    if new < 300 and old > 1000:
        return True
    return abs(new - old) / old >= 0.4

def is_tracked(r):
    s_ = r.get("store"); aff = r.get("affiliate_url") or ""
    if s_ == "amazon":
        return False  # tag=ishtryemta-21 button only; Amazon price never
        # enters lowest/verdict/badge/alerts (owner rule 2026-12-17)
    if s_ == "jumia":
        return aff.startswith("https://jmia.io/")
    if s_ == "noon":
        return "utm_medium=AFF5ba6fa48ec76" in aff
    if s_ == "aliexpress":
        return aff.startswith("https://rzekl.com/")
    # The three Admitad fashion feeds (2026-12-21): each campaign has its own
    # network short domain, and these rows are tracked-only - the same test
    # build.py uses, so the refresh and the page agree on what a tracked price is.
    if s_ == "stylewe":
        return aff.startswith("https://codeaven.com/")
    if s_ == "justfashionnow":
        return aff.startswith("https://rzekl.com/")
    if s_ == "noracora":
        return aff.startswith("https://qwpeg.com/")
    return False  # raneen/sharafdg/carrefour: info-only, never the lowest

def lowest_fresh(p):
    fresh = [r.get("price") for r in p.get("retailers", [])
             if not r.get("stale") and not r.get("unavailable")
             and r.get("in_stock", True)
             and not r.get("broken") and is_tracked(r)
             and usable_price(r.get("price"))]
    return min(fresh) if fresh else None

def recompute_verdict(p, history):
    """Apply the documented rules. Returns True if verdict/reason changed."""
    hist = history.get(p["id"], [])
    prev_low = latest_history_low(hist)
    cur_low = lowest_fresh(p)
    if cur_low is None:
        return False
    changed = False
    # Rule 3: stale price far below current lowest -> wait
    stale_lows = [(r.get("price"), r.get("store")) for r in p.get("retailers", [])
                  if r.get("stale") and not r.get("unavailable")
                  and usable_price(r.get("price")) and r.get("store")]
    for sp, store in stale_lows:
        if sp < cur_low * 0.8:
            low_store = next((STORE_LABELS.get(r.get("store"), r.get("store"))
                              for r in p.get("retailers", [])
                              if not r.get("stale") and not r.get("unavailable")
                              and usable_price(r.get("price"))
                              and r.get("price") == cur_low and r.get("store")), "")
            new_reason = (f"فرق كبير بين آخر سعر على {STORE_LABELS.get(store, store)} ({money(sp)}) "
                          f"وسعر {low_store} الحالي ({money(cur_low)}) — راجع {STORE_LABELS.get(store, store)} قبل ما تشتري")
            if p["verdict"] != "wait" or p["verdict_reason"] != new_reason:
                p["verdict"], p["verdict_reason"] = "wait", new_reason
                changed = True
            return changed
    # What the card currently tells a shopper is its cheapest price. The history
    # row for today is appended before this runs, so prev_low can already equal
    # cur_low and no rule would ever fire on the move that just happened. When
    # the sentence quotes a different number, that number is the price the card
    # was showing, so compare against it.
    shown = reason_price(p)
    if shown is not None and abs(shown - cur_low) > 0.005:
        prev_low = shown
    if prev_low is not None and prev_low != cur_low:
        if cur_low > prev_low * 1.05:
            new_reason = f"السعر طلع من {money(prev_low)} لـ {money(cur_low)} — استنى نزول"
            if p["verdict"] != "wait" or p["verdict_reason"] != new_reason:
                p["verdict"], p["verdict_reason"] = "wait", new_reason
                p["drop"] = False
                changed = True
        elif cur_low < prev_low:
            # OWNER RULE 2026-12-21 (evening): a few pounds off a five-thousand
            # pound item is not a saving, so it is not called one. Same bar as
            # build.py's cross-store claim: 100 EGP and 3%.
            _gap = prev_low - cur_low
            if drop_is_real(prev_low, cur_low):
                new_reason = f"نزل من {money(prev_low)} لـ {money(cur_low)} — وفّرت {money(_gap)} جنيه"
            else:
                new_reason = (f"نزل من {money(prev_low)} لـ {money(cur_low)} — نزول بسيط، "
                              "مش فرق يستاهل تغيّر قرارك")
            if p["verdict"] != "buy" or p["verdict_reason"] != new_reason:
                p["verdict"], p["verdict_reason"] = "buy", new_reason
                p["drop"] = True
                changed = True
    # Whether a rule fired or not, the sentence must not keep a number that is
    # no longer the price.
    if set_reason_price(p, cur_low):
        changed = True
    return changed

# ---- price-drop notifications (Web Push) ----------------------------------
# After a refresh, tell the browsers that follow a product that its lowest price
# fell. The sender is the site's Worker (/notify); this script only calls it.
# Rules (owner, 2026-12-19):
#   * a real drop only — never a rise, never an unchanged price;
#   * never twice for the same drop (the history entry appended in this run is
#     the marker: an entry is appended only when the lowest actually moved);
#   * a failed notification must never break the refresh.
NOTIFY_URL = os.environ.get("ISHTRYEMTA_NOTIFY_URL",
                            "https://ishtryemta-live.ishtryemta.workers.dev/notify")
PRODUCT_URL = "https://ishtryemta.com/products/{id}.html"


def short_name(name, limit=34):
    """Product name trimmed for a lock-screen line, cut on a word boundary."""
    n = str(name or "").split("—")[0].strip()
    if len(n) <= limit:
        return n
    cut = n[:limit].rsplit(" ", 1)[0] or n[:limit]
    return cut.rstrip(" ،-") + "…"


# Owner rule 2026-12-21 (evening): a drop is only worth telling someone about,
# and only called a saving, when it clears 100 EGP and 3% — the same bar the
# site uses for a cross-store claim. Keep in sync with build.SAVE_MIN_EGP/PCT.
SAVE_MIN_EGP = 100
SAVE_MIN_PCT = 3.0


def drop_is_real(prev_low, new_low):
    try:
        gap = float(prev_low) - float(new_low)
        base = float(prev_low)
    except (TypeError, ValueError):
        return False
    return base > 0 and gap >= SAVE_MIN_EGP and (gap / base) * 100 >= SAVE_MIN_PCT


def notify_drops(dropped):
    """POST every drop of this run to the Worker in one call. Never raises."""
    if not dropped:
        return {"skipped": "no_drop"}
    token = (os.environ.get("NOTIFY_TOKEN") or "").strip()
    if not token:
        print(f"notify: NOTIFY_TOKEN not set — {len(dropped)} drop(s) not sent")
        return {"skipped": "no_token", "drops": len(dropped)}
    real = [(p, prev_low, new_low) for p, prev_low, new_low in dropped
            if drop_is_real(prev_low, new_low)]
    if not real:
        print(f"notify: {len(dropped)} drop(s) below the 100 EGP / 3% bar — not sent")
        return {"skipped": "below_threshold", "drops": len(dropped)}
    items = [{
        "productId": p["id"],
        "title": "نزل سعر " + short_name(p.get("name", p["id"])),
        "body": f"من {fmt(prev_low)} لـ {fmt(new_low)} جنيه — أقل سعر دلوقتي",
        "url": PRODUCT_URL.format(id=p["id"]),
    } for p, prev_low, new_low in real]
    req = urllib.request.Request(
        NOTIFY_URL,
        data=json.dumps({"items": items}, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json", "User-Agent": JUMIA_UA["User-Agent"], "Authorization": "Bearer " + token},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            body = r.read().decode("utf-8", "replace")[:200]
        print(f"notify: {len(items)} drop(s) sent — {body}")
        # fmt 2 = RFC 8291 payloads. Anything else means the Worker is running a
        # sender whose pushes the phone will drop without a trace (2026-12-19).
        try:
            fmt = json.loads(body).get("fmt")
        except Exception:
            fmt = None
        if fmt != 2:
            print(f"notify: WARNING worker reports payload format {fmt!r}, expected 2 — "
                  "pushes may be accepted by FCM and never shown")
        return {"ok": True, "drops": len(items), "fmt": fmt, "response": body}
    except Exception as e:  # never let a notification problem stop the refresh
        print(f"notify: failed ({str(e)[:120]}) — prices still written")
        return {"ok": False, "drops": len(items), "error": str(e)[:200]}


def main():
    no_build = "--no-build" in sys.argv
    with open(DATA, encoding="utf-8") as f:
        data = json.load(f)
    history = {}
    if os.path.exists(HISTORY):
        with open(HISTORY, encoding="utf-8") as f:
            history = json.load(f)

    report = {"date": TODAY, "checked": 0, "updated": 0, "blocked": 0,
              "no_price": 0, "errors": 0, "verdict_changes": 0,
              "needs_browser_check": [], "unavailable_count": 0,
              "unavailable_products": [], "details": []}
    report["slice_unusable_price_records"] = count_unusable_price_records(
        data.get("products", []))
    # Most runs pass the full catalogue as products.json. A slice runner that
    # loads only selected products can name the untouched full catalogue here.
    catalogue_path = os.environ.get("ISHTRYEMTA_CATALOGUE_DATA")
    catalogue_count = report["slice_unusable_price_records"]
    if catalogue_path:
        if os.path.exists(catalogue_path):
            try:
                with open(catalogue_path, encoding="utf-8") as f:
                    catalogue_data = json.load(f)
                catalogue_count = count_unusable_price_records(
                    catalogue_data.get("products", []))
            except Exception:
                catalogue_count = None
                report["catalogue_count_read_failed"] = True
        else:
            catalogue_count = None
            report["catalogue_count_read_failed"] = True
    report["catalogue_unusable_price_records"] = catalogue_count
    report["unusable_price_records_outside_slice"] = (
        max(0, catalogue_count - report["slice_unusable_price_records"])
        if catalogue_count is not None else None)
    # Keep the old field as a compatibility alias for the selected slice.
    report["skipped_unusable_price_records"] = report["slice_unusable_price_records"]
    report["skipped_unusable_history_records"] = count_unusable_history(
        history, [p.get("id") for p in data.get("products", []) if p.get("id") is not None])
    # Stored struck-through prices that fail the rule are removed before
    # anything else runs, so the file written at the end carries only credible
    # ones. Visible in the report: a silent cleanup is indistinguishable from a
    # bug that dropped a real discount.
    removed_old_prices = sanitize_old_prices(data)
    report["old_price_sanitizer"] = {
        "nulled_count": len(removed_old_prices),
        "rule": "price < old_price <= 2.5 * price, and not a rounded placeholder "
                "(old_price >= 100000, divisible by 10000, >= 1.8 * price)",
        "products": removed_old_prices}
    changed_ids = set()

    # Fetch all retailer URLs in parallel (8 workers), then apply results in order.
    jobs = []
    for p in data["products"]:
        for r in p["retailers"]:
            # Dollar-priced rows (Noracora/Stylewe/Justfashionnow, 2026-12-21):
            # the stored price is an EGP figure converted at a stated rate, so
            # the refresh must never overwrite it with the dollar figure the
            # store serves. Skipped, not refreshed.
            if r.get("currency") and r.get("currency") != "EGP":
                continue
            if r.get("url"):
                jobs.append((p, r))
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        fetched = list(pool.map(lambda jr: (jr[0], jr[1], fetch_price(jr[1]["url"])), jobs))
    # Repeated-placeholder guard (2026-12-17 audit: 8,350 read for eight
    # unrelated products off generic pages). The same exact price for >=5
    # distinct products in one run, differing from the stored price for
    # most of them, is a generic-page figure, not five real prices:
    # reject those reads (stale only, no price/date written).
    from collections import Counter, defaultdict
    ok_prices = Counter(price for _, _, (st, price, _, _) in fetched
                        if st == "ok" and price is not None)
    placeholder_prices = set()
    for price, count in ok_prices.items():
        if count >= 5:
            rows = [(p, r) for p, r, (st, pr, _, _) in fetched
                    if st == "ok" and pr == price]
            if len({p["id"] for p, _ in rows}) >= 5 and \
                    sum(1 for _, r in rows if r.get("price") != price) >= 3:
                placeholder_prices.add(price)
    if placeholder_prices:
        fetched = [(p, r, ("placeholder_repeat", None, None, None)
                    if st == "ok" and price in placeholder_prices
                    else (st, price, old_price, in_stock))
                   for p, r, (st, price, old_price, in_stock) in fetched]
    for p, r, (status, price, old_price, in_stock) in fetched:
        report["checked"] += 1
        if (r.get("last_checked") or "") > TODAY:
            continue  # never overwrite a newer check with an older run
        detail = {"product": p["id"], "store": r["store"], "status": status}
        if status in ("redirect_category", "unavailable_no_price") and r.get("store") != "amazon":
            # Not a product-price page: keep the old value for review only.
            r["unavailable"] = True
            r["stale"] = False
            detail["status"] = "unavailable"
            detail["reason"] = status
            report["unavailable_count"] += 1
            report["unavailable_products"].append(
                {"product": p["id"], "store": r.get("store"), "reason": status})
            report["needs_browser_check"].append(f"{p['id']}:{r['store']}")
            changed_ids.add(p["id"])
        elif status in ("redirect_category", "unavailable_no_price") and r.get("store") == "amazon":
            detail["status"] = "unpriced_info_only"
        elif status == "ok" and in_stock is False:
            # Out of stock: flag it, never write a price for it.
            r.pop("unavailable", None)
            r["in_stock"] = False
            r["stale"] = False
            r["last_checked"] = TODAY
            changed_ids.add(p["id"])
        elif status == "ok" and anomaly(r.get("price"), price):
            # >=40% jump / implausibly cheap: reject, mark stale, keep price.
            r.pop("unavailable", None)
            detail["status"] = "anomaly_rejected"
            detail["old_price"] = r["price"]
            detail["rejected_price"] = price
            r["stale"] = True
            report["needs_browser_check"].append(f"{p['id']}:{r['store']}")
            changed_ids.add(p["id"])
        elif status == "ok":
            r.pop("unavailable", None)
            if price != r["price"]:
                detail["old_price"] = r["price"]
                detail["new_price"] = price
                report["updated"] += 1
            r["price"] = price
            if old_price is None:
                r.pop("old_price", None)
            else:
                r["old_price"] = old_price
            r["stale"] = False
            r["last_checked"] = TODAY
            if in_stock is not None:
                r["in_stock"] = in_stock
            changed_ids.add(p["id"])
        elif status in ("blocked", "no_price", "error", "placeholder_repeat"):
            # Transient failure leaves the old price stale; a known unavailable
            # row keeps that stronger status until a valid product read.
            if not r.get("unavailable"):
                r["stale"] = True
            changed_ids.add(p["id"])
            if status == "blocked":
                report["blocked"] += 1
            elif status == "no_price":
                report["no_price"] += 1
            else:
                report["errors"] += 1
            report["needs_browser_check"].append(f"{p['id']}:{r['store']}")
        report["details"].append(detail)

    # history: append a snapshot for products whose lowest changed (or first run)
    dropped = []  # (product, previous lowest, new lowest) — real drops this run only
    for p in data["products"]:
        cur_low = lowest_fresh(p)
        if cur_low is None:
            continue
        if p["id"] not in history:
            hist = []
            history[p["id"]] = hist
        else:
            hist = history[p["id"]]
            if not isinstance(hist, list):
                continue  # malformed history container: counted above, never overwrite it
        prev_low = latest_history_low(hist)
        last_entry_valid = bool(hist and isinstance(hist[-1], dict)
                                and usable_price(hist[-1].get("lowest")))
        if cur_low is not None and (not last_entry_valid or hist[-1]["lowest"] != cur_low):
            hist.append({"date": TODAY, "lowest": cur_low})
            if prev_low is not None and cur_low < prev_low:
                dropped.append((p, prev_low, cur_low))
        if p["id"] in changed_ids:
            if recompute_verdict(p, history):
                report["verdict_changes"] += 1

    # Every card's sentence must quote today's price, whether or not this run
    # touched that product. A reason is prose with a price baked in, and one
    # that keeps a stale number tells a shopper something untrue on a live page.
    synced = 0
    for p in data["products"]:
        cur = lowest_fresh(p)
        if cur is not None and set_reason_price(p, cur):
            synced += 1
    report["reason_price_syncs"] = synced

    data["meta"]["updated"] = TODAY
    with open(DATA, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    with open(HISTORY, "w", encoding="utf-8") as f:
        json.dump(history, f, ensure_ascii=False, indent=2)
    # Notify after the prices and history are safely on disk, so a notification
    # failure can never cost us a refresh, and a retry cannot re-send the same drop.
    report["notify"] = notify_drops(dropped)
    with open(REPORT, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)

    print(f"checked={report['checked']} updated={report['updated']} "
          f"blocked={report['blocked']} no_price={report['no_price']} "
          f"errors={report['errors']} verdict_changes={report['verdict_changes']} "
          f"old_prices_nulled={report['old_price_sanitizer']['nulled_count']}")
    if report["needs_browser_check"]:
        print("needs browser check:", ", ".join(report["needs_browser_check"][:20]))
    if not no_build:
        subprocess.run([sys.executable, os.path.join(HERE, "build.py")], check=True)

if __name__ == "__main__":
    main()
