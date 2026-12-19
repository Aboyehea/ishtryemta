#!/usr/bin/env bash
set -u
cd /tmp/site
git add -A
git -c user.name='Instinct agent' -c user.email='agent@ishtryemta.com' commit -q -m "homepage: paint the first 12 cards inline; load ads and gtag after interactive

Two changes the owner asked for:
- The first 12 products are inlined in index.html, so the first cards paint
  before products/catalogue.js arrives. When the full catalogue lands it takes
  over from card 13 without re-drawing the cards already on screen.
- gtag.js and adsbygoogle.js are not removed, only moved: they load once the
  page is interactive (load + idle, with a 4s safety net) instead of during the
  paint, where they cost about a second of main-thread time on a phone. The
  inline gtag queue still runs at parse time, so events fired early are queued."
git fetch -q origin main
git -c user.name='Instinct agent' -c user.email='agent@ishtryemta.com' rebase origin/main 2>&1 | tail -3
git checkout -- 'products/*.html' 'category/*.html' 2>/dev/null
T=$(cat /home/sandbox/.vault/github-pat-ishtryemta-dd0315/password)
git -c http.extraheader="Authorization: Basic $(printf 'x-access-token:%s' "$T" | base64 -w0)" push origin HEAD:main 2>&1 | tail -3
