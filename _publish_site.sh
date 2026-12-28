#!/usr/bin/env bash
# Builds the site from products.json and assembles the deploy bundle (dist/).
#
# Everything in the repo is published EXCEPT the source and tooling listed
# below, so the repo can be private while the site stays public: build.py,
# check_prices.py, make_dist.py, _publish_site.sh, config.json, worker/ and
# attic/ never reach the web host. New site files (ads.txt, sitemaps, icons,
# verification files) are published automatically.
#
# Amazon.eg written terms (19 Dec 2026): no Amazon price may be shown on the
# site and no Amazon price history may be published, so price_history.json
# stays out of the bundle and the published products.json (served for the
# admin panel) carries no Amazon price. affiliate-data.json IS published:
# the affiliate dashboard reads it at runtime, and it carries no price at
# all — only public account labels and sales/commission totals.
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
  --exclude=./price_history.json \
  --exclude='*.pyc' \
  . | tar -xf - -C dist

python3 - <<'STRIP'
import json
p = "dist/products.json"
d = json.load(open(p, encoding="utf-8"))
stripped = 0
for prod in d.get("products", []):
    for r in prod.get("retailers", []):
        if r.get("store") == "amazon":
            for k in ("price", "old_price"):
                if k in r:
                    del r[k]
                    stripped += 1
json.dump(d, open(p, "w", encoding="utf-8"), ensure_ascii=False)
print(f"published products.json: stripped {stripped} Amazon price fields")
STRIP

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

# Security files must reach dist explicitly (hidden dirs can be skipped by generic copies).

# Security: every target="_blank" link in the published HTML must carry noopener.
python3 - <<'NOOPENER'
import glob, re
tag_re = re.compile(r'<a\b[^>]*\btarget="_blank"[^>]*>', re.I)
rel_re = re.compile(r'\brel="([^"]*)"', re.I)
def fix(m):
    tag = m.group(0)
    if 'noopener' in tag.lower():
        return tag
    rm = rel_re.search(tag)
    if rm:
        return tag[:rm.start(1)] + (rm.group(1) + ' noopener noreferrer').strip() + tag[rm.end(1):]
    return tag.replace('target="_blank"', 'target="_blank" rel="noopener noreferrer"', 1)
for path in glob.glob('dist/**/*.html', recursive=True):
    with open(path, encoding='utf-8', errors='ignore') as f:
        html = f.read()
    fixed = tag_re.sub(fix, html)
    if fixed != html:
        with open(path, 'w', encoding='utf-8') as f:
            f.write(fixed)
NOOPENER
cp _headers dist/_headers
mkdir -p dist/.well-known
cp .well-known/security.txt dist/.well-known/security.txt
# Security: every target="_blank" link in the published HTML/JS must carry
# rel="noopener noreferrer". Existing rel tokens (nofollow, sponsored, ...)
# are preserved, and a link that already has noopener but lacks noreferrer
# is still fixed (the old step skipped those, so they stayed violating).
python3 - <<'NOOPENER'
import glob, re
tag_re = re.compile(r"""<a\b[^>]*\btarget\s*=\s*(?:\"_blank\"|'_blank'|_blank(?=[\s>]))[^>]*>""", re.I)
rel_re = re.compile(r"""\brel\s*=\s*(?:\"([^\"]*)\"|'([^']*)'|([^\s>]+))""", re.I)
def fix(m):
    tag = m.group(0)
    rm = rel_re.search(tag)
    if rm:
        gi = next(i for i in (1, 2, 3) if rm.group(i) is not None)
        tokens = rm.group(gi).split()
        lower = [t.lower() for t in tokens]
        for need in ('noopener', 'noreferrer'):
            if need not in lower:
                tokens.append(need)
        return tag[:rm.start(gi)] + ' '.join(tokens) + tag[rm.end(gi):]
    return re.sub(r"""(\btarget\s*=\s*(?:\"_blank\"|'_blank'|_blank))""", r'\1 rel="noopener noreferrer"', tag, count=1, flags=re.I)
for pattern in ('dist/**/*.html', 'dist/**/*.js'):
    for path in glob.glob(pattern, recursive=True):
        with open(path, encoding='utf-8', errors='ignore') as f:
            html = f.read()
        fixed = tag_re.sub(fix, html)
        if fixed != html:
            with open(path, 'w', encoding='utf-8') as f:
                f.write(fixed)

NOOPENER

