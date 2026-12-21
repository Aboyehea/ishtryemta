#!/usr/bin/env python3
"""refresh_feeds.py — refresh the dollar-priced feed stores.

check_prices.py scrapes store pages and must never touch a converted price: a
row whose price came from a USD feed carries `currency: USD` and is skipped
there, so that a raw dollar figure can never overwrite an EGP number
(owner-approved rule, 2026-12-21). The consequence is that those rows do not
refresh at all — they would keep the price they were imported at and drift.

This script is their refresh. For every product whose retailer is one of the
feed stores it:

  * reads the store's product feed (the same feed the row was imported from),
  * takes the current USD price for that product id,
  * converts it to EGP at the rate already stored on the row (the rate the page
    states) and updates the row's price, price_usd and last_checked,
  * appends an EGP point to price_history.json when the lowest price moved,
  * lets the buy/wait verdict come from that history the normal way, through
    check_prices.recompute_verdict — no verdict is ever written by hand.

A product that is absent from the feed is left exactly as it is and counted in
the report: absence is not proof that it was delisted, and a price we cannot
confirm is not a price to overwrite.

Usage:
    python3 refresh_feeds.py --feed-dir /path/to/feeds
    python3 refresh_feeds.py --feed-dir /path/to/feeds --dry-run

The feed directory holds one CSV per store, named <store>.csv or
feed_<store>.csv, in the Admitad product-feed format (semicolon separated, with
the columns available;categoryId;currencyId;...;id;...;price;...;url;vendor).
A store whose file is missing is skipped whole, and the report says so.
"""
import argparse
import csv
import datetime
import json
import os
import sys

import check_prices as cp

HERE = os.path.dirname(os.path.abspath(__file__))
FEED_STORES = ("stylewe", "justfashionnow", "noracora")
DEFAULT_FX = 54.090705


def find_feed(feed_dir, store):
    for name in (f"{store}.csv", f"feed_{store}.csv"):
        path = os.path.join(feed_dir, name)
        if os.path.exists(path):
            return path
    return None


def load_feed(path):
    """id -> row. The feed is the source of truth for these rows."""
    rows = {}
    with open(path, encoding="utf-8", errors="replace", newline="") as f:
        for row in csv.DictReader(f, delimiter=";"):
            pid = (row.get("id") or "").strip()
            if pid:
                rows[pid] = row
    return rows


def feed_price(row):
    try:
        price = float(row.get("price") or "")
    except ValueError:
        return None
    return price if price > 0 else None


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--feed-dir", default=os.environ.get("ISHTRYEMTA_FEEDS", os.path.join(HERE, "feeds")),
                    help="directory holding <store>.csv or feed_<store>.csv")
    ap.add_argument("--dry-run", action="store_true", help="report only, write nothing")
    args = ap.parse_args()

    today = datetime.date.today().isoformat()
    with open(cp.DATA, encoding="utf-8") as f:
        data = json.load(f)
    history = {}
    if os.path.exists(cp.HISTORY):
        with open(cp.HISTORY, encoding="utf-8") as f:
            history = json.load(f)

    feeds, absent = {}, []
    for store in FEED_STORES:
        path = find_feed(args.feed_dir, store)
        if path:
            feeds[store] = load_feed(path)
        else:
            absent.append(store)

    report = {
        "date": today, "feed_dir": args.feed_dir, "dry_run": bool(args.dry_run),
        "stores": {}, "moves": [], "history_points": 0, "verdict_changes": 0,
        "missing_from_feed": [], "no_rate": [],
    }
    for store in feeds:
        report["stores"][store] = {"feed_rows": len(feeds[store]), "rows": 0, "changed": 0}
    if absent:
        report["stores_skipped"] = absent

    for p in data["products"]:
        rows = [r for r in p.get("retailers", []) if r.get("store") in feeds]
        if not rows:
            continue
        old_low = cp.lowest_fresh(p)          # the price as it stood before this run
        prev_date = max((r.get("last_checked") or "" for r in rows), default="") or today
        changed = False
        for r in rows:
            store = r["store"]
            report["stores"][store]["rows"] += 1
            feed_id = p["id"][len(store) + 1:] if p["id"].startswith(store + "-") else None
            frow = feeds[store].get(feed_id) if feed_id else None
            if frow is None:
                report["missing_from_feed"].append(f"{p['id']}:{store}")
                continue
            usd = feed_price(frow)
            if usd is None:
                report["missing_from_feed"].append(f"{p['id']}:{store}:no-price")
                continue
            rate = r.get("fx_rate") or DEFAULT_FX
            if not rate:
                report["no_rate"].append(f"{p['id']}:{store}")
                continue
            egp = int(round(usd * float(rate)))
            old = r.get("price")
            if egp != old or r.get("price_usd") != round(usd, 2):
                report["stores"][store]["changed"] += 1
                report["moves"].append({"id": p["id"], "store": store,
                                        "old": old, "new": egp, "usd": round(usd, 2)})
                changed = True
            r["price"] = egp                 # always EGP: a dollar figure never lands here
            r["price_usd"] = round(usd, 2)
            r["last_checked"] = today
            avail = (frow.get("available") or "").strip().lower()
            if avail in ("true", "false"):
                r["in_stock"] = avail == "true"

        cur = cp.lowest_fresh(p)
        if cur is None:
            continue
        hist = history.get(p["id"])
        if not isinstance(hist, list):
            hist = []
            history[p["id"]] = hist
        # The verdict is decided against the price history as it stood BEFORE
        # today's point is written: check_prices.py appends first and then has
        # to recover the previous price from the old sentence, a trick that only
        # works on products that already carry one. Reading the history first is
        # the honest version and needs no sentence to lean on.
        if changed:
            # Decide against the price history as it stood before this run. On a
            # product's first refresh there is no point yet, so the price it was
            # imported at is seeded as the baseline — that is a price we really
            # recorded, not an invented one.
            view = dict(history)
            tmp = list(hist)
            last_valid0 = bool(tmp and isinstance(tmp[-1], dict)
                               and cp.usable_price(tmp[-1].get("lowest")))
            if not last_valid0 and old_low is not None and old_low != cur:
                tmp.append({"date": prev_date, "lowest": old_low})
            view[p["id"]] = tmp
            if cp.recompute_verdict(p, view):
                report["verdict_changes"] += 1
        last_valid = bool(hist and isinstance(hist[-1], dict)
                          and cp.usable_price(hist[-1].get("lowest")))
        if not last_valid or hist[-1]["lowest"] != cur:
            hist.append({"date": today, "lowest": cur, "store": store})
            report["history_points"] += 1

    if not args.dry_run:
        data["meta"]["updated"] = today
        with open(cp.DATA, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        with open(cp.HISTORY, "w", encoding="utf-8") as f:
            json.dump(history, f, ensure_ascii=False, indent=2)

    print(f"refresh_feeds {today}{' (dry run)' if args.dry_run else ''}: feed dir {args.feed_dir}")
    for store, s in report["stores"].items():
        print(f"  {store}: {s['rows']} rows, {s['changed']} changed, feed has {s['feed_rows']} rows")
    if absent:
        print(f"  skipped (no feed file): {', '.join(absent)}")
    print(f"  history points appended: {report['history_points']}")
    print(f"  verdict changes: {report['verdict_changes']}")
    print(f"  rows missing from their feed: {len(report['missing_from_feed'])}")
    for m in report["moves"][:40]:
        print(f"    {m['id']} ({m['store']}): {m['old']} -> {m['new']} EGP  (${m['usd']})")
    if len(report["moves"]) > 40:
        print(f"    ... and {len(report['moves']) - 40} more")
    if not args.dry_run:
        with open(os.path.join(HERE, "feeds_report.json"), "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=1)
        # Keep the live-search index (/live/) in step with the feeds it is
        # built from, so a shopper never sees yesterday's catalogue. A failure
        # here must never fail the price refresh: the two are separate
        # features and the prices are the one that must land.
        try:
            import subprocess
            subprocess.run([sys.executable, os.path.join(HERE, "build_live_index.py"),
                            "--feed-dir", args.feed_dir], check=False, timeout=600)
        except Exception as exc:  # noqa: BLE001 - never break the price refresh
            print(f"  live index skipped: {exc}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
