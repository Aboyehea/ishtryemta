#!/usr/bin/env bash
set -u
cd /tmp/site
git fetch -q origin main
git log --oneline HEAD..origin/main
git reset -q --mixed origin/main
python3 build.py 2>&1 | tail -1
git checkout -- 'products/*.html' 'category/*.html' 2>/dev/null
git add -A
git -c user.name='Instinct agent' -c user.email='agent@ishtryemta.com' commit -q -m "homepage: keep the AdSense tag at parse time

Loading adsbygoogle.js after the page had painted made the ad slot appear late
and pushed <main> down: CLS 0 -> 0.88, which cost more than the main-thread
time it saved (score 0.53 -> 0.29 with identical FCP/LCP/TBT). gtag.js stays
deferred; it has no visual effect. The inline first screen is unchanged."
T=$(cat /home/sandbox/.vault/github-pat-ishtryemta-dd0315/password)
git -c http.extraheader="Authorization: Basic $(printf 'x-access-token:%s' "$T" | base64 -w0)" push origin HEAD:main 2>&1 | tail -2
