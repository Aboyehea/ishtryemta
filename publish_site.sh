#!/usr/bin/env bash
# Builds the site from products.json and assembles the static bundle that is
# deployed to Cloudflare Pages (dist/). Only the files listed here are
# published: the source (build.py, check_prices.py, make_dist.py, config.json,
# worker/, attic/) stays in the repo and never reaches the public site.
set -euo pipefail
cd "$(dirname "$0")"

python3 build.py

rm -rf dist
mkdir -p dist

for f in index.html 404.html privacy.html terms.html manifest.json sw.js robots.txt \
         pwa-prompt.js share.js ref-partner.js apple-touch-icon.png icon-192.png \
         icon-512.png googlee50685d5da6845b1.html products.json price_history.json; do
  if [ -e "$f" ]; then cp -a "$f" dist/; fi
done

for d in products category; do
  if [ -d "$d" ]; then cp -a "$d" dist/; fi
done

for f in sitemap*.xml *.apk; do
  if [ -e "$f" ]; then cp -a "$f" dist/; fi
done

# Pages redirects .html to the extensionless path with a 308. Every canonical,
# sitemap entry and internal link uses the .html URL, so rewrite .html requests
# back to the extensionless asset with a 200 and keep the URL the visitor and
# Google already know. Same URLs as the old GitHub Pages host.
cat > dist/_redirects <<'REDIR'
/products/*.html /products/:splat 200
/category/*.html /category/:splat 200
/*.html /:splat 200
REDIR

echo "dist assembled: $(find dist -type f | wc -l) files"
