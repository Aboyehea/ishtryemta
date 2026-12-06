#!/usr/bin/env python3
"""
top20.py — «ذكاء الطلب والأفلييت» — اشتري إمتى

يقرأ تجميعات الطلب من GET /stats (العامل) أو من ملف JSON محلي، ويربطها
بـ products.json، ويولّد:
  - top20.json            : قائمة أفضل 20 منتجًا حسب الطلب + من يحتاج رابطًا
  - TOP20_REPORT_<date>.txt : تقرير يومي نصي بالعربية

معادلة الطلب (نفس المعادلة في stats.html — غيّر الثوابت هنا وهناك معًا):
    score = shown + 2 * views + 3 * clicks
    shown  = مرات ظهور المنتج في نتائج بحث
    views  = فتحات صفحة المنتج
    clicks = ضغطات الشراء على المنتج (أي متجر)

قاعدة «له رابط أفلييت» هي نفس is_tracked() في build.py:
    جوميا : affiliate_url يبدأ بـ https://jmia.io/
    نون   : affiliate_url يحتوي utm_medium=AFF5ba6fa48ec76
    أمازون: مستبعد تمامًا (غير موثّق — UNVERIFIED_STORES في build.py)

الاستخدام:
    python3 top20.py --stats-url "https://ishtryemta-live.ishtryemta.workers.dev/stats?days=1"
    python3 top20.py --stats-file stats.json
    python3 top20.py --stats-file stats.json --products ../store/products.json --out-dir out

لا يُجدوَل ولا يُفعَّل الآن — مصمم ليعمل لاحقًا كمهمة مجدولة يدويًا أو
من كرون بعد موافقة المالك. لا يكتب شيئًا في مجلد المتجر الحي أبدًا؛
المخرجات تذهب إلى --out-dir فقط (الافتراضي: المجلد الحالي).
المكتبة القياسية فقط — بلا أي اعتماديات.
"""

import argparse
import json
import sys
import urllib.request
from collections import defaultdict
from datetime import datetime, timezone

# --- ثوابت معادلة الطلب (طابقها مع stats.html) ---
W_SHOWN = 1
W_VIEWS = 2
W_CLICKS = 3
TOP_N = 20

NOON_UTM = "utm_medium=AFF5ba6fa48ec76"
JMIA_PREFIX = "https://jmia.io/"
AMAZON_TAG = "tag=ishtryemta-20"


def is_tracked(retailer):
    """نفس is_tracked() في build.py — رابط شراء متتبَّع أم لا."""
    aff = (retailer or {}).get("affiliate_url") or ""
    store = (retailer or {}).get("store")
    if not aff:
        return False
    if store == "jumia":
        return aff.startswith(JMIA_PREFIX)
    if store == "noon":
        return NOON_UTM in aff
    if store == "amazon":
        return AMAZON_TAG in aff
    return True


def has_tracked_link(product):
    """هل للمنتج رابط أفلييت مجهز؟ أمازون مستبعد (غير موثّق)."""
    return any(
        r.get("store") != "amazon" and is_tracked(r)
        for r in (product or {}).get("retailers") or []
    )


def lowest_tracked_price(product):
    prices = []
    for r in (product or {}).get("retailers") or []:
        if r.get("store") == "amazon":
            continue
        if is_tracked(r) and isinstance(r.get("price"), (int, float)):
            prices.append(r["price"])
    return min(prices) if prices else None


def fetch_stats(args):
    if args.stats_url:
        req = urllib.request.Request(args.stats_url, headers={"Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read().decode("utf-8"))
    with open(args.stats_file, encoding="utf-8") as f:
        return json.load(f)


def build_ranking(stats, products):
    """يدمج /stats مع الكتالوج ويعيد (ranked, needs_link, totals)."""
    by_id = {p["id"]: p for p in products}
    agg = defaultdict(lambda: {"shown": 0, "views": 0, "clicks": 0})

    for pid, s in (stats.get("topShown") or {}).items():
        agg[pid]["shown"] += (s or {}).get("n", 0) or 0
    for pid, n in (stats.get("topViews") or {}).items():
        agg[pid]["views"] += n or 0
    for key, n in (stats.get("topClicksProduct") or {}).items():
        # المفتاح "store:slug"
        if ":" not in key:
            continue
        pid = key.split(":", 1)[1]
        if pid:
            agg[pid]["clicks"] += n or 0

    ranked = []
    for pid, d in agg.items():
        score = W_SHOWN * d["shown"] + W_VIEWS * d["views"] + W_CLICKS * d["clicks"]
        p = by_id.get(pid)
        tracked = has_tracked_link(p) if p else False
        ranked.append({
            "id": pid,
            "name": p["name"] if p else pid,
            "in_catalog": p is not None,
            "score": score,
            "shown": d["shown"],
            "views": d["views"],
            "clicks": d["clicks"],
            "hasTrackedLink": tracked,
            "verdict": (p or {}).get("verdict"),
            "lowestTrackedPrice": lowest_tracked_price(p) if p else None,
        })
    ranked.sort(key=lambda r: (-r["score"], r["id"]))
    for i, r in enumerate(ranked, 1):
        r["rank"] = i

    needs_link = [r for r in ranked if not r["hasTrackedLink"]]
    return ranked, needs_link, stats.get("totals") or {}


def write_report(path, date_str, days, ranked, needs_link, totals):
    lines = []
    lines.append("تقرير الطلب والأفلييت اليومي — اشتري إمتى")
    lines.append("التاريخ: " + date_str + "  |  النافذة: آخر " + str(days) + " يوم")
    lines.append("=" * 60)
    lines.append("")
    lines.append("الإجماليات في النافذة:")
    lines.append("  عمليات بحث: " + str(totals.get("searchEvents", 0)))
    cs = totals.get("clicksStore") or {}
    lines.append("  ضغطات شراء: نون " + str(cs.get("noon", 0)) +
                 " | جوميا " + str(cs.get("jumia", 0)) +
                 " | أمازون " + str(cs.get("amazon", 0)))
    lines.append("  فتحات صفحات منتجات: " + str(totals.get("views", 0)))
    ls = totals.get("linkSearch") or {}
    lines.append("  بحث بالرابط: " + str(
        (ls.get("noon", 0) + ls.get("jumia", 0) + ls.get("amazon", 0))))
    lines.append("")
    if not ranked:
        lines.append("لا توجد بيانات بعد — لم تُسجَّل أي أحداث في هذه النافذة.")
        lines.append("النظام يبدأ التسجيل من أول زيارة بعد تفعيله.")
    else:
        lines.append("أفضل " + str(min(TOP_N, len(ranked))) + " منتجًا حسب الطلب:")
        lines.append("-" * 60)
        for r in ranked[:TOP_N]:
            link = "رابط جاهز" if r["hasTrackedLink"] else "بلا رابط"
            price = (" | أقل سعر متتبَّع: " + str(r["lowestTrackedPrice"]) + " ج.م."
                     if r["lowestTrackedPrice"] is not None else "")
            lines.append(
                f"{r['rank']:>2}. {r['name']}  [نقاط {r['score']} | ظهور {r['shown']} | "
                f"فتحات {r['views']} | ضغطات {r['clicks']}] — {link}{price}"
            )
        lines.append("")
        lines.append("يستحقون توليد روابط أفلييت (طلب مرتفع بلا رابط):")
        lines.append("-" * 60)
        if not needs_link:
            lines.append("لا يوجد — كل المنتجات المطلوبة لها روابط جاهزة.")
        else:
            for r in needs_link[:TOP_N]:
                where = "غير موجود في الكتالوج" if not r["in_catalog"] else "في الكتالوج"
                lines.append(
                    f"{r['rank']:>2}. {r['name']}  [نقاط {r['score']}] — {where}"
                )
    lines.append("")
    lines.append("معادلة الطلب: النقاط = الظهور + 2×الفتحات + 3×الضغطات.")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def main():
    ap = argparse.ArgumentParser(description="أفضل 20 منتجًا حسب الطلب — اشتري إمتى")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--stats-url", help="رابط GET /stats (مثال: .../stats?days=1)")
    g.add_argument("--stats-file", help="ملف JSON محلي فيه رد /stats")
    ap.add_argument("--products", default="../store/products.json",
                    help="مسار products.json (الافتراضي: ../store/products.json)")
    ap.add_argument("--days", type=int, default=1,
                    help="عدد الأيام في التقرير (الافتراضي: 1 — يومي)")
    ap.add_argument("--out-dir", default=".",
                    help="مجلد المخرجات (الافتراضي: المجلد الحالي)")
    args = ap.parse_args()

    try:
        stats = fetch_stats(args)
    except Exception as e:
        print("خطأ في قراءة الإحصائيات: " + str(e), file=sys.stderr)
        return 1
    try:
        with open(args.products, encoding="utf-8") as f:
            catalog = json.load(f)
        products = catalog.get("products") or []
    except Exception as e:
        print("خطأ في قراءة products.json: " + str(e), file=sys.stderr)
        return 1

    ranked, needs_link, totals = build_ranking(stats, products)

    date_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    import os
    os.makedirs(args.out_dir, exist_ok=True)

    top20 = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "days": args.days,
        "note": "لا توجد بيانات بعد" if not ranked else "",
        "top20": ranked[:TOP_N],
        "needsLink": needs_link[:TOP_N],
        "totals": totals,
    }
    with open(os.path.join(args.out_dir, "top20.json"), "w", encoding="utf-8") as f:
        json.dump(top20, f, ensure_ascii=False, indent=2)

    report_path = os.path.join(args.out_dir, "TOP20_REPORT_" + date_str + ".txt")
    write_report(report_path, date_str, args.days, ranked, needs_link, totals)

    print("top20.json: " + str(len(ranked[:TOP_N])) + " منتجًا")
    print("يحتاجون روابط: " + str(len(needs_link[:TOP_N])))
    print("التقرير: " + report_path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
