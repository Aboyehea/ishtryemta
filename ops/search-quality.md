# Search quality notes

Findings from the search/warming work that need a code change in the search
path. Warming notes belong in the commit that changes the warmer; these are
things a shopper would see.

## 2026-12-20 — a phone-model query serves accessories instead of the phone

**Query:** `honor 500` (a real site search, in the query log).

**What is served:** the key is warm with 12 rows and every one of them is an
accessory, not a handset:

- "Cover for Honor 500 5G / 500 Pro Anti Shock Transperent Case" — 90 EGP
- "Soft Case Compatible with Huawei Honor 500/500 Pro 5G Slim" — 120 EGP
- "Tempered Glass Screen Protector For Honor 500 / Honor 500 Pro" — 126 EGP
- nine more C.F.S back covers for Honor 500 / 500 Pro, 150 EGP each

So Noon knows the model (accessory makers list it) but has no handset listing
for it, and the cache answers a phone search with cases and screen glass.

**Why it matters:** someone typing a phone model wants the phone. A card for a
150 EGP case under a query for a handset reads as a wrong result even though
the case is genuinely for that phone.

**Direction to consider:** when the query names a phone model, accessories
should not fill the result set as if they were the product. Either drop
accessory rows when no handset matches, or show them clearly labelled as
accessories below an empty-handsets message. The term-based accessory guard
already exists for category words (كفر، اسكرينه); the gap is model queries.

**Related:** warming for this key is skipped in the warmer as of commit
a3a9958 (`WARM_SKIP`), because the runner could never fill it with a genuine
handset. The 12 accessory rows above come from the worker's own warming pass,
not from the runner.
