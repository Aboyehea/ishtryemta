#!/usr/bin/env python3
"""Build the folder that gets served to visitors (Cloudflare Pages: output dir).

Everything a visitor is allowed to see is copied into dist/. Source files and
internal data stay out of it:

  served      index.html, products/, category/, sitemap.xml, robots.txt,
              manifest.json, sw.js, share.js, ref-partner.js,
              config.json, icons, the Google verification file, products.json
              (the price-alert worker reads it at runtime), affiliate-data.json
              (the affiliate dashboard reads it at runtime; it carries only
              public account labels and sales/commission totals), the APK the
              site links to.
  never       build.py, check_prices.py, price_history.json,
              worker/, PRICES.md, index-v1.html, older APKs.

Run: python3 make_dist.py     (writes dist/ from the repo working tree)
"""
import glob
import os
import shutil
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
DIST = os.path.join(ROOT, "dist")

# Files copied as-is from the repo root.
ROOT_FILES = [
    "index.html",
    "sitemap.xml",
    "robots.txt",
    "ads.txt",
    "manifest.json",
    "sw.js",
    "share.js",
    "ref-partner.js",
    "config.json",
    "favicon.ico",
    "icon.svg",
    "icon-32.png",
    "icon-48.png",
    "icon-96.png",
    "icon-192.png",
    "icon-512.png",
    "apple-touch-icon.png",
    "googlee50685d5da6845b1.html",
    "products.json",
    "Ishtryemta_App_v10.apk",
    "privacy.html", "about.html", "contact.html", "editorial-policy.html",
    "terms.html",
    "404.html",
    "partners.html",
    "partner.html",
    "partners.json",
    "store_commissions.json",
    "affiliate-data.json",
]
# Every sitemap file (the index plus its core and product chunks).
ROOT_FILES += sorted(
    os.path.basename(p) for p in glob.glob(os.path.join(ROOT, "sitemap*.xml"))
)
ROOT_FILES = sorted(set(ROOT_FILES))
# Folders copied whole.
DIRS = ["products", "category", "admin", "guides"]
# Anything with these names must never end up in dist/.
FORBIDDEN = {
    "build.py",
    "check_prices.py",
    "price_history.json",
    "team-status.json",
    "PRICES.md",
    "index-v1.html",
    "make_dist.py",
}


def main():
    if os.path.isdir(DIST):
        shutil.rmtree(DIST)
    os.makedirs(DIST)

    missing = []
    for name in ROOT_FILES:
        src = os.path.join(ROOT, name)
        if not os.path.isfile(src):
            missing.append(name)
            continue
        shutil.copy2(src, os.path.join(DIST, name))

    for name in DIRS:
        src = os.path.join(ROOT, name)
        if not os.path.isdir(src):
            missing.append(name + "/")
            continue
        shutil.copytree(src, os.path.join(DIST, name))

    if missing:
        print("WARNING missing inputs: " + ", ".join(missing))

    # Safety net: refuse to publish source or internal files.
    leaked = []
    for base, _dirs, files in os.walk(DIST):
        for f in files:
            if f in FORBIDDEN:
                leaked.append(os.path.join(base, f))
    if leaked:
        print("ERROR internal files would be published: " + ", ".join(leaked))
        return 1

    pages = len(os.listdir(os.path.join(DIST, "products")))
    cats = len(os.listdir(os.path.join(DIST, "category")))
    total = sum(len(f) for _b, _d, f in os.walk(DIST))
    size = sum(
        os.path.getsize(os.path.join(b, f)) for b, _d, fs in os.walk(DIST) for f in fs
    )
    print(
        f"OK dist/: {pages} product pages, {cats} category pages, "
        f"{total} files, {size / 1e6:.1f} MB"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
