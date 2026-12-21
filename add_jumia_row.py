#!/usr/bin/env python3
"""add_jumia_row.py — turn a single-store product into a real comparison.

The owner's point (2026-12-21): a product that sits in one store is not what a
comparison site is for. 548 products are Noon-only. This script adds a Jumia
retailer row to one of them, so the page shows the cheapest and the most
expensive instead of a single price.

It does not search, and it does not guess. You hand it the Jumia listing you
have already confirmed is the SAME MODEL - same model number, not a similar
title - together with the tracked jmia.io link and the live price you read on
that page. If the model cannot be confirmed, do not call this: leave the
product single-store.

Usage:
    python3 add_jumia_row.py --id samsung-galaxy-a56-5g-8gb-128gb-graphite \\
        --sku GE810MT0T2ZOINAFAMZ \\
        --url https://www.jumia.com.eg/ar/samsung-galaxy-a56-5g-...-mpg1234567.html \\
        --link https://jmia.io/1hUzHuf \\
        --price 24999 [--dry-run]

Then run build.py and push. The verdict is recomputed through
check_prices.recompute_verdict, so the sentence and the badge stay the site's
own, and the product's compare / stores_priced / stores_tracked markers are
refreshed.
"""
import argparse
import datetime
import json
import os
import sys

import check_prices as cp

HERE = os.path.dirname(os.path.abspath(__file__))
TRACK = {"jumia", "noon", "aliexpress", "stylewe", "justfashionnow", "noracora"}


def usable(r):
    price = r.get("price")
    return (isinstance(price, (int, float)) and price > 0
            and not r.get("stale") and not r.get("unavailable")
            and r.get("in_stock", True) and r.get("store") != "amazon")


def remark(p):
    stores = {r["store"] for r in p["retailers"] if usable(r)}
    p["stores_priced"] = len(stores)
    p["stores_tracked"] = len(stores & TRACK)
    p["compare"] = p["stores_tracked"] >= 2


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--id", required=True, help="product id in products.json")
    ap.add_argument("--sku", required=True, help="Jumia SKU of the confirmed listing")
    ap.add_argument("--url", required=True, help="Jumia product page URL")
    ap.add_argument("--link", required=True, help="tracked jmia.io link for that listing")
    ap.add_argument("--price", required=True, type=int, help="live price in EGP read on that page")
    ap.add_argument("--date", default=datetime.date.today().isoformat())
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    if not args.link.startswith("https://jmia.io/"):
        sys.exit("refusing: --link must be a tracked jmia.io link")
    if "jumia.com.eg" not in args.url:
        sys.exit("refusing: --url must be a Jumia product page")
    if args.price <= 0:
        sys.exit("refusing: --price must be a positive EGP figure")

    with open(cp.DATA, encoding="utf-8") as f:
        data = json.load(f)
    product = next((p for p in data["products"] if p["id"] == args.id), None)
    if product is None:
        sys.exit(f"no product {args.id}")
    if any(r.get("store") == "jumia" for r in product["retailers"]):
        sys.exit(f"{args.id} already has a Jumia row")
    if not product["retailers"]:
        sys.exit(f"{args.id} has no retailer rows at all")

    before = {r["store"]: r.get("price") for r in product["retailers"] if usable(r)}
    product["retailers"].append({
        "affiliate_url": args.link,
        "deep_link_todo": False,
        "in_stock": True,
        "last_checked": args.date,
        "price": args.price,
        "sku": args.sku,
        "stale": False,
        "store": "jumia",
        "url": args.url,
    })
    history = {}
    if os.path.exists(cp.HISTORY):
        with open(cp.HISTORY, encoding="utf-8") as f:
            history = json.load(f)
    low = cp.lowest_fresh(product)
    # No verdict is minted here. recompute_verdict reads a price MOVE, and a
    # cheaper store appearing is not a price move - it would print «نزل من
    # 13,299 لـ 12,999» about two different shops, which is a false statement on
    # a live page. A single-store product keeps its verdict (usually none) and
    # the page shows both prices, which is the whole point of the row.
    # A verdict earned on the old single-store series quotes that store's price.
    # Once a cheaper store is on the page that sentence is wrong (it would say
    # «نون أرخص سعر 12,999» about a 12,999 Jumia row), so the verdict is cleared
    # rather than patched: build.py then prints its own «no history yet» note
    # naming the store the page actually badges. A real verdict comes back with
    # the next price move, through the normal rules.
    cleared = None
    if product.get("verdict"):
        cleared = (product["verdict"], product.get("verdict_reason") or "")
        product["verdict"] = None
        product["verdict_reason"] = ""
    hist = history.get(product["id"])
    if isinstance(hist, list) and low is not None:
        last_valid = bool(hist and isinstance(hist[-1], dict)
                          and cp.usable_price(hist[-1].get("lowest")))
        if not last_valid or hist[-1]["lowest"] != low:
            hist.append({"date": args.date, "lowest": low})
    elif low is not None:
        history[product["id"]] = [{"date": args.date, "lowest": low}]
    remark(product)

    after = {r["store"]: r.get("price") for r in product["retailers"] if usable(r)}
    print(f"{product['id']}: {before} -> {after}")
    print(f"  compare: {product['compare']} (stores_priced {product['stores_priced']}, "
          f"tracked {product['stores_tracked']})")
    if cleared:
        print(f"  verdict cleared (was: {cleared[0]} — {cleared[1]})")
    print(f"  verdict now: {product['verdict']} — {product['verdict_reason']}")
    if not args.dry_run:
        with open(cp.DATA, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        with open(cp.HISTORY, "w", encoding="utf-8") as f:
            json.dump(history, f, ensure_ascii=False, indent=2)
    return 0


if __name__ == "__main__":
    sys.exit(main())
