# «الزق رابط» (paste-a-link box) — removed 2026-12-17

The homepage box that asked for a store product link and answered with a
comparison is **not deployed**. It is kept here, outside the build, in case it
is worth rebuilding properly.

Why it was pulled (owner's order, 2026-12-17): it produced a confident wrong
answer that could cost a shopper money. Pasting a Jumia mouse link at 549
returned a full comparison for a Black+Decker air fryer at 4,799 **with a buy
button** — the wrong product, presented as the answer to the link.

Files:
- `link-search.js` — the box's whole client logic (it also called the
  Cloudflare worker's `/search` and `/resolve-link` endpoints).

Removed with it:
- the `<section class="linksearch-wrap" id="linksearch-box">` block and its
  scoped `<style>` in build.py
- `<script src="link-search.js" defer></script>` from the homepage

What it would take to bring back safely: the worker's product match has to be
rejected when it cannot identify the linked product with confidence, and the
answer has to show the matched product name next to the price so a wrong match
is visible before anyone clicks buy. Until then the box stays off.
