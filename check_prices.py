#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
check_prices.py — يفحص أسعار المتجر دوريًا ويحدّث products.json ثم يعيد بناء index.html.

كيف يعمل:
1. يقرأ products.json و price_history.json.
2. لكل سعر متجر له رابط (url): يحاول جلبه مباشرة بـ HTTP (urllib + User-Agent متصفح).
   - يقرأ السعر من JSON-LD (<script type="application/ld+json"> @type Product -> offers.price)
     أو من Open Graph (product:price:amount)، والتوفر من offers.availability.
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
import json, os, re, subprocess, sys, urllib.request, urllib.error
from concurrent.futures import ThreadPoolExecutor
from datetime import date

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "products.json")
HISTORY = os.path.join(HERE, "price_history.json")
REPORT = os.path.join(HERE, "check_report.json")

UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36"}
TIMEOUT = 10
MAX_WORKERS = 8
TODAY = date.today().isoformat()

BLOCK_MARKERS = ("captcha", "just a moment", "access denied", "attention required",
                 "verify you are human", "are you a robot", "cloudflare")

def fmt(n):
    return f"{n:,}".replace(",", ",")

STORE_LABELS = {"jumia": "جوميا", "amazon": "أمازون", "noon": "نون",
                "raneen": "رنين", "aliexpress": "علي إكسبريس"}

def fetch_price(url):
    """Returns (status, price_or_None, in_stock_or_None).
    status: ok | blocked | error | no_price"""
    req = urllib.request.Request(url, headers=UA)
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            if resp.status != 200:
                return ("blocked", None, None)
            raw = resp.read()
    except urllib.error.HTTPError as e:
        return ("blocked", None, None)
    except Exception:
        return ("blocked", None, None)
    try:
        text = raw.decode("utf-8", errors="ignore")
    except Exception:
        return ("error", None, None)
    low = text.lower()
    if len(text) < 5000 or any(m in low for m in BLOCK_MARKERS):
        return ("blocked", None, None)
    price, in_stock = parse_price(text)
    if price is None:
        return ("no_price", None, None)
    return ("ok", price, in_stock)

def parse_price(text):
    """Extract price + availability from JSON-LD Product offers, else OG meta."""
    price, in_stock = None, None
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
            if it.get("@type") == "Product":
                offers = it.get("offers") or {}
                if isinstance(offers, list):
                    offers = offers[0] if offers else {}
                p = offers.get("price")
                if p is not None:
                    try:
                        price = int(float(str(p).replace(",", "")))
                    except ValueError:
                        pass
                av = str(offers.get("availability", ""))
                if "InStock" in av or "instock" in av.lower():
                    in_stock = True
                elif "OutOfStock" in av:
                    in_stock = False
                if price is not None:
                    return price, in_stock
    m = re.search(r'<meta[^>]*property=["\']product:price:amount["\'][^>]*content=["\']([\d.,]+)["\']',
                  text, re.I)
    if not m:
        m = re.search(r'<meta[^>]*content=["\']([\d.,]+)["\'][^>]*property=["\']product:price:amount["\']',
                      text, re.I)
    if m:
        try:
            price = int(float(m.group(1).replace(",", "")))
        except ValueError:
            price = None
    if price is not None:
        if re.search(r'out of stock|غير متوفر|نفدت الكمية', text, re.I):
            in_stock = False
        else:
            in_stock = True
    return price, in_stock

def lowest_fresh(p):
    fresh = [r["price"] for r in p["retailers"]
             if not r.get("stale") and r.get("in_stock", True)]
    return min(fresh) if fresh else None

def recompute_verdict(p, history):
    """Apply the documented rules. Returns True if verdict/reason changed."""
    hist = history.get(p["id"], [])
    prev_low = hist[-1]["lowest"] if hist else None
    cur_low = lowest_fresh(p)
    if cur_low is None:
        return False
    changed = False
    # Rule 3: stale price far below current lowest -> wait
    stale_lows = [(r["price"], r["store"]) for r in p["retailers"] if r.get("stale")]
    for sp, store in stale_lows:
        if sp < cur_low * 0.8:
            low_store = next((STORE_LABELS.get(r["store"], r["store"]) for r in p["retailers"]
                              if not r.get("stale") and r["price"] == cur_low), "")
            new_reason = (f"فرق كبير بين آخر سعر على {STORE_LABELS.get(store, store)} ({fmt(sp)}) "
                          f"وسعر {low_store} الحالي ({fmt(cur_low)}) — راجع {STORE_LABELS.get(store, store)} قبل ما تشتري")
            if p["verdict"] != "wait" or p["verdict_reason"] != new_reason:
                p["verdict"], p["verdict_reason"] = "wait", new_reason
                changed = True
            return changed
    if prev_low is not None and prev_low != cur_low:
        if cur_low > prev_low * 1.05:
            new_reason = f"السعر طلع من {fmt(prev_low)} لـ {fmt(cur_low)} — استنى نزول"
            if p["verdict"] != "wait" or p["verdict_reason"] != new_reason:
                p["verdict"], p["verdict_reason"] = "wait", new_reason
                p["drop"] = False
                changed = True
        elif cur_low < prev_low:
            new_reason = f"نزل من {fmt(prev_low)} لـ {fmt(cur_low)} — وفّرت {fmt(prev_low - cur_low)} جنيه"
            if p["verdict"] != "buy" or p["verdict_reason"] != new_reason:
                p["verdict"], p["verdict_reason"] = "buy", new_reason
                p["drop"] = True
                changed = True
    return changed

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
              "needs_browser_check": [], "details": []}
    changed_ids = set()

    # Fetch all retailer URLs in parallel (8 workers), then apply results in order.
    jobs = []
    for p in data["products"]:
        for r in p["retailers"]:
            if r.get("url"):
                jobs.append((p, r))
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        fetched = list(pool.map(lambda jr: (jr[0], jr[1], fetch_price(jr[1]["url"])), jobs))
    for p, r, (status, price, in_stock) in fetched:
        report["checked"] += 1
        detail = {"product": p["id"], "store": r["store"], "status": status}
        if status == "ok":
            if price != r["price"]:
                detail["old_price"] = r["price"]
                detail["new_price"] = price
                r["price"] = price
                r["stale"] = False
                r["last_checked"] = TODAY
                report["updated"] += 1
                changed_ids.add(p["id"])
            else:
                r["last_checked"] = TODAY
                if r.get("stale"):
                    r["stale"] = False
                    changed_ids.add(p["id"])
            if in_stock is not None:
                r["in_stock"] = in_stock
        elif status == "blocked":
            report["blocked"] += 1
            report["needs_browser_check"].append(f"{p['id']}:{r['store']}")
        elif status == "no_price":
            report["no_price"] += 1
            report["needs_browser_check"].append(f"{p['id']}:{r['store']}")
        else:
            report["errors"] += 1
        report["details"].append(detail)

    # history: append a snapshot for products whose lowest changed (or first run)
    for p in data["products"]:
        cur_low = lowest_fresh(p)
        if cur_low is None:
            continue
        hist = history.setdefault(p["id"], [])
        if not hist or hist[-1]["lowest"] != cur_low:
            hist.append({"date": TODAY, "lowest": cur_low})
            if p["id"] in changed_ids or not hist[:-1]:
                pass
        if p["id"] in changed_ids:
            if recompute_verdict(p, history):
                report["verdict_changes"] += 1

    data["meta"]["updated"] = TODAY
    with open(DATA, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    with open(HISTORY, "w", encoding="utf-8") as f:
        json.dump(history, f, ensure_ascii=False, indent=2)
    with open(REPORT, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)

    print(f"checked={report['checked']} updated={report['updated']} "
          f"blocked={report['blocked']} no_price={report['no_price']} "
          f"errors={report['errors']} verdict_changes={report['verdict_changes']}")
    if report["needs_browser_check"]:
        print("needs browser check:", ", ".join(report["needs_browser_check"][:20]))
    if not no_build:
        subprocess.run([sys.executable, os.path.join(HERE, "build.py")], check=True)

if __name__ == "__main__":
    main()
