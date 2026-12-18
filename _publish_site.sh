#!/usr/bin/env bash
# Builds the site from products.json and assembles the deploy bundle (dist/).
#
# Everything in the repo is published EXCEPT the source and tooling listed
# below, so the repo can be private while the site stays public: build.py,
# check_prices.py, make_dist.py, _publish_site.sh, config.json, worker/ and
# attic/ never reach the web host. New site files (ads.txt, sitemaps, icons,
# verification files) are published automatically.
set -euo pipefail
cd "$(dirname "$0")"

python3 build.py

rm -rf dist
mkdir -p dist

tar -cf - \
  --exclude=./.git --exclude=./.github --exclude=./.wrangler --exclude=./dist \
  --exclude=./__pycache__ --exclude=./attic --exclude=./worker \
  --exclude=./build.py --exclude=./check_prices.py --exclude=./make_dist.py \
  --exclude=./_publish_site.sh --exclude=./config.json --exclude=./PRICES.md \
  --exclude=./team-status.json --exclude=./CNAME --exclude=./.gitignore \
  --exclude='*.pyc' \
  . | tar -xf - -C dist

# Pages answers /x.html with a 308 to /x. Every canonical, sitemap entry and
# internal link on this site uses the .html URL, so rewrite those requests back
# to the extensionless asset with a 200: the URLs Google and visitors already
# know keep answering 200, exactly as they did on the old host.
cat > dist/_redirects <<'REDIR'
/products/*.html /products/:splat 200
/category/*.html /category/:splat 200
/*.html /:splat 200
REDIR

echo "dist assembled: $(find dist -type f | wc -l) files"
