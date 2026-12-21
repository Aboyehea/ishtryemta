"""Invariants that must hold for products.json after any commit.

Four separate agents write to this repo, and four times today a commit rewrote
products.json from a stale local copy and silently undid a verified fix: the
six refreshed prices, the canonical meta.site, and the unavailable marker on a
retailer whose link no longer serves the product. Catching that by eye is not a
control, so build.py runs this after every build and exits non-zero when
something regressed. The rebuild workflow runs build.py on every push that
touches products.json, so a regression fails the job and GitHub mails the repo
owner instead of shipping quietly.

Each check is deliberately about internal consistency rather than a fixed
number where it can be: a real price change updates the product and its history
together and passes; a revert that restores an old price without its history
does not.
"""
import json
import os
import subprocess

CANONICAL_SITE = "https://ishtryemta.com/"

# Products whose price was verified on 2026-12-19 and then reverted by a stale
# write. The check below is that the current lowest and the last history row
# agree, not that the price equals this number: a genuine change moves both.
PROTECTED = [
    "redmi-note-15",
    "galaxy-a17",
    "galaxy-a36",
    "philips-airfryer-hd9270",
    "pampers-complete-clean-wipes-64",
    "anker-soundcore-r50i",
]

# Rows that must stay marked unavailable: the retailer's link no longer serves
# the product, so its price can never be shown as current.
MUST_BE_UNAVAILABLE = [
    ("pampers-baby-dry-size-1-60", "jumia"),
]


def _lowest(product):
    best = None
    for r in product.get("retailers", []):
        if r.get("stale") or r.get("unavailable") or r.get("broken"):
            continue
        if r.get("in_stock") is False:
            continue
        if r.get("store") not in ("jumia", "noon", "aliexpress"):
            continue
        price = r.get("price")
        if not isinstance(price, (int, float)) or price <= 0:
            continue
        best = price if best is None else min(best, price)
    return best


# --- A page must not contradict its own numbers (2026-12-19) --------------
# Two live defects, both found by hand on pages we had already called done:
#   * a card kept quoting yesterday's price after a move under 5% (the sync in
#     check_prices.py only recognised «أرخص سعر حالي», so «نزل من 455 لـ 450»
#     matched nothing and reported success);
#   * «لسه مفيش سعر متتبّع للمنتج ده» printed directly under a visible price,
#     which a shopper reads as «مفيش سعر».
# Both are checks now, so whoever writes products.json next cannot put them
# back, and the self-test below fails the build if the sentence parser loses a
# shape it used to read.
TRACKED_STORES = ("jumia", "noon", "aliexpress", "noracora", "stylewe", "justfashionnow")
NON_PAYING_STORES = {"raneen", "sharafdg", "carrefour"}
STORE_NAMES = {"jumia": "جوميا", "noon": "نون", "aliexpress": "علي إكسبريس",
               "noracora": "نوراكورا", "stylewe": "ستايلوي", "justfashionnow": "جست فاشون ناو",
               "noracora": "نوراكورا", "stylewe": "ستايلوي", "justfashionnow": "جست فاشون ناو",
               "noracora": "نوراكورا", "stylewe": "ستايلوي", "justfashionnow": "جست فاشون ناو",
               "raneen": "رنين", "sharafdg": "شرف دي جي", "carrefour": "كارفور"}


def _shown_rows(product):
    """Rows whose price a visitor can see, mirroring build.shown_rows."""
    out = []
    for r in product.get("retailers", []):
        if r.get("store") in NON_PAYING_STORES or r.get("store") == "amazon":
            continue
        if r.get("stale") or r.get("unavailable") or r.get("broken"):
            continue
        if r.get("in_stock") is False:
            continue
        price = r.get("price")
        if not isinstance(price, (int, float)) or isinstance(price, bool) or price <= 0:
            continue
        out.append(r)
    return out


def _is_tracked(r):
    """A row we earn on: store plus a real affiliate link (build.is_tracked).

    Store alone is not enough - the 105 fashion rows are Jumia rows with a null
    affiliate_url, and treating them as tracked is what let a card call a
    tracked price the cheapest while a lower untracked row sat on the page.
    """
    store = r.get("store")
    aff = r.get("affiliate_url") or ""
    if store == "jumia":
        return aff.startswith("https://jmia.io/") or (
            aff.startswith("https://jforce.jumia.com.eg") and bool(r.get("url")))
    if store == "noon":
        return "utm_medium=AFF5ba6fa48ec76" in aff
    if store == "aliexpress":
        return aff.startswith("https://rzekl.com/")
    if store == "noracora":
        return aff.startswith("https://qwpeg.com/")
    if store == "stylewe":
        return aff.startswith("https://codeaven.com/")
    if store == "justfashionnow":
        return aff.startswith("https://rzekl.com/")
    if store == "noracora":
        return aff.startswith("https://qwpeg.com/")
    if store == "stylewe":
        return aff.startswith("https://codeaven.com/")
    if store == "justfashionnow":
        return aff.startswith("https://rzekl.com/")
    if store == "noracora":
        return aff.startswith("https://qwpeg.com/")
    if store == "stylewe":
        return aff.startswith("https://codeaven.com/")
    if store == "justfashionnow":
        return aff.startswith("https://rzekl.com/")
    return False


def _tracked_lowest(product):
    """Lowest price we earn on, mirroring check_prices.lowest_fresh."""
    prices = [r["price"] for r in _shown_rows(product) if _is_tracked(r)]
    return min(prices) if prices else None


def _reason_helpers():
    """check_prices' sentence reader, loaded by path (this file is a script)."""
    import importlib.util
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "check_prices.py")
    spec = importlib.util.spec_from_file_location("check_prices", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _sentence_sync_self_test():
    """The sub-5% move that shipped a stale number; must stay caught."""
    cp = _reason_helpers()
    problems = []
    card = {"id": "self-test", "verdict": "buy",
            "verdict_reason": "نزل من 455 لـ 450",
            "retailers": [{"store": "jumia", "price": 440, "in_stock": True,
                           "stale": False, "affiliate_url": "https://jmia.io/x"}]}
    if cp.reason_price(card) != 450:
        problems.append("self-test: reason_price cannot read «نزل من X لـ Y», so a "
                        "stale sentence in that shape would go unnoticed")
    if not cp.set_reason_price(card, 440):
        problems.append("self-test: set_reason_price did not touch a stale "
                        "«نزل من X لـ Y» sentence")
    elif cp.reason_price(card) != 440:
        problems.append(f"self-test: sentence still claims {cp.reason_price(card)} "
                        f"after syncing to 440")
    # The same sync patched the second number onto the first and left a card
    # saying «نزل من 21,850 لـ 21,850 — وفّرت 50» (galaxy-a35, 2026-12-19).
    liar = {"id": "self-test-2", "verdict": "buy",
            "verdict_reason": "نزل من 21,850 لـ 21,850 — وفّرت 50 جنيه",
            "retailers": [{"store": "jumia", "price": 21850, "in_stock": True,
                           "stale": False, "affiliate_url": "https://jmia.io/x"}]}
    if not cp.drop_sentence_contradicts(liar["verdict_reason"]):
        problems.append("self-test: a drop from X to X is not recognised")
    elif not cp.set_reason_price(liar, 21850):
        problems.append("self-test: the contradictory sentence was left in place")
    elif cp.drop_sentence_contradicts(liar["verdict_reason"]):
        problems.append("self-test: the contradictory sentence survived the repair")
    # A rise sentence is not a contradiction and must keep its advice.
    if cp.drop_sentence_contradicts("السعر طلع من 3,999 لـ 4,699 — استنى نزول"):
        problems.append("self-test: a rise sentence was mistaken for a bad drop")
    return problems


def _copy_checks(products):
    """Sentences that disagree with the prices on the same page."""
    cp = _reason_helpers()
    bad = _sentence_sync_self_test()
    for p in products:
        pid = p.get("id") or "(no id)"
        reason = (p.get("verdict_reason") or "").strip()
        verdict = p.get("verdict")
        shown = _shown_rows(p)
        shown_low = min((r["price"] for r in shown), default=None)
        tracked_low = _tracked_lowest(p)
        if verdict in ("buy", "wait"):
            if cp.drop_sentence_contradicts(reason):
                bad.append(f"{pid}: the sentence reports a drop that is not one "
                           f"({reason!r}) - the sync patched the number without "
                           f"rebuilding the sentence")
            quoted = cp.reason_price(p)
            if quoted is not None and tracked_low is not None and abs(quoted - tracked_low) > 0.005:
                bad.append(f"{pid}: the card says {quoted} but the current tracked price "
                           f"is {tracked_low} - the sentence was not re-synced")
            if (("أرخص سعر" in reason or "أقل سعر" in reason)
                    and "متتبّع" not in reason and "متتبَّع" not in reason
                    and shown_low is not None and tracked_low is not None
                    and shown_low < tracked_low - 0.005):
                bad.append(f"{pid}: the sentence calls {quoted} the cheapest price while "
                           f"the page shows {shown_low} - say «أرخص سعر متتبّع» instead")
        elif verdict is None:
            tracked_shown = [r for r in shown if _is_tracked(r)]
            if tracked_shown and "من غير لينك متتبّع" in reason:
                label = STORE_NAMES.get(tracked_shown[0]["store"], tracked_shown[0]["store"])
                bad.append(f"{pid}: the note says there is no tracked link while the page "
                           f"carries a tracked {label} row (18 pages did this the night the "
                           f"JForce links were wired)")
            if shown and not any(_is_tracked(r) for r in shown):
                cheapest = min(shown, key=lambda r: r["price"])
                label = STORE_NAMES.get(cheapest["store"], cheapest["store"])
                if "من غير لينك متتبّع" not in reason:
                    bad.append(f"{pid}: shows {cheapest['price']} from {label} but the note "
                               f"says {reason!r} - a shopper reads that as «مفيش سعر»")
                elif label not in reason:
                    bad.append(f"{pid}: the note does not name the store whose price is "
                               f"on the page ({label})")
    return bad


def _previous_report():
    """The check_report.json from the commit before HEAD, when git can see it.

    actions/checkout defaults to a single commit, so this usually returns
    'unavailable' in CI; the cursor check then says so out loud rather than
    passing quietly.
    """
    def show_prev():
        out = subprocess.run(["git", "show", "HEAD~1:check_report.json"],
                             capture_output=True, timeout=15, check=True)
        return json.loads(out.stdout.decode("utf-8"))

    try:
        return show_prev(), None
    except Exception:
        pass
    # actions/checkout fetches one commit by default, so ask for the parent
    # before giving up: the checkout carries the job's token, and one extra
    # commit is cheap.
    try:
        subprocess.run(["git", "fetch", "-q", "--depth=2", "origin", "HEAD"],
                       capture_output=True, timeout=30, check=True)
        return show_prev(), None
    except Exception as e:
        return None, str(e)[:120]


def check(data, history, report_path="check_report.json"):
    """Return a list of human-readable violations; empty means all good."""
    bad = []
    products = data.get("products", [])
    by_id = {p.get("id"): p for p in products}

    site = (data.get("meta") or {}).get("site")
    if site != CANONICAL_SITE:
        bad.append(f"meta.site is {site!r}, expected {CANONICAL_SITE!r} "
                   f"(the old GitHub Pages host is not the site's address)")

    for pid in PROTECTED:
        p = by_id.get(pid)
        if not p:
            bad.append(f"protected product {pid} is missing from products.json")
            continue
        cur = _lowest(p)
        rows = history.get(pid) or []
        last = None
        for row in reversed(rows):
            if isinstance(row, dict) and isinstance(row.get("lowest"), (int, float)):
                last = row["lowest"]
                break
        if cur is None:
            bad.append(f"{pid}: no usable current price")
        elif last is None:
            bad.append(f"{pid}: has a current price {cur} but no history row")
        elif abs(float(cur) - float(last)) > 0.01:
            bad.append(f"{pid}: current lowest {cur} disagrees with its last "
                       f"history row {last} - one of them was written without "
                       f"the other, which is how a revert looks")

    for pid, store in MUST_BE_UNAVAILABLE:
        p = by_id.get(pid)
        if not p:
            bad.append(f"{pid} is missing from products.json")
            continue
        row = next((r for r in p.get("retailers", []) if r.get("store") == store), None)
        if row is None:
            bad.append(f"{pid}: no {store} row at all")
            continue
        if not row.get("unavailable"):
            bad.append(f"{pid} {store}: unavailable flag is gone "
                       f"(price {row.get('price')}, stale {row.get('stale')}) - "
                       f"its link serves a category page, not the product")
        if row.get("stale"):
            bad.append(f"{pid} {store}: marked stale instead of unavailable")

    try:
        with open(report_path, encoding="utf-8") as f:
            report = json.load(f)
    except Exception as e:
        bad.append(f"check_report.json cannot be read: {e}")
        return bad

    def cursor_key(rep):
        """(cycle, index) for the refresh cursor, in either shape it takes."""
        c = rep.get("refresh_cursor")
        if isinstance(c, dict):
            idx = c.get("next_index")
            cyc = c.get("cycle", 0)
            if not isinstance(idx, int) or not isinstance(cyc, int):
                return None, f"refresh_cursor.next_index is {idx!r}"
            total = c.get("total_catalogue_products") or len(products)
            if total and not (0 <= idx < max(1, total)):
                return None, f"refresh_cursor.next_index {idx} is outside the catalogue (0..{total - 1})"
            return (cyc, idx), None
        if isinstance(c, int):
            if products and not (0 <= c < max(1, len(products))):
                return None, f"refresh_cursor {c} is outside the catalogue (0..{len(products) - 1})"
            return (0, c), None
        return None, f"refresh_cursor is {c!r}, expected an integer or an object"

    cur_key, cur_bad = cursor_key(report)
    if cur_bad:
        bad.append(cur_bad)
    prev, why = _previous_report()
    if prev is None:
        print(f"invariants: cursor monotonicity not checked ({why})")
    elif cur_key is not None:
        before_key, _ = cursor_key(prev)
        if before_key is not None and cur_key < before_key:
            bad.append(f"refresh_cursor went backwards: {before_key} -> {cur_key} "
                       f"(the refresh report was replaced with an older one)")

    bad.extend(_copy_checks(products))
    return bad


def main():
    """Run the invariants by hand: python3 invariants.py

    build.py calls check() and refuses to publish on a violation; this entry
    point exists so the same answer can be had without a full build. Running
    the file used to do nothing at all, which read as a pass.
    """
    here = os.path.dirname(os.path.abspath(__file__))
    with open(os.path.join(here, "products.json"), encoding="utf-8") as f:
        data = json.load(f)
    with open(os.path.join(here, "price_history.json"), encoding="utf-8") as f:
        history = json.load(f)
    violations = check(data, history, os.path.join(here, "check_report.json"))
    for v in violations:
        print(f"VIOLATION: {v}")
    print(f"invariants: {len(violations)} violation(s)")
    return 1 if violations else 0


if __name__ == "__main__":
    raise SystemExit(main())
