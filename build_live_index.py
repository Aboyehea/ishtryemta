#!/usr/bin/env python3
"""Build the live-search index from the three Admitad fashion product feeds.

The catalogue (products.json) holds a hand-picked set of products, one page
each. The live search is the opposite: a shopper searches the stores' whole
published catalogue without the site carrying a page for every item.

Input  : the three Admitad product feeds (Noracora, Stylewe, Justfashionnow),
         as CSV in a directory, or downloaded with --download.
Output : live/idx/meta.json      stores, categories, shard list, fx rate
         live/idx/tok.json       token -> which shards can contain it
         live/idx/c/<shard>.json the products themselves, ~900 a shard

Why shards: a phone must not download the whole catalogue to search it. The
page loads the tiny token map, works out which one or two shards a query can
live in, and fetches only those. Nothing is downloaded twice.

Rules the index has to keep, because the page promises them:
  * a row ships only with a resolvable image, a real price above zero and a
    tracked link; anything missing one is dropped here, at the source, so a
    broken card can never reach the page;
  * the store price is in USD, so each row keeps the USD figure and the page
    converts it at the site's own rate and says so - a converted number is
    never presented as the store's Egyptian price;
  * the link is the network's own per-product link, rebuilt from the campaign
    base that the feed itself carries.

Usage:
  python3 build_live_index.py --feed-dir /tmp/feeds
  python3 build_live_index.py --download      # URLs from env, see FEED_ENV
"""
import argparse
import base64
import csv
import gzip
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
OUT_DIR = os.path.join(HERE, "live", "idx")

# The rate the catalogue rows already use. One number for the whole site, so a
# shopper can never see two different EGP figures for the same dollar price.
FX_RATE = 54.090705

# The three campaigns. key -> (Arabic label, feed file stem, env var for the URL)
STORES = [
    ("noracora", "نوراكورا", "noracora", "LIVE_FEED_NORACORA"),
    ("stylewe", "ستايلوي", "stylewe", "LIVE_FEED_STYLEWE"),
    ("justfashionnow", "جست فاشون ناو", "justfashionnow", "LIVE_FEED_JUSTFASHIONNOW"),
]

IMG_PREFIX = "https://img.chicv.com/image_cache/resize/450x600/"
SHARD_SIZE = 900

# Raw feed categoryId -> canonical category. The feeds spell the same shelf
# three ways ("Hoodies & Sweatshirts", "Sweatshirts & Hoodies", "Hoodies"), and
# a shopper wants one shelf, not three. Keys are lowercased and stripped of
# punctuation; anything not listed keeps its own shelf under its English name.
# The feeds spell the same shelf several ways, and split one shelf into a long
# tail ("Mini Dresses", "Floral Dresses", "Cocktail Dresses" ...). A shopper
# wants one shelf per garment, so a raw category is matched by keyword, in
# order - "t-shirt" has to be tested before "shirt", "sweatshirt" before
# "shirt" - and anything that matches nothing keeps its own name.
CATEGORY_RULES = [
    ("t shirt", "tshirts", "تيشيرتات"), ("t-shirt", "tshirts", "تيشيرتات"),
    ("tee", "tshirts", "تيشيرتات"), ("tshirt", "tshirts", "تيشيرتات"),
    ("hoodie", "hoodies", "هودي وسويت شيرت"), ("sweatshirt", "hoodies", "هودي وسويت شيرت"),
    ("sweat", "hoodies", "هودي وسويت شيرت"),
    ("cardigan", "sweaters", "كارديجان وبلوفر"), ("sweater", "sweaters", "كارديجان وبلوفر"),
    ("pullover", "sweaters", "كارديجان وبلوفر"), ("knitwear", "sweaters", "كارديجان وبلوفر"),
    ("jumper", "sweaters", "كارديجان وبلوفر"),
    ("blouse", "blouses", "بلوزات"), ("tunic", "blouses", "بلوزات"),
    ("shirt", "shirts", "قمصان"),
    ("dress", "dresses", "فساتين"), ("gown", "dresses", "فساتين"),
    ("midi", "dresses", "فساتين"), ("maxi", "dresses", "فساتين"),
    ("skirt", "skirts", "جيبات"),
    ("jean", "jeans", "جينز"), ("denim", "jeans", "جينز"),
    ("legging", "leggings", "ليجنز"), ("jegging", "leggings", "ليجنز"),
    ("short", "shorts", "شورت"),
    ("pant", "pants", "بناطيل"), ("trouser", "pants", "بناطيل"), ("slack", "pants", "بناطيل"),
    ("jacket", "jackets", "جاكيتات"), ("outerwear", "jackets", "جاكيتات"),
    ("coat", "coats", "بالطو ومعاطف"), ("trench", "coats", "بالطو ومعاطف"),
    ("parka", "coats", "بالطو ومعاطف"), ("puffer", "coats", "بالطو ومعاطف"),
    ("blazer", "blazers", "بليزر"), ("suit set", "sets", "أطقم"),
    ("jumpsuit", "jumpsuits", "جمبسوت وأفرول"), ("romper", "jumpsuits", "جمبسوت وأفرول"),
    ("overall", "jumpsuits", "جمبسوت وأفرول"),
    ("shape", "shapewear", "مشدات"), ("corset", "shapewear", "مشدات"),
    ("bustier", "shapewear", "مشدات"), ("waist", "shapewear", "مشدات"),
    ("bra", "lingerie", "لانجيري"), ("lingerie", "lingerie", "لانجيري"),
    ("underwear", "lingerie", "لانجيري"), ("panties", "lingerie", "لانجيري"),
    ("bodysuit", "lingerie", "لانجيري"), ("night", "lingerie", "لانجيري"),
    ("pajama", "lingerie", "لانجيري"), ("sleep", "lingerie", "لانجيري"),
    ("swim", "swimwear", "ملابس بحر"), ("bikini", "swimwear", "ملابس بحر"),
    ("sneaker", "sneakers", "سنيكرز وكوتشي"), ("athletic", "sneakers", "سنيكرز وكوتشي"),
    ("boot", "boots", "بوت"), ("sandal", "sandals", "صنادل"), ("slipper", "sandals", "صنادل"),
    ("heel", "heels", "كعب عالي"), ("pump", "heels", "كعب عالي"),
    ("flat", "flats", "فلات ولوفر"), ("loafer", "flats", "فلات ولوفر"),
    ("mule", "flats", "فلات ولوفر"), ("clog", "flats", "فلات ولوفر"),
    ("shoe", "shoes", "أحذية"),
    ("sock", "socks", "شرابات"), ("tight", "socks", "شرابات"), ("hosiery", "socks", "شرابات"),
    ("bag", "bags", "شنط"), ("clutch", "bags", "شنط"), ("tote", "bags", "شنط"),
    ("backpack", "bags", "شنط"),
    ("earring", "jewelry", "إكسسوارات"), ("necklace", "jewelry", "إكسسوارات"),
    ("bracelet", "jewelry", "إكسسوارات"), ("ring", "jewelry", "إكسسوارات"),
    ("jewel", "jewelry", "إكسسوارات"), ("accessor", "jewelry", "إكسسوارات"),
    ("scarf", "scarves", "أوشحة وإيشاربات"), ("scarve", "scarves", "أوشحة وإيشاربات"),
    ("shawl", "scarves", "أوشحة وإيشاربات"),
    ("hat", "hats", "قبعات وكابات"), ("cap", "hats", "قبعات وكابات"),
    ("beanie", "hats", "قبعات وكابات"), ("beret", "hats", "قبعات وكابات"),
    ("sunglass", "sunglasses", "نظارات"), ("glass", "sunglasses", "نظارات"),
    ("belt", "belts", "أحزمة"), ("glove", "gloves", "جوانتيات"),
    ("kimono", "kimonos", "كيمونو"), ("robe", "kimonos", "كيمونو"),
    ("activewear", "activewear", "ملابس رياضية"), ("sport", "activewear", "ملابس رياضية"),
    ("set", "sets", "أطقم"), ("suit", "suits", "بدل"),
    ("vest", "tops", "توب وحمالات"), ("gilet", "tops", "توب وحمالات"),
    ("tank", "tops", "توب وحمالات"), ("cami", "tops", "توب وحمالات"),
    ("top", "tops", "توب وحمالات"),
    ("women", "other", "منتجات تانية"), ("men", "other", "منتجات تانية"),
]

STOP_TOKENS = {"for", "and", "the", "with",
               "s", "a", "in", "of", "to"}


def feed_path(feed_dir, name):
    for candidate in (os.path.join(feed_dir, name + ".csv"),
                      os.path.join(feed_dir, "feed_" + name + ".csv")):
        if os.path.exists(candidate):
            return candidate
    return None


def download(url, name):
    path = os.path.join("/tmp", "livefeed_" + name + ".csv")
    req = urllib.request.Request(url, headers={"User-Agent": "ishtryemta-live-index/1.0"})
    with urllib.request.urlopen(req, timeout=240) as r, open(path, "wb") as f:
        while True:
            chunk = r.read(1 << 16)
            if not chunk:
                break
            f.write(chunk)
    return path


def money(text):
    try:
        v = float(str(text).replace(",", ".").strip())
    except (TypeError, ValueError):
        return None
    return v if v > 0 else None


def split_link(row_url):
    """(campaign base up to ulp=, decoded product URL) or (None, None)."""
    if "ulp=" not in row_url:
        return None, None
    base, _, rest = row_url.partition("ulp=")
    raw = rest.split("&")[0]
    try:
        target = urllib.parse.unquote(raw)
    except Exception:
        return None, None
    if not target.startswith("http"):
        return None, None
    return base + "ulp=", target


def canonical_category(raw):
    key = re.sub(r"[^a-z0-9 ]+", " ", (raw or "").lower())
    key = re.sub(r"\s+", " ", key).strip()
    if not key:
        return ("other", "منتجات تانية")
    for needle, cid, label in CATEGORY_RULES:
        if needle in key:
            return (cid, label)
    # An unlisted shelf keeps its own name so nothing is lost.
    return (re.sub(r"[^a-z0-9]+", "-", key).strip("-"), raw.strip())


def colours_of(param):
    m = re.search(r"color\s*:\s*([^|]+)", param or "", re.I)
    if not m:
        return []
    out = []
    for part in re.split(r"[/,،]| and ", m.group(1)):
        c = part.strip()
        if c and c.lower() != "as picture" and c not in out:
            out.append(c)
    return out[:4]


def read_feed(path):
    rows, dropped = [], {"unavailable": 0, "no_name": 0, "no_price": 0,
                         "no_image": 0, "no_link": 0}
    with open(path, encoding="utf-8", errors="replace", newline="") as f:
        for r in csv.DictReader(f, delimiter=";"):
            if (r.get("available") or "").strip().lower() not in ("true", "1", "yes"):
                dropped["unavailable"] += 1
                continue
            name = (r.get("name") or "").strip()
            if not name:
                dropped["no_name"] += 1
                continue
            usd = money(r.get("price"))
            if usd is None:
                dropped["no_price"] += 1
                continue
            pic = (r.get("picture") or "").strip()
            if not pic.startswith("http"):
                dropped["no_image"] += 1
                continue
            base, target = split_link((r.get("url") or "").strip())
            if not base or not target:
                dropped["no_link"] += 1
                continue
            rows.append({"id": (r.get("id") or "").strip(), "name": name, "usd": usd,
                         "img": pic, "url": target, "base": base,
                         "cat": (r.get("categoryId") or "").strip(),
                         "colours": colours_of(r.get("param"))})
    return rows, dropped


def tokens_of(name):
    out = []
    # "T-shirt", "T Shirt" and "Tshirt" are one thing to a shopper; the feeds
    # spell all three, so they share one token in the index.
    norm = re.sub(r"t[-\s]?shirts?\b", "tshirt", name.lower())
    for t in re.findall(r"[a-z0-9]+", norm):
        if t in STOP_TOKENS or len(t) < 2:
            continue
        if t not in out:
            out.append(t)
    return out


def mask_to_str(mask, nbits):
    raw = mask.to_bytes((nbits + 7) // 8, "big")
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


# Short chip labels for the catalogue's categories, the ones a shopper picks
# from rather than types.
CAT_CHIP_AR = {
    "phones": "موبايلات", "laptops": "لابتوبات", "big": "أجهزة كبيرة",
    "kitchen": "أجهزة مطبخ", "heaters": "سخانات", "screens": "شاشات",
    "audio": "سماعات", "gaming": "ألعاب", "home": "مستلزمات البيت",
    "tools": "عدد وأدوات", "baby": "مستلزمات أطفال", "sports": "رياضة",
    "car": "إكسسوارات سيارات", "watches": "ساعات", "beauty": "تجميل وعناية",
    "perfumes": "عطور", "power-banks": "باور بانك", "shoes": "أحذية",
    "bags": "شنط", "fashion-women": "ملابس حريمي", "fashion-men": "ملابس رجالي",
}
# Phones and computers first, then the appliances, then whatever else compares.
CAT_CHIP_ORDER = ["phones", "laptops", "big", "kitchen", "heaters", "screens",
                  "audio", "gaming", "home", "tools"]

STORE_LABELS_AR = {
    "jumia": "جوميا", "noon": "نون", "amazon": "أمازون", "aliexpress": "علي إكسبريس",
    "noracora": "نوراكورا", "stylewe": "ستايلوي", "justfashionnow": "جست فاشون ناو",
    "raneen": "رنين", "sharafdg": "شرف دي جي", "carrefour": "كارفور",
}


def build_compare(products_path, out_path):
    """The catalogue's own comparisons, for the live search.

    A feed row can only ever group with an identical name in another feed. The
    catalogue is different: it already holds the same product at Jumia, Noon and
    others with a tracked link each, and that is the comparison the shopper
    asked for - one row, several stores, cheapest first. Only products with two
    or more live prices go in: a single-store row would add nothing the
    catalogue's own page does not already say.
    """
    data = json.load(open(products_path, encoding="utf-8"))
    items = []
    for p in data.get("products", []):
        rows = []
        for r in p.get("retailers", []):
            price = r.get("price")
            if not isinstance(price, (int, float)) or price <= 0:
                continue
            if r.get("stale") or r.get("unavailable") or r.get("in_stock") is False:
                continue
            link = r.get("affiliate_url") or r.get("url")
            if not link:
                continue
            rows.append(r)
        if len(rows) < 2:
            continue
        rows.sort(key=lambda r: r["price"])
        offers, seen = [], set()
        for r in rows:
            store = r.get("store")
            if store in seen:
                continue
            seen.add(store)
            # OWNER RULE 2026-12-21: Noon pays nothing on Egyptian orders
            # (UAE/KSA programme only), so its price ships as reference text
            # with NO buy URL - the live UI must never link or button it.
            link = "" if store == "noon" else (r.get("affiliate_url") or r.get("url"))
            offers.append([STORE_LABELS_AR.get(store, store), r["price"], link])
        if len(offers) < 2:
            continue
        cat = p.get("category", "")
        items.append({
            "id": p["id"],
            "name": p.get("name", ""),
            "cat": cat,
            "catLabel": CAT_CHIP_AR.get(cat, cat),
            "img": p.get("image") or "",
            "offers": offers[:4],
        })
    # The chips are built from what is actually in here, so a chip can never
    # lead to an empty page.
    counts = {}
    labels = {}
    for it in items:
        counts[it["cat"]] = counts.get(it["cat"], 0) + 1
        labels[it["cat"]] = it["catLabel"]
    cats = [{"id": c, "label": labels[c], "n": n} for c, n in counts.items() if n >= 3]
    cats.sort(key=lambda c: (CAT_CHIP_ORDER.index(c["id"]) if c["id"] in CAT_CHIP_ORDER else 99, -c["n"]))
    out = {"v": 1, "built": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
           "items": items, "cats": cats}
    raw = json.dumps(out, ensure_ascii=False, separators=(",", ":")).encode()
    with open(out_path, "wb") as f:
        f.write(raw)
    print("compare.json: %d products with 2+ live store prices, %.1f KB raw, %.1f KB gzip"
          % (len(items), len(raw) / 1024, len(gzip.compress(raw, 9)) / 1024))
    return len(items)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--feed-dir", default="/tmp/feeds")
    ap.add_argument("--download", action="store_true")
    ap.add_argument("--out-dir", default=OUT_DIR)
    args = ap.parse_args()

    rows = []
    stores_out = []
    report = {}
    for key, label, name, env in STORES:
        if args.download:
            url = os.environ.get(env)
            if not url:
                print("missing %s in the environment" % env, file=sys.stderr)
                return 2
            path = download(url, name)
        else:
            path = feed_path(args.feed_dir, name)
        if not path:
            print("no feed for %s in %s" % (name, args.feed_dir), file=sys.stderr)
            return 2
        feed_rows, dropped = read_feed(path)
        if not feed_rows:
            print("feed %s produced no usable rows" % name, file=sys.stderr)
            return 2
        counts = {}
        for r in feed_rows:
            counts[r["base"]] = counts.get(r["base"], 0) + 1
        base = max(counts, key=counts.get)
        if len(counts) > 1:
            # A row whose tracked base is not the campaign's own would need its
            # own base; drop it rather than publish a link we cannot rebuild.
            dropped["other_base"] = len(feed_rows) - counts[base]
            feed_rows = [r for r in feed_rows if r["base"] == base]
        store_idx = len(stores_out)
        stores_out.append({"k": key, "label": label, "base": base})
        for r in feed_rows:
            r["store"] = store_idx
        rows.extend(feed_rows)
        report[key] = {"rows": len(feed_rows), "dropped": dropped}

    # One card per garment, not per colour variant: the feeds list the same
    # sweatshirt once per colour with its own page, which would bury a shopper
    # in identical cards. Colours are pooled on the card, and every store that
    # sells the exact same item stays on it as its own price - that is the
    # comparison, and it only ever uses an identical name, never a guess.
    by_name = {}
    for r in rows:
        k = r["name"].strip().lower()
        cur = by_name.get(k)
        if cur is None:
            by_name[k] = {"name": r["name"], "cat": r["cat"], "colours": set(r["colours"]),
                          "offers": [{"store": r["store"], "usd": r["usd"], "img": r["img"],
                                      "url": r["url"], "id": r["id"], "cat": r["cat"]}]}
            continue
        cur["colours"].update(r["colours"])
        cur["offers"].append({"store": r["store"], "usd": r["usd"], "img": r["img"],
                              "url": r["url"], "id": r["id"], "cat": r["cat"]})
    products = []
    for p in by_name.values():
        p["offers"].sort(key=lambda o: o["usd"])
        # One price per store, cheapest first; three stores is as many as a
        # card can show without becoming a page of its own.
        seen, keep = set(), []
        for o in p["offers"]:
            if o["store"] in seen:
                continue
            seen.add(o["store"])
            keep.append(o)
            if len(keep) >= 3:
                break
        p["offers"] = keep
        # The shelf comes from the offer the card shows, so a stray category on
        # a colour variant cannot file a dress under shorts.
        p["cat"] = keep[0]["cat"]
        p["colours"] = sorted(p["colours"])
        products.append(p)

    for p in products:
        p["usd"] = p["offers"][0]["usd"]
        p["id"] = p["offers"][0]["id"]
        p["img"] = p["offers"][0]["img"]
        p["url"] = p["offers"][0]["url"]
        p["store"] = p["offers"][0]["store"]
        cid, clabel = canonical_category(p["cat"])
        p["cid"], p["clabel"] = cid, clabel
        p["tokens"] = tokens_of(p["name"])

    # Shards: one canonical shelf, split when it is too big for one download.
    shelves = {}
    for p in products:
        shelves.setdefault(p["cid"], []).append(p)
    # A shelf of four products is noise in the chips and a wasted download;
    # those keep being findable by search, they just join the general shelf.
    tiny = [cid for cid, items in shelves.items() if len(items) < 20 and cid != "other"]
    for cid in tiny:
        for p in shelves.pop(cid):
            p["cid"], p["clabel"] = "other", "منتجات تانية"
            shelves.setdefault("other", []).append(p)
    shards = []          # [(cid, label, [products])]
    for cid, items in shelves.items():
        items.sort(key=lambda p: (p["offers"][0]["usd"], p["name"]))
        label = items[0]["clabel"]
        if len(items) <= SHARD_SIZE:
            shards.append([cid, label, items])
        else:
            part = 0
            for i in range(0, len(items), SHARD_SIZE):
                part += 1
                shards.append([cid, label, items[i:i + SHARD_SIZE], part])
    shards.sort(key=lambda s: (s[0], s[3] if len(s) > 3 else 0))

    os.makedirs(os.path.join(args.out_dir, "c"), exist_ok=True)
    for old in os.listdir(os.path.join(args.out_dir, "c")):
        os.remove(os.path.join(args.out_dir, "c", old))

    nbits = len(shards)
    tok_masks = {}
    cat_meta = {}
    shard_meta = []
    for si, shard in enumerate(shards):
        cid, label, items = shard[0], shard[1], shard[2]
        part = shard[3] if len(shard) > 3 else 0
        fname = cid + ("-%d" % part if part else "")
        shard_meta.append({"file": fname, "cid": cid, "label": label,
                           "n": len(items), "part": part})
        packed = []
        for p in items:
            best = p["offers"][0]
            offers = []
            if len(p["offers"]) > 1:
                offers = [[o["store"], int(round(o["usd"] * 100)), o["url"]] for o in p["offers"]]
            packed.append([
                best["id"], p["name"][:110], int(round(best["usd"] * 100)),
                best["img"][len(IMG_PREFIX):] if best["img"].startswith(IMG_PREFIX) else best["img"],
                best["url"], best["store"], "|".join(p["colours"]), offers,
            ])
            for t in p["tokens"]:
                tok_masks[t] = tok_masks.get(t, 0) | (1 << si)
            # Colours live in their own field, not in the name, so they get
            # their own namespaced keys - a shopper searching a colour alone
            # still has to reach the right shards.
            for c in p["colours"]:
                key = "c:" + c.lower()
                tok_masks[key] = tok_masks.get(key, 0) | (1 << si)
        raw = json.dumps(packed, ensure_ascii=False, separators=(",", ":")).encode()
        with open(os.path.join(args.out_dir, "c", fname + ".json"), "wb") as f:
            f.write(raw)
        cat_meta.setdefault(cid, {"id": cid, "label": label, "n": 0, "files": []})
        cat_meta[cid]["n"] += len(items)
        cat_meta[cid]["files"].append(fname)

    for si, shard in enumerate(shards):
        key = "g:" + shard[0]
        tok_masks[key] = tok_masks.get(key, 0) | (1 << si)
    toks = {t: mask_to_str(m, nbits) for t, m in tok_masks.items()}
    tok_raw = json.dumps(toks, ensure_ascii=False, separators=(",", ":")).encode()
    with open(os.path.join(args.out_dir, "tok.json"), "wb") as f:
        f.write(tok_raw)

    cats = sorted(cat_meta.values(), key=lambda c: -c["n"])
    meta = {
        "v": 1,
        "built": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "fx": FX_RATE,
        "img_prefix": IMG_PREFIX,
        "stores": stores_out,
        "cats": cats,
        "shards": shard_meta,
        "total": len(products),
        "raw_rows": len(rows),
    }
    meta_raw = json.dumps(meta, ensure_ascii=False, separators=(",", ":")).encode()
    with open(os.path.join(args.out_dir, "meta.json"), "wb") as f:
        f.write(meta_raw)

    compare_path = os.path.join(args.out_dir, "compare.json")
    products_json = os.path.join(HERE, "products.json")
    if os.path.exists(products_json):
        build_compare(products_json, compare_path)

    shard_sizes = []
    for s in shard_meta:
        with open(os.path.join(args.out_dir, "c", s["file"] + ".json"), "rb") as f:
            data = f.read()
        shard_sizes.append((len(gzip.compress(data, 9)), s["file"], len(data)))
    shard_sizes.sort(reverse=True)
    print("rows %d -> %d garments in %d shards, %d shelves, %d tokens"
          % (len(rows), len(products), len(shards), len(cats), len(toks)))
    for key in report:
        print("  %-15s usable=%d dropped=%s" % (key, report[key]["rows"], report[key]["dropped"]))
    print("meta.json   %6.1f KB raw  %5.1f KB gzip" % (len(meta_raw) / 1024, len(gzip.compress(meta_raw, 9)) / 1024))
    print("tok.json    %6.1f KB raw  %5.1f KB gzip" % (len(tok_raw) / 1024, len(gzip.compress(tok_raw, 9)) / 1024))
    print("largest shards (gzip):")
    for gz, name, raw in shard_sizes[:6]:
        print("  %-24s %5.1f KB gzip  %6.1f KB raw" % (name, gz / 1024, raw / 1024))
    print("total shard bytes gzip: %.1f MB" % (sum(s[0] for s in shard_sizes) / 1e6))
    return 0


if __name__ == "__main__":
    sys.exit(main())
